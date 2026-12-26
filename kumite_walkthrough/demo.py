"""`demo`: a small repo of our own in a temp folder, with a tour of its last commit, shown and then removed (spec 4.18)."""
import argparse
import contextlib
import json
import os
import signal
import stat
import tempfile
from collections import namedtuple

from kumite_walkthrough import Problem, cover, gitrun, popup, select, sources
from kumite_walkthrough.model import shown

BY_HANDLE = os.name == "posix"  # a folder can be opened, and what is in it removed by that handle, not by its name
FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW if BY_HANDLE else None  # to open one, and no link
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
# The folder of this run, what it was right after it was made, and all that was in it before it was named to the user.
Made = namedtuple("Made", "path handle stat listed")


def run(args, show):
    """Build the repo and its tour, check it, show(args) with both, remove what was made: the exit code of show, or 2
    when something of the folder is left."""
    with popup.signals():
        made = None
        try:
            with _held():
                made = _make()
            try:
                code = _shown(args, show, made)
            finally:
                popup._hold()  # a signal that comes before this is done leads to the removal too, and no later one stops that
        finally:
            gone = made is None or _remove(made)
        return code if gone else 2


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
    handle = made = None
    try:
        handle = os.open(path, FOLDER) if BY_HANDLE else None
        now = os.lstat(path) if handle is None else os.fstat(handle)
        if not _new(now) or os.listdir(path if handle is None else handle):
            raise Problem("the demo folder is not the new and empty one that was made, so it is left at " + shown(path))
        made = Made(path, handle, now, {})
        return made
    except OSError as err:
        raise Problem("cannot open the demo folder, so it is left at %s: %s" % (shown(path), gitrun.why(err)))
    finally:
        if made is None and handle is not None:
            os.close(handle)


def _new(st):
    """A folder as mkdtemp makes it: of this user and closed to all others, where the system has that."""
    return stat.S_ISDIR(st.st_mode) and (not hasattr(os, "geteuid") or (st.st_uid == os.geteuid() and st.st_mode & 0o777 == 0o700))


def _shown(args, show, made):
    top, empty = os.path.join(made.path, "repo"), os.path.join(made.path, "empty")
    env = dict(gitrun.clean_env(empty), GIT_DEFAULT_HASH="sha1")  # the ids are the same with a git that has another default
    try:
        os.mkdir(empty)
        with _settings({key: env[key] for key in gitrun.KEPT if key in env}):
            base, head = _build(top, empty, env)
            path = _tour(top, base, head)
            made.listed.update(_list(made))  # before the folder is named: what comes later is not ours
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
    if os.path.basename(path) in os.listdir(os.path.dirname(path)):
        os.unlink(path)
    with open(path, "xb") as out:  # a new file, so no link is followed; bytes: the same line ends everywhere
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
    """Remove the folder when it is still the one that was made and holds what the demo left there, and nothing else.
    Else remove nothing. When something is left, say where it is and why: False."""
    try:
        why = "what is there now is not the folder that was made"
        if _same(made):
            now = _list(made)
            listed = made.listed or now  # no list: the build failed, and nobody was told of the folder
            odd = next((name for name in sorted(set(now) | set(listed)) if now.get(name) != listed.get(name)), None) or _empty(made, listed)
            if odd:
                why = "%s is not as the demo left it" % shown(odd)
            elif _same(made):
                os.rmdir(made.path)  # fails for a link, and for a folder with something in it
                return True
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


def _walk(made, folder="", at=None):
    """(folder, the names in it, its handle or None) for every folder, the inner ones first. No link is entered."""
    at = at if folder else made.handle
    names = os.listdir(os.path.join(made.path, folder) if at is None else at)
    for name in names:
        inner = os.path.join(folder, name)
        st = _look(made, inner, at)
        if not stat.S_ISDIR(st.st_mode) or getattr(st, "st_reparse_tag", 0):  # the second: a link to a folder on Windows
            continue
        handle = None if at is None else os.open(name, FOLDER, dir_fd=at)
        try:
            for found in _walk(made, inner, handle):
                yield found
        finally:
            if handle is not None:
                os.close(handle)
    yield folder, names, at


def _look(made, name, at):
    """What stands at this name of the folder, a link as itself."""
    if at is None:
        return os.lstat(os.path.join(made.path, name))
    return os.stat(os.path.basename(name), dir_fd=at, follow_symlinks=False)


def _facts(st):
    """What tells whether it is still the same thing; for a file also whether it was written: its ctime tells
    that when size and mtime were kept, but not on Windows."""
    return (stat.S_IFMT(st.st_mode), st.st_dev, st.st_ino) + ((st.st_size, st.st_mtime_ns, st.st_ctime_ns) if stat.S_ISREG(st.st_mode) else ())


def _list(made):
    """{name from the folder on: its facts} of all that is in the folder."""
    found = {}
    for folder, names, at in _walk(made):
        for name in names:
            name = os.path.join(folder, name)
            found[name] = _facts(_look(made, name, at))
    return found


def _empty(made, listed):
    """Remove what is listed, each looked at again right before. Stops at a name that is not as listed, and gives it."""
    for folder, names, at in _walk(made):
        for name in names:
            name = os.path.join(folder, name)
            st = _look(made, name, at)
            if _facts(st) != listed.get(name):
                return name
            remove = os.rmdir if stat.S_ISDIR(st.st_mode) else os.unlink
            if at is not None:
                remove(os.path.basename(name), dir_fd=at)
                continue
            path = os.path.join(made.path, name)
            if stat.S_ISREG(st.st_mode) and not st.st_mode & stat.S_IWRITE:
                os.chmod(path, stat.S_IWRITE)  # Windows removes no read-only file, and git makes its objects so. Not tried on Windows.
            remove(path)
    return None
