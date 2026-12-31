#!/usr/bin/env python3
"""What is broken in a focus folder (standard library only, no network).

focus_doctor.py <focus> [--saved <count>:<sha256>] [--harness claude-code|codex|copilot]
                [--kit-root <folder>] [--old-markers]

It searches the folder, decides nothing and writes nothing. It starts, stops and messages
no agent and no process. It prints numbers, ids, keys, sizes and paths, never the text of a file.

  row <n>: <what> | <evidence> | <next step> | doctor:<n>:<entry number or path>

The last part is the key. A line with nothing in front is a broken state; `warning` is
only listed. `noted` is a line of row 4, 5, 6 or 10 whose key a later log entry holds as
`- Handled: <key>`, alone on its line. Where one file has several states, the key is the
path, a colon and the agent, pid or unit.

`grouped` is in front of several lines on older markers (each HANDED-BACK.<n>, but the highest one if
there is no HANDED-BACK) that have the same words: the words once, with <n> for the marker and <id> for
the agent or pid, and behind the key each id with its markers. An id can stand in several such lines.
Lines with other words stay apart. `older markers:` counts these markers, and those with a line that is
not `noted`. Lines of row 4 and `unreadable:` lines are never grouped. --old-markers prints each line on its own.

   1 an agent cut off by the stop of the old lead     9 an old kit in the charter or a brief
   2 a background process cut off                    10 a log time ahead of the clock, or going back
   3 a PARTIAL report whose process runs             11 no cost/ folder, or no records in it
   4 lines or files after the hand-back              12 the Intent of next.md is behind the log
   5 two log entries with one number                 13 worktrees left behind
   6 a start entry with no id                        14 units.md over 4,096 bytes
   7 a planned or ready unit that is merged          15 the log does not match its hash
   8 a marker without its fields                     16 scratch folders left behind

A marker that the log cancels (`- Cancelled: HANDED-BACK.<n>`) counts for row 15, and in row 1
only for the others: no line after it settles an agent of an earlier one that it lists too, a
cancelled HANDED-BACK shares its files. A later marker, cancelled or not, leaves the earlier ones
open and gives exit 2 if it, its line count or its agents cannot be read, if it counts more lines than
log.md has, if its name and its `Log:` line differ in the number, or if it is cancelled and not there.
Row 1 takes the number of the marker it judges from the file name only, so it can call an agent settled
where `lead_handover.py check` says NO for that marker: then check decides.
--saved is a line count and sha256 of log.md that the caller kept. --harness (claude-code
if not given) and --kit-root are those of kit_version_check.py, for row 9.

The focus folder is given by its real path: below the home, a link in it is not followed.

Exit codes: 0 nothing broken (`noted` and `warning` lines may be there), 1 a broken state,
2 a usage error, or something could not be read (one `unreadable:` line each) or printed.
"""
import os
import re
import shlex
import stat
import subprocess
import sys
from datetime import datetime, timedelta
from itertools import zip_longest
from pathlib import Path

_KEEP = sys.dont_write_bytecode
sys.dont_write_bytecode = True      # the tool writes nothing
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
# The form is `<path> (<repository>, <branch>)`; each of the three may stand between backticks.
SCRATCH_FORM = re.compile(r"(`?)(?P<folder>[^`]+)\1 \((`?)(?P<repo>(?:(?!, )[^`])+)\3, (`?)[^\s`]+\5\)\s*")
SCRATCH_UNTOLD = re.compile(r"""["'\\$*]""")
SHA = re.compile(r"(?<![\w-])(?:[0-9a-f]{64}|[0-9a-f]{7,40})(?![\w-])")
# What ends a word in a cell of units.md, and the columns whose words name no branch of the row.
WORD_END = re.compile(r"[\s`,;()\[\]{}<>]+")
OTHER_UNITS = ("depends on", "check", "wait")
# A path in units.md starts at the root or the home: all that stands between backticks, or a word.
ROOTED = re.compile(r"~?/|~$")
WORD = re.compile(r"[^\s,;]+")
TICKED = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
# What may stand right before and right behind the backticks; with other text there, they hold only a part of a word.
BEFORE = re.compile(r"""(?:^|[\s,;])[(\[{<"'*_]*$""")
BEHIND = re.compile(r"""[.:!?)\]}>"'*_]*(?:[\s,;]|$)""")
# With one of these in it, a path cannot be told; and a word that does not start with a path, but may hold one.
UNTOLD = re.compile(r"""["'`\u2018\u2019\u201c\u201d\\$*()\[\]{}<>]""")
MAY_HOLD = re.compile(r"\$[A-Za-z_({]|(?:[^\w.~/@*-]|^[*_]+)~?/(?!/)|(?<![\w./-])~[A-Za-z_]")
# The time of an entry stands right after its number.
TIME = re.compile(r"[\s*_`(\[]*([0-9]{4}-[0-9]{2}-[0-9]{2})[ T]([0-9]{2}:[0-9]{2})(?::[0-9]{2})?"
                  r"(Z|(?:(?<=T[0-9]{2}:[0-9]{2})|(?<=T[0-9]{2}:[0-9]{2}:[0-9]{2}))[+-][0-9]{2}:[0-9]{2}"
                  r"| [+-][0-9]{4}(?!\w))?")
TREE_KEYS = ("worktree", "HEAD", "branch", "detached", "bare", "locked", "prunable")
# The heading of the facts that next.md was written against: the word alone, or the line of the example.
FACTS = re.compile(r" {0,3}#+\s+Facts\s*$|Written against:", re.I)
# What `lsof` on Linux says of a file system that it may not look at. A name with an escaped character is not compared.
NO_STAT = re.compile(r"lsof: WARNING: can't stat\(\) .+? file system (/[^\\^]*)")
NO_STAT_END = "Output information may be incomplete."
NO_REPO = re.compile(r"fatal: not a git repository \(or any")

# They stand in a line for the name of a marker and for its agent or pid, until `fill`. An escape in the
# path of an answer can give these characters too, but no way was found for them into a line that goes through `fill`.
NAME, WHO = "\ud801", "\ud802"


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
        good = (pairs[0][0] == "worktree" and re.match("(?:[A-Za-z]:)?/", tree["worktree"]) and set(tree) <= set(TREE_KEYS)
                and len(tree) == len(pairs)     # no field stands twice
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
    if done.returncode == 1 and not done.stdout and not lsof_errors(os.fsdecode(done.stderr), path):
        return False
    raise Unreadable(path, "lsof failed (exit %d)" % done.returncode)


def lsof_errors(text, path):
    """The lines of an error text of `lsof`, less each pair on a file system that is not the folder, above or below it."""
    lines, left = text.splitlines(), []
    while lines:
        line = lines.pop(0)
        found = NO_STAT.fullmatch(line)
        if (found and lines and lines[0].strip() == NO_STAT_END
                and os.path.commonpath([found.group(1), path]) not in map(os.path.normpath, (found.group(1), path))):
            lines.pop(0)
        else:
            left.append(line)
    return left


# -- paths -----------------------------------------------------------------------

def identity(path):
    """The device and inode number of what the path names, None if it is not there: the same for the same thing."""
    info = look(path)
    return info and (info.st_dev, info.st_ino)


def link_in(path):
    """The first link among the parts of `path` below the home, None if there is none or it is outside the home."""
    home = identity(os.path.expanduser("~"))
    try:
        whole = Path(os.getcwd(), path)
        parts = list(reversed(whole.parents)) + [whole]
        top = next((k for k, part in enumerate(parts) if home and identity(part) == home), len(parts))
        for part in parts[top + 1:]:
            if stat.S_ISLNK(os.lstat(part).st_mode):
                return str(part)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except (OSError, ValueError) as exc:
        raise Unreadable(path, exc)
    return None


def cells_of(line):
    """The cells of a line of a table, else the line. `split_row` takes the backticks off a cell that starts and ends
    with one, but they tell where a path ends: it gets each backtick as a character that no text read from a file has."""
    if not line.strip().startswith("|"):
        return [line]
    return [cell.replace("\ud800", "`") for cell in split_row(line.replace("`", "\ud800"))]


def paths_in(text):
    """[(path, line number, sure)] of the paths of units.md that start at the root or at the home, each whole and as it
    is written; None for one that cannot be told. One with a blank, comma or semicolon is not sure: it may be a
    command or a list."""
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        for cell in cells_of(line):
            parts, rest, end = [], "", 0
            for match in TICKED.finditer(cell):
                if BEFORE.search(cell[:match.start()]) and BEHIND.match(cell, match.end()):
                    inner = match.group(2).strip()
                    parts += [inner] if ROOTED.match(inner) else WORD.findall(inner)
                    rest, end = rest + cell[end:match.start()] + " ", match.end()
            for part in parts + WORD.findall(rest + cell[end:]):
                if ROOTED.match(part) and not UNTOLD.search(part):
                    found.append((os.path.expanduser(part), number, WORD.fullmatch(part) is not None))
                elif ROOTED.match(part) or MAY_HOLD.search(part):
                    found.append((None, number, False))
    return found


def scratch_lines(text):
    """[(line number, (folder, repository))] of the `Scratch:` lines, None in place of the pair for a line of another
    form, and in place of a path that is not absolute. Only the repository may start at the home."""
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        match = SCRATCH.fullmatch(line)
        if match:
            form = SCRATCH_FORM.fullmatch(match.group(1)) if match.group(1).count(" (") == 1 else None
            pair = form and form.group("folder", "repo")
            if not form or SCRATCH_UNTOLD.search("".join(pair)) or re.match("~[^/]", pair[1]):
                found.append((number, None))
            else:
                paths = pair[0], os.path.expanduser(pair[1])
                found.append((number, tuple(p if os.path.isabs(p) else None for p in paths)))
    return found


# -- the unit table ----------------------------------------------------------------

def words(text):
    return [word for word in (part.rstrip(".:") for part in WORD_END.split(text)) if word]


class Unit:
    def __init__(self, row, texts):
        self.id = (words(row["unit"]) or [""])[0]
        self.base = SHA.findall(row.get("base sha", ""))[-1:]
        self.words = {word for text in texts for word in words(text)}
        self.state = " ".join(row["state"].lower().replace("`", "").replace("*", "").split())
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
        units.append(Unit(row, [cell for name, cell in zip_longest(names, cells) if name not in OTHER_UNITS]))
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
        if not lacking and self.left(self.marker, agent) != "saved":
            return "a stop line shows its end before the .exit"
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
        self.names = []         # the files of the folder
        self.forms = {}         # line -> (the line before `fill`, name of the marker, agent or pid)
        self.kept = {}          # what was read: name -> (True, value), or (False, why) if it could not be read

    # what a row reports

    def unreadable(self, exc, marker=False):
        """`marker`: the path is that of a marker, which has an open line then."""
        self.unread[str(exc)] = None
        self.unjudged.add(self.row)
        if marker:
            self.fill("unreadable: %s" % exc, str(exc)[len("cannot read " + self.path("")):].partition(":")[0])

    def fill(self, text, name="", who=""):
        line = text.replace(NAME, name).replace(WHO, who)
        self.forms[line] = text, name, who
        return line

    def report(self, what, evidence, step, key, kind="broken", after=None, of=()):
        """One line. `after`: the entries of the log later than the state, for a row that can be noted."""
        key = "doctor:%d:%s" % (self.row, key)
        if self.row in CAN_BE_NOTED:
            line = HANDLED % key
            step += "; when that is done, a later log entry with the line `%s`" % line
            if any(line in entry.lines for entry in after or ()):
                kind = "noted"
        text = "row %d: %s | %s | %s | %s" % (self.row, what, evidence, step, key)
        self.found.setdefault(self.row, []).append((kind, self.fill(text if kind == "broken" else kind + " " + text, *of)))

    # what the rows read, each thing once

    def once(self, name, read):
        """The value of `read()`, kept. If it is unreadable, the first row to ask gets the line, and each row is
        unjudged."""
        if name not in self.kept:
            try:
                self.kept[name] = (True, read())
            except Unreadable as exc:
                self.unreadable(exc, MARKER_FILE.fullmatch(name))
                self.kept[name] = (False, exc)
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
        """The markers of the folder; one that the log cancels only on request, and only if its fields can be read."""
        for name in self.once("the folder", lambda: list_folder(self.focus)):
            if not MARKER_FILE.fullmatch(name):
                continue
            try:
                if not self.is_cancelled(name):
                    yield self.once(name, lambda: lead_handover.open_marker(self.focus, name))
                elif cancelled:
                    marker = lead_handover.open_marker(self.focus, name)
                    if not marker.field_reasons():
                        yield marker
            except Skip:
                continue
            except Unreadable:      # only from a cancelled one: it gives nothing
                continue

    def cancelled_markers(self):
        return self.once("the cancelled markers", lambda: lead_handover.cancelled_markers(self.focus, [
            name for name in list_folder(self.focus) if MARKER_FILE.fullmatch(name) and self.is_cancelled(name)], self.log()))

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
        """The branch of the worktree that holds the focus folder."""
        def read():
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
        markers = list(self.markers())
        lost = {name: why for name, (good, why) in self.kept.items() if MARKER_FILE.fullmatch(name) and not good}
        for marker in markers:
            for agent in marker.agents:
                view = self.seen(marker)
                view.others = [other for other in markers if other is not marker]
                view.dropped, unsure, view.gone = self.cancelled_markers()
                view.unsure = dict(unsure, **lost)
                view.newest = [other for other in view.dropped if other.name == "HANDED-BACK"]     # as `check` reads it
                sure = True
                try:
                    view.bounded(marker)
                except Unreadable as exc:
                    self.unreadable(exc, marker=True)
                    sure = False        # a line that seems to settle it can be of the later hand-back
                try:
                    why = view.cut_off(agent)
                    if why is None or sure and view.is_settled(agent.id):
                        continue
                except Unreadable as exc:
                    self.unreadable(exc)
                    try:
                        view.filled(agent.answer)       # the error can be of the `.exit` alone
                    except Unreadable as other:
                        self.unreadable(other)
                    continue
                step = "ask the harness for `%s`; " % WHO
                if not marker.names(agent.id):
                    step += "the marker does not show what kind of agent it is: do not resume it"
                elif agent.answer:
                    step += "it is a command-line run: never resume it"
                else:
                    step += ("resume it only if a stop line shows it `interrupted` or `unknown` and it ended before its "
                             "final answer")
                self.report("agent %s was cut off or has no result" % WHO, "%s: %s, not settled in log.md"
                            % (NAME, why), step, "%s:%s" % (NAME, WHO), of=(marker.name, agent.id))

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
                    step += " once `ps -p %s` shows no process" % WHO
                self.report("a background process was cut off", "%s: pid %s %s, %d stop lines"
                            % (NAME, WHO, "running" if runs else "does not run", len(stops)),
                            step, "%s:%s" % (NAME, WHO), of=(marker.name, process.pid))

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
                    scanned = self.once("the files", self.scan)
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
                        after=[] if marker.count is None else log.after(marker.count), of=(marker.name,))

    def scan(self):
        """`scan_folder` of the focus folder, less each marker that the log cancels: it is not opened."""
        return lead_handover.scan_folder(self.focus, [name for name in list_folder(self.focus)
                                                      if MARKER_FILE.fullmatch(name) and self.is_cancelled(name)])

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
        for unit in self.units():
            if NOT_STARTED.match(unit.state):
                try:
                    self.judge_unit(unit)
                except Unreadable as exc:
                    self.unreadable(exc)
                except Skip:
                    pass

    def judge_unit(self, unit):
        """The branches that the row names, or that have the name of the unit, in the repository of the focus folder."""
        tips = self.landing(self.focus)
        known = self.once("heads of " + self.focus, lambda: heads(self.focus))
        folder = os.path.basename(os.path.abspath(self.focus))
        own = [name.lower() for name in (unit.id, "%s-%s" % (folder, unit.id))]
        merged = None
        for name, head in sorted(known.items()):
            if name in [tip for tip, _ in tips] or name not in unit.words and name.lower() not in own:
                continue
            branch = next((tip for tip, sha in tips if holds(self.focus, sha, head)), None)
            if branch is None:
                continue
            merged = "branch %s: its head %s is in %s" % (name, head, branch)
            if not any(head in self.first_parents(sha) for _, sha in tips):
                why = "merged with a merge commit"
            elif any(holds(self.focus, head, base) and not holds(self.focus, base, head) for base in unit.base):
                why = "beyond its base sha"
            else:
                continue
            return self.report("unit %s is reported as not started and is merged" % unit.id, "units.md: %s; branch %s, %s"
                               % (NOT_STARTED.match(unit.state).group(), name, why),
                               "it is merged: %s is in %s" % (head, branch), "units.md:" + unit.id)
        return self.report("cannot tell for %s" % unit.id, merged or "no branch of it has its head in the target or the "
                           "default branch", "read the two branches, as `conduct.md` says", "units.md:" + unit.id,
                           kind="warning")

    def first_parents(self, tip):
        """The commits of the first-parent line of a branch."""
        def read():
            line = git(self.focus, "rev-list", "--first-parent", tip)[1].split()
            if line[:1] != [tip]:
                raise Unreadable(self.focus, "git rev-list has another form")
            return set(line)
        return self.once("the first-parent line of " + tip, read)

    def row8(self):
        for marker in self.markers():
            by_state = [(state, [f for f in lead_handover.FIELDS if marker.state[f] == state])
                        for state in ("missing", "unreadable")]
            text = "; ".join("%s: %s" % (state, ", ".join(fields)) for state, fields in by_state if fields)
            if text:
                self.report("a marker without its fields", NAME, "the fields, " + text, NAME, of=(marker.name,))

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
                self.report("no cost/ folder", "cost: not there", "`mkdir %s`" % shlex.quote(cost), "cost")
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

    def repository(self, path, entered=True):
        """The worktrees of the repository that holds a path, None if none does or the path is not there. No link is
        entered: it is looked up from the folder above the first one, as is a path that is not to be entered."""
        link = link_in(path)
        if link is None:
            info = look(path)
            if info is None:
                return None
            entered = entered and stat.S_ISDIR(info.st_mode)
        return self.trees(path if entered and link is None else os.path.dirname((link or path).rstrip("/")) or "/")

    def scratch(self):
        """[(place, (folder, repository) or None)] of the `Scratch:` lines of next.md and of the log, as far as the two
        can be read."""
        found = []
        for name, read in (("next.md", lambda: self.text("next.md")), ("log.md", self.log_text)):
            try:
                found += [("%s line %d" % (name, number), pair) for number, pair in scratch_lines(read())]
            except Skip:
                pass
        return found

    def not_told(self, place):
        """The warning for a line with a path that cannot be told from the text around it."""
        self.report("path not read", place, "look at that line; " + CLEAN_UP, place.replace(" line ", ":"), kind="warning")

    def repositories(self):
        """The worktrees of the repository of the focus folder and of each that units.md or a `Scratch:` line names."""
        asked = {(self.focus, True): None}      # (path, entered) -> its place, if it may be another text
        untold = {}                             # the places of what was not looked up, in order
        for folder, repo in (pair for _, pair in self.scratch() if pair):
            # A scratch folder is not entered; row 16 has the line for a link in its path or a line of another form.
            asked.update({(path, entered): None for path, entered in ((folder, False), (repo, True)) if path})
        try:
            for path, number, sure in paths_in(self.text("units.md")):
                place = "units.md line %d" % number
                if path is None:
                    untold[place] = None
                else:
                    asked.setdefault((path, True), None if sure else place)
        except Skip:
            pass
        found = {}
        for (path, entered), place in asked.items():
            try:
                trees = self.repository(path, entered)
                if trees:
                    found.setdefault(identity(trees[0]["worktree"]) or path, trees)
                elif entered and link_in(path):
                    self.report("a path not looked at for worktrees", "%s: link, not read" % path,
                                "look where the link leads; " + CLEAN_UP, path, kind="warning")
                elif place and look(path) is None:
                    untold[place] = None
            except Unreadable as exc:
                self.unreadable(exc)
            except Skip:
                pass
        for place in untold:
            self.not_told(place)
        return list(found.values())

    def row13(self):
        for trees in self.repositories():
            for tree in trees[1:]:
                path = tree["worktree"]
                try:
                    if tree.get("branch") == "refs/heads/" + self.target():
                        continue
                except Skip:
                    pass
                try:
                    kind = "link, not read" if link_in(path) else "gone" if look(path) is None else self.tree_class(tree)
                except Unreadable as exc:
                    self.unreadable(exc)
                    kind = "unreadable"
                except Skip:
                    kind = "unreadable"
                step = {"merged and clean": "`git worktree remove %s`" % shlex.quote(path),
                        "gone": "`git -C %s worktree prune --dry-run`" % shlex.quote(trees[0]["worktree"])}.get(kind)
                self.report("a worktree left behind", "%s: %s%s" % (path, kind, ", locked" if "locked" in tree else ""),
                            "%s; %s" % (CLEAN_UP, step) if step else "no removal: it is only listed; " + CLEAN_UP, path,
                            kind="broken" if kind == "merged and clean" else "warning")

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
                            % (NAME, count, log.total), lead_handover.STOP_AND_TELL, NAME, of=(name,))

    def row16(self):
        folders = {}        # in order
        for place, pair in self.scratch():
            if pair is None:
                self.not_told(place)
            elif pair[0]:
                folders[pair[0]] = None
        try:
            units = self.units()
        except Skip:
            units = []
        closed = bool(units) and all(u.closed for u in units)
        for path in folders:
            try:
                if link_in(path):
                    self.report("a scratch folder left behind", "%s: link, not read" % path,
                                "look where the link leads; " + CLEAN_UP, path, kind="warning")
                    continue
                if look(path) is None:
                    continue
            except Unreadable as exc:
                self.unreadable(exc)
                continue
            self.report("a scratch folder left behind", "%s: it is there" % path,
                        "every unit is closed: %s, then the folder can go" % CLEAN_UP if closed
                        else "it stays until every unit is merged or done", path, kind="broken" if closed else "warning")

    # the run

    def judge(self, row):
        self.row = row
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
            if link_in(self.focus):
                self.unreadable("the path of the focus folder goes through a link: give the real path")
            else:
                self.names = self.once("the folder", lambda: list_folder(self.focus))
        except Unreadable as exc:
            self.unreadable(exc)
        except Skip:
            pass
        if self.unread:
            self.unjudged = set(range(1, ROWS + 1))
            return
        for row in range(1, ROWS + 1):
            self.judge(row)

    def lines(self):
        rows = [pair for row in sorted(self.found) for pair in self.found[row]]
        counts = {kind: sum(1 for k, _ in rows if k == kind) for kind in ("broken", "noted", "warning")}
        out = [line for _, line in rows] + ["unreadable: " + text for text in self.unread]
        out.append("rows checked: %d of %d; broken %d, noted %d, warning %d, unreadable %d"
                   % (ROWS - len(self.unjudged), ROWS, counts["broken"], counts["noted"], counts["warning"],
                      len(self.unread)))
        return (2 if self.unread else 1 if counts["broken"] else 0), out

    def grouped(self, out):
        """`out` with the lines on older markers that have one form as one line, at the place of
        the first, and the sum of these markers."""
        def size(name):         # no `int`: it raises on a long number
            number = name[len("HANDED-BACK."):].lstrip("0")
            return len(number), number
        markers = sorted(filter(MARKER_FILE.fullmatch, self.names), key=size)
        top = [name for name in markers if size(name) == size(markers[-1])]
        latest = "HANDED-BACK" if "HANDED-BACK" in markers else top[0] if len(top) == 1 else None
        groups, last, still = [], {}, set()     # groups: (line, form, {agent or pid: its numbers})
        for line in out:
            form, name, who = self.forms.get(line, (line, "", ""))
            old, number = name.startswith("HANDED-BACK.") and name != latest, name[len("HANDED-BACK."):]
            if old and not line.startswith("noted"):
                still.add(name)
            ids = last.get(form) if old else None
            if ids is None:
                ids = {}
                groups.append((line, form, ids))
                if old:
                    last[form] = ids
            ids.setdefault(who, []).append(number)
        out = []
        for line, form, ids in groups:
            if sum(map(len, ids.values())) > 1:
                text = form.replace(NAME, "HANDED-BACK.<n>").replace(WHO, "<id>")
                items = "; ".join((who and who + ": ") + " ".join(ns) for who, ns in ids.items())
                line = "grouped %s | %s<n>: %s" % (text, "<id>: " if WHO in form else "", items)
            out.append(line)
        older = {name for name in markers if name != latest}
        if older:
            out.insert(-1, "older markers: %d, %d with an open line; --old-markers prints each line on its own"
                       % (len(older), len(older & still)))
        return out


def clock():
    return datetime.now()


def log_facts(text):
    """(line count, sha256) that the facts of next.md give for log.md, None if they do not give one of each. The facts
    are the section `Facts`, to the next heading of its level, or the list below `Written against:`; else there are
    none."""
    lines = text.replace("`", "").splitlines()
    start = next((k for k, line in enumerate(lines) if FACTS.match(line)), None)
    if start is None:
        return None
    facts, level = [lines[start]], len(re.match(" *(#*)", lines[start]).group(1))
    for line in lines[start + 1:]:
        end = re.match(r" {0,3}#{1,%d}(?:\s|$)" % (level or 6), line)
        if not end and not level:
            end = line.strip() and not line.startswith(("- ", "* ", " ", "\t", "log.md"))
        if end:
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
    parser.add_argument("--old-markers", action="store_true")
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
    code, out = doctor.lines()
    written = [put(sys.stdout, one_line(line)) for line in (out if args.old_markers else doctor.grouped(out))]
    return code if all(written) else 2


if __name__ == "__main__":
    # put() has flushed every line; a second flush at shutdown could change the exit code
    os._exit(main())
