import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import gc
import io
import os
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import research_check  # noqa: E402

SOURCE = ROOT / "tools" / "research_check.py"
HOST = "docs.example.org"
URL = "https://docs.example.org/tool/flags"
QUOTE = "The flag --fast skips the slow check."
FILLER = "This sentence only fills the page with plain words. " * 25       # over 1,000 characters
SHORT_FILLER = "This sentence only fills the page with plain words. " * 6   # 200 to 1,000 characters


def ip4(*parts):
    """An IPv4 address; the leak scan refuses one written out."""
    return ".".join(str(part) for part in parts)


PUBLIC = ip4(8, 8, 8, 8)
PRIVATE = ip4(10, 0, 0, 1)


def child_env(encoding="utf-8"):
    env = {name: value for name, value in os.environ.items() if not name.startswith("PYTHON")}
    env["PYTHONIOENCODING"] = encoding
    return env


def response(body, kind="text/html; charset=utf-8", status="200 OK", headers=(), length=True):
    body = body.encode("utf-8") if isinstance(body, str) else body
    lines = ["HTTP/1.1 " + status] + list(headers)
    if kind is not None:
        lines.append("Content-Type: " + kind)
    if length:
        lines.append("Content-Length: %d" % len(body))
    return "\r\n".join(lines).encode("latin-1") + b"\r\n\r\n" + body


def page(body="<p>%s</p>" % QUOTE, title="Tool flags", filler=FILLER, head=""):
    return "<html><head><title>%s</title>%s</head><body><h1>Flags</h1>%s<p>%s</p></body></html>" % (
        title, head, body, filler)


def redirect(location, status="302 Found"):
    return response("", status=status, headers=["Location: " + location])


class Drip(io.RawIOBase):
    """A stream that gives one byte at a time until it is shut."""

    def __init__(self, data, shut):
        self.rest, self.shut = data, shut

    def readable(self):
        return True

    def readinto(self, buffer):
        if self.shut.wait(0.02):
            return 0
        buffer[:1], self.rest = self.rest[:1], self.rest[1:]
        return 1


class Broken(io.RawIOBase):
    """A stream whose read fails; the `makefile` of a real socket does not fail, only a read does."""

    def __init__(self, error):
        self.error = error

    def readable(self):
        return True

    def readinto(self, buffer):
        raise self.error


class FakeSocket:
    def __init__(self, net, address, host):
        self.net, self.address, self.host = net, address, host
        self.sent = b""
        self.shut = threading.Event()
        self.closed = False
        self.timeout = None

    def settimeout(self, seconds):
        self.timeout = seconds

    def sendall(self, data):
        self.sent += data

    def makefile(self, mode, *rest):
        target = self.sent.split(b" ")[1].decode("ascii")
        data = self.net.pages["https://" + self.host + target]
        if isinstance(data, Exception):
            return io.BufferedReader(Broken(data))
        return io.BufferedReader(Drip(data, self.shut)) if self.net.slow else io.BytesIO(data)

    def shutdown(self, how):
        self.shut.set()

    def close(self):
        self.closed = True


class Case(unittest.TestCase):
    """Each test runs with a lookup and a connection of its own; the real ones fail the test."""

    def setUp(self):
        self.pages = {}
        self.addresses = [PUBLIC]
        self.slow = False
        self.lookups, self.sockets = [], []
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.real_lookup, self.real_connect = research_check.lookup, research_check.connect
        self.getaddrinfo = self.patch(socket, "getaddrinfo", side_effect=AssertionError("real lookup"))
        self.create_connection = self.patch(socket, "create_connection", side_effect=AssertionError("real network"))
        self.patch(research_check, "lookup", side_effect=self.lookup)
        self.patch(research_check, "connect", side_effect=self.connect)

    def patch(self, owner, name, *args, **kwargs):
        patcher = mock.patch.object(owner, name, *args, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def lookup(self, host):
        self.lookups.append(host)
        found = self.addresses
        return found.pop(0) if isinstance(found[0], list) else list(found)

    def connect(self, address, host, seconds):
        self.sockets.append(FakeSocket(self, address, host))
        self.sockets[-1].given = seconds
        return self.sockets[-1]

    def run_tool(self, answer):
        path = self.root / "answer.md"
        path.write_bytes(answer if isinstance(answer, bytes) else answer.encode("utf-8"))
        return self.run_main("--answer", str(path))

    def run_main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = research_check.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def claim(self, **changes):
        fields = {"label": "fetched", "url": URL, "version": "undated", "quote": QUOTE}
        text = "- claim: %s\n" % changes.pop("claim", "The flag skips a check.")
        fields.update(changes)
        return text + "".join("  %s: %s\n" % item for item in fields.items() if item[1] is not None)

    def ask(self, *claims):
        return self.run_tool("Q1: What does the flag do?\n" + "".join(claims))

    def expect(self, line, code, **changes):
        """One question with one claim: its line, the question line and the exit code."""
        result = self.ask(self.claim(**changes))
        status = line.split(":")[0]
        if status == "lead only":
            status = "not verified: only snippets"
        self.assertEqual(result, (code, "Q1.1 %s\nQ1 %s\n" % (line, status), ""))

    def serve(self, body, url=URL, **kwargs):
        self.pages[url] = body if isinstance(body, bytes) else response(body, **kwargs)

    def expect_page(self, line, body, **kwargs):
        """The line for the page alone at the usual URL."""
        self.serve(body, **kwargs)
        self.expect(line, {"pass": 0, "not verified": 1, "not checked": 2}[line.split(":")[0]])


class AnswerFileTests(Case):
    def refuse(self, answer, line, why=""):
        code, out, err = self.run_tool(answer)
        self.assertEqual((code, out), (2, ""), answer)
        self.assertEqual(err.count("\n"), 1)
        self.assertIn("line %d: %s" % (line, why), err, answer)
        self.assertEqual(self.lookups, [])

    def test_fields_in_any_order_blank_lines_and_crlf(self):
        self.serve(page())
        answer = ("\nQ1: One?\n\n- claim: A.\n  quote: %s\n\n  version: undated\n\turl: %s\n  label: fetched\n"
                  "- claim: B.\n  label: snippet\n  url: x\n  version: 1\n  quote: %s\n\nQ2: Two?\nnot verified: no page\n"
                  % (QUOTE, URL, QUOTE))
        want = (1, "Q1.1 pass: undated\nQ1.2 lead only: snippet\nQ1 pass\nQ2 not verified\n", "")
        self.assertEqual(self.run_tool(answer), want)
        self.assertEqual(self.run_tool(answer.replace("\n", "\r\n")), want)

    def test_a_line_ends_only_at_lf_and_a_field_loses_only_spaces_and_tabs(self):
        self.serve(page())
        want = (0, "Q1.1 pass: undated\nQ1 pass\n", "")
        start = "Q1: a\n- claim: A.\n  label: fetched\n  version: undated\n  quote: %s\n  url: \t %s" % (QUOTE, URL)
        for end in ("", "\n", "\r", "\r\n", " \t\r\n", "#part\t \r"):
            self.assertEqual(self.run_tool(start + end), want, repr(end))
        for mark in "\r\x0b\x0c\x1c\x85\u2028\u2029":
            self.assertEqual(self.ask(self.claim(claim="A.%sQ2: b" % mark)), want, repr(mark))
        self.assertEqual(self.ask(self.claim(claim="\u00a0")), want)

    def test_a_tab_may_follow_the_colon_of_a_claim(self):
        self.serve(page())
        for text in ("\tA.", "\t A.", " \tA."):
            first = self.claim().replace("- claim: The flag skips a check.", "- claim:" + text)
            self.assertEqual(self.run_tool("Q1: a\n%sQ2: b\n%s" % (first, self.claim())), (
                0, "Q1.1 pass: undated\nQ2.1 pass: undated\nQ1 pass\nQ2 pass\n", ""), repr(text))

    def test_question_numbers_count_from_1_with_no_gap_and_no_repeat(self):
        end = "not verified: why\n"
        self.refuse("Q2: a\n" + end, 1)
        self.refuse("Q0: a\n" + end, 1)
        self.refuse("Q01: a\n" + end, 1)
        self.refuse("Q1: a\n" + end + "Q3: b\n" + end, 3)
        self.refuse("Q1: a\n" + end + "Q1: b\n" + end, 3)

    def test_empty_file_and_file_with_no_question(self):
        self.refuse("", 1)
        self.refuse("\n \n", 1)
        self.refuse("Some text.\n", 1)
        self.refuse(self.claim(), 1)

    def test_line_of_no_known_form(self):
        for line in ("free text", "- label: fetched", "label: fetched", "  note: x", "  url:x", "- claim:x",
                     "  kind", "not verified:", "Q2:", "Q2:x", "q2: x", " Q2: x", "\u00a0", "\r\r"):
            self.refuse("Q1: a\n" + self.claim() + line + "\n", 7, "a line of no known form")

    def test_repeated_field(self):
        for name in ("label: fetched", "url: " + URL, "version: 1", "quote: " + QUOTE, "quote:"):
            self.refuse("Q1: a\n" + self.claim() + "  %s\n" % name, 7, "repeated field")
        self.refuse("Q1: a\n" + self.claim(kind="absent") + "  kind: absent\n", 8)

    def test_field_outside_a_claim(self):
        self.refuse("Q1: a\n  label: fetched\n", 2, "a field outside a claim")
        self.refuse("Q1: a\n" + self.claim() + "Q2: b\n  label: fetched\n", 8, "a field outside a claim")

    def test_question_with_neither_or_both(self):
        self.refuse("Q1: a\n", 1)
        self.refuse("Q1: a\nQ2: b\nnot verified: why\n", 1)
        self.refuse("Q1: a\nnot verified: why\nQ2: b\n", 3)
        self.refuse("Q1: a\n" + self.claim() + "not verified: why\n", 7)
        self.refuse("Q1: a\nnot verified: why\n" + self.claim(), 3)
        self.refuse("Q1: a\nnot verified: why\nnot verified: why\n", 3)

    def test_not_utf8(self):
        self.refuse(b"Q1: a\nnot verified: \xff\n", 2)

    def test_file_that_cannot_be_read(self):
        for path, why in ((self.root / "none.md", "FileNotFoundError"), (self.root, "not a regular file"),
                          ("a\0b", "ValueError")):
            code, out, err = self.run_main("--answer", str(path))
            self.assertEqual((code, out, err), (2, "", "error: answer file: line 1: %s\n" % why))


class ClaimFieldTests(Case):
    def test_missing_or_empty_field_reads_no_page(self):
        for name in ("label", "url", "version", "quote"):
            for value in (None, ""):
                self.expect("not verified: missing or bad field " + name, 1, **{name: value})
        self.expect("not verified: missing or bad field claim", 1, claim="")
        self.expect("not verified: missing or bad field version", 1, label="snippet", version=None)
        self.assertEqual(self.lookups, [])

    def test_bad_values_read_no_page(self):
        for name, value in (("label", "Fetched"), ("label", "seen"), ("version", "latest"), ("version", "Undated"),
                            ("kind", "present"), ("kind", ""), ("label", "fetched\u00a0"), ("version", "undated\x0c"),
                            ("kind", "absent\u00a0"), ("kind", "absent\r\r")):
            self.expect("not verified: missing or bad field " + name, 1, **{name: value})
        self.assertEqual(self.lookups, [])

    def test_quote_length_counts_after_the_white_space_rule(self):
        self.serve(page("<p>abcde fghijk</p>"))
        self.expect("not verified: quote too short", 1, quote="abcde  \u00a0  fghij")
        self.expect("not verified: quote too short", 1, label="snippet", quote="abcde fghij")
        self.assertEqual(self.lookups, [])
        self.expect("pass: undated", 0, quote="abcde fghijk")

    def test_snippet_reads_no_page(self):
        self.expect("lead only: snippet", 1, label="snippet")
        self.assertEqual(self.lookups, [])

    def test_absent_claim_is_never_checked(self):
        line = "not checked: absence cannot be shown by a quote"
        self.serve(page())
        self.expect(line, 2, kind="absent")
        self.expect(line, 2, kind="absent", label="snippet")
        self.expect(line, 2, kind="absent", quote=None)
        self.assertEqual(self.lookups, [])


class AddressTests(Case):
    def test_url_forms_that_are_refused_with_no_lookup(self):
        for url in ("http://docs.example.org/a", "ftp://docs.example.org/a", "docs.example.org/a", "https:///a",
                    "https://docs.example.org:8443/a", "https://docs.example.org:80/a", "https://docs.example.org:x/a",
                    "https://user@" + HOST + "/a", "https://user:pw@" + HOST + "/a", "https://@" + HOST + "/a",
                    "https://[::1]/a", "https://[/a", "https://%s/a" % PUBLIC, "https://docs..example.org/a",
                    "https://docs.example.org\\.example.net/a", "https://docs.example.org/a b", "https://docs.example.org/a\\b",
                    "https://docs.example.org/1.30/./a", "https://docs.example.org/%ff/a", "https://docs.example.org/%C3/a",
                    "https://docs.example.org/\u00e9", "https://docs.example.org/a\x01b",
                    "https://docs.example.org/1.30/../a", "https://docs.example.org/1.30/%2e%2E/a", "#a"):
            self.expect("not checked: url not allowed", 2, url=url)
        self.assertEqual(self.lookups, [])

    def test_length_of_a_host_name_and_of_a_label(self):
        labels = ["a" * 63] * 3
        longest = "https://%s/a" % ".".join(labels + ["a" * 61])
        self.serve(page(), url=longest)
        self.expect("pass: undated", 0, url=longest)
        self.assertEqual([len(host) for host in self.lookups], [253])
        for host in (".".join(labels + ["a" * 62]), "a" * 64 + ".example.org"):
            self.expect("not checked: url not allowed", 2, url="https://%s/a" % host)
        self.assertEqual(len(self.lookups), 1)

    def test_each_claim_has_its_whole_url_checked(self):
        self.serve(page())
        for end in ("#a b", "#\u00e9", "#\u00a0", "\u00a0", "#\u3000", "\r\r", "#\r\r", "\r ", "\x0b", "#\x0c", "\x85",
                    "#\u2028"):
            self.assertEqual(self.ask(self.claim(), self.claim(url=URL + end)), (
                2, "Q1.1 pass: undated\nQ1.2 not checked: url not allowed\nQ1 not checked\n", ""))

    def test_port_443_an_upper_case_host_and_a_query_are_read(self):
        self.serve(page(), url="https://docs.example.org/tool/flags?a=1")
        self.expect("pass: undated", 0, url="HTTPS://Docs.Example.org:443/tool/flags?a=1")
        self.assertEqual(self.lookups, [HOST])
        self.serve(page(), url="https://docs.example.org/")
        self.expect("pass: undated", 0, url="https://docs.example.org")
        self.serve(page(), url="https://docs.example.org/?a=1")
        self.expect("pass: undated", 0, url="https://docs.example.org?a=1")

    def test_one_address_that_is_not_public_refuses_the_host(self):
        self.serve(page())
        embedded = "0808:0808"
        for address in (PRIVATE, "127.0.0.1", ip4(169, 254, 1, 1), ip4(100, 64, 0, 1), ip4(224, 0, 1, 1),
                        ip4(240, 0, 0, 1), "::1", "fe80::1", "fe80::1%lo0", "fc00::1", "ff0e::1", "fec0::1", "4000::1",
                        "::ffff:" + embedded, "2002:%s::1" % embedded, "2001:0:%s::1" % embedded,
                        "64:ff9b::" + embedded, "64:ff9b:1::" + embedded, "no address"):
            for found in ([PUBLIC, address], [address, PUBLIC], [address]):
                self.addresses = found
                self.expect("not checked: host address not public", 2)
        self.assertEqual(self.sockets, [])

    def test_address_ranges_do_not_depend_on_the_python_version(self):
        """Some versions of `ipaddress` call an address with an IPv4 address inside it public."""
        with mock.patch.multiple(research_check.ipaddress.IPv6Address, is_global=True, is_reserved=False):
            self.assertTrue(research_check.public("2606:4700::1111"))
            for address in ("::ffff:808:808", "2002:808:808::1", "2001:0:808:808::1", "64:ff9b::808:808",
                            "64:ff9b:1::808:808", "fec0::1"):
                self.assertFalse(research_check.public(address), address)

    def test_host_with_no_address(self):
        self.addresses = [[]]
        self.expect("not checked: host address not public", 2)

    def test_connection_goes_to_a_checked_address_and_the_host_is_looked_up_once(self):
        self.serve(page())
        self.addresses = ["2606:4700::1111", PUBLIC]
        self.expect("pass: undated", 0)
        self.assertEqual((self.lookups, [s.address for s in self.sockets]), ([HOST], ["2606:4700::1111"]))
        self.assertTrue(self.sockets[0].closed)
        self.assertIsNotNone(self.sockets[0].timeout)
        self.assertLessEqual(self.sockets[0].timeout, research_check.SECONDS)

    def test_next_checked_address_is_tried_only_when_the_tcp_connection_fails(self):
        self.serve(page())
        self.addresses = ["2606:4700::1111", PUBLIC]
        refused, reset = ConnectionRefusedError(), ConnectionResetError()
        for dialled, handshake, line, code, count in (
                ([refused, mock.Mock()], [], "pass: undated", 0, 2),
                ([refused, refused], [], "not checked: read failed: ConnectionRefusedError", 2, 2),
                ([mock.Mock(), mock.Mock()], [ssl.SSLCertVerificationError("bad")],
                 "not checked: read failed: SSLCertVerificationError", 2, 1),
                ([mock.Mock(), mock.Mock()], [reset], "not checked: read failed: ConnectionResetError", 2, 1)):
            self.create_connection.reset_mock()
            self.create_connection.side_effect = dialled
            tls = FakeSocket(self, PUBLIC, HOST)
            with mock.patch.object(research_check, "connect", self.real_connect), \
                    mock.patch.object(ssl.SSLContext, "wrap_socket", side_effect=handshake + [tls]):
                self.expect(line, code)
            self.assertEqual([call[0][0][0] for call in self.create_connection.call_args_list], self.addresses[:count])

    def test_real_lookup_is_not_reached(self):
        self.serve(page())
        self.expect("pass: undated", 0)
        self.assertEqual((self.getaddrinfo.call_count, self.create_connection.call_count), (0, 0))
        # The guard works: with the tool's own lookup the same run does reach it.
        with mock.patch.object(research_check, "lookup", self.real_lookup):
            code, out, err = self.ask(self.claim())
        self.assertEqual((code, out, err), (2, "Q1.1 not checked: read failed: AssertionError\nQ1 not checked\n", ""))
        self.assertEqual(self.getaddrinfo.call_count, 1)

    def test_lookup_gives_every_address(self):
        self.getaddrinfo.side_effect = None
        self.getaddrinfo.return_value = [(2, 1, 6, "", (PUBLIC, 443)), (30, 1, 6, "", ("::1", 443, 0, 0))]
        self.assertEqual(self.real_lookup(HOST), [PUBLIC, "::1"])

    def test_lookup_asks_for_both_address_families(self):
        """A lookup for one family only would not see the private address of the other one."""
        self.serve(page())
        for found in ({socket.AF_INET: PUBLIC, socket.AF_INET6: "fc00::1"},
                      {socket.AF_INET: PRIVATE, socket.AF_INET6: "2606:4700::1111"}):
            def answer(host, port, family=0, type=0, proto=0, flags=0):
                return [(kind, type, 6, "", (address, port)) for kind, address in found.items() if family in (0, kind)]
            self.getaddrinfo.side_effect = answer
            with mock.patch.object(research_check, "lookup", self.real_lookup):
                self.expect("not checked: host address not public", 2)
        self.assertEqual(self.sockets, [])

    def test_connection_checks_the_certificate_against_the_host_name(self):
        seen = {}

        def wrap(context, sock, server_hostname=None, suppress_ragged_eofs=True):
            seen.update(verify=context.verify_mode, name=context.check_hostname, host=server_hostname, sock=sock,
                        ragged=suppress_ragged_eofs)
            return "tls"
        self.create_connection.side_effect = None
        key_log = self.root / "keys.log"
        self.patch(ssl, "create_default_context", side_effect=AssertionError("can write a key log file"))
        certificates = self.patch(ssl.SSLContext, "load_default_certs")
        with mock.patch.object(ssl.SSLContext, "wrap_socket", wrap), \
                mock.patch.dict(os.environ, {"SSLKEYLOGFILE": str(key_log)}):
            self.assertEqual(self.real_connect(PUBLIC, HOST, 7), "tls")
        self.create_connection.assert_called_once_with((PUBLIC, 443), timeout=7)
        self.assertEqual(seen, {"verify": ssl.CERT_REQUIRED, "name": True, "host": HOST, "ragged": False,
                                "sock": self.create_connection.return_value})
        self.assertFalse(key_log.exists())
        certificates.assert_called_once_with()

    def test_failed_handshake_closes_the_socket(self):
        self.create_connection.side_effect = None
        with mock.patch.object(ssl.SSLContext, "wrap_socket", side_effect=ssl.SSLError("bad")):
            with self.assertRaises(ssl.SSLError):
                self.real_connect(PUBLIC, HOST, 7)
        self.create_connection.return_value.close.assert_called_once_with()

    def test_proxy_settings_are_not_used(self):
        self.serve(page())
        proxy = "http://proxy.example.net:3128"
        with mock.patch.dict(os.environ, {"HTTPS_PROXY": proxy, "https_proxy": proxy, "ALL_PROXY": proxy}):
            self.expect("pass: undated", 0)
        self.assertEqual((self.lookups, self.sockets[0].address), ([HOST], PUBLIC))
        self.assertTrue(self.sockets[0].sent.startswith(b"GET /tool/flags HTTP/1.1\r\n"))

    def test_only_a_plain_get_is_sent(self):
        self.serve(response("", status="302 Found", headers=["Location: /b", "Set-Cookie: a=b"]))
        self.serve(page(), url="https://docs.example.org/b")
        self.expect("pass: undated", 0, url=URL + "#part")
        for sock, path in zip(self.sockets, ("/tool/flags", "/b")):
            lines = sock.sent.decode("ascii").split("\r\n")
            self.assertEqual(lines[0], "GET %s HTTP/1.1" % path)
            self.assertEqual(sorted(lines[1:]), sorted([
                "", "", "Host: " + HOST, "User-Agent: source-check/1.0", "Accept-Encoding: identity",
                "Accept: text/html, text/plain, */*;q=0.5"]))


class RedirectTests(Case):
    def test_same_host_is_followed_and_the_final_path_counts(self):
        for status in ("301 Moved", "302 Found", "303 See Other", "307 Temporary", "308 Permanent"):
            self.serve(redirect("/tool/1.25/flags", status))
            self.serve(page(), url="https://docs.example.org/tool/1.25/flags")
            self.expect("pass: version 1.25 in url path", 0, version="1.25")

    def test_space_after_a_location_is_not_part_of_it(self):
        self.serve(redirect("/b "))
        self.serve(page(), url="https://docs.example.org/b")
        self.expect("pass: undated", 0)

    def test_version_only_in_the_first_path_is_not_found(self):
        self.serve(redirect("https://docs.example.org/latest"), url="https://docs.example.org/1.25/flags")
        self.serve(page(), url="https://docs.example.org/latest")
        self.expect("not verified: version not on the page", 1, url="https://docs.example.org/1.25/flags", version="1.25")

    def test_another_host(self):
        for location in ("https://other.example.org/a", "//other.example.org/a", "https://%s/a" % PRIVATE):
            self.serve(redirect(location))
            self.expect("not checked: redirect to another host", 2)
        self.assertEqual(set(self.lookups), {HOST})

    def test_same_host_under_the_url_rules_again(self):
        for location in ("http://docs.example.org/a", "https://docs.example.org:8443/a", "https://u@" + HOST + "/a",
                         "/a b", "/a\tb", "https://[/a", "/%ff", "/%ff/../b", "/b\u00a0",
                         "https://%s/a" % ".".join(["a" * 63] * 3 + ["a" * 62]), "https://%s.example.org/a" % ("a" * 64),
                         "https://x[::1]/a", "https://[::1]x/a"):
            self.serve(redirect(location))
            self.expect("not checked: url not allowed", 2)

    def test_redirect_to_a_private_address(self):
        self.serve(redirect("/b"))
        self.serve(page(), url="https://docs.example.org/b")
        self.addresses = [[PUBLIC], [PRIVATE]]
        self.expect("not checked: host address not public", 2)
        self.assertEqual(len(self.sockets), 1)

    def test_five_redirects_and_no_more(self):
        for n in range(6):
            self.serve(redirect("/%d" % (n + 1)), url="https://docs.example.org/%d" % n)
        self.serve(page(), url="https://docs.example.org/6")
        self.expect("pass: undated", 0, url="https://docs.example.org/1")
        self.expect("not checked: more than 5 redirects", 2, url="https://docs.example.org/0")


class LimitTests(Case):
    def test_body_limit(self):
        text = (QUOTE + " " + FILLER).ljust(research_check.MAX_BYTES, "x")
        self.assertEqual(research_check.MAX_BYTES, 2000000)
        self.expect_page("pass: undated", text, kind="text/plain")
        self.expect_page("not checked: over 2000000 bytes", text + "x", kind="text/plain")
        self.expect_page("not checked: over 2000000 bytes", text + "x", kind="text/plain", length=False)

    def test_a_read_asks_for_no_more_than_what_is_left_of_the_limit(self):
        reader = research_check.http.client.HTTPResponse
        real_read, asked, got = reader.read, [], []

        def read(answer, amount):
            asked.append((amount, research_check.MAX_BYTES + 1 - sum(got)))
            block = real_read(answer, amount)
            got.append(len(block))
            return block
        with mock.patch.object(reader, "read", read):
            self.expect_page("not checked: over 2000000 bytes", "x" * (research_check.MAX_BYTES + 70000),
                             kind="text/plain", length=False)
        self.assertEqual(sum(got), research_check.MAX_BYTES + 1)
        self.assertEqual([pair for pair in asked if pair[0] > pair[1]], [])

    def test_slow_server_cannot_stretch_the_read(self):
        self.assertEqual(research_check.SECONDS, 20)
        self.patch(research_check, "SECONDS", 0.3)
        self.serve(page())
        self.slow = True
        start = time.monotonic()
        self.expect("not checked: over 0.3 seconds", 2)
        self.assertLess(time.monotonic() - start, 3)
        self.assertTrue(self.sockets[0].shut.is_set())

    def test_socket_that_is_already_shut_is_no_error(self):
        sock = mock.Mock()
        self.assertTrue(research_check.hang_up(sock))
        sock.shutdown.side_effect = OSError()
        try:
            self.assertFalse(research_check.hang_up(sock))
        except OSError:
            self.fail("the error of a shut socket came out")

    def test_slow_lookup_counts(self):
        self.patch(research_check, "SECONDS", 0.2)
        done = threading.Event()
        self.addCleanup(done.set)
        with mock.patch.object(research_check, "lookup", lambda host: done.wait(10) and [PUBLIC]):
            start = time.monotonic()
            self.expect("not checked: over 0.2 seconds", 2)
        self.assertLess(time.monotonic() - start, 3)

    def test_page_that_is_ready_only_at_the_deadline_does_not_count(self):
        self.serve(page())
        real_judge, now = research_check.judge_page, [0]

        def late(*args):
            now[0] = research_check.SECONDS
            return real_judge(*args)
        with mock.patch.object(research_check, "judge_page", late), \
                mock.patch.object(research_check, "time", mock.Mock(monotonic=lambda: now[0])):
            self.expect("not checked: over 20 seconds", 2)

    def test_page_that_is_taken_only_after_the_deadline_does_not_count(self):
        """The page is ready in time; the clock passes the deadline between that and its acceptance."""
        self.serve(page())
        now, given = [0], []

        class Late(threading.Thread):
            def start(self):
                now[0] = 5
                super().start()

            def join(self, timeout=None):
                given.append(timeout)
                super().join(5)
                now[0] = research_check.SECONDS
        with mock.patch.object(research_check, "threading", mock.Mock(Thread=Late)), \
                mock.patch.object(research_check, "time", mock.Mock(monotonic=lambda: now[0])):
            self.expect("not checked: over 20 seconds", 2)
        self.assertEqual(given, [15])

    def test_connection_gets_only_the_time_left(self):
        self.serve(page())
        with mock.patch.object(research_check, "lookup", lambda host: time.sleep(0.1) or [PUBLIC]):
            self.expect("pass: undated", 0)
        self.assertLess(self.sockets[0].given, 19.95)
        self.assertLess(self.sockets[0].timeout, 19.95)

    def test_each_step_checks_the_time_left(self):
        with self.assertRaises(research_check.Unchecked):
            research_check.left(time.monotonic() - 1)
        self.assertGreater(research_check.left(time.monotonic() + 9), 5)

    def test_errors_of_the_connection(self):
        for error, line in ((ConnectionResetError(), "read failed: ConnectionResetError"),
                            (socket.timeout(), "over 20 seconds"), (ssl.SSLError("x"), "read failed: SSLError")):
            self.pages[URL] = error
            self.expect("not checked: " + line, 2)
        self.pages[URL] = b"no http\r\n\r\n"
        self.expect("not checked: read failed: BadStatusLine", 2)

    def test_no_response_is_left_for_the_garbage_collection(self):
        """A response that is not closed well is reported on stderr later, in the middle of another test."""
        gc.collect()
        reported = []
        self.patch(sys, "unraisablehook", lambda found: reported.append(repr(found.exc_value)))
        self.serve(page(), url="https://docs.example.org/b")
        for data in (ConnectionResetError(), socket.timeout(), ssl.SSLError("x"), b"no http\r\n\r\n",
                     response(page()), response(page())[:-1], response(page(), status="404 Not Found"),
                     response(page(), kind="image/png"), redirect("/b"), redirect("https://other.example.org/a")):
            self.pages[URL] = data
            self.ask(self.claim())
        self.patch(research_check, "SECONDS", 0.3)
        self.slow = True
        before = set(threading.enumerate())
        self.ask(self.claim())
        for worker in set(threading.enumerate()) - before:      # the read that is over its time closes its response later
            worker.join(10)
            self.assertFalse(worker.is_alive())
        gc.collect()
        self.assertEqual(reported, [])

    def test_status(self):
        for status in ("404 Not Found", "500 Error", "203 Other", "206 Partial", "304 Not Modified"):
            code = status.split()[0]
            self.serve(page(), status=status)
            self.expect("not checked: status " + code, 2)
        self.serve(page(), status="302 Found")
        self.expect("not checked: status 302", 2)
        self.serve(page(), status="404 Not Found", headers=["Location: /b"])
        self.expect("not checked: status 404", 2)

    def test_body_shorter_than_its_content_length(self):
        self.pages[URL] = response(page())[:-1]
        self.expect("not checked: body shorter than its Content-Length", 2)
        self.expect_page("not checked: bad Content-Length", page(), headers=["Content-Length: x"], length=False)
        self.expect_page("not checked: bad Content-Length", page(), headers=["Content-Length: 9"])

    def test_chunked_body(self):
        body = page().encode("ascii")
        whole = b"%x\r\n%s\r\n0\r\n\r\n" % (len(body), body)
        head = ["Transfer-Encoding: chunked"]
        self.expect_page("pass: undated", response(whole, headers=head, length=False))
        self.expect_page("not checked: read failed: IncompleteRead", response(whole[:-7], headers=head, length=False))

    def test_header_defect_or_another_transfer_encoding(self):
        self.serve(page(), url="https://docs.example.org/b")
        for whole in (response(page()), redirect("/b")):
            self.expect_page("not checked: bad header", whole.replace(b"\r\n\r\n", b"\r\nno header\r\n\r\n", 1))
        for value in ("identity", "gzip, chunked", "chunked ", ""):
            self.expect_page("not checked: bad header", page(), headers=["Transfer-Encoding: " + value])

    def test_compressed_body(self):
        for header in ("Content-Encoding: gzip", "Content-Encoding: br"):
            self.expect_page("not checked: compressed body", page(), headers=[header])
        self.serve(response(b"\x1f\x8b" + page().encode("ascii"), kind="text/plain; charset=latin-1"))
        self.expect("not checked: compressed body", 2)
        self.expect_page("pass: undated", page(), headers=["Content-Encoding: identity"])

    def test_content_types(self):
        for kind in ("text/html", "application/xhtml+xml", "text/plain", "text/markdown", "text/x-markdown", "application/json",
                     "Text/HTML ; charset=UTF-8"):
            self.expect_page("pass: undated", page(), kind=kind)
        for kind in ("application/pdf", "image/png", "text/css", "text/html\u00a0", "", None):
            self.expect_page("not checked: content type not allowed", page(), kind=kind)
        self.expect_page("not checked: content type not allowed", page(), headers=["Content-Type: image/png"])
        self.serve(page(), url="https://docs.example.org/b")
        for header in ("Content-Type: text/html", "Transfer-Encoding: identity"):      # not judged on a redirect
            self.serve("", status="302 Found", headers=["Location: /b", header])
            self.expect("pass: undated", 0)

    def check_charset(self, line, encoding, kind, head="", quote="caf\u00e9 \u20ac 5 for a seat"):
        self.serve(response(page(quote, head=head).encode(encoding), kind=kind))
        self.expect(line, 0 if line.startswith("pass") else 2, quote=quote)

    def content_meta(self, text):
        return '<meta http-equiv="Content-Type" content="text/html;%s">' % text.replace('"', "&quot;")

    def test_each_charset_name_of_the_list(self):
        names = {"utf-8": "utf-8", "utf8": "utf-8", "iso-8859-1": "cp1252", "latin-1": "cp1252", "latin1": "cp1252",
                 "windows-1252": "cp1252", "cp1252": "cp1252", "iso-8859-15": "iso-8859-15"}
        for name, encoding in names.items():
            for form in ("charset=%s", 'charset="%s"', "charset='%s'", " \tx; CharSet =\t%s\t;a=b", "charset; charset=%s"):
                for text in (form % name, form % name.upper()):
                    self.check_charset("pass: undated", encoding, "text/html;" + text)
                    self.check_charset("pass: undated", encoding, "text/plain;" + text)
                    self.check_charset("pass: undated", encoding, "text/html", self.content_meta(text))
            for value in (name, name.upper(), "\t'%s' " % name):
                self.check_charset("pass: undated", encoding, "text/html", '<meta charset="%s">' % value)
        for name in ("us-ascii", "ascii"):
            for kind, head in (("text/html; charset=" + name, ""), ("text/plain; charset=" + name, ""),
                               ("text/html", '<meta charset="%s">' % name)):
                self.check_charset("pass: undated", "ascii", kind, head, quote=QUOTE)
                self.check_charset("not checked: text does not decode with its charset", "utf-8", kind, head)

    def test_no_charset_declaration_is_utf8(self):
        latin = '<meta charset="latin-1">'
        for head in ("", self.content_meta(""), "<!-- %s -->" % latin, "<script>'%s'</script>" % latin,
                     "<style>%s</style>" % latin):
            self.check_charset("pass: undated", "utf-8", "text/html", head)
            self.check_charset("not checked: text does not decode with its charset", "cp1252", "text/html", head)
        self.check_charset("pass: undated", "utf-8", "text/plain", latin)
        self.check_charset("not checked: text does not decode with its charset", "cp1252", "text/plain", latin)

    def test_meta_text_in_other_xhtml_markup_is_no_charset_declaration(self):
        text, latin = "caf\u00e9 5 for a seat", "<meta charset=latin-1 />"      # no quotes: it stands in quoted text
        garbled = text.encode("utf-8").decode("cp1252")
        whole = page("<p>%s</p>" % text)
        for hidden in ("<?x a > %s ?>", "<!--> %s -->", "<!---> %s -->", "<!DOCTYPE html SYSTEM 'a>%s'>",
                       '<!DOCTYPE html SYSTEM "a>%s">'):
            self.serve(hidden % latin + whole, kind="application/xhtml+xml")
            self.expect("pass: undated", 0, quote=text)
            self.expect("not verified: quote not on the page", 1, quote=garbled)
        for source in (whole.replace("<p>", "<p><![CDATA[ <b> %s ]]>" % latin, 1),
                       "<!DOCTYPE html [<!ENTITY a '<b/>%s'>]>" % latin + whole):
            self.serve(source, kind="application/xhtml+xml")
            for quote in (text, garbled):
                self.expect("not checked: XHTML markup that is not read", 2, quote=quote)

    def test_charset_declaration_that_is_not_in_the_list_or_not_single(self):
        refused, good = "not checked: bad charset declaration", '<meta charset="utf-8">'
        for text in ("charset=", "charset", "CHARSET", "charset=no-such-set", "charset=utf-16", "charset=utf_8",
                     "charset=utf-8:", "charset=:utf-8", "charset=utf-8 x", "charset=utf-8\u00a0", "charset=\u00e9",
                     'charset="utf-8', "charset='utf-8\"", "charset=\"'utf-8'\"", 'charset=" utf-8"',
                     "charset=utf-8; charset=utf-8", "charset=utf-8; CHARSET=latin-1", "charset*=utf-8''utf-8",
                     "xcharset=utf-8", "x=charset", "charset\u00a0=utf-8"):
            for kind in ("text/plain;", "text/html;", "application/xhtml+xml;"):
                self.check_charset(refused, "utf-8", kind + text)
            self.check_charset(refused, "utf-8", "text/html;" + text, good)
            self.check_charset(refused, "utf-8", "text/html", self.content_meta(text))
            self.check_charset(refused, "utf-8", "text/html", self.content_meta(text) + good)
            self.check_charset(refused, "utf-8", "text/html", good + self.content_meta(text))
        for value in ("", "no-such-set", "utf-8:", "utf-8 invalid", "utf-8;", "&#10;utf-8", "utf-8&nbsp;"):
            self.check_charset(refused, "utf-8", "text/html", '<meta charset="%s">' % value)
            self.check_charset(refused, "utf-8", "text/html; charset=utf-8", '<meta charset="%s">' % value)

    def test_every_charset_declaration_names_the_same_codec(self):
        refused = "not checked: bad charset declaration"
        utf8, latin = '<meta charset="utf-8">', '<meta charset="latin-1">'
        both = '<meta charset="utf-8" http-equiv="Content-Type" content="text/html; charset=%s">'
        for kind in ("text/html", "application/xhtml+xml"):
            self.check_charset("pass: undated", "utf-8", kind + "; charset=utf-8", utf8 + both % "utf8")
            self.check_charset("pass: undated", "cp1252", kind + "; charset=windows-1252", latin)
            self.check_charset(refused, "utf-8", kind + "; charset=utf-8", latin)
            self.check_charset(refused, "utf-8", kind + "; charset=utf-8", utf8 + latin)
            self.check_charset(refused, "utf-8", kind, utf8 + latin)
            self.check_charset(refused, "cp1252", kind, latin + utf8)
            self.check_charset(refused, "utf-8", kind, both % "latin-1")
            self.check_charset(refused, "iso-8859-15", kind + "; charset=iso-8859-15", latin)

    def test_one_url_is_read_once(self):
        self.serve(page())
        code, out, err = self.ask(self.claim(), self.claim(url=URL + "#other"), self.claim(quote="a quote that is not there"))
        self.assertEqual((code, len(self.sockets)), (1, 1))
        self.serve(page(), status="404 Not Found")
        self.ask(self.claim(), self.claim())
        self.assertEqual(len(self.sockets), 2)

    def test_one_url_in_two_questions_is_read_once(self):
        self.serve(page())
        self.assertEqual(self.run_tool("Q1: a\n%sQ2: b\n%s" % (self.claim(), self.claim())), (
            0, "Q1.1 pass: undated\nQ2.1 pass: undated\nQ1 pass\nQ2 pass\n", ""))
        self.assertEqual((len(self.lookups), len(self.sockets)), (1, 1))


class PageKindTests(Case):
    def test_visible_text_under_200_characters(self):
        thin = "not checked: under 200 characters of visible text"
        hidden = "".join("<%s>%s</%s>" % (tag, FILLER, tag) for tag in ("script", "style", "template", "noscript"))
        self.expect_page(thin, page(filler=""))
        self.expect_page(thin, page(filler=hidden, title="Flags " + FILLER))
        self.expect_page(thin, "<p>%s</p>%s" % (QUOTE, "x" * (198 - len(QUOTE))))
        self.expect_page("pass: undated", "<p>%s</p>%s" % (QUOTE, "x" * (199 - len(QUOTE))))
        self.expect_page(thin, QUOTE, kind="text/plain")

    def test_text_in_an_xhtml_head_is_not_visible(self):
        kind, body = "application/xhtml+xml", "<p>%s</p>" % QUOTE.ljust(76, "x")
        self.expect_page("not checked: under 200 characters of visible text",
                         "<html><head><title>Flags</title>%s</head><body>%s</body></html>" % ("y" * 300, body), kind=kind)
        for head in ("<head><title>Flags</title></head>", "<head/>"):
            self.expect_page("pass: undated", "<html>%s<body>%s%s</body></html>" % (head, body, "y" * 300), kind=kind)

    def check_prefix(self, prefix, source, bound="http://www.w3.org/1999/xhtml"):
        """The page is refused as XHTML; it passes with no prefix, and as HTML."""
        kind, space = "application/xhtml+xml", "http://www.w3.org/1999/xhtml"
        source = source.replace("<html>", '<html xmlns="%s" xmlns:%s="%s">' % (space, prefix, bound))
        self.expect_page("not checked: names with a prefix are not read", source, kind=kind)
        plain = source.replace("<%s:" % prefix, "<").replace("</%s:" % prefix, "</")
        self.expect_page("pass: undated", plain, kind=kind)
        self.expect_page("pass: undated", source)

    def test_an_xhtml_page_with_a_prefixed_start_tag_is_refused(self):
        for prefix in ("x", "_x", "\u00e9"):
            self.check_prefix(prefix, page().replace("head>", prefix + ":head>"))
        for prefix, tag in (("x", "<x:script>var a = 1;</x:script>"), ("x", "a<x:br/>b"), ("o", "<o:p>a</o:p>")):
            self.check_prefix(prefix, page("<p>%s</p><div>%s</div>" % (QUOTE, tag)))

    def test_an_xhtml_page_with_a_prefix_bound_to_svg_is_refused(self):
        self.check_prefix("svg", page('<p>%s</p><div><svg:path d="M0 0"/></div>' % QUOTE), "http://www.w3.org/2000/svg")

    def test_a_prefixed_start_tag_in_xhtml_raw_text_is_refused(self):
        for tag in ("title", "script", "style", "textarea"):
            source = page("<p>%s</p><%s>a <x:b>c</x:b></%s>" % (QUOTE, tag, tag))
            self.check_prefix("x", source)
            for hidden in ("<!-- <x:b> -->", "<![CDATA[ <x:b> ]]>"):      # no tag there
                self.expect_page("pass: undated", source.replace("<x:b>c</x:b>", hidden), kind="application/xhtml+xml")

    def test_no_phrase_is_made_up_out_of_two_noscript_texts(self):
        hidden = "<noscript>Enable</noscript><noscript>JavaScript</noscript>"
        self.expect_page("pass: undated", page("<p>%s</p>%s" % (QUOTE, hidden), filler=SHORT_FILLER))

    def test_two_noscript_texts_are_not_joined(self):
        hidden = "<noscript>Offline</noscript><noscript>Enable JavaScript</noscript>"
        self.expect_page("not checked: page needs a script to show its text",
                         page("<p>%s</p>%s" % (QUOTE, hidden), filler=SHORT_FILLER))

    def test_page_that_needs_a_script(self):
        needs = "not checked: page needs a script to show its text"
        for words in ("Please enable JavaScript.", "JavaScript is required to view this page.",
                      "JavaScript is disabled in your browser.", "Turn  on\nJavaScript.", "Please activate javascript.",
                      "This page requires JavaScript.", "JavaScript required.", "JavaScript disabled.",
                      "JavaScript is needed.", "JavaScript is not enabled.", "JavaScript must be enabled.",
                      "JavaScript needs to be enabled."):
            for body in ("<p>%s</p>" % words, "<noscript>%s</noscript>" % words):
                body += "<p>%s</p>" % QUOTE
                self.expect_page(needs, page(body, filler=SHORT_FILLER))
                self.expect_page("pass: undated", page(body))
        for words in ("The JavaScript guide.", "JavaScript is enabled.", "It needs no JavaScript."):
            self.expect_page("pass: undated", page("<p>%s %s</p>" % (QUOTE, words), filler=SHORT_FILLER))

    def test_script_rule_ends_at_1000_visible_characters(self):
        text = QUOTE + " Please enable JavaScript. "
        self.expect_page("not checked: page needs a script to show its text", "<p>%s</p>" % text.ljust(999, "x"))
        self.expect_page("pass: undated", "<p>%s</p>" % text.ljust(1000, "x"))

    def test_login_page(self):
        login = "not checked: login page"
        self.serve(page("<p>%s 2025-03-01</p><input name=p type='Password'>" % QUOTE))
        self.expect(login, 2, version="2025-03-01")
        for words in ("Sign in", "Log in to read", "LOGIN", "Sign-in - Example"):
            self.expect_page(login, page(title=words))
            self.expect_page(login, page().replace("Flags</h1>", words + "</h1>"))
        self.expect_page(login, page().replace("Flags</h1>", "Sign <b>in</b></h1>"))
        self.expect_page(login, page().replace("<h1>Flags</h1>", "") + "<h1>Sign in")
        self.expect_page(login, page("<p>%s</p><svg><title>Logo</title></svg>" % QUOTE, title="Sign in"))
        for field in ("<INPUT TYPE=password>", "<input type=password type=text>", "<input type='&#112;assword'>"):
            self.expect_page(login, page("<p>%s</p>%s" % (QUOTE, field)))
        self.expect_page("pass: undated", page("<p>%s</p><a type=password>x</a>" % QUOTE))
        self.expect_page("pass: undated", page(title="How to sign in"))
        self.expect_page("pass: undated", page("<p>%s</p><h2>Log in</h2><input type=text>" % QUOTE))

    def test_a_block_tag_in_a_title_or_heading_is_a_space(self):
        for words, line in (("Sign%sin", "not checked: login page"),
                            ("Before you%scontinue", "not checked: consent page")):
            for gap in ("<br>", "<br/>", "</div><div>", "<p>", '<br title="a>b">', "<br title='a>b'>", '<br title="a<b">',
                        "<br title=it's>"):
                self.expect_page(line, page(title=words % gap))
                self.expect_page(line, page().replace("Flags</h1>", words % gap + "</h1>"))

    def test_first_h1_comes_before_any_lower_heading(self):
        self.expect_page("not checked: login page", page().replace("<h1>Flags", "<h2>Menu</h2><h1>Sign in"))
        self.expect_page("pass: undated", page().replace("<h1>Flags", "<h2>Sign in</h2><h1>Flags"))

    def test_an_empty_first_heading_is_still_the_first(self):
        for headings in ("<h1><img></h1><h2>Sign in</h2>", "<h1></h1><h1>Sign in</h1>", "<h2></h2><h3>Sign in</h3>"):
            self.expect_page("pass: undated", page().replace("<h1>Flags</h1>", headings))

    def test_a_heading_in_a_template_or_noscript_is_not_the_first(self):
        for tag in ("template", "noscript"):
            hidden = "<%s><h1>Menu</h1></%s>" % (tag, tag)
            self.expect_page("not checked: login page", page().replace("<h1>Flags", hidden + "<h1>Sign in"))

    def test_login_path(self):
        for part in ("login", "signin", "sign-in", "sso", "auth", "Login"):
            url = "https://docs.example.org/%s/a" % part
            self.serve(page(), url=url)
            self.expect("not checked: login page", 2, url=url)
            self.serve(redirect("/%s/a" % part))
            self.expect("not checked: login page", 2)
        for path in ("authors/a", "a?next=/login/"):
            self.serve(page(), url="https://docs.example.org/" + path)
            self.expect("pass: undated", 0, url="https://docs.example.org/" + path)

    def test_consent_page(self):
        consent = "not checked: consent page"
        for words in ("Before you continue to Example", "Your privacy choices", "We value your privacy", "Cookie consent",
                      "Manage cookies", "Your consent", "Privacy settings", "Privacy preferences", "Privacy options",
                      "We respect your privacy", "We care about your privacy", "This site needs a cookie"):
            self.serve(page("<p>%s 2025-03-01</p>" % QUOTE, title=words))
            self.expect(consent, 2, version="2025-03-01")
            self.expect_page(consent, page().replace("Flags</h1>", words + "</h1>"))
        url = "https://docs.example.org/consent/a"
        self.serve(page(), url=url)
        self.expect(consent, 2, url=url)

    def test_cookie_banner_on_a_normal_page(self):
        self.expect_page("pass: undated", page("<div>We value your privacy. Accept cookies?</div><p>%s</p>" % QUOTE))


class PageTextTests(Case):
    def text(self, source, xhtml=False):
        return research_check.Document(source, xhtml).text

    def test_tags_and_white_space(self):
        for source, want in (
                ("a<b>b</b><span>c</span><a href='x'>d</a>", "abcd"),
                ("a<p>b</p>c<div>d</div>e", "a b c d e"),
                ("a<br>b<br/>c", "a b c"),
                ("<table><tr><td>a</td><td>b</td><th>c</table>", "a b c"),
                ("<ul><li>a<li>b</ul>", "a b"),
                ("a \n\t\u00a0&nbsp;&#160; b", "a b"),
                ("&lt;b&gt; &amp;amp; &#x41;&eacute;", "<b> &amp; A\u00e9"),
                ("1 < 2 <3 </> x", "1 < 2 <3 x")):
            self.assertEqual(self.text(source), want, source)

    def test_hidden_text_is_not_page_text(self):
        for hidden in ("<script>%s</script>", "<style>%s</style>", "<template><p>%s</p></template>", "<!-- %s -->",
                       "<SCRIPT type='a>b'>'<p>' %s</SCRIPT >", "<script>a </ script> %s</script>", "<script/>%s</script>",
                       "<template><template></template>%s</template>", "<!-- a > %s", "<!-- a -- > %s -->",
                       "<script>%s", "<!DOCTYPE %s>", "<?php %s ?>", "<p title='%s'>", "<p title = \"%s>",
                       "<p title=\"%s>", "<p title=\"x> %s", "<p title = 'x> %s"):
            self.assertEqual(self.text("a" + hidden % "hid" + "b").replace("b", "").strip(), "a", hidden)
            self.expect_page("not verified: quote not on the page", page().replace(QUOTE, "") + hidden % QUOTE)

    def test_a_lookalike_end_tag_ends_no_script(self):
        for tag, lookalike in (("script", "\u017fcript"), ("script", "scr\u0131pt"), ("style", "\u017ftyle")):
            hidden = "<%s>x</%s>%s</%s>" % (tag, lookalike, QUOTE, tag)
            self.expect_page("not verified: quote not on the page", page().replace(QUOTE, "") + hidden)

    def test_a_lookalike_block_tag_is_no_space(self):
        self.expect_page("not verified: quote not on the page", page().replace("The flag", "The<bloc\u212aquote>flag"))
        self.expect_page("pass: undated", page(title="Sign<d\u0131v>in"))

    def test_a_lookalike_block_end_tag_is_no_space(self):
        self.expect_page("not verified: quote not on the page", page().replace("The flag", "The</bloc\u212aquote>flag"))

    def test_end_tag_in_cdata_or_a_comment_ends_no_xhtml_script(self):
        for hidden in ("<script><![CDATA[ a = '</script>%s';\n ]]></script>", "<style><!-- </style>\n%s --></style>",
                       "<script><![CDATA[ </script>%s", "<script><!-- </script>%s",
                       "<script><?x a > b </script>%s ?></script>", "<script><?x </script>%s"):
            self.assertEqual(self.text("a" + hidden % "hid", xhtml=True), "a", hidden)
            self.expect_page("not verified: quote not on the page", page().replace(QUOTE, "") + hidden % QUOTE,
                             kind="application/xhtml+xml")
        self.assertEqual(self.text("a<script><![CDATA[x]]></script>b", xhtml=True), "ab")
        self.assertEqual(self.text("<script><![CDATA[</script>ab"), "ab")

    def test_text_after_a_hidden_part_is_page_text(self):
        for source in ("<!-->ab", "<!--->ab", "<!-- x --!>ab", "<script>x</script>ab", "<template>x</template>ab",
                       "<script>x</SCRIPT>ab", "<template>x</TEMPLATE>ab",
                       "<p a=\"x>y\" b=>ab", "<a href=x/>ab", "</template>ab"):
            self.assertEqual(self.text(source), "ab", source)
        self.assertEqual(self.text("a<script/>b", xhtml=True), "ab")

    def test_title_and_noscript_are_page_text_but_not_visible(self):
        found = research_check.Document("<title>A &amp; <b></title><noscript>c</noscript><textarea><p>d</textarea>e")
        self.assertEqual((found.text, found.visible, found.title), ("A & <b> c <p>d e", "<p>d e", "A & <b>"))

    def test_a_large_hostile_page_is_read_in_one_pass(self):
        for piece in ("<!--", "<a ", "<", "<script>", "</", "<a b='", "&"):
            start = time.monotonic()
            self.text(piece * (300000 // len(piece)))
            self.assertLess(time.monotonic() - start, 5, piece)

    def test_plain_text_is_taken_as_it_is(self):
        for kind in ("text/plain", "text/markdown", "application/json"):
            self.serve("<b>The  flag</b> &amp; more " + FILLER, kind=kind)
            self.expect("pass: undated", 0, quote="<b>The flag</b> &amp; more")


class JudgeTests(Case):
    def test_quote(self):
        self.serve(page("<p>The flag <code>--fast</code>\n skips&nbsp;the <b>slow</b> check.</p>"))
        self.expect("pass: undated", 0)
        self.expect("pass: undated", 0, quote="The  flag --fast\u00a0skips the slow check.")
        self.expect("not verified: quote not on the page", 1, quote=QUOTE.lower())
        self.expect("not verified: quote not on the page", 1, quote="The flag --fast skips every check.")

    def test_version_is_a_whole_token(self):
        for text, version, found in (
                ("1.25", "1.2", False), ("11.2", "1.2", False), ("1.2.5", "1.2", False), ("3.1.2", "1.2", False),
                ("1.2", "1.2", True), ("v1.2.", "1.2", True), ("1.25 and 1.2, too", "1.2", True), ("1x2", "1.2", False),
                ("2025-03-011", "2025-03-01", False), ("(2025-03-01)", "2025-03-01", True)):
            self.serve(page("<p>%s</p><p>%s</p>" % (QUOTE, text)))
            if found:
                self.expect("pass: version %s in page text" % version, 0, version=version)
            else:
                self.expect("not verified: version not on the page", 1, version=version)
            self.assertEqual(research_check.holds_version("/tool/%s/" % text, version), found, text)

    def test_version_white_space_follows_the_page_rule(self):
        self.serve(page("<p>%s</p><p>March&nbsp;1, 2025</p>" % QUOTE))
        self.expect("pass: version March 1, 2025 in page text", 0, version="March  1, 2025")

    def test_version_in_the_path(self):
        for path in ("1.25", "%31.25"):
            url = "https://docs.example.org/tool/%s/flags" % path
            self.serve(page(), url=url)
            self.expect("pass: version 1.25 in url path", 0, url=url, version="1.25")
            self.expect("not verified: version not on the page", 1, url=url, version="1.2")

    def test_path_with_utf8_escapes_is_read(self):
        url = "https://docs.example.org/caf%C3%A9/1.25"
        self.serve(page(), url=url)
        self.expect("pass: version 1.25 in url path", 0, url=url, version="1.25")

    def test_page_text_is_named_before_the_path(self):
        url = "https://docs.example.org/1.25/flags"
        self.serve(page("<p>%s 1.25</p>" % QUOTE), url=url)
        self.expect("pass: version 1.25 in page text", 0, url=url, version="1.25")

    def test_real_quote_with_no_version_or_a_made_up_date(self):
        self.serve(page())
        self.serve(page(), url=URL + "?d=2025-03-01")
        self.expect("not verified: missing or bad field version", 1, version=None)
        for end in ("", "#2025-03-01", "?d=2025-03-01"):
            self.expect("not verified: version not on the page", 1, url=URL + end, version="2025-03-01")

    def test_made_up_claim_on_a_page_with_no_answer(self):
        pointer = "[output saved to a file, search it with the other tool]"
        for body, status, code in (("nineteen characters", "not checked", 2), (pointer, "not checked", 2),
                                   (SHORT_FILLER + pointer, "not verified", 1), (FILLER, "not verified", 1)):
            self.serve(body, kind="text/plain")
            for version in ("undated", "2025-03-01"):
                result = self.ask(self.claim(version=version))
                self.assertEqual(result[0], code, body)
                self.assertTrue(result[1].endswith("\nQ1 %s\n" % status))


class QuestionTests(Case):
    """Three kinds of claim: `good` passes, `wrong` is not verified, `unread` is not checked."""

    def setUp(self):
        super().setUp()
        self.serve(page())
        self.good, self.wrong = self.claim(), self.claim(quote="a quote that is not there")
        self.unread, self.lead = self.claim(url="http://docs.example.org/"), self.claim(label="snippet")

    def last(self, *claims):
        code, out, err = self.ask(*claims)
        self.assertEqual((err, out.count("\n")), ("", len(claims) + 1))
        return code, out.split("\n")[-2]

    def test_result_of_a_question(self):
        for claims, want in (
                ((self.good,), (0, "Q1 pass")), ((self.good, self.good), (0, "Q1 pass")),
                ((self.good, self.lead), (0, "Q1 pass")), ((self.lead, self.good), (0, "Q1 pass")),
                ((self.lead, self.lead), (1, "Q1 not verified: only snippets")),
                ((self.good, self.wrong), (1, "Q1 not verified")), ((self.good, self.unread), (2, "Q1 not checked")),
                ((self.lead, self.unread), (2, "Q1 not checked")), ((self.lead, self.wrong), (1, "Q1 not verified")),
                ((self.unread, self.wrong), (1, "Q1 not verified")), ((self.wrong, self.unread), (1, "Q1 not verified"))):
            self.assertEqual(self.last(*claims), want)

    def test_exit_code_over_questions(self):
        end = "not verified: why\n"
        for first, second, code in ((self.good, self.good, 0), (self.good, self.unread, 2), (self.unread, self.good, 2),
                                    (self.unread, self.wrong, 1), (self.wrong, self.unread, 1), (self.good, end, 1),
                                    (end, self.unread, 1), (self.lead, self.good, 1)):
            self.assertEqual(self.run_tool("Q1: a\n%sQ2: b\n%s" % (first, second))[0], code)

    def test_claim_lines_come_first(self):
        code, out, err = self.run_tool("Q1: a\n%s%sQ2: b\nnot verified: secret why\n" % (self.good, self.lead))
        self.assertEqual(out, "Q1.1 pass: undated\nQ1.2 lead only: snippet\nQ1 pass\nQ2 not verified\n")


class OutputTests(Case):
    def test_nothing_of_the_page_or_the_answer_is_printed(self):
        self.serve(page("<p>%s 1.25 pagewords</p>" % QUOTE))
        answer = ("Q1: questionwords\n" + self.claim(claim="claimwords", version="1.25") + self.claim(quote="quotewords " * 3)
                  + self.claim(label="labelwords") + self.claim(url="https://urlwords") + self.claim(kind="kindwords")
                  + "Q2: x\nnot verified: whywords\n")
        code, out, err = self.run_tool(answer)
        self.assertNotIn("words", out + err)
        self.assertNotIn("flag", out + err)
        code, out, err = self.run_tool(answer + "  linewords: x\n")
        self.assertEqual((code, out), (2, ""))
        self.assertNotIn("words", err)

    def test_control_and_non_ascii_characters_are_escaped(self):
        version = "1\x1b[2J\x7f\u009b\u00e9"
        self.serve((QUOTE + " " + version + " " + FILLER), kind="text/plain; charset=utf-8")
        self.expect("pass: version 1\\x1b[2J\\x7f\\x9b\\xe9 in page text", 0, version=version)
        code, out, err = self.run_main("--answer", "x", "a\x1b[2J\nb")
        self.assertEqual((code, out, err.count("\n")), (2, "", 1))
        self.assertNotIn("\x1b", err)

    def test_unexpected_error_is_one_line_with_the_class_only(self):
        with mock.patch.object(research_check, "parse_answer", side_effect=KeyError("secret")):
            self.assertEqual(self.ask(self.claim()), (2, "", "error: internal: KeyError\n"))

    def test_unexpected_error_in_one_read_leaves_the_other_claims_judged(self):
        other = "https://docs.example.org/b"
        self.serve(page(), url=other)
        with mock.patch.object(research_check, "lookup", side_effect=[KeyError("secret"), [PUBLIC]]):
            self.assertEqual(self.ask(self.claim(), self.claim(url=other)), (
                2, "Q1.1 not checked: read failed: KeyError\nQ1.2 pass: undated\nQ1 not checked\n", ""))

    def test_error_around_the_read_thread_leaves_the_other_claims_judged(self):
        other = "https://docs.example.org/b"
        self.serve(page())
        self.serve(page(), url=other)
        for owner, name in ((threading.Thread, "__init__"), (threading.Thread, "start"), (threading.Thread, "join"),
                            (research_check, "allowed")):
            real, failures = getattr(owner, name), [RuntimeError("secret")]

            def failing(*args, **kwargs):
                # The real join comes before its error, so that no thread outlives the test.
                done = real(*args, **kwargs) if name == "join" or not failures else None
                if failures:
                    raise failures.pop()
                return done
            with mock.patch.object(owner, name, failing):
                self.assertEqual(self.ask(self.claim(), self.claim(url=other)), (
                    2, "Q1.1 not checked: read failed: RuntimeError\nQ1.2 pass: undated\nQ1 not checked\n", ""), name)

    def test_error_while_a_late_read_is_ended_is_not_checked(self):
        self.patch(research_check, "SECONDS", 0.3)
        self.serve(page())
        self.slow = True

        def failing(sock):
            sock.shutdown(socket.SHUT_RDWR)
            raise KeyError("secret")
        with mock.patch.object(research_check, "hang_up", failing):
            self.expect("not checked: read failed: KeyError", 2)

    def test_keyboard_interrupt_and_system_exit_in_a_read_end_the_run(self):
        for error in (KeyboardInterrupt, SystemExit):
            with mock.patch.object(research_check, "lookup", side_effect=error()):
                with self.assertRaises(error):
                    self.ask(self.claim())

    def test_line_that_cannot_be_written_is_exit_2(self):
        self.serve(page())
        path = self.root / "answer.md"
        path.write_text("Q1: a\n" + self.claim(), encoding="utf-8")
        for error in (OSError(), ValueError(), AttributeError()):
            for name in ("write", "flush"):
                stream = mock.Mock(spec=["write", "flush"])
                getattr(stream, name).side_effect = [error, None]      # only the first line fails
                with mock.patch.object(sys, "stdout", stream):
                    try:
                        code = research_check.main(["--answer", str(path)])
                    except type(error) as err:
                        self.fail("%s came out" % type(err).__name__)
                self.assertEqual(code, 2)
                self.assertEqual(stream.write.call_count, 2)
        with mock.patch.object(sys, "stdout", None):
            self.assertEqual(research_check.main(["--answer", str(path)]), 2)
        with mock.patch.object(sys, "stderr", None):
            self.assertEqual(research_check.main([]), 2)

    def test_usage_errors_are_exit_2(self):
        for argv in ([], ["--answer"], ["--other"], ["--ans", "x"], ["x"]):
            code, out, err = self.run_main(*argv)
            self.assertEqual((code, out, err.count("\n")), (2, "", 1), argv)
            self.assertIn("usage error", err)


class ProcessTests(Case):
    def child(self, *argv, **kwargs):
        kwargs.setdefault("stdout", subprocess.PIPE)
        return subprocess.run([sys.executable, str(SOURCE)] + list(argv), env=child_env(), stderr=subprocess.PIPE,
                              stdin=subprocess.DEVNULL, timeout=60, **kwargs)

    def test_help_is_short(self):
        done = self.child("--help")
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.assertIn(b"--answer <file>", done.stdout)
        self.assertLess(done.stdout.count(b"\n"), 60)

    def test_exit_code_reaches_the_shell(self):
        path = self.root / "answer.md"
        path.write_text("Q1: a\nnot verified: why\n", encoding="utf-8")
        done = self.child("--answer", str(path))
        self.assertEqual((done.returncode, done.stdout, done.stderr), (1, b"Q1 not verified\n", b""))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no FIFO on this system")
    def test_fifo_is_refused_without_a_wait(self):
        path = self.root / "fifo"
        os.mkfifo(str(path))
        done = self.child("--answer", str(path))
        self.assertEqual((done.returncode, done.stdout, done.stderr),
                         (2, b"", b"error: answer file: line 1: not a regular file\n"))

    @unittest.skipUnless(os.name == "posix", "a pipe with a closed read end needs POSIX")
    def test_stdout_pipe_with_no_reader_is_exit_2(self):
        path = self.root / "answer.md"
        path.write_text("Q1: a\nnot verified: why\n", encoding="utf-8")
        reader, writer = os.pipe()
        os.close(reader)
        try:
            done = self.child("--answer", str(path), stdout=writer)
        finally:
            os.close(writer)
        self.assertEqual((done.returncode, done.stderr), (2, b""))

    def test_tool_writes_no_file(self):
        self.serve(page())
        self.ask(self.claim())
        self.assertEqual([p.name for p in self.root.iterdir()], ["answer.md"])
        real_open, modes = open, []

        def watched(path, mode="r", *rest, **kwargs):
            modes.append(mode)
            return real_open(path, mode, *rest, **kwargs)
        with mock.patch("builtins.open", watched):
            self.run_main("--answer", str(self.root / "answer.md"))
        self.assertEqual(modes, ["rb"])

    def test_source_has_no_error_hiding_call(self):
        text = SOURCE.read_text(encoding="utf-8")
        for word in ("exists", "is_dir", "is_file", "isdir", "isfile", "contextlib"):
            self.assertNotIn(word, text, word)
        # These two hide an error unless they are told not to.
        for call, strict in (("wrap_socket(", "suppress_ragged_eofs=False"), ("unquote(", 'errors="strict"')):
            lines = [line for line in text.split("\n") if call in line]
            self.assertTrue(lines, call)
            for line in lines:
                self.assertIn(strict, line)
        self.assertIsNone(re.search(r"except\s*:", text))
        self.assertIsNone(re.search(r"except[^\n]*:\s*\n\s*(pass|continue)\b", text))
        self.assertIsNone(re.search(r"errors=['\"](ignore|replace)|['\"](ignore|replace)['\"]\)", text))


if __name__ == "__main__":
    unittest.main()
