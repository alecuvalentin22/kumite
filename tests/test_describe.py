import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import ast
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from itertools import takewhile, zip_longest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import describe  # noqa: E402

SOURCE = ROOT / "tools" / "describe.py"
EXAMPLE = ROOT / "examples" / "evidence.json"
HEAD = "a1b2c3d" + "0" * 33
OTHER = "f0e1d2c" + "1" * 33
RECORDS = ("## Evidence", "## Apply and rollback", "## Known limits", "## State")
NAMES = {"## Evidence": ["run 1", "run 2", "not run 1", "not run 2"],            # the records of evidence()
         "## Apply and rollback": ["the label Apply", "apply 1", "apply 2", "the label Rollback", "rollback 1"],
         "## Known limits": ["finding 1", "limit 1"], "## State": ["the state"]}
# Put together here, so that no tracked line has the form of a private value.
AT, HOME = "@", "/" + "Users/"
ADDRESS = ".".join(("10", "1", "2", "3"))
FOUR = ".".join("1234")
WIDEST = ".".join(["999"] * 4)
FOUR_DIGITS = (".".join(("1", "2345", "3", "4")), ".".join(("1", "2", "3456", "4")))     # no IP address
EMAIL = "jo" + AT + "mail.example.net"
NAME = "name" + AT + "mail.example"
HOST = "an address or host name"            # the reason for each of them
SECRETS = ("s" + "k-" + "Ab1_" * 4, "gh" + "p_" + "Q7" * 8, "AK" + "IA" + "Z9" * 8, "xo" + "xb-" + "12ab" * 4,
           "-----BEG" + "IN RSA PRIVATE KE" + "Y-----")
# What the tool may not import, and how no name that it uses may begin.
MODULES = ("socket", "_socket", "urllib", "http", "requests", "ssl", "ftplib", "smtplib", "subprocess",
           "multiprocessing", "asyncio", "pty", "ctypes", "importlib", "runpy")
STARTS = ("system", "popen", "exec", "spawn", "posix_spawn", "fork", "startfile", "eval", "__import__")


def evidence(**changes):
    data = {
        "repo": "git.example.org/owner/repo", "head": HEAD,
        "problem": "The first problem.\nIts second line.", "change": "The change.", "affected": "All of them.",
        "logic": "In one function.",
        "ran": [{"command": "make test", "result": "exit 0, 14 tests", "sha": HEAD, "source": "SOURCE-RAN"},
                {"command": "make speed", "result": "exit 0, 2 seconds", "sha": OTHER, "source": "SOURCE-RAN"}],
        "not_run": [{"what": "the slow test", "why": "no machine"}, {"what": "the old system", "why": "it is gone"}],
        "subject_tools": [], "allow": [],
        "apply": [{"text": "Only at night.", "source": "SOURCE-APPLY"},
                  {"text": "Only once.", "source": "SOURCE-APPLY"}],
        "rollback": [{"text": "Revert it.", "source": "SOURCE-ROLLBACK"}],
        "findings": [{"id": "F1", "text": "An old date is a text.", "source": "SOURCE-FINDING"}],
        "limits": [{"text": "Not measured above a million.", "source": "SOURCE-LIMIT"}],
        "state": {"kind": "not applied yet", "date": None},
    }
    data.update(changes)
    return data


def section(body, heading):
    """The lines under one heading that are not empty."""
    lines = body.split("\n")
    under = takewhile(lambda line: not line.startswith("## "), lines[lines.index(heading) + 1:])
    return [line for line in under if line]


def number(body, line):
    lines = body.split("\n")
    if line not in lines:
        raise AssertionError("the body has no line %r" % line)
    return lines.index(line) + 1


def names_in(source):
    """The modules and names of a source, and those of them that are forbidden."""
    modules, names = set(), set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module.split(".")[0])
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.Name):
            names.add(node.id)
    return modules, names, sorted(modules.intersection(MODULES)) + [
        name for name in sorted(names) if name.startswith(STARTS)]


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.count = 0

    def file(self, data):
        """A new file with these bytes, this text or this object as JSON."""
        self.count += 1
        path = self.dir / ("file%d" % self.count)
        if not isinstance(data, (bytes, str)):
            data = json.dumps(data)
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return str(path)

    def run_tool(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = describe.main(list(argv))
        return code, out.getvalue(), err.getvalue().splitlines()

    def write(self, data):
        self.count += 1
        out = self.dir / ("out%d" % self.count)
        code, _, err = self.run_tool("write", "--evidence", self.file(data), "--out", str(out))
        return code, err, out

    def body(self, data):
        code, err, out = self.write(data)
        self.assertEqual((code, err), (0, []))
        return out.read_bytes().decode("utf-8")

    def check(self, data, body, *extra):
        return self.run_tool("check", "--evidence", self.file(data), "--body", self.file(body), *extra)

    def passes(self, data, body, *extra):
        code, out, err = self.check(data, body, *extra)
        self.assertEqual((code, err), (0, []))
        self.assertRegex(out, r"\Atoken [0-9a-f]{64}\n\Z")

    def fails(self, data, body, reasons, *extra):
        self.assertEqual(self.check(data, body, *extra), (1, "", reasons))

    def broken(self, data, lines):
        """The same lines and exit 2 from both commands, and no file written."""
        code, err, out = self.write(data)
        self.assertEqual((code, err, out.exists()), (2, lines, False))
        self.assertEqual(self.check(data, "x"), (2, "", lines))


class EvidenceTests(Case):
    def test_a_missing_field_is_unknown(self):
        for name in evidence():
            with self.subTest(name=name):
                data = evidence()
                del data[name]
                self.broken(data, ["unknown: " + name])

    def test_a_missing_field_of_an_entry_is_unknown(self):
        for name, value in evidence().items():
            entries = [(name + ".", value)] if isinstance(value, dict) else []
            if isinstance(value, list) and value:
                entries = [("%s[%d]." % (name, len(value)), value[-1])]
            for where, entry in entries:
                for field in entry:
                    with self.subTest(field=where + field):
                        data = evidence()
                        target = data[name] if isinstance(value, dict) else data[name][-1]
                        del target[field]
                        self.broken(data, ["unknown: " + where + field])

    def test_another_field_is_refused_and_not_named(self):
        self.broken(evidence(private="x"), ["error: --evidence: field 16 is not one of its fields"])
        for name in ("ran", "not_run", "apply", "rollback", "findings", "limits", "state"):
            with self.subTest(name=name):
                data = evidence()
                target = data[name] if name == "state" else data[name][0]
                where = name if name == "state" else name + "[1]"
                target["private"] = "x"
                self.broken(data, ["error: %s: field %d is not one of its fields" % (where, len(target))])

    def test_a_wrong_type_of_each_field(self):
        words = dict.fromkeys(("problem", "change", "affected", "logic"), "not a text")
        words.update(repo="not <host>/<owner>/<repo>", head="not 40 hex digits", state="not an object")
        for name in evidence():
            for value in (7, None, True):
                with self.subTest(name=name, value=value):
                    self.broken(evidence(**{name: value}), ["error: %s: %s" % (name, words.get(name, "not a list"))])
        self.broken([], ["error: --evidence: not an object"])

    def test_the_texts_of_the_lists(self):
        fields = [(name, field) for name, value in evidence().items() if isinstance(value, list) and value
                  for field in value[0] if field != "sha"]
        self.assertEqual(len(fields), 14)
        bad = {"not a text": (7, None), "an empty text": ("", " "),
               "more than one line, or a control character": ("a\nb", "a\rb", "a\tb", "a\x1bb", "a\x85b", "a\u2028b")}
        for name, field in fields:
            for words, values in bad.items():
                for value in values:
                    with self.subTest(name=name, field=field, value=value):
                        data = evidence()
                        data[name][0][field] = value
                        self.broken(data, ["error: %s[1].%s: %s" % (name, field, words)])
        for name in ("subject_tools", "allow"):
            for words, values in bad.items():
                for value in values:
                    with self.subTest(name=name, value=value):
                        self.broken(evidence(**{name: ["ok", value]}), ["error: %s[2]: %s" % (name, words)])

    def test_an_entry_that_is_no_object(self):
        self.broken(evidence(ran=["make"]), ["error: ran[1]: not an object"])

    def test_the_prose_has_lines_but_no_heading_and_is_not_empty(self):
        for name in ("problem", "change", "affected", "logic"):
            for value in ("a\n## State", "a\r## State", "## State"):
                with self.subTest(name=name, value=value):
                    self.broken(evidence(**{name: value}), ["error: %s: a line that begins as a heading" % name])
            self.broken(evidence(**{name: " \n"}), ["error: %s: an empty text" % name])
        data = evidence(problem="a\n### b\n##c")
        code, out, err = self.check(data, self.body(data))
        self.assertEqual((code, out[:6]), (0, "token "))
        self.assertEqual(err, ["note: body line 4: a heading that is not one of the eight"])

    def test_the_form_of_shas_and_repo(self):
        for sha in (HEAD[:-1], HEAD + "0", "g" + HEAD[1:], HEAD + "\n", ""):
            with self.subTest(sha=sha):
                self.broken(evidence(head=sha), ["error: head: not 40 hex digits"])
                data = evidence()
                data["ran"][1]["sha"] = sha
                self.broken(data, ["error: ran[2].sha: not 40 hex digits"])
        for repo in ("", "owner/repo", "host/a/b/c", "host//b", "host/a/b\n", "a b/c/d"):
            with self.subTest(repo=repo):
                self.broken(evidence(repo=repo), ["error: repo: not <host>/<owner>/<repo>"])

    def test_the_state(self):
        dated = ("applied", "deployed")
        kinds = dated + ("not applied", "not applied yet", "no apply needed", "takes effect on merge", "not deployed")
        self.assertEqual(set(kinds), set(describe.KINDS))
        for kind in kinds:
            with self.subTest(kind=kind):
                date = "2024-02-29" if kind in dated else None
                data = evidence(state={"kind": kind, "date": date})
                body = self.body(data)
                self.assertEqual(section(body, "## State"), [kind + " 2024-02-29" if date else kind])
                self.passes(data, body)
                self.fails(data, body.replace("\n%s" % section(body, "## State")[0], "\nsomething else"),
                           ["## State: body line %d: the state differs" % (len(body.split("\n")) - 1)])
                other = None if date else "2024-02-29"
                self.broken(evidence(state={"kind": kind, "date": other}),
                            ["error: state.date: this kind needs %s" % ("a date" if date else "null")])
        for date in ("2023-02-29", "2024-2-9", "20240229", "2024-02-29\n", "", 7, []):
            with self.subTest(date=date):
                self.broken(evidence(state={"kind": "applied", "date": date}),
                            ["error: state.date: not a date as YYYY-MM-DD"])
        for kind in ("Applied", "", 7, []):
            with self.subTest(kind=kind):
                self.broken(evidence(state={"kind": kind, "date": None}),
                            ["error: state.kind: not one of the kinds"])

    def test_every_broken_rule_has_its_line(self):
        data = evidence(head="x", allow=[""], state={"kind": "x", "date": "y"})
        del data["repo"]
        self.broken(data, ["unknown: repo", "error: head: not 40 hex digits", "error: allow[1]: an empty text",
                           "error: state.kind: not one of the kinds", "error: state.date: not a date as YYYY-MM-DD"])

    def test_json_that_cannot_be_read(self):
        good = json.dumps(evidence())
        line = ["error: --evidence: not JSON, or a key is there twice"]
        for text in ("", "{", good[:-1], good[:-1] + ', "repo": "a/b/c"}', good.replace('"what"', '"why": "", "what"'),
                     good.replace('"allow": []', '"allow": NaN'), "[" * 100000, good.replace("make test", "\\ud800")):
            with self.subTest(text=text[-60:]):
                self.assertNotEqual(text, good)
                self.broken(text, line)


class WriteTests(Case):
    def test_the_body(self):
        self.assertEqual(self.body(evidence()), """## Problem

The first problem.
Its second line.

## Change

The change.

## Who is affected

All of them.

## Evidence

- `make test`: exit 0, 14 tests (a1b2c3d)
- `make speed`: exit 0, 2 seconds (f0e1d2c, on another commit)

- Not run: the slow test: no machine
- Not run: the old system: it is gone

## Apply and rollback

Apply:

- Only at night.
- Only once.

Rollback:

- Revert it.

## Known limits

- F1: An old date is a text.

- Not measured above a million.

## Where the logic is

In one function.

## State

not applied yet
""")

    def test_an_empty_list_says_none(self):
        data = evidence(ran=[], not_run=[], apply=[], rollback=[], findings=[], limits=[])
        body = self.body(data)
        self.assertEqual(section(body, "## Evidence"), ["None.", "None."])
        self.assertEqual(section(body, "## Apply and rollback"), ["Apply:", "None.", "Rollback:", "None."])
        self.assertEqual(section(body, "## Known limits"), ["None.", "None."])
        self.passes(data, body)

    def test_the_fence_is_one_longer_than_the_longest_run(self):
        for command, span in (("a", "`a`"), ("a `b` c", "``a `b` c``"), ("a ``` b ` c", "````a ``` b ` c````"),
                              ("`a` b", "`` `a` b ``"), ("b `a`", "`` b `a` ``"), (" a ", "`  a  `"), (" a", "` a`"),
                              ("a ", "`a `"), (" `a`", "``  `a` ``"), ("`a` ", "`` `a`  ``")):
            with self.subTest(command=command):
                data = evidence(ran=[{"command": command, "result": "ok", "sha": HEAD, "source": "x"}])
                self.assertEqual(section(self.body(data), "## Evidence")[0], "- %s: ok (a1b2c3d)" % span)

    def test_a_short_sha_tells_all_recorded_shas_apart(self):
        near = HEAD[:9] + "f" * 31
        for sha, head, shown in ((near, HEAD, near[:10]), (HEAD, near, HEAD[:10])):
            data = evidence(head=head, ran=[{"command": "a", "result": "ok", "sha": sha, "source": "x"}])
            self.assertEqual(section(self.body(data), "## Evidence")[0], "- `a`: ok (%s, on another commit)" % shown)
        runs = [{"command": "a", "result": "ok", "sha": sha, "source": "x"}
                for sha in (HEAD, OTHER, OTHER[:11] + "e" * 29)]
        lines = section(self.body(evidence(ran=runs)), "## Evidence")       # only the last two share a start
        self.assertEqual(lines[:3], ["- `a`: ok (%s)" % HEAD[:12]] + ["- `a`: ok (%s, on another commit)" % sha
                                                                      for sha in (OTHER[:12], OTHER[:11] + "e")])
        data = evidence(ran=[{"command": "a", "result": "ok", "sha": HEAD.upper(), "source": "x"}])
        self.assertEqual(section(self.body(data), "## Evidence")[0], "- `a`: ok (a1b2c3d)")
        body = self.body(evidence(head=HEAD.upper()))
        self.assertEqual(section(body, "## Evidence")[0], "- `make test`: exit 0, 14 tests (a1b2c3d)")

    def test_an_existing_target_stays(self):
        for make in (lambda path: path.write_bytes(b"old"), lambda path: path.symlink_to(self.dir / "nowhere")):
            path = self.dir / "target"
            make(path)
            result = self.run_tool("write", "--evidence", self.file(evidence()), "--out", str(path))
            self.assertEqual(result, (2, "", ["usage error: --out names something that is there already"]))
            self.assertFalse((self.dir / "nowhere").exists())
            if not path.is_symlink():
                self.assertEqual(path.read_bytes(), b"old")
            path.unlink()

    def test_a_target_that_cannot_be_written(self):
        out = str(self.dir / "no-folder" / "out")
        self.assertEqual(self.run_tool("write", "--evidence", self.file(evidence()), "--out", out),
                         (2, "", ["error: --out: FileNotFoundError"]))

    def test_a_write_that_breaks_off_leaves_no_file(self):
        class Full(io.FileIO):
            def write(self, data):
                super().write(data[:5])
                raise OSError("disk full")

        path = self.dir / "out"
        source = self.file(evidence())
        for unlink, words in ((os.unlink, ""), (mock.Mock(side_effect=OSError), ", and a part of the file stays")):
            with mock.patch.object(describe, "open", lambda name, mode, **more:
                                   (Full if mode == "xb" else open)(name, mode, **more), create=True), \
                    mock.patch.object(describe.os, "unlink", unlink):
                result = self.run_tool("write", "--evidence", source, "--out", str(path))
            self.assertEqual(result, (2, "", ["error: --out: OSError" + words]))
            self.assertEqual(path.exists(), bool(words))

    def test_an_interrupted_write_leaves_no_file(self):
        class Stopped(io.FileIO):
            def write(self, data):
                super().write(data[:5])
                raise KeyboardInterrupt

        path = self.dir / "out"
        source = self.file(evidence())
        for unlink, lines in ((os.unlink, []), (mock.Mock(side_effect=KeyboardInterrupt),
                                                ["error: --out: KeyboardInterrupt, and a part of the file stays"])):
            err = io.StringIO()
            with mock.patch.object(describe, "open", lambda name, mode, **more:
                                   (Stopped if mode == "xb" else open)(name, mode, **more), create=True), \
                    mock.patch.object(describe.os, "unlink", unlink), contextlib.redirect_stderr(err), \
                    self.assertRaises(KeyboardInterrupt):
                describe.main(["write", "--evidence", source, "--out", str(path)])
            self.assertEqual(err.getvalue().splitlines(), lines)
            self.assertEqual(path.exists(), bool(lines))


class SectionTests(Case):
    def setUp(self):
        super().setUp()
        self.data = evidence()
        self.good = self.body(self.data)

    def test_a_written_body_passes_with_other_ends_of_lines(self):
        for body in (self.good, self.good.replace("\n", "\r\n"), self.good.replace("\n", " \t\n"),
                     self.good.replace("\n", "\n\n"), self.good.rstrip("\n")):
            self.passes(self.data, body)

    def test_the_prose_may_be_edited(self):
        for old in ("The first problem.", "The change.", "All of them.", "In one function."):
            self.passes(self.data, self.good.replace(old, "Other words.\nAnd more."))

    def test_a_heading_that_is_missing_empty_twice_or_out_of_order(self):
        parts = ["## " + part for part in self.good.split("## ")[1:]]
        for k, part in enumerate(parts):
            heading = part.split("\n")[0]
            with self.subTest(heading=heading):
                code, out, err = self.check(self.data, "".join(parts[:k] + parts[k + 1:]))
                self.assertEqual((code, out, err), (1, "", ["the heading `%s` is missing" % heading]))
                body = "".join(parts[:k] + [heading + "\n\n"] + parts[k + 1:])
                empty = "body line %d: nothing stands under `%s`" % (number(body, heading), heading)
                self.fails(self.data, body, [empty] + ["%s: %s is not there" % (heading, record)
                                                       for record in NAMES.get(heading, ())])
                body = self.good + "\n" + part
                again = len(self.good.split("\n")) + 1
                self.fails(self.data, body, ["body line %d: the heading `%s` is there again" % (again, heading)])
                if k:
                    body = "".join(parts[:k - 1] + [part.rstrip("\n") + "\n\n", parts[k - 1]] + parts[k + 1:])
                    self.fails(self.data, body, ["body line %d: the heading `%s` is out of order"
                                                 % (number(body, heading), heading)])

    def by_position(self, body, heading):
        """The reasons for one record section, position by position."""
        numbered = [(n, line) for n, line in enumerate(body.split("\n"), 1) if line]
        under = numbered[[line for _, line in numbered].index(heading) + 1:]
        have = list(takewhile(lambda pair: not pair[1].startswith("## "), under))
        out = []
        records = zip_longest(have, NAMES[heading], section(self.good, heading))
        for position, (pair, record, line) in enumerate(records, 1):
            if pair is None:
                out.append("%s: %s is not there" % (heading, record))
            elif record is None:
                out.append("%s: body line %d: position %d: a line that is no record" % (heading, pair[0], position))
            elif pair[1] != line:
                out.append("%s: body line %d: %s differs" % (heading, pair[0], record))
        return out

    def test_each_changed_line_of_a_record_section_is_named(self):
        self.assertEqual(set(NAMES), set(RECORDS))
        for heading, records in NAMES.items():
            lines = section(self.good, heading)
            self.assertEqual(len(lines), len(records))
            for line, record in zip(lines, records):
                with self.subTest(record=record):
                    n = number(self.good, line)
                    self.fails(self.data, self.good.replace(line, line + " more"),
                               ["%s: body line %d: %s differs" % (heading, n, record)])
                    added = self.good.replace(line, line + "\nan added line")
                    reasons = self.by_position(added, heading)
                    self.assertTrue(reasons[-1].endswith("a line that is no record"))
                    self.assertEqual(len(reasons), len(lines) - lines.index(line))
                    self.fails(self.data, added, reasons)
                    if len(lines) > 1:
                        less = self.good.replace(line + "\n", "")
                        reasons = self.by_position(less, heading)
                        self.assertEqual(reasons[-1], "%s: %s is not there" % (heading, records[-1]))
                        self.assertEqual(len(reasons), len(lines) - lines.index(line))
                        self.fails(self.data, less, reasons)

    def test_each_extra_record_is_named_with_its_position(self):
        end = len(self.good.split("\n"))
        self.fails(self.data, self.good + "one\n\ntwo\n",
                   ["## State: body line %d: position 2: a line that is no record" % end,
                    "## State: body line %d: position 3: a line that is no record" % (end + 2)])

    def test_a_result_or_a_sha_that_goes_while_the_command_stays(self):
        n = number(self.good, "- `make test`: exit 0, 14 tests (a1b2c3d)")
        for old, new in ((": exit 0, 14 tests", ""), (" (a1b2c3d)", ""), ("14 tests", "15 tests")):
            self.fails(self.data, self.good.replace(old, new), ["## Evidence: body line %d: run 1 differs" % n])
        self.fails(self.data, self.good.replace(", on another commit", ""),
                   ["## Evidence: body line %d: run 2 differs" % (n + 1)])

    def test_two_results_swapped_between_two_runs(self):
        body = self.good.replace("14 tests", "@").replace("2 seconds", "14 tests").replace("@", "2 seconds")
        n = number(self.good, "- `make test`: exit 0, 14 tests (a1b2c3d)")
        self.fails(self.data, body, ["## Evidence: body line %d: run 1 differs" % n,
                                     "## Evidence: body line %d: run 2 differs" % (n + 1)])

    def test_two_records_in_the_other_order(self):
        body = self.good.replace("- Only at night.\n- Only once.", "- Only once.\n- Only at night.")
        n = number(self.good, "- Only at night.")
        self.fails(self.data, body, ["## Apply and rollback: body line %d: apply 1 differs" % n,
                                     "## Apply and rollback: body line %d: apply 2 differs" % (n + 1)])

    def test_a_fence_or_comment_that_its_part_does_not_close(self):
        fence, comment = "a code fence", "a `<!--`"
        # (the text, the line of it that is named, what); 0: all is closed
        texts = (("```", 1, fence), ("a\n   ~~~~ text\n~~~\n````", 2, fence), ("```\n``` text", 1, fence),
                 ("```\n~~~", 1, fence), ("````\n```", 1, fence), ("```\n    ```", 1, fence),
                 ("```\na\n```\n~~~", 4, fence), ("<!--", 1, comment), ("a <!-- b", 1, comment),
                 ("<!-- a --> <!-- b", 1, comment), ("<!-- a\n--> b <!-- c", 2, comment),
                 ("<!--\n```\n-->\n```\n-->", 4, fence), ("a <!-- b\n```\n-->", 2, fence),
                 ("<!-- a -->\n```", 2, fence), ("```\n<!--\n```", 0, ""), ("```\na\n`````", 0, ""),
                 ("~~~ a`b\n   ~~~", 0, ""), ("```a``` b", 0, ""), ("    ```", 0, ""), ("``", 0, ""),
                 ("<!-- a\nb -->", 0, ""), ("<!-->", 0, ""), ("<!--\n```\n-->", 0, ""), ("-->", 0, ""))
        for text, line, what in texts:
            for heading in ("", "## Problem", "## Change", "## Who is affected", "## Where the logic is"):
                with self.subTest(text=text, heading=heading):
                    body = self.good.replace(heading + "\n", heading + "\n" + text + "\n", 1) if heading \
                        else text + "\n" + self.good
                    first = number(body, heading) if heading else 0
                    reasons = ["body line %d: %s that is not closed hides what follows" % (first + line, what)]
                    (self.fails if line else self.passes)(self.data, body, *([reasons] if line else []))

    def test_notes_change_no_exit_code(self):
        long_line = number(self.good, "## Change")
        note = "note: body line %d: a section longer than 1500 characters" % long_line
        for size, want in ((1500, []), (1501, [note])):
            code, out, err = self.check(self.data, self.good.replace("The change.", "x" * size))
            self.assertEqual((code, out[:6], err), (0, "token ", want))
        body = self.good.replace("## Change", "## More\n\nText.\n\n## Change")
        code, out, err = self.check(self.data, body)
        self.assertEqual((code, out[:6]), (0, "token "))
        self.assertEqual(err, ["note: body line %d: a heading that is not one of the eight" % number(body, "## More")])

    def test_a_note_for_a_heading_of_any_level(self):
        for text, note in [("#" * n + " More", True) for n in range(1, 7)] + [
                ("  ### More", True), ("###", True), ("#\tMore", True), ("# Problem", True), ("#" * 7 + " More", False),
                ("#More", False), ("    # More", False), ("a # More", False)]:
            with self.subTest(text=text):
                body = "%s\n\n%s" % (text, self.good)      # before the first heading too
                code, out, err = self.check(self.data, body)
                self.assertEqual((code, out[:6]), (0, "token "))
                self.assertEqual(err, ["note: body line 1: a heading that is not one of the eight"] * note)

    def test_the_length_counts_each_character_but_the_empty_lines_around(self):
        n = number(self.good, "## Change")
        note = ["note: body line %d: a section longer than 1500 characters" % n]
        for text, want in ((" " * 1500 + "x", note), ("x" + " " * 1500, note), (" " * 1499 + "x", []),
                           ("x" * 749 + "\n\n" + "x" * 749, []), ("x" * 750 + "\n\n" + "x" * 749, note),
                           ("\n" * 9 + "x" * 1500 + "\n" * 9, [])):
            for end in ("\n", "\r\n"):
                with self.subTest(size=len(text), end=end):
                    code, _, err = self.check(self.data, self.good.replace("The change.", text).replace("\n", end))
                    self.assertEqual((code, err), (0, want))


class ValueTests(Case):
    def judge(self, text, kinds, **changes):
        """The kinds of the reasons for a text in the prose; nothing of the value is printed."""
        data = evidence(**changes)
        body = self.body(evidence()).replace("The change.", text)
        line = number(body, text)
        code, out, err = self.check(data, body)
        self.assertEqual(err, ["body line %d: %s: ***" % (line, kind) for kind in kinds])
        self.assertEqual((code, out[:6]), (1, "") if kinds else (0, "token "))

    def test_a_secret_always_fails(self):
        for secret in SECRETS:
            with self.subTest(form=secret[:3]):
                self.judge("Use %s here." % secret, ["the form of a secret"], allow=[secret])

    def test_the_secrets_are_the_token_lines_of_leakscan(self):
        lines = (ROOT / "tools" / "leakscan.sh").read_text(encoding="utf-8").splitlines()
        patterns = [line.split("\t")[2] for line in lines if line.startswith("token\t")]
        self.assertEqual([p.replace("(^|[^A-Za-z0-9])", "(?<![A-Za-z0-9])") for p in patterns],
                         [pattern.pattern for pattern in describe.SECRETS])

    def test_a_private_value_fails_and_allow_frees_it(self):
        for kind, value in (("a home path", HOME + "jo"), ("a home path", "/ho" + "me/jo"), (HOST, EMAIL),
                            (HOST, ADDRESS), (HOST, "https://www.example.net")):
            allowed = value.replace("https://", "")
            for text in ("See %s", "See %s.", "See (%s), then", "See `%s`"):
                with self.subTest(value=value, text=text):
                    self.judge(text % value, [kind])
                    self.judge(text % value, [], allow=["other", allowed])
                    self.judge(text % value, [kind], allow=[allowed[:-1], allowed + "x"])

    def test_a_value_that_goes_on_is_not_the_allowed_one(self):
        self.judge("See %sexample_ now" % HOME, ["a home path"], allow=[HOME + "example"])
        for allowed, texts in (
                (NAME, ("%s7", "%s.net", "%s_", "%s.7", "%s_x", "%s-", "%s+x.example.net", "\u00e9%s", "%s#x", "%s?x")),
                (ADDRESS, ("%s_", "%sx", "%s4", "%s-old", "%s.example.net", "https://%s.example.net", "https://%s_",
                           "https://node-%s", "git" + AT + "node-%s", "https://1-%s/x", "git" + AT + "1-%s",
                           "https://1.%s", "https://%s-1", "1%s", "1.%s", "%s.1")),
                ("node-" + ADDRESS, ("https://%s4",)), ("1-" + ADDRESS, ("https://%s4",)),
                ("www.example.net", ("https://%s_", "https://%s7/", "https://%s?q=a", "https://%s#a"))):
            for text in texts:
                with self.subTest(text=text, allowed=allowed):
                    self.judge("See %s now" % text % allowed, [HOST], allow=[allowed])
                    self.judge("See %s now" % text % allowed, [], allow=[text % allowed])
        for value in (NAME, NAME + "7", HOME + "example_", ADDRESS + "-old"):
            for behind in ".,;:!?)]}>\"'`*":
                with self.subTest(value=value, behind=behind):
                    self.judge("See %s%s now" % (value, behind), [], allow=[value])

    def test_where_a_line_is_cut(self):
        for char in " \t\x0b\x0c\u00a0\u2003()[]<>\"`":
            with self.subTest(char=char):
                self.judge("x%s%s%sy" % (char, NAME, char), [], allow=[NAME])
                self.judge("%s%s%s" % (NAME, char, ADDRESS), [HOST, HOST])
                self.judge("name%s%swww.example.net" % (AT, char), [])          # the `@` and the dot are apart
        for char in "!#$%&'*+/=?^_{|}~.,;:-\\\u200b":
            with self.subTest(char=char):
                self.judge("o%s%s" % (char, NAME), [HOST], allow=[NAME])
                self.judge("o%s%s" % (char, NAME), [], allow=["o" + char + NAME])

    def test_the_marks_that_are_taken_off_both_ends_of_a_piece(self):
        for mark in ".,;:!?'*{}":
            for before, behind in ((1, 1), (3, 3), (1, 0), (0, 1), (2, 1), (1, 2)):
                with self.subTest(mark=mark, before=before, behind=behind):
                    self.judge("See %s%s%s now" % (mark * before, NAME, mark * behind), [], allow=[NAME])
        self.judge("See {*'%s'*}., now" % NAME, [], allow=[NAME])
        self.judge("See https://www. and jo%smail. now" % AT, [])                # no dot is left behind these
        for mark in "-_#$%&+/=^|~\\":
            for text in (mark + NAME, NAME + mark):
                if text != NAME + "/":              # its host is the allowed one
                    with self.subTest(text=text):
                        self.judge("See %s now" % text, [HOST], allow=[NAME])

    def test_which_pieces_are_suspect(self):
        for text in ("jo%sb.c", "%s.x", "a%sb/c.d", "https://a.b", "x://a.b", "https://localhost/x.html", "1://2.3",
                     "name%s1.5.0", "https://1-5.0.0/", "https://12.5/x", FOUR, FOUR + ".5", "123" + FOUR,
                     WIDEST, WIDEST + "9", "x" + FOUR + "y", "a/" + FOUR + "/b", "v=" + FOUR):
            text = text.replace("%s", AT)
            with self.subTest(text=text):
                self.judge("See %s now" % text, [HOST])
                self.judge("See %s now" % text, [], allow=[text])
        for text in ("example.net", "a.b%sc", "a.b://c", "://a.b", "thanks %sjo.", "ssh://localhost/x", "https:/a.b",
                     "a:b.c", "1.2.3", "1.2.3.x.4", "1.2.3..4", "1.2.3,4", "1.2.3.\u0664", "1.2.3.\u00b2",
                     "1.2.3-4.5") + FOUR_DIGITS:
            with self.subTest(text=text):
                self.judge("See %s now" % text.replace("%s", AT), [])

    def test_the_host_of_a_piece(self):
        host = "www.example.net"
        for text in ("https://%s", "GIT://%s", "https://%s/", "https://%s/a.b/c?d#e", "https://%s:1",
                     "https://%s:65535/x", "x://%s", "%s:80/a:b", "https://%s//x", "https://%s/1.2.3"):
            with self.subTest(text=text):
                self.judge("See %s now" % text % host, [], allow=[host])
        for text in ("git+ssh://%s", "h2://%s", "\u00e9://%s", "//%s" + AT + "a.b", "https://https://%s",
                     "https://%s:123456", "https://%s:x", "https://%s:/x", "https://%s:80:80", "https://%s:\u0661/x",
                     "https://%s\\x", "https://x/%s", "https://me" + AT + "%s", "git" + AT + "%s:x/y",
                     "mailto:" + AT + "%s"):
            with self.subTest(text=text):
                self.judge("See %s now" % text % host, [HOST], allow=[host])

    def test_what_a_free_host_does_not_free_behind_it(self):
        for free in ("git.example.org", "127.0.0.1", "0.0.0.0", ADDRESS):
            for path, good in (("/a/b.c", True), ("/1.2.3", True), ("/a:b//c", True), ("/" + AT, False),
                               ("/a" + AT + "b.c", False), ("/" + AT + "x", False), ("/a://b", False),
                               ("/https://www.example.net", False), ("/" + FOUR, False), ("/x" + FOUR + "y", False),
                               ("/" + WIDEST, False)) + tuple(("/" + text, True) for text in FOUR_DIGITS):
                with self.subTest(free=free, path=path):
                    text = "https://" + free + path
                    self.judge(text, [] if good else [HOST], allow=[ADDRESS])
                    self.judge(text, [], allow=[ADDRESS, text])

    def test_what_is_free(self):
        for text in ("127.0.0.1", "0.0.0.0", "http://0.0.0.0:80/", "https://git.example.org/owner",
                     "(https://git.example.org).", "https://git.example.org:443", "'https://git.example.org'",
                     "Is it https://git.example.org?"):
            with self.subTest(text=text):
                self.judge(text, [])
        for text in ("127.0.0." + "2", "https://GIT.example.org/x", "https://git.example.org_/x",
                     "https://git.example.org.example.net", "https://me%sgit.example.org/x", "name%sgit.example.org",
                     "http://127.0.0.1.example.net/", "http://127.0.0.1,www.example.net/", "https://node-127.0.0.1/",
                     "https://1-127.0.0.1", "https://127.0.0.1-1", "name%s127.0.0.1", "http://127.0.0.1?q=a",
                     "http://127.0.0.1#a"):
            with self.subTest(text=text):
                self.judge(text.replace("%s", AT), [HOST])
        self.judge("https://me:pw%sa_b.example.net/" % AT, [HOST], allow=["a_b.example.net", "me"])

    def test_an_allowed_home_path_before_other_text(self):
        for text in ("%s/notes.txt", "%s and more", "%s/a, %s/b"):
            self.judge(text.replace("%s", HOME + "jo"), [], allow=[HOME + "jo"])
        self.judge("%sjo/notes and %sjoe/notes" % (HOME, HOME), ["a home path"], allow=[HOME + "jo"])
        self.judge("%sjo%swww.example.net" % (HOME, AT), ["a home path", HOST])

    def test_the_host_of_repo_is_free_in_each_form(self):
        for host in (ADDRESS, ADDRESS + "-a.example.org", ADDRESS + ".example.org", "git.example.org",
                     "git-1.example", "node-" + ADDRESS, "node-127.0.0.1",
                     "1-" + ADDRESS, "1-127.0.0.1", ADDRESS + "-1", "1." + ADDRESS):
            for text in ("https://%s/owner/repo", "https://%s:8443/x", "ssh://%s", "(https://%s)", "on %s."):
                with self.subTest(host=host, text=text):
                    self.judge(text % host, [], repo=host + "/owner/repo")
        for text in ("https://%s/owner/repo", "https://%s:8443/x"):
            self.judge(text % "git.example.org.", [], repo="git.example.org./owner/repo")
        self.judge("https://%s4/x" % ADDRESS, [HOST], repo=ADDRESS + "/owner/repo")

    def test_a_number_sign_and_a_sign_behind_an_address(self):                 # P60
        for text in (NAME + "#=x", NAME + "?=x", NAME + "#", "mailto:" + NAME + "#x=y"):
            with self.subTest(text=text):
                self.judge("See %s now" % text, [HOST], allow=[NAME])
                self.judge("See %s now" % text, [], allow=[text])

    def test_an_apostrophe_before_an_address_is_no_part_of_it(self):           # P61
        self.judge("See '%s'x now" % NAME, [], allow=[NAME + "'x"])
        self.judge("See '%s'x now" % NAME, [HOST], allow=[NAME])
        self.judge("See '%s now" % NAME, [], allow=[NAME])

    def test_letters_and_other_digits_do_not_make_a_host(self):                # P62
        for value in ("1.\u00b2", "1.5", "1.x"):
            with self.subTest(value=value):
                self.judge("https://%s/x" % value, [HOST])
                self.judge("https://%s/x" % value, [], allow=[value])

    def test_every_value_of_every_line_is_found(self):
        body = self.body(evidence()).replace("The change.", "%s %s\n%s" % (ADDRESS, ADDRESS, EMAIL))
        n = number(body, "%s %s" % (ADDRESS, ADDRESS))
        self.fails(evidence(), body, ["body line %d: %s: ***" % (line, HOST) for line in (n, n, n + 1)])


class MentionTests(Case):
    def judge(self, text, words, tools=()):
        body = self.body(evidence()).replace("The change.", text)
        n = number(body, text.split("\n")[0])
        code, out, err = self.check(evidence(subject_tools=list(tools)), body)
        self.assertEqual(err, ["body line %d: a mention of `%s`" % (n, word) for word in words])
        self.assertEqual(code, 1 if words else 0)

    def test_each_word_in_any_case_and_as_a_plural(self):
        words = ("reviewer", "Claude", "Codex", "Copilot", "kumite", "AI-generated", "generated with",
                 "co-authored-by")
        self.assertEqual(words, describe.WORDS)
        for word in words:
            for text in (word, word.upper(), word.lower() + "s", "(%s)" % word, "_%s_" % word, "__%s__" % word,
                         "the %s's" % word):
                with self.subTest(text=text):
                    self.judge(text, [word])
            for text in ("x" + word, word + "x", word + "_x", "x_" + word, word + "1"):
                with self.subTest(text=text):
                    self.judge(text, [])
        self.judge("It is generated\nwith care", ["generated with"])

    def test_a_subject_tool_frees_the_word_that_it_equals(self):
        self.judge("Codex and Claude", ["Claude", "Codex"])
        self.judge("Codex and Claude", ["Claude"], tools=["cODEX"])
        self.judge("Claude Code", ["Claude"], tools=["Claude Code", "Claud", "laude"])


class DiffTests(Case):
    DIFF = ("diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1,3 +1,3 @@ def f\n one\n-two\n+2\n three\n"
            "@@ -9 +9,2 @@\n-nine\n+9\n+ten\n\\ No newline at end of file\n"
            "diff --git a/y b/y\n--- /dev/null\n+++ b/y\n@@ -0,0 +1,2 @@\n+a\r\n+\x0cb\n")

    COUNT = "diff line %d: the lines of this hunk are not those that its header counts"
    UNKNOWN = "diff line %d: a hunk header that is not of the known form"
    NO_END = "--diff: no line feed at the end, so it was cut"
    NO_DIFF = "--diff: no line that begins with `diff --git `, so this is no diff"
    FILE = "diff --git a/x b/x\n"

    def judge(self, diff, reasons):
        body = self.body(evidence())
        (self.fails if reasons else self.passes)(evidence(), body, *([reasons] if reasons else []),
                                                 "--diff", self.file(diff))

    def test_a_whole_diff_passes(self):
        for diff in (self.DIFF, self.DIFF.replace("\n one\n", "\n\n"), self.DIFF.replace("\n one\n", "\n\r\n"),
                     "A message.\n" + self.DIFF, self.FILE):
            self.judge(diff, [])

    def test_the_end_of_the_input_and_the_line_of_a_file(self):
        self.judge(self.DIFF[:-1], [self.NO_END])
        self.judge(self.DIFF[:-1] + "\r", [self.NO_END])
        self.judge("", [self.NO_END, self.NO_DIFF])
        self.judge("diff --git ", [self.NO_END])
        for text in ("\n", "fatal: bad revision\n", "+++ b/x\n", " " + self.FILE, "diff --git\n", "diff --cc x\n",
                     "--- a/x\n+++ b/x\n@@ -1 +1 @@\n-a\n+b\n", "x\r" + self.FILE, "Diff --git a/x b/x\n"):
            with self.subTest(text=text):
                self.judge(text, [self.NO_DIFF])

    def test_a_diff_cut_at_each_line(self):
        lines = [line + "\n" for line in self.DIFF.split("\n")[:-1]]
        self.assertEqual(len(lines), 19)
        want = {0: [self.NO_END, self.NO_DIFF]}
        want.update((n, [self.COUNT % 4]) for n in (4, 5, 6, 7))
        want.update((n, [self.COUNT % 9]) for n in (9, 10, 11))
        want.update((n, [self.COUNT % 17]) for n in (17, 18))
        for n in range(len(lines) + 1):
            with self.subTest(lines=n):             # a cut elsewhere is not seen
                self.judge("".join(lines[:n]), want.get(n, []))

    def test_the_form_of_a_hunk_header(self):
        for header in ("@@ -1 +1 @@", "@@ -1,1 +1 @@", "@@ -1 +1,1 @@", "@@ -10,1 +20,1 @@ def f @@",
                       "@@ -1 +1 @@ x\r", "@@ -1234,1 +56789,1 @@"):
            with self.subTest(header=header):
                self.judge(self.FILE + header + "\n-a\n+b\n", [])
        for header in ("@@", "@@ -1 @@", "@@ -1,x +1 @@", "@@ -1 +1,x @@", "@@ -1, +1 @@", "@@ -1 +1, @@", "@@ -1 +1",
                       "@@ -1 +1 @@@", "@@ -1 +1 @@x", "@@ -1 +1 @@ ", "@@ -1 +1 @@\r", "@@@ -1 -1 +1 @@@",
                       "@@ +1 -1 @@", "@@-1 +1 @@",
                       "@@ -\u0661 +1 @@", "@@ -1 +\u0661 @@", "@@ -1,\u0661 +1 @@", "@@ -1 +1,\u0661 @@",
                       "@@ - +1 @@", "@@ -1 + @@", "@@ -1+1 @@", "@@ -1 +1@@", "@@ a line of a message"):
            with self.subTest(header=header):       # it opens no hunk, so what follows is not judged
                self.judge(self.FILE + header + "\n-a\n+b\n", [self.UNKNOWN % 2])
                self.judge(self.DIFF + header + "\n" + self.DIFF, [self.UNKNOWN % 20])
        self.judge(self.FILE + " @@ -1\n", [])

    def test_a_hunk_header_changed_at_each_place(self):                        # P80
        parts = ("@@", " ", "-", "1", ",", "1", " ", "+", "1", ",", "1", " ", "@@")
        good = {"@@ -11 +1,1 @@": [], "@@ -1,1 +11 @@": [],                    # a comma missing: a longer number
                "@@ -11,1 +1,1 @@": [], "@@ -1,1 +11,1 @@": [],                # the number of a line doubled
                "@@ -1,11 +1,1 @@": [self.COUNT % 2], "@@ -1,1 +1,11 @@": [self.COUNT % 2],    # a count doubled
                " -1,1 +1,1 @@": [], "@ -1,1 +1,1 @@": [], "x -1,1 +1,1 @@": []}      # no `@@` first: not judged
        made = set()
        for k, part in enumerate(parts):
            for other in ("", part[:-1], part * 2, "x"):                       # missing, cut, doubled, a letter
                header = "".join(parts[:k] + (other,) + parts[k + 1:])
                made.add(header)
                with self.subTest(header=header):
                    self.judge(self.FILE + header + "\n-a\n+b\n", good.get(header, [self.UNKNOWN % 2]))
        self.assertEqual(set(good) - made, set())
        self.judge(self.FILE + "".join(parts) + "\n-a\n+b\n", [])

    def test_the_counts_of_a_hunk_that_are_left_out_are_one(self):
        for header, body in (("@@ -1 +1,2 @@", "-a\n+b\n+c\n"), ("@@ -1,2 +1 @@", "-a\n-b\n+c\n"),
                             ("@@ -1 +1 @@", " a\n"), ("@@ -1,0 +1 @@", "+a\n"), ("@@ -1 +0,0 @@", "-a\n"),
                             ("@@ -0,0 +0,0 @@", "")):
            with self.subTest(header=header):
                self.judge(self.FILE + header + "\n" + body, [])
                self.judge(self.FILE + header + "\n" + body + "@@ x\n", [self.UNKNOWN % (3 + body.count("\n"))])
                if body:
                    self.judge(self.FILE + header + "\n" + "".join(body.splitlines(True)[:-1]),
                               [self.COUNT % 2])

    def test_counts_of_more_than_one_digit(self):                              # P71
        for old, new in ((10, 10), (10, 1), (1, 10), (12, 34), (123, 1), (1, 123)):
            head = self.FILE + "@@ -1,%d +1,%d @@\n" % (old, new)
            with self.subTest(old=old, new=new):
                self.judge(head + "-a\n" * old + "+b\n" * new, [])
                self.judge(head + "-a\n" * old + "+b\n" * (new - 1), [self.COUNT % 2])
                self.judge(head + "+b\n" * new + "-a\n" * (old - 1), [self.COUNT % 2])

    def test_which_side_each_line_of_a_hunk_counts_on(self):
        mark = "\\ No newline at end of file"
        for line, old, new in (("", 1, 1), ("\r", 1, 1), (" ", 1, 1), (" a", 1, 1), (" \r", 1, 1), ("-", 1, 0),
                               ("--- a", 1, 0), ("-a", 1, 0), ("+", 0, 1), ("+++ b", 0, 1), ("+a\r", 0, 1),
                               (mark, 0, 0), ("\\", 0, 0)):
            with self.subTest(line=line):
                self.judge(self.FILE + "@@ -1,%d +1,%d @@\n%s\n-z\n" % (old + 1, new, line), [])
                self.judge(self.FILE + "@@ -1,%d +1,%d @@\n%s\n+z\n" % (old, new + 1, line), [])
                if old:                             # one less than the line needs
                    self.judge(self.FILE + "@@ -1,0 +1,2 @@\n%s\n+z\n+z\n" % line, [self.COUNT % 2])
                if new:
                    self.judge(self.FILE + "@@ -1,2 +1,0 @@\n%s\n-z\n-z\n" % line, [self.COUNT % 2])
        for line in ("x", "\r\r", "\ra", "\t", "\x0c", "\u00a0", "\u2028", "@", "#", "diff --git a/y b/y",
                     "index 1234..5678"):
            with self.subTest(line=line):
                self.judge(self.FILE + "@@ -1,2 +1,2 @@\n-a\n%s\n+b\n c\n" % line, [self.COUNT % 2])

    def test_a_hunk_that_is_too_short_is_named_and_the_next_ones_are_read(self):
        self.judge(self.DIFF.replace("+ten\n\\ No newline at end of file\n", ""), [self.COUNT % 9])
        self.judge(self.DIFF.replace(" three\n", "").replace("+a\r\n", ""), [self.COUNT % 4, self.COUNT % 16])
        self.judge(self.DIFF.replace(" three\n@@ -9 +9,2 @@", "@@ -9 @@"), [self.COUNT % 4, self.UNKNOWN % 8])

    def test_no_other_line_is_judged(self):                                    # P63: the first ones
        for line in ("index 1234..5678\r\r", "index 123..456 100644", "index", "", "x", "+x", "-x", " x", "\r", "-- ",
                     "--- ", "+++ b/x", "--- a/x", "\\ No newline at end of file", "old mode 100644",
                     "Binary files a and", "similarity index 90%", "GIT binary patch"):
            for before in (self.FILE, self.DIFF):
                with self.subTest(line=line, before=before):
                    self.judge(before + line + "\n", [])
                    self.judge(before + line + "\n" + self.DIFF, [])

    def test_a_diff_from_standard_input(self):
        body = self.body(evidence())
        for data, code in ((self.DIFF.encode("utf-8"), 0), (self.DIFF.encode("utf-8")[:-4], 1), (b"\xff", 2)):
            with mock.patch.object(sys, "stdin", mock.Mock(buffer=io.BytesIO(data))):
                self.assertEqual(self.check(evidence(), body, "--diff", "-")[0], code)
        with mock.patch.object(sys, "stdin", None):
            self.assertEqual(self.check(evidence(), body, "--diff", "-"), (2, "", ["error: --diff: AttributeError"]))


class TokenTests(Case):
    def test_the_bytes_that_the_token_is_made_from(self):
        data = evidence()
        body = self.body(data).replace("\n", "\r\n")
        raw = json.dumps(data).encode("utf-8")
        whole = b"".join(b"%d\n%s" % (len(part), part)
                         for part in (body.encode("utf-8"), raw, data["repo"].encode(), HEAD.encode()))
        self.assertEqual(self.check(data, body), (0, "token %s\n" % hashlib.sha256(whole).hexdigest(), []))

    def test_the_token_is_made_from_the_bytes_of_the_files(self):
        data = evidence(change="Gr\u00f6\u00dfe \u4e2d \U0001f600.")
        body = self.body(data).encode("utf-8")
        raw = b"\n" + json.dumps(data, ensure_ascii=False, indent=3, sort_keys=True).encode("utf-8") + b"\n"
        whole = b"".join(b"%d\n%s" % (len(part), part) for part in (body, raw, data["repo"].encode(), HEAD.encode()))
        self.assertEqual(self.check(raw, body), (0, "token %s\n" % hashlib.sha256(whole).hexdigest(), []))

    def test_one_byte_of_each_part_and_a_moved_byte_change_it(self):
        parts = [b"body1", b"evidence1", b"repo1", b"head1"]
        seen = {describe.make_token(*parts)}
        for k in range(4):
            seen.add(describe.make_token(*(parts[:k] + [parts[k][:-1] + b"2"] + parts[k + 1:])))
        for k in range(3):
            moved = parts[:k] + [parts[k][:-1], parts[k][-1:] + parts[k + 1]] + parts[k + 2:]
            self.assertEqual(b"".join(moved), b"".join(parts))
            seen.add(describe.make_token(*moved))
        self.assertEqual(len(seen), 8)


class CommandTests(Case):
    def test_a_file_that_cannot_be_read(self):
        fifo = self.dir / "fifo"
        os.mkfifo(str(fifo))
        good = {"--evidence": self.file(evidence()), "--body": self.file(self.body(evidence())),
                "--diff": self.file("")}
        bad = ((str(self.dir / "private-name"), "FileNotFoundError"), (self.file(b"\xff"), "UnicodeDecodeError"),
               (str(self.dir), "IsADirectoryError"), (str(fifo), "not a regular file"))
        for option in good:
            for path, words in bad:
                with self.subTest(option=option, words=words):
                    argv = [item for pair in dict(good, **{option: path}).items() for item in pair]
                    self.assertEqual(self.run_tool("check", *argv), (2, "", ["error: %s: %s" % (option, words)]))
        gone = bad[0][0]
        self.assertEqual(self.run_tool("check", "--evidence", gone, "--body", gone, "--diff", gone),
                         (2, "", ["error: %s: FileNotFoundError" % option for option in good]))

    def test_exit_2_wins_over_1(self):
        self.assertEqual(self.check(evidence(), "no heading", "--diff", self.file(b"\xff")),
                         (2, "", ["error: --diff: UnicodeDecodeError"]))

    def test_usage_errors_repeat_no_value(self):
        unknown = "usage error: an argument that is not known, see --help"
        for argv, line in (
                ([], "usage error: the following arguments are required: command"),
                (["private"], unknown),
                (["write", "--evidence", "x"], "usage error: the following arguments are required: --out"),
                (["check", "--body", "x"], "usage error: the following arguments are required: --evidence"),
                (["check", "--evidence", "x"], "usage error: the following arguments are required: --body"),
                (["check", "--evidence"], "usage error: argument --evidence: expected one argument"),
                (["check", "--evidence", "x", "--body", "x", "private"], unknown),
                (["check", "--evid", "x", "--body", "x", "--evidence", "x"], unknown),
                (["write", "--evidence", "x", "--out", "x", "--diff", "private"], unknown),
                (["check", "--evidence", "x", "--body", "x", "--", "--help"], unknown),
                (["--", "--help"], unknown),
                (["check", "--evidence", "--help"], "usage error: argument --evidence: expected one argument"),
                (["check", "--evidence=--help"], "usage error: the following arguments are required: --body")):
            with self.subTest(argv=argv):
                self.assertEqual(self.run_tool(*argv), (2, "", [line]))

    def test_an_error_of_the_tool_is_exit_2_without_its_text(self):
        with mock.patch.object(describe, "make_records", side_effect=KeyError("private")):
            self.assertEqual(self.check(evidence(), "x"), (2, "", ["error: internal: KeyError"]))

    def test_a_line_that_cannot_be_written_is_exit_2(self):
        source, body = self.file(evidence()), self.file(self.body(evidence()))
        long_body = self.file(self.body(evidence()).replace("The change.", "x" * 1501))
        for name, path in (("stdout", body), ("stderr", long_body)):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.object(sys, name, None):
                self.assertEqual(describe.main(["check", "--evidence", source, "--body", path]), 2)
            self.assertEqual(out.getvalue(), "")
        with mock.patch.object(sys, "stdout", None):
            self.assertEqual(describe.main(["--help"]), 2)

    def test_the_help_of_each_command(self):
        for argv in (["--help"], ["write", "--help"], ["check", "--help"], ["-h"]):
            code, out, err = self.run_tool(*argv)
            self.assertEqual((code, err), (0, []))
            self.assertLess(len(out.splitlines()), 45)
            words = " ".join(out.split())
            self.assertIn("The check does not show that the prose is right", words)
            self.assertIn("Nothing is published", words)
            self.assertIn("a hunk header not of the form `@@ -a[,b] +c[,d] @@`, with or without a space and "
                          "text behind it, a hunk that is shorter than its header says. Nothing else of it is "
                          "judged:", words)
            self.assertIn("a cut at the end of a line inside a file header, between two hunks or between two "
                          "files is not seen", words)
            self.assertIn("a version such as `name@1.5.0` too", words)
            self.assertIn("Nothing else of it is judged", words)
            self.assertIn("a line that begins with `## ` is a heading wherever it stands", words)

    def test_help_as_the_value_of_an_option_is_a_file(self):
        self.assertEqual(self.run_tool("check", "--evidence=--help", "--body=-h"),
                         (2, "", ["error: --evidence: FileNotFoundError", "error: --body: FileNotFoundError"]))

    def test_as_a_program_it_writes_only_its_target(self):
        tools = self.dir / "tools"
        tools.mkdir()
        for name in ("describe.py", "evidence_table.py", "kit_version_check.py"):
            (tools / name).write_bytes((ROOT / "tools" / name).read_bytes())
        env = {name: value for name, value in os.environ.items() if not name.startswith("PYTHON")}
        out = self.dir / "body"

        def program(*argv):
            return subprocess.run([sys.executable, str(tools / "describe.py")] + list(argv), env=env, timeout=60,
                                  cwd=str(self.dir), input=DiffTests.DIFF.encode("utf-8"), stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE)

        def files():
            return {path: path.read_bytes() for path in self.dir.rglob("*") if path.is_file()}
        source = self.file(evidence())
        before, inputs = set(self.dir.rglob("*")), files()
        done = program("write", "--evidence", source, "--out", str(out))
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, b"", b""))
        self.assertEqual(set(self.dir.rglob("*")) - before, {out})
        written = {**inputs, out: out.read_bytes()}
        self.assertEqual(files(), written)
        done = program("check", "--evidence", source, "--body", str(out), "--diff", "-")
        self.assertEqual((done.returncode, done.stdout[:6], done.stderr), (0, b"token ", b""))
        self.assertEqual(program("check", "--evidence", source, "--body", source).returncode, 1)
        self.assertEqual(set(self.dir.rglob("*")) - before, {out})
        self.assertEqual(files(), written)

    def test_the_source_imports_and_calls_nothing_that_starts_a_program_or_connects(self):
        modules, names, forbidden = names_in(SOURCE.read_text(encoding="utf-8"))
        self.assertIn("os", modules)
        self.assertIn("unlink", names)
        self.assertEqual(forbidden, [])

    def test_the_static_check_sees_each_name_that_it_forbids(self):            # P81
        self.assertEqual(sorted(MODULES), [
            "_socket", "asyncio", "ctypes", "ftplib", "http", "importlib", "multiprocessing", "pty", "requests",
            "runpy", "smtplib", "socket", "ssl", "subprocess", "urllib"])
        self.assertEqual(sorted(STARTS), [
            "__import__", "eval", "exec", "fork", "popen", "posix_spawn", "spawn", "startfile", "system"])
        for name in MODULES:
            for line in ("import %s", "from %s import x", "import os, %s as x", "import %s.x", "from %s.x import y",
                         "import %s as a", "import %s.x as a", "from %s import y as a"):          # P92
                with self.subTest(line=line % name):
                    self.assertEqual(names_in(line % name)[2], [name])
        for name in STARTS + ("execv", "spawnv"):
            for line in ("os.%s(x)", "from os import %s", "%s(x)",
                         "from os import %s as a", "from os import path, %s as a"):               # P92
                with self.subTest(line=line % name):
                    self.assertEqual(names_in(line % name)[2], [name])

    def test_no_program_is_started_no_connection_made_and_nothing_else_opened_for_writing(self):
        watch = ("import os, runpy, sys\n"
                 "events = ('subprocess.Popen', 'os.system', 'os.exec', 'os.posix_spawn', 'os.fork')\n"
                 "writes = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND\n"
                 "may = sys.argv[1]\n"
                 "def hook(event, args):\n"
                 "    if event in events or event.startswith('socket.'):\n"
                 "        os._exit(9)\n"
                 "    if event == 'open' and args[2] & writes and args[0] != may:\n"
                 "        os._exit(8)\n"
                 "sys.addaudithook(hook)\n"
                 "sys.argv = sys.argv[2:]\n"
                 "runpy.run_path(sys.argv[0], run_name='__main__')\n")

        def watched(may, *argv, given=b""):
            """The exit code; 9: a program or a connection, 8: a path other than `may` opened for writing."""
            return subprocess.run([sys.executable, "-B", "-c", watch, may] + list(argv), timeout=60, input=given,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE).returncode
        out, other = str(self.dir / "body"), str(self.dir / "other")
        for line, code in (("import subprocess, sys; subprocess.Popen([sys.executable, '-V'])", 9),
                           ("import os; os.system('true')", 9),
                           ("import os; os.execv('/nowhere', ['x'])", 9),
                           ("import os; os.posix_spawn('/nowhere', ['x'], {})", 9),
                           ("import os; os.fork()", 9), ("import socket; socket.socket()", 9),
                           ("import _socket; _socket.gethostbyname('127.0.0.1')", 9),
                           ("import socket; socket.getaddrinfo('127.0.0.1', 9)", 9),
                           # raised by name: a real call is stopped before it, when its socket is made
                           ("import sys; sys.audit('socket.connect', None, None)", 9),
                           ("import sys; sys.audit('socket.sendto', None, None)", 9),
                           # no event of this name exists: every one below `socket.` counts, not a list (P82)
                           ("import sys; sys.audit('socket.made_up', None)", 9),
                           ("import os, sys; open(sys.argv[1], 'x').close(); os.unlink(sys.argv[1])", 8),
                           ("import sys; open(sys.argv[1], 'w')", 8), ("import sys; open(sys.argv[1], 'ab')", 8),
                           ("import sys; open(sys.argv[0], 'r+')", 8),
                           ("import os, sys; os.open(sys.argv[1], os.O_RDONLY | os.O_CREAT)", 8),
                           ("import os, sys; os.open(sys.argv[0], os.O_WRONLY)", 8),
                           ("import os, sys; os.open(sys.argv[0], os.O_RDONLY | os.O_TRUNC)", 8),
                           ("import os, sys; os.open(sys.argv[0], os.O_RDONLY | os.O_APPEND)", 8),
                           ("import sys; open(sys.argv[0]).close(); open(sys.argv[2], 'x').close()", 0)):
            with self.subTest(line=line):          # the watch sees each of them, and lets reads and `may` pass
                self.assertEqual(watched(out, self.file(line), other, out), code)
                self.assertFalse(os.path.exists(other))
        os.unlink(out)
        source, diff = self.file(evidence()), self.file(DiffTests.DIFF)
        self.assertEqual(watched(out, str(SOURCE), "write", "--evidence", source, "--out", out), 0)
        self.assertTrue(os.path.exists(out))
        for where, given in ((diff, b""), ("-", DiffTests.DIFF.encode("utf-8"))):
            for body, code in ((out, 0), (source, 1)):
                with self.subTest(diff=where, code=code):
                    self.assertEqual(watched("", str(SOURCE), "check", "--evidence", source, "--body", body,
                                             "--diff", where, given=given), code)


class DocsTests(Case):
    def test_the_example_is_filled_and_passes(self):
        data = json.loads(EXAMPLE.read_text(encoding="utf-8"))
        for name in ("ran", "not_run", "apply", "rollback", "findings", "limits"):
            self.assertTrue(data[name], name)
        self.passes(data, self.body(data))

    def test_parts_names_the_describe_tool(self):
        lines = (ROOT / "docs" / "parts.md").read_text(encoding="utf-8").splitlines()
        start = lines.index("| Part | What it is | Read first | Works alone |")
        rows = [line.split("|") for line in takewhile(lambda line: line.startswith("|"), lines[start:])]
        named = [(len(row), row[3].strip()) for row in rows if len(row) > 3 and "tools/describe.py" in row[3]]
        self.assertEqual(named, [(6, "`tools/describe.py`")])
        row = next(row for row in rows if "tools/describe.py" in row[3])
        self.assertIn("a diff that was cut inside a line, a hunk that is shorter than its header says (a cut at the "
                      "end of a line inside a file header, between two hunks or between two files is not seen)", row[2])
        self.assertTrue(any("Example inputs:" in line for line in lines))
        self.assertIn("`examples/evidence.json`", "\n".join(lines[start + len(rows):]))


if __name__ == "__main__":
    unittest.main()
