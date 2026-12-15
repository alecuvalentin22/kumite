---
name: quick-lane
description: Run one bounded piece of work, where a lead briefs, an implementer works in an isolated worktree, one check runs, one review follows.
---

# Quick lane

A fast way to do bounded work: a lead briefs, an implementer works in its own isolated worktree, one check runs, one review follows.

## When to use

- The work fits a short brief with a hard list of files.
- One command can tell pass from fail.
- You want the change made and reviewed without a long session.

## Roles

- **Lead**: plans, briefs, merges. The lead never writes the change.
- **Implementer**: works in its own worktree, on the files named in its brief, and nothing else.
- **Reviewer**: read-only, and last.

The lead asks the models command which model each role uses, run from the kit root:

`python3 -m kumite_models show --harness <name> --role <role>`

Add `--project-dir <project folder>` so the project's `kumite.json` is read; without it the file is skipped.

The lead passes the printed model when it starts that agent. No model is named in this file.

## Steps

1. **Brief.** Write the task, the scope as a hard list of files, the one check command, and what done means.
2. **Implement.** The implementer works in its own worktree and stays inside the scope.
3. **Run the check.** Run the one check command from the brief and keep its output.
4. **Review.** The reviewer reads the change and the check output, and labels every finding.
5. **One fix pass.** The implementer fixes the blocker and important findings.
6. **One recheck.** Run the check again and confirm the fixes.
7. **Merge.** The lead merges once the check passes and no blocker is open.

## Review labels

Every finding is labelled `blocker`, `important` or `nit`.

- `blocker`: the change is wrong or breaks the check. It must be fixed.
- `important`: a real weakness that should be fixed in this piece of work.
- `nit`: taste or polish. Nits are listed in the review and never start a round.

The recheck covers only the blocker and important fixes.

## Rounds

At most 2 rounds per piece of work. A round is one implement-and-check pass, or one fix pass with its recheck. A piece that is not done after 2 rounds is reported as blocked, with the reason, and is not retried.

## Not for

- Work that needs judgement about design.
- A change with no way to check it.

## Not verified

This skill has not been run in a live session.

Kit location. The models command needs the kit root, the folder that holds `kumite_models/`. After a plugin install,
the kit root is five folders above this skill's folder, and the command runs from any folder:

`PYTHONPATH="${CLAUDE_SKILL_DIR}/../../../../.." python3 -m kumite_models show --harness claude-code --role <role> --project-dir <project folder>`

If `${CLAUDE_SKILL_DIR}` was not filled in, or that folder has no `kumite_models/`, find the kit root with a search for
`**/kumite_models/__main__.py` below the user's plugin folder, and use the folder two levels above that file as
`PYTHONPATH`. For a project install made with `install.py`, the kit root is the kit checkout that was installed from.
If it cannot be found, ask the user where the kit is.
