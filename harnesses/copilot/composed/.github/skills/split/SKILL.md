---
name: split
description: Split a task into small units that merge alone, each with a file list, one check and a definition of done, and merge them in dependency order.
---

# Split

Before any spec or lane, the lead splits a task into small units. Small units review in one round, merge alone, and can run side by side. This is an ad hoc version: the lead follows it by hand and no command checks it.

## When to use

- A task touches more files, or more ideas, than one short brief can hold.
- A review of one piece keeps finding new important problems.

## What a unit is

Each unit:

- can be merged alone, and the project still works and passes its checks after it;
- has a hard list of files, one check command and a definition of done, as in a quick lane brief (`quick-lane.md`); a unit that changes no file (run a gate, an audit, a diagnosis) has a runner in place of the implementer and ends `done`;
- is small enough for one review round: aim under about 300 changed lines;
- states which units it depends on, or "none".

Two units that may run at the same time never share a file. If they must, make one depend on the other.

## Steps

1. **Write the outcome.** One line for what the whole task delivers. With a focus folder (`handover.md`), this is the charter's goal.
2. **Cut it.** List the units. Name each one by what it delivers, not by the files it touches. A disputed finding still gets a unit or an owner decision; never drop it.
3. **Check each unit** against the four rules above. A unit that breaks one is split again or merged with its neighbour. If the whole task is one unit, say so and use the quick lane.
4. **Order them.** Write each unit's dependencies. A unit with no open dependency is ready. For a resumed branch, check its real base now: `git log <target>..<branch>`; a branch built on another unit's unmerged commits depends on that unit. Its worktree checks out that branch (`git worktree add <path> <branch>`, no `-b`), and it is rebased or merged onto its fresh base sha before its check runs. After a `restart` ruling the old worktree and branch are reused and no `git worktree add` runs, once the old agent has ended (`oversee.md`).
5. **Write the unit table** (below).
6. **Run ready units.** Each ready unit runs as its own quick lane, in its own worktree, with its own brief. Ready units with no shared file run in parallel.
7. **Review.** Each unit is reviewed as the quick lane says. Where two model families must agree, use `spar.md`.
8. **Merge in dependency order.** A unit that merges alone, for example U1 of a chain whose U2 waits for it, merges as the quick lane says; then set the dependents' base sha to the new tip of the target branch (`conduct.md`). The target is set by the merge rule in `conduct.md`. When two or more units merge together, use `integrate.md`. A unit merges only after every unit it depends on has merged or ended `done`, and only if the target branch is an ancestor of its reviewed commit (`git merge-base --is-ancestor <target> <sha>`). If not, bring the unit onto the target, run its check on that result, and review that new commit before it merges; a review of the old commit does not carry over.
9. **Update the table** after every change of state.

## The unit table

Keep it in `units.md` in the feature's focus folder, `.kumite/focus/<feature>/units.md`. The lead of that feature keeps it: the main session, or the orchestrator that owns the folder. Every file in it must be inside the charter's scope.

| unit | files | depends on | base sha | check | done | state | wait |
|---|---|---|---|---|---|---|---|
| U1 add the parser | `src/parse.py`, `tests/test_parse.py` | none | `<sha>` | `python3 -m unittest tests.test_parse` | parser tests pass | merged | |
| U2 use the parser in the command | `src/cli.py`, `tests/test_cli.py` | U1 | `<sha>` | `python3 -m unittest tests.test_cli` | command uses the parser | running | `test -f /abs/.kumite/focus/<feature>/reports/U2-r1.md` |

States: `planned`, `running`, `review`, `merged`, `done` (finished with nothing to merge), `blocked`, `split`, `budget_exhausted`. A `blocked` unit's reason goes in its state cell, as `blocked (orphaned)` or `blocked (stopped)`; `blocked (orphaned)` counts toward the cap (`oversee.md`). A unit that was split keeps its row with state `split`, and names the new units in its row. Every unit that depended on it now depends on the new units instead; check that no unit depends on itself through others.

Each change of state also gets a log entry (`handover.md`), with the commit sha and the review verdicts.

The base sha is the commit a unit's worktree starts from. A unit with dependencies gets its base sha only when it becomes ready, set to a commit that holds every merged dependency (check with `git merge-base --is-ancestor <dependency merge sha> <base sha>`); never keep the sha from planning time. The `check` column is the unit's one check command.

Every unit that is waiting names, in `wait`, a shell command a fresh session can run to see whether the wait is over, and what its result means. `wait` commands use absolute paths: no `~`, no shell variable. Never wait on a change of the worktree's HEAD: an implementer may commit several times before its check has run. Wait on the implement report `reports/<unit>-r<n>.md` in the focus folder (`r<n>` is the run number: every new run of the unit or its review takes the next number, so a file from an earlier run never ends the wait), which the lead writes itself (the implementer works only in its own worktree) from the implementer's returned report: the head sha, the diff stat and the check output the lead read itself. For a unit in `review`, wait on the full verdict line of the saved review answer, for example `grep -Eq '^VERDICT: (PASS|ISSUES)$' /abs/path/.kumite/focus/<feature>/reviews/<unit>-r<n>.txt`, which a bare `VERDICT:` heading does not match; the lead saves each review answer there; the implement report and the review answer of one run never share a file name. A wait is met only by a result: a file or section is written only with a result, or the wait tests the result itself (for example the full verdict line with its value), never a heading that may be there without one. A file that exists before the step it waits for has run never meets the wait. For a spar, wait on each side's `<answer file>.exit` (`spar.md`). A wait with no command is a defect: fix the row.

**The board.** Status is read from `units.md`, never kept anywhere else. Only the feature's lead writes it. To see where things stand, read `units.md` of each focus folder and run each `wait` command. Do that before asking anyone a fact; ask only what the board cannot answer.

## Split again

A round is one implement or fix pass with its check, and the review of that result (the same as in `quick-lane.md`). Round 1 is the unit's first; each review after a fix is the next round. A review needed only because main moved is not a round. A whole spar counts as one review, and an agree is not a new finding: a spar that ends `merge: no` is one round, and its fix with a new spar is the next. A unit resumed from earlier work keeps its earlier review rounds in the count; with 2 or more, mark it `split` before its next review.

**Spec units.** A spec unit has no check command and no baseline run: its check is its review. Its file list may be one spec file. In the quick lane it skips the baseline and the check, and merges on its review alone. A spec unit meets "tested" for a clause only by naming the test (module and name) and the assertion it makes; a clause that names neither is untested. A spec for a checker (code whose answer is "pass" or "safe") says that every error counts as unsafe, lists each call it uses that can hide an error with what the checker does instead, and names a test for each class of error, not for one case. Spec units that run at once each write their own delta file; the lead folds them into the spec in dependency order.

If the unit's second review brings a blocker or important finding that the first review did not raise, the unit is too big: stop it, mark it `split`, and cut it into smaller units. Do not start a third round. Each cut of a spec unit adds an author and a spar (about 4 sessions): a chain deeper than 2 cuts goes to the owner before the next cut. A unit cut from a failed unit that fails its own spar or review again is not cut again: its chain stops and goes to the owner (under kumite, whoever started the lead), with the open findings.

**Chain budget.** A chain is a unit and every unit split off it, by a cut, an arbiter (b) unit or a new delta. A child keeps its parent's count: the chain has one count, kept in `log.md` by the lead, who charges each review to it before starting it, so two units cannot both take the 8th; a resumed lead first counts the chain's earlier reviews there. A chain gets at most 8 reviews; each review, spar session (each side, failed ones too), arbiter pass and confirm is one, though for rounds a whole spar is still one review. A review needed only because main moved counts too. This stops a chain like D6, which took 8 reviews by splitting off one unit after another. At the 8th, nothing more is started on the chain. When every review started on it has its result, the lead fixes the open findings by hand or accepts them as known limits, logs which, and sends the chain to the owner to merge as one list: one line per open finding on any of its units, each with a default (accept as a known limit, fix by hand, or drop). A hand fix is unreviewed and an accepted finding stays open, so `integrate.md` cannot take it. A chain whose 8th review passes clean, with no finding open on any of its units, still needs the owner to merge: it goes up as "none open". Every other limit here stays; the first one reached applies.

A unit that is not done after 2 rounds for any other reason (the check still fails, or an old finding is still open) is `blocked`, with the reason, as the quick lane says.

## Not for

- A task that already fits one quick lane brief.
- Design questions: decide the design first, then split.

## Not verified

Run live on 2026-12-22 in a scratch-clone test of the kit (before the later fixes); the revised text is not yet tested live. The wait-file names, the result-only wait, the tested-clause rule and the cut limits are new and not run live. The chain budget was not run live. Not verified: nothing checks the table or the order, and it was not run with parallel units. Nothing checks the checker rule; it holds by review only.
