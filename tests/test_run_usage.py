import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import run_usage  # noqa: E402

SOURCE = ROOT / "tools" / "run_usage.py"
ADVISOR_BLOCK = {"type": "server_tool_use", "id": "tool-1", "name": "advisor", "input": {}}


def usage(i=1, read=0, write=0, out=1, parts=None, **more):
    """Token figures of a usage or an iterations entry; parts is (5m, 1h)."""
    figures = {"input_tokens": i, "cache_read_input_tokens": read,
               "cache_creation_input_tokens": write, "output_tokens": out}
    if parts is not None:
        figures["cache_creation"] = {"ephemeral_5m_input_tokens": parts[0], "ephemeral_1h_input_tokens": parts[1]}
    figures.update(more)
    return figures


def answer(ident="m1", model="model-a", content=(), use=None, **more):
    message = {"id": ident, "model": model, "content": list(content), "usage": use or usage()}
    return dict({"type": "assistant", "message": message}, **more)


def turn(i=10, cached=0, out=1, **more):
    return {"type": "turn.completed",
            "usage": dict({"input_tokens": i, "cached_input_tokens": cached, "output_tokens": out}, **more)}


THREAD = {"type": "thread.started", "thread_id": "t"}
STARTED = {"type": "turn.started"}


def call(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = run_usage.main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


class Case(unittest.TestCase):
    def file(self, data):
        """A file with these records (or these bytes)."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "run.jsonl"
        if not isinstance(data, bytes):
            data = "".join(json.dumps(item) + "\n" for item in data).encode("utf-8")
        path.write_bytes(data)
        return path

    def lines(self, records, *argv):
        code, out, err = call(self.file(records), *argv)
        self.assertEqual((code, err), (0, ""))
        return out.splitlines()

    def refused(self, data, reason, line=None, argv=()):
        path = self.file(data)
        code, out, err = call(path, *argv)
        self.assertEqual((code, out), (2, "unknown\n"), err)
        self.assertEqual(err.count("\n"), 1)
        self.assertIn("%s%s: " % (path, "" if line is None else ":%d" % line), err)
        self.assertIn(reason, err)
        return err


class KindTests(Case):
    def test_b1_the_records_decide_the_kind(self):
        self.assertIn("model=model-a role=main", self.lines([{"type": "user"}, answer()])[0])
        self.assertIn("request id=turn-1 model=not_shown", self.lines([THREAD, turn()])[0])
        self.assertIn("request id=turn-1 model=not_shown", self.lines([turn()])[0])

    def test_b1_neither_or_both_exits_two(self):
        self.refused([{"type": "user"}], "no record of a known kind")
        self.refused([{"type": "assistant"}], "no record of a known kind")
        self.refused([THREAD, answer()], "records of both kinds")
        self.refused([answer(), turn()], "records of both kinds")

    def test_b8_an_answer_with_no_message_is_refused_in_codex_output_too(self):
        self.refused([{"type": "assistant"}, turn()], "an answer has no message", 1)
        self.refused([THREAD, turn(), {"type": "assistant", "message": "m"}], "an answer has no message", 3)


class ClaudeTests(Case):
    def test_b2_three_turns_give_the_sum_not_the_last(self):
        out = self.lines([answer("m1", use=usage(100, 0, 1000, 50, (1000, 0))),
                          answer("m2", use=usage(200, 1000, 3000, 60, (0, 3000))),
                          answer("m3", use=usage(1, 2, 0, 3, (0, 0)))])
        self.assertEqual(out, [
            "request id=m1 model=model-a role=main input=100 cache_read=0 cache_write_5m=1000 cache_write_1h=0 "
            "cache_write_unknown=0 output=50 length=1100",
            "request id=m2 model=model-a role=main input=200 cache_read=1000 cache_write_5m=0 cache_write_1h=3000 "
            "cache_write_unknown=0 output=60 length=4200",
            "request id=m3 model=model-a role=main input=1 cache_read=2 cache_write_5m=0 cache_write_1h=0 "
            "cache_write_unknown=0 output=3 length=3",
            "model=model-a role=main requests=3 input=301 cache_read=1002 cache_write_5m=1000 cache_write_1h=3000 "
            "cache_write_unknown=0 output=113 max_length=4200",
            "advisor_calls=0",
            "total tokens=5416"])

    def test_b2_a_repeated_id_counts_once_with_the_largest_figures(self):
        out = self.lines([answer("m1", use=usage(5, 9, 6, 1, (2, 4))), answer("m2"),
                          answer("m1", use=usage(7, 8, 7, 3, (3, 1)))])
        self.assertEqual(out[0], "request id=m1 model=model-a role=main input=7 cache_read=9 cache_write_5m=3 "
                                 "cache_write_1h=4 cache_write_unknown=0 output=3 length=23")
        self.assertIn("requests=2", out[2])
        for first, second in (((2, 4), None), (None, (2, 4))):
            out = self.lines([answer(use=usage(write=6, parts=first)), answer(use=usage(write=6, parts=second))])
            self.assertIn("cache_write_5m=2 cache_write_1h=4 cache_write_unknown=0 ", out[0])

    def test_b2_each_message_entry_is_one_request(self):
        entries = [dict(usage(4, 1, 0, 2), type="message"), dict(usage(6, 2, 0, 3), type="message", model="model-a")]
        out = self.lines([answer(use=usage(10, 3, 0, 5, iterations=entries))])
        self.assertEqual([line.rsplit(" ", 1)[1] for line in out[:2]], ["length=5", "length=8"])
        self.assertIn("requests=2 input=10 cache_read=3 ", out[2])
        self.assertIn("max_length=8", out[2])
        for none in (None, []):
            self.assertIn("requests=1 ", self.lines([answer(use=usage(iterations=none))])[1])

    def test_b2_entries_of_two_lines_are_merged(self):
        def line(out):
            return answer(use=usage(4, out=out, iterations=[dict(usage(4, out=out), type="message")]))
        out = self.lines([line(1), line(9)])
        self.assertIn("requests=1 input=4 ", out[1])
        self.assertIn("output=9 ", out[1])

    def test_b2_top_level_must_be_the_sum_of_the_entries(self):
        for key in ("i", "read", "write", "out"):
            entry = dict(usage(1, 1, 1, 1), type="message")
            with self.subTest(key=key):
                top = usage(**dict({"i": 1, "read": 1, "write": 1, "out": 1, "iterations": [entry]}, **{key: 2}))
                self.refused([answer(use=top)], "is not the sum of the message entries", 1)
        entry = dict(usage(write=5, parts=(5, 0)), type="message")
        self.refused([answer(use=usage(write=5, parts=(0, 5), iterations=[entry]))], "is not the sum", 1)

    def test_b2_each_line_is_checked_before_the_merge(self):
        self.refused([answer(use=usage(write=1, parts=(2, 0))), answer(use=usage(write=2, parts=(2, 0)))],
                     "more than its total", 1)
        entry = dict(usage(2), type="message")
        good, bad = answer(use=usage(2, iterations=[entry])), answer(use=usage(1, iterations=[entry]))
        self.refused([bad, good], "input_tokens is not the sum", 1)
        self.refused([good, bad], "input_tokens is not the sum", 2)

    def test_b2_the_merged_figures_are_checked_too(self):
        def record(*inputs):
            entries = [dict(usage(i), type="message") for i in inputs]
            return answer(use=usage(3, out=2, iterations=entries))
        first, second = record(1, 2), record(2, 1)
        for alone in (first, second):
            self.assertIn("requests=2 input=3 ", self.lines([alone])[2])
        self.refused([first, second], "input_tokens is not the sum", 1)

    def test_b2_cache_parts_are_compared_when_an_entry_shows_none(self):
        def record(top, first):
            entries = [dict(usage(write=5, parts=first), type="message"), dict(usage(write=5), type="message")]
            return answer(use=usage(2, write=10, out=2, parts=top, iterations=entries))
        self.refused([record((0, 5), (5, 0))], "cache_creation is not the sum", 1)
        self.refused([record((10, 0), (0, 0))], "cache_creation is not the sum", 1)
        self.assertIn("requests=2 ", self.lines([record((10, 0), (5, 0))])[2])

    def test_b2_a_model_may_be_missing_on_one_of_two_lines(self):
        def record(**more):
            return answer(use=usage(iterations=[dict(usage(9), type="advisor_message", **more)]))
        for records in ([record(), record(model="model-z")], [record(model="model-z"), record()]):
            out = self.lines(records, "--summary")
            self.assertTrue(out[1].startswith("model=model-z role=advisor requests=1 input=9 "), out)
        self.refused([record(model="model-y"), record(model="model-z")], "different iterations", 2)

    def test_b2_shapes_that_cannot_be_trusted(self):
        message = dict(usage(), type="message")
        for use, reason in ((usage(iterations={}), "iterations is not a list"),
                            (usage(iterations=[1]), "unknown type"),
                            (usage(iterations=[usage()]), "unknown type"),
                            (usage(iterations=[message, dict(usage(), type="other")]), "unknown type"),
                            (usage(cache_creation=3), "cache_creation is not an object")):
            with self.subTest(reason=reason):
                self.refused([answer(use=use)], reason, 1)
        self.refused([answer(use=usage(iterations=[message])),
                      answer(use=usage(iterations=[dict(message, type="advisor_message")]))],
                     "different iterations", 2)
        self.refused([answer(), answer(model="model-b")], "two models", 2)
        self.refused([answer(content=["text"])], "content", 1)

    def test_b2_an_unknown_entry_with_no_tokens_is_left_out(self):
        zero = dict(usage(0, out=0), type="other")
        message = dict(usage(), type="message")
        plain = self.lines([answer()])
        for entries in ([zero], [zero, message], [message, zero]):
            with self.subTest(entries=[entry["type"] for entry in entries]):
                self.assertEqual(self.lines([answer(use=usage(iterations=entries))]), plain)
        for key in ("i", "read", "write", "out"):
            with self.subTest(key=key):
                entry = dict(usage(**dict({"i": 0, "out": 0}, **{key: 1})), type="other")
                self.refused([answer(use=usage(iterations=[entry]))], "unknown type", 1)
        for parts in ((1, 0), (0, 1)):
            with self.subTest(parts=parts):
                entry = dict(usage(0, out=0, parts=parts), type="other")
                self.refused([answer(use=usage(iterations=[entry]))], "more than its total", 1)

    def test_b3_the_model_of_a_message_entry_is_not_used(self):
        def record(model):
            return answer(use=usage(iterations=[dict(usage(), type="message", model=model)]))
        self.assertEqual(self.lines([record("model-b")]), self.lines([answer()]))
        self.assertEqual(self.lines([record("model-b"), record("model-c")]), self.lines([answer()]))

    def test_b3_a_printable_name_is_shown_in_ascii(self):
        for model, shown in (("mod\u00e8le", "mod\\xe8le"), ("\u6a21-1", "\\u6a21-1"), ("a" * 201, "a" * 201)):
            with self.subTest(shown=shown[:12]):
                out = self.lines([answer(model=model)])
                self.assertIn("request id=m1 model=%s role=main " % shown, out[0])
                self.assertTrue(out[1].startswith("model=%s role=main " % shown), out[1])
        for model in ("a\u00a0b", "a\u2028b", "a\u200bb", "a\ud800b"):
            with self.subTest(model=ascii(model)):
                self.refused([answer(model=model)], "no usable model", 1)

    def test_b3_a_setting_is_not_a_model_and_not_a_call(self):
        text = {"type": "text", "text": "model-z advisor"}
        out = self.lines([answer("m1", content=[text], advisorModel="model-z"),
                          answer("m2", content=[text], advisorModel="model-z")], "--summary")
        self.assertEqual(len(out), 3)
        self.assertTrue(out[0].startswith("model=model-a role=main requests=2 "))
        self.assertEqual(out[1], "advisor_calls=0")

    def test_b3_synthetic_answers(self):
        zero = usage(0, out=0)
        self.assertEqual(self.lines([answer("s", "<synthetic>", use=zero), answer()]), self.lines([answer()]))
        for key in ("i", "read", "write", "out"):
            with self.subTest(key=key):
                use = usage(**dict({"i": 0, "out": 0}, **{key: 1}))
                self.refused([answer(), answer("s", "<synthetic>", use=use)], "synthetic", 2)
        entry = dict(usage(3), type="advisor_message")
        self.refused([answer(), answer("s", "<synthetic>", use=dict(zero, iterations=[entry]))], "synthetic", 2)

    def test_b4_advisor_calls_and_tokens_stand_apart(self):
        entries = [dict(usage(4), type="message"), dict(usage(50, 5, 0, 7), type="advisor_message", model="model-z"),
                   dict(usage(6), type="message"), dict(usage(1), type="advisor_x")]
        out = self.lines([answer(content=[ADVISOR_BLOCK], use=usage(10, out=2, iterations=entries))])
        self.assertEqual([line.split(" input=")[0] for line in out[:7]], [
            "request id=m1 model=model-a role=main", "request id=m1 model=model-z role=advisor",
            "request id=m1 model=model-a role=main", "request id=m1 model=not_shown role=advisor",
            "model=model-a role=main requests=2", "model=model-z role=advisor requests=1",
            "model=not_shown role=advisor requests=1"])
        self.assertIn(" input=10 ", out[4])
        self.assertIn(" input=50 cache_read=5 ", out[5])
        self.assertEqual(out[7:], ["advisor_calls=2", "total tokens=76"])

    def test_b4_blocks_and_entries_the_larger_count_per_answer(self):
        def calls(*records):
            return self.lines(list(records), "--summary")[-2]
        two = [ADVISOR_BLOCK, dict(ADVISOR_BLOCK, id="tool-2")]
        entry = dict(usage(), type="advisor_message")
        self.assertEqual(calls(answer(content=two)), "advisor_calls=2")
        self.assertEqual(calls(answer(content=two, use=usage(iterations=[entry]))), "advisor_calls=2")
        self.assertEqual(calls(answer(content=two), answer("m2", use=usage(iterations=[entry]))), "advisor_calls=3")
        # one id is one call, on one line or on two; the lines of one answer are read together
        self.assertEqual(calls(answer(content=two[:1] * 2)), "advisor_calls=1")
        self.assertEqual(calls(answer(content=two[:1]), answer(content=two[:1])), "advisor_calls=1")
        self.assertEqual(calls(answer(content=two[:1] * 2), answer(content=two)), "advisor_calls=2")
        self.assertEqual(calls(answer(content=two[:1]), answer(content=two[1:])), "advisor_calls=2")
        # ids join the lines of one answer only
        self.assertEqual(calls(answer("m1", content=two[:1]), answer("m2", content=two[:1])), "advisor_calls=2")
        # the input of a block plays no part
        self.assertEqual(calls(answer(content=[two[0], dict(two[0], input={"q": 1})])), "advisor_calls=1")
        # more entries than ids
        self.assertEqual(calls(answer(content=two[:1] * 2, use=usage(iterations=[entry] * 3))), "advisor_calls=3")
        for other in (dict(ADVISOR_BLOCK, name="web_search"), dict(ADVISOR_BLOCK, type="tool_use")):
            self.assertEqual(calls(answer(content=[other])), "advisor_calls=0")

    def test_b4_an_advisor_block_with_no_usable_id_is_refused(self):
        no_id = {key: value for key, value in ADVISOR_BLOCK.items() if key != "id"}
        for name, block in [("missing", no_id)] + [(repr(v), dict(no_id, id=v)) for v in ("", None, 5, ["tool-1"])]:
            with self.subTest(id=name):
                self.refused([answer(), answer("m2", content=[ADVISOR_BLOCK, block])], "no usable id", 2)

    def test_b4_an_answer_with_only_advisor_entries_keeps_its_own_request(self):
        entry = dict(usage(9), type="advisor_message", model="model-z")
        out = self.lines([answer(use=usage(3, iterations=[entry]))], "--summary")
        self.assertIn("model=model-a role=main requests=1 input=3 ", out[0])
        self.assertIn("model=model-z role=advisor requests=1 input=9 ", out[1])

    def test_b6_one_model_in_two_roles_has_two_lines(self):
        entry = dict(usage(9), type="advisor_message", model="model-a")
        out = self.lines([answer(use=usage(3, iterations=[entry]))], "--summary")
        self.assertEqual([line.split(" cache_read=")[0] for line in out[:2]], [
            "model=model-a role=main requests=1 input=3", "model=model-a role=advisor requests=1 input=9"])

    def test_b6_cache_writes_of_unknown_lifetime(self):
        for parts, shown in ((None, "cache_write_5m=0 cache_write_1h=0 cache_write_unknown=9 "),
                             ((2, 3), "cache_write_5m=2 cache_write_1h=3 cache_write_unknown=4 "),
                             ((4, 5), "cache_write_5m=4 cache_write_1h=5 cache_write_unknown=0 ")):
            with self.subTest(parts=parts):
                out = self.lines([answer(use=usage(write=9, parts=parts))])
                self.assertIn(shown, out[0])
                self.assertIn("length=10", out[0])
                self.assertEqual(out[-1], "total tokens=11")
        self.refused([answer(use=usage(write=9, parts=(5, 5)))], "more than its total", 1)

    def test_b6_summary_leaves_out_only_the_request_lines(self):
        records = [answer("m1"), answer("m2", "model-b")]
        full = self.lines(records)
        self.assertEqual(len(full), 6)
        self.assertEqual(self.lines(records, "--summary"), full[2:])

    def test_b7_an_answer_that_goes_on_after_since_counts_once(self):
        for before, after in ((20, 25), (25, 20)):
            with self.subTest(before=before, after=after):
                records = [answer("m1"), answer("m2", use=usage(before)), answer("m1"), answer("m2", use=usage(after))]
                out = self.lines(records, "--since", "m1")
                self.assertEqual(len(out), 4)
                self.assertTrue(out[0].startswith("request id=m2 "))
                self.assertEqual(out[-1], "total tokens=26")

    def test_b7_since_counts_only_later_answers(self):
        records = [answer("m1", use=usage(100)), answer("m2", use=usage(20)), answer("m1", use=usage(100)),
                   answer("m3", use=usage(3))]
        out = self.lines(records, "--since", "m1")
        self.assertEqual(len(out), 4)
        self.assertTrue(out[0].startswith("request id=m3 "))
        self.assertEqual(out[-1], "total tokens=4")

    def test_b7_entries_before_since_are_still_checked(self):
        for kind in ("message", "advisor_message"):
            with self.subTest(kind=kind):
                entry = dict(usage(write=1, parts=(2, 0)), type=kind)
                self.refused([answer("m1", use=usage(write=1, iterations=[entry])), answer("m2")],
                             "more than its total", 1, ("--since", "m1"))

    def test_k178_a_resumed_session_is_not_counted_twice(self):
        # Made up: the resume appends to the file, or starts one that repeats the old answers; a
        # `result` record gives the running total of the session. Only the answers count, each once.
        first = [answer("m1", use=usage(100, read=50, out=10)), answer("m2", use=usage(20, out=5))]
        later = [answer("m3", use=usage(3, read=170, out=2))]
        totals = [{"type": "result", "usage": usage(120, read=50, out=15)},
                  {"type": "result", "usage": usage(123, read=220, out=17)}]
        for records in (first + later, first + first + later, first + totals[:1] + first + later + totals[1:]):
            with self.subTest(records=len(records)):
                self.assertEqual(self.lines(records, "--summary")[-1], "total tokens=360")
                self.assertEqual(self.lines(records, "--summary", "--since", "m2")[-1], "total tokens=175")
        self.refused(first + first + [answer("m3", use={"input_tokens": 3})], "is not a whole number", 5)

    def test_b7_since_that_cannot_be_used(self):
        self.refused([answer("m1")], "--since id is not in the file", argv=("--since", "m9"))
        self.refused([THREAD, turn()], "--since needs a Claude Code transcript", argv=("--since", "turn-1"))
        self.refused([answer("m1")], "no answer to count", argv=("--since", "m1"))


class CodexTests(Case):
    def test_b5_input_is_net_and_turns_are_summed(self):
        out = self.lines([THREAD, STARTED, turn(100, 60, 5, cache_write_input_tokens=30), STARTED, turn(20, 0, 1)])
        self.assertEqual(out, [
            "request id=turn-1 model=not_shown role=main input=10 cache_read=60 cache_write_5m=0 cache_write_1h=0 "
            "cache_write_unknown=30 output=5 length<=100",
            "request id=turn-2 model=not_shown role=main input=20 cache_read=0 cache_write_5m=0 cache_write_1h=0 "
            "cache_write_unknown=0 output=1 length<=20",
            "model=not_shown role=main requests=2 input=30 cache_read=60 cache_write_5m=0 cache_write_1h=0 "
            "cache_write_unknown=30 output=6 max_length=100",
            "advisor_calls=0", "total tokens=126"])

    def test_k178_a_resumed_codex_session_in_one_file_is_unknown(self):
        # Made up: the second turn shows 250, the total of the session with the first 100 in it.
        # Wrong versions: the sum (352 is too much), or the last turn alone (too low if it is no total).
        def thread(ident):
            return {"type": "thread.started", "thread_id": ident}
        first, second = [STARTED, turn(100)], [STARTED, turn(250)]
        why = "may show a running total"
        self.refused([thread("a")] + first + [thread("a")] + second, why, 4)
        self.refused([thread("a")] + first + [thread("b")] + second + [thread("a")] + second, why, 7)
        self.refused(first + [thread("a")] + second, why, 3)
        bare = {"type": "thread.started"}
        for start in (bare, thread(None), thread(""), thread(" "), thread(" a "), thread("a b"), thread("a\n"), thread(7), thread(["a"])):
            for records, line in (([start] + first, 1), ([start, start] + first, 1), ([thread("a"), start] + first, 2),
                                  ([thread("a")] + first + [start] + second, 4), ([start] + first + [thread("a")] + second, 1)):
                self.refused(records, "a thread has no usable id (printable text with no space)", line)
        self.assertEqual(self.lines([thread("a")] + first)[-1], "total tokens=101")
        # allowed: two sessions, and one session with no turn before its second start
        self.assertEqual(self.lines([thread("a")] + first + [thread("b")] + second)[-1], "total tokens=352")
        self.assertEqual(self.lines([thread("a"), thread("a")] + second)[-1], "total tokens=251")
        self.assertEqual(self.lines([thread("a")] + first + [thread("b"), thread("b")] + second)[-1], "total tokens=352")
        self.refused([thread("a")] + first + [thread("b"), thread("b")] + second + [thread("b")] + second, why, 8)
        self.refused([thread("a")] + first + [thread("b"), thread("a")] + second, "a thread has no completed turn", 4)
        # a thread that begins in an open turn, and one with no completed turn, would make the total too low
        self.refused([thread("a"), STARTED, thread("b"), turn(250)], "a turn has no completed end", 2)
        self.refused([thread("a")] + first + [thread("b"), STARTED], "a turn has no completed end", 5)
        why = "a thread has no completed turn"
        self.refused([thread("a")] + first + [thread("b")], why, 4)
        self.refused([thread("a")] + first + [thread("b"), thread("c")] + second, why, 4)
        self.refused([thread("a"), thread("b")] + second, why, 1)

    def test_b5_length_limit(self):
        self.assertTrue(self.lines([turn(272000)])[0].endswith(" length<=272000"))
        out = self.lines([turn(5), turn(272001)])
        self.assertTrue(out[1].endswith(" length=not_shown"))
        self.assertTrue(out[2].endswith(" max_length=not_shown"))
        # the limit is on all input tokens, the cached ones included
        out = self.lines([turn(272001, 1)])
        self.assertTrue(out[0].endswith(" length=not_shown"))
        self.assertTrue(out[1].endswith(" max_length=not_shown"))

    def test_b5_turns_that_cannot_be_trusted(self):
        self.refused([THREAD, turn(10, 11)], "more than input_tokens", 2)
        self.refused([THREAD, turn(10, 6, cache_write_input_tokens=5)], "more than input_tokens", 2)
        self.refused([turn(), {"type": "turn.failed"}], "failed turn or an error", 2)
        self.refused([turn(), {"type": "error", "message": "m"}], "failed turn or an error", 2)
        self.refused([THREAD, STARTED, turn(), STARTED], "no completed end", 4)
        self.refused([THREAD, STARTED, STARTED, turn()], "no completed end", 2)
        self.refused([THREAD, {"type": "turn.completed"}], "a turn has no usage", 2)
        self.refused([THREAD], "no answer to count")

    def test_b8_codex_figures(self):
        for key in ("input_tokens", "cached_input_tokens", "output_tokens", "cache_write_input_tokens"):
            for value in (None, -1, True, 1.0, "1"):
                with self.subTest(key=key, value=value):
                    bad = turn()
                    bad["usage"][key] = value
                    self.refused([THREAD, bad], key, 2)
        for key in ("input_tokens", "cached_input_tokens", "output_tokens"):
            bad = turn()
            del bad["usage"][key]
            self.refused([THREAD, bad], key, 2)


class FailClosedTests(Case):
    GOOD = json.dumps(answer()).encode("utf-8") + b"\n"

    def test_b8_files_that_cannot_be_read(self):
        folder = self.file(self.GOOD).parent
        for path, reason in ((folder / "gone", "FileNotFoundError"), (folder, "IsADirectoryError"),
                             ("a\0b", "ValueError")):
            with self.subTest(reason=reason):
                code, out, err = call(path)
                self.assertEqual((code, out, err.count("\n")), (2, "unknown\n", 1))
                self.assertIn(reason, err)
        with mock.patch("builtins.open", side_effect=PermissionError(13, "refused")):
            code, out, err = call(folder / "run.jsonl")
        self.assertEqual((code, out), (2, "unknown\n"))
        self.assertIn("cannot read the file (PermissionError)", err)

    def test_b8_a_read_that_fails_after_the_open(self):
        path, real = self.file(self.GOOD), open

        class Broken:
            def __init__(self, handle):
                self.handle = handle

            def __enter__(self):
                return self

            def __exit__(self, *error):
                self.handle.close()

            def fileno(self):
                return self.handle.fileno()

            def read(self, *size):
                raise OSError(5, "read failed")

        with mock.patch("builtins.open", lambda *args, **more: Broken(real(*args, **more))):
            code, out, err = call(path)
        self.assertEqual((code, out, err.count("\n")), (2, "unknown\n", 1))
        self.assertIn("cannot read the file (OSError)", err)

    def test_b8_a_type_check_that_fails_after_the_open(self):
        path = self.file(self.GOOD)
        with mock.patch.object(run_usage.os, "fstat", side_effect=OSError(5, "refused")):
            code, out, err = call(path)
        self.assertEqual((code, out, err.count("\n")), (2, "unknown\n", 1))
        self.assertIn("cannot read the file (OSError)", err)

    def test_b8_a_bare_carriage_return_is_no_line_end(self):
        self.refused(self.GOOD[:-1] + b"\r" + self.GOOD, "not a JSON object", 1)

    def test_b8_lines_that_are_not_records(self):
        self.refused(b"", "the file is empty")
        self.refused(self.GOOD + b"\xff\n", "not UTF-8", 2)
        for raw in (b"\n", b"[1]\n", b"7\n", b"words\n", b'{"a": NaN}\n', b"[" * 100000 + b"\n"):
            with self.subTest(raw=raw[:9]):
                self.refused(self.GOOD + raw + self.GOOD, "not a JSON object", 2)

    def test_b8_a_key_that_appears_twice(self):
        twice = self.GOOD.replace(b'"input_tokens": 1', b'"input_tokens": -1, "input_tokens": 1')
        self.assertNotEqual(twice, self.GOOD)
        self.refused(self.GOOD + twice, "a key appears twice", 2)

    def test_b8_a_last_line_that_is_still_being_written(self):
        self.refused(self.GOOD + self.GOOD[:40], "not a JSON object", 2)
        self.assertEqual(self.lines(self.GOOD[:-1]), self.lines(self.GOOD))

    def test_b8_a_line_separator_inside_a_text_is_no_line_end(self):
        item = answer(content=[{"type": "text", "text": "a\u2028b\u0085c"}])
        self.assertEqual(self.lines(json.dumps(item, ensure_ascii=False).encode("utf-8")), self.lines(self.GOOD))

    def test_b8_answers_with_a_missing_part(self):
        for key in ("id", "model", "usage"):
            for value in (None, "", 5, "two words", "a\nb"):
                with self.subTest(key=key, value=value):
                    bad = answer("m2")
                    bad["message"][key] = value
                    self.refused([answer(), bad], key, 2)
            bad = answer("m2")
            del bad["message"][key]
            self.refused([answer(), bad], key, 2)
        self.refused([answer(), {"type": "assistant"}], "an answer has no message", 2)

    def test_b8_figures(self):
        for key in run_usage.TOKENS:
            for value in (None, -1, True, 1.0, "1"):
                with self.subTest(key=key, value=value):
                    self.refused([answer(), answer("m2", use=usage(**{key: value}))], key, 2)
            bad = usage()
            del bad[key]
            self.refused([answer(), answer("m2", use=bad)], key, 2)
            entry = dict(usage(), type="advisor_message")
            del entry[key]
            self.refused([answer(use=usage(iterations=[entry]))], key, 1)
        self.refused([answer(use=usage(cache_creation={"ephemeral_5m_input_tokens": 0}))], "ephemeral_1h", 1)

    def test_b8_no_answer_at_all(self):
        self.refused([answer("s", "<synthetic>", use=usage(0, out=0))], "no answer to count")

    def test_b8_text_of_the_file_is_never_printed(self):
        for data, line in ((b"SECRET\n", 1), (self.GOOD + b'{"SECRET": \n', 2),
                           (json.dumps(answer(model="SECRET x")).encode("utf-8"), 1)):
            self.assertNotIn("SECRET", self.refused(data, "", line))

    def test_b8_an_unplanned_error_is_exit_two(self):
        with mock.patch.object(run_usage, "report", side_effect=RuntimeError("SECRET")):
            self.assertNotIn("SECRET", self.refused(self.GOOD, "internal: RuntimeError"))


class CommandTests(Case):
    def command(self, *argv, **more):
        return subprocess.run([sys.executable, str(SOURCE)] + [str(a) for a in argv], stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=60, **dict({"stdout": subprocess.PIPE}, **more))

    def test_b9_exit_codes(self):
        good = self.file([answer()])
        done = self.command(good)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertTrue(done.stdout.endswith("total tokens=2\n"))
        for argv in ((), (good, good), (good, "--since"), (good, "--sum"), (good, "--bad")):
            with self.subTest(argv=argv[1:]):
                done = self.command(*argv)
                self.assertEqual((done.returncode, done.stdout), (2, "unknown\n"))
                self.assertIn("usage error", done.stderr)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no FIFO on this system")
    def test_b8_a_fifo_is_refused_at_once(self):
        path = self.file([answer()]).parent / "fifo"
        os.mkfifo(str(path))
        done = self.command(path)
        self.assertEqual((done.returncode, done.stdout), (2, "unknown\n"))
        self.assertIn("not a regular file", done.stderr)

    def test_b9_figures_that_cannot_be_written_are_exit_two(self):
        read, write = os.pipe()
        os.close(read)
        try:
            self.assertEqual(self.command(self.file([answer()]), stdout=write).returncode, 2)
        finally:
            os.close(write)

    def test_b9_every_error_of_the_output_stream_is_exit_two(self):
        path = self.file([answer()])
        for name in ("write", "flush"):
            for error in (OSError, ValueError, AttributeError):
                with self.subTest(name=name, error=error.__name__):
                    out, err = io.StringIO(), io.StringIO()
                    with mock.patch.object(sys, "stdout", mock.Mock(wraps=out, **{name + ".side_effect": error})), \
                            contextlib.redirect_stderr(err):
                        self.assertEqual(run_usage.main([str(path)]), 2)

    def test_b9_put_itself_writes_ascii(self):
        out = io.StringIO()
        self.assertTrue(run_usage.put(out, "mod\u00e8le \u6a21\nb"))
        self.assertEqual(out.getvalue(), "mod\\xe8le \\u6a21\\nb\n")
        code, out, err = call(self.file([answer()]).parent / "mod\u00e8le")
        self.assertEqual((code, out, err.count("\n")), (2, "unknown\n", 1))
        self.assertIn("mod\\xe8le: ", err)

    def test_b9_each_line_is_written_and_flushed_alone(self):
        path = self.file([answer()])
        stream = mock.Mock(spec=["write", "flush"])
        with mock.patch.object(sys, "stdout", stream):
            self.assertEqual(run_usage.main([str(path)]), 0)
        self.assertEqual(stream.mock_calls, [step for line in self.lines([answer()])
                                             for step in (mock.call.write(line + "\n"), mock.call.flush())])

    def test_b9_a_failure_after_a_good_line_is_exit_2(self):
        path = self.file([answer()])
        count = len(self.lines([answer()]))
        self.assertGreater(count, 2)
        stream = mock.Mock(spec=["write", "flush"])
        stream.write.side_effect = [None, OSError()] + [None] * (count - 2)
        with mock.patch.object(sys, "stdout", stream):
            self.assertEqual(run_usage.main([str(path)]), 2)
        self.assertEqual(stream.write.call_count, count)

    def test_b9_help_is_under_60_lines(self):
        done = self.command("--help")
        self.assertEqual(done.returncode, 0)
        self.assertLess(len(done.stdout.splitlines()), 60)
        self.assertIn("--since", done.stdout)

    def test_b1_the_file_is_only_read(self):
        path = self.file([answer()])
        before = path.read_bytes(), sorted(path.parent.iterdir())
        call(path)
        self.assertEqual((path.read_bytes(), sorted(path.parent.iterdir())), before)


if __name__ == "__main__":
    unittest.main()
