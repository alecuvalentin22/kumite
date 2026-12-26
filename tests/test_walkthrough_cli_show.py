"""`hunks --show ID`: the content of one hunk, by the same way as every other output."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from kumite_walkthrough import gaps, sources  # noqa: E402
from test_walkthrough_cli_check import CONTROL, EVIL, tool  # noqa: E402
from test_walkthrough_gaps import SECRET, change  # noqa: E402

TWO = "1\n2\n3\n4\n5\n6\n7\n8\n9\n10\n11\n12\n"


class ShowTests(unittest.TestCase):
    def show(self, repo, hid, *selection, **kw):
        """With the hash of a listing made now where the change can move."""
        selection = selection or ("--worktree",)
        if {"--worktree", "--staged"} & set(selection):
            selection += ("--diff-sha256", self.listed(repo, selection[0]))
        return tool("hunks", *selection, "--show=" + hid, "--repo", repo.top, **kw)

    def listed(self, repo, *selection):
        return json.loads(tool("hunks", *selection, "--json", "--repo", repo.top)[1])["diff_sha256"]

    def shown(self, repo, hid, *selection, **kw):
        """The lines printed for a hunk that is there."""
        code, out, err = self.show(repo, hid, *selection, **kw)
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("\n"))
        return out[:-1].split("\n")

    def test_only_the_asked_hunk_of_a_file_with_two(self):
        repo, _ = change(self, {"a": TWO}, {"a": TWO.replace("1\n2", "one\n2", 1).replace("12\n", "twelve\n")})
        self.assertEqual(self.shown(repo, "a#1"), ["a#1", "@@ -1,4 +1,4 @@", "-1", "+one", " 2", " 3", " 4"])
        self.assertEqual(self.shown(repo, "a#2")[-2:], ["-12", "+twelve"])
        self.assertNotIn("+one", self.shown(repo, "a#2"))
        # a separate word is taken too
        self.assertEqual(tool("hunks", "--worktree", "--show", "a#1", "--diff-sha256", self.listed(repo, "--worktree"), "--repo", repo.top)[1].split("\n")[0], "a#1")

    def test_a_secret_value_is_masked_and_counted(self):
        repo, _ = change(self, {"a": "x\n"}, {"a": "x\npassword = " + SECRET + "\n"})
        rows = self.shown(repo, "a#1")
        self.assertNotIn(SECRET, "\n".join(rows))
        self.assertEqual((rows[0], rows[-1]), ("a#1", "1 lines hold masked values"))

    def test_a_secret_file_shows_no_content(self):
        repo, _ = change(self, {}, {".env": "plain words\n"})
        rows = self.shown(repo, ".env#1")
        self.assertNotIn("plain", "\n".join(rows))
        self.assertEqual(rows[-1], "masked: +1 -0 lines (secret file name)")

    def test_a_file_in_place_of_a_folder_gives_nothing_of_the_folder(self):
        def swap(repo):
            os.unlink(os.path.join(repo.top, "d/.env"))
            os.rmdir(os.path.join(repo.top, "d"))
            repo.write("d", "file\n")
        repo, got = change(self, {"d/.env": "inside\n"}, {"d": swap})
        self.assertEqual(sorted(got.ids), ["d#1", "d/.env#1"])
        rows = self.shown(repo, "d#1")
        self.assertEqual((rows[0], rows[-1]), ("d#1", "+file"))
        self.assertNotRegex("\n".join(rows), r"\.env|inside")
        self.assertNotIn("inside", "\n".join(self.shown(repo, "d/.env#1")))

    def test_both_halves_of_a_file_that_left_the_index_only(self):
        repo, _ = change(self, {"a": "old\n"}, {"a": lambda repo: (repo.git("rm", "-q", "--cached", "a"), repo.write("a", "new\n"))})
        self.assertEqual(self.shown(repo, "a#1")[-1], "-old")
        self.assertEqual(self.shown(repo, "a#2")[-1], "+new")

    def test_no_control_character_gets_through(self):
        repo, got = change(self, {}, {"a": EVIL + "\n", EVIL: "x\n"})
        for hid in got.ids:
            self.assertNotRegex("\n".join(self.shown(repo, hid)), CONTROL)
        self.assertIn("+a?[2J?\\rb", self.shown(repo, "a#1"))

    def test_an_id_is_taken_as_it_is_and_as_it_is_printed(self):
        names = ['"q"', "tab\tname", "\u202eright", "\u00e9.py", "-x", "it's"]
        repo, got = change(self, {}, {name: "of %d\n" % n for n, name in enumerate(names)})
        for env in (None, dict(os.environ, PYTHONIOENCODING="ascii")):
            printed = tool("hunks", "--worktree", "--repo", repo.top, env=env)[1].split("\n")
            forms = [row.split(" ", 5)[5] for row in printed[printed.index("hunks: 6") + 1:-1]]
            self.assertEqual(len(forms), 6)
            for hid, form in zip(got.ids, forms):
                want = "+of %d" % names.index(hid.rsplit("#", 1)[0])
                for asked in {form} if env else {hid, form}:
                    with self.subTest(asked=asked):
                        self.assertEqual(self.shown(repo, asked)[-1], want)

    def test_a_character_the_stream_cannot_write_is_shown_as_its_number(self):
        repo, _ = change(self, {}, {"a": "\u00e9\n"})
        self.assertEqual(self.shown(repo, "a#1", env=dict(os.environ, PYTHONIOENCODING="ascii"))[-1], "+\\xe9")

    def test_an_id_that_is_not_there(self):
        repo, _ = change(self, {"a": "1\n"}, {"a": "2\n"})
        for hid in ("a#2", "a", "", '"a#1', "same#1", EVIL):
            with self.subTest(hid=hid):
                code, out, err = self.show(repo, hid)
                self.assertEqual((code, out), (2, ""))
                self.assertEqual(err, "walkthrough: no hunk with this id in the diff; give an id as hunks prints it\n")
        self.assertEqual(self.show(repo, "a#1", "--staged")[:2], (2, ""))  # an empty diff

    def test_json_with_show_is_refused(self):
        repo, _ = change(self, {"a": "1\n"}, {"a": "2\n"})
        code, out, err = self.show(repo, "a#1", "--worktree", "--json")
        self.assertEqual((code, out, err), (2, "", "walkthrough: --show prints text; leave out --json\n"))

    def test_another_change_than_the_listed_one_is_refused(self):
        repo, got = change(self, {"a": "1\n"}, {"a": "2\n"}, "range")
        moving, fixed = ("--commit", "HEAD"), ("--base", got.base, "--head", got.head)
        self.assertEqual(self.shown(repo, "a#1", *moving, "--diff-sha256", got.sha256)[-1], "+2")
        repo.write("a", "3\n")
        repo.commit()
        for selection in (moving, ("--worktree",), ("--staged",)):
            for hid in ("a#1", "none#1"):  # the hash is compared before the id is looked up
                with self.subTest(selection=selection, hid=hid):
                    done = tool("hunks", *selection, "--show=" + hid, "--diff-sha256", got.sha256, "--repo", repo.top)
                    self.assertEqual(done, (1, "", "E-STALE diff_sha256: the change is not the one this tour was written for; run hunks again\n"))
        self.assertEqual(self.shown(repo, "a#1", *fixed, "--diff-sha256", got.sha256)[-1], "+2")
        self.assertEqual(self.shown(repo, "a#1", *moving)[-1], "+3")  # optional where the user names commits

    def test_when_the_hash_is_needed_and_what_it_may_be(self):
        repo, got = change(self, {"a": "1\n"}, {"a": "2\n"})
        good = got.sha256
        for args, words in ((("--worktree", "--show=a#1"), "needs --diff-sha256; hunks without --show prints that hash"),
                            (("--staged", "--show=a#1"), "needs --diff-sha256; hunks without --show prints that hash"),
                            (("--worktree", "--diff-sha256", good), "--diff-sha256 goes with --show only"),
                            (("--worktree", "--json", "--diff-sha256", good), "--diff-sha256 goes with --show only")) + tuple(
                                (("--worktree", "--show=a#1", "--diff-sha256=" + bad), "64 lower-case hex digits")
                                for bad in ("", good[:-1], good + "0", good + "\n", "A" * 64, "\u0661" * 64)):
            with self.subTest(args=args):
                code, out, err = tool("hunks", *args, "--repo", repo.top)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(words, err)

    def test_not_compared_is_left_to_hunks_without_show(self):
        repo, _ = change(self, {"a": "1\n", "b": "1\n"}, {"a": "2\n"})
        repo.git("update-index", "--assume-unchanged", "b")
        self.assertIn("not compared: b", tool("hunks", "--worktree", "--repo", repo.top)[2])
        self.shown(repo, "a#1")  # says that standard error is empty

    def test_all_selections_and_no_other_index(self):
        repo, got = change(self, {"a": "1\n"}, {"a": "2\n"}, "range")
        repo.write("a", "3\n")
        repo.git("add", "a")
        repo.write("a", "4\n")
        other = dict(os.environ, GIT_INDEX_FILE=os.path.join(repo.dir, "no-index"))
        for selection, old, new in ((("--base", got.base, "--head", got.head), 1, 2), (("--since", got.base), 1, 2),
                                    (("--commit", got.head), 1, 2), (("--worktree",), 2, 4), (("--staged",), 2, 3)):
            with self.subTest(selection=selection):
                rows = self.shown(repo, "a#1", *selection)
                self.assertEqual(rows[-2:], ["-%d" % old, "+%d" % new])
                self.assertEqual(self.shown(repo, "a#1", *selection, env=other), rows)

    def test_the_lines_are_those_of_the_other_views(self):
        repo, _ = change(self, {"gone": "same\nbytes\n"}, {"gone": None, "x.bin": b"\0\1", "here": "same\nbytes\n"}, "staged")
        source = sources.read(repo.top, "staged", repo.git("rev-parse", "HEAD"))
        same = gaps.same_content(source)
        self.assertTrue(same)
        for h in source.hunks:
            self.assertEqual(self.shown(repo, h.id, "--staged"), [row.text for row in gaps.hunk(h, {}, same)[0]])


if __name__ == "__main__":
    unittest.main()
