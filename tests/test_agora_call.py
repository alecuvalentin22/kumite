import contextlib
import hashlib
import io
import json
import os
import re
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
REMOTE = "https://agora.example.com:8443"
LINE = "- Agora: %s, demo, coordinator, owner, approved 2026-01-02 %s"


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.seen.append((self.path, self.headers, body))
        status, headers, data = self.server.answer
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        for piece in data if isinstance(data, list) else [data]:
            with contextlib.suppress(OSError):
                self.wfile.write(piece)
                self.wfile.flush()
            if isinstance(data, list):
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

    def server(self, status=200, data=b'{"ok": true}', **headers):
        server = HTTPServer(("127.0.0.1", 0), Handler)
        server.seen, server.answer = [], (status, headers, data)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        server.url = "http://127.0.0.1:%d" % server.server_port
        return server


class CallTests(Case):
    def test_m1_a_call_is_one_post_with_the_token_and_the_json(self):
        server = self.server(data=b'{"offered_at": 1766500000.25, "t": "a\\u001b\\n\\u007f\xc3\xa9"}')
        path = self.file("body.json", '{"scope": "\u00e9"}')
        code, out, err = run("--url", server.url, "threads", "--json-file", path)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, '{"offered_at": 1766500000.25, "t": "a\\u001b\\n\\u007f\\u00e9"}\n')
        run("--url", server.url + "/", "session_end", "--json", '{"session": "s"}')
        run("--url", server.url, "threads")
        self.assertEqual([(path, json.loads(body)) for path, _, body in server.seen], [
            ("/api/v1/agora/threads", {"scope": "\u00e9"}), ("/api/v1/agora/session_end", {"session": "s"}),
            ("/api/v1/agora/threads", {})])
        self.assertEqual({headers["Authorization"] for _, headers, _ in server.seen}, {"Bearer " + TOKEN})

    def test_m1_usage_errors_send_nothing(self):
        server = self.server()
        for argv in (["decide"], ["agora_post"], ["../post"], ["post", "--json", "[]"], ["post", "--json", "{"],
                     ["post", "--json", '{"a": 1, "a": 2}'], ["post", "--json", '{"a": NaN}'],
                     ["post", "--json", "{}", "--json-file", self.file("ok.json", "{}")], ["post", "--focus", "x"],
                     ["post", "--json-file", self.dir / "none"], ["note"]):
            with self.subTest(argv=argv):
                code, out, err = run("--url", server.url, *argv)
                self.assertEqual((code, out, err.count("\n")), (2, "", 1), err)
        self.assertEqual(server.seen, [])

    def test_m1_the_operations_are_those_of_the_skill(self):
        text = (ROOT / "kit" / "skills" / "oversee.md").read_text(encoding="utf-8")
        named = set(re.findall(r"\bagora_([a-z_]+)", text))
        # described there in words: a reply to a ruling, and the read of one thread
        self.assertEqual(set(agora_call.OPERATIONS), named | {"reply", "thread_get"})

    def test_m3_no_usable_token_is_exit_two_and_nothing_is_sent(self):
        server = self.server()
        for token in (None, "", "short", "has a space in it", "line-break\r\nX: 1", "not-ascii-\u00e9\u00e9"):
            with self.subTest(token=token):
                code, out, err = run("--url", server.url, "threads", token=token)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("AGORA_TOKEN", err)
                self.assertFalse(token and token in err)
        self.assertEqual(server.seen, [])

    def test_m3_the_token_is_never_printed(self):
        echo = json.dumps({"error": "bad token " + TOKEN, TOKEN: ["Bearer " + TOKEN]}).encode()
        for status, code in ((200, 0), (401, 1)):
            done = run("--url", self.server(status, echo).url, "threads")
            self.assertEqual(done[:2], (code, '{"error": "bad token [token]", "[token]": ["Bearer [token]"]}\n'))
            self.assertNotIn("made-up", done[2])
        self.assertEqual(run("--url", self.server(data=b'{"n": 1234567890}').url, "threads", token="1234567890")[1],
                         '{"n": [token]}\n')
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
        self.assertEqual(server.seen, [])
        self.assertEqual(run("--url", server.url, "post", "--json", '{"body": ["made-up"]}')[0], 0)

    def test_m4_refused_answers_show_status_and_body(self):
        for status in (400, 404, 409, 429, 500):
            server = self.server(status, b'{"error": "not_found"}')
            code, out, err = run("--url", server.url, "session_end")
            self.assertEqual((code, out), (1, '{"error": "not_found"}\n'))
            self.assertIn("status %d" % status, err)
            self.assertEqual("may have arrived" in err, status == 500)
            self.assertEqual(len(server.seen), 1)
        self.assertEqual(run("--url", self.server(201).url, "post")[0], 0)
        with mock.patch.object(sys, "stdout", None), mock.patch.dict(os.environ, AGORA_TOKEN=TOKEN), \
                contextlib.redirect_stderr(io.StringIO()):       # an answer that nobody could read is lost
            self.assertEqual(agora_call.main(["--url", self.server().url, "post"]), 3)

    def test_m4_lost_answers_are_exit_three_with_no_second_try(self):
        for status, data, headers in ((200, b"<html>", {}), (200, b"", {}), (200, b'{"a": ', {}), (404, b"no", {}),
                                      (200, b"12", {}), (200, b'{"a": 1, "a": 2}', {}), (200, b'{"a": "\xff"}', {}),
                                      (200, b'{"a": 1}', {"Content-Length": "99"}), (200, b'{"a": 1e999}', {})):
            with self.subTest(data=data, status=status):
                server = self.server(status, data, **headers)
                code, out, err = run("--url", server.url, "post")
                self.assertEqual((code, out, len(server.seen)), (3, "", 1))
                self.assertIn("A write may have arrived", err)
        server = self.server()
        server.shutdown()
        server.server_close()
        self.assertEqual(run("--url", server.url, "post")[:2], (3, ""))

    def test_m2_a_slow_server_meets_the_time_limit(self):
        # each byte comes in time for a socket; only a limit on the whole call ends this
        server = self.server(data=[b" "] * 40 + [b"{}"])
        start = time.monotonic()
        with mock.patch.object(agora_call, "LIMIT", 0.4):
            code, _, err = run("--url", server.url, "post")
        self.assertEqual(code, 3)
        self.assertIn("in 0.4 seconds", err)
        self.assertLess(time.monotonic() - start, 1.5)

    def test_m2_no_redirect_and_no_proxy(self):
        other = self.server()
        for status in (301, 302, 303, 307, 308):
            code, out, err = run("--url", self.server(status, b"{}", Location=other.url + "/x").url, "post")
            self.assertEqual((code, out), (3, ""))
            self.assertIn("redirect", err)
        proxy = {name: other.url for name in ("http_proxy", "HTTP_PROXY", "all_proxy", "ALL_PROXY")}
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
        for name in agora_call.OPERATIONS:
            self.assertIn(name, text)


class EndpointTests(Case):
    def base(self, url, charter=None):
        """The target that would be called, or None when the tool refuses."""
        with mock.patch.object(agora_call, "ask", return_value=(200, b"{}")) as ask:
            argv = ["--url", url, "threads"] + ([] if charter is None else ["--charter", charter])
            code, _, err = run(*argv)
        self.assertEqual(code, 0 if ask.called else 2, err)
        return ask.call_args[0][0] if ask.called else None

    def test_m2_loopback_needs_no_charter_and_any_other_does(self):
        self.assertEqual(self.base("http://127.0.0.1:8080"), ("http", "127.0.0.1", 8080))
        self.assertEqual(self.base("http://[::1]:8080/"), ("http", "::1", 8080))
        self.assertEqual(self.base("http://127.0.0.1"), ("http", "127.0.0.1", None))
        for url in ("http://localhost:8080", "http://127.0.0.1.example.com", "https://127.0.0.1", "http://127.1",
                    "http://0.0.0.0:8080", "http://0x7f000001", "http://[::ffff:127.0.0.1]", "http://2130706433", REMOTE):
            with self.subTest(url=url):
                self.assertIsNone(self.base(url))
                self.assertIsNotNone(self.base(url, self.file("c.md", LINE % (url, url))))

    def test_m2_a_url_of_another_form_is_refused_with_a_mark_too(self):
        for url in ("http://user@127.0.0.1:8080", "http://127.0.0.1:8080@localhost", "http://127.0.0.1:99999",
                    "http://127.0.0.1:8080/x", "http://127.0.0.1:8080?x", "http://127.0.0.1:8080#x", "127.0.0.1:8080",
                    "ftp://127.0.0.1", "HTTP://127.0.0.1", "http://127.0.0.1:8080\n", "http://127.0.0.1\\@example.com",
                    "http://127.0.0.1:8080//", "http://::1", "http://127.0.0.1:"):
            with self.subTest(url=url):
                self.assertIsNone(self.base(url))
                self.assertIsNone(self.base(url, self.file("c.md", LINE % (url, url))))

    def test_m2_the_mark_must_be_the_owners_form_for_this_endpoint(self):
        good, other = LINE % (REMOTE, REMOTE), "https://other.example.com"
        for text in (good, "# Charter\n\n%s\n- Agora is up\n" % good, LINE % (REMOTE + "/", REMOTE + "/"),
                     good.replace("approved", "`approved") + "`"):
            with self.subTest(text=text):
                self.assertEqual(self.base(REMOTE, self.file("c.md", text)), ("https", "agora.example.com", 8443))
        for text in (LINE % (REMOTE, other), LINE % (other, REMOTE), LINE % (REMOTE, REMOTE + "0"), "", good + "\n" + good,
                     LINE.split(", approved")[0] % REMOTE, good.replace("2026-01-02", "2026-02-30"),
                     good.replace("2026-01-02 ", ""), good.replace("approved", "not approved"), good + " later",
                     good.replace("- Agora:", "- Remote:"), good.replace("https", "http"),
                     good.replace(", approved", ". Not yet: approved")):
            with self.subTest(text=text):
                self.assertIsNone(self.base(REMOTE, self.file("c.md", text)))
        self.assertIsNone(self.base(REMOTE, self.dir / "none.md"))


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

    def note(self, text=None, **files):
        files = dict({"log": self.LOG, "units": self.UNITS, "next": text or self.next()}, **files)
        for name, content in files.items():
            if content is None:
                (self.dir / (name + ".md")).unlink()
            else:
                self.file(name + ".md", content)
        with mock.patch.object(agora_call, "ask", side_effect=AssertionError("sent")):
            return run("note", "--focus", self.dir, token=None)

    def refused(self, reason, *args, **files):
        code, out, err = self.note(*args, **files)
        self.assertEqual((code, out), (1, ""), err)
        self.assertIn(reason, err)

    def test_m5_the_note_has_units_and_step_and_cost_only_with_records(self):
        lines = self.RUNNING + "Step: Merge U2 when its review ends.\n"
        self.assertEqual(self.note(), (0, lines, ""))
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

    def test_m5_facts_that_are_missing_or_double_are_refused(self):
        for old, new in (("Written against:", "Older:"), ("Last log entry: 2", "Entry: 2"), (" 7 lines,", ""),
                         ("Scratch: none", "Last log entry: 1"), ("Scratch: none", "The last log entry says it")):
            with self.subTest(new=new):
                self.refused("does not give one", self.next().replace(old, new))

    def test_m5_a_step_that_is_not_clear_is_refused(self):
        for step in ("", "- a2 - U2 - waits on: it", "## Then", "none", "<the one next step>"):
            with self.subTest(step=step):
                self.refused("no clear step", self.next(step))
        self.refused("over 500", self.next("x" * 501))
        self.refused("0 `Running agents` lines", self.next().replace("Running agents", "Agents"))
        self.assertIn("Step: 1. Do it\n", self.note(self.next("1. Do it\n\nMore.", agents=": none"))[1])
        self.assertIn("Step: a\\x1b[1m\\xe9\n", self.note(self.next("a\x1b[1m\u00e9"))[1])

    def test_m5_units_that_cannot_be_told_are_refused(self):
        self.refused("units.md", units="| unit | state |\n|---|---|\n| U1 |\n")
        self.refused("no table", units="U1 runs\n")
        self.refused("no clear name", units="| unit | state |\n|---|---|\n| `;` | running |\n")
        self.assertIn("Running units: none\n", self.note(units="| unit | state |\n|---|---|\n| U1 | runningx |\n")[1])
        for name in ("units", "next", "log"):
            self.note()
            self.refused(name + ".md", **{name: None})

    def test_m5_note_takes_only_a_focus(self):
        self.note()
        for more in (["--url", "http://127.0.0.1:1"], ["--json", "{}"], ["--charter", "x"], ["x"]):
            self.assertEqual(run("note", "--focus", self.dir, *more)[:2], (2, ""))
        self.assertEqual(run("note", "--focus", "")[0], 2)


if __name__ == "__main__":
    unittest.main()
