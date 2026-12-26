"""`view --popup`: the viewer in a tmux popup, and its exit code from there (spec 4.16).

The outer run starts the same command in a popup; the two meet in a temp folder. The inner run writes there: `started`
(its process id, first), `said` (what it has for standard error, which would vanish with the popup) and `status`
(its exit code, last). Neither the exit status of tmux nor its waiting for the popup is relied on."""
import argparse
import contextlib
import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time

from kumite_walkthrough import Problem, files, gitrun, model, select
from kumite_walkthrough.model import shown
from kumite_walkthrough.term import said

NEEDS = "--popup needs a tmux session and tmux 3.2 or later"
NO_RESULT = "popup ended without a result"
SIGNALS = [getattr(signal, name) for name in ("SIGINT", "SIGTERM", "SIGHUP") if hasattr(signal, name)]  # Windows has no SIGHUP
LOOK = 0.2  # seconds between two looks into the folder
TOOL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "walkthrough.py")
# A popup has the environment of the tmux server, not of the caller. These change what the viewer reads or shows; the
# inner run takes each from the caller, also that it is not set. (`-e` of tmux came after 3.2, and shows in `ps`.)
CALLERS = ("PATH", "HOME", "XDG_CONFIG_HOME", "TMPDIR", "NO_COLOR", "KUMITE_NO_MOTION", "KUMITE_NO_SPEECH") + gitrun.KEPT


def run(args, say, start_wait=5, end_wait=1):
    """The outer run: the exit code of the viewer in the popup. say: writes one line to standard error."""
    if os.name != "posix" or not os.environ.get("TMUX") or not _new_enough():
        raise Problem(NEEDS)
    top = gitrun.top(args.repo)
    name = select.find_tour(top) if args.file is None else args.file
    raw = files.read(name, args.repo).raw if name == "-" else None
    with signals(), _folder(top) as folder:
        if raw is not None:
            name = os.path.join(folder, "tour.json")
            _write(folder, "tour.json", raw)
        # the encodings too: `said` is printed out here, so a name must have the form that these streams need
        _write(folder, "caller", json.dumps([model._codes, {key: os.environ.get(key) for key in CALLERS}]).encode("ascii"))
        try:
            # -d is a format to tmux (`#{...}`), so no name from outside goes there; the inner run needs no folder
            _tmux(["display-popup", "-E", "-w", "90%", "-h", "90%", "-d", os.sep, shlex.join(_inner(args, name, top, folder))])
            return _wait(folder, start_wait, end_wait)
        finally:
            _hold()
            if not _end(folder, end_wait):
                for line in (_read(folder, "said") or "").splitlines():
                    say(line)


def _new_enough():
    done = _tmux(["-V"], stdout=subprocess.PIPE, timeout=10)
    found = re.search(rb"([0-9]+)\.([0-9]+)", done.stdout)
    return done.returncode == 0 and found is not None and (int(found.group(1)), int(found.group(2))) >= (3, 2)


def _tmux(args, stdout=subprocess.DEVNULL, timeout=None):
    try:
        return subprocess.run(["tmux"] + args, stdin=subprocess.DEVNULL, stdout=stdout, stderr=subprocess.DEVNULL, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        raise Problem(NEEDS)


def _inner(args, name, top, folder):
    """The command in the popup. join, not abspath: that would take `link/..` for the folder of the link."""
    flags = [flag for flag, on in (("--plain", args.plain), ("--auto", args.auto), ("--no-color", args.no_color),
                              ("--speak", args.speak), ("--no-speak", args.no_speak)) if on]
    words = [sys.executable, TOOL, "view", os.path.join(os.getcwd(), name), "--repo", top] + flags + [
        "--auto-seconds", str(args.auto_seconds), "--status-dir", folder]
    for word in words:
        if "\\" in word:  # tmux takes the user's shell, and in fish \' does not end a quoted text
            raise Problem("--popup cannot name %s: some shells read a backslash in quotes in their own way" % shown(word))
    return words


class Ended(KeyboardInterrupt):
    """SIGTERM or SIGHUP. Like Ctrl-C, but it never counts as a way to leave the viewer: the run was cut off."""


def _late(number, frame):
    """Does nothing. Not SIG_IGN: for a signal that has just come Python would then print a traceback."""


def _hold():
    """From here on these signals stop nothing: for the way out."""
    for n in SIGNALS:
        if signal.getsignal(n) is _stop:
            signal.signal(n, _late)


def _stop(number, frame):
    _hold()  # tmux sends SIGTERM to a popup and SIGHUP follows: a second signal must not cut the way out short
    raise KeyboardInterrupt if number == signal.SIGINT else Ended


@contextlib.contextmanager
def signals():
    """SIGTERM and SIGHUP end the run as Ctrl-C does, so that nothing of it is left behind. One that was ignored
    before stays ignored. Inside another signals() this changes nothing."""
    old = {n: signal.getsignal(n) for n in SIGNALS}
    old = {n: how for n, how in old.items() if how not in (signal.SIG_IGN, None, _stop, _late)}
    try:
        for n in old:
            signal.signal(n, _stop)
        yield
    finally:
        for n, how in old.items():
            signal.signal(n, how)


@contextlib.contextmanager
def _folder(top):
    try:
        folder = tempfile.mkdtemp(prefix="kumite-popup-")  # made with mode 0700
    except OSError as err:
        raise Problem("cannot make a temp folder: " + said(err.strerror) + (": " + shown(err.filename) if err.filename else ""))
    try:
        if not files._outside_or_ignored(top, files._look(files._walk, os.path.join(folder, "started"))):
            raise Problem("the temp folder %s is in the work tree and not ignored; set TMPDIR to another one" % shown(folder))
        yield folder
    finally:
        try:
            shutil.rmtree(folder)
        except OSError as err:
            raise Problem("cannot remove the temp folder %s: %s" % (shown(folder), said(err.strerror)))


def _write(folder, name, data):
    """A file with mode 0600 that is whole from the moment it has its name."""
    path = os.path.join(folder, name)
    try:
        with open(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
            out.write(data)
        os.replace(path + ".new", path)
    except OSError as err:
        raise Problem("cannot write %s: %s" % (shown(path), said(err.strerror)))


def _read(folder, name):
    """The text of a file of the inner run, None when it is not there (yet)."""
    path = os.path.join(folder, name)
    try:
        with open(path, encoding="utf-8", errors="replace") as text:
            return text.read()
    except FileNotFoundError:
        return None
    except OSError as err:
        raise Problem("cannot read %s: %s" % (shown(path), said(err.strerror)))


def _wait(folder, start_wait, end_wait):
    """The number in `status`. A popup that never started, or a viewer that is gone without a status, is a Problem;
    while the viewer lives there is no limit."""
    since, seen = time.monotonic(), False
    while True:
        status, pid = _read(folder, "status"), _read(folder, "started")
        if status is not None:
            return int(status)
        if pid is not None and (_alive(int(pid)) or not seen):
            since, seen = time.monotonic(), True
        if time.monotonic() - since >= (end_wait if seen else start_wait):
            raise Problem(NO_RESULT)
        time.sleep(LOOK)


def _alive(pid, number=0):
    """Send the signal; False when there is no such process, or the number is now one of another user."""
    try:
        os.kill(pid, number)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def _end(folder, wait):
    """End a viewer that has no status yet (the outer run was interrupted); its popup closes with it. True when
    there was one."""
    pid = _read(folder, "started")
    if pid is None or _read(folder, "status") is not None or not _alive(int(pid)):
        return False
    for number in (signal.SIGINT, signal.SIGKILL):  # after the first it still removes its own temp files
        until = time.monotonic() + wait
        while _alive(int(pid), number) and time.monotonic() < until:
            number = 0
            time.sleep(LOOK / 4)
    return True


def _made(folder):
    """Whether this is a folder as run() makes it, not used yet: report() replaces files in it."""
    if os.name != "posix" or os.path.basename(folder) in ("", ".", ".."):  # after `link/` lstat would follow the link
        return False
    try:
        own, caller = os.lstat(folder), os.lstat(os.path.join(folder, "caller"))
        names = {name.casefold() for name in os.listdir(folder)}  # to some file systems `Said` is `said`
    except OSError:
        return False
    return (stat.S_ISDIR(own.st_mode) and own.st_uid == os.geteuid() and stat.S_ISREG(caller.st_mode)
            and names.isdisjoint(("started", "said", "status")))


def report(folder, coded, show):
    """The inner run: show() with the caller's environment; coded(work) gives the exit code of work, whatever happens,
    also when the popup is closed from outside."""
    def work():
        to = os.open(os.path.join(folder, "said"), os.O_WRONLY | os.O_APPEND)
        os.dup2(to, 2)
        os.close(to)
        if sys.stderr is not None:
            sys.stderr.reconfigure(encoding="utf-8")  # as _read takes it, whatever the server's settings are
        codes, environ = json.loads(_read(folder, "caller"))
        for key, value in environ.items():
            os.environ.pop(key, None)
            if value is not None:
                os.environ[key] = value
        with model.writing_to(*[argparse.Namespace(encoding=code) for code in codes]):
            return show()
    if not _made(folder):
        raise Problem("%s is not a new folder of view --popup" % shown(folder))
    with signals():
        _write(folder, "started", b"%d" % os.getpid())
        _write(folder, "said", b"")
        code = coded(work)
        _hold()
        _write(folder, "status", b"%d" % code)
    return code
