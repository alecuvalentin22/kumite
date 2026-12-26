import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "tools" / "leakscan.sh"
SKIPPED = ("127.0.0.1", "0.0.0.0", "999999999999")
# Values are built from parts so that this file does not hold them as literals (the scan reads it too).
REAL_IP = ".".join(["10", "20", "30", "40"])
REAL_12 = "12345" + "6789012"


def scan(test, text, root_name=None, env=None):
    """Run the generic scan on a one-file git repository; return (exit code, output lines).
    TEXT is str (written as UTF-8) or bytes. With ROOT_NAME the repository is that directory,
    given to --root as a relative path."""
    tmp = tempfile.TemporaryDirectory()
    test.addCleanup(tmp.cleanup)
    repo = Path(tmp.name) / root_name if root_name else Path(tmp.name)
    repo.mkdir(exist_ok=True)
    (repo / "note.txt").write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    git(repo, "init", "-q")
    git(repo, "add", "note.txt")
    r = subprocess.run(["sh", str(SCRIPT), "--root", root_name or str(repo), "--generic-only"],
                       cwd=tmp.name, env=env, capture_output=True, text=True)
    return r.returncode, r.stdout.splitlines()


def git(folder, *args):
    """Run git for a fixture, without the user's and the system's configuration."""
    env = dict(os.environ, HOME=os.devnull, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t", "-C", str(folder)] + list(args), check=True,
                   env=env, capture_output=True)


class RefusalTests(unittest.TestCase):
    """No "hits" line unless the files of --root were read: exit 2, nothing on stdout, one line on stderr."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.repo = self.tmp / "repo"
        (self.repo / "sub").mkdir(parents=True)
        self.write("note.txt", "id %s at %s\n" % (REAL_12, REAL_IP))
        self.write("sub/two.txt", "clean\n")
        git(self.repo, "init", "-q")
        git(self.repo, "add", ".")

    def write(self, name, text):
        (self.repo / name).write_text(text, encoding="utf-8")

    def run_scan(self, *args, root=None, **env):
        r = subprocess.run(["sh", str(SCRIPT), "--root", str(self.repo if root is None else root)]
                           + list(args or ["--generic-only"]), cwd=str(self.repo), env=dict(os.environ, **env),
                           stdin=subprocess.DEVNULL, capture_output=True, text=True)
        return r.returncode, r.stdout, r.stderr

    def refused(self, answer, text):
        self.assertEqual(answer[:2], (2, ""), answer)
        self.assertEqual((answer[2].count("\n"), answer[2][:10]), (1, "leakscan: "), answer)
        self.assertIn(text, answer[2])

    def scanned(self, answer, *hits):
        want = "".join(hit + "\n" for hit in hits) + "leakscan: %d hits\n" % len(hits)
        self.assertEqual(answer, (1 if hits else 0, want, ""))

    BOTH = ("note.txt:1: ipv4", "note.txt:1: number-12")

    def test_an_empty_root(self):
        self.refused(self.run_scan(root=""), "--root is empty")
        self.scanned(self.run_scan(root="."), *self.BOTH)

    def test_a_folder_that_is_not_the_top_level(self):
        inner = self.repo / "inner"                    # no repository of its own, and nothing of it is tracked
        inner.mkdir()
        for root in (self.repo / "sub", inner, self.repo / ".git"):
            with self.subTest(root=root.name):
                self.refused(self.run_scan(root=root), "not the top level")
        git(self.tmp, "init", "-q", "--bare", "bare")
        self.refused(self.run_scan(root=self.tmp / "bare"), "not the top level")
        git(inner, "init", "-q")                       # the twin: now it is one
        self.scanned(self.run_scan(root=inner))
        git(self.repo, "commit", "-q", "-m", "one")
        git(self.repo, "worktree", "add", "-q", str(self.tmp / "tree"))
        self.scanned(self.run_scan(root=self.tmp / "tree"), *self.BOTH)

    def test_a_work_tree_that_lies_elsewhere(self):
        (self.tmp / "other").mkdir()
        for place in (self.tmp, self.tmp / "other", self.repo / "sub"):
            with self.subTest(place=place.name):
                git(self.repo, "config", "core.worktree", str(place))
                self.refused(self.run_scan(), "not the top level")
        git(self.repo, "config", "core.worktree", str(self.repo))
        self.scanned(self.run_scan(), *self.BOTH)

    def test_a_name_with_the_byte_1(self):
        self.write("a\nb", "id %s\n" % REAL_12)        # the twin: a newline is shown as that byte
        git(self.repo, "add", ".")
        self.scanned(self.run_scan(), "a\x01b:1: number-12", *self.BOTH)
        self.write("c\x01d", "clean\n")
        self.scanned(self.run_scan(), "a\x01b:1: number-12", *self.BOTH)      # it is not tracked yet
        git(self.repo, "add", ".")
        self.refused(self.run_scan(), "holds the byte \\001")

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root reads a file without read permission")
    def test_a_file_that_cannot_be_read(self):
        for name, mode in (("sub/two.txt", 0o644), ("sub", 0o755)):
            with self.subTest(name=name):
                path = self.repo / name
                self.addCleanup(path.chmod, mode)
                path.chmod(0)
                self.refused(self.run_scan(), ": sub/two.txt")
                path.chmod(mode)
                self.scanned(self.run_scan(), *self.BOTH)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root looks into a folder without permission")
    def test_a_link_whose_target_cannot_be_looked_up(self):
        out = self.tmp / "out"
        out.mkdir()
        self.addCleanup(out.chmod, 0o755)
        os.symlink("../out/absent", str(self.repo / "link"))
        git(self.repo, "add", ".")
        out.chmod(0)
        self.refused(self.run_scan(), "cannot be read: link")
        out.chmod(0o755)
        self.scanned(self.run_scan(), *self.BOTH)      # the twin: the target is really absent

    def test_grep_options_hides_no_hit(self):
        # Of use only where grep reads the variable (macOS does); a grep that ignores it passes without the "unset" too.
        self.write("token.txt", "gh" + "p_" + "A1b2" * 3 + "\n")
        git(self.repo, "add", ".")
        for given in ({}, {"GREP_OPTIONS": "-q"}):
            with self.subTest(given=given):
                self.scanned(self.run_scan(**given), *self.BOTH, "token.txt:1: token")

    def test_a_denylist_with_the_name_of_an_option(self):
        for name in ("terms", "-n"):
            with self.subTest(name=name):
                self.write(name, "clean\n")
                self.scanned(self.run_scan("--denylist", name), *self.BOTH, "sub/two.txt:1: denylist")

    def test_a_denylist_with_a_nul_byte(self):
        # Wrong version: grep takes the list for binary and shows no term, so the list counts as empty. LC_ALL=C: with
        # another one a tool of the system can fail first.
        self.write("two", "secretword\n")
        git(self.repo, "add", "two")
        for text, good in (("x\0y\nsecretword\n", False), ("secretword\0", False), ("\0", False), ("xy\nsecretword\n", True)):
            with self.subTest(text=text):
                self.write("terms", text)
                answer = self.run_scan("--denylist", "terms", LC_ALL="C")
                if good:
                    self.scanned(answer, *self.BOTH, "two:1: denylist")
                else:
                    self.refused(answer, "the denylist holds a NUL byte")

    def test_a_hit_in_a_file_name_prints_the_name_with_the_term(self):
        # Wrong version: the head of the script says that a term is never printed.
        self.write("terms", "secretword\n")
        self.write("a-secretword.txt", "the secretword\n")
        git(self.repo, "add", "a-secretword.txt")
        self.scanned(self.run_scan("--denylist", "terms"), "a-secretword.txt:0: denylist", "a-secretword.txt:1: denylist", *self.BOTH)
        head = " ".join(SCRIPT.read_text(encoding="utf-8").partition("\nunset ")[0].replace("\n#", " ").split())
        self.assertIn("denylist terms are not printed, with one exception: a file name is printed whole", head)
        self.assertNotIn("never printed", head)
        self.assertIn("a newline in it is printed as the byte \\001", head)     # `test_a_name_with_the_byte_1` shows it

    def test_a_folder_in_place_of_a_tracked_file(self):
        git(self.repo, "init", "-q", "module")
        git(self.repo / "module", "commit", "-q", "--allow-empty", "-m", "one")
        os.symlink("note.txt", str(self.repo / "link"))
        git(self.repo, "add", ".")
        self.scanned(self.run_scan(), "link:1: ipv4", "link:1: number-12", *self.BOTH)   # the twin: a submodule is a folder
        for name in ("sub/two.txt", "link"):
            with self.subTest(name=name):
                path = self.repo / name
                path.rename(self.tmp / "kept")
                path.mkdir()
                self.refused(self.run_scan(), "no regular file: " + name)
                path.rmdir()
                (self.tmp / "kept").rename(path)

    def test_a_link_to_a_folder_in_place_of_a_tracked_file(self):
        os.symlink("sub", str(self.repo / "link"))
        git(self.repo, "add", ".")
        self.scanned(self.run_scan(), *self.BOTH)       # the twin: the link itself is tracked
        (self.repo / "note.txt").unlink()
        os.symlink("sub", str(self.repo / "note.txt"))
        self.refused(self.run_scan(), "no regular file: note.txt")

    def test_a_link_to_nothing_in_place_of_a_tracked_file(self):
        (self.repo / "note.txt").unlink()
        os.symlink("nowhere", str(self.repo / "note.txt"))
        self.scanned(self.run_scan())                   # skipped, as the head of the script says
        (self.repo / "nowhere").mkdir()                 # the twin: now it leads to a folder
        self.refused(self.run_scan(), "no regular file: note.txt")

    def test_no_git_call_gets_a_variable_for_another_ref_store(self):
        # A git that does not know the variable ignores it, so a script in place of git looks for it.
        path = self.shim("git", '[ -z "${GIT_REFERENCE_BACKEND+x}" ] || exit 3\nexec REAL "$@"')
        for given in ({}, {"GIT_REFERENCE_BACKEND": "files://other"}):
            with self.subTest(given=given):
                self.scanned(self.run_scan(PATH=path, **given), *self.BOTH)
        self.refused(self.run_scan(PATH=self.shim("git", "exit 3")), "not a git repository")

    def test_a_trace_writes_no_file(self):
        for name in ("GIT_TRACE", "GIT_TRACE_SETUP", "GIT_TRACE2", "GIT_TRACE2_EVENT", "GIT_TRACE2_PERF"):
            with self.subTest(name=name):
                self.scanned(self.run_scan(**{name: str(self.tmp / "trace"), "OTHER": "a\nGIT_TRACE_X Y=b"}), *self.BOTH)
                with self.assertRaises(FileNotFoundError):      # any other error of the lookup is no proof
                    os.lstat(str(self.tmp / "trace"))

    def test_a_list_that_is_gone_is_not_an_empty_one(self):
        terms = self.tmp / "terms"
        terms.write_text("clean\n", encoding="utf-8")
        args = ("--denylist", str(terms))
        self.shim("mktemp", 'd=$(REAL "$@") && echo "$d" | tee "%s"' % (self.tmp / "place"))
        for name, last, gone in (("tr", "\\001", "marks"), ("grep", "deny.cut", "terms")):
            for remove in ("", '; rm "$(cat "%s")/%s"' % (self.tmp / "place", gone)):
                with self.subTest(name=name, remove=bool(remove)):
                    path = self.shim(name, 'REAL "$@"; code=$?; for a; do :; done; case $a in *"%s") :%s;; esac; exit $code' % (last, remove))
                    answer = self.run_scan(*args, PATH=path)
                    self.refused(answer, "") if remove else self.scanned(answer, *self.BOTH, "sub/two.txt:1: denylist")
            (self.tmp / "bin" / name).unlink()
        terms.write_text("# no term\n", encoding="utf-8")        # the twin: a list that is really empty
        self.scanned(self.run_scan(*args), *self.BOTH)

    def test_what_is_no_file_is_not_scanned(self):
        os.symlink("nowhere", str(self.repo / "link"))
        git(self.repo, "init", "-q", "module")
        git(self.repo / "module", "commit", "-q", "--allow-empty", "-m", "one")
        git(self.repo, "add", ".")
        self.write("gone.txt", "id %s\n" % REAL_12)
        git(self.repo, "add", "gone.txt")
        (self.repo / "gone.txt").unlink()
        self.scanned(self.run_scan(), *self.BOTH)
        shutil.rmtree(str(self.repo / "sub"))
        self.write("sub", "a file where the folder was\n")
        self.scanned(self.run_scan(), *self.BOTH)
        os.mkfifo(str(self.repo / "gone.txt"))
        self.refused(self.run_scan(), "no regular file: gone.txt")

    def shim(self, name, body):
        """A PATH whose first folder holds NAME: a script with BODY, where REAL is the program itself."""
        folder = self.tmp / "bin"
        folder.mkdir(exist_ok=True)
        (folder / name).write_text("#!/bin/sh\n" + body.replace("REAL", shutil.which(name)) + "\n", encoding="utf-8")
        (folder / name).chmod(0o755)
        self.addCleanup(lambda: (folder / name).exists() and (folder / name).unlink())
        return str(folder) + os.pathsep + os.environ["PATH"]

    def test_a_step_that_fails(self):
        terms = self.tmp / "terms"
        terms.write_text("# words\nclean\n", encoding="utf-8")
        args = ("--denylist", str(terms))
        (self.repo / "note.txt").rename(self.repo / "gone")
        self.scanned(self.run_scan(*args), "sub/two.txt:1: denylist")
        (self.repo / "gone").rename(self.repo / "note.txt")
        hits = self.BOTH + ("sub/two.txt:1: denylist",)
        for name in ("tr", "sed", "grep", "awk", "cut", "sort", "wc", "cat", "mktemp", "git", "env"):
            with self.subTest(name=name):
                self.scanned(self.run_scan(*args, PATH=self.shim(name, 'exec REAL "$@"')), *hits)
                self.refused(self.run_scan(*args, PATH=self.shim(name, "exit 3")), "")
                (self.tmp / "bin" / name).unlink()
        (self.repo / "note.txt").unlink()
        self.scanned(self.run_scan(*args, PATH=self.shim("ls", 'exec REAL "$@"')), hits[-1])
        self.refused(self.run_scan(*args, PATH=self.shim("ls", "exit 3")), ": note.txt")

    def test_each_later_call_of_a_step_counts(self):
        """One call of tr, sed, grep, awk or cut fails, the first, the second, ... until the scan makes no further call."""
        terms = self.tmp / "terms"
        terms.write_text("clean\n", encoding="utf-8")
        for name in ("tr", "sed", "grep", "awk", "cut"):
            for turn in range(1, 200):
                count = self.tmp / "count"
                count.write_text("", encoding="utf-8")
                path = self.shim(name, 'echo >> "%s"\n[ "$(($(wc -l < "%s")))" -ne %d ] || exit 3\nexec REAL "$@"'
                                 % (count, count, turn))
                answer = self.run_scan("--denylist", str(terms), PATH=path)
                if count.read_text(encoding="utf-8").count("\n") < turn:
                    self.scanned(answer, *self.BOTH, "sub/two.txt:1: denylist")
                    break
                with self.subTest(name=name, turn=turn):
                    self.refused(answer, "")
            self.assertGreater(turn, 1)
            (self.tmp / "bin" / name).unlink()

    def test_a_temporary_file_that_cannot_be_written(self):
        terms = self.tmp / "terms"
        terms.write_text("clean\n", encoding="utf-8")
        for name in ("files0", "marks", "files", "hits", "deny.raw", "deny.lf", "deny.sp", "deny.cut", "terms", "patterns",
                     "name", "found", "runs", "whole", "numbers", "out", "other"):
            with self.subTest(name=name):       # a folder stands where the file should be
                path = self.shim("mktemp", 'd=$(REAL "$@") && mkdir "$d/%s" && echo "$d"' % name)
                answer = self.run_scan("--denylist", str(terms), PATH=path)
                if name == "other":
                    self.scanned(answer, *self.BOTH, "sub/two.txt:1: denylist")
                else:
                    self.refused(answer, "")


class NumberRuleTests(unittest.TestCase):
    def test_each_skipped_value_gives_no_hit(self):
        for value in SKIPPED:
            texts = ["%s\n" % value, "(%s)\n" % value]
            texts += [">%s.99 end\n" % value] if value == "999999999999" else ["url http://%s:8080/x\n" % value]
            for text in texts:
                with self.subTest(text=text):
                    code, out = scan(self, text)
                    self.assertEqual((code, out), (0, ["leakscan: 0 hits"]))

    def test_each_near_miss_is_caught(self):
        loop = ".".join(["127", "0", "0", "1"])
        for value, rule in ((loop + "1", "ipv4"), (".".join(["0", "0", "0", "01"]), "ipv4"),
                            (".".join(["127", "0", "1", "1"]), "ipv4"), ("99999999" + "9998", "number-12"),
                            (REAL_12, "number-12"), ("99999999" + "99999", None), ("10." + loop, None),
                            (".".join(["1", "2", "3", "4", "5"]), None)):
            with self.subTest(value=value):
                code, out = scan(self, "value %s here\n" % value)
                if rule is None:
                    # 13 digits, or 5 groups: no 12-digit run and no dotted quad, as with the old rules
                    self.assertEqual((code, out), (0, ["leakscan: 0 hits"]))
                else:
                    self.assertEqual((code, out), (1, ["note.txt:1: " + rule, "leakscan: 1 hits"]))

    def test_a_real_value_next_to_a_skipped_one_is_caught_in_both_orders(self):
        for skipped, real, rule in (("127.0.0.1", REAL_IP, "ipv4"), ("0.0.0.0", REAL_IP, "ipv4"),
                                    ("999999999999", REAL_12, "number-12")):
            for delimiter in (" ", ",", " and ", "\t"):
                for a, b in ((skipped, real), (real, skipped)):
                    with self.subTest(a=a, b=b, delimiter=repr(delimiter)):
                        code, out = scan(self, "x %s%s%s y\n" % (a, delimiter, b))
                        self.assertEqual((code, out), (1, ["note.txt:1: " + rule, "leakscan: 1 hits"]))

    def test_other_lines_keep_their_own_verdict(self):
        code, out = scan(self, "127.0.0.1\n%s\n0.0.0.0\n" % REAL_IP)
        self.assertEqual((code, out), (1, ["note.txt:2: ipv4", "leakscan: 1 hits"]))

    def test_other_rules_are_unchanged(self):
        code, out = scan(self, "mail someone@" + "example.com\n")
        self.assertEqual((code, out), (1, ["note.txt:1: email", "leakscan: 1 hits"]))

    def test_a_byte_that_is_not_utf8_hides_no_value(self):
        text = b"caf\xe9 at " + REAL_IP.encode() + b"\nid " + REAL_12.encode() + b"\n"
        code, out = scan(self, text, env=dict(os.environ, LC_ALL="en_US.UTF-8"))
        self.assertEqual((code, out), (1, ["note.txt:1: ipv4", "note.txt:2: number-12", "leakscan: 2 hits"]))

    def test_a_root_that_looks_like_an_assignment_is_still_scanned(self):
        code, out = scan(self, "id %s\n" % REAL_12, root_name="repo=review")
        self.assertEqual((code, out), (1, ["note.txt:1: number-12", "leakscan: 1 hits"]))

    def test_a_variable_for_another_repository_changes_no_list(self):
        decoy = tempfile.TemporaryDirectory()
        self.addCleanup(decoy.cleanup)
        git(decoy.name, "init", "-q")
        Path(decoy.name, "note2.txt").write_text("clean\n", encoding="utf-8")
        git(decoy.name, "add", "note2.txt")
        store = os.path.join(decoy.name, ".git")
        for given in ({"GIT_DIR": store}, {"GIT_INDEX_FILE": os.path.join(store, "index")},
                      {"GIT_DIR": store, "GIT_WORK_TREE": decoy.name}):
            with self.subTest(given=sorted(given)):
                code, out = scan(self, "id %s\n" % REAL_12, env=dict(os.environ, **given))
                self.assertEqual((code, out), (1, ["note.txt:1: number-12", "leakscan: 1 hits"]))
        with tempfile.TemporaryDirectory() as plain:         # no repository of its own: no list, so no "0 hits"
            r = subprocess.run(["sh", str(SCRIPT), "--root", plain, "--generic-only"],
                               env=dict(os.environ, GIT_DIR=store), capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout), (2, ""))

    def test_the_worktree_has_no_generic_hit(self):
        r = subprocess.run(["sh", str(SCRIPT), "--root", str(ROOT), "--generic-only"], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.splitlines()[-1]), (0, "leakscan: 0 hits"), r.stdout)


if __name__ == "__main__":
    unittest.main()
