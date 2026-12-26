import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import functools
import hashlib
import io
import json
import os
import re
import shlex
import shutil
import stat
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


def there(path):
    """Whether `path` is there. Any other error comes out: it is no proof that nothing was written."""
    try:
        os.lstat(str(path))
    except FileNotFoundError:
        return False
    return True


def files_below(folder):
    """The names of all files below `folder`; every error comes out."""
    names = []
    for name in os.listdir(str(folder)):
        path = os.path.join(str(folder), name)
        names += files_below(path) if stat.S_ISDIR(os.lstat(path).st_mode) else [name]
    return names


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class Case(unittest.TestCase):
    """A repository with two commits, and a folder beside it with the inputs and good pins."""
    made = None                                # (folder, base, head): made once, copied for each test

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
        if Case.made is None:
            shared = tempfile.TemporaryDirectory()
            unittest.addModuleCleanup(shared.cleanup)
            unittest.addModuleCleanup(setattr, Case, "made", None)
            self.git("init", "-q", "--template=", shared.name, at=self.root)
            Case.made = [shared.name] + [self.commit(text, at=shared.name) for text in ("one", "two")]
        first, self.base, self.head = Case.made
        shutil.copytree(first, str(self.repo))
        self.go = "- Go: %s for %s" % (SECRET, self.head)
        ran = "check ran, exit 0, %s, %s" % (SECRET, self.head)
        self.pins = {"version": 1, "repo": "../worktree", "base": self.base, "head": self.head,
                     "files": {"spec.md": self.file("spec.md", "spec %s\n" % SECRET)},
                     "addenda": {"add.md": self.file("add.md", "addendum %s\n" % SECRET)},
                     "go": {"file": "log.md", "line": self.go}, "environment_check": {"file": "env.txt", "line": ran}}
        self.file("log.md", "# Log\n%s\nmore\n" % self.go)
        self.file("env.txt", ran + "\n")

    def git(self, *args, at=None):
        done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t", "-c", "protocol.file.allow=always",
                               "-C", str(at or self.repo)] + list(args), check=True, stdin=subprocess.DEVNULL,
                              capture_output=True)
        return done.stdout.decode("utf-8").strip()

    def commit(self, text, at=None):
        (Path(at or self.repo) / "code.txt").write_text("%s %s\n" % (text, SECRET), encoding="utf-8")
        self.git("add", "-A", at=at)
        self.git("commit", "-q", "-m", text, at=at)
        return self.git("rev-parse", "HEAD", at=at)

    def file(self, name, text):
        (self.gate / name).write_bytes(text.encode("utf-8"))
        return sha256(text.encode("utf-8"))

    def repository_stays(self):
        """From here on only the inputs change, so each question to git is asked once."""
        patch = mock.patch.object(gate_inputs, "git", functools.lru_cache(None)(gate_inputs.git))
        patch.start()
        self.addCleanup(patch.stop)

    def save(self, text=None):
        self.file("pins.json", json.dumps(self.pins) if text is None else text)
        return self.gate / "pins.json"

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
        self.unusable(reason, self.save(text))

    def unusable(self, reason, *argv):
        code, out, err = self.run_tool(*argv)
        self.assertEqual((code, out, err.count("\n")), (2, "", 1), err)
        self.assertIn(reason, err)


class PastCase(Case):
    def test_a_spec_corrected_twice_stops_the_gate_before_the_slow_step(self):
        old, started = self.pins["files"]["spec.md"], self.gate / "slow-step-started"
        first = re.search(r"```sh\n(.*?)```", DOC, re.DOTALL).group(1)
        first = first.replace("python3 ", shlex.quote(sys.executable) + " ").replace("<kit>", shlex.quote(str(ROOT)))
        self.file("gate.sh", first + ": > slow-step-started\n")

        def gate():
            self.file("gate-pins.json", json.dumps(self.pins))
            return subprocess.run(["sh", "gate.sh"], cwd=str(self.gate), capture_output=True, timeout=60)
        self.file("spec.md", "first correction\n")
        new = self.file("spec.md", "second correction\n")
        done = gate()
        self.assertEqual((done.returncode, done.stderr.decode()),
                         (1, "refused: files spec.md: expected %s, found %s\n" % (old, new)))
        self.assertFalse(there(started))
        self.pins["files"]["spec.md"] = new
        self.assertEqual(gate().returncode, 0)
        self.assertTrue(there(started))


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
            self.file(name, "other %s\n" % SECRET)
        other = sha256(b"other %s\n" % SECRET.encode())
        self.refused(("head", self.git("rev-parse", "HEAD")), ("worktree", "1 changed"), ("base", "no such commit"),
                     ("files spec.md", other), ("addenda add.md", other),
                     ("go log.md", "no such line"), ("environment_check env.txt", "no such line"))

    def test_inputs_are_found_from_the_folder_that_really_holds_the_pins_file(self):
        away, path = self.root / "away" / "deep", self.save()
        away.mkdir(parents=True)
        (self.gate / "below").mkdir()
        for name, target in (("link", self.gate), ("below", self.gate / "below"), ("link.json", path)):
            (away / name).symlink_to(target, target_is_directory=target != path)
        (away / "pins.json").write_text("{}", encoding="utf-8")        # not the file that `below/../pins.json` names
        for given in (path, away / "link" / "pins.json", away / "link.json", str(away / "below") + "/../pins.json"):
            self.assertEqual(self.run_tool(given)[::2], (0, ""), given)
        self.unusable("FileNotFoundError", str(self.gate / "gone") + "/../pins.json")
        for real in ("pins.json", "link.json"):          # another file; a link that was not followed
            with mock.patch.object(Path, "resolve", return_value=away / real):
                self.unusable("its real path is another file", away / "link.json")
        (away / "pins.json").unlink()
        os.link(str(path), str(away / "pins.json"))      # now `below/../pins.json` is one file in both folders
        self.unusable("it has 2 names (hard links), not one", str(away / "below") + "/../pins.json")
        for change in (os.unlink, functools.partial(os.link, str(path))):      # between the first look and the last
            with mock.patch.object(Path, "resolve", lambda *_, **__: change(str(away / "pins.json")) or path):
                self.unusable("it has 2 names (hard links), not one", path)
        os.unlink(str(away / "pins.json"))
        self.assertEqual(self.run_tool(away / "link" / "pins.json")[0], 0)
        def broken(*_, **__):
            raise PermissionError(13, "x")
        with mock.patch.object(os, "readlink", broken):          # a link on the way that cannot be read
            self.unusable("cannot find the file (PermissionError)", away / "link" / "pins.json")

    def test_inputs_that_are_no_readable_regular_file(self):
        self.repository_stays()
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
        if hasattr(os, "mkfifo"):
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
        self.repository_stays()
        self.pins["files"]["spec.md"] = self.file("spec.md", "")
        self.holds()
        self.pins["addenda"]["add.md"] = self.file("add.md", "")
        self.refused(("addenda add.md", "an empty file"))
        self.pins["addenda"] = {}
        self.holds(6)

    def test_the_go_and_the_environment_check(self):
        self.repository_stays()
        head, base = self.head, self.base
        for key, name in (("go", "log.md"), ("environment_check", "env.txt")):
            line = self.pins[key]["line"]
            part, none, end = "only a part of a longer line", "no such line", line + " is withdrawn"
            cases = [(line, text, None) for text in (line, "a\r\n%s\r\nb" % line, "a\n%s\n" % line)]
            cases += [(line, text + "\n", part) for text in ("not yet: " + line, end, line + " ", "\t" + line)]
            cases += [(line, line.replace(head, base), none), (line + "\ud800", line, none)]      # JSON can hold \ud800
            for other in (base, head[:12], head + "0", "x" + head):      # the line is there, but for another head
                cases.append((line.replace(head, other),) * 2 + ("a pinned line without that sha",))
            for other in (base, "x" + base.upper(), "a" * 40):           # beside the head
                cases.append(("%s, not %s" % (line, other),) * 2 + ("a pinned line that names another full sha too",))
            for other in (base[:39], base + "0", "a" * 64, head, head.upper()):
                cases.append(("%s, %s" % (line, other),) * 2 + (None,))
            for pinned, text, found in cases + cases[:1]:
                with self.subTest(key=key, found=found):
                    self.pins[key]["line"] = pinned
                    self.file(name, text)
                    self.refused(("%s %s" % (key, name), found)) if found else self.holds()

    def test_a_reason_is_printed_and_never_ok(self):
        self.pins["go"] = "no go is\nneeded"
        go, last = "go: not checked: no go is\\nneeded\n", "ok: %d pins hold for " + self.head + "; this is not a gate result\n"
        self.assertEqual(self.holds(6), go + last % 6)         # the whole output: no `go: ok` beside the reason
        self.pins["environment_check"] = "same machine"
        both = go + "environment_check: not checked: same machine\n"
        self.assertEqual(self.holds(5), both + last % 5)
        self.file("spec.md", "other")
        self.assertEqual(self.run_tool()[1], both)

    def test_control_characters_in_a_name_are_escaped(self):
        self.pins["files"]["a\x1b[2J\nok: \u2028"] = "0" * 64
        self.refused((r"files a\x1b[2J\nok: \u2028", "FileNotFoundError"))       # exit 1, one line, no `ok:` on stdout


class HeadTests(Case):
    def test_the_worktree_is_clean(self):
        self.file("ignore", "ignored\n")
        self.git("config", "core.excludesFile", str(self.gate / "ignore"))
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
        self.git("config", "filter.a=b.clean", "cat")        # a filter with a name that no `-c` can turn off
        self.refused(("worktree", "cannot be turned off"))

    @unittest.skipIf(os.name == "nt" or not os.geteuid(), "the mode of a folder stops nobody")
    def test_a_warning_of_git_status_refuses(self):
        closed = self.repo / "closed"
        closed.mkdir()
        (closed / "new").write_text("", encoding="utf-8")
        self.addCleanup(closed.chmod, 0o755)
        closed.chmod(0)
        self.assertEqual(self.git("status", "--porcelain"), "")        # exit 0, and a warning on stderr
        self.refused(("worktree", "git status failed (exit 0)"))

    def test_the_worktree_and_then_the_head_are_read_again_as_the_last_two(self):
        moves = [self.base, self.head]         # HEAD during the second look at the worktree, and during the first
        with mock.patch.object(gate_inputs, "check_clean",
                               lambda repo: self.git("checkout", "-q", "--detach", moves.pop()) or None):
            self.refused(("head", self.base))
        self.git("checkout", "-q", "--detach", self.head)
        # Wrong version: both are read again before the second look at the files and records. So the change comes only
        # with the second look at the last record.
        for change, wrong in ((lambda: self.git("checkout", "-q", "--detach", self.base), ("head", self.base)),
                              (lambda: (self.repo / "new").touch(), ("worktree", "?? new"))):
            looks = []

            def last(path, *_):
                if path.endswith("env.txt"):
                    looks.append(path)
                    if len(looks) == 2:
                        change()
            with self.subTest(wrong=wrong[0]), mock.patch.object(gate_inputs, "check_record", last):
                self.refused(wrong)
                self.assertEqual(len(looks), 2)
            self.git("checkout", "-q", "--detach", self.head)

    def test_an_input_that_changes_for_good_during_the_check_is_refused(self):
        real = gate_inputs.check_record
        for name, pin in (("spec.md", "files spec.md"), ("add.md", "addenda add.md"), ("log.md", "go log.md"),
                          ("env.txt", "environment_check env.txt")):
            text = (self.gate / name).read_bytes()

            def last(path, *args):             # after the last record: every input was read once
                found = real(path, *args)
                if path.endswith("env.txt"):
                    self.file(name, "corrected\n")
                return found
            with self.subTest(name=name), mock.patch.object(gate_inputs, "check_record", last):
                self.refused((pin, ""))
            (self.gate / name).write_bytes(text)
            self.holds()

    def test_a_base_that_is_cut_off_during_the_check_is_refused(self):
        shallow = self.repo / ".git" / "shallow"

        def last(path, *_):
            if path.endswith("env.txt"):
                shallow.write_text(self.head + "\n", encoding="utf-8")        # the head has no parent any more
        with mock.patch.object(gate_inputs, "check_record", last):
            self.refused(("base", "no ancestor"))
        shallow.unlink()
        self.holds()

    def test_a_setting_of_the_repository_hides_no_change_and_no_graft(self):
        code = self.repo / "code.txt"
        for name in ("core.trustctime false", "core.checkStat minimal", "advice.graftFileDeprecated false"):
            self.git("config", *name.split())
        os.utime(str(code), (1, 1))
        self.git("status")
        self.holds()
        time.sleep(1.1)                        # git may compare whole seconds
        code.write_bytes(b"x" * code.stat().st_size)
        os.utime(str(code), (1, 1))
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.refused(("worktree", " M code.txt"))
        (self.repo / ".git" / "info").mkdir(exist_ok=True)
        (self.repo / ".git" / "info" / "grafts").write_text("%s %s\n" % (self.head, self.base), encoding="utf-8")
        self.refused(*[(pin, "failed (exit 0)") for pin in ("head", "worktree", "base")])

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
            self.assertEqual([(how["timeout"], how["env"]["GIT_NO_LAZY_FETCH"], "shell" in how)
                              for _, how in run.call_args_list], [(10, "1", False)] * 3)     # and nothing is read again

    def test_the_environment_leads_git_nowhere_else_and_no_trace_is_written(self):
        with mock.patch.dict(os.environ, GIT_DIR=str(self.root / "gone"), GIT_INDEX_FILE=str(self.root / "gone")):
            self.holds()
        traces = [self.root / kind for kind in ("normal", "event", "perf")]        # the configuration asks for them
        for path in traces:
            self.git("config", "--global", "trace2.%sTarget" % path.name, str(path))
        self.git("status")                     # the twin: a plain git writes them
        for path in traces:
            path.unlink()
        self.holds()
        self.assertEqual({path.name for path in traces} & set(os.listdir(str(self.root))), set())

    def program(self, name):
        """A program that leaves a file when it runs, then does what `cat` does."""
        path = self.root / name
        path.write_text("#!/bin/sh\n: > %s\ncat\n" % shlex.quote(str(path) + ".ran"), encoding="utf-8")
        path.chmod(0o755)
        return str(path)

    def add_submodule(self):
        self.git("submodule", "add", "-q", str(Case.made[0]), "part")
        (self.repo / ".gitattributes").write_text("*.txt filter=own.one\n", encoding="utf-8")
        self.head = self.pins["head"] = self.commit("three")
        self.pins["go"] = self.pins["environment_check"] = "none"
        return self.repo / "part"

    def test_a_submodule_is_skipped_only_when_it_is_proven_not_checked_out(self):
        part = self.add_submodule()
        self.holds(5)
        real = os.lstat

        def lstat(path, *args, **more):
            if str(path).endswith(os.path.join("part", ".git")):
                raise OSError(5, "x")
            return real(path, *args, **more)
        with mock.patch.object(os, "lstat", lstat):
            self.refused(("worktree", "cannot see whether the submodule is checked out"))
        if os.name != "nt" and os.geteuid():
            part.chmod(0)
            self.refused(("worktree", ""))
            part.chmod(0o755)
        link = (part / ".git").read_bytes()
        (part / ".git").unlink()
        self.assertEqual(self.git("status", "--porcelain"), "")        # git itself says nothing
        self.refused(("worktree", "part: a submodule folder with files but no .git"))
        (part / ".git").write_bytes(link)
        self.holds(5)
        self.git("submodule", "deinit", "-q", "-f", "part")
        self.holds(5)                          # an empty folder

    def test_a_submodule_whose_work_tree_is_elsewhere_is_refused(self):
        part, away = self.add_submodule(), self.root / "away"
        self.holds(5)
        kept = self.git("config", "core.worktree", at=part)
        shutil.copytree(str(part), str(away))
        (part / "new").write_text("", encoding="utf-8")
        self.git("config", "core.worktree", str(away), at=part)
        self.refused(("worktree", ""))
        self.git("config", "core.worktree", str(self.root), at=part)       # a folder above it: git runs there
        self.refused(("worktree", "part: not the top of a worktree"))
        self.git("--git-dir=" + str(self.repo / ".git" / "modules" / "part"), "config", "core.worktree", kept, at=self.root)
        self.refused(("worktree", "?? new"))
        (part / "new").unlink()
        self.holds(5)

    @unittest.skipIf(os.name == "nt", "the programs are shell scripts")
    def test_no_program_of_the_repository_or_of_its_submodule_is_started(self):
        part = self.add_submodule()
        self.file("attributes", "*.txt filter=sub\n")
        self.git("config", "core.attributesFile", str(self.gate / "attributes"), at=part)
        for folder, name, kind in ((self.repo, "own.one", "clean"), (part, "sub", "process")):
            self.git("config", "core.fsmonitor", self.program(name + ".fsmonitor"), at=folder)
            self.git("config", "filter.%s.%s" % (name, kind), self.program(name + "." + kind), at=folder)
            os.utime(str(folder / "code.txt"), (1, 1))       # git must read the file again
        self.git("config", "filter.own.one.required", "true")
        self.holds(5)
        def ran():
            return sorted(name for name in os.listdir(str(self.root)) if name.endswith(".ran"))
        self.assertEqual(ran(), [])
        self.git("status")                     # the twin: a plain git starts them
        self.assertEqual(ran(), ["own.one.clean.ran", "own.one.fsmonitor.ran", "sub.fsmonitor.ran", "sub.process.ran"])
        (part / "new").write_text("", encoding="utf-8")
        self.refused(("worktree", "?? new"))
        (part / "new").unlink()
        self.commit("later", at=part)
        self.refused(("worktree", " M part"))


class PinsFileTests(Case):
    def test_wrong_values(self):
        upper, record = self.head.upper().replace("0", "A"), self.pins["go"]
        values_of = {
                "version": (2, True, 1.0, "1", None), "repo": ("", 1, None), "base": (self.base[:12], None, 1),
                "head": (self.head + "0", self.head + "\n", upper, "HEAD"),
                "files": ({}, [], None, {"a": "0" * 63}, {"a": "0" * 64 + "\n"}, {"a": 1}, {"": "0" * 64}),
                "addenda": ([], None, "none", {"a": None}, {"a": "G" * 64}),
                "go": (None, "", " \n", [], {}, 1, False, dict(record, more=1), {"file": "log.md"},
                       *[dict(record, line=line) for line in (1, "", self.go + "\n")], dict(record, file=""))}
        values_of["environment_check"] = values_of["go"]
        for name, value in [(name, value) for name, values in values_of.items() for value in values]:
            with self.subTest(key=name, value=value):
                self.invalid(name, json.dumps(dict(self.pins, **{name: value})))

    def test_keys(self):
        for key in list(self.pins):
            self.invalid("has no key " + key, json.dumps({k: value for k, value in self.pins.items() if k != key}))
        self.invalid("has an unknown key", json.dumps(dict(self.pins, **{SECRET: 1})))
        text = json.dumps(self.pins)
        self.invalid("a key appears twice", text[:-1] + ', "version": 1}')
        self.invalid("a key appears twice", text.replace('"files": {', '"files": {"spec.md": "%s", ' % ("0" * 64)))
        self.holds()

    def test_a_pins_file_that_is_no_json_object_or_cannot_be_read(self):
        for text in ("", "{", "[]", "null", "NaN", "[" * 100000, json.dumps(self.pins) + "x"):
            self.invalid("pins.json: ", text)
        (self.gate / "bytes").write_bytes(b"\xff")
        bad = [self.gate / "bytes", self.gate / "gone", self.gate, os.devnull, ""]
        if hasattr(os, "mkfifo"):
            bad.append(self.gate / "fifo")
            os.mkfifo(str(bad[-1]))
        for path in bad:
            self.unusable("error: ", path)


class CommandTests(Case):
    def test_usage_errors_and_help(self):
        path = self.save()
        for argv in ([path, path], [path, "--update"], [path, "--write"], ["--"],
                     ["--", "--help"], ["gone.json", "--help"], [path, "-h"], ["--help", "--help"]):
            self.unusable("usage error", *argv)
        code, out, _ = self.run_tool("--help")
        self.assertEqual((code, self.run_tool("-h")[:2]), (0, (0, out)))
        self.assertIn("One that is added during the check can run", DOC)
        for words in ("not a gate result", "added during the check", "pins again after\nany change", "writes no file"):
            self.assertIn(words, out)

    def test_nothing_is_written_and_it_is_fast(self):
        os.utime(str(self.repo / "code.txt"), (1, 1))        # a plain git status would write the index
        def state(found, folder):              # the whole temporary HOME; no error is caught
            with os.scandir(folder) as entries:
                for path in [entry.path for entry in entries]:
                    seen = os.lstat(path)
                    found[path] = (seen.st_mtime_ns, stat.S_ISREG(seen.st_mode) and Path(path).read_bytes())
                    if stat.S_ISDIR(seen.st_mode):
                        state(found, path)
            return {**found, home: os.lstat(home).st_mtime_ns}         # a file made and deleted changes this time
        path, home = self.save(), str(self.root)
        os.environ["PYTHONDONTWRITEBYTECODE"] = "1"          # some Pythons keep the bytecode of their library in HOME
        before, times = state({}, home), []
        for _ in range(3):                     # the best of three: another program can slow one run down
            started = time.monotonic()
            done = subprocess.run([sys.executable, SOURCE, "pins.json"], cwd=self.gate, capture_output=True, timeout=60)
            times.append(time.monotonic() - started)
            self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.assertLess(min(times), 1)
        self.assertEqual(state({}, home), before)
        self.file("spec.md", "corrected\n")
        before = state({}, home)
        self.assertEqual(self.run_tool(path)[0], 1)
        self.assertEqual(state({}, home), before)            # an old pin is never refreshed
        self.assertRaises(FileNotFoundError, state, {}, home + "/gone")
        del os.environ["PYTHONDONTWRITEBYTECODE"]
        os.environ["PYTHONPYCACHEPREFIX"] = str(self.root / "cache")
        subprocess.run([sys.executable, SOURCE, "--help"], check=True, capture_output=True, timeout=60)
        names = {name.partition(".")[0] for name in files_below(self.root / "cache") if name.endswith(".pyc")}
        self.assertIn("subprocess", names)     # the twin: Python itself keeps its library there
        tools = {name[:-3] for name in os.listdir(str(SOURCE.parent)) if name.endswith(".py")}
        self.assertIn("gate_inputs", tools)
        self.assertEqual(names & tools, set())
        for name in ("listdir", "lstat"):      # what cannot be looked at is no proof
            with mock.patch.object(os, name, side_effect=PermissionError):
                self.assertRaises(PermissionError, files_below, self.root / "cache")
        with mock.patch.object(os, "lstat", side_effect=PermissionError):
            self.assertRaises(PermissionError, there, self.root)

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
        self.assertIn("Printed: `<key>: not checked: <reason>`.", DOC)
        self.assertLessEqual(len(DOC.splitlines()), 60)


if __name__ == "__main__":
    unittest.main()
