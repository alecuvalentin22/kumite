"""Run git the pinned way (spec 3.3, 3.4): the top folder, the environment, names to ids, the range text."""
import contextlib
import hashlib
import os
import re
import signal
import subprocess
import threading

from kumite_walkthrough import Problem, diff
from kumite_walkthrough.model import shown
from kumite_walkthrough.term import said

# The variables of git that are passed on: which files of settings and attributes git reads, and where its own
# programs are. Every other GIT_ variable goes: those that name a repository, an index or an object store (3.4), and
# those that give settings, change the search for the top folder, or write a trace.
KEPT = ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM", "GIT_ATTR_NOSYSTEM",
        "GIT_EXEC_PATH")
# Set for every call: no lock on the index; objects as they are stored, with no stand-in and no other
# parents; no fetch of a missing object. The empty protocol list stops every transport, also in a git
# that is too old to know GIT_NO_LAZY_FETCH. No trace file that the user's settings ask for (trace2.*Target).
FIXED = {"GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C", "GIT_NO_REPLACE_OBJECTS": "1", "GIT_GRAFT_FILE": os.devnull,
         "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": "", "GIT_TERMINAL_PROMPT": "0",
         "GIT_TRACE2": "0", "GIT_TRACE2_EVENT": "0", "GIT_TRACE2_PERF": "0"}
# For every call: no pager, no fsmonitor and no hook. A clean filter that the settings define does run when git reads
# the work tree, as in `git diff`: without it each file under such a filter would show a false change.
PINS = ["--no-pager", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=" + os.devnull]
WINDOWS = os.name == "nt"
TIMEOUT = 600  # seconds for one call
WAIT = 2  # seconds for the end of a git that was killed
SIGNALS = [getattr(signal, name) for name in ("SIGINT", "SIGTERM", "SIGHUP") if hasattr(signal, name)]  # Windows has no SIGHUP
# The diff command of 3.4 up to the revisions; callers add them and the `--`.
# With core.safecrlf git would complain about line ends it only might change one day.
DIFF = ["-c", "core.quotepath=off", "-c", "core.safecrlf=false", "-c", "core.bigFileThreshold=512m",
        "-c", "diff.suppressBlankEmpty=false", "-c", "diff.noprefix=false", "-c", "diff.mnemonicPrefix=false",
        "-c", "diff.relative=false", "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames",
        "--diff-algorithm=myers", "--no-indent-heuristic", "--full-index", "--src-prefix=a/",
        "--dst-prefix=b/", "--ignore-submodules=none", "--submodule=short", "--inter-hunk-context=0",
        "-U3", "-O" + os.devnull]
_ID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
_WHO = {"NAME": "Kumite Test", "EMAIL": "kumite-test", "DATE": "2026-01-01T00:00:00+0000"}


class GitExit(Problem):
    """Git ran and ended by itself with an exit status that is not 0. Every other failure (no git, a
    signal, a time-out) is a plain Problem, so that it is never read as an answer of git.
    `silent` is the exit status when git gave no reason on stderr, else None."""

    def __init__(self, message, silent=None):
        super().__init__(message)
        self.silent = silent


def git_env(environ=None):
    """The user's environment for a read: the variables of git cut down to KEPT, then FIXED set."""
    src = os.environ if environ is None else environ
    out = {k: v for k, v in src.items() if not k.upper().startswith("GIT_") or k.upper() in KEPT}
    out.update(FIXED)
    return out


def clean_env(home, environ=None):
    """An environment made from nothing (4.18): PATH from the caller, every user file out of reach."""
    src = os.environ if environ is None else environ
    out = {k: src[k] for k in ("PATH", "SYSTEMROOT") if k in src}
    out.update(HOME=home, USERPROFILE=home, XDG_CONFIG_HOME=home, GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_SYSTEM=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1", TZ="UTC")
    for who in ("AUTHOR", "COMMITTER"):
        out.update({"GIT_%s_%s" % (who, k): v for k, v in _WHO.items()})
    return out


def why(err):
    """What an exception says, for a message: its text, and the file it names. str(err) would hold that name raw."""
    text, name = said(getattr(err, "strerror", None) or err), getattr(err, "filename", None)
    return "%s: %s" % (text, shown(os.fsdecode(name))) if isinstance(name, (str, bytes)) else text


@contextlib.contextmanager
def _blocked():
    """SIGNALS wait until the end of the block. Start no process in it: that one would have them blocked for good."""
    was = signal.pthread_sigmask(signal.SIG_BLOCK, ())
    try:
        signal.pthread_sigmask(signal.SIG_BLOCK, SIGNALS)
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, was)


def _put_back(old, note):
    """Set the handlers in `old` where `note` still is. _blocked() is for this thread alone: a signal that another
    thread takes can make a handler that is back raise in here. The others are then set before that goes on."""
    try:
        for n, how in old.items():
            if signal.getsignal(n) is note:
                signal.signal(n, how)
    finally:
        if any(signal.getsignal(n) is note for n in old):
            _put_back(old, note)


@contextlib.contextmanager
def starting():
    """For the start of a process, inside the `try` that ends it: a handler that raises before the caller knows the
    process would leave it running. So SIGNALS are only noted here. At the end of the block, once every handler is back,
    those of the noted signals are called in the order the signals came; the first that raises ends it, so a later one
    is not called. Not noted are a signal without a handler in Python, one whose handler has `only_notes` (it never
    raises, and it sees the order itself), and one outside SIGNALS, such as SIGQUIT: its handler can run before that of
    a noted one. The process gets the signals as without this block: no program takes over a handler, and nothing is
    blocked. Outside the main thread Python runs no handler, so there, and on Windows, this does nothing."""
    if WINDOWS or threading.current_thread() is not threading.main_thread():
        yield
        return
    noted, old = [], {}

    def note(*what):
        noted.append(what)
    try:
        with _blocked():
            for n in SIGNALS:
                how = signal.getsignal(n)
                if callable(how) and not getattr(how, "only_notes", False):  # callable: not SIG_IGN, SIG_DFL or None
                    old[n] = how
                    signal.signal(n, note)
        yield
    finally:
        try:
            with _blocked():  # so that each handler is back before one of them raises
                _put_back(old, note)
        finally:  # not in _blocked(): a handler may start a process
            for what in noted:
                old[what[0]](*what)


def _end(child):
    """Kill git and, but for Windows, all it started that is still in its process group, and reap it. The pipes
    are closed and not read to their end: a process that left the group could still hold them."""
    try:
        if WINDOWS:
            child.kill()
        else:
            os.killpg(child.pid, signal.SIGKILL)
    except OSError:
        pass  # nothing is left, or on macOS only ended processes that wait to be reaped
    try:
        child.wait(WAIT)
    except subprocess.TimeoutExpired:
        pass  # the caller raises in any case
    finally:
        for pipe in () if WINDOWS else (child.stdin, child.stdout, child.stderr):  # there the threads that read close them
            if pipe:
                pipe.close()


def _call(folder, args, env, stdin):
    """One git call: an argument list, no shell, in `folder`. Returns (stdout, stderr) bytes."""
    child = None
    try:
        try:
            with starting():
                child = subprocess.Popen(["git"] + PINS + list(args), cwd=folder, env=git_env() if env is None else env,
                                         stdin=subprocess.DEVNULL if stdin is None else subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=not WINDOWS)
            out, err = child.communicate(stdin, TIMEOUT)
        except BaseException:  # Ctrl-C too: git is in a group of its own, so the terminal does not reach it
            if child is not None:
                _end(child)
            raise
    except subprocess.TimeoutExpired:
        raise Problem("git failed: no answer after %s seconds" % TIMEOUT)
    except (OSError, ValueError) as err:  # ValueError: a NUL in an argument
        raise Problem("git failed: %s" % why(err))
    code = child.returncode
    if code < 0:
        raise Problem("git failed: stopped by signal %d" % -code)
    if code:
        first = _first(err)
        raise GitExit(_failed(err, first, code), None if first else code)
    return out, err


def _first(stderr):
    """The first line of a complaint, or "": git's hints are advice (GIT_GRAFT_FILE brings one), no complaint."""
    lines = stderr.decode("utf-8", "replace").strip().split("\n")
    return next((ln for ln in lines if ln.strip() and not ln.startswith("hint:")), "")


def _failed(stderr, line, code=0):
    """The message for a failure of git: `line` of its standard error, or the exit status when there is none. When a
    secret is anywhere in that text, no line of it: what marks the secret can stand in another line than its value."""
    if "***" in said(stderr.decode("utf-8", "replace")):
        return "git failed: exit status %d; its message is not shown, it may hold a secret" % code
    return "git failed: " + (said(line) if line else "exit status %d" % code)


def run(folder, args, env=None, stdin=None):
    """One git call in `folder`, the top folder for all but the first. Returns stdout bytes."""
    return _call(folder, args, env, stdin)[0]


def read_all(folder, args, env=None):
    """run() for a listing: a complaint of git (a folder it may not open) is a Problem, for the list is
    then not whole, though git ends with 0."""
    out, err = _call(folder, args, env, None)
    if _first(err):
        raise Problem(_failed(err, _first(err)))
    return out


# A complaint of git itself. A filter writes to the same stderr, and git goes on in the line it left open.
# No complaint: git never reads an attributes file through a link, and says so for one behind a link to itself;
# and it says of a pattern with a ! in such a file that it has no meaning.
_COMPLAINT = re.compile(rb"(?m)^(?!warning: unable to access '(?!/)[^\n]*\.gitattributes': Too many levels of symbolic links$"
                        rb"|warning: Negative patterns are ignored in git attributes$)"
                        rb"(?:error|warning|fatal):[^\n]*|error: [^\n]*external filter[^\n]*")


def read_diff(folder, args, env=None):
    """run() for a diff or a blob: a complaint of git (a filter that failed) is a Problem, for the bytes are
    then not what they should be, though git ends with 0. The chatter of a filter that worked is none."""
    out, err = _call(folder, args, env, None)
    found = _COMPLAINT.search(err.replace(b"\r", b"\n"))
    if found:
        raise Problem(_failed(err, found.group().decode("utf-8", "replace")))
    return out


def one_path(out):
    """The path git printed on one line: only the line end is cut, a name may end in a space."""
    return os.fsdecode(out[:-1] if out.endswith(b"\n") else out)


def top(repo):
    """The top folder of the work tree that holds `repo` (4.1)."""
    try:
        out = one_path(run(repo, ["rev-parse", "--show-toplevel"]))
    except GitExit:
        out = ""
    if not out:
        raise Problem("not a git work tree: %s" % shown(repo))
    return os.path.normpath(out)


def resolve(folder, name):
    """A branch, tag or short id to the full id of a commit (3.3). Called once per name."""
    out = run(folder, ["rev-parse", "--verify", "--end-of-options", name + "^{commit}"])
    oid = out.decode("utf-8", "replace").strip()
    if not _ID.fullmatch(oid):
        raise Problem("git failed: no full commit id for %s" % shown(name))
    return oid


def is_commit(folder, oid):
    """True when this full id names a commit object (3.3, check side), False when it names nothing or
    another kind. An object git cannot read is a Problem: git calls it missing too, but complains."""
    if not _ID.fullmatch(oid):
        return False
    out, err = _call(folder, ["cat-file", "--batch-check=%(objectname) %(objecttype)"], None,
                     oid.encode("ascii") + b"\n")
    words = out.decode("utf-8", "replace").split()
    if words == [oid, "commit"]:
        return True
    if words == [oid, "missing"] and _first(err):
        raise Problem(_failed(err, _first(err)))
    if len(words) != 2:
        raise Problem("git failed: no clear answer about the object %s" % shown(oid))
    return False


def pin(text, new_side):
    """The binary pin (3.4): after each binary file block add `kumite-content-sha256 <hex or ->`.
    new_side(path bytes) gives the new-side bytes; a removal is `-`."""
    out = []
    for seg in re.split(rb"(?m)^(?=diff --git )", text):
        if b"\nBinary files " in seg:  # no line of a hunk starts so
            block, = diff._blocks(seg)
            file, _ = block.check()
            value = "-" if file == "deleted" else hashlib.sha256(new_side(block.path())).hexdigest()
            seg += b"kumite-content-sha256 " + value.encode("ascii") + b"\n"
        out.append(seg)
    return b"".join(out)


def objects_diff(folder, revs, tree=None, env=None):
    """Raw diff text of two stored states (range, staged): `revs` as in 3.4, without the `--`.

    No work tree file has a part in it, so the user's own attributes file has none either. `tree` names
    the commit whose attribute files count; None leaves them to the work tree."""
    env = dict(git_env() if env is None else env, GIT_ATTR_NOSYSTEM="1")
    if tree is not None:
        env["GIT_ATTR_SOURCE"] = tree  # git 2.41 and later; an older one reads the work tree's
    return read_diff(folder, ["-c", "core.attributesFile=" + os.devnull] + DIFF + list(revs) + ["--"], env)


def range_text(folder, base, head):
    """The canonical text of the diff between two commit ids (3.4)."""
    raw = objects_diff(folder, [base, head], head)
    return diff.canonical(pin(raw, lambda p: read_diff(folder, ["cat-file", "blob", head + ":" + os.fsdecode(p)])))
