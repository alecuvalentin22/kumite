"""Tests for tools/run_limited.py, with real child processes.

A test that does not wait for the limit gives the tool 20 seconds (ROOM), so that a slow start on a
loaded machine does not reach it. A test that waits for the limit gives it 2.7 seconds (UP) when it
needs a child that is up before the limit, and 0.06 seconds when it needs no child up. The time
bounds of those tests are computed from the limit.

Every process a test starts is ended in a cleanup, also when the test fails, and every
temp folder is removed. The ten-second wait between TERM and KILL is cut to one second
for the tests that need it (run_limited.GRACE), and the constant itself is checked apart.
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import ast
import os
import re
import select
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "run_limited.py"
sys.path.insert(0, str(ROOT / "tools"))
import run_limited  # noqa: E402

FAST_GRACE = 1.0
# --minutes for a test that does not wait for the limit: 20 seconds, so that a slow start on a loaded
# machine does not reach it.
ROOM = 1 / 3
# --minutes for a test that waits for the limit and needs a child that is up before it (a pid file is
# read, or the child must have set its signal handler): 2.7 seconds, a decimal number of minutes.
UP = 0.045
UP_SECONDS = UP * 60
# The tool with a short GRACE and a patch (Python code, may be empty) run before main.
WRAPPER = ("import sys; sys.path.insert(0, %r); import run_limited; run_limited.GRACE = float(sys.argv[1]); "
           "exec(sys.argv[2]); sys.exit(run_limited.main(sys.argv[3:]))" % str(ROOT / "tools"))
# Code of the child processes. D is the test's folder; mark(name) leaves a file there with this pid.
HEAD = """
import os, sys, time, signal, subprocess
signal.alarm(60)                       # whatever the test does, this child ends by itself
D = sys.argv[1]
def mark(name, text=None):
    path = os.path.join(D, name)
    with open(path + ".t", "w") as f:
        f.write(str(os.getpid()) if text is None else text)
    os.rename(path + ".t", path)
"""
SLEEPER = HEAD + "mark('pid-a'); time.sleep(60)"
STUBBORN = HEAD + "signal.signal(signal.SIGTERM, signal.SIG_IGN); mark('pid-a'); time.sleep(60)"
KID = HEAD + "mark('pid-kid'); time.sleep(60)"
STUBBORN_KID = HEAD + "signal.signal(signal.SIGTERM, signal.SIG_IGN); mark('pid-kid'); time.sleep(60)"
# Slow to go: on TERM it leaves the file `term`, waits, and exits.
SLOW_KID = HEAD + ("def bye(*a):\n    mark('term', 'x')\n    time.sleep(0.6)\n    os._exit(0)\n"
                   "signal.signal(signal.SIGTERM, bye); mark('pid-kid'); time.sleep(60)")


def fill_stderr():
    """Run in the tool's process before it starts: leave no room in its stderr pipe."""
    os.set_blocking(2, False)
    for size in (1024, 1):
        try:
            while True:
                os.write(2, b"\n" * size)
        except BlockingIOError:
            pass
    os.set_blocking(2, True)


def with_kid(kid, then):
    """Code of a parent that starts the kid in its own group, waits until it runs, then does `then`."""
    return HEAD + ("subprocess.Popen([sys.executable, '-S', '-c', %r, D], stdin=subprocess.DEVNULL, "
                   "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n"
                   "while not os.path.exists(os.path.join(D, 'pid-kid')): time.sleep(0.01)\n" % kid) + then


def exists(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def alive(pid):
    """True while the process exists; a zombie that nobody has reaped yet does not count."""
    if not exists(pid):
        return False
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, universal_newlines=True).stdout.strip()
    if not state:                                # it ended in between, or ps failed: ask again without ps
        return exists(pid)
    return not state.startswith("Z")


class Tool:
    """One run of the tool as a child of the test, in a session of its own."""

    def __init__(self, case, argv, fast=False, hold_stdin=False, patch="", before=None):
        wrapped = ["-c", WRAPPER, str(FAST_GRACE), patch]
        command = [sys.executable] + (wrapped if fast or patch else [str(TOOL)]) + argv
        self.case = case
        self.out = bytearray()
        self.err = bytearray()
        self.started = time.monotonic()
        self.proc = subprocess.Popen(command, stdin=subprocess.PIPE if hold_stdin else subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
                                     preexec_fn=before)
        case.tools.append(self)

    def pump(self, timeout, until=lambda: False):
        end = time.monotonic() + timeout
        while True:
            files = [f for f in (self.proc.stdout, self.proc.stderr) if not f.closed]
            ready = select.select(files, [], [], 0.02)[0] if files else []
            for f in ready:
                data = os.read(f.fileno(), 65536)
                if data:
                    (self.out if f is self.proc.stdout else self.err).extend(data)
                else:
                    f.close()
            if until():
                return True
            if time.monotonic() >= end:
                return False
            if not files:
                time.sleep(0.02)

    def first_line(self, timeout=10):
        self.pump(timeout, lambda: b"\n" in self.err)
        return bytes(self.err).split(b"\n")[0].decode()

    def wait(self, timeout=20):
        if not self.pump(timeout, lambda: self.proc.poll() is not None):
            self.case.fail("the tool did not end within %s seconds; stderr: %r" % (timeout, bytes(self.err)))
        self.pump(0.05)
        self.seconds = time.monotonic() - self.started
        return self

    @property
    def code(self):
        return self.proc.returncode

    @property
    def stdout(self):
        return bytes(self.out).decode()

    @property
    def stderr(self):
        return bytes(self.err).decode()

    def group(self):
        """The group that the tool named, or None; never raises, and never gives 0 or 1, which killpg takes for others."""
        for line in bytes(self.err).decode("utf-8", "replace").splitlines():
            named = re.fullmatch(r"process group ([2-9]|[1-9][0-9]{1,8})", line)
            if named:
                return int(named.group(1))
        return None


class Case(unittest.TestCase):
    def setUp(self):
        self.tools = []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.out = self.dir / "out"
        self.out.mkdir()
        self.exit_file = self.out / "side.exit"
        self.addCleanup(self.reap)               # runs before the folder is removed

    def reap(self, patience=5):
        try:
            for tool in self.tools:
                # A tool that still runs gets time to name its group, or the group could not be found after the kill.
                tool.pump(patience, lambda: tool.group() is not None or tool.proc.poll() is not None)
                if tool.proc.poll() is None:
                    tool.proc.kill()
                tool.proc.wait()
                tool.pump(0)                         # what was still in the pipe, the group line too
                if tool.group() is not None:
                    self.kill_group(tool.group())
                for f in (tool.proc.stdout, tool.proc.stderr, tool.proc.stdin):
                    if f is not None and not f.closed:
                        f.close()
        finally:
            for tool in self.tools:
                if tool.proc.poll() is None:
                    tool.proc.kill()
                    tool.proc.wait()
            for path in self.dir.glob("pid-*"):
                try:
                    os.kill(int(path.read_text()), signal.SIGKILL)
                except (ValueError, ProcessLookupError):     # no pid written, or ended before
                    continue
                self.assert_gone(path.name, 5)

    @staticmethod
    def kill_group(pgid):
        try:
            os.killpg(pgid, signal.SIGKILL)
        except OSError:
            pass

    # --- helpers
    def cmd(self, code, *more):
        code = "import signal; signal.alarm(60)\n" + code      # every child ends by itself, one without HEAD too
        return [sys.executable, "-S", "-c", code, str(self.dir)] + [str(m) for m in more]    # -S: a quick start

    def args(self, minutes, *options, exit_file=True):
        return (["--minutes", str(minutes)] + (["--exit-file", str(self.exit_file)] if exit_file else [])
                + [str(o) for o in options])

    def tool(self, argv, command, **kw):
        return Tool(self, argv + ["--"] + command, **kw)

    def run_tool(self, argv, command, timeout=20, **kw):
        return self.tool(argv, command, **kw).wait(timeout)

    def wait_file(self, name, timeout=10):
        path = self.dir / name
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if path.exists():
                return path.read_text()
            time.sleep(0.01)
        self.fail("the child never left %s" % name)

    def assert_gone(self, name, timeout=3):
        pid = int(self.wait_file(name))
        end = time.monotonic() + timeout
        while alive(pid) and time.monotonic() < end:
            time.sleep(0.02)
        self.assertFalse(alive(pid), "process %s of %s is still running" % (pid, name))

    def watch(self, tool, timeout=15):
        """Wait for the exit file of a HELD tool; no process of the group may be there when it appears."""
        tool.pump(timeout, lambda: self.exit_file.exists() or tool.proc.poll() is not None)
        self.assertTrue(self.exit_file.exists(), "no exit file; stderr: %r" % bytes(tool.err))
        with self.assertRaises(ProcessLookupError):
            os.killpg(tool.group(), 0)
        self.assertIsNone(tool.proc.poll(), "the exit file was not seen while the tool was running")

    def exit_text(self):
        return self.exit_file.read_text() if self.exit_file.exists() else None

    def assert_usage_error(self, tool, started=False):
        self.assertEqual(tool.code, 2, tool.stderr)
        self.assertEqual(len(tool.stderr.splitlines()), 1, tool.stderr)
        self.assertNotIn("process group", tool.stderr)
        self.assertEqual((self.dir / "ran").exists(), started)
        self.assertEqual(self.exit_file.exists(), False)


RAN = HEAD + "mark('ran')"
# A patch for the tool: it stays for a second after it has written the exit file, so that a test sees that moment.
HELD = ("import time\nreal = run_limited.finish\ndef held(*args):\n    code = real(*args)\n    time.sleep(1)\n"
        "    return code\nrun_limited.finish = held")


class StdinAndOutputTests(Case):
    def test_stdin_of_the_caller_is_not_the_commands(self):
        # The caller's stdin stays open and never ends; a command that reads it must still end at once.
        tool = self.run_tool(self.args(ROOM), self.cmd("import sys; print(len(sys.stdin.read()))"), timeout=10,
                             hold_stdin=True)
        self.assertEqual((tool.code, tool.stdout.strip()), (0, "0"))
        self.assertLess(tool.seconds, 10)

    def test_stdin_is_the_file_named(self):
        brief = self.dir / "brief.txt"
        brief.write_text("the brief\nline two\n")
        tool = self.run_tool(self.args(ROOM, "--stdin", brief), self.cmd("import sys; sys.stdout.write(sys.stdin.read())"),
                             hold_stdin=True)
        self.assertEqual((tool.code, tool.stdout), (0, "the brief\nline two\n"))

    def test_stdout_and_stderr_are_the_callers(self):
        tool = self.run_tool(self.args(ROOM), self.cmd("import sys; print('to out'); print('to err', file=sys.stderr)"))
        self.assertEqual(tool.stdout, "to out\n")
        self.assertIn("to err\n", tool.stderr)

    def test_the_process_group_line_comes_first_and_names_the_commands_group(self):
        tool = self.run_tool(self.args(ROOM), self.cmd("import os; print(os.getpgrp(), os.getsid(0))"))
        lines = tool.stderr.splitlines()
        self.assertRegex(lines[0], r"^process group \d+$")
        self.assertEqual(len([l for l in lines if l.startswith("process group")]), 1)
        pgid = int(lines[0].split()[-1])
        self.assertEqual(tool.stdout.split(), [str(pgid), str(pgid)])      # a group of its own, and a new session
        self.assertNotEqual(pgid, os.getpgrp())


class ExitCodeTests(Case):
    def test_the_commands_own_code_is_the_exit_code_and_goes_to_the_exit_file(self):
        for code in (0, 5):
            with self.subTest(code=code):
                tool = self.run_tool(self.args(ROOM), self.cmd("import sys; sys.exit(%d)" % code))
                self.assertEqual(tool.code, code)
                self.assertEqual(self.exit_text(), "%d\n" % code)
                self.exit_file.unlink()

    def test_a_command_ended_by_a_signal_gives_128_plus_the_number(self):
        for sig in (signal.SIGKILL, signal.SIGUSR1):
            with self.subTest(sig=sig.name):
                tool = self.run_tool(self.args(ROOM), self.cmd("import os, signal; os.kill(os.getpid(), %d)" % sig))
                self.assertEqual(tool.code, 128 + int(sig))
                self.assertEqual(self.exit_text(), "%d\n" % (128 + int(sig)))
                self.exit_file.unlink()

    def test_the_commands_code_is_kept_when_the_caller_ignores_sigchld(self):
        tool = self.run_tool(self.args(ROOM), self.cmd("import sys; sys.exit(5)"),
                             before=lambda: signal.signal(signal.SIGCHLD, signal.SIG_IGN))
        self.assertEqual((tool.code, self.exit_text()), (5, "5\n"))

    def test_no_exit_file_is_written_without_the_option(self):
        self.run_tool(self.args(ROOM, exit_file=False), self.cmd("pass"))
        self.assertEqual(os.listdir(self.out), [])

    def test_a_command_that_cannot_be_started_gives_127_and_an_exit_file(self):
        plain = self.dir / "plain"
        plain.write_text("#!/bin/sh\n")
        plain.chmod(stat.S_IRUSR | stat.S_IWUSR)
        for name, command in (("missing", [str(self.dir / "nope")]), ("not executable", [str(plain)])):
            with self.subTest(name):
                tool = self.run_tool(self.args(ROOM), command)
                self.assertEqual(tool.code, 127)
                self.assertEqual(self.exit_text(), "127\n")
                self.assertEqual(len(tool.stderr.splitlines()), 1, tool.stderr)
                self.assertNotIn("process group", tool.stderr)
                self.exit_file.unlink()


class LimitTests(Case):
    def test_at_the_limit_the_exit_code_is_124(self):
        tool = self.run_tool(self.args(UP), self.cmd(SLEEPER), timeout=15)
        self.assertEqual(tool.code, 124)
        self.assertGreaterEqual(tool.seconds, UP_SECONDS)                 # a decimal number of minutes, not rounded; the time is taken from before the start
        self.assertLess(tool.seconds, UP_SECONDS + 7)
        self.assertEqual(self.exit_text(), "124\n")
        self.assert_gone("pid-a")

    def test_124_stays_when_the_command_answers_the_term_with_a_clean_exit(self):
        code = HEAD + "signal.signal(signal.SIGTERM, lambda *a: sys.exit(0)); mark('pid-a'); time.sleep(60)"
        tool = self.run_tool(self.args(UP), self.cmd(code), timeout=15)
        self.assertEqual((tool.code, self.exit_text()), (124, "124\n"))

    def test_a_command_that_ignores_term_is_killed_after_the_wait(self):
        tool = self.run_tool(self.args(UP), self.cmd(STUBBORN), fast=True, timeout=15)
        self.assertEqual(tool.code, 124)
        self.assertGreaterEqual(tool.seconds, UP_SECONDS + FAST_GRACE)     # the whole wait was given before KILL
        self.assertLess(tool.seconds, UP_SECONDS + FAST_GRACE + 5)
        self.assert_gone("pid-a")
        self.assertEqual(self.exit_text(), "124\n")

    def test_a_closed_stderr_does_not_take_the_limit_away(self):
        tool = self.tool(self.args(UP), self.cmd(SLEEPER), before=lambda: os.close(2))
        self.wait_file("pid-a")
        tool.wait(15)
        self.assertEqual((tool.code, self.exit_text()), (124, "124\n"))
        self.assert_gone("pid-a")

    def test_a_full_stderr_does_not_take_the_limit_away(self):
        tool = self.tool(self.args(UP), self.cmd(SLEEPER), before=fill_stderr)
        end = time.monotonic() + 15
        while tool.proc.poll() is None and time.monotonic() < end:      # nobody reads the pipe
            time.sleep(0.02)
        self.assertEqual((tool.proc.poll(), self.exit_text()), (124, "124\n"))
        self.assert_gone("pid-a")

    def test_a_command_that_ends_after_the_limit_while_stderr_is_full_gives_124(self):
        # The limit (60 ms) and then the end of the command both fall into the wait for room in stderr.
        tool = self.tool(self.args(0.001), self.cmd("import time; time.sleep(0.3)"),
                         patch="run_limited.PUT_WAIT = 2", before=fill_stderr)
        end = time.monotonic() + 15
        while tool.proc.poll() is None and time.monotonic() < end:      # nobody reads the pipe
            time.sleep(0.02)
        self.assertEqual((tool.proc.poll(), self.exit_text()), (124, "124\n"))

    def test_the_wait_between_term_and_kill_is_ten_seconds(self):
        self.assertEqual(run_limited.GRACE, 10)

    def test_a_child_in_the_group_is_ended_at_the_limit(self):
        tool = self.run_tool(self.args(UP), self.cmd(with_kid(KID, "time.sleep(60)")), timeout=15)
        self.assertEqual(tool.code, 124)
        self.assert_gone("pid-kid")


class GroupTests(Case):
    def test_a_child_that_outlives_its_parent_is_ended_after_a_normal_end(self):
        tool = self.run_tool(self.args(ROOM), self.cmd(with_kid(KID, "sys.exit(3)")), timeout=15)
        self.assertEqual(tool.code, 3)                                    # the command's code, not 124
        self.assertLess(tool.seconds, 8)
        self.assert_gone("pid-kid")
        self.assertEqual(self.exit_text(), "3\n")

    def test_kill_goes_to_what_is_left_when_the_first_process_has_ended(self):
        tool = self.run_tool(self.args(ROOM), self.cmd(with_kid(STUBBORN_KID, "sys.exit(0)")), fast=True, timeout=15)
        self.assertEqual(tool.code, 0)
        self.assertGreaterEqual(tool.seconds, FAST_GRACE - 0.1)
        self.assert_gone("pid-kid")
        self.assertEqual(self.exit_text(), "0\n")

    def test_the_exit_file_appears_only_when_no_process_of_the_group_is_left(self):
        tool = self.tool(self.args(ROOM), self.cmd(with_kid(SLOW_KID, "sys.exit(0)")), patch=HELD)
        self.watch(tool)
        tool.wait()
        self.assertEqual((tool.code, self.exit_text()), (0, "0\n"))
        self.assertEqual(os.listdir(self.out), ["side.exit"])             # no temp file left beside it

    def test_the_exit_file_waits_for_the_group_also_at_the_limit(self):
        tool = self.tool(self.args(UP), self.cmd(with_kid(SLOW_KID, "time.sleep(60)")), patch=HELD)
        self.watch(tool)
        tool.wait()
        self.assertEqual((tool.code, self.exit_text()), (124, "124\n"))

    def test_a_group_that_outlives_kill_gives_exit_2_and_no_exit_file(self):
        patch = "run_limited.AFTER_KILL = 0.2\nrun_limited.send = lambda pgid, number_: None"
        tool = self.run_tool(self.args(ROOM), self.cmd(with_kid(KID, "sys.exit(0)")), patch=patch)
        self.assertEqual(tool.code, 2, tool.stderr)
        self.assertEqual(os.listdir(self.out), [])
        problems = [l for l in tool.stderr.splitlines() if not l.startswith("process group")]
        self.assertEqual(len(problems), 1, tool.stderr)
        self.assertIn("still there after KILL", problems[0])

    def test_an_error_in_the_tool_after_the_start_ends_the_group(self):
        patch = ("import os\ndef broken(text):\n    os.write(2, (text + '\\n').encode())\n"
                 "    raise RuntimeError('broken')\nrun_limited.put = broken")
        tool = self.run_tool(self.args(ROOM), self.cmd(SLEEPER), patch=patch)
        self.assertEqual(tool.code, 1, tool.stderr)
        self.assertIsNotNone(tool.group())
        with self.assertRaises(ProcessLookupError):
            os.killpg(tool.group(), 0)
        self.assertEqual(os.listdir(self.out), [])

    def signal_ends_the_group(self, sig):
        tool = self.tool(self.args(ROOM), self.cmd(with_kid(KID, "mark('pid-a'); time.sleep(60)")))
        self.assertRegex(tool.first_line(), r"^process group \d+$")
        self.wait_file("pid-a")
        os.kill(tool.proc.pid, sig)
        tool.wait(15)
        self.assertEqual(tool.code, 128 + int(sig))
        self.assertEqual(self.exit_text(), "%d\n" % (128 + int(sig)))
        self.assert_gone("pid-a")
        self.assert_gone("pid-kid")

    def test_a_term_to_the_tool_ends_the_group_and_gives_128_plus_the_number(self):
        self.signal_ends_the_group(signal.SIGTERM)

    def test_a_hup_to_the_tool_ends_the_group_and_gives_128_plus_the_number(self):
        self.signal_ends_the_group(signal.SIGHUP)

    def test_an_int_to_the_tool_ends_the_group_and_gives_128_plus_the_number(self):
        self.signal_ends_the_group(signal.SIGINT)

    def test_a_signal_during_the_cleanup_after_a_normal_end_still_counts(self):
        tool = self.tool(self.args(ROOM), self.cmd(with_kid(SLOW_KID, "sys.exit(0)")))
        self.wait_file("term")                   # the command has ended, and the tool is ending its child
        os.kill(tool.proc.pid, signal.SIGTERM)
        tool.wait(15)
        self.assertEqual((tool.code, self.exit_text()), (143, "143\n"))

    def test_a_signal_to_the_tool_also_kills_a_command_that_ignores_term(self):
        tool = self.tool(self.args(ROOM), self.cmd(STUBBORN), fast=True)
        tool.first_line()
        self.wait_file("pid-a")
        os.kill(tool.proc.pid, signal.SIGTERM)
        tool.wait(15)
        self.assertEqual(tool.code, 143)
        self.assert_gone("pid-a")


class UsageTests(Case):
    def test_usage_errors_give_one_line_and_exit_2_and_start_nothing(self):
        run = self.cmd(RAN)
        cases = {
            "no arguments": [],
            "no --minutes": ["--"] + run,
            "minutes 0": ["--minutes", "0", "--"] + run,
            "minutes negative": ["--minutes", "-1", "--"] + run,
            "minutes not a number": ["--minutes", "soon", "--"] + run,
            "minutes nan": ["--minutes", "nan", "--"] + run,
            "minutes inf": ["--minutes", "inf", "--"] + run,
            "no --": ["--minutes", "1"] + run,
            "no command after --": ["--minutes", "1", "--"],
            "unknown option": ["--minutes", "1", "--hours", "2", "--"] + run,
            "an argument before --": ["--minutes", "1", "extra", "--"] + run,
            "files 0": ["--minutes", "1", "--files", "0", "--"] + run,
            "files not a number": ["--minutes", "1", "--files", "many", "--"] + run,
        }
        for name, argv in cases.items():
            with self.subTest(name):
                self.assert_usage_error(Tool(self, argv).wait())

    def test_a_stdin_file_that_cannot_be_opened_gives_exit_2_and_starts_nothing(self):
        fifo = self.dir / "fifo"
        os.mkfifo(str(fifo))                     # no writer: a plain open would wait for good
        for name, path in (("missing", self.dir / "nope"), ("a folder", self.dir), ("an empty name", ""),
                           ("a FIFO", fifo), ("a device", os.devnull)):
            with self.subTest(name):
                self.assert_usage_error(self.run_tool(self.args(ROOM, "--stdin", path), self.cmd(RAN)))

    def test_a_stdin_file_that_fails_after_it_was_opened_gives_exit_2_and_starts_nothing(self):
        brief = self.dir / "brief.txt"
        brief.write_text("the brief\n")
        for name in ("fstat", "set_blocking"):
            with self.subTest(name):
                patch = "import os\ndef broken(*args):\n    raise OSError(5, 'broken')\nos.%s = broken" % name
                self.assert_usage_error(self.run_tool(self.args(ROOM, "--stdin", brief), self.cmd(RAN), patch=patch))

    def test_an_exit_file_that_exists_is_a_usage_error_and_stays_as_it_was(self):
        self.exit_file.write_text("old\n")
        tool = self.run_tool(self.args(ROOM), self.cmd(RAN))
        self.assertEqual((tool.code, len(tool.stderr.splitlines())), (2, 1))
        self.assertFalse((self.dir / "ran").exists())
        self.assertEqual(self.exit_file.read_text(), "old\n")

    def test_an_exit_file_in_a_folder_that_does_not_exist_is_refused_before_the_start(self):
        self.exit_file = self.dir / "no-such-folder" / "side.exit"
        self.assert_usage_error(self.run_tool(self.args(ROOM), self.cmd(RAN)))

    def test_an_exit_file_name_that_is_empty_or_cannot_be_checked_is_refused_before_the_start(self):
        for name, path in (("empty", ""), ("too long", str(self.out / ("x" * 300)))):
            with self.subTest(name):
                tool = self.run_tool(["--minutes", str(ROOM), "--exit-file", path], self.cmd(RAN))
                self.assertEqual((tool.code, len(tool.stderr.splitlines())), (2, 1), tool.stderr)
                self.assertFalse((self.dir / "ran").exists())

    def test_an_exit_file_that_cannot_be_written_at_the_end_gives_exit_2(self):
        code = HEAD + "import shutil; mark('ran'); shutil.rmtree(sys.argv[2])"
        tool = self.run_tool(self.args(ROOM), self.cmd(code, self.out))
        self.assertEqual(tool.code, 2)
        self.assertTrue((self.dir / "ran").exists())
        problems = [l for l in tool.stderr.splitlines() if not l.startswith("process group")]
        self.assertEqual(len(problems), 1, tool.stderr)

    def test_an_exit_file_that_another_run_made_in_the_meantime_is_not_replaced(self):
        code = HEAD + "open(sys.argv[2], 'w').write('other\\n')"           # made after the check at the start
        tool = self.run_tool(self.args(ROOM), self.cmd(code, self.exit_file))
        self.assertEqual(tool.code, 2, tool.stderr)
        self.assertEqual(self.exit_file.read_text(), "other\n")
        self.assertEqual(os.listdir(self.out), ["side.exit"])

    def test_files_sets_the_soft_and_the_hard_limit_of_the_command_only(self):
        show = "import signal; signal.alarm(60); import resource; print(*resource.getrlimit(resource.RLIMIT_NOFILE))"
        tool = self.run_tool(self.args(ROOM, "--files", 64), [sys.executable, "-c", show])
        self.assertEqual(tool.stdout.split(), ["64", "64"])
        same = self.run_tool(self.args(ROOM, exit_file=False), [sys.executable, "-c", show])
        import resource
        self.assertEqual(same.stdout.split(), [str(v) for v in resource.getrlimit(resource.RLIMIT_NOFILE)])

    def test_files_above_the_hard_limit_is_a_usage_error(self):
        import resource
        hard = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
        if hard == resource.RLIM_INFINITY:
            self.skipTest("no hard limit of open files here")
        self.assert_usage_error(self.run_tool(self.args(ROOM, "--files", hard + 1), self.cmd(RAN)))


class CleanupTests(Case):
    def test_a_malformed_group_line_does_not_stop_the_cleanup(self):
        patch = "import os\nrun_limited.put = lambda text: os.write(2, b'process group unknown\\n')"
        # The limit (20 seconds) does not end the children when the cleanup under test is broken and raises;
        # the last stop is the alarm of 60 seconds in each child.
        tool = self.tool(self.args(ROOM), self.cmd(SLEEPER), patch=patch)
        self.wait_file("pid-a")
        self.assertEqual(tool.first_line(), "process group unknown")
        self.reap(0.2)
        self.assertIsNotNone(tool.proc.poll())
        self.assert_gone("pid-a")
        for line in (b"process group 0\n", b"process group 1\n", b"process group " + b"9" * 30 + b"\n",
                     b"process group \xff\n"):
            with self.subTest(line=line):
                tool.err = bytearray(line)
                self.assertIsNone(tool.group())

    def test_a_child_ends_by_itself_with_the_alarm_of_its_text(self):
        # The alarm of every child set to one second in the built command; nothing signals the child
        # and the tool is not used. The second child has no HEAD and its stdin stays open.
        for code, stdin in ((HEAD + "mark('pid-a'); time.sleep(60)", subprocess.DEVNULL),
                            ("import sys; sys.stdin.read()", subprocess.PIPE)):
            with self.subTest(code=code[-30:]):
                command = self.cmd(code)
                command[3] = command[3].replace("signal.alarm(60)", "signal.alarm(1)")
                child = subprocess.Popen(command, stdin=stdin, stdout=subprocess.DEVNULL,
                                         stderr=subprocess.DEVNULL)
                self.addCleanup(child.wait)
                self.addCleanup(child.kill)
                if stdin == subprocess.PIPE:
                    self.addCleanup(child.stdin.close)
                try:
                    status = child.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    self.fail("the child did not end by itself")
                self.assertEqual(status, -signal.SIGALRM)


class LeftTests(Case):
    """--left: what is left of a stopped run. Every process has the alarm of HEAD and ends with the test."""

    def begin(self, name, code, session=True, folder=None, wait="pid-a"):
        """(process, its folder): `code` runs with its folder as its argument, by default in a group of its own."""
        folder = Path(folder or self.dir) / name
        folder.mkdir()
        proc = subprocess.Popen([sys.executable, "-S", "-c", code, str(folder)], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=session)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        self.until(lambda: (folder / wait).exists())
        return proc, folder

    def until(self, true, seconds=20):
        end = time.monotonic() + seconds
        while not true():
            if time.monotonic() > end:
                self.fail("it did not come within %s seconds" % seconds)
            time.sleep(0.02)

    def left(self, *argv, patch=""):
        tool = Tool(self, ["--left"] + [str(a) for a in argv], fast=True, patch=patch).wait(40)
        return tool.code, tool.stdout, tool.stderr

    def orphan(self, name, kid):
        """(group, pid of the kid, folder) of a run whose first process has ended and whose kid lives on."""
        proc, folder = self.begin(name, with_kid(kid, "mark('pid-a')"), wait="pid-a")
        pid = int((folder / "pid-kid").read_text())
        self.addCleanup(lambda: alive(pid) and os.kill(pid, signal.SIGKILL))
        proc.wait(timeout=20)
        return proc.pid, pid, folder

    def test_a_child_that_ignores_the_stop_is_found_and_no_is_the_answer_until_it_is_gone(self):
        group, kid, folder = self.orphan("run-0001", STUBBORN_KID)
        os.killpg(group, signal.SIGTERM)                     # the stop that the child ignores
        code, out, _ = self.left("--mark", folder, "--group", group)
        self.assertEqual(code, 1)
        self.assertIn("left: carries the mark | pid %d | group %d | " % (kid, group), out)
        self.assertIn("1 left: mark %s, group %d\n" % (folder, group), out)
        self.assertTrue(alive(kid))                          # it only lists
        code, out, err = self.left("--mark", folder, "--group", group, "--end", kid)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("gone: pid %d\n" % kid, out)
        self.assertEqual(out.splitlines()[-1], "none left: mark %s, group %d" % (folder, group))
        self.assertFalse(alive(kid))
        self.assertEqual(self.left("--mark", folder, "--group", group)[:2],
                         (0, "none left: mark %s, group %d\n" % (folder, group)))

    def test_a_process_that_left_the_group_is_found_by_the_folder(self):
        proc, folder = self.begin("run-0001", SLEEPER)
        code, out, _ = self.left("--mark", folder, "--end", proc.pid)
        self.assertEqual((code, proc.wait(timeout=5)), (0, -signal.SIGTERM), out)

    def test_an_id_and_a_folder_match_whole_names_only(self):
        ours, folder = self.begin("run-0001", SLEEPER)
        others = [self.begin(name, SLEEPER)[0] for name in ("run-00012", "a-run-0001", "run-0001.2", "run-0001-b")]
        for mark in ("run-0001", folder):
            with self.subTest(mark=mark):
                code, out, _ = self.left("--mark", mark)
                self.assertEqual((code, re.findall("left: .*pid ([0-9]+)", out)), (1, [str(ours.pid)]))
        # Wrong version: --end takes what it is given, also when another run holds that id.
        code, out, _ = self.left("--mark", "run-0001", "--end", ",".join(str(proc.pid) for proc in [ours] + others))
        self.assertEqual((code, out.count("left: not ended, it does not carry the mark | ")), (1, 4))
        self.assertEqual([proc.poll() for proc in others], [None] * 4)
        self.assertEqual(ours.wait(timeout=5), -signal.SIGTERM)

    def test_what_only_names_the_folder_is_listed_and_lives_when_it_is_not_named(self):
        # Wrong version: --end ends all that match, an editor on a file of the run too.
        proc, folder = self.begin("run-0001", SLEEPER)
        editor = subprocess.Popen([sys.executable, "-S", "-c", "import signal, time; signal.alarm(60); time.sleep(60)",
                                   str(folder / "notes.md")], start_new_session=True)
        self.addCleanup(editor.wait)
        self.addCleanup(editor.kill)
        code, out, _ = self.left("--mark", folder)
        self.assertEqual((code, set(re.findall("left: carries the mark . pid ([0-9]+)", out))),
                         (1, {str(proc.pid), str(editor.pid)}))
        code, out, _ = self.left("--mark", folder, "--end", proc.pid)
        self.assertEqual((code, proc.wait(timeout=5), editor.poll()), (1, -signal.SIGTERM, None))
        self.assertIn("left: carries the mark | pid %d | " % editor.pid, out)
        self.assertEqual(out.splitlines()[-1], "1 left: mark %s" % folder)

    def test_a_named_process_of_another_user_is_not_ended(self):
        proc, folder = self.begin("run-0001", SLEEPER)
        code, out, _ = self.left("--mark", "run-0001", "--end", proc.pid,
                                 patch="import os; real = os.getuid(); os.getuid = lambda: real + 1")
        self.assertEqual((code, proc.poll()), (1, None))
        self.assertIn("left: not ended, it belongs to another user | pid %d | " % proc.pid, out)

    def test_a_named_process_that_is_gone_is_said_and_does_not_count(self):
        proc, folder = self.begin("run-0001", SLEEPER)
        proc.kill()
        proc.wait()
        self.assertEqual(self.left("--mark", folder, "--end", proc.pid)[:2],
                         (0, "not there: pid %d\nnone left: mark %s\n" % (proc.pid, folder)))

    def test_a_member_without_the_mark_is_ended_only_beside_one_that_holds_it(self):
        plain = "import signal, time; signal.alarm(60); time.sleep(60)"
        code = HEAD + ("kid = subprocess.Popen([sys.executable, '-S', '-c', %r])\nmark('pid-kid', str(kid.pid))\n"
                       "mark('pid-a'); time.sleep(60)" % plain)
        proc, folder = self.begin("run-0001", code)
        kid = int((folder / "pid-kid").read_text())
        self.addCleanup(lambda: alive(kid) and os.kill(kid, signal.SIGKILL))
        code, out, _ = self.left("--mark", "other-run-0002", "--group", proc.pid, "--end", "%d,%d" % (proc.pid, kid))
        self.assertEqual(code, 1)
        self.assertEqual(out.count("left: in the group, but nothing there holds a mark | "), 2)
        self.assertEqual((alive(kid), proc.poll()), (True, None))
        self.assertEqual(self.left("--mark", folder, "--group", proc.pid, "--end", "%d,%d" % (proc.pid, kid))[0], 0)
        self.assertFalse(alive(kid))

    def test_the_parent_of_the_call_is_refused_and_a_neighbour_in_its_group_is_only_listed(self):
        # The shell holds the mark in its own command line, as the shell of an agent does.
        neighbour = "import signal, time; signal.alarm(60); time.sleep(60)"
        script = ('"$1" -S -c "$2" run-0001 & kid=$!; "$1" "$3" --left --mark run-0001 --end $$; code=$?; '
                  'kill -0 $kid && echo lives; kill -9 $kid; exit $code')
        tool = subprocess.run(["sh", "-c", script, "sh", sys.executable, neighbour, str(TOOL)], timeout=60,
                              start_new_session=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True)
        lines = tool.stdout.splitlines()
        self.assertEqual((tool.returncode, lines[-2:]), (1, ["2 left: mark run-0001", "lives"]), tool.stderr)
        self.assertEqual(sorted(line.split(" | ")[0] for line in lines[:-2]),
                         ["left: carries the mark", "left: not ended, it is this call or one of its parents"])

    def test_a_call_from_inside_the_group_is_a_usage_error(self):
        script = '"$1" "$2" --left --mark run-0001 --group $$ --end $$; exit $?'
        done = subprocess.run(["sh", "-c", script, "sh", sys.executable, str(TOOL)], timeout=60, start_new_session=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("inside --group", done.stderr)

    def test_a_process_list_that_cannot_be_read_is_never_none_left(self):
        fakes = {"fails": "exit 1", "empty": "exit 0", "odd": "echo nonsense", "half": "echo '1 0 1 S'",
                 "not the tool": "echo '1 0 1 S Sun Dec 27 10:00:00 2026 init'"}
        for name, body in fakes.items():
            folder = Path(self.dir) / name
            folder.mkdir()
            (folder / "ps").write_text("#!/bin/sh\n%s\n" % body)
            (folder / "ps").chmod(0o755)
        for path in [str(Path(self.dir) / name) for name in fakes] + [str(Path(self.dir) / "nothing-here")]:
            with self.subTest(path=path):
                code, out, err = self.left("--mark", "run-0001", "--end", "12345", patch="import os; os.environ['PATH'] = %r" % path)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("the process list cannot be read, so it is not known what is left", err)

    def test_a_user_with_a_negative_number_does_not_make_the_list_unreadable(self):
        # macOS shows `nobody` as -2.
        row = run_limited.ROW.fullmatch("  412     1   412    -2 Ss   Sun Dec 27 10:00:00 2026     /usr/sbin/some -d")
        self.assertEqual(row.groups()[3:5] + row.groups()[6:], ("-2", "Ss", "    /usr/sbin/some -d"))

    def test_a_process_that_cannot_be_ended_is_left(self):
        proc, folder = self.begin("run-0001", SLEEPER)
        patch = ("import os\ndef no(*a): raise PermissionError(1, 'Operation not permitted')\n"
                 "os.kill = no; run_limited.AFTER_KILL = 0.5")
        code, out, _ = self.left("--mark", folder, "--end", proc.pid, patch=patch)
        self.assertEqual(code, 1)
        self.assertIn("left: no signal can be sent: Operation not permitted | pid %d | " % proc.pid, out)

    def test_an_answer_that_cannot_be_written_is_not_0(self):
        done = subprocess.run([sys.executable, str(TOOL), "--left", "--mark", "run-0001"], stderr=subprocess.PIPE,
                              preexec_fn=lambda: os.close(1), timeout=60)
        self.assertEqual(done.returncode, 2)

    def test_marks_that_others_hold_too_are_refused(self):
        home, temp = os.path.expanduser("~"), tempfile.gettempdir()
        marks = ["", " ", "run-1", "python-worker", "/", home, os.path.dirname(home), temp, "a/run-0001", "/x/../run-0001",
                 "/x//run-0001", "run-0001\\", "run-0001\n", "run-\u00e9-0001"] + (["/usr/bin"] if os.getuid() else [])
        for mark in marks:
            with self.subTest(mark=mark):
                code, out, err = self.left("--mark", mark)
                self.assertEqual((code, out, err.count("\n")), (2, "", 1), err)
                self.assertIn("usage error", err)
        for argv in ([], ["--mark", "run-0001", "--group", "1"], ["--mark", "run-0001", "--group", "0"],
                     ["--mark", "run-0001", "--", "true"], ["--mark", "run-0001", "--end"],
                     ["--mark", "run-0001", "--end", "all"], ["--mark", "run-0001", "--end", "12,"]):
            with self.subTest(argv=argv):
                self.assertEqual(self.left(*argv)[:2], (2, ""))


class TextTests(Case):
    def test_help_is_under_60_lines_and_exits_0(self):
        tool = Tool(self, ["--help"]).wait()
        self.assertEqual(tool.code, 0)
        self.assertLess(len(tool.stdout.splitlines()), 60)
        self.assertIn("--minutes", tool.stdout)

    def test_the_docstring_names_what_is_outside_the_promise(self):
        doc = " ".join(run_limited.__doc__.split())
        self.assertIn("starts a new session of its own", doc)
        self.assertIn("KILL sent to the tool itself", doc)

    def test_the_tool_is_python_3_9_standard_library(self):
        tree = ast.parse(TOOL.read_text(encoding="utf-8"), feature_version=(3, 9))
        imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertEqual(imported - {"argparse", "collections", "math", "os", "re", "resource", "signal", "stat", "subprocess", "sys",
                                     "tempfile", "threading", "time"}, set())


if __name__ == "__main__":
    unittest.main()
