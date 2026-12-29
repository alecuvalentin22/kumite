#!/usr/bin/env python3
"""Run one command with a time limit and an empty stdin, and end everything it started.

  run_limited.py --minutes <n> [--files <n>] [--stdin <file>] [--exit-file <file>]
                 -- <command> [<argument> ...]
  run_limited.py --left --mark <folder or id> [--group <pgid>]      list what is left of a stopped run

Standard library only, Python 3.13 or later, macOS and Linux. The command sees the file named by
--stdin as its stdin, or an empty one (/dev/null); never the caller's. Its stdout and stderr
are the caller's. --minutes may be a decimal number above 0. --files sets the limit of open
files (soft and hard) for the command, at most the caller's own hard limit.

The command runs in its own process group (a new session). At the start one line goes to
stderr: `process group <pgid>`.

The group is ended when the limit is reached, when the tool itself gets TERM, HUP or INT, and
when the command ends by itself (children it left behind): TERM to the group, up to 10 seconds
of waiting, then KILL to what is left, also when its first process has already ended. After
KILL the tool waits at most 5 more seconds for the group to be gone. A closed or full stderr
can lose the lines of the tool; it never stops the limit, and holds it up by half a second at most.

Exit code: 128 plus the signal number when the tool got a signal before the code was written;
else 124 at the limit; else the command's own code (128 plus the signal number when a signal
ended it); 127 when the command cannot be started; 2 for a usage error, a --stdin file that
cannot be opened or is not a regular file, an exit file that cannot be written, or a group
that is still there after KILL, with one line on stderr. In the first two of these nothing is
started.

--exit-file: after the whole group has ended, and only then, the exit code goes there as
digits and a line feed, through a temp file in the same folder and a hard link, which never
replaces a file. A group that is still there after KILL gets no exit file. A file that already
exists is a usage error, so that an old one never looks like this run's; one that another run
made in the meantime stays as it is, and the exit code is 2.

Outside the promise: a process that starts a new session of its own leaves the group and is
not ended; and KILL sent to the tool itself ends it with nothing done to the group. For both: --left.

--left (the first argument) starts nothing and sends no signal: it lists what `ps` shows of a run. Look at
each entry, end the run's own by hand, list again. The list is a help for the one who looks, no proof. No
process of the run gets a signal (only its own `ps` is ended, after 20 seconds). An entry is `left: carries
the mark` (its command line holds a --mark), `left: only shares the group` (it is in --group, and a group
number can belong to others later) or `left: not readable, look yourself` (its command line is missing or keeps
changing, or its first thread has ended and others run, so it may be of the run or not). It looks twice, half a second
apart, and lists what either look shows. The list errs to too much: an editor or an agent that names the
folder is in it, and a longer name that holds the mark is too (`run-00012` for `run-0001`). A parent of this
call that holds the mark is shown as `not counted`; a zombie is not shown, it has ended. The last line is
`none left: ...` or `<n> left: ...`. A --mark is a folder (absolute, not one that holds the home or the temp
folder) or an id (8 characters or more, one a digit), in printable ASCII without a backslash. A folder that
does not exist gets a note on stderr: look for a typing error. Exit code: 0 none left; 1 something is there; 2
a usage error, a process list that cannot be read, or an entry that is not readable: then it is not known.
Not seen: a process outside the group that names no mark (a folder it only works in, a relative path or
another path to it), one that changed its title, one on another machine or in a container, and one that `ps`
does not show to this user.
"""
import argparse
import math
import os
import re
import resource
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from collections import namedtuple

GRACE = 10                 # seconds between TERM and KILL
AFTER_KILL = 5             # seconds to wait for the group to be gone after KILL
PUT_WAIT = 0.5             # seconds a line may wait for room in a full stderr before the tool goes on
TICK = 0.02
LOOK = 0.5                 # seconds between the two looks at the process list: a parent can fork and go between two reads
SETTLE = 5                 # reads, 0.1 seconds apart, of a command line that is not readable: that of a process that
PAUSE = 0.1                # starts or ends is so for a moment
PROC = "/proc"
PS_PLACES = ("/bin/ps", "/usr/bin/ps", "ps")      # the first that is there; the last one is looked up in PATH
SIGNALS = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)


class Usage(Exception):
    """A usage error: exit 2, nothing started."""


class Unreadable(Exception):
    """The process list cannot be read, so nothing is known of what is left."""


class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        if sys.version_info >= (3, 14):      # from here on argparse colours its text in a terminal
            kwargs["color"] = False
        super().__init__(**kwargs)

    def error(self, message):
        raise Usage(" ".join(message.split()))


def number(text):
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("not a number")
    if not (value > 0 and math.isfinite(value)):
        raise argparse.ArgumentTypeError("must be above 0")
    return value


def count(text):
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("not a whole number")
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def parse(argv):
    parser = Parser(prog="run_limited.py", allow_abbrev=False,
                    description="Run one command with a time limit and an empty stdin, and end "
                                "everything it started. Put -- before the command.",
                    usage="run_limited.py --minutes <n> [--files <n>] [--stdin <file>] "
                          "[--exit-file <file>] -- <command> [<argument> ...]\n"
                          "       run_limited.py --left --help      what is left of a stopped run")
    parser.add_argument("--minutes", type=number, required=True, metavar="<n>",
                        help="time limit in minutes, a decimal number above 0")
    parser.add_argument("--files", type=count, metavar="<n>",
                        help="limit of open files (soft and hard) for the command")
    parser.add_argument("--stdin", metavar="<file>", help="the command's stdin (default: empty)")
    parser.add_argument("--exit-file", metavar="<file>",
                        help="written with the exit code when the whole group has ended")
    cut = argv.index("--") if "--" in argv else len(argv)
    args = parser.parse_args(argv[:cut])
    command = argv[cut + 1:]
    if cut == len(argv) or not command:
        raise Usage("a command is needed after --")
    return args, command


def open_stdin(path):
    """The command's stdin: /dev/null when no file is named, else a regular file, opened without waiting."""
    fd = None
    try:
        fd = os.open(os.devnull if path is None else path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY)
        usable = path is None or stat.S_ISREG(os.fstat(fd).st_mode)
        os.set_blocking(fd, True)          # the command gets a plain stdin
    except OSError as err:
        if fd is not None:
            os.close(fd)
        raise Usage("cannot open the --stdin file: %s" % (err.strerror or "error"))
    if not usable:
        os.close(fd)
        raise Usage("the --stdin file is not a regular file")
    return fd


def check_exit_file(path):
    if path is None:
        return
    if not path:
        raise Usage("the exit file has an empty name")
    try:
        os.lstat(path)
    except FileNotFoundError:
        pass
    except OSError:                        # not known to be free: refused
        raise Usage("the exit file cannot be written")
    else:
        raise Usage("the exit file exists already")
    folder = os.path.dirname(path) or "."
    if not os.path.isdir(folder) or not os.access(folder, os.W_OK | os.X_OK):
        raise Usage("the exit file cannot be written")


def check_files(files):
    if files is None:
        return
    hard = resource.getrlimit(resource.RLIMIT_NOFILE)[1]
    if hard != resource.RLIM_INFINITY and files > hard:
        raise Usage("--files is above the hard limit of open files (%d)" % hard)


def put(text):
    """One line on stderr, from a thread of its own: a closed or full stderr never holds up the tool."""
    def write():
        try:                               # past the buffer, so that nothing is left to flush at the end
            os.write(sys.stderr.fileno(), (text + "\n").encode("utf-8", "backslashreplace"))
        except (OSError, ValueError, AttributeError):       # AttributeError: a closed stderr is None
            pass

    writer = threading.Thread(target=write, daemon=True)
    writer.start()
    writer.join(PUT_WAIT)


def present(pgid):
    """True while any process, a zombie too, is left in the group."""
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def gone(proc, pgid):
    proc.poll()                            # reaps the first process; a zombie would hold the group
    return not present(pgid)


def wait_gone(proc, pgid, seconds):
    end = time.monotonic() + seconds
    while True:
        if gone(proc, pgid):
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(TICK)


def send(pgid, number_):
    try:
        os.killpg(pgid, number_)
    except OSError:
        pass


def end_group(proc, pgid):
    """End the group; True only when it is confirmed gone."""
    if gone(proc, pgid):
        return True
    send(pgid, signal.SIGTERM)
    if wait_gone(proc, pgid, GRACE):
        return True
    send(pgid, signal.SIGKILL)
    return wait_gone(proc, pgid, AFTER_KILL)


def final(code, seen):
    """The exit code: a signal that the tool got at any time before this comes first."""
    return 128 + seen[0] if seen else code


def write_exit(path, code, seen):
    """Write the exit code and return it. A hard link fails when the name exists; a rename would replace it."""
    handle, temp = tempfile.mkstemp(prefix=".run_limited.", dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(handle, "w") as out:
            code = final(code, seen)
            out.write("%d\n" % code)
        os.link(temp, path)
    finally:
        try:
            os.unlink(temp)
        except OSError:
            pass
    return code


def finish(args, code, seen):
    if args.exit_file is None:
        return final(code, seen)
    try:
        return write_exit(args.exit_file, code, seen)
    except OSError as err:
        put("run_limited: cannot write the exit file: %s" % (err.strerror or "error"))
        return 2


def lowered(files):
    def apply():
        resource.setrlimit(resource.RLIMIT_NOFILE, (files, files))
    return apply


def run(args, command, stdin_fd):
    seen = []

    def note(number_, frame):
        seen.append(number_)

    old = [(item, signal.signal(item, note)) for item in SIGNALS]
    # A caller can leave SIGCHLD ignored; the command's exit code would then be lost and read as 0.
    old.append((signal.SIGCHLD, signal.signal(signal.SIGCHLD, signal.SIG_DFL)))
    try:
        deadline = time.monotonic() + args.minutes * 60
        try:
            proc = subprocess.Popen(command, stdin=stdin_fd, start_new_session=True,
                                    preexec_fn=lowered(args.files) if args.files else None)
        except (OSError, ValueError, subprocess.SubprocessError) as err:
            put("run_limited: cannot start the command: %s" % (getattr(err, "strerror", None) or type(err).__name__))
            return finish(args, 127, seen)
        pgid = proc.pid
        try:
            put("process group %d" % pgid)
            while True:                    # the order counts: signals, the limit, the command's own status
                if seen:
                    code = 128 + seen[0]
                    break
                if time.monotonic() >= deadline:
                    code = 124
                    break
                status = proc.poll()
                if status is not None:
                    code = 128 - status if status < 0 else status
                    break
                time.sleep(TICK)
            ended = end_group(proc, pgid)
        except BaseException:              # no error here may leave the command running without its limit
            send(pgid, signal.SIGKILL)
            wait_gone(proc, pgid, AFTER_KILL)
            raise
        if not ended:
            put("run_limited: the process group is still there after KILL; no exit file is written")
            return 2
        return finish(args, code, seen)
    finally:
        for item, handler in old:
            signal.signal(item, handler)


# -- what is left of a stopped run -------------------------------------------------

Row = namedtuple("Row", "pid parent group state command")      # command: None when it is not readable
ROW = re.compile(r"\s*([0-9]+)\s+([0-9]+)\s+([0-9]+)\s+(\S+)(?:\s(.*))?")
DARK, CARRIES, SHARES = "not readable, look yourself", "carries the mark", "only shares the group"
KERNEL_THREAD = 0x00200000                                     # PF_KTHREAD in the flags of /proc/<pid>/stat


def group_number(text):
    if not re.fullmatch(r"[1-9][0-9]{0,9}", text) or int(text) < 2:
        raise argparse.ArgumentTypeError("not the number of a process group")
    return int(text)


def mark_names(text):
    """The texts that show one --mark in a command line, or a usage error for a mark that is too wide to tell anything."""
    if not re.fullmatch(r"[!-\[\]-~](?:[ -\[\]-~]*[!-\[\]-~])?", text):
        raise Usage("a --mark is printable ASCII without a backslash or a space at its ends")
    if "/" not in text:
        if len(text) < 8 or not re.search("[0-9]", text):
            raise Usage("a --mark that is an id has 8 characters or more, one of them a digit")
        return {text}
    folder = text.rstrip("/")
    if not text.startswith("/") or not folder or os.path.normpath(folder) != folder:
        raise Usage("a --mark that is a folder is an absolute path with no `.`, `..` or empty part")
    real = os.path.realpath(folder)
    for wide in (os.path.expanduser("~"), tempfile.gettempdir()):
        if (os.path.realpath(wide) + "/").startswith(real.rstrip("/") + "/"):
            raise Usage("the --mark folder holds the home or the temp folder: other programs name it too")
    if not os.path.isdir(folder):          # removed already, or a typing error
        put("run_limited: note: the folder of a --mark is not there; look for a typing error: %s" % folder)
    names = {folder, real}
    if sys.platform == "darwin":           # /tmp and /var are links into /private there
        names |= {name[len("/private"):] for name in names if re.match("/private/(?:tmp|var)/", name)}
    return names


def linux_command(pid):
    """The whole command line from /proc (`ps` can cut it), None when it is not readable, "" for what has none to
    read: a process that has ended, all its threads too, or a thread of the kernel."""
    base = "%s/%d/" % (PROC, pid)
    try:
        def read():
            with open(base + "cmdline", "rb") as file:
                return file.read()

        data = read()
        if data:                           # no NUL at its end: a title that the process wrote, or cut; then not twice the same
            whole = data.endswith(b"\0") or read() == data
            return whole and data.rstrip(b"\0").replace(b"\0", b" ").decode("ascii", "backslashreplace") or None
        with open(base + "stat", "rb") as file:
            fields = file.read().rpartition(b")")[2].split()
        if fields[0] == b"X" or int(fields[6]) & KERNEL_THREAD:
            return ""
        # a zombie with more than one thread: the first one ended, others run
        return "" if fields[0] == b"Z" and len(os.listdir(base + "task")) <= 1 else None
    except (FileNotFoundError, ProcessLookupError):
        return ""
    except (OSError, ValueError, IndexError):
        return None


def command_line(pid, state, text):
    """The command line of a process that `ps` shows as `text`; None when it is not readable, "" when it has ended."""
    if sys.platform.startswith("linux"):
        return linux_command(pid)
    # macOS: `(name)` stands for a command line that ps cannot read
    if state.startswith("Z"):
        return ""
    return None if not text or re.fullmatch(r"\(.*\)", text) else text


def process_list():
    """{pid: Row} of every process that `ps` shows. A line that cannot be read makes the whole list unreadable."""
    command = [next(place for place in PS_PLACES if "/" not in place or os.path.exists(place)), "-A", "-ww"]
    for name in ("pid", "ppid", "pgid", "stat", "command"):
        command += ["-o", name + "="]
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=20, env=dict(os.environ, LC_ALL="C"))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        raise Unreadable("ps: %s" % (getattr(err, "strerror", None) or type(err).__name__))
    if done.returncode:
        raise Unreadable("ps ended with %d" % done.returncode)
    if not done.stdout.endswith(b"\n"):
        raise Unreadable("the last line of ps has no end")
    rows = {}
    for line in done.stdout.decode("ascii", "backslashreplace").split("\n"):
        found = ROW.fullmatch(line)
        if found:
            pid, parent, group = map(int, found.groups()[:3])
            state, text = found.group(4), (found.group(5) or "").strip()
            rows[pid] = Row(pid, parent, group, state, command_line(pid, state, text))
        elif line.strip():
            raise Unreadable("ps shows a line in another form")
    if os.getpid() not in rows:
        raise Unreadable("ps does not show the tool itself")
    return rows


def settled_list():
    """process_list(), where each command line that is not readable was read again: it is readable now, or stays so."""
    rows = process_list()
    for _ in range(SETTLE - 1):
        dark = [pid for pid, row in rows.items() if row.command is None]
        if not dark:
            break
        time.sleep(PAUSE)
        newer = process_list()
        for pid in dark:
            if pid in newer:
                rows[pid] = newer[pid]
            else:                          # it has ended; a child that it left is in the second look
                del rows[pid]
    return rows


def look(names, group):
    """One look: ({pid: (why, Row)} of what is left, {pid: Row} of the parents of this call that hold the mark)."""
    rows, callers, pid = settled_list(), set(), os.getpid()
    while pid in rows and pid not in callers:
        callers.add(pid)
        pid = rows[pid].parent
    if group in {rows[pid].group for pid in callers}:
        raise Usage("the call comes from inside --group %d" % group)
    entries, parents = {}, {}
    for pid, row in rows.items():
        if pid == os.getpid():
            continue
        if row.command is None:
            why = DARK
        elif row.state.startswith("Z"):
            continue
        elif any(name in row.command for name in names):
            why = CARRIES
        elif row.group == group:
            why = SHARES
        else:
            continue
        if pid in callers and why != DARK:
            parents[pid] = row
        else:
            entries[pid] = (why, row)
    return entries, parents


def both(first, second):
    """The union of two looks; of a process in both, what is not known comes first, then the mark."""
    order = (DARK, CARRIES, SHARES)
    union = dict(first)
    for pid, entry in second.items():
        if pid not in union or order.index(entry[0]) < order.index(union[pid][0]):
            union[pid] = entry
    return union


def say(line):
    """One line on stdout, past the buffer; an answer that cannot be written is an error, not a yes."""
    data = (re.sub(r"[\0-\x1f\x7f]", "?", line) + "\n").encode("ascii", "backslashreplace")
    while data:
        data = data[os.write(1, data):]


def shown(row, names):
    """The entry of one process, with at most 160 characters of its command line: the part around the mark."""
    text = row.command or ""
    at = min([text.find(name) for name in names if name in text], default=0)
    start = max(0, min(at - 60, len(text) - 160))
    part = ("..." if start else "") + text[start:start + 160] + ("..." if len(text) > start + 160 else "")
    return "pid %d | group %d | %s" % (row.pid, row.group, part)


def left(argv):
    parser = Parser(prog="run_limited.py --left", allow_abbrev=False,
                    description="List what is left of a stopped run. Look at each entry, end the run's own by hand, list again. The "
                                "list is a help for the one who looks, no proof. No process of the run gets a signal (only its "
                                "own ps is ended, after 20 seconds).",
                    epilog="Exit code: 0 none left; 1 something is there; 2 a usage error, or a process list or an entry that is "
                           "not readable. A process that changed its title is not seen; a longer name that holds the mark is "
                           "listed too. The other limits stand at the top of the tool's file.")
    parser.add_argument("--left", action="store_true", required=True, help="the first argument: this form")
    parser.add_argument("--mark", action="append", required=True, metavar="<folder or id>",
                        help="a folder or an id that the command lines of this run hold")
    parser.add_argument("--group", action="append", type=group_number, metavar="<pgid>",
                        help="the process group of the run; its members are listed too")
    args = parser.parse_args(argv)
    for option, given in (("--mark", args.mark), ("--group", args.group)):
        if len(given or ()) > 1:
            raise Usage("%s is given twice; make one call for each" % option)
    mark, group = args.mark[0], args.group[0] if args.group else None
    names = mark_names(mark)
    entries, parents = look(names, group)
    time.sleep(LOOK)
    again, parents_again = look(names, group)
    entries, parents = both(entries, again), {**parents, **parents_again}
    for _, row in sorted(parents.items()):
        say("not counted: a parent of this call | " + shown(row, names))
    for _, (why, row) in sorted(entries.items()):
        say("left: %s | %s" % (why, shown(row, names)))
    where = "mark %s%s" % (mark, "" if group is None else ", group %d" % group)
    if not entries:
        say("none left: " + where)
        return 0
    dark = sum(why == DARK for why, _ in entries.values())
    say("%d left%s: %s" % (len(entries), ", %d of them not readable" % dark if dark else "", where))
    return 2 if dark else 1


def main_left(argv):
    try:
        return left(argv)
    except Usage as err:
        put("run_limited: usage error: %s" % err)
    except Unreadable as err:
        put("run_limited: the process list cannot be read, so it is not known what is left: %s" % err)
    except OSError as err:
        put("run_limited: the answer cannot be written: %s" % (err.strerror or "error"))
    return 2


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["--left"]:
        return main_left(argv)
    try:
        args, command = parse(argv)
        check_exit_file(args.exit_file)
        check_files(args.files)
        stdin_fd = open_stdin(args.stdin)
    except Usage as err:
        put("run_limited: usage error: %s" % err)
        return 2
    try:
        return run(args, command, stdin_fd)
    finally:
        os.close(stdin_fd)


if __name__ == "__main__":
    sys.exit(main())
