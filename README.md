<p align="center">
  <img src="docs/images/cover.svg" alt="kumite: a small kit for bounded agent-coding work. Plan, build, review, and a guard that warns before the context runs out." width="100%">
</p>

# <img src="docs/images/logo.svg" alt="kumite logo: three rising bars in teal, amber and red" width="40" height="40" align="absmiddle"> kumite

[![ci](https://github.com/alecuvalentin22/kumite/actions/workflows/ci.yml/badge.svg)](https://github.com/alecuvalentin22/kumite/actions/workflows/ci.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![version 0.1.6](https://img.shields.io/badge/version-0.1.6-informational.svg)

kumite is a small kit for bounded agent-coding work. A lead model plans, implementer models do the
work, and a final reviewer checks it. A context-fill guard warns early, before a session runs out of room.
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

## How the guard works

The guard reads one number, the tokens the session holds. Below `warn_tokens` it does nothing. At `warn_tokens` it adds a
short warning line. Only if you set `block_tokens` does it refuse a prompt, and only on `UserPromptSubmit`. Details:
`docs/context-guard.md`.

<p align="center">
  <img src="docs/images/how-it-works.svg" alt="A line rises as a session's context fills. Below warn_tokens nothing happens. At warn_tokens, 100,000 by default, a warning line is added. At block_tokens, which is opt-in, the prompt is refused, on UserPromptSubmit only." width="100%">
</p>

## How the reviewer works

The reviewer is read-only. It asks three questions (inputs, callers, behaviour), may drop a finding only with a quoted line
that proves it wrong, and ends with `VERDICT: PASS` or `VERDICT: ISSUES`. Details: `kit/agents/reviewer.md`.

<p align="center">
  <img src="docs/images/reviewer.svg" alt="The read-only reviewer asks three questions: inputs, callers and behaviour. It drops a finding only with a quoted line. Findings are labelled blocker, important or nit, and the answer ends with VERDICT: PASS or VERDICT: ISSUES." width="100%">
</p>

## Documentation

Start at `docs/parts.md`: it lists every part and the page that explains it. Other pages: `docs/quick-lane.md`,
`docs/models.md`, `docs/context-guard.md`, `docs/harnesses.md`.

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
- Inspired by `poshan0126/cnp-review` (ideas only; no text used): the reviewer's three questions and its dismissal rule.

## Not verified

- Plugin hook registration on the installed Claude Code version.
- Copilot in an interactive session (checked live in prompt mode only).
- The GitHub install `copilot plugin install alecuvalentin22/kumite` and a session with an installed plugin were not run.
- A live Codex session with the hook: that Codex runs it after you trust it, and how the warning shows on screen.
- That the model aliases resolve for every user.

## Licence

MIT. See `LICENSE`.
