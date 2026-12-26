import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import errno
import io
import ntpath
import os
import socket
import stat
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import walkthrough_fixture as fixture  # noqa: E402
from kumite_walkthrough import Problem, cli, files, gitrun, model, select  # noqa: E402

RAW = b'{"kumite_tour": 1}\n'


class Base(unittest.TestCase):
    def setUp(self):
        self.repo = repo = fixture.make(self)
        self.top = repo.top
        repo.write(".gitignore", "*.html\n")
        repo.write("a", "1\n")
        self.base = repo.commit()
        self.out = os.path.join(os.path.dirname(self.top), "out")  # beside the repo
        os.mkdir(self.out)
        self.file = self.at("t.json")
        self.put(self.file, RAW)

    def at(self, *names):
        return os.path.join(self.out, *names)

    def put(self, path, data=b"old"):
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def get(self, path):
        with open(path, "rb") as fh:
            return fh.read()

    def fails(self, message, call, *args):
        with self.assertRaises(Problem) as ctx:
            call(*args)
        self.assertEqual(str(ctx.exception), message)


class ReadTests(Base):
    def test_named_file_and_link_to_it(self):
        got = files.read(self.file, self.top)
        self.assertEqual((got.raw, got.path), (RAW, self.file))
        os.symlink("t.json", self.at("link"))
        self.assertEqual(files.read(self.at("link"), self.top)[:2], (RAW, self.at("link")))
        self.assertEqual(files.read(self.put(self.at("empty"), b""), self.top).raw, b"")

    def test_default_is_the_one_tour_of_the_work_tree(self):
        path = select.tour_path(self.top, "worktree", self.base)
        self.fails("no tour file at " + os.path.join(os.path.dirname(path), "tour-*.json"), files.read, None, self.top)
        os.mkdir(os.path.dirname(path))
        self.put(path, RAW)
        os.mkdir(os.path.join(self.top, "sub"))
        self.assertEqual(files.read(None, os.path.join(self.top, "sub"))[:2], (RAW, path))

    def test_missing_and_unreadable(self):
        self.fails("no tour file at " + self.at("no"), files.read, self.at("no"), self.top)
        self.fails('no tour file at ""', files.read, "", self.top)
        self.fails("cannot read %s: Not a directory" % self.at("t.json", "x"), files.read, self.at("t.json", "x"), self.top)
        with self.assertRaisesRegex(Problem, r'^cannot read "a\\u0000": .*embedded null'):
            files.read("a\0", self.top)
        with mock.patch.object(os, "read", side_effect=OSError(errno.EIO, "broken")):
            self.fails("cannot read %s: broken" % self.file, files.read, self.file, self.top)

    def test_folder_pipe_socket_and_device_are_errors_and_never_block(self):
        os.mkfifo(self.at("pipe"))
        self.fails("cannot read %s: Is a directory" % self.out, files.read, self.out, self.top)
        self.fails("cannot read %s: not a regular file" % self.at("pipe"), files.read, self.at("pipe"), self.top)
        with mock.patch.object(os, "open", side_effect=AssertionError("opened")):
            self.fails("cannot read /dev/zero: not a regular file", files.read, "/dev/zero", self.top)
        real = os.stat(self.file)  # a pipe that took the place of the file after the first look
        with mock.patch.object(os, "stat", return_value=real):
            self.fails("cannot read %s: not a regular file" % self.at("pipe"), files.read, self.at("pipe"), self.top)

    def test_at_most_one_byte_over_the_limit_is_read(self):
        self.put(self.file, b" " * (model.MAX_BYTES + 9))
        got = files.read(self.file, self.top)
        self.assertEqual(len(got.raw), model.MAX_BYTES + 1)
        self.assertEqual([e.code for e in model.load(got.raw)[1]], ["E-JSON"])

    def piped(self, **kw):
        code = ("import sys; sys.path.insert(0, %r)\nfrom kumite_walkthrough import Problem, files\n"
                "try: t = files.read('-', '.'); print(len(t.raw), t.path)\nexcept Problem as e: print(e)" % str(ROOT))
        done = subprocess.run([sys.executable, "-B", "-c", code], stdout=subprocess.PIPE, timeout=60, **kw)
        return done.stdout.decode().strip()

    def test_dash_is_standard_input(self):
        self.assertEqual(self.piped(input=b"x" * 200000), "200000 None")
        self.assertEqual(self.piped(input=b""), "0 None")
        self.assertEqual(self.piped(input=b"x" * (model.MAX_BYTES + 9)), "%d None" % (model.MAX_BYTES + 1))
        with mock.patch.object(sys, "stdin", None):
            self.fails("cannot read standard input: it is closed", files.read, "-", self.top)

    def test_standard_input_that_would_block_is_no_short_tour(self):
        ours, theirs = socket.socketpair()
        with ours, theirs:
            ours.sendall(b"half")
            theirs.setblocking(False)
            self.assertRegex(self.piped(stdin=theirs), "^cannot read standard input: ")


class WriteTests(Base):
    def setUp(self):
        super().setUp()
        self.tour = files.read(self.file, self.top)

    def write(self, *names, **kw):
        files.write(self.top, kw.get("source", "range"), kw.get("tour", self.tour), [(n, b"new %d" % i) for i, n in enumerate(names)])

    def state(self):
        """Every file, link and folder of the repo and of the folder beside it, with bytes and mode."""
        out = {}
        for root in (self.top, self.out):
            for folder, dirs, names in os.walk(root):
                for path in (os.path.join(folder, n) for n in dirs + names):
                    st = os.lstat(path)
                    out[path] = (st.st_mode, os.readlink(path) if stat.S_ISLNK(st.st_mode) else
                                 self.get(path) if stat.S_ISREG(st.st_mode) else None)
        return out

    def refused(self, message, *names, **kw):
        before = self.state()
        self.fails(message, lambda: self.write(*names, **kw))
        self.assertEqual(self.state(), before)

    def test_new_file_and_existing_file(self):
        before = self.state()
        self.write(self.at("a.md"), self.at("b.html"))
        now = self.state()
        self.assertEqual((self.get(self.at("a.md")), self.get(self.at("b.html"))), (b"new 0", b"new 1"))
        self.assertEqual({k: v for k, v in now.items() if k in before}, before)
        self.assertEqual(len(now), len(before) + 2)
        mask = os.umask(0)
        os.umask(mask)
        self.assertEqual(stat.S_IMODE(os.stat(self.at("a.md")).st_mode), 0o666 & ~mask)
        os.chmod(self.at("a.md"), 0o622)
        os.link(self.at("a.md"), self.at("other"))
        self.write(self.at("b.html"), self.at("a.md"))
        self.assertEqual((self.get(self.at("a.md")), self.get(self.at("other"))), (b"new 1", b"new 0"))
        self.assertEqual(stat.S_IMODE(os.stat(self.at("a.md")).st_mode), 0o622)

    def test_the_tour_file_is_refused_under_every_name(self):
        os.symlink("t.json", self.at("soft"))
        os.symlink(".", self.at("loop"))
        os.link(self.file, self.at("hard"))
        for name in (self.file, self.at("soft"), self.at("hard"), self.at("loop", "..", "out", "t.json"), self.at(".", "t.json")):
            self.refused("refusing to overwrite the tour file: " + name, self.at("ok"), name)
        linked = files.read(self.at("soft"), self.top)
        self.refused("refusing to overwrite the tour file: " + self.file, self.file, tour=linked)
        self.refused("refusing to overwrite the tour file: " + self.at("soft"), self.at("soft"), tour=linked)
        self.write(self.at("ok"))

    def test_the_tour_file_on_standard_input_is_refused(self):
        with open(self.file, "rb") as fh, mock.patch.object(sys, "stdin", fh):
            tour = files.read("-", self.top)
        self.assertEqual(tour[:2], (RAW, None))
        self.refused("refusing to overwrite the tour file: " + self.file, self.file, tour=tour)
        self.write(self.at("ok"), tour=tour)

    def test_a_tour_file_that_went_or_changed_is_still_refused(self):
        os.unlink(self.file)
        for name in (self.file, self.at("T.json")):  # names that differ by case may be one file
            self.refused("refusing to overwrite the tour file: " + name, name)
        self.put(self.file, b"another")
        self.refused("refusing to overwrite the tour file: " + self.file, self.file)

    def test_two_outputs_that_are_one_file(self):
        self.put(self.at("x"))
        os.link(self.at("x"), self.at("y"))
        for one, two in ((self.at("n"), self.at("n")), (self.at("n"), self.at("N")), (self.at("x"), self.at("y"))):
            self.refused("--md and --html name the same file", one, two)
        self.write(self.at("n"), self.at("x"))

    def test_two_new_names_that_differ_by_case_or_by_the_way_an_accent_is_written(self):
        def place(name):
            return files._Place(os.path.join(self.out, name), None, [], False)
        # the last pair: the order of two accents, one of which casefold turns into a letter
        for a, b in (("caf\u00e9", "cafe\u0301"), ("CAF\u00c9", "cafe\u0301"), ("A", "a"), ("\u1fb3\u0301", "\u03b1\u0301\u0345")):
            self.assertTrue(files._same(place(a), place(b)) and files._same(place(b), place(a)), ascii((a, b)))
        self.assertFalse(files._same(place("cafe"), place("caf\u00e9")))
        with self.assertRaisesRegex(Problem, "^--md and --html name the same file$"):
            files.write(self.top, "range", files.read(self.file, self.top), [(self.at("caf\u00e9"), b"1"), (self.at("cafe\u0301"), b"2")])
        self.assertEqual(os.listdir(self.out), ["t.json"])

    def test_two_files_that_exist_and_differ_only_by_case_or_accent_form_are_refused(self):
        """On a file system that keeps both spellings apart; lstat stands in for it."""
        real, ids, out = os.lstat, {}, os.path.realpath(self.out)

        def lstat(path):
            if os.path.dirname(path) != out:
                return real(path)
            return mock.Mock(st_mode=stat.S_IFREG | 0o644, st_dev=1, st_ino=ids.setdefault(path, len(ids) + 1))
        tour = files.Tour(b"", None, mock.Mock(st_dev=0, st_ino=0))
        for one, two in (("caf\u00e9", "cafe\u0301"), ("x", "X")):
            with mock.patch.object(os, "lstat", lstat), mock.patch.object(os, "access", return_value=True), mock.patch.object(os, "replace") as moved:
                with self.assertRaisesRegex(Problem, "^--md and --html name the same file$"):
                    files.write(self.top, "range", tour, [(self.at(one), b"1"), (self.at(two), b"2")])
            self.assertEqual((moved.called, len(ids)), (False, 2))
            ids.clear()

    def test_a_windows_name_with_a_drive_and_no_separator_is_refused(self):
        folder, link = mock.Mock(st_mode=stat.S_IFDIR), mock.Mock(st_mode=stat.S_IFLNK)
        base = "C:\\work"

        def lstat(path):
            if path.endswith("new.md"):
                raise FileNotFoundError(errno.ENOENT, "no such file")
            return link if path.endswith("link") else folder
        with mock.patch.multiple(os, path=ntpath, sep="\\", altsep="/", getcwd=lambda: base, lstat=lstat, readlink=lambda p: target):
            for name in ("D:new.md", "C:new.md", "d:sub/new.md", "D:"):
                with self.assertRaises(Problem) as ctx:
                    files._checked(None, "range", files.Tour(b"", None, folder), name)
                self.assertEqual(str(ctx.exception), "cannot write %s: a drive needs a \\ after it" % name)
            for name, path in (("D:\\new.md", "D:\\new.md"), ("D:/new.md", "D:\\new.md"), ("new.md", "C:\\work\\new.md"),
                               ("\\\\host\\share\\new.md", "\\\\host\\share\\new.md")):
                self.assertEqual(files._walk(name).path, path)
            for name in (".\\C:new.md", ".\\D:new.md", "sub\\C:new.md", "C:\\work\\D:\\new.md"):
                with self.assertRaisesRegex(OSError, "a drive can only come first"):
                    files._walk(name)
            for target in ("D:new.md", "D:"):
                with self.assertRaisesRegex(OSError, "a drive needs"):
                    files._walk("C:\\link")
            target = "D:\\new.md"
            self.assertEqual(files._walk("C:\\link").path, "D:\\new.md")

    def test_on_windows_an_existing_file_is_never_replaced(self):
        real = os.rename

        def rename(old, new):  # as on Windows
            if os.path.lexists(new):
                raise FileExistsError(errno.EEXIST, "exists")
            real(old, new)
        self.put(self.at("a.md"))
        with mock.patch.object(gitrun, "WINDOWS", True), mock.patch.object(os, "rename", rename):
            self.refused("%s exists already; choose another name or remove it yourself" % self.at("a.md"), self.at("a.md"), self.at("b"))
            self.refused("cannot write %s: Not a directory" % self.at("a.md", ""), self.at("a.md", ""))
            self.write(self.at("new"))
            self.assertEqual(self.get(self.at("new")), b"new 0")
            with self.assertRaisesRegex(Problem, "a.md exists already; "):  # the first output is in place by then
                self.write(self.at("first"), self.at("a.md"))
        self.assertEqual((self.get(self.at("first")), self.get(self.at("a.md"))), (b"new 0", b"old"))
        self.assertEqual(sorted(os.listdir(self.out)), ["a.md", "first", "new", "t.json"])
        self.write(self.at("a.md"))  # elsewhere it is replaced
        self.assertEqual(self.get(self.at("a.md")), b"new 0")

    def test_windows_names_of_an_existing_file_through_the_command(self):
        """With the paths of Windows and a disk in memory."""
        disk = {}

        def lstat(path):
            if path in disk:
                return mock.Mock(st_mode=stat.S_IFREG | 0o644, st_dev=1, st_ino=2)
            if path.endswith(".md"):
                raise FileNotFoundError(errno.ENOENT, "no such file")
            return mock.Mock(st_mode=stat.S_IFDIR, st_dev=1, st_ino=1)

        def fill(temps, place, data):
            temps.append("temp")
            disk["temp"] = data

        def rename(old, new):
            if new in disk:
                raise FileExistsError(errno.EEXIST, "exists")
            disk[new] = disk.pop(old)

        def replace(old, new):
            disk[new] = disk.pop(old)
        result = mock.Mock(ok=True, may_show=True, errors=[], not_compared=[], source=mock.Mock(source="range"))
        tour = files.Tour(b"", None, mock.Mock(st_dev=0, st_ino=0))
        exists, folder, drive = "exists already; choose another name or remove it yourself", os.strerror(errno.ENOTDIR), "a drive can only come first"
        with mock.patch.multiple(os, path=ntpath, sep="\\", altsep="/", getcwd=lambda: "C:\\work", lstat=lstat, rename=rename, replace=replace,
                                 unlink=disk.pop, access=lambda *_: True), \
                mock.patch.multiple(files, read=lambda *_: tour, _in_git=lambda *_: False, _fill=fill), \
                mock.patch.multiple(cli.cover, check=lambda *_: result, again=lambda _: None), \
                mock.patch.multiple(gitrun, WINDOWS=True, top=lambda _: "C:\\work"), mock.patch.object(cli.render_md, "render", lambda _: "new"):
            for name, why in (("report.md", exists), ("report.md/", folder), ("report.md\\", folder), ("C:\\work\\D:\\..\\report.md", drive),
                              (".\\D:other\\..\\report.md", drive), ("other.md", None)):
                disk.clear()
                disk["C:\\work\\report.md"] = b"old"
                with self.subTest(name=name), mock.patch.object(sys, "stderr", io.StringIO()) as err:
                    self.assertEqual(cli.main(["render", "t.json", "--md", name]), 2 if why else 0)
                    self.assertIn(why or "", err.getvalue())
                    self.assertEqual(disk, dict({"C:\\work\\report.md": b"old"}, **({} if why else {"C:\\work\\other.md": b"new"})))

    def test_links_are_not_written_through_and_folder_links_are_resolved(self):
        self.put(self.at("target"))
        os.symlink("target", self.at("link"))
        os.symlink("nowhere", self.at("dangling"))
        os.symlink("round", self.at("round"))
        os.mkdir(self.at("real"))
        os.symlink(self.at("real"), self.at("folder"))
        for name in ("link", "dangling", "folder"):
            self.refused("cannot write %s: it is a symbolic link" % self.at(name), self.at(name))
        self.refused("cannot write %s: %s" % (self.at("round"), os.strerror(errno.ELOOP)), self.at("round"))
        self.write(self.at("folder", "a.md"))
        self.assertEqual(self.get(self.at("real", "a.md")), b"new 0")

    def test_no_folder_is_made_and_only_a_regular_file_is_replaced(self):
        os.mkfifo(self.at("pipe"))
        self.put(self.at("fixed"))
        os.chmod(self.at("fixed"), 0o444)
        for name, why in ((self.at("no", "a.md"), "No such file or directory"), (self.at("no", "..", "a.md"), "No such file or directory"),
                          (self.at("t.json", "a.md"), "Not a directory"), (self.at("t.json", "..", "a.md"), "Not a directory"),
                          (self.out, "Is a directory"), (self.at("new", ""), "No such file or directory"), ("", "Is a directory"),
                          (self.at("pipe"), "not a regular file")):
            self.refused("cannot write %s: %s" % (name or '""', why), self.at("ok"), name)
        with mock.patch.object(os, "access", return_value=False):  # also for a test run by root
            self.refused("cannot write %s: Permission denied" % self.at("fixed"), self.at("fixed"))
        with self.assertRaisesRegex(Problem, r'^cannot write "a\\u0000": .*embedded null'):
            self.write("a\0")

    def test_an_lstat_that_fails_refuses(self):
        self.put(self.at("a.md"))
        real = os.lstat
        for bad in (self.out, self.at("a.md")):
            for code in (errno.EACCES, errno.EIO):
                def lstat(path, *args, **kw):
                    if os.path.basename(str(path)) == os.path.basename(bad):
                        raise OSError(code, os.strerror(code))
                    return real(path, *args, **kw)
                before = self.state()
                with mock.patch.object(os, "lstat", lstat):
                    self.fails("cannot write %s: %s" % (self.at("a.md"), os.strerror(code)), self.write, self.at("a.md"))
                self.assertEqual(self.state(), before)

    def test_the_git_folder_is_refused(self):
        os.symlink(os.path.join(self.top, ".git"), self.at("g"))
        for name in (os.path.join(self.top, ".git", "index"), os.path.join(self.top, ".git", "new"), self.at("g", "HEAD")):
            self.refused("cannot write %s: it is inside the git folder" % name, name)
        self.write(os.path.join(self.top, "a.md"))

    def test_the_git_folders_of_a_linked_work_tree_are_refused(self):
        away, self.top = self.at("store"), self.at("tree")
        self.repo.git("init", "-q", "--separate-git-dir", away)  # no part of its path is named .git
        self.repo.git("worktree", "add", "-q", self.top)
        own = os.path.join(away, "worktrees", "tree")
        for name in (os.path.join(self.top, ".git"), os.path.join(own, "index"), os.path.join(away, "config")):
            self.refused("cannot write %s: it is inside the git folder" % name, name)
        self.write(os.path.join(self.top, "a.md"))

    def test_worktree_tour_refuses_an_output_that_git_would_see(self):
        self.repo.write("kept.html", "tracked")
        self.repo.git("add", "-f", "kept.html")
        os.symlink(self.top, self.at("repo"))
        stale = "%s is in the work tree and not ignored; it would make this tour stale"
        for name in (os.path.join(self.top, "a.md"), os.path.join(self.top, "a"), os.path.join(self.top, "kept.html"),
                     os.path.join(self.top, ":(glob)x"), self.at("repo", "a.md")):
            self.refused(stale % name, self.at("ok"), name, source="worktree")
        self.write(os.path.join(self.top, "a.html"), self.at("a.md"), source="worktree")
        self.assertEqual(self.get(os.path.join(self.top, "a.html")), b"new 0")
        self.write(os.path.join(self.top, "a.md"), source="staged")

    def test_a_git_that_fails_is_not_an_answer(self):
        self.repo.write(".git/index", "broken")
        before = self.state()
        with self.assertRaisesRegex(Problem, "^git failed: "):
            self.write(os.path.join(self.top, "a.html"), source="worktree")
        self.assertEqual(self.state(), before)

    def test_an_error_in_the_write_leaves_no_temporary_file(self):
        self.put(self.at("a.md"))
        full = OSError(errno.ENOSPC, "disk full")
        for call in ("fsync", "replace", "chmod"):
            with mock.patch.object(os, call, side_effect=full):
                self.refused("cannot write %s: disk full" % self.at("a.md"), self.at("a.md"), self.at("b"))
        with mock.patch.object(os, "fsync", side_effect=[None, full]):  # the second output: the first is not moved
            self.refused("cannot write %s: disk full" % self.at("b"), self.at("a.md"), self.at("b"))
        before = self.state()
        with mock.patch.object(os, "fsync", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.write(self.at("a.md"))
        self.assertEqual(self.state(), before)

    def test_a_temporary_file_that_stays_is_named(self):
        with mock.patch.object(os, "replace", side_effect=OSError(errno.EIO, "broken")), \
                mock.patch.object(os, "unlink", side_effect=OSError(errno.EPERM, "not allowed")):
            with self.assertRaisesRegex(Problem, r"^cannot remove the temporary file .*\.tmp: not allowed$"):
                self.write(self.at("a.md"))
        self.assertFalse(os.path.lexists(self.at("a.md")))


if __name__ == "__main__":
    unittest.main()
