# kumite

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

## First run

1. Install as above. Nothing else needs configuring; the defaults are in `kit/models.default.json`.
2. In your project, run `/kumite:quick-lane` (Claude Code) and describe one bounded piece of work.
3. The lead briefs an implementer, one check runs, a reviewer answers `VERDICT: PASS` or `VERDICT: ISSUES`.
4. Copilot only: skills and hooks load only in a trusted folder (seen with `--plugin-dir` and with `.github/`; not checked for an installed plugin). Add the project to `trustedFolders` in
   `~/.copilot/config.json`, or pass `--trust-folder` for one session. The guard warns from the second tool call on.
5. To choose models or guard limits, see `docs/models.md` and `docs/context-guard.md`. The user file for the models
   reader is named by `KUMITE_MODELS_CONFIG`; the guard's is named by `KUMITE_USER_CONFIG`; they are different files.
6. The guard keeps state in `<project>/.kumite/state`. Add `.kumite/` to your project's `.gitignore`.
7. To remove an install, delete the paths that `install.py` listed in its dry run (restore any `.kumite-bak`), or run
   `claude plugin uninstall kumite@kumite`.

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
