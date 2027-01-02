# Using the quick lane

The quick lane is for bounded work: a lead briefs, an implementer works, one check
runs, one review follows. The skill text is `kit/skills/quick-lane.md`.

## Roles

- **Lead**: plans, briefs, merges. Never writes the change.
- **Implementer**: works in its own worktree on the files in its brief and nothing else.
- **Reviewer**: read-only, last.

Ask the models command which model each role uses, from the kit root (the folder that holds `kumite_models/`;
after a Claude Code plugin install it is five folders above the skill's own folder, and the composed skill gives
the exact command with `PYTHONPATH`):

```
python3 -m kumite_models show --harness <name> --role <role>
```

Add `--project-dir <project folder>` so the project's `kumite.json` is read; without it the
`kumite.json` of the folder that you run the command in is read, if there is one.

Pass the printed value when you start that role (`docs/models.md`).

## Worked example

1. The lead writes a brief like `examples/lane-brief.md`: the task, a hard list of files, one check
   command, and what done means. It holds the request word for word, or its path, and lists each place where it departs
   from it. A change that is hard to undo or touches security, data or production: a reader of another model family compares
   the two before any code; with only one family, the single reviewer or the owner does (`docs/review-rounds.md`, part 5). The brief lists what is promised, with a test for each entry, and what is not
   (`docs/review-rounds.md`, "The promise").
2. The lead asks the models command for the implementer's model and starts the implementer in a new
   worktree with the brief.
3. The implementer edits only the listed files, runs the one check and reports its exact result. For each behaviour the change adds, it also shows one plausible wrong version failing a new test, in a scratch copy (a text-only unit is exempt).
4. The lead asks for the reviewer's model and starts the reviewer with the change, the brief, the request and that list. Against the request, an unlisted departure or uncovered requirement is `important`. For a change that is applied or deployed, the brief names the CI and deploy files that apply it, or the search that shows there are none; the reviewer asks which paths apply it to the same target, and a brief with neither is an `important` finding.
5. The reviewer answers with findings, including how the repo already does the same thing, and one last line, `VERDICT: PASS` or `VERDICT: ISSUES`.
6. If there are blocker or important findings, the implementer gets a fix pass, then a recheck by a reviewer.
7. The target is set by the merge rule in `kit/skills/conduct.md`; under kumite, by step 6 of `kit/skills/kumite.md`.

## Runs of the check

- A test run counts once. Repeats are only for a test whose result depends on time, order or parallel work, and their number
  is written down before the first run.
- The run on each interpreter and the runs that the repo's own gate asks for are no repeats.
- A red run is looked at before any new run. A test that is red once and green once on the same code is a
  finding, never a pass by repeating.
- The brief names the interpreter by its full path, for example `/usr/local/bin/python3.14`, and says that programs which the
  check starts use the same one.

## Labels

Every finding is labelled:

- `blocker`: the change must not merge.
- `important`: should be fixed before merge.
- `nit`: listed, never starts a round.

`PASS` only with no blocker or important finding. The recheck covers only the blocker and important fixes
and the readers of what they changed; all is read again only if the design changed.

## Rounds

While a real blocker or important finding is open and can be fixed, the lead adds a round with one log line
and no owner question. First, when three complete readings bring the open findings no lower, or three in a row fault one
module's design, whoever the charter names, if its words cover this choice, else the owner, chooses:
go on, smaller or later (`docs/review-rounds.md`). In the review rounds a piece is blocked, with the reason, only for no
progress, a finding that cannot be fixed inside the brief, a check that fails for a reason outside the unit, or
a review that nobody gave: a reviewer declined or was stopped by a safeguard, and the other permitted model gave no answer;
`kit/skills/conduct.md` and `kit/skills/oversee.md` name other reasons to block. At a token, dollar or
time cap of the charter it stops with its findings open and the owner is asked. A class of finding that
comes back a second time gets a design question, not another case fix, and both reviewers
read the new design before tests or texts are built on it. One spar has at most 2 rounds.
An `accepted-residual` needs the owner's recorded word; the verdict stays `ISSUES`, the finding open, the merge the owner's.

## A pause, a new chat, a newer kumite

Type `kumite pause` to stop and go on later, in a new chat too; a quick lane started by its own name is not paused: the
session names its log. When a newer kumite is installed while the chat runs, restart, or in Claude Code
type `/reload-plugins` and then `use kumite`, while no agent runs and no chain is open on the old version.
What the session reads by hand for this, and what is not promised: `docs/move.md`.

## Not verified

The quick-lane text was used in one live run, on 2026-12-23 (once, on one harness, without Agora), by two leads: implementers, reviews, a fix pass and merges into the lead's branch. That run did not exercise an accepted residual, the apply paths or a spar. Which of the revised steps, the rounds rule, the wrong-version proof and the repo-pattern question it exercised was not checked.
