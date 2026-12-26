import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import walkthrough_fixture as fixture  # noqa: E402
from kumite_walkthrough import Problem, cover, describe, diff, gitrun, snapshot, sources  # noqa: E402


def staged(repo):
    with snapshot.private_index(repo.top) as env:
        return gitrun.objects_diff(repo.top, ["--cached", "HEAD"], env=env)


class SnapshotTests(unittest.TestCase):
    def repo(self):
        repo = fixture.make(self)
        repo.write("a.txt", "one\n")
        repo.commit("one")
        return repo, Path(repo.top, ".git", "index")

    def test_copy_is_used_and_removed(self):
        repo, index = self.repo()
        for error in (None, KeyError):
            try:
                with snapshot.private_index(repo.top) as env:
                    copy = Path(env["GIT_INDEX_FILE"])
                    self.assertEqual(copy.read_bytes(), index.read_bytes())
                    self.assertNotIn(Path(repo.top), copy.parents)
                    if os.name != "nt":
                        self.assertEqual(stat.S_IMODE(copy.parent.stat().st_mode), 0o700)
                    repo.write("b.txt", "b\n")
                    repo.git("add", "b.txt")  # staged by another process: not in this copy
                    self.assertEqual(gitrun.run(repo.top, ["ls-files"], env), b"a.txt\n" if not error else b"a.txt\nb.txt\n")
                    if error:
                        raise error()
            except KeyError:
                self.assertIs(error, KeyError)
            self.assertFalse(os.path.lexists(str(copy.parent)))

    def test_missing_index_reads_as_empty(self):
        repo, index = self.repo()
        index.unlink()
        with snapshot.private_index(repo.top) as env:
            self.assertEqual(gitrun.run(repo.top, ["ls-files"], env), b"")
        self.assertFalse(os.path.lexists(str(index)))

    def test_an_index_that_cannot_be_read_is_a_failure(self):
        repo, index = self.repo()
        index.unlink()
        index.mkdir()
        made = []
        real = snapshot.tempfile.mkdtemp
        with mock.patch.object(snapshot.tempfile, "mkdtemp", lambda **kw: made.append(real(**kw)) or made[-1]):
            with self.assertRaises(Problem) as ctx:
                staged(repo)
        self.assertTrue(str(ctx.exception).startswith("cannot copy the index: "))
        self.assertEqual([os.path.lexists(p) for p in made], [False])

    def test_split_index_repo_reads_the_same(self):
        repo, index = self.repo()
        try:
            repo.git("update-index", "--split-index")
        except Problem:
            self.skipTest("this git refuses a split index")
        repo.write("a.txt", "two\n")
        repo.git("add", "a.txt")
        self.assertTrue(list(index.parent.glob("sharedindex.*")))
        before = index.read_bytes()
        self.assertEqual([h.id for h in diff.parse(staged(repo))], ["a.txt#1"])
        self.assertEqual(index.read_bytes(), before)

    def test_a_linked_work_tree_reads_its_own_index(self):
        repo, _ = self.repo()
        linked = os.path.join(repo.dir, "linked")
        repo.git("worktree", "add", "-q", linked)
        Path(linked, "new.txt").write_text("n\n")
        gitrun.run(linked, ["add", "new.txt"], repo.env)
        with snapshot.private_index(linked) as env:
            self.assertEqual(gitrun.run(linked, ["ls-files"], env), b"a.txt\nnew.txt\n")

    def test_the_index_of_the_repository_is_not_written(self):
        repo, index = self.repo()
        os.utime(os.path.join(repo.top, "a.txt"), (1, 1))  # git would like to note the new time
        before, seen = index.read_bytes(), index.stat()
        other = os.path.join(repo.dir, "other-index")
        with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": other}):
            self.assertEqual(staged(repo), b"")
            with snapshot.private_index(repo.top) as env:
                self.assertEqual(gitrun.run(repo.top, gitrun.DIFF + ["HEAD", "--"], env), b"")
        self.assertEqual((index.read_bytes(), index.stat().st_mtime_ns), (before, seen.st_mtime_ns))
        self.assertFalse(os.path.lexists(other))

    def test_an_edit_in_the_moment_of_the_add_is_seen(self):
        repo, index = self.repo()
        repo.git("config", "core.trustctime", "false")
        path = os.path.join(repo.top, "a.txt")
        os.utime(path, (1000000000, 1000000000))
        repo.git("add", "a.txt")
        repo.git("update-index", "--refresh")
        with open(path, "r+b") as fh:  # same size, same file, same time as the index
            fh.write(b"two\n")
        os.utime(path, (1000000000, 1000000000))
        os.utime(str(index), (1000000000, 1000000000))
        with snapshot.private_index(repo.top) as env:
            text = gitrun.run(repo.top, gitrun.DIFF + ["HEAD", "--"], env)
        self.assertEqual([h.id for h in diff.parse(text)], ["a.txt#1"])

    def test_no_program_of_the_repository_runs(self):
        repo, _ = self.repo()
        mark = os.path.join(repo.dir, "ran")
        repo.git("config", "core.fsmonitor", "touch '%s'; false" % mark)
        with snapshot.private_index(repo.top) as env:
            gitrun.run(repo.top, gitrun.DIFF + ["HEAD", "--"], env)
        self.assertFalse(os.path.lexists(mark))

    def test_a_temp_folder_inside_the_work_tree_is_not_used(self):
        repo, index = self.repo()
        repo.write("tmp/kept.txt", "k\n")
        repo.write("a.txt", "two\n")
        inside, link = os.path.join(repo.top, "tmp"), os.path.join(repo.dir, "link")
        ways = [inside, repo.top]
        if os.name != "nt":
            os.symlink(inside, link)
            ways.append(link)
        if os.path.exists(inside.upper()):  # a file system that does not tell the case of a name
            ways.append(inside.upper())
        self.addCleanup(setattr, tempfile, "tempdir", tempfile.tempdir)
        want = sources.read(repo.top, "worktree")
        before = sorted(os.listdir(str(index.parent)))
        for way in ways:
            with self.subTest(way), mock.patch.dict(os.environ, {"TMPDIR": way}):
                tempfile.tempdir = None
                with snapshot.private_index(repo.top) as env:
                    self.assertEqual(Path(env["GIT_INDEX_FILE"]).parent.parent.resolve(), index.parent.resolve())
                    self.assertEqual(stat.S_IMODE(Path(env["GIT_INDEX_FILE"]).parent.stat().st_mode) & 0o77 if os.name != "nt" else 0, 0)
                got = sources.read(repo.top, "worktree")
                self.assertEqual((got, sources.read(repo.top, "worktree")), (want, want))
                tour = dict(describe.example(), source="worktree", base=got.base, diff_sha256=got.sha256)
                tour["stops"] = [dict(tour["stops"][0], hunks=list(got.ids))]
                self.assertEqual(cover.check(repo.top, json.dumps(tour).encode()).errors, ())
                self.assertEqual(sorted(os.listdir(str(index.parent))), before)
                self.assertEqual(os.listdir(inside), ["kept.txt"])

    def test_a_folder_at_its_name_after_the_removal_is_not_touched(self):
        repo, _ = self.repo()
        real, made = os.rmdir, []

        def rmdir(path, **kw):
            real(path, **kw)
            if not made:
                made.append(os.fspath(path))
                os.mkdir(path)
                Path(path, "index").write_text("kept", encoding="utf-8")
        with mock.patch.object(os, "rmdir", rmdir):
            with snapshot.private_index(repo.top) as env:
                folder = os.path.dirname(env["GIT_INDEX_FILE"])
        self.assertEqual((made, Path(folder, "index").read_text(encoding="utf-8")), ([folder], "kept"))

    @unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0, "root lists every folder")
    def test_a_temp_folder_that_cannot_be_listed(self):
        repo, _ = self.repo()
        temp = os.path.join(repo.dir, "closed")
        os.mkdir(temp)
        os.chmod(temp, 0o300)
        try:
            with mock.patch.object(tempfile, "tempdir", temp), snapshot.private_index(repo.top):
                pass
        finally:
            os.chmod(temp, 0o700)
        self.assertEqual(os.listdir(temp), [])

    def test_a_lock_that_git_removes_in_the_same_moment_is_no_error(self):
        repo, _ = self.repo()
        temp, unlink, gone = os.path.join(repo.dir, "temp"), os.unlink, []
        os.mkdir(temp)

        def late(path, **more):
            unlink(path, **more)
            if path.endswith("index.lock") and not gone:
                gone.append(path)
                raise FileNotFoundError(2, "gone", path)
        with mock.patch.object(tempfile, "tempdir", temp), mock.patch.object(os, "unlink", late):
            with snapshot.private_index(repo.top) as env:
                Path(env["GIT_INDEX_FILE"] + ".lock").write_text("", encoding="utf-8")
        self.assertEqual((len(gone), os.listdir(temp)), (1, []))

    def test_only_what_we_and_git_put_there_is_removed(self):
        repo, _ = self.repo()
        temp = os.path.join(repo.dir, "temp")
        os.mkdir(temp)
        with mock.patch.object(tempfile, "tempdir", temp):
            with snapshot.private_index(repo.top) as env:
                Path(env["GIT_INDEX_FILE"] + ".lock").write_text("", encoding="utf-8")
            self.assertEqual(os.listdir(temp), [])
            with snapshot.private_index(repo.top) as env:  # gone before us: no error
                os.unlink(env["GIT_INDEX_FILE"])
                os.rmdir(os.path.dirname(env["GIT_INDEX_FILE"]))
            with self.assertRaisesRegex(ValueError, "^x$"):  # nor does that hide an error of the caller
                with snapshot.private_index(repo.top) as env:
                    os.unlink(env["GIT_INDEX_FILE"])
                    os.rmdir(os.path.dirname(env["GIT_INDEX_FILE"]))
                    raise ValueError("x")
            with self.assertRaisesRegex(Problem, "^cannot remove the temp folder: "):
                with snapshot.private_index(repo.top) as env:
                    os.mkdir(os.path.join(os.path.dirname(env["GIT_INDEX_FILE"]), "other"))
                    Path(os.path.dirname(env["GIT_INDEX_FILE"]), "other", "f").write_text("kept", encoding="utf-8")
        self.assertEqual(os.listdir(os.path.dirname(env["GIT_INDEX_FILE"])), ["other"])
        self.assertEqual(Path(os.path.dirname(env["GIT_INDEX_FILE"]), "other", "f").read_text(encoding="utf-8"), "kept")


if __name__ == "__main__":
    unittest.main()
