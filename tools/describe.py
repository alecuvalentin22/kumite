#!/usr/bin/env python3
"""A pull-request description, written from an evidence file and checked against it.

describe.py write --evidence <file> --out <new file>
describe.py check --evidence <file> --body <file> [--diff <file>|-]

write makes a Markdown body with eight sections from the evidence file (JSON; a filled one
is examples/evidence.json). You may then edit the prose of Problem, Change, Who is affected
and Where the logic is. Evidence, Apply and rollback, Known limits and State are records:
to change them, change the evidence file and write again.

check fails, with one line for each reason, on:
  - one of the eight headings missing, there twice, out of order or with nothing under it
  - a record section that is not what write makes; white space at the end of a line, line
    ends and empty lines do not count
  - the form of a secret; a home path, an email address, an IP address or a host name (after
    `://` or `@`) that is not word for word in `allow` and is not the host of `repo`
  - with --diff (- is standard input): a diff that ends inside a file
  - a mention of reviewers, agents or tools that made the change; a name in `subject_tools`
    frees the listed word that it equals
A `note:` line (a section over 1,500 characters, another heading) changes no exit code.
When all holds, check prints `token <64 hex>`, the sha256 over the body, the evidence file,
`repo` and `head`. No other run prints a token.

The check does not show that the prose is right: a reviewer reads it with the evidence file.
Nothing is published: no network, no other program; only write writes, and only --out.
Reasons name an option, a field or a line, never what stands there. Entries of a list
count from 1: `ran[2].sha` is the sha of the second run. `unknown: <field>` is a missing one.

Exit codes: 0 written, or all holds; 1 a reason of check; 2 a usage error, a broken rule of
the evidence file, a file that cannot be read or is not UTF-8, an output that cannot be
written. 2 wins over 1. Reasons and notes go to stderr, the token to stdout.
"""
import datetime
import difflib
import hashlib
import json
import os
import re
import stat
import sys
import unicodedata
from pathlib import Path

_KEEP = sys.dont_write_bytecode
sys.dont_write_bytecode = True      # the tool writes nothing beside --out
_TOOLS = str(Path(__file__).resolve().parent)
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)
from evidence_table import at_once  # noqa: E402
from kit_version_check import Parser, Usage, put, refuse_constant  # noqa: E402
sys.dont_write_bytecode = _KEEP

# ---- the evidence file

PROSE = ("problem", "change", "affected", "logic")
LISTS = {                           # the fields of an entry; None: an entry is a text
    "ran": ("command", "result", "sha", "source"),
    "not_run": ("what", "why"),
    "subject_tools": None,
    "allow": None,
    "apply": ("text", "source"),
    "rollback": ("text", "source"),
    "findings": ("id", "text", "source"),
    "limits": ("text", "source"),
}
FIELDS = ("repo", "head") + PROSE + tuple(LISTS) + ("state",)
DATED = ("applied", "deployed")
KINDS = DATED + ("not applied", "not applied yet", "no apply needed", "takes effect on merge", "not deployed")
REPO = re.compile(r"[A-Za-z0-9.-]+(?:/[A-Za-z0-9._-]+){2}")
SHA = re.compile(r"[0-9a-fA-F]{40}")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

# ---- the body

HEADINGS = ("## Problem", "## Change", "## Who is affected", "## Evidence", "## Apply and rollback",
            "## Known limits", "## Where the logic is", "## State")
LONG = 1500
LINE_END = re.compile(r"\r\n|\r|\n")        # those of Markdown

# The `token` lines of leakscan.sh. With character classes, as there, so that this file does not match.
SECRETS = tuple(re.compile(pattern) for pattern in (
    r"(?<![A-Za-z0-9])s[k]-[A-Za-z0-9_-]{8,}",
    r"gh[p]_[A-Za-z0-9]{8,}",
    r"AKI[A][0-9A-Z]{8,}",
    r"xo[x][a-z]?-[A-Za-z0-9-]{8,}",
    r"-----BEGI[N] ([A-Z]+ )*PRIVATE KE[Y]",
))
HOME = re.compile(r"/(?:Use[r]s|hom[e])/[^/\s]+")
EMAIL = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
# Four groups, not a part of a longer run; the full stop of a sentence may follow.
ADDRESS = re.compile(r"(?<![0-9])(?<![0-9]\.)(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?![0-9]|\.[0-9])")
FREE_ADDRESSES = ("127.0.0.1", "0.0.0.0")
HOST = re.compile(r"""(?:(?<=://)|(?<=@))(?=([^/:\s"'`]+))""")
CLOSING = ".,;:!?)]}>\"'`*_"                # what may stand right behind a value and is no part of it
MASK = "***"

WORDS = ("reviewer", "Claude", "Codex", "Copilot", "kumite", "AI-generated", "generated with", "co-authored-by")
# A whole word: `_` joins it to a letter or digit (a name in code), but not when it is the mark of emphasis.
WHOLE = r"(?<![^\W_])(?<![^\W_]_)%ss?(?![^\W_]|_[^\W_])"
MENTIONS = tuple((word, re.compile(WHOLE % r"\s+".join(map(re.escape, word.split())), re.I)) for word in WORDS)

HUNK = re.compile(r"@@ -[0-9]+(?:,([0-9]+))? \+[0-9]+(?:,([0-9]+))? @@")

# The messages of argparse that hold no value of the command line.
OWN_WORDS = re.compile(r"the following arguments are required: |argument --[a-z]+: expected one argument$")


class Broken(Exception):
    """Exit 2: a file that cannot be used, or broken rules; `lines` are printed as they are."""

    def __init__(self, lines):
        super().__init__()
        self.lines = lines


class QuietParser(Parser):
    def error(self, message):
        super().error(message if OWN_WORDS.match(message) else "an argument that is not known, see --help")


# ---- reading


def read(option, path):
    """The bytes of a regular file, or of standard input for `--diff -`, and their text."""
    try:
        if option == "--diff" and path == "-":
            data = sys.stdin.buffer.read()
        else:
            with open(path, "rb", opener=at_once) as handle:
                if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                    raise Broken(["error: %s: not a regular file" % option])
                data = handle.read()
        return data, data.decode("utf-8")
    except (OSError, ValueError, AttributeError) as err:    # AttributeError: standard input is closed
        raise Broken(["error: %s: %s" % (option, type(err).__name__)])


def no_key_twice(pairs):
    if len({name for name, _ in pairs}) != len(pairs):
        raise ValueError("a key twice")
    return dict(pairs)


def read_evidence(path):
    """The bytes of the evidence file and its object, with no rule broken."""
    raw, text = read("--evidence", path)
    try:
        data = json.loads(text, object_pairs_hook=no_key_twice, parse_constant=refuse_constant)
        json.dumps(data, ensure_ascii=False).encode("utf-8")        # half of a surrogate pair is no text
    except (ValueError, RecursionError):
        raise Broken(["error: --evidence: not JSON, or a key is there twice"])
    lines = broken_rules(data)
    if lines:
        raise Broken(lines)
    return raw, data


def lines_of(text):
    """The lines without their ends and without white space before these."""
    return [line.rstrip() for line in LINE_END.split(text)]


# ---- the rules of the evidence file


def object_rules(value, fields, where):
    """The broken rules of one object; where: "" or the entry with a dot."""
    name = where.rstrip(".") or "--evidence"
    if not isinstance(value, dict):
        return ["error: %s: not an object" % name]
    return (["unknown: %s%s" % (where, field) for field in fields if field not in value]
            + ["error: %s: field %d is not one of its fields" % (name, n)
               for n, field in enumerate(value, 1) if field not in fields])


def text_rules(value, where, prose=False):
    if not isinstance(value, str):
        return ["error: %s: not a text" % where]
    if not value.strip():
        return ["error: %s: an empty text" % where]
    if prose:
        if any(line.startswith("## ") for line in LINE_END.split(value)):
            return ["error: %s: a line that begins as a heading" % where]
    elif any(unicodedata.category(char) in ("Cc", "Zl", "Zp") for char in value):
        return ["error: %s: more than one line, or a control character" % where]
    return []


def form_rules(value, form, where, words):
    return [] if isinstance(value, str) and form.fullmatch(value) else ["error: %s: not %s" % (where, words)]


def list_rules(name, value):
    if not isinstance(value, list):
        return ["error: %s: not a list" % name]
    fields, out = LISTS[name], []
    for n, entry in enumerate(value, 1):
        where = "%s[%d]" % (name, n)
        if fields is None:
            out += text_rules(entry, where)
            continue
        out += object_rules(entry, fields, where + ".")
        for field in fields if isinstance(entry, dict) else ():
            if field == "sha" and field in entry:
                out += form_rules(entry[field], SHA, where + ".sha", "40 hex digits")
            elif field in entry:
                out += text_rules(entry[field], "%s.%s" % (where, field))
    return out


def is_date(value):
    try:
        return bool(DATE.fullmatch(value) and datetime.date.fromisoformat(value))
    except (TypeError, ValueError):
        return False


def state_rules(state):
    out = object_rules(state, ("kind", "date"), "state.")
    if not isinstance(state, dict):
        return out
    kind, date = state.get("kind"), state.get("date")
    known = isinstance(kind, str) and kind in KINDS
    if "kind" in state and not known:
        out.append("error: state.kind: not one of the kinds")
    if "date" in state:
        if date is not None and not is_date(date):
            out.append("error: state.date: not a date as YYYY-MM-DD")
        elif known and (kind in DATED) != (date is not None):
            out.append("error: state.date: %s" % ("this kind needs a date" if date is None
                                                  else "this kind needs null"))
    return out


def broken_rules(data):
    out = object_rules(data, FIELDS, "")
    if not isinstance(data, dict):
        return out
    rules = {"repo": lambda value: form_rules(value, REPO, "repo", "<host>/<owner>/<repo>"),
             "head": lambda value: form_rules(value, SHA, "head", "40 hex digits"),
             "state": state_rules}
    rules.update((name, lambda value, name=name: text_rules(value, name, prose=True)) for name in PROSE)
    rules.update((name, lambda value, name=name: list_rules(name, value)) for name in LISTS)
    for name in FIELDS:
        if name in data:
            out += rules[name](data[name])
    return out


# ---- the body from the evidence


def in_code(command):
    """The command as a code span; a space keeps its own backquote at an end apart from the fence."""
    fence = "`" * (max(map(len, re.findall("`+", command)), default=0) + 1)
    space = " " if command.startswith("`") or command.endswith("`") else ""
    return fence + space + command + space + fence


def short_length(shas):
    """The shortest length of at least seven that tells the shas apart."""
    shas = set(shas)
    return next(n for n in range(7, 41) if len({sha[:n] for sha in shas}) == len(shas))


def listed(kind, texts):
    """One list as pairs (the record, its line)."""
    return ([("%s %d" % (kind, n), "- " + text) for n, text in enumerate(texts, 1)]
            or [("the empty list (%s)" % kind, "None.")])


def make_records(data):
    """The record sections: heading -> blocks of pairs (the record, its line)."""
    head = data["head"].lower()
    shas = [run["sha"].lower() for run in data["ran"]]
    short = short_length(shas + [head])
    runs = ["%s: %s (%s%s)" % (in_code(run["command"]), run["result"], sha[:short],
                               "" if sha == head else ", on another commit")
            for run, sha in zip(data["ran"], shas)]
    state = data["state"]
    return {
        "## Evidence": [
            listed("run", runs),
            listed("not run", ["Not run: %s: %s" % (entry["what"], entry["why"]) for entry in data["not_run"]])],
        "## Apply and rollback": [
            [("the label Apply", "Apply:")], listed("apply", [entry["text"] for entry in data["apply"]]),
            [("the label Rollback", "Rollback:")], listed("rollback", [entry["text"] for entry in data["rollback"]])],
        "## Known limits": [
            listed("finding", ["%s: %s" % (entry["id"], entry["text"]) for entry in data["findings"]]),
            listed("limit", [entry["text"] for entry in data["limits"]])],
        "## State": [[("the state", state["kind"] + (" " + state["date"] if state["date"] else ""))]],
    }


def make_body(data):
    prose = dict(zip([heading for heading in HEADINGS if heading not in make_records(data)], PROSE))
    parts = []
    for heading in HEADINGS:
        parts.append(heading)
        if heading in prose:
            parts.append(data[prose[heading]])
        else:
            parts += ["\n".join(line for _, line in block) for block in make_records(data)[heading]]
    return "\n\n".join(parts) + "\n"


def write_new(path, body):
    try:
        handle = open(path, "xb")
    except FileExistsError:
        raise Usage("--out names something that is there already")
    except (OSError, ValueError) as err:
        raise Broken(["error: --out: %s" % type(err).__name__])
    try:
        with handle:
            handle.write(body.encode("utf-8"))
    except OSError as err:
        try:
            os.unlink(path)
        except OSError:
            raise Broken(["error: --out: %s, and a part of the file stays" % type(err).__name__])
        raise Broken(["error: --out: %s" % type(err).__name__])


# ---- the check


def split_body(lines):
    """The sections as (number of the heading line, heading, the lines under it with their numbers)."""
    out = []
    for n, line in enumerate(lines, 1):
        if line.startswith("## "):
            out.append((n, line, []))
        elif out:
            out[-1][2].append((n, line))
    return out


def heading_reasons(sections):
    out, highest = [], 0
    for heading in HEADINGS:
        at = [n for n, name, _ in sections if name == heading]
        if not at:
            out.append("the heading `%s` is missing" % heading)
            continue
        out += ["body line %d: the heading `%s` is there again" % (n, heading) for n in at[1:]]
        if at[0] < highest:
            out.append("body line %d: the heading `%s` is out of order" % (at[0], heading))
        highest = max(highest, at[0])
    return out


def section_reasons(sections, records):
    out = []
    for start, heading, under in sections:
        have = [(n, line) for n, line in under if line]
        if heading in HEADINGS and not have:
            out.append("body line %d: nothing stands under `%s`" % (start, heading))
        elif heading in records:
            want = [(record, line.rstrip()) for block in records[heading] for record, line in block]
            out += ["%s: %s" % (heading, reason) for reason in differences(have, want)]
    return out


def differences(have, want):
    """One text for each line that differs, with its number and its record, never with what it holds."""
    matcher = difflib.SequenceMatcher(None, [line for _, line in have], [line for _, line in want], autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        for k in range(max(i2 - i1, j2 - j1) if tag != "equal" else 0):
            number = have[i1 + k][0] if i1 + k < i2 else None
            record = want[j1 + k][0] if j1 + k < j2 else None
            if number is None:
                yield "%s is not there" % record
            elif record is None:
                yield "body line %d: a line that is no record" % number
            else:
                yield "body line %d: %s differs" % (number, record)


def values_in(line):
    """(kind, value, value without the marks behind it) of what the line holds."""
    for pattern in SECRETS:
        for _ in pattern.finditer(line):
            yield "the form of a secret", None, None
    rest = line                             # with a blank for each character that was read
    for kind, pattern in (("a home path", HOME), ("an email address", EMAIL), ("an IP address", ADDRESS)):
        for match in pattern.finditer(line):
            yield kind, match.group(), match.group().rstrip(CLOSING)
            if pattern is not HOME:
                rest = rest[:match.start()] + " " * len(match.group()) + rest[match.end():]
    for match in HOST.finditer(line):
        value = match.group(1).rstrip(CLOSING)
        unread = rest[match.start():match.start() + len(value)]
        if "." in unread and any(char.isalpha() for char in unread):
            yield "a host name", match.group(1), value


def value_reasons(lines, data):
    free = set(data["allow"])
    for n, line in enumerate(lines, 1):
        for kind, value, bare in values_in(line):
            if value is not None and (value in free or bare in free):
                continue
            if kind == "an IP address" and value in FREE_ADDRESSES:
                continue
            if kind == "a host name" and bare == data["repo"].split("/")[0]:
                continue
            yield "body line %d: %s: %s" % (n, kind, MASK)


def mention_reasons(lines, data):
    text = "\n".join(lines)
    subjects = {name.lower() for name in data["subject_tools"]}
    for word, pattern in MENTIONS:
        if word.lower() not in subjects:
            for match in pattern.finditer(text):
                yield "body line %d: a mention of `%s`" % (text.count("\n", 0, match.start()) + 1, word)


def diff_reasons(text):
    """A reason for each hunk that is shorter than its header says, and for a header that is cut."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    out, start, old, new = [], 0, 0, 0
    for n, line in enumerate(lines, 1):
        if old or new:
            if line.startswith("\\"):       # "\ No newline at end of file"
                continue
            sign = line[:1] or " "          # an empty line that lost its blank
            if (sign == " " and old and new) or (sign == "-" and old) or (sign == "+" and new):
                old -= sign != "+"
                new -= sign != "-"
                continue
            out.append(start)
            old = new = 0
        match = HUNK.match(line)
        if match:
            start, old, new = n, int(match.group(1) or 1), int(match.group(2) or 1)
        elif line.startswith("@@") and n == len(lines):
            out.append(n)
    if old or new:
        out.append(start)
    return ["diff line %d: the diff ends inside a file: this hunk is shorter than its header says" % n for n in out]


def notes(sections):
    for n, heading, under in sections:
        if heading not in HEADINGS:
            yield "note: body line %d: a heading that is not one of the eight" % n
        if len("\n".join(line for _, line in under).strip()) > LONG:
            yield "note: body line %d: a section longer than %d characters" % (n, LONG)


def make_token(body, evidence, repo, head):
    """The sha256 of the four parts (bytes), each led by its length and a line feed."""
    digest = hashlib.sha256()
    for part in (body, evidence, repo, head):
        digest.update(b"%d\n" % len(part) + part)
    return digest.hexdigest()


def check(args):
    """(the reasons, the notes, the token)."""
    got, broken = {}, []
    readers = [("evidence", lambda: read_evidence(args.evidence)), ("body", lambda: read("--body", args.body))]
    if args.diff is not None:
        readers.append(("diff", lambda: read("--diff", args.diff)))
    for name, reader in readers:
        try:
            got[name] = reader()
        except Broken as err:
            broken += err.lines
    if broken:
        raise Broken(broken)
    (raw, data), (body, text) = got["evidence"], got["body"]
    lines = lines_of(text)
    sections = split_body(lines)
    reasons = heading_reasons(sections) + section_reasons(sections, make_records(data))
    reasons += list(value_reasons(lines, data)) + list(mention_reasons(lines, data))
    if "diff" in got:
        reasons += diff_reasons(got["diff"][1])
    token = make_token(body, raw, data["repo"].encode("utf-8"), data["head"].encode("utf-8"))
    return reasons, list(notes(sections)), token


# ---- the command


def parse(argv):
    parser = QuietParser(prog="describe.py", allow_abbrev=False, add_help=False)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, needed in (("write", ("--evidence", "--out")), ("check", ("--evidence", "--body"))):
        command = commands.add_parser(name, allow_abbrev=False, add_help=False)
        for option in needed:
            command.add_argument(option, required=True)
        if name == "check":
            command.add_argument("--diff")
    return parser.parse_args(argv)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "-h" in argv or "--help" in argv:
        return 0 if all([put(sys.stdout, line) for line in __doc__.strip().split("\n")]) else 2
    try:
        args = parse(argv)
        if args.command == "write":
            write_new(args.out, make_body(read_evidence(args.evidence)[1]))
            return 0
        reasons, remarks, token = check(args)
    except Usage as err:
        put(sys.stderr, "usage error: %s" % err)
        return 2
    except Broken as err:
        for line in err.lines:
            put(sys.stderr, line)
        return 2
    except Exception as err:            # its text can hold a value
        put(sys.stderr, "error: internal: %s" % type(err).__name__)
        return 2
    if not all([put(sys.stderr, line) for line in reasons + remarks]):
        return 2
    if reasons:
        return 1
    return 0 if put(sys.stdout, "token %s" % token) else 2


if __name__ == "__main__":
    # put() has flushed every line; a second flush at shutdown could change the exit code
    os._exit(main())
