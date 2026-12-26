<p align="center">
  <img src="docs/images/cover.svg" alt="kumite: a small kit for bounded agent-coding work. Plan, build, review, and a guard that warns before the context runs out." width="100%">
</p>

# <img src="docs/images/logo.svg" alt="kumite logo: three rising bars in teal, amber and red" width="40" height="40" align="absmiddle"> kumite

[![ci](https://github.com/alecuvalentin22/kumite/actions/workflows/ci.yml/badge.svg)](https://github.com/alecuvalentin22/kumite/actions/workflows/ci.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![version 0.1.13](https://img.shields.io/badge/version-0.1.13-informational.svg)

kumite is a small kit for bounded agent-coding work. It is for work where an agent changes files in a git repo and someone reviews or merges the result. A lead model plans, implementer models do the
work, a final reviewer checks it, and a researcher reads the public web for a documented fact. A context-fill guard warns early, before a session runs out of room.
Which model plays each role is a user setting. Everything is Python standard library only.

## What you need

The tests run in CI on ubuntu-24.04 with Python 3.9, 3.13 and 3.14. On macOS they are run by hand by the author. Windows is not supported and not tested. The test suite passes on Ubuntu 24.04 under WSL 2 (run by hand, Python 3.13 and 3.14); using the kit there is not tested.

The kit calls these tools: `python3`, a POSIX shell, `git`, `find`, `ps`, `shasum` and `uptime`. Three steps also read the machine: `sysctl` or `/proc/sys/fs/file-nr` for the open files (`conduct.md`), and `lsof` for the clean-up after a merge (`integrate.md`) and for the focus doctor (`tools/focus_doctor.py`).

## When to use it, and when not

Use it for work that comes in small units: each with a hard list of files, one check run before and after the change, and a review. The repo-pattern question (the reviewer asks how the repo already does the same thing) and the design choices that go to the owner serve maintenance and rewrites as well as new features.

Do not use it for work that changes no file in a git repo (design talk, a lookup, the setup of an account or a service), for work you want in your own checkout, or for a small change that is not risky, in a repo whose PRs already get CI and a person's review: that needs no lane. kumite steps aside there with one line; "kumite full" runs it anyway. A risky change to files (hard to undo, or one that touches security or data) still comes under kumite in such a repo, unless you want it in your own checkout.

One number on cost. A live run on 2026-12-23 (once, on one harness, without Agora) built two features of 13 and 24 lines of code, one lead each. Together they took 17.6 million tokens, most of them cache reads, the leads included: about 9.45 dollars at the list prices of that day. So a focus folder and a lead are not for work of that size. Use one quick lane.

kumite is not a merge bot: it stops before any push, apply or deploy, and the owner merges into any other branch. It is not a CI: nothing runs on its own except the guard hook. It is not a sandbox: a read-only role is enforced only where the tool allows it, and by instruction otherwise.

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
existing file is saved as `<name>.kumite-bak` before it is replaced. All files are looked at before the first write; if a later write or
backup then fails, the files before it stay written, and no changed file is lost. It looks for links
on the paths it is about to write, and stops before any write when it finds one, with `--force` too.

<p align="center">
  <img src="docs/images/install.svg" alt="install.py is a dry run by default and writes nothing. --apply writes the files and refuses to overwrite an existing file. --apply --force saves an old file with other text as a .kumite-bak copy and refuses when that would lose a changed file." width="100%">
</p>

## First run

1. Install as above. Nothing else needs configuring; the defaults are in `kit/models.default.json`.
2. In your project, run `/kumite:quick-lane` (Claude Code) and describe one bounded piece of work.
3. The lead briefs an implementer, one check runs, a reviewer answers `VERDICT: PASS` or `VERDICT: ISSUES`. Clean means the required checks and reviews passed on that commit with no known blocker or important finding open, not that none exists.
4. Copilot only: skills and hooks load only in a trusted folder (seen with `--plugin-dir` and with `.github/`; not checked for an installed plugin). Add the project to `trustedFolders` in
   `~/.copilot/config.json`, or pass `--trust-folder` for one session. The guard warns from the second tool call on.
5. To choose models or guard limits, see `docs/models.md` and `docs/context-guard.md`. The user file for the models
   reader is named by `KUMITE_MODELS_CONFIG`; the guard's is named by `KUMITE_USER_CONFIG`; they are different files.
6. The guard keeps its state per user, in `~/.local/state/kumite/guard` (see `docs/context-guard.md` for `KUMITE_STATE_DIR` and `XDG_STATE_HOME`). A project's `fillguard.json` stays in `<project>/.kumite/` and can only lower the warning limit; every other setting goes in the file that `KUMITE_USER_CONFIG` names (an absolute path), or in the environment: `FILLGUARD_OFF`, `FILLGUARD_WARN_TOKENS`, `FILLGUARD_BLOCK_TOKENS`. Add `.kumite/` to your project's `.gitignore`.
7. To remove an install, take the dry run of kit 0.1.13 or later (an older one marks nothing) and delete the paths that it lists without a mark. A marked one may be your own
   file: keep a copy of it elsewhere first, and only then restore a `.kumite-bak` over it (`docs/harnesses.md`, "Uninstall"). A plugin install: run
   `claude plugin uninstall kumite@kumite` (Claude Code) or `copilot plugin uninstall kumite` (Copilot).

## What a lead can do

Start with one line in your project:

```
use kumite: <task>
```

When the work fits, the lead picks the route, works in a new worktree on its own branch, has every change reviewed,
and stops before push, apply or deploy. When it does not fit, one line says that kumite steps aside. You can also start one skill by name, for example `/kumite:quick-lane` in Claude Code.

| Skill | When to use it | What you get |
|---|---|---|
| `kumite` | a task that changes files, done outside your own checkout | the route picked for you, a reviewed branch, one next step; a documented fact from outside the repo goes to the researcher, only with the owner's word and only where the harness holds it to its web tools |
| `quick-lane` | one small change with one check | an implementer in its own worktree, the check run before and after, a reviewer's verdict |
| `split` | more work than one short brief can hold | units that each merge alone, in a unit table |
| `conduct` | two or more units that do not depend on each other | ready units run in parallel, under a cap and a load limit; each implementer's and runner's report is checked against its branch |
| `integrate` | reviewed units to merge together | a separate merger merges them in order, runs the full check on the result and on the base; the result gets its own review; after the merge it removes only what each unit made, and only after checks |
| `spar` | a risky change, with two model families available | two reviewers answer each other's numbered findings; `merge: yes` or `merge: no` |
| `handover` | a session fills up, or work spans sessions | a handover note; for long work also a focus folder with charter, units, log, next step and the kit version |
| `correct` | a repeated mistake that a script or test can detect | a check proven on the real past case |
| `arbiter` | a spar ended `merge: no` with a blocker or important finding open | one fresh agent sorts each open finding: fix, new unit, owner question or wrong; each kind has its next step |
| `budget` | a lead runs agents for a feature with a focus folder | a cost record for each agent run with the real model and tokens read from the run, a room check before each start, a cost table at each checkpoint |
| `oversee` | two or more features run by different leads at once, with a running Agora or without one | one main session that follows each lead, through Agora or, without it, from `next.md`, `HALT` and `HANDED-BACK`: a portfolio, caps and a load rule, decision requests through Agora, rulings, and a replacement for a lead that ended; `tools/oversee_check.py` counts the caps |
| `walkthrough` | you want to read a change step by step | a tour that claims every hunk, checked against the real diff by `tools/walkthrough.py`, as a document or stop by stop in the terminal; it approves nothing (`docs/walkthrough.md`) |

These are written skills that the lead follows. No command enforces or checks them. Tools do these parts:
`tools/oversee_check.py` counts the caps for `oversee`, `tools/walkthrough.py` checks and shows the tour of `walkthrough`, `tools/cost_table.py` computes the cost table,
`tools/run_usage.py` prints the real model and the tokens of one agent run (a `codex exec --json` file names no model, so it prints `not_shown`), `tools/run_limited.py` starts a command with a time
limit and ends its whole process group, `tools/focus_check.py` checks the form of the intent lines, `tools/kit_version_check.py`
warns about an older kit, `tools/lead_handover.py` prints the marker and the brief of a hand-back and says whether the old lead may be
stopped, `tools/focus_doctor.py` lists what is broken in a focus folder, `tools/gate_inputs.py` compares the declared inputs of a gate with the real ones before it starts
(`docs/gate-inputs.md`), `tools/run_ends.py` lists registered runs that ended and whose answer nobody noted as read (`docs/run-ends.md`), `tools/research_check.py` looks for the quotes of a research answer on their source pages, and
`tools/save_answer.py` saves an agent's final message word for word. Each skill file ends with its main limits; `docs/not-verified.md` says what ran live and what nobody checks.

Three more tools are run by hand; no skill calls them: `tools/repo_word.py` says whether your recorded word allows a push or a pull request for one repository, and prints the command
(`docs/repo-word.md`); `tools/describe.py` writes a pull-request description from an evidence file and checks a body against it; `tools/evidence_table.py` builds the tables of an evidence page.
None of them pushes or posts anything. kumite still ends at a local branch, and you open the pull request.

<p align="center">
  <img src="docs/images/route.svg" alt="use kumite: task. The lead reads the task and the repo's rules and first decides whether the work fits. If it does not, one line says that kumite steps aside. If it fits, the lead picks the route without asking, and makes a new worktree. One small change with one check: quick lane, which is brief, the check on the unchanged base, implementer, the same check on the change, reviewer. Several parts: charter in a focus folder, split, conduct runs units in parallel, integrate merges, checks the result and the base, and the integration commit is reviewed. Long work: a focus folder that holds the routes. Risky change, when two model families are available: adds spar to the review. Every change is reviewed, units merge into the lead's branch, and the lead stops before push, apply or deploy." width="100%">
</p>

<p align="center">
  <img src="docs/images/spar.svg" alt="Spar: two reviewers from different model families review one pinned commit. Round 1 is blind. If both answers are valid passes, finished, with no carried finding open, it stops with merge: yes. An invalid or partial answer is run again, then the early-stop check is made again. Otherwise the lead numbers each blocker and important finding P1, P2 and so on. In round 2 each side gets its own numbers and the other side's numbers as data, and answers each with keep, withdraw, agree or dispute with a quote. At most 2 rounds and 6 sessions. The result is merge: yes only if, in the last round, both gave valid passes, finished, answered every number open at the start of that round, and no blocker or important finding is open; otherwise merge: no; with a blocker or important finding open the lead takes the arbiter route, unless it asks the owner for an accepted residual, and a fix outside that route needs a new spar, which the lead starts while a blocker or important finding is open and can be fixed. An owner decision never makes merge: yes." width="100%">
</p>

<p align="center">
  <img src="docs/images/focus-folder.svg" alt="The focus folder .kumite/focus/feature/; under kumite it is in the lead's worktree and never committed. charter.md: goal, completion and exit conditions, hard constraints, limits, files in scope and one Kit: line with the kit version; only the main session edits it. units.md: the unit table. log.md: append-only, one entry per step with the commit sha and each verdict and model. next.md: only the next step and the hashes it was written against. A new session reads the charter, then the log, checks next.md and the log line count and sha256 kept outside the folder, in its brief or the main session's own record, compares its kit with the Kit: line, and then compares the repository with the last log entry; changed old log lines mean stop. Since 0.1.8 the folder also holds gates.md and intents/; inbox.md, stop/ and HANDED-BACK are used at a hand-back." width="100%">
</p>

## Rounds, repeated findings and accepted residuals

While a real blocker or important finding is open and can be fixed, the lead adds a round, a confirm or a chain review with one log line and no question to the owner. First, when three complete readings bring the open findings no lower, or three in a row fault one module's design, whoever the charter names, if its words cover this choice, else the owner, chooses: go on, smaller or later (`docs/review-rounds.md`). A nit never adds one. In the review rounds a piece is blocked only for no progress, a finding that cannot be fixed inside the brief, a check that fails for a reason outside the unit, or for a review that nobody gave; `conduct.md` and `oversee.md` block for their own reasons (a second agent failure, a stall sign, an orphaned or stopped unit). At a token, dollar or time cap of the charter the unit stops with its findings open and the owner is asked. One spar has at most 2 rounds and 6 sessions.

- A class of finding that comes back a second time gets a design question for the owner, not another case fix. The first time, the fix brief sweeps the whole change for the class.
- A blocker or important finding is an accepted residual only on the owner's recorded word (who, when, which findings, which sha), and only when the check passes and the review or spar is finished. The verdict stays `ISSUES`, the finding open, the merge the owner's.
- Each blocker or important finding names its reach: `observed`, `reachable` or `synthetic`, and ends with the class of rule it breaks.
- A review that leaves undone a check that the brief or the kit asked for is unfinished and never a pass. Any other `could not check` line is a note.
- For each behaviour a change adds, the implementer makes one plausible wrong version alone in a scratch copy and shows a new test failing on it. A behaviour that no test catches is listed. A text-only unit is exempt.
- Every command-line side of a spar starts through `tools/run_limited.py`, with a limit of 60 minutes. A side that the limit ended has no result.

## Several leads at once

The `oversee` skill (`docs/oversee.md`) lets one main session follow one lead for each feature. The Agora section below says what it uses.

<p align="center">
  <img src="docs/images/oversee.svg" alt="Oversee: the main session, a message service and the leads, one per feature, as a sequence of seven steps. The main session opens one hand-over per feature. A lead starts a session, accepts the hand-over and posts progress with a cost line at each checkpoint. The main session reads the progress and updates its portfolio. A lead posts a decision request with options and a recommendation. Rulings, stops and restarts are posted only by the main session, and the lead replies applied. A lead ends with a pause or done. Before it starts a lead the main session runs tools/oversee_check.py." width="100%">
</p>

## Intent line and hand-back

Two rules for a lead that works across sessions.

The intent line (`conduct.md`): before each action that can change something, the lead writes one `- Intent:` line in
`log.md`. It names the unit, the command, where it runs, every file it will write and what ends it. After the action it
writes the Result and lists as `undeclared` any changed file that the Intent, an Intent open after its stamp, and the closed list do not name. Since 0.1.9, `python3 tools/focus_check.py <focus folder>` checks these lines in six checks, K1 to
K6 (form, pairing, new files, agent records, hand-back and, since 0.1.13, merge evidence: a passing review or the owner's
word in the log for each merge Intent of `log.md`). K6 does not check that the owner's word names every open finding, and
does not see a merge that failed with a conflict and that a later `git commit` lands. The tool reads the folder and changes
nothing. Exit 0 is a pass, 1 is one or more failures, one line each, and 2 is a usage error or a read failure, a missing `log.md` too. `conduct.md` says when an
agent's record may be missing. The tool proves form, not truth: `new files:` is the lead's or
the agent's own statement, and that a line was written before its action cannot be seen in files.

<p align="center">
  <img src="docs/images/intent-line.svg" alt="The intent line in four steps: write the Intent line in log.md, with a copy in next.md and an empty stamp file; check that the folder's git head and path are the expected ones; run the action; write the Result and name as undeclared any file changed since the stamp that the Intent, an Intent open after its stamp and the closed list do not name. An example Intent line and Result line follow. Since 0.1.9 tools/focus_check.py checks the form of the intent lines." width="100%">
</p>

<p align="center">
  <img src="docs/images/focus-check.svg" alt="focus_check.py takes a focus folder and changes nothing. It reads log.md, next.md, the intents folder and the HANDED-BACK markers, and looks whether charter.md is there; without it next.md is not compared. K1, form: every Intent has a unit and four parts, and a git merge is in one accepted form. K2, pairing: each intent reference names an earlier Intent, with one running entry and one closing Result at most. K3, new files: every closing Result has new files, and undeclared fails until a later entry says Handled. K4, records: a writing agent's Intent lists its record, which has well formed I and R lines; conduct.md says when it may be missing. K5, hand-back: the last line of each HANDED-BACK marker, except one from before the first Intent, closes the Intent that wrote it; while one of these is still named HANDED-BACK, an open Intent needs an - Id: entry. K6, merge evidence, has no box: each merge Intent of log.md has a passing review or the owner's word in an earlier entry; a single merge whose Result says that it failed needs none, and under kit 0.1.12 or older a miss is only noted. Exit 0 is a pass, exit 1 is one or more failures, exit 2 is a usage error or a read failure, a missing log.md too. Other open Intents are printed and do not fail. K3 and K4 prove form, not truth." width="100%">
</p>

The hand-back stop (`handover.md`) has four calls. The old lead runs
`python3 tools/lead_handover.py mark --focus <focus folder> --kit <kit version> [--agent <id>=<answer file> ...] [--agent <id>=no-file ...] [--process <pid>=<output file> ...] [--undeclared <path> ...]`;
it names every agent and process still running and every undeclared path, since the marker shows only what it is given. `mark` prints the text of the `HANDED-BACK` marker, which the lead writes. The main
session runs `check`, `brief` and `stopline`; the next lead runs `check` too. `check` writes nothing, answers two questions with
reasons: may the old lead be stopped (`WAIT`, `STOP NOW`, `NO STOP`, `YES`, `DONE`), and can the next lead work (`YES`, `NO`)?
`brief` prints the next lead's brief. `stopline` writes `stop/<n>.before` and the stop line in `inbox.md`.

The main session reads both answers and then follows `kit/skills/oversee.md`, "Start or replace a lead"; an answer alone permits nothing.
A doubt alone gives `WAIT`, never `STOP NOW`. Stopping a lead also stops its agents, which is why `WAIT` exists.
The next lead starts no new work before the second answer is `YES`; what it does before that is in `kit/skills/handover.md`, "Hand-back".
The tool judges no result and stops, starts and messages nothing. `--help` has the exit codes.

<p align="center">
  <img src="docs/images/lead-handover.svg" alt="lead_handover.py in four calls. The old lead runs mark, which prints the text of the HANDED-BACK marker; the lead writes it. The main session runs check, brief and stopline; the next lead runs check too. check writes nothing, answers two questions and prints its reasons: may the old lead be stopped (WAIT, STOP NOW, NO STOP, YES, DONE), and can the next lead work (YES, NO)? brief prints the next lead's brief. stopline writes stop/&lt;n&gt;.before and the stop line in inbox.md. The main session reads both answers and then follows kit/skills/oversee.md, &quot;Start or replace a lead&quot;; an answer alone permits nothing. A doubt alone gives WAIT, never STOP NOW. Stopping a lead also stops its agents, which is why WAIT exists. The next lead starts no new work before the second answer is YES; what it does before that is in kit/skills/handover.md, &quot;Hand-back&quot;. The tool judges no result and stops, starts and messages nothing. --help has the exit codes." width="100%">
</p>

<p align="center">
  <img src="docs/images/hand-back.svg" alt="Hand-back: who runs which call of lead_handover.py, in four boxes. The old lead runs mark, which prints the text of the HANDED-BACK marker; the lead writes it. The main session runs check, brief and stopline; the next lead runs check too. check writes nothing, answers two questions and prints its reasons: may the old lead be stopped (WAIT, STOP NOW, NO STOP, YES, DONE), and can the next lead work (YES, NO)? brief prints the next lead's brief. stopline writes stop/&lt;n&gt;.before and the stop line in inbox.md. The main session reads both answers and then follows kit/skills/oversee.md, &quot;Start or replace a lead&quot;; an answer alone permits nothing. A doubt alone gives WAIT, never STOP NOW. Stopping a lead also stops its agents, which is why WAIT exists. The next lead starts no new work before the second answer is YES; what it does before that is in kit/skills/handover.md, &quot;Hand-back&quot;. The tool judges no result and stops, starts and messages nothing. --help has the exit codes." width="100%">
</p>

A new lead runs `python3 <kit>/tools/focus_doctor.py <focus folder> --harness <name>` at its start (`kit/skills/handover.md`, "Each new generation", step 4), with `--kit-root <kit>` as for `kit_version_check.py` ("Kit version" below). `<kit>` is the folder that holds `tools/` and `kit/`. A person can run it by hand too,
for example after a lead died or before a lead is replaced. It prints one line for each
broken state, with the evidence and the next step. It writes nothing, repairs nothing, and starts, stops and messages nothing. `--help` and `docs/parts.md` say what it looks for.

<p align="center">
  <img src="docs/images/focus-doctor.svg" alt="focus_doctor.py: what is broken in a focus folder. A new lead runs it at its start (kit/skills/handover.md, &quot;Each new generation&quot;, step 4), with --kit-root unless the kit was loaded from the Claude Code plugin folder. A person can run it by hand too. It reads the focus folder (log.md, next.md, charter.md, units.md, inbox.md, briefs, cost and the HANDED-BACK markers) and asks git, ps and lsof. It prints one line for each state, with the evidence, the next step and a key. A line with nothing in front is a broken state. noted is a state that a later log entry marks as handled. warning is only listed. Exit 0: nothing broken; noted and warning lines may be there. Exit 1: a broken state. Exit 2: a usage error, or something could not be read (one unreadable: line each) or printed. It writes nothing, repairs nothing, and starts, stops and messages nothing. --help has the 16 rows." width="100%">
</p>

## Kit version

A lead writes one `Kit:` line: the version of the kit it loaded, read from `version` in that kit's `plugin.json`.
A lead works the value out again before each new unit, because the kit can be updated while the session runs. The line goes in
the charter, in the first log entry of each lead generation, in each brief and in each `HANDED-BACK` marker.

The first body line of every composed skill and agent is `Loaded kit: <version>`. `python3 tools/build_harness.py` reads the version from `version` in `.claude-plugin/plugin.json`; a manifest it cannot read, or one with no version of the form `<n>.<n>.<n>` (a suffix such as `-rc.1` may follow), stops the build (exit 2) and nothing is written. From these lines a lead can see that the kit was updated in place under a running session. An installed folder alone does not show that the loaded kit is current. The exact comparison is in `kit/skills/quick-lane.md`, "Roles", and `harnesses/<name>/kit-location.md`. The line says which kit a text was composed from; nothing proves that an agent obeys it.

| Case | What the lead writes | What it does |
|---|---|---|
| `current`: a known kit other than a copy passes all comparisons that apply | `Kit: <version>` | goes on; if the charter names another version, logs `Kit changed` and asks the main session to change the charter |
| `stale`: a loaded version or folder fails a comparison that applies | `Kit: <loaded> (installed <new>)` | the lead starts no new chain and the user restarts |
| `copy`: an `install.py` copy in the project | `Kit: copy (checkout <version>)` | never called stale; the registry is not read |
| `unknown`: the folder or the version cannot be found or read | `Kit: unknown (<reason>)` | never a guess; asks the user where the kit is; a new lead generation stops |

A lead that goes on then runs `python3 <kit>/tools/kit_version_check.py --harness <name> --focus <focus folder>`, and adds
`--kit-root <kit>` unless the kit was loaded from the Claude Code plugin folder. The tool warns, with exit 1, when a `Kit:` value in
the focus folder is older, newer, unknown or malformed, when the charter or a brief has none, when a line names an older kit
path, or when the tool itself belongs to a kit older than the installed one. It prints a `Kit kept:` line as a note, which clears no warning. Exit 2 is a usage error or a read failure.

<p align="center">
  <img src="docs/images/kit-version.svg" alt="Kit version: the lead reads the version in the manifest of the kit it loaded. Current: a known kit other than a copy passes all comparisons that apply; the lead writes Kit with the version and goes on, or logs Kit changed and asks the main session to change the charter. Stale: a loaded version or folder fails a comparison that applies: the lead starts no new chain and the user restarts; it writes the loaded and the installed version. Copy: an install.py copy; the registry is not read; it is never stale. Unknown: the folder or version cannot be read; it writes the reason, never a guess, and a new lead generation stops. A lead that goes on then runs kit_version_check.py, with --kit-root unless the kit was loaded from the Claude Code plugin folder. It warns, with exit 1, about a Kit value that is older, newer, unknown, malformed or missing, about an older kit path and about a tool that belongs to a kit older than the installed one; a Kit kept line is a note and clears no warning. Each composed skill and agent starts with a Loaded kit line, read by the build from the manifest; a manifest that cannot be read stops the build. The exact comparison is in kit/skills/quick-lane.md, &quot;Roles&quot;, and harnesses/&lt;name&gt;/kit-location.md. An installed folder alone does not show that the loaded kit is current." width="100%">
</p>

## Agora

The `oversee` skill uses Agora, part of Data Olympus (https://github.com/knaisoma/data-olympus), as it ships, for its
inbox, decisions, approvals and hand-overs. Kumite builds none of these. It is pinned to data-olympus 0.13.0rc14, a
release candidate. One trial on that version tried each call the skill uses, one by one. `oversee` ran live once, on
2026-12-23, without Agora; it has not run with Agora. Use page: `docs/oversee.md`.

## How the guard works

The guard reads one number, the tokens the session holds. Below `warn_tokens` it does nothing. At `warn_tokens` it adds a
short warning line. A project's `fillguard.json` can only lower that limit. Only if you set `block_tokens` does it refuse a prompt, and only on `UserPromptSubmit`. Details:
`docs/context-guard.md`.

<p align="center">
  <img src="docs/images/how-it-works.svg" alt="A line rises as a session's context fills. Below warn_tokens nothing happens. At warn_tokens, 100,000 by default, a warning line is added. At block_tokens, which is opt-in, the prompt is refused, on UserPromptSubmit only." width="100%">
</p>

## How the reviewer works

The reviewer is read-only. It asks four questions (inputs, callers, behaviour, the repo's own pattern), may drop a finding only with a quoted line
that proves it wrong, and ends with `VERDICT: PASS` or `VERDICT: ISSUES`. Question 4 is always answered, and a departure from the repo's own pattern is at least an `important` finding unless the brief cites the owner's decision. For a change that is applied or deployed, it also asks which paths apply it to the same target (local, CI jobs, schedules); a brief that names no CI or deploy file, and gives no search that shows there are none, is an `important` finding, so name them in the brief. In a text for people, a claim stated as fact with no source, or that something is absent with no searched place named, is `important` too. Its final message is the report, and the lead saves it. Details: `kit/agents/reviewer.md`.

<p align="center">
  <img src="docs/images/reviewer.svg" alt="The read-only reviewer asks four questions: inputs, callers, behaviour and the repo's own pattern. It drops a finding only with a quoted line. Findings are labelled blocker, important or nit, and the answer ends with VERDICT: PASS or VERDICT: ISSUES." width="100%">
</p>

## How the researcher works

The researcher answers one question from the public web, with `WebFetch` and `WebSearch` only. It has no file or shell tool, and it judges and changes nothing. A lead starts it only when the brief holds the question, the version in use and the owner's recorded word for public web reads, and only where the harness holds it to its web tools (Claude Code does; where that is not shown, as on Copilot, nothing starts and the answer is `not verified: read-only unavailable`); without that word it reads nothing and answers `not verified`. Each claim has a URL, the version or date on the page, an exact quote, and `fetched` or `snippet`; a `snippet` is only a lead. The lead saves the answer to a file and runs `python3 tools/research_check.py --answer <file>`. For a `fetched` claim the tool looks for the quote and the version on the source page, over https. It prints `pass`, `not verified`, `not checked` or `lead only` for each claim, and `pass`, `not verified` or `not checked` for each question; `--help` and `CHANGELOG.md` say when. A `pass` shows that the quote is on the page and that the version is in the page text or in the URL path, or that the claim says `undated`; it does not show that the quote supports the claim: the lead reads that. A claim goes into a brief only on a `pass`. The default model for the role is `sonnet`; see `docs/models.md`.

## Documentation

Start at `docs/parts.md`: it lists every part and the page that explains it. Other pages: `docs/quick-lane.md`,
`docs/oversee.md`, `docs/walkthrough.md`, `docs/models.md`, `docs/context-guard.md`, `docs/harnesses.md`, `docs/repo-word.md`,
`docs/review-rounds.md`, `docs/gate-inputs.md`, `docs/run-ends.md`, `docs/not-verified.md`.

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
- No live run of the skill texts as 0.1.11 changed them, or of its four new tools, is recorded; `docs/not-verified.md`, "New in 0.1.11", has the list. The runs named below used earlier texts.
- The two settings that 0.1.12 adds to each command-line reviewer, spar side and arbiter were measured with a stub in place of the model; no tool checks that a lead sets them. `docs/not-verified.md`, "spar", has the versions and the limits.
- No live run of the skill texts as 0.1.13 changed them is recorded; `docs/not-verified.md`, "New in 0.1.13", has the list.
- The lead skills hold by instruction only. `kumite` ran live once, with one unit. `split`, `spar` and `handover` ran
  live once on a scratch clone, before later fixes. The live run of 2026-12-23 (next item) used the texts of `oversee`, `handover`,
  `conduct`, `quick-lane` and `budget`: implementers, reviews, a fix pass, merges into the lead's branch and cost files. It did not exercise a spar,
  the arbiter, `integrate`, `correct`, the researcher route, an accepted residual, the apply paths or a hand-back with agents running.
  The one earlier live run of `spar`, on the scratch clone above, came before later fixes. No live run is recorded for the arbiter, `integrate`, `correct`, the researcher route, an accepted residual, the apply paths or a hand-back with agents running. `arbiter` was used by hand in one trial; the written text has not run.
- `oversee` ran live once, on 2026-12-23, on one harness and without Agora: two small features, one lead each, a planned
  hand-back with nothing running, carried through by the brief that `tools/lead_handover.py` printed, and a lead killed while a child and a
  process ran, detected (`STOP NOW`, `NO`, a recovery brief) and its feature recovered from the folder. It has not run with Agora. A trial on
  data-olympus 0.13.0rc14 tried each Agora call it uses, one by one. Whether `install.py` installs `tools/` is not checked.
- Not run live: `WAIT`, and a hand-back with agents or processes still running (resume, `no-file`, late files). `lead_handover.py` checks forms,
  hashes, the task states it is told and pids; it does not check that an entry or an answer is true, and `ps -p` cannot tell a pid that
  another process took.
- `walkthrough` ran live once, on 2026-12-26, with an earlier text: one tour of one commit, on one harness. The check does not show that a story is true. Speech was not tried by ear.
- The researcher route has not run live. `research_check.py` proves that a fetched quote is on the page and that its version is in the page text or the URL path (or the claim says `undated`), not that the quote supports the claim.
- `run_limited.py` was not used in the live run of 2026-12-23; `run_usage.py` was run on its transcripts afterwards. Neither has run in a live release.
- `focus_check.py` and `kit_version_check.py` have not run in a live release. `focus_check.py` reads files only: it cannot
  see that an Intent was written before its action or that a path in `new files:` is true, and it accepts one stated form of
  `git merge` (it does not see an alias, a script, `eval`, `git pull`, or `git` written with quotes or held in a variable).
  `kit_version_check.py` prints a `Kit kept:` line as a note that clears no warning, and does not read `units.md`. The `-cnewer` file compare was tested
  on BSD `find` and `bfs`, not on Linux `find`.
  A stop of a lead's task was seen once to stop its running agents.

## Licence

MIT. See `LICENSE`.
