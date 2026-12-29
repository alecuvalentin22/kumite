# Repository instructions

This repository uses `kumite`, a small kit for bounded agent-coding work: a lead, implementers, a final reviewer and a web researcher, with an early context-fill guard.

- Skills are in `.github/skills/<skill>/SKILL.md` (`quick-lane`, `correct`, `handover`, `spar`, `split`, `conduct`, `integrate`, `arbiter`, `budget`, `oversee`, `walkthrough`, `move`, `kumite`).
- Agents are in `.github/agents/` (`implementer`, `reviewer`, `researcher`). The reviewer is read-only. The researcher starts only as step 6 of the `kumite` skill says.
- The guard runs from the hooks in `.github/hooks/kumite-guard.json`. It prints one line at a warn level when the context is filling up.
- On this tool the guard never blocks. When it warns, finish the current step and follow the `handover` skill.
- Only if the user asks to silence the guard, run the snooze command printed by the guard from the folder that holds `guard/`: the plugin root for a plugin install, `.github/kumite/` for a project install. Its state folder is per user, not in the project.
- Models are a user setting. The `python3 -m kumite_models show --harness copilot --role <role>` command runs from the root of a kit checkout and is not part of this install.
