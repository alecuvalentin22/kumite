# Changelog

All notable changes are listed here, in the keep-a-changelog style.

## [Unreleased]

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

### Coming in 0.1.8

- The walkthrough and `oversee`.
- Rule 1 (the intent line) with `focus_check.py`.
- S1 and S2.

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
