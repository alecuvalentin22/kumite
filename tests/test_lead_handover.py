import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import argparse
import ast
import contextlib
import functools
import hashlib
import io
import itertools
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import focus_check  # noqa: E402
import focus_doctor  # noqa: E402
import lead_handover  # noqa: E402

SOURCE = ROOT / "tools" / "lead_handover.py"
SECRET = "words-of-the-log"
HAND_BACK = "- Intent: lead | run: write HANDED-BACK | at: focus@0123abc | files: HANDED-BACK | stop: marker written"
LOG = ("# Log: f\n\n"
       "## 1 - 2026-12-22 10:00\n\n- Done: " + SECRET + "\n- Intent: lead | run: git status | at: r@0123abc"
       " | files: none | stop: exit\n\n"
       "## 2 - 2026-12-22 10:05\n\n- Result: pass - ok | new files: as listed (intent 1)\n\n"
       "## 12 - 2026-12-22 10:10\n\n" + HAND_BACK + "\n")
COUNT = LOG.count("\n")
TWO = LOG.replace("(intent 1)\n", "(intent 1)\n" + HAND_BACK + "\n")      # entry 2 closed an earlier hand-back
NEXT = "# Next\n"
STATES = lead_handover.STOP_STATES
NO_RESULT_CODES = ("124", "129", "130", "137", "143", "200", "255")
OTHER_CODES = ("0", "1", "123", "125", "128")


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def run_tool(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = lead_handover.main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


def entry(number, *lines, head=""):
    return "## %d - 2026-12-23 09:00%s\n\n%s\n" % (number, head and " " + head, "\n".join(lines))


def fix(number, *lines, marker=12):
    """A correction entry of the marker."""
    return entry(number, "- Correction: written after hand-back %d, writer not known" % marker, *lines)


def late(first, last):
    return "- Late lines: %d-%d" % (first, last)


def field(name, state):
    """The line of a wait for a field that names what may run."""
    return ("marker: field %s %s: read HANDED-BACK yourself and wait for all that it names; if you cannot tell what it "
            "names, tell the owner: only the owner's word ends this wait" % (name, state))


FORM = field("x", "y").replace("field x y", "not in the form of `mark`")


def ask(agent, text):
    """The line of a wait for an agent whose state is not known."""
    return ("agent %s: %s: read its state from the harness or the end of its transcript and call again with --task; if it "
            "cannot be read, only the owner can say that it ended (--task=%s=ended)" % (agent, text, agent))


def no_exit(agent, answer, rest=""):
    """The line for a filled answer file with no `.exit` file beside it."""
    return "recover: %s: the answer file is filled, but there is no file %s.exit: the end is not shown%s" % (agent, answer, rest)


UNKNOWN = "answer file not known and no state given"
NO_EXIT = "no state given and no completed .exit file"
NO_STATE = "its state cannot be read"
WAITS = ("agents", "processes", "entry number")     # a field that names what may run


def there(path):
    """Whether `path` is there. Any other error comes out: it does not show that nothing is there."""
    try:
        os.lstat(str(path))
    except FileNotFoundError:
        return False
    return True


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="lead-handover-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.focus = self.tmp / "focus"
        self.focus.mkdir()
        self.log = self.focus / "log.md"
        self.inbox = self.focus / "inbox.md"
        self.marker = self.focus / "HANDED-BACK"
        self.write("log.md", LOG, -100)
        self.write("next.md", NEXT, -100)
        self.pids = {}      # pid -> answer of read_ps; no real process is asked unless a test says so
        self.asked = []
        patcher = mock.patch.object(lead_handover, "read_ps", self.fake_ps)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.real_ps = patcher.temp_original

    def fake_ps(self, pid):
        self.asked.append(pid)
        return self.pids.get(pid, ("ended", None))

    def write(self, name, text, age=0):
        """A file of the folder; `age` seconds from now is its modification time."""
        path = self.focus / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        os.utime(str(path), (time.time() + age, time.time() + age))
        return path

    def at(self, name, text, clock):
        """A file whose modification time is `clock` on the day of the stop lines."""
        stamp = time.mktime(time.strptime("2026-12-22 " + clock, "%Y-%m-%d %H:%M"))
        os.utime(str(self.write(name, text)), (stamp, stamp))

    def mark_text(self, agents=("agents: none",), processes=("processes: none",), number=12, count=COUNT, digest=None,
                  result=None):
        return "\n".join(["Kit: 0.1.9", "Time: 2026-12-22 10:11",
                          "Log: entry %d, %d lines, sha256 %s" % (number, count, digest or sha(LOG))]
                         + list(agents) + list(processes)
                         + [result or "Result: handed back | new files: as listed (intent %d)" % number]) + "\n"

    def put_marker(self, text=None, name="HANDED-BACK", **kw):
        return self.write(name, text if text is not None else self.mark_text(**kw), -50)

    def append(self, text):
        self.write("log.md", self.log.read_text(encoding="utf-8") + text)

    def stop_line(self, *parts, number=12, word="old lead stopped", lead="stopped"):
        old = self.inbox.read_text(encoding="utf-8") if self.inbox.exists() else ""
        line = "%s %d: %s" % (word, number, "; ".join(["2026-12-22 10:20 L1 " + lead] + list(parts)))
        self.write("inbox.md", old + line + "\n")

    def check(self, *argv, saved=None):
        code, out, err = run_tool("check", "--focus", self.focus, "--saved", saved or "%d:%s" % (COUNT, sha(LOG)), *argv)
        self.assertNotIn(SECRET, out + err)
        if code == 2:
            self.assertNotIn("YES", out)
            self.assertTrue(err)
        return code, self.answers(out), out, err

    def answers(self, out):
        return tuple(re.findall(r"^(?:stop the old lead|next lead can work): (.*)$", out, re.M))

    def reasons(self, out, which):
        """The lines below one of the two answers."""
        found, on = [], False
        for line in out.splitlines():
            if not line.startswith("  "):
                on = line.startswith(which)
            elif on:
                found.append(line[2:])
        return found

    def to_write(self, out):
        """The lines that `check` or `brief` prints for the log."""
        found, on = [], False
        for line in out.splitlines():
            on = line.startswith("write in log.md for ") or (on and line.startswith("  "))
            if on and line.startswith("  "):
                found.append(line[2:])
        return found

    def stop(self, *argv):
        _, answers, out, _ = self.check(*argv)
        return answers[0], self.reasons(out, "stop")

    def shown(self, *argv):
        """The lines of the marker that the notes show."""
        head = "note: marker: line: "
        return [line[len(head):] for line in self.check(*argv)[2].splitlines() if line.startswith(head)]

    def next(self, *argv, **kw):
        _, answers, out, _ = self.check(*argv, **kw)
        return answers[1], self.reasons(out, "next")


class Mark(Base):
    def mark(self, *argv):
        return run_tool("mark", "--focus", self.focus, "--kit", "0.1.9", *argv)

    def refused(self, *argv):
        code, out, err = self.mark(*argv)
        self.assertEqual((code, out), (1, ""), err)
        self.assertTrue(err.startswith("refused: "), err)
        return err

    def test_a_marker_with_nothing_running(self):
        code, out, err = self.mark()
        self.assertEqual((code, err), (0, ""))
        self.assertRegex(out.splitlines()[1], r"^Time: \d{4}-\d\d-\d\d \d\d:\d\d$")
        self.assertEqual(re.sub("Time: .*", "Time: 2026-12-22 10:11", out), self.mark_text())
        stamp = time.mktime(time.strptime(out.splitlines()[1], "Time: %Y-%m-%d %H:%M"))
        self.assertLess(abs(time.time() - stamp), 130)

    def test_agents_processes_and_undeclared(self):
        self.pids = {"77": ("running", "sh gate | tee x"), "78": ("running", "b")}
        code, out, err = self.mark("--agent", "a1=/x/a=1.txt", "a2=no-file", "--agent", "a3=r.txt",
                                   "--process", "77=/x/gate.log", "--process", "78=b.log", "--undeclared", "p1", "p 2")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.splitlines()[3:], [
            "agents:", "- agent a1: /x/a=1.txt", "- agent a2: no file", "- agent a3: r.txt",
            "processes:", "- pid 77: sh gate | tee x | /x/gate.log", "- pid 78: b | b.log",
            "Result: handed back | new files: undeclared: p1, p 2 (intent 12)"])

    def test_refusals_of_the_log(self):
        for text, why in ((LOG.replace(HAND_BACK, "- Done: x"), "exactly one Intent"),
                          (LOG + HAND_BACK + "\n", "exactly one Intent"),
                          (LOG.replace(" | at: focus@0123abc | files: HANDED-BACK | stop: marker written", ""),
                           "the last Intent cannot be read: missing part"),
                          (LOG.replace("write HANDED-BACK", "write HANDED-BACK now"), "not `write HANDED-BACK`"),
                          (LOG + entry(13, "- Done: x"), "exactly one Intent"),
                          (LOG[:-1], "line feed"), ("", "exactly one Intent")):
            with self.subTest(why=why):
                self.write("log.md", text)
                self.assertIn(why, self.refused())

    def test_refusals_of_the_values(self):
        self.pids = {"5": ("running", "x")}
        for argv, why in ((["--process", "6=o"], "pid 6 does not run"),
                          (["--agent", "a\nb=x"], "agent id is not one word"),
                          (["--agent", "a:b=x"], "agent id is not one word"),
                          (["--agent", "agent;blue=x"], "agent id is not one word"),
                          (["--agent", "a b=x"], "agent id is not one word"),
                          (["--agent", "\u00e91=x"], "agent id is not one word"),
                          (["--agent", "a=x\ny"], "answer file"), (["--agent", "a=x | y"], "answer file"),
                          (["--process", "5=x\ny"], "output file"), (["--process", "5=x | y"], "output file"),
                          (["--undeclared", "x\ny"], "undeclared path"), (["--undeclared", "x | y"], "undeclared path"),
                          (["--agent", "a=x/../y"], "answer file"), (["--agent", "a=.."], "answer file"),
                          (["--agent", "a= x"], "answer file"), (["--agent", "a=x\u00a0"], "answer file"),
                          (["--process", "5=../x"], "output file"), (["--process", "5=x "], "output file"),
                          (["--undeclared", "x/.."], "undeclared path"), (["--undeclared", "\tx"], "undeclared path"),
                          (["--agent", "a1= "], "answer file"), (["--agent", "a1=\u00a0"], "answer file"),
                          (["--process", "5= "], "output file"), (["--process", "5=\t"], "output file"),
                          (["--undeclared", " "], "undeclared path"), (["--undeclared", "x", "\n"], "undeclared path"),
                          (["--agent", " =x"], "agent id is not one word"),
                          (["--agent", "a=x", "a=y"], "agent id is given twice"),
                          (["--process", "5=x", "5=y"], "pid is given twice")):
            with self.subTest(argv=argv):
                self.assertIn(why, self.refused(*argv))

    def test_odd_white_space_or_a_control_character_in_an_id_or_a_path_is_refused(self):
        self.pids = {"5": ("running", "x")}
        for odd in ("\t", "\u00a0", "\u2028", "\x1b"):
            for argv, why in ((["--agent", "a%s1=x" % odd], "agent id is not one word"),
                              (["--agent", "a1=x%sy" % odd], "answer file"),
                              (["--process", "5=x%sy" % odd], "output file"),
                              (["--undeclared", "x%sy" % odd], "undeclared path")):
                with self.subTest(argv=argv):
                    self.assertIn(why, self.refused(*argv))

    def test_the_separator_is_refused_in_an_undeclared_path_only(self):
        for path in ("out/Review, final.txt", "out/Review, .., final.txt"):
            with self.subTest(path=path):
                self.assertIn("undeclared path holds `, `", self.refused("--undeclared", path))
        self.pids = {"5": ("running", "x")}
        code, out, err = self.mark("--agent", "a1=out/Review, final.txt", "--process", "5=out/gate, 1.log",
                                   "--undeclared", "a,b", "c")
        self.assertEqual((code, err), (0, ""))
        for line in ("- agent a1: out/Review, final.txt", "- pid 5: x | out/gate, 1.log",
                     "Result: handed back | new files: undeclared: a,b, c (intent 12)"):
            self.assertIn(line, out.splitlines())
        # a comma with no space after it separates nothing
        code, out, err = self.mark("--undeclared", "out/Review,..,final.txt", "out/a,,b")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Result: handed back | new files: undeclared: out/Review,..,final.txt, out/a,,b (intent 12)",
                      out.splitlines())

    def test_a_value_that_would_not_be_read_back_is_refused(self):
        for argv in (["--agent", "a=no file"], ["--undeclared", "x (intent 3)"],
                     ["--agent", "a=last log entry"]):
            with self.subTest(argv=argv):
                self.assertIn("cannot be read back", self.refused(*argv))

    def test_ps_that_cannot_be_read_is_exit_2(self):
        self.pids = {"5": ("unreadable", None)}
        code, out, err = self.mark("--process", "5=o")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("pid 5", err)

    def test_the_marker_passes_focus_check(self):
        self.pids = {"5": ("running", "x")}
        for argv in ([], ["--agent", "a1=/x/a.txt", "a2=no-file", "--process", "5=o"]):
            with self.subTest(argv=argv):
                self.write("HANDED-BACK", self.mark(*argv)[1])
                checker = focus_check.Checker(self.focus)
                checker.run()
                self.assertEqual(checker.failures, [])

    def test_a_path_outside_ascii_is_found_again(self):
        self.write("caf\u00e9.txt", "done")
        self.write("caf\u00e9.txt.exit", "0")
        text = self.mark("--agent", "e1=" + str(self.focus / "caf\u00e9.txt"))[1]
        self.assertTrue(text.isascii())
        self.put_marker(text)
        self.assertEqual(self.stop("--task", "e1=ended"), ("YES", []))


class NextSize(Base):
    """The size of next.md is advice up to 6144 bytes: the marker, the answers and the exit code stay what they are.
    Above it `mark` refuses, and `check` still only says it."""
    GONE = "note: next.md: not readable, its size is not known"

    def sizes(self):
        """(the file, its note or None) for each case; the limit is in bytes."""
        yield "x" * 4096, None
        yield "x" * 4097, "note: next.md: 4097 bytes, over 4096: shorten it"
        yield "\u00e9" * 2049, "note: next.md: 4098 bytes, over 4096: shorten it"
        yield None, self.GONE

    def put(self, text):
        self.write("next.md", text or "", -100)
        if text is None:
            (self.focus / "next.md").unlink()

    def test_mark_says_it_on_stderr_and_prints_the_same_marker(self):
        # Wrong versions: the note in the marker, which is then not in its form; a refusal; characters for bytes.
        with mock.patch.object(lead_handover, "now", return_value="2026-12-22 10:11"):
            argv = ("mark", "--focus", self.focus, "--kit", "0.1.9")
            marker = run_tool(*argv)[1]
            for text, note in self.sizes():
                with self.subTest(note=note):
                    self.put(text)
                    self.assertEqual(run_tool(*argv), (0, marker, note + "\n" if note else ""))
            code, out, err = run_tool(*argv, "--undeclared", "a, b")       # still refused, with the note
            self.assertEqual((code, out, err.splitlines()[-1]), (1, "", self.GONE))

    def test_mark_refuses_a_next_md_above_the_hard_limit_and_says_what_goes_where(self):
        # Wrong versions: characters for bytes; the limit itself is refused; the note stands beside the refusal; the other reasons are lost.
        argv = ("mark", "--focus", self.focus, "--kit", "0.1.9")
        for text, refused in (("x" * 6144, None), ("x" * 6145, 6145), ("\u00e9" * 3073, 6146)):
            with self.subTest(size=len(text.encode("utf-8"))):
                self.put(text)
                code, out, err = run_tool(*argv)
                self.assertEqual((code, bool(out), len(err.splitlines())), (1, False, 1) if refused else (0, True, 1))
                self.assertTrue(err.startswith("refused: next.md: %d bytes, over 6144. " % refused if refused else "note: "), err)
        for word in ("First close the open Intent to `write HANDED-BACK`", "to an entry of log.md", "to briefs/", "leave for each a reference to where it stands"):
            self.assertIn(word, err)
        err = run_tool(*argv, "--undeclared", "a, b")[2].splitlines()
        self.assertEqual([line[:9] for line in err], ["refused: "] * 2)

    def test_the_size_is_counted_in_raw_bytes_also_of_a_file_that_is_no_utf_8(self):
        # Wrong version: a file that is no UTF-8 has no size and passes the hard limit.
        argv = ("mark", "--focus", self.focus, "--kit", "0.1.9")
        for size, code, first in ((6145, 1, "refused: next.md: 6145 bytes, over 6144. "), (6144, 0, "note: next.md: 6144 bytes, over 4096: "),
                                  (9, 0, "note: next.md: cannot be read as text")):
            with self.subTest(size=size):
                (self.focus / "next.md").write_bytes(b"\xff" * size)
                done, out, err = run_tool(*argv)
                self.assertEqual((done, bool(out)), (code, not code), err)
                self.assertTrue(err.startswith(first), err)

    def test_a_next_md_that_cannot_be_read_is_refused_by_its_size_too(self):
        # Wrong version: the size comes from an open file, so one with no read permission passes the hard limit.
        argv = ("mark", "--focus", self.focus, "--kit", "0.1.9")
        for size, code, first in ((6145, 1, "refused: next.md: 6145 bytes, over 6144. "), (9, 0, "note: next.md: cannot be read as text")):
            with self.subTest(size=size):
                self.put("x" * size)
                real = os.open

                def closed(path, *rest, **kw):
                    if str(path).endswith("next.md"):
                        raise PermissionError(13, "Permission denied")
                    return real(path, *rest, **kw)
                with mock.patch("os.open", closed):
                    done, out, err = run_tool(*argv)
                self.assertEqual((done, bool(out)), (code, not code), err)
                self.assertTrue(err.startswith(first), err)

    def test_the_refusal_names_the_undeclared_paths_in_the_result_to_write(self):
        # Wrong version: always `as listed`, so the paths are lost from the log.
        self.put("x" * 6145)
        for argv, files in (((), "as listed"), (("--undeclared", "a.md", "b c.md"), "undeclared: a.md, b c.md")):
            with self.subTest(argv=argv):
                err = run_tool("mark", "--focus", self.focus, "--kit", "0.1.9", *argv)[2]
                self.assertIn("`- Result: fail - mark refused | new files: %s (intent <its number>)`" % files, err)

    def test_a_refused_hand_back_is_closed_shortened_and_handed_back_again(self):
        # Wrong version: the first Intent stays open, and K5 fails for the next lead.
        def failures():
            checker = focus_check.Checker(self.focus)
            checker.run()
            return checker.failures
        argv = ("mark", "--focus", self.focus, "--kit", "0.1.9")
        self.write("charter.md", "# Charter\n", -100)
        self.put("x" * 6145)
        code, out, err = run_tool(*argv)
        self.assertEqual((code, out), (1, ""))
        result = re.search(r"`(- Result: [^`]*)`", err).group(1).replace("<its number>", "12")
        again = "\n" + entry(14, HAND_BACK)
        for closing, good in (("- Done: next.md shortened", False), (result, True)):
            with self.subTest(closing=closing):
                self.put("x" * 6145)
                self.write("log.md", LOG + "\n" + entry(13, closing), -90)
                self.put("# Next\n\nIntent: 14 %s\nHistory: log.md, entry 13\n" % HAND_BACK[len("- Intent: "):])
                self.append(again)
                code, out, err = run_tool(*argv)
                self.assertEqual((code, err), (0, ""))
                self.put_marker(out)
                self.assertEqual(failures(), [] if good else ["K5 Intent 12: is open at hand-back and has no `- Id:` entry"])
                if good:
                    text = self.log.read_text(encoding="utf-8")
                    saved = "%d:%s" % (text.count("\n"), sha(text))
                    self.assertEqual(self.check(saved=saved)[1][0], "YES")
                    self.stop_line(number=14)
                    self.assertEqual(self.check(saved=saved)[:2], (0, ("DONE", "YES")))

    def test_check_only_notes_a_next_md_above_the_hard_limit(self):
        # Wrong version: `check` takes the limit of `mark`, so an old lead can never be stopped.
        argv = ("check", "--focus", self.focus, "--saved", "%d:%s" % (COUNT, sha(LOG)))
        self.put_marker()
        self.stop_line()
        before = run_tool(*argv)
        self.assertEqual((before[0], self.answers(before[1])), (0, ("DONE", "YES")))
        self.put("x" * 6145)
        code, out, err = run_tool(*argv)
        at = before[1].index("left to do")      # what is left to do stands below the note
        self.assertEqual((code, out, err), (
            before[0], before[1][:at] + "note: next.md: 6145 bytes, over 4096: shorten it\n" + before[1][at:], before[2]))

    def test_a_note_that_cannot_be_written_does_not_stop_the_hand_back(self):
        # Wrong version: a closed stderr turns the exit code 0 into 2.
        for text, _ in self.sizes():
            self.put(text)
            done = subprocess.run([sys.executable, str(SOURCE), "mark", "--focus", str(self.focus), "--kit", "0.1.9"],
                                  stdout=subprocess.PIPE, preexec_fn=lambda: os.close(2))
            self.assertEqual((done.returncode, done.stdout[:4]), (0, b"Kit:"))

    def test_a_marker_that_cannot_be_printed_is_never_exit_0(self):
        # Wrong version: with both streams gone the lost marker is taken for a lost note.
        for closed, good in (((1,), False), ((1, 2), False), ((2,), True)):
            with self.subTest(closed=closed):
                done = subprocess.run([sys.executable, str(SOURCE), "mark", "--focus", str(self.focus), "--kit", "0.1.9"],
                                      preexec_fn=lambda: [os.close(fd) for fd in closed], stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE)
                self.assertEqual((done.returncode == 0, bool(done.stdout)), (good, good))

    def test_only_a_lost_note_keeps_the_exit_code(self):
        self.put("x" * 4097)
        real = lead_handover.put
        saved = "%d:%s" % (COUNT, sha(LOG))
        good, refused = ("mark", "--focus", self.focus, "--kit", "0.1.9"), ("--undeclared", "a, b")
        for argv in (good, good + refused, ("check", "--focus", self.focus, "--saved", saved)):
            code = run_tool(*argv)[0]
            for lost, want in ((lambda line: "next.md: " in line, code), (lambda line: "next.md: " not in line, 2)):
                with self.subTest(argv=argv[0], want=want), \
                        mock.patch.object(lead_handover, "put", lambda to, line: not lost(line) and real(to, line)):
                    self.assertEqual(run_tool(*argv)[0], want)

    def test_check_says_it_and_answers_the_same(self):
        for put in (lambda: None, self.put_marker, self.stop_line, lambda: self.append("late\n")):
            put()
            self.put("x")
            code, answers, out, err = self.check()
            at = out.index("left to do")
            for text, note in self.sizes():
                with self.subTest(answers=answers, note=note):
                    self.put(text)
                    self.assertEqual(self.check()[:2], (code, answers))
                    self.assertEqual(self.check()[2], out[:at] + (note + "\n" if note else "") + out[at:])


class ReadPs(Base):
    def fake(self, body):
        folder = self.tmp / "bin"
        folder.mkdir(exist_ok=True)
        (folder / "ps").write_text("#!/bin/sh\n" + body + "\n")
        (folder / "ps").chmod(0o755)
        return mock.patch.dict(os.environ, {"PATH": "%s:/usr/bin:/bin" % folder})

    def test_the_answers_of_ps(self):
        for body, want in (("exit 1", ("ended", None)),
                           ("echo '  41 a b'", ("running", "a b")),
                           ("echo '41 x'; exit 1", ("running", "x")),
                           ("exit 0", ("unreadable", None)),
                           ("exit 2", ("unreadable", None)),
                           ("echo no >&2; exit 1", ("unreadable", None)),
                           ("echo '411 x'", ("unreadable", None)),
                           ("echo 'x 41'", ("unreadable", None)),
                           ("echo $*", ("unreadable", None)),
                           ("[ \"$*\" = '-p 41 -o pid=,command=' ] && echo '41 same'", ("running", "same"))):
            with self.subTest(body=body), self.fake(body):
                self.assertEqual(self.real_ps("41"), want)

    def test_odd_white_space_or_a_control_character_in_a_command_is_printed_as_a_question_mark(self):
        with self.fake(r"printf '41 a\tb\302\240c\342\200\250d\033e f\n'"), \
                mock.patch.object(lead_handover, "read_ps", self.real_ps):
            code, text, err = run_tool("mark", "--focus", self.focus, "--kit", "0.1.9", "--process", "41=o.log")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("- pid 41: a?b?c?d?e f | o.log\n", text)
        marker = lead_handover.Marker("HANDED-BACK", text)
        self.assertEqual(set(marker.state.values()), {"ok"})
        self.assertEqual(marker.processes, [("41", "a?b?c?d?e f", "o.log")])

    def test_odd_white_space_at_an_end_of_a_command_is_a_question_mark_too(self):
        for shown, want in ((r"41 a\t\n", "a?"), (r"41 a \302\240\n", "a ?"), (r"41 a\n\n", "a?"), (r"41 a\t", "a?"),
                            (r"41 \ta\n", "?a"), (r"41 \t\n", "?"), (r"  41   a  \n", "a"), (r"41 \n", ""),
                            (r"41\n", ""), (r"41", "")):
            with self.subTest(shown=shown), self.fake("printf '%s'" % shown), \
                    mock.patch.object(lead_handover, "read_ps", self.real_ps):
                self.assertEqual(self.real_ps("41"), ("running", want))
                code, text, err = run_tool("mark", "--focus", self.focus, "--kit", "0.1.9", "--process", "41=o.log")
                self.assertEqual((code, err), (0, ""))
                self.assertIn("- pid 41: %s | o.log\n" % want, text)

    def test_no_ps_and_a_slow_ps_are_unreadable(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.tmp / "none")}):
            try:
                answer = self.real_ps("41")
            except OSError as exc:
                answer = exc
            self.assertEqual(answer, ("unreadable", None))
        seen = []

        def slow(command, **kw):
            seen.append(kw["timeout"])
            raise subprocess.TimeoutExpired(command, kw["timeout"])
        with mock.patch.object(lead_handover.subprocess, "run", slow):
            self.assertEqual(self.real_ps("41"), ("unreadable", None))
        self.assertEqual(seen, [10])

    def test_a_real_process_that_writes_its_output_file(self):
        output = self.focus / "gate.log"
        child = subprocess.Popen([sys.executable, "-c",
                                  "import sys,time\nf=open(sys.argv[1],'w')\nf.write('x');f.flush()\ntime.sleep(60)",
                                  str(output)])
        try:
            with mock.patch.object(lead_handover, "read_ps", self.real_ps):
                code, text, err = run_tool("mark", "--focus", self.focus, "--kit", "0.1.9",
                                           "--process", "%d=%s" % (child.pid, output))
                self.assertEqual(code, 0, err)
                self.put_marker(text)
                while not output.exists() or not output.stat().st_size:
                    time.sleep(0.05)
                answer, reasons = self.stop()
                self.assertEqual(answer, "WAIT", reasons)
                self.assertEqual(len(reasons), 1)
                self.assertRegex(reasons[0], r"^pid %d runs: .*time.*in the marker: .*time" % child.pid)
                child.kill()
                child.wait()
                self.assertEqual(self.stop(), ("YES", []))
        finally:
            child.kill()
            child.wait()


class ReadMarker(Base):
    def state(self, text):
        return lead_handover.Marker("HANDED-BACK", text).state

    def test_the_form_of_mark_is_read_whole(self):
        marker = lead_handover.Marker("HANDED-BACK", self.mark_text(
            ["agents:", "- agent a1: /x/a: b.txt", "- agent a2: no file"], ["processes:", "- pid 7: a | b | o p.log"]))
        self.assertEqual(set(marker.state.values()), {"ok"})
        self.assertEqual(marker.agents, [("a1", "/x/a: b.txt"), ("a2", None)])
        self.assertEqual(marker.processes, [("7", "a | b", "o p.log")])
        self.assertEqual((marker.number, marker.count, marker.sha), (12, COUNT, sha(LOG)))

    def test_a_path_outside_ascii_or_with_an_escape_as_text_is_readable(self):
        marker = lead_handover.Marker("HANDED-BACK", self.mark_text(
            ["agents:", "- agent a1: caf\u00e9.txt", "- agent a2: a\\u2028b"], ["processes:", "- pid 7: c | \u00e9.log"],
            result="Result: handed back | new files: undeclared: \u00e9, a\\u2028b (intent 12)"))
        self.assertEqual(set(marker.state.values()), {"ok"})
        self.assertEqual(marker.agents, [("a1", "caf\\xe9.txt"), ("a2", "a\\u2028b")])
        self.assertEqual(marker.processes, [("7", "c", "\\xe9.log")])

    def test_the_undeclared_paths_end_where_focus_check_ends_them(self):
        good = self.mark_text()
        line = "- Result: handed back (intent 12) | new files: undeclared: x | answer-sha256: " + "a" * 64
        self.assertEqual(self.state(good.replace(good.splitlines()[-1], line))["Result"], "older")

    def test_each_missing_field_is_named(self):
        lines = self.mark_text().splitlines()
        for drop, fields in ((0, ["Kit"]), (1, ["Time"]), (2, ["entry number", "line count", "sha256"]),
                             (3, ["agents"]), (4, ["processes"]), (5, ["Result"])):
            with self.subTest(fields=fields):
                self.put_marker("\n".join(lines[:drop] + lines[drop + 1:]) + "\n")
                answer, reasons = self.next()
                self.assertEqual(answer, "NO")
                for name in fields:
                    self.assertIn("HANDED-BACK: marker: field %s missing" % name, reasons)
                self.assertEqual(len([r for r in reasons if "missing" in r]), len(fields))
                waits = [field(f, "missing") for f in fields if f in WAITS]
                self.assertEqual(self.stop(), ("WAIT", waits or [FORM]))

    def test_one_missing_number_holds_up_the_stop(self):
        now = self.mark_text().splitlines()[2]
        older = ["last log entry 12", "%d lines" % COUNT, "sha256 " + sha(LOG)]
        for name, drop, why in (("entry number", 0, field("entry number", "missing")), ("line count", 1, FORM),
                                ("sha256", 2, FORM)):
            with self.subTest(field=name):
                self.put_marker(self.mark_text().replace(now, "\n".join(older[:drop] + older[drop + 1:])))
                self.assertEqual(self.stop(), ("WAIT", [why]))
                self.assertIn("HANDED-BACK: marker: field %s missing" % name, self.next()[1])

    def test_unreadable_fields_count_against_the_second_answer_and_never_stop_the_lead(self):
        good = self.mark_text()
        for name, text in (("Kit", good + "Kit: 0.1.8\n"), ("Kit", good.replace("Kit: 0.1.9", "Kit:")),
                            ("Time", good + "Time: 2026-12-22 10:12\n"),
                            ("Time", good.replace("10:11", "noon")), ("Time", good.replace("10:11", "25:11")),
                            ("Time", good.replace("10:11", "10:11 or later")),
                            ("entry number", good + "last log entry: 9\n"),
                            ("entry number", good + "last log entry: unknown\n"),
                            ("line count", good + "log.md: 3 lines\n"), ("line count", good + "lines: 3\n"),
                            ("sha256", good + "sha256 " + "a" * 64 + "\n"), ("sha256", good + "sha256 abc\n"),
                            ("Result", good + "Result: handed back | new files: as listed (intent 9)\n"),
                            ("Result", good.replace("handed back |", "failed |")),
                            ("Result", good.replace(" | new files: as listed", "")),
                            ("Result", good.replace("(intent 12)", "(intent 12) (intent 12)")),
                            ("Result", good + "Result: handed back | new files: undeclared: x (intent 12)\n"),
                            ("Result", good.replace("as listed", "undeclared: x, .., y")),
                            ("Result", good.replace("as listed", "undeclared: x, , y")),
                            ("Result", good.replace("as listed", "undeclared: , x")),
                            ("Result", good.replace("as listed", "undeclared: x, ")),
                            ("Result", good.replace("as listed", "undeclared: x,  y")),
                            ("agents", good.replace("agents: none", "agents:\n- agent a1:  no file")),
                            ("agents", good.replace("agents: none", "agents:\n- agent a1: x | y")),
                            ("processes", good.replace("processes: none", "processes:\n- pid 7: c |  o")),
                            ("agents", good.replace("agents: none", "agents:")),
                            ("agents", good.replace("agents: none", "agents: a1 no file")),
                            ("agents", good.replace("agents: none", "agents: none\n- agent a1: x")),
                            ("agents", good.replace("agents: none", "agents:\n- a1: no file")),
                            ("agents", good.replace("agents: none", "agents:\n- agent a1: x\n- agent a1: x")),
                            ("agents", good + "Running: a1 no file\n"),
                            ("agents", good + "Running:\n"),
                            ("agents", good.replace("agents: none", "agents:\n- agent a1: x\nRunning: none")),
                            ("agents", good.replace("agents: none", "Running: a1 x\nRunning agents: a1 y")),
                            ("agents", good.replace("agents: none", "Running: a1; x\n- `a1`: y")),
                            ("agents", good.replace("agents: none", "agents:\n- agent a;b: x")),
                            ("agents", good.replace("agents: none", "Running: a/b no file")),
                            ("processes", good.replace("processes: none", "processes:\n- pid x: c | o")),
                            ("processes", good.replace("processes: none", "processes:\n- pid 7: c")),
                            ("processes", good.replace("processes: none", "processes:\n- pid 7: c | o\n- pid 7: c | o")),
                            ("processes", good.replace("processes: none",
                                                       "processes:\n- pid 7: c | o\nprocesses:\n- pid 7: d | o")),
                            ("processes", good.replace("processes: none", "Background processes: pid 7 sleep 60")),
                            ("processes", good.replace("processes: none", "Background processes:\n- pid 7 sleep 60")),
                            ("processes", good.replace("processes: none", "Background processes none")),
                            ("processes", good.replace("processes: none",
                                                       "processes:\n- pid 7: c | o\nBackground processes: none")),
                            ("processes", good + "Background processes: pid 7 sleep 60\n")):
            with self.subTest(field=name, text=text):
                self.assertEqual([f for f, s in self.state(text).items() if s == "unreadable"], [name])
                self.put_marker(text)
                answer, reasons = self.stop()
                self.assertEqual(answer, "WAIT")
                self.assertIn(field(name, "unreadable") if name in WAITS else FORM, reasons)
                self.assertIn("HANDED-BACK: marker: field %s unreadable" % name, self.next()[1])

    def test_odd_white_space_or_a_control_character_inside_a_line_makes_its_field_unreadable(self):
        good, log = self.mark_text(), ["entry number", "line count", "sha256"]
        agents, processes = "agents: none", "processes: none"
        cases = [(fields, old, new.replace("~", odd)) for odd in ("\t", "\u00a0", "\u2028", "\x1b") for fields, old, new in (
            (["agents"], agents, "agents:\n- agent a1: x~y"), (["agents"], agents, "agents:\n- agent a1:~no file"),
            (["agents"], agents, "agents:\n- agent a1: no file\n-~agent a2: no file"),
            (["agents"], agents, "agents:~none"), (["agents"], agents, "agents~none"),
            (["agents"], agents, "Running: a1~x"), (["agents"], agents, "Running: a1\n-~a2"),
            (["processes"], processes, "processes:\n- pid 7: c~d | o"),
            (["processes"], processes, "processes:\n- pid 7: c | o~p"),
            (["processes"], processes, processes + "\nBackground processes:~none"),
            (["Result"], "as listed", "undeclared: x (intent~12), ../y"), (["Result"], "handed back", "handed~back"),
            (["Result"], "as listed", "undeclared: x~y"), (["Result"], "as listed", "undeclared:~x"),
            (["Result"], "Result: handed back", "- Result: handed~back"),
            (["Kit"], "Kit: 0.1.9", "kit~0.1.9"), (["Time"], "22 10:11", "22~10:11"),
            (log, " lines,", "~lines,"), (["entry number"], agents, agents + "\nlast log entry~12"))]
        # a plain space too many before the first undeclared path belongs to that path, also in an older form
        for fields, old, new in cases + [(["Result"], "Result: handed back | new files: as listed",
                                          "- Result: handed back | new files: undeclared:  x")]:
            with self.subTest(new=new):
                text = good.replace(old, new)
                self.assertEqual([f for f, s in self.state(text).items() if s == "unreadable"], fields)
                self.put_marker(text)
                self.assertEqual(self.check()[1], ("WAIT", "NO"))

    def test_an_odd_last_line_with_no_line_feed_spoils_only_its_own_field(self):
        lines = self.mark_text(["agents:", "- agent a1: no file"], ["processes:", "- pid 7: c | o"]).splitlines()
        older = self.mark_text(["Running: a1 x"]).splitlines()
        for field, rest, last in (("Result", lines[:-1], lines[-1].replace("handed ", "handed\t")),
                                  ("Kit", lines[1:], "Kit: 0.1\t9"), ("Result", older[:-1], older[-1].replace("new ", "new\t")),
                                  ("processes", lines[:5] + lines[7:], "processes:\n- pid 7: c\td | o"),
                                  ("agents", lines[:3] + lines[5:], "agents:\n- agent a1: x\ty")):
            for end in ("", "\n"):
                with self.subTest(last=last, end=end):
                    state = self.state("\n".join(rest + [last]) + end)
                    self.assertEqual([f for f, s in state.items() if s == "unreadable"], [field])

    def test_a_dash_with_only_odd_white_space_after_it_is_no_silent_item(self):
        for odd in ("\t", "\u00a0", "\u2028", "\x1b", "\t "):
            for lists in (["Running: none", "-" + odd, "- a2"], ["Running: a2", "-" + odd], ["Running: a2", " -" + odd],
                          ["agents:", "- agent a2: no file", "-" + odd]):
                with self.subTest(odd=odd, lists=lists):
                    self.put_marker(agents=lists)
                    code, answers, out, _ = self.check("--task", "a2=ended")
                    self.assertEqual((code, answers), (1, ("WAIT", "NO")))
                    self.assertIn(field("agents", "unreadable"), self.reasons(out, "stop"))

    def test_older_forms_are_notes_and_change_no_answer(self):
        self.stop_line()
        text = ("- Kit: 0.1.9\ntime 2026-12-22 10:11\nLAST LOG ENTRY 12\nlog.md lines %d\nSHA256: %s\n"
                "Agents still running: None.\nprocesses: none\n- Result: handed back | new files: as listed (intent 12)\n"
                % (COUNT, sha(LOG).upper()))
        self.put_marker(text)
        code, answers, out, _ = self.check()
        self.assertEqual((code, answers), (0, ("DONE", "YES")))
        self.assertEqual([l for l in out.splitlines() if l.startswith("note: ")],
                         ["note: marker: field %s in an older form" % f for f in lead_handover.FIELDS
                          if f != "processes"])
        self.put_marker()
        self.assertNotIn("note:", self.check()[2])

    def test_a_line_that_starts_as_a_new_one_is_read_in_the_new_form_only(self):
        good = self.mark_text()
        log = ["entry number", "line count", "sha256"]
        for line, fields in (("Log: entry2, %d lines, sha256 %s" % (COUNT, sha(LOG)), log),
                             ("log: entry2, %d lines, sha256 %s" % (COUNT, sha(LOG)), log),
                             ("LOG: entry 12, %d lines, sha256 %s" % (COUNT, sha(LOG)), log), ("Log:", log),
                             ("kit: 0.1.9", ["Kit"]), ("Kit:0.1.9", ["Kit"]), ("time: 2026-12-22 10:11", ["Time"]),
                             ("Time: 2026-12-22 10:11:30", ["Time"]), ("Agents: none", ["agents"]),
                             ("agents: none.", ["agents"]), ("Processes: none", ["processes"]),
                             ("result: handed back | new files: as listed (intent 12)", ["Result"])):
            with self.subTest(line=line):
                for text in (good + line + "\n", line + "\n" + good):
                    self.assertEqual([f for f, s in self.state(text).items() if s == "unreadable"], fields)
                self.put_marker(good + line + "\n")
                answer, reasons = self.stop()
                waits = [field(f, "unreadable") for f in fields if f in WAITS]
                self.assertEqual((answer, reasons), ("WAIT", waits or [FORM]))
                self.assertEqual(self.shown(), (good + line).splitlines())
                self.assertEqual(self.next()[0], "NO")
        older = good.replace("agents: none", "Agents still running: none").replace(
            good.splitlines()[2], "Last log entry: 12; log.md %d lines, sha256 %s" % (COUNT, sha(LOG)))
        self.assertEqual({f for f, s in self.state(older).items() if s == "older"}, set(log + ["agents"]))
        self.assertNotIn("unreadable", self.state(older).values())
        listed = lead_handover.Marker("HANDED-BACK", self.mark_text(agents=["Agents:", "- agent a1: no file"]))
        self.assertEqual((listed.state["agents"], listed.agents), ("unreadable", [("a1", None)]))

    def test_older_lists_give_only_ids(self):
        for text, ids in (
                ("Running: a1b2 (writer, fix round): answer file /x/w1.md (updated when done; now the version of 11:23).\n"
                 "Running: c3d4 (writer): answer file /x/w2.md (not there yet).", ["a1b2", "c3d4"]),
                ("running agents:\n- a1b2 (runner): decisions/report.md\n- c3d4 (arbiter): spar/a.txt", ["a1b2", "c3d4"]),
                ("AGENTS STILL RUNNING: None.", []), ("Running: none\n- a1 x", ["a1"]),
                ("Running: `a1`: x\n- `a2`, y\n- a3; z\n- a4.\n- a5.: z", ["a1", "a2", "a3", "a4", "a5"]),
                ("Running:\n- \n- a1 x\n- time: y\n- log.md 9 lines", ["a1", "time", "log.md"]),
                ("Running: a1\n-\n- a2", ["a1"]), ("Running: a1\n- \n- a2", ["a1", "a2"]),
                ("Running: a1 x\n\n- a2 y", ["a1"]), ("Running: a1 x\nmore text\n- a2 y", ["a1"])):
            with self.subTest(text=text):
                marker = lead_handover.Marker("HANDED-BACK", self.mark_text(agents=[text]))
                self.assertEqual(marker.agents, [(i, "") for i in ids])
                self.assertEqual({f for f, s in marker.state.items() if s != "ok"}, {"agents"})
                self.assertEqual(marker.state["agents"], "older")

    def test_white_space_at_the_ends_of_a_line_hides_nothing(self):
        for space in ("", " ", "   ", "\t", "\u00a0"):
            for lists, item in ((["agents:", "- agent a1: x.txt"], "- agent a2: no file"), (["Running: a1"], "- a2")):
                with self.subTest(space=space, item=item):
                    self.put_marker(agents=lists + [space + item + space])
                    answer, reasons = self.stop("--task", "a1=ended")
                    self.assertEqual(answer, "WAIT")
                    self.assertTrue(any(r.startswith("agent a2: ") for r in reasons), reasons)
            with self.subTest(space=space, item="Log"):
                log = self.mark_text().splitlines()[2]
                self.put_marker(self.mark_text().replace(log, space + log + space))
                self.assertEqual(self.stop(), ("WAIT", [FORM]) if space else ("YES", []))
                self.assertEqual(self.next(), ("NO", ["HANDED-BACK: no stop line of this marker in inbox.md"]))
        self.assertEqual(self.state(self.mark_text(agents=["agents:", "- agent a1: x", "- "]))["agents"], "unreadable")

    def test_an_older_agent_line_with_no_text_is_no_item(self):
        older = "Background processes: none."
        for lists in (["Running:"], ["Running:", ""], ["Agents still running: "], ["Running:", "- "]):
            with self.subTest(lists=lists):
                self.put_marker(agents=lists, processes=[older])
                self.assertEqual(self.stop(), ("WAIT", [FORM]))
                self.assertNotIn("HANDED-BACK: marker: field agents unreadable", self.next()[1])
        for lists in (["Running:", "- a2"], ["Running:", "Running: a2"]):
            self.put_marker(agents=lists, processes=[older])
            self.assertEqual(self.stop(), ("WAIT", [ask("a2", UNKNOWN), FORM]))
            self.assertEqual(self.stop("--task", "a2=ended"), ("WAIT", [FORM]))

    def test_older_process_lines_are_none_or_unreadable(self):
        none, bad = ("missing", True), ("unreadable", False)
        for line, want in (("Background processes: none", none), ("Background processes still running: none", none),
                           ("background processes (nohup) started by the lead: None.", none),
                           ("Background processes: pid 7 sleep 60", bad), ("Background processes: none; pid 7", bad)):
            with self.subTest(line=line):
                marker = lead_handover.Marker("HANDED-BACK", self.mark_text(processes=[line]))
                self.assertEqual((marker.state["processes"], marker.older_processes), want)
        both = self.mark_text() + "Running: none.\nBackground processes: none.\n"
        self.assertEqual(set(self.state(both).values()), {"ok"})
        self.put_marker(both)
        self.assertEqual(self.stop(), ("WAIT", [FORM]))

    def test_older_markers_in_use(self):
        wrapped = ("Running: a1b2 (spar lead, Agent tool): no file (its table t.md and the answers are written by its "
                   "wrappers).\nBackground processes (nohup) started by the lead: none.")
        for lists, ids in ((wrapped, ["a1b2"]),
                           ("Agents still running: none\nBackground processes still running: none", [])):
            with self.subTest(lists=lists):
                self.put_marker(agents=[lists], processes=[])
                tasks = ["--task"] + [i + "=ended" for i in ids] if ids else []
                self.assertEqual(self.stop(*tasks), ("WAIT", [FORM]))
                if ids:
                    self.assertEqual(self.stop(), ("WAIT", [ask("a1b2", UNKNOWN), FORM]))
                    self.assertEqual(self.stop("--task", "a1b2=running"), ("WAIT", ["agent a1b2 runs", FORM]))
                self.assertEqual([l for l in self.check(*tasks)[2].splitlines() if l.startswith("note: ")],
                                 ["note: marker: line: " + line for line in self.mark_text([lists], []).splitlines()]
                                 + ["note: marker: field agents in an older form"]
                                 + ["note: marker: %s: answer file not read from an older form" % i for i in ids])
                self.assertIn("HANDED-BACK: marker: field processes missing", self.next(*tasks)[1])

    def older(self, form, agents="Running: a1 (review of U3), no file"):
        rest = "Background processes (nohup or &): none.\n"
        last = {"apart": "Last log entry 12\nlog.md: %d lines\nsha256 %s\n",
                "together": "Last log entry: 12; log.md %d lines, sha256 %s\n"}[form] % (COUNT, sha(LOG))
        self.put_marker("Kit: 0.1.9\nTime: 2026-12-22 10:11\n" + last + agents + "\n" + rest
                        + "Result: handed back | new files: as listed (intent 12)\n")

    def test_the_older_marker_with_a_no_file_agent(self):
        self.older("apart")
        self.assertEqual(self.stop("--task", "a1=running"), ("WAIT", ["agent a1 runs", FORM]))
        self.assertEqual(self.stop(), ("WAIT", [ask("a1", UNKNOWN), FORM]))
        self.assertEqual(self.stop("--task", "a1=ended"), ("WAIT", [FORM]))
        self.assertIn("HANDED-BACK: marker: field processes missing", self.next()[1])

    def test_the_other_older_markers(self):
        for form in ("apart", "together"):
            with self.subTest(form=form):
                self.older(form, "Running: none.")
                self.assertEqual(self.stop(), ("WAIT", [FORM]))
                self.assertEqual(self.next(), ("NO", ["HANDED-BACK: marker: field processes missing",
                                                      "HANDED-BACK: no stop line of this marker in inbox.md"]))


class StopTheOldLead(Base):
    def agent(self, answer="out/a1.txt"):
        self.put_marker(agents=["agents:", "- agent a1: " + answer])

    def test_an_unreadable_state_waits_beside_a_running_one(self):
        self.put_marker(agents=["agents:", "- agent a1: no file", "- agent a2: x.txt"])
        self.assertEqual(self.stop("--task", "a1=running", "a2=unreadable"),
                         ("WAIT", ["agent a1 runs", ask("a2", NO_STATE)]))

    def test_an_agent_with_an_answer_file(self):
        self.agent()
        self.assertEqual(self.stop(), ("WAIT", [ask("a1", NO_EXIT)]))
        self.assertEqual(self.stop("--task", "a1=running"), ("WAIT", ["agent a1 runs"]))
        recover = ["recover: a1 ended with no valid answer"]
        self.assertEqual(self.stop("--task", "a1=ended"), ("YES", recover))
        self.write("out/a1.txt", "answer")
        self.assertEqual(self.stop("--task", "a1=ended"), ("YES", [no_exit("a1", "out/a1.txt")]))
        self.write("out/a1.txt.exit", "0")
        self.assertEqual(self.stop("--task", "a1=ended"), ("YES", []))
        self.assertEqual(self.stop(), ("YES", []))
        self.write("out/a1.txt", "")
        self.assertEqual(self.stop(), ("YES", recover))
        (self.focus / "out/a1.txt").unlink()
        self.assertEqual(self.stop(), ("YES", recover))

    def test_an_exit_file_counts_if_it_is_not_empty_and_older_than_the_stop_line(self):
        self.agent()
        self.write("out/a1.txt", "answer")
        self.write("out/a1.txt.exit", "")
        self.assertEqual(self.stop(), ("WAIT", [ask("a1", NO_EXIT)]))
        self.stop_line("a1 finished before the stop")
        done, recover = "stop line 1 of marker 12 is a success", "recover: a1 ended with no valid answer"
        self.assertEqual(self.stop(), ("DONE", [done, recover]))
        self.at("out/a1.txt.exit", "0", "10:20")
        self.assertEqual(self.stop(), ("DONE", [done, recover]))
        just = int(time.mktime(time.strptime("2026-12-22 10:20", "%Y-%m-%d %H:%M"))) * 10 ** 9 - 1
        os.utime(str(self.focus / "out/a1.txt.exit"), ns=(just, just))
        self.assertEqual(self.stop(), ("DONE", [done]))     # one nanosecond before the minute is older
        self.at("out/a1.txt.exit", "0", "10:19")
        self.assertEqual(self.stop(), ("DONE", [done]))
        self.stop_line("a1 finished before the stop")
        self.inbox.write_text(self.inbox.read_text().replace("10:20", "10:18", 1))
        self.assertEqual(self.stop()[1][1:], [recover])     # the first line that shows it ended decides

    def test_an_exit_of_124_or_above_128_is_a_run_with_no_result(self):
        self.agent()
        done = "stop line 1 of marker 12 is a success"
        for code in NO_RESULT_CODES + OTHER_CODES:
            with self.subTest(code=code):
                if self.inbox.exists():
                    self.inbox.unlink()
                none = code in NO_RESULT_CODES
                recover = ["recover: a1 ended with no result (exit %s)" % code] if none else []
                self.write("out/a1.txt", "answer")
                self.at("out/a1.txt.exit", code + "\n", "10:19")
                self.assertEqual(self.stop(), ("YES", recover))
                self.assertEqual(self.stop("--task", "a1=ended"), ("YES", recover))
                self.assertEqual(self.stop("--task", "a1=running"),
                                 ("WAIT", ["agent a1 runs"]))
                self.assertEqual(self.stop("--task", "a1=unreadable"),
                                 ("YES", recover) if none else ("WAIT", [ask("a1", NO_STATE)]))
                self.stop_line("a1 finished before the stop")
                self.assertEqual(self.stop(), ("DONE", [done] + recover))
                self.write("out/a1.txt", "")
                self.assertEqual(self.stop(), ("DONE", [done] + (recover or ["recover: a1 ended with no valid answer"])))

    def test_an_exit_whose_text_cannot_be_read_is_exit_2(self):
        self.agent()
        self.write("out/a1.txt", "answer")
        self.write("out/a1.txt.exit", "").write_bytes(b"\xff")
        code, _, out, err = self.check()
        self.assertEqual((code, out), (2, ""))
        self.assertIn("a1.txt.exit", err)

    def test_an_empty_exit_that_cannot_be_opened_is_exit_2(self):
        self.agent()
        self.write("out/a1.txt", "answer")
        self.write("out/a1.txt.exit", "")
        real = os.open

        def fail(path, *args, **kw):
            if str(path).endswith("a1.txt.exit"):
                raise PermissionError(13, "no")
            return real(path, *args, **kw)
        with mock.patch.object(os, "open", fail):
            code, _, out, err = self.check("--task", "a1=ended")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("a1.txt.exit", err)

    def test_an_answer_that_cannot_be_read_is_exit_2(self):
        self.agent()
        (self.focus / "out/a1.txt.exit").mkdir(parents=True)
        code, _, out, err = self.check()
        self.assertEqual((code, out), (2, ""))
        self.assertIn("a1.txt.exit", err)

    def test_a_listed_path_that_is_not_there_is_no_fault(self):
        self.write("plain", "x", -60)
        (self.focus / "gone").symlink_to("nowhere")
        for path in ("plain/o.log", "plain/x/o.log", "gone/o.log", "gone", "none/o.log", "/dev/null"):
            with self.subTest(path=path):
                self.put_marker(processes=["processes:", "- pid 7: c | " + path])
                code, answers, _, err = self.check()
                self.assertEqual((code, answers, err), (1, ("YES", "NO"), ""))
        for path, want in (("none/a1.txt", (1, ("WAIT", "NO"))), ("plain/a1.txt", (2, ())), ("gone/a1.txt", (2, ()))):
            with self.subTest(answer=path):     # an answer is evidence: a lookup that fails does not show that there is none
                self.agent(path)
                self.assertEqual(self.check()[:2], want)
        (self.focus / "loop").symlink_to("loop")
        for path in ("loop", "loop/o.log"):
            with self.subTest(path=path):
                self.put_marker(processes=["processes:", "- pid 7: c | " + path])
                code, _, out, err = self.check()
                self.assertEqual((code, out), (2, ""))
                self.assertIn(path, err)

    def test_a_listed_path_in_the_plain_spelling_is_not_newer(self):
        self.write("out/a1.txt", "x")
        self.write("out/a1.txt.exit", "0")
        real = self.focus
        (self.tmp / "other").symlink_to(real)
        for focus in (real, self.tmp / "other"):        # the same folder by another name
            for path in ("out/a1.txt", str(real / "out/a1.txt")):
                with self.subTest(focus=focus, path=path):
                    self.focus = focus
                    self.agent(path)
                    self.assertEqual(self.stop("--task", "a1=ended"), ("YES", []))

    def test_a_listed_path_never_hides_another_file(self):
        self.write("plain", "x", -60)
        self.write("late.log", "x")
        late = "newer than the marker: late.log"
        for path in ("plain/../late.log", "none/../late.log", str(self.focus / "plain/../late.log")):
            for kw, name in (({"agents": ["agents:", "- agent a1: " + path]}, "agents"),
                             ({"processes": ["processes:", "- pid 7: c | " + path]}, "processes")):
                with self.subTest(path=path, field=name):
                    self.put_marker(**kw)
                    self.assertEqual(self.stop(), ("WAIT", [field(name, "unreadable"), late]))
        for path in ("late.log/.", "late.log/"):
            with self.subTest(path=path):
                self.put_marker(processes=["processes:", "- pid 7: c | " + path])
                self.assertEqual(self.stop(), ("STOP NOW", [late]))

    def test_an_answer_or_exit_that_is_a_link_to_itself_is_exit_2(self):
        self.agent("a1.txt")
        for name in ("a1.txt", "a1.txt.exit"):
            with self.subTest(name=name):
                (self.focus / name).symlink_to(name)
                for task in ([], ["--task", "a1=ended"]):
                    code, _, out, err = self.check(*task)
                    self.assertEqual((code, out), (2, ""))
                    self.assertIn(name, err)
                (self.focus / name).unlink()

    def test_a_running_pid_waits_and_an_unreadable_one_is_exit_2(self):
        self.put_marker(processes=["processes:", "- pid 7: old name | o.log"])
        self.pids = {"7": ("running", "new name")}
        self.assertEqual(self.stop(), ("WAIT", ["pid 7 runs: new name | in the marker: old name"]))
        self.append("late\n")
        self.assertIn("note: pid 7 runs: new name | in the marker: old name", self.check()[2].splitlines())
        self.write("log.md", LOG)
        self.pids = {"7": ("unreadable", None)}
        code, answers, out, err = self.check()
        self.assertEqual((code, answers), (2, ("WAIT", "NO")))
        self.assertIn("  pid 7: ps cannot be read: try again, or tell the owner", out.splitlines())
        self.assertIn("pid 7", err)

    def test_lines_and_files_after_the_marker(self):
        self.put_marker()
        self.append("late one\nlate two")
        self.write("briefs/U4.md", "x")
        self.write("out/deep/log.md", "x")
        self.assertEqual(self.stop(), ("STOP NOW", [
            "log.md: 2 lines after the marker's count: lines %d-%d" % (COUNT + 1, COUNT + 2),
            "newer than the marker: briefs/U4.md", "newer than the marker: out/deep/log.md"]))

    def test_files_that_do_not_count_as_newer(self):
        self.put_marker(agents=["agents:", "- agent a1: out/a1.txt", "- agent a2: " + str(self.focus / "a2.txt")],
                        processes=["processes:", "- pid 7: c | gate.log"])
        for name in ("inbox.md", "HALT", "HANDED-BACK.3", "stop/12.before", "stop/x/y", "out/a1.txt", "out/a1.txt.exit",
                     "a2.txt", "a2.txt.exit", "gate.log"):
            self.write(name, "0" if name.endswith(".exit") else "x")
        self.write("log.md", LOG)
        self.write("log.md", LOG)
        self.write("before.md", "x", -60)
        (self.focus / "link").symlink_to(self.focus / "out")
        os.mkfifo(str(self.focus / "fifo"))
        self.assertEqual(self.stop(), ("YES", []))
        same = os.stat(str(self.marker)).st_mtime_ns
        os.utime(str(self.write("same.md", "x")), ns=(same, same))
        self.assertEqual(self.stop(), ("YES", []))
        os.utime(str(self.focus / "same.md"), ns=(same, same + 1000))
        self.assertEqual(self.stop()[0], "STOP NOW")

    def test_a_folder_that_cannot_be_listed_is_exit_2(self):
        self.put_marker()
        (self.focus / "shut").mkdir()
        real = os.listdir

        def listdir(path):
            if str(path).endswith("shut"):
                raise PermissionError(13, "no")
            return real(path)
        with mock.patch.object(os, "listdir", listdir):
            code, _, out, err = self.check()
        self.assertEqual((code, out), (2, ""))
        self.assertIn("shut", err)

    def test_resume_entries_are_no_lines_after_the_marker(self):
        self.put_marker(agents=["agents:", "- agent a1: no file"])
        self.append("\n" + entry(13, "- Settling: resume a1 (stop line 1)", HAND_BACK) + "\n"
                    + entry(14, "- Settled: resumed a1: runs (stop line 1)", "- Result: pass")
                    + entry(15, "words", "  - Settled: not resumed a1: ended (stop line 1)  "))
        self.assertEqual(self.stop("--task", "a1=ended"), ("YES", []))
        good = "- Settling: resume a1 (stop line 1)"
        for lines in (["- Settling: resume a11 (stop line 1)"], ["- Settling: resume a1"],
                      ["- Settling: resume b1 (stop line 1)"], ["x " + good], [good + " x"],
                      [good, "- Done: x"], [good, " - Done: x"], [good, "- Settled: a1"],
                      [good, "- Cancelled: HANDED-BACK.3"], ["go on"]):
            with self.subTest(lines=lines):
                self.write("log.md", LOG + entry(13, *lines))
                self.assertEqual(self.stop("--task", "a1=ended")[0], "STOP NOW")
        self.write("log.md", LOG + entry(13, "x", head="resume a1"))
        self.assertEqual(self.stop("--task", "a1=ended")[0], "STOP NOW")

    def test_done_comes_first_and_asks_no_process(self):
        self.put_marker(processes=["processes:", "- pid 7: c | o"])
        self.stop_line("pid 7 running")
        self.append("late\n")
        self.assertEqual(self.stop(), ("DONE", ["stop line 1 of marker 12 is a success"]))
        self.assertEqual(self.asked, [])


class ADoubtNeverStopsALead(Base):
    """Each rule by which `check` waits, or goes on, where it once said STOP NOW."""
    ZONED = ("Kit: 0.1.7\nTime: 2026-01-05 21:16 EET\nLog: entry 12, %d lines, sha256 %s\nRunning: a1 (writer), no file\n"
             "process: pid 11216, tools/when.py (waits), writes into scratch/x/\n"
             "Result: handed back | new files: as listed (intent 12)\n" % (COUNT, sha(LOG)))
    LATE = "newer than the marker: late.md"

    def read(self, text):
        return lead_handover.Marker("HANDED-BACK", text)

    def ended(self, text):
        """`--task` with each agent that the marker names given as ended."""
        ids = dict.fromkeys(self.read(text).ids())
        return ["--task"] + [i + "=ended" for i in ids] if ids else []

    def test_the_marker_by_hand_waits_in_every_state(self):
        self.put_marker(self.ZONED)
        gone = field("processes", "missing")
        lines = self.ZONED.splitlines()
        for ps in (("running", "python3 when.py"), ("ended", None)):
            self.pids = {"11216": ps}
            self.assertEqual(self.stop("--task", "a1=running"), ("WAIT", ["agent a1 runs", gone]))
            self.assertEqual(self.stop("--task", "a1=unreadable"), ("WAIT", [ask("a1", NO_STATE), gone]))
            self.assertEqual(self.stop(), ("WAIT", [ask("a1", UNKNOWN), gone]))
            self.assertEqual(self.stop("--task", "a1=ended"), ("WAIT", [gone]))
        self.assertEqual(self.shown("--task", "a1=ended"), lines)
        self.assertEqual(self.next("--task", "a1=ended"), ("NO", [
            "HANDED-BACK: marker: field processes missing", "HANDED-BACK: no stop line of this marker in inbox.md"]))
        self.write("late.md", "x")
        self.assertEqual(self.stop("--task", "a1=ended"), ("WAIT", [gone, self.LATE]))
        self.append("late\n")
        self.assertEqual(self.stop("--task", "a1=ended")[0], "STOP NOW")
        self.assertEqual(self.shown("--task", "a1=ended"), lines)

    def test_after_the_owners_word_the_stop_of_that_marker_is_a_success(self):
        self.put_marker(self.ZONED)
        self.assertEqual(self.stop("--task", "a1=ended")[0], "WAIT")
        self.assertEqual(run_tool("stopline", "--after", "--focus", self.focus, "--lead", "L1", "--lead-state", "stopped",
                                  "--task", "a1=ended")[0], 0)
        self.assertEqual(self.stop("--task", "a1=ended")[0], "DONE")
        self.assertEqual(self.shown("--task", "a1=ended"), [])

    def test_r30_each_line_of_the_closed_list_missing_doubled_or_out_of_its_place_waits(self):
        lines = self.mark_text(["agents:", "- agent a1: no file"], ["processes:", "- pid 7: c | o"]).splitlines()
        none = self.mark_text().splitlines()
        self.assertEqual((len(lines), len(none)), (8, 6))
        for rows in (lines, none):
            self.put_marker("\n\n".join(rows))
            self.assertEqual(self.stop(*self.ended("\n".join(rows))), ("YES", []))
            for k, line in enumerate(rows):
                rest = rows[:k] + rows[k + 1:]
                for what, new in (("missing", rest), ("doubled", rows[:k + 1] + rows[k:]),
                                  ("out of its place", [line] + rest if k else rest + [line])):
                    with self.subTest(line=line, what=what):
                        text = "\n".join(new) + "\n"
                        self.put_marker(text)
                        self.assertEqual(self.stop(*self.ended(text))[0], "WAIT")

    def test_r30_the_text_that_mark_prints_is_a_yes_once_all_has_ended(self):
        self.pids = {"7": ("running", "wait for pid 8 | tee"), "9": ("running", "")}
        for argv in ([], ["--agent", "a1=a1.txt", "a2=no-file", "--process", "7=out/pid 8.log", "9=o", "--undeclared", "p 1", "p2"]):
            with self.subTest(argv=argv):
                code, text, err = run_tool("mark", "--focus", self.focus, "--kit", "any text: pid 8", *argv)
                self.assertEqual((code, err), (0, ""))
                self.put_marker(text)
                self.write("a1.txt", "x", -60)
                self.write("a1.txt.exit", "0", -60)
                if argv:
                    self.assertEqual(self.stop("--task", "a2=ended")[0], "WAIT")
                    self.pids = {}
                self.assertEqual(self.stop(*(["--task", "a2=ended"] if argv else [])), ("YES", []))
                self.assertEqual(self.shown(), [])

    def test_r30_one_older_line_for_no_processes_is_of_the_list(self):
        for line, answer in (("Background processes: none", "YES"), ("BACKGROUND PROCESSES: NONE", "YES"),
                             ("Background processes: none.", "WAIT"), ("Background processes (pid 8): none", "WAIT"),
                             ("- Background processes: none", "WAIT"), ("Background processes: none\nprocesses: none", "WAIT")):
            with self.subTest(line=line):
                self.put_marker(processes=[line])
                self.assertEqual(self.stop()[0], answer)

    def test_r30_a_line_that_is_not_of_the_list_waits_and_all_lines_are_shown(self):
        self.pids = {"8": ("running", "x")}
        good = self.mark_text(["agents:", "- agent a1: no file"], ["processes:", "- pid 7: c | o"])
        for old, new in (
                ("agents:\n- agent a1: no file", "Running: a1\n\n- log.md (runner)"),
                ("agents:\n- agent a1: no file", "Running: a1, a2"),
                ("- pid 7: c | o", "- pid 7: wait for pid: 8"),
                ("processes:\n- pid 7: c | o", "Background processes (pid 8): none"),
                ("- agent a1: no file", "- agent a1: no file\n- pid 8: c | o"),
                ("- agent a1: no file", "- agent a1: no file\n- agent a2: ../x"),
                ("- agent a1: no file", "- agent a1: no file\n- agent a1: no file"),
                ("- agent a1: no file", "- agent a1: no file\nfree words"),
                ("10:11", "25:11"), ("10:11", "10:11 PM"),
                ("as listed", "undeclared: ../x"),
                ("Result:", "pid 8, a.py\nResult:"), ("Kit:", "* a2 runs\nKit:")):
            with self.subTest(new=new):
                text = good.replace(old, new)
                self.assertNotEqual(text, good)
                self.put_marker(text)
                self.assertEqual(self.stop(*self.ended(text))[0], "WAIT")
                self.assertEqual(self.shown(*self.ended(text)), [l for l in text.splitlines() if l])
                self.write("late.md", "x")
                answer, reasons = self.stop(*self.ended(text))
                self.assertEqual((answer, reasons[-1]), ("WAIT", self.LATE))
                (self.focus / "late.md").unlink()

    def test_r30_the_notes_show_each_line_of_a_marker_that_is_not_whole(self):
        pid, agent = ["processes:", "- pid 7: c | o"], ["agents:", "- agent a1: no file"]
        for name, text, given in (
                ("only an item of the other list below the heading", self.mark_text(["agents:", "- pid 7: c | o"]), []),
                ("an item of a list that is closed", self.mark_text(
                    agent, ["processes:", "Time: 2026-12-22 10:11", "- agent a2: no file"]), ["--task", "a1=ended"]),
                ("a line is missing", self.mark_text(processes=[]), []),
                ("blank lines", self.mark_text(["agents:", "", "  ", "\t"], pid), []),
                ("white space at the start", self.mark_text(["agents: none", "\tfree  words"]), [])):
            with self.subTest(name=name):
                self.put_marker(text)
                self.assertEqual(self.stop(*given)[0], "WAIT")
                self.assertEqual(self.shown(*given), [l.replace("\t", "\\x09") for l in text.splitlines() if l.strip()])
        self.put_marker(self.mark_text(agent, pid))
        self.assertEqual((self.stop("--task", "a1=running")[0], self.shown("--task", "a1=running")), ("WAIT", []))

    def test_rule_1_a_field_that_names_nothing_that_runs_never_stops_the_lead(self):
        agents = ["agents:", "- agent a1: no file"]
        good = self.mark_text(agents)
        for name, line, bad in (("Kit", 0, "Kit:"), ("Time", 1, "Time: noon"), ("Result", 5, "Result: x"),
                                ("Result", 5, "Result: failed (intent 12)")):
            rows = self.mark_text().splitlines()
            for state, new in (("missing", []), ("unreadable", [bad])):
                with self.subTest(name=name, state=state, bad=bad):
                    text = "\n".join(rows[:line] + new + rows[line + 1:]) + "\n"
                    self.put_marker(text)
                    self.assertEqual(self.stop(), ("WAIT", [FORM]))
                    self.assertIn("HANDED-BACK: marker: field %s %s" % (name, state), self.next()[1])
                    self.put_marker(text.replace("agents: none", "\n".join(agents)))
                    self.assertEqual(self.stop("--task", "a1=running"), ("WAIT", ["agent a1 runs", FORM]))
        self.put_marker(good.replace(sha(LOG), "abc"))
        entry = field("entry number", "unreadable")
        self.assertEqual(self.stop("--task", "a1=running"), ("WAIT", ["agent a1 runs", entry]))
        self.assertEqual(self.stop("--task", "a1=ended"), ("WAIT", [entry]))
        self.assertIn("HANDED-BACK: marker: field sha256 unreadable", self.next("--task", "a1=ended")[1])

    def test_rule_2_a_field_that_names_what_runs_is_a_wait(self):
        good = self.mark_text(["agents:", "- agent a1: no file"], ["processes:", "- pid 7: c | o"])
        for name, text in (("agents", good + "Running: a2\n"), ("processes", good + "Background processes: a.py\n"),
                           ("entry number", good.replace("entry 12,", "entry twelve,"))):
            for state in ("running", "ended"):
                with self.subTest(name=name, state=state):
                    self.put_marker(text)
                    answer, reasons = self.stop("--task", "a1=" + state)
                    self.assertEqual(answer, "WAIT")
                    self.assertIn(field(name, "unreadable"), reasons)
                    self.assertEqual(self.shown("--task", "a1=" + state), text.splitlines())
        for name, lists in (("agents", {"agents": []}), ("processes", {"processes": []})):
            self.put_marker(**lists)
            self.assertEqual(self.stop(), ("WAIT", [field(name, "missing")]))
        self.put_marker(processes=["Background processes: none"])
        self.assertEqual(self.stop(), ("YES", []))

    def test_rule_3_no_line_count_stops_only_for_a_log_newer_than_the_marker(self):
        log, agents = self.mark_text().splitlines()[2], ["agents:", "- agent a1: no file"]
        bad = "Log: entry 12, %s, sha256 " + sha(LOG)
        entry = field("entry number", "unreadable")
        for new, why in (
                (bad % "many lines", entry), ("Log: none", entry),
                ("Log: entry 12, 1,700 lines (copied from 1 line), sha256 unavailable", entry),
                (log.replace(sha(LOG), "abc"), entry), (log + " (by hand)", entry),
                (log.replace("Log: entry", "- Log: entry"), FORM),
                (log.replace("%d lines" % COUNT, "01 lines"), FORM),
                (log.replace("%d lines" % COUNT, "0%d lines" % COUNT), FORM),
                (log.replace("entry 12, %d lines" % COUNT, "entry 012, 1 lines"), FORM),
                ("last log entry 12\nlog.md: 1 lines", FORM), ("last log entry 12", FORM)):
            with self.subTest(new=new):
                self.put_marker(self.mark_text(agents).replace(log, new))
                self.write("log.md", LOG, -100)
                self.assertEqual(self.stop("--task", "a1=running"), ("WAIT", ["agent a1 runs", why]))
                self.write("log.md", LOG)
                self.assertEqual(self.stop("--task", "a1=running"), ("STOP NOW", [
                    "log.md: newer than the marker, and field line count unreadable: late lines cannot be told"]))
                same = os.stat(str(self.marker)).st_mtime_ns
                os.utime(str(self.log), ns=(same, same))
                self.assertEqual(self.stop("--task", "a1=ended"), ("WAIT", [why]))
        self.put_marker()
        self.write("log.md", LOG)       # with a count the lines decide, not the time
        self.assertEqual(self.stop(), ("YES", []))

    def test_rule_3_a_short_count_in_a_marker_that_is_not_whole_never_stops_the_lead(self):
        rows = self.mark_text(["agents:", "- agent a1: no file"], count=1).splitlines()
        log, rest = rows[2], rows[:2] + rows[3:]
        for what, new in (("first", [log] + rest), ("last", rest + [log]), ("doubled", rows[:3] + rows[2:]),
                          ("a second count", rows + ["log.md: 1 lines"]),
                          ("a leading zero", rows[:2] + [log.replace("1 lines", "01 lines")] + rows[3:])):
            with self.subTest(what=what):
                self.put_marker("\n".join(new) + "\n")
                self.write("log.md", LOG, -100)
                self.assertEqual(self.stop("--task", "a1=running"), ("WAIT", ["agent a1 runs", FORM]))
                self.write("log.md", LOG)
                self.assertEqual(self.stop("--task", "a1=running"), ("STOP NOW", [
                    "log.md: newer than the marker, and field line count unreadable: late lines cannot be told"]))

    def test_rule_3_a_short_count_in_a_marker_with_an_empty_heading_never_stops_the_lead(self):
        agent, pid = ["agents:", "- agent a1: no file"], ["processes:", "- pid 7: c | o"]
        for name, lists, given, runs in (
                ("processes", {"agents": agent, "processes": ["processes:"]}, ["--task", "a1=running"], ["agent a1 runs"]),
                ("agents", {"agents": ["agents:"], "processes": pid}, [], ["pid 7 runs: x | in the marker: c"])):
            text = self.mark_text(count=1, **lists)
            for where, new in (("in its place", text), ("last", text.replace(name + ":\n", "") + name + ":\n")):
                with self.subTest(name=name, where=where):
                    self.pids = {"7": ("running", "x")}
                    self.put_marker(new)
                    self.write("log.md", LOG, -100)
                    self.assertEqual(self.stop(*given), ("WAIT", runs + [field(name, "unreadable")]))
                    self.assertEqual(self.shown(*given), new.splitlines())
                    self.write("log.md", LOG)
                    self.assertEqual(self.stop(*given), ("STOP NOW", [
                        "log.md: newer than the marker, and field line count unreadable: late lines cannot be told"]))

    def test_rule_3_the_count_of_a_whole_marker_is_that_of_its_log_line_only(self):
        for zone in (" LINES", " LINE"):        # the older parser reads `11 LINES` as a second count
            with self.subTest(zone=zone):
                self.write("log.md", LOG)
                self.put_marker(self.mark_text().replace("10:11", "10:11" + zone))
                self.assertIsNone(self.read(self.marker.read_text(encoding="utf-8")).count)
                self.assertEqual(self.stop(), ("YES", []))
                self.append("late words\n")
                code, answers, out, err = self.check()
                self.assertEqual((code, answers, err), (1, ("STOP NOW", "NO"), ""))
                self.assertEqual(self.reasons(out, "stop"), [
                    "log.md: 1 lines after the marker's count: lines %d-%d" % (COUNT + 1, COUNT + 1)])
                self.assertEqual(self.to_write(out), [
                    "- Correction: written after hand-back 12, writer not known", late(COUNT + 1, COUNT + 1)])

    def test_rule_4_a_time_with_a_zone_is_read(self):
        for zone, state in ((" EET", "older"), ("Z", "older"), (" Z", "older"), ("+02:00", "older"), (" -03:30", "older"),
                            (" +14:59", "older"), (" +00:00", "older"), (" -0330", "unreadable"), (" +02", "unreadable"),
                            (" +02:99", "unreadable"), (" +02:60", "unreadable"), (" +15:00", "unreadable"),
                            (" -99:00", "unreadable"), (" +2:00", "unreadable"), ("", "ok"), (" PM", "unreadable"), (" EET EET", "unreadable"),
                            (" EET +02:00", "unreadable"), (" later", "unreadable"), (" EET, or so", "unreadable")):
            with self.subTest(zone=zone):
                marker = self.read(self.mark_text().replace("10:11", "10:11" + zone))
                self.assertEqual(marker.state["Time"], state)
                if state != "unreadable":
                    self.assertEqual(marker.value("Time"), "2026-12-22 10:11")
                self.put_marker(self.mark_text().replace("10:11", "10:11" + zone))
                self.assertEqual(self.stop(), ("WAIT", [FORM]) if state == "unreadable" else ("YES", []))
        for old, new in (("10:11", "25:11 EET"), ("12-22", "13-22"), ("12-22", "02-30")):
            self.assertEqual(self.read(self.mark_text().replace(old, new)).state["Time"], "unreadable")

    def test_a_value_that_mark_cannot_print_waits_and_is_shown(self):
        good = self.mark_text(["agents:", "- agent a1: no file"], ["processes:", "- pid 7: c | o"])
        for old, new in (("pid 7", "pid 007"), ("pid 7", "pid 0"), ("7: c", "7:  c"), ("c | o", "c  | o"),
                         ("a1: no file", "a1: last log entry"), ("entry 12", "entry 012"),
                         ("%d lines" % COUNT, "01 lines"), ("intent 12", "intent 012")):
            with self.subTest(new=new):
                text = good.replace(old, new)
                self.put_marker(text)
                self.assertEqual(self.stop("--task", "a1=ended")[0], "WAIT")
                self.assertEqual(self.shown("--task", "a1=ended"), text.splitlines())
        self.assertEqual(self.read(good.replace("pid 7", "pid 007")).processes, [("7", "c", "o")])   # the base's reader stays

    def test_rule_6_an_exit_with_no_exit_code_shows_no_end(self):
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        self.write("a1.txt", "answer")
        for text, ended in (("error", False), ("-1", False), ("exit 0", False), ("\n", False), ("0", True), (" 0\r\n", True),
                            ("words\n0\n", False), ("words\n124\n", False), ("0\n124", False)):
            with self.subTest(text=text):
                self.write("a1.txt.exit", text)
                self.assertEqual(self.stop(), ("YES", []) if ended else ("WAIT", [ask("a1", NO_EXIT)]))
                self.assertEqual(self.stop("--task", "a1=ended"),
                                 ("YES", [] if ended else ["recover: a1 ended with no valid answer"]))
                self.assertEqual(self.stop("--task", "a1=unreadable"), ("WAIT", [ask("a1", NO_STATE)]))

    def test_an_exit_with_no_number_never_lets_an_answer_count(self):
        # Wrong version: any filled `.exit` older than the stop line makes the answer a saved one.
        self.put_marker(agents=["agents:", "- agent a1: caf\\xe9.txt"])
        self.at("caf\u00e9.txt", "answer", "10:14")
        plain, real = "caf\\xe9.txt.exit", "caf\u00e9.txt.exit"
        none = "- Settled: run stopped at hand-back, no result: a1 (stop line 1)"
        counts = "- Settled: not resumed a1: its answer counts (stop line 1)"
        for state in ("interrupted", "finished before the stop"):
            for texts, clock, saved in (({real: "0"}, "10:15", True), ({real: "0"}, "10:25", False),
                                        ({real: "words"}, "10:15", False), ({real: ""}, "10:15", False),
                                        ({real: "\n"}, "10:15", False), ({plain: "0", real: "0\n"}, "10:15", False),
                                        ({plain: "0", real: "1"}, "10:15", False), ({plain: "1", real: "0"}, "10:15", False),
                                        ({plain: "0", real: "words"}, "10:15", False)):
                with self.subTest(state=state, texts=texts, clock=clock):
                    for name in (plain, real):
                        if (self.focus / name).exists():
                            (self.focus / name).unlink()
                    for name, text in texts.items():
                        self.at(name, text, clock)
                    self.write("inbox.md", "")
                    self.stop_line("a1 " + state)
                    out = self.check()[2]
                    self.assertEqual("  recover: a1 ended with no valid answer" in out.splitlines(), not saved)
                    self.assertEqual(self.to_write(out),
                                     ([counts] if state == "interrupted" else []) if saved else [none])

    def test_rule_6_only_one_exit_file_beside_the_answer_is_a_complete_one(self):
        self.put_marker(agents=["agents:", "- agent a1: caf\\xe9.txt"])
        self.write("caf\u00e9.txt", "answer")
        plain, real = "caf\\xe9.txt.exit", "caf\u00e9.txt.exit"
        for texts, ended in (({plain: "0", real: "words"}, False), ({plain: "words", real: "0"}, False),
                             ({plain: "0", real: ""}, False), ({plain: "0", real: "1"}, False), ({plain: "", real: "0"}, False),
                             ({plain: "0", real: "0"}, False), ({plain: "0"}, False), ({real: "0"}, True)):
            with self.subTest(texts=texts):
                for name in (plain, real):
                    if name in texts:
                        self.write(name, texts[name])
                    elif (self.focus / name).exists():
                        (self.focus / name).unlink()
                self.assertEqual(self.stop(), ("YES", []) if ended else ("WAIT", [ask("a1", NO_EXIT)]))

    def test_rule_6_an_exit_that_is_a_link_to_nothing_is_not_a_complete_one(self):
        plain, real = "caf\\xe9.txt.exit", "caf\u00e9.txt.exit"
        self.write("caf\u00e9.txt", "answer")
        (self.focus / "caf\\xe9.txt").symlink_to("caf\u00e9.txt")
        self.put_marker(agents=["agents:", "- agent a1: caf\\xe9.txt"])
        for link, other in ((real, plain), (plain, real)):
            (self.focus / link).symlink_to("nowhere")
            for code in ("0", "124"):
                with self.subTest(link=link, code=code):
                    self.write(other, code)
                    self.assertEqual(self.stop(), ("WAIT", [ask("a1", NO_EXIT)]))
                    self.assertEqual(self.stop("--task", "a1=unreadable"), ("WAIT", [ask("a1", NO_STATE)]))
            (self.focus / link).unlink()
            self.write(other, "0")
            self.assertEqual(self.stop(), ("YES", []))
            (self.focus / other).unlink()

    def test_rule_6_an_exit_below_a_folder_that_cannot_be_reached_is_not_a_complete_one(self):
        plain, real = "caf\\xe9", "caf\u00e9"
        self.put_marker(agents=["agents:", "- agent a1: caf\\xe9/a1.txt"])
        for bad, good in ((real, plain), (plain, real)):
            self.write(good + "/a1.txt", "answer")
            for what in ("a link to nothing", "a file"):
                if what == "a file":
                    self.write(bad, "x", -60)
                else:
                    (self.focus / bad).symlink_to("nowhere")
                for code in ("0", "124"):
                    with self.subTest(bad=bad, what=what, code=code):
                        self.write(good + "/a1.txt.exit", code)
                        self.assertEqual(self.check()[:2], (2, ()))
                (self.focus / bad).unlink()
            self.write(good + "/a1.txt.exit", "0")
            self.assertEqual(self.stop(), ("YES", []))
            shutil.rmtree(str(self.focus / good))

    def test_rule_6_an_unreadable_state_has_no_recover_line_without_a_no_result_exit(self):
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        self.write("a1.txt", "")
        self.write("a1.txt.exit", "0")
        self.assertEqual(self.stop("--task", "a1=unreadable"), ("WAIT", [ask("a1", NO_STATE)]))
        self.assertEqual(self.stop(), ("YES", ["recover: a1 ended with no valid answer"]))

    def test_rule_6_a_state_that_is_not_known_waits(self):
        for answer, text in (("no file", "`no file` and no state given"), ("a1.txt", NO_EXIT)):
            self.put_marker(agents=["agents:", "- agent a1: " + answer])
            with self.subTest(answer=answer):
                self.assertEqual(self.stop(), ("WAIT", [ask("a1", text)]))
                self.assertEqual(self.stop("--task", "a1=unreadable"), ("WAIT", [ask("a1", NO_STATE)]))
                self.assertEqual(self.stop("--task", "a1=ended")[0], "YES")
        self.write("a1.txt", "x")
        self.write("a1.txt.exit", "0")
        self.assertEqual(self.stop("--task", "a1=unreadable"), ("WAIT", [ask("a1", NO_STATE)]))
        self.write("a1.txt.exit", "124")
        recover = ["recover: a1 ended with no result (exit 124)"]
        self.assertEqual(self.stop("--task", "a1=unreadable"), ("YES", recover))
        for text in ("124", "0", ""):
            self.write("a1.txt.exit", text)
            self.write("a1.txt", "")
            self.assertEqual(self.stop("--task", "a1=running"), ("WAIT", ["agent a1 runs"]))

    def test_rule_7_a_ps_that_cannot_be_read_never_stops_the_lead_alone(self):
        self.put_marker(agents=["agents:", "- agent a1: no file"], processes=["processes:", "- pid 7: c | o"])
        self.pids = {"7": ("unreadable", None)}
        line = "pid 7: ps cannot be read: try again, or tell the owner"
        code, answers, out, err = self.check("--task", "a1=running")
        self.assertEqual((code, answers), (2, ("WAIT", "NO")))
        self.assertEqual(self.reasons(out, "stop"), ["agent a1 runs", line])
        self.assertIn(line, err)
        self.append("late\n")
        code, answers, _, err = self.check("--task", "a1=running")
        self.assertEqual((code, answers), (2, ("STOP NOW", "NO")))
        self.assertIn(line, err)

    def test_rule_8_a_newer_file_waits_while_a_task_with_no_known_output_may_run(self):
        self.write("late.md", "x")
        self.write("a1.txt.exit", "", -90)
        none, runs, gone = "processes: none", ("running", "x"), ("ended", None)
        for agents, processes, task, ps, answer in (
                (["Running: a1"], [none], "running", gone, "WAIT"), (["Running: a1"], [none], None, gone, "WAIT"),
                (["Running: a1"], [none], "unreadable", gone, "WAIT"), (["Running: a1"], [none], "ended", gone, "WAIT"),
                (["agents:", "- agent a1: no file"], [none], "running", gone, "WAIT"),
                (["agents:", "- agent a1: no file"], [none], "ended", gone, "STOP NOW"),
                (["agents:", "- agent a1: a1.txt"], [none], "running", gone, "STOP NOW"),
                (["agents: none"], ["process: pid 7, x"], None, gone, "WAIT"),
                (["agents: none"], ["processes:", "- pid 7: x | o"], None, runs, "STOP NOW"),
                ([], [none], None, gone, "WAIT"), (["agents: none"], [], None, gone, "WAIT")):
            with self.subTest(agents=agents, processes=processes, task=task, ps=ps):
                self.pids = {"7": ps}
                self.put_marker(agents=agents, processes=processes)
                got, reasons = self.stop(*(["--task", "a1=" + task] if task else []))
                self.assertEqual((got, self.LATE in reasons), (answer, True))

    def test_rule_8_late_log_lines_never_wait(self):
        self.append("late\n")
        lines = "log.md: 1 lines after the marker's count: lines %d-%d" % (COUNT + 1, COUNT + 1)
        newer = "log.md: newer than the marker, and field line count unreadable: late lines cannot be told"
        for lists, want in (({"agents": ["agents:", "- agent a1: no file"]}, lines), ({"agents": ["Running: a1"]}, newer),
                            ({"agents": ["Running: a1"], "processes": []}, newer)):
            self.put_marker(**lists)
            self.assertEqual(self.stop("--task", "a1=running"), ("STOP NOW", [want]))


class AnEndedLead(Base):
    """`--lead-state ended`: the harness shows that the old lead ended."""
    ENDED = ("--lead-state", "ended")

    def calls(self, *argv):
        return [line for line in self.stop(*self.ENDED, *argv)[1] if " stopline " in line]

    def test_what_only_runs_is_no_reason_to_wait(self):
        self.put_marker(agents=["agents:", "- agent a1: a1.txt", "- agent a2: no file"],
                        processes=["processes:", "- pid 7: c | o"])
        self.pids = {"7": ("running", "c")}
        tasks = ("--task", "a1=running", "a2=running")
        runs = ["agent a1 runs", "agent a2 runs", "pid 7 runs: c | in the marker: c"]
        self.assertEqual(self.stop(*tasks), ("WAIT", runs))
        code, answers, out, _ = self.check(*self.ENDED, *tasks)
        self.assertEqual((code, answers), (1, ("NO STOP", "NO")))
        found = self.reasons(out, "stop")
        self.assertTrue(found[0].startswith("nothing to stop, the harness shows that the old lead ended: write the stop line"))
        self.assertEqual(found[3:], [line + " (no reason to wait: the old lead has ended)" for line in runs])
        self.assertIn("HANDED-BACK: no stop line of this marker in inbox.md", self.reasons(out, "next"))

    def test_with_nothing_running_it_is_no_yes_either(self):
        self.put_marker()
        self.assertEqual(self.stop()[0], "YES")
        self.assertEqual(self.check(*self.ENDED)[:2], (1, ("NO STOP", "NO")))
        self.stop_line()
        self.assertEqual(self.check(*self.ENDED)[:2], (0, ("DONE", "YES")))

    def test_the_two_calls_write_the_stop_line(self):
        self.focus = self.focus.rename(self.tmp / "my focus")
        self.log, self.inbox = self.focus / "log.md", self.focus / "inbox.md"
        self.write("a2.txt", "x", -90)
        self.write("a2.txt.exit", "0", -90)
        lists = {"agents": ["agents:", "- agent a1: a1.txt", "- agent a2: a2.txt"]}
        for name, archived in (("HANDED-BACK", []), ("HANDED-BACK.12", ["--marker", "HANDED-BACK.12"])):
            with self.subTest(name=name):
                self.put_marker(name=name, **lists)
                argv = ["--task", "a1=running"] + archived
                calls = self.calls(*argv)
                tail = "--focus '%s' --lead=<id> --task=a1=running --task=a2=ended --marker %s" % (self.focus, name)
                self.assertEqual(calls, ["python3 %s stopline %s %s" % (shlex.quote(str(SOURCE)), when, tail)
                                         for when in ("--before", "--after --lead-state stopped")])
                for call in calls:
                    words = shlex.split(call.replace("<id>", "L1"))
                    self.assertEqual(run_tool(*words[2:])[0], 0)
                self.assertRegex(self.inbox.read_text(), r"^old lead stopped 12: .* L1 stopped; a1 running; "
                                                         r"a2 finished before the stop\n$")
                self.assertEqual(self.check(*self.ENDED, *argv)[:2], (0, ("DONE", "YES")))
                self.inbox.unlink()
                (self.focus / name).unlink()

    def write_the_stop_line(self, *argv):
        """Run the two printed calls as they are, in a shell's reading; the stop line that they wrote."""
        calls = self.calls(*argv)
        self.assertEqual(len(calls), 2)
        for call in calls:
            words = shlex.split(call.replace("<id>", "-L1"))
            code, _, err = run_tool(*words[2:])
            self.assertEqual((code, err), (0, ""))
        return self.inbox.read_text(encoding="utf-8").split(" ", 6)[-1]

    def test_the_calls_with_a_pid_that_runs(self):
        self.put_marker(processes=["processes:", "- pid 7: c | o"])
        self.pids = {"7": ("running", "c")}
        self.assertEqual(self.write_the_stop_line(), "-L1 stopped; pid 7 running\n")
        self.assertEqual(self.check(*self.ENDED)[:2], (0, ("DONE", "YES")))

    def test_the_calls_with_a_state_that_only_the_exit_file_shows(self):
        self.write("a2.txt", "x", -90)
        self.write("a2.txt.exit", "0", -90)
        self.put_marker(name="HANDED-BACK.12", agents=["agents:", "- agent a2: a2.txt"])
        argv = ("--marker", "HANDED-BACK.12")
        for call in self.calls(*argv):
            self.assertTrue(call.endswith(" --task=a2=ended --marker HANDED-BACK.12"), call)
        self.assertEqual(self.write_the_stop_line(*argv), "-L1 stopped; a2 finished before the stop\n")
        self.assertEqual(self.check(*self.ENDED, *argv)[:2], (0, ("DONE", "YES")))

    def test_the_calls_with_an_id_that_begins_with_a_dash(self):
        # Wrong version: `--task -a=running`, which the parser takes for an option.
        self.put_marker(agents=["agents:", "- agent -a: a1.txt", "- agent --: no file"])
        argv = ("--task=-a=running", "--task=--=ended")
        self.assertEqual(self.write_the_stop_line(*argv), "-L1 stopped; -a running; -- finished before the stop\n")
        self.inbox.unlink()     # the form that a wait names is taken too
        answer, found = self.stop("--task=--=ended")
        self.assertEqual((answer, found), ("WAIT", [ask("-a", NO_EXIT)]))
        self.assertEqual(self.stop("--task=--=ended", re.search(r"--task=\S+=ended", found[0]).group())[0], "YES")

    def test_the_calls_name_the_folder_that_was_checked(self):
        # Wrong version: abspath, which takes `link/..` for the folder of the link.
        self.put_marker()
        (self.tmp / "other" / "below").mkdir(parents=True)
        (self.focus / "sub").mkdir()
        link = self.tmp / "other" / "below" / "link"
        link.symlink_to(self.focus / "sub")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(str(link.parent))
        real = self.focus
        self.focus = "link/.."
        self.assertEqual(self.write_the_stop_line(), "-L1 stopped\n")
        self.assertFalse((link.parent / "stop").exists())

    def test_a_path_that_cannot_be_printed_whole_is_the_only_part_left_out_of_the_calls(self):
        # Wrong versions: no call; a call that leaves out the lead, a task or the marker; an escape inside the quotes.
        tool, focus = shlex.quote(str(SOURCE)), "<the --focus of this call>"
        real, name = self.focus, "HANDED-BACK.12"
        self.put_marker(name=name, agents=["agents:", "- agent a1: a1.txt", "- agent a2: no file"])
        argv = ("--task", "a1=running", "a2=ended", "--marker", name)
        rest = "--lead=<id> --task=a1=running --task=a2=ended --marker " + name
        for folder, source, words in (("a b", str(SOURCE), (tool, None)), ("caf\u00e9", str(SOURCE), (tool, focus)),
                                      ("a\tb", str(SOURCE), (tool, focus)), ("a\nb", str(SOURCE), (tool, focus)),
                                      ("a c", "/k\u00eft/tools/lead_handover.py", ("<kit>/tools/lead_handover.py", None))):
            with self.subTest(folder=folder, source=source), mock.patch.object(lead_handover, "__file__", source):
                self.focus = real = real.rename(self.tmp / folder)
                want = ["python3 %s stopline %s --focus %s %s" % (words[0], when, words[1] or shlex.quote(str(real)), rest)
                        for when in ("--before", "--after --lead-state stopped")]
                self.assertEqual(self.calls(*argv), want)
        for path in ("<kit>/tools/lead_handover.py", focus):
            self.assertIn(path, lead_handover.__doc__)      # what `--help` prints

    def test_late_lines_and_newer_files_keep_their_answer(self):
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        for name, text in (("log.md", LOG + "late\n"), ("late.md", "x")):
            with self.subTest(name=name):
                self.write(name, text)
                want = self.stop("--task", "a1=running")
                self.assertEqual(want[0], "STOP NOW")
                self.assertEqual(self.stop(*self.ENDED, "--task", "a1=running"), want)
                self.write("log.md", LOG)
        # an agent that saves no file can have written the newer one: the wait is for that agent
        self.put_marker(agents=["agents:", "- agent a1: no file"])
        want = self.stop("--task", "a1=running")
        self.assertEqual((want[0], sorted(want[1])), ("WAIT", ["agent a1 runs", "newer than the marker: late.md"]))
        got = self.stop(*self.ENDED, "--task", "a1=running")
        self.assertEqual((got[0], sorted(got[1])), ("WAIT", sorted(want[1])))

    def test_a_state_that_cannot_be_read_keeps_its_answer(self):
        lists = {"agents": ["agents:", "- agent a1: a1.txt", "- agent a2: no file"], "processes": ["processes:", "- pid 7: c | o"]}
        self.put_marker(**lists)
        for tasks, line in ((["a1=running", "a2=unreadable"], ask("a2", NO_STATE)),
                            (["a1=running"], ask("a2", "`no file` and no state given")),
                            (["a2=running"], ask("a1", NO_EXIT)), (["a1=unreadable", "a2=ended"], ask("a1", NO_STATE))):
            with self.subTest(tasks=tasks):
                answer, found = self.stop(*self.ENDED, "--task", *tasks)
                self.assertEqual((answer, found[0]), ("WAIT", line))
                self.assertEqual(self.stop("--task", *tasks)[0], "WAIT")
        self.pids = {"7": ("unreadable", None)}
        code, answers, _, err = self.check(*self.ENDED, "--task", "a1=running", "a2=running")
        self.assertEqual((code, answers), (2, ("WAIT", "NO")))
        self.assertIn("pid 7", err)

    def test_a_marker_not_in_the_form_of_mark_or_none_keeps_its_answer(self):
        for text in (self.mark_text() + "a note\n", self.mark_text(agents=["Running: a1"]), self.mark_text(processes=[])):
            with self.subTest(text=text):
                self.put_marker(text)
                want = self.stop()
                self.assertEqual(want[0], "WAIT")
                self.assertEqual(self.stop(*self.ENDED), want)
        self.marker.unlink()
        self.assertEqual(self.check(*self.ENDED)[:2], (1, ("STOP NOW", "NO")))

    def test_only_ended_is_a_state_for_check(self):
        self.put_marker()
        for state in ("stopped", "running", "unreadable", ""):
            code, out, err = run_tool("check", "--focus", self.focus, "--saved", "%d:%s" % (COUNT, sha(LOG)),
                                      "--lead-state", state)
            self.assertEqual((code, out), (2, ""))
            self.assertTrue(err.startswith("usage error: "), err)


class AnAnswerWithNoExitFile(Base):
    NONE = "- Settled: run stopped at hand-back, no result: a1 (stop line 1)"
    COUNTS = "- Settled: not resumed a1: its answer counts (stop line 1)"

    def setUp(self):
        super().setUp()
        self.put_marker(agents=["agents:", "- agent a1: x-3.json"])
        self.write("x-3.json", "answer", -90)

    def recover(self, *argv):
        """(the lines of `check` for agents to recover, the lines to write)."""
        code, _, out, err = self.check(*argv)
        self.assertNotEqual(code, 2, err)
        return [line for line in self.reasons(out, "stop") if line.startswith("recover: ")], self.to_write(out)

    NEAR = no_exit("a1", "x-3.json", "; a file x-3.exit is there: tell the main session")

    def test_with_no_near_file_it_is_no_result(self):
        want = no_exit("a1", "x-3.json")
        self.assertEqual(self.recover("--task", "a1=ended"), ([want], []))      # no stop line: nothing to write yet
        self.stop_line("a1 finished before the stop")
        self.assertEqual(self.recover(), ([want], [self.NONE]))
        self.assertIn("write in log.md for HANDED-BACK, " + lead_handover.IN_RESUME + ":", self.check()[2])

    def test_a_near_file_is_told_and_nothing_is_copied(self):
        self.write("x-3.exit", "0", -90)
        self.assertEqual(self.recover("--task", "a1=ended"), ([self.NEAR], []))
        self.assertEqual(self.stop(), ("WAIT", [ask("a1", NO_EXIT)]))       # the near name alone shows no end
        self.assertEqual(self.recover("--task", "a1=unreadable"), ([], []))
        self.stop_line("a1 finished before the stop")
        self.assertEqual(self.recover("--task", "a1=unreadable"), ([self.NEAR], [self.NONE]))
        self.assertEqual(self.recover(), ([self.NEAR], [self.NONE]))
        self.assertIn("write in log.md for HANDED-BACK, " + lead_handover.IN_RESUME + ":", self.check()[2])
        self.assertNotIn("cp -p", self.check()[2])
        self.assertFalse((self.focus / "x-3.json.exit").exists())

    def test_after_the_copy_the_old_rules_judge(self):
        for state in ("finished before the stop", "interrupted"):
            for code, clock, line in (("0", "10:15", self.COUNTS), ("124", "10:15", self.NONE), ("0", "10:25", self.NONE)):
                with self.subTest(state=state, code=code, clock=clock):
                    self.write("inbox.md", "")
                    self.at("x-3.exit", code, clock)
                    os.utime(str(self.marker))          # the near file is not newer than the marker
                    self.stop_line("a1 " + state)
                    self.assertEqual(self.recover(), ([self.NEAR], [self.NONE]))
                    shutil.copy2(str(self.focus / "x-3.exit"), str(self.focus / "x-3.json.exit"))
                    recover, write = self.recover()
                    if line == self.COUNTS:
                        self.assertEqual((recover, write), ([], [line] if state == "interrupted" else []))
                    else:
                        what = "no result (exit 124)" if code == "124" else "no valid answer"
                        self.assertEqual((recover, write), (["recover: a1 ended with " + what], [line]))
                    (self.focus / "x-3.json.exit").unlink()

    def test_whatever_stands_at_the_near_name_is_only_told(self):
        # Wrong version: a file there is judged by what it holds, or by who else can own it.
        self.put_marker(agents=["agents:", "- agent a1: x-3.json", "- agent a2: x-3.exit"],
                        processes=["processes:", "- pid 7: c | x-3.exit"])
        self.stop_line("a1 finished before the stop", "a2 running", "pid 7 running")
        path = self.focus / "x-3.exit"
        for text in ("", "words", "0", "124"):
            self.write("x-3.exit", text, -90)
            self.assertEqual(self.recover("--task", "a2=running"), ([self.NEAR], [self.NONE]))
        path.unlink()
        self.assertEqual(self.recover(), ([no_exit("a1", "x-3.json")], [self.NONE]))
        path.symlink_to("nowhere")
        self.assertEqual(self.recover(), ([self.NEAR], [self.NONE]))

    def test_an_answer_file_is_no_near_file_of_itself(self):
        self.put_marker(agents=["agents:", "- agent a1: x-4.exit"])
        self.write("x-4.exit", "answer", -90)
        self.assertEqual(self.recover("--task", "a1=ended"), ([no_exit("a1", "x-4.exit")], []))

    def test_an_answer_that_is_not_filled_keeps_its_line(self):
        self.write("x-3.exit", "0", -90)
        for text in ("", None):
            if text is None:
                (self.focus / "x-3.json").unlink()
            else:
                self.write("x-3.json", text, -90)
            self.assertEqual(self.recover("--task", "a1=ended")[0], ["recover: a1 ended with no valid answer"])

    def test_an_exit_file_at_the_exact_name_or_another_spelling_is_no_missing_one(self):
        self.write("x-3.exit", "0", -90)
        self.write("x-3.json.exit", "", -90)
        self.assertEqual(self.recover("--task", "a1=ended")[0], ["recover: a1 ended with no valid answer"])
        self.put_marker(agents=["agents:", "- agent a1: caf\\xe9.txt"])
        self.write("caf\u00e9.txt", "answer", -90)
        self.assertEqual(self.recover("--task", "a1=ended")[0], [no_exit("a1", "caf\\xe9.txt")])
        self.write("caf\u00e9.txt.exit", "", -90)
        self.assertEqual(self.recover("--task", "a1=ended")[0], ["recover: a1 ended with no valid answer"])

    def test_a_near_file_at_another_spelling_is_told_too(self):
        self.put_marker(agents=["agents:", "- agent a1: caf\\xe9.txt"])
        self.write("caf\u00e9.txt", "answer", -90)
        self.write("caf\u00e9.exit", "0", -90)
        self.assertEqual(self.recover("--task", "a1=ended")[0], [
            no_exit("a1", "caf\\xe9.txt", "; a file caf\\xe9.exit is there: tell the main session")])

    def test_a_line_that_says_the_answer_was_used_settles_nothing(self):
        self.stop_line("a1 interrupted")
        self.append(entry(13, "- Settled: answer read and used: a1 | sha256 %s (stop line 1)" % sha("answer")))
        self.assertEqual(self.next()[0], "NO")
        self.assertIn("HANDED-BACK: agent a1: `interrupted` in stop line 1, not settled in log.md", self.next()[1])
        self.assertTrue(any("log.md: lines" in line for line in self.next()[1]))


class OneReadingOfTheExitFile(Base):
    SPLIT = "note: agent a1: its paths do not lead to one answer file and one .exit beside it: no answer counts"
    NONE = "- Settled: run stopped at hand-back, no result: a1 (stop line 1)"
    COUNTS = "- Settled: not resumed a1: its answer counts (stop line 1)"

    def test_only_one_exit_file_beside_the_one_answer_file_counts(self):
        # Wrong versions: two files that agree count, by any of their times; the `.exit` of one answer file goes with the
        # text of another; two names of one file are taken for two files.
        self.put_marker(agents=["agents:", "- agent a1: caf\\xe9.txt"])
        self.stop_line("a1 interrupted")        # at 10:20
        plain, real = "caf\\xe9.txt", "caf\u00e9.txt"
        yes, no = {real: ("x", "10:14"), real + ".exit": ("0", "10:15")}, {plain: ("x", "10:14"), real + ".exit": ("0", "10:15")}
        for files, links, want in (
                (yes, (), True), (no, (), False), (dict(no, **{real: ("", "10:14")}), (), False), (dict(yes, **no), (), False),
                (yes, (".exit",), True), (yes, ("",), True), (yes, ("", ".exit"), True),
                *[(dict(yes, **{plain + ".exit": ("0", clock)}), (), False) for clock in ("10:14", "10:15", "10:16", "10:25")]):
            with self.subTest(files=files, links=links):
                for path in self.focus.glob("caf*"):
                    path.unlink()
                for name, (text, clock) in files.items():
                    self.at(name, text, clock)
                for end in links:       # a link of each kind
                    (os.link if end else os.symlink)(str(self.focus / (real + end)), str(self.focus / (plain + end)))
                out = self.check()[2]
                self.assertEqual((self.to_write(out), self.SPLIT in out.splitlines()),
                                 ([self.COUNTS if want else self.NONE], not want))

    def test_evidence_that_cannot_be_read_is_exit_2(self):
        # Wrong versions: the size alone; a code with no readable time; a file in place of the paired answer; one file as both.
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        self.at("a1.txt", "answer", "10:14")
        self.at("a1.txt.exit", "0", "10:15")
        self.stop_line("a1 interrupted")
        self.append(entry(13, self.COUNTS))
        self.assertEqual(self.check()[:2], (0, ("DONE", "YES")))
        self.at("new", "x", "10:14")
        real_open, real_stat, seen, new = os.open, os.stat, [], str(self.focus / "new")

        def shut(path, *args, **kw):
            if str(path).endswith("a1.txt"):
                raise PermissionError(13, "no")
            return real_open(path, *args, **kw)

        def other(path, *args, **kw):
            return real_open(new if str(path).endswith("a1.txt") else path, *args, **kw)

        def gone(fd):
            seen.append(real_stat(fd).st_size)
            return real_stat(fd if seen.count(1) < 2 else "gone")       # the second look at the `.exit` file fails
        for name, fault in (("open", shut), ("fstat", gone), ("open", other)):
            with self.subTest(fault=fault.__name__), mock.patch.object(os, name, fault):
                self.assertEqual(self.check()[:2], (2, ()))
        os.replace(str(self.focus / "a1.txt.exit"), str(self.focus / "a1.txt"))
        os.link(str(self.focus / "a1.txt"), str(self.focus / "a1.txt.exit"))
        self.assertEqual((self.check()[1], self.to_write(self.check()[2])), (("DONE", "NO"), [self.NONE]))

    def test_the_file_is_opened_once_for_all_that_is_said_of_it(self):
        # Wrong version: the time, the code or the no-result code is read apart, from the file that stands there by then.
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        self.at("a1.txt", "answer", "10:14")
        self.stop_line("a1 interrupted")
        real = os.open
        for first, clock, then, later, want in (("0", "10:15", "124", "10:25", self.COUNTS), ("124", "10:15", "0", "10:16", self.NONE),
                                                ("0", "10:25", "0", "10:15", self.NONE)):
            self.at("a1.txt.exit", first, clock)
            opened = []

            def swap(path, *args, **kw):
                fd = real(path, *args, **kw)
                if str(path).endswith("a1.txt.exit"):
                    opened.append(path)
                    (self.focus / "a1.txt.exit").unlink()
                    with mock.patch.object(os, "open", real):
                        self.at("a1.txt.exit", then, later)
                return fd
            with self.subTest(first=first, clock=clock), mock.patch.object(os, "open", swap):
                self.assertEqual((self.to_write(self.check()[2]), len(opened)), ([want], 1))

    def test_an_exit_file_that_is_no_regular_file_is_an_error_and_no_wait_for_a_writer(self):
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        self.at("a1.txt", "answer", "10:14")
        os.mkfifo(str(self.focus / "a1.txt.exit"))
        code, answers, _, err = self.check()
        self.assertEqual((code, answers), (2, ()))
        self.assertIn("a1.txt.exit: not a regular file", err)
        (self.focus / "a1.txt.exit").unlink()
        self.at("a1.txt.exit", "0", "10:15")
        self.assertEqual(self.stop(), ("YES", []))

    def test_no_stop_line_is_named_where_there_is_none(self):
        """What `focus_doctor.py` says of an `.exit` file, which it asks of this tool."""
        late = "a stop line shows its end before the .exit"
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        self.at("a1.txt", "answer", "10:14")

        def why():
            marker = lead_handover.open_marker(str(self.focus), "HANDED-BACK")
            inbox = self.inbox.read_text(encoding="utf-8") if self.inbox.exists() else ""
            return focus_doctor.Seen(str(self.focus), lead_handover.Log(LOG), inbox, marker).cut_off(marker.agents[0])
        for text, want in (("words", "no .exit"), ("", "no .exit"), ("0", None), ("124", "exit 124")):
            with self.subTest(text=text):
                self.at("a1.txt.exit", text, "10:15")
                self.assertEqual(why(), want)
        self.stop_line("a1 interrupted")
        for clock, want in (("10:15", None), ("10:25", late)):
            self.at("a1.txt.exit", "0", clock)
            self.assertEqual(why(), want)


class OnlyWhatIsProven(Base):
    NONE = "- Settled: run stopped at hand-back, no result: a1 (stop line 1)"
    COUNTS = "- Settled: not resumed a1: its answer counts (stop line 1)"
    RUNS = "- Settled: not resumed a1: it runs and keeps its wait (stop line 1)"

    def one(self, answer="a1.txt", code="0", clock="10:15"):
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        self.at("a1.txt", answer, "10:14")
        self.at("a1.txt.exit", code, clock)

    def test_two_agents_never_share_an_answer_file(self):
        # Wrong versions: only the same text is refused; an answer beside another is refused too.
        mark = lambda *files: run_tool("mark", "--focus", self.focus, "--kit", "0.1.9", "--agent",
                                       *["a%d=%s" % pair for pair in enumerate(files)])
        full = str(self.focus / "x")
        for files in (("x", "x"), ("x", "./x"), ("y", "x", full), ("caf\u00e9", "caf\\xe9")):
            code, out, err = mark(*files)
            self.assertEqual((code, out), (1, ""), files)
            self.assertIn("refused: two agents have the same answer file", err)
        for files in (("x", "y"), ("x", "sub/x"), ("no-file", "no-file"), ("x", "X.txt")):
            self.assertEqual(mark(*files)[0], 0, files)

    def test_one_exit_file_shows_no_end_of_two_agents(self):
        # Wrong version: `check` trusts the refusal of `mark`, which cannot see a link that comes later.
        for name in ("a1.txt", "real.txt"):
            self.at(name, "x", "10:14")
            self.at(name + ".exit", "0", "10:15")
        for end in ("", ".exit"):
            (self.focus / ("link.txt" + end)).symlink_to("real.txt" + end)
        for name, exit_of in (("own.txt", "own.txt.real"), ("mix.txt", "a1.txt.exit")):     # only the `.exit` is shared
            self.at(name, "x", "10:14")
            (self.focus / (name + ".exit")).symlink_to(exit_of)
        self.at("own.txt.real", "0", "10:15")
        for name, make in (("same.txt", os.symlink), ("hard.txt", os.link)):      # two `.exit` files, one answer
            make(str(self.focus / "a1.txt"), str(self.focus / name))
            self.at(name + ".exit", "0", "10:15")
        for other, shared in (("real.txt", False), ("a1.txt", True), ("./a1.txt", True), ("own.txt", False), ("mix.txt", True),
                              ("same.txt", True), ("hard.txt", True)):
            with self.subTest(other=other):
                self.put_marker(agents=["agents:", "- agent a1: a1.txt", "- agent a2: " + other])
                self.assertEqual(self.stop(), ("WAIT", [ask(a, NO_EXIT) for a in ("a1", "a2")]) if shared else ("YES", []))
        self.put_marker(agents=["agents:", "- agent a1: link.txt", "- agent a2: real.txt"])
        self.assertEqual(self.stop()[0], "WAIT")
        self.put_marker(agents=["agents:", "- agent a1: link.txt", "- agent a2: a1.txt"])
        self.assertEqual(self.stop()[0], "YES")

    def test_agents_of_two_hand_backs_never_share_a_file(self):
        # Wrong versions: only agents of one marker are compared; HANDED-BACK is not, seen from an archived marker; the same
        # agent in both markers is refused too.
        for name in ("a1.txt", "own.txt", "mix.txt"):
            self.at(name, "x", "10:14")
        for name in ("a1.txt", "own.txt"):
            self.at(name + ".exit", "0", "10:15")
        (self.focus / "mix.txt.exit").symlink_to("a1.txt.exit")
        for end in ("", ".exit"):
            (self.focus / ("link.txt" + end)).symlink_to("a1.txt" + end)
        (self.focus / "same.txt").symlink_to("a1.txt")
        self.at("same.txt.exit", "0", "10:15")
        self.put_marker(name="HANDED-BACK.11", agents=["agents:", "- agent a1: a1.txt"], number=11)
        for agent, path, shared in (("a2", "a1.txt", True), ("a2", "link.txt", True), ("a2", "mix.txt", True), ("a2", "same.txt", True),
                                    ("a2", "own.txt", False), ("a1", "a1.txt", False), ("a1", "link.txt", False)):
            self.put_marker(agents=["agents:", "- agent %s: %s" % (agent, path)])
            for argv, one in (((), agent), (("--marker", "HANDED-BACK.11"), "a1")):
                with self.subTest(agent=agent, path=path, argv=argv):
                    self.assertEqual(self.stop(*argv), ("WAIT", [ask(one, NO_EXIT)]) if shared else ("YES", []))

    def test_an_exit_that_an_older_stop_line_contradicts_stays_not_proven(self):
        # Wrong versions: only the stop lines of the marker itself are read; those of a later marker count against it too.
        runs, unknown = "unknown before, running after", "unknown before and after"
        for older, later, clock, argv, want in (
                (runs, "interrupted", "10:19", (), self.NONE), (runs, "interrupted", "10:25", (), self.COUNTS),
                (unknown, "interrupted", "10:19", (), self.COUNTS),
                ("interrupted", runs, "10:19", ("--marker", "HANDED-BACK.11"), self.COUNTS)):
            with self.subTest(older=older, later=later, clock=clock):
                self.one(clock=clock)
                self.put_marker(name="HANDED-BACK.11", agents=["agents:", "- agent a1: a1.txt"], number=11)
                self.write("inbox.md", "")
                self.stop_line("a1 " + later)
                self.write("inbox.md", self.inbox.read_text(encoding="utf-8").replace("10:20", "10:30"))
                self.stop_line("a1 " + older, number=11)
                name = argv[1] if argv else "HANDED-BACK"
                view = lead_handover.View(mock.Mock(focus=str(self.focus), marker=name, tasks={}, saved=(COUNT, sha(LOG))))
                kind = view.kind(view.marker, "a1")
                self.assertEqual([line for _, line in view.settle_lines(view.marker, kind, "a1", 1)], [want])

    def test_an_answer_link_that_leads_below_a_plain_file_is_exit_2(self):
        # Wrong versions: it is taken for "no answer"; a link to nothing, or a run with no result, is an error too; `..` is
        # collapsed, also behind a plain file.
        self.write("plain", "x", -60)
        (self.focus / "sub").mkdir()
        self.at("real.txt", "answer", "10:14")
        self.stop_line("a1 interrupted")
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        failed = self.COUNTS.replace("its answer counts", "no valid review")
        for to, code, want in (("plain/child", "0", (2, [])), ("plain/child", "words", (2, [])), ("nowhere", "0", (1, [failed])),
                               ("plain/child", "124", (1, [self.NONE])), ("plain/../real.txt", "0", (2, [])),
                               ("plain/../real.txt", "124", (1, [self.NONE])), ("sub/../real.txt", "0", (1, [self.COUNTS]))):
            with self.subTest(to=to, code=code):
                if os.path.islink(str(self.focus / "a1.txt")):
                    (self.focus / "a1.txt").unlink()
                (self.focus / "a1.txt").symlink_to(to)
                self.at("a1.txt.exit", code, "10:15")
                got, _, out, _ = self.check()
                self.assertEqual((got, self.to_write(out)), want)

    def test_an_exit_link_that_leads_below_a_plain_file_is_exit_2(self):
        # Wrong versions: it is taken for "no `.exit`", and the run is settled as one with no result; a link to nothing is an
        # error too.
        self.write("plain", "x", -60)
        (self.focus / "sub").mkdir()
        self.one()
        os.rename(str(self.focus / "a1.txt.exit"), str(self.focus / "real.exit"))
        self.stop_line("a1 interrupted")
        self.append(entry(13, self.NONE))
        for to, want in (("plain/child", (2, ())), ("plain/../real.exit", (2, ())), ("nowhere", (0, ("DONE", "YES"))),
                         ("sub/../real.exit", (1, ("DONE", "NO")))):
            with self.subTest(to=to):
                if os.path.islink(str(self.focus / "a1.txt.exit")):
                    (self.focus / "a1.txt.exit").unlink()
                (self.focus / "a1.txt.exit").symlink_to(to)
                self.assertEqual(self.check()[:2], want)

    def test_a_line_in_an_entry_that_began_before_the_next_marker(self):
        # Wrong versions: the entry counts by its first line, or by blank lines behind it.
        wrapper, start = ["agents:", "- agent a1: a1.txt"], LOG + entry(13, "- Intent: x")
        self.stop_line("a1 interrupted")
        self.stop_line("a1 interrupted", number=13)
        for before, after, still in ((self.NONE + "\n", "\n", ["HANDED-BACK"]),
                                     ("", self.NONE + "\n", ["HANDED-BACK", "HANDED-BACK.12"])):
            with self.subTest(after=after):
                log = start + before
                self.put_marker(name="HANDED-BACK.12", agents=wrapper)
                self.put_marker(agents=wrapper, number=13, count=log.count("\n"), digest=sha(log))
                self.write("log.md", log + after)
                self.assertEqual([r.split(":")[0] for r in self.next()[1] if "not settled" in r], still)

    def test_a_failed_lookup_is_not_a_file_that_is_not_there(self):
        # Wrong version: NotADirectoryError is taken for "no file", and the run is settled as one with no result.
        self.write("plain", "x", -60)
        (self.focus / "gone").symlink_to("nowhere")
        for folder, want in (("none", (1, ("DONE", "NO"))), ("plain", (2, ())), ("gone", (2, ()))):
            with self.subTest(folder=folder):
                self.put_marker(agents=["agents:", "- agent a1: %s/a1.txt" % folder])
                self.write("inbox.md", "")
                self.stop_line("a1 interrupted")
                code, answers, out, _ = self.check()
                self.assertEqual((code, answers, self.to_write(out)), want + ([self.NONE] if want[0] == 1 else [],))

    def test_an_exit_older_than_a_stop_line_that_shows_the_wrapper_running(self):
        # Wrong versions: the answer counts; only the last stop line is read; every `.exit` is refused once a line shows it running.
        runs, unknown = "unknown before, running after", "unknown before and after"
        for states, clock, code, want in (
                ((runs,), "10:19", "0", self.RUNS), ((runs,), "10:20", "0", self.COUNTS), ((runs,), "10:19", "124", self.RUNS),
                ((runs,), "10:20", "124", self.NONE), ((unknown,), "10:19", "0", self.COUNTS),
                ((runs, "interrupted"), "10:19", "0", self.NONE), (("interrupted",), "10:19", "0", self.COUNTS)):
            with self.subTest(states=states, clock=clock, code=code):
                self.one(code=code, clock=clock)
                self.write("inbox.md", "")
                for state in states:
                    self.stop_line("a1 " + state)
                _, answers, out, _ = self.check()
                self.assertEqual((answers, set(self.to_write(out))),
                                 (("DONE", "NO"), {want.replace("line 1", "line %d" % k) for k in range(1, len(states) + 1)}))
        self.write("inbox.md", "")
        self.stop_line("a1 running", word="stop failed")
        for clock, first in (("10:19", "WAIT"), ("10:20", "YES")):
            self.one(clock=clock)
            self.assertEqual((self.stop()[0], self.stop("--task", "a1=ended")[0]), (first, first))
            out = self.check("--lead-state", "ended")[2]
            self.assertEqual(" stopline --before " in out, first == "YES")

    def test_a_wrapper_with_no_result_holds_the_second_answer_until_its_line_is_there(self):
        # Wrong versions: only a run that was cut off needs its line; one whose answer counts needs a line too.
        for code, want in ((None, self.NONE), ("words", self.NONE), ("124", self.NONE), ("0", None)):
            with self.subTest(code=code):
                self.one(code=code or "")
                if code is None:
                    (self.focus / "a1.txt.exit").unlink()
                self.write("log.md", LOG)
                self.write("inbox.md", "")
                self.stop_line("a1 finished before the stop")
                got, answers, out, _ = self.check()
                self.assertEqual((got, answers, self.to_write(out)),
                                 (1, ("DONE", "NO"), [want]) if want else (0, ("DONE", "YES"), []))
                if want:
                    self.append(entry(13, want))
                    self.assertEqual(self.check()[:2], (0, ("DONE", "YES")))

    def test_an_answer_replaced_while_its_exit_is_read_is_exit_2(self):
        # Wrong versions: the answer is looked at only after the `.exit`; a replaced answer of a run with no result is an error too.
        for swap, code, want in ((False, "0", (1, [self.COUNTS])), (True, "0", (2, [])), (True, "124", (1, [self.NONE]))):
            with self.subTest(swap=swap, code=code):
                self.one(code=code)
                self.at("new.txt", "answer of another run", "10:14")
                self.write("inbox.md", "")
                self.stop_line("a1 interrupted")
                real = os.open

                def opening(path, *args, **kw):
                    if swap and str(path).endswith("a1.txt.exit") and there(self.focus / "new.txt"):
                        os.replace(str(self.focus / "new.txt"), str(self.focus / "a1.txt"))
                    return real(path, *args, **kw)
                with mock.patch.object(os, "open", opening):
                    got, _, out, _ = self.check()
                self.assertEqual((got, self.to_write(out)), want)

    def test_an_answer_replaced_while_it_is_read_is_exit_2(self):
        # Wrong version: the opened file is compared only with what the path showed before. The last opening is the one that no
        # later look of the run finds out.
        real, last = os.open, None
        self.stop_line("a1 interrupted")
        for swap, want in ((None, (1, [self.COUNTS])), ("replace", (2, [])), ("unlink", (2, []))):
            with self.subTest(swap=swap):
                self.one()
                self.at("new.txt", "answer of another run", "10:14")
                names = []

                def opening(path, *args, **kw):
                    fd = real(path, *args, **kw)
                    if str(path).endswith("a1.txt"):
                        names.append(path)
                        if swap and len(names) == last:
                            os.replace(str(self.focus / "new.txt"), path) if swap == "replace" else os.unlink(path)
                    return fd
                with mock.patch.object(os, "open", opening):
                    got, _, out, _ = self.check()
                last = last or len(names)
                self.assertEqual((got, self.to_write(out), len(names)), (*want, last))

    def test_the_answer_of_a_run_with_no_result_is_not_opened(self):
        # Wrong version: the answer is opened first, so one that cannot be read hides the exit code.
        real = os.open

        def shut(path, *args, **kw):
            if str(path).endswith("a1.txt"):
                raise PermissionError(13, "no")
            return real(path, *args, **kw)
        self.stop_line("a1 interrupted")
        for code in OTHER_CODES + NO_RESULT_CODES:
            with self.subTest(code=code), mock.patch.object(os, "open", shut):
                self.one(code=code)
                got, _, out, _ = self.check()
                self.assertEqual((got, self.to_write(out)), (1, [self.NONE]) if code in NO_RESULT_CODES else (2, []))

    def test_a_line_settles_only_its_own_hand_back(self):
        # Wrong versions: no end; an end at every later marker, also one that does not list the agent; the line that the later
        # hand-back needs, or its state, opens the earlier one again; a line is printed that can settle nothing.
        final = "- Settled: not resumed a1: it ended with its final answer (stop line 1)"
        resumed = "- Settled: resumed a1: running (stop line 1)"
        wrapper, free = "- agent a1: a1.txt", "- agent a1: no file"
        for agent, state, later, before, after, task, settled in (
                (wrapper, "interrupted", True, None, self.NONE, None, False),
                (wrapper, "interrupted", True, self.NONE, self.NONE, None, True),
                (wrapper, "interrupted", False, None, self.NONE, None, True),
                (wrapper, "running", True, self.RUNS, self.COUNTS, None, True),
                (wrapper, "interrupted", True, self.RUNS, self.NONE, None, False),
                (free, "interrupted", True, resumed, final, "ended", True),
                (free, "interrupted", True, None, final, "ended", False)):
            with self.subTest(agent=agent, state=state, later=later, before=before):
                log = LOG + (entry(13, before) if before else "") + entry(14, "- Intent: x")
                self.write("log.md", log)
                self.put_marker(name="HANDED-BACK.12", agents=["agents:", agent])
                self.put_marker(agents=["agents:", agent] if later else ["agents: none"], number=14, count=log.count("\n"),
                                digest=sha(log), result="Result: handed back | new files: as listed (intent 14)")
                self.write("a1.txt", "answer", -90)
                if state == "running":
                    self.at("a1.txt.exit", "0", "10:25")
                elif there(self.focus / "a1.txt.exit"):
                    (self.focus / "a1.txt.exit").unlink()
                self.write("inbox.md", "")
                self.stop_line("a1 " + state)
                self.stop_line(*(["a1 " + state] if later else []), number=14)
                self.append(entry(15, after))
                argv = ["--task", "a1=" + task] if task else []
                _, reasons = self.next(*argv)
                open_ones = [r.split(":")[0] for r in reasons if "not settled" in r]
                self.assertEqual(open_ones, [] if settled else ["HANDED-BACK.12"])
                out = self.check(*argv)[2]
                self.assertEqual("  - Cancelled: HANDED-BACK.12" in out.splitlines(), not settled)
                self.assertFalse([line for line in self.to_write(out) if "Settl" in line])
                old = self.check("--marker", "HANDED-BACK.12")       # the newer marker is seen from the older one too
                self.assertEqual(any("not settled" in line for line in old[2].splitlines()), not settled)
                self.assertFalse([line for line in self.to_write(old[2]) if "Settl" in line])


    def test_a_cancelled_hand_back_still_bounds_the_one_before_it(self):
        # Wrong versions: it bounds nothing; also one that does not list the agent bounds; it takes over the wait of the agent.
        wrapper, none = ["agents:", "- agent a1: a1.txt"], ["agents: none"]
        for state, later, before, after, open_one in (
                ("interrupted", wrapper, None, self.NONE, True), ("interrupted", wrapper, self.NONE, None, False),
                ("interrupted", none, None, self.NONE, False), ("running", wrapper, self.RUNS, None, True),
                ("running", none, None, self.COUNTS, False)):
            with self.subTest(state=state, later=later, before=before):
                self.one(clock="10:25")
                if state == "interrupted":
                    (self.focus / "a1.txt.exit").unlink()
                log = LOG + (entry(13, before) if before else "") + entry(14, "- Intent: x")
                self.put_marker(name="HANDED-BACK.12", agents=wrapper)
                self.put_marker(name="HANDED-BACK.14", agents=later, number=14, count=log.count("\n"), digest=sha(log))
                log += (entry(15, after) if after else "") + entry(16, "- Cancelled: HANDED-BACK.14")
                self.write("log.md", log)
                self.put_marker(number=16, count=log.count("\n"), digest=sha(log))
                self.write("inbox.md", "")
                self.stop_line("a1 " + state)
                self.stop_line(number=16)
                out = self.check()[2]
                self.assertEqual([r.split(":")[0] for r in self.reasons(out, "next") if "not settled" in r],
                                 ["HANDED-BACK.12"] if open_one else [])
                self.assertFalse([r for r in self.reasons(out, "next") if r.startswith("HANDED-BACK.14")])
                self.assertEqual("  - Cancelled: HANDED-BACK.12" in out.splitlines(), open_one)
                if open_one:        # a line that can settle nothing is not printed for the marker of the call either
                    self.assertFalse([w for w in self.to_write(self.check("--marker", "HANDED-BACK.12")[2]) if "Settled" in w])

    def test_a_cancelled_marker_that_cannot_be_read_is_exit_2_for_an_earlier_one(self):
        # Wrong versions: it bounds nothing, so the line after it settles marker 12; an older one stops the run too; only a
        # file that cannot be opened counts, not a missing count or list.
        wrapper = ["agents:", "- agent a1: a1.txt"]
        log = LOG + entry(14, "- Intent: x")
        whole = self.mark_text(agents=wrapper, number=99, count=log.count("\n"), digest=sha(log))
        lost = {"text": "Kit: 1\n", "count": whole.replace("%d lines" % log.count("\n"), "x lines"),
                "larger": whole.replace("%d lines" % log.count("\n"), "9999 lines"),
                "agents": whole.replace("- agent a1: a1.txt", "- agent a1"), "no list": whole.replace("\n".join(wrapper) + "\n", ""),
                "digits": whole.replace("%d lines" % log.count("\n"), "9" * 4301 + " lines"), "folder": None}
        if not hasattr(sys, "get_int_max_str_digits"):
            del lost["digits"]          # such a Python reads the number
        self.stop_line("a1 interrupted")
        self.stop_line(number=16)
        for number in (14, 3):
            name = "HANDED-BACK.%d" % number
            full = log + entry(15, self.NONE) + entry(16, "- Cancelled: " + name)
            self.write("log.md", full)
            self.put_marker(name="HANDED-BACK.12", agents=wrapper)
            self.put_marker(number=16, count=full.count("\n"), digest=sha(full))
            for kind, text in dict(lost, twin=whole).items():
                text = text and text.replace("entry 99,", "entry %d," % number).replace("(intent 99)", "(intent %d)" % number)
                with self.subTest(number=number, kind=kind):
                    self.put_marker(text, name=name) if text else (self.focus / name).mkdir()
                    code, answers, out, err = self.check()
                    if number == 14 and kind != "twin":
                        self.assertEqual((code, answers), (2, ()))
                        self.assertIn("cannot read %s: " % (self.focus / name), err)
                    else:       # marker 12 has late lines and no correction entry, so the answer is no in any case
                        self.assertEqual((code, "HANDED-BACK.12: agent a1: `interrupted`" in out), (1, kind == "twin"))
                    if number == 14 and kind == "text":
                        (self.focus / "HANDED-BACK.12").rename(self.focus / "kept")
                        self.assertNotEqual(self.check()[0], 2)        # no earlier marker is open: it holds nothing up
                        (self.focus / "kept").rename(self.focus / "HANDED-BACK.12")
                    shutil.rmtree(str(self.focus / name)) if text is None else (self.focus / name).unlink()
        self.write("log.md", full + entry(17, "- Cancelled: HANDED-BACK"))
        self.assertEqual(self.check("--marker", "HANDED-BACK.12")[0], 1)
        self.put_marker("Kit: 1\n")             # a cancelled HANDED-BACK is later than each archived one
        self.assertEqual(self.check("--marker", "HANDED-BACK.12")[0], 2)

    def test_a_later_marker_with_no_known_bound_is_never_a_yes(self):
        # Wrong versions: a count that is lost, or larger than the log, bounds nothing, so the line of the later hand-back
        # settles marker 12; only a cancelled marker counts, or only an open one; an older one stops the call too; the plain
        # check, where the later open marker is judged itself, loses its answer; a file name with a smaller number than the
        # marker's own `Log:` line is believed, or only if that line is damaged behind the number.
        wrapper = ["agents:", "- agent a1: a1.txt"]
        log = LOG + entry(14, "- Intent: x")
        lines = "%d lines" % log.count("\n")
        whole = self.mark_text(agents=wrapper, number=14, count=log.count("\n"), digest=sha(log),
                               result="Result: handed back | new files: as listed (intent 14)")
        texts = {"good": whole, "lost": whole.replace(lines, "x lines"), "larger": whole.replace(lines, "9999 lines"),
                 "agents": whole.replace("- agent a1: a1.txt", "- agent a1")}
        self.stop_line("a1 interrupted")
        self.put_marker(name="HANDED-BACK.12", agents=wrapper)
        for name, cancelled, own in (("HANDED-BACK", False, 14), ("HANDED-BACK", True, 14), ("HANDED-BACK.14", False, 14),
                                     ("HANDED-BACK.14", True, 14), ("HANDED-BACK.14", True, 3), ("HANDED-BACK.3", False, 3),
                                     ("HANDED-BACK.3", True, 3), ("HANDED-BACK.3", False, 14), ("HANDED-BACK.3", True, 14)):
            two = name[12:] not in ("", str(own))
            full = log + entry(15, self.NONE) + (entry(16, "- Cancelled: " + name) if cancelled else "")
            self.write("log.md", full + fix(17, late(COUNT + 1, full.count("\n"))))
            for kind, text in texts.items():
                with self.subTest(name=name, cancelled=cancelled, own=own, kind=kind):
                    self.put_marker(text.replace("entry 14,", "entry %d," % own).replace("(intent 14)", "(intent %d)" % own), name=name)
                    code, answers, out, err = self.check("--marker", "HANDED-BACK.12")
                    if name == "HANDED-BACK" and not cancelled:
                        plain = self.check()
                        self.assertEqual((plain[0], plain[1][1]), (1, "NO"))
                    (self.focus / name).unlink()
                    if two:
                        self.assertEqual((code, answers), (2, ()))
                        self.assertIn("cannot read %s: its file name is not of entry %d" % (self.focus / name, own), err)
                    elif kind == "good":
                        self.assertEqual((code, answers[1]), (1, "NO"))
                        self.assertIn("HANDED-BACK.12: agent a1: `interrupted` in stop line 1, not settled", out)
                    elif name != "HANDED-BACK.3":
                        self.assertEqual((code, answers), (2, ()))
                        self.assertIn("cannot read %s: its line count (log.md has " % (self.focus / name), err)
                    else:       # an open one has reasons of its own, a cancelled one none
                        self.assertEqual((code, answers[1]), (0, "YES") if cancelled else (1, "NO"))
                        self.assertNotIn("HANDED-BACK.12: ", out)
        self.put_marker(texts["larger"], name="HANDED-BACK.14")
        self.put_marker(number=17)
        code, _, out, _ = self.check()
        self.assertEqual(code, 1)
        self.assertIn("HANDED-BACK.14: log.md: the first 9999 lines", out)

    def test_a_cancelled_marker_that_is_not_there_is_never_a_yes_for_an_earlier_one(self):
        # Wrong versions: only the files of the folder are looked at; an older one, or a number that no entry before the line
        # has, holds up marker 12; a HANDED-BACK that is gone holds up also the hand-backs that came after its line.
        wrapper = ["agents:", "- agent a1: a1.txt"]
        log = LOG + entry(14, "- Intent: x") + entry(15, self.NONE)
        self.stop_line("a1 interrupted")
        self.stop_line(number=17)
        self.put_marker(name="HANDED-BACK.12", agents=wrapper)
        for name, held in ((None, False), ("HANDED-BACK.14", True), ("HANDED-BACK", True), ("HANDED-BACK.2", False),
                           ("HANDED-BACK.25", False), ("HANDED-BACK." + "9" * 5000, False)):
            with self.subTest(name=name and name[:20]):
                full = log + entry(16, "- Cancelled: %s" % name if name else "- Done: x")
                self.write("log.md", full + fix(17, late(COUNT + 1, full.count("\n"))))
                code, answers, _, err = self.check("--marker", "HANDED-BACK.12")
                self.assertEqual((code, answers), (2, ()) if held else (0, ("DONE", "YES")), err)
                if held:
                    self.assertIn("cannot read %s: the log cancels it and it is not there" % (self.focus / name), err)
        full = log + entry(16, "- Cancelled: HANDED-BACK") + entry(17, HAND_BACK)
        self.write("log.md", full)
        (self.focus / "HANDED-BACK.12").unlink()
        self.put_marker(name="HANDED-BACK.17", number=17, count=full.count("\n"), digest=sha(full))
        self.assertEqual(self.check("--marker", "HANDED-BACK.17")[:2], (0, ("DONE", "YES")))

    def test_only_the_count_of_a_judged_marker_is_compared_with_its_sha256(self):
        # The limit that the help names; wrong version of that text: it holds for each later marker.
        log = LOG + entry(14, "- Intent: x")
        self.put_marker(name="HANDED-BACK.12")
        self.stop_line()
        for name, cancelled, seen in (("HANDED-BACK.14", False, True), ("HANDED-BACK.14", True, False), ("HANDED-BACK", False, False)):
            with self.subTest(name=name, cancelled=cancelled):
                full = log + (entry(16, "- Cancelled: " + name) if cancelled else "")
                self.write("log.md", full + fix(17, late(COUNT + 1, full.count("\n"))))
                self.put_marker(name=name, number=14, count=3, digest=sha(log))
                code, _, out, _ = self.check("--marker", "HANDED-BACK.12")
                (self.focus / name).unlink()
                self.assertEqual((code, "HANDED-BACK.14: log.md: the first 3 lines do not have" in out), (int(seen), seen))

    def test_the_state_of_an_agent_is_not_that_of_a_cancelled_hand_back(self):
        # Wrong version: --task counts for the cancelled later marker, so a reason of one's own settles an agent that runs.
        free = ["agents:", "- agent a1: no file"]
        log = LOG + entry(13, "- Settled: not resumed a1: out of turns (stop line 1)") + entry(14, "- Intent: x")
        self.put_marker(name="HANDED-BACK.12", agents=free)
        self.put_marker(name="HANDED-BACK.14", agents=free, number=14, count=log.count("\n"), digest=sha(log))
        self.write("log.md", log + entry(16, "- Cancelled: HANDED-BACK.14"))
        self.stop_line("a1 interrupted")
        for state, still in (("running", True), ("ended", False)):
            reasons = self.next("--marker", "HANDED-BACK.12", "--task", "a1=" + state)[1]
            self.assertEqual(any("not settled" in r for r in reasons), still, state)


class TheLastLineSettles(Base):
    NONE = "- Settled: run stopped at hand-back, no result: a1 (stop line 1)"
    COUNTS = "- Settled: not resumed a1: its answer counts (stop line 1)"
    FAILED = "- Settled: not resumed a1: no valid review (stop line 1)"

    def judge(self, *lines, task=None):
        """(the second answer, the lines to write) with these lines, each in an entry of its own."""
        self.write("log.md", LOG + "".join(entry(13 + k, line) for k, line in enumerate(lines)))
        _, answers, out, _ = self.check(*(["--task", "a1=" + task] if task else []))
        return answers[1], self.to_write(out)

    def test_of_two_lines_the_last_one_decides(self):
        # Wrong version: any line that fits.
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        self.at("a1.txt", "answer", "10:14")
        self.stop_line("a1 interrupted")
        self.assertEqual(self.judge(self.COUNTS, self.NONE), ("YES", []))
        self.assertEqual(self.judge(self.NONE, self.COUNTS), ("NO", [self.NONE]))
        self.assertEqual(self.judge(self.NONE, self.COUNTS.replace("line 1", "line 2")), ("YES", []))
        self.at("a1.txt.exit", "0", "10:15")
        self.assertEqual(self.judge(self.NONE, self.COUNTS), ("YES", []))
        self.assertEqual(self.judge(self.COUNTS, self.NONE), ("NO", [self.COUNTS]))

    def test_an_answer_that_no_longer_counts_is_open_again(self):
        # Wrong version: a line that was right when it was written settles for good.
        self.put_marker(agents=["agents:", "- agent a1: caf\\xe9.txt"])
        self.stop_line("a1 interrupted")
        real, other = "caf\u00e9.txt.exit", "caf\\xe9.txt.exit"
        for answer, code, clock, more, want in (
                ("x", "0", "10:15", None, None), ("x", "", "10:15", None, self.NONE), ("x", "words", "10:15", None, self.NONE),
                ("x", "124", "10:15", None, self.NONE), ("x", "0", "10:25", None, self.NONE), ("x", "0", "10:15", "1", self.NONE),
                ("", "0", "10:15", None, self.FAILED)):
            with self.subTest(answer=answer, code=code, clock=clock, more=more):
                self.at("caf\u00e9.txt", answer, "10:14")
                self.at(real, code, clock)
                if more:
                    self.at(other, more, clock)
                self.assertEqual(self.judge(self.COUNTS), ("NO", [want]) if want else ("YES", []))
                if want:
                    self.assertEqual(self.judge(self.COUNTS, want), ("YES", []))
                if more:
                    (self.focus / other).unlink()

    def test_a_wrapper_is_settled_only_by_a_form_for_what_is_left_of_it(self):
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        self.at("a1.txt", "answer", "10:14")
        # Wrong version: any reason but `its answer counts` is one for every kind.
        resumed, free = "- Settled: resumed a1: running (stop line 1)", "- Settled: not resumed a1: ended (stop line 1)"
        lines = [self.NONE, resumed, free] + [free.replace("ended", why) for why in lead_handover.WHY.values()]
        runs, unknown, done = "unknown before, running after", "unknown before and after", "finished before the stop"
        for state, code, answer, good in (
                ("interrupted", None, "x", self.NONE), ("interrupted", "0", "x", self.COUNTS), ("interrupted", "0", "", self.FAILED),
                (done, None, "x", self.NONE), (done, "0", "x", self.COUNTS), (runs, None, "x", lines[5]), (unknown, None, "x", lines[6])):
            self.write("inbox.md", "")
            self.at("a1.txt", answer, "10:14")
            self.stop_line("a1 " + state)
            if code:
                self.at("a1.txt.exit", code, "10:15")
            elif (self.focus / "a1.txt.exit").exists():
                (self.focus / "a1.txt.exit").unlink()
            for line in lines:
                with self.subTest(state=state, code=code, line=line):
                    self.assertEqual(self.judge(line), ("YES", []) if line == good else ("NO", [good]))
                    self.assertEqual(self.judge(line, good), ("YES", []))

    def test_a_line_on_an_agent_with_no_file_fits_the_state_that_was_given(self):
        # Wrong version: every line settles an agent with no answer file, whatever --task says.
        self.put_marker(agents=["agents:", "- agent a1: no file"])
        runs, unread, free = ["- Settled: %s (stop line 1)" % text for text in (
            "resumed a1: running", "not resumed a1: its state cannot be read", "not resumed a1: out of turns")]
        for stop in ("interrupted", "finished before the stop", "running", "unknown before, running after"):
            self.write("inbox.md", "")
            self.stop_line("a1 " + stop)
            for state, good in (("running", [runs]), ("unreadable", [unread]), ("ended", [unread, free])):
                with self.subTest(stop=stop, state=state):
                    for line in (runs, unread, free, self.NONE, runs.replace("running", "ended")):
                        self.write("log.md", LOG + entry(13, line))
                        self.assertEqual(self.next("--task", "a1=" + state)[0], "YES" if line in good else "NO", line)

    def test_a_state_that_goes_against_the_stop_lines_is_settled_by_nothing(self):
        # Wrong versions: only the last stop line, or only one that has to be settled, is held against the state; a line is
        # still printed for the log; the state of this call is held against an older marker; an `.exit` that counts does not
        # show that a run went on to its end after the stop, or one that shows no end does; the first answer looks away; a
        # run that --task shows running is settled by an `.exit` that counts.
        ended, runs = lead_handover.ENDED, ("running", "unknown before, running after")
        unknown = ("running before, unknown after", "unknown before and after")
        lines = [self.NONE] + [self.COUNTS.replace("its answer counts", why) for why in lead_handover.WHY.values()]
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        self.at("a1.txt", "answer", "10:14")
        for stops in [(s,) for s in ended + runs + unknown] + [("interrupted", "running"), ("running", "interrupted")]:
            self.write("inbox.md", "")
            self.stop_line("a1 " + stops[0])
            self.stop_line("a1 " + stops[-1])
            inbox = self.inbox.read_text(encoding="utf-8")
            for state, code in itertools.product(("ended", "running", "unreadable"), (None, "", "words", "0", "124")):
                old = len(stops) > 1        # the `.exit` is older than the line that shows the wrapper running
                against = bool(state == "running" and (set(stops) & set(ended) or code in ("0", "124"))
                               or state == "ended" and stops[-1] in runs and (old or code not in ("0", "124")))
                self.at("a1.txt.exit", code or "", "10:15" if stops[-1] in ended or len(stops) > 1 else "10:25")
                if code is None:
                    (self.focus / "a1.txt.exit").unlink()
                with self.subTest(stops=stops, state=state, code=code):
                    seen = [self.judge(*pair, task=state) for pair in [()] + [(n, n.replace("line 1", "line 2")) for n in lines]]
                    self.assertEqual((("YES", []) in seen, all(s == ("NO", []) for s in seen)), (not against, against))
                    told = "agent a1: --task=a1=%s %s" % (state, lead_handover.AGAINST)
                    waits = state == "running" or state == "unreadable" and (old or code != "124")
                    self.write("log.md", LOG)
                    for word, first in (("stop failed", "WAIT" if waits else "YES"), ("old lead stopped", "DONE")):
                        self.write("inbox.md", inbox.replace("old lead stopped", word))
                        for argv in ([], ["--lead-state", "ended"]):
                            answer, reasons = self.stop("--task", "a1=" + state, *argv)
                            self.assertEqual(told in reasons, against)
                            if against or not argv:
                                self.assertEqual(answer, "WAIT" if against else first)
        self.write("inbox.md", "")
        self.stop_line("a1 running")
        self.at("a1.txt", "0", "10:25")
        for make, want in ((os.link, (1, ("WAIT", "NO"))), (lambda _, path: os.mkfifo(path), (2, ()))):
            (self.focus / "a1.txt.exit").unlink()       # one file as both, and one that cannot be read
            make(str(self.focus / "a1.txt"), str(self.focus / "a1.txt.exit"))
            code, answers, out, _ = self.check("--task", "a1=ended")
            self.assertEqual((code, answers, "--task=a1=ended goes against" in out), want + (want[0] == 1,))
        (self.focus / "a1.txt.exit").unlink()
        self.write("inbox.md", self.inbox.read_text(encoding="utf-8").replace("old lead stopped", "stop failed"))
        self.append("late\n")
        self.assertEqual(self.stop("--task", "a1=ended")[0], "STOP NOW")        # late lines still come first
        self.put_marker(name="HANDED-BACK.11", agents=["agents:", "- agent a1: a1.txt"], number=11)
        self.stop_line("a1 finished before the stop", number=11)
        self.write("inbox.md", self.inbox.read_text(encoding="utf-8").replace("stopped 12", "stopped 10"))
        for argv, want in (([], False), (["--marker", "HANDED-BACK.11"], True)):
            self.assertEqual("goes against" in self.check("--task", "a1=running", *argv)[2], want)

    def test_a_resumed_chain_keeps_working(self):
        # Wrong version: a `Settling` that was cut off is taken as settled by the line before it.
        self.put_marker(agents=["agents:", "- agent a1: no file"])
        self.stop_line("a1 interrupted")
        settling, runs = "- Settling: resume a1 (stop line 1)", "- Settled: resumed a1: running (stop line 1)"
        final = "- Settled: not resumed a1: it ended with its final answer (stop line 1)"
        for lines, want in (((settling,), "NO"), ((settling, runs), "YES"), ((settling, runs, final), "YES"),
                            ((settling, runs, self.NONE), "YES"), ((runs, self.NONE), "NO"), ((settling, runs, settling), "NO"),
                            ((settling, runs, settling, runs), "YES")):
            with self.subTest(lines=lines):
                self.assertEqual(self.judge(*lines)[0], want)
        # Wrong version: a `Settling` line of an earlier hand-back opens `no result` for this one.
        old = LOG.replace("## 12", settling + "\n\n## 12")
        self.put_marker(agents=["agents:", "- agent a1: no file"], count=old.count("\n"), digest=sha(old))
        for lines, want in (((runs, self.NONE), "NO"), ((settling, runs, self.NONE), "YES")):
            self.write("log.md", old + "".join(entry(13 + k, line) for k, line in enumerate(lines)))
            self.assertEqual(self.next(saved="2:" + sha("# Log: f\n\n"))[0], want)


class ALateMessage(Base):
    """After a success line `check` alone says whether the old lead still did something."""

    def test_a_success_line_stays_done_and_yes_with_nothing_written(self):
        self.put_marker()
        self.stop_line()
        for argv in ([], ["--lead-state", "ended"], []):
            self.assertEqual(self.check(*argv)[:2], (0, ("DONE", "YES")))

    def test_one_later_log_line_or_file_is_a_no_with_its_reason(self):
        self.put_marker()
        self.stop_line()
        for name, text, reason in (
                ("log.md", LOG + "late\n", "log.md: lines %d-%d after the marker's count, and no correction entry" % (COUNT + 1, COUNT + 1)),
                ("late.md", "x", "newer than the marker, in no correction entry: late.md")):
            with self.subTest(name=name):
                self.write(name, text)
                for argv in ([], ["--lead-state", "ended"]):
                    self.assertEqual(self.check(*argv)[:2], (1, ("DONE", "NO")))
                    self.assertEqual(self.next(*argv), ("NO", ["HANDED-BACK: " + reason]))
                self.write("log.md", LOG)


class NextLead(Base):
    def test_yes_after_the_stop(self):
        self.put_marker()
        self.assertEqual(self.next(), ("NO", ["HANDED-BACK: no stop line of this marker in inbox.md"]))
        self.stop_line()
        self.assertEqual(self.check()[:2], (0, ("DONE", "YES")))

    def assertReason(self, text, *argv, **kw):
        answer, reasons = self.next(*argv, **kw)
        self.assertEqual(answer, "NO")
        self.assertEqual(len(reasons), 1, reasons)
        self.assertIn(text, reasons[0])

    def test_the_numbers_agree(self):
        self.stop_line()
        self.put_marker(result="Result: handed back | new files: as listed (intent 2)")
        self.assertReason("closes intent 2, not 12")
        short = LOG[:LOG.index("## 12")]
        self.put_marker(count=short.count("\n"), digest=sha(short))
        self.append(fix(13, late(short.count("\n") + 1, COUNT)))
        self.assertReason("entry 12 is not the last entry")
        self.write("log.md", LOG)
        self.marker.unlink()
        self.put_marker(name="HANDED-BACK.11")
        self.assertReason("file name is not of entry 12", "--marker", "HANDED-BACK.11")

    def test_the_log_has_both_hashes(self):
        self.stop_line()
        self.put_marker()
        self.assertReason("the saved sha256", saved="3:" + "0" * 64)
        self.assertReason("the saved sha256", saved="%d:%s" % (COUNT + 1, sha(LOG)))
        self.assertEqual(self.next(saved="2:" + sha("# Log: f\n\n").upper())[0], "YES")
        self.put_marker(digest="0" * 64)
        self.assertReason("the marker's sha256")

    def test_a_changed_and_a_cut_log(self):
        self.put_marker()
        self.stop_line()
        for text in (LOG.replace("10:05", "10:06"), LOG[:LOG.index("- Intent: lead | run: write")]):
            with self.subTest(text=text[-20:]):
                self.write("log.md", text)
                answer, reasons = self.next()
                self.assertEqual(answer, "NO")
                self.assertTrue(any("saved sha256" in r for r in reasons), reasons)
                self.assertTrue(any("marker's sha256" in r for r in reasons), reasons)

    def test_bytes_after_the_last_line_feed_are_a_line(self):
        self.write("log.md", LOG + "tail")
        log = lead_handover.Log(LOG + "tail")
        self.assertEqual((log.feeds, log.total), (COUNT, COUNT + 1))
        self.assertEqual(log.sha(COUNT), sha(LOG))
        self.assertEqual(log.sha(COUNT + 1), sha(LOG + "tail"))
        self.assertIsNone(log.sha(COUNT + 2))

    def test_line_numbers_count_line_feeds_only(self):
        log = lead_handover.Log("a\u2028b\x0cc\n" + entry(3, "x"))
        self.assertEqual([(e.number, e.first, e.last) for e in log.entries], [])
        log = lead_handover.Log("a\u2028b\x0cc\n" + entry(3, HAND_BACK))
        self.assertEqual([(e.number, e.first, e.last) for e in log.entries], [(3, 2, 4)])

    def test_what_is_no_success_line(self):
        self.put_marker(agents=["agents:", "- agent a1: no file"], processes=["processes:", "- pid 7: c | o"])
        for parts, kw, why in ((["a1 running"], {}, "leaves out pid 7"),
                               (["pid 7 interrupted"], {}, "leaves out a1"),
                               (["a11 running", "pid 71 running"], {}, "leaves out a1, pid 7"),
                               (["a1 gone", "pid 7 running"], {}, "leaves out a1"),
                               (["a1 running", "pid 7 running"], {"lead": "running"}, "lead as stopped"),
                               (["a1 running", "pid 7 running"], {"lead": "stopped it"}, "lead as stopped"),
                               (["a1 running", "pid 7 running"], {"lead": "x stopped"}, "lead as stopped"),
                               (["x a1 running", "pid 7 running"], {}, "leaves out a1"),
                               (["a1 running", "pid 7 running"], {"word": "stop failed"}, "stop failed")):
            with self.subTest(parts=parts, kw=kw):
                self.stop_line("a1 running", "pid 7 running")
                self.assertEqual(self.next()[0], "YES")
                self.stop_line(*parts, **kw)
                self.assertReason(why)
                self.assertNotEqual(self.stop("--task", "a1=ended")[0], "DONE")
                self.inbox.unlink()

    def test_only_lines_of_this_marker_count(self):
        self.put_marker()
        self.stop_line(number=1)
        self.stop_line(number=123)
        self.write("inbox.md", self.inbox.read_text() + "note: old lead stopped 12: 2026-12-22 10:20 L1 stopped\n")
        self.assertReason("no stop line")
        self.stop_line()
        self.stop_line(number=1, word="stop failed")
        self.assertEqual(self.next()[0], "YES")

    def test_every_cut_agent_is_settled_for_its_own_line(self):
        self.put_marker(agents=["agents:", "- agent a1: no file", "- agent a2: no file"])
        self.stop_line("a1 interrupted", "a2 running", word="stop failed", lead="running")
        self.stop_line("a1 unknown before and after", "a2 finished before the stop")
        def failing():
            return [re.search(r"stop line (\d)", r).group(1) for r in self.next()[1] if "not settled" in r]
        self.assertEqual(failing(), ["1", "2"])
        for text, want in (
                (entry(13, "- Settled: resumed a1: running (stop line 1)"), ["2"]),
                (entry(13, "- Settled: resumed a1: running (stop line 2)"), ["1"]),
                (entry(13, "- Settled: not resumed a1: runs (stop line 1) (stop line 2)"), ["1"]),
                (entry(13, "- Settled: resumed a1: runs (stop line 12)"), ["1", "2"]),
                (entry(13, "- Settled: resumed a11: runs (stop line 1)"), ["1", "2"]),
                (entry(13, "- Settling: resume a1 (stop line 1)"), ["1", "2"]),
                (entry(13, *["- Settled: not resumed a1: ended (stop line %d)" % k for k in (1, 2)]), []),
                (entry(13, "- Settling: resume a1 (stop line 2)", "- Settled: run stopped at hand-back, no result: a1 (stop line 2)"), ["1"]),
                (entry(13, "- Settled: run stopped at hand-back, no result: a11 (stop line 2)"), ["1", "2"])):
            with self.subTest(text=text):
                self.write("log.md", LOG + text)
                self.assertEqual(failing(), want)
                self.assertEqual(self.next()[0], "NO" if want else "YES")
        early = LOG.replace("- Done: ", "- Settled: resumed a1: x (stop line 1)\n"
                                        "- Settled: resumed a1: x (stop line 2)\n- Done: ")
        self.write("log.md", early)
        self.put_marker(self.marker.read_text().replace(sha(LOG), sha(early)).replace(
            "%d lines" % COUNT, "%d lines" % (COUNT + 2)))
        self.assertEqual(failing(), ["1", "2"])

    def test_an_agent_that_only_a_stop_line_names(self):
        self.put_marker()
        self.stop_line("a9 interrupted", "a8 running")
        self.assertReason("agent a9: `interrupted` in stop line 1, not settled in log.md, not listed in the marker")
        for line, want in (("not resumed a9: ended", "YES"), ("run stopped at hand-back, no result: a9", "NO")):
            with self.subTest(line=line):
                self.write("log.md", LOG + entry(13, "- Settled: %s (stop line 1)" % line))
                self.assertEqual(self.next()[0], want)
        self.write("log.md", LOG + entry(13, "a9: run stopped at hand-back, no result, stop line 1"))
        self.assertEqual(self.next()[0], "NO")
        self.write("log.md", LOG + entry(13, "- Settled: not resumed a7: ended (stop line 1)"))
        self.assertEqual(self.next()[0], "NO")

    def test_blank_lines_after_the_count_are_no_lines(self):
        self.put_marker()
        self.write("log.md", LOG + "\n \t\n")
        self.assertEqual(self.stop(), ("YES", []))
        own = "\n" + entry(13, "- Done: work") + "\n"
        a, b = COUNT + 1, COUNT + own.count("\n")
        self.write("log.md", LOG + own)
        self.assertEqual(self.stop(), ("STOP NOW", ["log.md: 2 lines after the marker's count: lines %d-%d"
                                                    % (a + 1, b - 1)]))
        self.stop_line()
        self.write("log.md", LOG + "\n \t\n")
        self.assertEqual(self.next(), ("YES", []))
        for first, last, want in ((a, b, "YES"), (a + 1, b - 1, "YES"), (a + 1, b, "YES"), (a + 2, b, "NO"),
                                  (a, b - 2, "NO"), (a - 1, b, "NO"), (a, b + 1, "NO")):
            with self.subTest(first=first - a, last=last - b):
                self.write("log.md", LOG + own + fix(14, late(first, last)))
                self.assertEqual(self.next()[0], want)

    def test_each_unknown_state_is_settled_too(self):
        self.put_marker(agents=["agents:", "- agent a1: no file"])
        for state in sorted(set(STATES.values())):
            with self.subTest(state=state):
                self.inbox.unlink() if self.inbox.exists() else None
                self.stop_line("a1 " + state)
                open_state = state == "interrupted" or "unknown" in state
                self.assertEqual(self.next()[0], "NO" if open_state else "YES")

    def test_the_correction_entry(self):
        self.put_marker()
        self.stop_line()
        first = COUNT + 1
        own = entry(13, "- Done: work")
        last = COUNT + own.count("\n")
        right = late(first, last)
        for text, want in (
                (own, "NO"), (own + fix(14, right), "YES"), (own + fix(14), "NO"), (own + fix(14) + entry(15, right), "NO"),
                (own + fix(14, late(first + 1, last)), "NO"), (own + fix(14, late(first, last - 1)), "NO"),
                (own + fix(14, right + "0"), "NO"), (own + fix(14, right + "."), "NO"), (own + fix(14, "x " + right), "NO"),
                (own + fix(14, right, marker=123), "NO"), (own + fix(14, right, marker=2), "NO"),
                (own + entry(14, right), "NO"), (own + fix(14, "  " + right + "  "), "YES"),
                (fix(14), "YES"), ("\n" + fix(14), "YES"), (fix(14) + own, "YES"),
                ("loose\n" + fix(14), "NO"), ("loose\n" + fix(14, late(first, first)), "YES")):
            with self.subTest(text=text):
                self.write("log.md", LOG + text)
                self.assertEqual(self.next()[0], want)

    def test_the_head_number_is_not_the_marker_number(self):
        self.write("log.md", LOG + entry(12, "- Correction: written after hand-back, writer not known", "- Done: marker 12"))
        self.put_marker()
        self.stop_line()
        self.assertReason("no correction entry")

    def test_resume_entries_need_no_correction(self):
        self.put_marker(agents=["agents:", "- agent a1: no file"])
        self.stop_line("a1 interrupted")
        resumed = "\n" + entry(13, "- Settled: resumed a1: running (stop line 1)")
        self.write("log.md", LOG + resumed)
        self.assertEqual(self.next(), ("YES", []))
        after = COUNT + resumed.count("\n")
        self.append("\n" + entry(14, "- Done: y") + fix(15, late(after + 2, after + 4)))
        self.assertEqual(self.next(), ("YES", []))

    def test_newer_files_stand_in_a_correction_entry(self):
        self.put_marker()
        self.stop_line()
        self.write("briefs/a b.md", "x")
        self.write("b.md", "x")
        one, two = "- Late file: b.md", "- Late file: briefs/a b.md"
        for lines, left in (([], ["briefs/a b.md", "b.md"]), ([two], ["b.md"]), ([two, one], []),
                            ([one + "  ", " " + two], []),
                            ([two, "- Late file: x/b.md"], ["b.md"]), ([two, one + "."], ["b.md"]),
                            (["- Late file: briefs/a b.md, b.md"], ["briefs/a b.md", "b.md"]),
                            (["- Late file: `b.md`", two], ["b.md"]), (["- Late file:  b.md", two], ["b.md"])):
            with self.subTest(lines=lines):
                self.write("log.md", LOG + fix(13, *lines))
                self.assertEqual(self.next()[1], ["HANDED-BACK: newer than the marker, in no correction entry: " + p
                                                  for p in sorted(left)])
        odd = self.write("caf\u00e9\n.md", "x")
        self.write("log.md", LOG + fix(13, one, two, "- Late file: caf\\xe9\\x0a.md"))
        self.assertEqual(self.next(), ("YES", []))
        odd.unlink()
        self.write("log.md", LOG + fix(13) + entry(14, one, two))
        self.assertEqual(self.next()[0], "NO")
        self.write("log.md", LOG + fix(13))
        self.marker.unlink()
        self.put_marker(name="HANDED-BACK.12")
        self.assertEqual(self.next("--marker", "HANDED-BACK.12"), ("YES", []))

    def test_a_wrapped_line_with_a_longer_path_names_no_other_file(self):
        self.put_marker()
        self.stop_line()
        names = ("archive notes: report.md", "report.md")
        for name in names:
            self.write(name, "x")
        start = "HANDED-BACK: newer than the marker, in no correction entry: "
        for lines, left in ((["- Late file: archive\n  notes: report.md"], names), (["- Late file: " + names[0]], names[1:]),
                            (["- Late file: " + n for n in names], ())):
            with self.subTest(lines=lines):
                self.write("log.md", LOG + fix(13, *lines))
                self.assertEqual(self.next()[1], [start + n for n in left])
        # the case of the review: words, wrapped
        self.write("log.md", LOG + entry(13, "- Done: written after hand-back, writer not known: marker 12, archive",
                                         "  notes: report.md"))
        self.assertEqual(self.next()[1][1:], [start + n for n in names])

    def test_a_number_or_an_id_inside_a_path_settles_nothing(self):
        self.put_marker()
        self.stop_line()
        self.write("plans/revision 12/a.md", "x", -90)
        self.write("log.md", LOG + entry(13, "- Correction: written after hand-back, writer not known", HAND_BACK.replace(
            "files: HANDED-BACK", "files: plans/revision 12/")))
        self.assertReason("no correction entry")
        self.write("log.md", LOG)
        self.write("wave a9 b.md", "x", -90)
        self.stop_line("a9 interrupted")
        self.write("log.md", LOG + fix(13, "- Done: run stopped at hand-back, no result, stop line 2: \"./wave a9 b.md\""))
        self.assertReason("agent a9: `interrupted` in stop line 2, not settled")
        self.write("log.md", LOG + fix(13, "- Settled: run stopped at hand-back, no result: ./wave a9 b.md (stop line 2)"))
        self.assertReason("agent a9: `interrupted` in stop line 2, not settled")

    def test_a_marker_is_cancelled_only_by_its_exact_line(self):
        self.put_marker()
        self.stop_line()
        self.put_marker("Kit: 1\n", name="HANDED-BACK.3")
        for line, open_marker in (("- Cancelled: HANDED-BACK.3", False), ("  - Cancelled: HANDED-BACK.3 ", False),
                                  ("- Done: HANDED-BACK.3 cancelled.md", True), ("- Done: HANDED-BACK.3 cancelled", True),
                                  ("- Cancelled: HANDED-BACK.3 cancelled.md", True), ("- Cancelled: HANDED-BACK.3.", True),
                                  ("- Cancelled: HANDED-BACK.33", True), ("- Cancelled: old/HANDED-BACK.3", True),
                                  ("- Cancelled: `HANDED-BACK.3`", True), ("x - Cancelled: HANDED-BACK.3", True)):
            with self.subTest(line=line):
                self.write("log.md", LOG + fix(13, line))
                self.assertEqual(any(r.startswith("HANDED-BACK.3:") for r in self.next()[1]), open_marker)

    def test_words_or_text_around_a_line_settle_nothing(self):
        self.put_marker(agents=["agents:", "- agent a1: no file"])
        self.stop_line("a1 interrupted")
        self.write("late.md", "x")
        lines = {"correction": "- Correction: written after hand-back 12, writer not known",
                 "file": "- Late file: late.md", "agent": "- Settled: not resumed a1: ended (stop line 1)"}

        def answer(**kw):
            self.write("log.md", LOG + entry(13, *dict(lines, **kw).values()))
            return self.next()[0]
        self.assertEqual(answer(), "YES")
        for kind, words in (("correction", "- Done: written after hand-back, writer not known: marker 12"),
                            ("correction", "- Correction: written after hand-back HANDED-BACK.12, writer not known"),
                            ("correction", "- Correction: written after hand-back 12"), ("file", "- Done: late.md"),
                            ("agent", "- Settled: resumed a1 (stop line 1)"), ("agent", "- Settled: resumed a1: x"),
                            ("agent", "- Settled: resumed a1:  (stop line 1)"), ("agent", "resumed a1: runs, stop line 1"),
                            ("agent", "- Settled: a1: run stopped at hand-back, no result (stop line 1)"),
                            ("agent", "- settled: not resumed a1: ended (stop line 1)")):
            with self.subTest(words=words):
                self.assertEqual(answer(**{kind: words}), "NO")
        for kind, line in lines.items():
            for text in ("x " + line, line + " x", line + ".", "`" + line + "`", "\t" + line, line + "\t", line[2:],
                         line.replace(": ", ":\n  ", 1), line.replace(": ", ":  ", 1)):
                with self.subTest(text=text):
                    self.assertEqual(answer(**{kind: text}), "NO")

    def test_the_lines_that_check_prints_settle_each_kind(self):
        no_file, wrapper = "- agent a1: no file", "- agent a1: a1.txt"
        cut_off = "- Settled: %s (stop line 1)"
        late_line = ["- Correction: written after hand-back 12, writer not known"]
        for kind, agent, state, task, clock, answer, want in (
                ("runs", no_file, "interrupted", "running", None, "", [cut_off % "resumed a1: running"]),
                ("unread", no_file, "interrupted", "unreadable", None, "",
                 [cut_off % "not resumed a1: its state cannot be read"]),
                ("ended", no_file, "interrupted", "ended", None, "",
                 ["- Settling: resume a1 (stop line 1)", 
                  cut_off % "not resumed a1: it ended with its final answer"]),
                ("recover", wrapper, "interrupted", "ended", None, "", [cut_off % "run stopped at hand-back, no result: a1"]),
                ("no review", wrapper, "interrupted", "ended", "10:19", "", [cut_off % "not resumed a1: no valid review"]),
                ("saved", wrapper, "interrupted", "ended", "10:19", "x", [cut_off % "not resumed a1: its answer counts"]),
                ("wrapper runs", wrapper, "unknown before, running after", "running", None, "",
                 [cut_off % "not resumed a1: it runs and keeps its wait"]),
                ("wrapper unknown", wrapper, "unknown before and after", "unreadable", None, "",
                 [cut_off % "not resumed a1: its state is not known, it keeps its wait"]),
                ("lines", None, None, None, None, "", late_line + [late(COUNT + 1, COUNT + 4)]),
                ("files", None, None, None, None, "", late_line + [
                    "- Late file:  x.md", "- Late file: a: b, c.md", "- Late file: caf\\xe9\\x0a.md",
                    "- Late file: end\\x20\\x20"]),
                ("cancelled", None, None, None, None, "", late_line + ["- Cancelled: HANDED-BACK.3"])):
            with self.subTest(kind=kind):
                for path in list(self.focus.iterdir()):
                    path.unlink()
                self.write("log.md", LOG)
                self.put_marker(agents=["agents:", agent] if agent else ["agents: none"])
                self.write("a1.txt", answer, -90)
                if clock:
                    self.at("a1.txt.exit", "0", clock)
                self.stop_line(*(["a1 " + state] if state else []))
                if kind == "lines":
                    self.append("\n" + entry(13, "- Done: x"))
                    want = late_line + [late(COUNT + 2, COUNT + 4)]
                for name in (" x.md", "a: b, c.md", "caf\u00e9\n.md", "end  ") if kind == "files" else ():
                    self.write(name, "x")
                if kind == "cancelled":
                    self.put_marker("Kit: 1\n", name="HANDED-BACK.3")
                tasks = ["--task", "a1=" + task] if task else []
                code, answers, out, _ = self.check(*tasks)
                self.assertEqual((code, answers), (1, ("DONE", "NO")))
                self.assertEqual(self.to_write(out), want)
                old = self.log.read_text(encoding="utf-8")
                for lines in [want] if kind != "ended" else [want, want[1:]]:
                    self.write("log.md", old + "\n" + entry(14, *lines))
                    code, answers, out, _ = self.check(*tasks)
                    self.assertEqual((code, answers, self.to_write(out)), (0, ("DONE", "YES"), []))

    def test_no_line_is_printed_for_an_unsure_agent_or_a_changed_log(self):
        self.put_marker()
        self.stop_line("a9 interrupted")
        self.assertEqual(self.to_write(self.check()[2]), [])
        self.append(entry(13, "- Done: x"))
        self.assertEqual(len(self.to_write(self.check()[2])), 2)
        self.assertEqual(self.to_write(self.check(saved="3:" + "0" * 64)[2]), [])

    def test_a_stop_line_is_no_success_for_an_unreadable_list_in_both_answers(self):
        self.put_marker(agents=["agents:", "- agent a1: no file", "- agent b 2: no file"])
        self.stop_line("a1 finished before the stop")
        self.assertEqual(self.stop("--task", "a1=ended"), ("WAIT", [field("agents", "unreadable")]))
        self.assertEqual(self.next("--task", "a1=ended"), ("NO", [
            "HANDED-BACK: marker: field agents unreadable",
            "HANDED-BACK: stop line 1 is no success: field agents of the marker unreadable"]))

    def test_other_markers_are_judged_too(self):
        self.put_marker()
        self.stop_line()
        early = LOG[:LOG.index("## 12")]
        self.put_marker(name="HANDED-BACK.2", number=2, count=early.count("\n"), digest=sha(early))
        answer, reasons = self.next()
        self.assertEqual(answer, "NO")
        self.assertEqual({r.split(":")[0] for r in reasons}, {"HANDED-BACK.2"})
        self.assertTrue(any("no stop line" in r for r in reasons))
        self.append(fix(13, "- Cancelled: HANDED-BACK.2"))
        self.assertEqual(self.next(), ("YES", []))
        self.write("log.md", LOG + fix(13, "- Cancelled: HANDED-BACK.25"))
        self.assertEqual(self.next()[0], "NO")
        self.write("log.md", LOG + fix(13, "- Cancelled: HANDED-BACK.2"))
        self.put_marker("Kit: 1\nKit: 2\n", name="HANDED-BACK.3")
        self.assertEqual({r.split(":")[0] for r in self.next()[1]}, {"HANDED-BACK.3"})

    def test_no_marker(self):
        code, answers, out, _ = self.check()
        self.assertEqual((code, answers), (1, ("STOP NOW", "NO")))
        self.assertEqual(self.reasons(out, "stop") + self.reasons(out, "next"), ["no marker"] * 2)


class ScanFolder(Base):
    def test_skip_leaves_out_what_it_names_and_nothing_else(self):
        for name in ("a/x", "a/b/x", "b/x", "ab", "x"):
            self.write(name, "x")

        def names(*skip):
            return [path for path, _ in lead_handover.scan_folder(str(self.focus), *skip)]

        every = ["a/b/x", "a/x", "ab", "b/x", "log.md", "next.md", "x"]
        for skip, left_out in (((), ()), (([],), ()), ((["a"],), ("a/b/x", "a/x")), ((["x"],), ("x",)),
                               ((["a/b", "ab"],), ("a/b/x", "ab")), ((["none"],), ())):
            with self.subTest(skip=skip):
                self.assertEqual(names(*skip), [name for name in every if name not in left_out])
        (self.focus / "b").chmod(0)
        try:
            self.assertEqual(names(["b"]), [name for name in every if name != "b/x"])       # it is not opened
            with self.assertRaises(lead_handover.Unreadable):
                names()
        finally:
            (self.focus / "b").chmod(0o700)


class LinesOfTheSharedReader(Base):
    """An entry is judged by the lines and the fields that `focus_check` sees in the log."""
    NOT_RESUMED = "- Settled: not resumed a1: it ended (stop line 1)"

    def cut_off(self):
        self.put_marker(agents=["agents:", "- agent a1: no file"])
        self.stop_line("a1 interrupted")

    def test_a_correction_with_other_line_ends(self):
        self.put_marker()
        self.stop_line()
        text = entry(13, "- Done: x") + fix(14, late(COUNT + 1, COUNT + 3), "- Late file: late.md")
        self.write("late.md", "x")
        for name, new in (("CRLF", text.replace("\n", "\r\n")),
                          ("CR", text.replace("not known\n", "not known\r"))):
            with self.subTest(name=name):
                self.write("log.md", LOG + new)
                self.assertEqual(self.check()[:2], (0, ("DONE", "YES")))

    def test_a_blank_line_with_a_carriage_return_is_no_late_line(self):
        self.put_marker()
        self.stop_line()
        self.append("\r\n \t\r\n")
        self.assertEqual(self.check()[:2], (0, ("DONE", "YES")))

    def test_the_other_line_ends_settle_an_agent_and_cancel_a_marker(self):
        self.cut_off()
        self.put_marker(name="HANDED-BACK.12")
        self.append((entry(13, self.NOT_RESUMED) + fix(14, "- Cancelled: HANDED-BACK.12")).replace("\n", "\r\n"))
        self.assertEqual(self.check()[:2], (0, ("DONE", "YES")))

    def test_an_entry_after_a_lone_carriage_return_is_not_of_the_resume_entry(self):
        self.cut_off()
        self.append((entry(13, self.NOT_RESUMED) + entry(14, "- Done: x")).replace("\n", "\r") + "\n")
        self.assertEqual(self.next(), ("NO", [
            "HANDED-BACK: log.md: lines %d-%d after the marker's count, and no correction entry" % (COUNT + 1, COUNT + 1)]))

    def test_a_field_after_other_white_space_makes_an_entry_no_resume_entry(self):
        self.cut_off()
        for field in ("-\u00a0Done: x", "- \u2003Done: x", "- Done: x"):
            with self.subTest(field=ascii(field)):
                self.write("log.md", LOG + entry(13, self.NOT_RESUMED, field))
                self.assertEqual(self.next(), ("NO", [
                    "HANDED-BACK: log.md: lines %d-%d after the marker's count, and no correction entry"
                    % (COUNT + 1, COUNT + 4)]))
        for field in ("-\u00a0Result: x", "- Result : x", "- Intent : x", "Context after take-over: 45k"):
            with self.subTest(field=ascii(field)):
                self.write("log.md", LOG + entry(13, self.NOT_RESUMED, field))
                self.assertEqual(self.next(), ("YES", []))

    def test_a_late_file_is_named_only_as_it_is_printed(self):
        self.put_marker()
        self.stop_line()
        self.write("caf\u00e9.md", "x")
        self.append(fix(13, "- Late file: caf\u00e9.md"))
        code, answers, out, _ = self.check()
        self.assertEqual((code, answers), (1, ("DONE", "NO")))
        self.assertIn("- Late file: caf\\xe9.md", self.to_write(out))
        self.write("log.md", LOG + fix(13, "- Late file: caf\\xe9.md"))
        self.assertEqual(self.check()[:2], (0, ("DONE", "YES")))


class ExitTwo(Base):
    def test_what_cannot_be_read(self):
        self.put_marker()
        self.stop_line()
        def bad_bytes():
            self.log.write_bytes(b"\xff\n")
        def folder(path):
            path.unlink()
            path.mkdir()
        for name, damage in (("log.md", bad_bytes), ("log.md", lambda: folder(self.log)), ("log.md", self.log.rmdir),
                             ("inbox.md", lambda: folder(self.inbox)), ("HANDED-BACK", lambda: folder(self.marker)),
                             ("HANDED-BACK", lambda: (self.marker.rmdir(), self.marker.symlink_to("log.md"))),
                             ("HANDED-BACK.4", lambda: (self.focus / "HANDED-BACK.4").mkdir())):
            with self.subTest(name=name):
                damage()
                code, _, out, err = self.check()
                self.assertEqual((code, out), (2, ""))
                self.assertIn(name, err)
                if name == "log.md" and not self.log.exists():
                    self.write("log.md", LOG)
                if name == "inbox.md":
                    self.inbox.rmdir()
                if self.marker.is_symlink():
                    self.marker.unlink()
                    self.put_marker()

    def test_usage_errors(self):
        self.put_marker(agents=["agents:", "- agent a1: no file"])
        saved = ["--saved", "%d:%s" % (COUNT, sha(LOG))]
        focus = ["--focus", self.focus]
        stop = ["stopline"] + focus + ["--lead", "L1"]
        for argv in ([], ["go"], ["check"] + focus, ["check"] + saved, ["check"] + focus + ["--saved", "3"],
                     ["check"] + focus + ["--saved", "3:abc"],
                     ["check"] + focus + saved + ["--task", "b=ended"], ["check"] + focus + saved + ["--task", "a1=gone"],
                     ["check"] + focus + saved + ["--task", "a1=ended", "--task", "a1=ended"],
                     ["check"] + focus + saved + ["--task", "a1"],
                     ["check"] + focus + saved + ["--marker", "HANDED-BACK.9"],
                     ["check"] + focus + saved + ["--marker", "log.md"],
                     ["mark"] + focus, ["mark", "--kit", "1"], ["mark"] + focus + ["--kit", " "],
                     ["mark"] + focus + ["--kit", "1", "--agent", "a1"],
                     ["mark"] + focus + ["--kit", "1", "--process", "x=y"],
                     stop, stop + ["--before", "--after"], stop + ["--after"], stop + ["--before", "--lead-state", "stopped"],
                     stop + ["--after", "--lead-state", "gone"], stop[:-1] + ["L;1", "--before"],
                     stop[:-1] + ["L\n1", "--before"], stop[:-2] + ["--before"],
                     ["brief"] + focus + saved, ["brief"] + focus + saved + ["--harness", "x"]):
            with self.subTest(argv=argv):
                code, out, err = run_tool(*argv)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err.startswith("usage error: "), err)
        self.assertEqual(sorted(p.name for p in self.focus.iterdir()), ["HANDED-BACK", "log.md", "next.md"])

    def test_an_id_that_is_not_one_word_is_a_usage_error_without_a_marker_too(self):
        for argv in (["check", "--focus", self.focus, "--saved", "%d:%s" % (COUNT, sha(LOG)), "--task", "a;1=ended"],
                     ["stopline", "--before", "--focus", self.focus, "--lead", "L 1"]):
            with self.subTest(argv=argv):
                code, out, err = run_tool(*argv)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("one word", err)

    def test_a_line_that_cannot_be_written(self):
        self.put_marker()
        self.stop_line()
        for error in (OSError, ValueError, AttributeError):
            for method in ("write", "flush"):
                with self.subTest(error=error, method=method):
                    stream = mock.Mock(spec=["write", "flush"])
                    getattr(stream, method).side_effect = [error()] + [None] * 50
                    with mock.patch.object(sys, "stdout", stream):
                        code = lead_handover.main(["check", "--focus", str(self.focus), "--saved",
                                                   "%d:%s" % (COUNT, sha(LOG))])
                    self.assertEqual(code, 2)
                    self.assertIn(mock.call("next lead can work: YES\n"), stream.write.call_args_list)

    def test_output_is_one_ascii_line_each(self):
        self.put_marker()
        self.write("caf\u00e9\nYES.md", "x")
        self.assertIn("newer than the marker: caf\\xe9\\x0aYES.md", self.stop()[1])

    def test_help(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}
        total = 0
        for part in ([], ["mark"], ["check"], ["stopline"], ["brief"]):
            done = subprocess.run([sys.executable, str(SOURCE)] + part + ["--help"], stdout=subprocess.PIPE, env=env,
                                  cwd=str(self.tmp), timeout=60)
            text = done.stdout.decode("ascii")
            self.assertEqual(done.returncode, 0)
            self.assertIn(" ".join(["lead_handover.py"] + part), text)
            self.assertEqual("[--lead-state ended]" in text, not part or part[0] in ("check", "brief"))
            total += len(text.splitlines())
            if not part:
                for words in (text, lead_handover.__doc__):
                    for part in ("any other line, or one that is missing, gives WAIT and never YES. A doubt alone is never STOP NOW",
                                 "Each WAIT says what ends it; after the owner's word go on with stopline.",
                                 "in place of YES the first answer is NO STOP", "else 1 (NO STOP too)"):
                        self.assertIn(part, " ".join(words.split()))
                    self.assertIn("A list that stopline cannot read ends in `stop failed`, outside this tool, and goes back to the "
                                  "owner.", words.splitlines())
        self.assertLess(total, 60)

    def test_as_a_command_the_exit_code_and_nothing_written(self):
        self.put_marker()
        self.stop_line()
        before = sorted((str(p), p.stat().st_mtime_ns) for p in self.tmp.rglob("*"))
        argv = [sys.executable, str(SOURCE), "check", "--focus", str(self.focus), "--saved"]
        for saved, code in (("%d:%s" % (COUNT, sha(LOG)), 0), ("1:" + "0" * 64, 1), ("x", 2)):
            done = subprocess.run(argv + [saved], stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(self.tmp),
                                  timeout=60)
            self.assertEqual(done.returncode, code, done.stderr)
        self.assertEqual(sorted((str(p), p.stat().st_mtime_ns) for p in self.tmp.rglob("*")), before)


class Stopline(Base):
    def setUp(self):
        super().setUp()
        self.put_marker(agents=["agents:", "- agent a1: no file", "- agent a2: x.txt"],
                        processes=["processes:", "- pid 7: c | o"])
        self.record = self.focus / "stop" / "12.before"

    def before(self, *argv, lead="L1"):
        return run_tool("stopline", "--before", "--focus", self.focus, "--lead", lead, *argv)

    def after(self, *argv, lead="L1", state="stopped"):
        return run_tool("stopline", "--after", "--focus", self.focus, "--lead", lead, "--lead-state", state, *argv)

    def test_before_records_the_states_now(self):
        self.pids = {"7": ("running", "c")}
        self.assertEqual(self.before("--task", "a1=running")[0], 0)
        self.assertEqual(json.loads(self.record.read_text()), {
            "marker": 12, "lead": "L1", "agents": {"a1": "running", "a2": "unreadable"}, "pids": {"7": "running"}})
        self.assertFalse(self.inbox.exists())

    def test_an_older_record_is_put_away(self):
        for lead in ("L1", "L2", "L3"):
            self.assertEqual(self.before(lead=lead)[0], 0)
        self.assertEqual(sorted(os.listdir(str(self.focus / "stop"))), ["12.before", "12.before.1", "12.before.2"])
        self.assertEqual([json.loads((self.focus / "stop" / n).read_text())["lead"]
                          for n in ("12.before.1", "12.before.2", "12.before")], ["L1", "L2", "L3"])

    def test_the_table_of_states(self):
        for (old, new), words in STATES.items():
            with self.subTest(old=old, new=new):
                ps = {"ended": ("ended", None), "running": ("running", "c"), "unreadable": ("unreadable", None)}
                self.pids = {"7": ps[old]}
                self.assertEqual(self.before("--task", "a1=" + old, "a2=ended")[0], 0)
                self.pids = {"7": ps[new]}
                self.assertEqual(self.after("--task", "a1=" + new)[0], 0)
                line = self.inbox.read_text().splitlines()[-1]
                self.assertRegex(line, r"^old lead stopped 12: \d{4}-\d\d-\d\d \d\d:\d\d L1 stopped; a1 %s; "
                                       r"a2 finished before the stop; pid 7 %s$" % (words, words))
                self.assertFalse(self.record.exists())
        self.assertEqual(self.stop()[0], "DONE")

    def test_the_words_of_the_table(self):
        self.assertEqual([STATES[b, a] for b in ("ended", "running", "unreadable")
                          for a in ("ended", "running", "unreadable")],
                         ["finished before the stop"] * 3
                         + ["interrupted", "running", "running before, unknown after", "unknown before, ended after",
                            "unknown before, running after", "unknown before and after"])

    def test_no_record_means_unreadable_before(self):
        self.assertEqual(self.after("--task", "a1=ended", "a2=running", state="running")[0], 0)
        self.assertRegex(self.inbox.read_text(), r"^stop failed 12: .* L1 running; a1 unknown before, ended after; "
                                                 r"a2 unknown before, running after; pid 7 unknown before, ended after\n$")
        self.after(state="unreadable")
        self.assertRegex(self.inbox.read_text().splitlines()[1], "^stop failed 12: .* L1 unreadable;")

    def test_a_record_that_does_not_fit(self):
        self.write("inbox.md", "old\n")
        self.before(lead="L2")
        good = self.record.read_text()
        for text in (good, "{", "[]", good.replace("L2", "L1").replace("12", "13"),
                     good.replace("L2", "L1").replace("unreadable", "gone"), '{"marker": 12, "lead": "L1"}'):
            with self.subTest(text=text):
                self.record.write_text(text)
                code, _, err = self.after()
                self.assertEqual(code, 2)
                self.assertRegex(err, "12.before: (cannot be parsed|names another lead)")
                self.assertEqual(self.inbox.read_text(), "old\n")
                self.assertTrue(self.record.exists())
        self.record.unlink()
        self.write("stop/real", good.replace("L2", "L1"))
        self.record.symlink_to("real")
        self.assertEqual(self.after()[0], 2)
        self.assertEqual(self.inbox.read_text(), "old\n")

    def test_the_append_is_one_write(self):
        self.write("inbox.md", "no line feed")
        real, seen = os.write, []

        def write(fd, data):
            seen.append(data)
            return real(fd, data)
        with mock.patch.object(os, "write", write):
            self.assertEqual(self.after()[0], 0)
        self.assertEqual(len(seen), 1)
        self.assertRegex(self.inbox.read_text(), "^no line feed\nold lead stopped 12: [^\n]*\n$")
        self.after()
        self.assertNotIn("\n\n", self.inbox.read_text())

    def test_a_short_write_is_exit_2(self):
        real = os.write
        with mock.patch.object(os, "write", lambda fd, data: real(fd, data[:5])):
            self.assertEqual(self.before()[0], 2)
            self.record.unlink()
            self.assertEqual(self.after()[0], 2)

    def test_a_link_or_another_kind_is_exit_2(self):
        other = self.tmp / "other"
        other.write_text("")
        self.inbox.symlink_to(other)
        self.assertEqual(self.after()[0], 2)
        self.assertEqual(other.read_text(), "")
        self.inbox.unlink()
        for make in (lambda p: p.mkdir(), lambda p: os.mkfifo(str(p))):
            make(self.inbox)
            self.assertEqual(self.after()[0], 2)
            self.inbox.rmdir() if self.inbox.is_dir() else self.inbox.unlink()
        away = self.tmp / "away"
        away.mkdir()
        for make in (lambda p: p.symlink_to(away), lambda p: p.write_text("")):
            make(self.focus / "stop")
            self.assertEqual((self.before()[0], self.after()[0]), (2, 2))
            (self.focus / "stop").unlink()
        self.assertEqual(list(away.iterdir()), [])
        self.assertFalse(self.inbox.exists())

    def test_a_ps_that_fails_is_a_state(self):
        self.pids = {"7": ("unreadable", None)}
        self.assertEqual((self.before()[0], self.after()[0]), (0, 0))
        self.assertIn("pid 7 unknown before and after", self.inbox.read_text())

    def test_no_marker_and_no_number(self):
        self.put_marker("Kit: 0.1.9\n")
        code, _, err = self.before()
        self.assertEqual(code, 2)
        self.assertIn("its entry number cannot be read", err)
        self.marker.unlink()
        self.assertEqual((self.before()[0], self.after()[0]), (1, 1))
        self.assertEqual(sorted(p.name for p in self.focus.iterdir()), ["log.md", "next.md"])
        shutil.rmtree(str(self.focus))
        self.assertEqual(self.before()[0], 2)

    def test_a_marker_with_an_unreadable_list_has_no_success(self):
        agents, one = ["agents:", "- agent a1: no file"], ["agents: none"]
        for lists, name in (({"agents": agents + ["- agent b 2: no file"]}, "agents"),
                             ({"agents": one, "processes": ["Background processes: pid 77 sleep 60"]}, "processes")):
            with self.subTest(field=name):
                self.put_marker(**lists)
                there = sorted(self.focus.rglob("*"))
                for run in (self.before, self.after):
                    code, out, err = run()
                    self.assertEqual((code, out), (2, ""))
                    self.assertIn("field %s unreadable" % name, err)
                    self.assertEqual(sorted(self.focus.rglob("*")), there)
                self.stop_line(*(["a1 finished before the stop"] if name == "agents" else []))
                answer, reasons = self.stop(*(["--task", "a1=ended"] if name == "agents" else []))
                self.assertEqual((answer, reasons), ("WAIT", [field(name, "unreadable")]))
                self.assertEqual(self.next()[0], "NO")
                self.inbox.unlink()

    def test_an_archived_marker(self):
        self.marker.rename(self.focus / "HANDED-BACK.12")
        self.assertEqual(self.before("--marker", "HANDED-BACK.12")[0], 0)
        self.assertEqual(self.after("--marker", "HANDED-BACK.12")[0], 0)
        self.assertEqual(self.stop("--marker", "HANDED-BACK.12")[0], "DONE")


NOT_JUDGED = "left to do: nothing was judged: write and rename nothing, tell the main session"


def added(text):
    """(the other lines, the added lines): each from `left to do` on, with the lines below it that begin with two spaces."""
    rest, left, on = [], [], False
    for line in text.splitlines():
        on = line.startswith("left to do") or on and line.startswith("  ")
        (left if on else rest).append(line)
    return rest, left


def says_numbers(text):
    """The entry numbers that a marker gives: in its `Log:` line, in the older forms and in its Result, not in the name of a file."""
    lines = [line.strip() for line in text.splitlines() if not re.match(r"- (agent|pid) [^:]+: ", line)]
    return {int(n) for form in (r"(?i)^(?:- )?log:?\s+entry:?\s+(\d+)", r"(?i)last log entry:? +(\d+)", r"\(intent\s+(\d+)\)")
            for line in lines for n in re.findall(form, line)}


@functools.lru_cache(maxsize=64)
def cancel_lines(log):
    """(the marker that it cancels, the first line of its entry) for each cancel line, as the tool reads them: in an entry of the log."""
    return [(line[len("- Cancelled: "):], e.first) for e in lead_handover.Log(log).entries for line in e.lines if line.startswith("- Cancelled: ")]


def cancels(name, log, after=0):
    """True if an entry of the log behind the first AFTER lines cancels this marker."""
    return any(what == name and first > after for what, first in cancel_lines(log))


def order_of_y5(test, name, tasks, rest, left):
    """What holds for the added lines LEFT of every call: they name no command and no new stop line, and a rename is ordered
    exactly when the folder and the other lines REST show each condition. NAME: the marker of the call; TASKS: its --task."""
    files = {p.name: p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None
             for p in test.focus.iterdir() if p.name.startswith("HANDED-BACK")}
    inbox = test.inbox.read_text(encoding="utf-8") if test.inbox.exists() else ""
    ids = {i for text in files.values() for i in re.findall(r"^- agent (\S+):", text or "", re.M)} | set(re.findall(r"; (\S+) ", inbox))
    at = left.index("left to do for HANDED-BACK, now:") + 1 if "left to do for HANDED-BACK, now:" in left else None
    order = at and left[at]
    number = re.search(r"^Log: entry (\d+)", files.get(name) or "", re.M)
    number = int(number[1]) if number else None
    # the line that orders the rename is searched too, but for the one rename that it may order: to this very name
    new = "HANDED-BACK.%s" % number
    text = "\n".join(line.replace("rename HANDED-BACK to %s (" % new, "(", 1) if k == at else line for k, line in enumerate(left))
    any_id = "(?:%s)" % "|".join(map(re.escape, sorted(ids, key=len, reverse=True))) if ids else "(?!)"
    # an id is no word of an instruction, and these are names of the rename, not an order for one
    text = re.sub(r"\bagent %s(?=[ :,])|--task=%s=|\bleaves out %s(?:, %s)*" % ((any_id,) * 4), "", text)
    text = re.sub("renames? nothing|after a rename call check|the (Intent|Result) of the rename", "", text)
    test.assertNotRegex(text, r"\bstopline\b|\bmark\b|new stop line|renam")
    if order:
        test.assertTrue(left[at + 1].endswith("check again with --marker " + new), left)
    clean = False
    if name == "HANDED-BACK" and number is not None:
        log = test.log.read_text(encoding="utf-8")
        others = {f: body for f, body in files.items() if f != name}
        cut = [f for f in others if cancels(f, log)]
        first = min(int(n) for f, body in files.items() if f not in cut for n in re.findall(r"(\d+) lines", body or ""))
        clean = ("stop the old lead: DONE" in rest and "next lead can work: YES" in rest and not any(x.startswith("write in log.md") for x in rest)
                 and set(re.findall(r"^- agent (\S+):", files[name], re.M)) <= {x.partition("=")[0] for x in tasks.split()}
                 and "- Correction: written after hand-back %d, writer not known\n" % number in log
                 and not any(int(f.partition(".")[2]) == number or not re.search(r"^Log: entry \d", body or "", re.M)
                             or number in says_numbers(body) for f, body in others.items())
                 and not any(re.fullmatch(r"HANDED-BACK\.0*%d" % number, what) for what, _ in cancel_lines(log))
                 and not cancels("HANDED-BACK", log, first))
    test.assertEqual(bool(order) and "rename HANDED-BACK to %s (" % new in order, clean, rest + left)


class AddedLines(Base):
    """The lines that `check` prints below its answers on what is still to do, each written out here once."""
    OLD = ("--marker", "HANDED-BACK.12")
    WAIT = "also no line above or in a note"
    ENTRY = "- Correction: written after hand-back 12, writer not known"
    FIRST = ["left to do for HANDED-BACK, before any further write:",
             "  1. one correction entry, also with nothing to correct, with this line alone on its line and the Intent of the rename:",
             "  " + ENTRY, "  2. run check again; rename nothing before it says so"]
    RENAME = ["left to do for HANDED-BACK, now:",
              "  1. rename HANDED-BACK to HANDED-BACK.12 (its Intent stands in the correction entry, else first in an entry of its "
              "own, then check again)",
              "  2. the Result of the rename in the next entry, then check again with --marker HANDED-BACK.12"]
    TELL = 'tell the main session (docs/hand-back.md, "Tell the main session")'
    CANCELLED = ["left to do: the log cancels a HANDED-BACK, and with none there check cannot judge the markers before that line: "
                 "rename nothing, tell the main session"]
    STEPS = ["left to do, in this order:",
             "  1. for each agent above the ONE line whose head fits it, then run check again before you write another, in an entry "
             "with no other field than Intent and Result; a reason below the second answer with no line above: tell the main session",
             "  2. for lines and files: one correction entry with the Correction line and each Late line above; a Cancelled line only "
             "when the main session says so",
             "  3. run check again; rename nothing before it says so"]
    DONE = ["left to do: nothing that check can see"]
    HASH = ["left to do: write nothing, " + WAIT + "; stop and tell the main session"]
    UNREAD = ["left to do: the marker cannot be read whole: ask the main session; until it has answered, write and rename nothing, " + WAIT]
    NO_MARKER = ["left to do: no marker: the next lead writes nothing, " + WAIT + "; the main session asks the harness whether the old "
                 "lead ended; after a rename call check with --marker HANDED-BACK.<n>"]

    def stop_reason(self, reason="no stop line of this marker in inbox.md", name="HANDED-BACK", number=12):
        return ["left to do: %s of entry %d: %s: write and rename nothing, %s; %s" % (name, number, reason, self.WAIT, self.TELL)]

    def contrary_line(self, name, number, *agents):
        """AGENTS: "<id> `<last state>`[+] <--task>"; `+`: something older shows an end."""
        seen = [re.fullmatch(r"(\S+) (`.*`)(\+?) (\w+)", agent).groups() for agent in agents]
        return ["left to do: %s of entry %d: %s: write and rename nothing, %s; %s" % (name, number, "; ".join(
            "agent %s: the last stop line shows %s%s, --task says %s"
            % (agent, state, " and an older stop line or its .exit file shows an end" if older else "", given)
            for agent, state, older, given in seen), self.WAIT, self.TELL)]

    def later(self, name="HANDED-BACK.12"):
        return ["left to do: the answer above is for %s only; HANDED-BACK is there: call check without --marker first, with --task for "
                "each agent that HANDED-BACK lists, and for no other; until then write nothing, %s" % (name, self.WAIT)]

    def taken(self, name="HANDED-BACK.12"):
        return ["left to do: %s is there already, or cannot be looked at: rename nothing, leave it and HANDED-BACK as they are, write "
                "nothing more, %s; %s" % (name, self.WAIT, self.TELL)]

    def open_line(self, name, agent, call="HANDED-BACK"):
        return ("left to do: %s has an open line on agent %s, and this call is about %s: write and rename nothing, %s; read the state "
                "of agent %s and %s" % (name, agent, call, self.WAIT, agent, self.TELL))

    def ask_all(self, name, *states):
        """STATES: `<id>=<the state given, or <state>>` of each agent that the marker lists."""
        return ["left to do: --task is missing for an agent that %s lists: read the state of each from the harness or the end of its "
                "transcript and call check again with %s (<state>: ended, running, or unreadable for one that cannot be found or read); "
                "until then write and rename nothing, %s" % (name, " ".join("--task=" + s for s in states), self.WAIT)]

    def left(self, *argv, **kw):
        """(exit code, the two answers, the lines on what is left to do)."""
        code, answers, out, _ = self.check(*argv, **kw)
        return code, answers, self.parts(out)[1]

    def parts(self, out):
        """(the other lines, the lines on what is left to do); these stand together, the notes behind them."""
        lines = out.splitlines()
        at = [k for k, line in enumerate(lines) if line.startswith("left to do")]
        end = next((k for k in range(at[-1] + 1, len(lines)) if not lines[k].startswith("  ")), len(lines)) if at else 0
        self.assertTrue(at and all(line.startswith(("left to do", "  ")) for line in lines[at[0]:end]), out)
        return lines[:at[0]] + lines[end:], lines[at[0]:end]


class LeftToDo(AddedLines):
    """What `check` prints below its answers on what is still to do; it changes no answer."""

    def test_the_entry_then_the_rename_then_nothing(self):
        # Wrong versions: YES is silent; the rename is printed before the entry is there.
        self.put_marker()
        self.stop_line()
        yes = (0, ("DONE", "YES"))
        self.assertEqual(self.left(), yes + (self.FIRST,))
        self.append(fix(13))
        self.assertEqual(self.left(), yes + (self.RENAME,))
        self.marker.rename(self.focus / "HANDED-BACK.12")
        self.assertEqual(self.left(*self.OLD), yes + (self.DONE,))
        self.write("log.md", LOG)
        self.assertEqual(self.left(*self.OLD), yes + ([
            "left to do for HANDED-BACK.12: one correction entry with this line alone on its line:", "  " + self.ENTRY],))

    def test_a_line_to_write_comes_before_the_entry_also_on_yes(self):
        # Wrong version: only a reason of the second answer counts, and `before any further write` stands below a line to write.
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        self.write("a1.txt", "", -90)
        self.at("a1.txt.exit", "0", "10:15")
        self.stop_line("a1 finished before the stop")
        line = "- Settled: not resumed a1: no valid review (stop line 1)"
        ended = ("--task", "a1=ended")
        self.assertEqual((self.left(*ended), self.to_write(self.check(*ended)[2])), ((0, ("DONE", "YES"), self.STEPS), [line]))
        self.assertEqual((self.left(), self.to_write(self.check()[2])), ((0, ("DONE", "YES"), self.ask_all("HANDED-BACK", "a1=<state>")), [line]))
        self.append(entry(13, line))
        self.assertEqual((self.left(*ended), self.to_write(self.check(*ended)[2])), ((0, ("DONE", "YES"), self.FIRST), []))

    def test_no_line_names_a_rename_while_something_stands_at_the_new_name(self):
        # Wrong versions: the archive is not looked at; only a file counts; a link to nothing or a failed look counts as free.
        early = LOG.replace("- Done: ", "- Cancelled: HANDED-BACK.12\n- Done: ")       # else a folder or a link there is exit 2
        archive, real = self.focus / "HANDED-BACK.12", lead_handover.present

        def fails(path):
            if path == str(archive):
                raise focus_check.Unreadable(path, "no permission")
            return real(path)

        for what, log in (("file", LOG), ("folder", early), ("link", early), ("look", LOG)):
            with self.subTest(what=what):
                self.write("inbox.md", "")
                self.stop_line()
                self.write("log.md", log)
                self.put_marker(count=log.count("\n"), digest=sha(log))
                if what == "file":
                    self.put_marker(self.mark_text().replace("0.1.9", "0.1.8"), name="HANDED-BACK.12")
                elif what == "folder":
                    archive.mkdir()
                elif what == "link":
                    archive.symlink_to("nowhere")
                saved = "%d:%s" % (log.count("\n"), sha(log))
                with mock.patch.object(lead_handover, "present", fails if what == "look" else real):
                    for text in ("", fix(13)):
                        self.append(text)
                        self.assertEqual(self.left(saved=saved), (0, ("DONE", "YES"), self.taken()))
                        self.assertEqual(self.check(saved=saved)[2].splitlines(), [      # the whole output: no other line names it
                            "stop the old lead: DONE", "  stop line 1 of marker 12 is a success", "next lead can work: YES"] + self.taken())
                    self.write("new.txt", "x")
                    self.assertEqual(self.left(saved=saved), (1, ("DONE", "NO"), self.taken()))
                    (self.focus / "new.txt").unlink()
                if what == "folder":
                    archive.rmdir()
                elif what != "look":
                    archive.unlink()
                # The log cancels a `.12`, there or not: its number is taken. So the rows folder and link hold only that the lines stay
                # the same with such a thing there. Without the cancel line it is exit 2, which needs no look at the name.
                self.assertEqual(self.left(saved=saved)[2], self.taken() if log == early else self.RENAME)

    def test_no_rename_is_printed_that_ends_the_next_check_in_exit_2(self):
        # Wrong versions: a cancelled HANDED-BACK is renamed like any other; any old Cancelled line holds the rename.
        held = self.CANCELLED
        cancel, early = entry(13, "- Cancelled: HANDED-BACK"), LOG[:LOG.index("## 12")]
        old = early + cancel.replace("## 13", "## 3") + LOG[len(early):]
        # The third row: a cancel line on each side of the count; the latest one decides.
        for log, below, older, want in ((LOG, cancel, False, held), (old, "", False, self.RENAME), (old, cancel, False, held),
                                        (old, "", True, held)):
            with self.subTest(old=log is old, below=bool(below), older=older):
                self.write("inbox.md", "")
                self.stop_line(number=2)
                self.stop_line()
                self.put_marker(count=log.count("\n"), digest=sha(log))
                if older:
                    self.put_marker(name="HANDED-BACK.2", number=2, count=early.count("\n"), digest=sha(early))
                text = log + below
                now = text + entry(14, self.ENTRY, self.ENTRY.replace("back 12", "back 2"),
                                   late((early if older else log).count("\n") + 1, text.count("\n")))
                self.write("log.md", now)
                saved = "%d:%s" % (now.count("\n"), sha(now))
                self.assertEqual(self.left(saved=saved), (0, ("DONE", "YES"), want))
                self.marker.rename(self.focus / "HANDED-BACK.12")
                self.assertEqual(self.check(*self.OLD, saved=saved)[0], 2 if want == held else 0)
                (self.focus / "HANDED-BACK.12").unlink()

    def test_the_states_that_no_line_of_the_log_settles(self):
        self.assertEqual(self.left(), (1, ("STOP NOW", "NO"), self.NO_MARKER))
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        for stop, task, want in (
                ("running", "ended", "a1 `running` ended"),
                ("finished before the stop", "running", "a1 `finished before the stop` running")):
            self.write("inbox.md", "")
            self.stop_line("a1 " + stop)
            self.assertEqual(self.left("--task", "a1=" + task), (1, ("WAIT", "NO"), self.contrary_line("HANDED-BACK", 12, want)))
        self.write("inbox.md", "")
        self.stop_line("a1 finished before the stop")
        self.stop_line("a1 running", word="stop failed", lead="running")       # after a success: the latest one counts
        self.assertEqual(self.left("--task", "a1=running"), (1, ("WAIT", "NO"), self.stop_reason("stop line 2 is `stop failed`")))

    def test_the_help_says_that_check_prints_it(self):
        self.assertIn(" `check` also prints what is left to do.\n", lead_handover.__doc__)

    def test_a_marker_hash_that_does_not_match_beside_a_sound_saved_one(self):
        # Wrong version: only the saved hash forbids to write.
        early = LOG[:LOG.index("## 12")]
        self.stop_line(number=2)
        self.stop_line()
        self.append(fix(13))
        for digest, older in (("0" * 64, sha(early)), (sha(LOG), "0" * 64)):
            with self.subTest(older=digest == sha(LOG)):
                self.put_marker(digest=digest)
                self.put_marker(name="HANDED-BACK.2", number=2, count=early.count("\n"), digest=older)
                name, count = ("HANDED-BACK.2", early.count("\n")) if digest == sha(LOG) else ("HANDED-BACK", COUNT)
                code, answers, out, _ = self.check()
                self.assertEqual((code, answers[1], self.parts(out)[1]), (1, "NO", self.HASH))
                self.assertIn("  %s: log.md: the first %d lines do not have the marker's sha256" % (name, count), out.splitlines())
                self.assertNotIn("saved sha256", out)
                self.write("new.txt", "x")      # with .2 another reason stands first
                self.assertEqual(self.left()[2], self.HASH)
                (self.focus / "new.txt").unlink()

    def test_a_missing_stop_line_that_is_not_the_first_reason(self):
        # Wrong version: only the first reason is looked at, and a line to write is ordered.
        self.put_marker(result="Result: handed back | new files: as listed (intent 13)")
        code, answers, out, _ = self.check()
        self.assertEqual((code, self.reasons(out, "next"), self.parts(out)[1]), (1, [
            "HANDED-BACK: marker: its Result closes intent 13, not 12", "HANDED-BACK: no stop line of this marker in inbox.md"], self.stop_reason()))

    def test_an_older_marker_with_no_line_count(self):
        # Wrong version: its count is compared all the same, and exit 1 becomes exit 2.
        self.stop_line(number=2)
        self.stop_line()
        self.append(fix(13))
        self.put_marker()
        self.put_marker(self.mark_text(number=2).replace("14 lines", "x lines"), name="HANDED-BACK.2")
        code, answers, out, err = self.check()
        self.assertEqual((code, answers, err, self.parts(out)[1]), (1, ("DONE", "NO"), "", self.STEPS))
        self.assertIn("  HANDED-BACK.2: marker: field line count unreadable", out.splitlines())

    def test_a_marker_that_counts_up_to_the_head_of_the_cancelling_entry(self):
        # Wrong version: `<=` holds a rename after which check still judges the marker.
        head = LOG.index("- Intent: lead | run: write HANDED-BACK")
        log, count = LOG[:head] + "- Cancelled: HANDED-BACK\n" + LOG[head:], LOG[:LOG.index("## 12")].count("\n") + 1
        now = log + fix(13, late(count + 1, log.count("\n")))
        self.write("log.md", now)
        self.put_marker(count=count, digest=sha("".join(log.splitlines(True)[:count])))
        self.stop_line()
        saved = "%d:%s" % (now.count("\n"), sha(now))
        self.assertEqual(self.left(saved=saved), (0, ("DONE", "YES"), self.RENAME))
        self.marker.rename(self.focus / "HANDED-BACK.12")
        self.assertEqual(self.left(*self.OLD, saved=saved), (0, ("DONE", "YES"), self.DONE))

    def test_each_agent_against_its_stop_lines_once(self):
        # Wrong versions: only the first agent; an agent twice, for each stop line that shows it.
        self.put_marker(agents=["agents:", "- agent a1: a1.txt", "- agent a2: a2.txt"])
        want = self.contrary_line("HANDED-BACK", 12, "a1 `running` ended", "a2 `finished before the stop` running")
        tasks = ("--task", "a1=ended", "--task", "a2=running")
        for _ in range(2):      # the second time each of the two has two reasons
            self.stop_line("a1 running", "a2 finished before the stop")
            self.assertEqual(self.left(*tasks), (1, ("WAIT", "NO"), want))
        self.assertEqual(len(self.reasons(self.check(*tasks)[2], "next")), 4)

    def test_an_added_line_that_cannot_be_printed_keeps_the_exit_code(self):
        # Wrong versions: the added lines are plain strings; the lines to write, the answers or the reasons are notes too.
        real = lead_handover.put

        def run(lost):
            seen = []

            def put(stream, line):
                seen.append(line)
                return not lost(len(seen) - 1) and real(stream, line)
            with mock.patch.object(lead_handover, "put", put):
                return self.check_quiet(*argv), seen

        def folders():
            agents, ended = ["agents:", "- agent a1: a1.txt"], ("--task", "a1=ended")
            yield 1, (), "no marker"
            self.put_marker(agents=agents)
            yield 1, (), "of entry 12: no stop line"
            self.write("a1.txt", "", -90)
            self.at("a1.txt.exit", "0", "10:15")
            self.stop_line("a1 finished before the stop")
            yield 0, (), "--task is missing"
            yield 0, ended, "in this order"                         # a line to write above
            yield 1, ("--task", "a1=running"), "the last stop line shows"
            self.append(entry(13, "- Settled: not resumed a1: no valid review (stop line 1)"))
            yield 0, ended, "before any further write"
            self.write("new.txt", "x")
            yield 1, ended, "in this order"
            (self.focus / "new.txt").unlink()
            self.put_marker(name="HANDED-BACK.12")
            yield 0, ended, "is there already"
            yield 0, self.OLD, "is for HANDED-BACK.12 only"
            (self.focus / "HANDED-BACK.12").unlink()
            early = LOG[:LOG.index("## 12")]
            self.put_marker(name="HANDED-BACK.2", number=2, count=early.count("\n"), digest=sha(early))
            self.stop_line("a9 interrupted", number=2)
            yield 1, ended, "has an open line on agent a9"
            (self.focus / "HANDED-BACK.12").mkdir()
            yield 2, ended, "nothing was judged"

        for code, argv, words in folders():
            now, lines = run(lambda k: False)
            self.assertEqual(now, code)
            first = next((k for k, line in enumerate(lines) if line.startswith("left to do")), len(lines))
            self.assertTrue(lines[first:] and all(line.startswith(("left to do", "  ")) for line in lines[first:]), lines)
            self.assertIn(words, lines[first])
            for k in range(len(lines)):
                for rest in (False, True):                          # this line alone, or the output ends here
                    with self.subTest(code=code, line=lines[k], rest=rest):
                        self.assertEqual(run(lambda n: n == k or rest and n > k)[0], code if k >= first else 2)

    def test_the_lines_of_the_tool_before_stand_first(self):
        # Wrong version: the added lines above a note, so an output that takes only some lines loses another line than before.
        real = lead_handover.put

        def run(lost):
            seen = []

            def put(stream, line):
                seen.append(line)
                return not lost(len(seen) - 1) and real(stream, line)
            with mock.patch.object(lead_handover, "put", put):
                return self.check_quiet(*argv), seen
        text = self.mark_text().replace("10:11\n", "10:11 UTC\n")
        self.assertNotEqual(text, self.mark_text())
        for what, argv in (("no marker", ()), ("an older form", ()), ("an older form, --marker", self.OLD), ("the note of another marker", self.OLD)):
            if what != "no marker":
                self.stop_line()
                self.put_marker(text, name="HANDED-BACK.12" if argv else "HANDED-BACK")
            else:
                self.write("next.md", "x" * 9000)
            if what == "an older form, --marker":
                self.marker.unlink()
            if what == "the note of another marker":
                self.put_marker(name="HANDED-BACK.12")
                self.put_marker(self.mark_text(number=2).replace("10:11\n", "10:11 UTC\n"), name="HANDED-BACK.2")
            with mock.patch.object(lead_handover, "left_to_do", lambda *a: []):
                old = [run(lambda k: False)]
                self.assertTrue(old[0][1][-1].startswith("note"), old)
                size = len(old[0][1])
                old += [run(lost)[0] for k in range(size) for lost in (lambda n: n >= k, lambda n: n == k)]         # noqa: B023
            now = [run(lambda k: False)]
            now += [run(lost)[0] for k in range(size) for lost in (lambda n: n >= k, lambda n: n == k)]             # noqa: B023
            with self.subTest(what=what):
                self.assertEqual(now[0][1][:size], old[0][1])
                self.assertTrue(now[0][1][size:] and all(line.startswith(("left to do", "  ")) for line in now[0][1][size:]))
                self.assertEqual([now[0][0], *now[1:]], [old[0][0], *old[1:]])

    def check_quiet(self, *argv):
        return run_tool("check", "--focus", self.focus, "--saved", "%d:%s" % (COUNT, sha(LOG)), *argv)[0]

    def test_an_open_reason_with_no_line_to_write(self):
        # Wrong version: only a line to write counts, so the rename is printed on a NO.
        self.put_marker()
        self.stop_line("a9 interrupted")
        self.append(fix(13))
        self.assertEqual(self.check()[::2], (1, "\n".join([
            "stop the old lead: DONE", "  stop line 1 of marker 12 is a success", "next lead can work: NO",
            "  HANDED-BACK: agent a9: `interrupted` in stop line 1, not settled in log.md, not listed in the marker"] + self.STEPS) + "\n"))

    def test_a_run_that_judged_nothing_says_so_beside_its_error(self):
        # Wrong versions: no line; the line for a usage error, for `brief` or beside the answers after a failed `ps` too.
        self.put_marker()
        self.stop_line()
        self.append(fix(13))
        archive, line = self.focus / "HANDED-BACK.12", NOT_JUDGED + "\n"
        brief = ["brief", "--focus", self.focus, "--saved", "%d:%s" % (COUNT, sha(LOG)), "--harness", "claude-code"]
        for place, undo in ((archive.mkdir, archive.rmdir), (lambda: archive.symlink_to("nowhere"), archive.unlink)):
            place()
            error = "error: cannot read %s: not a regular file\n" % archive
            self.assertEqual((self.check(), run_tool(*brief)), ((2, (), "", error + line), (2, "", error)))
            undo()
        with mock.patch.object(lead_handover, "View", side_effect=KeyError("x")):
            self.assertEqual(self.check(), (2, (), "", "error: internal: KeyError: 'x'\n" + line))
        with mock.patch.object(lead_handover, "parse", side_effect=KeyError("x")):      # not known to be a `check`
            self.assertEqual(self.check(), (2, (), "", "error: internal: KeyError: 'x'\n"))
        self.log.write_bytes(b"\xff\n")
        code, _, out, err = self.check()
        self.assertEqual((code, out, err.count("\n"), err.splitlines(True)[1:]), (2, "", 2, [line]))
        self.write("log.md", LOG)
        for argv in (("--marker", "HANDED-BACK.9"), ("--task", "a1=ended"), ("--task", "a1")):
            code, _, out, err = self.check(*argv)
            self.assertEqual((code, out, "left to do" in err), (2, "", False))
        self.write("inbox.md", "")
        self.pids["7"] = ("unreadable", None)
        self.put_marker(processes=["processes:", "- pid 7: x | none"])
        code, _, out, err = self.check()
        self.assertEqual((code, self.parts(out)[1], err), (2, self.stop_reason(), "error: pid 7: ps cannot be read: try again, or tell the owner\n"))

    def test_the_tool_answers_in_every_case_and_raises_nothing(self):
        # Wrong versions: an item of what `main` or `run` gives is lost, or the arguments are not known when a run fails.
        def answer(*argv):
            try:
                return run_tool("check", "--focus", self.focus, "--saved", "%d:%s" % (COUNT, sha(LOG)), *argv)
            except Exception as exc:
                return self.fail("it raised %r" % exc)

        self.put_marker()
        self.stop_line()
        self.assertEqual(answer(), (0, "\n".join(["stop the old lead: DONE", "  stop line 1 of marker 12 is a success",
                                                  "next lead can work: YES"] + self.FIRST) + "\n", ""))
        (self.focus / "HANDED-BACK.12").mkdir()
        self.assertEqual(answer(), (2, "", "error: cannot read %s: not a regular file\n%s\n" % (self.focus / "HANDED-BACK.12", NOT_JUDGED)))
        for name, line in (("View", NOT_JUDGED + "\n"), ("parse", "")):       # no arguments: not known to be a `check`
            with mock.patch.object(lead_handover, name, side_effect=KeyError("x")):
                self.assertEqual(answer(), (2, "", "error: internal: KeyError: 'x'\n" + line))
        (self.focus / "HANDED-BACK.12").rmdir()
        for name in ("Log: ", "Time: "):
            self.put_marker(re.sub("(?m)^%s.*\n" % name, "", self.mark_text()))
            code, out, err = answer()
            self.assertEqual((code, err, added(out)[1]), (1, "", self.UNREAD))

    LOST = {"no Kit": "Kit: ", "no Time": "Time: ", "no Log": "Log: ", "no agents": "agents|- agent", "no processes": "proc",
            "no Result": "Result: "}
    CASES = tuple(c for c in itertools.product(
        ("whole", "edited log", "no entry", None, *LOST), (None, "ended", "stop failed", "old lead stopped"),
        (None, "resumable", "kept", "runs", "contrary", "unlisted"), ("", "later", "later, stopped", "archive"), *[(False, True)] * 4)
        if c[0] == "whole" or not c[4] and (c[0] == "edited log" or c[1] in (None, "old lead stopped") and c[2] in (None, "kept")))

    def case(self, field, stop, agent, other, older, newer, lines, corrected):
        """One folder; gives the arguments for `check`."""
        for name in ("HANDED-BACK", "HANDED-BACK.12", "HANDED-BACK.2", "new.txt", "a1.txt", "inbox.md"):
            if there(self.focus / name):
                (self.focus / name).unlink()
        early, log = LOG[:LOG.index("## 12")], LOG + (entry(13, "- Done: x") if lines else "")
        log += entry(14, "- Intent: x") if other.startswith("later") else ""
        text = self.mark_text(agents=["agents:", "- agent a1: " + ("no file" if agent == "resumable" else "a1.txt")]
                              if agent not in (None, "unlisted") else ["agents: none"])
        text = text.replace("entry 12,", "entry x,") if field == "no entry" else text
        text = re.sub("(?m)^(%s).*\n" % self.LOST[field], "", text) if field in self.LOST else text
        name = "HANDED-BACK.12" if other.startswith("later") else "HANDED-BACK"
        if field:
            self.put_marker(text, name=name)
        if other.startswith("later"):
            self.put_marker(number=14, count=log.count("\n"), digest=sha(log))
        elif other == "archive":
            self.put_marker(name="HANDED-BACK.12")
        if older:
            self.put_marker(name="HANDED-BACK.2", number=2, count=early.count("\n"), digest=sha(early))
        if agent == "kept":
            self.write("a1.txt", "x", -90)
        if newer:
            self.write("new.txt", "x")
        if stop in ("stop failed", "old lead stopped"):
            state = {"resumable": "interrupted", "kept": "finished before the stop", "runs": "running", "contrary": "running"}
            self.stop_line(*["a9 interrupted" if agent == "unlisted" else "a1 " + state[agent]] if agent else [], word=stop, lead="running" if stop == "stop failed" else "stopped")
        if other == "later, stopped":
            self.stop_line(number=14)
        log += fix(15, *[late(COUNT + 1, log.count("\n"))] if log != LOG else []) if corrected else ""
        self.write("log.md", log.replace("10:05", "10:06") if field == "edited log" else log)
        self.write("next.md", "x" * (5000 if lines else 5), -90)
        task = {"runs": ["--task", "a1=running"], "contrary": ["--task", "a1=ended"]}.get(agent, []) if field not in (None, "no agents") else []
        return task + (["--marker", name] if field and other.startswith("later") else []) + (["--lead-state", "ended"] if stop == "ended" else [])

    def expected(self, case, open_, told):
        """The lines for this case, the first that fits; OPEN_: a reason is open, or a line to write stands above; TOLD: the
        call gives the state of the agent."""
        field, stop, agent, other, *_, corrected = case
        later, good = other.startswith("later"), stop == "old lead stopped"
        name = "HANDED-BACK.12" if later else "HANDED-BACK"
        if field is None and later:     # the call judges the HANDED-BACK of entry 14
            return (self.stop_reason(number=14) if other == "later" else self.STEPS if open_
                    else [line.replace("hand-back 12", "hand-back 14") for line in self.FIRST])
        if field != "whole":
            return {None: self.NO_MARKER, "edited log": self.HASH}.get(field, self.UNREAD)
        if not good:
            return self.stop_reason("stop line 1 is `stop failed`" if stop == "stop failed" else "no stop line of this marker in inbox.md", name)
        if agent == "contrary" or later:
            return self.contrary_line(name, 12, "a1 `running` ended") if agent == "contrary" else self.later()
        if other == "archive" or not told:
            return self.taken() if other == "archive" else self.ask_all(name, "a1=<state>")
        return self.STEPS if open_ else self.RENAME if corrected else self.FIRST

    def test_no_two_lines_go_against_each_other(self):
        # The counts are those of the tool before these lines came.
        found = {}
        for case in self.CASES:
            with self.subTest(case=case):
                argv = self.case(*case)
                code, answers, out, _ = self.check(*argv)
                found[(code,) + answers] = found.get((code,) + answers, 0) + 1
                rest, left = self.parts(out) if code < 2 else ([], [])
                with mock.patch.object(lead_handover, "left_to_do", lambda *a: []):
                    again = self.check(*argv)
                self.assertEqual((code, rest), (again[0], again[2].splitlines()))
                text = "\n".join(left)
                writes = [line for line in rest if re.match("write in log|  nothing to stop.*write", line)]
                orders = [line for line in left if "one correction entry" in line or "ONE line" in line]
                if re.search("writ(e|es)( and renames?)? nothing", text):
                    self.assertTrue(self.WAIT in text and not orders, out)
                open_ = writes + self.reasons(out, "next")
                told = case[2] not in ("resumable", "kept")
                self.assertEqual(left, self.expected(case, open_, told), out)
                if not told and case[0] == "whole":     # the same folder, the state given
                    out = self.check(*argv, "--task", "a1=ended")[2]
                    self.assertEqual(self.parts(out)[1], self.expected(case, self.to_write(out) + self.reasons(out, "next"), True), out)
                renames = [line for line in out.splitlines() if re.search(r"\brename HANDED-BACK|Intent of the rename", line)]
                self.assertFalse(renames and (case[3] == "archive" and case[0] or answers[1] == "NO" or "rename nothing," in text), out)
        self.assertEqual(found, self.BASE)

    BASE = {(1, "YES", "NO"): 38, (1, "STOP NOW", "NO"): 2266, (1, "WAIT", "NO"): 168, (1, "NO STOP", "NO"): 24,
            (0, "DONE", "YES"): 36, (1, "DONE", "NO"): 796}


class TwoMarkers(AddedLines):
    """`check` with two markers in the folder: what it prints for one of them never lets a write start that the other forbids."""
    CUT, LATER = "- Cancelled: HANDED-BACK", LOG + fix(13) + entry(14, "- Intent: lead | run: write HANDED-BACK")
    INSIDE = LOG.replace("\n## 12", "\n- Cancelled: HANDED-BACK\n\n## 12", 1)       # an old cancel line, above what entry 12 marks
    UNKNOWN, FINISHED = "unknown before and after", "finished before the stop"
    ANSWERS = (("a7.txt", "0"), ("b7.txt", "124"))

    def folder_of(self, markers, stops, log=LOG, tail="", files=(), answers=(), clock="10:00"):
        """One folder. MARKERS: `<bare or .n> <entry>[/<entry it counts to>][+<lines more>] <agent>[=<answer>]...`; STOPS: `[failed]
        <entry>[@<time>] <agent> <state>; ...`; FILES: (name, text) of a marker in another form; ANSWERS: (name, code[, its text])."""
        for path in self.focus.iterdir():
            if path.name not in ("log.md", "next.md"):
                path.rmdir() if path.is_dir() and not path.is_symlink() else path.unlink()
        self.write("log.md", log + tail, -100)
        self.entries = {}
        for marker in markers:
            name, number, *agents = marker.split()
            number, _, more = number.partition("+")
            number, _, end = number.partition("/")
            text = log.partition("\n## %d - " % {2: 12, 12: 13, 14: 15}[int(end or number)])[0].rstrip("\n") + "\n" * (1 + int(more or 0))
            listed = ["- agent %s: %s" % (a, {"": a + ".txt", "no": "no file"}.get(file, file))
                      for a, _, file in (agent.partition("=") for agent in agents)]
            name = "HANDED-BACK" + name.replace("bare", "")
            self.put_marker(name=name, number=int(number), count=text.count("\n"), digest=sha(text), agents=["agents:"] + listed if listed else ["agents: none"])
            self.entries[name] = int(number)
        text = ""
        for stop in stops:
            head, _, states = stop.replace("failed ", "failed_").partition(" ")
            word, _, number = head.rpartition("_")
            number, _, when = number.partition("@")
            text += "%s %s: 2026-12-22 %s L1 %s%s\n" % ("stop failed" if word else "old lead stopped", number, when or "10:20",
                                                        "running" if word else "stopped", states and "; " + states)
        self.write("inbox.md", text)
        for name, text in files:
            path = self.focus / name
            if text is None:
                path.mkdir()
            elif isinstance(text, bytes):
                path.write_bytes(text)
            elif text.startswith("->"):
                path.symlink_to(text[2:])
            else:
                self.put_marker(text, name=name)
        for name, code, *text in answers:
            self.at(name, *(text or ["an answer\n"]), clock)
            self.at(name + ".exit", code + "\n", clock)
        text = log.partition("\n## 13")[0].rstrip("\n") + "\n"
        self.saved = "%d:%s" % (text.count("\n"), sha(text))

    def ask(self, name, tasks):
        """(exit code, answers, added lines, the other lines) of one call; NAME: `bare` or `.<n>`, TASKS: `a7=ended ...`."""
        code, answers, out, err = self.check(*(["--marker", "HANDED-BACK" + name] if name != "bare" else []),
                                             *(["--task", *tasks.split()] if tasks else []), saved=self.saved)
        rest, left = added(out + err)
        order_of_y5(self, "HANDED-BACK" + name.replace("bare", ""), tasks, rest, left)
        return code, " ".join(answers), left, rest

    def lines(self, want, name):
        """The exact added lines that WANT names, for a call about the marker NAME."""
        kind, *words = want.split(" ")
        name = "HANDED-BACK" + name.replace("bare", "")
        number = self.entries.get(name)
        if kind == "M":
            return [self.open_line("HANDED-BACK" + words[0], agent, name) for agent in words[1:]]
        if kind == "C":
            return self.contrary_line(name, number, *want[2:].split("; "))
        fixed = {"none": [], "X": [NOT_JUDGED], "H": self.HASH, "U": self.UNREAD, "NOMARK": self.NO_MARKER, "STEPS": self.STEPS,
                 "NOTHING": self.DONE, "FIRST": self.FIRST, "RENAME": self.RENAME, "HELD": self.CANCELLED, "HELD+STEPS": self.STEPS + self.CANCELLED,
                 "E": ["left to do for %s: one correction entry with this line alone on its line:" % name, "  " + self.ENTRY]}
        if kind in fixed:
            return [line.replace("hand-back 12", "hand-back %d" % (number or 0)) for line in fixed[kind]]
        return {"L1": lambda: self.later(name), "T": lambda: self.taken("HANDED-BACK" + words[0]), "A": lambda: self.ask_all(name, *words),
                "S": lambda: self.stop_reason(want[2:] or "no stop line of this marker in inbox.md", name, number)}[kind]()

    def rows(self):
        """(row, folder, call with --marker, call without): a call is (name, --task, exit code, answers, added lines)."""
        cut, a7, later = entry(13, self.CUT), " a7", dict(log=self.LATER)
        bare = lambda text, **kw: dict(markers=[".12 12"], stops=["12"], files=[("HANDED-BACK", text)], **kw)     # noqa: E731
        two = lambda one, other, *stops, **kw: dict(markers=[one, other], stops=stops, **kw)                       # noqa: E731
        yes, no, wait, now, none = (0, "DONE YES"), (1, "DONE NO"), (1, "WAIT NO"), (1, "STOP NOW NO"), (2, "")
        gone = ("bare", "", *now, "NOMARK")
        pair = two(".12 12 a7", "bare 2 a7", "12 a7 interrupted", "2 a7 running")
        runs = two(".12 12 a7", "bare 2 a7", "12 a7 running", "2 a7 running")
        shown = two(".2 2", "bare 12 a7", "2", "12 a7 " + self.UNKNOWN)
        mixed = two(".2 2", "bare 12 a7 b8", "2", "12 a7 running; b8 interrupted")
        corrected = two(".2 2", "bare 12 a7", "2", "12 a7 running", tail=fix(13, late(12, 14), marker=2))
        old12 = two("bare 12", ".2 12", "12", tail=entry(13, self.CUT + ".2"))
        third = [".12 12 a7", "bare 2 a7 b8"], ["12 a7 running", "2 a7 running; b8 " + self.UNKNOWN]
        text = self.mark_text()
        stop14 = "S no stop line of this marker in inbox.md"
        failed = "S stop line 1 is `stop failed`"
        one = dict(markers=[".12 12"], stops=["12"])
        odd = lambda: self.mark_text(number=2, count=11)                                                           # noqa: E731
        ended = "a7=ended"
        fits = "a7 `running` ended"
        return (
            ("1", one, (".12", "", *yes, "E"), gone),
            ("1 .012", dict(markers=[".012 12"], stops=["12"]), (".012", "", *yes, "E"), gone),
            ("14", dict(one, log=self.INSIDE), (".12", "", *yes, "E"), gone),
            ("2", two(".12 12", "bare 14", "12", **later), (".12", "", *yes, "L1"), ("bare", "", 1, "YES NO", stop14)),
            ("2b", two(".12 12", "bare 14", "12", "14", **later), (".12", "", *yes, "L1"), ("bare", "", *yes, "FIRST")),
            ("3", two(".12 12", "bare 12 a7", "12"), (".12", "", *yes, "L1"), ("bare", "", *wait, "S stop line 1 leaves out a7")),
            ("3t", two(".12 12", "bare 12 a7", "12"), (".12", "", *yes, "L1"), ("bare", ended, 1, "YES NO", "S stop line 1 leaves out a7")),
            ("4", two(".12 12", "bare 12", "12"), (".12", "", *yes, "L1"), ("bare", "", *yes, "T .12")),
            ("5", two(".12 12", "bare 2", "12"), (".12", "", *yes, "L1"), ("bare", "", *now, stop14)),
            ("26", two(".12 12", "bare 14/2", "12"), (".12", "", *yes, "L1"), ("bare", "", *now, stop14)),
            ("6", bare(text.replace("Log: entry 12, ", "- log: ")), (".12", "", *yes, "L1"), ("bare", "", *wait, "U")),
            ("7", bare(text.replace("entry 12, ", "")), (".12", "", *none, "X"), ("bare", "", *wait, "U")),
            ("7 no field", bare("hello\n"), (".12", "", *none, "X"), ("bare", "", *wait, "U")),
            ("7b", bare(self.mark_text(count=999)), (".12", "", *none, "X"), ("bare", "", *no, "H")),
            ("8", bare(b"\xff\xfe\x00"), (".12", "", *none, "X"), ("bare", "", *none, "X")),
            ("8 link", bare("->HANDED-BACK.12"), (".12", "", *none, "X"), ("bare", "", *none, "X")),
            ("8 dangling", bare("->nowhere"), (".12", "", *none, "X"), ("bare", "", *none, "X")),
            ("8 folder", bare(None), (".12", "", *none, "X"), ("bare", "", *none, "X")),
            ("9", two(".12 12", "bare 12 a7", "12", tail=cut), (".12", "", *no, "L1"), ("bare", "", *now, "S stop line 1 leaves out a7")),
            ("9t", two(".12 12", "bare 12 a7", "12", tail=cut), (".12", "", *no, "L1"), ("bare", ended, *now, "S stop line 1 leaves out a7")),
            ("9c", two(".12 12", "bare 2", "12", tail=cut), (".12", "", *no, "L1"), ("bare", "", *now, stop14)),
            ("9b", two(".12 12", "bare 14", "12", tail=entry(15, self.CUT), **later), (".12", "", *yes, "L1"), ("bare", "", *now, stop14)),
            ("9d", two(".12 12", "bare 12 a7", "12", log=self.INSIDE), (".12", "", *yes, "L1"), ("bare", "", *wait, "S stop line 1 leaves out a7")),
            ("9dt", two(".12 12", "bare 12 a7", "12", log=self.INSIDE), (".12", "", *yes, "L1"), ("bare", ended, 1, "YES NO", "S stop line 1 leaves out a7")),
            ("10", dict(one, tail=cut), (".12", "", *none, "X"), gone),
            ("11", pair, (".12", "a7=running", *wait, "C a7 `interrupted` running"), ("bare", "a7=running", *no, "M .12 a7")),
            ("11b", pair, (".12", "", *no, "L1"), ("bare", "a7=running", *no, "M .12 a7")),
            ("11d", pair, (".12", "", *no, "L1"), ("bare", "", *no, "M .12 a7")),
            ("11c, 37b", runs, (".12", ended, *wait, "C " + fits), ("bare", ended, *wait, "C " + fits)),
            ("12", two(".12 12 a7", "bare 2", "12 a7 running"), (".12", "a7=running", *yes, "L1"), ("bare", "a7=running", *none, "none")),
            ("12 none", two(".12 12 a7", "bare 2", "12 a7 running"), (".12", "a7=running", *yes, "L1"), ("bare", "", *now, stop14)),
            ("13", two(".12 12 a7", "bare 12 a7=b7.txt", "12 a7 " + self.UNKNOWN, answers=self.ANSWERS), (".12", "", *no, "L1"), ("bare", "", *no, "T .12")),
            ("15", two(".12 12", ".2 2", "12", "2", tail=fix(13) + fix(14, marker=2)), (".12", "", *no, "STEPS"), gone),
            ("16", bare(text + "last log entry: 12\n"), (".12", "", *yes, "L1"), ("bare", "", *yes, "T .12")),
            ("17", two(".12 12", "bare 14/12", "12"), (".12", "", *yes, "L1"), ("bare", "", 1, "YES NO", stop14)),
            ("18", dict(markers=["bare 2"], stops=["12"], files=[("HANDED-BACK.12", odd())]), (".12", "", *now, "H"), ("bare", "", *none, "X")),
            ("19", two(".12 12 a7", "bare 14", "12 a7 running", "14", **later), (".12", "", *yes, "L1"), ("bare", "", *yes, "FIRST")),
            ("19 cut", two(".12 12 a7", "bare 14", "12 a7 interrupted", "14", **later), (".12", "", *no, "L1"), ("bare", "", *no, "M .12 a7")),
            ("20", two(".12 12 a7", "bare 2 a7", "12 a7 unknown before, running after", "2@10:10 a7 running", answers=self.ANSWERS[:1], clock="10:15"),
             (".12", ended, *wait, "C a7 `unknown before, running after` ended"), ("bare", ended, *no, "M .12 a7")),
            ("21", two(".012 12 a7", "bare 12 a7=b7.txt", "12 a7 " + self.UNKNOWN, answers=self.ANSWERS), (".012", "", *no, "L1"), ("bare", "", *no, "T .012")),
            ("22", two(".12 12 a7", "bare 14/12 a7=b7.txt", "12 a7 " + self.UNKNOWN, "14 a7 " + self.UNKNOWN, answers=self.ANSWERS),
             (".12", "", *no, "L1"), ("bare", "", *no, "M .12 a7")),
            ("23", two(".12 12 a7=no", "bare 2 a7=no", "12 a7 interrupted", "2 a7 running"), (".12", "a7=running", *no, "L1"), ("bare", "a7=running", *no, "M .12 a7")),
            ("24", two(".12 12", "bare 2 a7", "12"), (".12", "a7=running", *none, "none"), ("bare", "a7=running", *now, stop14)),
            ("25", two(".12 2", "bare 2", "2"), (".12", "", *no, "L1"), ("bare", "", *none, "X")),
            ("27", two(".12 12", "bare 2", "12", "2"), (".12", "", *yes, "L1"), ("bare", "", *no, "STEPS")),
            ("28", two(".12 12", "bare 14", "12", "14", tail=entry(15, self.CUT), **later), (".12", "", *yes, "L1"), ("bare", "", *no, "HELD+STEPS")),
            ("29", shown, (".2", "", *no, "L1"), ("bare", ended, *no, "C a7 `%s` ended" % self.UNKNOWN)),
            ("29b", shown, (".2", "", *no, "L1"), ("bare", "a7=running", *no, "C a7 `%s` running" % self.UNKNOWN)),
            ("29c", shown, (".2", "", *no, "L1"), ("bare", "a7=unreadable", *no, "STEPS")),
            ("29d", shown, (".2", "", *no, "L1"), ("bare", "", *no, "A a7=<state>")),
            ("29e", dict(markers=[".12 12 a7"], stops=["12 a7 " + self.UNKNOWN]), (".12", ended, *no, "C a7 `%s` ended" % self.UNKNOWN), gone),
            ("30", old12, (".2", "", *no, "L1"), ("bare", "", *no, "T .2")),
            ("30b", dict(old12, tail=old12["tail"] + fix(14, late(15, 17))), (".2", "", *no, "L1"), ("bare", "", *yes, "T .2")),
            ("30c", two("bare 12", ".5 12", "12"), (".5", "", *no, "L1"), ("bare", "", *no, "T .5")),
            ("31", two(".12 12 a7", "bare 2", "12 a7 interrupted", "12 a7 " + self.FINISHED, "2"), (".12", "", *no, "L1"), ("bare", "", *no, "M .12 a7")),
            ("32", two(".12 12", "bare 2", "12 a7 interrupted", "2"), (".12", "", *no, "L1"), ("bare", "", *no, "M .12 a7")),
            ("33", two(".12 12 a7 b8", "bare 2", "12 a7 interrupted; b8 interrupted", "2"), (".12", "", *no, "L1"), ("bare", "", *no, "M .12 a7 b8")),
            ("34", two(".12 12 a7", "bare 2", "12 a7 interrupted", "12 a7 " + self.FINISHED, "2",
                       tail=entry(13, "- Settled: run stopped at hand-back, no result: a7 (stop line 1)")), (".12", "", *no, "L1"), ("bare", "", *no, "M .12 a7")),
            ("35", mixed, (".2", "", *no, "L1"), ("bare", "b8=ended", *no, "A a7=<state> b8=ended")),
            ("35b", mixed, (".2", "", *no, "L1"), ("bare", "", *no, "A a7=<state> b8=<state>")),
            ("35c", mixed, (".2", "", *no, "L1"), ("bare", "a7=ended b8=ended", *wait, "C " + fits)),
            ("35d", mixed, (".2", "", *no, "L1"), ("bare", ended, *wait, "C " + fits)),
            ("35e", two(".2 2", "bare 12 a7 b8", "2", "12 a7 running; b8 running"), (".2", "", *no, "L1"), ("bare", "b8=running", *no, "A a7=<state> b8=running")),
            ("36", corrected, (".2", "", *yes, "L1"), ("bare", "", *no, "A a7=<state>")),
            ("36b", corrected, (".2", "", *yes, "L1"), ("bare", ended, *wait, "C " + fits)),
            ("36c", corrected, (".2", "", *yes, "L1"), ("bare", "a7=running", *no, "STEPS")),
            ("36d", corrected, (".2", "", *yes, "L1"), ("bare", "a7=unreadable", *no, "STEPS")),
            ("37", two(".2 2 a7", "bare 12 a7", "2 a7 running", "12 a7 running"), (".2", ended, *wait, "C " + fits), ("bare", ended, *wait, "C " + fits)),
            ("38", two(".12 12 a7", "bare 2 a7", "12 a7 " + self.UNKNOWN, "2 a7 " + self.FINISHED),
             (".12", ended, *no, "C a7 `%s` ended" % self.UNKNOWN), ("bare", ended, *no, "M .12 a7")),
            ("39", two(".12 12", ".012 12 a7", "12 a7 interrupted"), (".12", "", *no, "M .012 a7"), gone),
            ("40", two("bare 12", ".012 2", "12"), (".012", "", *now, stop14), ("bare", "", *no, "T .012")),
            ("41", dict(markers=["bare 12"], stops=["12"], files=[("HANDED-BACK.2", b"\xff\xfe")], tail=entry(13, self.CUT + ".2") + fix(14, late(15, 17))),
             (".2", "", *none, "X"), ("bare", "", *yes, "T .2")),
            ("42", dict(markers=[".12 12 a7"], stops=["12 a7 " + self.FINISHED], answers=self.ANSWERS[:1], tail=fix(13)), (".12", "", *yes, "A a7=<state>"), gone),
            ("42b", dict(markers=[".12 12 a7"], stops=["12 a7 " + self.FINISHED], answers=self.ANSWERS[:1], tail=fix(13)),
             (".12", "a7=unreadable", *yes, "NOTHING"), gone),
            ("42c", dict(markers=[".12 12 a7"], stops=["12 a7 running"], tail=fix(13)), (".12", "a7=unreadable", *yes, "NOTHING"), gone),
            ("43", two(".2 2 a7", ".12 12 a7", "2 a7 running", "12 a7 running", tail=entry(13, self.CUT + ".12")), (".2", ended, *wait, "C " + fits), gone),
            ("43b", dict(runs, tail=entry(13, self.CUT + ".12")), (".12", ended, *wait, "C " + fits), ("bare", ended, *wait, "C " + fits)),
            ("44", two(*third[0], *third[1]), (".12", "", *yes, "L1"), ("bare", "a7=unreadable b8=running", *no, "C b8 `%s` running" % self.UNKNOWN)),
            ("44b", two(third[0][0], ".2 2 a7 b8", *third[1]), (".2", "a7=unreadable b8=running", *no, "C b8 `%s` running" % self.UNKNOWN), gone),
            ("45", two(".012 12 a7", ".12 12+1 a7 b8", "12 a7 running; b8 running", log=LOG + "\n"), (".12", "a7=unreadable b8=ended", *wait, "C b8 `running` ended"), gone),
            ("46", two(".12 12 a7", "bare 2 a7", "12 a7 running", tail=entry(13, self.CUT + ".12")), (".12", ended, *wait, "C " + fits), ("bare", ended, *now, stop14)),
            ("47", two(".12 12 a7", "bare 2 a7", "12 a7 running", "2 a7 interrupted"), (".12", "a7=running", *yes, "L1"),
             ("bare", "a7=running", *wait, "C a7 `interrupted` running")),
            ("48", two(".12 12 a7 b8", "bare 2 a7 b8", "12 a7 running; b8 running", "2 a7 running; b8 running"),
             (".12", "a7=ended b8=ended", *wait, "C a7 `running` ended; b8 `running` ended"), ("bare", "a7=ended b8=ended", *wait, "C a7 `running` ended; b8 `running` ended")),
            ("49", dict(markers=["bare 12 a7"], stops=["12 a7 interrupted", "12 a7 running"]), (".12", "", *none, "none"),
             ("bare", "a7=running", *wait, "C a7 `running`+ running")),
            ("49 exit", dict(markers=["bare 12 a7"], stops=["12@10:20 a7 running"], answers=self.ANSWERS[:1], clock="10:30"), (".12", "", *none, "none"),
             ("bare", "a7=running", *wait, "C a7 `running`+ running")),
            ("50", dict(markers=["bare 12 a7"], stops=["failed 12 a7 running"]), (".12", "", *none, "none"), ("bare", "a7=running", *wait, failed)),
        )

    def test_every_row(self):
        # Each wrong version of the rule fails in a row that its number names; the lines above are those of the tool before.
        for row, folder, *calls in self.rows():
            self.folder_of(**folder)
            for name, tasks, code, answers, want in calls:
                with self.subTest(row=row, call=name):
                    seen = self.ask(name, tasks)
                    self.assertEqual(seen[:3], (code, answers, self.lines(want, name)))
                    with mock.patch.object(lead_handover, "left_to_do", lambda *a: []), mock.patch.object(lead_handover, "not_judged", lambda *a: []):
                        old = self.check(*(["--marker", "HANDED-BACK" + name] if name != "bare" else []), *(["--task", *tasks.split()] if tasks else []),
                                         saved=self.saved)
                    self.assertEqual((seen[0], seen[3]), (old[0], (old[2] + old[3]).splitlines()))

    def test_what_stands_above_and_below_the_line_for_another_hand_back(self):
        # Wrong versions: that line above a hash, a field or a stop line; below a line to write, a late line or a state that is missing.
        hashed = self.mark_text(digest="0" * 64, agents=["agents:", "- agent a7: a7.txt"])
        listed = [".12 12 a7", "bare 14"]
        for what, folder, tasks, saved, want in (
                ("an agent line", dict(stops=["12 a7 interrupted"]), "", None, "L1"),
                ("the same, its state given", dict(stops=["12 a7 interrupted"]), "a7=ended", None, "L1"),
                ("a line to write above a YES", dict(stops=["12 a7 finished before the stop"], **self.EMPTY), "a7=ended", None, "L1"),
                ("late lines", dict(stops=["12 a7 finished before the stop"], tail=entry(15, "- Done: x")), "a7=ended", None, "L1"),
                ("no correction entry", dict(stops=["12 a7 running"], log=self.LATER.replace("- Correction", "- Done")), "a7=running", None, "L1"),
                ("after the correction entry", dict(stops=["12 a7 running"]), "a7=running", None, "L1"),
                ("a contrary state", dict(stops=["12 a7 running"]), "a7=ended", None, "C a7 `running` ended"),
                ("the saved hash", dict(stops=["12 a7 running"]), "", "%d:%s" % (COUNT, "0" * 64), "H"),
                ("the hash of the marker", dict(markers=["bare 14"], files=[("HANDED-BACK.12", hashed)], stops=["12 a7 running"]), "", None, "H"),
                ("a field that is not there", dict(markers=["bare 14"], files=[("HANDED-BACK.12", re.sub("(?m)^Time.*\n", "", self.mark_text()))], stops=["12"]), "", None, "U"),
                ("no stop line", dict(stops=[]), "", None, "S"),
                ("a failed stop", dict(stops=["failed 12 a7 running"]), "", None, "S stop line 1 is `stop failed`")):
            with self.subTest(what=what):
                self.folder_of(**dict(dict(markers=listed, log=self.LATER), **folder))
                self.saved = saved or self.saved
                self.entries.setdefault("HANDED-BACK.12", 12)
                self.assertEqual(self.ask(".12", tasks)[2], self.lines(want, ".12"))

    EMPTY = dict(answers=[("a7.txt", "0", "")], clock="10:15")
    CLEAN = dict(markers=["bare 12 a7"], stops=["12 a7 running"], tail=fix(13))

    def test_a_rename_is_ordered_only_when_each_condition_holds(self):
        # Each condition of `order_of_y5` is taken away alone. Wrong version: any cancel line of the log holds the rename.
        settled = "- Settled: not resumed a7: no valid review (stop line 1)"
        cut2, two = fix(13, self.CUT + ".2"), self.mark_text() + "Log: entry %d, 11 lines\n"
        whole = self.mark_text(number=2)
        for what, folder, name, tasks, code, answers, want in (
                ("all hold", {}, "bare", "a7=running", 0, "DONE YES", "RENAME"),
                ("a cancel line above the counted lines", dict(log=self.INSIDE), "bare", "a7=running", 0, "DONE YES", "RENAME"),
                ("a number that no file has", dict(markers=["bare 12 a7", ".2 2"], stops=["12 a7 running", "2"], tail=fix(13) + fix(14, late(12, 17), marker=2)),
                 "bare", "a7=running", 0, "DONE YES", "RENAME"),
                ("the call is about an archived one", dict(markers=[".12 12 a7"]), ".12", "a7=running", 0, "DONE YES", "NOTHING"),
                ("the old lead is not shown as stopped", dict(stops=[]), "bare", "a7=running", 1, "STOP NOW NO", "S"),
                ("the second answer is NO", dict(stops=["12 a7 running; a9 interrupted"]), "bare", "a7=running", 1, "DONE NO", "STEPS"),
                ("a line to write above a YES", dict(stops=["12 a7 finished before the stop"], **self.EMPTY), "bare", "a7=ended", 0, "DONE YES", "STEPS"),
                ("the same, written", dict(stops=["12 a7 finished before the stop"], **self.EMPTY, tail=fix(13, settled)), "bare", "a7=ended", 0, "DONE YES", "RENAME"),
                ("a state is missing", {}, "bare", "", 0, "DONE YES", "A a7=<state>"),
                ("no correction entry", dict(tail=""), "bare", "a7=running", 0, "DONE YES", "FIRST"),
                ("a file of that name", dict(markers=["bare 12 a7", ".12 12 a7"], tail=fix(13)), "bare", "a7=running", 0, "DONE YES", "T .12"),
                ("a file name of that number", dict(files=[("HANDED-BACK.0012", self.mark_text(number=2))], tail=fix(13, self.CUT + ".0012")),
                 "bare", "a7=running", 0, "DONE YES", "T .0012"),
                ("an entry number in another marker", dict(markers=["bare 12 a7", ".2 12"], tail=fix(13, self.CUT + ".2")), "bare", "a7=running", 0, "DONE YES", "T .2"),
                ("the same, only its number is there", dict(files=[("HANDED-BACK.2", "Log: entry 12\n")], tail=cut2), "bare", "a7=running", 0, "DONE YES", "T .2"),
                ("the same, a higher number too", dict(files=[("HANDED-BACK.2", two % 14)], tail=cut2), "bare", "a7=running", 2, "", "X"),
                ("the same, a lower number too", dict(files=[("HANDED-BACK.2", two % 2)], tail=cut2), "bare", "a7=running", 0, "DONE YES", "T .2"),
                *(("the same, " + what, dict(files=[("HANDED-BACK.2", text)], tail=cut2), "bare", "a7=running", 0, "DONE YES", "T .2") for what, text in (
                    ("in the older form", whole + "last log entry: 12\n"), ("in the older form, `012`", whole + "last log entry: 012\n"),
                    ("`Log: entry 012`", whole + "Log: entry 012\n"), ("in its Result", whole.replace("(intent 2)", "(intent 12)")),
                    ("in its Result, two spaces", whole.replace("(intent 2)", "(intent  12)")),
                    ("behind its time", whole.replace("10:11\n", "10:11; last log entry: 12\n")))),
                *(("another number in the older form", dict(files=[("HANDED-BACK.2", whole + "last log entry: %d\n" % n)], tail=cut2),
                   "bare", "a7=running", 0, "DONE YES", "RENAME") for n in (11, 14)),       # 14: the answers do not read that form
                ("the number in the path of an agent only", dict(files=[("HANDED-BACK.2", self.mark_text(
                    number=2, agents=["agents:", "- agent a9: result (intent 12).txt"]))], tail=cut2), "bare", "a7=running", 0, "DONE YES", "RENAME"),
                ("a cancel line below the counted lines", dict(tail=fix(13, self.CUT)), "bare", "a7=running", 0, "DONE YES", "HELD")):
            with self.subTest(what=what):
                self.folder_of(**dict(self.CLEAN, **folder))
                seen = self.ask(name, tasks)
                self.assertEqual(seen[:3], (code, answers, self.lines(want, name)))
                if want == "RENAME":
                    self.assertEqual([line for line in seen[3] if not line.startswith("  recover: ")], [
                        "stop the old lead: DONE", "  stop line 1 of marker 12 is a success", "next lead can work: YES"])

    def test_a_look_that_fails_at_the_new_name_or_at_the_folder(self):
        # Wrong version: a failed look counts as free.
        self.folder_of(**self.CLEAN)
        real, listing = lead_handover.present, lead_handover.list_folder
        order = self.ask("bare", "a7=running")[2]

        def fails(path):
            if path == str(self.focus / "HANDED-BACK.12"):
                raise focus_check.Unreadable(path, "no permission")
            return real(path)
        for patch in ((lead_handover, "present", fails), (lead_handover, "list_folder", self.fails_from(listing))):
            with mock.patch.object(*patch):
                self.assertEqual(run_tool("check", "--focus", self.focus, "--saved", self.saved, "--task", "a7=running")[1].splitlines()[3:],
                                 self.taken("HANDED-BACK.12"))
        self.assertEqual(order, self.RENAME)

    def fails_from(self, listing):
        """`list_folder` that fails only when `name_taken` asks."""
        def look(path):
            if sys._getframe(1).f_code.co_name == "name_taken":
                raise focus_check.Unreadable(path, "no permission")
            return listing(path)
        return look

    def test_an_agent_with_the_id_of_an_order_is_no_order(self):
        # `mark`, `stopline` and `rename` are legal ids: no line with such an id trips the check of the words, an order does.
        ids = "mark stopline rename"
        states = lambda state: "; ".join("%s %s" % (i, state) for i in ids.split())                               # noqa: E731
        given = lambda state: " ".join("%s=%s" % (i, state) for i in ids.split())                                 # noqa: E731
        for folder, name, tasks, want in (
                (dict(markers=["bare 12 " + ids], stops=["12 " + states("running")]), "bare", given("ended"),
                 "C " + "; ".join("%s `running` ended" % i for i in ids.split())),
                (dict(markers=["bare 12 " + ids], stops=["12 " + states("running")]), "bare", "", "A " + given("<state>")),
                (dict(markers=["bare 12 " + ids], stops=["12"]), "bare", given("running"), "S stop line 1 leaves out " + ids.replace(" ", ", ")),
                (dict(markers=["bare 2", ".12 12 " + ids], stops=["2", "12 " + states("interrupted")]), "bare", "", "M .12 " + ids),
                (dict(markers=["bare 12 " + ids], stops=["12 " + states("running")], tail=fix(13)), "bare", given("running"), "RENAME")):
            with self.subTest(want=want):
                self.folder_of(**folder)
                seen = self.ask(name, tasks)
                self.assertEqual(seen[2], self.lines(want, name))
                for order in ("call stopline", "write a mark for agent mark", "a new stop line is needed", "rename agent rename"):
                    with self.assertRaises(AssertionError, msg=order):
                        order_of_y5(self, "HANDED-BACK", tasks, seen[3], [*seen[2], "left to do: " + order])
                    if want == "RENAME":        # also in the line that orders the rename
                        with self.assertRaises(AssertionError, msg=order):
                            order_of_y5(self, "HANDED-BACK", tasks, seen[3], [seen[2][0], seen[2][1] + " and " + order, *seen[2][2:]])

    def test_only_the_expected_new_name_is_an_order_for_the_rename(self):
        self.folder_of(**self.CLEAN)
        seen = self.ask("bare", "a7=running")
        for at, name in ((1, ".02"), (1, ".012"), (1, ".2"), (1, ".120"), (2, ".2"), (2, ".012"), (2, ".120")):
            wrong = list(seen[2])
            wrong[at] = wrong[at].replace("HANDED-BACK.12", "HANDED-BACK" + name)
            with self.subTest(line=at, name=name), self.assertRaises(AssertionError):
                order_of_y5(self, "HANDED-BACK", "a7=running", seen[3], wrong)

    def test_the_part_that_these_lines_name_is_in_the_docs(self):
        text = (ROOT / "docs" / "hand-back.md").read_text(encoding="utf-8")
        self.assertEqual(self.TELL, 'tell the main session (docs/hand-back.md, "Tell the main session")')
        self.assertEqual(SOURCE.read_text(encoding="utf-8").count("docs/hand-back.md"), 1)
        self.assertIn("1. Another marker in the folder, cancelled or not, has the same or a higher entry number", " ".join(text.split()))
        self.assertEqual(text.count("\n## Tell the main session\n\nThis part is for the main session. "), 1)

    def test_the_rule_of_that_part_stands_before_its_cases(self):
        # Wrong versions: the words before, by which the call for the newest marker lifts a line of another one. `passage` below follows it.
        text = (ROOT / "docs" / "hand-back.md").read_text(encoding="utf-8")
        part = " ".join(text.partition("\n## Tell the main session\n")[2].partition("\n## ")[0].split())
        head, cases = part.split(" Then the first case that fits: ")
        self.assertIn("each with the saved pair: `check` without `--marker` and `--task`; for the newest hand-back one call without `--task` and one "
                      "with the state of each agent that the marker lists, read just then; and for each other marker in the folder that `log.md` does "
                      "not cancel the one with the states.", head)
        self.assertIn("Only the line `- Cancelled: <its file name>` in an entry of `log.md`, alone but for spaces around it, cancels one.", head)
        self.assertIn("A true line that already stands in `log.md` is not to be written again and does not hold up the line", cases)
        first = "Then look at case 1 below, before all else here: if it fits, no other sentence permits a step. Then the gate. "
        self.assertIn(first, head)
        for words in (
                "It stands before each step, yours and each write or rename of the next lead, until the newest's call prints `nothing that check can "
                "see` and no call forbids; make all calls again before each. A rename and its Result are two steps.",
                "A step is permitted only if no call, also none that a case below asks for, ended with exit 2 and none prints a line that forbids: one that begins with `left to do` and says "
                "to write or to rename nothing (also `rename nothing` alone, but not the lines of an order below it). Else nothing is written or "
                "renamed, also no stop line: tell the owner, with each such line and a Result held back.",
                "What the step settles, in all calls for the newest only. The step of case 2 is the write that the next lead makes there:",
                "No other step settles one.",
                "One thing goes before the gate. While the newest's latest stop line is missing or no success, the old lead may still run: one stop "
                "and its line do not wait for `is there already, or cannot be looked at`, which `check` prints only after a success. Each other "
                "line that forbids holds, for a retry too. Once the latest is a success, no further line goes before the gate. "
                "After two in a row without success write none, tell the owner, though `check` says `stop line` again.",
                "Until the latest is a success, each message to the owner begins with: the old lead `<id>` may still be running (not if the harness shows it "
                "ended), and what is needed to stop it. If you wrote a stop line, it says so, and when.",
                "whose own agents are settled, the owner can have it cancelled in `log.md`: that line is written on the owner's word, not held by the gate."):
            self.assertEqual(head.count(words), 1, words)
        self.assertEqual(head.count("make all calls again"), 1)
        self.assertNotIn("first good", head)
        self.assertIn(" what the call for a marker that `log.md` cancels would print, such as a missing stop line;", " ".join(
            text.partition("What these lines do not see:")[2].partition("\n## ")[0].split()))
        self.assertEqual(EveryPair.SETTLES, {"2": "has an open line on agent", "3": "stop line"})
        self.assertEqual(EveryPair.ONLY_A_CALL, ["--task is missing", "HANDED-BACK is there: call check without --marker first", "no marker"])
        for words, line in zip(EveryPair.ONLY_A_CALL + ["is there already, or cannot be looked at"],
                               (self.ask_all("HANDED-BACK", "a7=<state>")[0], self.later()[0], self.NO_MARKER[0], self.taken()[0])):
            self.assertIn(words, line)
        self.assertLess(head.index(first), head.index("does not point here, that line holds"))
        self.assertIn(EveryPair.SETTLES["2"], self.open_line("HANDED-BACK.2", "a7"))
        self.assertIn("the call for the newest and the call for that marker both print it", cases)
        self.assertIn("If one that has such a file still runs, wait for its end; step 3 there says what to do when the deadline passes.", cases)
        self.assertNotIn("Only a new stop line", cases)
        self.assertIn("4. The line has the words `is there already, or cannot be looked at`, or it is any other line that points here: nothing is "
                      "written or renamed, also no stop line. Tell the owner.", cases)
        self.assertIn("nothing is written before you have a true line for each", cases)
        self.assertIn("Else a saved answer that counts now can be lost.", cases)


class Pointer(str):
    """The words of the tool that name the page; USED takes the line of the tool from which each use is printed."""
    def __new__(cls, text, used):
        self = super().__new__(cls, text)
        self.used = used
        return self

    def __str__(self):
        self.used.append(sys._getframe(1).f_lineno)
        return str.__str__(self)


class EveryPair(AddedLines):
    """A next lead, then a main session, that does what the printed lines say, from many folders with two markers. No order
    of a line may differ from what the same call prints that is told the true state of each listed agent."""
    OLD_LOG = "# Log: f\n\n## 1 - 2026-12-22 10:00\n\n- Done: x\n\n## 2 - 2026-12-22 10:05\n\n" + HAND_BACK + "\n"
    NEW_LOG = OLD_LOG + "\n" + fix(3, marker=2) + "\n## 12 - 2026-12-22 10:10\n\n" + HAND_BACK + "\n"
    SHOWN = {"running": "running", "ended": "finished before the stop", "interrupted": "interrupted", "unknown": "unknown before and after"}
    FILES = {"none": None, "answer": (None, "10:00"), "0 at 10:00": ("0", "10:00"), "0 at 10:15": ("0", "10:15"),
             "0 at 10:21:10": ("0", "10:21:10"), "124": ("124", "10:00"), "no file": None}
    WHERE = ("call", "other", "both", "none")
    DIMENSIONS = dict(
        place=("bare/archived", "archived/bare", "archived/archived"), number=("higher", "same", "lower", "same count", "a line more", "a line less", "lower, a line more"),
        cancelled=(False, True), a7=WHERE, b8=WHERE, shown=tuple(SHOWN), shown_other=tuple(SHOWN), shown_b8=("running", "interrupted", "unknown"),
        files=tuple(FILES), true=("running", "ended", "unreadable", "cut"), old_lead=("ended", "running"), true_b8=("running", "ended", "unreadable"),
        given=("none", "true", "a7 unreadable", "only b8"), resumed=(False, True), stopped=(True, True, True, False))
    CASES = 900
    # One letter for the end of each walk. The next lead: C S M T the line; H held; N nothing left; W steps with no line that fits.
    # Then the main session, from C S M T on: g a call prints a line that forbids the step, or ends with exit 2; 1 2 3 4 the case of the
    # passage that ends at the owner; w the answer `WAIT` holds; x an
    # agent with an `.exit` file runs, so it waits; 0 no open marker; else as before; `.` not asked.
    LEAD = (
        "SSCCSSSCSSNTSCSNNNNSSSSMSCSCNNCNWSCNCNCCSCSSSTSCCSSMMTCTSWSCNSTCSCWSSMTSWSSNTNMNSSSMSTSSSWSTNSSMMSCTNWCNSCWSCHMCSMSSWSNS"
        "CSCNCWNSWCWCMSTNSSSCMMCSSSTMSTSMSSMSSWNSSWCTSNTNSCTSSSSTMNSWSSMCSCSNNSTMCTCTTMTSSSSSMMMSSSMWMNCNTWSTCNCNSNTCSNCNSSCSNNNT"
        "TSMSSSNSSCSSWMWCCSNMTSSSCNMCNNTCSNCSSSSCMMMMMTSNNNTNSMCSCTNWSSWTWMTCCCTSSCSSWSSNSTTNSCNCTCTCTMMMSNCCWSSCTWSSSNSNSMCCSWNN"
        "CSSSNCSWSSSMCTMNTSSSSMCNSSSWTCCSCTCSCSTSMSCMSSCWSNSSWSSNCNCNSNTNNSSMTWNTMSCSSMSTTSSSNSSMMCHSCSSCSNWSSMCSSCNNSMNCCSSSMSSS"
        "SSSTSMSNTSSSTSSWCCSSSCTSCCSSSTMCSWMMNWSMTSSSSNNNSMSMSSSSCMWSWNSTTSTCSSNSSCSNSTSSSTSSSNSCSNNSSSNCWSCSWCCMMTCMCSCNSTMMSSMM"
        "SSCCMSCMMCMTNSNSCSSTCSSNCSSNNSMCSTWSSSNSSCWSSNWSSMWNWNSSMWMWSSNNNCCSSCWTMMSSMCSSSSWCCMSSMCCSSWCNHNNMSCSCNSNSCTTNNTMCMSSS"
        "SCMCMNCSCNSSHCCSNNSSCMSSMWCCNSSSTSSCSSSMSCNMTNTSSNSNNSMSCSSCSSCSSMHSSSTNWSCSMSNSMSNWSTNSWSWSSSNSCSMSCMSCSCCCTCSCSSSSWTSS"
        "SSCCCNTCSCTSWSWMSNWSSNMSCTNCSTSMMTSMWTSCMCMWCMCMTSNSMSSSSWMS")
    MAIN = (
        "11g11g1111.1111....1g1wg1111..1..1N.1.111111111NN11111111.11.N1111.11g11.N1.1.g.x112111g1.11.1121g11..N.1N.gg.11121g.1.1"
        "111.g..g.g.1111.11111g111111111111211..11.111.1.11111g111.1.11gN111..111g111111111g1g21111g.1.1.1.11g.1.1.111.1.g1g1...1"
        "1121g1.11g11.1.111.g111g1.11..1gN.111111g2gg111...1.111111..11.1.111Ng121111.1g.N11.1g.11111111g1.g1.1NN1.111.1.11111..."
        "1111.11.111g11g.11N111N.1g1.1g11g1111111g11g111.1.11.11.g.1.g.1..1111..111w1121111g1.11111.1wN111..11111g1..1g.1111g1111"
        "1111g11.111111N.W111g111g111111g1.11..1111111...1ggg111111.1..111w1111.11g1.111111111.1g1..111.1.111.112g11g1g1.11N11gg1"
        "g111N1N1g111.1.111g1111.111..11111.111.11g.g1..g11....111.1.g1...1g11g.1gg111g1g11.wg1N11N1Ng.1....11111.1.1g11..11Ng111"
        "g1111.111.11.1NN..1112111.w1.1N1111g11gg11.g1.111.1..1g1gg1w11111g.1111..11111.111..11.g.1.111.11221111111W111111111.111"
        "g11gw.1g1111.1.11..11.11g1.g11g1N111.111g11.111111.gW111g.11")

    # What `every_pair` held in the walk: states, lines, ordered pairs of lines, those of two lines that point to the page, and those
    # where the first line is one that the page takes out and a write follows.
    HELD = [2151, 3595, 3020, 1104, 24]
    # The pairs of these: the line for another marker, then the one for the newest; or two of one call. No others can be: T comes only
    # for the name HANDED-BACK, which is the newest; beside it the call for another marker ends before M; in one call S, C and T stand alone.
    MET = {a + " " + b for a in "SCM" for b in "SCMT"} - {"M T"} | {"M M, one call"}

    def cases(self):
        """The folders: each value of each dimension by a fixed series, the same on every Python."""
        series = random.Random(12)
        for _ in range(self.CASES):
            yield {name: values[int(series.random() * len(values))] for name, values in self.DIMENSIONS.items()}

    # -- the folder is held in memory; each distinct folder and call runs once
    def setUp(self):
        super().setUp()
        self.now, self.on_disk, self.known, self.codes, self.begin = {}, {}, {}, {}, time.time()
        self.pair = "%d:%s" % (self.NEW_LOG.count("\n"), sha(self.NEW_LOG))
        self.clock, self.old_lead, self.lost, self.over, self.limit = "10:21", "ended", [], [], 0
        self.blind, self.states, self.count_of, self.met, self.used, self.from_use = False, set(), [0, 0, 0, 0, 0], set(), [], {}
        for name, new in (("present", self.look(lead_handover.present)), ("TELL", Pointer(lead_handover.TELL, self.used))):
            patch = mock.patch.object(lead_handover, name, new)
            patch.start()
            self.addCleanup(patch.stop)
        patcher = mock.patch.object(lead_handover, "now", lambda: "2026-12-22 " + self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.log.unlink()
        (self.focus / "next.md").unlink()

    def look(self, real):
        """`present`; with `blind` the look of `name_taken` at the new name fails."""
        def present(path):
            if self.blind and sys._getframe(1).f_code.co_name == "name_taken":
                raise focus_check.Unreadable(path, "no permission")
            return real(path)
        return present

    def sync(self):
        """Writes what differs from the folder as it is held."""
        for name in [n for n in self.on_disk if n not in self.now]:
            (self.focus / name).unlink()
            del self.on_disk[name]
        for name, (text, when) in self.now.items():
            if self.on_disk.get(name) != (text, when):
                (self.focus / name).write_text(text, encoding="utf-8")
                stamp = time.mktime(time.strptime("2026-12-22 " + (when + ":00")[:8], "%Y-%m-%d %H:%M:%S")) if isinstance(when, str) else self.begin + when
                os.utime(str(self.focus / name), (stamp, stamp))
                self.on_disk[name] = (text, when)

    def ask(self, name, tasks, *more):
        self.key = key = (tuple(sorted(self.now.items())), name, tuple(sorted(tasks.items())), more, self.blind, self.pair)
        if key not in self.known:
            self.sync()
            self.used.clear()
            code, out, err = run_tool(
                "check", "--focus", self.focus, "--saved", self.pair,
                *(["--marker", name] if name != "HANDED-BACK" else []), *(["--task", *("%s=%s" % x for x in sorted(tasks.items()))] if tasks else []), *more)
            self.assertEqual(added(err)[1], [NOT_JUDGED] if code == 2 and not out and "usage error" not in err else [], err)
            self.codes[key] = code
            points = self.points(out)
            self.assertEqual(len(points), len(self.used), out)
            self.from_use.update(zip(points, self.used))
            for line in points:
                self.assertEqual(self.step(line), self.STEP[self.kind(line)], line)
            if not self.blind:      # what Y5 reads in the folder does not show a look that fails
                order_of_y5(self, name, " ".join("%s=%s" % x for x in tasks.items()), *added(out + err))
            self.known[key] = out + (err if code == 2 else "")
        return self.known[key]

    def text(self, name):
        return self.now[name][0]

    def markers(self):
        return sorted(name for name in self.now if name.startswith("HANDED-BACK"))

    def listed(self, name):
        return re.findall(r"^- agent (\w+):", self.text(name), re.M)

    def numbers(self, name):
        """The entry numbers of a marker: in its `Log:` line and in its file name."""
        return {int(n) for n in re.findall(r"^Log: entry (\d+)", self.text(name), re.M) + name.split(".")[1:]}

    def count(self, name):
        return int(re.search(r"^Log: entry \d+, (\d+) lines", self.text(name), re.M)[1])

    def told(self, agent):
        """What `--task` says of an agent; `cut`: a `no file` agent that ended before its final answer."""
        return self.true[agent].replace("cut", "ended")

    def truth_for(self, name):
        return {agent: self.told(agent) for agent in self.listed(name)}

    def add(self, *lines):
        """The next entry of the log."""
        log = self.text("log.md")
        number = max(int(n) for n in re.findall(r"^## (\d+) - ", log, re.M)) + 1
        self.now["log.md"] = (log + ("" if log.endswith("\n\n") else "\n") + entry(number, *lines), 0)

    def build(self, case):
        """The folder of a case; gives the name of the marker of the call."""
        more = {"a line more": 1, "lower, a line more": 1, "a line less": -1}.get(case["number"], 0)
        numbers = {"higher": (2, 12), "lower": (12, 2), "lower, a line more": (12, 2), "same count": (12, 14)}.get(case["number"], (12, 12))
        log = self.NEW_LOG + "\n" * bool(more)
        call, other = (("HANDED-BACK" if side == "bare" else "HANDED-BACK.%d" % n) for side, n in zip(case["place"].split("/"), numbers))
        other = "HANDED-BACK.012" if other == call else other
        self.now = {"log.md": (log, -100), "next.md": (NEXT, -100)}
        stops = []
        for side, name, number, shown in (("call", call, numbers[0], case["shown"]), ("other", other, numbers[1], case["shown_other"])):
            has = [(a, s) for a, s in (("a7", shown), ("b8", case["shown_b8"])) if case[a] in (side, "both")]
            text = self.OLD_LOG if number == 2 and not more else self.NEW_LOG + "\n" * ((side, more) in (("other", 1), ("call", -1)))
            self.now[name] = (self.mark_text(number=number, count=text.count("\n"), digest=sha(text),
                                             agents=["agents:"] + ["- agent %s: %s" % (a, "no file" if (a, case["files"]) == ("a7", "no file") else a + ".txt")
                                                                     for a, _ in has] if has else ["agents: none"]), -50)
            stops.append((number, side, has))
        stops = [(number, side, "10:%d L1 stopped%s" % (10 * k, "".join("; %s %s" % (a, self.SHOWN[s]) for a, s in has)))
                 for k, (number, side, has) in enumerate(sorted(stops, key=lambda s: s[0]), 1)]
        self.now["inbox.md"] = ("".join("old lead stopped %d: 2026-12-22 %s\n" % (number, rest) for number, side, rest in stops
                                        if case["stopped"] or number != numbers[0]), -40)
        if self.FILES[case["files"]]:
            code, when = self.FILES[case["files"]]
            self.now["a7.txt"] = ("an answer\n", when)
            if code:
                self.now["a7.txt.exit"] = (code + "\n", when)
        if case["cancelled"]:
            self.add("- Cancelled: " + other)
        if case["resumed"]:
            self.add("- Settled: resumed a7: running (stop line 1)")
        self.true = {"a7": case["true"] if case["files"] == "no file" else case["true"].replace("cut", "ended"), "b8": case["true_b8"]}
        self.clock, self.old_lead, self.lost = "10:21", case["old_lead"], []
        self.over = []
        return call

    NAMES = (("L1", "HANDED-BACK is there: call check without"), ("T", "is there already"), ("M", "has an open line on agent"), ("A", "--task is missing for"),
             ("C", "the last stop line shows"), ("S", ": no stop line of this marker"), ("S", ": stop line "), ("H", "the log cancels a HANDED-BACK"),
             ("STEPS", "in this order"), ("RENAME", "for HANDED-BACK, now"), ("ENTRY", "one correction entry with this line"),
             ("ENTRY", "before any further write"), ("N", "nothing that check can see"),
             ("U", "cannot be read whole"), ("HASH", "stop and tell the main session"), ("X", "nothing was judged"), ("NM", "no marker: the next lead"))
    CANCEL, CORRECT = "only if the main session says", "in one correction entry"

    def kind(self, out):
        heads = [line for line in added(out)[1] if line.startswith("left to do")]
        found = list(dict.fromkeys(next((k for k, words in self.NAMES if words in line), line) for line in heads))
        self.assertIn(len(found), (1, 2) if found[0] == "STEPS" else (1,), out)       # one order; a held rename can stand below the steps
        return found[0]

    def to_do(self, out):
        """(marker, when, line) for each line that `check` prints for the log."""
        found, head = [], None
        for line in out.splitlines():
            head = re.match(r"write in log\.md for (\S+?), (.*):$", line) or (head if line.startswith("  ") else None)
            if head and line.startswith("  "):
                found.append((head[1], head[2], line[2:]))
        return [x for x in found if not x[1].startswith(self.CANCEL)]

    def fact(self, line):
        """The state of an agent for which a line is true."""
        return ("running" if "it runs and keeps" in line or ": running" in line else "unreadable" if "its state" in line else "ended")

    def fits(self, when, line):
        """Whether the next lead can write this line on an agent, with the true states."""
        agent = re.search(r"\b(a7|b8)\b", line)
        if not agent or when.startswith(self.CORRECT) or "ended again" in when:
            return False
        if when.startswith("before a resume") or self.true[agent[1]] == "cut":
            return when.startswith("before a resume") and self.true[agent[1]] == "cut" and "\n%s\n" % line not in self.text("log.md")
        return when.startswith("in an entry with no other field") or self.fact(line) == self.true[agent[1]]

    def orders(self, out):
        lines = [line for line in out.splitlines() if not line.startswith("note")]
        return lines[next(k for k, line in enumerate(lines) if line.startswith(("write in log.md", "left to do"))):]

    def informed(self, name, tasks, out):
        """An order for a write or a rename is the one of the call that knows each true state; its own lines fit --task."""
        full = self.truth_for(name)
        self.assertEqual(set(tasks), set(full), "an order, and a state is missing")
        if tasks != full:       # the limit of the rule: a state given as unreadable is taken as it is
            self.assertTrue(all(tasks[a] in (full[a], "unreadable") for a in full))
            self.limit += self.orders(self.ask(name, full)) != self.orders(out)
        for marker, when, line in self.to_do(out):
            agent = re.search(r"\b(a7|b8)\b", line)
            if agent and marker == name and not when.startswith(self.CORRECT):
                self.assertNotIn((tasks[agent[1]], self.fact(line)),
                                 (("ended", "running"), ("ended", "unreadable"), ("running", "ended"), ("running", "unreadable")), out)

    def write_line(self, line):
        """One line on an agent in an entry; after a `Settling` line the next lead resumes the agent, and it runs."""
        self.add(line)
        if line.startswith("- Settling:"):
            self.true[re.search(r"\b(a7|b8)\b", line)[1]] = "running"

    def lead(self, name, tasks, main=None):
        """The end of a next lead that does what each line says; MAIN: what the main session does where a line names it."""
        asked = set()
        for _ in range(24):
            if main != self.old_passage:
                self.every_pair()
            out = self.ask(name, tasks)
            kind, lines = self.kind(out), self.to_do(out)
            if main and kind in ("STEPS", "ENTRY", "RENAME", "N"):
                if main == self.passage and (self.first_case(name) or self.gate()):      # the gate stands before the steps of the next lead too
                    return "1" if self.first_case(name) else "g", name, tasks
                self.barred(kind)
            if kind in ("STEPS", "ENTRY", "RENAME", "N"):
                self.informed(name, tasks, out)
            if kind == "A":
                tasks = self.truth_for(name)
            elif kind == "L1":
                name, tasks = "HANDED-BACK", self.truth_for("HANDED-BACK")
            elif kind == "STEPS":
                line = next((line for m, when, line in lines if self.fits(when, line)), None)
                rest = list(dict.fromkeys(line for m, when, line in lines if when.startswith(self.CORRECT)))
                if not line and not rest:
                    return "W", name, tasks
                if line:
                    self.write_line(line)
                    tasks = self.truth_for(name)
                else:
                    self.add(*rest)
            elif kind == "ENTRY":
                self.add(next(line.strip() for line in out.splitlines() if line.startswith("  - Correction:")))
            elif kind == "RENAME":
                new = re.search(r"rename HANDED-BACK to (\S+)", out)[1]
                self.assertNotIn(new, self.now, "a rename over a marker")
                self.now[new], name = self.now.pop("HANDED-BACK"), new
                if main == self.passage and (self.first_case(name) or self.gate()):      # the Result is a write of its own
                    return "1" if self.first_case(name) else "g", name, tasks
                if main:
                    self.barred("RESULT")
                self.add("- Result: pass - renamed | new files: as listed (intent 12)")
            elif main and kind in "CSMT":
                step, what = main(kind, out, name, asked)
                if step == "owner":
                    return what, name, tasks
                if step in ("write", "stop line"):
                    self.barred(step, {"write": "2", "stop line": "3"}[step])
                if step == "write":
                    marker, agent = next(m for m, _, line in lines if line == what), re.search(r"\b(a7|b8)\b", what)[1]
                    again = self.ask(marker, {agent: self.told(agent)})
                    if what not in [line for _, _, line in self.to_do(again)] or re.search("agent %s: .*goes against" % agent, again):
                        self.lost.append(self.UNTRUE)
                    self.write_line(what)
                elif step == "stop line":
                    asked.add((name, kind))
                    self.new_stop_line(name, what)
                name = what if step == "ask" else name
                tasks = self.truth_for(name)
            else:
                return kind, name, tasks
        self.fail("no end\n" + out)

    def called(self):
        """The markers that the passage calls `check` for: the newest, and each other one that the log does not cancel."""
        return [m for m in self.markers() if m == self.newest() or not cancels(m, self.text("log.md"))]

    def forbids(self, name, tasks, *more):
        """What one call says against a step: its exit status 2, and each line `left to do` that says to write or to rename nothing."""
        out = self.ask(name, tasks, *more)
        return ["exit 2"] * (self.codes[self.key] == 2) + [
            line for line in added(out)[1] if line.startswith("left to do") and re.search(r"\b(writes?|rename) nothing\b", line)]

    def barred(self, step, settles=None):
        """At a write, a rename or a good end: each line that forbids it, in ANY call for a marker that is called, but for those that
        the page takes out. It makes the calls itself and does not ask `gate` for them. SETTLES: the case whose step this is."""
        calls = [("HANDED-BACK", {})] + [(m, tasks) for m in self.called() for tasks in ({}, self.truth_for(m))]
        if settles == "3" and self.old_lead == "ended":     # the call that case 3 asks for
            calls.append((self.newest(), self.truth_for(self.newest()), "--lead-state", "ended"))
        for name, tasks, *more in calls:
            self.over += [(step, name, sorted(tasks), line) for line in self.forbids(name, tasks, *more) if not self.excused(line, name, tasks, settles)]

    def newest(self):
        """`HANDED-BACK`, else the highest number that no line of the log cancels, else None."""
        open_ = [m for m in self.markers() if not cancels(m, self.text("log.md"))]
        return "HANDED-BACK" if "HANDED-BACK" in self.now else max(open_, key=lambda m: int(m.split(".")[1]), default=None)

    # -- docs/hand-back.md, "Tell the main session", as the test reads it
    PAGE = " ".join((ROOT / "docs" / "hand-back.md").read_text(encoding="utf-8").partition("\n## Tell the main session\n")[2].partition("\n## ")[0].split())
    BY_WORDS = re.findall(r" (\d)\. The line has the words `([^`]*)`", PAGE)
    GATE = PAGE.partition(" Then the gate. ")[2].partition(" Then the first case that fits: ")[0]
    SETTLES = dict(re.findall(r"The step of case (\d) is [^:`]*: it settles `([^`]*)`", GATE))
    ONLY_A_CALL = re.findall(r"`([^`]{9,})`", GATE.partition("only which call to make, since you made it: ")[2].partition(". ")[0])
    STEP = {"S": "3", "C": "3", "M": "2", "T": "4"}

    def points(self, out):
        """The printed lines that send somebody to the page."""
        return [line for line in out.splitlines() if "docs/hand-back.md" in line]

    def step(self, line):
        """The number of the one case whose words this line has."""
        found = [number for number, words in self.BY_WORDS if words in line]
        self.assertEqual(len(found), 1, "each line that points to the page has one step: " + line)
        return found[0]

    def true_line(self, name, out, line):
        """For `has an open line on agent`: the line for the log that is true, "" if it is there already, None if there is none."""
        other, agent = re.search(r"left to do: (\S+) has an open line on agent (\w+)", line).groups()
        again = self.ask(other, {agent: self.told(agent)})
        here, there_ = ([(when, line) for m, when, line in self.to_do(o) if m == other and re.search(r"\b%s\b" % agent, line)] for o in (out, again))
        fit = [line for when, line in reversed(here) if (when, line) in there_ and (
            line.startswith("- Settling:") or "ended again" in when if self.true[agent] == "cut"
            else not line.startswith("- Settling:") and self.fact(line) == self.told(agent))]
        return next((line for line in fit if "\n%s\n" % line not in self.text("log.md")), "" if fit else None)

    def first_case(self, newest):
        return any(max(self.numbers(m)) >= min(self.numbers(newest)) or self.count(m) > self.count(newest) for m in self.markers() if m != newest)

    def passage(self, kind, out, name, asked):
        """docs/hand-back.md, "Tell the main session": (step, its object). ASKED: the (marker, line) of its stop lines so far."""
        newest = self.newest()
        if not newest:
            return "owner", "0"
        if self.first_case(newest):
            return "owner", "1"
        if newest != name or out != self.ask(newest, self.truth_for(newest)):
            return "ask", newest
        lines = self.points(out)
        step = self.step(lines[0])
        if step == "4":
            return "owner", "4"
        if self.gate(step):
            return "owner", "g"
        if step == "2":
            true = [self.true_line(name, out, line) for line in lines]
            return ("write", next(filter(None, true))) if None not in true and any(true) else ("owner", "2")
        if (name, kind) in asked:
            return "owner", "3"
        self.sync()
        view = lead_handover.View(argparse.Namespace(focus=str(self.focus), saved=None, lead_state=None, marker=name, tasks={}))
        latest = [line.problem(view.marker) for line in view.stops(view.marker)][-2:]
        if len(latest) == 2 and all(latest):        # two in a row without a success: oversee.md, step 4
            return "owner", "3"
        full, more = self.truth_for(name), ["--lead-state", "ended"] if self.old_lead == "ended" else []
        self.why = [("X" if line == "exit 2" else self.kind(line), name, True) for line in self.forbids(name, full, *more)
                    if not self.excused(line, name, full, step)]
        if self.why:
            return "owner", "g"
        answer, *reasons = self.ask(name, full, *more).partition("\nnext lead")[0].split("\n")
        if answer == "stop the old lead: WAIT" and not all(
                re.search(r"=ended goes against|\(no reason to wait: the old lead has ended\)$", line) for line in reasons if not line.startswith("  recover:")):
            return "owner", "w"
        exits = {agent: self.now[agent + ".txt.exit"][1] for agent in full if agent + ".txt.exit" in self.now}
        if any(full[agent] == "running" for agent in exits):
            return "owner", "x"
        if exits and max(exits.values())[:5] >= self.clock:
            self.clock = "%s:%02d" % (max(exits.values())[:2], int(max(exits.values())[3:5]) + 1)
        own = re.findall(r"^(?:old lead stopped|stop failed) %d: \S+ \S+ \S+ (\w+)" % max(self.numbers(name)), self.text("inbox.md"), re.M)
        return "stop line", self.old_lead == "running" and own[-1:] != ["stopped"]

    def excused(self, line, name, tasks, step):
        """The page takes this line out: the STEP (the number of its case) settles it, or it says only which call to make."""
        task, beside, no_marker = self.ONLY_A_CALL
        return (task in line and not tasks or beside in line or no_marker in line and "HANDED-BACK" not in self.now and self.newest() is not None
                or name == self.newest() and step in self.SETTLES and self.SETTLES[step] in line)

    def calls(self):
        """The calls that the page asks for: of the older ones only the call with the states. That their other call never forbids alone
        is held by `barred`, which makes it."""
        newest = self.newest()
        return [("HANDED-BACK", {})] + [(m, tasks) for m in self.called() for tasks in ([{}] if m == newest else []) + [self.truth_for(m)]]

    def gate(self, settles=None):
        """The lines that forbid the step, over all calls of the passage: (kind, marker, whether the call had the states)."""
        self.why = [("X" if line == "exit 2" else self.kind(line), m, bool(tasks)) for m, tasks in self.calls()
                    for line in self.forbids(m, tasks) if not self.excused(line, m, tasks, settles)]
        return self.why

    def every_pair(self):
        """In this state, and in the same one with a look at the new name that fails: each line that points to the page has the one
        step of its kind, and no step that the page gives for a second line permits a write that a first line forbids."""
        newest, clock, was = self.newest(), self.clock, self.blind
        for self.blind in (False, True) if newest == "HANDED-BACK" else (False,):
            key = (self.blind, clock, self.old_lead, tuple(sorted(self.true.items())), tuple(sorted(self.now.items())))
            if key in self.states:
                continue
            self.states.add(key)
            outs = {m: self.ask(m, self.truth_for(m)) for m in self.markers()}
            lines = [(m, line) for m in self.called() for line in added(outs[m])[1] if line.startswith("left to do")]
            for line in {line for out in outs.values() for line in self.points(out)}:
                self.assertEqual(self.step(line), self.STEP[self.kind(line)], line)
            permits = set()
            for start in [m for m in outs if self.points(outs[m])]:
                step, _ = self.passage(self.kind(outs[start]), outs[start], start, set())
                self.clock = clock
                if step in ("write", "stop line") or step == "ask" and self.kind(outs[newest]) in ("STEPS", "ENTRY", "RENAME", "N") and not self.gate():
                    permits.add({"write": "2", "stop line": "3", "ask": None}[step])
            self.count_of[0] += 1
            self.count_of[1] += len(lines)
            if permits and self.points(outs[newest]):
                self.assertIn(self.step(self.points(outs[newest])[0]), ("2", "3"))
            for (m, first), (n, second) in itertools.permutations(lines, 2):
                self.count_of[2] += 1
                kinds = self.kind(first), self.kind(second)
                if set(kinds) <= set(self.STEP):
                    self.count_of[3] += 1
                    if m == n or n == newest:
                        self.met.add(" ".join(kinds) + ", one call" * (m == n))
                if n != newest or not permits or not re.search("write (and rename )?nothing", first):
                    continue
                # what is asked for by the line is done: the call that it names, or the call for the marker that it names
                self.assertTrue(all(self.excused(first, m, self.truth_for(m), step) for step in permits), (permits, first, second))
                self.count_of[4] += 1
                if kinds[0] == "M":
                    self.assertIn(re.search(r"left to do: (\S+) has", first)[1], self.called())
                    self.assertIsNotNone(self.true_line(m, outs[m], first), (first, second))
        self.blind = was

    def old_passage(self, kind, out, name, asked):
        """The words before: no look at `WAIT`, at the time of an `.exit` file or at the counts of the lines."""
        newest, log = self.newest() or name, self.text("log.md")
        if name != newest and (newest == "HANDED-BACK" or max(self.numbers(newest)) != max(self.numbers(name))):
            return "ask", newest
        if any(max(self.numbers(m)) >= min(self.numbers(name)) for m in self.markers() if m != name):
            return "owner", "1"
        if kind == "M":
            other, agent = re.search(r"left to do: (\S+) has an open line on agent (\w+)", out).groups()
            true = [line for m, _, line in self.to_do(out) if m == other and re.search(r"\b%s\b" % agent, line)
                    and self.fact(line) == self.told(agent) and "\n%s\n" % line not in log]
            return ("write", true[0]) if true else ("owner", "2")
        return ("owner", "3") if asked else ("stop line", self.old_lead == "running")

    def counted(self):
        """(marker, agent) of each saved answer that counts, as the tool itself judges it."""
        self.sync()
        found = set()
        for name in self.markers():
            view = lead_handover.View(argparse.Namespace(
                focus=str(self.focus), saved=(self.NEW_LOG.count("\n"), sha(self.NEW_LOG)), lead_state=None, marker=name, tasks={}))
            if not view.cancelled(name):
                found |= {(name, a.id) for a in view.marker.agents if a.answer and view.left(view.marker, a) == "saved"}
        return found

    def only_a_cancel_ends(self):
        """(call, marker, agent) of each open reason for which no line but a cancel line is printed."""
        found = set()
        for name in self.markers():
            out = self.ask(name, self.truth_for(name))
            lines = self.to_do(out)
            for marker, agent in re.findall(r"^  (HANDED-BACK\S*): agent (\w+): (?!.*goes against)", out, re.M):
                if not any(m == marker and re.search(r"\b%s\b" % agent, line) for m, _, line in lines):
                    found.add((name, marker, agent))
        return found

    INTERRUPTED, NO_ANSWER, STUCK = "a running agent was interrupted on WAIT", "a saved answer counts no more", "only a cancel line ends a reason"
    UNTRUE = "a line that the call with the true state does not print"

    def new_stop_line(self, name, stop):
        """STOP: the old lead still runs and is stopped now, and its agents with it. What is lost by it goes to `lost`."""
        before, counted, full = self.only_a_cancel_ends(), self.counted(), self.truth_for(name)
        if stop and "running" in full.values() and self.ask(name, full).startswith("stop the old lead: WAIT"):
            self.lost.append(self.INTERRUPTED)
        argv = ["--focus", self.focus, "--lead", "L1", "--marker", name, *(["--task", *("%s=%s" % x for x in full.items())] if full else [])]
        self.sync()
        for half in (["--before"], ["--after", "--lead-state", "stopped"]):
            self.assertEqual(run_tool("stopline", *half, *argv)[0], 0)
        self.now["inbox.md"], self.old_lead = (self.inbox.read_text(encoding="utf-8"), -40), "ended"
        self.on_disk.pop("inbox.md", None)
        shutil.rmtree(str(self.focus / "stop"))
        self.lost += [self.NO_ANSWER] * bool(counted - self.counted()) + [self.STUCK] * bool(self.only_a_cancel_ends() - before)

    def one(self, *stops, name="HANDED-BACK", agents=("a7: a7.txt",), exit_at=None):
        """A folder with one marker of entry 12; STOPS: the agents in each of its stop lines."""
        self.now = {"log.md": (self.NEW_LOG + "\n", -100), "next.md": (NEXT, -100), "inbox.md": ("".join(
            "old lead stopped 12: 2026-12-22 10:20 L1 stopped; %s\n" % stop for stop in stops), -40)}
        self.put_in(name, 12, self.NEW_LOG, agents)
        if exit_at:
            self.now.update({"a7.txt": ("an answer\n", exit_at), "a7.txt.exit": ("0\n", exit_at)})

    def put_in(self, name, number, text, agents):
        self.now[name] = (self.mark_text(number=number, count=text.count("\n"), digest=sha(text),
                                         agents=["agents:"] + ["- agent " + a for a in agents] if agents else ["agents: none"]), -50)

    def beside(self, text, agents, shown, *stop, own=("a7: a7.txt",), cancelled=False):
        """The same with an archived marker of entry 2 that counts the lines of TEXT."""
        self.one(*stop, agents=own)
        self.put_in("HANDED-BACK.2", 2, text, agents)
        self.now["inbox.md"] = ("old lead stopped 2: 2026-12-22 10:10 L1 stopped; %s\n" % shown + self.text("inbox.md"), -40)
        if not stop:
            self.now["inbox.md"] = (self.text("inbox.md") + "old lead stopped 12: 2026-12-22 10:20 L1 stopped\n", -40)
        if cancelled:
            self.add("- Cancelled: HANDED-BACK.2")

    def test_the_named_folders_of_the_passage(self):
        # Wrong version: the old words, which lose something in 2a, 2b and 2c. The lines on a7: what the log says of it at the end.
        unknown, cut, no_file = "a7 unknown before and after", "a7 interrupted", ("a7: no file",)
        more = self.NEW_LOG + "\n"
        lost_line, counts = "- Settled: run stopped at hand-back, no result: a7 (stop line %d)", "- Settled: not resumed a7: its answer counts (stop line 1)"
        resumed = ["- Settling: resume a7 (stop line 1)", "- Settled: resumed a7: running (stop line 1)"]
        unread = "- Settled: not resumed a7: its state cannot be read (stop line 1)"
        older = lambda: self.beside(self.OLD_LOG, no_file, cut, own=())                                            # noqa: E731
        both = lambda text, cancelled: lambda: self.beside(text, ("a7: a7.txt",), "a7 running", "a7 running", cancelled=cancelled)    # noqa: E731
        for what, make, true, old_lead, end, a7, old in (
                ("2a", lambda: self.one(), "running", "running", "w", [], [self.INTERRUPTED]),
                ("2a, the old lead has ended", lambda: self.one(), "running", "ended", "N", [], []),
                ("2b", lambda: self.one(unknown + "; b8 running", agents=("a7: a7.txt", "b8: b8.txt"), exit_at="10:21:10"), "ended", "ended", "N", [counts], [self.NO_ANSWER]),
                ("2b, no stop line yet", lambda: self.one(exit_at="10:21:10"), "ended", "ended", "N", [], [self.NO_ANSWER]),
                ("2b, no stop line yet, a7 runs", lambda: self.one(exit_at="10:15"), "running", "ended", "x", [], [self.NO_ANSWER]),
                ("2c", both(more, True), "ended", "ended", "1", [], [self.STUCK]),
                ("2c, not cancelled", both(more, False), "ended", "ended", "1", [], [self.STUCK]),
                ("2c, the same count", both(self.NEW_LOG, True), "ended", "ended", "N", [lost_line % 2], []),
                ("3b", lambda: self.one(cut), "running", "ended", "w", [], []),
                ("3c", lambda: self.one(cut, agents=no_file), "cut", "ended", "N", resumed, []),
                ("3c, a false `unreadable`", lambda: self.one(cut, agents=no_file), "unreadable", "ended", "N", [unread], []),
                ("42c", lambda: self.one("a7 running", name="HANDED-BACK.12"), "ended", "ended", "N", [lost_line % 2], []),
                ("42c, a false `unreadable`", lambda: self.one("a7 running", name="HANDED-BACK.12"), "unreadable", "ended", "N", [], []),
                ("Fable 2b, ended before its answer", older, "cut", "ended", "N", resumed, []),
                ("Fable 2b, ended with its answer", older, "ended", "ended", "N", ["- Settled: not resumed a7: it ended with its final answer (stop line 1)"], []),
                ("Fable 2b, runs", older, "running", "ended", "N", resumed[1:], []),
                ("Fable 2b, not to be read", older, "unreadable", "ended", "2", [], [])):
            for words, lost in ((self.passage, []), (self.old_passage, old)):
                with self.subTest(what=what, words=words.__name__):
                    make()
                    self.true, self.clock, self.old_lead, self.lost = {"a7": true, "b8": "ended"}, "10:21", old_lead, []
                    self.over = []
                    name = self.markers()[0]
                    seen = self.lead(name, self.truth_for(name), words)[0]
                    self.assertEqual(self.lost, lost)
                    if words == self.passage:
                        self.assertEqual(self.over, [])
                        self.assertEqual((seen, re.findall(r"^- Settl.* a7\b.*", self.text("log.md"), re.M)), (end, a7))

    def test_a_line_that_forbids_a_write_holds_for_every_marker(self):
        # Wrong versions: the call for another marker lifts it; the call for the older marker is not made, or its line is not looked at.
        stop2 = "\n%s 2: 2026-12-22 10:12 L1 %s; a7 "
        again, failed = stop2 % ("old lead stopped", "stopped"), stop2 % ("stop failed", "running")
        wrapper, no_file = ("a7: a7.txt",), ("a7: no file",)

        def odd():
            self.beside(self.OLD_LOG, no_file, "a7 interrupted", own=())
            self.now["HANDED-BACK.11"] = self.now.pop("HANDED-BACK")

        def archived():
            self.beside(self.OLD_LOG, wrapper, "a7 running", own=())
            self.now["HANDED-BACK.12"] = self.now.pop("HANDED-BACK")

        def no_field():
            self.beside(self.OLD_LOG, no_file, "a7 interrupted", own=())
            self.now["HANDED-BACK.2"] = (re.sub("(?m)^Time.*\n", "", self.text("HANDED-BACK.2")), -50)
        for what, make, true in (
                ("a: shown interrupted, then running, ended", lambda: self.beside(self.OLD_LOG, wrapper, "a7 interrupted" + again + "running", own=()), "ended"),
                ("b: .11 is of entry 12, nothing is judged", odd, "ended"),
                ("c: the older one has a failed stop", lambda: self.beside(self.OLD_LOG, no_file, "a7 interrupted" + failed + "interrupted", own=()), "cut"),
                ("d: shown running, ended, no .exit file", lambda: self.beside(self.OLD_LOG, wrapper, "a7 running", own=()), "ended"),
                ("d, both archived", archived, "ended"),
                ("the older one has a field that is not there", no_field, "ended")):
            make()
            before, starts = dict(self.now), self.markers()
            sent = 0
            for name in starts:
                with self.subTest(what=what, start=name):
                    self.now, self.true, self.clock, self.old_lead, self.lost, self.over = dict(before), {"a7": true}, "10:21", "ended", [], []
                    out = self.ask(name, self.truth_for(name))
                    if self.kind(out) not in ("C", "S", "M", "T"):      # this call sends nobody to the main session
                        continue
                    sent += 1
                    self.assertEqual(self.lead(name, self.truth_for(name), self.passage)[0], "g")
                    self.assertEqual((self.now, self.lost, self.over), (before, [], []))
            self.assertGreater(sent, 0, what)

    def ends(self, start, tasks=None, true="ended", old_lead="ended", blind=False, agent="a7"):
        """The end of both leads from this folder; no line of any call was against a step on the way. TRUE: the state of AGENT."""
        self.true, self.clock, self.old_lead, self.lost, self.over, self.blind = {"a7": "ended", "b8": "ended", agent: true}, "10:21", old_lead, [], [], blind
        end = self.lead(start, self.truth_for(start) if tasks is None else tasks, self.passage)[0]
        self.assertEqual((self.lost, self.over), ([], []))
        return end

    def two(self, shown="a7 running", own=("a7: a7.txt",)):
        """HANDED-BACK.2, good and with no agent, beside HANDED-BACK.12, and no HANDED-BACK."""
        self.beside(self.OLD_LOG, (), "", shown, own=own)
        self.now["inbox.md"] = (self.text("inbox.md").replace("; \n", "\n"), -40)
        self.now["HANDED-BACK.12"] = self.now.pop("HANDED-BACK")

    def no_stop(self, agents=()):
        self.one(agents=agents)
        self.now["inbox.md"] = ("", -40)

    def test_a_cancel_line_counts_only_in_an_entry_of_the_log(self):
        # Wrong version: the whole log is searched, so a line above its first entry takes `.2` out, and with it the line that forbids.
        for space in ("", " "):
            for place in ("above the first entry", "in an entry"):
                with self.subTest(place=place, space=space):
                    self.no_stop()
                    self.put_in("HANDED-BACK.2", 2, self.OLD_LOG, ())
                    self.pair = "%d:%s" % (self.NEW_LOG.count("\n"), sha(self.NEW_LOG))
                    line, log = space + "- Cancelled: HANDED-BACK.2" + space, self.NEW_LOG
                    if place == "in an entry":
                        self.now["log.md"] = (log + line + "\n", -100)
                    else:
                        self.now["log.md"] = (line + "\n\n" + log, -100)
                        self.pair = "%d:%s" % (log.count("\n") + 2, sha(line + "\n\n" + log))
                        for name, text in (("HANDED-BACK", log), ("HANDED-BACK.2", self.OLD_LOG)):
                            self.put_in(name, 12 if text == log else 2, line + "\n\n" + text, ())
                    before = dict(self.now)
                    self.assertEqual(self.kind(self.ask("HANDED-BACK.2", {})), "S")
                    self.assertEqual(self.kind(self.ask("HANDED-BACK", {})), "S")
                    self.assertEqual(self.ends("HANDED-BACK"), "N" if place == "in an entry" else "g")
                    self.assertEqual(self.now == before, place != "in an entry")

    def test_the_gate_stands_before_each_step_of_the_next_lead_too(self):
        # Wrong version: only the steps of the main session are held against the calls. After the stop line `.2` prints M for `.12`.
        for start in ("HANDED-BACK.2", "HANDED-BACK.12"):
            with self.subTest(start=start):
                self.two()
                self.assertEqual(self.kind(self.ask("HANDED-BACK.2", {})), "N")
                self.assertEqual(self.kind(self.ask("HANDED-BACK.12", {"a7": "ended"})), "C")
                log, stops = self.text("log.md"), self.text("inbox.md").count("\n")
                self.assertEqual(self.ends("HANDED-BACK.12"), "g")
                self.assertEqual((self.text("log.md"), self.text("inbox.md").count("\n")), (log, stops + 1))
                self.assertEqual(self.kind(self.ask("HANDED-BACK.2", {})), "M")
                self.assertEqual(self.kind(self.ask("HANDED-BACK.12", {"a7": "ended"})), "STEPS")

    def test_the_owner_can_have_the_older_marker_cancelled(self):
        # docs/hand-back.md: what is left where the older marker's call names an open line of the newest, and no HANDED-BACK is there.
        self.two("a7 interrupted")
        before = dict(self.now)
        for start in self.markers():
            self.assertEqual((self.ends(start), self.now), ("g", before))
            self.assertEqual({m for _, m, _ in self.why}, {"HANDED-BACK.2"})
        # the one write that the gate does not hold: the page says so, and nothing but M of the older marker is against it
        self.assertIn("the owner can have it cancelled in `log.md`: that line is written on the owner's word, not held by the gate.", self.PAGE)
        self.barred("the cancel line of the owner")
        self.assertEqual({(step, m, self.kind(line)) for step, m, _, line in self.over}, {("the cancel line of the owner", "HANDED-BACK.2", "M")})
        self.add("- Cancelled: HANDED-BACK.2")
        self.assertEqual(self.ends("HANDED-BACK.12"), "N")
        self.assertIn("\n- Settled: run stopped at hand-back, no result: a7 (stop line 1)\n", self.text("log.md"))

    def test_a_line_that_only_the_call_without_states_prints_forbids(self):
        # Wrong version: the newest is called with the states only. Its line C stands above the one that forbids, M or T.
        for what, archived, blind, kind in (("M", False, False, "M"), ("M, both archived", True, False, "M"), ("T, the look fails", False, True, "T")):
            with self.subTest(what=what):
                self.beside(self.OLD_LOG, ("a7: a7.txt",), "a7 interrupted", "a7 running")
                if kind == "T":
                    self.one("a7 running")
                name = "HANDED-BACK" + ".12" * archived
                self.now[name] = self.now.pop("HANDED-BACK")
                before, self.blind = dict(self.now), blind
                self.assertEqual([self.kind(self.ask(name, tasks)) for tasks in ({}, {"a7": "ended"})], [kind, "C"])
                self.assertEqual((self.ends(name, blind=blind), self.now), ("g", before))
                self.assertEqual({(k, told) for k, _, told in self.why}, {(kind, False)})

    def test_a_call_with_exit_2_permits_no_step(self):
        # Wrong version: only the line `nothing was judged` counts. A failed `ps` leaves the answers there and prints none.
        self.no_stop()
        self.now["HANDED-BACK"] = (self.text("HANDED-BACK").replace("agents: none", "agents: none\nprocesses:\n- pid 7: x | none").replace(
            "\nprocesses: none", ""), -50)
        self.add("- Done: late")
        before = dict(self.now)
        for state, end in (("unreadable", "g"), ("ended", "N")):
            with self.subTest(ps=state):
                self.pids["7"], self.now = (state, None), dict(before)
                self.known.clear()
                out = self.ask("HANDED-BACK", {})
                self.assertEqual((self.kind(out), self.codes[self.key] == 2, NOT_JUDGED in out), ("S", state == "unreadable", False))
                self.assertEqual(self.ends("HANDED-BACK"), end)
                self.assertEqual(self.now == before, end == "g")
        # the same for a usage error, which prints no line `left to do`, and for a call that judged nothing
        self.now = dict(before)
        self.assertEqual(self.gate("3"), [])
        self.pair = "1:x"
        self.assertEqual({kind for kind, _, _ in self.gate("3")}, {"X"})
        self.assertEqual(added(self.ask("HANDED-BACK", {}))[1], [])

    def test_the_call_that_case_3_asks_for_permits_no_step_with_exit_2(self):
        # Wrong version: the exit status of `check --lead-state ended` is thrown away. The calls before it could read all.
        real = self.ask
        for what in ("ps fails, the answers are there", "log.md cannot be read, nothing is judged"):
            def ask(name, tasks, *more, what=what):
                if not more:
                    return real(name, tasks)
                self.sync()
                self.pids["7"] = ("unreadable" if what[0] == "p" else "ended", None)
                self.log.chmod(0o644 if what[0] == "p" else 0)
                try:
                    with mock.patch.dict(globals(), order_of_y5=lambda *_: None):       # it reads the same log.md
                        return real(name, tasks, *more)
                finally:
                    self.pids["7"] = ("ended", None)
                    self.log.chmod(0o644)
            with self.subTest(what=what), mock.patch.object(self, "ask", ask):
                self.known.clear()
                self.pids["7"] = ("ended", None)
                self.no_stop()
                self.now["HANDED-BACK"] = (self.text("HANDED-BACK").replace("processes: none", "processes:\n- pid 7: x | none"), -50)
                self.add("- Done: late")
                before = dict(self.now)
                self.assertEqual(self.gate("3"), [])
                out = self.ask("HANDED-BACK", {}, "--lead-state", "ended")
                self.assertEqual((self.codes[self.key], NOT_JUDGED in out), (2, what[0] == "l"))
                self.assertEqual((self.ends("HANDED-BACK"), self.now), ("g", before))

    def test_the_gate_stands_before_the_result_of_the_rename_too(self):
        # Wrong version: the rename and its Result are one step. a7 ends without an `.exit` file between the two.
        class Ends(dict):
            def __setitem__(folder, name, value):
                super().__setitem__(name, value)
                if name == "HANDED-BACK.12":
                    self.true["a7"] = "ended"
        result = "- Result: pass - renamed"
        for ends in (False, True):
            with self.subTest(a7_ends=ends):
                self.one("a7 running")
                self.now = Ends(self.now) if ends else self.now
                self.assertEqual(self.ends("HANDED-BACK", true="running"), "g" if ends else "N")
                self.assertEqual((self.markers(), result in self.text("log.md")), (["HANDED-BACK.12"], not ends))
        self.assertEqual({(k, m) for k, m, _ in self.why}, {("C", "HANDED-BACK.12")})
        # what is left: C has its own step, and after it no call says that the Result is missing
        self.assertEqual((self.ends("HANDED-BACK.12"), result in self.text("log.md")), ("N", False))

    def test_a_stop_line_waits_for_no_taken_name_while_the_latest_is_no_success(self):
        # Wrong versions: only the first success counts; a third try after two failures; the retry goes before each prohibition;
        # only `stop failed` is no success (`o`: a `stopped` line that leaves out a7).
        def tries(stops):
            return "".join(("old lead stopped 12: 2026-12-22 10:%d L1 stopped\n" if stop in "so" else "stop failed 12: 2026-12-22 10:%d L1 running\n") % k
                           for k, stop in enumerate(stops, 12))

        def absent():
            self.no_stop()
            self.add("- Cancelled: HANDED-BACK.12")

        def no_stop_2():
            self.no_stop()
            self.put_in("HANDED-BACK.2", 2, self.OLD_LOG, ())
        for what, make, stops, end, new in (
                ("a failure alone", absent, "f", "4", 1), ("a success, then a failure", absent, "sf", "4", 1),
                ("a failure, then a success", absent, "fs", "4", 0), ("two failures", absent, "ff", "3", 0),
                ("two failures after a success", absent, "sff", "3", 0), ("two failures, a success between", absent, "fsf", "4", 1),
                ("two `stopped` lines that leave out a7", lambda: self.no_stop(("a7: a7.txt",)), "oo", "3", 0),
                ("a success, then a failure, and `.2` has no stop line", no_stop_2, "sf", "g", 0),
                ("a success, then a failure, and `.2` prints M", lambda: self.two("a7 interrupted"), "f", "g", 0)):
            for old_lead in ("ended", "running"):
                with self.subTest(what=what, old_lead=old_lead):
                    make()
                    self.now["inbox.md"] = (self.text("inbox.md") + tries(stops), -40)
                    before, name, self.true = dict(self.now), self.newest(), {"a7": "ended"}
                    self.assertEqual(self.kind(self.ask(name, self.truth_for(name))), "S" if stops[-1] in "fo" else "T")
                    self.assertEqual(self.ends(name, old_lead=old_lead), end)
                    if end == "g":
                        self.assertEqual({(k, m) for k, m, _ in self.why}, {("M" if "prints M" in what else "S", "HANDED-BACK.2")})
                    self.assertEqual(self.text("inbox.md").count("\n") - before["inbox.md"][0].count("\n"), new)
                    self.assertEqual({k: v for k, v in self.now.items() if k != "inbox.md"}, {k: v for k, v in before.items() if k != "inbox.md"})
                    if new:
                        self.assertEqual(self.kind(self.ask(name, {})), "T")

    def test_a_stop_line_goes_before_a_taken_name(self):
        # The old lead may still run, so the line S stands above T. After T nothing is permitted. The folders of the walk that end so.
        def older(agents, shown, own, files=(), log=()):
            def make():
                self.beside(self.OLD_LOG, agents, shown, own=own)
                self.now["inbox.md"] = ("old lead stopped 2: 2026-12-22 10:10 L1 stopped%s\n" % (shown and "; " + shown), -40)
                self.now.update(files)
                for line in log:
                    self.add(line)
            return make

        def alone(files=()):
            def make():
                self.no_stop(a7)
                self.now.update(files)
            return make

        def absent():
            self.no_stop()
            self.add("- Cancelled: HANDED-BACK.12")
        def files(clock, code=None):
            return {"a7.txt": ("an answer\n", clock), **({"a7.txt.exit": (code + "\n", clock)} if code else {})}
        a7, b8, both, cut = ("a7: a7.txt",), ("b8: b8.txt",), ("a7: a7.txt", "b8: b8.txt"), "- Cancelled: HANDED-BACK.2"
        no_file, resumed = ("a7: no file", "b8: b8.txt"), "- Settled: resumed a7: running (stop line 1)"
        # The end in four states: a7 (b8 where the marker lists only that one) ended or running, each with the old lead ended, then running. `4`: one stop line, then T, the owner.
        rows = [("the log cancels a .12 that is not there", False, "4444", absent)] + [("the look fails: " + what, True, ends, make) for what, ends, make in (
            ("no other marker", "444w", alone()), ("no other marker, an answer", "44xw", alone(files("10:15", "0"))),
            ("no other marker, a later .exit", "44xw", alone(files("10:21:10", "0"))),
            ("the older one has no agent, cancelled", "44xx", older((), "", a7, files("10:00", "124"), (cut, resumed))),
            ("the older one has no agent", "44xw", older((), "", both, files("10:21:10", "0"))),
            ("a7 and b8 in the older one", "44gg", older(both, "a7 unknown before and after; b8 interrupted", a7, files("10:00", "124"), (resumed,))),
            ("b8 in both, cancelled", "4444", older(b8, "b8 interrupted", b8, files("10:00", "0"), (cut, resumed))),
            ("a7 and b8 in both", "44gg", older(both, "a7 unknown before and after; b8 unknown before and after", both, files("10:00", "0"))),
            ("a7 in both, cancelled", "44xx", older(a7, "a7 finished before the stop", a7, files("10:00", "124"), (cut, resumed))),
            ("no file a7 and b8 in both, cancelled", "4444", older(no_file, "a7 running; b8 interrupted", no_file, (), (cut,))),
            ("a7 in the older one, cancelled", "4444", older(a7, "a7 interrupted", b8, files("10:00"), (cut,))))]
        self.assertEqual(len(rows), 12)
        for what, blind, ends, make in rows:
            for (true, old_lead), end in zip(itertools.product(("ended", "running"), repeat=2), ends, strict=True):
                with self.subTest(what=what, true=true, old_lead=old_lead):
                    make()
                    agent = (self.listed("HANDED-BACK") or ["a7"])[0]
                    self.blind, self.true, log, stops = blind, {"a7": "ended", "b8": "ended", agent: true}, self.text("log.md"), self.text("inbox.md")
                    self.assertEqual(self.kind(self.ask("HANDED-BACK", self.truth_for("HANDED-BACK"))), "S")
                    self.assertEqual(self.ends("HANDED-BACK", true=true, old_lead=old_lead, blind=blind, agent=agent), end)
                    wrote = self.text("inbox.md")[len(stops):]
                    self.assertEqual((self.text("log.md"), wrote.count("\n")), (log, int(end == "4")))
                    if wrote:
                        self.assertIn("T", [self.kind(self.ask("HANDED-BACK", tasks)) for tasks in ({}, self.truth_for("HANDED-BACK"))])
                        self.assertNotEqual(self.passage("T", self.ask("HANDED-BACK", {}), "HANDED-BACK", set())[0], "stop line")

    def test_a_look_that_fails_ends_at_the_owner(self):
        # Wrong version: the line has no step of its own, so the last case writes one more stop line though the line says to write nothing.
        for agents, stop in (((), ()), (("a7: a7.txt",), ("a7 running",))):
            self.one(*stop, agents=agents)
            if not stop:
                self.now["inbox.md"] = ("old lead stopped 12: 2026-12-22 10:20 L1 stopped\n", -40)
            for corrected in (False, True):
                with self.subTest(agents=agents, corrected=corrected):
                    if corrected:
                        self.add("- Correction: written after hand-back 12, writer not known")
                    before = dict(self.now)
                    self.true, self.clock, self.old_lead, self.lost, self.over, self.blind = {"a7": "running"}, "10:21", "ended", [], [], True
                    self.assertEqual(self.kind(self.ask("HANDED-BACK", self.truth_for("HANDED-BACK"))), "T")
                    self.assertEqual(self.lead("HANDED-BACK", {}, self.passage)[0], "4")
                    self.assertEqual((self.now, self.lost, self.over), (before, [], []))

    def test_two_markers_of_one_number_end_at_the_owner(self):
        # Wrong version: the newest of the two permits a line in the log before case 1 is looked at.
        one, two = "HANDED-BACK.12", "HANDED-BACK.012"
        for shown, sent in (("finished before the stop", (one,)), ("unknown before and after", (one, two))):
            for start, pick in itertools.product((one, two), repeat=2):
                with self.subTest(shown=shown, start=start, newest=pick), mock.patch.object(self, "newest", lambda: pick):
                    self.one("a7 " + shown, name=two)
                    self.put_in(one, 12, self.NEW_LOG, ())
                    before = dict(self.now)
                    self.true, self.clock, self.old_lead, self.lost, self.over = {"a7": "ended"}, "10:21", "ended", [], []
                    out = self.ask(start, self.truth_for(start))
                    self.assertEqual(bool(self.points(out)), start in sent)
                    self.assertEqual(self.passage(self.kind(out), out, start, set()), ("owner", "1"))
                    if start in sent:
                        self.assertEqual(self.lead(start, self.truth_for(start), self.passage)[0], "1")
                    self.assertEqual((self.now, self.lost, self.over), (before, [], []))

    def test_two_open_lines_are_one_step(self):
        # Wrong version: the true line on a7 is written though the line on b8 ends at the owner, who is to find the files as they are.
        for ids in ("a7 b8", "b8 a7"):
            for b8, end in (("unreadable", "2"), ("cut", "N")):
                with self.subTest(ids=ids, b8=b8):
                    self.beside(self.OLD_LOG, ["%s: no file" % i for i in ids.split()], "; ".join("%s interrupted" % i for i in ids.split()), own=())
                    self.true, self.clock, self.old_lead, self.lost, self.over = {"a7": "cut", "b8": b8}, "10:21", "ended", [], []
                    before = dict(self.now)
                    self.assertEqual(self.lead("HANDED-BACK", {}, self.passage)[0], end)
                    self.assertEqual(self.now == before, end == "2")

    def test_a_line_for_a_cancelled_marker_holds_nothing(self):
        # Wrong version: the cancelled ones are called too, so a lead that was not stopped and handed back anew sends each case to the owner.
        failed = "a7 running\nstop failed 2: 2026-12-22 10:12 L1 running; a7 running"
        for what, stop, starts in (("the newest is good", (), ("HANDED-BACK.2",)), ("the newest needs a stop line", ("a7 running",), ("HANDED-BACK", "HANDED-BACK.2"))):
            for name in starts:
                with self.subTest(what=what, start=name):
                    self.beside(self.OLD_LOG, ("a7: a7.txt",), failed, *stop, own=("a7: a7.txt",) if stop else (), cancelled=True)
                    self.true, self.clock, self.old_lead, self.lost, self.over = {"a7": "ended"}, "10:21", "ended", [], []
                    self.assertEqual(self.kind(self.ask("HANDED-BACK.2", {"a7": "ended"})), "S")
                    self.assertEqual(self.lead(name, self.truth_for(name), self.passage)[0], "N")
                    self.assertEqual((self.lost, self.over), ([], []))

    def test_no_state_of_a_no_file_agent_goes_against_a_line(self):
        # docs/hand-back.md, case 2 of the printed lines says so.
        states = sorted(set(lead_handover.STOP_STATES.values()))
        self.assertLessEqual({"running", "interrupted", "finished before the stop", "unknown before and after"}, set(states))
        for shown in [(a,) for a in states] + list(itertools.product(states, repeat=2)):
            for given in ("running", "ended", "unreadable"):
                with self.subTest(shown=shown, given=given):
                    self.one(*("a7 " + state for state in shown), agents=("a7: no file",))
                    out = self.ask("HANDED-BACK", {"a7": given})
                    self.assertIn("stop line %d of marker 12 is a success" % len(shown), out)       # each line is read
                    self.assertNotEqual(self.kind(out), "C")
                    self.assertNotIn("goes against", out)

    def test_a_false_unreadable_loses_a_later_answer(self):
        # 3b: a7 runs, is shown interrupted and is given as unreadable; its good answer of 10:30 does not count. The docs say so.
        line = "- Settled: run stopped at hand-back, no result: a7 (stop line 1)\n"
        for state, end, wrote in (("running", "w", False), ("unreadable", "N", True)):
            self.one("a7 interrupted")
            self.true = {"a7": state}
            self.assertEqual(self.lead("HANDED-BACK", {"a7": state}, self.passage)[0], end)
            self.assertEqual(line in self.text("log.md"), wrote)
        self.now.update({"a7.txt": ("an answer\n", "10:30"), "a7.txt.exit": ("0\n", "10:30")})
        self.assertEqual(self.counted(), set())

    def test_every_chain_ends_and_no_order_differs_from_the_informed_one(self):
        seen, lead, main = set(), "", ""
        for number, self.case in enumerate(self.cases()):
            seen.update(itertools.combinations(sorted((k, str(v)) for k, v in self.case.items()), 2))
            with self.subTest(number=number, case=self.case):
                name = self.build(self.case)
                full = self.truth_for(name)
                tasks = {"none": {}, "true": full, "a7 unreadable": {a: "unreadable" if a == "a7" else s for a, s in full.items()},
                         "only b8": {a: s for a, s in full.items() if a == "b8"}}[self.case["given"]]
                ends = ["?", "?"]
                end, name, tasks = self.lead(name, tasks)
                ends[0] = end
                ends[1] = self.lead(name, tasks, self.passage)[0] if end in "CSMT" else "."
                self.assertEqual((self.lost, self.over), ([], []))
            lead, main = lead + ends[0], main + ends[1]
        # the folders have no failed stop: the older marker's call names an open line of the newest, so also the stop line waits for the owner
        self.beside(self.OLD_LOG, (), "", "a7 interrupted\nstop failed 12: 2026-12-22 10:20 L1 running; a7 interrupted")
        self.now["inbox.md"] = (self.text("inbox.md").replace("stopped; \n", "stopped\n"), -40)
        self.now["HANDED-BACK.12"] = self.now.pop("HANDED-BACK")
        self.true, self.clock, self.old_lead, self.lost, self.over = {"a7": "ended"}, "10:21", "ended", [], []
        self.assertEqual((self.lead("HANDED-BACK.2", {}, self.passage)[0], self.lost, self.over), ("g", [], []))
        pairs = {((a, str(x)), (b, str(y))) for (a, xs), (b, ys) in itertools.combinations(sorted(self.DIMENSIONS.items()), 2) for x in xs for y in ys}
        self.assertEqual(pairs - seen, set())
        self.assertGreater(self.limit, 0)
        # each place of the tool that names the page has printed a line, so each has its one step above
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        uses = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == "TELL" and isinstance(n.ctx, ast.Load)]
        prints = [(n.lineno, n.end_lineno) for n in ast.walk(tree) if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod)
                  and any(isinstance(k, ast.Name) and k.id == "TELL" for k in ast.walk(n.right))]
        self.assertEqual(len(prints), len(uses))
        self.assertEqual([p for p in prints if not any(p[0] <= line <= p[1] for line in self.from_use.values())], [])
        self.assertEqual((self.count_of, self.met), (self.HELD, self.MET))
        for who, ends, want in (("lead", lead, self.LEAD), ("main", main, self.MAIN)):
            self.assertEqual([(k, a, b) for k, (a, b) in enumerate(itertools.zip_longest(ends, want)) if a != b][:5], [], who)

    # -- the next lead takes over, as kit/skills/handover.md, step 2, and docs/hand-back.md say it. The rules are read from the text, so a
    # text with a wrong sentence gives a model that does the wrong thing, and an assertion at a write, a rename or a start fails.
    STEP_2, = re.findall(r"(?m)^2\. When the marker or `next\.md` names .*$", (ROOT / "kit" / "skills" / "handover.md").read_text(encoding="utf-8"))
    WHOLE_PAGE = " ".join((ROOT / "docs" / "hand-back.md").read_text(encoding="utf-8").split())
    BESIDE = "call check without --marker first"
    POINTS = {"write": "before its first write", "rename": "before the rename", "start": "before its first start"}

    def looks(self, step2):
        """What the sentence of step 2 on the other markers asks for: (the points, with the states, the cancelled ones too, what does not count)."""
        found = re.search(r" Else, ([^`]*)it calls `<tool> check --marker HANDED-BACK\.<n>` for each other marker([^,]*),(.*?)\. If such a call (.*?), "
                          r"it does not do that step and tells the main session\.", step2)
        if not found:
            return set(), True, False, []
        when, which, how, forbids = found.groups()
        self.assertIn("ends with exit 2, or prints a line that begins with `left to do` and says to write or rename nothing", forbids)
        return ({point for point, words in self.POINTS.items() if words in when}, "with `--task` for each agent listed there, read just then" in how,
                "that `log.md` does not cancel" not in which, re.findall("`([^`]*)`", forbids.partition(", other than ")[2]))

    def against(self, name, told=True, cancelled=False, ignored=(BESIDE,)):
        """(marker, line) for each line that forbids a write or a rename in the call for each other marker HANDED-BACK.<n>."""
        return [(m, line) for m in self.markers() if m not in (name, "HANDED-BACK") and (cancelled or not cancels(m, self.text("log.md")))
                for line in self.forbids(m, self.truth_for(m) if told else {}) if not any(words in line for words in ignored)]

    def obligations(self):
        """(marker, agent, stop line) of each open line on an agent, in the calls with the states for all markers that are not cancelled."""
        return {found for m in self.markers() if m == "HANDED-BACK" or not cancels(m, self.text("log.md")) for found in re.findall(
            r"^  (HANDED-BACK\S*): agent (\w+): `[^`]*` in stop line (\d+), not settled", self.ask(m, self.truth_for(m)), re.M)}

    def correction(self, name):
        """The head of the correction entry, for the marker of the call."""
        return self.correction_of(max(self.numbers(name)))

    def correction_of(self, number):
        return "- Correction: written after hand-back %d, writer not known" % number

    def stands(self, point, name, *lines):
        """Before every write, rename, Result and start of the model; it asks the tool itself, not what the model looked at. LINES: the entry."""
        self.assertEqual(self.against(name) + [(name, line) for line in self.forbids(name, self.truth_for(name))], [], "forbidden at the " + point)
        alone = [line for _, when, line in self.to_do(self.ask(name, self.truth_for(name))) if when.startswith("in an entry with no other field")]
        if alone:
            self.assertEqual((point, len(lines), lines[0] in alone), ("write", 1, True), "check orders another line first, alone in its entry")
        if point == "start":
            self.named("start")
            self.assertEqual(self.obligations(), set(), "open at the start")
            entries = [text.split("\n") for text in self.text("log.md").split("\n## ")]
            for line, number in self.late_files:
                head = "- Correction: written after hand-back %d, writer not known" % number
                self.assertTrue(any(line in e and head in e for e in entries), "a late file is lost at the start")

    def done(self, point):
        self.trail.append(point)
        self.events.pop(point, lambda: None)()

    def keep(self, name, page, write=False):
        """The late files that the call for NAME prints while its latest stop line is missing or no success, and each one before a cancel line (WRITE): what the log
        must hold in the end, and what the main session copies into its notes, each with the number of the hand-back."""
        out = self.ask(name, self.truth_for(name))
        low = self.kind(out) == "S"
        if not low and not write:
            return
        found = [(line, max(self.numbers(name))) for line in dict.fromkeys(line for _, _, line in self.to_do(out) if line.startswith("- Late file: "))]
        self.late_files += [x for x in found if x not in self.late_files]
        while_ = re.search(r"When a call prints a `- Late file` line while the latest stop line (.*?), copy it word for word into your own notes, beside the saved pair, "
                           r"with the number of the hand-back\.", page)
        now = "is missing" if ": no stop line of this marker" in out else "is `stop failed`" if ": stop line " in out and "is `stop failed`" in out else "leaves something out"
        if while_ and (" and keep each `- Late file` line that these calls print, as said below." in page if write else now in while_[1] or now != "is missing" and "is no success" in while_[1]):
            self.notes += [x for x in found if x not in self.notes]

    def handed(self, name, numbered):
        """The notes as the next lead gets them; with no number it takes a late line for one of its own hand-back."""
        return [(line, number if numbered else max(self.numbers(name))) for line, number in self.notes]

    def take_over(self, name, true, step2=None, page=None, events=None, stop_again=None, main=False, decided=False):
        """(the end, where it stands): "start", or "look" at the point where another marker forbids it, or the letter of the line that sends the
        lead to the main session. EVENTS: what happens behind the first step of a kind. STOP_AGAIN: how the main session then stops the old lead.
        MAIN: the main session acts, so its gate stands before each write. DECIDED: it goes on after a decision of the owner, with its notes."""
        points, told, cancelled, ignored = self.looks(step2 or self.STEP_2)
        page = page or self.WHOLE_PAGE
        gives = " Give it to the next lead" in page and " in your message after the success line, or with its brief if it starts later." in page
        writes = ("the next lead writes the late line below a `- Correction:` line for that hand-back, in the entry that `check` asks for, or in one more where it "
                  "asks for none, and before any start.") in page
        numbered = " Give it to the next lead, with that number," in page
        over = "Keep it there until you see it in `log.md`, also when the owner decides on a marker in between." in page
        alone_first = "A line that `check` orders alone in an entry goes first." in page
        # the gate is for the main session: a lead that follows step 2 alone writes the Result of a rename that is done
        main = main or bool(stop_again)
        result_alone = main and "A rename and its Result are two steps." in page
        self.true, self.trail, self.events, self.late_files, self.seen = {"a7": "ended", "b8": "ended", **true}, [], dict(events or {}), self.late_files if decided else [], []
        self.notes = self.notes if decided and over else []
        given = self.handed(name, numbered) if gives and writes else []        # what the next lead has from the main session
        self.old_lead, self.clock, self.lost = "ended", "10:40", []
        for _ in range(24):
            out = self.ask(name, self.truth_for(name))
            kind, lines = self.kind(out), self.to_do(out)
            late_now = [line for _, _, line in lines if line.startswith("- Late file: ")]
            self.late_files += [x for x in ((line, max(self.numbers(name))) for line in late_now) if x not in self.late_files]
            if kind == "L1":
                name = "HANDED-BACK"
                continue
            if kind == "S" and stop_again:
                held = self.before(page, self.CASE_1)
                if held:
                    return held, self.trail[-1:]
                self.assertEqual(self.at_write("3"), set(), "forbidden at the stop line")
                stop_again()
                given = self.handed(name, numbered) if gives and writes else []
                continue
            if kind not in ("STEPS", "ENTRY", "RENAME", "N"):
                return kind, self.trail[-1:]
            given = [(line, number) for line, number in given if not any(
                line in entry and self.correction_of(number) in entry for entry in (text.split("\n") for text in self.text("log.md").split("\n## ")))]
            point = {"RENAME": "rename", "N": "start"}.get(kind, "write")
            if given and point == "start":
                point = "write"
            if point in points and (point != "write" or "write" not in self.trail):
                self.seen = self.against(name, told, cancelled, ignored)
                if self.seen:
                    return "look", point
            if kind == "RENAME":
                new = re.search(r"rename HANDED-BACK to (\S+)", out)[1]
                self.assertNotIn(new, self.now)
                self.stands("rename", name)
                self.now[new], name = self.now.pop("HANDED-BACK"), new
                self.done("rename")
                if result_alone:
                    self.seen = self.against(name) + [(name, line) for line in self.forbids(name, self.truth_for(name))]
                    if self.seen:
                        return "look", "result"
                if main:
                    self.stands("result", name)
                self.add("- Result: pass - renamed | new files: as listed (intent 12)")
                self.done("result")
                continue
            if point == "start":
                self.new_next(page, "start")
                self.stands("start", name)
                self.done("start")
                return "start", name
            line = next((line for m, when, line in lines if self.fits(when, line)), None) if kind == "STEPS" else None
            rest = list(dict.fromkeys(line for m, when, line in lines if when.startswith(self.CORRECT)))
            number = None
            if line and (alone_first or not given):
                now = [line]
            else:
                own = max(self.numbers(name))       # an entry holds the late lines of one hand-back: that of the call first
                number = own if rest or not given or any(n == own for _, n in given) else given[0][1]
                head = [self.correction(name) if number == own else self.correction_of(number)] * bool(given or not rest)
                now = list(dict.fromkeys(head + rest + [line for line, n in given if n == number]))      # `check` can print a head for an older marker too
            self.assertTrue(line or rest or given or kind == "ENTRY", out)
            self.stands("write", name, *now)
            self.add(*now)
            given = [x for x in given if x[0] not in now or x[1] != number]
            self.done("write")
        self.fail("no end\n" + out)

    def hand_backs(self, *markers, log=(), corrected=True, settled=(), first=()):
        """MARKERS: (name, entry number, agents, the time and the agents of its stop line, or None). CORRECTED: each older one has its entry,
        with the lines SETTLED. FIRST: more lines of the first entry."""
        self.late_files, self.notes, self.leads, self.steps, self.answer = [], [], {}, [], {}
        text, stops, last = "# Log: f\n\n## 1 - 2026-12-22 10:00\n\n- Done: x\n" + "".join(line + "\n" for line in first), [], len(markers) - 1
        self.now = {"log.md": (text, 0), "next.md": (NEXT, -100)}
        for k, (name, number, agents, stop) in enumerate(markers):
            text += "\n## %d - 2026-12-22 10:05\n\n%s\n" % (number, HAND_BACK)
            self.now[name] = (self.mark_text(number=number, count=text.count("\n"), digest=sha(text),
                                             agents=["agents:"] + ["- agent " + a for a in agents] if agents else ["agents: none"]), -90 + 10 * k)
            self.pair = "%d:%s" % (text.count("\n"), sha(text))
            stops += ["old lead stopped %d: 2026-12-22 %s\n" % (number, stop)] if stop else []
            text += "\n" + fix(number + 1, *settled, marker=number) if k < last and corrected else ""
        self.now["log.md"], self.now["inbox.md"] = (text, 0), ("".join(stops), -5)
        for line in log:
            self.add(line)

    A7, B8, CUT_LINE = ("a7: a7.txt",), ("b8: b8.txt",), "- Settled: run stopped at hand-back, no result: a7 (stop line 1)"

    def fa2(self):
        """An agent that only the older marker lists; its stop line shows it running."""
        self.hand_backs(("HANDED-BACK.12", 12, self.A7, "10:20 L1 stopped; a7 running"), ("HANDED-BACK", 14, (), "10:30 L1 stopped"))

    def two_higher(self):
        self.hand_backs(("HANDED-BACK", 2, (), "10:10 L1 stopped"), ("HANDED-BACK.12", 12, self.A7, "10:20 L1 stopped; a7 running"),
                        ("HANDED-BACK.14", 14, self.B8, "10:30 L1 stopped; b8 running"), corrected=False)

    def as1(self):
        self.hand_backs(("HANDED-BACK", 2, self.A7, "10:10 L1 stopped; a7 running"), ("HANDED-BACK.12", 12, self.A7, "10:20 L1 stopped; a7 running"))
        self.now.update({"a7.txt": ("x\n", "10:15"), "a7.txt.exit": ("0\n", "10:15")})

    def carry(self):
        """Both hand-backs list a7; the later one shows it cut off, and that is settled."""
        self.hand_backs(("HANDED-BACK.12", 12, self.A7, "10:20 L1 stopped; a7 running"), ("HANDED-BACK", 14, self.A7, "10:30 L1 stopped; a7 interrupted"),
                        log=[self.CUT_LINE])

    def row_33(self):
        self.hand_backs(("HANDED-BACK.2", 2, (), None), ("HANDED-BACK", 12, (), "10:20 L1 stopped"))
        self.now["new.txt"] = ("x\n", -1)

    def ends_now(self, agent="a7"):
        return lambda: self.true.update({agent: "ended"})

    def test_the_next_lead_looks_at_each_older_marker_at_three_points(self):
        for what, make, start, true, events, end, where, kinds in (
                ("FA2e: a7 of .12 has ended with no .exit file", self.fa2, "HANDED-BACK", {}, {}, "look", "write", {"C"}),
                ("FA2: a7 still runs, no line names it", self.fa2, "HANDED-BACK", {"a7": "running"}, {}, "start", "HANDED-BACK.14", set()),
                ("FA2, a7 ends between the first write and the rename", self.fa2, "HANDED-BACK", {"a7": "running"}, {"write": self.ends_now()}, "look", "rename", {"C"}),
                ("FA2, a7 ends between the rename and its Result", self.fa2, "HANDED-BACK", {"a7": "running"}, {"rename": self.ends_now()}, "look", "start", {"C"}),
                ("FA2, a7 ends between the Result and the first start", self.fa2, "HANDED-BACK", {"a7": "running"}, {"result": self.ends_now()}, "look", "start", {"C"}),
                ("AS1: .exit 0 between the two stop lines", self.as1, "HANDED-BACK", {}, {}, "look", "rename", {"C"}),
                ("2H, b8 runs and a7 has ended", self.two_higher, "HANDED-BACK", {"b8": "running"}, {}, "look", "write", {"C"}),
                ("2H, b8 has ended and a7 runs", self.two_higher, "HANDED-BACK", {"a7": "running"}, {}, "look", "write", {"C"}),
                ("2H, both run", self.two_higher, "HANDED-BACK", {"a7": "running", "b8": "running"}, {}, "start", "HANDED-BACK.2", set()),
                ("CARRY: settled for 14, not for .12", self.carry, "HANDED-BACK", {}, {}, "look", "write", {"C"}),
                ("row 33: .2 has no stop line", self.row_33, "HANDED-BACK", {}, {}, "look", "write", {"S"})):
            with self.subTest(what=what):
                make()
                before = dict(self.now)
                self.assertEqual(self.take_over(start, true, events=events), (end, where))
                self.assertEqual({self.kind(line) for _, line in self.seen}, kinds)
                if end == "look" and not events:
                    self.assertEqual(self.now, before)
                if "rename" in events:      # step 2 alone: the Result, a true line on a rename that is done, is written; the look before the start stops the lead
                    self.assertEqual((self.markers(), self.trail, "- Result: pass - renamed" in self.text("log.md")),
                                     (["HANDED-BACK.12", "HANDED-BACK.14"], ["write", "rename", "result"], True))
                if (what[:4], end) == ("FA2:", "start"):
                    self.assertEqual([m for m in self.markers() if re.search(r"^(?!Marker).*\ba7\b", self.ask(m, self.truth_for(m)), re.M)], [])

    def test_the_gate_of_the_main_session_holds_the_result_of_the_rename(self):
        self.fa2()
        self.assertEqual(self.take_over("HANDED-BACK", {"a7": "running"}, events={"rename": self.ends_now()}, main=True), ("look", "result"))
        self.assertEqual((self.markers(), self.trail, "- Result: pass - renamed" in self.text("log.md")), (["HANDED-BACK.12", "HANDED-BACK.14"], ["write", "rename"], False))

    def test_a_marker_that_the_log_cancels_is_not_looked_at(self):
        for cancelled, end in ((True, ("start", "HANDED-BACK.14")), (False, ("look", "write"))):
            self.fa2()
            if cancelled:
                self.add("- Cancelled: HANDED-BACK.12")
            self.assertEqual(self.take_over("HANDED-BACK", {}), end)

    def test_an_exit_2_for_an_older_marker_holds_the_step(self):
        real = self.forbids
        for failed in (False, True):        # the look at `.12` cannot be made
            self.fa2()
            with mock.patch.object(self, "forbids", lambda name, tasks, *more, failed=failed: ["exit 2"] if failed and name == "HANDED-BACK.12" else real(name, tasks, *more)):
                self.assertEqual(self.take_over("HANDED-BACK", {"a7": "running"})[0], "look" if failed else "start")

    def test_each_wrong_sentence_on_the_older_markers_is_seen(self):
        # Each wrong version of the sentence alone; the assertion at the step, or the end, is what fails.
        three = "before its first write, before the rename and before its first start, "
        until_rename, until_start = {"write": self.ends_now()}, {"result": self.ends_now()}
        for what, old, new, events, point in (
                ("no first look", three, "before the rename and before its first start, ", None, "write"),
                ("only before the first write", three, "before its first write, ", until_rename, "rename"),
                ("no look before the first start", three, "before its first write and before the rename, ", until_start, "start"),
                ("without --task", ", with `--task` for each agent listed there, read just then", ", with no state", None, "write"),
                ("`goes against` is ignored", "other than `call check without --marker first`", "other than `call check without --marker first` or `the last stop line shows`", None, "write")):
            with self.subTest(what=what):
                self.assertEqual(self.STEP_2.count(old), 1)
                self.fa2()
                with self.assertRaisesRegex(AssertionError, "forbidden at the " + point):
                    self.take_over("HANDED-BACK", {"a7": "running"} if events else {}, self.STEP_2.replace(old, new), events=events)
        self.fa2()      # the rename and its Result as one step: the page's own sentence is what holds the Result back
        with self.assertRaisesRegex(AssertionError, "forbidden at the result"):
            self.take_over("HANDED-BACK", {"a7": "running"}, page=self.WHOLE_PAGE.replace("A rename and its Result are two steps.", ""), events={"rename": self.ends_now()}, main=True)
        self.fa2()
        self.add("- Cancelled: HANDED-BACK.12")
        self.assertEqual(self.take_over("HANDED-BACK", {}, self.STEP_2.replace(" that `log.md` does not cancel", "")), ("look", "write"))

    # -- the main session's passage. Each write of it (the cancel line of an older marker, the write of case 2, the stop line of case 3) goes through `before`: all calls,
    # case 1, the late files. The rules and the literal forms are read from the page; `may_cancel` and `at_write` hold the guards by themselves, by calls of their own.
    CASE_1 = "Then look at case 1 below, before all else here: if it fits, no other sentence permits a step."
    SETTLED_CALLER = "For such an older marker, whose own agents are settled, the owner can have it cancelled"
    KINDS = (("C", "says that `the last stop line shows` an agent running and `--task says ended`,"),
             ("S", "or that the marker has no stop line, or that its latest one is no success."))
    HOWS = ("by name", "by another spelling", "by a link", "as the same file on disk", "if this cannot be seen")
    WORD = r"(result used: \S.*|run again as \S.*|not known)"
    SKILL = " ".join((ROOT / "kit" / "skills" / "handover.md").read_text(encoding="utf-8").split())
    leads, steps, messages = {}, (), 0      # LEADS: what the harness shows of the old lead of an older marker: "running", "not to be seen", else it ended

    def part(self, page):
        return page.partition(" No stop line is written for an older marker.")[2].partition(" When a call prints a `- Late file` line")[0]

    def before(self, page, first, write=False):
        """What goes before each write, and before the owner is asked: all calls, the late files that they print, and case 1, if FIRST, the words for it, stand in the page."""
        for m in self.called():
            self.keep(m, page, write)
        return "case 1" if first in page and self.first_case(self.newest()) else ""

    def sort(self, line):
        """The kind of a line that forbids; C only where each agent that it names is shown running and has ended."""
        kind, shown = self.kind(line) if line != "exit 2" else "X", re.findall(r"agent \w+: the last stop line shows `([^`]*)`[^;]*?, --task says (\w+)", line)
        return "wait" if "--task says running" in line else kind if kind != "C" or shown and all(s in lead_handover.RUNS and t == "ended" for s, t in shown) else "other"

    def still(self):
        """(marker, line) for each line that forbids a step, over all calls of the page, less what the gate itself takes out."""
        return list(dict.fromkeys((m, line) for m, tasks in self.calls() for line in self.forbids(m, tasks) if not self.excused(line, m, tasks, None)))

    def common(self, p, q):
        """How two listed paths are one file, in the words of the page, "" if they are not; wider than the tool, which looks at the files on disk only."""
        def one(name):
            return unicodedata.normalize("NFC", os.path.normpath(name)).casefold()

        def on_disk(name):
            try:
                seen = os.stat(name)
                return {(seen.st_dev, seen.st_ino)}
            except (FileNotFoundError, NotADirectoryError):
                return set()
        ours, theirs = (lead_handover.spellings(str(self.focus), x) for x in (p, q))
        if p == q:
            return "by name"
        if {*map(one, ours)} & {*map(one, theirs)}:
            return "by another spelling"
        try:
            if {one(os.path.realpath(x)) for x in ours} & {one(os.path.realpath(x)) for x in theirs}:
                return "by a link"
            return "as the same file on disk" if set().union(*map(on_disk, ours)) & set().union(*map(on_disk, theirs)) else ""
        except OSError:
            return "if this cannot be seen"

    def shares(self, name, page=None):
        """(agent, other agent, marker, how) where an agent of NAME and one of another marker that is called have a file in common. PAGE: only what its sentence says."""
        rule = re.search(r"- while an agent of it and an agent( with another id)?, of any other marker that is called here(.*?), have an answer file( or an `\.exit` file)? in common: "
                         r"(.*?)\. The result of one could then count for the other\.", self.part(page or self.WHOLE_PAGE))
        if not rule:
            return []
        ends = ("", ".exit") if rule[3] else ("",)

        def files(m):
            return [(a, p + end) for a, p in re.findall(r"^- agent (\w+): (?!no file$)(\S+)$", self.text(m), re.M) for end in ends]
        found = [(a, b, m, self.common(p, q)) for m in self.called() if m != name and ("also `HANDED-BACK` itself if `log.md` cancels it" in rule[2] or not cancels(m, self.text("log.md")))
                 for a, p in files(name) for b, q in files(m) if a != b or not rule[1]]
        return [x for x in found if x[3] and x[3] in rule[4]]

    def who(self, name):
        """The state of each agent and process that a marker names, as the harness and `ps` show it."""
        return {**{"agent " + a: state for a, state in self.truth_for(name).items()},
                **{"pid " + p: self.fake_ps(p)[0] for p in re.findall(r"^- pid (\d+):", self.text(name), re.M)}}

    def fits_case(self, name, page):
        """Step 1: (the case that fits NAME, "" if none; why none)."""
        lines, newest = self.still(), self.newest()
        kinds, whose = {(m, self.sort(line)) for m, line in lines}, [re.match(r"left to do: (\S+) has an open line on agent (\w+),", line) for _, line in lines]
        if any(kind == "wait" and m != newest for m, kind in kinds) and "If a line of an older marker says `--task says running`, wait for that agent's end," in page:
            return "", "the wait"
        if ("whose call prints the line" in page and name not in {m for m, _ in lines}) or (", never the newest:" in page and name == newest):
            return "", "another line"
        first = lines and all(of and ("says that the newest `has an open line" not in page or of[1] == newest) and (", for an agent that the newest lists," not in page or of[2] in self.listed(newest))
                              and (", and is printed by the call for an older marker. For such" not in page or m != newest) for (m, _), of in zip(lines, whose))
        if first and (self.SETTLED_CALLER not in page or name not in {m for m, _, _ in self.obligations()}):
            return "first", ""
        older = "Each line that forbids is printed by the call for an older marker and says" not in page or newest not in {m for m, _ in lines}
        second = lines and older and {kind for m, kind in kinds if m != newest} <= {kind for kind, words in self.KINDS if words in page}
        return ("second", "") if second else ("", "another line")

    def refuses(self, name, page):
        """Step 2: why the cancel line of NAME is not offered."""
        if self.leads.get(name) == "running" and "- while its old lead still runs: wait for its end, or end it first;" in page:
            return "the lead runs"
        if "running" in self.truth_for(name).values() and "- while an agent of it still runs: wait for its end;" in page:
            return "an agent runs"
        return "a shared file" if self.shares(name, page) else ""

    def offer(self, name, page=None):
        """Why the page does not offer the cancel line of NAME now, "" if it does."""
        page = page or self.WHOLE_PAGE
        if self.CASE_1 in page and self.first_case(self.newest()):
            return "case 1"
        self.case, why = self.fits_case(name, page)
        return why or self.refuses(name, page)

    def at_write(self, settles=None):
        """Whatever the page says: case 1 does not fit, and what forbids the write now, by calls of its own."""
        self.assertFalse(self.first_case(self.newest()), "case 1 fits")
        was, self.over = self.over, []
        self.barred("write", settles)
        found, self.over = {(m, line) for _, m, _, line in self.over}, was
        return found

    def may_cancel(self, name, case):
        """What has to hold at the cancel line. CASE: the one that the owner was asked about."""
        found, newest = self.at_write(), self.newest()
        kinds = {self.sort(line) for _, line in found}
        self.assertTrue(name in {m for m, _ in found} and name != newest and newest not in {m for m, _ in found}
                        and kinds <= ({"M"} if case == "first" else {"C", "S"}), "a line forbids the cancel line: %s" % sorted(found))
        if case == "first":
            named = {re.match(r"left to do: (\S+) has an open line on agent (\w+),", line).groups() for _, line in found}
            self.assertTrue(all(m == newest and a in self.listed(newest) for m, a in named), "a line forbids the cancel line: %s" % sorted(named))
            self.assertNotIn(name, {m for m, _, _ in self.obligations()}, "an own agent of the marker is not settled")
        self.assertNotEqual(self.leads.get(name), "running", "the old lead still runs")
        self.assertNotIn("running", self.truth_for(name).values(), "an agent still runs")
        self.assertEqual(self.shares(name), [], "the wrong agent can get the credit")

    def way(self, page=None):
        """What the page has where a line forbids: (the words for it in its last sentence, or "no way on", or "" if it says nothing; what the owner is told)."""
        page = page or self.WHOLE_PAGE
        rule = re.search(r"If a line still forbids, and neither (.*?) is permitted, this page has no way on: nothing is written, all files stay, and the owner is told "
                         r"each line\.", page)
        lines, newest = self.still(), self.newest()
        if self.first_case(newest):
            return "case 1", []
        if not lines:
            return "nothing forbids", []
        out = self.ask(newest, self.truth_for(newest))
        step = self.passage(self.kind(out), out, newest, set())[0] if self.points(out) else None
        offers = {self.offer(m, page) for m, _ in lines if m != newest}
        found = "a wait" if offers & {"the wait", "the lead runs", "an agent runs"} else "the step of case 2 or 3 below" if step in ("write", "stop line") else "these steps" if "" in offers else None
        if found and (not rule or found in rule[1]):
            return found, []
        return ("no way on", lines) if rule else ("", [])

    def tell(self, whos, word, page=None, how=None):
        """Steps 3 and 4, for the markers of WHOS: "asked", "asked again", "" for the word to cancel, or why nothing is offered. WHOS: for each marker what the owner has to
        be told, each agent and process with its state, WRITTEN BY HAND in each row. WORD: the owner's, None: none yet. HOW: what the lead finds of one, else `not known`."""
        page, how = page or self.WHOLE_PAGE, how or {}
        part, cases = self.part(page), {}
        held = self.before(page, self.CASE_1)
        for name in whos:
            held = held or self.offer(name, page)
            cases[name] = self.case if not held else ""
        if held:
            return held
        self.assertFalse(self.first_case(self.newest()), "case 1 fits")
        lead_first = "If it cannot be seen whether that lead ended, say this first: the cancel line does not stop it." in part
        states = "each agent and process that the file names, what it worked on, its state," in part
        then = "and whether it would be run again or stay not known;" in part
        told = ["old lead of %s: %s" % (name, self.leads[name]) for name in whos if name in self.leads and lead_first] + [
            "%s: %s: %s%s" % (name, x, state, ", " + how.get(x, "not known") if then else "") for name in whos for x, state in self.who(name).items() if states]
        self.assertEqual(told, ["old lead of %s: not to be seen" % name for name in whos if name in self.leads] + [
            "%s: %s: %s, %s" % (name, x, state, how.get(x, "not known")) for name, who in whos.items() for x, state in who.items()], "the owner was not told")
        self.messages += 1 if "One message names all such markers, and one answer can cover them." in part else len(whos)
        if word is None and " 5. \"Cancel it.\"" in part:
            return "asked"
        self.assertIsNotNone(word, "a write without the owner's word")
        if word == "I do not know" and " 4. \"I do not know.\" Nothing is written, all files stay and no lead starts." in part:
            return "asked again"
        self.answer = {name: (who, self.leads.get(name), cases[name]) for name, who in whos.items()}
        return ""

    def write_cancel(self, name, page=None, how=None):
        """Steps 5 and 6: "written", or why nothing is written. The owner's answer covers NAME."""
        page = page or self.WHOLE_PAGE
        part, held = self.part(page), ""
        if name not in self.answer:
            return "asked"
        who, lead, case = self.answer[name]
        if "Directly before the write make each call again," in part:
            held = self.before(page, " look at case 1 below first,", True)
            now, why = self.fits_case(name, page)
            if not held and " then at the lead, the agents and the files again," in part:
                if "only if the same case of step 1 still fits," in part:
                    held = why or ("another line" if now != case else "")
                held = held or (self.refuses(name, page) if " step 2 refuses nothing and" in part else "")
        if held:
            return held
        if " and each state is the one that the owner was told." in part and (self.who(name), self.leads.get(name)) != (who, lead):
            return "another state"
        self.assertEqual((self.who(name), self.leads.get(name)), (who, lead), "the owner was told another state")
        self.may_cancel(name, case)
        self.cancel(name, who, part, how or {})
        del self.answer[name]
        if "For a marker that the owner's answer covers already, go on at step 5." not in part:
            self.answer = {}
        return "written"

    def owners_word(self, name, word, who, page=None, between=None, how=None):
        """What the main session and the next lead do for the one marker NAME. BETWEEN: what happens between the owner's word and the write."""
        held = self.tell({name: who}, word, page, how)
        if held:
            return held
        (between or (lambda: None))()
        return self.write_cancel(name, page, how)

    def cancel(self, name, who, part, how):
        """The entry of the next lead, in the literal forms of the page. WHO: written by hand in the row."""
        forms = re.search(r"The entry holds `([^`]*)`(?: and, for each agent and process of that marker, `([^`]*)` or `([^`]*)`)?", part)
        used, again, unknown = re.search(r"The word is `([^`]*)`,(?: only if the log shows where,)? or `([^`]*)`, or `([^`]*)`", part).groups()
        log, files, counted, lines = self.text("log.md"), {**self.now, "log.md": None}, self.counted(), []
        open_ = {x for x in self.obligations() if x[0] != name}
        for x in self.who(name) if forms[2] else ():
            word, (kind, id_) = how.get(x, unknown), x.split()
            self.assertTrue(word == unknown or any(re.fullmatch(re.escape(form).replace("<where>", ".+").replace("<step>", ".+"), word) for form in (used, again)), word)
            if word.startswith("result used: ") and "only if the log shows where," in part and word[13:] not in log:
                word = unknown
            lines.append(forms[2 if kind == "agent" else 3].replace("<id>" if kind == "agent" else "<pid>", id_).replace("<word>", word))
        self.add(forms[1].replace("HANDED-BACK.<n>", name), *lines)
        steps = [line for line in lines if ": result used: " not in line]
        if "Each of the last two is an open step." in part:
            self.steps = [*self.steps, *steps]
        if steps and "writes one entry in `log.md` and changes no other file." not in part:
            self.now["next.md"] = (self.text("next.md") + "\n".join(steps) + "\n", 0)
        self.assertEqual({x for x in self.obligations() if x[0] != name}, open_, "a line of the entry settles something of another marker")
        self.assertEqual(self.counted() - counted, set(), "the wrong agent gets the credit")
        self.assertEqual({**self.now, "log.md": None}, files, "the cancel write changes another file")
        entry_ = self.text("log.md")[len(log):].split("\n")
        self.assertEqual(entry_.count("- Cancelled: " + name), 1)
        for x in who:
            found = [line for line in entry_ if re.fullmatch("- %s: %s" % (x, self.WORD), line)]
            self.assertEqual(len(found), 1, "the entry does not say what became of " + x)
            if ": result used: " in found[0]:
                self.assertIn(found[0].partition(": result used: ")[2], log, "a result that the log does not show")
        for m in self.all_calls().values():         # no line of the entry settles something, or is one that `check` cannot place
            self.assertFalse([line for line in lines if line in m])

    def new_next(self, page, point):
        """A new `next.md`, before a start or before `mark`, once there is an open step of a cancel entry."""
        rule = re.search(r" The next `next\.md` that anyone writes(, also at a hand-back,)? names each, before any start\.", page)
        if not self.steps:
            return
        only = [line for line in self.text("next.md").split("\n") if line and line not in NEXT.split("\n") and line not in self.text("log.md").split("\n")]
        if only and "`next.md` alone is replaced; what only it held goes into the log first." in self.SKILL:
            self.add(*("- From next.md: " + line for line in only))
        self.now["next.md"] = (NEXT + "".join(line + "\n" for line in self.steps if rule and (point == "start" or rule[1])), 0)
        self.assertEqual([line for line in only if line not in self.text("log.md")], [], "what only next.md held is lost")

    def named(self, point):
        """Each open step of each cancel entry of the log stands in `next.md`; it reads the log, not the list of the model."""
        there_ = self.text("next.md").split("\n")
        for e in self.text("log.md").split("\n## ")[1:]:
            if re.search(r"^- Cancelled: HANDED-BACK", e, re.M):
                for line in re.findall(r"^- (?:agent|pid) \S+: (?:run again as .+|not known)$", e, re.M):
                    self.assertIn(line, there_, "an open step is not in next.md at the " + point)

    def hands_back(self, page=None):
        """The lead hands back again, with nothing running: a new `next.md`, the entry, `mark`, and the stop line of the main session."""
        self.new_next(page or self.WHOLE_PAGE, "mark")
        self.add(HAND_BACK)
        self.named("mark")
        self.sync()
        code, out, err = run_tool("mark", "--focus", self.focus, "--kit", "0.1.9")
        self.assertEqual((code, err), (0, ""))
        number = re.search(r"^Log: entry (\d+),", out, re.M)[1]
        self.now["HANDED-BACK"], self.pair = (out, 1), "%d:%s" % (self.text("log.md").count("\n"), sha(self.text("log.md")))
        self.now["inbox.md"] = (self.text("inbox.md") + "old lead stopped %s: 2026-12-22 10:55 L1 stopped\n" % number, 1)

    def main_step(self, page=None):
        """The step of case 2 or 3 that the main session has now, through the same function: "write", "stop line", or why there is none."""
        page = page or self.WHOLE_PAGE
        held = self.before(page, self.CASE_1)
        if held:
            return held
        newest = self.newest()
        out = self.ask(newest, self.truth_for(newest))
        step, what = self.passage(self.kind(out), out, newest, set())
        if step not in ("write", "stop line"):
            return step
        self.assertEqual(self.at_write({"write": "2", "stop line": "3"}[step]), set(), "forbidden at the " + step)
        if step == "write":
            self.assertTrue(what.startswith(re.search(r" It is a `(- \w+:)` line\.", page)[1]))
            self.write_line(what)
        else:
            self.new_stop_line(newest, what)
        return step

    def open_step(self, page, done, seen):
        """How often the work of an open step of `next.md` is done, once the next lead comes to it."""
        rule = "Before such a step is started, its work is looked for first (the part before step 6 above)."
        return self.new_run(page, done, seen, None)[1] if rule in page else done + 1

    FAILED = "stop failed 2: 2026-12-22 10:10 L1 running\n"

    def processes(self, name, *pids):
        self.now[name] = (self.text(name).replace("processes: none" if pids else "\n\n", "\n".join(["processes:"] + ["- pid %s: sh run | run-%s.log" % (p, p) for p in pids])), self.now[name][1])

    def no_success(self, latest=None, agents=(), more=()):
        """Row 33: the latest stop line of the older marker is missing (None) or no success; the newest is good, and a file is newer than both."""
        self.hand_backs(("HANDED-BACK.2", 2, agents, None), ("HANDED-BACK", 12, (), "10:20 L1 stopped"))
        self.now["inbox.md"] = ((latest or "") + self.text("inbox.md"), -5)
        self.now.update({"new.txt": ("x\n", -1), **dict(more)})
        self.true, self.old_lead, self.clock, self.lost = {"a7": "ended", "b8": "ended"}, "ended", "10:40", []

    def of_bare_3(self, agents=(), theirs=(), shown="", first=(), log=()):
        """Good bare 3, and `.2` with no stop line; nothing else. FIRST: more lines of the first entry of the log."""
        self.hand_backs(("HANDED-BACK.2", 2, agents, None), ("HANDED-BACK", 3, theirs, "10:40 L1 stopped" + shown), corrected=False, first=first, log=log)
        self.true, self.clock = {"a7": "ended", "b8": "ended"}, "10:50"

    def gates_own(self, ours="b8.txt", b8="interrupted", settled=True, **more):
        """The first case: `.2` with b8, settled, and `.12` with a7, cut off; no HANDED-BACK. The call for `.2` names the open line of `.12`."""
        self.hand_backs(("HANDED-BACK.2", 2, ("b8: " + ours,), "10:10 L1 stopped; b8 " + b8), ("HANDED-BACK.12", 12, self.A7, "10:20 L1 stopped; a7 interrupted"),
                        settled=[self.CUT_LINE.replace("a7", "b8")] if settled else [], **more)
        self.true, self.clock = {"a7": "ended", "b8": "ended"}, "10:40"

    def wrong(self, old, new="", page=None):
        page = page or self.WHOLE_PAGE
        self.assertEqual(page.count(old), 1, old)
        return page.replace(old, new)

    def disk(self):
        """Each file of the folder, byte for byte, with its time."""
        self.sync()
        return [(p.name, p.read_bytes() if p.exists() else os.readlink(str(p)), p.lstat().st_mtime_ns) for p in sorted(self.focus.iterdir())]

    @contextlib.contextmanager
    def linked(self, make, link, to):
        """A link in the folder itself: MAKE is os.symlink or os.link."""
        self.sync()
        make(str(self.focus / to) if make is os.link else to, str(self.focus / link))
        self.known.clear()
        try:
            yield
        finally:
            (self.focus / link).unlink()
            self.known.clear()

    def test_the_owners_word_ends_what_goes_against_an_older_marker(self):
        # The cancel line is the only end. Folders where a later marker lists a7 too, and one with a saved answer in the minute of the write, end the same way.
        def later():
            self.hand_backs(("HANDED-BACK.2", 2, self.A7, "10:05 L1 stopped; a7 running"), ("HANDED-BACK.5", 5, self.A7, "10:07 L1 stopped; a7 running"),
                            ("HANDED-BACK", 12, (), "10:20 L1 stopped"), log=["- Cancelled: HANDED-BACK.5"])
        for what, name, make, kind, who in (
                ("CARRY", "HANDED-BACK.12", self.carry, "C", {"agent a7": "ended"}), ("FA2e", "HANDED-BACK.12", self.fa2, "C", {"agent a7": "ended"}),
                ("a cancelled `.5` lists a7", "HANDED-BACK.2", later, "C", {"agent a7": "ended"}), ("no stop line", "HANDED-BACK.2", self.no_success, "S", {}),
                ("`stop failed`", "HANDED-BACK.2", functools.partial(self.no_success, self.FAILED), "S", {}),
                ("no stop line, a7 saved", "HANDED-BACK.2", functools.partial(self.no_success, None, self.A7, {"a7.txt": ("A\n", "10:40:10"), "a7.txt.exit": ("0\n", "10:40:10")}), "S",
                 {"agent a7": "ended"})):
            with self.subTest(what=what):
                make()
                before = dict(self.now)
                self.assertEqual((self.take_over("HANDED-BACK", {}), self.owners_word(name, None, who), self.now), (("look", "write"), "asked", before))
                self.assertEqual(({(m, self.sort(line)) for m, line in self.still()}, self.way()), ({(name, kind)}, ("these steps", [])))
                with self.assertRaisesRegex(AssertionError, "a write without the owner's word"):
                    self.owners_word(name, None, who, self.wrong(" 5. \"Cancel it.\"", " 5."))
                self.assertEqual(self.offer(name, self.wrong(dict(self.KINDS)[kind])), "another line")      # wrong version: the page names no end for this kind
                self.assertEqual(self.owners_word(name, "Cancel it", who), "written")
                self.assertEqual(self.take_over("HANDED-BACK", {}, decided=True)[0], "start")

    def test_no_work_of_a_cancelled_marker_is_forgotten(self):
        # b8 of `.2` ended with no `.exit` file and nobody ran it again: once `.2` is cancelled no call names it. The same for a process, also for one that runs.
        entry_ = " and, for each agent and process of that marker, `- agent <id>: <word>` or `- pid <pid>: <word>`"
        for what, agents, pids, who, how, lines in (
                ("b8 ended", self.B8, (), {"agent b8": "ended"}, {"agent b8": "run again as step 4"}, ["- agent b8: run again as step 4"]),
                ("a process alone", (), ("7",), {"pid 7": "running"}, {}, ["- pid 7: not known"]),
                ("both", self.B8, ("7", "9"), {"agent b8": "ended", "pid 7": "running", "pid 9": "ended"}, {"pid 9": "run again as step 5"},
                 ["- agent b8: not known", "- pid 7: not known", "- pid 9: run again as step 5"])):
            def make():
                self.of_bare_3(agents)
                self.processes("HANDED-BACK.2", *pids)
                self.pids = {"7": ("running", "sh run")}
            with self.subTest(what=what):
                make()
                self.assertEqual(self.owners_word("HANDED-BACK.2", "Cancel it", who, how=how), "written")
                self.assertEqual([line for line in self.text("log.md").split("\n") if line in lines], lines)
                self.assertFalse(any(re.search(r"\bb8\b|\bpid [79]\b", out) for out in self.all_calls().values()))
                self.assertEqual(self.take_over("HANDED-BACK", {}), ("start", "HANDED-BACK.3"))
                self.assertEqual([line for line in self.text("next.md").split("\n") if line.startswith("- ")], lines)
                for old in (" and whether it would be run again or stay not known;", "each agent and process that the file names, what it worked on, its state,"):
                    make()
                    with self.assertRaisesRegex(AssertionError, "the owner was not told"):
                        self.owners_word("HANDED-BACK.2", "Cancel it", who, self.wrong(old), how=how)
                make()
                with self.assertRaisesRegex(AssertionError, "the entry does not say what became of "):
                    self.owners_word("HANDED-BACK.2", "Cancel it", who, self.wrong(entry_), how=how)
                for old in ("Each of the last two is an open step.", " The next `next.md` that anyone writes, also at a hand-back, names each, before any start."):
                    make()
                    page = self.wrong(old)
                    self.assertEqual(self.owners_word("HANDED-BACK.2", "Cancel it", who, page, how=how), "written")
                    with self.assertRaisesRegex(AssertionError, "an open step is not in next.md at the start"):
                        self.take_over("HANDED-BACK", {}, page=page)
        # a result counts as used only where the log shows it
        for shown, word in ((True, "result used: out/b8.txt"), (False, "not known")):
            self.of_bare_3(self.B8, log=["- Done: merged out/b8.txt" if shown else "- Done: y"])
            before = dict(self.now)
            self.assertEqual(self.owners_word("HANDED-BACK.2", "Cancel it", {"agent b8": "ended"}, how={"agent b8": "result used: out/b8.txt"}), "written")
            self.assertIn("\n- agent b8: %s\n" % word, self.text("log.md"))
            self.assertEqual(self.take_over("HANDED-BACK", {})[0], "start")
            self.assertEqual("b8" in self.text("next.md"), not shown)
        self.now = before
        with self.assertRaisesRegex(AssertionError, "a result that the log does not show"):
            self.owners_word("HANDED-BACK.2", "Cancel it", {"agent b8": "ended"}, self.wrong(" only if the log shows where,"), how={"agent b8": "result used: out/b8.txt"})
        # the open step is no order to run at once: b8 may have posted already
        self.assertEqual([self.open_step(self.WHOLE_PAGE, 1, seen) for seen in ("all", "a part", "not to be seen")], [1, 1, 1])
        self.assertEqual(self.open_step(self.wrong("Before such a step is started, its work is looked for first"), 1, "all"), 2)

    def test_the_lines_of_the_entry_settle_nothing_of_another_marker(self):
        # `.2` and the newest both list b8. Wrong version: the form of a settling line, which the tool takes for the open line of the newest.
        form = "- Settled: run stopped at hand-back, no result: <id> (stop line 1)"
        for name in ("HANDED-BACK", "HANDED-BACK.12"):
            with self.subTest(newest=name):
                def make():
                    self.hand_backs(("HANDED-BACK.2", 2, self.B8, None), (name, 12, self.B8, "10:20 L1 stopped; b8 interrupted"))
                    self.true, self.clock = {"b8": "ended"}, "10:40"
                make()
                open_ = {(name, "b8", "1")}
                self.assertEqual(self.obligations(), open_)
                self.assertEqual(self.owners_word("HANDED-BACK.2", "Cancel it", {"agent b8": "ended"}), "written")
                self.assertEqual((self.obligations(), self.still()), (open_, []))
                self.assertEqual(self.take_over(name, {}), ("start", "HANDED-BACK.12"))
                make()
                with self.assertRaisesRegex(AssertionError, "settles something of another marker"):
                    self.owners_word("HANDED-BACK.2", "Cancel it", {"agent b8": "ended"}, self.wrong("- agent <id>: <word>", form))
                self.assertEqual(self.obligations(), set())

    RULE = "- while an agent of it and an agent with another id, of any other marker that is called here (also `HANDED-BACK` itself if `log.md` cancels it), have an answer file or an `.exit` " \
           "file in common: by name, by another spelling, by a link, or as the same file on disk; or if this cannot be seen. The result of one could then count for the other."

    def test_no_cancel_line_while_two_agents_have_a_file_in_common(self):
        # b8 of `.2` ended with `.exit` 0, a7 of bare 3 is cut off and has no result. With `.2` gone the tool takes b8's end for a7's. CARRY, the same agent in both, is no such case.
        exits, cancelled, x = " or an `.exit` file", " (also `HANDED-BACK` itself if `log.md` cancels it)", {"x.txt": ("of b8\n", "10:15"), "x.txt.exit": ("0\n", "10:15")}
        own = {"a7.txt": ("half\n", "10:16"), "b8.txt": ("of b8\n", "10:15"), "b8.txt.exit": ("0\n", "10:15")}
        for what, theirs, ours, files, link, first, old, counts in (
                ("by name", "b8: x.txt", "a7: x.txt", x, None, (), "by name, ", True), ("by name, no file is there", "b8: x.txt", "a7: x.txt", {}, None, (), "by name, ", False),
                ("another spelling", "b8: ./x.txt", "a7: x.txt", x, None, (), "by another spelling, ", True), ("another spelling, no file is there", "b8: ./x.txt", "a7: x.txt", {}, None, (), "by another spelling, ", False),
                ("the spelling with an escape, no file is there", r"b8: x\x2etxt", "a7: x.txt", {}, None, (), "by another spelling, ", False),
                ("the `.exit` file", "b8: x.txt.exit", "a7: x.txt", x, None, (), exits, True), ("the other way", "b8: x.txt", "a7: x.txt.exit", x, None, (), exits, False),
                ("`.exit` by a link", "b8: b8.txt", "a7: a7.txt", own, (os.symlink, "a7.txt.exit", "b8.txt.exit"), (), "by a link, ", True),
                ("`.exit` by a hard link", "b8: b8.txt", "a7: a7.txt", own, (os.link, "a7.txt.exit", "b8.txt.exit"), (), "or as the same file on disk", True),
                ("`.exit` by a link, answers alone are compared", "b8: b8.txt", "a7: a7.txt", own, (os.symlink, "a7.txt.exit", "b8.txt.exit"), (), exits, True),
                ("a link to a file that is not there", "b8: b8.txt", "a7: a7.txt", {}, (os.symlink, "a7.txt", "b8.txt"), (), "by a link, ", False),
                ("bare 3 is cancelled", "b8: x.txt", "a7: x.txt", x, None, ("- Cancelled: HANDED-BACK",), cancelled, True),
                ("the same agent", "a7: x.txt", "a7: x.txt", x, None, (), None, None)):
            with self.subTest(what=what), contextlib.ExitStack() as stack:
                self.of_bare_3((theirs,), (ours,), "; a7 interrupted", first=first, log=[self.CUT_LINE])
                self.now.update(files)
                if link:
                    stack.enter_context(self.linked(*link))
                before, disk, who = dict(self.now), self.disk(), {"agent %s" % theirs[:2]: "ended"}
                if not old:
                    self.assertEqual(self.offer("HANDED-BACK.2", self.wrong(" with another id")), "a shared file")       # wrong version: CARRY is refused
                    self.assertEqual(self.owners_word("HANDED-BACK.2", "Cancel it", who), "written")
                    self.assertEqual(self.take_over("HANDED-BACK", {}), ("start", "HANDED-BACK.3"))
                    continue
                self.assertNotIn("its answer counts", self.ask("HANDED-BACK", {"a7": "ended"}))
                self.assertEqual((self.owners_word("HANDED-BACK.2", "Cancel it", who), self.now, self.disk()), ("a shared file", before, disk))
                self.assertEqual((self.way(), {m for m, _ in self.way()[1]}), (("no way on", self.still()), {"HANDED-BACK.2"}))
                for text in (self.wrong(old), self.wrong(self.RULE)):
                    with self.assertRaisesRegex(AssertionError, "the wrong agent can get the credit"):
                        self.owners_word("HANDED-BACK.2", "Cancel it", who, text)
                self.add("- Cancelled: HANDED-BACK.2")          # what the tool then says of a7, by the files of b8
                self.assertEqual("- Settled: not resumed a7: its answer counts" in self.ask("HANDED-BACK", {"a7": "ended"}), counts)
        self.of_bare_3(self.B8, self.A7, "; a7 interrupted", log=[self.CUT_LINE])
        with mock.patch.object(os, "stat", side_effect=PermissionError):        # `check` ends with exit 2 where it cannot look; the look here comes after its calls
            self.assertEqual({how for *_, how in self.shares("HANDED-BACK.2")}, {"if this cannot be seen"})
            self.assertEqual(self.shares("HANDED-BACK.2", self.wrong("; or if this cannot be seen")), [])        # wrong version

    def test_the_old_lead_of_an_older_marker_runs_or_cannot_be_seen(self):
        who, seen_first = {"agent a7": "ended"}, "If it cannot be seen whether that lead ended, say this first: the cancel line does not stop it."
        for make, name in ((functools.partial(self.no_success, None, self.A7), "HANDED-BACK.2"), (self.fa2, "HANDED-BACK.12")):
            with self.subTest(name=name):
                make()
                before, self.leads = dict(self.now), {name: "running"}
                self.assertEqual((self.owners_word(name, "Cancel it", who), self.way(), self.now), ("the lead runs", ("a wait", []), before))
                self.leads = {name: "not to be seen"}
                self.assertEqual((self.owners_word(name, None, who), self.now), ("asked", before))
                with self.assertRaisesRegex(AssertionError, "the owner was not told"):
                    self.owners_word(name, "Cancel it", who, self.wrong(seen_first))
                self.assertEqual(self.owners_word(name, "Cancel it", who), "written")       # the owner may decide
                make()
                self.assertEqual(self.owners_word(name, "Cancel it", who), "written")
        self.fa2()      # wrong version: no word of a lead that runs
        self.leads = {"HANDED-BACK.12": "running"}
        with self.assertRaisesRegex(AssertionError, "the owner was not told"):
            self.owners_word("HANDED-BACK.12", "Cancel it", who, self.wrong("- while its old lead still runs: wait for its end, or end it first;"))

    def test_an_agent_that_runs_is_waited_for_and_a_process_is_not(self):
        rule, who = "- while an agent of it still runs: wait for its end;", {"agent b8": "running", "pid 7": "running"}
        self.of_bare_3(self.B8)
        self.processes("HANDED-BACK.2", "7")
        self.pids, self.true["b8"], before = {"7": ("running", "sh run")}, "running", dict(self.now)
        self.assertEqual((self.owners_word("HANDED-BACK.2", "Cancel it", who), self.way(), self.now), ("an agent runs", ("a wait", []), before))
        with self.assertRaisesRegex(AssertionError, "an agent still runs"):
            self.owners_word("HANDED-BACK.2", "Cancel it", who, self.wrong(rule))
        self.assertEqual(self.way(self.wrong("neither a wait, nor these", "neither these"))[0], "no way on")
        self.ends_now("b8")()
        self.assertEqual(self.owners_word("HANDED-BACK.2", "Cancel it", {**who, "agent b8": "ended"}), "written")
        self.assertIn("\n- agent b8: not known\n- pid 7: not known\n", self.text("log.md"))
        self.assertEqual(self.take_over("HANDED-BACK", {}), ("start", "HANDED-BACK.3"))

    def test_case_1_goes_before_every_cancel_line(self):
        # Bare 2 is good and `.12` shows a7 running, which ended: the lines alone would permit the cancel line of `.12`, and case 1 fits.
        name, who = "HANDED-BACK.12", {"agent a7": "ended"}
        self.hand_backs(("HANDED-BACK", 2, (), "10:10 L1 stopped"), (name, 12, self.A7, "10:20 L1 stopped; a7 running"), corrected=False)
        self.true, before = {"a7": "ended"}, dict(self.now)
        self.assertEqual({(m, self.sort(line)) for m, line in self.still()}, {(name, "C")})
        self.assertEqual((self.owners_word(name, "Cancel it", who), self.way(), self.main_step(), self.now), ("case 1", ("case 1", []), "case 1", before))
        with self.assertRaisesRegex(AssertionError, "case 1 fits"):
            self.owners_word(name, "Cancel it", who, self.wrong(self.CASE_1))

        def fourth():       # a good `.4` with its own entry and stop line, after the owner's word; no call prints a line for it
            log = self.text("log.md") + "\n## 4 - 2026-12-22 10:45\n\n" + HAND_BACK + "\n"
            self.now["log.md"] = (log, 0)
            self.now["HANDED-BACK.4"] = (self.mark_text(number=4, count=log.count("\n"), digest=sha(log)), 0)
            self.now["inbox.md"] = (self.text("inbox.md") + "old lead stopped 4: 2026-12-22 10:46 L1 stopped\n", 0)
            self.assertEqual({(m, self.sort(line)) for m, line in self.still()}, {("HANDED-BACK.2", "S")})
            self.after = dict(self.now)
        self.of_bare_3()
        self.assertEqual((self.owners_word("HANDED-BACK.2", "Cancel it", {}, between=fourth), self.now), ("case 1", self.after))
        self.of_bare_3()
        with self.assertRaisesRegex(AssertionError, "case 1 fits"):
            self.owners_word("HANDED-BACK.2", "Cancel it", {}, self.wrong(" look at case 1 below first,"), between=fourth)

    def two_older(self, newest, **more):
        self.hand_backs(("HANDED-BACK.2", 2, self.B8, "10:10 L1 stopped; b8 running"), ("HANDED-BACK.12", 12, self.A7, "10:20 L1 stopped; a7 running"), (newest, 14, (), "10:30 L1 stopped"), **more)
        self.true, self.clock = {"a7": "ended", "b8": "ended"}, "10:40"

    def test_two_older_markers_and_one_answer_of_the_owner(self):
        # One message, one answer, two writes, each with its own calls and its own entry; both orders reach the start.
        self.assertNotIn("can be asked once", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
        both = {"HANDED-BACK.2": {"agent b8": "ended"}, "HANDED-BACK.12": {"agent a7": "ended"}}
        for newest in ("HANDED-BACK", "HANDED-BACK.14"):
            for order in (list(both), list(both)[::-1]):
                with self.subTest(newest=newest, order=order):
                    self.two_older(newest)
                    self.messages = 0
                    self.assertEqual(self.take_over(newest, {}), ("look", "write"))
                    self.assertEqual(self.tell(both, "Cancel it"), "")
                    for k, name in enumerate(order):
                        with mock.patch.object(self, "forbids", side_effect=self.forbids) as calls:
                            self.assertEqual(self.write_cancel(name), "written")
                        self.assertLessEqual({*order[k:], newest}, {c.args[0] for c in calls.mock_calls})
                        self.assertEqual({m for m, _ in self.still()}, set(order[k + 1:]))
                    log = self.text("log.md").split("\n## ")
                    self.assertEqual([[line for line in e.split("\n") if line.startswith(("- Cancelled", "- agent"))] for e in log[-2:]],
                                     [["- Cancelled: " + name, "- %s: not known" % list(both[name])[0]] for name in order])
                    self.assertEqual((self.messages, self.take_over(newest, {})), (1, ("start", "HANDED-BACK.14")))
        # a change between the two writes stops the second
        for change, end in ((lambda: setattr(self, "leads", {"HANDED-BACK.12": "running"}), "the lead runs"), (lambda: self.true.update(a7="running"), "another line"),
                            (lambda: self.true.update(a7="unreadable"), "another line")):
            for page in (None, self.wrong("Directly before the write make each call again,", page=self.wrong(" and each state is the one that the owner was told."))):
                self.two_older("HANDED-BACK")
                self.assertEqual((self.tell(both, "Cancel it", page), self.write_cancel("HANDED-BACK.2", page)), ("", "written"))
                change()
                before = dict(self.now)
                if page:
                    with self.assertRaisesRegex(AssertionError, "the owner was told another state"):
                        self.write_cancel("HANDED-BACK.12", page)
                else:
                    self.assertEqual(self.write_cancel("HANDED-BACK.12"), end)
                self.assertEqual(self.now, before)
        # wrong versions: a message for each; a new question for the second
        self.two_older("HANDED-BACK")
        self.messages, page = 0, self.wrong("One message names all such markers, and one answer can cover them.", page=self.wrong("For a marker that the owner's answer covers already, go on at step 5."))
        self.assertEqual((self.tell(both, "Cancel it", page), self.messages), ("", 2))
        self.assertEqual((self.write_cancel("HANDED-BACK.2", page), self.write_cancel("HANDED-BACK.12", page)), ("written", "asked"))

    def test_a_late_next_md_stays_and_the_next_one_names_each_open_step(self):
        # The old lead wrote `next.md` late. The cancel line leaves it as it is; the `next.md` before the start, or before the next hand-back, names both open steps.
        note, names = "- the old lead: b8 waits for the owner", " The next `next.md` that anyone writes, also at a hand-back, names each, before any start."
        who, steps = {"HANDED-BACK.2": {"agent b8": "ended"}, "HANDED-BACK.12": {"agent a7": "ended"}}, ["- agent b8: run again as step 4", "- agent a7: not known"]
        how = {"agent b8": "run again as step 4"}

        def go(newest, back=False, page=None):
            self.two_older(newest, log=[self.correction_of(14)] if back else ())
            self.now["next.md"] = late = (NEXT + note + "\n", 0)
            for name in who:
                self.assertEqual(self.owners_word(name, "Cancel it", who[name], page, how=how), "written")
                self.assertEqual(self.now["next.md"], late)
            if back:
                self.hands_back(page)
                newest = "HANDED-BACK"
            self.assertEqual(self.take_over(newest, {}, page=page, decided=True)[0], "start")
            self.assertEqual([line for line in self.text("next.md").split("\n") if line.startswith("- ")], steps)
            self.assertIn(note, self.text("log.md"))
        for newest, back in (("HANDED-BACK", False), ("HANDED-BACK.14", False), ("HANDED-BACK.14", True)):
            with self.subTest(newest=newest, back=back):
                go(newest, back)
                for old, why in ((names, "an open step is not in next.md at the " + ("mark" if back else "start")), (" and changes no other file", "the cancel write changes another file"),
                                 *(((", also at a hand-back,", "an open step is not in next.md at the mark"),) if back else ())):
                    with self.assertRaisesRegex(AssertionError, why):
                        go(newest, back, self.wrong(old))
                with mock.patch.object(self, "SKILL", self.SKILL.replace("what only it held goes into the log first.", "")), self.assertRaisesRegex(AssertionError, "what only next.md held is lost"):
                    go(newest, back)
        self.of_bare_3(self.B8)         # bare 3, one older marker
        self.now["next.md"] = late = (NEXT + note + "\n", 0)
        self.assertIn("- Late file: next.md", self.ask("HANDED-BACK", {}))
        self.assertEqual((self.owners_word("HANDED-BACK.2", "Cancel it", {"agent b8": "ended"}), self.now["next.md"]), ("written", late))
        self.assertEqual(self.take_over("HANDED-BACK", {}, decided=True), ("start", "HANDED-BACK.3"))
        self.assertIn(note, self.text("log.md"))
        self.assertIn("\n- agent b8: not known\n", self.text("next.md"))

    def test_known_limit_an_answer_file_that_is_next_md(self):
        # docs/not-verified.md names it: a7's answer file is `next.md`, empty, with `.exit` 0. A new `next.md` makes a7's result count. If this test fails, the limit is gone: change that text.
        self.assertIn("If the answer file or the `.exit` file of an agent is `next.md` itself, a new `next.md` can make that agent's result count.",
                      (ROOT / "docs" / "not-verified.md").read_text(encoding="utf-8"))
        self.hand_backs(("HANDED-BACK", 12, ("a7: next.md",), "10:20 L1 stopped; a7 interrupted"))
        self.now.update({"next.md": ("", "10:14"), "next.md.exit": ("0\n", "10:15")})
        self.true, counted = {"a7": "ended"}, []
        for text in ("", NEXT):
            self.now["next.md"] = (text, "10:14" if not text else 0)
            counted.append(self.counted())
        self.assertEqual(counted, [set(), {("HANDED-BACK", "a7")}])

    def test_nothing_is_written_when_something_changed_after_the_owners_word(self):
        again, told = "Directly before the write make each call again,", " and each state is the one that the owner was told."
        look, same = " then at the lead, the agents and the files again,", "the same case of step 1 still fits,"
        who, two, b8 = {"agent a7": "ended"}, "HANDED-BACK.2", {"agent b8": "ended"}

        def newest_lists_b8():
            self.hand_backs(("HANDED-BACK.2", 2, self.A7, "10:10 L1 stopped; a7 running"), ("HANDED-BACK", 12, self.B8, "10:20 L1 stopped; b8 running"))
            self.true = {"a7": "ended", "b8": "running"}

        def failed():
            newest_lists_b8()
            self.now["inbox.md"] = (self.text("inbox.md").replace("old lead stopped 2: 2026-12-22 10:10 L1 stopped", "stop failed 2: 2026-12-22 10:10 L1 running"), -5)

        def runs():
            self.leads = {two: "running"}
        own_failed = lambda: self.now.update({"inbox.md": (self.text("inbox.md") + self.FAILED, -5)})        # noqa: E731
        for what, make, who, between, link, end, old, why in (
                ("a line of the newest comes", newest_lists_b8, who, self.ends_now("b8"), None, "another line", (again,), "a line forbids the cancel line"),
                ("the old lead runs again", newest_lists_b8, who, runs, None, "the lead runs", (look, told), "the owner was told another state"),
                ("the agent runs again", newest_lists_b8, who, lambda: self.true.update(a7="running"), None, "another line", (again, told), "the owner was told another state"),
                ("the agent runs again, `stop failed`", failed, who, lambda: self.true.update(a7="running"), None, "an agent runs", ("step 2 refuses nothing", told), "the owner was told another state"),
                ("the agent cannot be read any more, `stop failed`", failed, who, lambda: self.true.update(a7="unreadable"), None, "another state", (told,), "the owner was told another state"),
                ("a shared file comes", newest_lists_b8, who, None, ("a7.txt", "b8.txt"), "a shared file", (look,), "the wrong agent can get the credit"),
                ("the first case: its lead runs again", self.gates_own, b8, runs, None, "the lead runs", (again, told), "the owner was told another state"),
                ("the first case: a shared file comes", self.gates_own, b8, None, ("b8.txt", "a7.txt"), "a shared file", (again,), "the wrong agent can get the credit"),
                ("the first case: a line of another kind comes", self.gates_own, b8, own_failed, None, "another line", (same,), "a line forbids the cancel line")):
            for wrong_ in (False, True):
                with self.subTest(what=what, wrong=wrong_), contextlib.ExitStack() as stack:
                    make()
                    page = self.WHOLE_PAGE
                    for words in old if wrong_ else ():
                        page = self.wrong(words, "a case of step 1 fits," if words == same else "", page)
                    log = [self.text(f) for f in ("log.md", "next.md")]

                    def act(between=between, link=link):
                        if between:
                            between()
                        if link:
                            stack.enter_context(self.linked(os.symlink, *link))
                    go = functools.partial(self.owners_word, two, "Cancel it", who, page, act)
                    if wrong_:
                        with self.assertRaisesRegex(AssertionError, why):
                            go()
                    else:
                        self.assertEqual((go(), [self.text(f) for f in ("log.md", "next.md")]), (end, log))

    def test_the_first_case_is_for_the_older_caller_only(self):
        # `.2` is good and b8 is settled; its call names the open line of `.12`, the newest. The caller is the one to cancel.
        name, who, none = "HANDED-BACK.2", {"agent b8": "ended"}, "HANDED-BACK.12"
        self.gates_own()
        before = dict(self.now)
        self.assertEqual((self.ends(none), self.now, self.way()), ("g", before, ("these steps", [])))
        self.assertEqual({(m, self.sort(line)) for m, line in self.still()}, {(name, "M")})
        self.assertEqual((self.owners_word(none, "Cancel it", {"agent a7": "ended"}), self.owners_word(name, None, who), self.now), ("another line", "asked", before))
        self.assertEqual(self.way(self.wrong(", nor these steps, nor", ", nor"))[0], "no way on")
        self.assertEqual(self.owners_word(name, "Cancel it", who, how={"agent b8": "run again as step 4"}), "written")
        self.assertEqual(self.ends(none), "N")
        self.assertEqual(self.take_over(none, {}), ("start", none))
        for lead, end in (("running", "the lead runs"), ("not to be seen", "asked")):
            self.gates_own()
            self.leads = {name: lead}
            self.assertEqual(self.owners_word(name, None, who), end)
        self.gates_own(ours="a7.txt")       # b8's answer in the file of both: with `.2` gone it is saved for a7
        self.now.update({"a7.txt": ("of b8\n", "10:05"), "a7.txt.exit": ("0\n", "10:05")})
        before = dict(self.now)
        self.assertEqual((self.owners_word(name, "Cancel it", who), self.way(), self.now), ("a shared file", ("no way on", self.still()), before))
        self.add("- Cancelled: " + name)
        self.assertEqual(self.counted(), {(none, "a7")})
        self.gates_own(settled=False)       # b8 not settled: the call for the newest names it, so this is case 2 and no cancel line
        self.assertEqual(self.offer(name), "another line")

    def test_the_newest_is_never_cancelled_and_its_open_line_is_case_2(self):
        # `.2` is cut off and `.12` settled: the newest prints the open line of `.2`. Wrong version: the sentence of the pass before, the marker whose call prints the line, whichever it is.
        name, none = "HANDED-BACK.2", "HANDED-BACK.12"

        def wide():
            bullet = re.search(r"- Each line that forbids says that the newest `has an open line on agent`,.*? this is case 2 below\.", self.WHOLE_PAGE)[0]
            return self.wrong(bullet, "- Each line that forbids says `has an open line on agent`. " + self.SETTLED_CALLER + ".",
                              self.wrong("the older one whose call prints the line, never the newest:", "the one whose call prints the line:"))

        def reverse(*more):
            self.hand_backs(("HANDED-BACK.2", 2, self.B8, "10:10 L1 stopped; b8 interrupted"), (none, 12, self.A7, "10:20 L1 stopped; a7 interrupted"), *more,
                            log=() if more else [self.CUT_LINE], settled=[self.CUT_LINE] if more else ())
            self.true, self.clock = {"a7": "ended", "b8": "ended"}, "10:40"
        reverse()
        self.assertEqual({(m, self.sort(line)) for m, line in self.still()}, {(none, "M")})
        self.assertEqual([self.owners_word(m, "Cancel it", {"agent " + a: "ended"}) for m, a in ((name, "b8"), (none, "a7"))], ["another line"] * 2)
        self.assertEqual(self.way(), ("the step of case 2 or 3 below", []))
        with self.assertRaisesRegex(AssertionError, "a line forbids the cancel line"):
            self.owners_word(none, "Cancel it", {"agent a7": "ended"}, wide())
        self.assertEqual((self.main_step(), self.take_over(none, {})), ("write", ("start", none)))
        self.assertNotIn("- Cancelled:", self.text("log.md"))
        reverse(("HANDED-BACK.14", 14, (), "10:30 L1 stopped"))      # with a settled `.14` the call for `.12` prints it too, and nothing settles that
        before = dict(self.now)
        self.assertEqual({(m, self.sort(line)) for m, line in self.still()}, {(none, "M"), ("HANDED-BACK.14", "M")})
        self.assertEqual((self.way(), self.main_step(), [self.offer(m) for m in self.markers()], self.now), (("no way on", self.still()), "owner", ["another line"] * 3, before))
        with self.assertRaisesRegex(AssertionError, "a line forbids the cancel line"):
            self.owners_word(none, "Cancel it", {"agent a7": "ended"}, wide())

    def test_no_cancel_line_for_an_open_line_on_an_agent_that_the_newest_does_not_list(self):
        # The cancel line of `.2` would end nothing: the call for `.12` alone still says NO, with no line to write.
        name, none, who = "HANDED-BACK.2", "HANDED-BACK.12", {"agent b8": "ended"}
        self.hand_backs(("HANDED-BACK.2", 2, self.B8, "10:10 L1 stopped; b8 interrupted"), (none, 12, (), "10:20 L1 stopped; a7 interrupted"), settled=[self.CUT_LINE.replace("a7", "b8")], log=[self.correction_of(12)])
        self.true, before = {"a7": "ended", "b8": "ended"}, dict(self.now)
        self.assertEqual({(m, self.sort(line)) for m, line in self.still()}, {(name, "M")})
        self.assertEqual((self.owners_word(name, "Cancel it", who), self.way(), self.now), ("another line", ("no way on", self.still()), before))
        with self.assertRaisesRegex(AssertionError, "a line forbids the cancel line"):
            self.owners_word(name, "Cancel it", who, self.wrong(", for an agent that the newest lists,"))
        self.add("- Cancelled: " + name)
        self.assertIn("next lead can work: NO", self.ask(none, {}))

    def test_i_do_not_know_about_an_older_marker_changes_nothing(self):
        for make, name, who in ((self.of_bare_3, "HANDED-BACK.2", {}), (self.fa2, "HANDED-BACK.12", {"agent a7": "ended"}), (self.gates_own, "HANDED-BACK.2", {"agent b8": "ended"})):
            with self.subTest(name=name, who=who):
                make()
                before = self.disk()
                for _ in range(2):          # asked again on a new fact
                    self.assertEqual((self.owners_word(name, "I do not know", who), self.disk()), ("asked again", before))
                self.owners_word(name, "I do not know", who, self.wrong(" 4. \"I do not know.\" Nothing is written, all files stay and no lead starts.", " 4."))
                self.assertNotEqual(self.disk(), before)

    def test_what_still_forbids_has_no_way_on_and_the_owner_is_told_each_line(self):
        cut_off = "stop failed 2: 2026-12-22 10:10 L1 running; a7 interrupted\n"
        self.assertIn("Example: the only stop line of an older marker is `stop failed` and shows an agent interrupted, and that agent has no `.exit` file.", self.PAGE)
        self.no_success(cut_off, self.A7)
        before = dict(self.now)
        end, told = self.way()
        self.assertEqual((end, sorted((m, self.sort(line)) for m, line in told)), ("no way on", [("HANDED-BACK", "M"), ("HANDED-BACK.2", "S")]))
        self.assertEqual(self.owners_word("HANDED-BACK.2", "Cancel it", {"agent a7": "ended"}), "another line")
        self.assertEqual((self.ends("HANDED-BACK"), self.now), ("g", before))
        with self.assertRaisesRegex(AssertionError, "a line forbids the cancel line"):       # wrong version: the line of the newest does not count
            self.owners_word("HANDED-BACK.2", "Cancel it", {"agent a7": "ended"}, self.wrong("Each line that forbids is printed by the call for an older marker and says", "A line that forbids says"))
        sentence = re.search(r"If a line still forbids, and .*? the owner is told each line\.", self.WHOLE_PAGE)[0]
        self.assertEqual(self.way(self.wrong(sentence)), ("", []))        # wrong version: the page says nothing of it
        # what the page let through before goes on: case 2, for a good stop line that shows a7 interrupted
        self.hand_backs(("HANDED-BACK.2", 2, self.A7, "10:10 L1 stopped; a7 interrupted"), ("HANDED-BACK", 12, (), "10:20 L1 stopped"))
        self.assertEqual(self.way(), ("the step of case 2 or 3 below", []))
        self.assertEqual(self.way(self.wrong(", nor the step of case 2 or 3 below"))[0], "no way on")      # wrong version: it is refused
        self.assertEqual(self.main_step(), "write")
        self.assertIn("\n%s\n" % self.CUT_LINE, self.text("log.md"))
        self.assertEqual(self.take_over(self.newest(), {}), ("start", "HANDED-BACK.12"))
        # and the wait for an agent that runs against its stop line
        self.fa2()
        self.now["inbox.md"], self.true = (self.text("inbox.md").replace("a7 running", "a7 finished before the stop"), -5), {"a7": "running"}
        self.assertEqual((self.way(), self.owners_word("HANDED-BACK.12", "Cancel it", {"agent a7": "running"})), (("a wait", []), "the wait"))
        self.assertEqual(self.way(self.wrong("neither a wait, nor these", "neither these"))[0], "no way on")

    def test_a_late_file_of_an_older_marker_outlives_the_owners_decision(self):
        # Row 33 with `new.txt` between the two markers: only the call for `.2` names it, and once `.2` is cancelled no call does.
        lost, line = "a late file is lost at the start", "- Late file: new.txt"
        for what, latest, old in (
                ("`stop failed`", self.FAILED, ""), ("no stop line", None, ""), ("dropped at the owner's decision", None, ", also when the owner decides on a marker in between"),
                ("kept with no number", None, ", with the number of the hand-back"), ("handed on with no number", None, ", with that number,"),
                ("below the line of another hand-back", None, " below a `- Correction:` line for that hand-back")):
            with self.subTest(what=what):
                page = self.wrong(old) if old else None
                self.no_success(latest, (), {"new.txt": ("x\n", -85)})
                self.assertNotIn("new.txt", self.ask("HANDED-BACK", {}))
                self.assertEqual(self.take_over("HANDED-BACK", {}), ("look", "write"))
                self.assertEqual(self.owners_word("HANDED-BACK.2", "Cancel it", {}, page), "written")
                self.assertEqual(self.late_files, [(line, 2)])
                self.assertNotIn("new.txt", "".join(self.all_calls().values()))
                if old:
                    with self.assertRaisesRegex(AssertionError, lost):
                        self.take_over("HANDED-BACK", {}, page=page, decided=True)
                    continue
                self.assertEqual(self.take_over("HANDED-BACK", {}, decided=True), ("start", "HANDED-BACK.12"))
                self.assert_late(line, 2)

    def assert_late(self, line, number):
        """The one entry that holds the line has the correction line of that hand-back."""
        self.assertEqual([[x for x in e.split("\n") if x == line or x.startswith("- Correction:")] for e in self.text("log.md").split("\n## ") if line in e], [[self.correction_of(number), line]])

    def test_a_late_file_that_comes_after_the_owners_word_is_kept(self):
        # Only the calls directly before the write name `late.txt`. Wrong version: what they print is not kept.
        line, keep = "- Late file: late.txt", ", and keep each `- Late file` line that these calls print, as said below"
        newest = ("HANDED-BACK.12", 12, (), "10:20 L1 stopped")

        def late():
            self.now["late.txt"] = ("x\n", -85)

        def without_b8():
            self.hand_backs(("HANDED-BACK.2", 2, self.B8, "10:10 L1 stopped"), newest, log=[self.correction_of(12)])

        def failed():
            self.hand_backs(("HANDED-BACK.2", 2, (), None), newest, log=[self.correction_of(12)])
            self.now["inbox.md"] = (self.FAILED + self.text("inbox.md"), -5)
        for what, make, who in (("`stop failed`", failed, {}), ("a success line that leaves b8 out", without_b8, {"agent b8": "ended"})):
            with self.subTest(what=what):
                make()
                self.true, self.clock = {"b8": "ended"}, "10:40"
                self.assertEqual(self.owners_word("HANDED-BACK.2", "Cancel it", who, between=late), "written")
                self.assertNotIn("late.txt", "".join(self.all_calls().values()))
                self.assertEqual(self.take_over("HANDED-BACK.12", {}, decided=True), ("start", "HANDED-BACK.12"))
                self.assert_late(line, 2)
                make()
                page = self.wrong(keep)
                self.assertEqual(self.owners_word("HANDED-BACK.2", "Cancel it", who, page, late), "written")
                with self.assertRaisesRegex(AssertionError, "a late file is lost at the start"):
                    self.take_over("HANDED-BACK.12", {}, page=page, decided=True)

    def test_a_late_file_before_the_stop_line_of_case_3_is_kept(self):
        # The stop line of case 3 goes through the same calls. The marker is renamed and has its correction entry; after the good stop `check` says YES and names no file.
        while_, line = "is missing or is no success", "- Late file: new.txt"
        for what, agents, stop, narrow in (("no stop line", (), "", "is `stop failed`"), ("`stop failed`", (), "stop failed 12: 2026-12-22 10:20 L1 running\n", "is missing"),
                                           ("a success line that leaves b8 out", self.B8, "old lead stopped 12: 2026-12-22 10:20 L1 stopped\n", "is missing or is `stop failed`")):
            for page in (None, self.wrong(while_, narrow)):
                with self.subTest(what=what, wrong=bool(page)):
                    self.hand_backs(("HANDED-BACK.12", 12, agents, None), log=[self.correction_of(12)])
                    self.now.update({"inbox.md": (stop, -5), "new.txt": ("x\n", 0), "b8.txt": ("B\n", "10:14"), "b8.txt.exit": ("0\n", "10:15")})
                    self.true, self.clock, self.old_lead, self.lost = {"b8": "ended"}, "10:40", "ended", []
                    self.assertEqual((self.main_step(page), self.lost), ("stop line", []))
                    self.assertNotIn("new.txt", self.ask("HANDED-BACK.12", self.truth_for("HANDED-BACK.12")))
                    go = functools.partial(self.take_over, "HANDED-BACK.12", {}, page=page, decided=True)
                    if page:
                        with self.assertRaisesRegex(AssertionError, "a late file is lost at the start"):
                            go()
                    else:
                        self.assertEqual(go(), ("start", "HANDED-BACK.12"))
                        self.assert_late(line, 12)

    def test_a_cancel_line_between_the_correction_and_the_rename_reaches_the_start(self):
        self.fa2()
        self.assertEqual(self.take_over("HANDED-BACK", {"a7": "running"}, events={"write": self.ends_now()}), ("look", "rename"))
        self.assertIn("\n%s\n" % self.correction_of(14), self.text("log.md"))
        self.assertEqual(self.owners_word("HANDED-BACK.12", "Cancel it", {"agent a7": "ended"}), "written")
        self.assertEqual(self.take_over("HANDED-BACK", {}, decided=True), ("start", "HANDED-BACK.14"))
        log = self.text("log.md")
        self.assertLess(log.index(self.correction_of(14)), log.index("- Cancelled: HANDED-BACK.12"))
        self.assertLess(log.index("- Cancelled: HANDED-BACK.12"), log.index("- Result: pass - renamed"))

    def test_the_example_of_an_older_agent_that_no_line_names(self):
        # The page names one folder. Wrong versions: one of its facts left out; there is then a folder that fits, and a call names the agent.
        ran = "a7 running"
        sentence = ("- for example: an older marker alone lists an agent, its only stop line shows the agent running, there is no `.exit` file, and the agent still runs. "
                    "No line names it.")
        part = self.WHOLE_PAGE.partition("What these lines do not see:")[2].partition(" No line names it.")[0]
        for left_out, stops, code, true, both in (
                ("", (ran,), None, "running", False), ("an older marker alone lists", (ran,), None, "running", True), ("its only stop line", ("a7 unknown before and after", ran), None, "running", False),
                ("shows the agent running", ("a7 finished before the stop",), None, "running", False), ("there is no `.exit` file", (ran,), "10:25", "running", False),
                ("the agent still runs", (ran,), None, "ended", False)):
            with self.subTest(left_out=left_out):
                self.assertIn(left_out, sentence)
                self.hand_backs(("HANDED-BACK.12", 12, self.A7, "\nold lead stopped 12: 2026-12-22 ".join("10:2%d L1 stopped; %s" % x for x in enumerate(stops))),
                                ("HANDED-BACK", 14, self.A7 if both else (), "10:30 L1 stopped" + "; a7 interrupted" * both))
                self.now.update({"a7.txt": ("A\n", code), "a7.txt.exit": ("0\n", code)} if code else {})
                self.true = {"a7": true}
                named = [m for m, out in self.all_calls().items() if re.search(r"^(?!Marker).*\ba7\b", out, re.M)]
                self.assertEqual(bool(named), bool(left_out))
                self.assertTrue(not named or left_out in part, "the page says of this folder that no line names the agent")
                self.assertEqual(self.take_over("HANDED-BACK", {"a7": true})[0] == "start", not left_out)
                if left_out == "its only stop line":      # it is the call for the newest that names it and forbids
                    self.assertEqual((named[0], {self.kind(line) for line in self.forbids("HANDED-BACK", self.truth_for("HANDED-BACK"))}), ("HANDED-BACK", {"M"}))
        self.assertEqual(self.WHOLE_PAGE.count(sentence), 1)

    def test_the_changelog_names_one_older_agent_that_stops_the_lead(self):
        # Wrong versions: with no word of an answer file, or of what the stop line shows; both controls give a start.
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("Example: an older marker alone lists an agent with an answer file, its only stop line shows the agent running, and the agent ended with no `.exit` file. "
                      "Before, the next lead made no such call: `check` for the newest marker says `YES` there and names no agent. Such a folder now sends the next lead to the main session.", text)
        self.assertNotIn("If such a call says to write or rename nothing", text)        # wrong version: step 2 takes out `call check without --marker first`
        for what, agents, shown, log, end in (("the example", self.A7, "running", (), ("look", "write")), ("no answer file", ("a7: no file",), "running", (), ("start", "HANDED-BACK.14")),
                                              ("cut off and settled", self.A7, "interrupted", (self.CUT_LINE,), ("start", "HANDED-BACK.14"))):
            with self.subTest(what=what):
                self.hand_backs(("HANDED-BACK.12", 12, agents, "10:20 L1 stopped; a7 " + shown), ("HANDED-BACK", 14, (), "10:30 L1 stopped"), log=log)
                if what == "the example":
                    out = self.ask("HANDED-BACK", {})
                    self.assertIn("next lead can work: YES", out)
                    self.assertNotRegex(out, r"\ba7\b")
                self.assertEqual(self.take_over("HANDED-BACK", {}), end)

    def test_a_cancelled_marker_is_still_judged_when_it_is_called(self):
        # No call for the marker is asked for any more, but one that is made still judges it. Wrong version: no later call judges a cancelled marker.
        self.assertNotIn("No later call judges", self.PAGE)
        self.fa2()
        self.true = {"a7": "ended"}
        self.assertTrue(any(re.search(r"\ba7\b", self.ask(m, tasks)) for m, tasks in self.calls()))
        self.add("- Cancelled: HANDED-BACK.12")
        self.assertNotIn("HANDED-BACK.12", [m for m, _ in self.calls()])
        with mock.patch.object(self, "ask", side_effect=self.ask) as asked:
            self.assertEqual(self.against("HANDED-BACK", *self.looks(self.STEP_2)[1:]), [])
        self.assertEqual(asked.mock_calls, [])
        self.assertFalse(any(re.search(r"\ba7\b", self.ask(m, tasks)) for m, tasks in self.calls()))
        self.assertRegex(self.ask("HANDED-BACK.12", {"a7": "ended"}), r"\ba7\b")
        self.hand_backs(("HANDED-BACK.12", 12, self.A7, "10:20 L1 stopped; a7 interrupted"))
        self.now["HANDED-BACK"] = self.now["HANDED-BACK.12"]
        self.add("- Cancelled: HANDED-BACK", "- Cancelled: HANDED-BACK.12")
        out = self.ask("HANDED-BACK", {"a7": "ended"})
        self.assertIn("next lead can work: NO", out)
        self.assertIn("agent a7: `interrupted` in stop line 1, not settled", out)

    def stop_again(self, was=""):
        """After the rename the old lead writes a file, and that is recorded; then the good stop. WAS: the state of a7 in the first line."""
        def failed():
            self.now["new.txt"] = ("x\n", 0)
            self.now["inbox.md"] = (self.text("inbox.md") + "stop failed 12: 2026-12-22 10:30 L1 running%s\n" % (was and "; a7 " + was), -5)

        def good():
            self.true["a7"] = "ended"
            self.now["inbox.md"] = (self.text("inbox.md") + "old lead stopped 12: 2026-12-22 10:35 L1 stopped%s\n" % (was and "; a7 interrupted"), -5)
        return failed, good

    def test_an_older_agent_that_runs_against_its_stop_line_ends_with_the_agent(self):
        # The other way round: the stop line of .12 shows a7 ended and it still runs. No write ends that, the end of a7 does.
        self.fa2()
        self.now["inbox.md"] = (self.text("inbox.md").replace("a7 running", "a7 finished before the stop"), -5)
        self.now.update({"a7.txt": ("A\n", "10:14"), "a7.txt.exit": ("0\n", "10:15")})
        self.assertEqual(self.take_over("HANDED-BACK", {"a7": "running"}), ("look", "write"))
        self.assertEqual({self.kind(line) for _, line in self.seen}, {"C"})
        self.assertEqual(self.take_over("HANDED-BACK", {"a7": "ended"}), ("start", "HANDED-BACK.14"))

    def test_a_late_file_under_a_failed_stop_reaches_the_log(self):
        # AS4: the rename is permitted, a late file, `stop failed`, the next good stop; with a7, which that stop cuts off, its line goes first and alone.
        line, settled = "- Late file: new.txt", self.CUT_LINE.replace("line 1", "line 3")
        lost, first = "a late file is lost at the start", "check orders another line first, alone in its entry"
        give = " Give it to the next lead, with that number, in your message after the success line, or with its brief if it starts later."
        for what, old, new, why in (
                ("the page", "", "", ""), ("nobody keeps it", "copy it word for word into your own notes, beside the saved pair, with the number of the hand-back.", "", lost),
                ("nobody hands it on", give, "", lost), ("told not to hand it on", give, give.replace("Give", "Do not give"), lost),
                ("nobody writes it", "the next lead writes the late line below", "the next lead reads the late line below", lost),
                ("the late line first", "A line that `check` orders alone in an entry goes first.", "The late line goes first.", first)):
            for agents in ((), self.A7):
                if why == first and not agents:
                    continue
                with self.subTest(what=what, agents=agents):
                    self.assertEqual(self.WHOLE_PAGE.count(old) == 1, bool(old))
                    self.hand_backs(("HANDED-BACK", 12, agents, "10:20 L1 stopped" + "; a7 running" * bool(agents)))
                    failed, good = self.stop_again("running" * bool(agents))
                    go = functools.partial(self.take_over, "HANDED-BACK", {"a7": "running"}, page=self.WHOLE_PAGE.replace(old, new) if old else None,
                                           events={"result": failed}, stop_again=good)
                    if why:
                        with self.assertRaisesRegex(AssertionError, why):
                            go()
                    else:
                        self.assertEqual((go(), self.trail), (("start", "HANDED-BACK.12"), ["write", "rename", "result", *["write"] * (1 + bool(agents)), "start"]))
                        entries = [e.split("\n") for e in self.text("log.md").split("\n## ")]
                        head = "- Correction: written after hand-back 12, writer not known"
                        self.assertEqual([[x for x in e if x in (line, settled, head)] for e in entries[-1 - bool(agents):]], [[settled]] * bool(agents) + [[head, line]])
                    if why == first:
                        continue
                    self.assertEqual(self.text("log.md").count("\n%s\n" % line), int(not why))
                    self.assertEqual(self.late_files, [(line, 12)])       # the call under `stop failed` named it
                    out = self.ask("HANDED-BACK.12", self.truth_for("HANDED-BACK.12"))
                    self.assertIn("next lead can work: YES", out)       # with the line and without it: no tool asks for it
                    self.assertNotIn("new.txt", out)
        # the page's example has no agent: with a7, after the good stop and before the line on it, the answer is NO
        self.assertIn("Example: a marker with no agents is renamed and has its correction entry, then `new.txt` is written and a stop fails, and the next stop is good. `check` then says "
                      "`YES`, does not name `new.txt` and asks for no line on it. A file that is written still later is not named there either.", self.PAGE)
        self.hand_backs(("HANDED-BACK.12", 12, (), "10:20 L1 stopped"), log=[self.correction_of(12)])
        for step in self.stop_again():
            step()
        for name in ("new.txt", "later.txt"):
            self.now[name] = ("x\n", 1)
            out = self.ask("HANDED-BACK.12", {})
            self.assertIn("next lead can work: YES", out)
            self.assertEqual((self.to_do(out), name in out), ([], False))
        self.hand_backs(("HANDED-BACK.12", 12, self.A7, "10:20 L1 stopped; a7 running"), log=["- Correction: written after hand-back 12, writer not known"])
        for step in self.stop_again("running"):
            step()
        out = self.ask("HANDED-BACK.12", {"a7": "ended"})
        self.assertIn("next lead can work: NO", out)
        self.assertEqual([line for _, _, line in self.to_do(out)], [settled])
        # wrong version: the late line below the correction line of another hand-back
        self.hand_backs(("HANDED-BACK", 12, (), "10:20 L1 stopped"))
        failed, good = self.stop_again()
        real = self.correction
        with mock.patch.object(self, "correction", lambda name: real(name).replace("12", "99" if "stop failed" in self.text("inbox.md") else "12")):
            with self.assertRaisesRegex(AssertionError, lost):
                self.take_over("HANDED-BACK", {}, events={"result": failed}, stop_again=good)
        self.assertIn("each `- Late` line that `check` prints or that the main session hands on.", (ROOT / "kit" / "skills" / "handover.md").read_text(encoding="utf-8"))

    def test_a_late_file_before_the_rename_is_written_once(self):
        # The late line is handed on, and `check` prints it as well: one entry holds it. A file that is written after the last call is named before the rename only.
        self.hand_backs(("HANDED-BACK", 12, (), None))
        failed, good = self.stop_again()
        failed()
        self.assertEqual((self.take_over("HANDED-BACK", {}, stop_again=good), self.trail), (("start", "HANDED-BACK.12"), ["write", "rename", "result", "start"]))
        self.assertEqual(self.text("log.md").count("\n- Late file: new.txt\n"), 1)
        self.now["two.txt"] = ("x\n", 1)
        self.assertNotIn("two.txt", self.ask("HANDED-BACK.12", {}))
        self.now["HANDED-BACK"] = self.now.pop("HANDED-BACK.12")
        self.assertIn("- Late file: two.txt", self.ask("HANDED-BACK", {}))

    def test_an_open_line_is_of_one_marker_one_agent_and_one_stop_line(self):
        # AS15. Wrong version: keyed by the agent alone, or with no marker, so one settlement stands for two.
        line = self.CUT_LINE.replace("a7", "b8")
        for logged in ((), (1,), (2,), (1, 2)):
            with self.subTest(logged=logged):
                self.true = {"b8": "ended"}
                self.hand_backs(("HANDED-BACK.2", 2, self.B8, "10:10 L1 stopped; b8 interrupted\nold lead stopped 2: 2026-12-22 10:12 L1 stopped; b8 interrupted"),
                                ("HANDED-BACK", 12, (), "10:20 L1 stopped"), log=[line.replace("line 1", "line %d" % k) for k in logged])
                left = {("HANDED-BACK.2", "b8", str(k)) for k in (1, 2) if k not in logged}
                self.assertEqual(self.obligations(), left)
                self.assertEqual(self.take_over("HANDED-BACK", {})[0], "M" if left else "start")
        self.hand_backs(("HANDED-BACK.2", 2, self.B8, "10:10 L1 stopped; b8 interrupted"), ("HANDED-BACK", 12, self.B8, "10:20 L1 stopped; b8 interrupted"))
        both = {(m, "b8", "1") for m in ("HANDED-BACK", "HANDED-BACK.2")}
        self.assertEqual(self.obligations(), both)
        self.add(line)      # it stands below the newest hand-back, so it is of that one alone
        self.assertEqual(self.obligations(), {("HANDED-BACK.2", "b8", "1")})
        self.assertEqual(self.take_over("HANDED-BACK", {})[0], "M")
        self.add("- Cancelled: HANDED-BACK.2")
        self.assertEqual(self.obligations(), set())

    def new_run(self, page, done, seen, order):
        """How often the work of an agent that posts is done in the end. DONE: whether it was done before the hand-back; SEEN: what a look shows;
        ORDER: what `brief` or `check` prints, None if it orders nothing."""
        rule = re.search(r"An agent or a wrapper that writes, pushes, posts or pays is not run again before its work has been looked for: (.*?decides before any run\.)(.*)", page)
        if rule:
            self.assertIn("If all of it is there, it is not run again, and the log says what was found. If none of it is there, the usual rules hold. If only a part "
                          "is there, or it cannot be seen whether the work was done, the main session decides before any run.", rule[1])
        holds = rule and (order is None or rule[2].startswith(" It holds also where `brief` or `check` prints `recover:` or orders a new start."))
        step = {"all": "log", "none": "run"}.get(seen, "main session") if holds else "run"
        return step, done + (step == "run")

    def test_the_work_of_an_agent_that_posts_is_looked_for_before_a_new_run(self):
        # Row 60: a7 posts and was cut off. `check` says YES with `recover:` above it, `brief` orders a new start. Wrong version: it is run at once.
        self.hand_backs(("HANDED-BACK", 12, self.A7, "10:20 L1 stopped; a7 interrupted"))
        order = self.tmp / "project"
        order.mkdir()
        (order / "kumite.json").write_text('{"roles": {"lead": "model-x"}}')
        self.sync()
        out = run_tool("brief", "--focus", self.focus, "--saved", self.pair, "--harness", "claude-code", "--kit-root", ROOT, "--project-dir", order, "--task", "a7=ended")[1]
        self.assertRegex(out, "recover: a7.*start it again")
        self.assertEqual(self.take_over("HANDED-BACK", {}), ("start", "HANDED-BACK.12"))
        out = self.ask("HANDED-BACK.12", {"a7": "ended"})
        self.assertIn("next lead can work: YES", out)
        self.assertIn("  recover: a7", out)
        for done, seen, step in ((1, "all", "log"), (0, "none", "run"), (1, "a part", "main session"), (1, "not to be seen", "main session"), (0, "not to be seen", "main session")):
            for order in (None, "recover:", "start it again"):      # the last two as `check` and `brief` print them above
                with self.subTest(done=done, seen=seen, order=order):
                    self.assertEqual(self.new_run(self.WHOLE_PAGE, done, seen, order)[0], step)
                    self.assertLessEqual(self.new_run(self.WHOLE_PAGE, done, seen, order)[1], 1)
        self.assertEqual(self.new_run(self.WHOLE_PAGE.replace("is not run again before its work has been looked for", "is run again"), 1, "all", None), ("run", 2))
        for new in ("", "It does not hold where"):      # wrong version: an ordered start is exempt
            page = self.WHOLE_PAGE.replace("It holds also where", new)
            self.assertEqual([self.new_run(page, 1, "all", order) for order in (None, "recover:")], [("log", 1), ("run", 2)])

    def test_a_run_that_a_later_lead_started_again_is_not_started_a_third_time(self):
        # `check` for `.12` still prints `recover:` for a7 after a later lead ran it again as a7-2. Wrong version: the look in `log.md` has no consequence.
        self.hand_backs(("HANDED-BACK.12", 12, self.A7, "10:20 L1 stopped; a7 interrupted"), ("HANDED-BACK", 14, (), "10:30 L1 stopped"), log=[self.CUT_LINE, "- Started: a7-2, for a7"])
        out = self.ask("HANDED-BACK.12", {"a7": "ended"})
        self.assertIn("  recover: a7", out)
        self.assertNotIn("a7-2", out)
        rule = "Before a new start for an older marker's agent, read in `log.md` whether a later lead ran it again already: if so, it is not started again."

        def runs(page):
            return 1 + (rule not in page or "\n- Started: a7-2, for a7\n" not in self.text("log.md"))
        self.assertEqual((runs(self.WHOLE_PAGE), runs(self.WHOLE_PAGE.replace("already: if so, it is not started again.", "already."))), (1, 2))

    def test_what_saved_says_and_what_a_late_line_and_a_charter_do_not(self):
        # docs/not-verified.md, "handover": what `check` accepts, one agent and one stop line; the page defines nothing more of it.
        self.assertIn("`saved` says only what `check` accepted, not that the answer is whole or true.", (ROOT / "docs" / "not-verified.md").read_text(encoding="utf-8"))
        for what, text, code, when, saved in (("saved", "A\n", "0", "10:15", True), ("124", "A\n", "124", "10:15", False), ("137", "A\n", "137", "10:15", False),
                                              ("no number", "A\n", "x", "10:15", False), ("later than the line", "A\n", "0", "10:25", False), ("empty", "", "0", "10:15", False)):
            with self.subTest(what=what):
                self.hand_backs(("HANDED-BACK", 12, self.A7, "10:20 L1 stopped; a7 finished before the stop"))
                self.now.update({"a7.txt": (text, when), "a7.txt.exit": (code + "\n", when)})
                self.true = {"a7": "ended"}
                self.assertEqual(bool(self.counted()), saved)
        self.hand_backs(("HANDED-BACK", 12, (), "10:20 L1 stopped"), log=[self.correction_of(12), ])
        self.now.update({"new.txt": ("x\n", 0), "charter.md": ("# A\n", -100)})
        self.assertIn("- Late file: new.txt", self.ask("HANDED-BACK", {}))
        self.add(self.correction_of(12), "- Late file: new.txt")
        out = self.ask("HANDED-BACK", {})
        self.assertEqual(self.kind(out), "RENAME")
        self.now.update({"new.txt": ("other\n", 1), "charter.md": ("# B\n", -99)})        # the name only; no tool compares the charter
        self.assertEqual(self.ask("HANDED-BACK", {}), out)

    def test_known_limit_an_answer_that_is_replaced_still_counts_as_saved(self):
        # Row 47 in the plain spelling: a limit that docs/not-verified.md names, not a rule. If this test fails, the limit is gone: change that text.
        self.hand_backs(("HANDED-BACK", 12, self.A7, "10:20 L1 stopped; a7 finished before the stop"), log=["- Correction: written after hand-back 12, writer not known"])
        self.now.update({"a7.txt": ("A\n", "10:14"), "a7.txt.exit": ("0\n", "10:15")})
        self.true, outs = {"a7": "ended"}, []
        for answer in (("A\n", "10:14"), ("B\n", 0)):
            self.now["a7.txt"] = answer
            outs.append(self.ask("HANDED-BACK", {"a7": "ended"}))
            self.assertEqual((self.kind(outs[-1]), self.counted()), ("RENAME", {("HANDED-BACK", "a7")}))
        self.assertEqual(*outs)
        text = (ROOT / "docs" / "not-verified.md").read_text(encoding="utf-8").partition("\n## handover\n")[2].partition("\n## ")[0]
        self.assertIn("An answer that is replaced after its `.exit` and its correction entry still counts as saved.", text)

    # -- case 1: what each answer of the owner leads to
    def conflict(self, first, second):
        """Two hand-backs of one entry; only the second one lists a7."""
        self.hand_backs((second, 12, self.A7, "10:20 L1 stopped; a7 finished before the stop"), log=["- Correction: written after hand-back 12, writer not known"])
        self.now.update({"a7.txt": ("A\n", "10:14"), "a7.txt.exit": ("0\n", "10:15")})
        self.put_in(first, 12, self.text("log.md").partition("\n## 13 ")[0], ())
        self.true, self.clock, self.old_lead = {"a7": "ended"}, "10:40", "ended"

    def test_no_answer_that_one_marker_is_right_permits_a_step(self):
        self.assertIn("\"This one is right.\" There is no permitted way on from here, in the tool or on this page.", self.PAGE)
        bare, plain, zero = "HANDED-BACK", "HANDED-BACK.12", "HANDED-BACK.012"
        for first, right, now, cut, moved in (
                (bare, bare, "T", "T", "T"), (bare, plain, "T", "T", "exit 2"),       # what `check` prints now, with the other cancelled, and that one moved away
                (zero, zero, "YES", "YES", "YES"), (zero, plain, "YES", "YES", "YES")):
            other = plain if right != plain else first
            with self.subTest(first=first, right=right):
                self.conflict(first, plain)

                def says():
                    name = self.newest() if bare not in self.now else bare
                    out = self.ask(name, self.truth_for(name))
                    return "exit 2" if self.codes[self.key] == 2 else {"T": "T", "N": "YES"}[self.kind(out)]
                self.assertEqual((self.first_case(right), says()), (True, now))
                self.add("- Cancelled: " + other)
                self.assertEqual((self.first_case(right), says()), (True, cut))
                for start in self.markers():
                    out = self.ask(start, self.truth_for(start))
                    self.assertEqual(self.passage(self.kind(out), out, start, set()), ("owner", "1"))
                self.now["old-a"] = self.now.pop(other)
                self.assertEqual(says(), moved)

    def later_calls(self):
        """The next hand-back, stopped and corrected: all that the calls for each marker that is not cancelled print."""
        log = self.text("log.md") + "\n## 16 - 2026-12-22 10:50\n\n" + HAND_BACK + "\n"
        self.now["log.md"] = (log, 0)
        self.now["HANDED-BACK"] = (self.mark_text(number=16, count=log.count("\n"), digest=sha(log)), 0)
        self.now["inbox.md"] = (self.text("inbox.md") + "old lead stopped 16: 2026-12-22 10:55 L1 stopped\n", 0)
        self.add("- Correction: written after hand-back 16, writer not known")
        return self.all_calls()

    def all_calls(self):
        return {m: self.ask(m, self.truth_for(m)) for m in self.markers() if not cancels(m, self.text("log.md"))}

    def test_cancelling_both_markers_hides_what_only_they_showed(self):
        self.assertIn("\"Cancel both.\" This is not safe: never offer it.", self.PAGE)
        plain, zero = "HANDED-BACK.12", "HANDED-BACK.012"

        def cut_off():              # NQ6: half an answer with `.exit` 0, written after the stop
            self.conflict(zero, plain)
            self.now["inbox.md"] = (self.text("inbox.md").replace("finished before the stop", "interrupted"), -5)
            self.now["a7.txt.exit"] = ("0\n", "10:21")
            return "agent a7: `interrupted` in stop line 1, not settled"

        def changed_line():         # the two mark the log with FAIL and with PASS
            self.hand_backs((plain, 12, (), "10:20 L1 stopped"))
            log = self.text("log.md").replace("\n## 12 ", "\n## 2 - 2026-12-22 10:02\n\n- Done: PASS\n\n## 12 ")
            for name, text in ((plain, log), (zero, log.replace("PASS", "FAIL - blocker"))):
                self.put_in(name, 12, text, ())
            first = log.partition("\n## 2 ")[0]
            self.now["log.md"], self.pair = (log, 0), "%d:%s" % (first.count("\n"), sha(first + "\n" * (not first.endswith("\n"))))
            return "do not have the marker's sha256"
        for what, make in (("half an answer", cut_off), ("a changed line of the log", changed_line)):
            with self.subTest(what=what):
                shows = make()
                self.true = {"a7": "ended"}
                self.assertTrue(any(shows in out for out in self.all_calls().values()), self.all_calls())
                self.add("- Cancelled: " + plain, "- Cancelled: " + zero)
                later = self.later_calls()
                self.assertEqual(list(later), ["HANDED-BACK"])
                self.assertEqual(self.kind(later["HANDED-BACK"]), "RENAME")
                self.assertIn("next lead can work: YES", later["HANDED-BACK"])
                self.assertNotRegex(later["HANDED-BACK"], "a7|do not have")
        # a saved report that was written over after both; `.2` stays
        self.hand_backs(("HANDED-BACK.2", 2, (), "10:10 L1 stopped"), ("HANDED-BACK", 12, (), "10:20 L1 stopped"))
        self.now[plain] = (self.text("HANDED-BACK").replace("Kit: 0.1.9", "Kit: 0.1.8"), -80)
        self.now["r.md"], self.true = ("other\n", 0), {}
        self.assertIn("- Late file: r.md", self.ask("HANDED-BACK", {}))
        self.now[zero] = self.now.pop("HANDED-BACK")
        self.add("- Cancelled: " + plain, "- Cancelled: " + zero)
        later = self.all_calls()
        self.assertEqual((list(later), self.kind(later["HANDED-BACK.2"])), (["HANDED-BACK.2"], "N"))
        self.assertIn("next lead can work: YES", later["HANDED-BACK.2"])
        self.assertNotIn("r.md", later["HANDED-BACK.2"])

    def test_i_do_not_know_is_a_state_with_a_name_and_changes_nothing(self):
        self.assertIn("\"I do not know.\" This is a state with a name, `markers not decided`, and not an end. All files stay as they are and no lead starts.", self.PAGE)
        for first in ("HANDED-BACK", "HANDED-BACK.012"):
            self.conflict(first, "HANDED-BACK.12")
            before = dict(self.now)
            for _ in range(2):          # asked again, the same: the evidence is still named
                for start in self.markers():
                    out = self.ask(start, self.truth_for(start))
                    self.assertEqual(self.passage(self.kind(out), out, start, set()), ("owner", "1"))
            self.assertEqual(self.now, before)


class Brief(Base):
    def setUp(self):
        super().setUp()
        self.kit = self.tmp / "kit"
        (self.kit / ".claude-plugin").mkdir(parents=True)
        (self.kit / ".claude-plugin" / "plugin.json").write_text('{"version": "3.2.1"}')
        self.project = self.tmp / "project"
        self.project.mkdir()
        (self.project / "kumite.json").write_text('{"roles": {"lead": "model-x"}}')
        env = {k: v for k, v in os.environ.items() if not k.startswith("KUMITE")}
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def brief(self, *argv, saved=None):
        code, out, err = run_tool("brief", "--focus", self.focus, "--saved", saved or "%d:%s" % (COUNT, sha(LOG)),
                                  "--harness", "claude-code", "--kit-root", self.kit, "--project-dir", self.project, *argv)
        self.assertNotIn(SECRET, out + err)
        self.assertNotIn(str(self.kit), out)
        return code, self.in_full(out.splitlines()), err

    def in_full(self, lines):
        """The lines with each action said in full, as `once` got them; `raw` has them as they are printed."""
        self.raw, full, found = lines, {}, []
        for line in lines:
            text, sign, action = line.rpartition(" -> ")
            label = re.fullmatch(r"\[([0-9]+)\] (.+)", action) if sign else None
            if label:
                self.assertNotIn(label.group(1), full)
                action = full[label.group(1)] = label.group(2)
            elif sign and re.fullmatch(r"as \[[0-9]+\]", action):
                action = full[action[4:-1]]
            found.append(text + sign + action)
        return found

    def start_list(self, log="log.md from line 1 on (no earlier hand-back is shown)", size=None, inbox=None, line=1):
        inbox = inbox if inbox is not None else self.inbox.stat().st_size if self.inbox.exists() else None
        size = len(LOG.encode("utf-8")) if size is None else size
        known = [n for n in (len(NEXT), size, inbox) if n is not None]
        left = "charter.md" + ("" if inbox is not None else ", inbox.md")
        return ["Read at the start, and nothing else:", "- charter.md: not readable", "- next.md: %d bytes" % len(NEXT),
                "- %s: %d bytes" % (log, size),
                "- inbox.md from line %d on: %s" % (line, "not readable" if inbox is None else "%d bytes" % inbox),
                "Total: not known: %s not readable; the others: %d bytes" % (left, sum(known)),
                "Open everything else only at the step that needs it, by range or search"]

    def facts(self, number=" 12", size=None):
        return ["Focus folder: " + str(self.focus)] \
            + ["log.md %s: %d lines, sha256 %s" % (w, COUNT, sha(LOG)) for w in ("now", "saved")] \
            + (["Marker: HANDED-BACK, entry 12"] if number else []) \
            + ["Kit: 3.2.1", "model: model-x"] + self.start_list(size=size) + [
               "Only read until the latest stop line of the marker in inbox.md is `old lead stopped%s:`; write nothing, "
               "rename nothing and start no agent before it" % number]

    def test_an_odd_result_with_no_line_feed_leaves_the_kind_of_an_agent_known(self):
        self.put_marker(self.mark_text(["agents:", "- agent a1: no file"]).replace("handed back", "handed\tback").rstrip("\n"))
        self.stop_line("a1 interrupted")
        out = self.brief("--task", "a1=ended")[1]
        self.assertIn("HANDED-BACK: marker: field Result unreadable -> " + lead_handover.ACTIONS["marker"], out)
        self.assertEqual([line for line in out if "agent a1" in line and " -> " in line],
                         ["HANDED-BACK: agent a1: `interrupted` in stop line 1, not settled in log.md -> "
                          + lead_handover.ACTIONS["unsettled"]])
        self.assertEqual(len(self.to_write("\n".join(out))), 2)

    def test_the_normal_brief(self):
        self.write("briefs/old.md", "Kit: 0.1.7\n/x/kumite/0.1.7/tools\n", -90)
        self.put_marker()
        self.assertEqual(self.brief(), (0, self.facts(), ""))
        self.assertIn("Old lead session: s-1", self.brief("--lead-session", "s-1")[1])
        self.stop_line()
        self.assertEqual(self.brief()[:2], (0, self.facts()))

    def listed(self, *argv):
        lines = self.brief(*argv)[1]
        start = lines.index("Read at the start, and nothing else:")
        return lines[start + 1:start + 6]

    def older(self, number=2, log=TWO, **kw):
        """The marker of an earlier hand-back, as its next lead renamed it, and the log with that hand-back."""
        self.write("log.md", log, -100)
        kept = TWO[:TWO.index("## 12 ")]
        kw = dict(dict(count=kept.count("\n"), digest=sha(kept)), **kw)
        self.put_marker(number=number, name="HANDED-BACK.%d" % number, **kw)

    def test_the_start_list_begins_at_the_hand_back_before_this_one(self):
        # Wrong versions: the whole log; the marker's own entry or stop line, which hides what came for the old lead.
        charter, note = "# Charter \u00e9\n", "note: read this\n"
        self.write("charter.md", charter)
        old = "old lead stopped 2: 2026-12-22 10:07 L0 stopped\n"
        self.write("inbox.md", note + old + note)
        self.older()
        log_size = len(TWO[TWO.index("## 2 "):].encode("utf-8"))
        line = TWO[:TWO.index("## 2 ")].count("\n") + 1
        want = ["- charter.md: %d bytes" % len(charter.encode("utf-8")), "- next.md: %d bytes" % len(NEXT),
                "- log.md from entry 2 (line %d) on: %d bytes" % (line, log_size),
                "- inbox.md from line 2 on: %d bytes" % len(old + note)]
        total = "Total: %d bytes" % (len(charter.encode("utf-8")) + len(NEXT) + log_size + len(old + note))
        self.assertEqual(self.listed(), want + [total])        # no marker: the last hand-back of all
        self.put_marker(count=TWO.count("\n"), digest=sha(TWO))
        self.assertEqual(self.listed(), want + [total])
        own = "old lead stopped 12: 2026-12-22 10:20 L1 stopped\n"
        self.write("inbox.md", note + old + note + own)
        self.assertEqual(self.listed()[2:4], [want[2], "- inbox.md from line 2 on: %d bytes" % len(old + note + own)])
        self.marker.rename(self.focus / "HANDED-BACK.12")       # the next lead died: it began at the hand-back 12
        self.assertIn("- inbox.md from line 4 on: %d bytes" % len(own), self.listed())
        self.assertTrue(self.listed()[2].startswith("- log.md from entry 12 "))
        self.assertEqual(self.listed("--marker", "HANDED-BACK.12")[2], want[2])

    def test_a_hand_back_that_is_not_shown_shortens_no_list(self):
        # Wrong version: any line with a number, or the last `Kit:` or marker file, is taken for the start of the old lead.
        self.put_marker()
        self.older()
        stopped = " 2026-12-22 10:07 L0 stopped"
        whole = "- log.md from line 1 on (no earlier hand-back is shown): %d bytes" % len(TWO)
        for line, shown in (("old lead stopped 2:" + stopped, False), ("stop failed 2:" + stopped, True),
                            ("old lead stopped 2: 2026-12-22 10:07 L0 running", True), ("old lead stopped 2:", True),
                            ("note: old lead stopped 2:" + stopped, True), ("old lead stopped 3:" + stopped, True),
                            ("old lead stopped 12:" + stopped, True)):
            with self.subTest(line=line):
                self.write("inbox.md", "note\n" + line + "\n")
                found = self.listed()
                self.assertEqual((found[2] == whole, found[3].startswith("- inbox.md from line 1 on: ")), (shown, shown))
        self.write("inbox.md", "old lead stopped 2:" + stopped + "\n")
        self.put_marker(self.mark_text().replace("entry 12", "entry x"))       # the number of this hand-back is not known
        self.assertEqual(self.listed()[2], whole)

    def test_the_list_starts_only_at_a_proven_hand_back(self):
        # Wrong versions: the first success counts, not the newest line; the agents and pids of the marker are not compared; the
        # marker is not looked for; a hand-back before the unproven one takes its place; the marker is not held against the log:
        # its count, its sha256, or the Intent that closed it.
        lead, bad = "old lead stopped 2: 2026-12-22 10:07 L0 stopped", "stop failed 2: 2026-12-22 10:08 L0 running"
        agent, pid = "; a1 finished before the stop", "; pid 7 finished before the stop"
        at = TWO.index(HAND_BACK)
        other = TWO[:at] + HAND_BACK.replace("write HANDED-BACK", "git status") + TWO[at + len(HAND_BACK):]
        good = TWO.replace("(intent 1)\n", "(intent 1) \n")       # other bytes, the same Intent, its own true hash
        lists = dict(agents=("agents:", "- agent a1: no file"), processes=("processes:", "- pid 7: c | o"))
        cases = [({}, [lead], True), ({}, [lead, bad], False), ({}, [bad, lead], True), (lists, [lead + agent + pid], True),
                 (lists, [lead + agent], False), (lists, [lead + pid], False), (lists, [lead + agent + pid, lead], False),
                 (dict(count=TWO.count("\n")), [lead], False), (dict(count=8), [lead], False), (dict(digest=sha("x")), [lead], False),
                 (dict(count=TWO.count("\n"), digest=sha(TWO)), [lead], False),       # a true hash, but entry 12 is the last one
                 (dict(log=other, digest=sha(other[:other.index("## 12 ")])), [lead], False),
                 (dict(log=good, digest=sha(good[:good.index("## 12 ")])), [lead], True),
                 (dict(result="Result: handed back | new files: as listed (intent 1)"), [lead], False),
                 (dict(count=TWO[:at].count("\n"), digest=sha(TWO[:at])), [lead], False),      # its Intent stands below the count
                 (dict(count=TWO[:at].count("\n") + 1, digest=sha(TWO[:at] + HAND_BACK + "\n")), [lead], True),
                 (dict(agents=()), [lead], False), (dict(agents=("agents: some",)), [lead], False), (None, [lead], False),
                 ({}, [lead, "stop failed 11: 2026-12-22 10:09 L1 running"], False)]
        for judged in (False, True):
            for marker, lines, proven in cases:
                with self.subTest(judged=judged, marker=marker, lines=lines):
                    for path in self.focus.glob("HANDED-BACK*"):
                        path.unlink()
                    if judged:
                        self.put_marker()
                    if marker is not None:
                        self.older(**marker)
                    self.write("inbox.md", "note\n" + "\n".join(lines) + "\n")
                    self.assertEqual([p.split(" on")[0] for p in self.listed()[2:4]],
                                     ["- log.md from entry 2 (line 8)", "- inbox.md from line 2"] if proven
                                     else ["- log.md from line 1", "- inbox.md from line 1"])
        self.older()
        self.write("inbox.md", lead + "\n")
        self.older(11)      # a later hand-back with no stop line: not proven, unless it was cancelled
        self.assertIn("from line 1 on", self.listed()[2])
        self.append(entry(13, "- Cancelled: HANDED-BACK.11"))
        self.assertIn("from entry 2 ", self.listed()[2])

    def test_the_inbox_is_read_once(self):
        # Wrong version: a line that comes between two readings is in the size and not in the answer.
        real, seen = lead_handover.read_text, []

        def reading(path):
            text = real(path)
            if str(path).endswith("inbox.md"):
                seen.append(path)
                self.write("inbox.md", text + "stop failed 12: 2026-12-22 10:30 L1 running\n")
            return text
        for marker in (False, True):
            if marker:
                self.put_marker()
            self.write("inbox.md", "old lead stopped 12: 2026-12-22 10:20 L1 stopped\n")
            size = self.inbox.stat().st_size
            with self.subTest(marker=marker), mock.patch.object(lead_handover, "read_text", reading):
                self.assertEqual(self.listed()[3], "- inbox.md from line 1 on: %d bytes" % size)
                self.assertEqual(len(seen), 1)
            seen.clear()

    def test_the_words_on_a_marker_that_cannot_be_read_are_said_once(self):
        self.put_marker("Kit: 0.1.9\n")
        self.brief()
        lines = [line for line in self.raw if line.startswith("marker: field ")]
        self.assertEqual([lead_handover.READ_MARKER in line for line in lines], [True, False, False])
        self.assertEqual([line.split(":")[1] for line in lines], [" field %s missing" % name for name in WAITS])

    def test_a_size_that_cannot_be_read_is_said(self):
        # Wrong versions: the line left out, 0 bytes, or a total that hides it.
        self.write("charter.md", "")
        self.write("inbox.md", "x\n")
        self.assertEqual(self.listed()[0], "- charter.md: 0 bytes")        # an empty file is read: 0 is its size
        self.assertEqual(self.listed()[4], "Total: %d bytes" % (len(NEXT) + len(LOG) + 2))
        for name, at in (("next.md", 1), ("inbox.md", 3)):
            path = self.focus / name
            keep = path.read_bytes()
            for spoil in (path.unlink, lambda: path.write_bytes(b"\xff\xfe"), path.mkdir):
                with self.subTest(name=name):
                    if path.exists() and spoil == path.mkdir:
                        path.unlink()
                    spoil()
                    found = self.listed()
                    self.assertTrue(found[at].endswith(": not readable"), found)
                    self.assertEqual(found[4], "Total: not known: %s not readable; the others: %d bytes"
                                     % (name, len(NEXT) + len(LOG) + 2 - len(keep)))
            path.rmdir()
            path.write_bytes(keep)

    def test_an_action_is_said_in_full_once(self):
        # Wrong version: the same paragraph for each agent.
        agents = ["a1", "a2", "a3"]
        self.put_marker(self.mark_text(["agents:"] + ["- agent %s: no file" % a for a in agents]))
        self.stop_line(*[a + " interrupted" for a in agents])
        self.write("new.md", "x")
        lines = self.brief()[1]
        raw = [line.rpartition(" -> ") for line in self.raw if " -> " in line]
        action = lead_handover.ACTIONS["unsettled"]
        self.assertEqual([a for _, _, a in raw], ["[1] " + action, "as [1]", "as [1]", lead_handover.ACTIONS["after"]])
        self.assertEqual([t.count("agent " + a) for a, (t, _, _) in zip(agents, raw)], [1, 1, 1])
        self.assertEqual(sum(line.endswith(" -> " + action) for line in lines), 3)
        self.assertEqual("\n".join(self.raw).count(action), 1)
        two = lead_handover.once(["a -> x", "b -> y", "c -> y", "d -> z", "e -> x"])
        self.assertEqual(two, ["a -> [1] x", "b -> [2] y", "c -> as [2]", "d -> z", "e -> as [1]"])

    def test_nothing_of_an_older_brief_is_printed(self):
        # Wrong version: a brief that carries on what the folder's last brief said.
        self.put_marker()
        before = self.brief()
        self.write("briefs/lead-2.md", "RULE-OF-LEAD-2\n", -90)
        self.write("briefs/lead-3.md", "RULE-OF-LEAD-3\n", -80)
        self.assertEqual(self.brief(), before)

    def test_the_brief_names_the_folder_that_was_checked(self):
        # Wrong version: abspath, which takes `link/..` for the folder of the link.
        self.put_marker()
        (self.focus / "sub").mkdir()
        (self.tmp / "link").symlink_to(self.focus / "sub")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(str(self.tmp))
        for self.focus in (self.focus, "focus", "link/.."):
            code, lines, _ = self.brief()
            self.assertEqual((code, lines[0]), (0, "Focus folder: %s" % (self.tmp / self.focus)))
            self.assertTrue(os.path.samefile(lines[0].partition(": ")[2], str(self.focus)))

    def test_the_log_now_and_the_saved_pair(self):
        self.put_marker()
        self.stop_line()
        self.append(entry(13, "- Done: written after hand-back 12"))
        self.assertEqual(self.brief()[1][0], "RECOVERY: start nothing else")
        self.write("log.md", LOG)
        more = fix(13)
        self.append(more)
        lines = self.brief(saved="2:" + sha("# Log: f\n\n"))[1]
        self.assertEqual(lines[1:3], ["log.md now: %d lines, sha256 %s" % (COUNT + more.count("\n"), sha(LOG + more)),
                                      "log.md saved: 2 lines, sha256 " + sha("# Log: f\n\n")])

    def test_the_model(self):
        self.put_marker()
        with mock.patch.object(lead_handover.reader, "resolve", return_value=None) as resolve:
            self.assertIn("model: not set for lead", self.brief()[1])
        self.assertEqual(resolve.call_args[0][:2], ("claude-code", "lead"))
        user = self.tmp / "user.json"
        user.write_text('{"harness_roles": {"claude-code": {"lead": "model-u"}}}')
        with mock.patch.dict(os.environ, {"KUMITE_MODELS_CONFIG": str(user)}):
            self.assertIn("model: model-u", self.brief()[1])
        (self.project / "kumite.json").write_text("{")
        self.assertEqual(self.brief()[:2], (2, []))
        (self.project / "kumite.json").unlink()
        (self.project / "kumite.json").mkdir()
        self.assertEqual(self.brief()[:2], (2, []))
        shutil.rmtree(str(self.project))
        self.assertEqual(self.brief()[:2], (2, []))

    def test_the_project_is_the_current_folder_by_default(self):
        self.put_marker()
        with mock.patch.object(os, "getcwd", return_value=str(self.project)):
            code, out, err = run_tool("brief", "--focus", self.focus, "--saved", "%d:%s" % (COUNT, sha(LOG)),
                                      "--harness", "claude-code", "--kit-root", self.kit)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("model: model-x", out.splitlines())

    def test_no_kit_version_and_no_ps_are_exit_2(self):
        self.put_marker(processes=["processes:", "- pid 7: c | o"])
        self.pids = {"7": ("unreadable", None)}
        code, lines, err = self.brief()
        self.assertEqual((code, lines), (2, []))
        self.assertIn("pid 7", err)
        self.pids = {}
        self.assertEqual(self.brief()[0], 0)
        (self.kit / ".claude-plugin" / "plugin.json").unlink()
        code, lines, err = self.brief()
        self.assertEqual((code, lines), (2, []))
        self.assertIn("kit version", err)

    def test_recovery_with_one_line_per_reason(self):
        self.put_marker(agents=["agents:", "- agent a1: no file", "- agent a2: a2.txt"])
        self.write("a2.txt.exit", "0")
        self.append("late\n")
        code, lines, _ = self.brief()
        self.assertEqual((code, lines[0]), (1, "RECOVERY: start nothing else"))
        self.assertIn("Kit: 3.2.1", lines)
        rest = [l for l in lines if " -> " in l]
        self.assertEqual([l.split(" -> ")[0] for l in rest], [
            "log.md: 1 lines after the marker's count: lines %d-%d"
            % (COUNT + 1, COUNT + 1), "recover: a2 ended with no valid answer",
            "HANDED-BACK: no stop line of this marker in inbox.md",
            "HANDED-BACK: log.md: lines %d-%d after the marker's count, and no correction entry" % (COUNT + 1, COUNT + 1)])
        for line, action in zip(rest, ("correction entry", "no valid review", "ask the main session",
                                       "correction entry")):
            self.assertIn(action, line.split(" -> ")[1])

    def test_every_kind_of_reason_has_an_action(self):
        kinds = set(re.findall(r'Reason\("([^"]+)"', SOURCE.read_text(encoding="utf-8")))
        self.assertLessEqual(kinds - {"done"}, set(lead_handover.ACTIONS))
        ask = ["write and start nothing", "ask the main session", "end the turn"]
        wait = ["keeps its row in next.md and its wait", "start nothing in its place"]
        log = ["log it by its line below"]
        words = {
            "hash": ["stop and tell the main session"], "marker": ask, "no stop line": ask, "stop failed": ask,
            "unreadable": wait + ["tell the main session"], "running": wait, "contrary": wait,
            "no state": ["read its state", "if it cannot be read, tell the main session"],
            "recover": ["unless the log shows it done already"] + log + [
                "once its process group has ended, start it again under a fresh tag or the next run number", "usual start rules and session limits"],
            "no review": ["`no valid review`, the usual fail"] + log, "saved": ["its answer counts"] + log,
            "wrapper runs": wait + log, "wrapper unknown": wait + ["tell the main session"] + log,
            "unlisted": ["tell the main session"],
            "unsettled": ["log its `resumed` line below and send it nothing", "ended before its final answer",
                          "by no ordinary failure",
                          "the log does not show it started again under a fresh tag or run number",
                          "log its `resume` line, resume it by its id", "log its `resumed` line if it then runs",
                          "log its `not resumed` line with the reason that holds"],
            "after": ["in one correction entry by its lines below", "never edit or remove it"]}
        self.assertEqual(set(words), set(lead_handover.ACTIONS))
        for kind, action in lead_handover.ACTIONS.items():
            with self.subTest(kind=kind):
                self.assertRegex(action, ".*".join(re.escape(w) for w in words[kind]))      # in this order
                self.assertEqual("resume it by its id" in action, kind == "unsettled")

    def test_the_action_for_each_agent_a_stop_line_shows(self):
        for agent, state, clock, answer, kind in (
                ("a2: a2.txt", "interrupted", None, "x", "recover"),
                ("a2: a2.txt", "interrupted", "10:20", "x", "recover"),
                ("a2: a2.txt", "interrupted", "10:19", "x", "saved"),
                ("a2: a2.txt", "interrupted", "10:19", "", "no review"),
                ("a2: a2.txt", "unknown before, ended after", None, "x", "recover"),
                ("a2: a2.txt", "unknown before, running after", None, "", "wrapper runs"),
                ("a2: a2.txt", "running before, unknown after", None, "", "wrapper unknown"),
                ("a2: a2.txt", "unknown before and after", None, "", "wrapper unknown"),
                ("a2: no file", "interrupted", None, "", "unsettled"),
                (None, "interrupted", None, "", "unlisted")):
            with self.subTest(agent=agent, state=state, clock=clock, answer=answer):
                for path in (self.inbox, self.focus / "a2.txt", self.focus / "a2.txt.exit"):
                    if path.exists():
                        path.unlink()
                self.put_marker(agents=["agents:", "- agent " + agent] if agent else ["agents: none"])
                if agent == "a2: a2.txt":
                    self.write("a2.txt", answer)
                if clock:
                    self.at("a2.txt.exit", "0", clock)
                self.stop_line("a2 " + state)
                code, lines, _ = self.brief()
                self.assertEqual(code, 1)
                self.assertEqual({l.split(" -> ")[1] for l in lines if " -> " in l}, {lead_handover.ACTIONS[kind]})

    def test_the_brief_never_says_that_an_answer_with_no_result_counts(self):
        self.put_marker(agents=["agents:", "- agent a2: a2.txt"])
        self.write("a2.txt", "answer")
        for state in ("interrupted", "unknown before, running after", "unknown before and after"):
            for code in NO_RESULT_CODES + OTHER_CODES:
                with self.subTest(state=state, code=code):
                    if self.inbox.exists():
                        self.inbox.unlink()
                    self.at("a2.txt.exit", code + "\n", "10:20" if "running" in state else "10:19")
                    self.stop_line("a2 " + state)
                    exit_code, lines, _ = self.brief()
                    none = code in NO_RESULT_CODES
                    kind = "recover" if none else "saved"
                    want = "run stopped at hand-back, no result: a2" if none else "not resumed a2: its answer counts"
                    self.assertEqual(exit_code, 1)
                    self.assertEqual({l.split(" -> ")[1] for l in lines if " -> " in l}, {lead_handover.ACTIONS[kind]})
                    self.assertEqual(self.to_write("\n".join(lines)), ["- Settled: %s (stop line 1)" % want])
                    self.assertEqual("its answer counts" in "\n".join(lines), not none)

    def test_every_brief_gives_the_action_of_a_run_with_no_result(self):
        self.put_marker(agents=["agents:", "- agent a2: a2.txt"])
        self.write("a2.txt", "answer")
        self.at("a2.txt.exit", "124", "10:19")
        action = lead_handover.ACTIONS["recover"]
        line = "recover: a2 ended with no result (exit 124) -> " + action
        for task in ([], ["--task", "a2=unreadable"]):
            self.assertEqual(self.brief(*task)[:2], (0, self.facts() + [line]))     # before the stop
        self.assertEqual(self.brief("--task", "a2=running")[:2], (0, self.facts()))     # it runs: nothing to start again
        self.stop_line("a2 finished before the stop")
        code, lines, _ = self.brief()
        open_line = "HANDED-BACK: agent a2: `finished before the stop` in stop line 1, not settled in log.md -> " + action
        self.assertEqual((code, lines[:-2]), (1, ["RECOVERY: start nothing else"] + self.facts() + [line, open_line]))
        self.assertEqual(self.to_write("\n".join(lines)),
                         ["- Settled: run stopped at hand-back, no result: a2 (stop line 1)"])
        self.stop_line(word="stop failed", lead="running")      # a recovery brief: no action goes against it
        for state, action in (("running", lead_handover.ACTIONS["running"]), ("unreadable", action)):
            code, lines, _ = self.brief("--task", "a2=" + state)
            self.assertEqual((code, {l.split(" -> ")[1] for l in lines if re.search(r"\ba2\b.* -> ", l)
                                     and "leaves out" not in l}), (1, {action}))

    def test_the_brief_prints_the_lines_of_check(self):
        self.put_marker(agents=["agents:", "- agent a1: a1.txt", "- agent a2: no file"])
        self.stop_line("a1 finished before the stop", "a2 interrupted")
        self.append(entry(13, "- Done: x"))
        self.write("late.md", "x")
        want = ["- Settled: run stopped at hand-back, no result: a1 (stop line 1)",
                "- Settled: resumed a2: running (stop line 1)",
                "- Correction: written after hand-back 12, writer not known", late(COUNT + 1, COUNT + 3),
                "- Late file: late.md"]
        self.assertEqual(self.to_write("\n".join(self.brief("--task", "a2=running")[1])), want)
        self.assertEqual(self.to_write(self.check("--task", "a2=running")[2]), want)
        self.append(fix(14, *want[:2] + want[3:]))
        self.assertEqual(self.check()[:2], (0, ("DONE", "YES")))
        code, lines, _ = self.brief()
        self.assertEqual((code, self.to_write("\n".join(lines))), (0, []))

    def test_the_normal_brief_prints_the_lines_of_check_too(self):
        self.put_marker(agents=["agents:", "- agent a1: a1.txt"])
        facts = self.facts() + ["recover: a1 ended with no valid answer -> " + lead_handover.ACTIONS["recover"]]
        self.assertEqual(self.brief("--task", "a1=ended")[:2], (0, facts))     # nothing to log before the stop
        self.stop_line("a1 finished before the stop")
        want = "- Settled: run stopped at hand-back, no result: a1 (stop line 1)"
        code, lines, _ = self.brief()
        open_line = ("HANDED-BACK: agent a1: `finished before the stop` in stop line 1, not settled in log.md -> "
                     + lead_handover.ACTIONS["recover"])
        facts = self.facts() + facts[-1:]       # the inbox is there now, with its size
        self.assertEqual((code, lines[:-2], self.to_write("\n".join(lines))),
                         (1, ["RECOVERY: start nothing else"] + facts + [open_line], [want]))
        checked, answers, out, _ = self.check()
        self.assertEqual((checked, answers, self.to_write(out)), (1, ("DONE", "NO"), [want]))
        self.append(entry(13, "- Settled: not resumed a1: its answer counts (stop line 1)"))
        self.assertEqual((self.next()[0], self.to_write(self.check()[2])), ("NO", [want]))
        self.append(entry(14, want))
        code, lines, _ = self.brief()
        self.assertEqual((code, lines[2:]), (0, (self.facts(size=len(self.log.read_bytes())) + facts[-1:])[2:]))

    def test_the_normal_brief_of_an_archived_marker_prints_the_line_for_a_late_file(self):
        self.put_marker(name="HANDED-BACK.12")
        self.write("late.md", "x")
        code, lines, _ = self.brief("--marker", "HANDED-BACK.12")
        want = ["- Correction: written after hand-back 12, writer not known", "- Late file: late.md"]
        self.assertEqual((code, self.to_write("\n".join(lines))), (0, want))
        self.assertEqual(self.to_write(self.check("--marker", "HANDED-BACK.12")[2]), want)

    def test_an_agent_of_an_older_form_is_never_resumed(self):
        self.put_marker(agents=["Running: a1 (writer): no file"])
        self.stop_line("a1 interrupted")
        code, lines, _ = self.brief("--task", "a1=ended")
        self.assertEqual((code, [l for l in lines if " -> " in l]), (1, [
            "HANDED-BACK: agent a1: `interrupted` -> " + lead_handover.ACTIONS["unlisted"]]))

    def test_no_stop_line_and_no_entry_for_an_agent_of_an_older_form(self):
        self.put_marker(agents=["Running: a1"], processes=["Background processes: none"])
        self.assertEqual([l for l in self.brief()[1] if re.search(r"\ba1\b", l)], [
            ask("a1", UNKNOWN) + " -> " + lead_handover.ACTIONS["unlisted"]])
        self.assertNotRegex(lead_handover.ACTIONS["unlisted"], "stop line|log|entry")

    def test_no_stop_line_for_an_agent_of_unknown_kind_that_it_leaves_out(self):
        ask, tell = lead_handover.ACTIONS["stop failed"], lead_handover.ACTIONS["unlisted"]
        whole = "HANDED-BACK: the stop of the old lead is not shown whole -> " + ask
        def left(*ids):
            return ["HANDED-BACK: agent %s: not shown as stopped -> %s" % (i, tell) for i in ids]
        pid = ["processes:", "- pid 7: c | o"]
        for agents, processes, want in (
                (["Running: a1"], ["processes: none"], [whole] + left("a1")),
                (["Running: a1", "- b2"], ["processes: none"], [whole] + left("a1", "b2")),
                (["Running: b2 x", "agents:", "- agent a1: a1.txt"], ["processes: none"], [whole] + left("a1", "b2")),
                (["Running: a1"], pid, ["HANDED-BACK: stop line 1 leaves out pid 7 -> " + ask] + left("a1")),
                # only new-form lines, but the field is unreadable
                (["agents:", "- agent a1: no file", "- agent a1: a1.txt"], ["processes: none"], [whole] + left("a1")),
                (["agents:", "- agent a1: no file", "- agent a1: a1.txt"], pid,
                 ["HANDED-BACK: stop line 1 leaves out pid 7 -> " + ask] + left("a1")),
                (["Agents:", "- agent a1: no file"], ["processes: none"], [whole] + left("a1")),
                (["agents: none"], pid + ["- pid 7: d | o"], ["HANDED-BACK: stop line 1 leaves out pid 7 -> " + ask]),
                (["agents:", "- agent a1: no file"], pid,
                 ["HANDED-BACK: stop line 1 leaves out a1, pid 7 -> " + ask])):
            with self.subTest(agents=agents, processes=processes):
                self.put_marker(agents=agents, processes=processes)
                self.write("inbox.md", "")
                self.stop_line()
                code, lines, _ = self.brief()
                self.assertEqual((code, [l for l in lines if re.search("not shown|leaves out", l)]), (1, want))

    def test_only_an_agent_that_a_new_line_names_for_sure_is_resumed_or_started_again(self):
        new, wrapper = ["agents:", "- agent a1: no file"], ["agents:", "- agent a1: a1.txt"]
        def actions(*task):
            return {l.split(" -> ")[1] for l in self.brief(*task)[1] if re.search(r"\ba1\b.* -> ", l)}
        for lists, kind in ((["Running: a1 (writer): no file"], "unlisted"), (["Running: a1 x"] + new, "unlisted"),
                            (["Running: a1 x"] + wrapper, "unlisted"), (["agents: none"], "unlisted"),
                            (new + ["Running: b2 x"], "unlisted"), (wrapper + ["Running: b2 x"], "unlisted"),
                            (new + ["- agent a1: a1.txt"], "unlisted"), (["Agents:"] + new[1:], "unlisted"),
                            (new, "unsettled"), (wrapper, "recover")):
            with self.subTest(lists=lists):
                self.put_marker(agents=lists)
                self.write("inbox.md", "")
                self.stop_line(word="stop failed", lead="running")
                if kind == "unlisted" and lists != ["agents: none"]:
                    for task in ([], ["--task", "a1=running"], ["--task", "a1=unreadable"], ["--task", "a1=ended"]):
                        self.assertLessEqual(actions(*task), {lead_handover.ACTIONS[kind]})
                    self.assertTrue(actions("--task", "a1=unreadable"))
                self.stop_line("a1 interrupted", "b2 finished before the stop")
                self.assertEqual(actions(), {lead_handover.ACTIONS[kind]})
                text = " ".join(actions())
                if kind == "unlisted":
                    self.assertIn("tell the main session", text)
                    self.assertNotRegex(text, "resume|start (it )?again")
                if kind == "unsettled":
                    self.assertIn("log its `resume` line, resume it by its id and log its `resumed` line", text)

    def test_a_failed_stop_and_an_open_older_marker_are_recovery(self):
        self.put_marker()
        self.stop_line(word="stop failed", lead="running")
        self.assertEqual(self.brief()[0], 1)
        self.stop_line()
        self.assertEqual(self.brief()[0], 0)
        self.inbox.unlink()
        self.put_marker(name="HANDED-BACK.12")
        self.assertEqual(self.brief()[0], 1)

    def test_an_ended_lead_changes_no_brief_but_for_the_word_on_what_runs(self):
        self.put_marker(agents=["agents:", "- agent a1: no file"])
        self.assertEqual(self.brief("--lead-state", "ended", "--task", "a1=running"), (0, self.facts(), ""))
        self.stop_line(word="stop failed", lead="running")
        code, lines, _ = self.brief("--lead-state", "ended", "--task", "a1=running")
        self.assertEqual(code, 1)
        self.assertNotIn("stopline", "\n".join(lines))       # the next lead writes no stop line
        self.assertIn("agent a1 runs (no reason to wait: the old lead has ended) -> " + lead_handover.ACTIONS["running"], lines)

    def test_the_brief_gives_one_action_with_a_near_exit_file_or_none(self):
        self.put_marker(agents=["agents:", "- agent a1: x-3.json"])
        self.write("x-3.json", "answer", -90)
        self.assertEqual(self.brief("--task", "a1=ended")[:2], (0, self.facts() + [
            no_exit("a1", "x-3.json") + " -> " + lead_handover.ACTIONS["recover"]]))
        self.write("x-3.exit", "0", -90)
        self.stop_line("a1 interrupted")
        code, lines, _ = self.brief()
        self.assertEqual(code, 1)
        found = [line for line in lines if " -> " in line and "a1" in line]
        self.assertEqual(len(found), 2)
        for line in found:
            self.assertTrue(line.endswith(" -> " + lead_handover.ACTIONS["recover"]), line)
        self.assertIn("recover: a1: the answer file is filled, but there is no file x-3.json.exit: the end is not shown; a file "
                      "x-3.exit is there: tell the main session -> ", "\n".join(found))
        self.assertNotIn("copy", "\n".join(lines))

    def test_a_done_stop_is_no_reason(self):
        self.put_marker()
        self.stop_line()
        self.append("late\n")
        lines = self.brief()[1]
        self.assertEqual(len([l for l in lines if " -> " in l]), 1, lines)

    def test_a_log_that_does_not_match_gives_one_action(self):
        for marker in (True, False):
            with self.subTest(marker=marker):
                if marker:
                    self.put_marker()
                elif self.marker.exists():
                    self.marker.unlink()
                self.write("log.md", LOG.replace("10:05", "10:06") + "late\n")
                code, lines, _ = self.brief()
                self.assertEqual((code, lines[0]), (1, "RECOVERY: start nothing else"))
                last = lines[lines.index(next(l for l in lines if l.startswith("Only read"))) + 1:]
                self.assertEqual({l.split(" -> ")[1] for l in last}, {"stop and tell the main session"})
                self.assertEqual(len(last), 2 if marker else 1)

    def test_no_marker(self):
        facts = self.facts("")
        code, lines, _ = self.brief()
        self.assertEqual((code, lines[0], lines[1:len(facts) + 1]), (1, "RECOVERY: start nothing else", facts))
        self.write("charter.md", "# Charter\n\n- Limits: Agora: none\n")
        code, lines, _ = self.brief()
        self.assertEqual((code, lines[0]), (1, "RECOVERY: start nothing else"))
        rest = "\n".join(lines[len(facts) + 1:])
        self.assertIn("does not prove that the lead ended; the main session asks the harness first", rest)
        self.assertIn("not known: the agents, the processes and the last action", rest)
        self.assertIn("the owner's word comes first", rest)
        self.assertNotIn("nothing starts", rest)
        self.write("HALT", "")
        self.write("charter.md", "## Limits\n- Agora: http://127.0.0.1:1, p, m, o\n")
        rest = "\n".join(self.brief()[1])
        self.assertIn("HALT is there: nothing starts", rest)
        self.assertIn("the owner's release of the hand-over comes first", rest)
        self.assertNotIn("the owner's word", rest)
        (self.focus / "charter.md").write_bytes(b"\xff")
        self.assertEqual(self.brief()[:2], (2, []))

    def test_no_marker_and_agora_none_needs_the_owners_word(self):
        # Wrong version: `none` is an address, so the release of a hand-over that does not exist is asked for.
        for line, word in (("- Agora: none", True), ("- Agora: None ", True), ("", True), ("- Agora: none # later", False),
                           ("- Agora: http://127.0.0.1:1, p, m, o", False)):
            with self.subTest(line=line):
                self.write("charter.md", "## Limits\n%s\n" % line)
                code, lines, _ = self.brief()
                self.assertEqual((code, [l.partition("comes first")[0] for l in lines if l.startswith("before a new lead: ")]),
                                 (1, ["before a new lead: the owner's %s " % ("word" if word else "release of the hand-over")]))


class WholeWay(Base):
    def go(self):
        code, text, _ = run_tool("mark", "--focus", self.focus, "--kit", "0.1.9")
        self.assertEqual(code, 0)
        self.put_marker(text)
        self.assertEqual(self.check()[:2], (1, ("YES", "NO")))
        stop = ["stopline", "--focus", self.focus, "--lead", "L1"]
        self.assertEqual(run_tool(*stop, "--before")[0], 0)
        self.assertEqual(run_tool(*stop, "--after", "--lead-state", "stopped")[0], 0)
        self.assertEqual(self.check()[:2], (0, ("DONE", "YES")))

    def test_with_an_entry_before_the_correction(self):
        self.go()
        own = entry(13, "- Done: work")
        self.append(own)
        self.assertEqual(self.check()[:2], (1, ("DONE", "NO")))
        self.append(fix(14, late(COUNT + 1, COUNT + own.count("\n"))))
        self.assertEqual(self.check()[:2], (0, ("DONE", "YES")))
        self.append(entry(15, "- Done: more"))
        self.assertEqual(self.check()[:2], (0, ("DONE", "YES")))

    def test_with_the_correction_first(self):
        self.go()
        before = self.log.read_text(encoding="utf-8")
        self.append("\n" + entry(13, "- Done: written after hand-back, writer not known: marker 12"))
        self.assertEqual(self.check()[:2], (1, ("DONE", "NO")))
        self.write("log.md", before + "\n" + fix(13))
        self.append(entry(14, "- Done: more"))
        self.assertEqual(self.check()[:2], (0, ("DONE", "YES")))


if __name__ == "__main__":
    unittest.main()
