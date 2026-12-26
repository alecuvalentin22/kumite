import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import hashlib
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import walkthrough_fixture as fixture  # noqa: E402
from kumite_walkthrough import Problem, gitrun, sources, untracked  # noqa: E402

LOCKED = os.name != "nt" and os.geteuid() != 0  # a mode of 0 keeps this user out


def sha(data):
    return hashlib.sha256(data).hexdigest().encode()


class SourcesTests(unittest.TestCase):
    def repo(self, **files):
        repo = fixture.make(self)
        repo.write("a.txt", "one\n")
        for name, data in files.items():
            repo.write(name, data)
        repo.first = repo.commit("one")
        return repo

    def fails(self, repo, message, source="worktree", **kw):
        with self.assertRaises(Problem) as ctx:
            sources.read(repo.top, source, **kw)
        self.assertEqual(str(ctx.exception), message)

    def around(self, act):
        """Call act(args, before) before and after every git call of the code under test."""
        real = gitrun._call

        def call(folder, args, env, stdin):
            act(args, True)
            out = real(folder, args, env, stdin)
            act(args, False)
            return out
        patch = mock.patch.object(gitrun, "_call", call)
        patch.start()
        self.addCleanup(patch.stop)

    def outside(self, repo, *args):
        """A git call of another process: past the wrapper of around()."""
        gitrun.subprocess.run(["git"] + list(args), cwd=repo.top, env=repo.env, check=True, stdout=gitrun.subprocess.DEVNULL)

    def test_range_is_whole_and_fixed(self):
        repo = self.repo(gone="x\n", same="s\n")
        os.unlink(os.path.join(repo.top, "gone"))
        repo.write("a.txt", "two\n")
        tip = repo.commit("two")
        repo.write("a.txt", "three\n")
        got = sources.read(repo.top, "range", repo.first, tip)
        self.assertEqual(got[:3], ("range", repo.first, tip))
        self.assertEqual((got.ids, got.not_compared), (("a.txt#1", "gone#1"), ()))
        self.assertEqual(got.files, {"a.txt", "gone", "same"})
        self.assertEqual(got.sha256.encode(), sha(got.text))
        self.assertEqual(got.hunks[0].lines, (b"-one", b"+two"))
        hash(got)  # nothing in it can be changed
        for bad in ("HEAD", "0" * 40, repo.git("rev-parse", "HEAD^{tree}")):
            self.fails(repo, "not a commit of this repository: " + bad, "range", base=repo.first, head=bad)

    def test_staged_is_index_against_head(self):
        repo = self.repo(b="b\n", gone="g\n")
        repo.git("rm", "-q", "gone")
        repo.write("a.txt", "two\n")
        repo.write("new", "n\n")
        repo.git("add", "a.txt", "new")
        repo.write("b", "not staged\n")
        repo.write("a.txt", "three\n")
        repo.write("loose", "l\n")
        with mock.patch.dict(os.environ, {"GIT_INDEX_FILE": os.path.join(repo.dir, "none")}):
            got = sources.read(repo.top, "staged")
        self.assertEqual((got.base, got.head, got.ids), (repo.first, None, ("a.txt#1", "gone#1", "new#1")))
        self.assertIn(b"+two\n", got.text)
        self.assertEqual(got.files, {"a.txt", "b", "gone", "new"})

    def test_worktree_includes_untracked_not_ignored(self):
        repo = self.repo(**{".gitignore": "*.log\n"})
        repo.write("kit/z.txt", "1\n2\n")
        repo.write("nul", b"\0")
        repo.write("x.log", "no\n")
        os.unlink(os.path.join(repo.top, "a.txt"))
        gitrun.run(repo.dir, ["init", "-q", os.path.join(repo.top, "inner")], repo.env)
        got = sources.read(gitrun.top(os.path.join(repo.top, "kit")), "worktree")
        self.assertEqual(got.ids, ("a.txt#1", "inner/#0", "kit/z.txt#1", "nul#0"))
        self.assertEqual(got.files, {".gitignore", "a.txt", "kit/z.txt", "nul"})

    def test_names_round_trip(self):
        names = ['t\tq"b\\s', "bell\x07\x08\x0b\x0c\r", "sp ace"]
        repo = self.repo()
        try:
            for name in names:
                repo.write(name, "x\n")
        except OSError:
            self.skipTest("the file system refuses the name")
        loose = sources.read(repo.top, "worktree")
        repo.git("add", "-A")
        for got in (loose, sources.read(repo.top, "staged")):
            self.assertEqual({h.path for h in got.hunks}, set(names))
            self.assertLessEqual(set(names), got.files)

    def test_binary_pin_is_of_the_right_bytes(self):
        repo = self.repo(b=b"\0one")
        repo.write("b", b"\0staged")
        repo.git("add", "b")
        repo.write("b", b"\0disk")
        for source, data in (("staged", b"\0staged"), ("worktree", b"\0disk")):
            self.assertIn(b"kumite-content-sha256 " + sha(data) + b"\n", sources.read(repo.top, source).text)
        # git compares the staged bytes for such a file, so they are the ones to pin
        repo.git("update-index", "--assume-unchanged", "b")
        self.assertIn(sha(b"\0staged"), sources.read(repo.top, "worktree").text)

    def test_empty_diff(self):
        repo = self.repo()
        for source in ("worktree", "staged"):
            got = sources.read(repo.top, source)
            self.assertEqual((got.text, got.hunks, got.sha256.encode()), (b"", (), sha(b"")))

    def test_index_bytes_unchanged_after_stat_only_change(self):
        repo = self.repo()
        index = Path(repo.top, ".git", "index")
        os.utime(os.path.join(repo.top, "a.txt"), (1, 1))
        before = index.read_bytes()
        for source in ("worktree", "staged"):
            self.assertEqual(sources.read(repo.top, source).ids, ())
        self.assertEqual(index.read_bytes(), before)

    def test_staging_toggled_between_diff_and_listing_keeps_the_file(self):
        repo, seen = self.repo(), []
        repo.write("x.py", "x\n")

        def act(args, before):
            if "--others" in args:
                seen.append(before)
                self.outside(repo, *(["add", "x.py"] if before else ["rm", "-q", "--cached", "x.py"]))
        self.around(act)
        self.assertEqual(sources.read(repo.top, "worktree").ids, ("x.py#1",))
        self.assertEqual(seen, [True, False] * 2)

    def test_change_between_reads_raises(self):
        for source in ("worktree", "staged"):
            repo, listed = self.repo(), []

            def act(args, before):
                if "-v" in args and before:
                    listed.append(1)
                    if len(listed) == 2:
                        repo.write("a.txt", "two\n")
                        self.outside(repo, "add", "a.txt")
            with self.subTest(source):
                self.around(act)
                self.fails(repo, untracked.CHANGED, source)

    def test_commit_between_head_read_and_diff_raises(self):
        for source in ("worktree", "staged"):
            repo, done = self.repo(), []
            repo.write("a.txt", "two\n")
            repo.git("add", "a.txt")

            def act(args, before):
                if "-v" in args and not done:
                    done.append(1)
                    self.outside(repo, "commit", "-q", "-m", "two")
            with self.subTest(source):
                self.around(act)
                self.fails(repo, untracked.CHANGED, source)

    def test_a_base_that_is_not_head_now_is_refused(self):
        repo = self.repo()
        self.assertEqual(sources.read(repo.top, "staged", repo.first).base, repo.first)
        repo.write("a.txt", "two\n")
        repo.commit("two")
        self.fails(repo, untracked.CHANGED, "staged", base=repo.first)

    def test_repo_without_commit_is_refused(self):
        repo = fixture.make(self)
        for source in ("worktree", "staged"):
            self.fails(repo, "no commit yet: worktree and staged need HEAD", source)

    def test_a_head_that_cannot_be_read_is_not_no_commit(self):
        repo = self.repo()
        ref = Path(repo.top, ".git", "refs", "heads", "main")
        for text in ("garbage\n", "0" * 39 + "1\n"):
            ref.write_text(text)
            with self.assertRaisesRegex(Problem, "^git failed: "):
                sources.head_commit(repo.top)
        if LOCKED:
            ref.write_text(repo.first + "\n")
            ref.parent.chmod(0)
            self.addCleanup(ref.parent.chmod, 0o755)
            with self.assertRaisesRegex(Problem, "^git failed: "):
                sources.head_commit(repo.top)

    def test_conflict_has_its_own_message(self):
        repo = self.repo()
        repo.git("checkout", "-q", "-b", "side")
        repo.write("a.txt", "side\n")
        repo.commit("side")
        repo.git("checkout", "-q", "main")
        repo.write("a.txt", "main\n")
        repo.commit("main")
        with self.assertRaises(Problem):
            repo.git("merge", "side")
        for source in ("worktree", "staged"):
            self.fails(repo, "unmerged paths: resolve the conflict first", source)

    def test_files_git_does_not_look_at_are_named(self):
        repo = self.repo(assumed="1\n", skipped="1\n", sparse="1\n", removed="1\n")
        repo.git("update-index", "--assume-unchanged", "assumed", "removed")
        repo.git("update-index", "--skip-worktree", "skipped", "sparse")
        for name in ("assumed", "skipped"):
            repo.write(name, "2\n")
        for name in ("sparse", "removed"):
            os.unlink(os.path.join(repo.top, name))
        got = sources.read(repo.top, "worktree")
        self.assertEqual((got.ids, got.not_compared), ((), ("assumed", "removed", "skipped")))
        self.assertEqual(sources.read(repo.top, "staged").not_compared, ())

    def test_sparse_index(self):
        repo = self.repo(**{"in/a": "1\n", "out/deep/b": "1\n"})
        try:
            repo.git("sparse-checkout", "set", "--cone", "--sparse-index", "in")
        except Problem:
            self.skipTest("this git has no sparse index")
        repo.write("in/a", "2\n")
        got = sources.read(repo.top, "worktree")  # git gives a hint here; that is no failure
        self.assertEqual((got.ids, got.not_compared), (("in/a#1",), ()))
        self.assertIn("out/deep/b", got.files)

    @unittest.skipUnless(LOCKED, "needs a user that a mode of 0 keeps out")
    def test_a_folder_that_cannot_be_opened_is_a_failure(self):
        repo = self.repo(**{"d/x": "x\n"})
        for name, message in (("d", "cannot read d/x: Permission denied"),
                              ("u", "git failed: warning: could not open directory 'u/': Permission denied")):
            repo.write(name + "/y", "y\n")
            folder = os.path.join(repo.top, name)
            os.chmod(folder, 0)
            try:
                self.fails(repo, message)
            finally:
                os.chmod(folder, 0o755)

    @unittest.skipIf(os.name == "nt", "links")
    def test_a_folder_replaced_by_a_link_reads_as_git_reads_it(self):
        repo = self.repo(**{"d/x": "x\n"})
        os.unlink(os.path.join(repo.top, "d", "x"))
        os.rmdir(os.path.join(repo.top, "d"))
        os.symlink("d", os.path.join(repo.top, "d"))
        self.assertEqual(sources.read(repo.top, "worktree").ids, ("d/x#1", "d#1"))
        os.symlink("a.txt", os.path.join(repo.top, ".gitattributes"))
        self.assertEqual(sources.read(repo.top, "worktree").ids, ("d/x#1", ".gitattributes#1", "d#1"))

    def test_a_clean_filter_that_fails_is_refused_and_one_that_chats_is_not(self):
        repo = self.repo(**{".gitattributes": "a.txt filter=f\n"})
        repo.write("a.txt", "two\n")
        want = sources.read(repo.top, "worktree")
        repo.git("config", "filter.f.clean", "echo reading >&2; cat")
        self.assertEqual(sources.read(repo.top, "worktree"), want)
        for failing in ("false", "printf 'no line end' >&2; exit 1"):
            repo.git("config", "filter.f.clean", failing)
            with self.subTest(failing), self.assertRaises(Problem) as ctx:
                sources.read(repo.top, "worktree")
            self.assertIn("error: external filter ", str(ctx.exception))

    def test_a_clean_filter_runs_for_the_work_tree_only_and_hides_no_false_change(self):
        # Wrong version: filters switched off, so a file that is the same behind its filter shows as changed.
        repo = self.repo(**{".gitattributes": "a.txt filter=f\n", "b": "b\n"})
        with open(os.path.join(repo.top, "a.txt"), "rb") as fh:
            stored = fh.read()
        repo.git("config", "filter.f.clean", "echo ran >>.git/ran; tr A-Z a-z")
        repo.write("a.txt", stored.upper())
        repo.write("b", "c\n")
        ran = os.path.join(repo.top, ".git", "ran")
        self.assertEqual(sources.read(repo.top, "staged").ids, ())
        self.assertFalse(os.path.exists(ran))
        self.assertEqual(sources.read(repo.top, "worktree").ids, ("b#1",))
        self.assertTrue(os.path.exists(ran))

    def test_a_pattern_that_git_ignores_in_an_attributes_file_refuses_nothing(self):
        repo = self.repo(**{".gitattributes": "!a.txt text\n"})
        repo.write("a.txt", "two\n")
        self.assertEqual(sources.read(repo.top, "worktree").ids, ("a.txt#1",))

    def test_a_repository_with_line_end_settings_gives_no_complaint_and_the_same_bytes(self):
        repo = self.repo(crlf="1\n2\n")
        repo.write("a.txt", "two\n")
        repo.write("crlf", b"1\r\n3\r\n")
        for eol in ("true", "input"):
            repo.git("config", "core.autocrlf", eol)
            texts = set()
            for safe in ("false", "warn", "true"):
                repo.git("config", "core.safecrlf", safe)
                texts.add(sources.read(repo.top, "worktree").text)
            self.assertEqual(len(texts), 1)
            self.assertIn(b"-2\n+3\n", texts.pop())

    def test_a_new_time_with_no_edit_is_no_change_with_auto_refresh_off(self):
        repo = self.repo(b="b\n")
        repo.write("b", "c\n")
        repo.git("config", "diff.autoRefreshIndex", "false")
        os.utime(os.path.join(repo.top, "a.txt"), (1, 1))
        self.assertEqual(sources.read(repo.top, "worktree").ids, ("b#1",))


if __name__ == "__main__":
    unittest.main()
