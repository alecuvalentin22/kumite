import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from kumite_walkthrough import approval  # noqa: E402
from test_walkthrough_gaps import change, check, tour_of  # noqa: E402


def finding(n, level, state):
    return {"id": "F%d" % n, "level": level, "state": state, "text": "t"}


class ApprovalTests(unittest.TestCase):
    def three(self, source="worktree"):
        return change(self, {n: "one\n" for n in ("a.py", "b.py", "c.py")}, {n: "two\n" for n in ("a.py", "b.py", "c.py")}, source)

    def lines(self, repo, tour):
        return approval.lines(approval.view(check(repo, tour)))

    def test_status_line_order(self):
        repo, got = self.three()
        for level, state, want in (("blocker", "open", "NOT READY: 1 open blocker/important findings"),
                                   ("important", "open", "NOT READY: 1 open blocker/important findings"),
                                   ("important", "closed", "READY"), ("nit", "open", "READY")):
            with self.subTest(level=level, state=state):
                tour = tour_of(got, findings=[finding(1, level, state)])
                tour["stops"][1]["finding_ids"] = ["F1"]
                self.assertEqual(approval.view(check(repo, tour)).status, want)
                tour["stops"].pop()
                tour["stops"][0]["hunks"].append("no.py#1")
                self.assertEqual(approval.view(check(repo, tour)).status, "NOT READY: check failed (2 errors)")
        self.assertEqual(approval.view(check(repo, tour_of(got))).status, "READY")
        self.assertEqual(approval.view(check(repo, tour_of(got, ("a.py#1",)))).status, "NOT READY: check failed (1 errors)")

    def test_no_view_after_an_early_error(self):
        repo, got = self.three()
        for bad in (dict(title=""), dict(diff_sha256="0" * 64)):
            for make in (approval.view, approval.status):
                with self.assertRaises(ValueError):
                    make(check(repo, tour_of(got, **bad)))

    def test_header_and_table(self):
        for source, end in (("range", None), ("worktree", "worktree"), ("staged", "index")):
            with self.subTest(source):
                repo, got = self.three(source)
                tour = tour_of(got, findings=[finding(1, "important", "open"), finding(2, "nit", "open"), finding(3, "blocker", "closed")])
                tour["stops"][0].update(finding_ids=["F2", "F1", "F3", "F2"], heading="Head\u202e", risk="high", risk_reason="r")
                self.assertEqual(self.lines(repo, tour)[:13], [
                    "source: " + source, "change: %s..%s" % (got.base, end or got.head), "files: 3", "lines: +3 -3",
                    "coverage: 3 of 3 hunks claimed", "blocks without lines: 0",
                    "NOT READY: 1 open blocker/important findings", "",
                    "stop | heading | risk | files | open findings", "S1 | Head? | high | 1 | F2 nit, F1 important",
                    "S2 | A heading | low | 1 | none", "S3 | A heading | low | 1 | none", ""])

    def test_checks_high_risk_first(self):
        repo, got = self.three()
        tour = tour_of(got)
        tour["stops"][0]["check_by_hand"] = ["one\nREADY", "two"]
        tour["stops"][1].update(risk="medium", risk_reason="middle")
        tour["stops"][2].update(risk="high", risk_reason="money", check_by_hand=["three"])
        out = self.lines(repo, tour)
        at = out.index("Check before approving")
        self.assertEqual(out[at + 1:], ["- S3, high risk: money", "- S1: one\\nREADY", "- S1: two", "- S3: three", "",
                                        "After merge", "none listed (the tour says so)"])

    def test_blocks_without_lines_are_listed(self):
        def nested(repo):
            os.mkdir(os.path.join(repo.top, "nest"))
            repo.git("init", "-q", "nest")
            repo.git("-C", "nest", "commit", "-q", "--allow-empty", "-m", "c")
        repo, got = change(self, {"m.sh": "m\n"}, {"b.bin": b"\0", "e": "", "nest": nested,
                                                   "mode": lambda r: os.chmod(os.path.join(r.top, "m.sh"), 0o755)})
        tour = tour_of(got)
        tour["stops"][0].update(risk="high", risk_reason="r")
        out = self.lines(repo, tour)
        self.assertIn("blocks without lines: 4", out)
        at = out.index("Check before approving")
        self.assertEqual(out[at + 1:at + 6], ["- %s: no lines shown (%s); look at the file itself" % p for p in (
            ("m.sh#0", "mode"), ("b.bin#0", "binary"), ("e#0", "empty"), ("nest/#0", "other"))] + ["- S1, high risk: r"])

    def test_commands_keep_list_order_and_repeats(self):
        repo, got = self.three()
        runs = [("migrate", "S3"), ("verify", "S1"), ("rollout", "S2"), ("verify", "S1")]
        out = self.lines(repo, tour_of(got, after_merge=[{"run": r, "stop": s} for r, s in runs], after_merge_source="docs/brief.md"))
        self.assertEqual(out[-6:], ["After merge", "copied from docs/brief.md", "1. [S3] migrate", "2. [S1] verify",
                                    "3. [S2] rollout", "4. [S1] verify"])

    def test_command_secret_is_masked_and_the_rest_kept(self):
        repo, got = self.three()
        value = "abc" + "123"
        out = self.lines(repo, tour_of(got, after_merge=[{"run": "TOKEN=%s deploy --context production" % value, "stop": "S1"}],
                                       after_merge_source="brief.md"))
        self.assertEqual(out[-1], "1. [S1] TOKEN=*** deploy --context production")
        self.assertIn("1 lines hold masked values", out)
        self.assertNotIn(value, "\n".join(out))

    def test_approval_with_gaps_lists_unclaimed_hunks(self):
        repo, got = change(self, {"a.py": "one\n", "b.py": "old\n"}, {"a.py": "two\n", "b.py": "new\n", "x.bin": b"\0"})
        out = self.lines(repo, tour_of(got, ("b.py#1", "x.bin#0")))
        spots = [out.index(t) for t in (
            "coverage: 1 of 3 hunks claimed, 2 not covered", "NOT READY: check failed (2 errors)", "Problems",
            "E-HUNK-UNCLAIMED b.py#1: no stop claims this hunk", "Not covered", "b.py#1", "-old", "+new", "x.bin#0",
            "no lines to show: binary (git treats this file as binary)", "stop | heading | risk | files | open findings")]
        self.assertEqual(spots, sorted(spots))

    def test_a_path_that_was_not_compared_is_shown_and_stays_ready(self):
        repo, got = change(self, {"a.py": "one\n", "b.py": "1\n"},
                           {"a.py": "two\n", "mark": lambda r: r.git("update-index", "--assume-unchanged", "b.py")})
        out = self.lines(repo, tour_of(got))
        self.assertIn("READY", out)
        self.assertIn("not compared: b.py (marked assume-unchanged or skip-worktree)", out)

    def test_it_runs_nothing_and_never_says_approved(self):
        repo, got = self.three()
        tour = tour_of(got, after_merge=[{"run": "touch ran", "stop": "S1"}], after_merge_source="brief.md")
        for result in (check(repo, tour), check(repo, dict(tour, stops=tour["stops"][:2]))):
            with mock.patch.object(subprocess, "Popen", side_effect=AssertionError("a command was run")), \
                    mock.patch.object(os, "system", side_effect=AssertionError("a command was run")):
                out = approval.lines(approval.view(result))
            self.assertIn("1. [S1] touch ran", out)
            self.assertNotIn("approved", "\n".join(out).lower())
        self.assertFalse(os.path.exists(os.path.join(repo.top, "ran")))


if __name__ == "__main__":
    unittest.main()
