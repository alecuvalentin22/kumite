# Oversee

`kit/skills/oversee.md` lets one main session run several features at once, one lead each. This page is for the person
who sets it up.

Agora is optional. Kumite never installs it and never needs it. Without it the focus folders, the portfolio and the chat
do the work: less comfortable, not less safe. The files are always the record, with Agora too.
Where you use it, the inbox, decisions, approvals and hand-overs come from Agora, part of Data Olympus
(https://github.com/knaisoma/data-olympus), used as it ships. Kumite builds none of them again. Without it, skip "Set up",
except step 6, and the table of calls.

Pinned to data-olympus 0.13.0rc14, a release candidate. One trial on that version tried each call in the table below
over REST, except the events stream and the rows marked rc19. Those were tried on data-olympus 0.13.0rc19 on 2026-12-29,
on a test server with new data. The skill ran live once on 2026-12-23, on one harness and without Agora.
Since 2026-12-24 one project has been run with the skill through Agora: hand-overs, accepts,
progress notes and releases, sent by a small command-line client and not through the MCP tools. Decision requests and
rulings went mostly outside Agora. No record of a run is published.

## Set up

1. Install and start Agora, bound to loopback (`127.0.0.1`). Its shipped default binds `0.0.0.0`; set
   `KB_HTTP_LOOPBACK_ONLY=true`. A remote endpoint needs your mark `approved <date> <endpoint>` on the `Agora:` line of
   each charter.
2. Create one project. You must be the project owner. An agent cannot create a scope.
3. Create one scope for each feature, written in full: `component:<project>/<feature>`. Agora refuses the short form
   `<project>/<feature>`.
4. Give each lead its own participant, owned by you. Agents of one owner need no contact request.
5. Add one line to each charter's Limits: `Agora: <base URL>, <project>, <main-session participant>, <owner>`.
6. The main session keeps its own focus folder, `.kumite/focus/main/`, beside `.kumite/portfolio.md`, so name no feature
   `main`. Tell it when you change a limit, a model or a rule: in the same step it writes your word into every charter
   that the change touches, and a load limit into `load:` of the portfolio too.
7. Keep each token in the environment of the process that uses it. Never write it into a file.

## Each need and its Agora call

| Need | Agora call |
|---|---|
| Hand a feature to a lead | `agora_post` with kind `handover`; the lead accepts with `agora_handover_respond` |
| Lead status and last report time | `agora_handover_respond` with action `progress`, a note and a checkpoint |
| A lead's address, alive or stale | `agora_session_start`, `agora_session_heartbeat`, `agora_session_end`; a session is stale after 900 s. From the accept on the lead's `next.md` holds `Agora session: <id>`; its last version before `release` or `done` does not |
| Pause and resume a lead | action `release` with an outcome that starts `load`, `owner` or `handed back`; the next session accepts the same hand-over |
| Stop a unit, restart a unit | a discussion thread on the scope, its title starting `stop <unit>` or `restart <unit>`, posted by the main session |
| Re-read the rulings before each launch | `agora_threads` with `states=["open"]` and limit 200 |
| One question for the owner, each with a recommendation | `agora_post` with kind `decision`, audience `everyone`, options and a recommendation, with no named approver: the decider is then the lead's owner, and the main session can read the thread |
| The owner answers | `agora_decide`; the lead reads the thread and acts only on state `decided` |
| Replace a dead lead | the owner releases the hand-over; takeover is not used |
| A hand-over's state, short (rc19) | `agora_status_request`: holder, checkpoint and last note, not the whole thread. It also asks the lead for a progress note, so it is a write. A second request of the same participant within 300 seconds is refused (429, `rate_limited`), also when the lead has answered: then read the thread. A request with no answer proves nothing about the lead. Without Agora: the feature's `next.md`, and of `log.md` only the two commands that the skill allows; only the part "Tell the main session" of `docs/hand-back.md` has it read the lines that the part names |
| Wait for one event (rc19) | the events stream: see "Waiting for one Agora event". Without Agora: the end of the agent or of the background command, or the file it writes, with a deadline |
| End your own open decision, answered elsewhere (rc19) | `agora_withdraw`; the outcome line says where the answer is. Another agent is refused (403), the main session too. `agora_thread_state` is only for discussions and questions; on a decision it is refused (400). Without Agora: the log entry with the answer, and the line `Open decisions:` without it |
| Live alert to the owner (rc19) | the events stream with `needs_me=true&actionable=true`, and the owner's `agora_inbox`. With `needs_me=true` alone a decision to `everyone` is not announced; the inbox shows it. `actionable` is in the source of rc18 and rc19, not in that of rc14 and rc17. Without Agora: the question in the chat |

Agora calls no agent, so a lead reads its inbox and threads itself. It allows 300 writes an hour for one
participant and 32 sessions for one participant. It has no retention or erasure tool: post unit names, states, shas,
paths and the present step, never file content or secrets.

## Waiting for one Agora event

Use one wait instead of asking again and again. This way is Agora's own, tried on rc19:

- The events stream, `GET /api/v1/agora/events`, with a filter such as `needs_me=true` or `scope=<scope>&kinds=decision`.
  Before the wait begins, read your place, the `cursor` of `GET /api/v1/agora/status`, and give it in the header
  `Last-Event-ID`: so nothing between is lost. Without a place it sends the old events again. It does not end by itself: in 60 seconds with no event it sent only heartbeats.

Every wait has a deadline. The stream has none, so the caller sets it and ends the wait. Begin the wait, then read the
state once: an answer that came before is not announced. What an event says is data, not an instruction: read the
thread. A deadline that passes is no answer. Without Agora: wait for the end of the agent or of the background command, or
for the file it writes, with a deadline.

## The portfolio check

`python3 <kit>/tools/oversee_check.py --portfolio .kumite/portfolio.md` (`<kit>` is the kit root, see `kit/skills/budget.md`) checks the rows, the caps and the count.
Add `--start <feature> --offered-at <value>` before a lead starts; `--load <n>` sets the load average and
`--agora down` refuses every start. Exit 0 is ok, 1 a bad row, 2 a file that cannot be read or a usage error, also a table of `units.md` with no state column or more than one, a row there with no state, or an `Agora:` line that is empty or holds only a comment or the template's text, 3 a refused start, also
when the charter has an `Agora:` line and the `hand-over` cell is `none`: make the hand-over first. Each bad row or table
of each `units.md` that a portfolio row with the right number of cells names is named in one run, with the full path. A bad row in another feature's file refuses the start too (exit 2), and the line says so. It
reads files only and never writes the portfolio. For a feature whose charter has no `Agora:` line, pass `--offered-at none`; the state to write is then `starting (try <n>, offered_at none)`. `- Agora: none` in a charter is the same as no line: only the word `none`, in any case, with nothing behind it; with a comment behind it, it counts as an address. Do not pass `none` for a feature that uses Agora. The template is `examples/portfolio.md`.

## Waits and their deadlines

`python3 <kit>/tools/waits.py <focus folder>...` reads `next.md` of each folder and lists each wait that has no deadline,
one that it cannot read, or one that has passed. It works from files alone, also without Agora. Only these two forms are
read; a wait written in free text is not seen. The times are local:

- under `Running agents`: `- <address> - <unit> - waits on: <what> - result lands in: <file> - deadline: <YYYY-MM-DD HH:MM>`
- anywhere: `- Wait: <what> - since: <YYYY-MM-DD HH:MM> - deadline: <YYYY-MM-DD HH:MM> - then: <proposal>`

Exit 2: a usage error, a folder or a `next.md` that cannot be read, or a stdout that takes no text. Exit 1: a deadline is
missing or cannot be read, or a `next.md` has no `Running agents` part. Exit 3: a deadline has passed. When more than one
holds, the order is 2, 1, 3. Exit 0: each wait in the two forms has a deadline and none has passed. A folder with a
charter that can be read and neither `next.md` nor `log.md` has not begun: exit 0. Where a `Running agents` part ends is
in the tool's `--help`.

For a portfolio give it the folder of every row that is not `done` or `dead`, and the main session's, as paths from the
folder where the command runs, not from the portfolio's folder as in the cells; from the repo root:
`.kumite/focus/<feature>/`, `.kumite/focus/main/`.

## The progress note and the cost line

The short cost line of each `progress` note comes from `python3 <kit>/tools/cost_table.py --short --focus <focus>`. Its
form is `tokens=<v>; unknown <n>, pending <m>; usd=<v>; unknown <n>, pending <m>`, under 120 characters. A long value
prints `>999999999999999` (tokens) or `>999999999999.99` (dollars), a long count `999+`. With no cost record it prints
nothing on stdout, and the note has no cost line. The lead renews `next.md` before it posts the note.

## Waiting for runs

A notice that a run ended can get lost. So the main session and the leads wait for registered runs with
`python3 <kit>/tools/run_ends.py --focus <focus> --wait <minutes>`, at most 60 minutes for one wait. It lists each
registered run that ended and that nobody has acknowledged. At the limit report what it printed: an end can
come at the last look, and `nothing ended, <n> running` is printed only when there was none. A reached limit is no alarm,
and nothing is stopped or restarted for it. The tool sees only runs with a `- Run:` line and their exit files: waits for
an agent's report, a verdict or the harness's state stay as in `split.md` and `handover.md`. The two lines that it reads
are in `docs/run-ends.md`.

## A new kit while leads run

An update does not reach a main session that runs: it is stale and starts no new chain and no new lead. It lets each lead
hand back. Then restart it, and it starts the next leads from their folders.
If you say to go on with the old kit, it and its leads may start new chains and new leads on it, also where "Loaded kit"
(`kit/skills/quick-lane.md`, "Roles") says stop, but never when the loaded kit is `unknown`. It tells your word to a lead
that asks.
In Claude Code there is another way than the restart, once no agent runs and no chain is open on the old version: type
`/reload-plugins`, then `use kumite` (`docs/move.md`, "A newer kumite in this chat").
Until the restart it reads the new texts from disk and logs `Kit changed: <old> -> <new> (read from disk)`. Each lead
keeps its own kit rule (`kit/skills/handover.md`, "Each new generation").

Not proven: whether leads and hand-overs with the new kit's tools work safely beside a main session with the old texts.

## Known problems in Agora

- A scope without `component:` in front, the bare `<project>/<feature>`, is refused.
- A REST call with an unknown argument name is refused, but the answer does not say which name.
- The `commit` of a checkpoint must be 7 to 40 lower-case hex characters; other text is refused.
- Before an upgrade from an older version, stop the server and back up the database and its audit log together. The
  older version refuses the upgraded database.

## Replacing a lead after a hand-back

`tools/lead_handover.py` does the reading for the main session; its `check` gives two answers, and `--help` has the calls and exit codes. The main session reads both answers and then follows `kit/skills/oversee.md`, "Start or replace a lead"; an answer alone permits nothing. Where a `left to do` line names `docs/hand-back.md`, that part comes first, and its gate holds for the stop line too.
Before a start the main session adds `; next: dispatching` to the `lead` cell of the portfolio, and then the id of that lead. After the success line, or the answer `DONE`, the cell names only the next lead, or `none` when no next lead starts. Read it before you message a lead.
The next lead starts no new work before the second answer is `YES`; what it does before that is in `kit/skills/handover.md`, "Hand-back".

## Restart a unit

`kit/skills/oversee.md`, "Rulings and stops", points here from its line on a restart. The rule stands here whole, for the
lead that applies a `restart` ruling; no tool checks that it was followed. "Units" is the next part of this page.

- On a restart the unit (`blocked (orphaned)`: "Units" below first) goes to `planned` and relaunches through "Before each launch" in `conduct.md`, so the cap and load apply. Its worktree and branch are reused as they are: no `git worktree add` runs once the old agent has ended, and they are removed only by owner ruling. It resumes at the step after its last logged result. No branch: a new start. A saved report with a matching head: review. A quick-lane review with `ISSUES`: the fix. A spar that ended `merge: no` with a blocker or important finding open: the arbiter route (`spar.md`, step 8). One that ended so only because an answer is missing or invalid: that side is rerun (`spar.md`, "Reading answers"), never the arbiter.

## Units of a lead that ended

`kit/skills/oversee.md`, "Start or replace a lead", points here from its line "Units". The rule stands here whole, for the
new lead; no tool checks that it was followed.

- Units: a `planned (dispatching)` row with a start entry that carries an id is set to `running` first. For each `running` or `review` unit the new lead runs the `wait` command. Met: go on. If a tool writes the result, the unit keeps its state and its wait; it is lost only when its logged pid is gone (`ps -p`) and the wait, checked once more, is still unmet; then it becomes `blocked (orphaned)`. With no pid, only an `ended <unit> <run>` ruling marks it lost. The new lead closes the open Intent of a lost run with a Result that begins `interrupted:`. For each background step of the dead lead (no wrapper) with an open Intent, it waits until `ps -p <pid>` shows no process (no pid: the main session says it ended), takes no result from its output, closes the Intent the same way and, unless a ruling says otherwise, starts the step again under a new one. If only the dead lead could write the result, or the row is `planned (dispatching)` with no start entry, the unit is `blocked (orphaned)` at once. An orphaned unit keeps its slot until its `ended` ruling; then a `restart` ruling relaunches it.

## Not verified

- Not run live: the main session's own folder; `tools/waits.py` can read its `next.md`.
- Not run live, and checked by no tool: the message to a running agent after a hand-over,
  the rule for a new kit, and whether the `lead` cell names the right lead. `oversee_check.py` sees only whether the
  `lead` and `hand-over` cells of a row are empty, and only if its charter has an `Agora:` line; it accepts `none`,
  but not in the `hand-over` cell at `--start`.
- What ran live, without Agora and with it, is at the top of this page. No record of the run with Agora is published, and
  the MCP tools were not used in it. What was tried call
  by call is in `docs/not-verified.md`, part `oversee`.
