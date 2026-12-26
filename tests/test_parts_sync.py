import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import unittest
from itertools import takewhile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def missing_entries(paths, text):
    """The paths from the list that the text does not mention."""
    return [p for p in paths if p not in text]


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
        rows = [line for line in (ROOT / "docs" / "parts.md").read_text(encoding="utf-8").splitlines() if line.startswith("|")]
        for tool in ("tools/gate_inputs.py", "tools/run_ends.py", "tools/walkthrough.py"):
            self.assertEqual(sum("`%s`" % tool in row for row in rows), 1, tool)
            self.assertTrue((ROOT / tool).is_file(), tool)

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
