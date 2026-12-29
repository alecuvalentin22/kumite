import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import errno
import io
import os
import re
import select as waiting
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from kumite_walkthrough import cli, cover, render_html, render_md, term, viewer_plain  # noqa: E402
from test_walkthrough_cli_check import BIG, TOOL, Base, closed_pipe, everything, tool  # noqa: E402
from test_walkthrough_gaps import tour_of  # noqa: E402
from test_walkthrough_md import full  # noqa: E402

SECRET = "hun" + "ter2"
POSIX = unittest.skipIf(os.name == "nt", "needs a POSIX terminal")


class TourTests(Base):
    def test_one_tour_through_every_command(self):
        for source in ("range", "worktree", "staged"):
            with self.subTest(source):
                repo, got, _ = self.made(dict(BIG[0], gone="x\n"), dict(BIG[1], gone=None, new="n\n", **{"x.bin": b"\0"}), source)
                path = self.saved(repo, dict(full(got), findings=[], stops=[dict(full(got)["stops"][0], finding_ids=[])]))
                out = [os.path.join(repo.dir, name) for name in ("t.md", "t.html")]
                before = everything(repo.dir)
                where = ("--repo", repo.top)
                names = ("--base", got.base, "--head", got.head) if source == "range" else ("--" + source,)
                self.assertIn(got.sha256, tool("hunks", *(names + where))[1])
                self.assertEqual(tool("check", path, *where), (0, "walkthrough: ok, 1 stops, 5 hunks covered\n", ""))
                code, shown, err = tool("view", path, "--plain", *where, input=b"a\n\nq\n")
                self.assertEqual((code, err), (0, ""))
                self.assertIn("\nREADY\n", shown)
                self.assertEqual(everything(repo.dir), before)
                self.assertEqual(tool("render", path, "--md", out[0], "--html", out[1], *where), (0, "", ""))
                after = everything(repo.dir)
                self.assertEqual(sorted(set(after) - set(before)), sorted(out))
                self.assertEqual({k: v for k, v in after.items() if k in before}, before)
                result = cover.check(repo.top, Path(path).read_bytes(), path)
                self.assertEqual([Path(p).read_bytes() for p in out], [how(result).encode("utf-8") for how in (render_md.render, render_html.render)])


class RenderTests(Base):
    def test_render_reads_dash(self):
        repo, _, path = self.made()
        docs = [os.path.join(repo.dir, n) for n in "ab"]
        self.assertEqual(tool("render", path, "--md", docs[0], "--repo", repo.top)[0], 0)
        self.assertEqual(tool("render", "-", "--md", docs[1], "--repo", repo.top, input=Path(path).read_bytes()), (0, "", ""))
        self.assertEqual(*[Path(d).read_bytes() for d in docs])

    def test_render_with_gaps_writes_and_exits_1(self):
        repo, got, path = self.made(leave=("b.py#1",))
        out = os.path.join(repo.dir, "t.md")
        said = "E-HUNK-UNCLAIMED b.py#1: no stop claims this hunk\n"
        self.assertEqual(tool("render", path, "--md", out, "--repo", repo.top), (1, "", said))
        page = Path(out).read_text(encoding="utf-8")
        self.assertLess(page.index("\n**Not complete: the check found 1 problem, listed under Details**\n"), page.index("\n## Not covered\n"))
        self.assertLess(page.index("\n## Details\n"), page.index("\n### Problems\n\n- " + said))
        self.assertIn("\n-old\n+new\n", page)
        code, shown, err = tool("view", path, "--repo", repo.top)
        self.assertEqual((code, err), (1, ""))  # the viewer shows them first
        self.assertLess(shown.index("Problems\n" + said), shown.index("Not covered\nb.py#1\n"))
        self.assertIn("NOT READY: check failed (1 errors)", shown)

    def test_after_an_early_error_nothing_is_shown_or_written(self):
        repo, got, _ = self.made({"conf/secrets.yml": "x\n"}, {"conf/secrets.yml": "plain " + SECRET + "\n"})
        for more, code in ((dict(masked_paths=["conf/secret.yml"]), "E-MASK"), (dict(diff_sha256="0" * 64), "E-STALE"), (dict(title=""), "E-FIELD")):
            path = self.saved(repo, tour_of(got, **more))
            before = everything(repo.dir)
            for args in (("render", path, "--md", path + ".md", "--html", path + ".html"), ("view", path, "--plain")):
                with self.subTest(code=code, args=args):
                    status, out, err = tool(*args, "--repo", repo.top)
                    self.assertEqual((status, out), (1, ""))
                    self.assertRegex(err, r"\A%s [^\n]*\n\Z" % code)
                    self.assertNotIn(SECRET, err)
            self.assertEqual(everything(repo.dir), before)

    def test_messages_of_render_verbatim_and_nothing_is_written(self):
        repo, _, path = self.made()
        os.symlink("t.json", os.path.join(repo.dir, "soft"))
        os.link(path, os.path.join(repo.dir, "hard"))
        before = everything(repo.dir)
        ok, inside = os.path.join(repo.dir, "ok.md"), os.path.join(repo.top, "new.md")
        for args, message in [(("--html", n), "refusing to overwrite the tour file: " + n) for n in (path, repo.dir + "/soft", repo.dir + "/hard")] + [
                ((), "render needs --md OUT, --html OUT or both"), (("--html", ok), "--md and --html name the same file"),
                (("--html", inside), inside + " is in the work tree and not ignored; it would make this tour stale"),
                (("--html", repo.dir + "/no/a"), "cannot write %s/no/a: No such file or directory" % repo.dir)]:
            with self.subTest(message):
                self.assertEqual(tool("render", path, "--repo", repo.top, *((("--md", ok) if args else ()) + args)), (2, "", "walkthrough: %s\n" % message))
                self.assertEqual(everything(repo.dir), before)
        Path(repo.top, ".git", "info", "exclude").write_text("new.md\n")
        self.assertEqual(tool("render", path, "--md", inside, "--repo", repo.top)[0], 0)


class ViewTests(Base):
    def test_view_file_with_piped_stdin(self):
        repo, _, path = self.made()
        code, out, err = tool("view", path, "--repo", repo.top, input=b"2\n9\n")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(re.findall("(?m)^Stop . of 2|^no stop 9", out), ["Stop 1 of 2", "Stop 2 of 2", "no stop 9"])
        with mock.patch.object(sys, "stdin", None), mock.patch.object(sys, "stderr", io.StringIO()) as said:
            self.assertEqual(cli.main(["view", path, "--repo", repo.top]), 2)
        self.assertEqual(said.getvalue(), "walkthrough: cannot read the keys: standard input is closed\n")

    @POSIX
    def test_view_dash_without_tty_exits_2(self):
        repo, _, path = self.made()
        got = tool("view", "-", "--repo", repo.top, input=Path(path).read_bytes(), start_new_session=True)
        self.assertEqual(got, (2, "", "walkthrough: view needs a terminal; use render --md or --html\n"))

    def on_a_terminal(self, raw, args, typed):
        """(exit code, what the terminal showed, are its modes as before) of the command, with the tour on a pipe
        that is used up and closed. Each text of `typed` is typed when the line of help was shown once more."""
        import fcntl
        import pty
        import termios
        left, right = os.pipe()
        os.write(right, raw)
        os.close(right)
        master, slave = pty.openpty()  # held open here, so that its modes can still be read when the command has ended
        before = termios.tcgetattr(master)
        pid = os.fork()
        if not pid:
            try:
                os.setsid()
                fcntl.ioctl(slave, termios.TIOCSCTTY, 0)
                for number, end in enumerate((left, slave, slave)):
                    os.dup2(end, number)
                os.execv(sys.executable, [sys.executable, TOOL] + args)
            finally:
                os._exit(99)
        os.close(left)
        shown, end, count, status = b"", time.monotonic() + 60, 0, None
        try:
            while True:
                if status is None:
                    done, code = os.waitpid(pid, os.WNOHANG)
                    status = code if done else None
                if count < len(typed) and shown.count(b"q: quit") > count:
                    os.write(master, typed[count])
                    count += 1
                if waiting.select([master], [], [], 0 if status is not None else 0.2)[0]:
                    part = b""
                    try:
                        part = os.read(master, 65536)
                    except OSError as err:  # so Linux says that the other end is closed
                        self.assertEqual(err.errno, errno.EIO)
                    shown += part
                    if part:
                        continue
                if status is not None:
                    break
                if time.monotonic() > end:
                    os.kill(pid, signal.SIGKILL)
                    status = os.waitpid(pid, 0)[1]
            same = termios.tcgetattr(master)[:4] == before[:4]
        finally:
            os.close(slave)
            os.close(master)
        return os.WEXITSTATUS(status) if os.WIFEXITED(status) else -os.WTERMSIG(status), shown.decode("utf-8").replace("\r\n", "\n"), same

    @POSIX
    def test_view_dash_takes_keys_from_the_terminal(self):
        repo, _, path = self.made()
        for last in (b"q\n", b"\x04", b"\x03"):  # q, the end of the input and Ctrl-C leave in the same way
            code, shown, same = self.on_a_terminal(Path(path).read_bytes(), ["view", "-", "--plain", "--repo", repo.top], [b"n\n", last])
            self.assertEqual((code, same), (0, True), shown)
            self.assertIn("\nStop 2 of 2, S2: ", shown)
            self.assertNotIn("Traceback", shown)

    def test_the_terminal_is_closed_when_the_viewer_fails(self):
        repo, _, path = self.made()
        for fault, code in ((OSError(errno.ENOSPC, "disk full"), 2), (RuntimeError("x"), 2), (KeyboardInterrupt(), 0)):
            keys = io.StringIO()
            with open(path, "rb") as tour, open(os.path.join(repo.dir, "out"), "w") as out, mock.patch.object(sys, "stdin", tour), \
                    mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", io.StringIO()) as err, \
                    mock.patch.object(term, "open_keys", return_value=keys), mock.patch.object(viewer_plain, "run", side_effect=fault):
                self.assertEqual(cli.main(["view", "-", "--repo", repo.top]), code)
            self.assertTrue(keys.closed)
            self.assertEqual(err.getvalue(), {OSError: "walkthrough: cannot write standard output: disk full\n", KeyboardInterrupt: "",
                                              RuntimeError: "walkthrough: internal error: RuntimeError: x\n"}[type(fault)])

    def test_a_closed_output_ends_the_viewer_with_the_code_of_the_check(self):
        repo, got, _ = self.made()
        for leave, code in (((), 0), (("b.py#1",), 1)):
            path = self.saved(repo, tour_of(got, leave))
            with os.fdopen(closed_pipe(), "wb") as out:
                done = subprocess.run([sys.executable, TOOL, "view", path, "--repo", repo.top], input=b"n\n", stdout=out, stderr=subprocess.PIPE, timeout=60)
            self.assertEqual((done.returncode, done.stderr), (code, b""))


if __name__ == "__main__":
    unittest.main()
