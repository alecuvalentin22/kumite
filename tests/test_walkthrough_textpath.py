import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import diff, textpath  # noqa: E402

KNOWN = ["a.py", "src/Makefile", "gone.py", "README.md", "Makefile.bak", "kit/skills/walk.md", "kit/x.py"]


def hunks_of(*paths):
    """A diff in which each path has one hunk, lines 1-5 on both sides; gone.py is deleted, lines 4-6;
    bare.py is emptied, lines 4-6."""
    text = b""
    for p in paths:
        head = b"deleted file mode 100644\n--- a/%s\n+++ /dev/null\n@@ -4,3 +0,0 @@\n-x\n-x\n-x\n" if p == "gone.py" else \
            b"--- a/%s\n+++ b/%s\n@@ -4,3 +0,0 @@\n-x\n-x\n-x\n" if p == "bare.py" else \
            b"--- a/%s\n+++ b/%s\n@@ -1,5 +1,5 @@\n" + b"-x\n" * 5 + b"+y\n" * 5
        text += (b"diff --git a/%s b/%s\n" + head).replace(b"%s", p.encode())
    return diff.parse(text)


def problems(text, known=KNOWN, changed=("a.py", "src/Makefile", "gone.py")):
    return textpath.Tree(known, hunks_of(*changed)).problems(text)


def only(case, text, name, **kw):
    got = problems(text, **kw)
    case.assertEqual(len(got), 1, got)
    case.assertTrue(got[0].startswith(name + " is not a file of this diff"), got[0])


class TextPathTests(unittest.TestCase):
    def test_unchanged_and_missing_files(self):
        only(self, "see README.md", "README.md")
        only(self, "see src/nope.py now", "src/nope.py")
        only(self, "see `nope.py` now", "nope.py")
        self.assertEqual(problems("see a.py and `a.py`, (src/Makefile)."), [])

    def test_names_without_extension(self):
        only(self, "the src/Makefile", "src/Makefile", known=["src/x.py"], changed=("a.py",))
        only(self, "the `Makefile`", "Makefile", known=["src/x.py"], changed=("a.py",))
        only(self, "the kit/nope here", "kit/nope")
        only(self, "the `walk.md` file", "walk.md")
        only(self, "the `Makefile.bak` file", "Makefile.bak")
        only(self, "the `Makefile` of src", "Makefile")  # a backticked last segment of a changed file is not that path
        self.assertEqual(problems("the src/Makefile and kit/skills and kit/skills/"), [])

    def test_line_and_range_forms(self):
        for text in ("a.py:999", "a.py:3-999", "a.py:0-2"):
            self.assertEqual(len(problems(text)), 1, text)
        self.assertEqual(problems("a.py:3 and a.py:3-4 and a.py:1-5"), [])
        self.assertEqual(problems("gone.py:4-6 only"), [])
        self.assertEqual(len(problems("gone.py:1")), 1)

    def test_line_part_after_a_closing_backtick(self):
        self.assertEqual(problems("see `a.py`:999"), ["a.py:999 is outside the changed lines"])
        self.assertEqual(problems("see `a.py`:3"), [])
        self.assertEqual(problems("see `a.py`:3-9"), ["a.py:3-9 is outside the changed lines"])
        self.assertEqual(len(problems("see `a.py` :999")), 0)

    def test_colon_digits_alone_is_not_a_mention(self):
        ip = ".".join(["10", "0", "0", "1"])
        for text in ("Retry at 12:30", "at 12:30:45", "step:2", "ratio 3:1", "go to %s:8080 now" % ip):
            self.assertEqual(problems(text), [], text)
        only(self, "see Makefile:3", "Makefile", known=["Makefile"])
        self.assertEqual(problems("see Makefile:3", known=["Makefile"], changed=("Makefile",)), [])

    def test_backtick_span_with_spaces(self):
        only(self, "`my file.py`", "my file.py")
        self.assertEqual(problems("`my file.py`", known=["my file.py"], changed=("my file.py",)), [])
        only(self, "`my file.py`", "my file.py", known=["my file.py"])
        only(self, "`my AGENTS.md`", "my AGENTS.md", known=["AGENTS.md"], changed=("AGENTS.md",))
        only(self, "`git add a.py`", "git add a.py")
        only(self, "`git add nope.py`", "git add nope.py")
        self.assertEqual(problems("`git --help` now"), [])
        self.assertEqual(problems("`my docs/a.md`", known=["docs/a.md"], changed=("docs/a.md",)), [])

    def test_urls_folders_and_prose_are_not_mentions(self):
        for text in ("https://x.test/a.py", "see src/", "and/or", "e.g. this", "/etc/hosts", "`retry_count`"):
            self.assertEqual(problems(text), [], text)

    def test_scanned_and_unscanned_fields(self):
        obj = {"parts": [{"id": "P1", "name": "x"}], "ties": [{"from": "P1", "to": "P1", "note": "`nope.py`"}],
               "stops": [{"heading": "h", "goal": "why `no1.py`", "story": "s", "risk_reason": "see `nope.py`",
                          "check_by_hand": ["open README.md"], "example": {"given": "g", "yields": "bad/y.py", "before": "`no2.py`", "now": "`no3.py`"},
                          "see_also": [{"title": "`nope.md`", "href": "https://x.test/nope.py"}]}],
               "findings": [{"text": "see `nope.py`"}], "after_merge": [{"run": "cat `nope.py`"}],
               "title": "`nope.py`", "summary": "`nope.py`"}
        got = [(e.code, e.location) for e in textpath.check(obj, KNOWN, hunks_of("a.py"))]
        self.assertEqual(got, [("E-TEXT-PATH", "ties[0].note"), ("E-TEXT-PATH", "stops[0].goal"), ("E-TEXT-PATH", "stops[0].risk_reason"),
                               ("E-TEXT-PATH", "stops[0].check_by_hand[0]"), ("E-TEXT-PATH", "stops[0].example.yields"),
                               ("E-TEXT-PATH", "stops[0].example.before"), ("E-TEXT-PATH", "stops[0].example.now"),
                               ("E-TEXT-PATH", "stops[0].see_also[0].title")])

    def test_names_with_control_characters_stay_on_one_line(self):
        (msg,) = problems("`dir/no\x01pe.py`")
        self.assertEqual(len(msg.splitlines()), 1)
        self.assertTrue(msg.startswith('"dir/no\\u0001pe.py" is not a file'))

    def test_an_emptied_file_has_a_new_side_with_no_lines(self):
        both = dict(known=["gone.py", "bare.py"], changed=("gone.py", "bare.py"))
        self.assertEqual(problems("gone.py:4 and `gone.py`:4-6 and bare.py", **both), [])
        self.assertEqual(problems("bare.py:4", **both), ["bare.py:4 is outside the changed lines"])
        self.assertEqual(problems("see `bare.py`:4-6", **both), ["bare.py:4-6 is outside the changed lines"])

    def test_a_reversed_range_is_an_error(self):
        self.assertEqual(problems("a.py:2-4 and `a.py`:2-4"), [])
        self.assertEqual(problems("a.py:4-2 and `a.py`:4-2"), ["a.py:4-2 is outside the changed lines"] * 2)
        self.assertEqual(problems("gone.py:6-4"), ["gone.py:6-4 is outside the changed lines"])

    def test_a_line_part_inside_and_after_a_span_are_both_judged(self):
        self.assertEqual(problems("`a.py:2`:3"), [])
        self.assertEqual(problems("`a.py:999`:3"), ["a.py:999 is outside the changed lines"])
        self.assertEqual(problems("`a.py:3`:999"), ["a.py:999 is outside the changed lines"])
        self.assertEqual(problems("`see x/a.py:9`:3", known=["x/a.py"], changed=("x/a.py",)),
                         ["x/a.py:9 is outside the changed lines"])

    def test_a_span_that_ends_in_a_line_end(self):
        self.assertEqual(problems("`a.py\n` and `a.py:3\n`"), [])
        self.assertEqual(problems("`a.py:9\n`"), ["a.py:9 is outside the changed lines"])

    def test_a_known_folder_with_a_space_is_not_a_mention(self):
        self.assertEqual(problems("in `my conf.d`", known=["my conf.d/x"]), [])
        only(self, "in `my conf.d`", "my conf.d")

    def test_names_that_would_split_an_error_line(self):
        for odd, form in (("\x85", "\\u0085"), ("\u2028", "\\u2028"), ("\x1b", "\\u001b")):
            (msg,) = problems("`my%sfile.py`" % odd, known=["my%sfile.py" % odd])
            self.assertEqual(len(msg.splitlines()), 1)
            self.assertTrue(msg.startswith('"my%sfile.py" is not a file' % form), msg)


if __name__ == "__main__":
    unittest.main()
