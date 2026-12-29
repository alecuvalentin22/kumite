import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import datetime
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import waits  # noqa: E402

NOW = datetime.datetime(2026, 3, 4, 12, 0)
AGENT = "- a1 - U1 - waits on: report - result lands in: r.md"
GOOD = AGENT + " - deadline: 2026-03-04 12:01"
LATE = AGENT + " - deadline: 2026-03-04 11:59"
WAIT = "- Wait: the owner - since: 2026-03-01 09:00 - deadline: %s - then: ask again"
OK = "ok: waits: %d; each has a deadline and none has passed\n"


def run_tool(*argv, now=NOW):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = waits.main([str(arg) for arg in argv], now=now)
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.make("a")

    def make(self, name, text=None):
        folder = self.root / name
        folder.mkdir()
        if text is not None:
            (folder / "next.md").write_bytes(text.encode("utf-8"))
        return folder

    def look(self, *lines):
        (self.folder / "next.md").write_bytes("\n".join(lines).encode("utf-8"))
        return run_tool(self.folder)

    def line(self, number, reason, text):
        return "%s: next.md line %d: %s: %s\n" % (self.folder, number, reason, text)


class FormTests(Base):
    def test_every_wait_with_a_time_ahead_is_0_and_says_how_many(self):
        self.assertEqual(self.look("# Next: a", "", "Running agents (one line each; \"none\" if empty):", GOOD, GOOD, "",
                                   WAIT % "2026-03-05 00:00"), (0, OK % 3, ""))

    def test_a_passed_deadline_is_3_with_folder_line_since_when_and_text(self):
        self.assertEqual(self.look("Running agents:", GOOD, LATE),
                         (3, self.line(3, "late since 2026-03-04 11:59", LATE[2:]), ""))
        wait = WAIT % "2026-03-03 10:00"
        self.assertEqual(self.look("", wait), (3, self.line(2, "late since 2026-03-03 10:00", wait[2:]), ""))

    def test_a_deadline_exactly_now_has_passed(self):
        text = AGENT + " - deadline: 2026-03-04 12:00"
        self.assertEqual(self.look("Running agents:", text)[0], 3)
        self.assertEqual(run_tool(self.folder, now=NOW - datetime.timedelta(seconds=1))[0], 0)

    def test_the_local_clock_is_used_when_no_time_is_given(self):
        self.look("Running agents:", GOOD)
        for minute, want in ((0, 0), (2, 3)):
            clock = mock.Mock(wraps=datetime.datetime)
            clock.now.return_value = datetime.datetime(2026, 3, 4, 12, minute)
            clock.strptime = datetime.datetime.strptime
            with self.subTest(minute=minute), mock.patch.object(waits.datetime, "datetime", clock), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(waits.main([str(self.folder)]), want)
                clock.now.assert_called_once_with()          # no time zone: local time

    def test_no_deadline_is_1(self):
        for text in (AGENT, "- a1", AGENT + " - deadline:", AGENT + " - deadline: <YYYY-MM-DD HH:MM>",
                     "- Wait: the owner - since: 2026-03-01 09:00 - then: ask", WAIT % "<YYYY-MM-DD HH:MM>"):
            with self.subTest(text=text):
                self.assertEqual(self.look("Running agents:", text), (1, self.line(2, "no deadline", text[2:]), ""))

    def test_a_deadline_that_cannot_be_read_is_1(self):
        for value in ("tomorrow", "2026-02-30 10:00", "2026-03-05", "2026-3-5 10:00", "2026-03-05 10:00 or later",
                      "2026-03-05 24:00", "2026-03-05T10:00"):
            text = AGENT + " - deadline: " + value
            with self.subTest(value=value):
                self.assertEqual(self.look("Running agents:", text), (1, self.line(2, "deadline cannot be read", text[2:]), ""))
        two = GOOD + " - deadline: 2026-03-04 10:00"
        self.assertEqual(self.look("Running agents:", two)[:2], (1, self.line(2, "deadline cannot be read (more than one)", two[2:])))

    def test_1_goes_before_3_and_both_lines_are_printed(self):
        for lines in ((LATE, AGENT), (AGENT, LATE)):
            with self.subTest(lines=lines):
                code, out, _ = self.look("Running agents:", *lines)
                self.assertEqual((code, len(out.splitlines())), (1, 2))

    def test_the_text_is_cut_and_control_characters_are_escaped(self):
        head = "- a1\x1b[31m\u2028\u202e\x0b"
        code, out, _ = self.look("Running agents:", head + "x" * 200)
        self.assertEqual(code, 1)
        shown = "a1\\x1b[31m\\u2028\\u202e\\x0b" + "x" * (120 - len(head) + 2) + "...\n"
        self.assertEqual(out, self.line(2, "no deadline", shown[:-1]))
        exact = "- " + "y" * 120
        self.assertEqual(self.look("Running agents:", exact)[1], self.line(2, "no deadline", "y" * 120))

    def test_a_deadline_behind_the_cut_still_counts(self):
        self.assertEqual(self.look("Running agents:", "- a1 - " + "x" * 200 + " - deadline: 2026-03-04 12:01")[0], 0)


class PartTests(Base):
    """Which list items are a running agent's line."""

    def count(self, *lines):
        """The numbers of the lines that are listed as a wait; none of them has a deadline."""
        out = self.look(*lines)[1]
        return [int(line.split("next.md line ")[1].split(":")[0]) for line in out.splitlines() if "no deadline" in line]

    def test_none_is_no_wait(self):
        for lines in (("Running agents: none",), ("Running agents:", "none"), ("Running agents:", "- none"),
                      ("## Running agents", "", "None."), ("Running agents (one line each; \"none\" if empty):", "- none"),
                      ("Running agents: none", "", "- the next step"), ("Running agents:", "- none", "", "- the next step")):
            with self.subTest(lines=lines):
                self.assertEqual(self.look(*lines), (0, OK % 0, ""))

    def test_each_item_but_none_is_an_agents_line(self):
        self.assertEqual(self.count("Running agents:", "- a1", "* a2", "1. a3", "  - a4"), [2, 3, 4, 5])
        self.assertEqual(self.count("Running agents:", "", "- a1", "", "- a2"), [3, 5])
        self.assertEqual(self.count("Running agents:", "1. a1", "", "2. a2"), [2, 4])
        self.assertEqual(self.count("running agents (leads: x.md):", "- a1"), [2])
        self.assertEqual(self.count("**Running agents:**", "- a1"), [2])
        self.assertEqual(self.count("Running agents: a1 - U1"), [1])

    def test_a_heading_holds_up_to_the_next_heading_of_its_level(self):
        self.assertEqual(self.count("## Running agents", "Two of them.", "", "- a1", "", "Also:", "", "1. a2", "### More", "- a3",
                                    "## Next", "- step"), [4, 8, 10])

    def test_a_plain_line_holds_up_to_other_text_behind_its_list(self):
        self.assertEqual(self.count("Running agents:", "- a1", "", "1. first step", "- part of it"), [2])
        self.assertEqual(self.count("Running agents:", "- a1", "", "Next step:", "- do it"), [2])
        self.assertEqual(self.count("Running agents:", "- a1", "# Next", "- do it"), [2])
        self.assertEqual(self.count("Running agents:", "- a1", "  on two lines", "- a2"), [2, 4])

    def test_an_item_elsewhere_is_no_wait_but_a_wait_line_is_one_anywhere(self):
        self.assertEqual(self.count("- a step", "- Wait: x", "", "Running agents:", "- Wait: y", "- a1", "", "Next:", "  - Wait: z", "- b"),
                         [2, 5, 6, 9])

    def test_line_numbers_are_those_of_an_editor(self):
        for end in ("\n", "\r\n", "\r"):
            with self.subTest(end=end):
                (self.folder / "next.md").write_bytes(("\ufeffRunning agents:" + end + "- a\x0c1" + end + "- a2" + end).encode("utf-8"))
                self.assertEqual(run_tool(self.folder)[1],
                                 self.line(2, "no deadline", "a\\x0c1") + self.line(3, "no deadline", "a2"))

    def test_the_template_has_a_deadline_field_and_is_not_taken_as_filled(self):
        text = (ROOT / "examples" / "focus" / "next.md").read_text(encoding="utf-8")
        self.assertEqual(self.count(*text.splitlines()), [13, 14])
        filled = text.replace("deadline: <YYYY-MM-DD HH:MM>", "deadline: 2026-03-05 10:00")
        self.assertEqual(self.look(*filled.splitlines()), (0, OK % 2, ""))


class FolderTests(Base):
    def test_no_next_md_is_0_only_before_the_start(self):
        missing = "waits: cannot read %s: it is not there" % (self.folder / "next.md")
        code, out, err = run_tool(self.folder)
        self.assertEqual((code, out), (2, ""))
        self.assertIn(missing, err)
        (self.folder / "charter.md").write_text("x", encoding="utf-8")
        self.assertEqual(run_tool(self.folder),
                         (0, "%s: no next.md and no log.md: not begun, 0 waits\n%s" % (self.folder, OK % 0), ""))
        (self.folder / "log.md").write_text("x", encoding="utf-8")
        code, out, err = run_tool(self.folder)
        self.assertEqual((code, out), (2, ""))
        self.assertIn(missing, err)

    def test_what_cannot_be_read_is_2(self):
        path = self.folder / "next.md"
        (self.folder / "charter.md").write_text("x", encoding="utf-8")
        self.assertEqual(run_tool(self.root / "gone")[:2], (2, ""))
        self.assertEqual(run_tool(self.folder / "charter.md")[:2], (2, ""))
        path.symlink_to(self.root / "gone.md")
        self.assertEqual(run_tool(self.folder)[:2], (2, ""))
        path.unlink()
        path.mkdir()
        self.assertEqual(run_tool(self.folder)[:2], (2, ""))
        path.rmdir()
        path.write_bytes(b"Running agents:\n- a\xff\n")
        self.assertEqual(run_tool(self.folder)[:2], (2, ""))

    def test_every_folder_is_listed_and_2_goes_before_1(self):
        bad, late = self.make("b", "Running agents:\n" + AGENT), self.make("c", LATE.replace("- a1", "- Wait: a1"))
        good = self.make("d", "Running agents:\n" + GOOD)
        self.assertEqual(run_tool(good, late)[0], 3)
        self.assertEqual(run_tool(late, bad, good)[0], 1)
        code, out, err = run_tool(self.folder, bad, late)
        self.assertEqual((code, len(err.splitlines())), (2, 1))
        self.assertEqual([line.split(": ")[0] for line in out.splitlines()], [str(bad), str(late)])
        self.assertEqual(run_tool(good, good), (0, OK % 2, ""))

    def test_usage_is_2(self):
        self.assertEqual(run_tool()[:2], (2, ""))
        self.assertEqual(run_tool("--all", self.folder)[:2], (2, ""))

    def test_a_stdout_that_takes_no_text_is_2(self):
        self.look("Running agents:", GOOD)
        with mock.patch.object(sys, "stdout", None):
            self.assertEqual(waits.main([str(self.folder)], now=NOW), 2)

    def test_it_runs_as_a_command_and_writes_nothing(self):
        self.look("Running agents:", AGENT)
        def state():
            return [(str(path), path.stat().st_mtime_ns) for path in sorted(self.root.rglob("*"))]
        before = state()
        done = subprocess.run([sys.executable, str(ROOT / "tools" / "waits.py"), str(self.folder)], cwd=str(self.root),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual((done.returncode, done.stderr), (1, b""))
        self.assertEqual(state(), before)


if __name__ == "__main__":
    unittest.main()
