---
name: handover
description: Hand a session's state to a fresh session when the context grows long, and keep a long feature's goal and log in a focus folder.
---

Loaded kit: 0.1.13

# Handover

## When to use

- The guard reports a filling session: write it before it is full.
- You stop unfinished; someone else continues.

## Template

Fill every field; give it to the fresh session. `generation` goes up by one with each handover; `status` is `in-progress`, `blocked` or `done`.

```
---
generation: 1
status: in-progress
completion_condition: <the observable state that means finished>
---

## Goal
<what the work is for>

## Done so far
<what is finished: files, check results>

## Next step
<the one next action, ready to start>

## Open questions
<what is undecided or unknown; "none" if empty>
```

## Focus folder

A feature of many sessions has a folder: `.kumite/focus/<feature>/`, in the main checkout, not in a lane's worktree (under kumite, in the lead's worktree: `kumite.md`). Give its full path in every brief. Never commit `.kumite/` unless the team wants it shared (never under kumite): stage by explicit path, never `git add -A` or `git add .`. Ignore it with a reviewed change of `.gitignore`. Templates: the kit's `examples/focus/`.

- `charter.md`: the goal, completion condition, the exit condition (stop even if the goal is unmet), hard constraints, limits (`conduct.md`, "Before each launch"), files in scope and any line `Decides:`. Only the main session changes it, except the owner's mark `approved <date> <endpoint>` on the `Agora:` line (`oversee.md`). It holds one line `Kit: <value>` at line start, with no kit path; a change edits it (a charter older than 0.1.9 gets it), and a `## Changes` line alone is not the field. Each change gets a dated `## Changes` line: what, why, who decided. A ruling that changes how agents run goes here. It names a limit outside the repo and this folder, and how to check it without printing its value. A change by someone else that you cannot check: log it as "owner fact, not verified"; the gate's own check is then the proof.
- **Who decides.** A charter may hold one line `Decides: "<the owner's words, verbatim>" | <YYYY-MM-DD> | <who decides>`. Only the owner's own recorded words make or change it. With no line all stays as the other skills say: what they leave to the lead, what goes to the owner. No tool checks it. It can hand over rounds, readings, gates, counts, design, order, splitting, retries, also where the owner had set that limit before.
- **Never covered; the owner's also with no line:** goal and scope; spend, and caps on tokens, money or time; acceptance, `accepted-residual`, and a merge with a blocker or important finding open; a push, a merge into another branch, anything that leaves the machine; credentials, permissions, the `approved` mark; removing what others made; the line itself. What the named one decides is logged, not posted as an open decision; where a step needs an Agora decision in state `decided`, only the owner's answer gives it, not the line.
- **Before each question to the owner** read `Decides:`. Who it names decides and logs what it covers; that counts in every skill as the owner's decision, but closes no finding. Coverage unclear: decide and log when it can be undone, else ask once. Ask a question once, again only when a named fact changed.
- `log.md`: append-only. The first entry of each lead generation holds `- Kit: <value>`; the last `Kit:` field counts. After a take-over also the plain line `Context after take-over: <size the harness shows, else "not shown">`. One entry per step: number, date, what was done, commit sha, each review verdict with its reviewer's model, budget line (`conduct.md`), result. A start entry holds the line `- Result: running - start <unit> (intent <n>)` and, on the next line, `- Id: <id>`: only the id the harness returned, with `agent`, `process`, `pid`, `session` or `job` before it or nothing. `- Intent:` and Result lines: `conduct.md`, "Around every action". Write a fail as a fail. Never edit an older entry; a fix is a new entry. Take every time from `date`, never from your own sense of time. In any other append-only notes file one writer gives every number, also to what others append without one.
- `next.md`: only the next concrete step and the facts it was written against: number and commit sha of the last log entry, line count and sha256 of `log.md`, sha256 of `charter.md`. It also holds `Intent: <n> <the text of the latest "- Intent:" field>` and `Scratch: <path> (<repo path>, <branch>)`. It also lists each running agent, one line each (`conduct.md`, "While units run"). It restates no goal or constraint.
- Size: keep `units.md` and `next.md` under about 4 KB each (`mark` and `check` note a longer `next.md`; `mark` refuses above 6 KB). Detail of closed rows goes to `log.md`; what you cut leaves a reference.
- What a resume needs (briefs, prepared scripts) lives here, not in scratch. Mark a prepared script "not run" until run. After a compaction, read the charter and `next.md` where they exist, the last log entries, and older ones the next action needs; write a fact you will need later (an id, an address, a decision) in the log when you learn it.

### Each new generation

1. Read `charter.md` first, in full.
2. Read `log.md` from the entry in the brief's list (no list: all). Never rewrite, shorten or summarise it. Open the rest only at the step that needs it.
3. Read `next.md` and compare its facts. The first lines of `log.md`, as many as it counts, must still have its sha256 (`head -n <count> log.md | shasum -a 256`); if not, or that entry has another sha, the log was edited: stop and tell the main session. Check the line count and sha256 in your brief ("Hand-back") the same way. Before you write anything, check for `HANDED-BACK` ("Hand-back"). With later log entries, or another sha256 of `charter.md`, `next.md` is stale: work from the log and charter, write a new one. Then compare the kit (`quick-lane.md`, "Roles"): the loaded `Kit:` value with the charter's `Kit:` line. If the loaded kit is not stale, not `unknown`, and equals the charter's `Kit:` value: continue. Not stale, not `unknown`, but different: run the loaded rules, log `Kit changed: <old> -> <new>` and ask the main session to change the charter. If it is stale: a chain (`split.md`) may be finished on the older kit only if it started on the version this lead loaded, shown by the last `Kit:` or `Kit changed:` log entry above the chain's first start entry; then log `Kit kept: <old> (installed <new>) until <unit>[, <unit>...]`, one line naming every open unit of every chain that stays on the older kit. When a named unit is split, or an arbiter (b) unit or a new delta comes off it, append a new `Kit kept:` line that repeats every unit still open and also names the children; log `Kit kept end: <units>` only when none remain. With no such entry ask the main session and log its answer. In every other case stop and tell the user to restart. After that compare, run `python3 <kit>/tools/kit_version_check.py --harness <name> --focus <focus folder>`; add `--kit-root <kit>` for a project copy, a `--plugin-dir` load, Codex and Copilot only; exit 1 or 2 goes to the main session.
4. Run `python3 <kit>/tools/focus_doctor.py <focus folder> --harness <name>` (`--kit-root` as in step 3) and deal with each line. Compare the repository with the last log entry: the branch head and `git status`. A commit or change that no entry records is logged first, as `Result: unknown (found, not reviewed)`, naming no Intent. A step in `next.md` already done there (its commit exists or is merged) is not repeated: log that, rewrite `next.md`.
5. Before each step read `charter.md` again; after it append its log entry, then replace `next.md`.

### Hand-back

`<tool>` is `python3 <kit>/tools/lead_handover.py` (`<kit>` as in `budget.md`; `--help` has the forms, answers and exit codes). It judges no result. Exit 2 is never a yes. The main session follows `oversee.md`, "Start or replace a lead", with one feature too; from the marker on it sends the old lead nothing.

The old lead:
1. It hands back only while every agent still running saves its own answer (a CLI side whose wrapper writes the answer and `<whole answer file name>.exit`, as `x-3.json.exit`: `spar.md`, step 2). It waits for every other agent and saves its result; one it cannot wait for goes to `mark` as `no-file`. It always waits for its runners. It starts no long background step (a gate, a bench) any more: that step goes in `next.md`, and the next lead runs it from its own shell.
2. It ends every background wait it started; what it leaves running goes to `mark` with `--process`: no tool sees an unnamed wait. It writes `next.md`, then its last entry, with `- Intent: lead | run: write HANDED-BACK | at: <focus folder>@<sha> | files: HANDED-BACK | stop: marker written` (`<sha>` from `git -C <focus folder> rev-parse HEAD`), then runs the compare (`conduct.md`, "Around every action"). `next.md` names each run left running with its process group and mark (folder or id), not only a pid.
3. `<tool> mark` prints the marker; the lead writes it to `HANDED-BACK`. A `note:` on stderr is not part. It passes every agent still running, with its answer file or `no-file`; every OS process still running in the background that one of its commands left or a runner's `PARTIAL` report lists, with its output file (an agent's wrapper is listed once, as the agent); and every undeclared path of the compare. No entry follows the marker. It stops.

The next lead:
1. It only reads until the latest stop line of the marker in `inbox.md` is `old lead stopped <n>:`. With no line, or `stop failed <n>:`, it asks the main session, writes and starts nothing, and ends its turn; a result of an agent of its own that arrives meanwhile is saved after the success line. Before each new start it reads the latest stop line of each `HANDED-BACK.<n>` again.
2. A log that does not match a hash was edited: stop and tell the main session. Else it settles every reason that `<tool> check` lists: agents first, then lines and files, then the rename. `check` prints the exact line for each; only such a line, alone on its line in a log entry, settles something. It runs `check` again, with `--marker HANDED-BACK.<n>` after the rename, and starts nothing before the second answer is `YES`.
3. Agents. For each listed agent it reads the state itself, from the harness or the end of the transcript, not only its result file. Then it settles each that a stop line shows `interrupted` or `unknown`. A `no-file` agent of these that ended before its final answer, with no ordinary failure (out of turns, a tool or model error) and no new start under a fresh tag or run number: log its `Settling` line, resume it at once by its id with only the message `go on`, read its state again, log its `resumed` line if it runs. The agent keeps its row in `next.md`, with the wait "state of <id>". A `Settling` with no `Settled` after it is finished the same way, with a new message only if it still shows ended. One that still runs gets its `resumed` line and no message. A resume is not a start: no new tag, run number or charge. Every other of these gets its `not resumed` line, or step 6's alone; an ordinary failure takes the ladder (`conduct.md`, "When something goes wrong"), and so does a `no-file` agent not of these that ended before its final answer. An agent whose state nobody can read keeps its row and its wait; nothing is started or resumed for it, and the main session is told. An agent that this read shows running, and no stop line `interrupted` or `unknown`, gets one message, only where the harness can: report to the next lead (a repeat after a restart is allowed: it starts nothing). A result by file stays as it is. The old lead's id never gets a message.
4. Lines and files. One correction entry, also with nothing to correct: `- Correction: written after hand-back <n>, writer not known`, then each `- Late` line that `check` prints. It copies the stop line, says of each answer file the marker names whether it is no result (exit code 124 or above 128, whatever the file holds: `spar.md`, step 2) or a run of step 6, else open (no `.exit`, no number in it, or its spellings name two files), saved (only as `check` judges it) or `no valid review` (missing or empty), and holds the Intent of the rename to `HANDED-BACK.<n>`; the next entry holds the Result. If no later correction is needed, an entry of its own holds that Intent. Late lines and files are never edited or removed.
5. Results come by file only, except from a `no-file` agent: its result counts when it returns, or when a state read (step 3, before each new start, or when the session resumes) shows its final answer, which the lead takes from the end of the transcript; it is saved only after step 4. With only such waits open at its turn's end, the lead tells the main session the ids and stops; it does not poll.
6. A run that ended with no result (a wrapper that a stop line shows ended, with no single numeric `.exit` older than that line's time, with one of 124 or above 128, however old, or with more than one answer or `.exit` file, or a resumed agent that ended again before its answer) is logged `- Settled: run stopped at hand-back, no result: <id> (stop line <k>)`. Its old file is never read, nothing is written under the old tag, and it starts again, its process group ended, by the usual rules (`spar.md`, step 2): a review or spar side under a fresh tag (`spar.md`, "Rules"), or as `spar.md` step 8 says once the spar's 6 sessions are used up; others under the next run number, an implementer from the unit's branch; the `wait` moves to the new file. The stopped session still counts, in the chain count (`split.md`; the 8th too, recorded as "no result") and in the spar's 6 sessions, and the start takes a new charge; what extends a chain is in `quick-lane.md`, "Rounds". It is no fail: no ladder step, no failed confirm.
7. The output of a process counts only if every stop line of the marker shows it `finished before the stop`; else the step goes back in `next.md` and starts again once `ps -p <pid>` shows no process.

The main session writes the log's line count and sha256 and the line `Kit: <value>` (never a versioned kit path) into each brief for an orchestrator. It names the files to read with line ranges, and allows to follow a reference. It keeps the latest pair that it saw in its own notes, outside the focus folder of that lead, and compares each log it reads with that, not `next.md`; on a mismatch it stops. With a focus folder too, the template holds the session note; its Goal names the charter path.

### Several features at once

- Each orchestrator owns one folder. It writes only log entries, `next.md`, `intents/`, `HANDED-BACK`, and working files that `split.md`, `conduct.md` and `integrate.md` name there. If a charter looks wrong, it logs a question and stops; the main session decides.
- Before a lead messages another lead, it reads that lead's `lead` cell in `.kumite/portfolio.md` (no portfolio: the main session's `next.md`). It writes to no lead that is not there or that handed back.
- The main session follows each feature as `oversee.md`, "What the main session reads", says.

## Not verified

Nothing checks whether an entry or an answer is true, or whether every running agent, process and wait was passed to `mark`. More: https://github.com/alecuvalentin22/kumite/blob/main/docs/not-verified.md

Kit location. The kit root is the folder that holds `kumite_models/` and `tools/`; `<kit>` in a skill means this folder.
After a plugin install, the kit root is five folders above this skill's folder (the loaded root), and the command runs from any folder:

`PYTHONPATH="${CLAUDE_SKILL_DIR}/../../../../.." python3 -m kumite_models show --harness claude-code --role <role> --project-dir <project folder>`

Kit version. The `Kit:` value is the version of the kit this session loaded: `version` in `.claude-plugin/plugin.json` in the loaded root. Never write a version whose rules you are not running. Take the first rule that fits:

1. The loaded root is below the user's plugin folder: read `installed_plugins.json` there and take every object in every list under a `plugins` key that starts with `kumite@`. Loaded root equal to one object's `installPath`: current, write `Kit: <version>`. Equal to none: stale, write `Kit: <loaded> (installed <new>)`, where `<new>` is the one version all objects give (`several` if they differ; then also ask the user); start no new chain and tell the user to restart the session; until then treat the skills and the agents this session registered as the loaded version (an open chain: `handover.md`, "Each new generation"). No object, an empty list or an unreadable registry: say so and ask the user.
2. Loaded from the project's own skills folder (an `install.py` copy): the registry is not read. Write `Kit: copy (checkout <version>)`; the kit root for commands is the kit checkout that was installed from. A copy is never called stale, and the checkout's version is never written as the `Kit:` value.
3. The loaded root is not below the user's plugin folder, is not a project copy (for example a `--plugin-dir` load from a checkout) and holds `.claude-plugin/plugin.json`: it counts as the installed kit; write `Kit: <version>`.
4. `${CLAUDE_SKILL_DIR}` was not filled in, or that folder has no `kumite_models/`: find the kit root with a search for `**/kumite_models/__main__.py` below the user's plugin folder, and use the folder two levels above that file as `PYTHONPATH`. Several matches are normal and never mean stale: use the one match that equals a registry `installPath`; if none or more than one does, ask the user which one. Write `Kit: unknown (loaded folder not known; installed <version>)`.

If the kit cannot be found or its version cannot be read, write `Kit: unknown (<reason>)`, never a guess, and ask the user where the kit is.
