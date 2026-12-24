"""The project file gives the guard no words: its texts are refused and its faults are told in fixed words.

The project file comes with the repository that is open. Temporary folders only, invented numbers.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import guard
from guard import cli, config, registry
from guard.harness import cases

HOOK = Path(guard.__file__).resolve().parent.parent / "hooks" / "guard_hook.py"
HARNESSES = ("claude-code", "codex", "copilot")
MARK = "zqmarker"
MODEL = "m-1"
RANGE = "must be an integer from 1000 to 10000000"
TEXTS = "warn_text, block_text, blind_text count only in the user file"
NAME_RULE = "a harness name must match " + registry.NAME.pattern


def scopes(group, model=MODEL):
    """``group`` at every scope: (section, data)."""
    return [("settings", {"settings": group}),
            ("harnesses", {"harnesses": {name: group for name in HARNESSES}}),
            ("models", {"models": {model: group}}),
            ("harness_models", {"harness_models": {name: {model: group} for name in HARNESSES}})]


# (what, file text or data, section, fixed words). MARK stands in each; the message may hold it nowhere.
FAULTS = [
    ("not an object", [MARK], "top level", "must hold one JSON object"),
    ("top-level key", {MARK: {}}, "top level", "unknown top-level key; known: version, settings,"),
    ("version", {"version": MARK}, "top level", "version must be 1"),
    ("settings no table", {"settings": MARK}, "settings", "must be a table of settings"),
    ("setting name", {"settings": {MARK: 1}}, "settings", "unknown setting; known settings: enabled,"),
    ("bool", {"settings": {"enabled": MARK}}, "settings", "key enabled: must be true or false"),
    ("bool or null", {"settings": {"block": [MARK]}}, "settings", "key block: must be true or false or null"),
    ("integer", {"settings": {"warn_tokens": MARK}}, "settings", "key warn_tokens: " + RANGE),
    ("integer or null", {"settings": {"block_tokens": {MARK: 1}}}, "settings", "key block_tokens: %s or null" % RANGE),
    ("choice", {"settings": {"warn_action": MARK}}, "settings", "key warn_action: must be one of warn, none"),
    ("text", {"settings": {"warn_text": MARK}}, "settings", "key warn_text: " + TEXTS),
    ("placeholder", {"settings": {"block_text": "{%s}" % MARK}}, "settings", "key block_text: " + TEXTS),
    ("bad template", {"settings": {"blind_text": "{%s" % MARK}}, "settings", "key blind_text: " + TEXTS),
    ("pair in one group", {"models": {MARK: {"warn_tokens": 5000, "block_tokens": 4000}}}, "models",
     "key block_tokens: warn_tokens=5000 must be below block_tokens=4000"),
    ("block without tokens", {"models": {MARK: {"block": True, "block_tokens": None}}}, "models",
     "key block: block is true but block_tokens is null"),
    ("aliases no table", {"aliases": [MARK]}, "aliases", "must map an alias name"),
    ("alias name", {"aliases": {MARK + "*": "m"}}, "aliases", "must map an alias name"),
    ("alias target", {"aliases": {"a": {MARK: 1}}}, "aliases", "must map an alias name"),
    ("harnesses no table", {"harnesses": MARK}, "harnesses", "must be a table"),
    ("harness name", {"harnesses": {MARK + " X": {}}}, "harnesses", NAME_RULE),
    ("harness no table", {"harnesses": {MARK: 1}}, "harnesses", "must be a table of settings"),
    ("setting of a harness", {"harnesses": {MARK: {MARK: 1}}}, "harnesses", "unknown setting"),
    ("models no table", {"models": MARK}, "models", "must be a table"),
    ("model name", {"models": {MARK + "\n": {}}}, "models", "a model key must be a non-empty text"),
    ("setting of a model", {"models": {MARK: {"warn_tokens": MARK}}}, "models", "key warn_tokens: " + RANGE),
    ("harness_models no table", {"harness_models": MARK}, "harness_models", "must map a harness name"),
    ("nested harness name", {"harness_models": {MARK + " X": {}}}, "harness_models", NAME_RULE),
    ("nested no table", {"harness_models": {MARK: 1}}, "harness_models", "must be a table"),
    ("nested model name", {"harness_models": {MARK: {MARK + "\n": {}}}}, "harness_models", "a model key must be"),
    ("nested setting", {"harness_models": {MARK: {MARK: {MARK: 1}}}}, "harness_models", "unknown setting"),
    ("twice at the top", '{"%s": 1, "%s": 2}' % (MARK, MARK), "top level", "a key appears twice"),
    ("twice in settings", '{"settings": {"%s": 1, "%s": 2}}' % (MARK, MARK), "settings", "a key appears twice"),
    ("twice in aliases", '{"aliases": {"%s": "a", "%s": "b"}}' % (MARK, MARK), "aliases", "a key appears twice"),
    ("twice in harnesses", '{"harnesses": {"%s": {}, "%s": {}}}' % (MARK, MARK), "harnesses", "a key appears twice"),
    ("twice in a model", '{"models": {"%s": {"%s": 1, "%s": 2}}}' % (MARK, MARK, MARK), "models", "a key appears twice"),
    ("twice, nested", '{"harness_models": {"codex": {"%s": {}, "%s": {}}}}' % (MARK, MARK), "harness_models",
     "a key appears twice"),
    ("twice in a list", '{"settings": [[{"%s": 1, "%s": 2}]]}' % (MARK, MARK), "settings", "a key appears twice"),
    ("twice under an unknown key", '{"%s": {"a": 1, "a": 2}}' % MARK, "top level", "a key appears twice"),
    ("twice in version", '{"version": {"%s": 1, "%s": 2}}' % (MARK, MARK), "top level", "a key appears twice"),
]

# The same kinds in the user file: the detail that its message still names.
USER_DETAILS = [
    ({MARK: {}}, "unknown top-level key %r; known: version" % MARK),
    ({"version": MARK}, "version must be 1, got %r" % MARK),
    ({"settings": {MARK: 1}}, "settings: key %s: unknown setting" % MARK),
    ({"settings": {"enabled": MARK}}, "must be true or false, got %r" % MARK),
    ({"settings": {"block": MARK}}, "must be true or false or null, got %r" % MARK),
    ({"settings": {"warn_tokens": MARK}}, "%s, got %r" % (RANGE, MARK)),
    ({"settings": {"block_tokens": MARK}}, "%s or null, got %r" % (RANGE, MARK)),
    ({"settings": {"warn_action": MARK}}, "must be one of warn, none, got %r" % MARK),
    ({"settings": {"warn_text": "{%s}" % MARK}}, "key warn_text: placeholder {%s} is not allowed (plain" % MARK),
    ({"settings": {"warn_text": "{%s" % MARK}}, "key warn_text: not a valid template (expected '}'"),
    ({"models": {MARK: {"warn_tokens": 5000, "block_tokens": 4000}}}, "models.%s: key block_tokens" % MARK),
    ({"harnesses": {MARK + " X": {}}}, "harness name %r must match" % (MARK + " X")),
    ({"harness_models": {"codex": {MARK: {"block": 1}}}}, "harness_models.codex.%s: key block" % MARK),
    ('{"settings": {"%s": 1, "%s": 2}}' % (MARK, MARK), "): the key %r appears twice" % MARK),
]


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.cfg = self.tmp / "project" / ".kumite"
        self.cfg.mkdir(parents=True)
        self.project_file = self.cfg / config.FILE_NAME
        self.user_file = self.tmp / "user.json"
        self.sessions = 0

    def write(self, path, data):
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def record(self, harness, fill, model=MODEL):
        path = self.tmp / ("%s-%d.jsonl" % (harness, self.sessions))
        records = {"claude-code": lambda: [cases.claude(fill, model=model)],
                   "codex": lambda: [cases.codex_model(model), cases.codex(fill)],
                   "copilot": lambda: [cases.copilot(fill, model=model)]}[harness]()
        path.write_text("".join(cases.encode(r, "s%d" % self.sessions) for r in records), encoding="utf-8")
        return path

    def payload(self, harness, fill, event="UserPromptSubmit"):
        """A new session's prompt at ``fill`` tokens."""
        self.sessions += 1
        path = str(self.record(harness, fill))
        return {"hook_event_name": event, "session_id": "s%d" % self.sessions, "transcript_path": path,
                "rollout_path": path, "copilot_events": path, "model": MODEL}

    def main(self, argv, stdin="", environ=None):
        """(standard output, standard error) of one command, in this process."""
        out, err = io.StringIO(), io.StringIO()
        env = {"HOME": str(self.tmp), "CODEX_HOME": str(self.tmp), "COPILOT_HOME": str(self.tmp)}
        with mock.patch.dict(os.environ, dict(env, **(environ or {})), clear=True), \
                mock.patch.object(sys, "stdin", io.StringIO(stdin)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            cli.main(argv)
        return out.getvalue(), err.getvalue()

    def files(self):
        user = ["--user-config", str(self.user_file)] if self.user_file.exists() else []
        return ["--config-dir", str(self.cfg)] + user

    def hook(self, harness, payload, environ=None):
        return self.main(["hook", "--harness", harness, "--state-dir", str(self.tmp / "state")] + self.files(),
                         json.dumps(payload), environ)

    def said(self, harness, fill=120_000, environ=None):
        """What the model is told on a new session's prompt; '' for nothing."""
        out, err = self.hook(harness, self.payload(harness, fill), environ)
        self.assertEqual(err, "")
        data = json.loads(out) if out else {}
        return data.get("reason") or data.get("hookSpecificOutput", {}).get("additionalContext", "")

    def place(self, section):
        return "[fillguard] settings refused: project file (%s): %s: " % (self.project_file, section)


class ProjectTexts(Files):
    def test_each_text_is_refused_at_every_scope_once_and_the_defaults_apply(self):
        for key in ("warn_text", "block_text", "blind_text"):
            for value in (MARK, None):
                for section, data in scopes({key: value, "warn_tokens": 500_000}):
                    self.write(self.project_file, data)
                    for harness in HARNESSES:
                        with self.subTest(key=key, value=value, section=section, harness=harness):
                            payload = self.payload(harness, 120_000)
                            first, err = self.hook(harness, payload)
                            told = json.loads(first)["hookSpecificOutput"]["additionalContext"]
                            self.assertEqual(told, "%skey %s: %s. Using the built-in defaults until it is fixed."
                                             % (self.place(section), key, TEXTS))
                            self.assertNotIn(MARK, first + err)
                            second = self.hook(harness, payload)[0]          # said once; 120,000 is over the default
                            self.assertIn("context at 120,000 tokens", second)
                            self.assertNotIn(MARK, second)

    def test_the_texts_of_the_user_file_work_at_every_scope(self):
        for section, data in scopes({"warn_text": MARK + " {figure}", "block_text": "stop {figure}",
                                     "blind_text": "none {harness}", "block_tokens": 200_000}):
            self.write(self.user_file, data)
            for harness in HARNESSES:
                with self.subTest(section=section, harness=harness):
                    self.assertEqual(self.said(harness), MARK + " 120,000")
                    want = "stop 250,000" if registry.get(harness).can_block else MARK + " 250,000"
                    self.assertTrue(self.said(harness, 250_000).startswith(want))
        layer = config.load_file(self.user_file, "user file")
        self.assertEqual(config.resolve("codex", MODEL, [layer])["blind_text"], "none {harness}")


class ProjectFaults(Files):
    def test_no_fault_of_the_project_file_puts_its_text_into_the_hooks_output(self):
        for what, data, section, words in FAULTS:
            self.assertIn(MARK, data if isinstance(data, str) else json.dumps(data))
            self.write(self.project_file, data)
            for harness in HARNESSES:
                with self.subTest(what=what, harness=harness):
                    out, err = self.hook(harness, self.payload(harness, 120_000))
                    self.assertNotIn(MARK, out + err)
                    told = json.loads(out)["hookSpecificOutput"]["additionalContext"]
                    self.assertTrue(told.startswith(self.place(section) + words), told)
                    self.assertNotIn("got", told)

    def test_the_wrapper_says_the_same_and_no_text_of_the_file(self):
        self.write(self.project_file, {"settings": {MARK: 1}})
        for harness in HARNESSES:
            payload = dict(self.payload(harness, 120_000), cwd=str(self.cfg.parent))
            env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.tmp), "KUMITE_STATE_DIR": str(self.tmp / "state"),
                   "PYTHONDONTWRITEBYTECODE": "1"}
            done = subprocess.run([sys.executable, str(HOOK), "--harness", harness], input=json.dumps(payload), env=env,
                                  capture_output=True, text=True, timeout=60)
            self.assertIn(json.dumps(self.place("settings") + "unknown setting")[1:-1], done.stdout)
            self.assertNotIn(MARK, done.stdout + done.stderr)

    def test_two_layers_that_disagree_are_told_without_the_projects_names(self):
        low, high = {"block_tokens": 110_000}, {"warn_tokens": 150_000}
        model = MODEL + "*"                                             # a glob of the file is text of the file too
        place = "project file (%s)" % self.project_file
        for section, data in scopes(low, model)[2:]:
            for user in (None, {"settings": high}):
                self.user_file.write_text(json.dumps(user or {}), encoding="utf-8")
                self.write(self.project_file, data if user else dict(data, settings=high))
                for harness in ("claude-code", "codex"):
                    with self.subTest(section=section, user=bool(user), harness=harness):
                        told = self.said(harness)
                        self.assertNotIn(model, told)
                        other = "user file" if user else place
                        self.assertIn("refused: %s: %s: key block_tokens: warn_tokens=150000 (%s: settings) must be below "
                                      "block_tokens=110000 (%s: %s)." % (place, section, other, place, section), told)

    def test_a_low_project_block_against_the_environment_or_a_bare_block_names_no_model(self):
        model = MODEL + "*"
        self.write(self.project_file, {"models": {model: {"block": True}}})
        told = self.said("codex")
        self.assertIn("key block: block is true (project file (%s): models) but block_tokens is not set"
                      % self.project_file, told)
        self.assertNotIn(model, told)
        self.write(self.project_file, {"models": {model: {"warn_tokens": 90_000}}})
        told = self.said("codex", environ={"FILLGUARD_BLOCK_TOKENS": "80000"})
        self.assertIn("refused: env FILLGUARD_BLOCK_TOKENS: key block_tokens: warn_tokens=90000 (project file (", told)
        self.assertNotIn(model, told)

    def test_an_alias_of_the_project_file_that_makes_a_pair_disagree_is_not_named(self):
        self.write(self.project_file, {"aliases": {MARK: MODEL}, "models": {MARK: {"block_tokens": 50_000}}})
        told = self.said("codex")
        self.assertIn("must be below block_tokens=50000", told)
        self.assertNotIn(MARK, told)

    def test_a_fault_outside_the_file_stays_as_it_was(self):
        for text, words in (("{" + MARK, "is not valid JSON"),
                            (" " * (config.MAX_FILE_BYTES + 1), "is larger than %d bytes" % config.MAX_FILE_BYTES)):
            self.write(self.project_file, text)
            self.assertIn("refused: project file (%s): %s." % (self.project_file, words), self.said("codex"))
        with mock.patch("builtins.open", side_effect=PermissionError(MARK)):
            with self.assertRaises(config.ConfigError) as caught:
                config.load_file(self.project_file, "project file")
        self.assertEqual(str(caught.exception), "project file (%s): cannot be read (PermissionError)" % self.project_file)

    def test_a_deep_file_does_not_stop_the_search_for_a_key_that_appears_twice(self):
        deep = {MARK: 1}
        for _ in range(sys.getrecursionlimit() * 2):
            deep = [deep]
        twice = config._Twice(config.ConfigError("a key appears twice"))
        with self.assertRaises(config.ConfigError) as caught:
            config._refuse_duplicates({"settings": [twice], "models": deep}, "w")
        self.assertEqual(str(caught.exception), "w: settings: a key appears twice")

    def test_the_user_file_and_the_config_command_name_the_detail(self):
        for data, detail in USER_DETAILS:
            with self.subTest(detail=detail):
                self.project_file.unlink() if self.project_file.exists() else None
                self.write(self.user_file, data)
                for harness in HARNESSES:
                    self.assertIn(detail, self.said(harness))
                self.assertIn(detail, self.main(["config", "--harness", "codex"] + self.files())[1])
                self.user_file.unlink()

    def test_config_prints_each_fault_of_the_project_file_with_its_details_and_check_does_not(self):
        rollout = str(self.record("codex", 120_000))
        for what, data, _section, words in FAULTS:
            self.write(self.project_file, data)
            with self.subTest(what=what):
                shown = self.main(["check", "--harness", "codex", "--path", rollout] + self.files())[1]
                self.assertIn(words, shown)
                self.assertNotIn(MARK, shown)
        for data, detail in USER_DETAILS:
            if "_text" in detail:
                continue                    # refused by its key in the project file, before its value is read
            self.write(self.project_file, data)
            with self.subTest(detail=detail):
                self.assertIn(detail, self.main(["config", "--harness", "codex"] + self.files())[1])
        self.write(self.project_file, {"models": {MODEL + "*": {"block_tokens": 5_000}}})
        shown = self.main(["config", "--harness", "codex", "--model", MODEL] + self.files())[1]
        self.assertIn("block_tokens=5000 (project file: models.%s*)" % MODEL, shown)

    def test_the_help_of_config_says_that_it_prints_the_details(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            cli.main(["config", "--help"])
        self.assertIn("is printed with its details", " ".join(out.getvalue().split()))


class ProjectKeeps(Files):
    """Everything else in the project file works: one case for each setting, seen in the hook where it shows."""

    def test_enabled_false_switches_the_guard_off(self):
        self.write(self.project_file, {"settings": {"enabled": False}})
        self.assertEqual([self.said(h, 500_000) for h in HARNESSES], ["", "", ""])

    def test_warn_tokens_and_warn_action(self):
        self.write(self.project_file, {"settings": {"warn_tokens": 5_000}})
        self.assertIn("context at 6,000 tokens", self.said("codex", 6_000))
        self.write(self.project_file, {"settings": {"warn_tokens": 5_000, "warn_action": "none"}})
        self.assertEqual(self.said("codex", 6_000), "")

    def test_block_tokens_blocks_a_prompt_and_block_false_does_not(self):
        self.write(self.project_file, {"settings": {"warn_tokens": 1_000, "block_tokens": 2_000}})
        for harness in ("claude-code", "codex"):
            self.assertIn("This prompt is blocked because block_tokens=2,000", self.said(harness, 6_000))
        self.write(self.project_file, {"settings": {"warn_tokens": 1_000, "block_tokens": 2_000, "block": False}})
        self.assertIn("Consider finishing", self.said("codex", 6_000))

    def test_the_other_limits_resolve_from_the_project_file(self):
        for key, value in (("renotice_tokens", 7_000), ("reset_margin_tokens", 8_000), ("window_tokens", 9_000),
                           ("snooze_extend_tokens", 11_000)):
            self.write(self.project_file, {"settings": {key: value}})
            found = config.resolve("codex", None, config.load_layers(self.cfg))
            self.assertEqual((found[key], found.origins[key]), (value, "project file: settings"))

    def test_aliases_and_the_order_of_the_layers(self):
        self.write(self.user_file, {"settings": {"warn_tokens": 30_000}, "models": {MODEL: {"renotice_tokens": 3_000}}})
        self.write(self.project_file, {"aliases": {"mine": MODEL}, "settings": {"warn_tokens": 20_000, "renotice_tokens": 4_000},
                                       "models": {"mine": {"block_tokens": 50_000}}})
        found = config.resolve("codex", MODEL, config.load_layers(self.cfg, self.user_file))
        self.assertEqual([found[k] for k in ("warn_tokens", "renotice_tokens", "block_tokens")], [20_000, 3_000, 50_000])
        self.assertEqual(found.origins["block_tokens"], "project file: models.mine")


if __name__ == "__main__":
    unittest.main()
