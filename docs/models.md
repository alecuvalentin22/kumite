# Models

Every model choice is a setting. The reader prints the model for one role on one tool:

```
python3 -m kumite_models show --harness <name> --role <role> [--user-config FILE] [--project-dir DIR]
```

Run it with the kit root as the working directory, and add `--project-dir <project folder>` so the
project's `kumite.json` is read. Roles are `lead`, `implementer`, `reviewer` and `researcher`.

Standard output holds the model name alone. On standard error the command prints `command kit <version>`: the kit that
the command itself runs from, read from its own `.claude-plugin/plugin.json`, or `command kit unknown` if that cannot be
read. It is not the version of the kit that a session loaded. It never changes the exit code.

## Defaults

| role | default |
|---|---|
| lead | opus |
| implementer | sonnet |
| reviewer | fable |
| researcher | sonnet |

The copilot lead default is the `harness_roles` entry in `kit/models.default.json`, which replaces the lead
value above when the harness is `copilot`.

A model can decline a review: in one test (2026-12-24, a made-up agent configuration with planted faults) the
provider's safeguard stopped `claude-fable-5-2` in 6 of 6 reviews of the change, while it answered all 4 reviews of
versions with no planted fault. The lead then gives the unchanged brief to another permitted model, or the unit is
`blocked` (`kit/skills/quick-lane.md`, "Review labels").

## Layers

From lowest to highest; a later layer overrides an earlier one:

1. the built-in roles, then the built-in entry for the harness (the harness entry wins inside one layer);
2. the user file `roles`, then the project file `roles`;
3. the user file `harness_roles` for the harness, then the project file `harness_roles` for the harness;
4. the environment: `KUMITE_MODEL_<ROLE>`, then `KUMITE_MODEL_<ROLE>_<HARNESS>`. Role and harness are
   upper-cased and `-` becomes `_`, for example `KUMITE_MODEL_REVIEWER_CLAUDE_CODE`. An empty value is
   ignored.

Aliases: the `aliases` tables of the user file and the project file are merged (the project wins). If the
resolved value is a key of that table it is replaced by the table's value, once, with no chains.

## Files

The user file path comes from `--user-config`, else from `KUMITE_MODELS_CONFIG`, else there is none. (The guard has its own variable, `KUMITE_USER_CONFIG`, for a file in a different format; the two are never shared.) No default
location is read. The project file is `kumite.json` in `--project-dir` (default: the current directory, which is the
kit root when you run the command there, so pass `--project-dir <project folder>`) and is optional.

```json
{
  "version": 1,
  "roles": {"reviewer": "my-reviewer-model"},
  "harness_roles": {"copilot": {"lead": "my-lead-model"}},
  "aliases": {"my-reviewer-model": "full-model-name"}
}
```

Only `version` (which must be 1), `roles`, `harness_roles` and `aliases` are allowed at the top level.
Anything else is refused with one line on standard error (after the `command kit` line) naming the file and the key, and exit code 2.

## Cost mode

Cost mode makes the reviewer cheaper and leaves the lead as it is. On Claude Code the snippet below keeps the
implementer on its default (`sonnet`, already the shipped default in `kit/models.default.json`) and makes only
the reviewer cheaper; it adds no new model. On Copilot it sets both roles. It is an ad hoc setting, not a preset: the reader knows no `preset` key and no fifth role, and refuses both
with exit code 2. Merge these keys into the project's `kumite.json`. If the file already exists, add the
keys to it; do not replace it, or a `lead` or other value set there is lost. For example, a file that had
`"roles": {"lead": "my-lead"}` becomes `"roles": {"lead": "my-lead", "implementer": "sonnet", "reviewer": "sonnet"}`.
The snippet:

```json
{
  "version": 1,
  "roles": {"implementer": "sonnet", "reviewer": "sonnet"},
  "harness_roles": {"copilot": {"implementer": "claude-sonnet-5.5", "reviewer": "claude-sonnet-5.5"}}
}
```

It resolves as written for Claude Code and Copilot; whether Copilot knows the id is not verified. For Codex it is not enough: see the Codex item below.
`python3 -m kumite_models show --harness <name> --role reviewer --project-dir <project folder>` shows what
kumite resolves, not what the tool runs. The id `claude-sonnet-5.5` is not verified against Copilot.

**Optional final reviewer.** There is no `final-reviewer` role. When a change is ready to merge, the lead
asks for one more review of the final commit, with the same brief, on `opus` (Claude Code) or a strong id
of the tool in use. The lead names that model by hand. It is an extra check: it adds findings, and it
never replaces a review the work already needs. If the change also needs a spar, the spar's two passes
must be on that same final commit.

Per tool:

- **Claude Code.** The lead is the main session; kumite cannot set its model (use `claude --model` or
  `/model`). The Agent tool seen on 2026-12-22 takes only an alias at spawn (`sonnet`, `opus`, `haiku`,
  `fable`), not a full model id, so keep aliases in `roles`; a later version may differ. The kit's agent
  files carry no `model:` line, so an agent started with no model runs the main session's model, unless a
  default subagent model is set for the session.
- **Copilot.** One login can offer models from several vendors. This mixed-vendor example is not a cost
  setting; it shows two vendors in one login (both ids not verified against Copilot):

  ```json
  {"version": 1, "harness_roles": {"copilot": {"implementer": "claude-opus-5.5", "reviewer": "gpt-6.3-astra"}}}
  ```

  GitHub's pages, read on 2026-12-22: for a custom agent, "model: Model to use when this custom agent
  executes. If unset, inherits the default model." The CLI reference says "An explicit --model takes
  precedence over a custom agent's model unless the agent sets model-policy: required" (the same page's property table names the field `modelPolicy`, and the page spells it `modelPolicy: "required"` elsewhere; use that), "When unset,
  inherits the outer agent's model", and "When the session model is set to Auto (server-selected),
  subagents always inherit the resolved session model regardless of this field." So with the CLI's Auto
  model one model runs every role, whatever the agent files say; set the session model first. The CLI reference also says "A declared model or effort that can't be honored falls back to the session's value instead of failing the dispatch" unless the agent declares `modelPolicy: "required"`, so two roles can run on one model even with Auto off. A separate
  `copilot --model <id>` session per role sets the model for that whole session. Not tested here.
  A read-only role is not started that way (`kit/skills/spar.md`, "Roles").
- **Codex.** Codex as the lead is EXPERIMENTAL: what was tried stands in `docs/not-verified.md`, "Codex as the lead". The `roles` values above are Claude Code aliases, which Codex does not take. The defaults for Codex stand in
  `harness_roles.codex` of `kit/models.default.json`: `gpt-6.3-astra` for the lead and the reviewer, `gpt-6.2-sol` for the implementer and the
  researcher (which is not started on Codex). `codex debug models` of Codex CLI 0.180.0 listed both ids on 2027-01-02; another version or account may offer
  others. Change them with `harness_roles.codex` in your own file, or `KUMITE_MODEL_<ROLE>_CODEX`. A role under `roles` in
  your own file wins over these defaults: with a Claude name there, set `harness_roles.codex` too. The lead's model is the one of the session that you
  start. Else start each role with `codex exec -m <id>`; a read-only role also gets the settings that
  `kit/skills/spar.md`, "Roles", names. It needs `-c 'approval_policy="never"'` too (`docs/harnesses.md`, "Codex"). The whole commands for a Codex
  lead stand in `harnesses/codex/lead.md`. The command prints no Claude id for Codex: for
  Claude as the second family you name it.

Not verified: that any tool runs the model named here. Where a tool shows the model in use, check it.

## Second family

Measured in one trial: each review, from either family, used roughly 65k-92k tokens, so the second family cost about as much as a strong single reviewer. Its value was coverage, not lower cost.

## Not verified

That a skill-started agent accepts a model chosen at spawn time.
