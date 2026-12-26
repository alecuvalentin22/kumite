import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import lex  # noqa: E402

# extension -> (group, a line holding a comment, a string, a number and a keyword, where the group has them)
TABLE = {
    "py": ("py", 'while 1 < 2: x = "s"  # c'),
    "js": ("js", 'const a = "s" + 1; // c'), "jsx": ("js", 'const a = "s" + 1; // c'),
    "mjs": ("js", 'const a = "s" + 1; // c'), "ts": ("js", 'const a = "s" + 1; // c'),
    "tsx": ("js", 'const a = "s" + 1; // c'),
    "go": ("go", 'func f() { x := "s" + 1 } // c'),
    "rs": ("rs", 'let x = "s" + 1; // c'),
    "c": ("c", 'return "s" + 5; // c'), "h": ("c", 'return "s" + 5; // c'), "cc": ("c", 'return "s" + 5; // c'),
    "cpp": ("c", 'return "s" + 5; // c'), "hpp": ("c", 'return "s" + 5; // c'),
    "java": ("java", 'return "s" + 5; // c'),
    "rb": ("rb", 'puts "s" if 5 # c'),
    "sh": ("sh", 'if [ "s" = 5 ]; then # c'), "bash": ("sh", 'if [ "s" = 5 ]; then # c'),
    "zsh": ("sh", 'if [ "s" = 5 ]; then # c'),
    "json": ("json", '{"k": 5}'),
    "yaml": ("yaml", 'k: "s" 5 # c'), "yml": ("yaml", 'k: "s" 5 # c'),
    "toml": ("toml", 'k = "s" 5 # c'),
}
NONE_FOR = {"json": {"comment", "keyword"}, "yaml": {"keyword"}, "toml": {"keyword"}}


def classes(path, line):
    return {cls for cls, _ in lex.spans(path, line)}


class LexTests(unittest.TestCase):
    def test_spans_join_to_the_line(self):
        lines = ['x = "open', "if (a) { // c", "/* open", "a /* b */ c", "'", '"""doc""" + 1', "", "  \t", "# x",
                 "f('a\\'b') # c", "tab\there", "é = 'ü' + 12", "\"a\\\"", "0x1F + 1.5e3", "echo $#", "`x` + 'y"]
        for ext in TABLE:
            for line in lines:
                self.assertEqual("".join(t for _, t in lex.spans("f." + ext, line)), line, (ext, line))
        self.assertEqual(lex.spans("f.py", ""), [])

    def test_python_and_js_classes(self):
        self.assertEqual(lex.spans("a.py", "# x"), [("comment", "# x")])
        self.assertEqual(lex.spans("a.py", '"s"'), [("string", '"s"')])
        self.assertEqual(lex.spans("a.py", "42"), [("number", "42")])
        self.assertEqual(lex.spans("a.py", "def"), [("keyword", "def")])
        self.assertEqual(lex.spans("a.py", "x1 = 2"), [("plain", "x1 = "), ("number", "2")])
        self.assertEqual(lex.spans("a.js", "a /* b */ // c"), [("plain", "a "), ("comment", "/* b */"), ("plain", " "), ("comment", "// c")])
        self.assertEqual(lex.spans("a.js", "let a = `t`"), [("keyword", "let"), ("plain", " a = "), ("string", "`t`")])
        for path in ("a.txt", "Makefile", "a.PYC", "dir.d/file"):
            self.assertEqual(lex.spans(path, "def x # 1 'a'"), [("plain", "def x # 1 'a'")])
        self.assertEqual(lex.group_of("A.PY"), "py")

    def test_classes_per_language_group(self):
        for ext, (group, line) in TABLE.items():
            self.assertEqual(lex.group_of("dir/file." + ext), group, ext)
            want = {"comment", "string", "number", "keyword"} - NONE_FOR.get(group, set())
            self.assertTrue(want <= classes("x." + ext, line), (ext, classes("x." + ext, line)))
            self.assertTrue(classes("x." + ext, line) <= want | {"plain"}, ext)
        self.assertEqual(classes("x.json", "if true # c"), {"plain"})

    def test_non_ascii_digit_is_plain(self):
        for line in ("x = \u00b2", "y = \u0663 + 1"):
            self.assertEqual("".join(t for _, t in lex.spans("a.py", line)), line)
        self.assertEqual(lex.spans("a.c", "m * \u00b2"), [("plain", "m * \u00b2")])


if __name__ == "__main__":
    unittest.main()
