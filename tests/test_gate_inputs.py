import contextlib
import hashlib
import io
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import gate_inputs  # noqa: E402

SOURCE = ROOT / "tools" / "gate_inputs.py"
DOC = (ROOT / "docs" / "gate-inputs.md").read_text(encoding="utf-8")
SECRET = "zebra-words"                     # in every input file here; no output may hold it
FIFO = hasattr(os, "mkfifo")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class Case(unittest.TestCase):
    """A repository with two commits, and a folder beside it with the inputs and good pins."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        clean = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
        clean.update(HOME=str(self.root), XDG_CONFIG_HOME=str(self.root), GIT_CONFIG_NOSYSTEM="1")
        patch = mock.patch.dict(os.environ, clean, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.repo, self.gate = self.root / "worktree", self.root / "gate"
        self.gate.mkdir()
        self.git("init", "-q", str(self.repo), at=self.root)
        self.base = self.commit("one")
        self.head = self.commit("two")
        self.go = "- Go: %s for %s" % (SECRET, self.head)
        self.ran = "check ran, exit 0, %s" % self.head
        self.pins = {"version": 1, "repo": "../worktree", "base": self.base, "head": self.head,
                     "files": {"spec.md": self.file("spec.md", "spec %s\n" % SECRET)},
                     "addenda": {"add.md": self.file("add.md", "addendum %s\n" % SECRET)},
                     "go": {"file": "log.md", "line": self.go},
                     "environment_check": {"file": "env.txt", "line": self.ran}}
        self.file("log.md", "# Log\n%s\nmore\n" % self.go)
        self.file("env.txt", self.ran + "\n")

    def git(self, *args, at=None):
        done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t", "-c", "protocol.file.allow=always",
                               "-C", str(at or self.repo)] + list(args), check=True, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        return done.stdout.decode("utf-8").strip()

    def commit(self, text, at=None):
        (Path(at or self.repo) / "code.txt").write_text(text + "\n", encoding="utf-8")
        self.git("add", "-A", at=at)
        self.git("commit", "-q", "-m", text, at=at)
        return self.git("rev-parse", "HEAD", at=at)

    def file(self, name, text):
        data = text.encode("utf-8")
        (self.gate / name).write_bytes(data)
        return sha256(data)

    def save(self, text=None):
        path = self.gate / "pins.json"
        path.write_text(json.dumps(self.pins) if text is None else text, encoding="utf-8")
        return path

    def run_tool(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = gate_inputs.main([str(arg) for arg in argv] or [str(self.save())])
        self.assertNotIn(SECRET, out.getvalue() + err.getvalue())
        return code, out.getvalue(), err.getvalue()

    def holds(self, pins=7):
        code, out, err = self.run_tool()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("ok: %d pins hold for %s" % (pins, self.head), out)
        return out

    def refused(self, *starts):
        """Exit 1, no `ok`, and one line for each of `starts`: (the pin, a part of what was found)."""
        code, out, err = self.run_tool()
        lines = err.splitlines()
        self.assertEqual((code, len(lines)), (1, len(starts)), err)
        self.assertNotIn("ok:", out)
        for line, (pin, found) in zip(lines, starts):
            self.assertTrue(line.startswith("refused: %s: expected " % pin), line)
            self.assertIn(found, line.partition(", found ")[2])

    def invalid(self, reason, text=None):
        code, out, err = self.run_tool(self.save(text))
        self.assertEqual((code, out, err.count("\n")), (2, "", 1), err)
        self.assertIn(reason, err)


class PastCase(Case):
    def test_a_spec_corrected_twice_stops_the_gate_before_the_slow_step(self):
        old, started = self.pins["files"]["spec.md"], self.gate / "slow-step-started"
        script = self.gate / "gate.sh"
        first = re.search(r"```sh\n(.*?)```", DOC, re.DOTALL).group(1)
        first = first.replace("python3 ", shlex.quote(sys.executable) + " ").replace("<kit>", shlex.quote(str(ROOT)))
        script.write_text(first + ": > slow-step-started\n", encoding="utf-8")

        def gate():
            (self.gate / "gate-pins.json").write_text(json.dumps(self.pins), encoding="utf-8")
            return subprocess.run(["sh", "gate.sh"], cwd=str(self.gate), stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, timeout=60)
        self.file("spec.md", "first correction\n")
        new = self.file("spec.md", "second correction\n")
        done = gate()
        self.assertEqual(done.returncode, 1)
        self.assertEqual(done.stderr.decode().split("\n"),
                         ["refused: files spec.md: expected %s, found %s" % (old, new), ""])
        self.assertFalse(started.exists())
        self.pins["files"]["spec.md"] = new
        self.assertEqual(gate().returncode, 0)
        self.assertTrue(started.exists())


class PinTests(Case):
    def test_good_pins_and_absolute_paths(self):
        self.holds()
        self.pins["repo"] = str(self.repo)
        self.pins["files"] = {str(self.gate / "spec.md"): self.pins["files"]["spec.md"]}
        self.holds()

    def test_every_bad_pin_has_its_line(self):
        self.commit("three")
        (self.repo / "new").write_text("", encoding="utf-8")
        self.pins["base"] = "a" * 40
        for name in ("spec.md", "add.md", "log.md", "env.txt"):
            self.file(name, "other\n")
        self.refused(("head", self.git("rev-parse", "HEAD")), ("worktree", "1 changed"), ("base", "no such commit"),
                     ("files spec.md", sha256(b"other\n")), ("addenda add.md", sha256(b"other\n")),
                     ("go log.md", "no such line"), ("environment_check env.txt", "no such line"))

    def test_inputs_that_are_no_readable_regular_file(self):
        inputs = (("files", "spec.md"), ("addenda", "add.md"), ("go", "log.md"), ("environment_check", "env.txt"))

        paths = [self.gate / name for _, name in inputs]
        kept = [path.read_bytes() for path in paths]

        def each(reason, make, unmake=os.unlink):
            for path in paths:
                path.unlink()
                make(str(path))
            self.refused(*[("%s %s" % pair, reason) for pair in inputs])
            for path, data in zip(paths, kept):
                unmake(str(path))
                path.write_bytes(data)
            self.holds()
        each("FileNotFoundError", lambda path: None, lambda path: None)
        each("FileNotFoundError", lambda path: os.symlink(path + ".gone", path))
        each("cannot read the file", os.mkdir, os.rmdir)
        each("not a regular file", lambda path: os.symlink(os.devnull, path))
        if FIFO:
            each("not a regular file", os.mkfifo)
        for path in paths:                     # the allowed twin: a link to a regular file
            path.rename(path.with_suffix(".real"))
            path.symlink_to(path.with_suffix(".real"))
        self.holds()
        if os.name != "nt" and os.geteuid():
            for path in paths:
                path.chmod(0)
            self.refused(*[("%s %s" % pair, "PermissionError") for pair in inputs])

    def test_only_an_addendum_must_not_be_empty(self):
        self.pins["files"]["spec.md"] = self.file("spec.md", "")
        self.holds()
        self.pins["addenda"]["add.md"] = self.file("add.md", "")
        self.refused(("addenda add.md", "an empty file"))
        self.pins["addenda"] = {}
        self.holds(6)

    def test_the_go_and_the_environment_check(self):
        for key, name in (("go", "log.md"), ("environment_check", "env.txt")):
            line, pin = self.pins[key]["line"], "%s %s" % (key, name)
            for text in (line, "a\r\n%s\r\nb" % line, "a\n%s\n" % line):
                self.file(name, text)
                self.holds()
            for text in ("not yet: " + line, line + " is withdrawn", line + " ", "\t" + line):
                self.file(name, text + "\n")
                self.refused((pin, "only a part of a longer line"))
            self.file(name, line.replace(self.head, self.base) + "\n")
            self.refused((pin, "no such line"))
            for other in (self.base, self.head[:12], self.head + "0", "x" + self.head):
                self.pins[key]["line"] = line.replace(self.head, other)      # there, but for another head
                self.file(name, self.pins[key]["line"] + "\n")
                self.refused((pin, "a pinned line without that sha"))
            self.pins[key]["line"] = line + "\ud800"         # JSON can hold it, UTF-8 cannot
            self.file(name, line + "\n")
            self.refused((pin, "no such line"))
            self.pins[key]["line"] = line
            self.holds()

    def test_a_reason_is_printed_and_never_ok(self):
        self.pins["go"] = "no go is\nneeded"
        self.assertIn("go: not checked: no go is\\nneeded\n", self.holds(6))
        self.pins["environment_check"] = "same machine"
        self.assertIn("environment_check: not checked: same machine\n", self.holds(5))
        self.file("spec.md", "other")
        self.assertIn("go: not checked: ", self.run_tool()[1])

    def test_control_characters_in_a_name_are_escaped(self):
        self.pins["files"]["a\x1b[2J\nok: \u2028"] = "0" * 64
        code, out, err = self.run_tool()
        self.assertEqual((code, out, err.count("\n")), (1, "", 1))
        self.assertIn("files a\\x1b[2J\\nok: \\u2028: expected", err)


class HeadTests(Case):
    def test_the_worktree_is_clean(self):
        ignore = self.repo / ".git" / "info" / "exclude"
        ignore.write_text("ignored\n", encoding="utf-8")
        (self.repo / "ignored").write_text("", encoding="utf-8")
        self.holds()
        self.git("config", "status.showUntrackedFiles", "no")
        (self.repo / "new").write_text("", encoding="utf-8")
        self.refused(("worktree", "1 changed or untracked, the first: ?? new"))
        self.git("add", "new")
        self.refused(("worktree", "A  new"))
        self.git("reset", "-q", "--hard")
        self.holds()
        (self.repo / "code.txt").write_text("changed\n", encoding="utf-8")
        self.refused(("worktree", " M code.txt"))

    def test_the_base_is_an_ancestor_of_the_head(self):
        self.pins["base"] = self.head
        self.holds()
        self.git("checkout", "-q", "-b", "side", self.base)
        side = self.commit("side")
        self.git("checkout", "-q", "--detach", self.head)
        self.pins["base"] = side
        self.refused(("base", "no ancestor"))
        self.git("replace", "--graft", self.head, side)      # a local replacement changes no answer
        self.refused(("base", "no ancestor"))
        self.pins["base"] = self.git("rev-parse", "HEAD^{tree}")
        self.refused(("base", "git rev-parse failed"))

    def test_a_folder_that_is_no_top_of_a_worktree(self):
        (self.repo / "below").mkdir()
        self.pins["repo"] = "../worktree/below"
        self.refused(("head", "not the top of a worktree"))
        for repo in ("../gate", "../gone"):
            self.pins["repo"] = repo
            self.refused(*[(pin, "failed (exit 128)") for pin in ("head", "worktree", "base")])

    def test_git_that_does_not_run_or_takes_too_long(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired("git", 10)):
            with mock.patch.object(subprocess, "run", side_effect=error) as run:
                self.refused(*[(pin, "git did not run") for pin in ("head", "worktree", "base")])
            for call in run.call_args_list:
                self.assertEqual(call[1]["timeout"], 10)
                self.assertNotIn("shell", call[1])
                self.assertEqual(call[1]["env"]["GIT_NO_LAZY_FETCH"], "1")

    def test_the_environment_leads_git_nowhere_else(self):
        with mock.patch.dict(os.environ, GIT_DIR=str(self.root / "gone"), GIT_INDEX_FILE=str(self.root / "gone")):
            self.holds()

    def program(self, name):
        """A program that leaves a file when it runs, then does what `cat` does."""
        path = self.root / name
        path.write_text("#!/bin/sh\n: > %s\ncat\n" % shlex.quote(str(path) + ".ran"), encoding="utf-8")
        path.chmod(0o755)
        return str(path)

    @unittest.skipIf(os.name == "nt", "the programs are shell scripts")
    def test_no_program_of_the_repository_or_of_its_submodule_is_started(self):
        self.git("init", "-q", str(self.root / "part"), at=self.root)
        self.commit("part", at=self.root / "part")
        self.git("submodule", "add", "-q", str(self.root / "part"), "part")
        (self.repo / ".gitattributes").write_text("*.txt filter=own.one\n", encoding="utf-8")
        self.head = self.pins["head"] = self.commit("three")
        self.pins["go"] = self.pins["environment_check"] = "none"
        part = self.repo / "part"
        attributes = Path(self.git("rev-parse", "--absolute-git-dir", at=part)) / "info" / "attributes"
        attributes.parent.mkdir(exist_ok=True)
        attributes.write_text("*.txt filter=sub\n", encoding="utf-8")
        for folder, name, kind in ((self.repo, "own.one", "clean"), (part, "sub", "process")):
            self.git("config", "core.fsmonitor", self.program(name + ".fsmonitor"), at=folder)
            self.git("config", "filter.%s.%s" % (name, kind), self.program(name + "." + kind), at=folder)
            os.utime(str(folder / "code.txt"), (1, 1))       # git must read the file again
        self.git("config", "filter.own.one.required", "true")
        self.holds(5)
        self.assertEqual(list(self.root.glob("*.ran")), [])
        self.git("status")                     # the twin: a plain git starts them
        self.assertEqual(sorted(path.name for path in self.root.glob("*.ran")),
                         ["own.one.clean.ran", "own.one.fsmonitor.ran", "sub.fsmonitor.ran", "sub.process.ran"])
        (part / "new").write_text("", encoding="utf-8")
        self.refused(("worktree", "?? new"))
        (part / "new").unlink()
        self.commit("later", at=part)
        self.refused(("worktree", " M part"))

    def test_a_filter_name_that_cannot_be_turned_off(self):
        self.git("config", "filter.a=b.clean", "cat")
        self.refused(("worktree", "cannot be turned off"))


class PinsFileTests(Case):
    def test_wrong_values(self):
        good, upper = json.dumps(self.pins), self.head.upper().replace("0", "A")
        record = {"file": "log.md", "line": self.go}
        for key, values in {
                "version": (2, True, 1.0, "1", None), "repo": ("", 1, None), "base": (self.base[:12], None, 1),
                "head": (self.head + "0", self.head + "\n", upper, "HEAD"),
                "files": ({}, [], None, {"a": "0" * 63}, {"a": "0" * 64 + "\n"}, {"a": 1}, {"": "0" * 64},
                          {"a": "G" * 64}),
                "addenda": ([], None, "none", {"a": None}),
                "go": (None, "", " \n", [], {}, 1, False, dict(record, more=1), {"file": "log.md"},
                       dict(record, line=1), dict(record, line=""), dict(record, line=self.go + "\n"),
                       dict(record, file=""))}.items():
            for value in values:
                for name in ("go", "environment_check") if key == "go" else (key,):
                    with self.subTest(key=name, value=value):
                        self.pins = json.loads(good)
                        self.pins[name] = value
                        self.invalid(name)

    def test_keys(self):
        for key in list(self.pins):
            value = self.pins.pop(key)
            self.invalid("has no key " + key)
            self.pins[key] = value
        self.pins[SECRET] = 1
        self.invalid("has an unknown key")
        del self.pins[SECRET]
        text = json.dumps(self.pins)
        self.invalid("a key appears twice", text[:-1] + ', "version": 1}')
        self.invalid("a key appears twice", text.replace('"files": {', '"files": {"spec.md": "%s", ' % ("0" * 64)))
        self.holds()

    def test_a_pins_file_that_is_no_json_object_or_cannot_be_read(self):
        for text in ("", "{", "[]", "null", "NaN", "[" * 100000, json.dumps(self.pins) + "x"):
            self.invalid("pins.json: ", text)
        path = self.save()
        path.write_bytes(b"\xff")
        self.assertEqual(self.run_tool(path)[0], 2)
        bad = [self.gate / "gone", self.gate, os.devnull, ""]
        if FIFO:
            os.mkfifo(str(self.gate / "fifo"))
            bad.append(self.gate / "fifo")
        for path in bad:
            code, out, err = self.run_tool(path)
            self.assertEqual((code, out, err.count("\n")), (2, "", 1))


class CommandTests(Case):
    def test_usage_errors_and_help(self):
        path = self.save()
        for argv in ([path, path], [path, "--update"], [path, "--write"], ["--"]):
            code, out, err = self.run_tool(*argv)
            self.assertEqual((code, out, err.count("\n")), (2, "", 1))
            self.assertIn("usage error", err)
        code, out, _ = self.run_tool("--help")
        self.assertEqual(code, 0)
        for words in ("not a gate result", "Check the pins again after\nany change", "writes no file"):
            self.assertIn(words, out)

    def test_nothing_is_written_and_it_is_fast(self):
        os.utime(str(self.repo / "code.txt"), (1, 1))        # a plain git status would write the index

        def state():
            return {str(path): (path.lstat().st_mtime_ns, path.is_file() and path.read_bytes())
                    for path in self.root.rglob("*")}
        path = self.save()
        before, started = state(), time.monotonic()
        done = subprocess.run([sys.executable, str(SOURCE), str(path)], cwd=str(self.gate), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=60)
        self.assertLess(time.monotonic() - started, 5)       # wide, for a loaded machine; the aim is one second
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.assertEqual(state(), before)

    def test_a_line_that_cannot_be_written_or_an_unknown_error_is_2(self):
        path = self.save()
        with mock.patch.object(gate_inputs, "put", return_value=False):
            self.assertEqual(self.run_tool(path)[0], 2)
        with mock.patch.object(gate_inputs, "compare", side_effect=RuntimeError(SECRET)):
            self.assertEqual(self.run_tool(path), (2, "", "error: internal: RuntimeError\n"))

    def test_the_example_of_the_doc(self):
        text = re.search(r"```json\n(.*?)```", DOC, re.DOTALL).group(1)
        self.file("log.md", "- Go: gate for %s\n" % self.head)
        for name, value in (("base sha", self.base), ("head sha", self.head),
                            ("sha256 of spec.md", self.pins["files"]["spec.md"]),
                            ("sha256 of addendum-1.md", self.file("addendum-1.md", "one\n"))):
            self.assertIn("<%s>" % name, text)
            text = text.replace("<%s>" % name, value)
        code, out, err = self.run_tool(self.save(text))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("environment_check: not checked: the gate runs on this machine", out)
        self.assertLessEqual(len(DOC.splitlines()), 60)


if __name__ == "__main__":
    unittest.main()
