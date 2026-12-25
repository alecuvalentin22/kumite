import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import own_git  # noqa: E402

POINTERS = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
            "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_CONFIG", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM",
            "GIT_CONFIG_NOSYSTEM", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT", "GIT_CONFIG_KEY_0", "GIT_CONFIG_VALUE_0")
KEPT = ("GIT_EDITOR", "GIT_AUTHOR_NAME", "GIT_DIRECTORY", "GITHUB_ACTIONS")
# Tests of four files, each with what it does to the caller's repository when nothing takes the variables away.
SMALL = (("test_leakscan.NumberRuleTests.test_other_lines_keep_their_own_verdict", "changes"),
         ("test_focus_doctor.Left.test_dirty", "changes"),
         ("test_parser_colour.ParserColourTests.test_the_table_names_each_file_that_makes_a_parser", "reads"),
         ("test_skill_text.StartCommandTests.test_the_scan_covers_every_part_and_fails_on_a_file_it_cannot_read", "reads"))
RUN = """import sys, types, unittest
sys.path.insert(0, sys.argv[1])
if sys.argv[2] == "off":
    sys.modules["own_git"] = types.ModuleType("own_git")
done = unittest.TextTestRunner(verbosity=0).run(unittest.defaultTestLoader.loadTestsFromName(sys.argv[3]))
sys.exit(3 if done.testsRun != 1 or done.skipped else 0 if done.wasSuccessful() else 1)
"""

# ---------------------------------------------------------------- which files start git

GIT = re.compile(r"(?<![\w.-])git(?![\w./:@=-])")
STARTERS = {"subprocess", "pty", "asyncio", "importlib", "runpy"}
OS_STARTERS = re.compile(r"system|popen|startfile|(?:posix_)?spawn\w*|exec[lv]\w*")


def parts(source):
    """(the names of the modules that a Python source loads, can it start a program or load a module by name, its texts)"""
    loads, starts, texts = set(), False, []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            loads.update(name.name.split(".")[0] for name in node.names)
        elif isinstance(node, ast.ImportFrom):
            loads.update([(node.module or "").split(".")[0]] + [name.name for name in node.names])
            starts = starts or node.module == "os" and any(OS_STARTERS.fullmatch(name.name) for name in node.names)
        elif isinstance(node, ast.Attribute):
            starts = starts or isinstance(node.value, ast.Name) and node.value.id == "os" \
                and bool(OS_STARTERS.fullmatch(node.attr))
        elif isinstance(node, ast.Name):
            starts = starts or node.id == "__import__"
        elif isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
            texts.append(node.value if isinstance(node.value, str) else node.value.decode("latin-1"))
    return loads, starts or bool(loads & STARTERS), texts


def starts_git(source, tools):
    """Does this source start git, or one of the tools that do? A text that only speaks of git counts too, when the
    file can start a program: the two cannot be told apart. A name that is put together from pieces is not seen."""
    loads, starts, texts = parts(source)
    named = re.compile(r"(?<![\w-])(?:%s)(?![\w-])" % "|".join(sorted(tools) or ["(?!)"]))
    return bool(loads & tools) or starts and any(GIT.search(text) or named.search(text) for text in texts)


def git_tools(files):
    """The names, without suffix, of the tools that start git; `files` is {path: source}."""
    found = {Path(name).stem for name, source in files.items() if name.endswith(".sh")
             and GIT.search("\n".join(line for line in source.splitlines() if not line.lstrip().startswith("#")))}
    while True:                                # a tool that starts such a tool starts git too
        more = {Path(name).stem for name, source in files.items() if name.endswith(".py") and starts_git(source, found)}
        if more <= found:
            return found
        found |= more


def has_helper(source):
    """`import own_git` as a statement of the module itself: one in a test, a branch or a `try` may never run."""
    return any(isinstance(node, ast.Import) and any(name.name == "own_git" for name in node.names)
               for node in ast.parse(source).body)


def sources(*patterns):
    return {str(path.relative_to(ROOT)): path.read_text(encoding="utf-8")
            for pattern in patterns for path in sorted(ROOT.glob(pattern))}


class GuardTests(unittest.TestCase):
    def test_each_test_file_that_starts_git_has_the_helper(self):
        tools = git_tools(sources("tools/*.py", "tools/*.sh"))
        self.assertLessEqual({"focus_doctor", "gate_inputs", "leakscan", "repo_word", "save_answer"}, tools)
        files = sources("tests/*.py", "guard/tests/*.py")
        starting = {name for name, source in files.items() if starts_git(source, tools)}
        self.assertLessEqual({"tests/test_%s.py" % name for name in (
            "focus_doctor", "gate_inputs", "leakscan", "parser_colour", "repo_word", "save_answer", "skill_text")}, starting)
        self.assertEqual({name for name in starting if not has_helper(files[name])}, set(), "no `import own_git`")

    def test_what_starts_git(self):
        for source in ("import subprocess\nsubprocess.run(['git', 'init'])", "import subprocess as s\ns.run('cd x && git add .')",
                       "from subprocess import run\nrun(['/usr/bin/git', 'init'])", "import os\nos.system('git init')",
                       "import os\nos.execvp('git', [])", "from os import popen\npopen('git status')",
                       "import subprocess\nsubprocess.run([b'git'])", "import subprocess\nsubprocess.run(f'git -C {x} add')",
                       "import tool", "def f():\n    from tool import main", "import subprocess\nsubprocess.run('tools/tool.sh')",
                       "import importlib\nimportlib.import_module('tool')", "x = __import__('tool')"):
            with self.subTest(source=source):
                self.assertTrue(starts_git(source, {"tool"}))
        for source in ("x = ['git', 'init']", "import subprocess\nsubprocess.run(['ls', '.git', 'digit', 'git.example.org'])",
                       "import tools", "x = 'tools/tool.py'", "import subprocess\nsubprocess.run('my-tool')",
                       "import os\nos.path.join('git', 'x')", "import subprocess\n# git init"):
            with self.subTest(source=source):
                self.assertFalse(starts_git(source, {"tool"}))
        self.assertFalse(starts_git("import subprocess\nsubprocess.run('x')", set()))

    def test_a_tool_that_starts_such_a_tool_counts(self):
        self.assertEqual(git_tools({"a.sh": "# git\n  git add .\n", "b.sh": "# git add\nls .git\n", "c.py": "import d",
                                    "d.py": "import subprocess\nsubprocess.run(['sh', 'a.sh'])", "e.py": "x = 'git'"}),
                         {"a", "c", "d"})

    def test_where_the_helper_counts(self):
        for source in ("import own_git", "import os, own_git", "import os\nimport own_git  # noqa"):
            self.assertTrue(has_helper(source), source)
        for source in ("", "# import own_git", "'import own_git'", "def f():\n    import own_git", "if x:\n    import own_git",
                       "try:\n    import own_git\nexcept ImportError:\n    pass", "import own_git_2"):
            self.assertFalse(has_helper(source), source)


class DecoyTests(unittest.TestCase):
    """The variables are set only for a child process, and they name a repository made here."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.decoy = Path(tmp.name).resolve() / "decoy"
        self.git("init", "-q", str(self.decoy), at=tmp.name)
        (self.decoy / "a.txt").write_text("a\n", encoding="utf-8")
        self.git("add", "a.txt")
        self.git("commit", "-q", "-m", "one")

    def git(self, *args, at=None):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t", "-C", str(at or self.decoy)] + list(args),
                       env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"), check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def state(self):
        """Every entry of the decoy, its .git with the refs and the index too; the bytes of each file."""
        return {str(path.relative_to(self.decoy)): path.read_bytes() if path.is_file() else None
                for path in self.decoy.rglob("*")}

    def run_small(self, helper, name):
        """The exit code of one test in a child with the decoy in its environment, and what the child said."""
        env = dict(os.environ, GIT_DIR=str(self.decoy / ".git"), GIT_INDEX_FILE=str(self.decoy / ".git" / "index"))
        done = subprocess.run([sys.executable, "-B", "-c", RUN, str(ROOT / "tests"), helper, name], cwd=str(ROOT), env=env,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        return done.returncode, done.stdout.decode("utf-8", "replace")

    def test_the_decoy_stays_as_it_was(self):
        before = self.state()
        self.assertIn(os.path.join(".git", "index"), before)
        for name, _ in SMALL:
            with self.subTest(name=name):
                code, said = self.run_small("on", name)
                self.assertEqual(code, 0, said)
                self.assertEqual(self.state(), before)

    def test_without_the_helper_the_decoy_is_changed_or_read(self):
        for name, does in SMALL:
            with self.subTest(name=name):
                before = self.state()
                code, said = self.run_small("off", name)
                self.assertIn(code, (0, 1), said)
                if does == "changes":
                    self.assertNotEqual(self.state(), before)
                else:                          # it fails, since it was given the list of the decoy
                    self.assertEqual((code, self.state()), (1, before), said)

    def test_which_variables_go(self):
        code = "import sys, os, json; sys.path.insert(0, sys.argv[1]); import own_git; print(json.dumps(sorted(os.environ)))"
        env = dict(os.environ, **{name: str(self.decoy) for name in POINTERS + KEPT})
        done = subprocess.run([sys.executable, "-B", "-c", code, str(ROOT / "tests")], env=env, check=True, timeout=60,
                              stdout=subprocess.PIPE)
        left = set(json.loads(done.stdout.decode("utf-8")))
        self.assertEqual((left & set(POINTERS), set(KEPT) - left), (set(), set()))
        self.assertEqual({name for name in os.environ if name in own_git.NAMES}, set())


if __name__ == "__main__":
    unittest.main()
