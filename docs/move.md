# Pause, go on, and a newer kumite in this chat

`kit/skills/move.md` points here. A session reads this page before a pause and before it goes on from one.
No tool looks at an open pause: a person or the session reads by hand. The files named without a folder are in
`kit/skills/`; `<kit>` is the folder that holds `kit/` and `tools/`. Agora is not needed for any step here.

| You want | You type | You get back |
|---|---|---|
| the installed newer kumite in this chat (Claude Code only) | `/reload-plugins`, then `use kumite` | `kumite <new> is loaded, in the place of <old>; next: <step>` |
| a pause, or a new chat | `kumite pause` | `paused, read by hand and by no tool. To go on, in a new chat too: use kumite, go on from <start file>` |
| to go on in the new chat | the line that the pause gave you | `kumite goes on from <date>: <n> features as recorded; next: <step>`, or `<k> differences: ...` |

Changes in your own checkout that are not committed are not taken over: kumite does not touch them.

## Pause

1. Nothing new starts.
2. The session waits for the agents, also for those that save their own answer. You may say `now`: then each is ended and
   logged as `interrupted:`. What an implementer left in its worktree is then committed on its branch as
   `unfinished: <what>`, and logged as found and not reviewed.
3. The session shows that its own runs are gone: `python3 <kit>/tools/run_limited.py --left` (`--left --help` has the form).
4. The rows of the stopped units become `blocked (stopped)`.
5. The leads hand back and are stopped (`oversee.md`, "Start or replace a lead").
6. The session reads the list below by hand. Each thing found is settled first, or it is written into the start file under
   `Open`, with what the next session does about it. What was not read is written under `Not read`.
7. It writes the start file and answers with the line in the table.

## The list to read by hand

For the folder of each feature and for `.kumite/focus/main/`:

- a. `next.md`: the part `Running agents` and each `- Wait:` line.
- b. `log.md`: an Intent with no Result after it. The log of a quick lane, `.kumite/lane/<branch>/log.md` in the project
  checkout, is read in the same way.
- c. `units.md`: a row in state `planned (dispatching)`, `blocked (orphaned)`, `running` or `review`.
- d. `git worktree list` of each repository, and `git status` in each worktree that it lists: changed or untracked files
  outside `.kumite/`. A worktree that is missing or cannot be read is written down as that.
- e. `log.md` and `inbox.md`: a registered run with no exit file.
- f. The portfolio: a row in state `starting`, `running`, `paused` or `halted`, its `lead` cell, and the last stop line of
  that lead.
- g. What no file lists in one place: worktrees and paths named only in briefs, log lines and the charter; temporary paths
  in the next steps; repositories that nobody named; agents and background commands in the task list of this chat.

## The start file

The session writes it as `.kumite/focus/main/start-<date>-<time>.md`, also when there is no portfolio. With no
portfolio, `.kumite/focus/main/` lies in the lead's own worktree (`kumite.md`, "Focus folder"). The line that you type later
holds the full path of the start file. The session never writes over a file: if the name is taken, it takes a later time.
The form:

```
# Start file

Date: <YYYY-MM-DD HH:MM, from `date`>
Kit: <value>
Portfolio: <path, or none>

## Folders
- <path of the focus folder> | log.md: <line count> lines, sha256 <sha256>

## Worktrees
- <path> | <branch> | <head> | <what `git status` showed, missing, or cannot be read>

## Open
- <what was found> | next session: <what it does about it>

## Not read
- <what was not read, and why>

Read by hand on <date>, by no tool.
To go on, type: use kumite, go on from <full path of this file>
```

With nothing to list, `Open` and `Not read` say `none found by hand`.

## Go on

1. The session reads the start file and the same list again, and compares by hand.
2. For each `log.md`, the first lines, as many as recorded, must have the recorded sha256:
   `head -n <count> log.md | shasum -a 256`. If one has another, the session says `edited: <path>`, starts nothing and asks.
3. Every other difference is logged and counted in the answer.
4. A go for a gate or a merge that was given only in the old chat is asked for again. What the charter records stands.
5. The session answers with the line in the table.
6. Each stopped unit goes on by "restart" (`oversee.md`, "Rulings and stops"). Leads start by "Start or replace a lead"
   (`oversee.md`).

## A newer kumite in this chat

This way is for Claude Code only. Copilot and Codex have no reload: there you restart.

1. The new version must be installed first: by the plugin menu, by automatic updates, or by `claude plugin update`, which
   itself asks for a restart.
2. Use this way only while no agent runs and no chain is open on the old version. Else pause and go on in a new chat, or
   the session logs `Kit kept:` until the chain ends (`handover.md`, "Each new generation").
3. Type `/reload-plugins`, then `use kumite`. The reload changes the skills, the agents and the hooks of this chat. It does
   not change what the chat has read: the session reads each skill again when its step comes.
4. The `Loaded kit:` lines of both versions then stand in the chat. So the session takes a new generation and logs
   `Kit changed: <old> -> <new>`. Only lines of the new generation count.
5. If the loaded root is then still not the installed one, pause and go on in a new chat.

## Examples

A pause with one thing left open. You type `kumite pause`. In the start file:

```
## Open
- unit U3 of `search`: `blocked (stopped)`, branch search-U3 has a commit `unfinished: parser` | next session: read that commit, then restart U3
```

The answer: `paused, read by hand and by no tool. To go on, in a new chat too: use kumite, go on from /work/shop-lead/.kumite/focus/main/start-2026-12-29-1810.md`

In the new chat you type `use kumite, go on from /work/shop-lead/.kumite/focus/main/start-2026-12-29-1810.md`. One of these comes back:

- `kumite goes on from 2026-12-29: 2 features as recorded; next: restart U3`
- `2 differences: the head of search-U3 is another one than recorded; a worktree of search is missing`
- `edited: .kumite/focus/search/log.md`; nothing starts, and the session asks you.

## Not promised

- That the list was read whole or read right.
- Agents that nobody wrote down, and processes started outside the kit.
- Another machine.
- A change that someone else makes after the reading.
- A repository without a commit.
- A reload in Codex or Copilot.

What was seen of the reload and what was not: `docs/not-verified.md`, "New in 0.1.14".
