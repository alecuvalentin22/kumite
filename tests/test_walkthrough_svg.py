import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import diagram, svg  # noqa: E402

# The rows of the table of spec 4.9 that a diagram may use; `class` is allowed on every tag.
TABLE = {"div": "", "svg": "viewBox width height role aria-label", "g": "", "title": "", "rect": "x y width height rx",
         "line": "x1 y1 x2 y2", "path": "d", "text": "x y text-anchor"}
SECRET = "Ab1" * 13


def parts(*names):
    return [{"id": "P%d" % n, "name": name} for n, name in enumerate(names, 1)]


def ties(*rows):
    return [dict({"from": "P%d" % r[0], "to": "P%d" % r[1]}, **({"note": r[2]} if len(r) > 2 else {})) for r in rows]


class Reader(HTMLParser):
    def __init__(self, page):
        super().__init__(convert_charrefs=True)
        self.seen, self.other = [], []
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.seen.append((tag, dict(attrs)))

    def handle_comment(self, data):
        self.other.append(data)
    handle_decl = handle_pi = unknown_decl = handle_comment


def routes(root):
    """(classes, points) of each tie: the corners of its line."""
    out = []
    for g in root.iter("g"):
        if "wt-tie" not in g.get("class").split():
            continue
        line = g[0]
        if line.tag == "line":
            points = [(int(line.get("x1")), int(line.get("y1"))), (int(line.get("x2")), int(line.get("y2")))]
        else:
            points = []
            for kind, one, two in re.findall(r"([MHV])(\d+)(?: (\d+))?", line.get("d")):
                x, y = points[-1] if points else (0, 0)
                points.append((int(one), int(two)) if kind == "M" else (int(one), y) if kind == "H" else (x, int(one)))
        out.append((g.get("class").split(), points))
    return out


class SvgTests(unittest.TestCase):
    def read(self, *args, **kw):
        """The drawing as an XML tree, after both parsers found nothing outside the table."""
        page = svg.draw(*args, **kw)
        root, reader = ElementTree.fromstring(page), Reader(page)
        lower = {tag: {a.lower() for a in row.split()} | {"class"} for tag, row in TABLE.items()}
        for tag, attrs in reader.seen:
            self.assertIn(tag, lower)
            self.assertLessEqual(set(attrs), lower[tag])
        for node in root.iter():
            self.assertLessEqual(set(node.attrib), set(TABLE[node.tag].split()) | {"class"})
            self.assertLessEqual(set(node.get("class", "").split()), set(svg.CLASSES))
        self.assertEqual([n.tag for n in root.iter()], [t for t, _ in reader.seen])
        self.assertEqual(reader.other, [])
        self.assertEqual([n.tag for n in root], ["svg"])
        return root

    def boxes(self, root):
        return [tuple(int(r.get(k)) for k in ("x", "y", "width", "height")) for r in root.iter("rect")]

    def texts(self, root):
        return ["".join(t.itertext()) for t in root.iter("text")]

    def test_highlight_back_ties_and_escaping(self):
        root = self.read(parts("<x>", "b", "c"), ties((1, 2), (2, 1), (1, 3)), highlight=["P2"])
        self.assertEqual(self.texts(root), ["<x>", "*b", "c"])
        kinds = [g.get("class") for g in root.iter("g")]
        self.assertEqual(kinds, ["wt-tie wt-hot", "wt-tie wt-back wt-hot", "wt-tie", "wt-part", "wt-part wt-hot", "wt-part"])
        self.assertIn("&lt;x&gt;", svg.draw(parts("<x>"), []))
        self.assertRegex(svg.CSS, r"\.wt-back line, \.wt-back path \{ stroke-dasharray")
        self.assertIn('viewBox="', svg.draw(parts("a"), []))

    def test_hostile_text_stays_text(self):
        hostile = ['"><script>alert(1)</script>', "' onload='x", "</title></svg><img src=x>", "<!--", "]]><![CDATA[",
                   "&lt;b&gt;&#60;", "a\x1b[2J\x00\u202eb", "\ufffe\uffff\ud800", "a\nb\tc", "url(#a);}</style>"]
        for text in hostile:
            root = self.read(parts(text, "b"), ties((1, 2, text), (2, 1, text)), highlight=["P1"], title=text)
            shown = svg._safe(text)
            self.assertEqual(root[0][0].text, shown)
            self.assertEqual([g[0].text for g in root.iter("g") if g[0].tag == "title"], [shown, "b"])
            self.assertIn("Tie: %s to b, note: %s." % (shown, shown), root[0].get("aria-label"))
            self.assertNotRegex("".join(root.itertext()), "[\x00-\x1f\u202e\ufffe\uffff]")

    def test_secrets_are_masked_before_the_cut(self):
        page = svg.draw(parts(SECRET, "b"), ties((1, 2, SECRET)), title=SECRET)
        self.assertNotIn("Ab1", page)
        self.assertEqual(self.texts(ElementTree.fromstring(page)), ["***", "b", "*** -> b: ***"])

    def test_wide_names_are_cut_by_columns_and_fit(self):
        wide, note = "\u5bc6" * 40, "\u94a5" * 40
        root = self.read(parts(wide, "&" * 40, "e\u0301" * 20), ties((1, 2, note)), highlight=["P1"])
        shown = self.texts(root)
        self.assertEqual(shown[:3], ["*" + "\u5bc6" * 11 + "~", "&" * 23 + "~", "e\u0301" * 20])
        self.assertEqual(shown[3], "\u5bc6" * 11 + "~ -> " + "&" * 23 + "~: " + "\u94a5" * 19 + "~")
        for text, (_, _, width, _) in zip(shown, self.boxes(root)):
            self.assertLess(diagram.columns(text) * 7.3, width)
        self.assertLess(diagram.columns(shown[3]) * 7.3 + 12, int(root[0].get("width")))
        self.assertIn(wide + " (active)", root[0].get("aria-label"))
        self.assertIn(wide, [t.text for t in root.iter("title")])

    def test_no_line_passes_through_a_box_and_no_two_routes_share_a_stretch(self):
        ps = parts("a", "b", "c", "d", "e", "f")
        ts = ties((1, 2), (2, 3), (1, 3), (3, 1), (3, 2), (4, 3), (1, 6), (5, 6), (6, 5), (1, 1))
        root = self.read(ps, ts)
        boxes, found = self.boxes(root), routes(root)
        size = int(root[0].get("width")), int(root[0].get("height"))
        self.assertEqual(root[0].get("viewBox"), "0 0 %d %d" % size)
        self.assertEqual(len(found), len(ts))
        flat = []
        for n, (tie, (_, points)) in enumerate(zip(ts, found)):
            (ax, ay, aw, ah), (bx, by, _, bh) = (boxes[int(tie[k][1:]) - 1] for k in ("from", "to"))
            self.assertEqual((points[0][0], points[-1][0]), (ax + aw, bx))
            self.assertTrue(ay < points[0][1] < ay + ah and by < points[-1][1] < by + bh)
            for (x1, y1), (x2, y2) in zip(points, points[1:]):
                self.assertTrue(all(0 < x < size[0] and 0 < y < size[1] for x, y in ((x1, y1), (x2, y2))))
                for x, y, w, h in boxes:
                    if len(points) == 2:  # a straight line stays in the gap between two layers
                        self.assertTrue(x + w <= x1 or x >= x2)
                    else:
                        self.assertFalse(max(x1, x2) > x and min(x1, x2) < x + w and max(y1, y2) > y and min(y1, y2) < y + h)
                flat.append((n, x1 == x2, x1 if x1 == x2 else y1, *sorted((y1, y2) if x1 == x2 else (x1, x2)), y1 == y2))
        for n, up, at, lo, hi, level in flat:
            for m, up2, at2, lo2, hi2, level2 in flat:
                same_end = ts[n]["from"] == ts[m]["from"] or ts[n]["to"] == ts[m]["to"]
                if n < m and (up or level) and (up2 or level2) and up == up2 and at == at2 and not same_end:
                    self.assertFalse(lo < hi2 and lo2 < hi, (ts[n], ts[m]))

    def test_the_label_says_the_whole_diagram(self):
        root = self.read(parts("a", "b", "c"), ties((1, 2, "calls"), (2, 1)), highlight=["P2"], title="Stop 1")
        self.assertEqual((root[0].get("role"), root[0][0].text), ("img", "Stop 1"))
        self.assertEqual(root[0].get("aria-label"), "Stop 1. Parts, layer by layer. Layer 1: a, c. Layer 2: b (active). "
                         "Tie: a to b, note: calls. Back tie: b to a.")

    def test_no_parts_one_part_and_the_largest_tour(self):
        self.assertEqual(svg.draw([], []), "")
        self.assertEqual(len(self.boxes(self.read(parts("only"), []))), 1)
        pairs = [(a, b) for a in range(1, 41) for b in range(1, 41) if a != b][:120]
        self.assertEqual(len(routes(self.read(parts(*["n%d" % n for n in range(40)]), ties(*pairs)))), 120)

    def test_only_the_style_moves_anything_and_not_under_reduced_motion(self):
        normal, reduced = svg.CSS.split("@media (prefers-reduced-motion: reduce)")
        moving = re.findall(r"([^{}\n]+) \{[^{}]*animation:", normal)
        self.assertEqual(moving, [".wt-hot"])
        self.assertEqual(reduced.strip(), "{ .wt-hot { animation: none; opacity: 1; } }")
        self.assertEqual(normal.count("@keyframes"), 1)
        self.assertNotRegex(svg.CSS, r"(?i)transition|url\(|@import|<|expression")
        self.assertLessEqual(set(re.findall(r"\.(wt-[a-z]+)", svg.CSS)), set(svg.CLASSES))


if __name__ == "__main__":
    unittest.main()
