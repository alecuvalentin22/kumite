"""`view` and `demo` on a real terminal, with a stand-in for the `say` of macOS: no test makes a sound."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import json
import os
import re
import select as waiting
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from kumite_walkthrough import popup, viewer_plain  # noqa: E402
from test_walkthrough_cli_check import Base, tool  # noqa: E402

try:
    import fcntl
    import pty
    import termios
except ImportError:  # Windows
    pty = None

# The command as on macOS or on another system. A popup starts this same file, so it is there too.
TOOL = """import os, sys, types
sys.path.insert(0, %r)
from kumite_walkthrough import cli, popup, speech
speech.sys = types.SimpleNamespace(platform=os.environ.get("FAKE_PLATFORM", "darwin"), stderr=sys.stderr)
popup.TOOL = os.path.abspath(__file__)
sys.exit(cli.main(sys.argv[1:]))
""" % str(ROOT)
SAY = '#!/bin/sh\necho $$ >> "%s"\ncat >> "%s"\nexec sleep 300\n'
# A popup whose server has other settings than the caller. q comes once a text is in a file: in what the popup shows, or
# in what was heard. After 30 seconds it comes in any case, so that a test that waits for nothing ends. Only when the
# text came is there a file `came`: a test that does not find it is red.
TMUX = """#!%s
import subprocess, sys, time
if sys.argv[1:] == ["-V"]:
    print("tmux 3.4")
    sys.exit(0)
seen, place, text, came = %r
with open(seen, "wb") as out:
    run = subprocess.Popen(["/bin/sh", "-c", sys.argv[-1]], stdin=subprocess.PIPE, stdout=out, env={"PATH": "/nonexistent"})
def there():
    try:
        with open(place, "rb") as file:
            return text.encode("utf-8") in file.read()
    except FileNotFoundError:
        return False
end = time.monotonic() + 30
while run.poll() is None and time.monotonic() < end and not there():
    time.sleep(0.05)
if there():
    open(came, "w").close()
run.communicate(b"q\\n")
"""
AUTO = "walkthrough: --auto has no effect: it needs a terminal for the keys, and on Windows the full screen\n"
REFUSED = "walkthrough: speech is not there on this system yet\n"


@unittest.skipIf(pty is None, "this system has no pty module, so no real terminal run")
class LiveTests(Base):
    def setUp(self):
        self.repo, self.got, self.path = self.made()
        self.bin, self.temp = os.path.join(self.repo.dir, "bin"), os.path.join(self.repo.dir, "temp")
        os.mkdir(self.bin)
        os.mkdir(self.temp)
        self.pids, self.said = Path(self.repo.dir, "pids"), Path(self.repo.dir, "said")
        self.script("say", SAY % (self.pids, self.said))
        for name in ("git", "cat", "sleep", "env"):  # all that is run by name; the folder of the real say is not on PATH
            os.symlink(shutil.which(name), os.path.join(self.bin, name))
        self.tool = os.path.join(self.repo.dir, "tool.py")
        Path(self.tool).write_text(TOOL, encoding="utf-8")
        self.env = dict(os.environ, PATH=self.bin, TERM="xterm-256color", TMPDIR=self.temp)
        for name in ("KUMITE_NO_SPEECH", "NO_COLOR", "TMUX"):
            self.env.pop(name, None)
        self.args = ["view", self.path, "--repo", self.repo.top]

    def script(self, name, text):
        path = Path(self.bin, name)
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def popup(self, text, heard=False):
        """The stand-in for tmux; q comes once the popup shows the text, or once it was heard. After the run: text_came()."""
        seen, self.came = os.path.join(self.repo.dir, "popup"), Path(self.repo.dir, "came")
        if self.came.exists():
            self.came.unlink()
        self.script("tmux", TMUX % (sys.executable, (seen, str(self.said) if heard else seen, text, str(self.came))))

    def text_came(self):
        self.assertTrue(self.came.exists(), "the text that the popup waits for never came")

    def heard(self):
        return self.said.read_text(encoding="utf-8") if self.said.exists() else ""

    def run_it(self, args, *steps, **kw):
        """(exit code, all it showed) on a terminal. steps: (what must be shown, or heard, first; then keys, a signal
        or a function of the process and the terminal). out: another standard output than the terminal."""
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
        run = subprocess.Popen([sys.executable, self.tool] + args, stdin=slave, stdout=kw.get("out", slave), stderr=slave, start_new_session=True,
                               env=dict(self.env, **kw.get("env", {})))
        os.close(slave)
        steps, shown, from_here, end = list(steps), b"", 0, time.monotonic() + 40
        try:
            while run.poll() is None or waiting.select([master], [], [], 0)[0]:
                self.assertLess(time.monotonic(), end, "no end: %r, heard %r" % (shown, self.heard()))
                if waiting.select([master], [], [], 0.05)[0]:
                    try:
                        part = os.read(master, 65536)
                    except OSError:  # so Linux says that the other end is closed
                        part = b""
                    if not part:
                        break
                    shown += part
                if steps and (steps[0][0].encode() in shown[from_here:] or steps[0][0] in self.heard()):
                    from_here, act = len(shown), steps.pop(0)[1]
                    if isinstance(act, bytes):
                        os.write(master, act)
                    elif callable(act):
                        act()
                    else:
                        run.send_signal(act)
            run.wait(20)
        finally:
            os.close(master)
            run.kill()
            run.wait()
        self.assertEqual(steps, [], shown)
        return run.returncode, shown.decode("utf-8", "replace").replace("\r\n", "\n")

    def none_left(self, count=None):
        """Each child that spoke is gone; their number, when it is given."""
        pids = self.pids.read_text().split() if self.pids.exists() else []
        if count is not None:
            self.assertEqual(len(pids), count)
        for pid in pids:
            with self.assertRaises(ProcessLookupError):
                os.kill(int(pid), 0)

    def story(self):
        stop = json.loads(Path(self.path).read_text(encoding="utf-8"))["stops"][0]
        return "%s. %s" % (stop["heading"], stop["story"])

    def test_no_run_can_find_the_real_say(self):
        os.unlink(os.path.join(self.bin, "say"))
        self.assertIsNone(shutil.which("say", path=self.env["PATH"]))

    def test_speak_reads_the_stop_and_every_way_out_ends_the_child(self):
        for flags in ([], ["--plain"]):
            for name, act, want in (("q", b"q\n", 0), ("Ctrl-C", signal.SIGINT, 0), ("SIGTERM", signal.SIGTERM, 2), ("SIGHUP", signal.SIGHUP, 2)):
                with self.subTest(name, flags=flags):
                    code, shown = self.run_it(self.args + flags + ["--speak"], (self.story(), act))
                    self.assertEqual(code, want, shown)
                    self.assertNotIn("Traceback", shown)
                    self.none_left(1)
                self.pids.unlink()
                self.said.unlink()

    def test_a_closed_output_ends_the_child(self):
        left, right = os.pipe()
        try:
            code, shown = self.run_it(self.args + ["--speak"], (self.story(), lambda: os.close(left)), ("", b"p\nn\n"), out=right)
        finally:
            os.close(right)
        self.assertEqual((code, "Traceback" in shown), (0, False), shown)
        self.none_left()

    def test_s_turns_speech_on_where_it_can_be_had(self):
        for flags in ([], ["--plain"]):
            with self.subTest(flags=flags):
                code, shown = self.run_it(self.args + flags, ("Stop 1 of 2", b"s\n" if flags else b"s"), (self.story(), b"q\n"))
                self.assertEqual(code, 0, shown)
                self.assertIn("speech on", shown)
                self.none_left(1)
            self.pids.unlink()
            self.said.unlink()
            _, shown = self.run_it(self.args + flags, ("Stop 1 of 2", b"s\n" if flags else b"s"), (viewer_plain.ABSENT["s"], b"q\n"), env={"FAKE_PLATFORM": "linux"})
            self.assertFalse(self.pids.exists(), shown)

    def test_muted_wins_and_says_nothing(self):
        for flags, env in ((["--no-speak"], {}), ([], {"KUMITE_NO_SPEECH": "1"}), (["--no-speak"], {"FAKE_PLATFORM": "linux"})):
            for plain in ([], ["--plain"]):
                with self.subTest(flags=flags + plain, env=env):
                    code, shown = self.run_it(self.args + ["--speak"] + flags + plain, ("Stop 1 of 2", b"s\n" if plain else b"s"),
                                              (viewer_plain.ABSENT["s"], b"q\n"), env=env)
                    self.assertEqual((code, "walkthrough:" in shown, self.pids.exists()), (0, False, False), shown)

    def test_speak_is_refused_before_anything_is_shown(self):
        for flags in ([], ["--plain"], ["--popup"]):  # the popup is not even asked for: there is no tmux here
            self.assertEqual(self.run_it(self.args + ["--speak"] + flags, env={"FAKE_PLATFORM": "linux"}), (2, REFUSED))
        os.unlink(os.path.join(self.bin, "say"))
        self.assertEqual(self.run_it(self.args + ["--speak"]), (2, "walkthrough: speech needs the macOS command say, and it was not found\n"))

    def test_a_say_that_does_not_start_is_said_after_the_full_screen(self):
        self.script("say", "#!/no/such/program\n")
        code, shown = self.run_it(self.args + ["--speak"], ("Stop 1 of 2", b"q"))
        line = "walkthrough: speech: the say command did not start; the tour goes on without speech\n"
        self.assertEqual((code, shown.count(line)), (0, 1), shown)
        self.assertGreater(shown.index(line), shown.index("\x1b[?1049l"))
        code, shown = self.run_it(self.args + ["--speak", "--plain"], ("Stop 1 of 2", b"q\n"))
        self.assertEqual((code, shown.count(line)), (0, 1), shown)

    def test_auto_goes_on_by_itself_in_the_plain_viewer_on_a_terminal(self):
        began = time.monotonic()
        code, shown = self.run_it(self.args + ["--plain", "--auto", "--auto-seconds", "1"], ("Stop 2 of 2", b""), ("end of tour", b"q\n"))
        self.assertEqual((code, "no effect" in shown), (0, False), shown)
        self.assertGreater(time.monotonic() - began, 2)  # the seconds are those of the flag, for both stops
        self.assertLess(time.monotonic() - began, 15)

    def test_auto_with_speech_waits_for_the_end_of_the_text(self):
        self.script("say", '#!/bin/sh\ncat >> "%s"\n' % self.said)
        began = time.monotonic()
        code, shown = self.run_it(self.args + ["--plain", "--auto", "--speak"], ("end of tour", b"q\n"))  # not 2 times 20 seconds
        self.assertGreater(time.monotonic() - began, 10)  # but 5 for each stop, though this say ends at once
        self.assertEqual((code, self.heard()), (0, self.story() * 2), shown)

    def test_auto_without_a_terminal_has_no_effect_and_says_so(self):
        code, out, err = tool(*self.args + ["--plain", "--auto"], input=b"q\n")
        self.assertEqual((code, err), (0, AUTO))
        self.assertNotIn("by itself", out)

    def test_auto_without_a_terminal_stays_at_the_stop_until_a_line_comes(self):
        # What the sentence says happens: keys from a pipe start no timer; the twin on a terminal goes on after its second.
        args = self.args + ["--plain", "--auto", "--auto-seconds", "1"]
        run = subprocess.Popen([sys.executable, self.tool] + args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.env)
        try:
            shown = b""
            while b"q: quit" not in shown:
                self.assertTrue(waiting.select([run.stdout], [], [], 30)[0], shown)
                part = os.read(run.stdout.fileno(), 65536)
                self.assertTrue(part, shown)
                shown += part
            self.assertEqual(waiting.select([run.stdout], [], [], 2.5)[0], [])
            out, err = run.communicate(b"n\nq\n", timeout=30)
        finally:
            run.kill()
            run.communicate()
        self.assertNotIn(b"Stop 2 of 2", shown)
        self.assertIn(b"Stop 2 of 2", out)
        self.assertEqual((run.returncode, err.decode()), (0, AUTO))
        code, shown = self.run_it(args, ("Stop 2 of 2", b"q\n"))
        self.assertEqual((code, "no effect" in shown), (0, False), shown)

    def test_what_is_spoken_is_masked(self):
        tour, word = json.loads(Path(self.path).read_text(encoding="utf-8")), "gh" + "p_" + "a1B2" * 9
        tour["stops"][0]["story"] = "It sends " + word
        path = self.saved(self.repo, tour)
        self.run_it(["view", path, "--repo", self.repo.top, "--speak", "--plain"], ("A heading. It sends ***", b"q\n"))
        self.assertNotIn(word, self.heard())

    def test_a_popup_speaks_and_is_muted_as_the_caller_says(self):
        self.assertIn("KUMITE_NO_SPEECH", popup.CALLERS)
        for flags, env, heard in ((["--speak"], {}, True), (["--speak", "--no-speak"], {}, False), (["--speak"], {"KUMITE_NO_SPEECH": "1"}, False)):
            with self.subTest(flags=flags, env=env):
                self.popup(self.story() if heard else "Stop 1 of", heard)
                code, shown = self.run_it(self.args + ["--popup", "--plain"] + flags, env=dict(env, TMUX="x,1,0"))
                self.text_came()
                self.assertEqual((code, self.story() in self.heard()), (0, heard), shown)
                self.none_left(int(heard))
            if heard:
                self.pids.unlink()
                self.said.unlink()

    def test_demo_shows_the_example_and_leaves_nothing(self):
        for flags in ([], ["--plain"], ["--plain", "--auto", "--auto-seconds", "1"]):
            there, to_the_end = [], [("Stop 1 of 3", b"nnq")]  # the full screen draws only what is new
            if flags:
                to_the_end = [("Stop %d of 3" % n, b"" if "--auto" in flags else b"n\n") for n in (1, 2)] + [("Stop 3 of 3", b"q\n")]
            for steps, want in ((to_the_end, 0), ([("Stop 1 of 3", signal.SIGTERM)], 2)):
                with self.subTest(flags=flags, want=want):
                    code, shown = self.run_it(["demo"] + flags, ("demo repo at ", lambda: there.extend(os.listdir(self.temp))), *steps)
                    self.assertEqual((code, os.listdir(self.temp)), (want, []), shown)
            self.assertEqual([name[:12] for name in there], ["kumite-demo-"] * 2)

    def test_demo_speaks_or_refuses_before_a_folder_is_made(self):
        code, shown = self.run_it(["demo", "--speak"], ("A default value. The timeout is now one of the defaults", b"q"))
        self.assertEqual((code, os.listdir(self.temp)), (0, []), shown)
        self.none_left(1)
        self.assertEqual(self.run_it(["demo", "--speak"], env={"FAKE_PLATFORM": "linux"}), (2, REFUSED))

    def test_demo_in_a_popup(self):
        self.popup("Stop 1 of 3")
        code, shown = self.run_it(["demo", "--popup", "--plain"], env={"TMUX": "x,1,0"})
        self.text_came()
        self.assertEqual((code, shown.count("\n"), os.listdir(self.temp)), (0, 1, []), shown)

    def test_demo_has_the_options_of_view_but_no_place(self):
        flags = [set(re.findall(r"(?m)^  (--[a-z-]+)", tool(name, "--help")[1])) for name in ("view", "demo")]
        self.assertEqual(flags[0] - flags[1], {"--repo"})
        self.assertEqual(flags[1] - flags[0], set())
        for words in (["tour.json"], ["--repo", "."], ["--status-dir", "."]):
            self.assertEqual(tool("demo", *words), (2, "", "walkthrough: unrecognized arguments; see walkthrough --help\n"))


if __name__ == "__main__":
    unittest.main()
