import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import io
import os
import re
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import Problem, term  # noqa: E402


class Tty(io.StringIO):
    def isatty(self):
        return True


class TermTests(unittest.TestCase):
    def test_control_characters_are_replaced(self):
        self.assertEqual(term.clean("a\x1b[31mb\x07c\x9bd\x7fe\x00f"), "a?[31mb?c?d?e?f")
        self.assertEqual(term.clean("one\ntwo\tx"), "one\ntwo    x")
        self.assertEqual(term.clean("café   ok"), "café   ok")

    def test_no_escapes_without_tty_or_with_no_color(self):
        self.assertTrue(term.use_color(Tty(), {"TERM": "xterm"}, platform="linux"))
        self.assertFalse(term.use_color(io.StringIO(), {"TERM": "xterm"}, platform="linux"))
        self.assertFalse(term.use_color(Tty(), {"TERM": "dumb"}, platform="linux"))
        self.assertFalse(term.use_color(Tty(), {"NO_COLOR": "1"}, platform="linux"))
        self.assertFalse(term.use_color(Tty(), {}, no_color=True, platform="linux"))

    def test_bidi_controls_and_lone_surrogates_are_replaced(self):
        for code in (0x061C, 0x200E, 0x200F, 0x202A, 0x202E, 0x2066, 0x2069, 0x2028, 0x2029, 0xDC9B):
            self.assertEqual(term.clean("a%sb" % chr(code)), "a?b", hex(code))

    def test_a_line_break_in_a_one_line_field_is_an_escape(self):
        self.assertEqual(term.show("a\nb\r\nc\u2028d\u2029e", "line"), ("a\\nb\\r\\nc\\u2028d\\u2029e", 0))
        self.assertEqual(term.show("a\nb", "command"), ("a\\nb", 0))
        self.assertEqual(term.show("a\nb\r\n\r\nc\u2028d\u2029e\\nf\tg\x0bh", "joined"), ("a b c d e\\nf    g?h", 0))
        # masked by line, as the other kinds: joined first, all that follows the key block would be hidden, or its end missed
        key = "-----BEGIN PRIVATE" + " KEY-----\nabc\n-----END PRIVATE" + " KEY-----"
        self.assertEqual(term.show("before\n" + key + "\nafter", "joined"), ("before *** *** *** after", 3))
        self.assertEqual(term.show("a\nb", "name"), ("a\\nb", 0))
        self.assertEqual(term.show("a\nb\rc", "story"), ("a\nb?c", 0))
        self.assertEqual(term.show(["+a\r", " b\nc"], "hunk"), (["+a\\r", " b\\nc"], 0))

    def test_every_kind_masks_first_and_then_cleans(self):
        url, want = "https://u:p\x9b@h\x1b[2J", "https://u:***@h?[2J"
        for kind in ("line", "joined", "story", "command"):
            self.assertEqual(term.show(url, kind), (want, 1), kind)
        self.assertEqual(term.show(["+" + url, " x"], "hunk"), (["+" + want, " x"], 1))
        self.assertEqual(term.show(["@@ -1 +1 @@ \x1bc", "+" + url], "block"), (["@@ -1 +1 @@ ?c", "+" + want], 1))
        # a form feed ends an option's name; cleaned first, the option would be missed and its value shown
        self.assertEqual(term.show("tool --password\x0cshort", "command"), ("tool --password?***", 1))
        self.assertEqual(term.show("tool --password short", "command"), ("tool --password ***", 1))
        long_path = "Src1/" + "Ab1" * 14
        self.assertEqual(term.show(long_path, "name"), (long_path, 0))  # a path is never masked, as in a header line
        with self.assertRaises(ValueError):
            term.show("x", "other")

    def test_no_input_gives_an_escape_sequence_of_its_own(self):
        every = "".join(map(chr, range(0x3000))) + "\ud800\udfff"
        texts = [term.show(every, kind)[0] for kind in ("line", "joined", "story", "command", "name")]
        texts += term.show([every], "hunk")[0] + term.show([every], "block")[0]
        for text in texts:
            self.assertIsNone(re.search("[\x00-\x09\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ud800-\udfff]", text))
        for color in term.COLORS:
            painted = term.paint(every, color, True)
            self.assertRegex(painted, r"\A\x1b\[[0-9]+m[^\x1b\x9b]*\x1b\[0m\Z")
            self.assertEqual(term.paint("a\x1bb", color, False), "a?b")
        with self.assertRaises(KeyError):
            term.paint("x", "31m\x1b]8;;", False)

    def test_links_are_text_and_only_this_module_writes_escapes(self):
        self.assertFalse(hasattr(term, "link"))
        for path in sorted((ROOT / "kumite_walkthrough").glob("*.py")):
            source = path.read_text(encoding="utf-8")
            self.assertNotIn("]8;", source, path.name)
            if path.name != "term.py":
                self.assertNotRegex(source, r"\\x1b\[|\\033|\\u001b|\\N\{ESC", path.name)

    def test_what_is_hashed_never_goes_through_the_display_path(self):
        for name in ("diff", "ids", "untracked", "gitrun"):
            source = (ROOT / "kumite_walkthrough" / (name + ".py")).read_text(encoding="utf-8")
            self.assertNotRegex(source, r"import .*\b(mask|term)\b", name)
        lines = ["+https://u:pw@h\x1b"]
        term.show(lines, "hunk")
        self.assertEqual(lines, ["+https://u:pw@h\x1b"])  # the caller's lines stay as they were

    @unittest.skipIf(os.name == "nt", "needs a pty")
    def test_open_keys_reads_from_a_pty(self):
        import pty
        master, slave = pty.openpty()
        try:
            keys = term.open_keys(os.ttyname(slave))
            os.write(master, b"n\n")
            self.assertEqual(keys.readline().strip(), "n")
            keys.close()
        finally:
            os.close(master)
            os.close(slave)
        self.assertEqual(term.key_path("linux"), "/dev/tty")

    def test_open_keys_names_conin_on_windows(self):
        asked = []

        def opener(path, *args, **kwargs):
            asked.append(path)
            return io.StringIO("x")
        with mock.patch.object(sys, "platform", "win32"):
            term.open_keys(opener=opener)
        self.assertEqual(asked, ["CONIN$"])

        def broken(*args, **kwargs):
            raise OSError("no console")
        with self.assertRaises(Problem) as ctx:
            term.open_keys(opener=broken)
        self.assertEqual(str(ctx.exception), "view needs a terminal; use render --md or --html")

    def test_windows_escape_mode_set_and_failure(self):
        calls = []

        class Kernel:
            ok = 1

            def GetStdHandle(self, which):
                calls.append(("handle", which))
                return 7

            def GetConsoleMode(self, handle, ref):
                ref.value = 0x0003
                return 1

            def SetConsoleMode(self, handle, mode):
                calls.append(("set", handle, mode))
                return self.ok

        kernel = Kernel()
        fake = types.SimpleNamespace(windll=types.SimpleNamespace(kernel32=kernel), byref=lambda x: x,
                                     c_ulong=lambda: types.SimpleNamespace(value=0))
        with mock.patch.dict(sys.modules, {"ctypes": fake}):
            self.assertTrue(term.use_color(Tty(), {}, platform="win32"))
            self.assertEqual(calls, [("handle", -11), ("set", 7, 0x0007)])
            kernel.ok = 0
            self.assertFalse(term.use_color(Tty(), {}, platform="win32"))
        with mock.patch.dict(sys.modules, {"ctypes": None}):
            self.assertFalse(term.use_color(Tty(), {}, platform="win32"))

    def test_what_another_program_says_is_masked_then_cleaned(self):
        for text in ("error: external filter 'tool --password short-value' failed 1", "warning: Bearer " + "x" * 12,
                     "fatal: https://user:pw@host/x", "error: password=short-value"):
            said = term.said(text)
            self.assertIn("***", said)
            for secret in ("short-value", "xxxx", "pw@"):
                self.assertNotIn(secret, said)
        self.assertEqual(term.said(OSError("a\x1b[2J\nb")), "a?[2J\\nb")


if __name__ == "__main__":
    unittest.main()
