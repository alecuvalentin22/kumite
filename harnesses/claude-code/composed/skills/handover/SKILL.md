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
- `log.md`: append-only. One entry per step: a number, the date, what was done, the commit sha, each review verdict with its reviewer's model, the budget line (`conduct.md`), and the result. A fail is written as a fail. A later step never edits an older entry; a fix is a new entry. Write every time from `date`, never from your own sense of time. In an append-only notes file other than `log.md`, one writer owns the numbers; the others append without a number and the owner numbers them.
- `next.md`: only the next concrete step, plus the facts it was written against: the number and commit sha of the last log entry, the line count and sha256 of `log.md`, and the sha256 of `charter.md`. It also lists each running agent, one line each: its address (agent id, session id, or shell job and its answer file) and what it waits on. It must not restate the goal or the constraints.
- Size: keep `units.md` and `next.md` under about 4 KB each. Move the detail of closed rows to `log.md`.
- Anything a resume needs, such as briefs and prepared scripts, lives in this folder, not in a scratch folder. Mark a prepared script "not run" until it has run once.
- Results are file-first (`conduct.md`). A lead that hands back lists its running agents in `next.md`; their results reach the next lead only through files.

### Each new generation

1. Read `charter.md` first, in full.
2. Read `log.md`. Never rewrite, shorten or summarise it.
3. Read `next.md` and compare its facts. The first lines of `log.md`, as many as it names, must still have the sha256 it names (`head -n <count> log.md | shasum -a 256`); if not, or that entry has another sha, the log was edited: stop and tell the main session. Also compare the log with the line count and sha256 in your brief (below): the first lines it names must still match; `next.md` alone is never enough, because the orchestrator can rewrite it. The main session on resume compares with the latest pair it recorded itself. Then, before you write anything, check for `HANDED-BACK` (see "Hand-back" below). If there are later log entries, or `charter.md` has another sha256, `next.md` is stale: work from the log and the charter, and write a new `next.md`.
4. Compare the repository with the last log entry: the branch head and `git status`. A commit or change that no entry records is logged first, as found and not reviewed, with result unknown. If the step in `next.md` is already done there (its commit exists or is merged), do not do it again: log that and write a new `next.md`.
5. Read `charter.md` again before each step, not only at the start. Do the step. Append its log entry, then replace `next.md`.

### Hand-back

A lead that hands back writes `next.md`, then writes `HANDED-BACK` in the focus folder: the time (from `date`), the number of its last log entry, the log's line count and sha256, and the answer files its running agents will still write. Then it stops. Any later write by that lead is out of rules; in the trial a lead wrote log entries, a brief and a trial note after its hand-back.

The next lead looks for `HANDED-BACK` before it writes anything. Reading and listing are not actions, so this check needs no log entry first. If the file is there, the log's first lines, as many as it names, must still have its sha256; if not, the log was edited: stop and tell the main session. List files newer than it (`find <focus folder> -type f -newer <focus folder>/HANDED-BACK`). Log every log line after the line count it names, and every listed file except `log.md`, the main session's (`inbox.md`, `stop/`, `HALT`) and the answer files the marker names with their `.exit` files, as one correction entry that names the marker's entry number: "written after hand-back, writer not known". If the log already has such a correction entry (a lead stopped before the rename), log only the lines after that entry and the listed files it does not name, in a new correction entry; if there are none, only rename the file. Never edit or remove them. Then rename the file to `HANDED-BACK.<n>`, where <n> is the entry number it holds.

The main session writes the log's line count and sha256 into each brief it gives an orchestrator, and keeps the latest pair it saw in its own notes, outside the focus folder. Each time it reads or resumes a feature's log it compares with that latest pair, not with `next.md`. A log that is shorter, or whose first lines no longer match that sha256, was edited: stop and tell the main session.

With a focus folder, the handover template above still holds the session note, and its Goal field names the charter path instead of restating the goal.

### Several features at once

The main session can run several downstream orchestrators, one per feature folder:

- The main session writes each charter. Two charters never list the same file, so the features do not collide.
- Each orchestrator owns exactly one folder. It reads that charter and log, and writes only log entries, `next.md`, `HANDED-BACK`, and the working files that `split.md`, `conduct.md` and `integrate.md` name there. It never writes another feature's folder, and never edits a charter.
- If a charter looks wrong, the orchestrator logs that as a question and stops; the main session decides.
- The main session follows each feature from its last log entry and its `next.md`, without reading the work itself.

## Not verified

Run live on 2026-12-22 in a scratch-clone test of the kit; a later trial resumed from a focus folder and found the gaps these rules fix. The revised text is not yet tested live; the hand-back freeze and its scan were not run live. Not verified: nothing checks the folder, the size limit, the agent list, the log times, the `HANDED-BACK` marker or its correction entry (they hold by instruction only), and the several-orchestrators case was not run.
