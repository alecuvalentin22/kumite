"""Content rules for kit/skills/*.md and kit/agents/*.md.

Each rule is a pure function: it takes the text and returns a list of problems.
An empty list means the text passes. Files are found by glob at run time, so a
new skill is covered without editing this file.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_LINES = 90
NOT_VERIFIED = "## Not verified"
# Built from parts so this file does not hold the literal home-path strings.
HOME_PREFIXES = ("/" + "Users" + "/", "/" + "home" + "/")


def check_length(text, limit=MAX_LINES):
    count = len(text.splitlines())
    if count > limit:
        return [f"{count} lines, limit is {limit}"]
    return []


def check_title(text):
    lines = text.splitlines()
    if not lines or not lines[0].startswith("# ") or not lines[0][2:].strip():
        return ['first line is not a "# " title']
    return []


def _headings(text):
    """Return "## " headings outside code; a heading has at most 3 leading spaces.

    A fence opens on 3 or more backticks or tildes and closes only on a line of
    the same character at least as long. A line indented 4 or more spaces is code.
    """
    headings, fence = [], None
    for ln in text.splitlines():
        indent = len(ln) - len(ln.lstrip(" "))
        s = ln.strip()
        if fence:
            if indent < 4 and s and set(s) == {fence[0]} and len(s) >= len(fence):
                fence = None
            continue
        if indent >= 4:
            continue
        if s[:3] in ("```", "~~~"):
            fence = s[: len(s) - len(s.lstrip(s[0]))]
            continue
        if s.startswith("## "):
            headings.append(s)
    return headings


def check_not_verified_last(text):
    headings = _headings(text)
    if NOT_VERIFIED not in headings:
        return [f'no "{NOT_VERIFIED}" section']
    if headings[-1] != NOT_VERIFIED:
        return [f'"{NOT_VERIFIED}" is not the last "## " heading (last is "{headings[-1]}")']
    return []


def check_no_tabs(text):
    return [f"tab character on line {n}" for n, ln in enumerate(text.splitlines(), 1) if "\t" in ln]


def check_no_home_path(text):
    problems = []
    for n, ln in enumerate(text.splitlines(), 1):
        for prefix in HOME_PREFIXES:
            if prefix in ln:
                problems.append(f"absolute home path on line {n}")
                break
    return problems


SKILL_RULES = (
    check_length,
    check_title,
    check_not_verified_last,
    check_no_tabs,
    check_no_home_path,
)
AGENT_RULES = (check_length,)

GOOD = "# Title\n\nBody line.\n\n## Not for\n\nNothing.\n\n## Not verified\n\nNothing.\n"


class RuleTests(unittest.TestCase):
    def test_good_text_passes_every_rule(self):
        for rule in SKILL_RULES:
            with self.subTest(rule=rule.__name__):
                self.assertEqual(rule(GOOD), [])

    def test_length_fails_on_long_text(self):
        self.assertEqual(MAX_LINES, 90)
        self.assertTrue(check_length("line\n" * 91))
        self.assertEqual(check_length("line\n" * 90), [])

    def test_title_fails_without_title(self):
        self.assertTrue(check_title("Body\n## Not verified\n"))
        self.assertTrue(check_title("#Title\n"))
        self.assertTrue(check_title(""))
        self.assertTrue(check_title("# \n"))
        self.assertTrue(check_title("#   \nBody\n"))

    def test_not_verified_fails_when_missing(self):
        self.assertTrue(check_not_verified_last("# T\n\n## Not for\n\nx\n"))

    def test_not_verified_fails_when_not_last(self):
        self.assertTrue(check_not_verified_last("# T\n\n## Not verified\n\nx\n\n## Not for\n\ny\n"))
        self.assertTrue(check_not_verified_last("# T\n\n## Not verified\n\nx\n\n  ## Not for\n\ny\n"))

    def test_not_verified_in_fence_does_not_count(self):
        self.assertTrue(check_not_verified_last("# T\n\n```\n## Not verified\n```\n"))
        self.assertTrue(check_not_verified_last("# T\n\n## Not verified\n\n~~~\n## Not verified\n~~~\n\n## Not for\n"))

    def test_heading_in_fence_is_ignored(self):
        self.assertEqual(check_not_verified_last("# T\n\n## Not verified\n\n```\n## Goal\n```\n"), [])

    def test_shorter_fence_does_not_close_longer_one(self):
        self.assertEqual(check_not_verified_last("# T\n\n````\n```\n## Goal\n````\n\n## Not verified\n"), [])

    def test_heading_in_indented_code_does_not_count(self):
        self.assertTrue(check_not_verified_last("# T\n\n## Not for\n\n    ## Not verified\n"))

    def test_tabs_fail(self):
        self.assertTrue(check_no_tabs("# T\n\tindented\n"))

    def test_home_path_fails(self):
        for top in ("Users", "home"):
            with self.subTest(top=top):
                self.assertTrue(check_no_home_path("# T\nsee /" + top + "/name/file\n"))


def _files(sub):
    return sorted((ROOT / "kit" / sub).glob("*.md"))


class KitFileTests(unittest.TestCase):
    def test_files_are_found(self):
        self.assertTrue(_files("skills"))
        self.assertTrue(_files("agents"))

    def test_skills(self):
        for path in _files("skills"):
            text = path.read_text(encoding="utf-8")
            for rule in SKILL_RULES:
                with self.subTest(file=path.name, rule=rule.__name__):
                    self.assertEqual(rule(text), [])

    def test_agents(self):
        for path in _files("agents"):
            text = path.read_text(encoding="utf-8")
            for rule in AGENT_RULES:
                with self.subTest(file=path.name, rule=rule.__name__):
                    self.assertEqual(rule(text), [])


def section(text, heading):
    """Return the text under a heading, up to the next heading of the same or higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    lines = text.splitlines()
    out = []
    inside = False
    for line in lines:
        if not inside:
            if line.strip() == heading:
                inside = True
            continue
        stripped = line.lstrip("#")
        hashes = len(line) - len(stripped)
        if 0 < hashes <= level and stripped.startswith(" "):
            break
        out.append(line)
    return "\n".join(out)


def missing_phrases(text, phrases):
    return [f"missing: {p}" for p in phrases if p not in text]


HAND_BACK = "### Hand-back"
WHILE_RUNNING = "## While units run"


class HandBackRuleTests(unittest.TestCase):
    def sections(self):
        handover = (ROOT / "kit" / "skills" / "handover.md").read_text(encoding="utf-8")
        conduct = (ROOT / "kit" / "skills" / "conduct.md").read_text(encoding="utf-8")
        return section(handover, HAND_BACK), section(conduct, WHILE_RUNNING)

    def test_stop_rule_is_in_both_sections(self):
        hand_back, running = self.sections()
        both = ["stops the old lead's task", "next lead is running", "sends the old lead nothing"]
        self.assertEqual(missing_phrases(hand_back, both), [])
        self.assertEqual(missing_phrases(running, both), [])
        only = ["old lead stopped <n>:", "stop failed <n>:", "write nothing"]
        self.assertEqual(missing_phrases(hand_back, only), [])

    def test_file_only_rule_is_in_both_sections(self):
        hand_back, running = self.sections()
        self.assertEqual(missing_phrases(hand_back, ["report by file only"]), [])
        self.assertEqual(missing_phrases(running, ["report by file only"]), [])
        only = ["no file", "test -s", "writes no result file"]
        self.assertEqual(missing_phrases(hand_back, only), [])

    def test_missing_phrase_is_found(self):
        text = "# T\n\n### Hand-back\n\nthe old lead stops\n\n### Next\n\nother words\n"
        body = section(text, HAND_BACK)
        self.assertIn("old lead", body)
        self.assertNotIn("other words", body)
        self.assertEqual(missing_phrases(body, ["old lead"]), [])
        self.assertEqual(missing_phrases(body, ["other words"]), ["missing: other words"])


if __name__ == "__main__":
    unittest.main()
