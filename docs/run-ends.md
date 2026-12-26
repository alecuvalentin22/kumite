# Runs that ended

A long run can end while nobody hears of it: a notice gets lost, or the session that waited is replaced.
`tools/run_ends.py` finds such an end from text files alone. It only reads. `--help` has every rule.

## The two lines

Each stands alone, from the first column, in the log, the inbox or another text file:

    - Run: <id> | exit file: <path>
    - Read end: <id> | exit <code>

Write the first before the run starts. Write the second only after you read the run's answer: it says that the answer
was read, not that the run ended. A line that is indented or in a fenced block does not count. White space at the ends
of an id or a path, or behind the line, is a fault. An exit code is 0 to 255 without a leading zero. A relative path
counts from the folder of the text file. Each attempt gets a new id and a new exit file, under 64 bytes and with one
name. A second path for one id is a fault, also another spelling of the same file. So is one exit file for two ids.

## Example

1. In `.kumite/focus/demo/log.md`: `- Run: gate-1 | exit file: runs/gate-1.exit`
2. Start the run from the main checkout. The folder `runs` is there already:

       python3 <kit>/tools/run_limited.py --minutes 30 --exit-file .kumite/focus/demo/runs/gate-1.exit \
         -- sh gate.sh > .kumite/focus/demo/runs/gate-1.out 2>&1
3. Any session, also a later one, asks: `python3 <kit>/tools/run_ends.py --focus .kumite/focus/demo`

       ended: gate-1 | exit 0 | <path> | after reading the answer, write: - Read end: gate-1 | exit 0
4. Read `gate-1.out`, then write that last part in the log. The end is not listed again.

`--file <path>` reads another text file; both options can be repeated. `--wait <minutes>`, at most 60, looks until there
is something to tell, no run is left or the limit is reached, plus 0.2 seconds for each file with more than one name.

## Exit codes

- 0: something ended and is listed, and nothing is wrong.
- 1: nothing to tell: `nothing ended, <n> running`, or `no run is registered`.
- 2: a usage error, a text file that cannot be read, a stdout that takes no text, a `fault:` line or an
  `end not proven:` line. Ends are listed beside the last two. Until the line or file is right, `--wait` never waits.

## What it does not show

- Whether a run with no exit file still runs or is lost: both count as running, also beside a fault.
- One file that two paths reach through a link, and one of them cannot be opened: the other run is listed.
- Whether anybody read the answer: it believes the line. Nor a change by another program between two looks of one run.
