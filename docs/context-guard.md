# The context-fill guard

A long coding-agent session answers worse and costs more as its context grows. The fill guard
reads how much context a session holds, as one absolute token count, and says so early: one short
line at a figure you choose, again after more growth, never a refusal unless you switch that on. It
works the same on Claude Code, Codex and GitHub Copilot CLI, and a new tool is one registered
reader. It uses only the Python standard library.

![A line rises as a session's context fills. Below warn_tokens nothing happens. At warn_tokens a warning line is added. At block_tokens, which is opt-in, the prompt is refused, on UserPromptSubmit only.](images/how-it-works.svg)

## What you get by default

| Setting | Default | Meaning |
|---|---|---|
| `warn_tokens` | 100,000 | the first line appears at or above this figure |
| `renotice_tokens` | 25,000 | the next line appears after this much more growth |
| `reset_margin_tokens` | 20,000 | a fall of more than this, still above the warn point, restarts the count |
| `block_tokens` | not set | nothing is ever refused unless you set this |
| `enabled` | true | `false` turns the guard into a no-op |

A line looks like this:

```
[fillguard] context at 112,400 tokens (Claude Code transcript, input+cache of the latest
response). Consider finishing the step and starting a fresh session. Silence for this session: <command>
```

It always names the figure and where the figure came from. A figure below your own `warn_tokens` clears the
count, so a session that falls (after a reset or a compaction) is warned again when it grows back. The notices of
a project file's lower limit count in another way, see "Settings, scopes and layers".
An unknown reading is never 0 and never resets anything.

## Running it

The guard is a command a harness runs on a hook event. It reads the event as JSON on standard input
and prints the hook response (or nothing). It never exits non-zero.

```
python3 -m guard hook --harness claude-code --config-dir <folder> --state-dir <folder>
```

| Command | Use |
|---|---|
| `hook` | what the harness runs; `--harness` names a registered reader |
| `check --harness H --path FILE` | print the figure, its source and the decision for one transcript, rollout or events file, as the hook decides with a state that works and is empty; says when you switched the guard off; tells a fault of your settings beside the decision and ends with 2, also when the guard is switched off; writes nothing. It reads with the session id `check`, not with one of the harness: on Copilot it leaves out a record that names another session than `check`, so there its figure and its decision can differ from the hook's |
| `snooze --key K --state-dir D (--off \| --extend N \| --clear)` | silence or raise the limits for one session; the warning prints the exact command |
| `config --harness H [--model M]` | print every setting in effect and which layer set it; `--validate` also resolves the harnesses, the models and the alias names that the files hold (a glob names no model), your own settings only for those of your file; try a model id that stands only as the target of an alias with `--model` |
| `harnesses` | list the registered harnesses |

In Python: `evaluate(payload, harness, config_dir, state_dir=..., user_file=..., environ=...)` returns
a `Result(action, text, figure, source, key, harness, model)`. `action` is `none`, `warn`, `block`,
`blind` (no reading) or `config` (settings refused). The library reads no environment variable and no
home folder: the readers look a session file up only under `CODEX_HOME` / `COPILOT_HOME` in the `environ` you pass (the
command line fills them in with `~/.codex` and `~/.copilot` when unset). `FILLGUARD_OFF=1` wins over every other
setting, even a malformed one.

## Settings, scopes and layers

Every number and switch is a setting. The defaults above are only defaults. All of them count in the user file and
only `warn_tokens` in a project file.

| Key | Type | Range or choices | Default |
|---|---|---|---|
| `enabled` | true or false | | true |
| `warn_tokens` | integer | 1,000 to 10,000,000 | 100,000 |
| `renotice_tokens` | integer | 1,000 to 10,000,000 | 25,000 |
| `reset_margin_tokens` | integer | 0 to 10,000,000 | 20,000 |
| `block_tokens` | integer or null | 1,000 to 10,000,000 | null |
| `block` | true, false or null | null means: on when `block_tokens` is set | null |
| `window_tokens` | integer or null | 1,000 to 100,000,000 | null |
| `snooze_extend_tokens` | integer | 1,000 to 10,000,000 | 50,000 |
| `warn_action` | `warn` or `none` | `none` keeps the count and says nothing | `warn` |
| `warn_text`, `block_text`, `blind_text` | text | placeholders below | see the messages |

`window_tokens` (and a window a tool states) is shown through `{window}` only. It never moves a
threshold: the guard compares absolute tokens, so one setting means the same thing on every tool.

Your own settings live in the user file (`--user-config`; with a wired install, the file that `KUMITE_USER_CONFIG`
names). The path in `KUMITE_USER_CONFIG` must be absolute, because a relative one would be looked up in the folder of the
repository. A relative one is refused as a fault of your settings and the file is not read: the built-in defaults, the
environment and the session then count. A relative path that you give to `--user-config` by hand counts from the current
folder, unless it is the text that `KUMITE_USER_CONFIG` holds. The file holds every setting:

```json
{
  "version": 1,
  "settings":  { "warn_tokens": 100000 },
  "aliases":   { "sonnet": "claude-sonnet-*" },
  "harnesses": { "codex": { "warn_tokens": 150000 } },
  "models":    { "sonnet": { "warn_tokens": 60000 }, "gpt-5": { "block_tokens": 400000 } },
  "harness_models": { "codex": { "gpt-5": { "warn_tokens": 200000 } } }
}
```

A project file `fillguard.json` (in the folder you pass as `--config-dir`) comes with the repository. It has the same
form, but it can do one thing: lower the warning limit. It may hold `version`, `aliases` and the four scopes, and in
each scope only `warn_tokens`:

```json
{ "version": 1, "settings": { "warn_tokens": 80000 }, "models": { "gpt-5": { "warn_tokens": 60000 } } }
```

It cannot switch the guard off, block a prompt, change another number or give the guard a text. Set those in the user
file, or in the environment: `FILLGUARD_OFF`, `FILLGUARD_WARN_TOKENS`, `FILLGUARD_BLOCK_TOKENS`.

Resolution, in this order. A later step overrides an earlier one, key by key, except that step 3 only lowers:

1. built-in defaults
2. the user file, scope by scope: `settings` (every harness), `harnesses.<name>`,
   `models.<id, glob or alias>`, `harness_models.<name>.<id, glob or alias>`
3. the project file: its most specific `warn_tokens` for this harness and model, where it is lower than the value so
   far. A value below 50,000 counts as 50,000. A higher value is no fault and has no effect.
4. the environment: `FILLGUARD_OFF=1`, `FILLGUARD_WARN_TOKENS`, `FILLGUARD_BLOCK_TOKENS`
5. the session: the `snooze` command

Steps 1, 2, 4 and 5 are first resolved and checked without the project file, before it is read, and every block comes
from that result alone. From your own warning limit on, the notices come at the same calls as without the project file:
a fall below your limit clears your count, so the next figure at or above it warns again. The project's limit only adds
notices below yours, each no earlier than `renotice_tokens` above the last warning of either kind. No fall moves that
count, and only a figure below 50,000 clears it. The project's limit counts only
where the guard keeps state: with `--no-state`, with neither a session id nor an absolute path of the session's record,
or with a state file that cannot be read or written it has no effect, because the guard could not tell that it has warned
already. The most specific scope wins. In a `models` table an exact id beats a glob or an alias, and a glob with
more literal characters beats one with fewer. The aliases of the project file resolve only its own model keys, never
those of the user file. The model is the one the harness's own record names. Any harness name is allowed as a key,
including one you register yourself.

Refused in the user file and the environment, with the file, the scope and the key named: an unknown key or top-level
section, a value out of range or of the wrong type (a boolean is not an integer), a duplicate key, a template with a
placeholder that is not listed, `warn_tokens` not below `block_tokens` (also when the two come from
different scopes: both sources are named), and `block: true` with no `block_tokens`. The hook never
drops a key silently: it prints one `settings refused` line per session and uses the built-in
defaults until the fault is fixed. The environment and the project file then change no limit; `FILLGUARD_OFF=1` and the
session's snooze still count.
A snoozed session still gets the line, with no warning and no block beside it.
Only for a relative path in `KUMITE_USER_CONFIG` does the environment count as well, and the line says so. A block that is then in force comes in the same answer as the line; a warning waits for the next call.
`check` and `config` say the same words, and `config` shows that a limit of the project file has no effect.

Any fault in the project file refuses that whole file: a key or section it may not hold, a bad value, a duplicate key,
a glob that cannot be used, no valid JSON, more than 16,384 bytes, a link that leads nowhere, or a file that cannot be
read. Only a path with nothing there is no project file. Your own settings then count as if it were not there. The hook
says so once per session, also when the file changes later, in one fixed sentence that is the same for each fault
and holds no text of the project, beside a warning or a block that is due. Without stored state (with `--no-state`, with
neither a session id nor an absolute path of the session's record, or with a state file that cannot be read or written)
it can come on each call. The `config` command, which you run by hand,
shows the fault, and a project limit that has no effect; with `--state-dir` and `--key` also one that has none because
the state of that session cannot be read. `config` does not try whether the state can be written: where it cannot, the
project's limit has no effect either, and `config` does not show that. With a refused file it ends with 2. `--json` prints the faults
of your settings, with what is in force instead, and of the project file. When you switched the guard off, `config` says
so. These details quote the project's file; control characters in them are escaped.

Show what is in effect:

```
$ python3 -m guard config --harness codex --model gpt-5 --config-dir <folder> --user-config <file>
harness: codex   model: gpt-5
  warn_tokens     60000  project file: models.gpt-5
  renotice_tokens 25000  built-in
  block_tokens   400000  user file: models.gpt-5
  ...
```

## Harnesses

A harness is a reader registered by name: `reader(payload, environ)` returns a `Reading(tokens,
source, kind, model, window, record, note)`. `kind` is `ok`, `unknown` (silent, nothing changes),
`blind` or `unsupported` (said once per session as `no fill reading for <name>: <reason>`).

| Name | Reads | Rule |
|---|---|---|
| `claude-code` (alias `claude`) | the session transcript, from its end | `input_tokens + cache_creation_input_tokens + cache_read_input_tokens` of the latest main-thread response; with `usage.iterations`, the last entry of type `message`; subagent lines, zero-usage placeholders and anything before a compaction are not the context |
| `codex` | the rollout file, from its end | `last_token_usage.input_tokens` of the latest `token_count` event; cached tokens are already inside it; the cumulative total is never read |
| `copilot` | `<home>/session-state/<session id>/events.jsonl` | `data.usage.inputTokens` of the latest `session.usage_record`; cache reads and writes are already inside it; a record that names another session is skipped |

Adding another tool:

```python
from guard import register, Reading

def read(payload, environ):
    return Reading(tokens=find_it(payload), source="Tool X meter", model="x-1")

register("tool-x", read, can_block=False)
```

Nothing else changes: its settings scope is `harnesses.tool-x`, and the commands accept it. A session
file is located only from a safe session id (letters, digits, `.`, `_`, `-`, up to 128 characters),
and a session id never becomes a path of its own or part of a command: state lives in
`fillguard-<first 16 hex digits of sha256(id)>.json`.

## Messages

`warn_text`, `block_text` and `blind_text` are templates. They count only in the user file: a project file
that holds one is refused. The figures and names in a message come from the harness's record, the user file, the
environment or built-in text; `{warn_tokens}` shows the limit in use, and that number may come from the project file.
Allowed placeholders, plain names only:
`{figure}`, `{source}`, `{harness}`, `{model}`, `{warn_tokens}`, `{block_tokens}`, `{window}`,
`{command}` (silence this session), `{extend_command}` (raise this session's limits), `{note}`.
`warn_action: none` keeps the count and prints nothing.

## Blocking

Off by default. Set `block_tokens` (and leave `block` null or true) in the user file, or `FILLGUARD_BLOCK_TOKENS`, to
refuse a prompt once the session holds that many tokens. A project file can neither set nor move a block. A block happens only on a prompt event, repeats on every prompt until
the session is snoozed or reset, and is only used for a harness registered with `can_block=True`
(Claude Code and Codex). Codex answers `{"decision": "block", "reason": ...}` only on `UserPromptSubmit`; after a tool call the same
figure is a warning.
For another harness the same figure is reported as a warning that says so. `block: false` keeps the
number and turns the block off, for example in one model's scope.

## Per-session control

The warning prints the command. `--off` silences the guard for this session; `--extend N` raises
`warn_tokens` and `block_tokens` for this session by N (default `snooze_extend_tokens`); `--clear`
removes it. The guard never edits your settings files.

## The comparison harness

`python3 -m guard.harness` replays synthetic sessions (built in code from invented numbers) against
a guard command and prints one line per case, then `cases P/N passed, U unsupported`. A case a guard
has no feature for is `unsupported`, counted apart from `fail`. Two runs are printed: the guard at its
own shipped defaults (only the cases that assume the default thresholds), and every case with the same
thresholds handed to the guard through the `FILLGUARD_*` variables. Score another guard with
`--guard command --name NAME --command "<command>" --supports claude-code,codex,...`; the command
reads a hook payload on stdin and prints a hook response. Everything runs in temporary folders.

## Wiring

Each tool uses its own hook file. The hook files run the wrapper `hooks/guard_hook.py` with
`--harness <name>`, from different paths: the Claude Code file runs it from the plugin root, the Copilot
file from `.github/kumite/hooks/`, the Codex file from `<Codex home>/kumite/hooks/` (an absolute path
that `install.py` writes). The wrapper picks the folders itself. The config folder is `.kumite` in
the project folder. The state folder is per user and outside any repository: `KUMITE_STATE_DIR` if it is set and absolute,
else `$XDG_STATE_HOME/kumite/guard` if `XDG_STATE_HOME` is set and absolute, else `~/.local/state/kumite/guard`
(the first of the three that is usable; a candidate is not usable if it is a relative path, or if its resolved path, after symlinks, is inside a git working tree, and the test applies to the `~/.local/state` default too; a symlinked folder outside a work tree is used at its resolved path; if none is usable, the hook passes `--no-state`, the guard keeps no state and the snooze command says so).
The project folder is the payload's `cwd`,
else `KUMITE_PROJECT_DIR`, else the current directory. A user settings file is used only when
`KUMITE_USER_CONFIG` is set. So with a wired install, a project's `fillguard.json` goes in `<project>/.kumite/`,
and everything but a lower warning limit goes in the file that `KUMITE_USER_CONFIG` names.

Every hook command ends with `|| exit 0`, so the command always ends with 0, and only the JSON answer on
standard output can block a prompt. When the script or `python3` is missing (a running session keeps the path of a kit version
that an update removed), the guard is off for that session and the error is on standard error, which Claude Code shows only in its debug
log. A restart after an update brings the new path.

The snooze command that the guard's warning prints is `<python> -m guard snooze ... --state-dir
<state folder> ...`, where the state folder is the one above (by default `~/.local/state/kumite/guard`). Run it from the folder that holds `guard/`: the plugin root or a kit
checkout for Claude Code, the plugin root for the Copilot plugin (where `plugin-hooks.json` finds `hooks/guard_hook.py`) or `.github/kumite/` for a Copilot project install, `<Codex home>/kumite/` for a Codex install. Run from the project folder it fails
with "No module named guard". The state folder does not depend on the payload's `cwd`. Run the printed command as it is: it carries
`--state-dir` with the hook's absolute path and reads no variable.

| Tool | Reader | Hook wiring | Can block | Level for v0.1 |
|---|---|---|---|---|
| Claude Code | yes | `harnesses/claude-code/hooks.json` | yes, on prompt events | supported once the plugin check passes |
| Copilot CLI | yes | `harnesses/copilot/hooks.json` | no | experimental |
| Codex | yes | `harnesses/codex/hooks.json` | yes, on prompt events, opt-in | experimental |

Codex has a hook file, `harnesses/codex/hooks.json`, installed with `python3 install.py --harness codex` (see
`harnesses.md`). "experimental" means: the reader and the harness cases are tested on synthetic data, and the hook and agent surface was seen live only in prompt mode on Copilot CLI 1.0.116 (2026-12-15), not in an interactive session.
The tests of the project file run `hooks/guard_hook.py` for each of the three tools with made-up session records: they
show what the hook prints, not what the live tool does with it.

## Not verified

- The Codex hook in a live session. No Codex session ran with it. What was checked: the hook payload and
  output schemas that Codex CLI 0.177.4 embeds (the payload has `session_id`, `transcript_path` as a string or
  null, `cwd`, `hook_event_name`; the output takes `hookSpecificOutput.additionalContext` on both events), and
  that Codex lists the installed `hooks.json` entries for both events as untrusted. Not checked: that Codex
  runs the hook after you trust it, how the warning shows on screen, that `additionalContext` reaches the
  model, that `decision: block` refuses a prompt (a block answer carries no `additionalContext`, so if Codex
  ignored it an opted-in user would see neither a refusal nor a warning), and that the payload's
  `session_id` is the id in the rollout file name (the lookup under `$CODEX_HOME/sessions` depends on it
  when `transcript_path` is null).
- The Codex model name is read from a `turn_context` record's `model` field on a best-effort basis;
  that record shape is an assumption, so a Codex model scope may not match until it is confirmed.
- Copilot CLI documents `additionalContext` for `postToolUse` and `userPromptSubmitted` and a deny only
  for `preToolUse`. It has no documented way to refuse a prompt, so `copilot` is registered without
  block. That a subagent call carries another session id in `accounting.sourceSessionId` is an
  assumption (the guard skips such a record).
- That Claude Code honours `decision: block` on a typed prompt in every version was not tested here.
- How a harness merges `additionalContext` from several hooks that answer the same event was not
  tested.
- Concurrency: two hook processes racing on one session may both print the same notice once; state
  writes are atomic but there is no lock. So the sentence about a refused project file may also come twice.
