#!/usr/bin/env python3
"""The hand-over of a feature lead (standard library only, no network).

  mark      prints the text of HANDED-BACK; the lead writes it
  check     may the old lead be stopped, and can the next lead work?
  stopline  writes stop/<n>.before, then the stop line in inbox.md
  brief     prints the brief of the next lead, or a recovery brief

lead_handover.py mark --focus <folder> --kit <value>
    [--agent <id>=<answer file>|<id>=no-file ...] [--process <pid>=<output file> ...]
    [--undeclared <path> ...]
lead_handover.py check --focus <folder> --saved <count>:<sha256> [--lead-state ended] [--task ...] [--marker ...]
lead_handover.py stopline --before --focus <folder> --lead <id> [--task ...] [--marker ...]
lead_handover.py stopline --after --focus <folder> --lead <id>
    --lead-state stopped|running|unreadable [--task ...] [--marker ...]
lead_handover.py brief --focus <folder> --saved <count>:<sha256> --harness <name>
    [--kit-root <folder>] [--project-dir <folder>] [--lead-session <id>] [--lead-state ended] [--task ...]
    [--marker ...]

--task <id>=ended|running|unreadable gives the state the harness shows; repeatable.
--marker HANDED-BACK.<n> judges an archived marker in place of HANDED-BACK.
--lead-state ended for check and brief: the harness shows the old lead ended. What only runs is no reason to wait, and in place of
YES the first answer is NO STOP: nothing to stop, write the stop line with the two calls it prints, only when `left to do` and the
gate of docs/hand-back.md permit it. A path not printable whole is there as <kit>/tools/lead_handover.py or <the --focus of this call>.
It stops, starts and messages nothing, and writes only what `stopline` says. `check` also prints what is left to do.

The first answer of check reads only the form that `mark` prints: any other line, or one that is missing, gives
WAIT and never YES. A doubt alone is never STOP NOW: that is for no marker, late log lines (a newer log, if the
marker is not in that form) and newer files that nothing listed can have written. Each WAIT says what ends
it; after the owner's word go on with stopline.
The last line on an agent settles it, and only as `check` prints it for what is seen now, --task too: other words in an
older log open it again. Only `not resumed` for an agent with no answer file may give its own reason, and not while
--task says running or unreadable. Nothing settles a wrapper that --task says is running while any stop line or an
`.exit` that counts shows its end, or that --task says ended while the last stop line shows it running, with no `.exit`
that counts; the first answer is then no YES and no DONE: read its state again; if it stays so, tell the main session.
If the spellings of a path lead to more than one file, the `.exit` is not beside the answer or is the same file, or two
agents share a file, also as agents of two hand-backs, no answer counts and check says so; nor does one whose `.exit` is
older than the time of a stop line, of this or an older hand-back, that shows the wrapper running. What cannot be read
or looked up, or an answer replaced meanwhile, gives exit 2, but the exit code of a run with no result comes first: its
answer is not opened. A line after the next marker that lists the agent too is of that hand-back only, also when that one is
cancelled, and one in an entry that began before it is of none; an earlier one that is still open then ends only with its
`- Cancelled:` line. A marker later than the one of --marker, or a cancelled one later than any that is judged, gives exit 2 if it,
its line count or its agents cannot be read, if it counts more lines than log.md has, if its name and `Log:` line differ in the
number, if the number in its file name is 10**18 or more and it has a `Log: entry` line, or if cancelled and seen to be gone. YES
can still be false if a cancelled one is gone unseen, vanishes meanwhile, was altered by hand, has another number in an old `last
log entry:` line or too small a count (HANDED-BACK beside another --marker too). No answer path may be another's `.exit`.
A list that stopline cannot read ends in `stop failed`, outside this tool, and goes back to the owner.

Exit 2: a usage error, or something could not be read, listed, run or written. mark: 0 printed, 1 refused.
check: 0 when the answers are YES or DONE, then YES; else 1 (NO STOP too). stopline: 0 written, 1 no marker.
brief: 0 normal, 1 recovery. A next.md over 4096 bytes, or one that cannot be read, is a note only; mark refuses one over 6144.
"""
import argparse
import bisect
import copy
import hashlib
import json
import os
import re
import shlex
import stat
import subprocess
import sys
from collections import namedtuple
from datetime import datetime
from pathlib import Path

_KEEP = sys.dont_write_bytecode
sys.dont_write_bytecode = True      # the tool writes nothing beside what `stopline` says
_ROOT = Path(__file__).resolve().parent.parent
for _folder in (str(_ROOT), str(_ROOT / "tools")):
    if _folder not in sys.path:
        sys.path.insert(0, _folder)
import focus_check  # noqa: E402
import kit_version_check  # noqa: E402
from focus_check import Unreadable, list_folder, present, read_text  # noqa: E402
from kit_version_check import Parser, Usage, plain, put  # noqa: E402
from kumite_models import reader  # noqa: E402
from oversee_check import AGORA_LINE  # noqa: E402
sys.dont_write_bytecode = _KEEP

NEXT_LIMIT = 4096        # bytes of next.md; over it `mark` and `check` give advice
NEXT_MOST = 6144         # bytes of next.md; over it `mark` refuses
MARKER_FILE = re.compile(r"HANDED-BACK(?:\.([0-9]+))?")
FIELDS = ("Kit", "Time", "entry number", "line count", "sha256", "agents", "processes", "Result")
TASK_STATES = ("ended", "running", "unreadable")
LEAD_STATES = ("stopped", "running", "unreadable")
# (state before, state after) of the stop -> the words of the stop line
STOP_STATES = {
    ("ended", "ended"): "finished before the stop",
    ("ended", "running"): "finished before the stop",
    ("ended", "unreadable"): "finished before the stop",
    ("running", "ended"): "interrupted",
    ("running", "running"): "running",
    ("running", "unreadable"): "running before, unknown after",
    ("unreadable", "ended"): "unknown before, ended after",
    ("unreadable", "running"): "unknown before, running after",
    ("unreadable", "unreadable"): "unknown before and after",
}
STATE_WORDS = "|".join(re.escape(s) for s in sorted(set(STOP_STATES.values()), key=len, reverse=True))
ENDED = ("finished before the stop", "interrupted", "unknown before, ended after")
RUNS = ("running", "unknown before, running after")
ID_WORD = r"[A-Za-z0-9_.@-]+"
ID = re.compile(ID_WORD)
STOP_LINE = re.compile(r"(old lead stopped|stop failed) ([0-9]+):(.*)")
LEAD_PART = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}) (%s) (%s)" % (ID_WORD, "|".join(LEAD_STATES)))
PID_PART = re.compile(r"pid ([0-9]+) (%s)" % STATE_WORDS)
AGENT_PART = re.compile(r"(%s) (%s)" % (ID_WORD, STATE_WORDS))

# The lines of a marker: the exact form that `mark` prints, then the older ones.
LOG_FORM = "Log: entry %d, %d lines, sha256 %s"
RESULT_FORM = "Result: handed back | new files: %s (intent %d)"
LOG_NOW = re.compile(r"Log: entry ([0-9]+), ([0-9]+) lines, sha256 ([0-9a-f]{64})")
LOG_ENTRY = re.compile(r"^(?:- )?log:?\s+entry:?\s+([0-9]+)(?=[;,.]?(?:\s|$))", re.I)
LOG_SAYS = re.compile(r"\s*(?:- )?log:?\s+entry:?\s+0*([0-9]{1,18})", re.I)       # also in a line that is damaged behind it
LINE_COUNTS = (re.compile(r"(?<![\w.,-])([0-9]+)\s+lines?\b", re.I),
               re.compile(r"\blines:?\s+([0-9]+)(?=[;,.]?(?:\s|$))", re.I))
SHA_WORD = re.compile(r"sha256", re.I)
SHA = re.compile(r"sha256:?\s+([0-9a-f]{64})(?!\w)", re.I)
RESULT_NOW = re.compile(r"Result: handed back \| new files: (?:as listed|undeclared: \S.*) \(intent [0-9]+\)")
TIME_NOW = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}")
TIME_OLDER = re.compile(r"([0-9]{4}-[0-9]{2}-[0-9]{2})[ T]([0-9]{2}:[0-9]{2})(?::[0-9]{2})?"
                        r"(?:\s*(?:[+-][0-9:]{4,5}|[A-Z]{1,5}))?")
LOG_BULLET = re.compile(r"- (?:last\s+log\s+entry|log:|log\s+entry|log\.md:?\s|sha256:?\s)", re.I)
# A line that starts so is read in the form of `mark` only; `Time:` may have a zone.
NEW_LINE = re.compile(r"(kit|time|log|agents|processes|result):", re.I)
# The lines that `mark` prints, in their order; `Time:` also with one zone behind it, and one older line for no processes.
FORMS = tuple(re.compile(form) for form in (
    r"Kit: \S.*", r"Time: %s(?: ?(?:[+-](?:0[0-9]|1[0-4]):[0-5][0-9]|(?![AP]M\b)[A-Z]{1,5}))?" % TIME_NOW.pattern,
    LOG_NOW.pattern, "agents:(?: none)?", "processes:(?: none)?|(?i:background processes: none)", RESULT_NOW.pattern))
NEW_FORM = re.compile("|".join(form.pattern for form in FORMS))
STANDS_FOR = {"kit": ("Kit",), "time": ("Time",), "log": ("entry number", "line count", "sha256"),
              "agents": ("agents",), "processes": ("processes",), "result": ("Result",)}
HEADINGS = (("agents", re.compile(r"agents(?!\s+still\b)(?::|(?=\s)|$)", re.I)),
            ("processes", re.compile(r"processes:", re.I)))
OLDER_AGENTS = re.compile(r"(?:running|running\s+agents|agents\s+still\s+running):", re.I)
OLDER_PROCESSES = re.compile(r"background\s+processes", re.I)
AGENT_NOW = re.compile(r"- agent ([^:]+): (.+)")
PID_NOW = re.compile(r"- pid ([0-9]+): (.*) \| (.+)")
NONE = re.compile(r"none\.?", re.I)

ESCAPED = re.compile(r"\\x([0-9a-f]{2})|\\u([0-9a-f]{4})|\\U([0-9a-f]{8})")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
# White space other than a plain space, and control characters: a line of a marker holds none.
ODD = re.compile(r"[^\S ]|[\x00-\x1f\x7f-\x9f]")
# The lines by which an entry of the log settles something: each alone on its line, nothing else counts.
CORRECTION = "- Correction: written after hand-back %d, writer not known"
LATE_LINES = "- Late lines: %d-%d"
LATE_FILE = "- Late file: %s"
RESUME = "- Settling: resume %s (stop line %d)"
RESUMED = "- Settled: resumed %s: %s (stop line %d)"
NOT_RESUMED = "- Settled: not resumed %s: %s (stop line %d)"
NO_RESULT = "- Settled: run stopped at hand-back, no result: %s (stop line %d)"
CANCELLED = "- Cancelled: %s"
CANCELS = re.compile(r"- Cancelled: (HANDED-BACK(?:\.([0-9]{1,200}))?)")      # no file has a longer name
LATE_RANGE = re.compile(r"- Late lines: ([0-9]{1,18})-([0-9]{1,18})")
SETTLE = re.compile(r"- (?:Settling: resume (?P<resume>%s)|Settled: (?:(?:not )?resumed (?P<state>%s): \S(?:.*\S)?"
                    r"|run stopped at hand-back, no result: (?P<none>%s))) \(stop line (?P<k>[1-9][0-9]*)\)"
                    % (ID_WORD, ID_WORD, ID_WORD))
# The exit code of a run with no result: 124 or a number above 128.
NO_RESULT_EXIT = re.compile(r"0*(124|129|1[3-9][0-9]|[2-9][0-9]{2}|[1-9][0-9]{3,})")
STOP_AND_TELL = "stop and tell the main session"
WAIT_ACTION = "it keeps its row in next.md and its wait; start nothing in its place"
CORRECT_ACTION = "log it in one correction entry by its lines below, if there are any; never edit or remove it"
ASK_ACTION = "write and start nothing, ask the main session and end the turn"
LOG_LINE = "log it by its line below, if there is one"
# What ends a wait for something that could not be read.
READ_MARKER = ("read HANDED-BACK yourself and wait for all that it names; if you cannot tell what it names, tell the owner: "
               "only the owner's word ends this wait")
READ_STATE = ("read its state from the harness or the end of its transcript and call again with --task; "
              "if it cannot be read, only the owner can say that it ended (--task=%s=ended)")
AGAINST = "goes against the stop lines or the .exit file: read its state again; if it stays so, tell the main session"
READ_PS = "ps cannot be read: try again, or tell the owner"
# The kind of a reason -> what `handover.md` says to do.
ACTIONS = {
    "hash": STOP_AND_TELL,
    "marker": ASK_ACTION,
    "no stop line": ASK_ACTION,
    "stop failed": ASK_ACTION,
    "unreadable": WAIT_ACTION + "; tell the main session",
    "no state": "read its state from the harness or the end of its transcript; if it cannot be read, tell the main session",
    "running": WAIT_ACTION, "contrary": WAIT_ACTION,
    # an agent with an answer file is a CLI wrapper: it is never resumed
    "recover": "unless the log shows it done already: " + LOG_LINE + ", then, once its process group has ended, start it again "
               "under a fresh tag or the next run number, by the usual start rules and session limits",
    "no review": "it is `no valid review`, the usual fail; " + LOG_LINE,
    "saved": "its answer counts; " + LOG_LINE,
    "wrapper runs": WAIT_ACTION + "; " + LOG_LINE,
    "wrapper unknown": WAIT_ACTION + "; tell the main session; " + LOG_LINE,
    # for each agent that `Marker.names` does not know, whatever the kind of the reason
    "unlisted": "tell the main session: the marker does not show for sure what kind of agent it is",
    "unsettled": "read its state; if it still runs, log its `resumed` line below and send it nothing; if it ended before "
                 "its final answer, by no ordinary failure, and the log does not show it started again under a fresh tag "
                 "or run number, log its `resume` line, resume it by its id and log its `resumed` line if it then "
                 "runs; else log its `not resumed` line with the reason that holds",
    "after": CORRECT_ACTION,
}
# The free text of the `not resumed` line for an agent with an answer file.
WHY = {"no review": "no valid review", "saved": "its answer counts", "wrapper runs": "it runs and keeps its wait",
       "wrapper unknown": "its state is not known, it keeps its wait"}
# When the lines that `check` and `brief` print are written.
IN_CORRECTION = "in one correction entry (after any other new entry run check again: the range changes)"
IN_RESUME = "in an entry with no other field than Intent and Result"
IF_CANCELLED = "only if the main session says that this marker is cancelled"
# Where the main session finds what it may do then.
TELL = 'tell the main session (docs/hand-back.md, "Tell the main session")'
# What `left_to_do` prints when a line above is still to be written or a reason is open.
STEPS = """left to do, in this order:
  1. for each agent above the ONE line whose head fits it, then run check again before you write another, in an entry with \
no other field than Intent and Result; a reason below the second answer with no line above: tell the main session
  2. for lines and files: one correction entry with the Correction line and each Late line above; a Cancelled line only \
when the main session says so
  3. run check again; rename nothing before it says so"""
NOT_JUDGED = "left to do: nothing was judged: write and rename nothing, tell the main session"

Agent = namedtuple("Agent", "id answer")            # answer None: `no file`; "": not known, from an older form
Process = namedtuple("Process", "pid command output")
# agent: the id it is about; left: what the stop line it is about leaves out; write: [(when, line to write in the log)]
Reason = namedtuple("Reason", "kind text agent left write", defaults=(None, (), ()))


class Failed(Exception):
    """Something could not be written; the run ends with exit 2."""


def one_line(text):
    """The text as `put` prints it, with control characters escaped too."""
    return CONTROL.sub(lambda m: "\\x%02x" % ord(m.group()), plain(text))


def shown(path):
    """A path as it is printed: a space at its end is escaped, since the end of a line of the log does not count."""
    return re.sub(r" +\Z", lambda m: "\\x20" * len(m.group()), one_line(path))


# -- the log ---------------------------------------------------------------

class Entry:
    def __init__(self, parsed, first, last, lines):
        self.number = parsed.number
        self.fields = parsed
        self.first = first
        self.last = last
        self.lines = [line.strip(" ") for line in lines]      # as `focus_check` splits them, less the head
        self.settling = [found for found in map(SETTLE.fullmatch, self.lines) if found]
        others = [focus_check.FIELD.match(line.strip()) for line in self.lines if not SETTLE.fullmatch(line)]
        self.bare = all(found.group(1).strip() in ("Intent", "Result") for found in others if found)

    def resumes(self, ids):
        """True for an entry with a line on one of these ids and no other fields than Intent and Result."""
        return self.bare and any((found["resume"] or found["state"] or found["none"]) in ids for found in self.settling)

    def ranges(self):
        return [tuple(map(int, found.groups())) for found in map(LATE_RANGE.fullmatch, self.lines) if found]


class Log:
    def __init__(self, text):
        self.data = text.encode("utf-8")
        self.feeds = self.data.count(b"\n")
        self.raw = [part for part in re.split(b"(?<=\n)", self.data) if part]
        self.total = len(self.raw)
        # `focus_check` counts the lines of str.splitlines(); a marker counts line feeds
        at, number = [], 1
        for part in text.splitlines(True):
            at.append(number)
            number += part.count("\n")
        parsed = focus_check.read_log(text)[0]
        heads = [at[e.line - 1] for e in parsed]
        rows, ends = text.splitlines(), [e.line - 1 for e in parsed[1:]] + [None]
        self.entries = [Entry(e, head, max(head, after - 1), rows[e.line:end])
                        for e, head, after, end in zip(parsed, heads, heads[1:] + [self.total + 1], ends)]
        # kept for the questions of each marker
        self.firsts = [e.first for e in self.entries]
        self.filled = [n for n in range(1, self.total + 1) if not self.blank(n)]
        self.hashed = bool(parsed) and rows[parsed[0].line - 1].startswith("#")

    def sha(self, count):
        """The sha256 of the first `count` lines, None if there are fewer."""
        if count > self.total:
            return None
        return hashlib.sha256(b"".join(self.raw[:count])).hexdigest()

    def blank(self, number):
        return not self.raw[number - 1].strip(b" \t\r\n")

    def spans(self, numbers):
        """`31-33, 40-40` for a sorted list of line numbers; blank lines between two of them split nothing."""
        out = []
        for n in numbers:
            if out and all(self.blank(k) for k in range(out[-1][1] + 1, n)):
                out[-1][1] = n
            else:
                out.append([n, n])
        return ", ".join("%d-%d" % (a, b) for a, b in out)

    def last_marked(self, count):
        """The number of the last entry in the first `count` lines, None if there is none."""
        if self.hashed:     # a beginning with no Intent yet is read in the other form
            entries = focus_check.read_log(b"".join(self.raw[:count]).decode("utf-8"))[0]
        else:               # no `##` entry holds an Intent, so each beginning is read in the form of the whole
            entries = self.entries[:bisect.bisect_right(self.firsts, count)]
        return entries[-1].number if entries else None

    def after(self, count):
        return [e for e in self.entries if e.first > count]

    def foreign(self, count, resume):
        """The lines after `count` that are not blank and not of an entry for which `resume` is true."""
        own, other = set(), set()       # a line can be of two entries: `focus_check` also splits at a lone carriage return
        for e in self.after(count):
            (own if resume(e) else other).update(range(e.first, e.last + 1))
        own -= other
        return [n for n in self.filled[bisect.bisect_right(self.filled, count):] if n not in own]


# -- the marker --------------------------------------------------------------

class Marker:
    """The fields of one marker. `state` gives ok, older, missing or unreadable for each."""

    def __init__(self, name, text):
        self.name = name
        self.found = {field: [] for field in FIELDS}    # field -> [(value, in the form of `mark`)]
        self.bad = set()
        self.blocks = []                                # [heading, exact, saw none, items]
        self.older = {"agents": [], "processes": []}    # the texts of the older lines
        self.lines = text.split("\n")
        self.read(self.lines)
        self.agents = self.collect("agents")
        self.processes = self.collect("processes")
        self.collect_older()
        self.state = {field: self.judge(field) for field in FIELDS}
        self.number = self.value("entry number")
        self.count = self.value("line count")
        self.sha = self.value("sha256")

    def value(self, field):
        return self.found[field][0][0] if self.state[field] in ("ok", "older") else None

    def judge(self, field):
        found = self.found[field]
        if field in self.bad or len({value for value, _ in found}) > 1:
            return "unreadable"
        if not found:
            return "missing"
        return "ok" if any(exact for _, exact in found) else "older"

    def add(self, field, value, exact):
        self.found[field].append((value, exact))
        if self.odd:
            self.bad.add(field)

    def check_form(self):
        """If the marker is whole in the form of `mark`: this marker with the entry number, the line count, the agents
        and the processes of just these lines, else None. For the first answer only: it changes no field."""
        at, below, seen = -1, None, set()       # below: the list whose items may stand here
        whole = copy.copy(self)
        whole.agents, whole.processes = [], []
        whole.state = dict(self.state, **{f: "ok" for f in ("entry number", "line count", "agents", "processes")})
        if any(ODD.search(line) or line != line.strip() for line in self.shown_lines()):
            return None
        lines = [plain(line) for line in self.shown_lines()]
        found = [next((k for k, form in enumerate(FORMS) if form.fullmatch(line)), None) for line in lines]
        for line, place, after in zip(lines, found, found[1:] + [len(FORMS)]):
            if place is None:
                item = parse_item(below, line) if below else None
                if item is None or item[0] in seen or not printable(line, item):
                    return None
                seen.add(item[0])
                getattr(whole, below).append(item)
                continue
            if place != at + 1 or not (place in (3, 4) or printable(line)):
                return None
            if line in ("agents:", "processes:") and after is not None:
                return None         # a heading with no item below it
            at, seen = place, set()
            log = LOG_NOW.fullmatch(line)
            if log:
                whole.number, whole.count = int(log.group(1)), int(log.group(2))
            below = line[:-1] if line in ("agents:", "processes:") else None
        return whole if at == len(FORMS) - 1 else None

    def entry_numbers(self):
        """Every entry number that the marker gives, in its field and in each line that begins like the `Log:` line."""
        return ({self.number} | {int(found.group(1)) for found in map(LOG_SAYS.match, self.lines) if found}) - {None}

    def gives(self, number):
        """True if the marker gives this entry number in any line, also in an older form, in its Result or in a line that is
        damaged elsewhere. Only for the new name of another marker."""
        lines = [plain(ODD.sub(" ", line)).strip() for line in self.lines if not (AGENT_NOW.fullmatch(line) or PID_NOW.fullmatch(line))]
        said = [n for line in lines for form in (LOG_ENTRY, focus_check.LAST_ENTRY, focus_check.REF) for n in form.findall(line)]
        return number in self.entry_numbers() or str(number) in [n.lstrip("0") or "0" for n in said]     # no int: of any length

    def other_number(self):
        """The largest entry number that the marker gives and its file name does not, None if the two agree or one is not
        there."""
        named = MARKER_FILE.fullmatch(self.name).group(1)
        return max(self.entry_numbers() - {int(named)}, default=None) if named else None

    def shown_lines(self):
        """The lines that are not blank: the notes show all of them for a marker that is not whole."""
        return [line for line in self.lines if line.strip()]

    def read(self, lines):
        block, run = None, False    # run: in the `- ` lines right below an older line of agents
        for raw in lines:
            # white space at the ends never hides a line; `- ` alone is still an item, `-` is none
            text = ODD.sub(" ", raw).lstrip()
            line, bullet = plain(text.rstrip()), text.startswith("- ")
            # then each field the line gives is unreadable; so too after a dash alone, where a space would make an item
            self.odd = bool(ODD.search(raw.strip()) or ODD.match(raw.lstrip(), 1))
            older = OLDER_AGENTS.match(line)
            run = bool(older or (run and bullet))
            if run:
                self.older["agents"].append(line[older.end() if older else 1:].strip())
            elif OLDER_PROCESSES.match(line):
                self.older["processes"].append(line.partition(":")[2].strip())
            if run or OLDER_PROCESSES.match(line):
                if self.odd:
                    self.bad.add("agents" if run else "processes")
                block = None
                continue
            new = NEW_LINE.match(line)
            if new and (self.odd or not NEW_FORM.fullmatch(line)):
                fields = STANDS_FOR[new.group(1).lower()]
                self.bad.update(fields)
                if fields[0] not in ("agents", "processes"):    # the items below these two are still read
                    continue
            bare = line[2:].lstrip() if bullet else line
            if self.word(line, bare, bullet):
                block = None
                continue
            heading = None
            for name, pattern in HEADINGS:
                found = pattern.match(bare)
                # below a `- ` only a heading with its colon counts, and `processes:` starts its line
                if found and not (bullet and (name == "processes" or not found.group().endswith(":"))):
                    heading = (name, found.group(), bare[found.end():].strip())
                    break
            if heading:
                if self.odd:
                    self.bad.add(heading[0])
                block = [heading[0], line in (heading[0] + ":", heading[0] + ": none"), False, []]
                self.blocks.append(block)
                self.inline(block, heading[2])
            elif bullet and block and not LOG_BULLET.match(line):
                self.item(block, line)
            else:
                self.numbers(line)
        self.odd = False    # what is added from here on is of no single line

    def word(self, line, bare, bullet):
        """Kit, Time and Result; True if the line is one of them."""
        found = re.match(r"(kit|time|result)(:|\s|$)\s*(.*)", bare, re.I)
        if not found or (bullet and found.group(2) != ":"):
            return False
        field, value = found.group(1).capitalize(), found.group(3)
        if field == "Kit":
            if found.group(2) != ":" and len(value.split()) != 1:
                return False
            if not value:
                self.bad.add(field)
            self.add(field, value, line.startswith("Kit: "))
        elif field == "Time":
            older = TIME_OLDER.match(value)
            text = "%s %s" % older.groups() if older else ""
            try:
                datetime.strptime(text, "%Y-%m-%d %H:%M")
            except ValueError:
                self.bad.add(field)
            rest = value[older.end():].strip() if older else ""
            if rest and rest[0] not in ";,":
                self.bad.add(field)
            self.add(field, text, line.startswith("Time: ") and TIME_NOW.fullmatch(value) is not None)
            self.numbers(line)
        else:
            refs = focus_check.REF.findall(value)
            if not re.match(r"handed back\b", value, re.I) or len(refs) != 1 or focus_check.new_files_problem(value):
                self.bad.add(field)
            files = focus_check.NEW_FILES.search(value)
            if focus_check.undeclared(line):
                # `NEW_FILES` drops the white space around its value; more than one space on a side belongs to a path
                found = focus_check.NEW_FILES.search(line)
                rest = line[found.end(1):]
                end = found.end(1) + len(rest) - len(rest.lstrip())
                paths = re.fullmatch(r" ?(.*?) ?", line[found.start(1) + len("undeclared:"):end]).group(1)
                if any(bad_path(p) for p in paths.split(", ")):
                    self.bad.add(field)
            self.add(field, (int(refs[0]) if refs else None, files.group(1) if files else None),
                     RESULT_NOW.fullmatch(line) is not None)
        return True

    def numbers(self, line):
        """The entry number, the line count and the sha256, together or apart."""
        now = LOG_NOW.fullmatch(line)
        if now:
            self.add("entry number", int(now.group(1)), True)
            self.add("line count", int(now.group(2)), True)
            self.add("sha256", now.group(3), True)
            return
        entries = focus_check.LAST_ENTRY.findall(line)
        if len(entries) != len(focus_check.SAYS_LAST.findall(line)):
            self.bad.add("entry number")
        for value in entries + LOG_ENTRY.findall(line):
            self.add("entry number", int(value), False)
        for pattern in LINE_COUNTS:
            for value in pattern.findall(line):
                self.add("line count", int(value), False)
        shas = SHA.findall(line)
        if len(shas) != len(SHA_WORD.findall(line)):
            self.bad.add("sha256")
        for value in shas:
            self.add("sha256", value.lower(), False)

    def inline(self, block, text):
        """The entries on the line of the heading itself."""
        if NONE.fullmatch(text):
            block[2] = True
        elif text:
            block[3].append(None)

    def item(self, block, line):
        """One entry of a list; None stands for one that cannot be parsed."""
        block[3].append(None if self.odd else parse_item(block[0], line))

    def collect(self, field):
        """The items of a list field; it also records the field as found or as unreadable."""
        items = []
        for name, exact, none, listed in self.blocks:
            if name != field:
                continue
            good = [i for i in listed if i is not None]
            if len(good) != len(listed) or none == bool(listed) or len({i[0] for i in good}) != len(good):
                self.bad.add(field)
            self.add(field, tuple(sorted(tuple(part or "" for part in i) for i in good)), exact)
            items += [i for i in good if i[0] not in {k[0] for k in items}]
        return items

    def collect_older(self):
        """The older lines: `none` or the ids of agents, `none` or unreadable for processes."""
        texts = self.older["agents"]
        if texts:
            named = [t.split()[0].rstrip("`:,;.").lstrip("`") for t in texts if t and not NONE.fullmatch(t)]
            good = [i for i in dict.fromkeys(named) if ID.fullmatch(i)]
            if len(good) != len(named) or (self.found["agents"] and (named or self.agents or not any(texts))):
                self.bad.add("agents")
            self.add("agents", tuple(sorted(named)), False)
            self.agents += [Agent(i, "") for i in good if i not in self.ids()]
        texts = self.older["processes"]
        if any(not NONE.fullmatch(t) for t in texts) or (texts and self.processes):
            self.bad.add("processes")
        self.older_processes = bool(texts) and "processes" not in self.bad      # rule R3: not the field, enough for C2

    def ids(self):
        return [a.id for a in self.agents]

    def names(self, agent):
        """True if the marker shows for sure what kind of agent this id is: only then may the brief say what to do."""
        return self.state["agents"] in ("ok", "older") and not self.older["agents"] and agent in self.ids()

    def unreadable_lists(self):
        return [field for field in ("agents", "processes") if self.state[field] == "unreadable"]

    def field_reasons(self):
        return [Reason("marker", "marker: field %s %s" % (field, self.state[field]))
                for field in FIELDS if self.state[field] in ("missing", "unreadable")]

    def older_notes(self):
        return (["note: marker: field %s in an older form" % f for f in FIELDS if self.state[f] == "older"]
                + ["note: marker: %s: answer file not read from an older form" % a.id
                   for a in self.agents if a.answer == ""])


def parse_item(name, line):
    """The agent or process of one line below `agents:` or `processes:`, None if it is not in the form of `mark`."""
    found = (AGENT_NOW if name == "agents" else PID_NOW).fullmatch(line)
    if not found or bad_path(found.group(found.lastindex)) or not ID.fullmatch(found.group(1)):
        return None
    if name == "processes":
        return Process(str(int(found.group(1))), found.group(2), found.group(3))
    return Agent(found.group(1), None if found.group(2) == "no file" else found.group(2))


def is_pid(text):
    """True for a pid as `mark` takes it."""
    return re.fullmatch(r"[1-9][0-9]*", text) is not None


def printable(line, item=None):
    """True if `mark` can print the values of a line that has its form: an item, or `Kit:`, `Time:`, `Log:`, `Result:`."""
    if not line.startswith("Kit:") and focus_check.SAYS_LAST.search(line):
        return False
    if item:
        return isinstance(item, Agent) or (is_pid(PID_NOW.fullmatch(line).group(1)) and item.command == item.command.strip())
    one = Marker("", line)
    if "unreadable" in one.state.values():      # a time that does not exist, or a path that `mark` refuses
        return False
    if line.startswith("Log:"):
        return line == LOG_FORM % (one.number, one.count, one.sha)
    if line.startswith("Result:"):
        intent, files = one.value("Result")
        return line == RESULT_FORM % (files, intent)
    return True


# -- the stop lines ------------------------------------------------------------

class StopLine:
    def __init__(self, success, rest):
        self.success = success
        self.agents = []    # [(id, state)]
        self.pids = []      # [(pid, state)]
        parts = [part.strip() for part in rest.split(";")]
        lead = LEAD_PART.fullmatch(parts[0])
        self.lead_state = lead.group(3) if lead else None
        # in nanoseconds, as `filled` gives them: a float would round a time just before the minute up to it
        self.time = int(datetime.strptime(lead.group(1), "%Y-%m-%d %H:%M").timestamp()) * 10 ** 9 if lead else None
        for part in parts[1:]:
            pid, agent = PID_PART.fullmatch(part), AGENT_PART.fullmatch(part)
            if pid:
                self.pids.append((str(int(pid.group(1))), pid.group(2)))
            elif agent:
                self.agents.append(agent.groups())

    def problem(self, marker):
        """None if the line is a success for this marker, else why not."""
        if not self.success:
            return "is `stop failed`"
        if self.lead_state != "stopped":
            return "does not show the lead as stopped"
        left = self.left_out(marker)
        if left:
            return "leaves out " + ", ".join(left)
        # what an unreadable field lists is not known, so no line is known to show it all
        lists = marker.unreadable_lists()
        return "is no success: field %s of the marker unreadable" % " and ".join(lists) if lists else None

    def left_out(self, marker):
        """What the marker lists and a line that is otherwise a success does not show."""
        if not self.success or self.lead_state != "stopped":
            return []
        left = ([i for i in marker.ids() if i not in [k for k, _ in self.agents]]
                + ["pid " + p.pid for p in marker.processes if p.pid not in [k for k, _ in self.pids]])
        return list(dict.fromkeys(left))    # an unreadable field may list one twice


def cut(state):
    """True for a state of a stop line that a log entry has to settle."""
    return state == "interrupted" or "unknown" in state


def stop_lines(text, number, older=False, kept=None):
    """The stop lines of one marker, in the order of the file; with `older` also those of the markers before it. `kept`
    holds, for this one text, the lines in the form of a stop line and what each that was asked for says."""
    found, kept = [], {} if kept is None else kept
    if "matches" not in kept:
        kept["matches"] = [m for m in (STOP_LINE.fullmatch(line.rstrip("\r")) for line in plain(text).split("\n")) if m]
    for match in kept["matches"]:
        if int(match.group(2)) == number or older and int(match.group(2)) < number:
            if match not in kept:
                kept[match] = StopLine(match.group(1) == "old lead stopped", match.group(3))
            found.append(kept[match])
    return found


# -- files and processes ---------------------------------------------------------

def read_ps(pid):
    """(running, ended or unreadable; the command `ps` shows)."""
    try:
        done = subprocess.run(["ps", "-p", pid, "-o", "pid=,command="], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
    except (OSError, ValueError, subprocess.SubprocessError):
        return "unreadable", None
    if done.returncode == 1 and not done.stdout.strip() and not done.stderr.strip():
        return "ended", None
    # only the line feed that `ps` adds and plain spaces are no part of the command
    found = re.fullmatch(r"\s*([0-9]+)(?:\s(.*?))??\n?", done.stdout.decode("utf-8", "backslashreplace"), re.S)
    if found and found.group(1) == pid:
        return "running", ODD.sub("?", found.group(2) or "").strip(" ")
    return "unreadable", None


def scan_folder(folder, skip=()):
    """[(path from the folder, modification time)] of every regular file below it, less the paths in `skip`: what they
    name is not looked at."""
    found, todo = [], [""]
    while todo:
        below = todo.pop()
        for name in list_folder(os.path.join(folder, below)):
            path = os.path.join(below, name)
            if path in skip:
                continue
            try:
                info = os.lstat(os.path.join(folder, path))
            except (OSError, ValueError) as exc:
                raise Unreadable(os.path.join(folder, path), exc)
            if stat.S_ISDIR(info.st_mode):
                todo.append(path)
            elif stat.S_ISREG(info.st_mode):
                found.append((path, info.st_mtime_ns))
    return sorted(found)


def look(path):
    """The stat of a path, None if nothing is there; any other error raises."""
    try:
        return os.stat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, ValueError) as exc:
        raise Unreadable(path, exc)


def opened(path, size=-1):
    """(stat, the text or the first `size` bytes) of a regular file, from one opening; None if the open finds no file."""
    try:
        fd = os.open(path, focus_check.OPEN_FLAGS)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, ValueError) as exc:
        raise Unreadable(path, exc)
    try:
        with open(fd, "rb") as file:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise Unreadable(path, "not a regular file")
            data = file.read(size)
            return os.fstat(fd), data if size > 0 else data.decode("utf-8")
    except (OSError, ValueError) as exc:
        raise Unreadable(path, exc)


def follow(path):
    """Raises for a lookup that fails, also when a link leads below a plain file, which `opened` hides."""
    try:
        os.stat(path)
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as exc:
        raise Unreadable(path, exc)


def near_name(answer):
    """The wrong name that an `.exit` file is given: the answer file's name without its ending."""
    return os.path.splitext(answer)[0] + ".exit"


def whole(path):
    """The path from the root, with nothing collapsed: a `..` behind a link stays what it is."""
    return os.path.join(os.getcwd(), path)


def word(path, other):
    """The path as one word of a shell command, `other` if it would not be printed as it is."""
    text = shlex.quote(path)
    return text if shown(text) == text else other


def climbs(path):
    return ".." in path.split("/")


def spellings(folder, path):
    """The paths a marker can mean: as written, and with the escapes of `put` undone."""
    undone = ESCAPED.sub(lambda m: chr(int(next(g for g in m.groups() if g), 16)), path)
    return [os.path.join(folder, p) for p in ([path] if undone == path else [path, undone])]


def named_files(marker):
    """The answer files, their `.exit` files and the output files that a marker names."""
    return ([a.answer + end for a in marker.agents if a.answer for end in ("", ".exit")]
            + [p.output for p in marker.processes])


def newer_files(folder, marker, scanned):
    """The files newer than the marker, less those it names in the plain spelling: nothing is normalised,
    since `x/.` names no file `x`."""
    bases = (folder, os.path.realpath(folder))
    own = {p for base in bases for name in named_files(marker) for p in spellings(base, name)}
    return [path for path, changed in scanned
            if changed > marker.changed and not any(os.path.join(base, path) in own for base in bases)
            and not path.startswith("stop" + os.sep)
            and path not in ("log.md", "inbox.md", "HALT") and not MARKER_FILE.fullmatch(path)]


def open_marker(folder, name):
    path = os.path.join(folder, name)
    try:
        info = os.lstat(path)
    except (OSError, ValueError) as exc:
        raise Unreadable(path, exc)
    if not stat.S_ISREG(info.st_mode):
        raise Unreadable(path, "not a regular file")
    text = read_text(path)
    try:
        marker = Marker(name, text)
    except ValueError as exc:       # a number with more digits than `int` takes
        raise Unreadable(path, exc)
    marker.changed = info.st_mtime_ns
    return marker


def cancelled_markers(folder, names, log):
    """(the markers of these names, {name: why} for each that cannot be read, {name: line of the log} for each that the
    log cancels from that line on and that is not there). A number with no entry before that line was never a marker."""
    found, unsure, gone = [], {}, {}
    for name in names:
        try:
            found.append(open_marker(folder, name))
        except Unreadable as exc:
            unsure[name] = exc
    for e in log.entries:
        for name, number in (m.groups() for m in map(CANCELS.fullmatch, e.lines) if m):
            known = number is None or any(o.number == int(number) for o in log.entries if o.first < e.first)
            if known and not present(os.path.join(folder, name)):
                gone[name] = e.first
    return found, unsure, gone


# -- the two answers ---------------------------------------------------------------

class View:
    """What `check` and `brief` read: the log, the inbox, the markers and the files."""
    others = newest = dropped = ()     # the other open markers; HANDED-BACK, if another one is judged; the cancelled ones
    unsure = gone = {}      # the cancelled ones that cannot be read, and those that are not there

    def __init__(self, args):
        self.folder = args.focus
        self.saved = args.saved
        self.lead_ended = args.lead_state == "ended"
        self.log = Log(read_text(os.path.join(self.folder, "log.md")))
        self.log_changed = os.stat(os.path.join(self.folder, "log.md")).st_mtime_ns
        self.marker, self.tasks = pick_marker(args)
        self.unread = []        # pids that `ps` could not read
        if self.marker is None:
            return
        self.whole = self.marker.check_form()
        self.first = self.whole or self.marker      # what the first answer reads
        inbox = os.path.join(self.folder, "inbox.md")
        self.inbox_data = read_text(inbox).encode("utf-8") if present(inbox) else None
        self.inbox = (self.inbox_data or b"").decode("utf-8")
        for path in named_files(self.first):
            self.look(path)
        scanned = scan_folder(self.folder)
        self.newer = newer_files(self.folder, self.first, scanned)
        self.newest = ([open_marker(self.folder, "HANDED-BACK")] if self.marker.name != "HANDED-BACK"
                       and present(os.path.join(self.folder, "HANDED-BACK")) else [])
        names = [name for name in list_folder(self.folder) if MARKER_FILE.fullmatch(name) and name != self.marker.name]
        self.others = [open_marker(self.folder, name) for name in names if name != "HANDED-BACK" and not self.cancelled(name)]
        self.dropped, self.unsure, self.gone = cancelled_markers(self.folder, filter(self.cancelled, names), self.log)

    def look(self, path):
        """What `stat` says of each spelling of a listed path."""
        return [look(p) for p in spellings(self.folder, path)]

    def files(self, path):
        """Which file each spelling of a listed path leads to, None for none."""
        return [info and (info.st_dev, info.st_ino) for info in self.look(path)]

    def filled(self, path):
        """The modification time, in nanoseconds, of a listed regular file of which one byte can be read, else None; for
        the `.exit` file of an agent as `record` judges it."""
        for agent in self.marker.agents:
            if agent.answer and path == agent.answer + ".exit":
                return self.record(agent)[0] if self.record(agent)[1] else None
        found = [opened(p, 1) for p in spellings(self.folder, path)]
        seen = vars(self).get("records", {}).get((path,))       # the answer that `record` paired with its `.exit`
        now = [one and (one[0].st_dev, one[0].st_ino) for one in found]
        if now != self.files(path) or seen and seen != now:     # the path is looked at again after the read
            raise Unreadable(path, "it was replaced while it was read")
        return next((one[0].st_mtime_ns for one in found if one and one[1]), None)

    def record(self, agent):
        """(time, code, split) of the `.exit` file of an agent, one opening of each spelling for the whole run. The code is
        the number that is all its text, None with no file, else "": no end is shown. `split`: the spellings do not lead
        to one answer file and one `.exit` beside it, or another agent has one of the two; that shows no end either."""
        path, known = agent.answer + ".exit", vars(self).setdefault("records", {})
        if path not in known:
            paths, first = spellings(self.folder, path), self.files(agent.answer)
            found = list(map(opened, paths))
            lost = [p for p, one in zip(paths, found) if not one]
            links = any([present(p) for p in lost])     # raises for a failed lookup, as `follow` does
            [follow(p) for p in lost]
            exits, answers = [one and (one[0].st_dev, one[0].st_ino) for one in found], self.files(agent.answer)
            mates = {a.answer for m in (self.marker, *self.others, *self.newest) for a in m.agents if a.id != agent.id}
            theirs = {file for answer in mates if answer for end in ("", ".exit") for file in self.files(answer + end)}
            split = (any(len({*files} - {None}) > 1 for files in (exits, answers)) or {*exits} & {*answers} - {None}
                     or {*exits, *answers} & theirs - {None}
                     or any(exits) and (links
                                        or any(answers) and not any(e and a for e, a in zip(exits, answers))))
            texts = {one[1].strip() for one in found if one}
            good = not split and len(texts) == 1 and re.fullmatch("[0-9]+", min(texts))
            if not (good and NO_RESULT_EXIT.fullmatch(min(texts))):     # a link can lead below a plain file: that raises
                [follow(p) for p in spellings(self.folder, agent.answer)]
            if good and first != answers and not NO_RESULT_EXIT.fullmatch(min(texts)):
                raise Unreadable(agent.answer, "it was replaced while its .exit file was read")
            when = max((one[0].st_mtime_ns for one in found if one), default=None)
            known[agent.answer,], known[path] = answers, (when, min(texts) if good else "" if texts else None, bool(split))
        return known[path]

    def code(self, marker, agent):
        """The code of `record`; "" for a file older than the time of a stop line, of this or an older hand-back, that shows
        the wrapper running."""
        wrote, code, _ = self.record(agent)
        ran = [line.time for line in self.stops(marker, True) for i, state in line.agents
               if i == agent.id and state in RUNS]
        return "" if code and any(when is None or wrote < when for when in ran) else code

    def no_result(self, agent, marker=None):
        """The exit code of an agent whose `.exit` file shows a run with no result, else None."""
        found = NO_RESULT_EXIT.fullmatch(self.code(marker or self.marker, agent) or "")
        return found.group(1) if found else None

    def cancelled(self, name):
        return any(CANCELLED % name in e.lines for e in self.log.entries)

    def saved_reasons(self):
        count, sha = self.saved
        if self.log.sha(count) == sha:
            return []
        return [Reason("hash", "log.md: the first %d lines do not have the saved sha256" % count)]

    def stops(self, marker, older=False):
        if marker.number is None:
            return []
        kept = vars(self).setdefault("stops_kept", {})      # the inbox is read once
        if (marker.number, older) not in kept:
            kept[marker.number, older] = stop_lines(self.inbox, marker.number, older, kept)
        return kept[marker.number, older]

    def late(self, marker):
        """The lines after the marker's count, less the resume entries for an agent of the marker or its stop lines."""
        ids = marker.ids() + [agent for line in self.stops(marker) for agent, _ in line.agents]
        return self.log.foreign(marker.count, lambda e: e.resumes(ids))

    def corrections(self, marker):
        if marker.number is None or marker.count is None:
            return []
        return [e for e in self.log.after(marker.count) if CORRECTION % marker.number in e.lines]

    def correct_lines(self, marker):
        """What to write for the late lines, () if a correction entry covers them."""
        lines = self.late(marker)
        if marker.number is None or not lines or any(self.covers(e, lines) for e in self.corrections(marker)):
            return ()
        return ((IN_CORRECTION, CORRECTION % marker.number), (IN_CORRECTION, LATE_LINES % (lines[0], self.log.total)))

    def correct_file(self, marker, path):
        """What to write for a late file, () if a correction entry names it."""
        line = LATE_FILE % shown(path)
        if marker.number is None or any(line in e.lines for e in self.corrections(marker)):
            return ()
        return ((IN_CORRECTION, CORRECTION % marker.number), (IN_CORRECTION, line))

    def next_count(self, marker, agent, dropped=()):
        """The line count of the next marker that lists this agent too, None if there is none: from there on a line on the
        agent is of that hand-back, and so is its state. With `dropped` a cancelled one bounds the lines too."""
        return min((m.count for m in (self.marker, *self.others, *self.newest, *dropped) if None not in (m.count, marker.count)
                    and m.count > marker.count and agent in m.ids()), default=None)

    def bounded(self, marker):
        """Raises if a marker later than this one, cancelled or not, does not show from which line on it bounds which agents:
        which lines are of this one is then not known. Beside another marker of the call an open one has its own reason.
        A marker with two numbers is later if one of them is. A HANDED-BACK that is gone is older than its cancel line."""
        number = MARKER_FILE.fullmatch(marker.name).group(1) or marker.number
        why = "its line count (log.md has %d lines) or its agents" % self.log.total
        doubts = [(name, 0, exc) for name, exc in self.unsure.items()]
        doubts += [(name, 0, Unreadable(os.path.join(self.folder, name), "the log cancels it and it is not there"))
                   for name, line in self.gone.items()
                   if name != "HANDED-BACK" or marker.count is None or marker.count < line]
        for m in (*self.dropped, *self.newest, *(self.others if marker is self.marker else ())):
            own = m.other_number()
            if own is not None or m.count is None or m.count > self.log.total or m.state["agents"] not in ("ok", "older"):
                doubts.append((m.name, own or 0, Unreadable(
                    os.path.join(self.folder, m.name), why if own is None else "its file name is not of entry %d" % own)))
        for name, own, exc in doubts:
            later = MARKER_FILE.fullmatch(name).group(1)
            if number is not None and (later is None or max(int(later), own) > int(number)):    # HANDED-BACK is the newest
                raise exc

    def own(self, marker, agent):
        """The entries that can settle this agent for this marker: none with a line after the next marker's count."""
        end = self.next_count(marker, agent, self.dropped)
        return [e for e in self.log.after(marker.count)
                if end is None or all(map(self.log.blank, range(end + 1, e.last + 1)))] if marker.count is not None else []

    def task(self, marker, agent):
        return self.tasks.get(agent) if self.next_count(marker, agent) is None else None

    def last_line(self, marker, agent, k):
        """The last line of the log on this agent and the k-th stop line, None if there is none."""
        return ([None] + [f.group() for e in self.own(marker, agent) for f in e.settling
                          if agent in (f["resume"], f["state"], f["none"]) and f["k"] == str(k)])[-1]

    def settled(self, marker, agent, k):
        """True if that last line is one of `settle_lines` for what is seen now, or in the one free form of the help."""
        last, kind = self.last_line(marker, agent, k), self.kind(marker, agent)
        if last is None or last == RESUME % (agent, k):
            return False
        free = kind == "unsettled" and self.task(marker, agent) not in ("running", "unreadable")
        if self.next_count(marker, agent) is not None and not any(
                i == agent and state in ENDED for line in self.stops(marker) for i, state in line.agents):
            # the next hand-back took its wait over
            free = free or last in [NOT_RESUMED % (agent, WHY["wrapper " + what], k) for what in ("runs", "unknown")]
        return (free and last.startswith("- Settled: not resumed ")
                or last in [line for _, line in self.settle_lines(marker, kind, agent, k)])

    def kind(self, marker, agent):
        """The kind of what is left of an agent that a stop line shows; `contrary`, for the marker of this call: AGAINST."""
        listed = next((a for a in marker.agents if a.id == agent), None)
        if not listed or not listed.answer:
            return "unsettled"
        shown = [state for line in self.stops(marker) for i, state in line.agents if i == agent]
        state = self.tasks.get(agent) if shown and marker.name == self.marker.name else None
        against = (set(shown) & set(ENDED) or self.code(marker, listed) if state == "running"
                   else state == "ended" and shown[-1] in RUNS and not self.code(marker, listed))
        return "contrary" if against else self.left(marker, listed)

    def settle_lines(self, marker, kind, agent, k):
        """What to write for an agent that the k-th stop line shows; printed only if `Marker.names` knows the agent."""
        if kind in ("recover", "contrary"):
            return ((IN_RESUME, NO_RESULT % (agent, k)),) if kind == "recover" else ()
        if kind != "unsettled":
            return ((IN_RESUME, NOT_RESUMED % (agent, WHY[kind], k)),)
        runs = ("if agent %s runs, also after a resume" % agent, RESUMED % (agent, "running", k))
        state = self.task(marker, agent)
        if state == "running":
            return (runs,)
        if state == "unreadable":
            return (("if the state of agent %s cannot be read" % agent,
                     NOT_RESUMED % (agent, "its state cannot be read", k)),)
        again = [NO_RESULT % (agent, k)] if any(RESUME % (agent, k) in e.lines for e in self.own(marker, agent)) else []
        return (*(("if agent %s ended again before its answer" % agent, line) for line in again),
                ("before a resume of agent %s" % agent, RESUME % (agent, k)), *(() if state == "ended" else (runs,)),
                ("if agent %s ended with its final answer; for another reason not to resume it, that reason" % agent,
                 NOT_RESUMED % (agent, "it ended with its final answer", k)))

    def recover_lines(self, marker, kind, agent):
        """What to write for an agent with no valid answer: () before a stop line shows it ended, or once it is logged."""
        shows = [k for k, line in enumerate(self.stops(marker), 1)
                 if any(i == agent and state in ENDED for i, state in line.agents)]
        if (not shows or not marker.names(agent) or self.next_count(marker, agent, self.dropped) is not None
                or any(self.settled(marker, agent, k) for k in shows)):
            return ()
        return self.settle_lines(marker, kind, agent, shows[0])

    def left(self, marker, agent):
        """The kind of what is left of an agent with an answer file. Once a stop line shows it ended, only an `.exit` older
        than the time of the first such line lets its answer count. One that shows a run with no result comes first,
        whatever the answer file holds; one for which `code` gives none proves no end."""
        wrote, code = self.record(agent)[0], self.code(marker, agent)
        if self.no_result(agent, marker):
            return "recover"
        shown = [(line.time, state) for line in self.stops(marker) for i, state in line.agents if i == agent.id]
        ended = [when for when, state in shown if state in ENDED]
        if code and (not ended or (ended[0] is not None and wrote < ended[0])):
            return "saved" if self.filled(agent.answer) is not None else "no review"
        if ended or (not shown and self.tasks.get(agent.id) == "ended"):
            return "recover"
        if shown and shown[-1][1].endswith(("unknown after", "before and after")):
            return "wrapper unknown"
        return "wrapper runs"

    def no_answer(self, marker, agent, kind, code):
        """The reason to recover an agent that ended with no answer that counts."""
        what = " ended with no result (exit %s)" % code if code else " ended with no valid answer"
        if self.record(agent)[1] is None and self.filled(agent.answer) is not None:
            what = (": the answer file is filled, but there is no file %s: the end is not shown"
                    % shown(agent.answer + ".exit"))
            near = near_name(agent.answer)
            if near != agent.answer and any(map(present, spellings(self.folder, near))):
                what += "; a file %s is there: tell the main session" % shown(near)
        return Reason(kind, "recover: %s%s" % (agent.id, what), agent.id,
                      write=self.recover_lines(marker, kind, agent.id))

    def stop_calls(self):
        """The reasons of NO STOP: the two calls that write the stop line."""
        # `--task=` and `--lead=`: an id may begin with `-`
        rest = ["--lead=<id>"] + ["--task=%s=%s" % (a.id, self.state_now(a)) for a in self.first.agents]
        again = "; read the state of each agent again just before each call" if rest[1:] else ""
        rest += ["--marker", self.marker.name]
        tool = word(os.path.realpath(__file__), "<kit>/tools/lead_handover.py")
        focus = word(whole(self.folder), "<the --focus of this call>")
        lines = ["nothing to stop, the harness shows that the old lead ended: write the stop line with these two calls "
                 "(<id>: the old lead%s)" % again]
        lines += [" ".join(["python3", tool, "stopline", when, "--focus", focus] + rest)
                  for when in ("--before", "--after --lead-state stopped")]
        return [Reason("done", line) for line in lines]

    def state_now(self, agent):
        """The state to give to `stopline`: the one that was given, else what a completed `.exit` file shows."""
        return self.tasks.get(agent.id) or ("ended" if agent.answer and self.record(agent)[1] else "unreadable")

    def stop_old(self):
        """(answer, its reasons, the agents to recover, the notes on running pids)."""
        marker = self.first
        stop, wait, recover, notes = [], [], [], []
        runs = [] if self.lead_ended else wait      # what only runs: no reason to wait for a lead that ended
        unseen = False      # something that may still run can have written a file that the marker does not name
        for agent in marker.agents:
            state = self.tasks.get(agent.id)
            code = self.no_result(agent) if agent.answer else None      # with a code the run has ended
            if state == "running":
                runs.append(Reason("running", "agent %s runs" % agent.id, agent.id))
            elif state == "unreadable" and not code:
                wait.append(Reason("unreadable", "agent %s: its state cannot be read: %s"
                                   % (agent.id, READ_STATE % agent.id), agent.id))
            elif state is None and not (agent.answer and self.code(marker, agent)):
                what = ("no state given and no completed .exit file" if agent.answer else "`no file` and no state given"
                        if agent.answer is None else "answer file not known and no state given")
                wait.append(Reason("running" if agent.answer else "no state", "agent %s: %s: %s"
                                   % (agent.id, what, READ_STATE % agent.id), agent.id))
            if not agent.answer:
                unseen = unseen or state != "ended"
                continue
            kind = self.kind(marker, agent.id)
            if kind == "contrary":
                wait.append(Reason(kind, "agent %s: --task=%s=%s %s" % (agent.id, agent.id, state, AGAINST), agent.id))
            ended = state == "ended" or (state is None and self.code(marker, agent))
            if kind not in ("saved", "contrary") and (ended or (state != "running" and kind == "recover")):
                recover.append(self.no_answer(marker, agent, kind, code))
        stops = self.stops(marker)
        if stops and stops[-1].problem(marker) is None:
            against = [r for r in wait if r.kind == "contrary"]
            if against:
                return "WAIT", against, recover, notes
            done = "stop line %d of marker %d is a success" % (len(stops), marker.number)
            return "DONE", [Reason("done", done)], recover, notes
        for process in marker.processes:
            state, command = read_ps(process.pid)
            if state == "unreadable":
                self.unread.append(process.pid)
                wait.append(Reason("unreadable", "pid %s: %s" % (process.pid, READ_PS)))
            elif state == "running":
                text = "pid %s runs: %s | in the marker: %s" % (process.pid, command, process.command)
                runs.append(Reason("running", text))
                notes.append("note: " + text)
        if self.whole:      # only a marker that is whole in the form of `mark` gives a count here
            lines = self.late(marker)
            if lines:
                stop.append(Reason("after", "log.md: %d lines after the marker's count: lines %s"
                                   % (len(lines), self.log.spans(lines)), write=self.correct_lines(marker)))
        elif self.log_changed > marker.changed:
            stop.append(Reason("marker", "log.md: newer than the marker, and field line count unreadable: "
                               "late lines cannot be told"))
        named = []
        for field in ("agents", "processes", "entry number"):
            state = marker.state[field]
            if state == "unreadable" or (state == "missing" and not (field == "processes" and marker.older_processes)):
                named.append("field %s %s" % (field, state))
        if not named and not self.whole:
            named = ["not in the form of `mark`"]
        wait += [Reason("marker", "marker: %s: %s" % (what, READ_MARKER)) for what in named]
        late = wait if unseen or named else stop
        late += [Reason("after", "newer than the marker: " + shown(path), write=self.correct_file(marker, path))
                 for path in self.newer]
        if stop:
            return "STOP NOW", stop, recover, notes
        if self.lead_ended:
            if not (unseen and self.newer):     # else the wait is for the agent that can have written the file
                runs = [r._replace(text=r.text + " (no reason to wait: the old lead has ended)") for r in runs]
            return ("WAIT", wait + runs, recover, []) if wait else ("NO STOP", self.stop_calls() + runs, recover, [])
        return ("WAIT", wait, recover, []) if wait else ("YES", [], recover, [])

    def next_works(self):
        """The reasons against `next lead can work`, each with its marker."""
        found = [(self.marker, r) for r in self.saved_reasons()]
        # an entry that only cancels is itself a late line, so the first one is a correction entry too
        first = self.marker.number is not None and not self.corrections(self.marker)
        first = ((IF_CANCELLED, CORRECTION % self.marker.number),) if first else ()
        for marker in [self.marker] + self.others:
            for r in self.judge(marker):
                taken = r.agent and self.next_count(marker, r.agent, self.dropped) is not None     # no new line can settle it
                if marker is self.marker:
                    r = r._replace(write=()) if taken else r
                elif taken or r.kind in ("marker", "no stop line", "stop failed"):
                    r = r._replace(write=first + ((IF_CANCELLED, CANCELLED % marker.name),))
                found.append((marker, r))
        return found

    def placed(self, marker):
        """The reasons against the fields of a marker and against the lines of the log that it marks."""
        reasons = marker.field_reasons()
        number, count, log = marker.number, marker.count, self.log
        # 1: one number at every place
        if number is not None:
            named = MARKER_FILE.fullmatch(marker.name).group(1)
            if named is not None and int(named) != number:
                reasons.append(Reason("marker", "marker: its file name is not of entry %d" % number))
            closes = (marker.value("Result") or (None,))[0]
            if closes not in (None, number):
                reasons.append(Reason("marker", "marker: its Result closes intent %d, not %d" % (closes, number)))
            if count is not None and log.last_marked(count) != number:
                reasons.append(Reason("marker", "marker: entry %d is not the last entry of the marked lines" % number))
        # 2: the marked lines are unchanged
        if count is not None and marker.sha is not None and log.sha(count) != marker.sha:
            reasons.append(Reason("hash", "log.md: the first %d lines do not have the marker's sha256" % count))
        return reasons

    def judge(self, marker):
        self.bounded(marker)
        reasons = self.placed(marker)
        number, count, log = marker.number, marker.count, self.log
        # 3: the old lead is stopped
        stops = self.stops(marker)
        if not stops:
            reasons.append(Reason("no stop line", "no stop line of this marker in inbox.md"))
        elif stops[-1].problem(marker):
            reasons.append(Reason("stop failed", "stop line %d %s" % (len(stops), stops[-1].problem(marker)),
                                  left=stops[-1].left_out(marker)))
        if number is None or count is None:
            return reasons
        # 4: what each stop cut off is settled, and no last line on an agent goes against what is seen now
        for k, line in enumerate(stops, 1):
            for agent, state in line.agents:
                kind = self.kind(marker, agent)
                needs = (kind == "contrary" or cut(state) or self.last_line(marker, agent, k)
                         or kind == "recover" and state in ENDED)
                if needs and not self.settled(marker, agent, k):
                    unlisted = (": --task=%s=%s %s" % (agent, self.tasks[agent], AGAINST) if kind == "contrary"
                                else "" if agent in marker.ids() else ", not listed in the marker")
                    reasons.append(Reason(kind, "agent %s: `%s` in stop line %d, not settled in log.md%s"
                                          % (agent, state, k, unlisted), agent,
                                          write=self.settle_lines(marker, kind, agent, k) if marker.names(agent) else ()))
        # 5: the lines after the marker
        corrections = self.corrections(marker)
        write = self.correct_lines(marker)
        if write:
            lines = self.late(marker)
            if corrections:
                before = [n for n in lines if n < corrections[0].first]
                text = "log.md: the correction entry does not name lines %d-%d" % (before[0], corrections[0].first - 1)
            else:
                text = "log.md: lines %s after the marker's count, and no correction entry" % log.spans(lines)
            reasons.append(Reason("after", text, write=write))
        # 6: the files after the marker
        if marker.name == "HANDED-BACK":
            for path in self.newer:
                write = self.correct_file(marker, path)
                if write:
                    reasons.append(Reason("after", "newer than the marker, in no correction entry: " + shown(path),
                                          write=write))
        return reasons

    def covers(self, entry, lines):
        """True if a correction entry names the lines that stand before it; blank lines make no difference."""
        first, last = lines[0], entry.first - 1
        if first > last:
            return True
        for a, b in entry.ranges():
            if 0 < a <= first and b <= last \
                    and all(self.log.blank(n) for n in list(range(a, first)) + list(range(b + 1, last + 1))):
                return True
        return False


def to_write(found):
    """The exact lines to write in the log for these (marker, reason); none for a log that does not match a hash."""
    if any(r.kind == "hash" for _, r in found):
        return []
    groups = {}
    for marker, reason in found:
        for when, line in reason.write:
            groups.setdefault((marker.name, when), {})[line] = None
    return [text for (name, when), lines in groups.items()
            for text in ["write in log.md for %s, %s:" % (name, when)] + ["  " + line for line in lines]]


def name_taken(view):
    """The line for a HANDED-BACK whose new name is there, [] if it is free: by the file name, by its number (`.012` too) and
    by each entry number that the other markers give, cancelled or not. A failed look counts as something there."""
    number = view.marker.number
    name = "HANDED-BACK.%d" % number
    same = [m.name for m in (*view.others, *view.dropped) if m.gives(number)] + list(view.unsure)
    same += [m[1] for e in view.log.entries for m in map(CANCELS.fullmatch, e.lines) if m and m[2] and int(m[2]) == number]
    try:
        same = [name] * present(os.path.join(view.folder, name)) + [
            f for f in list_folder(view.folder) if MARKER_FILE.fullmatch(f) and f != "HANDED-BACK"
            and int(MARKER_FILE.fullmatch(f).group(1)) == number] + same
    except Unreadable:
        same = [name]
    return ["left to do: %s is there already, or cannot be looked at: rename nothing, leave it and HANDED-BACK as they are, "
            "write nothing more, also no line above or in a note; %s" % (same[0], TELL)] if same else []


def no_rename(view):
    """Why HANDED-BACK is not to be renamed though its new name is free, [] if nothing is seen against it."""
    # `bounded` ends each run on a marker counted before that line once no HANDED-BACK is there
    last = max((e.first for e in view.log.entries if CANCELLED % "HANDED-BACK" in e.lines), default=0)
    if any(m.count is not None and m.count < last for m in (view.marker, *view.others)):
        return ["left to do: the log cancels a HANDED-BACK, and with none there check cannot judge the markers before that line: "
                "rename nothing, tell the main session"]
    return []


def contrary_lines(view, against):
    """The line for the agents of the judged marker whose --task goes against the stop lines, the .exit file or a line to write
    for this marker, [] if there is none. `unreadable` goes against no line. It names what is seen and no step."""
    marker, found = view.marker, {}
    for m, r in against:
        given = view.tasks.get(r.agent) if m is marker else None
        if r.kind == "contrary":
            found[r.agent] = "contrary"
        elif given in ("ended", "running") and any(
                "keeps its wait" in line and not (given == "running" and WHY["wrapper runs"] in line) for _, line in r.write):
            found.setdefault(r.agent, "line")
    if not found:
        return []
    last = dict(view.stops(marker)[-1].agents)      # a success, so it shows each agent that the marker lists
    seen = ["agent %s: the last stop line shows `%s`%s, --task says %s" % (
        agent, last[agent], " and an older stop line or its .exit file shows an end"
        if kind == "contrary" and view.tasks[agent] == "running" and last[agent] not in ENDED else "", view.tasks[agent])
        for agent, kind in found.items()]
    return ["left to do: %s of entry %d: %s: write and rename nothing, also no line above or in a note; %s"
            % (marker.name, marker.number, "; ".join(seen), TELL)]


def left_to_do(view, against, written):
    """The lines on what is still to do: the first case that fits. WRITTEN: what `to_write` gave. It changes no answer."""
    marker = view.marker
    if marker is None:
        return ["left to do: no marker: the next lead writes nothing, also no line above or in a note; the main session "
                "asks the harness whether the old lead ended; after a rename call check with --marker HANDED-BACK.<n>"]
    if any(r.kind == "hash" for _, r in against):
        return ["left to do: write nothing, also no line above or in a note; stop and tell the main session"]
    if marker.field_reasons():
        return ["left to do: the marker cannot be read whole: ask the main session; until it has answered, write and rename nothing, "
                "also no line above or in a note"]
    stop = [r.text for m, r in against if m is marker and r.kind in ("no stop line", "stop failed")]
    if stop:
        return ["left to do: %s of entry %d: %s: write and rename nothing, also no line above or in a note; %s"
                % (marker.name, marker.number, stop[0], TELL)]
    contrary = contrary_lines(view, against)
    if contrary:
        return contrary
    if view.newest:       # by its being there, not by its number or a cancel line; the plain call judges this marker too
        return ["left to do: the answer above is for %s only; HANDED-BACK is there: call check without --marker first, with "
                "--task for each agent that HANDED-BACK lists, and for no other; until then write nothing, also no line above or "
                "in a note" % marker.name]
    taken = name_taken(view) if marker.name == "HANDED-BACK" else []
    if taken:
        return taken
    # the state of an agent is held against the marker of the call only, so no line for another one is known to be true
    others = dict.fromkeys((m.name, r.agent) for m, r in against if m is not marker and r.agent)
    if others:
        return ["left to do: %s has an open line on agent %s, and this call is about %s: write and rename nothing, also no line "
                "above or in a note; read the state of agent %s and %s" % (name, agent, marker.name, agent, TELL)
                for name, agent in others]
    # what is printed from here on orders a write or a rename, or says that nothing is left: only on every state
    if [i for i in marker.ids() if i not in view.tasks]:
        return ["left to do: --task is missing for an agent that %s lists: read the state of each from the harness or the end of "
                "its transcript and call check again with %s (<state>: ended, running, or unreadable for one that cannot be found or "
                "read); until then write and rename nothing, also no line above or in a note"
                % (marker.name, " ".join("--task=%s=%s" % (i, view.tasks.get(i, "<state>")) for i in marker.ids()))]
    entry, renamed = CORRECTION % marker.number, "HANDED-BACK.%d" % marker.number
    held = no_rename(view) if marker.name == "HANDED-BACK" else []
    if against or written:      # a line for an agent can stand above a YES
        return STEPS.split("\n") + held
    if held:
        return held
    if marker.name != "HANDED-BACK":
        return ["left to do: nothing that check can see"] if view.corrections(marker) else [
            "left to do for %s: one correction entry with this line alone on its line:" % marker.name, "  " + entry]
    if not view.corrections(marker):
        return ["left to do for HANDED-BACK, before any further write:",
                "  1. one correction entry, also with nothing to correct, with this line alone on its line and the Intent of the "
                "rename:", "  " + entry, "  2. run check again; rename nothing before it says so"]
    return ["left to do for HANDED-BACK, now:",
            "  1. rename HANDED-BACK to %s (its Intent stands in the correction entry, else first in an entry of its own, then "
            "check again)" % renamed,
            "  2. the Result of the rename in the next entry, then check again with --marker %s" % renamed]


def pick_marker(args):
    """(the marker to judge or None, the given task states)."""
    name = args.marker or "HANDED-BACK"
    if not present(os.path.join(args.focus, name)):
        if args.marker:
            raise Usage("no marker %s in the focus folder" % name)
        list_folder(args.focus)
        return None, args.tasks
    marker = open_marker(args.focus, name)
    for agent in args.tasks:
        if agent not in marker.ids():
            raise Usage("--task %s: the marker lists no such agent" % agent)
    return marker, args.tasks


# -- the files a new lead reads ------------------------------------------------------------

def content(folder, name):
    """The bytes of a file of the folder, None if it is not there or cannot be read."""
    try:
        return read_text(os.path.join(folder, name)).encode("utf-8")
    except Unreadable:
        return None


def byte_size(folder, name):
    """The size of a regular file of the folder in bytes, also of one that cannot be read; None if it is not known."""
    try:
        seen = os.stat(os.path.join(folder, name))
    except (OSError, ValueError):
        return None
    return seen.st_size if stat.S_ISREG(seen.st_mode) else None


class Note(str):
    """A line that is advice only: if it cannot be printed, the exit code stays."""


def next_note(folder):
    """The advice on the size of next.md; it changes no answer and no exit code."""
    size = byte_size(folder, "next.md")
    if size is None:
        return [Note("note: next.md: not readable, its size is not known")]
    notes = [Note("note: next.md: %d bytes, over %d: shorten it" % (size, NEXT_LIMIT))] if size > NEXT_LIMIT else []
    return notes + ([Note("note: next.md: cannot be read as text")] if content(folder, "next.md") is None else [])


def next_too_long(folder, files):
    """Why `mark` refuses next.md; FILES is what the Result names. A file whose size is not known stays a note."""
    size = byte_size(folder, "next.md")
    if size is None or size <= NEXT_MOST:
        return []
    return ["next.md: %d bytes, over %d. First close the open Intent to `write HANDED-BACK` in a new log entry: `- Result: "
            "fail - mark refused | new files: %s (intent <its number>)`. Then shorten next.md: keep the next step, its "
            "facts, the running agents and runs; move history and results to an entry of log.md, work instructions to "
            "briefs/, and leave for each a reference to where it stands (entry number, or file and lines). Last, write a "
            "new entry with the Intent to `write HANDED-BACK` and run mark again" % (size, NEXT_MOST, plain(files))]


def last_hand_back(view, inbox):
    """The number of the last hand-back before the one judged; None if there is none, if its marker
    does not hold against the log, or if its newest stop line is no success for all that the marker lists."""
    judged = view.marker and view.marker.number
    lines = [STOP_LINE.fullmatch(row.rstrip("\r")) for row in inbox.split("\n")]
    names = [MARKER_FILE.fullmatch(name) for name in list_folder(view.folder)]
    known = {int(found.group(2)) for found in lines if found} | {int(n.group(1)) for n in names if n and n.group(1)}
    known = [n for n in known if (view.marker is None or judged is not None and n < judged)
             and not view.cancelled("HANDED-BACK.%d" % n)]
    if not known:
        return None
    try:
        marker = open_marker(view.folder, "HANDED-BACK.%d" % max(known))
    except Unreadable:
        return None
    stops = stop_lines(inbox, max(known))
    if view.placed(marker) or not stops or stops[-1].problem(marker):
        return None
    marked = Log(b"".join(view.log.raw[:marker.count]).decode("utf-8"))      # what stands below the count shows nothing
    return None if closing(marked.entries[-1]) else marker.number


def start_list(view):
    """What the next lead reads at its start, with the sizes. The log and the inbox start at the last hand-back before the
    one judged, since the old lead began there; what does not show such a hand-back is listed whole."""
    folder, log = view.folder, view.log
    inbox = content(folder, "inbox.md") if view.marker is None else view.inbox_data     # one reading for the whole brief
    text = (inbox or b"").decode("utf-8")
    number, entries = last_hand_back(view, text), {e.number: e.first for e in reversed(log.entries)}
    line, at, log_name = 1, 1, "log.md from line 1 on (no earlier hand-back is shown)"
    if number in entries:
        line, at = entries[number], next(k for k, row in enumerate(text.split("\n"), 1) if stop_lines(row, number))
        log_name = "log.md from entry %d (line %d) on" % (number, line)
    parts = [("charter.md", content(folder, "charter.md")), ("next.md", content(folder, "next.md")),
             (log_name, b"".join(log.raw[line - 1:])),
             ("inbox.md from line %d on" % at, None if inbox is None else b"\n".join(inbox.split(b"\n")[at - 1:]))]
    total = sum(len(data) for _, data in parts if data is not None)
    unread = [name.split(" ")[0] for name, data in parts if data is None]
    return (["Read at the start, and nothing else:"]
            + ["- %s: %s" % (name, "not readable" if data is None else "%d bytes" % len(data)) for name, data in parts]
            + ["Total: " + ("not known: %s not readable; the others: " % ", ".join(unread) if unread else "") + "%d bytes" % total,
               "Open everything else only at the step that needs it, by range or search"])


# -- the four commands ----------------------------------------------------------------

BAD_PATH = ("holds a control character, white space other than a space, ` | ` or a `..` part, "
            "or starts or ends with white space")


def bad_path(path):
    """True for a path that `mark` refuses and that no item of a marker may hold."""
    return not path or ODD.search(path) is not None or " | " in path or climbs(path) or path != path.strip()


def closing(entry):
    """Why an entry does not close a hand-back: its one Intent is to write HANDED-BACK."""
    why = []
    intents = entry.fields.get("Intent") if entry else []
    if len(intents) != 1:
        why.append("the last entry of the log does not hold exactly one Intent")
    else:
        _, values, problems = focus_check.split_intent(intents[0])
        if problems:
            why.append("the last Intent cannot be read: " + "; ".join(problems))
        elif values["run"] != "write HANDED-BACK":
            why.append("the `run:` of the last Intent is not `write HANDED-BACK`")
    return why


def mark(args, out, err):
    log = Log(read_text(os.path.join(args.focus, "log.md")))
    why = []
    entry = log.entries[-1] if log.entries else None
    why += closing(entry)
    if log.total != log.feeds:
        why.append("the log does not end with a line feed")
    for agent, answer in args.agent:
        if not ID.fullmatch(agent):
            why.append("an agent id is not one word of letters, digits, `-`, `_`, `.`, `@`")
        if answer is not None and bad_path(answer):
            why.append("the answer file of agent %s %s" % (agent, BAD_PATH))
    for pid, output in args.process:
        if bad_path(output):
            why.append("the output file of pid %s %s" % (pid, BAD_PATH))
    if any(bad_path(p) for p in args.undeclared):
        why.append("an undeclared path " + BAD_PATH)
    if any(", " in p for p in args.undeclared):
        why.append("an undeclared path holds `, `, which stands between two paths in the Result")
    for what, given in (("agent id", args.agent), ("pid", args.process)):
        if len({key for key, _ in given}) != len(given):
            why.append("one %s is given twice" % what)
    names = [{os.path.normpath(p) for p in spellings(whole(args.focus), plain(answer))}
             for _, answer in args.agent if answer]
    if any(one & other for k, one in enumerate(names) for other in names[:k]):
        why.append("two agents have the same answer file")
    files = "undeclared: " + ", ".join(args.undeclared) if args.undeclared else "as listed"
    processes = []
    for pid, output in args.process:
        state, command = read_ps(pid)
        if state == "unreadable":
            raise Failed("pid %s: ps cannot be read" % pid)
        if state == "ended":
            why.append("pid %s does not run" % pid)
        processes.append(Process(pid, plain((command or "").strip()), plain(output)))
    if not why:
        lines = ["Kit: " + args.kit, "Time: " + now(),
                 LOG_FORM % (entry.number, log.feeds, log.sha(log.feeds)),
                 "agents:" if args.agent else "agents: none"]
        lines += ["- agent %s: %s" % (i, "no file" if answer is None else answer) for i, answer in args.agent]
        lines.append("processes:" if processes else "processes: none")
        lines += ["- pid %s: %s | %s" % p for p in processes]
        lines.append(RESULT_FORM % (files, entry.number))
        text = "\n".join(plain(line) for line in lines)
        back = Marker("HANDED-BACK", text)
        same = (back.value("Kit") == plain(args.kit) and set(back.state.values()) == {"ok"}
                and back.agents == [Agent(plain(i), a if a is None else plain(a)) for i, a in args.agent]
                and back.processes == processes)
        if not same or focus_check.SAYS_LAST.search(text):
            why.append("a value given, or a command, cannot be read back from a marker")
    too_long = next_too_long(args.focus, files)
    why += too_long
    err += ["refused: " + reason for reason in why] + ([] if too_long else next_note(args.focus))
    if why:
        return 1
    out += lines
    return 0


def check(args, out, err):
    view = View(args)
    if view.marker is None:
        out += ["stop the old lead: STOP NOW", "  no marker", "next lead can work: NO", "  no marker"]
        out += next_note(args.focus) + [Note(line) for line in left_to_do(view, [], [])]
        return 1
    answer, reasons, recover, notes = view.stop_old()
    against = view.next_works()
    out.append("stop the old lead: " + answer)
    out += ["  " + r.text for r in reasons + recover]
    out.append("next lead can work: " + ("NO" if against else "YES"))
    out += ["  %s: %s" % (marker.name, r.text) for marker, r in against]
    written = to_write([(view.marker, r) for r in reasons + recover] + against)
    out += written
    if answer != "DONE" and not view.whole:
        notes += ["note: marker: line: " + line for line in view.marker.shown_lines()]
    notes += ["note: agent %s: its paths do not lead to one answer file and one .exit beside it: no answer counts" % a.id
              for a in view.marker.agents if a.answer and view.record(a)[2]]
    out += notes + view.marker.older_notes()
    out += ["%s (%s)" % (note, other.name) for other in view.others for note in other.older_notes()]
    # the added lines stand last: an output that takes only some lines loses none that the exit code needs because of them
    out += next_note(args.focus) + [Note(line) for line in left_to_do(view, against, written)]
    if view.unread:
        raise Failed("pid %s: %s" % (", ".join(view.unread), READ_PS))
    return 0 if answer in ("YES", "DONE") and not against else 1


def lead_model(harness, project):
    """The model `kumite_models` gives for the role `lead`, None if the role has none."""
    folder = project if project is not None else os.getcwd()
    list_folder(folder)
    config = os.path.join(folder, "kumite.json")
    if present(config):         # the reader itself takes an error for "not there"
        info = look(config)
        if info is None or not stat.S_ISREG(info.st_mode):
            raise Unreadable(config, "not a regular file")
    try:
        return reader.resolve(harness, "lead", os.environ.get("KUMITE_MODELS_CONFIG") or None, folder)
    except reader.Refused as exc:
        raise Failed("model: %s" % exc)


def kit_version(harness, kit_root):
    run = kit_version_check.Run()
    try:
        return kit_version_check.installed_version(run, harness, kit_root)
    except kit_version_check.Stop:
        raise Failed("kit version: " + "; ".join(run.errors))


def advice(marker, reason):
    """The lines for a reason, each with what the brief says to do about it; all its actions come from here.
    A line on an agent that `Marker.names` does not know names no stop line."""
    unsure = [i for i in reason.left if i in marker.ids() and not marker.names(i)]
    if unsure:
        sure = [i for i in reason.left if i not in unsure]
        text = (reason.text.partition(" leaves out ")[0] + " leaves out " + ", ".join(sure) if sure
                else "the stop of the old lead is not shown whole")
        return (["%s -> %s" % (text, ACTIONS[reason.kind])]
                + ["agent %s: not shown as stopped -> %s" % (i, ACTIONS["unlisted"]) for i in unsure])
    if reason.agent is None or marker.names(reason.agent):
        return ["%s -> %s" % (reason.text, ACTIONS[reason.kind])]
    return ["%s -> %s" % (reason.text.partition(" in stop line ")[0], ACTIONS["unlisted"])]


def once(lines):
    """The lines of `advice`, each action in full only once: one that comes again gets a number, later lines name that."""
    said = [line.replace(READ_MARKER, "as above") if any(READ_MARKER in other for other in lines[:at]) else line
            for at, line in enumerate(lines)]
    split = [line.rpartition(" -> ") for line in said]
    given = [action for _, _, action in split]
    again = [action for action in dict.fromkeys(given) if given.count(action) > 1]
    return ["%s -> %s" % (text, action if action not in again else "as [%d]" % (again.index(action) + 1)
                          if action in given[:at] else "[%d] %s" % (again.index(action) + 1, action))
            for at, (text, _, action) in enumerate(split)]


def brief(args, out, err):
    view = View(args)
    marker, log = view.marker, view.log
    model = lead_model(args.harness, args.project_dir)
    lines = ["Focus folder: " + whole(args.focus),
             "log.md now: %d lines, sha256 %s" % (log.feeds, log.sha(log.feeds)),
             "log.md saved: %d lines, sha256 %s" % args.saved]
    number = ""
    if marker is not None:
        known = marker.number is not None
        number = " %d" % marker.number if known else ""
        lines.append("Marker: %s, entry %s" % (marker.name, marker.number if known else "not known"))
    lines += ["Kit: " + kit_version(args.harness, args.kit_root),
              "model: " + (model if model is not None else "not set for lead")]
    if args.lead_session:
        lines.append("Old lead session: " + args.lead_session)
    lines += start_list(view)
    lines += ["Only read until the latest stop line of the marker in inbox.md is `old lead stopped%s:`; "
              "write nothing, rename nothing and start no agent before it" % number]
    if marker is None:
        reasons = [("", None, r) for r in view.saved_reasons()]
        if not reasons:
            out += ["RECOVERY: start nothing else"] + lines + no_marker(args.focus)
            return 1
    else:
        _, stop, recover, _ = view.stop_old()
        if view.unread:
            raise Failed("pid %s: %s" % (", ".join(view.unread), READ_PS))
        against = view.next_works()
        reasons = [("", marker, r) for r in stop + recover if r.kind != "done"]
        reasons += [(m.name + ": ", m, r) for m, r in against]
        if all(m is marker and r.kind == "no stop line" for m, r in against):
            out += lines + once([line for r in recover for line in advice(marker, r)])
            out += to_write([(m, r) for _, m, r in reasons])
            return 0
    if any(r.kind == "hash" for _, _, r in reasons):
        reasons = [found for found in reasons if found[2].kind == "hash"]
    out += ["RECOVERY: start nothing else"] + lines
    out += once([name + line for name, m, r in reasons for line in advice(m, r)])
    out += to_write([(m, r) for _, m, r in reasons])
    return 1


def no_marker(folder):
    lines = ["no marker: this does not prove that the lead ended; the main session asks the harness first",
             "not known: the agents, the processes and the last action of the old lead"]
    if present(os.path.join(folder, "HALT")):
        lines.append("HALT is there: nothing starts")
    charter = os.path.join(folder, "charter.md")
    text = read_text(charter) if present(charter) else ""
    if any(AGORA_LINE.match(line) for line in text.splitlines()):
        lines.append("before a new lead: the owner's release of the hand-over comes first")
    else:
        lines.append("before a new lead: the owner's word comes first")
    return lines


def stopline(args, out, err):
    marker, tasks = pick_marker(args)
    if marker is None:
        err.append("no marker to write for")
        return 1
    if marker.number is None:
        raise Failed("%s: its entry number cannot be read" % marker.name)
    if marker.unreadable_lists() and (args.before or args.lead_state == "stopped"):
        raise Failed("%s: field %s unreadable" % (marker.name, " and ".join(marker.unreadable_lists())))
    stop = os.path.join(args.focus, "stop")
    record = os.path.join(stop, "%d.before" % marker.number)
    there = stop_folder(stop)
    before = {"agents": {}, "pids": {}}
    if args.after and there and present(record):
        before = read_before(record, marker.number, args.lead)
    agents = {i: tasks.get(i, "unreadable") for i in marker.ids()}
    pids = {p.pid: read_ps(p.pid)[0] for p in marker.processes}
    if args.before:
        if not there:
            os.mkdir(stop)
        put_away(record)
        write_new(record, json.dumps({"marker": marker.number, "lead": args.lead, "agents": agents, "pids": pids},
                                     sort_keys=True) + "\n")
        out.append("written: stop/%d.before" % marker.number)
        return 0
    parts = ["%s %s %s" % (now(), args.lead, args.lead_state)]
    parts += ["%s %s" % (i, STOP_STATES[before["agents"].get(i, "unreadable"), s]) for i, s in agents.items()]
    parts += ["pid %s %s" % (p, STOP_STATES[before["pids"].get(p, "unreadable"), s]) for p, s in pids.items()]
    head = "%s %d:" % ("old lead stopped" if args.lead_state == "stopped" else "stop failed", marker.number)
    append_line(os.path.join(args.focus, "inbox.md"), plain("%s %s" % (head, "; ".join(parts))))
    if there:
        put_away(record)
    out.append("appended to inbox.md: " + head[:-1])
    return 0


def stop_folder(path):
    """True if `stop/` is there, False if not; a link or another kind raises."""
    try:
        mode = os.lstat(path).st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISDIR(mode):
        raise Failed("%s: not a folder" % path)
    return True


def read_before(path, number, lead):
    try:
        if not stat.S_ISREG(os.lstat(path).st_mode):
            raise Failed("%s: not a regular file" % path)
        data = json.loads(read_text(path))
        good = (set(data) == {"marker", "lead", "agents", "pids"} and data["marker"] == number
                and all(state in TASK_STATES for part in ("agents", "pids") for state in data[part].values()))
    except (ValueError, TypeError, AttributeError, KeyError, RecursionError):
        good = False
    if not good:
        raise Failed("%s: cannot be parsed" % path)
    if data["lead"] != lead:
        raise Failed("%s: names another lead" % path)
    return data


def put_away(path):
    """Rename `path`, if it is there, to `<path>.<k>`, k the lowest free number from 1."""
    if not present(path):
        return
    k = 1
    while present("%s.%d" % (path, k)):
        k += 1
    os.rename(path, "%s.%d" % (path, k))


NO_LINK = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


def write_once(fd, path, data):
    if os.write(fd, data) != len(data):
        raise Failed("%s: short write" % path)


def write_new(path, text):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | NO_LINK, 0o644)
    try:
        write_once(fd, path, text.encode("ascii"))
    finally:
        os.close(fd)


def append_line(path, line):
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT | NO_LINK, 0o644)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise Failed("%s: not a regular file" % path)
        start = ""
        if info.st_size:
            os.lseek(fd, -1, os.SEEK_END)
            start = "" if os.read(fd, 1) == b"\n" else "\n"
        write_once(fd, path, (start + line + "\n").encode("ascii"))
    finally:
        os.close(fd)


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


# -- the command line -------------------------------------------------------------------

PART_HELP = {
    "mark": "lead_handover.py mark --focus <folder> --kit <value> [--agent <id>=<answer file>|<id>=no-file ...]\n"
            "    [--process <pid>=<output file> ...] [--undeclared <path> ...]\n",
    "check": "lead_handover.py check --focus <folder> --saved <count>:<sha256> [--lead-state ended]\n"
             "    [--task <id>=<state> ...] [--marker HANDED-BACK.<n>]\n",
    "stopline": "lead_handover.py stopline --before|--after --focus <folder> --lead <id>\n"
                "    [--lead-state stopped|running|unreadable] [--task <id>=<state> ...] [--marker HANDED-BACK.<n>]\n",
    "brief": "lead_handover.py brief --focus <folder> --saved <count>:<sha256> --harness <name> [--kit-root <folder>]\n"
             "    [--project-dir <folder>] [--lead-session <id>] [--lead-state ended] [--task <id>=<state> ...]\n"
             "    [--marker HANDED-BACK.<n>]\n",
}


class HelpParser(Parser):
    def format_help(self):
        return PART_HELP.get(self.prog.split()[-1], __doc__)


def pairs(groups, name):
    """[(key, value)] of the `<key>=<value>` items of one option."""
    found = []
    for item in (i for group in groups or [] for i in group):
        key, sign, value = item.partition("=") if name != "--task" else item.rpartition("=")
        if not sign or not key or not value:       # white space alone is a value: `mark` refuses it
            raise Usage("%s %s: not <key>=<value>" % (name, item))
        found.append((key, value))
    return found


def parse(argv):
    parser = HelpParser(prog="lead_handover.py", allow_abbrev=False)
    subs = parser.add_subparsers(dest="command", required=True, parser_class=HelpParser)
    parts = {name: subs.add_parser(name, prog="lead_handover.py " + name, allow_abbrev=False) for name in PART_HELP}
    for name, part in parts.items():
        part.add_argument("--focus", required=True)
        if name in ("check", "brief"):
            part.add_argument("--saved", required=True)
            part.add_argument("--lead-state", choices=("ended",))
        if name != "mark":
            part.add_argument("--task", nargs="+", action="append")
            part.add_argument("--marker")
    parts["mark"].add_argument("--kit", required=True)
    for option in ("--agent", "--process", "--undeclared"):
        parts["mark"].add_argument(option, nargs="+", action="append")
    when = parts["stopline"].add_mutually_exclusive_group(required=True)
    when.add_argument("--before", action="store_true")
    when.add_argument("--after", action="store_true")
    parts["stopline"].add_argument("--lead", required=True)
    parts["stopline"].add_argument("--lead-state", choices=LEAD_STATES)
    parts["brief"].add_argument("--harness", required=True, choices=kit_version_check.HARNESSES)
    for option in ("--kit-root", "--project-dir", "--lead-session"):
        parts["brief"].add_argument(option)
    args = parser.parse_args(argv)
    if not args.focus:
        raise Usage("--focus is empty")
    if args.command == "mark":
        args.agent = [(i, None if a == "no-file" else a) for i, a in pairs(args.agent, "--agent")]
        args.process = pairs(args.process, "--process")
        args.undeclared = [path for group in args.undeclared or [] for path in group]
        if any(not is_pid(pid) for pid, _ in args.process):
            raise Usage("--process: a pid is a number")
        if not args.kit.strip() or not all(args.undeclared):
            raise Usage("--kit or --undeclared is empty")
        return args
    tasks = pairs(args.task, "--task")
    if any(not ID.fullmatch(i) for i, _ in tasks):
        raise Usage("--task: an id is one word of letters, digits, `-`, `_`, `.`, `@`")
    args.tasks = dict(tasks)
    if len(args.tasks) != len(tasks):
        raise Usage("--task: an id is given twice")
    if any(state not in TASK_STATES for state in args.tasks.values()):
        raise Usage("--task: a state is ended, running or unreadable")
    if args.marker is not None and not MARKER_FILE.fullmatch(args.marker):
        raise Usage("--marker: not HANDED-BACK.<n>")
    if args.command == "stopline":
        if args.after != (args.lead_state is not None):
            raise Usage("--lead-state goes with --after")
        if not ID.fullmatch(args.lead):
            raise Usage("--lead: an id is one word of letters, digits, `-`, `_`, `.`, `@`")
    else:
        saved = re.fullmatch(r"([0-9]+):([0-9a-fA-F]{64})", args.saved)
        if not saved:
            raise Usage("--saved: not <count>:<sha256>")
        args.saved = (int(saved.group(1)), saved.group(2).lower())
    return args


def not_judged(args, out):
    """The line on what is left to do beside the error of a `check` that has no answer; OUT holds its own after a failed `ps`."""
    return [Note(NOT_JUDGED)] if args and args.command == "check" and not out else []


COMMANDS = {"mark": mark, "check": check, "stopline": stopline, "brief": brief}


def main(argv=None):
    out, err, args = [], [], None
    try:
        args = parse(sys.argv[1:] if argv is None else argv)
        code = COMMANDS[args.command](args, out, err)
    except Usage as exc:
        out, err, code = [], ["usage error: %s" % exc], 2
    except (Unreadable, Failed, OSError) as exc:
        # what `check` has already found may stand beside a `ps` that failed; it holds no YES then
        out = out if out and isinstance(exc, Failed) else []
        err, code = err + ["error: %s" % exc] + not_judged(args, out), 2
    except Exception as exc:
        out, err, code = [], ["error: internal: %s: %s" % (type(exc).__name__, exc)] + not_judged(args, []), 2
    written = True
    for stream, lines in ((sys.stderr, err), (sys.stdout, out)):
        for line in lines:
            if not put(stream, one_line(line)) and not isinstance(line, Note):
                written = False
    return code if written else 2


if __name__ == "__main__":
    # put() has flushed every line; a second flush at shutdown could change the exit code
    os._exit(main())
