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


if __name__ == "__main__":
    unittest.main()
