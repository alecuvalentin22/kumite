"""The command `approval`: what it prints, where, and with which exit code."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import io
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from kumite_walkthrough import cli, term  # noqa: E402
from test_walkthrough_cli_check import BIG, CONTROL, TOOL, Base, closed_pipe, everything, tool  # noqa: E402
from test_walkthrough_gaps import tour_of  # noqa: E402
from test_walkthrough_md import HOSTILE, full, outside, table_holds  # noqa: E402

SECRETS = ("hun" + "ter2", "abc" + "123", "short" + "-value")


def status(page):
    """The lines of the page that can be read as its answer; there must be one."""
    return re.findall(r"(?m)^\*\*(.*)\*\*$", "\n".join(outside(page)[0]))


class ApprovalTests(Base):
    def document(self, repo, path, code=0):
        """What render writes as its part Approval."""
        out = os.path.join(repo.dir, "doc.md")
        self.assertEqual(tool("render", path, "--md", out, "--repo", repo.top)[0], code)
        page = Path(out).read_text(encoding="utf-8")
        return page[page.index("## Approval\n"):page.index("\n## Details\n")]

    def same_work(self, out, page, said):
        """The document has its own words for the status; what to do before approving is the same text."""
        self.assertEqual(status(page), [said])
        self.assertNotIn("READY", page)
        self.assertEqual(out[out.index("### Check before approving\n"):], page[page.index("### Check before approving\n"):])

    def test_ready_stands_here_and_not_in_the_document_and_exit_0(self):
        for source in ("range", "worktree", "staged"):
            with self.subTest(source):
                repo, _, path = self.made(source=source)
                before = everything(repo.dir)
                code, out, err = tool("approval", path, "--repo", repo.top)
                self.assertEqual((code, err, status(out)), (0, "", ["READY"]))
                self.assertEqual(everything(repo.dir), before)
                self.assertTrue(out.startswith("## Approval\n\n**READY**\n\nThis approves nothing: a person decides.\n\n- source: %s\n" % source))
                self.same_work(out, self.document(repo, path), "Complete: every piece of the change is explained")

    def test_an_open_important_finding_is_not_ready_and_exit_0(self):
        repo, got, _ = self.made()
        path = self.saved(repo, full(got))
        code, out, err = tool("approval", path, "--repo", repo.top)
        self.assertEqual((code, err, status(out)), (0, "", ["NOT READY: 1 open blocker/important findings"]))
        self.assertIn("| S1 | The heading | high | 2 | F1 important |\n", out)
        self.same_work(out, self.document(repo, path), "Not complete: 1 blocker or important finding is open")
        self.assertIn("also when the output says NOT READY", " ".join(tool("approval", "--help")[1].split()))

    def test_an_uncovered_hunk_is_shown_first_and_exit_1(self):
        repo, _, path = self.made(leave=("b.py#1",))
        code, out, err = tool("approval", path, "--repo", repo.top)
        self.assertEqual((code, err), (1, "E-HUNK-UNCLAIMED b.py#1: no stop claims this hunk\n"))
        self.assertEqual(status(out), ["NOT READY: check failed (1 errors)"])
        spots = [out.index(t) for t in ("## Problems\n", "- E-HUNK-UNCLAIMED ", "## Not covered\n", "\n-old\n+new\n", "## Approval\n")]
        self.assertEqual(spots, sorted(spots))
        self.same_work(out, self.document(repo, path, 1), "Not complete: the check found 1 problem, listed under Details")

    def test_after_an_early_error_no_view_is_printed(self):
        repo, got, _ = self.made({"conf/secrets.yml": "x\n"}, {"conf/secrets.yml": "plain " + SECRETS[0] + "\n"})
        for more, name in ((dict(diff_sha256="0" * 64), "E-STALE"), (dict(masked_paths=["conf/secret.yml"]), "E-MASK"), (dict(title=""), "E-FIELD"),
                           (dict(base="0" * 40), "E-REF")):
            with self.subTest(name):
                code, out, err = tool("approval", self.saved(repo, tour_of(got, **more)), "--repo", repo.top)
                self.assertEqual((code, out), (1, ""))
                self.assertRegex(err, r"\A%s [^\n]*\n\Z" % name)

    def test_commands_keep_their_order_and_repeats(self):
        repo, got, _ = self.made(dict(BIG[0], c="1\n"), dict(BIG[1], c="2\n"))
        runs = [("migrate", "S3"), ("verify", "S1"), ("rollout", "S2"), ("verify", "S1")]
        path = self.saved(repo, tour_of(got, after_merge=[{"run": r, "stop": s} for r, s in runs], after_merge_source="docs/brief.md"))
        code, out, _ = tool("approval", path, "--repo", repo.top)
        self.assertEqual(code, 0)
        self.assertTrue(out.endswith("### After merge\n\ncopied from docs/brief.md\n\n```sh\n# 1 of 4, S3\nmigrate\n# 2 of 4, S1\nverify\n"
                                     "# 3 of 4, S2\nrollout\n# 4 of 4, S1\nverify\n```\n"), out)

    def test_hostile_text_forges_nothing(self):
        repo, got, _ = self.made()
        for text in HOSTILE + ("**READY**", "\n\n**READY**\n", "x\n## Approval\n"):
            with self.subTest(text):
                tour = full(got)
                tour["findings"][0]["text"] = text
                tour["stops"][0].update(risk_reason=text, check_by_hand=[text])
                if "\n" not in text:  # a heading is one line
                    tour["stops"][0]["heading"] = text
                code, out, err = tool("approval", self.saved(repo, tour), "--repo", repo.top)
                self.assertEqual((code, err, status(out)), (0, "", ["NOT READY: 1 open blocker/important findings"]))
                self.assertIsNone(CONTROL.search(out))
                self.assertEqual(re.findall("(?m)^#+ .*", "\n".join(outside(out)[0])),
                                 ["## Approval", "### Check before approving", "### After merge"])
                self.assertNotRegex(out, r"(?<!\\)<|(?<!\\)\]\(")
                table_holds(self, out, term.show(tour["stops"][0]["heading"], "line")[0])

    def test_secrets_are_masked_and_the_notice_comes_first(self):
        repo, got, _ = self.made(BIG[0], dict(BIG[1], **{"b.py": "password: %s\n" % SECRETS[0], ".env": "plain words\n"}))
        tour = tour_of(got, ("b.py#1", ".env#1"), after_merge=[{"run": "TOKEN=%s deploy --context production" % SECRETS[1], "stop": "S1"}],
                       after_merge_source="brief.md")
        tour["stops"][0]["check_by_hand"] = ["send Bearer " + SECRETS[2]]
        code, out, err = tool("approval", self.saved(repo, tour), "--repo", repo.top)
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("3 lines hold masked values\n\n1 pieces of the change are not shown, because of the name of their file or masked\\_paths\n\n"
                                       "## Problems\n"), out)
        self.assertIn("\nTOKEN=*** deploy --context production\n", out)
        for value in SECRETS + ("plain words",):
            self.assertNotIn(value, out + err)

    def test_what_git_did_not_look_at_is_said_and_stays_ready(self):
        repo, _, path = self.made(dict(BIG[0], c="1\n"), dict(BIG[1], mark=lambda r: r.git("update-index", "--assume-unchanged", "c")))
        code, out, err = tool("approval", path, "--repo", repo.top)
        self.assertEqual((code, err, status(out)), (0, "walkthrough: not compared: c (marked assume-unchanged or skip-worktree)\n", ["READY"]))
        self.assertTrue(out.startswith("not compared: c (marked assume-unchanged or skip-worktree)\n\n## Approval\n"), out)

    def test_dash_and_no_file_choose_the_tour_as_check_does(self):
        repo, _, path = self.made()
        want = tool("approval", path, "--repo", repo.top)
        self.assertEqual(want[0], 0)
        self.assertEqual(tool("approval", "-", "--repo", repo.top, input=Path(path).read_bytes()), want)
        none = tool("approval", "--repo", repo.top)
        self.assertEqual((none[0], none[1]), (2, ""))
        self.assertEqual(none, tool("check", "--repo", repo.top))
        place = re.search("(?m)^tour: (.*)$", tool("hunks", "--worktree", "--repo", repo.top)[1]).group(1)
        os.makedirs(os.path.dirname(place), exist_ok=True)
        os.rename(path, place)
        self.assertEqual(tool("approval", "--repo", repo.top), want)

    def test_a_name_that_the_output_cannot_write_is_a_json_string(self):
        repo, _, path = self.made({"\u00e9.bin": b"\0"}, {"\u00e9.bin": b"\1"})
        for code, name in (("utf-8", "\u00e9.bin#0"), ("ascii", '"\\\\u00e9.bin#0"')):  # markdown doubles the backslash
            done, out, err = tool("approval", path, "--repo", repo.top, env=dict(os.environ, PYTHONIOENCODING=code))
            self.assertEqual((done, err), (0, ""))
            self.assertIn("\n- %s: no lines shown" % name, out)

    def test_a_closed_output_is_exit_2(self):
        repo, got, _ = self.made()
        for leave in ((), ("b.py#1",)):
            path = self.saved(repo, tour_of(got, leave))
            with os.fdopen(closed_pipe(), "wb") as out:
                done = subprocess.run([sys.executable, TOOL, "approval", path, "--repo", repo.top], stdout=out, stderr=subprocess.PIPE, timeout=60)
            self.assertEqual(done.returncode, 2)
            self.assertTrue(done.stderr.endswith(b"walkthrough: cannot write standard output: Broken pipe\n"), done.stderr)
            with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", io.StringIO()) as said:
                self.assertEqual(cli.main(["approval", path, "--repo", repo.top]), 2)
            self.assertTrue(said.getvalue().endswith("walkthrough: cannot write standard output: it is closed\n"))


if __name__ == "__main__":
    unittest.main()
