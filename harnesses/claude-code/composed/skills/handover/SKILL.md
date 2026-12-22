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

Copy the block, fill every field in full, and give it to the fresh session.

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

The front matter keys:

- `generation`: a number that starts at 1 and goes up by one with each handover.
- `status`: `in-progress`, `blocked` or `done`.
- `completion_condition`: the observable state that means the work is finished.

## Focus folder

A handover is rewritten each time, so over many sessions the goal drifts. For a feature that spans many sessions, keep the parts that must not drift in a folder: `.kumite/focus/<feature>/`, in the main checkout, not in a lane's worktree (under kumite, in the lead's worktree: `kumite.md`). Give its full path in every brief. Do not commit it unless the team wants it shared (this exception does not apply under kumite: kumite never commits `.kumite/`); otherwise never commit `.kumite/`: stage by explicit path, never `git add -A` or `git add .`. A team that wants it ignored adds `.kumite/` to `.gitignore` as a normal reviewed change. Templates: `examples/focus/` in the kit checkout; if it is not at hand, the field lists below are enough.

- `charter.md`: the goal, the completion condition, the exit condition, the hard constraints, the limits (most units running at once, load limit, budget line) and the files in scope. The exit condition says when to stop even if the goal is not met, for example a budget, a date or a number of failed rounds. Only the main session changes it. Each change gets a dated line in its `## Changes` list: what changed, the reason and who decided. A ruling that changes how agents run (models, who reviews) goes into the charter, not only the log. A limit that lives outside the repo and this folder (a private config) is named in the charter, with a way to check it without printing its value, for example the sha256 of the file. If the limit was changed by someone else and you cannot check it, log it as "owner fact, not verified"; the gate's own check is then the proof.
- `log.md`: append-only. One entry per step: a number, the date, what was done, the commit sha, each review verdict with its reviewer's model, the budget line (`conduct.md`), and the result. Before an action an entry holds its `- Intent:` field (the Intent's number is the entry's); after it a later entry holds the Result line with `new files:` and `(intent <n>)`, naming that earlier Intent (`conduct.md`, "Around every action"). A fail is written as a fail. A later step never edits an older entry; a fix is a new entry. Write every time from `date`, never from your own sense of time. In an append-only notes file other than `log.md`, one writer owns the numbers; the others append without a number and the owner numbers them.
- `next.md`: only the next concrete step, plus the facts it was written against: the number and commit sha of the last log entry, the line count and sha256 of `log.md`, and the sha256 of `charter.md`. It also holds `Intent: <n> <the text of the latest "- Intent:" field>`, replaced each time the lead writes an Intent, and `Scratch: <path> (<repo path>, <branch>)`. It also lists each running agent, one line each: its address (agent id, session id, or shell job and its answer file) and what it waits on. It must not restate the goal or the constraints.
- Size: keep `units.md` and `next.md` under about 4 KB each. Move the detail of closed rows to `log.md`.
- Anything a resume needs, such as briefs and prepared scripts, lives in this folder, not in a scratch folder. Mark a prepared script "not run" until it has run once.
- Results are file-first (`conduct.md`). A lead that hands back lists its running agents in `next.md`; their results reach the next lead only through files.

### Each new generation

1. Read `charter.md` first, in full.
2. Read `log.md`. Never rewrite, shorten or summarise it.
3. Read `next.md` and compare its facts. The first lines of `log.md`, as many as it names, must still have the sha256 it names (`head -n <count> log.md | shasum -a 256`); if not, or that entry has another sha, the log was edited: stop and tell the main session. Also compare the log with the line count and sha256 in your brief (below): the first lines it names must still match; `next.md` alone is never enough, because the orchestrator can rewrite it. The main session on resume compares with the latest pair it recorded itself. Then, before you write anything, check for `HANDED-BACK` (see "Hand-back" below). If there are later log entries, or `charter.md` has another sha256, `next.md` is stale: work from the log and the charter, and write a new `next.md`.
4. Compare the repository with the last log entry: the branch head and `git status`. A commit or change that no entry records is logged first, as found and not reviewed, with result unknown: `Result: unknown (found, not reviewed)`, naming no Intent, as none exists. If the step in `next.md` is already done there (its commit exists or is merged), do not do it again: log that and write a new `next.md`.
5. Read `charter.md` again before each step, not only at the start. Do the step. Append its log entry, then replace `next.md`.

### Hand-back

A lead that hands back writes `next.md`, then writes `HANDED-BACK` in the focus folder: the time (from `date`), the number of its last log entry, the log's line count and sha256, and each agent still running: its id and the answer file it will still write, or `no file`. The lead's last entry holds `- Intent: lead | run: write HANDED-BACK | at: <focus folder>@<sha> | files: HANDED-BACK | stop: marker written` (`<sha>` from `git -C <focus folder> rev-parse HEAD`). It runs the compare (`conduct.md`, "Around every action") first, then writes the marker; the marker's last line is `Result: handed back | new files: <"as listed" or "undeclared: <paths>"> (intent <n>)`, and no entry follows it. Then it stops. Any later write by that lead is out of rules; in the trial a lead wrote log entries, a brief and a trial note after its hand-back.

The next lead looks for `HANDED-BACK` before it writes anything. Reading and listing are not actions, so this check needs no log entry first. The rename is an action: the correction entry holds its Intent and the next entry its Result. The first scan writes that entry even with nothing to correct; when a later scan writes none (below), an entry of its own holds the Intent. If the file is there, the log's first lines, as many as it names, must still have its sha256; if not, the log was edited: stop and tell the main session. Then look in `inbox.md` for the latest stop line of this marker (below); until the latest is `old lead stopped <n>:`, write nothing, rename nothing and start no agent. List files newer than it (`find <focus folder> -type f -newer <focus folder>/HANDED-BACK`). Log every log line after the line count it names, and every listed file except `log.md`, the main session's (`inbox.md`, `stop/`, `HALT`) and the answer files the marker names with their `.exit` files, as one correction entry that names the marker's entry number: "written after hand-back, writer not known". If the log already has such a correction entry (a lead stopped before the rename), log only the lines after that entry and the listed files it does not name, in a new correction entry; if there are none, write no correction entry. Never edit or remove them. Then rename the file to `HANDED-BACK.<n>`, where <n> is the entry number it holds.

After the hand-back the old lead's running agents report by file only: a result counts only as the answer file the marker names, with its `.exit` file, and the next lead reads it there. So a lead hands back only while every agent still running saves its own answer (a CLI side whose wrapper writes the answer and `.exit`: `spar.md`, step 2). An agent whose result only the lead can save (an Agent tool side, an implementer, a runner, a reviewer, an arbiter or confirm run) is waited for first, and its result saved. If the lead cannot wait, the marker lists that agent as `no file`, with its id.

From the moment `HANDED-BACK` is written the main session sends the old lead nothing: messages go to the next lead only. Once the next lead is running, the main session stops the old lead's task and each `no file` agent (the harness's stop for a background task), then reads the state the harness shows for the old lead's task and each task the marker lists. When the old lead's task and every `no file` agent show stopped it appends one line to `inbox.md` in the focus folder: `old lead stopped <n>:` (<n> is the marker's entry number), the time (from `date`), and each task id, the old lead's first, with its state; a CLI wrapper that still runs keeps its wait (below). If the old lead or a `no file` agent does not show stopped (it still runs, or its state is unknown), or the old lead writes or sends anything later, it appends `stop failed <n>:` in the same form and stops it again; after a second failure it tells the owner. After each stop line it tells the next lead. The latest of the two lines for the marker decides. In the trial a handed-back lead was resumed by a message and by its own agents ending, and went on working each time.

The next lead reads the latest stop line of this marker in `inbox.md` before the scan and before each new start. With no line, or a latest `stop failed <n>:`, it asks the main session, writes and starts nothing, and ends its turn; the marker stays. A result that comes back from one of its own agents meanwhile is saved when a later stop line arrives, not dropped. With a latest `old lead stopped <n>:` it runs the scan above; after a `stop failed`, it runs the scan again once the later success line is there (`find <focus folder> -type f -newer <focus folder>/HANDED-BACK.<n>` once the marker is renamed), leaves out the files and entries of its own, and logs the rest as an added correction entry that cites the later success line, written even when the rest is empty. Every later generation of the next lead reads the latest stop line for each `HANDED-BACK.<n>` in the focus folder too, so a `stop failed <n>:` after the rename is still seen. Its first entry after the first success line (the correction entry, or a hand-back entry if there is none) copies that stop line, once per marker, and lists each answer file the marker names: no `<file>.exit` is still open and stays in `next.md` with its wait; `.exit` and `test -s <file>` is saved; `.exit` with the answer missing or empty is no answer (`no valid review`). A stopped `no file` agent, or a CLI wrapper the stop line shows stopped with no `.exit`, is a run that ended with no result. The next lead writes no result file and no `.exit` for it, never reads the old file under that tag even if it is not empty, logs "run stopped at hand-back, no result", and starts it again by the usual start rules: a review or spar side as a rerun under a fresh tag (`spar.md:49`), others under the next run number; the `wait` moves to the new file; an implementer goes on from the unit's branch. The stopped session stays counted in the chain budget (`split.md:60`) and the spar's 6 sessions (`spar.md:55`), and the start takes a new charge. A stopped review is a review with its result: if it was the 8th, nothing is started; the lead logs it, waits for the reviews already started, and sends the chain to the owner by the path in `split.md:60`, marking the review "stopped at hand-back, no result". A stopped run is not a fail: no ladder step (`conduct.md:36-40`) and no failed confirm (`arbiter.md:59`). `spar.md:28` ("never restarts the side") applies to a wait handed back with the side running. A task the stop line shows as running or unknown keeps its wait; a `no file` agent not shown stopped is never run again: tell the main session.

The main session writes the log's line count and sha256 into each brief it gives an orchestrator, and keeps the latest pair it saw in its own notes, outside the focus folder. Each time it reads or resumes a feature's log it compares with that latest pair, not with `next.md`. A log that is shorter, or whose first lines no longer match that sha256, was edited: stop and tell the main session.

With a focus folder, the handover template above still holds the session note, and its Goal field names the charter path instead of restating the goal.

### Several features at once

The main session can run several downstream orchestrators, one per feature folder:

- The main session writes each charter. Two charters never list the same file, so the features do not collide.
- Each orchestrator owns exactly one folder. It reads that charter and log, and writes only log entries, `next.md`, `intents/`, `HANDED-BACK`, and the working files that `split.md`, `conduct.md` and `integrate.md` name there. It never writes another feature's folder, and never edits a charter.
- If a charter looks wrong, the orchestrator logs that as a question and stops; the main session decides.
- The main session follows each feature from its last log entry and its `next.md`, without reading the work itself.

## Not verified

Run live on 2026-12-22 in a scratch-clone test of the kit; a later trial resumed from a focus folder and found the gaps these rules fix. The revised text is not yet tested live; the hand-back freeze and its scan were not run live. The stop of the old lead was done by hand once in a trial; the stop line, the wait for it, the latest-line rule, the `no file` path, the wrapper restart and the file-only reports were not run live. Not tested on any harness: whether stopping a lead's task also stops its children, whether the main session can read or stop a lead's child by its id, whether a message resumes a stopped task, and whether a wrapper shown stopped leaves `codex` running to write the old file late (ignored under the old tag). Not verified: nothing checks the folder, the size limit, the agent list, the log times, the `HANDED-BACK` marker or its correction entry, the stop, its line or the file-only reports (they hold by instruction only), and the several-orchestrators case was not run. Nothing checks the Intent and Result lines or the `Intent:` and `Scratch:` lines of `next.md`; the limits of the compare are in `conduct.md`, "Not verified".
