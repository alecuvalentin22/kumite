# Log: <feature>

Append-only. Add a new entry at the end; never edit or remove an older one. A fail stays a fail; a fix is a new entry.

## 1 - <YYYY-MM-DD HH:MM, copied from `date`; never typed from memory>

- Intent: <unit or "lead"> | run: <the command, or "agent <kind>"> | at: <checkout path>@<sha> | files: <every path it will write or create, or "none"> | stop: <what ends it>
- Done: <what was done, with file names>
- Commit: <full sha, or "none">
- Check: <command> - <pass or fail>
- Reviews: <reviewer model>: <PASS or ISSUES>, <anything the reviewer could not check, or "nothing">; one item per review, or "none"
- Accepted residual: <full sha> | findings: <numbers> | owner, <date>: "<words>"
- Budget: <runs so far: tokens and the runs with no token figure; dollars and the runs with no dollar figure, as conduct.md says>
- Result: <pass, fail, blocked or running> - <one line why> | new files: <"as listed" or "undeclared: <paths>"> (intent <n>); a start entry such as "start U3" has result running and no `new files:` part, as the run has not ended: "running - start U3 (intent <n>)"
- Id: <agent id or process id the harness returned; only a start entry has it, and it may not be written without one>

The Intent is written before the action, the Result after it in a later entry: `(intent <n>)` names an earlier entry's Intent. Only a Result that is not `running` closes it, and an entry may hold one action's Result and the next Intent; a merge Intent stands alone in its entry. Example start entry: `Result: running - start U3 (intent 4)` with `Id: agent a1b2c3`; it states no `new files:`, as the run has not ended. Last entry of a lead: its Intent `run: write HANDED-BACK`; the last line of the marker is `Result: handed back | new files: as listed (intent <n>)`.

Before a merge Intent, an earlier entry holds the evidence for its sha, and `tools/focus_check.py` (K6) looks for it: `Commit:` and `Reviews:` in one entry, where the last verdict of each reviewer is PASS. A `;` only stands between two reviews, each item is written in full in the form above, on one line, and it holds the word PASS or ISSUES once. One item in another form blocks the sha until a later entry holds a review by that reviewer in this form; where no reviewer can be read in it, until a later entry holds a review in this form and an entry after that the owner's word. The confirm of an arbiter pass is an item of the reviewer `arbiter confirm <model>`; its PASS replaces an ISSUES of that model only. The line `Accepted residual:` is written only when the owner said it, in an entry after the review, with the owner's own words; else leave it out.
