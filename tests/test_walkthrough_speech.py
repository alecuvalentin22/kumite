import os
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


def wait_done(speaker, seconds=5):
    end = time.time() + seconds
    while not speaker.done() and time.time() < end:
        time.sleep(0.01)
    return speaker.done()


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
            self.assertTrue(wait_done(speaker))
        self.assertEqual(out.read_text(encoding="utf-8"), "Hello. A story é here")
        self.assertEqual(args.read_text().strip(), "0")
        speaker.stop()

    def test_child_that_never_reads_does_not_block(self):
        sleeper = fake(self.dir, "say", "sleep 30")
        speaker = speech.Speaker("darwin", lambda n: sleeper)
        start = time.time()
        speaker.speak("x" * (1 << 20))
        self.assertLess(time.time() - start, 1)
        start = time.time()
        speaker.stop()
        self.assertLess(time.time() - start, 2)

    def test_stop_kills_and_reaps(self):
        sleeper = fake(self.dir, "say", "sleep 30")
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
        for _ in range(200):
            if speaker.done():
                break
            time.sleep(0.01)
        self.assertEqual(out.read_bytes(), b"a?b")
        speaker.stop()


if __name__ == "__main__":
    unittest.main()
