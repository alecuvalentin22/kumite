import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import hashlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import Problem, diff, untracked  # noqa: E402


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
            text = ('diff --git "a/x%s" "b/x%s"\nBinary files "a/x%s" and "b/x%s" differ\n' % ((esc,) * 4)).encode()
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
        self.assertEqual(str(ctx.exception), "two files are shown with one path: a%FF")
        text = b"diff --git a/a\xff b/a\xff\nindex 11..22 100644\n--- a/a\xff\n+++ b/a\xff\n@@ -1 +1 @@\n-a\n+b\n"
        for both in (text + b, b + text):  # #0 and #1: the ids differ, the path does not
            with self.assertRaises(Problem) as ctx:
                diff.parse(both)
            self.assertEqual(str(ctx.exception), "two files are shown with one path: a%FF")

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

    def refused(self, text, words=""):
        with self.assertRaises(Problem, msg=repr(text)) as ctx:
            diff.parse(text)
        self.assertIn(words, str(ctx.exception), text)

    def test_moved_binary_mode_and_deleted_together(self):
        """One change with everything: a moved file is a removal and an addition (renames are off)."""
        a, b, c, d = ("%x" % n * 40 for n in (1, 2, 3, 4))
        zero, pin = "0" * 40, "kumite-content-sha256 " + "5" * 64
        parts = ["diff --git a/gone.txt b/gone.txt", "deleted file mode 100644", "index %s..%s" % (a, zero),
                 "--- a/gone.txt", "+++ /dev/null", "@@ -1,2 +0,0 @@", "-one", "-two",
                 "diff --git a/new name.py b/new name.py", "new file mode 100644", "index %s..%s" % (zero, b),
                 "--- /dev/null", "+++ b/new name.py\t", "@@ -0,0 +1,2 @@", "+x = 1", "+y = 2",
                 "diff --git a/old.py b/old.py", "deleted file mode 100644", "index %s..%s" % (b, zero),
                 "--- a/old.py", "+++ /dev/null", "@@ -1,2 +0,0 @@", "-x = 1", "-y = 2",
                 "diff --git a/pic.bin b/pic.bin", "index %s..%s 100644" % (c, d),
                 "Binary files a/pic.bin and b/pic.bin differ", pin,
                 "diff --git a/run.sh b/run.sh", "old mode 100644", "new mode 100755",
                 "diff --git a/tool.py b/tool.py", "old mode 100644", "new mode 100755", "index %s..%s" % (a, c),
                 "--- a/tool.py", "+++ b/tool.py", "@@ -4 +4 @@ def f():", "-a", "+b", "@@ -9,0 +10 @@", "+c"]
        got = diff.parse(lines(*parts))
        self.assertEqual([tuple(h)[:11] + (h.file,) for h in got], [
            ("gone.txt#1", "gone.txt", 1, 1, 2, 0, 0, 0, 2, "text", b"@@ -1,2 +0,0 @@", "deleted"),
            ("new name.py#1", "new name.py", 1, 0, 0, 1, 2, 2, 0, "text", b"@@ -0,0 +1,2 @@", "new"),
            ("old.py#1", "old.py", 1, 1, 2, 0, 0, 0, 2, "text", b"@@ -1,2 +0,0 @@", "deleted"),
            ("pic.bin#0", "pic.bin", 0, None, None, None, None, 0, 0, "binary", None, "changed"),
            ("run.sh#0", "run.sh", 0, None, None, None, None, 0, 0, "mode", None, "changed"),
            ("tool.py#1", "tool.py", 1, 4, 1, 4, 1, 1, 1, "text", b"@@ -4 +4 @@ def f():", "changed"),
            ("tool.py#2", "tool.py", 2, 9, 0, 10, 1, 1, 0, "text", b"@@ -9,0 +10 @@", "changed")])
        exact = lines(*parts).replace(b" def f():", b"")
        self.assertEqual(diff.canonical(lines(*parts)), exact)
        self.assertEqual(diff.digest(lines(*parts)), hashlib.sha256(exact).hexdigest())
        self.assertEqual([h.id for h in diff.parse(exact)], [h.id for h in got])

    def test_content_that_looks_like_a_header_stays_content(self):
        body = ["--- a/other.py", "-diff --git a/z b/z", "-@@ -1 +1 @@ x", "+++ b/other.py",
                "+Binary files a/z and b/z differ", "+@@ -1 +1 @@ x", " @@ -5 +5 @@ kept",
                " kumite-kind empty"]
        raw = lines(text_block("a.py", ["@@ -1,5 +1,5 @@ cut"] + body), text_block("b.py", HUNK))
        got = diff.parse(raw)
        self.assertEqual([h.id for h in got], ["a.py#1", "b.py#1"])
        self.assertEqual(got[0].lines, [ln.encode() for ln in body])
        self.assertEqual((got[0].added, got[0].removed, got[0].kind), (3, 3, "text"))
        self.assertEqual(diff.canonical(raw), raw.replace(b"@@ cut\n", b"@@\n"))

    def test_counts_must_match_the_lines(self):
        for hunk in (["@@ -1,2 +1,3 @@", " keep", "-old", "+new"], ["@@ -1,3 +1,2 @@", " keep", "-old", "+new"],
                     ["@@ -1,2 +1,1 @@", " keep", "-old", "+new"], ["@@ -1 +1,2 @@", " keep", "-old", "+new"],
                     ["@@ -1,2 +1,2 @@", " keep", "-old", "+new", ""], ["@@ -0,0 +0,0 @@"], ["@@ -1 +1 @@"]):
            for after in ((), (text_block("b.py", HUNK),)):
                self.refused(lines(text_block("a.py", hunk), *after), "git failed: ")
        for header in ("@@ -1,2 +1,2", "@@ -1,2 +1,2 @@x", "@@ -%s +1 @@" % ("9" * 5000)):
            self.refused(lines(text_block("a.py", [header] + HUNK[1:])), "bad hunk header")

    def test_every_cut_inside_a_block_is_refused(self):
        """A text cut at any byte is an error, unless the cut falls where a shorter diff is whole."""
        first, zero = lines(text_block("a.py", HUNK)), "0" * 40
        for block in (lines(text_block("b.py", HUNK, ["@@ -9 +9 @@", "-x", "+y"])),
                      lines("diff --git a/n b/n", "new file mode 100644", "index %s..%s" % (zero, "2" * 40),
                            "--- /dev/null", "+++ b/n", "@@ -0,0 +1,2 @@", "+a", "+b"),
                      lines("diff --git a/n b/n", "deleted file mode 100644", "index %s..%s" % ("2" * 40, zero),
                            "Binary files a/n and /dev/null differ"),
                      lines("diff --git a/n b/n", "old mode 100644", "new mode 100755", "index 1..2",
                            "--- a/n", "+++ b/n", "@@ -1 +1 @@", "-a", "+b"),
                      untracked.block(b"n", b"a\nb\n", "100644"), untracked.block(b"n", b"\0", "100644"),
                      untracked.block(b"n", b"", "100644")):
            whole = [n for n in range(1, len(block))
                     if block[:n].endswith((b"\n+new\n", b"new mode 100755\n"))]
            for n in range(1, len(block)):
                if n in whole:
                    diff.parse(first + block[:n])
                else:
                    self.refused(first + block[:n])
            diff.parse(first + block)

    def test_unknown_lines_are_refused(self):
        good = ["diff --git a/x b/x", "index 1..2 100644", "--- a/x", "+++ b/x", "@@ -1 +1 @@", "-a", "+b"]
        diff.parse(lines(*good))
        for at in range(len(good) + 1):
            for line in ("* Unmerged path y", "warning: x", "", "similarity index 90%", "\\ something else"):
                if (at, line) != (len(good), ""):
                    self.refused(lines(*(good[:at] + [line] + good[at:])), "git failed: ")
        self.refused(lines("diff --git a/x b/x", "new file mode 100644", "kumite-kind text"))

    def test_no_final_newline_marker_only_where_a_side_ends(self):
        mark = "\\ No newline at end of file"
        ok = diff.parse(lines(text_block("x", ["@@ -1,2 +1,2 @@", " k", "-a", mark, "+b", mark]),
                              text_block("y", ["@@ -1 +1,2 @@", "+n", " k", mark])))
        self.assertEqual([(h.added, h.removed, len(h.lines)) for h in ok], [(1, 1, 5), (1, 0, 3)])
        for body in ((mark, " k", "-a", "+b"), (" k", mark, "-a", "+b"), (" k", "-a", "+b", mark, mark)):
            self.refused(lines(text_block("x", ("@@ -1,2 +1,2 @@",) + body)), "git failed: ")

    def test_names_and_sides_of_a_block_must_agree(self):
        hunk = ["@@ -1 +0,0 @@", "-a"]
        for block in (["diff --git a/x b/y", "--- a/x", "+++ b/y", "@@ -1 +1 @@", "-a", "+b"],
                      ["diff --git a/x b/x", "--- a/x", "+++ b/y", "@@ -1 +1 @@", "-a", "+b"],
                      ["diff --git a/x b/x", "--- /dev/null", "+++ /dev/null"] + hunk,
                      ["diff --git a/x b/x", "deleted file mode 100644", "--- a/x", "+++ b/x"] + hunk,
                      ["diff --git a/x b/x", "new file mode 100644", "--- a/x", "+++ /dev/null"] + hunk,
                      ["diff --git a/x b/x", "--- a/x", "+++ /dev/null", "@@ -1 +1 @@", "-a", "+b"],
                      ["diff --git a/x b/x", "Binary files a/x and b/y differ"],
                      ["diff --git x x", "Binary files x and x differ"],
                      ['diff --git "a/x" "b/y"', 'Binary files "a/x" and "b/y" differ'],
                      ['diff --git "a/x"y" "b/x"y"', 'Binary files "a/x"y" and "b/x"y" differ']):
            self.refused(lines(*block))
        self.refused(lines(text_block("x", HUNK), text_block("x", HUNK)), "not a removal and an addition: x")

    def test_binary_file_named_like_a_deletion_is_not_one(self):
        name = "x and /dev/null"
        got = diff.parse(lines("diff --git a/%s b/%s" % (name, name), "index 1..2 100644",
                               "Binary files a/%s and b/%s differ" % (name, name),
                               "diff --git a/y b/y", "Binary files a/y and /dev/null differ",
                               "diff --git a/z b/z", "Binary files /dev/null and b/z differ"))
        self.assertEqual([(h.path, h.file) for h in got], [(name, "changed"), ("y", "deleted"), ("z", "new")])

    def test_untracked_blocks_are_read_back(self):
        blocks = [(b"a b", b"--- a\n@@ -1 +1 @@ x\n\nend"), (b'q"\t\\', b"x\r\n"), (b"e", b""), (b"n", b"\0")]
        text = b"".join(untracked.block(p, c, "100644") for p, c in blocks) + untracked.block(b"sub/", None, "")
        got = diff.parse(text)
        self.assertEqual([(h.path, h.kind, h.added, h.file) for h in got],
                         [("a b", "text", 4, "new"), ('q"\t\\', "text", 1, "new"), ("e", "empty", 0, "new"),
                          ("n", "binary", 0, "new"), ("sub/", "other", 0, "new")])
        self.assertEqual(diff.canonical(text), text)

    def test_the_mode_is_on_the_first_hunk_of_a_block_only(self):
        two = "@@ -1 +1 @@\n-a\n+b\n@@ -9 +9 @@\n-a\n+b\n"
        text = "diff --git a/r b/r\nold mode 100644\nnew mode 100755\nindex 11..22\n--- a/r\n+++ b/r\n" + two
        text += "diff --git a/s b/s\nindex 11..22 100644\n--- a/s\n+++ b/s\n" + two
        got = diff.parse(text.encode())
        self.assertEqual([h.mode for h in got], [("100644", "100755"), None, None, None])
        self.assertIsNone(diff.Hunk(*got[0][:-1]).mode)  # the field has a default


if __name__ == "__main__":
    unittest.main()
