# Reference

The details behind the front page (`README.md`): what the kit needs, the installer, each skill and tool, the rules for
rounds, the files of a long piece of work, the kit version, Agora, the guard, the reviewer and the researcher. Paths in
the text start at the top folder of the repository. What was not run is in `docs/not-verified.md`.

## What you need

kumite needs Python 3.13 or later; older versions are not tested. The tests run in CI on ubuntu-24.04 with Python 3.13 and 3.14. On macOS they are run by hand by the author. Windows is not supported and not tested. The test suite passes on Ubuntu 24.04 under WSL 2 (run by hand, Python 3.13 and 3.14); using the kit there is not tested.

The kit calls these tools: `python3`, a POSIX shell, `git`, `find`, `ps`, `shasum` and `uptime`. Three steps also read the machine: `sysctl` or `/proc/sys/fs/file-nr` for the open files (`conduct.md`), and `lsof` for the clean-up after a merge (`integrate.md`) and for the focus doctor (`tools/focus_doctor.py`).

## What one live run cost

One number on cost. A live run on 2026-12-23 (once, on one harness, without Agora) built two features of 13 and 24 lines of code, one lead each. Together they took 17.6 million tokens, most of them cache reads, the leads included: about 9.45 dollars at the list prices of that day. So a focus folder and a lead are not for work of that size. Two small changes get one quick lane; a single one steps aside (`docs/small-jobs.md`).

## Install with install.py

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
  <img src="images/install.svg" alt="install.py is a dry run by default and writes nothing. --apply writes the files and refuses to overwrite an existing file. --apply --force saves an old file with other text as a .kumite-bak copy and refuses when that would lose a changed file." width="100%">
</p>

## Settings after the first run

- To choose models or guard limits, see `docs/models.md` and `docs/context-guard.md`. The user file for the models
  reader is named by `KUMITE_MODELS_CONFIG`; the guard's is named by `KUMITE_USER_CONFIG`; they are different files.
- The guard keeps its state per user, in `~/.local/state/kumite/guard` (see `docs/context-guard.md` for `KUMITE_STATE_DIR` and `XDG_STATE_HOME`). A project's `fillguard.json` stays in `<project>/.kumite/` and can only lower the warning limit; every other setting goes in the file that `KUMITE_USER_CONFIG` names (an absolute path), or in the environment: `FILLGUARD_OFF`, `FILLGUARD_WARN_TOKENS`, `FILLGUARD_BLOCK_TOKENS`. Add `.kumite/` to your project's `.gitignore`.

## What a lead can do

Start with one line in your project:

```
use kumite: <task>
```

When the work fits, the lead picks the route, works in a new worktree on its own branch, has every change reviewed,
and stops before push, apply or deploy. When it does not fit, one line says that kumite steps aside; any change then happens in your own checkout. You can also start one skill by name, for example `/kumite:quick-lane` in Claude Code.

| Skill | When to use it | What you get |
|---|---|---|
| `kumite` | a task that changes files, done outside your own checkout unless kumite steps aside | the route picked for you, a reviewed branch when the work fits, one next step; a documented fact from outside the repo goes to the researcher, only with the owner's word and only where the harness holds it to its web tools |
| `quick-lane` | one small change with one check | an implementer in its own worktree, the check run before and after, a reviewer's verdict |
| `split` | more work than one short brief can hold | units that each merge alone, in a unit table |
| `conduct` | two or more units that do not depend on each other | ready units run in parallel, under a cap and a load limit; each implementer's and runner's report is checked against its branch |
| `integrate` | reviewed units to merge together | a separate merger merges them in order, runs the full check on the result and on the base; the result gets its own review; after the merge it removes only what each unit made, and only after checks |
| `spar` | a risky change, with two model families available | two reviewers answer each other's numbered findings; `merge: yes` or `merge: no` |
| `handover` | a session fills up, or work spans sessions | a handover note; for long work also a focus folder with charter, units, log, next step and the kit version |
| `move` | you want a pause, a new chat, or the installed newer kumite in this chat | a start file, written after a reading by hand and by no tool, and one line to type in the new chat; in Claude Code a reload in place of a restart (`docs/move.md`) |
| `correct` | a repeated mistake that a script or test can detect | a check proven on the real past case |
| `arbiter` | a spar ended `merge: no` with a blocker or important finding open | one fresh agent sorts each open finding: fix, new unit, owner question or wrong; each kind has its next step |
| `budget` | a lead runs agents for a feature with a focus folder | a cost record for each agent run with the real model and tokens read from the run, a room check before each start, a cost table at each checkpoint |
| `oversee` | two or more features run by different leads at once, with a running Agora or without one | one main session that follows each lead, through Agora or, without it, from `next.md`, `HALT` and `HANDED-BACK`: a portfolio, caps and a load rule, decision requests through Agora, rulings, and a replacement for a lead that ended; `tools/oversee_check.py` counts the caps |
| `walkthrough` | you want to read a change step by step | a tour that claims every hunk, checked against the real diff by `tools/walkthrough.py`, as a document or stop by stop in the terminal; it approves nothing (`docs/walkthrough.md`) |

These are written skills that the lead follows. No command enforces or checks them. Tools do these parts:
`tools/oversee_check.py` counts the caps for `oversee`, `tools/walkthrough.py` checks and shows the tour of `walkthrough`, `tools/cost_table.py` computes the cost table,
`tools/waits.py` lists each wait in `next.md` that has no deadline, one that cannot be read, or one that has passed,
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
  <img src="images/route.svg" alt="use kumite: task. The lead reads the task and the repo's rules and first decides whether the work fits. If it does not, one line says that kumite steps aside. If it fits, the lead picks the route without asking, and makes a new worktree. One small change with one check: quick lane, which is brief, the check on the unchanged base, implementer, the same check on the change, reviewer. Several parts: charter in a focus folder, split, conduct runs units in parallel, integrate merges, checks the result and the base, and the integration commit is reviewed. Long work: a focus folder that holds the routes. Risky change, when two model families are available: adds spar to the review. On every route each change is reviewed, units merge into the lead's branch, and the lead stops before push, apply or deploy." width="100%">
</p>

<p align="center">
  <img src="images/spar.svg" alt="Spar: two reviewers from different model families review one pinned commit. Round 1 is blind. If both answers are valid passes, finished, with no carried finding open, it stops with merge: yes. An invalid or partial answer is run again, then the early-stop check is made again. Otherwise the lead numbers each blocker and important finding P1, P2 and so on. In round 2 each side gets its own numbers and the other side's numbers as data, and answers each with keep, withdraw, agree or dispute with a quote. At most 2 rounds and 6 sessions. The result is merge: yes only if, in the last round, both gave valid passes, finished, answered every number open at the start of that round, and no blocker or important finding is open; otherwise merge: no; with a blocker or important finding open the lead takes the arbiter route, unless it asks the owner for an accepted residual, and a fix outside that route needs a new spar, which the lead starts while a blocker or important finding is open and can be fixed. An owner decision never makes merge: yes." width="100%">
</p>

<p align="center">
  <img src="images/focus-folder.svg" alt="The focus folder .kumite/focus/feature/; under kumite it is in the lead's worktree and never committed. charter.md: goal, completion and exit conditions, hard constraints, limits, files in scope and one Kit: line with the kit version; only the main session edits it. units.md: the unit table. log.md: append-only, one entry per step with the commit sha and each verdict and model. next.md: only the next step and the hashes it was written against. A new session reads the charter, then the log, checks next.md and the log line count and sha256 kept outside the folder, in its brief or the main session's own record, compares its kit with the Kit: line, and then compares the repository with the last log entry; changed old log lines mean stop. Since 0.1.8 the folder also holds gates.md and intents/; inbox.md, stop/ and HANDED-BACK are used at a hand-back." width="100%">
</p>

## Rounds, repeated findings and accepted residuals

While a real blocker or important finding is open and can be fixed, the lead adds a round, a confirm or a chain review with one log line and no question to the owner. First, when three complete readings bring the open findings no lower, or three in a row fault one module's design, whoever the charter names, if its words cover this choice, else the owner, chooses: go on, smaller or later (`docs/review-rounds.md`). A nit never adds one. In the review rounds a piece is blocked only for no progress, a finding that cannot be fixed inside the brief, a check that fails for a reason outside the unit, or for a review that nobody gave; `conduct.md` and `oversee.md` block for their own reasons (a second agent failure, a stall sign, an orphaned or stopped unit). At a token, dollar or time cap of the charter the unit stops with its findings open and the owner is asked. One spar has at most 2 rounds and 6 sessions.

- A class of finding that comes back a second time gets a design question for the owner, not another case fix. The first time, the fix brief sweeps the whole change for the class. Both reviewers (one, with one model family) read a new design before tests or texts are built on it; that reading gives no verdict.
- A blocker or important finding is an accepted residual only on the owner's recorded word (who, when, which findings, which sha), and only when the check passes and the review or spar is finished. The verdict stays `ISSUES`, the finding open, the merge the owner's.
- Each blocker or important finding names its reach: `observed`, `reachable` or `synthetic`, and ends with the class of rule it breaks.
- A review that leaves undone a check that the brief or the kit asked for is unfinished and never a pass. Any other `could not check` line is a note.
- For each behaviour a change adds, the implementer makes one plausible wrong version alone in a scratch copy and shows a new test failing on it. A behaviour that no test catches is listed. A text-only unit is exempt.
- Every command-line side of a spar starts through `tools/run_limited.py`, with a limit of 60 minutes. A side that the limit ended has no result.

## Several leads at once

The `oversee` skill (`docs/oversee.md`) lets one main session follow one lead for each feature. The Agora section below says what it uses.

<p align="center">
  <img src="images/oversee.svg" alt="Oversee: the main session, a message service and the leads, one per feature, as a sequence of seven steps. The main session opens one hand-over per feature. A lead starts a session, accepts the hand-over and posts progress with a cost line at each checkpoint. The main session reads the progress and updates its portfolio. A lead posts a decision request with options and a recommendation. Rulings, stops and restarts are posted only by the main session, and the lead replies applied. A lead ends with a pause or done. Before it starts a lead the main session runs tools/oversee_check.py." width="100%">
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
  <img src="images/intent-line.svg" alt="The intent line in four steps: write the Intent line in log.md, with a copy in next.md and an empty stamp file; check that the folder's git head and path are the expected ones; run the action; write the Result and name as undeclared any file changed since the stamp that the Intent, an Intent open after its stamp and the closed list do not name. An example Intent line and Result line follow. Since 0.1.9 tools/focus_check.py checks the form of the intent lines." width="100%">
</p>

<p align="center">
  <img src="images/focus-check.svg" alt="focus_check.py takes a focus folder and changes nothing. It reads log.md, next.md, the intents folder and the HANDED-BACK markers, and looks whether charter.md is there; without it next.md is not compared. K1, form: every Intent has a unit and four parts, and a git merge is in one accepted form. K2, pairing: each intent reference names an earlier Intent, with one running entry and one closing Result at most. K3, new files: every closing Result has new files, and undeclared fails until a later entry says Handled. K4, records: a writing agent's Intent lists its record, which has well formed I and R lines; conduct.md says when it may be missing. K5, hand-back: the last line of each HANDED-BACK marker, except one from before the first Intent, closes the Intent that wrote it; while one of these is still named HANDED-BACK, an open Intent needs an - Id: entry. K6, merge evidence, has no box: each merge Intent of log.md has a passing review or the owner's word in an earlier entry; a single merge whose Result says that it failed needs none, and under kit 0.1.12 or older a miss is only noted. Exit 0 is a pass, exit 1 is one or more failures, exit 2 is a usage error or a read failure, a missing log.md too. Other open Intents are printed and do not fail. K3 and K4 prove form, not truth." width="100%">
</p>

The hand-back stop (`handover.md`) has four calls. The old lead runs
`python3 tools/lead_handover.py mark --focus <focus folder> --kit <kit version> [--agent <id>=<answer file> ...] [--agent <id>=no-file ...] [--process <pid>=<output file> ...] [--undeclared <path> ...]`;
it names every agent and process still running and every undeclared path. `mark` prints the text of the `HANDED-BACK` marker, which the lead writes. The main
session runs `check`, `brief` and `stopline`; the next lead runs `check` too. `check` writes nothing, answers two questions with
reasons: may the old lead be stopped (`WAIT`, `STOP NOW`, `NO STOP`, `YES`, `DONE`), and can the next lead work (`YES`, `NO`)?
`brief` prints the next lead's brief. `stopline` writes `stop/<n>.before` and the stop line in `inbox.md`.

The main session reads both answers and then follows `kit/skills/oversee.md`, "Start or replace a lead"; an answer alone permits nothing.
What `left to do` names in `docs/hand-back.md` comes first and gates the stop line.
A doubt alone gives `WAIT`, never `STOP NOW`. Stopping a lead also stops its agents, hence `WAIT`.
The next lead starts no new work before the second answer is `YES`; what it does before that is in `kit/skills/handover.md`, "Hand-back".
The tool judges no result and stops, starts and messages nothing. `--help` has the exit codes.

<p align="center">
  <img src="images/lead-handover.svg" alt="lead_handover.py in four calls. The old lead runs mark, which prints the text of the HANDED-BACK marker; the lead writes it. The main session runs check, brief and stopline; the next lead runs check too. check writes nothing, answers two questions and prints its reasons: may the old lead be stopped (WAIT, STOP NOW, NO STOP, YES, DONE), and can the next lead work (YES, NO)? brief prints the next lead's brief. stopline writes stop/&lt;n&gt;.before and the stop line in inbox.md. The main session reads both answers and then follows kit/skills/oversee.md, &quot;Start or replace a lead&quot;; an answer alone permits nothing. A doubt alone gives WAIT, never STOP NOW. Stopping a lead also stops its agents, which is why WAIT exists. The next lead starts no new work before the second answer is YES; what it does before that is in kit/skills/handover.md, &quot;Hand-back&quot;. The tool judges no result and stops, starts and messages nothing. --help has the exit codes." width="100%">
</p>

<p align="center">
  <img src="images/hand-back.svg" alt="Hand-back: who runs which call of lead_handover.py, in four boxes. The old lead runs mark, which prints the text of the HANDED-BACK marker; the lead writes it. The main session runs check, brief and stopline; the next lead runs check too. check writes nothing, answers two questions and prints its reasons: may the old lead be stopped (WAIT, STOP NOW, NO STOP, YES, DONE), and can the next lead work (YES, NO)? brief prints the next lead's brief. stopline writes stop/&lt;n&gt;.before and the stop line in inbox.md. The main session reads both answers and then follows kit/skills/oversee.md, &quot;Start or replace a lead&quot;; an answer alone permits nothing. A doubt alone gives WAIT, never STOP NOW. Stopping a lead also stops its agents, which is why WAIT exists. The next lead starts no new work before the second answer is YES; what it does before that is in kit/skills/handover.md, &quot;Hand-back&quot;. The tool judges no result and stops, starts and messages nothing. --help has the exit codes." width="100%">
</p>

A new lead runs `python3 <kit>/tools/focus_doctor.py <focus folder> --harness <name>` at its start (`kit/skills/handover.md`, "Each new generation", step 4), with `--kit-root <kit>` as for `kit_version_check.py` ("Kit version" below). `<kit>` is the folder that holds `tools/` and `kit/`. A person can run it by hand too,
for example after a lead died or before a lead is replaced. It prints one line for each
broken state, or one `grouped` line for several, with the evidence and the next step. Lines of rows 1, 2, 8 and 15 on older markers with the same words are one line, `grouped`: for one agent without a result in markers 7, 8 and 9 it ends with `wk-a1: 7 8 9`. Lines with another word stay apart, for example another exit code (`exit 130`, `exit 139`) or line count. Lines of row 4 (with their file names) and `unreadable:` lines are never grouped, so markers alike in all but a late file have a line of row 4 each. `--old-markers` prints each line on its own. It writes nothing, repairs nothing, and starts, stops and messages nothing. `--help` and `docs/parts.md` say what it looks for.

<p align="center">
  <img src="images/focus-doctor.svg" alt="focus_doctor.py: what is broken in a focus folder. A new lead runs it at its start (kit/skills/handover.md, &quot;Each new generation&quot;, step 4), with --kit-root unless the kit was loaded from the Claude Code plugin folder. A person can run it by hand too. It reads the focus folder (log.md, next.md, charter.md, units.md, inbox.md, briefs, cost and the HANDED-BACK markers) and asks git, ps and lsof. It prints one line for each state, or one grouped line for several, with the evidence, the next step and a key. Lines of rows 1, 2, 8 and 15 on older markers with the same words are one line, `grouped`: for one agent without a result in markers 7, 8 and 9 it ends with `wk-a1: 7 8 9`. Lines with another word stay apart, for example another exit code (`exit 130`, `exit 139`) or line count. Lines of row 4 (with their file names) and `unreadable:` lines are never grouped, so markers alike in all but a late file have a line of row 4 each. `--old-markers` prints each line on its own. A line that begins with row or grouped row is broken. noted is a state that a later log entry marks as handled. warning is only listed. Exit 0: nothing broken; noted and warning lines may be there. Exit 1: a broken state. Exit 2: a usage error, or something could not be read (one unreadable: line each) or printed. It writes nothing, repairs nothing, and starts, stops and messages nothing. --help has the 16 rows." width="100%">
</p>

## Kit version

A lead writes one `Kit:` line: the version of the kit it loaded, read from `version` in that kit's `plugin.json`.
A lead works the value out again before each new unit, because the kit can be updated while the session runs. The line goes in
the charter, in the first log entry of each lead generation that settles nothing, in each brief and in each `HANDED-BACK` marker.

The first body line of every composed skill and agent is `Loaded kit: <version>`. `python3 tools/build_harness.py` reads the version from `version` in `.claude-plugin/plugin.json`; a manifest it cannot read, or one with no version of the form `<n>.<n>.<n>` (a suffix such as `-rc.1` may follow), stops the build (exit 2) and nothing is written. From these lines a lead can see that the kit was updated in place under a running session. An installed folder alone does not show that the loaded kit is current. The exact comparison is in `kit/skills/quick-lane.md`, "Roles", and `harnesses/<name>/kit-location.md`. The line says which kit a text was composed from; nothing proves that an agent obeys it.

| Case | What the lead writes | What it does |
|---|---|---|
| `current`: a known kit other than a copy passes all comparisons that apply | `Kit: <version>` | goes on; if the charter names another version, logs `Kit changed` and asks the main session to change the charter |
| `stale`: a loaded version or folder fails a comparison that applies | `Kit: <loaded> (installed <new>)` | the lead starts no new chain and the user restarts |
| `copy`: an `install.py` copy in the project | `Kit: copy (checkout <version>)` | never called stale; the registry is not read |
| `unknown`: the folder or the version cannot be found or read | `Kit: unknown (<reason>)` | never a guess; asks the user where the kit is; a new lead generation stops |

For a stale kit in Claude Code there is another way than the restart: `/reload-plugins`, then `use kumite`, only while no agent runs and
no chain is open on the old version (`docs/move.md`). Copilot and Codex have no reload: there the user restarts.

A lead that goes on then runs `python3 <kit>/tools/kit_version_check.py --harness <name> --focus <focus folder>`, and adds
`--kit-root <kit>` unless the kit was loaded from the Claude Code plugin folder. The tool warns, with exit 1, when a `Kit:` value in
the focus folder is older, newer, unknown or malformed, when the charter or a brief has none, when a line names an older kit
path, or when the tool itself belongs to a kit older than the installed one. It prints a `Kit kept:` line as a note, which clears no warning. Exit 2 is a usage error or a read failure.

<p align="center">
  <img src="images/kit-version.svg" alt="Kit version: the lead reads the version in the manifest of the kit it loaded. Current: a known kit other than a copy passes all comparisons that apply; the lead writes Kit with the version and goes on, or logs Kit changed and asks the main session to change the charter. Stale: a loaded version or folder fails a comparison that applies: the lead starts no new chain and the user restarts; it writes the loaded and the installed version. Copy: an install.py copy; the registry is not read; it is never stale. Unknown: the folder or version cannot be read; it writes the reason, never a guess, and a new lead generation stops. A lead that goes on then runs kit_version_check.py, with --kit-root unless the kit was loaded from the Claude Code plugin folder. It warns, with exit 1, about a Kit value that is older, newer, unknown, malformed or missing, about an older kit path and about a tool that belongs to a kit older than the installed one; a Kit kept line is a note and clears no warning. Each composed skill and agent starts with a Loaded kit line, read by the build from the manifest; a manifest that cannot be read stops the build. The exact comparison is in kit/skills/quick-lane.md, &quot;Roles&quot;, and harnesses/&lt;name&gt;/kit-location.md. An installed folder alone does not show that the loaded kit is current." width="100%">
</p>

## Agora

The `oversee` skill can use Agora, part of Data Olympus (https://github.com/knaisoma/data-olympus), as it ships, for its
inbox, decisions, approvals and hand-overs. Kumite builds none of these. It is pinned to data-olympus 0.13.0rc14, a
release candidate. One trial on that version tried each call the skill used then, one by one; calls added since: `docs/oversee.md`. `oversee` ran live once on
2026-12-23, without Agora. Since 2026-12-24 one project has been run with it through Agora: hand-overs, accepts,
progress notes and releases, sent by a small command-line client and not through the MCP tools. Decision requests and
rulings went mostly outside Agora. No record of a run is published. Use page: `docs/oversee.md`.

## How the guard works

The guard reads one number, the tokens the session holds. Below `warn_tokens` it does nothing. At `warn_tokens` it adds a
short warning line. A project's `fillguard.json` can only lower that limit. Only if you set `block_tokens` does it refuse a prompt, and only on `UserPromptSubmit`. Details:
`docs/context-guard.md`.

<p align="center">
  <img src="images/how-it-works.svg" alt="A line rises as a session's context fills. Below warn_tokens nothing happens. At warn_tokens, 100,000 by default, a warning line is added. At block_tokens, which is opt-in, the prompt is refused, on UserPromptSubmit only." width="100%">
</p>

## How the reviewer works

The reviewer is read-only. It asks four questions (inputs, callers, behaviour, the repo's own pattern), may drop a finding only with a quoted line
that proves it wrong, and ends with `VERDICT: PASS` or `VERDICT: ISSUES`. Question 4 is always answered, and a departure from the repo's own pattern is at least an `important` finding unless the brief cites the owner's decision. For a change that is applied or deployed, it also asks which paths apply it to the same target (local, CI jobs, schedules); a brief that names no CI or deploy file, and gives no search that shows there are none, is an `important` finding, so name them in the brief. The reviewer also gets the request: an unlisted departure or uncovered requirement is `important` (`docs/review-rounds.md`, part 5). In a text for people, a claim stated as fact with no source, or that something is absent with no searched place named, is `important` too. Its final message is the report, and the lead saves it. Details: `kit/agents/reviewer.md`.

<p align="center">
  <img src="images/reviewer.svg" alt="The read-only reviewer asks four questions: inputs, callers, behaviour and the repo's own pattern. It drops a finding only with a quoted line. Findings are labelled blocker, important or nit, and the answer ends with VERDICT: PASS or VERDICT: ISSUES." width="100%">
</p>

## How the researcher works

The researcher answers one question from the public web, with `WebFetch` and `WebSearch` only. It has no file or shell tool, and it judges and changes nothing. A lead starts it only when the brief holds the question, the version in use and the owner's recorded word for public web reads, and only where the harness holds it to its web tools (Claude Code does; where that is not shown, as on Copilot, nothing starts and the answer is `not verified: read-only unavailable`); without that word it reads nothing and answers `not verified`. Each claim has a URL, the version or date on the page, an exact quote, and `fetched` or `snippet`; a `snippet` is only a lead. The lead saves the answer to a file and runs `python3 tools/research_check.py --answer <file>`. For a `fetched` claim the tool looks for the quote and the version on the source page, over https. It prints `pass`, `not verified`, `not checked` or `lead only` for each claim, and `pass`, `not verified` or `not checked` for each question; `--help` and `CHANGELOG.md` say when. A `pass` shows that the quote is on the page and that the version is in the page text or in the URL path, or that the claim says `undated`; it does not show that the quote supports the claim: the lead reads that. A claim goes into a brief only on a `pass`. The default model for the role is `sonnet`; see `docs/models.md`.
