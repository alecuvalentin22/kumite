import hashlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import Problem, diff  # noqa: E402


def lines(*parts):
    return ("\n".join(parts) + "\n").encode("latin-1")


def text_block(path, *hunks, old=None):
    out = ["diff --git a/%s b/%s" % (old or path, path), "index 1111111..2222222 100644",
           "--- a/%s" % (old or path), "+++ b/%s" % path]
    for h in hunks:
        out.extend(h)
    return "\n".join(out)


HUNK = ["@@ -1,2 +1,2 @@", " keep", "-old", "+new"]


class DiffTests(unittest.TestCase):
    def ids(self, *blocks):
        return [h.id for h in diff.parse(lines(*blocks))]

    def test_ids_count_per_file_from_one(self):
        got = diff.parse(lines(text_block("a.py", ["@@ -1,2 +1,3 @@ def f():", " x", "+y", " z"],
                                          ["@@ -10 +11,0 @@", "-gone"])))
        self.assertEqual([h.id for h in got], ["a.py#1", "a.py#2"])
        self.assertEqual((got[0].old_start, got[0].old_count, got[0].new_start, got[0].new_count), (1, 2, 1, 3))
        self.assertEqual((got[1].old_start, got[1].old_count, got[1].new_start, got[1].new_count), (10, 1, 11, 0))
        self.assertEqual((got[0].added, got[0].removed, got[0].kind), (1, 0, "text"))
        self.assertEqual((got[1].added, got[1].removed), (0, 1))

    def test_binary_mode_and_empty_get_hash_zero(self):
        got = diff.parse(lines(
            "diff --git a/x.bin b/x.bin", "index 1..2 100644", "Binary files a/x.bin and b/x.bin differ",
            "diff --git a/run.sh b/run.sh", "old mode 100644", "new mode 100755",
            "diff --git a/e.txt b/e.txt", "new file mode 100644", "index 0000000..e69de29"))
        self.assertEqual([(h.id, h.kind) for h in got],
                         [("x.bin#0", "binary"), ("run.sh#0", "mode"), ("e.txt#0", "empty")])
        self.assertEqual((got[0].n, got[0].old_start, got[0].added), (0, None, 0))

    def test_kind_line_wins_over_mode_line(self):
        got = diff.parse(lines("diff --git a/sub/ b/sub/", "new file mode 160000", "kumite-content-sha256 -",
                               "kumite-kind other",
                               "diff --git a/s2 b/s2", "new file mode 160000", "index 0000000..1111111"))
        self.assertEqual([h.kind for h in got], ["other", "other"])
        got = diff.parse(lines("diff --git a/e b/e", "new file mode 100644", "kumite-kind empty"))
        self.assertEqual(got[0].kind, "empty")

    def test_type_change_counts_on_across_blocks(self):
        gone = text_block("x", ["@@ -1 +0,0 @@", "-a"]).replace("+++ b/x", "+++ /dev/null")
        new = text_block("x", ["@@ -0,0 +1 @@", "+b"]).replace("--- a/x", "--- /dev/null")
        self.assertEqual(self.ids(gone, new), ["x#1", "x#2"])

    def test_binary_removal_then_link_gives_zero_and_one(self):
        got = diff.parse(lines("diff --git a/x b/x", "deleted file mode 100644",
                               "Binary files a/x and /dev/null differ",
                               text_block("x", ["@@ -0,0 +1 @@", "+target"]).replace("--- a/x", "--- /dev/null")))
        self.assertEqual([(h.id, h.kind) for h in got], [("x#0", "binary"), ("x#1", "text")])

    def test_second_block_without_hunk_is_0b_and_third_is_refused(self):
        a = ["diff --git a/x b/x", "deleted file mode 100644", "Binary files a/x and /dev/null differ"]
        b = ["diff --git a/x b/x", "new file mode 100644", "index 0000000..e69de29"]
        got = diff.parse(lines(*(a + b)))
        self.assertEqual([(h.id, h.kind) for h in got], [("x#0", "binary"), ("x#0b", "empty")])
        with self.assertRaises(Problem) as ctx:
            diff.parse(lines(*(a + b + b)))
        self.assertEqual(str(ctx.exception), "more than two blocks for one path: x")

    def test_paths_with_space_quote_tab_and_bad_utf8(self):
        spaced = ("diff --git a/my file.py b/my file.py\n--- a/my file.py\t\n+++ b/my file.py\t\n"
                  "@@ -1 +1 @@\n-a\n+b\n")
        tabbed = ('diff --git "a/a\\tb" "b/a\\tb"\n--- "a/a\\tb"\n+++ "b/a\\tb"\n@@ -1 +1 @@\n-a\n+b\n')
        quoted = ('diff --git "a/q\\"x" "b/q\\"x"\n--- "a/q\\"x"\n+++ "b/q\\"x"\n@@ -1 +1 @@\n-a\n+b\n')
        bad = (b"diff --git a/a\xff b/a\xff\n--- a/a\xff\n+++ b/a\xff\n@@ -1 +1 @@\n-a\n+b\n"
               b"diff --git a/p%q b/p%q\nBinary files a/p%q and b/p%q differ\n")
        got = diff.parse(spaced.encode() + tabbed.encode() + quoted.encode() + bad)
        self.assertEqual([h.id for h in got], ["my file.py#1", "a\tb#1", 'q"x#1', "a%FF#1", "p%q#0"])

    def test_quoted_paths_with_every_named_escape(self):
        cases = {"\\a": 7, "\\b": 8, "\\t": 9, "\\n": 10, "\\v": 11, "\\f": 12, "\\r": 13,
                 '\\"': 34, "\\\\": 92, "\\033": 27}
        for esc, byte in cases.items():
            self.assertEqual(diff.unquote(('"b/x%sy"' % esc).encode()), b"b/x" + bytes([byte]) + b"y")
            text = ('diff --git "a/x%s" "b/x%s"\nBinary files a/x%s and b/x%s differ\n' % ((esc,) * 4)).encode()
            self.assertEqual(diff.parse(text)[0].path, "x" + chr(byte))
        self.assertEqual(diff.unquote(b'"\\1"'), b"\x01")
        for bad in (b'"\\q"', b'"\\777"', b'"abc\\"'):
            with self.assertRaises(Problem) as ctx:
                diff.unquote(bad)
            self.assertEqual(str(ctx.exception), "git failed: unknown escape in a quoted path")

    def test_same_id_from_two_paths_is_refused(self):
        a = b"diff --git a/a\xff b/a\xff\nBinary files a/a\xff and b/a\xff differ\n"
        b = b"diff --git a/a%FF b/a%FF\nBinary files a/a%FF and b/a%FF differ\n"
        with self.assertRaises(Problem) as ctx:
            diff.parse(a + b)
        self.assertEqual(str(ctx.exception), "two paths give the same hunk id: a%FF#0")

    def test_heading_text_is_not_hashed(self):
        one = lines(text_block("a.py", ["@@ -1,2 +1,2 @@ def f():", " keep", "-old", "+new"]))
        two = lines(text_block("a.py", ["@@ -1,2 +1,2 @@ class Other:", " keep", "-old", "+new"]))
        self.assertEqual(diff.digest(one), diff.digest(two))
        changed = lines(text_block("a.py", ["@@ -1,2 +1,2 @@ def f():", " keep", "-old", "+newer"]))
        self.assertNotEqual(diff.digest(one), diff.digest(changed))

    def test_empty_line_in_hunk_is_context(self):
        got = diff.parse(lines(text_block("a.py", ["@@ -1,3 +1,3 @@", " a", "", "-b", "+c"],
                                          ["@@ -9 +9 @@", "-x", "+y"])))
        self.assertEqual([h.id for h in got], ["a.py#1", "a.py#2"])
        self.assertEqual(got[0].lines, [b" a", b"", b"-b", b"+c"])
        self.assertEqual((got[0].added, got[0].removed), (1, 1))

    def test_hash_is_sha256_of_canonical_text(self):
        raw = lines(text_block("a.py", ["@@ -1 +1 @@ head", "-a", "+b"]))
        exact = lines(text_block("a.py", ["@@ -1 +1 @@", "-a", "+b"]))
        self.assertEqual(diff.canonical(raw), exact)
        self.assertEqual(diff.digest(raw), hashlib.sha256(exact).hexdigest())
        self.assertEqual(diff.parse(b""), [])

    def test_emptied_file_and_deleted_file_differ(self):
        got = diff.parse(lines(
            text_block("emptied.txt", ["@@ -1,2 +0,0 @@", "-a", "-b"]),
            "diff --git a/gone.txt b/gone.txt", "deleted file mode 100644", "index 1111111..0000000",
            "--- a/gone.txt", "+++ /dev/null", "@@ -1,2 +0,0 @@", "-a", "-b",
            "diff --git a/made.txt b/made.txt", "new file mode 100644", "index 0000000..2222222",
            "--- /dev/null", "+++ b/made.txt", "@@ -0,0 +1 @@", "+a",
            "diff --git a/e.txt b/e.txt", "deleted file mode 100644", "index e69de29..0000000"))
        self.assertEqual([(h.id, h.file) for h in got],
                         [("emptied.txt#1", "changed"), ("gone.txt#1", "deleted"),
                          ("made.txt#1", "new"), ("e.txt#0", "deleted")])


if __name__ == "__main__":
    unittest.main()
