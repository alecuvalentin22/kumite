import contextlib
import csv
import hashlib
import io
import os
import re
import stat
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
RUNS = evidence_table.COLUMNS["runs.csv"].split(",")
RESULTS = evidence_table.COLUMNS["results.csv"].split(",")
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
    cells.update(zip(evidence_table.AUDIT, audit))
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
        head, tail = "\ufeffa\r\nb \u2028 c\x0c\n`%s`\n" % BEGIN, "\r\n\r\nz\x85\t \n\n"
        w.page.write_bytes((head + BEGIN + "\nold\n" + END + tail).encode("utf-8"))
        text = w.run("--write")
        self.assertEqual(text[0], 0, text)
        data = w.page.read_bytes().decode("utf-8")
        self.assertTrue(data.startswith(head + BEGIN + "\n\nTwo implementer models"))
        self.assertTrue(data.endswith("\n" + END + tail))
        self.assertEqual(w.run()[0], 0)

    def test_a_page_with_crlf_keeps_it_in_the_block(self):
        w = World(self)
        w.page.write_bytes(("a\r\n%s\r\n%s\r\n" % (BEGIN, END)).encode("utf-8"))
        self.assertEqual(w.run("--write")[0], 0)
        self.assertNotRegex(w.page.read_bytes().decode("utf-8"), r"(?<!\r)\n")
        self.assertEqual(w.run()[0], 0)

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
            self.assertEqual(w.run("--write")[0], 2, name)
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

    def test_the_same_time_twice_is_allowed(self):
        w = World(self)
        w.listed[1]["listed"] = w.listed[0]["listed"]
        w.save()
        w.text()

    def test_a_pair_listed_twice_is_a_broken_rule(self):
        w = World(self)
        w.listed.append(dict(w.listed[4], listed="2026-01-20 09:10"))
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
        for name in evidence_table.NUMBERS:
            for value in ("", "-1", "1.2.3", "1,5", "1e3", ".", " 1", "\u0663", "NaN"):
                self.broken(self.change(0, **{name: value}), "results.csv", "row 1 ", "E2", "`%s`" % name)
            for value in ("0", "12.50", "unknown", "n/a"):
                self.change(0, **{name: value}).text()
        self.assertEqual(set(evidence_table.NUMBERS), set(RESULTS[10:20]))

    def test_the_names_of_an_arm_are_never_empty(self):
        for name in ("implementer_model", "reviewer_models", "kit_version", "protocol_version"):
            for row in (0, 1):
                for value in ("", " "):
                    self.broken(self.change(row, **{name: value}), "results.csv", "E2", "`%s` is empty" % name)
            self.change(2, **{name: ""}).text()

    def test_a_skipped_pair_needs_a_note(self):
        self.broken(self.change(11, note=" "), "results.csv", "row 12 ", "E2", "`note`")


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
        self.assertEqual(w.run("--write", *self.register(w, text="the evidence list: see below\n" + whole))[0], 0)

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
        self.assertEqual(w.cells("Outcomes", "demo-5")[4:], ["skipped", "skipped", "note: the unit was dropped"])
        self.assertIn("Of the 3 pairs in the comparison: both arms clean 2, only L clean 1, only H clean 0, neither 0.",
                      part)
        self.assertIn("Left out of the comparison (2 of 5 pairs):\n\n"
                      "- demo-3: L is void; H is void; L: another model answered one run\n"
                      "- demo-5: skipped: the unit was dropped\n", part)

    def test_only_h_and_neither_are_counted(self):
        rows = [arm("a", "L", "did not converge"), arm("a", "H"), arm("b", "L", "did not converge"),
                arm("b", "H", "did not converge"), arm("c", "L", "did not converge"), arm("c", "H")]
        self.assertIn("both arms clean 0, only L clean 0, only H clean 2, neither 1.", World(self, rows).text())

    def test_one_void_arm_or_another_model_leaves_the_pair_out(self):
        for change in ({"result": "void"}, {"deviation": "another model in round 2"}):
            for row in (0, 1):
                w = World(self)
                w.results[row].update(change)
                w.save_results()
                text = w.text()
                self.assertRegex(text, r"\n- demo-1: %s" % "LH"[row])
                self.assertEqual(text.count("| demo-1 |"), 1)        # in the outcomes only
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

    def test_inconclusive_on_a_missing_audit_figure(self):
        for value in ("unknown", "n/a"):
            for side in ("low_audit", "high_audit"):
                text = self.reading(*self.pair("a", **{side: ("0", value, "0")}))
                self.assertEqual(self.rules(text), ["yes", "unknown", "yes"])
                self.assertIn(INCONCLUSIVE, text)
                self.assertIn("Why: a lacks an audit figure.", text)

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

    def test_the_columns_go_by_name(self):
        w = World(self)
        text = w.text()
        rows = [dict(row) for row in w.results]
        order = list(reversed(RESULTS))
        w.put("results.csv", b"".join([w.row(order)] + [w.row([row[name] for name in order]) for row in rows]))
        self.assertEqual(w.run()[0], 0)
        self.assertEqual(w.text(), text)

    def test_exit_2_wins_over_a_broken_rule(self):
        w = World(self)
        w.swap("runs.csv", "public", "secret")
        (w.records / "kept.csv").unlink()
        self.unusable(w, "kept.csv")

    def test_usage_errors(self):
        for argv in ([], ["--records", "x"], ["--page", "x"], ["--records", "x", "--page", "y", "--force"]):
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
        w.text()
        self.assertEqual(self.child(*argv).returncode, 0)
        self.assertEqual(self.child(*argv, closed=">&-").returncode, 2)
        self.assertEqual(self.child("--help", closed=">&-").returncode, 2)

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
