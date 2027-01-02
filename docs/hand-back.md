# Hand-back: agents, results and runs with no result

`kit/skills/handover.md` ("Hand-back", "The next lead") points here from its steps 2 to 7. This page holds steps 3, 5, 6
and 7 whole, with the same numbers, and of step 4 the part "Answer files". Steps 1 and 2 and the rest of step 4 stand only in
the skill, and "step 4" below means that one.
It is text for people and agents: no tool checks it.
The parts "Name a background run", "Stop a run" and "The size of the context" are for each lead. The next lead reads "Before the
first call" before its first call of `check`, and the other parts only when their case is there: steps 2 and 6 of the skill name
the cases. The main session reads "Tell the main session" when a line of `check` names it.

## The next lead

### When the marker, `next.md` or a line of `check` names an agent or a process: read before step 2 goes on, agents

3. Agents. For each listed agent it reads the state itself, from the harness or the end of the transcript, not only its result file. Then it settles each that a stop line shows `interrupted` or `unknown`. A `no-file` agent of these that ended before its final answer, with no ordinary failure (out of turns, a tool or model error) and no new start under a fresh tag or run number: log its `Settling` line, resume it at once by its id with only the message `go on`, read its state again, log its `resumed` line if it runs. The agent keeps its row in `next.md`, with the wait "state of <id>". A `Settling` with no `Settled` after it is finished the same way, with a new message only if it still shows ended. One that still runs gets its `resumed` line and no message. A resume is not a start: no new tag, run number or charge. Every other of these gets its `not resumed` line, or step 6's alone; an ordinary failure takes the ladder (`conduct.md`, "When something goes wrong"), and so does a `no-file` agent not of these that ended before its final answer. An agent whose state nobody can read keeps its row and its wait; nothing is started or resumed for it, and the main session is told. An agent that this read shows running, and no stop line `interrupted` or `unknown`, gets one message, only where the harness can: report to the next lead (a repeat after a restart is allowed: it starts nothing). A result by file stays as it is. The old lead's id never gets a message.

Before a retry of that ladder, any other new start in step 3, or a new start in step 7, the look at the work already done comes
first: the paragraph "This goes before step 6" below.

An entry with a line that settles an agent holds no other field than `- Intent:` and `- Result:`, so no `- Kit:`. `- Kit:` stands
in the first entry after it that settles nothing.

### When the marker, `next.md` or a line of `check` names an agent or a process: read before step 2 goes on, results

5. Results come by file only, except from a `no-file` agent: its result counts when it returns, or when a state read (step 3, before each new start, or when the session resumes) shows its final answer, which the lead takes from the end of the transcript; it is saved only after step 4. With only such waits open at its turn's end, the lead tells the main session the ids and stops; it does not poll.

Answer files. The correction entry of step 4 says of each answer file the marker names whether it is no result (exit code 124 or above 128, whatever the file holds: `spar.md`, step 2) or a run of step 6, else open (no `.exit`, no number in it, or its spellings name two files), saved (only as `check` judges it) or `no valid review` (missing or empty).

Before step 7 starts anything again, read the paragraph "This goes before step 6" below: was it run again by a later lead already?
Then it is not started again.

7. The output of a process counts only if every stop line of the marker shows it `finished before the stop`; else the step goes back in `next.md` and starts again once `ps -p <pid>` shows no process.

### Before it handles a run that ended with no result

6. A run that ended with no result (a wrapper that a stop line shows ended, with no single numeric `.exit` older than that line's time, with one older than a stop line of this or an older hand-back that shows the wrapper running, with one of 124 or above 128, however old, or with more than one answer or `.exit` file, or a resumed agent that ended again before its answer) is logged `- Settled: run stopped at hand-back, no result: <id> (stop line <k>)`. Its old file is never read, nothing is written under the old tag, and it starts again, its process group ended, by the usual rules (`spar.md`, step 2): a review or spar side under a fresh tag (`spar.md`, "Rules"), or as `spar.md` step 8 says once the spar's 6 sessions are used up; others under the next run number, an implementer from the unit's branch; the `wait` moves to the new file. The stopped session still counts, in the chain count (`split.md`; the 8th too, recorded as "no result") and in the spar's 6 sessions, and the start takes a new charge; what extends a chain is in `quick-lane.md`, "Rounds". It is no fail: no ladder step, no failed confirm.

This goes before step 6 and before each other new start. An agent or a wrapper that writes, pushes, posts or pays is not run
again before its work has been looked for: the file, the commit, the remote branch, the post, the payment. If all of it is
there, it is not run again, and the log says what was found. If none of it is there, the usual rules hold. If only a part is
there, or it cannot be seen whether the work was done, the main session decides before any run. It holds also where `brief` or
`check` prints `recover:`, or one of them or `focus_doctor.py` orders a new start. Before a new start for an older marker's agent
or process, read in `log.md` whether a later lead ran it again already: if so, it is not started again.

## Before the first call

Each next lead reads this part before its first call of `check`, also when the marker and `next.md` name no agent and no process.

- A state given as `unreadable` is taken as it is, also when the agent could have been read. Give it only for an agent that cannot be
  found or read.
- `nothing that check can see` speaks of the correction entry and the rename only. A `recover:` line above it still holds.
- An earlier rename with no Result: no line of `check` shows it. Name it to the owner.

## What `check` says is left to do

`lead_handover.py check` prints lines that begin with `left to do` below its answers and notes. They change no answer and no exit code.
Follow the printed lines where they differ from the order in this text. The first case that fits is printed:

1. The next lead writes nothing, also no line that stands above, and renames nothing: there is no marker, the log does not
   match a hash, the marker cannot be read whole, or its latest stop line is missing or not a success. It tells the main session.
2. The same if `check` finds that `--task` goes against the last stop line, an older one or the `.exit` file of an agent, or against
   a line that it prints for this marker. The line names each such agent with both states. `unreadable` goes against nothing, and
   no state of a `no file` agent does.
3. The call has `--marker HANDED-BACK.<n>` and a `HANDED-BACK` is there, whatever its number, cancelled or not: nothing is written
   before `check` without `--marker`, with `--task` for each agent that `HANDED-BACK` lists, also after `YES`.
4. For the name `HANDED-BACK`: something has the name `HANDED-BACK.<n>` already, a link too, another marker has the same entry
   number, cancelled or not, the log cancels a marker of that number, or the look at it fails. The line says `is there already` also
   for a name that only the log has. Nothing more is written, nothing is renamed: tell the main session.
5. Another marker has an open line on an agent. `--task` is compared with the marker of the call only, so `check` does not know
   whether that line is true. Nothing is written or renamed: read the state of the agent and tell the main session.
6. An agent that the marker lists has no `--task`: read the state of each, then `check` again with all of them.
7. A reason is open, or a line for an agent stands above a `YES`: agents, then lines and files, then `check` again. No rename.
8. Else the correction entry, if it is missing. Then, for a marker that still has the name `HANDED-BACK`: `check` again, the
   rename, its Result and `check` again with `--marker HANDED-BACK.<n>`.

For that name, cases 7 and 8 say to rename nothing if the log cancels a `HANDED-BACK` below the lines that a judged marker counts.
In case 8 this line then stands alone.

How a state given as `unreadable` is taken, and when to give it: "Before the first call".

If something cannot be read or judged (exit 2), a line beside the error says to write and rename nothing. After a failed `ps` case 1
says it below the answers. A usage error has no such line.

What these lines do not see:

- a log line after the correction entry that neither names an agent nor cancels a marker;
- a file that is written between the last `check` and the rename;
- a missing Result of the rename, also one that the gate below held back: name it to the owner;
- for example: an older marker alone lists an agent, its only stop line shows the agent running, there is no `.exit` file, and the
  agent still runs. No line names it. The next lead has just read its state itself, for the call for that marker (`handover.md`, "The
  next lead", step 2);
- for example: a late file that a call printed while the latest stop line was `stop failed`, once the marker is renamed and the next
  stop is good. The part below says who keeps it;
- a `--task` that goes against the last stop line, for an agent that a later marker lists too and that `log.md` settled for the
  marker of the call before that later one;
- in the part for the main session: what the call for a marker that `log.md` cancels would print, such as a missing stop line;
- a second `HANDED-BACK` for the same entry: an old success line in `inbox.md` that fits it counts for it.

What `nothing that check can see` does not speak of: "Before the first call".

## Tell the main session

This part is for the main session. For this part alone it also reads in `log.md` what the part names, beside the two commands of
`kit/skills/oversee.md`. The part starts from a line of `check` that says what does not fit and points here.

Before the calls look in `log.md` for a line that begins with `- Group:` (step 6 below). Its entry is incomplete if it is visibly
cut, also before the first whole name, or if it names a marker that `log.md` does not cancel. Then write and start nothing and tell
the owner, though a call can say `YES`. This page has no way on from there: no answer of the owner permits a write or a start under
this page. What is done then is the owner's own decision.

First make all these calls, each with the saved pair: `check` without `--marker` and `--task`; for the newest hand-back one call
without `--task` and one with the state of each agent that the marker lists, read just then; and for each other marker in the
folder that `log.md` does not cancel the one with the states. Only the line `- Cancelled: <its file name>` in an entry of `log.md`,
alone but for spaces around it, cancels one. The newest is `HANDED-BACK` if it is in the folder, else the `HANDED-BACK.<n>` with
the highest number that is not cancelled: "the marker of the call" below, and "the line" is the one of its call with the states.

Then look at case 1 below, before all else here: if it fits, no other sentence permits a step. Then the gate. It stands before
each step, yours and each write or rename of the next lead, until the newest's call prints `nothing that check can see` and no
call forbids; make all calls again before each. A rename and its Result are two steps. A step is permitted only if no call, also
none that a case below asks for, ended with exit 2 and none prints a line that forbids: one that begins with `left to do` and says
to write or to rename nothing (also `rename nothing` alone, but not the lines of an order below it). Else nothing is written or
renamed, also no stop line: tell the owner, with each such line and a Result held back. These do not forbid:

- What the step settles, in all calls for the newest only. See also step 1 of the group below. The step of case 2 is the write
  that the next lead makes there: it settles `has an open line on agent`. The step of case 3 is the stop line: it settles
  `stop line`. No other step settles one.
- What says only which call to make, since you made it: `--task is missing` in a call without `--task`, `HANDED-BACK is there: call
  check without --marker first`, and `no marker` if you called the newest by its name.

One thing goes before the gate. While the newest's latest stop line is missing or no success, the old lead may still run: one stop
and its line do not wait for `is there already, or cannot be looked at`, which `check` prints only after a success. Each other
line that forbids holds, for a retry too. Once the latest is a success, no further line goes before the gate. After two in a row
without success write none, tell the owner, though `check` says `stop line` again. Until the latest is a success, each message to
the owner begins with: the old lead `<id>` may still be running (not if the harness shows it ended), and what is needed to stop
it. If you wrote a stop line, it says so, and when.

If a line of an older marker says `--task says running`, wait for that agent's end, then make the calls again. Only the group entry
below does not wait for it: that marker is left out there.

No stop line is written for an older marker. Only its cancel line can end what its call still forbids, in every feature, not only
in old ones. An exit 2 of any call forbids the offer and the write. One entry cancels all such markers, the group; one marker can be
a group. These steps stand in place of the gate for that write:

1. The group is each older marker whose call prints a line that forbids, never the newest, less those that step 2 leaves out.
   Each line that forbids in a call for the group says one of these, in any mix:
   - The newest `has an open line on agent`, for an agent that the newest lists.
   - `the last stop line shows` an agent running and `--task says ended`, or the marker has no stop line, or its latest one is no
     success.

   For the newest only an open line as in case 2 below, or running and ended as above after a successful latest stop, may forbid.
   While a call for the newest names a marker of the group in an open line, do not offer or write the entry.
   For one true `- Settled:` line of case 2 for that marker alone, the lines of the group above do not forbid. Begin again at the
   top after it. The next lead's own look at the older markers (`handover.md`, "The next lead", step 2) does not hold that line
   back: your word stands in its place. Otherwise this permits the entry only. Each line of the newest holds again after it.
2. Left out of the group is, and stays called:
   - a marker whose old lead still runs: wait for its end, or end it first;
   - a marker with an agent that still runs: wait for its end;
   - a marker of which an agent and an agent with another id, of any marker that is still called after the entry (one left out, any
     other older one, the newest, `HANDED-BACK` itself also if `log.md` cancels it), have an answer file or an `.exit` file in
     common: by name, by another spelling, by a link, or as the same file on disk; or if this cannot be seen. The result of one
     could then count for the other.

   Look again after each marker left out, until nothing changes. The lines of those left out go on to hold every other step. With no
   marker left in the group there is no entry.
3. Tell the owner, in words that need no knowledge of this page: earlier leads handed over their work, and the files
   `HANDED-BACK.<n>` that they left hold up the next lead; the number of agents and processes whose result the log shows as used;
   each other one by name, what it worked on, its state, and whether it would be run again or stay not known; what each answer
   leads to. If it cannot be seen whether such a lead ended, say this first: the cancel line does not stop it. One message and one
   answer cover the whole group. Keep the output of the calls and the word for each agent in your notes.
4. "I do not know." Nothing is written, all files stay and no lead starts. Look further, as in case 1, and ask again on a new
   fact.
5. "Cancel them." Directly before the one write make each call again, look at case 1 below first, then at steps 1 and 2 with each
   lead, agent and file, and keep each `- Late file` line that these calls print, as said below. The entry is written only if the
   output of the calls, the group, each case, each state, file and word are the ones of the calls and notes at the offer (step 3).
   On any difference, a new `- Late file` line too, nothing is written: keep the late line and begin again at the top.
6. The next lead writes one entry in `log.md`, whole and in one write, and changes no other file:
   - The first line names the whole group: `- Group: HANDED-BACK.<n>, HANDED-BACK.<n>`.
   - Then one word for each agent and process of the group, each agent id once: `- agent <id>: <word>` or `- pid <pid>: <word>`. The
     word is `result used: <where>`, only if the log shows where, or `run again as <step>`, or `not known`, for a process also while
     it still runs. Used results can stand on one line: `- result used: <id> entry <n>; <id> entry <n>`. A file that two agents share
     proves no result: `result used` for such an agent only where a log entry names its id. An agent of the group that an open
     line in a call for the newest named, also one settled since, gets `run again as <step>` or `not known`, never `result used`.
   - Last, on a line of its own for each marker of the group, `- Cancelled: HANDED-BACK.<n>`.

   All or nothing: an entry that was cut, also inside its first line or before the first whole name, is incomplete (above, before
   the calls).

   The next lead's own look at the older markers (`handover.md`, "The next lead", step 2) does not hold back this one write: your
   word stands in its place. All else that forbids stays.
7. Each `run again` and `not known` is an open step. The next `next.md` that anyone writes, also at a hand-back, names each, or
   the entry that lists them, before any start. Before such a step is started, its work is looked for first (above, the
   paragraph "This goes before step 6").
8. Begin again at the top of this part.

If a line still forbids, or a call still ends with exit 2, and neither a wait, nor these steps, nor the step of case 2 or 3 below
is permitted, this page has no way on: nothing is written, all files stay, and the owner is told each line, each error, and what is
needed to stop an old lead that may still run. Example: the only stop line of an older marker is `stop failed` and shows an agent
interrupted, and that agent is not listed in the marker.

When a call prints a `- Late file` line, copy it word for word into your own notes, beside the saved pair, with the number of the
hand-back. Keep it there until you see it in `log.md`, also when the owner decides on a marker in between. Give it to the next
lead, with that number, in your message after the success line, or with its brief if it starts later. If the stop was good and the
next lead has its brief already, hand on a line that you newly see at once. A line that `check` orders alone in an entry goes
first. Then the next lead writes the late line below a `- Correction:` line for that hand-back, in the entry that `check` asks
for, or in one more where it asks for none, and before any start. Do not wait for `check` to print it again. Example: a marker
with no agents is renamed and has its correction entry, then `new.txt` is written and a stop fails, and the next stop is good.
`check` then says `YES`, does not name `new.txt` and asks for no line on it. A file that is written still later is not named there
either.

- Give `unreadable` only if you tried the harness, then the end of the transcript, and both failed. Else an agent that still
  runs can be logged as without result, and its later good answer does not count; or a `no file` agent that was to be resumed
  is not, and a later call with the true state need not bring that step back.
- If the line for the newest does not point here, that line holds and the cases below do not: the next lead does what it says.
  What it leaves to the main session, such as a reason with no line to write or a `Cancelled` line, goes to the owner.

Then the first case that fits:

1. Another marker in the folder, cancelled or not, has the same or a higher entry number than the marker of the call, in its
   file name or in its `Log:` line, or that line counts more lines, or one of these cannot be read. A marker with no `Log:`
   line, of an older kit or written by hand, can give its last log entry and the line count of `log.md` in other words, on one
   line or two, such as `Last log entry: 52` and `log.md: 156 lines`, or `Last log entry 485. log.md lines 494`: these count as
   its `Log:` line; a number that is not there, or that two readers could read in two ways, cannot be read. Leave all files as they
   are, start no lead, write no stop line. Read both markers and the state of every agent of both. Tell the owner the file
   names, the entry numbers, the line counts, each agent with its state, and that nothing in the folder is lost while the files
   stay as they are. If an agent still runs, say so: none of this stops it. Tell the owner also what each answer leads to:
   - "This one is right." There is no permitted way on from here, in the tool or on this page. A `- Cancelled:` line for the
     other marker does not end this case, since a cancelled one counts here too. With that line `check` can still say `is there
     already`. If the cancelled file is moved away too, `check` can end with exit 2. It can also say `YES`, before this answer
     and after it: here that permits nothing. So all files stay and no lead starts. What is done then is the owner's own
     decision, and this page has no step for it.
   - "Cancel both." This is not safe: never offer it. A later `YES` can hide what only these two showed: an agent with half an
     answer, a marked line of the log that was changed, a file written late.
   - "I do not know." This is a state with a name, `markers not decided`, and not an end. All files stay as they are and no lead
     starts. The main session looks further, in the harness, the transcripts, `log.md` and `inbox.md`, and asks again when it has
     found a new fact.
2. The line has the words `has an open line on agent`. A line below `write in log.md for` that marker is true if it fits the
   state that you read, and the call for the newest and the call for that marker both print it. Tell the next lead the true
   line: it writes that one alone in an entry, then calls `check` again. A true line that already stands in `log.md` is
   not to be written again and does not hold up the line for another agent. It is a `- Settled:` line. Only for a `no file` agent
   that ended before its final answer it can be the `- Settling:` line; then step 3 of "The next lead" holds. If no line is
   true, or each true one already stands in `log.md`: tell the owner. If the call prints more than one line with these words,
   nothing is written before you have a true line for each.
3. The line has the words `stop line`. Follow `kit/skills/oversee.md`, "Start or replace a lead", from step 1, for the marker of
   the call. `WAIT` and `NO STOP` hold as they stand there, but a new stop line ends a reason `--task=<id>=ended goes against`: so
   do step 4 also on a `WAIT` whose other reasons, if any, all end in `(no reason to wait: the old lead has ended)`, and on
   `DONE`. Step 4 has this order here:
   - Stop: as soon as the gate and the words above permit step 4, call `stopline --before`, then stop the old lead's task at once.
     Stop nothing if the harness or the latest stop line shows the old lead stopped.
   - Look: read the state of the old lead and of each listed agent, then look at all their `.exit` files. If an agent that has such
     a file still runs, wait for its end; step 3 there says what to do when the deadline passes. If the clock does not show a later
     minute than the time of each file, one that does not come twice that day, wait for it. After each wait do this whole look again.
   - Line: when a whole look asks for no wait, read each state and look at the files again, then call `stopline --after` at once with
     these states. If a state or a file is then another than in that look, or if one of the agents runs and the minute in which the
     look began is over, do this whole look again first; such a repeat is a wait like those of the look, with the same deadline. An
     answer can still be lost after the look: `docs/not-verified.md`, "handover".

   Then the next lead calls `check` again. If the same line comes back, tell the owner.
4. The line has the words `is there already, or cannot be looked at`, or it is any other line that points here: nothing is
   written or renamed, also no stop line. Tell the owner.

A person who works without a main session decides here as the main session does.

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

A new lead notes the size of its context three times at its take-over: before it opens the first file that its brief names,
after it has read all four start files (`charter.md`, `next.md`, and `log.md` and `inbox.md`, each from the line on that the
brief of `lead_handover.py brief` names), and after the settling, when the second answer of `check` is `YES` after the rename.
It logs these three together, in its first entry after the settling. The fourth stands in its hand-back, in the last entry
before the marker. Each is a plain line of its own, above the `- Intent:` line:

    Context before first read: <size the harness shows, else "not known">
    Context after start files: <size the harness shows, else "not known">
    Context after settling: <size the harness shows, else "not known">
    Context at hand-back: <size the harness shows, else "not known">

`Context after settling` takes the place of `Context after take-over`, the name in older logs. There is no limit for any of them,
and no tool checks them.
