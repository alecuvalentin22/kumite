"""`view --popup` with stand-ins for tmux: one that waits, one that does not, one that runs nothing."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import argparse
import json
import os
import shlex
import shutil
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
sys.path.insert(0, str(ROOT / "tests"))
from kumite_walkthrough import Problem, cli, gitrun, popup  # noqa: E402
from test_walkthrough_cli_check import TOOL, Base, tool  # noqa: E402

# A stand-in notes its arguments and the modes in the temp folder. The command gets the environment of a "server",
# which is not the caller's.
FAKE = """#!%s
import json, os, shlex, subprocess, sys, time
if sys.argv[1:] == ["-V"]:
    print(os.environ.get("FAKE_VERSION", "tmux 3.2"))
    sys.exit(0)
command = sys.argv[-1]
folder = shlex.split(command)[-1]
modes = {n: os.stat(os.path.join(folder, n)).st_mode & 0o777 for n in [""] + os.listdir(folder)}
json.dump([sys.argv[1:], modes], open(%r, "w"))
def start(keys, out=subprocess.DEVNULL):
    return subprocess.Popen(["/bin/sh", "-c", command], stdin=keys, stdout=out,
                            env={"PATH": "/nonexistent", "GIT_EXEC_PATH": "/nonexistent", "HOME": "/nonexistent",
                                 "PYTHONIOENCODING": os.environ.get("FAKE_CODE", "utf-8")})
"""
WAITS = "child = start(subprocess.PIPE)\nchild.communicate(b'q\\n')\nsys.exit(9)\n"
LEAVES = ("if os.fork() == 0:\n    child = start(subprocess.PIPE)\n    time.sleep(%s)\n    child.communicate(b'q\\n')\n    os._exit(0)\n")

# The inner run alone, with a temp folder and a git that hangs; it says how report() ended.
INNER = """import signal, sys, tempfile
sys.path.insert(0, sys.argv[1])
from kumite_walkthrough import cli, gitrun, popup
if "ignore" in sys.argv:
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
def show():
    with tempfile.TemporaryDirectory():
        gitrun.run(".", ["diff"])
print("end", popup.report(sys.argv[2], cli._coded, show))
"""

# The inner run alone, which gets a signal while it removes the private index: before the file goes, or once the folder has.
REMOVES = """import os, sys
sys.path.insert(0, sys.argv[1])
from kumite_walkthrough import cli, popup, snapshot
name, number = sys.argv[4], int(sys.argv[5])
real = getattr(os, name)
def call(*args, **kw):
    setattr(os, name, real)
    if name == "rmdir":
        real(*args, **kw)
    os.kill(os.getpid(), number)
    if name == "unlink":
        real(*args, **kw)
def show():
    with snapshot.private_index(sys.argv[3]):
        setattr(os, name, call)
print("end", popup.report(sys.argv[2], cli._coded, show))
"""


@unittest.skipUnless(os.name == "posix", "tmux is for POSIX systems")
class PopupTests(Base):
    def ready(self, body, leave=()):
        """A repo and a tour with a name full of traps, and the stand-in as `tmux`."""
        repo, _, path = self.made(leave=leave)
        self.dir, self.temp = Path(repo.dir), os.path.join(repo.dir, "temp dir")
        os.mkdir(self.temp)
        tour = os.path.join(repo.dir, "a 'b\" $(touch x) #{pid}.json")
        os.rename(path, tour)
        self.fake(body)
        os.environ.update(TMUX="x,1,0", TMPDIR=self.temp, PATH=repo.dir + os.pathsep + os.environ["PATH"])
        return repo, tour

    def fake(self, body):
        (self.dir / "tmux").write_text(FAKE % (sys.executable, str(self.dir / "seen")) + body, encoding="utf-8")
        (self.dir / "tmux").chmod(0o755)

    def git(self, script):
        """A `git` that runs the script (its arguments: those of git) before the real one."""
        (self.dir / "git").write_text('#!/bin/sh\n%s\nexec %s "$@"\n' % (script, shlex.quote(shutil.which("git"))), encoding="utf-8")
        (self.dir / "git").chmod(0o755)

    def seen(self):
        return json.loads((self.dir / "seen").read_text(encoding="utf-8"))

    def view(self, repo, tour, *flags, **kw):
        out = tool("view", tour, "--popup", "--plain", "--repo", repo.top, *flags, **kw)
        self.assertEqual(os.listdir(self.temp), [])
        return out

    def fails(self, repo, tour, message, **waits):
        """The outer run in this process, with short waits."""
        args = cli.build_parser().parse_args(["view", tour, "--popup", "--repo", repo.top])
        with mock.patch.object(popup.tempfile, "tempdir", self.temp), self.assertRaises(Problem) as caught:
            popup.run(args, self.fail, **waits)
        self.assertEqual(str(caught.exception), message)
        self.assertEqual(os.listdir(self.temp), [])

    def test_one_shell_string_without_popup_flag(self):
        repo, tour = self.ready(WAITS)
        self.assertEqual(self.view(repo, tour, "--auto", "--auto-seconds", "7", "--no-color", "--speak", "--no-speak")[0], 0)
        argv, _ = self.seen()
        self.assertEqual(argv[:-1], ["display-popup", "-E", "-w", "90%", "-h", "90%", "-d", "/"])
        inner = shlex.split(argv[-1])
        self.assertEqual(inner[:-1], [sys.executable, TOOL, "view", tour, "--repo", repo.top, "--plain", "--auto", "--no-color", "--speak", "--no-speak",
                                      "--auto-seconds", "7", "--status-dir"])
        # a new flag of `view` must be passed on too
        view = next(a for a in cli.build_parser()._actions if isinstance(a, argparse._SubParsersAction)).choices["view"]
        self.assertEqual({o for a in view._actions for o in a.option_strings} - {"-h", "--help", "--popup"},
                         {a for a in inner if a.startswith("--")})

    def test_inner_exit_code_is_returned(self):
        repo, tour = self.ready(WAITS)
        self.assertEqual(self.view(repo, tour), (0, "", ""))
        raw = json.loads(Path(tour).read_text(encoding="utf-8"))
        Path(tour).write_text(json.dumps(dict(raw, stops=raw["stops"][:1])), encoding="utf-8")
        self.assertEqual(self.view(repo, tour)[0], 1)

    def test_the_viewer_has_the_settings_of_the_caller_not_of_the_server(self):
        repo, tour = self.ready(WAITS)
        log = self.dir / "log"
        self.git('echo "$HOME|$KUMITE_NO_MOTION|${GIT_EXEC_PATH-none}|${NO_COLOR-none}" >> ' + shlex.quote(str(log)))
        os.environ["KUMITE_NO_MOTION"] = "1"
        os.environ.pop("NO_COLOR", None)
        self.assertEqual(self.view(repo, tour)[0], 0)
        self.assertEqual(set(log.read_text(encoding="utf-8").splitlines()), {os.environ["HOME"] + "|1|none|none"})
        self.assertGreater(len(log.read_text(encoding="utf-8").splitlines()), 6)  # the outer run alone needs fewer
        self.assertLessEqual({"NO_COLOR", "KUMITE_NO_MOTION"} | set(gitrun.KEPT), set(popup.CALLERS))

    def test_what_the_viewer_says_is_not_lost_with_the_popup(self):
        repo, tour = self.ready(WAITS)
        repo.write("a.py", "changed again\n")
        code, _, err = self.view(repo, tour)
        self.assertEqual((code, err.split(" ")[0], err.count("\n")), (1, "E-STALE", 1))
        self.assertEqual(self.view(repo, "none.json"), (2, "", "walkthrough: no tour file at %s\n" % os.path.join(os.getcwd(), "none.json")))

    def test_a_name_has_the_form_of_a_run_without_the_popup(self):
        """Whatever the streams of the caller and of the popup can write; and it is not made safe a second time."""
        repo, tour = self.ready(WAITS)
        raw = json.loads(Path(tour).read_text(encoding="utf-8"))
        Path(tour).write_text(json.dumps(dict(raw, masked_paths=[" a", "b\x01", "\u00e9", "c\\d", "e\u20ac"])), encoding="utf-8")
        for caller, server, accent in (("utf-8", "utf-8", "\u00e9"), ("utf-8", "latin-1", "\u00e9"), ("ascii", "utf-8", r'"\u00e9"')):
            with self.subTest(caller=caller, server=server):
                env = dict(os.environ, PYTHONIOENCODING=caller, FAKE_CODE=server)
                code, _, err = self.view(repo, tour, env=env)
                self.assertEqual((code, err), tool("view", tour, "--plain", "--repo", repo.top, env=env)[::2])
                forms = [line.split(": ", 1)[1].split(" is not a changed path")[0] for line in err.splitlines()]
                self.assertEqual(forms[:4], [r'"\u0020a"', r'"b\u0001"', accent, r'"c\\d"'])

    def test_what_git_says_to_the_viewer_is_not_shown_when_it_may_hold_a_secret(self):
        repo, tour = self.ready(WAITS)
        word = "short" + "-value"
        self.git('case " $* " in *" diff "*) echo "fatal: tool --password %s" >&2; exit 1;; esac' % word)
        self.assertEqual(self.view(repo, tour), (2, "", "walkthrough: git failed: exit status 1; its message is not shown, it may hold a secret\n"))

    def test_what_the_system_says_is_masked_and_a_name_is_shown(self):
        word, folder = "short" + "-value", os.path.join(self.id(), "a\nb")
        fail = mock.Mock(side_effect=OSError(5, "tool --password " + word + "\n", folder))

        def text(call, *args):
            with self.assertRaises(Problem) as got:
                call(*args)
            return str(got.exception)

        def whole():
            with popup._folder("."):
                pass
        made = tempfile.mkdtemp(prefix="kw-")
        self.addCleanup(shutil.rmtree, made, True)
        texts = {}
        with mock.patch.object(popup.tempfile, "mkdtemp", fail):
            texts["make"] = text(whole)
        with mock.patch.object(popup.tempfile, "mkdtemp", return_value=made), mock.patch.object(popup.files, "_outside_or_ignored", return_value=True), \
                mock.patch.object(popup.shutil, "rmtree", fail):
            texts["remove"] = text(whole)
        with mock.patch.object(popup.os, "open", fail):
            texts["write"] = text(popup._write, folder, "x", b"")
        with mock.patch("builtins.open", fail):
            texts["read"] = text(popup._read, folder, "x")
        for place, said in texts.items():
            with self.subTest(place=place):
                self.assertIn("tool --password ***", said)
                self.assertNotIn(word, said)
                self.assertNotIn("\n", said)
                self.assertIn(made if place == "remove" else r"a\u000ab", said)

    def hangs(self):
        """A git whose diff never ends, and the file where it notes its process id."""
        note = self.dir / "git pid"
        self.git('case " $* " in *" diff "*) echo $$ > %s.new; mv %s.new %s; exec sleep 60;; esac' % ((shlex.quote(str(note)),) * 3))
        return note

    def ends(self, args, note, *numbers):
        """Start it, send the signals once its git hangs: (exit code, output, errors). That git must be gone, and every temp file."""
        run = subprocess.Popen([sys.executable] + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(run.kill)
        until = time.monotonic() + 30
        while not note.exists() and time.monotonic() < until:
            time.sleep(0.05)
        pid = int(note.read_text())
        note.unlink()
        try:
            for number in numbers:
                if number is None:
                    with self.assertRaises(subprocess.TimeoutExpired):
                        run.wait(0.3)
                else:
                    run.send_signal(number)
            out, err = run.communicate(timeout=30)
            state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], stdout=subprocess.PIPE).stdout.strip()
            self.assertIn(state[:1], (b"", b"Z"), "git still runs")
        finally:
            if popup._alive(pid):
                os.kill(pid, signal.SIGKILL)
        self.assertEqual(os.listdir(self.temp), [])
        return run.returncode, out, err

    def test_no_git_of_the_viewer_is_left_after_an_interrupt(self):
        repo, tour = self.ready(LEAVES % 20)
        end = self.ends([TOOL, "view", tour, "--popup", "--plain", "--repo", repo.top], self.hangs(), signal.SIGINT)
        self.assertEqual(end, (2, b"", b"walkthrough: interrupted\n"))

    def meeting(self):
        """A folder as the outer run makes it."""
        folder = tempfile.mkdtemp(dir=str(self.dir))
        popup._write(folder, "caller", b'[["utf-8"], {}]')
        return folder

    def test_a_folder_that_popup_did_not_make_is_not_touched(self):
        repo, tour = self.ready("")

        def files(*names):
            folder = tempfile.mkdtemp(dir=str(self.dir))
            for name in names:
                Path(folder, name).write_text("mine", encoding="utf-8")
            return folder
        real, odd = self.meeting(), files()
        os.symlink(real, str(self.dir / "link"))
        os.symlink(os.path.join(real, "caller"), os.path.join(odd, "caller"))
        dangling = self.meeting()
        os.symlink("nowhere", os.path.join(dangling, "said"))
        cases = [files("started", "said", "status"), files(), odd, dangling, str(self.dir / "none")]
        cases += [str(self.dir / "link") + end for end in ("", "/", "/.")]
        for name in ("started", "said", "status"):
            cases.append(self.meeting())
            Path(cases[-1], name).write_text("mine", encoding="utf-8")

        def state():  # without the home folder: the Python of macOS writes its bytecode there
            return {str(p): p.lstat().st_mtime_ns if p.is_symlink() or p.is_dir() else p.read_bytes() for p in self.dir.rglob("*")
                    if "repo" not in p.parts and p.relative_to(self.dir).parts[0] != "home"}
        before = state()
        for folder in cases:
            with self.subTest(folder=folder):
                self.assertEqual(tool("view", tour, "--plain", "--repo", repo.top, "--status-dir", folder),
                                 (2, "", "walkthrough: %s is not a new folder of view --popup\n" % popup.shown(folder)))
                self.assertEqual(state(), before)
        with mock.patch.object(popup.os, "geteuid", return_value=os.geteuid() + 1), self.assertRaises(Problem):
            popup.report(real, self.fail, self.fail)
        self.assertEqual(state(), before)

    def test_a_backslash_in_a_word_of_the_command_is_refused_before_the_popup(self):
        repo, tour = self.ready(WAITS)
        bad = os.path.join(repo.dir, "a\\'b'c.json")
        os.rename(tour, bad)
        want = "walkthrough: --popup cannot name %s: some shells read a backslash in quotes in their own way\n"
        self.assertEqual(self.view(repo, bad), (2, "", want % popup.shown(bad)))
        self.assertFalse((self.dir / "seen").exists())

    def test_a_popup_closed_from_outside_ends_the_viewer_as_ctrl_c_does(self):
        self.ready("")
        note, hup, term = self.hangs(), signal.SIGHUP, signal.SIGTERM
        # tmux sends SIGTERM, and with the terminal gone comes SIGHUP: the second must not cut the way out short
        for numbers, more in (((hup,), []), ((term,), []), ((term, hup, term, hup), []), ((hup, None, term), ["ignore"])):
            with self.subTest(numbers=numbers):
                folder = self.meeting()
                self.assertEqual(self.ends(["-c", INNER, str(ROOT), folder] + more, note, *numbers), (0, b"end 2\n", b""))
                self.assertEqual((popup._read(folder, "status"), popup._read(folder, "said")), ("2", "walkthrough: interrupted\n"))

    def test_a_signal_while_the_private_index_is_removed_leaves_nothing_behind(self):
        repo, _ = self.ready("")
        for name in ("unlink", "rmdir"):
            for number in popup.SIGNALS:
                with self.subTest(name=name, number=number):
                    folder = self.meeting()
                    done = subprocess.run([sys.executable, "-c", REMOVES, str(ROOT), folder, repo.top, name, str(int(number))],
                                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    left = os.listdir(self.temp)
                    for one in left:
                        shutil.rmtree(os.path.join(self.temp, one))
                    self.assertEqual((left, done.stdout, done.stderr), ([], b"end 2\n", b""))
                    self.assertEqual(popup._read(folder, "said"), "walkthrough: interrupted\n")

    def test_a_viewer_that_is_closed_from_outside_has_not_passed(self):
        repo, tour = self.ready("")
        for number, want in ((signal.SIGINT, 0), (signal.SIGTERM, 2), (signal.SIGHUP, 2)):
            with self.subTest(number=number):
                folder = self.meeting()
                run = subprocess.Popen([sys.executable, TOOL, "view", tour, "--plain", "--repo", repo.top, "--status-dir", folder],
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE)
                self.addCleanup(run.kill)
                shown = b""
                while b"Stop 1 of" not in shown:
                    part = os.read(run.stdout.fileno(), 65536)
                    self.assertTrue(part, shown)
                    shown += part
                run.send_signal(number)
                run.communicate(timeout=30)
                self.assertEqual((run.returncode, popup._read(folder, "status")), (want, str(want)))

    def test_every_command_ends_its_git_when_the_terminal_is_closed(self):
        repo, tour = self.ready("")
        note = self.hangs()
        for args in (["check", tour], ["hunks", "--staged"], ["render", tour, "--md", str(self.dir / "out.md")], ["view", tour, "--plain"]):
            for number in (signal.SIGHUP, signal.SIGTERM):
                with self.subTest(command=args[0], number=number):
                    self.assertEqual(self.ends([TOOL] + args + ["--repo", repo.top], note, number), (2, b"", b"walkthrough: interrupted\n"))

    def test_tmux_that_returns_before_the_viewer_ends(self):
        repo, tour = self.ready(LEAVES % 3, leave=("b.py#1",))
        began = time.monotonic()
        self.assertEqual(self.view(repo, tour)[0], 1)
        self.assertGreaterEqual(time.monotonic() - began, 3)

    def test_tmux_that_runs_nothing_gives_exit_2(self):
        repo, tour = self.ready("")
        self.fails(repo, tour, "popup ended without a result", start_wait=0.3)

    def test_viewer_killed_gives_exit_2(self):
        repo, tour = self.ready("child = subprocess.Popen(['/bin/sh', '-c', ':'])\nchild.wait()\n"
                                "open(os.path.join(folder, 'started'), 'w').write(str(child.pid))\n")
        self.fails(repo, tour, "popup ended without a result", start_wait=60, end_wait=0.3)

    def test_an_interrupted_run_leaves_nothing_behind(self):
        """The signal comes when the viewer waits at its first stop. Before that it may have a temp folder of its own, which
        stays when its clean-up takes more than the second it has before SIGKILL. The tests with a git that hangs, and
        the one of the private index, see to that folder."""
        repo, tour = self.ready("")
        shown = self.dir / "shown"
        self.fake((LEAVES % 20).replace("PIPE)", "PIPE, open(%r, 'wb'))" % str(shown)))
        for number in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            run = subprocess.Popen([sys.executable, TOOL, "view", tour, "--popup", "--plain", "--repo", repo.top], stderr=subprocess.PIPE)
            found, until = [], time.monotonic() + 30
            while not found and time.monotonic() < until:
                time.sleep(0.05)
                if shown.exists() and b"Stop 1 of" in shown.read_bytes():
                    found = list(Path(self.temp).glob("kumite-popup-*/started"))
            shown.unlink()
            pid = int(found[0].read_text())
            run.send_signal(number)
            self.assertEqual((run.communicate(timeout=30)[1], run.returncode), (b"walkthrough: interrupted\n", 2))
            self.assertEqual(os.listdir(self.temp), [])
            state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], stdout=subprocess.PIPE).stdout.strip()
            self.assertIn(state[:1], (b"", b"Z"))  # Z: ended, and the stand-in has not looked yet

    def test_version_gate_and_temp_folder(self):
        repo, tour = self.ready(WAITS)
        no = (2, "", "walkthrough: --popup needs a tmux session and tmux 3.2 or later\n")
        for more in ({"FAKE_VERSION": "tmux 3.1"}, {"FAKE_VERSION": "tmux 2.9a"}, {"FAKE_VERSION": "tmux"}, {"TMUX": ""}, {"PATH": "/nonexistent"}):
            with self.subTest(more=more):
                self.assertEqual(self.view(repo, tour, env=dict(os.environ, **more)), no)
        with open(tour, "rb") as keys:
            self.assertEqual(self.view(repo, "-", stdin=keys, env=dict(os.environ, FAKE_VERSION="tmux next-3.4")), (0, "", ""))
        argv, modes = self.seen()
        self.assertEqual(modes, {"": 0o700, "tour.json": 0o600, "caller": 0o600})
        self.assertEqual(shlex.split(argv[-1])[3], os.path.join(shlex.split(argv[-1])[-1], "tour.json"))

    def test_a_temp_folder_that_would_change_the_change_is_refused(self):
        repo, tour = self.ready(WAITS)
        self.temp = os.path.join(repo.top, "tmp")
        os.mkdir(self.temp)
        os.environ["TMPDIR"] = self.temp
        code, _, err = self.view(repo, tour)
        self.assertEqual(code, 2)
        self.assertIn("is in the work tree and not ignored; set TMPDIR to another one", err)
        (Path(repo.top) / ".git" / "info" / "exclude").write_text("tmp\n", encoding="utf-8")
        self.assertEqual(self.view(repo, tour)[0], 0)


if __name__ == "__main__":
    unittest.main()
