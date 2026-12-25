import io
import os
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
        self.assertEqual(term.link("t", "https://h.test/x", False), "t")
        self.assertEqual(term.link("t", "https://h.test/x", True), "\x1b]8;;https://h.test/x\x1b\\t\x1b]8;;\x1b\\")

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


if __name__ == "__main__":
    unittest.main()
