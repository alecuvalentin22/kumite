import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import argparse
import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import save_answer  # noqa: E402
from run_usage import plain  # noqa: E402

SOURCE = ROOT / "tools" / "save_answer.py"
WHITE = "".join(sign for sign in map(chr, range(sys.maxunicode + 1)) if sign.isspace())
SECRET = "zebra-words"                     # in every message here; no output may hold it
MESSAGE = "First %s\r\nLoaded kit: 0.0.0 (x)\n\n  caf\u00e9 \u2028 \U0001f600\ttail  \nno line feed" % SECRET


def text(value=MESSAGE):
    return {"type": "text", "text": value}


def tool(name="Bash", ident="call-1", **given):
    return {"type": "tool_use", "id": ident, "name": name, "input": given}


def handback(message=MESSAGE, ident="call-1"):
    return tool("SubagentHandback", ident, message=message)


def answer(*blocks, ident="m1", stop="end_turn"):
    return {"type": "assistant", "message": {"id": ident, "role": "assistant", "content": list(blocks),
                                             "stop_reason": stop}}


def result(ident="call-1", **more):
    block = dict({"type": "tool_result", "tool_use_id": ident, "content": "ok"}, **more)
    return {"type": "user", "message": {"role": "user", "content": [block]}}


START = {"type": "user", "message": {"role": "user", "content": "the brief"}}
THINKING = {"type": "thinking", "thinking": "t"}


def printed(**more):
    """The object of `claude -p --output-format json`; a value of None leaves the key out."""
    item = dict({"type": "result", "subtype": "success", "is_error": False, "result": MESSAGE, "num_turns": 1}, **more)
    return json.dumps({key: value for key, value in item.items() if value is not None}).encode("utf-8")


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # a printed path is escaped (S18): no test may expect the path of its folder as it is
        # Windows refuses the escape character in every file name, so there the name goes without it
        self.root = Path(tmp.name).resolve() / ("caf\u00e9" if os.name == "nt" else "caf\u00e9\x1b")
        self.root.mkdir()
        self.target = self.root / "saved.md"

    def file(self, data, name="source"):
        path = self.root / name
        path.write_bytes(data)
        return path

    def run_tool(self, kind, data, *more, status=None):
        argv = ["--from", self.file(data), "--kind", kind, "--to", self.target] + list(more)
        if status is not None:
            argv += ["--exit-file", self.file(status, "status")]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = save_answer.main([str(arg) for arg in argv])
        self.assertNotIn(SECRET, out.getvalue() + err.getvalue())
        return code, out.getvalue(), err.getvalue()

    def saved(self, kind, data, message=MESSAGE, **more):
        code, out, err = self.run_tool(kind, data, **more)
        self.assertEqual((code, err), (0, ""))
        raw = message.encode("utf-8")
        self.assertEqual(self.target.read_bytes(), raw)
        self.assertEqual(out, "saved %d bytes sha256 %s %s\n" % (len(raw), hashlib.sha256(raw).hexdigest(),
                                                               plain(str(self.target))))
        self.target.unlink()

    def refused(self, code, kind, data, reason, **more):
        """No target is left behind, nothing is on stdout, and stderr has one line."""
        got, out, err = self.run_tool(kind, data, **more)
        self.assertEqual((got, out, err.count("\n")), (code, "", 1), err)
        self.assertIn(reason, err)
        self.assertFalse(os.path.lexists(str(self.target)))

    def child(self, command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, source=SOURCE, **more):
        env = {name: value for name, value in os.environ.items() if not name.startswith("PYTHON")}
        env.update(more, COLUMNS="80")
        try:
            done = subprocess.run([sys.executable, str(source)] + command, env=env, stdout=stdout, stderr=stderr, timeout=30)
        except subprocess.TimeoutExpired:
            self.fail("the tool hangs")
        self.assertNotIn(b"Traceback", (done.stdout or b"") + (done.stderr or b""))
        return done

    @staticmethod
    def lines(*records):
        return "".join(json.dumps(item) + "\n" for item in records).encode("utf-8")


class TextTests(Case):
    def test_c2_the_whole_file_is_the_message(self):
        for message in (MESSAGE, "a\n", "a\r\n", "\n\na", "\ufeffa", "a\0b"):
            with self.subTest(message=message):
                self.saved("text", message.encode("utf-8"), message, status=b"0\n")

    def test_c2_another_number_is_a_failed_run(self):
        for status in (b"1\n", b"10\n", b"124\n"):
            self.refused(1, "text", b"a", "failed run", status=status)

    def test_c2_an_unknown_status(self):
        for status in (b"", b"0", b"0\n\n", b"0\r\n", b" 0\n", b"-1\n", b"+0\n", b"x\n", b"0\n0\n", b"\xd9\xa0\n",
                       b"00\n", b"01\n"):
            with self.subTest(status=status):
                self.refused(2, "text", b"a", "not an exit status", status=status)

    def test_c2_the_status_file_is_needed_and_must_be_readable(self):
        self.assertEqual(self.run_tool("text", b"a")[0], 2)
        for path in (self.root / "gone", self.root, ""):
            code, out, err = self.run_tool("text", b"a", "--exit-file", path)
            self.assertEqual((code, out), (2, ""))
            self.assertIn("cannot read the file", err)
        self.assertFalse(self.target.exists())

    def test_c2_the_status_counts_for_the_other_kinds_too(self):
        for kind, data in (("claude-json", printed()), ("transcript", self.lines(answer(text())))):
            with self.subTest(kind=kind):
                self.saved(kind, data, status=b"0\n")
                self.refused(1, kind, data, "failed run", status=b"3\n")
                self.refused(2, kind, data, "not an exit status", status=b"")

    def test_c8_not_utf8_and_empty(self):
        self.refused(2, "text", b"a\xff", "not UTF-8", status=b"0\n")
        for data in (b"", b" \r\n\t\n", "\u00a0\u2003".encode("utf-8"), WHITE.encode("utf-8")):
            self.refused(1, "text", data, "the message is empty", status=b"0\n")


class ClaudeJsonTests(Case):
    def test_c3_the_message_is_in_result(self):
        self.saved("claude-json", printed() + b"\n")

    def test_c3_a_failed_run(self):
        for more in ({"is_error": True}, {"subtype": "error_max_turns"}, {"is_error": 0}, {"is_error": "false"},
                     {"subtype": "error_during_execution", "is_error": True, "result": None}):
            with self.subTest(more=more):
                self.refused(1, "claude-json", printed(**more), "failed run")

    def test_c3_an_unknown_completion_or_shape(self):
        for more, reason in (({"is_error": None}, "missing"), ({"subtype": None}, "missing"),
                             ({"is_error": True, "subtype": None}, "missing"), ({"type": "assistant"}, "type result"),
                             ({"type": None}, "type result"), ({"result": None}, "not a string"),
                             ({"result": [SECRET]}, "not a string")):
            with self.subTest(more=more):
                self.refused(2, "claude-json", printed(**more), reason)
        for data in (b"", b"[" + printed() + b"]", printed() + b"\n" + printed(), b"{", b"[" * 100000,
                     printed()[:-1] + b', "result": "b"}', printed(num_turns=float("nan"))):
            self.refused(2, "claude-json", data, "not one JSON object")

    def test_c8_text_that_is_no_utf8(self):
        self.refused(2, "claude-json", printed(result="a\ud800"), "cannot be written as UTF-8")
        self.refused(2, "claude-json", printed() + b"\xff", "not UTF-8")

    def test_c8_an_empty_message(self):
        self.refused(1, "claude-json", printed(result=" \n"), "the message is empty")


class TranscriptTests(Case):
    def refused_lines(self, code, reason, *records):
        self.refused(code, "transcript", self.lines(*records), reason)

    def test_c4_end_turn_with_one_text_block(self):
        self.saved("transcript", self.lines(START, answer(text("older"), ident="m0"), answer(text())))
        # one message on several lines, the first with no reason yet, another line between them
        self.saved("transcript", self.lines(START, answer(THINKING, stop=None), {"type": "progress"}, answer(text())))
        self.saved("transcript", self.lines(answer(text()), answer(THINKING)))
        self.saved("transcript", self.lines(answer(text())).rstrip(b"\n"))

    def test_c4_other_lines_after_it_do_not_matter(self):
        self.saved("transcript", self.lines(answer(text()), {"type": "system", "message": 5}, START))

    def test_c4_a_hand_back_with_its_result(self):
        for stop in ("tool_use", None):
            self.saved("transcript", self.lines(START, answer(text("beside"), stop=None),
                                                answer(handback(), stop=stop), {"type": "progress"}, result()))
        self.saved("transcript", self.lines(answer(handback(), stop="tool_use"), result("other", is_error=True),
                                            result(is_error=False)))
        odd = [{"type": "user", "message": message} for message in (SECRET, {"content": None}, {"content": [SECRET]})]
        for item in [START] + odd:             # a line that is no result says nothing about the call
            code, out, err = self.run_tool("transcript", self.lines(answer(handback(), stop="tool_use"), item, result()))
            self.assertEqual((code, err), (0, ""))
            self.target.unlink()

    def test_c4_a_stop_reason_that_is_null_or_not_there(self):
        def bare(*blocks):
            item = answer(*blocks)
            del item["message"]["stop_reason"]
            return item
        for name, form in (("null", lambda *blocks: answer(*blocks, stop=None)), ("no key", bare)):
            with self.subTest(name=name):
                code, out, err = self.run_tool("transcript", self.lines(form(handback()), result()))
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(self.target.read_bytes(), MESSAGE.encode("utf-8"))
                self.target.unlink()
                self.saved("transcript", self.lines(form(THINKING), answer(text())))
                self.refused_lines(2, "no last answer that stopped", form(text()))

    def test_c4_a_hand_back_with_no_good_result(self):
        call = answer(handback(), stop="tool_use")
        for records in ((call,), (result(), call), (call, result("call-2")), (call, result(is_error=True)),
                        (call, result(), result(is_error=True)), (call, dict(result(), type="system")),
                        (call, {"type": "user", "message": {"content": [dict(result()["message"]["content"][0],
                                                                             type="text")]}})):
            with self.subTest(records=records):
                self.refused_lines(2, "has no result, or one with an error", *records)

    def test_c4_a_hand_back_that_cannot_be_used(self):
        for call, reason in ((handback(None), "not a string"), (handback([SECRET]), "not a string"),
                             (dict(handback(), input=SECRET), "no usable id or input"),
                             (dict(handback(), id=None), "no usable id or input")):
            with self.subTest(call=call):
                self.refused_lines(2, reason, answer(call, stop="tool_use"), result(call["id"]))
        self.refused_lines(1, "the message is empty", answer(handback(" "), stop="tool_use"), result())

    def test_c4_another_tool_call(self):
        for calls in ((tool(),), (handback(), tool(ident="call-2")), (tool(ident="call-2"), handback()),
                      (handback(), handback(ident="call-2"))):
            with self.subTest(calls=calls):
                # each call on a line of its own, as the harness writes them
                self.refused_lines(2, "not one SubagentHandback alone", *[answer(call, stop="tool_use") for call in calls],
                                   result(), result("call-2"))

    def test_c4_a_block_of_an_unknown_type(self):
        advisor = {"type": "server_tool_use", "id": "srv-1", "name": "advisor", "input": {}}
        for block in (advisor, {"type": "advisor_tool_result", "tool_use_id": "srv-1", "content": []}, {"type": "new"},
                      {"type": ["text"]}, {}):
            with self.subTest(block=block):
                reason = "a block of an unknown type"
                self.refused_lines(2, reason, answer(block, handback(), stop="tool_use"), result())
                self.refused_lines(2, reason, answer(handback(), stop="tool_use"), answer(block, stop="tool_use"), result())
                self.refused_lines(2, reason, answer(block, text()))
                self.refused_lines(2, reason, answer(block, text(), stop="max_tokens"))        # 2 wins over 1
        self.saved("transcript", self.lines(answer(advisor, text("older"), ident="m0"), answer(text())))
        hidden = {"type": "redacted_thinking", "data": "x"}
        self.saved("transcript", self.lines(answer(THINKING, hidden, text())))
        self.saved("transcript", self.lines(answer(THINKING, hidden, text("beside"), handback(), stop="tool_use"), result()))

    def test_c4_not_one_text_block(self):
        self.refused_lines(2, "2 text blocks", answer(text(), text("b")))
        self.refused_lines(2, "2 text blocks", answer(text()), answer(text("b")))
        self.refused_lines(2, "2 text blocks", answer(text()), answer(text("")))
        self.refused_lines(2, "0 text blocks", answer(text(), ident="m0"), answer(THINKING))
        self.refused_lines(2, "not a string", answer({"type": "text"}))
        for empty in ("", "\n"):
            self.refused_lines(1, "the message is empty", answer(text(empty)))

    def test_c4_stopped_for_another_reason(self):
        for stop in (None, "stop_sequence", "refusal", "tool_use", ["end_turn"]):
            with self.subTest(stop=stop):
                self.refused_lines(2, "no last answer that stopped", answer(text(), stop=stop))
        self.refused_lines(2, "no last answer that stopped", answer(text()), answer(THINKING, stop="refusal"))
        self.refused_lines(2, "no last answer that stopped", answer(text(), stop="refusal"), answer(THINKING))
        self.refused_lines(2, "no last answer that stopped", answer(handback(), stop="refusal"), result())
        self.refused_lines(2, "no last answer that stopped", answer(text()), answer(tool()), result())

    def test_c4_a_cut_run_failed(self):
        self.refused_lines(1, "max_tokens", answer(text(), stop="max_tokens"))
        self.refused_lines(1, "max_tokens", answer(THINKING, stop=None), answer(text(), stop="max_tokens"))
        self.refused_lines(1, "max_tokens", answer(handback(), stop="max_tokens"))
        self.refused_lines(2, "no last answer", answer(text()), answer(THINKING, stop="max_tokens"))
        self.saved("transcript", self.lines(answer(text("cut"), ident="m0", stop="max_tokens"), answer(text())))

    def test_c4_lines_that_are_no_records(self):
        good = self.lines(answer(text()))
        for bad in (b"\n", b"[]\n", b"{\n", b"5\n", b"\xff\n", b'{"a": 1, "a": 2}\n'):
            for data in (bad + good, good + bad):
                with self.subTest(data=data[:20]):
                    self.refused(2, "transcript", data, "source:")
        self.refused(2, "transcript", b"", "empty")
        self.refused_lines(2, "no last answer", START)

    def test_c4_an_answer_with_another_shape(self):
        for bad in ({"type": "assistant"}, {"type": "assistant", "message": SECRET},
                    {"type": "assistant", "message": {"content": [text()], "stop_reason": "end_turn"}}):
            self.refused_lines(2, "no message or no id", answer(text()), bad)
        for content in (None, SECRET, [text(), SECRET]):
            bad = answer()
            bad["message"]["content"] = content
            self.refused_lines(2, "not a list of blocks", bad)


class TargetTests(Case):
    def test_c5_an_existing_target_is_never_touched(self):
        self.target.write_bytes(b"old")
        for status in (b"0\n", b"1\n"):        # 2 wins over 1
            code, out, err = self.run_tool("text", b"new", status=status)
            self.assertEqual((code, out), (2, ""))
            self.assertIn("the target exists", err)
        self.assertEqual(self.target.read_bytes(), b"old")

    def test_c5_a_link_in_the_place_of_the_file(self):
        away = self.root / "away"
        self.target.symlink_to(away)
        # the second round is a link that comes after the first look
        for patch in (contextlib.nullcontext(), mock.patch.object(save_answer, "check_free")):
            with patch:
                self.assertEqual(self.run_tool("text", b"new", status=b"0\n")[:2], (2, ""))
            self.assertTrue(self.target.is_symlink())
            self.assertFalse(away.exists())
        self.assertEqual(self.run_tool("text", b"new", status=b"1\n")[0], 2)       # 2 wins over 1

    def test_c5_a_target_that_comes_after_the_first_look(self):
        self.target.write_bytes(b"old")
        with mock.patch.object(save_answer, "check_free"):
            code, out, err = self.run_tool("text", b"new", status=b"0\n")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("cannot create the target (FileExistsError)", err)
        self.assertEqual(self.target.read_bytes(), b"old")

    def test_c5_mode_0600(self):
        old = os.umask(0)
        self.addCleanup(os.umask, old)
        self.assertEqual(self.run_tool("text", b"a", status=b"0\n")[0], 0)
        self.assertEqual(self.target.stat().st_mode & 0o7777, 0o600)

    def test_c5_mode_0600_from_the_first_moment(self):
        self.addCleanup(os.umask, os.umask(0))
        real, modes = os.open, []

        def look(path, flags, *more, **named):
            handle = real(path, flags, *more, **named)
            if flags & os.O_CREAT:
                modes.append(os.fstat(handle).st_mode & 0o7777)
            return handle
        with mock.patch.object(save_answer.os, "open", look):
            self.assertEqual(self.run_tool("text", b"a", status=b"0\n")[0], 0)
        self.assertEqual(modes, [0o600])

    def test_c8_an_error_right_after_the_creation(self):
        real, made = os.open, []

        def keep(path, flags, *more, **named):
            handle = real(path, flags, *more, **named)
            if flags & os.O_CREAT:
                made.append(handle)
            return handle
        look = os.fstat
        for name, broken in (("fstat", lambda handle: look(handle) if handle not in made else self.full()),
                             ("fdopen", lambda handle, mode: self.full())):
            del made[:]
            with self.subTest(name=name), mock.patch.object(save_answer.os, "open", keep):
                with mock.patch.object(save_answer.os, name, broken):
                    self.refused(2, "text", b"a", "cannot write the target (OSError)", status=b"0\n")
                self.assertEqual(len(made), 1)
                with self.assertRaises(OSError):       # the handle is closed
                    look(made[0])

    def test_c8_a_close_that_fails_does_not_skip_the_removal(self):
        real_close, real_fdopen = os.close, os.fdopen

        def close(handle):
            real_close(handle)
            self.full()

        def closes_badly(handle, mode):
            stream = mock.MagicMock()
            stream.__enter__.return_value = real_fdopen(handle, mode)

            def leave(*_):
                stream.__enter__.return_value.close()
                self.full()
            stream.__exit__.side_effect = leave
            return stream
        for name, broken in (("the handle", {"close": close, "fdopen": self.full}), ("the stream", {"fdopen": closes_badly})):
            with self.subTest(name=name), mock.patch.multiple(save_answer.os, **broken):
                self.refused(2, "text", b"a", "cannot write the target (OSError)", status=b"0\n")

    @staticmethod
    def full(*_):
        raise OSError(28, "full")

    def test_c8_a_target_that_cannot_be_made(self):
        for target, reason in ((self.root / "gone" / "a", "cannot create the target (FileNotFoundError)"),
                               (self.root / "source" / "a", "cannot look at the target (NotADirectoryError)"),
                               ("a\0b", "cannot look at the target (ValueError)")):
            self.target = target
            code, out, err = self.run_tool("text", b"a", status=b"0\n")
            self.assertEqual((code, out), (2, ""))
            self.assertIn(reason, err)

    def test_c8_a_read_back_that_differs_or_fails(self):
        real = save_answer.read_file
        for back, reason in ((lambda: b"b", "the read-back differs"),
                             (mock.Mock(side_effect=save_answer.Untrusted("cannot read")), "cannot read"),
                             (mock.Mock(side_effect=MemoryError()), "internal: MemoryError")):
            with mock.patch.object(save_answer, "read_file",
                                   lambda path: back() if path == str(self.target) else real(path)):
                self.refused(2, "text", b"a", reason, status=b"0\n")

    def broken_write(self, before):
        real = os.fdopen

        def broken(handle, mode):
            stream = real(handle, mode)
            stream.write(b"half")
            stream.close()
            before()
            raise OSError(28, "full")
        return mock.patch.object(save_answer.os, "fdopen", broken)

    def test_c8_a_failed_write_leaves_no_file(self):
        with self.broken_write(lambda: None):
            self.refused(2, "text", b"a", "cannot write the target (OSError)", status=b"0\n")

    def test_c8_a_write_of_the_message_that_fails(self):
        real, tried = os.fdopen, []

        def fdopen(handle, mode):
            stream = real(handle, mode)
            self.addCleanup(stream.close)
            whole = stream.write

            def write(data):
                tried.append(data)
                whole(data[:4])                # the disk is full after a part of it
                self.full()
            broken = mock.MagicMock(wraps=stream)
            broken.write.side_effect = write
            broken.__enter__.return_value = broken
            broken.__exit__.side_effect = lambda *_: stream.close()
            return broken
        with mock.patch.object(save_answer.os, "fdopen", fdopen):
            self.refused(2, "text", b"a message", "cannot write the target (OSError)", status=b"0\n")
        self.assertEqual(tried, [b"a message"])        # it was the tool's own write

    def test_c8_only_the_file_of_this_run_is_removed(self):
        def other():
            self.target.rename(self.root / "moved")
            self.target.write_bytes(b"other")
        with self.broken_write(other):
            self.assertEqual(self.run_tool("text", b"a", status=b"0\n")[0], 2)
        self.assertTrue(self.target.exists())
        self.assertEqual(self.target.read_bytes(), b"other")

    def test_c8_a_file_that_cannot_be_removed_is_named(self):
        with self.broken_write(lambda: None), mock.patch.object(save_answer.os, "unlink", side_effect=PermissionError()):
            code, out, err = self.run_tool("text", b"a", status=b"0\n")
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, "error: %s: not saved, and the file could not be removed (PermissionError)\n"
                         % plain(str(self.target)))
        self.assertTrue(self.target.exists())


class SourceTests(Case):
    def test_c8_a_source_that_cannot_be_read(self):
        os.mkfifo(str(self.root / "fifo"))
        status = self.file(b"1\n", "status")   # 2 wins over 1
        for kind in save_answer.KINDS:
            for name in ("gone", "", "fifo"):
                with self.subTest(kind=kind, name=name):
                    done = self.child(["--from", str(self.root / name), "--kind", kind, "--to", str(self.target),
                                       "--exit-file", str(status)])
                    self.assertEqual(done.returncode, 2)
                    self.assertIn(b"not a regular file" if name == "fifo" else b"cannot read the file", done.stderr)
                    self.assertFalse(self.target.exists())

    def test_c8_an_unknown_shape_wins_over_a_failed_run(self):
        self.refused(2, "transcript", self.lines(answer(text(), text())), "2 text blocks", status=b"1\n")
        self.refused(2, "text", b"\xff", "not UTF-8", status=b"1\n")
        self.refused(2, "claude-json", printed(result="\ud800"), "as UTF-8", status=b"1\n")

    def test_c8_usage_errors(self):
        for argv in ([], ["--from", "a", "--to", "b"], ["--from", "a", "--to", "b", "--kind", "codex"],
                     ["--fro", "a", "--to", "b", "--kind", "transcript"]):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(save_answer.main(argv), 2)
            self.assertIn("usage error", err.getvalue())

    def test_c8_an_argument_too_many(self):
        for more in (["extra"], ["--", "extra"], ["--unknown"], ["--unknown=x"]):
            with self.subTest(more=more):
                code, out, err = self.run_tool("text", b"a", *more, status=b"0\n")
                self.assertEqual((code, out), (2, ""))
                self.assertIn("usage error", err)
                self.assertFalse(self.target.exists())

    def test_c7_git_starts_only_with_head(self):
        with mock.patch.object(save_answer.subprocess, "run", side_effect=AssertionError("a program was started")):
            self.saved("text", b"a", "a", status=b"0\n")


class HeadTests(Case):
    def setUp(self):
        super().setUp()
        env = {"HOME": str(self.root), "USERPROFILE": str(self.root), "GIT_CONFIG_GLOBAL": os.devnull,
               "GIT_CONFIG_NOSYSTEM": "1"}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.repo = self.root / "repo"
        self.git("init", "-q", str(self.repo), at=self.root)
        self.old = self.commit("one")
        self.git("checkout", "-q", "-b", "side")
        self.side = self.commit("side")
        self.git("checkout", "-q", "-b", "work", self.old)
        self.head = self.commit("two")

    def git(self, *args, at=None):
        env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t", "-C", str(at or self.repo)] + list(args),
                              env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode().strip()

    def commit(self, name):
        self.git("commit", "-q", "--allow-empty", "-m", name)
        return self.git("rev-parse", "HEAD")

    def report(self, message, folder=None):
        """(exit code, the lines on stderr); the message is saved in any case."""
        with contextlib.suppress(FileNotFoundError):
            self.target.unlink()
        raw = (SECRET + "\n" + message).encode("utf-8")
        code, out, err = self.run_tool("text", raw, "--head", self.repo if folder is None else folder, status=b"0\n")
        self.assertTrue(self.target.exists())
        self.assertEqual(self.target.read_bytes(), raw)
        self.assertRegex(out, r"\Asaved [^\n]+\n\Z")
        return code, err.splitlines()

    def finds(self, message, *expected):
        self.assertEqual(self.report(message), (1, ["finding: " + line for line in expected]))

    def test_the_git_of_the_tests_reads_no_variable_of_a_hook(self):
        other = self.root / "other"
        self.git("init", "-q", str(other), at=self.root)
        self.git("commit", "-q", "--allow-empty", "-m", "another", at=other)
        with mock.patch.dict(os.environ, {"GIT_DIR": str(other / ".git")}):
            self.assertEqual(self.git("rev-parse", "HEAD"), self.head)

    def test_c7_a_good_report(self):
        for form in ("Head: %s\nCommits: %s", "- Head: %s\r\n- Commits: %s\r\n", "  * **Head:** `%s`\n\t- **Commits**: `%s`",
                     "`Head: %s`\n*Commits:* %s", "**Head: %s**\n**Commits: %s**"):
            for commits in (self.head, self.old[:7], "%s, %s" % (self.old, self.head[:12]), "none"):
                with self.subTest(form=form, commits=commits):
                    self.assertEqual(self.report(form % (self.head, commits)), (0, []))
        self.assertEqual(self.report("Head: %s\nCommits: `%s`, `%s`; %s" % (self.head, self.old, self.head, self.old[:9])),
                         (0, []))

    def test_c7_the_mark_and_the_format_are_optional(self):
        for form in ("%s: %s", "- %s: %s", "* %s: %s", "**%s:** %s", "- `%s:` %s"):
            with self.subTest(form=form):
                self.assertEqual(self.report(form % ("Head", self.head) + "\n" + form % ("Commits", "none")), (0, []))

    def test_c7_what_stands_between_and_after_the_shas(self):
        a, b = self.old, self.head[:9]
        for value in (a + ",", a + " ;", a + ".", "`%s`." % a, "**%s**, `%s`; %s , %s." % (a, b, a, b), "%s,%s;" % (a, b),
                      "%s.**" % a, "`none`", "none."):
            for end in ("", " \r\n"):
                with self.subTest(value=value, end=end):
                    self.assertEqual(self.report("Head: %s\nCommits: %s%s" % (self.head, value, end)), (0, []))

    def test_c7_other_text_is_not_judged(self):
        self.assertEqual(self.report("The Head: %s\nOld Commits: %s\nHeads: x\nhead %s\nHead: %s\nCommits: none\n"
                                     % (self.old, self.side, self.side, self.head)), (0, []))

    def test_c7_not_exactly_one_line(self):
        self.finds("no lines", "Head: 0 such lines, not one", "Commits: 0 such lines, not one")
        head, commits = "Head: %s\n" % self.head, "Commits: none\n"
        self.finds(head, "Commits: 0 such lines, not one")
        self.finds(commits, "Head: 0 such lines, not one")
        self.finds(head + commits + "- **Head:** " + self.head, "Head: 2 such lines, not one")
        self.finds(head + commits * 2, "Commits: 2 such lines, not one")

    def test_c7_the_head_value(self):
        def wrong(value, shown):
            self.finds("Head: %s\nCommits: none" % value, "Head: %s is not the HEAD %s" % (shown, self.head))
        wrong(self.head[:12], self.head[:12])
        wrong(self.old, self.old)
        wrong(self.side, self.side)
        for value in ("", SECRET, self.head + " (%s)" % SECRET, self.head + "0",
                      ".", self.head + "..", "." + self.head, "%s, %s" % (self.head, self.old), "%s %s" % ((self.head,) * 2),
                      "%s %s" % (self.head[:20], self.head[20:])):
            wrong(value, "a value that is no sha")

    def test_c7_a_sha_in_capitals_is_the_same_sha(self):
        head, old = self.head.upper(), self.old.upper()
        for commits in ("none", head, "%s, %s" % (old[:9], head)):
            with self.subTest(commits=commits):
                self.assertEqual(self.report("Head: %s\nCommits: %s" % (head, commits)), (0, []))
        for value in (old, head[:12]):
            self.finds("Head: %s\nCommits: none" % value, "Head: %s is not the HEAD %s" % (value, self.head))

    def test_c7_every_blank_and_mark_separates(self):
        for blank in WHITE.replace("\n", "") + ",;`*":       # a line feed ends the line
            for form in ("{0}%s{0}%s", "%s{0}%s{0}", "%s{0}{0}%s{0}\r", " {0} %s, {0}%s {0}"):
                commits = form.format(blank) % (self.old, self.head)
                with self.subTest(commits=commits):
                    self.assertEqual(self.report("Head: %s\nCommits:%s" % (self.head, commits)), (0, []))
            for form in ("{0}%s", "%s{0}", "{0}{0}%s.{0}\r" if blank not in ",;" else "{0}{0}%s{0}.\r"):
                form = form.format(blank)
                with self.subTest(form=form):
                    self.assertEqual(self.report("Head:%s\nCommits:%s" % (form % self.head, form % "none")), (0, []))

    def test_c7_any_other_sign_does_not_separate(self):
        form = "Commits: the value is not `none` or a list of shas of 7 to 40 digits"
        for sign in "\u200b\ufeff\0.:|/-_+&()[]<>'\"":
            with self.subTest(sign=sign):
                self.finds("Head: %s\nCommits: %s%s%s" % (self.head, self.old, sign, self.head), form)
                self.finds("Head: %s%s%s\nCommits: none" % (self.head, sign, self.head),
                           "Head: a value that is no sha is not the HEAD %s" % self.head)

    def test_c7_one_full_stop_at_the_end_of_the_head(self):
        for value in ("%s.", "`%s`.", "**%s.**", "%s ."):
            with self.subTest(value=value):
                self.assertEqual(self.report("Head: %s\nCommits: none" % (value % self.head)), (0, []))

    def test_c7_the_report_of_each_kind_is_checked(self):
        forms = (("text", lambda report: report.encode("utf-8"), b"0\n"),
                 ("claude-json", lambda report: printed(result=report), None),
                 ("transcript", lambda report: self.lines(answer(text(report))), None),
                 ("transcript", lambda report: self.lines(answer(handback(report), stop="tool_use"), result()), None))
        for number, (kind, form, status) in enumerate(forms):
            for sha, code, said in ((self.head, 0, ""),
                                    (self.old, 1, "finding: Head: %s is not the HEAD %s\n" % (self.old, self.head))):
                with self.subTest(number=number, kind=kind, code=code):
                    report = "%s\nHead: %s\nCommits: none" % (SECRET, sha)
                    got, out, err = self.run_tool(kind, form(report), "--head", self.repo, status=status)
                    self.assertEqual((got, err), (code, said))
                    self.assertRegex(out, r"\Asaved [^\n]+\n\Z")
                    self.assertEqual(self.target.read_bytes(), report.encode("utf-8"))
                    self.target.unlink()

    def test_c7_the_commits_value(self):
        def wrong(value, *shown):
            self.finds("Head: %s\nCommits: %s" % (self.head, value), *["Commits: " + line for line in shown])
        form = "the value is not `none` or a list of shas of 7 to 40 digits"
        for value in ("", SECRET, self.old[:6], self.old + "0", "none " + SECRET, "%s %s" % (self.old, SECRET),
                      ",", ".", "none, none", "none " + self.old, self.old + "..", self.old + ".,", "%s. %s" % (self.old, self.head),
                      "%s and %s" % (self.old, self.head), "%s (%s)" % (self.old, self.head[:7]),
                      "[%s]" % self.old):
            wrong(value, form)
        wrong("%s, %s" % (self.head, self.side[:10]),
              "%s is not the HEAD %s or an ancestor of it" % (self.side[:10], self.head))
        absent = "0" * 40
        wrong("%s %s" % (absent, absent[:7]), absent + " names no object", absent[:7] + " names no object")
        wrong("%s %s" % (SECRET, self.side), form, "%s is not the HEAD %s or an ancestor of it" % (self.side, self.head))
        tree = self.git("rev-parse", "HEAD^{tree}")
        wrong(tree, tree + " names 0 commits, not one")

    def test_c7_a_tree_or_a_file_object_is_no_commit(self):
        self.repo.joinpath("file").write_bytes(b"x")
        self.git("add", "file")
        self.head = self.commit("three")
        for name in ("HEAD^{tree}", "HEAD:file"):
            sha = self.git("rev-parse", name)
            for token in (sha, sha[:12]):
                self.finds("Head: %s\nCommits: %s" % (self.head, token), "Commits: %s names 0 commits, not one" % token)

    def test_c7_an_amended_commit_is_old(self):
        self.git("commit", "-q", "--amend", "--allow-empty", "-m", "two again")
        now = self.git("rev-parse", "HEAD")
        self.finds("Head: %s\nCommits: %s" % (self.head, self.head), "Head: %s is not the HEAD %s" % (self.head, now),
                   "Commits: %s is not the HEAD %s or an ancestor of it" % (self.head, now))

    def test_c7_a_branch_with_the_name_of_a_sha(self):
        self.git("branch", self.side[:8], self.head)
        self.finds("Head: %s\nCommits: %s" % (self.head, self.side[:8]),
                   "Commits: %s is not the HEAD %s or an ancestor of it" % (self.side[:8], self.head))

    def test_c7_the_head_is_the_one_of_the_worktree(self):
        other = self.root / "other"
        self.git("worktree", "add", "-q", str(other), "side")
        good = "Head: %s\nCommits: %s" % (self.side, self.side)
        self.assertEqual(self.report(good, other), (0, []))
        self.assertEqual(self.report(good)[0], 1)
        with mock.patch.dict(os.environ, {"GIT_DIR": str(self.repo / ".git")}):     # as in a git hook
            self.assertEqual(self.report(good, other), (0, []))

    def failed(self, reason, folder=None, message=None):
        code, err = self.report(message or "Head: %s\nCommits: %s" % (self.head, self.head), folder)
        self.assertEqual((code, len(err)), (2, 1), err)
        self.assertIn(reason, err[0])

    def test_c8_git_that_fails(self):
        self.failed("git rev-parse failed", self.root)
        self.failed("git rev-parse failed", self.root / "gone")
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(str(self.repo))               # for git an empty path is the current folder
        self.failed("cannot compare the folder", "")
        below = self.repo / "old-worktree"     # what is left of a worktree inside the repository
        below.mkdir()
        self.failed("not the top of a worktree", below)
        for error in (FileNotFoundError(), subprocess.TimeoutExpired("git", 10)):
            with mock.patch.object(save_answer.subprocess, "run", side_effect=error):
                self.failed("git did not run (%s)" % type(error).__name__)
        empty = self.root / "empty"
        self.git("init", "-q", str(empty), at=self.root)
        self.failed("git rev-parse failed", empty)

    def test_c8_a_folder_below_the_top_of_the_worktree(self):
        below = self.repo / "sub"
        below.mkdir()
        below.joinpath("file").write_bytes(b"x")
        self.git("add", "sub")
        self.head = self.commit("three")
        self.failed("not the top of a worktree", below)
        self.assertEqual(self.report("Head: %s\nCommits: none" % self.head), (0, []))

    def test_c8_no_worktree_wins_over_a_run_that_is_not_saved(self):
        for kind, data, status in (("text", b"a", b"1\n"), ("text", b" \n", b"0\n"), ("claude-json", printed(is_error=True), None),
                                   ("transcript", self.lines(answer(text(), stop="max_tokens")), None)):
            for folder, code in ((self.root / "gone", 2), (self.root, 2), (self.repo, 1)):
                with self.subTest(kind=kind, status=status, folder=folder.name):
                    got, out, err = self.run_tool(kind, data, "--head", folder, status=status)
                    self.assertEqual((got, out, err.count("\n")), (code, "", 1))
                    self.assertIn("git rev-parse failed" if code == 2 else "not saved: ", err)
                    self.assertFalse(self.target.exists())

    def test_c8_a_run_that_is_not_saved_asks_only_for_the_worktree(self):
        empty = self.root / "empty"            # a worktree with no commit yet
        self.git("init", "-q", str(empty), at=self.root)
        for data, status in ((b"a", b"1\n"), (b" \n", b"0\n")):
            self.assertEqual(self.run_tool("text", data, "--head", empty, status=status)[:2], (1, ""))
            self.assertFalse(self.target.exists())

    def test_c8_a_head_that_is_not_40_digits(self):
        longer = self.root / "longer"
        self.git("init", "-q", "--object-format=sha256", str(longer), at=self.root)
        self.git("commit", "-q", "--allow-empty", "-m", "one", at=longer)
        self.failed("the HEAD is no sha of 40 digits", longer)

    def test_c7_git_is_asked_after_the_save(self):
        real, seen = subprocess.run, []

        def run(argv, **more):
            seen.append(self.target.read_bytes() if self.target.exists() else None)
            return real(argv, **more)
        with mock.patch.object(save_answer.subprocess, "run", run):
            self.assertEqual(self.report("Head: %s\nCommits: none" % self.head), (0, []))
        self.assertEqual(set(seen), {self.target.read_bytes()})

    def test_c8_an_object_that_git_cannot_read(self):
        path = self.repo / ".git" / "objects" / self.old[:2] / self.old[2:]
        path.chmod(0o600)
        path.write_bytes(b"broken")
        for token in (self.old, self.old[:12]):
            self.failed("git cat-file failed", message="Head: %s\nCommits: %s" % (self.head, token))

    def test_c8_a_line_of_a_report_that_cannot_be_written(self):
        class Full(io.StringIO):
            """Refuses the lines with these numbers, and takes each other one."""
            def __init__(self, *refused):
                super().__init__()
                self.refused, self.tried = refused, []

            def write(self, line):
                self.tried.append(line)
                if len(self.tried) in self.refused:
                    raise OSError(28, "full")
                return super().write(line)
        raw = b"Head: x\nCommits: y"            # two findings
        both = self.report(raw.decode())[1]
        self.assertEqual(len(both), 2)
        # the saved line, the first finding, the second one, all three
        for first, second in (((1,), ()), ((), (1,)), ((), (2,)), ((1,), (1, 2))):
            self.target.unlink()
            out, err = Full(*first), Full(*second)
            with self.subTest(first=first, second=second), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = save_answer.main(["--from", str(self.file(raw)), "--kind", "text", "--to", str(self.target),
                                         "--exit-file", str(self.file(b"0\n", "status")), "--head", str(self.repo)])
            every = both + ["error: a line could not be written"]
            self.assertEqual((code, "".join(err.tried).splitlines()), (2, every))      # each line is tried
            self.assertEqual(err.getvalue().splitlines(), [line for k, line in enumerate(every, 1) if k not in second])
            self.assertEqual((len(out.tried), out.getvalue().count("saved ")), (1, 0 if first else 1))
            self.assertTrue(self.target.exists())
            self.assertEqual(self.target.read_bytes(), raw)

    def test_c8_a_saved_line_on_a_closed_pipe(self):
        reader, writer = os.pipe()             # a pipe with no reader
        os.close(reader)
        self.addCleanup(os.close, writer)
        unwritten = "error: a line could not be written\n"
        finding = "finding: Head: %s is not the HEAD %s\n" % (self.old, self.head)
        for head, folder, said in ((self.old, self.repo, finding + unwritten), (self.head, self.repo, unwritten),
                                   (self.head, self.root, "error: %s: git rev-parse failed (exit 128)\n"
                                    % plain(str(self.root)))):
            raw = ("Head: %s\nCommits: none" % head).encode("utf-8")
            command = ["--from", str(self.file(raw)), "--kind", "text", "--to", str(self.target),
                       "--exit-file", str(self.file(b"0\n", "status")), "--head", str(folder)]
            with self.subTest(said=said):
                done = self.child(command, stdout=writer)
                self.assertTrue(self.target.exists())
                self.assertEqual(self.target.read_bytes(), raw)
                self.target.unlink()
                self.assertEqual((done.returncode, done.stderr.decode("utf-8")), (2, said))

    def test_c8_a_finding_on_a_closed_pipe(self):
        reader, writer = os.pipe()             # a pipe with no reader
        os.close(reader)
        self.addCleanup(os.close, writer)
        raw = ("Head: %s\nCommits: none" % self.old).encode("utf-8")
        command = ["--from", str(self.file(raw)), "--kind", "text", "--to", str(self.target),
                   "--exit-file", str(self.file(b"0\n", "status")), "--head", str(self.repo)]
        done = self.child(command, stderr=writer)
        self.assertEqual((done.returncode, done.stdout[:6]), (2, b"saved "))
        self.assertTrue(self.target.exists())
        self.assertEqual(self.target.read_bytes(), raw)
        self.target.unlink()
        self.assertEqual(self.child(command).returncode, 1)        # the same report, when the line is written

    def test_c8_git_that_fails_late_wins_over_a_finding(self):
        real = subprocess.run
        for word, code, said in (("--disambiguate", 128, b""), ("cat-file", 128, b""), ("--is-ancestor", 128, b""),
                                 ("--is-ancestor", 1, b"error: x"), ("--is-ancestor", 0, b"error: x"),
                                 ("--is-ancestor", 1, b"\n"), ("--is-ancestor", 0, b"\n"), ("--is-ancestor", 0, b" \t"),
                                 ("--is-ancestor", -9, b"")):
            def run(argv, **more):
                if any(arg.startswith(word) for arg in argv):
                    return subprocess.CompletedProcess(argv, code, b"", said)
                return real(argv, **more)
            with self.subTest(word=word, code=code, said=said), mock.patch.object(save_answer.subprocess, "run", run):
                self.failed("failed (exit %d)" % code, message="Head: x\nCommits: %s" % self.old)

    def test_c7_git_is_called_with_a_limit_and_no_locks(self):
        real, seen = subprocess.run, []

        def run(argv, **more):
            seen.append((argv[0], more["timeout"], more["env"]["LC_ALL"], more["env"]["GIT_OPTIONAL_LOCKS"],
                         more["env"].get("GIT_NO_LAZY_FETCH")))
            return real(argv, **more)
        with mock.patch.object(save_answer.subprocess, "run", run):
            self.assertEqual(self.report("Head: %s\nCommits: %s" % (self.head, self.old))[0], 0)
        self.assertEqual(set(seen), {("git", 10, "C", "0", "1")})


class OutputTests(Case):
    def command(self, status=b"0\n"):
        return ["--from", str(self.file(MESSAGE.encode("utf-8"))), "--kind", "text", "--to", str(self.target),
                "--exit-file", str(self.file(status, "status"))]

    def test_c1_help(self):
        done = self.child(["--help"])
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        shown = done.stdout.decode("utf-8")
        self.assertLess(shown.count("\n"), 40)
        for part in ("--from <file> --kind text|claude-json|transcript --to <new file>",
                     "[--exit-file <file>] [--head <worktree>]", "text, the whole", "claude-json, the", "transcript, the",
                     "2.1.337", "Exit codes: 0", " 1 an empty", " 2 anything else", "Not shown:", "The target may be there after exit 2"):
            self.assertIn(part, shown)

    def test_c1_help_beside_a_whole_command_saves_nothing(self):
        whole, good = self.child(["--help"]).stdout, self.command()
        for argv in (good + ["--help"], good + ["-h"], ["-h"] + good, good + ["--", "--help"]):
            with self.subTest(argv=argv):
                done = self.child(argv)
                self.assertEqual((done.returncode, done.stdout, done.stderr), (0, whole, b""))
                self.assertFalse(self.target.exists())

    def test_c8_a_line_that_cannot_be_written(self):
        reader, writer = os.pipe()             # a pipe with no reader
        os.close(reader)
        self.addCleanup(os.close, writer)
        done = self.child(self.command(), stdout=writer)
        self.assertEqual((done.returncode, done.stderr), (2, b"error: a line could not be written\n"))
        self.assertEqual(self.target.read_bytes(), MESSAGE.encode("utf-8"))       # it is there and equal: it stays
        self.target.unlink()
        self.assertEqual(self.child(self.command(b"1\n"), stderr=writer).returncode, 2)
        self.assertEqual(self.child(self.command(b"1\n")).returncode, 1)

    def test_c8_a_help_text_that_cannot_be_written(self):
        reader, writer = os.pipe()
        os.close(reader)
        self.addCleanup(os.close, writer)
        for more in ({}, {"PYTHONUNBUFFERED": "1"}):
            done = self.child(["--help"], stdout=writer, **more)
            self.assertEqual((done.returncode, done.stderr), (2, b"error: a line could not be written\n"))

    def test_c8_each_line_of_the_help_text_is_tried(self):
        whole = self.child(["--help"]).stdout.decode("utf-8").splitlines()
        for argv in (["--help"], ["-h"]):
            out, err = io.StringIO(), io.StringIO()
            real, tried = save_answer.put, []

            def second_fails(stream, line):
                tried.append(line)
                return len(tried) != 2 and real(stream, line)
            with mock.patch.object(save_answer, "put", second_fails), contextlib.redirect_stdout(out), \
                    contextlib.redirect_stderr(err):
                code = save_answer.main(argv)
            self.assertEqual((code, err.getvalue()), (2, "error: a line could not be written\n"))
            self.assertEqual(out.getvalue().splitlines(), whole[:1] + whole[2:])

    def test_c8_a_help_text_on_a_python_that_hides_the_error(self):
        class Full(io.StringIO):
            def write(self, text):
                raise OSError(28, "full")

        def hides(parser, message, file=None):         # what argparse does on newer versions
            with contextlib.suppress(OSError):
                (file or sys.stdout).write(message)
        err = io.StringIO()
        with mock.patch.object(argparse.ArgumentParser, "_print_message", hides), \
                contextlib.redirect_stdout(Full()), contextlib.redirect_stderr(err):
            try:
                code = save_answer.main(["--help"])
            except SystemExit as end:
                code = end.code
        self.assertEqual((code, err.getvalue()), (2, "error: a line could not be written\n"))

    def test_c8_a_finding_that_cannot_be_written(self):
        with mock.patch.object(save_answer, "findings", return_value=["a", "b"]), \
                mock.patch.object(save_answer, "put", side_effect=[True, False, True, True]) as put:
            self.assertEqual(self.run_tool("text", b"a", "--head", "x", status=b"0\n")[0], 2)
        self.assertEqual([call[0][1] for call in put.call_args_list[1:]],
                         ["finding: a", "finding: b", "error: a line could not be written"])
        self.assertTrue(self.target.exists())
        self.assertEqual(self.target.read_bytes(), b"a")

    def test_c6_the_line_is_one_line_for_any_target(self):
        self.target = self.root / "caf\u00e9\nb"
        code, out, err = self.run_tool("text", b"a", status=b"0\n")
        self.assertEqual((code, err, out.count("\n")), (0, "", 1))
        self.assertTrue(out.endswith("caf\\xe9\\nb\n"))

    def test_c8_an_error_is_one_line_for_any_path(self):
        odd = self.root / "a\nb\r\x1b[1m\u2028"
        shown = "a\\nb\\r\\x1b[1m\\u2028: "
        good = self.command()
        for name, value in (("--from", odd), ("--exit-file", odd), ("--to", odd / "x"), ("--head", odd)):
            with self.subTest(name=name):
                command = list(good)
                if name in command:
                    command[command.index(name) + 1] = str(value)
                else:
                    command += [name, str(value)]
                done = self.child(command)
                err = done.stderr.decode("utf-8")
                self.assertEqual((done.returncode, len(err.splitlines()), err.count("\n")), (2, 1, 1))
                self.assertIn(shown if name != "--to" else shown.replace(": ", "/x: "), err)

    def test_an_error_of_the_tool_is_exit_2(self):
        with mock.patch.object(save_answer, "message_of", side_effect=RuntimeError(SECRET)):
            code, out, err = self.run_tool("text", b"a", status=b"0\n")
        self.assertEqual((code, out, err), (2, "", "error: internal: RuntimeError\n"))

    def test_c5_the_tool_writes_only_its_target(self):
        kit = self.root / "kit"
        kit.mkdir()
        for name in ("save_answer.py", "run_usage.py"):
            shutil.copy(str(ROOT / "tools" / name), str(kit / name))
        cache = self.root / "cache"            # some builds of Python keep the bytecode in another place
        done = self.child(self.command(), source=kit / "save_answer.py", PYTHONPYCACHEPREFIX=str(cache))
        self.assertEqual((done.returncode, list(cache.rglob("run_usage*"))), (0, []))
        self.assertEqual(sorted(os.listdir(str(kit))), ["run_usage.py", "save_answer.py"])


if __name__ == "__main__":
    unittest.main()
