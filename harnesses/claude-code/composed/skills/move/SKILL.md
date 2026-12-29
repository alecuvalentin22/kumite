---
name: move
description: Pause the work, go on from a start file in another chat, or take up a newer kumite in this one. The session reads by hand; no tool looks at an open pause.
---

Loaded kit: 0.1.13

# Move

Pause, go on in another chat, or take up a newer kumite in this one. No tool looks at an open pause: the session reads by hand.

## When to use

- The person types `kumite pause`, or `use kumite, go on from <start file>`.
- In Claude Code only: `/reload-plugins`, then `use kumite`.

## Steps

Read `<kit>/docs/move.md` (`<kit>`: `budget.md`) before a pause and before going on: it holds the list, the form of the start file and examples.

1. **Pause.** Start nothing new. Wait for the agents; on the person's `now` end each as `interrupted:`. Show your own runs gone, set the rows to `blocked (stopped)`, let the leads hand back and stop them. Read the list. Settle each thing found, or write it under `Open`. Write the start file, never over a file. Answer: `paused, read by hand and by no tool. To go on, in a new chat too: use kumite, go on from <start file>`
2. **Go on.** Read the start file and the same list again; compare by hand. If the recorded lines of a `log.md` changed, say `edited: <path>`, start nothing and ask. Log and count every other difference. Ask again for a go that only the old chat holds. Answer: `kumite goes on from <date>: <n> features as recorded; next: <step>`, or `<k> differences: ...`. Then stopped units go on by "restart" and leads start (`oversee.md`).
3. **A newer kumite.** Only while no agent runs and no chain is open on the old version; else steps 1 and 2, or `Kit kept:` until the chain ends (`handover.md`). Take a new generation, log `Kit changed: <old> -> <new>`, and read each skill again when its step comes. Only lines of the new generation count. Answer: `kumite <new> is loaded, in the place of <old>; next: <step>`. If the loaded root is still not the installed one: steps 1 and 2.

## Not verified

Not run live. More: https://github.com/alecuvalentin22/kumite/blob/main/docs/not-verified.md
