import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import texttok  # noqa: E402


def texts(text):
    return [(c.text, c.kind, c.line) for c in texttok.candidates(text)]


class TextTokTests(unittest.TestCase):
    def test_spans_runs_and_line_parts(self):
        self.assertEqual(texts("see `a.py`:999 now"), [("see", "run", None), ("a.py", "span", (999, 999)),
                                                      ("now", "run", None)])
        self.assertEqual(texts("`a.py`:3-4"), [("a.py", "span", (3, 4))])
        self.assertEqual(texts("`a.py` :999"), [("a.py", "span", None), (":999", "run", None)])
        spaced = texttok.candidates("x ` my file.py `:7 y")[1]
        self.assertEqual((spaced.text, spaced.kind, spaced.line), ("my file.py", "span", (7, 7)))
        self.assertEqual([r.text for r in spaced.runs], ["my", "file.py"])
        self.assertEqual(texttok.candidates("`a.py`")[0].runs, ())
        self.assertEqual(texts("`` and ` ` and a`b"), [("and", "run", None), ("and", "run", None), ("a", "run", None), ("b", "run", None)])
        self.assertEqual([c.text for c in texttok.candidates("in a.py, (b.py)")], ["in", "a.py,", "(b.py)"])

    def test_punctuation_is_trimmed(self):
        self.assertEqual(texttok.trim("(a.py),"), ("a.py", None))
        self.assertEqual(texttok.trim("a.py."), ("a.py", None))
        self.assertEqual(texttok.trim("./a.py:3"), ("a.py", (3, 3)))
        self.assertEqual(texttok.trim("\"'a.py:3-4'\"?"), ("a.py", (3, 4)))
        self.assertEqual(texttok.trim("src/x.py:3:"), ("src/x.py", (3, 3)))

    def test_texts_that_are_never_mentions(self):
        for text in ("12:30", ":999", "https://x.test/a.py", "src/", "a//b.py", "/etc/hosts", "...", "http://h:80"):
            self.assertIsNone(texttok.trim(text).name, text)
        self.assertEqual(texttok.trim("12:30").line, (30, 30))

    def test_a_line_part_ends_the_text(self):
        self.assertEqual(texttok.trim("a.py:3"), ("a.py", (3, 3)))
        self.assertEqual(texttok.trim("a.py:3\n"), ("a.py:3\n", None))
        self.assertEqual(texttok.trim("a.py:4-2"), ("a.py", (4, 2)))  # as written; textpath refuses it


if __name__ == "__main__":
    unittest.main()
