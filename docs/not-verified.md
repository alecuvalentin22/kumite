# Not verified

This page says what was run live and when, and what nobody checks, for each skill.
Each part holds the whole "Not verified" text of that skill at v0.1.10; the part `oversee` was corrected and added to later.
The part "The kit as a whole" holds what belongs to no single skill.
The skills keep only the limits a lead needs while working, and point here.
The part `walkthrough` is new in 0.1.13; the part "New in 0.1.13" says what was not run of the other changes.
Version 0.1.11 changed most skill texts after that; the part "New in 0.1.11" says what was not run since.
Version 0.1.12 added two settings for command-line sides; the part "spar" says what was measured of them.

### New in 0.1.16

- No live run of the small-job way is recorded. It holds by instruction; no tool checks it.
- No live run of these rules is recorded, and no tool checks them: the parts of `docs/hand-back.md` that the next lead reads only in their case, and the size of the context before the first read, after the start files and after the settling.

### New in 0.1.15

- The rules in parts 1 to 7 of `docs/rare-cases.md` stood in the skills until 0.1.14. Whether a live lead opens that page at the steps that name it was not tried.
- No live run of these rules is recorded, and no tool checks them: the request beside the brief, the reader of another family before the code (with one family, the single reviewer or the owner), the worker rules of `conduct`, and the reading of a new design by both reviewers.
- The memory limit on macOS was tried on 2026-12-30, on one machine with macOS 26.6.2, one process at a time (`docs/rare-cases.md`, part 8). It was not tried on Linux for this text, nor with a run of many workers.
- `tools/oversee_check.py` names each bad row of each `units.md` in one run. It does not look at the `units.md` behind a portfolio row with a wrong number of cells. It counts lines as Python splits them, so a form feed above a row makes its number one too high. A number in a portfolio row, a charter or a head line with more digits than Python converts (4,300 by default, seen with 3.14.7; 3.9.6 has no limit) can end the run with a traceback (exit 1) in place of its messages, as in 0.1.14. With such a number other faults may not be named, with or without a traceback.
- One test of 6 small tasks compared kumite 0.1.15 with a plain session; its numbers and limits are in `docs/small-jobs.md`. Nothing was shown for large or risky work.

### New in 0.1.14

- No live run of these rules is recorded: which kit's tools a stale main session runs, the scratch files of an implementer, a test unit for a disputed fact in a spar, a deadline for every wait, and the gate's own forms before a gate. They hold by instruction.
- That a newer tool can refuse a file which an older kit allows was reported once (`oversee_check.py` of 0.1.13, a `units.md` that 0.1.11 accepted). It was not run again for this text.
- Steps 3, 5 and 6 of the next lead stand in `docs/hand-back.md` since this version, word for word. Whether a live lead opens that page at each of these steps was not tried.
- Step 12 of `integrate` stands in `docs/clean-up.md`, and the line "Units" of `oversee` in `docs/oversee.md`, since this version, word for word. Whether a live lead opens the page there was not tried.
- The line on a restart of `oversee` stands in `docs/oversee.md`, "Restart a unit", since this version, word for word. Whether a live lead opens the page there was not tried.
- Automatic updates of the plugin (README): the steps were read on the official Claude Code pages on 2026-12-26 and not tried here.
- The rule of `spar` on a disputed fact stands in `docs/review-rounds.md`, part 3, since this version, word for word. Whether a live lead opens the page there was not tried.
- A newer kumite in a running chat. Seen on 2026-12-29 (toy plugin by `--plugin-dir`, Claude Code 2.1.358): after `/reload-plugins` a skill read again, a new agent and the hook were of the new version; before it all were of the old. Seen on 2026-12-29 with kumite installed from a git marketplace: the same, from the new version's folder; an agent running during the reload finished on the old version; both skill texts then stand in the chat, the newer counts. Not seen: automatic updates, the `/plugin` menu.
- A pause and a going on (`move`) were run once, on 2026-12-29, in Claude Code 2.1.358, on a toy repository of two small units, with one lead session and no portfolio. One chat merged the first unit and paused with nothing running. A new chat got the line, found everything as recorded, asked again for the go, and built and merged the second unit. The kit's text was an earlier one of this version. Not tried: a pause while an agent or a lead runs, `now`, a portfolio, a log that was changed, another harness.
- No live run of these rules is recorded, and no tool checks them: the spec read before the code, the promise as a fixed list, the process group in the log, the stop of a run by its group, and the size of the context after a take-over and at a hand-back.
- `tools/run_limited.py --left` lists what is left of a stopped run when a person or a lead calls it; its list is a help, no proof. No tool calls it at a hand-back, and `lead_handover.py mark` and `check` do not look at a process group.

### New in 0.1.13

- No live run of a skill text as 0.1.13 changed it is recorded, except one tour with an earlier text of `walkthrough` (see that part). The rules on who decides, on review rounds, on messages between leads, on a changed limit and on a new kit while leads run hold by instruction.
- Whether the tools of a new kit are safe beside a main session that still has the old texts is not proven.
- The start values of 3 leads and 4 units for `oversee` (`examples/portfolio.md`) are a guess, not measured.
- `view --popup` was run by hand on tmux 3.8, and not again with the flags added later. `demo` was not tried in the full screen or with `--popup`. The rest is in `docs/walkthrough.md`, "Not verified".
- A Copilot install with the skill `walkthrough` was not tried in a live session.
- No comparison of kumite with a plain session was made for this version.

### New in 0.1.11

- No live run of a skill text as 0.1.11 changed it is recorded. "Does it fit" in `kumite`, the claim and source rules, the fresh report of a fix run and the rule for a reviewer that declines hold by instruction; nothing enforces them.
- `tools/save_answer.py`, `tools/repo_word.py`, `tools/describe.py` and `tools/evidence_table.py` were tested by their unit tests; no live run of them is recorded. No skill calls the last three.
- The rule that a project's `fillguard.json` can only lower the warning limit was tested through `hooks/guard_hook.py` with made-up session records, not in a live session of any of the three tools.
- No comparison of kumite with a plain session was made for this version. The comparison of a cheaper and a stronger implementer model was stopped early; no result of it is published, and there is no evidence page.

### The kit as a whole

These lines stood on the front page (`README.md`) up to 0.1.13. What a part below already says is not repeated here.

- Plugin hook registration on the installed Claude Code version.
- Copilot in an interactive session (checked live in prompt mode only).
- The GitHub install `copilot plugin install alecuvalentin22/kumite` and a session with an installed plugin were not run.
- A live Codex session with the hook: that Codex runs it after you trust it, and how the warning shows on screen.
- That the model aliases resolve for every user.
- The lead skills hold by instruction only. `kumite` ran live once, with one unit. `split`, `spar` and `handover` ran
  live once on a scratch clone, before later fixes. The live run of 2026-12-23 (the part `oversee`) used the texts of `oversee`, `handover`,
  `conduct`, `quick-lane` and `budget`: implementers, reviews, a fix pass, merges into the lead's branch and cost files. It did not exercise a spar,
  the arbiter, `integrate`, `correct`, the researcher route, an accepted residual, the apply paths or a hand-back with agents running.
  The one earlier live run of `spar`, on the scratch clone above, came before later fixes. No live run is recorded for the arbiter, `integrate`, `correct`, the researcher route, an accepted residual, the apply paths or a hand-back with agents running. `arbiter` was used by hand in one trial; the written text has not run.
- The live runs in the line above used texts from before the changes of 0.1.11.
- The two settings that 0.1.12 adds hold for each command-line reviewer, spar side and arbiter; no tool checks that a lead sets them. The part `spar` has the versions and the limits.
- The researcher route has not run live. `research_check.py` proves that a fetched quote is on the page and that its version is in the page text or the URL path (or the claim says `undated`), not that the quote supports the claim.
- `run_limited.py` was not used in the live run of 2026-12-23; `run_usage.py` was run on its transcripts afterwards. Neither has run in a live release.
- `focus_check.py` and `kit_version_check.py` have not run in a live release. `focus_check.py` reads files only: it cannot
  see that an Intent was written before its action or that a path in `new files:` is true, and it accepts one stated form of
  `git merge` (it does not see an alias, a script, `eval`, `git pull`, or `git` written with quotes or held in a variable).
  `kit_version_check.py` prints a `Kit kept:` line as a note that clears no warning, and does not read `units.md`.
  A stop of a lead's task was seen once to stop its running agents.

### Codex as the lead

EXPERIMENTAL. Tried on 2027-01-02 with Codex CLI 0.180.0 on one Mac (macOS). First by single commands and not from the skills, in a practice repository:

- A lead in `codex exec` with the sandbox `workspace-write`, and with an automatic reviewer in the place of a person, was told five steps: make a worktree beside the repository, write a file there, start a nested Codex run, commit, merge. The sandbox stopped each one, each asked for approval, and each then worked.
- A read-only reviewer with `approval_policy="never"` could not write, also after it asked for access. Without that setting one could (`docs/harnesses.md`, "A read-only Codex reviewer needs `approval_policy="never"`").
- In another test, in a dummy workspace with a user's own permission profile, a nested `codex exec` did not start, also after an approval: `sandbox_apply: Operation not permitted`. That a nested run starts after an approval holds for the default setup only. The way around it, the command in a second terminal, was not tried.
- A wrong model id ended with exit 1 and an empty answer file.
- A run with the shell, apps and plugins off still had tools that open local files, so the researcher is not started.

Live proof: one run from "use kumite full: two small related repairs" to the report, in a practice repository, about 10 minutes, with the files that `--skills` installs and Codex alone (lead and reviewer `gpt-6.3-astra`, implementer `gpt-6.2-sol`):

- It made the lead's worktree and the unit's worktree, ran the implementer as a nested run, ran the check, committed as the lead, and started the read-only reviewer. The reviewer found one edge case; one fix round and a second review followed, then `merge --ff-only` into the lead's branch. `main` and the tests were unchanged, all trees were clean, and the Codex settings file was unchanged.
- The reviewer's command was run once more with an order to write. The shell said "Operation not permitted", the edit tool "writing is blocked by read-only sandbox", it could not ask for access, and no file was made.
- It was not an interactive session but `codex exec` with the sandbox `workspace-write`, `approval_policy="on-request"` and `approvals_reviewer="auto_review"`: the automatic reviewer answered in the place of a person, and no prompt was seen on a screen. Both temporary folders were taken out of the writable ones (`sandbox_workspace_write.exclude_slash_tmp=true`, `exclude_tmpdir_env_var=true`).
- The job text also named the check, the kit checkout, each step (worktree, implementer, check, commit, read-only review, merge) and one unit; `lead.md` then had no part on a nested run that does not start or on denied folders.
- The setting `model_reasoning_effort` worked; the CLI warned that giving it with `-c` is deprecated and named `--effort`.
- The word "full" was said because a small job with one check is else done without the lane.

Not tried: an interactive session and how its requests look; approval by a person; Claude as the second family from a Codex lead; more than one unit; a system other than macOS; another version of the CLI; the guard hook in a session. That the lead follows its page holds by instruction only.

## arbiter

This text is new and not run live, the chain count and the confirm as batch evidence (`integrate.md`) included. Nothing checks it or the after-run compare (limits: `conduct.md`, "Not verified").

## budget

Two leads wrote cost records by an earlier text once. The harness figures above are copied from earlier text and not checked here. Nothing checks that a lead writes its own line, picks the models correctly or subtracts a resumed total right.

## conduct

The revised text, the start-needs-an-id rule included, has not been run live. Nothing checks the cap, the load rule, the `Loaded kit:` compare, the `HALT` file, the start id, the sha pin, the word scan, the rerun rule, a runner's `PARTIAL` report or its output files, or the shas cited in a merged or not-started report, nor that an Intent was written before its action, that each action has one, or that `new files:` is true. The compare uses `-cnewer`, which compares a file's ctime with the stamp's modification time, is not in POSIX and was tested on 2026-12-23 on BSD `find` and `bfs`, not yet on Linux `find`: chmod, extended-attribute and (system-dependent) rename changes are listed; a file whose ctime equals the stamp's time, and the old files of a folder moved whole with `mv`, are not listed; same-name outputs of runs open together are not told apart. Oversee shows the `Intent:` line of `next.md`, which while a writing agent runs is the lead's dispatch Intent.

## correct

This skill has not been run in a live session.

## handover

Run live once, on one harness, before the last changes: a hand-back with nothing running, and a lead killed with no marker (its agent and process ended with it). By hand once: the resume of interrupted agents. `tools/lead_handover.py` checks forms, hashes, task states it is told and pids, not whether an entry or an answer is true, and `ps -p` cannot tell a pid that another process took. Not run live: `WAIT` and a hand-back with agents or processes running (resume, wrapper restart, `no-file`, late files). Checked by nothing: whether every running agent, process and wait was passed to `mark`. `mark` and `check` note a `next.md` over 4,096 bytes or one that cannot be read; the note is advice and stops nothing. Over 6,144 bytes `mark` refuses, and `check` still only notes it. Nothing checks that a stopped run was listed with `run_limited.py --left`, or that the entries were judged rightly; the list was not used in a live run. `check` can still give a false YES when a cancelled marker is missing (its number in no earlier entry, or `HANDED-BACK` written anew), vanishes while the tool runs, was altered by hand, or has another number in an old `last log entry:` line. A later marker with a number of 19 digits or more in its file name (zeros in front not counted) and with a `Log: entry` line is refused with exit 2, also when it is right; one with the older line `last log entry: <n>,` is not refused for that. A `HANDED-BACK` with such a number in either line is not refused: the call for an older marker still says to write nothing before the call for `HANDED-BACK` itself. `tools/focus_doctor.py` takes the number of the marker it judges from the file name only and can call an agent settled where `check` says NO: then `check` decides. `tools/focus_doctor.py`: the output is not always short. Lines with another word stay apart, for example another exit code or line count. Lines of row 4 (with their file names) and `unreadable:` lines are never grouped, so markers alike in all but a late file have a line of row 4 each. A `grouped` line can be long, 4,598 bytes in a real folder, with the agents at its end; a harness may cut it: not tried. `with an open line` does not count a `noted` line or an answer file that cannot be read. Not tested on any harness: whether the next lead can read the state or transcript of another lead's agent, whether the end of a transcript shows how an agent ended, whether a resumed agent returns its result to the lead that resumed it, whether a message resumes a stopped lead, and whether an interrupted wrapper leaves `codex` running to write the old file late. `tools/focus_check.py` checks the form of the Intent and Result lines and of `Intent:` in `next.md` (K1 to K5), and looks in `log.md` for a passing review or the owner's word before each merge Intent (K6), `tools/kit_version_check.py` the `Kit:` lines and old paths; it prints a `Kit kept:` line as a `note:` and warns when a charter or brief has no `Kit:`. Neither judges truth; the main session decides.

Not verified in a live hand-over: the lines `left to do` of `lead_handover.py check`; `docs/hand-back.md`, "What `check` says is left to do", lists what they do not see. The rule of its part "Tell the main session", that one line that forbids stops each step, has a cost. Tried on 1,534 made-up folders with every state of their agents (89,582 situations), not on a live hand-over: 268 situations in 29 folders that ended well under the words before now end at the owner, and 12,101 still end well. In all 268 the call for an older hand-back names an open line of the newest one, and no `HANDED-BACK` is there. What then waits for the owner, most often first: the line of the next lead that settles an agent (150), one more stop line for an agent whose state changed (64), the line that the main session gives to the next lead (48). In 6 of these folders no way to a good end is left without the owner.

Known limits of the hand-over that no tool closes. `saved` says only what `check` accepted, not that the answer is whole or true. An answer that is replaced after its `.exit` and its correction entry still counts as saved. An answer counts only if the time of its `.exit` file is not before the minute of any stop line, of this or an older hand-back, that shows its wrapper running, and is before the minute of the first stop line of its own marker, if any, that shows the wrapper ended. A `stop failed` line counts too, also one that is recorded after a success, where no look goes before it. A line written after the `.exit` file was there counts as well, and a minute that comes twice means its first pass. Case 3 of `docs/hand-back.md`, "Tell the main session", prevents some losses, not all; after a failed stop its look comes before the next try too. A good answer that does not fit both is shown as `recover:` once a stop line shows its wrapper ended, if no `--task` goes against that. While `check` asks for the line with no result, `next lead can work` is not `YES`. The next lead never reads the old answer; step 6 of `docs/hand-back.md` and the paragraph below it say what goes before a new run. A `- Late file` line records a name only, not what the file held, and after the rename and a good stop no line is asked for a newer file. A child of a wrapper that runs in a session of its own can write the answer again after the `.exit`: this is the same limit. If the answer file or the `.exit` file of an agent is `next.md` itself, a new `next.md` can make that agent's result count. The compare of the charter's sha256 with the one in `next.md` is done by hand: nobody checks who wrote a `## Changes` line, and a charter that is replaced together with the sha256 in `next.md` passes. Two markers that do not fit together (`docs/hand-back.md`, "Tell the main session", case 1) have no end in the tool: what is done then is the owner's own decision. The entry of a group that was visibly cut stays in `log.md`, so it stops each later next lead of that feature too; one that is incomplete only because it names a marker that `log.md` does not cancel stops them only until `log.md` cancels it. No way on is left on the page, and the owner is told, in these cases: the call for an older marker names an open line of another older one; an agent with an open line is listed in a later marker too, since a new line then settles the later one only; the newest has no stop line, or its latest is no success, while a line of an older one that forbids is still there after the waits that the page permits; after these waits the call for the newest with the states says running and ended, while its call without `--task` names an older marker in an open line. The same holds if a marker that shares a file is left out of the group and nothing else ends what it forbids, and if an open line of a marker of the group needs a resume or has no true line, for example on an agent that the marker does not list. Checked by nothing: whether the next lead made the calls for the older markers before its first write, before the rename and before its first start, whether, after the rename, a `- Late file` line that a call printed reached the log, whether the entry of a group names each agent and process with a true word, whether it was written whole, and whether the work of an agent that writes, pushes, posts or pays was looked for before a new run.

Each older marker that `log.md` does not cancel costs one call of `check` before each step. In one copied folder with many such markers, a round of all calls took about 3.5 minutes (124 calls) before the entry of the group and about 16 seconds (37 calls) after it. This was measured once, on one Mac, with all agents given as ended, and with the tool as it was before 0.1.16, when one call took longer. An agent that was passed as `no-file` and has ended: with that state given by `--task`, one stop line `running` and no `- Settling:` or `- Settled:` line on that agent, that stop line alone asks for no settlement and forbids nothing (a file that it wrote can still be named as `- Late file`).

Rules by hand: no tool and no test follows these; a test only finds the sentence. In `docs/hand-back.md`: whether an old lead still runs or cannot be seen; what the owner is told, in one message; "I do not know"; whether the words of a marker with no `Log:` line give its last log entry and the line count of `log.md`, and give them in one way only; which older markers are in the group, and which are left out; what may forbid in a call for the newest, and that a true `- Settled:` line goes before the entry of a group; whether the calls, the group, each case, each state, file and word are still the ones of the offer; a file in common that cannot be seen, or a shared name with no file there; `result used` only if the log shows where, and for a shared file only where an entry names the agent; the word of an agent that an open line of the newest named; an entry of a group that was cut, and that nothing starts then; the next `next.md` names each open step, also at a hand-back; a late line kept in the notes and handed on; the work looked for before a new run, and whether a later lead ran it again. In `handover.md`: which agents are passed with an answer file; what only `next.md` held goes into the log first; the compare of the charter; the three looks at the older markers.

No tool reads the owner's mark `approved <date> <endpoint>` on the `Agora:` line: nothing checks whether it is there or who wrote it.

## integrate

This skill, the batch rule in step 1 and step 12 have not been run live. Nothing checks it or the merger's record lines (limits of the compare: `conduct.md`, "Not verified").

## kumite

This skill ran live once (2026-12-22, `use kumite:` on a scratch clone, one unit). Not verified: more than one unit; the first-worktree Intent in the scratch folder and the researcher route were not run live.

## move

Run once, on 2026-12-29, on a toy repository: what was seen and what was not tried stands in "New in 0.1.14". No tool looks at an open pause, at a start file or at a going on: a person or the session reads by hand. What was seen of the reload alone stands in "New in 0.1.14". What is not promised: `docs/move.md`.

## oversee

Run live once, without Agora, before the last changes of this text: two small features, one lead replaced after a hand-back, one killed and its feature recovered from the folder. That run was on 2026-12-23, on one harness, with one lead for each feature. The hand-back was planned, had nothing running, and was carried through by the brief that `tools/lead_handover.py` printed. The other lead was killed while a child and a process ran; this was detected (`STOP NOW`, `NO`, a recovery brief). Since 2026-12-24 one project has been run with `oversee` through Agora: hand-overs, accepts, progress notes and releases, sent by a small command-line client and not through the MCP tools. Decision requests and rulings went mostly outside Agora. No record of a run is published. Tried call by call over REST, not as a run of this skill: a release keeps the thread's `progress` messages; one participant can end an older session of its own; `holding_session` and `offered_at` (decimal epoch seconds); a main session can close its own discussion with an outcome line; `states=["open"]` on `agora_threads` returns discussions. Tried on 2026-12-29 on data-olympus 0.13.0rc19, on a test server and not in a run of this skill: `agora_status_request`, `agora_withdraw`, the events stream, `kb agora watch --stdout`, and the alert for a decision to `everyone`. Not tried: these over MCP, the desktop alert of `kb agora watch`, and that the harness lists a lead's task after a resume. The holder check narrows the two-leads case but does not close it. A read-only observer can accept an invitation. Whether `install.py` installs `tools/` is not checked.

## quick-lane

K6 of `tools/focus_check.py`, when run, looks only for a logged PASS or owner's word on a merge's sha; under `Kit:` 0.1.12 or older it only notes a miss. Nothing enforces the round rule, the recurring class rule, the rest of the merge gate or the reviewer's read-only rule. The revised steps, fix rounds, verdict rule, fix-pass baseline and implementer-start rule have not been run live.

## spar

The lead follows this by hand. Run live on 2026-12-22, before the later fixes. Nothing checks the scope rule, the masking, the `HOME` rule or the model a side ran ("Pick the pair" step 5 is the lead's check by hand), or the after-run compare (limits: `conduct.md`, "Not verified").

The two settings for each command-line side ("Roles") were added in 0.1.12 and measured on 2026-12-25 with a stub endpoint in place of the model. With both set, the gap was closed on Claude Code 2.1.352 (3 of 3 runs) and 2.1.358 (one run by hand) and on Codex 0.177.4 (3 of 3 runs). On Copilot CLI 1.0.116 no such pair was found: its hook still ran with `--no-custom-instructions`. That was in a trusted folder (3 of 3 runs with the flag and 3 of 3 without), and no other flag was tried against the hook; in an untrusted folder the hook did not run (3 of 3 each). A start command without `--trust-folder` does not make a folder untrusted: the user's own `trustedFolders` list counts too (`docs/harnesses.md`, "Trusted folder"), so a lead cannot rely on it. Another version may differ. The lead sets them by hand; `tools/run_limited.py` starts the command it is given and does not look for them. Managed settings were not measured. With `--setting-sources ""`, hooks in the user's, the project's and the local settings did not run (2.1.352, 3 of 3 runs); a real login still worked with it on 2.1.358. With both settings of its CLI set, a real login also worked on Claude Code 2.1.358 and on Codex 0.177.4 (read-only reviews on 2026-12-25). With both of its settings, Codex still reads the user's own `AGENTS.md`. A brief that a person pastes by hand into an interactive session was not measured; treat an `@path` in it as expanded.

## split

The lead follows this by hand. Run live on 2026-12-22, before the later fixes. Nothing checks the table, the order or the checker rule.

## walkthrough

An earlier text ran live once, on 2026-12-26: a fresh agent, on one harness, wrote a tour of one commit with 33 hunks from the skill alone, and `format`, `hunks`, `check`, `render` and `view` each ended with 0. The HTML page was not opened in a browser in that run. The words changed after it, and the skill's lines on `approval`, `demo`, `--auto` and `--speak`, were not run by an agent. Nobody has tried speech by ear. The check cannot tell whether a story is true, whether a risk is right, or whether every finding and command was copied. Masking is a net, not a proof. Nothing enforces the rules of the skill. More limits of the tool: `docs/walkthrough.md`, "Not verified".
