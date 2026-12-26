import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import unittest
from itertools import takewhile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NEW_IN_0_1_13 = (("Gate inputs", "tools/gate_inputs.py"), ("Run ends", "tools/run_ends.py"), ("Skill: walkthrough", "tools/walkthrough.py"))


def missing_entries(paths, text):
    """The paths from the list that the text does not mention."""
    return [p for p in paths if p not in text]


def tool_rows(name, tool, text):
    """(first cell, the tool leads a later cell) of each row of the parts table that is named `name` or whose third cell starts with the tool."""
    lines = text.splitlines()
    table = takewhile(str.strip, lines[lines.index("| Part | What it is | Read first | Works alone |"):])
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in table]
    leads = "`%s`" % tool
    return [(row[0], any(cell.startswith((leads, "yes; " + leads)) for cell in row[2:4])) for row in rows
            if row[0] == name or (len(row) > 2 and row[2].startswith(leads))]


def kit_files():
    found = list((ROOT / "kit" / "skills").glob("*.md")) + list((ROOT / "kit" / "agents").glob("*.md"))
    return sorted(p.relative_to(ROOT).as_posix() for p in found)


class PartsSync(unittest.TestCase):
    def test_every_kit_file_is_listed(self):
        text = (ROOT / "docs" / "parts.md").read_text(encoding="utf-8")
        files = kit_files()
        self.assertTrue(files)
        self.assertEqual(missing_entries(files, text), [])

    def test_parts_names_the_kit_version_check(self):
        text = (ROOT / "docs" / "parts.md").read_text(encoding="utf-8")
        self.assertEqual(missing_entries(["tools/kit_version_check.py"], text), [])
        self.assertTrue((ROOT / "tools" / "kit_version_check.py").is_file())

    def test_parts_names_the_run_usage_tool(self):
        text = (ROOT / "docs" / "parts.md").read_text(encoding="utf-8")
        self.assertEqual(missing_entries(["tools/run_usage.py"], text), [])
        self.assertTrue((ROOT / "tools" / "run_usage.py").is_file())

    def test_parts_names_the_tools_new_in_0_1_13_once_each(self):
        # Wrong version: a merge that keeps the row of one side only, or both copies of a row.
        text = (ROOT / "docs" / "parts.md").read_text(encoding="utf-8")
        for name, tool in NEW_IN_0_1_13:
            self.assertEqual(tool_rows(name, tool, text), [(name, True)], tool)
            self.assertTrue((ROOT / tool).is_file(), tool)

    def test_a_missing_or_a_second_row_of_a_tool_is_seen(self):
        # Wrong version: any line with a `|` that mentions the tool counts as its row, and an indented row does not.
        text = (ROOT / "docs" / "parts.md").read_text(encoding="utf-8")
        for name, tool in NEW_IN_0_1_13:
            (row,) = [line for line in text.splitlines() if line.startswith("| %s |" % name)]
            other = "| Other | see `%s` | `x.md` | yes |" % tool
            for new, want in (("%s\n%s" % (row, other), [(name, True)]), (other, []), ("%s\n  %s" % (row, row), [(name, True)] * 2),
                              (row.replace(tool, "tools/gone.py"), [(name, False)])):
                with self.subTest(tool=tool, new=new[-60:]):
                    self.assertEqual(tool_rows(name, tool, text.replace(row, new)), want)

    def test_parts_names_the_run_limited_tool(self):
        text = (ROOT / "docs" / "parts.md").read_text(encoding="utf-8")
        self.assertEqual(missing_entries(["tools/run_limited.py"], text), [])
        self.assertTrue((ROOT / "tools" / "run_limited.py").is_file())

    def test_parts_names_the_research_check_tool(self):
        text = (ROOT / "docs" / "parts.md").read_text(encoding="utf-8")
        self.assertEqual(missing_entries(["tools/research_check.py"], text), [])
        self.assertTrue((ROOT / "tools" / "research_check.py").is_file())

    def test_parts_names_the_lead_handover_tool(self):
        text = (ROOT / "docs" / "parts.md").read_text(encoding="utf-8")
        lines = text.splitlines()
        start = lines.index("| Part | What it is | Read first | Works alone |")
        rows = [line.split("|") for line in takewhile(lambda line: line.startswith("|"), lines[start:])]
        named = [(len(row), row[3].strip()) for row in rows if len(row) > 3 and "tools/lead_handover.py" in row[3]]
        self.assertEqual(named, [(6, "`tools/lead_handover.py`")])
        self.assertTrue((ROOT / "tools" / "lead_handover.py").is_file())

    def test_parts_names_the_focus_doctor_tool(self):
        lines = (ROOT / "docs" / "parts.md").read_text(encoding="utf-8").splitlines()
        start = lines.index("| Part | What it is | Read first | Works alone |")
        rows = [line.split("|") for line in takewhile(lambda line: line.startswith("|"), lines[start:])]
        named = [(len(row), row[3].strip()) for row in rows if len(row) > 3 and "tools/focus_doctor.py" in row[3]]
        self.assertEqual(named, [(6, "`tools/focus_doctor.py`")])
        self.assertTrue((ROOT / "tools" / "focus_doctor.py").is_file())

    def test_missing_entry_is_found(self):
        text = "`kit/skills/a.md` and `kit/agents/b.md`"
        paths = ["kit/skills/a.md", "kit/skills/c.md", "kit/agents/b.md"]
        self.assertEqual(missing_entries(paths, text), ["kit/skills/c.md"])

    def test_complete_list_has_no_missing_entry(self):
        self.assertEqual(missing_entries(["kit/skills/a.md"], "kit/skills/a.md"), [])


if __name__ == "__main__":
    unittest.main()
