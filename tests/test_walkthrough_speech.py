import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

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


class RefusalTests(unittest.TestCase):
    def test_another_system_is_refused_even_with_a_speech_command(self):
        for platform in ("linux", "win32", "cygwin", "freebsd14"):
            with self.subTest(platform=platform):
                self.assertEqual(speech.refusal(platform, lambda n: "/bin/" + n), "speech is not there on this system yet")
                with mock.patch.object(sys, "platform", platform):
                    self.assertEqual(speech.refusal(which=lambda n: "/bin/" + n), "speech is not there on this system yet")
                notes = []
                speaker = speech.Speaker(platform, lambda n: "/bin/" + n, notes.append)
                with mock.patch.object(speech.subprocess, "Popen", side_effect=AssertionError):
                    speaker.speak("a")
                self.assertEqual((speaker.child, len(notes)), (None, 1))

    def test_macos_is_refused_only_without_say(self):
        asked = []
        self.assertIsNone(speech.refusal("darwin", lambda n: asked.append(n) or "/bin/" + n))
        self.assertEqual(asked, ["say"])
        self.assertEqual(speech.refusal("darwin", lambda n: None), "speech needs the macOS command say, and it was not found")

    def test_the_voices_we_never_tried_are_gone(self):
        text = Path(speech.__file__).read_text(encoding="utf-8").lower()
        for word in ("powershell", "pwsh", "espeak", "taskkill", "system.speech", "systemroot"):
            self.assertNotIn(word, text)

    def test_imports_where_the_posix_names_are_absent(self):
        code = ("import os, shutil, signal, subprocess, sys, threading; sys.path.insert(0, sys.argv[1])\n"
                "import kumite_walkthrough\n"
                "for m, n in ((os, 'killpg'), (os, 'setsid'), (signal, 'SIGKILL')): m.__dict__.pop(n, None)\n"
                "sys.platform = 'win32'\n"
                "from kumite_walkthrough import speech; print(speech.refusal())")
        ran = subprocess.run([sys.executable, "-B", "-c", code, str(ROOT)], stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=LIMIT)
        self.assertEqual(ran.stdout.decode().strip(), "speech is not there on this system yet")

    def test_muted(self):
        self.assertFalse(speech.muted(False, {}))
        self.assertTrue(speech.muted(True, {}) and speech.muted(False, {"KUMITE_NO_SPEECH": "1"}))


@POSIX
class SpeechTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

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

    def test_a_signal_inside_stop_leaves_the_child_to_the_next_stop(self):
        sleeper = fake(self.dir, "say", "exec sleep %d" % LIFE)
        for where in ("kill", "wait"):
            with self.subTest(where=where):
                speaker = speech.Speaker("darwin", lambda n: sleeper)
                speaker.speak("hi")
                child = speaker.child
                self.addCleanup(lambda child=child: child.poll() is None and child.kill())
                at = mock.patch.object(speech, "_kill", side_effect=KeyboardInterrupt) if where == "kill" else \
                    mock.patch.object(child, "wait", side_effect=KeyboardInterrupt)
                with at, self.assertRaises(KeyboardInterrupt):
                    speaker.stop()
                self.assertTrue(self.stop_in_time(speaker))
                self.assertIsNotNone(child.returncode)
                self.assertIsNone(speaker.child)
                with mock.patch.object(speech, "_kill", side_effect=AssertionError):
                    self.assertTrue(speaker.stop())  # once more is harmless

    def test_no_new_child_while_the_old_one_cannot_be_ended(self):
        sleeper = fake(self.dir, "say", "exec sleep %d" % LIFE)
        speaker = speech.Speaker("darwin", lambda n: sleeper)
        speaker.speak("a")
        old = speaker.child
        self.addCleanup(lambda: old.poll() is None and old.kill())
        with mock.patch.object(speech, "_kill"), mock.patch.object(speech, "WAIT", 0.1), \
                mock.patch.object(speech.subprocess, "Popen", side_effect=AssertionError("a second voice")):
            speaker.speak("b")
            self.assertFalse(speaker.stop())
        self.assertIs(speaker.child, old)
        speaker.speak("c")
        self.assertIsNotNone(old.returncode)
        self.assertIsNot(speaker.child, old)
        self.assertTrue(speaker.stop())

    def test_the_text_holds_no_command_for_say(self):
        out = Path(self.dir, "out")
        speaker = speech.Speaker("darwin", lambda n, say=fake(self.dir, "say", "cat > %s" % out): say)
        for text, want in (("a [[slnc 600000]] b", "a [ [slnc 600000]] b"), ("[[[x", "[ [ [x"), ("[[[[", "[ [ [ ["), ("a[0][1] [", "a[0][1] [")):
            speaker.speak(text)
            self.assertTrue(until(speaker.done))
            self.assertEqual(out.read_text(encoding="utf-8"), want)
        speaker.stop()

    def test_a_start_that_fails_after_the_question_gives_one_notice_of_our_own_words(self):
        gone, broken = os.path.join(self.dir, "gone"), fake(self.dir, "say", "exit 0")
        os.chmod(broken, 0o644)
        for found in ([gone], [broken], [gone, None]):  # removed, not to be run, or not found any more
            with self.subTest(found=found):
                answers, notes = list(found), []
                speaker = speech.Speaker("darwin", lambda n: answers.pop(0) if answers else None, notes.append)
                if len(found) > 1:
                    self.assertIsNone(speech.refusal("darwin", speaker.which))
                speaker.speak("a")
                speaker.speak("b")
                self.assertTrue(speaker.stop() and speaker.done())
                self.assertIsNone(speaker.child)
                self.assertEqual(notes, ["speech: the say command did not start; the tour goes on without speech"])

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
