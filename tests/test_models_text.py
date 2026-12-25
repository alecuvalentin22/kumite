import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORDS = re.compile(r"opus|sonnet|haiku|fable|gpt-\d|gemini", re.I)


def default_values():
    data = json.loads((ROOT / "kit" / "models.default.json").read_text(encoding="utf-8"))
    values = set(data["roles"].values())
    for entry in data.get("harness_roles", {}).values():
        values.update(entry.values())
    values.update(data.get("aliases", {}).values())
    return sorted(values)


def model_ids_in(text, values):
    found = [v for v in values if v in text]
    found += [m.group(0) for m in WORDS.finditer(text)]
    return found


def checked_files():
    files = list((ROOT / "kit" / "skills").glob("*.md")) + list((ROOT / "kit" / "agents").glob("*.md"))
    files += list((ROOT / "harnesses").glob("*/frontmatter.json"))
    return sorted(files)


class ModelsText(unittest.TestCase):
    def test_no_model_id_in_neutral_text_or_front_matter(self):
        values = default_values()
        files = checked_files()
        self.assertTrue(files)
        for f in files:
            self.assertEqual(model_ids_in(f.read_text(encoding="utf-8"), values), [], f.name)

    def test_detector_finds_an_id(self):
        self.assertTrue(model_ids_in("use Sonnet here", ["x-1"]))
        self.assertTrue(model_ids_in("use x-1 here", ["x-1"]))
        self.assertTrue(model_ids_in("gpt-5", []))
        self.assertEqual(model_ids_in("plain text", ["x-1"]), [])

    def test_models_table_equals_defaults(self):
        text = (ROOT / "docs" / "models.md").read_text(encoding="utf-8")
        rows = dict(re.findall(r"(?m)^\|\s*(lead|implementer|reviewer|researcher)\s*\|\s*([^|\s]+)\s*\|\s*$", text))
        data = json.loads((ROOT / "kit" / "models.default.json").read_text(encoding="utf-8"))
        self.assertEqual(rows, data["roles"])


if __name__ == "__main__":
    unittest.main()
