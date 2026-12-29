# Next: <feature>

Written against:
- Last log entry: <number> - commit <full sha, or "none">
- log.md: <line count> lines, sha256 <hash of those lines>
- charter.md: sha256 <hash>

Intent: <n> <the text of the latest "- Intent:" field of log.md>
Scratch: <path> (<repo path>, <branch>)
Agora session: <id; leave this line out while no session is open, and in the last version before `release` or `done`>

Running agents (one line each; "none" if empty):
- <address: agent id, session id, or shell job and its answer file> - <unit> - waits on: <what> - result lands in: <file in the focus folder> - deadline: <YYYY-MM-DD HH:MM>
- Wait: <what, for any other wait; leave this line out if there is none> - since: <YYYY-MM-DD HH:MM> - deadline: <YYYY-MM-DD HH:MM> - then: <proposal>

<the one next step, concrete enough to start at once; do not restate the goal or the constraints>
