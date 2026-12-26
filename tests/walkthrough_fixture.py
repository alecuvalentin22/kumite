"""Test repos for the walkthrough tests. Built with gitrun.clean_env, so no user git file is read:
not by the fixture's own calls, and with make() not by the code under test either."""
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import gitrun  # noqa: E402


class Repo:
    """A new repo in a temp folder: .top, .env (for subprocess calls) and small helpers."""

    def __init__(self, object_format=None):
        self.dir = tempfile.mkdtemp(prefix="kw-")
        home = os.path.join(self.dir, "home")
        self.top = os.path.realpath(os.path.join(self.dir, "repo"))
        os.mkdir(home)
        os.mkdir(self.top)
        self.env = gitrun.clean_env(home)
        try:
            self.git("init", "-q", *(["--object-format=" + object_format] if object_format else []))
            self.git("symbolic-ref", "HEAD", "refs/heads/main")
            for key in ("core.excludesFile", "core.attributesFile"):
                self.git("config", key, os.devnull)
        except Exception:
            self.close()
            raise

    def git(self, *args, stdin=None):
        return gitrun.run(self.top, args, self.env, stdin).decode("utf-8", "replace").strip()

    def write(self, name, data):
        path = os.path.join(self.top, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data.encode() if isinstance(data, str) else data)

    def commit(self, message="c"):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def make(case, object_format=None):
    """A Repo that is removed when the test case ends. Until then the process has its environment."""
    repo = Repo(object_format)
    case.addCleanup(repo.close)
    own = mock.patch.dict(os.environ, repo.env, clear=True)
    own.start()
    case.addCleanup(own.stop)
    return repo
