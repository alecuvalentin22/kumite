# Oversee

`kit/skills/oversee.md` lets one main session run several features at once, one lead each. The inbox, decisions,
approvals and hand-overs come from Agora, part of Data Olympus (https://github.com/knaisoma/data-olympus), used as it
ships. Kumite builds none of them. This page is for the person who sets it up.

Pinned to data-olympus 0.13.0rc14, a release candidate. One trial on that version tried each call in the table below
over REST, except the events stream. The skill ran live once, on 2026-12-23, on one harness and without Agora; it has not
run with Agora.

## Set up

1. Install and start Agora, bound to loopback (`127.0.0.1`). Its shipped default binds `0.0.0.0`; set
   `KB_HTTP_LOOPBACK_ONLY=true`. A remote endpoint needs your mark `approved <date> <endpoint>` on the `Agora:` line of
   each charter.
2. Create one project. You must be the project owner. An agent cannot create a scope.
3. Create one scope for each feature, written in full: `component:<project>/<feature>`. Agora refuses the short form
   `<project>/<feature>`.
4. Give each lead its own participant, owned by you. Agents of one owner need no contact request.
5. Add one line to each charter's Limits: `Agora: <base URL>, <project>, <main-session participant>, <owner>`.
6. Keep each token in the environment of the process that uses it. Never write it into a file.

## Each need and its Agora call

| Need | Agora call |
|---|---|
| Hand a feature to a lead | `agora_post` with kind `handover`; the lead accepts with `agora_handover_respond` |
| Lead status and last report time | `agora_handover_respond` with action `progress`, a note and a checkpoint |
| A lead's address, alive or stale | `agora_session_start`, `agora_session_heartbeat`, `agora_session_end`; a session is stale after 900 s |
| Pause and resume a lead | action `release` with an outcome that starts `load`, `owner` or `handed back`; the next session accepts the same hand-over |
| Stop a unit, restart a unit | a discussion thread on the scope, its title starting `stop <unit>` or `restart <unit>`, posted by the main session |
| Re-read the rulings before each launch | `agora_threads` with `states=["open"]` and limit 200 |
| One question for the owner, each with a recommendation | `agora_post` with kind `decision`, audience `everyone`, options and a recommendation |
| The owner answers | `agora_decide`; the lead reads the thread and acts only on state `decided` |
| Replace a dead lead | the owner releases the hand-over; takeover is not used |
| Live alert to the owner | the events stream with `needs_me=true`, and the owner's `agora_inbox` |

Agora never blocks or waits, so a lead reads its inbox and threads itself. It allows 300 writes an hour for one
participant and 32 sessions for one participant. It has no retention or erasure tool: post unit names, states, shas
and paths, never file content or secrets.

## The portfolio check

`python3 <kit>/tools/oversee_check.py --portfolio .kumite/portfolio.md` (`<kit>` is the kit root, see `kit/skills/budget.md`) checks the rows, the caps and the count.
Add `--start <feature> --offered-at <value>` before a lead starts; `--load <n>` sets the load average and
`--agora down` refuses every start. Exit 0 is ok, 1 a bad row, 2 a file that cannot be read or a usage error, 3 a refused start. It
reads files only and never writes the portfolio. For a feature whose charter has no `Agora:` line, pass `--offered-at none`; the state to write is then `starting (try <n>, offered_at none)`. Do not pass `none` for a feature that uses Agora. The template is `examples/portfolio.md`. The short cost line for each
`progress` note comes from `python3 <kit>/tools/cost_table.py --short --focus <focus>`.

## Known problems in Agora

- A REST call with an unknown argument name is refused, but the answer does not say which name.
- The `commit` of a checkpoint must be 7 to 40 lower-case hex characters; other text is refused.
- Before an upgrade from an older version, stop the server and back up the database and its audit log together. The
  older version refuses the upgraded database.

## Replacing a lead after a hand-back

`tools/lead_handover.py` does the reading for the main session (`kit/skills/handover.md`, "Hand-back"). `check` says whether the old lead may be stopped and whether the next lead can work; `stopline` records the stop in `inbox.md`; `brief` prints the next lead's brief, or a recovery brief. The tool stops, starts and messages nothing, and exit 2 is never a yes. The order of the steps is in `kit/skills/oversee.md`, "Start or replace a lead". The conditions are listed here; the README and the pictures only point to this list.

May the old lead be stopped?

- `WAIT`: a listed agent or process runs, or nothing shows that it ended (a state that cannot be read too; then only the owner can say that it ended). Wait with no time limit: the stop of a lead also stops its agents.
- `WAIT` also when the marker is not in the form `mark` prints. `check` then shows every line of the marker, and only the owner's word ends that wait. A file newer than the marker is `WAIT` too, not `STOP NOW`, while the marker is not in that form or a listed agent without an answer file may still run.
- `STOP NOW`, also when a reason to wait is there: no marker; log lines after the marker; for a marker that is not in the form `mark` prints, a `log.md` newer than the marker, because late lines cannot be told; or a file newer than the marker that nothing listed can have written. Not counted: the answer, `.exit` and output files that the marker names, `inbox.md`, `HALT`, the marker files and the records in `stop/`. A doubt alone is never `STOP NOW`.
- `YES`: none of these. `DONE`: a success stop line is there.
- If the old lead writes or sends anything after the marker, do not wait, whatever `check` said.

May the next lead start? It only reads until the stop line is there. Start no lead when:

- it already runs;
- a `HALT` file is there;
- `brief` exits 2;
- the recovery brief says `stop and tell the main session`;
- there is no marker, until the harness was asked whether the old lead ended and the owner gave the word (with Agora: released the hand-over).

`brief` exits 1 with a recovery brief when there is no marker, or when the second answer of `check` (can the next lead work) lists a reason beyond the missing stop line of the marker; the first answer does not change that exit. Nothing else starts before what the recovery brief names is settled.

## Not verified

- The skill ran live once, on 2026-12-23, without Agora (see the top of this page). No run with Agora. What was tried call
  by call is under "Not verified" in `kit/skills/oversee.md`.
