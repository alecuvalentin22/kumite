import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import errno
import io
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import cost_table  # noqa: E402

CHARTER_HEAD = "# Charter: t\n\n## Limits\n\n"


def rec(unit="U1", kind="implement", role="implementer", model="A", tokens="10", usd="1.00", run="r1",
        asked=None, ack=None):
    line = "unit=%s kind=%s role=%s model=%s tokens=%s usd=%s run=%s" % (unit, kind, role, model, tokens, usd, run)
    return line + "".join(" %s=%s" % pair for pair in (("asked", asked), ("ack", ack)) if pair[1] is not None)


def charter(**caps):
    """A charter text; caps maps the six labels (underscored) to values."""
    names = {"unit_tokens": "Token cap per unit", "unit_usd": "Dollar cap per unit",
             "total_tokens": "Total token cap", "total_usd": "Total dollar cap",
             "expect_tokens": "Expected run tokens", "expect_usd": "Expected run dollars"}
    lines = ["- %s: %s" % (label, caps.get(key, "none")) for key, label in names.items()]
    for unit, value in caps.get("overrides", {}).items():
        lines.append("- Token cap for %s: %s" % (unit, value))
    return CHARTER_HEAD + "\n".join(lines) + "\n"


class Focus:
    """A temporary focus folder."""

    def __init__(self, test, charter_text=None, records=()):
        self.tmp = tempfile.TemporaryDirectory()
        test.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        if charter_text is not None:
            (self.root / "charter.md").write_text(charter_text, encoding="utf-8")
        if records:
            self.write("feature.cost", records)

    def write(self, name, records):
        d = self.root / "cost"
        d.mkdir(exist_ok=True)
        (d / name).write_text("\n".join(records) + "\n", encoding="utf-8")


def call(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cost_table.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def table(test, records):
    f = Focus(test, None, records)
    code, out, err = call("--focus", str(f.root))
    test.assertEqual(code, 0, err)
    return out


def head(test, charter_text, records, unit, kind="implement", runs=None):
    f = Focus(test, charter_text, records)
    argv = ["--headroom", "--focus", str(f.root), "--unit", unit, "--kind", kind]
    if runs:
        argv += ["--runs", str(runs)]
    return call(*argv)


class TableTests(unittest.TestCase):
    def test_t1_sums_per_role_and_model_are_exact(self):
        out = table(self, [
            rec(model="A", tokens="100", usd="0.10", run="r1"),
            rec(model="A", tokens="50", usd="0.20", run="r2"),
            rec(role="reviewer", model="B", tokens="7", usd="0.30", run="r3"),
        ])
        self.assertIn("| implementer | A | 150 | 0 | 0.30 | 0 |", out)
        self.assertIn("| reviewer | B | 7 | 0 | 0.30 | 0 |", out)
        self.assertIn("Total: tokens=157; no tokens figure: none; usd=0.60; no usd figure: none", out)

    def test_t1_split_run_goes_to_each_model_row(self):
        out = table(self, [rec(model="A+B", tokens="30+70", usd="0.5+1.5", run="r1")])
        self.assertIn("| implementer | A | 30 | 0 | 0.5 | 0 |", out)
        self.assertIn("| implementer | B | 70 | 0 | 1.5 | 0 |", out)
        self.assertIn("tokens=100;", out)
        self.assertIn("usd=2.0;", out)

    def test_t1_dollars_use_decimal_not_float(self):
        out = table(self, [rec(usd="0.1", run="r1"), rec(usd="0.2", run="r2")])
        self.assertIn("usd=0.3;", out)

    def test_t1_dollar_sums_are_exact_beyond_28_digits(self):
        tiny = "0.0000000000000000000000000001"
        out = table(self, [rec(usd="1", run="r1"), rec(usd=tiny, run="r2")])
        self.assertIn("usd=1.0000000000000000000000000001;", out)
        code, out, _ = head(self, charter(total_usd="1", expect_usd=tiny), [rec(usd="1")], "-", kind="fix")
        self.assertEqual(code, 3, out)

    def test_t1_unsplit_figure_for_several_models_goes_to_joined_row(self):
        out = table(self, [rec(model="A+B", tokens="100", run="r1")])
        self.assertIn("| implementer | A+B | 100 | 0 |", out)

    def test_t1_shared_run_counts_once(self):
        out = table(self, [rec(unit="U1+U2", tokens="40", run="r1")])
        self.assertIn("Total: tokens=40;", out)

    def test_t2_unknown_and_pending_are_never_zero(self):
        out = table(self, [
            rec(tokens="100", usd="1.00", run="r1"),
            rec(tokens="unknown", usd="unknown", run="r2"),
            rec(tokens="pending:50", usd="pending:unknown", run="r3", asked="A"),
        ])
        self.assertIn("| implementer | A | 100 | 2 | 1.00 | 2 |", out)
        self.assertIn("tokens=100; no tokens figure: r2 (unknown), r3 (pending)", out)
        self.assertIn("usd=1.00; no usd figure: r2 (unknown), r3 (pending)", out)

    def test_t2_cell_with_no_known_figure_prints_unknown(self):
        out = table(self, [rec(role="reviewer", model="B", tokens="unknown", usd="unknown", run="r1")])
        self.assertIn("| reviewer | B | unknown | 1 | unknown | 1 |", out)
        self.assertIn("Total: tokens=unknown; no tokens figure: r1 (unknown); usd=unknown;", out)

    def test_t2_tokens_create_no_dollars(self):
        out = table(self, [rec(tokens="999", usd="unknown", run="r1")])
        self.assertIn("usd=unknown;", out)
        self.assertNotIn("usd=0", out)

    def test_total_line_keeps_a_real_zero_dollar_figure(self):
        # v5 must: a sum of known figures prints as it is, 0 included.
        out = table(self, [rec(tokens="5", usd="0.00", run="r1")])
        self.assertIn("usd=0.00; no usd figure: none", out)

    def test_total_line_with_no_records_prints_no_zero(self):
        f = Focus(self, None)
        code, out, _ = call("--focus", str(f.root))
        self.assertEqual(code, 0)
        self.assertIn("Total: tokens=unknown (no records); no tokens figure: none; usd=unknown (no records); no usd figure: none", out)

    def test_table_reads_files_and_folders(self):
        f = Focus(self, None, [rec(tokens="1", run="r1")])
        code, out, _ = call(str(f.root / "cost"))
        self.assertEqual(code, 0)
        self.assertIn("tokens=1;", out)
        code, out, _ = call(str(f.root / "cost" / "feature.cost"))
        self.assertIn("tokens=1;", out)

    def test_lead_record_is_listed_under_its_role(self):
        out = table(self, [rec(unit="-", kind="other", role="lead", model="unknown", tokens="unknown", usd="unknown", run="lead1")])
        self.assertIn("| lead | unknown | unknown | 1 |", out)


class BadRecordTests(unittest.TestCase):
    def bad(self, line, other=None):
        f = Focus(self, None, [other, line] if other else [line])
        code, out, err = call("--focus", str(f.root))
        self.assertEqual(code, 1, line)
        self.assertEqual(out, "", line)
        self.assertRegex(err, r"feature\.cost:\d+")
        return err

    def test_t3_each_defect_names_file_and_line_and_prints_nothing(self):
        good = rec(run="r0")
        cases = [
            "unit=U1 kind=implement role=r model=A tokens=1 usd=1 ",                     # missing run
            rec() + " extra=1",                                                           # extra field
            rec() + " tokens=2",                                                          # repeated field
            rec(kind="build"),                                                            # bad kind
            rec(run="r0"),                                                                # repeated run id
            rec(tokens="-5"),                                                             # negative
            rec(usd="abc"),                                                               # non-numeric
            rec(tokens="1.5"),                                                            # tokens not whole
            rec(tokens="pending:1.5", asked="A"),                                                    # estimate not whole
            rec(model="A", tokens="1+2"),                                                 # parts vs models
            rec(model="unknown", tokens="1+2"),                                           # parts, no models
            rec(usd="1e3"),
            "not a record",
        ]
        for line in cases:
            with self.subTest(line=line):
                self.bad(line, other=good)

    def test_t3_line_number_is_the_bad_line(self):
        err = self.bad(rec(kind="build"), other=rec(run="r0"))
        self.assertIn("feature.cost:2", err)

    def test_blank_and_comment_lines_are_skipped(self):
        f = Focus(self, None, ["", "# note", rec(run="r1")])
        code, _, _ = call("--focus", str(f.root))
        self.assertEqual(code, 0)

    def test_pending_estimate_may_have_a_decimal_point_for_dollars(self):
        f = Focus(self, None, [rec(usd="pending:1.25", run="r1", asked="A")])
        self.assertEqual(call("--focus", str(f.root))[0], 0)


class HeadroomTests(unittest.TestCase):
    def test_t4_ok_short_and_unknown(self):
        c = charter(unit_tokens="100", expect_tokens="30")
        code, out, _ = head(self, c, [rec(tokens="40")], "U1")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("headroom ok"), out)
        code, out, _ = head(self, c, [rec(tokens="80")], "U1")
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("headroom short"), out)

    def test_t4_unknown_run_makes_unknown_and_exit_zero(self):
        c = charter(unit_tokens="100", expect_tokens="30")
        code, out, _ = head(self, c, [rec(tokens="40", run="r1"), rec(tokens="unknown", run="r2")], "U1", kind="fix")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("headroom unknown"), out)
        self.assertIn("held 40 + expected 30", out)
        self.assertIn("r2", out)

    def test_t4_short_with_unknown_runs_when_known_figures_do_not_fit(self):
        c = charter(unit_tokens="100", expect_tokens="30")
        code, out, _ = head(self, c, [rec(tokens="80", run="r1"), rec(tokens="unknown", run="r2")], "U1")
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("headroom short"), out)

    def test_t4_expected_from_largest_finished_run_of_that_kind(self):
        c = charter(unit_tokens="100", expect_tokens="5")
        records = [rec(tokens="20", run="r1"), rec(tokens="60", run="r2"), rec(kind="fix", tokens="90", run="r3"),
                   rec(tokens="pending:99", run="r4", asked="A")]
        code, out, _ = head(self, c, [r for r in records if "r4" not in r], "U1")
        self.assertIn("expect per run: tokens=60", out)
        code, out, _ = head(self, c, records, "U1")
        self.assertIn("expect per run: tokens=60", out)

    def test_t4_expected_from_default_and_unknown(self):
        code, out, _ = head(self, charter(unit_tokens="100", expect_tokens="25"), [], "U1")
        self.assertIn("tokens=25 usd=unknown", out)
        code, out, _ = head(self, charter(unit_tokens="100"), [rec(tokens="10")], "U1", kind="fix")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("headroom unknown"), out)
        self.assertIn("tokens=unknown", out)

    def test_t4_unknown_expectation_is_short_when_held_reaches_cap(self):
        code, out, _ = head(self, charter(unit_tokens="100"), [rec(tokens="100")], "U1", kind="fix")
        self.assertEqual(code, 3)

    def test_t4_runs_multiplies_expected(self):
        c = charter(unit_tokens="100", expect_tokens="30")
        self.assertEqual(head(self, c, [], "U1", runs=3)[0], 0)
        self.assertEqual(head(self, c, [], "U1", runs=4)[0], 3)

    def test_t4_each_cap_alone_can_be_short(self):
        base = dict(expect_tokens="30", expect_usd="3")
        cases = [
            dict(unit_tokens="50"), dict(total_tokens="50"),
            dict(unit_usd="5"), dict(total_usd="5"),
        ]
        for caps in cases:
            with self.subTest(caps=caps):
                code, out, _ = head(self, charter(**base, **caps), [rec(tokens="40", usd="4")], "U1")
                self.assertEqual(code, 3, out)
                self.assertTrue(out.startswith("headroom short"))

    def test_t4_total_dollar_cap_with_a_run_without_dollars(self):
        c = charter(total_usd="10", expect_usd="3")
        records = [rec(usd="4", run="r1"), rec(usd="unknown", run="r2")]
        code, out, _ = head(self, c, records, "-", kind="fix")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("headroom unknown"), out)
        self.assertIn("total usd unknown: held 4 + expected 3", out)
        self.assertIn("1 run(s) not counted (r2)", out)
        records[0] = rec(usd="8", run="r1")
        code, out, _ = head(self, c, records, "-", kind="fix")
        self.assertEqual(code, 3)
        self.assertTrue(out.startswith("headroom short"), out)
        self.assertIn("total usd short: held 8 + expected 3", out)

    def test_t4_per_unit_line_and_other_units_are_not_charged(self):
        c = charter(unit_tokens="100", expect_tokens="30")
        records = [rec(unit="U1", tokens="90", run="r1"), rec(unit="U2", tokens="10", run="r2")]
        self.assertEqual(head(self, c, records, "U1")[0], 3)
        self.assertEqual(head(self, c, records, "U2")[0], 0)

    def test_t4_override_cap_for_one_unit_wins(self):
        c = charter(unit_tokens="100", expect_tokens="30", overrides={"U1": "200"})
        records = [rec(unit="U1", tokens="90", run="r1"), rec(unit="U2", tokens="90", run="r2")]
        self.assertEqual(head(self, c, records, "U1")[0], 0)
        self.assertEqual(head(self, c, records, "U2")[0], 3)

    def test_t4_cut_unit_has_its_own_cap_and_the_total_counts_both(self):
        records = [rec(unit="P", tokens="60", run="r1"), rec(unit="P-a", tokens="20", run="r2")]
        c = charter(unit_tokens="100", total_tokens="100", expect_tokens="30")
        # the cut unit "P-a" is not charged the parent's records ...
        code, out, _ = head(self, charter(unit_tokens="100", expect_tokens="30"), records, "P-a", kind="fix")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("headroom ok"), out)
        self.assertIn("unit P-a tokens ok: held 20 + expected 30", out)
        # ... while the total counts the parent's and the child's records.
        code, out, _ = head(self, c, records, "P-a", kind="fix")
        self.assertEqual(code, 3)
        self.assertIn("total tokens short: held 80 + expected 30", out)

    def test_t4_lead_record_counts_for_the_expected_size_of_other(self):
        lead = rec(unit="-", kind="other", role="lead", model="unknown", tokens="unknown", usd="6", run="lead1")
        code, out, _ = head(self, charter(total_usd="10", expect_usd="2"), [lead], "-", kind="other")
        self.assertEqual(code, 3, out)
        self.assertIn("expect per run: tokens=unknown usd=6", out)

    def test_t4_pending_run_is_held(self):
        c = charter(total_tokens="100", expect_tokens="70")
        code, out, _ = head(self, c, [rec(tokens="pending:70", run="r1", asked="A")], "-")
        self.assertEqual(code, 3)
        self.assertEqual(head(self, c, [], "-")[0], 0)

    def test_t4_pending_estimate_stays_when_another_run_ends(self):
        c = charter(total_tokens="140", expect_tokens="70")
        records = [rec(tokens="pending:70", run="r1", asked="A"), rec(kind="review", tokens="10", run="r2")]
        code, out, _ = head(self, c, records, "-", kind="fix")
        self.assertEqual(code, 3, out)

    def test_t4_shared_run_charged_to_both_units_and_once_in_total(self):
        c = charter(unit_tokens="100", total_tokens="100", expect_tokens="20")
        records = [rec(unit="U1+U2", tokens="60", run="r1")]
        self.assertEqual(head(self, c, records, "U1", kind="fix")[0], 0)
        self.assertEqual(head(self, c, records, "U2", kind="fix")[0], 0)
        code, out, _ = head(self, c, records, "U1+U2", kind="fix")
        self.assertEqual(code, 0, out)
        self.assertIn("unit U1 tokens ok: held 60 + expected 20", out)
        self.assertIn("unit U2 tokens ok: held 60 + expected 20", out)
        self.assertIn("total tokens ok: held 60 +", out)

    def test_t4_missing_cost_folder_is_no_records(self):
        f = Focus(self, charter(unit_tokens="100", expect_tokens="30"))
        code, out, _ = call("--headroom", "--focus", str(f.root), "--unit", "U1", "--kind", "fix")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("headroom ok"), out)

    def test_no_records_is_no_zero_in_headroom(self):
        f = Focus(self, charter(unit_tokens="100", expect_tokens="30"))
        argv = ("--headroom", "--focus", str(f.root), "--unit", "U1", "--kind", "fix")
        self.assertIn("unit U1 tokens ok: held unknown (no records) + expected 30, cap 100", call(*argv)[1])
        f.write("a.cost", [rec(tokens="0")])
        self.assertIn("held 0 + expected 30", call(*argv)[1])

    def test_no_records_is_unknown_with_no_folder_an_empty_folder_and_an_empty_file(self):
        none, empty, comment = Focus(self), Focus(self), Focus(self)
        (empty.root / "cost").mkdir()
        comment.write("a.cost", ["# no record yet"])
        for f in (none, empty, comment):
            with self.subTest(root=f.root):
                code, out, err = call("--focus", str(f.root))
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(out.count("unknown (no records)"), 2)
                self.assertNotRegex(out, "(tokens|usd)=0")
                self.assertEqual(call("--short", "--focus", str(f.root)), (
                    0, "", "cost_table: no cost record in %s, so no cost line\n" % (f.root / "cost")))

    def test_a_cost_folder_that_cannot_be_read_is_exit_two_and_never_no_records(self):
        f = Focus(self, None, [rec()])
        (f.root / "cost").chmod(0)
        try:
            done = [call(*argv, "--focus", str(f.root))[:2] for argv in ((), ("--short",))]
        finally:
            (f.root / "cost").chmod(0o700)
        self.assertEqual(done, [(2, ""), (2, "")])

    def test_t4_exit_two_cases(self):
        f = Focus(self, charter(unit_tokens="100"))
        base = ["--headroom", "--focus", str(f.root), "--unit", "U1", "--kind", "fix"]
        cases = [
            base + ["--runs", "0"],
            base + ["extra-file"],
            ["--headroom", "--focus", str(f.root), "--unit", "U1"],
            ["--headroom", "--focus", str(f.root / "nope"), "--unit", "U1", "--kind", "fix"],
            ["--headroom", "--focus", str(f.root), "--unit", "U1", "--kind", "build"],
            ["--focus", str(f.root / "nope")],
            [str(f.root / "missing.cost")],
            [],
        ]
        for argv in cases:
            with self.subTest(argv=argv):
                code, out, _ = call(*argv)
                self.assertEqual((code, out), (2, ""))

    def test_t4_missing_charter_and_bad_charter_values_exit_two(self):
        f = Focus(self, None, [rec()])
        (f.root / "units.md").write_text("# Units\n", encoding="utf-8")
        self.assertEqual(call("--headroom", "--focus", str(f.root), "--unit", "U1", "--kind", "fix")[0], 2)
        for bad in ("0", "-3", "abc", "1.5", "<typo", "<>", "<typo><oops>"):
            with self.subTest(value=bad):
                code, out, _ = head(self, charter(unit_tokens=bad), [], "U1")
                self.assertEqual((code, out), (2, ""))
        code, out, _ = head(self, charter(total_usd="0"), [], "U1")
        self.assertEqual(code, 2)
        self.assertEqual(head(self, charter(total_usd="2.5"), [], "U1", kind="fix")[0], 0)

    def test_headroom_bad_record_exits_one_and_prints_nothing(self):
        code, out, err = head(self, charter(unit_tokens="100"), [rec(tokens="1.5")], "U1")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("feature.cost:1", err)

    def test_t5_charter_reader_on_the_shipped_example(self):
        text = (ROOT / "examples" / "focus" / "charter.md").read_text(encoding="utf-8")
        for label in ("Token cap per unit", "Dollar cap per unit", "Total token cap",
                      "Total dollar cap", "Expected run tokens", "Expected run dollars"):
            self.assertIn(label, text)
        f = Focus(self, text)
        code, out, _ = call("--headroom", "--focus", str(f.root), "--unit", "U1", "--kind", "fix")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("headroom ok: no cap"), out)
        values, overrides = cost_table.read_charter(f.root / "charter.md")
        self.assertEqual(set(values.values()), {None})
        self.assertEqual(overrides, {})

    def test_t5_expected_default_is_printed_on_the_no_cap_line(self):
        text = (ROOT / "examples" / "focus" / "charter.md").read_text(encoding="utf-8")
        text = re.sub(r"(Expected run tokens:).*", r"\1 70", text)
        f = Focus(self, text)
        code, out, _ = call("--headroom", "--focus", str(f.root), "--unit", "-", "--kind", "fix")
        self.assertEqual(code, 0)
        self.assertIn("headroom ok: no cap", out)
        self.assertIn("tokens=70", out)

    def test_unit_dash_checks_totals_only(self):
        c = charter(unit_tokens="10", expect_tokens="30")
        self.assertEqual(head(self, c, [], "-")[1].split(":")[0], "headroom ok")

    def test_expected_size_is_read_again_so_a_later_run_end_can_lift_a_refusal(self):
        # v5 must (text rule in budget.md, T6): check again when any run of that kind ends.
        # The tool side: the same unit is short, then ok once a run of that kind has ended
        # with a smaller figure, because expected size comes from the records.
        c = charter(unit_tokens="100", expect_tokens="60")
        code, _, _ = head(self, c, [rec(tokens="60", run="r0", kind="fix")], "U1", kind="fix")
        self.assertEqual(code, 3)
        code, out, _ = head(self, c, [rec(tokens="30", run="r0", kind="fix")], "U1", kind="fix")
        self.assertEqual(code, 0, out)
        self.assertIn("tokens=30", out)


class AskedTests(unittest.TestCase):
    """`asked=` and `ack=`: the model named at launch against the model that ran."""

    def marks(self, *records):
        out = table(self, list(records)).splitlines()
        at = [i for i, line in enumerate(out) if line.startswith("Total: ")]
        self.assertEqual(len(at), 1)
        return out[at[0] + 1:]

    def mark(self, asked, model):
        lines = self.marks(rec(asked=asked, model=model))
        self.assertLessEqual(len(lines), 1)
        return lines[0].split(":")[0] if lines else None

    def bad(self, line):
        code, out, err = call("--focus", str(Focus(self, None, ["# note", line]).root))
        self.assertEqual((code, out), (1, ""), line)
        self.assertIn("feature.cost:2: ", err)
        return err

    def test_a1_keys_stand_in_any_order(self):
        line = "ack=3 usd=1 asked=A run=r1 tokens=1 model=B role=r kind=fix unit=U1"
        self.assertEqual(self.marks(line), ["MISMATCH: run=r1 unit=U1 kind=fix asked=A model=B ack=3"])

    def test_a1_empty_repeated_and_unknown_keys_are_bad(self):
        for tail in (" asked=", " asked=A ack=", " asked=A asked=A", " asked=A ack=1 ack=1", " asked=A acked=1"):
            with self.subTest(tail=tail):
                self.bad(rec() + tail)

    def test_a1_ack_is_a_whole_number_above_zero(self):
        for ack in ("0", "00", "-1", "1.5", "x", "+1"):
            with self.subTest(ack=ack):
                self.assertIn("ack", self.bad(rec(asked="A", ack=ack)))
        self.assertEqual(self.marks(rec(asked="A", ack="10")), [])

    def test_a2_pending_needs_asked(self):
        for figures in ({"tokens": "pending:5"}, {"usd": "pending:unknown"}):
            with self.subTest(figures=figures):
                self.assertIn("missing field 'asked'", self.bad(rec(**figures)))
                self.assertEqual(self.marks(rec(asked="A", **figures)), [])

    def test_a2_finished_without_asked_is_valid_and_has_no_mark(self):
        self.assertEqual(self.marks(rec(model="unknown"), rec(model="B", run="r2")), [])

    def test_a3_ack_needs_asked(self):
        self.assertIn("missing field 'asked'", self.bad(rec(ack="1")))

    def test_a4_marks(self):
        self.assertIsNone(self.mark("A", "A"))
        self.assertEqual(self.mark("A", "unknown"), "UNKNOWN")
        self.assertEqual(self.mark("A", "B"), "MISMATCH")
        for asked in ("A", "B"):           # the wrong model may stand first or last
            self.assertEqual(self.mark(asked, "A+B"), "MISMATCH")
        self.assertIsNone(self.mark("opus", "claude-opus-1+claude-opus-2"))

    def test_a4_a_pending_record_has_no_mark(self):
        self.assertEqual(self.marks(rec(asked="A", model="B", tokens="pending:1"),
                                    rec(asked="A", model="unknown", usd="pending:1", run="r2")), [])

    def test_a5_what_fits(self):
        for asked, model in (("m-1", "m-1"), ("m-1[1m]", "m-1"), ("m-1", "m-1-20250102"),
                             ("m-1[1m]", "m-1-20250102"), ("opus", "claude-opus"),
                             ("opus", "claude-opus-4-1"), ("opus[1m]", "claude-opus-4-1-20250102")):
            with self.subTest(asked=asked, model=model):
                self.assertIsNone(self.mark(asked, model))

    def test_a5_nothing_else_fits(self):
        for asked, model in (("m-1", "m-1-2025010"), ("m-1", "m-1-202501023"), ("m-1", "m-1-2025010x"),
                             ("m-1", "m-1-mini"), ("m-1", "m-10"), ("m-1", "x-m-1"), ("m.1", "m-1-20250102"),
                             ("m-1", "m-1[1m]"), ("[1m]m-1", "m-1"), ("m-1", "M-1"), ("[1m]", "-20250102"),
                             ("opus", "claude-opusx-4"), ("opus", "claude-sonnet-4-opus"), ("opus", "x-claude-opus-4"),
                             ("opus4", "claude-opus4-1"), ("opus-4", "claude-opus-4"), ("claude-opus-4", "opus")):
            with self.subTest(asked=asked, model=model):
                self.assertEqual(self.mark(asked, model), "MISMATCH")

    def test_a5_no_other_field_is_searched(self):
        lines = self.marks(rec(asked="m-1", model="B", role="m-1", unit="m-1", run="m-1"))
        self.assertEqual(lines, ["MISMATCH: run=m-1 unit=m-1 kind=implement asked=m-1 model=B ack=none"])

    def test_a6_a_marked_record_stops_the_next_start_of_its_kind(self):
        records = [rec(asked="A", model="B", run="r1"), rec(asked="A", model="unknown", run="r2"),
                   rec(asked="A", model="A", run="r3")]
        # the cap is far too small: the marks come before the caps
        code, out, err = head(self, charter(unit_tokens="1"), records, "U9")
        self.assertEqual((code, out), (1, ""))
        lines = err.splitlines()
        self.assertEqual(len(lines), 2, err)
        self.assertRegex(lines[0], r"feature\.cost:1: run r1: MISMATCH: asked=A model=B; ack=<log entry> is needed$")
        self.assertRegex(lines[1], r"feature\.cost:2: run r2: UNKNOWN: asked=A model=unknown; ack=<log entry> is needed$")

    def test_a6_ack_lets_the_third_start_go_on(self):
        first = rec(asked="A", model="B", run="r1", ack="4")
        code, out, err = head(self, charter(), [first, rec(asked="A", model="B", run="r2")], "U1")
        self.assertEqual((code, out, len(err.splitlines())), (1, "", 1))
        self.assertIn("run r2", err)
        code, out, err = head(self, charter(), [first, rec(asked="A", model="B", run="r2", ack="5")], "U1")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("headroom ok", out)

    def test_a6_two_wrong_models_give_two_lines_at_the_third_start(self):
        records = [rec(asked="A", model="B", run="r1"), rec(asked="A", model="B", run="r2")]
        code, out, err = head(self, charter(), records, "U1")
        self.assertEqual((code, out), (1, ""))
        self.assertEqual([line.split(": run ")[1].split(": asked")[0] for line in err.splitlines()],
                         ["r1: MISMATCH", "r2: MISMATCH"])

    def test_a6_other_kinds_do_not_stop_the_start(self):
        records = [rec(asked="A", model="B")]
        self.assertEqual(head(self, charter(), records, "U1", kind="fix")[0], 0)
        self.assertEqual(head(self, charter(), records, "U1", kind="implement")[0], 1)

    def test_a6_every_kind_has_the_gate(self):
        for kind in cost_table.KINDS:
            with self.subTest(kind=kind):
                code, out, err = head(self, charter(), [rec(kind=kind, asked="A", model="B")], "U1", kind=kind)
                self.assertEqual((code, out), (1, ""))
                self.assertIn("run r1: MISMATCH", err)

    def test_a7_an_acknowledged_record_still_counts_in_the_headroom(self):
        code, out, _ = head(self, charter(total_tokens="15"), [rec(asked="A", model="B", ack="4")], "U1")
        self.assertEqual(code, 3)
        self.assertIn("held 10 + expected 10, cap 15", out)

    @unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0, "root, or no user ids on this system")
    def test_a6_a_cost_folder_that_cannot_be_listed_is_never_no_records(self):
        f = Focus(self, charter(), [rec(asked="A", model="B")])
        folder = f.root / "cost" / "more"
        folder.mkdir()
        for path in (folder, folder.parent):
            path.chmod(0)
            try:
                code, out, _ = call("--headroom", "--focus", str(f.root), "--unit", "U1", "--kind", "fix")
                shown = call(str(f.root / "cost"))[:2]
                try:
                    inside = call(str(path / "x.cost"))[:2]
                except OSError as err:
                    inside = type(err).__name__
            finally:
                path.chmod(0o700)
            with self.subTest(path=path.name):
                self.assertEqual((code, out), (2, ""))
                self.assertEqual(shown, (2, ""))
                self.assertEqual(inside, (2, ""))

    def test_a6_a_name_that_cannot_be_checked_is_never_left_out(self):
        f = Focus(self, charter(), [rec()])
        folder = f.root / "cost" / "more"
        folder.mkdir()
        (folder / "x.cost").write_text(rec(asked="A", model="B", run="r2") + "\n", encoding="utf-8")
        real = os.lstat

        def lstat(path, *args, **more):
            if Path(path).name == "more":
                raise OSError(5, "refused")
            return real(path, *args, **more)

        with mock.patch.object(cost_table.os, "lstat", lstat):
            done = call("--headroom", "--focus", str(f.root), "--unit", "U1", "--kind", "fix")
        self.assertEqual(done[:2], (2, ""))

    def test_a9_with_a_charter_a_cost_name_that_is_no_folder_exits_two(self):
        f = Focus(self, charter())
        (f.root / "cost").write_text(rec() + "\n", encoding="utf-8")
        for argv in (("--headroom", "--unit", "U1", "--kind", "fix"), (), ("--short",)):
            with self.subTest(argv=argv):
                code, out, err = call(*argv, "--focus", str(f.root))
                self.assertEqual((code, out), (2, ""))
                self.assertIn("cannot read %s: not a folder" % (f.root / "cost"), err)

    def test_a9_with_a_charter_a_cost_name_whose_type_cannot_be_read_exits_two(self):
        f, real = Focus(self, charter(), [rec()]), os.stat
        for error in (FileNotFoundError(errno.ENOENT, "gone"), PermissionError(errno.EACCES, "refused")):
            def stat_fails(path, *args, **more):
                if Path(path) == f.root / "cost":
                    raise error
                return real(path, *args, **more)

            for argv in (("--headroom", "--unit", "U1", "--kind", "fix"), (), ("--short",)):
                with self.subTest(error=type(error).__name__, argv=argv), \
                        mock.patch.object(cost_table.os, "stat", stat_fails):
                    code, out, err = call(*argv, "--focus", str(f.root))
                    self.assertEqual((code, out), (2, ""))
                    self.assertIn("cannot read %s: " % (f.root / "cost"), err)

    def test_a6_an_error_of_the_first_type_check_is_not_hidden(self):
        f = Focus(self, None, [rec()])
        real, failed = os.stat, []

        def stat_once(path, *args, **more):
            if not failed and str(path).endswith("feature.cost"):
                failed.append(path)
                raise OSError(errno.ELOOP, "refused")
            return real(path, *args, **more)

        with mock.patch.object(cost_table.os, "stat", stat_once):
            done = call(str(f.root / "cost" / "feature.cost"))
        self.assertEqual(done[:2], (2, ""))

    def test_a6_a_folder_with_a_cost_file_name_exits_two(self):
        f = Focus(self, charter(), [rec()])
        (f.root / "cost" / "more.cost").mkdir()
        self.assertEqual(call("--headroom", "--focus", str(f.root), "--unit", "U1", "--kind", "fix")[:2], (2, ""))

    @unittest.skipIf(os.name == "nt", "no line break in a name on this system")
    def test_a6_a_line_break_in_the_path_keeps_one_line_per_record(self):
        folder = Focus(self).root / "a\nb"
        (folder / "cost").mkdir(parents=True)
        (folder / "cost" / "x.cost").write_text(rec(asked="A", model="B") + "\n", encoding="utf-8")
        code, out, err = call("--headroom", "--focus", str(folder), "--unit", "U1", "--kind", "implement")
        self.assertEqual((code, out, len(err.splitlines())), (1, "", 1), err)
        self.assertIn("a\\nb", err)

    def test_a7_table_lists_marks_after_the_total_and_keeps_the_sums(self):
        plain = [rec(model="unknown", tokens="5", run="r1"), rec(model="B", unit="U1+U2", tokens="7", run="r2"),
                 rec(model="C", unit="-", tokens="9", run="r3")]
        marked = [plain[0] + " asked=A", plain[1] + " asked=A ack=2", plain[2] + " asked=C"]
        self.assertEqual(table(self, marked), table(self, plain)
                         + "UNKNOWN: run=r1 unit=U1 kind=implement asked=A model=unknown ack=none\n"
                         + "MISMATCH: run=r2 unit=U1+U2 kind=implement asked=A model=B ack=2\n")
        self.assertEqual(self.marks(rec(unit="-", asked="A", model="B")),
                         ["MISMATCH: run=r1 unit=- kind=implement asked=A model=B ack=none"])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no FIFO on this system")
    def test_a6_a_fifo_is_refused_at_once(self):
        for name in ("charter.md", "cost/x.cost"):
            with self.subTest(name=name):
                f = Focus(self, None, [rec()])
                os.mkfifo(str(f.root / name))
                done = subprocess.run([sys.executable, str(ROOT / "tools" / "cost_table.py"), "--headroom", "--focus",
                                       str(f.root), "--unit", "U1", "--kind", "fix"],
                                      capture_output=True, text=True, timeout=10)
                self.assertEqual((done.returncode, done.stdout), (2, ""))
                self.assertIn("not a regular file", done.stderr)

    def test_a7_no_mark_no_change(self):
        self.assertEqual(table(self, [rec(asked="A")]),
                         "| role | model | tokens | runs without tokens | usd | runs without usd |\n"
                         "|---|---|---|---|---|---|\n| implementer | A | 10 | 0 | 1.00 | 0 |\n"
                         "Total: tokens=10; no tokens figure: none; usd=1.00; no usd figure: none\n")

    def test_a7_short_is_unchanged(self):
        f = Focus(self, None, [rec(asked="A", model="B")])
        self.assertEqual(call("--short", "--focus", str(f.root)),
                         (0, "tokens=10; unknown 0, pending 0; usd=1.00; unknown 0, pending 0\n", ""))

    def test_a7_a_focus_without_a_cost_folder_still_has_no_records(self):
        f = Focus(self)
        (f.root / "notes").mkdir()
        for name in ("x.cost", "notes/y.cost"):
            (f.root / name).write_text(rec(run=name) + "\n", encoding="utf-8")
        self.assertEqual(call("--short", "--focus", str(f.root))[:2], (0, ""))
        code, out, err = call("--focus", str(f.root))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Total: tokens=unknown (no records); no tokens figure: none; usd=unknown (no records); no usd figure: none\n", out)

    def test_a8_docstring_names_the_keys_and_the_rule(self):
        text = " ".join(cost_table.__doc__.split())
        for words in ("[asked=<model>] [ack=<n>]", "a pending record needs it", "Headroom mode refuses the start (exit 1",
                      "while a marked record of the same kind has no ack"):
            self.assertIn(words, text)

    def lane(self, *names):
        f = Focus(self, None, [rec(tokens="999", asked="A", model="A")])
        for name in names:
            (f.root / name).write_text("# t\n", encoding="utf-8")
        return f

    def start(self, f):
        return call("--headroom", "--focus", str(f.root), "--unit", "U1", "--kind", "implement")

    def test_a9_a_lane_folder_has_no_caps_and_the_same_mark_rule(self):
        f = self.lane("log.md")
        self.assertEqual(self.start(f), (0, "headroom ok: no cap; expect per run: tokens=999 usd=1.00\n", ""))
        f.write("more.cost", [rec(asked="A", model="B", run="r2")])
        self.assertEqual(self.start(f)[:2], (1, ""))

    NEEDS = "without charter.md, --focus requires a cost/ directory and no units.md"

    def test_a9_without_a_charter_anything_but_cost_and_no_units_exits_two(self):
        no_cost, file_cost, inside = Focus(self), Focus(self), self.lane()
        (file_cost.root / "cost").write_text("", encoding="utf-8")
        inside.root = inside.root / "cost"
        both_missing = Focus(self)
        (both_missing.root / "units.md").write_text("# t\n", encoding="utf-8")
        for name, f in (("no cost", no_cost), ("cost is a file", file_cost), ("the cost folder itself", inside),
                        ("units.md", self.lane("units.md")), ("units.md, no cost", both_missing)):
            with self.subTest(name=name):
                code, out, err = self.start(f)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(self.NEEDS, err)

    def test_a9_cost_files_beside_the_cost_folder_are_not_looked_at(self):
        empty = Focus(self)
        (empty.root / "cost").mkdir()
        for name, f in (("lane", self.lane()), ("empty cost", empty), ("charter, no cost", Focus(self, charter()))):
            (f.root / "x.cost").write_text("bad\n", encoding="utf-8")
            with self.subTest(name=name):
                self.assertEqual(self.start(f)[0], 0)

    def test_a9_a_folder_that_vanishes_after_the_first_check_exits_two(self):
        f = self.lane()
        moved = f.root.with_name(f.root.name + "-moved")
        real = cost_table.read_limits

        def vanish(focus):
            f.root.rename(moved)
            return real(focus)

        try:
            with mock.patch.object(cost_table, "read_limits", vanish):
                done = self.start(f)
        finally:
            moved.rename(f.root)
        self.assertEqual(done[:2], (2, ""))

    def test_a9_a_charter_that_cannot_be_read_exits_two(self):
        f = self.lane()
        (f.root / "charter.md").symlink_to(f.root / "gone.md")
        self.assertEqual(self.start(f)[:2], (2, ""))

    def test_a9_an_error_is_not_absence(self):
        real = os.lstat

        def refuse(name):
            def lstat(path, **more):
                if Path(path).name == name:
                    raise PermissionError(13, "refused")
                return real(path, **more)
            return lstat

        for name in ("charter.md", "units.md", "cost"):
            with self.subTest(name=name), mock.patch.object(cost_table.os, "lstat", refuse(name)):
                self.assertEqual(self.start(self.lane())[:2], (2, ""))


class KitTextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.budget = (ROOT / "kit" / "skills" / "budget.md").read_text(encoding="utf-8")
        cls.flat = " ".join(cls.budget.split())

    def test_t6_budget_is_90_lines_or_fewer(self):
        self.assertLessEqual(len(self.budget.splitlines()), 90)

    def test_t6_budget_holds_the_named_words(self):
        for word in ("unit=<u> kind=<k> role=<r> model=<m> tokens=<fig> usd=<fig> run=<id> asked=<model>", "role=lead",
                     "inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens",
                     "budget_exhausted", "split.md",
                     "state change", "hand-back", "final report", "python3 <kit>/tools/cost_table.py"):
            self.assertIn(word, self.budget)

    def test_t6_budget_holds_the_whole_sentences(self):
        for sentence in (
            "Write your own line before the hand-back table or the final report table.",
            "Only the owner raises a cap.",
            "The main session writes the new value and a dated Changes line in the charter.",
            "On exit 0 the unit returns to the state the log entry named.",
            "Never turn tokens into money with a price you were not given.",
            "An unknown figure is never counted as zero and never blocks a start.",
            "List every model the harness reported tokens for.",
            "Check again when the owner raises a cap, and when any run of that kind ends, not only a run that was pending at the refusal.",
            "A unit cut from a split unit gets its own caps under its own name.",
        ):
            with self.subTest(sentence=sentence):
                self.assertIn(sentence, self.flat)

    def test_c1_the_record_rules(self):
        for sentence in (
            "At launch, before the dispatch, write the line with `asked=`, `pending:`",
            "`asked`: the name passed to the harness.",
            "`model`: the real model, read from the run's answers.",
            "A `MISMATCH` (another model ran) or `UNKNOWN` row stops starts of its kind: log it, add `ack=`.",
            "An acknowledged row never counts as proof of the model.",
        ):
            with self.subTest(sentence=sentence):
                self.assertIn(sentence, self.flat)
        self.assertEqual(self.flat.count("ack=<log entry>"), 1)

    def test_c2_the_sources(self):
        self.assertIn("`python3 <kit>/tools/run_usage.py <transcript>` prints the real model and the tokens of a "
                      "Claude Code run, and the tokens of a `codex exec --json` run.", self.flat)
        self.assertIn("the model of a Codex run is the header's `model:` line (the wrapper must save it)", self.flat)
        self.assertNotIn("subagent_tokens", self.flat)

    def test_c3_the_standalone_quick_lane(self):
        self.assertIn("Standalone quick lane: the lead first makes `.kumite/lane/<branch>/cost`, writes the same "
                      "lines there and checks with `--focus .kumite/lane/<branch>`, without caps.", self.flat)
        self.assertNotIn("no cost files", self.flat)

    def test_c3_the_standalone_quick_lane_is_a_use(self):
        self.assertIn("- Agents run for a focus folder (`handover.md`, `conduct.md`) or a standalone quick lane.",
                      self.budget)
        self.assertIn("needs a focus folder or a standalone quick lane; `tools/cost_table.py` computes",
                      (ROOT / "docs" / "parts.md").read_text(encoding="utf-8"))

    def test_t6_budget_has_no_price(self):
        self.assertIsNone(re.search(r"\$\s?\d", self.budget))

    def test_t6_conduct_points_to_budget_and_no_longer_holds_model_usage(self):
        conduct = (ROOT / "kit" / "skills" / "conduct.md").read_text(encoding="utf-8")
        self.assertIn("budget.md", conduct)
        self.assertIn("**Budget line.**", conduct)
        self.assertNotIn("modelUsage", conduct)

    def test_split_lists_budget_exhausted(self):
        split = (ROOT / "kit" / "skills" / "split.md").read_text(encoding="utf-8")
        self.assertIn("`budget_exhausted`", split)

class ShortTests(unittest.TestCase):
    """`--short`: the bounded line that goes into a hand-over note."""

    def short(self, *records):
        f = Focus(self, None, list(records))
        code, out, err = call("--short", "--focus", str(f.root))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.count("\n"), 1)
        self.assertLess(len(out.strip()), 120)
        return out.strip()

    def test_short_form_has_totals_and_counts(self):
        line = self.short(rec(tokens="10", usd="1.00", run="r1"),
                          rec(tokens="unknown", usd="pending:0.5", run="r2", unit="U2", asked="A"))
        self.assertEqual(line, "tokens=10; unknown 1, pending 0; usd=1.00; unknown 0, pending 1")

    def test_short_form_never_names_a_run(self):
        line = self.short(rec(tokens="unknown", usd="unknown", run="run-with-a-long-name"))
        self.assertNotIn("run-with", line)
        self.assertEqual(line, "tokens=unknown; unknown 1, pending 0; usd=unknown; unknown 1, pending 0")

    def test_short_form_without_records_prints_nothing_and_says_why(self):
        # Wrong version: an empty line on stdout, which a caller would post
        f = Focus(self, None, [])
        (f.root / "a.cost").write_text("# none yet\n", encoding="utf-8")
        path = str(f.root / "a.cost")
        self.assertEqual(call("--short", path), (0, "", "cost_table: no cost record in %s, so no cost line\n" % path))
        # one record is enough for a line, also with no figure in it
        self.assertEqual(self.short(rec(tokens="unknown", usd="unknown")),
                         "tokens=unknown; unknown 1, pending 0; usd=unknown; unknown 1, pending 0")

    def test_short_cost_form_is_bounded(self):
        big_tokens = "9" * 20
        big_usd = "9" * 14 + ".50"
        line = self.short(rec(tokens=big_tokens, usd=big_usd))
        self.assertEqual(line, "tokens=>999999999999999; unknown 0, pending 0; usd=>999999999999.99; unknown 0, pending 0")
        edge = self.short(rec(tokens="9" * 15, usd="999999999999.99"))
        self.assertIn("tokens=" + "9" * 15 + ";", edge)
        self.assertIn("usd=999999999999.99;", edge)

    def test_short_form_caps_counts_at_999(self):
        records = [rec(unit="U%d" % i, tokens="unknown", usd="pending:1", run="r%d" % i, asked="A") for i in range(1000)]
        line = self.short(*records)
        self.assertEqual(line, "tokens=unknown; unknown 999+, pending 0; usd=unknown; unknown 0, pending 999+")
        some = self.short(*records[:999])
        self.assertIn("unknown 999,", some)

    def test_short_form_rounds_dollars_to_two_decimals(self):
        self.assertIn("usd=0.01;", self.short(rec(usd="0.005")))
        self.assertIn("usd=0.00;", self.short(rec(usd="0.004")))
        self.assertIn("usd=3.10;", self.short(rec(usd="3.1")))
        self.assertIn("usd=3.10;", self.short(rec(usd="1.05"), rec(usd="2.05", unit="U2", run="r2")))

    def test_short_belongs_to_table_mode(self):
        f = Focus(self, charter(), [rec()])
        code, _, err = call("--short", "--headroom", "--focus", str(f.root), "--unit", "U1", "--kind", "implement")
        self.assertEqual(code, 2)
        self.assertIn("--short", err)


if __name__ == "__main__":
    unittest.main()
