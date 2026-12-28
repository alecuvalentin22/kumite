import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import focus_check  # noqa: E402

SHA64 = "a" * 64
FULL = "0123456789abcdef0123456789abcdef01234567"


def intent(unit, run, at, files, stop):
    return "- Intent: %s | run: %s | at: %s | files: %s | stop: %s" % (unit, run, at, files, stop)


def entry(n, *fields):
    return "## %d - 2026-12-23 10:%02d\n\n%s\n" % (n, n, "\n".join(fields))


LOG = [
    # 1-2: the first worktree, copied from the scratch folder
    entry(1, intent("lead", "git worktree add ../wt/L -b feat 1a2b3c4", "../repo@1a2b3c4", "../wt/L/",
                    "worktree exists"), "- Copied from: start.md"),
    entry(2, "- Result: pass - worktree made | new files: as listed (intent 1)", "- Copied from: start.md",
          intent("U1", "agent implementer", "../wt/U1@1a2b3c4", "src/a.py, intents/U1-1.md",
                 "the answer is complete in its skill's form")),
    # 3-5: a read-only dispatch with no record, closed before the first one
    entry(3, "- Result: running - start U1 (intent 2)", "- Id: agent a1",
          intent("U2", "agent reviewer", "../wt/U1@1a2b3c4", "answers/U2.txt, answers/U2.txt.exit",
                 "the answer is complete in its skill's form")),
    # 4-6: they also hold the reviews of the shas that the merges of the tests name (K6)
    entry(4, "- Result: running - start U2 (intent 3)", "- Id: agent a2", "- Commit: abcdef1",
          "- Reviews: model-a: PASS, nothing"),
    entry(5, "- Result: pass - U2 reviewed | new files: as listed (intent 3)", "- Commit: " + SHA64,
          "- Reviews: model-a: PASS, nothing",
          intent("U3", "agent implementer", "../wt/U3@1a2b3c4", "src/c.py, intents/U3-1.md",
                 "the answer is complete in its skill's form")),
    entry(6, "- Result: running - start U3 (intent 5)", "- Id: agent a3", "- Commit: " + FULL,
          "- Reviews: model-a: PASS, nothing"),
    # 7: U1 ends with a commit; a merge Intent that names a sha
    entry(7, "- Done: U1", "- Commit: " + FULL, "- Result: pass - U1 done | new files: as listed (intent 2)",
          intent("lead", "git merge " + FULL, "../repo@1a2b3c4", "diff 1a2b3c4.." + FULL[:7], "merge done")),
    # 8: U3 was interrupted and left no record
    entry(8, "- Commit: none", "- Result: interrupted: U3 stopped, no record | new files: as listed (intent 5)",
          intent("U4", "agent runner", "../wt/U4@1a2b3c4", "intents/U4-1.md, out/",
                 "the answer is complete in its skill's form")),
    entry(9, "- Result: running - start U4 (intent 8)", "- Id: agent a4"),
    entry(10, "- Commit: " + FULL[::-1], "- Result: pass - merged | new files: as listed (intent 7)",
          intent("U5", "agent author", "../wt/U5@1a2b3c4", "intents/U5-1.md",
                 "the answer is complete in its skill's form")),
    entry(11, "- Result: running - start U5 (intent 10)", "- Id: agent a5"),
    # 12: U4 ended normally, no commit, no record
    entry(12, "- Result: pass - no actions, U4 had nothing to run | new files: as listed (intent 8)",
          intent("lead", "write HANDED-BACK", "focus@0123abc", "HANDED-BACK", "marker written")),
    # 13-14: the next lead renames the marker
    entry(13, "- Done: correction entry, nothing written after the hand-back",
          intent("lead", "mv HANDED-BACK HANDED-BACK.12", "focus@0123abc", "HANDED-BACK.12", "renamed")),
    entry(14, "- Result: pass - renamed | new files: as listed (intent 13)"),
    entry(15, "- Commit: " + "f" * 40, "- Result: unknown (found, not reviewed)",
          intent("S1", "agent reviewer", "scratch/pinned@sha256:" + SHA64, "answers/S1.txt, answers/S1.txt.exit",
                 "the answer is complete in its skill's form")),
]

RECORDS = {
    "U1-1.md": "I1 | run: pytest | at: ../wt/U1@1a2b3c4 | files: none | stop: exit\n"
               "R1 | pass | new files: as listed\n"
               "I2 | run: git commit | at: ../wt/U1@1a2b3c4 | files: .git | stop: commit\n"
               "R2 | done | new files: as listed\n",
    "U3-1.md": "no record: died before its first action\n",
    "U5-1.md": "I1 | run: git status | at: ../wt/U5@1a2b3c4 | files: none | stop: exit\n",
}

MARKER = ("time: 2026-12-23 10:30\nlast log entry: 12\nlog.md: 30 lines, sha256 " + SHA64 + "\n"
          "running agents:\n- a5\n"
          "Result: handed back | new files: as listed (intent 12)\n")

def next_text(log):
    """The `next.md` the lead would write for the last Intent of the log."""
    last = None
    for e in focus_check.parse_log("".join(log)):
        if e.get("Intent"):
            last = (e.number, e.first("Intent"))
    return "# Next: f\n\nIntent: %d %s\n" % last


def build(folder, log=LOG, records=RECORDS, marker=MARKER, marker_name="HANDED-BACK.12", charter=True,
          next_md=None):
    folder = Path(folder)
    (folder / "intents").mkdir(parents=True, exist_ok=True)
    (folder / "log.md").write_text("# Log: f\n\n" + "\n".join(log), encoding="utf-8")
    (folder / "next.md").write_text(next_md if next_md is not None else next_text(log), encoding="utf-8")
    if charter:
        (folder / "charter.md").write_text("# Charter: f\n", encoding="utf-8")
    for name, text in records.items():
        (folder / "intents" / name).write_text(text, encoding="utf-8")
    if marker is not None:
        (folder / marker_name).write_text(marker, encoding="utf-8")
    return folder


def sub(log, number, old, new):
    """The log with `old` replaced by `new` inside entry `number` only."""
    out = []
    for i, text in enumerate(log, 1):
        if i == number:
            assert old in text, (number, old)
            text = text.replace(old, new)
        out.append(text)
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="focus-check-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def check(self, **kw):
        folder = build(self.tmp, **kw)
        checker = focus_check.Checker(folder)
        checker.run()
        return checker.failures

    def assertOnly(self, failures, check):
        self.assertTrue(failures, "expected a failure")
        wrong = [f for f in failures if not f.startswith(check + " ")]
        self.assertEqual(wrong, [], failures)


class PassingSample(Base):
    def test_sample_passes(self):
        self.assertEqual(self.check(), [])

    def test_open_intents_are_printed(self):
        folder = build(self.tmp)
        checker = focus_check.Checker(folder)
        checker.run()
        self.assertEqual([l.split(":")[1].strip() for l in checker.opened], ["intent 10", "intent 15"])

    def test_cli_exit_zero(self):
        folder = build(self.tmp)
        proc = subprocess.run([sys.executable, str(ROOT / "tools" / "focus_check.py"), str(folder)],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("focus_check: ok", proc.stdout)

    def test_entries_before_the_first_intent_are_not_checked(self):
        old = "## 1 - old\n\n- Id: agent x\n- Commit: " + FULL + "\n- Result: pass - old style\n"
        log = [old] + [re.sub(r"^## (\d+)", lambda m: "## %d" % (int(m.group(1)) + 1), t, flags=re.M)
                       for t in LOG]
        log = [re.sub(r"\(intent (\d+)\)", lambda m: "(intent %d)" % (int(m.group(1)) + 1), t) for t in log]
        marker = MARKER.replace("(intent 12)", "(intent 13)").replace("last log entry: 12", "last log entry: 13")
        self.assertEqual(self.check(log=log, marker=marker, marker_name="HANDED-BACK.13"), [])

    def test_a_pipe_inside_run_is_part_of_run(self):
        log = sub(LOG, 1, "git worktree add ../wt/L -b feat 1a2b3c4",
                  "git worktree add ../wt/L -b feat 1a2b3c4 | tee x.log")
        self.assertEqual(self.check(log=log), [])

    def test_numbered_list_log_style(self):
        log = ["1. 2026-12-23 10:00 " + intent("lead", "make x", "../r@abcdef1", "x", "done").lstrip("- ") + "\n"
               "- Intent: lead | run: make x | at: ../r@abcdef1 | files: x | stop: done\n",
               "2. 2026-12-23 10:01 done\n- Result: pass | new files: as listed (intent 1)\n"]
        folder = build(self.tmp, log=log, records={}, marker=None)
        checker = focus_check.Checker(folder)
        checker.run()
        self.assertEqual(checker.failures, [])

    def test_numbered_list_inside_a_hash_entry_is_not_an_entry(self):
        log = sub(LOG, 5, "- Result: pass - U2 reviewed", "1. a note line\n- Result: pass - U2 reviewed")
        self.assertEqual(self.check(log=log), [])

    def test_hash_heading_inside_a_numbered_log_is_not_an_entry(self):
        log = ["1. 2026-12-23 10:00 make x\n"
               "- Intent: lead | run: make x | at: ../r@abcdef1 | files: x | stop: done\n",
               "## 2026 notes\n\nfree text\n",
               "2. 2026-12-23 10:01 done\n- Result: pass | new files: undeclared: y.txt (intent 1)\n"]
        folder = build(self.tmp, log=log, records={}, marker=None)
        checker = focus_check.Checker(folder)
        checker.run()
        self.assertOnly(checker.failures, "K3")

    def check_bare(self, log):
        folder = build(self.tmp, log=log, records={}, marker=None, charter=False, next_md="")
        checker = focus_check.Checker(folder)
        checker.run()
        return checker.failures

    def test_dashed_hash_heading_inside_a_numbered_log_is_not_an_entry(self):
        log = ["1. 2026-12-23 10:00 make x\n"
               "- Intent: lead | run: make x | at: ../r@abcdef1 | files: x | stop: done\n",
               "## 2026 - notes\n\nfree text\n",
               "2. 2026-12-23 10:01 done\n- Result: pass | new files: undeclared: y.txt (intent 1)\n"]
        self.assertEqual(self.check_bare(log),
                         ["K3 log.md entry 2: intent 1: undeclared files, no later `- Handled: intent 1`"])

    def test_the_hash_form_is_kept_when_it_holds_an_intent(self):
        i = intent("lead", "make x", "../r@abcdef1", "x", "done")
        self.assertEqual(self.check_bare([entry(1, "1. note", i), entry(2, "2. note", i),
                                          entry(3, "- Result: pass | new files: as listed (intent 2)")]), [])
        failures = self.check_bare([entry(1, "1. note", i, "2. note", i)])
        self.assertOnly(failures, "K1")
        self.assertIn("more than one", failures[0])
        limit = ["## 2 - notes\n",
                 "1. 2026-12-23 10:00 make x\n"
                 "- Intent: lead | run: make x | at: ../r@abcdef1 | files: x | stop: done\n",
                 "## 3 - notes\n",
                 "2. 2026-12-23 10:01 done\n- Result: pass | new files: as listed (intent 2)\n"]
        self.assertEqual(self.check_bare(limit), [])

    def test_an_intent_above_the_first_entry_fails(self):
        log = ["1. 2026-12-23 10:00 make x\n"
               "- Intent: lead | run: make x | at: ../r@abcdef1 | files: x | stop: done\n",
               "2. 2026-12-23 10:01 done\n- Result: pass | new files: undeclared: y.txt (intent 1)\n",
               entry(3, intent("lead", "make x", "../r@abcdef1", "x", "done"))]
        failures = self.check_bare(log)
        self.assertOnly(failures, "K1")
        self.assertEqual(len(failures), 1, failures)
        self.assertIn("log.md line 4", failures[0])
        self.assertIn("outside every entry", failures[0])

    def test_numbered_note_before_the_first_hash_entry_is_not_an_entry(self):
        self.assertEqual(self.check(log=["1. Read the charter\n\n"] + LOG), [])


class K1Form(Base):
    def test_empty_stop(self):
        failures = self.check(log=sub(LOG, 1, "| stop: worktree exists", "| stop: "))
        self.assertOnly(failures, "K1")
        self.assertIn("`stop:` is empty", failures[0])

    def test_missing_part(self):
        failures = self.check(log=sub(LOG, 7, " | files: diff 1a2b3c4.." + FULL[:7], ""))
        self.assertOnly(failures, "K1")

    def test_parts_out_of_order(self):
        failures = self.check(log=sub(LOG, 1, "at: ../repo@1a2b3c4 | files: ../wt/L/",
                                      "files: ../wt/L/ | at: ../repo@1a2b3c4"))
        self.assertOnly(failures, "K1")

    def test_no_unit(self):
        failures = self.check(log=sub(LOG, 1, "- Intent: lead |", "- Intent: |"))
        self.assertOnly(failures, "K1")

    def test_bad_at(self):
        for bad in ("../repo", "../repo@xyz", "../repo@123456", "../repo@" + "a" * 41, "../repo@sha256:abc"):
            with self.subTest(at=bad):
                failures = self.check(log=sub(LOG, 7, "../repo@1a2b3c4", bad))
                self.assertOnly(failures, "K1")

    def test_good_at_forms(self):
        for good in ("../repo@1a2b3c4", "../repo@" + "a" * 40, "../repo@sha256:" + SHA64, "scratch@none"):
            with self.subTest(at=good):
                self.assertEqual(self.check(log=sub(LOG, 7, "../repo@1a2b3c4", good)), [])

    def test_merge_without_sha(self):
        failures = self.check(log=sub(LOG, 7, "git merge " + FULL, "git merge feature"))
        self.assertOnly(failures, "K1")
        self.assertIn("names no sha", failures[0])

    def test_merge_sha_must_be_in_the_merge_command(self):
        failures = self.check(log=sub(LOG, 7, "git merge " + FULL, "git merge feature && echo " + FULL))
        self.assertOnly(failures, "K1")
        self.assertIn("names no sha", failures[0])

    def test_two_intents_in_one_entry(self):
        log = list(LOG)
        log[12] += intent("lead", "make y", "focus@0123abc", "y", "done") + "\n"
        failures = self.check(log=log)
        self.assertOnly(failures, "K1")
        self.assertIn("more than one", failures[0])

    def test_merge_sha_must_be_an_argument_of_the_merge_command(self):
        for run in ("git merge feature & echo " + FULL, "git merge -m 'fix " + FULL + "' feature",
                    "git merge -m " + FULL[:7] + " feature", "git merge 'feature " + FULL,
                    "git merge -m 'release; approved' " + FULL):
            with self.subTest(run=run):
                failures = self.check(log=sub(LOG, 7, "git merge " + FULL, run))
                self.assertOnly(failures, "K1")
                self.assertIn("names no sha", failures[0])
        for run in ("git merge " + FULL + " -m 'release; approved'", "git merge --no-ff " + FULL + " && git push"):
            with self.subTest(run=run):
                self.assertEqual(self.check(log=sub(LOG, 7, "git merge " + FULL, run)), [])
    def test_option_value_skip_does_not_cross_an_operator(self):
        for op in ("&&", "||", ";", "|", "&"):
            with self.subTest(op=op):
                run = "git merge feature -m %s echo %s" % (op, FULL)
                failures = self.check(log=sub(LOG, 7, "git merge " + FULL, run))
                self.assertOnly(failures, "K1")
                self.assertIn("names no sha", failures[0])

    def test_redirections_do_not_end_the_arguments(self):
        # turned round (ILb fix 3): a redirection before the sha is not the form
        for redirect in (">merge.log", "> merge.log", "2>err.log", ">> merge.log", "2>&1", "< in.txt"):
            with self.subTest(redirect=redirect):
                run = "git merge --ff-only %s %s" % (redirect, FULL)
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("names no sha", failures[0])
    def test_a_sha_after_a_redirection_and_an_operator_does_not_count(self):
        run = "git merge feature >merge.log && echo " + FULL
        failures = self.check(log=sub(LOG, 7, "git merge " + FULL, run))
        self.assertOnly(failures, "K1")


    def merge_log(self, run):
        return self.check(log=sub(LOG, 7, "git merge " + FULL, run))

    def test_a_quoted_operator_is_an_option_value(self):
        # turned round (ILb fix 3, design-ILb finding 2): a message before the sha fails; after it, it passes
        for run in ("git merge -m '&&' abcdef1", "git merge feature -m '&&' abcdef1", 'git merge -m "|" abcdef1'):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("names no sha", failures[0])
        for run in ("git merge abcdef1 -m '&&'", 'git merge abcdef1 -m "|"'):
            with self.subTest(run=run):
                self.assertEqual(self.merge_log(run), [])
    def test_a_redirection_after_an_option_does_not_take_its_value(self):
        failures = self.merge_log("git merge feature -m 2>err.log abcdef1")
        self.assertOnly(failures, "K1")
        self.assertIn("names no sha", failures[0])

    def test_redirection_edges(self):
        failures = self.merge_log("git merge feature &&>out echo " + FULL)
        self.assertOnly(failures, "K1")
        # turned round (ILb fix 3): a redirection or message before the sha is not the form
        for run in ("git merge abcdef1>merge.log", "git merge -m 2&>out abcdef1",
                    "git merge -m 2>&1 feature abcdef1"):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("names no sha", failures[0])
    def test_a_command_that_cannot_be_split_says_why(self):
        for run in ("git merge 'feature " + FULL, "git merge " + FULL + " \\"):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("names no sha", failures[0])
    def test_a_form_the_shell_expands_cannot_be_analysed(self):
        for run in ("git merge `true` " + FULL, "git merge $(true) " + FULL, "git merge ${X} " + FULL,
                    'git merge -m "a $X" ' + FULL, "git merge <(true) " + FULL, "git merge >(true) " + FULL,
                    "git merge feature{1,2} " + FULL, "git merge fe{ature " + FULL, "git merge feat* " + FULL,
                    "git merge feat? " + FULL, "git merge feat[ab] " + FULL, "git merge ~ " + FULL,
                    "git merge ~/x " + FULL, "git merge " + FULL + " && echo $HOME"):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("cannot be analysed", failures[0])

    def test_quoted_or_escaped_expansion_characters_pass(self):
        # turned round (ILb fix 3): only an accepted `-m` text after the sha may hold them
        for run in ("git merge " + FULL + " -m '$x `y` {a} * ? [a] ~ <('",
                    "git merge " + FULL + ' -m "a~b {c} * ?"', "git merge " + FULL + " -m 'a~b'"):
            with self.subTest(run=run):
                self.assertEqual(self.merge_log(run), [])
        for run in ("git merge -m '$x `y` {a} * ? [a] ~ <(' " + FULL, "git merge -m \\$x " + FULL,
                    'git merge -m "a~b {c} * ?" ' + FULL, "git merge -m a~b " + FULL,
                    "git merge -m \\{a\\}\\*\\?\\[x " + FULL,
                    "git merge " + FULL + " -m 'a' && echo '*'", "git merge " + FULL + ' && echo "$HOME"'):
            with self.subTest(run=run):
                self.assertOnly(self.merge_log(run), "K1")
    def test_a_backslash_in_double_quotes_stays_unless_the_shell_drops_it(self):
        for run in ('git merge "\\abcdef1"', 'git merge feature "\\abcdef1"'):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("names no sha", failures[0])
    def test_an_option_that_is_joined_cut_or_unknown_cannot_be_analysed(self):
        for run in ("git merge -nm abcdef1 feature", "git merge -qm abcdef1 feature",
                    "git merge --no-ff -em abcdef1 feature", "git merge --mess abcdef1 feature",
                    "git merge --unknown " + FULL, "git merge " + FULL + " -qm x",
                    "git merge --unknown=x " + FULL, "git merge --mess=x " + FULL, "git merge --no-ff=x " + FULL,
                    "git merge --log=x " + FULL, "git merge --no-message=x " + FULL, "git merge --continue"):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("names no sha", failures[0])
        # turned round (ILb fix 3): only five options and `-m` after the sha are the form
        for run in ("git merge --no-ff --no-edit -q -Xours " + FULL, "git merge --message=x --log=5 " + FULL,
                    "git merge -S -s ours " + FULL, "git merge --file=m.txt --cleanup=strip " + FULL,
                    "git merge --strategy=ort --strategy-option=ours --into-name=x --gpg-sign=k " + FULL):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("names no sha", failures[0])
        for run in ("git merge --ff-only --no-ff --no-edit --quiet -q " + FULL, "git merge --abort",
                    "git merge --quit", "git -C ../r merge --abort", "git merge --abort && make x"):
            with self.subTest(run=run):
                self.assertEqual(self.merge_log(run), [])
        for run in ("git merge --message=abcdef1 feature", "git merge -mabcdef1 feature", "git merge abcdef1 -m"):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("names no sha", failures[0])
    def test_a_command_that_is_plainly_no_merge_passes(self):
        for run in ('git commit -m "fix the merge check for $USER"', 'git commit -m "fix the merge check for ${USER}"',
                    'git commit -m "fix the merge" *.py',
                    'git add "$F" && git commit -m "fix the merge"',
                    'git commit -m "fix the merge of $(git rev-parse HEAD)"', "git commit -m merge",
                    "git log --grep merge $B", "git checkout merge",
                    "git push origin $B && git commit -m 'fix the merge'",
                    "make $X && git commit -m 'fix the merge'", 'git commit -m "fix the merge" > $LOG',
                    "git worktree add ../wt -b feature " + FULL, "git --no-pager log", "git --version",
                    "git -C ../r status && git log --oneline"):
            with self.subTest(run=run):
                self.assertEqual(self.merge_log(run), [])
        # turned round (ILb fix 3): the word `git` before a word that is not plain, or a mention of a merge
        for run in ('git -C "$R" commit -m "fix the merge"', "git -C ~/r commit -m 'fix the merge'",
                    "git commit -m 'the git merge check'", "git tag -m 'git merge done' v1",
                    "git stash push -m 'before the git merge'", "echo 'git merge feature'",
                    "grep -n 'git merge' docs/*.md", 'git commit -m "Require git 2.40"',
                    'git -C "/a b" status', "git -c merge.ff=no merge " + FULL):
            with self.subTest(run=run):
                self.assertOnly(self.merge_log(run), "K1")
    def test_a_command_that_may_be_a_merge_cannot_be_analysed(self):
        for run in ('git commit -m "$(git merge feature)"', 'git commit -m "`git merge feature`"',
                    'git commit -m "${X:-$(git merge feature)}"', "git commit -F <(git merge feature)",
                    'git commit -m "fix $USER" && git merge ' + FULL, "git $X merge " + FULL, "git {merge,feature}",
                    'git "$X" feature && git commit -m "fix the merge"', "git -C $X feature -m 'the merge'",
                    "git merge feature $(true)", "git merge --abort && git merge $X"):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("cannot be analysed", failures[0])
        for run in ("git submodule foreach 'git merge feature'", "git bisect run git merge feature",
                    "git fetch --upload-pack='git merge feature' x", "echo 'git merge feature' | sh"):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
        # turned round (ILb fix 3): a variable as the command and an alias are not seen
        for run in ("git fetch && $G merge feature", "git fetch && env $G merge feature",
                    "git -c alias.m=merge m feature"):
            with self.subTest(run=run):
                self.assertEqual(self.merge_log(run), [])
        self.assertOnly(self.merge_log("git -c alias.m='!git merge' m x"), "K1")
    def test_a_redirection_without_a_target_cannot_be_analysed(self):
        for run in ("git merge abcdef1 >", "git merge abcdef1 2>", "git merge abcdef1 > && make x",
                    "git merge abcdef1 > > x"):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("names no sha", failures[0])
    def test_every_way_to_write_a_merge_is_checked(self):
        for run in ("git -C ../r merge feature", "git fetch && git merge feature", "git  merge feature",
                    "git -c a.b=c -C ../r merge feature", "(git merge feature)",
                    "git merge " + FULL + " && git merge feature", "git --no-pager merge " + FULL,
                    "sh -c 'git merge feature'", "git merge FEATURE", "git merge " + FULL + " feature"):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("names no sha", failures[0])
        for run in ("`git merge " + FULL + "`", "git  merge $(true) " + FULL, "git 2>x merge feature",
                    "git</dev/null merge feature", "git --work-tree wt merge feature", 'git me"r"ge feature',
                    "git --work-tree wt me\"r\"ge feature", "git {merge,feature}"):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("cannot be analysed", failures[0])
        # turned round (ILb fix 3): `env git` and `/usr/bin/git` are seen as `git`; a quoted `git` is not seen
        for run in ("git -C ../r merge " + FULL, "git fetch && git merge --no-ff " + FULL, "git  merge " + FULL,
                    "git commit -m 'fix the merge check'", "git merge-base --is-ancestor a b && make x",
                    "git push origin merge/x", "make $X", "git log --merges > x", "env git merge " + FULL,
                    "/usr/bin/git merge " + FULL, "make x && 'git' $X merge " + FULL,
                    "git merge --ff-only " + FULL + "; make test", "git merge --no-ff " + FULL + ";make test",
                    "git -C ../r merge --ff-only " + FULL + "; make test", "git merge " + FULL[:7] + " && make"):
            with self.subTest(run=run):
                self.assertEqual(self.merge_log(run), [])
    def test_the_skipped_options_and_the_deciding_word(self):
        for run in ("git --no-pager log", "git -p log", "git --paginate log", "git --bare status",
                    "git --no-optional-locks status", "git --literal-pathspecs status", "git --version",
                    "git --help", "git -C ../r -c a.b=c log", "make && git"):
            with self.subTest(run=run):
                self.assertEqual(self.merge_log(run), [])
        for run in ("git --git-dir x log", "git --exec-path status", "git -P log", "git -C a\\ b status",
                    "git 'log'", "git >x log", "git commit -m \"Require git 2.40\""):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("cannot be analysed", failures[0])

    def test_a_merge_inside_an_accepted_message_fails(self):
        for run in ("git merge " + FULL + " -m 'x git merge " + FULL + "'",
                    "git merge " + FULL + " -m 'x git merge " + FULL[:7] + " && y'",
                    "git merge " + FULL + ' -m "x git merge ' + FULL[:7] + ' && y"',
                    "git merge " + FULL + " -m 'x; git merge " + FULL[:7] + "; y'"):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("cannot be analysed", failures[0])
        self.assertEqual(self.merge_log("git merge " + FULL + " -m 'fix the merge'"), [])

    def test_the_one_form_of_a_merge(self):
        for run in ("git merge " + FULL, "git merge " + SHA64, "git merge abcdef1", "git  merge\t" + FULL,
                    "git -C ../wt/r merge --ff-only " + FULL, "git merge --no-ff --no-edit --quiet -q " + FULL,
                    "git merge " + FULL + " -m 'a b'", 'git merge ' + FULL + ' -m "a b"',
                    "git merge " + FULL + " && make", "git merge " + FULL + "; make", "git merge " + FULL + " ; make"):
            with self.subTest(run=run):
                self.assertEqual(self.merge_log(run), [])
        for run in ("git merge abcdef", "git merge " + FULL + "0", "git merge " + SHA64 + "0",
                    "git merge -C ../r " + FULL,
                    "git merge " + FULL + " -m 'it''s'", "git merge " + FULL + " -m 'a' extra",
                    "git merge " + FULL + " -m a", "git merge " + FULL + " | tee x", "git merge " + FULL + " &",
                    "git merge " + FULL + " &&make", "git merge --continue", "git merge --abort now",
                    "git -c a.b=c merge " + FULL):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("names no sha", failures[0])
        for run in ('git -C "a b" merge ' + FULL, "git -C 'a' merge " + FULL,
                    "git merge " + FULL + " && echo $HOME", "git merge " + FULL + ' -m "a $b"',
                    "git merge " + FULL + " && ls *.py", "git merge " + FULL + " && echo `id`",
                    "git merge " + FULL + " && cd ~/x"):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("cannot be analysed", failures[0])

    def test_one_message_span_is_cut_out_once(self):
        run = "git -C git merge abcdef1 -m 'release is approved'; echo $HOME"
        failures = self.merge_log(run)
        self.assertOnly(failures, "K1")
        self.assertIn("cannot be analysed", failures[0])

    def test_a_tilde_after_any_character_but_a_word_one_fails(self):
        for run in ("git merge abcdef1;~/check", "git merge abcdef1 && (~/check)", "git merge abcdef1 && ~/check"):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("cannot be analysed", failures[0])
        failures = self.merge_log("git -C /a/b~old merge abcdef1")
        self.assertOnly(failures, "K1")
        # turned round (ILb fix 6): a `~` anywhere outside an accepted `-m` text fails
        for run in ("git merge abcdef1 && printf %s build+~/stamp", "git merge abcdef1 && x >~/log",
                    "git merge abcdef1 && ROOT=~/work", "git merge abcdef1 && PATH=/bin:~/bin",
                    "git merge abcdef1 && git show HEAD~1"):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("`~` would be expanded", failures[0])
        self.assertEqual(self.merge_log("git merge abcdef1 -m 'about ~ 5'"), [])
        self.assertEqual(self.merge_log("git commit -m 'fix ~ and HEAD~1' && ls ~/x"), [])

    def test_a_chain_needs_a_command_after_the_and(self):
        for run in ("git merge abcdef1 &&", "git merge abcdef1 && "):
            with self.subTest(run=run):
                failures = self.merge_log(run)
                self.assertOnly(failures, "K1")
                self.assertIn("names no sha", failures[0])
        self.assertEqual(self.merge_log("git merge abcdef1 && make test"), [])


class K2Pairing(Base):
    def test_result_names_no_intent(self):
        failures = self.check(log=sub(LOG, 5, "(intent 3)", "(intent 4)"))
        self.assertOnly(failures, "K2")

    def test_result_names_a_later_entry(self):
        failures = self.check(log=sub(LOG, 4, "(intent 3)", "(intent 5)"))
        self.assertOnly(failures, "K2")

    def test_two_closing_results(self):
        log = list(LOG)
        log[13] = log[13].replace("(intent 13)", "(intent 13)\n- Result: pass - again | new files: as listed (intent 3)")
        failures = self.check(log=log)
        self.assertOnly(failures, "K2")

    def test_entry_numbers_must_go_up(self):
        i = intent("U1", "agent implementer", "../r@abcdef1", "src/a.py", "done")
        make = intent("lead", "make x", "../r@abcdef1", "x", "done")
        done = "- Result: pass | new files: as listed (intent %d)"
        for log in ([entry(1, i), entry(1, make), entry(2, done % 1)],
                    [entry(3, done % 2, make), entry(2, make), entry(4, done % 3)]):
            with self.subTest(log=log):
                folder = build(self.tmp, log=log, records={}, marker=None, charter=False, next_md="")
                checker = focus_check.Checker(folder)
                checker.run()
                self.assertTrue([f for f in checker.failures if f.startswith("K2 ") and "numbers must go up" in f],
                                checker.failures)

    def test_two_running_entries(self):
        log = sub(LOG, 6, "(intent 5)", "(intent 3)")
        failures = self.check(log=log)
        self.assertOnly(failures, "K2")
        self.assertTrue(any("more than one `running`" in f for f in failures))

    def test_id_entry_without_intent(self):
        # the entry also holds a `- Commit:`, which fails on its own: the message of the Id is asked for
        failures = self.check(log=sub(LOG, 4, "(intent 3)", ""))
        self.assertOnly(failures, "K2")
        self.assertIn("K2 log.md entry 4: `- Id:` entry names no Intent", failures)

    def test_commit_entry_without_intent(self):
        log = sub(LOG, 10, "(intent 7)", "")
        failures = self.check(log=log)
        self.assertOnly(failures, "K2")

    def test_found_not_reviewed_is_exempt(self):
        # entry 15 holds a commit and names no Intent, and passes
        self.assertEqual(self.check(), [])

    def test_next_line_differs(self):
        failures = self.check(next_md="# Next: f\n\nIntent: 15 something else\n")
        self.assertOnly(failures, "K2")

    def test_next_line_has_an_older_intent(self):
        failures = self.check(next_md=next_text(LOG[:14]))
        self.assertOnly(failures, "K2")

    def test_next_line_missing(self):
        failures = self.check(next_md="# Next: f\n")
        self.assertOnly(failures, "K2")

    def test_next_not_compared_without_charter(self):
        self.assertEqual(self.check(next_md="# Next: f\n", charter=False), [])

    def test_entry_one_is_not_exempt(self):
        failures = self.check(log=[LOG[0]], records={}, marker=None, next_md="# Next: f\n\nIntent: 1 other\n")
        self.assertOnly(failures, "K2")

    def test_one_result_names_two_intents(self):
        log = list(LOG) + [entry(16, "- Result: pass - S1 reviewed | new files: as listed (intent 15) (intent 13)")]
        failures = self.check(log=log)
        self.assertOnly(failures, "K2")
        self.assertTrue(any("more than one `(intent <n>)`" in f for f in failures), failures)

    def test_next_line_differs_in_inner_spaces(self):
        log = sub(LOG, 15, "answers/S1.txt, answers", "answers/S1.txt,  answers")
        failures = self.check(log=log, next_md=next_text(LOG))
        self.assertOnly(failures, "K2")


class K3NewFiles(Base):
    def test_closing_result_without_new_files(self):
        failures = self.check(log=sub(LOG, 5, " | new files: as listed", ""))
        self.assertOnly(failures, "K3")

    def test_new_files_in_the_prose_is_not_the_field(self):
        log = sub(LOG, 5, "pass - U2 reviewed | new files: as listed", "pass - stdout printed new files: as listed")
        self.assertOnly(self.check(log=log), "K3")
        marker = MARKER.replace("handed back | new files:", "handed back, new files:")
        self.assertOnly(self.check(marker=marker), "K3")
        records = dict(RECORDS)
        records["U1-1.md"] = records["U1-1.md"].replace("R1 | pass | new files:", "R1 | pass, new files:")
        self.assertOnly(self.check(records=records), "K4")

    def test_malformed_new_files(self):
        failures = self.check(log=sub(LOG, 5, "new files: as listed", "new files: none"))
        self.assertOnly(failures, "K3")

    def test_undeclared_fails(self):
        failures = self.check(log=sub(LOG, 5, "new files: as listed", "new files: undeclared: x.txt"))
        self.assertOnly(failures, "K3")

    def test_undeclared_with_later_handled_passes(self):
        log = sub(LOG, 5, "new files: as listed", "new files: undeclared: x.txt")
        log[13] += "- Handled: intent 3\n"
        self.assertEqual(self.check(log=log), [])

    def test_handled_before_the_result_does_not_count(self):
        log = sub(LOG, 5, "new files: as listed", "new files: undeclared: x.txt")
        log[3] += "- Handled: intent 3\n"
        self.assertOnly(self.check(log=log), "K3")

    def test_running_entry_needs_no_new_files(self):
        self.assertEqual(self.check(), [])

    def test_answer_hash_after_the_intent_number(self):
        log = sub(LOG, 5, "(intent 3)", "(intent 3) | answer-sha256: " + SHA64)
        self.assertEqual(self.check(log=log), [])

    def test_the_answer_hash_field_must_be_exact(self):
        for tail in (" | answer-sha256-extra: text", " | answer-sha256: " + SHA64[:63],
                     " | answer-sha256: " + SHA64 + "0", " | answer-sha256:" + SHA64,
                     " | answer-sha256: " + SHA64 + " | note: x", " | answer-sha256: " + SHA64 + " x"):
            with self.subTest(tail=tail):
                log = sub(LOG, 5, "(intent 3)", "(intent 3)" + tail)
                self.assertOnly(self.check(log=log), "K3")

    def test_a_result_that_fails_k3_leaves_its_intent_open(self):
        for log in (sub(LOG, 14, "new files: as listed", "new files: nothing"),
                    sub(LOG, 14, "new files: as listed", "new files: undeclared: x.txt")):
            folder = build(self.tmp, log=log)
            checker = focus_check.Checker(folder)
            checker.run()
            self.assertOnly(checker.failures, "K3")
            self.assertTrue([l for l in checker.opened if l.startswith("open: intent 13:")], checker.opened)
        marker = MARKER.replace("new files: as listed", "new files: nothing")
        folder = build(self.tmp, marker=marker)
        checker = focus_check.Checker(folder)
        checker.run()
        self.assertOnly(checker.failures, "K3")
        self.assertTrue([l for l in checker.opened if l.startswith("open: intent 12:")], checker.opened)

    def test_undeclared_with_a_bar_in_its_value_is_malformed(self):
        for value in ("undeclared: | answer-sha256-extra: text", "undeclared: a.py | answer-sha256-extra: text"):
            with self.subTest(value=value):
                log = sub(LOG, 5, "new files: as listed", "new files: " + value)
                self.assertOnly(self.check(log=log), "K3")
                later = list(log)
                later[5] += "- Handled: intent 3\n"
                self.assertOnly(self.check(log=later), "K3")
        log = sub(LOG, 5, "new files: as listed (intent 3)",
                  "new files: undeclared: a.py (intent 3) | answer-sha256: " + SHA64)
        log[5] += "- Handled: intent 3\n"
        self.assertEqual(self.check(log=log), [])

    def test_text_after_the_new_files_field_fails(self):
        for tail in (" but also y.txt", " | new files: undeclared: y.txt", ", undeclared: y.txt"):
            with self.subTest(tail=tail):
                self.assertOnly(self.check(log=sub(LOG, 5, "(intent 3)", "(intent 3)" + tail)), "K3")
        for tail in (".", ". Budget: 5 tokens."):
            with self.subTest(tail=tail):
                self.assertEqual(self.check(log=sub(LOG, 5, "(intent 3)", "(intent 3)" + tail)), [])

    def test_marker_without_new_files(self):
        failures = self.check(marker=MARKER.replace(" | new files: as listed", ""))
        self.assertOnly(failures, "K3")

    def test_other_numbers_in_handled_do_not_count(self):
        for handled in ("- Handled: copied 3 files\n", "- Handled: intent 9 (2026-12-23, 3 files removed)\n",
                        "- Handled: did not address intent 3\n", "- Handled: intent 3 not addressed\n",
                        "- Handled: intent 9 (not intent 3)\n",
                        "- Handled: intent 3 (attempted) still unresolved (see follow-up)\n",
                        "- Handled: intent 3 (attempted (twice)) not done (see x)\n",
                        "- Handled: intent 3 (attempted) still open\n"):
            with self.subTest(handled=handled):
                log = sub(LOG, 5, "new files: as listed", "new files: undeclared: x.txt")
                log[13] += handled
                self.assertOnly(self.check(log=log), "K3")

    def test_marker_handled_must_be_later(self):
        marker = MARKER.replace("new files: as listed", "new files: undeclared: x.txt")
        log = list(LOG)
        log[10] += "- Handled: intent 12\n"
        self.assertOnly(self.check(log=log, marker=marker), "K3")
        log = list(LOG)
        log[13] += "- Handled: intent 12\n"
        self.assertEqual(self.check(log=log, marker=marker), [])

    def test_one_failure_per_result_in_a_shared_entry(self):
        log = list(LOG)
        log[13] = log[13].replace("(intent 13)", "(intent 13)\n- Result: pass - U5 done | new files: none (intent 10)")
        failures = self.check(log=log)
        self.assertEqual([f for f in failures if f.startswith("K3 ")],
                         ["K3 log.md entry 14: closing Result of intent 10: "
                          "`new files:` is neither `as listed` nor `undeclared: <paths>`"])

    def test_handled_number_must_end_at_a_word_boundary(self):
        log = sub(LOG, 5, "new files: as listed", "new files: undeclared: x.txt")
        log[13] += "- Handled: intent 3abc\n"
        self.assertOnly(self.check(log=log), "K3")
        log = sub(LOG, 5, "new files: as listed", "new files: undeclared: x.txt")
        log[13] += "- Handled: intent 3 (x.txt was the brief)\n"
        self.assertEqual(self.check(log=log), [])


class K4Records(Base):
    def records(self, **changes):
        out = dict(RECORDS)
        for key, text in changes.items():
            name = key.replace("_md", ".md").replace("_", "-", 1)
            if text is None:
                out.pop(name, None)
            else:
                out[name] = text
        return out

    def test_normal_end_with_commit_and_open_last_i(self):
        text = RECORDS["U1-1.md"].replace("R2 | done | new files: as listed\n", "")
        failures = self.check(records=self.records(U1_1_md=text))
        self.assertOnly(failures, "K4")
        self.assertIn("I2 has no R2", failures[0])

    def test_normal_end_with_no_record_and_no_no_actions(self):
        failures = self.check(records=self.records(U1_1_md=None))
        self.assertOnly(failures, "K4")
        self.assertIn("is missing", failures[0])

    def test_empty_record_and_no_record_line_need_the_exemption(self):
        for text in ("", "no record: nothing ran\n"):
            with self.subTest(text=text):
                failures = self.check(records=self.records(U1_1_md=text))
                self.assertOnly(failures, "K4")

    def test_undeclared_in_r(self):
        text = RECORDS["U1-1.md"].replace("R2 | done | new files: as listed", "R2 | done | new files: undeclared: z.txt")
        failures = self.check(records=self.records(U1_1_md=text))
        self.assertOnly(failures, "K4")
        self.assertIn("undeclared", failures[0])

    def test_failure_stays_until_handled(self):
        text = RECORDS["U1-1.md"].replace("R2 | done | new files: as listed", "R2 | done | new files: undeclared: z.txt")
        log = list(LOG)
        log[13] += "- Handled: intent 2\n"
        self.assertEqual(self.check(records=self.records(U1_1_md=text), log=log), [])

    def test_k_must_count_from_one(self):
        text = RECORDS["U1-1.md"].replace("I1 |", "I3 |").replace("R1 |", "R3 |")
        self.assertOnly(self.check(records=self.records(U1_1_md=text)), "K4")

    def test_r_before_i_plus_one(self):
        text = ("I1 | run: a | at: w@abcdef1 | files: none | stop: s\n"
                "I2 | run: b | at: w@abcdef1 | files: none | stop: s\n"
                "R1 | ok | new files: as listed\nR2 | ok | new files: as listed\n")
        self.assertOnly(self.check(records=self.records(U1_1_md=text)), "K4")

    def test_two_r_for_one_i(self):
        text = RECORDS["U1-1.md"] + "R2 | again | new files: as listed\n"
        self.assertOnly(self.check(records=self.records(U1_1_md=text)), "K4")

    def test_i_with_bad_form(self):
        text = RECORDS["U1-1.md"].replace("| stop: exit", "| stop: ").replace("../wt/U1@1a2b3c4 | files: none",
                                                                            "../wt/U1 | files: none")
        self.assertOnly(self.check(records=self.records(U1_1_md=text)), "K4")

    def test_dispatch_must_list_exactly_one_record(self):
        for files in ("src/a.py", "src/a.py, intents/U1-1.md, intents/U1-2.md"):
            with self.subTest(files=files):
                failures = self.check(log=sub(LOG, 2, "src/a.py, intents/U1-1.md", files))
                self.assertOnly(failures, "K4")

    def test_record_name_starts_with_the_unit(self):
        failures = self.check(log=sub(LOG, 2, "intents/U1-1.md", "intents/U9-1.md"))
        self.assertOnly(failures, "K4")

    def test_interrupted_allows_open_last_i(self):
        text = RECORDS["U1-1.md"].replace("R2 | done | new files: as listed\n", "")
        log = sub(LOG, 7, "Result: pass - U1 done", "Result: interrupted: U1 stopped")
        self.assertEqual(self.check(records=self.records(U1_1_md=text), log=log), [])

    def test_the_result_of_another_intent_gives_no_exemption(self):
        # entry 8 closes intent 5 as `interrupted:`; intent 2 ends normally below it
        moved = "- Result: pass - U1 done | new files: as listed (intent 2)"
        log = sub(sub(LOG, 7, "- Commit: " + FULL + "\n" + moved, "- Note: none"), 8, "(intent 5)", "(intent 5)\n" + moved)
        self.assertEqual(self.check(log=log), [])
        failures = self.check(log=log, records=self.records(U1_1_md=""))
        self.assertOnly(failures, "K4")
        self.assertIn("is empty", failures[0])

    def test_no_actions_with_a_commit_is_not_exempt(self):
        log = sub(LOG, 12, "- Result:", "- Commit: " + FULL + "\n- Result:")
        self.assertOnly(self.check(log=log), "K4")

    def test_open_intent_may_have_no_record(self):
        folder = build(self.tmp)
        (folder / "intents" / "U5-1.md").unlink()
        checker = focus_check.Checker(folder)
        checker.run()
        self.assertEqual(checker.failures, [])

    def test_read_only_agent_needs_no_record(self):
        self.assertNotIn("U2-1.md", RECORDS)
        self.assertEqual(self.check(), [])

    def test_record_outside_the_focus_folder_does_not_count(self):
        failures = self.check(log=sub(LOG, 2, "src/a.py, intents/U1-1.md", "src/a.py, other/intents/U1-1.md"))
        self.assertOnly(failures, "K4")

    def test_absolute_record_path_in_the_focus_folder_counts(self):
        path = "%s/intents/U1-1.md" % Path(self.tmp).resolve()
        self.assertEqual(self.check(log=sub(LOG, 2, "src/a.py, intents/U1-1.md", "src/a.py, " + path)), [])

    def test_absolute_record_path_must_open_as_written(self):
        base = Path(self.tmp).resolve()
        (base / "afile").write_text("", encoding="utf-8")
        os.symlink("loop", str(base / "loop"))
        for part in ("missing/..", "afile/..", "loop"):
            with self.subTest(part=part):
                path = "%s/%s/intents/U1-1.md" % (base, part)
                failures = self.check(log=sub(LOG, 2, "src/a.py, intents/U1-1.md", "src/a.py, " + path))
                self.assertOnly(failures, "K4")
                self.assertIn("cannot be compared", failures[0])

    def test_a_second_record_path_that_cannot_be_compared_fails(self):
        base = Path(self.tmp).resolve()
        (base / "gone").mkdir()
        os.symlink("nowhere", str(base / "gone" / "intents"))
        for path in ("missing/../intents/U1-1.md", "%s/gone/intents/U1-1.md" % base, "gone/intents/U1-1.md"):
            with self.subTest(path=path):
                failures = self.check(log=sub(LOG, 2, "src/a.py", "src/a.py, " + path))
                self.assertOnly(failures, "K4")
                self.assertIn("cannot be compared", failures[0])

    def test_a_relative_path_to_the_same_record_counts(self):
        self.assertEqual(self.check(log=sub(LOG, 2, "intents/U1-1.md", "intents/../intents/U1-1.md")), [])

    def test_record_path_error_fails_even_when_handled(self):
        base = Path(self.tmp).resolve()
        os.symlink("loop", str(base / "loop"))
        path = "%s/loop/intents/U1-1.md" % base
        log = sub(LOG, 2, "src/a.py, intents/U1-1.md", "src/a.py, intents/U1-1.md, " + path)
        log = sub(log, 14, "- Result: pass - renamed", "- Handled: intent 2\n- Result: pass - renamed")
        failures = self.check(log=log)
        self.assertOnly(failures, "K4")
        self.assertIn("cannot be compared", failures[0])


class K5HandBack(Base):
    def test_marker_names_a_non_marker_intent(self):
        failures = self.check(marker=MARKER.replace("(intent 12)", "(intent 10)"))
        self.assertOnly(failures, "K5")

    def test_marker_names_no_intent(self):
        failures = self.check(marker=MARKER.replace("(intent 12)", "(intent 99)"))
        self.assertOnly(failures, "K5")

    def test_marker_closes_only_its_own_entry(self):
        for text, name, words in (
                (MARKER, "HANDED-BACK.9", "is of entry 9"),
                (MARKER.replace("last log entry: 12", "last log entry: 9"), "HANDED-BACK.12", "is of entry 9"),
                (MARKER.replace("log.md: 30", "last log entry: 9\nlog.md: 30"), "HANDED-BACK.12", "is of entry 9"),
                (MARKER.replace("log.md: 30", "last log entry: unknown\nlog.md: 30"), "HANDED-BACK.12", "entry number"),
                (MARKER.replace("last log entry: 12", "last log entry: unknown"), "HANDED-BACK.12", "entry number"),
                (MARKER.replace("last log entry: 12", "last log entry: 12 or 9"), "HANDED-BACK.9", "is of entry 9"),
                (MARKER.replace("last log entry: 12", "Last log entry: 9; log.md 30 lines"), "HANDED-BACK.12",
                 "is of entry 9"),
                (MARKER.replace("last log entry: 12", "last log entry: 12abc"), "HANDED-BACK.12", "entry number"),
                (MARKER.replace("(intent 12)", "(intent 12) (intent 10)"), "HANDED-BACK.12", "more than one")):
            with self.subTest(name=name, words=words):
                folder = Path(tempfile.mkdtemp(dir=self.tmp))
                build(folder, marker=text, marker_name=name)
                checker = focus_check.Checker(folder)
                checker.run()
                self.assertOnly(checker.failures, "K5")
                self.assertEqual(len(checker.failures), 1, checker.failures)
                self.assertIn(words, checker.failures[0])
                # a marker that fails closes nothing
                self.assertTrue([l for l in checker.opened if l.startswith("open: intent 12:")], checker.opened)

    def test_the_known_forms_of_the_last_log_entry_pass(self):
        for line in ("Last log entry: 12; log.md 30 lines", "handed back 2026-12-23 10:30, last log entry 12",
                     "Lead 2. Last log entry 12. log.md lines 30.", "last log entry: 12\nlast log entry: 12"):
            with self.subTest(line=line):
                self.assertEqual(self.check(marker=MARKER.replace("last log entry: 12", line)), [])
        self.assertEqual(self.check(marker=MARKER.replace("last log entry: 12\n", "")), [])

    def test_any_run_of_spaces_before_the_last_entry_number(self):
        for spaces in ("  ", "   ", " " * 8):
            with self.subTest(spaces=len(spaces)):
                marker = MARKER.replace("last log entry: 12", "last log entry:" + spaces + "12")
                self.assertEqual(self.check(marker=marker), [])
                marker = MARKER.replace("last log entry: 12", "Last log entry" + spaces + "12; log.md 30 lines")
                self.assertEqual(self.check(marker=marker), [])

    def test_a_bad_marker_does_not_cancel_a_good_one_of_the_same_intent(self):
        bad = MARKER.replace("new files: as listed", "new files: nothing")
        folder = build(self.tmp)
        (folder / "HANDED-BACK").write_text(bad, encoding="utf-8")
        checker = focus_check.Checker(folder)
        checker.run()
        self.assertEqual(sorted({f.split()[0] for f in checker.failures}), ["K3", "K5"], checker.failures)
        self.assertEqual([l for l in checker.opened if l.startswith("open: intent 12:")], [], checker.opened)
        folder = build(self.tmp, marker=bad, marker_name="HANDED-BACK")
        (folder / "HANDED-BACK.12").unlink()
        checker = focus_check.Checker(folder)
        checker.run()
        self.assertTrue([f for f in checker.failures if f.startswith("K3 ")], checker.failures)
        self.assertTrue([l for l in checker.opened if l.startswith("open: intent 12:")], checker.opened)

    def test_an_old_entry_number_does_not_hide_a_marker_of_a_later_entry(self):
        log = ["## 1 - old\n\n- Result: pass\n", entry(2, intent("lead", "make x", "../r@abcdef1", "x", "done"))]
        for text in ("last log entry: 1\nrunning agents: none\n", "last log entry: 1\nlast log entry: 2\nnone\n"):
            with self.subTest(text=text):
                failures = self.check(log=log, records={}, marker=text, marker_name="HANDED-BACK.2")
                self.assertOnly(failures, "K5")

    def test_a_log_result_that_fails_closes_nothing(self):
        make = intent("lead", "make x", "../r@abcdef1", "x", "done")
        done = "- Result: pass | new files: as listed "
        for log, n in (([entry(1, make), entry(2, done + "(intent 3)"), entry(3, make)], 3),
                       ([entry(1, make, done + "(intent 1)")], 1),
                       ([entry(1, make), entry(2, make), entry(3, done + "(intent 1) (intent 2)")], 2)):
            with self.subTest(log=log):
                folder = build(self.tmp, log=log, records={}, marker=None)
                checker = focus_check.Checker(folder)
                checker.run()
                self.assertOnly(checker.failures, "K2")
                self.assertTrue([l for l in checker.opened if l.startswith("open: intent %d:" % n)], checker.opened)

    def test_last_line_is_not_a_result(self):
        failures = self.check(marker=MARKER + "time: later\n")
        self.assertOnly(failures, "K5")

    def test_empty_marker(self):
        self.assertOnly(self.check(marker=""), "K5")

    def test_two_markers_close_one_intent(self):
        folder = build(self.tmp)
        (folder / "HANDED-BACK.9").write_text(MARKER, encoding="utf-8")
        checker = focus_check.Checker(folder)
        checker.run()
        self.assertOnly(checker.failures, "K5")

    def test_marker_and_log_both_close(self):
        log = sub(LOG, 13, "Intent: lead", "Result: pass - x | new files: as listed (intent 12)\n- Intent: lead")
        self.assertOnly(self.check(log=log), "K5")

    def test_open_intent_without_id_when_marker_is_present(self):
        failures = self.check(marker_name="HANDED-BACK")
        self.assertOnly(failures, "K5")
        self.assertEqual(len(failures), 1)
        self.assertIn("Intent 15", failures[0])

    def test_open_intent_with_id_is_allowed_when_marker_is_present(self):
        log = list(LOG)
        log.append(entry(16, "- Result: running - start S1 (intent 15)", "- Id: agent a6"))
        self.assertEqual(self.check(log=log, marker_name="HANDED-BACK", records=RECORDS), [])

    def test_open_intent_without_marker_does_not_fail(self):
        self.assertEqual(self.check(marker=None), [])

    def test_marker_from_before_the_first_intent_is_not_checked(self):
        old = "## 1 - old\n\n- Result: pass - old style\n"
        log = [old] + [re.sub(r"^## (\d+)", lambda m: "## %d" % (int(m.group(1)) + 1), t, flags=re.M)
                       for t in LOG]
        log = [re.sub(r"\(intent (\d+)\)", lambda m: "(intent %d)" % (int(m.group(1)) + 1), t) for t in log]
        marker = MARKER.replace("(intent 12)", "(intent 13)").replace("last log entry: 12", "last log entry: 13")
        folder = build(self.tmp, log=log, marker=marker, marker_name="HANDED-BACK.13")
        (folder / "HANDED-BACK.1").write_text("last log entry: 1\nrunning agents:\n- a0 (old run): x.txt\n",
                                              encoding="utf-8")
        checker = focus_check.Checker(folder)
        checker.run()
        self.assertEqual(checker.failures, [])

    def test_old_marker_in_a_folder_with_no_intent_passes(self):
        failures = self.check(log=["## 29 - old\n\n- Result: pass\n"], records={}, next_md="# Next: f\n",
                              marker="last log entry: 29\nrunning agents:\n- a1 (old run): x.txt\n",
                              marker_name="HANDED-BACK.29")
        self.assertEqual(failures, [])

    def test_running_result_does_not_close(self):
        failures = self.check(marker=MARKER.replace("Result: handed back", "Result: running"))
        self.assertOnly(failures, "K5")

    def test_early_marker_that_names_an_intent_is_checked(self):
        old = "## 1 - old\n\n- Result: pass - old style\n"
        log = [old] + [re.sub(r"^## (\d+)", lambda m: "## %d" % (int(m.group(1)) + 1), t, flags=re.M)
                       for t in LOG]
        log = [re.sub(r"\(intent (\d+)\)", lambda m: "(intent %d)" % (int(m.group(1)) + 1), t) for t in log]
        marker = MARKER.replace("(intent 12)", "(intent 13)").replace("last log entry: 12", "last log entry: 13")
        folder = build(self.tmp, log=log, marker=marker, marker_name="HANDED-BACK.13")
        (folder / "HANDED-BACK.1").write_text(
            "last log entry: 1\nResult: handed back | new files: as listed (intent 99)\n", encoding="utf-8")
        checker = focus_check.Checker(folder)
        checker.run()
        self.assertEqual(checker.failures, ["K5 HANDED-BACK.1: (intent 99) names no Intent"])

    def test_early_marker_with_intent_text_in_an_agent_path_is_not_checked(self):
        old = "## 1 - old\n\n- Result: pass - old style\n"
        log = [old] + [re.sub(r"^## (\d+)", lambda m: "## %d" % (int(m.group(1)) + 1), t, flags=re.M)
                       for t in LOG]
        log = [re.sub(r"\(intent (\d+)\)", lambda m: "(intent %d)" % (int(m.group(1)) + 1), t) for t in log]
        marker = MARKER.replace("(intent 12)", "(intent 13)").replace("last log entry: 12", "last log entry: 13")
        folder = build(self.tmp, log=log, marker=marker, marker_name="HANDED-BACK.13")
        (folder / "HANDED-BACK.1").write_text(
            "last log entry: 1\nrunning agents:\n- a0 (old run): answers/x (intent 3).txt\n", encoding="utf-8")
        checker = focus_check.Checker(folder)
        checker.run()
        self.assertEqual(checker.failures, [])


OTHER = "89abcdef" * 5
WORD = '- Accepted residual: %s | findings: P1, P3 | owner, 2026-12-24: "merge it with P1 and P3 open"'
FENCED = "```\n%s\n```"


def reviewed(text, sha=FULL):
    return "- Commit: %s\n- Reviews: %s" % (sha, text)


class K6Evidence(Base):
    """A merge Intent needs a passing review of its sha, or the owner's word, in an earlier entry."""

    def merged(self, *before, run="git merge --ff-only " + FULL, after=(), kit="- Kit: 0.1.13", same=()):
        """(failures, notes) of a log: the kit, one entry for each of `before`, the merge, one for each of `after`."""
        blocks = [kit or "- Done: x", *before]
        n = len(blocks) + 1
        merge = "\n".join([intent("lead", run, "../r@1a2b3c4", "none", "exit"), *same])
        blocks += [merge, *(a.replace("<n>", str(n)) for a in after)]
        folder = build(tempfile.mkdtemp(dir=self.tmp), log=[entry(i, b) for i, b in enumerate(blocks, 1)],
                       records={}, marker=None, charter=False)
        self.checker = focus_check.Checker(folder)
        self.checker.run()
        return self.checker.failures, getattr(self.checker, "notes", [])

    def passes(self, *before, **kw):
        self.assertEqual(self.merged(*before, **kw), ([], []))

    def fails(self, *before, says="", **kw):
        failures, notes = self.merged(*before, **kw)
        self.assertOnly(failures, "K6")
        self.assertIn(says, failures[0])
        self.assertEqual(notes, [])

    def test_the_last_verdict_of_each_reviewer_decides(self):
        for before in ([reviewed("A: PASS, nothing")],
                       [reviewed("A: PASS, nothing; B: PASS, not run")],
                       [reviewed("A: ISSUES, P1"), reviewed("A: PASS, nothing")],
                       [reviewed("A: PASS, nothing"), reviewed("B: ISSUES, P1"), reviewed("B: PASS, nothing")],
                       [reviewed("A: PASS, nothing"), reviewed("none")]):
            with self.subTest(before=before):
                self.passes(*before)
        for before in ([reviewed("A: ISSUES, P1")],                                  # the past case
                       [reviewed("A: PASS, nothing"), reviewed("A: ISSUES, P1")],
                       [reviewed("A: PASS, nothing"), reviewed("B: ISSUES, P1")],
                       [reviewed("B: ISSUES, P1"), reviewed("A: PASS, nothing")],
                       [reviewed("A: PASS, nothing; B: ISSUES, P1")]):
            with self.subTest(before=before):
                self.fails(*before, says="is not PASS")

    def test_a_confirm_of_the_arbiter_replaces_an_issues(self):
        both = reviewed("A: ISSUES, P1; B: ISSUES, P2")
        one, confirm = reviewed("A: ISSUES, P1"), reviewed("arbiter confirm A: PASS, nothing")
        self.passes(one, confirm)
        self.passes(both, confirm, reviewed("arbiter confirm B: PASS, nothing"))
        self.fails(both, confirm, says="B: ISSUES")
        self.fails(one, reviewed("arbiter confirm C: PASS, nothing"), says="A: ISSUES")
        self.fails(one, confirm, one, says="A: ISSUES")
        self.passes(reviewed("arbiter confirm C: PASS, nothing"))
        self.fails(both, reviewed("C: PASS, nothing"))
        for name in ("arbiter confirm", "arbiter confirm ", "arbiter confirm -", "Arbiter  confirm", "arbiter confirm arbiter confirm A",
                     "arbiter confirm A arbiter confirm B", "arbiter confirm A and Arbiter  confirm B"):
            with self.subTest(name=name):       # no name, alone and after a review
                self.fails(reviewed(name + ": PASS, nothing"), says="no reviewer")
                self.fails(one, reviewed(name + ": PASS, nothing"), says="no reviewer")
                self.fails(reviewed("C: PASS, nothing"), reviewed(name + ": ISSUES, P1"), says="no reviewer")
        self.fails(both, reviewed("arbiter confirm C: ISSUES, P1 not closed"))
        self.fails(reviewed("arbiter confirm C: PASS, nothing"), both)
        self.fails(reviewed("A: partial, no answer"), confirm, says="A: unclear")

    def test_the_review_is_of_the_merged_sha_and_before_the_merge(self):
        good = reviewed("A: PASS, nothing")
        self.fails(reviewed("A: PASS, nothing", OTHER), says="no PASS")
        self.fails("- Commit: " + FULL, says="no PASS")
        self.fails("- Reviews: A: PASS, nothing", "- Commit: " + FULL, says="no PASS")
        self.fails(after=[good + "\n- Result: running - x (intent <n>)"], says="no PASS")
        self.fails(same=[good + "\n- Result: x, found, not reviewed"], says="no PASS")
        self.passes(good, reviewed("A: ISSUES, P1", OTHER))
        self.passes(good, after=[reviewed("A: ISSUES, P1") + "\n- Result: running - x (intent <n>)"])

    def test_what_is_no_verdict_is_no_evidence(self):
        for text in ("none", "", "A", "A: PASS", "A: PASS,", "A: PASS, -", "A: PASS nothing", "A PASS, nothing", ": PASS, nothing",
                     "A:PASS, nothing", "A, see B: PASS, nothing", "A: partial: PASS, x", "A: PASS, x;", "none; A: PASS, x",
                     "B found more; A: PASS, x", "B rejected it; A: PASS, x", "B: partial; A: PASS, x", "A: pass, nothing", "A: PASSED, nothing", "A: NOT PASS, x", "A: PASS or ISSUES",
                     "A: partial, PASS so far", "A: PASS, the ISSUES of round 1 are closed", "PASS", "PASS, nothing",
                     "A: PASS, x; B found more", "A: PASS, x\n  B: ISSUES, P1", "A: PASS, x;\n  - B: ISSUES, P1",
                     "A: PASS, x\n\n  B: ISSUES, P1", "A: PASS, it could not run\n  the slow tests"):
            with self.subTest(text=text):
                self.fails(reviewed(text))
        for text in ("\n  A: PASS, nothing", "\n\n  A: PASS, nothing", "\nA: PASS, nothing", "A: PASS, x;\n  B: PASS, x"):
            with self.subTest(text=text):       # each review stands on the line of the field
                self.fails(reviewed(text), says="unclear")
                self.passes(reviewed(text.replace("\n", " ")))
        self.passes(reviewed("A: PASS, it could not run the slow tests"))
        self.passes(reviewed("A: PASS, nothing;B: PASS,not run"))
        self.passes(reviewed("A: PASS, nothing\n\nAll is PASS here."))

    def test_an_issues_on_a_line_of_its_own(self):
        good = reviewed("A: PASS, nothing")
        for line in ("- B: ISSUES, P1", "- gpt-6: ISSUES, P1; P2", "* B: ISSUES", "1. B: ISSUES, P1", "  - B: ISSUES, P1",
                     "  B: ISSUES, P1", "- C: PASS, x\n- B: ISSUES, P1", "\n- B:ISSUES, P1"):
            with self.subTest(line=line):
                name = "gpt-6" if "gpt" in line else "B"
                self.fails(good + "\n" + line, says=name + ": unclear")
                self.fails(good + "\n" + line, good, says=name + ": unclear")
                self.fails(good, "- Commit: %s\n%s" % (FULL, line), says=name + ": unclear")
                self.passes(good + "\n" + line, reviewed("A: PASS, x; %s: PASS, x" % name))
        for line in ("- Done: the ISSUES of B are closed", "- Check: make x - pass", "- Done: read B: ISSUES, P1", "- Handled: x"):
            with self.subTest(line=line):
                self.passes(good + "\n" + line)
        for start in ("  - ", "* ", "  ", "1. ", "\t"):       # a `Reviews:` that is no field of the entry
            with self.subTest(start=start):
                for text in ("B: ISSUES, P1", "A: PASS, x; B: ISSUES, P1"):
                    line = start + "Reviews: " + text
                    self.fails(good, "- Commit: %s\n%s" % (FULL, line), says="B: ")
                    self.fails(good + "\n" + line, says="B: ")
                    self.passes(good, "- Commit: %s\n%s" % (FULL, line), reviewed("A: PASS, x; B: PASS, x"))
                    self.fails(good, "- Commit: %s\n%s" % (FULL, line),       # B has to answer in form, at any place
                               reviewed("A: PASS, x; arbiter confirm B: PASS, x"), says="B: unclear")
                line = start + "Reviews: A: PASS, x; B: ISSUES, P1"       # each of the two has to answer, the first too
                self.fails(good, "- Commit: %s\n%s" % (FULL, line), reviewed("B: PASS, x"), says="A: unclear")
                self.fails(good, "- Commit: %s\n%s" % (FULL, line), reviewed("A: PASS, x"), says="B: unclear")
                self.passes(good, "- Commit: %s\n%sReviews: B: PASS, x" % (FULL, start))
        self.fails(good + "\n- reviews: B: ISSUES, P1", says="B: unclear")       # the name of the field has a capital
        self.passes(good + "\n- reviews: B: PASS, x")
        self.passes(good, reviewed("none", OTHER) + "\n- B: ISSUES, P1")

    def test_only_a_finished_review_opens_the_way_for_the_owner(self):
        good, issues, word = reviewed("A: PASS, nothing"), reviewed("A: ISSUES, P1"), WORD % FULL
        for text in ("A: PASS, nothing; B no result", "B no result", "A: ISSUES, P1; and more", ""):
            with self.subTest(text=text):
                self.fails(reviewed(text), word, says="no reviewer")
                self.fails(issues, reviewed(text), word, says="no reviewer")        # the review is older than the item
                self.fails(reviewed(text), word, issues, says="no reviewer")
                self.fails(reviewed(text), issues + "\n" + word, says="no reviewer")
                self.fails(reviewed(text), reviewed("A: ISSUES, P1", OTHER), word, says="no reviewer")
                self.fails(reviewed(text), good, says="no reviewer")
                self.passes(reviewed(text), issues, word)
                self.passes(reviewed(text), good, word)
                confirm = reviewed("arbiter confirm A: PASS, nothing")
                self.fails(reviewed(text), confirm, word, says="no reviewer")       # a confirm is no review of its own
                self.fails(reviewed(text), good, reviewed(text), confirm, word, says="no reviewer")
                self.passes(reviewed(text), good, confirm, word)
                self.passes(reviewed(text), reviewed("arbiter confirm A: PASS, x; A: PASS, x"), word)
        self.passes(issues, reviewed("arbiter confirm A: ISSUES, P1"), word)        # every item had a name
        for text in ("B: no result", "A: PASS, nothing; B: no result"):
            with self.subTest(text=text):       # a reviewer who can be read has to answer
                self.fails(reviewed(text), good, word, says="B: unclear")
                self.fails(reviewed(text), reviewed("B: ISSUES, P1; C no result"), says="B: unclear")
                self.fails(reviewed(text), reviewed("B: ISSUES, P1"), says="B: ISSUES")
                self.passes(reviewed(text), reviewed("B: ISSUES, P1"), word)
        self.fails(reviewed("PASS: stopped"), word, says="no reviewer")         # no later review could have that name
        self.passes(reviewed("PASS: stopped"), good, word)

    def test_an_unclear_item_takes_a_pass_away_until_the_same_reviewer_reviews(self):
        good, unclear = reviewed("A: PASS, nothing"), reviewed("A: partial, stopped")
        self.fails(good, unclear, says="A: unclear")
        self.fails(good, unclear, reviewed("B: PASS, nothing"))
        self.passes(good, unclear, good)
        self.passes(unclear, good)
        self.fails(reviewed("A: partial, stopped; A: PASS, nothing"), says="A: unclear")
        self.fails(unclear, reviewed("arbiter confirm A: PASS, nothing"), says="A: unclear")
        self.fails(unclear, reviewed("A: ISSUES, P1"), says="A: ISSUES")
        self.passes(unclear, reviewed("A: ISSUES, P1"), reviewed("arbiter confirm A: PASS, nothing"))
        self.fails(unclear, reviewed("A: ISSUES, P1"), reviewed("arbiter confirm C: PASS, nothing"), says="A: ISSUES")
        self.passes(unclear, reviewed("A: ISSUES, P1"), reviewed("arbiter confirm C: PASS, nothing"), good)
        self.fails(reviewed("A: ISSUES, P1"), reviewed("A: PASS, x; B: partial"), reviewed("B: PASS, x"), says="A: ISSUES")
        self.passes(reviewed("A: PASS, x; B: partial"), reviewed("B: PASS, x"))
        for text in ("A: PASS, x; and more", "and more; A: PASS, x", "A: PASS, x; ISSUES of B", "A: ISSUES, P1; and more"):
            with self.subTest(text=text):       # no reviewer can be read: a finished review and then the owner's word end it
                self.fails(reviewed(text), good, says="no reviewer")
                self.fails(reviewed(text), WORD % FULL, says="no reviewer")
                self.passes(reviewed(text), good, WORD % FULL)

    def test_a_commit_field_that_is_not_one_sha(self):
        good = reviewed("A: PASS, nothing")
        for commit in (FULL + " and " + OTHER, FULL + "\n- Commit: " + OTHER, "none (" + FULL + ")"):
            with self.subTest(commit=commit):
                self.fails(reviewed("A: PASS, nothing", commit), says="unclear")
                self.fails(good, reviewed("B: ISSUES, P1", commit), says="B: unclear")
                self.fails(reviewed("A: ISSUES, P1", commit), WORD % FULL, says="A: unclear")
                self.passes(reviewed("A: PASS, nothing", commit), good)

    def test_the_words_of_the_owner(self):
        issues = reviewed("A: ISSUES, P1, P3")
        for word in (WORD % FULL, WORD % FULL[:7], (WORD % FULL).replace("12-24:", "12-24 10:30:"),
                     (WORD % FULL).replace("P1, P3", "2"), (WORD % FULL).replace("P1", "D1-P3")):
            with self.subTest(word=word):
                self.passes(issues, word)
                self.fails(issues + "\n" + word, says="ISSUES")
                self.fails(word, says="no PASS")
                self.fails(word, issues, says="ISSUES")
                self.fails(reviewed("A: ISSUES, P1", OTHER), word, says="no PASS")
                self.fails(reviewed("none"), word, says="no PASS")
                self.fails(reviewed("A: partial, stopped"), word, says="A: unclear")
                self.fails(issues, reviewed("B: partial, stopped"), word, reviewed("B: PASS, nothing"), says="A: ISSUES")
                self.passes(issues, reviewed("B: partial, stopped"), reviewed("B: PASS, nothing"), word)
        good = WORD % FULL
        for word in (WORD % OTHER, WORD % "", WORD % FULL[:6], good.replace("P1, P3 |", "|"), good.replace("P1, P3", "all"),
                     good.replace("P1", "D1-"), good.replace("P1", "-P3"), good.replace("P1", "D1--P3"), good.replace("P1", "D1-P"),
                     good.replace("2026-12-24", ""), good.replace("2026-12-24", "2026-13-24"),
                     good.replace("2026-12-24", "today"), good.replace("owner, ", ""), good.replace("owner", "lead"),
                     good.split(': "')[0], good.split(' "')[0], good.split(' "')[0] + ' ""', good.split(' "')[0] + ' " "',
                     good.split(' "')[0] + ' "" | note: "merge"', good + ' "and"', good + ".", good.replace("merge it", 'merge "it"'),
                     good.replace("12-24:", "12-24 99:99:"), good.replace("12-24:", "12-24 24:00:"),
                     good.replace("12-24:", "12-24 10:30 UTC:"), good.replace("2026-12-24", "2026-02-29"),
                     good.replace('"', ""), good + " | more", good.replace(" | owner", "\n  | owner"), "  " + good,
                     good.replace("- Accepted", "- Done: accepted"), "| U1 | accepted residual " + FULL + " |"):
            with self.subTest(word=word):
                self.fails(issues, word, says="ISSUES")
        self.fails(issues, after=[good])
        self.fails(issues, same=[good])

    def test_the_words_of_the_owner_do_not_cover_a_later_issues(self):
        self.fails(reviewed("A: ISSUES, P1"), WORD % FULL, reviewed("B: ISSUES, P4"), says="B: ISSUES")
        self.passes(reviewed("A: ISSUES, P1"), WORD % FULL, reviewed("B: PASS, nothing"))

    def test_every_merge_of_a_run_and_no_other_command(self):
        good, other = reviewed("A: PASS, nothing"), reviewed("A: PASS, nothing", OTHER)
        two = "git merge %s && git merge %s" % (FULL, OTHER)
        self.passes(good, other, run=two)
        self.fails(good, run=two, says=OTHER)
        self.fails(other, run=two, says=FULL)
        for run in ("git merge --abort", "git -C ../r merge --quit", "git log " + FULL, "make x"):
            with self.subTest(run=run):
                self.passes(run=run)

    def test_a_short_sha_fits_either_way_round(self):
        short, twin = FULL[:7], FULL[:7] + "f" * 33
        self.passes(reviewed("A: PASS, nothing"), run="git merge " + short)
        self.passes(reviewed("A: PASS, nothing"), run="git merge " + FULL.upper())
        self.passes(reviewed("A: PASS, nothing", short))
        self.passes(reviewed("A: PASS, nothing", short), reviewed("none", FULL[:12]), run="git merge " + FULL[:9])
        for size in (40, 41, 63, 64):
            self.passes(reviewed("A: PASS, nothing", SHA64[:size]), run="git merge " + SHA64)
        self.fails(reviewed("A: PASS, nothing", FULL[:6]), says="A: unclear")
        for size in (4, 6):
            self.fails(reviewed("A: PASS, nothing"), reviewed("B: ISSUES, P1", FULL[:size]), says="B: unclear")
            self.passes(reviewed("A: PASS, nothing"), reviewed("B: ISSUES, P1", OTHER[:size]))
        seen = "- Done: read " + twin
        self.fails(reviewed("A: PASS, nothing"), seen, run="git merge " + short, says="two different shas")
        self.fails(reviewed("A: PASS, nothing", short), seen, says="unclear")
        self.fails(reviewed("A: ISSUES, P1"), WORD % short, seen, says="A: ISSUES")
        self.passes(reviewed("A: ISSUES, P1"), WORD % short)
        self.fails(reviewed("A: PASS, nothing"), reviewed("B: ISSUES, P1", short), seen, says="B: unclear")
        self.passes(reviewed("A: PASS, nothing"), seen)

    def test_a_merge_in_a_fence_counts_for_a_prefix_of_two_shas(self):
        short = reviewed("A: PASS, nothing", FULL[:7])
        for sha, fits in ((FULL[:7] + "f" * 33, False), (OTHER, True), (FULL[:12], True)):
            merge = FENCED % intent("lead", "git merge " + sha, "../r@1a2b3c4", "none", "exit")
            with self.subTest(sha=sha):
                failures, _ = self.merged(short, reviewed("A: PASS, nothing", OTHER), after=[merge])
                if fits:
                    self.assertEqual(failures, [])
                else:
                    self.assertEqual([f.split(":")[0] for f in failures], ["K6 log.md entry 4", "K6 log.md entry 5"])

    def test_a_merge_that_did_not_happen_needs_no_evidence(self):
        end = "- Result: %s | new files: as listed (intent <n>)"
        for result in ("fail - conflict", "failed: conflict", "blocked - no review", "Fail"):
            with self.subTest(result=result):
                self.passes(after=[end % result])
        for result in ("pass - merged", "pass - fail of the check", "failsafe merged", "interrupted: x", "unknown"):
            with self.subTest(result=result):
                self.fails(after=[end % result])
        self.fails()
        self.fails(after=["- Result: running - fail (intent <n>)"])
        self.passes(after=[FENCED % (end % "fail - x")])        # K2 and K3 read it, so it closes the Intent
        for result in ([end % "fail - x", end % "pass - merged"], ["- Result: fail - x (intent <n>)"],
                       ["- Result: fail - x | new files: undeclared: a (intent <n>)"]):        # K2 or K3 fails too
            with self.subTest(result=result):
                failures, _ = self.merged(after=result)
                self.assertTrue([f for f in failures if f.startswith("K6 ")], failures)

    def test_a_result_that_leaves_the_intent_open_exempts_nothing(self):
        for result in ("- Result: fail - conflict\n  | new files: as listed (intent <n>)",
                       "- Result: fail - conflict | new files: as listed\n  (intent <n>)"):
            with self.subTest(result=result):
                self.fails(after=[result])
                self.assertEqual(len(self.checker.opened), 1)
        self.passes(after=["- Result: fail - conflict | new files: as listed (intent <n>)\n  more text"])
        self.assertEqual(self.checker.opened, [])

    def test_a_failed_result_exempts_one_merge_and_no_chain(self):
        good, other = reviewed("A: PASS, nothing"), reviewed("A: PASS, nothing", OTHER)
        one, end = "git merge --no-ff " + FULL, ["- Result: fail - x | new files: as listed (intent <n>)"]
        for run in (one, "git -C ../r merge %s -m 'a && b; c'" % FULL):
            with self.subTest(run=run):
                self.passes(run=run, after=end)
        for run in (one + " && make test", one + "; make test", one + ";", "make x && " + one, one + " && git merge " + OTHER,
                    one + "; git merge " + OTHER, one + " && git merge --abort"):
            with self.subTest(run=run):
                self.fails(run=run, after=end, says=FULL)
                self.passes(good, other, run=run, after=end)

    def test_an_old_kit_gives_a_note(self):
        for kit in ("- Kit: 0.1.12", "- Kit: 0.1.9", "- Kit: 0.1.11 (read from the manifest)", "Kit: 0.1.11",
                    "- Kit: 0.1.13\n- Kit: 0.1.11", "- Kit changed: 0.1.11 -> 0.1.12", "- Kit: x\n- Kit: 0.1.12",
                    "- Kit: 0.1.12\n- Kit kept: 0.1.13", "- Kit: 0.1.12\n- Done: the kit changed: 0.1.13"):
            with self.subTest(kit=kit):
                failures, notes = self.merged(kit=kit)
                self.assertEqual((failures, len(notes)), ([], 1))
                self.assertTrue(notes[0].startswith("note: K6 "), notes)
        for kit in ("- Kit: 0.1.13", "- Kit: 0.2.0", "- Kit: 1.0.0", None, "- Kit: unknown (no manifest)", "- Kit: 0.1",
                    "- Kit:", "- Kit: 0.1.11\n- Kit: 0.1.13", "- Kit: 0.1.11\n- Kit: unknown", FENCED % "- Kit: 0.1.11",
                    "- Kit:0.1.11", "- Kit:  0.1.11", "- Kit: 0.1.11\n  - Kit: 0.1.13", "- Kit: 0.1.11\n**Kit:** 0.1.13",
                    "- Kit: 0.1.11\n- Kit changed: 0.1.11 -> 0.1.13 (read from disk)", "- Kit: 0.1.11\n  - Kit changed: 0.1.9 -> 0.1.11",
                    "- Kit: 0.1.11\n- Kit changed: 0.1.13", "- Kit: 0.1.11\n- Kit changed to 0.1.13", "- Kit: 0.1." + "9" * 5000,
                    "- Kit: 0.1.%s11" % ("0" * 5000), "- Kit: 0.1.11\n```\n- Kit: 0.1.13", "- Kit kept: 0.1.11"):
            with self.subTest(kit=kit):
                self.fails(kit=kit)
        self.fails(after=["- Kit: 0.1.11"])
        self.fails(same=["- Kit: 0.1.11"])
        self.assertEqual(len(self.merged(kit="- Kit: 0.1.11", after=["- Kit: 0.1.13"])[1]), 1)
        done = "- Result: pass - merged | new files: as listed (intent 2)\n"
        merge = intent("lead", "git merge " + OTHER, "../r@1a2b3c4", "none", "exit")
        failures, notes = self.merged(kit="- Kit: 0.1.12", after=[done + "- Kit changed: 0.1.12 -> 0.1.13\n" + merge])
        self.assertEqual((len(failures), len(notes)), (1, 1))       # each merge has the kit above it
        self.assertIn(OTHER, failures[0])
        self.passes(reviewed("A: PASS, nothing"), kit="- Kit: 0.1.11")

    def test_a_note_leaves_the_exit_code(self):
        for kit, code, start in (("- Kit: 0.1.12", 0, "note: K6 "), ("- Kit: 0.1.13", 1, "K6 ")):
            with self.subTest(kit=kit):
                self.merged(kit=kit)
                proc = subprocess.run([sys.executable, str(ROOT / "tools" / "focus_check.py"), str(self.checker.folder)],
                                      capture_output=True, text=True, timeout=10)
                self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
                self.assertTrue(proc.stdout.startswith(start), proc.stdout)

    def test_the_kit_reader_is_found_and_leaves_no_bytecode(self):
        self.merged(kit="- Kit: 0.1.12")
        tools = Path(self.tmp) / "tools"
        tools.mkdir()
        for name in ("focus_check.py", "kit_version_check.py"):
            shutil.copy(str(ROOT / "tools" / name), str(tools / name))
        env = {name: value for name, value in os.environ.items() if not name.startswith("PYTHON")}
        env["PYTHONPYCACHEPREFIX"] = str(Path(self.tmp) / "cache")        # some builds keep it far from the source
        # -I takes the folder of the script off the path, and with it the variables of Python
        (Path(self.tmp) / "link.py").symlink_to(tools / "focus_check.py")
        for script in (tools / "focus_check.py", Path(self.tmp) / "link.py"):
            proc = subprocess.run([sys.executable, "-I", str(script), str(self.checker.folder)],
                                  capture_output=True, text=True, timeout=10, env=env)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        proc = subprocess.run([sys.executable, str(tools / "focus_check.py"), str(self.checker.folder)],
                              capture_output=True, text=True, timeout=10, env=env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(sorted(p.name for p in tools.iterdir()), ["focus_check.py", "kit_version_check.py"])

        def files(folder):                           # what cannot be looked at is no proof: every error comes out
            with os.scandir(folder) as entries:
                for entry in entries:
                    yield from files(entry.path) if stat.S_ISDIR(os.lstat(entry.path).st_mode) else [entry.name]
        found = lambda: [name for name in files(self.tmp) if name.startswith("kit_version_check.c")]
        self.assertEqual(found(), [])
        cache = Path(self.tmp) / "cache"
        (cache / "in").mkdir(parents=True, exist_ok=True)
        (cache / "in" / "kit_version_check.c").write_bytes(b"")
        self.assertEqual(found(), ["kit_version_check.c"])
        for name in ("scandir", "lstat"):
            real = getattr(os, name)

            def refuse(path, *rest, **kw):
                if str(path) == str(cache):
                    raise PermissionError(path)
                return real(path, *rest, **kw)
            with mock.patch.object(os, name, refuse):
                self.assertRaises(PermissionError, found)

    def test_a_fenced_block_is_no_evidence(self):
        good, issues = reviewed("A: PASS, nothing"), reviewed("A: ISSUES, P1")
        self.fails(FENCED % good, says="no PASS")
        self.fails("~~~ text\n%s\n```\n~~~" % good, says="no PASS")
        self.fails(issues, FENCED % (WORD % FULL), says="ISSUES")
        self.passes(good, FENCED % issues)
        self.passes(FENCED % issues, good)

    def test_a_fence_that_hides_entries_fails(self):
        good, issues = reviewed("A: PASS, nothing"), reviewed("A: ISSUES, P1")
        self.fails(good, "```\nx", issues, says="cannot be judged")
        self.fails(good, "```\nx", issues + "\n```", says="cannot be judged")
        self.passes(good, after=["```\nx"])

    def test_evidence_above_the_first_intent_counts(self):
        # the merge is the first Intent of each log here; the entries above it are outside K1 to K5
        self.passes(reviewed("A: PASS, nothing"))
        self.assertEqual(self.checker.first, 3)

    def test_the_texts_say_what_k6_reads(self):
        for name in (("docs", "reference.md"), ("docs", "parts.md")):
            self.assertIn("for each merge Intent of `log.md`", " ".join(kit_text(*name).split()))
            self.assertNotIn("each merged sha", kit_text(*name))
        self.assertIn("K6 does not check that the owner's word names every open finding, and does not see a merge that failed "
                      "with a conflict and that a later `git commit` lands.", " ".join(kit_text("docs", "reference.md").split()))
        for name, says, count in ((("docs", "not-verified.md"), "K6 of `tools/focus_check.py`, when run, looks only for a logged PASS or owner's "
                            "word on a merge's sha; under `Kit:` 0.1.12 or older it only notes a miss.", 2),
                           (("docs", "images", "focus-check.svg"), "K6, merge evidence, has no box: ", 2),
                           (("docs", "images", "intent-line.svg"), "A sixth, K6, looks for the review behind each merge Intent. "
                            "It proves form, not truth.", 1)):
            text = " ".join(kit_text(*name).split())
            self.assertIn(says, text)
            self.assertEqual(text.count("K6"), count, name)       # and no other claim
        # Not every merge Intent has evidence: see the tests of a failed merge and of an old kit.
        for name in (("docs", "reference.md"), ("docs", "images", "focus-check.svg")):
            self.assertIn("each merge Intent of log.md has a passing review or the owner's word in an earlier entry; a single merge "
                          "whose Result says that it failed needs none, and under kit 0.1.12 or older a miss is only noted.",
                          " ".join(kit_text(*name).split()))
        self.assertIn("looks in `log.md` for a passing review or the owner's word before each merge Intent (K6)",
                      " ".join(kit_text("docs", "not-verified.md").split()))

    def test_help_and_the_example_state_the_forms(self):
        tool = [sys.executable, str(ROOT / "tools" / "focus_check.py")]
        help_text = subprocess.run(tool + ["--help"], capture_output=True, text=True).stderr
        example = kit_text("examples", "focus", "log.md")
        for text in (help_text, example):
            for form in ("- Commit: ", "- Reviews: ", '- Accepted residual: <', '| findings: <numbers> | owner, <date>: "<words>"',
                         "arbiter confirm <model>"):
                self.assertIn(form, text)
        for limit in ("K6 cannot see that a verdict is true", "that they name every open finding", "only a merger's own record names",
                      "that a later `git commit` lands", "under fewer than 4 digits", "then, in an entry after it, the owner's word"):
            self.assertIn(limit, help_text)
        self.assertNotIn("K6", subprocess.run(tool, capture_output=True, text=True).stderr)


class Usage(Base):
    def test_unreadable_folder_is_exit_two(self):
        proc = subprocess.run([sys.executable, str(ROOT / "tools" / "focus_check.py"),
                               os.path.join(self.tmp, "nowhere")], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)

    def test_folder_without_log_is_exit_two(self):
        proc = subprocess.run([sys.executable, str(ROOT / "tools" / "focus_check.py"), self.tmp],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)

    def test_no_argument_is_exit_two(self):
        proc = subprocess.run([sys.executable, str(ROOT / "tools" / "focus_check.py")],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 2)

    def test_failure_is_exit_one_with_one_line_each(self):
        folder = build(self.tmp, log=sub(LOG, 1, "| stop: worktree exists", "| stop: "))
        proc = subprocess.run([sys.executable, str(ROOT / "tools" / "focus_check.py"), str(folder)],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual([l for l in proc.stdout.splitlines() if l.startswith("K")],
                         ["K1 log.md entry 1: Intent: `stop:` is empty"])

    def test_the_tool_changes_nothing(self):
        folder = build(self.tmp)
        before = sorted((p.name, p.stat().st_mtime_ns) for p in Path(folder).rglob("*"))
        focus_check.Checker(folder).run()
        after = sorted((p.name, p.stat().st_mtime_ns) for p in Path(folder).rglob("*"))
        self.assertEqual(before, after)

    def test_no_argument_prints_the_usage(self):
        proc = subprocess.run([sys.executable, str(ROOT / "tools" / "focus_check.py")],
                              capture_output=True, text=True)
        self.assertIn("Usage: focus_check.py <focus folder>", proc.stderr)

    def run_tool(self, folder):
        return subprocess.run([sys.executable, str(ROOT / "tools" / "focus_check.py"), str(folder)],
                              capture_output=True, text=True, timeout=10)

    def assertExitTwo(self, proc, name):
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        self.assertIn(name, proc.stderr)

    def test_undecodable_log_is_exit_two(self):
        folder = build(self.tmp)
        with open(str(folder / "log.md"), "ab") as handle:
            handle.write(b"\n\xff\n")
        self.assertExitTwo(self.run_tool(folder), "log.md")

    def test_marker_that_is_not_a_regular_file_is_exit_two(self):
        folder = build(self.tmp, marker=None)
        marker = folder / "HANDED-BACK"
        for kind in ("folder", "fifo", "broken link") if hasattr(os, "mkfifo") else ("folder", "broken link"):
            with self.subTest(kind=kind):
                if kind == "folder":
                    marker.mkdir()
                elif kind == "fifo":
                    os.mkfifo(str(marker))
                else:
                    os.symlink("nowhere", str(marker))
                self.assertExitTwo(self.run_tool(folder), "HANDED-BACK")
                if kind == "folder":
                    marker.rmdir()
                else:
                    marker.unlink()

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no FIFO on this system")
    def test_marker_swapped_for_a_fifo_at_the_open_is_exit_two(self):
        folder = build(self.tmp)
        code = ("import os, sys\n"
                "sys.path.insert(0, sys.argv[1])\n"
                "import focus_check\n"
                "real = os.open\n"
                "state = []\n"
                "def wrapped(path, *args, **kw):\n"
                "    if not state and str(path).endswith('HANDED-BACK.12'):\n"
                "        state.append(1)\n"
                "        os.remove(path)\n"
                "        os.mkfifo(path)\n"
                "    return real(path, *args, **kw)\n"
                "os.open = wrapped\n"
                "sys.exit(focus_check.main(['focus_check', sys.argv[2]]))\n")
        proc = subprocess.run([sys.executable, "-c", code, str(ROOT / "tools"), str(folder)],
                              capture_output=True, text=True, timeout=10)
        self.assertExitTwo(proc, "HANDED-BACK.12")

    def test_an_error_at_the_close_is_exit_two(self):
        folder = build(self.tmp)
        code = ("import os, sys\n"
                "sys.path.insert(0, sys.argv[1])\n"
                "import focus_check\n"
                "real = os.close\n"
                "def wrapped(fd):\n"
                "    real(fd)\n"
                "    raise OSError(5, 'close failed')\n"
                "def read(path, fixed=focus_check.read_text):\n"
                "    os.close = wrapped\n"
                "    try:\n"
                "        return fixed(path)\n"
                "    finally:\n"
                "        os.close = real\n"
                "focus_check.read_text = read\n"
                "sys.exit(focus_check.main(['focus_check', sys.argv[2]]))\n")
        proc = subprocess.run([sys.executable, "-c", code, str(ROOT / "tools"), str(folder)],
                              capture_output=True, text=True, timeout=10)
        self.assertExitTwo(proc, "log.md")
        self.assertEqual(len(proc.stderr.splitlines()), 1, proc.stderr)

    def test_record_that_is_a_folder_is_exit_two(self):
        folder = build(self.tmp)
        (folder / "intents" / "U3-1.md").unlink()
        (folder / "intents" / "U3-1.md").mkdir()
        self.assertExitTwo(self.run_tool(folder), "U3-1.md")

    def test_records_folder_that_is_a_broken_link_is_exit_two(self):
        log = [entry(1, intent("U1", "agent implementer", "../r@abcdef1", "intents/U1-1.md", "done"))]
        folder = build(self.tmp, log=log, records={}, marker=None)
        self.assertEqual(self.run_tool(folder).returncode, 0)
        (folder / "intents").rmdir()
        self.assertEqual(self.run_tool(folder).returncode, 0)
        os.symlink("nowhere", str(folder / "intents"))
        self.assertExitTwo(self.run_tool(folder), "intents")

    def test_charter_link_loop_turns_k2_on(self):
        folder = build(self.tmp, charter=False, next_md="")
        os.symlink("charter.md", str(folder / "charter.md"))
        proc = self.run_tool(folder)
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertTrue([l for l in proc.stdout.splitlines() if l.startswith("K2 next.md")], proc.stdout)

    def test_no_call_hides_an_error(self):
        source = (ROOT / "tools" / "focus_check.py").read_text(encoding="utf-8")
        for needle in ("is_file(", "is_dir(", "exists(", "os.path.isdir", ".read_text(",
                       'errors="replace"', 'errors="ignore"', "getattr(", "import shlex"):
            with self.subTest(needle=needle):
                self.assertNotIn(needle, source)
        self.assertEqual(set(re.findall(r"os\.path\.(\w+)", source)), {"samestat"})
        self.assertEqual(re.findall(r"\.resolve\((?!strict=True\))", source), [])

    @unittest.skipIf(os.name == "nt" or not hasattr(os, "symlink"),
                     "the failure is injected through os.readlink, which Windows does not use")
    def test_an_error_on_the_way_to_the_folder_is_exit_two(self):
        real = Path(self.tmp).resolve() / "real"
        build(real)
        link = real.parent / "link"
        os.symlink("real", str(link))
        self.assertEqual(self.run_tool(link).returncode, 0)
        code = ("import os, sys\n"
                "sys.path.insert(0, sys.argv[1])\n"
                "import focus_check\n"
                "def broken(*args, **kw):\n"
                "    raise OSError(5, 'link lookup failed')\n"
                "os.readlink = broken\n"
                "sys.exit(focus_check.main(['focus_check', sys.argv[2]]))\n")
        proc = subprocess.run([sys.executable, "-c", code, str(ROOT / "tools"), str(link)],
                              capture_output=True, text=True, timeout=10)
        self.assertExitTwo(proc, str(link))
        self.assertEqual(len(proc.stderr.splitlines()), 1, proc.stderr)


def kit_text(*parts):
    return (ROOT.joinpath(*parts)).read_text(encoding="utf-8")


def part_order(line):
    return [m.group(1) for m in re.finditer(r"\b(run|at|files|stop):", line)]


class PartOrder(unittest.TestCase):
    """The four part names stand in the same order in the three places that show the form."""

    def first_form_line(self, text, start):
        for line in text.splitlines():
            if start in line and part_order(line)[:4] == list(focus_check.PARTS):
                return line
        self.fail("no line with %r and the four parts in order" % start)

    def test_same_order_in_conduct_implementer_and_example(self):
        forms = {
            "conduct": self.first_form_line(kit_text("kit", "skills", "conduct.md"), "- Intent, a field"),
            "implementer": self.first_form_line(kit_text("kit", "agents", "implementer.md"), "I<k> |"),
            "example": self.first_form_line(kit_text("examples", "focus", "log.md"), "- Intent:"),
        }
        for name, line in forms.items():
            self.assertEqual(part_order(line)[:4], ["run", "at", "files", "stop"], name)

    def test_a_swapped_order_is_found(self):
        self.assertNotEqual(part_order("x | run: a | files: b | at: c | stop: d")[:4], list(focus_check.PARTS))

    def test_next_example_has_the_intent_line(self):
        self.assertTrue(any(l.startswith("Intent: ") for l in kit_text("examples", "focus", "next.md").splitlines()))


def conduct_find_command():
    text = kit_text("kit", "skills", "conduct.md")
    found = re.search(r"`(find <the at: folder>[^`]*-cnewer[^`]*)`", text)
    return found.group(1) if found else None


@unittest.skipUnless(shutil.which("find"), "no find on this machine")
class FindCnewerStep(unittest.TestCase):
    """The compare of conduct.md ("After the run") on this machine's find.

    The Linux step: run this file on a Linux machine (GNU find). On BSD find
    the same assertions hold."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cnewer-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        base = Path(self.tmp)
        self.work = base / "work"
        self.focus = base / "focus"
        self.scratch = base / "scratch"
        for d in (self.work, self.focus / "intents", self.scratch, self.work / ".git"):
            d.mkdir(parents=True)

    def listed(self):
        command = conduct_find_command()
        self.assertIsNotNone(command, "conduct.md has no find compare")
        command = command.replace("<the at: folder> <focus folder> <its scratch folder>",
                                  "%s %s %s" % (self.work, self.focus, self.scratch))
        command = command.replace("<n>", "1")
        proc = subprocess.run(command, shell=True, cwd=str(self.focus), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        paths = sorted(os.path.relpath(p, self.tmp) for p in proc.stdout.split("\n") if p)
        # the stamp may be listed: conduct.md puts it on the closed list
        return [p for p in paths if p != os.path.join("focus", "intents", "1.stamp")]

    def test_cnewer_lists_what_changed_after_the_stamp(self):
        (self.work / "before.txt").write_text("x")
        (self.work / ".git" / "before-git").write_text("x")
        time.sleep(1.2)
        (self.focus / "intents" / "1.stamp").write_text("")
        time.sleep(1.2)
        (self.work / "new.txt").write_text("x")
        (self.work / ".git" / "obj").write_text("x")
        (self.scratch / "run.log").write_text("x")
        (self.work / "newdir").mkdir()
        (self.work / "newdir" / "inside.txt").write_text("x")
        # a copy that keeps an old modification time (cp -p, rsync -t, tar x)
        old = self.work / "copied.txt"
        old.write_text("x")
        os.utime(str(old), (1_000_000_000, 1_000_000_000))
        self.assertEqual(self.listed(), sorted([
            "work/new.txt", "scratch/run.log", "work/newdir/inside.txt", "work/copied.txt"]))

    def test_nothing_after_the_stamp_lists_nothing(self):
        (self.work / "before.txt").write_text("x")
        time.sleep(1.2)
        (self.focus / "intents" / "1.stamp").write_text("")
        self.assertEqual(self.listed(), [])


if __name__ == "__main__":
    unittest.main()
