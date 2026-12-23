---
name: quick-lane
description: Run one bounded piece of work, where a lead briefs, an implementer works in an isolated worktree, one check runs, one review follows.
---

Loaded kit: 0.1.10

# Quick lane

A fast way to do bounded work: a lead briefs, an implementer works in its own isolated worktree, one check runs, one review follows.

## When to use

- The work fits a short brief with a hard list of files.
- One command can tell pass from fail.

## Roles

- **Lead**: plans, briefs, merges. The lead never writes the change.
- **Implementer**: works in its own worktree, on the files named in its brief, and nothing else.
- **Reviewer**: read-only, and last.

Run the lane in the current session or an interactive one the user starts: a headless `claude -p` lead started from another Claude Code session can be refused by its auto mode.

The lead asks the models command which model each role uses, run from the kit root, the one the harness text at the end of this skill names (a kit path with a version number from a brief, a note or an earlier session is never used). The kit version is `version` in the manifest that text names; if it cannot be read, write `Kit: unknown (<reason>)`, never a guess:

`python3 -m kumite_models show --harness <name> --role <role>`

Add `--project-dir <project folder>` so the project's `kumite.json` is read; without it the file is skipped.

The lead passes the printed model when it starts that agent. A model the owner or the repo's rules pin for a role wins; pass the pin and log the override. No model is named in this file. **Loaded kit.** Before any use of the version (`Kit changed:` too), before a dispatch and before each new unit, compare the `Loaded kit:` lines of the skills you loaded yourself in this session with each other, and with the manifest in the loaded root, if known. Any difference means an update in place under a running session: stale, `Kit:` becomes `<oldest line> (installed <manifest>)`, no new chain starts, and the user restarts. When you first read a skill, log its line with your generation (`start.md` until the log exists, copied into entry 1; then new entries); from then on compare only your generation's logged lines. A restarted or replacing lead takes a new generation first. With `copy` or `unknown` compare nothing (only take an answer's line off) and say so. A command-line agent that got the role text from the lead has no line: exempt. A harness that reads `kit/` directly gets a version only from `kumite_models show`.

## Steps

1. **Brief.** Write the task, the scope as a hard list of files (it names the generated files and the command that writes them), the one check command (a skill-text unit is a spec unit: `review`, `split.md`), what done means, the worktree path, the base sha and the path of the agent's record (`<worktree>/.kumite/intents-<unit>-<run>.md`, see `kit/agents/implementer.md`, "Intent lines"), and the line `Kit: <value>` (the kit version, see "Roles"). Unless the unit is text-only, include step 4's wrong-version rule, ask for its list and output, and name the scratch copy `<worktree>/.kumite/scratch/`, deleted at the end. Mark each line that is a hard requirement with `must`; any other line is a preference. The check uses absolute paths and does not depend on `HOME`. Name the files known to hold secret literals and give a read command that shows only key names and line numbers; a rule alone does not stop a plain read from printing a value. List the commands someone will run after the merge (apply, deploy, migration, rollout steps), and the CI and deploy files that apply the change or the search that shows there are none, as part of the change. A brief that departs from how the repo already does the same thing cites the owner's decision; with none, ask first. A known weakness of the pattern is a reason to ask, not to decide.
2. **Worktree and baseline.** The lead makes the implementer's worktree itself, beside the project checkout (a sibling folder, never inside it, as kumite's lead worktree): `git worktree add <path> -b <branch> <base sha>` (a resumed branch: `git worktree add <path> <branch>`, brought onto the new base sha as `split.md` says; its baseline runs in a fresh checkout of that base sha; for one reused after a `restart` ruling with no `git worktree add` once the old agent has ended (`oversee.md`), the existing worktree is used as it is), and names the path in the brief. Do not rely on a tool's own worktree option: with extra folders attached it can cut the worktree from another repository. Before the implementer starts, run the check on the unchanged base. It must fail for the reason the change will fix, or show no difference where none is expected. For a fix pass the baseline is the reviewed head being fixed, not the original base: the new or changed tests run on that head first and must fail for the reason the fix addresses. If the check is not deterministic (generated keys, timestamps, random ids), make it stable or mask those parts before comparing.
3. **Implement.** The implementer runs in its own worktree, under the harness's normal permissions, and stays inside the scope. If the only way to start a confined implementer uses a tool or folder the owner forbids, the lead stops and asks; it never works around the rule.
4. **Run the check.** Run the one check command from the brief and keep its output. Check output, diffs and reports never print secret values, generated throwaway ones included; mask them before printing. For each behaviour the change adds (a call, a comparison, a count, a branch), the implementer makes one plausible wrong version of that behaviour alone in a scratch copy, shows a new test failing on its assertion (a syntax or import error does not count), and restores it. A behaviour no test catches is listed. The reviewer reads the list and the output and names any behaviour missing from it. A text-only unit is exempt.
   If the implementer cannot run the check or commit because its tool is denied, do not retry the call unchanged. Only if the deny is the implementer agent's own tool list, and the lead's own permissions allow it, the lead runs the check, reads `git status`, and commits the implementer's files unchanged on the unit branch, staging only the files in the brief's scope by explicit path; anything else in the worktree is reported, never committed. The lead logs who did what. If the harness, an organization policy or the owner denied it, or in any other case, it stops and asks; it never takes over.
5. **Review.** If the project has a merge gate that accepts only certain reviewers or models, read its config first and brief to match; never run a review the gate will refuse. The lead gives the reviewer the change, the brief, the check output and step 4's list and output. The reviewer reviews the post-merge commands as well as the diff, and labels every finding. The lead's review brief asks it, in so many words, whether the check proves what done means (a check that cannot fail on the bad case is `important`) and whether every `must` line is met (a miss is a `blocker`).
6. **Fix pass.** The implementer fixes the blocker and important findings. Before the fix pass the lead asks the owner about any fix that would move the change further from the pattern, and about a pattern finding whose fix breaks a `must` or the file list. An implementer who meets such a fix in its brief stops and says so.
7. **Recheck.** Run the check again. After a fix, the recheck is a review of the fixed commit by a reviewer; the implementer never confirms its own fix.
8. **Merge.** The target is set by the merge rule in `conduct.md`. Merging into the lead's own branch needs no approval, except with an accepted residual ("Rounds"). Merging into any other branch needs the task to ask for that merge in words; naming a branch is not asking. The default branch is never merged into unless the task asks for exactly that. Merge with `git merge --ff-only <reviewed sha>`, run in the checkout that holds the target branch, under an Intent that names that sha (`conduct.md`). If the target moved and a fast-forward is not possible, the merge result is a new commit: it needs the check and a review before it lands (a spec unit: a review of the rebased text only, no check). A finding in a merge commit goes to the unit being merged. A merge needs a valid `VERDICT: PASS` on the exact commit being merged, the check passing on it (a spec unit has no check: `split.md`), and no blocker or important finding open; the one exception is an `accepted-residual` ("Rounds"), which still needs a finished review. Output of the reviewed commit that the lead supplies counts as checked. A review is unfinished, never a pass, while it leaves undone, however it says so, a check that the brief or the kit asks of it: the lead supplies the fact, logs it and asks for the review again, once per review. Any other `could not check` line is a note.

The lead writes the lines of `conduct.md`, "Around every action", for each action of the lane. With no focus folder it keeps `log.md` and `intents/` in `.kumite/lane/<branch>/` in the project checkout, never committed (its first entry holds `- Kit: <value>`); an untracked `.kumite/` then shows in that checkout's `git status`. There `<project checkout>/.kumite/lane/<branch>/` takes the focus folder's place in the compare, with the stamp `<project checkout>/.kumite/lane/<branch>/intents/<n>.stamp`, `<project checkout>` being that checkout's absolute path, so the compare does not depend on the shell's working directory. For an agent's record the lead also follows `conduct.md`: before the dispatch it checks that the record does not exist yet ("Launch" step 3), and when the agent ends it copies the record in masked ("While units run"). Record each agent run's cost figure in its report, and the sum in the log (the lane's own log with no focus folder) and in the report to the user (`conduct.md`, Budget line).

## Review labels

Every finding is labelled `blocker`, `important` or `nit`; the meanings are in `kit/agents/reviewer.md`, "Answer format". Nits are listed in the review and never start a round. The recheck covers only the blocker and important fixes.

A verdict fails closed. An answer with no verdict line, two verdict lines, or `VERDICT: PASS` next to a blocker or important finding is invalid: it counts as not passed, and the review is asked again.

## Fix rounds

- Number every blocker and important finding once. The fix brief starts with the open findings: number, file, the reviewer's words, and what would close it.
- The implementer answers each number: changed, or rebutted with a pointer to the evidence. Only a reviewer closes a finding; the implementer never does.
- Before the recheck, compare the tree with the one last reviewed. If nothing changed and no finding was answered, stop: the piece is blocked, no progress.

## Rounds

A round is one implement or fix pass with its check, and the review of that result. Asking a reviewer again after it named something it could not check, with the missing facts supplied, is not a new round. While a real blocker or important finding is open and can be fixed, the lead adds a round, a confirm or a chain review with one log line and no owner question. A nit never adds one. A review cut off by a hand-back, the 8th too, counts and is logged "no result"; the chain goes on while a fixable real finding is open or that review has no result. No hand fix takes the place of a review. In the review rounds a piece is `blocked`, with the reason, only for no progress (an unchanged tree with no finding answered), a finding that cannot be fixed inside the brief, or a check that fails for a reason outside the unit. `conduct.md` and `oversee.md` block for their own reasons (a second agent failure, a stall sign, an orphaned or stopped unit). Splitting a unit is the lead's choice, never an automatic stop. The token, dollar and time caps of the charter stay: when one is reached, the unit stops with its findings open and the owner is asked. The chain keeps one count of its reviews in `log.md`, which shows the cost and stops nothing by itself. One spar has at most 2 rounds and 6 sessions; an extension is a new spar or a confirm. When every open blocker or important finding is `synthetic`, the lead may stop adding rounds and list them; they stay open, so it asks the owner for `accepted-residual`. A missing reach counts as `reachable` and does not void the answer; the strongest reach that any review gave a finding counts. The order is `observed`, `reachable`, `synthetic`, strongest first.

**Recurring class.** Two findings are the same class when one rule sentence, and one search or test for it, would have found both, and the first was already marked fixed. The same file, label or symptom alone is not enough. A finding that only says a test is missing or weak, while the code is right, never counts for this rule. The lead writes the sentence and the search in the log. If unsure, it asks the reviewer in the next review and treats them as the same until answered. Returns are counted per chain, over reviews, gates and confirms. On the first return the fix brief sweeps the whole change for the class and lists every place. On the second return there are no more case fixes: the lead opens a design question, to change the design so the class cannot occur or to narrow what is promised (the owner's decision); the round is still extended, and it applies that answer. This rule never closes a finding and never merges with one open.

**Accepted residual.** Only the owner's recorded word (who, when, which finding numbers, which sha) sets `accepted-residual`, never a lead or a reviewer. The question to the owner names a blocker that lets something unsafe pass as exactly that. The check must pass. The verdict stays `ISSUES` and a spar stays `merge: no`; the merge is the owner's, and the lead runs it only if that word asks for it. It covers only the named findings on that sha; a new commit, an integration commit too, needs a new word. The word is quoted in a log entry. The accepted findings stay in the unit's row and in the final report. The lead asks for the word at a cap, at a block or under the `synthetic` rule; an unfinished review or spar cannot be accepted.

## Not for

- Work that needs judgement about design.
- A change with no way to check it.

## Not verified

Nothing enforces the round rule, the recurring class rule, the merge gate or the reviewer's read-only rule. The revised steps, fix rounds, verdict rule, fix-pass baseline and implementer-start rule have not been run live.

Kit location. The kit root is the folder that holds `kumite_models/` and `tools/`; `<kit>` in a skill means this folder.
After a plugin install, the kit root is five folders above this skill's folder (the loaded root), and the command runs from any folder:

`PYTHONPATH="${CLAUDE_SKILL_DIR}/../../../../.." python3 -m kumite_models show --harness claude-code --role <role> --project-dir <project folder>`

Kit version. The `Kit:` value is the version of the kit this session loaded: `version` in `.claude-plugin/plugin.json` in the loaded root. Never write a version whose rules you are not running. Take the first rule that fits:

1. The loaded root is below the user's plugin folder: read `installed_plugins.json` there and take every object in every list under a `plugins` key that starts with `kumite@`. Loaded root equal to one object's `installPath`: current, write `Kit: <version>`. Equal to none: stale, write `Kit: <loaded> (installed <new>)`, where `<new>` is the one version all objects give (`several` if they differ; then also ask the user); start no new chain and tell the user to restart the session; until then treat the skills and the agents this session registered as the loaded version (an open chain: `handover.md`, "Each new generation"). No object, an empty list or an unreadable registry: say so and ask the user.
2. Loaded from the project's own skills folder (an `install.py` copy): the registry is not read. Write `Kit: copy (checkout <version>)`; the kit root for commands is the kit checkout that was installed from. A copy is never called stale, and the checkout's version is never written as the `Kit:` value.
3. The loaded root is not below the user's plugin folder, is not a project copy (for example a `--plugin-dir` load from a checkout) and holds `.claude-plugin/plugin.json`: it counts as the installed kit; write `Kit: <version>`.
4. `${CLAUDE_SKILL_DIR}` was not filled in, or that folder has no `kumite_models/`: find the kit root with a search for `**/kumite_models/__main__.py` below the user's plugin folder, and use the folder two levels above that file as `PYTHONPATH`. Several matches are normal and never mean stale: use the one match that equals a registry `installPath`; if none or more than one does, ask the user which one. Write `Kit: unknown (loaded folder not known; installed <version>)`.

If the kit cannot be found or its version cannot be read, write `Kit: unknown (<reason>)`, never a guess, and ask the user where the kit is.
