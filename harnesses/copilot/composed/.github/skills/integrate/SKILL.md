---
name: integrate
description: Merge a feature's reviewed units in dependency order with a separate merger, check each head against the reviewed sha, run the full check once, and account for every file.
---

# Integrate

Merge a feature's reviewed units together, in order, and check the result once. This is an ad hoc version: the lead follows it by hand and no command checks it.

## Roles

- **Lead**: starts the merger and reads its report.
- **Merger**: a fresh agent that wrote none of the units. It merges and checks. It never fixes a unit's logic. Its brief carries the implementer's "Intent lines" section and names its record in the integration worktree. The models command has no `merger` role: the merger runs on the reviewer's model (`--role reviewer`).

## Steps

1. **Start only when ready.** Every unit in the batch has a valid `VERDICT: PASS` on its head sha with no part of the review left unchecked (the reviewer says so in its findings when it could not check something), no blocker or important finding open and no replacement spar owed (`spar.md` step 8), recorded in `log.md` (`handover.md`). A unit that needed two model families also has, on that sha, either the spar's `merge: yes` or an arbiter confirm `VERDICT: PASS` from a family other than that of whoever made the head commit (the first author, or a fresh run that applied an arbiter fix, `arbiter.md`; the lead logs that family with the head); one side's PASS is not enough. The one exception is an `accepted-residual` on that sha (`quick-lane.md`, "Rounds"): it stands in for each `PASS` above, `merge: yes` and a closed finding; a finished review (for two families: that spar or confirm) is still needed.
2. **Check the heads.** For each unit, compare its branch head with the sha its review passed or its `accepted-residual` names. If they differ, stop and report: the new commits were not reviewed. Write the reviewed shas down.
3. **Take the order** from the dependencies in `units.md` (`split.md`). Units that do not depend on each other go in the order their rows stand in `units.md`.
4. **Make one integration worktree** (the lead makes it with `git worktree add`, as a sibling folder beside the checkout like the other worktrees) from the current tip of the target branch (the merge rule in `conduct.md`); write down that sha. Merge each unit in order by its reviewed sha, never by branch name (`git merge --no-ff <reviewed sha>`), and never by rewriting a unit's commits.
5. **Conflicts.** Resolve one only when both units' intents survive unchanged. If it needs a design choice, stop and give the lead two options; do not pick one. A generated file that conflicts is resolved by running its generator, never by hand.
6. **Write `integration.md`** in the focus folder: the merge order, each unit's sha, and every conflict and how it was resolved.
7. **Run the full check once** on the integration worktree, and once on the base: the target branch sha written down in step 4 (again on the newer sha if step 10 brings one in). The merger saves the full output of each to a file inside the focus folder and keeps the summary lines. If it cannot redirect output, the lead runs the check once and saves it.
8. **A failure** that is also there on the base is recorded as already present (not given to a unit, does not block) only if the check ran to its end on both, with no fail-fast, and the same tests fail on both; otherwise stop and report. A new failure belongs to the unit whose files it touches. The merger does not fix it; that unit goes back to `running`.
9. **Review the result.** The integration commit is a new commit: it needs its own review, and reviews of the units do not carry over, and so do not spars on the unit shas: where the route used a spar, the integration sha needs a passing spar, both sides, on its own sha. Go on only with a valid `VERDICT: PASS` on the integration sha and no blocker or important finding open. An `accepted-residual` on that sha stands in for the `PASS`, the passing spar and a closed finding; the review or spar must be finished. An incomplete review, or one with open findings not accepted, is not a pass: fix and review again.
10. **Check the target branch.** Run `git merge-base --is-ancestor <target branch> <integration sha>`. If it fails, the branch moved: merge it into the integration worktree, run the check again and review that new commit (step 9).
11. **Hand over** to the owner: the integration sha, the merge order, the check summary and the exact command to land it: `git merge --ff-only <integration sha>`, so only the reviewed commit lands. Never push. Land the reviewed integration result on the target, by the merge rule in `conduct.md` (it says when approval is needed); an accepted residual on that sha lands only on the owner's recorded word asking for the merge, own branch too (`quick-lane.md`, "Rounds"). Otherwise stop and hand over.

## Shared checkout

If several agents work in one checkout, read the whole staged diff before every commit, and let one agent commit at a time. A commit must hold only its own work.

## Close-out

Before you say done, account for every path in `git status` of each worktree: committed, handed over, or kept with a reason. Never delete locks, logs or raw output to make a tree look clean.

## Not for

- A single unit, including the first unit of a chain: it merges as the quick lane says (`split.md`, step 8).

## Not verified

This skill and the batch rule in step 1 have not been run live. Nothing checks the merger's record lines (limits of the compare: `conduct.md`, "Not verified").
