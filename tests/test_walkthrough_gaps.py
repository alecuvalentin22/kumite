import html
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import walkthrough_fixture as fixture  # noqa: E402
from kumite_walkthrough import cover, describe, gaps, sources  # noqa: E402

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
            ("hunk", "x.bin#0"), ("note", "no lines to show: binary (git treats this file as binary)")])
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
        self.assertEqual([r.text for r in rows if r.kind == "hunk"], ['"a\\n\\u001b[2J.py#1"'])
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
                self.assertEqual(same, {"old.py": "new.py", "new.py": "old.py", "id_rsa": "keys/id_rsa",
                                        "keys/id_rsa": "id_rsa", "e.bin": "f.bin", "f.bin": "e.bin"})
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


if __name__ == "__main__":
    unittest.main()
