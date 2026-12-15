# Models

Every model choice is a setting. The reader prints the model for one role on one tool:

```
python3 -m kumite_models show --harness <name> --role <role> [--user-config FILE] [--project-dir DIR]
```

Run it with the kit root as the working directory, and add `--project-dir <project folder>` so the
project's `kumite.json` is read. Roles are `lead`, `implementer` and `reviewer`.

## Defaults

| role | default |
|---|---|
| lead | opus |
| implementer | sonnet |
| reviewer | fable |

The copilot lead default is the `harness_roles` entry in `kit/models.default.json`, which replaces the lead
value above when the harness is `copilot`.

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
Anything else is refused with one line on standard error naming the file and the key, and exit code 2.

## Not verified

That a skill-started agent accepts a model chosen at spawn time.
