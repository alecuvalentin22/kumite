import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import describe, ids, model  # noqa: E402
from tests.test_walkthrough_model import FULL  # noqa: E402

CODES = ["E-JSON", "E-FIELD", "E-ID", "E-REF", "E-SELF", "E-STALE", "E-MASK", "E-HUNK-UNKNOWN", "E-HUNK-TWICE",
         "E-HUNK-UNCLAIMED", "E-FOCUS", "E-TEXT-PATH", "E-FINDING"]


def paths(node, at=""):
    """The json path of every key in a tour, with [] for an array item."""
    if isinstance(node, dict):
        for key, value in node.items():
            here = at + "." + key if at else key
            yield here
            yield from paths(value, here)
    elif isinstance(node, list):
        for item in node:
            yield from paths(item, at + "[]")


class DescribeTests(unittest.TestCase):
    def test_plain_lines_have_four_tab_fields(self):
        text = describe.plain()
        self.assertTrue(text.endswith("\n"))
        lines = text.splitlines()
        cut = lines.index("errors")
        self.assertEqual(lines[0], "kumite_tour 1")
        rows = [ln.split("\t") for ln in lines[1:cut]]
        self.assertEqual([len(r) for r in rows], [4] * len(model.FIELDS))
        self.assertEqual([r[0] for r in rows], [f.path for f in model.FIELDS])
        self.assertEqual({r[2] for r in rows}, {"required", "optional"})
        self.assertTrue(all(all(r) for r in rows))
        self.assertIn(["stops[].risk", "string", "required", "one of low, medium, high"], rows)
        self.assertIn(["stops[].focus", "array of object", "optional", "0-20 items"], rows)
        self.assertEqual([ln.split("\t")[0] for ln in lines[cut + 1:]], CODES)
        self.assertTrue(all(re.fullmatch("[^\t]+\t[^\t]+", ln) for ln in lines[cut + 1:]))

    def test_json_lists_every_field_and_example_passes(self):
        data = json.loads(describe.as_json())
        self.assertEqual(list(data), ["kumite_tour", "max_bytes", "fields", "errors", "example"])
        self.assertEqual((data["kumite_tour"], data["max_bytes"]), (1, 2097152))
        self.assertEqual([list(f) for f in data["fields"]], [["path", "type", "required", "rule"]] * len(model.FIELDS))
        listed = [f["path"] for f in data["fields"]]
        self.assertEqual(len(listed), len(set(listed)))
        self.assertEqual(model.validate(FULL), [])
        self.assertEqual(set(listed), set(paths(FULL)))
        self.assertEqual([e["code"] for e in data["errors"]], CODES)
        obj, errors = model.load(json.dumps(data["example"]).encode())
        self.assertEqual((errors, model.validate(obj), ids.check(obj)), ([], [], []))

    def test_example_is_smallest(self):
        """Each key and each array item of the example is needed."""
        def cuts(node):
            for key in (list(node) if isinstance(node, dict) else range(len(node))):
                yield node, key
                if isinstance(node[key], (dict, list)):
                    yield from cuts(node[key])
        tour = describe.example()
        for node, key in list(cuts(tour)):
            kept = json.dumps(tour)
            value = node.pop(key)
            self.assertTrue(model.validate(tour), key)
            node.insert(key, value) if isinstance(node, list) else node.update({key: value})
            self.assertEqual(json.loads(kept), tour)

    def test_required_matches_the_validator(self):
        """A key the page calls required is missed when absent; an optional one is not called missing."""
        for f in model.FIELDS:
            tour = json.loads(json.dumps(FULL))
            node, steps = tour, f.path.split(".")
            for step in steps[:-1]:
                node = node[step[:-2]][0] if step.endswith("[]") else node[step]
            del node[steps[-1]]
            missing = [e.location for e in model.validate(tour) if e.text == "missing key"]
            self.assertEqual([re.sub("[0-9]+(?=])", "", at) for at in missing], [f.path] if f.required else [])


if __name__ == "__main__":
    unittest.main()
