---
name: handover
description: Hand a session's state to a fresh session when the context grows long, and keep a long feature's goal and log in a focus folder.
---

# Handover

A template for handing a session's state to a fresh session. The guard points to it when a session grows long.

## When to use

- The guard reports that the session is filling up.
- You are stopping with work unfinished and someone else will continue.
- Write the handover before the session is too full to write it well.

## Template

Copy the block, fill every field in full, and give it to the fresh session. `generation` goes up by one with each handover; `status` is `in-progress`, `blocked` or `done`.

```
---
generation: 1
status: in-progress
completion_condition: <the observable state that means the work is finished>
---

## Goal
<what the work is for, in a few lines>

## Done so far
<what is finished, with file names and check results>

## Next step
<the one next action, concrete enough to start at once>

## Open questions
<what is undecided or unknown; write "none" if empty>
```

## Focus folder

A handover is rewritten each time, so over many sessions the goal drifts. For a feature that spans many sessions, keep the parts that must not drift in a folder: `.kumite/focus/<feature>/`, in the main checkout, not in a lane's worktree (under kumite, in the lead's worktree: `kumite.md`). Give its full path in every brief. Do not commit it unless the team wants it shared (this exception does not apply under kumite: kumite never commits `.kumite/`); otherwise never commit `.kumite/`: stage by explicit path, never `git add -A` or `git add .`. A team that wants it ignored adds `.kumite/` to `.gitignore` as a normal reviewed change. Templates: `examples/focus/` in the kit checkout; if it is not at hand, the field lists below are enough.

- `charter.md`: the goal, the completion condition, the exit condition, the hard constraints, the limits (most units running at once, load limit, budget line) and the files in scope. The exit condition says when to stop even if the goal is not met, for example a budget, a date or a number of failed rounds. Only the main session changes it, except the owner's mark `approved <date> <endpoint>` on the `Agora:` line, which the owner writes (this check cannot show who wrote it; `oversee.md`). It holds one line `Kit: <value>` at line start, written by the main session at start, with no kit path; a change edits that line. A charter older than 0.1.9 gets the `Kit:` line itself; a `## Changes` line alone is not the field. Each change gets a dated line in its `## Changes` list: what changed, the reason and who decided. A ruling that changes how agents run (models, who reviews) goes into the charter, not only the log. A limit that lives outside the repo and this folder (a private config) is named in the charter, with a way to check it without printing its value, for example the sha256 of the file. If the limit was changed by someone else and you cannot check it, log it as "owner fact, not verified"; the gate's own check is then the proof.
- `log.md`: append-only. The first entry of each lead generation holds `- Kit: <value>` (the first generation: entry 1, `kumite.md` step 4); the last `Kit:` field counts. One entry per step: a number, the date, what was done, the commit sha, each review verdict with its reviewer's model, the budget line (`conduct.md`), and the result. A start entry holds the line `- Result: running - start <unit> (intent <n>)` and, on the next line, `- Id: <id>`: only the id the harness returned, with `agent`, `process`, `pid`, `session` or `job` before it or nothing. Before an action an entry holds its `- Intent:` field (the Intent's number is the entry's); after it a later entry holds the Result line with `new files:` and `(intent <n>)`, naming that earlier Intent (`conduct.md`, "Around every action"). A fail is written as a fail. A later step never edits an older entry; a fix is a new entry. Write every time from `date`, never from your own sense of time. In an append-only notes file other than `log.md`, one writer owns the numbers; the others append without a number and the owner numbers them.
- `next.md`: only the next concrete step, plus the facts it was written against: the number and commit sha of the last log entry, the line count and sha256 of `log.md`, and the sha256 of `charter.md`. It also holds `Intent: <n> <the text of the latest "- Intent:" field>`, replaced each time the lead writes an Intent, and `Scratch: <path> (<repo path>, <branch>)`. It also lists each running agent, one line each: its address (agent id, session id, or shell job and its answer file) and what it waits on. It must not restate the goal or the constraints.
- Size: keep `units.md` and `next.md` under about 4 KB each. Move the detail of closed rows to `log.md`.
- Anything a resume needs, such as briefs and prepared scripts, lives in this folder, not in a scratch folder. Mark a prepared script "not run" until it has run once.
- Results are file-first (`conduct.md`). A lead that hands back lists its running agents in `next.md`; their results reach the next lead only through files, or, for a `no file` agent, from the agent itself or the end of its transcript ("Hand-back").

### Each new generation

1. Read `charter.md` first, in full.
2. Read `log.md`. Never rewrite, shorten or summarise it.
3. Read `next.md` and compare its facts. The first lines of `log.md`, as many as it names, must still have the sha256 it names (`head -n <count> log.md | shasum -a 256`); if not, or that entry has another sha, the log was edited: stop and tell the main session. Also compare the log with the line count and sha256 in your brief (below): the first lines it names must still match; `next.md` alone is never enough, because the orchestrator can rewrite it. The main session on resume compares with the latest pair it recorded itself. Then, before you write anything, check for `HANDED-BACK` (see "Hand-back" below). If there are later log entries, or `charter.md` has another sha256, `next.md` is stale: work from the log and the charter, and write a new `next.md`. Then compare the kit (`quick-lane.md`, "Roles"): the loaded `Kit:` value with the charter's `Kit:` line. If the loaded kit is not stale, not `unknown`, and equals the charter's `Kit:` value: continue. If it is not stale, not `unknown`, and differs: run the loaded rules, log `Kit changed: <old> -> <new>` and ask the main session to change the charter. If it is stale: a chain (`split.md`) may be finished on the older kit only if it started on the version this lead loaded, shown by the last `Kit:` or `Kit changed:` log entry above the chain's first start entry; then log `Kit kept: <old> (installed <new>) until <unit>[, <unit>...]`, one line that names every open unit of every chain that stays on the older kit. When a named unit is split, or an arbiter (b) unit or a new delta comes off it, append a new `Kit kept:` line that repeats every unit still open and also names the children; log `Kit kept end: <units>` only when none remain. With no such entry (a log older than 0.1.9) ask the main session and log its answer. In every other case stop and tell the user to restart. After that compare, run `python3 <kit>/tools/kit_version_check.py --harness <name> --focus <focus folder>` (`<kit>` as in `budget.md`); add `--kit-root <kit>` for a project copy, a `--plugin-dir` load, Codex and Copilot, and leave it out only for a Claude Code plugin load below the user's plugin folder; exit 1 or 2 goes to the main session.
4. Compare the repository with the last log entry: the branch head and `git status`. A commit or change that no entry records is logged first, as found and not reviewed, with result unknown: `Result: unknown (found, not reviewed)`, naming no Intent, as none exists. If the step in `next.md` is already done there (its commit exists or is merged), do not do it again: log that and write a new `next.md`.
5. Read `charter.md` again before each step, not only at the start. Do the step. Append its log entry, then replace `next.md`.

### Hand-back

`<tool>` is `python3 <kit>/tools/lead_handover.py` (`<kit>` as in `budget.md`; `--help` has the forms, answers and exit codes). It reads, compares and names every reason; it never stops, starts or messages an agent and judges no result. Exit 2 is never a yes. The main session follows `oversee.md`, "Start or replace a lead", with one feature too; from the marker on it sends the old lead nothing.

The old lead:
1. It hands back only while every agent still running saves its own answer (a CLI side whose wrapper writes the answer and `.exit`: `spar.md`, step 2). It waits for every other agent and saves its result; one it cannot wait for goes in the marker as `no-file`. It always waits for its runners. It starts no long background step (a gate, a bench) any more: that step goes in `next.md`.
2. It writes `next.md`, then its last entry, with `- Intent: lead | run: write HANDED-BACK | at: <focus folder>@<sha> | files: HANDED-BACK | stop: marker written` (`<sha>` from `git -C <focus folder> rev-parse HEAD`), then runs the compare (`conduct.md`, "Around every action").
3. `<tool> mark` prints the marker; the lead writes it to `HANDED-BACK`. It passes every agent still running, with its answer file or `no-file`; every OS process still running in the background (`nohup` or `&`) that one of its commands left or a runner's `PARTIAL` report lists, with its output file (an agent's wrapper is listed once, as the agent); and every undeclared path of the compare. No entry follows the marker. It stops; any later write by it is out of rules.

The next lead:
1. It only reads until the latest stop line of the marker in `inbox.md` is `old lead stopped <n>:` (<n> is the marker's entry number). With no line, or `stop failed <n>:`, it asks the main session, writes and starts nothing, and ends its turn; a result of an agent of its own that arrives meanwhile is saved after the success line. Before each new start it reads the latest stop line of each `HANDED-BACK.<n>` again.
2. A log that does not match a hash was edited: stop and tell the main session. Else it settles every reason that `<tool> check` lists: agents first, then lines and files, then the rename. `check` prints the exact line for each; only such a line, alone on its line in a log entry, settles something. It runs `check` again, with `--marker HANDED-BACK.<n>` after the rename, and starts nothing before the second answer is `YES`.
3. Agents. For each one that a stop line shows `interrupted` or `unknown` (any form) it reads the state itself, from the harness or the end of the transcript. A `no-file` agent that ended before its final answer, with no ordinary failure (out of turns, a tool or model error) and no new start under a fresh tag or run number: log `- Settling: resume <id> (stop line <k>)`, resume it at once by its id with a message that says only to go on, read its state again, log `- Settled: resumed <id>: <state> (stop line <k>)`. A `Settling` with no `Settled` after it is finished the same way, with a new message only if the agent still shows ended. One that still runs gets `resumed <id>: running` and no message. A resume is not a start: no new tag, run number or charge. Every other one gets `- Settled: not resumed <id>: <why> (stop line <k>)`; an ordinary failure takes the ladder (`conduct.md`, "When something goes wrong"). An agent, or a wrapper with no `.exit`, whose state nobody can read keeps its row and its wait; nothing is started or resumed for it, and the main session is told. The old lead's id never gets a message.
4. Lines and files. One correction entry, also when there is nothing to correct: `- Correction: written after hand-back <n>, writer not known`, then `- Late lines: <a>-<b>` and a `- Late file: <path>` for each, as `check` prints them. It copies the stop line, says of each answer file the marker names whether it is open (no `.exit`), no result (exit code 124 or above 128, whatever the file holds: `spar.md`, step 2), saved (another `.exit`, not empty) or `no valid review` (missing or empty), and holds the Intent of the rename to `HANDED-BACK.<n>`; the next entry holds the Result. A later correction names only what no earlier one does. Late lines and files are never edited or removed.
5. Results come by file only, except from a `no-file` agent: its result counts when it returns, or when a state read after step 4 shows its final answer, which the lead takes from the end of the transcript. If its turn would end with only such waits open, the lead tells the main session the ids and stops; it does not poll.
6. A run that ended with no result (a wrapper that a stop line shows ended and that has no `.exit` older than that line's time, or a resumed agent that ended again before its answer) is logged `- Settled: run stopped at hand-back, no result: <id> (stop line <k>)`. Its old file is never read, nothing is written under the old tag, and it starts again by the usual rules: a review or spar side under a fresh tag (`spar.md`, "Rules"), or as `spar.md` step 8 says once the spar's 6 sessions are used up; others under the next run number, an implementer from the unit's branch; the `wait` moves to the new file. The stopped session still counts, in the chain count (`split.md`; the 8th too, recorded as "no result") and in the spar's 6 sessions, and the start takes a new charge; what extends a chain is in `quick-lane.md`, "Rounds". It is no fail: no ladder step, no failed confirm.
7. The output of a process counts only if every stop line of the marker shows it `finished before the stop`; else the step goes back in `next.md` and starts again once `ps -p <pid>` shows no process.

The main session keeps the latest line count and sha256 of the log that it saw in its own notes, outside the focus folder, and compares with that pair, not with `next.md`, each time it reads or resumes a log; a log that is shorter or no longer matches was edited: it stops. With a focus folder, the handover template above still holds the session note, and its Goal field names the charter path instead of restating the goal.

### Several features at once

The main session can run several downstream orchestrators, one per feature folder:

- The main session writes each charter. Two charters never list the same file, so the features do not collide.
- Each orchestrator owns exactly one folder. It reads that charter and log, and writes only log entries, `next.md`, `intents/`, `HANDED-BACK`, and the working files that `split.md`, `conduct.md` and `integrate.md` name there. It never writes another feature's folder, and never edits a charter.
- If a charter looks wrong, the orchestrator logs that as a question and stops; the main session decides.
- The main session follows each feature from the read set in `oversee.md` (the hand-over, `gates.md`, `next.md`, the state column of `units.md`), without reading the work or a log line; it touches the log only with the line count and sha256 check above.

## Not verified

The revised text is not yet tested live. Done by hand once, on one harness: the stop of the old lead (which also interrupted its background agents) and the resume of those agents. `tools/lead_handover.py` ran only in its tests and on copies of older markers; it checks forms, hashes, task states it is told and pids, not whether an entry or an answer is true, and `ps -p` cannot tell a pid that another process took. Not run live: the wrapper restart, the `no-file` path and the several-orchestrators case. Checked by nothing: the size limit, the log times, whether every running agent and process was passed to `mark`, and the `Scratch:` line. Not tested on any harness: whether the main session can read the state of a lead's child by its id, whether the next lead can read the state or the transcript of another lead's agent, whether the end of a transcript shows if an agent ended with or before its final answer or by an ordinary failure, whether a resumed agent returns its result to the lead that resumed it or to the old lead, whether a message resumes a stopped lead, and whether an interrupted wrapper leaves `codex` running to write the old file late. `tools/focus_check.py` checks the form of the Intent and Result lines and of the `Intent:` line of `next.md` (K1 to K5), not their truth; the limits of the compare are in `conduct.md`, "Not verified". The kit-version rules are not run live; `tools/kit_version_check.py` checks the `Kit:` lines and the old paths, prints each `Kit kept:` line as a `note:` without judging it, and warns about a charter or brief with no `Kit:` line. The main session decides from the notes.

Kit location. The kit root is the folder that holds `kumite_models/` and `tools/`; `<kit>` in a skill means this folder.
After a plugin install, the kit root is five folders above this skill's folder (the loaded root), and the command runs from any folder:

`PYTHONPATH="${CLAUDE_SKILL_DIR}/../../../../.." python3 -m kumite_models show --harness claude-code --role <role> --project-dir <project folder>`

Kit version. The `Kit:` value is the version of the kit this session loaded: `version` in `.claude-plugin/plugin.json` in the loaded root. Never write a version whose rules you are not running. Take the first rule that fits:

1. The loaded root is below the user's plugin folder: read `installed_plugins.json` there and take every object in every list under a `plugins` key that starts with `kumite@`. Loaded root equal to one object's `installPath`: current, write `Kit: <version>`. Equal to none: stale, write `Kit: <loaded> (installed <new>)`, where `<new>` is the one version all objects give (`several` if they differ; then also ask the user); start no new chain and tell the user to restart the session; until then treat the skills and the agents this session registered as the loaded version (an open chain: `handover.md`, "Each new generation"). No object, an empty list or an unreadable registry: say so and ask the user.
2. Loaded from the project's own skills folder (an `install.py` copy): the registry is not read. Write `Kit: copy (checkout <version>)`; the kit root for commands is the kit checkout that was installed from. A copy is never called stale, and the checkout's version is never written as the `Kit:` value.
3. The loaded root is not below the user's plugin folder, is not a project copy (for example a `--plugin-dir` load from a checkout) and holds `.claude-plugin/plugin.json`: it counts as the installed kit; write `Kit: <version>`.
4. `${CLAUDE_SKILL_DIR}` was not filled in, or that folder has no `kumite_models/`: find the kit root with a search for `**/kumite_models/__main__.py` below the user's plugin folder, and use the folder two levels above that file as `PYTHONPATH`. Several matches are normal and never mean stale: use the one match that equals a registry `installPath`; if none or more than one does, ask the user which one. Write `Kit: unknown (loaded folder not known; installed <version>)`.

If the kit cannot be found or its version cannot be read, write `Kit: unknown (<reason>)`, never a guess, and ask the user where the kit is.
