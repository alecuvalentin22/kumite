import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import errno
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
        for argv in ([], [self.focus, "--saved", "3"], [self.focus, "--harness", "x"], [self.focus, "--fix"], [""],
                     [self.focus, "--saved", "3:" + "g" * 64], [self.focus, "x"]):
            with self.subTest(argv=argv):
                code, out, err = self.tool(*argv)
                self.assertEqual((code, out), (2, ""))
                self.assertTrue(err.startswith("usage error: "))

    def test_help_is_under_50_lines(self):
        code, out, err = self.tool("--help")
        self.assertEqual((code, err), (0, ""))
        self.assertLess(out.count("\n"), 50)
        for option in ("--saved", "--harness", "--kit-root"):
            self.assertIn(option, out)
        self.assertNotIn("--fix", out)

    def test_a_folder_that_is_not_there_checks_no_row(self):
        self.focus = self.home / "gone"
        code, lines = self.doctor()
        self.assertEqual((code, len(lines)), (2, 2))
        self.assertIn("rows checked: 0 of 16", lines[-1])
        self.assertFalse(self.focus.exists())

    def test_a_line_that_cannot_be_written_is_exit_two(self):
        class Full(io.StringIO):  # open, so Python 3.14.10 can ask it for colour; no write works
            def write(self, text):
                raise OSError(28, "No space left on device")

        with contextlib.redirect_stdout(Full()):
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

    def test_a_run_leaves_every_file_and_folder_as_it_was(self):
        shutil.rmtree(str(self.focus / "cost"))
        self.put("doctor.log", "old\n")
        self.marker("- agent a1: no file")
        self.append(entry(13, "- Done: x"))

        def state():
            return {str(p): (p.lstat().st_mode, p.lstat().st_mtime_ns, p.read_bytes() if p.is_file() else None)
                    for p in [self.focus] + list(self.focus.rglob("*"))}

        before = state()
        code, lines = self.doctor()
        self.assertEqual((code, len(lines)), (1, 4), lines)
        self.assertIn(" | `mkdir %s/cost` | " % self.focus, lines[2])
        self.assertEqual(self.tool(self.focus, "--fix")[0], 2)
        self.assertEqual(state(), before)

    def test_a_link_in_the_path_of_the_focus_folder_stops_the_run(self):
        real = self.focus
        (self.home / "in").mkdir()
        (self.home / "in" / "link").symlink_to(real)
        (self.home / "up").symlink_to(self.home)
        (self.home / "none").symlink_to(self.home / "nothing")
        for path in ("in/link", "up/focus", "none/focus"):
            with self.subTest(path=path), mock.patch.object(focus_doctor, "list_folder", side_effect=KeyError):
                self.focus = self.home / path
                self.assertEqual(self.doctor()[1], [
                    "unreadable: the path of the focus folder goes through a link: give the real path",
                    "rows checked: 0 of 16; broken 0, noted 0, warning 0, unreadable 1"])

    def test_a_link_that_is_not_below_the_home_does_not_count(self):
        (self.tmp / "up").symlink_to(self.home)
        self.focus = self.tmp / "up" / "focus"
        self.clean()        # the home by another name
        with mock.patch.dict(os.environ, {"HOME": str(self.tmp / "up")}):
            self.clean()
            (self.home / "link").symlink_to(self.home / "focus")
            self.focus = self.home / "link"         # below the home, that $HOME names through a link
            self.assertIn("goes through a link", self.doctor()[1][0])
        with mock.patch.dict(os.environ, {"HOME": str(self.bin)}):
            self.clean()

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
                                  ("", "0", "no answer"), ("x", "124", "exit 124"), ("x", "129", "exit 129"), ("x", "", "no .exit")):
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

    def test_an_exit_file_later_than_the_stop_that_shows_the_end_is_no_result(self):
        """As `check` says it: only an `.exit` older than that stop line lets the answer count."""
        self.marker("- agent a1: r/a1.txt", name="HANDED-BACK.12")
        self.stop("a1 interrupted")
        self.put("r/a1.txt", "x")
        path = self.put("r/a1.txt.exit", "0")
        for clock, late in (("10:19", False), ("10:21", True)):
            with self.subTest(clock=clock):
                stamp = datetime.strptime("2026-12-22 " + clock, "%Y-%m-%d %H:%M").timestamp()
                os.utime(str(path), (stamp, stamp))
                if late:
                    self.assertIn("a stop line shows its end before the .exit, not settled", self.one(1))
                else:
                    self.clean()
        self.assertEqual(self.settle("- Settled: run stopped at hand-back, no result: a1 (stop line 1)"), [])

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

    def two(self, agent, path):
        """The keys of row 1 with `a1: r/a1.txt` in HANDED-BACK.11 and this agent in HANDED-BACK."""
        self.marker("- agent a1: r/a1.txt", name="HANDED-BACK.11", number=11)
        self.marker("- agent %s: %s" % (agent, path))
        return [self.key(line)[len("doctor:1:"):] for line in self.row(1)]

    def test_agents_of_two_hand_backs_never_share_a_file(self):
        # Wrong versions: each marker is judged alone; only a shared `.exit` counts; the same agent in both is refused too.
        for name in ("a1", "own", "same", "mix"):
            self.put("r/%s.txt" % name, "x")
            self.put("r/%s.txt.exit" % name, "0")
        for name in ("same.txt", "mix.txt.exit"):
            (self.focus / "r" / name).unlink()
            os.link(str(self.focus / "r" / name.replace("same", "a1").replace("mix", "a1")), str(self.focus / "r" / name))
        for agent, name, shared in (("a2", "own", False), ("a2", "same", True), ("a2", "mix", True), ("a2", "a1", True),
                                    ("a1", "a1", False)):
            with self.subTest(agent=agent, name=name):
                self.assertEqual(self.two(agent, "r/%s.txt" % name), ["HANDED-BACK:a2", "HANDED-BACK.11:a1"] if shared else [])
        self.two("a2", "r/same.txt")
        self.append(entry(13, "- Cancelled: HANDED-BACK.11"))
        self.assertEqual(self.row(1), [])       # as in `check`, a cancelled marker shares nothing,
        self.put("log.md", LOG + entry(13, "- Cancelled: HANDED-BACK"))
        self.assertEqual([self.key(line) for line in self.row(1)], ["doctor:1:HANDED-BACK.11:a1"])     # but HANDED-BACK does

    def test_a_line_that_belongs_to_a_later_hand_back_settles_no_earlier_one(self):
        # Wrong versions: each marker is judged alone; a cancelled later marker bounds nothing; one that does not list the agent
        # bounds too. The answer is that of `lead_handover.py check`.
        line = "- Settled: resumed a1: running (stop line 1)"
        for agent, before, after, cancel, still in (
                ("a1", None, line, False, True), ("a1", line, line, False, False), ("a9", None, line, False, False),
                ("a1", None, line, True, True), ("a1", line, None, True, False), ("a9", None, line, True, False)):
            with self.subTest(agent=agent, before=before, cancel=cancel):
                log = LOG + (entry(13, before) if before else "") + entry(14, "- Done: x")
                self.marker("- agent a1: no file", name="HANDED-BACK.12")
                self.marker("- agent %s: no file" % agent, name="HANDED-BACK.14", number=14, count=log.count("\n"), digest=sha(log))
                log += (entry(15, after) if after else "") + (entry(16, "- Cancelled: HANDED-BACK.14") if cancel else "")
                self.put("log.md", log)
                self.marker(number=16, count=log.count("\n"), digest=sha(log))
                self.put("inbox.md", "")
                self.stop("a1 interrupted")
                self.stop(agent + " interrupted", number=14)
                self.stop(number=16)
                early = [self.key(row) for row in self.row(1) if "HANDED-BACK.12:" in row]
                self.assertEqual(early, ["doctor:1:HANDED-BACK.12:a1"] if still else [])
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    focus_doctor.lead_handover.main(["check", "--focus", str(self.focus), "--saved", "%d:%s" % (COUNT, sha(LOG))])
                self.assertEqual("  HANDED-BACK.12: agent a1: `interrupted`" in out.getvalue(), still)

    def test_one_unreadable_marker_hides_no_other(self):
        # Wrong version: the other markers are read for each one, and one that cannot be read ends the row.
        # Another: it ends the list of the markers, so those behind it in the order of the names are lost, or, by an error of
        # another kind, those before it too.
        self.marker("- agent a1: no file", name="HANDED-BACK.11", number=11)
        self.marker("- agent a2: no file")
        keys = ["doctor:1:HANDED-BACK:a2", "doctor:1:HANDED-BACK.11:a1"]
        for name in ("HANDED-BACK.10", "HANDED-BACK.3"):       # before and behind HANDED-BACK.11
            for digits in (False, True):
                with self.subTest(name=name, digits=digits):
                    path = self.focus / name
                    if digits:
                        self.put(name, "Log: entry 3, %s lines, sha256 %s\n" % ("9" * 4301, sha(LOG)))
                    else:
                        path.mkdir()
                    code, lines = self.tool(self.focus, "--kit-root", self.kit)[:2]
                    self.assertEqual([self.key(l) for l in lines.splitlines() if l.startswith("row 1:")], keys)
                    if not digits or hasattr(sys, "get_int_max_str_digits"):        # another Python reads the number
                        self.assertEqual(code, 2)
                        self.assertIn("unreadable: cannot read %s: " % path, lines)
                        self.assertNotIn("unreadable: row", lines)
                    path.unlink() if digits else path.rmdir()

    def test_a_cancelled_marker_that_cannot_be_read_leaves_an_earlier_one_open(self):
        # Wrong versions: it bounds nothing, so row 1 is clean; an older one leaves it open too; it hides the other markers.
        self.marker("- agent a1: no file", name="HANDED-BACK.12")
        self.marker("- agent a2: no file", number=16)
        self.stop("a1 interrupted")
        for name, still in (("HANDED-BACK.14", True), ("HANDED-BACK.3", False)):
            self.put("log.md", LOG + entry(13, "- Settled: resumed a1: running (stop line 1)") + entry(14, "- Done: x")
                     + entry(15, "- Cancelled: " + name))
            for kind in ("text", "folder", "gone"):
                with self.subTest(name=name, kind=kind):
                    path = self.focus / name
                    path.mkdir() if kind == "folder" else self.put(name, "Kit: 1\n") if kind == "text" else None
                    lines = self.doctor()[1]
                    self.assertEqual([self.key(l) for l in lines if l.startswith("row 1:")],
                                     ["doctor:1:HANDED-BACK:a2"] + ["doctor:1:HANDED-BACK.12:a1"] * still)
                    self.assertEqual(any(l.startswith("unreadable: cannot read %s: " % path) for l in lines), still)
                    path.rmdir() if kind == "folder" else path.unlink() if kind == "text" else None

    def test_an_open_marker_that_cannot_be_read_leaves_an_earlier_one_open(self):
        # Wrong versions: it bounds nothing, so row 1 is clean; an older one leaves it open too.
        self.marker("- agent a1: no file", name="HANDED-BACK.12")
        self.stop("a1 interrupted")
        self.append(entry(13, "- Settled: resumed a1: running (stop line 1)"))
        self.assertEqual(self.row(1), [])
        for name, still in (("HANDED-BACK", True), ("HANDED-BACK.14", True), ("HANDED-BACK.3", False)):
            for kind in ("folder", "bad byte"):
                with self.subTest(name=name, kind=kind):
                    path = self.focus / name
                    path.mkdir() if kind == "folder" else path.write_bytes(b"\xff")
                    code, lines = self.doctor()
                    path.rmdir() if kind == "folder" else path.unlink()
                    self.assertEqual([self.key(l) for l in lines if l.startswith("row 1:")], ["doctor:1:HANDED-BACK.12:a1"] * still)
                    self.assertEqual(code, 2)
                    self.assertTrue(any(l.startswith("unreadable: cannot read %s: " % path) for l in lines))

    def test_a_later_marker_with_no_known_bound_leaves_an_earlier_one_open(self):
        # Wrong versions: a count that is lost, or larger than the log, bounds nothing, so row 1 does not name marker 12; only a
        # cancelled marker counts, or only an open one; an older one leaves it open too; the smaller number of a file name is
        # believed against the marker's own entry number.
        log = LOG + entry(14, "- Done: x")
        lines = "%d lines" % log.count("\n")
        self.marker("- agent a1: no file", name="HANDED-BACK.12")
        self.stop("a1 interrupted")
        for name, cancel, own in (("HANDED-BACK", False, 14), ("HANDED-BACK.14", True, 14), ("HANDED-BACK.3", False, 3),
                                  ("HANDED-BACK.3", True, 3), ("HANDED-BACK.3", False, 14), ("HANDED-BACK.3", True, 14)):
            two = name == "HANDED-BACK.3" and own == 14
            self.put("log.md", log + entry(15, "- Settled: resumed a1: running (stop line 1)")
                     + (entry(16, "- Cancelled: " + name) if cancel else ""))
            for count in (lines, "x lines", "9999 lines"):
                with self.subTest(name=name, cancel=cancel, own=own, count=count):
                    path = self.marker("- agent a1: no file", name=name, number=own, count=log.count("\n"), digest=sha(log))
                    self.put(name, path.read_text(encoding="utf-8").replace(lines, count), -50)
                    out = self.doctor()[1]
                    path.unlink()
                    later = name != "HANDED-BACK.3" or two
                    self.assertEqual("doctor:1:HANDED-BACK.12:a1" in [self.key(l) for l in out if l.startswith("row 1:")],
                                     later or count == lines)
                    self.assertEqual(any(l.startswith("unreadable: cannot read %s: its %s" % (
                        path, "file name is not of entry 14" if two else "line count")) for l in out), two or later and count != lines)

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
        code, lines = self.doctor()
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
        path = self.focus / "HANDED-BACK.12"
        path.write_text(path.read_text(encoding="utf-8").replace("Time: 2026-12-22", "Time: 2026-13-45"), encoding="utf-8")
        self.clean()        # a field that cannot be read, though its count and hash can

    def test_the_files_are_listed_by_the_reader_of_lead_handover(self):
        self.marker()
        with mock.patch.object(focus_doctor.lead_handover, "scan_folder", return_value=[("r/late.txt", 2 ** 63)]) as scan:
            self.assertIn("`- Late file: r/late.txt`", self.one(4))
        scan.assert_called_once_with(str(self.focus), [])

    def test_a_cancelled_marker_that_cannot_be_read_gives_nothing(self):
        self.append(entry(13, "- Cancelled: HANDED-BACK.12"))
        path = self.focus / "HANDED-BACK.12"
        path.mkdir()
        self.clean()
        self.marker()       # row 4 now looks at the files of the folder, and still not into this one
        self.append(entry(14, "- Correction: written after hand-back 12, writer not known",
                          "- Late lines: %d-%d" % (COUNT + 1, COUNT + 3)))
        self.put(path.name + "/late.txt", "x", 0)
        lines = ["older markers: 1, 0 with an open line; --old-markers prints each line on its own",
                 "rows checked: 16 of 16; broken 0, noted 0, warning 0, unreadable 0"]
        self.assertEqual(self.doctor(), (0, lines))
        path.chmod(0)
        try:
            self.assertEqual(self.doctor(), (0, lines))
        finally:
            path.chmod(0o700)
        self.put("r/deep/late.txt", "x", 0)
        late = self.doctor()[1]
        self.assertTrue(late[0].startswith("row 4: "), late)
        self.assertIn("`- Late file: r/deep/late.txt`", late[0])
        self.assertEqual(late[1:-1], lines[:1])
        (self.focus / "HANDED-BACK").unlink()
        shutil.rmtree(str(path))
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
        plain = "\nIntent: 12 " + INTENT[len("- Intent: "):] + "\n\nRunning agents:\n"
        for heading in ("Written against:\n- Last log entry: 12 - commit none\n", "## Facts\n\n", "# Facts\n",
                        "Written against: the log\n"):
            rest = "\n# Now\n" + plain if heading.startswith("#") else plain      # a section ends at a heading
            with self.subTest(heading=heading):
                self.put("next.md", "# Next\n\n" + heading + good + rest + bad)
                self.clean()
                self.put("next.md", "# Next\n\n" + heading + bad + rest + good)
                self.assertIn("next.md: the first %d lines" % COUNT, self.one(15))
                self.put("next.md", "# Next\n\n" + heading + rest + good)
                self.assertIn("no hash to compare", self.one(15))
        rest = plain
        for text in (rest + good, good + rest, rest + "- Facts: x\n" + good,       # no heading: no facts
                     "## Facts about the check\n\n" + good + rest, "Written against the wind:\n" + good + rest,
                     "## Facts: about the check\n\n" + good + rest, "## Facts:\n\n" + good + rest,
                     "Facts: x\n" + good + rest, "## Not written against: x\n\n" + good + rest):
            with self.subTest(text=text):
                self.put("next.md", "# Next\n" + text)
                self.assertIn("no hash to compare", self.one(15))

    def test_a_heading_may_stand_behind_three_blanks(self):
        good = "- log.md: %d lines, sha256 %s\n" % (COUNT, sha(LOG))
        intent = "\nIntent: 12 " + INTENT[len("- Intent: "):] + "\n"
        for start in ("## Facts\n", "Written against:\n"):
            for later in (" ## Later\n", "   # Later\n", "##\n"):
                with self.subTest(start=start, later=later):
                    self.put("next.md", start + "- x\n" + later + good + intent)
                    self.assertIn("no hash to compare", self.one(15))
        self.put("next.md", "   ## Facts\n\n    # no heading\n   ### The log\n" + good + " ## Later\n" + intent)
        self.clean()

    def test_a_line_of_the_facts_needs_no_dash(self):
        good, bad = ("log.md: %d lines, sha256 %s\n" % (COUNT, digest) for digest in (sha(LOG), "0" * 64))
        rest = "\nIntent: 12 " + INTENT[len("- Intent: "):] + "\n"
        for heading in ("## Facts\n\n", "## Facts\n\nWhat it was written against:\n\n### The log\n", "Written against:\n"):
            with self.subTest(heading=heading):
                self.put("next.md", heading + good + rest)
                self.clean()
                self.put("next.md", heading + bad + rest)
                self.assertIn("next.md: the first %d lines" % COUNT, self.one(15))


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
        self.assertIn("no cost/ folder | cost: not there | `mkdir %s/cost` |" % self.focus, line)
        self.assertEqual(self.key(line), "doctor:11:cost")
        blank = self.focus.rename(self.home / "a b")
        out = self.tool(blank, "--kit-root", self.kit)[1]
        self.assertIn("| `mkdir '%s/cost'` |" % blank, out)
        blank.rename(self.focus)
        for name, text in ((None, ""), ("a.cost", ""), ("a.cost", " \n\n"), ("a.txt", RECORD)):
            with self.subTest(name=name, text=text):
                (self.focus / "cost").mkdir(exist_ok=True)
                if name:
                    self.put("cost/" + name, text)
                line = self.one(11)
                self.assertIn("row 11: no records |", line)
                self.assertNotIn("mkdir", line)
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
        self.put("r/a1.txt.exit", "0", datetime(2026, 12, 22, 10, 0).timestamp() - time.time())    # before the stop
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
                        code, lines = self.doctor()
                        self.assertEqual(code, 2)
                        self.assertTrue(any(l.startswith("unreadable: ") and name in l for l in lines), lines)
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

    def merged(self, name, how="--no-ff", place=None):
        """A branch with one commit that is merged; its head."""
        self.git("checkout", "-q", "-b", name, self.base)
        head = self.commit(self.repo, name.replace("/", "-") + ".txt")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-edit", how, name, at=place or self.lead)
        return head

    def cannot(self, why, name="U1"):
        line = self.one(7, front="warning row ")
        self.assertIn("cannot tell for %s | %s" % (name, why), line)
        self.assertEqual(self.key(line), "doctor:7:units.md:" + name)

    def test_a_planned_unit_that_is_merged(self):
        for name, state, place, branch in (("U1", "planned", self.lead, "lead"), ("U2", "ready", self.repo, "main"),
                                           ("U3", "planned (dispatching)", self.lead, "lead")):
            with self.subTest(state=state):
                head = self.merged("b-" + name, place=place)
                self.put("units.md", UNITS + unit(name + " x", state, "", "branch `b-%s`" % name))
                line = self.one(7)
                self.assertIn("it is merged: %s is in %s |" % (head, branch), line)
                self.assertEqual(self.key(line), "doctor:7:units.md:" + name)
                self.put("units.md", UNITS + unit(name, "running", self.base, "branch `b-%s`" % name))
                self.clean()

    def test_a_fast_forward_is_told_by_the_base_sha_only(self):
        head = self.merged("b-U1", "--ff-only")
        for base, told in ((self.base, True), (self.base[:7], True), ("", False), (head, False)):
            with self.subTest(base=base):
                self.put("units.md", UNITS + unit("U1", "planned", base, "`b-U1`"))
                if told:
                    self.assertIn("it is merged: %s is in lead |" % head, self.one(7))
                else:
                    self.cannot("branch b-U1: its head %s is in lead |" % head)

    def test_the_first_parent_line_of_each_branch_counts(self):
        """Merged with a merge commit into one branch, and the head of the other after a fast-forward."""
        for name, first, second in (("U1", self.lead, self.repo), ("U2", self.repo, self.lead)):
            with self.subTest(first=first.name):
                self.git("reset", "-q", "--hard", self.base, at=self.repo)
                self.git("reset", "-q", "--hard", self.base, at=self.lead)
                head = self.merged("b-" + name, place=first)
                self.git("merge", "-q", "--ff-only", "b-" + name, at=second)
                self.put("units.md", UNITS + unit(name, "planned", "", "`b-%s`" % name))
                self.cannot("branch b-%s: its head %s is in lead |" % (name, head), name)

    def test_a_base_that_is_no_ancestor_tells_nothing(self):
        self.merged("b-U1", "--ff-only")
        self.git("checkout", "-q", "-b", "side", self.base)
        side = self.commit(self.repo, "side.txt")
        self.git("checkout", "-q", "main")
        self.put("units.md", UNITS + unit("U1", "planned", side, "`b-U1`"))
        self.cannot("branch b-U1: its head")

    def test_what_names_a_branch_in_the_row(self):
        self.merged("b-U1")
        for files, named in (("branch `b-U1`", True), ("(b-U1), x", True), ("on b-U1.", True), ("b-U1: x", True),
                             ("x;b-U1", True), ("[b-U1]", True), ("b-U12", False), ("x/b-U1", False), ("B-U1", False),
                             ("b-U1/x", False), ("", False)):
            with self.subTest(files=files):
                self.put("units.md", UNITS + unit("U1", "planned", "", files))
                self.one(7) if named else self.cannot("no branch of it")

    def test_a_pipe_behind_a_backslash_is_in_its_cell(self):
        self.merged("b-U1")
        self.put("units.md", UNITS + "| U1 | `b-U1` | none | | `x \\| y` | d | planned | |\n")
        self.one(7)

    def test_three_columns_name_no_branch(self):
        self.merged("b-U1")
        for cells in ("| b-U1 | | t | d | planned | |", "| none | | b-U1 | d | planned | |", "| none | | t | d | planned | b-U1 |"):
            with self.subTest(cells=cells):
                self.put("units.md", UNITS + "| U1 | f %s\n" % cells)
                self.cannot("no branch of it")
        self.put("units.md", UNITS + "| U1 | f | none | | t | b-U1 | planned | |\n")
        self.one(7)

    def test_a_branch_with_the_name_of_the_unit(self):
        for name, told in (("u1", True), ("F-u1", True), ("g-U1", False), ("U1-f", False)):
            with self.subTest(name=name):
                head = self.merged(name)
                self.put("units.md", UNITS + unit("`U1`: the first", "planned"))
                self.assertIn(head, self.one(7)) if told else self.cannot("no branch of it")
                self.git("branch", "-D", name)

    def test_the_target_and_the_default_branch_are_no_candidates(self):
        self.merged("x")        # `main` is now behind `lead`
        self.git("merge", "-q", "--no-ff", "--no-edit", "main", at=self.lead)
        self.put("units.md", UNITS + unit("main", "planned", self.base, "`lead` and `main`"))
        self.cannot("no branch of it", "main")

    def test_a_head_in_neither_branch_cannot_be_told(self):
        self.git("checkout", "-q", "-b", "b-U1", self.base)
        head = self.commit(self.repo, "u.txt")
        self.git("checkout", "-q", "main")
        self.put("units.md", UNITS + unit("U1", "planned", self.base, "`b-U1`"))
        self.cannot("no branch of it")
        self.assertNotIn(head, self.one(7, front="warning row "))

    def test_a_merged_candidate_counts_before_the_others(self):
        self.git("branch", "a-U1", self.base)
        head = self.merged("b-U1")
        self.git("checkout", "-q", "-b", "c-U1", self.base)
        self.commit(self.repo, "c.txt")
        self.git("checkout", "-q", "main")
        self.put("units.md", UNITS + unit("U1", "planned", self.base, "`a-U1` `b-U1` `c-U1`"))
        self.assertIn(head, self.one(7))

    def test_no_line_of_the_log_and_no_path_names_a_branch(self):
        self.merged("b-U1")
        add = "- Intent: %s | run: git worktree add %s -b b-U1 %s | at: %s@%s | files: none | stop: x"
        for name in ("U1", "U9"):
            text = add % (name, self.home / "U1", self.base, self.repo, self.base)
            self.put("log.md", LOG)
            self.append(entry(13, text))
            self.next(intent="13 " + text[len("- Intent: "):])
            self.put("units.md", "")
            self.clean()
            self.put("units.md", UNITS + unit("U1", "planned", self.base))
            self.cannot("no branch of it")
        self.git("worktree", "add", "-q", str(self.home / "w"), "b-U1")
        self.put("units.md", UNITS + unit("U1", "planned", self.base, "`%s`" % (self.home / "w")))
        self.assertIn("cannot tell for U1 | no branch of it", self.row(7)[0])

    def test_a_path_that_cannot_be_looked_up_is_unreadable(self):
        (self.home / "loop").symlink_to(self.home / "loop")
        with mock.patch.dict(os.environ, {"HOME": str(self.home / "loop")}), self.assertRaises(focus_doctor.Unreadable):
            focus_doctor.link_in(str(self.focus))
        self.put("units.md", UNITS + unit("U1", "running"))
        real = os.stat

        def stat(path, *args, **more):
            if str(path) == str(self.repo):      # only to see which repository it is
                raise PermissionError(13, "refused")
            return real(path, *args, **more)

        with mock.patch.object(focus_doctor.os, "stat", stat):
            self.assertIn("unreadable: cannot read %s: " % self.repo, "\n".join(self.doctor()[1]))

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
        self.merged("b-U1")
        self.put("units.md", UNITS + unit("U1", "planned", self.base, "branch `b-U1`"))
        real = shutil.which("git")
        for command, body in (("merge-base", "exit 2"), ("rev-list", "echo x"), ("symbolic-ref", "echo x"),
                              ("for-each-ref", '"%s" "$@"; echo "x refs/heads/y"' % real)):
            with self.subTest(command=command):
                self.stand_in("git", 'case "$*" in *" %s "*) %s; exit;; esac\nexec "%s" "$@"' % (command, body, real))
                self.assertEqual(self.doctor()[0], 2)
                (self.bin / "git").unlink()


class Left(Base):
    """Rows 13 and 16."""

    def setUp(self):
        super().setUp()
        self.in_repo()
        self.stand_in("lsof", "exit 1")

    def real_lsof(self):
        if not HAS_LSOF:
            self.skipTest("needs lsof")
        (self.bin / "lsof").unlink()

    def other(self, name="other"):
        """A second repository, with one worktree that is merged and clean."""
        repo = self.home / name
        repo.mkdir(parents=True)
        self.git("init", "-q", at=repo)
        self.git("symbolic-ref", "HEAD", "refs/heads/main", at=repo)
        self.commit(repo)
        tree = self.home / "left"
        self.git("worktree", "add", "-q", "-b", "b-left", str(tree), at=repo)
        return repo, tree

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

    def test_the_default_branch_is_local_main_and_master_only_without_it(self):
        # Real git and the real tool; `lsof` (setUp of Left) and the tool's `clock` (setUp of Base) are replaced.
        self.name_repo()
        self.git("checkout", "-q", "-b", "trunk")
        path = self.tree("w", merge=self.repo)
        self.only(path, "not merged")           # only the checked-out branch `trunk` holds it
        self.git("branch", "master", "trunk")
        self.only(path, "not merged")
        self.git("branch", "-D", "main")
        # Wrong version: without `main` the checked-out branch counts, once there is a `master`.
        self.git("reset", "-q", "--hard", self.base)
        self.only(path, "merged and clean")     # only `master` holds it
        self.git("branch", "-f", "master", self.base)
        self.git("merge", "-q", "--no-edit", "b-w")
        self.only(path, "not merged")           # only `trunk` holds it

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

    def test_a_file_system_that_lsof_may_not_look_at(self):
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        pair = "lsof: WARNING: can't stat() %s file system %s\n      Output information may be incomplete.\n"
        far, near = pair % ("fuse.portal", "/run/user/1/doc"), pair % ("tracefs", str(path) + "-2")
        first, second = far.splitlines(True)
        for text, kind in ((far, "merged and clean"), (far + near, "merged and clean"),
                           (pair % ("x", "/"), "unreadable"), (pair % ("x", self.home), "unreadable"),
                           (pair % ("x", path), "unreadable"), (pair % ("x", path / "in"), "unreadable"),
                           (far + pair % ("x", path / "in"), "unreadable"), (far + "x\n", "unreadable"),
                           ("x\n" + far, "unreadable"), (first, "unreadable"), (second, "unreadable"),
                           (first + "x\n" + second, "unreadable"), (pair % ("x", "/a\\xc3"), "unreadable")):
            with self.subTest(text=text):
                self.write(self.tmp / "errors", text)
                self.stand_in("lsof", 'cat "%s" >&2; exit 1' % (self.tmp / "errors"))
                self.only(path, kind)
        self.write(self.tmp / "errors", far)
        for end, kind in (("exit 0", "unreadable"), ("echo x; exit 1", "in use")):
            self.stand_in("lsof", 'cat "%s" >&2; %s' % (self.tmp / "errors", end))
            self.only(path, kind)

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

    def listed(self, text):
        """What `list_trees` returns when `git` answers with this text."""
        done = subprocess.CompletedProcess([], 0, os.fsencode(text), b"")
        with mock.patch.object(focus_doctor.subprocess, "run", return_value=done):
            return focus_doctor.list_trees("/asked")

    def another_form(self, text):
        with self.assertRaises(focus_doctor.Unreadable) as caught:
            self.listed(text)
        self.assertEqual(str(caught.exception), "cannot read /asked: git worktree list failed or has another form")

    def test_the_forms_of_a_path_that_git_lists(self):
        head = {"HEAD": "a" * 40, "branch": "refs/heads/main"}
        for path, good in (("/a/b", True), ("C:/a b", True), ("z:/a", True), ("//server/share", True), ("/", True),
                           ("C:/", True), ("a/b", False), ("C:x", False), ("C:\\x", False), ("CC:/x", False),
                           ("1:/x", False), ("\u00e9:/x", False), (":/x", False)):
            for rest in (head, {"bare": ""}):
                one, other = dict(rest, worktree=path), dict(head, worktree="/other")
                for trees in ([one, other], [other, one]):
                    text = "".join("worktree %s\n%s\n" % (tree["worktree"], "".join(
                        (name + " " + value).strip() + "\n" for name, value in tree.items() if name != "worktree")) for tree in trees)
                    with self.subTest(text=text):
                        if good:
                            self.assertEqual(self.listed(text), trees)
                        else:
                            self.another_form(text)

    def test_a_field_that_stands_twice_in_a_record_is_another_form(self):
        head = "HEAD " + "a" * 40
        whole = ["worktree /a", head, "branch refs/heads/main", "detached", "bare", "locked", "prunable"]
        self.assertEqual([line.split(" ")[0] for line in whole], list(focus_doctor.TREE_KEYS))
        twice = [whole[:k] + [line] + whole[k:] for k, line in enumerate(whole)]
        twice += [["worktree a/b", "worktree /a", head, "detached"], ["worktree /a", "worktree /b", head, "detached"],
                  ["worktree /a", "HEAD y", head, "detached"]]
        other = "worktree /other\n%s\ndetached\n\n" % head
        for lines in [whole] + twice:
            record = "\n".join(lines) + "\n\n"
            for text in (record + other, other + record):
                with self.subTest(text=text):
                    if lines is whole:
                        self.assertEqual(len(self.listed(text)), 2)
                    else:
                        self.another_form(text)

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

    def test_a_worktree_that_is_not_there_is_gone(self):
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        shutil.rmtree(str(path))
        self.stand_in("lsof", "exit 9")     # it is not asked
        self.assertIn("`git -C %s worktree prune --dry-run`" % self.repo, self.only(path, "gone"))
        self.assertEqual(self.doctor()[0], 0)

    def test_a_locked_one_says_so(self):
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        self.git("worktree", "lock", str(path))
        self.assertIn("merged and clean, locked", self.only(path, "merged and clean"))

    def test_each_place_that_names_a_repository(self):
        repo, path = self.other()
        self.clean()        # nothing names it
        scratch = "Scratch: %s (%s, lead)" % (self.home / "gone", repo)
        self.next(scratch)
        self.only(path, "merged and clean")
        self.next()
        self.append(entry(13, "- " + scratch))
        self.only(path, "merged and clean")
        self.put("log.md", LOG)
        self.put("units.md", "wait: `test -f %s/a.txt`\n" % repo)
        self.only(path, "merged and clean")
        self.put("units.md", "")
        (repo / "s").mkdir()
        self.next("Scratch: %s/s (/none, main)" % repo)       # the repository that holds a scratch folder
        self.only(path, "merged and clean")

    def test_the_repository_of_the_focus_folder_is_always_judged(self):
        path = self.tree("w", merge=self.lead)
        for text in (None, "", UNITS + unit("U1", "running"), "| unit |\n"):
            with self.subTest(text=text):
                if text is not None:
                    self.put("units.md", text)
                self.only(path, "merged and clean")

    def test_a_path_with_a_blank_is_read_whole(self):
        repo, path = self.other("Team A/other")
        self.git("init", "-q", at=self.home)            # a cut path would lead to this one
        (self.home / "Team").mkdir()
        for text in ("`%s/a.txt`", "(`%s/a.txt`).", "`x` and `%s/a.txt`", "`%s/a.txt`, `x`", "``%s/a.txt``"):
            for form in (UNITS + unit("U1", "running", wait="%s"), "see %s\n"):
                with self.subTest(text=text, form=form):
                    self.put("units.md", form % (text % repo))
                    self.only(path, "merged and clean")

    def test_a_word_is_a_path(self):
        repo, path = self.other("o|r")
        for text in ("%s/a.txt", "`test -f %s/a.txt`", "x, %s; y", "`cat x; ls %s`"):
            for form, pipe in ((UNITS + unit("U1", "running", wait="%s"), "\\|"), ("see %s\n", "|")):
                with self.subTest(text=text, form=form):
                    self.put("units.md", form % (text % str(repo).replace("|", pipe)))
                    self.only(path, "merged and clean")
        self.put("units.md", "`~/o|r/a.txt`\n")
        self.only(path, "merged and clean")

    def test_an_escaped_pipe_in_a_cell_is_a_pipe(self):
        repo, path = self.other("a|b")
        for text in ("`test -f %s/a.txt`", "`%s/a.txt`", "%s"):
            with self.subTest(text=text):
                self.put("units.md", UNITS + unit("U1", "running", wait=text % str(repo).replace("|", "\\|")))
                self.only(path, "merged and clean")

    def test_each_cell_tells_by_itself_where_a_path_ends(self):
        repo, path = self.other()
        (self.home / "other report").mkdir()        # in no repository: only the command leads to the worktree
        command = "%s report" % repo
        for quoted in ("`%s`", "` %s `", "see `%s`", "`%s`, `x`"):
            for cells in ((command, quoted % command), (quoted % command, command)):
                with self.subTest(cells=cells):
                    self.put("units.md", UNITS + "| U1 | f | none | | %s | %s | running | |\n" % cells)
                    self.only(path, "merged and clean")
        self.put("units.md", UNITS + "| U1 | f | none | | `%s` | `%s` | running | |\n" % (command, command))
        self.clean()

    def test_a_path_that_cannot_be_told_is_named_and_not_cut(self):
        repo, _ = self.other("Team")
        for text in ("`%s A/x.md`", "`%s/a.txt --quiet`", "`%s,/x`", "%s(old)/x.md", 'x %s/"a b"/x.md', '`test -f %s"."`',
                     "`test -f '%s/a.txt'`", '`until [ -f "%s/a.txt" ]; do x; done`', "`%s`/x", "`%s`.bak", "x`%s`", "%s`x`",
                     "%s\\ A/x.md", "%s/*", "%s/$X", "(%s)", "--at=%s", "`%s (old)/x`", "**%s**", "\u201c%s\u201d",
                     "$X/a %.0s", '"$X" %.0s', "~name/x %.0s", "`git -C ~name status` %.0s"):
            for form in ("\n%s\n", "\n| %s | %s |\n"):
                with self.subTest(text=text, form=form):
                    self.put("units.md", form.replace("%s", text % repo))
                    line = [l for l in self.doctor()[1] if re.match(r"(?:warning )?row 13: ", l)]
                    self.assertEqual(len(line), 1, line)
                    self.assertIn("warning row 13: path not read | units.md line 2 | ", line[0])
                    self.assertEqual(self.key(line[0]), "doctor:13:units.md:2")
                    self.assertNotIn(str(repo), line[0])

    def test_a_word_that_holds_no_path_from_the_root_gives_no_line(self):
        self.put("units.md", "it isn't `src/*.py`, (a/b), \"a/b.md\", <br>, https://x.y/z (https://x.y/z), $5, ~10, `a` / `b`\n")
        self.clean()

    def test_a_path_that_is_not_there_is_not_shortened(self):
        repo, path = self.other()
        for text in ("`%s/gone/x.md`", "see %s.", "`%s.`", "%s/a.txt/x", "%s/gone:"):
            with self.subTest(text=text):
                self.put("units.md", text % repo + "\n")
                self.clean()
        self.put("units.md", "")
        for scratch in ("%s/gone (/none, main)", "/none (%s/gone, main)", "/none (%s., main)"):
            with self.subTest(scratch=scratch):
                self.next("Scratch: " + scratch % repo)
                self.clean()

    def test_git_writes_no_index(self):
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        index = Path(self.git("rev-parse", "--absolute-git-dir", at=path)) / "index"
        os.utime(str(path / "a.txt"), (1, 1))       # `git status` would refresh the index
        before = index.read_bytes()
        self.only(path, "merged and clean")
        self.assertEqual(index.read_bytes(), before)

    def test_a_scratch_folder(self):
        """Only its path, and that it is there: it is not entered, and `lsof` is not asked."""
        folder = self.home / "scratch"
        self.write(folder / "a" / "b.txt", "12345")
        self.next("Scratch: %s/ (%s, lead)" % (folder, self.repo))
        self.stand_in("lsof", "exit 9")
        folder.chmod(0)
        try:
            for rows, front in ((None, "warning row "), ([], "warning row "), (["merged", "running"], "warning row "),
                                (["merged", "done"], "row ")):
                with self.subTest(rows=rows):
                    if rows is not None:
                        self.put("units.md", UNITS + "".join(unit("U%d" % i, s) for i, s in enumerate(rows)))
                    line = self.one(16, front=front)
                    self.assertIn(" | %s/: it is there | " % folder, line)
                    self.assertEqual(self.key(line), "doctor:16:%s/" % folder)
        finally:
            folder.chmod(0o700)
        shutil.rmtree(str(folder))
        self.clean()

    def test_a_scratch_line_of_the_form(self):
        repo, path = self.other("Team A/other")
        folder = self.home / "Team(old)" / "check, out"
        folder.mkdir(parents=True)
        for text in ("%s (%s, main)", "`%s` (`%s`, `main`)", "%s (%s, a,b) "):
            with self.subTest(text=text):
                self.next("Scratch: " + text % (folder, repo))
                self.assertIn(" | %s: it is there | " % folder, self.row(16)[0])
                self.only(path, "merged and clean")

    def test_a_scratch_line_of_another_form_is_named_and_not_cut(self):
        repo = self.other()[0]
        team = self.home / "Team"
        team.mkdir()
        for text in ("{t} (/scratch ({r}, main)", "{t} (old)/x ({r}, main)", "{t}", "`{t}`", "{t} ({r})", "{t} ({r}, main) (x)",
                     "{t} ({r}, main, x)", "{t} ({r}, main).", "{t} (%s)" % SECRET, '"{t}" ({r}, main)', "$X/s ({r}, main)",
                     "{t}\\ A ({r}, main)", '{t} ("{r}", main)', "/none (~name/x, main)"):
            with self.subTest(text=text):
                self.next("Scratch: " + text.format(t=team, r=repo))
                line = self.one(16, front="warning row ")
                self.assertIn("path not read | next.md line 6 | ", line)
                self.assertEqual(self.key(line), "doctor:16:next.md:6")

    def test_a_scratch_path_that_is_not_absolute_is_not_taken(self):
        repo, _ = self.other()
        (self.focus / "s").mkdir()
        self.next("Scratch: s (%s, lead)" % os.path.relpath(str(repo)))
        self.clean()

    def test_a_scratch_path_that_starts_at_the_home_is_not_taken(self):
        (self.home / "scratch").mkdir()
        for path in ("~/scratch", "`~/scratch`", "~"):
            with self.subTest(path=path):
                self.next("Scratch: %s (%s, lead)" % (path, self.repo))
                self.clean()
        path = self.other()[1]      # the repository is still found, for row 13
        self.next("Scratch: ~/scratch (~/other, lead)")
        self.only(path, "merged and clean")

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
        repo, path = self.other()
        (self.home / "link").symlink_to(repo)
        real, seen = subprocess.run, []

        def run(argv, **more):
            seen.append(argv)
            return real(argv, **more)

        with mock.patch.object(focus_doctor.subprocess, "run", run):
            self.next("Scratch: %s (/none, main)" % (self.home / "link"))
            self.assertIn("link, not read", self.one(16, front="warning row "))
            self.next()
            self.put("units.md", "see `%s/a.txt`\n" % (self.home / "link"))
            line = self.one(13, front="warning row ")
        self.assertIn("a path not looked at for worktrees | %s/link/a.txt: link, not read |" % self.home, line)
        self.assertFalse([argv for argv in seen if str(self.home / "link") in " ".join(argv)])
        self.put("units.md", "")
        (repo / "inner").symlink_to("a.txt")        # the repository above a link is still found
        self.put("units.md", "see `%s/inner`\n" % repo)
        self.only(path, "merged and clean")

    def test_a_worktree_behind_a_link_is_not_entered(self):
        self.name_repo()
        path = self.tree("w", merge=self.lead)
        path.rename(self.home / "moved")
        path.symlink_to(self.home / "moved")
        self.assertIn("%s: link, not read;" % path, self.only(path, "link, not read").replace(" |", ";"))


# Lines on markers, by hand. HANDED-BACK.<n> stands for the marker and <id> for the agent or pid.
ROW1 = ("row 1: agent <id> was cut off or has no result | HANDED-BACK.<n>: %s, not settled in log.md | ask the harness for "
        "`<id>`; %s | doctor:1:HANDED-BACK.<n>:<id>")
NO_FILE = ROW1 % ("no file", "resume it only if a stop line shows it `interrupted` or `unknown` and it ended before its final answer")
NEVER = "it is a command-line run: never resume it"
NOT_SHOWN = "the marker does not show what kind of agent it is: do not resume it"
NO_ANSWER = ROW1 % ("no answer and no .exit", NEVER)
ROW2 = ("row 2: a background process was cut off | HANDED-BACK.<n>: pid <id> %s | its output is no result: run the step again%s | "
        "doctor:2:HANDED-BACK.<n>:<id>")
ROW4 = ("row 4: lines or files after the hand-back | HANDED-BACK%s: lines %s, %d files | one correction entry with the lines "
        "`- Correction: written after hand-back %s, writer not known`, %s; when that is done, a later log entry with the line "
        "`- Handled: doctor:4:%s` | doctor:4:%s")
ROW8 = "row 8: a marker without its fields | HANDED-BACK.<n> | the fields, %s | doctor:8:HANDED-BACK.<n>"
ROW15 = ("row 15: the log does not match its hash | HANDED-BACK.<n>: the first %d lines of log.md (it has %d) | stop and tell the "
         "main session | doctor:15:HANDED-BACK.<n>" % (COUNT, COUNT))
SUM = "older markers: %d, %d with an open line; --old-markers prints each line on its own"
FIFTY = sorted(str(n) for n in range(1, 51))        # the order of the names
ALL = " ".join(FIFTY)


def put_in(words, number, who=""):
    """A line of today; `number` None is HANDED-BACK. With no number and no id the line is taken as it is."""
    if not number and not who:
        return words
    return words.replace("HANDED-BACK.<n>", "HANDED-BACK." + number if number else "HANDED-BACK").replace("<id>", who)


def alone(line):
    """A line of today that is not on an older marker or is never grouped."""
    return line, None, ""


def group(words, items):
    return "grouped %s | %s: %s" % (words, "<id>: <n>" if "<id>" in words else "<n>", items)


def not_kept(today, new):
    """What is broken in the lines `new`: from them each line of `today`, a (words, number, id), is made again, as often as
    it is there; all lines with the same words stand in one place, that of the first; each id has its numbers in their order."""
    bad, made, places = [], [], {}
    for k, (words, number, who) in enumerate(today):
        places.setdefault(words if number else k, []).append((words, number, who))
    if len(new) != len(places):
        bad.append("places")
    for line, members in zip(new, places.values()):
        words, ids = members[0][0], {}
        for _, number, who in members:
            ids.setdefault(who, []).append(number)
        if len(members) == 1:
            bad += [] if line == put_in(*members[0]) else ["line"]
        elif not line.startswith("grouped " + words + " | "):
            bad.append("place or words")
        else:
            items = [item.rpartition(": ") for item in line[len("grouped " + words + " | "):].partition("<n>: ")[2].split("; ")]
            if [(who, numbers.split(" ")) for who, _, numbers in items] != list(ids.items()):
                bad.append("ids or numbers")
    for line in new:
        head, _, tail = line.rpartition(" | <id>: <n>: " if " | <id>: <n>: " in line else " | <n>: ")
        for item in tail.split("; ") if line.startswith("grouped ") else ():
            who, _, numbers = item.rpartition(": ")
            made += [put_in(head[len("grouped "):], number, who) for number in numbers.split(" ")]
        made += [] if line.startswith("grouped ") else [line]
    return bad + ([] if sorted(made) == sorted(put_in(*x) for x in today) else ["today's lines"])


class OlderMarkers(Base):
    """`grouped`, `older markers:` and `--old-markers`. Each case makes its folder and gives, by hand, today's lines on markers,
    the new lines and the two numbers of the sum line."""

    def hand_back(self, number, *items, **more):
        """A marker with nothing after it; `number` None is HANDED-BACK."""
        log = (self.focus / "log.md").read_text(encoding="utf-8")
        more.setdefault("digest", sha(log))
        return self.marker(*items, name="HANDED-BACK" + (".%s" % number if number else ""), number=int(number or 60),
                           count=log.count("\n"), **more)

    def agents(self, numbers, *ids, answer="no file", latest=()):
        for number in numbers:
            self.hand_back(number, *["- agent %s: %s" % (who, answer) for who in ids])
        self.hand_back(None, *latest)

    def cancel(self, *numbers):
        self.append(entry(13, *["- Cancelled: HANDED-BACK.%s" % n for n in numbers]))

    def no_right(self, name):
        path = self.focus / name
        path.chmod(0)
        return alone("unreadable: cannot read %s: [Errno 13] Permission denied: '%s'" % (path, path))

    def fifty_with_two_agents_each(self):
        for n in FIFTY:
            self.hand_back(n, "- agent wk-x%s0: no file" % n, "- agent wk-x%s1: no file" % n)
        self.hand_back(None, "- agent wk-x500: no file")
        return ([(NO_FILE, None, "wk-x500")] + [(NO_FILE, n, "wk-x%s%d" % (n, k)) for n in FIFTY for k in (0, 1)],
                [put_in(NO_FILE, None, "wk-x500"),
                 group(NO_FILE, "; ".join("wk-x%s0: %s; wk-x%s1: %s" % (n, n, n, n) for n in FIFTY))], (50, 50))

    def one_old_problem(self):
        self.hand_back(9, "- agent wk-b1: no file")
        self.hand_back(12)
        return [(NO_FILE, "9", "wk-b1")], [put_in(NO_FILE, "9", "wk-b1")], (1, 1)

    def one_agent_in_the_latest_and_three_old(self):
        self.agents("789", "wk-a1", latest=["- agent wk-a1: no file"])
        return ([(NO_FILE, n, "wk-a1") for n in (None, "7", "8", "9")],
                [put_in(NO_FILE, None, "wk-a1"), group(NO_FILE, "wk-a1: 7 8 9")], (3, 3))

    def one_agent_with_other_words_in_the_old(self):
        self.agents("9", "wk-a1", answer="r/a1.txt", latest=["- agent wk-a1: no file"])
        return ([(NO_FILE, None, "wk-a1"), (NO_ANSWER, "9", "wk-a1")],
                [put_in(NO_FILE, None, "wk-a1"), put_in(NO_ANSWER, "9", "wk-a1")], (1, 1))

    def ids_that_are_words_of_the_line(self):
        self.agents("12", "never", "not", answer="x")
        return [(NO_ANSWER, n, who) for n in "12" for who in ("never", "not")], [group(NO_ANSWER, "never: 1 2; not: 1 2")], (2, 2)

    def long_answer_names_like_markers(self):
        names = ["HANDED-BACK." + d * 4301 for d in "12"]
        self.agents("", latest=["- agent a: " + names[0], "- agent b: " + names[1]])
        today = ["unreadable: cannot read %s: %s" % (self.focus / n, OSError(errno.ENAMETOOLONG, os.strerror(errno.ENAMETOOLONG),
                                                                            str(self.focus / n))) for n in names]
        return [alone(line) for line in today], today, None

    def unreadable_answers_named_like_markers(self):
        self.hand_back(3)
        self.hand_back(4)
        for n in "34":
            self.put("r/HANDED-BACK." + n, "x")
            self.put("r/HANDED-BACK.%s.exit" % n, "0")
        self.hand_back(None, "- agent a: r/HANDED-BACK.3", "- agent b: r/HANDED-BACK.4")
        today = [self.no_right("r/HANDED-BACK." + n) for n in "34"]
        return today, [put_in(*x) for x in today], (2, 0)

    def exit_codes_that_are_the_ids(self):
        for n in ("30", "31"):
            self.hand_back(n, "- agent 1%s: r/%s.txt" % (n, n))
            self.put("r/%s.txt" % n, "x")
            self.put("r/%s.txt.exit" % n, "1" + n)
        self.hand_back(None)
        today = [(ROW1 % ("exit 1" + n, NEVER), n, "1" + n) for n in ("30", "31")]
        return today, [put_in(*x) for x in today], (2, 2)

    def two_agents_in_the_other_order(self):
        for n, ids in (("7", "ab"), ("8", "ba"), ("9", "aba")):
            self.hand_back(n, *["- agent %s: no file" % who for who in ids])
        self.hand_back(None)
        twice = [alone(put_in(ROW8 % "unreadable: agents", "9")), alone("unreadable: cannot read %s: its line count (log.md has %d "
                                                                       "lines) or its agents" % (self.focus / "HANDED-BACK.9", COUNT))]
        unknown = ROW1 % ("no file", NOT_SHOWN)
        return ([(NO_FILE, n, who) for n, ids in (("7", "ab"), ("8", "ba")) for who in ids]
                + [(unknown, "9", who) for who in "aba"] + twice,
                [group(NO_FILE, "a: 7 8; b: 7 8"), group(unknown, "a: 9 9; b: 9")] + [put_in(*x) for x in twice], (3, 3))

    def fifty_with_two_agents_in_turn(self):
        for n in FIFTY:
            self.hand_back(n, *["- agent %s: no file" % who for who in ("ab" if int(n) % 2 else "ba")])
        self.hand_back(None)
        return ([(NO_FILE, n, who) for n in FIFTY for who in ("ab" if int(n) % 2 else "ba")],
                [group(NO_FILE, "a: %s; b: %s" % (ALL, ALL))], (50, 50))

    def an_older_form(self):
        path = self.hand_back(9, drop=("agents",))
        self.put(path.name, path.read_text(encoding="utf-8").replace("processes: none", "Running agents: a\nprocesses: none"), -50)
        self.hand_back(12)
        words = ROW1 % ("answer file not known", NOT_SHOWN)
        return [(words, "9", "a")], [put_in(words, "9", "a")], (1, 1)

    def a_pid_with_a_zero_in_front(self):
        pid = str(self.dead())
        self.hand_back(9, "- pid 0%s: x | y" % pid)
        self.hand_back(12)
        words = ROW2 % ("does not run, 0 stop lines", "")
        return [(words, "9", pid)], [put_in(words, "9", pid)], (1, 1)

    def an_answer_that_is_a_cancelled_marker(self):
        self.cancel(8, 9)
        self.hand_back(7, "- agent a: HANDED-BACK.9")
        self.hand_back(8)
        self.hand_back(9)
        self.hand_back(None)
        today = [self.no_right("HANDED-BACK.8"), self.no_right("HANDED-BACK.9")]
        return today, [put_in(*x) for x in today], (3, 1)

    def a_cancelled_number_of_4301_digits(self):
        self.cancel("1" * 4301)
        self.agents("9", "a")
        return [(NO_FILE, "9", "a")], [put_in(NO_FILE, "9", "a")], (1, 1)

    def the_highest_number_is_cancelled(self):
        self.cancel(9)
        for n in "78":
            self.hand_back(n, "- agent a: no file")
        self.hand_back(9)
        return [(NO_FILE, "7", "a"), (NO_FILE, "8", "a")], [group(NO_FILE, "a: 7 8")], (2, 2)

    def fifty_unreadable(self):
        self.agents(FIFTY, latest=["- agent wk-a1: no file"])
        today = [(NO_FILE, None, "wk-a1")] + [self.no_right("HANDED-BACK." + n) for n in FIFTY]
        return today, [put_in(*x) for x in today], (50, 50)

    def fifty_exit_codes(self):
        for n in FIFTY:
            self.hand_back(n, "- agent wk-x%s: r/%s.txt" % (n, n))
            self.put("r/%s.txt" % n, "x")
            self.put("r/%s.txt.exit" % n, str(129 + int(n)))
        self.hand_back(None)
        today = [(ROW1 % ("exit %d" % (129 + int(n)), NEVER), n, "wk-x" + n) for n in FIFTY]
        return today, [put_in(*x) for x in today], (50, 50)

    def fifty_with_the_same_late_files(self):
        self.agents(FIFTY)
        self.put("reports/a.md", "x", -10)
        self.put("reports/b.md", "x", -10)
        late = "`- Late file: reports/a.md`, `- Late file: reports/b.md`"
        today = [alone(ROW4 % (n and "." + n, "none", 2, n or 60, late, n or 60, n or 60)) for n in [""] + FIFTY]
        return today, [put_in(*x) for x in today], (50, 50)

    def late_files_named_like_the_signs(self):
        self.agents("78")
        for name in ("a <id> 2", "a <n> 1"):
            self.put(name, "x", -10)
        late = "`- Late file: a <id> 2`, `- Late file: a <n> 1`"
        today = [alone(ROW4 % (n and "." + n, "none", 2, n or 60, late, n or 60, n or 60)) for n in ("", "7", "8")]
        return today, [line for line, _, _ in today], (2, 2)

    def processes_and_fields(self):
        dead, runs = str(self.dead()), str(self.child())
        for n in "89":
            self.hand_back(n, "- pid %s: r/o | x" % dead, "- pid %s: r/o | x" % runs, drop=("Time",))
            self.stop("pid %s still running" % runs, number=int(n))
        self.hand_back(12)
        fields = ROW8 % "missing: Time"
        words = [ROW2 % ("does not run, 1 stop lines", ""), ROW2 % ("running, 1 stop lines", " once `ps -p <id>` shows no process")]
        return ([(w, n, who) for n in "89" for w, who in zip(words, (dead, runs))] + [(fields, "8", ""), (fields, "9", "")],
                [group(words[0], dead + ": 8 9"), group(words[1], runs + ": 8 9"), group(fields, "8 9")], (2, 2))

    def a_wrong_hash_in_the_latest_too(self):
        for n in ("7", "8", "9", "12"):
            self.hand_back(n, digest="0" * 64)
        latest = put_in(ROW15, "12")
        return [alone(latest)] + [(ROW15, n, "") for n in "789"], [latest, group(ROW15, "7 8 9")], (3, 3)

    def a_noted_line(self):
        self.hand_back(9)
        self.append(entry(13, "- Handled: doctor:4:9"))
        self.hand_back(12)
        lines = "%d-%d" % (COUNT + 1, COUNT + 3)
        line = "noted " + ROW4 % (".9", lines, 0, "9", "`- Late lines: %s`" % lines, "9", "9")
        return [alone(line)], [line], (1, 0)

    def two_noted_lines(self):
        """They are of row 4, so they stay apart: no line begins with `grouped noted`."""
        self.hand_back(8)
        self.hand_back(9)
        self.append(entry(13, "- Handled: doctor:4:8", "- Handled: doctor:4:9"))
        self.hand_back(12)
        lines = "%d-%d" % (COUNT + 1, COUNT + 4)
        noted = ["noted " + ROW4 % ("." + n, lines, 0, n, "`- Late lines: %s`" % lines, n, n) for n in "89"]
        return [alone(line) for line in noted], noted, (2, 0)

    def two_names_of_the_highest_number(self):
        for n in ("012", "12", "9"):
            self.hand_back(n, "- agent a: no file")
        return [(NO_FILE, n, "a") for n in ("012", "12", "9")], [group(NO_FILE, "a: 012 12 9")], (3, 3)

    def a_cancelled_marker_that_is_gone(self):
        self.cancel(12)
        self.hand_back(9, "- agent a: HANDED-BACK.12")
        self.hand_back(13)
        gone = "unreadable: cannot read %s: the log cancels it and it is not there" % (self.focus / "HANDED-BACK.12")
        return [(NO_ANSWER, "9", "a"), alone(gone)], [put_in(NO_ANSWER, "9", "a"), gone], (1, 1)

    # name: (the folder, rows checked, lines of the new output)
    CASES = {
        "T01": (fifty_with_two_agents_each, 16, 4), "T05": (one_old_problem, 16, 3),
        "T06": (one_agent_in_the_latest_and_three_old, 16, 4), "T07": (one_agent_with_other_words_in_the_old, 16, 4),
        "TC1": (ids_that_are_words_of_the_line, 16, 3), "TC4": (long_answer_names_like_markers, 15, 3),
        "TC6": (unreadable_answers_named_like_markers, 15, 4), "TC7": (exit_codes_that_are_the_ids, 16, 4),
        "TD4": (two_agents_in_the_other_order, 15, 6), "TE1": (an_older_form, 16, 3), "TE2": (a_pid_with_a_zero_in_front, 16, 3),
        "TE3": (an_answer_that_is_a_cancelled_marker, 15, 4), "TE5": (a_cancelled_number_of_4301_digits, 16, 3),
        "TE6": (the_highest_number_is_cancelled, 16, 3), "TE7": (fifty_with_two_agents_in_turn, 16, 3),
        "T29": (fifty_unreadable, 11, 53), "T93": (fifty_exit_codes, 16, 52), "T96": (fifty_with_the_same_late_files, 16, 53),
        "TD3": (late_files_named_like_the_signs, 16, 5), "rows 2 and 8": (processes_and_fields, 16, 5), "row 15": (a_wrong_hash_in_the_latest_too, 16, 4),
        "noted": (a_noted_line, 16, 3), "two noted": (two_noted_lines, 16, 4),
        "two names": (two_names_of_the_highest_number, 16, 3),
        "gone": (a_cancelled_marker_that_is_gone, 15, 4)}

    def test_each_case(self):
        fresh = self.focus
        for name, (make, rows, count) in self.CASES.items():
            self.focus = self.home / name
            shutil.copytree(str(fresh), str(self.focus))
            today, new, older = make(self)
            lines = [put_in(*x) for x in today]
            kinds = [sum(l.startswith(front) for l in lines) for front in ("row ", "noted ", "unreadable: ")]
            code = 2 if kinds[2] else 1 if kinds[0] else 0
            last = ["rows checked: %d of 16; broken %d, noted %d, warning 0, unreadable %d" % (rows, *kinds)]
            got = self.tool(self.focus, "--kit-root", self.kit)
            out = got[1].splitlines()
            with self.subTest(name=name, part="--old-markers prints today's lines"):
                self.assertEqual(self.tool(self.focus, "--kit-root", self.kit, "--old-markers"), (code, "\n".join(lines + last) + "\n", ""))
            with self.subTest(name=name, part="exit code and last line of today"):
                self.assertEqual((got[0], got[2], out[-1:]), (code, "", last))
            with self.subTest(name=name, part="the new lines"):
                self.assertEqual(out[:-1], new + ([SUM % older] if older else []))
                self.assertEqual(len(out), count)
            with self.subTest(name=name, part="the property"):
                self.assertEqual(not_kept(today, [l for l in out[:-1] if not l.startswith("older markers: ")]), [])

    def test_the_property_refuses_a_wrong_group(self):
        today = [(NO_ANSWER, n, who) for n in "12" for who in ("never", "not")]
        self.assertEqual(not_kept(today, [group(NO_ANSWER, "never: 1 2; not: 1 2")]), [])
        apart = put_in(NO_ANSWER, "1", "not")
        for wrong in ([group(NO_ANSWER, "never: 1 2; not: 2"), apart],      # TE4: the second one fits and stands apart
                      [group(NO_ANSWER, "never: 1 2; not: 2")], [group(NO_ANSWER, "never: 1 2; not: 2 1")],
                      [group(NO_ANSWER, "never: 1 2; not: 1 2; bad: 1")], [group(NO_ANSWER, "never: 1; never: 2; not: 1 2")],
                      [group(NO_ANSWER.replace("never", "<id>"), "never: 1 2; not: 1 2")], [put_in(*x) for x in today]):
            with self.subTest(wrong=wrong):
                self.assertNotEqual(not_kept(today, wrong), [])
        line = "row 4: a file | `- Late file: a <id> 2`"        # it stands alone: each word is its own
        self.assertEqual(not_kept([alone(line)], [line]), [])
        self.assertNotEqual(not_kept([alone(line)], [line.replace("<id>", "")]), [])

    def test_the_highest_number_can_be_longer_than_int_takes(self):
        doctor = focus_doctor.Doctor(mock.Mock(focus=str(self.focus)))
        doctor.names = ["HANDED-BACK." + "1" * 4301, "HANDED-BACK.7"]
        self.assertEqual(doctor.grouped(["last"]), [SUM % (1, 0), "last"])

    def test_the_picture_and_its_alt_text_say_how_a_broken_line_begins(self):
        picture = (ROOT / "docs/images/focus-doctor.svg").read_text(encoding="utf-8")
        alt = (ROOT / "docs/reference.md").read_text(encoding="utf-8").partition('src="images/focus-doctor.svg" alt="')[2].partition('"')[0]
        self.assertIn(">broken: a line that begins with row or grouped row</text>", picture)
        self.assertIn(" A line that begins with row or grouped row is broken. ", picture.partition("</desc>")[0])
        self.assertIn(" A line that begins with row or grouped row is broken. ", alt)

    def test_the_help_names_the_option(self):
        self.assertIn("[--old-markers]", self.tool("--help")[1])

if __name__ == "__main__":
    unittest.main()
