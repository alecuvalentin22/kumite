import hashlib
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import walkthrough_fixture as fixture  # noqa: E402
from kumite_walkthrough import Problem, diff, gitrun  # noqa: E402

ID = re.compile(r"^([0-9a-f]{40}|[0-9a-f]{64})$")
LINES = "".join("line %d\n" % i for i in range(1, 31))


def two_commits(case, fmt=None):
    repo = fixture.make(case, fmt)
    repo.write("a.py", LINES)
    base = repo.commit("one")
    repo.write("a.py", LINES.replace("line 2\n", "two\n"))
    return repo, base, repo.commit("two")


def summary(repo, base, head):
    text = gitrun.range_text(repo.top, base, head)
    return diff.digest(text), [h.id for h in diff.parse(text)]


class GitRunTests(unittest.TestCase):
    def test_names_resolve_once_to_full_ids(self):
        repo, base, head = two_commits(self)
        repo.git("branch", "feature")
        first = gitrun.resolve(repo.top, "feature")
        self.assertEqual(first, head)
        self.assertRegex(first, ID)
        before = summary(repo, base, first)
        repo.write("a.py", "moved\n")
        repo.git("branch", "-f", "feature", repo.commit("three"))
        self.assertNotEqual(gitrun.resolve(repo.top, "feature"), first)
        self.assertEqual(summary(repo, base, first), before)
        self.assertTrue(gitrun.is_commit(repo.top, first))
        repo.git("tag", "-a", "-m", "t", "v1", first)
        self.assertFalse(gitrun.is_commit(repo.top, repo.git("rev-parse", "v1")))
        with self.assertRaises(Problem) as ctx:
            gitrun.resolve(repo.top, "nope")
        self.assertTrue(str(ctx.exception).startswith("git failed: "))

    def test_sha256_repo_ids_are_accepted(self):
        try:
            repo, base, head = two_commits(self, "sha256")
        except Problem:
            self.skipTest("this git cannot init --object-format=sha256")
        self.assertEqual((len(base), len(head)), (64, 64))
        self.assertEqual(summary(repo, base, head)[1], ["a.py#1"])

    def test_top_folder_from_a_subfolder(self):
        repo = fixture.make(self)
        repo.write("sub/x.txt", "x\n")
        self.assertEqual(gitrun.top(os.path.join(repo.top, "sub")), repo.top)
        with tempfile.TemporaryDirectory() as plain:
            with self.assertRaises(Problem) as ctx:
                gitrun.top(plain)
        self.assertTrue(str(ctx.exception).startswith("not a git work tree: "))

    def test_git_location_variables_do_not_move_the_read(self):
        repo, base, head = two_commits(self)
        other, _, _ = two_commits(self)
        empty = os.path.join(other.dir, "empty-index")
        Path(empty).write_bytes(b"")
        want = summary(repo, base, head)
        with mock.patch.dict(os.environ, {"GIT_DIR": os.path.join(other.top, ".git"),
                                          "GIT_WORK_TREE": other.top, "GIT_INDEX_FILE": empty}):
            self.assertEqual(summary(repo, base, head), want)

    def test_hostile_repo_config_gives_same_hash(self):
        repo, base, head = two_commits(self)
        want = summary(repo, base, head)
        order = os.path.join(repo.dir, "order")
        Path(order).write_text("z*\n")
        for key, value in (("diff.algorithm", "patience"), ("diff.context", "9"), ("diff.noprefix", "true"),
                           ("diff.mnemonicPrefix", "true"), ("diff.renames", "copies"), ("diff.orderFile", order),
                           ("diff.external", "false"), ("diff.interHunkContext", "5"),
                           ("diff.suppressBlankEmpty", "true"), ("diff.ignoreSubmodules", "all"),
                           ("core.bigFileThreshold", "1"), ("diff.up.textconv", "false"),
                           ("diff.fn.xfuncname", "^line (.*)$")):
            repo.git("config", key, value)
        repo.write(".git/info/attributes", "*.py diff=up\n*.txt diff=fn\n")
        self.assertEqual(summary(repo, base, head), want)

    def test_small_big_file_threshold_keeps_text_hunks(self):
        repo = fixture.make(self)
        for name in "abc":
            repo.write(name + ".txt", LINES)
        base = repo.commit("one")
        repo.git("config", "core.bigFileThreshold", "1")
        for name in "abc":
            repo.write(name + ".txt", LINES.replace("line 2\n", "x\n").replace("line 20\n", "y\n"))
        text = gitrun.range_text(repo.top, base, repo.commit("two"))
        hunks = diff.parse(text)
        self.assertEqual([(h.kind, h.id) for h in hunks][:2], [("text", "a.txt#1"), ("text", "a.txt#2")])
        self.assertEqual(len(hunks), 6)
        self.assertNotIn(b"Binary files ", text)

    def test_binary_block_holds_the_content_hash_line(self):
        repo = fixture.make(self)
        repo.write("b.bin", b"\0one")
        repo.write("gone.bin", b"\0gone")
        base = repo.commit("one")
        repo.write("b.bin", b"\0two")
        os.remove(os.path.join(repo.top, "gone.bin"))
        head = repo.commit("two")
        text = gitrun.range_text(repo.top, base, head)
        pin = b"kumite-content-sha256 " + hashlib.sha256(b"\0two").hexdigest().encode() + b"\n"
        blocks = {b.split(b"\n")[0]: b for b in text.split(b"diff --git ")[1:]}
        self.assertTrue(blocks[b"a/b.bin b/b.bin"].endswith(b"differ\n" + pin))
        self.assertTrue(blocks[b"a/gone.bin b/gone.bin"].endswith(b"differ\nkumite-content-sha256 -\n"))
        repo.write("b.bin", b"\0three")
        other = gitrun.range_text(repo.top, base, repo.commit("three"))
        self.assertNotEqual(diff.digest(text), diff.digest(other))

    def test_same_commit_gives_no_hunks(self):
        repo, base, head = two_commits(self)
        text = gitrun.range_text(repo.top, head, head)
        self.assertEqual((diff.parse(text), diff.digest(text)), ([], hashlib.sha256(b"").hexdigest()))

    def test_fixture_ignores_user_git_files(self):
        _, base, head = two_commits(self)
        want = summary(*two_commits(self))
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, True)
        os.makedirs(os.path.join(home, "git"))
        for name, text in ((".gitconfig", "[diff]\n\tnoprefix = true\n[init]\n\tdefaultBranch = trunk\n"),
                           ("git/ignore", "*.py\n"), ("git/attributes", "* -diff\n")):
            Path(home, name).write_text(text)
        with mock.patch.dict(os.environ, {"HOME": home, "XDG_CONFIG_HOME": home, "GIT_DEFAULT_HASH": "sha256"}):
            repo, b2, h2 = two_commits(self)
            self.assertRegex(b2, ID)
            self.assertEqual((len(b2), len(h2)), (40, 40))
            self.assertEqual(summary(repo, b2, h2), want)
            self.assertEqual(want[1], ["a.py#1"])


if __name__ == "__main__":
    unittest.main()
