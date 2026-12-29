#!/usr/bin/env python3
"""List the waits of a focus folder that have no deadline or are late (standard library only,
read-only, no network).

  waits.py <focus folder>...

It reads next.md of each folder. Two kinds of list item are a wait; times are local:
  - <address> - <unit> - waits on: <what> - result lands in: <file> - deadline: <YYYY-MM-DD HH:MM>
        each list item under a heading or a line that starts `Running agents`, except `none`,
        also one with no `waits on:`
  - Wait: <what> - since: <YYYY-MM-DD HH:MM> - deadline: <YYYY-MM-DD HH:MM> - then: <proposal>
        anywhere in the file
Only these two forms are read: a wait written in free text is not seen.

Where a part `Running agents` ends:
  - a heading: at the next heading of its level or above; another `Running agents` inside it, a
    deeper heading or a plain line, does not end it
  - a plain line: at the next heading of any level or the next such line, and before that
      after `none`: at the next blank line
      after its list: at text behind a blank line, if the text is not indented and is no list item;
      a numbered item there ends a list of bullets, but goes on with a numbered list

Printed on stdout, one line for each wait that needs a look, with the folder and the line number:
  no deadline              none is given, or it is still the template's `<...>`
  deadline cannot be read  another form, no real date, or more than one
  late since <deadline>    it has passed; a deadline of this very minute has passed too
and `no "Running agents" part` for a next.md without one: nothing says that no agent runs.
The wait's text is cut at 120 characters; control and non-ASCII characters are escaped. The tool
sees only what next.md says: not whether the agent runs, nor a wait that nobody wrote down.

Exit codes:
  0  each wait in the two forms has a deadline and none has passed; also a folder with a
     charter.md that can be read and that has not begun: no next.md and no log.md
  1  a wait has no deadline, or one that cannot be read, or a next.md has no `Running agents`
     part (goes before 3)
  2  a usage error, or a folder or a next.md that cannot be read or is not there (goes before 1;
     the other folders are still listed), or a stdout that takes no text
  3  a deadline has passed
"""
import argparse
import datetime
import re
import sys
from pathlib import Path

_KEEP = sys.dont_write_bytecode
sys.dont_write_bytecode = True      # the tool writes nothing
_TOOLS = str(Path(__file__).resolve(strict=True).parent)
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)
from focus_check import Unreadable, list_folder, present, read_text  # noqa: E402
from run_usage import Parser, Usage, put  # noqa: E402
sys.dont_write_bytecode = _KEEP

CUT = 120                  # characters of a wait's text
LATE, BAD = "late", "bad"
HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]|$)")
AGENTS = re.compile(r" {0,3}(?:(#{1,6})[ \t]+)?[*_`]*Running[*_`]*[ \t]+[*_`]*agents(?![^\W_])(.*)", re.I)
ITEM = re.compile(r"([ \t>]*)([-*+]|[0-9]{1,9}[.)])(?:[ \t]+(.*))?")
WAIT = re.compile(r"Wait:", re.I)
DEADLINE = re.compile(r"(?:^|[ \t])-[ \t]+deadline:[ \t]*(.*?)[ \t]*"
                      r"(?=[ \t]-[ \t]+(?:waits on|result lands in|since|deadline|then):|$)", re.I)
TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}")


def is_none(text):
    return text.strip(" \t.*_`\"'").lower() == "none"


def lines_of(text):
    """The lines as an editor counts them: only \\r\\n, \\r and \\n end one."""
    return re.split(r"\r\n|\r|\n", text.lstrip("\ufeff"))


def find_waits(text):
    """([(line number, text)] of each wait in a next.md, whether it has a `Running agents` part)."""
    found, part = [], False
    level = None               # of the open `Running agents` part: 0 for a plain line; None: no part is open
    listed = none = blank = False
    for number, line in enumerate(lines_of(text), 1):
        start = AGENTS.fullmatch(line)
        if start:
            part = True
            depth, listed, blank = len(start.group(1) or ""), "", False
            if not level or 0 < depth <= level:            # else it is inside a heading's part, and that one goes on
                level = depth
            after = re.sub(r"\([^)]*\)", "", start.group(2)).partition(":")[2].strip(" \t*_`")
            none = is_none(after)
            if after and not none:         # an agent on the line itself
                found.append((number, after))
            continue
        heading = HEADING.match(line)
        if heading:
            if level is not None and len(heading.group(1)) <= (level or 6):
                level = None
            continue
        if not line.strip():
            blank = True
            if none and level == 0:
                level = None
            continue
        item = ITEM.fullmatch(line)
        body = (item.group(3) or "").strip() if item else ""
        bullet = bool(item) and item.group(2) in "-*+"
        if item and WAIT.match(body):
            found.append((number, body))
            listed, blank = "bullet" if bullet else "number", False
            continue
        if level is None:
            continue
        if level == 0 and listed and blank and not bullet and line[0] not in " \t" and not (item and listed == "number"):
            level = None                   # the text or the numbered steps behind the list
        elif is_none(body if item else line):
            none = True
        elif item:
            found.append((number, body))
            listed, none, blank = "bullet" if bullet else "number", False, False
    return found, part


def judge(text, now):
    """(kind, reason) of a wait that needs a look, else None."""
    values = DEADLINE.findall(text)
    if len(values) > 1:
        return BAD, "deadline cannot be read (more than one)"
    if not values or not values[0] or (values[0][0] == "<" and values[0][-1] == ">"):
        return BAD, "no deadline"
    try:
        if not TIME.fullmatch(values[0]):
            raise ValueError
        deadline = datetime.datetime.strptime(values[0], "%Y-%m-%d %H:%M")
    except ValueError:
        return BAD, "deadline cannot be read"
    return (LATE, "late since " + values[0]) if deadline <= now else None


def look(folder, now):
    """(number of waits or None for a folder that has not begun, [(kind, line)]); raises Unreadable."""
    folder = Path(folder)
    list_folder(folder)                        # raises for what is no folder or cannot be listed
    path = folder / "next.md"
    if not present(path):
        if present(folder / "log.md"):
            raise Unreadable(path, "it is not there, and log.md is: the work has begun")
        if not present(folder / "charter.md"):
            raise Unreadable(path, "it is not there, and no charter.md either")
        read_text(folder / "charter.md")       # a link to nothing or a folder is no charter
        return None, []
    (found, part), lines = find_waits(read_text(path)), []
    if not part:
        lines.append((BAD, '%s: next.md: no "Running agents" part' % folder))
    for number, text in found:
        verdict = judge(text, now)
        if verdict:
            short = text if len(text) <= CUT else text[:CUT] + "..."
            lines.append((verdict[0], "%s: next.md line %d: %s: %s" % (folder, number, verdict[1], short)))
    return len(found), lines


def run(folders, now):
    """Print what each folder holds; return the exit code."""
    total, kinds, failed = 0, set(), False
    for folder in folders:
        try:
            count, lines = look(folder, now)
        except Unreadable as err:
            put(sys.stderr, "waits: %s" % err)
            failed = True
            continue
        if count is None:
            lines = [(None, "%s: no next.md and no log.md: not begun, 0 waits" % folder)]
        total += count or 0
        for kind, line in lines:
            kinds.add(kind)
            failed = not put(sys.stdout, line) or failed
    if failed:
        return 2
    if BAD in kinds:
        return 1
    if LATE in kinds:
        return 3
    return 0 if put(sys.stdout, "ok: waits: %d; each has a deadline and none has passed; only the two forms are read,"
                                " a wait in free text is not seen" % total) else 2


def main(argv=None, now=None):
    parser = Parser(prog="waits.py", allow_abbrev=False, description=__doc__,
                    formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folders", nargs="+", metavar="<focus folder>", help="a folder with a next.md")
    try:
        args = parser.parse_args(argv)
    except Usage as err:
        put(sys.stderr, "waits: %s" % err)
        return 2
    return run(args.folders, now or datetime.datetime.now())


if __name__ == "__main__":
    sys.exit(main())
