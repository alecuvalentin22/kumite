# Rare cases

The skills in `kit/skills/` point here from the step where such a case comes up. Each rule stands here whole: read the
part that the step names before you act. Skills named without a folder are in `kit/skills/`; `units.md`, `log.md`,
`next.md` and `intents/` are in the focus folder of the feature. "The lead" is the one that follows the skill. It is text for people and agents: no tool checks that it was followed.

## Part 1: work on branches that exist already

`kumite.md` (step 4), `quick-lane.md` (step 2) and `split.md` (step 4) point here.

- The lead's worktree. To resume work on existing branches, in one repo or several: one lead worktree per repo, on a new branch from the branch the task names; the focus folder sits in the first one, and its charter lists every repo, branch and worktree path.
- The unit's base. For a resumed branch, check its real base now: `git log <target>..<branch>`; a branch built on another unit's unmerged commits depends on that unit. Its worktree checks out that branch (`git worktree add <path> <branch>`, no `-b`), and it is rebased or merged onto its fresh base sha before its check runs, except after a `restart` ruling (`oversee.md`, "Rulings and stops").
- The baseline. The baseline of a resumed branch runs in a fresh checkout of it.

## Part 2: the researcher

`kumite.md`, step 6, points here. When it may start at all, the owner's word that it needs and the check of its web tools stand there.

The lead writes the question, the version in use (read from the lockfile or tag) and the owner's word into its brief, takes its answer's `Loaded kit:` line off (`conduct.md`), writes its answer to a file and runs `python3 <kit>/tools/research_check.py --answer <file>`. A claim goes into a brief only on a `pass`; for `not checked` the lead opens the source itself or leaves the question `not verified`.

## Part 3: the implementer's tool for the check or the commit is denied

`quick-lane.md`, step 4, points here. Do not retry unchanged.

Only if the deny is that agent's own tool list, and the lead's permissions allow it, the lead runs the check, reads `git status`, commits the implementer's files in the brief's scope unchanged on the unit branch, staged by explicit path (never another person's edits in a reused worktree), reports anything else, never commits it, and logs who did what. Else it stops and asks.

## Part 4: the log line of an accepted residual

`quick-lane.md`, "Rounds", points here. What the owner's word covers, and what it never covers, stands there.

K6 of `<kit>/tools/focus_check.py` (`<kit>`: `budget.md`) reads it only in this form, on one line, in an entry after the review's and before the merge's: `- Accepted residual: <sha> | findings: <P1, P3> | owner, <YYYY-MM-DD>: "<words>"`. A time behind the date, `<YYYY-MM-DD> <HH:MM>:`, is read too. It does not check that the word names every open finding.

## Part 5: the harness refuses agents started in the background

`conduct.md`, "Launch", step 4, points here.

If agents started in the background are refused (the harness started nothing and returned no id), start them in the foreground. A foreground start returns its id only when the agent ends: its unit stays `planned (dispatching)` while it runs, then its start entry with that id and its result entry are appended together.

## Part 6: before you report a unit as not started

`conduct.md`, "Questions for the owner", points here. The two branches are the target and the default branch (`main`),
read now, as the local repo has them; `units.md` and your memory are not proof. The ancestor check is `git merge-base --is-ancestor <sha> <branch>`:
exit 0 means that the branch holds the commit.

For not started, cite both tip shas, and the start entry or agent id that `log.md` has for the unit, if any: one there means the unit is not unstarted, even with no commit. First run the ancestor check on both branches for every sha that `units.md` or `log.md` records for the unit, other than its base: an exit 0 means the unit is not unstarted. Then, for each branch, read every commit that `git log --name-only --format='%H %s' <branch> -- <the unit's files>` lists, not only the newest, and what each changed (`git show --stat <sha>`), not only its subject; report not started only if no commit holds this unit's work, and give the count of commits read. Where that cannot place a commit, print diff text only with secret values masked (`quick-lane.md`, "Run the check"); if still inconclusive, report the unit as `unknown` with the commits you saw, never as merged or not started.

## Part 7: the loaded kit is stale and a chain is open

`handover.md`, "Each new generation", step 3, points here.

A chain (`split.md`) may be finished on the older kit only if it started on the version this lead loaded, shown by the last `Kit:` or `Kit changed:` log entry above the chain's first start entry; then log `Kit kept: <old> (installed <new>) until <unit>[, <unit>...]`, one line naming every open unit of every chain that stays on the older kit. When a named unit is split, or an arbiter (b) unit or a new delta comes off it, append a new `Kit kept:` line that repeats every unit still open and also names the children; log `Kit kept end: <units>` only when none remain. With no such entry ask the main session and log its answer. In every other case stop and tell the user to restart (in Claude Code: or `move.md`, step 3).

## Part 8: a memory limit for workers on macOS

`conduct.md`, "Launch", step 5, points here. The worker rules stand there.

macOS refuses a small limit, and the program then goes on with none. Seen on 2026-12-30 on macOS 26.6.2 (arm64), one process at a time, each under 1 GB:

- `ulimit -v 307200` (300 MB) in `bash`, `zsh` and `sh` ended with an error, the limit stayed `unlimited`, and a Python process started after it took 600 MB. `resource.setrlimit` with 300 MB for `RLIMIT_AS`, `RLIMIT_DATA` or `RLIMIT_RSS` raised `ValueError` (Python 3.14.7).
- The limit counts the address space that a process has from its start, about 425,000 MB there. The lowest limit that was taken was that size. A limit of that size plus 300 MB was taken and read back, and an allocation then failed with a `MemoryError` before the process held 600 MB. The test caught the error, so the process ran on to its normal end.

So on macOS set the limit to the present size plus what the worker may use, in the worker itself, before its first job:

    size = int(subprocess.run(["ps", "-o", "vsz=", "-p", str(os.getpid())], capture_output=True, text=True, check=True).stdout) * 1024
    limit = size + 300 * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))

- The limit makes an allocation fail; that the worker ends then is the duty of the program. Let an error end the worker; never catch it and go on. In a shell write `ulimit -v <kB> && <command>`, not `;`.
- Read the limit back, then try it once: one worker that asks for more than the limit, under 1 GB, must fail.
- If the limit is refused or the try does not fail, there is no hard limit: start no workers there, run the jobs one after another.

Not verified: another macOS version, an Intel Mac, a program that is not Python, and Linux.
