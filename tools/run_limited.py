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
KILL the tool waits at most 5 more seconds for the group to be gone.

Exit code: 124 at the limit; 128 plus the signal number when the tool got a signal; else the
command's own code (128 plus the signal number when a signal ended it); 127 when the command
cannot be started; 2 for a usage error, a --stdin file that cannot be opened, or an exit file
that cannot be written, with one line on stderr. In the first two of these nothing is started.

--exit-file: after the whole group has ended, and only then, the exit code goes there as
digits and a line feed, through a temp file in the same folder and a rename. A file that
already exists is a usage error, so that an old one never looks like this run's.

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
import time

GRACE = 10                 # seconds between TERM and KILL
AFTER_KILL = 5             # seconds to wait for the group to be gone after KILL
TICK = 0.02
SIGNALS = (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)


class Usage(Exception):
    """A usage error: exit 2, nothing started."""


class Parser(argparse.ArgumentParser):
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
    try:
        fd = os.open(path or os.devnull, os.O_RDONLY | getattr(os, "O_NOCTTY", 0))
    except OSError as err:
        raise Usage("cannot open the --stdin file: %s" % (err.strerror or "error"))
    if stat.S_ISDIR(os.fstat(fd).st_mode):
        os.close(fd)
        raise Usage("the --stdin file is a folder")
    return fd


def check_exit_file(path):
    if path is None:
        return
    if os.path.lexists(path):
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
    try:
        sys.stderr.write(text + "\n")
        sys.stderr.flush()
    except (OSError, ValueError):
        pass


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
    if gone(proc, pgid):
        return
    send(pgid, signal.SIGTERM)
    if wait_gone(proc, pgid, GRACE):
        return
    send(pgid, signal.SIGKILL)
    wait_gone(proc, pgid, AFTER_KILL)


def write_exit(path, code):
    handle, temp = tempfile.mkstemp(prefix=".run_limited.", dir=os.path.dirname(path) or ".")
    try:
        with os.fdopen(handle, "w") as out:
            out.write("%d\n" % code)
        os.rename(temp, path)
    except BaseException:
        try:
            os.unlink(temp)
        except OSError:
            pass
        raise


def finish(args, code):
    if args.exit_file is not None:
        try:
            write_exit(args.exit_file, code)
        except OSError as err:
            put("run_limited: cannot write the exit file: %s" % (err.strerror or "error"))
            return 2
    return code


def lowered(files):
    def apply():
        resource.setrlimit(resource.RLIMIT_NOFILE, (files, files))
    return apply


def run(args, command, stdin_fd):
    seen = []

    def note(number_, frame):
        seen.append(number_)

    old = [(item, signal.signal(item, note)) for item in SIGNALS]
    try:
        try:
            proc = subprocess.Popen(command, stdin=stdin_fd, start_new_session=True,
                                    preexec_fn=lowered(args.files) if args.files else None)
        except (OSError, ValueError, subprocess.SubprocessError) as err:
            put("run_limited: cannot start the command: %s" % (getattr(err, "strerror", None) or type(err).__name__))
            return finish(args, 127)
        pgid = proc.pid
        put("process group %d" % pgid)
        deadline = time.monotonic() + args.minutes * 60
        while True:
            status = proc.poll()
            if status is not None:
                code = 128 - status if status < 0 else status
                break
            if seen:
                code = 128 + seen[0]
                break
            if time.monotonic() >= deadline:
                code = 124
                break
            time.sleep(TICK)
        end_group(proc, pgid)
        return finish(args, code)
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
