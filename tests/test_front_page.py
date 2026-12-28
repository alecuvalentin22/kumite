"""The front page: its size, its example, its limits, and the links of it and of docs/reference.md."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from guard import claude, config  # noqa: E402

SIZE_CAP = 13 * 1000
ILLUSTRATION = "A shortened illustration, not a recording:"
REQUEST = "use kumite: add rate limiting to the login route"
PAGES = ("README.md", "docs/reference.md")
AGORA_RUN = ("over several days: hand-overs, accepts, progress notes and releases, sent by a small command-line client and not "
             "through the MCP tools. Decision requests and rulings went mostly outside Agora. No record of a run is published.")


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def flat(rel):
    return " ".join(read(rel).split())


def example(text):
    """The fenced block that holds the request, and the last line of text above it."""
    parts = text.split("```")
    for number in range(1, len(parts), 2):
        if REQUEST in parts[number]:
            return parts[number], parts[number - 1].strip().splitlines()[-1]
    raise AssertionError("no example block")


def without_code(text):
    return re.sub(r"```.*?```|`[^`\n]*`", "", text, flags=re.S)


def anchors(text):
    """The anchors that GitHub makes for the headings of a page."""
    heads = re.findall(r"^#+ (.+)$", re.sub(r"```.*?```", "", text, flags=re.S), re.M)
    return {re.sub(r"[^\w\- ]", "", head.lower()).replace(" ", "-") for head in heads}


def broken_links(rel, text):
    """The relative links and pictures of a page that lead to no file or to no heading."""
    text, broken = without_code(text), []
    for link in re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'(?:src|href)="([^"]+)"', text):
        if re.match(r"[a-z]+:", link):
            continue
        path, _, anchor = link.partition("#")
        target = (ROOT / rel).parent / path if path else ROOT / rel
        if not target.is_file() or (anchor and anchor not in anchors(target.read_text(encoding="utf-8"))):
            broken.append(link)
    return broken


def skill_rows(rel):
    table = read(rel).split("\n## What a lead can do\n", 1)[1].split("\n## ", 1)[0]
    return re.findall(r"^\| `([a-z-]+)` \|", table, re.M)


class FrontPageTests(unittest.TestCase):
    def test_the_readme_is_small(self):
        self.assertLessEqual(len((ROOT / "README.md").read_bytes()), SIZE_CAP)

    def test_the_line_above_the_example_says_that_it_is_no_recording(self):
        # Wrong version: the block with no such line, or with another text between the line and the block.
        self.assertEqual(example(read("README.md"))[1], ILLUSTRATION)

    def test_the_example_shows_the_steps_in_order(self):
        block = example(read("README.md"))[0]
        at = [block.find(step) for step in (REQUEST, "worktree:", "brief:", "check before:", "implementer ", "check after:", "reviewer ",
                                            "VERDICT: PASS", "stops before push", "[fillguard]")]
        self.assertNotIn(-1, at)
        self.assertEqual(at, sorted(at))

    def test_the_words_of_the_guard_are_those_of_the_code(self):
        # Wrong version: a warning in other words than the guard prints, or at a figure where it prints none.
        block = example(read("README.md"))[0]
        said = config.DEFAULT_WARN_TEXT.format(figure="{:,}".format(config.SPECS["warn_tokens"].default), source=claude.SOURCE, command="<command>")
        self.assertEqual([line.split("guard", 1)[1].strip() for line in block.splitlines() if "[fillguard]" in line], [said])

    def test_what_a_user_must_know_before_an_install_stands_on_the_front_page(self):
        text = flat("README.md")
        for phrase in ("Windows is not supported and not tested", "it stops before any push, apply or deploy", "It is not a sandbox",
                       "For small work use one quick lane", "**Copilot CLI** is experimental", "**Codex** is experimental",
                       "docs/not-verified.md", "about 9.45 dollars"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)

    def test_both_skill_tables_name_each_skill(self):
        skills = sorted(path.stem for path in (ROOT / "kit" / "skills").glob("*.md"))
        for rel in PAGES:
            with self.subTest(page=rel):
                self.assertEqual(sorted(skill_rows(rel)), skills)


class LinkTests(unittest.TestCase):
    def test_every_relative_link_and_picture_leads_somewhere(self):
        for rel in PAGES:
            with self.subTest(page=rel):
                self.assertEqual(broken_links(rel, read(rel)), [])

    def test_a_link_to_no_file_or_to_no_heading_is_seen(self):
        self.assertEqual(broken_links("docs/reference.md", '[a](gone.md) [b](parts.md) [c](parts.md#gone) [d](#agora) <img src="docs/images/cover.svg">'),
                         ["gone.md", "parts.md#gone", "docs/images/cover.svg"])


class OverseeRunTests(unittest.TestCase):
    def test_each_page_says_what_was_run_with_agora(self):
        # Wrong version: "it has not run with Agora", false since 2026-12-24.
        for rel in ("docs/reference.md", "docs/oversee.md", "docs/not-verified.md"):
            with self.subTest(page=rel):
                self.assertIn("Since 2026-12-24 one project has been run with ", flat(rel))
                self.assertIn(AGORA_RUN, flat(rel))
        for path in [ROOT / "README.md"] + sorted((ROOT / "docs").rglob("*.md")) + sorted((ROOT / "docs").rglob("*.svg")):
            with self.subTest(page=path.name):
                self.assertNotRegex(" ".join(path.read_text(encoding="utf-8").split()), r"(?i)not run with Agora|No run with Agora|Nothing with Agora was run")


if __name__ == "__main__":
    unittest.main()
