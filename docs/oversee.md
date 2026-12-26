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
6. The main session keeps its own focus folder, `.kumite/focus/main/`, beside `.kumite/portfolio.md`, so name no feature
   `main`. Tell it when you change a limit: it writes your word into every charter that the limit touches, and a load
   limit into `load:` of the portfolio too.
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
| Live alert to the owner | the events stream with `needs_me=true`, and the owner's `agora_inbox` |

Agora never blocks or waits, so a lead reads its inbox and threads itself. It allows 300 writes an hour for one
participant and 32 sessions for one participant. It has no retention or erasure tool: post unit names, states, shas,
paths and the present step, never file content or secrets.

## The portfolio check

`python3 <kit>/tools/oversee_check.py --portfolio .kumite/portfolio.md` (`<kit>` is the kit root, see `kit/skills/budget.md`) checks the rows, the caps and the count.
Add `--start <feature> --offered-at <value>` before a lead starts; `--load <n>` sets the load average and
`--agora down` refuses every start. Exit 0 is ok, 1 a bad row, 2 a file that cannot be read or a usage error, 3 a refused start, also
when the charter has an `Agora:` line and the `hand-over` cell is `none`: make the hand-over first. It
reads files only and never writes the portfolio. For a feature whose charter has no `Agora:` line, pass `--offered-at none`; the state to write is then `starting (try <n>, offered_at none)`. Do not pass `none` for a feature that uses Agora. The template is `examples/portfolio.md`.

## The progress note and the cost line

The short cost line of each `progress` note comes from `python3 <kit>/tools/cost_table.py --short --focus <focus>`. Its
form is `tokens=<v>; unknown <n>, pending <m>; usd=<v>; unknown <n>, pending <m>`, under 120 characters. A long value
prints `>999999999999999` (tokens) or `>999999999999.99` (dollars), a long count `999+`. With no cost record it prints
nothing on stdout, and the note has no cost line. The lead renews `next.md` before it posts the note.

`python3 <kit>/tools/agora_call.py note --focus <focus>` prints the whole note: the active units, the present step, and
the cost line if there are cost records. It sends nothing. It compares the last entry number, the line count and the
sha256 in `next.md` with `log.md`, not the Intent: a printed note does not show that the Intent is current. It refuses an
Intent with a 64-digit hash of its own (a pinned spec) or with one more count such as `8 lines`. The Intent stays as
it is, and the note is the cost line alone. It sees a second fact only in the fixed forms that `--help` lists:
`eight lines` passes.

`python3 <kit>/tools/agora_call.py --url <base> --charter <charter> <operation> --json-file <path>` sends one call.
Only `http` on `127.0.0.1` or `[::1]` works, with or without `--charter`: the tool refuses `https`, `localhost` and
every other address, also one with your mark. A given charter must name that base on its one `Agora:` line. The token
comes from the environment variable `AGORA_TOKEN`. The tool has the calls that the skill uses; `agora_decide`,
`agora_inbox` and the events stream are not among them. It never tries twice: after exit 3 a write may have arrived, so
read the state in Agora first. `--help` has the operations and the exit codes.

## Waiting for runs

A notice that a run ended can get lost. So the main session and the leads wait for registered runs with
`python3 <kit>/tools/run_ends.py --focus <focus> --wait <minutes>`, at most 60 minutes for one wait. It lists each
registered run that ended and that nobody has acknowledged. At the limit report what it printed: an end can
come at the last look, and `nothing ended, <n> running` is printed only when there was none. A reached limit is no alarm,
and nothing is stopped or restarted for it. The tool sees only runs with a `- Run:` line and their exit files: waits for
an agent's report, a verdict or the harness's state stay as in `split.md` and `handover.md`. The two lines that it reads
are in `docs/run-ends.md`.

## A new kit while leads run

An update does not reach a main session that runs: it is stale and starts no new chain. Restart it once no lead runs.
Until then it reads the new texts from disk and logs `Kit changed: <old> -> <new> (read from disk)`. Each lead keeps
its own kit rule (`kit/skills/handover.md`, "Each new generation").

## Known problems in Agora

- A scope without `component:` in front, the bare `<project>/<feature>`, is refused.
- A REST call with an unknown argument name is refused, but the answer does not say which name.
- The `commit` of a checkpoint must be 7 to 40 lower-case hex characters; other text is refused.
- Before an upgrade from an older version, stop the server and back up the database and its audit log together. The
  older version refuses the upgraded database.

## Replacing a lead after a hand-back

`tools/lead_handover.py` does the reading for the main session; its `check` gives two answers, and `--help` has the calls and exit codes. The main session reads both answers and then follows `kit/skills/oversee.md`, "Start or replace a lead"; an answer alone permits nothing.
Before a start the main session adds `; next: dispatching` to the `lead` cell of the portfolio, and then the id of that lead. After the success line, or the answer `DONE`, the cell names only the next lead. Read it before you message a lead.
The next lead starts no new work before the second answer is `YES`; what it does before that is in `kit/skills/handover.md`, "Hand-back".

## Not verified

- Not run live, and checked by no tool: the main session's own folder, the message to a running agent after a hand-over,
  the rule for a new kit, and whether the `lead` cell names the right lead. `oversee_check.py` sees only whether the
  `lead` and `hand-over` cells of a row are empty, and only if its charter has an `Agora:` line; it accepts `none`,
  but not in the `hand-over` cell at `--start`.
- `agora_call.py`: its tests use a stub server on loopback, not Agora.
- The skill ran live once, on 2026-12-23, without Agora (see the top of this page). No run with Agora. What was tried call
  by call is in `docs/not-verified.md`, part `oversee`.
