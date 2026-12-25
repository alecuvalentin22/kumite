import os
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import speech  # noqa: E402

POSIX = unittest.skipIf(os.name == "nt", "the fake commands are shell scripts")


def fake(folder, name, body):
    path = Path(folder, name)
    path.write_text("#!/bin/sh\n" + body + "\n")
    path.chmod(0o755)
    return str(path)


LIFE = 300    # seconds a fake command that never ends would live
LIMIT = 60    # the most a test waits for something that must happen; only a failure takes this long
PROMPT = 20   # "does not block": far below LIFE, far above the waits inside stop() on a busy machine


def until(condition):
    end = time.monotonic() + LIMIT
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    return condition()


class Fifo:
    """A named pipe that a fake command holds open: it tells when a process is ready and when all are gone."""

    def __init__(self, case):
        self.path = os.path.join(case.dir, "fifo")
        os.mkfifo(self.path)
        self.fd = os.open(self.path, os.O_RDONLY | os.O_NONBLOCK)
        case.addCleanup(os.close, self.fd)
        self.text, self.gone = b"", False

    def read(self):
        try:
            data = os.read(self.fd, 100)
        except BlockingIOError:
            return  # held open, nothing new
        self.text += data
        self.gone = not data and bool(self.text)

    def line(self):
        """The first line written, or what came before the limit."""
        until(lambda: self.read() or b"\n" in self.text)
        return self.text

    def closed(self):
        """True once no process holds the pipe any more."""
        return until(lambda: self.read() or self.gone)


@POSIX
class SpeechTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

    def test_picks_command_per_platform(self):
        say, ng, ps = (fake(self.dir, n, "exit 0") for n in ("say", "espeak-ng", "powershell"))
        with mock.patch.dict(os.environ, {"PATH": self.dir}):
            for platform, want in (("darwin", [say]), ("linux", [ng, "--stdin"])):
                with mock.patch.object(sys, "platform", platform):
                    self.assertEqual(speech.command(), want)
            self.assertEqual(speech.command("win32")[:4], [ps, "-NoProfile", "-NonInteractive", "-Command"])
            self.assertIn("System.Speech", speech.command("win32")[-1])
            self.assertIn("StreamReader([Console]::OpenStandardInput(), [System.Text.Encoding]::UTF8)", speech.command("win32")[-1])
            self.assertNotIn("[Console]::In.", speech.command("win32")[-1])
        os.remove(ng)
        espeak = fake(self.dir, "espeak", "exit 0")
        self.assertEqual(speech.command("linux", lambda n: espeak if n == "espeak" else None), [espeak, "--stdin"])
        pwsh = fake(self.dir, "pwsh", "exit 0")
        os.remove(ps)
        self.assertEqual(speech.command("win32", lambda n: pwsh if n == "pwsh" else None)[0], pwsh)
        self.assertIsNone(speech.command("darwin", lambda n: None))
        self.assertFalse(speech.muted(False, {}))
        self.assertTrue(speech.muted(True, {}) and speech.muted(False, {"KUMITE_NO_SPEECH": "1"}))

    def test_text_goes_on_stdin_only(self):
        out, args = Path(self.dir, "out"), Path(self.dir, "args")
        say = fake(self.dir, "say", 'echo "$#" > %s; cat > %s' % (args, out))
        speaker = speech.Speaker("darwin", lambda n: say)
        with mock.patch("tempfile.mkstemp", side_effect=AssertionError), \
                mock.patch("tempfile.NamedTemporaryFile", side_effect=AssertionError):
            speaker.speak("Hello. A story é here")
            self.assertTrue(until(speaker.done))
        self.assertEqual(out.read_text(encoding="utf-8"), "Hello. A story é here")
        self.assertEqual(args.read_text().strip(), "0")
        speaker.stop()

    def stop_in_time(self, speaker):
        start = time.monotonic()
        ended = speaker.stop()
        self.assertLess(time.monotonic() - start, PROMPT)
        return ended

    def nested(self, inner, after="exit 0"):
        """A fake command whose own child runs `inner`, with the command's standard input and the fifo as 3."""
        fifo = Fifo(self)
        say = fake(self.dir, "say", "exec 3>%s 4<&0\n%s <&4 %s" % (shlex.quote(fifo.path), inner, after))
        return speech.Speaker("darwin", lambda n: say), fifo

    def test_child_that_never_reads_does_not_block(self):
        sleeper = fake(self.dir, "say", "exec sleep %d" % LIFE)
        speaker = speech.Speaker("darwin", lambda n: sleeper)
        start = time.monotonic()
        speaker.speak("x" * (1 << 20))
        self.assertLess(time.monotonic() - start, PROMPT)
        self.assertTrue(self.stop_in_time(speaker))

    def test_stop_ends_a_child_of_the_command_that_holds_the_pipe(self):
        speaker, fifo = self.nested("sh -c 'echo ready >&3; exec sleep %d'" % LIFE, "; exit 0")
        speaker.speak("x" * (1 << 20))
        writer = speaker.writer
        self.assertEqual(fifo.line(), b"ready\n")
        self.assertTrue(self.stop_in_time(speaker))
        self.assertFalse(writer.is_alive())
        self.assertTrue(fifo.closed(), "a child of the speech command is still running")

    def test_child_left_by_a_command_that_ended_is_ended_too(self):
        for ask in ("done", "stop"):
            with self.subTest(ask=ask):
                speaker, fifo = self.nested("sh -c 'echo ready >&3; exec sleep %d'" % LIFE, "&")
                speaker.speak("x" * (1 << 20))
                self.assertEqual(fifo.line(), b"ready\n")
                if ask == "done":
                    self.assertTrue(until(speaker.done))
                else:
                    self.assertTrue(self.stop_in_time(speaker))
                self.assertTrue(fifo.closed(), "a child of the speech command is still running")
                self.assertTrue(self.stop_in_time(speaker))
                os.remove(fifo.path)

    def test_pipe_held_outside_the_group_does_not_block_and_is_reported(self):
        code = "import os, time; os.setsid(); os.write(3, b'%%d\\n' %% os.getpid()); time.sleep(%d)" % LIFE
        speaker, fifo = self.nested("%s -c %s" % (shlex.quote(sys.executable), shlex.quote(code)), "; exit 0")
        speaker.speak("x" * (1 << 20))
        child, writer = speaker.child, speaker.writer
        pid = int(fifo.line())
        try:
            with mock.patch.object(speech, "WAIT", 0.2):
                self.assertFalse(self.stop_in_time(speaker))
        finally:
            os.kill(pid, signal.SIGKILL)
        writer.join(LIMIT)  # with the last reader gone the writer ends and closes the pipe itself
        self.assertFalse(writer.is_alive())
        self.assertTrue(child.stdin.closed)

    def test_windows_ends_the_tree_by_full_path_and_a_failed_taskkill_still_ends_the_child(self):
        for failure in (None, OSError("absent"), subprocess.TimeoutExpired("taskkill", 1)):
            with self.subTest(failure=failure):
                sleeper = fake(self.dir, "say", "exec sleep %d" % LIFE)
                speaker = speech.Speaker("win32", lambda n: sleeper)
                with mock.patch.object(speech, "WINDOWS", True), \
                        mock.patch.dict(os.environ, {"SYSTEMROOT": "root"}), \
                        mock.patch.object(speech.subprocess, "run", side_effect=failure) as run:
                    speaker.speak("hi")
                    child = speaker.child
                    self.assertTrue(self.stop_in_time(speaker))
                self.assertEqual(run.call_args[0][0], [os.path.join("root", "System32", "taskkill.exe"),
                                                       "/F", "/T", "/PID", str(child.pid)])
                self.assertIsNotNone(child.returncode)

    def test_stop_kills_and_reaps(self):
        sleeper = fake(self.dir, "say", "exec sleep %d" % LIFE)
        speaker = speech.Speaker("darwin", lambda n: sleeper)
        speaker.speak("hi")
        child = speaker.child
        self.assertFalse(speaker.done())
        speaker.stop()
        self.assertIsNotNone(child.returncode)
        self.assertTrue(speaker.done() and speaker.child is None)
        speaker.speak("again")
        first = speaker.child
        speaker.speak("and again")
        self.assertIsNotNone(first.returncode)
        speaker.stop()

    def test_missing_command_notice_once(self):
        notes = []
        speaker = speech.Speaker("linux", lambda n: None, notes.append)
        speaker.speak("a")
        speaker.speak("b")
        speaker.stop()
        self.assertEqual(notes, [speech.MISSING])
        self.assertEqual(speech.MISSING, "speech: no speech command found; continuing silent")
        self.assertTrue(speaker.done())

    @POSIX
    def test_lone_surrogate_is_spoken_and_stop_works(self):
        out = Path(self.dir, "out")
        say = fake(self.dir, "say", "cat > %s" % out)
        speaker = speech.Speaker("darwin", lambda n: say)
        speaker.speak("a\ud800b")
        self.assertTrue(until(speaker.done))
        self.assertEqual(out.read_bytes(), b"a?b")
        speaker.stop()


if __name__ == "__main__":
    unittest.main()
