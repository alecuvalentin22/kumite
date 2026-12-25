#!/usr/bin/env python3
"""Cost table and headroom check for a focus folder (standard library only).

Table mode:    cost_table.py <files or folders> | --focus <folder>
Short mode:    cost_table.py --short (<files or folders> | --focus <folder>)
Headroom mode: cost_table.py --headroom --focus <folder> --unit <U> --kind <K> [--runs N]

A cost record is one line:
  unit=<u> kind=<k> role=<r> model=<m> tokens=<fig> usd=<fig> run=<id> [asked=<model>] [ack=<n>]
<fig> is a number, numbers joined by "+", "unknown", or "pending:<estimate>".
asked is the model name passed to the harness at launch; a pending record needs it. ack is
the number of the log entry in which the lead dealt with the row; it needs asked.

A finished record with asked is marked UNKNOWN when model=unknown, and MISMATCH when a model
in model= does not fit the asked one. Table mode lists each marked record after the total
line. Headroom mode refuses the start (exit 1, one stderr line per record) while a marked
record of the same kind has no ack. --focus reads <folder>/cost only. In headroom mode a
folder without charter.md (the standalone quick lane) has no caps; it needs a cost/ directory
and no units.md, anything else is a usage error.

With no record at all (no cost/ folder, or none in it) a figure is "unknown (no records)", never 0.
--short then prints nothing on stdout and the reason on stderr; the exit code is still 0.

Exit codes: 0 ok or unknown, 1 a bad record or a marked record with no ack, 2 a usage error,
3 headroom short.
Nothing is printed to stdout unless the exit code is 0 or 3.
"""
import argparse
import os
import re
import stat
import sys
import decimal
from decimal import Decimal
from pathlib import Path

KINDS = ("implement", "fix", "review", "spar", "arbiter", "confirm", "other")
FIELDS = ("unit", "kind", "role", "model", "tokens", "usd", "run")
OPTIONAL = ("asked", "ack")

NO_RECORDS = "unknown (no records)"

WHOLE = re.compile(r"[0-9]+")
MONEY = re.compile(r"[0-9]+(\.[0-9]+)?")

LABELS = (
    ("Token cap per unit", "unit_tokens", True),
    ("Dollar cap per unit", "unit_usd", False),
    ("Total token cap", "total_tokens", True),
    ("Total dollar cap", "total_usd", False),
    ("Expected run tokens", "expect_tokens", True),
    ("Expected run dollars", "expect_usd", False),
)
OVERRIDE = re.compile(r"^\s*[-*]?\s*Token cap for (\S+?)\s*:\s*(.*?)\s*$")


class Usage(Exception):
    """A usage error: exit 2."""


class BadRecord(Exception):
    """A bad cost record: exit 1."""


class Unacknowledged(Exception):
    """Marked records with no ack: exit 1. lines has one text per record."""

    def __init__(self, lines):
        super().__init__("\n".join(lines))
        self.lines = lines


class Fig:
    """One figure of a record. state is "known", "unknown" or "pending"."""

    def __init__(self, state, parts=(), estimate=None):
        self.state = state
        self.parts = tuple(parts)          # known: one number per model, or one for the run
        self.estimate = estimate           # pending: a number or None (unknown)

    def total(self):
        return sum(self.parts, start=Decimal(0)) if self.parts else Decimal(0)


class Record:
    def __init__(self, where, units, kind, role, model, models, tokens, usd, run,
                 asked=None, ack=None):
        self.where = where
        self.units = units                 # [] for "-"
        self.kind = kind
        self.role = role
        self.model = model
        self.models = models               # [] when the model is unknown
        self.tokens = tokens
        self.usd = usd
        self.run = run
        self.asked = asked                 # None when the record has no such key
        self.ack = ack

    def fig(self, which):
        return self.tokens if which == "tokens" else self.usd

    def mark(self):
        """None, "UNKNOWN" or "MISMATCH": does the model that ran fit the asked one?"""
        if self.asked is None or "pending" in (self.tokens.state, self.usd.state):
            return None
        if not self.models:
            return "UNKNOWN"
        return None if all(fits(self.asked, m) for m in self.models) else "MISMATCH"


def fits(asked, model):
    """True when the model is the asked one, its dated id, or a model of the asked short alias."""
    name = re.sub(r"\[[^\[\]]*\]\Z", "", asked)
    if not name:
        return False
    if model == name or re.fullmatch(re.escape(name) + r"-[0-9]{8}", model):
        return True
    alias = "claude-" + name
    return bool(re.fullmatch(r"[A-Za-z]+", name)) and (model == alias or model.startswith(alias + "-"))


def parse_number(text, whole):
    if whole:
        if not WHOLE.fullmatch(text):
            raise ValueError("not a whole number: %r" % text)
    elif not MONEY.fullmatch(text):
        raise ValueError("not a number: %r" % text)
    return Decimal(text)


def parse_fig(text, whole, models):
    if text == "unknown":
        return Fig("unknown")
    if text.startswith("pending:"):
        rest = text[len("pending:"):]
        if rest == "unknown":
            return Fig("pending", (), None)
        return Fig("pending", (), parse_number(rest, whole))
    parts = [parse_number(p, whole) for p in text.split("+")]
    if len(parts) > 1 and len(parts) != len(models):
        raise ValueError("%d parts do not match %d models" % (len(parts), len(models)))
    return Fig("known", parts)


def parse_line(where, line):
    seen = {}
    for item in line.split():
        if "=" not in item:
            raise BadRecord("%s: not key=value: %r" % (where, item))
        key, value = item.split("=", 1)
        if key not in FIELDS + OPTIONAL:
            raise BadRecord("%s: extra field %r" % (where, key))
        if key in seen:
            raise BadRecord("%s: repeated field %r" % (where, key))
        if value == "":
            raise BadRecord("%s: empty value for %r" % (where, key))
        seen[key] = value
    for key in FIELDS:
        if key not in seen:
            raise BadRecord("%s: missing field %r" % (where, key))
    if seen["kind"] not in KINDS:
        raise BadRecord("%s: bad kind %r" % (where, seen["kind"]))
    units = [] if seen["unit"] == "-" else seen["unit"].split("+")
    if "" in units or "-" in units:
        raise BadRecord("%s: bad unit %r" % (where, seen["unit"]))
    if seen["model"] == "unknown":
        models = []
    else:
        models = seen["model"].split("+")
        if "" in models:
            raise BadRecord("%s: bad model %r" % (where, seen["model"]))
    try:
        tokens = parse_fig(seen["tokens"], True, models)
        usd = parse_fig(seen["usd"], False, models)
    except ValueError as err:
        raise BadRecord("%s: %s" % (where, err))
    asked, ack = seen.get("asked"), seen.get("ack")
    if asked is None and "pending" in (tokens.state, usd.state):
        raise BadRecord("%s: missing field 'asked' (a pending record needs it)" % where)
    if asked is None and ack is not None:
        raise BadRecord("%s: missing field 'asked' (ack needs it)" % where)
    if ack is not None and (not WHOLE.fullmatch(ack) or not ack.strip("0")):
        raise BadRecord("%s: ack is not a whole number above 0: %r" % (where, ack))
    return Record(where, units, seen["kind"], seen["role"], seen["model"], models,
                  tokens, usd, seen["run"], asked, ack)


def at_once(path, flags):
    """An opener that does not wait for a writer (a FIFO) or take a terminal."""
    return os.open(path, flags | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOCTTY", 0))


def read_text(path):
    """The text of a regular file; the check is made on the thing opened, not on the path."""
    try:
        with open(path, "rb", opener=at_once) as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise Usage("cannot read %s: not a regular file" % path)
            return handle.read().decode("utf-8")
    except (OSError, ValueError) as err:       # ValueError: not UTF-8, or a bad path
        raise Usage("cannot read %s: %s" % (path, err))


def read_records(files):
    records, ids = [], {}
    for path in files:
        text = read_text(path)
        for number, line in enumerate(text.splitlines(), 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            where = "%s:%d" % (path, number)
            rec = parse_line(where, line)
            if rec.run in ids:
                raise BadRecord("%s: run id %r already used at %s" % (where, rec.run, ids[rec.run]))
            ids[rec.run] = where
            records.append(rec)
    return records


def absent(path):
    """True only when nothing has this name; any other error is a usage error, never "absent"."""
    try:
        os.lstat(path)
    except FileNotFoundError:
        return True
    except OSError as err:
        raise Usage("cannot read %s: %s" % (path, err))
    return False


def cost_files_in(folder):
    """Every *.cost name under the folder (links to folders are not followed). A name that
    cannot be listed or checked is a usage error; os.walk would leave it out in silence."""
    found, todo = [], [Path(folder)]
    while todo:
        base = todo.pop()
        try:
            for name in os.listdir(base):
                path = base / name
                if name.endswith(".cost"):
                    found.append(path)
                elif stat.S_ISDIR(os.lstat(path).st_mode):
                    todo.append(path)
        except (OSError, ValueError) as err:
            raise Usage("cannot list %s: %s" % (base, err))
    return sorted(found)


def cost_files(folder):
    """The cost files of a focus or lane folder: those under its cost/, none when nothing has that name."""
    cost = Path(folder) / "cost"
    if absent(cost):
        return []
    if not stat.S_ISDIR(mode_of(cost)):
        raise Usage("cannot read %s: not a folder" % cost)
    return cost_files_in(cost)


def mode_of(path):
    """The mode of what the path names, links followed; any error is a usage error."""
    try:
        return os.stat(path).st_mode
    except (OSError, ValueError) as err:
        raise Usage("cannot read %s: %s" % (path, err))


def check_focus(focus):
    if not stat.S_ISDIR(mode_of(focus)):
        raise Usage("the focus is not a folder: %s" % focus)


def collect_files(paths, focus):
    files = []
    for item in paths:
        p = Path(item)
        mode = mode_of(p)
        if stat.S_ISDIR(mode):
            files.extend(cost_files_in(p))
        elif stat.S_ISREG(mode):
            files.append(p)
        else:
            raise Usage("not a file or folder: %s" % item)
    if focus is not None:
        check_focus(focus)
        files.extend(cost_files(focus))
    return files


def fmt(value):
    return format(value, "f")


# ---------------------------------------------------------------- table mode

def table(records):
    rows = {}                              # (role, model) -> {"tokens": [sum|None, missing], "usd": [...]}

    def cell(role, model, which):
        row = rows.setdefault((role, model), {"tokens": [None, 0], "usd": [None, 0]})
        return row[which]

    for rec in records:
        for which in ("tokens", "usd"):
            fig = rec.fig(which)
            if fig.state == "known":
                if len(fig.parts) > 1:
                    targets = list(zip(rec.models, fig.parts))
                else:
                    targets = [(rec.model, fig.parts[0])]
                for model, number in targets:
                    c = cell(rec.role, model, which)
                    c[0] = number if c[0] is None else c[0] + number
            else:
                cell(rec.role, rec.model, which)[1] += 1

    def show(c):
        if c[0] is not None:
            return fmt(c[0])
        return "unknown" if c[1] else "0"

    out = ["| role | model | tokens | runs without tokens | usd | runs without usd |",
           "|---|---|---|---|---|---|"]
    for (role, model) in sorted(rows):
        t, u = rows[(role, model)]["tokens"], rows[(role, model)]["usd"]
        out.append("| %s | %s | %s | %d | %s | %d |" % (role, model, show(t), t[1], show(u), u[1]))
    out.append(total_line(records))
    out.extend("%s: run=%s unit=%s kind=%s asked=%s model=%s ack=%s"
               % (r.mark(), r.run, "+".join(r.units) or "-", r.kind, r.asked, r.model, r.ack or "none")
               for r in records if r.mark())
    return out


def total_line(records):
    parts = []
    for which in ("tokens", "usd"):
        known = [r.fig(which).total() for r in records if r.fig(which).state == "known"]
        lacking = ["%s (%s)" % (r.run, r.fig(which).state)
                   for r in records if r.fig(which).state != "known"]
        if known:
            value = fmt(sum(known, start=Decimal(0)))
        else:
            value = "unknown" if records else NO_RECORDS
        parts.append("%s=%s; no %s figure: %s" % (which, value, which, ", ".join(lacking) or "none"))
    return "Total: " + "; ".join(parts)


SHORT_TOKENS_MAX = 15       # characters of a value; longer prints the marker below
SHORT_TOKENS_OVER = ">" + "9" * 15
SHORT_USD_OVER = ">999999999999.99"
SHORT_COUNT_MAX = 999


def short_count(n):
    return "%d" % n if n <= SHORT_COUNT_MAX else "%d+" % SHORT_COUNT_MAX


def short_line(records):
    """One bounded line (under 120 characters) for a hand-over note: per metric the total,
    then the runs with no figure as counts, never as names. Dollars have two decimals
    (rounded half up); a value over 15 characters prints an overflow marker."""
    parts = []
    for which in ("tokens", "usd"):
        known = [r.fig(which).total() for r in records if r.fig(which).state == "known"]
        unknown = sum(1 for r in records if r.fig(which).state == "unknown")
        pending = sum(1 for r in records if r.fig(which).state == "pending")
        if known:
            total = sum(known, start=Decimal(0))
            if which == "usd":
                value = fmt(total.quantize(Decimal("0.01"), rounding=decimal.ROUND_HALF_UP))
            else:
                value = fmt(total)
        else:
            value = "unknown"
        if len(value) > SHORT_TOKENS_MAX:
            value = SHORT_USD_OVER if which == "usd" else SHORT_TOKENS_OVER
        parts.append("%s=%s; unknown %s, pending %s" % (which, value, short_count(unknown), short_count(pending)))
    return "; ".join(parts)


# ------------------------------------------------------------ headroom mode

def read_limits(focus):
    """The caps of the charter; none for a folder without one that has cost/ and no units.md."""
    charter, cost = focus / "charter.md", focus / "cost"
    if not absent(charter):
        return read_charter(charter)
    if absent(cost) or not stat.S_ISDIR(mode_of(cost)) or not absent(focus / "units.md"):
        raise Usage("without charter.md, --focus requires a cost/ directory and no units.md: %s" % focus)
    return {key: None for _, key, _ in LABELS}, {}


def check_marks(records, kind):
    lines = ["%s: run %s: %s: asked=%s model=%s; ack=<log entry> is needed"
             % (r.where, r.run, r.mark(), r.asked, r.model)
             for r in records if r.kind == kind and r.mark() and r.ack is None]
    if lines:
        raise Unacknowledged(lines)


def read_charter(path):
    text = read_text(path)
    values = {key: None for _, key, _ in LABELS}
    overrides = {}

    def value_of(label, raw, whole):
        raw = raw.strip()
        if raw.lower() == "none" or re.fullmatch(r"<[^<>]+>", raw):
            return None
        try:
            number = parse_number(raw, whole)
        except ValueError:
            raise Usage("charter %s: %r is neither none nor a number (%s)" % (path, raw, label))
        if number <= 0:
            raise Usage("charter %s: %s must be above zero" % (path, label))
        return number

    for line in text.splitlines():
        for label, key, whole in LABELS:
            m = re.match(r"^\s*[-*]?\s*%s\s*:\s*(.*?)\s*$" % re.escape(label), line)
            if m:
                values[key] = value_of(label, m.group(1), whole)
        m = OVERRIDE.match(line)
        if m:
            number = value_of("Token cap for " + m.group(1), m.group(2), True)
            if number is not None:
                overrides[m.group(1)] = number
    return values, overrides


def held(records, which, select):
    """Known figures, plus pending estimates, plus the runs with no number."""
    amount, lacking = Decimal(0), []
    for rec in records:
        if not select(rec):
            continue
        fig = rec.fig(which)
        if fig.state == "known":
            amount += fig.total()
        elif fig.state == "pending" and fig.estimate is not None:
            amount += fig.estimate
        else:
            lacking.append(rec.run)
    return amount, lacking


def expected_per_run(records, which, kind, default):
    best = None
    for rec in records:
        fig = rec.fig(which)
        if rec.kind == kind and fig.state == "known":
            if best is None or fig.total() > best:
                best = fig.total()
    return best if best is not None else default


def verdict(cap, amount, lacking, expect):
    if expect is not None and amount + expect > cap:
        return "short"
    if expect is None and amount >= cap:
        return "short"
    if expect is not None and not lacking:
        return "ok"
    return "unknown"


def headroom(records, charter, overrides, units, kind, runs):
    exp_t = expected_per_run(records, "tokens", kind, charter["expect_tokens"])
    exp_u = expected_per_run(records, "usd", kind, charter["expect_usd"])
    total_t = None if exp_t is None else exp_t * runs
    total_u = None if exp_u is None else exp_u * runs
    checks = []                            # (name, which, cap, amount, lacking, expect)
    for unit in units:
        sel = lambda r, unit=unit: unit in r.units
        cap_t = overrides.get(unit, charter["unit_tokens"])
        if cap_t is not None:
            a, l = held(records, "tokens", sel)
            checks.append(("unit %s tokens" % unit, "tokens", cap_t, a, l, total_t))
        if charter["unit_usd"] is not None:
            a, l = held(records, "usd", sel)
            checks.append(("unit %s usd" % unit, "usd", charter["unit_usd"], a, l, total_u))
    if charter["total_tokens"] is not None:
        a, l = held(records, "tokens", lambda r: True)
        checks.append(("total tokens", "tokens", charter["total_tokens"], a, l, total_t))
    if charter["total_usd"] is not None:
        a, l = held(records, "usd", lambda r: True)
        checks.append(("total usd", "usd", charter["total_usd"], a, l, total_u))

    shown = lambda v: "unknown" if v is None else fmt(v)
    tail = "expect per run: tokens=%s usd=%s" % (shown(exp_t), shown(exp_u))
    if not checks:
        return "ok", "headroom ok: no cap; " + tail
    worst, notes = "ok", []
    for name, which, cap, amount, lacking, expect in checks:
        v = verdict(cap, amount, lacking, expect)
        if v == "short" or (v == "unknown" and worst == "ok"):
            worst = v
        notes.append("%s %s: held %s + expected %s, cap %s, %d run(s) not counted%s"
                     % (name, v, fmt(amount) if records else NO_RECORDS, shown(expect), fmt(cap), len(lacking),
                        " (" + ", ".join(lacking) + ")" if lacking else ""))
    return worst, "headroom %s: %s; %s" % (worst, "; ".join(notes), tail)


def parse_units(text):
    if text == "-":
        return []
    names = text.split("+")
    if "" in names or "-" in names or any(c.isspace() for c in text):
        raise Usage("bad --unit value: %r" % text)
    return names


# ---------------------------------------------------------------------- main

class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        if sys.version_info >= (3, 14):      # from here on argparse colours its text in a terminal
            kwargs["color"] = False
        super().__init__(**kwargs)

    def error(self, message):
        raise Usage(message)


def run(argv):
    ap = Parser(prog="cost_table.py", description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--focus")
    ap.add_argument("--headroom", action="store_true")
    ap.add_argument("--unit")
    ap.add_argument("--kind")
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--short", action="store_true")
    args = ap.parse_args(argv)

    if not args.headroom:
        if args.unit or args.kind or args.runs != 1:
            raise Usage("--unit, --kind and --runs belong to --headroom")
        if not args.paths and args.focus is None:
            raise Usage("give files or folders, or --focus <folder>")
        records = read_records(collect_files(args.paths, args.focus))
        if args.short and not records:
            complain("no cost record in %s, so no cost line" % ", ".join(
                args.paths + ([] if args.focus is None else [str(Path(args.focus) / "cost")])))
            return 0, []
        return 0, ([short_line(records)] if args.short else table(records))

    if args.short:
        raise Usage("--short belongs to table mode")
    if args.paths:
        raise Usage("--headroom takes no file list")
    if args.focus is None or args.unit is None or args.kind is None:
        raise Usage("--headroom needs --focus, --unit and --kind")
    if args.kind not in KINDS:
        raise Usage("bad --kind %r" % args.kind)
    if args.runs < 1:
        raise Usage("--runs must be 1 or more")
    units = parse_units(args.unit)
    focus = Path(args.focus)
    check_focus(focus)
    charter, overrides = read_limits(focus)
    records = read_records(cost_files(focus))
    check_marks(records, args.kind)
    state, line = headroom(records, charter, overrides, units, args.kind, args.runs)
    return (3 if state == "short" else 0), [line]


def plain(text):
    """The text on one line, in ASCII (as in run_usage.py): a path may hold a line break."""
    return "".join(c if " " <= c <= "~" else ascii(c)[1:-1] for c in text)


def complain(text):
    print(plain("cost_table: %s" % text), file=sys.stderr)


def main(argv=None):
    try:
        with decimal.localcontext() as ctx:
            ctx.prec = decimal.MAX_PREC    # sums and caps are exact: no rounding at 28 digits
            code, lines = run(sys.argv[1:] if argv is None else argv)
    except Usage as err:
        complain(err)
        return 2
    except BadRecord as err:
        complain(err)
        return 1
    except Unacknowledged as err:
        for line in err.lines:
            complain(line)
        return 1
    except OSError as err:
        complain("cannot read: %s" % err)
        return 2
    if lines:
        print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
