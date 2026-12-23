import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import focus_doctor  # noqa: E402

SOURCE = ROOT / "tools" / "focus_doctor.py"
SECRET = "words-of-the-file"
NOW = datetime(2026, 12, 23, 12, 0)
ADD = "- Intent: %s | run: git worktree add %s %s | at: x@none | files: none | stop: x"
INTENT = "- Intent: lead | run: write HANDED-BACK | at: focus@0123abc | files: HANDED-BACK | stop: marker written"
LOG = ("# Log: f\n\n"
       "## 1 - 2026-12-22 10:00\n\n- Done: " + SECRET + "\n- Intent: lead | run: git status | at: r@0123abc"
       " | files: none | stop: exit\n\n"
       "## 2 - 2026-12-22 10:05\n\n- Result: pass - ok | new files: as listed (intent 1)\n\n"
       "## 12 - 2026-12-22 10:10\n\n" + INTENT + "\n")
COUNT = LOG.count("\n")
RECORD = "unit=U1 kind=fix role=implementer model=A tokens=1 usd=1 run=r1\n"
UNITS = "| unit | files | depends on | base sha | check | done | state | wait |\n|---|---|---|---|---|---|---|---|\n"
HAS_LSOF = shutil.which("lsof") is not None


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def entry(number, *lines, at="2026-12-23 09:00"):
    return "## %d - %s\n\n%s\n" % (number, at, "\n".join(lines))


def unit(name, state, base="", files="", wait=""):
    return "| %s | %s | none | %s | t | d | %s | %s |\n" % (name, files, base, state, wait)


class Base(unittest.TestCase):
    """A clean focus folder below a temporary home; each test breaks one thing."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="focus-doctor-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        self.home = self.tmp / "home"
        self.focus = self.home / "focus"
        self.focus.mkdir(parents=True)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.kit = self.tmp / "kit"
        self.write(self.kit / ".claude-plugin" / "plugin.json", json.dumps({"version": "0.1.9"}))
        env = {"HOME": str(self.home), "PATH": str(self.bin) + os.pathsep + os.environ["PATH"] + os.pathsep + "/usr/sbin",
               "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        for patcher in (mock.patch.dict(os.environ, env), mock.patch.object(focus_doctor, "clock", lambda: NOW)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.put("charter.md", "# Charter\n\nKit: 0.1.9\n")
        self.put("log.md", LOG)
        self.next()
        self.put("cost/f.cost", RECORD)

    def write(self, path, text, age=-100):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        os.utime(str(path), (time.time() + age, time.time() + age))
        return path

    def put(self, name, text, age=-100):
        return self.write(self.focus / name, text, age)

    def next(self, *lines, intent="12 " + INTENT[len("- Intent: "):]):
        return self.put("next.md", "\n".join(["# Next", "Written against:", "- log.md: %d lines, sha256 %s" % (COUNT, sha(LOG)),
                                              "- charter.md: sha256 " + "0" * 64, "Intent: " + intent] + list(lines)) + "\n")

    def append(self, *texts):
        self.put("log.md", (self.focus / "log.md").read_text(encoding="utf-8") + "".join(texts))

    def marker(self, *items, name="HANDED-BACK", drop=(), number=12, count=COUNT, digest=None):
        agents = [i for i in items if i.startswith("- agent")]
        pids = [i for i in items if i.startswith("- pid")]
        lines = (["Kit: 0.1.9", "Time: 2026-12-22 10:11",
                  "Log: entry %d, %d lines, sha256 %s" % (number, count, digest or sha(LOG)),
                  "agents:" if agents else "agents: none"] + agents
                 + ["processes:" if pids else "processes: none"] + pids
                 + ["Result: handed back | new files: as listed (intent %d)" % number])
        return self.put(name, "\n".join(l for l in lines if not l.startswith(tuple(drop) or ("\0",))) + "\n", -50)

    def stop(self, *parts, number=12, word="old lead stopped", lead="stopped"):
        path = self.focus / "inbox.md"
        old = path.read_text(encoding="utf-8") if path.exists() else ""
        self.put("inbox.md", old + "%s %d: %s\n" % (word, number, "; ".join(["2026-12-22 10:20 L1 " + lead] + list(parts))))

    def stand_in(self, name, body):
        path = self.bin / name
        path.write_text("#!/bin/sh\n" + body + "\n", encoding="utf-8")
        path.chmod(0o755)

    def child(self, cwd=None):
        """A real process that runs until the test ends."""
        done = subprocess.Popen([sys.executable, "-c", "import sys; print(1, flush=True); sys.stdin.read()"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=cwd and str(cwd))
        self.addCleanup(done.stdout.close)
        self.addCleanup(done.wait)
        self.addCleanup(done.stdin.close)
        done.stdout.readline()
        return done.pid

    def dead(self):
        done = subprocess.Popen([sys.executable, "-c", ""])
        done.wait()
        return done.pid

    def git(self, *args, at=None):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t", "-C",
                               str(at or self.repo)] + list(args), check=True, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE).stdout.decode().strip()

    def commit(self, at, name="a.txt"):
        self.write(Path(at) / name, name + "\n")
        self.git("add", name, at=at)
        self.git("commit", "-q", "-m", "c " + name, at=at)
        return self.git("rev-parse", "HEAD", at=at)

    def in_repo(self):
        """A repository with main, and the focus folder in the lead's worktree on the branch `lead`."""
        self.repo, self.lead = self.home / "repo", self.home / "lead"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        self.write(self.repo / ".gitignore", ".kumite/\n*.log\n")
        self.git("add", ".gitignore")
        self.base = self.commit(self.repo)
        self.git("worktree", "add", "-q", "-b", "lead", str(self.lead))
        folder = self.lead / ".kumite" / "focus" / "f"
        folder.parent.mkdir(parents=True)
        self.focus.rename(folder)
        self.focus = folder

    def tree(self, name, commit=True, merge=None):
        """A worktree of a unit; `merge` names the checkout its branch is merged into."""
        path = self.home / name
        self.git("worktree", "add", "-q", "-b", "b-" + name, str(path), self.base)
        if commit:
            self.commit(path, name + ".txt")
        if merge:
            self.git("merge", "-q", "--no-edit", "b-" + name, at=merge)
        return path

    def tool(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = focus_doctor.main([str(a) for a in argv])
        return code, out.getvalue(), err.getvalue()

    def doctor(self, *argv, kit=True):
        """(exit code, lines); what holds for each run is asserted here."""
        code, out, err = self.tool(self.focus, *(["--kit-root", self.kit] if kit else []), *argv)
        lines = out.splitlines()
        self.assertEqual(err, "")
        self.assertNotIn(SECRET, out)
        self.assertNotRegex(out, r"unreadable: row \d")
        last = re.fullmatch(r"rows checked: (\d+) of 16; broken (\d+), noted (\d+), warning (\d+), unreadable (\d+)", lines[-1])
        self.assertTrue(last, out)
        broken = [l for l in lines if l.startswith("row ")]
        unread = [l for l in lines if l.startswith("unreadable: ")]
        counts = [len(broken), sum(l.startswith("noted row ") for l in lines),
                  sum(l.startswith("warning row ") for l in lines), len(unread)]
        self.assertEqual([int(n) for n in last.groups()[1:]], counts)
        self.assertEqual(code, 2 if unread else 1 if broken else 0, out)
        for line in lines[:-1]:
            if re.match(r"(?:noted |warning )?row ", line):
                self.assertRegex(line, r"^(?:noted |warning )?row (\d+): .+ \| .+ \| .+ \| doctor:\1:\S.*$")
        return code, lines

    def row(self, number, *argv, **kw):
        """The lines of one row."""
        return [l for l in self.doctor(*argv, **kw)[1] if re.match(r"(?:noted |warning )?row %d: " % number, l)]

    def one(self, number, *argv, front="row "):
        """The only line of the run less its last; it is of this row."""
        lines = self.doctor(*argv)[1][:-1]
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].startswith("%s%d: " % (front, number)), lines)
        return lines[0]

    def clean(self, *argv):
        code, lines = self.doctor(*argv)
        self.assertEqual((code, lines), (0, ["rows checked: 16 of 16; broken 0, noted 0, warning 0, unreadable 0"]))

    def key(self, line):
        return line.rpartition(" | ")[2]


class CommandLine(Base):
    def test_a_clean_folder(self):
        self.clean()

    def test_usage_errors(self):
        for argv in ([], [self.focus, "--saved", "3"], [self.focus, "--harness", "x"], [self.focus, "--fi"], [""],
                     [self.focus, "--saved", "3:" + "g" * 64], [self.focus, "x"]):
            with self.subTest(argv=argv):
                code, out, err = self.tool(*argv)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err.startswith("usage error: "))

    def test_help_is_under_50_lines(self):
        code, out, err = self.tool("--help")
        self.assertEqual((code, err), (0, ""))
        self.assertLess(out.count("\n"), 50)
        for option in ("--saved", "--harness", "--kit-root", "--fix"):
            self.assertIn(option, out)

    def test_a_folder_that_is_not_there_checks_no_row(self):
        self.focus = self.home / "gone"
        code, lines = self.doctor("--fix")
        self.assertEqual((code, len(lines)), (2, 3))
        self.assertIn("rows checked: 0 of 16", lines[-1])
        self.assertFalse(self.focus.exists())

    def test_a_line_that_cannot_be_written_is_exit_two(self):
        out = io.StringIO()
        out.close()
        with contextlib.redirect_stdout(out):
            self.assertEqual(focus_doctor.main([str(self.focus), "--kit-root", str(self.kit)]), 2)
            self.assertEqual(focus_doctor.main(["--help"]), 2)

    def test_it_runs_as_a_program_and_writes_nothing(self):
        before = sorted(str(p) for p in self.focus.rglob("*"))
        self.put("log.md", LOG.replace("2026-12-22", "2020-01-01"))
        self.next()
        done = subprocess.run([sys.executable, str(SOURCE), str(self.focus), "--kit-root", str(self.kit)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual((done.returncode, done.stderr), (1, b""))
        self.assertIn(b"\nrows checked: 16 of 16; broken 1,", done.stdout)
        self.assertEqual(sorted(str(p) for p in self.focus.rglob("*")), before)

    def test_an_error_inside_a_row_is_unreadable_and_hides_no_other_row(self):
        self.put("units.md", UNITS + " " * 5000)
        with mock.patch.object(focus_doctor.Doctor, "row5", side_effect=KeyError(SECRET)):
            code, out, _ = self.tool(self.focus, "--kit-root", self.kit)
        self.assertEqual(code, 2)
        self.assertIn("unreadable: row 5: KeyError\n", out)
        self.assertIn("warning row 14: ", out)
        self.assertIn("rows checked: 15 of 16", out)
        self.assertNotIn(SECRET, out)


class Agents(Base):
    """Row 1."""

    def test_each_answer_that_is_no_result(self):
        for answer, code, why in ((None, None, "no answer and no .exit"), ("x", None, "no .exit"), (None, "0", "no answer"),
                                  ("x", "124", "exit 124"), ("x", "129", "exit 129"), ("x", "", "no .exit")):
            with self.subTest(answer=answer, code=code):
                for name, text in (("r/a1.txt", answer), ("r/a1.txt.exit", code)):
                    if (self.focus / name).exists():
                        (self.focus / name).unlink()
                    if text is not None:
                        self.put(name, text)
                self.marker("- agent a1: r/a1.txt")
                line = self.one(1)
                self.assertIn("HANDED-BACK: %s, not settled" % why, line)
                self.assertIn("never resume it", line)
                self.assertEqual(self.key(line), "doctor:1:HANDED-BACK:a1")

    def test_a_saved_answer_is_clean(self):
        self.marker("- agent a1: r/a1.txt", "- agent a2: r/a2.txt")
        for name, code in (("a1", "0"), ("a2", "128")):
            self.put("r/%s.txt" % name, "x")
            self.put("r/%s.txt.exit" % name, code)
        self.clean()

    def test_no_file_names_when_it_may_be_resumed(self):
        self.marker("- agent a1: no file")
        line = self.one(1)
        self.assertIn("ask the harness for `a1`; resume it only if a stop line shows it `interrupted` or `unknown` and it "
                      "ended before its final answer", line)

    def settle(self, *lines):
        self.append(entry(13, *lines))
        return self.row(1)

    def test_a_later_entry_settles_the_agent_for_its_stop_line_only(self):
        self.marker("- agent a1: no file", name="HANDED-BACK.12")
        self.stop("a1 interrupted")
        for line in ("- Settled: resumed a2: running (stop line 1)", "- Settled: resumed a1: running (stop line 2)",
                     "- Settling: resume a1 (stop line 1)", "- Done: Settled: resumed a1: running (stop line 1)"):
            with self.subTest(line=line):
                self.put("log.md", LOG)
                self.assertEqual(len(self.settle(line)), 1)
        self.put("log.md", LOG)
        self.assertEqual(self.settle("- Settled: resumed a1: running (stop line 1)"), [])

    def test_each_stop_line_that_cut_it_off_is_settled(self):
        self.marker("- agent a1: no file", name="HANDED-BACK.12")
        self.stop("a1 running", word="stop failed", lead="running")
        self.stop("a1 interrupted")
        self.stop("a1 unknown before and after")
        self.assertEqual(len(self.settle("- Settled: resumed a1: running (stop line 2)")), 1)
        self.append(entry(14, "- Settled: not resumed a1: x (stop line 3)"))
        self.assertEqual(self.row(1), [])

    def test_an_older_form_does_not_show_the_kind_of_agent(self):
        self.put("HANDED-BACK", "Kit: 0.1.9\nTime: 2026-12-22 10:11\nLog: entry 12, %d lines, sha256 %s\nRunning: a1\n"
                 "processes: none\nResult: handed back | new files: as listed (intent 12)\n" % (COUNT, sha(LOG)), -50)
        self.assertIn("does not show what kind of agent it is: do not resume it", self.one(1))

    def test_an_archived_marker_counts_until_the_log_cancels_it(self):
        self.marker("- agent a1: no file", "- pid %d: x | o" % self.dead(), name="HANDED-BACK.12", drop=("Kit",))
        self.append(entry(13, "- Done: x"))
        rows = [l.split(":")[0] for l in self.doctor()[1]]
        self.assertEqual(rows, ["row 1", "row 2", "row 4", "row 8", "rows checked"])
        self.append(entry(14, "- Cancelled: HANDED-BACK.12"))
        self.clean()

    def test_one_unreadable_answer_hides_no_other_agent(self):
        self.marker("- agent a1: r/a1.txt", "- agent a2: no file")
        (self.focus / "r" / "a1.txt").mkdir(parents=True)
        code, lines = self.doctor()
        self.assertEqual(code, 2)
        self.assertEqual([self.key(l) for l in lines if l.startswith("row 1")], ["doctor:1:HANDED-BACK:a2"])

    def test_an_answer_and_its_exit_file_each_have_a_line(self):
        self.marker("- agent a1: r/a1.txt")
        for name in ("a1.txt", "a1.txt.exit"):
            (self.focus / "r" / name).mkdir(parents=True)
        self.assertEqual(self.doctor()[1][-1][-len("unreadable 2"):], "unreadable 2")

    def test_no_marker_that_the_log_cancels_is_judged(self):
        self.marker("- agent a1: no file")
        self.append(entry(13, "- Cancelled: HANDED-BACK"))
        self.clean()


class Processes(Base):
    """Rows 2 and 3."""

    def test_a_dead_pid_is_cut_off_with_no_stop_line_or_one_other_word(self):
        pid = self.dead()
        self.marker("- pid %d: %s | o.txt" % (pid, SECRET))
        line = self.one(2)
        self.assertIn("pid %d does not run, 0 stop lines" % pid, line)
        self.assertIn("its output is no result: run the step again", line)
        self.assertEqual(self.key(line), "doctor:2:HANDED-BACK:%d" % pid)
        self.stop("pid %d finished before the stop" % pid)
        self.clean()
        self.stop("pid %d interrupted" % pid)
        self.assertIn("2 stop lines", self.one(2))

    def test_a_running_pid_is_listed_only_after_a_stop_line(self):
        pid = self.child()
        self.marker("- pid %d: x | o.txt" % pid)
        self.clean()
        self.stop("pid %d running" % pid)
        self.assertIn("pid %d running, 1 stop lines" % pid, self.one(2))
        self.assertIn("once `ps -p %d` shows no process" % pid, self.one(2))

    def test_a_running_pid_is_listed_also_when_each_stop_line_says_finished(self):
        pid = self.child()
        self.marker("- pid %d: x | o.txt" % pid)
        self.stop("pid %d finished before the stop" % pid)
        self.assertIn("pid %d running, 1 stop lines" % pid, self.one(2))

    def test_a_partial_report_whose_process_runs(self):
        pid, gone = self.child(), self.dead()
        for text in ("- r1 PARTIAL, pid %d" % gone, "- r1 partial, pid %d" % pid, "- r1 PARTIALLY, pid %d" % pid,
                     "- r1, pid %d" % pid):
            with self.subTest(text=text):
                self.next(text)
                self.clean()
        self.next("- r1 PARTIAL, pid %d and pid %d" % (gone, pid))
        line = self.one(3)
        self.assertIn("wait for %d; the unit keeps its slot" % pid, line)
        self.assertEqual(self.key(line), "doctor:3:next.md:%d" % pid)

    def test_a_failing_ps_is_unreadable_for_each_row(self):
        self.stand_in("ps", "exit 3")
        self.marker("- pid 77: x | o.txt")
        self.next("- PARTIAL pid 78")
        code, lines = self.doctor("--fix")
        self.assertEqual(code, 2)
        self.assertEqual(lines[:2], ["unreadable: cannot read pid 77: ps failed", "unreadable: cannot read pid 78: ps failed"])
        self.assertIn("rows checked: 14 of 16", lines[-1])


class TheLog(Base):
    """Rows 4, 5, 6, 10, 12 and 15."""

    def handled(self, number, key, *more, at="2026-12-23 10:00"):
        self.append(entry(number, "- Handled: " + key, *more, at=at))

    def test_lines_and_files_after_the_hand_back(self):
        self.marker()
        self.append(entry(13, "- Done: " + SECRET))
        self.put("late.txt", SECRET, 0)
        line = self.one(4)
        self.assertIn("HANDED-BACK: lines %d-%d, 1 files" % (COUNT + 1, COUNT + 3), line)
        for text in ("`- Correction: written after hand-back 12, writer not known`",
                     "`- Late lines: %d-%d`" % (COUNT + 1, COUNT + 3), "`- Late file: late.txt`"):
            self.assertIn(text, line)
        self.assertEqual(self.key(line), "doctor:4:12")
        self.append(entry(14, "- Correction: written after hand-back 12, writer not known",
                          "- Late lines: %d-%d" % (COUNT + 1, COUNT + 3), "- Late file: late.txt"))
        self.clean()

    def test_a_marker_with_nothing_after_it_is_clean(self):
        self.marker()
        self.clean()

    def test_files_count_for_an_archived_marker_only_without_a_successful_stop(self):
        self.marker(name="HANDED-BACK.12")
        self.put("late.txt", "x", 0)
        self.assertIn("lines none, 1 files", self.one(4))
        self.stop()
        self.clean()

    def test_row_4_is_noted_only_for_its_own_key_alone_on_a_line(self):
        self.marker()
        for text in ("doctor:4:1", "doctor:4:2", "doctor:4:123", "doctor:5:12", "doctor:4:12 (seen)", "doctor:4:12."):
            with self.subTest(text=text):
                self.put("log.md", LOG)
                self.handled(13, text)
                self.assertIn("log entry with the line `- Handled: doctor:4:12`", self.one(4))
        self.put("log.md", LOG)
        self.append(entry(13, "- Done: - Handled: doctor:4:12"))
        self.one(4)
        self.put("log.md", LOG)
        self.append(entry(13, "  - Handled: doctor:4:12  "))
        self.one(4, front="noted row ")
        self.assertEqual(self.doctor()[0], 0)

    def test_no_correction_is_offered_for_an_edited_log(self):
        self.marker(digest="0" * 64)
        self.append(entry(13, "- Done: x"))
        line = self.row(4)[0]
        self.assertNotIn("- Late lines", line)
        self.assertIn("stop and tell the main session", line)

    def test_a_marker_with_no_number_still_lists_what_came_after(self):
        self.put("HANDED-BACK", "%d lines\n" % COUNT, -50)
        self.put("late.txt", "x", 0)
        self.append(entry(13, "- Done: x"))
        line = self.row(4)[0]
        self.assertIn("lines %d-%d, 1 files" % (COUNT + 1, COUNT + 3), line)
        self.assertEqual(self.key(line), "doctor:4:HANDED-BACK")

    def test_two_entries_with_one_number(self):
        self.append(entry(13, "- Done: a"), entry(13, "- Done: b"))
        line = self.one(5)
        self.assertIn("entry 13 is also at line %d" % (COUNT + 1), line)
        self.assertEqual(self.key(line), "doctor:5:13")
        self.handled(14, "doctor:5:12")
        self.one(5)
        self.handled(15, "doctor:5:13")
        self.one(5, front="noted row ")

    def test_the_same_number_anywhere_in_the_log(self):
        self.append(entry(13, "- Done: a"), entry(14, "- Done: b"), entry(13, "- Done: c"))
        line = self.one(5)
        self.assertIn("entry 13 is also at line %d" % (COUNT + 1), line)
        self.assertEqual(self.key(line), "doctor:5:13")

    def test_a_number_that_only_goes_down_is_not_this_row(self):
        self.append(entry(5, "- Done: a"))
        self.clean()

    def test_an_entry_before_the_state_does_not_note_it(self):
        self.append(entry(13, "- Handled: doctor:5:14", "- Handled: doctor:6:15", "- Handled: doctor:10:15"),
                    entry(14, "- Done: a"), entry(14, "- Done: b"),
                    entry(15, "- Result: running - start U1 (intent 12)", at="2026-12-23 08:00"))
        self.assertEqual([l.split(":")[0] for l in self.doctor()[1][:-1]], ["row 5", "row 6", "row 10"])

    def test_a_start_with_no_id(self):
        for lines, broken in ((["- Result: running - start U1 (intent 12)"], True),
                              (["- Result: running - start U1 (intent 12)", "- Id:"], True),
                              (["- Result: running - start U1 (intent 12)", "- Id: agent a1"], False),
                              (["- Result: running - the gate (intent 12)"], False),
                              (["- Result: pass - start U1 | new files: as listed (intent 12)"], False)):
            with self.subTest(lines=lines):
                self.put("log.md", LOG)
                self.append(entry(13, *lines))
                if not broken:
                    self.clean()
                    continue
                line = self.one(6)
                self.assertIn("ask the harness, then a correction entry", line)
                self.assertEqual(self.key(line), "doctor:6:13")
        self.put("log.md", LOG)
        self.append(entry(13, "- Result: running - start U1 (intent 12)"))
        self.handled(14, "doctor:6:13")
        self.one(6, front="noted row ")

    def test_a_time_ahead_of_the_clock_or_going_back(self):
        for at, why in (("2026-12-23 12:02", None), ("2026-12-23 12:03", "later than the clock"),
                        ("2026-12-22 10:10", None), ("2026-12-22 10:09", "earlier than the entry before it"),
                        ("2026-12-22T10:09:59", "earlier than the entry before it"), ("no time", None)):
            with self.subTest(at=at):
                self.put("log.md", LOG)
                self.append(entry(13, "- Done: x", at=at))
                if why is None:
                    self.clean()
                    continue
                line = self.one(10)
                self.assertIn("entry 13 is " + why, line)
                self.assertEqual(self.key(line), "doctor:10:13")
        self.put("log.md", LOG)
        self.append(entry(13, "- Done: x", at="2026-12-22 10:09"))
        self.handled(14, "doctor:10:13")
        self.one(10, front="noted row ")

    def test_a_time_with_a_zone_is_read_in_the_zone_of_the_clock(self):
        self.addCleanup(time.tzset)
        with mock.patch.dict(os.environ, {"TZ": "UTC-2"}):      # two hours ahead of UTC
            time.tzset()
            for at, broken in (("2026-12-23T10:01Z", False), ("2026-12-23T10:03Z", True), ("2026-12-23 13:01 +0300", False),
                               ("2026-12-23 11:01 -0100", True), ("2026-12-23T13:03+03:00", True),
                               ("2026-12-23 11:30-11:50", False)):
                with self.subTest(at=at):
                    self.put("log.md", LOG)
                    self.append(entry(13, "- Done: x", at=at))
                    self.assertEqual(len(self.row(10)), broken)

    def test_a_time_that_is_none_is_unreadable(self):
        self.append(entry(13, "- Done: x", at="2026-12-23 25:00"))
        self.assertEqual(self.doctor()[1][0], "unreadable: cannot read log.md: the time of entry 13")

    def test_the_intent_of_next_is_behind(self):
        self.next(intent="1 lead | run: " + SECRET)
        line = self.one(12)
        self.assertIn("| Intent 12 belongs there |", line)
        self.assertEqual(self.key(line), "doctor:12:next.md")
        (self.focus / "next.md").unlink()
        self.one(12)

    def test_the_hash_of_each_source(self):
        good, bad = "%d:%s" % (COUNT, sha(LOG)), "%d:%s" % (COUNT, "0" * 64)
        self.marker(name="HANDED-BACK.12")
        self.clean("--saved", good)
        self.append(entry(13, "- Correction: written after hand-back 12, writer not known"))
        self.clean("--saved", good)
        line = self.one(15, "--saved", bad)
        self.assertIn("stop and tell the main session", line)
        self.assertEqual(self.key(line), "doctor:15:--saved")
        self.one(15, "--saved", "999:" + sha(LOG))
        self.put("log.md", LOG.replace("10:05", "10:06"))
        self.assertEqual([self.key(l) for l in self.row(15, "--saved", good)],
                         ["doctor:15:--saved", "doctor:15:HANDED-BACK.12", "doctor:15:next.md"])

    def test_a_cancelled_marker_still_counts_for_the_hash(self):
        self.marker(name="HANDED-BACK.12", digest="0" * 64)
        self.append(entry(13, "- Cancelled: HANDED-BACK.12"))
        self.assertEqual(self.key(self.one(15)), "doctor:15:HANDED-BACK.12")

    def test_a_cancelled_marker_that_cannot_be_read_gives_nothing(self):
        self.append(entry(13, "- Cancelled: HANDED-BACK.12"))
        path = self.focus / "HANDED-BACK.12"
        path.mkdir()
        self.clean()
        path.rmdir()
        self.marker(name=path.name, drop=("Log",))
        self.clean()

    def test_facts_of_next_with_no_hash_to_compare(self):
        path = self.focus / "next.md"
        for old, new in (("%d lines" % COUNT, "lines"), (sha(LOG), "abc"), ("%d lines" % COUNT, "3 lines, 4 lines"),
                         ("lines, sha256 ", "lines, "), ("- log.md", "- other.md")):
            with self.subTest(new=new):
                self.next()
                path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
                line = self.one(15)
                self.assertIn("no hash to compare | next.md: ", line)
                self.assertEqual(self.key(line), "doctor:15:next.md")
        path.unlink()
        self.assertEqual(self.row(15), [])

    def test_only_the_facts_of_next_hold_its_hash(self):
        good, bad = ("- log.md: %d lines, sha256 %s\n" % (COUNT, digest) for digest in (sha(LOG), "0" * 64))
        rest = "\nIntent: 12 " + INTENT[len("- Intent: "):] + "\n\nRunning agents:\n"
        for heading in ("Written against:\n- Last log entry: 12 - commit none\n", "## Facts\n\n"):
            with self.subTest(heading=heading):
                self.put("next.md", "# Next\n\n" + heading + good + rest + bad)
                self.clean()
                self.put("next.md", "# Next\n\n" + heading + bad + rest + good)
                self.assertIn("next.md: the first %d lines" % COUNT, self.one(15))
                self.put("next.md", "# Next\n\n" + heading + rest + good)
                self.assertIn("no hash to compare", self.one(15))
        for text in (rest + good, good + rest, rest + "- Facts: x\n" + good):       # no heading: no facts
            with self.subTest(text=text):
                self.put("next.md", "# Next\n" + text)
                self.assertIn("no hash to compare", self.one(15))


class Files(Base):
    """Rows 8, 9, 11 and 14, and the faults of a file."""

    def test_a_marker_without_its_fields(self):
        self.marker(drop=("Kit", "Time"))
        line = self.one(8)
        self.assertIn("missing: Kit, Time |", line)
        self.assertEqual(self.key(line), "doctor:8:HANDED-BACK")
        self.marker("- pid x: y")
        self.assertIn("unreadable: processes |", self.one(8))

    def test_a_marker_with_no_count_leaves_its_rows_unjudged(self):
        self.marker(drop=("Log",))
        code, lines = self.doctor()
        self.assertEqual(code, 1)
        self.assertIn("rows checked: 14 of 16", lines[-1])

    def test_an_old_kit(self):
        self.put("units.md", UNITS + unit("P one", "merged") + unit("P-a two", "running") + unit("D", "done") + unit(
            "M", "merged (accepted-residual: 1)") + unit("X", "done-ish"))
        for name in ("P", "P-a", "D-r2", "M", "X", "other"):
            self.put("briefs/%s.md" % name, "Kit: 0.1.8\n")
        self.assertEqual([self.key(l) for l in self.row(9)],
                         ["doctor:9:briefs/P-a.md", "doctor:9:briefs/X.md", "doctor:9:briefs/other.md"])
        shutil.rmtree(str(self.focus / "briefs"))
        self.clean()
        for text, why in (("Kit: 0.1.8\n", "older kit 0.1.8"), ("x\n", "no kit line"), ("Kit: %s\n" % SECRET, "unknown kit"),
                          ("Kit: 0.1.9\n/x/kumite/0.1.7/tools\n", "older kit path kumite/0.1.7")):
            with self.subTest(why=why):
                self.put("charter.md", text)
                line = self.one(9)
                self.assertIn("charter.md: " + why, line)
                self.assertIn("it should name kit 0.1.9", line)

    def test_a_kit_that_cannot_be_read(self):
        self.assertIn("unreadable: kit version: ", self.doctor(kit=False)[1][0])    # no registry in this home
        self.write(self.home / ".claude" / "plugins" / "installed_plugins.json",
                   json.dumps({"plugins": {"kumite@k": [{"version": "0.1.9"}]}}))
        self.assertEqual(self.doctor(kit=False)[0], 0)
        self.assertEqual(self.doctor("--harness", "codex")[0], 2)       # the second manifest is not there

    def test_no_cost_folder_and_no_records(self):
        shutil.rmtree(str(self.focus / "cost"))
        line = self.one(11)
        self.assertIn("no cost/ folder | cost: not there | `--fix` makes it |", line)
        self.assertEqual(self.key(line), "doctor:11:cost")
        for name, text in ((None, ""), ("a.cost", ""), ("a.cost", " \n\n"), ("a.txt", RECORD)):
            with self.subTest(name=name, text=text):
                (self.focus / "cost").mkdir(exist_ok=True)
                if name:
                    self.put("cost/" + name, text)
                self.assertIn("row 11: no records |", self.one(11))
        for text in (SECRET + "\n", "# x\n"):      # whether it is a good record is not asked here
            self.put("cost/b.cost", text)
            self.clean()

    def test_each_unreadable_cost_file_has_its_line(self):
        for name in ("a", "b"):
            (self.focus / "cost" / (name + ".cost")).mkdir()
        lines = self.doctor()[1]
        self.assertEqual([l.split(":")[1].split("/")[-1] for l in lines[:-1]], ["a.cost", "b.cost"], lines)

    def test_the_size_of_units(self):
        self.put("units.md", "x" * 4096)
        self.clean()
        self.put("units.md", "x" * 4097)
        line = self.one(14, front="warning row ")
        self.assertIn("4097 bytes, over 4096 | move the detail of closed rows to the log | doctor:14:units.md", line)

    def test_a_folder_a_bad_byte_and_no_right_to_read_are_each_unreadable(self):
        self.marker("- agent a1: r/a1.txt")
        self.put("r/a1.txt", "x")
        self.put("r/a1.txt.exit", "0")
        self.put("units.md", UNITS)
        self.stop("a1 finished before the stop")
        self.put("briefs/x.md", "Kit: 0.1.9\n")
        self.clean()
        for name in ("log.md", "next.md", "charter.md", "units.md", "inbox.md", "HANDED-BACK", "briefs/x.md", "briefs",
                     "r/a1.txt.exit", "cost/f.cost", "cost"):
            path = self.focus / name
            kept = path.with_name("kept")
            path.rename(kept)
            faults = {"no right": lambda: (path.touch(), path.chmod(0)), "bad byte": lambda: path.write_bytes(b"\xff")}
            if name not in ("briefs", "cost"):
                faults["folder"] = path.mkdir
            for fault, make in faults.items():
                with self.subTest(name=name, fault=fault):
                    make()
                    if kept.parent == self.focus and name != "HANDED-BACK":
                        kept.rename(self.tmp / "kept")
                    try:
                        code, lines = self.doctor("--fix")
                        self.assertEqual(code, 2)
                        self.assertTrue(any(l.startswith("unreadable: ") and name in l for l in lines), lines)
                        self.assertIn("--fix: nothing repaired: something is unreadable", lines)
                    finally:
                        if (self.tmp / "kept").exists():
                            (self.tmp / "kept").rename(kept)
                        path.chmod(0o700)
                        path.rmdir() if path.is_dir() else path.unlink()
            kept.rename(path)

    def test_an_unreadable_file_hides_no_other_row(self):
        (self.focus / "log.md").unlink()
        self.marker(drop=("Kit",))
        self.put("charter.md", "Kit: 0.1.8\n")
        shutil.rmtree(str(self.focus / "cost"))
        code, lines = self.doctor()
        self.assertEqual(code, 2)
        self.assertEqual([l.split(":")[0] for l in lines[:-1]], ["row 8", "row 9", "row 11", "unreadable"])

    def test_a_unit_table_with_no_state(self):
        for text in ("| unit | files |\n|---|---|\n| U1 | x |\n", UNITS + "| U1 | x |\n",
                     UNITS + unit("U1", "running").rpartition("|  |")[0] + "|\n",
                     UNITS + unit("U1", "running") + "\n| note | who |\n|---|---|\n| a | b |\n"):
            with self.subTest(text=text):
                self.put("units.md", text)
                self.assertIn("unreadable: cannot read units.md: ", self.doctor()[1][0])
        self.put("units.md", UNITS + unit("U1", "running") + "\n" + UNITS + unit("U2", "running"))
        self.clean()


class Units(Base):
    """Row 7."""

    def setUp(self):
        super().setUp()
        self.in_repo()
        self.stand_in("lsof", "exit 1")     # row 13 is not what is tested here

    def test_a_planned_unit_that_is_merged(self):
        for name, state, place, branch in (("U1", "planned", self.lead, "lead"), ("U2", "ready", self.repo, "main"),
                                           ("U3", "planned (dispatching)", self.lead, "lead")):
            with self.subTest(state=state):
                path = self.tree(name, merge=place)
                head = self.git("rev-parse", "HEAD", at=path)
                self.git("worktree", "remove", str(path))
                self.put("units.md", UNITS + unit(name + " x", state, "`%s`" % self.base, "branch `b-%s`" % name))
                line = self.one(7)
                self.assertIn("it is merged: %s is in %s |" % (head, branch), line)
                self.assertEqual(self.key(line), "doctor:7:units.md:" + name)
                self.put("units.md", UNITS + unit(name, "running", self.base, "branch `b-%s`" % name))
                self.clean()

    def cannot(self, why, name="U1"):
        line = self.one(7, front="warning row ")
        self.assertIn("cannot tell for %s | %s" % (name, why), line)
        self.assertEqual(self.doctor()[0], 0)

    def test_what_cannot_be_told(self):
        self.tree("U1")
        self.git("worktree", "remove", str(self.home / "U1"))
        for row, why in ((unit("U1", "planned", self.base), "no branch named"),
                         (unit("U1", "planned", self.base, "branch `gone`"), "the branch that is named is not there"),
                         (unit("U1", "planned", self.base, "branch `lead`"), "the branch that is named is not there"),
                         (unit("U1", "planned", "", "branch `b-U1`"), "branch b-U1: no base sha"),
                         (unit("U1", "planned", self.base, "branch `b-U1`"), "branch b-U1: its head")):
            with self.subTest(why=why):
                self.put("units.md", UNITS + row)
                self.cannot(why)

    def test_a_branch_with_no_commit_is_not_started(self):
        self.git("branch", "b-U1", self.base)
        self.put("units.md", UNITS + unit("U1", "planned", self.base, "branch `b-U1`"))
        self.clean()

    def test_a_unit_of_the_log_with_no_row(self):
        for text, found in ((ADD % ("U9", "/x/U9 -b b-U9", self.base), "U9"), (INTENT.replace("lead |", "U9 |"), None),
                            (ADD % (SECRET + " and more", "/x/U9 -b b-U9", self.base), "the unit of log entry 13"),
                            ("- Intent: git worktree add " + SECRET, None),
                            ("- Intent: U9 | run: x | at: x@none | files: none | stop: git worktree add /x/U9 is done", None)):
            with self.subTest(text=text):
                self.put("log.md", LOG)
                self.append(entry(13, text))
                self.next(intent="13 " + text[len("- Intent: "):])
                self.cannot("log.md names it", found) if found else self.clean()

    def test_a_unit_of_a_second_repository(self):
        """The path in the row, or the Intent of the log, names the repository."""
        first, self.repo = self.repo, self.home / "repo2"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("symbolic-ref", "HEAD", "refs/heads/main")
        base = self.commit(self.repo, "b.txt")
        self.git("checkout", "-q", "-b", "b-U1")
        head = self.commit(self.repo, "c.txt")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-edit", "b-U1")
        self.put("units.md", UNITS + unit("U1", "planned", base, "branch `b-U1` in `%s`" % self.repo))
        self.assertIn("it is merged: %s is in main |" % head, self.one(7))
        self.put("units.md", UNITS + unit("U1", "planned"))
        add = "- Intent: U1 | run: git -C %s worktree add ../U1 -b b-U1 %s | at: %s@%s | files: ../U1/ | stop: x"
        self.append(entry(13, add % (self.repo, base, self.repo, base)))
        self.assertTrue(self.row(7)[0].startswith("row 7: unit U1"), self.row(7))
        self.git("branch", "b-U1", at=first)        # the same name in the other repository
        self.assertTrue(self.row(7)[0].startswith("row 7: unit U1"), self.row(7))
        wait = "`test -f %s/r.md`" % self.focus         # a path of the first repository, which has the branch too
        for run, at in (("git -C %s worktree add" % self.repo, first), ("git worktree add", self.repo),
                        ("git worktree add", "../repo2"), ("git worktree add", os.path.relpath(str(self.repo), str(self.focus)))):
            for files in ("", "branch `b-U1`"):
                with self.subTest(run=run, at=at, files=files):
                    self.put("units.md", UNITS + unit("U1", "planned", base, files, wait))
                    self.put("log.md", LOG)
                    self.append(entry(13, "- Intent: U1 | run: %s ../U1 -b b-U1 %s | at: %s@%s | files: ../U1/ | stop: x"
                                      % (run, base, at, base)))
                    self.assertTrue(self.row(7)[0].startswith("row 7: unit U1"), self.row(7))

    def test_an_intent_whose_repository_is_not_there_is_judged_in_no_other(self):
        self.tree("U1", merge=self.lead)
        self.put("units.md", UNITS + unit("U1", "planned"))
        (self.home / "link").symlink_to(self.repo)
        for at in ("gone", "gone/../repo", "link"):
            with self.subTest(at=at):
                self.put("log.md", LOG)
                self.append(entry(13, (ADD % ("U1", "../U1 -b b-U1", self.base)).replace("x@none", "%s@%s" % (
                    self.home / at, self.base))))
                self.assertIn("the repository that is named is not there", self.row(7)[0])

    def test_a_path_that_is_not_there_is_no_worktree(self):
        path = self.tree("U1", merge=self.lead)
        self.put("units.md", UNITS + unit("U1", "planned", self.base, "`%s/gone/../U1`" % self.home))
        self.assertIn("no branch named", self.row(7)[0])
        self.put("units.md", UNITS + unit("U1", "planned", self.base, "`%s`" % path))
        self.assertTrue(self.row(7)[0].startswith("row 7"))

    def test_a_path_that_cannot_be_looked_up_is_unreadable(self):
        (self.home / "loop").symlink_to(self.home / "loop")
        self.put("units.md", UNITS + unit("U1", "planned", self.base, "`%s/w`" % (self.home / "loop")))
        self.assertIn("unreadable: cannot read %s/w: " % (self.home / "loop"), "\n".join(self.doctor()[1]))
        with mock.patch.dict(os.environ, {"HOME": str(self.home / "loop")}), self.assertRaises(focus_doctor.Unreadable):
            focus_doctor.link_in(str(self.focus))

    def test_the_branch_that_the_log_names(self):
        path = self.tree("U1", merge=self.lead)
        self.put("units.md", UNITS + unit("U1", "planned") + unit("U2", "running"))
        add = ADD
        for line, found in ((add % ("U1", "/x/U1 -b b-U1", self.base), True), (add % ("U2", "/x/U1 -b b-U1", self.base), False),
                            ("- Done: U1 on branch `b-U1` from x", False), ("- Done: U2 after U1 on branch `b-U1`", False),
                            ("- Intent: U1 | run: x | at: %s@%s | files: none | stop: x" % (path, self.base), False),
                            (add % ("U1", "/x/U1", "b-U1"), None)):
            with self.subTest(line=line):
                self.put("log.md", LOG)
                self.append(entry(13, line))
                text = self.row(7)[0]
                if found is None:       # the branch is known, its base is not
                    self.assertIn("branch b-U1: no base sha", text)
                else:
                    self.assertEqual(text.startswith("row 7"), found)
                    self.assertEqual("no branch named" in text, not found)

    def test_a_worktree_that_the_row_names(self):
        path = self.tree("U1", merge=self.lead)
        self.put("units.md", UNITS + unit("U1", "planned", self.base, "`%s`" % path))
        self.assertTrue(self.row(7)[0].startswith("row 7"))

    def test_a_column_that_names_the_branch(self):
        self.tree("U1", merge=self.lead)
        self.put("units.md", "| unit | base sha | branch | state |\n|---|---|---|---|\n| U1 | %s | `b-U1` | planned |\n" % self.base)
        self.assertTrue(self.row(7)[0].startswith("row 7"))

    def test_no_default_branch_and_a_detached_target_are_unreadable(self):
        self.tree("U1")
        self.put("units.md", UNITS + unit("U1", "planned", self.base, "branch `b-U1`"))
        self.git("branch", "-m", "main", "master")
        self.assertEqual(self.doctor()[0], 0)
        self.git("branch", "-m", "master", "trunk")
        self.assertIn("no branch main or master", "\n".join(self.doctor()[1]))
        self.git("branch", "-m", "trunk", "main")
        self.git("checkout", "-q", "--detach", at=self.lead)
        self.assertEqual(self.doctor()[0], 2)

    def test_a_failing_git_is_unreadable(self):
        self.put("units.md", UNITS + unit("U1", "planned", self.base, "branch `b-U1`"))
        for body in ("exit 1", "exit 128", "echo x", "echo 'fatal: not a git repository: /x/.git' >&2; exit 128"):
            with self.subTest(body=body):
                self.stand_in("git", body)
                self.assertEqual(self.doctor()[0], 2)

    def test_one_failing_git_command_is_unreadable(self):
        self.tree("U1")
        self.put("units.md", UNITS + unit("U1", "planned", self.base, "branch `b-U1`"))
        real = shutil.which("git")
        for command, body in (("merge-base", "exit 2"), ("rev-list", "echo x"), ("symbolic-ref", "echo x"),
                              ("for-each-ref", '"%s" "$@"; echo "x refs/heads/y"' % real)):
            with self.subTest(command=command):
                self.stand_in("git", 'case "$*" in *" %s "*) %s; exit;; esac\nexec "%s" "$@"' % (command, body, real))
                self.assertEqual(self.doctor()[0], 2)
                (self.bin / "git").unlink()


@unittest.skipUnless(HAS_LSOF, "needs lsof")
class Left(Base):
    """Rows 13 and 16."""

    def setUp(self):
        super().setUp()
        self.in_repo()
        self.stand_in("lsof", "exit 1")

    def real_lsof(self):
        (self.bin / "lsof").unlink()

    def name_repo(self, state="running"):
        self.put("units.md", UNITS + unit("U1", state, self.base, "`src/a.py`"))

    def only(self, path, kind):
        """The worktree is listed with this class; only a clean one has the remove command."""
        lines = self.row(13)
        self.assertEqual(len(lines), 1, lines)
        clean = kind == "merged and clean"
        self.assertTrue(lines[0].startswith("row 13" if clean else "warning row 13"), lines)
        self.assertIn("%s: %s" % (path, kind), lines[0])
        self.assertEqual("git worktree remove" in lines[0], clean)
        self.assertIn("clean-up of `integrate.md`", lines[0])
        self.assertEqual(self.key(lines[0]), "doctor:13:%s" % path)
        return lines[0]

    def test_merged_and_clean_in_the_target_or_in_the_default_branch(self):
        self.real_lsof()
        self.name_repo()
        self.clean()        # the main worktree and the one of the target branch are left out
        for name, place in (("w 1", self.lead), ("w2", self.repo)):
            with self.subTest(place=place):
                self.git("worktree", "add", "-q", "-b", "b-" + name[-1], str(self.home / name), self.base)
                self.commit(self.home / name, "f" + name[-1])
                self.git("merge", "-q", "--no-edit", "b-" + name[-1], at=place)
                line = self.only(self.home / name, "merged and clean")
                quoted = "'%s'" % (self.home / name) if " " in name else self.home / name
                self.assertIn("`git worktree remove %s`" % quoted, line)
                self.git("worktree", "remove", str(self.home / name))

    def test_dirty(self):
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        self.write(path / "new.txt", "x")
        self.write(path / "x.log", "x")
        self.only(path, "dirty")
        (path / "new.txt").unlink()
        self.write(path / "a.txt", "changed")
        self.only(path, "dirty")

    def test_an_untracked_file_that_the_configuration_hides_is_dirty(self):
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        self.git("config", "status.showUntrackedFiles", "no")
        self.write(path / "new.txt", "x")
        self.only(path, "dirty")

    def test_ignored_files(self):
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        self.write(path / "x.log", "x")
        self.only(path, "ignored files")

    def test_not_merged(self):
        self.name_repo()
        self.only(self.tree("w"), "not merged")

    def test_in_use_comes_before_dirty(self):
        self.real_lsof()
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        self.write(path / "new.txt", "x")
        self.child(cwd=path)
        self.only(path, "in use")

    def test_unreadable_comes_first_and_is_exit_two(self):
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        for body in ("echo x >&2; exit 1", "exit 0", "exit 2", "kill -9 $$"):
            with self.subTest(body=body):
                self.stand_in("lsof", body)
                self.only(path, "unreadable")
                self.assertEqual(self.doctor()[0], 2)
        self.stand_in("lsof", "exit 1")
        self.only(path, "merged and clean")
        for body in ("echo x; exit 1", "echo x; exit 3", "echo x; echo y >&2; exit 1"):
            with self.subTest(body=body):
                self.stand_in("lsof", body)
                self.only(path, "in use")

    def test_a_folder_that_git_cannot_open_is_unreadable(self):
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        self.stand_in("lsof", "exit 1")
        (path / "shut").mkdir()
        (path / "shut").chmod(0)
        try:
            self.only(path, "unreadable")
        finally:
            (path / "shut").chmod(0o700)

    def test_a_program_that_takes_too_long_is_unreadable(self):
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        real, limits = subprocess.run, {}

        def run(argv, **more):
            limits.setdefault(argv[0], set()).add(more.get("timeout"))
            if argv[0] == "lsof":
                raise subprocess.TimeoutExpired(argv, more["timeout"])
            return real(argv, **more)

        with mock.patch.object(focus_doctor.subprocess, "run", run):
            code, lines = self.doctor()
        self.assertEqual(code, 2)
        self.assertIn("unreadable: cannot read lsof: TimeoutExpired", lines)
        self.assertEqual(limits, {"git": {10}, "lsof": {60}})
        self.assertTrue(path.is_dir())

    def test_a_failing_worktree_list_is_unreadable(self):
        self.name_repo()
        tree = "worktree /x\\nHEAD %s\\n\\n" % self.base
        for body in ("printf '%s'; exit 1" % tree, "printf '%s'; echo x >&2" % tree, "echo x", "printf 'worktree /x\\nHEAD y\\n'",
                     "echo 'fatal: not a git repository: /x/.git' >&2; exit 128"):
            with self.subTest(body=body):
                self.stand_in("git", body)
                self.assertEqual(self.doctor()[0], 2)
        self.stand_in("git", "printf '%s'" % tree)
        self.assertEqual(self.doctor()[0], 0)

    def test_a_worktree_that_is_not_there_is_no_finding(self):
        self.name_repo()
        shutil.rmtree(str(self.tree("w", merge=self.lead)))
        self.clean()

    def test_a_locked_one_says_so(self):
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        self.git("worktree", "lock", str(path))
        self.assertIn("merged and clean, locked", self.only(path, "merged and clean"))

    def test_each_place_that_names_a_repository(self):
        path = self.tree("w", merge=self.lead)
        self.clean()        # nothing names it
        scratch = "Scratch: %s (%s, lead)" % (self.home / "gone", self.repo)
        self.next(scratch)
        self.only(path, "merged and clean")
        self.next()
        self.append(entry(13, "- " + scratch))
        self.only(path, "merged and clean")
        self.put("log.md", LOG)
        self.put("units.md", "wait: `test -f %s/not/there.md`\n" % self.repo)
        self.only(path, "merged and clean")

    def test_git_writes_no_index(self):
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        index = Path(self.git("rev-parse", "--absolute-git-dir", at=path)) / "index"
        os.utime(str(path / "a.txt"), (1, 1))       # `git status` would refresh the index
        before = index.read_bytes()
        self.only(path, "merged and clean")
        self.assertEqual(index.read_bytes(), before)

    def test_a_scratch_folder(self):
        self.real_lsof()
        folder = self.home / "scratch"
        self.write(folder / "a" / "b.txt", "12345")
        self.next("Scratch: %s (%s, lead)" % (folder, self.repo))
        for rows, front in ((None, "warning row "), ([], "warning row "), (["merged", "running"], "warning row "),
                            (["merged", "done"], "row ")):
            with self.subTest(rows=rows):
                if rows is not None:
                    self.put("units.md", UNITS + "".join(unit("U%d" % i, s) for i, s in enumerate(rows)))
                line = self.one(16, front=front)
                self.assertIn("%s: 5 bytes, 2 entries, not in use |" % folder, line)
                self.assertEqual(self.key(line), "doctor:16:%s" % folder)
        self.child(cwd=folder / "a")
        self.assertIn(", in use |", self.one(16))
        shutil.rmtree(str(folder))
        self.clean()

    def test_a_link_in_the_path_of_a_scratch_folder_is_not_read(self):
        self.write(self.home / "real" / "s" / "b.txt", "12345")
        (self.home / "link").symlink_to(self.home / "real")
        (self.home / "dangling").symlink_to(self.home / "none")
        self.put("units.md", UNITS + unit("U1", "done"))
        self.stand_in("lsof", "exit 9")     # it is not asked
        for path in ("link/s", "link", "dangling"):
            with self.subTest(path=path):
                self.next("Scratch: %s (%s, lead)" % (self.home / path, self.repo))
                self.assertIn("%s: link, not read |" % (self.home / path), self.one(16, front="warning row "))

    def test_no_link_is_entered_by_git(self):
        path = self.tree("w", merge=self.lead)
        (self.home / "link").symlink_to(self.repo)
        real, seen = subprocess.run, []

        def run(argv, **more):
            seen.append(argv)
            return real(argv, **more)

        with mock.patch.object(focus_doctor.subprocess, "run", run):
            self.next("Scratch: %s" % (self.home / "link"))
            self.assertIn("link, not read", self.one(16, front="warning row "))
            self.next()
            self.put("units.md", "see `%s/a.txt`\n" % (self.home / "link"))
            line = self.one(13, front="warning row ")
        self.assertIn("a path not looked at for worktrees | %s/link/a.txt: link, not read |" % self.home, line)
        self.assertFalse([argv for argv in seen if str(self.home / "link") in " ".join(argv)])
        self.put("units.md", "")
        (self.repo / "inner").symlink_to("a.txt")       # the repository above a link is still found
        self.put("units.md", "see `%s/inner`\n" % self.repo)
        self.only(path, "merged and clean")

    def test_a_focus_folder_behind_a_link_is_not_entered(self):
        merged = self.tree("w", merge=self.repo)
        (self.home / "link").symlink_to(self.lead)
        inner = self.focus.relative_to(self.lead)
        self.put("units.md", UNITS + unit("U1", "planned", self.base, "branch `b-w`",
                                          "`test -f %s/r.md`" % (self.home / "link" / inner)))
        self.focus = self.home / "link" / inner
        real_run, seen = subprocess.run, []

        def run(argv, **more):
            seen.append(argv)
            return real_run(argv, **more)

        with mock.patch.object(focus_doctor.subprocess, "run", run):
            lines = self.doctor()[1][:-1]
            self.assertEqual([self.key(l) for l in lines], ["doctor:7:units.md:U1", "doctor:13:%s" % self.focus], lines)
            self.assertIn("%s: link, not read |" % self.focus, lines[1])
            self.assertEqual(seen, [])
            self.put("units.md", "see `%s`\n" % self.repo)     # the repository by its own path: the lead's tree is left out
            self.assertEqual([self.key(l) for l in self.row(13)], ["doctor:13:%s" % self.focus, "doctor:13:%s" % merged])
        self.assertFalse([argv for argv in seen if str(self.home / "link") in " ".join(argv)])

    def test_a_worktree_behind_a_link_is_not_entered(self):
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        path.rename(self.home / "moved")
        path.symlink_to(self.home / "moved")
        self.assertIn("%s: link, not read;" % path, self.only(path, "link, not read").replace(" |", ";"))

    def test_a_scratch_folder_that_cannot_be_read(self):
        folder = self.home / "scratch"
        self.next("Scratch: %s (%s, lead)" % (folder, self.repo))
        folder.write_text("x", encoding="utf-8")
        self.assertEqual(self.doctor()[0], 2)
        folder.unlink()
        folder.mkdir()
        self.stand_in("lsof", "exit 2")
        self.assertEqual(self.doctor()[0], 2)


class Fix(Base):
    def setUp(self):
        super().setUp()
        shutil.rmtree(str(self.focus / "cost"))
        self.record = self.focus / "doctor.log"

    def tree_of(self):
        return {str(p): p.read_bytes() if p.is_file() else None for p in self.home.rglob("*")}

    def test_it_makes_the_folder_once_and_nothing_else(self):
        before = self.tree_of()
        code, lines = self.doctor("--fix")
        self.assertEqual(code, 1)
        self.assertTrue(lines[0].startswith("row 11: no records |"), lines)
        self.assertEqual(lines[1], "--fix: made cost/, one line in doctor.log")
        text = b"2026-12-23 12:00 made cost/ (doctor:11:cost)\n"
        after = self.tree_of()
        self.assertEqual(after, dict(before, **{str(self.record): text, str(self.focus / "cost"): None}))
        self.doctor("--fix")
        self.assertEqual(self.tree_of(), after)

    def test_its_own_record_is_a_file_after_the_hand_back(self):
        self.marker()
        self.doctor("--fix")
        self.put("cost/f.cost", RECORD)
        os.utime(str(self.record), None)
        self.assertIn("`- Late file: doctor.log`", self.one(4))

    def test_it_appends_to_a_log_that_is_there(self):
        self.put("doctor.log", "old\n")
        self.doctor("--fix")
        self.assertEqual(self.record.read_text(encoding="utf-8"), "old\n2026-12-23 12:00 made cost/ (doctor:11:cost)\n")

    def test_without_the_option_nothing_is_made(self):
        before = self.tree_of()
        self.assertEqual(self.doctor()[0], 1)
        self.assertEqual(self.tree_of(), before)

    def refused(self, why, code=1):
        before = self.tree_of()
        done, lines = self.doctor("--fix")
        self.assertEqual(done, code)
        self.assertTrue(lines[-2].startswith("--fix: nothing repaired: ") and why in lines[-2], lines)
        self.assertEqual(self.tree_of(), before)

    def test_it_repairs_nothing_after_an_unreadable_row(self):
        (self.focus / "next.md").write_bytes(b"\xff")
        self.refused("unreadable", 2)

    def test_it_refuses_a_link_in_the_way(self):
        real = self.focus
        (self.home / "in").mkdir()
        (self.home / "in" / "link").symlink_to(self.focus)
        (self.home / "up").symlink_to(self.home / "in")
        (self.home / "in" / "deep").mkdir()
        shutil.copytree(str(self.focus), str(self.home / "in" / "deep" / "focus"))
        for path in ("in/link", "up/deep/focus"):
            with self.subTest(path=path):
                self.focus = self.home / path
                self.refused("is a link")
        self.focus = real

    def test_a_link_above_the_home_does_not_count_and_one_outside_the_home_does(self):
        (self.tmp / "up").symlink_to(self.home)
        self.focus = self.tmp / "up" / "focus"
        self.refused("is a link")
        with mock.patch.dict(os.environ, {"HOME": str(self.tmp / "up")}):
            self.assertIn("--fix: made cost/, one line in doctor.log", self.doctor("--fix")[1])

    def test_it_refuses_a_doctor_log_that_is_no_plain_file(self):
        other = self.home / "other"
        other.write_text("x", encoding="utf-8")
        for name, make in (("link", lambda: self.record.symlink_to(other)), ("dangling", lambda: self.record.symlink_to("no")),
                           ("folder", self.record.mkdir), ("second name", lambda: os.link(str(other), str(self.record)))):
            with self.subTest(name=name):
                make()
                self.refused("doctor.log")
                self.record.rmdir() if name == "folder" else self.record.unlink()

    def test_a_doctor_log_that_cannot_be_opened_stops_it_before_the_folder(self):
        for mode in (0o400, 0o200):     # its last byte is read too
            with self.subTest(mode=oct(mode)):
                self.put("doctor.log", "old\n").chmod(mode)
                code, lines = self.doctor("--fix")
                self.record.chmod(0o600)
                self.assertEqual((code, lines[-2]), (2, "--fix: failed"))
                self.assertFalse((self.focus / "cost").exists())

    def test_a_folder_that_cannot_be_made_leaves_no_doctor_log(self):
        for error, text in ((OSError("refused"), "--fix: refused"), (KeyError(SECRET), "row 11: KeyError")):
            with self.subTest(text=text), mock.patch.object(focus_doctor.os, "mkdir", side_effect=error):
                code, out, _ = self.tool(self.focus, "--kit-root", self.kit, "--fix")
                self.assertEqual(code, 2)
                self.assertIn("unreadable: %s\n--fix: failed\n" % text, out)
                self.assertFalse(self.record.exists())

    def test_a_line_that_cannot_be_appended_whole_takes_the_folder_back(self):
        real = os.write
        for old in (None, "old\n"):
            for name, write in (("error", mock.Mock(side_effect=OSError("full"))), ("short", lambda fd, data: real(fd, data[:5]))):
                with self.subTest(old=old, name=name):
                    if old:
                        self.put("doctor.log", old)
                    with mock.patch.object(focus_doctor.lead_handover.os, "write", write):
                        code, lines = self.doctor("--fix")
                    self.assertEqual((code, lines[-2]), (2, "--fix: nothing repaired: doctor.log could not be written"))
                    self.assertFalse((self.focus / "cost").exists())
                    self.assertEqual(self.record.exists(), bool(old))
        self.assertIn("--fix: made cost/, one line in doctor.log", self.doctor("--fix")[1])

    def test_the_condition_is_read_again(self):
        real = focus_doctor.link_in

        def link_in(path):
            (self.focus / "cost").mkdir(exist_ok=True)      # somebody makes it between the row and the repair
            return real(path)

        with mock.patch.object(focus_doctor, "link_in", link_in):
            code, lines = self.doctor("--fix")
        self.assertEqual((code, lines[-2]), (1, "--fix: nothing repaired: cost/ is there"))
        self.assertFalse(self.record.exists())


if __name__ == "__main__":
    unittest.main()
