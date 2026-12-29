import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from kumite_walkthrough import gaps, render_html, svg, term  # noqa: E402
from test_walkthrough_gaps import change, check, tour_of  # noqa: E402
from test_walkthrough_md import HOSTILE, LONG, SECRET, SITE, finding_texts, full, hostile, secret_change, secret_fields  # noqa: E402

# The table of spec 4.9; `class` is allowed on every tag. The second meta is the policy.
TAGS = ("html head meta title style body header main section h1 h2 h3 p ul ol li table thead tbody tr th td pre code span a div "
        "svg g rect line path text").split()
ATTRIBUTES = {"html": "lang", "meta": "charset http-equiv content", "section": "id", "h2": "id", "h3": "id", "a": "href rel", "th": "scope",
              "svg": "viewBox width height role aria-label", "rect": "x y width height rx", "line": "x1 y1 x2 y2", "path": "d",
              "text": "x y text-anchor"}
VOID = ("meta",)


class Reader(HTMLParser):
    """The tags with their attributes, the text of the body, and whatever is neither."""

    def __init__(self, page):
        super().__init__(convert_charrefs=True)
        self.seen, self.open, self.text, self.other, self.wrong = [], [], [], [], []
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.seen.append((tag, attrs))
        if tag not in VOID:
            self.open.append(tag)

    def handle_endtag(self, tag):
        if not self.open or self.open.pop() != tag:
            self.wrong.append(tag)

    def handle_data(self, data):
        if "style" not in self.open:
            self.text.append(data)

    def handle_comment(self, data):
        self.other.append(data)
    handle_decl = handle_pi = unknown_decl = handle_comment


class HtmlTests(unittest.TestCase):
    def read(self, page):
        """The page as a Reader, after everything in it was found in the table."""
        got = Reader(page)
        self.assertEqual((got.other, got.open, got.wrong), (["doctype html"], [], []))
        for tag, attrs in got.seen:
            self.assertIn(tag, TAGS)
            names = [name for name, _ in attrs]
            self.assertEqual(len(names), len(set(names)))
            self.assertLessEqual(set(names), set(ATTRIBUTES.get(tag, "").lower().split()) | {"class"}, tag)
            at = dict(attrs)
            self.assertLessEqual(set(at.get("class", "").split()), set(render_html.CLASSES + svg.CLASSES))
            self.assertRegex(at.get("id", "S1"), "^[A-Za-z0-9-]+$")
            self.assertFalse([v for v in at.values() if v.startswith("//")])
            if tag == "a" and at["href"].startswith("#"):
                self.assertRegex(at["href"], "^#S[0-9]{1,3}$")
                self.assertIn(("section", [("id", at["href"][1:])]), got.seen)
                self.assertEqual(names, ["href"])
            elif tag == "a":
                self.assertTrue(at["href"].startswith("https://"))
                self.assertEqual(at["rel"], "noopener noreferrer")
        self.assertEqual([a for t, a in got.seen if t == "meta"], [[("charset", "utf-8")], [
            ("http-equiv", "Content-Security-Policy"), ("content", "default-src 'none'; style-src 'unsafe-inline'")]])
        self.assertEqual(page.count("<style>"), 1)
        self.assertLess(page.index("Content-Security-Policy"), page.index("<style>"))
        return got

    def make(self, before, after, leave=(), **more):
        repo, got = change(self, before, after)
        return render_html.render(check(repo, dict(full(got, leave=leave), **more)))

    def test_only_allowed_tags_and_attributes(self):
        page = self.make({"a.py": "one\n"}, {"a.py": 'def f(): # x\n    return "s", 42\n', "b.bin": b"\0"})
        got = self.read(page)
        self.assertEqual([dict(a)["href"] for t, a in got.seen if t == "a"], ["#S1", SITE + "a_(b)?c=<\"`\\>&copy;"])
        for part in ('<span class="hunk">@@ -1 +1,2 @@</span>\n', '<span class="remove">-one</span>\n',
                     '<span class="add">+<span class="keyword">def</span> f(): <span class="comment"># x</span></span>\n',
                     '<span class="string">&quot;s&quot;</span>, <span class="number">42</span></span>\n', '<section id="S1">\n<h2>S1: The heading</h2>',
                     '<pre><code># 1 of 1, S1\nfirst --now\n</code></pre>', '<p class="status">Not complete: 1 blocker or important finding is open</p>'):
            self.assertIn(part, page)
        self.assertIn(SITE + "a_(b)?c=<\"`\\>&copy;", got.text)  # the full address, as text

    def test_focus_lines_of_a_stop(self):
        repo, got = change(self, {"<b>.py": "1\n"}, {"<b>.py": "2\n"})
        tour = full(got)
        tour["stops"][0]["focus"] = [{"path": "<b>.py", "side": "new", "first": 1, "last": 1}]
        page = render_html.render(check(repo, tour))
        self.read(page)
        self.assertIn("<ul>\n<li>Look at &lt;b&gt;.py, line 1, new side</li>\n</ul>\n<section class=\"gaps\">\n<h3>&lt;b&gt;.py#1</h3>\n", page)

    def test_a_line_about_the_end_of_a_file_is_not_coloured_as_code(self):
        self.assertIn('<span class="context">\\ No newline at end of file</span>', self.make({"a.rb": "1\n"}, {"a.rb": "2"}))  # end is a word of ruby

    def test_no_document_after_an_early_error(self):
        repo, got = change(self, {"a.py": "one\n"}, {"a.py": "two\n"})
        for bad in (dict(title=""), dict(diff_sha256="0" * 64), dict(masked_paths=["b.py"])):
            with self.assertRaises(ValueError):
                render_html.render(check(repo, dict(full(got), **bad)))

    def test_hostile_text_in_every_field_in_paths_and_in_diff_lines(self):
        names = {'"><script>x<b>.py': "x = '</pre><script>'\n", "' onload='x\n<!--.js": "`</code><img src=x>`\n"}
        plain, base = None, 0
        for text, result in hostile(self, dict(names, **{"a.py": "\n".join(HOSTILE) + "\n"})):
            with self.subTest(text):
                read = self.read(render_html.render(result))
                tags = sorted(t for t, _ in read.seen)
                if plain is None:
                    plain, base = tags, len(result.errors)
                self.assertEqual(tags, sorted(plain + ["li"] * (len(result.errors) - base)))  # one line for each error, and no other tag
                self.assertGreaterEqual("\0".join(read.text).count(term.show(text, "line")[0]), 15)
                self.assertNotRegex("".join(read.text), "[\x01-\x09\x0b-\x1f\u202e\u2028]")
        self.assertIn("</pre><script>", "".join(read.text))

    def test_a_line_break_in_a_finding_is_a_space_and_adds_no_markup(self):
        shapes = set()
        for text, seen, result in finding_texts(self):
            with self.subTest(text):
                page = render_html.render(result)
                read = self.read(page)
                self.assertEqual(read.text.count("F1, important, open (a.py): " + seen), 1)
                shapes.add(tuple(tag for tag, _ in read.seen))
        self.assertEqual(len(shapes), 1)

    def test_a_backslash_and_n_of_the_writer_stay_in_a_finding(self):
        repo, got = change(self, {"a.py": "1\n"}, {"a.py": "2\n"})
        tour = full(got)
        tour["findings"][0]["text"] = "Prints \\n and \\r\nas text"
        self.assertIn(": Prints \\n and \\r as text; report: r/one.txt</li>\n", render_html.render(check(repo, tour)))

    def test_svg_viewbox_is_written_with_a_capital_b(self):
        page = self.make({"a.py": "1\n"}, {"a.py": "2\n"})
        self.assertIn('viewBox="', page)
        self.assertNotIn('viewbox="', page)

    def test_no_fetch_in_css(self):
        self.assertNotRegex(render_html.CSS, r"(?i)url\(|@import|image|src|<|\\|//")
        self.assertEqual(render_html.CSS.count("{"), render_html.CSS.count("}"))
        self.assertLessEqual(set(re.findall(r"\.([a-z][a-z-]*)", render_html.CSS)), set(render_html.CLASSES + svg.CLASSES))

    def test_text_and_attribute_escaping(self):
        repo, got = change(self, {"a.py": "1\n"}, {"a.py": "2\n"})
        tour = full(got)
        before = [t for t, _ in self.read(render_html.render(check(repo, tour))).seen]
        tour["stops"][0]["see_also"] = [{"title": "<b>", "href": SITE + '?a="><b>'}]
        page = render_html.render(check(repo, tour))
        self.assertIn('<a href="https://e.test/?a=&quot;&gt;&lt;b&gt;" rel="noopener noreferrer">&lt;b&gt;</a>', page)
        self.assertEqual([t for t, _ in self.read(page).seen], before)

    def test_an_address_with_a_secret_is_no_link(self):
        repo, got = change(self, {"a.py": "1\n"}, {"a.py": "2\n"})
        tour = full(got)
        tour["stops"][0]["see_also"] = [{"title": "t", "href": "https://" + "me:" + SECRET + "@e.test/"}]
        page = render_html.render(check(repo, tour))
        self.assertIn('<li>t <span class="url">https://me:***@e.test/</span></li>', page)
        self.assertNotIn('<a href="http', page)

    def test_svg_pulse_and_reduced_motion(self):
        repo, got = change(self, {"a.py": "1\n", "b.py": "1\n"}, {"a.py": "2\n", "b.py": "2\n"})
        tour = full(got, leave=("b.py#1",))
        tour["stops"].append(dict(tour["stops"][0], id="S2", hunks=["b.py#1"], finding_ids=[], part_ids=["P1"]))
        page = render_html.render(check(repo, tour))
        drawn = re.findall(r"<svg.*?</svg>", page)
        self.assertEqual([re.findall(r'wt-part wt-hot"><title>([^<]*)', d) for d in drawn], [[], ["two part"], ["one part"]])
        self.assertEqual(["calls" in d for d in drawn], [True, False, False])  # the notes stand once, at the top
        self.assertEqual(self.read(page).seen.count(("section", [("id", "S2")])), 1)
        css = re.search(r"<style>(.*?)</style>", page, re.S).group(1)
        normal, reduced = css.split("@media (prefers-reduced-motion: reduce)")
        self.assertEqual(re.findall(r"([^{}\n]+) \{[^{}]*animation:", normal), [".wt-hot"])  # the only thing that moves
        self.assertIn(".wt-hot { animation: none; opacity: 1; }", reduced)
        self.assertNotIn("@keyframes", reduced)
        self.assertNotRegex(css, "transition|scroll-behavior|transform")

    def test_secret_literal_is_absent(self):
        page = self.make(*secret_change(), **secret_fields())
        self.read(page)
        for value in (SECRET, LONG, "hidden" + "-one", "hidden" + "-two"):
            self.assertNotIn(value, page)
        for line in ("masked: +1 -1 lines (masked_paths)", "masked: +1 -0 lines (secret file name)", "4 lines hold masked values",
                     "2 pieces of the change are not shown, because of the name of their file or masked_paths"):
            self.assertIn("<p>%s</p>\n" % line, page)

    def test_html_with_gaps_places_the_fragment(self):
        repo, got = change(self, {"a.py": "1\n", "b.py": "1\n"}, {"a.py": "2\n", "b.py": "<b>\n", "c.bin": b"\0"})
        result = check(repo, full(got, leave=("b.py#1", "c.bin#0")))
        page = render_html.render(result)
        self.read(page)
        part = gaps.as_html(gaps.lines(result)[0][3:], render_html.line)  # without the head and the two lines of Problems
        self.assertIn('<h3>b.py#1</h3>\n<pre><code><span class="hunk">@@ -1 +1 @@</span>\n<span class="remove">-', part)
        self.assertIn(part, page)
        spots = [page.index(x) for x in ('<p class="status">Not complete: the check found 2 problems, listed under Details</p>', part, "<h2>Stops</h2>",
                                         '<section id="S1">', '<section id="approval">', '<section id="details">', "<h3>Problems</h3>\n<ul>\n<li>E-HUNK-UNCLAIMED")]
        self.assertEqual(spots, sorted(spots))

    def test_a_tour_with_only_the_required_fields(self):
        repo, got = change(self, {"a.py": "1\n"}, {"a.py": "2\n"})
        page = render_html.render(check(repo, tour_of(got)))
        self.read(page)
        self.assertIn("<p>none listed (the tour says so)</p>", page)
        self.assertNotIn("<svg", page)
        self.assertIn('<p class="status">Complete: every piece of the change is explained</p>', page)


if __name__ == "__main__":
    unittest.main()
