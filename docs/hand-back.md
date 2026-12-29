# Hand-back: agents, results and runs with no result

`kit/skills/handover.md` ("Hand-back", "The next lead") points here from its steps 2, 3, 5 and 6. This page holds those three
steps whole, with the same numbers. Steps 1, 2, 4 and 7 stand only in the skill, and "step 4" below means that one.
It is text for people and agents: no tool checks it.

## The next lead

### When the marker or `next.md` names an agent or a process: read before step 2, agents

3. Agents. For each listed agent it reads the state itself, from the harness or the end of the transcript, not only its result file. Then it settles each that a stop line shows `interrupted` or `unknown`. A `no-file` agent of these that ended before its final answer, with no ordinary failure (out of turns, a tool or model error) and no new start under a fresh tag or run number: log its `Settling` line, resume it at once by its id with only the message `go on`, read its state again, log its `resumed` line if it runs. The agent keeps its row in `next.md`, with the wait "state of <id>". A `Settling` with no `Settled` after it is finished the same way, with a new message only if it still shows ended. One that still runs gets its `resumed` line and no message. A resume is not a start: no new tag, run number or charge. Every other of these gets its `not resumed` line, or step 6's alone; an ordinary failure takes the ladder (`conduct.md`, "When something goes wrong"), and so does a `no-file` agent not of these that ended before its final answer. An agent whose state nobody can read keeps its row and its wait; nothing is started or resumed for it, and the main session is told. An agent that this read shows running, and no stop line `interrupted` or `unknown`, gets one message, only where the harness can: report to the next lead (a repeat after a restart is allowed: it starts nothing). A result by file stays as it is. The old lead's id never gets a message.

### When the marker or `next.md` names an agent or a process: read before step 2, results

5. Results come by file only, except from a `no-file` agent: its result counts when it returns, or when a state read (step 3, before each new start, or when the session resumes) shows its final answer, which the lead takes from the end of the transcript; it is saved only after step 4. With only such waits open at its turn's end, the lead tells the main session the ids and stops; it does not poll.

### Before it handles a run that ended with no result

6. A run that ended with no result (a wrapper that a stop line shows ended, with no single numeric `.exit` older than that line's time, with one of 124 or above 128, however old, or with more than one answer or `.exit` file, or a resumed agent that ended again before its answer) is logged `- Settled: run stopped at hand-back, no result: <id> (stop line <k>)`. Its old file is never read, nothing is written under the old tag, and it starts again, its process group ended, by the usual rules (`spar.md`, step 2): a review or spar side under a fresh tag (`spar.md`, "Rules"), or as `spar.md` step 8 says once the spar's 6 sessions are used up; others under the next run number, an implementer from the unit's branch; the `wait` moves to the new file. The stopped session still counts, in the chain count (`split.md`; the 8th too, recorded as "no result") and in the spar's 6 sessions, and the start takes a new charge; what extends a chain is in `quick-lane.md`, "Rounds". It is no fail: no ladder step, no failed confirm.
