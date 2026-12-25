"""`demo`: a small repo of our own in a temp folder, with a tour of its last commit, shown and then removed (spec 4.18)."""
import argparse
import contextlib
import json
import os
import shutil
import signal
import stat
import tempfile
from collections import namedtuple

from kumite_walkthrough import Problem, cover, gitrun, popup, select, sources
from kumite_walkthrough.model import shown

BY_HANDLE = os.name == "posix"  # a folder can be opened, and what is in it removed by that handle, not by its name
# For every call of the build. No upkeep: git would do it in the background, and still write while the folder is removed.
PINS = ["-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", "-c", "core.fileMode=false", "-c", "gc.auto=0", "-c", "maintenance.auto=false"]

SETTINGS = '''"""The settings of a small web service, from a JSON file."""
import json
import os

DEFAULTS = {"host": "localhost", "port": 8000}
FILE = "settings.json"


def read(folder):
    """What the file in this folder says; nothing when there is no file."""
    path = os.path.join(folder, FILE)
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as text:
        return json.load(text)


def load(folder):
    """All settings, each with a value."""
    found = dict(DEFAULTS)
    found.update(read(folder))
    return found
'''
TESTS = '''import json
import os
import tempfile
import unittest
from unittest import mock

import settings


class SettingsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = temp.name
        clean = mock.patch.dict(os.environ, clear=True)
        clean.start()
        self.addCleanup(clean.stop)

    def test_the_file_wins_over_the_default(self):
        with open(os.path.join(self.folder, settings.FILE), "w", encoding="utf-8") as out:
            json.dump({"port": 8080}, out)
        found = settings.load(self.folder)
        self.assertEqual(found["port"], 8080)
        self.assertEqual(found["host"], "localhost")


if __name__ == "__main__":
    unittest.main()
'''
README = '''# Settings

Reads the settings of a small web service from a JSON file.

- `host` is `localhost` when the file does not name it.
- `port` is 8000 when the file does not name it.
'''
FIRST = {"settings.py": SETTINGS, "tests/test_settings.py": TESTS, "README.md": README}
# (file, the text before which the new text goes or that it replaces, the new text): the five hunks of the second commit
CHANGES = (
    ("settings.py", '"port": 8000}', '"port": 8000, "timeout": 30}'),
    ("settings.py", "    return found\n", '    found["port"] = int(os.environ.get("DEMO_PORT", found["port"]))\n    return found\n'),
    ("tests/test_settings.py", "    def test_the_file_wins", '''    def test_the_default_timeout(self):
        self.assertEqual(settings.load(self.folder)["timeout"], 30)

    def test_the_file_wins'''),
    ("tests/test_settings.py", '\n\nif __name__', '''
    def test_the_environment_wins_over_the_default(self):
        os.environ["DEMO_PORT"] = "9000"
        self.assertEqual(settings.load(self.folder)["port"], 9000)


if __name__'''),
    ("README.md", "- `port` is 8000 when the file does not name it.\n",
     "- `port` is 8000 when the file does not name it.\n- `timeout` is 30 seconds when the file does not name it.\n"),
)
TOUR = {
    "kumite_tour": 1, "source": "range", "title": "A default timeout, and a port from the environment",
    "summary": "The settings loader gets a default for the timeout and takes the port from the environment when it is set there. "
               "This is a demo: the repo was made for it and is removed at the end.",
    "parts": [{"id": "P1", "name": "settings loader"}, {"id": "P2", "name": "tests"}],
    "ties": [{"from": "P2", "to": "P1", "note": "exercises"}],
    "stops": [
        {"id": "S1", "heading": "A default value", "risk": "low", "hunks": ["settings.py#1", "README.md#1"], "part_ids": ["P1"],
         "story": "The timeout is now one of the defaults, so a caller finds it also when the file does not name it. The page says so too.",
         "check_by_hand": [], "finding_ids": []},
        {"id": "S2", "heading": "An environment override", "risk": "medium", "hunks": ["settings.py#2"], "part_ids": ["P1"],
         "risk_reason": "The environment now wins over the file, so a variable that somebody forgot changes the port.",
         "story": "After the file is read, DEMO_PORT replaces the port when it is set. Its text is turned into a number here.",
         "check_by_hand": ["Is it right that the environment wins over the file, and not the other way round?"], "finding_ids": ["F1"],
         "example": {"given": "a file with port 8080, and DEMO_PORT set to 9000", "yields": "port 9000"}},
        {"id": "S3", "heading": "Tests for both", "risk": "low", "hunks": ["tests/test_settings.py#1", "tests/test_settings.py#2"], "part_ids": ["P2"],
         "story": "One new test for the default and one for the override. No test has both a file and the variable.",
         "check_by_hand": [], "finding_ids": []}],
    "findings": [{"id": "F1", "level": "nit", "state": "open", "path": "settings.py",
                  "text": "When DEMO_PORT is not a number, the error does not say which variable is wrong."}],
    "after_merge": [{"run": 'echo "kumite demo: nothing to run after this merge"', "stop": "S2"}],
    "after_merge_source": "demo",
}
Made = namedtuple("Made", "path handle stat")  # the folder of this run, and what it was right after it was made


def run(args, show):
    """Build the repo and its tour, check it, show(args) with both, remove all: the exit code of show, 2 when something
    of the folder is left."""
    with popup.signals():
        made = None
        try:
            with _held():
                made = _make()
            try:
                code = _shown(args, show, made.path)
            finally:
                popup._hold()  # a signal that comes before this is done leads to the removal too, and no later one stops that
        finally:
            gone = made is None or _remove(made)
        return code or (0 if gone else 2)


def _say(message):
    from kumite_walkthrough import cli  # not at the top: cli.py imports this module
    cli._say(message)


@contextlib.contextmanager
def _held():
    """A signal waits until the end of the block, so that no folder is made whose name is then lost."""
    if not BY_HANDLE:
        yield
        return
    old = signal.pthread_sigmask(signal.SIG_BLOCK, popup.SIGNALS)
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, old)


def _make():
    try:
        path = tempfile.mkdtemp(prefix="kumite-demo-")  # made with mode 0700
    except OSError as err:
        raise Problem("cannot make a temp folder: " + gitrun.why(err))
    try:
        handle = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW) if BY_HANDLE else None
        return Made(path, handle, os.lstat(path) if handle is None else os.fstat(handle))
    except OSError as err:
        raise Problem("cannot open the demo folder, so it is left at %s: %s" % (shown(path), gitrun.why(err)))


def _shown(args, show, folder):
    top, empty = os.path.join(folder, "repo"), os.path.join(folder, "empty")
    env = dict(gitrun.clean_env(empty), GIT_DEFAULT_HASH="sha1")  # the ids are the same with a git that has another default
    try:
        os.mkdir(empty)
        with _settings({key: env[key] for key in gitrun.KEPT if key in env}):
            base, head = _build(top, empty, env)
            path = _tour(top, base, head)
            _say("demo repo at %s, %s..%s" % (shown(top), base[:7], head[:7]))
            return show(argparse.Namespace(**dict(vars(args), repo=top, file=path)))
    except OSError as err:
        raise Problem("the demo failed: " + gitrun.why(err))


@contextlib.contextmanager
def _settings(new):
    """All that reads the repo runs git with the environment of this process: no settings of the user there either."""
    old = {key: os.environ.get(key) for key in new}
    os.environ.update(new)
    try:
        yield
    finally:
        for key, value in old.items():
            os.environ.pop(key, None)
            if value is not None:
                os.environ[key] = value


def _write(top, name, text):
    path = os.path.join(top, *name.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as out:  # bytes: the same line ends everywhere
        out.write(text.encode("utf-8"))


def _build(top, empty, env):
    """The two commits; gives their ids."""
    def git(*args):
        return gitrun.run(top, PINS + list(args), env)

    def commit(files, message):
        for name, text in files.items():
            _write(top, name, text)
        git("add", "-A")
        git("commit", "-q", "-m", message)
        return git("rev-parse", "HEAD").decode("ascii").strip()
    os.mkdir(top)
    git("init", "-q", "--template=" + empty)
    git("symbolic-ref", "HEAD", "refs/heads/main")
    after = dict(FIRST)
    for name, old, new in CHANGES:
        after[name] = after[name].replace(old, new)
    return commit(FIRST, "Read the settings from a file"), commit(after, "Add a default timeout and a port from the environment")


def _tour(top, base, head):
    """Write the tour to its default place and check it as any other; gives its path."""
    source = sources.read(top, "range", base, head)
    line = next((h.new_start + 3 for h in source.hunks if h.id == "settings.py#2"), 1)  # after three lines of context
    tour = dict(TOUR, base=base, head=head, diff_sha256=source.sha256, findings=[dict(TOUR["findings"][0], line=line)])
    path, text = select.tour_path(top, "range", base, head), json.dumps(tour, indent=2) + "\n"
    _write(os.path.dirname(path), os.path.basename(path), text)
    if not cover.check(top, text.encode("utf-8"), path).ok:
        raise Problem("demo tour failed its own check")
    return path


def _remove(made):
    """Remove the folder when it is still the one that was made. Else, or when that fails, say where it is: False."""
    try:
        if _same(made):
            _empty(made)
            if _same(made):
                os.rmdir(made.path)  # fails for a link, and for a folder with something in it
                return True
        why = "what is there now is not the folder that was made"
    except OSError as err:
        why = gitrun.why(err)
    finally:
        if made.handle is not None:
            os.close(made.handle)
    _say("demo folder not removed: %s (%s)" % (shown(made.path), why))
    return False


def _same(made):
    now = os.lstat(made.path)
    return stat.S_ISDIR(now.st_mode) and os.path.samestat(now, made.stat)


def _fail(err):
    raise err


def _empty(made):
    """Remove all that is in the folder. A link goes, what it points to stays."""
    if made.handle is None:
        for name in os.listdir(made.path):
            path = os.path.join(made.path, name)
            shutil.rmtree(path, onerror=_writable) if stat.S_ISDIR(os.lstat(path).st_mode) else os.unlink(path)
        return
    for _, folders, names, at in os.fwalk(".", topdown=False, onerror=_fail, dir_fd=made.handle):
        for name in names:
            os.unlink(name, dir_fd=at)
        for name in folders:  # a link to a folder is in this list too
            link = stat.S_ISLNK(os.stat(name, dir_fd=at, follow_symlinks=False).st_mode)
            (os.unlink if link else os.rmdir)(name, dir_fd=at)


def _writable(remove, path, error):
    """Windows removes no read-only file, and git makes its objects so. Not tried on Windows."""
    if remove is not os.unlink or stat.S_ISLNK(os.lstat(path).st_mode):
        raise error[1]
    os.chmod(path, stat.S_IWRITE)
    remove(path)
