#!/usr/bin/env python3
"""The evidence page from raw records: every pair of arm L and arm H, the lost ones too.

--records holds runs.csv (the list of planned pairs), results.csv (the outcome of each pair)
and kept.csv (values of the list that the author wrote down elsewhere). The tool owns the
lines of the page between `<!-- evidence:begin -->` and `<!-- evidence:end -->`; the rest
stays byte for byte. Without --write it changes nothing and says whether page, records and
list agree. With --write it replaces its lines, but only when no rule is broken.

Agreement of the files is all that is shown, not that the records are true.

Exit codes: 0 the page is what the records give (or was written), 1 a line differs or a rule
is broken, 2 a usage error, a file that cannot be read or is not such a file, a page or a
line that cannot be written. 2 wins over 1.
"""
import argparse
import csv
import hashlib
import io
import os
import re
import stat
import sys
import tempfile
from collections import namedtuple
from datetime import datetime
from decimal import MAX_PREC, ROUND_HALF_UP, Decimal, localcontext
from pathlib import Path

_KEEP = sys.dont_write_bytecode
sys.dont_write_bytecode = True      # without --write the tool writes nothing
_TOOLS = str(Path(__file__).resolve().parent)
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)
from kit_version_check import Parser, Usage, put  # noqa: E402
sys.dont_write_bytecode = _KEEP

BEGIN, END = "<!-- evidence:begin -->", "<!-- evidence:end -->"
COLUMNS = {
    "runs.csv": "number,pair,unit,kind,listed,count_before,sha256_before",
    "results.csv": "pair,arm,result,implementer_model,reviewer_models,kit_version,protocol_version,base,head,"
                   "first_check,review_rounds,findings_blocker,findings_important,audit_confirmed_blocker,"
                   "audit_confirmed_important,audit_confirmed_nit,audit_unconfirmed,impl_usd,review_usd,"
                   "wall_minutes,deviation,note",
    "kept.csv": "date,count,sha256",
}
AUDIT = ("audit_confirmed_blocker", "audit_confirmed_important", "audit_confirmed_nit")
COST = ("impl_usd", "review_usd")
ROUNDS = ("review_rounds", "findings_blocker", "findings_important", "wall_minutes")
NUMBERS = ROUNDS + AUDIT + ("audit_unconfirmed",) + COST
NAMES = ("implementer_model", "reviewer_models", "kit_version", "protocol_version")
RESULTS = {
    "L": ("clean", "did not converge", "void"),
    "H": ("clean", "did not converge", "void"),
    "shared": ("n/a",),
    "pair": ("skipped", "interrupted"),
}
ENDED = ("clean", "did not converge")
NUMBER = re.compile(r"[0-9]+\.?[0-9]*|\.[0-9]+")
COUNT = re.compile(r"0|[1-9][0-9]{0,8}")
SHA = re.compile(r"[0-9a-f]{64}")
LISTED = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}")
REGISTER = re.compile(r"evidence list: (%s) (%s)(?![^\W_])" % (COUNT.pattern, SHA.pattern))     # no letter, no digit
# What REGISTER refuses is never skipped in silence: the exact words with their colon always count as an entry,
# the words in another form when a colon and a digit, or a long hash, come after them.
REGISTER_EXACT = "evidence list:"
REGISTER_WORDS = re.compile(r"evidence[\s_-]*list", re.IGNORECASE)
REGISTER_LOOSE = re.compile(r"[^\w:]*:.*[0-9]|.*[0-9a-f]{32}", re.IGNORECASE | re.DOTALL)
OTHER_MODEL = "another model"
NO_REMARK = ("", "n/a", "unknown")              # a `deviation` or `note` that says nothing
CENT = Decimal("0.01")
KEPT_SENTENCE = ("The author keeps these values in a private register, so this shows only that the list "
                 "did not change after them.")
NOT_SEPARATED = "The cost result cannot be separated from the lead's cost: %s."

Row = namedtuple("Row", "where cells")          # where: "row 3 (line 4)"
Pair = namedtuple("Pair", "run arms reasons")   # arms: arm -> cells; reasons: why it is left out, [] when it is not


class Unusable(Exception):
    """A file that cannot be read, used or written: exit 2."""


# ---- reading


def at_once(path, flags):
    """An opener that does not wait for a writer (a FIFO) or take a terminal."""
    return os.open(path, flags | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOCTTY", 0))


def read(path):
    """The text of a regular UTF-8 file, its line ends as they are."""
    try:
        with open(str(path), "rb", opener=at_once) as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise Unusable("%s: not a regular file" % path)
            return handle.read().decode("utf-8")
    except (OSError, ValueError) as err:        # ValueError: not UTF-8, or a bad path
        raise Unusable("%s: %s: %s" % (path, type(err).__name__, err))


def read_table(folder, name):
    """(rows, prefixes): prefixes[n] holds the bytes of the file up to and with row n."""
    path = Path(folder) / name
    lines = list(io.StringIO(read(path), newline=""))
    reader = csv.reader(lines, strict=True)
    rows, prefixes, done, data = [], [], 0, b""
    try:
        header = next(reader, None)
        if header != COLUMNS[name].split(","):
            raise Unusable("%s: line 1: the columns are not %s" % (path, COLUMNS[name]))
        while True:
            data += "".join(lines[done:reader.line_num]).encode("utf-8")
            prefixes.append(data)
            done = reader.line_num
            cells = next(reader, None)
            if cells is None:
                return rows, prefixes
            if len(cells) != len(header):
                raise Unusable("%s: line %d: %d cells, not %d" % (path, done + 1, len(cells), len(header)))
            rows.append(Row("row %d (line %d)" % (len(rows) + 1, done + 1), dict(zip(header, cells))))
    except csv.Error as err:
        raise Unusable("%s: line %d: not CSV: %s" % (path, reader.line_num, err))


def split_page(path):
    """(lines before the block, its lines, lines after it); a marker line that ends with CR LF is none."""
    lines = read(path).split("\n")
    begins = [n for n, line in enumerate(lines) if line == BEGIN]
    ends = [n for n, line in enumerate(lines) if line == END]
    if len(begins) != 1 or len(ends) != 1 or begins[0] > ends[0]:
        raise Unusable("%s: needs one line %s and below it one line %s" % (path, BEGIN, END))
    begin, end = begins[0], ends[0]
    return lines[:begin + 1], lines[begin + 1:end], lines[end:]


# ---- the rules E1 to E3 and C5; each function returns the broken ones, one text each


def sha(data):
    return hashlib.sha256(data).hexdigest()


def moment(text):
    """The text when it is a real `YYYY-MM-DD HH:MM`, else None."""
    if not LISTED.fullmatch(text):
        return None
    try:
        datetime.strptime(text, "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    return text


def check_runs(rows, prefixes):
    broken, pairs, last = [], set(), ""

    def rule(row, text):
        broken.append("runs.csv: %s: E1: %s" % (row.where, text))

    for index, row in enumerate(rows):
        cells = row.cells
        if cells["number"] != str(index + 1):
            rule(row, "`number` is %r, not %d" % (cells["number"], index + 1))
        if cells["pair"] in pairs:
            rule(row, "the pair %r is in the list already" % cells["pair"])
        pairs.add(cells["pair"])
        if cells["kind"] not in ("public", "private"):
            rule(row, "`kind` is %r, not public or private" % cells["kind"])
        listed = moment(cells["listed"])
        if listed is None:
            rule(row, "`listed` is %r, not YYYY-MM-DD HH:MM" % cells["listed"])
        elif listed < last:
            rule(row, "`listed` is %s, earlier than %s in a row before" % (listed, last))
        else:
            last = listed
        if cells["count_before"] != str(index):
            rule(row, "`count_before` is %r, not %d" % (cells["count_before"], index))
        if cells["sha256_before"] != sha(prefixes[index]):
            rule(row, "`sha256_before` is not the sha256 of the file before this row")
    return broken


def remark(cells, column):
    """The text of `deviation` or `note`; "" when it says nothing."""
    return "" if cells[column].strip() in NO_REMARK else cells[column]


def check_results(rows, runs):
    broken, seen = [], {run.cells["pair"]: [] for run in runs}

    def rule(row, text):
        broken.append("results.csv: %s: E2: %s" % (row.where, text))

    for row in rows:
        cells = row.cells
        pair, arm = cells["pair"], cells["arm"]
        if pair not in seen:
            rule(row, "the pair %r is not in runs.csv" % pair)
        elif arm in seen[pair]:
            rule(row, "a second row %r of the pair %r" % (arm, pair))
        else:
            seen[pair].append(arm)
        if arm not in RESULTS:
            rule(row, "`arm` is %r, not L, H, shared or pair" % arm)
        elif cells["result"] not in RESULTS[arm]:
            rule(row, "`result` of a row %s is %r, not %s" % (arm, cells["result"], " or ".join(RESULTS[arm])))
        for name in NUMBERS:
            if cells[name] not in ("unknown", "n/a") and not NUMBER.fullmatch(cells[name]):
                rule(row, "`%s` is %r, not a number, unknown or n/a" % (name, cells[name]))
        for name in NAMES:
            if arm in ("L", "H") and not cells[name].strip():
                rule(row, "`%s` is empty" % name)
        if arm == "pair" and not remark(cells, "note"):
            rule(row, "a pair that is skipped or interrupted needs a `note`, not n/a or unknown")
    for run in runs:
        arms = seen[run.cells["pair"]]
        if "pair" in arms:
            wrong = "a row pair and other rows too" if len(arms) > 1 else None
        else:
            lost = [arm for arm in ("L", "H") if arm not in arms]
            wrong = "no outcome in results.csv: no row %s" % " and no row ".join(lost) if lost else None
        if wrong:
            broken.append("runs.csv: %s: E2: the pair %r has %s" % (run.where, run.cells["pair"], wrong))
    return broken


def check_values(values, prefixes, source):
    """C5. values: (where, count, sha256), as text, of a file that holds values of the list.

    None stands for a part in a wrong form, which the caller names; the other parts are compared.
    """
    broken, whole = [], len(prefixes) - 1
    if all(count is None for _, count, _ in values):
        return ["%s: C5: no value of the run list" % source]
    for where, count, value in values:
        if count is None:
            continue
        if int(count) > whole:
            broken.append("%s: %s: C5: the value is over %s rows, runs.csv has %d" % (source, where, count, whole))
        elif value is not None and sha(prefixes[int(count)]) != value:
            broken.append("%s: %s: C5: the first %s rows of runs.csv have another sha256" % (source, where, count))
    where, count, _ = values[-1]
    if count is not None and int(count) < whole:
        broken.append("%s: %s: C5: the last value is over %s rows, not over all %d of runs.csv"
                      % (source, where, count, whole))
    return broken


def check_kept(rows, prefixes):
    values, broken = [], []
    for row in rows:
        count, value = row.cells["count"], row.cells["sha256"]
        if not COUNT.fullmatch(count):
            broken.append("kept.csv: %s: E3: `count` is %r, not a number of rows" % (row.where, count))
            count = None
        if not SHA.fullmatch(value):
            broken.append("kept.csv: %s: E3: `sha256` is not 64 digits and letters a to f" % row.where)
            value = None
        values.append((row.where, count, value))
    return broken + check_values(values, prefixes, "kept.csv")


def check_register(text, prefixes, path):
    values, broken = [], []
    for number, line in enumerate(text.split("\n"), 1):
        words = list(REGISTER_WORDS.finditer(line))
        for this, after in zip(words, words[1:] + [None]):
            end = after.start() if after else len(line)
            entry = REGISTER.match(line, this.start())
            if entry:
                values.append(("row %d" % number,) + entry.groups())
            elif line.startswith(REGISTER_EXACT, this.start()) or REGISTER_LOOSE.match(line[this.end():end]):
                values.append(("row %d" % number, None, None))
                broken.append("%s: row %d: C5: not `evidence list: <count> <sha256>`" % (path, number))
    return broken + check_values(values, prefixes, path)


# ---- figures: a Decimal, or None when a part is not known


def figure(text):
    return Decimal(text) if NUMBER.fullmatch(text) else None


def total(parts):
    parts = list(parts)
    return None if None in parts else sum(parts, Decimal(0))


def figures(cells, names):
    return total(figure(cells[name]) for name in names)


def number(value):
    return "unknown" if value is None else format(value, "f")


def dollars(value):
    if value is None:
        return "unknown"
    value = value.quantize(CENT, rounding=ROUND_HALF_UP)
    return format(value if value else abs(value), "f")          # never "-0.00"


def difference(one, other):
    return None if one is None or other is None else one - other


def shared_cost(pair):
    """(text, figure) of the shared row; its cells with `n/a` hold no cost."""
    cells = pair.arms.get("shared")
    parts = [cells[name] for name in COST if cells[name] != "n/a"] if cells else []
    if not parts:
        return "none recorded", None
    value = total(figure(part) for part in parts)
    return (parts[0] if len(parts) == 1 else dollars(value)), value


# ---- the block


def cell(text):
    """The text as part of one Markdown line: it ends no cell and no line, and opens no HTML."""
    return re.sub(r"\r\n|\r|\n", " ", text).replace("|", "\\|").replace("<", "&lt;")


def table(head, rows):
    lines = [head, ["---"] * len(head)] + rows
    return ["| %s |" % " | ".join(line) for line in lines] + [""]


def make_pairs(runs, results):
    arms = {}
    for row in results:
        arms.setdefault(row.cells["pair"], {})[row.cells["arm"]] = row.cells
    return [Pair(run.cells, arms[run.cells["pair"]], left_out(arms[run.cells["pair"]])) for run in runs]


def left_out(arms):
    if "pair" in arms:
        return ["%s: %s" % (arms["pair"]["result"], arms["pair"]["note"])]
    reasons = ["%s is void" % arm for arm in ("L", "H") if arms[arm]["result"] == "void"]
    return reasons + ["%s: %s" % (arm, arms[arm]["deviation"]) for arm in ("L", "H", "shared")
                      if arm in arms and arms[arm]["deviation"].startswith(OTHER_MODEL)]


def clean(pair, arm):
    return arm in pair.arms and pair.arms[arm]["result"] == "clean"


def name_of(pair):
    return cell(pair.run["pair"])


def day(pair):
    return pair.run["listed"].split(" ")[0]


def opening(pairs):
    def names(column, arms=("L", "H"), split=False):
        found = []
        for pair in pairs:
            for arm in arms:
                text = pair.arms[arm][column] if arm in pair.arms else ""
                found += [part.strip() for part in (text.split(";") if split else [text])]
        return ", ".join(cell(name) for name in dict.fromkeys(found) if name) or "none"

    kinds = [pair.run["kind"] for pair in pairs]
    dates = "listed from %s to %s" % (day(pairs[0]), day(pairs[-1])) if pairs else "with no date"
    return ["Two implementer models, arm L and arm H, on the same units with the same reviews, in %d pairs: "
            "%d public and %d private, %s. Implementer of L: %s. Implementer of H: %s. Reviewers: %s. "
            "Kit versions: %s. Protocol versions: %s."
            % (len(pairs), kinds.count("public"), kinds.count("private"), dates,
               names("implementer_model", ("L",)), names("implementer_model", ("H",)),
               names("reviewer_models", split=True), names("kit_version"), names("protocol_version")), ""]


def outcomes(pairs):
    rows, ended = [], []
    for pair in pairs:
        single = pair.arms.get("pair")
        results = [(single or pair.arms[arm])["result"] for arm in ("L", "H")]
        remarks = ["%s %s: %s" % (arm, column, cell(pair.arms[arm][column]))
                   for arm in ("L", "H", "shared", "pair") if arm in pair.arms
                   for column in ("deviation", "note") if remark(pair.arms[arm], column)]
        rows.append([name_of(pair), cell(pair.run["unit"]), pair.run["kind"], day(pair)] + results
                    + ["; ".join(remarks)])
        if all(result in ENDED for result in results):
            ended.append(pair)
    states = [(clean(pair, "L"), clean(pair, "H")) for pair in ended]
    lines = ["### Outcomes", ""]
    lines += table(["pair", "unit", "kind", "date", "result L", "result H", "deviation or note"], rows)
    lines += ["Of the %d pairs whose two results are `clean` or `did not converge`, also those left out for another "
              "model: both arms clean %d, only L clean %d, only H clean %d, neither %d."
              % (len(ended), states.count((True, True)), states.count((True, False)),
                 states.count((False, True)), states.count((False, False))), ""]
    lost = ["- %s: %s" % (name_of(pair), cell("; ".join(pair.reasons))) for pair in pairs if pair.reasons]
    lines += ["Left out of the comparison (%d of %d pairs)%s" % (len(lost), len(pairs), ":" if lost else "."), ""]
    return lines + (lost + [""] if lost else [])


def audit(both):
    rows = []
    for pair in both:
        rows.append([name_of(pair)] + [text for arm in ("L", "H") for text in
                                       [pair.arms[arm][name] for name in AUDIT]
                                       + [number(figures(pair.arms[arm], AUDIT))]])
    rows.append(["all"] + [number(total(figures(pair.arms[arm], names) for pair in both))
                           for arm in ("L", "H") for names in [(name,) for name in AUDIT] + [AUDIT]])
    head = ["%s %s" % (arm, name) for arm in ("L", "H") for name in ("blocker", "important", "nit", "sum")]
    return ["### Audit", "", "Confirmed defects in the %d pairs with both arms clean, also those left out of the "
            "comparison." % len(both), ""] + table(["pair"] + head, rows)


def cost(compared):
    rows, known, less = [], 0, 0
    for pair in compared:
        sums = [figures(pair.arms[arm], COST) for arm in ("L", "H")]
        gap = difference(*sums)
        known += gap is not None
        less += gap is not None and gap < 0
        rows.append([name_of(pair)] + [text for arm, value in zip(("L", "H"), sums) for text in
                                       [pair.arms[arm][name] for name in COST] + [dollars(value)]]
                    + [dollars(gap), shared_cost(pair)[0]])
    head = ["%s %s" % (arm, name) for arm in ("L", "H") for name in ("implementer", "reviewers", "sum")]
    return ["### Cost in dollars", ""] + table(["pair"] + head + ["L minus H", "shared"], rows) + [
        "L cost less in %d of %d comparable pairs." % (less, known), ""]


def rounds(compared):
    rows = [[name_of(pair)] + [pair.arms[arm][name] for arm in ("L", "H") for name in ROUNDS] for pair in compared]
    head = ["%s %s" % (arm, name) for arm in ("L", "H") for name in ("rounds", "blocker", "important", "minutes")]
    return ["### Rounds and time", ""] + table(["pair"] + head, rows)


def counted_cost(pair, arm):
    """B6 (3): the arm that is not clean also counts the whole cost of the other arm when that one is clean."""
    other = "H" if arm == "L" else "L"
    own = [figures(pair.arms[arm], COST)]
    if clean(pair, other) and not clean(pair, arm):
        own.append(figures(pair.arms[other], COST))
    return total(own)


def answer(value):
    return "unknown" if value is None else "yes" if value else "no"


def lower(sums, pairs):
    """Is the first sum the lower one? None when that is not known or there is no pair."""
    gap = difference(*sums)
    return None if gap is None or not pairs else gap < 0


def reading(compared, both):
    of_h = [pair for pair in compared if clean(pair, "H")]
    first = all(clean(pair, "L") for pair in of_h) if of_h else None
    defects = [total(figures(pair.arms[arm], AUDIT) for pair in both) for arm in ("L", "H")]
    more = difference(*defects)
    second = None if more is None or not both else more <= 0
    everywhere = [total(counted_cost(pair, arm) for pair in compared) for arm in ("L", "H")]
    where_both = [total(counted_cost(pair, arm) for pair in both) for arm in ("L", "H")]
    parts = [lower(everywhere, compared), lower(where_both, both)]
    third = False if False in parts else None if None in parts else True

    why = []
    if not both:
        why.append("no pair of the comparison has both arms clean")
    why += ["%s has an unknown cost" % name_of(pair) for pair in compared
            if None in [figures(pair.arms[arm], COST) for arm in ("L", "H")]]
    why += ["%s lacks an audit figure" % name_of(pair) for pair in both
            if None in [figures(pair.arms[arm], AUDIT) for arm in ("L", "H")]]
    if why:
        verdict = "inconclusive"
    elif first and second and third:
        verdict = "the cheaper arm was worth it in these pairs"
    else:
        verdict = "the cheaper arm was not shown to be worth it in these pairs"

    lines = ["### Reading", "",
             "1. L is clean in every pair where H is (%d pairs): %s" % (len(of_h), answer(first)),
             "2. Where both are clean in the comparison, L has no more confirmed audit defects in total "
             "(L %s, H %s): %s"
             % (number(defects[0]), number(defects[1]), answer(second)),
             "3. The cost sum of L is lower over all pairs of the comparison (L %s, H %s) and over the pairs where "
             "both are clean (L %s, H %s): %s" % (tuple(map(dollars, everywhere + where_both)) + (answer(third),)), "",
             "In a pair with one clean arm, the cost sum of the other arm in 3 holds its own cost and the whole cost "
             "of the clean arm.", "",
             "Verdict: %s" % verdict, ""]
    if why:
        lines += ["Why: %s." % "; ".join(why), ""]
    shared = total(shared_cost(pair)[1] for pair in compared)
    gap = difference(*everywhere)
    if shared is None:
        lines += [NOT_SEPARATED % "a shared figure is unknown or missing", ""]
    elif gap is not None and abs(gap) < shared:
        lines += [NOT_SEPARATED % ("the two cost sums differ by %s, and the shared figures sum to %s"
                                   % (dollars(abs(gap)), dollars(shared))), ""]
    return lines


def make_block(runs, results, kept):
    pairs = make_pairs(runs, results)
    compared = [pair for pair in pairs if not pair.reasons]
    both = [pair for pair in pairs if clean(pair, "L") and clean(pair, "H")]
    lines = [""] + opening(pairs) + outcomes(pairs) + audit(both) + cost(compared) + rounds(compared)
    lines += reading(compared, [pair for pair in both if not pair.reasons]) + ["### Kept values of the run list", ""]
    lines += table(["date", "count", "sha256"],
                   [[cell(row.cells[name]) for name in ("date", "count", "sha256")] for row in kept])
    return lines + [KEPT_SENTENCE, ""]


# ---- the command


def first_difference(path, start, have, want):
    """A text that names the first line that differs, by its number in the page; None when all are the same."""
    for index in range(max(len(have), len(want))):
        old, new = [repr(lines[index]) if index < len(lines) else "no line" for lines in (have, want)]
        if old != new:
            return "%s: line %d differs: the page has %s, the records give %s" % (path, start + index, old, new)
    return None


def remove(temp):
    """Remove the temporary file; a text for the error line when it stays."""
    try:
        os.unlink(temp)
    except FileNotFoundError:           # the rename was done already: nothing stays
        return ""
    except BaseException as err:        # a second interrupt too: the file is named, and the run ends all the same
        return "%s is left behind: %s: %s" % (temp, type(err).__name__, err)
    return ""


def write_page(path, text):
    """A temporary file beside the page, renamed onto it; on any error the old page stays."""
    temp = None
    try:
        real = Path(path).resolve(strict=True)          # a link stays a link
        with open(str(real), "r+b") as page:            # a page that is write-protected is refused
            mode = stat.S_IMODE(os.fstat(page.fileno()).st_mode)
        handle, temp = tempfile.mkstemp(prefix=".evidence_table.", dir=str(real.parent))
        with os.fdopen(handle, "wb") as out:
            out.write(text.encode("utf-8"))
        os.chmod(temp, mode)
        os.replace(temp, str(real))
    except BaseException as err:
        left = "" if temp is None else remove(temp)
        if not isinstance(err, (OSError, RuntimeError)):
            if left:                    # the interrupt goes on, also when stderr does not take this line
                put(sys.stderr, "error: %s" % left)
            raise
        raise Unusable("%s: not written: %s: %s%s" % (path, type(err).__name__, err, "; " + left if left else ""))


def same_file(page, other):
    try:
        return os.path.samefile(str(page), str(other))
    except (OSError, ValueError) as err:
        raise Unusable("%s: not compared with %s: %s: %s" % (page, other, type(err).__name__, err))


def page_alone(args):
    """The page is none of the files it is compared with; texts for those where that is not known."""
    others = [("--records", Path(args.records) / name) for name in COLUMNS]
    if args.register is not None:
        others.append(("--register", args.register))
    unknown = []
    for option, other in others:
        try:
            same = same_file(args.page, other)
        except Unusable as err:
            unknown.append(str(err))
            continue
        if same:
            raise Usage("--page and %s name the same file: %s" % (option, other))
    return unknown


def work(args):
    """(broken rules and differences, the closing note)."""
    uncompared, unusable, got = page_alone(args), [], {}
    readers = [(name, lambda name=name: read_table(args.records, name)) for name in COLUMNS]
    readers.append(("page", lambda: split_page(args.page)))
    if args.register is not None:
        readers.append(("register", lambda: read(args.register)))
    for name, reader in readers:
        try:
            got[name] = reader()
        except Unusable as err:
            unusable.append(str(err))
    if unusable or uncompared:          # a file that is missing is named once, by its reader
        raise Unusable("\n".join(unusable or uncompared))

    (runs, prefixes), (results, _), (kept, _) = [got[name] for name in COLUMNS]
    before, have, after = got["page"]
    problems = check_runs(runs, prefixes) + check_results(results, runs)
    want = None if problems else make_block(runs, results, kept)
    problems += check_kept(kept, prefixes)
    if "register" in got:
        problems += check_register(got["register"], prefixes, args.register)
    if args.write:
        if problems:
            return problems, "nothing written: a rule is broken"
        write_page(args.page, "\n".join(before + want + after))
        return [], "written: %s, %d pairs" % (args.page, len(runs))
    if want is None:
        return problems, "the page was not compared: a rule of the records is broken"
    differs = first_difference(args.page, len(before) + 1, have, want)
    if differs:
        problems.append(differs)
    return problems, None if problems else "ok: %s is what the records give, %d pairs" % (args.page, len(runs))


class HelpParser(Parser):
    def print_help(self, file=None):
        if not put(sys.stdout, self.format_help().rstrip("\n")):
            raise Usage("the help cannot be written")


def parse(argv):
    parser = HelpParser(prog="evidence_table.py", description=__doc__, allow_abbrev=False,
                        formatter_class=lambda prog: argparse.RawDescriptionHelpFormatter(prog, width=100))
    parser.add_argument("--records", required=True, metavar="<folder>", help="runs.csv, results.csv and kept.csv")
    parser.add_argument("--page", required=True, metavar="<file>", help="the Markdown page with the two marker lines, "
                                                                         "no file of --records")
    parser.add_argument("--register", metavar="<file>",
                        help="another file than the page: also compare its lines `evidence list: <count> <sha256>` "
                             "with runs.csv; any other line with `evidence list:` is a broken rule")
    parser.add_argument("--write", action="store_true", help="replace the lines between the markers")
    return parser.parse_args(argv)


def main(argv=None):
    try:
        args = parse(sys.argv[1:] if argv is None else argv)
    except Usage as err:
        put(sys.stderr, "usage error: %s" % err)
        return 2
    try:
        with localcontext() as context:
            context.prec = MAX_PREC         # sums and differences are exact: no rounding at 28 digits
            problems, note = work(args)
    except Usage as err:
        put(sys.stderr, "usage error: %s" % err)
        return 2
    except Unusable as err:
        for line in str(err).split("\n"):
            put(sys.stderr, "error: %s" % line)
        return 2
    except Exception as err:
        put(sys.stderr, "error: internal: %s: %s" % (type(err).__name__, err))
        return 2
    written = True
    for line in problems:
        written = put(sys.stderr, line) and written
    if note:
        written = put(sys.stdout, note) and written
    if not written:
        return 2
    return 1 if problems else 0


if __name__ == "__main__":
    # put() has flushed every line; a second flush at shutdown could change the exit code
    os._exit(main())
