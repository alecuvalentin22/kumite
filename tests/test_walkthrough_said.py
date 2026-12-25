"""What git, the system or an exception says goes through term.said, and a name through model.shown, before it
enters a message. The first test reads the code: a new way into a message fails until somebody has looked at it."""
import ast
import io
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import test_walkthrough_mask as corpus  # noqa: E402
from kumite_walkthrough import Problem, cli, gitrun, mask, term  # noqa: E402

OWN = ROOT / "kumite_walkthrough"
SAFE = {"said", "shown", "name"}  # not path_text: it leaves a line break or a bidi control as it is
MAKERS = {"Problem", "GitExit"}
# (file, function, value): why it is safe there
LISTED = {
    ("cli.py", "error", "self.prog"): "the name of a command of ours",
    ("gitrun.py", "_call", "why(err)"): "said of its text, shown of the file it names",
    ("snapshot.py", "private_index", "gitrun.why(err)"): "the same",
    ("files.py", "read", "_why(err)"): "said of its text; the name is in the message",
    ("files.py", "write", "_why(err)"): "the same",
    ("files.py", "_look", "_why(err)"): "the same",
    ("files.py", "_checked", "_why(err)"): "the same",
    ("files.py", "no", "why"): "the calls of no() are held to the same rule",
    ("files.py", "_remove", "'; '.join(left)"): "each part is made of shown and _why",
    ("select.py", "_resolve", "err"): "a GitExit, whose message is made by these rules",
}
CONVERSION = re.compile(r"%[-0-9.]*([a-z%])")


def last(node):
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else ""


def raw(node, scope):
    """The parts of a message that are not known to be safe."""
    if isinstance(node, ast.Constant) or last(node).isupper():
        return []
    if isinstance(node, ast.Call) and last(node.func) in SAFE:
        return []
    if isinstance(node, ast.IfExp):
        return raw(node.body, scope) + raw(node.orelse, scope)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return raw(node.left, scope) + raw(node.right, scope)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod) and isinstance(node.left, ast.Constant):
        kinds = [k for k in CONVERSION.findall(node.left.value) if k != "%"]
        values = node.right.elts if isinstance(node.right, ast.Tuple) else [node.right]
        if len(kinds) == len(values):
            return [bad for kind, value in zip(kinds, values) if kind != "d" for bad in raw(value, scope)]
    if isinstance(node, ast.Name):  # a local value: what it was made from, when that is plain to see
        made = [n.value for n in ast.walk(scope) if isinstance(n, ast.Assign) and [last(t) for t in n.targets] == [node.id]]
        if made:
            return [node] if any(raw(value, scope) for value in made) else []
    return [node]


def unsafe(tree, makers=MAKERS):
    """(function, line, value) for every raw value in a message. A function in a function is looked at by itself."""
    found = []

    def look(node, scope):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Call) and last(child.func) in makers:
                found.extend((getattr(scope, "name", ""), bad.lineno, ast.unparse(bad))
                             for part in child.args[:1] + [k.value for k in child.keywords if k.arg != "silent"] for bad in raw(part, scope))
            look(child, child if isinstance(child, ast.FunctionDef) else scope)
    look(tree, tree)
    return found


class SourceTests(unittest.TestCase):
    def test_every_value_in_a_message_is_made_safe(self):
        names = sorted(n for n in os.listdir(str(OWN)) if n.endswith(".py"))
        self.assertLessEqual({"gitrun.py", "files.py", "cli.py", "viewer_plain.py", "cover.py"}, set(names))
        used, bad = set(), []
        for name in names:
            tree = ast.parse((OWN / name).read_text(encoding="utf-8"))
            for where, line, value in unsafe(tree, MAKERS | ({"no"} if name == "files.py" else set())):
                used.add((name, where, value))
                if (name, where, value) not in LISTED:
                    bad.append("%s:%d: %s in %s" % (name, line, value, where))
        self.assertEqual(bad, [])
        self.assertEqual(used, set(LISTED))  # no entry stays after its line went

    def test_the_look_sees_what_it_looks_for(self):
        for text in ("str(err)", "'x %s' % err", "'x %s %d' % (err.strerror, 1)", "'x: ' + _first(b)", "said(a) if a else a",
                     "'x %s' % path_text(p)", "f'x {p}'", "'x %s'.format(p)", "'%s' % (a or b)", "v"):
            tree = ast.parse("def f(v):\n    raise Problem(%s)\n" % text)
            self.assertEqual([(where, line) for where, line, _ in unsafe(tree)][:1], [("f", 2)], text)
        self.assertEqual([v for _, _, v in unsafe(ast.parse("def f(p):\n    w = str(p)\n    raise GitExit('x %s' % w, 1)"))], ["w"])
        for text in ("'x'", "CHANGED", "untracked.CHANGED", "'x %s' % said(err)", "'x %d%%' % n", "'x: ' + (said(a) if a else 'y %d' % n)", "w"):
            self.assertEqual(unsafe(ast.parse("def f(p):\n    w = model.shown(p)\n    raise Problem(%s)\n" % text)), [], text)


def secrets():
    """(text, where its first secret starts) for every text that the tests of mask.py mask, taken from their calls."""
    found = {}

    def record(real, lines):
        def call(value):
            out = real(value)
            old, new = ["\n".join(line[1:] for line in v) if lines else v for v in (value, out[0])]
            if old != new and len(old) < 5000:
                start = len(new[:new.index("***")].rstrip(" ")) if lines else new.index("***")
                if start == 0 and corpus.MIXED in old:  # rule 6 takes the name before the = too
                    start = old.index(corpus.MIXED)
                found[old] = max(start, found.get(old, 0))
            return out
        return call
    with mock.patch.multiple(mask, **{n: record(getattr(mask, n), n in ("hunk", "block")) for n in ("command", "text", "hunk", "block")}):
        names = [n for n in unittest.defaultTestLoader.getTestCaseNames(corpus.MaskTests) if "linear" not in n]
        ran = unittest.TestResult()
        unittest.TestSuite(map(corpus.MaskTests, names)).run(ran)
    return sorted(found.items()), ran


def refusal(*argv):
    err = io.StringIO()
    with mock.patch.object(sys, "stderr", err):
        code = cli.main(list(argv))
    return code, err.getvalue()


class CorpusTests(unittest.TestCase):
    """Nothing from the start of the first secret on gets out, neither of a text nor of the form argparse gives it."""

    def test_every_secret_of_the_corpus(self):
        texts, ran = secrets()
        self.assertTrue(ran.wasSuccessful() and len(texts) > 50, len(texts))
        head, tail = "unrecognized arguments: ", "; see walkthrough --help\n"
        for text, start in texts:
            with self.subTest(text=text):
                quote = repr(text)[0]
                before = quote + "".join("\\" + c if c == quote else c if c in "'\"" else repr(c)[1:-1] for c in text[:start])
                code, usage = refusal("hunks", text)
                self.assertEqual((code, usage[:13], usage[-len(tail):]), (2, "walkthrough: ", tail))
                for said, most in ((term.said(text), term.clean(text[:start], True)), (term.said(repr(text)), before),
                                   (usage[13:-len(tail)], head + term.clean(text[:start], True))):
                    self.assertEqual(said[-3:], "***")
                    self.assertTrue(most.startswith(said[:-3].rstrip(" ")), said)
                why = "the following arguments are required: COMMAND" if text[0] == "-" and " " not in text else "argument COMMAND: invalid choice: ***"
                self.assertEqual(refusal(text), (2, "walkthrough: " + why + tail))

    def test_a_secret_that_only_the_quoted_form_hides_from_mask(self):
        word = "short" + "-value"
        for text in ("--password " + word, "x\n--password " + word, "x\tBearer " + word):
            self.assertIn(word, term.said(repr(text)))
            self.assertEqual(refusal(text)[1], "walkthrough: argument COMMAND: invalid choice: ***; see walkthrough --help\n")
            self.assertEqual(refusal("hunks", "--worktree=" + text)[1],
                             "walkthrough: argument --worktree: ignored explicit argument ***; see walkthrough hunks --help\n")
        self.assertIn("invalid choice: 'chekc'", refusal("chekc")[1])


@unittest.skipIf(os.name == "nt", "needs a shell script as git")
class SecretTests(unittest.TestCase):
    OID = "1" * 40

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix="kw-")
        self.addCleanup(shutil.rmtree, self.folder, True)
        git = Path(self.folder, "git")
        git.write_text('#!/bin/sh\ncd "${0%/*}"\n/bin/cat err >&2\n/bin/cat out\nread status < status\nexit $status\n')
        git.chmod(0o755)

    def git_says(self, text, status, out=b""):
        for name, data in (("err", text.encode()), ("out", out), ("status", b"%d\n" % status)):
            Path(self.folder, name).write_bytes(data)
        return mock.patch.dict(os.environ, {"PATH": self.folder})

    def test_no_secret_in_what_git_says_gets_into_a_message(self):
        bearer, word = "x" * 12, "short" + "-value"
        texts = [("error: external filter 'tool --password " + word + "' failed\n", word),
                 ("warning: tool --password " + word + "\n", word),
                 ("warning: Authorization: Bearer " + bearer + "\n", bearer),
                 ("fatal: curl -H 'Authorization: Bearer " + bearer + "'\n", bearer),
                 ("fatal: unable to access 'https://user:" + word + "@" + "host/x'\n", word)]
        gone = (self.OID + " missing\n").encode()
        calls = [(gitrun.run, (["x"],), 1, b""), (gitrun.read_all, (["x"],), 0, b""), (gitrun.read_all, (["x"],), 1, b""),
                 (gitrun.read_diff, (["x"],), 0, b""), (gitrun.read_diff, (["x"],), 1, b""), (gitrun.resolve, ("main",), 128, b""),
                 (gitrun.is_commit, (self.OID,), 0, gone), (gitrun.is_commit, (self.OID,), 128, b"")]
        for text, secret in texts:
            for call, args, status, out in calls:
                with self.subTest(call=call.__name__, status=status, text=text), self.git_says(text, status, out):
                    with self.assertRaises(Problem) as ctx:
                        call(tempfile.gettempdir(), *args)
                    self.assertTrue(str(ctx.exception).startswith("git failed: " + text[:6]), str(ctx.exception))
                    self.assertIn("***", str(ctx.exception))
                    self.assertNotIn(secret, str(ctx.exception))

    def test_only_what_git_says_decides_whether_it_was_silent(self):
        for text, silent in (("", 1), ("hint: x\n", 1), ("\x1b\n", None)):
            with self.git_says(text, 1), self.assertRaises(gitrun.GitExit) as ctx:
                gitrun.run(tempfile.gettempdir(), ["x"])
            self.assertEqual(ctx.exception.silent, silent, repr(text))

    def test_a_name_is_shown_whole_and_on_one_line(self):
        name = "token=" + "abc" + "123\nx"
        with self.git_says("", 0), self.assertRaises(Problem) as ctx:
            gitrun.resolve(tempfile.gettempdir(), name)
        self.assertEqual(str(ctx.exception), 'git failed: no full commit id for "%s"' % name.replace("\n", "\\u000a"))
        with self.assertRaises(Problem) as ctx:
            gitrun.run(os.path.join(tempfile.gettempdir(), "no\nfolder"), ["x"])
        self.assertRegex(str(ctx.exception), r'^git failed: No such file or directory: ".*no\\u000afolder"$')


if __name__ == "__main__":
    unittest.main()
