"""The guard package can move to another repository unchanged.

* Standard library only; the only imports of its own tree are relative and stay inside it.
* No absolute path and no real-looking session id in the package or its portable test.
* The package and its test run from an empty folder with nothing but the standard library.
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import guard

PACKAGE_DIR = Path(guard.__file__).resolve().parent
PORTABLE_TEST = Path(__file__).resolve().parent / "test_guard.py"

# Modules the package imports. Used when this interpreter has no list of its own (before Python 3.10).
STDLIB_USED = frozenset("""__future__ argparse ast dataclasses fnmatch hashlib importlib io json os pathlib re
    shlex shutil stat string subprocess sys tempfile time typing unittest""".split())
STDLIB = getattr(sys, "stdlib_module_names", STDLIB_USED)

FORBIDDEN = {
    "an absolute path": re.compile(r"/Us" r"ers/|/ho" r"me/\w|/private/va" r"r|[A-Z]:\\\\"),
    "a real-looking session id": re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),
}


def package_files():
    return sorted(PACKAGE_DIR.rglob("*.py"))


class Imports(unittest.TestCase):
    def test_only_the_standard_library_and_relative_imports_inside_the_package(self):
        for path in package_files():
            if "tests" in path.relative_to(PACKAGE_DIR).parts:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            depth = len(path.relative_to(PACKAGE_DIR).parts) - 1
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertIn(alias.name.split(".")[0], STDLIB, "%s imports %s" % (path.name, alias.name))
                elif isinstance(node, ast.ImportFrom):
                    if node.level:
                        self.assertLessEqual(node.level, depth + 1, "%s climbs out of the package" % path.name)
                    else:
                        self.assertIn((node.module or "").split(".")[0], STDLIB,
                                      "%s imports from %s" % (path.name, node.module))

    def test_nothing_imports_by_a_computed_name(self):
        text = "\n".join(p.read_text(encoding="utf-8") for p in package_files()
                         if "tests" not in p.relative_to(PACKAGE_DIR).parts)
        self.assertNotIn("__import__(", text)

    def test_the_package_refers_to_itself_through_its_package_attribute(self):
        text = (PACKAGE_DIR / "decide.py").read_text(encoding="utf-8") + (PACKAGE_DIR / "cli.py").read_text(encoding="utf-8")
        self.assertIn("__package__", text)


class Wording(unittest.TestCase):
    def test_no_absolute_path_or_session_id(self):
        for path in package_files():
            text = path.read_text(encoding="utf-8")
            for what, pattern in FORBIDDEN.items():
                found = pattern.search(text)
                self.assertIsNone(found, "%s holds %s" % (path.name, what))


class Standalone(unittest.TestCase):
    def test_the_package_and_its_portable_test_run_from_an_empty_folder_with_only_the_standard_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            shutil.copytree(PACKAGE_DIR, target / "guard", ignore=shutil.ignore_patterns("__pycache__", "tests"))
            shutil.copy(PORTABLE_TEST, target / PORTABLE_TEST.name)
            env = {"PATH": os.environ.get("PATH", ""), "PYTHONPATH": str(target), "HOME": str(target),
                   "PYTHONDONTWRITEBYTECODE": "1", "PYTHONNOUSERSITE": "1"}
            done = subprocess.run([sys.executable, "-S", "-m", "unittest", PORTABLE_TEST.stem, "-q"],
                                  cwd=str(target), env=env, capture_output=True, text=True, timeout=240)
            self.assertEqual(done.returncode, 0, done.stderr[-1500:])
            self.assertRegex(done.stderr, r"Ran \d+ tests")


if __name__ == "__main__":
    unittest.main()
