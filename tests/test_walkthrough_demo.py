"""The demo: the same repo and ids everywhere, a tour that passes, and a temp folder that is gone, or left and named."""
import argparse
import io
import json
import os
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import walkthrough_fixture as fixture  # noqa: E402
from kumite_walkthrough import cli, cover, demo, files  # noqa: E402

BASE, HEAD = "3fb5de6aa40fddf14308f2fca00dd85cd7aa37da", "1323df948839ffefb3c0b026ae537361d065289b"
LEFT = "walkthrough: demo folder not removed: %s (%s)\n"
OTHER = "what is there now is not the folder that was made"
CHILD = """import argparse, sys, time
sys.path.insert(0, %r)
from kumite_walkthrough import cli, demo
def show(args):
    print("shown", flush=True)
    time.sleep(60)
    return 0
sys.exit(cli._coded(lambda: demo.run(argparse.Namespace(), show)))
""" % str(ROOT)


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.repo = fixture.make(self)  # its environment, and a place beside it
        self.temp = os.path.join(self.repo.dir, "temp")
        os.mkdir(self.temp)
        own = mock.patch.object(tempfile, "tempdir", self.temp)
        own.start()
        self.addCleanup(own.stop)

    def demo(self, show=lambda args: 0):
        """(exit code, standard error, the folder of the run) of a demo with this show."""
        seen, err = [], io.StringIO()

        def noted(args):
            seen.append(os.path.dirname(args.repo))
            return show(args)
        with mock.patch.object(sys, "stderr", err):
            code = cli._coded(lambda: demo.run(argparse.Namespace(plain=True), noted))
        return code, err.getvalue(), seen[0] if seen else None

    def result(self):
        """What the check says while the demo is there."""
        out = []

        def show(args):
            self.assertTrue(args.plain)
            out.append(cover.check(args.repo, files.read(args.file, args.repo).raw, args.file))
            return 0
        code, err, folder = self.demo(show)
        self.assertEqual((code, err), (0, "walkthrough: demo repo at %s, %s..%s\n" % (os.path.join(folder, "repo"), BASE[:7], HEAD[:7])))
        self.assertEqual(os.listdir(self.temp), [])
        return out[0]

    def test_tour_content_and_check(self):
        got = self.result()
        self.assertTrue(got.ok)
        self.assertEqual([(s["id"], s["risk"], s["part_ids"], s["hunks"], s["finding_ids"]) for s in got.tour["stops"]], [
            ("S1", "low", ["P1"], ["settings.py#1", "README.md#1"], []), ("S2", "medium", ["P1"], ["settings.py#2"], ["F1"]),
            ("S3", "low", ["P2"], ["tests/test_settings.py#1", "tests/test_settings.py#2"], [])])
        self.assertEqual({h.id: (h.added, h.removed) for h in got.source.hunks}, {
            "README.md#1": (1, 0), "settings.py#1": (1, 1), "settings.py#2": (1, 0), "tests/test_settings.py#1": (3, 0), "tests/test_settings.py#2": (4, 0)})
        line = demo.SETTINGS.split("\n").index("    return found") + 1  # there the new line stands
        self.assertEqual([(f["path"], f["line"], f["level"], f["state"]) for f in got.tour["findings"]], [("settings.py", line, "nit", "open")])

    def test_command_is_harmless_anywhere(self):
        (entry,) = demo.TOUR["after_merge"]
        self.assertEqual((entry["stop"], entry["run"][:5]), ("S2", "echo "))
        for word in ["/", "tests", "unittest", "discover", ";", "$", "`", ">", "|", "&"] + [name for path in demo.FIRST for name in path.split("/")]:
            self.assertNotIn(word, entry["run"])

    def test_the_tests_of_the_demo_pass(self):
        def show(args):
            done = subprocess.run([sys.executable, "-B", "-m", "unittest", "tests.test_settings"], cwd=args.repo, stderr=subprocess.PIPE, timeout=60)
            self.assertIn(b"Ran 3 tests", done.stderr)
            return done.returncode
        self.assertEqual(self.demo(show)[0], 0)

    def test_fixed_ids_under_hostile_settings(self):
        mark, hooks, home = (os.path.join(self.repo.dir, n) for n in ("mark", "bad/hooks", "home"))
        os.makedirs(hooks)
        for name in ("pre-commit", "post-commit", "reference-transaction"):
            Path(hooks, name).write_text("#!/bin/sh\necho ran >> '%s'\nexit 1\n" % mark, encoding="utf-8")
            os.chmod(os.path.join(hooks, name), 0o755)
        good = "[commit]\n\tgpgsign = true\n[core]\n\tautocrlf = true\n\thooksPath = %s\n[init]\n\tdefaultBranch = other\n\ttemplateDir = %s\n" % (
            json.dumps(hooks), json.dumps(os.path.dirname(hooks)))
        config = os.path.join(home, ".gitconfig")
        self.repo.write("a", "1\n")
        before = self.repo.commit()
        bad = dict(GIT_CONFIG_GLOBAL=config, GIT_CONFIG_SYSTEM=config, GIT_TEMPLATE_DIR=os.path.dirname(hooks), GIT_DIR=os.path.join(self.repo.top, ".git"),
                   GIT_WORK_TREE=self.repo.top, GIT_INDEX_FILE=os.path.join(self.repo.dir, "index"), GIT_DEFAULT_HASH="sha256", GIT_AUTHOR_NAME="x")
        for text in (good, "[broken\n"):  # with the second every git that reads it fails
            Path(config).write_text(text, encoding="utf-8")
            with mock.patch.dict(os.environ, bad):
                kept = dict(os.environ)
                for _ in range(2):
                    got = self.result()
                    self.assertTrue(got.ok)
                    self.assertEqual((got.tour["base"], got.tour["head"]), (BASE, HEAD))
                self.assertEqual(dict(os.environ), kept)
        self.assertFalse(os.path.lexists(mark))
        self.assertEqual((self.repo.git("rev-parse", "HEAD"), self.repo.git("status", "--porcelain")), (before, ""))

    def test_a_tour_that_fails_is_not_shown(self):
        with mock.patch.dict(demo.TOUR, stops=demo.TOUR["stops"][:2]):
            self.assertEqual(self.demo(), (2, "walkthrough: demo tour failed its own check\n", None))
        self.assertEqual(os.listdir(self.temp), [])

    def test_the_folder_is_gone_whatever_show_does(self):
        for error, code, said in ((ValueError("x"), 2, "internal error: ValueError: x"), (KeyboardInterrupt(), 2, "interrupted"), (None, 1, None)):
            got, err, folder = self.demo(mock.Mock(side_effect=error, return_value=1))
            self.assertEqual((got, err.split("\n")[1:-1], os.listdir(self.temp)), (code, ["walkthrough: " + said] if said else [], []))

    def test_no_folder_to_make_it_in(self):
        with mock.patch.object(tempfile, "tempdir", os.path.join(self.temp, "none")):
            code, err, folder = self.demo()
        self.assertEqual((code, folder), (2, None))
        self.assertIn("walkthrough: cannot make a temp folder: No such file or directory: ", err)

    @unittest.skipUnless(os.name == "posix", "signals of POSIX systems")
    def test_a_real_signal_removes_the_folder(self):
        for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            run = subprocess.Popen([sys.executable, "-B", "-c", CHILD], env=dict(os.environ, TMPDIR=self.temp), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(run.stdout.readline(), b"shown\n")
            self.assertEqual(len(os.listdir(self.temp)), 1)
            run.send_signal(number)
            err = run.communicate(timeout=30)[1].decode("utf-8")
            self.assertEqual((run.returncode, err.split("\n")[1:], os.listdir(self.temp)), (2, ["walkthrough: interrupted", ""], []))

    @unittest.skipUnless(os.name == "posix", "signals of POSIX systems")
    def test_a_signal_right_after_the_folder_is_made(self):
        real = tempfile.mkdtemp

        def make(**kw):
            path = real(**kw)
            os.kill(os.getpid(), signal.SIGTERM)
            return path
        with mock.patch.object(tempfile, "mkdtemp", make):
            self.assertEqual(self.demo(), (2, "walkthrough: interrupted\n", None))
        self.assertEqual(os.listdir(self.temp), [])

    @unittest.skipUnless(os.name == "posix", "signals of POSIX systems")
    def test_a_signal_does_not_stop_the_removal(self):
        real = demo._empty

        def empty(made):
            for number in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
                os.kill(os.getpid(), number)
            real(made)
        for error, code in ((None, 0), (ValueError("x"), 2)):
            with mock.patch.object(demo, "_empty", empty):
                self.assertEqual(self.demo(mock.Mock(side_effect=error, return_value=0))[0], code)
            self.assertEqual(os.listdir(self.temp), [])

    def test_another_folder_or_a_link_in_its_place_is_left(self):
        away, mine = os.path.join(self.repo.dir, "away"), os.path.join(self.repo.dir, "mine")
        os.mkdir(mine)
        Path(mine, "f").write_text("kept", encoding="utf-8")

        def swap(put, code=0, error=None):
            def show(args):
                os.rename(os.path.dirname(args.repo), away)
                put(os.path.dirname(args.repo))
                if error:
                    raise error
                return code
            return show

        def folder(path):
            os.mkdir(path)
            Path(path, "f").write_text("kept", encoding="utf-8")
        for put, code, error in ((folder, 0, None), (folder, 1, None), (folder, 0, ValueError("x")), (lambda p: os.symlink(mine, p), 0, None),
                                 (lambda p: os.symlink(away, p), 0, None)):
            got, err, path = self.demo(swap(put, code, error))
            self.assertEqual(got, 2 if error else code or 2)
            self.assertEqual(err.split("\n", 1)[1], LEFT % (path, OTHER) + ("walkthrough: internal error: ValueError: x\n" if error else ""))
            self.assertTrue(os.path.lexists(path))
            self.assertTrue(os.path.isdir(os.path.join(away, "repo", ".git")))
            if put is folder:
                self.assertEqual(Path(path, "f").read_text(encoding="utf-8"), "kept")
            os.rename(away, os.path.join(self.repo.dir, "old-" + os.path.basename(path)))
        self.assertEqual(Path(mine, "f").read_text(encoding="utf-8"), "kept")
        got, err, path = self.demo(lambda args: os.rename(os.path.dirname(args.repo), away))
        self.assertEqual((got, err.split("\n", 1)[1]), (2, LEFT % (path, "No such file or directory: " + path)))

    def test_no_link_inside_is_followed(self):
        """Both ways of removal: by the open folder, and by names as on Windows."""
        mine = os.path.join(self.repo.dir, "mine")
        os.mkdir(mine)
        Path(mine, "f").write_text("kept", encoding="utf-8")
        mode = os.stat(mine).st_mode

        def show(args):
            for at in (os.path.dirname(args.repo), args.repo):
                os.symlink(mine, os.path.join(at, "folder"))
                os.symlink(os.path.join(mine, "f"), os.path.join(at, "file"))
                os.symlink("nowhere", os.path.join(at, "dangling"))
            return 0
        for by_handle in {demo.BY_HANDLE, False}:
            with mock.patch.object(demo, "BY_HANDLE", by_handle):
                self.assertEqual((self.demo(show)[0], os.listdir(self.temp)), (0, []))
            self.assertEqual((os.listdir(mine), os.stat(mine).st_mode, Path(mine, "f").read_text(encoding="utf-8")), (["f"], mode, "kept"))

    def test_a_removal_that_fails_is_said(self):
        real = os.rmdir

        def rmdir(path, **kw):
            if os.path.basename(path) == "tests":
                raise PermissionError(13, "Permission denied", path)
            real(path, **kw)
        with mock.patch.object(os, "rmdir", rmdir):
            code, err, folder = self.demo()
        self.assertEqual((code, err.split("\n", 1)[1]), (2, LEFT % (folder, "Permission denied: tests")))
        self.assertIn("tests", os.listdir(os.path.join(folder, "repo")))

    def test_a_read_only_file_on_windows(self):
        """remove() fails until the file may be written, as there; a link is never made writable."""
        path = os.path.join(self.temp, "f")
        Path(path).write_text("x", encoding="utf-8")
        os.chmod(path, 0o400)
        with mock.patch.object(os, "unlink", lambda p: self.assertTrue(os.stat(p).st_mode & 0o200)) as remove:
            demo._writable(remove, path, None)
            os.chmod(path, 0o400)
            os.symlink(path, path + "-link")
            with self.assertRaises(PermissionError):
                demo._writable(remove, path + "-link", (None, PermissionError(), None))
        self.assertFalse(os.stat(path).st_mode & 0o200)


if __name__ == "__main__":
    unittest.main()
