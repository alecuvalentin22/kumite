#!/usr/bin/env python3
"""Run one command with a time limit and an empty stdin, and end everything it started.

  run_limited.py --minutes <n> [--files <n>] [--stdin <file>] [--exit-file <file>]
                 -- <command> [<argument> ...]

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
not ended; and KILL sent to the tool itself ends it with nothing done to the group.
"""
import argparse
import math
import os
import resource
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time

GRACE = 10                 # seconds between TERM and KILL
AFTER_KILL = 5             # seconds to wait for the group to be gone after KILL
PUT_WAIT = 0.5             # seconds a line may wait for room in a full stderr before the tool goes on
TICK = 0.02
SIGNALS = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)


class Usage(Exception):
    """A usage error: exit 2, nothing started."""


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
                          "[--exit-file <file>] -- <command> [<argument> ...]")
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


def main(argv=None):
    try:
        args, command = parse(sys.argv[1:] if argv is None else list(argv))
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
