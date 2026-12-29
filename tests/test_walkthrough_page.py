"""The whole text of both documents for one small tour: their order and their words, as a reader gets them."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from kumite_walkthrough import render_html, render_md  # noqa: E402
from test_walkthrough_gaps import change, check, tour_of  # noqa: E402

MARKDOWN = '''\
# Two is the new one

The count starts at two.

    ┌───────┐
    │ tests │
    └───────┘
    ┌───────┐
    │ count │
    └───────┘
    tests -> count: asks

## Stops

- [S1: The count](#s1), high risk: Where does the count start?
- [S2: The rest](#s2), low risk: A name, e.g. x, is y.

<a id="s1"></a>

## S1: The count

Risk: high. All read it.

After this stop you can answer: Where does the count start?

It starts at two now. One was never used.

Parts: count

### Example

a new list

### Before

one

### Now

two

### The code

- Look at a.py, line 1, new side

### a.py#1

```diff
@@ -1 +1 @@
-one
+two
```

### Findings

- F1, nit, open (a.py:1): A long name.

### Check by hand

- Is two right?

### After merge

```sh
# 1 of 1
count --again
```

<a id="s2"></a>

## S2: The rest

Risk: low

A name, e.g. x, is y. It is shorter.

### Example

x

### Result

y

### The code

### b.py#1

```diff
@@ -1 +1 @@
-x
+y
```

## Approval

**Complete: every piece of the change is explained**

This approves nothing: a person decides.

### Open findings

- F1, nit, in S1

### Check before approving

- S1, high risk: All read it.
- S1: Is two right?

### After merge

copied from brief.md

```sh
# 1 of 1, S1
count --again
```

## Details

- source: worktree
- change: BASE..worktree
- files: 2
- lines: +2 -2
- coverage: 2 of 2 hunks claimed
- blocks without lines: 0

| stop | files |
| --- | --- |
| S1 | 1 |
| S2 | 1 |
'''
# One line for each piece of text of the page; the style is left out.
PAGE = '''\
Two is the new one
Two is the new one
The count starts at two.
Diagram of the parts. Parts, layer by layer. Layer 1: tests. Layer 2: count. Tie: tests to count, note: asks.
Diagram of the parts
count
count
tests
tests
tests -> count: asks
Stops
S1: The count high risk
Where does the count start?
S2: The rest low risk
A name, e.g. x, is y.
[S1]
S1: The count
Risk: high. All read it.
After this stop you can answer: Where does the count start?
It starts at two now. One was never used.
Parts: count
Diagram of the parts, stop S1. Parts, layer by layer. Layer 1: tests. Layer 2: count (active).
Diagram of the parts, stop S1
count
*count
tests
tests
Example
a new list
Before
one
Now
two
The code
Look at a.py, line 1, new side
[gaps]
a.py#1
@@ -1 +1 @@
-one
+two
Findings
F1, nit, open (a.py:1): A long name.
Check by hand
Is two right?
After merge
# 1 of 1
count --again
[S2]
S2: The rest
Risk: low
A name, e.g. x, is y. It is shorter.
Example
x
Result
y
The code
[gaps]
b.py#1
@@ -1 +1 @@
-x
+y
[approval]
Approval
Complete: every piece of the change is explained
This approves nothing: a person decides.
Open findings
F1, nit, in S1
Check before approving
S1, high risk: All read it.
S1: Is two right?
After merge
copied from brief.md
# 1 of 1, S1
count --again
[details]
Details
source: worktree
change: BASE..worktree
files: 2
lines: +2 -2
coverage: 2 of 2 hunks claimed
blocks without lines: 0
stop | files | 
S1 | 1 | 
S2 | 1 | 
'''


class Words(HTMLParser):
    """The text of a page, a line for each heading, paragraph, row, item and line of code; and its tags."""

    def __init__(self, page):
        super().__init__(convert_charrefs=True)
        self.rows, self.now, self.tags, self.style = [], "", [], False
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        self.style = tag == "style"
        if tag in ("p", "text", "section", "svg"):
            self.end()
        if tag == "section":
            self.rows.append("[%s]" % (dict(attrs).get("id") or dict(attrs)["class"]))
        if tag == "svg":
            self.rows.append(dict(attrs)["aria-label"])

    def handle_endtag(self, tag):
        self.style = False
        if tag in ("h1", "h2", "h3", "p", "li", "tr", "text", "title"):
            self.end()
        elif tag in ("td", "th"):
            self.now += " | "

    def handle_data(self, data):
        if self.style:
            return
        *whole, last = data.split("\n")
        for part in whole:
            self.now += part
            self.end()
        self.now += last

    def end(self):
        if self.now.strip():
            self.rows.append(self.now)
        self.now = ""


class WholePageTests(unittest.TestCase):
    maxDiff = None

    def small(self):
        """A check of two stops: one with every new field, one with the old example and a low risk."""
        repo, got = change(self, {"a.py": "one\n", "b.py": "x\n"}, {"a.py": "two\n", "b.py": "y\n"})
        first = tour_of(got)["stops"][0]
        self.repo, self.tour = repo, tour_of(
            got, title="Two is the new one", summary="The count starts at two.",
            parts=[{"id": "P1", "name": "count"}, {"id": "P2", "name": "tests"}], ties=[{"from": "P2", "to": "P1", "note": "asks"}],
            stops=[dict(first, heading="The count", story="It starts at two now. One was never used.", risk="high", risk_reason="All read it.",
                        goal="Where does the count start?", hunks=["a.py#1"], part_ids=["P1"], finding_ids=["F1"], check_by_hand=["Is two right?"],
                        example={"given": "a new list", "before": "one", "now": "two"}, focus=[{"path": "a.py", "side": "new", "first": 1, "last": 1}]),
                   dict(first, id="S2", heading="The rest", story="A name, e.g. x, is y. It is shorter.", risk="low", hunks=["b.py#1"], finding_ids=[],
                        check_by_hand=[], example={"given": "x", "yields": "y"})],
            findings=[{"id": "F1", "level": "nit", "state": "open", "text": "A long name.", "path": "a.py", "line": 1}],
            after_merge=[{"run": "count --again", "stop": "S1"}], after_merge_source="brief.md")
        return check(repo, self.tour)

    def named(self, text):
        return text.replace("BASE", self.tour["base"]).replace("HEAD", self.tour.get("head", "HEAD"))

    def test_the_markdown(self):
        got = render_md.render(self.small())
        self.assertEqual(got, self.named(MARKDOWN))

    def test_the_page(self):
        got = Words(render_html.render(self.small()))
        self.assertEqual("\n".join(got.rows) + "\n", self.named(PAGE))
        self.assertEqual([a["href"] for t, a in got.tags if t == "a"], ["#S1", "#S2"])
        self.assertEqual([a["class"] for t, a in got.tags if t == "span" and a["class"].startswith("risk")], ["risk-high", "risk-low"] * 2)

    def test_words_of_the_tool_stay_under_details(self):
        result = self.small()
        self.tour["stops"].append(dict(self.tour["stops"][1], id="S3", hunks=["a.py#1", "no.py#1"]))
        self.tour["stops"][1]["hunks"] = ["a.py#1"]
        for one in (result, check(self.repo, self.tour)):
            for page in (render_md.render(one), "\n".join(Words(render_html.render(one)).rows)):
                before, after = re.split(r"(?m)^(?:## )?Details$", page)
                self.assertNotRegex(before, r"(?i)hunk|claimed|yields|source: |\bREADY\b|lines (\d+)-\1\b")
                self.assertRegex(after, "source: worktree(.|\n)*hunks claimed")
        self.assertIn("already shown in S1", before)
        self.assertIn("E-HUNK-UNKNOWN", after)

    def test_a_long_first_sentence_is_cut_in_the_list_only(self):
        self.small()
        self.tour["stops"][1]["story"] = "word " * 50 + "end. More."
        page = render_md.render(check(self.repo, self.tour))
        self.assertIn("(#s2), low risk: " + ("word " * 50)[:157] + "...\n", page)
        self.assertIn("\n" + "word " * 50 + "end. More.\n", page)

    def test_each_risk_has_a_colour_that_reads_well_in_light_and_dark(self):
        light, dark = render_html.CSS.split("@media (prefers-color-scheme: dark) {", 1)

        def bright(value):
            parts = [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            return sum(w * (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4) for w, c in zip((0.2126, 0.7152, 0.0722), parts))
        for css in (light, dark):
            ground = re.search(r"body \{[^}]*background: (#[0-9a-f]{6})", css).group(1)
            colours = [re.search(r"\.risk-%s \{ color: (#[0-9a-f]{6}); \}" % risk, css).group(1) for risk in ("high", "medium", "low")]
            self.assertEqual(len(set(colours)), 3)
            for colour in colours:
                high, low = sorted((bright(colour), bright(ground)), reverse=True)
                self.assertGreaterEqual((high + 0.05) / (low + 0.05), 4.5, colour)


if __name__ == "__main__":
    unittest.main()
