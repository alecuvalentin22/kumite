---
name: handover
description: Hand a session's state to a fresh session when the context grows long.
---

# Handover

A template for handing a session's state to a fresh session. The guard points to it when a session grows long.

## When to use

- The guard reports that the session is filling up.
- You are stopping with work unfinished and someone else will continue.
- Write the handover before the session is too full to write it well.

## Template

Copy the block, fill every field in full, and give it to the fresh session.

```
---
generation: 1
status: in-progress
completion_condition: <the observable state that means the work is finished>
---

## Goal
<what the work is for, in a few lines>

## Done so far
<what is finished, with file names and check results>

## Next step
<the one next action, concrete enough to start at once>

## Open questions
<what is undecided or unknown; write "none" if empty>
```

The front matter keys:

- `generation`: a number that starts at 1 and goes up by one with each handover.
- `status`: `in-progress`, `blocked` or `done`.
- `completion_condition`: the observable state that means the work is finished.

## Not verified

This skill has not been run in a live session.
