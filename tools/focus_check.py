#!/usr/bin/env python3
"""Check the intent lines of a focus folder (standard library only).

Usage: focus_check.py <focus folder>

Reads `log.md`, `next.md`, `charter.md`, `intents/` and the `HANDED-BACK`
markers of the folder, and changes nothing. Six checks, K1 to K6 (the rules
are in `kit/skills/conduct.md`, "Around every action"; for K6 in
`kit/skills/quick-lane.md`, step 8 and "Accepted residual"):

  K1 form          every lead Intent has a unit and the four parts, none empty
  K2 pairing       every `(intent n)` names an earlier Intent; each Intent has
                   at most one running entry and one closing Result; the
                   `Intent:` line of `next.md` is the last Intent of the log
  K3 new files     every closing Result has `new files:`; `undeclared:` fails
                   until a later entry has `- Handled: intent <n>`
  K4 records       a writing agent's Intent lists its record, and the record
                   has well formed I<k> and R<k> lines
  K5 hand-back     the last line of each HANDED-BACK marker closes the
                   Intent that wrote it
  K6 evidence      each sha that a `git merge` Intent names has a passing
                   review, or the owner's word, in an earlier entry

The two forms K6 reads, each field on one line, the first two in one entry:
  - Commit: <sha>
  - Reviews: <model>: <PASS or ISSUES>, <text>; <model>: ...
  - Accepted residual: <sha> | findings: <numbers> | owner, <date>: "<words>"
A field in another form is no evidence. K6 cannot see that a verdict is true,
that the owner said the words, that they name every open finding, that the
`- Check:` passed or that two model families were needed; nor a merge that
only a merger's own record names. Run it before the merge: an open Intent
needs its evidence too.

K3 and K4 prove form, not truth: `new files:` is the lead's statement (K3) or
the agent's (K4). That a line was written before its action, that no action
is missing and that a path is the right one cannot be seen in files.

Exit codes: 0 pass, 1 one or more failures (one line each), 2 the folder is
not readable. Open Intents are printed as "open:" lines and do not fail for
being open; nor do "note:" lines fail, which K6 prints for a merge under kit
0.1.12 or older.

Rules of the reading (every error a checker meets counts as unsafe):
  - Only "the file is not there" is an answer. Any other error from the folder
    (a bad byte, a folder, a FIFO or a link loop where a file is expected)
    ends the run with exit 2 and one line that names the path.
  - A log is a `##` log if a `##` entry holds a `- Intent:` line; else it is a
    numbered log. A numbered log with a `## <n> -` line above an Intent is read
    as a `##` log and checked in full as one. An Intent line above the first
    entry of the chosen form fails K1.
  - From the first Intent on, each entry number is higher than the one before
    it; a repeated or lower number fails K2, as `(intent <n>)` is then unclear.
  - `new files:` counts only as a field of its own, after a `|`. `Handled:`
    counts only as `intent <n>`, alone or with one remark in parentheses that
    holds no other parenthesis. After `new files: ... (intent <n>)` only a full
    stop or `| answer-sha256: <64 hex digits>` and the end may follow.
  - A `files:` path of a record that cannot be compared with the folder fails
    K4, also when the Intent is handled.
  - The last line of a marker names one Intent, and its number is also the one
    in the marker's file name and at every `last log entry: <n>` in it, where it
    has them; else K5 fails. A `last log entry` with no number fails K5 too. A
    Result, in a marker or in the log, that fails for the Intent it names does
    not take that Intent off the "open:" lines.
  - A `git merge` run is read as text, not as a shell reads it. At each word
    `git` (at the start, or after whitespace, one of `/ ; & | (`, a quote or a
    backquote; whitespace, `<`, `>` or the end follows it) the checker skips
    whitespace, `-C <path>`, `-c <x>`, `--no-pager`, `-p`, `--paginate`,
    `--bare`, `--no-optional-locks` and `--literal-pathspecs`; the next word
    decides. None, `--version`, `--help` or a plain word (lower-case letters,
    digits and `-`, up to whitespace, `;`, `)` or the end) is no merge. `merge`
    is a merge. Anything else (another option, a quote, a backslash, a
    redirection, a brace, a `$`, a backquote) fails K1 as "cannot be analysed",
    whether or not `merge` occurs; so `git commit -m "Require git 2.40"` and
    `git -C "/a b" status` fail and are to be rewritten.
  - A merge has this form and no other: `git [-C <path>] merge [--ff-only |
    --no-ff | --no-edit | --quiet | -q]... <7 to 40 or 64 hex digits> [-m
    '<text>' | -m "<text>"]`, then the end of the run, ` && ` or `;`. A
    single-quoted text holds no single quote; a double-quoted one no double
    quote, `$`, backquote or backslash. `<path>` holds no whitespace,
    backslash, quote, `$`, backquote or any of `{ * ? [ ~ < > ( ) ; | &`. Only
    `git [-C <path>] merge --abort` and `--quit` need no sha; `--continue`
    fails. A merge inside an accepted `-m` text fails.
  - A run that holds a merge fails K1 as "cannot be analysed" if, outside an
    accepted `-m` text, it has a backquote, a `$` (quoted or not), `<(`, `>(`,
    `{`, `*`, `?`, `[`, or `~` anywhere (not only at the start of a word).
  - Not seen: an alias, a script, `eval`, `git pull`, `git.exe`, and the word
    `git` written with quotes or escapes or held in a variable. A mention such
    as `git grep 'git merge'` fails.
  - K6 takes the verdicts on one sha together. For each reviewer (the name as
    written) the last one decides, and every one must be PASS. A PASS of
    `arbiter confirm <model>` also replaces an ISSUES of that model.
  - Each item of `- Reviews:`, between two `;`, is `<model>: PASS, <text>` or
    `<model>: ISSUES, <text>` on the line of the field, with the word PASS or
    ISSUES once and no comma in the name. `none` alone is no review. If one
    item has another form, the entry holds no finished review: no PASS of it
    counts, and the sha is blocked until the reviewer named in that item has a
    PASS or an ISSUES in a later entry whose items all have the form. Where no
    name can be read, the way out is such a later entry of any reviewer and
    then, in an entry after it, the owner's word. An `arbiter confirm` ends
    neither. A name that holds PASS or ISSUES, or an `arbiter confirm` with no
    model or with a second `arbiter confirm`, is no name.
  - These also count as an item in another form: every item under a
    `- Commit:` that is not one sha alone, or is one of 4 to 6 digits; and a
    bullet or an indented line `<model>: ISSUES` anywhere in the entry, also
    with `Reviews:` before the name. Not seen: a verdict
    under fewer than 4 digits, and an ISSUES in other prose.
  - The owner's word stands in for the PASS on its sha. It counts only if the
    last entry before it with a review of that sha holds a finished one (each
    item a PASS or an ISSUES in the form above), and no reviewer is unclear
    then. It does not cover a later ISSUES, nor one of its own entry. The line
    holds one quotation with a word in it and nothing after it. `<numbers>` are
    such as `P1, D1-P3`; `<date>` is a real day, YYYY-MM-DD, with or without a
    time HH:MM.
  - Evidence in the entry of the merge Intent itself does not count. A short
    sha (7 digits or more) fits a longer one that begins with it; one that fits
    two different shas of the log is no evidence and has none.
  - A run that is one merge and nothing else needs no evidence once it is
    closed, as K2 and K3 read it, by a Result that begins `fail`, `failed` or
    `blocked`. In a chain one merge may have landed, so it needs evidence
    whatever the Result says. `--abort` and `--quit` need none. A run that
    cannot be analysed (K1) is not read. Not seen: a merge that failed with a
    conflict and that a later `git commit` lands.
  - The kit is the last `Kit:` or `Kit changed: <old> -> <new>` line above the
    merge, read as `kit_version_check.py` reads `Kit:`. 0.1.12 or older gives a
    note; no such line, or one that cannot be read, fails as usual.
  - For K6 a line in a fenced block is no evidence and no Kit line. A fence
    that is never closed, or that holds the head of an entry, fails each later
    merge that needs evidence. The merge Intent itself and its Result count in
    a fence too, as in K1 to K3. Verdicts with no `- Commit:` in their entry,
    or in a state cell of `units.md`, are not seen. An HTML comment is read
    as text.
"""
import datetime
import os
import re
import stat
import sys
from pathlib import Path

PARTS = ("run", "at", "files", "stop")
WRITING_KINDS = ("implementer", "runner", "author", "merger")

ENTRY = re.compile(r"^(?:##\s+(\d+)\s+-(?:\s|$)|(\d+)\.\s)")
FIELD = re.compile(r"^-\s+([A-Za-z][A-Za-z ]*?):\s*(.*)$")
MARK = re.compile(r"\|\s*(run|at|files|stop):")
AT = re.compile(r"^\S.*@(?:[0-9a-fA-F]{7,40}|sha256:[0-9a-fA-F]{64}|none)$")
REF = re.compile(r"\(intent\s+(\d+)\)")
# The field that may close a Result, exactly as written in the log: `| answer-sha256: <64 hex>`.
ANSWER = r"\|\s*answer-sha256: [0-9a-fA-F]{64}\s*$"
NEW_FILES = re.compile(
    r"\|\s*new files:\s*(.*?)(?=\s*\(intent\s+\d+\)|\s*" + ANSWER + r"|\s*$)")
RECORD_PATH = re.compile(r"(?:^|/)intents/([^/]+\.md)$")
HANDLED = re.compile(r"intent\s+(\d+)(?:\s*\([^()]*\))?")
# What may stand after the value of `new files:`: the intent, then the end, a
# new sentence or the hash of the answer.
AFTER_FILES = re.compile(r"(?:\s*\(intent\s+\d+\))*\s*(?:$|\.(?:\s|$)|" + ANSWER + ")")
MARKER_NAME = re.compile(r"^HANDED-BACK(?:\.(\d+))?$")
# The number a marker gives as its last log entry, at each place it says so.
SAYS_LAST = re.compile(r"last\s+log\s+entry", re.I)
LAST_ENTRY = re.compile(r"last log entry:? +(\d+)(?=[;,.]?(?:\s|$))", re.I)


class Entry:
    def __init__(self, number, line):
        self.number = number
        self.line = line
        self.fields = {}

    def get(self, name):
        return self.fields.get(name, [])

    def first(self, name):
        values = self.get(name)
        return values[0] if values else None


class Unreadable(Exception):
    """A path of the folder that cannot be read; the run ends with exit 2."""

    def __init__(self, path, reason):
        super().__init__("cannot read %s: %s" % (path, reason))


# The open must not wait for a writer (a FIFO) or take a terminal.
OPEN_FLAGS = os.O_RDONLY | (os.O_NONBLOCK | os.O_NOCTTY if os.name != "nt" else 0)


def broken_link(path):
    """The first part of `path`, from the top, that is a link to nothing; None
    if the path is only not there. Any other error is raised as it is."""
    for part in list(reversed(Path(path).parents)) + [Path(path)]:
        try:
            os.stat(part)
        except FileNotFoundError:
            try:
                os.lstat(part)
            except FileNotFoundError:
                return None
            return part
    return None


def present(path):
    """True if `path` is there (a link counts as there), False if it is not.
    A link to nothing on the way to it, or any other error, raises Unreadable."""
    try:
        try:
            os.lstat(path)
            return True
        except FileNotFoundError:
            link = broken_link(path)
    except (OSError, ValueError) as exc:
        raise Unreadable(path, exc)
    if link is not None:
        raise Unreadable(path, "%s is a link to nothing" % link)
    return False


def list_folder(path):
    try:
        return sorted(os.listdir(path))
    except (OSError, ValueError) as exc:
        raise Unreadable(path, exc)


def read_text(path):
    """The text of a regular file, strict UTF-8. The check is made on the thing
    opened, not on the path, so a swap before the open changes nothing."""
    try:
        fd = os.open(path, OPEN_FLAGS)
    except (OSError, ValueError) as exc:
        raise Unreadable(path, exc)
    try:
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise Unreadable(path, "not a regular file")
            chunks = []
            while True:
                chunk = os.read(fd, 65536)
                if not chunk:
                    break
                chunks.append(chunk)
        finally:
            os.close(fd)
    except OSError as exc:
        raise Unreadable(path, exc)
    try:
        return b"".join(chunks).decode("utf-8")
    except UnicodeDecodeError as exc:
        raise Unreadable(path, exc)


def scan_log(text, hashed):
    """The entries of the log read in one form, and the `- Intent:` lines above
    the first entry of that form."""
    entries = []
    stray = []
    current = None
    for lineno, raw in enumerate(text.splitlines(), 1):
        head = ENTRY.match(raw)
        if head and (head.group(1) is not None) == hashed:
            current = Entry(int(head.group(1) or head.group(2)), lineno)
            entries.append(current)
            continue
        field = FIELD.match(raw)
        if not field:
            continue
        name = field.group(1).strip()
        if current is None:
            if name == "Intent":
                stray.append(lineno)
            continue
        current.fields.setdefault(name, []).append(field.group(2).strip())
    return entries, stray


def read_log(text):
    """(entries, lines of stray Intents) in the form the log is written in: a
    `##` log if a `##` entry holds an Intent, else a numbered log."""
    entries, stray = scan_log(text, True)
    if any(e.get("Intent") for e in entries):
        return entries, stray
    return scan_log(text, False)


def parse_log(text):
    return read_log(text)[0]


def stray_intents(text):
    return read_log(text)[1]


def split_intent(text):
    """Split `<unit> | run: .. | at: .. | files: .. | stop: ..`.

    Returns (unit, {part: value}, [problems])."""
    problems = []
    marks = list(MARK.finditer(text))
    names = [m.group(1) for m in marks]
    unit = text[:marks[0].start()].strip() if marks else text.strip()
    values = {}
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
        values[m.group(1)] = text[m.end():end].strip()
    if names != list(PARTS):
        missing = [p for p in PARTS if p not in names]
        if missing:
            problems.append("missing part %s" % ", ".join("`%s:`" % p for p in missing))
        else:
            problems.append("parts are not in the order run, at, files, stop")
    for part in PARTS:
        if part in values and not values[part]:
            problems.append("`%s:` is empty" % part)
    if not unit:
        problems.append("no unit")
    at = values.get("at")
    if at and not AT.match(at):
        problems.append("`at:` does not end in @<7 to 40 hex digits>, @sha256:<64 hex digits> or @none")
    return unit, values, problems


def new_files_problem(text):
    """None if `text` has a well formed `new files:`, else why not."""
    found = NEW_FILES.search(text)
    if not found:
        return "no `| new files:` field"
    if len(re.findall(r"\|\s*new files:", text)) > 1:
        return "more than one `| new files:` field"
    if not AFTER_FILES.match(text, found.end()):
        return "text follows `new files:` and its `(intent <n>)`"
    value = found.group(1).strip()
    if value == "as listed":
        return None
    if value.startswith("undeclared:") and value[len("undeclared:"):].strip() and "|" not in value:
        return None
    return "`new files:` is neither `as listed` nor `undeclared: <paths>`"


def undeclared(text):
    found = NEW_FILES.search(text)
    return bool(found) and found.group(1).strip().startswith("undeclared:")


def is_running(result):
    return result.strip().lower().startswith("running")


def has_commit(entry):
    value = entry.first("Commit")
    return bool(value) and not value.strip().lower().startswith("none")


# A `git merge` run has one form (see the docstring); the text is read as text, not as a shell would.
GIT = re.compile(r"(?<![^\s/;&|(`'\"])git(?![^\s<>])")   # the word `git`
PATH = r"[^\s\\$`'\"{*?\[~<>();|&]+"
SKIPPED = re.compile(r"\s*(?:-[Cc]\s+%s|--no-pager|-p|--paginate|--bare|--no-optional-locks"
                     r"|--literal-pathspecs)(?=\s|$)" % PATH)
WORD = re.compile(r"\s*([a-z0-9][a-z0-9-]*(?=[\s;)]|$)|--(?:version|help)(?=[\s;)]|$))")
FORM = re.compile(r"git(?:\s+-C\s+%s)?\s+merge(?:\s+--(?:abort|quit)"
                  r"|(?:\s+(?:--ff-only|--no-ff|--no-edit|--quiet|-q))*\s+(?P<sha>[0-9a-fA-F]{64}|[0-9a-fA-F]{7,40})"
                  r"(?:\s+-m\s+(?P<text>'[^']*'|\"[^\"$`\\]*\"))?)(?=\s*$|\s+&&\s+\S|\s*;)" % PATH)
EXPANDS = re.compile(r"[`$*?\[{~]|<\(|>\(")
UNCLEAR = "a `git merge` run cannot be analysed: %s"
NO_SHA = ("a `git merge` run names no sha in the one form allowed: `git [-C <path>] merge "
          "[--ff-only | --no-ff | --no-edit | --quiet | -q] <sha> [-m '<text>']`, then the end, ` && ` or `;`")


def read_merges(run):
    """(problem, shas): None if `run` holds no `git merge`, or only ones of the one form, else why not; and the
    sha of each merge, none where there is a problem."""
    merges, texts, shas = [], [], []
    for git in GIT.finditer(run):
        pos = git.end()
        while SKIPPED.match(run, pos):
            pos = SKIPPED.match(run, pos).end()
        word = WORD.match(run, pos)
        if word is None and run[pos:].strip():
            return UNCLEAR % "the word after `git` is not a plain word", []
        if word is not None and word.group(1) == "merge":
            merges.append(git.start())
    bad = False
    for start in merges:
        form = FORM.match(run, start)
        bad = bad or form is None
        if form and form.group("text"):
            texts.append(form.span("text"))
        if form and form.group("sha"):
            shas.append(form.group("sha").lower())
    if any(a <= start < b for start in merges for a, b in texts):
        return UNCLEAR % "a `git merge` stands inside a `-m` text", []
    rest = run
    for a, b in sorted(set(texts), reverse=True):
        rest = rest[:a] + "x" + rest[b:]
    found = EXPANDS.search(rest) if merges else None
    if found:
        return UNCLEAR % ("`%s` would be expanded by the shell" % found.group().strip()), []
    return (NO_SHA, []) if bad else (None, shas)


def merge_problem(run):
    return read_merges(run)[0]


# What K6 reads (see the docstring).
FENCE = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})")
BLOCK = re.compile(r"(?:[-*+]|\d+[.)])\s|#")               # a line that ends the value of the field above it
SHA = re.compile(r"[0-9a-f]{7,64}")
HEX = re.compile(r"(?<![0-9a-z])[0-9a-f]{7,64}(?![0-9a-z])")
SHORT_HEX = re.compile(r"(?<![0-9a-z])[0-9a-f]{4,64}(?![0-9a-z])")       # too short for evidence, not for a doubt
VERDICT = re.compile(r"\b(?:PASS|ISSUES)\b")
ITEM = re.compile(r"((?:(?!: )[^,\n])+): (PASS|ISSUES),(.*\w.*)")        # one review
NAMED = re.compile(r"((?:(?!: )[^,\n])+): |([^,:\n]+):")                # the reviewer of an item in another form
NO_NAME = re.compile(r"(?i:arbiter\s+confirm\W*(?:$|arbiter\b|.*\barbiter\s+confirm\b))"
                     r"|.*\b(?:PASS|ISSUES)\b")          # never a reviewer
# an ISSUES outside the field, on a line of its own
OWN_LINE = re.compile(r"(?:\s*(?:[-*+]|\d+[.)])\s|\s)\s*(?!Reviews:|\s)((?:(?!: )[^,\n])+):\s*ISSUES\b")
# a `Reviews:` with an ISSUES that is no field of the entry: indented, or under another bullet
LOST_FIELD = re.compile(r"(?!-\s+Reviews:)(?:\s*(?:[-*+]|\d+[.)])\s|\s)\s*(?i:reviews):(.*\bISSUES\b.*)")
CONFIRM = "arbiter confirm "
ANY_CONFIRM = re.compile(r"arbiter\s+confirm\b", re.I)
NUMBER = r"(?:[A-Za-z0-9]+-)*[A-Za-z]*\d+"              # with the prefix of its source: `D1-P3`
OWNER_WORD = re.compile(r"(?P<sha>\S+)\s*\|\s*findings:\s*%s(?:(?:\s*,\s*|\s+)%s)*\s*\|\s*owner,\s*"
                        r"(?P<date>\d{4}-\d\d-\d\d)(?: (?:[01]\d|2[0-3]):[0-5]\d)?:\s*\"[^\"\n]*\w[^\"\n]*\""
                        % (NUMBER, NUMBER))
NO_MERGE = re.compile(r"(?:fail(?:ed)?|blocked)(?=[\s,;:.|(]|$)", re.I)
KIT_CHANGED = re.compile(r"(?:- )?Kit changed: \S+ -> (\S+)")
KIT_CHANGED_LOOSE = re.compile(r"(kit)\s+changed\b.*", re.I)
LAST_WITHOUT_K6 = (0, 1, 12)


def mask_fences(lines, heads):
    """(the lines, with "" for each one of a fenced block; the line numbers where a fence opens that is never
    closed or that holds a line of `heads`)."""
    out, faults = [], []
    mark = None
    for number, line in enumerate(lines, 1):
        found = FENCE.match(line)
        if mark is None and not found:
            out.append(line)
            continue
        out.append("")
        if mark is None:
            mark, opened, bad = found.group(1), number, False
        elif found and found.group(1).startswith(mark) and not line[found.end():].strip():
            if bad:
                faults.append(opened)
            mark = None
        elif number in heads:
            bad = True
    if mark is not None:
        faults.append(opened)
    return out, faults


def full_fields(lines):
    """{name: [value]} of the lines of one entry. A value goes on over the lines that Markdown adds to it."""
    fields = {}
    values = None
    blank = False
    for line in lines:
        field = FIELD.match(line)
        own, lost = OWN_LINE.match(line), LOST_FIELD.match(line)
        if own or lost:         # with a line end in each item, so none is in form
            text = lost.group(1) if lost else own.group(1) + ": ISSUES"
            fields.setdefault("Reviews", []).append("\n" + text.replace(";", ";\n"))
            values = None
        elif field:
            values = fields.setdefault(field.group(1).strip(), [])
            values.append(field.group(2).strip())
        elif not line.strip():
            blank = True
            continue
        elif BLOCK.match(line) or (blank and not line[0].isspace()):
            values = None
        elif values is not None:
            values[-1] += "\n" + line.strip()
        blank = False
    return fields


def fits(a, b):
    return a.startswith(b) or b.startswith(a)


def fits_two(sha, shas):
    """True if `sha` begins two shas of the log that are not one sha at two lengths."""
    longer = [s for s in shas if s.startswith(sha)]
    longest = max(longer, key=len, default="")
    return any(not longest.startswith(s) for s in longer)


def owner_word(value):
    """The sha that a well formed `- Accepted residual:` line names, else None."""
    found = OWNER_WORD.fullmatch(value) if "\n" not in value else None       # a line of its own
    try:
        datetime.date(*map(int, found.group("date").split("-")))
    except (AttributeError, ValueError):        # not the form, or no such day
        return None
    sha = found.group("sha").lower()
    return sha if SHA.fullmatch(sha) else None


def reviewer(found):
    """The name in a match of ITEM or NAMED, None if there is none that can be one."""
    name = found and (found.group(1) or found.group(2))
    return None if not name or NO_NAME.match(name) else name


def evidence_problem(sha, earlier, shas):
    """None if the fields of the earlier entries hold a passing review of `sha` or the owner's word, else why not."""
    if fits_two(sha, shas):
        return "fits two different shas of the log"
    states = {}             # reviewer -> the last verdict
    unclear = set()         # reviewers of items in another form; None: no name can be read; "": the same, and a
    #                         finished review that is not only a confirm came later, so the owner's word can end it
    finished = False        # the last reviews of the sha are all in form
    for fields in earlier:
        for value in fields.get("Accepted residual", []):
            named = owner_word(value)
            if finished and not unclear - {""} and named and fits(sha, named) and not fits_two(named, shas):
                states, unclear = {"the owner": "PASS"}, set()
        commits = [c.lower() for c in fields.get("Commit", [])]
        if not any(fits(sha, named) for c in commits for named in SHORT_HEX.findall(c)):
            continue
        clear = len(commits) == 1 and SHA.fullmatch(commits[0]) and not fits_two(commits[0], shas)
        items = [item for value in fields.get("Reviews", []) if value != "none" for item in value.split(";")]
        reviews = [ITEM.fullmatch(item.strip()) if clear and "\n" not in item else None for item in items]
        reviews = [review if reviewer(review) and len(VERDICT.findall(review.group())) == 1 else None for review in reviews]
        if items:
            finished = all(reviews)
            if finished and None in unclear and not all(ANY_CONFIRM.search(review.group(1)) for review in reviews):
                unclear = unclear - {None} | {""}
        for item, review in zip(items, reviews):
            if review is None:
                unclear.add(reviewer(NAMED.match(item.strip())))
                continue
            who, verdict = review.group(1, 2)
            if finished:
                unclear.discard(who)
            if verdict == "ISSUES":
                states[who] = verdict
            elif finished:
                states[who] = verdict
                if who.startswith(CONFIRM) and states.get(who[len(CONFIRM):]) == "ISSUES":
                    states[who[len(CONFIRM):]] = verdict
    bad = ["%s: ISSUES" % who for who in states if states[who] == "ISSUES"]
    bad += sorted({"%s: unclear" % (who or "an item with no reviewer") for who in unclear})
    if bad:
        return "has a last verdict that is not PASS (%s)" % "; ".join(bad)
    if not states:
        return "has no PASS under its `- Commit:` and no owner's word that counts in an earlier entry"
    return None


def old_kit(lines):
    """The version of the last Kit line of `lines` if K6 did not exist in it, else None."""
    keep, sys.dont_write_bytecode = sys.dont_write_bytecode, True       # the tool writes nothing
    folder = str(Path(__file__).resolve(strict=True).parent)
    if folder not in sys.path:
        sys.path.insert(0, folder)
    # here and not at the top: a tool that takes only the readers of this file does not need it
    from kit_version_check import VERSION, key, last_field
    sys.dont_write_bytecode = keep
    lines = [KIT_CHANGED_LOOSE.sub(r"\1:", KIT_CHANGED.sub(r"Kit: \1", line)) for line in lines]
    kit = (last_field(lines) or (0, None))[1]
    if kit and len(kit) < 50 and VERSION.fullmatch(kit) and key(kit) <= LAST_WITHOUT_K6:
        return kit
    return None


def names_intent(line):
    """True if the line is a `Result: ... (intent <n>)` line, as a marker's last line is."""
    line = re.sub(r"^-\s+", "", line)
    return line.startswith("Result:") and bool(REF.search(line))


class Incomparable(Exception):
    """A `files:` path that cannot be compared with the folder of the records."""


def same_folder(a, b):
    """True if `a` and `b` are one folder as the system opens them. A path that
    is simply not there is False; a missing part before `..`, a link to nothing,
    a part that is not a folder, a link loop or any other error raises
    Incomparable."""
    stats = []
    for path in (a, b):
        try:
            try:
                stats.append(os.stat(path))
                continue
            except FileNotFoundError:
                link = broken_link(path)
        except (OSError, ValueError) as exc:
            raise Incomparable(exc)
        if link is not None:
            raise Incomparable("%s is a link to nothing" % link)
        if ".." in Path(path).parts:
            raise Incomparable("a part before `..` is not there")
        return False
    return stat.S_ISDIR(stats[0].st_mode) and os.path.samestat(stats[0], stats[1])


class Checker:
    def __init__(self, folder):
        self.folder = folder
        self.failures = []
        self.opened = []
        self.notes = []

    def fail(self, check, where, message):
        self.failures.append("%s %s: %s" % (check, where, message))

    def run(self):
        log_path = self.folder / "log.md"
        text = read_text(log_path)
        entries = parse_log(text)
        for lineno in stray_intents(text):
            self.fail("K1", "log.md line %d" % lineno, "`- Intent:` outside every entry")
        start = next((i for i, e in enumerate(entries) if e.get("Intent")), None)
        entries = entries[start:] if start is not None else []
        self.entries = entries
        self.first = entries[0].number if entries else None
        self.intents = {}
        for e in entries:
            if e.get("Intent"):
                self.intents[e.number] = e
        self.closing = {}   # intent n -> [entry]
        self.running = {}   # intent n -> [entry]
        self.handled = {}   # intent n -> [entry numbers]
        for e in entries:
            for value in e.get("Handled"):
                m = HANDLED.fullmatch(value)
                if m:
                    self.handled.setdefault(int(m.group(1)), []).append(e.number)
            for value in e.get("Result"):
                for n in (int(x) for x in REF.findall(value)):
                    bucket = self.running if is_running(value) else self.closing
                    bucket.setdefault(n, []).append(e)
        self.marker_closed = {}
        self.markers = self.read_markers()
        self.k1()
        self.k2()
        self.k3()
        self.k4()
        self.k5()
        self.k6(text)
        self.list_open()

    def is_handled(self, n, after):
        return any(h > after for h in self.handled.get(n, []))

    def closes(self, n, number, value):
        """True if the Result `value`, of entry `number`, passes K3 for Intent `n`."""
        return new_files_problem(value) is None and not (undeclared(value) and not self.is_handled(n, number))

    def entry_label(self, e):
        return "log.md entry %d" % e.number

    # -- K1 -------------------------------------------------------------
    def k1(self):
        for e in self.entries:
            if len(e.get("Intent")) > 1:
                self.fail("K1", self.entry_label(e), "more than one `- Intent:` in one entry")
            for text in e.get("Intent"):
                unit, values, problems = split_intent(text)
                problem = merge_problem(values.get("run", ""))
                if problem:
                    problems.append(problem)
                for p in problems:
                    self.fail("K1", self.entry_label(e), "Intent: " + p)

    # -- K2 -------------------------------------------------------------
    def k2(self):
        for before, e in zip(self.entries, self.entries[1:]):
            if e.number <= before.number:
                self.fail("K2", "log.md line %d" % e.line,
                          "entry number %d does not follow %d: numbers must go up" % (e.number, before.number))
        for e in self.entries:
            for value in e.get("Result"):
                if len(REF.findall(value)) > 1:
                    self.fail("K2", self.entry_label(e), "one Result names more than one `(intent <n>)`")
                for n in (int(x) for x in REF.findall(value)):
                    if n not in self.intents:
                        self.fail("K2", self.entry_label(e), "(intent %d) names no Intent" % n)
                    elif n >= e.number:
                        self.fail("K2", self.entry_label(e), "(intent %d) is not an earlier entry" % n)
            names_intent = any(REF.search(v) for v in e.get("Result"))
            skipped = any("found, not reviewed" in v for v in e.get("Result"))
            if not skipped and not names_intent:
                if e.get("Id"):
                    self.fail("K2", self.entry_label(e), "`- Id:` entry names no Intent")
                if has_commit(e):
                    self.fail("K2", self.entry_label(e), "`- Commit:` entry names no Intent")
        for n in sorted(self.intents):
            if len(self.running.get(n, [])) > 1:
                self.fail("K2", "Intent %d" % n, "has more than one `running` entry")
            if len(self.closing.get(n, [])) > 1:
                self.fail("K2", "Intent %d" % n, "has more than one closing Result")
        self.k2_next()

    def k2_next(self):
        if not present(self.folder / "charter.md"):
            return
        if not self.intents:
            return
        last = max(self.intents)
        text = self.intents[last].first("Intent")
        nxt = self.folder / "next.md"
        found = None
        if present(nxt):
            for line in read_text(nxt).splitlines():
                m = re.match(r"^Intent:\s*(\d+)\s+(.*)$", line)
                if m:
                    found = (int(m.group(1)), m.group(2).strip())
                    break
        if found is None:
            self.fail("K2", "next.md", "has no `Intent: <n> <text>` line")
        elif found != (last, text):
            self.fail("K2", "next.md", "`Intent:` line is not the last Intent of the log (entry %d)" % last)

    # -- K3 -------------------------------------------------------------
    def k3(self):
        for n in sorted(self.closing):
            for e in self.closing[n]:
                for value in e.get("Result"):
                    if n not in [int(x) for x in REF.findall(value)] or is_running(value):
                        continue
                    problem = new_files_problem(value)
                    if problem:
                        self.fail("K3", self.entry_label(e), "closing Result of intent %d: %s" % (n, problem))
                    elif undeclared(value) and not self.is_handled(n, e.number):
                        self.fail("K3", self.entry_label(e),
                                  "intent %d: undeclared files, no later `- Handled: intent %d`" % (n, n))

    # -- K4 -------------------------------------------------------------
    def k4(self):
        for n in sorted(self.intents):
            e = self.intents[n]
            unit, values, _ = split_intent(e.first("Intent"))
            kind = re.match(r"^agent\s+(\w+)", values.get("run", ""))
            if not kind or kind.group(1) not in WRITING_KINDS:
                continue
            problems = self.record_problems(n, e, unit, values)
            closing = self.closing.get(n, [])
            after = closing[0].number if closing else e.number
            if self.is_handled(n, after):
                continue
            for p in problems:
                self.fail("K4", "Intent %d (entry %d)" % (n, e.number), p)

    def record_problems(self, n, e, unit, values):
        tokens = [t for t in re.split(r"[,\s]+", values.get("files", "").replace("`", "")) if t]
        try:
            base = Path(self.folder).resolve(strict=True)  # a relative `files:` path starts here
        except (OSError, ValueError, RuntimeError) as exc:  # RuntimeError: a link loop
            raise Unreadable(self.folder, exc)
        here = Path(base, "intents")
        records = []
        for t in tokens:
            m = RECORD_PATH.search(t)
            if not m:
                continue
            try:
                counts = t == "intents/" + m.group(1) or same_folder(Path(base, t).parent, here)
            except Incomparable as exc:
                # at once, not through `problems`: a handled Intent cannot drop it
                self.fail("K4", "Intent %d (entry %d)" % (n, e.number),
                          "`files:` path %s cannot be compared with the records folder (%s)" % (t, exc))
                continue
            if counts:
                records.append(m.group(1))
        if len(records) != 1:
            return ["`files:` lists %d intents/<unit>-<run>.md files, not one" % len(records)]
        name = records[0]
        if not name.startswith(unit + "-"):
            return ["record `%s` does not start with the unit `%s-`" % (name, unit)]
        closing = self.closing.get(n, [])
        closed = bool(closing)
        exempt = False
        if closed:
            result = next((v for v in closing[0].get("Result")
                           if n in [int(x) for x in REF.findall(v)] and not is_running(v)), "")
            body = result.strip().lower()
            exempt = body.startswith("interrupted:") or ("no actions" in body and not has_commit(closing[0]))
        path = self.folder / "intents" / name
        text = read_text(path) if present(path) else None
        lines = [l for l in (text or "").splitlines() if l.strip()]
        norecord = len(lines) == 1 and re.match(r"^no record:\s*\S", lines[0]) is not None
        if text is None or not lines or norecord:
            if closed and not exempt:
                what = "is missing" if text is None else ("is empty" if not lines else "is only `no record:`")
                return ["closed without `interrupted:` or `no actions`, and the record `%s` %s" % (name, what)]
            return []
        return ["record %s: %s" % (name, p) for p in check_record(lines, (not closed) or exempt)]

    # -- K5 -------------------------------------------------------------
    def read_markers(self):
        markers = []
        for name in list_folder(self.folder):
            path = self.folder / name
            named = MARKER_NAME.match(name)
            if named:
                lines = [l.strip() for l in read_text(path).splitlines() if l.strip()]
                said = {int(n) for l in lines for n in LAST_ENTRY.findall(l)}
                clear = all(len(SAYS_LAST.findall(l)) == len(LAST_ENTRY.findall(l)) for l in lines)
                own = said | ({int(named.group(1))} if named.group(1) else set())
                if (said and clear and (self.first is None or max(own) < self.first)
                        and not names_intent(lines[-1])):
                    continue  # written before the first Intent (a marker from before 0.1.8)
                if not clear:
                    self.fail("K5", name, "`last log entry` is not followed by one entry number")
                markers.append((path.name, lines[-1] if lines else "", own if clear else None))
        return markers

    def k5(self):
        claimed = {}  # intent n -> markers that name it
        marker_closed = {}  # the same, only markers that are of entry n
        for name, last, own in self.markers:
            line = re.sub(r"^-\s+", "", last)
            refs = [int(x) for x in REF.findall(line)]
            if not line.startswith("Result:") or not refs or is_running(line[len("Result:"):]):
                self.fail("K5", name, "last line is not a `Result: ... (intent <n>)` line")
                continue
            n = refs[0]
            if len(refs) > 1:
                self.fail("K5", name, "last line names more than one `(intent <n>)`")
            claimed.setdefault(n, []).append(name)
            intent = self.intents.get(n)
            if intent is None:
                self.fail("K5", name, "(intent %d) names no Intent" % n)
            else:
                _, values, _ = split_intent(intent.first("Intent"))
                if not values.get("run", "").startswith("write HANDED-BACK"):
                    self.fail("K5", name, "intent %d is not a `write HANDED-BACK` Intent" % n)
                elif len(refs) == 1 and own is not None and own <= {n} and self.closes(n, n, line):
                    marker_closed.setdefault(n, []).append(name)
                for k in sorted((own or set()) - {n}):
                    self.fail("K5", name, "last line closes intent %d, but the marker is of entry %d" % (n, k))
            problem = new_files_problem(line)
            if problem:
                self.fail("K3", name, "closing Result of intent %d: %s" % (n, problem))
            elif undeclared(line) and not self.is_handled(n, n):
                self.fail("K3", name, "intent %d: undeclared files, no later `- Handled: intent %d`" % (n, n))
        for n, names in sorted(claimed.items()):
            total = len(names) + len(self.closing.get(n, []))
            if total > 1:
                self.fail("K5", "Intent %d" % n, "has %d closing Results (marker and log), not one" % total)
        self.marker_closed = marker_closed
        if any(name == "HANDED-BACK" for name, _, _ in self.markers):
            for n in sorted(self.open_intents()):
                if n in marker_closed:
                    continue
                if not any(e.get("Id") and any(int(x) == n for v in e.get("Result") for x in REF.findall(v))
                           for e in self.entries):
                    self.fail("K5", "Intent %d" % n, "is open at hand-back and has no `- Id:` entry")

    # -- K6 -------------------------------------------------------------
    def k6(self, text):
        entries = parse_log(text)       # all of them: evidence may stand before the first Intent
        merges, shas = [], set()
        still_open = self.open_intents()
        for i, e in enumerate(entries):
            closing = [v for later in self.closing.get(e.number, []) for v in later.get("Result")
                       if e.number in [int(x) for x in REF.findall(v)] and not is_running(v)]
            failed = e.number not in still_open and all(NO_MERGE.match(v) for v in closing)
            for value in e.get("Intent"):
                run = split_intent(value)[1].get("run", "")
                shas.update(read_merges(run)[1])        # in a fence too
                if not (failed and FORM.fullmatch(run)):
                    merges += [(i, sha) for sha in read_merges(run)[1]]
        if not merges:
            return
        lines, faults = mask_fences(text.splitlines(), {e.line for e in entries})
        ends = [e.line - 1 for e in entries[1:]] + [len(lines)]
        fields = [full_fields(lines[e.line:end]) for e, end in zip(entries, ends)]
        shas.update(HEX.findall("\n".join(lines).lower()))
        for i, sha in dict.fromkeys(merges):
            e = entries[i]
            # the first Intent line of the entry; a second one fails K1
            at = next(n for n, line in enumerate(text.splitlines()[e.line:], e.line + 1)
                      if (FIELD.match(line) or [""] * 2)[1].strip() == "Intent")
            fault = next((n for n in faults if n < at), None)
            if fault is not None:
                problem = "cannot be judged: the fence of log.md line %d is never closed or holds an entry" % fault
            else:
                problem = evidence_problem(sha, fields[:i], shas)
            if problem is None:
                continue
            problem = "merge of %s %s" % (sha, problem)
            kit = old_kit(lines[:at]) if fault is None else None
            if kit:
                self.notes.append("note: K6 %s: %s; not a failure, as its kit is %s"
                                  % (self.entry_label(e), problem, kit))
            else:
                self.fail("K6", self.entry_label(e), problem)

    def open_intents(self):
        closed = set(self.marker_closed)
        for n, entries in self.closing.items():
            for e in entries:
                # only a Result of a later entry that names this Intent alone and passes K3
                if e.number > n and any([int(x) for x in REF.findall(v)] == [n] and not is_running(v)
                                        and self.closes(n, e.number, v) for v in e.get("Result")):
                    closed.add(n)
        return [n for n in self.intents if n not in closed]

    def list_open(self):
        for n in sorted(self.open_intents()):
            self.opened.append("open: intent %d: %s" % (n, " ".join(self.intents[n].first("Intent").split())))


def check_record(lines, allow_open_last):
    """Problems in the I<k> and R<k> lines of one intent record."""
    problems = []
    expected = 1
    pending = None
    for line in lines:
        head = re.match(r"^([IR])(\d+)\s*\|", line)
        if not head:
            problems.append("line is neither I<k> nor R<k>: %s" % line[:60])
            continue
        kind, k = head.group(1), int(head.group(2))
        if kind == "I":
            if pending is not None:
                problems.append("I%d has no R%d before I%d" % (pending, pending, k))
            if k != expected:
                problems.append("I%d where I%d is expected (k counts up from 1)" % (k, expected))
            _, _, found = split_intent(line)
            for p in found:
                problems.append("I%d: %s" % (k, p))
            pending = k
            expected = k + 1
        else:
            if pending is None or k != pending:
                problems.append("R%d has no open I%d before it" % (k, k))
                continue
            pending = None
            problem = new_files_problem(line)
            if problem:
                problems.append("R%d: %s" % (k, problem))
            elif undeclared(line):
                problems.append("R%d: `new files:` is `undeclared:`" % k)
    if pending is not None and not allow_open_last:
        problems.append("I%d has no R%d" % (pending, pending))
    return problems


def main(argv):
    if len(argv) != 2 or argv[1] in ("-h", "--help"):
        parts = __doc__.split("\n\n")
        print("\n\n".join(parts if len(argv) == 2 else parts[:2]), file=sys.stderr)
        return 2
    folder = Path(argv[1])
    try:
        checker = Checker(folder)
        checker.run()
    except Unreadable as exc:
        print("focus_check: %s" % exc, file=sys.stderr)
        return 2
    for line in checker.failures:
        print(line)
    for line in checker.notes + checker.opened:
        print(line)
    if checker.failures:
        return 1
    print("focus_check: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
