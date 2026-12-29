---
name: integrate
description: Merge a feature's reviewed units in dependency order with a separate merger, check each head against the reviewed sha, run the full check once, and account for every file.
---

Loaded kit: 0.1.13

# Integrate

## Roles

- **Lead**: starts the merger and reads its report.
- **Merger**: a fresh agent that wrote none of the units. It never fixes a unit's logic. Its brief carries the implementer's "Intent lines" section and names its record in the integration worktree. It runs on the reviewer's model (`--role reviewer`).

## Steps

1. **Start only when ready.** Every unit in the batch has a valid `VERDICT: PASS` on its head sha with a finished review (`quick-lane.md`, step 8), no blocker or important finding open and no replacement spar owed (`spar.md` step 8), recorded in `log.md` (`handover.md`). A unit that needed two model families also has, on that sha, either the spar's `merge: yes` or an arbiter confirm `VERDICT: PASS` from a family other than that of whoever made the head commit (the first author, or a fresh run that applied an arbiter fix, `arbiter.md`; the lead logs that family with the head); one side's PASS is not enough. The one exception is an `accepted-residual` on that sha (`quick-lane.md`, "Rounds"): it stands in for each `PASS` above, `merge: yes` and a closed finding; a finished review (for two families: that spar or confirm) is still needed.
2. **Check the heads.** For each unit, compare its branch head with the sha its review passed or its `accepted-residual` names. If they differ, stop and report.
3. **Take the order** from the dependencies in `units.md` (`split.md`), independent units in row order.
4. **Make one integration worktree** (the lead makes it, as in `quick-lane.md`, step 2) from the current tip of the target branch (the merge rule in `conduct.md`); write down that sha. Merge each unit in order by its reviewed sha, never by branch name (`git merge --no-ff <reviewed sha>`), and never by rewriting a unit's commits.
5. **Conflicts.** Resolve one only when both units' intents survive unchanged; else stop and give the lead two options. A generated file that conflicts is resolved by running its generator, never by hand.
6. **Write `integration.md`** in the focus folder: merge order, unit shas, every conflict with its resolution.
7. **Run the full check once** on the integration worktree, and once on the base: the target branch sha of step 4 (again if step 10 changes it). A project's gate script, if any, starts with `python3 <kit>/tools/gate_inputs.py <pins.json>` (`<kit>`: `budget.md`; form: `<kit>/docs/gate-inputs.md`) and stops unless that exits 0, in a fresh checkout (the pins' `repo`, at their `head`): an untracked file, `.kumite/` too, fails it. The run before a gate executes the gate's own steps in every form that the gate uses (Python versions, temp folder, mounts), not a similar command; the gate's brief lists each form with its result from before the gate. The gate keeps the whole output of an ordinary check that fails. In a split check each planned test file starts and ends exactly once, all on one head; run them side by side on one machine before spreading over machines. The merger (the lead, if it cannot redirect output) saves each full output in the focus folder and keeps the summary lines. After the run, count and name the skipped tests: one not on the unit's list of allowed skips, fixed before the review, holds the merge; with no list, one that the base run does not skip does.
8. **A failure** also on the base is recorded as already present (not given to a unit, does not block) only if on both the check ran to its end, with no fail-fast, and the same tests fail; otherwise stop and report. A new failure sends the unit whose files it touches back to `running`. Before anyone calls a failure "by chance", they compare the environments of the green and the red run.
9. **Review the result.** The integration commit needs its own review; where the route used a spar, it needs a passing spar, both sides. Go on only with a valid `VERDICT: PASS` on the integration sha and no blocker or important finding open. An `accepted-residual` on that sha stands in for the `PASS`, the passing spar and a closed finding; the review, or the spar where the route used one, must be finished. An incomplete review, or one with open findings not accepted, is not a pass: fix and review again.
10. **Check the target branch.** Run `git merge-base --is-ancestor <target branch> <integration sha>`. If it fails, merge that branch in, run the check again and review the new commit (step 9).
11. **Hand over** to the owner: the integration sha, merge order, check summary and landing command: `git merge --ff-only <integration sha>`. Never push. Land the reviewed integration result on the target, by the merge rule in `conduct.md` (it says when approval is needed); an accepted residual on that sha lands only on the owner's recorded word asking for the merge, own branch too (`quick-lane.md`, "Rounds"). Otherwise stop and hand over.
12. **Clean up.** Once the merge is confirmed in the target, for each unit that landed, the lead cleans up what this unit made, reading again before each removal; a failed check or an answer it cannot read means keep: `log.md` shows this feature's lead created the worktree or folder; the path is not a link; no row of `units.md` or `next.md` uses it; `lsof +D <path>` exits 1 with no output and no error text (any other failure counts as in use); for a worktree, its head is merged and only the unit's own records are untracked, changed or ignored, and, if a `restart` ruling reused it, the owner has also ruled its removal (`oversee.md`). For each run of the unit, mask the record as `conduct.md` says; remove the original only if the masked text has the sha256 of the archived copy in `intents/`. Then `focus_doctor.py` (`handover.md`) must print the worktree as `merged and clean`: unused, head in the focus folder's branch or local `main` (else `master`), nothing changed, untracked or ignored that git shows (it hides edits marked `assume-unchanged`). For another target, also run `git merge-base --is-ancestor <head> <target>`. Run `git worktree remove` without `--force`; the branch stays. Remove only this unit's temp folders; the feature's scratch folder stays until it is closed. Log what you keep and why. Never delete a lock, a log or raw output to make a tree look clean. Only list what another unit, lead or person made.

## Shared checkout

When shared, read the whole staged diff before every commit, and let one agent commit at a time. A commit holds only its own work.

## Close-out

Account for every path in `git status` of each worktree: committed, handed over, or kept with a reason (step 12). Never delete a lock, a log or raw output to make a tree look clean.

## Not for

- A single unit, the first of a chain too: `split.md`, step 8.

## Not verified

Nothing checks this skill or the merger's record lines. More: https://github.com/alecuvalentin22/kumite/blob/main/docs/not-verified.md
