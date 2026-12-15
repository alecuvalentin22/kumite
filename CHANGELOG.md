# Changelog

All notable changes are listed here, in the keep-a-changelog style.

## [Unreleased]

## [0.1.0]

- First release: the kit text (three skills, two agents), the models reader (`kumite_models`), the context-fill
  guard (`guard/`), the Claude Code plugin, the Copilot install and the Codex reader.
- The models reader takes its user file from `KUMITE_MODELS_CONFIG`; the guard keeps `KUMITE_USER_CONFIG`. The two
  files have different formats and never share a path.
- `install.py --force` saves each replaced file as `<name>.kumite-bak`.
- Checked live: Claude Code 2.1.345 (plugin loaded for one session) and Copilot CLI 1.0.116. Not yet checked live: Codex.
- Known limits: Copilot loads repository hooks only in a trusted folder, and the guard warns from the second tool
  call of a session on.
