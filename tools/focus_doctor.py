#!/usr/bin/env python3
"""What is broken in a focus folder (standard library only, no network).

focus_doctor.py <focus> [--saved <count>:<sha256>] [--harness claude-code|codex|copilot]
                [--kit-root <folder>] [--fix]

It searches the folder and decides nothing. It starts, stops and messages no agent and
no process. It prints numbers, ids, keys, sizes and paths, never the text of a file.

  row <n>: <what> | <evidence> | <next step> | doctor:<n>:<entry number or path>

The last part is the key. A line with nothing in front is a broken state; `warning` is
only listed. `noted` is a line of row 4, 5, 6 or 10 whose key a later log entry holds as
`- Handled: <key>`, alone on its line. Where one file has several states, the key is the
path, a colon and the agent, pid or unit.

   1 an agent cut off by the stop of the old lead     9 an old kit in the charter or a brief
   2 a background process cut off                    10 a log time ahead of the clock, or going back
   3 a PARTIAL report whose process runs             11 no cost/ folder, or no records in it
   4 lines or files after the hand-back              12 the Intent of next.md is behind the log
   5 two log entries with one number                 13 worktrees left behind
   6 a start entry with no id                        14 units.md over 4,096 bytes
   7 a planned or ready unit that is merged          15 the log does not match its hash
   8 a marker without its fields                     16 scratch folders left behind

A marker that the log cancels (`- Cancelled: HANDED-BACK.<n>`) counts for row 15 only.
--saved is a line count and sha256 of log.md that the caller kept. --harness (claude-code
if not given) and --kit-root are those of kit_version_check.py, for row 9.

--fix repairs row 11 only: it makes cost/ and appends one line to doctor.log. It repairs
nothing when a row was unreadable, or when a link is in the way: the focus folder or a
folder above it up to the home (outside the home: up to the root, less the links in the
root itself), or a doctor.log that is a link, no regular file or has a second name.
A doctor.log newer than HANDED-BACK is a file after the hand-back, for row 4 too.

Exit codes: 0 nothing broken (`noted` and `warning` lines may be there), 1 a broken state,
2 a usage error, or something could not be read (one `unreadable:` line each) or written.
"""
import os
import re
import shlex
import stat
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

_KEEP = sys.dont_write_bytecode
sys.dont_write_bytecode = True      # the tool writes nothing beside what --fix says
_TOOLS = str(Path(__file__).resolve().parent)
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)
import cost_table  # noqa: E402
import focus_check  # noqa: E402
import kit_version_check  # noqa: E402
import lead_handover  # noqa: E402
from focus_check import Unreadable, list_folder, present, read_text  # noqa: E402
from kit_version_check import Parser, Usage, put  # noqa: E402
from lead_handover import MARKER_FILE, look, one_line, shown  # noqa: E402
from oversee_check import split_row  # noqa: E402
sys.dont_write_bytecode = _KEEP

ROWS = 16
UNITS_MAX = 4096
AHEAD = timedelta(minutes=2)
HANDLED = "- Handled: %s"
CAN_BE_NOTED = (4, 5, 6, 10)
FINISHED = "finished before the stop"
CLEAN_UP = "the clean-up of `integrate.md` (step 12) comes first"
CLOSED = re.compile(r"(?:merged|done)(?![\w-])")
NOT_STARTED = re.compile(r"(?:planned|ready)(?![\w-])")
START = re.compile(r"running\s*-\s*start\b", re.I)
PARTIAL = re.compile(r"\bPARTIAL\b")
PID = re.compile(r"\bpid ([0-9]+)\b")
SCRATCH = re.compile(r"\s*(?:-\s+)?Scratch:\s*(\S.*)")
SHA = re.compile(r"(?<![\w-])(?:[0-9a-f]{64}|[0-9a-f]{7,40})(?![\w-])")
BRANCH = re.compile(r"\bbranch:?\s+`([^`\s]+)`", re.I)
# The options before `worktree add`; the last `-C` stands in the first group.
WORKTREE_ADD = re.compile(r"\bgit\s+(?:(?:-C\s+(\"[^\"]+\"|'[^']+'|\S+)|-c\s+\S+|-\S+)\s+)*worktree\s+add\s+([^;&|]*)")
# A path that starts at the root or the home: a word, or all that stands between two backquotes.
PATH_WORD = re.compile(r"(?<![\w.~/:@-])~?/[^\s`'\"|,;()<>]+")
PATH_QUOTED = re.compile(r"`(~?/[^`]+)`")
PINNED = re.compile(r"@(?:[0-9a-fA-F]{7,64}|none)$")
# The time of an entry stands right after its number.
TIME = re.compile(r"[\s*_`(\[]*([0-9]{4}-[0-9]{2}-[0-9]{2})[ T]([0-9]{2}:[0-9]{2})(?::[0-9]{2})?"
                  r"(Z|(?:(?<=T[0-9]{2}:[0-9]{2})|(?<=T[0-9]{2}:[0-9]{2}:[0-9]{2}))[+-][0-9]{2}:[0-9]{2}"
                  r"| [+-][0-9]{4}(?!\w))?")
TREE_KEYS = ("worktree", "HEAD", "branch", "detached", "bare", "locked", "prunable")
# The heading of the facts that next.md was written against.
FACTS = re.compile(r"(?:#+\s+)?[*_]*(?:Written against|Facts)\b", re.I)
NO_REPO = re.compile(r"fatal: not a git repository \(or any")


class Skip(Exception):
    """What the row needs could not be read, and its `unreadable` line is already there."""


# -- other programs ------------------------------------------------------------

def call(argv, limit):
    """The finished run of a program that only reads; one that cannot start or takes too long is unreadable."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env.update(LC_ALL="C", GIT_OPTIONAL_LOCKS="0")      # `git status` would write the index
    try:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              timeout=limit, env=env)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise Unreadable(argv[0], type(exc).__name__)


def git(folder, *args, codes=(0,)):
    """(exit code, output) of one git command. An error text counts as a failure: `git status` ends with 0
    after a folder that it could not open."""
    done = call(["git", "-c", "core.fsmonitor=false", "-C", folder] + list(args), 10)
    if done.returncode not in codes or done.stderr.strip():
        raise Unreadable(folder, "git %s failed (exit %d)" % (args[0], done.returncode))
    return done.returncode, os.fsdecode(done.stdout)


def list_trees(folder):
    """The worktrees of the repository that holds `folder`, the main one first; None if none holds it."""
    done = call(["git", "-C", folder, "worktree", "list", "--porcelain"], 10)
    if done.returncode == 128 and NO_REPO.match(os.fsdecode(done.stderr)):
        return None
    trees = []
    for block in os.fsdecode(done.stdout).strip("\n").split("\n\n"):
        pairs = [line.partition(" ")[::2] for line in block.split("\n")]
        tree = dict(pairs)
        good = (pairs[0][0] == "worktree" and tree["worktree"].startswith("/") and set(tree) <= set(TREE_KEYS)
                and ("bare" in tree or re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", tree.get("HEAD", ""))))
        if done.returncode or done.stderr.strip() or not good:
            raise Unreadable(folder, "git worktree list failed or has another form")
        trees.append(tree)
    return trees


def heads(folder):
    """{branch: sha} of the repository that holds `folder`."""
    found = {}
    for line in git(folder, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads")[1].splitlines():
        sha, _, name = line.partition(" refs/heads/")
        if not name or not SHA.fullmatch(sha):
            raise Unreadable(folder, "git for-each-ref has another form")
        found[name] = sha
    return found


def holds(folder, branch_sha, sha):
    return git(folder, "merge-base", "--is-ancestor", sha, branch_sha, codes=(0, 1))[0] == 0


def in_use(path):
    """True if `lsof` lists an open file below the folder."""
    done = call(["lsof", "+D", path], 60)
    if done.stdout.strip():
        return True
    if done.returncode == 1 and not done.stdout and not done.stderr:
        return False
    raise Unreadable(path, "lsof failed (exit %d)" % done.returncode)


# -- paths -----------------------------------------------------------------------

def real(path):
    """The path with its links followed; as it is written if it is not there. An error on the way is unreadable.
    `realpath` alone would pass over both."""
    return path if look(path) is None else os.path.realpath(path)


def link_in(path):
    """The first link among the parts of `path` below the home, None if there is none. For a path outside the
    home: among all its parts, less those directly in the root, where a system keeps links of its own."""
    whole = Path(os.getcwd(), path)
    home = os.path.expanduser("~")
    parts = list(reversed(whole.parents))[2:] + [whole]
    for top in (Path(home), Path(real(home))):
        if top in whole.parents:
            parts = [p for p in parts if top in p.parents]
            break
    for part in parts:
        try:
            if stat.S_ISLNK(os.lstat(part).st_mode):
                return str(part)
        except (FileNotFoundError, NotADirectoryError):
            return None
        except (OSError, ValueError) as exc:
            raise Unreadable(part, exc)
    return None


def paths_in(text):
    """The paths of a text that start at the root or at the home."""
    found = PATH_QUOTED.findall(text) + [word.rstrip(".:") for word in PATH_WORD.findall(text)]
    return [os.path.expanduser(PINNED.sub("", path)) for path in dict.fromkeys(found)]


def standing(path):
    """The folder of `path` that is there: itself or the nearest one above it, None if that is only the root."""
    while True:
        info = look(path)
        if info is not None and stat.S_ISDIR(info.st_mode):
            return None if path == "/" else path
        path = os.path.dirname(path.rstrip("/")) or "/"


def measure(folder):
    """(bytes, entries) below a folder, by names and metadata only; no link is followed."""
    size, count, todo = 0, 0, [folder]
    while todo:
        base = todo.pop()
        for name in list_folder(base):
            path = os.path.join(base, name)
            try:
                info = os.lstat(path)
            except (OSError, ValueError) as exc:
                raise Unreadable(path, exc)
            count += 1
            if stat.S_ISDIR(info.st_mode):
                todo.append(path)
            else:
                size += info.st_size
    return size, count


def scratch_lines(text):
    """[(folder, repository or None)] of the `Scratch: <path> (<repo path>, <branch>)` lines."""
    found = []
    for line in text.splitlines():
        match = SCRATCH.fullmatch(line)
        if match:
            path, _, rest = match.group(1).replace("`", "").partition(" (")
            repo = rest.rpartition(", ")[0] or rest.rstrip(") ")
            found.append((os.path.expanduser(path.strip()), os.path.expanduser(repo.strip()) or None))
    return found


# -- the unit table ----------------------------------------------------------------

class Unit:
    def __init__(self, line, cells):
        self.line = line
        self.cells = cells
        self.name = cells.get("unit", "")
        self.id = (self.name.replace("`", "").split() or [""])[0]
        self.state = " ".join(cells["state"].lower().replace("`", "").replace("*", "").split())
        self.closed = CLOSED.match(self.state) is not None


def read_units(text):
    """The rows of the tables of units.md; each has the columns `unit` and `state`."""
    units, names = [], None
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip().startswith("|"):
            names = None
            continue
        cells = split_row(line)
        if names is None:
            names = [c.lower() for c in cells]
            if not {"unit", "state"} <= set(names):
                raise Unreadable("units.md", "the table at line %d has no column unit or no column state" % number)
            continue
        if all(set(c) <= set("-: ") for c in cells):
            continue
        row = dict(zip(names, cells))
        if len(cells) < len(names) or not row["state"] or not row["unit"]:
            raise Unreadable("units.md", "the row at line %d is too short, or has no unit or no state" % number)
        units.append(Unit(line, row))
    return units


# -- one marker ----------------------------------------------------------------------

class Seen(lead_handover.View):
    """One marker as `lead_handover.py check` judges it, on sources that are already read: one that cannot be
    read then hides no other marker."""

    def __init__(self, folder, log, inbox, marker):
        self.folder, self.log, self.inbox, self.marker, self.tasks = folder, log, inbox, marker, {}

    def is_settled(self, agent):
        """True if the log settles the agent for a stop line that shows it, and for each that shows it cut off."""
        shows = [(k, state) for k, line in enumerate(self.stops(self.marker), 1)
                 for i, state in line.agents if i == agent]
        settled = {k for k, _ in shows if self.settled(self.marker, agent, k)}
        return bool(settled) and all(k in settled for k, state in shows if lead_handover.cut(state))

    def cut_off(self, agent):
        """Why there is no result of this agent, None if there is one."""
        if not agent.answer:
            return "no file" if agent.answer is None else "answer file not known"
        code = self.no_result(agent)
        if code:
            return "exit %s" % code
        lacking = [what for what, path in (("no answer", agent.answer), ("no .exit", agent.answer + ".exit"))
                   if self.filled(path) is None]
        return " and ".join(lacking) or None

    def stopped(self):
        stops = self.stops(self.marker)
        return bool(stops) and stops[-1].problem(self.marker) is None


class LogCheck(focus_check.Checker):
    """The checks of `focus_check.py` that need the log alone; `Checker.k2_next` is asked apart."""

    def read_markers(self):
        return []

    def k2_next(self):
        pass

    def k4(self):
        pass


# -- the sixteen rows -----------------------------------------------------------------

class Doctor:
    def __init__(self, args):
        self.args = args
        self.focus = args.focus
        self.found = {}         # row -> [(kind, line)]
        self.unread = {}        # text -> None, in order
        self.unjudged = set()   # rows with something unreadable
        self.row = None
        self.kept = {}          # what was read: name -> value, None if it could not be read

    # what a row reports

    def unreadable(self, exc):
        self.unread[str(exc)] = None
        self.unjudged.add(self.row)

    def report(self, what, evidence, step, key, kind="broken", after=None):
        """One line. `after`: the entries of the log later than the state, for a row that can be noted."""
        key = "doctor:%d:%s" % (self.row, key)
        if self.row in CAN_BE_NOTED:
            line = HANDLED % key
            step += "; when that is done, a later log entry with the line `%s`" % line
            if any(line in entry.lines for entry in after or ()):
                kind = "noted"
        text = "row %d: %s | %s | %s | %s" % (self.row, what, evidence, step, key)
        self.found.setdefault(self.row, []).append((kind, text if kind == "broken" else kind + " " + text))

    # what the rows read, each thing once

    def once(self, name, read):
        """The value of `read()`, kept. If it is unreadable, the first row to ask gets the line, and each row is
        unjudged."""
        if name not in self.kept:
            try:
                self.kept[name] = (True, read())
            except Unreadable as exc:
                self.unreadable(exc)
                self.kept[name] = (False, None)
        good, value = self.kept[name]
        if not good:
            self.unjudged.add(self.row)
            raise Skip()
        return value

    def path(self, name):
        return os.path.join(self.focus, name)

    def text(self, name):
        """The text of a file of the folder, "" if it is not there."""
        return self.once(name, lambda: read_text(self.path(name)) if present(self.path(name)) else "")

    def log_text(self):
        return self.once("the log", lambda: read_text(self.path("log.md")))

    def log(self):
        return self.once("the parsed log", lambda: lead_handover.Log(self.log_text()))

    def later(self, line):
        """The entries of the log that start below this line."""
        return [e for e in self.log().entries if e.fields.line > line]

    def units(self):
        text = self.text("units.md")
        return self.once("the units", lambda: read_units(text))

    def markers(self, cancelled=False):
        """The markers of the folder; one that the log cancels only on request, and only if it can be read."""
        for name in self.once("the folder", lambda: list_folder(self.focus)):
            if not MARKER_FILE.fullmatch(name):
                continue
            try:
                if not self.is_cancelled(name):
                    yield self.once(name, lambda: lead_handover.open_marker(self.focus, name))
                elif cancelled:
                    yield lead_handover.open_marker(self.focus, name)
            except Skip:
                continue
            except Unreadable:      # only from a cancelled one: it gives nothing
                continue

    def is_cancelled(self, name):
        """False too for a log that cannot be read: the marker is then judged."""
        try:
            return any(lead_handover.CANCELLED % name in e.lines for e in self.log().entries)
        except Skip:
            return False

    def seen(self, marker, log=True):
        return Seen(self.focus, self.log() if log else None, self.text("inbox.md"), marker)

    def ps(self, pid):
        """True if the pid runs."""
        state = self.once("pid " + pid, lambda: self.ask_ps(pid))
        return state == "running"

    @staticmethod
    def ask_ps(pid):
        state = lead_handover.read_ps(pid)[0]
        if state == "unreadable":
            raise Unreadable("pid " + pid, "ps failed")
        return state

    def target(self):
        """The branch of the worktree that holds the focus folder, None if a link leads to it: it is not entered."""
        def read():
            if link_in(self.focus):
                return None
            name = git(self.focus, "symbolic-ref", "HEAD")[1].strip()
            if not name.startswith("refs/heads/"):
                raise Unreadable(self.focus, "git symbolic-ref has another form")
            return name[len("refs/heads/"):]
        return self.once("the target branch", read)

    def landing(self, folder):
        """[(branch, sha)]: the target branch, if this repository has it, and the default branch."""
        found = self.once("heads of " + folder, lambda: heads(folder))
        target = self.target()
        default = next((name for name in ("main", "master") if name in found), None)
        if default is None:
            raise Unreadable(folder, "no branch main or master")
        return [(name, found[name]) for name in dict.fromkeys((target, default)) if name in found]

    # the rows

    def row1(self):
        for marker in self.markers():
            for agent in marker.agents:
                view = self.seen(marker)
                try:
                    why = view.cut_off(agent)
                    if why is None or view.is_settled(agent.id):
                        continue
                except Unreadable as exc:
                    self.unreadable(exc)
                    try:
                        view.filled(agent.answer)       # the error can be of the `.exit` alone
                    except Unreadable as other:
                        self.unreadable(other)
                    continue
                step = "ask the harness for `%s`; " % agent.id
                if not marker.names(agent.id):
                    step += "the marker does not show what kind of agent it is: do not resume it"
                elif agent.answer:
                    step += "it is a command-line run: never resume it"
                else:
                    step += ("resume it only if a stop line shows it `interrupted` or `unknown` and it ended before its "
                             "final answer")
                self.report("agent %s was cut off or has no result" % agent.id, "%s: %s, not settled in log.md"
                            % (marker.name, why), step, "%s:%s" % (marker.name, agent.id))

    def row2(self):
        for marker in self.markers():
            for process in marker.processes:
                stops = self.seen(marker, log=False).stops(marker)
                try:
                    runs = self.ps(process.pid)
                except Skip:
                    continue
                finished = stops and all((process.pid, FINISHED) in line.pids for line in stops)
                if (runs and not stops) or (finished and not runs):
                    continue
                step = "its output is no result: run the step again"
                if runs:
                    step += " once `ps -p %s` shows no process" % process.pid
                self.report("a background process was cut off", "%s: pid %s %s, %d stop lines"
                            % (marker.name, process.pid, "running" if runs else "does not run", len(stops)),
                            step, "%s:%s" % (marker.name, process.pid))

    def row3(self):
        pids = [str(int(pid)) for line in self.text("next.md").splitlines() if PARTIAL.search(line)
                for pid in PID.findall(line)]
        for pid in dict.fromkeys(pids):
            try:
                runs = self.ps(pid)
            except Skip:
                continue
            if runs:
                self.report("a runner handed back while its steps ran", "next.md: PARTIAL, pid %s runs" % pid,
                            "wait for %s; the unit keeps its slot" % pid, "next.md:" + pid)

    def row4(self):
        for marker in self.markers():
            view, lines, files, write = self.seen(marker), [], [], {}
            if marker.count is None:
                self.unjudged.add(self.row)     # row 8 names the field
            else:
                write.update((line, None) for _, line in view.correct_lines(marker))
                lines = view.late(marker) if write or marker.number is None else []
            if marker.name == "HANDED-BACK" or not view.stopped():
                try:
                    scanned = self.once("the files", lambda: lead_handover.scan_folder(self.focus))
                except Skip:
                    scanned = []
                for path in lead_handover.newer_files(self.focus, marker, scanned):
                    text = [line for _, line in view.correct_file(marker, path)]
                    if text or marker.number is None:
                        files.append(path)
                        write.update((line, None) for line in text)
            if not lines and not files:
                continue
            log = self.log()
            if marker.count is not None and marker.sha is not None and log.sha(marker.count) != marker.sha:
                step = "no line to write: the log does not match the marker (row 15), so " + lead_handover.STOP_AND_TELL
            elif not write:
                step = "no line to write: the marker gives no entry number (row 8); files: " + ", ".join(map(shown, files))
            else:
                step = "one correction entry with the lines " + ", ".join("`%s`" % line for line in write)
            evidence = "%s: lines %s, %d files" % (marker.name, log.spans(lines) or "none", len(files))
            self.report("lines or files after the hand-back", evidence, step,
                        marker.name if marker.number is None else marker.number,
                        after=[] if marker.count is None else log.after(marker.count))

    def checker(self):
        self.log_text()
        def read():
            checker = LogCheck(Path(self.focus))
            checker.run()
            return checker
        return self.once("the log check", read)

    def row5(self):
        lines = {}      # entry number -> the line of the last entry that has it
        for e in self.log().entries:
            if e.number in lines:
                self.report("two log entries with one number", "log.md line %d: entry %d is also at line %d"
                            % (e.fields.line, e.number, lines[e.number]),
                            "a correction entry; the log is never edited", e.number, after=self.later(e.fields.line))
            lines[e.number] = e.fields.line

    def row6(self):
        for e in self.log().entries:
            starts = any(focus_check.is_running(value) and START.match(value.strip()) for value in e.fields.get("Result"))
            if starts and not any(e.fields.get("Id")):
                self.report("a unit logged as started with no agent", "log.md line %d: entry %d has no `- Id:`"
                            % (e.fields.line, e.number), "ask the harness, then a correction entry", e.number,
                            after=self.later(e.fields.line))

    def row7(self):
        units, named = self.units(), {}
        for e in self.log().entries:
            for value in e.fields.get("Intent"):
                unit, adds = worktree_adds(value)
                for name in unit.split("+") if adds else ():
                    name = name.strip("` ")
                    if name and name != "lead" and not any(name in (u.id, u.name) for u in units):
                        named.setdefault(name, e.number)
        for name, number in named.items():
            why = "log.md names it, units.md has no row"
            if lead_handover.ID.fullmatch(name):
                self.cannot_tell(name, why)
            else:       # free text of the log is never printed
                self.cannot_tell("the unit of log entry %d" % number, why, "log.md:%d" % number)
        for unit in units:
            if NOT_STARTED.match(unit.state):
                try:
                    self.judge_unit(unit)
                except Unreadable as exc:
                    self.unreadable(exc)
                except Skip:
                    pass

    def cannot_tell(self, unit, why, key=None):
        self.report("cannot tell for %s" % unit, why, "read the target and the default branch, as `conduct.md` says",
                    key or "units.md:" + unit, kind="warning")

    def judge_unit(self, unit):
        branches, home = self.named_in(unit)
        adds = [add for e in reversed(self.log().entries) for value in reversed(e.fields.get("Intent"))
                for name, found in [worktree_adds(value)] if name in (unit.id, unit.name) for add in reversed(found)]
        if branches:        # the Intent that made this branch counts before each other one
            adds = [add for add in adds if set(add[0]) & set(branches)] or adds
        elif not adds:
            return self.cannot_tell(unit.id, "no branch named in units.md or log.md")
        name = None
        for names, start, where in adds or [((), [], None)]:       # the latest whose repository has the branch
            place = self.place_of(where) if where else home or self.own_place()
            if place is None:
                return self.cannot_tell(unit.id, "the repository that is named is not there, or a link leads to it")
            known, names = self.once("heads of " + place, lambda: heads(place)), branches or names
            if any(b in known for b in names):
                tips = self.landing(place)
                name = next((b for b in reversed(names) if b in known and b not in [tip for tip, _ in tips]), None)
                if name is not None:
                    break
        if name is None:
            return self.cannot_tell(unit.id, "the branch that is named is not there")
        bases = SHA.findall(unit.cells.get("base sha", "")) or start
        if not bases:
            return self.cannot_tell(unit.id, "branch %s: no base sha named" % name)
        head = known[name]
        count = git(place, "rev-list", "--count", "%s..%s" % (bases[-1], head))[1].strip()
        if not count.isdigit():
            raise Unreadable(place, "git rev-list has another form")
        if int(count) == 0:
            return None
        branch = next((tip for tip, sha in tips if holds(place, sha, head)), None)
        if branch is None:
            return self.cannot_tell(unit.id, "branch %s: its head %s is in neither %s"
                                    % (name, head, " nor ".join(tip for tip, _ in tips)))
        return self.report("unit %s is reported as not started and is merged" % unit.id,
                           "units.md: %s; branch %s has %s commits beyond its base"
                           % (NOT_STARTED.match(unit.state).group(), name, count),
                           "it is merged: %s is in %s" % (head, branch), "units.md:" + unit.id)

    def named_in(self, unit):
        """(branches, main worktree or None) that the row names: ``branch `<name>` ``, its column `branch`, the path of
        a worktree. A path that is no worktree, and each one of the column `wait`, names no repository."""
        branches, found = BRANCH.findall(unit.line), []
        if unit.cells.get("branch"):
            branches.append(unit.cells["branch"])
        for path in paths_in(" | ".join(text for column, text in unit.cells.items() if column != "wait")):
            whole = real(path)
            for trees in (self.repository(path) or [], self.own_trees() or []):
                found += [(trees[0]["worktree"], tree) for tree in trees if tree["worktree"] == whole]
        named = [tree["branch"][len("refs/heads/"):] for _, tree in found if "branch" in tree]
        return branches or named, found[0][0] if found else None

    def place_of(self, where):
        """The main worktree of the repository that an Intent names by a path, None if the path is not there, has a
        link in it or is in no repository. A relative path starts at the checkout of the focus folder, or in it."""
        folder = os.path.realpath(self.focus)
        above = (Path(folder), *Path(folder).parents)
        tops = [tree["worktree"] for tree in self.own_trees() or [] if Path(tree["worktree"]) in above]
        for base in [max(tops, key=len)] * bool(tops) + [folder]:
            path = os.path.join(base, where)
            if link_in(path) is None and look(path) is not None:
                trees = self.repository(path)
                return trees[0]["worktree"] if trees else None
        return None

    def own_trees(self):
        """The worktrees of the repository of the focus folder, None if there is none or a link leads to it."""
        return None if link_in(self.focus) else self.trees(self.focus)

    def own_place(self):
        return None if link_in(self.focus) else self.focus

    def row8(self):
        for marker in self.markers():
            by_state = [(state, [f for f in lead_handover.FIELDS if marker.state[f] == state])
                        for state in ("missing", "unreadable")]
            text = "; ".join("%s: %s" % (state, ", ".join(fields)) for state, fields in by_state if fields)
            if text:
                self.report("a marker without its fields", marker.name, "the fields, " + text, marker.name)

    def row9(self):
        run = kit_version_check.Run()
        try:
            installed = kit_version_check.installed_version(run, self.args.harness, self.args.kit_root)
        except kit_version_check.Stop:
            for error in run.errors:
                self.unreadable("kit version: " + error)
            return
        for name in ["charter.md"] + self.open_briefs():
            try:
                text = read_text(self.path(name))
            except Unreadable as exc:
                self.unreadable(exc)
                continue
            warnings = [w[len(name) + 2:] for w in kit_version_check.scan(run, name, text, installed, "brief")]
            # the value of an unknown kit is text of the file
            warnings = ["unknown kit" if w.startswith("unknown kit ") else w for w in warnings]
            if warnings:
                self.report("an old kit, or none, is named", "%s: %s" % (name, "; ".join(warnings)),
                            "%s: it should name kit %s" % (name, installed), name)

    def open_briefs(self):
        """The files of briefs/, less those of a unit that is merged or done."""
        try:
            units = self.units()
            names = self.once("briefs", lambda: list_folder(self.path("briefs")) if present(self.path("briefs")) else [])
        except Skip:
            return []
        found = []
        for name in names:
            of = [u for u in units if re.match(re.escape(u.id) + r"(?![A-Za-z0-9])", name)]
            unit = max(of, key=lambda u: len(u.id), default=None)       # `P-a.md` is of P-a, not of P
            if unit is None or not unit.closed:
                found.append("briefs/" + name)
        return found

    def row10(self):
        lines, before, limit = self.log_text().splitlines(), None, clock() + AHEAD
        for e in self.log().entries:
            head = lines[e.fields.line - 1]
            found = TIME.match(head, focus_check.ENTRY.match(head).end())
            if not found:
                continue
            try:
                time = datetime.strptime(" ".join(found.group(1, 2)), "%Y-%m-%d %H:%M")
                if found.group(3):
                    zone = datetime.strptime(found.group(3).strip().replace("Z", "+0000"), "%z").tzinfo
                    time = time.replace(tzinfo=zone).astimezone().replace(tzinfo=None)
            except (ValueError, OverflowError):
                self.unreadable(Unreadable("log.md", "the time of entry %d" % e.number))
                continue
            why = [text for text, bad in (("later than the clock", time > limit),
                                          ("earlier than the entry before it", before is not None and time < before)) if bad]
            if why:
                self.report("a log time that cannot be right", "log.md line %d: entry %d is %s"
                            % (e.fields.line, e.number, " and ".join(why)), "suspect: a correction entry", e.number,
                            after=self.later(e.fields.line))
            before = time

    def row11(self):
        cost = self.path("cost")
        try:
            if cost_table.absent(cost):
                self.report("no cost/ folder", "cost: not there", "`--fix` makes it", "cost")
                return
            if not stat.S_ISDIR(cost_table.mode_of(cost)):
                raise Unreadable(cost, "not a folder")
            files, lines = cost_table.cost_files(self.focus), []
        except cost_table.Usage as exc:
            self.unreadable(exc)
            return
        for path in files:
            try:
                lines.append(any(line.strip() for line in cost_table.read_text(path).splitlines()))
            except cost_table.Usage as exc:
                self.unreadable(exc)
        if len(lines) == len(files) and not any(lines):
            self.report("no records", "cost: %d *.cost files, none with a line" % len(lines),
                        "a record for each run, as `budget.md` says", "cost")

    def row12(self):
        checker = self.checker()
        self.text("next.md")
        checker.failures = []
        focus_check.Checker.k2_next(checker)
        if checker.failures:
            self.report("the Intent of next.md is behind the log", "next.md: not the last Intent of log.md",
                        "Intent %d belongs there" % max(checker.intents), "next.md")
            checker.failures = []

    def trees(self, folder):
        return self.once("worktrees of " + folder, lambda: list_trees(folder))

    def repository(self, path):
        """The worktrees of the repository that holds a path, None if none does. No link is entered: it is looked up
        from the folder above the first one."""
        link = link_in(path)
        folder = standing(os.path.dirname(link) if link else path)
        return self.trees(folder) if folder else None

    def scratch(self):
        """The `Scratch:` lines of next.md and of the log, as far as the two can be read."""
        found = []
        for read in (lambda: self.text("next.md"), self.log_text):
            try:
                found += scratch_lines(read())
            except Skip:
                pass
        return dict.fromkeys(found)

    def repositories(self):
        """{path of the main worktree: worktrees} of each repository that units.md or a `Scratch:` line names."""
        scratch = self.scratch()
        folders = [path for path, _ in scratch]     # row 16 lists a link in one of these
        paths = [path for pair in scratch for path in pair if path]
        try:
            paths += paths_in(self.text("units.md"))
            if self.units():
                paths.append(None)      # the files of a unit are paths of this repository
        except Skip:
            pass
        found, inside = {}, None
        if link_in(self.focus):     # one line for the folder and all that is named in it
            inside = Path(os.getcwd(), self.focus)
            self.report("a path not looked at for worktrees", "%s: link, not read" % self.focus,
                        "look where the link leads; " + CLEAN_UP, self.focus, kind="warning")
        for path in dict.fromkeys(paths):
            try:
                if path is None:
                    trees = self.own_trees()
                else:
                    whole = os.path.join(self.focus, path)
                    if inside and inside in (Path(whole), *Path(whole).parents):
                        continue
                    trees = self.repository(whole)
                    if not trees and path not in folders and link_in(whole):
                        self.report("a path not looked at for worktrees", "%s: link, not read" % whole,
                                    "look where the link leads; " + CLEAN_UP, whole, kind="warning")
            except Unreadable as exc:
                self.unreadable(exc)
            except Skip:
                pass
            else:
                if trees:
                    found.setdefault(trees[0]["worktree"], trees)
        return found

    def row13(self):
        folder = Path(os.path.realpath(self.focus))
        above = (folder, *folder.parents)
        for trees in self.repositories().values():
            for tree in trees[1:]:
                path = tree["worktree"]
                try:
                    target = self.target()
                    if Path(path) in above if target is None else tree.get("branch") == "refs/heads/" + target:
                        continue
                except Skip:
                    pass
                try:
                    link = link_in(path)
                    if link is None and look(path) is None:
                        continue
                    kind = "link, not read" if link else self.tree_class(tree)
                except Unreadable as exc:
                    self.unreadable(exc)
                    kind = "unreadable"
                except Skip:
                    kind = "unreadable"
                clean = kind == "merged and clean"
                step = "`git worktree remove %s`" % shlex.quote(path) if clean else "no removal: it is only listed"
                self.report("a worktree left behind", "%s: %s%s" % (path, kind, ", locked" if "locked" in tree else ""),
                            "%s; %s" % (CLEAN_UP, step) if clean else "%s; %s" % (step, CLEAN_UP), path,
                            kind="broken" if clean else "warning")

    def tree_class(self, tree):
        """The class of one worktree. Every question is asked first: `unreadable` comes before each other class."""
        path = tree["worktree"]
        used = in_use(path)
        status = git(path, "status", "--porcelain", "-z", "--untracked-files=normal", "--ignored=traditional",
                     "--ignore-submodules=none")[1]
        merged = [holds(path, sha, tree["HEAD"]) for _, sha in self.landing(path)]
        if used:
            return "in use"
        if status:
            return "ignored files" if all(item.startswith("!! ") for item in status.split("\0")[:-1]) else "dirty"
        return "merged and clean" if any(merged) else "not merged"

    def row14(self):
        info = look(self.path("units.md"))
        if info is not None and info.st_size > UNITS_MAX:
            self.report("units.md is too long", "units.md: %d bytes, over %d" % (info.st_size, UNITS_MAX),
                        "move the detail of closed rows to the log", "units.md", kind="warning")

    def row15(self):
        log, facts = self.log(), []
        if self.args.saved:
            facts.append(("--saved",) + self.args.saved)
        for marker in self.markers(cancelled=True):
            if marker.count is None or marker.sha is None:
                if not self.is_cancelled(marker.name):
                    self.unjudged.add(self.row)     # row 8 names the field
            else:
                facts.append((marker.name, marker.count, marker.sha))
        try:
            text = self.text("next.md")
            fact = log_facts(text)
            if fact:
                facts.append(("next.md",) + fact)
            elif text or present(self.path("next.md")):
                self.report("no hash to compare", "next.md: its facts give no line count with a sha256 of log.md",
                            lead_handover.STOP_AND_TELL, "next.md")
        except Skip:
            pass
        for name, count, sha in facts:
            if log.sha(count) != sha:
                self.report("the log does not match its hash", "%s: the first %d lines of log.md (it has %d)"
                            % (name, count, log.total), lead_handover.STOP_AND_TELL, name)

    def row16(self):
        folders = dict.fromkeys(os.path.join(self.focus, path) for path, _ in self.scratch())
        try:
            units = self.units()
        except Skip:
            units = []
        closed = bool(units) and all(u.closed for u in units)
        for path in folders:
            try:
                link = link_in(path)
                if link is None and look(path) is None:
                    continue
                if link is not None:
                    self.report("a scratch folder left behind", "%s: link, not read" % path,
                                "look where the link leads; " + CLEAN_UP, path, kind="warning")
                    continue
                size, count = measure(path)
                used = in_use(path)
            except Unreadable as exc:
                self.unreadable(exc)
                continue
            self.report("a scratch folder left behind", "%s: %d bytes, %d entries, %s"
                        % (path, size, count, "in use" if used else "not in use"),
                        "every unit is closed: %s, then the folder can go" % CLEAN_UP if closed
                        else "it stays until every unit is merged or done", path, kind="broken" if closed else "warning")

    # the run

    def judge(self, row):
        self.row = row
        self.found.pop(row, None)
        try:
            getattr(self, "row%d" % row)()
        except Unreadable as exc:
            self.unreadable(exc)
        except Skip:
            pass
        except Exception as exc:
            self.unreadable("row %d: %s" % (row, type(exc).__name__))

    def run(self):
        try:
            self.once("the folder", lambda: list_folder(self.focus))
        except Skip:
            self.unjudged = set(range(1, ROWS + 1))
            return
        for row in range(1, ROWS + 1):
            self.judge(row)

    def fix(self):
        """The line that says what --fix did."""
        self.row = 11
        nothing, failed = "--fix: nothing repaired: ", "--fix: failed"
        if self.unread:
            return nothing + "something is unreadable"
        cost, record = self.path("cost"), self.path("doctor.log")
        try:
            link = link_in(self.focus)
            if link is not None:
                return nothing + "%s is a link" % link
            there = present(record)
            if there:
                info = os.lstat(record)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    return nothing + "doctor.log is a link, no regular file or has more than one name"
            if not cost_table.absent(cost):
                return nothing + "cost/ is there"
            # opened as `append_line` does, before cost/ is made
            os.close(os.open(record, os.O_RDWR | os.O_APPEND | os.O_CREAT | lead_handover.NO_LINK, 0o644))
            try:
                os.mkdir(cost)
            except Exception:
                if not there:
                    os.unlink(record)
                raise
            try:
                lead_handover.append_line(record, clock().strftime("%Y-%m-%d %H:%M") + " made cost/ (doctor:11:cost)")
            except Exception:
                os.rmdir(cost)
                failed = nothing + "doctor.log could not be written"
                if not there:
                    os.unlink(record)
                raise
        except (Unreadable, cost_table.Usage, lead_handover.Failed, OSError) as exc:
            self.unreadable("--fix: %s" % exc)
            return failed
        except Exception as exc:
            self.unreadable("row 11: %s" % type(exc).__name__)
            return failed
        self.judge(11)
        return "--fix: made cost/, one line in doctor.log"

    def lines(self, fixed):
        rows = [pair for row in sorted(self.found) for pair in self.found[row]]
        counts = {kind: sum(1 for k, _ in rows if k == kind) for kind in ("broken", "noted", "warning")}
        out = [line for _, line in rows] + ["unreadable: " + text for text in self.unread] + ([fixed] if fixed else [])
        out.append("rows checked: %d of %d; broken %d, noted %d, warning %d, unreadable %d"
                   % (ROWS - len(self.unjudged), ROWS, counts["broken"], counts["noted"], counts["warning"],
                      len(self.unread)))
        return (2 if self.unread else 1 if counts["broken"] else 0), out


def clock():
    return datetime.now()


def worktree_adds(value):
    """(unit, [(branches, base shas, path of the repository or None)]) of an Intent, one item for each `git worktree add`
    of its `run:` part. The path is that of `git -C`, else that of `at:`; `@none` is outside git and names none. An
    Intent that `split_intent` cannot split names no unit: its text is not one."""
    unit, values, _ = focus_check.split_intent(value)
    if len(values) != len(focus_check.PARTS):
        return "", []
    at, _, pin = values["at"].replace("`", "").rpartition("@")
    adds = []
    for found in WORKTREE_ADD.finditer(values["run"].replace("`", "")):
        words, new, rest = found.group(2).split(), None, []
        while words:
            word = words.pop(0)
            if word in ("-b", "-B") and words:
                new = words.pop(0)
            elif not word.startswith("-"):
                rest.append(word)
        branches = [new] if new else rest[1:2] or [os.path.basename(path.rstrip("/")) for path in rest[:1]]
        where = (found.group(1) or "").strip("\"'") or (at if pin != "none" else "")
        adds.append((branches, [word for word in rest[1:2] if new and SHA.fullmatch(word)],
                     os.path.expanduser(where) or None))
    return unit.strip("` "), adds


def log_facts(text):
    """(line count, sha256) that the facts of next.md give for log.md, None if they do not give one of each. The facts
    are the list below `Written against:` or `Facts`; with no such heading there are none."""
    lines = text.replace("`", "").splitlines()
    start = next((k for k, line in enumerate(lines) if FACTS.match(line)), None)
    if start is None:
        return None
    facts = [lines[start]]
    for line in lines[start + 1:]:
        if line.strip() and not line.startswith(("- ", "* ", " ", "\t")):
            break
        facts.append(line)
    own = [re.sub(r"charter\.md.*?(?=log\.md|$)", "", line) for line in facts if "log.md" in line]
    counts = {int(n) for line in own for pattern in lead_handover.LINE_COUNTS for n in pattern.findall(line)}
    shas = {sha.lower() for line in own for sha in lead_handover.SHA.findall(line)}
    return (counts.pop(), shas.pop()) if len(counts) == len(shas) == 1 else None


def parse(argv):
    parser = Parser(prog="focus_doctor.py", allow_abbrev=False, add_help=False)
    parser.add_argument("focus")
    parser.add_argument("--saved")
    parser.add_argument("--harness", choices=kit_version_check.HARNESSES, default="claude-code")
    parser.add_argument("--kit-root")
    parser.add_argument("--fix", action="store_true")
    args = parser.parse_args(argv)
    if not args.focus:
        raise Usage("the focus folder is empty")
    if args.saved is not None:
        args.saved = lead_handover.parse(["check", "--focus=" + args.focus, "--saved=" + args.saved]).saved
    return args


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "-h" in argv or "--help" in argv:
        return 0 if all([put(sys.stdout, line) for line in __doc__.strip().split("\n")]) else 2
    try:
        args = parse(argv)
    except Usage as exc:
        put(sys.stderr, one_line("usage error: %s" % exc))
        return 2
    doctor = Doctor(args)
    doctor.run()
    code, out = doctor.lines(doctor.fix() if args.fix else None)
    written = [put(sys.stdout, one_line(line)) for line in out]
    return code if all(written) else 2


if __name__ == "__main__":
    # put() has flushed every line; a second flush at shutdown could change the exit code
    os._exit(main())
