import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
import own_git  # noqa: E402,F401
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
    subprocess.run(["git", "init", "-q", str(repo)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "add", "note.txt"], check=True, capture_output=True)
    r = subprocess.run(["sh", str(SCRIPT), "--root", root_name or str(repo), "--generic-only"],
                       cwd=tmp.name, env=env, capture_output=True, text=True)
    return r.returncode, r.stdout.splitlines()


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
        subprocess.run(["git", "init", "-q", decoy.name], check=True, capture_output=True)
        Path(decoy.name, "note2.txt").write_text("clean\n", encoding="utf-8")
        subprocess.run(["git", "-C", decoy.name, "add", "note2.txt"], check=True, capture_output=True)
        git = os.path.join(decoy.name, ".git")
        for given in ({"GIT_DIR": git}, {"GIT_INDEX_FILE": os.path.join(git, "index")},
                      {"GIT_DIR": git, "GIT_WORK_TREE": decoy.name}):
            with self.subTest(given=sorted(given)):
                code, out = scan(self, "id %s\n" % REAL_12, env=dict(os.environ, **given))
                self.assertEqual((code, out), (1, ["note.txt:1: number-12", "leakscan: 1 hits"]))
        with tempfile.TemporaryDirectory() as plain:         # no repository: no list, so no "0 hits"
            r = subprocess.run(["sh", str(SCRIPT), "--root", plain, "--generic-only"], env=dict(os.environ, GIT_DIR=git),
                               capture_output=True, text=True)
            self.assertEqual((r.returncode, r.stdout), (2, ""))

    def test_the_worktree_has_no_generic_hit(self):
        r = subprocess.run(["sh", str(SCRIPT), "--root", str(ROOT), "--generic-only"], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout.splitlines()[-1]), (0, "leakscan: 0 hits"), r.stdout)


if __name__ == "__main__":
    unittest.main()
