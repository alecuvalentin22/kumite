# Not verified

This page says what was run live and when, and what nobody checks, for each skill.
Each part holds the whole "Not verified" text of that skill at v0.1.10.
The skills keep only the limits a lead needs while working, and point here.
The part `walkthrough` is new in 0.1.13; the part "New in 0.1.13" says what was not run of the other changes.
Version 0.1.11 changed most skill texts after that; the part "New in 0.1.11" says what was not run since.
Version 0.1.12 added two settings for command-line sides; the part "spar" says what was measured of them.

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

## arbiter

This text is new and not run live, the chain count and the confirm as batch evidence (`integrate.md`) included. Nothing checks it or the after-run compare (limits: `conduct.md`, "Not verified").

## budget

Two leads wrote cost records by an earlier text once. The harness figures above are copied from earlier text and not checked here. Nothing checks that a lead writes its own line, picks the models correctly or subtracts a resumed total right.

## conduct

The revised text, the start-needs-an-id rule included, has not been run live. Nothing checks the cap, the load rule, the `Loaded kit:` compare, the `HALT` file, the start id, the sha pin, the word scan, the rerun rule, a runner's `PARTIAL` report or its output files, or the shas cited in a merged or not-started report, nor that an Intent was written before its action, that each action has one, or that `new files:` is true. The compare uses `-cnewer`, which compares a file's ctime with the stamp's modification time, is not in POSIX and was tested on 2026-12-23 on BSD `find` and `bfs`, not yet on Linux `find`: chmod, extended-attribute and (system-dependent) rename changes are listed; a file whose ctime equals the stamp's time, and the old files of a folder moved whole with `mv`, are not listed; same-name outputs of runs open together are not told apart. Oversee shows the `Intent:` line of `next.md`, which while a writing agent runs is the lead's dispatch Intent.

## correct

This skill has not been run in a live session.

## handover

Run live once, on one harness, before the last changes: a hand-back with nothing running, and a lead killed with no marker (its agent and process ended with it). By hand once: the resume of interrupted agents. `tools/lead_handover.py` checks forms, hashes, task states it is told and pids, not whether an entry or an answer is true, and `ps -p` cannot tell a pid that another process took. Not run live: `WAIT` and a hand-back with agents or processes running (resume, wrapper restart, `no-file`, late files). Checked by nothing: whether every running agent, process and wait was passed to `mark`. `mark` and `check` note a `next.md` over 4,096 bytes or one that cannot be read; the note is advice and stops nothing. `check` can still give a false YES when a cancelled marker is missing (its number in no earlier entry, or `HANDED-BACK` written anew), vanishes while the tool runs, was altered by hand, or has another number in an old `last log entry:` line. A later marker whose number has 19 digits or more is refused with exit 2, also when it is right. `tools/focus_doctor.py` takes the number of the marker it judges from the file name only and can call an agent settled where `check` says NO: then `check` decides. Not tested on any harness: whether the next lead can read the state or transcript of another lead's agent, whether the end of a transcript shows how an agent ended, whether a resumed agent returns its result to the lead that resumed it, whether a message resumes a stopped lead, and whether an interrupted wrapper leaves `codex` running to write the old file late. `tools/focus_check.py` checks the form of the Intent and Result lines and of `Intent:` in `next.md` (K1 to K5), and looks in `log.md` for a passing review or the owner's word before each merge Intent (K6), `tools/kit_version_check.py` the `Kit:` lines and old paths; it prints a `Kit kept:` line as a `note:` and warns when a charter or brief has no `Kit:`. Neither judges truth; the main session decides.

No tool reads the owner's mark `approved <date> <endpoint>` on the `Agora:` line: nothing checks whether it is there or who wrote it.

## integrate

This skill, the batch rule in step 1 and step 12 have not been run live. Nothing checks it or the merger's record lines (limits of the compare: `conduct.md`, "Not verified").

## kumite

This skill ran live once (2026-12-22, `use kumite:` on a scratch clone, one unit). Not verified: more than one unit; the first-worktree Intent in the scratch folder and the researcher route were not run live.

## oversee

Run live once, without Agora, before the last changes of this text: two small features, one lead replaced after a hand-back, one killed and its feature recovered. Nothing with Agora was run live. Tried call by call over REST, not as a run of this skill: a release keeps the thread's `progress` messages; one participant can end an older session of its own; `holding_session` and `offered_at` (decimal epoch seconds); a main session can close its own discussion with an outcome line; `states=["open"]` on `agora_threads` returns discussions. Not tried: that the harness lists a lead's task after a resume. The holder check narrows the two-leads case but does not close it. A read-only observer can accept an invitation. Whether `install.py` installs `tools/` is not checked.

## quick-lane

K6 of `tools/focus_check.py`, when run, looks only for a logged PASS or owner's word on a merge's sha; under `Kit:` 0.1.12 or older it only notes a miss. Nothing enforces the round rule, the recurring class rule, the rest of the merge gate or the reviewer's read-only rule. The revised steps, fix rounds, verdict rule, fix-pass baseline and implementer-start rule have not been run live.

## spar

The lead follows this by hand. Run live on 2026-12-22, before the later fixes. Nothing checks the scope rule, the masking, the `HOME` rule or the model a side ran ("Pick the pair" step 5 is the lead's check by hand), or the after-run compare (limits: `conduct.md`, "Not verified").

The two settings for each command-line side ("Roles") were added in 0.1.12 and measured on 2026-12-25 with a stub endpoint in place of the model. With both set, the gap was closed on Claude Code 2.1.352 (3 of 3 runs) and 2.1.358 (one run by hand) and on Codex 0.177.4 (3 of 3 runs). On Copilot CLI 1.0.116 no such pair was found: its hook still ran with `--no-custom-instructions`. That was in a trusted folder (3 of 3 runs with the flag and 3 of 3 without), and no other flag was tried against the hook; in an untrusted folder the hook did not run (3 of 3 each). A start command without `--trust-folder` does not make a folder untrusted: the user's own `trustedFolders` list counts too (`docs/harnesses.md`, "Trusted folder"), so a lead cannot rely on it. Another version may differ. The lead sets them by hand; `tools/run_limited.py` starts the command it is given and does not look for them. Managed settings were not measured. With `--setting-sources ""`, hooks in the user's, the project's and the local settings did not run (2.1.352, 3 of 3 runs); a real login still worked with it on 2.1.358. With both settings of its CLI set, a real login also worked on Claude Code 2.1.358 and on Codex 0.177.4 (read-only reviews on 2026-12-25). With both of its settings, Codex still reads the user's own `AGENTS.md`. A brief that a person pastes by hand into an interactive session was not measured; treat an `@path` in it as expanded.

## split

The lead follows this by hand. Run live on 2026-12-22, before the later fixes. Nothing checks the table, the order or the checker rule.

## walkthrough

An earlier text ran live once, on 2026-12-26: a fresh agent wrote a tour of one commit with 33 hunks from the skill alone, and `format`, `hunks`, `check`, `render` and `view` each ended with 0. The HTML page was not opened in a browser in that run. The words changed after it, and the skill's lines on `approval`, `demo`, `--auto` and `--speak`, were not run by an agent. Nobody has tried speech by ear. The check cannot tell whether a story is true, whether a risk is right, or whether every finding and command was copied. Masking is a net, not a proof. Nothing enforces the rules of the skill. More limits of the tool: `docs/walkthrough.md`, "Not verified".
