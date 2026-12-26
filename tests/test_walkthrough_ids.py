import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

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

    def test_an_unknown_reference_stays_on_one_line(self):
        obj = copy.deepcopy(TOUR)
        for bad in ("F9\nE-ID ok", "F9\r", "\x1b[2J", "\x85", "\u2028", "\ud800", '"F1"'):
            obj.update(stops=[{"id": "S1", "finding_ids": [bad], "part_ids": [bad]}], ties=[{"from": bad, "to": "P1"}, {"from": bad, "to": bad}],
                       after_merge=[{"run": "x", "stop": bad}], parts=[{"id": "P1"}, {"id": bad}, {"id": bad}])
            errors = ids.check(obj)
            self.assertEqual(len(errors), 4, bad)  # finding, stop, duplicate part, self tie
            obj["parts"] = TOUR["parts"]
            errors += ids.check(obj)
            self.assertEqual(len(errors), 4 + 7)
            for e in errors:
                self.assertEqual(e.text.splitlines(), [e.text])
                self.assertIn(model.shown(bad), e.text)
                self.assertNotIn("\x1b", e.text)
                e.text.encode("utf-8")

    def test_no_follow_on_error_from_a_list_or_id_with_a_field_error(self):
        obj = copy.deepcopy(TOUR)
        obj.update(stops=[], parts=None, after_merge=[{"run": "x", "stop": "S1"}])
        errors = [model.Error("E-FIELD", at, "x") for at in ("stops", "parts")]
        self.assertEqual(ids.check(obj, errors), [])
        obj = copy.deepcopy(TOUR)
        obj["findings"][0]["id"] = obj["stops"][0]["finding_ids"][0] = "f1"
        self.assertEqual(ids.check(obj, [model.Error("E-FIELD", "findings[0].id", "x")]), [])


if __name__ == "__main__":
    unittest.main()
