import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import datetime
import io
import re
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
OK = "ok: waits: %d; each has a deadline and none has passed; only the two forms are read, a wait in free text is not seen\n"
NONE = "Running agents: none"


class Clock(datetime.datetime):
    """It is 12:00 here and 10:00 UTC."""
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 3, 4, 12, 0) if tz is None else cls.utcnow().replace(tzinfo=tz)

    @classmethod
    def utcnow(cls):
        return cls(2026, 3, 4, 10, 0)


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
        self.assertEqual(self.look(NONE, wait), (3, self.line(2, "late since 2026-03-03 10:00", wait[2:]), ""))

    def test_a_deadline_exactly_now_has_passed(self):
        text = AGENT + " - deadline: 2026-03-04 12:00"
        self.assertEqual(self.look("Running agents:", text)[0], 3)
        self.assertEqual(run_tool(self.folder, now=NOW - datetime.timedelta(seconds=1))[0], 0)

    def test_the_local_clock_is_used_when_no_time_is_given(self):
        late = AGENT + " - deadline: 2026-03-04 11:00"            # late here, ahead in UTC
        self.look("Running agents:", GOOD, late)
        with mock.patch.object(waits.datetime, "datetime", Clock):
            self.assertEqual(run_tool(self.folder, now=None), (3, self.line(3, "late since 2026-03-04 11:00", late[2:]), ""))

    def test_the_clock_is_read_once_and_goes_on(self):
        self.look("Running agents:", GOOD)
        for minute, want in ((0, 0), (2, 3)):
            clock = mock.Mock(wraps=datetime.datetime)
            clock.now.return_value = datetime.datetime(2026, 3, 4, 12, minute)
            clock.strptime = datetime.datetime.strptime
            with self.subTest(minute=minute), mock.patch.object(waits.datetime, "datetime", clock):
                self.assertEqual(run_tool(self.folder, now=None)[0], want)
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
        reasons = {LATE: "late since 2026-03-04 11:59", AGENT: "no deadline"}
        for lines in ((LATE, AGENT), (AGENT, LATE)):
            with self.subTest(lines=lines):
                want = "".join(self.line(number, reasons[text], text[2:]) for number, text in enumerate(lines, 2))
                self.assertEqual(self.look("Running agents:", *lines), (1, want, ""))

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

    def test_running_agents_counts_inside_markdown_marks_in_any_case(self):
        for mark in ("__", "**", "_", "*", "`", "***", "**`"):
            for words in ("Running agents", "RUNNING AGENTS", "running Agents"):
                for line in ("## %s%s%s", "%s%s%s", "%s%s%s:", "%s%s:%s"):
                    line = line % (mark, words, mark[::-1])
                    with self.subTest(line=line):
                        self.assertEqual(self.look(line, "- a1"), (1, self.line(2, "no deadline", "a1"), ""))
                        self.assertEqual(self.look(line, "none"), (0, OK % 0, ""))
        for line in ("**Running** agents:", "Running `agents`:"):
            self.assertEqual(self.look(line, "- a1"), (1, self.line(2, "no deadline", "a1"), ""))
        self.assertEqual(self.look("`Running agents:` none"), (0, OK % 0, ""))

    def test_no_running_agents_part_is_1(self):
        line = '%s: next.md: no "Running agents" part\n' % self.folder
        for lines in ((), ("# Next: a", "", "Running: a1, a2"), ("Running agentsmith:", "- none"), ("The running agents: a1",),
                      (WAIT % "2026-03-05 00:00",)):
            with self.subTest(lines=lines):
                self.assertEqual(self.look(*lines), (1, line, ""))
        late = WAIT % "2026-03-03 10:00"
        self.assertEqual(self.look(late), (1, line + self.line(1, "late since 2026-03-03 10:00", late[2:]), ""))

    def test_a_wait_in_free_text_is_not_seen_and_the_answer_says_so(self):
        self.assertEqual(self.look(NONE, "", "run45 (pid 1) waits for the slot", "- a wait on its next line"),
                         (0, OK % 0, ""))

    def test_a_heading_holds_up_to_the_next_heading_of_its_level(self):
        self.assertEqual(self.count("## Running agents", "Two of them.", "", "- a1", "", "Also:", "", "1. a2", "### More", "- a3",
                                    "## Next", "- step"), [4, 8, 10])
        self.assertEqual(self.count("## Running agents", "- a1", "# Next", "- step"), [2])

    def test_running_agents_inside_a_headings_part_does_not_end_it(self):
        for inner in ("### `Running agents`", "###### Running agents: none", "Running agents:", "Running agents: none"):
            with self.subTest(inner=inner):
                self.assertEqual(self.count("## Running agents", inner, "", "### Remote", "- a1", "## Next", "- step"), [5])
        self.assertEqual(self.count("## Running agents", "Running agents: none", "", "- a1"), [4])
        self.assertEqual(self.count("## Running agents", "# Running agents", "## Remote", "- a1"), [4])      # above: a new part
        self.assertEqual(self.count("## Running agents", "## Running agents", "### Remote", "- a1", "## Next", "- step"), [4])

    def test_a_plain_line_holds_up_to_the_next_such_line_or_heading(self):
        self.assertEqual(self.count("Running agents:", "- a1", "Running agents: none", "", "- step"), [2])
        self.assertEqual(self.count("Running agents: none", "## Running agents", "### Remote", "- a1"), [4])

    def test_a_plain_line_holds_up_to_a_heading_of_any_level(self):
        for head in ("# Next", "###### Next"):
            with self.subTest(head=head):
                self.assertEqual(self.count("Running agents:", "- a1", head, "- step"), [2])
                self.assertEqual(self.count("Running agents:", "Two:", "", "Here:", "- a1", head, "- step"), [5])

    def test_behind_none_a_plain_line_holds_up_to_the_next_blank_line(self):
        self.assertEqual(self.count("Running agents:", "- none", "- a1", "", "- a2", "", "Next:", "- step"), [3, 5])
        self.assertEqual(self.count(NONE, "- Wait: x", "", "- step"), [2])
        self.assertEqual(self.count(NONE, "", "  - step", "1. step"), [])

    def test_behind_its_list_and_a_blank_line_only_indented_text_and_items_go_on(self):
        self.assertEqual(self.count("Running agents:", "- a1", "", "  more of a1", "- a2"), [2, 5])
        self.assertEqual(self.count("Running agents:", "- a1", "more of a1", "- a2"), [2, 4])
        self.assertEqual(self.count("Running agents:", "- a1", "", "Next:", "", "- step"), [2])
        self.assertEqual(self.count("Running agents:", "- Wait: x", "", "Next:", "- step"), [2])

    def test_a_numbered_item_ends_bullets_and_goes_on_with_numbers(self):
        self.assertEqual(self.count("Running agents:", "- a1", "", "1. step", "2. step"), [2])
        self.assertEqual(self.count("Running agents:", "1. a1", "", "2. a2", "", "- a3"), [2, 4, 6])
        self.assertEqual(self.count("Running agents:", "- a1", "1. a2"), [2, 3])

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
        lines = text.splitlines()
        self.assertEqual(self.count(*lines), [13, 14])
        when = "<YYYY-MM-DD HH:MM>"
        self.assertRegex(lines[12], "^- <address[^>]*> - <unit> - waits on: <[^>]+> - result lands in: <[^>]+> - deadline: %s$" % when)
        self.assertRegex(lines[13], "^- Wait: <[^>]+> - since: %s - deadline: %s - then: <[^>]+>$" % (when, when))
        self.assertEqual(self.count("Running agents:", lines[12], "", "Next:", lines[12], lines[13]), [2, 6])      # each by its own form
        filled = text.replace("deadline: <YYYY-MM-DD HH:MM>", "deadline: 2026-03-05 10:00")
        self.assertEqual(self.look(*filled.splitlines()), (0, OK % 2, ""))
        self.assertEqual(len(re.findall("deadline: 2026-03-05 10:00", filled)), 2)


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

    def test_a_folder_that_has_not_begun_needs_a_charter_that_can_be_read(self):
        charter = self.folder / "charter.md"
        def refused():
            code, out, err = run_tool(self.folder)
            self.assertEqual((code, out), (2, ""))
            self.assertTrue(err.startswith("waits: cannot read %s: " % charter), err)
        charter.symlink_to(self.root / "gone.md")
        refused()
        charter.unlink()
        charter.mkdir()
        refused()
        charter.rmdir()
        charter.write_bytes(b"\xff")
        refused()
        charter.write_bytes(b"")
        self.assertEqual(run_tool(self.folder)[0], 0)
        if os.name != "nt" and os.geteuid() != 0:
            charter.chmod(0)
            refused()

    @unittest.skipIf(os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0, "the mode of a folder stops nobody")
    def test_a_folder_that_cannot_be_listed_is_2(self):
        self.look(NONE)
        self.addCleanup(self.folder.chmod, 0o755)
        for mode in (0o111, 0o444, 0):
            with self.subTest(mode=oct(mode)):
                self.folder.chmod(mode)
                code, out, err = run_tool(self.folder)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err.startswith("waits: cannot read %s" % self.folder), err)
        self.folder.chmod(0o555)
        self.assertEqual(run_tool(self.folder)[0], 0)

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
        bad, late = self.make("b", "Running agents:\n" + AGENT), self.make("c", NONE + "\n" + LATE.replace("- a1", "- Wait: a1"))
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

    def test_the_help_says_what_is_not_seen(self):
        with contextlib.redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as end:
            waits.main(["--help"])
        self.assertEqual(end.exception.code, 0)
        self.assertIn("Only these two forms are read: a wait written in free text is not seen.", out.getvalue())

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
