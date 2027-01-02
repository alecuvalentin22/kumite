<p align="center">
  <img src="docs/images/cover.svg" alt="kumite: a small kit for bounded agent-coding work. Plan, build, review, and a guard that warns before the context runs out." width="100%">
</p>

# <img src="docs/images/logo.svg" alt="kumite logo: three rising bars in teal, amber and red" width="40" height="40" align="absmiddle"> kumite

[![ci](https://github.com/alecuvalentin22/kumite/actions/workflows/ci.yml/badge.svg)](https://github.com/alecuvalentin22/kumite/actions/workflows/ci.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
![version 0.1.16](https://img.shields.io/badge/version-0.1.16-informational.svg)

kumite is a multi-agent workflow for AI coding agents such as Claude Code. A lead plans, an implementer writes the change in its own git worktree, and a separate reviewer does the code review before you merge. A context guard warns the agent as a long session fills its context window: the warning goes into the session, as a line that the agent reads.

It is for work where an agent changes files in a git repo and someone reviews or merges the result. Claude Code is where kumite has been used; support for GitHub Copilot CLI and Codex is experimental ([status](#status)).

Install in Claude Code:

```
claude plugin marketplace add alecuvalentin22/kumite && claude plugin install kumite@kumite
```

## Example

A shortened illustration, not a recording:

```
you          use kumite full: add a --json flag to the export command

lead         worktree: a new one, on its own branch
lead         brief: the task, the files that may change, one check, what done means
lead         check before: the check runs on the unchanged base
implementer  makes the change in its own worktree
lead         check after: the same check runs on the change
reviewer     reads the change against the brief
             VERDICT: PASS
lead         stops before push: the branch is ready, the next step is yours

guard        [fillguard] context at 100,000 tokens (Claude Code transcript, input+cache of the latest response). Consider finishing the step and starting a fresh session. Silence for this session: <command>
```

By default, the guard warns at 100,000 tokens, whatever the size of the model's context window. A reviewer can also answer `VERDICT: ISSUES`; then the findings go back for a fix.

## What you get

When the work fits:

- **A brief before the work**: the files that may change, how to verify the change, and what counts as done.
- **A review by another agent**: read-only, with labelled findings and one verdict line.
- **Separate worktrees**: each implementer works outside your own checkout, and so does the lead when you start with `use kumite`. A quick lane started by its own name keeps its log in `.kumite/` in your checkout.
- **A context guard**: a hook that adds a warning line; it refuses a prompt only if you set that limit.
- **A way to go on later**: a handover note, and for long work a focus folder with goal, log and next step.
- **Your choice of model** for the lead, the implementer, the reviewer and the researcher, who reads the public web for a documented fact. Two limits: in Claude Code the lead runs on the model of your session, and with Copilot's Auto model one model runs every role ([models](docs/models.md)).

The tools are Python standard library only.

## When to use it, and when not

Use it for work that comes in small units: each with a hard list of files, one check run before and after the change, and a review. Reviewers check how the repository already solves similar problems and flag design changes for the owner. That serves maintenance and rewrites as well as new features.

Do not use it for work that changes no file in a git repo, or for work you want in your own checkout: kumite steps aside with one line and gives no review. It also steps aside for a small job that is not risky: the work then happens in your own checkout, and one fresh reviewer checks it against your request. It is of another model family only if you allowed that; if none can run, the line says so ([small jobs](docs/small-jobs.md)). "kumite full" runs it anyway. A risky change to files (hard to undo, one that touches security or data, or one that a single reviewer could easily miss) still comes under kumite, unless you want it in your own checkout.

kumite is not a merge bot: it stops before any push, apply or deploy, and the owner merges into any other branch. It is not a CI: nothing runs on its own except the guard hook. It is not a sandbox: a read-only role is enforced only where the tool allows it, and by instruction otherwise.

It needs `python3`, `git` and a POSIX shell. The tests run in CI on Ubuntu, and by hand on macOS. Windows is not supported and not tested ([what you need](docs/reference.md#what-you-need)).

## Install for the other harnesses

Copilot CLI (plugin; installs the skills, the agents and the guard hook):

```
copilot plugin install alecuvalentin22/kumite
```

From a kit checkout, into one project (Codex without `--skills`: the guard hook, into your Codex home):

```
python3 install.py --harness copilot --target <your project>
python3 install.py --harness codex --skills --target <your project>
python3 install.py --harness codex
```

Each is a dry run; add `--apply` to write. What it does with your existing files: [install with install.py](docs/reference.md#install-with-installpy). Each harness: [docs/harnesses.md](docs/harnesses.md).

## First run

1. Install as above. The defaults are in `kit/models.default.json`. Claude Code needs no other setting; Copilot and Codex have a trust step (4 and 5).
2. In your project, run `/kumite:quick-lane` (Claude Code) and describe one bounded piece of work.
3. The lead briefs an implementer, one check runs, a reviewer answers `VERDICT: PASS` or `VERDICT: ISSUES`. Clean means the required checks and reviews passed on that commit with no known blocker or important finding open, not that none exists.
4. Copilot only: skills and hooks load only in a trusted folder (seen with `--plugin-dir` and with `.github/`; not checked for an installed plugin). Add the project to `trustedFolders` in
   `~/.copilot/config.json`, or pass `--trust-folder` for one session. The guard warns from the second tool call on.
5. Codex guard only: a hook starts as untrusted (seen in Codex CLI 0.177.4), and kumite does not change Codex's trust settings; see [docs/harnesses.md](docs/harnesses.md#codex).
6. Add `.kumite/` to your project's `.gitignore`. To choose models or guard limits, see [docs/models.md](docs/models.md) and [docs/context-guard.md](docs/context-guard.md).
7. To remove an install, take the dry run of kit 0.1.13 or later (an older one marks nothing) and delete the paths that it lists without a mark. A marked one may be your own
   file: keep a copy of it elsewhere first, and only then restore a `.kumite-bak` over it (`docs/harnesses.md`, "Uninstall"). A plugin install: run
   `claude plugin uninstall kumite@kumite` (Claude Code) or `copilot plugin uninstall kumite` (Copilot).

## What a lead can do

When the work fits, the lead picks the route, works in a new worktree on its own branch, has every change reviewed,
and stops before push, apply or deploy. When it does not fit, one line says that kumite steps aside; any change then happens in your own checkout. You can also start one skill by name, for example `/kumite:quick-lane` in Claude Code.

| Skill | When to use it |
|---|---|
| `kumite` | a task that changes files; it picks the route for you |
| `quick-lane` | one small change with one check |
| `split` | more work than one short brief can hold |
| `conduct` | two or more independent units, run in parallel under a cap |
| `integrate` | reviewed units to merge together |
| `spar` | a risky change: two reviewers from two model families |
| `handover` | a session fills up, or work spans sessions |
| `move` | a pause, a new chat, or a newer kumite in this chat |
| `correct` | a repeated mistake that a script or test can detect |
| `arbiter` | two reviewers left a serious problem open; a third agent sorts what is open |
| `budget` | what each agent run of a feature cost |
| `oversee` | two or more features at once, one lead each |
| `walkthrough` | reading a change step by step |

These are written skills that the lead follows. No command enforces or checks them. What each one gives, the tools and the pictures: [docs/reference.md](docs/reference.md#what-a-lead-can-do).

## Pause, go on, update

- `kumite pause`: the session stops, reads by hand what is open, and gives you one line to type later, in a new chat too.
- A newer kumite is installed: restart, or in Claude Code type `/reload-plugins`, then `use kumite`, while no agent runs and no chain is open on the old version.
- Automatic updates in Claude Code are off for kumite until you turn them on, once: `/plugin`, Marketplaces, `kumite`,
  turn on auto-update. New files load at the next start or by `/reload-plugins`.
  A running chat keeps the version it loaded; [docs/move.md](docs/move.md) says how to go to the new one.

No tool looks at an open pause. What is read and what is not promised: [docs/move.md](docs/move.md).

## Agora is optional

kumite never installs Agora and never needs it. Without it the focus folders, the portfolio and the chat do the work: less comfortable, not less safe. The files are always the record.

If you use [Agora (Data Olympus)](https://github.com/knaisoma/data-olympus), a separate project, `oversee` can send hand-overs, questions and alerts through it. Tried: data-olympus 0.13.0rc14, and a few calls on data-olympus 0.13.0rc19 ([docs/oversee.md](docs/oversee.md)).

## Status

- **Claude Code** is where kumite has been used. Not every skill has run live, and the recorded runs used earlier texts.
- **Copilot CLI** is experimental: it was seen live only in prompt mode, not in an interactive session, and the guard can only warn there.
- **Codex** is experimental, also as the lead with no Claude: [what was tried](docs/not-verified.md#codex-as-the-lead). Its guard hook ran in no session.
- **Cost**: one live run on 2026-12-23 built two features of 13 and 24 lines with a focus folder and one lead each, for about 9.45 dollars at that day's list prices ([details](docs/reference.md#what-one-live-run-cost)). A [small job](docs/small-jobs.md) steps aside; for two small changes use one quick lane.
- What ran live, and what nobody checks: [docs/not-verified.md](docs/not-verified.md).

## Documentation

Start at [docs/parts.md](docs/parts.md): it lists every part and the page that explains it. The details of this page are in [docs/reference.md](docs/reference.md).

Other pages: [small jobs](docs/small-jobs.md), [quick lane](docs/quick-lane.md), [oversee](docs/oversee.md), [walkthrough](docs/walkthrough.md), [models](docs/models.md), [context guard](docs/context-guard.md), [harnesses](docs/harnesses.md), [repo word](docs/repo-word.md), [review rounds](docs/review-rounds.md), [gate inputs](docs/gate-inputs.md), [run ends](docs/run-ends.md).

## Report a bug

Open an issue on GitHub and pick a form:

- Bug report: something in the kit did not work as written.
- Skill feedback: a skill's text was unclear or gave a poor result.
- Feature request: something the kit should do.

For a bug, first run `python3 tools/report.py` (add `--skill <name>` for one skill). It drafts the report on your machine: the kit version, the Python version, the operating system and each harness version. It posts nothing, so paste the text into the form yourself.

Attach the steps that show the problem and a few lines of output. Read the draft first and take out secrets, tokens and private paths. A security problem does not go in a public issue; see [SECURITY.md](SECURITY.md).

## Support

| Tool | Reader | Hook wiring | Can block | Level for v0.1 |
|---|---|---|---|---|
| Claude Code | yes | `harnesses/claude-code/hooks.json` | yes, on prompt events | supported once the plugin check passes |
| Copilot CLI | yes | project install: `harnesses/copilot/hooks.json`; plugin: `harnesses/copilot/plugin-hooks.json` | no | experimental |
| Codex | yes | `harnesses/codex/hooks.json` | yes, on prompt events, opt-in | experimental |

What "experimental" means is under Status and in [docs/harnesses.md](docs/harnesses.md).

## Credits

kumite was written from scratch from the author's earlier private tooling.

- `/correct`: adapted from the pstack `/correct` skill (MIT; source repository backnotprop/pstack). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- Inspired by `claudex-loop` (ideas only).
- Inspired by `fable-foreman` (ideas only).
- Inspired by `poshan0126/cnp-review` (ideas only; no text used): the reviewer's first three questions and its dismissal rule.
- Inspired by `agent-cleanup` (MIT; ideas only, no code): the clean-up after a merge, with a scan, classes, one confirmation and a check again before each delete.

## Licence

MIT. See [LICENSE](LICENSE).
