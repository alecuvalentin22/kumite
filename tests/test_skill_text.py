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
    if not lines or not lines[0].startswith("# "):
        return ['first line is not a "# " title']
    return []


def check_not_verified_last(text):
    headings = [ln.rstrip() for ln in text.splitlines() if ln.startswith("## ")]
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
        self.assertTrue(check_length("line\n" * (MAX_LINES + 1)))
        self.assertEqual(check_length("line\n" * MAX_LINES), [])

    def test_title_fails_without_title(self):
        self.assertTrue(check_title("Body\n## Not verified\n"))
        self.assertTrue(check_title("#Title\n"))
        self.assertTrue(check_title(""))

    def test_not_verified_fails_when_missing(self):
        self.assertTrue(check_not_verified_last("# T\n\n## Not for\n\nx\n"))

    def test_not_verified_fails_when_not_last(self):
        self.assertTrue(check_not_verified_last("# T\n\n## Not verified\n\nx\n\n## Not for\n\ny\n"))

    def test_tabs_fail(self):
        self.assertTrue(check_no_tabs("# T\n\tindented\n"))

    def test_home_path_fails(self):
        for prefix in HOME_PREFIXES:
            with self.subTest(prefix=prefix):
                self.assertTrue(check_no_home_path(f"# T\nsee {prefix}name/file\n"))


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


if __name__ == "__main__":
    unittest.main()
