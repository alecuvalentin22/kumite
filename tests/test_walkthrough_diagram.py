import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import io
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import diagram  # noqa: E402


def parts(*names):
    return [{"id": "P%d" % n, "name": name} for n, name in enumerate(names, 1)]


def ties(*pairs):
    return [{"from": "P%d" % a, "to": "P%d" % b} for a, b in pairs]


def ids(lay):
    return [[p["id"] for p in layer] for layer in lay.layers]


def joined(lines):
    """Lines with a tie line that was wrapped after its arrow put back together."""
    return "\n".join(lines).replace(" ->\n  ", " -> ").split("\n")


class DiagramTests(unittest.TestCase):
    def test_layers_and_narrow_form(self):
        self.assertEqual(ids(diagram.layout(parts("A", "B", "C"), ties((1, 3)))), [["P1", "P2"], ["P3"]])
        chain = diagram.layout(parts("a", "b", "c", "d"), ties((1, 2), (2, 3), (1, 3), (4, 3)))
        self.assertEqual(ids(chain), [["P1", "P4"], ["P2"], ["P3"]])
        wide = "C" * 37  # its box does not fit in 40 columns, so every layer is one line
        lines = diagram.text(parts("A", "B", wide), ties((1, 3)), highlight={"P2"}, width=40)
        self.assertEqual(lines, ["layer 1: A, [B]", "layer 2:", "  " + "C" * 35 + "~", "A ->", "  " + "C" * 35 + "~"])
        self.assertEqual(sum("->" in x for x in lines), 1)
        wide_lines = diagram.text(parts("A", "B", "C"), ties((1, 3)), highlight={"P2"}, width=40)
        self.assertFalse(any(x.startswith("layer ") for x in wide_lines))
        self.assertEqual(wide_lines[-1], "A -> C")

    def test_boxes_when_they_fit(self):
        self.assertEqual(diagram.text(parts("a", "b"), [], width=80), ["┌───┐ ┌───┐", "│ a │ │ b │", "└───┘ └───┘"])
        lines = diagram.text(parts("alpha", "beta"), ties((1, 2)), highlight={"P2"})
        self.assertEqual(lines[:6], ["┌───────┐", "│ alpha │", "└───────┘", "┌───────┐", "│ *beta │", "└───────┘"])
        self.assertEqual(lines[6:], ["alpha -> beta"])

    def test_every_tie_is_one_line_in_both_forms(self):
        a, b, c, d = ("A" * 12, "B" * 12, "C" * 12, "D" * 12)  # a and d share a layer: two boxes need 33 columns
        ts = ties((1, 2), (2, 3), (3, 1))
        ts[1]["note"] = "tests"
        want = ["%s -> %s" % (a, b), "%s -> %s: tests" % (b, c), "back: %s -> %s" % (c, a)]
        for width in (140, 30):
            lines = diagram.text(parts(a, b, c, d), ts, width=width)
            self.assertEqual(any(x.startswith("layer ") for x in lines), width == 30)
            self.assertTrue(all(len(x) <= width for x in lines))
            self.assertEqual([x for x in joined(lines) if "->" in x], want)

    def test_back_ties_with_shared_edges(self):
        lay = diagram.layout(parts("A", "B", "C"), ties((1, 2), (2, 3), (3, 1), (3, 2)))
        self.assertEqual([(t["from"], t["to"]) for t in lay.kept], [("P1", "P2"), ("P2", "P3")])
        self.assertEqual([(t["from"], t["to"]) for t in lay.back], [("P3", "P1"), ("P3", "P2")])
        self.assertEqual(ids(lay), [["P1"], ["P2"], ["P3"]])

    def test_narrow_form_wraps_and_cuts_long_names(self):
        lines = diagram.text(parts("x" * 40, "second one", "third"), ties((1, 2)), width=20)
        self.assertTrue(all(len(x) <= 20 for x in lines))
        self.assertEqual(lines[:4], ["layer 1:", "  " + "x" * 14 + "~,", "  third", "layer 2: second one"])
        self.assertEqual(lines[4:], ["x" * 12 + "~ ->", "  second one"])
        crowded = diagram.text(parts(*["name number %d" % n for n in range(1, 5)]), [], width=30)
        self.assertTrue(all(len(x) <= 30 for x in crowded))
        self.assertEqual(crowded[0], "layer 1: name number 1,")
        self.assertEqual(crowded[1], "  name number 2,")
        self.assertEqual(diagram.text(parts("y" * 30), [], width=5), ["layer 1:", "  " + "y" * 15 + "~"])
        back = diagram.text(parts("z" * 30, "w"), ties((1, 2), (2, 1)), width=20)
        self.assertEqual(back[-2:], ["back: w ->", "  " + "z" * 15 + "~"])
        self.assertTrue(all(len(x) <= 20 for x in back))

    def test_columns(self):
        for text, want in (("abc", 3), ("\u5bc6\u94a5", 4), ("\uff21", 2), ("e\u0301", 1), ("\u00e9", 1), ("a\u200bb", 2),
                           ("a\u00adb", 3), ("\u1112\u1161\u11ab", 2), ("\ud55c", 2), ("\u26a0\ufe0f", 2),
                           ("a\ufe0f", 1), ("\U0001f600", 2), ("", 0)):
            self.assertEqual(diagram.columns(text), want, ascii(text))

    def test_wide_and_combining_names_line_up(self):
        lines = diagram.text(parts("\u5bc6\u94a5", "cafe\u0301", "abcd"), [], highlight={"P1"})
        self.assertEqual(lines, ["┌───────┐ ┌──────┐ ┌──────┐", "│ *\u5bc6\u94a5 │ │ cafe\u0301 │ │ abcd │",
                                 "└───────┘ └──────┘ └──────┘"])
        fits = parts("\u5bc6" * 8)  # 16 columns and 4 of the box: exactly 20
        self.assertEqual(len(diagram.text(fits, [], width=20)), 3)
        self.assertEqual(diagram.text(parts("\u5bc6" * 8 + "x"), [], width=20), ["layer 1:", "  " + "\u5bc6" * 7 + "~"])
        self.assertEqual(len(diagram.text(parts("e\u0301" * 16), [], width=20)), 3)  # 32 characters, 16 columns

    def test_cut_and_wrap_count_columns_and_keep_marks_with_their_letter(self):
        long = parts("\u5bc6" * 30, "e\u0301" * 30, "\u94a5" * 5)
        for width in (20, 21, 33, 40):
            lines = diagram.text(long, ties((1, 2), (2, 1), (3, 2)), highlight={"P2"}, width=width)
            self.assertTrue(all(diagram.columns(x) <= width for x in lines), lines)
        cut = diagram.text(parts("e\u0301" * 30), [], width=20)[1]
        self.assertEqual(cut, "  " + "e\u0301" * 15 + "~")

    def test_cycle_with_wide_names_shows_each_tie_once(self):
        a, b = "\u5bc6\u94a5", "\u6d4b"
        lines = diagram.text(parts(a, b), ties((1, 2), (2, 1), (1, 1)))
        self.assertEqual(lines[6:], [a + " -> " + b, "back: " + b + " -> " + a, "back: " + a + " -> " + a])

    def test_hostile_names_are_masked_and_cleaned_before_they_are_measured(self):
        lines = diagram.text(parts("a\x1b[2Jb", "c\u202ed", "e\tf", "g\nh"), ties((1, 2)))
        self.assertEqual(lines[1], "│ a?[2Jb │ │ e    f │ │ g\\nh │")
        self.assertEqual({len(x) for x in lines[:3]}, {30})
        self.assertEqual(lines[4], "│ c?d │")
        secret = "Ab1" * 13
        for width in (20, 80):  # a cut must not leave the first half of a secret, too short to be known as one
            shown = "\n".join(diagram.text(parts(secret, "b"), ties((1, 2)), width=width))
            self.assertNotIn("Ab1", shown)
            self.assertIn("***", shown)
        noted = [{"from": "P1", "to": "P2", "note": secret + " \x1b]8;;x"}]
        for width in (30, 80):
            self.assertEqual(diagram.text(parts("a", "b"), noted, width=width)[-1], "a -> b: *** ?]8;;x")

    def test_ascii_when_stream_cannot_encode(self):
        narrow = io.TextIOWrapper(io.BytesIO(), encoding="ascii")
        self.assertFalse(diagram.can_encode(narrow))
        self.assertTrue(diagram.can_encode(io.TextIOWrapper(io.BytesIO(), encoding="utf-8")))
        lines = diagram.text(parts("a", "b"), ties((1, 2)), boxes=diagram.can_encode(narrow))
        self.assertEqual(lines[:3], ["+---+", "| a |", "+---+"])
        self.assertTrue(all(ord(c) < 128 for x in lines for c in x))


if __name__ == "__main__":
    unittest.main()
