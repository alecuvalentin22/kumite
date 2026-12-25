#!/usr/bin/env python3
"""List the registered runs that ended and whose end nobody has acknowledged.

  run_ends.py [--file <path>]... [--focus <folder>]... [--wait <minutes>]

Standard library only, Python 3.9. Read-only: it writes no file and stops, starts or messages
nothing. It reads each --file, and log.md and inbox.md of each --focus folder where they exist;
at least one source is needed. Two lines count:
  - Run: <id> | exit file: <path>            registers a run, before it starts
  - Read end: <id> | exit <code>             its answer was read
A relative path counts from the folder of the text file. A line that is indented or in a fenced
block (``` or ~~~) does not count; one hidden by a fence that is never closed is a fault. An id
is 1 to 100 printable ASCII characters without `|`; a path is 1 to 1000 characters, none a control
character, and begins with no space, quote, backquote or `~`. A line of another form is a fault.

Printed on stdout, control and non-ASCII characters escaped:
  ended: <id> | exit <code> | <path> | after reading the answer, write: <the line>
  end not proven: <why> | <id> | <path>      empty, no exit code (0 to 255), no plain file, unreadable
  fault: <what>     a bad line; an id with two paths; a path with two ids; an acknowledgement of
                    a run that is not registered or has no exit file
  <n> running       runs with no exit file: running, or lost
An acknowledgement holds for the same id and the code that the file holds now; else the run
is listed again, with the reason. --wait looks every few seconds and returns at once when there
is a line to print or no run is left to wait for, and at the limit (above 0, at most 60 minutes).

Exit codes:
  0  something ended and is listed, and nothing is wrong
  1  nothing to tell: `nothing ended, <n> running` or `no run is registered`
  2  a usage error or a text file that cannot be read (stderr, nothing is listed), or a fault
     or an end that is not proven (ends are still listed)
"""
import argparse
import os
import re
import stat
import sys
import time

EVERY = 3                  # seconds between two looks of --wait
MOST = 60                  # minutes, the longest --wait
ID = r"([!-{}~](?:[ -{}~]{0,98}[!-{}~])?)"
RUN = re.compile("- Run: " + ID + r" \| exit file: ((?![\s\"'`~])[^\x00-\x1f\x7f-\x9f\u2028\u2029]{1,1000})")
READ_END = re.compile("- Read end: " + ID + r" \| exit (0|[1-9][0-9]{0,2})")
ALIKE = re.compile(r"[-*+] *(?:Run|Read end) *:", re.I)
FENCE = re.compile(r" {0,3}(`{3,}(?=[^`]*$)|~{3,})")


class Usage(Exception):
    """A usage error or a text file that cannot be read: exit 2."""


class Odd(Exception):
    """A file that gives no content; the text says why."""


class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        if sys.version_info >= (3, 14):      # from here on argparse colours its text in a terminal
            kwargs["color"] = False
        super().__init__(**kwargs)

    def error(self, message):
        raise Usage(message)


def one_line(text):
    """The text with each control and non-ASCII character escaped."""
    text = re.sub(r"[\x00-\x1f\x7f]", lambda m: "\\x%02x" % ord(m.group()), text)
    return text.encode("ascii", "backslashreplace").decode("ascii")


def content(path, most=-1):
    """The bytes of a regular file. The look comes before the open: opening a fifo can wait, and wakes its writer."""
    try:
        mode = os.stat(path).st_mode
        if not stat.S_ISREG(mode):
            raise Odd("a folder" if stat.S_ISDIR(mode) else "not a regular file")
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY), "rb") as file:
            return file.read(most)
    except OSError as err:
        if isinstance(err, FileNotFoundError) and not os.path.islink(path):
            raise
        raise Odd(err.strerror or "error")


def exit_code(path):
    """The exit code that the file holds, None when there is no file; else Odd."""
    try:
        data = content(path, 64)           # 64 bytes: there may be more, so no code
    except FileNotFoundError:
        return None
    if len(data) == 64 or not re.fullmatch(rb"(?:0|[1-9][0-9]{0,2})\s*", data) or int(data) > 255:
        raise Odd("holds no exit code" if data.strip() else "an empty file")
    return int(data)


def sources(files, folders):
    for folder in folders:
        here = list(filter(os.path.lexists, (os.path.join(folder, name) for name in ("log.md", "inbox.md"))))
        if not here:
            raise Usage("--focus %s is no folder with a log.md or an inbox.md" % folder)
        files = files + here
    if not files:
        raise Usage("name at least one --file or --focus")
    return files


def parse(path, runs, acks, faults):
    """Add the lines of one text file: runs {id: {real path: path}}, acks {id: {code: where}}."""
    try:
        text = content(path).decode("utf-8-sig")
    except (Odd, OSError, UnicodeDecodeError) as err:
        raise Usage("cannot read %s: %s" % (path, getattr(err, "strerror", None) or err))
    base, fence, hidden = os.path.dirname(os.path.abspath(path)), None, None
    for number, line in enumerate(text.split("\n"), 1):      # splitlines would split at control characters too
        line, where = line.rstrip(" \t\r"), "%s line %d" % (path, number)
        mark = FENCE.match(line)
        if fence:
            if mark and mark.end() == len(line) and mark.group(1).startswith(fence):
                fence = hidden = None
            elif ALIKE.match(line):
                hidden = hidden or where
            continue
        if mark:
            fence = mark.group(1)
        elif ALIKE.match(line):
            run, ack = RUN.fullmatch(line), READ_END.fullmatch(line)
            if run:
                target = os.path.join(base, run.group(2))
                runs.setdefault(run.group(1), {}).setdefault(os.path.realpath(target), target)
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
    used = [real for places in runs.values() for real in places]
    for name, places in runs.items():
        real, path = next(iter(places.items()))
        if len(places) > 1 or used.count(real) > 1:  # the code of one run would pass for that of another
            faults.append("run %s %s: %s" % (name, "is registered with different exit files" if len(places) > 1
                                             else "shares its exit file with another run", ", ".join(places.values())))
            continue
        try:
            code = exit_code(path)
        except Odd as err:
            odd.append("end not proven: %s | %s | %s" % (err, name, path))
            continue
        told = acks.get(name, {})
        if code is None:
            running += 1
            faults += ["%s acknowledges run %s, which has no exit file: %s" % (at, name, path) for at in told.values()]
        elif code not in told:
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
    parser = Parser(prog="run_ends.py", allow_abbrev=False, description=__doc__,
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
        print("run_ends: %s" % one_line(str(err)), file=sys.stderr)
        return 2
    print("\n".join(map(one_line, lines)))
    return code


if __name__ == "__main__":
    sys.exit(main())
