"""The page of the walkthrough against the command itself: it names all of it, and nothing more."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import argparse
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import cli, describe  # noqa: E402

PAGE = (ROOT / "docs" / "walkthrough.md").read_text(encoding="utf-8")
FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")
CODE = re.compile(r"\bE-[A-Z]+(?:-[A-Z]+)*")
CALL = re.compile(r"tools/walkthrough\.py ([^`\n]+)")


def parser_flags():
    """{command: its long flags, --help left out}, from the parser. --status-dir is for the tool itself: it has no help
    text, and the page does not name it."""
    subs = next(a for a in cli.build_parser()._actions if isinstance(a, argparse._SubParsersAction))
    return {name: {o for a in p._actions for o in a.option_strings if o.startswith("--")} - {"--help", "--status-dir"}
            for name, p in subs.choices.items()}


def sections(page):
    """{command: text} of the ### parts of "Commands"."""
    body = page.split("\n## Commands\n", 1)[1].split("\n## ", 1)[0]
    parts = re.split(r"(?m)^### `(.+)`$", body)
    return dict(zip(parts[1::2], parts[2::2]))


def page_problems(page):
    """What the page lacks of the parser and of the error table, and what it names that neither has."""
    want, have, out = parser_flags(), sections(page), []
    out += ["command %s" % c for c in sorted(set(want) ^ set(have))]
    for name in set(want) & set(have):  # --repo stands once, above the commands
        out += ["%s %s" % (name, f) for f in sorted((want[name] - {"--repo"}) ^ set(FLAG.findall(have[name])))]
    known = set().union(*want.values()) | {"--help", "--password"}  # the second is an example under "Masking"
    out += ["flag %s" % f for f in sorted(known ^ set(FLAG.findall(page)))]
    rows = re.findall(r"(?m)^\| `(E-[A-Z-]+)` \| (.+) \|$", page)
    out += ["error row %s" % code for code, _ in sorted(set(describe.ERRORS) ^ set(rows))]
    out += ["error code %s" % c for c in sorted({c for c, _ in describe.ERRORS} ^ set(CODE.findall(page)))]
    return out + call_problems(page)


def call_problems(text):
    """Each command line of a text that names a command or a flag which the parser does not have."""
    want, out = parser_flags(), []
    for call in CALL.findall(text):
        name = call.split()[0]
        if name not in want or not set(FLAG.findall(call)) <= want[name]:
            out.append("call " + call)
    return out


class PageTests(unittest.TestCase):
    def test_the_page_names_all_of_the_command_and_nothing_else(self):
        self.assertEqual(page_problems(PAGE), [])

    def test_each_thing_that_is_missing_or_made_up_is_found(self):
        for old, new, found in (("### `check`", "### `prove`", "command prove"), ("`--commit C`", "`C`", "hunks --commit"),
                                ("| `--plain` |", "| `--fancy` |", "view --fancy"), ("has `--repo DIR`", "has a folder", "flag --repo"),
                                ("| `E-MASK` |", "| `E-MASKS` |", "error row E-MASK"), ("(`E-JSON`)", "(`E-JSN`)", "error code E-JSN"),
                                ("not one JSON object, or", "or", "error row E-JSON"),
                                ("walkthrough.py view tour.json\n", "walkthrough.py show tour.json\n", "call show tour.json")):
            with self.subTest(new=new):
                self.assertEqual(PAGE.count(old), 1)
                self.assertIn(found, page_problems(PAGE.replace(old, new)))

    def test_exit_codes_and_limits_are_on_the_page(self):
        self.assertEqual(re.findall(r"(?m)^\| ([0-9]) \| ", PAGE), ["0", "1", "2"])
        self.assertEqual(re.findall(r"(?m)^## .+$", PAGE)[-1], "## Not verified")
        limits = " ".join(PAGE.split("## Not verified", 1)[1].split())
        for phrase in ("Nothing was run on Windows.", "tmux 3.2 itself was not run", "the fixed corpus of the tests", "best effort",
                       "renamed to an ordinary name is shown under the new name"):
            self.assertIn(phrase, limits)
        for phrase in ("an answer that could not be given in full", "After SIGKILL nothing is cleaned up", "does not end within a second",
                       "by its full path", "refuses a path with a backslash", "are cut with `~`", "the first stays written"):
            self.assertIn(phrase, " ".join(PAGE.split()))

    def test_the_page_says_the_parts_of_a_document_in_their_order(self):
        # Wrong version: the parts of the old document, where the approval stood before the stops.
        wanted = ["the title", "the summary", "the diagram", "a list of the stops", "the stops", '"Approval"', '"Details"']

        def order(page):
            said, = re.findall(r"A document has (.*?\.) ", " ".join(page.split()))
            return re.findall("a list of the stops|the (?:title|summary|diagram|stops)|\"Approval\"|\"Details\"", said)
        self.assertEqual(order(PAGE), wanted)
        moved = PAGE.replace('each, the stops, "Approval", and', 'each, "Approval", the stops, and')
        self.assertNotEqual(moved, PAGE)
        self.assertNotEqual(order(moved), wanted)

    def test_the_page_says_the_order_and_the_status_of_a_document(self):
        page = " ".join(PAGE.split())
        for phrase in ("`Complete: every piece of the change is explained`", "a line that says that this approves nothing",
                       "`goal` is the question that the reader can answer after the stop", "the errors stand under \"Details\"",
                       "The one line is the `goal` of the stop, always whole.", "a line end (`\\n` or `\\r\\n`), with the spaces around it, becomes one space", "It ends with `…` whenever anything of the story is left out",
                       "`Complete` needs a passed check and no open `blocker` or `important` finding.", "When both hold and git was told not to look at a file",
                       "each counted once, however often it is shown. The number is a hint: a line break other than `\\n` is not counted apart."):
            self.assertIn(phrase, page)
        self.assertNotIn("the same text as the part \"Approval\"", page)

    def test_the_limits_of_speech_the_timer_and_the_demo_are_on_the_page(self):
        page = " ".join(PAGE.split())
        for phrase in ("Speech is there on macOS only, with its command `say`.", "Nobody has tried speech by ear.",
                       "but not on Windows: there only the full screen has a timer",
                       "It works only in a temporary folder that it made itself.", "it removes nothing, says where the folder is and ends with 2",
                       "on the screen for 5 seconds", "A tab is shown as four spaces", "It must not search the whole text for `READY`",
                       "so it is also read aloud"):
            self.assertIn(phrase, page)
        self.assertLessEqual({"view tour.json --speak", "view tour.json --plain --auto --auto-seconds 30", "demo"}, set(CALL.findall(PAGE)))


if __name__ == "__main__":
    unittest.main()
