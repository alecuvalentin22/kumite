import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import hashlib
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import walkthrough_fixture as fixture  # noqa: E402
from kumite_walkthrough import Problem, diff, gitrun, popup, speech, viewer_curses  # noqa: E402

ID = re.compile(r"^([0-9a-f]{40}|[0-9a-f]{64})$")
LINES = "".join("line %d\n" % i for i in range(1, 31))


def two_commits(case, fmt=None):
    repo = fixture.make(case, fmt)
    repo.write("a.py", LINES)
    base = repo.commit("one")
    repo.write("a.py", LINES.replace("line 2\n", "two\n"))
    return repo, base, repo.commit("two")


def summary(repo, base, head):
    text = gitrun.range_text(repo.top, base, head)
    return diff.digest(text), [h.id for h in diff.parse(text)]


class GitRunTests(unittest.TestCase):
    def test_names_resolve_once_to_full_ids(self):
        repo, base, head = two_commits(self)
        repo.git("branch", "feature")
        first = gitrun.resolve(repo.top, "feature")
        self.assertEqual(first, head)
        self.assertRegex(first, ID)
        before = summary(repo, base, first)
        repo.write("a.py", "moved\n")
        repo.git("branch", "-f", "feature", repo.commit("three"))
        self.assertNotEqual(gitrun.resolve(repo.top, "feature"), first)
        self.assertEqual(summary(repo, base, first), before)
        self.assertTrue(gitrun.is_commit(repo.top, first))
        repo.git("tag", "-a", "-m", "t", "v1", first)
        self.assertFalse(gitrun.is_commit(repo.top, repo.git("rev-parse", "v1")))
        with self.assertRaises(Problem) as ctx:
            gitrun.resolve(repo.top, "nope")
        self.assertTrue(str(ctx.exception).startswith("git failed: "))

    def test_sha256_repo_ids_are_accepted(self):
        try:
            repo, base, head = two_commits(self, "sha256")
        except Problem:
            self.skipTest("this git cannot init --object-format=sha256")
        self.assertEqual((len(base), len(head)), (64, 64))
        self.assertEqual(summary(repo, base, head)[1], ["a.py#1"])

    def test_top_folder_from_a_subfolder(self):
        repo = fixture.make(self)
        repo.write("sub/x.txt", "x\n")
        self.assertEqual(gitrun.top(os.path.join(repo.top, "sub")), repo.top)
        with tempfile.TemporaryDirectory() as plain:
            with self.assertRaises(Problem) as ctx:
                gitrun.top(plain)
        self.assertTrue(str(ctx.exception).startswith("not a git work tree: "))

    def test_git_location_variables_do_not_move_the_read(self):
        repo, base, head = two_commits(self)
        other, _, _ = two_commits(self)
        empty = os.path.join(other.dir, "empty-index")
        Path(empty).write_bytes(b"")
        want = summary(repo, base, head)
        with mock.patch.dict(os.environ, {"GIT_DIR": os.path.join(other.top, ".git"),
                                          "GIT_WORK_TREE": other.top, "GIT_INDEX_FILE": empty}):
            self.assertEqual(summary(repo, base, head), want)

    def test_only_the_variables_for_settings_and_programs_are_passed_on(self):
        # Wrong version: GIT_DISCOVERY_ACROSS_FILESYSTEM is kept, and a folder on another disk gets the repository above it.
        kept = {"GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM", "GIT_ATTR_NOSYSTEM", "GIT_EXEC_PATH"}
        gone = {"GIT_DISCOVERY_ACROSS_FILESYSTEM", "GIT_CEILING_DIRECTORIES", "GIT_DIR", "GIT_CONFIG_COUNT", "GIT_TRACE"}
        env = gitrun.git_env(dict.fromkeys(kept | gone | {"HOME"}, "x"))
        self.assertEqual({name for name, value in env.items() if value == "x"}, kept | {"HOME"})
        self.assertEqual(gone & set(env), set())

    def test_no_trace_is_written_that_the_settings_of_the_user_ask_for(self):
        repo, base, head = two_commits(self)
        want = summary(repo, base, head)
        settings = os.path.join(repo.dir, "settings")
        traces = [os.path.join(repo.dir, kind) for kind in ("normal", "event", "perf")]
        for path in traces:
            repo.git("config", "--file", settings, "trace2.%sTarget" % os.path.basename(path), path)
        with mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": settings}):
            subprocess.run(["git", "status"], cwd=repo.top, stdout=subprocess.DEVNULL, check=True)
            for path in traces:                 # the twin: a plain git writes them
                os.unlink(path)
            self.assertEqual(summary(repo, base, head), want)
        self.assertEqual([path for path in traces if os.path.exists(path)], [])

    def test_hostile_repo_config_gives_same_hash(self):
        repo, base, head = two_commits(self)
        want = summary(repo, base, head)
        order = os.path.join(repo.dir, "order")
        Path(order).write_text("z*\n")
        for key, value in (("diff.algorithm", "patience"), ("diff.context", "9"), ("diff.noprefix", "true"),
                           ("diff.mnemonicPrefix", "true"), ("diff.renames", "copies"), ("diff.orderFile", order),
                           ("diff.external", "false"), ("diff.interHunkContext", "5"),
                           ("diff.suppressBlankEmpty", "true"), ("diff.ignoreSubmodules", "all"),
                           ("core.bigFileThreshold", "1"), ("diff.up.textconv", "false"),
                           ("diff.fn.xfuncname", "^line (.*)$")):
            repo.git("config", key, value)
        repo.write(".git/info/attributes", "*.py diff=up\n*.txt diff=fn\n")
        self.assertEqual(summary(repo, base, head), want)

    def test_small_big_file_threshold_keeps_text_hunks(self):
        repo = fixture.make(self)
        for name in "abc":
            repo.write(name + ".txt", LINES)
        base = repo.commit("one")
        repo.git("config", "core.bigFileThreshold", "1")
        for name in "abc":
            repo.write(name + ".txt", LINES.replace("line 2\n", "x\n").replace("line 20\n", "y\n"))
        text = gitrun.range_text(repo.top, base, repo.commit("two"))
        hunks = diff.parse(text)
        self.assertEqual([(h.kind, h.id) for h in hunks][:2], [("text", "a.txt#1"), ("text", "a.txt#2")])
        self.assertEqual(len(hunks), 6)
        self.assertNotIn(b"Binary files ", text)

    def test_binary_block_holds_the_content_hash_line(self):
        repo = fixture.make(self)
        repo.write("b.bin", b"\0one")
        repo.write("gone.bin", b"\0gone")
        base = repo.commit("one")
        repo.write("b.bin", b"\0two")
        os.remove(os.path.join(repo.top, "gone.bin"))
        head = repo.commit("two")
        text = gitrun.range_text(repo.top, base, head)
        pin = b"kumite-content-sha256 " + hashlib.sha256(b"\0two").hexdigest().encode() + b"\n"
        blocks = {b.split(b"\n")[0]: b for b in text.split(b"diff --git ")[1:]}
        self.assertTrue(blocks[b"a/b.bin b/b.bin"].endswith(b"differ\n" + pin))
        self.assertTrue(blocks[b"a/gone.bin b/gone.bin"].endswith(b"differ\nkumite-content-sha256 -\n"))
        repo.write("b.bin", b"\0three")
        other = gitrun.range_text(repo.top, base, repo.commit("three"))
        self.assertNotEqual(diff.digest(text), diff.digest(other))

    def test_same_commit_gives_no_hunks(self):
        repo, base, head = two_commits(self)
        text = gitrun.range_text(repo.top, head, head)
        self.assertEqual((diff.parse(text), diff.digest(text)), ([], hashlib.sha256(b"").hexdigest()))

    def test_fixture_ignores_user_git_files(self):
        _, base, head = two_commits(self)
        want = summary(*two_commits(self))
        home = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, home, True)
        os.makedirs(os.path.join(home, "git"))
        for name, text in ((".gitconfig", "[broken\n"),  # every git call that reads it fails
                           ("git/ignore", "*.py\n"), ("git/attributes", "* -diff\n")):
            Path(home, name).write_text(text)
        with mock.patch.dict(os.environ, {"HOME": home, "XDG_CONFIG_HOME": home, "GIT_DEFAULT_HASH": "sha256"}):
            repo, b2, h2 = two_commits(self)
            self.assertRegex(b2, ID)
            self.assertEqual((len(b2), len(h2)), (40, 40))
            self.assertEqual(summary(repo, b2, h2), want)
            self.assertEqual(want[1], ["a.py#1"])

    def program(self, text):
        """A folder that holds only a `git` made of this shell text, as the whole PATH."""
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        path = Path(folder, "git")
        path.write_text("#!/bin/sh\n" + text)
        path.chmod(0o755)
        return mock.patch.dict(os.environ, {"PATH": folder})

    def fails(self, start, call, *args):
        with self.assertRaises(Problem) as ctx:
            call(*args)
        self.assertTrue(str(ctx.exception).startswith(start), str(ctx.exception))

    def test_only_an_answer_of_git_means_no_work_tree(self):
        repo = fixture.make(self)
        self.fails("not a git work tree: ", gitrun.top, os.path.join(repo.top, ".git"))
        self.fails("git failed: ", gitrun.top, os.path.join(repo.top, "no-such-folder"))
        with mock.patch.dict(os.environ, {"PATH": os.path.join(repo.dir, "home")}):
            self.fails("git failed: ", gitrun.top, repo.top)
            self.fails("git failed: ", gitrun.is_commit, repo.top, "1" * 40)

    @unittest.skipIf(os.name == "nt", "needs a shell script as git")
    def test_a_signal_or_a_time_out_is_a_failure_of_git(self):
        repo = fixture.make(self)
        with self.program("kill -9 $$\n"):
            self.fails("git failed: stopped by signal 9", gitrun.top, repo.top)
            self.fails("git failed: stopped by signal 9", gitrun.is_commit, repo.top, "1" * 40)
        with self.program("exec /bin/sleep 20\n"), mock.patch.object(gitrun, "TIMEOUT", 0.2):
            self.fails("git failed: no answer", gitrun.top, repo.top)

    def helper(self, repo, line, stop=None):
        """Calls a git that starts a helper with `line`, which writes its number to the file $P. The wait for git
        begins when the helper runs. Gives (number of the helper, what was raised, the seconds of the wait, the child)."""
        note, seen = os.path.join(repo.dir, "pid"), []
        real = subprocess.Popen.communicate

        def communicate(child, *args, **kw):
            end = time.monotonic() + 20
            while not (os.path.exists(note) and Path(note).read_text().endswith("\n")):
                self.assertLess(time.monotonic(), end, "the helper did not start")
                time.sleep(0.01)
            pid = int(Path(note).read_text())
            self.addCleanup(self.kill, pid)
            seen.extend((pid, child, time.monotonic()))
            if stop:
                raise stop
            return real(child, *args, **kw)
        with self.program("P='%s'\n%s\nwait\n" % (note, line)), mock.patch.object(gitrun, "TIMEOUT", 0.2), \
                mock.patch.object(subprocess.Popen, "communicate", communicate), self.assertRaises(BaseException) as ctx:
            gitrun.run(repo.top, ["x"])
        return seen[0], ctx.exception, time.monotonic() - seen[2], seen[1]

    def kill(self, pid):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def gone(self, pid):
        """Is the helper gone within a second? It sleeps for longer, so not by itself."""
        for _ in range(100):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return True
            time.sleep(0.01)
        return False

    @unittest.skipIf(os.name == "nt", "on Windows git itself is killed")
    def test_what_git_started_is_gone_after_a_time_out_or_ctrl_c(self):
        for stop in (None, KeyboardInterrupt()):
            with self.subTest(stop=stop):
                pid, err, _, child = self.helper(fixture.make(self), '/bin/sleep 8 & echo $! > "$P"', stop)
                self.assertTrue(self.gone(pid))
                self.assertIsNotNone(child.returncode)
                if stop:
                    self.assertIs(err, stop)
                else:
                    self.assertEqual((type(err), str(err)), (Problem, "git failed: no answer after 0.2 seconds"))

    def signalled(self, place, numbers, work):
        """work() under popup.signals(), with the signals sent at the end of a part of Popen: "_execute_child" is over once
        the child runs, "__init__" when the caller is about to get it. Gives (the child, what was raised, the handlers right after that)."""
        real, seen, after = getattr(subprocess.Popen, place), [], []

        def part(child, *args, **kw):
            real(child, *args, **kw)
            seen.append(child)
            self.addCleanup(self.kill, child.pid)
            for number in numbers:
                os.kill(os.getpid(), number)
        before = [signal.getsignal(n) for n in popup.SIGNALS]
        mask = signal.pthread_sigmask(signal.SIG_BLOCK, ())
        with self.assertRaises(BaseException) as ctx, popup.signals(), mock.patch.object(subprocess.Popen, place, part):
            try:
                work()
            finally:
                after.extend(signal.getsignal(n) for n in popup.SIGNALS)
        self.assertEqual([signal.getsignal(n) for n in popup.SIGNALS], before)
        self.assertEqual(signal.pthread_sigmask(signal.SIG_BLOCK, ()), mask)
        return seen[0], ctx.exception, after

    def cases(self):
        """(place, signals, what they raise): the first of two counts."""
        for place in ("_execute_child", "__init__"):
            for number in popup.SIGNALS:
                yield place, (number,), KeyboardInterrupt if number == signal.SIGINT else popup.Ended
            yield place, (signal.SIGTERM, signal.SIGINT), popup.Ended

    @unittest.skipIf(os.name == "nt", "a signal to itself ends a process of Windows")
    def test_a_signal_while_git_is_started_ends_that_git(self):
        repo = fixture.make(self)
        for place, numbers, want in self.cases():
            with self.subTest(place=place, numbers=numbers), self.program("exec /bin/sleep 20\n"):
                child, err, after = self.signalled(place, numbers, lambda: gitrun.run(repo.top, ["x"]))
                self.assertTrue(self.gone(child.pid), "git still runs")
                self.assertIs(type(err), want)
                self.assertEqual(after, [popup._late] * len(popup.SIGNALS))  # no second signal cuts the way out short
                self.assertTrue(child.stdout.closed and child.stderr.closed)

    @unittest.skipIf(os.name == "nt", "a signal to itself ends a process of Windows")
    def test_a_signal_while_say_is_started_leaves_it_to_stop(self):
        with tempfile.TemporaryDirectory() as folder:
            say = Path(folder, "say")
            say.write_text("#!/bin/sh\nexec /bin/sleep 20\n", encoding="utf-8")
            say.chmod(0o755)
            for place, numbers, want in self.cases():
                with self.subTest(place=place, numbers=numbers):
                    speaker = speech.Speaker("darwin", lambda name: str(say))
                    child, err, after = self.signalled(place, numbers, lambda: speaker.speak("hi"))
                    self.assertTrue(speaker.stop())  # as every viewer does on its way out
                    self.assertTrue(self.gone(child.pid), "say still runs")
                    self.assertIs(type(err), want)
                    self.assertEqual(after, [popup._late] * len(popup.SIGNALS))
                    child.stdin.close()

    @unittest.skipIf(os.name == "nt", "a signal to itself ends a process of Windows")
    def test_the_first_signal_counts_in_the_full_screen_also_when_the_second_is_sigquit(self):
        signals = viewer_curses.Signals()
        try:
            with gitrun.starting():
                os.kill(os.getpid(), signal.SIGINT)
                os.kill(os.getpid(), signal.SIGQUIT)
        finally:
            signals.restore()
        self.assertEqual(signals.got, signal.SIGINT)

    def state(self):
        """The handlers of SIGNALS, and the signals that are blocked."""
        return [signal.getsignal(n) for n in gitrun.SIGNALS], signal.pthread_sigmask(signal.SIG_BLOCK, ())

    def handlers(self, *work):
        """For this test each of SIGNALS gets a handler of its own, which calls work with the number."""
        for n in gitrun.SIGNALS:
            self.addCleanup(signal.signal, n, signal.signal(n, lambda number, frame: [do(number) for do in work]))

    @unittest.skipIf(os.name == "nt", "Windows has no signal mask")
    def test_every_handler_is_put_back_when_one_raises_in_between(self):
        class Stop(Exception):
            pass

        def stop(number):
            raise Stop(number)
        called, real = [], signal.signal
        self.handlers(called.append, stop)
        before = self.state()
        for put_first in (True, False):  # signal.signal itself lets a handler run before it sets the new one
            for noted in ((), (signal.SIGTERM,)):
                with self.subTest(put_first=put_first, noted=noted):
                    raised = []
                    del called[:]

                    def put(number, how):
                        if how in before[0] and not raised:
                            raised.append(number)
                            if put_first:
                                real(number, how)
                            how(number, None)
                        return real(number, how)
                    try:
                        with mock.patch.object(signal, "signal", put), self.assertRaises(Stop) as ctx, gitrun.starting():
                            for number in noted:
                                os.kill(os.getpid(), number)
                        self.assertEqual(self.state(), before)
                    finally:
                        for number, how in zip(gitrun.SIGNALS, before[0]):
                            real(number, how)
                    self.assertEqual(called, raised + list(noted))  # a noted one is not lost
                    self.assertEqual(ctx.exception.args, (called[-1],))

    @unittest.skipIf(os.name == "nt", "a signal to itself ends a process of Windows")
    def test_a_start_that_fails_leaves_the_handlers_and_the_mask(self):
        repo = fixture.make(self)
        speaker = speech.Speaker("darwin", lambda name: "/no/such/say", lambda text: None)
        for work, plain in ((lambda: gitrun.run(repo.top, ["x"]), Problem), (lambda: speaker.speak("hi"), None)):
            for noted, want in ((), plain), ((signal.SIGTERM,), popup.Ended):
                def fails(*args, **kw):
                    for number in noted:
                        os.kill(os.getpid(), number)
                    raise FileNotFoundError(2, "No such file or directory")
                with self.subTest(plain=plain, noted=noted), popup.signals():
                    mask, err = self.state()[1], None
                    with mock.patch.object(subprocess, "Popen", fails):
                        try:
                            work()
                        except BaseException as got:
                            err = got
                    self.assertEqual(self.state(), ([popup._late if noted else popup._stop] * len(gitrun.SIGNALS), mask))
                    self.assertIs(type(err), want or type(None))

    @unittest.skipIf(os.name == "nt", "Windows has no signal mask")
    def test_a_process_that_a_handler_starts_has_no_signal_blocked(self):
        code, got = "import signal as s; print(sorted(map(int, s.pthread_sigmask(s.SIG_BLOCK, ()))))", []
        self.handlers(lambda number: got.append(subprocess.run([sys.executable, "-c", code], stdout=subprocess.PIPE).stdout))
        with gitrun.starting():
            os.kill(os.getpid(), signal.SIGTERM)
        self.assertEqual(got, [b"[]\n"])

    @unittest.skipIf(os.name == "nt", "Windows has no signal mask")
    def test_git_gets_the_signals_as_they_were(self):
        repo = fixture.make(self)
        code = ("import signal as s; print(sorted(map(int, s.pthread_sigmask(s.SIG_BLOCK, ()))), "
                "[s.getsignal(n) in (s.SIG_DFL, s.default_int_handler) for n in (s.SIGHUP, s.SIGINT, s.SIGTERM)])")
        self.addCleanup(signal.signal, signal.SIGHUP, signal.signal(signal.SIGHUP, signal.SIG_IGN))
        with self.program("exec '%s' -c '%s'\n" % (sys.executable, code)), popup.signals():
            self.assertEqual(gitrun.run(repo.top, ["x"]), b"[] [False, True, True]\n")
            self.assertEqual([signal.getsignal(n) for n in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)],
                             [signal.SIG_IGN, popup._stop, popup._stop])

    def test_outside_the_main_thread_and_on_windows_no_signal_is_touched(self):
        repo, got = fixture.make(self), []
        touched = mock.patch.object(gitrun.signal, "signal", side_effect=AssertionError)
        with touched:
            thread = threading.Thread(target=lambda: got.append(gitrun.top(repo.top)))
            thread.start()
            thread.join()
            with mock.patch.object(gitrun, "WINDOWS", True):
                got.append(gitrun.top(repo.top))
        self.assertEqual(got, [gitrun.top(repo.top)] * 2)

    @unittest.skipIf(os.name == "nt", "on Windows git itself is killed")
    def test_a_process_outside_the_group_does_not_hold_the_call(self):
        code = "import os, time; os.setsid(); print(os.getpid(), file=open(os.environ[chr(80)], chr(119))); time.sleep(8)"
        pid, err, seconds, child = self.helper(fixture.make(self), "export P\n'%s' -c '%s' &" % (sys.executable, code))
        self.assertIsInstance(err, Problem)
        self.assertLess(seconds, 4)
        os.kill(pid, 0)  # it is there still, and holds its end of the pipes
        self.assertIsNotNone(child.returncode)
        self.assertTrue(child.stdout.closed and child.stderr.closed)

    @unittest.skipIf(os.name == "nt", "needs a shell script as git")
    def test_large_input_and_output_at_the_same_time(self):
        repo, data = fixture.make(self), b"0123456789abcdef" * 200000
        with self.program("exec /bin/cat\n"):
            self.assertEqual(gitrun.run(repo.top, ["x"], stdin=data), data)

    @unittest.skipIf(os.name == "nt", "no such name on Windows")
    def test_top_folder_keeps_its_last_space_and_ignores_a_ceiling(self):
        repo = fixture.make(self)
        name = os.path.join(repo.top, "end ")
        repo.git("init", "-q", name)
        os.mkdir(os.path.join(name, "sub"))
        with mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": name}):
            self.assertEqual(gitrun.top(os.path.join(name, "sub")), name)

    def test_is_commit_tells_no_from_a_failure(self):
        repo, base, head = two_commits(self)
        self.assertTrue(gitrun.is_commit(repo.top, base))
        for other in ("1" * 40, repo.git("rev-parse", head + "^{tree}"), head[:12], "HEAD", head + "\n" + base):
            self.assertFalse(gitrun.is_commit(repo.top, other), other)
        stored = Path(repo.top, ".git", "objects", base[:2], base[2:])
        stored.chmod(0o644)
        stored.write_bytes(b"junk")
        self.fails("git failed: ", gitrun.is_commit, repo.top, base)

    def test_replacement_refs_and_grafts_are_not_followed(self):
        repo, base, head = two_commits(self)
        want = summary(repo, base, head)
        repo.git("replace", head, base)
        repo.write(".git/info/grafts", head + "\n")
        self.assertEqual(repo.git("diff", base, head), "")  # git itself follows the stand-in
        self.assertEqual(summary(repo, base, head), want)
        self.assertEqual(gitrun.resolve(repo.top, head + "^"), base)

    @unittest.skipIf(os.name == "nt", "needs a shell script as the transport")
    def test_a_missing_object_is_never_fetched(self):
        repo, _, _ = two_commits(self)
        mark = os.path.join(repo.dir, "fetched")
        for key, value in (("core.repositoryFormatVersion", "1"), ("extensions.partialClone", "origin"),
                           ("remote.origin.promisor", "true"), ("protocol.ext.allow", "always"),
                           ("remote.origin.url", "ext::sh -c touch% " + mark)):
            repo.git("config", key, value)
        for gone in (None, "GIT_NO_LAZY_FETCH"):  # the second round stands for an older git
            with mock.patch.dict(gitrun.FIXED):
                gitrun.FIXED.pop(gone, None)
                try:
                    gitrun.is_commit(repo.top, "1" * 40)
                except Problem:
                    pass  # both answers are right here; what counts is that nothing ran
                self.assertFalse(os.path.lexists(mark))
        with self.assertRaises(Problem):
            repo.git("cat-file", "-t", "1" * 40)
        self.assertTrue(os.path.lexists(mark))  # without the guards the transport does run

    def test_attributes_of_the_user_and_of_the_work_tree_do_not_change_a_range(self):
        repo, base, head = two_commits(self)
        want = summary(repo, base, head)
        repo.git("config", "--unset", "core.attributesFile")
        repo.write(os.path.join("..", "home", "git", "attributes"), "* -diff\n")
        self.assertEqual(summary(repo, base, head), want)
        version = [int(n) for n in re.findall(r"[0-9]+", repo.git("version"))[:2]]
        if version >= [2, 41]:
            repo.write(".gitattributes", "* -diff\n")
            self.assertEqual(summary(repo, base, head), want)

    def test_binary_pin_reads_a_name_that_looks_like_a_deletion(self):
        repo = fixture.make(self)
        name = "x and /dev/null"
        repo.write(name, b"\0one")
        base = repo.commit("one")
        repo.write(name, b"\0two")
        text = gitrun.range_text(repo.top, base, repo.commit("two"))
        self.assertIn(b"kumite-content-sha256 " + hashlib.sha256(b"\0two").hexdigest().encode() + b"\n", text)
        self.assertEqual([(h.kind, h.file) for h in diff.parse(text)], [("binary", "changed")])

    def test_a_complaint_during_a_diff_or_a_blob_read_is_a_problem(self):
        repo, base, head = two_commits(self)
        repo.write("b.bin", b"\0")
        tip = repo.commit("three")
        real = gitrun._call

        def said(word, text):
            def call(folder, args, env, stdin):
                out, err = real(folder, args, env, stdin)
                return out, err + text if word in args else err
            return mock.patch.object(gitrun, "_call", call)
        for word in ("diff", "blob"):
            for text in (b"error: bad\n", b"chat\nwarning: bad\n", b"50%\rfatal: bad", b"hint: x\nerror: bad\n"):
                with self.subTest(word=word, text=text), said(word, text), self.assertRaises(Problem) as ctx:
                    gitrun.range_text(repo.top, base, tip)
                self.assertRegex(str(ctx.exception), "^git failed: (error|warning|fatal): bad$")
            with said(word, b"chat\n error: not of git\nhint: x\n"):
                gitrun.range_text(repo.top, base, tip)


if __name__ == "__main__":
    unittest.main()
