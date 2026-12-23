# Oversee

`kit/skills/oversee.md` lets one main session run several features at once, one lead each. The inbox, decisions,
approvals and hand-overs come from Agora, part of Data Olympus (https://github.com/knaisoma/data-olympus), used as it
ships. Kumite builds none of them. This page is for the person who sets it up.

Pinned to data-olympus 0.13.0rc12, a release candidate. One trial on that version tried `agora_post`, `agora_inbox`,
`agora_decide`, `agora_threads` without a state filter, `agora_session_start` and `agora_handover_respond` with
`accept`, `progress` and `done`. The other calls below were read from the source and not tried. The skill ran live once,
on 2026-12-23, on one harness and without Agora; it has not run with Agora.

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

- A read-only observer needs an open project (`KB_AGORA_PROJECT_VISIBILITY=open`) until issue
  knaisoma/data-olympus#617 is fixed. On a restricted project it cannot accept the invitation, because accepting needs
  write rights (bug 01).
- A REST call with a bad argument does not say which field is wrong (bug 02). Test payloads against the MCP tool
  schema.
- `agora_session_start` accepts any text for `tool`, but only `claude-code`, `codex`, `opencode`, `gemini` and `other`
  work (bug 03).

## Replacing a lead after a hand-back

`tools/lead_handover.py` does the reading for the main session (`kit/skills/handover.md`, "Hand-back"). `check` says whether the old lead may be stopped and whether the next lead can work; `stopline` records the stop in `inbox.md`; `brief` prints the next lead's brief, or a recovery brief. The order of the steps is in `kit/skills/oversee.md`, "Start or replace a lead". The tool stops, starts and messages nothing.

## Not verified

- The skill ran live once, on 2026-12-23, without Agora (see the top of this page). No run with Agora. The behaviours listed under
  "Not verified" in `kit/skills/oversee.md` were read from the Agora source and not tried.
- The bug numbers are the notes of one trial, not issue numbers, except #617.
