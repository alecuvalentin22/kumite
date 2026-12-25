"""Tests for tools/run_ends.py. No test waits: --wait gets a clock that only its own sleep moves."""
import contextlib
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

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
        if len(self.naps) > 5000:
            raise AssertionError("no end of the wait")
        self.at.get(len(self.naps), lambda: None)()


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(os.path.realpath(tmp.name))
        self.log = self.root / "log.md"
        self.log.write_text("# Log\n", encoding="utf-8")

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

    def ended(self, name, code, again=""):
        return ("ended: %s | exit %s | %s | %safter reading the answer, write: - Read end: %s | exit %s"
                % (name, code, self.root / (name + ".exit"), again, name, code))

    def fault(self, *parts):
        """The one line is a fault with these parts, exit 2."""
        code, lines = self.call()
        self.assertEqual((code, len(lines)), (2, 1), lines)
        self.assertTrue(lines[0].startswith("fault: "), lines)
        for part in parts:
            self.assertIn(part, lines[0])


class EndTests(Case):
    def test_an_end_that_no_notice_told_reaches_the_next_session(self):
        self.run_of("gate-1")
        self.assertEqual(self.call(), (1, ["nothing ended, 1 running"]))         # the first session
        (self.root / "gate-1.exit").write_text("0\n")                            # it is replaced; nobody is told
        code, lines = self.call()                                                # the second session
        self.assertEqual((code, lines), (0, [self.ended("gate-1", 0)]))
        self.add(lines[0].split("write: ")[1])
        self.assertEqual(self.call(), (1, ["nothing ended, 0 running"]))
        self.run_of("gate-2", 1)                                                 # the second attempt
        self.assertEqual(self.call(), (0, [self.ended("gate-2", 1)]))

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
        again = "acknowledged with exit 0, not with this code | "
        self.assertEqual(self.call(), (0, [self.ended("r", 1, again), self.ended("r2", 0)]))
        self.add("- Read end: r | exit 1")
        self.assertEqual(self.call(), (0, [self.ended("r2", 0)]))

    def test_ends_and_running_runs_are_told_together_and_nothing_is_written(self):
        self.run_of("a", 0)
        self.run_of("b")
        before = [(path, path.read_bytes(), path.stat().st_mtime_ns) for path in sorted(self.root.iterdir())]
        self.assertEqual(self.call(), (0, [self.ended("a", 0), "1 running"]))
        self.assertEqual(before, [(path, path.read_bytes(), path.stat().st_mtime_ns)
                                  for path in sorted(self.root.iterdir())])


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
            with self.subTest(text=text):
                self.assertEqual(self.call(), (0, [self.ended("r", text.strip())]))
        for text in ("ok\n", "0 0\n", "-1\n", "256\n", "00\n", "0x0", "\u0660", "0" + "\n" * 70 + "1", "", "\n"):
            self.exit.write_bytes(text.encode("utf-8"))
            with self.subTest(text=text):
                self.odd("holds no exit code" if text.strip() else "an empty file")
        self.exit.unlink()
        self.exit.mkdir()
        self.odd("a folder")

    def test_a_fifo_never_blocks(self):
        os.mkfifo(str(self.exit))
        done = subprocess.run([sys.executable, run_ends.__file__, "--focus", str(self.root)], timeout=20,
                              stdout=subprocess.PIPE)
        self.assertEqual(done.returncode, 2)
        self.odd("not a regular file")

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

    def test_one_id_with_two_paths(self):
        self.run_of("r", 0)
        self.run_of("r", None, "./r.exit")           # the same file, written in another way
        self.assertEqual(self.call(), (0, [self.ended("r", 0)]))
        self.run_of("r", 0, "other")
        self.fault("run r is registered with different exit files", "r.exit", "other")

    def test_two_ids_with_one_path_give_no_end(self):
        self.run_of("r2", 0, "r.exit")
        code, lines = self.call()
        self.assertEqual((code, len(lines)), (2, 2))
        self.assertTrue(all("shares its exit file" in line and "write:" not in line for line in lines), lines)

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


class TextTests(Case):
    def test_a_line_of_another_form_is_a_fault(self):
        for line in ("- Run: r", "- Run: r | exit file:", "- run: r | exit file: x", "* Run: r | exit file: x",
                     "- Run: r | exit file: `x`", "- Run: r | exit file: ~/x", "- Run: a | b | exit file: x",
                     "- Read end: r", "- Read end: r | exit ok", "- Read end: r | exit 0, read by me"):
            with self.subTest(line=line):
                self.log.write_text(line + "\n")
                self.fault("log.md line 1 breaks the form", line)
        self.log.write_text("- Runs: r\n- Run by hand: x\nRun: r\n- Reading: r\n")
        self.assertEqual(self.call(), (1, ["no run is registered"]))

    def test_the_length_rule_refuses_and_never_cuts(self):
        self.log.write_text("- Run: %s | exit file: %s\n" % ("i" * 100, "p" * 200))
        self.assertEqual(self.call(), (1, ["nothing ended, 1 running"]))
        for name, path in (("i" * 101, "p"), ("i", "p" * 1001)):
            self.log.write_text("- Run: %s | exit file: %s\n" % (name, path))
            self.fault("breaks the form")
            self.assertLess(len(self.call()[1][0]), 600)

    def test_text_is_data(self):
        self.add("- Run: a\x1b[2J | exit file: x", "- Run: b | exit file: y\rended: z", "- Run: c | exit file: \u202ey")
        code, lines = self.call()
        self.assertEqual((code, len(lines)), (2, 3), lines)
        self.assertIn("a\\x1b[2J", lines[0])
        self.assertIn("y\\x0dended: z", lines[1])
        self.assertEqual(lines[2], "1 running")
        (self.root / "\u202ey").write_text("0\n", encoding="utf-8")
        self.assertIn("/\\u202ey | after", self.call()[1][0])

    def test_a_fenced_or_indented_line_does_not_count(self):
        run = "- Run: r | exit file: x"
        for lines in (["```", run, "```"], ["~~~ text", run, "```", run, "~~~"], ["````", "```", run, "````"],
                      ["  " + run], ["\t" + run], ["> " + run]):
            self.log.write_text("\n".join(lines) + "\n")
            self.assertEqual(self.call(), (1, ["no run is registered"]), lines)
        for lines in (["```", "x", "```", run], ["```x``` y", run], [run + "  \r"]):
            self.log.write_text("\n".join(lines) + "\n")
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
        self.assertEqual(code, 0)
        self.assertIn("| exit 4 | ", lines[0])
        for name in ("--focus", str(self.root)), ("--file", str(self.root / "inbox.md")):
            both = ("--file", str(self.root / "sub" / "notes")) + name
            self.assertEqual(self.call(*both), (1, ["nothing ended, 0 running"]))

    def test_a_byte_order_mark_hides_no_line(self):
        self.log.write_bytes(b"\xef\xbb\xbf- Run: r | exit file: x\n")
        self.assertEqual(self.call(), (1, ["nothing ended, 1 running"]))

    def test_a_source_that_cannot_be_read(self):
        self.run_of("r", 0)
        os.mkfifo(str(self.root / "fifo"))
        (self.root / "bad").write_bytes(b"\xff\n")
        (self.root / "empty").mkdir()
        for argv in (["--file", str(self.root / name)] for name in ("none", "fifo", "bad", "empty")):
            with self.subTest(argv=argv):
                self.assertEqual(self.call("--file", str(self.log), *argv), (2, []))
                self.assertIn("cannot read " + argv[1], self.err)
        self.assertEqual(self.call("--focus", str(self.root / "empty")), (2, []))
        self.assertEqual(self.call("--wait", "1"), (2, []))
        self.assertIn("name at least one", self.err)

    def test_the_help_and_the_docstring_say_the_exit_codes(self):
        done = subprocess.run([sys.executable, run_ends.__file__, "--help"], stdout=subprocess.PIPE)
        for text in (done.stdout.decode(), run_ends.__doc__):
            self.assertEqual(re.findall(r"(?m)^  ([0-9])  ", text), ["0", "1", "2"])


class WaitTests(Case):
    def wait(self, text, clock):
        return self.call("--focus", str(self.root), "--wait=" + text, clock=clock)

    def test_it_returns_at_once_when_a_run_ends(self):
        self.run_of("r")
        clock = Clock({3: lambda: (self.root / "r.exit").write_text("0\n")})
        self.assertEqual(self.wait("60", clock), (0, [self.ended("r", 0)]))
        self.assertEqual(clock.naps, [run_ends.EVERY] * 3)
        self.assertEqual(self.wait("60", clock)[0], 0)
        self.assertEqual(len(clock.naps), 3)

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
        self.run_of("r")
        self.add("- Read end: q | exit 0")
        self.assertEqual(self.wait("60", clock)[0], 2)
        self.assertEqual(clock.naps, [])

    def test_there_is_no_wait_without_a_limit(self):
        self.run_of("r")
        for text in ("0", "-1", "60.1", "nan", "inf", "x", ""):
            self.assertEqual(self.wait(text, Clock()), (2, []), text)
            self.assertIn("at most 60", self.err)
        self.assertEqual(self.call("--focus", str(self.root), "--wait"), (2, []))


if __name__ == "__main__":
    unittest.main()
