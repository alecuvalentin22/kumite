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
- has a hard list of files, one check command and a definition of done, as in a quick lane brief (`quick-lane.md`);
- is small enough for one review round: aim under about 300 changed lines;
- states which units it depends on, or "none".

Two units that may run at the same time never share a file. If they must, make one depend on the other.

## Steps

1. **Write the outcome.** One line for what the whole task delivers. With a focus folder (`handover.md`), this is the charter's goal.
2. **Cut it.** List the units. Name each one by what it delivers, not by the files it touches.
3. **Check each unit** against the four rules above. A unit that breaks one is split again or merged with its neighbour. If the whole task is one unit, say so and use the quick lane.
4. **Order them.** Write each unit's dependencies. A unit with no open dependency is ready.
5. **Write the unit table** (below).
6. **Run ready units.** Each ready unit runs as its own quick lane, in its own worktree, with its own brief. Ready units with no shared file run in parallel.
7. **Review.** Each unit is reviewed as the quick lane says. Where two model families must agree, use `spar.md`.
8. **Merge in dependency order.** A unit that merges alone, for example U1 of a chain whose U2 waits for it, merges as the quick lane says; then set the dependents' base sha to the new tip of the target branch (`conduct.md`). The target branch is the one the task names; with none named, the lead makes a feature branch from the default branch and that is the target, handed over and never merged into the default branch; under kumite, the lead's branch (`kumite.md`). When two or more units merge together, use `integrate.md`. A unit merges only after every unit it depends on has merged, and only if the target branch is an ancestor of its reviewed commit (`git merge-base --is-ancestor <target> <sha>`). If not, bring the unit onto the target, run its check on that result, and review that new commit before it merges; a review of the old commit does not carry over.
9. **Update the table** after every change of state.

## The unit table

Keep it in `units.md` in the feature's focus folder, `.kumite/focus/<feature>/units.md`. The lead of that feature keeps it: the main session, or the orchestrator that owns the folder. Every file in it must be inside the charter's scope.

| unit | files | depends on | base sha | check | state | wait |
|---|---|---|---|---|---|---|
| U1 add the parser | `src/parse.py`, `tests/test_parse.py` | none | `<sha>` | `python3 -m unittest tests.test_parse` | merged | |
| U2 use the parser in the command | `src/cli.py`, `tests/test_cli.py` | U1 | `<sha>` | `python3 -m unittest tests.test_cli` | running | `test -f /abs/.kumite/focus/<feature>/reports/U2-r1.md` |

States: `planned`, `running`, `review`, `merged`, `blocked`, `split`. A unit that was split keeps its row with state `split`, and names the new units in its row. Every unit that depended on it now depends on the new units instead; check that no unit depends on itself through others.

Each change of state also gets a log entry (`handover.md`), with the commit sha and the review verdicts.

The base sha is the commit a unit's worktree starts from. A unit with dependencies gets its base sha only when it becomes ready, set to a commit that holds every merged dependency (check with `git merge-base --is-ancestor <dependency merge sha> <base sha>`); never keep the sha from planning time. The `check` column is the unit's one check command.

Every unit that is waiting names, in `wait`, a shell command a fresh session can run to see whether the wait is over, and what its result means. `wait` commands use absolute paths. Never wait on a change of the worktree's HEAD: an implementer may commit several times before its check has run. Wait on the report file `reports/<unit>-r<n>.md` in the focus folder (`r<n>` is the run number: every new run of the unit or its review takes the next number, so a file from an earlier run never ends the wait), which the lead writes itself (the implementer works only in its own worktree) from the implementer's returned report: the head sha, the diff stat and the check output the lead read itself. For a unit in `review`, wait on the saved review answer, for example `test -s /abs/path/.kumite/focus/<feature>/reviews/<unit>-r<n>.txt`; the lead saves each review answer there. A wait with no command is a defect: fix the row.

**The board.** Status is read from `units.md`, never kept anywhere else. Only the feature's lead writes it. To see where things stand, read `units.md` of each focus folder and run each `wait` command. Do that before asking anyone a fact; ask only what the board cannot answer.

## Split again

A round is one implement or fix pass with its check, and the review of that result (the same as in `quick-lane.md`). Round 1 is the unit's first; each review after a fix is the next round. A review needed only because main moved is not a round. A whole spar counts as one review, and an agree is not a new finding.

If the unit's second review brings a blocker or important finding that the first review did not raise, the unit is too big: stop it, mark it `split`, and cut it into smaller units. Do not start a third round.

A unit that is not done after 2 rounds for any other reason (the check still fails, or an old finding is still open) is `blocked`, with the reason, as the quick lane says.

## Not for

- A task that already fits one quick lane brief.
- Design questions: decide the design first, then split.

## Not verified

Run live on 2026-12-22 in a scratch-clone test of the kit (before the later fixes); the revised text is not yet tested live. Not verified: nothing checks the table or the order, and it was not run with parallel units.
