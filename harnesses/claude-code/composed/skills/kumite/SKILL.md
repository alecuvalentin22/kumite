---
name: kumite
description: Entry point for any request that starts with 'use kumite' or 'kumite'. It picks the route (quick lane, split, conduct, integrate, focus folder, spar, arbiter, budget), works in a new worktree, reviews, and stops before any push or deploy. It steps aside when the work does not fit.
---

Loaded kit: 0.1.13

# Kumite

For work where an agent changes files in a git repo and someone reviews or merges the result.

## When to use

- A request starts with "use kumite" or "kumite" and a task.

## Pause, go on, update

Before "Does it fit", look at the line the person typed. For these follow `move.md` instead:
- `kumite pause`
- `use kumite, go on from <start file>`
- `use kumite` alone, after `/reload-plugins`

## Does it fit

Decide this before you make or log anything, and again for each new task. Read only the task, the repo's rules file and its workflow files. Step aside means one line, `kumite steps aside: <reason>; say "kumite full" to run it anyway`; then work as a plain session under the repo's rules, with no worktree, log or other kit file. It gives no new permission and adds no stop. The first line that fits decides:
1. No file in a git repo is to change (a message, a lookup, design talk, an action on a live system, the setup of an account or a service), or the user wants the work in their own checkout: step aside.
2. One small change that is not risky ("The route"), in a repo whose rules or the user show that CI runs on a PR and a person reviews it: step aside. If either is unknown, go on.
3. Anything else: go on. In a mixed task only the part that changes files comes under kumite. Small work (one or two changes of a few dozen lines) gets one quick lane, never a focus folder.

## Steps

1. **Read.** Read the task, the repo it names and its `CLAUDE.md` or `AGENTS.md`. The repo's rules win over this file, except step 4 (worktree), step 6 (the target is the lead's branch) and step 7 (stop), which always hold.
2. **Check the facts.** The task, the repo and a way to check the result must be known. If one is missing, ask once (see "Questions"). Ask the owner for facts only they know. Name too each fact from outside the repo and the task that the work needs (what a tool or library documents at the version in use): the researcher answers it (step 6). Work out the `Kit:` value (`quick-lane.md`, "Roles") now and again before each new unit, as the kit can be updated while the session runs; if it is stale, say so and start no new chain (an open chain: `handover.md`, "Each new generation").
3. **Pick the route** (below).
4. **Make a worktree.** Always a new git worktree on a new branch from the default branch (when resuming, from the branch the task names, below). The lead's worktree is a sibling folder of the user's checkout and holds the lead's branch. Never work in the user's own checkout, and never touch its files or branch. To resume work on existing branches, in one repo or several: one lead worktree per repo, on a new branch from the branch the task names; the focus folder sits in the first one, and its charter lists every repo, branch and worktree path. Each implementer or unit gets its own worktree, branched from the lead's branch, as `quick-lane.md` and `split.md` say. The lead makes each worktree itself with `git worktree add`, never with a tool's own worktree option. The first worktree has no log yet: its Intent and stamp go in the scratch folder (`conduct.md`) as `start.md` and `start.stamp`, with `run: git worktree add <path> -b <branch> <sha>`, `<sha>` from `git -C <user checkout> rev-parse <starting ref>`, `at: <user checkout>@<that sha>` and `files: <path>/`; run only if a fresh `rev-parse` returns it. After the run, the compare lists the scratch folder only (no focus folder yet), against `start.stamp`. Then copy it into `log.md` as entry 1 (the Intent) and entry 2 (its Result), each with `- Copied from: start.md`. Entry 1 also holds `- Kit: <value>` (`quick-lane.md`, "Roles").
5. **Write the brief or the unit table.** Hard list of files, one check command, what done means. Ask the models command for each role's model and pass it when starting that agent, as `quick-lane.md` says.
6. **Run** the route. Under kumite the target of every merge is the lead's branch: units merge into it, dependents start from it, and `integrate.md` lands the integration result on it. That is allowed without approval, except with an accepted residual (`quick-lane.md`, "Rounds"). If the task asks to merge into another branch, or into the default branch, kumite does not do it: the report names that merge as the user's next step and hands over the reviewed lead branch. The same holds for a repo's own merge gate that merges into another branch: the report gives its command as the user's step. Every change gets a review by the reviewer agent, as `quick-lane.md` says. The researcher (`kit/agents/researcher.md`) starts after the worktree and the log exist, under the usual Intent, model and budget rules, and only with the owner's recorded word for public web reads (in the task or the charter; else the lead asks once, before the start). Before the start the lead checks that the harness holds the agent to its web tools (Claude Code does); where this is not shown, as on Copilot, nothing starts and the answer is `not verified: read-only unavailable`. The lead writes the question, the version in use (read from the lockfile or tag) and the owner's word into its brief, takes its answer's `Loaded kit:` line off (`conduct.md`), writes its answer to a file and runs `python3 <kit>/tools/research_check.py --answer <file>`. A claim goes into a brief only on a `pass`; for `not checked` the lead opens the source itself or leaves the question `not verified`.
7. **Stop** before push, apply, deploy, or any act that leaves the machine. Never, even if it looks safe. A call to an endpoint with the owner's recorded approval (`oversee.md`, "Setup") is the owner's decision. With the owner's recorded word (step 6), a public web read over TLS by the researcher, by `research_check.py` or by the lead (only a URL from the answer) is not such an act: it sends nothing but the URL or the query.
8. **Report** the branch name, the kit version (`Kit: <value>`), the review verdict, the budget line (`conduct.md`) and the one next step for the user.

## The route

| The work is | Route |
|---|---|
| One small change, one check | `quick-lane.md` |
| Several parts, more than small work ("Does it fit", 3) | A focus folder and charter (`handover.md`), then `split.md`, `conduct.md`, `integrate.md` |
| Long, across sessions | A focus folder (`handover.md`), with the routes above inside it |
| Risky, and two model families are available | Add `spar.md` to the review |
| A spar ended `merge: no` with a blocker or important finding open | `arbiter.md` sorts the open findings |
| A feature with a focus folder runs agents | `budget.md` keeps the cost record and the caps |

Risky means a change that is hard to undo, touches security or data, or that a single reviewer could easily miss. With only one model family, say so and use the single reviewer.

## Focus folder

Under kumite the focus folder `.kumite/focus/<feature>/` lives in the lead's own worktree. Never commit `.kumite/`: stage files by explicit path only. Do not edit the shared git exclude file.

## Questions

Ask only when a required fact is missing; first read any `Decides:` line (`handover.md`, "Who decides"). Send one message with every question, each with a recommended default. Never ask which route to use.

## Not verified

More than one unit, and the researcher route, were not run live. More: https://github.com/alecuvalentin22/kumite/blob/main/docs/not-verified.md

Kit location. The kit root is the folder that holds `kumite_models/` and `tools/`; `<kit>` in a skill means this folder.
After a plugin install, the kit root is five folders above this skill's folder (the loaded root), and the command runs from any folder:

`PYTHONPATH="${CLAUDE_SKILL_DIR}/../../../../.." python3 -m kumite_models show --harness claude-code --role <role> --project-dir <project folder>`

Kit version. The `Kit:` value is the version of the kit this session loaded: `version` in `.claude-plugin/plugin.json` in the loaded root. Never write a version whose rules you are not running. Take the first rule that fits:

1. The loaded root is below the user's plugin folder: read `installed_plugins.json` there and take every object in every list under a `plugins` key that starts with `kumite@`. Loaded root equal to one object's `installPath`: current, write `Kit: <version>`. Equal to none: stale, write `Kit: <loaded> (installed <new>)`, `<new>`: the one version all objects give (`several` if they differ; then also ask the user); start no new chain and tell the user to restart the session or reload (`move.md`); until then treat the skills and the agents this session registered as the loaded version (an open chain: `handover.md`, "Each new generation"). No object, an empty list or an unreadable registry: say so and ask the user.
2. Loaded from the project's own skills folder (an `install.py` copy): the registry is not read. Write `Kit: copy (checkout <version>)`; the kit root for commands is the kit checkout that was installed from. A copy is never called stale, and the checkout's version is never written as the `Kit:` value.
3. The loaded root is not below the user's plugin folder, is not a project copy (for example a `--plugin-dir` load from a checkout) and holds `.claude-plugin/plugin.json`: it counts as the installed kit; write `Kit: <version>`.
4. `${CLAUDE_SKILL_DIR}` was not filled in, or that folder has no `kumite_models/`: find the kit root with a search for `**/kumite_models/__main__.py` below the user's plugin folder, and use the folder two levels above that file as `PYTHONPATH`. Several matches are normal and never mean stale: use the one that equals a registry `installPath`; if none or more than one does, ask the user which one. Write `Kit: unknown (loaded folder not known; installed <version>)`.

If the kit cannot be found or its version cannot be read, write `Kit: unknown (<reason>)`, never a guess, and ask the user where the kit is.
