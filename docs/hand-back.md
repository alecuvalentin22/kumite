# Hand-back: agents, results and runs with no result

`kit/skills/handover.md` ("Hand-back", "The next lead") points here from its steps 2, 3, 5 and 6. This page holds steps 3,
5 and 6 whole, with the same numbers. Steps 1, 2, 4 and 7 stand only in the skill, and "step 4" below means that one.
It is text for people and agents: no tool checks it.
The parts "Name a background run", "Stop a run" and "The size of the context" are for each lead.

## The next lead

### When the marker or `next.md` names an agent or a process: read before step 2, agents

3. Agents. For each listed agent it reads the state itself, from the harness or the end of the transcript, not only its result file. Then it settles each that a stop line shows `interrupted` or `unknown`. A `no-file` agent of these that ended before its final answer, with no ordinary failure (out of turns, a tool or model error) and no new start under a fresh tag or run number: log its `Settling` line, resume it at once by its id with only the message `go on`, read its state again, log its `resumed` line if it runs. The agent keeps its row in `next.md`, with the wait "state of <id>". A `Settling` with no `Settled` after it is finished the same way, with a new message only if it still shows ended. One that still runs gets its `resumed` line and no message. A resume is not a start: no new tag, run number or charge. Every other of these gets its `not resumed` line, or step 6's alone; an ordinary failure takes the ladder (`conduct.md`, "When something goes wrong"), and so does a `no-file` agent not of these that ended before its final answer. An agent whose state nobody can read keeps its row and its wait; nothing is started or resumed for it, and the main session is told. An agent that this read shows running, and no stop line `interrupted` or `unknown`, gets one message, only where the harness can: report to the next lead (a repeat after a restart is allowed: it starts nothing). A result by file stays as it is. The old lead's id never gets a message.

### When the marker or `next.md` names an agent or a process: read before step 2, results

5. Results come by file only, except from a `no-file` agent: its result counts when it returns, or when a state read (step 3, before each new start, or when the session resumes) shows its final answer, which the lead takes from the end of the transcript; it is saved only after step 4. With only such waits open at its turn's end, the lead tells the main session the ids and stops; it does not poll.

### Before it handles a run that ended with no result

6. A run that ended with no result (a wrapper that a stop line shows ended, with no single numeric `.exit` older than that line's time, with one of 124 or above 128, however old, or with more than one answer or `.exit` file, or a resumed agent that ended again before its answer) is logged `- Settled: run stopped at hand-back, no result: <id> (stop line <k>)`. Its old file is never read, nothing is written under the old tag, and it starts again, its process group ended, by the usual rules (`spar.md`, step 2): a review or spar side under a fresh tag (`spar.md`, "Rules"), or as `spar.md` step 8 says once the spar's 6 sessions are used up; others under the next run number, an implementer from the unit's branch; the `wait` moves to the new file. The stopped session still counts, in the chain count (`split.md`; the 8th too, recorded as "no result") and in the spar's 6 sessions, and the start takes a new charge; what extends a chain is in `quick-lane.md`, "Rounds". It is no fail: no ladder step, no failed confirm.

## What `check` says is left to do

`lead_handover.py check` prints lines that begin with `left to do` below its answers. They change no answer and no exit code.
Follow the printed lines where they differ from the order in this text. The first case that fits is printed:

1. The next lead writes nothing, also no line that stands above, and renames nothing: there is no marker, the log does not
   match a hash, the marker cannot be read whole, or its latest stop line is missing or not a success.
2. `check` itself reports, as a reason, that `--task` goes against the stop lines or the `.exit` file of an agent: ask or read
   again, as the line says. It compares this only for an agent whose answer file the marker names, so not for one with `no file`.
3. The call has `--marker HANDED-BACK.<n>` and a later `HANDED-BACK` is there: nothing is written before `check` without
   `--marker`, also after `YES`. The later one is not seen if a line `- Cancelled: HANDED-BACK` stands in the log, an old one too,
   or if it is in an older form with a line count and no entry number.
4. A reason is open, or a line for an agent stands above a `YES`: agents, then lines and files, then `check` again. No rename.
5. Else the correction entry, if it is missing. Then, for a marker that still has the name `HANDED-BACK`: `check` again, the
   rename, its Result and `check` again with `--marker HANDED-BACK.<n>`.

For that name, cases 4 and 5 say to rename nothing while something stands at `HANDED-BACK.<n>`, a link too, or the look at it
fails: a rename could replace an older marker. The same if the log cancels a `HANDED-BACK` below the lines that a judged marker counts.
In case 5 this line then stands alone.

If something cannot be read or judged (exit 2), a line beside the error says to write and rename nothing. After a failed `ps` case 1
says it below the answers. A usage error has no such line.

What these lines do not see:

- a log line after the correction entry that neither names an agent nor cancels a marker;
- a file that is written between the last `check` and the rename;
- a missing Result of the rename;
- a second `HANDED-BACK` for the same entry: an old success line in `inbox.md` that fits it counts for it.

`nothing that check can see` speaks of the correction entry and the rename only. A `recover:` line above it still holds.

## Name a background run

A background run has a pid and a process group. The lead logs both, at the latest in the last entry before the marker.
`mark --process` takes only `<pid>=<output file>`, so the group has no place there.

- `ps -o pgid= -p <pid>` prints the group of a pid.
- `tools/run_limited.py` starts its command in a group of its own and prints `process group <pgid>` on stderr. That is
  the group to log, beside the pid of the tool itself.

## Stop a run

1. Read the pid and the group in the log, then look at them with `ps`: they must still belong to this run. A number can
   belong to another process later. Never end a process by a pattern of a command line, only by an id that was read first
   and belongs to the run.
2. End the whole process group, not only the pid. If the group also holds something that is not of the run, such as your
   own shell, end only the ids of the run, one by one.
3. List what is left by a mark of the run, its folder or its id:
   `python3 <kit>/tools/run_limited.py --left --mark <folder or id> --group <pgid>`. It sends no signal.
   Leave `--group` out if the group also holds your own shell: the tool refuses a call from inside that group (exit 2,
   no list).
4. Log the list. An empty list, or one with each other entry named, is needed (`conduct.md`, "Launch", step 5), but it
   is not enough. It does not show a worker that runs in a session of its own, so outside the group, and does not name
   the mark. What else it does not show stands at "Not seen", at the top of the file `tools/run_limited.py`. So the log
   says "nothing found", not "stopped", unless you know from the run itself (its end line, its exit file) that it has
   ended and started no such worker. Without the list in the log the run does not count as stopped.

## The size of the context

A new lead logs the size of its context twice: once after the take-over, and once in its hand-back, in the last entry
before the marker. Each is a plain line of its own, above the `- Intent:` line:

    Context after take-over: <size the harness shows, else "not known">
    Context at hand-back: <size the harness shows, else "not known">

There is no limit for either, and no tool checks them.
