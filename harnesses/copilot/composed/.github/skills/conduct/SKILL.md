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
3. Read the limits from the charter: the most units running at once, the load limit, and the budget line. If the charter has no load limit, use the number of CPU cores; if it names no cap, run one unit at a time. Write a cost you do not know as "unknown", never as zero.
4. Check the machine: the 1-minute load average (`uptime`). Above the limit, start nothing new: no lane, review, spar round 2, rerun or full test run. Let what is running finish; never kill a run to lower the load. Look again when a run ends and when a session resumes. If the load is over the limit and nothing is running, no run will end: write the step "check `uptime`, then start what waits: <the units, reviews, spar rounds, reruns or test runs>" in `next.md`, tell the main session or the owner, and stop; do not poll.

## Launch

1. A unit is ready when its state is `planned` and every unit it depends on is `merged` or `done`.
2. A table written at planning shows every unit `planned`. If `units.md` shows that unit in another state, or `log.md` has a start entry for it with no later result, or its worktree or branch exists (`git worktree list`; a resumed branch the table names is expected), stop and find out why; do not start it twice. A log entry may say a unit started only if it carries the agent id or process id the harness returned for the dispatch; with no id the unit stays `planned`. In the trial a lead logged "start U5h" with no agent behind it. Step 3 prepares the unit and step 4 dispatches it. Just before the dispatch, set the unit to `planned (dispatching)` in `units.md` (still planned, not ready). When the dispatch returns the id, append the numbered entry with the result "running" ("start U3", with `- Id: <the id>`; it counts in the line count that `next.md` records) and set the unit to `running`. A dispatch that returned no id, or a `planned (dispatching)` row with no start entry and no foreground call still open, means an agent may be running with no id (a refused background start is neither: its foreground retry in step 4 is the same dispatch): stop and tell the main session; do not start that unit again.
3. A unit that depends on others needs a fresh base: set its base sha in `units.md` to the current tip of the target branch (the merge rule below), which holds the merged dependencies. Make its worktree from that sha, as the quick lane says. Write its brief, in the quick lane form, to `briefs/<unit>.md`, with the worktree path.
4. Start every ready unit up to the cap in one turn (`planned (dispatching)` rows count toward the cap): one implementer per unit, or a runner for a unit that changes no file; the lead reads the runner's report and moves its unit to `done` if its check passed, `blocked` if not. If agents started in the background are refused (the harness started nothing and returned no id), start them in the foreground; a refusal is not a dispatch with no id, and the row stays `planned (dispatching)` while that foreground call is open; several foreground agents started in one turn still run in parallel (seen in Claude Code on 2026-12-22). A foreground start returns its id only when the agent ends: its unit stays `planned (dispatching)` while it runs, and then its start entry with that id and its result entry are appended together.
5. Do not change tooling or shared files that a running unit reads while it runs.

## While units run

- Never poll an agent and never ask one how it is doing. Act on its report when it ends.
- When an implementer or runner returns its report, read its branch yourself: the head sha, `git diff --stat` against the base, and the check output. Its words are not proof. Then write `reports/<unit>-r<n>.md` in the focus folder yourself, with what you read; the `wait` command checks that file.
- Results are file-first. The lead writes each agent's result into the focus folder when it arrives, because a hand-back to a lead that has ended is lost. `next.md` lists every running agent: its address (agent id, session id, or the shell job and its answer file) and what it waits on. A lead that hands back lists them.
- Before you write an agent's output into the focus folder or a commit, or use an answer a tool saved there (`codex exec -o`), grep it for the words the owner forbids. Keep that list outside the repo and never print it. Mask each hit.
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

## After every change of state

Update `units.md`, append a log entry, and rewrite `next.md`.

**Budget line.** For every agent run (implementer, runner, reviewer, spar side) the lead records the figure the harness showed for it in that run's report (`reports/<unit>-r<n>.md`, or a `.cost` file beside a saved answer, never inside it): `claude -p --output-format json` gives `total_cost_usd` and per-model tokens in `modelUsage`; `codex exec` prints `tokens used` at the end; a Claude Code Agent tool completion notice shows `subagent_tokens` (a token total; it may not cover every call). A resumed session can show a running total: record only the increase. A harness or session that shows no figure, such as an interactive session or a background launch with no completion notice, gives "unknown" for that run. Each log entry's budget line sums the runs so far, tokens with tokens and dollars with dollars, and says which runs lack each: for example `Budget: 412k tokens (2 runs unknown); $1.84 from 3 runs, the others show no dollar figure`. Tokens are the total the harness shows; from `modelUsage`, add `inputTokens`, `outputTokens`, `cacheReadInputTokens` and `cacheCreationInputTokens` only (never `maxOutputTokens`, a limit, nor the `cacheCreationEphemeral*` fields, which repeat cache creation). Never turn tokens into money with a price you were not given.

## Questions for the owner

- Decide routine choices inside the charter yourself. Scope, spend, acceptance, credentials and anything that leaves the machine go to the owner.
- Write each question down when it comes up: what it blocks, the options, and your recommended default.
- Keep the other units moving. Send the open questions together in one message, each with its default.
- Merge rule (the one place that defines the target): the target is the branch the task explicitly asks to merge into; if none, the lead's own feature branch from the default branch. Under kumite the target is always the lead's branch (`kumite.md`). Merging into the lead's own branch needs no approval. Merging into any other branch needs the task to ask for that merge in words; naming a branch is not asking. The default branch is never merged into unless the task asks for exactly that. Otherwise show the result and wait for the owner's word.

## Not for

- A single unit: use the quick lane.
- Units that share a file: fix the split first.

## Not verified

A live trial on 2026-12-22 found the defects these rules fix; the revised text has not been run live, and the start-needs-an-id rule was not run live either. Nothing checks the cap, the load rule, the `HALT` file, the `HANDED-BACK` pointer, the start id, the sha pin, the word scan or the rerun rule.
