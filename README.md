<p align="center">
  <img src="docs/images/cover.svg" alt="kumite: a small kit for bounded agent-coding work. Plan, build, review, and a guard that warns before the context runs out." width="100%">
</p>

# <img src="docs/images/logo.svg" alt="kumite logo: three rising bars in teal, amber and red" width="40" height="40" align="absmiddle"> kumite

[![ci](https://github.com/alecuvalentin22/kumite/actions/workflows/ci.yml/badge.svg)](https://github.com/alecuvalentin22/kumite/actions/workflows/ci.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![version 0.1.9](https://img.shields.io/badge/version-0.1.9-informational.svg)

kumite is a small kit for bounded agent-coding work. A lead model plans, implementer models do the
work, a final reviewer checks it, and a researcher reads the public web for a documented fact. A context-fill guard warns early, before a session runs out of room.
Which model plays each role is a user setting. Everything is Python standard library only.

## Install

Claude Code:

```
claude plugin marketplace add alecuvalentin22/kumite && claude plugin install kumite@kumite
```

Copilot CLI (plugin; installs the skills, the agents and the guard hook):

```
copilot plugin install alecuvalentin22/kumite
```

Copilot loaded a plugin's skills and hooks only in a trusted folder (seen with `--plugin-dir`; not checked for an installed plugin). See First run, step 4.

Copilot CLI, per project, from a kit checkout:

```
python3 install.py --harness copilot
```

This is a dry run; add `--apply` to write. Run it from a kit checkout and set `--target <your project>`; the
install does not copy `kumite_models/`, so the models command also runs from the kit checkout. With `--force` an
existing file is saved as `<name>.kumite-bak` before it is replaced.

<p align="center">
  <img src="docs/images/install.svg" alt="install.py is a dry run by default and writes nothing. --apply writes the files and refuses to overwrite an existing file. --apply --force saves the old file as a .kumite-bak copy and refuses when that would lose a changed file." width="100%">
</p>

## First run

1. Install as above. Nothing else needs configuring; the defaults are in `kit/models.default.json`.
2. In your project, run `/kumite:quick-lane` (Claude Code) and describe one bounded piece of work.
3. The lead briefs an implementer, one check runs, a reviewer answers `VERDICT: PASS` or `VERDICT: ISSUES`.
4. Copilot only: skills and hooks load only in a trusted folder (seen with `--plugin-dir` and with `.github/`; not checked for an installed plugin). Add the project to `trustedFolders` in
   `~/.copilot/config.json`, or pass `--trust-folder` for one session. The guard warns from the second tool call on.
5. To choose models or guard limits, see `docs/models.md` and `docs/context-guard.md`. The user file for the models
   reader is named by `KUMITE_MODELS_CONFIG`; the guard's is named by `KUMITE_USER_CONFIG`; they are different files.
6. The guard keeps its state per user, in `~/.local/state/kumite/guard` (see `docs/context-guard.md` for `KUMITE_STATE_DIR` and `XDG_STATE_HOME`). Its config file `fillguard.json` stays in `<project>/.kumite/`; add `.kumite/` to your project's `.gitignore`.
7. To remove an install, delete the paths that `install.py` listed in its dry run (restore any `.kumite-bak`), or run
   `claude plugin uninstall kumite@kumite`.

## What a lead can do

Start with one line in your project:

```
use kumite: <task>
```

The lead picks the route, works in a new worktree on its own branch, has every change reviewed, and stops before
push, apply or deploy. You can also start one skill by name, for example `/kumite:quick-lane` in Claude Code.

| Skill | When to use it | What you get |
|---|---|---|
| `kumite` | a task that changes files, done outside your own checkout | the route picked for you, a reviewed branch, one next step |
| `quick-lane` | one small change with one check | an implementer in its own worktree, the check run before and after, a reviewer's verdict |
| `split` | more work than one short brief can hold | units that each merge alone, in a unit table |
| `conduct` | two or more units that do not depend on each other | ready units run in parallel, under a cap and a load limit; each implementer's and runner's report is checked against its branch |
| `integrate` | reviewed units to merge together | a separate merger merges them in order, runs the full check on the result and on the base; the result gets its own review |
| `spar` | a risky change, with two model families available | two reviewers answer each other's numbered findings; `merge: yes` or `merge: no` |
| `handover` | a session fills up, or work spans sessions | a handover note; for long work also a focus folder with charter, units, log, next step and the kit version |
| `correct` | a repeated mistake that a script or test can detect | a check proven on the real past case |
| `arbiter` | a spar ended `merge: no` with a blocker or important finding open | one fresh agent sorts each open finding: fix, new unit, owner question or wrong; each kind has its next step |
| `budget` | a lead runs agents for a feature with a focus folder | a cost record for each agent run, a room check before each start, a cost table at each checkpoint |
| `oversee` | two or more features run by different leads at once, with a running Agora or without one | one main session that follows each lead, through Agora or, without it, from `next.md`, `HALT` and `HANDED-BACK`: a portfolio, caps and a load rule, decision requests through Agora, rulings, and a replacement for a lead that ended; `tools/oversee_check.py` counts the caps |

These are written skills that the lead follows. No command enforces or checks them, except that `tools/oversee_check.py`
counts the caps for `oversee`, `tools/cost_table.py` computes the cost table, `tools/focus_check.py` checks the form of
the intent lines and `tools/kit_version_check.py` warns about an older kit. Each skill file ends with what was and
was not tested live.

<p align="center">
  <img src="docs/images/route.svg" alt="use kumite: task. The lead reads the task and the repo's rules, picks the route without asking, and makes a new worktree. One small change with one check: quick lane, which is brief, the check on the unchanged base, implementer, the same check on the change, reviewer. Several parts: charter in a focus folder, split, conduct runs units in parallel, integrate merges, checks the result and the base, and the integration commit is reviewed. Long work: a focus folder that holds the routes. Risky change, when two model families are available: adds spar to the review. Every change is reviewed, units merge into the lead's branch, and the lead stops before push, apply or deploy." width="100%">
</p>

<p align="center">
  <img src="docs/images/spar.svg" alt="Spar: two reviewers from different model families review one pinned commit. Round 1 is blind. If both answers are valid passes with nothing unchecked and no carried finding open, it stops with merge: yes. An invalid or partial answer is run again, then the early-stop check is made again. Otherwise the lead numbers each blocker and important finding P1, P2 and so on. In round 2 each side gets its own numbers and the other side's numbers as data, and answers each with keep, withdraw, agree or dispute with a quote. At most 2 rounds and 6 sessions. The result is merge: yes only if, in the last round, both gave valid passes, named nothing unchecked, answered every number open at the start of that round, and no blocker or important finding is open; otherwise merge: no; with a blocker or important finding open the lead takes the arbiter route, and a fix outside that route needs a new spar, which the lead starts while a blocker or important finding is open and can be fixed. An owner decision never makes merge: yes." width="100%">
</p>

<p align="center">
  <img src="docs/images/focus-folder.svg" alt="The focus folder .kumite/focus/feature/; under kumite it is in the lead's worktree and never committed. charter.md: goal, completion and exit conditions, hard constraints, limits, files in scope and one Kit: line with the kit version; only the main session edits it. units.md: the unit table. log.md: append-only, one entry per step with the commit sha and each verdict and model. next.md: only the next step and the hashes it was written against. A new session reads the charter, then the log, checks next.md and the log line count and sha256 kept outside the folder, in its brief or the main session's own record, compares its kit with the Kit: line, and then compares the repository with the last log entry; changed old log lines mean stop. Since 0.1.8 the folder also holds gates.md and intents/; inbox.md, stop/ and HANDED-BACK are used at a hand-back." width="100%">
</p>

## Several leads at once

The `oversee` skill (`docs/oversee.md`) lets one main session follow one lead for each feature. The Agora section below says what it uses.

<p align="center">
  <img src="docs/images/oversee.svg" alt="Oversee: the main session, a message service and the leads, one per feature, as a sequence of seven steps. The main session opens one hand-over per feature. A lead starts a session, accepts the hand-over and posts progress with a cost line at each checkpoint. The main session reads the progress and updates its portfolio. A lead posts a decision request with options and a recommendation. Rulings, stops and restarts are posted only by the main session, and the lead replies applied. A lead ends with a pause or done. Before it starts a lead the main session runs tools/oversee_check.py." width="100%">
</p>

## Intent line and hand-back

Two rules for a lead that works across sessions.

The intent line (`conduct.md`): before each action that can change something, the lead writes one `- Intent:` line in
`log.md`. It names the unit, the command, where it runs, every file it will write and what ends it. After the action it
writes the Result and lists as `undeclared` any changed file that the Intent, an Intent open after its stamp, and the closed list do not name. Since 0.1.9, `python3 tools/focus_check.py <focus folder>` checks the form of these lines in five checks, K1 to
K5 (form, pairing, new files, agent records, hand-back). It reads the folder and changes nothing. Exit 0 is a pass, 1 is one
or more failures, one line each, and 2 is a usage error or a read failure, a missing `log.md` too. `conduct.md` says when an
agent's record may be missing. The tool proves form, not truth: `new files:` is the lead's or
the agent's own statement, and that a line was written before its action cannot be seen in files.

<p align="center">
  <img src="docs/images/intent-line.svg" alt="The intent line in four steps: write the Intent line in log.md, with a copy in next.md and an empty stamp file; check that the folder's git head and path are the expected ones; run the action; write the Result and name as undeclared any file changed since the stamp that the Intent, an Intent open after its stamp and the closed list do not name. An example Intent line and Result line follow. Since 0.1.9 tools/focus_check.py checks the form of the intent lines." width="100%">
</p>

<p align="center">
  <img src="docs/images/focus-check.svg" alt="focus_check.py takes a focus folder and changes nothing. It reads log.md, next.md, the intents folder and the HANDED-BACK markers, and looks whether charter.md is there; without it next.md is not compared. K1, form: every Intent has a unit and four parts, and a git merge is in one accepted form. K2, pairing: each intent reference names an earlier Intent, with one running entry and one closing Result at most. K3, new files: every closing Result has new files, and undeclared fails until a later entry says Handled. K4, records: a writing agent's Intent lists its record, which has well formed I and R lines; conduct.md says when it may be missing. K5, hand-back: the last line of each HANDED-BACK marker, except one from before the first Intent, closes the Intent that wrote it; while one of these is still named HANDED-BACK, an open Intent needs an - Id: entry. Exit 0 is a pass, exit 1 is one or more failures, exit 2 is a usage error or a read failure, a missing log.md too. Other open Intents are printed and do not fail. K3 and K4 prove form, not truth." width="100%">
</p>

The hand-back stop (`handover.md`): a lead that hands back writes `HANDED-BACK`, which lists each agent still running
and the file it will answer in, and each background process (its pid, its command and the file it writes), and then stops. The main session stops the old lead's task only after every listed task
and process has ended, because stopping a lead's task also stops the agents it started. If the old lead writes or sends anything,
or a listed task's state cannot be read, it stops the old lead at once. The next lead reads the stop line in
`inbox.md`, resumes, by id, an agent the stop cut off before its final answer, and then scans the folder. A CLI wrapper
is never resumed: after the scan, one that ended with no result runs again under a fresh tag or run number.

<p align="center">
  <img src="docs/images/hand-back.svg" alt="Hand-back in four steps: the old lead writes next.md and the HANDED-BACK marker with each running agent and its answer file, and each background process, then stops writing; the main session starts the next lead and sends the old lead nothing; the main session waits until every listed task and process has ended, or not at all if the old lead writes or sends anything or a task's state cannot be read, then stops the old lead's task, reads ps -p for each listed process just before and after the stop, and writes a stop line in inbox.md; the next lead reads the marker and the latest stop line. After old lead stopped, the next lead resumes cut-off agents by id and scans the folder; a CLI wrapper is never resumed, and one that ended with no result runs again; then it goes on. With no line or after stop failed, it asks the main session and starts nothing." width="100%">
</p>

## Kit version

A lead writes one `Kit:` line: the version of the kit it loaded, read from `version` in that kit's `plugin.json` (the rules are
in `harnesses/<name>/kit-location.md`). A kit loaded from the Claude Code plugin folder is compared with
the plugin registry; no other load is. A lead works the value out again before each new unit, because the kit can be updated while the session runs. The line goes in
the charter, in the first log entry of each lead generation, in each brief and in each `HANDED-BACK` marker.

| Case | What the lead writes | What it does |
|---|---|---|
| current: the loaded folder is an installed one, or it is a load the rules do not compare and its version can be read (a `--plugin-dir` load, a Copilot plugin install) | `Kit: <version>` | goes on; if the charter names another version, logs `Kit changed` and asks the main session to change the charter |
| stale: the folder was compared and is not an installed one | `Kit: <loaded> (installed <new>)` | starts no new chain and tells the user to restart; an open chain that began on the loaded version may finish on it, with a `Kit kept:` line in the log |
| copy: an `install.py` copy in the project | `Kit: copy (checkout <version>)` | never called stale; the registry is not read |
| unknown: the folder or the version cannot be found or read | `Kit: unknown (<reason>)` | never a guess; asks the user where the kit is; a new lead generation stops |

A lead that goes on then runs `python3 <kit>/tools/kit_version_check.py --harness <name> --focus <focus folder>`, and adds
`--kit-root <kit>` unless the kit was loaded from the Claude Code plugin folder. The tool warns, with exit 1, when a `Kit:` value in
the focus folder is older, newer, unknown or malformed, when the charter or a brief has none, when a line names an older kit
path, or when the tool itself belongs to a kit older than the installed one. It prints a `Kit kept:` line as a note, which clears no warning. Exit 2 is a usage error or a read failure.

<p align="center">
  <img src="docs/images/kit-version.svg" alt="Kit version: the lead reads the version in the manifest of the kit it loaded. A load from the Claude Code plugin folder is compared with the plugin registry; no other load is. Current: the loaded folder is an installed one, or it is a load the rules do not compare and its version can be read; it writes Kit with the version and goes on, or logs Kit changed and asks the main session to change the charter. Stale: the folder was compared and is not an installed one; it writes the loaded and the installed version, starts no new chain and tells the user to restart; an open chain that began on the loaded version may finish on it, with a Kit kept line. Copy: an install.py copy; the registry is not read; it is never stale. Unknown: the folder or version cannot be read; it writes the reason, never a guess, and a new lead generation stops. A lead that goes on then runs kit_version_check.py, with --kit-root unless the kit was loaded from the Claude Code plugin folder. It warns, with exit 1, about a Kit value that is older, newer, unknown, malformed or missing, about an older kit path and about a tool that belongs to a kit older than the installed one; a Kit kept line is a note and clears no warning." width="100%">
</p>

## Agora

The `oversee` skill uses Agora, part of Data Olympus (https://github.com/knaisoma/data-olympus), as it ships, for its
inbox, decisions, approvals and hand-overs. Kumite builds none of these. It is pinned to data-olympus 0.13.0rc12, a
release candidate. One trial on that version tried posts, decisions, inbox reads, session start and a hand-over's
accept, progress and done. Release, heartbeat, session end, open-discussion lists and closing a discussion were read
from the source and not tried, and the skill itself has not run live. Use page: `docs/oversee.md`.

## How the guard works

The guard reads one number, the tokens the session holds. Below `warn_tokens` it does nothing. At `warn_tokens` it adds a
short warning line. Only if you set `block_tokens` does it refuse a prompt, and only on `UserPromptSubmit`. Details:
`docs/context-guard.md`.

<p align="center">
  <img src="docs/images/how-it-works.svg" alt="A line rises as a session's context fills. Below warn_tokens nothing happens. At warn_tokens, 100,000 by default, a warning line is added. At block_tokens, which is opt-in, the prompt is refused, on UserPromptSubmit only." width="100%">
</p>

## How the reviewer works

The reviewer is read-only. It asks four questions (inputs, callers, behaviour, the repo's own pattern), may drop a finding only with a quoted line
that proves it wrong, and ends with `VERDICT: PASS` or `VERDICT: ISSUES`. Details: `kit/agents/reviewer.md`.

<p align="center">
  <img src="docs/images/reviewer.svg" alt="The read-only reviewer asks four questions: inputs, callers, behaviour and the repo's own pattern. It drops a finding only with a quoted line. Findings are labelled blocker, important or nit, and the answer ends with VERDICT: PASS or VERDICT: ISSUES." width="100%">
</p>

## Documentation

Start at `docs/parts.md`: it lists every part and the page that explains it. Other pages: `docs/quick-lane.md`,
`docs/oversee.md`, `docs/models.md`, `docs/context-guard.md`, `docs/harnesses.md`.

## Report a bug

Open an issue on GitHub and pick a form:

- Bug report: something in the kit did not work as written.
- Skill feedback: a skill's text was unclear or gave a poor result.
- Feature request: something the kit should do.

For a bug, first run `python3 tools/report.py` (add `--skill <name>` for one skill). It drafts the report on your machine: the kit version, the Python version, the operating system and each harness version. It posts nothing, so paste the text into the form yourself.

Attach the steps that show the problem and a few lines of output. Read the draft first and take out secrets, tokens and private paths. A security problem does not go in a public issue; see `SECURITY.md`.

## Support

| Tool | Reader | Hook wiring | Can block | Level for v0.1 |
|---|---|---|---|---|
| Claude Code | yes | `harnesses/claude-code/hooks.json` | yes, on prompt events | supported once the plugin check passes |
| Copilot CLI | yes | `harnesses/copilot/hooks.json` | no | experimental |
| Codex | yes | `harnesses/codex/hooks.json` | yes, on prompt events, opt-in | experimental |

"experimental" means: the reader and the harness cases are tested on synthetic data, and the hook and agent surface was seen live only in prompt mode on Copilot CLI 1.0.116 (2026-12-15), not in an interactive session. For Codex it means more: the hook file was only checked against the installed Codex CLI's own schemas and its hook listing, and no Codex session ran with the hook.

kumite was written from scratch from the author's earlier private tooling.

## Credits

- `/correct`: adapted from the pstack `/correct` skill (MIT; source repository backnotprop/pstack). See `THIRD_PARTY_NOTICES.md`.
- Inspired by `claudex-loop` (ideas only).
- Inspired by `fable-foreman` (ideas only).
- Inspired by `poshan0126/cnp-review` (ideas only; no text used): the reviewer's first three questions and its dismissal rule.
- Inspired by `agent-cleanup` (MIT; ideas only, no code): the clean-up after a merge, with a scan, classes, one confirmation and a check again before each delete.

## Not verified

- Plugin hook registration on the installed Claude Code version.
- Copilot in an interactive session (checked live in prompt mode only).
- The GitHub install `copilot plugin install alecuvalentin22/kumite` and a session with an installed plugin were not run.
- A live Codex session with the hook: that Codex runs it after you trust it, and how the warning shows on screen.
- That the model aliases resolve for every user.
- The lead skills hold by instruction only. `kumite` ran live once, with one unit. `split`, `spar` and `handover` ran
  live once on a scratch clone, before later fixes. `conduct`, `integrate`, `correct`, `budget`, `oversee` and the revised
  `quick-lane` steps have not run live. `arbiter` was used by hand in one trial; the written text has not run.
- `oversee` was not run live. A trial on data-olympus 0.13.0rc12 tried posts, decisions, inbox reads, session start and a
  hand-over's accept, progress and done; the other Agora calls were read from its source. A dead lead was replaced from
  its folder once, without Agora. Whether `install.py` installs `tools/` is not checked.
- `focus_check.py` and `kit_version_check.py` have not run in a live release. `focus_check.py` reads files only: it cannot
  see that an Intent was written before its action or that a path in `new files:` is true, and it accepts one stated form of
  `git merge` (it does not see an alias, a script, `eval`, `git pull`, or `git` written with quotes or held in a variable).
  `kit_version_check.py` prints a `Kit kept:` line as a note that clears no warning, and does not read `units.md`. The `-cnewer` file compare was tested
  on BSD `find` and `bfs`, not on Linux `find`. The hand-back stop of the old lead, the wait before it and the resume of cut-off agents were not run
  live as one flow. A stop of a lead's task was seen once to stop its running agents.

## Licence

MIT. See `LICENSE`.
