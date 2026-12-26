"""A private copy of the index for one read (spec 3.4, "Index snapshot"): git never gets the real one."""
import contextlib
import os
import tempfile

from kumite_walkthrough import Problem, gitrun


def _copy(source, target):
    """Copy the bytes and the time of `source`; no copy when there is no such file.

    The time counts: git looks into a file again when the file is not older than the index. With a
    later time on the copy, an edit made right after `git add` would read as unchanged."""
    try:
        with open(source, "rb") as src:
            data, st = src.read(), os.fstat(src.fileno())
    except FileNotFoundError:
        return
    with open(target, "xb") as dst:
        dst.write(data)
    os.utime(target, ns=(st.st_atime_ns, st.st_mtime_ns))


def _folder(top, source):
    """The folder to make the private one in: the temp folder, or that of the index when the temp folder is in
    the work tree, where git would list the copy as a new file. Compared as folders, for a path has many spellings."""
    temp = os.path.realpath(tempfile.gettempdir())
    tree, here = os.stat(top), temp
    while not os.path.samestat(os.stat(here), tree):
        if os.path.dirname(here) == here:
            return temp
        here = os.path.dirname(here)
    return os.path.dirname(source)


def _remove(folder):
    """Remove what we and git put there, then the folder; with anything else in it that fails, and the rest stays."""
    for name in os.listdir(folder):
        if name in ("index", "index.lock"):  # git leaves the second when it is ended while it writes the first
            os.unlink(os.path.join(folder, name))
    os.rmdir(folder)


@contextlib.contextmanager
def private_index(top):
    """Give the environment for git calls that read the index of the work tree `top`.

    GIT_INDEX_FILE names a copy in a new folder that only this user can open, where git does not list
    it. With no index in the repository it names no file, which git reads as an empty index. The folder goes at
    the end."""
    env = gitrun.git_env()
    source = os.path.join(top, gitrun.one_path(gitrun.run(top, ["rev-parse", "--git-path", "index"])))
    try:
        folder = tempfile.mkdtemp(prefix="kumite-index-", dir=_folder(top, source))  # made with mode 0700
    except OSError as err:
        raise Problem("cannot make a temp folder: %s" % gitrun.why(err))
    try:
        env["GIT_INDEX_FILE"] = os.path.join(folder, "index")
        try:
            _copy(source, env["GIT_INDEX_FILE"])
        except OSError as err:
            raise Problem("cannot copy the index: %s" % gitrun.why(err))
        yield env
    finally:
        done = False
        try:
            try:
                _remove(folder)
                done = True
            finally:  # a signal can come in the middle of it: then once more, for inside popup.signals() no second one comes
                if not done:
                    _remove(folder)
        except OSError as err:
            if not isinstance(err, FileNotFoundError):
                raise Problem("cannot remove the temp folder: %s" % gitrun.why(err))
            first = err.__context__  # the folder is gone, as it should be; what stopped the first try goes on when it was a signal
            if first is not None and not isinstance(first, OSError):
                raise first
