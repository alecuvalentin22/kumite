import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import ids, model, term  # noqa: E402

GOOD = {
    "kumite_tour": 1, "source": "range", "base": "a" * 40, "head": "b" * 40, "diff_sha256": "c" * 64,
    "title": "T", "summary": "S", "parts": [{"id": "P1", "name": "core"}], "ties": [],
    "stops": [{"id": "S1", "heading": "H", "story": "x", "risk": "low", "hunks": ["a.py#1"],
               "check_by_hand": [], "finding_ids": []}],
    "findings": [], "after_merge": [], "after_merge_source": "none",
}
STEP = {"run": "make check", "stop": "S1"}
FINDING = {"id": "F1", "level": "nit", "state": "open", "text": "t", "path": "a.py"}
# Every key of spec 3.2, the optional ones too.
FULL = dict(
    GOOD, parts=[{"id": "P1", "name": "core"}, {"id": "P2", "name": "cli"}], ties=[{"from": "P1", "to": "P2", "note": "uses"}],
    stops=[dict(GOOD["stops"][0], risk="high", risk_reason="why", part_ids=["P1"], check_by_hand=["look"], finding_ids=["F1"],
                focus=[{"path": "a.py", "side": "new", "first": 1, "last": 2}], goal="Why?", example={"given": "g", "yields": "y", "before": "b", "now": "n"},
                see_also=[{"title": "t", "href": "https://a.example"}])],
    findings=[dict(FINDING, line=1, side="old", report="r.md")], after_merge=[STEP], after_merge_source="brief.md",
    masked_paths=["a.py"])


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

    def test_an_example_is_given_and_yields_or_before_and_now(self):
        for keys, missing in (("given yields", ""), ("before now", ""), ("given before now", ""), ("given yields before now", ""), ("", "given yields"),
                              ("given", "yields"), ("yields", "given"), ("before", "now"), ("given now", "before"), ("yields before now", "given")):
            with self.subTest(keys):
                self.assertEqual(list(where(lambda o, s: s.update(example=dict.fromkeys(keys.split(), "x")))),
                                 ["stops[0].example." + key for key in missing.split()])

    def test_a_goal_is_one_line(self):
        self.assertEqual(where(lambda o, s: s.update(goal="Who wins?")), {})
        self.assertEqual(where(lambda o, s: s.update(goal="Who\nwins?")), {"stops[0].goal": "must be one line"})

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

    def test_malformed_input_gives_located_errors(self):
        def located(raw):
            obj, errors = model.load(raw)
            errors = errors or model.validate(obj)
            self.assertTrue(errors, raw[:40])
            for e in errors:
                self.assertIn(e.code, ("E-JSON", "E-FIELD"))
                self.assertTrue(e.location)
                line = "%s %s: %s" % e
                self.assertEqual(line.splitlines(), [line])
                line.encode("utf-8")
            return errors
        deep = b"[" * 200000 + b"]" * 200000
        for raw in (deep, b'{"a":' * 200000 + b"1" + b"}" * 200000, b'{"stops": -Infinity}', b'{"a\\nb": 1, "a\\nb": 2}',
                    b'{"kumite_tour": ' + b"9" * 5000 + b"}", b"null", b"\xef\xbb\xbf{}", b'{"title": "\xed\xa0\x80"}'):
            self.assertEqual([(e.code, e.location) for e in located(raw)], [("E-JSON", "input")])
        junk = [None, True, 0, -1, 1.5, 10 ** 400, "", "\ud800", "\0", [], {}, [None], [[]], [{}], [{"": None}],
                {"a": {"b": []}}, [{"id": []}], {"\ud800\n": 1}]
        full = copy.deepcopy(FULL)

        def spots(node):
            for key in (list(node) if isinstance(node, dict) else range(len(node))):
                yield node, key
                if isinstance(node[key], (dict, list)):
                    yield from spots(node[key])
        self.assertEqual(model.validate(full), [])
        for node, key in list(spots(full)):
            kept = node[key]
            for value in junk:
                node[key] = value
                obj, errors = model.load(json.dumps(full).encode())
                self.assertEqual(errors, [])
                if model.validate(obj):  # some junk is a right value somewhere, such as [] for ties
                    located(json.dumps(full).encode())
                self.assertIsInstance(ids.check(obj, model.validate(obj)), list)
            node[key] = kept

    def test_unsafe_keys_and_strings(self):
        self.assertEqual(list(where(lambda o, s: o.update({"x\ny": 1}))), ['"x\\u000ay"'])
        self.assertEqual(list(where(lambda o, s: s.update({"\x85": 1}))), ['"stops[0].\\u0085"'])
        self.assertEqual(list(where(lambda o, s: o.update({"": 1}))), ['""'])
        self.assertEqual(list(where(lambda o, s: s.update(story="a\ud800"))), ["stops[0].story"])
        self.assertEqual(where(lambda o, s: s.update(story="a\nb \U0001f600")), {})
        self.assertEqual(model.shown("\u00e9 plain"), "\u00e9 plain")
        self.assertEqual(model.shown("\u00e9\x7f\u2028"), '"\u00e9\\u007f\\u2028"')

    def test_a_finding_path_has_no_upper_limit(self):
        self.assertEqual(where(lambda o, s: o.update(findings=[dict(FINDING, path="d/" * 600 + "a.py")])), {})

    def test_sizes_at_both_ends(self):
        """The limits of spec 3.2, written out here so that a wrong number in the table shows."""
        def ends(name, lo, hi, put):
            for n, good in ((lo - 1, False), (lo, True), (hi, True), (hi + 1, False)):
                if n >= 0:
                    self.assertEqual(name not in where(lambda o, s: put(o, s, n)), good, "%s %d" % (name, n))
        x = "x"
        for name, hi in (("title", 120), ("summary", 2000)):
            ends(name, 1, hi, lambda o, s, n: o.update({name: x * n}))
        for name, hi in (("heading", 120), ("goal", 200), ("story", 4000), ("risk_reason", 300)):
            ends("stops[0]." + name, 1, hi, lambda o, s, n: s.update({name: x * n}))
        for name, lo, hi, item in (("parts", 0, 40, {}), ("ties", 0, 120, {}), ("stops", 1, 200, {}), ("findings", 0, 500, {}),
                                   ("after_merge", 0, 200, {}), ("masked_paths", 0, 200, x)):
            ends(name, lo, hi, lambda o, s, n: o.update({name: [item] * n}))
        for name, hi in (("focus", 20), ("check_by_hand", 20), ("see_also", 10)):
            ends("stops[0]." + name, 0, hi, lambda o, s, n: s.update({name: [x] * n}))
        self.assertIn("stops[0].hunks", where(lambda o, s: s.update(hunks=[])))
        ends("parts[0].name", 1, 40, lambda o, s, n: o["parts"][0].update(name=x * n))
        ends("ties[0].note", 1, 40, lambda o, s, n: o.update(ties=[{"note": x * n}]))
        ends("stops[0].check_by_hand[0]", 1, 300, lambda o, s, n: s.update(check_by_hand=[x * n]))
        for name in ("given", "yields", "before", "now"):
            ends("stops[0].example." + name, 1, 1000, lambda o, s, n: s.update(example={name: x * n}))
        ends("stops[0].see_also[0].title", 1, 120, lambda o, s, n: s.update(see_also=[{"title": x * n}]))
        ends("stops[0].see_also[0].href", 9, 2000, lambda o, s, n: s.update(see_also=[{"href": "https://" + x * (n - 8)}]))
        ends("findings[0].text", 1, 1000, lambda o, s, n: o.update(findings=[{"text": x * n}]))
        ends("findings[0].report", 1, 200, lambda o, s, n: o.update(findings=[{"report": x * n}]))
        ends("after_merge[0].run", 1, 500, lambda o, s, n: o.update(after_merge=[{"run": x * n}]))
        ends("after_merge_source", 1, 200, lambda o, s, n: o.update(after_merge=[STEP], after_merge_source=x * n))
        ends("masked_paths[0]", 1, 1000, lambda o, s, n: o.update(masked_paths=[x * n]))

    def test_a_relative_path_may_start_with_a_tilde(self):
        for path, good in (("~draft.md", True), ("~", False), ("~/x", False), ("~user/x", False), ("~\\x", False), ("a/~", True)):
            for change in (lambda o, s: o.update(findings=[dict(FINDING, report=path)]),
                           lambda o, s: o.update(after_merge=[STEP], after_merge_source=path)):
                self.assertEqual([w for w in where(change) if w in ("findings[0].report", "after_merge_source")] == [], good, path)

    def test_shown_changes_every_character_that_a_terminal_line_would(self):
        for code in range(0x10000):
            text = "a%sb" % chr(code)
            if term.clean(text, True) != text:
                self.assertRegex(model.shown(text), '^"a.*[a-z0-9]b"$')
            self.assertEqual(term.clean(model.shown(text), True), model.shown(text))


if __name__ == "__main__":
    unittest.main()
