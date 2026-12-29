#!/usr/bin/env python3
"""List the registered runs that ended and whose end nobody has acknowledged.

  run_ends.py [--file <path>]... [--focus <folder>]... [--wait <minutes>]

Standard library only, Python 3.13 or later. Read-only: it writes no file and stops, starts or messages
nothing. It reads each --file, and log.md and inbox.md of each --focus folder where they exist;
at least one source is needed. Two lines count:
  - Run: <id> | exit file: <path>            registers a run, before it starts
  - Read end: <id> | exit <code>             its answer was read
A relative path counts from the folder of the text file. A line that is indented or in a fenced
block (``` or ~~~) does not count; one hidden by a fence that is never closed is a fault. An id
is 1 to 100 printable ASCII characters without `|`, with no space at its ends; a path is 1 to 1000
characters, none a control character, with no white space at its ends, and begins with no quote,
backquote or `~`. The line ends there: white space behind it is a fault, as is any other form.
An exit code is 0 to 255 without a leading zero. In an exit file only white space may follow it,
and a file of 64 bytes or more holds none.

Printed on stdout, control and non-ASCII characters escaped:
  ended: <id> | exit <code> | <path> | after reading the answer, write: <the line>
  end not proven: <why> | <id> | <path>      empty, no exit code, no plain file, unreadable,
                    or a file with more than one name (a hard link), also at
                    a second look 0.2 seconds later, or with no name left
  fault: <what>     a bad line; an id with two paths, also when both name one file (the text is
                    compared, and the path it gives in its folder); a path or a file with two ids;
                    an acknowledgement of a run that is not registered or has no exit file
  <n> running       runs with no exit file, also those with a fault: running, or lost
An acknowledgement holds for the same id and the code that the file holds now; else the run
is listed again, with the reason. --wait looks every few seconds and returns at once when there
is a line to print or no run is left to wait for, and at the limit (above 0, at most 60 minutes).
The last look can end after the limit: each path to a file with more than one name adds 0.2 seconds.

What the tool cannot tell for certain it prints as `end not proven` or as a fault, never as
`ended`. Two exceptions: two paths lead to one file through a link, and one of them cannot be
opened: the other run is listed; and a change that another program makes to a file or a name
between two looks of one run, or after the last one, is not seen. The list is an aid for a lead:
no other tool or rule takes it as proof that a run ended or that its answer was read.

Exit codes:
  0  something ended and is listed, and nothing is wrong
  1  nothing to tell: `nothing ended, <n> running` or `no run is registered`
  2  a usage error or a text file that cannot be read (stderr, nothing is listed), or a fault
     or an end that is not proven (ends are still listed), or a stdout that takes no text
"""
import argparse
import os
import re
import stat
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
_KEEP = sys.dont_write_bytecode
sys.dont_write_bytecode = True      # the tool writes nothing
from focus_check import OPEN_FLAGS, Unreadable, present  # noqa: E402
from run_usage import Parser, Usage, put  # noqa: E402
sys.dont_write_bytecode = _KEEP

EVERY = 3                  # seconds between two looks of --wait
AGAIN = 0.2                # seconds before the second look at a file with more than one name
MOST = 60                  # minutes, the longest --wait
ID = r"([!-{}~](?:[ -{}~]{0,98}[!-{}~])?)"
CODE = "(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])"
RUN = re.compile("- Run: " + ID + r" \| exit file: ((?![\s\"'`~])[^\x00-\x1f\x7f-\x9f\u2028\u2029]{1,1000}(?<!\s))")
READ_END = re.compile("- Read end: " + ID + r" \| exit " + CODE)
IN_FILE = re.compile((CODE + r"\s*").encode("ascii"))
ALIKE = re.compile(r"[-*+] *(?:Run|Read end) *:", re.I)
GONE = (None, None, None)  # what exit_file() says when there is no file
FENCE = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})")


class HelpParser(Parser):
    def print_help(self, file=None):
        if not all([put(sys.stdout, line) for line in self.format_help().splitlines()]):
            raise Usage("the help cannot be written")


class Odd(Exception):
    """A file that gives no content; the text says why, `info` is what fstat said of it, if it was opened."""
    info = None


def there(path):
    """False only when it is proven that nothing has this name; a link counts as there."""
    try:
        return present(path)
    except Unreadable as err:
        why = getattr(err.__context__, "strerror", None) or "a link on the way leads to nothing"
        raise Odd("cannot be looked up: %s" % why)


def regular(info):
    if not stat.S_ISREG(info.st_mode):
        raise Odd("a folder" if stat.S_ISDIR(info.st_mode) else "not a regular file")


def opened(path, most=-1):
    """(what fstat says, the bytes) of a regular file. The look at the name comes before the open, since opening a
    fifo wakes its writer; the look at the opened file finds what took its place in between. Only that second
    look says which file it is; a later error keeps it, and a file that was not opened has none."""
    info = None
    try:
        regular(os.stat(path))
        with os.fdopen(os.open(path, OPEN_FLAGS), "rb") as file:
            info = os.fstat(file.fileno())
            regular(info)
            data = file.read(most)
            return os.fstat(file.fileno()), data       # the names are counted after the read
    except (Odd, OSError) as err:
        odd = Odd(getattr(err, "strerror", None) or str(err) or "error")
        odd.info = info
        raise odd


def exit_file(path):
    """(device and inode, exit code, what is wrong) of one opening, or GONE. run_limited.py gives its file
    a second name for a moment, so such a file is opened once more, and only that opening counts."""
    try:
        if not there(path):
            return GONE
        info, data = opened(path, 64)      # 64 bytes: there may be more, so no code
        if info.st_nlink > 1:
            time.sleep(AGAIN)
            info, data = opened(path, 64)
    except Odd as err:
        return err.info and (err.info.st_dev, err.info.st_ino), None, str(err)
    good = len(data) < 64 and info.st_nlink == 1 and IN_FILE.fullmatch(data)     # another name may be another run's
    wrong = (None if good else "a file with more than one name" if info.st_nlink > 1 else
             "removed while it was read" if not info.st_nlink else
             "holds no exit code" if data.strip() else "an empty file")
    return (info.st_dev, info.st_ino), int(data) if good else None, wrong


def sources(files, folders):
    if "" in files + folders:
        raise Usage("--file and --focus need a name that is not empty")
    for folder in folders:
        if not os.path.isdir(folder):
            raise Usage("--focus %s is not a folder, or cannot be looked up" % folder)
        for path in (os.path.join(folder, name) for name in ("log.md", "inbox.md")):
            try:
                files = files + [path] if there(path) else files
            except Odd as err:
                raise Usage("%s %s" % (path, err))
    if not files:
        raise Usage("no text file to read: name a --file, or a --focus with a log.md or an inbox.md")
    return files


def parse(path, runs, acks, faults):
    """Add the lines of one text file: runs {id: [(text, joined path)]}, acks {id: {code: where}}."""
    try:
        text = opened(path)[1].decode("utf-8-sig")
        base = os.path.join("" if os.path.isabs(path) else os.getcwd(), os.path.dirname(path))      # `..` stays
    except (Odd, OSError, UnicodeDecodeError) as err:
        raise Usage("cannot read %s: %s" % (path, getattr(err, "strerror", None) or err))
    fence = hidden = None
    for number, line in enumerate(text.split("\n"), 1):      # splitlines would split at control characters too
        line, where = line[:-1] if line.endswith("\r") else line, "%s line %d" % (path, number)
        mark = FENCE.match(line)
        if fence:
            if mark and not line[mark.end():].strip() and mark.group(1).startswith(fence):
                fence = hidden = None
            elif ALIKE.match(line):
                hidden = hidden or where
            continue
        if mark:
            fence = mark.group(1)
        elif ALIKE.match(line):
            run, ack = RUN.fullmatch(line), READ_END.fullmatch(line)
            if run:
                runs.setdefault(run.group(1), []).append((run.group(2), os.path.join(base, run.group(2))))
            elif ack:
                acks.setdefault(ack.group(1), {}).setdefault(int(ack.group(2)), where)
            else:
                faults.append("%s breaks the form (see --help): %.160s" % (where, line))
    if hidden:
        faults.append("%s is inside a fence that is never closed" % hidden)


def look(paths):
    """One look: (lines to print, exit code, number of runs with no exit file)."""
    runs, acks, faults, ended, odd, running = {}, {}, [], [], [], 0
    for path in paths:
        parse(path, runs, acks, faults)
    found = {path: exit_file(path) for path in dict.fromkeys(path for places in runs.values() for _, path in places)}
    seen = {mark for mark, _, _ in found.values() if mark}
    for path in [path for path in found if seen and found[path] == GONE]:      # it can have come after its look, by
        again = exit_file(path)                                               # another path to a file that was found
        found[path] = again if again[2] or again[0] in seen else GONE
    marks = {name: {mark for _, path in places for mark in (path, found[path][0]) if mark}
             for name, places in runs.items()}
    users = Counter(mark for own in marks.values() for mark in own)
    for name, places in runs.items():
        texts, places = (list(dict.fromkeys(column)) for column in zip(*places))
        path, told = ", ".join(places), acks.get(name, {})
        code = found[places[0]][1]
        wrong = ["end not proven: %s | %s | %s" % (found[at][2], name, at) for at in places if found[at][2]]
        odd += wrong                                   # also beside a fault
        unclear = ("is registered with more than one path" if len(places) > 1 or len(texts) > 1 else      # whose code?
                   "shares its exit file with another run" if any(users[mark] > 1 for mark in marks[name]) else "")
        if unclear:
            faults.append("run %s %s: %s" % (name, unclear, path if len(places) >= len(texts) else ", ".join(texts)))
        if all(found[place] == GONE for place in places):
            running += 1
            faults += ["%s acknowledges run %s, which has no exit file: %s" % (at, name, path) for at in told.values()]
        elif not unclear and not wrong and code not in told:
            again = "acknowledged with exit %s, not with this code | " % ", ".join(map(str, told)) if told else ""
            ended.append("ended: %s | exit %d | %s | %safter reading the answer, write: - Read end: %s | exit %d"
                         % (name, code, path, again, name, code))
    faults += ["%s acknowledges run %s, which is not registered" % (where, name)
               for name, told in acks.items() if name not in runs for where in told.values()]
    lines = ended + odd + ["fault: " + fault for fault in faults]
    if lines:
        return lines + (["%d running" % running] if running else []), 2 if odd or faults else 0, running
    return ["nothing ended, %d running" % running if runs else "no run is registered"], 1, running


def minutes(text):
    if not re.fullmatch(r"[0-9]*\.?[0-9]+", text) or not 0 < float(text) <= MOST:
        raise argparse.ArgumentTypeError("must be a number above 0 and at most %d" % MOST)
    return float(text)


def main(argv=None, clock=time.monotonic, sleep=time.sleep):
    parser = HelpParser(prog="run_ends.py", allow_abbrev=False, description=__doc__,
                        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--file", action="append", default=[], metavar="<path>", help="a text file to read")
    parser.add_argument("--focus", action="append", default=[], metavar="<folder>", help="a focus folder to read")
    parser.add_argument("--wait", type=minutes, metavar="<minutes>", help="wait for an end, at most 60 minutes")
    try:
        args = parser.parse_args(argv)
        end = clock() + (args.wait or 0) * 60
        while True:
            lines, code, running = look(sources(args.file, args.focus))
            left = end - clock()
            if code != 1 or not running or left <= 0:
                break
            sleep(min(EVERY, left))
    except Usage as err:
        put(sys.stderr, "run_ends: %s" % err)
        return 2
    except Exception as err:               # a traceback would end with 1, which says "nothing to tell"
        put(sys.stderr, "run_ends: internal: %s" % type(err).__name__)
        return 2
    return code if all([put(sys.stdout, line) for line in lines]) else 2


if __name__ == "__main__":
    # put() has flushed every line; a second flush at shutdown could change the exit code
    os._exit(main())
