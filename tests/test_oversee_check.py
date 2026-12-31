import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import oversee_check  # noqa: E402

HEADER = ("| feature | focus folder | scope | hand-over | lead | session | cap | budget | reported | state |\n"
          "|---|---|---|---|---|---|---|---|---|---|\n")
BUDGET = "tokens=1; unknown 0, pending 0; usd=0.01; unknown 0, pending 0"


def run_tool(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = oversee_check.main(list(argv))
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
        want = (2, "", "oversee_check: cannot read focus folder %s: PermissionError\n" % (focus.resolve() / "a"))
        self.assertEqual(w.check(), want)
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
        self.assertEqual((code, out), (2, ""))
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

    def test_agora_none_is_the_same_as_no_line(self):
        # Wrong versions: `none` counts as an address; only the small letters are read; the shorter `none` at the start of a value is enough.
        full = "- Agora: http://127.0.0.1:8080, demo, main, owner"
        cases = [((line,), True) for line in ("- Agora: none", "- Agora: None", "Agora:NONE", "  * agora:   none  ", "- Agora:\tnone\t")]
        cases += [(("- Agora: none", "- Agora: none"), True)]
        cases += [((line,), False) for line in ("- Agora: none.", "- Agora: `none`", "- Agora: none # later", "- Agora: none <!-- x -->",
                                                "- Agora: none, demo, main, owner", "- Agora: nonesuch", "- Agora: none none")]
        cases += [(("- Agora: none", full), False), ((full, "- Agora: none"), False)]
        for lines, without in cases:
            with self.subTest(lines=lines):
                w, _ = self.agora_world(*lines)
                w.rows = []
                w.row("a", handover="none")
                self.assertEqual(w.start("a")[0], 0 if without else 3)
                w.rows = []
                w.row("a", scope="", handover="", lead="", session="", budget="", reported="")
                code, _, err = w.start("a", offered_at="none")
                self.assertEqual((code, len(err.splitlines())), (0, 0) if without else (1, 6))
        w, _ = self.agora_world("- Agora: none", "- Agora:")
        code, out, err = w.check("--load", "1")
        self.assertEqual((code, out), (2, ""))
        self.assertRegex(err, r"\Aoversee_check: cannot judge charter .*charter\.md: line \d+ is an `Agora:` line with no value; [^\n]*\n\Z")
        w, _ = self.agora_world("- Agora: none")
        self.assertEqual(w.start("a")[0], 0)
        self.assertEqual(w.check("--start", "a", "--offered-at", "none", "--load", "1", "--agora", "down")[0], 3)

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
                self.assertEqual(self.units_text(head + row + "\n", 4),
                                 (2, "", "oversee_check: the row at line 4 of %s is too short or has no state\n" % self.units))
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
        self.assertEqual(self.units_text(one + "\n| unit | note |\n|---|---|\n| U2 | x |\n", 4),
                         (2, "", "oversee_check: %s has a table with no state column (line 5)\n" % self.units))

    def test_a_table_with_two_state_columns_is_refused(self):
        # Wrong version: the first one is read, and the doctor reads the last one.
        rule = "|---|---|---|\n"
        for head in ("| unit | state | state |\n", "| unit | State | STATE |\n"):
            for row in ("| U1 | merged | running |\n", "| U1 | running | merged |\n"):
                with self.subTest(head=head, row=row):
                    self.assertEqual(self.units_text(head + rule + row, 4),
                                     (2, "", "oversee_check: %s has a table with more than one state column (line 1)\n" % self.units))
        self.assertEqual(self.units_text("| unit | state | old state |\n" + rule + "| U1 | merged | running |\n", 0)[0], 0)

    BAD = "| unit | base | state |\n|---|---|---|\n| U1 | x |\n| U2 | x | running |\n| U3 | x | |\n"

    def features(self, **texts):
        """A portfolio with these features in order; the text is that of units.md."""
        w = World(self)
        for name, text in texts.items():
            w.feature(name, units=None)
            w.row(name)
            self.file(w, name).write_text(text, encoding="utf-8")
        return w

    @staticmethod
    def file(w, name, what="units.md"):
        return w.root.resolve() / "focus" / name / what

    def bad(self, w, name, end="", lines=(3, 5)):
        return ["oversee_check: the row at line %d of %s is too short or has no state%s" % (n, self.file(w, name), end) for n in lines]

    def stopped(self, got, lines):
        self.assertEqual((got[0], got[1], got[2].splitlines()), (2, "", lines))

    def test_each_bad_row_of_another_feature_is_named_with_its_file(self):
        # Wrong versions: the first one ends the run; the name of the file alone; a start of the other feature goes on.
        w = self.features(a="| unit | state |\n|---|---|\n| U1 | merged |\n", b=self.BAD)
        self.stopped(w.check("--load", "1"), self.bad(w, "b"))
        self.stopped(w.start("a"), self.bad(w, "b", "; it is in the file of feature b, not of a: the start is refused"))
        self.stopped(w.start("b"), self.bad(w, "b"))
        self.stopped(w.start("zz"), self.bad(w, "b", "; it is in the file of feature b, not of zz: the start is refused"))
        w.rows[0] = w.rows[0].replace("offered", "odd")          # an exit 1 elsewhere waits, as before
        self.stopped(w.check("--load", "1"), self.bad(w, "b"))

    def test_a_row_of_another_feature_that_holds_a_state_and_lacks_the_next_column_refuses_the_start(self):
        # Wrong version: a row is long enough once it reaches the state column.
        text = "| unit | state | wait |\n|---|---|---|\n| U1 | merged |%s\n"
        w = self.features(a="| unit | state |\n|---|---|\n| U1 | merged |\n", b=text % "")
        self.stopped(w.start("a"), self.bad(w, "b", "; it is in the file of feature b, not of a: the start is refused", lines=(3,)))
        self.file(w, "b").write_text(text % " none |", encoding="utf-8")
        self.assertEqual(w.start("a"), (0, "ok: start a; write state: starting (try 1, offered_at T1)\n", ""))

    def test_bad_rows_of_several_features_are_named_in_the_order_of_the_portfolio(self):
        # Wrong versions: sorted by name; the feature to be started first.
        w = self.features(b=self.BAD, a=self.BAD)
        self.stopped(w.start("a"), self.bad(w, "b", "; it is in the file of feature b, not of a: the start is refused") + self.bad(w, "a"))

    def test_bad_tables_are_named_each_and_their_rows_only_if_surely_short(self):
        # Wrong versions: the first table ends the run; a table with three state columns hides its short row.
        w = self.features(a="| unit | n |\n|---|---|\n| U1 |\n\n| unit | state | state | state |\n|---|---|---|---|\n| U1 |\n"
                            "| U2 | running |\n\n" + self.BAD)
        tables = ["oversee_check: %s has a table with %s state column (line %d)" % (self.file(w, "a"), kind, line)     # a path can hold a `%`
                  for kind, line in (("no", 1), ("more than one", 5))]
        self.stopped(w.check("--load", "1"), tables + self.bad(w, "a", lines=(7, 12, 14)))

    def test_another_reason_for_exit_2_hides_no_bad_row(self):
        # Wrong version: the first file that cannot be read ends the run.
        w = self.features(a=self.BAD, b=self.BAD, c="", d=self.BAD)
        self.file(w, "a", "charter.md").unlink()
        self.file(w, "b", "charter.md").write_text("- Agora:\n", encoding="utf-8")
        self.file(w, "c").unlink()
        self.file(w, "c").mkdir()
        code, out, err = w.check("--load", "1")
        lines = err.splitlines()
        self.assertEqual((code, out, len(lines)), (2, "", 9))
        self.assertIn("cannot read charter %s: " % self.file(w, "a", "charter.md"), lines[0])
        self.assertIn("cannot judge charter %s: line 1 " % self.file(w, "b", "charter.md"), lines[3])
        self.assertIn("cannot read units file %s: not a regular file" % self.file(w, "c"), lines[6])
        self.assertEqual(lines[1:3] + lines[4:6] + lines[7:], self.bad(w, "a") + self.bad(w, "b") + self.bad(w, "d"))

    def test_a_portfolio_row_of_another_length_keeps_its_exit_1(self):
        # Wrong version of the help: each units.md is read. The one behind such a row is not, as docs/not-verified.md says.
        self.assertIn("Each bad row or table of each units.md that a portfolio row with the right number of cells names is named in one run,",
                      " ".join(oversee_check.__doc__.split()))
        w = self.features(a=self.BAD)
        w.rows = ["| a | focus/a | x |"]
        self.assertEqual(w.check("--load", "1"), (1, "", "oversee_check: row a: has 3 cells, expected 10\n"))

    @unittest.skipUnless(hasattr(sys, "set_int_max_str_digits"), "this Python reads a number of any length")
    def test_a_number_too_long_behind_a_bad_row_keeps_exit_2(self):
        self.addCleanup(sys.set_int_max_str_digits, sys.get_int_max_str_digits())
        sys.set_int_max_str_digits(4300)                # the default; -X or the environment can set another
        w = self.features(a=self.BAD, b="")
        w.rows[1] = w.rows[1].replace("| 1 |", "| %s |" % ("9" * 5000))
        self.stopped(w.check("--load", "1"), self.bad(w, "a"))
        w.rows.reverse()
        self.assertRaises(ValueError, w.check, "--load", "1")          # not repaired: docs/not-verified.md

    def test_a_folder_of_two_rows_is_named_once(self):
        # Wrong version: each row of the portfolio names the bad rows again, or calls the own file another feature's.
        w = self.features(a=self.BAD)
        w.row("b", folder="./focus/../focus/a")
        self.stopped(w.check("--load", "1"), self.bad(w, "a"))
        self.stopped(w.start("b"), self.bad(w, "a"))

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


if __name__ == "__main__":
    unittest.main()
