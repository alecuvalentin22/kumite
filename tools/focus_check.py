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
    stop or `| answer-sha256` may follow.
  - A `files:` path of a record that cannot be compared with the folder fails
    K4, also when the Intent is handled.
  - The last line of a marker names one Intent, and its number is also the one
    in the marker's file name and at every `last log entry: <n>` in it, where it
    has them; else K5 fails. A `last log entry` with no number fails K5 too. A
    Result, in a marker or in the log, that fails for the Intent it names does
    not take that Intent off the "open:" lines.
  - A `git merge` run is split like a shell would split it: quotes and
    backslashes make word text, never an operator. A run that cannot be split
    fails K1. A run with a backquote, a `$` (also inside double quotes), `<(`,
    `>(`, or an unquoted `{`, `*`, `?`, `[` in a word or `~` at the start of a
    word, outside single quotes and not after a backslash, fails K1 as
    "cannot be analysed": the shell would change the words. A run in which no
    command is or may be a merge (`git commit -m "fix the merge for $USER"`)
    passes; after a form that may run a command (a backquote, `$(`, `<(`), the
    word `merge` anywhere counts as one that may be.
  - Every merge of a chained run is checked, not only the first command. It is
    written `git merge ...`, with `-C <folder>` or `-c <name=value>` before
    `merge` at most; any other way to write it (`env git merge`, a quoted
    script) fails K1. So does an option that is not on the list of this file,
    a short one joined to another (`-nm`) or a cut one (`--mess`), and a
    redirection with no target. A merge inside an alias or a script file is
    not seen.
"""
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
SHA = re.compile(r"[0-9a-fA-F]{7,40}")
REF = re.compile(r"\(intent\s+(\d+)\)")
NEW_FILES = re.compile(
    r"\|\s*new files:\s*(.*?)(?=\s*\(intent\s+\d+\)|\s*\|\s*answer-sha256|\s*$)")
RECORD_PATH = re.compile(r"(?:^|/)intents/([^/]+\.md)$")
HANDLED = re.compile(r"intent\s+(\d+)(?:\s*\([^()]*\))?")
# What may stand after the value of `new files:`: the intent, then the end, a
# new sentence or the hash of the answer.
AFTER_FILES = re.compile(r"(?:\s*\(intent\s+\d+\))*\s*(?:$|\.(?:\s|$)|\|\s*answer-sha256)")
MARKER_NAME = re.compile(r"^HANDED-BACK(?:\.(\d+))?$")
# The number a marker gives as its last log entry, at each place it says so.
SAYS_LAST = re.compile(r"last\s+log\s+entry", re.I)
LAST_ENTRY = re.compile(r"last log entry:? (\d+)(?=[;,.]?(?:\s|$))", re.I)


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


# Unquoted operators, longest first. One with `<` or `>` is a redirection.
OPERATORS = ("&>>", "<<<", "<<-", "&&", "||", ";;", "|&", "&>", ">&", "<&", ">>", "<<", "<>", ">|",
             ";", "|", "&", "<", ">", "(", ")")
DIGITS = "0123456789"


class Expands(ValueError):
    """The run holds a character the shell would expand or substitute."""


# What stands in a word for a character the shell expands: SPLITS if the result
# can be more than one word, KEEPS if it is one word (a variable in double
# quotes, a `~`).
SPLITS = "\0"
KEEPS = "\1"
# A variable that runs no command. Any other `$` form may hold a command.
VARIABLE = re.compile(r"\$(?:[A-Za-z_][A-Za-z0-9_]*|\{[A-Za-z_][A-Za-z0-9_]*\}|[0-9])")


def cut_at(run, i, what):
    """The run cannot be read from `i` on, as a command may run inside a word.
    If `merge` is still to come, that may be a merge: raise Expands."""
    if "merge" in re.sub(r"[\\'\"]", "", run[i:]):
        raise Expands(what)


def shell_words(run):
    """Split `run` like a shell: a list of (kind, text), kind `word`, `redirect`,
    `end` or `expand`. Text in single quotes, in double quotes or after a
    backslash is word text, never an operator. An unclosed quote or a backslash
    at the end raises ValueError with the reason. A character that makes the
    shell expand or substitute (see the docstring of this file) gives an
    `expand` token, and SPLITS or KEEPS in its word. At one that may run a
    command the list ends; if `merge` follows it, that raises Expands."""
    out = []
    word = []
    started = False  # the word has begun; a quote starts an empty word
    digits = False   # the word so far is only unquoted digits
    i = 0
    while i < len(run):
        c = run[i]
        if c in " \t\n":
            if started:
                out.append(("word", "".join(word)))
            word, started, digits = [], False, False
            if c == "\n":
                out.append(("end", c))
            i += 1
            continue
        if c == "#" and not started:
            out.append(("end", c))
            i = run.find("\n", i) if "\n" in run[i:] else len(run)
            continue
        if c == "\\":
            if i + 1 >= len(run):
                raise ValueError("a backslash ends the command")
            word.append(run[i + 1])
            started, digits = True, False
            i += 2
            continue
        if c == "'":
            end = run.find("'", i + 1)
            if end < 0:
                raise ValueError("a single quote is not closed")
            word.append(run[i + 1:end])
            started, digits = True, False
            i = end + 1
            continue
        if c == '"':
            started, digits = True, False
            i += 1
            while True:
                if i >= len(run):
                    raise ValueError("a double quote is not closed")
                d = run[i]
                if d == '"':
                    i += 1
                    break
                if d == "\\":
                    if i + 1 >= len(run):
                        raise ValueError("a double quote is not closed")
                    # the shell drops this backslash only before these four
                    word.append(run[i + 1] if run[i + 1] in '$`"\\' else run[i:i + 2])
                    i += 2
                    continue
                if d in "$`":
                    out.append(("expand", d))
                    word.append(KEEPS)
                    name = VARIABLE.match(run, i)
                    if not name:
                        cut_at(run, i, d)
                        return out + [("word", "".join(word))]
                    word.append(name.group()[1:])
                    i = name.end()
                    continue
                word.append(d)
                i += 1
            continue
        if c in "$`{*?[" or (c == "~" and not started):
            out.append(("expand", c))
            word.append(KEEPS if c == "~" else SPLITS)
            started, digits = True, False
            name = VARIABLE.match(run, i)
            if c in "$`" and not name:
                cut_at(run, i, c)
                return out + [("word", "".join(word))]
            word.append(name.group()[1:] if name else "")
            i = name.end() if name else i + 1
            continue
        op = next((o for o in OPERATORS if run.startswith(o, i)), None)
        if op:
            if op[-1] in "<>" and run.startswith("(", i + len(op)):
                cut_at(run, i, op[-1] + "(")
                return out + [("expand", op[-1] + "("), ("word", "".join(word) + SPLITS)]
            kind = "redirect" if ("<" in op or ">" in op) else "end"
            if kind == "redirect" and started and digits and not op.startswith("&"):
                pass  # the number of a descriptor belongs to the operator
            elif started:
                out.append(("word", "".join(word)))
            word, started, digits = [], False, False
            out.append((kind, op))
            i += len(op)
            continue
        digits = (digits if started else True) and c in DIGITS
        word.append(c)
        started = True
        i += 1
    if started:
        out.append(("word", "".join(word)))
    return out


# Text that may hold a `git ... merge` command, quotes and backslashes removed.
MERGE = re.compile(r"\bgit[\s<>&](?:.*\W)?merge(?![\w.=/-])")
# Options of `git merge`: those whose value is the next word, those with none,
# and those that carry their value in the same word.
VALUE_OPTIONS = ("-m", "-F", "-s", "-X", "--message", "--file", "--strategy", "--strategy-option",
                 "--into-name", "--cleanup")
OTHER_OPTIONS = re.compile(
    r"-[neqvS]|--ff-only|--(?:no-)?(?:ff|commit|edit|squash|stat|summary|log|verify|verify-signatures|signoff"
    r"|quiet|verbose|progress|autostash|gpg-sign|rerere-autoupdate|overwrite-ignore|allow-unrelated-histories)"
    r"|-[mFsXS].+|--(?:message|file|strategy|strategy-option|into-name|cleanup)=.*|--log=[0-9]+|--gpg-sign=.+", re.S)


# Git commands that merge nothing and run no command given as an argument. In
# the first group a message or a pattern may say `git merge`.
TEXT_COMMANDS = ("commit", "log", "notes", "show", "stash", "tag")
NAME_COMMANDS = ("add", "branch", "checkout", "diff", "fetch", "grep", "push", "status", "switch")
EXPANDED = "a `git merge` run cannot be analysed: `%s` would be expanded by the shell"
UNCLEAR = ("a `git merge` run cannot be analysed: write the merge as `git merge <sha>` "
           "or `git -C <folder> merge <sha>`")


def says_merge(text):
    return bool(MERGE.search(re.sub(r"[\\'\"]", "", text)))


def merge_problem(run):
    """None if `run` holds no `git merge` command, or if each one has a sha as a
    whole argument; else why not. Quotes keep words together, and the value of
    `-m`, `-F` and the like (a message) does not count."""
    if not says_merge(run):
        return None
    try:
        tokens = shell_words(run)
    except Expands as exc:
        return EXPANDED % exc
    except ValueError as exc:
        return "a `git merge` run names no sha: the command cannot be split (%s)" % exc
    commands = [[]]  # the words of each command; an operator ends one
    target = False   # the next word is the target of a redirection, no argument
    expands = next((text for kind, text in tokens if kind == "expand"), None)
    for kind, word in [t for t in tokens if t[0] != "expand"] + [("end", "")]:
        if target and kind != "word":
            return "a `git merge` run cannot be analysed: a redirection has no target"
        if kind == "end":
            commands.append([])
        elif kind == "word" and not target:
            commands[-1].append(word)
        target = kind == "redirect"
    commands = [words for words in commands if words]
    if len(commands) == 1 and commands[0][0] in ("echo", "grep"):
        return None  # alone, so its text goes to no shell
    for words in commands:
        problem = command_problem(words, expands)
        if problem:
            return problem
    return None


def may_merge(words):
    """True unless the words of a command that is not written `git merge` are
    plainly no merge. `words` has no `-C` or `-c` option before the git command."""
    expanded = any(c in w for w in words for c in (SPLITS, KEEPS))
    name = words[1] if words[0] == "git" and len(words) > 1 else ""
    if name in TEXT_COMMANDS:
        return False
    if name in NAME_COMMANDS:
        return any(says_merge(w) for w in words)
    git = next((i for i, w in enumerate(words) if w.split("/")[-1] == "git"), len(words))
    if not expanded:
        return "merge" in words[git:] or any(says_merge(w) for w in words)
    known = re.fullmatch(r"[a-z][a-z-]*", name) if git == 0 else git == len(words)
    first = words[0]
    return not known or SPLITS in first or KEEPS in first or any(says_merge("git " + w) for w in words)


def command_problem(words, expands):
    """`merge_problem` for the words of one command, redirections left out.
    `expands` is the first character of the run that the shell expands, or None."""
    unclear = EXPANDED % expands if expands else UNCLEAR
    while words[:1] == ["git"] and words[1:2] in (["-C"], ["-c"]) and SPLITS not in "".join(words[2:3]):
        if words[1] == "-c" and any(says_merge("git " + w) for w in words[2:3]):
            return unclear  # an alias or a program of this one command
        words = words[:1] + words[3:]
    if words[:2] != ["git", "merge"]:
        return unclear if may_merge(words) else None
    if words[2:] in (["--abort"], ["--quit"]):
        return None  # ends a merge, makes none
    if expands:
        return unclear
    skip = False   # the next word is the value of an option such as -m
    found = False
    for word in words[2:]:
        if skip:
            skip = False
        elif word in VALUE_OPTIONS:
            skip = True
        elif word.startswith("-"):
            if not OTHER_OPTIONS.fullmatch(word):
                return ("a `git merge` run cannot be analysed: option `%s` is not known here, "
                        "write each option alone and in full" % word)
        elif SHA.fullmatch(word):
            found = True
    if skip or not found:
        return "a `git merge` run names no sha" + (": the last option has no value" if skip else "")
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
                elif len(refs) == 1 and own is not None and own <= {n}:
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

    def open_intents(self):
        closed = set(self.marker_closed)
        for n, entries in self.closing.items():
            for e in entries:
                # only a Result of a later entry that names this Intent alone
                if e.number > n and any([int(x) for x in REF.findall(v)] == [n] and not is_running(v)
                                        for v in e.get("Result")):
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
        print("\n\n".join(__doc__.split("\n\n")[:2]), file=sys.stderr)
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
    for line in checker.opened:
        print(line)
    if checker.failures:
        return 1
    print("focus_check: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
