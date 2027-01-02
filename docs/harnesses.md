# Harnesses

| Tool | Reader | Hook wiring | Can block | Level for v0.1 |
|---|---|---|---|---|
| Claude Code | yes | `harnesses/claude-code/hooks.json` | yes, on prompt events | supported once the plugin check passes |
| Copilot CLI | yes | `harnesses/copilot/hooks.json` | no | experimental |
| Codex | yes | `harnesses/codex/hooks.json` | yes, on prompt events, opt-in | experimental |

"experimental" means: the reader and the harness cases are tested on synthetic data, and the hook and agent surface was seen live only in prompt mode on Copilot CLI 1.0.116 (2026-12-15), not in an interactive session. For Codex "experimental" means more: the hook file was only checked against the schemas of the installed Codex CLI and its hook listing; no Codex session ran with the hook. Codex as the lead has its own list: `docs/not-verified.md`, "Codex as the lead".

## Claude Code

- Install as a plugin (preferred; this registers the hooks):

  ```
  claude plugin marketplace add alecuvalentin22/kumite && claude plugin install kumite@kumite
  ```

  The plugin install commands fetch the repository's default branch. By this project's rule that branch moves only
  with a release.

- Install into a project instead, from a kit checkout:

  ```
  python3 install.py --harness claude-code [--target DIR] [--apply]
  ```

  Without `--apply` this is a dry run and writes nothing. With `--apply` it copies the three agents and
  13 skills (`quick-lane`, `correct`, `handover`, `spar`, `split`, `conduct`, `integrate`, `arbiter`, `budget`, `oversee`, `walkthrough`, `move`, `kumite`) under `.claude/`; it refuses to overwrite an existing file unless `--force` is given. With
  `--force` it first saves each file it replaces as `<name>.kumite-bak` beside it (an earlier backup is kept; if a file
  differs from both that backup and the new file, `--force` refuses until the backup is moved). It also refuses, before
  any write, when a changed file cannot be read or has more than one name (a hard link), or when what stands at its
  `<name>.kumite-bak` is not a readable copy (a folder, for example). A file that already holds the kit's text is
  left as it is, whatever stands at that name; only a symbolic link there is always refused.
  - Limit: all files are looked at before the first write, but if a later write or backup fails (a folder that takes no
    new file, a full disk), the files before it stay written. No changed file is lost: each is saved before it is replaced.
- Uninstall (project install), in this order. A plugin install is removed with `claude plugin uninstall kumite@kumite`.
  1. Take the dry run of kit 0.1.13 or later, also when you installed an older kit: the dry run of an older kit marks
     nothing, so there every path looks unmarked. If you installed 0.1.13 or later, take the one of that same version.
  2. Delete the paths that it lists without a mark.
  3. Copy each marked file to a folder outside the project. It may hold edits that no backup has.
  4. Only then look at each `<name>.kumite-bak`, and rename it back to `<name>` if it is the text that you want there.
  - Warning: a line such as `would write <name> (a different file stands there)` marks a path that does not hold the
    kit's text. It may be your own file: look at it before you delete it. A file of an older kit version, or a kit file
    that you edited, is marked too: the tool cannot tell these apart.
  - Not each thing named `<name>.kumite-bak` is a copy that the installer made: something else can have stood there
    before. A copy that it made is what stood at `<name>` when `--force` first
    replaced it: your own file, or a kit file if the kit was there already.
- The skill `quick-lane` runs the models command and tells the lead where the kit root is (the folder that holds
  `kumite_models/` and `tools/`). After a plugin install it is five folders above the skill's own folder; after a
  project install it is the kit checkout. The kit version is `version` in `.claude-plugin/plugin.json` of that root
  (Copilot: `.github/plugin/plugin.json`). The first body line of every composed skill and agent is
  `Loaded kit: <version>` (written by `tools/build_harness.py`, which reads the version from `version` in `.claude-plugin/plugin.json`; a manifest that cannot be read, or has no version of the form `<n>.<n>.<n>` (a suffix such as `-rc.1` may follow), stops the build with exit 2 and nothing is written), so a skill
  that a session registered before an update still names the older kit; an agent is told to put that line first in its
  answer. The line says which kit the text was composed from; nothing proves that an agent obeys it, and a running
  session is not updated. The exact comparison is in `kit/skills/quick-lane.md`, "Roles", and `harnesses/<name>/kit-location.md`. An installed folder alone does not show that the loaded kit is current. After a version change run `python3 tools/build_harness.py`; `--check` fails until then. `tools/kit_version_check.py` warns when a focus folder or a brief names
  an older kit.
- The guard keeps its state per user, in `~/.local/state/kumite/guard`, not in the project. Add `.kumite/` to the project's `.gitignore` (it holds `fillguard.json`).
- Wired by the plugin: the skills and the three agents from `harnesses/claude-code/composed/`, and the
  guard hook from `harnesses/claude-code/hooks.json`.
- Not wired by the project-level install: the guard hook. Use the plugin for that. A guard block applies
  on prompt events only.

## Copilot CLI

- Install as a plugin (skills, agents and the guard hook):

  ```
  copilot plugin install alecuvalentin22/kumite
  ```

  This fetches the default branch, as for Claude Code.

  Copilot reads `.github/plugin/plugin.json`, which points at the composed Copilot skills and agents under
  `harnesses/copilot/composed/.github/` and at `harnesses/copilot/plugin-hooks.json` (the hook command uses
  `${PLUGIN_ROOT}`; this is observed to work on Copilot CLI 1.0.116, and Copilot's documentation names it only for
  plugin MCP configuration, not for hooks). The Claude Code manifest in `.claude-plugin/` is not used for Copilot. Remove it with
  `copilot plugin uninstall kumite`. The models command needs the kit root: after a plugin install, find the
  folder that holds `kumite_models/` below the Copilot plugin folder.
- Install into one project instead, run from a kit checkout:

  ```
  python3 install.py --harness copilot [--target DIR] [--apply]
  ```

  Without `--apply` this is a dry run. `--apply` refuses to overwrite an existing file unless `--force`
  is given; with `--force` each replaced file is first saved as `<name>.kumite-bak`. This matters for
  `.github/copilot-instructions.md`, which many repositories already have. Uninstall in the four steps
  under Claude Code: the dry run of kit 0.1.13 or later, delete the unmarked paths, copy each marked file elsewhere, and only
  then rename a `.kumite-bak` back. The install does not copy `kumite_models/`,
  so run the models command from the kit checkout (`PYTHONPATH=<kit checkout>`).
- Wired by the project install: the composed agents and skills, the instructions file and `harnesses/copilot/hooks.json`. Wired by the plugin: the same skills and agents and `harnesses/copilot/plugin-hooks.json`; the instructions file is not part of the plugin.
- Trusted folder: Copilot loads repository hooks only in a trusted folder. In an untrusted folder it skips
  `.github/hooks` and prints a warning, so the guard does not run. A plugin loaded with `--plugin-dir` in an
  untrusted folder still loaded its agents but not its skills or its hook; this was not checked for an installed plugin. Add the project folder to `trustedFolders` in
  `~/.copilot/config.json`, or pass `--trust-folder` for one prompt-mode session (nothing is saved). Do not use
  `COPILOT_ALLOW_ALL`; it approves every tool.
- The guard warns from the second tool call of a session on: before that, Copilot has written no usage record
  for the session, so there is nothing to count.
- Not wired: blocking. Copilot has no documented way to refuse a prompt, so the guard only warns.

## Codex

There are two installs, and each works without the other: the skills for Codex as the lead (a project), and the guard hook (the Codex home).

### Codex as the lead (EXPERIMENTAL)

- Install from a kit checkout, into one project: `python3 install.py --harness codex --skills --target PROJECT` is a dry run; add
  `--apply` to write. Then start `codex` in that project and say "use kumite: ...". No Claude is needed. The kit checkout stays needed: the skills run its tools.
- It writes the 13 skills to `.agents/skills/`, the three role texts to `.agents/kumite/agents/` and the lead's page to
  `.agents/kumite/lead.md` (source: `harnesses/codex/lead.md`). That page holds what is special to Codex: each command, who commits, and which steps ask for approval and why.
- `--skills` needs `--target`, a folder that exists. A file that is there already stops the run, also one of an earlier install; the dry run marks
  one with other text. `--force` replaces it only after it is saved as `<name>.kumite-bak`, and refuses if the file differs from both the kit's
  text and an earlier backup. A symbolic link below the target is always refused. Uninstall in the four steps under Claude Code.
- Keep the sandbox and the approvals on, and approve each command once. With `approvals_reviewer = "auto_review"` in the Codex settings a model
  answers, and no person sees the requests. In a test (Codex CLI 0.180.0) it approved a commit, a push to a local remote and a write outside the folder.
  `approvals_reviewer = "user"` puts the person in charge. That version names three values for the setting: `user`, `auto_review`, `guardian_subagent` (the last one not tried).
- The implementer is a `codex exec` run with the sandbox `workspace-write` in its own worktree. It cannot write git data, so the lead commits. The reviewer is a
  `codex exec -s read-only` run. The researcher is not started: `not verified: read-only unavailable`.
- Denied folders: `-s read-only` replaces your own permission profile, and with it the folders which that profile denies; in a test a reviewer read a file that the
  profile guarded. If you have such folders, give the reviewer a READ-ONLY permission profile of your own instead: `-c 'default_permissions="<profile>"'`, without
  `-s read-only` and without `--ignore-user-config`. That last flag does not load `config.toml`, where the profile stands, and it also dropped a file named with `--profile`
  (`--profile <name>` adds `<name>.config.toml` from the Codex home). Seen with Codex CLI 0.180.0 up to the start of the run; a whole review with such a profile was not tried.
  Without that flag your own settings, hooks and tools, and rules of the checkout, can reach the reviewer, so the lead asks you first.
- Under your own permission profile a nested run may not start. Then the lead prints the command for a second terminal and waits for the answer.
- Claude can be added as the second family for reviews, with a model id that you name. With GPT models only, one reviewer runs and the report says "one model family".
- One whole job ran this way, with an automatic reviewer in the place of a person. What was tried and what not: `docs/not-verified.md`, "Codex as the lead".

### A read-only Codex reviewer needs `approval_policy="never"`

This also matters when another tool leads and Codex is only the second family. `codex exec -s read-only` alone did not hold (Codex CLI 0.180.0, 2027-01-02, one
run): the user's settings held `approvals_reviewer = "auto_review"`, the reviewer's write failed, it asked for write access, got it, and wrote the
file. With `-c 'approval_policy="never"'` the same try failed both times, in one run with those settings and in one with
`--ignore-user-config`. The command in the skill `spar` has `--ignore-user-config` and not this setting; in one run with it the request for access failed too. Add the
setting to each read-only Codex run.

### The guard hook

- Install: `python3 install.py --harness codex` is a dry run; add `--apply` to write. The target is the Codex home
  (`--target`, else `$CODEX_HOME`, else `~/.codex`), not a project folder. It writes `hooks.json` and a copy of the
  guard under `kumite/` in that home; the command in `hooks.json` is `python3 <that home>/kumite/hooks/guard_hook.py --harness codex || exit 0`
  (`python3` must be on the PATH that Codex gives its hooks). An existing `hooks.json` is not merged: the install refuses
  unless `--force` is given, and then first saves it as `hooks.json.kumite-bak` if its text differs from the new one. A second `--force` refuses if the
  current `hooks.json` differs from both that backup and the file to be written, so a file you merged into is not lost;
  move the backup away first. To keep your own hooks: run with `--force`, then copy your entries from
  `hooks.json.kumite-bak` into the written `hooks.json` (the template `harnesses/codex/hooks.json` holds the placeholder
  `{guard_hook}`, which only `install.py` fills; the dry run does not print the rendered file).
- Trust: in `hooks/list` (Codex CLI 0.177.4) a new hook shows `trustStatus: untrusted`. The binary holds the text
  "Hooks need review"; no review prompt was seen. A changed hook was not tested (the status enum has `modified`).
  Nothing here writes Codex's trust settings.
- State: the hook is per user, so it runs in every project Codex is used in and, when it has a reading, writes
  its state to `~/.local/state/kumite/guard`, not into the project. It reads `<cwd>/.kumite/fillguard.json` only if that file exists.
- Wired: `UserPromptSubmit` and `PostToolUse`, both with the wrapper `hooks/guard_hook.py`. The reader takes the figure from
  `last_token_usage.input_tokens` in the rollout: the file named by `transcript_path`, else (null, missing or without a figure)
  the rollout for `session_id` under `$CODEX_HOME/sessions`, with `~/.codex` when `CODEX_HOME` is unset. The warning is
  `hookSpecificOutput.additionalContext`. The `check` command still works on a rollout file:
  `python3 -m guard check --harness codex --path <rollout file>`.
- Blocking: opt-in, as for Claude Code (`block_tokens`). A block is `{"decision": "block", "reason": ...}` and happens only on
  `UserPromptSubmit`; on `PostToolUse` the same figure is a warning. A malformed or empty payload gives no output.
- Not verified: a live Codex session with the hook (it runs after trust, how the warning shows on screen, that a block
  refuses the prompt).

## Verified live (2026-12-15)

- Claude Code 2.1.345, plugin loaded with `--plugin-dir`: the guard hook fires and its warning reaches the session;
  `${CLAUDE_SKILL_DIR}` is filled inside a plugin skill, so the `quick-lane` kit-location command works (the search
  fallback stays in the skill); the three skills and two agents are listed.
- Copilot CLI 1.0.116: the instructions file, skills and agents load; the hooks run in a trusted folder and the
  warning reaches the model from the second tool call on.

- Copilot CLI 1.0.116 with `--plugin-dir` in a trusted folder: the plugin lists as `kumite (v0.1.1)`; skills `correct`,
  `handover`, `quick-lane` and agents `kumite:implementer`, `kumite:reviewer` load; the guard hook runs through
  `${PLUGIN_ROOT}` (observed, not documented for hooks) and its warning reaches the model.

## Not verified

- Codex: no live session with the hook. See the Codex section above and `context-guard.md`. Codex as the lead: `docs/not-verified.md`.
- Copilot agent front matter keys.
- Plugin hook registration.
- Whether a spawn-time model is honoured.
- A real `copilot plugin install alecuvalentin22/kumite` from GitHub, and a session with the installed plugin (only a
  local-marketplace install was run, and its session could not be run with a separate Copilot home).
- Whether Copilot expands a variable inside a plugin skill's text; the composed Copilot `quick-lane` note names no variable.
- For a Copilot project install (`install.py`): the models command needs the kit root, and the install does not copy
  `kumite_models/`, so it needs a kit checkout to run it. After a plugin install the kit root is the plugin folder.
