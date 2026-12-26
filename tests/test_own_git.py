import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import ast
import json
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent

POINTERS = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
            "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_CONFIG", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM",
            "GIT_CONFIG_NOSYSTEM", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0",
            "GIT_REFERENCE_BACKEND", "GIT_DEFAULT_REF_FORMAT", "GIT_TRACE", "GIT_EDITOR", "GIT_AUTHOR_NAME", "GIT_NEW_NAME")
KEPT = ("GITHUB_ACTIONS", "MY_GIT_DIR")
# Tests of four files, each with what happens when nothing takes the variables away: the file that it adds to the caller's
# index, or None and the words with which it fails, since git gave it the caller's list, which has none of the kit's files.
SMALL = (("test_leakscan.NumberRuleTests.test_other_lines_keep_their_own_verdict", "note.txt", ""),
         ("test_focus_doctor.Left.test_dirty", "w.txt", ""),
         ("test_parser_colour.ParserColourTests.test_the_table_names_each_file_that_makes_a_parser", None,
          "AssertionError: Items in the second set but not the first:\n"),
         ("test_skill_text.StartCommandTests.test_the_scan_covers_every_part_and_fails_on_a_file_it_cannot_read", None,
          "AssertionError: 'README.md' not found in set()\n"))
RUN = """import sys, types, unittest
sys.path.insert(0, sys.argv[1])
if sys.argv[2] == "off":
    sys.modules["own_git"] = types.ModuleType("own_git")
done = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromName(sys.argv[3]))
sys.exit(3 if done.testsRun != 1 or done.skipped else 0 if done.wasSuccessful() else 1)
"""

START = """import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git
"""


def starts_right(source):
    """Are the first statements of this source, below its docstring, the four lines of START? So nothing runs before them."""
    module = ast.parse(source)
    rest = module.body[1:] if ast.get_docstring(module) is not None else module.body
    return [ast.dump(line) for line in rest[:4]] == [ast.dump(line) for line in ast.parse(START).body]


class GuardTests(unittest.TestCase):
    def test_each_test_file_starts_with_the_helper(self):
        with os.scandir(str(ROOT / "tests")) as entries:             # a folder that cannot be read is an error
            files = [Path(entry.path) for entry in entries if entry.name.startswith("test") and entry.name.endswith(".py")]
        self.assertIn(Path(__file__).resolve().name, [path.name for path in files])
        self.assertEqual([path.name for path in sorted(files) if not starts_right(path.read_text(encoding="utf-8"))], [],
                         "these files do not start with:\n" + START)

    def test_what_a_right_start_is(self):
        for source in (START, '"""Text."""\n' + START, "# Text\n" + START + "import subprocess\n",
                       START.replace("own_git", "own_git  # noqa")):
            self.assertTrue(starts_right(source), source)
        for source in ("", '"""%s"""' % START, "import subprocess\n" + START, "print()\n" + START, "x = 1\n" + START,
                       START.replace("import own_git", "import own_git_2"), START.replace("import own_git", "import re, own_git"),
                       START.replace("import own_git", "if x:\n    import own_git"), "def f():\n    " + START.replace("\n", "\n    "),
                       START.replace("import own_git", "try:\n    import own_git\nexcept ImportError:\n    pass"),
                       START.replace("sys.path", "os.system('git init')\nsys.path", 1)):
            self.assertFalse(starts_right(source), source)


class DecoyTests(unittest.TestCase):
    """The variables are set only for a child process, and they name a repository made here."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.decoy = Path(tmp.name).resolve() / "decoy"
        self.git("init", "-q", str(self.decoy), at=tmp.name)
        (self.decoy / "a.txt").write_text("a\n", encoding="utf-8")
        self.git("add", "a.txt")
        self.git("symbolic-ref", "HEAD", "refs/heads/decoy")
        self.git("commit", "-q", "-m", "one")

    def git(self, *args, at=None):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t", "-C", str(at or self.decoy)] + list(args),
                              env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"), check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode("utf-8")

    def state(self):
        """Every entry of the decoy, its .git with the refs and the index too: its mode and, of a file, the bytes. What
        cannot be read is an error, so that two snapshots are never the same for want of a part; os.walk takes a folder
        whose kind it cannot read for a file, and says nothing."""
        found, todo = {}, [str(self.decoy)]
        while todo:
            folder = todo.pop()
            for name in os.listdir(folder):
                path = os.path.join(folder, name)
                mode = os.lstat(path).st_mode
                if stat.S_ISDIR(mode):
                    todo.append(path)
                found[os.path.relpath(path, str(self.decoy))] = (
                    mode, Path(path).read_bytes() if stat.S_ISREG(mode) else os.readlink(path) if stat.S_ISLNK(mode) else None)
        self.assertIn(os.path.join(".git", "index"), found)
        self.assertIn(os.path.join(".git", "refs", "heads", "decoy"), found)
        return found

    def run_small(self, helper, name):
        """The exit code of one test in a child with the decoy in its environment, and what the child said."""
        env = dict(os.environ, GIT_DIR=str(self.decoy / ".git"), GIT_INDEX_FILE=str(self.decoy / ".git" / "index"))
        done = subprocess.run([sys.executable, "-B", "-c", RUN, str(ROOT / "tests"), helper, name], cwd=str(ROOT), env=env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        return done.returncode, done.stdout.decode("utf-8", "replace")

    def test_the_decoy_stays_as_it_was(self):
        before = self.state()
        for name, _, _ in SMALL:
            with self.subTest(name=name):
                code, said = self.run_small("on", name)
                self.assertEqual(code, 0, said)
                self.assertEqual(self.state(), before)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root reads a folder without read permission")
    def test_a_snapshot_with_a_part_that_cannot_be_read_is_an_error(self):
        self.state()
        for name, mode in (("refs", 0o755), ("objects", 0o755), ("index", 0o644)):
            path = self.decoy / ".git" / name
            self.addCleanup(path.chmod, mode)
            path.chmod(0)
            with self.assertRaises(PermissionError):
                self.state()
            path.chmod(mode)

    def test_a_folder_whose_kind_the_listing_cannot_tell_is_in_the_snapshot(self):
        before, real = self.state(), os.scandir

        class Entry:
            def __init__(self, entry):
                self.name, self.path, self.is_symlink = entry.name, entry.path, entry.is_symlink

            def is_dir(self, **_):
                raise PermissionError(self.path)

        class Listing(list):
            """What os.scandir gives: an iterator that `with` can close."""
            def __enter__(self):
                return self

            def __exit__(self, *_):
                return None

            def __next__(self):
                if not self:
                    raise StopIteration
                return self.pop()

            def __iter__(self):
                return self

        def scandir(path):
            with real(path) as entries:
                found = [Entry(entry) if entry.name == "objects" else entry for entry in entries]
            return Listing(found)
        with mock.patch.object(os, "scandir", scandir):
            self.assertEqual(self.state(), before)
        self.assertTrue([name for name in before if name.startswith(os.path.join(".git", "objects") + os.sep)])

    def test_without_the_helper_the_decoy_is_changed_or_read(self):
        for name, added, words in SMALL:
            with self.subTest(name=name):
                before = self.state()
                self.assertNotIn(added, self.git("ls-files").splitlines())
                code, said = self.run_small("off", name)
                if added:
                    self.assertIn(added, self.git("ls-files").splitlines(), said)
                else:
                    self.assertIn(words, said.replace("\r", ""))
                    self.assertEqual((code, self.state()), (1, before), said)

    def test_which_variables_go(self):
        code = "import sys, os, json; sys.path.insert(0, sys.argv[1]); import own_git; print(json.dumps(sorted(os.environ)))"
        env = dict(os.environ, **{name: str(self.decoy) for name in POINTERS + KEPT})
        done = subprocess.run([sys.executable, "-B", "-c", code, str(ROOT / "tests")], env=env, check=True, timeout=60,
                              stdout=subprocess.PIPE)
        left = set(json.loads(done.stdout.decode("utf-8")))
        self.assertEqual((left & set(POINTERS), set(KEPT) - left), (set(), set()))


if __name__ == "__main__":
    unittest.main()
