"""Tests for tools/run_ends.py. No test waits: --wait gets a clock that only its own sleep moves."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import io
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import run_ends  # noqa: E402


class Clock:
    """Time that moves only when the tool sleeps; `at` holds what happens at the n-th sleep."""

    def __init__(self, at=None):
        self.now, self.naps, self.at = 1000.0, [], at or {}

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.naps.append(seconds)
        self.now += seconds
        assert len(self.naps) < 5000, "no end of the wait"
        self.at.get(len(self.naps), lambda: None)()


def there(path):
    """Whether `path` is there. Any other error comes out: it does not show that nothing is there."""
    try:
        os.lstat(str(path))
    except FileNotFoundError:
        return False
    return True


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.nap = mock.patch.object(run_ends.time, "sleep").start()     # the moment before a second look
        self.addCleanup(mock.patch.stopall)
        self.log = self.root / "log.md"
        self.log.write_text("# Log\n")

    def add(self, *lines, to=None):
        with open(str(to or self.log), "a", encoding="utf-8", newline="") as file:
            file.write("".join(line + "\n" for line in lines))

    def run_of(self, name, code=None, path=None):
        """Register a run; with a code, write its exit file."""
        self.add("- Run: %s | exit file: %s" % (name, path or name + ".exit"))
        if code is not None:
            (self.root / (path or name + ".exit")).write_text("%s\n" % code)

    def call(self, *argv, clock=None):
        clock = clock or Clock()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = run_ends.main(list(argv or ("--focus", str(self.root))), clock, clock.sleep)
        self.err = err.getvalue()
        return code, out.getvalue().splitlines()

    def command(self, *argv):                        # in a process of its own
        done = subprocess.run([sys.executable, run_ends.__file__] + list(argv or ("--focus", str(self.root))),
                              timeout=20, stdout=subprocess.PIPE)
        return done.returncode, done.stdout.decode("ascii").splitlines()

    def before(self, name, path, act):               # `act` is done before os.<name> gets this path
        really = getattr(os, name)

        def call(asked, *rest, **named):
            if str(asked) == str(path):
                act()
            return really(asked, *rest, **named)
        return mock.patch.object(os, name, call)

    def ended(self, name, code, again=""):
        return ("ended: %s | exit %s | %s | %safter reading the answer, write: - Read end: %s | exit %s"
                % (name, code, self.root / (name + ".exit"), again, name, code))

    def fault(self, *parts):                         # the one line, with these parts
        code, lines = self.call()
        self.assertEqual((code, len(lines)), (2, 1), lines)
        self.assertTrue(lines[0].startswith("fault: "), lines)
        for part in parts:
            self.assertIn(part, lines[0])


class EndTests(Case):
    def test_an_end_that_no_notice_told_reaches_the_next_session(self):
        self.run_of("gate-1")
        self.assertEqual(self.command(), (1, ["nothing ended, 1 running"]))      # the first session
        (self.root / "gate-1.exit").write_text("0\n")                            # it is replaced; nobody is told
        code, lines = self.command()                                             # the second session
        self.assertEqual((code, lines), (0, [self.ended("gate-1", 0)]))
        self.add(lines[0].split("write: ")[1])
        self.assertEqual(self.command(), (1, ["nothing ended, 0 running"]))
        self.run_of("gate-2", 1)                                                 # the second attempt
        self.assertEqual(self.command(), (0, [self.ended("gate-2", 1)]))

    def test_the_exit_file_of_run_limited_is_read(self):
        self.run_of("r")
        subprocess.run([sys.executable, str(ROOT / "tools" / "run_limited.py"), "--minutes", "1", "--exit-file",
                        str(self.root / "r.exit"), "--", "sh", "-c", "exit 7"], stderr=subprocess.DEVNULL)
        self.assertEqual(self.call(), (0, [self.ended("r", 7)]))

    def test_an_acknowledgement_holds_for_its_id_and_the_code_of_now(self):
        self.run_of("r", 0)
        self.run_of("r2", 0)
        self.add("- Read end: r | exit 0")
        self.assertEqual(self.call(), (0, [self.ended("r2", 0)]))
        (self.root / "r.exit").write_text("1\n")
        self.assertEqual(self.call(), (0, [self.ended("r", 1, "acknowledged with exit 0, not with this code | "),
                                           self.ended("r2", 0)]))
        self.add("- Read end: r | exit 1")
        self.assertEqual(self.call(), (0, [self.ended("r2", 0)]))

    def test_ends_and_running_runs_are_told_together_and_nothing_is_written(self):
        self.run_of("a", 0)
        self.run_of("b")
        state = lambda: [(path, path.read_bytes(), path.stat().st_mtime_ns) for path in sorted(self.root.iterdir())]
        before = state()
        self.assertEqual(self.call(), (0, [self.ended("a", 0), "1 running"]))
        self.assertEqual(before, state())


class EvidenceTests(Case):
    def setUp(self):
        super().setUp()
        self.run_of("r")
        self.exit = self.root / "r.exit"

    def odd(self, why):
        self.assertEqual(self.call(), (2, ["end not proven: %s | r | %s" % (why, self.exit)]))

    def test_what_a_file_must_hold(self):
        for text in ("0\n", "0", "255\r\n"):
            self.exit.write_bytes(text.encode())
            self.assertEqual(self.call(), (0, [self.ended("r", text.strip())]), text)
        for text in ("ok\n", "0 0\n", "-1\n", "256\n", "00\n", "0x0", "\u0660", "0" + "\n" * 70 + "1", "", "\n"):
            self.exit.write_bytes(text.encode("utf-8"))
            self.odd("holds no exit code" if text.strip() else "an empty file")
        self.exit.unlink()
        self.exit.mkdir()
        self.odd("a folder")

    def test_a_fifo_never_blocks(self):
        os.mkfifo(str(self.exit))
        self.assertEqual(self.command(), (2, ["end not proven: not a regular file | r | %s" % self.exit]))
        self.exit.rename(self.root / "fifo")
        self.exit.write_text("0\n")
        with self.before("open", self.exit, lambda: (self.root / "fifo").replace(self.exit)):
            self.odd("not a regular file")           # it took the place after the look at the name

    @unittest.skipIf(os.geteuid() == 0, "root reads every file")
    def test_an_unreadable_file(self):
        self.exit.write_text("0\n")
        os.chmod(str(self.exit), 0)
        self.odd("Permission denied")

    def test_a_link_counts_by_what_it_names(self):
        os.symlink(str(self.root / "real"), str(self.exit))
        self.odd("No such file or directory")
        (self.root / "real").write_text("3\n")
        self.assertEqual(self.call(), (0, [self.ended("r", 3)]))

    def test_a_broken_link_on_the_way_is_not_a_running_run(self):
        os.symlink(str(self.root / "gone"), str(self.root / "way"))
        for folder, why in ("way", "a link on the way leads to nothing"), ("log.md", "Not a directory"):
            self.log.write_text("- Run: r | exit file: %s/r.exit\n" % folder)
            self.exit = self.root / folder / "r.exit"
            self.odd("cannot be looked up: " + why)
        self.log.write_text("- Run: r | exit file: no/folder/r.exit\n")
        self.assertEqual(self.call(), (1, ["nothing ended, 1 running"]))

    def test_one_id_with_two_paths_is_a_fault_also_for_one_file(self):
        self.exit.write_text("0\n")
        (self.root / "sub").mkdir()
        full, here = str(self.exit), str(self.root)
        for one, two, to, told in (                  # the same text is one registration, unless its folder is another
                ("r.exit", "r.exit", "log.md", ""), ("r.exit", "r.exit", "inbox.md", ""),
                (full, full, "sub/log.md", ""), ("r.exit", "r.exit", "sub/log.md", full + ", %s/sub/r.exit" % here),
                ("r.exit", full, "log.md", "r.exit, " + full), (full, "r.exit", "inbox.md", full + ", r.exit"),
                ("r.exit", "./r.exit", "log.md", full + ", %s/./r.exit" % here),
                ("r.exit", "log.md/../r.exit", "log.md", full + ", %s/log.md/../r.exit" % here),
                ("r.exit", "other", "log.md", full + ", %s/other" % here)):
            for name in ("log.md", "inbox.md", "sub/log.md"):
                (self.root / name).write_text("")
            self.run_of("r", path=one)
            self.add("- Run: r | exit file: " + two, to=self.root / to)
            odd = ["end not proven: cannot be looked up: Not a directory | r | %s/%s" % (here, two)] * ("/../" in two)
            self.assertEqual(self.call("--focus", here, "--focus", here + "/sub"), (2, odd + [
                "fault: run r is registered with more than one path: " + told]) if told else (0, [self.ended("r", 0)]))

    def test_two_ids_with_one_exit_file_give_no_end(self):
        self.run_of("r2")
        self.assertEqual(self.call(), (1, ["nothing ended, 2 running"]))
        for path, act in (("r.exit", lambda: None), ("r.exit", lambda: self.exit.write_text("0\n")),
                          ("r2.exit", lambda: os.link(str(self.exit), str(self.root / "r2.exit")))):
            act()
            self.log.write_text("- Read end: r | exit 0\n- Run: r | exit file: r.exit\n")
            self.run_of("r2", path=path)
            told = ["fault: run %s shares its exit file with another run: %s/%s" % (name, self.root, at)
                    for name, at in (("r", "r.exit"), ("r2", path))]
            if not self.exit.exists():
                told[1:1] = ["fault: %s line 1 acknowledges run r, which has no exit file: %s" % (self.log, self.exit)]
                told += ["2 running"]
            odd = ["end not proven: a file with more than one name | %s | %s/%s.exit" % (name, self.root, name)
                   for name in ("r", "r2")] if path == "r2.exit" else []
            self.assertEqual(self.call(), (2, odd + told))
        self.exit.unlink()
        self.exit.write_text("0\n")                  # a file of its own with the same content
        self.assertEqual(self.call(), (0, [self.ended("r2", 0)]))
        with self.before("open", self.exit, lambda: (self.exit.unlink(), os.link(self.root / "r2.exit", self.exit))):
            self.assertIn("shares its exit file", self.call()[1][-1])

    def test_two_ids_with_two_readable_paths_to_one_file_give_no_end(self):
        # Wrong version: the paths are compared, or what lstat says of them, so a link hides that the file is shared.
        self.exit.write_text("0\n")
        (self.root / "way").symlink_to(self.root)
        (self.root / "r2.exit").symlink_to(self.exit)
        (self.root / "r3.exit").write_text("0\n")
        for path, shared in (("r2.exit", True), ("way/r.exit", True), ("./r.exit", True), ("r3.exit", False)):
            self.log.write_text("- Run: r | exit file: r.exit\n- Run: r3 | exit file: %s\n" % path)
            self.assertEqual(self.call(), (2, [
                "fault: run %s shares its exit file with another run: %s/%s" % (name, self.root, at)
                for name, at in (("r", "r.exit"), ("r3", path))]) if shared else (0, [self.ended("r", 0), self.ended("r3", 0)]))

    def test_an_exit_file_that_comes_between_the_looks_at_its_two_paths_gives_no_end(self):
        # Wrong versions: the first path keeps the look that found nothing; a file of its own that comes then is listed or a fault.
        really, two = run_ends.exit_file, str(self.root / "r2.exit")
        for path, shared in (("./r.exit", True), ("r2.exit", False)):
            self.log.write_text("- Run: r | exit file: r.exit\n- Run: r2 | exit file: %s\n" % path)
            self.exit.unlink(missing_ok=True)

            def late(asked):
                if asked != str(self.exit) and not there(self.exit):
                    [Path(name).write_text("0\n") for name in (str(self.exit), two)]
                return really(asked)
            with mock.patch.object(run_ends, "exit_file", late):
                code, lines = self.call()
            self.assertEqual((code, len(lines), all("shares its exit file" in line for line in lines)), (2, 2, True) if shared
                             else (0, 2, False), lines)
            self.assertEqual(lines[0] == self.ended("r2", 0), not shared)

    def test_a_file_with_no_name_left_is_not_proven(self):
        # Wrong version: fewer than two names is enough.
        self.exit.write_text("0\n")
        self.assertEqual(self.call(), (0, [self.ended("r", 0)]))
        gone = lambda path, *a, o=os.open: (o(path, *a), str(path) == str(self.exit) and self.exit.unlink())[0]
        with mock.patch.object(os, "open", gone):
            self.odd("removed while it was read")

    def test_a_file_whose_name_goes_during_the_read_is_not_proven(self):
        # Wrong version: the names are counted only before the read.
        really = os.fdopen

        @contextlib.contextmanager
        def late(number, mode):
            with really(number, mode) as file:       # 64: the exit file, not the log
                yield mock.Mock(fileno=file.fileno, read=lambda n: (file.read(n), gone and n == 64 and self.exit.unlink())[0])
        self.exit.write_text("0\n")
        for gone in (False, True):
            with self.subTest(gone=gone), mock.patch.object(os, "fdopen", late):
                self.odd("removed while it was read") if gone else self.assertEqual(self.call(), (0, [self.ended("r", 0)]))

    def test_a_second_look_that_fails_is_not_proven(self):
        # Wrong version: whatever is not a file that was found counts as no exit file.
        self.run_of("r2")
        self.exit.write_text("0\n")
        really, two = run_ends.exit_file, self.root / "r2.exit"
        for fails in (False, True):
            asked = []

            def look(path):
                asked.append(path)
                if fails and asked.count(str(two)) == 2:
                    two.mkdir()
                return really(path)
            with self.subTest(fails=fails), mock.patch.object(run_ends, "exit_file", look):
                self.assertEqual(self.call(), (2, [self.ended("r", 0), "end not proven: a folder | r2 | %s" % two]) if fails
                                 else (0, [self.ended("r", 0), "1 running"]))
                self.assertEqual(asked.count(str(two)), 2)

    def test_a_file_with_two_names_gets_a_second_look(self):
        two = self.root / "r2.exit"
        [self.run_of(name, code) for name, code in (("r", 0), ("r2", None))]
        for self.nap.side_effect, told in ((lambda _: two.unlink(), self.ended("r", 0)),      # done between two looks
                (None, "end not proven: a file with more than one name | r | %s" % self.exit),
                (lambda _: (self.exit.unlink(), self.exit.write_text("5")), self.ended("r", 5))):
            two.exists() or os.link(self.exit, two)
            self.nap.reset_mock()
            self.assertEqual((self.call()[1][0], self.nap.call_args), (told, mock.call(0.2)))
            if self.nap.side_effect is None:
                self.assertEqual(self.nap.call_count, 2)        # one file, two paths: each path adds its wait

    def test_a_late_error_does_not_hide_a_shared_file(self):
        [self.run_of(name, 0) for name in ("r2", "r")]           # r a second time, with the same path
        really, error, two = os.fdopen, mock.Mock(side_effect=OSError(5, "late")), str(self.root / "r2.exit")
        share = lambda: (self.exit.unlink(missing_ok=True), os.link(two, str(self.exit)))

        @contextlib.contextmanager
        def late(number, mode):
            now = when.pop() if when else ""
            with really(number, mode) as file:
                yield mock.Mock(fileno=file.fileno, read=error) if now == "read" else file
            now == "close" and error()
        for shared in (False, True):
            for step in ("read", "close", "open"):
                when = [step, ""]                    # the log is opened first, then one of the exit files
                with self.before("open", self.exit, error) if step == "open" else mock.patch.object(os, "fdopen", late):
                    code, lines = self.call()
                got = [code] + ["same" if " shares its exit file" in line else line[:4] for line in lines]
                same = ["same"] * 2 * (step != "open")          # not opened: it counts by its path alone
                self.assertEqual(got, [2, "end ", "end "] + same if shared else [2, "ende", "end "])
            share()                                  # from here one file with two names, which is never an end
        with mock.patch.object(os, "open", lambda *a, o=os.open: (o(*a), self.exit.unlink(missing_ok=True))[0]):
            self.assertEqual(run_ends.exit_file(str(self.exit)), run_ends.exit_file(two))   # the name is gone
        for then, told in ((error, (2, [self.ended("r2", 0), "end not proven: late | r | %s" % self.exit])),
                           (lambda: None, (0, [self.ended("r", 5), self.ended("r2", 0)]))):
            share()                                  # until just before the open
            with self.before("open", self.exit, lambda: (self.exit.unlink(), self.exit.write_text("5"), then())):
                self.assertEqual(self.call(), told)
        self.exit.unlink()
        self.exit.symlink_to(two)                    # the one exception that the help names
        with self.before("open", self.exit, error):
            self.assertEqual(self.call(), (2, [self.ended("r2", 0), "end not proven: late | r | %s" % self.exit]))

    def test_an_odd_file_is_told_beside_the_fault(self):
        for name, path, faults in ("r2", "r.exit", ["fault"] * 2), ("r", "other", ["fault"]):
            self.log.write_text("- Run: r | exit file: r.exit\n- Run: %s | exit file: %s\n" % (name, path))
            for holds in ({"r.exit": one, "other": two} for one in ("ok", "0") for two in ("ok", "0")):
                [(self.root / at).write_text(text) for at, text in holds.items()]
                odd = ["end not proven: holds no exit code | %s | %s/%s" % (who, self.root, at)
                       for who, at in (("r", "r.exit"), (name, path)) if holds[at] == "ok"]
                code, lines = self.call()
                self.assertEqual([code] + [line[:5] if line[0] == "f" else line for line in lines], [2] + odd + faults)

    def test_an_acknowledgement_needs_a_run_with_a_file(self):
        self.add("- Read end: r | exit 0")
        code, lines = self.call()
        self.assertEqual((code, lines[1:]), (2, ["1 running"]))
        self.assertIn("log.md line 3 acknowledges run r, which has no exit file", lines[0])
        self.exit.write_text("0\n")
        self.assertEqual(self.call(), (1, ["nothing ended, 0 running"]))
        self.add("- Read end: q | exit 0")
        self.fault("log.md line 4 acknowledges run q, which is not registered")
        self.run_of("r3", 0)
        code, lines = self.call()                    # an end is listed beside a fault
        self.assertEqual((code, lines[0], len(lines)), (2, self.ended("r3", 0), 2))

    def test_a_run_with_two_paths_and_no_file_is_running(self):
        self.run_of("r", path="other")
        self.add("- Read end: r | exit 0")
        code, lines = self.call()
        self.assertEqual((code, len(lines), lines[2]), (2, 3, "1 running"))
        self.assertIn("more than one path", lines[0])
        self.assertIn("log.md line 4 acknowledges run r, which has no exit file", lines[1])
        (self.root / "other").write_text("0\n")      # one of the two is there: the path is the only fault
        self.fault("more than one path")


class TextTests(Case):
    def test_a_line_of_another_form_is_a_fault(self):
        for line in ("- Run: r", "- Run: r | exit file:", "- run: r | exit file: x", "* Run: r | exit file: x",
                     "- Run: r | exit file: `x`", "- Run: r | exit file: ~/x", "- Run: a | b | exit file: x",
                     "- Read end: r", "- Read end: r | exit ok", "- Read end: r | exit 0, read by me",
                     "- Read end: r | exit 999", "- Read end: r | exit 256", "- Read end: r | exit 00",
                     "- Run: r | exit file: x ", "- Run: r | exit file: x\u00a0", "- Run: r | exit file:  x",
                     "- Run:  r | exit file: x", "- Run: r  | exit file: x", "- Read end: r | exit 0 "):
            self.log.write_text(line + "\n", encoding="utf-8")
            self.fault("log.md line 1 breaks the form", line.replace("\u00a0", "\\xa0"))
        self.log.write_text("- Runs: r\n- Run by hand: x\nRun: r\n- Reading: r\n")
        self.assertEqual(self.call(), (1, ["no run is registered"]))

    def test_the_length_rule_refuses_and_never_cuts(self):
        self.log.write_text("- Run: %s | exit file: %s\n" % ("i" * 100, "p" * 200))
        self.assertEqual(self.call(), (1, ["nothing ended, 1 running"]))
        for name, path in (("i" * 101, "p"), ("i", "p" * 1001)):
            self.log.write_text("- Run: %s | exit file: %s\n" % (name, path))
            self.fault("breaks the form")

    def test_text_is_data(self):
        self.add("- Run: a\x1b[2J | exit file: x", "- Run: b | exit file: y\rended: z", "- Run: c | exit file: \u202ey")
        code, lines = self.call()
        self.assertEqual((code, len(lines)), (2, 3), lines)
        self.assertIn("a\\x1b[2J", lines[0])
        self.assertIn("y\\rended: z", lines[1])
        self.assertEqual(lines[2], "1 running")
        (self.root / "\u202ey").write_text("0\n", encoding="utf-8")
        self.assertIn("/\\u202ey | after", self.call()[1][0])

    def test_a_fenced_or_indented_line_does_not_count(self):
        run = "- Run: r | exit file: x"
        for lines in (["```", run, "```"], ["~~~ text", run, "```", run, "~~~"], ["````", "```", run, "````"],
                      ["  " + run], ["\t" + run], ["> " + run]):
            self.log.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.assertEqual(self.call(), (1, ["no run is registered"]), lines)
        for lines in (["```", "x", "```", run], ["```x``` y", run], ["```", "```  ", run], [run + "\r"],
                      ["\ufeff" + run]):
            self.log.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.assertEqual(self.call(), (1, ["nothing ended, 1 running"]), lines)
        self.log.write_text("```\n%s\n" % run)
        self.fault("log.md line 2 is inside a fence that is never closed")


class SourceTests(Case):
    def test_a_relative_path_counts_from_the_folder_of_its_text_file(self):
        (self.root / "sub").mkdir()
        (self.root / "sub" / "x").write_text("4\n")
        self.add("- Run: r | exit file: x", to=self.root / "sub" / "notes")
        self.add("- Read end: r | exit 4", to=self.root / "inbox.md")
        code, lines = self.call("--file", os.path.relpath(str(self.root / "sub" / "notes")))
        self.assertEqual((code, lines[0][:21]), (0, "ended: r | exit 4 | /"))
        for more in ("--focus", str(self.root)), ("--file", str(self.root / "inbox.md")):
            self.assertEqual(self.call("--file", "%s/sub/notes" % self.root, *more), (1, ["nothing ended, 0 running"]))

    def test_dots_after_a_link_count_from_the_real_folder(self):
        (self.root / "deep" / "in").mkdir(parents=True)
        os.symlink(str(self.root / "deep" / "in"), str(self.root / "link"))
        self.add("- Run: r | exit file: x", to=self.root / "deep" / "notes")
        (self.root / "deep" / "x").write_text("0\n")
        (self.root / "x").write_text("5\n")
        code, lines = self.call("--file", os.path.relpath(str(self.root / "link")) + "/../notes")
        self.assertEqual((code, lines[0][:21]), (0, "ended: r | exit 0 | /"))

    def test_which_sources_are_refused_and_which_are_not_needed(self):
        self.run_of("r", 0)
        os.mkfifo(str(self.root / "fifo"))
        (self.root / "bad").write_bytes(b"\xff\n")
        (self.root / "empty").mkdir()
        for argv in (["--file", str(self.root / name)] for name in ("none", "fifo", "bad", "empty")):
            self.assertEqual(self.call("--file", str(self.log), *argv), (2, []), argv)
            self.assertIn("cannot read " + argv[1], self.err)
        self.assertEqual(self.call("--focus", str(self.root / "empty")), (2, []))
        self.assertEqual(self.call("--wait", "1"), (2, []))
        self.assertIn("no text file to read", self.err)
        for name, told in ("empty", (0, [self.ended("r", 0)])), ("none", (2, [])):          # the named file goes on
            self.assertEqual(self.call("--file", str(self.log), "--focus", str(self.root / name)), told)
        for option in ("--file", "--focus"):
            self.assertEqual(self.call("--file", str(self.log), option, ""), (2, []))
            self.assertIn("need a name that is not empty", self.err)

    def test_an_inbox_that_cannot_be_looked_up_is_told(self):
        self.run_of("r", 0)
        error = mock.Mock(side_effect=OSError(5, "Input/output error"))
        with self.before("lstat", self.root / "inbox.md", error):
            self.assertEqual(self.call(), (2, []))
        self.assertIn("inbox.md cannot be looked up: Input/output error", self.err)
        os.symlink("gone", str(self.root / "inbox.md"))
        self.assertEqual(self.call(), (2, []))

    def test_a_stdout_that_takes_no_text_is_exit_2(self):
        self.run_of("r", 0)
        argv = [sys.executable, run_ends.__file__, "--focus", str(self.root)]
        for args in (argv, argv[:2] + ["--help"]):
            self.assertEqual(subprocess.run(["sh", "-c", 'exec "$@" >&-', "sh"] + args, timeout=20).returncode, 2)
            there, here = os.pipe()
            os.close(there)
            self.addCleanup(os.close, here)
            self.assertEqual(subprocess.run(args, stdout=here, timeout=20).returncode, 2)
        with mock.patch.object(run_ends, "look", side_effect=RuntimeError):      # never "nothing to tell"
            self.assertEqual(self.call(), (2, []))
        self.assertIn("internal: RuntimeError", self.err)

    def test_the_tool_leaves_no_bytecode(self):
        for name in ("run_ends.py", "focus_check.py", "run_usage.py"):
            (self.root / name).write_bytes((ROOT / "tools" / name).read_bytes())
        env = {name: value for name, value in os.environ.items() if not name.startswith("PYTHON")}
        env["PYTHONPYCACHEPREFIX"] = str(self.root / "cache")        # some builds keep it far from the source
        done = subprocess.run([sys.executable, "run_ends.py", "--focus=."], cwd=self.root, env=env, capture_output=True)
        self.assertEqual((done.returncode, done.stdout), (1, b"no run is registered\n"))
        def files(folder):                           # what cannot be looked at is no proof: every error comes out
            with os.scandir(folder) as entries:
                for entry in entries:
                    yield from files(entry.path) if stat.S_ISDIR(os.lstat(entry.path).st_mode) else [entry.name]
        found = lambda: [name for name in files(str(self.root)) if name.startswith(("focus_check.c", "run_usage.c"))]
        self.assertEqual(found(), [])
        os.renames(str(self.root / "run_usage.py"), str(self.root / "cache" / "in" / "run_usage.c"))
        self.assertEqual(found(), ["run_usage.c"])
        for name in ("scandir", "lstat"):
            with self.before(name, self.root / "cache", mock.Mock(side_effect=PermissionError)):
                self.assertRaises(PermissionError, found)

    def test_the_help_and_the_docstring_say_the_rules(self):
        for text in ("\n".join(self.command("--help")[1]) + "\n", run_ends.__doc__):
            self.assertIn("""
Exit codes:
  0  something ended and is listed, and nothing is wrong
  1  nothing to tell: `nothing ended, <n> running` or `no run is registered`
  2  a usage error or a text file that cannot be read (stderr, nothing is listed), or a fault
     or an end that is not proven (ends are still listed), or a stdout that takes no text
""", text)
            for rule in ("runs with no exit file, also those with a fault: running, or lost",
                         "a path or a file with two ids;", "An exit code is 0 to 255 without a leading zero.",
                         "an id with two paths, also when both name one file (the text is compared, and the path it",
                         "with no space at its ends;", "with no white space at its ends,", "white space behind it is a",
                         "each path to a file with more than one name adds 0.2 seconds.", "or with no name left",
                         "of 64 bytes or more holds none.", "cannot tell for certain it prints as `end not proven` or "
                         "as a fault, never as `ended`. Two exceptions: two paths lead to one file through a link, and "
                         "one of them cannot be opened: the other run is listed; and a change that another program makes to "
                         "a file or a name between two looks of one run, or after the last one, is not seen. The list is an aid for a lead: no "
                         "other tool or rule takes it as proof that a run ended or that its answer was read."):
                self.assertIn(rule, " ".join(text.split()))
        doc = (ROOT / "docs" / "run-ends.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(doc.splitlines()), 45)
        for rule in ("A second path for one id is a fault, also another spelling of the same file.",
                     "- 0: something ended and is listed, and nothing is wrong. - 1: nothing to tell: ",
                     "White space at the ends of an id or a path, or behind the line, is a fault.",
                     "An exit code is 0 to 255 without a leading zero.", "under 64 bytes and with one name.",
                     "plus 0.2 seconds for each path to a file with more than one name.",
                     "through a link, and one of them cannot be opened: the other run is listed."):
            self.assertIn(rule, " ".join(doc.split()))


class WaitTests(Case):
    def wait(self, text, clock):
        return self.call("--focus", str(self.root), "--wait=" + text, clock=clock)

    def test_it_returns_at_once_when_a_run_ends(self):
        self.run_of("r")
        clock = Clock({3: lambda: (self.root / "r.exit").write_text("0\n")})
        for _ in range(2):                           # the second call finds the end on its first look: no sleep
            self.assertEqual(self.wait("60", clock), (0, [self.ended("r", 0)]))
            self.assertEqual(clock.naps, [run_ends.EVERY] * 3)

    def test_it_ends_at_the_limit_after_a_last_look(self):
        self.run_of("r")
        clock = Clock()
        self.assertEqual(self.wait(".11", clock), (1, ["nothing ended, 1 running"]))
        self.assertAlmostEqual(sum(clock.naps), 6.6)
        clock = Clock({3: lambda: (self.root / "r.exit").write_text("0\n")})
        self.assertEqual(self.wait(".11", clock)[0], 0)

    def test_it_does_not_wait_when_no_run_is_left_or_a_line_is_wrong(self):
        clock = Clock()
        self.assertEqual(self.wait("60", clock), (1, ["no run is registered"]))
        self.add("- Run: r | exit file: r.exit", "- Read end: q | exit 0")
        self.assertEqual(self.wait("60", clock)[0], 2)
        self.assertEqual(clock.naps, [])

    def test_there_is_no_wait_without_a_limit(self):
        for text in ("0", "-1", "60.1", "nan", "inf", "x", ""):
            self.assertEqual(self.wait(text, Clock()), (2, []), text)
            self.assertIn("at most 60", self.err)
        self.assertEqual(self.call("--focus", str(self.root), "--wait"), (2, []))


if __name__ == "__main__":
    unittest.main()
