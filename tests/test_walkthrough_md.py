import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from kumite_walkthrough import model, render_md, term  # noqa: E402
from test_walkthrough_gaps import change, check, tour_of  # noqa: E402

SECRET = "s3cr3t" + "-value"
LONG = "Ab1" * 13
SITE = "https://" + "e.test/"
HOSTILE = ('"><script>alert(1)</script>', "' onload='x", "</title></style><img src=x>", "<!--", "]]><![CDATA[", "&lt;b&gt;&#60;",
           "``````", "~~~", "# Heading", "   - item", "1. one", "2) two", "+ x", "===", ":--", "> quote", "| a | b |", "a\\", "x ##",
           "[x](javascript:alert(1))", "![x](" + SITE + ")", "[x]: " + SITE, "<" + SITE + ">", SITE + "bare", "www." + "e.test", "*a* _b_ $c$",
           "\u202eb\u2028c")


# What stands after the break in a finding, each beside a harmless twin.
SECOND = (("# Heading", "Heading"), ("- item", "item"), ("> quote", "quote"), ("| a | b |", "a, b"), ("```", "code"), ("```sh", "sh"),
          ("<script>alert(1)</script>", "script alert"), ("</div>", "div"), ("---", "rule"), ("===", "rule"), ("1. one", "one"),
          ("[x](" + SITE + ")", "x"), (SITE + "bare", "bare"), ("    code", "code"), ("&lt;b&gt;", "b"), ("##", "end"), ("\\", "end"))
BREAKS = ("\n", "\r", "\r\n", "\u2028", "\u2029", "\n\n", "\n\t", "\t\n")


def finding_texts(case):
    """(text of a finding, what a reader must see of it, Result): each second line after each break, before and after more words."""
    repo, got = change(case, {"a.py": "1\n"}, {"a.py": "2\n"})
    first = check(repo, full(got))
    for pair in SECOND:
        for second in pair:
            for gap in BREAKS:
                for tail in ("", gap + "last"):
                    text = "One." + gap + second + tail
                    tour = full(got)
                    tour["findings"][0].pop("report")  # so the text ends the line
                    tour["findings"][0]["text"] = text
                    case.assertEqual(model.validate(tour), [])
                    seen = re.sub("[\n\r\u2028\u2029]+", " ", text).replace("\t", "    ")
                    yield text, seen, first._replace(tour=tour)


def full(got, text=None, leave=()):
    """A tour with every field in use. text: what stands in each field of free text, else its own words."""
    def say(words):
        return words if text is None else text

    def tell(words):  # a field that may hold more than one line
        return words if text is None else "x\x1b[2J\n    %s\n\n%s" % (text, text)
    ids = [i for i in got.ids if i not in leave]
    first = dict(id="S1", heading=say("The heading"), story=tell("The story."), goal=say("Who wins?"), risk="high", risk_reason=tell("The reason"), hunks=ids,
                 part_ids=["P2"], check_by_hand=[tell("Look here")], finding_ids=["F1", "F2"],
                 example={"given": tell("an input"), "yields": tell("an output"), "before": tell("it failed"), "now": tell("it works")},
                 see_also=[{"title": say("The title"), "href": SITE + "a_(b)?c=<\"`\\>&copy;"}])
    path = next(h.path for h in got.hunks if h.id in ids)
    return tour_of(
        got, title=say("The tour"), summary=tell("The summary."), stops=[first],
        parts=[{"id": "P1", "name": say("one part")}, {"id": "P2", "name": say("two part")}],
        ties=[{"from": "P1", "to": "P2", "note": say("calls")}, {"from": "P2", "to": "P1"}],
        findings=[{"id": "F1", "level": "important", "state": "open", "text": tell("The finding"), "path": path, "report": "r/" + say("one.txt")},
                  {"id": "F2", "level": "nit", "state": "closed", "text": tell("Done"), "path": path, "line": 1, "side": "old"}],
        after_merge=[{"run": say("first --now"), "stop": "S1"}], after_merge_source="r/" + say("brief.txt"))


def outside(page):
    """The page without its fences and its indented blocks, by the rules of markdown, and the content of the fences."""
    text, inside, ticks = [], [], None
    for line in page.split("\n"):
        if ticks:
            if re.fullmatch(" {0,3}`{%d,} *" % ticks, line):
                ticks = None
            else:
                inside.append(line)
        elif re.match("```+(sh|diff)$", line):
            ticks = line.count("`")
        elif not line.startswith("    "):
            text.append(line)
    assert ticks is None, "a fence is open at the end"
    return text, inside


def table_holds(case, page, heading):
    """The approval table is a head, a rule and one row of five cells, and the heading reads as the same text in the second."""
    rows = [x for x in outside(page)[0] if x.startswith("|")]
    case.assertEqual(rows[:2], ["| stop | heading | risk | files | open findings |", "|" + " --- |" * 5])
    case.assertEqual(len(rows), 3)
    bare = re.sub(r"\\.", "x", rows[2])
    case.assertEqual(bare.count("|"), 6, rows[2])
    case.assertNotRegex(bare, r"[`*_\[\]<>~$&\\]|://|www\.")
    cell = rows[2].split(" | ")[1]
    case.assertEqual(re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", cell), heading.strip(" "))


class MarkdownTests(unittest.TestCase):
    def page(self, before, after, **more):
        repo, got = change(self, before, after)
        return render_md.render(check(repo, dict(full(got), **more)))

    def order(self, page, wanted):
        at = -1
        for part in wanted:
            self.assertIn(part, page[at + 1:])
            at = page.index(part, at + 1)

    def test_sections_order(self):
        repo, got = change(self, {"a.py": "one\n", "b.py": "old\n"}, {"a.py": "token = " + SECRET + "\n", "b.py": "token = " + SECRET + "\n"})
        page = render_md.render(check(repo, full(got, leave=("b.py#1",))))
        self.order(page, [
            "# The tour\n", "\nThe summary.\n", "\n2 lines hold masked values\n", "\n    ┌", "\n**Not complete: the check found 1 problem, listed under Details**\n",
            "\n## Not covered\n", "\n### b.py#1\n", "\n+token = ***\n", "\n## Stops\n\n- [S1: The heading](#s1), high risk: Who wins?\n",
            '\n<a id="s1"></a>\n\n## S1: The heading\n', "\nRisk: high. The reason\n", "\nAfter this stop you can answer: Who wins?\n",
            "\nThe story.\n", "\nParts: two part\n", "\n### Example\n\nan input\n", "\n### Result\n\nan output\n", "\n### Before\n\nit failed\n", "\n### Now\n\nit works\n",
            "\n### The code\n", "\n### a.py#1\n\n```diff\n@@ -1 +1 @@\n-one\n+token = ***\n```\n", "\n### See also\n", "\n### Findings\n",
            "\n- F1, important, open (a.py): The finding; report: r/one.txt\n- F2, nit, closed (a.py:1, before the change): Done\n",
            "\n### Check by hand\n\n- Look here\n", "\n### After merge\n\n```sh\n# 1 of 1\nfirst --now\n```\n",
            "\n## Approval\n", "\n### Open findings\n\n- F1, important, in S1\n", "\n### Check before approving\n", "\n### After merge\n", "\ncopied from r/brief.txt\n",
            "\n```sh\n# 1 of 1, S1\nfirst --now\n```\n", "\n## Details\n", "\n### Problems\n\n- E-HUNK-UNCLAIMED b.py#1: no stop claims this hunk\n"])
        self.assertTrue(page.endswith("no stop claims this hunk\n"))
        self.assertEqual(page.count("┌"), 2)  # two parts, drawn once

    def test_focus_lines_stand_before_the_code(self):
        repo, got = change(self, {"a.py": "1\n", "x_*y.py": "1\n2\n"}, {"a.py": "2\n", "x_*y.py": "1\n3\n"})
        tour = full(got)
        self.assertNotIn("Look at", render_md.render(check(repo, tour)))
        tour["stops"][0]["focus"] = [{"path": "a.py", "side": "old", "first": 1, "last": 1}, {"path": "x_*y.py", "side": "new", "first": 1, "last": 2}]
        self.assertIn("\n\n### The code\n\n- Look at a.py, line 1, old side\n- Look at x\\_\\*y.py, lines 1-2, new side\n\n### a.py#1\n",
                      render_md.render(check(repo, tour)))

    def test_no_document_after_an_early_error(self):
        repo, got = change(self, {"a.py": "one\n"}, {"a.py": "two\n"})
        for bad in (dict(title=""), dict(diff_sha256="0" * 64), dict(masked_paths=["b.py"])):
            with self.assertRaises(ValueError):
                render_md.render(check(repo, dict(full(got), **bad)))

    def test_fence_length_min_three_and_longer_than_content(self):
        for content, ticks in (("run", 3), ("a ``` b", 4), ("``````", 7)):
            lines = render_md.fence("sh", ["x", content]).split("\n")
            self.assertEqual((lines[0], lines[-1]), ("`" * ticks + "sh", "`" * ticks))
        page = self.page({"a.md": "x\n"}, {"a.md": "````\n# no heading\n"})
        self.assertIn("\n`````diff\n@@ -1 +1,2 @@\n-x\n+````\n+# no heading\n`````\n", page)

    def test_tour_text_cannot_add_markup(self):
        for text, want in (("<b> & [x](" + SITE + ")", "\\<b\\> \\& \\[x\\](https\\://e.test/)"), ("``````", "\\`" * 6), ("a_b *c* ~d~ $e$ | \\", "a\\_b \\*c\\* \\~d\\~ \\$e\\$ \\| \\\\"),
                           ("x\n===\n---\n+ y\n:-:\n# z", "x\n\\===\n\\---\n\\+ y\n\\:-:\n\\# z"), ("www." + "e.test", "www\\.e.test"),
                           ("C ##", "C \\##"), ("a.py#1", "a.py#1"), ("12) x", "12\\) x")):
            self.assertEqual(render_md.escape(text), want)

    def test_indented_block_markers_are_text(self):
        self.assertEqual(render_md.escape("  # Heading\n   - item\n 1. one\n    code\t"), "\\# Heading\n\\- item\n1\\. one\ncode")

    def test_hostile_text_in_every_field_stays_text(self):
        for text, result in hostile(self, {"a.md": "\n".join(HOSTILE) + "\n", "`<b>` [x](y) ``` | $z$.md": "y\n", "# h\n- i.md": "z\n"}):
            with self.subTest(text):
                page = render_md.render(result)
                self.assertNotRegex(page, "[\x00-\x09\x0b-\x1f\u202e\u2028]")
                kept, inside = outside(page)
                self.assertTrue(all(re.match("[-+ @#]", x) or x == term.show(text, "command")[0] for x in inside), inside)
                for line in kept:
                    if line == '<a id="s1"></a>':  # the one line of markup of its own
                        continue
                    bare = re.sub(r"\\.", "x", line)  # an escaped mark is a letter like any other
                    if re.match(r"\|.*\|$", bare):
                        self.assertEqual(bare.count("|"), 3)
                        bare = bare.replace("|", "").replace("---", "")
                    # the one link: its address holds nothing that could end it
                    bare = re.sub(r"^- \[(.*)\]\(https://e\.test/a_%28b%29\?c=%3C%22%60%5C%3E&amp;copy;\)", r"\1", bare)
                    bare = re.sub(r"^- \[(.*)\]\(#s1\), high risk: ", r"\1", bare)
                    bare = re.sub(r"^(#{1,3} |- )|^\*\*|\*\*$", "", bare)
                    self.assertNotRegex(bare, r"[`*_\[\]<>|~$&]|://|www\.|^(#|[-+=] |=|:-|[0-9]+[.)])", line)
                # title; Not covered and its hunk; Stops; S1 and its 9 parts; its 2 hunks; approval 4; Details and Problems
                self.assertEqual(len([x for x in kept if re.match("#+ ", x)]), 1 + 2 + 1 + 10 + 2 + 4 + 2)

    def test_a_hostile_heading_stays_one_cell_of_the_approval_table(self):
        for text, result in hostile(self, {"a.md": "y\n", "b.md": "z\n"}):
            with self.subTest(text):
                heading = term.show(result.tour["stops"][0]["heading"], "line")[0]
                table_holds(self, render_md.render_approval(result), heading)

    def test_a_line_break_in_a_finding_is_a_space_and_adds_no_markup(self):
        shapes = set()
        for text, seen, result in finding_texts(self):
            with self.subTest(text):
                page = render_md.render(result)
                row = [x for x in page.split("\n") if x.startswith("- F1, important, open")]
                self.assertEqual(len(row), 1)
                head, said = row[0][2:].split(": ", 1)
                self.assertEqual(head, "F1, important, open (a.py)")
                self.assertEqual(re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", said), seen.rstrip(" "))
                self.assertNotRegex(re.sub(r"\\.", "x", said), r"[`*_\[\]<>|~$&]|://|www\.| #+$|\\")
                shapes.add(page.replace(row[0], ""))
        self.assertEqual(len(shapes), 1)  # nothing outside that one row changes

    def test_a_backslash_and_n_of_the_writer_stay_in_a_finding(self):
        repo, got = change(self, {"a.py": "1\n"}, {"a.py": "2\n"})
        tour = full(got)
        tour["findings"][0]["text"] = "Prints \\n and \\r\nas text"
        self.assertIn(": Prints \\\\n and \\\\r as text; report: r/one.txt\n", render_md.render(check(repo, tour)))

    def test_escaped_text_reads_as_the_same_text(self):
        for text in HOSTILE:
            self.assertEqual(re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", render_md.escape(text)), text.strip(" "))

    def test_href_with_parens_is_percent_encoded(self):
        page = self.page({"a.py": "1\n"}, {"a.py": "2\n"})
        self.assertIn("\n- [The title](https://e.test/a_%28b%29?c=%3C%22%60%5C%3E&amp;copy;) https\\://e.test/a\\_(b)?c=\\<\"\\`\\\\\\>\\&copy;\n", page)

    def test_an_address_with_a_secret_is_no_link(self):
        repo, got = change(self, {"a.py": "1\n"}, {"a.py": "2\n"})
        tour = full(got)
        tour["stops"][0]["see_also"] = [{"title": "t", "href": "https://" + "me:" + SECRET + "@e.test/"}]
        self.assertIn("\n- t https\\://me:\\*\\*\\*@e.test/\n", render_md.render(check(repo, tour)))

    def test_problems_and_not_covered_sections(self):
        repo, got = change(self, {"a.py": "1\n", "b.py": "1\n"}, {"a.py": "2\n", "b.py": "2\n"})
        tour = full(got, leave=("b.py#1",))
        tour["stops"][0]["hunks"].append("no.py#1")
        page = render_md.render(check(repo, tour))
        rest, problems = page.split("## Not covered\n")[1].split("### Problems\n")
        uncovered, _ = rest.split("\n## Stops\n")
        self.assertIn("no.py#1", problems)
        self.assertNotIn("no.py#1", rest)
        self.assertIn("### b.py#1\n\n```diff\n@@ -1 +1 @@\n-1\n+2\n```\n", uncovered)

    def test_a_hunk_claimed_twice_is_shown_once(self):
        repo, got = change(self, {"a.py": "1\n"}, {"a.py": "2\n"})
        tour = full(got)
        tour["stops"].append(dict(tour["stops"][0], id="S2", finding_ids=[]))
        one, two = render_md.render(check(repo, tour)).split("## S2: ")
        self.assertIn("### a.py#1\n\n```diff\n", one)
        stop, _ = two.split("\n## Approval\n")
        self.assertIn("\n### a.py#1\n\nalready shown in S1\n", stop)
        self.assertNotIn("```diff", two)

    def test_what_git_did_not_look_at_is_a_notice_without_errors(self):
        def blind(repo):
            repo.git("update-index", "--assume-unchanged", "b.py")
        page = self.page({"a.py": "1\n", "b.py": "1\n"}, {"a.py": "2\n", "m": blind})
        self.assertIn("\nnot compared: b.py (marked", page)
        self.assertNotIn("Not covered", page)
        self.assertIn("**Not complete: 1 blocker", page)

    def test_secret_literal_is_absent(self):
        page = self.page(*secret_change(), **secret_fields())
        for value in (SECRET, LONG, "hidden" + "-one", "hidden" + "-two"):
            self.assertNotIn(value, page)
        for line in ("masked: +1 -1 lines (masked\\_paths)", "masked: +1 -0 lines (secret file name)",
                     "2 pieces of the change are not shown, because of the name of their file or masked\\_paths"):
            self.assertIn("\n" + line + "\n", page)
        # title, summary, name of a part, diff line
        self.assertIn("\n4 lines hold masked values\n", page)


def hostile(case, after):
    """(text, Result) for each text of HOSTILE in every field, with one hunk that no stop claims; then for all of them
    in one story, where the errors name what the check took for files."""
    repo, got = change(case, {"a.md": "x\n", "a.py": "x\n"}, after)
    leave = (got.ids[0],)
    first = check(repo, full(got, leave=leave))
    case.assertEqual(first.stage, 5)
    for text in HOSTILE:
        tour = full(got, text, leave)
        case.assertEqual(model.validate(tour), [])
        yield text, first._replace(tour=tour)
    tour = full(got, "x", leave)
    tour["stops"][0]["story"] = "\n".join(("`b/<i>[x](y)|z.md`",) + HOSTILE)
    last = check(repo, tour)
    case.assertIn("b/<i>[x](y)|z.md is not a file", "".join(e.text for e in last.errors))
    yield "x", last


def secret_change():
    return ({"a.py": "x\n", "conf.txt": "x\n"},
            {"a.py": 'api_key = "' + SECRET + '"\n', "conf.txt": "hidden" + "-one\n", ".env": "hidden" + "-two\n"})


def secret_fields():
    return dict(masked_paths=["conf.txt"], title=LONG, summary=LONG, ties=[],
                parts=[{"id": "P1", "name": LONG}, {"id": "P2", "name": "b"}])


if __name__ == "__main__":
    unittest.main()
