"""Read the tour file and write the output files (spec 3.1, 4.5, 4.7)."""
import collections
import errno
import os
import stat
import sys
import unicodedata

from kumite_walkthrough import Problem, gitrun, select, snapshot
from kumite_walkthrough.model import MAX_BYTES, shown
from kumite_walkthrough.term import said

# raw and path are what cover.check takes; path is None for standard input. stat: the file that was read.
Tour = collections.namedtuple("Tour", "raw path stat")
# A name after every link in it: its path, its lstat (None: no such file), the lstat of each folder
# above it with that folder's path, and whether the last part of the name was a link.
_Place = collections.namedtuple("_Place", "path stat above link")
LINKS = 40  # more links than this in one name are a loop


def _why(err):
    return said(getattr(err, "strerror", None) or err)  # no name: the message has it


def _flags(*names):
    return sum(getattr(os, n, 0) for n in names)


def read(name, repo):
    """The Tour of the file `name`, of standard input for "-", or for None of the one default tour of the
    work tree that holds `repo`. At most one byte over the size limit is read: model.load refuses that."""
    if name == "-":
        try:
            if sys.stdin is None:
                raise OSError(errno.EBADF, "it is closed")
            fd = sys.stdin.fileno()
            return Tour(_bytes(fd), None, os.fstat(fd))
        except (OSError, ValueError) as err:
            raise Problem("cannot read standard input: %s" % _why(err))
    path = select.find_tour(gitrun.top(repo)) if name is None else name
    try:
        _regular(os.stat(path))  # before the open: to open a device can act on it
        fd = os.open(path, os.O_RDONLY | _flags("O_NONBLOCK", "O_NOCTTY", "O_BINARY"))  # a pipe put there now: no wait
        try:
            st = os.fstat(fd)
            _regular(st)
            return Tour(_bytes(fd), path, st)
        finally:
            os.close(fd)
    except FileNotFoundError:
        raise Problem("no tour file at %s" % shown(path))
    except (OSError, ValueError) as err:  # ValueError: a NUL in the name
        raise Problem("cannot read %s: %s" % (shown(path), _why(err)))


def _regular(st):
    if stat.S_ISDIR(st.st_mode):
        raise OSError(errno.EISDIR, os.strerror(errno.EISDIR))
    if not stat.S_ISREG(st.st_mode):
        raise OSError(errno.EINVAL, "not a regular file")


def _bytes(fd):
    """Up to the limit and one byte more. A read that would block is an error, never a short tour."""
    parts, left = [], MAX_BYTES + 1
    while left:
        part = os.read(fd, left)
        if not part:
            break
        parts.append(part)
        left -= len(part)
    return b"".join(parts)


def _split(name):
    """(drive, rest) of a name. D:report.md is refused: only Windows knows which folder of drive D is meant."""
    drive, tail = os.path.splitdrive(name)
    if drive.endswith(":") and tail[:1] not in (os.sep, os.altsep):
        raise OSError(errno.EINVAL, "a drive needs a \\ after it")
    return drive, tail


def _walk(name):
    """The _Place of a name. Each part is asked for with lstat, as os.path.realpath does, but an error is
    raised (realpath hides it): only the last part may be missing."""
    _split(name)  # before the join, which drops a drive that is the current one
    drive, tail = _split(os.path.join(os.getcwd(), name))
    root = drive + os.sep
    above, rest, links, link = [(root, os.lstat(root))], _parts(tail), 0, False
    while rest:
        part = rest.pop()
        if part in ("", os.curdir):
            continue
        if part == os.pardir:
            above = above[:-1] or above
            continue
        if os.path.splitdrive(part)[0]:  # the join would go to that drive
            raise OSError(errno.EINVAL, "a drive can only come first")
        path = os.path.join(above[-1][0], part)
        try:
            st = os.lstat(path)
        except FileNotFoundError:
            if rest:
                raise
            return _Place(path, None, above, link)
        if stat.S_ISLNK(st.st_mode):
            links += 1
            if links > LINKS:
                raise OSError(errno.ELOOP, os.strerror(errno.ELOOP))
            link = link or not rest
            drive, tail = _split(os.readlink(path))
            if drive or tail.startswith(os.sep):
                root = (drive or os.path.splitdrive(path)[0]) + os.sep
                above = [(root, os.lstat(root))]
            rest += _parts(tail)
        elif stat.S_ISDIR(st.st_mode):
            above = above + [(path, st)]
        elif rest:
            raise OSError(errno.ENOTDIR, os.strerror(errno.ENOTDIR))
        else:
            return _Place(path, st, above, link)
    return _Place(above[-1][0], above[-1][1], above[:-1], link)


def _parts(tail):
    return (tail.replace(os.altsep, os.sep) if os.altsep else tail).split(os.sep)[::-1]


def _same(a, b):
    """Are two places one file (4.7)? Names that differ only by case or by the way an accent is written count as
    one, also when both files exist."""
    return bool(a.stat and b.stat and os.path.samestat(a.stat, b.stat)) or _fold(a.path) == _fold(b.path)


def _fold(path):
    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", path).casefold())


def write(top, source, tour, outs):
    """Write the outputs of a tour of the work tree `top`. source: the tour's; tour: what read() gave;
    outs: a list of (name, bytes), for --md and --html. Every name is checked before the first byte is
    written. An existing file is replaced as a whole and keeps its mode, but never on Windows: there a name can
    lead to another file than _walk found. A folder is never made."""
    places = []
    for name, _ in outs:
        place = _checked(top, source, tour, name)
        if any(_same(place, other) for other in places):
            raise Problem("--md and --html name the same file")
        places.append(place)
    temps = []
    try:
        for (name, data), place in zip(outs, places):
            _fill(temps, place, data)
        for (name, _), place in zip(outs, places):
            try:  # on Windows rename fails when the target exists; no look beforehand decides
                (os.rename if gitrun.WINDOWS else os.replace)(temps[0], place.path)
            except FileExistsError:
                raise Problem("%s exists already; choose another name or remove it yourself" % shown(name))
            del temps[0]
    except OSError as err:
        raise Problem("cannot write %s: %s" % (shown(name), _why(err)))
    finally:
        _remove(temps)


def _checked(top, source, tour, name):
    """The _Place of an output file that may be written, or a Problem."""
    def no(why):
        return Problem("cannot write %s: %s" % (shown(name), why))
    try:
        place = _walk(name)
    except (OSError, ValueError) as err:
        raise no(_why(err))
    if place.stat and os.path.samestat(place.stat, tour.stat) or tour.path is not None and _same(place, _look(_walk, tour.path)):
        raise Problem("refusing to overwrite the tour file: %s" % shown(name))
    if place.link:
        raise no("it is a symbolic link")
    if place.stat:
        try:
            _regular(place.stat)
        except OSError as err:
            raise no(_why(err))
        if not os.access(place.path, os.W_OK):  # os.replace does not ask
            raise no(said(os.strerror(errno.EACCES)))
    if _in_git(top, place):
        raise no("it is inside the git folder")
    if source == "worktree" and not _outside_or_ignored(top, place):
        raise Problem("%s is in the work tree and not ignored; it would make this tour stale" % shown(name))
    return place


def _look(how, path):
    try:
        return how(path)
    except (OSError, ValueError) as err:
        raise Problem("cannot read %s: %s" % (shown(path), _why(err)))


def _in_git(top, place):
    """Is it below the git folder of this work tree, or the one it shares with others, or named .git
    anywhere (another repository's folder, or the file .git of a linked work tree)?"""
    if any(part.casefold() == ".git" for part in place.path.split(os.sep)):
        return True
    for ask in ("--absolute-git-dir", "--git-common-dir"):
        git = _look(os.stat, os.path.join(top, gitrun.one_path(gitrun.run(top, ["rev-parse", ask]))))
        if any(os.path.samestat(git, st) for _, st in place.above):
            return True
    return False


def _outside_or_ignored(top, place):
    """False for a file that git would take into the diff of the work tree. A failure of git is a Problem."""
    mine = _look(os.stat, top)
    found = [path for path, st in place.above if os.path.samestat(st, mine)]
    if not found:
        return True
    name = os.path.join(os.curdir, os.path.relpath(place.path, found[0]))  # "./": no pathspec magic
    with snapshot.private_index(top) as env:
        try:
            gitrun.read_all(top, ["check-ignore", "-q", "--", name], env)
        except gitrun.GitExit as err:
            if err.silent == 1:  # the answer "no"; a failure has a reason or another status
                return False
            raise
    return True


def _fill(temps, place, data):
    """Write the bytes to a new file beside the output; its name is in `temps` from the moment it exists."""
    temp = os.path.join(place.above[-1][0], ".kumite-%s.tmp" % os.urandom(8).hex())
    mode = stat.S_IMODE(place.stat.st_mode) & 0o777 if place.stat else 0o666  # a new one: less the umask
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _flags("O_NOFOLLOW", "O_BINARY"), mode)
    temps.append(temp)
    with open(fd, "wb") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(fd)
    if place.stat:
        os.chmod(temp, mode)


def _remove(temps):
    left = []
    for temp in temps:
        try:
            os.unlink(temp)
        except OSError as err:
            left.append("%s: %s" % (shown(temp), _why(err)))
    if left:
        raise Problem("cannot remove the temporary file %s" % "; ".join(left))
