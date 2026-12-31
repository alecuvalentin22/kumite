---
name: handover
description: Hand a session's state to a fresh session when the context grows long, and keep a long feature's goal and log in a focus folder.
---

Loaded kit: 0.1.15

# Handover

## When to use

- The guard reports that the session is filling up: write it before it is full.
- You stop unfinished; someone else continues.

## Template

Fill every field and give it to the fresh session. `generation` goes up by one with each handover; `status` is `in-progress`, `blocked` or `done`.

```
---
generation: 1
status: in-progress
completion_condition: <the observable state that means finished>
---

## Goal
<what the work is for, in a few lines>

## Done so far
<what is finished: files, check results>

## Next step
<the one next action, ready to start>

## Open questions
<what is undecided or unknown; "none" if empty>
```

## Focus folder

A feature of many sessions has a folder: `.kumite/focus/<feature>/`, in the main checkout, not in a lane's worktree (under kumite, in the lead's worktree: `kumite.md`). Give its full path in every brief. Never commit `.kumite/` unless the team wants it shared (never under kumite): stage by explicit path, never `git add -A` or `git add .`. To ignore it, add `.kumite/` to `.gitignore` in a reviewed change. Templates: the kit's `examples/focus/`.

- `charter.md`: the goal, completion condition, the exit condition (stop even if the goal is unmet), hard constraints, limits (`conduct.md`, "Before each launch"), files in scope and any line `Decides:`. Only the main session changes it, except the owner's mark `approved <date> <endpoint>` on the `Agora:` line (`oversee.md`). It holds one line `Kit: <value>` at line start, with no kit path; a change edits it (a charter older than 0.1.9 gets it), and a `## Changes` line alone is not the field. Each change gets a dated `## Changes` line: what, why, who decided. A ruling that changes how agents run goes here. It names a limit outside the repo and this folder, and how to check it without printing its value. A change by someone else that you cannot check: log it as "owner fact, not verified"; the gate's own check is then the proof.
- **Who decides.** A charter may hold one line `Decides: "<the owner's words, verbatim>" | <YYYY-MM-DD> | <who decides>`. Only the owner's own recorded words make or change it. With no line all stays as the other skills say: what they leave to the lead, what goes to the owner. No tool checks it. It can hand over rounds, readings, gates, counts, design, order, splitting, retries, also where the owner had set that limit before.
- **Never covered; the owner's also with no line:** goal and scope; spend, and caps on tokens, money or time; acceptance, `accepted-residual`, and a merge with a blocker or important finding open; a push, a merge into another branch, anything that leaves the machine; credentials, permissions, the `approved` mark; removing what others made; the line itself. What the named one decides is logged, not posted as an open decision; where a step needs an Agora decision in state `decided`, only the owner's answer gives it, not the line.
- **Before each question to the owner** read `Decides:`. Who it names decides and logs what it covers; that counts in every skill as the owner's decision, but closes no finding. Coverage unclear: decide and log when it can be undone, else ask once. Ask a question once, again only when a named fact changed.
- `log.md`: append-only. The first entry of each generation that settles nothing holds `- Kit: <value>`; the last `Kit:` field counts. After a take-over also the plain line `Context after take-over: <size the harness shows, else "not known">`, and in the last entry before the marker `Context at hand-back: <the same>`. One entry per step: number, date, what was done, commit sha, each review verdict with its reviewer's model, budget line (`conduct.md`), result. A start entry holds the line `- Result: running - start <unit> (intent <n>)` and, on the next line, `- Id: <id>`: only the id the harness returned, with `agent`, `process`, `pid`, `session` or `job` before it or nothing. `- Intent:` and Result lines: `conduct.md`, "Around every action". Write a fail as a fail. Never edit an older entry; a fix is a new entry. Take every time from `date`, never from your own sense of time. In any other append-only notes file one writer gives every number, also to what others append without one.
- `next.md`: only the next concrete step and the facts it was written against: number and commit sha of the last log entry, line count and sha256 of `log.md`, sha256 of `charter.md`. It also holds `Intent: <n> <the text of the latest "- Intent:" field>` and `Scratch: <path> (<repo path>, <branch>)`. It also lists each running agent and each other wait, one line each, with its deadline (`conduct.md`, "While units run"). It restates no goal or constraint.
- Size: keep `units.md` and `next.md` under about 4 KB each (`mark` and `check` note a longer `next.md`; `mark` refuses above 6 KB). Detail of closed rows goes to `log.md`; leave references.
- What a resume needs (briefs, prepared scripts) lives here, not in scratch. Mark a prepared script "not run" until it has run. After a compaction, read the charter and `next.md` where they exist, the last log entries, and older ones the next action needs; write a fact you will need later (an id, an address, a decision) in the log when you learn it.

### Each new generation

1. Read `charter.md` first, in full.
2. Read `log.md` from the entry in the brief's list (no list: all). Never rewrite, shorten or summarise it. Open the rest only at the step that needs it.
3. Read `next.md` and compare its facts. The first lines of `log.md`, as many as it counts, must still have its sha256 (`head -n <count> log.md | shasum -a 256`); if not, or that entry has another sha, the log was edited: stop and tell the main session. Check the line count and sha256 in your brief ("Hand-back") the same way. Before you write anything, check for `HANDED-BACK` ("Hand-back"). Before each step and before you replace `next.md`, compare the sha256 of `charter.md` with the one in `next.md`; if they differ and no dated `## Changes` line explains it, stop and ask the main session. With later log entries, or a sha256 that such a line explains, `next.md` is stale: work from the log and charter, write a new one. Then compare the kit (`quick-lane.md`, "Roles"): the loaded `Kit:` value with the charter's `Kit:` line. If the loaded kit is not stale, not `unknown`, and equals the charter's `Kit:` value: continue. Not stale, not `unknown`, but different: run the loaded rules, log `Kit changed: <old> -> <new>` and ask the main session to change the charter. If it is stale and a chain (`split.md`) is open: read `<kit>/docs/rare-cases.md`, part 7. In every other case stop and tell the user to restart (stale, in Claude Code: or `move.md`, step 3). After that compare, run `python3 <kit>/tools/kit_version_check.py --harness <name> --focus <focus folder>`; add `--kit-root <kit>` for a project copy, a `--plugin-dir` load, Codex and Copilot only; exit 1 or 2 goes to the main session.
4. Run `python3 <kit>/tools/focus_doctor.py <focus folder> --harness <name>` (`--kit-root` as in step 3) and deal with each line. Compare the repository with the last log entry: the branch head and `git status`. A commit or change that no entry records is logged first, as `Result: unknown (found, not reviewed)`, naming no Intent. A step in `next.md` already done there (its commit exists or is merged) is not repeated: log that, write a new `next.md`.
5. Before each step read `charter.md` again and compare it (step 3). Do the step, append its log entry, then replace `next.md`.

### Hand-back

`<tool>` is `python3 <kit>/tools/lead_handover.py` (`<kit>` as in `budget.md`; `--help` has the forms, answers and exit codes). It judges no result. Exit 2 is never a yes. A background run is logged with its pid and process group before the marker. Before you stop a run, read `<kit>/docs/hand-back.md`, "Stop a run". Never stop one by a command-line pattern. The main session follows `oversee.md`, "Start or replace a lead", with one feature too; from the marker on it sends the old lead nothing.

The old lead:
1. It hands back only while every agent still running saves its own answer (a CLI side whose wrapper writes the answer and `<whole answer file name>.exit`, as `x-3.json.exit`: `spar.md`, step 2). It waits for every other agent and saves its result; one it cannot wait for goes to `mark` as `no-file`. It always waits for its runners. It starts no long background step (a gate, a bench) any more: that step goes in `next.md`, and the next lead runs it from its own shell.
2. It ends its background waits; what stays running goes to `mark --process`: else no tool sees it. It reads `log.md`, `inbox.md` (`<kit>/docs/move.md`: b, e, g), writes `next.md`, after the next step one line per open thing, then its last entry, with `- Intent: lead | run: write HANDED-BACK | at: <focus folder>@<sha> | files: HANDED-BACK | stop: marker written` (`<sha>`: `git -C <focus folder> rev-parse HEAD`), then runs the compare (`conduct.md`, "Around every action").
3. `<tool> mark` prints the marker; the lead writes it to `HANDED-BACK`. A `note:` on stderr is not part. It passes every agent still running: with its answer file only if a wrapper writes `<file>.exit` at its end, else `no-file`, also when it writes a file (restarted runs get new filenames); every OS process still running in the background that one of its commands left or a runner's `PARTIAL` report lists, with its output file (an agent's wrapper is listed once, as the agent); and every undeclared path of the compare. No entry follows the marker. It stops.

The next lead:
1. It only reads until the latest stop line of the marker in `inbox.md` is `old lead stopped <n>:`. With no line, or `stop failed <n>:`, it asks the main session, writes and starts nothing, and ends its turn; a result of an agent of its own that arrives meanwhile is saved after the success line. Before each new start it reads the latest stop line of each `HANDED-BACK.<n>` again.
2. When the marker or `next.md` names an agent or a process, it first reads steps 3 and 5 in `<kit>/docs/hand-back.md`. A log that does not match a hash was edited: stop and tell the main session. Same if a `- Group:` entry is visibly cut or names a marker that `log.md` does not cancel. Else, before its first write, before the rename and before its first start, it calls `<tool> check --marker HANDED-BACK.<n>` for each other marker that `log.md` does not cancel, with `--task` for each agent listed there, read just then. If such a call ends with exit 2, or prints a line that begins with `left to do` and says to write or rename nothing, other than `call check without --marker first`, it does not do that step and tells the main session. With `--task` for each listed agent at every call of `check`, it settles every reason that `<tool> check` lists: agents first, then lines and files, then the rename. `check` prints the exact line for each; only such a line, alone on its line in a log entry, settles something. Its lines from `left to do` on say what comes next, also after `YES`. It runs `check` again, with `--marker HANDED-BACK.<n>` after the rename, and starts nothing before the second answer is `YES`.
3. Agents: step 3 there.
4. Lines and files. One correction entry, also with nothing to correct: `- Correction: written after hand-back <n>, writer not known`, then each `- Late` line that `check` prints or that the main session hands on. It copies the stop line, says of each answer file the marker names whether it is no result (exit code 124 or above 128, whatever the file holds: `spar.md`, step 2) or a run of step 6, else open (no `.exit`, no number in it, or its spellings name two files), saved (only as `check` judges it) or `no valid review` (missing or empty), and holds the Intent of the rename to `HANDED-BACK.<n>`; the next entry holds the Result. A line handed on after the rename goes into one more such entry, without that Intent, before any start. If no later correction is needed, an entry of its own holds that Intent. Late lines and files are never edited or removed. `next.md` alone is replaced; what only it held goes into the log first.
5. Results: step 5 there.
6. A run that ended with no result: before it handles one it reads step 6 there.
7. The output of a process counts only if every stop line of the marker shows it `finished before the stop`; else the step goes back in `next.md` and starts again once `ps -p <pid>` shows no process.

The main session writes the log's line count and sha256 and the line `Kit: <value>` (never a versioned kit path) into each brief for an orchestrator, names files with line ranges and allows following references. It keeps the latest pair that it saw in its own notes, outside the focus folder of that lead, and compares each log it reads with that, not `next.md`; on a mismatch it stops. With a focus folder too, the template holds the session note; its Goal names the charter path.

### Several features at once

- Each orchestrator owns one folder. It reads that charter and log, and writes only log entries, `next.md`, `intents/`, `HANDED-BACK`, and working files that `split.md`, `conduct.md` and `integrate.md` name there. If a charter looks wrong, it logs a question and stops; the main session decides.
- Before a lead messages another lead, it reads that lead's `lead` cell in `.kumite/portfolio.md` (no portfolio: the main session's `next.md`). It writes to no lead that is not there or that handed back.
- The main session follows each feature as `oversee.md`, "What the main session reads", says.

## Not verified

Nothing checks whether an entry or an answer is true, or whether every running agent, process and wait was passed to `mark`. More: https://github.com/alecuvalentin22/kumite/blob/main/docs/not-verified.md

Kit location. The kit root is the folder that holds `kumite_models/` and `tools/`; `<kit>` in a skill means this folder.
After a plugin install, the kit root is five folders above this skill's folder (the loaded root), and the command runs from any folder:

`PYTHONPATH="${CLAUDE_SKILL_DIR}/../../../../.." python3 -m kumite_models show --harness claude-code --role <role> --project-dir <project folder>`

Kit version. The `Kit:` value is the version of the kit this session loaded: `version` in `.claude-plugin/plugin.json` in the loaded root. Never write a version whose rules you are not running. Take the first rule that fits:

1. The loaded root is below the user's plugin folder: read `installed_plugins.json` there and take every object in every list under a `plugins` key that starts with `kumite@`. Loaded root equal to one object's `installPath`: current, write `Kit: <version>`. Equal to none: stale, write `Kit: <loaded> (installed <new>)`, `<new>`: the one version all objects give (`several` if they differ; then also ask the user); start no new chain and tell the user to restart the session or reload (`move.md`); until then treat the skills and the agents this session registered as the loaded version (an open chain: `handover.md`, "Each new generation"). No object, an empty list or an unreadable registry: say so and ask the user.
2. Loaded from the project's own skills folder (an `install.py` copy): the registry is not read. Write `Kit: copy (checkout <version>)`; the kit root for commands is the kit checkout that was installed from. A copy is never called stale, and the checkout's version is never written as the `Kit:` value.
3. The loaded root is not below the user's plugin folder, is not a project copy (for example a `--plugin-dir` load from a checkout) and holds `.claude-plugin/plugin.json`: it counts as the installed kit; write `Kit: <version>`.
4. `${CLAUDE_SKILL_DIR}` was not filled in, or that folder has no `kumite_models/`: find the kit root with a search for `**/kumite_models/__main__.py` below the user's plugin folder, and use the folder two levels above that file as `PYTHONPATH`. Several matches are normal and never mean stale: use the one that equals a registry `installPath`; if none or more than one does, ask the user which one. Write `Kit: unknown (loaded folder not known; installed <version>)`.

If the kit cannot be found or its version cannot be read, write `Kit: unknown (<reason>)`, never a guess, and ask the user where the kit is.
