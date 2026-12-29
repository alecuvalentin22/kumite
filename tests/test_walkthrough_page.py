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
from kumite_walkthrough import approval, mask, render_html, render_md, viewer_curses, viewer_plain  # noqa: E402
from test_walkthrough_gaps import change, check, tour_of  # noqa: E402
from test_walkthrough_md import outside  # noqa: E402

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
- [S2: The rest](#s2), low risk: A name, e.g. x, is y.…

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
A name, e.g. x, is y.…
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

TOKENS = ("Ab1" * 14, "Xy2" * 14)
# What b7dbaa0 showed of these texts, written down from a run of it: what is shown must stay the same.
# The stand-ins keep the leak scan of the repository quiet.
STANDS_FOR = {"TOKEN1": TOKENS[0], "TOKEN2": TOKENS[1], "DASHES": "-" * 5, "(at)": "@"}
SHOWN_BEFORE = (
    ('text', 'One.\nDASHESBEGIN PRIVATE KEYDASHES\nMIIabc\nDASHESEND PRIVATE KEYDASHES\nLast.',
     'One.\n***\n***\n***\nLast.'),
    ('text', 'One.\nDASHESBEGIN\rPRIVATE KEYDASHES\nMIIabc\nDASHESEND PRIVATE KEYDASHES\nLast.',
     'One.\n***\n***\n***\nLast.'),
    ('text', 'One.\nDASHESBEGIN\u2028PRIVATE KEYDASHES\nMIIabc\nDASHESEND PRIVATE KEYDASHES\nLast.',
     'One.\n***\n***\n***\nLast.'),
    ('text', 'One.\nDASHESBEGIN\u2029PRIVATE KEYDASHES\nMIIabc\nDASHESEND PRIVATE KEYDASHES\nLast.',
     'One.\n***\n***\n***\nLast.'),
    ('text', 'One.\nDASHESBEGIN\r\nPRIVATE KEYDASHES\nMIIabc\nDASHESEND PRIVATE KEYDASHES\nLast.',
     'One.\nDASHESBEGIN\r\nPRIVATE KEYDASHES\nMIIabc\nDASHESEND PRIVATE KEYDASHES\nLast.'),
    ('text', 'One.\nDASHESBEGIN\nPRIVATE KEYDASHES\nMIIabc\nDASHESEND PRIVATE KEYDASHES\nLast.',
     'One.\nDASHESBEGIN\nPRIVATE KEYDASHES\nMIIabc\nDASHESEND PRIVATE KEYDASHES\nLast.'),
    ('text', 'DASHESBEGIN RSA PRIVATE KEYDASHES\nMIIabc\nDASHESEND RSA PRIVATE KEYDASHES\nLast.',
     '***\n***\n***\nLast.'),
    ('text', 'DASHESBEGIN RSA PRIVATE KEYDASHES\rMIIabc\rDASHESEND RSA PRIVATE KEYDASHES\rLast.',
     '***'),
    ('text', 'DASHESBEGIN RSA PRIVATE KEYDASHES\r\nMIIabc\r\nDASHESEND RSA PRIVATE KEYDASHES\r\nLast.',
     '***\n***\n***\nLast.'),
    ('text', 'DASHESBEGIN RSA PRIVATE KEYDASHES\u2028MIIabc\u2028DASHESEND RSA PRIVATE KEYDASHES\u2028Last.',
     '***'),
    ('text', 'DASHESBEGIN RSA PRIVATE KEYDASHES\u2029MIIabc\u2029DASHESEND RSA PRIVATE KEYDASHES\u2029Last.',
     '***'),
    ('text', 'DASHESBEGIN PRIVATE KEYDASHES\nMIIabc\u2028DASHESEND\nLast.',
     '***\n***\nLast.'),
    ('text', 'DASHESBEGIN PRIVATE KEYDASHES\nMIIabc\n\nMIIdef',
     '***\n***\n***\n***'),
    ('text', 'send Bearer abcdefgh1\u2028and basic abcdefgh1\rnow',
     'send Bearer ***\u2028and basic ***\rnow'),
    ('text', 'see https://me:pass(at)e.test/\u2029and https://me:p/w(at)e.test/',
     'see https://me:***(at)e.test/\u2029and https://me:***(at)e.test/'),
    ('text', 'a TOKEN1\u2028TOKEN2\rTOKEN1\r\nTOKEN2\nb',
     'a ***\u2028***\r***\r\n***\nb'),
    ('text', 'the password: is checked first',
     'the password: is checked first'),
    ('command', 'DASHESBEGIN\u2028PRIVATE KEYDASHES\u2029MIIabc',
     '***'),
    ('command', 'tool --password "one\u2028two" next',
     'tool --password *** next'),
    ('command', 'tool --password\u2028pass-one next',
     'tool --password\u2028*** next'),
    ('command', "PASSWORD='one\u2029two\u2028three' tool TOKEN1\u2028TOKEN2",
     'PASSWORD=*** tool ***\u2028***'),
    ('command', 'tool --password $PASSWORD --at=TOKEN1',
     'tool --password $PASSWORD --at=***'),
    ('command', 'get https://me:pass(at)e.test/\u2028Bearer abcdefgh1',
     'get https://me:***(at)e.test/\u2028Bearer ***'),
)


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
        self.assertIn("(#s2), low risk: " + ("word " * 50)[:159] + "…\n", page)
        self.assertIn("\n" + "word " * 50 + "end. More.\n", page)

    def in_the_list(self, want, **fields):
        """The one line of the second stop in the list of both documents, when the stop has these fields."""
        self.tour["stops"][1].update(fields)
        result = check(self.repo, self.tour)
        self.assertIn("(#s2), low risk: " + want + "\n", render_md.render(result))
        self.assertIn("S2: The rest low risk\n" + want + "\n", self.words(result))

    def test_the_first_sentence_goes_over_a_line_end_and_not_over_an_empty_line(self):
        self.small()
        for story, want in (("Allow writes\nonly in staging. More.", "Allow writes only in staging.…"), ("Allow writes\n  only\nin staging", "Allow writes only in staging"),
                            ("No end here\n\nNext part.", "No end here…"), ("word\n" * 31 + "lasts.", ("word " * 31 + "last") + "…")):
            with self.subTest(story):
                self.in_the_list(want, story=story)

    def test_a_line_end_of_two_characters_is_one_line_end_of_a_story(self):
        self.small()
        for gap in ("\n", "\r\n"):
            with self.subTest(ascii(gap)):
                self.in_the_list("Allow writes only in staging.", story="Allow writes%sonly in staging." % gap)
                for name, page in self.outputs(check(self.repo, self.tour)).items():
                    if name in ("markdown", "page", "plain", "full"):
                        self.assertRegex(page, r"(?m)^ *Allow writes\n *only in staging\.$", name)
                self.in_the_list("Allow writes…", story="Allow writes%sOnly in staging." % (gap * 2))

    def test_a_first_sentence_that_is_not_the_whole_story_says_so(self):
        self.small()
        for story, want in (("Allow writes in the U.S.\nVirgin Islands only.", "Allow writes in the U.S.…"), ("One sentence, no more.", "One sentence, no more."),
                            ("One sentence.\n", "One sentence."), ("One. Two.", "One.…"), ("One.\n\nTwo.", "One.…"),
                            ("x" * 159 + ".", "x" * 159 + "."), ("x" * 160 + ".", "x" * 159 + "…"), ("x" * 159 + ". More.", "x" * 159 + "…")):
            with self.subTest(story):
                self.in_the_list(want, story=story)

    def test_a_goal_stands_whole_in_the_list(self):
        self.small()
        for goal in ("x" * 160 + "?", "x" * 199 + "?", "Is it so in the U.S. Virgin Islands? And here?"):
            with self.subTest(goal):
                self.in_the_list(goal, goal=goal)

    def test_spaces_inside_a_line_stay_in_the_first_sentence(self):
        self.small()
        for story, want in (('Replace "a  b" with "a b".', 'Replace "a  b" with "a b".'), ("Not a\tb\nbut c.", "Not a    b but c.")):
            with self.subTest(story):
                self.in_the_list(want, story=story)

    @staticmethod
    def words(result):
        return "\n".join(Words(render_html.render(result)).rows) + "\n"

    def outputs(self, result):
        """{name: text} of both documents, the approval command and every screen of both viewers."""
        plain, full = viewer_plain.Pages(result), viewer_curses.Screens(result)
        text = lambda rows: "\n".join(row.text for row in rows) + "\n"  # noqa: E731
        return {"markdown": render_md.render(result), "page": self.words(result), "approval": render_md.render_approval(result),
                "plain": "\n".join(plain.top + sum(plain.stops, [])) + "\n", "plain approval": "\n".join(plain.approval) + "\n",
                "full": text(sum(full.diff + full.text, [])), "full approval": text(full.on_approval), "full gaps": text(full.on_gaps)}

    def approval_part(self, name, result):
        """(what stands before the part Approval, that part up to Details), cut at the real headings of the output."""
        page = self.outputs(result)[name]
        if name in ("plain approval", "full approval"):  # a screen of its own, with no heading Approval by design: its known parts in their order
            known = [approval.status(result), "stop | heading | risk | files | open findings", approval.LOOSE, "Check before approving", "After merge"]
            rows = page.split("\n")
            self.assertNotIn("Approval", rows)
            self.assertEqual([row for row in rows if row in known], known, name)
            return page.split(known[1] + "\n")
        want = ["Approval"] if name == "approval" else ["Approval", "Details"]
        if name == "page":
            opened, found = [], []  # where an h2 begins in the rows; (where it begins, its rows)

            class Headings(Words):  # only a tag that the parser sees counts, not the same text in a comment
                def handle_starttag(self, tag, attrs):
                    super().handle_starttag(tag, attrs)
                    if tag == "h2":
                        self.end()
                        opened.append(len(self.rows))

                def handle_endtag(self, tag):
                    super().handle_endtag(tag)
                    if tag == "h2" and opened:
                        at = opened.pop()
                        found.append((at, self.rows[at:]))

            rows = Headings(render_html.render(result)).rows
            found = [(at, text[0]) for at, text in found if text in (["Approval"], ["Details"])]
            self.assertEqual([text for _, text in found], want, name)
            cuts = [at for at, _ in found] + [len(rows)]
            return ["\n".join(part) + "\n" for part in (rows[:cuts[0]], rows[cuts[0] + 1:cuts[1]])]
        heading = "(?m)^## (Approval|Details)$"
        text = re.sub(r"(?s)(?<!\\)<!--.*?-->", "<>", "\n".join(outside(page)[0]))  # what stands in a comment does not count
        self.assertNotRegex(text, "(?m)^ {0,3}(```|~~~|<!--)")  # a fence that `outside` does not take out, or a comment with no end
        self.assertEqual(re.findall(heading, text), want, name)
        parts = re.split(heading, page)
        self.assertEqual(parts[1::2], want, name)
        return parts[0], parts[2]

    def statuses(self, result, want):
        """The status of both documents, at each place where it stands."""
        self.assertEqual(set(re.findall(r"(?m)^\*\*(.*)\*\*$", render_md.render(result))), {want})
        self.assertEqual(set(re.findall(r'<p class="status">(.*)</p>', render_html.render(result))), {want})

    def test_a_finding_of_no_stop_is_shown_at_the_approval_part_everywhere(self):
        self.small()
        self.tour["findings"] += [{"id": "F2", "level": "important", "state": "open", "text": "Lost\none.", "path": "b.py", "line": 1},
                                  {"id": "F3", "level": "nit", "state": "closed", "text": "Old one."}]
        self.tour["stops"][0]["finding_ids"] = []
        result = check(self.repo, self.tour)
        self.assertEqual({e.code for e in result.errors}, {"E-FINDING"})
        lines = ["F1, nit, open (a.py:1): A long name.", "F2, important, open (b.py:1): Lost one.", "F3, nit, closed: Old one."]
        for name in self.outputs(result):
            if name in ("plain", "full", "full gaps"):  # the approval part has a screen of its own there
                continue
            with self.subTest(name):
                mark = "" if name == "page" else "- "
                before, part = (text.replace("\n\n", "\n") for text in self.approval_part(name, result))
                for line in [approval.LOOSE] + lines:
                    self.assertNotIn(line, before)
                self.assertNotRegex(before, r"(?m)^\W*F[123]\b")  # also not in its short form, with or without the mark of a list
                self.assertIn("Findings that belong to no stop\n" + "".join(mark + line + "\n" for line in lines), part)
        self.assertIn("\n### Open findings\n\n- F1, nit, in no stop\n- F2, important, in no stop\n\n", self.approval_part("markdown", result)[1])
        self.assertIn("\nOpen findings\nF1, nit, in no stop\nF2, important, in no stop\n", self.approval_part("page", result)[1])
        for page in self.outputs(self.small()).values():
            self.assertNotIn("no stop", page)

    def test_a_masked_line_is_counted_once_in_every_output(self):
        secret, other = TOKENS
        found = {"id": "F1", "level": "nit", "state": "open", "text": secret}
        # (the change to the tour, the lines masked in documents and viewers, those in the output of approval); None: no count is
        # asked for, for a break other than \n is not counted apart, but no token may show
        cases = (("heading", dict(heading=secret), 1, 1), ("goal", dict(goal=secret), 1, 0), ("risk_reason", dict(risk_reason=secret), 1, 1),
                 ("a low risk", dict(risk="low", risk_reason=secret), 1, 0), ("check_by_hand", dict(check_by_hand=[secret]), 1, 1),
                 ("story", dict(story=secret + ".\n" + other), 2, 0), ("the same token twice", dict(story=secret + ".\n" + secret), 2, 0),
                 ("a finding over '\\n'", dict(gap="\n"), 2, 0),
                 *(("a finding over %a" % gap, dict(gap=gap), None, None) for gap in ("\r", "\r\n", "\u2028", "\u2029")),
                 *(("a heading over %a" % gap, dict(heading=secret + gap + other), None, None) for gap in ("\u2028", "\u2029")),
                 *(("a command over %a" % gap, dict(run="count " + secret + gap + other), None, None) for gap in ("\u2028", "\u2029")),
                 ("a command", dict(run="count " + secret), 1, 1), ("a command with a value over a break", dict(run='count --token "%s\u2028%s"' % TOKENS), None, None),
                 ("heading and goal", dict(heading=secret, goal=other), 2, 1), ("heading and the same goal", dict(heading=secret, goal=secret), 2, 1),
                 ("a finding", dict(), 1, 0), ("a finding of two stops", dict(), 1, 0), ("a finding of no stop", dict(finding_ids=[]), 1, 1))
        for name, more, whole, short in cases:
            with self.subTest(name):
                self.small()
                gap, run = more.pop("gap", None), more.pop("run", None)
                self.tour["stops"][0].update(more)
                if "finding" in name:
                    self.tour["findings"] = [dict(found, text=secret + gap + other) if gap else found]
                if run:
                    self.tour["after_merge"][0]["run"] = run
                if "two" in name:
                    self.tour["stops"][1]["finding_ids"] = ["F1"]
                result = check(self.repo, self.tour)
                pages = self.outputs(result)
                said = {key: re.findall(r"(?m)^([0-9]+) lines hold masked values$", page) for key, page in pages.items()}
                for key, page in pages.items():
                    for token in TOKENS:
                        self.assertNotIn(token, page, key)
                if whole is None:
                    continue
                want = dict.fromkeys(("markdown", "page", "plain", "full", "full gaps"), [str(whole)])
                want.update(dict.fromkeys(("approval", "plain approval", "full approval"), [str(short)] * bool(short)))
                self.assertEqual(said, want)  # every output that there is

    def test_what_was_masked_before_is_masked_the_same_now(self):
        for kind, value, want in SHOWN_BEFORE:
            with self.subTest(kind + " " + ascii(value)):
                for word, meant in STANDS_FOR.items():
                    value, want = value.replace(word, meant), want.replace(word, meant)
                self.assertEqual({"text": mask.text, "command": mask.command}[kind](value)[0], want)

    def test_a_key_whose_first_line_is_broken_shows_in_no_output(self):
        for gap in (" ", "\r", "\u2028", "\u2029"):
            key = "-----BEGIN%sPRIVATE KEY-----\nMIIabc\n-----END PRIVATE KEY-----" % gap
            with self.subTest(ascii(gap)):
                self.small()
                self.tour["stops"][0].update(story=key, risk_reason=key, check_by_hand=[key], example={"given": key, "yields": key})
                self.tour.update(summary=key, findings=[dict(self.tour["findings"][0], text=key), {"id": "F2", "level": "nit", "state": "open", "text": key}])
                result = check(self.repo, self.tour)
                self.assertEqual({e.code for e in result.errors}, {"E-FINDING"})
                for name, page in self.outputs(result).items():
                    self.assertNotRegex(page, "MIIabc|BEGIN|PRIVATE KEY", name)

    def test_more_problems_than_the_list_holds_are_said_as_they_are_shown(self):
        self.small()
        for count, want in ((200, "Not complete: the check found 200 problems, listed under Details"),
                            (201, "Not complete: the check found 201 problems; Details lists the first 200 and the count of the rest")):
            with self.subTest(count):
                self.tour["stops"][0]["hunks"] = ["a.py#1"] + ["no.py#%d" % n for n in range(1, count + 1)]
                result = check(self.repo, self.tour)
                self.assertEqual(len(result.errors), count)
                self.statuses(result, want)
                for page in (render_md.render(result), self.words(result)):
                    details = page[page.rindex("Details\n"):]
                    self.assertEqual((details.count("E-HUNK-UNKNOWN"), "... and 1 more" in details), (200, count == 201))

    def test_an_open_blocker_or_important_finding_is_not_complete(self):
        for levels, want in ((["blocker"], "1 blocker or important finding is open"), (["important"], "1 blocker or important finding is open"),
                             (["blocker", "important"], "2 blocker or important findings are open"), (["blocker", "nit"], "1 blocker or important finding is open")):
            with self.subTest(levels):
                self.small()
                self.tour["findings"] = [{"id": "F%d" % n, "level": level, "state": "open", "text": "t"} for n, level in enumerate(levels, 1)]
                self.tour["stops"][0]["finding_ids"] = [f["id"] for f in self.tour["findings"]]
                result = check(self.repo, self.tour)
                self.assertTrue(result.ok)
                self.statuses(result, "Not complete: " + want)

    def test_an_example_of_before_and_now_alone_is_shown_everywhere(self):
        self.small()
        self.tour["stops"][0]["example"] = {"before": "it was", "now": "it is"}
        del self.tour["stops"][1]["example"]
        result = check(self.repo, self.tour)
        self.assertTrue(result.ok)
        for name, page in self.outputs(result).items():
            if "approval" in name or "gaps" in name:
                continue
            with self.subTest(name):
                self.assertRegex(page, r"\n(### )?Before\n+ *it was\n+(### )?Now\n+ *it is\n")
                self.assertNotRegex(page, r"(?m)^(### )?(Example|Result)$")

    def test_a_file_that_was_not_compared_stands_in_the_status(self):
        for names, want in ((["c.py"], "1 file was not compared"), (["c.py", "d.py"], "2 files were not compared")):
            with self.subTest(names):
                repo, got = change(self, dict.fromkeys(["a.py"] + names, "1\n"),
                                   {"a.py": "2\n", "mark": lambda r: r.git("update-index", "--assume-unchanged", *names)})
                result = check(repo, tour_of(got))
                self.assertTrue(result.ready)
                self.statuses(result, "Complete: every compared piece of the change is explained; " + want)
                self.assertEqual(approval.status(result), "READY")

    def test_focus_without_a_known_hunk_has_its_heading(self):
        self.small()
        self.tour["stops"][0]["hunks"] = ["no.py#1"]
        self.assertIn("### The code\n\n- Look at a.py, line 1, new side\n", render_md.render(check(self.repo, self.tour)))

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
