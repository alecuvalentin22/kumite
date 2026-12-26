import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import hashlib
import http.client
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import agora_call  # noqa: E402

TOKEN = 'made-up"token\\0123'          # a quote and a backslash: JSON writes them in another way
LOCAL = "http://127.0.0.1:8080"
LINE = "- Agora: %s, demo, coordinator, owner"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.seen.append((self.command, self.path, self.headers, body))
        status, headers, data = self.server.answer
        self.wfile.write(status) if isinstance(status, bytes) else self.send_response(status)     # a raw line, or a number
        for name, value in dict({"Content-Length": len(b"".join(data))}, **headers).items():
            for one in value if isinstance(value, list) else [value]:       # [] sends no such header
                self.send_header(name, one)
        self.end_headers()
        for piece in data:
            with contextlib.suppress(OSError):
                self.wfile.write(piece)
                self.wfile.flush()
            if len(data) > 1:
                time.sleep(0.05)

    do_GET = do_POST

    def log_message(self, *args):
        pass


def run(*argv, token=TOKEN, **env):
    out, err = io.StringIO(), io.StringIO()
    if token is not None:
        env["AGORA_TOKEN"] = token
    with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        if token is None:
            os.environ.pop("AGORA_TOKEN", None)
        code = agora_call.main([str(a) for a in argv])
    return code, out.getvalue(), err.getvalue()


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def file(self, name, text):
        (self.dir / name).write_text(text, encoding="utf-8")
        return self.dir / name

    def server(self, status=200, data=b'{"ok": true}', kind=HTTPServer, host="127.0.0.1", **headers):
        server = kind((host, 0), Handler)
        server.seen, server.answer = [], (status, headers, data if isinstance(data, list) else [data])
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        for end in (thread.join, server.server_close, server.shutdown):
            self.addCleanup(end)
        server.url = "http://127.0.0.1:%d" % server.server_port
        return server


class CallTests(Case):
    def test_m1_a_call_is_one_post_with_the_token_and_the_json(self):
        server = self.server(data=b'{"offered_at": 1766500000.25, "t": "a\\u001b\\n\\u007f\xc3\xa9"}')
        path = self.file("body.json", '{"scope": "\u00e9"}')
        self.assertEqual(run("--url", server.url, "threads", "--json-file", path),
                         (0, '{"offered_at": 1766500000.25, "t": "a\\u001b\\n\\u007f\\u00e9"}\n', ""))
        run("--url", server.url + "/", "session_end", "--json", '{"session": "s"}')
        run("--url", server.url, "threads")
        self.assertEqual([(method, path, json.loads(body)) for method, path, _, body in server.seen], [
            ("POST", "/api/v1/agora/threads", {"scope": "\u00e9"}), ("POST", "/api/v1/agora/session_end", {"session": "s"}),
            ("POST", "/api/v1/agora/threads", {})])
        self.assertEqual({headers["Authorization"] for _, _, headers, _ in server.seen}, {"Bearer " + TOKEN})

    def test_m1_usage_errors_send_nothing(self):
        server = self.server()
        for argv in (["decide"], ["agora_post"], ["../post"], ["post", "--json", "[]"], ["post", "--json", "{"],
                     ["post", "--json", '{"a": 1, "a": 2}'], ["post", "--json", '{"a": NaN}'],
                     ["post", "--json", "{}", "--json-file", self.file("ok.json", "{}")], ["post", "--focus", "x"],
                     ["post", "--json-file", self.dir / "none"], ["note"], ["post", "--help"], ["-h", "post"],
                     ["post", "--url", server.url], ["post", "--json", "{}", "--json={}"],
                     ["post", "--json-file", self.file("ok.json", "{}")] + ["--json-file", self.file("ok.json", "{}")],
                     ["post", "--json", "", "--json", "{}"], ["post", "--charter", "a", "--charter", "a"]):
            code, out, err = run("--url", server.url, *argv)
            self.assertEqual((code, out, err.count("\n")), (2, "", 1), (argv, err))
        self.assertEqual(server.seen, [])

    def test_m1_the_operations_are_those_of_the_skill(self):
        text = (ROOT / "kit" / "skills" / "oversee.md").read_text(encoding="utf-8")
        named = set(re.findall(r"\bagora_([a-z_]+)\b(?!\.py)", text))
        # described there in words: a reply to a ruling, and the read of one thread
        self.assertEqual(set(agora_call.OPERATIONS), named | {"reply", "thread_get"})

    def test_m3_no_usable_token_is_exit_two_and_nothing_is_sent(self):
        server = self.server()
        for token in (None, "", "short", "has a space in it", "line-break\r\nX: 1", "not-ascii-\u00e9\u00e9"):
            code, out, err = run("--url", server.url, "threads", token=token)
            self.assertEqual((code, out, "AGORA_TOKEN" in err, bool(token) and token in err), (2, "", True, False), token)
        self.assertEqual(server.seen, [])

    def test_m3_the_token_is_never_printed(self):
        # an answer that holds it, as a value, a key, a number, an escape or an error's text, is not shown at all
        escaped = "".join("\\u%04x" % ord(c) for c in TOKEN)
        for token, data in ((TOKEN, json.dumps({"error": "bad token " + TOKEN})), (TOKEN, json.dumps({TOKEN: 1})),
                            (TOKEN, '{"a": "%s"}' % escaped), (TOKEN, json.dumps({"a": repr(TOKEN)})), (TOKEN, TOKEN),
                            ("1234567890", '{"n": 1234567890}'), ("12345678.90", '{"n": 12345678.90}')):
            for status in (200, 401):
                code, out, err = run("--url", self.server(status, data.encode()).url, "threads", token=token)
                self.assertEqual((code, out), (3, ""), data)
                self.assertRegex(err, "held the token.*may have arrived")
                self.assertFalse(token in err or "made-up" in err or "bad" in err)
        near = self.server(data=b'{"n": 123456789}').url
        self.assertEqual(run("--url", near, "threads", token="1234567890")[1], '{"n": 123456789}\n')
        # an answer that is no JSON, one that breaks HTTP, and arguments that hold it
        plain = self.server(500, TOKEN.encode())
        for argv in ([plain.url, "threads"], ["http://%s@127.0.0.1:1" % TOKEN, "threads"], [plain.url, TOKEN],
                     [plain.url, "threads", "--token", TOKEN], [plain.url, "threads", "--json-file", "/no/" + TOKEN]):
            code, out, err = run("--url", *argv)
            self.assertIn(code, (2, 3))
            self.assertNotIn("made-up", out + err)
        with mock.patch.object(agora_call, "ask", side_effect=ValueError("sent " + TOKEN)):
            code, out, err = run("--url", plain.url, "threads")
        self.assertEqual((code, out, "sent" in err), (3, "", False))
        # a secret given by mistake as an argument, with another one in the environment
        for argv in (["threads", "--token", "other-secret"], ["other-secret"]):
            self.assertNotIn("other-secret", run("--url", plain.url, *argv)[2])

    def test_m3_a_json_that_holds_the_token_is_not_sent(self):
        server = self.server()
        self.assertEqual(run("--url", server.url, "post", "--json", json.dumps({"body": ["x" + TOKEN]}))[0], 2)
        self.assertEqual(run("--url", server.url, "post", "--json", '{"n": 1234567890}', token="1234567890")[0], 2)
        # as given, before a number is written anew, and as sent, with the escapes gone
        for text, code in (('{"n": 12345678.90}', 2), ('{"n": "\\u0031\\u0032345678.90"}', 2), ('{"n": 12345678.9}', 0)):
            for given in (["--json", text], ["--json-file", self.file("n.json", text)]):
                self.assertEqual(run("--url", server.url, "post", *given, token="12345678.90")[0], code, given)
        self.assertEqual([json.loads(body) for _, _, _, body in server.seen], [{"n": 12345678.9}] * 2)
        self.assertEqual(run("--url", server.url, "post", "--json", '{"body": ["made-up"]}')[0], 0)

    def test_m4_refused_answers_show_status_and_body(self):
        for status in (400, 404, 409, 429, 500):
            server = self.server(status, b'{"error": "not_found"}')
            code, out, err = run("--url", server.url, "session_end")
            self.assertEqual((code, out, len(server.seen)), (1, '{"error": "not_found"}\n', 1))
            self.assertEqual(("status %d" % status in err, "may have arrived" in err), (True, status == 500))
        with mock.patch.object(sys, "stdout", None), mock.patch.dict(os.environ, AGORA_TOKEN=TOKEN), \
                contextlib.redirect_stderr(io.StringIO()):       # an answer that nobody could read is lost
            self.assertEqual(agora_call.main(["--url", self.server().url, "post"]), 3)

    def test_m4_lost_answers_are_exit_three_with_no_second_try(self):
        for status, data, headers in ((200, b"<html>", {}), (200, b"", {}), (200, b'{"a": ', {}), (404, b"no", {}),
                                      (200, b"12", {}), (200, b'{"a": 1, "a": 2}', {}), (200, b'{"a": "\xff"}', {}),
                                      (200, b'{"a": 1}', {"Content-Length": "99"}), (200, b'{"a": 1e999}', {})):
            server = self.server(status, data, **headers)
            code, out, err = run("--url", server.url, "post")
            self.assertEqual((code, out, len(server.seen), "A write may have arrived" in err), (3, "", 1, True), data)
        server = self.server()
        server.shutdown()
        server.server_close()
        self.assertEqual(run("--url", server.url, "post")[:2], (3, ""))

    def test_m4_an_answer_that_is_not_proven_whole_is_exit_three(self):
        body, size = b'{"a": 1}', "Content-Length"
        chunks = {"Transfer-Encoding": "chunked"}
        sizes = [], ["8", "8"], "8, 8", "-1", "+8", "x", "7", "9"
        for data, headers in [(body, {size: value}) for value in sizes] + [
                (body + b" ", {size: "8"}), (body, {"Content-Range": "bytes 0-7/90"}), (body, chunks),
                (b"8\r\n" + body + b"\r\n0\r\n", dict(chunks, **{size: []})),
                (body, {"X": "1\r\nno header line\r\nTransfer-Encoding: chunked"})]:
            for status in (200, 404, 500):
                code, out, err = run("--url", self.server(status, data, **headers).url, "post")
                self.assertEqual((code, out, "may have arrived" in err), (3, "", True), (headers, status))
        others = 101, 199, 201, 202, 203, 204, 205, 206, 207, 226, 299, 600       # only 200 is a success
        for status, code in [(200, 0), (404, 1), (500, 1)] + [(status, 3) for status in others]:
            self.assertEqual(run("--url", self.server(status, body).url, "post")[:2], (code, "" if code == 3 else '{"a": 1}\n'))
        self.assertEqual(run("--url", self.server(data=body, **{size: "008"}).url, "post")[0], 0)

    def test_m4_the_status_line_is_read_as_it_came(self):
        for line in (b"HTTP/1.1 +200 OK", b"HTTP/1.1  200 OK", b"HTTP/1.1 2_00 OK", b"HTTP/1.0 200 OK", b"HTTP/1.1 0200 OK",
                     b"HTTP/1.1\t200 OK", b"HTTP/1.1 200\tOK", b"HTTP/1.1 200OK", b"HTTP/1.1 20 OK", b"HTTP/1.1 200\x0b",
                     b"http/1.1 200 OK", b" HTTP/1.1 200 OK", b"HTTP/1.10 200 OK", b"HTTP/1.1 200 O\rK", b"HTTP/1.1",
                     b"\r\nHTTP/1.1 200 OK", b"HTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 200 OK"):
            for sent in (line, line.replace(b"200", b"404"), line.replace(b"2_00", b"5_00")):
                code, out, err = run("--url", self.server(sent + b"\r\n").url, "post")
                self.assertEqual((code, out, "may have arrived" in err), (3, "", True), sent)
        for line, code in ((b"200 OK", 0), (b"200", 0), (b"200 ", 0), (b"200 All 2 \xe9", 0), (b"404 No", 1), (b"500", 1)):
            self.assertEqual(run("--url", self.server(b"HTTP/1.1 " + line + b"\r\n").url, "post")[0], code, line)

    def test_m2_a_slow_server_meets_the_time_limit(self):
        # each byte comes in time for a socket; only a limit on the whole call ends this
        server = self.server(data=[b" "] * 40 + [b"{}"])
        start = time.monotonic()
        with mock.patch.object(agora_call, "LIMIT", 0.4):
            code, _, err = run("--url", server.url, "post")
        self.assertEqual(code, 3)
        self.assertIn("in 0.4 seconds", err)
        self.assertLess(time.monotonic() - start, 1.5)

    def test_m2_an_answer_counts_by_the_time_it_came(self):
        # the answer is there when this side looks, and the clock is the test's own: no race
        for came, code, shown in ((29.9, 0, "{}\n"), (30, 3, ""), (31, 3, "")):
            with mock.patch.object(agora_call, "monotonic", side_effect=[1000, 1000 + came]), \
                    mock.patch.object(agora_call, "ask", return_value=(200, b"{}")):
                got, out, err = run("--url", LOCAL, "post")
            self.assertEqual((got, out, "in 30 seconds" in err), (code, shown, code == 3), came)

    def test_m2_no_redirect_and_no_proxy(self):
        other = self.server()
        for status in (301, 302, 303, 307, 308):
            for host in ("127.0.0.1", "localhost"):          # another port, and another host name
                place = "http://%s:%d/x" % (host, other.server_port)
                code, out, err = run("--url", self.server(status, b"{}", Location=place).url, "post")
                self.assertEqual((code, out, "redirect" in err), (3, "", True))
        proxy = {name: other.url for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY", "https_proxy")}
        self.assertEqual(run("--url", self.server().url, "post", no_proxy="", NO_PROXY="", **proxy)[0], 0)
        self.assertEqual(other.seen, [])

    def test_m4_the_script_ends_with_the_code_and_help_names_each_operation(self):
        env = dict(os.environ, AGORA_TOKEN=TOKEN)
        tool = [sys.executable, str(ROOT / "tools" / "agora_call.py")]
        for status, code in ((200, 0), (403, 1), (302, 3)):
            done = subprocess.run(tool + ["--url", self.server(status, b"{}").url, "post"], env=env, timeout=60,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(done.returncode, code, done.stderr)
        text = subprocess.run(tool + ["--help"], timeout=60, stdout=subprocess.PIPE).stdout.decode("ascii")
        for said in ("`8 log lines`", "`eight lines`", "`Last entry: 1`", "a hash broken over", "`1. Do it`", "`+ Do it`"):
            self.assertIn(said, text)          # forms that pass, as NoteTests shows
        self.assertNotIn("anywhere", text)
        for name in agora_call.OPERATIONS:
            self.assertIn(name, text)


class EndpointTests(Case):
    def test_m2_the_connection_goes_to_the_host_and_port_that_were_checked(self):
        places = []

        def connect(connection):
            places.append((type(connection).__name__, connection.host, connection.port))
            raise OSError("no connection in this test")
        with mock.patch.object(http.client.HTTPConnection, "connect", connect):
            for url in ("http://[::1]", "http://[::1]:8080", "http://127.0.0.1"):
                self.assertEqual(run("--url", url, "threads")[0], 3)
        self.assertEqual(places, [("HTTPConnection", "::1", 80), ("HTTPConnection", "::1", 8080), ("HTTPConnection", "127.0.0.1", 80)])

    def test_m2_a_call_reaches_the_ipv6_loopback(self):
        class Six(HTTPServer):
            address_family = socket.AF_INET6
        try:
            server = self.server(kind=Six, host="::1")
        except OSError as err:
            self.skipTest("no IPv6 loopback on this machine: %s" % err)
        self.assertEqual(run("--url", "http://[::1]:%d" % server.server_port, "threads")[:2], (0, '{"ok": true}\n'))
        self.assertEqual(len(server.seen), 1)

    def base(self, url, charter=None):
        """The target that would be called, or None when the tool refuses."""
        with mock.patch.object(agora_call, "ask", return_value=(200, b"{}")) as ask:
            argv = ["--url", url, "threads"] + ([] if charter is None else ["--charter", charter])
            code, _, err = run(*argv)
        self.assertEqual(code, 0 if ask.called else 2, err)
        return ask.call_args[0][0] if ask.called else None

    def test_m2_only_http_on_a_loopback_address_is_called(self):
        self.assertEqual(self.base(LOCAL), ("127.0.0.1", 8080))
        self.assertEqual(self.base("http://[::1]:8080/"), ("::1", 8080))
        self.assertEqual(self.base("http://127.0.0.1"), ("127.0.0.1", 80))
        for url in ("https://127.0.0.1:8080", "https://[::1]", "https://agora.example.com:8443", "http://agora.example.com",
                    "http://localhost:8080", "http://127.0.0.1.example.com", "http://127.1", "http://127x0.0.1", "http://[::2]",
                    "http://0.0.0.0:8080", "http://0x7f000001", "http://[::ffff:127.0.0.1]", "http://2130706433"):
            # an owner's mark, once the way to another host, opens nothing
            marked = self.file("c.md", LINE % url + ", approved 2026-01-02 " + url)
            for charter in ([], ["--charter", marked]):
                with mock.patch.object(socket, "getaddrinfo", side_effect=AssertionError("a lookup")):
                    code, out, err = run("--url", url, "threads", *charter)
                self.assertEqual((code, out, "the tool has no TLS" in err, err.count("\n")), (2, "", True, 1), url)

    def test_m2_a_url_of_another_form_is_refused_with_a_charter_too(self):
        for url in ("http://user@127.0.0.1:8080", "http://127.0.0.1:8080@localhost", "http://127.0.0.1:99999",
                    "http://127.0.0.1:8080/x", "http://127.0.0.1:8080?x", "http://127.0.0.1:8080#x", "127.0.0.1:8080",
                    "ftp://127.0.0.1", "HTTP://127.0.0.1", "http://127.0.0.1:8080\n", "http://127.0.0.1\\@example.com",
                    "http://127.0.0.1:8080//", "http://::1", "http://127.0.0.1:"):
            self.assertIsNone(self.base(url), url)
            self.assertIsNone(self.base(url, self.file("c.md", LINE % url)), url)

    def test_m2_a_charter_that_is_given_names_this_endpoint_on_its_one_line(self):
        good = LINE % LOCAL
        for text in (good, "# Charter\n\n%s\n- Agora is up\n" % good, LINE % (LOCAL + "/"), LINE % ("`%s`" % LOCAL),
                     good + ", approved 2026-01-02 " + LOCAL, "agora:" + LOCAL):
            for url in (LOCAL, LOCAL + "/"):
                self.assertEqual(self.base(url, self.file("c.md", text)), ("127.0.0.1", 8080), text)
        for text in ("", LINE % (LOCAL + "0"), LINE % "http://[::1]:8080", LINE % LOCAL.replace("http", "https"), LINE % "none",
                     good.replace("- Agora:", "- Remote:"), good.replace(",", " "), LINE % ("``%s``" % LOCAL), LINE % ("`" + LOCAL),
                     good + "\n" + good, "- Agora:"):
            self.assertIsNone(self.base(LOCAL, self.file("c.md", text)), text)
        self.assertIsNone(self.base(LOCAL, self.dir / "none.md"))

    def test_m2_an_empty_agora_line_counts_as_a_line(self):
        for empty, called in (("- Agora:", False), ("Agora:   ", False), ("- Agora", True), ("- See Agora:", True)):
            for text in (empty + "\n" + LINE % LOCAL, LINE % LOCAL + "\n" + empty):
                self.assertEqual(self.base(LOCAL, self.file("c.md", text)) is not None, called, text)


class NoteTests(Case):
    LOG = "# Log\n\n## 1 - one\n- Intent: a\n\n## 2 - two\n- Done: b\n"
    UNITS = ("| unit | state | wait |\n|---|---|---|\n| U1 first | running - start, agent a1 | |\n| `U2` | Review | |\n"
             "| U3 | planned (dispatching) | |\n| U4 | planned | running |\n| U5 | merged | |\n| U6 | blocked (orphaned) | |\n")
    COST = "unit=U1 kind=implement role=implementer model=A tokens=10 usd=1.00 run=r1\n"
    RUNNING = "Running units: U1 (running), U2 (review), U3 (planned (dispatching)), U6 (blocked (orphaned))\n"

    def next(self, step="Merge U2\nwhen its review ends.", entry=2, count=7, log=LOG, agents=":\n- a1 - U1 - waits on: it"):
        return ("# Next: demo\n\nWritten against:\n- Last log entry: %s - commit none\n- log.md: %s lines, sha256 %s\n"
                "- charter.md: sha256 %s\n\nIntent: 1 old | run: old step\nScratch: none\n\nRunning agents%s\n\n%s\n"
                % (entry, count, hashlib.sha256(log.encode()).hexdigest(), "0" * 64, agents, step))

    def note(self, text=None, token=None, **files):
        files = dict({"log": self.LOG, "units": self.UNITS, "next": text or self.next()}, **files)
        for name, content in files.items():
            if content is None:
                (self.dir / (name + ".md")).unlink()
            else:
                self.file(name + ".md", content)
        with mock.patch.object(agora_call, "ask", side_effect=AssertionError("sent")):
            return run("note", "--focus", self.dir, token=token)

    def refused(self, reason, *args, **files):
        code, out, err = self.note(*args, **files)
        self.assertEqual((code, out, reason in err), (1, "", True), (err, args, files))

    def test_m5_the_note_has_units_and_step_and_cost_only_with_records(self):
        lines = self.RUNNING + "Step: Merge U2 when its review ends.\n"
        self.assertEqual(self.note(), (0, lines, ""))
        self.assertEqual(self.note(token=TOKEN), (0, lines, ""))        # `ask` fails here if it is called
        (self.dir / "cost").mkdir()
        self.assertEqual(self.note(), (0, lines, ""))
        self.file("cost/a.cost", self.COST)
        self.assertEqual(self.note(), (0, lines + "tokens=10; unknown 0, pending 0; usd=1.00; unknown 0, pending 0\n", ""))
        self.file("cost/a.cost", self.COST + self.COST.replace("r1", "r2").replace("1.00", "0.984" + "9" * 40))
        self.assertIn("usd=1.98;", self.note()[1])          # exact, not rounded at 28 digits first
        self.file("cost/a.cost", "bad\n")
        self.refused("a.cost:1")

    def test_m5_a_stale_next_is_refused(self):
        grown = self.LOG + "\n## 3 - three\n- Done: c\n"
        self.refused("next.md is old", log=grown)
        self.refused("next.md is old", log=self.LOG.replace("Intent: a", "Intent: x"))
        self.refused("next.md is old", self.next(entry=1))
        self.refused("next.md is old", self.next(count=6))
        self.refused("no entry", self.next(log="# Log\n", count=1), log="# Log\n")
        self.assertEqual(self.note(self.next(entry=3, count=10, log=grown), log=grown)[0], 0)

    def test_m5_a_file_that_changes_during_the_read_is_refused(self):
        real = agora_call.cost_table.read_records
        (self.dir / "cost").mkdir()
        for name in ("next.md", "log.md", "units.md", "cost/a.cost", "cost/new.cost", "other.md"):
            def change(files):
                records = real(files)
                with open(self.dir / name, "a", encoding="utf-8") as handle:
                    handle.write("\n# more\n")
                return records
            self.file("cost/a.cost", self.COST)
            with self.subTest(name=name), mock.patch.object(agora_call.cost_table, "read_records", change):
                code, out, err = self.note()
                same = name == "other.md"
                self.assertEqual((code, bool(out), "changed during" in err), (0 if same else 1, same, not same))

    def test_m5_the_facts_stand_once_in_one_section(self):
        good = self.next()
        fact = re.search("- log.md: .*", good).group()
        section = good[good.index("Written against:"):good.index("- charter.md")]
        entry = "- Last log entry: 2 - commit none\n"
        for text in (good + "\n" + section, good + "\n## Facts\n", good + "\n**Written against:** old\n",
                     good + fact + "\n", good.replace(fact, fact + "\n" + fact), good.replace(entry, entry * 2),
                     good.replace(entry, "").replace("Merge U2", "Last log entry: 2\nMerge U2"),
                     good.replace(entry, "").replace("Scratch: none", "Last log entry: 2"),
                     good.replace(fact, "").replace("Scratch: none", fact[2:]), good + "log.md has 7 lines\n"):
            self.refused("cannot be read", text)
        # a second fact on any line and in any dress; its twin in the same place holds none
        sha = "sha256 " + "a" * 64
        for more in ("  8 lines, " + sha, "  8 lines", "  " + "A" * 64, "- Last `log` entry: 1", "LAST\nLOG\nentry 1", "8 _lines_",
                     "`last``log` **entry**: 1", "- `8`\n  `Lines`", "lines: 8", "1,008 lines", "- line count: 8",
                     "- charter.md: 8 lines", "- charter.md:\n  " + sha, "- charter.md: %s, 8 lines" % sha):
            for before in ("\n- charter.md", "\nScratch", "\n\nMerge U2", "\n\nRunning agents"):
                self.refused("cannot be read", good.replace(before, "\n" + more + before))
        for more in ("  as it was", "- Last entry: 1", "line 8 of it", "  " + "a" * 40, "8 log lines", "eight lines",
                     "a" * 32 + "\n" + "a" * 32, "- `Charter.md`: `%s`" % sha):
            self.assertEqual(self.note(good.replace("\n- charter.md", "\n" + more + "\n- charter.md"))[0], 0, more)
        headed = good.replace("Written against:", "## Facts\n").replace("Intent:", "## Old\nIntent:")
        self.assertEqual(self.note(headed)[0], 0)
        self.assertEqual(self.note(good.replace("log.md:", "`log.md`:") + "\nRead log.md.\n")[0], 0)
        for old, new in (("Written against:", "Older:"), ("Last log entry: 2", "Entry: 2"), (" 7 lines,", ""),
                         ("Scratch: none", "Last log entry: 1"), ("Scratch: none", "The last log entry says it")):
            self.refused("cannot be read", self.next().replace(old, new))

    def test_m5_a_step_that_is_not_clear_is_refused(self):
        for step in ("", "- a2 - U2 - waits on: it", "## Then", "none", "<the one next step>"):
            self.refused("no clear step", self.next(step))
        for step in ("- Do it", "* Do it", "# Do it", "None."):
            self.refused("no clear step", self.next(step))
        for step in ("1. Do it", "+ Do it", "2) Do it"):          # the help says that these pass
            self.assertIn("Step: %s\n" % step, self.note(self.next(step))[1])
        for step in ("Intent: 2 old", "Open decisions: none", "**Scratch:** none", "1. Open\ndecisions: x"):
            self.refused("begins with a label", self.next(step))
        self.assertIn("Step: Merge U2 now: it is ready\n", self.note(self.next("Merge U2 now: it is ready"))[1])
        self.refused("over 500", self.next("x" * 501))
        self.refused("0 `Running agents` lines", self.next().replace("Running agents", "Agents"))
        self.assertIn("Step: 1. Do it\n", self.note(self.next("1. Do it\n\nMore.", agents=": none"))[1])
        self.assertIn("Step: a\\x1b[1m\\xe9\n", self.note(self.next("a\x1b[1m\u00e9"))[1])

    def test_m5_units_that_cannot_be_told_are_refused(self):
        self.refused("units.md", units="| unit | state |\n|---|---|\n| U1 |\n")
        table = "| unit | state |%s\n|---|---|%s\n| U1 | running |%s\n"
        self.assertIn("Running units: U1 (running)\n", self.note(units=table % (" wait |", "---|", " planned |"))[1])
        for more in (" state |", " **State** |", " unit |"):
            self.refused("a column name twice", units=table % (more, "---|", " planned |"))
        self.refused("not one table", units=(table % ("", "", "") + "\n") * 2)
        self.refused("not one table", units="U1 runs\n")
        for state in ("running: a1", "running, a1", "**running**", "review.", "(running)", "running-a1", "review_a1",
                      "blocked (orphaned): a1", "planned (dispatching): a1", "blocked (orphaned, a1)", "planned dispatching"):
            self.refused("does not count it", units="| unit | state |\n|---|---|\n| U1 | %s |\n" % state)
        for state, shown in (("planned (dispatching)", "U1 (planned (dispatching))"), ("blocked (orphaned)", "U1 (blocked (orphaned))"),
                             ("blocked (waits): a1", "none"), ("planned (next): a1", "none"), ("merged", "none")):
            units = "| unit | state |\n|---|---|\n| U1 | %s |\n" % state
            self.assertIn("Running units: %s\n" % shown, self.note(units=units)[1])
        self.refused("no clear name", units="| unit | state |\n|---|---|\n| `;` | running |\n")
        self.assertIn("Running units: none\n", self.note(units="| unit | state |\n|---|---|\n| U1 | runningx |\n")[1])
        for name in ("units", "next", "log"):
            self.note()
            self.refused(name + ".md", **{name: None})

    def test_m5_note_takes_only_a_focus(self):
        self.note()
        for more in (["--url", "http://127.0.0.1:1"], ["--json", "{}"], ["--charter", "x"], ["x"],
                     ["--focus", self.dir], ["--help"], ["-h"]):
            self.assertEqual(run("note", "--focus", self.dir, *more)[:2], (2, ""))
        self.assertEqual(run("note", "--focus", "")[0], 2)
        self.assertEqual([run(one)[0] for one in ("--help", "-h")], [0, 0])


if __name__ == "__main__":
    unittest.main()
