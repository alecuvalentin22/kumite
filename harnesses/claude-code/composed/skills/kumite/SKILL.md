---
name: kumite
description: Entry point for any request that starts with 'use kumite' or 'kumite'. It picks the route (quick lane, split, conduct, integrate, focus folder, spar, arbiter, budget), works in a new worktree, reviews, and stops before any push or deploy.
---

# Kumite

The entry point: the user writes "use kumite: <task>" or "kumite <task>", and the lead picks the route, works in a new worktree, reviews, and stops before anything leaves the machine.

## When to use

- A request starts with "use kumite" or "kumite", followed by a task.
- The user does not name a route. The lead picks it and does not ask.

## Steps

1. **Read.** Read the task, the repo it names, and the repo's `CLAUDE.md` or `AGENTS.md`. The repo's rules win over this file, except step 4 (worktree), step 6 (the target is the lead's branch) and step 7 (stop), which always hold.
2. **Check the facts.** The task, the repo and a way to check the result must be known. If one is missing, ask once (see "Questions"). Name too each fact from outside the repo and the task that the work needs (what a tool or library documents at the version in use): the researcher answers it (step 6). Work out the `Kit:` value (`quick-lane.md`, "Roles") now and again before each new unit, as the kit can be updated while the session runs; if it is stale, say so and start no new chain (an open chain: `handover.md`, "Each new generation").
3. **Pick the route** (below).
4. **Make a worktree.** Always a new git worktree on a new branch from the default branch (when resuming, from the branch the task names, below). This is the lead's worktree, a sibling folder beside the user's checkout, and holds the lead's branch. Never work in the user's own checkout, and never touch its files or branch. To resume work on existing branches, in one repo or several: one lead worktree per repo, on a new branch from the branch the task names; the focus folder sits in the first one, and its charter lists every repo, branch and worktree path. Each implementer or unit still gets its own worktree, branched from the lead's branch, as `quick-lane.md` and `split.md` say. The lead makes each worktree itself with `git worktree add`, never with a tool's own worktree option. The first worktree has no log yet: its Intent and stamp go in the scratch folder (`conduct.md`) as `start.md` and `start.stamp`, with `run: git worktree add <path> -b <branch> <sha>`, `<sha>` from `git -C <user checkout> rev-parse <starting ref>`, `at: <user checkout>@<that sha>` and `files: <path>/`; run only if a fresh `rev-parse` returns it. After the run, the compare lists the scratch folder only, against `start.stamp`: the worktree is a sibling folder and the focus folder does not exist yet. Then copy it into `log.md` as entry 1 (the Intent) and entry 2 (its Result), each with `- Copied from: start.md`. Entry 1 also holds `- Kit: <value>` (`quick-lane.md`, "Roles").
5. **Write the brief or the unit table.** Hard list of files, one check command, what done means. Ask the models command for each role's model and pass it when starting that agent, as `quick-lane.md` says.
6. **Run** the route. Under kumite the target of every merge is the lead's branch: units merge into it, dependents start from it, and `integrate.md` lands the integration result on it. That is allowed without approval. If the task asks to merge into another branch, or into the default branch, kumite does not do it: the report names that merge as the user's next step, and the reviewed lead branch is handed to the user. The same holds for a repo's own merge gate that merges into another branch: the report gives its command as the user's step. Every change gets a review by the reviewer agent, as `quick-lane.md` says. The researcher (`kit/agents/researcher.md`) starts after the worktree and the log exist, under the usual Intent, model and budget rules, and only with the owner's recorded word for public web reads (in the task or the charter; else the lead asks once, before the start). The lead writes the question and the version in use (read from the lockfile or tag) into its brief, writes its answer to a file, since the role cannot, and runs `python3 <kit>/tools/research_check.py --answer <file>` (`<kit>`: `budget.md`). A claim goes into a brief only on a `pass`; for `not checked` the lead opens the source itself or leaves the question `not verified`.
7. **Stop** before push, apply, deploy, or any act that leaves the machine. Do not do it, even if it looks safe. A call to an endpoint with the owner's recorded approval (`oversee.md`, "Setup") is the owner's decision. With the owner's recorded word for public web reads (step 6), a public https read by the researcher, by `research_check.py` or by the lead (only a URL from the answer) is not such an act: it sends nothing but the URL or the query.
8. **Report** the branch name, the kit version (`Kit: <value>`), the review verdict, the budget line (`conduct.md`) and the one next step for the user.

## The route

| The work is | Route |
|---|---|
| One small change, one check | `quick-lane.md` |
| Several parts | A focus folder and charter (`handover.md`), then `split.md`, `conduct.md`, `integrate.md` |
| Long, across sessions | A focus folder (`handover.md`), with the routes above inside it |
| Risky, and two model families are available | Add `spar.md` to the review |
| A spar ended `merge: no` with a blocker or important finding open | `arbiter.md` sorts the open findings |
| A feature with a focus folder runs agents | `budget.md` keeps the cost record and the caps |

Risky means a change that is hard to undo, touches security or data, or that a single reviewer could easily miss. If only one model family is available, say so and use the single reviewer.

## Focus folder

Under kumite the focus folder `.kumite/focus/<feature>/` lives in the lead's own worktree, not in the user's checkout. Never commit `.kumite/`: stage files by explicit path, never with `git add -A` or `git add .`. Do not edit the user's files or the shared git exclude file.

## Questions

Ask only when a required fact is missing. Send one message with every question, each with a recommended default, so the user can answer "yes" to all of it. Never ask which route to use.

## Headless lead

A headless `claude -p` lead started from another Claude Code session can be refused by that session's auto mode. Run the work in the current session, or ask the user to start an interactive session.

## Cost

Cost mode makes only the reviewer cheaper on Claude Code and both roles on Copilot: see `docs/models.md`, section "Cost mode".

## Not for

- A task that needs no change to files, such as a question.
- Work the user asked to do in their own checkout.

## Not verified

This skill ran live once (2026-12-22, `use kumite:` on a scratch clone, one unit). Not verified: more than one unit; the first-worktree Intent in the scratch folder was not run live; the researcher route was not run live.
