import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import hashlib
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import Problem, untracked  # noqa: E402


def sha(data):
    return hashlib.sha256(data).hexdigest().encode()


class UntrackedTests(unittest.TestCase):
    def test_block_bytes_exact(self):
        want = (b"diff --git a/a.py b/a.py\nnew file mode 100644\nkumite-content-sha256 " + sha(b"x = 1\ny = 2\n")
                + b"\n--- /dev/null\n+++ b/a.py\n@@ -0,0 +1,2 @@\n+x = 1\n+y = 2\n")
        self.assertEqual(untracked.block(b"a.py", b"x = 1\ny = 2\n", "100644"), want)

    def test_no_final_newline_marker_and_count(self):
        got = untracked.block(b"a", b"a\nb", "100644")
        self.assertIn(b"@@ -0,0 +1,2 @@\n+a\n+b\n\\ No newline at end of file\n", got)
        got = untracked.block(b"a", b"a\nb\n", "100644")
        self.assertTrue(got.endswith(b"@@ -0,0 +1,2 @@\n+a\n+b\n"))
        self.assertNotIn(b"No newline", got)
        self.assertTrue(untracked.block(b"a", b"\n", "100644").endswith(b"@@ -0,0 +1,1 @@\n+\n"))

    def test_cr_is_kept_and_newline_not_doubled(self):
        got = untracked.block(b"a", b"a\r\n", "100644")
        self.assertTrue(got.endswith(b"@@ -0,0 +1,1 @@\n+a\r\n"))

    def test_modes(self):
        self.assertIn(b"new file mode 120000\n", untracked.block(b"l", b"target", "120000"))
        self.assertIn(b"+target\n\\ No newline at end of file\n", untracked.block(b"l", b"target", "120000"))
        self.assertEqual(untracked.mode_of(stat.S_IFREG | 0o755, windows=False), "100755")
        self.assertEqual(untracked.mode_of(stat.S_IFREG | 0o644, windows=False), "100644")
        self.assertEqual(untracked.mode_of(stat.S_IFREG | 0o755, windows=True), "100644")
        self.assertEqual(untracked.mode_of(stat.S_IFLNK | 0o777, windows=True), "120000")
        self.assertEqual(untracked.mode_of(stat.S_IFDIR | 0o755), "160000")

    def test_empty_and_binary_have_hash_and_kind_lines_only(self):
        empty = untracked.block(b"e", b"", "100644")
        self.assertEqual(empty, b"diff --git a/e b/e\nnew file mode 100644\nkumite-content-sha256 " + sha(b"")
                         + b"\nkumite-kind empty\n")
        one, two = (untracked.block(b"b.bin", b"\0" + c, "100644") for c in (b"1", b"2"))
        self.assertIn(b"kumite-kind binary\n", one)
        self.assertNotIn(b"@@", one)
        self.assertNotEqual(one, two)
        late = untracked.block(b"t", b"a" * 8000 + b"\0", "100644")
        self.assertIn(b"@@ -0,0 +1,1 @@", late)
        nested = untracked.block(b"sub/", None, "100644")
        self.assertEqual(nested, b"diff --git a/sub/ b/sub/\nnew file mode 160000\nkumite-content-sha256 -\nkumite-kind other\n")

    def test_large_text_file_has_every_line(self):
        content = b"".join(b"line %d\n" % i for i in range(120000))
        self.assertGreater(len(content), 1 << 20)
        got = untracked.block(b"big.txt", content, "100644")
        self.assertIn(b"@@ -0,0 +1,120000 @@\n", got)
        self.assertEqual(got.count(b"\n+line "), 120000)

    def test_path_quoting_matches_3_5(self):
        got = untracked.block(b"a\tb", b"x\n", "100644")
        self.assertTrue(got.startswith(b'diff --git "a/a\\tb" "b/a\\tb"\n'))
        self.assertIn(b'+++ "b/a\\tb"\n', got)
        for byte, esc in ((7, b"\\a"), (8, b"\\b"), (11, b"\\v"), (12, b"\\f"), (13, b"\\r"), (27, b"\\033")):
            self.assertEqual(untracked.quote("b/", b"x" + bytes([byte])), b'"b/x' + esc + b'"')
        self.assertEqual(untracked.quote("b/", b'q"\\'), b'"b/q\\"\\\\"')
        self.assertEqual(untracked.quote("b/", b"plain \xc3\xa9.py"), b"b/plain \xc3\xa9.py")
        self.assertEqual(untracked.quote("a/", b"x\x7f"), b'"a/x\\177"')

    def test_from_disk_reads_files_links_and_missing(self):
        with tempfile.TemporaryDirectory() as top:
            Path(top, "f.txt").write_bytes(b"hi\n")
            self.assertEqual(untracked.from_disk(top, b"f.txt"), untracked.block(b"f.txt", b"hi\n", "100644"))
            with self.assertRaises(Problem) as ctx:
                untracked.from_disk(top, b"gone.txt")
            self.assertEqual(str(ctx.exception), "work tree changed during the read; run again")
            if hasattr(os, "symlink"):
                try:
                    os.symlink("f.txt", os.path.join(top, "l"))
                except OSError:
                    return
                self.assertEqual(untracked.from_disk(top, b"l"), untracked.block(b"l", b"f.txt", "120000"))

    def test_a_path_that_changed_its_type_is_refused(self):
        """The list said nested repository (a final slash) or file; the disk now holds the other."""
        with tempfile.TemporaryDirectory() as top:
            os.mkdir(os.path.join(top, "sub"))
            Path(top, "f").write_bytes(b"x\n")
            self.assertEqual(untracked.from_disk(top, b"sub/"), untracked.block(b"sub/", None, "160000"))
            for path in (b"f/", b"sub", b"gone/"):
                with self.assertRaises(Problem, msg=path) as ctx:
                    untracked.from_disk(top, path)
                self.assertEqual(str(ctx.exception), untracked.CHANGED)

    @unittest.skipIf(os.name == "nt", "the execute bit is POSIX")
    def test_mode_is_the_one_of_the_bytes_read(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as top:
            full = os.path.join(top, "f")
            Path(full).write_bytes(b"x\n")
            os.chmod(full, 0o644)
            before = os.lstat(full)
            os.chmod(full, 0o755)
            with mock.patch.object(untracked.os, "lstat", return_value=before):
                self.assertEqual(untracked.from_disk(top, b"f"), untracked.block(b"f", b"x\n", "100755"))

    @unittest.skipIf(os.name == "nt", "O_NOFOLLOW is POSIX")
    def test_file_swapped_for_link_after_lstat_is_not_followed(self):
        from unittest import mock
        with tempfile.TemporaryDirectory() as top:
            Path(top, "secret").write_bytes(b"TOP\n")
            Path(top, "reg").write_bytes(b"x\n")
            os.symlink(os.path.join(top, "secret"), os.path.join(top, "l"))
            regular = os.lstat(os.path.join(top, "reg"))
            with mock.patch.object(untracked.os, "lstat", return_value=regular):
                with self.assertRaises(Problem):
                    untracked.from_disk(top, b"l")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "needs a FIFO")
    def test_fifo_after_lstat_does_not_block(self):
        code = ("import os, sys\nfrom unittest import mock\nfrom kumite_walkthrough import Problem, untracked\n"
                "top = sys.argv[1]\nstats = [os.lstat(os.path.join(top, n)) for n in ('reg', 'pipe')]\n"
                "for st in stats:\n    with mock.patch.object(untracked.os, 'lstat', return_value=st):\n"
                "        try:\n            untracked.from_disk(top, b'pipe')\n"
                "        except Problem as err:\n            print(err)\n")
        with tempfile.TemporaryDirectory() as top:
            Path(top, "reg").write_bytes(b"x\n")
            os.mkfifo(os.path.join(top, "pipe"))
            done = subprocess.run([sys.executable, "-c", code, top], cwd=str(ROOT), stdout=subprocess.PIPE, timeout=20)
        self.assertEqual(done.stdout.decode().splitlines(), [untracked.CHANGED] * 2)


if __name__ == "__main__":
    unittest.main()
