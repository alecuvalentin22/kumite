import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import diff, refs  # noqa: E402

HUNKS = diff.parse(
    b"diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -10,5 +10,2 @@\n x\n-y\n-y\n-y\n x\n"
    b"diff --git a/new.py b/new.py\nnew file mode 100644\n--- /dev/null\n+++ b/new.py\n@@ -0,0 +1,3 @@\n+a\n+a\n+a\n"
    b"diff --git a/gone.py b/gone.py\ndeleted file mode 100644\n--- a/gone.py\n+++ /dev/null\n@@ -1,2 +0,0 @@\n-a\n-a\n"
    b"diff --git a/b.py b/b.py\n--- a/b.py\n+++ b/b.py\n@@ -1,1 +1,1 @@\n-a\n+b\n"
    b"diff --git a/bare.py b/bare.py\n--- a/bare.py\n+++ b/bare.py\n@@ -1,2 +0,0 @@\n-a\n-a\n"
    b"diff --git a/kind b/kind\ndeleted file mode 100644\n--- a/kind\n+++ /dev/null\n@@ -1,2 +0,0 @@\n-a\n-a\n"
    b"diff --git a/kind b/kind\nnew file mode 120000\n--- /dev/null\n+++ b/kind\n@@ -0,0 +1 @@\n+a\n"
    b"diff --git a/pic.bin b/pic.bin\nBinary files a/pic.bin and b/pic.bin differ\n")


def tour(stops, findings=(), masked=()):
    return {"stops": [dict({"hunks": [], "finding_ids": []}, **s) for s in stops],
            "findings": list(findings), "masked_paths": list(masked)}


def focus(path, first, last, side="new"):
    return {"path": path, "side": side, "first": first, "last": last}


def codes(errors):
    return [(e.code, e.location) for e in errors]


class RefsTests(unittest.TestCase):
    def test_focus_outside_hunk_and_wrong_side(self):
        def run(*entries):
            return codes(refs.focus(tour([{"hunks": ["a.py#1", "new.py#1"], "focus": list(entries)}]), HUNKS))
        self.assertEqual(run(focus("a.py", 10, 11), focus("a.py", 11, 11), focus("a.py", 10, 10, "old"),
                             focus("a.py", 10, 14, "old")), [])
        self.assertEqual(run(focus("a.py", 10, 12)), [("E-FOCUS", "stops[0].focus[0]")])
        self.assertEqual(run(focus("a.py", 9, 9), focus("a.py", 15, 15, "old")),
                         [("E-FOCUS", "stops[0].focus[0]"), ("E-FOCUS", "stops[0].focus[1]")])
        self.assertEqual(run(focus("new.py", 1, 3), focus("new.py", 1, 1, "old")), [("E-FOCUS", "stops[0].focus[1]")])
        self.assertEqual(run(focus("b.py", 1, 1), focus("nope.py", 1, 1)),
                         [("E-FOCUS", "stops[0].focus[0]"), ("E-FOCUS", "stops[0].focus[1]")])
        self.assertEqual(run(focus("pic.bin", 1, 1)), [("E-FOCUS", "stops[0].focus[0]")])
        unknown = tour([{"hunks": ["a.py#1", "a.py#9"], "focus": [focus("a.py", 10, 11)]}])
        self.assertEqual(refs.focus(unknown, HUNKS), [])

    def test_finding_attachment_and_line(self):
        stops = [{"id": "S1", "hunks": ["a.py#1"], "finding_ids": ["F1"]}, {"id": "S2", "hunks": ["b.py#1"]}]
        def fnd(**kw):
            return dict({"id": "F1", "path": "a.py", "line": 10}, **kw)
        self.assertEqual(refs.findings(tour(stops, [fnd()]), HUNKS), [])
        elsewhere = refs.findings(tour(stops, [fnd(path="b.py", line=1)]), HUNKS)
        self.assertEqual(codes(elsewhere), [("E-FINDING", "stops[0].finding_ids[0]")])
        self.assertEqual(codes(refs.findings(tour(stops, [fnd(path="zzz.py")]), HUNKS)), [("E-FINDING", "findings[0].path")])
        self.assertEqual(codes(refs.findings(tour(stops, [fnd(), fnd(id="F2")]), HUNKS)), [("E-FINDING", "findings[1]")])
        both = [dict(stops[0], finding_ids=["F1"]), dict(stops[1], finding_ids=["F1"])]
        self.assertEqual(codes(refs.findings(tour(both, [fnd()]), HUNKS))[0], ("E-FINDING", "findings[0]"))
        late = refs.findings(tour(stops, [fnd(line=99)]), HUNKS)
        self.assertEqual(codes(late), [("E-FINDING", "stops[0].finding_ids[0]")])
        self.assertIn("line 99 is not on the new side of a hunk this stop claims", late[0].text)
        self.assertEqual(refs.findings(tour(stops, [fnd(path="a.py", line=10, id="F9")]), HUNKS)[0].location, "findings[0]")

    def test_finding_on_removed_line_needs_side_old(self):
        stops = [{"id": "S1", "hunks": ["a.py#1", "gone.py#1"], "finding_ids": ["F1"]}]
        def run(**kw):
            return refs.findings(tour(stops, [dict({"id": "F1", "path": "a.py"}, **kw)]), HUNKS)
        self.assertEqual(run(line=13, side="old"), [])
        bad = run(line=13)
        self.assertEqual(codes(bad), [("E-FINDING", "stops[0].finding_ids[0]")])
        self.assertIn('write "side": "old"', bad[0].text)
        self.assertEqual(run(line=11), [])
        self.assertEqual(codes(run(line=12)), [("E-FINDING", "stops[0].finding_ids[0]")])
        self.assertEqual(refs.findings(tour(stops, [{"id": "F1", "path": "gone.py", "line": 2}]), HUNKS), [])

    def test_file_level_finding_goes_to_first_stop_of_the_path(self):
        two = [{"id": "S1", "hunks": ["a.py#1"]}, {"id": "S2", "hunks": ["a.py#1"]}]
        def run(stop, **kw):
            stops = [dict(s, finding_ids=["F1"] if n == stop else []) for n, s in enumerate(two)]
            return codes(refs.findings(tour(stops, [dict({"id": "F1", "path": "a.py"}, **kw)]), HUNKS))
        self.assertEqual(run(0), [])
        self.assertEqual(run(1), [("E-FINDING", "stops[1].finding_ids[0]")])
        self.assertEqual(run(1, line=10), [])
        stops = [{"id": "S1", "hunks": [], "finding_ids": ["F1", "F2"]}]
        self.assertEqual(refs.findings(tour(stops, [{"id": "F1", "text": "t"}, {"id": "F2", "text": "t"}]), HUNKS), [])

    def test_masked_path_must_be_changed(self):
        self.assertEqual(refs.masked(tour([], masked=["a.py", "pic.bin"]), HUNKS), [])
        bad = refs.masked(tour([], masked=["a.py", "conf/secret.yml", '"x\n']), HUNKS)
        self.assertEqual(codes(bad), [("E-MASK", "masked_paths[1]"), ("E-MASK", "masked_paths[2]")])
        self.assertTrue(bad[0].text.startswith("conf/secret.yml is not a changed path; fix masked_paths"))
        self.assertEqual(len(bad[1].text.splitlines()), 1)

    def test_the_side_of_an_emptied_file_is_not_the_side_of_a_deleted_one(self):
        """bare.py is emptied and still there, gone.py is deleted: the hunks differ in their file mark only."""
        def run(path, hid, **kw):
            stops = [{"id": "S1", "hunks": hid, "finding_ids": ["F1"]}]
            return refs.findings(tour(stops, [dict({"id": "F1", "path": path}, **kw)]), HUNKS)
        self.assertEqual(run("gone.py", ["gone.py#1"], line=1), [])
        (bad,) = run("bare.py", ["bare.py#1"], line=1)
        self.assertEqual((bad.code, bad.location), ("E-FINDING", "stops[0].finding_ids[0]"))
        self.assertIn('line 1 is not on the new side', bad.text)
        self.assertEqual(run("bare.py", ["bare.py#1"], line=1, side="old"), [])
        self.assertEqual(run("bare.py", ["bare.py#1"]), [])
        # a file that became a link has a removal and an addition: its new side exists
        self.assertEqual(run("kind", ["kind#1", "kind#2"], line=1), [])
        self.assertEqual(len(run("kind", ["kind#1", "kind#2"], line=2)), 1)
        self.assertEqual(run("kind", ["kind#1", "kind#2"], line=2, side="old"), [])
        self.assertEqual(len(run("kind", ["kind#1"], line=1)), 1)  # the stop claims the removal only
        # a binary file has no lines on any side
        self.assertEqual(len(run("pic.bin", ["pic.bin#0"], line=1)), 1)
        self.assertEqual(run("pic.bin", ["pic.bin#0"]), [])

    def test_a_repeated_finding_id_is_one_attachment(self):
        def run(*ids, **kw):
            stops = [{"id": "S%d" % (n + 1), "hunks": ["a.py#1"], "finding_ids": f} for n, f in enumerate(ids)]
            return refs.findings(tour(stops, [dict({"id": "F1", "path": "a.py", "line": 10}, **kw)]), HUNKS)
        self.assertEqual(run(["F1", "F1"]), [])
        self.assertEqual(codes(run(["F1", "F1"], line=99)), [("E-FINDING", "stops[0].finding_ids[0]")])
        (two,) = run(["F1", "F1"], ["F1"])
        self.assertEqual(two.text, "F1 is attached to 2 stops; it needs exactly one")
        (none,) = run([])
        self.assertEqual(none.text, "F1 is attached to 0 stops; it needs exactly one")

    def test_an_open_important_finding_is_no_error(self):
        stops = [{"id": "S1", "hunks": ["a.py#1"], "finding_ids": ["F1"]}]
        for level in ("blocker", "important", "nit"):
            f = {"id": "F1", "path": "a.py", "line": 10, "level": level, "state": "open", "text": "t"}
            self.assertEqual(refs.findings(tour(stops, [f]), HUNKS), [])

    def test_a_reversed_range_is_inside_nothing(self):
        self.assertTrue(refs.inside(HUNKS[0], "new", 10, 11))
        self.assertFalse(refs.inside(HUNKS[0], "new", 11, 10))

    def test_every_odd_name_stays_on_one_line(self):
        for odd in ("\x85", "\u2028", "\n", "\x1b"):
            name = "a" + odd + "b.py"
            t = tour([{"id": "S1", "hunks": ["a.py#1"], "focus": [focus(name, 1, 1)], "finding_ids": ["F1"]}],
                     [{"id": "F1", "path": name}], [name])
            for errors in (refs.focus(t, HUNKS), refs.findings(t, HUNKS), refs.masked(t, HUNKS)):
                self.assertEqual(len(errors), 1)
                self.assertEqual(len(errors[0].text.splitlines()), 1, errors)
                self.assertIn('"a\\u%04xb.py"' % ord(odd), errors[0].text)


if __name__ == "__main__":
    unittest.main()
