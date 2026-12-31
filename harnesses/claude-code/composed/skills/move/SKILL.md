---
name: move
description: Pause the work, go on from a start file in another chat, or take up a newer kumite in this one. The session reads by hand; no tool looks at an open pause.
---

Loaded kit: 0.1.15

# Move

Pause, go on, or take up a newer kumite. No tool looks at an open pause: the session reads by hand.

## When to use

- `kumite pause`, or `use kumite, go on from <start file>`.
- In Claude Code only: step 3.

## Steps

Read `<kit>/docs/move.md` (`<kit>`: `budget.md`) before a pause and before going on: it has the list.

1. **Pause.** No lead worktree and no portfolio: write no file. A quick lane started by its own name (log: `.kumite/lane/`) is not paused: say so, name the log. With no such lane, say there is nothing to pause: close the chat, or say what to keep. In other cases start nothing new. Wait for agents (`now`: end each as `interrupted:`). Show your runs gone, set rows `blocked (stopped)`, stop leads after hand-back. Settle or write under `Open` each listed thing. Write the start file. Answer: `paused, read by hand and by no tool. To go on, in a new chat too: use kumite, go on from <start file>`
2. **Go on.** Read the start file and the list again; compare by hand. A log's recorded lines changed: say `edited: <path>`, start nothing and ask. Log and count other differences. Ask again for a go that only the old chat holds. Answer: `kumite goes on from <date>: <n> features as recorded; next: <step>`, or `<k> differences: ...`. Then restart units and start leads (`oversee.md`).
3. **A newer kumite.** `/reload-plugins`, then `use kumite`, only while no agent runs and no chain is open on the old version; else steps 1 and 2, or `Kit kept:` (`handover.md`). Take a new generation (only its lines count), log `Kit changed:`, read each skill again at its step. Answer: `kumite <new> is loaded, in the place of <old>; next: <step>`. Loaded root not the installed one: steps 1 and 2.

## Not verified

Run live once. More: https://github.com/alecuvalentin22/kumite/blob/main/docs/not-verified.md
