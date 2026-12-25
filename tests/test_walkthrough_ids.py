import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import ids, model  # noqa: E402

TOUR = {
    "parts": [{"id": "P1", "name": "a"}, {"id": "P2", "name": "b"}],
    "ties": [{"from": "P1", "to": "P2"}],
    "stops": [{"id": "S1", "part_ids": ["P1"], "finding_ids": ["F1"]}, {"id": "S2", "finding_ids": []}],
    "findings": [{"id": "F1"}],
    "after_merge": [],
}


def check(**changes):
    obj = copy.deepcopy(TOUR)
    obj.update(changes)
    return [(e.code, e.location) for e in ids.check(obj)]


class IdTests(unittest.TestCase):
    def test_ids_parts_ties_and_command_stops(self):
        self.assertEqual(check(), [])
        s1 = {"id": "S1"}
        self.assertEqual(check(stops=[s1, dict(s1)]), [("E-ID", "stops[1].id")])
        self.assertEqual(check(parts=TOUR["parts"] + [{"id": "P1", "name": "c"}]), [("E-ID", "parts[2].id")])
        self.assertEqual(check(findings=[{"id": "F1"}, {"id": "F1"}]), [("E-ID", "findings[1].id")])
        stop = {"id": "S1", "finding_ids": ["F1", "F9"], "part_ids": ["P7"]}
        self.assertEqual(check(stops=[stop]), [("E-ID", "stops[0].finding_ids[1]"), ("E-ID", "stops[0].part_ids[0]")])
        self.assertEqual(check(ties=[{"from": "P1", "to": "P1"}]), [("E-ID", "ties[0]")])
        tie = {"from": "P1", "to": "P2"}
        self.assertEqual(check(ties=[tie, dict(tie, note="n")]), [("E-ID", "ties[1]")])
        self.assertEqual(check(ties=[tie, {"from": "P2", "to": "P1"}]), [])
        self.assertEqual(check(ties=[{"from": "P1", "to": "P5"}]), [("E-ID", "ties[0].to")])
        self.assertEqual(check(after_merge=[{"run": "x", "stop": "S2"}]), [])
        self.assertEqual(check(after_merge=[{"run": "x", "stop": "S9"}]), [("E-ID", "after_merge[0].stop")])

    def test_repeated_command_stop_is_fine(self):
        self.assertEqual(check(after_merge=[{"run": "x", "stop": "S1"}] * 2), [])

    def test_a_field_with_a_field_error_is_left_out(self):
        obj = copy.deepcopy(TOUR)
        obj["stops"][0]["finding_ids"] = ["F9"]
        obj["ties"] = [{"from": "P1", "to": "P1"}]
        field_errors = [model.Error("E-FIELD", "stops[0].finding_ids[0]", "x"), model.Error("E-FIELD", "ties[0].to", "x")]
        self.assertEqual(ids.check(obj, field_errors), [])
        obj = copy.deepcopy(TOUR)
        obj["stops"][1]["id"] = "S1"
        self.assertEqual(ids.check(obj, [model.Error("E-FIELD", "stops[1].id", "x")]), [])
        obj["stops"] = "not a list"
        self.assertEqual(ids.check(obj, [model.Error("E-FIELD", "stops", "x")]), [])

    def test_wrong_types_do_not_raise(self):
        self.assertEqual(ids.check({"stops": [1, {"id": 5}], "ties": [{"from": []}], "after_merge": None}), [])


if __name__ == "__main__":
    unittest.main()
