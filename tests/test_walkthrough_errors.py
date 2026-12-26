"""No failure of git, a file or a parse may read as "ok", "absent" or "covered". Every place that could hide one is
in a list here, with the reason why it does not; a new one makes a test fail until somebody has looked at it."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import ast
import collections
import io
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import Problem, cli, cover, model, viewer_plain  # noqa: E402

OWN = "kumite_walkthrough"
RAISES = "raises a Problem"
STATUS = "git's silent status is the answer no; any other failure is raised"
# (file, function, what is caught): (how many handlers, why no failure is hidden there)
HANDLERS = {
    ("cli.py", "_put", "OSError"): (1, "raised again"),
    ("cli.py", "_out", "OSError"): (1, RAISES),
    ("cli.py", "_err", "OSError"): (1, RAISES),
    ("cli.py", "_show", "ValueError"): (1, "no JSON string, so no form of an id: a Problem"),
    ("cli.py", "_full_screen", "ImportError"): (1, "the plain viewer, and a line that says so"),
    ("cli.py", "_walk", "popup.Ended"): (1, "a signal that ends the run, raised again: exit code 2"),
    ("cli.py", "_walk", "KeyboardInterrupt"): (1, "Ctrl-C leaves the viewer; the code is that of the check"),
    ("cli.py", "_walk", "BrokenPipeError"): (1, "the reader has left; the code is that of the check"),
    ("cli.py", "_walk", "OSError"): (1, RAISES),
    ("cli.py", "_coded", "Problem"): (2, "exit code 2; the second: nobody can be told, the code stays 2"),
    ("cli.py", "_coded", "KeyboardInterrupt"): (1, "exit code 2"),
    ("cli.py", "_coded", "Exception"): (1, "exit code 2"),
    ("cover.py", "_itself.stat", "OSError"): (1, RAISES),
    ("demo.py", "_make", "OSError"): (2, RAISES),
    ("demo.py", "_shown", "OSError"): (1, RAISES),
    ("demo.py", "_remove", "OSError"): (1, "a line that names the folder, and exit code 2"),
    ("diagram.py", "can_encode", "(UnicodeEncodeError, LookupError)"): (1, "display: plain characters for the boxes"),
    ("diff.py", "path_text", "UnicodeDecodeError"): (1, "the path is written with escapes"),
    ("files.py", "read", "FileNotFoundError"): (1, RAISES),
    ("files.py", "read", "(OSError, ValueError)"): (2, RAISES),
    ("files.py", "_walk", "FileNotFoundError"): (1, "a new output file; a folder that is missing is raised"),
    ("files.py", "write", "FileExistsError"): (1, RAISES),
    ("files.py", "write", "OSError"): (1, RAISES),
    ("files.py", "_checked", "(OSError, ValueError)"): (1, RAISES),
    ("files.py", "_checked", "OSError"): (1, RAISES),
    ("files.py", "_look", "(OSError, ValueError)"): (1, RAISES),
    ("files.py", "_outside_or_ignored", "gitrun.GitExit"): (1, STATUS + "; here no refuses the write"),
    ("files.py", "_remove", "OSError"): (1, "collected, then a Problem"),
    ("gitrun.py", "_call", "subprocess.TimeoutExpired"): (1, RAISES),
    ("gitrun.py", "_call", "BaseException"): (1, "git is ended, then raised again"),
    ("gitrun.py", "_end", "OSError"): (1, "nothing is left to kill"),
    ("gitrun.py", "_end", "subprocess.TimeoutExpired"): (1, "_call raises in any case"),
    ("gitrun.py", "_call", "(OSError, ValueError)"): (1, RAISES),
    ("gitrun.py", "top", "GitExit"): (1, RAISES),
    ("model.py", "_code", "(AttributeError, TypeError, LookupError)"): (1, "display: ASCII, which every stream can write"),
    ("model.py", "_plain", "UnicodeError"): (1, "display: the character is shown as its number"),
    ("model.py", "load", "UnicodeDecodeError"): (1, "E-JSON"),
    ("model.py", "load", "(ValueError, RecursionError)"): (1, "E-JSON"),
    ("popup.py", "_tmux", "(OSError, subprocess.TimeoutExpired)"): (1, RAISES),
    ("popup.py", "_folder", "OSError"): (2, RAISES),
    ("popup.py", "_write", "OSError"): (1, RAISES),
    ("popup.py", "_read", "FileNotFoundError"): (1, "not written yet; without a status the end is a Problem"),
    ("popup.py", "_read", "OSError"): (1, RAISES),
    ("popup.py", "_made", "OSError"): (1, "not a folder of the outer run: refused with a Problem"),
    ("popup.py", "_alive", "(ProcessLookupError, PermissionError)"): (1, "the viewer is gone; without a status that is a Problem"),
    ("select.py", "_resolve", "gitrun.GitExit"): (1, RAISES),
    ("select.py", "_merge_base", "gitrun.GitExit"): (1, "both ways raise a Problem"),
    ("select.py", "find_tour", "FileNotFoundError"): (1, "no folder, so no tour file: a Problem"),
    ("select.py", "find_tour", "OSError"): (1, RAISES),
    ("snapshot.py", "_copy", "FileNotFoundError"): (1, "no index: git reads an empty one, as it would by itself"),
    ("snapshot.py", "private_index", "OSError"): (3, RAISES),
    ("sources.py", "head_commit", "gitrun.GitExit"): (1, "both ways raise a Problem"),
    ("sources.py", "_unborn", "gitrun.GitExit"): (1, "False: head_commit then raises the first failure"),
    ("sources.py", "_on_disk", "OSError"): (1, "absent only for the codes that say so; the rest is a Problem"),
    ("sources.py", "_content", "OSError"): (1, RAISES),
    ("speech.py", "_kill_group", "OSError"): (1, "nothing is left to kill"),
    ("speech.py", "_kill", "OSError"): (1, "stop() waits for the end and gives False without it"),
    ("speech.py", "Speaker.speak", "OSError"): (1, "speech is no part of the check"),
    ("speech.py", "Speaker._write", "(OSError, ValueError)"): (1, "speech is no part of the check"),
    ("speech.py", "Speaker.stop", "subprocess.TimeoutExpired"): (1, "stop() gives False"),
    ("term.py", "enable_windows_escapes", "(ImportError, AttributeError, OSError)"): (1, "display: no colours"),
    ("term.py", "use_color", "(AttributeError, ValueError)"): (1, "display: no colours"),
    ("term.py", "open_keys", "OSError"): (1, RAISES),
    ("untracked.py", "from_disk", "OSError"): (1, RAISES),
    ("viewer_curses.py", "refusal", "lib.error"): (1, "the terminal type is not known: the plain viewer, and a line that says so"),
    ("viewer_curses.py", "Viewer._put", "self.lib.error"): (1, "display: the row ends with a mark, and the status line says so"),
    ("viewer_curses.py", "_styles", "lib.error"): (1, "display: colours on black"),
    ("viewer_plain.py", "_run", "(OSError, ValueError)"): (1, RAISES),
}
# Names of calls that turn an error into "no", into an empty list or into another path; and the three tests
# for digits that take characters int() refuses.
HIDING = set("exists lexists isdir isfile islink ismount isjunction is_file is_dir is_symlink is_mount access suppress realpath resolve "
             "glob iglob rglob walk isdigit isdecimal isnumeric".split())
CALLS = {
    ("files.py", "_checked", "access"): (1, "no refuses the write"),
    ("select.py", "_resolve", "resolve"): (1, "gitrun.resolve, not a path: it raises"),
    ("snapshot.py", "_folder", "realpath"): (1, "a path it cannot resolve makes the stat after it fail, or the mkdtemp"),
    ("sources.py", "head_commit", "resolve"): (1, "gitrun.resolve, not a path: it raises"),
}


def sources():
    """(file name, tree) of the package and the tool; a file that cannot be read is an error."""
    names = [os.path.join(OWN, n) for n in os.listdir(str(ROOT / OWN)) if n.endswith(".py")] + [os.path.join("tools", "walkthrough.py")]
    return [(os.path.basename(n), ast.parse((ROOT / n).read_text(encoding="utf-8"))) for n in sorted(names)]


def nodes(tree, inside=""):
    """(dotted name of the function or class around it, node) for every node."""
    for node in ast.iter_child_nodes(tree):
        yield inside, node
        named = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        for found in nodes(node, (inside + "." if inside else "") + node.name if named else inside):
            yield found


def handlers(tree):
    return [(where, ast.unparse(node.type) if node.type else "everything") for where, node in nodes(tree) if isinstance(node, ast.ExceptHandler)]


def hiding(tree):
    """Each use of a name of HIDING, called or not, and each errors="ignore"."""
    found = []
    for where, node in nodes(tree):
        name = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else node.name if isinstance(node, ast.alias) else ""
        if name.split(".")[-1] in HIDING:
            found.append((where, name.split(".")[-1]))
        if isinstance(node, ast.Constant) and node.value == "ignore":
            found.append((where, "ignore"))
    return found


class ErrorSweepTests(unittest.TestCase):
    def listed(self, look, allowed):
        found = collections.Counter((name,) + spot for name, tree in sources() for spot in look(tree))
        self.assertEqual(dict(found), {spot: count for spot, (count, _) in allowed.items()})

    def test_the_files_are_found(self):
        self.assertLessEqual({"gitrun.py", "cli.py", "__main__.py", "walkthrough.py"}, {name for name, _ in sources()})

    def test_every_handler_is_in_the_list(self):
        self.listed(handlers, HANDLERS)

    def test_no_call_that_hides_an_error(self):
        self.listed(hiding, CALLS)

    def test_the_sweep_sees_what_it_looks_for(self):
        bad = ast.parse("import os\nfrom os.path import exists\nclass A:\n    def f(self, p):\n        try:\n            p.glob('x')\n"
                        "        except (OSError, ValueError):\n            pass\n        try:\n            b''.decode('ascii', 'ignore')\n"
                        "        except:\n            return map(os.path.isfile, p) or '1'.isdigit()\n")
        self.assertEqual(handlers(bad), [("A.f", "(OSError, ValueError)"), ("A.f", "everything")])
        self.assertEqual(sorted(hiding(bad)), [("", "exists"), ("A.f", "glob"), ("A.f", "ignore"), ("A.f", "isdigit"), ("A.f", "isfile")])

    def test_only_one_place_writes_to_standard_error_or_ends_the_program(self):
        uses = {(name, where) for name, tree in sources() for where, node in nodes(tree)
                if isinstance(node, ast.Attribute) and node.attr == "stderr" and ast.unparse(node.value) == "sys"}
        speech = ("speech.py", "Speaker.__init__")  # a sentence of ours with no outside text; the commands give a notice of their own
        popup = ("popup.py", "report.work")  # sets its encoding, writes nothing
        self.assertEqual(uses, {("cli.py", "_err"), ("cli.py", "main"), popup, speech})
        names = {(name, where) for name, tree in sources() for where, node in nodes(tree) if isinstance(node, ast.Name) and node.id in ("print", "input", "exit", "quit")}
        self.assertEqual(names, {speech})
        ends = {name for name, tree in sources() for _, node in nodes(tree) if isinstance(node, ast.Attribute) and node.attr in ("exit", "_exit")}
        self.assertEqual(ends, {"__main__.py", "walkthrough.py"})



class SaidTests(unittest.TestCase):
    """What another program or an exception says is masked and one clean line, at each place that passes it on."""

    def test_each_place(self):
        for form, value in (("tool --password %s", "short" + "-value"), ("Authorization: Bearer %s", "x" * 12)):
            says = form % value + "\n\x1b[2J"
            fail = mock.Mock(side_effect=OSError(5, says))

            def main(*argv, **streams):
                err = io.StringIO()
                with mock.patch.multiple(sys, **dict({"stderr": err}, **streams)):
                    self.assertEqual(cli.main(list(argv)), 2)
                return err.getvalue()

            def problem(call, *args):
                with self.assertRaises(Problem) as got:
                    call(*args)
                return str(got.exception)
            shut = types.SimpleNamespace(write=fail, flush=fail, fileno=lambda: 1, encoding="utf-8")
            with mock.patch.object(cli, "_drop"):
                texts = {"output": main("format", stdout=shut)}
                with mock.patch.object(sys, "stderr", shut):
                    texts["error output"] = problem(cli._err, "x")
                with mock.patch.object(viewer_plain, "run", fail), mock.patch.object(cover, "again"):
                    texts["view"] = problem(cli._walk, None, None, types.SimpleNamespace(plain=True, auto=False, auto_seconds=20, speak=False, no_speak=True))
            with mock.patch.object(cli.describe, "plain", side_effect=RuntimeError(says)):
                texts["internal"] = main("format")
            with mock.patch.object(viewer_plain, "Pages"), mock.patch.object(viewer_plain, "Player", return_value=mock.Mock(screen="stop")), mock.patch.object(viewer_plain, "_write"):
                keys = mock.Mock(readline=fail)
                texts["keys"] = problem(viewer_plain.run, mock.MagicMock(), keys, io.StringIO())
            with mock.patch.object(cover.os, "lstat", fail):
                texts["tour file"] = problem(cover._itself, ".", {"source": "worktree", "base": "0"}, "tour.json")
            with mock.patch.object(model.json, "loads", side_effect=ValueError(says)):
                texts["tour text"] = model.load(b"{}")[1][0].text
            for place, text in texts.items():
                with self.subTest(place=place, form=form):
                    self.assertIn("***", text)
                    self.assertNotIn(value, text)
                    self.assertNotRegex(text.rstrip("\n"), "[\n\x1b]")


if __name__ == "__main__":
    unittest.main()
