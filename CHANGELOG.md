# Changelog

All notable changes are listed here, in the keep-a-changelog style.

## [Unreleased]

## [0.1.9] - 2026-12-23

- Kit version failsafe (`harnesses/claude-code/kit-location.md`, `harnesses/copilot/kit-location.md`, `handover.md`, `conduct.md`, `quick-lane.md`, `kumite.md`, `examples/`): a lead writes one `Kit:` value, the version of the kit it loaded, read from `version` in that kit's `plugin.json`. A kit loaded from the Claude Code plugin folder is compared with the plugin registry; no other load is. The cases: current (an installed folder, or a load the rules do not compare whose version can be read), stale (compared and not an installed one: no new chain, tell the user to restart; an open chain that began on the loaded version may finish on it, with a `Kit kept:` line in the log), `copy` (an `install.py` copy, never stale) or `unknown` (the reason is written, never a guess). The value is kept in `charter.md` (one `Kit:` line), in the first log entry of each lead generation, in each brief and in each `HANDED-BACK` marker; the `kumite` report names it. A lead that finds a different value logs `Kit changed: <old> -> <new>` and asks the main session to change the charter.
- `tools/kit_version_check.py --harness claude-code|codex|copilot --focus <focus folder>` (also `--kit-root`, `--brief`): read-only, standard library only. It warns, with exit 1, when a `Kit:` value in the focus folder or a brief is older, newer, unknown or malformed, when the charter or a brief has none, when a line names an older kit path, or when the tool itself belongs to a kit older than the installed one. It prints a `Kit kept:` line as a note, which clears no warning. Exit 2 is a usage error or a read failure. A lead that goes on runs it after the compare, and sends exit 1 or 2 to the main session.
- `<kit>` is defined once: the kit root, the folder that holds `tools/` beside `kit/` (for an `install.py` copy, the root of the kit checkout it was installed from), never the `kit/` folder. A test checks that every `.py` or `.sh` file a skill names directly in `tools/` exists.
- `tools/focus_check.py <focus folder>`: checks the form of the intent lines in five checks. K1 form (every lead Intent has a unit and four parts, none empty; a `git merge` run is in the one accepted form), K2 pairing (every `(intent n)` names an earlier Intent, at most one running entry and one closing Result for each, and, where `charter.md` exists, the `Intent:` line of `next.md` is the log's last Intent), K3 new files (every closing Result has `new files:`; `undeclared:` fails until a later entry says `Handled: intent <n>`), K4 records (a writing agent's Intent lists its record, and the record has well formed `I<k>` and `R<k>` lines; `conduct.md` says when a record may be missing, and a later `Handled: intent <n>` clears a problem in one), K5 hand-back (the last line of each `HANDED-BACK` marker, except one from before the first Intent, closes the Intent that wrote it; while one of these is still named `HANDED-BACK`, an open Intent needs an `- Id:` entry). Exit 0 is a pass, 1 is one or more failures (one line each), 2 is a usage error or a read failure, a missing `log.md` too. Other open Intents print as `open:` lines and do not fail. It changes nothing; standard library only.
- Hand-back and background processes (`handover.md`, `conduct.md`): `HANDED-BACK` also lists each OS process a lead left running in the background (`nohup` or `&`) or that a runner's `PARTIAL` report lists: its pid, its command and the file it writes, or `processes: none`. A lead about to hand back starts no long background step, and waits for each of its runners first. The main session stops the old lead's task only after every listed task has ended and `ps -p <pid>` shows no listed process, or at once if the old lead writes or sends anything or a listed task's state cannot be read, and reads `ps` again after the stop.
- A report cites its commit (`conduct.md`): before a lead reports a unit as merged or as not started it reads the target and the default branch now. Merged cites the full sha of the commit that holds the unit's work and the branch, checked with `git merge-base --is-ancestor`. Not started cites both tip shas and any start entry or agent id in `log.md`; a start entry (`- Result: running - start <unit> (intent <n>)` with `- Id: <id>`) means the unit is not unstarted, even with no commit.
- A runner's report that starts with `PARTIAL` is not its result (`conduct.md`): no `reports/` file is written, the unit stays `running`, and it keeps its slot until `ps -p <pid>` shows no process for each listed step.
- Checker rule (`kit/agents/reviewer.md`, `split.md`): for a change that is a checker, every error counts as unsafe, no call may hide an error (each such call is quoted), and the review sweeps the whole change for each call of that kind. A spec for a checker says the same.
- A temporary `HOME` is never exported in the shell that starts spar sides (`spar.md`, `split.md`): set it for one command (`HOME=<dir> <command>`) or in a subshell.
- Skill count: `docs/harnesses.md` said eight skills; it now says 11 and names them.
- Tests: key phrases of the new kit text are checked by computation (`tests/test_skill_text.py`, `tests/test_compose.py`, `tests/test_parts_sync.py`), with tests for `tools/focus_check.py` (`tests/test_focus_check.py`) and `tools/kit_version_check.py` (`tests/test_kit_version_check.py`). Both tools have a row in `docs/parts.md`.
- A kit update during a running session (`kumite.md` step 2, `kit-location.md` rule 1): the lead works the `Kit:` value out again before each new unit and says so when it is stale, and until the user restarts it treats the skills and the agents the session registered as the loaded version. Part of #2.
- README: two new diagrams, the kit version failsafe and `focus_check.py` (`docs/images/`); the intent line, hand-back and focus folder diagrams now say what 0.1.9 changed; a Kit version section.

### Known limits

- The walkthrough is not in 0.1.9. It moves to a later release.
- A session that loaded 0.1.8 or an older kit has no rule to work the `Kit:` value out again. No version stands in a skill header or in `kumite_models show`. Copilot and Codex have no registry to compare with. The rule holds by instruction and has not run live.
- The process list at a hand-back, the wait for those processes and the `ps -p` check were not run live. `ps -p` cannot tell a pid that another process took.
- Neither `tools/focus_check.py` nor `tools/kit_version_check.py` has run in a live release yet. Both were tested only by their unit tests and by hand.
- `focus_check.py` reads files, so it cannot see that an Intent was written before its action, that no action is missing, or that a path in `new files:` is the right one: K3 and K4 prove form, not truth. K1 accepts one stated form of `git merge` and fails the rest of a run it cannot analyse; it does not see an alias, a script, `eval`, `git pull`, `git.exe`, or `git` written with quotes or held in a variable. A text that mentions `git merge`, such as `git grep 'git merge'`, fails.
- `kit_version_check.py` prints a `Kit kept:` line as a note that clears no warning: while a chain stays on an older kit, exit 1 comes back at each run. It does not compare a `copy` value or report a newer kit path, and it cannot see that a written `Kit:` value is the kit the lead loaded. It does not read `units.md`, so the brief of a finished unit that names an older kit warns too. A focus folder made before 0.1.9 has no `Kit:` line and gives exit 1. Without `--kit-root`, only Claude Code reads the plugin registry; Codex and Copilot stop with `no installed plugin found`.

## [0.1.8] - 2026-12-23

- Oversee skill: `kit/skills/oversee.md` and `docs/oversee.md`. One main session follows several features, one lead each, through Agora (part of Data Olympus, used as it ships; kumite builds none of it). The main session keeps a portfolio file, the caps and the load rule, reads progress and decisions, posts rulings, and replaces a lead that ended. `tools/oversee_check.py` counts the caps. The skill is registered for both harnesses, listed in `install.py` and in the skill feedback form.
- Short cost line: `tools/cost_table.py --short` prints one line a lead posts to Agora at each checkpoint. A value too long for the line prints as `>999999999999999` (tokens) or `>999999999999.99` (dollars), and a count over 999 prints `999+`.
- Leak scan: `tools/leakscan.sh` skips three exact values, `127.0.0.1`, `0.0.0.0` and `999999999999`, decided per match, so other numbers on the same line still count.
- Lead rule 1, the intent line (`conduct.md`, `handover.md`, `quick-lane.md`, the agent briefs and `examples/focus/`): before each action that can change something the lead writes one `- Intent:` line in `log.md`, copies it to `next.md` and makes an empty stamp file; it reads the folder's git head and runs only at the expected path and sha; after the run it lists the files changed since the stamp, and any such file that the Intent, an Intent open after its stamp, and the closed list do not name goes in `undeclared:` in the Result line. 0.1.8 has no machine check of the intent line.
- Hand-back stop (`handover.md`, `conduct.md`): `HANDED-BACK` lists each running agent with its answer file or `no file`. After a hand-back the old lead's agents report by file only. The main session stops the old lead's task only after every task the marker lists has ended, with no time limit, or at once if the old lead writes or sends anything or a listed task's state cannot be read, and writes a stop line in `inbox.md`: `old lead stopped <n>:` or `stop failed <n>:`. The next lead reads the latest stop line, resumes by id an agent the stop cut off before its final answer, then scans (a CLI wrapper is never resumed; after the scan, one that ended with no result runs again under a fresh tag or run number), and with no line or a failed stop asks the main session and starts nothing. An unknown stop state counts as a failed stop.
- Shared skills carry the `oversee` clauses: restart reuses the worktree and branch, rulings, questions for the owner as one decision each, and the owner's mark for a remote endpoint (`conduct.md`, `handover.md`, `arbiter.md`, `split.md`, `quick-lane.md`, `kumite.md`).
- Two 0.1.7 nits: the stale sentence in `budget.md` that said the skill was not installed, and the skill lists that missed `arbiter` and `budget`.
- Tests: key phrases of the hand-back rule, the intent line and `oversee` are checked by computation (`tests/test_skill_text.py`, `tests/test_oversee_text.py`, `tests/test_oversee_shared.py`), with tests for `tools/oversee_check.py` and the new leak scan rule.
- README: diagrams for oversee, the intent line and the hand-back stop (`docs/images/`), and a changed focus folder diagram.

### Known limits

- The walkthrough is not in 0.1.8. It moves to a later release (see the 0.1.9 limits).
- `focus_check.py`, the checker for the intent line, is not in 0.1.8. It moves to 0.1.9. Nothing checks that an Intent was written before its action, or that `new files:` is true. (Update: 0.1.9 ships it; it checks form, and still cannot see either of those.)
- `oversee` has not run live. Posts, decisions, inbox reads, session start and a hand-over's accept, progress and done were tried once on Agora 0.13.0rc12, a release candidate. Release, heartbeat, session end, open-discussion lists and closing a discussion were read from the Agora source and not tried. The holder check narrows the two-leads case but does not close it. A read-only observer needs an open project (`docs/oversee.md`). Whether `install.py` installs `tools/` is not checked.
- The hand-back stop of the old lead, the wait before it, the stop line and the resume of cut-off agents have not run live as one flow. Whether the main session or the next lead can read the state of another lead's agent by its id, and whether a resumed agent reports to the old lead, are not tested on any harness.
- The `-cnewer` file compare was tested on BSD `find` and `bfs`, not on Linux `find`. It does not list a file whose ctime equals the stamp's time, or the old files of a folder moved whole with `mv`, and it does not tell apart same-name outputs of runs open together. Chmod, extended-attribute and some rename changes are listed and give a false `undeclared:`, closed with `Handled`.
- S1 and S2 from the 0.1.7 list: S2 (where to record a usage figure for a background Agent run or a codex side) is covered by `budget.md` since 0.1.7. S1 (every new skill is listed in docs/parts.md in the same unit, so units that add skills share that file) is not changed in 0.1.8.

## [0.1.7] - 2026-12-22

- Arbiter skill: `kit/skills/arbiter.md`. After a spar ends `merge: no` with a blocker or important finding open, one fresh agent sorts each open finding into fix, new unit, owner question or wrong. Confirm rounds and fix commits are not quick-lane or split rounds; a passing confirm counts as the head's review.
- Spar: convergence and trial fixes in `kit/skills/spar.md`. Scope on round 2 findings, a could-not-check form, the hand-off to the arbiter, rules for masking and numbering. Carried findings get a prefix of their source spar when two sources bring the same number. `merge: yes` needs every number open at the start of the final round answered.
- Split and quick lane: fixes for defects found in the live trial. A wait ends only on a result, such as the full `VERDICT:` line of a saved review answer, never on a bare heading or on a file from an earlier run. In a quick-lane fix pass the baseline is the reviewed head: the new or changed tests run there first and must fail. The composed skill files are regenerated.
- Cost controls: `kit/skills/budget.md` keeps a cost record for each agent run, checks the room before each start and prints a cost table at each checkpoint. `tools/cost_table.py` computes the table, with tests.
- Conduct and handover: fixes from the live trial. Results go to files first: `next.md` lists each running agent with its address and what it waits on, and a lead that hands back lists them. A refused background start is not a dispatch with no id; an already-present test excuses only itself.
- Bug reports: forms for a bug report, skill feedback and a feature request under `.github/ISSUE_TEMPLATE/`, a pull request template, and `tools/report.py`, which drafts a report on your machine and posts nothing.
- Skill text check: `tests/test_skill_text.py` checks skill and agent text by computation (titles, headings, fences, literal limits).
- Lead rules: a unit is `started` only with an id; a lead that hands back writes `HANDED-BACK`, naming the answer files its running agents will still write, and then stops writing; a chain of reviews is limited to 8; for a unit that needed two model families, batch integration (`integrate.md`) accepts, on the same sha, the spar's `merge: yes` or an arbiter confirm `VERDICT: PASS` from a family other than that of whoever made the head commit.
- The arbiter and budget skills are registered for both harnesses and listed in the skill feedback form.

### Known limits

- Skill text check: when a fence opens with a 2-space indent in a list, a closing fence indented 4 spaces is missed. Inline code wrapped in three backticks on its own line, such as ```` ```x``` ````, is taken for a fence.
- Hand-back retry after a stop in the middle of a correction: a file written again after the first correction, or more than one earlier correction, is not handled.
- No test checks the key phrases of the lead rules.
- `budget.md` is composed but was not run live.
- The design shows the caption "this lead session is not yet counted" (nit B1).

## [0.1.6] - 2026-12-22

- Live trial fixes (ad hoc), from one multi-unit run of 0.1.5:
  - `split.md`: a `done` column for each unit's definition of done; a `done` state for a unit that ends with nothing to merge, run by a runner in place of an implementer; `wait` paths with no `~` or shell variable; the real base of a resumed branch is checked at planning, and its worktree checks out that branch and is brought onto its fresh base; a resumed unit keeps its earlier review rounds in the count, and one with 2 or more is split; a spar that ends `merge: no` is one round; a disputed finding still gets a unit or an owner decision; spec units have no check command (their review is the check) and write delta files the lead folds in.
  - `spar.md`: read-only is enforced where the tool allows it (`--tools` with `--strict-mcp-config` for `claude -p`); the author is a separate run and never runs its own spar; an uncommitted draft is pinned as a copy with sha256; a side counts only when the tool's own model record shows the model it was started with, with nonzero output; an Agent tool side is told to write no files and the lead checks for new ones; `<answer>.exit` is written only after the answer is saved, and an `.exit` file with no or an empty answer means no valid review; the tool or the lead saves each answer to a file named by the tag, and the side itself writes nothing; one-line findings or `No findings.`, blank lines allowed; numbering by issue, continued across spars, highest label kept; answer forms use `Pn` and the reviewer's label form; a round 2 blocker or important finding that repeats a round 1 nit is new; `merge: yes` on a claim means the claim stands; a new spar stays within `split.md`'s 2 rounds.
  - `conduct.md`: a runner's report never goes to `review`; a dependency that ended `done` counts as met; a unit that changes no file gets a runner and ends `done`; a unit moves to `running` only after its log entry.
  - `quick-lane.md`: a model pinned by the owner or the repo wins over the models command; a project's merge gate is read before the first review, so no review is run that the gate will refuse.
  - `kumite.md`: the report carries the budget line; resuming existing branches across several repos, from the branch the task names; a repo's own merge gate into another branch is the user's step.
  - `kit/agents/reviewer.md`: one example finding line. `kit/agents/implementer.md`: a spec brief names no check.
- Cost tracking (ad hoc): each agent report records the token or cost figure its harness showed for that run, and each log entry's budget line sums them, tokens and dollars kept apart, with runs that showed no token or no dollar figure named as such. Tokens from `modelUsage` are input, output, cache read and cache creation. No prices are assumed (`conduct.md`, `handover.md`, `quick-lane.md`, `spar.md`, `examples/focus/log.md`).

## [0.1.5] - 2026-12-22

- Post-merge commands (ad hoc): the quick lane brief lists the commands run after the merge (apply, deploy, migration, rollout) as part of the change, and the reviewer reviews them with the diff. `kit/agents/reviewer.md` gains a short section for every command run after the merge and its plan or diff preview: pinned target, no printed secrets, ordering and races, ports and names checked against the real config.
- Spar pair (ad hoc): `kit/skills/spar.md` says to pick sides from different families and, where available, different vantage points (repo-only and live read-only access), used only where the owner already allows it, and under kumite the owner runs the query or supplies its output; a side may name what its vantage point could not check, and the lead supplies it and reruns that side.
- Cost note (ad hoc): `kit/skills/spar.md` and `docs/models.md` state, as measured in one trial, that reviews from both families used roughly 65k-92k tokens each; the second family's value was coverage, not lower cost.

## [0.1.4] - 2026-12-22

- Guard state per user (ad hoc): `hooks/guard_hook.py` keeps the session state in `KUMITE_STATE_DIR`, else `$XDG_STATE_HOME/kumite/guard` (absolute only), else `~/.local/state/kumite/guard`, so a session in another repository no longer writes `.kumite/state` there, and any candidate whose final folder (symlinks resolved) is inside a git working tree, the `~/.local/state` default included, is skipped, and a symlinked folder outside a work tree is used at its resolved path; if no candidate is usable the hook passes `--no-state` and the guard keeps no state; `fillguard.json` stays in `<project>/.kumite`.
- Kumite skill (ad hoc): `kit/skills/kumite.md` is the entry point for "use kumite" and "kumite" requests. It picks the route (quick lane, split, conduct, integrate, focus folder, spar) without asking, always works in a new worktree from the default branch, reviews every change, and stops before any push, apply or deploy.
- Integrate skill (ad hoc): `kit/skills/integrate.md` has a separate merger check each head against its reviewed sha, merge in `units.md` order, run the full check once and account for every path in `git status`.
- Conduct skill (ad hoc): `kit/skills/conduct.md` runs a feature's ready units in parallel under a cap, starts nothing new while the 1-minute load is over the limit, never polls agents, and has a failure ladder, a `HALT` file and a budget line. The quick lane skill gains fix-round rules (only a reviewer closes a finding; a no-progress stop) and a fail-closed verdict.
- Split skill (ad hoc): `kit/skills/split.md` cuts a task into units that merge alone, each with a file list, one check and a definition of done, kept in a unit table in the focus folder and merged in dependency order. The installer lists the new skill.
- Handover focus folder (ad hoc): `kit/skills/handover.md` adds `.kumite/focus/<feature>/` with a charter only the main session changes, an append-only log and a one-step `next.md`, so one main session can run several downstream orchestrators, one per feature. Templates in `examples/focus/`. Nothing checks the folder yet.
- Spar skill (ad hoc): `kit/skills/spar.md` has two reviewers from different model families review one change and answer each other's numbered findings, at most 2 rounds per commit and 6 reviewer sessions; the reviewer agent has a short section on answering peer findings. The installer lists the new skill.
- Cost mode (ad hoc): `docs/models.md` has a ready-to-copy `kumite.json` that makes the reviewer cheaper on Claude Code (the implementer keeps its default) and both roles on Copilot, with the limits per tool. No preset key and no code change.
## [0.1.3]

- README visuals: a cover, a logo, and diagrams for the context-fill guard, the installer and the reviewer, as plain
  SVG in `docs/images/`; badges for CI, licence and version. No behaviour changed.
- A test checks that each SVG parses, has no script and no external reference, and stays under a size cap, and that
  every image the README names exists.

## [0.1.2]

- Codex hook for the context-fill guard: `harnesses/codex/hooks.json` and `python3 install.py --harness codex`, which
  writes `hooks.json` and a guard copy into the Codex home (`--target`, else `$CODEX_HOME`, else `~/.codex`). It runs the
  guard on `UserPromptSubmit` and `PostToolUse`. An existing `hooks.json` is never merged or overwritten without
  `--force`, which saves it as `hooks.json.kumite-bak` first; a second `--force` refuses while the backup differs from the
  changed file, so nothing is lost. Codex lists a new hook as untrusted; you trust it in Codex.
- Codex can now block a prompt when you opt in with `block_tokens`; the block is only ever sent on `UserPromptSubmit`.
  Warn-only stays the default.
- The Codex reader falls back to the session id under `CODEX_HOME` when `transcript_path` is null, missing or has no figure.
- Reviewer agent: a section with three questions (inputs, callers, behaviour), a rule on when a finding may be
  discarded (only with a quoted line as proof) and five excuses that often fail, each with a check to run instead.
  Labels, verdict format and final line are unchanged.
- Credit: the reviewer additions are inspired by `poshan0126/cnp-review` (MIT, ideas only; no text used). See
  `THIRD_PARTY_NOTICES.md`.
- Not verified: no live Codex session ran with the hook; how the warning shows on screen is unverified.

## [0.1.1]

- Copilot CLI plugin: `.github/plugin/plugin.json` and `harnesses/copilot/plugin-hooks.json`, so
  `copilot plugin install alecuvalentin22/kumite` installs the skills, the agents and the guard hook. The Claude Code
  manifest is unchanged in use.
- The Copilot "experimental" wording now says what was seen live (prompt mode on Copilot CLI 1.0.116).
- Known limit: Copilot loaded a plugin's skills and hook only in a trusted folder (seen with `--plugin-dir`; not checked for an installed plugin).

## [0.1.0]

- First release: the kit text (three skills, two agents), the models reader (`kumite_models`), the context-fill
  guard (`guard/`), the Claude Code plugin, the Copilot install and the Codex reader.
- The models reader takes its user file from `KUMITE_MODELS_CONFIG`; the guard keeps `KUMITE_USER_CONFIG`. The two
  files have different formats and never share a path.
- `install.py --force` saves each replaced file as `<name>.kumite-bak`.
- Checked live: Claude Code 2.1.345 (plugin loaded for one session) and Copilot CLI 1.0.116. Not yet checked live: Codex.
- Known limits: Copilot loads repository hooks only in a trusted folder, and the guard warns from the second tool
  call of a session on.
