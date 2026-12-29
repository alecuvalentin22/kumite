import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import datetime
import io
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import oversee_check  # noqa: E402

HEADER = ("| feature | focus folder | scope | hand-over | lead | session | cap | budget | reported | state |\n"
          "|---|---|---|---|---|---|---|---|---|---|\n")
NOW = datetime.datetime(2026, 3, 4, 12, 0)
LONG = "9" * 5000            # Python 3.14 converts no text of this length to a number, 3.9.6 does
LIMIT = hasattr(sys, "get_int_max_str_digits")
BASE = "979a1068683965a3cde52cb86df0cb2e68722f39"      # the exit codes and the reading of the files are those of this commit
BUDGET = "tokens=1; unknown 0, pending 0; usd=0.01; unknown 0, pending 0"


class Clock(datetime.datetime):
    """It is 12:00 here and 10:00 UTC."""
    @classmethod
    def now(cls, tz=None):
        return cls(2026, 3, 4, 12, 0) if tz is None else cls.utcnow().replace(tzinfo=tz)

    @classmethod
    def utcnow(cls):
        return cls(2026, 3, 4, 10, 0)


def short_int(digits):
    """int() with the limit of a new Python."""
    if len(digits) > 4300:
        raise ValueError("Exceeds the limit")
    return int(digits)


def run_tool(*argv, now=NOW):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = oversee_check.main(list(argv), now=now)
    return code, out.getvalue(), err.getvalue()


class World:
    """A temporary `.kumite` folder: portfolio.md and focus/<feature>/ folders."""

    def __init__(self, test):
        self.tmp = tempfile.TemporaryDirectory()
        test.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.rows = []
        self.portfolio = self.root / "portfolio.md"

    def feature(self, name, cap=1, agora=True, units=(), charter_cap=None):
        folder = self.root / "focus" / name
        folder.mkdir(parents=True)
        lines = ["# Charter: %s" % name, "", "## Limits", "",
                 "- Most units running at once: %s" % (cap if charter_cap is None else charter_cap),
                 "- Load limit: 4"]
        if agora:
            lines.append("- Agora: http://127.0.0.1:8080, demo, main, owner")
        (folder / "charter.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        if units is not None:
            table = ["| unit | state |", "|---|---|"] + ["| U%d | %s |" % (i, s) for i, s in enumerate(units, 1)]
            (folder / "units.md").write_text("\n".join(table) + "\n", encoding="utf-8")

    def row(self, name, state="offered", cap=1, scope=None, handover="th_1", lead="lead-1",
            session="none", budget="none", reported="none", folder=None):
        scope = "component:demo/%s" % name if scope is None else scope
        folder = "focus/%s" % name if folder is None else folder
        cells = [name, folder, scope, handover, lead, session, str(cap), budget, reported, state]
        self.rows.append("| " + " | ".join(cells) + " |")

    def write(self, leads=3, units=4, load=4):
        text = "# Portfolio\n\nleads: %s\nunits: %s\nload: %s\n\n%s%s\n" % (
            leads, units, load, HEADER, "\n".join(self.rows))
        self.portfolio.write_text(text, encoding="utf-8")
        return str(self.portfolio)

    def check(self, *extra, **heads):
        return run_tool("--portfolio", self.write(**heads), *extra)

    def start(self, feature, offered_at="T1", load="1", **heads):
        return self.check("--start", feature, "--offered-at", offered_at, "--load", load, **heads)


class CheckTests(unittest.TestCase):
    def test_offered_row_is_valid(self):
        w = World(self)
        w.feature("a")
        w.row("a")
        code, out, err = w.check()
        self.assertEqual((code, err), (0, ""), out)

    def test_bad_row_is_named(self):
        w = World(self)
        w.feature("a")
        w.feature("b")
        w.row("a", scope="demo/a")
        w.row("b")
        code, out, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("row a: scope", err)
        self.assertNotIn("row b", err)

    def test_a_long_scope_needs_its_component_too(self):
        # Wrong version: only a `/` behind the first ten characters is looked for.
        for scope, want in (("a-long-project/a", 1), ("component:a-long-project/a", 0)):
            with self.subTest(scope=scope):
                w = World(self)
                w.feature("a")
                w.row("a", scope=scope)
                code, _, err = w.check()
                self.assertEqual((code, "row a: scope" in err), (want, want == 1))

    def test_bad_state_and_shape_are_named(self):
        w = World(self)
        w.feature("a")
        w.row("a", state="sleeping")
        code, _, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("row a: state `sleeping`", err)
        w.rows = ["| a | focus/a | component:demo/a |"]
        code, _, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("row a: has 3 cells", err)

    def test_missing_folder_is_named(self):
        w = World(self)
        w.row("ghost")
        code, _, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("row ghost: focus folder focus/ghost does not exist", err)

    @unittest.skipIf(os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0, "the mode of a folder stops nobody")
    def test_a_folder_that_cannot_be_looked_at_is_exit_2_and_not_called_missing(self):
        w = World(self)
        w.feature("a")
        w.row("a")
        focus = w.root / "focus"
        self.addCleanup(focus.chmod, 0o755)
        focus.chmod(0)
        waiting = "".join("wait of %s: cannot read %s: [Errno 13] Permission denied: '%s'\n" % (name, focus.resolve() / name, focus.resolve() / name)
                          for name in ("main", "a"))
        self.assertEqual(w.check(), (2, waiting, "oversee_check: cannot read focus folder %s: PermissionError\n" % (focus.resolve() / "a")))
        focus.chmod(0o755)
        self.assertEqual(w.check()[0], 0)
        w.rows = []
        w.row("a", folder="focus/a/charter.md")        # there, and no folder
        self.assertEqual(w.check()[::2], (1, "oversee_check: row a: focus folder focus/a/charter.md does not exist\n"))

    def test_cap_must_match_charter(self):
        w = World(self)
        w.feature("a", charter_cap=2)
        w.row("a", cap=1)
        code, _, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("row a: cap 1 differs from the charter's 2", err)

    def test_none_is_allowed_without_progress_and_empty_is_named(self):
        w = World(self)
        w.feature("a")
        w.row("a", state="running", session="ses_1", budget="none", reported="none")
        self.assertEqual(w.check()[0], 0)
        w.rows = []
        w.row("a", state="running", session="ses_1", budget="", reported="")
        code, _, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("row a: budget is empty", err)
        self.assertIn("row a: reported is empty", err)

    def test_head_lines_must_be_numbers(self):
        w = World(self)
        w.feature("a")
        w.row("a")
        code, _, err = w.check(leads="many")
        self.assertEqual(code, 1)
        self.assertIn("`leads:`", err)

    def test_fallback_row_skips_agora_columns(self):
        w = World(self)
        w.feature("a", agora=False)
        w.row("a", scope="", handover="", lead="", session="", budget="", reported="", state="running")
        code, _, err = w.check()
        self.assertEqual((code, err), (0, ""))
        w2 = World(self)
        w2.feature("a", agora=False)
        w2.row("a", scope="", handover="", lead="", session="", budget="", reported="", state="sleeping")
        self.assertEqual(w2.check()[0], 1)

    def test_unreadable_charter_is_exit_2(self):
        w = World(self)
        w.feature("a")
        w.row("a")
        (w.root / "focus" / "a" / "charter.md").unlink()
        code, out, err = w.check()
        folder = w.root.resolve() / "focus" / "a"
        self.assertEqual((code, out), (2, "wait of a: cannot read %s: it is not there, and no charter.md either\n" % (folder / "next.md")))
        self.assertIn("cannot read charter", err)

    def agora_world(self, *lines):
        """One row that is fine with and without Agora; its charter ends with the given lines."""
        w = World(self)
        w.feature("a", agora=False)
        w.row("a")
        charter = w.root / "focus" / "a" / "charter.md"
        with charter.open("a", encoding="utf-8") as out:
            out.write("".join(line + "\n" for line in lines))
        return w, charter

    def test_an_agora_line_with_no_value_is_refused(self):
        example = [line for line in (ROOT / "examples" / "focus" / "charter.md").read_text(encoding="utf-8").splitlines()
                   if line.startswith("- Agora:")]
        self.assertEqual(len(example), 1)
        full = "- Agora: http://127.0.0.1:8080, demo, main, owner"
        cases = [(line,) for line in (
            "Agora:", "- Agora:", "* agora:", "  - Agora:", "- Agora:   ", "- Agora:\t", "- Agora: <!-- later -->",
            "- Agora: <!-- http://127.0.0.1:8080 -->", "- Agora: <!-- it goes on", "- Agora: # later",
            "- Agora: <base URL>, <project>, <main-session participant>, <owner>", example[0],
            example[0] + " <!-- later -->", example[0] + " # later", example[0] + " <!-- a --> # later")]
        cases += [("- Agora:", full), (full, "- Agora:"), ("## Scope", "- Agora:"), ("```", "- Agora:", "```")]
        for lines in cases:
            with self.subTest(lines=lines):
                w, charter = self.agora_world(*lines)
                number = 6 + next(i for i, line in enumerate(lines, 1) if "gora:" in line and line != full)
                want = (2, "", "oversee_check: cannot judge charter %s: line %d is an `Agora:` line with no value; fill it,"
                               " or remove it to run without Agora\n" % (charter.resolve(), number))
                self.assertEqual(w.check(), want)
                self.assertEqual(w.start("a", offered_at="none"), want)

    def test_an_agora_line_with_a_value_and_none_at_all_are_judged_as_before(self):
        for line in ("- Agora: http://127.0.0.1:8080, demo, main, owner", "Agora:http://127.0.0.1:8080, demo, main, owner",
                     "- Agora: http://127.0.0.1:8080, demo, main, owner <!-- local -->",
                     "- Agora: http://127.0.0.1:8080, demo, main, owner # local", "- Agora: http://127.0.0.1:8080/#a, demo, main, owner",
                     "- Agora: <http://127.0.0.1:8080> # local",
                     "- Agora: <!-- local --> http://127.0.0.1:8080, demo, main, owner",
                     "- Agora: <http://127.0.0.1:8080>, demo, main, owner",
                     "- Agora: <base URL>, demo, main, owner",      # partly filled: not judged here
                     "- Agora: <https://a.example>, demo, main, owner, approved 2026-01-02 <https://a.example>"):
            with self.subTest(line=line):
                w, _ = self.agora_world(line)
                self.assertEqual(w.start("a")[0], 0)
                w.rows = []
                w.row("a", handover="none")           # the line is seen: a start needs a hand-over
                self.assertEqual(w.start("a")[0], 3)
        for lines in ((), ("The Agora: line is left out.",), ("This feature does not use Agora:",), ("Agora",)):
            with self.subTest(lines=lines):
                w, _ = self.agora_world(*lines)
                w.rows = []
                w.row("a", scope="", handover="", lead="", session="", budget="", reported="")
                self.assertEqual(w.start("a", offered_at="none")[0], 0)

    def test_unreadable_portfolio_and_usage_are_exit_2(self):
        self.assertEqual(run_tool("--portfolio", str(ROOT / "no-such-file.md"))[0], 2)
        self.assertEqual(run_tool()[0], 2)
        w = World(self)
        w.feature("a")
        w.row("a")
        path = w.write()
        self.assertEqual(run_tool("--portfolio", path, "--start", "a")[0], 2)
        self.assertEqual(run_tool("--portfolio", path, "--offered-at", "T1")[0], 2)
        self.assertEqual(run_tool("--portfolio", path, "--start", "zzz", "--offered-at", "T1", "--load", "1")[0], 2)
        self.assertEqual(run_tool("--portfolio", path, "--agora", "up")[0], 2)

    def test_template_passes_with_its_folders(self):
        w = World(self)
        w.feature("search", cap=2)
        w.feature("billing", cap=1)
        w.portfolio.write_text((ROOT / "examples" / "portfolio.md").read_text(encoding="utf-8"), encoding="utf-8")
        code, out, err = run_tool("--portfolio", str(w.portfolio))
        self.assertEqual((code, err), (0, ""), out)


class CountTests(unittest.TestCase):
    def count_over(self, units_rows, units_limit):
        w = World(self)
        w.feature("a", cap=1, units=units_rows)
        w.row("a", state="offered", cap=1)
        return w.check(units=units_limit)

    def test_orphaned_and_dispatching_rows_count(self):
        code, _, err = self.count_over(["blocked (orphaned)", "planned (dispatching)", "running", "review"], 3)
        self.assertEqual(code, 1)
        self.assertIn("4 units are held or active, over units: 3", err)
        self.assertEqual(self.count_over(["blocked (orphaned)", "planned (dispatching)", "running", "review"], 4)[0], 0)

    def units_text(self, text, units_limit):
        w = World(self)
        w.feature("a", units=None)
        w.row("a")
        self.units = (w.root / "focus" / "a" / "units.md").resolve()
        self.units.write_text(text, encoding="utf-8")
        return w.check(units=units_limit)

    def test_a_row_with_no_state_is_no_zero(self):
        head = "| unit | base | state |\n|---|---|---|\n| U1 | x | merged |\n"
        for row in ("| U2 | x |", "| U2 |", "| U2 | x | |"):
            with self.subTest(row=row):
                got = self.units_text(head + row + "\n", 4)
                self.assertEqual(got, (2, "", "oversee_check: the row at line 4 of %s is too short or has no state\n" % self.units))
        self.assertEqual(self.units_text(head + "| U2 | x | running |\n", 1)[0], 0)
        self.assertEqual(self.units_text(head + "| U2 | x | running |\n", 0)[0], 1)

    def test_each_table_is_read_with_its_own_header(self):
        one, two = "| unit | state |\n|---|---|\n| U1 | running |\n", "| unit | base | state |\n|---|---|---|\n| U2 | x | running |\n"
        for text in (one + "\n" + two, two + "\nMore units:\n\n" + one):
            with self.subTest(text=text):
                self.assertEqual(self.units_text(text, 2)[0], 0)
                code, _, err = self.units_text(text, 1)
                self.assertEqual(code, 1)
                self.assertIn("2 units are held or active, over units: 1", err)
        got = self.units_text(one + "\n| unit | note |\n|---|---|\n| U2 | x |\n", 4)
        self.assertEqual(got, (2, "", "oversee_check: %s has a table with no state column (line 5)\n" % self.units))

    def test_a_table_with_two_state_columns_is_refused(self):
        # Wrong version: the first one is read, and the doctor reads the last one.
        rule = "|---|---|---|\n"
        for head in ("| unit | state | state |\n", "| unit | State | STATE |\n"):
            for row in ("| U1 | merged | running |\n", "| U1 | running | merged |\n"):
                with self.subTest(head=head, row=row):
                    got = self.units_text(head + rule + row, 4)
                    self.assertEqual(got, (2, "", "oversee_check: %s has a table with more than one state column (line 1)\n" % self.units))
        self.assertEqual(self.units_text("| unit | state | old state |\n" + rule + "| U1 | merged | running |\n", 0)[0], 0)

    def test_bare_blocked_row_does_not_count(self):
        self.assertEqual(self.count_over(["blocked", "blocked (stopped)", "planned", "merged", "done"], 0)[0], 0)

    def test_done_and_dead_rows_count_active_only(self):
        w = World(self)
        w.feature("a", cap=3, units=["merged"])
        w.feature("b", cap=3, units=["running"])
        w.row("a", state="done", cap=3)
        w.row("b", state="dead", cap=3)
        self.assertEqual(w.check(units=1)[0], 0)
        self.assertEqual(w.check(units=0)[0], 1)

    def test_offered_row_counts_active_only(self):
        w = World(self)
        w.feature("a", cap=3, units=[])
        w.row("a", state="offered (try 1)", cap=3)
        self.assertEqual(w.check(units=0)[0], 0)

    def test_running_row_counts_the_larger_of_cap_and_active(self):
        w = World(self)
        w.feature("a", cap=2, units=["running"])
        w.feature("b", cap=1, units=["running", "review", "running"])
        w.row("a", state="running", cap=2, session="s1")
        w.row("b", state="paused", cap=1)
        self.assertEqual(w.check(units=5)[0], 0)
        code, _, err = w.check(units=4)
        self.assertEqual(code, 1)
        self.assertIn("5 units", err)

    def test_leads_count_starting_and_running_rows(self):
        w = World(self)
        for n in "abc":
            w.feature(n)
        w.row("a", state="running", session="s1")
        w.row("b", state="starting (try 1, offered_at T1)")
        w.row("c", state="paused")
        self.assertEqual(w.check(leads=2, units=9)[0], 0)
        code, _, err = w.check(leads=1, units=9)
        self.assertEqual(code, 1)
        self.assertIn("2 starting and running rows, over leads: 1", err)

    def test_starting_cell_carries_offered_at(self):
        w = World(self)
        w.feature("a")
        w.row("a", state="starting (try 2, offered_at 2026-12-23T10:00:00Z)")
        self.assertEqual(w.check()[0], 0)
        w.rows = []
        w.row("a", state="starting (try 2)")
        code, _, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("row a: state", err)


class StartTests(unittest.TestCase):
    def two(self, units_a=(), state_a="offered"):
        w = World(self)
        w.feature("a", cap=2, units=list(units_a))
        w.feature("b", cap=2, units=["running"])
        w.row("a", state=state_a, cap=2)
        w.row("b", state="running", cap=2, session="s1")
        return w

    def test_start_prints_the_cell_to_write(self):
        w = self.two()
        code, out, err = w.start("a", offered_at="T9", units=4)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("write state: starting (try 1, offered_at T9)", out)

    def test_try_count_goes_up_after_a_never_accepted_start(self):
        w = self.two(state_a="offered (try 1)")
        self.assertIn("(try 2, offered_at T1)", w.start("a", units=4)[1])

    def test_paused_row_may_start_and_other_states_may_not(self):
        w = self.two(state_a="paused")
        self.assertEqual(w.start("a", units=4)[0], 0)
        for state in ("running", "done", "dead", "halted", "starting (try 1, offered_at T1)"):
            w = self.two(state_a=state)
            code, out, _ = w.start("a", units=4)
            self.assertEqual(code, 3, state)
            self.assertIn("refused", out)

    def test_start_checks_prospective_allocation(self):
        w = self.two()
        self.assertEqual(w.start("a", units=4)[0], 0)
        code, out, _ = w.start("a", units=3)
        self.assertEqual(code, 3)
        self.assertIn("no free slot", out)

    def test_start_refused_when_no_slot_is_free(self):
        w = self.two(units_a=["running"])
        code, out, _ = w.start("a", units=3)
        self.assertEqual(code, 3)
        self.assertIn("no free slot", out)

    def test_starting_row_takes_a_lead_slot(self):
        w = World(self)
        for n in "abc":
            w.feature(n)
        w.row("a", state="starting (try 1, offered_at T1)")
        w.row("b", state="running", session="s1")
        w.row("c", state="offered")
        code, out, _ = w.start("c", leads=2, units=9)
        self.assertEqual(code, 3)
        self.assertIn("leads: 2", out)
        self.assertEqual(w.start("c", leads=3, units=9)[0], 0)

    def test_start_refused_above_load_limit(self):
        w = self.two()
        code, out, _ = w.start("a", load="4.5", units=4)
        self.assertEqual(code, 3)
        self.assertIn("load 4.5 is above the limit 4", out)
        self.assertEqual(w.start("a", load="4", units=4)[0], 0)

    def test_escaped_pipe_in_a_cell_does_not_shift_the_state_column(self):
        self.assertEqual(oversee_check.split_row("| a | `x \\| y` | z |"), ["a", "x | y", "z"])
        w = World(self)
        w.feature("a", cap=2, units=None)
        units = ("| unit | check | state |\n|---|---|---|\n"
                 "| U1 | `make test \\| tail -2` | running |\n"
                 "| U2 | `make lint \\| tail -2` | running |\n"
                 "| U3 | `make e2e \\| tail -2` | running |\n")
        (w.root / "focus" / "a" / "units.md").write_text(units, encoding="utf-8")
        w.feature("b")
        w.row("a", state="running", cap=2, session="s1")
        w.row("b")
        code, out, _ = w.start("b", units=3)
        self.assertEqual(code, 3, out)
        self.assertIn("no free slot", out)

    def test_start_refuses_a_load_that_is_not_a_number(self):
        w = self.two()
        for bad in ("nan", "inf"):
            code, _, err = w.start("a", load=bad, units=4)
            self.assertEqual(code, 2, bad)
            self.assertIn("--load", err)

    def test_start_without_agora_takes_offered_at_none(self):
        w = World(self)
        w.feature("a", agora=False)
        w.row("a", scope="", handover="", lead="", session="", budget="", reported="")
        code, out, err = w.start("a", offered_at="none")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("write state: starting (try 1, offered_at none)", out)
        w.rows = []
        w.row("a", scope="", handover="", lead="", session="", budget="", reported="", state="starting (try 1, offered_at none)")
        self.assertEqual(w.check()[0], 0)
        w = World(self)                        # the same row with an `Agora:` line
        w.feature("a")
        w.row("a", handover="")
        code, out, err = w.start("a", offered_at="none")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("row a: hand-over is empty", err)
        w.rows = []
        w.row("a")
        self.assertEqual(w.start("a")[0], 0)

    def test_start_with_an_agora_line_needs_a_hand_over(self):
        for cell in ("none", "None", "  NONE  ", "`none`"):
            with self.subTest(cell=cell):
                w = World(self)
                w.feature("a")
                w.row("a", handover=cell)
                code, out, err = w.start("a")
                self.assertEqual((code, out, err), (3, "refused: row a has no hand-over; make the hand-over first\n", ""))
                self.assertEqual(w.check()[0], 0)      # without --start `none` still passes
                w.rows = []
                w.row("a", handover=cell, state="paused")
                self.assertEqual(w.start("a")[:2], (code, out))
                w.rows = []
                w.row("a", state="paused")
                self.assertEqual(w.start("a")[0], 0)
        w = World(self)
        w.feature("a")
        w.feature("b")
        w.feature("c", agora=False)
        w.row("a", handover="th_none1")
        w.row("b", handover="none")
        w.row("c", handover="none")
        self.assertEqual(w.start("a")[0], 0)      # a real id starts, also beside a row with `none`
        self.assertEqual(w.start("c", offered_at="none")[0], 0)      # no `Agora:` line: no hand-over is needed

    def test_a_units_file_that_is_there_but_cannot_be_read_is_no_zero(self):
        w = World(self)
        w.feature("a", units=None)
        w.row("a")
        units, kept = w.root / "focus" / "a" / "units.md", w.root / "kept.md"
        self.assertEqual(w.start("a")[0], 0)   # no units file: nothing runs yet
        kept.write_text("| unit | state |\n|---|---|\n", encoding="utf-8")
        units.symlink_to(kept)
        self.assertEqual(w.start("a")[0], 0)
        kept.unlink()                          # a link to nothing
        code, out, err = w.start("a")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("cannot read units file", err)
        units.unlink()
        units.mkdir()
        self.assertEqual(w.start("a")[:2], (2, ""))
        units.rmdir()
        real = os.lstat

        def lstat(path, *args, **more):
            if str(path).endswith("units.md"):
                raise PermissionError(13, "x")
            return real(path, *args, **more)
        with mock.patch.object(os, "lstat", lstat):
            self.assertEqual(w.start("a")[:2], (2, ""))
        self.assertEqual(w.start("a")[0], 0)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no FIFO here")
    def test_a_units_file_that_is_no_regular_file_is_refused_without_waiting(self):
        w = World(self)
        w.feature("a", units=None)
        w.row("a")
        units = w.root / "focus" / "a" / "units.md"
        command = [sys.executable, "-B", str(ROOT / "tools" / "oversee_check.py"), "--portfolio", str(w.write()), "--load", "1"]
        for make in (os.mkfifo, lambda path: os.symlink(os.devnull, path)):
            make(str(units))
            done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
            self.assertEqual((done.returncode, done.stdout), (2, b""))
            self.assertIn(b"cannot read units file", done.stderr)
            self.assertIn(b"not a regular file", done.stderr)
            units.unlink()
        units.write_text("| unit | state |\n|---|---|\n", encoding="utf-8")     # the allowed twin
        self.assertEqual(subprocess.run(command, stdout=subprocess.DEVNULL, timeout=30).returncode, 0)

    def test_the_rows_and_the_folders_are_of_one_portfolio(self):
        # Wrong versions: the rows are read through the link; the folder of the rows is looked for after the read.
        one, two = World(self), World(self)
        for w, name, units in ((one, "a", ()), (two, "b", ("running",) * 5)):
            w.feature(name, units=units)
            w.row(name)
        link = one.root / "link.md"
        link.symlink_to(one.write())
        other, real = two.write(), oversee_check.read

        def read(path, what):
            if what == "portfolio":            # the link leads to another portfolio between its look-up and this read
                link.unlink()
                link.symlink_to(other)
            return real(path, what)
        with mock.patch.object(oversee_check, "read", read):
            self.assertEqual(run_tool("--portfolio", str(link), "--load", "1")[::2], (0, ""))
        code, _, err = run_tool("--portfolio", str(link), "--load", "1")
        self.assertEqual(code, 1)
        self.assertIn("5 units are held or active", err)
        shown = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "oversee_check.py"), "--help"], stdout=subprocess.PIPE)
        self.assertEqual(shown.returncode, 0)
        self.assertIn("another program makes during the run is not seen", " ".join(shown.stdout.decode("utf-8").split()))

    def test_a_link_to_the_portfolio_that_cannot_be_followed_is_refused(self):
        w = World(self)
        w.feature("a")
        w.row("a")
        link = w.root / "link.md"
        link.symlink_to(w.write())
        self.assertEqual(run_tool("--portfolio", str(link), "--load", "1")[0], 0)
        with mock.patch.object(os, "readlink", side_effect=PermissionError(13, "x")):
            code, out, err = run_tool("--portfolio", str(link), "--load", "1")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("cannot read portfolio", err)

    def test_start_refused_when_agora_is_down(self):
        w = self.two()
        code, out, _ = w.check("--start", "a", "--offered-at", "T1", "--load", "1", "--agora", "down", units=4)
        self.assertEqual(code, 3)
        self.assertIn("Agora cannot be reached", out)

    def test_a_bad_row_blocks_every_start(self):
        w = self.two()
        w.rows[1] = w.rows[1].replace("component:demo/b", "demo/b")
        self.assertEqual(w.start("a", units=4)[0], 1)

    def test_start_reads_the_machine_load_when_none_is_given(self):
        w = self.two()
        code, _, _ = w.check("--start", "a", "--offered-at", "T1", units=4, load=100000)
        self.assertEqual(code, 0)

    def test_the_load_of_the_last_minute_is_judged_as_it_is(self):
        # Wrong versions: the 5-minute load, or the load for each processor.
        w = self.two()
        for loads, want in (((4.5, 0.0, 0.0), 3), ((4.0, 9.0, 9.0), 0)):
            with self.subTest(loads=loads), mock.patch.object(os, "getloadavg", lambda: loads, create=True), \
                    mock.patch.object(os, "cpu_count", lambda: 8):
                code, out, err = w.check("--start", "a", "--offered-at", "T1", units=4, load=4)
                self.assertEqual((code, err), (want, ""))
                self.assertEqual("load 4.5 is above the limit 4" in out, want == 3)

    def test_tool_never_writes_the_portfolio(self):
        w = self.two()
        path = w.write(units=4)
        before = Path(path).read_text(encoding="utf-8")
        run_tool("--portfolio", path, "--start", "a", "--offered-at", "T1", "--load", "1")
        self.assertEqual(Path(path).read_text(encoding="utf-8"), before)


class BadUnitsTests(unittest.TestCase):
    """Every bad row of every units.md in one run, with its full path."""

    def world(self, *names):
        w = World(self)
        for name in names:
            w.feature(name)
            w.row(name)
        return w, {name: (w.root / "focus" / name / "units.md").resolve() for name in names}

    def test_two_bad_rows_of_the_second_feature_are_both_named(self):
        w, units = self.world("a", "b")
        units["b"].write_text("| unit | state |\n|---|---|\n| U1 |\n| U2 | running |\n| U3 | |\n", encoding="utf-8")
        want = "".join("oversee_check: the row at line %d of %s is too short or has no state\n" % (n, units["b"]) for n in (3, 5))
        self.assertEqual(w.check(), (2, "", want))
        self.assertEqual(w.start("a"), (2, "", want))         # a start of the other feature is still refused

    def test_no_feature_or_table_hides_the_bad_rows_of_a_later_one(self):
        w, units = self.world("a", "b", "c", "d")
        w.rows[3] = w.rows[3].replace("| offered |", "| done |")
        units["a"].write_text("| unit | note |\n|---|---|\n| U1 | x |\n\n| unit | state |\n|---|---|\n| U2 |\n", encoding="utf-8")
        units["b"].unlink()
        units["b"].mkdir()
        (units["c"].parent / "charter.md").unlink()
        for name in "cd":
            units[name].write_text("| unit | state |\n|---|---|\n| U1 |\n", encoding="utf-8")
        code, out, err = w.check()
        self.assertEqual((code, out), (2, "wait of c: cannot read %s: it is not there, and no charter.md either\n"
                                       % (units["c"].parent / "next.md")))
        lines = err.splitlines()
        self.assertEqual(len(lines), 6, err)
        self.assertEqual(lines[0], "oversee_check: %s has a table with no state column (line 1)" % units["a"])
        self.assertIn("line 7 of %s " % units["a"], lines[1])
        self.assertIn("cannot read units file %s" % units["b"], lines[2])
        self.assertIn("cannot read charter", lines[3])
        self.assertIn("line 3 of %s " % units["c"], lines[4])
        self.assertIn("line 3 of %s " % units["d"], lines[5])

    def bad(self, path, *numbers):
        return "".join("oversee_check: the row at line %d of %s is too short or has no state\n" % (n, path) for n in numbers)

    def test_a_bad_row_of_the_portfolio_hides_no_bad_row_of_a_units_file(self):
        w, units = self.world("a", "b")
        whole = w.rows[0]
        for name in "ab":
            units[name].write_text("| unit | state |\n|---|---|\n| U1 |\n| U2 | |\n", encoding="utf-8")
        for row, count in ((whole.replace("| offered |", "| x | offered |"), 11), ("| a | focus/a |", 2)):
            with self.subTest(count=count):
                w.rows[0] = row
                cells = "oversee_check: row a: has %d cells, expected 10\n" % count
                self.assertEqual(w.check(), (2, "", self.bad(units["b"], 3, 4) + cells + self.bad(units["a"], 3, 4)))
                both, w.rows = w.rows, w.rows[:1]              # alone: the exit is that of the portfolio's row
                self.assertEqual(w.check(), (1, "", cells + self.bad(units["a"], 3, 4)))
                w.rows = both
        (w.root / "units.md").write_text("| unit | state |\n|---|---|\n| U1 |\n", encoding="utf-8")     # of no feature
        for row, count in (("| a |", 1), ("| a | |", 2), ("| a | component:demo/a |", 2)):      # no folder to look at
            with self.subTest(row=row):
                w.rows[0] = row
                code, _, err = w.check()
                self.assertEqual((code, err), (2, self.bad(units["b"], 3, 4) + "oversee_check: row a: has %d cells, expected 10\n" % count))

    @mock.patch.object(oversee_check, "int", short_int, create=True)
    def test_a_number_too_long_is_a_bad_row_and_loses_no_line(self):
        w, units = self.world("a", "b")
        cap = "oversee_check: row b: cap has too many digits\n"
        w.rows = []
        w.row("a")
        w.row("b", cap=LONG)
        self.assertEqual(w.check(), (1, "", cap))
        units["a"].write_text("| unit | state |\n|---|---|\n| U1 |\n", encoding="utf-8")
        self.assertEqual(w.check(), (2, "", self.bad(units["a"], 3) + cap))
        w.rows = []
        w.row("a")
        w.row("b", state="offered (try %s)" % LONG)
        tries = "oversee_check: row b: the try number has too many digits\n"
        self.assertEqual(w.check(), (2, "", self.bad(units["a"], 3) + tries))
        w.rows.reverse()                                       # the first of them decides, as when the tool stopped there
        self.assertEqual(w.check(), (1, "", tries + self.bad(units["a"], 3)))

    @mock.patch.object(oversee_check, "int", short_int, create=True)
    def test_a_number_too_long_in_the_charter_or_the_head_is_a_problem_too(self):
        w = World(self)
        w.feature("a", charter_cap=LONG)
        w.row("a")
        folder = (w.root / "focus" / "a").resolve()
        cap = "oversee_check: charter %s: the cap at line %%d has too many digits\n" % (folder / "charter.md")
        self.assertEqual(w.check(), (1, "", cap % 5))
        (folder / "units.md").write_text("| unit | state |\n|---|---|\n| U1 |\n", encoding="utf-8")
        self.assertEqual(w.check(), (1, "", cap % 5 + self.bad(folder / "units.md", 3)))
        (folder / "charter.md").write_text("- Agora:\nMost units running at once: %s\n" % LONG, encoding="utf-8")
        code, out, err = w.check()
        self.assertEqual((code, out, err.splitlines(True)[1:]), (2, "", [cap % 2, self.bad(folder / "units.md", 3)]))
        self.assertIn("charter.md: line 1 is an `Agora:` line with no value", err.splitlines()[0])
        w = World(self)
        w.feature("a")
        w.row("a")
        self.assertEqual(w.check(leads=LONG, units=LONG),
                         (1, "", "".join("oversee_check: head line `%s:` has too many digits\n" % key for key in ("leads", "units"))))

    def test_a_number_that_converts_is_accepted_at_any_length(self):
        for number in ("9" * 18, "9" * 19, "9" * 4300, "0" * 4299 + "1"):
            with self.subTest(digits=len(number)):
                w = World(self)
                w.feature("a", cap=number)
                w.row("a", cap=number, state="offered (try %s1)" % number[:-1])
                self.assertEqual(w.check(units=number, leads=number)[::2], (0, ""))
                self.assertEqual(w.start("a", units=number, leads=number)[::2], (0, ""))

    def test_line_numbers_are_those_of_an_editor(self):
        w, units = self.world("a")
        for end in ("\n", "\r\n", "\r"):
            with self.subTest(end=end):
                text = end.join(("a\x0cb\u2028c\x0b\x85\x1c", "", "| unit | state |", "|---|---|", "| U1 |", ""))
                units["a"].write_bytes(text.encode("utf-8"))
                self.assertEqual(w.check(), (2, "", self.bad(units["a"], 5)))
        units["a"].unlink()
        charter = units["a"].parent / "charter.md"
        charter.write_bytes(b"a\x0cb\n- Agora:\n")
        self.assertIn("charter.md: line 2 is", w.check()[2])
        charter.write_bytes(b"- Most units running at once: 1\n")
        w.rows = ["|" + row.split("|", 2)[0] + " |" + row.split("|", 2)[2] for row in w.rows]       # a row with no name
        path = Path(w.write())
        path.write_bytes(b"\x0cx\x0c" + path.read_bytes())
        self.assertIn("row line 9: feature is empty", run_tool("--portfolio", str(path))[2])


class SameAsBaseTests(unittest.TestCase):
    """What a file means and the exit code are those of BASE; only the printed lines are more."""
    UNITS = "| unit | state |\n|---|---|\n"
    BAD = UNITS + "| U1 |\n"
    CAP = "- Most units running at once: "
    AGORA = "- Agora: http://localhost"
    START = ("--start", "a", "--offered-at", "T1")

    # name: (exit code, or two: with a limit of digits and without one; what is changed in a good portfolio of a and b)
    #   units_a, units_b, charter_a: the text of the file; row_a: other cells of the row; rows: the whole table;
    #   head: the text above the table; argv: more arguments; do: a call with the folder of a
    CASES = {
        "good": (0, {}),
        "good start": (0, dict(argv=START)),
        "start: load": (3, dict(argv=START + ("--load", "9"))),
        "start: Agora down": (3, dict(argv=START + ("--agora", "down"))),
        "start: no hand-over": (3, dict(argv=START, row_a=dict(handover="none"))),
        "start: it runs": (3, dict(argv=START, row_a=dict(state="running"))),
        "start: no lead free": (3, dict(argv=START, head="leads: 0\nunits: 4\nload: 4\n")),
        "start: no unit free": (3, dict(argv=START, head="leads: 3\nunits: 0\nload: 4\n")),
        "start: no such row": (2, dict(argv=("--start", "x", "--offered-at", "T1"))),
        "start: no --offered-at": (2, dict(argv=("--start", "a"))),
        "start: a bad row of the other": (2, dict(argv=START, units_b=BAD)),
        "units: short row": (2, dict(units_a=BAD)),
        "units: no state": (2, dict(units_a=UNITS + "| U1 | |\n")),
        "units: no state column": (2, dict(units_a="| unit | note |\n|---|---|\n| U1 | x |\n")),
        "units: two state columns": (2, dict(units_a="| state | state |\n|---|---|\n| done | done |\n")),
        "units: BOM": (2, dict(units_a="\ufeff" + UNITS)),
        "units: BOM and a line": (0, dict(units_a="\ufeff\n" + UNITS + "| U1 | running |\n")),
        "units: a row behind a form feed": (2, dict(units_a=UNITS + "| U1 | done |\x0c| U2 | |\n")),
        "units: rows behind other line ends": (0, dict(units_a=UNITS + "| U1 | done |\x0b| U2 | running |\u2028| U3 | review |\r| U4 | done |\x85")),
        "units: a table behind a form feed": (0, dict(units_a="# Units\x0c" + UNITS + "| U1 | running |\n")),
        "units: none": (0, dict(do=lambda a: (a / "units.md").unlink())),
        "units: a folder": (2, dict(do=lambda a: ((a / "units.md").unlink(), (a / "units.md").mkdir()))),
        "units: a link to nothing": (2, dict(do=lambda a: ((a / "units.md").unlink(), (a / "units.md").symlink_to("x")))),
        "units: no UTF-8": (2, dict(do=lambda a: (a / "units.md").write_bytes(b"\xff"))),
        "charter: none": (2, dict(do=lambda a: (a / "charter.md").unlink())),
        "charter: Agora with no value": (2, dict(charter_a="- Agora:\n")),
        "charter: no cap named": (0, dict(charter_a=CAP + "one\n")),
        "charter: another cap": (1, dict(charter_a=CAP + "2\n")),
        "charter: a second cap": (0, dict(charter_a=CAP + "1\n" + CAP + LONG + "\n")),
        "charter: BOM and Agora": (0, dict(charter_a="\ufeff" + AGORA + "\n", row_a=dict(handover="none"), argv=START)),
        "charter: BOM and cap": (0, dict(charter_a="\ufeff" + CAP + "2\n")),
        "charter: Agora behind a form feed": (3, dict(charter_a="# Limits\x0c" + AGORA + "\n", row_a=dict(handover="none"), argv=START)),
        "charter: empty Agora behind a form feed": (2, dict(charter_a="# Limits\x0c- Agora:\n")),
        "charter: Agora before a form feed": (2, dict(charter_a="- Agora:\x0chttp://localhost\n")),
        "charter: cap behind U+2028": (1, dict(charter_a="# Limits\u2028" + CAP + "2\n")),
        "row: wrong cap cell": (1, dict(row_a=dict(cap="x"))),
        "row: unknown state": (1, dict(row_a=dict(state="asleep"))),
        "row: scope": (1, dict(row_a=dict(scope="demo/a"))),
        "row: empty session": (1, dict(row_a=dict(session=""))),
        "row: no such folder": (1, dict(row_a=dict(folder="focus/x"))),
        "row: a folder with a NUL": (1, dict(row_a=dict(folder="focus/\0"))),
        "row: a file for a folder": (1, dict(row_a=dict(folder="portfolio.md"))),
        "row: empty folder": (1, dict(row_a=dict(folder=""))),
        "row: twice": (1, dict(rows=("a", "a"))),
        "row: two cells": (1, dict(rows=("| a | focus/a |", "b"))),
        "row: two cells, bad units": (1, dict(rows=("| a | focus/a |", "b"), units_a=BAD)),
        "row: two cells, units a folder": (1, dict(rows=("| a | focus/a |", "b"),
                                                   do=lambda a: ((a / "units.md").unlink(), (a / "units.md").mkdir()))),
        "row: two cells, bad units of the other": (2, dict(rows=("| a | focus/a |", "b"), units_a=BAD, units_b=BAD)),
        "row: bad, then bad units": (2, dict(row_a=dict(state="asleep"), units_b=BAD)),
        "head: no leads": (1, dict(head="units: 4\nload: 4\n")),
        "head: BOM": (1, dict(head="\ufeffleads: 3\nunits: 4\nload: 4\n")),
        "head: form feeds": (0, dict(head="leads: 3\x0cunits: 4\x0bload: 4\u2029")),
        "head: no table": (1, dict(rows=(), table="")),
        "head: another table": (1, dict(table="| feature | state |\n|---|---|\n")),
        "count: over units": (1, dict(row_a=dict(state="running"), head="leads: 3\nunits: 0\nload: 4\n")),
        "count: over leads": (1, dict(row_a=dict(state="running"), head="leads: 0\nunits: 4\nload: 4\n")),
        "number: 19 digits": (0, dict(row_a=dict(cap="0" * 18 + "1", state="offered (try %s)" % ("9" * 19)), argv=START,
                                      head="leads: %s\nunits: %s\nload: 4\n" % ("9" * 19, "9" * 19))),
        "number: a charter's 19 digits": (0, dict(charter_a=CAP + "0" * 18 + "1\n")),
        "number: long cap": (1, dict(row_a=dict(cap=LONG))),
        "number: long try": ((1, 0), dict(row_a=dict(state="offered (try %s)" % LONG))),
        "number: long head": ((1, 0), dict(head="leads: %s\nunits: 4\nload: 4\n" % LONG)),
        "number: long load": (0, dict(head="leads: 3\nunits: 4\nload: %s\n" % LONG)),
        "number: long head, bad units": (2, dict(head="leads: %s\nunits: 4\nload: 4\n" % LONG, units_a=BAD)),
        "number: long charter cap": (1, dict(charter_a=CAP + LONG + "\n")),
        "number: long charter cap, bad units": ((1, 2), dict(charter_a=CAP + LONG + "\n", units_a=BAD)),
        "number: long charter cap, then empty Agora": ((1, 2), dict(charter_a=CAP + LONG + "\n- Agora:\n")),
        "number: empty Agora, then long charter cap": (2, dict(charter_a="- Agora:\n" + CAP + LONG + "\n")),
        "number: long cap, then bad units": ((1, 2), dict(row_a=dict(cap=LONG), units_b=BAD)),
        "number: bad units, then long cap": (2, dict(units_a=BAD, row_b=dict(cap=LONG))),
        "waits": (0, dict(do=lambda a: (a / "next.md").write_text("Running agents:\n- a1\n", encoding="utf-8"))),
    }

    def argv(self, change):
        w = World(self)
        for name in "ab":
            w.feature(name)
            w.row(name, **change.get("row_" + name, {}))
            for part in ("units", "charter"):
                text = change.get("%s_%s" % (part, name))
                if text is not None:
                    (w.root / "focus" / name / (part + ".md")).write_bytes(text.encode("utf-8"))
        change.get("do", lambda a: None)(w.root / "focus" / "a")
        rows = [dict(zip("ab", w.rows)).get(row, row) for row in change.get("rows", "ab")]
        text = change.get("head", "leads: 3\nunits: 4\nload: 4\n") + "\n" + change.get("table", HEADER) + "\n".join(rows) + "\n"
        w.portfolio.write_bytes(text.encode("utf-8"))
        argv = ["--portfolio", str(w.portfolio)] + list(change.get("argv", ()))
        return argv if "--load" in argv else argv + ["--load", "1"]

    def test_each_case_has_its_exit_code(self):
        for name, (want, change) in self.CASES.items():
            with self.subTest(name=name):
                want = want if isinstance(want, int) else want[0 if LIMIT else 1]
                code, out, err = run_tool(*self.argv(change))
                self.assertEqual(code, want, out + err[:300])
                self.assertEqual(bool(err), code in (1, 2))

    def test_the_base_gives_the_same_exit_code_and_answer(self):
        shown = subprocess.run(["git", "-C", str(ROOT), "show", BASE + ":tools/oversee_check.py"],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if shown.returncode:
            self.skipTest("the commit %s is not in this copy" % BASE)
        base = types.ModuleType("base_oversee_check")
        base.__file__ = oversee_check.__file__
        exec(compile(shown.stdout, "base_oversee_check", "exec"), base.__dict__)
        for name, (_, change) in self.CASES.items():
            with self.subTest(name=name):
                argv, out = self.argv(change), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    try:
                        want = base.main(argv)
                    except ValueError:         # a number too long: Python prints a traceback and ends with 1
                        want = 1
                code, answer, _ = run_tool(*argv)
                answer = "".join(line for line in answer.splitlines(True) if not line.startswith("wait of "))
                self.assertEqual((code, answer), (want, out.getvalue()))      # the answer counts the rows, units and leads


class WaitTests(unittest.TestCase):
    """The lines of waits.py beside each answer."""
    AGENT = "a1 - U1 - waits on: report - result lands in: r.md"

    def world(self, *names, **more):
        w = World(self)
        for name in names:
            w.feature(name, **more)
            w.row(name)
        return w

    def put(self, w, name, deadline=None):
        """A next.md with one agent; returns the line that is printed for it."""
        folder = w.root.resolve() / "focus" / name
        folder.mkdir(parents=True, exist_ok=True)
        text = self.AGENT + (" - deadline: " + deadline if deadline else "")
        (folder / "next.md").write_text("Running agents:\n- %s\n" % text, encoding="utf-8")
        return "wait of %s: %s: next.md line 2: %s: %s" % (
            name, folder, "late since " + deadline if deadline else "no deadline", text)

    def waiting(self, out):
        return [line for line in out.splitlines() if line.startswith("wait of ")]

    def test_the_lines_change_no_exit_code_and_no_answer(self):
        w = self.world("a", "b")
        check, start = w.check(), w.start("a")
        self.assertEqual((check[0], start[0]), (0, 0))
        lines = [self.put(w, "a"), self.put(w, "b", "2026-03-04 12:00")]      # the second: exactly now
        more = "\n".join(lines) + "\n"
        self.assertEqual(w.check(), (0, check[1] + more, ""))
        self.assertEqual(w.start("a"), (0, start[1] + more, ""))
        self.put(w, "a", "2026-03-04 12:01")
        self.assertEqual(self.waiting(w.check()[1]), lines[1:])

    def test_a_next_md_that_cannot_be_read_is_a_line_too(self):
        w = self.world("a", "b")
        answer = w.check()[1]
        (w.root / "focus" / "a" / "next.md").mkdir()
        (w.root / "focus" / "b" / "log.md").write_text("x", encoding="utf-8")
        focus = w.root.resolve() / "focus"
        self.assertEqual(w.check(), (0, answer + "wait of a: cannot read %s: not a regular file\n" % (focus / "a" / "next.md")
                                     + "wait of b: cannot read %s: it is not there, and log.md is: the work has begun\n"
                                     % (focus / "b" / "next.md"), ""))

    def test_each_kind_of_line_and_the_other_form_are_shown(self):
        w = self.world("a")
        answer = w.check()[1]
        path = w.root.resolve() / "focus" / "a" / "next.md"
        wait = "Wait: the owner - since: 2026-03-01 09:00 - deadline: %s - then: ask"
        head = "wait of a: %s: next.md" % path.parent
        for text, want in ((self.AGENT + " - deadline: tomorrow", "deadline cannot be read"), (wait % "soon", "deadline cannot be read"),
                           (wait % "2026-03-04 11:59", "late since 2026-03-04 11:59"), ("Wait: the owner", "no deadline")):
            with self.subTest(text=text):
                path.write_text("Running agents:\n- %s\n" % text, encoding="utf-8")
                self.assertEqual(w.check(), (0, answer + "%s line 2: %s: %s\n" % (head, want, text), ""))
        path.write_text("# Next: a\n", encoding="utf-8")                    # an old file: no exit code changes
        line = '%s: no "Running agents" part\n' % head
        self.assertEqual(w.check(), (0, answer + line, ""))
        code, out, err = w.start("a")
        self.assertEqual((code, self.waiting(out), err), (0, [line[:-1]], ""))

    def test_the_local_clock_is_used_when_no_time_is_given(self):
        w = self.world("a", "b")
        line = self.put(w, "a", "2026-03-04 11:00")            # late here, ahead in UTC
        self.put(w, "b", "2026-03-04 12:01")
        with mock.patch.object(oversee_check.datetime, "datetime", Clock):
            self.assertEqual(self.waiting(run_tool("--portfolio", w.write(), now=None)[1]), [line])

    def test_the_clock_is_read_once_and_goes_on(self):
        w = self.world("a", "b")
        line = self.put(w, "a", "2026-03-04 12:01")
        self.put(w, "b", "2026-03-04 12:03")
        for minute, want in ((0, []), (2, [line])):
            clock = mock.Mock(wraps=datetime.datetime)
            clock.now.return_value = datetime.datetime(2026, 3, 4, 12, minute)
            clock.strptime = datetime.datetime.strptime
            with self.subTest(minute=minute), mock.patch.object(oversee_check.datetime, "datetime", clock):
                self.assertEqual(self.waiting(run_tool("--portfolio", w.write(), now=None)[1]), want)
                clock.now.assert_called_once_with()          # no time zone: local time

    def test_a_wait_line_outside_the_agents_part_is_shown(self):
        w = self.world("a")
        answer = w.check()[1]
        path = w.root.resolve() / "focus" / "a" / "next.md"
        path.write_text("## Running agents\nnone\n\n## Next\n- a step\n- Wait: the owner - deadline: 2026-03-04 11:59\n", encoding="utf-8")
        self.assertEqual(w.check(), (0, answer + "wait of a: %s: next.md line 6: late since 2026-03-04 11:59: "
                                     "Wait: the owner - deadline: 2026-03-04 11:59\n" % path.parent, ""))

    def test_a_folder_named_by_two_rows_is_shown_once(self):
        w = self.world("a")
        w.row("b", folder="focus/../focus/a")
        w.row("c", folder="focus/../focus/main")
        lines = [self.put(w, "a"), self.put(w, "main")]
        (w.root / "focus" / "main" / "charter.md").write_text("x", encoding="utf-8")
        got = self.waiting(w.check()[1])
        self.assertEqual([lines[0], lines[1].replace("wait of main", "wait of c").replace("/focus/main:", "/focus/../focus/main:")], got)
        w.rows[0] = w.rows[0].replace("| offered |", "| done |")      # the live row still shows it
        self.assertEqual([line.split(":")[0] for line in self.waiting(w.check()[1])], ["wait of b", "wait of c"])

    def test_done_and_dead_rows_are_left_out_and_every_other_state_is_not(self):
        for state, shown in (("done", False), ("dead", False), ("offered", True), ("running", True), ("paused", True), ("halted", True),
                             ("starting (try 1, offered_at T1)", True), ("asleep", True)):
            with self.subTest(state=state):
                w = self.world("a")
                w.rows = []
                w.row("a", state=state)
                line = self.put(w, "a")
                self.assertEqual(self.waiting(w.check()[1]), [line] if shown else [])

    def test_the_main_sessions_own_folder_is_looked_at_if_it_is_there(self):
        w = self.world("a")
        self.assertEqual(self.waiting(w.check()[1]), [])
        line = self.put(w, "main")
        self.assertEqual(self.waiting(w.check()[1]), [line])
        w.feature("b")
        w.row("main", folder="focus/main")            # a row of that name: once, not twice
        self.assertEqual(self.waiting(w.check()[1]), [line])

    def test_they_appear_on_every_exit_where_the_rows_were_read(self):
        w = self.world("a", "b")
        lines = [self.put(w, "a"), self.put(w, "b")]
        for want, got in ((0, w.check()), (1, w.check(units="x")), (0, w.start("a")), (3, w.start("a", load="9")),
                          (2, w.start("gone")), (3, w.start("a", leads=0))):
            with self.subTest(want=want, got=got):
                self.assertEqual((got[0], self.waiting(got[1])), (want, lines))
        units = w.root / "focus" / "a" / "units.md"
        units.write_text("| unit | state |\n|---|---|\n| U1 |\n", encoding="utf-8")
        for got in (w.check(), w.start("b")):
            self.assertEqual((got[0], self.waiting(got[1])), (2, lines))
            self.assertEqual(got[1].splitlines(), lines)
        w.portfolio.unlink()
        self.assertEqual(run_tool("--portfolio", str(w.portfolio))[:2], (2, ""))

    def test_a_row_with_a_wrong_number_of_cells_still_has_its_waits(self):
        w = self.world("a")
        line = self.put(w, "a")
        w.rows = [w.rows[0].replace("| offered |", "| x | offered |")]
        code, out, _ = w.check()
        self.assertEqual((code, self.waiting(out)), (1, [line]))
        w.rows = [w.rows[0].replace("| offered |", "| done |"), "| b |", "| c | | x |"]
        self.assertEqual(self.waiting(w.check()[1]), [])

    def test_the_text_of_a_wait_breaks_no_stream(self):
        w = self.world("a")
        (w.root / "focus" / "a" / "next.md").write_text("Running agents:\n- \u0103\x1b[1m\n", encoding="utf-8")
        env = dict(os.environ, PYTHONIOENCODING="ascii")
        done = subprocess.run([sys.executable, "-B", str(ROOT / "tools" / "oversee_check.py"), "--portfolio", w.write(), "--load", "1"],
                              env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.assertIn(b"no deadline: \\u0103\\x1b[1m", done.stdout)


if __name__ == "__main__":
    unittest.main()
