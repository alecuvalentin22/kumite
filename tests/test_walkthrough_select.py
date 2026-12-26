import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import walkthrough_fixture as fixture  # noqa: E402
from kumite_walkthrough import Problem, gitrun, select, sources  # noqa: E402


class SelectTests(unittest.TestCase):
    def setUp(self):
        """main: root, late, merge of side; side: root, work."""
        self.repo = repo = fixture.make(self)
        self.top = repo.top
        repo.write("a", "1\n")
        self.root = repo.commit("root\n\nparent of all")
        repo.git("checkout", "-q", "-b", "side")
        repo.write("work", "w\n")
        self.side = repo.commit("work")
        repo.git("checkout", "-q", "main")
        repo.write("late", "l\n")
        self.late = repo.commit("late")

    def fails(self, message, call, *args, **kw):
        with self.assertRaises(Problem) as ctx:
            call(*args, **kw)
        self.assertEqual(str(ctx.exception), message)

    def ids(self, **kw):
        return sources.read(self.top, *select.choose(self.top, **kw)).ids

    def test_base_and_head_are_taken_as_given_and_resolved_once(self):
        self.repo.git("tag", "-a", "-m", "t", "v1", "side")
        with mock.patch.object(gitrun, "resolve", side_effect=gitrun.resolve) as seen:
            got = select.choose(self.top, base="main", head="v1")
        self.assertEqual(got, ("range", self.late, self.side))
        self.assertEqual([c[0][1] for c in seen.call_args_list], ["main", "v1"])
        self.assertEqual(self.ids(base="main", head="v1"), ("late#1", "work#1"))

    def test_since_uses_merge_base(self):
        self.assertEqual(select.choose(self.top, since="main", head="side"), ("range", self.root, self.side))
        self.assertEqual(self.ids(since="main", head="side"), ("work#1",))
        self.assertEqual(select.choose(self.top, since="side"), ("range", self.root, self.late))

    def test_no_merge_base_is_an_answer_and_a_failure_is_not(self):
        lone = self.repo.git("commit-tree", "-m", "lone", self.root + "^{tree}")
        self.fails("no merge base for main and " + lone, select.choose, self.top, since="main", head=lone)
        os.unlink(os.path.join(self.top, ".git", "objects", self.root[:2], self.root[2:]))
        with self.assertRaisesRegex(Problem, "^git failed: "):
            select.choose(self.top, since="main", head="side")

    def test_commit_uses_first_parent_and_refuses_root(self):
        self.repo.git("merge", "-q", "--no-ff", "-m", "merge", "side")
        tip = self.repo.git("rev-parse", "HEAD")
        self.assertEqual(select.choose(self.top, commit="HEAD"), ("range", self.late, tip))
        self.assertEqual(self.ids(commit="HEAD"), ("work#1",))
        self.fails("commit %s has no parent; a root commit cannot be toured" % self.root,
                   select.choose, self.top, commit=self.root)

    def test_the_edge_of_a_shallow_clone_is_no_root(self):
        clone = os.path.join(self.repo.dir, "clone")
        url = Path(self.top).as_uri()
        gitrun.run(self.repo.dir, ["clone", "-q", "--depth=1", url, clone], dict(self.repo.env, GIT_ALLOW_PROTOCOL="file"))
        self.fails("the parent of commit HEAD is not in this repository (a shallow clone?)",
                   select.choose, clone, commit="HEAD")

    def test_worktree_and_staged(self):
        self.repo.write("new", "n\n")
        self.assertEqual(select.choose(self.top, worktree=True), ("worktree", self.late, None))
        self.assertEqual((self.ids(worktree=True), self.ids(staged=True)), (("new#1",), ()))

    def test_flags_that_do_not_go_together(self):
        one = "give exactly one of --base with --head, --since, --commit, --worktree or --staged"
        for kw, message in (({}, one), ({"head": "main"}, one), ({"since": "main", "staged": True}, one),
                            ({"base": "main"}, "--base needs --head"),
                            ({"commit": "main", "head": "main"}, "--head goes with --base or --since only"),
                            ({"base": "", "head": "main"}, "git failed: fatal: Needed a single revision (\"\")"),
                            ({"commit": "nope"}, "git failed: fatal: Needed a single revision (nope)")):
            with self.subTest(kw):
                self.fails(message, select.choose, self.top, **kw)

    def test_default_path(self):
        base, head = "a" * 40, "b" * 40
        folder = os.path.join(self.top, ".git", "kumite")
        for args, name in ((("range", base, head), "range-" + "a" * 12 + "-" + "b" * 12),
                           (("worktree", base), "worktree-" + "a" * 12), (("staged", base), "staged-" + "a" * 12)):
            self.assertEqual(select.tour_path(self.top, *args), os.path.join(folder, "tour-%s.json" % name))
        linked = os.path.join(self.repo.dir, "linked")
        self.repo.git("worktree", "add", "-q", "--detach", linked)
        own = select.tour_path(linked, "staged", base)
        self.assertEqual(Path(own).parent.parent, Path(self.top, ".git", "worktrees", "linked"))
        self.repo.write(".git/kumite/tour-x.json", "{}")
        self.assertEqual(self.ids(worktree=True), ())

    def test_lookup(self):
        folder = os.path.join(self.top, ".git", "kumite")
        none = "no tour file at " + os.path.join(folder, "tour-*.json")
        self.fails(none, select.find_tour, self.top)
        self.repo.write(".git/kumite/notes.json", "{}")
        self.fails(none, select.find_tour, self.top)
        self.repo.write(".git/kumite/tour-a.json", "{}")
        self.assertEqual(select.find_tour(self.top), os.path.join(folder, "tour-a.json"))
        self.repo.write(".git/kumite/tour-b.json", "{}")
        self.fails("2 tour files in %s; give FILE" % folder, select.find_tour, self.top)

    def test_a_folder_that_cannot_be_listed_is_an_error(self):
        folder = Path(self.top, ".git", "kumite")
        folder.write_text("a file")
        self.fails("cannot read %s: Not a directory" % folder, select.find_tour, self.top)
        folder.unlink()
        if os.name == "nt" or os.geteuid() == 0:
            return
        folder.mkdir(0)
        self.addCleanup(folder.chmod, 0o700)
        self.fails("cannot read %s: Permission denied" % folder, select.find_tour, self.top)


if __name__ == "__main__":
    unittest.main()
