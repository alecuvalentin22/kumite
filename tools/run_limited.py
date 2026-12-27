#!/usr/bin/env python3
"""Run one command with a time limit and an empty stdin, and end everything it started.

  run_limited.py --minutes <n> [--files <n>] [--stdin <file>] [--exit-file <file>]
                 -- <command> [<argument> ...]
  run_limited.py --left --mark <folder or id>... [--group <pgid>] [--end <pid>,<pid>]      what is left of a stopped run

Standard library only, Python 3.9, macOS and Linux. The command sees the file named by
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

--left (the first argument) starts nothing. It lists what `ps` shows of a run: each process whose
command line holds a --mark as a whole name (`run-7` is not in `run-71`), and each process of
--group while one that holds a mark is in it, since a group number can belong to others later.
It ends nothing by itself: an
editor or an agent that names the folder in its command line holds the mark too. So list first, then
name what to end. --end takes process ids from that list. A new look comes before each signal, and
one gets TERM, after 10 seconds KILL, for at most 5 seconds, only if it still carries the mark then,
belongs to this user and is not the tool or one of its parents. Then it looks again. Printed on
stdout: `ending:` and `gone:` for the named ones, `not there:` for one that ended before, `left:` what
carries the mark or was named and is still there, with the reason, and `none left: ...` or `<n> left`.
A process of --group with nothing in it that holds a mark is left too, and never ended. The tool and
its parents count only when they are named, and a zombie never (it has ended). A --mark is a folder
(absolute, not one that holds the home or the temp folder, nor one of another user) or an id (8
characters or more, one a digit), in printable ASCII without a backslash. Exit code: 0 none left;
1 something is there; 2 a usage error, or a process list that cannot be read, then it is not known
what is left.
Not seen: a process outside the group that names no mark (a folder it only works in, a relative
path), one on another machine or in a container, and one that `ps` does not show to this user.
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
LOOK = 0.2                 # seconds between two looks at the process list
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

Row = namedtuple("Row", "pid parent group user state start command")
# macOS shows the user `nobody` as -2
ROW = re.compile(r"\s*([0-9]+)\s+([0-9]+)\s+([0-9]+)\s+(-?[0-9]+)\s+(\S+)\s+([A-Z][a-z]{2} +[A-Z][a-z]{2} +[0-9]+ [0-9:]{8} [0-9]{4})(?:\s(.*))?")


def group_number(text):
    if not re.fullmatch(r"[1-9][0-9]{0,9}", text) or int(text) < 2:
        raise argparse.ArgumentTypeError("not the number of a process group")
    return int(text)


def process_ids(text):
    if not re.fullmatch(r"[1-9][0-9]{0,9}(?:,[1-9][0-9]{0,9})*", text):
        raise argparse.ArgumentTypeError("not process ids with a comma between them")
    return {int(pid) for pid in text.split(",")}


def mark_pattern(text):
    """The pattern that finds one --mark in a command line, or a usage error for a mark that others can hold too."""
    if not re.fullmatch(r"[!-\[\]-~](?:[ -\[\]-~]*[!-\[\]-~])?", text):
        raise Usage("a --mark is printable ASCII without a backslash or a space at its ends")
    if "/" not in text:
        if len(text) < 8 or not re.search("[0-9]", text):
            raise Usage("a --mark that is an id has 8 characters or more, one of them a digit")
        return r"(?<![A-Za-z0-9_-])%s(?![A-Za-z0-9_-]|\.[0-9])" % re.escape(text)
    folder = text.rstrip("/")
    if not text.startswith("/") or not folder or os.path.normpath(folder) != folder:
        raise Usage("a --mark that is a folder is an absolute path with no `.`, `..` or empty part")
    real = os.path.realpath(folder)
    for wide in (os.path.expanduser("~"), tempfile.gettempdir()):
        if (os.path.realpath(wide) + "/").startswith(real.rstrip("/") + "/"):
            raise Usage("the --mark folder holds the home or the temp folder: other programs name it too")
    try:
        foreign = os.stat(real).st_uid != os.getuid()
    except FileNotFoundError:              # removed already: its name is still in the command lines
        foreign = False
    except OSError as err:
        raise Usage("the --mark folder cannot be looked up: %s" % (err.strerror or "error"))
    if foreign:
        raise Usage("the --mark folder belongs to another user")
    names = {folder, real}
    names |= {name[len("/private"):] for name in names if re.match("/private/(?:tmp|var)/", name)}      # macOS
    return r"(?<![A-Za-z0-9_.~+@-])(?:%s)(?![A-Za-z0-9_.~+@-])" % "|".join(re.escape(name) for name in sorted(names))


def process_list():
    """{pid: Row} of every process that `ps` shows. A line that cannot be read makes the whole list unreadable."""
    command = ["ps", "-A", "-ww"]
    for name in ("pid", "ppid", "pgid", "uid", "stat", "lstart", "command"):
        command += ["-o", name + "="]
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=20, env=dict(os.environ, LC_ALL="C"))
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        raise Unreadable("ps: %s" % (getattr(err, "strerror", None) or type(err).__name__))
    if done.returncode:
        raise Unreadable("ps ended with %d" % done.returncode)
    rows = {}
    for line in done.stdout.decode("ascii", "backslashreplace").split("\n"):
        found = ROW.fullmatch(line)
        if found:
            pid, parent, group, user, state, start, text = found.groups()
            try:
                start = time.mktime(time.strptime(start, "%a %b %d %H:%M:%S %Y"))
            except (ValueError, OverflowError):
                raise Unreadable("ps shows a start time that is none")
            rows[int(pid)] = Row(int(pid), int(parent), int(group), int(user), state, start, (text or "").strip())
        elif line.strip():
            raise Unreadable("ps shows a line in another form")
    if os.getpid() not in rows:
        raise Unreadable("ps does not show the tool itself")
    return rows


def look(pattern, group, known):
    """One look: (every process that has not ended, the pids of the tool and its parents, the pids that carry the mark, the
    pids in the group while nothing there holds one). `known` holds what carried it at an earlier look: such a process
    still does under another command line, and shows whose the group is."""
    rows, callers, pid = process_list(), set(), os.getpid()
    while pid in rows and pid not in callers:
        callers.add(pid)
        pid = rows[pid].parent
    if group in {rows[pid].group for pid in callers}:
        raise Usage("the call comes from inside --group %d" % group)
    alive = {row.pid: row for row in rows.values() if not row.state.startswith("Z")}
    live = [row for row in alive.values() if row.pid > 1 and row.pid not in callers]
    # the start time on Linux can differ by a second between two looks
    sure = {row.pid for row in live if pattern.search(row.command) or row.pid in known
            and known[row.pid].group == row.group and abs(known[row.pid].start - row.start) <= 2}
    if any(row.group == group for row in live if row.pid in sure):
        sure |= {row.pid for row in live if row.group == group}
    return alive, callers, sure, {row.pid for row in live if row.group == group} - sure


def say(line):
    """One line on stdout, past the buffer; an answer that cannot be written is an error, not a yes."""
    data = (line + "\n").encode("ascii", "backslashreplace")
    while data:
        data = data[os.write(1, data):]


def shown(row):
    return "pid %d | group %d | %.160s" % (row.pid, row.group, row.command)


def left(argv):
    parser = Parser(prog="run_limited.py --left", allow_abbrev=False,
                    description="List what is left of a stopped run; --end ends the ones of that list that it names.",
                    epilog="Exit code: 0 none left; 1 something is there; 2 a usage error, or a process list that cannot "
                           "be read. List first, then name what to end. The limits stand at the top of the tool's file.")
    parser.add_argument("--left", action="store_true", required=True, help="the first argument: this form")
    parser.add_argument("--mark", action="append", required=True, metavar="<folder or id>",
                        help="a folder or an id that only the command lines of this run hold; repeatable")
    parser.add_argument("--group", type=group_number, metavar="<pgid>", help="the process group of the run")
    parser.add_argument("--end", type=process_ids, default=set(), metavar="<pid>,<pid>",
                        help="end these processes of the list, each only while it carries the mark; then look again")
    args = parser.parse_args(argv)
    pattern = re.compile("|".join(mark_pattern(text) for text in args.mark))
    known, told, refused, idle, start = {}, {}, {}, 0, time.monotonic()
    while True:
        alive, callers, sure, unsure = look(pattern, args.group, known)
        known.update({pid: alive[pid] for pid in sure})
        targets = [alive[pid] for pid in sorted(sure & args.end) if alive[pid].user == os.getuid()]
        idle = 0 if targets else idle + 1
        spent = time.monotonic() - start
        if idle == 2 or targets and spent >= GRACE + AFTER_KILL:
            break
        for row in targets:
            number_ = signal.SIGKILL if spent >= GRACE else signal.SIGTERM
            if row.pid not in told:
                say("ending: " + shown(row))
            if told.get(row.pid) != number_:
                told[row.pid] = number_
                try:
                    os.kill(row.pid, number_)
                except ProcessLookupError:
                    pass
                except OSError as err:
                    refused[row.pid] = "no signal can be sent: %s" % (err.strerror or "error")
        time.sleep(LOOK)
    for word, pids in (("gone", set(told) - set(alive)), ("not there", args.end - set(told) - set(alive))):
        if pids:
            say("%s: %s" % (word, ", ".join("pid %d" % pid for pid in sorted(pids))))
    count = 0
    for pid in sorted(sure | unsure | args.end & set(alive)):
        named = pid in args.end
        why = ("not ended, it is this call or one of its parents" if pid in callers else
               "in the group, but nothing there holds a mark" if pid in unsure else
               "not ended, it does not carry the mark" if pid not in sure else
               "carries the mark" if not named else
               "not ended, it belongs to another user" if alive[pid].user != os.getuid() else
               refused.get(pid, "still there after KILL"))
        say("left: %s | %s" % (why, shown(alive[pid])))
        count += 1
    where = "mark %s%s" % (", ".join(args.mark), "" if args.group is None else ", group %d" % args.group)
    say("%d left: %s" % (count, where) if count else "none left: " + where)
    return 1 if count else 0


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
