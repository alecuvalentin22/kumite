"""A private copy of the index for one read (spec 3.4, "Index snapshot"): git never gets the real one."""
import contextlib
import os
import shutil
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
        try:
            try:
                shutil.rmtree(folder)
            finally:  # a signal can come in the middle of it: then once more, for inside popup.signals() no second one comes
                if os.path.basename(folder) in os.listdir(os.path.dirname(folder)):
                    shutil.rmtree(folder)
        except OSError as err:
            raise Problem("cannot remove the temp folder: %s" % gitrun.why(err))
