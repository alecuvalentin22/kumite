import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import layout  # noqa: E402


class LayoutTests(unittest.TestCase):
    def test_sizes_and_too_small(self):
        big = layout.compute(100, 32, True)
        self.assertEqual((big.mode, big.top.h), ("diagram", 8))
        small = layout.compute(80, 24, True)
        self.assertEqual((small.mode, small.top), ("parts", layout.Pane(0, 0, 1, 80)))
        self.assertEqual((small.left, small.diff, small.text, small.status),
                         (layout.Pane(1, 0, 22, 20), layout.Pane(1, 21, 13, 59), layout.Pane(14, 21, 9, 59),
                          layout.Pane(23, 0, 1, 80)))
        self.assertEqual(layout.compute(99, 40, True).mode, "parts")
        self.assertEqual(layout.compute(120, 31, True).mode, "parts")
        self.assertEqual(layout.compute(100, 32, False).mode, "none")
        self.assertEqual(layout.compute(100, 32, False).top.h, 0)
        for cols, rows in ((60, 20), (79, 40), (200, 23)):
            self.assertIsNone(layout.compute(cols, rows, True))
        self.assertEqual(layout.too_small_message(60, 20), "terminal too small: need 80x24, have 60x20")

    def test_panes_tile_the_screen_without_overlap(self):
        for cols, rows, parts in ((80, 24, True), (100, 32, True), (131, 50, True), (80, 24, False), (300, 90, True)):
            lay = layout.compute(cols, rows, parts)
            cells = {}
            for name in ("top", "left", "diff", "text", "status"):
                pane = getattr(lay, name)
                self.assertTrue(pane.y >= 0 and pane.x >= 0 and pane.y + pane.h <= rows and pane.x + pane.w <= cols, name)
                for y in range(pane.y, pane.y + pane.h):
                    for x in range(pane.x, pane.x + pane.w):
                        self.assertNotIn((y, x), cells, (name, cells.get((y, x))))
                        cells[(y, x)] = name
            self.assertEqual(len(cells), rows * cols - lay.left.h)  # all but the separator column of the body
