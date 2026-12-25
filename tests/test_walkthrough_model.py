import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import model  # noqa: E402

GOOD = {
    "kumite_tour": 1, "source": "range", "base": "a" * 40, "head": "b" * 40, "diff_sha256": "c" * 64,
    "title": "T", "summary": "S", "parts": [{"id": "P1", "name": "core"}], "ties": [],
    "stops": [{"id": "S1", "heading": "H", "story": "x", "risk": "low", "hunks": ["a.py#1"],
               "check_by_hand": [], "finding_ids": []}],
    "findings": [], "after_merge": [], "after_merge_source": "none",
}
STEP = {"run": "make check", "stop": "S1"}
FINDING = {"id": "F1", "level": "nit", "state": "open", "text": "t", "path": "a.py"}


def where(change):
    """Apply change(obj, stop) to a copy of the good tour; the error locations that result."""
    obj = copy.deepcopy(GOOD)
    change(obj, obj["stops"][0])
    return {e.location: e.text for e in model.validate(obj)}


class ModelTests(unittest.TestCase):
    def test_rejects_empty_bad_json_size_encoding_duplicates(self):
        cases = [b"", b"nope", b"[1]", b'{"a": 1, "a": 2}', b'{"a": NaN}', b"\xff\xfe", b" " * (model.MAX_BYTES + 1)]
        for raw in cases:
            obj, errors = model.load(raw)
            self.assertEqual((obj, [e.code for e in errors]), (None, ["E-JSON"]), raw[:20])
        obj, errors = model.load(json.dumps(GOOD).encode())
        self.assertEqual((obj, errors), (GOOD, []))
        self.assertEqual(model.validate(obj), [])

    def test_field_rules_report_json_path(self):
        def many(o, s):
            o.update(extra=1, title=5, source="tree", base="abc")
            o["masked_paths"] = ["x", "x"]
            o["after_merge"] = [{"run": "a\nb", "stop": "S1"}]
            s.update(heading="h" * 121, risk="high", hunks=["a#1", "a#1"])
            s["see_also"] = [{"title": "t", "href": "https://a b/x"}]
            o["findings"] = [dict(FINDING, side="left")]
        got = where(many)
        for loc in ("extra", "title", "source", "base", "masked_paths[1]", "after_merge[0].run",
                    "stops[0].heading", "stops[0].risk_reason", "stops[0].hunks[1]", "stops[0].see_also[0].href",
                    "findings[0].side"):
            self.assertIn(loc, got)
        self.assertEqual(where(lambda o, s: o.update(findings=[dict(FINDING, side="new")])), {"findings[0].side": "needs a line"})
        self.assertEqual(list(where(lambda o, s: o.update(source="worktree"))), ["head"])
        self.assertEqual(list(where(lambda o, s: s.update(focus=[{"path": "a", "side": "new", "first": 4, "last": 2}]))),
                         ["stops[0].focus[0].last"])
        self.assertEqual(list(where(lambda o, s: (o.pop("kumite_tour"), s.update(example={"given": "g"})))),
                         ["kumite_tour", "stops[0].example.yields"])
        self.assertEqual(list(where(lambda o, s: o.update(title="a\0b"))), ["title"])

    def test_risk_reason_required_unless_low(self):
        self.assertEqual(list(where(lambda o, s: s.update(risk="medium"))), ["stops[0].risk_reason"])
        self.assertEqual(where(lambda o, s: s.update(risk="low", risk_reason="why")), {})

    def test_after_merge_source_agrees_with_the_list(self):
        self.assertEqual(list(where(lambda o, s: o.update(after_merge=[STEP]))), ["after_merge_source"])
        self.assertEqual(list(where(lambda o, s: o.update(after_merge_source="brief.md"))), ["after_merge_source"])
        self.assertEqual(where(lambda o, s: o.update(after_merge=[STEP, STEP], after_merge_source="brief.md")), {})

    def test_wrong_types_and_indexes_in_cross_rules(self):
        for change in (lambda o, s: o.update(findings=None), lambda o, s: o.update(stops=3),
                       lambda o, s: s.update(focus=7), lambda o, s: o.update(masked_paths=[{}]),
                       lambda o, s: s.update(hunks=[["x"]])):
            self.assertTrue(where(change))  # E-FIELD errors, no TypeError
        stop = dict(GOOD["stops"][0], risk="high")
        self.assertIn("stops[1].risk_reason", where(lambda o, s: o.update(stops=[5, stop])))
        self.assertIn("findings[1].side", where(lambda o, s: o.update(findings=[5, {"side": "new"}])))
        self.assertIn("base", where(lambda o, s: o.update(base="a" * 40 + "\n")))
        self.assertIn("stops[0].id", where(lambda o, s: s.update(id="S1\n")))
        for bad in ("/etc/r.md", "C:/r.md", "\\r.md", "~/r.md"):
            self.assertIn("findings[0].report", where(lambda o, s: o.update(findings=[dict(FINDING, report=bad)])))
            self.assertIn("after_merge_source", where(lambda o, s: o.update(after_merge=[STEP], after_merge_source=bad)))
        self.assertNotIn("findings[0].report", where(lambda o, s: o.update(findings=[dict(FINDING, report="r/a.md")])))


if __name__ == "__main__":
    unittest.main()
