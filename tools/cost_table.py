#!/usr/bin/env python3
"""Cost table and headroom check for a focus folder (standard library only).

Table mode:    cost_table.py <files or folders> | --focus <folder>
Short mode:    cost_table.py --short (<files or folders> | --focus <folder>)
Headroom mode: cost_table.py --headroom --focus <folder> --unit <U> --kind <K> [--runs N]

A cost record is one line:
  unit=<u> kind=<k> role=<r> model=<m> tokens=<fig> usd=<fig> run=<id>
<fig> is a number, numbers joined by "+", "unknown", or "pending:<estimate>".

Exit codes: 0 ok or unknown, 1 a bad record, 2 a usage error, 3 headroom short.
Nothing is printed to stdout unless the exit code is 0 or 3.
"""
import argparse
import re
import sys
import decimal
from decimal import Decimal
from pathlib import Path

KINDS = ("implement", "fix", "review", "spar", "arbiter", "confirm", "other")
FIELDS = ("unit", "kind", "role", "model", "tokens", "usd", "run")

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


class Fig:
    """One figure of a record. state is "known", "unknown" or "pending"."""

    def __init__(self, state, parts=(), estimate=None):
        self.state = state
        self.parts = tuple(parts)          # known: one number per model, or one for the run
        self.estimate = estimate           # pending: a number or None (unknown)

    def total(self):
        return sum(self.parts, start=Decimal(0)) if self.parts else Decimal(0)


class Record:
    def __init__(self, where, units, kind, role, model, models, tokens, usd, run):
        self.where = where
        self.units = units                 # [] for "-"
        self.kind = kind
        self.role = role
        self.model = model
        self.models = models               # [] when the model is unknown
        self.tokens = tokens
        self.usd = usd
        self.run = run

    def fig(self, which):
        return self.tokens if which == "tokens" else self.usd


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
        if key not in FIELDS:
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
    return Record(where, units, seen["kind"], seen["role"], seen["model"], models,
                  tokens, usd, seen["run"])


def read_records(files):
    records, ids = [], {}
    for path in files:
        try:
            text = Path(path).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as err:
            raise Usage("cannot read %s: %s" % (path, err))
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


def cost_files(folder):
    cost = Path(folder) / "cost"
    return sorted(cost.rglob("*.cost")) if cost.is_dir() else []


def collect_files(paths, focus):
    files = []
    for item in paths:
        p = Path(item)
        if p.is_dir():
            files.extend(sorted(p.rglob("*.cost")))
        elif p.is_file():
            files.append(p)
        else:
            raise Usage("no such file or folder: %s" % item)
    if focus is not None:
        if not Path(focus).is_dir():
            raise Usage("no such focus folder: %s" % focus)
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
            value = "unknown" if records else "0"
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
        elif records:
            value = "unknown"
        else:
            value = "0.00" if which == "usd" else "0"
        if len(value) > SHORT_TOKENS_MAX:
            value = SHORT_USD_OVER if which == "usd" else SHORT_TOKENS_OVER
        parts.append("%s=%s; unknown %s, pending %s" % (which, value, short_count(unknown), short_count(pending)))
    return "; ".join(parts)


# ------------------------------------------------------------ headroom mode

def read_charter(path):
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as err:
        raise Usage("cannot read charter %s: %s" % (path, err))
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
                     % (name, v, fmt(amount), shown(expect), fmt(cap), len(lacking),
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
    if not focus.is_dir():
        raise Usage("no such focus folder: %s" % args.focus)
    charter, overrides = read_charter(focus / "charter.md")
    records = read_records(cost_files(focus))
    state, line = headroom(records, charter, overrides, units, args.kind, args.runs)
    return (3 if state == "short" else 0), [line]


def main(argv=None):
    try:
        with decimal.localcontext() as ctx:
            ctx.prec = decimal.MAX_PREC    # sums and caps are exact: no rounding at 28 digits
            code, lines = run(sys.argv[1:] if argv is None else argv)
    except Usage as err:
        print("cost_table: %s" % err, file=sys.stderr)
        return 2
    except BadRecord as err:
        print("cost_table: %s" % err, file=sys.stderr)
        return 1
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
