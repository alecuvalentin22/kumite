import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import io
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import walkthrough_fixture as fixture  # noqa: E402
from kumite_walkthrough import cli, cover, describe, gaps, model, select  # noqa: E402
from test_walkthrough_gaps import change, tour_of  # noqa: E402

TOOL = str(ROOT / "tools" / "walkthrough.py")
CONTROL = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]")
EVIL = "a\x1b[2J\u202e\rb"  # clears a screen, turns the reading order round, goes back on the line
BIG = {"a.py": "1\n", "b.py": "old\n"}, {"a.py": "2\n", "b.py": "new\n"}


def tool(*args, **kw):
    """(exit code, standard output, standard error) of the command, run as a user runs it."""
    done = subprocess.run([sys.executable, TOOL] + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60,
                          **dict({"input": b""} if "stdin" not in kw else {}, **kw))
    return done.returncode, done.stdout.decode("utf-8"), done.stderr.decode("utf-8")


def closed_pipe():
    """The end of a pipe that nobody reads."""
    left, right = os.pipe()
    os.close(left)
    return right


def everything(folder):
    """Every file, link and folder below `folder`, the git folder and its index included; not HOME of the fixture,
    where the Python of macOS keeps the byte code of its own library."""
    out = {}
    for at, dirs, names in os.walk(folder, onerror=lambda err: (_ for _ in ()).throw(err)):
        if at == folder:
            dirs.remove("home")
        for path in (os.path.join(at, n) for n in dirs + names):
            st = os.lstat(path)
            out[path] = (st.st_mode, st.st_mtime_ns, Path(path).read_bytes() if os.path.isfile(path) else None)
    return out


class Base(unittest.TestCase):
    def saved(self, repo, tour):
        """The tour as a file beside the repo."""
        path = os.path.join(repo.dir, "t.json")
        Path(path).write_text(json.dumps(tour), encoding="utf-8")
        return path

    def made(self, before=BIG[0], after=BIG[1], source="worktree", leave=(), **more):
        """A repo with a change, what was read of it, and the path of a tour of it."""
        repo, got = change(self, before, after, source)
        return repo, got, self.saved(repo, tour_of(got, leave, **more))


class HunksTests(Base):
    def test_hunks_plain_output_exact(self):
        repo, got, _ = self.made({"a.py": "1\n2\n", "gone": "x\n"},
                                 {"a.py": "1\n3\n4\n", "gone": None, "x y.bin": b"\0", "tab\tname": "t\n", "\u202eright": "r\n"}, "range")
        code, out, err = tool("hunks", "--base", got.base, "--head", got.head, "--repo", repo.top)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.split("\n"), [
            "source: range", "base: " + got.base, "head: " + got.head, "diff_sha256: " + got.sha256,
            "tour: " + select.tour_path(repo.top, "range", got.base, got.head), "hunks: 5",
            "1,2 1,3 +2 -1 text a.py#1", "1,1 0,0 +0 -1 text gone#1", '0,0 1,1 +1 -0 text "tab\\u0009name#1"',
            "- - +0 -0 binary x y.bin#0", '0,0 1,1 +1 -0 text "\\u202eright#1"', ""])
        # what stands there is the id, also when it had to be written as a JSON string
        shown = [row.split(" ", 5)[5] for row in out.split("\n")[6:-1]]
        self.assertEqual([json.loads(x) if x.startswith('"') else x for x in shown], list(got.ids))

    def test_an_id_the_stream_cannot_write_is_a_json_string(self):
        repo, got, _ = self.made({}, {"\u00e9.py": "1\n"})
        code, out, _ = tool("hunks", "--worktree", "--repo", repo.top, env=dict(os.environ, PYTHONIOENCODING="ascii"))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.split("\n")[-2].split(" ", 5)[5]), got.ids[0])

        self.assertEqual(model.shown("\u202e\x7f"), '"\\u202e\\u007f"')

    def test_hunks_json_shape(self):
        repo, got, _ = self.made({"a.py": "1\n"}, {"a.py": "2\n", "e": "", "x.bin": b"\0", "\u202e\x7f": "r\n"})
        code, out, err = tool("hunks", "--worktree", "--json", "--repo", repo.top)
        self.assertEqual((code, err), (0, ""))
        self.assertNotRegex(out, CONTROL)
        top = json.loads(out)
        self.assertEqual(list(top), ["kumite_hunks", "source", "base", "diff_sha256", "tour", "hunks"])
        self.assertEqual((top["kumite_hunks"], top["source"], top["base"], top["diff_sha256"]), (1, "worktree", got.base, got.sha256))
        self.assertEqual([h["id"] for h in top["hunks"]], list(got.ids))
        for row in top["hunks"]:
            self.assertEqual(list(row), "id path n old_start old_count new_start new_count added removed kind".split())
        self.assertEqual({h["path"]: list(h.values())[2:] for h in top["hunks"] if h["n"] == 0 or h["path"] == "a.py"},
                         {"a.py": [1, 1, 1, 1, 1, 1, 1, "text"], "e": [0, None, None, None, None, 0, 0, "empty"],
                          "x.bin": [0, None, None, None, None, 0, 0, "binary"]})
        two = json.loads(tool("hunks", "--commit", repo.commit("two"), "--json", "--repo", repo.top)[1])
        self.assertEqual(list(two)[:4], ["kumite_hunks", "source", "base", "head"])

    def test_hunks_on_clean_tree(self):
        repo = fixture.make(self)
        repo.write("a", "1\n")
        repo.commit()
        code, out, err = tool("hunks", "--staged", "--repo", repo.top)
        self.assertEqual((code, err), (0, "walkthrough: the diff is empty; there is nothing to walk through\n"))
        self.assertTrue(out.endswith("\nhunks: 0\n"))

    def test_repo_flag_in_subfolder_gives_same_output(self):
        repo, _, _ = self.made({"kit/a": "1\n"}, {"kit/a": "2\n", "new": "n\n"})
        want = tool("hunks", "--worktree", "--repo", repo.top)
        self.assertIn("new#1", want[1])
        self.assertEqual(tool("hunks", "--worktree", "--repo", os.path.join(repo.top, "kit")), want)
        self.assertEqual(tool("hunks", "--worktree", cwd=os.path.join(repo.top, "kit")), want)  # the current folder


class CheckTests(Base):
    def test_exit_codes(self):
        repo, got, path = self.made()
        self.assertEqual(tool("check", path, "--repo", repo.top), (0, "walkthrough: ok, 2 stops, 2 hunks covered\n", ""))
        short = self.saved(repo, tour_of(got, ("b.py#1",)))
        self.assertEqual(tool("check", short, "--repo", repo.top), (1, "", "E-HUNK-UNCLAIMED b.py#1: no stop claims this hunk\n"))
        with tempfile.TemporaryDirectory() as away:
            self.assertEqual(tool("check", path, "--repo", away), (2, "", "walkthrough: not a git work tree: %s\n" % away))
        for args in ((), ("nope",), ("check", "--no"), ("hunks", "--work"), ("check", path, path)):
            code, out, err = tool(*args)
            self.assertEqual((code, out), (2, ""))
            self.assertRegex(err, r"\Awalkthrough: .*; see walkthrough --help\n\Z")
        self.assertEqual(tool("--help")[::2], (0, ""))

    def test_a_tour_inside_the_change_is_refused(self):
        repo, got, path = self.made()
        os.replace(path, os.path.join(repo.top, "t.json"))
        code, out, err = tool("check", "t.json", cwd=repo.top)
        self.assertEqual((code, out, err.split(":")[0]), (1, "", "E-SELF t.json"))

    def test_format(self):
        self.assertEqual(tool("format"), (0, describe.plain(), ""))
        self.assertEqual(tool("format", "--json"), (0, describe.as_json(), ""))

    def test_messages_of_these_commands_verbatim(self):
        repo = fixture.make(self)

        def says(message, *args):
            self.assertEqual(tool(*args, "--repo", repo.top), (2, "", "walkthrough: %s\n" % message))
        repo.write("a", "1\n")
        says("no commit yet: worktree and staged need HEAD", "hunks", "--worktree")
        root = repo.commit()
        says("commit %s has no parent; a root commit cannot be toured" % root, "hunks", "--commit", root)
        repo.git("checkout", "-q", "--orphan", "other")
        repo.commit("other")
        says("no merge base for main and HEAD", "hunks", "--since", "main")
        says("give exactly one of --base with --head, --since, --commit, --worktree or --staged", "hunks")
        says("no tour file at nope", "check", "nope")
        self.assertRegex(tool("hunks", "--commit", "nope", "--repo", repo.top)[2], r"\Awalkthrough: git failed: fatal: .* \(nope\)\n\Z")

    def test_moved_branch_does_not_change_check(self):
        repo, _, _ = self.made({"a.py": "1\n"}, {})
        repo.git("checkout", "-q", "-b", "work")
        repo.write("a.py", "2\n")
        repo.commit("work")
        got = json.loads(tool("hunks", "--since", "main", "--json", "--repo", repo.top)[1])
        tour = dict(describe.example(), **{k: got[k] for k in ("source", "base", "head", "diff_sha256")})
        tour["stops"][0]["hunks"] = [h["id"] for h in got["hunks"]]
        repo.write("a.py", "3\n")
        repo.commit("more")
        repo.git("branch", "-f", "main", "work")
        self.assertEqual(tool("check", self.saved(repo, tour), "--repo", repo.top)[0], 0)

    def test_index_bytes_unchanged_by_hunks_and_check(self):
        repo, _, path = self.made()
        os.utime(os.path.join(repo.top, "same"), (1, 1))  # git would like to write the new time into the index
        before = everything(repo.dir)
        self.assertEqual([tool(*args, "--repo", repo.top)[0] for args in (("hunks", "--worktree"), ("hunks", "--staged"), ("check", path))], [0, 0, 0])
        self.assertEqual(everything(repo.dir), before)

    def test_check_without_file_uses_git_dir_path(self):
        repo, got, path = self.made()
        folder = os.path.join(repo.top, ".git", "kumite")
        missing = tool("check", "--repo", repo.top)
        self.assertEqual(missing, (2, "", "walkthrough: no tour file at %s\n" % os.path.join(folder, "tour-*.json")))
        places = [re.search("(?m)^tour: (.*)$", tool("hunks", flag, "--repo", repo.top)[1]).group(1) for flag in ("--worktree", "--staged")]
        self.assertEqual(places, [os.path.join(folder, "tour-%s-%s.json" % (s, got.base[:12])) for s in ("worktree", "staged")])
        os.mkdir(folder)
        for place in places:
            Path(place).write_bytes(Path(path).read_bytes())
            code, _, err = tool("check", "--repo", repo.top)
            self.assertEqual((code, err), (0, "") if place == places[0] else (2, "walkthrough: 2 tour files in %s; give FILE\n" % folder))

    def test_folder_as_file_and_empty_input(self):
        repo, _, path = self.made()
        self.assertEqual(tool("check", repo.dir), (2, "", "walkthrough: cannot read %s: Is a directory\n" % repo.dir))
        Path(path).write_bytes(b"")
        for name in (path, "-"):
            code, out, err = tool("check", name, "--repo", repo.top)
            self.assertEqual((code, out), (1, ""))
            self.assertRegex(err, r"\AE-JSON [^\n]*\n\Z")

    def test_check_reads_dash(self):
        repo, got, path = self.made()
        for leave in ((), ("b.py#1",)):
            self.saved(repo, tour_of(got, leave))
            self.assertEqual(tool("check", "-", "--repo", repo.top, input=Path(path).read_bytes()), tool("check", path, "--repo", repo.top))

    def test_runs_from_another_folder(self):
        repo, _, path = self.made()
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        self.assertEqual(tool("check", "../t.json", cwd=repo.top, env=env)[0], 0)
        done = subprocess.run([sys.executable, "-B", "-m", "kumite_walkthrough", "check", path], cwd=repo.top, env=dict(env, PYTHONPATH=str(ROOT)), timeout=60,
                              stdout=subprocess.PIPE)
        self.assertEqual((done.returncode, done.stdout), (0, b"walkthrough: ok, 2 stops, 2 hunks covered\n"))

    def test_what_git_did_not_look_at_is_said_and_changes_no_code(self):
        repo, got, _ = self.made(after=dict(BIG[1], m=lambda repo: repo.git("update-index", "--assume-unchanged", "same")))
        path = self.saved(repo, tour_of(got))
        row = gaps.lines(cover.check(repo.top, Path(path).read_bytes(), path))[0][-1]
        said = "walkthrough: %s\n" % row.text
        self.assertIn("not compared: same ", said)
        self.assertEqual(tool("check", path, "--repo", repo.top), (0, "walkthrough: ok, 2 stops, 2 hunks covered\n", said))
        self.assertEqual(tool("hunks", "--worktree", "--repo", repo.top)[::2], (0, said))
        code, _, err = tool("check", self.saved(repo, tour_of(got, ("b.py#1",))), "--repo", repo.top)
        self.assertEqual((code, err), (1, "E-HUNK-UNCLAIMED b.py#1: no stop claims this hunk\n" + said))


class StreamTests(Base):
    def test_no_outside_text_reaches_standard_error_as_it_is(self):
        repo, got, path = self.made()
        self.saved(repo, tour_of(got, **{EVIL: 1}))
        for args in (("check", EVIL), ("check", path), ("check", "--" + EVIL), (EVIL,), ("hunks", "--since", EVIL), ("hunks", "--commit", "HEAD", "--repo", EVIL),
                     ("render", path, "--md", os.path.join(EVIL, "x"))):
            with self.subTest(args=args):
                code, out, err = tool(*args, cwd=repo.top)
                self.assertEqual((code, out), (1 if args[-1] == path or args[0] == "render" else 2, ""))
                (self.assertNotIn if "see walkthrough --help" in err else self.assertIn)("[2J", err)  # a usage error does not repeat it
                self.assertNotRegex(err, CONTROL)
                self.assertEqual(err.count("\n"), 1)

    def test_an_answer_that_nobody_can_read_is_no_pass(self):
        repo, _, path = self.made()
        for args in (("check", path), ("hunks", "--worktree"), ("format",), ("--help",)):
            with os.fdopen(closed_pipe(), "wb") as out:
                done = subprocess.run([sys.executable, TOOL] + list(args), cwd=repo.top, stdout=out, stderr=subprocess.PIPE, timeout=60)
            self.assertEqual((done.returncode, done.stderr), (2, b"walkthrough: cannot write standard output: Broken pipe\n"), args)
        with mock.patch.object(sys, "stdout", None), mock.patch.object(sys, "stderr", io.StringIO()) as err:
            self.assertEqual(cli.main(["format"]), 2)
        self.assertEqual(err.getvalue(), "walkthrough: cannot write standard output: it is closed\n")

    def test_errors_that_nobody_can_read_are_no_pass(self):
        repo, got, path = self.made(leave=("b.py#1",))
        for args in (("check", path), ("check", "nope")):
            with os.fdopen(closed_pipe(), "wb") as err:
                self.assertEqual(subprocess.run([sys.executable, TOOL] + list(args), cwd=repo.top, stderr=err, timeout=60).returncode, 2)
        with mock.patch.object(sys, "stderr", None):  # closed by the caller, who wants the code alone
            self.assertEqual(cli.main(["check", path, "--repo", repo.top]), 1)

    def test_a_stop_by_hand_and_a_fault_of_ours_are_no_verdict(self):
        _, _, path = self.made()
        for fault, said in ((KeyboardInterrupt(), "interrupted"), (KeyError(EVIL), "internal error: KeyError: 'a")):
            with mock.patch.object(cover, "check", side_effect=fault), mock.patch.object(sys, "stderr", io.StringIO()) as err:
                self.assertEqual(cli.main(["check", path]), 2)
            self.assertTrue(err.getvalue().startswith("walkthrough: " + said), err.getvalue())
            self.assertNotRegex(err.getvalue(), CONTROL)

    @unittest.skipIf(os.name == "nt", "sends a signal")
    def test_ctrl_c_while_the_tour_is_read(self):
        code = ("import os, runpy, sys; real = os.read; sys.argv = [%r, 'check', '-']\n"
                "os.read = lambda *a: (print('reads', flush=True), real(*a))[1]\nrunpy.run_path(sys.argv[0], run_name='__main__')" % TOOL)
        child = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        with child:
            self.assertEqual(child.stdout.readline(), b"reads\n")
            child.send_signal(signal.SIGINT)
            _, err = child.communicate(timeout=60)
        self.assertEqual((child.returncode, err), (2, b"walkthrough: interrupted\n"))


if __name__ == "__main__":
    unittest.main()
