import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import html
import io
import json
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import walkthrough_fixture as fixture  # noqa: E402
from kumite_walkthrough import cli, cover, describe, gaps, gitrun, render_md, sources  # noqa: E402

SECRET = "hun" + "ter2"


def change(case, before, after, source="worktree"):
    """A repo whose files `before` became `after` (None removes one; a callable gets the repo)."""
    repo = fixture.make(case)
    for name, data in dict(before, same="same\n").items():
        repo.write(name, data)
    base, head = repo.commit("one"), None
    for name, data in after.items():
        if data is None:
            (Path(repo.top) / name).unlink()
        elif callable(data):
            data(repo)
        else:
            repo.write(name, data)
    if source == "range":
        head = repo.commit("two")
    elif source == "staged":
        repo.git("add", "-A")
    return repo, sources.read(repo.top, source, base, head)


def tour_of(got, leave=(), **more):
    """A valid tour with one stop for each hunk; the ids in `leave` get none."""
    tour = dict(describe.example(), source=got.source, base=got.base, diff_sha256=got.sha256)
    if got.head:
        tour["head"] = got.head
    tour["stops"] = [dict(tour["stops"][0], id="S%d" % n, hunks=[hid])
                     for n, hid in enumerate((i for i in got.ids if i not in leave), 1)]
    return dict(tour, **more)


def check(repo, tour):
    return cover.check(repo.top, json.dumps(tour).encode())


class GapsTests(unittest.TestCase):
    def test_problems_then_not_covered_with_diff(self):
        repo, got = change(self, {"a.py": "one\n", "b.py": "old\n"},
                           {"a.py": "two\n", "b.py": "new\npassword = " + SECRET + "\n", "x.bin": b"\0\1"})
        tour = tour_of(got, ("b.py#1", "x.bin#0"))
        tour["stops"][0]["hunks"].append("no.py#1")
        rows, hidden = gaps.lines(check(repo, tour))
        self.assertEqual([(r.kind, r.text) for r in rows], [
            ("title", "Problems"),
            ("error", "E-HUNK-UNCLAIMED b.py#1: no stop claims this hunk"),
            ("error", "E-HUNK-UNCLAIMED x.bin#0: no stop claims this hunk"),
            ("error", "E-HUNK-UNKNOWN stops[0].hunks[1]: no.py#1 is not a hunk of this diff"),
            ("title", "Not covered"),
            ("hunk", "b.py#1"), ("header", "@@ -1 +1,2 @@"),
            ("diff", "-old"), ("diff", "+new"), ("diff", "+password = ***"),
            ("hunk", "x.bin#0"), ("note", "new file, mode 100644"), ("note", "no lines to show: binary (git treats this file as binary)")])
        self.assertEqual(hidden, 1)
        self.assertEqual({r.path for r in rows if r.kind in ("header", "diff")}, {"b.py"})

    def test_no_gap_gives_no_line_and_an_early_error_no_view(self):
        repo, got = change(self, {"a.py": "one\n"}, {"a.py": "two\n"})
        self.assertEqual(gaps.lines(check(repo, tour_of(got))), ([], 0))
        self.assertEqual(gaps.as_html([], str), "")
        for bad in (dict(title=""), dict(diff_sha256="0" * 64), dict(masked_paths=["b.py"])):
            with self.assertRaises(ValueError):
                gaps.lines(check(repo, tour_of(got, **bad)))

    def test_no_content_of_a_masked_or_secret_named_file(self):
        repo, got = change(self, {"conf.txt": "a\nb\n"}, {"conf.txt": "a\n" + SECRET + "\n", "id_rsa": SECRET + "\n"})
        rows, _ = gaps.lines(check(repo, tour_of(got, ("id_rsa#1", "conf.txt#1"), masked_paths=["conf.txt"],
                                                 stops=describe.example()["stops"])))
        text = [r.text for r in rows]
        self.assertNotIn(SECRET, "\n".join(text))
        self.assertFalse([r for r in rows if r.kind == "diff"])
        self.assertIn("masked: +1 -1 lines (masked_paths)", text)
        self.assertIn("masked: +1 -0 lines (secret file name)", text)
        self.assertEqual(sum(t.startswith("@@ ") for t in text), 2)

    def test_a_path_git_does_not_look_at_is_named_and_is_no_error(self):
        def blind(repo):
            repo.git("update-index", "--assume-unchanged", "b.py")
            repo.git("update-index", "--skip-worktree", "c.py")
        repo, got = change(self, {"a.py": "one\n", "b.py": "1\n", "c.py": "1\n"}, {"a.py": "two\n", "mark": blind})
        result = check(repo, tour_of(got))
        self.assertTrue(result.ready)
        self.assertEqual([r.text for r in gaps.lines(result)[0]],
                         ["Not covered"] + ["not compared: %s (marked assume-unchanged or skip-worktree)" % p for p in ("b.py", "c.py")])

    def test_hostile_names_and_lines_are_made_safe(self):
        repo, got = change(self, {}, {"a\n\x1b[2J.py": "x\x1b]0;t\x07\r\n\xe2\x80\xae\n".encode("latin-1")})
        rows, _ = gaps.lines(check(repo, tour_of(got, got.ids, stops=describe.example()["stops"])))
        for row in rows:
            self.assertNotRegex(row.text, "[\x00-\x1f\x7f\u202e]")
        self.assertEqual([r.text for r in rows if r.kind == "hunk"], ['"a\\u000a\\u001b[2J.py#1"'])
        self.assertEqual([r.text for r in rows if r.kind == "diff"], ["+x?]0;t?\\r", "+?"])

    def test_as_html_holds_unclaimed_hunks_under_not_covered(self):
        repo, got = change(self, {"a.py": "one\n", "b.py": "old\n"}, {"a.py": "two\n", "b.py": "<b>\n", "<i>.bin": b"\0"})
        rows, _ = gaps.lines(check(repo, tour_of(got, ("b.py#1", "<i>.bin#0"))))
        page = gaps.as_html(rows, lambda row: html.escape(row.text))
        under = page.split("<h2>Not covered</h2>")[1]
        for part in ("<h3>b.py#1</h3>", "-old\n", "+&lt;b&gt;\n", "<h3>&lt;i&gt;.bin#0</h3>", "no lines to show: binary"):
            self.assertIn(part, under)
        self.assertNotIn("<b>", page)
        self.assertNotIn("<i>", page)
        opened = []
        for end, tag in re.findall(r"<(/?)([a-z0-9]+)[^>]*>", page):
            if end:
                self.assertEqual(opened.pop(), tag)
            else:
                opened.append(tag)
        self.assertEqual(opened, [])
        last = gaps.as_html([r for r in rows if r.path], lambda row: "")
        self.assertTrue(last.endswith("</code></pre>\n</section>\n"))

    def test_same_content_as_the_other_side_of_a_rename(self):
        before = {"old.py": "same text\n", "id_rsa": SECRET + "\n", "gone.py": "gone\n", "kept.py": "k\n", "e.bin": b"\0\1"}
        after = {"old.py": None, "new.py": "same text\n", "id_rsa": None, "keys/id_rsa": SECRET + "\n", "gone.py": None,
                 "fresh.py": "fresh\n", "copy.py": "k\n", "e.bin": None, "f.bin": b"\0\1"}
        for source in ("range", "staged"):
            with self.subTest(source):
                repo, got = change(self, before, after, source)
                same = gaps.same_content(got)
                self.assertEqual(same, {
                    ("old.py", "deleted"): "new.py", ("new.py", "new"): "old.py", ("id_rsa", "deleted"): "keys/id_rsa",
                    ("keys/id_rsa", "new"): "id_rsa", ("e.bin", "deleted"): "f.bin", ("f.bin", "new"): "e.bin"})
                result = check(repo, tour_of(got, ("new.py#1", "keys/id_rsa#1")))
                self.assertEqual(result.coverage.unclaimed, ("keys/id_rsa#1", "new.py#1"))
                text = [r.text for r in gaps.lines(result)[0]]
                self.assertEqual(text[text.index("keys/id_rsa#1") + 1], "same content as id_rsa")
                self.assertEqual(text[text.index("new.py#1") + 1], "same content as old.py")
                self.assertNotIn(SECRET, "\n".join(text))
        self.assertEqual(gaps.same_content(change(self, before, after)[1]), {})  # untracked files have no blob id

    def test_a_moved_submodule_is_not_called_the_same_content(self):
        repo = fixture.make(self)
        repo.write("a.py", "a\n")
        link = "160000,%s," % repo.commit("one")
        repo.git("update-index", "--add", "--cacheinfo", link + "sub")
        repo.git("commit", "-q", "-m", "two")
        repo.git("update-index", "--force-remove", "sub")
        repo.git("update-index", "--add", "--cacheinfo", link + "moved")
        got = sources.read(repo.top, "staged")
        self.assertEqual([(h.id, h.file) for h in got.hunks], [("moved#1", "new"), ("sub#1", "deleted")])
        self.assertEqual(gaps.same_content(got), {})  # a commit id, and its content was not read

    def notes(self, got, tour=None, same=None):
        """{id: its notes} as every view shows them."""
        same = gaps.same_content(got) if same is None else same
        return {h.id: [r.text for r in gaps.hunk(h, tour or {}, same)[0] if r.kind == "note"] for h in got.hunks}

    @unittest.skipIf(os.name == "nt", "no execute bit and no plain links")
    def test_the_mode_and_the_state_of_a_file_are_shown(self):
        long = "".join("%d\n" % i for i in range(30))

        def run_bit(name, mode):
            return lambda repo: os.chmod(os.path.join(repo.top, name), mode)

        def edited(repo):
            repo.write("run.sh", long.replace("2\n", "two\n", 1).replace("28\n", "x\n"))
            os.chmod(os.path.join(repo.top, "run.sh"), 0o755)

        def tool(repo):
            repo.write("tool", "t\n")
            os.chmod(os.path.join(repo.top, "tool"), 0o755)

        def link(name):
            def make(repo):
                if os.path.lexists(os.path.join(repo.top, name)):
                    os.unlink(os.path.join(repo.top, name))
                os.symlink("a/b", os.path.join(repo.top, name))
            return make
        before = {"run.sh": long, "only": "o\n", "gone": "g\n", "emptied": "g\n", "swap": "s\n", "id_rsa": SECRET + "\n", "was": ""}
        after = {"1": edited, "2": run_bit("only", 0o755), "gone": None, "emptied": "", "3": link("cfg"), "4": link("swap"), "5": tool,
                 "6": run_bit("id_rsa", 0o755), "new": "n\n", "none": "", "was": None}
        for source in ("range", "staged", "worktree"):
            with self.subTest(source):
                got = change(self, before, after, source)[1]
                self.assertEqual(self.notes(got, same={}), {
                    "run.sh#1": ["mode: 100644 -> 100755 (executable)"], "run.sh#2": [],
                    "only#0": ["mode: 100644 -> 100755 (executable)", "no lines to show: mode"],
                    "id_rsa#0": ["mode: 100644 -> 100755 (executable)", "no lines to show: mode"],
                    "gone#1": ["removed file, mode 100644"], "emptied#1": [], "new#1": ["new file, mode 100644"],
                    "cfg#1": ["new file, mode 120000 (symbolic link)"], "tool#1": ["new file, mode 100755 (executable)"],
                    "swap#1": ["removed file, mode 100644"], "swap#2": ["new file, mode 120000 (symbolic link)"],
                    "none#0": ["new file, mode 100644", "no lines to show: empty"],
                    "was#0": ["removed file, mode 100644", "no lines to show: empty"]})
                self.assertEqual(self.notes(got, {"masked_paths": ["run.sh"]})["run.sh#1"],
                                 ["mode: 100644 -> 100755 (executable)", "masked: +1 -1 lines (masked_paths)"])

    def test_the_mode_of_a_nested_repository_and_a_lost_execute_bit(self):
        repo = fixture.make(self)
        repo.write("a.sh", "a\n")
        repo.git("add", "a.sh")
        repo.git("update-index", "--chmod=+x", "a.sh")
        repo.git("commit", "-q", "-m", "one")
        repo.git("update-index", "--chmod=-x", "a.sh")
        repo.git("update-index", "--add", "--cacheinfo", "160000,%s,sub" % repo.git("rev-parse", "HEAD"))
        self.assertEqual(self.notes(sources.read(repo.top, "staged")), {
            "a.sh#0": ["mode: 100755 (executable) -> 100644", "no lines to show: mode"], "sub#1": ["new file, mode 160000 (nested repository)"]})
        gitrun.run(repo.dir, ["init", "-q", os.path.join(repo.top, "inner")], repo.env)
        self.assertEqual(self.notes(sources.read(repo.top, "worktree"))["inner/#0"],
                         ["new file, mode 160000 (nested repository)", "no lines to show: other (nested repository: content not read)"])

    @unittest.skipIf(os.name == "nt", "no plain links")
    def test_a_changed_link_or_nested_repository_says_what_it_is(self):
        repo = fixture.make(self)
        repo.write("a", "a\n")
        first = repo.commit("one")
        os.symlink("old", os.path.join(repo.top, "cfg"))
        repo.git("add", "cfg")
        repo.git("update-index", "--add", "--cacheinfo", "160000,%s,sub" % first)
        repo.git("commit", "-q", "-m", "two")
        os.unlink(os.path.join(repo.top, "cfg"))
        os.symlink("new", os.path.join(repo.top, "cfg"))
        repo.git("add", "cfg")
        repo.git("update-index", "--cacheinfo", "160000,%s,sub" % repo.git("rev-parse", "HEAD"))
        self.assertEqual(self.notes(sources.read(repo.top, "staged")), {
            "cfg#1": ["mode 120000 (symbolic link)"], "sub#1": ["mode 160000 (nested repository)"]})

    @unittest.skipIf(os.name == "nt", "no plain links")
    def test_same_content_is_said_of_the_block_that_has_it(self):
        def swap(repo):
            repo.write("y", "old text\n")
            os.unlink(os.path.join(repo.top, "x"))
            os.symlink("elsewhere", os.path.join(repo.top, "x"))
        got = change(self, {"x": "old text\n"}, {"mark": swap}, "staged")[1]
        said = {hid: [n for n in notes if n.startswith("same")] for hid, notes in self.notes(got).items()}
        self.assertEqual(said, {"x#1": ["same content as y"], "x#2": [], "y#1": ["same content as x"]})

    @unittest.skipIf(os.name == "nt", "names that Windows does not take")
    def test_two_names_never_look_alike_because_of_cleaning(self):
        names = ["a?b", "a\u202eb", "a\u200eb", "a\u2066b", "a\u061cb", "a    b", "a\tb"]
        repo, got = change(self, {}, {n: "x\n" for n in names})
        self.assertEqual(len(got.ids), len(names))
        result = check(repo, tour_of(got, got.ids, stops=describe.example()["stops"]))
        rows = gaps.lines(result)[0]
        for kind, count in (("hunk", 7), ("error", 8)):  # one more error: the hunk of the example
            text = [r.text for r in rows if r.kind == kind]
            self.assertEqual((len(text), len(set(text))), (count, count), kind)
        said = io.StringIO()
        with contextlib.redirect_stderr(said), contextlib.redirect_stdout(io.StringIO()):
            tour = os.path.join(repo.dir, "tour.json")
            Path(tour).write_text(json.dumps(tour_of(got, got.ids, stops=describe.example()["stops"])))
            self.assertEqual(cli.main(["check", tour, "--repo", repo.top]), 1)
        page = render_md.render(result)
        for out in (said.getvalue(), page):
            self.assertIn("u202eb#1", out)
            self.assertNotIn("\u202e", out)


if __name__ == "__main__":
    unittest.main()
