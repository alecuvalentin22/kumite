import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import ast
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import kumite_walkthrough  # noqa: E402,F401

# The standard library modules the package and its entry point may import. Written out
# here on purpose: sys.stdlib_module_names does not exist before Python 3.10.
ALLOWED = {
    "__future__", "argparse", "ast", "atexit", "collections", "contextlib", "copy", "ctypes",
    "curses", "dataclasses", "enum", "errno", "fnmatch", "functools", "hashlib", "html", "io",
    "itertools", "json", "keyword", "locale", "math", "msvcrt", "ntpath", "os", "pathlib",
    "platform", "posixpath", "pty", "queue", "re", "select", "shlex", "shutil", "signal",
    "stat", "string", "subprocess", "sys", "tempfile", "termios", "textwrap", "threading",
    "time", "tty", "typing", "unicodedata",
}
OPTIONAL = {"curses", "ctypes", "msvcrt"}
OWN = "kumite_walkthrough"
# No model is called, nothing is fetched and no page is opened: no such module is in ALLOWED, and these stand nowhere.
NETWORK = {"socket", "ssl", "http", "urllib", "ftplib", "smtplib", "xmlrpc", "asyncio", "webbrowser", "requests", "importlib"}
MODELS = re.compile(r"(?i)claude|codex|gemini|anthropic|openai|copilot|ollama|mistral|\bllm\b|\b(?:curl|wget)\b")
STARTERS = re.compile(r"(?:system|popen|startfile|posix_spawnp?|fork|forkpty|(?:exec|spawn)[lv]p?e?|exec|eval|__import__)")


def sources():
    # listdir and a plain read: glob and exists would leave out what they cannot look at
    files = [ROOT / OWN / n for n in sorted(os.listdir(str(ROOT / OWN))) if n.endswith(".py")] + [ROOT / "tools" / "walkthrough.py"]
    return [(p, p.read_text(encoding="utf-8")) for p in files]


def imports(tree, guarded=False):
    """Yield (top module name, relative, guarded): guarded is true inside a function or a try."""
    for node in ast.iter_child_nodes(tree):
        inner = guarded or isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Try))
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0], False, guarded
        elif isinstance(node, ast.ImportFrom):
            yield (node.module or "").split(".")[0], bool(node.level), guarded
        else:
            for found in imports(node, inner):
                yield found


class StdlibTests(unittest.TestCase):
    def test_the_package_is_found(self):
        names = {p.name for p, _ in sources()}
        self.assertLessEqual({"__init__.py", "__main__.py", "cli.py", "walkthrough.py"}, names)

    def test_imports_are_in_the_allow_list(self):
        for path, text in sources():
            for name, relative, _ in imports(ast.parse(text)):
                self.assertTrue(relative or name in ALLOWED or name == OWN, "%s imports %s" % (path.name, name))

    def test_curses_ctypes_msvcrt_not_imported_at_top_level(self):
        for path, text in sources():
            for name, _, guarded in imports(ast.parse(text)):
                self.assertFalse(name in OPTIONAL and not guarded, "%s imports %s at top level" % (path.name, name))

    def test_no_model_is_named_and_no_network_module_is_opened(self):
        self.assertFalse(NETWORK & ALLOWED)
        starts = set()
        for path, text in sources():
            self.assertIsNone(MODELS.search(text), path.name)
            tree = ast.parse(text)
            names = [name for name, _, _ in imports(tree)]
            self.assertFalse(NETWORK & set(names), path.name)
            starts |= {path.name} if "subprocess" in names else set()
            for node in ast.walk(tree):
                used = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""
                self.assertIsNone(STARTERS.fullmatch(used), "%s uses %s" % (path.name, used))
        self.assertEqual(starts, {"gitrun.py", "popup.py", "speech.py"})  # git, tmux, and the speech command of the system

    def test_the_two_checks_catch_a_bad_file(self):
        found = list(imports(ast.parse("import os\nimport curses\ndef f():\n    import ctypes\ntry:\n    import msvcrt\nexcept ImportError:\n    pass\nimport requests\n")))
        self.assertEqual([n for n, _, g in found if n in OPTIONAL and not g], ["curses"])
        self.assertEqual([n for n, _, _ in found if n not in ALLOWED], ["requests"])

    def test_sources_parse_as_python_3_9(self):
        for path, text in sources():
            ast.parse(text, filename=str(path), feature_version=(3, 9))


if __name__ == "__main__":
    unittest.main()
