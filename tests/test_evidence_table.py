import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import csv
import hashlib
import io
import os
import re
import stat
import string
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import evidence_table  # noqa: E402

SOURCE = ROOT / "tools" / "evidence_table.py"
BEGIN, END = "<!-- evidence:begin -->", "<!-- evidence:end -->"
# Written out, not taken from the tool: a changed schema in the tool must fail here.
RUNS = "number,pair,unit,kind,listed,count_before,sha256_before".split(",")
RESULTS = ("pair,arm,result,implementer_model,reviewer_models,kit_version,protocol_version,base,head,first_check,"
           "review_rounds,findings_blocker,findings_important,audit_confirmed_blocker,audit_confirmed_important,"
           "audit_confirmed_nit,audit_unconfirmed,impl_usd,review_usd,wall_minutes,deviation,note").split(",")
AUDIT = ("audit_confirmed_blocker", "audit_confirmed_important", "audit_confirmed_nit")
WORTH = "Verdict: the cheaper arm was worth it in these pairs"
NOT_WORTH = "Verdict: the cheaper arm was not shown to be worth it in these pairs"
INCONCLUSIVE = "Verdict: inconclusive"
SEPARATED = "The cost result cannot be separated from the lead's cost"
KEPT = ("The author keeps these values in a private register, so this shows only that the list did not change "
        "after them.")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def arm(pair, name, result="clean", usd=("1.00", "2.00"), audit=("0", "0", "0"), **more):
    """One row L or H of results.csv."""
    cells = dict.fromkeys(RESULTS, "")
    cells.update(pair=pair, arm=name, result=result, implementer_model="model-" + name.lower(),
                 reviewer_models="reviewer-a; reviewer-b", kit_version="9.9.1", protocol_version="v4",
                 base="aaaaaaa", head="bbbbbbb", first_check="pass", review_rounds="2", findings_blocker="0",
                 findings_important="1", audit_unconfirmed="0", impl_usd=usd[0], review_usd=usd[1], wall_minutes="30")
    cells.update(zip(AUDIT, audit))
    cells.update(more)
    return cells


def other(pair, name, result, usd="n/a", note="", **more):
    """One row `shared` or `pair`: no figure but the cost."""
    cells = dict.fromkeys(RESULTS, "n/a")
    cells.update(pair=pair, arm=name, result=result, review_usd=usd, note=note)
    cells.update(more)
    return cells


def shared(pair, usd="0.10"):
    return other(pair, "shared", "n/a", usd)


def demo():
    """The rows of results.csv for five made-up pairs: three compared, one void, one skipped."""
    return [arm("demo-1", "L", usd=("1.10", "2.25"), audit=("1", "2", "3"), review_rounds="3", findings_blocker="2",
                findings_important="5", wall_minutes="61"),
            arm("demo-1", "H", usd=("3.40", "1.75"), audit=("0", "1", "1"), findings_important="4",
                wall_minutes="48", note="merged"),
            other("demo-1", "shared", "n/a", "unknown", note="lead and audit"),
            arm("demo-2", "L", usd=("2.05", "4.10"), audit=("0", "2", "0")),
            arm("demo-2", "H", "did not converge", usd=("5.00", "4.80"), audit=("n/a",) * 3),
            shared("demo-2", "3.30"),
            arm("demo-3", "L", "void", usd=("0.90", "unknown"), deviation="another model answered one run"),
            arm("demo-3", "H", "void", usd=("2.00", "1.00")),
            arm("demo-4", "L", usd=("1.00", "1.50"), audit=("0", "0", "2")),
            arm("demo-4", "H", usd=("1.60", "0.90"), audit=("0", "1", "0")),
            shared("demo-4", "2.10"),
            other("demo-5", "pair", "skipped", note="the unit was dropped")]


class World:
    """A temporary folder with records and a page."""

    def __init__(self, test, results=None, pairs=None):
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.test = test
        self.root = Path(tmp.name).resolve()
        self.records = self.root / "records"
        self.records.mkdir()
        self.page = self.root / "page.md"
        self.page.write_bytes(("# Title \u00e9\n\n%s\nold\n%s\n\ntail, no line feed" % (BEGIN, END)).encode("utf-8"))
        self.results = demo() if results is None else results
        self.listed = [{"pair": name, "unit": "unit of " + name, "kind": "private" if name == "demo-2" else "public",
                        "listed": "2026-01-%02d 09:10" % (5 + n)}
                       for n, name in enumerate(pairs or dict.fromkeys(row["pair"] for row in self.results))]
        self.save()

    def save(self):
        """Write all three files; the counts and the sha256 values are right for `self.listed`."""
        self.ends = [self.row(RUNS)]
        for n, cells in enumerate(self.listed):
            before = self.ends[-1]
            full = dict({"number": n + 1, "count_before": n, "sha256_before": sha(before)}, **cells)
            self.ends.append(before + self.row([full[name] for name in RUNS]))
        (self.records / "runs.csv").write_bytes(self.ends[-1])
        self.save_results()
        self.save_kept([len(self.listed)])

    def save_results(self):
        self.put("results.csv", b"".join([self.row(RESULTS)] + [self.row([row[name] for name in RESULTS])
                                                              for row in self.results]))

    def save_kept(self, counts):
        self.put("kept.csv", "date,count,sha256\n" + "".join("2026-02-01,%d,%s\n" % (n, sha(self.ends[n]))
                                                            for n in counts))

    @staticmethod
    def row(cells):
        out = io.StringIO()
        csv.writer(out, lineterminator="\n").writerow(cells)
        return out.getvalue().encode("utf-8")

    def put(self, name, data):
        (self.records / name).write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

    def swap(self, name, old, new):
        path = self.page if name == "page" else self.records / name
        text = path.read_bytes().decode("utf-8")
        self.test.assertIn(old, text)
        path.write_bytes(text.replace(old, new, 1).encode("utf-8"))

    def run(self, *more):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = evidence_table.main(["--records", str(self.records), "--page", str(self.page)] + list(more))
        return code, out.getvalue(), err.getvalue()

    def text(self):
        """The page after a --write that must work."""
        self.test.assertEqual(self.run("--write")[::2], (0, ""))
        return self.page.read_text(encoding="utf-8")

    def cells(self, title, first):
        """The cells of one table row: the row that starts with `first` below the heading `title`."""
        part = self.text().split("### %s\n" % title, 1)[1].split("\n### ", 1)[0]
        rows = [re.split(r"(?<!\\)\|", line)[1:-1] for line in part.split("\n") if line.startswith("| %s |" % first)]
        self.test.assertEqual(len(rows), 1, part)
        return [text.strip() for text in rows[0]]


class Case(unittest.TestCase):
    def broken(self, w, *parts, more=()):
        """The rule is broken: exit 1, one line holds all parts, and --write leaves the page alone."""
        page = w.page.read_bytes()
        code, _, err = w.run(*more)
        self.assertEqual(code, 1, err)
        self.assertTrue([line for line in err.split("\n") if all(part in line for part in parts)], (parts, err))
        code, _, err = w.run("--write", *more)
        self.assertEqual(code, 1, err)
        self.assertEqual(w.page.read_bytes(), page)

    def unusable(self, w, *parts, more=()):
        page = w.page.read_bytes()
        for extra in ((), ("--write",)):
            code, out, err = w.run(*(tuple(more) + extra))
            self.assertEqual((code, out), (2, ""), err)
            for part in parts:
                self.assertIn(part, err)
            self.assertNotIn("internal", err)
        self.assertEqual(w.page.read_bytes(), page)


class PageTests(Case):
    def test_write_then_check_is_exit_0(self):
        w = World(self)
        self.assertEqual(w.run()[0], 1)
        w.text()
        code, out, err = w.run()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("5 pairs", out)

    def test_a_check_writes_nothing(self):
        w = World(self)
        before = {path: path.read_bytes() for path in w.root.rglob("*") if path.is_file()}
        w.run()
        self.assertEqual({path: path.read_bytes() for path in w.root.rglob("*") if path.is_file()}, before)

    def test_a_changed_number_in_the_page_names_the_first_line(self):
        w = World(self)
        lines = w.text().split("\n")
        at = next(n for n, line in enumerate(lines) if "| 3.35 |" in line)
        w.swap("page", "| 3.35 |", "| 3.36 |")
        w.swap("page", KEPT, "x")
        code, _, err = w.run()
        self.assertEqual(code, 1)
        self.assertIn("line %d differs" % (at + 1), err)
        self.assertEqual(err.count("differs"), 1)
        self.assertIn("3.36", err)
        self.assertIn("3.35", err)

    def test_a_line_too_few_or_too_many_is_exit_1(self):
        for old, new in ((KEPT + "\n\n" + END, KEPT + "\n" + END), ("\n" + END, "\nmore\n" + END)):
            w = World(self)
            w.text()
            w.swap("page", old, new)
            code, _, err = w.run()
            self.assertEqual(code, 1)
            self.assertIn("no line", err)

    def test_a_changed_number_in_the_records_is_exit_1(self):
        w = World(self)
        w.text()
        w.swap("results.csv", "2.25", "2.26")
        code, _, err = w.run()
        self.assertEqual(code, 1)
        self.assertIn("differs", err)

    def test_a_broken_kept_value_does_not_hide_a_changed_page(self):
        w = World(self)
        w.text()
        w.swap("page", "| 3.35 |", "| 3.36 |")
        w.save_kept([5, 4])
        code, _, err = w.run()
        self.assertEqual(code, 1)
        self.assertIn("C5", err)
        self.assertIn("differs", err)

    def test_the_text_outside_the_block_stays_byte_for_byte(self):
        w = World(self)
        head, tail = "\ufeffa\r\nb \u2028 c\x0c\n`%s`\n" % BEGIN, "\n\r\nz\x85\t \n\n"
        w.page.write_bytes((head + BEGIN + "\nold\n" + END + tail).encode("utf-8"))
        text = w.run("--write")
        self.assertEqual(text[0], 0, text)
        data = w.page.read_bytes().decode("utf-8")
        self.assertTrue(data.startswith(head + BEGIN + "\n\nTwo implementer models"))
        self.assertTrue(data.endswith("\n" + END + tail))
        self.assertEqual(w.run()[0], 0)

    def test_a_marker_line_with_crlf_is_none(self):
        for first, second in (("\r", "\r"), ("\r", ""), ("", "\r")):
            w = World(self)
            w.page.write_bytes(("a\r\n%s%s\n%s%s\nb\r\n" % (BEGIN, first, END, second)).encode("utf-8"))
            self.unusable(w, "page.md", "needs one line")

    def test_a_page_without_the_two_lines_in_order_is_exit_2(self):
        for lines in ([], [BEGIN], [END], [END, BEGIN], [BEGIN, BEGIN, END], [BEGIN, END, END], [BEGIN + " x", END]):
            w = World(self)
            w.page.write_text("\n".join(["a"] + lines + ["b"]), encoding="utf-8")
            self.unusable(w, "page.md", "needs one line")

    def test_a_failed_rename_leaves_the_old_page_and_no_other_file(self):
        w = World(self)
        before = w.page.read_bytes()
        with mock.patch.object(evidence_table.os, "replace", side_effect=OSError("no")):
            code, out, err = w.run("--write")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("not written", err)
        self.assertEqual(w.page.read_bytes(), before)
        self.assertEqual(sorted(os.listdir(str(w.root))), ["page.md", "records"])

    def test_a_temporary_file_that_cannot_be_removed_is_named(self):
        w = World(self)
        before = w.page.read_bytes()
        with mock.patch.object(evidence_table.os, "replace", side_effect=OSError("no rename")), \
                mock.patch.object(evidence_table.os, "unlink", side_effect=OSError("no removal")):
            code, out, err = w.run("--write")
        self.assertEqual((code, out), (2, ""))
        left = [name for name in os.listdir(str(w.root)) if name.startswith(".evidence_table.")]
        self.assertEqual(len(left), 1)
        for part in ("page.md: not written", "no rename", "no removal", str(w.root / left[0])):
            self.assertIn(part, err)
        self.assertEqual(w.page.read_bytes(), before)

    def test_an_interrupted_write_leaves_the_old_page_and_no_other_file(self):
        w = World(self)
        before = w.page.read_bytes()
        with mock.patch.object(evidence_table.os, "replace", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                w.run("--write")
        self.assertEqual(w.page.read_bytes(), before)
        self.assertEqual(sorted(os.listdir(str(w.root))), ["page.md", "records"])

    def test_an_interrupted_write_names_a_temporary_file_that_stays(self):
        for stop in (KeyboardInterrupt, SystemExit):
            for refusal in (OSError("no removal"), KeyboardInterrupt("no removal")):
                w = World(self)
                before = w.page.read_bytes()
                out, err = io.StringIO(), io.StringIO()
                with mock.patch.object(evidence_table.os, "replace", side_effect=stop), \
                        mock.patch.object(evidence_table.os, "unlink", side_effect=refusal), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    with self.assertRaises(stop):
                        evidence_table.main(["--records", str(w.records), "--page", str(w.page), "--write"])
                left = [name for name in os.listdir(str(w.root)) if name.startswith(".evidence_table.")]
                self.assertEqual(len(left), 1)
                self.assertEqual((out.getvalue(), err.getvalue()), ("", "error: %s is left behind: %s: no removal\n" % (
                    w.root / left[0], type(refusal).__name__)))
                self.assertEqual(w.page.read_bytes(), before)

    def test_an_interrupt_wins_when_stderr_does_not_take_the_name_of_the_file(self):
        w = World(self)
        before = w.page.read_bytes()
        err = mock.Mock()
        err.write.side_effect = OSError("no stderr")
        with mock.patch.object(evidence_table.os, "replace", side_effect=KeyboardInterrupt), \
                mock.patch.object(evidence_table.os, "unlink", side_effect=OSError("no removal")), \
                contextlib.redirect_stderr(err):
            with self.assertRaises(KeyboardInterrupt):
                evidence_table.main(["--records", str(w.records), "--page", str(w.page), "--write"])
        self.assertIn("is left behind", err.write.call_args[0][0])
        self.assertEqual(w.page.read_bytes(), before)

    def test_an_interrupt_after_the_rename_names_no_file(self):
        w = World(self)
        real = os.replace

        def replace(source, target):
            real(source, target)
            raise KeyboardInterrupt
        err = io.StringIO()
        with mock.patch.object(evidence_table.os, "replace", replace), contextlib.redirect_stderr(err):
            with self.assertRaises(KeyboardInterrupt):
                evidence_table.main(["--records", str(w.records), "--page", str(w.page), "--write"])
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(sorted(os.listdir(str(w.root))), ["page.md", "records"])

    def test_the_new_page_comes_from_a_file_beside_it(self):
        w = World(self)
        seen = []
        real = os.replace

        def replace(source, target):
            seen.append((os.path.dirname(source), target, Path(source).read_text(encoding="utf-8").count(KEPT)))
            real(source, target)
        with mock.patch.object(evidence_table.os, "replace", replace):
            w.text()
        self.assertEqual(seen, [(str(w.root), str(w.page), 1)])

    @unittest.skipIf(os.name != "posix" or os.geteuid() == 0, "needs file modes that bind")
    def test_a_page_or_folder_that_is_write_protected_is_exit_2(self):
        for name, mode in (("page.md", 0o444), (".", 0o555)):
            w = World(self)
            before = w.page.read_bytes()
            path = w.root / name
            self.addCleanup(os.chmod, str(w.root), 0o755)
            os.chmod(str(path), mode)
            code, _, err = w.run("--write")
            self.assertEqual(code, 2, name)
            self.assertIn("page.md: not written: PermissionError", err)
            self.assertEqual(w.page.read_bytes(), before)

    @unittest.skipUnless(os.name == "posix", "needs POSIX modes and links")
    def test_mode_and_link_of_the_page_stay(self):
        w = World(self)
        os.chmod(str(w.page), 0o640)
        link = w.root / "link.md"
        link.symlink_to(w.page)
        target, w.page = w.page, link
        w.text()
        self.assertTrue(link.is_symlink())
        self.assertIn(KEPT, target.read_text(encoding="utf-8"))
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o640)


class RunListTests(Case):
    def test_each_cell_of_the_list_has_its_rule(self):
        for column, value in (("number", "7"), ("number", "02"), ("kind", "secret"), ("listed", "2026-02-30 09:10"),
                              ("listed", "2026-1-6 9:10"), ("listed", "2026-01-04 09:10"), ("count_before", "2"),
                              ("sha256_before", "0" * 64)):
            w = World(self)
            w.listed[1][column] = value
            w.save()
            self.broken(w, "runs.csv", "row 2 ", "E1", "`%s`" % column)

    def test_each_row_of_the_list_is_checked(self):
        for row in range(5):
            for column, value in (("number", "7"), ("kind", "secret"), ("listed", "2026-02-30 09:10"),
                                  ("count_before", "7"), ("sha256_before", "0" * 64), ("sha256_before", ""),
                                  ("sha256_before", sha(b""))):
                with self.subTest(row=row, column=column, value=value):
                    w = World(self)
                    w.listed[row][column] = value
                    w.save()
                    self.broken(w, "runs.csv", "row %d " % (row + 1), "E1", "`%s`" % column)

    def test_a_listed_time_is_never_earlier_than_in_the_row_before(self):
        for row in range(1, 5):
            w = World(self)
            w.listed[row]["listed"] = "2026-01-%02d 09:09" % (4 + row)       # a minute before the row before
            w.save()
            self.broken(w, "runs.csv", "row %d " % (row + 1), "E1", "`listed`")

    def test_the_same_time_twice_is_allowed(self):
        w = World(self)
        w.listed[1]["listed"] = w.listed[0]["listed"]
        w.save()
        w.text()

    def test_a_pair_listed_twice_is_a_broken_rule(self):
        for row in range(5):
            w = World(self)
            w.listed.append(dict(w.listed[row], listed="2026-01-20 09:10"))
            w.save()
            self.broken(w, "runs.csv", "row 6 ", "in the list already")

    def test_a_changed_earlier_row_is_seen_by_the_list_and_by_kept(self):
        w = World(self)
        w.save_kept([2, 5])
        w.text()
        w.swap("runs.csv", "unit of demo-2", "unit of demo-X")
        self.broken(w, "runs.csv", "row 3 ", "sha256_before")
        self.broken(w, "kept.csv", "row 1 ", "C5", "another sha256")
        self.broken(w, "kept.csv", "row 2 ", "C5", "another sha256")

    def test_the_last_row_changed_is_seen_by_kept(self):
        w = World(self)
        w.text()
        w.swap("runs.csv", "unit of demo-5", "unit of demo-X")
        self.broken(w, "kept.csv", "row 1 ", "C5", "another sha256")

    def test_a_cell_with_a_line_feed_counts_as_one_row(self):
        w = World(self)
        w.listed[1]["unit"] = "two\nlines"
        w.save()
        w.save_kept([1, 2, 3, 5])
        self.assertEqual(w.cells("Outcomes", "demo-2")[1], "two lines")

    def test_a_list_with_crlf(self):
        w = World(self)
        real = World.row
        with mock.patch.object(World, "row", staticmethod(lambda cells: real(cells).replace(b"\n", b"\r\n"))):
            w.save()
        w.text()

    def test_a_list_with_no_pair(self):
        w = World(self, results=[])
        text = w.text()
        self.assertIn("in 0 pairs", text)
        self.assertIn(INCONCLUSIVE, text)


class OutcomeTests(Case):
    def change(self, row, **cells):
        w = World(self)
        w.results[row].update(cells)
        w.save_results()
        return w

    def test_a_pair_with_no_outcome(self):
        w = World(self)
        del w.results[11]
        w.save_results()
        self.broken(w, "runs.csv", "row 5 ", "E2", "demo-5", "no outcome")

    def test_a_pair_with_one_arm_only(self):
        for row, name in ((0, "L"), (1, "H")):
            w = World(self)
            del w.results[row]
            w.save_results()
            self.broken(w, "row 1 ", "E2", "demo-1", "no row %s" % name)

    def test_an_outcome_with_no_pair_in_the_list(self):
        w = World(self)
        w.results.append(other("demo-9", "pair", "skipped", note="x"))
        w.save_results()
        self.broken(w, "results.csv", "row 13 (line 14)", "E2", "demo-9", "not in runs.csv")

    def test_a_second_row_of_an_arm(self):
        for row in (0, 1, 2, 11):
            w = World(self)
            w.results.append(dict(w.results[row]))
            w.save_results()
            self.broken(w, "results.csv", "row 13 ", "E2", "a second row")

    def test_a_row_pair_beside_other_rows(self):
        for row in (arm("demo-5", "L"), shared("demo-5")):
            w = World(self)
            w.results.append(row)
            w.save_results()
            self.broken(w, "row 5 ", "E2", "demo-5", "a row pair and other rows")

    def test_each_arm_has_its_results(self):
        for row, result in ((0, "skipped"), (1, "n/a"), (1, "Clean"), (2, "clean"), (11, "void"), (11, "n/a")):
            self.broken(self.change(row, result=result), "results.csv", "row %d " % (row + 1), "E2", "`result`")
        self.broken(self.change(2, arm="both"), "results.csv", "row 3 ", "E2", "`arm`")
        for result in ("clean", "did not converge", "void"):
            self.change(0, result=result).text()
        self.assertEqual(self.change(11, result="interrupted").cells("Outcomes", "demo-5")[4:6], ["interrupted"] * 2)

    def test_a_number_is_digits_with_one_point_or_unknown_or_na(self):
        for name in RESULTS[10:20]:
            for value in ("", "-1", "1.2.3", "1,5", "1e3", ".", " 1", "\u0663", "NaN"):
                self.broken(self.change(0, **{name: value}), "results.csv", "row 1 ", "E2", "`%s`" % name)
            for value in ("0", "12.50", "unknown", "n/a"):
                self.change(0, **{name: value}).text()
        self.assertEqual(set(evidence_table.NUMBERS), set(RESULTS[10:20]))

    def test_a_number_is_checked_in_each_kind_of_row(self):
        for row in (0, 1, 2, 11):           # L, H, shared, pair
            for name in RESULTS[10:20]:
                for value in ("", "-1", "about 3"):
                    with self.subTest(row=row, name=name, value=value):
                        self.broken(self.change(row, **{name: value}), "results.csv", "row %d " % (row + 1), "E2",
                                    "`%s`" % name)

    def test_the_names_of_an_arm_are_never_empty(self):
        for name in ("implementer_model", "reviewer_models", "kit_version", "protocol_version"):
            for row in (0, 1):
                for value in ("", " "):
                    self.broken(self.change(row, **{name: value}), "results.csv", "E2", "`%s` is empty" % name)
            self.change(2, **{name: ""}).text()

    def test_a_skipped_pair_needs_a_note(self):
        self.broken(self.change(11, note=" "), "results.csv", "row 12 ", "E2", "`note`")
        for result in ("skipped", "interrupted"):
            for note in ("", "n/a", "unknown", " n/a "):
                self.broken(self.change(11, result=result, note=note), "results.csv", "row 12 ", "E2", "`note`")
            for note in ("n/a for now", "unknown cause"):
                w = self.change(11, result=result, note=note)
                self.assertEqual(w.cells("Outcomes", "demo-5")[6], "pair note: " + note)


class KeptTests(Case):
    def register(self, w, *values, text=None):
        path = w.root / "register.md"
        path.write_text("# mine\n" + "".join("- 2026: evidence list: %d %s ok\n" % value for value in values)
                        if text is None else text, encoding="utf-8")
        return ("--register", str(path))

    def test_the_last_pair_removed_everywhere(self):
        w = World(self)
        w.save_kept([3, 5])
        good = self.register(w, (3, sha(w.ends[3])), (5, sha(w.ends[5])))
        w.text()
        self.assertEqual(w.run(*good)[0], 0)
        kept = (w.records / "kept.csv").read_bytes()
        w.listed.pop()
        w.results.pop()
        w.save()
        w.text()
        w.put("kept.csv", kept)
        self.broken(w, "kept.csv", "row 2 ", "C5", "over 5 rows, runs.csv has 4")
        w.save_kept([3, 4])
        self.assertEqual(w.run("--write")[0], 0)
        self.broken(w, "register.md", "row 3", "C5", "over 5 rows", more=good)

    def test_the_last_value_must_be_over_the_whole_list(self):
        w = World(self)
        for counts in ([4], [5, 4]):
            w.save_kept(counts)
            self.broken(w, "kept.csv", "row %d " % len(counts), "C5", "not over all 5")
        w.save_kept([5])
        self.broken(w, "register.md", "row 2", "C5", "not over all 5", more=self.register(w, (4, sha(w.ends[4]))))

    def test_no_value_is_a_broken_rule(self):
        w = World(self)
        self.broken(w, "register.md", "C5", "no value", more=self.register(w))
        w.save_kept([])
        self.broken(w, "kept.csv", "C5", "no value")

    def test_an_earlier_value_of_the_register_is_compared_too(self):
        w = World(self)
        more = self.register(w, (2, "0" * 64), (5, sha(w.ends[5])))
        self.broken(w, "register.md", "row 2", "C5", "another sha256", more=more)

    def test_a_register_value_in_another_form_is_not_skipped(self):
        w = World(self)
        whole = "evidence list: 5 %s\n" % sha(w.ends[5])
        for bad in ("evidence list: 2 " + "0" * 63, "evidence list: 2 %s0" % sha(w.ends[2]),
                    "evidence list:2 " + "0" * 64):
            more = self.register(w, text=bad + "\n" + whole)
            self.broken(w, "register.md", "row 1", "C5", "not `evidence list", more=more)

    def test_a_register_entry_that_cannot_be_parsed_is_a_broken_rule(self):
        w = World(self)
        value = sha(w.ends[2])
        whole = "evidence list: 5 %s" % sha(w.ends[5])
        for bad in ("evidence list: -1 " + value, "evidence list: +2 " + value, "evidence list: two " + value,
                    "evidence list: " + value, "evidence list: `2` " + value, "evidence list: 2, " + value,
                    "evidence list: 2.0 " + value, "evidence list: 2 " + value.upper(),
                    "evidence list:  2 " + value, "evidence list: 1234567890 " + value, "evidence list: 2",
                    "evidence list: count 2 abc", "evidence list: two abc",
                    "evidence list:", "evidence list: ", "the evidence list: see below", "2026: evidence list: none",
                    "form: `evidence list: <count> <sha256>`"):
            for text, row in ((bad + "\n" + whole, 1), (whole + "\n" + bad, 2), (whole + "; " + bad, 1),
                              (bad + "; " + whole, 1)):
                with self.subTest(text=text):
                    code, _, err = w.run("--write", *self.register(w, text=text + "\n"))
                    self.assertEqual(code, 1)
                    self.assertEqual(err, "%s: row %d: C5: not `evidence list: <count> <sha256>`\n"
                                     % (w.root / "register.md", row))
        self.broken(w, "register.md", "C5", "no value", more=self.register(w, text="evidence list: -1 %s\n" % value))
        text = "evidence list: 2 %s\nevidence list: -5 %s\n" % (value, sha(w.ends[5]))
        self.assertEqual(w.run("--write", *self.register(w, text=text))[2].count("C5"), 1)    # row 1 is not the last
        self.assertEqual(w.run("--write", *self.register(w, text="my evidence list (%s)\n" % whole))[0], 0)
        prose = "the evidence list has 5 rows"
        self.assertEqual(w.run("--write", *self.register(w, text=prose + "\n" + whole))[::2], (0, ""))
        for after in ("", "\r", ".", ", kept 2 times", "_", "|", "-x", " evidence", ": see the list"):
            self.assertEqual(w.run("--write", *self.register(w, text=whole + after + "\n"))[::2], (0, ""), after)

    def test_a_register_line_without_the_exact_words_is_free(self):
        w = World(self)
        w.text()
        value = sha(w.ends[2])
        whole = "evidence list: 5 %s" % sha(w.ends[5])
        for free in ("# Evidence list: values of 2026", "Evidence-list: 5 entries reviewed",
                     "evidence list : 2 " + value, "Evidence List: 2 " + value, "EVIDENCE LIST: 2 " + value,
                     "evidence  list: 2 " + value,
                     "evidence\tlist: 2 " + value, "evidence-list: 2 " + value, "evidence_list: 2 " + value,
                     "evidencelist: 2 " + value, "evidence list 2 " + value, "evidence list 2 " + value.upper(),
                     "evidence list : 2", "evidence list = 2 " + value, "evidence lists: 2 " + "0" * 64,
                     "list: 9 " + value, "2 " + value):
            for text in (free + "\n" + whole, whole + "\n" + free, whole + "; " + free, free + "; " + whole):
                with self.subTest(text=text):
                    self.assertEqual(w.run(*self.register(w, text=text + "\n"))[::2], (0, ""))
            with self.subTest(alone=free):                      # and it is no value of the list either
                self.assertEqual(w.run(*self.register(w, text=free + "\n"))[::2], (
                    1, "%s: C5: no value of the run list\n" % (w.root / "register.md")))

    def test_a_letter_or_digit_after_the_hash_is_a_broken_rule(self):
        w = World(self)
        whole = "evidence list: 5 %s" % sha(w.ends[5])
        for after in ("x", "Z", "g", "a", "A", "7", "\u00e9", "\u0663", "xyz ok"):
            with self.subTest(after=after):
                code, _, err = w.run("--write", *self.register(w, text=whole + after + "\n" + whole + "\n"))
                self.assertEqual((code, err), (1, "%s: row 1: C5: not `evidence list: <count> <sha256>`\n"
                                               % (w.root / "register.md")))

    def test_what_may_follow_the_hash_in_the_register(self):
        w = World(self)
        w.text()
        whole = "evidence list: 5 %s" % sha(w.ends[5])
        for after in ("", " ", "\t", ".", ",", ";", ":", ")", "|", "`"):
            for more in ("", "kept", " 2 times"):
                if after or not more:
                    with self.subTest(after=after + more):      # the only value: a refused one is no value
                        self.assertEqual(w.run(*self.register(w, text=whole + after + more + "\n"))[::2], (0, ""))
        for after in string.ascii_letters + string.digits:
            with self.subTest(after=after):
                code, _, err = w.run(*self.register(w, text=whole + after + "\n" + whole + "\n"))
                self.assertEqual((code, err), (1, "%s: row 1: C5: not `evidence list: <count> <sha256>`\n"
                                               % (w.root / "register.md")))

    def test_the_hash_of_kept_is_the_64_digits_and_nothing_else(self):
        w = World(self)
        good = sha(w.ends[5])
        longer = [good + after for after in (" ", "\t", ".", ",", ";", ":", ")", "|", "`", "\n", "\r\n", "x", "0")]
        for value in longer + [" " + good, "`%s`" % good, good[:-1], good.upper()]:
            with self.subTest(value=value):
                w.put("kept.csv", b"date,count,sha256\n" + w.row(["2026-02-01", "5", value]))
                self.broken(w, "kept.csv", "row 1 (line 2)", "E3", "`sha256`")

    def test_a_count_of_up_to_9_digits_is_a_count(self):
        w = World(self)
        good = sha(w.ends[5])
        counts = {first + later * more for more in range(1, 9) for first in "123456789" for later in string.digits
                  if first == "1" or later == "0"}              # each digit first, and each digit after the first
        for count in sorted(counts, key=int):
            with self.subTest(count=count):
                w.save_kept([5])
                more = self.register(w, text="evidence list: %s %s\nevidence list: 5 %s\n" % (count, good, good))
                self.assertEqual(w.run("--write", *more)[::2], (
                    1, "%s: row 1: C5: the value is over %s rows, runs.csv has 5\n" % (w.root / "register.md", count)))
                w.put("kept.csv", "date,count,sha256\n2026-02-01,%s,%s\n2026-02-01,5,%s\n" % (count, good, good))
                self.assertEqual(w.run("--write")[::2], (
                    1, "kept.csv: row 1 (line 2): C5: the value is over %s rows, runs.csv has 5\n" % count))

    def test_a_count_has_no_leading_zero(self):
        w = World(self)
        whole = "evidence list: 5 %s\n" % sha(w.ends[5])
        for count in ("05", "00", "000000005"):
            value = sha(w.ends[int(count)])
            with self.subTest(count=count):
                more = self.register(w, text="evidence list: %s %s\n%s" % (count, value, whole))
                code, _, err = w.run("--write", *more)
                self.assertEqual((code, err), (1, "%s: row 1: C5: not `evidence list: <count> <sha256>`\n"
                                               % (w.root / "register.md")))
                w.put("kept.csv", "date,count,sha256\n2026-02-01,%s,%s\n2026-02-01,5,%s\n" % (
                    count, value, sha(w.ends[5])))
                self.broken(w, "kept.csv", "row 1 ", "E3", "`count`")
                w.save_kept([5])
        w.save_kept([0, 5])                                     # a lone 0 is a count
        more = self.register(w, text="evidence list: 0 %s\n%s" % (sha(w.ends[0]), whole))
        self.assertEqual(w.run("--write", *more)[::2], (0, ""))

    def test_two_values_on_one_line_are_both_compared(self):
        w = World(self)
        text = "evidence list: 2 %s, evidence list: 5 %s\n" % ("0" * 64, sha(w.ends[5]))
        self.broken(w, "register.md", "row 1", "first 2 rows", "another sha256", more=self.register(w, text=text))

    def test_the_page_as_its_own_register_is_a_usage_error(self):
        for make in (None, os.symlink, os.link):
            for old in ("old", "tail"):         # the value inside the block, and outside of it
                w = World(self)
                w.text()
                path = w.page
                if make:                        # after the write: its rename would part a hard link
                    path = w.root / "register.md"
                    make(str(w.page), str(path))
                w.swap("page", KEPT if old == "old" else old, "evidence list: 5 %s" % sha(w.ends[5]))
                self.unusable(w, "usage error: --page and --register name the same file",
                              more=("--register", str(path)))
        w = World(self)
        more = self.register(w, (5, sha(w.ends[5])))
        w.swap("page", "tail", "evidence list: 5 %s\ntail" % sha(w.ends[5]))
        (w.root / "register.md").write_bytes(w.page.read_bytes())
        self.assertEqual(w.run("--write", *more)[0], 0)         # a copy is another file

    def test_a_record_as_the_page_is_a_usage_error(self):
        for name in ("runs.csv", "results.csv", "kept.csv"):
            for make in (None, os.symlink, os.link):
                w = World(self)
                w.page = w.records / name
                if make:
                    w.page = w.root / "other.md"
                    make(str(w.records / name), str(w.page))
                self.unusable(w, "usage error: --page and --records name the same file", name)
        w = World(self)
        w.results[1]["note"] = "a\n%s\nb\n%s\nc" % (BEGIN, END)      # a record that would pass as a page
        w.save_results()
        w.page = w.records / "results.csv"
        self.unusable(w, "usage error: --page and --records name the same file", "results.csv")

    def test_a_page_and_a_record_that_cannot_be_compared_are_exit_2(self):
        real = os.path.samefile
        for name in ("runs.csv", "results.csv", "kept.csv"):
            def samefile(one, two):
                if str(two).endswith(name):
                    raise OSError("no stat")
                return real(one, two)
            with mock.patch.object(evidence_table.os.path, "samefile", samefile):
                self.unusable(World(self), "page.md: not compared with", name, "no stat")

    def test_each_of_the_four_files_that_alone_cannot_be_compared_is_exit_2(self):
        real = os.path.samefile
        names = ["runs.csv", "results.csv", "kept.csv", "register.md"]
        for name in names:
            for error in (OSError("no stat"), ValueError("bad path")):
                with self.subTest(name=name, error=error):
                    w = World(self)
                    more = self.register(w, (5, sha(w.ends[5])))
                    w.run("--write", *more)
                    self.assertEqual(w.run(*more)[::2], (0, ""))        # nothing else is wrong
                    compared = []

                    def samefile(one, two):
                        if Path(two).name == name:
                            raise error
                        compared.append(Path(two).name)
                        return real(one, two)

                    with mock.patch.object(evidence_table.os.path, "samefile", samefile):
                        self.unusable(w, "page.md: not compared with", name, str(error), more=more)
                        self.assertEqual(compared, [other for other in names if other != name] * 2)
                        w.swap("results.csv", "did not converge", "lost")       # a broken rule does not win
                        self.unusable(w, "page.md: not compared with", name, str(error), more=more)
                        w.put("runs.csv", "no list\n")          # two reasons for exit 2: either may be named
                        self.unusable(w, more=more)
                        for extra in ((), ("--write",)):
                            err = w.run(*(tuple(more) + extra))[2]
                            self.assertTrue([line for line in err.split("\n") if "runs.csv" in line or all(
                                part in line for part in ("page.md: not compared with", name, str(error)))], err)

    def test_a_missing_page_is_named_once(self):
        w = World(self)
        w.page.unlink()
        code, _, err = w.run()
        self.assertEqual((code, len(err.splitlines())), (2, 1), err)

    def test_a_page_and_register_that_cannot_be_compared_are_exit_2(self):
        w = World(self)
        with mock.patch.object(evidence_table.os.path, "samefile", side_effect=OSError("no stat")):
            self.unusable(w, "page.md", "register.md", "no stat", more=self.register(w, (5, sha(w.ends[5]))))

    def test_a_note_with_the_words_of_the_register_does_not_matter(self):
        w = World(self)
        w.results[1]["note"] = "evidence list: 2 " + "0" * 64
        w.save_results()
        self.assertEqual(w.run("--write", *self.register(w, (5, sha(w.ends[5]))))[0], 0)

    def test_a_malformed_row_of_kept_hides_no_other_row(self):
        w = World(self)
        good = sha(w.ends[5])
        form = ["kept.csv: row 1 (line 2): E3: `count`", "kept.csv: row 1 (line 2): E3: `sha256`"]
        other_sha, short = "C5: the first %d rows of runs.csv have another sha256", "C5: the last value is over 4 rows"
        for rows, want in (
                (["x,abc", "5," + "0" * 64], form + ["kept.csv: row 2 (line 3): " + other_sha % 5]),
                (["x," + good, "4," + sha(w.ends[4])], form[:1] + ["kept.csv: row 2 (line 3): " + short]),
                (["2,abc", "6," + good], form[1:] + ["kept.csv: row 2 (line 3): C5: the value is over 6 rows"]),
                (["9,abc", "5," + good], form[1:] + ["kept.csv: row 1 (line 2): C5: the value is over 9 rows"]),
                (["4,abc"], form[1:] + ["kept.csv: row 1 (line 2): " + short]),
                (["2," + "0" * 64, "x," + good], ["kept.csv: row 2 (line 3): E3: `count`",
                                                 "kept.csv: row 1 (line 2): " + other_sha % 2])):
            with self.subTest(rows=rows):
                w.put("kept.csv", "date,count,sha256\n" + "".join("2026-02-01,%s\n" % row for row in rows))
                code, _, err = w.run("--write")
                self.assertEqual(code, 1)
                lines = err.splitlines()
                self.assertEqual(len(lines), len(want), err)
                for line, start in zip(lines, want):
                    self.assertTrue(line.startswith(start), (line, start))

    def test_the_form_of_kept(self):
        w = World(self)
        for old, new, name in ((",5,", ",five,", "`count`"), (sha(w.ends[5]), "abc", "`sha256`")):
            w.save_kept([5])
            w.swap("kept.csv", old, new)
            self.broken(w, "kept.csv", "row 1 ", "E3", name)

    def test_the_page_prints_the_rows_and_the_sentence(self):
        w = World(self)
        w.save_kept([2, 5])
        self.assertEqual(w.cells("Kept values of the run list", "2026-02-01 | 2"), ["2026-02-01", "2", sha(w.ends[2])])
        self.assertEqual(w.cells("Kept values of the run list", "2026-02-01 | 5"), ["2026-02-01", "5", sha(w.ends[5])])
        self.assertIn("\n%s\n" % KEPT, w.text())


class BlockTests(Case):
    def test_the_opening_sentence(self):
        w = World(self)
        w.results[6].update(implementer_model="model-old", kit_version="9.9.0", protocol_version="v3")
        w.results[2].update(implementer_model="model-of-shared", kit_version="0.0.0")
        w.save_results()
        line = next(line for line in w.text().split("\n") if line.startswith("Two implementer"))
        self.assertIn("in 5 pairs: 4 public and 1 private, listed from 2026-01-05 to 2026-01-09.", line)
        self.assertIn("Implementer of L: model-l, model-old. Implementer of H: model-h.", line)
        self.assertIn("Reviewers: reviewer-a, reviewer-b. Kit versions: 9.9.1, 9.9.0. Protocol versions: v4, v3.", line)

    def test_the_opening_sentence_names_the_values_of_both_arms(self):
        for column, start in (("reviewer_models", "Reviewers"), ("kit_version", "Kit versions"),
                              ("protocol_version", "Protocol versions")):
            w = World(self, [arm("a", "L", **{column: "value-1"}), arm("a", "H", **{column: "value-2"})])
            self.assertIn(" %s: value-1, value-2." % start, w.text())

    def test_the_tool_never_says_proves(self):
        self.assertNotIn("proves", World(self).text() + SOURCE.read_text(encoding="utf-8"))

    def test_the_parts_are_in_order(self):
        found = re.findall(r"^### (.*)$", World(self).text(), re.M)
        self.assertEqual(found, ["Outcomes", "Audit", "Cost in dollars", "Rounds and time", "Reading",
                                 "Kept values of the run list"])

    def test_outcomes(self):
        w = World(self)
        w.results.reverse()         # the page has the order of the list, not of the results
        w.save_results()
        part = w.text().split("### Outcomes")[1].split("###")[0]
        self.assertEqual(re.findall(r"^\| (demo-\d)", part, re.M), ["demo-%d" % n for n in range(1, 6)])
        self.assertEqual(w.cells("Outcomes", "demo-1"), ["demo-1", "unit of demo-1", "public", "2026-01-05", "clean",
                                                        "clean", "H note: merged; shared note: lead and audit"])
        self.assertEqual(w.cells("Outcomes", "demo-2")[2:6], ["private", "2026-01-06", "clean", "did not converge"])
        self.assertEqual(w.cells("Outcomes", "demo-3")[6], "L deviation: another model answered one run")
        self.assertEqual(w.cells("Outcomes", "demo-5")[4:], ["skipped", "skipped",
                                                            "pair note: the unit was dropped"])
        self.assertIn("Of the 3 pairs whose two results are `clean` or `did not converge`, also those left out for "
                      "another model: both arms clean 2, only L clean 1, only H clean 0, neither 0.", part)
        self.assertIn("Left out of the comparison (2 of 5 pairs):\n\n"
                      "- demo-3: L is void; H is void; L: another model answered one run\n"
                      "- demo-5: skipped: the unit was dropped\n", part)

    def test_the_outcomes_have_the_order_of_the_list_not_of_the_names(self):
        rows = [row for name in "cab" for row in (arm(name, "L"), arm(name, "H"))]
        part = World(self, rows, pairs="bca").text().split("### Outcomes")[1].split("###")[0]
        self.assertEqual(re.findall(r"^\| ([abc]) \|", part, re.M), ["b", "c", "a"])

    def test_only_h_and_neither_are_counted(self):
        rows = [arm("a", "L", "did not converge"), arm("a", "H"), arm("b", "L", "did not converge"),
                arm("b", "H", "did not converge"), arm("c", "L", "did not converge"), arm("c", "H")]
        self.assertIn("both arms clean 0, only L clean 0, only H clean 2, neither 1.", World(self, rows).text())

    def test_a_pair_left_out_for_another_model_is_still_counted(self):
        for low, high, want in (("clean", "clean", (2, 0, 0, 0)), ("clean", "did not converge", (1, 1, 0, 0)),
                                ("did not converge", "clean", (1, 0, 1, 0)),
                                ("did not converge", "did not converge", (1, 0, 0, 1))):
            for row in range(3):
                rows = [arm("a", "L", low), arm("a", "H", high), shared("a"), arm("b", "L"), arm("b", "H")]
                rows[row]["deviation"] = "another model in round 2"
                text = World(self, rows).text()
                self.assertIn("Of the 2 pairs whose two results", text)
                self.assertIn("both arms clean %d, only L clean %d, only H clean %d, neither %d." % want, text)
                self.assertIn("(1 of 2 pairs):\n\n- a: %s: another model in round 2\n" % rows[row]["arm"], text)
        for void in (0, 1):
            rows = [arm("a", "L"), arm("a", "H"), arm("b", "L"), arm("b", "H")]
            rows[void]["result"] = "void"
            self.assertIn("Of the 1 pairs whose two results", World(self, rows).text())

    def test_another_model_is_the_exact_start(self):
        for text in (" another model", "Another model", "not another model", "another  model"):
            for row in range(3):
                w = World(self)
                w.results[row]["deviation"] = text
                w.save_results()
                self.assertIn("(2 of 5 pairs)", w.text(), (text, row))

    def test_what_follows_another_model_is_free(self):
        for after in ("", ":", ": x", ", twice", ".", "-b", "s", " in round 2", "\nx"):
            for row, name in enumerate(("L", "H", "shared")):
                with self.subTest(after=after, name=name):
                    w = World(self)
                    w.results[row]["deviation"] = "another model" + after
                    w.save_results()
                    self.assertIn("(3 of 5 pairs):\n\n- demo-1: %s: another model%s\n" % (
                        name, after.replace("\n", " ")), w.text())

    def test_the_deviation_and_the_note_of_each_row_are_shown(self):
        w = World(self)
        for row, name in enumerate(("L", "H", "shared")):
            w.results[row].update(deviation="d-" + name, note="n-" + name)
        w.results[11]["deviation"] = "late"
        w.save_results()
        self.assertEqual(w.cells("Outcomes", "demo-1")[6], "L deviation: d-L; L note: n-L; H deviation: d-H; "
                                                           "H note: n-H; shared deviation: d-shared; "
                                                           "shared note: n-shared")
        self.assertEqual(w.cells("Outcomes", "demo-5")[6], "pair deviation: late; pair note: the unit was dropped")

    def test_a_deviation_or_note_that_says_nothing_is_not_shown(self):
        for empty in ("", "n/a", "unknown", " "):
            w = World(self)
            for row in (0, 1, 2):
                w.results[row].update(deviation=empty, note=empty)
            w.results[11]["deviation"] = empty
            w.save_results()
            self.assertEqual(w.cells("Outcomes", "demo-1")[6], "", repr(empty))
            self.assertEqual(w.cells("Outcomes", "demo-5")[6], "pair note: the unit was dropped", repr(empty))

    def test_one_void_arm_or_another_model_leaves_the_pair_out(self):
        for change in ({"result": "void"}, {"deviation": "another model in round 2"}):
            for row in (0, 1):
                w = World(self)
                w.results[row].update(change)
                w.save_results()
                text = w.text()
                self.assertRegex(text, r"\n- demo-1: %s" % "LH"[row])
                titles = [part.split("\n")[0] for part in text.split("\n### ") if "\n| demo-1 |" in part]
                self.assertEqual(titles, ["Outcomes"] + (["Audit"] if "deviation" in change else []))
                self.assertEqual(text.count("| demo-1 |"), len(titles))
        w = World(self)
        w.results[0]["deviation"] = "not another model"
        w.save_results()
        self.assertEqual(w.text().count("| demo-1 |"), 4)

    def test_audit(self):
        w = World(self)
        self.assertEqual(w.cells("Audit", "demo-1")[1:], ["1", "2", "3", "6", "0", "1", "1", "2"])
        self.assertEqual(w.cells("Audit", "all")[1:], ["1", "2", "5", "8", "0", "2", "1", "3"])
        self.assertNotIn("demo-2", w.text().split("### Audit")[1].split("###")[0])
        w.results[0]["audit_confirmed_nit"] = "unknown"
        w.save_results()
        self.assertEqual(w.cells("Audit", "demo-1")[1:5], ["1", "2", "unknown", "unknown"])
        self.assertEqual(w.cells("Audit", "all")[1:], ["1", "2", "unknown", "unknown", "0", "2", "1", "3"])

    def test_the_audit_holds_a_clean_pair_that_is_left_out(self):
        w = World(self)
        for row, name in ((0, "L"), (1, "H")):
            w.results = demo()
            w.results[row]["deviation"] = "another model in round 2"
            w.save_results()
            self.assertEqual(w.cells("Audit", "demo-1")[1:], ["1", "2", "3", "6", "0", "1", "1", "2"])
            self.assertEqual(w.cells("Audit", "all")[1:], ["1", "2", "5", "8", "0", "2", "1", "3"])
            text = w.text()
            self.assertIn("in the 2 pairs with both arms clean", text)
            self.assertIn("\n- demo-1: %s: another model" % name, text)
            self.assertIn("in total (L 2, H 1): no", text)       # the reading counts demo-4 alone

    def test_cost(self):
        w = World(self)
        self.assertEqual(w.cells("Cost in dollars", "demo-1")[1:],
                         ["1.10", "2.25", "3.35", "3.40", "1.75", "5.15", "-1.80", "unknown"])
        self.assertEqual(w.cells("Cost in dollars", "demo-4")[7:], ["0.00", "2.10"])
        self.assertIn("L cost less in 2 of 3 comparable pairs.", w.text())
        self.assertNotIn("demo-3", w.text().split("### Cost")[1].split("###")[0])

    def test_an_unknown_cost(self):
        for value in ("unknown", "n/a"):
            w = World(self)
            w.results[0]["impl_usd"] = value
            w.save_results()
            self.assertEqual(w.cells("Cost in dollars", "demo-1")[1:],
                             [value, "2.25", "unknown", "3.40", "1.75", "5.15", "unknown", "unknown"])
            self.assertIn("L cost less in 1 of 2 comparable pairs.", w.text())
            self.assertIn(INCONCLUSIVE + "\n\nWhy: demo-1 has an unknown cost.", w.text())

    def test_the_shared_figure(self):
        w = World(self)
        self.assertEqual(w.cells("Cost in dollars", "demo-2")[8], "3.30")
        w.results[5]["impl_usd"] = "1.2"
        w.save_results()
        self.assertEqual(w.cells("Cost in dollars", "demo-2")[8], "4.50")
        w.results[5].update(impl_usd="unknown")
        w.save_results()
        self.assertEqual(w.cells("Cost in dollars", "demo-2")[8], "unknown")
        del w.results[5]
        w.save_results()
        self.assertEqual(w.cells("Cost in dollars", "demo-2")[8], "none recorded")

    def test_dollars_are_decimal_with_two_places_and_records_stay_as_written(self):
        w = World(self, [arm("a", "L", usd=("0.1", "0.205")), arm("a", "H", usd=("0.3", "0.006")), shared("a", "0.5")])
        self.assertEqual(w.cells("Cost in dollars", "a")[1:],
                         ["0.1", "0.205", "0.31", "0.3", "0.006", "0.31", "0.00", "0.5"])
        w = World(self, [arm("a", "L", usd=("0.1", "0.2")), arm("a", "H", usd=("0.3", "0"))])
        self.assertIn("L cost less in 0 of 1 comparable pairs.", w.text())      # with floats 0.1 + 0.2 is not 0.3

    def test_dollars_are_exact_beyond_28_digits(self):
        near = "1." + "0" * 30
        w = World(self, [arm("a", "L", usd=(near + "1", "0")), arm("a", "H", usd=(near + "2", "0")), shared("a", "0")])
        text = w.text()
        self.assertIn("L cost less in 1 of 1 comparable pairs.", text)
        self.assertRegex(text, r"\n3\. .*: yes\n")
        self.assertIn(WORTH, text)
        for digits in (27, 40):
            much = "9" * digits
            w = World(self, [arm("a", "L", usd=("0.01", "0")), arm("a", "H", usd=(much, "0.01")), shared("a", much)])
            self.assertEqual(w.cells("Cost in dollars", "a")[3:8],
                             ["0.01", much, "0.01", much + ".01", "-" + much + ".00"])
            self.assertNotIn(SEPARATED, w.text())                # the gap is the shared figure, not less

    def test_audit_sums_are_exact_beyond_28_digits(self):
        much = "1" + "0" * 30
        w = World(self, [arm("a", "L", audit=(much, "1", "0")), arm("a", "H", audit=(much, "0", "0"))])
        self.assertEqual(w.cells("Audit", "all")[4::4], [much[:-1] + "1", much])
        self.assertRegex(w.text(), r"\n2\. .*: no\n")

    def test_rounds_and_time(self):
        w = World(self)
        self.assertEqual(w.cells("Rounds and time", "demo-1")[1:], ["3", "2", "5", "61", "2", "0", "4", "48"])
        part = w.text().split("### Rounds")[1].split("###")[0]
        self.assertEqual(re.findall(r"^\| (demo-\d)", part, re.M), ["demo-1", "demo-2", "demo-4"])

    def test_a_cell_never_breaks_a_row(self):
        w = World(self)
        w.results[1]["note"] = "a|b\nc\r\nd\re <!-- f"
        w.listed[0]["unit"] = "x|\ny"
        w.save()
        row = w.cells("Outcomes", "demo-1")
        self.assertEqual(len(row), 7, row)
        self.assertEqual(row[1], "x\\| y")
        self.assertTrue(row[6].startswith("H note: a\\|b c d e &lt;!-- f; "), row[6])
        w.results[11]["note"] = "p\n%s\n|q" % END
        w.save_results()
        w.text()
        self.assertEqual(w.run()[0], 0)
        self.assertIn("\n- demo-5: skipped: p &lt;!-- evidence:end --> \\|q\n", w.text())


    def test_a_backslash_before_a_pipe_ends_no_cell(self):
        for size in range(5):
            text = ("a" + "\\" * size + "|") * 2 + "b"
            w = World(self, [arm(text, "L", note=text), arm(text, "H", deviation=text), shared(text)])
            w.listed[0]["unit"] = text
            w.save()
            w.put("kept.csv", b"date,count,sha256\n" + w.row([text, "1", sha(w.ends[1])]))
            tables = re.findall(r"(?:^\|.*\n)+", w.text(), re.M)
            self.assertEqual(len(tables), 5)
            for part in tables:
                head, _, *rows = part.splitlines()
                for row in rows:
                    with self.subTest(row=row):
                        # for a reader where one backslash is enough, and for one that takes them in pairs
                        self.assertEqual(len(re.findall(r"(?<!\\)\|", row)), head.count("|"))
                        pieces = re.findall(r"\\.|[^\\]", row)
                        self.assertEqual(pieces.count("|"), head.count("|"))
                        if not row.startswith("| all |"):
                            first = "".join(pieces[2:pieces.index("|", 1) - 1])
                            self.assertEqual(re.sub(r"\\(.)", r"\1", first), text)


class ReadingTests(Case):
    def reading(self, *rows):
        return World(self, list(rows)).text().split("### Reading")[1].split("###")[0]

    def rules(self, text):
        return re.findall(r"^[123]\. .*: (yes|no|unknown)$", text, re.M)

    def pair(self, name, low=("1.00", "1.00"), high=("5.00", "5.00"), low_audit=("0", "0", "0"),
             high_audit=("0", "0", "0"), results=("clean", "clean"), lead="0.10"):
        return [arm(name, "L", results[0], low, low_audit), arm(name, "H", results[1], high, high_audit),
                shared(name, lead)]

    def test_all_yes_is_worth_it(self):
        text = self.reading(*self.pair("a") + self.pair("b", low_audit=("0", "1", "0"), high_audit=("1", "0", "0")))
        self.assertEqual(self.rules(text), ["yes"] * 3)
        self.assertIn(WORTH, text)
        self.assertNotIn(SEPARATED, text)
        self.assertNotIn("Why:", text)

    def test_rule_1_l_fails_where_h_is_clean(self):
        text = self.reading(*self.pair("a", high=("90", "5")) + self.pair("b", results=("did not converge", "clean")))
        self.assertEqual(self.rules(text), ["no", "yes", "yes"])
        self.assertIn(NOT_WORTH, text)
        text = self.reading(*self.pair("a") + self.pair("b", results=("clean", "did not converge")))
        self.assertEqual(self.rules(text), ["yes"] * 3)
        text = self.reading(*self.pair("b", results=("clean", "did not converge")))
        self.assertEqual(self.rules(text)[0], "unknown")

    def test_rule_2_more_defects(self):
        text = self.reading(*self.pair("a", low_audit=("0", "0", "2"), high_audit=("1", "0", "0")))
        self.assertEqual(self.rules(text), ["yes", "no", "yes"])
        self.assertIn(NOT_WORTH, text)

    def test_rule_2_compares_the_totals_not_each_pair(self):
        for low, high, want in ((("2", "0"), ("0", "3"), "yes"), (("2", "0"), ("0", "2"), "yes"),
                                (("0", "3"), ("2", "0"), "no")):
            text = self.reading(*[row for n, name in enumerate("ab") for row in self.pair(
                name, low_audit=("0", low[n], "0"), high_audit=("0", high[n], "0"))])
            self.assertEqual(self.rules(text), ["yes", want, "yes"])
            self.assertIn(WORTH if want == "yes" else NOT_WORTH, text)

    def test_rule_3_compares_the_sums_not_each_pair(self):
        for low, high, want in ((("6", "1"), ("5", "9"), "yes"), (("1", "9"), ("5", "2"), "no")):
            text = self.reading(*[row for n, name in enumerate("ab") for row in self.pair(
                name, low=(low[n], "0"), high=(high[n], "0"))])
            self.assertEqual(self.rules(text), ["yes", "yes", want])

    def test_rule_2_counts_only_pairs_with_both_clean(self):
        text = self.reading(*self.pair("a") + self.pair("b", low_audit=("9", "9", "9"),
                                                        results=("clean", "did not converge")))
        self.assertEqual(self.rules(text), ["yes"] * 3)

    def test_rule_3_needs_both_sums_lower(self):
        text = self.reading(*self.pair("a", low=("6", "6")) + self.pair("b", results=("clean", "did not converge")))
        self.assertEqual(self.rules(text), ["yes", "yes", "no"])        # lower over all, not where both are clean
        self.assertIn("(L 14.00, H 22.00)", text)
        self.assertIn("(L 12.00, H 10.00)", text)
        self.assertIn(NOT_WORTH, text)
        text = self.reading(*self.pair("a") + self.pair("b", low=("20", "0"), high=("1", "0"),
                                                        results=("did not converge",) * 2))
        self.assertEqual(self.rules(text)[2], "no")                     # lower where both are clean, not over all
        self.assertIn("(L 22.00, H 11.00)", text)                       # with no clean arm each counts its own
        text = self.reading(*self.pair("a", low=("5", "5"), lead="0"))
        self.assertEqual(self.rules(text)[2], "no")                     # the same sum is not lower

    def test_rule_3_the_arm_that_failed_counts_the_clean_one_too(self):
        text = self.reading(*self.pair("a") + self.pair("b", low=("1", "0"), high=("7", "2"),
                                                        results=("did not converge", "clean")))
        self.assertIn("(L 12.00, H 19.00)", text)

    def test_a_pair_that_is_left_out_changes_no_rule(self):
        text = self.reading(*self.pair("a") + self.pair("b", low=("unknown", "99"), lead="unknown",
                                                        results=("void", "clean")))
        self.assertEqual(self.rules(text), ["yes"] * 3)
        self.assertIn(WORTH, text)
        self.assertNotIn(SEPARATED, text)

    def test_inconclusive_on_an_unknown_cost(self):
        text = self.reading(*self.pair("a") + self.pair("b", high=("1", "unknown"),
                                                        results=("clean", "did not converge")))
        self.assertEqual(self.rules(text), ["yes", "yes", "unknown"])
        self.assertIn(INCONCLUSIVE, text)
        self.assertIn("Why: b has an unknown cost.", text)
        self.assertNotIn(SEPARATED, text)           # an unknown cost of an arm alone does not say it

    def test_inconclusive_on_a_missing_audit_figure(self):
        for value in ("unknown", "n/a"):
            for side in ("low_audit", "high_audit"):
                text = self.reading(*self.pair("a", **{side: ("0", value, "0")}))
                self.assertEqual(self.rules(text), ["yes", "unknown", "yes"])
                self.assertIn(INCONCLUSIVE, text)
                self.assertIn("Why: a lacks an audit figure.", text)

    def test_inconclusive_on_each_figure_of_each_arm_in_each_pair(self):
        for row in (0, 1, 3, 4):                # L and H of a, L and H of b
            for name, why in [(name, "has an unknown cost") for name in ("impl_usd", "review_usd")] + [
                    (name, "lacks an audit figure") for name in AUDIT]:
                with self.subTest(row=row, name=name):
                    rows = self.pair("a") + self.pair("b")
                    rows[row][name] = "unknown"
                    text = self.reading(*rows)
                    self.assertIn(INCONCLUSIVE, text)
                    self.assertIn("Why: %s %s." % ("ab"[row // 3], why), text)

    def test_one_shared_figure_that_is_unknown_or_missing_is_enough(self):
        for at in (2, 5):                       # shared of a, shared of b
            for lead in ("unknown", "n/a", None):
                rows = self.pair("a", lead="0") + self.pair("b", lead="0")
                self.assertNotIn(SEPARATED, self.reading(*rows))
                if lead is None:
                    del rows[at]
                else:
                    rows[at]["review_usd"] = lead
                self.assertIn(SEPARATED, self.reading(*rows), (at, lead))

    def test_inconclusive_with_no_pair_where_both_are_clean(self):
        text = self.reading(*self.pair("a", results=("clean", "did not converge")))
        self.assertEqual(self.rules(text), ["unknown"] * 3)
        self.assertIn(INCONCLUSIVE, text)
        self.assertIn("no pair of the comparison has both arms clean", text)

    def test_the_line_about_the_cost_of_the_lead(self):
        for lead, said in (("7.99", False), ("8.00", False), ("8.01", True), ("unknown", True), ("n/a", True)):
            text = self.reading(*self.pair("a", lead=lead))
            self.assertEqual(SEPARATED in text, said, lead)
            self.assertIn(WORTH, text)
        self.assertIn(SEPARATED, self.reading(*self.pair("a")[:2]))
        text = self.reading(*self.pair("a", low=("5", "5"), high=("1", "1"), lead="7"))       # L is the dear one
        self.assertNotIn(SEPARATED, text)
        text = self.reading(*self.pair("a", lead="5") + self.pair("b", low=("5", "5"), lead="5"))
        self.assertIn("differ by 8.00, and the shared figures sum to 10.00", text)
        text = self.reading(*self.pair("a", low=("1", "0"), high=("7", "2"), lead="5",
                                       results=("did not converge", "clean")))
        self.assertIn("differ by 1.00, and the shared figures sum to 5.00", text)      # the sums of rule 3


class UnusableTests(Case):
    def test_a_file_that_is_missing_or_a_folder(self):
        for name in ("runs.csv", "results.csv", "kept.csv"):
            w = World(self)
            (w.records / name).unlink()
            self.unusable(w, name)
            (w.records / name).mkdir()
            self.unusable(w, name)
        w = World(self)
        self.unusable(w, "no.md", more=("--register", str(w.root / "no.md")))
        self.unusable(w, "null byte", more=("--register", "a\0b"))
        w.page.unlink()
        self.assertEqual(w.run("--write")[0], 2)
        self.assertEqual(sorted(os.listdir(str(w.root))), ["records"])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs a FIFO")
    def test_a_fifo_does_not_hold_the_tool(self):
        w = World(self)
        os.mkfifo(str(w.root / "fifo"))
        command = [sys.executable, str(SOURCE), "--records", str(w.records), "--page", str(w.page), "--register",
                   str(w.root / "fifo")]
        try:
            done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20)
        except subprocess.TimeoutExpired:
            self.fail("the tool waits for a writer")
        self.assertEqual(done.returncode, 2)
        self.assertIn(b"not a regular file", done.stderr)

    def test_each_file_is_opened_with_no_wait_and_no_terminal(self):
        w = World(self)
        register = w.root / "register.md"
        register.write_text("evidence list: 5 %s\n" % sha(w.ends[5]), encoding="utf-8")
        seen, real = {}, os.open

        def opened(path, flags, *more, **named):
            seen[str(path)] = flags
            return real(path, flags, *more, **named)
        with mock.patch.object(evidence_table.os, "open", opened):
            w.run("--register", str(register))
        self.assertEqual(sorted(seen), sorted(map(str, [w.page, register] + [w.records / name for name in (
            "runs.csv", "results.csv", "kept.csv")])))
        for name in ("O_NOCTTY", "O_NONBLOCK"):
            flag = getattr(os, name, 0)
            self.assertEqual([path for path, flags in seen.items() if flags & flag != flag], [], name)

    def test_not_utf8(self):
        w = World(self)
        register = w.root / "register.md"
        register.write_bytes(b"\xff")
        self.unusable(w, "register.md", more=("--register", str(register)))
        for name in ("runs.csv", "results.csv", "kept.csv"):
            w = World(self)
            w.put(name, (w.records / name).read_bytes() + b"\xff")
            self.unusable(w, name, "UnicodeDecodeError")
        w.save()
        w.page.write_bytes(b"\xff\n" + w.page.read_bytes())
        self.unusable(w, "page.md")

    def test_not_such_a_csv(self):
        for name in ("runs.csv", "results.csv", "kept.csv"):
            w = World(self)
            good = (w.records / name).read_text(encoding="utf-8")
            head, rest = good.split("\n", 1)
            for bad in ("", rest, head + ",more\n", head.rsplit(",", 1)[0] + "\n", good + "a,b\n", good + "\n",
                        ',"'.join(good.rsplit(",", 1)), head + "," + head.split(",")[0] + "\n"):
                w.put(name, bad)
                self.unusable(w, name)

    def test_the_columns_are_exactly_those_of_the_records(self):
        for name, columns in (("runs.csv", RUNS), ("results.csv", RESULTS), ("kept.csv", ["date", "count", "sha256"])):
            w = World(self)
            w.text()                                             # the written-out columns are enough
            rows = list(csv.reader(io.StringIO((w.records / name).read_text(encoding="utf-8"), newline="")))
            self.assertEqual(rows[0], columns)
            for at in range(len(columns)):                       # and each of them is needed
                w.put(name, b"".join(w.row(row[:at] + row[at + 1:]) for row in rows))
                self.unusable(w, name, "the columns are not")
            w.put(name, b"".join(w.row(row + ["more"]) for row in rows))
            self.unusable(w, name, "the columns are not")

    def test_columns_in_another_order_are_exit_2(self):
        for name in ("runs.csv", "results.csv", "kept.csv"):
            w = World(self)
            w.text()
            rows = list(csv.reader(io.StringIO((w.records / name).read_text(encoding="utf-8"), newline="")))
            size = len(rows[0])
            orders = [list(reversed(range(size)))]
            for at in range(size - 1):
                orders.append(list(range(size)))
                orders[-1][at:at + 2] = [at + 1, at]
            for order in orders:
                w.put(name, b"".join(w.row([row[at] for at in order]) for row in rows))
                self.unusable(w, name, "line 1: the columns are not")

    def test_exit_2_wins_over_a_broken_rule(self):
        w = World(self)
        w.swap("runs.csv", "public", "secret")
        (w.records / "kept.csv").unlink()
        self.unusable(w, "kept.csv")

    def test_usage_errors(self):
        for argv in ([], ["--records", "x"], ["--page", "x"], ["--records", "x", "--page", "y", "--force"],
                     ["--rec", "x", "--page", "y"]):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(evidence_table.main(argv), 2)
            self.assertIn("usage error", err.getvalue())

    def test_an_error_nobody_expects_is_exit_2(self):
        w = World(self)
        with mock.patch.object(evidence_table, "make_block", side_effect=KeyError("x")):
            try:
                code, out, err = w.run()
            except KeyError:
                self.fail("the error left the tool")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("internal", err)


class CommandTests(unittest.TestCase):
    def child(self, *argv, closed=""):
        env = {name: value for name, value in os.environ.items() if not name.startswith("PYTHON")}
        command = [sys.executable, str(SOURCE)] + list(argv)
        if closed:
            command = ["sh", "-c", 'exec "$0" "$@" %s' % closed] + command
        done = subprocess.run(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertNotIn(b"Traceback", done.stdout + done.stderr)
        return done

    def test_the_tool_leaves_no_bytecode(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("evidence_table.py", "kit_version_check.py"):
                (Path(tmp) / name).write_bytes((ROOT / "tools" / name).read_bytes())
            env = {name: value for name, value in os.environ.items() if not name.startswith("PYTHON")}
            env["PYTHONPYCACHEPREFIX"] = str(Path(tmp) / "cache")       # some builds keep it far from the source
            done = subprocess.run([sys.executable, str(Path(tmp) / "evidence_table.py"), "--help"], env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual([str(path) for path in Path(tmp).rglob("kit_version_check*.pyc")], [])

    def test_help_is_under_40_lines(self):
        with mock.patch.dict(os.environ, {"COLUMNS": "30"}):
            done = self.child("--help")
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.assertIn(b"--register", done.stdout)
        self.assertLess(len(done.stdout.splitlines()), 40)

    @unittest.skipUnless(os.name == "posix", "closing a stream needs a POSIX shell")
    def test_a_line_that_cannot_be_written_is_exit_2(self):
        w = World(self)
        argv = ("--records", str(w.records), "--page", str(w.page))
        self.assertEqual(self.child(*argv).returncode, 1)
        self.assertEqual(self.child(*argv, closed="2>&-").returncode, 2)
        self.assertEqual(self.child(*argv[:3], str(w.root / "no.md"), closed="2>&-").returncode, 2)
        self.assertEqual(self.child(closed="2>&-").returncode, 2)
        w.text()
        self.assertEqual(self.child(*argv).returncode, 0)
        self.assertEqual(self.child(*argv, closed=">&-").returncode, 2)
        self.assertEqual(self.child("--help", closed=">&-").returncode, 2)
        reader, writer = os.pipe()
        os.close(reader)                    # a pipe that nobody reads: the second flush at shutdown fails too
        try:
            done = subprocess.run([sys.executable, str(SOURCE)] + list(argv), stdout=writer, stderr=subprocess.PIPE)
        finally:
            os.close(writer)
        self.assertEqual(done.returncode, 2)

    def test_the_source_has_no_error_hiding_call(self):
        text = SOURCE.read_text(encoding="utf-8")
        for word in ("exists", "is_dir", "is_file", "isdir", "isfile", "suppress", "errors="):
            self.assertNotIn(word, text)
        self.assertIsNone(re.search(r"except[^\n]*:\s*\n\s*(pass|continue)\b", text))

    def test_the_parts_page_names_the_tool(self):
        rows = [line.split("|") for line in (ROOT / "docs" / "parts.md").read_text(encoding="utf-8").splitlines()
                if "tools/evidence_table.py" in line]
        self.assertEqual([(len(row), row[3].strip()) for row in rows], [(6, "`tools/evidence_table.py`")])


if __name__ == "__main__":
    unittest.main()
