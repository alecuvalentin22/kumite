"""The comparison harness: the cases are well formed, the scoring has teeth, the report is stable.

Everything runs in temporary folders against throwaway commands; no model, no real session file.
"""

from __future__ import annotations

import importlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import guard

PACKAGE = guard.__name__
cases = importlib.import_module(PACKAGE + ".harness.cases")
run = importlib.import_module(PACKAGE + ".harness.run")


def command(code: str) -> str:
    return "%s -c %s" % (sys.executable, json.dumps(code))


class CaseList(unittest.TestCase):
    def test_the_list_is_numbered_named_and_well_formed(self):
        built = cases.build()
        self.assertEqual([c.number for c in built], list(range(1, len(built) + 1)))
        self.assertEqual(len({c.name for c in built}), len(built))
        for case in built:
            self.assertEqual(len(case.turns), len(case.expect), case.name)
            names = {s.name for s in case.sessions}
            self.assertEqual(len(names), len(case.sessions), case.name)
            self.assertTrue(all(t.session in names for t in case.turns), case.name)
            self.assertTrue(all(isinstance(e, set) and e for e in case.expect), case.name)

    def test_every_behaviour_the_owner_asked_for_has_a_case(self):
        names = {c.name for c in cases.build()}
        for wanted in ("per-model-override", "per-harness-override", "combined-scope", "invalid-scope",
                       "copilot-plain", "copilot-no-reading", "codex-plain", "parity", "block-optin", "snooze",
                       "default-never-blocks", "window-independent", "blind", "hostile-session-id"):
            self.assertIn(wanted, names)

    def test_parity_covers_the_three_harnesses(self):
        parity = next(c for c in cases.build() if c.parity)
        self.assertEqual({s.harness for s in parity.sessions}, {"claude-code", "codex", "copilot"})

    def test_the_default_run_only_takes_cases_that_assume_the_shipped_defaults(self):
        for case in cases.build():
            if case.default_thresholds:
                self.assertEqual((case.warn, case.block, case.custom_settings), (100_000, None, False))

    def test_records_carry_no_real_looking_ids_or_paths(self):
        text = "".join(cases.encode(r, "s") for c in cases.build() for t in c.turns for r in t.add)
        self.assertNotRegex(text, r"/Us" r"ers/|/ho" r"me/|@")


class Classifier(unittest.TestCase):
    def test_every_output_form(self):
        classify = run.classify
        self.assertEqual(classify("", 0), "none")
        self.assertEqual(classify("  \n", 0), "none")
        self.assertEqual(classify(json.dumps({"decision": "block", "reason": "x"}), 0), "block")
        self.assertEqual(classify(json.dumps({"hookSpecificOutput": {"additionalContext": "a"}}), 0), "warn")
        self.assertEqual(classify(json.dumps({"additionalContext": "a"}), 0), "warn")
        self.assertEqual(classify(json.dumps({"additionalContext": "no fill reading for x: why"}), 0), "blind")
        self.assertEqual(classify(json.dumps({"additionalContext": "[fillguard] settings refused: x"}), 0), "config")
        self.assertEqual(classify(json.dumps({"hookSpecificOutput": {"additionalContext": ""}}), 0), "none")

    def test_garbage_and_a_failing_exit_are_invalid_never_none(self):
        self.assertEqual(run.classify("not json", 0), "invalid")
        self.assertEqual(run.classify("[1]", 0), "invalid")
        self.assertEqual(run.classify("", 1), "invalid")


class Scoring(unittest.TestCase):
    def score(self, guard, only=None, thresholds=True):
        built = [c for c in cases.build() if not only or re.search(only, c.name)]
        return [run.run_case(c, guard, use_thresholds=thresholds) for c in built]

    def test_the_guard_passes_every_case_on_the_same_thresholds(self):
        outcomes = self.score(run.fillguard_guard())
        failed = [(o.case.name, o.problems) for o in outcomes if o.status != "pass"]
        self.assertEqual(failed, [])
        self.assertGreaterEqual(len(outcomes), 29)

    def test_the_guard_passes_every_default_case_at_its_shipped_defaults(self):
        built = [c for c in cases.build() if c.default_thresholds]
        outcomes = [run.run_case(c, run.fillguard_guard(), use_thresholds=False) for c in built]
        self.assertEqual([(o.case.name, o.problems) for o in outcomes if o.status != "pass"], [])
        self.assertGreater(len(outcomes), 15)

    def test_a_guard_that_never_speaks_fails_what_expects_a_warning(self):
        guard = run.command_guard("mute", command("pass"), cases.ALL_FEATURES)
        outcomes = {o.case.name: o for o in self.score(guard, "plain|dip|block-optin|blind")}
        self.assertEqual(outcomes["plain-below"].status, "pass")
        for name in ("plain-crossing", "dip-recross", "block-optin", "blind"):
            self.assertEqual(outcomes[name].status, "fail", name)

    def test_a_guard_that_always_warns_fails_what_expects_silence(self):
        out = json.dumps({"additionalContext": "x"})
        guard = run.command_guard("loud", command("print(%r)" % out), cases.ALL_FEATURES)
        outcomes = {o.case.name: o for o in self.score(guard, "plain-below|plain-crossing")}
        self.assertEqual(outcomes["plain-below"].status, "fail")
        self.assertIn("turn 1: expected none, got warn", outcomes["plain-below"].problems)

    def test_a_guard_that_crashes_is_a_fail_not_a_pass(self):
        guard = run.command_guard("broken", command("import sys; sys.exit(3)"), cases.ALL_FEATURES)
        self.assertEqual({o.status for o in self.score(guard, "plain-below")}, {"fail"})

    def test_missing_features_are_unsupported_and_counted_apart(self):
        guard = run.command_guard("old", command("pass"), {"claude-code"})
        outcomes = {o.case.name: o.status for o in self.score(guard)}
        for name in ("codex-plain", "copilot-plain", "block-optin", "snooze", "per-model-override", "blind",
                     "invalid-scope", "parity"):
            self.assertEqual(outcomes[name], "unsupported", name)
        self.assertEqual(outcomes["plain-below"], "pass")
        report = run.format_report("t", self.score(guard))
        match = re.search(r"cases (\d+)/(\d+) passed, (\d+) unsupported$", report)
        self.assertTrue(match)
        self.assertEqual(int(match.group(2)), len(outcomes))
        self.assertEqual(int(match.group(3)), sum(1 for s in outcomes.values() if s == "unsupported"))

    def test_a_guard_that_leaves_a_file_outside_its_folder_fails_the_hostile_case(self):
        code = "import os, sys, json; d = json.load(sys.stdin); open(os.path.join(os.environ['HOME'], 'x'), 'w').close()"
        guard = run.command_guard("messy", command(code), cases.ALL_FEATURES)
        outcome = self.score(guard, "hostile")[0]
        self.assertTrue(any("outside the state folder" in p for p in outcome.problems), outcome.problems)

    def test_the_run_never_sees_the_real_home(self):
        seen = []
        original = subprocess.run

        def spy(argv, *a, **kw):
            seen.append(kw.get("env", {}).get("HOME"))
            return original(argv, *a, **kw)

        with mock.patch.object(run.subprocess, "run", spy):
            self.score(run.fillguard_guard(), "plain-below")
        self.assertTrue(seen)
        real = os.path.realpath(os.path.expanduser("~"))
        self.assertTrue(all(h and os.path.realpath(h) != real and "fillguard-case-" in h for h in seen))


class Report(unittest.TestCase):
    def test_the_report_has_a_title_a_header_one_line_per_case_and_a_score(self):
        report = run.run(run.fillguard_guard(), only="^plain-")
        parts = report.split("\n\n")
        self.assertEqual(len(parts), 2)
        self.assertIn("shipped defaults", parts[0])
        self.assertIn("same thresholds", parts[1])
        for part in parts:
            lines = part.splitlines()
            self.assertEqual(lines[1], "case | expected | actual | result")
            self.assertRegex(lines[-1], r"^cases \d+/\d+ passed, \d+ unsupported$")
        self.assertRegex(parts[1], r"01 plain-below \| none\*3 \| none\*3 \| pass")
        self.assertTrue(parts[1].endswith("cases 2/2 passed, 0 unsupported"))

    def test_long_sequences_are_run_length_coded(self):
        self.assertEqual(run._runs(["none", "none", "warn", "none"]), "none*2,warn,none")
        self.assertEqual(run._runs([]), "")

    def test_the_command_line_runs_and_lists(self):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        env["PYTHONPATH"] = os.pathsep.join(os.path.abspath(p) for p in env.get("PYTHONPATH", "").split(os.pathsep) if p)
        listed = subprocess.run([sys.executable, "-m", PACKAGE + ".harness", "--list"], capture_output=True,
                                text=True, env=env, timeout=60)
        self.assertIn("01 plain-below", listed.stdout)
        scored = subprocess.run([sys.executable, "-m", PACKAGE + ".harness", "--only", "^plain-below$"],
                                capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(scored.returncode, 0, scored.stderr)
        self.assertTrue(scored.stdout.rstrip().endswith("cases 1/1 passed, 0 unsupported"))


if __name__ == "__main__":
    unittest.main()
