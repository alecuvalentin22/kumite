---
name: budget
description: Record what each agent run cost, check the room left before each start, and print a cost table at each checkpoint.
---

Loaded kit: 0.1.10

# Budget

Keep a record of what each agent run cost, check the room left before each start, and print a cost table at each checkpoint. The lead follows this by hand; only `cost_table.py` computes. Standalone quick lane: the lead first makes `.kumite/lane/<branch>/cost`, writes the same lines there and checks with `--focus .kumite/lane/<branch>`, without caps.

## When to use

- Agents run for a focus folder (`handover.md`, `conduct.md`) or a standalone quick lane.

## Cost records

One line per agent run, in `cost/<unit>.cost` in the focus folder (`cost/feature.cost` for the rest). Only the lead writes them.

`unit=<u> kind=<k> role=<r> model=<m> tokens=<fig> usd=<fig> run=<id> asked=<model>`

- `unit`: a name from `units.md`; several joined by `+` for a run that serves several; `-` for none (the lead's session, a merger).
- `kind`: `implement`, `fix`, `review`, `spar`, `arbiter`, `confirm` or `other`.
- `model`: the real model, read from the run's answers. List every model the harness reported tokens for. Sort and join them with `+`. Write `unknown` if none. Never copy `asked`.
- `asked`: the name passed to the harness. `ack=<log entry>`: the number of the entry that dealt with a marked row.
- `<fig>`: a number, numbers joined by `+` (one per model, same order), `unknown`, or `pending:<estimate>` (a number or `unknown`). Tokens are whole numbers.

Lifecycle:

1. At launch, before the dispatch, write the line with `asked=`, `pending:` and the expected size the check printed.
2. When the run ends, replace `model` and each figure once. Use the harness figure whenever it showed one, but never an Agent tool notice figure (the size of the last turn). Write `unknown` only when it showed no other, or when step 3 says so.
3. A resumed run may show a running total. Record only the increase: `run_usage.py --since <last message id counted>` on a Claude Code transcript; for any other figure, dollars too, this total minus the last one shown. If it is lower, the earlier total or id is unknown, or you are not sure which kind it is, write `unknown`.
4. The lead's own session is `unit=- kind=other role=lead`, never pending. Write your own line before the hand-back table or the final report table. Later, add a line with only the increase.
5. `next.md` lists the run ids still pending. Whoever leads next completes each one when its run ends.

Figures: `python3 <kit>/tools/run_usage.py <transcript>` prints the real model and the tokens of a Claude Code run, and the tokens of a `codex exec --json` run. Not covered: an interactive session shows nothing; `claude -p --output-format json` gives the dollars in `total_cost_usd` and, with no readable transcript, the tokens per model in `modelUsage` (add `inputTokens`, `outputTokens`, `cacheReadInputTokens` and `cacheCreationInputTokens` only); plain `codex exec` prints `tokens used`; the model of a Codex run is the header's `model:` line (the wrapper must save it). With none of these write `unknown`. Never turn tokens into money with a price you were not given. An unknown figure is never counted as zero and never blocks a start.

## Before each start

A start is any launch of agent runs: implement, fix, review, spar session, arbiter, confirm. Run, once per start:

`python3 <kit>/tools/cost_table.py --headroom --focus <focus> --unit <U> --kind <K> --runs <N>`

`<kit>` is the kit root: the root folder of the installed plugin, which holds `tools/` beside `kit/`; for an `install.py` copy, which has no `tools/`, it is the root of the kit checkout that was installed from. It is never the `kit/` folder. `<N>` is the number of runs this start launches now: a spar round checks both sides together with `--runs 2`, and a later round is checked when it is launched. `--unit -` checks the total caps only. Check starts one at a time, and write each pending line before the next check.

- Exit 0 (`headroom ok` or `headroom unknown`): start. Copy the expected tokens and dollars into the pending line.
- Exit 3 (`headroom short`): refuse the start. See States.
- Exit 1: stderr names the line. Repair a bad record. A `MISMATCH` (another model ran) or `UNKNOWN` row stops starts of its kind: log it, add `ack=`. Check again. An acknowledged row never counts as proof of the model.
- Exit 2: the charter or the command is wrong. Report it to the main session.

The caps are in the charter Limits: per unit, in total, tokens and dollars, and the expected size of a run. A unit cut from a split unit gets its own caps under its own name. The parent's records stay with the parent, and the totals count both.

The check is an estimate, not a limit. Runs under way together, or with no figure, can pass a cap. No run is killed.

## States

- A refused start sets each unit it names to `budget_exhausted`. The log entry names the cap, the held and expected figures, and the state the unit left. `split.md` lists the other states.
- A refused start with `unit=-` changes no row: log it, start nothing new, write `next.md`, and ask the owner once.
- Units that depend on it stay `planned`. Other units keep moving. A spar refused between rounds waits with its answers kept.
- Check again when the owner raises a cap, and when any run of that kind ends, not only a run that was pending at the refusal.
- On exit 0 the unit returns to the state the log entry named.
- Only the owner raises a cap. The main session writes the new value and a dated Changes line in the charter. The lead never changes a cap and never splits a unit to get a new one.

## Checkpoints

Print the table at each state change in `units.md`, each hand-back and the final report:

`python3 <kit>/tools/cost_table.py --focus <focus>`

- Paste it as printed. Under a state-change table write: this lead session is not yet counted.
- The total line is always printed. A sum of known figures shows as it is, and 0 is a real figure. A figure with none known shows `unknown`. With no records it shows `unknown (no records)`.
- Copy the total line into the log entry as its budget line. It names the run ids with no token figure and with no dollar figure, each marked `pending` or `unknown`.

## Not verified

Two leads wrote cost records by an earlier text once. The harness figures above are copied from earlier text and not checked here. Nothing checks that a lead writes its own line, picks the models correctly or subtracts a resumed total right.

Kit location. The kit root is the folder that holds `kumite_models/` and `tools/`; `<kit>` in a skill means this folder.
After a plugin install, the kit root is five folders above this skill's folder (the loaded root), and the command runs from any folder:

`PYTHONPATH="${CLAUDE_SKILL_DIR}/../../../../.." python3 -m kumite_models show --harness claude-code --role <role> --project-dir <project folder>`

Kit version. The `Kit:` value is the version of the kit this session loaded: `version` in `.claude-plugin/plugin.json` in the loaded root. Never write a version whose rules you are not running. Take the first rule that fits:

1. The loaded root is below the user's plugin folder: read `installed_plugins.json` there and take every object in every list under a `plugins` key that starts with `kumite@`. Loaded root equal to one object's `installPath`: current, write `Kit: <version>`. Equal to none: stale, write `Kit: <loaded> (installed <new>)`, where `<new>` is the one version all objects give (`several` if they differ; then also ask the user); start no new chain and tell the user to restart the session; until then treat the skills and the agents this session registered as the loaded version (an open chain: `handover.md`, "Each new generation"). No object, an empty list or an unreadable registry: say so and ask the user.
2. Loaded from the project's own skills folder (an `install.py` copy): the registry is not read. Write `Kit: copy (checkout <version>)`; the kit root for commands is the kit checkout that was installed from. A copy is never called stale, and the checkout's version is never written as the `Kit:` value.
3. The loaded root is not below the user's plugin folder, is not a project copy (for example a `--plugin-dir` load from a checkout) and holds `.claude-plugin/plugin.json`: it counts as the installed kit; write `Kit: <version>`.
4. `${CLAUDE_SKILL_DIR}` was not filled in, or that folder has no `kumite_models/`: find the kit root with a search for `**/kumite_models/__main__.py` below the user's plugin folder, and use the folder two levels above that file as `PYTHONPATH`. Several matches are normal and never mean stale: use the one match that equals a registry `installPath`; if none or more than one does, ask the user which one. Write `Kit: unknown (loaded folder not known; installed <version>)`.

If the kit cannot be found or its version cannot be read, write `Kit: unknown (<reason>)`, never a guess, and ask the user where the kit is.
