---
name: conduct
description: Run the ready units of a feature at the same time under a cap and a machine-load limit, act on reports instead of polling, and batch questions for the owner.
---

# Conduct

Run the ready units of a feature at the same time, each as its own quick lane, and keep them moving without watching them. The lead follows it by hand; no command checks it.

## When to use

- A feature has a unit table (`split.md`) with two or more units that do not depend on each other.

## Before each launch

1. Read `charter.md`, `units.md` and `log.md` in the focus folder (`handover.md`).
2. If a file named `HALT` is in the focus folder, stop. Only the owner or the main session writes or removes it. If `HANDED-BACK` is there, a lead already handed back: before you write anything, do the log checks in step 3 of "Each new generation" in `handover.md`, then follow its "Hand-back". Reading is not an action, and neither is a command that only reads or lists (`uptime`, `git worktree list`, `shasum`, `find`).
3. Read the limits from the charter: the most units running at once, the load limit, and the cost caps (`budget.md`). If the charter has no load limit, use the number of CPU cores; if it names no number for the most units running at once, run one unit at a time. Write a cost you do not know as "unknown", never as zero.
4. Check the machine: the 1-minute load average (`uptime`). Above the limit, start nothing new: no lane, review, spar round 2, rerun or full test run. Let what is running finish; never kill a run to lower the load. Look again when a run ends and when a session resumes. If the load is over the limit and nothing is running, no run will end: write the step "check `uptime`, then start what waits: <the units, reviews, spar rounds, reruns or test runs>" in `next.md`, tell the main session or the owner, and stop; do not poll.

## Launch

1. A unit is ready when its state is `planned` and every unit it depends on is `merged` or `done`.
2. A table written at planning shows every unit `planned`. If `units.md` shows that unit in another state, or `log.md` has a start entry for it with no later result, or its worktree or branch exists (`git worktree list`; a resumed branch the table names is expected), stop and find out why; do not start it twice. A log entry may say a unit started only if it carries the agent id or process id the harness returned for the dispatch; with no id the unit stays `planned`. In the trial a lead logged "start U5h" with no agent behind it. Step 3 prepares the unit and step 4 dispatches it. Just before the dispatch, write its Intent and set the unit to `planned (dispatching)` in `units.md` (still planned, not ready). When the dispatch returns the id, append the numbered entry with the result "running" ("start U3", with `- Id: <the id>`; it counts in the line count that `next.md` records; it names the dispatch Intent as `(intent <n>)` and does not close it) and set the unit to `running`. The entry written when the agent ends closes the Intent. A dispatch that returned no id, or a `planned (dispatching)` row with no start entry and no foreground call still open, means an agent may be running with no id (a refused background start is neither: its foreground retry in step 4 is the same dispatch): stop and tell the main session; do not start that unit again.
3. A unit that depends on others needs a fresh base: set its base sha in `units.md` to the current tip of the target branch (the merge rule below), which holds the merged dependencies. Make its worktree from that sha, as the quick lane says. Write its brief, in the quick lane form, to `briefs/<unit>.md`, with the worktree path and the record path `<worktree>/.kumite/intents-<unit>-<run>.md` (one new file per run; check it does not exist yet). A runner's brief carries the implementer's "Intent lines" section.
4. Start every ready unit up to the cap in one turn (`planned (dispatching)` rows count toward the cap): one implementer per unit, or a runner for a unit that changes no file; the lead reads the runner's report and moves its unit to `done` if its check passed, `blocked` if not. If agents started in the background are refused (the harness started nothing and returned no id), start them in the foreground; a refusal is not a dispatch with no id, and the row stays `planned (dispatching)` while that foreground call is open; several foreground agents started in one turn still run in parallel (seen in Claude Code on 2026-12-22). A foreground start returns its id only when the agent ends: its unit stays `planned (dispatching)` while it runs, and then its start entry with that id and its result entry are appended together.
5. Do not change tooling or shared files that a running unit reads while it runs.

## While units run

- Never poll an agent and never ask one how it is doing. Act on its report when it ends.
- When an implementer or runner returns its report, read its branch yourself: the head sha, `git diff --stat` against the base, and the check output. Its words are not proof. Then write `reports/<unit>-r<n>.md` in the focus folder yourself, with what you read; the `wait` command checks that file.
- Results are file-first. The lead writes each agent's result into the focus folder when it arrives, because a hand-back to a lead that has ended is lost. `next.md` lists every running agent: its address (agent id, session id, or the shell job and its answer file) and what it waits on. A lead that hands back lists them, after it has saved every result only it can save; from then on they report by file only (the one exception: a `no file` agent, whose result the next lead takes itself), the main session sends the old lead nothing and, once the next lead is running, stops the old lead's task only after those agents have ended (or at once if it cannot wait: the old lead writes or sends anything, or a state cannot be read), because the stop also interrupts them; after the stop and before the scan the next lead reads the state of each one, not only its result file, at once resumes by its id each that a stop line shows cut off and that ended before its final answer, and reads its state again (`handover.md`, "Hand-back").
- Before you write an agent's output into the focus folder or a commit, or use an answer a tool saved there (`codex exec -o`), grep it for the words the owner forbids. Keep that list outside the repo and never print it. Mask each hit.
- A writing agent's lines stay in its record until it ends or is found dead. Then read the record where it lies, mask a copy in the scratch folder, and only then copy it in as `intents/<unit>-<run>.md`; only the lead writes `log.md`. A wrapper's run log is raw output too: write it under the scratch folder, mask it there, and copy it in or leave it out. If the agent left no record, write that file yourself with the one line `no record: <why>`. A run that did not end by itself is closed with a Result that begins `interrupted:`; that entry moves no unit to `review`, and a commit it left is logged as found, not reviewed. A normal end with no record, an empty one or only `no record:`, and no commit is closed with a Result that holds `no actions`.
- Move an implementer's unit to `review` and start its review: the quick lane review, or a spar (`spar.md`) where two model families must agree. A runner's report (diagnosis, audit) never goes to `review`; a spec unit's draft is reviewed as `split.md` says.
- When a unit moves to `review`, write its head sha in `units.md`. Send the author no message that would make it edit after that pin. Any later edit is a new head and needs a new review.

## When something goes wrong

Climb this ladder, one step at a time:

1. The agent ran out of turns: write a smaller brief and start it again.
2. A tool or model error: retry once, on another model if the tool allows it.
3. A second failure: the unit is `blocked`, with the reason.

If an implementer cannot run the check or commit because its tool is denied, do not retry the call unchanged. Only if the deny is the implementer agent's own tool list, and the lead's own permissions allow it, the lead runs the check, reads `git status`, and commits the implementer's files unchanged on the unit branch, staging only the files in the brief's scope by explicit path; anything else in the worktree is reported, never committed. The lead logs who did what. If the harness, an organization policy or the owner denied it, or in any other case, it stops and asks; it never takes over.

A check that fails only on a test outside the unit's files gets one rerun; that rerun is not a stall sign. If the same test fails again, run the check on the base. If the base run finishes and the same test fails there too, log it as already present, naming the test; it does not block, and for the merge the check counts as passing when no other test and no other part of the check fails. Otherwise the unit is `blocked`.

Stall signs: the same failure output twice, the same file changed again and again, or a run far slower than the others. Mark the unit `blocked` and name the sign.

## Around every action

Before each action the lead writes one Intent line in `log.md`, after it one Result line. After every change of state it also updates `units.md`, appends a log entry and rewrites `next.md`.

- Action: one command or tool call that runs a program which can change something, starts an agent, or writes a file. A commit, a merge, a rename, a test run and writing a brief are actions. A chained shell line is one action; its `run:` names every command in it. Not an action: reading, a command that only reads or lists (`find`, `git rev-parse`), writing an Intent or Result, and a write on the closed list. In the focus folder and in `.kumite/lane/<branch>/`: `log.md`, `units.md`, `next.md`, `intents/` (records and `<n>.stamp`), `cost/`. Directly in the focus folder only, the main session's `HALT`, `inbox.md`, `stop/` and `charter.md`. In the scratch folder: its creation (mode 0700; check that you own it before you reuse one), the start file and its stamp. A writing agent's record in its worktree. Every other write is an action and goes in an Intent's `files:`; so do `HANDED-BACK`, `HANDED-BACK.<n>`, the lead's report and the saved copies.
- Intent, a field of a numbered log entry: `- Intent: <unit or "lead"> | run: <the command, or "agent <kind>"> | at: <where> | files: <every path it will write or create, or "none"> | stop: <what ends it>`. `<where>` is `<checkout path>@<sha>`, `<folder>@sha256:<64 hex digits>` for a spec pinned as copies (`spar.md`), or `<folder>@none` for a folder outside git that is not a pinned spec; never `@none` for a folder inside a checkout. `files:` may name a folder ending in `/` or `diff <sha>..<sha>`. The Intent's number is its entry's number. Write an empty `intents/<n>.stamp` and copy the Intent into `next.md` as `Intent: <n> <the text>`, replacing the older one.
- Result: the `- Result:` line gains ` | new files: <"as listed" or "undeclared: <paths>"> (intent <n>)`. Only a Result with `(intent <n>)` that is not `running` closes an Intent. An entry may hold one action's Result and the next Intent.
- Before the run, read `git -C <path> rev-parse HEAD`; run only if path and sha are the expected ones. For a unit (agent, check, recheck): the path in its brief and the base sha from `units.md`, or the head sha once it is in `review`. With no table: the base sha from the brief, and the head sha from the `- Commit:` of the latest entry that records the commit going to review (the implementer's closing entry, the lead's own commit entry, a fix pass, or a rebase or merge entry). An entry marked `found, not reviewed` is never that source. A pinned spec is checked by its sha256 list; writing a brief runs at the lead's own checkout and HEAD. A new worktree: `run:` is `git worktree add <path> -b <branch> <base sha>`, or for a resumed branch `git worktree add <path> <branch>` with the branch tip sha; a later rebase or merge is its own action in that worktree, and its entry's `- Commit:` (the resulting HEAD) is the sha for the next preflight.
- A merge runs in the checkout that holds the target branch (`git -C <path> branch --show-current`); `at:` is its tip and `run:` names the reviewed head sha of the unit.
- After the run, list `find <the at: folder> <focus folder> <its scratch folder> -type f -cnewer intents/<n>.stamp -not -path '*/.git/*'`. A path is allowed if Intent `<n>` lists it, if it is on the closed list, or if an Intent that was open after stamp `<n>` lists it. Every other path goes in `undeclared:`. Close a false one with a later entry `- Handled: intent <n>`.
- The dispatch Intent lists in `files:` everything the run may leave: a writing agent's brief files and record, a read-only agent nothing of its own; both the answer file, `<answer>.exit`, the wrapper's run log, the lead's report and the saved copies. Its stop is "the answer is complete in its skill's form". The scratch folder is `kumite-scratch-<12 hex digits of sha256 of the user checkout's absolute path, a NUL byte and the branch>`, beside the user's checkout and outside git; `next.md` holds `Scratch: <path> (<repo path>, <branch>)`. Do not start a new feature if it exists; a next lead of the same feature reuses it.

**Budget line.** Check headroom before each start, keep cost records in `cost/` in the focus folder, print the cost table at each checkpoint: `budget.md`.

## Questions for the owner

- Decide routine choices inside the charter yourself. Scope, spend, acceptance, credentials and anything that leaves the machine go to the owner.
- Write each question down when it comes up: what it blocks, the options, and your recommended default.
- Keep the other units moving. Send the open questions together in one message, each with its default.
- Merge rule (the one place that defines the target): the target is the branch the task explicitly asks to merge into; if none, the lead's own feature branch from the default branch. Under kumite the target is always the lead's branch (`kumite.md`). Merging into the lead's own branch needs no approval. Merging into any other branch needs the task to ask for that merge in words; naming a branch is not asking. The default branch is never merged into unless the task asks for exactly that. Otherwise show the result and wait for the owner's word.

## Not for

- A single unit: use the quick lane.
- Units that share a file: fix the split first.

## Not verified

A live trial on 2026-12-22 found the defects these rules fix; the revised text has not been run live, and the start-needs-an-id rule was not run live either. Nothing checks the cap, the load rule, the `HALT` file, the `HANDED-BACK` pointer, the stop of the old lead, the wait before it, the state read and resume of cut-off agents, the file-only reports, the start id, the sha pin, the word scan or the rerun rule, nor that an Intent was written before its action, that each action has one, or that `new files:` is true (it is the lead's statement, or the agent's). The compare uses `-cnewer`, which compares a file's ctime with the stamp's modification time, is not in POSIX and was tested on 2026-12-23 on BSD `find` and `bfs`, not yet on Linux `find`: chmod, extended-attribute and (system-dependent) rename changes are listed (a false `undeclared:` is closed with `Handled`); a file whose ctime equals the stamp's time, and the old files of a folder moved whole with `mv`, are not listed; same-name outputs of runs open together are not told apart. Oversee shows the `Intent:` line of `next.md`, which while a writing agent runs is the lead's dispatch Intent; the agent's own lines reach the focus folder when it ends.
