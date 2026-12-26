"""One rule for how a path or id is shown (model.shown), in every writer: two names never look alike, also where a
document folds blanks or a stream writes a character as its number."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import html
import io
import json
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import walkthrough_fixture as fixture  # noqa: E402
from kumite_walkthrough import cli, cover, model, render_html, render_md, sources, term, viewer_plain  # noqa: E402
from test_walkthrough_cli_check import tool  # noqa: E402
from test_walkthrough_gaps import check, tour_of  # noqa: E402

# name: its form on a UTF-8 stream, None for "as it is"
CASES = {
    "a": None, "a b": None, "\u00e9": None, "\U0001f600": None,
    " a": r'"\u0020a"', "a ": r'"a\u0020"', "a  b": r'"a\u0020\u0020b"', "a   b": r'"a\u0020\u0020\u0020b"',
    r"\xe9": r'"\\xe9"', r"\u00e9": r'"\\u00e9"', "e\u0301": r'"e\u0301"', "\u00e9e\u0301": r'"\u00e9e\u0301"',
    "a\tb": r'"a\u0009b"', "a\nb": r'"a\u000ab"', "a\u202eb": r'"a\u202eb"', "a\u200bb": r'"a\u200bb"', "a\u00a0b": r'"a\u00a0b"',
    "a\U000e0001b": r'"a\udb40\udc01b"', '"a"': r'"\"a\""', 'a"b': None, "a\\b": r'"a\\b"', "a?b": None, "a    b": r'"a\u0020\u0020\u0020\u0020b"',
}
# printable for Python, and yet they draw nothing: the first and the last of each run in model._UNSEEN
CASES.update(("a%cb" % n, r'"a\u%04xb"' % n) for n in (0x34f, 0x115f, 0x1160, 0x17b4, 0x17b5, 0x180b, 0x180f, 0x2800, 0x3164, 0xfe00, 0xfe0f, 0xffa0))
CASES.update({"a\U000e0100b": r'"a\udb40\udd00b"', "a\U000e01efb": r'"a\udb40\uddefb"'})
ASCII = dict(CASES, **{"\u00e9": r'"\u00e9"', "\U0001f600": r'"\ud83d\ude00"'})


def stream(code):
    return io.TextIOWrapper(io.BytesIO(), encoding=code, newline="\n")


def fold(text):
    return re.sub(r"[ \t\n]+", " ", text).strip(" ")


class RuleTests(unittest.TestCase):
    def test_the_form_of_each_case(self):
        for code, table in (("utf-8", CASES), ("ascii", ASCII)):
            with model.writing_to(stream(code)):
                for name, form in table.items():
                    with self.subTest(name=name, code=code):
                        got = model.shown(name)
                        self.assertEqual(got, name if form is None else form)
                        self.assertEqual(json.loads(got) if form else got, name)
                        self.assertEqual((term.clean(got, True), fold(got), model.writable(stream(code), got)), (got, got, got))
        self.assertEqual(model.shown(""), '""')
        self.assertEqual(model.shown("\udcff"), r'"\udcff"')

    def test_the_streams_of_now(self):
        nothing = io.StringIO()  # names no encoding
        for streams, form in (((), "\u00e9"), ((None,), "\u00e9"), ((stream("utf-8"),), "\u00e9"), ((stream("latin-1"),), "\u00e9"),
                              ((nothing,), r'"\u00e9"'), ((mock.Mock(encoding="no-such"),), r'"\u00e9"'),
                              ((stream("utf-8"), stream("ascii")), r'"\u00e9"')):
            with model.writing_to(stream("ascii")):
                with model.writing_to(*streams):
                    self.assertEqual(model.shown("\u00e9"), form)
                self.assertEqual(model.shown("\u00e9"), r'"\u00e9"')
        with self.assertRaises(KeyError), model.writing_to(nothing):
            raise KeyError
        self.assertEqual(model.shown("\u00e9"), "\u00e9")
        with model.writing_to(stream("shift_jis")):  # it writes a yen sign as a backslash
            self.assertEqual(model.shown("\u00a5"), r'"\u00a5"')


class WriterTests(unittest.TestCase):
    def setUp(self):
        """A commit that adds a file for each case. Not by way of the file system, which may take two names as one."""
        self.repo = fixture.make(self)
        self.repo.write("base", "x\n")
        base = self.repo.commit()
        self.repo.write("one", "x\n")
        oid = self.repo.git("hash-object", "-w", "one")
        self.repo.git("config", "core.precomposeunicode", "false")
        self.repo.git("update-index", "-z", "--index-info", stdin="".join("100644 %s\t%s\0" % (oid, n) for n in CASES).encode())
        self.repo.git("commit", "-q", "-m", "all")
        self.pick = ("--base", base, "--head", self.repo.git("rev-parse", "HEAD"))
        self.source = sources.read(self.repo.top, "range", base, self.pick[-1])
        self.assertEqual({h.path for h in self.source.hunks}, set(CASES))

    def same(self, got, table=CASES):
        """These names, each once, in the form of the table."""
        want = sorted(name if form is None else form for name, form in table.items())
        self.assertEqual(len(set(map(fold, want))), len(CASES))
        self.assertEqual(sorted(got), want)

    def ids(self, table):
        """The same for ids: a number follows, so a blank at the end of the path stands inside."""
        return {name + "#1": None if form is None else name + "#1" if name == "a " else form[:-1] + '#1"' for name, form in table.items()}

    def tours(self):
        """The results of a tour that claims nothing but one, and of one that names each path in a focus and a finding."""
        bare = tour_of(self.source, self.source.ids[1:])
        full = tour_of(self.source)
        stop = dict(full["stops"][0], hunks=list(self.source.ids))
        half = len(CASES) // 2
        paths = [h.path for h in self.source.hunks]
        full["stops"] = [dict(stop, id="S%d" % n, hunks=[p + "#1" for p in part], finding_ids=["F%d" % (paths.index(p) + 1) for p in part],
                              focus=[{"path": p, "side": "new", "first": 1, "last": 1} for p in part])
                         for n, part in enumerate((paths[:half], paths[half:]), 1)]
        full["findings"] = [{"id": "F%d" % n, "level": "nit", "state": "open", "text": "t", "path": p, "line": 1} for n, p in enumerate(paths, 1)]
        return self.source.ids[0], check(self.repo, bare), check(self.repo, full)

    def test_the_listing_and_show_on_both_streams(self):
        for code, table in (("utf-8", CASES), ("ascii", ASCII)):
            env = dict(os.environ, PYTHONIOENCODING=code)
            rows = tool("hunks", *self.pick, "--repo", self.repo.top, env=env)[1].split("\n")
            forms = [row.split(" ", 5)[5] for row in rows[rows.index("hunks: %d" % len(CASES)) + 1:-1]]
            self.same(forms, self.ids(table))
            by_id = dict(zip(self.source.ids, forms))
            for hid, form in by_id.items():
                for other in ("utf-8", "ascii") if not hid[0].isalpha() or hid[:2] in ("a ", "e\u0301") else ():
                    with self.subTest(form=form, code=other):
                        with contextlib.redirect_stdout(stream(other)) as out, contextlib.redirect_stderr(stream(other)) as err:
                            done = cli.main(["hunks", *self.pick, "--repo", self.repo.top, "--show=" + form])
                        self.assertEqual((done, err.buffer.getvalue()), (0, b""))
                        with model.writing_to(out):
                            self.assertEqual(out.buffer.getvalue().decode(other).split("\n")[0], model.shown(hid))

    def test_the_errors_on_standard_error(self):
        path = os.path.join(self.repo.dir, "tour.json")
        Path(path).write_text(json.dumps(tour_of(self.source, self.source.ids[1:])), encoding="utf-8")
        for code, table in (("utf-8", CASES), ("ascii", ASCII)):
            done, out, err = tool("check", path, "--repo", self.repo.top, env=dict(os.environ, PYTHONIOENCODING=code))
            self.assertEqual((done, out), (1, ""))
            table = self.ids(table)
            first = self.source.ids[0]
            self.same(re.findall(r"(?m)^E-HUNK-UNCLAIMED (.*): no stop", err) + [table[first] or first], table)

    def test_the_plain_viewer(self):
        first, bare, full = self.tours()
        for code, table in (("utf-8", CASES), ("ascii", ASCII)):
            seen = []
            for result, keys in ((bare, "u\n"), (full, "n\n")):
                out = stream(code)
                viewer_plain.run(result, io.StringIO(keys), out)
                seen.append(out.buffer.getvalue().decode(code))
            table_ids = self.ids(table)
            self.same(set(re.findall(r"(?m)^(.*#1\"?)$", seen[0])) | {table_ids[first] or first}, table_ids)
            self.same(set(re.findall(r"(?m)^(.*#1\"?)$", seen[1])), table_ids)
            self.same(re.findall(r"(?m)^Look at (.*), lines 1-1, new side$", seen[1]), table)
            self.same(re.findall(r"(?m)^F[0-9]+ open nit, (.*) line 1$", seen[1]), table)

    def test_the_documents(self):
        first, bare, full = self.tours()
        ids = self.ids(CASES)
        for code in ("utf-8", "ascii"):  # a document is UTF-8 on every terminal
            with model.writing_to(stream(code)):
                md = [re.sub(r"\\([!-/:-@\[-`{-~])", r"\1", render_md.render(r)) for r in (bare, full)]
                page = [html.unescape(render_html.render(r)) for r in (bare, full)]
            for (left, whole), head, item in ((md, "### (.*)", "- (.*)"), (page, "<h3>(.*)</h3>", "<li>(.*)</li>")):
                hunk = "(?m)^%s$" % head.replace(".*", r".*#1\"?")
                self.same([fold(x) for x in re.findall(hunk, left)], ids)
                self.same([fold(x) for x in re.findall(hunk, whole)], ids)
                self.same([fold(x) for x in re.findall("(?m)^%s$" % item.replace("(.*)", "Look at (.*), lines 1-1, new side"), whole)])
                self.same([fold(x) for x in re.findall("(?m)^%s$" % item.replace("(.*)", r"F[0-9]+, nit, open \((.*):1\): t"), whole)])

    def test_the_errors_in_a_document_are_utf_8_too(self):
        path, out = os.path.join(self.repo.dir, "tour.json"), os.path.join(self.repo.dir, "out.md")
        Path(path).write_text(json.dumps(tour_of(self.source, self.source.ids[1:])), encoding="utf-8")
        got = []
        for code in ("utf-8", "ascii"):
            self.assertEqual(tool("render", path, "--md", out, "--repo", self.repo.top, env=dict(os.environ, PYTHONIOENCODING=code))[0], 1)
            got.append(Path(out).read_bytes())
        self.assertEqual(got[0], got[1])
        self.assertIn("UNCLAIMED \u00e9".encode(), got[0])


if __name__ == "__main__":
    unittest.main()
