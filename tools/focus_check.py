#!/usr/bin/env python3
"""Check the intent lines of a focus folder (standard library only).

Usage: focus_check.py <focus folder>

Reads `log.md`, `next.md`, `charter.md`, `intents/` and the `HANDED-BACK`
markers of the folder, and changes nothing. Five checks, K1 to K5 (the rules
are in `kit/skills/conduct.md`, "Around every action"):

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

K3 and K4 prove form, not truth: `new files:` is the lead's statement (K3) or
the agent's (K4). That a line was written before its action, that no action
is missing and that a path is the right one cannot be seen in files.

Exit codes: 0 pass, 1 one or more failures (one line each), 2 the folder is
not readable. Open Intents are printed as "open:" lines and do not fail.
"""
import os
import re
import shlex
import sys
from pathlib import Path

PARTS = ("run", "at", "files", "stop")
WRITING_KINDS = ("implementer", "runner", "author", "merger")

ENTRY = re.compile(r"^(?:##\s+(\d+)\s+-(?:\s|$)|(\d+)\.\s)")
FIELD = re.compile(r"^-\s+([A-Za-z][A-Za-z ]*?):\s*(.*)$")
MARK = re.compile(r"\|\s*(run|at|files|stop):")
AT = re.compile(r"^\S.*@(?:[0-9a-fA-F]{7,40}|sha256:[0-9a-fA-F]{64}|none)$")
SHA = re.compile(r"[0-9a-fA-F]{7,40}")
REF = re.compile(r"\(intent\s+(\d+)\)")
NEW_FILES = re.compile(
    r"new files:\s*(.*?)(?=\s*\(intent\s+\d+\)|\s*\|\s*answer-sha256|\s*$)")
RECORD_PATH = re.compile(r"(?:^|/)intents/([^/]+\.md)$")
MARKER_NAME = re.compile(r"^HANDED-BACK(?:\.\d+)?$")
LAST_ENTRY = re.compile(r"^last log entry:\s*(\d+)\b")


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


def read_text(path):
    return path.read_text(encoding="utf-8", errors="replace")


def parse_log(text):
    entries = []
    current = None
    lines = text.splitlines()
    hashed = any(m and m.group(1) is not None for m in map(ENTRY.match, lines))
    for lineno, raw in enumerate(lines, 1):
        head = ENTRY.match(raw)
        if head and (head.group(1) is not None) == hashed:
            number = int(head.group(1) or head.group(2))
            current = Entry(number, lineno)
            entries.append(current)
            continue
        if current is None:
            continue
        field = FIELD.match(raw)
        if field:
            current.fields.setdefault(field.group(1).strip(), []).append(field.group(2).strip())
    return entries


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
        return "no `new files:`"
    value = found.group(1).strip()
    if value == "as listed":
        return None
    if value.startswith("undeclared:") and value[len("undeclared:"):].strip():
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


def merge_names_sha(run):
    """True if the `git merge` command itself, before the first `&&`, `||`, `;`,
    `|` or `&`, has a sha as a whole argument. Quotes are kept together, and the
    value of `-m`, `-F` and the like (a message) does not count."""
    lexer = shlex.shlex(run, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        words = list(lexer)
    except ValueError:  # an unclosed quote
        return False
    value_of = ("-m", "-F", "-s", "-X", "--message", "--file", "--strategy", "--strategy-option", "--into-name")
    skip = False    # the next word is the value of an option such as -m
    target = False  # the next word is the target of a redirection
    for word in words[2:]:
        if word and set(word) <= set(lexer.punctuation_chars):
            if set(word) <= set("<>&") and set(word) & set("<>"):
                target = True  # a redirection: it and its target are not arguments
                continue
            break  # && || ; | & end the command; an option value never crosses them
        if target:
            target = False
            continue
        if skip:
            skip = False
            continue
        if word in value_of:
            skip = True
        elif SHA.fullmatch(word):
            return True
    return False


def names_intent(line):
    """True if the line is a `Result: ... (intent <n>)` line, as a marker's last line is."""
    line = re.sub(r"^-\s+", "", line)
    return line.startswith("Result:") and bool(REF.search(line))


def same_folder(a, b):
    """True if `a` and `b` are one existing folder as the system opens them.
    A missing or non-folder part before `..`, or a link loop, gives False."""
    try:
        return os.path.isdir(a) and os.path.samefile(a, b)
    except (OSError, ValueError):
        return False


class Checker:
    def __init__(self, folder):
        self.folder = folder
        self.failures = []
        self.opened = []

    def fail(self, check, where, message):
        self.failures.append("%s %s: %s" % (check, where, message))

    def run(self):
        log_path = self.folder / "log.md"
        entries = parse_log(read_text(log_path))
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
                for n in re.findall(r"\bintent\s+(\d+)\b", value):
                    self.handled.setdefault(int(n), []).append(e.number)
            for value in e.get("Result"):
                for n in (int(x) for x in REF.findall(value)):
                    bucket = self.running if is_running(value) else self.closing
                    bucket.setdefault(n, []).append(e)
        self.markers = self.read_markers()
        self.k1()
        self.k2()
        self.k3()
        self.k4()
        self.k5()
        self.list_open()

    def is_handled(self, n, after):
        return any(h > after for h in self.handled.get(n, []))

    def entry_label(self, e):
        return "log.md entry %d" % e.number

    # -- K1 -------------------------------------------------------------
    def k1(self):
        for e in self.entries:
            if len(e.get("Intent")) > 1:
                self.fail("K1", self.entry_label(e), "more than one `- Intent:` in one entry")
            for text in e.get("Intent"):
                unit, values, problems = split_intent(text)
                run = values.get("run", "")
                if run.startswith("git merge") and not merge_names_sha(run):
                    problems.append("a `git merge` run names no sha")
                for p in problems:
                    self.fail("K1", self.entry_label(e), "Intent: " + p)

    # -- K2 -------------------------------------------------------------
    def k2(self):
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
        if not (self.folder / "charter.md").is_file():
            return
        if not self.intents:
            return
        last = max(self.intents)
        text = self.intents[last].first("Intent")
        nxt = self.folder / "next.md"
        found = None
        if nxt.is_file():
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
        here = self.folder / "intents"
        records = []
        for t in tokens:
            m = RECORD_PATH.search(t)
            if m and (t == "intents/" + m.group(1)
                      or (Path(t).is_absolute() and same_folder(Path(t).parent, here))):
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
            result = next((v for v in closing[0].get("Result") if REF.search(v)), "")
            body = result.strip().lower()
            exempt = body.startswith("interrupted:") or ("no actions" in body and not has_commit(closing[0]))
        path = self.folder / "intents" / name
        text = read_text(path) if path.is_file() else None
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
        for path in sorted(self.folder.iterdir()):
            if path.is_file() and MARKER_NAME.match(path.name):
                lines = [l.strip() for l in read_text(path).splitlines() if l.strip()]
                last = next((int(m.group(1)) for m in map(LAST_ENTRY.match, lines) if m), None)
                if (last is not None and (self.first is None or last < self.first)
                        and not names_intent(lines[-1])):
                    continue  # written before the first Intent (a marker from before 0.1.8)
                markers.append((path.name, lines[-1] if lines else ""))
        return markers

    def k5(self):
        marker_closed = {}
        for name, last in self.markers:
            line = re.sub(r"^-\s+", "", last)
            refs = [int(x) for x in REF.findall(line)]
            if not line.startswith("Result:") or not refs or is_running(line[len("Result:"):]):
                self.fail("K5", name, "last line is not a `Result: ... (intent <n>)` line")
                continue
            n = refs[0]
            marker_closed.setdefault(n, []).append(name)
            intent = self.intents.get(n)
            if intent is None:
                self.fail("K5", name, "(intent %d) names no Intent" % n)
            else:
                _, values, _ = split_intent(intent.first("Intent"))
                if not values.get("run", "").startswith("write HANDED-BACK"):
                    self.fail("K5", name, "intent %d is not a `write HANDED-BACK` Intent" % n)
            problem = new_files_problem(line)
            if problem:
                self.fail("K3", name, "closing Result of intent %d: %s" % (n, problem))
            elif undeclared(line) and not self.is_handled(n, n):
                self.fail("K3", name, "intent %d: undeclared files, no later `- Handled: intent %d`" % (n, n))
        for n, names in sorted(marker_closed.items()):
            total = len(names) + len(self.closing.get(n, []))
            if total > 1:
                self.fail("K5", "Intent %d" % n, "has %d closing Results (marker and log), not one" % total)
        self.marker_closed = marker_closed
        if any(name == "HANDED-BACK" for name, _ in self.markers):
            for n in sorted(self.open_intents()):
                if n in marker_closed:
                    continue
                if not any(e.get("Id") and any(int(x) == n for v in e.get("Result") for x in REF.findall(v))
                           for e in self.entries):
                    self.fail("K5", "Intent %d" % n, "is open at hand-back and has no `- Id:` entry")

    def open_intents(self):
        closed = set(self.closing) | set(getattr(self, "marker_closed", {}))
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
        print("\n\n".join(__doc__.split("\n\n")[:2]), file=sys.stderr)
        return 2
    folder = Path(argv[1])
    try:
        checker = Checker(folder)
        checker.run()
    except OSError as exc:
        print("focus_check: cannot read %s: %s" % (folder, exc), file=sys.stderr)
        return 2
    for line in checker.failures:
        print(line)
    for line in checker.opened:
        print(line)
    if checker.failures:
        return 1
    print("focus_check: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
