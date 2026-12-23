"""Each tool prints the same bytes in every terminal: its argparse text holds no colour.

argparse colours its help and its usage errors from Python 3.14 on. On an older Python these
tests pass by nature; they are skipped on no version.
"""
import ast
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Not covered: this hook has no --help and exits 0 on a usage error. That error is still coloured.
NOT_A_TOOL = {"hooks/guard_hook.py"}


def called(node):
    return getattr(node.func, "attr", getattr(node.func, "id", ""))


def parser_files():
    """{path: names of its subcommands} of each file that makes a parser, tests left out."""
    found = {}
    for path in sorted(ROOT.rglob("*.py")):
        rel = path.relative_to(ROOT)
        if "tests" in rel.parts or any(part.startswith(".") for part in rel.parts):
            continue
        calls = [n for n in ast.walk(ast.parse(path.read_text(encoding="utf-8"))) if isinstance(n, ast.Call)]
        if any(called(call).endswith("Parser") for call in calls):
            found[rel.as_posix()] = [call.args[0].value for call in calls if called(call) == "add_parser"
                                     and call.args and isinstance(call.args[0], ast.Constant)]
    return found


def command(rel):
    """A file of a package runs as that package, any other file as a script."""
    path = ROOT / rel
    if (path.parent / "__init__.py").is_file():
        return [sys.executable, "-m", ".".join(path.parent.relative_to(ROOT).parts)]
    return [sys.executable, str(path)]


class ParserColourTests(unittest.TestCase):
    def test_help_and_usage_errors_hold_no_escape_byte(self):
        tools = {rel: names for rel, names in parser_files().items() if rel not in NOT_A_TOOL}
        self.assertIn("tools/research_check.py", tools)
        self.assertIn("snooze", tools["guard/cli.py"])
        env = {name: value for name, value in os.environ.items()
               if not name.startswith("PYTHON") and name != "NO_COLOR"}
        env.update(FORCE_COLOR="1", TERM="xterm-256color", PYTHONDONTWRITEBYTECODE="1")
        runs = [(command(rel) + part + [option], code) for rel, names in tools.items()
                for part in [[]] + [[name] for name in names]
                for option, code in (("--help", 0), ("--no-such-option", 2))]

        with tempfile.TemporaryDirectory() as home, ThreadPoolExecutor(4) as pool:
            env["HOME"] = home

            def child(run):
                return subprocess.run(run[0], cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
            for (argv, code), done in zip(runs, pool.map(child, runs)):
                with self.subTest(argv=argv[1:]):
                    self.assertEqual(done.returncode, code, done.stderr)
                    self.assertTrue(done.stderr if code else done.stdout)
                    self.assertNotIn(b"\x1b", done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
