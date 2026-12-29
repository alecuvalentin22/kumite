#!/usr/bin/env python3
"""Portfolio check for `oversee` (standard library only, read-only, no network).

  oversee_check.py --portfolio <file> [--start <feature> --offered-at <value>]
                   [--load <n>] [--agora down]

Without --start it checks the portfolio:
  V1  each row: shape, the focus folder exists, the scope starts with `component:`, the
      state is one of the seven, the budget and report cells are filled or `none`.
      A row whose charter has no `Agora:` line skips the scope, hand-over, lead,
      session, budget and report checks.
  V2  each row's cap equals "Most units running at once" in its charter.
  V3  the count: the sum stays at or under `units:`, and `starting` plus `running`
      rows number at most `leads:`.
With --start it also checks that the named row (state `offered` or `paused`) may start
now: the prospective count, the load, Agora being reachable, and a hand-over that is not
`none` if the charter has an `Agora:` line. The tool never writes the portfolio; on
exit 0 it prints the state cell the main session writes.

Once the rows are read it also prints, on stdout, one line `wait of <feature>: ...` for each
wait in next.md that has no deadline or is late, for a next.md with no `Running agents` part, or
for one that cannot be read, as waits.py finds them: for each row that is not `done` or `dead`,
and for focus/main/ beside the portfolio, if it is there; a folder that two rows name is shown
once. These lines change no exit code and refuse nothing.

A bad row or table of a units.md is named with the full path and the line as an editor counts it;
all of them, of every feature, are printed in one run. The first line on stderr decides between 1
and 2. Behind a portfolio row with a wrong number of cells they are printed too, if its second
cell is the folder, but the exit is that row's 1.

Exit codes: 0 ok, 1 a bad row or a count over its limit (one line per problem on
stderr), 2 a usage error, a file or folder that cannot be read, a table of units.md with
no state column or more than one, or a row with no state, or a charter with an `Agora:` line that has no
value (also only a comment or the template's text), 3 --start refused (the reason is on
stdout).
"""
import argparse
import datetime
import math
import os
import re
import stat
import sys
from pathlib import Path

_KEEP = sys.dont_write_bytecode
sys.dont_write_bytecode = True      # the tool writes nothing
_TOOLS = str(Path(__file__).resolve(strict=True).parent)
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)
from focus_check import Unreadable, present, read_text  # noqa: E402
from run_usage import put  # noqa: E402
import waits  # noqa: E402
sys.dont_write_bytecode = _KEEP

COLUMNS = ("feature", "focus folder", "scope", "hand-over", "lead", "session",
           "cap", "budget", "reported", "state")
HEADS = ("leads", "units", "load")
ACTIVE_PLAIN = ("running", "review")
ACTIVE_EXACT = ("planned (dispatching)", "blocked (orphaned)")
BIG = ("starting", "running", "paused", "halted")      # count the larger of cap and active units
STATE_PATTERNS = (
    ("offered", re.compile(r"^offered(?: \(try ([0-9]+)\))?$")),
    ("starting", re.compile(r"^starting \(try ([0-9]+), offered_at (\S(?:.*\S)?)\)$")),
    ("running", re.compile(r"^running$")),
    ("paused", re.compile(r"^paused$")),
    ("halted", re.compile(r"^halted$")),
    ("done", re.compile(r"^done$")),
    ("dead", re.compile(r"^dead$")),
)
CAP_LINE = re.compile(r"^\s*[-*]?\s*Most units running at once:\s*(.*?)\s*$", re.I)
AGORA_LINE = re.compile(r"^\s*[-*]?\s*Agora:\s*\S", re.I)
AGORA_VALUE = re.compile(r"^\s*[-*]?\s*Agora:(.*)$", re.I)
COMMENT = re.compile(r"<!--.*?(?:-->|$)")
HASH_COMMENT = re.compile(r"(?:^|\s)#.*$")
WHOLE = re.compile(r"^[0-9]+")


class Usage(Exception):
    """A usage error or an unreadable file: exit 2."""


class Row:
    def __init__(self, number, cells):
        self.number = number
        self.cells = cells
        self.feature = cells[0] if cells else ""
        self.name = self.feature or "line %d" % number
        self.state = None            # (name, try or None, offered_at or None)
        self.cap = None
        self.charter_cap = None
        self.agora = True
        self.active = 0


def cell_text(raw):
    text = raw.strip()
    if len(text) >= 2 and text[0] == "`" and text[-1] == "`":
        text = text[1:-1].strip()
    return text


def whole(digits):
    """The number, or None if this Python does not convert so many digits."""
    try:
        return int(digits)
    except ValueError:
        return None


def numbered(text):
    """(line number as an editor counts, line) of each line that str.splitlines cuts."""
    number = 1
    for line, full in zip(text.splitlines(), text.splitlines(True)):
        yield number, line
        number += full[len(line):] in ("\n", "\r\n", "\r")       # a form feed and the like end no editor's line


def read(path, what):
    try:
        return read_text(path)                 # of a regular file; a FIFO does not make it wait
    except Unreadable as err:
        raise Usage(str(err).replace("cannot read", "cannot read " + what, 1))


def split_row(line):
    # A backslash before a pipe keeps the pipe inside the cell (GFM), as in a `check` command.
    s = line.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") and not s.endswith("\\|") else s
    return [cell_text(p.replace("\\|", "|")) for p in re.split(r"(?<!\\)\|", s)]


def parse_portfolio(text):
    """Return (heads, rows, problems)."""
    heads, rows, problems = {}, [], []
    header_seen = False
    for number, line in numbered(text):
        s = line.strip()
        if s.startswith("|"):
            cells = split_row(s)
            if not header_seen:
                header_seen = True
                if tuple(c.lower() for c in cells) != COLUMNS:
                    problems.append("table header must be: " + " | ".join(COLUMNS))
                continue
            if cells and all(set(c) <= set("-: ") for c in cells):
                continue
            rows.append(Row(number, cells))
            continue
        m = re.match(r"^(leads|units|load):\s*(\S*)\s*$", s)
        if m and m.group(1) not in heads:
            heads[m.group(1)] = m.group(2)
    for key in HEADS:
        value = heads.get(key, "")
        pattern = r"^[0-9]+(\.[0-9]+)?$" if key == "load" else r"^[0-9]+$"
        if not re.match(pattern, value):
            problems.append("head line `%s:` is missing or is not a number" % key)
        elif key != "load" and whole(value) is None:
            problems.append("head line `%s:` has too many digits" % key)
    if not header_seen:
        problems.append("no table")
    return heads, rows, problems


def parse_state(cell):
    for name, pattern in STATE_PATTERNS:
        m = pattern.match(cell)
        if m:
            tries = int(m.group(1)) if m.groups() and m.group(1) else None
            offered_at = m.group(2) if name == "starting" else None
            return name, tries, offered_at
    return None


def no_value(value):
    """True for nothing, only a comment, or only the template's `<...>` text (an address in `<...>` is a value)."""
    value = HASH_COMMENT.sub("", COMMENT.sub(" ", value)).strip()
    return not value or (value[0] == "<" and value[-1] == ">" and "://" not in value)


def charter_facts(text, path, stops):
    cap, agora = None, False
    for number, line in numbered(text):
        m = CAP_LINE.match(line)
        if m and cap is None:
            n = WHOLE.match(m.group(1))
            cap = whole(n.group(0)) if n else 1       # no number named: one unit at a time
            if cap is None:
                stops.append((1, "charter %s: the cap at line %d has too many digits" % (path, number)))
        m = AGORA_VALUE.match(line)
        if m and no_value(m.group(1)):
            stops.append((2, "cannot judge charter %s: line %d is an `Agora:` line with no value; fill it, or remove it"
                          " to run without Agora" % (path, number)))
        if AGORA_LINE.match(line):
            agora = True
    return (1 if cap is None else cap), agora


def count_active(text, path, bad):
    """Active units of a units.md: running, review, planned (dispatching), blocked (orphaned).
    `bad` gets a line for each table and row that cannot be judged."""
    names, active = None, 0
    for number, line in numbered(text):
        s = line.strip()
        if not s.startswith("|"):
            names = None                       # the next table has its own header
            continue
        cells = split_row(s)
        if names is None:
            names = [c.lower() for c in cells]
            if names.count("state") != 1:
                bad.append("%s has a table with %s state column (line %d)"
                           % (path, "more than one" if "state" in names else "no", number))
            continue
        if names.count("state") != 1:
            continue                           # named at its header
        if all(set(c) <= set("-: ") for c in cells):
            continue
        state = " ".join(cells[names.index("state")].lower().split()) if len(cells) >= len(names) else ""
        if not state:
            bad.append("the row at line %d of %s is too short or has no state" % (number, path))
        if state in ACTIVE_EXACT or state in ACTIVE_PLAIN or any(state.startswith(p + " ") for p in ACTIVE_PLAIN):
            active += 1
    return active


def active_units(folder, bad):
    """count_active of the folder's units.md, 0 without one; what cannot be read or judged goes to `bad`."""
    units = folder / "units.md"
    try:
        os.lstat(units)
        return count_active(read(units, "units file"), units, bad)
    except FileNotFoundError:                  # only this is a zero; a link to nothing is there
        pass
    except OSError as err:
        bad.append("cannot read units file %s: %s" % (units, err.__class__.__name__))
    except Usage as err:
        bad.append(str(err))
    return 0


def weight(row):
    state = row.state[0]
    if state in BIG:
        return max(row.cap or 0, row.active)
    return row.active


def check_row(row, base, problems, stops):
    """V1 and V2 for one row; fills cap, charter_cap, agora and active.
    `stops` gets (exit code, line) for what no other row can outweigh: the first one is the exit."""
    where = "row %s" % row.name

    def bad(msg):
        problems.append("%s: %s" % (where, msg))

    if len(row.cells) != len(COLUMNS):
        bad("has %d cells, expected %d" % (len(row.cells), len(COLUMNS)))
        folder = base / row.cells[1] if len(row.cells) > 1 and row.cells[1] else None
        try:
            if folder and stat.S_ISDIR(os.stat(folder).st_mode):
                active_units(folder, problems)     # its bad rows are named all the same
        except (OSError, ValueError):
            pass                                   # the cell may be another one: no more to say
        return False
    cells = dict(zip(COLUMNS, row.cells))
    if not cells["feature"]:
        bad("feature is empty")
    if not re.fullmatch(r"[0-9]+", cells["cap"]):
        bad("cap is not a whole number")
    else:
        row.cap = whole(cells["cap"])
        if row.cap is None:
            stops.append((1, "%s: cap has too many digits" % where))
    try:
        row.state = parse_state(cells["state"])
        if row.state is None:
            bad("state `%s` is not one of the seven" % cells["state"])
    except ValueError:
        stops.append((1, "%s: the try number has too many digits" % where))
    if row.state and row.state[0] == "starting" and not row.state[2]:
        bad("starting cell has no offered_at")
    folder = cells["focus folder"]
    if not folder:
        bad("focus folder is empty")
        return False
    path = (base / folder)
    try:
        there = stat.S_ISDIR(os.stat(path).st_mode)
    except (FileNotFoundError, NotADirectoryError, ValueError):      # ValueError: a name that no path can have
        there = False
    except OSError as err:
        stops.append((2, "cannot read focus folder %s: %s" % (path, err.__class__.__name__)))
        return False
    if not there:
        bad("focus folder %s does not exist" % folder)
        return False
    before, lines = len(stops), []
    try:
        row.charter_cap, row.agora = charter_facts(read(path / "charter.md", "charter"), path / "charter.md", stops)
    except Usage as err:                       # the units file is still looked at: one run names all
        stops.append((2, str(err)))
    row.active = active_units(path, lines)
    stops.extend((2, line) for line in lines)
    if len(stops) > before:
        return False
    if row.cap is not None and row.cap != row.charter_cap:
        bad("cap %d differs from the charter's %d" % (row.cap, row.charter_cap))
    if row.agora:
        if not cells["scope"].startswith("component:") or "/" not in cells["scope"][len("component:"):]:
            bad("scope `%s` does not start with component:<project>/<feature>" % cells["scope"])
        for name in ("hand-over", "lead", "session", "budget", "reported"):
            if not cells[name]:
                bad("%s is empty (write none when there is nothing yet)" % name)
    return True


def wait_lines(portfolio, rows, now):
    """The lines of waits.py for the folder of each row that is not done or dead, and for focus/main/."""
    folders, lines, shown = [], [], set()
    for row in rows:
        if len(row.cells) > 1 and row.cells[1] and row.cells[-1] not in ("done", "dead"):
            folders.append((row.name, portfolio.parent / row.cells[1]))
    own = portfolio.parent / "focus" / "main"
    try:
        if present(own):
            folders.append(("main", own))
    except Unreadable as err:
        lines.append("wait of main: %s" % err)
    for name, folder in folders:
        try:
            real = os.path.realpath(folder)
            if real in shown:                  # two rows, or a row and focus/main/
                continue
            shown.add(real)
            found = [line for _, line in waits.look(folder, now)[1]]
        except (Unreadable, OSError, ValueError) as err:       # ValueError: a name that no path can have
            found = [str(err)]
        lines.extend("wait of %s: %s" % (name, line) for line in found)
    return lines


def evaluate(portfolio, load_now, agora_down, start, offered_at, seen_rows):
    """(exit code, problems, answer); fills seen_rows with the portfolio's path and its rows once they are read."""
    try:
        portfolio = Path(portfolio).resolve(strict=True)       # the rows and the folders are of this one file
    except (OSError, RuntimeError) as err:     # RuntimeError: a link loop in an old Python
        raise Usage("cannot read portfolio %s: %s" % (portfolio, err.__class__.__name__))
    heads, rows, problems = parse_portfolio(read(portfolio, "portfolio"))
    seen_rows.extend((portfolio, rows))
    seen, stops = set(), []
    for row in rows:
        if row.feature in seen:
            problems.append("row %s: feature appears twice" % row.name)
        seen.add(row.feature)
        check_row(row, portfolio.parent, problems, stops)
    if stops:
        return stops[0][0], [line for _, line in stops] + problems, []
    if problems:
        return 1, problems, []
    leads, units, load = int(heads["leads"]), int(heads["units"]), float(heads["load"])
    total = sum(weight(r) for r in rows)
    live = sum(1 for r in rows if r.state[0] in ("starting", "running"))
    if total > units:
        problems.append("count: %d units are held or active, over units: %d" % (total, units))
    if live > leads:
        problems.append("count: %d starting and running rows, over leads: %d" % (live, leads))
    if problems:
        return 1, problems, []
    if start is None:
        return 0, [], ["ok: %d rows; units %d of %d; leads %d of %d" % (len(rows), total, units, live, leads)]
    row = next((r for r in rows if r.feature == start), None)
    if row is None:
        raise Usage("no row for feature %s" % start)
    state, tries, _ = row.state
    if state not in ("offered", "paused"):
        return 3, [], ["refused: row %s is %s; only an offered or paused row starts" % (start, state)]
    if agora_down:
        return 3, [], ["refused: Agora cannot be reached; start no lead until the main session can read it"]
    if row.agora and row.cells[COLUMNS.index("hand-over")].lower() == "none":
        return 3, [], ["refused: row %s has no hand-over; make the hand-over first" % start]
    if load_now > load:
        return 3, [], ["refused: load %s is above the limit %s; look again when a lead ends or the session resumes"
                       % (format(load_now, "g"), format(load, "g"))]
    others = total - weight(row)
    need = max(row.cap, row.active)
    if others + need > units:
        return 3, [], ["refused: no free slot; %d held by other rows plus %d for this row is over units: %d"
                       % (others, need, units)]
    if live + 1 > leads:
        return 3, [], ["refused: %d leads are starting or running; leads: %d allows no more" % (live, leads)]
    n = (tries or 0) + 1 if state == "offered" else 1
    return 0, [], ["ok: start %s; write state: starting (try %d, offered_at %s)" % (start, n, offered_at)]


class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        if sys.version_info >= (3, 14):      # from here on argparse colours its text in a terminal
            kwargs["color"] = False
        super().__init__(**kwargs)

    def error(self, message):
        raise Usage(message)


def run(argv, seen_rows):
    ap = Parser(prog="oversee_check.py", description=__doc__.splitlines()[0],
                epilog="A change that another program makes during the run is not seen.")
    ap.add_argument("--portfolio", required=True)
    ap.add_argument("--start")
    ap.add_argument("--offered-at", dest="offered_at")
    ap.add_argument("--load", type=float)
    ap.add_argument("--agora", choices=("down",))
    args = ap.parse_args(argv)
    if args.start is not None:
        offered = (args.offered_at or "").strip()
        if not offered or "|" in offered or "\n" in offered:
            raise Usage("--start needs --offered-at with the hand-over's offered_at (no `|`)")
    elif args.offered_at is not None:
        raise Usage("--offered-at belongs to --start")
    else:
        offered = None
    load = args.load
    if load is None:
        try:
            load = os.getloadavg()[0]
        except (OSError, AttributeError):
            raise Usage("cannot read the load average; pass --load <n>")
    if not math.isfinite(load):
        raise Usage("--load must be a finite number")
    return evaluate(args.portfolio, load, args.agora == "down", args.start, offered, seen_rows)


def main(argv=None, now=None):
    seen_rows = []
    try:
        code, errors, lines = run(sys.argv[1:] if argv is None else argv, seen_rows)
    except Usage as err:
        code, errors, lines = 2, [str(err)], []
    for line in errors:
        print("oversee_check: " + line, file=sys.stderr)
    if lines:
        print("\n".join(lines))
    if seen_rows:
        for line in wait_lines(seen_rows[0], seen_rows[1], now or datetime.datetime.now()):
            put(sys.stdout, line)
    return code


if __name__ == "__main__":
    sys.exit(main())
