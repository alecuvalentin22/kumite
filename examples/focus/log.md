# Log: <feature>

Append-only. Add a new entry at the end; never edit or remove an older one. A fail stays a fail; a fix is a new entry.

## 1 - <YYYY-MM-DD HH:MM, copied from `date`; never typed from memory>

- Done: <what was done, with file names>
- Commit: <full sha, or "none">
- Check: <command> - <pass or fail>
- Reviews: <reviewer model>: <PASS or ISSUES>, <anything the reviewer could not check, or "nothing">; one item per review, or "none"
- Budget: <runs so far: tokens and the runs with no token figure; dollars and the runs with no dollar figure, as conduct.md says>
- Result: <pass, fail, blocked or running> - <one line why>; a start entry such as "start U3" has result running
- Id: <agent id or process id the harness returned; only a start entry has it, and it may not be written without one>

Example start entry: `Result: running - start U3` with `Id: agent a1b2c3`. Last entry of a lead: `Result: pass - handed back; HANDED-BACK written with this number`.
