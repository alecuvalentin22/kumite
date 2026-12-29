import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import curses
import errno
import io
import json
import os
import re
import select as waiting
import signal
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from kumite_walkthrough import Problem, cli, diagram, term, viewer_curses, viewer_plain  # noqa: E402
from kumite_walkthrough.gaps import Line  # noqa: E402
from test_walkthrough_cli_check import Base, tool  # noqa: E402
from test_walkthrough_gaps import change, check, tour_of  # noqa: E402
from test_walkthrough_md import full  # noqa: E402

try:
    import fcntl
    import pty
    import termios
except ImportError:
    pty = None
SECRET = "hun" + "ter2"
LONG = "Ab1" * 14


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


class Window:
    """A stub window: cells of the screen it lies on, and what a real one refuses."""

    def __init__(self, lib, h, w, y=0, x=0):
        self.lib, self.h, self.w, self.y, self.x, self.at = lib, h, w, y, x, (0, 0)

    def addstr(self, y, x, text, attr=0):
        assert text == term.clean(text, True), ascii(text)
        assert 0 <= y < self.h and x + diagram.columns(text) < self.w, (y, x, text, self.w)
        self.at = (y, x)
        for c, n in diagram._steps(text):
            if n == 0:
                self.lib.cells[self.y + y][self.x + x - 1][0] += c
            n += c in self.lib.wide
            if x + n > self.w:
                self._next_row()
            y, x = self.at
            for k in range(n):
                self.lib.cells[self.y + y][self.x + x + k] = [c if k == 0 else "", attr]
            x += n
            self.at = (y, x)
            if x == self.w:
                self._next_row()
                y, x = self.at

    def _next_row(self):
        """As curses does it: a text goes on in the next row, and in the last one that is an error."""
        if self.at[0] + 1 == self.h:
            raise curses.error("addwstr() returned ERR")
        self.at = (self.at[0] + 1, 0)

    def getyx(self):
        return self.at

    def clrtobot(self):
        y, x = self.at
        for row in range(y, self.h):
            for column in range(x if row == y else 0, self.w):
                self.lib.cells[self.y + row][self.x + column] = [" ", 0]

    def derwin(self, h, w, y, x):
        assert h > 0 and w > 0 and y + h <= self.h and x + w <= self.w
        return Window(self.lib, h, w, y, x)

    def getmaxyx(self):
        return self.lib.size

    def erase(self):
        self.h, self.w = self.lib.size
        self.lib.cells = [[[" ", 0] for _ in range(self.w)] for _ in range(self.h)]

    def vline(self, y, x, ch, n):
        for k in range(n):
            self.lib.cells[y + k][x] = [chr(ch), 0]

    def keypad(self, on):
        pass

    touchwin = refresh = lambda self: None

    def timeout(self, ms):
        assert ms > 0
        self.ms = ms

    def getch(self):
        """The next key; before each one the screen is kept. A number waits so many seconds, an exception is raised."""
        lib = self.lib
        if lib.wait > 0:
            lib.wait -= self.ms / 1000
            lib.clock.now += self.ms / 1000
            return -1
        lib.shots.append(["".join(c for c, _ in row) for row in lib.cells])
        lib.looks.append([[a for _, a in row] for row in lib.cells])
        key = next(lib.keys)
        if callable(key):
            return key() or -1
        if isinstance(key, (int, float)):
            lib.wait = key
            return -1
        if isinstance(key, tuple):
            lib.size = key
            return lib.KEY_RESIZE
        return key if isinstance(key, int) else ord(key)


class Lib:
    """A stub of the curses module."""
    error = curses.error
    A_BOLD, A_REVERSE, A_DIM = curses.A_BOLD, curses.A_REVERSE, curses.A_DIM
    KEY_LEFT, KEY_RIGHT, KEY_ENTER, KEY_RESIZE = curses.KEY_LEFT, curses.KEY_RIGHT, curses.KEY_ENTER, curses.KEY_RESIZE

    def __init__(self, keys, size=(24, 80), colors=True, wide=""):
        self.wide = wide  # characters that take one cell more here than Unicode says
        self.keys, self.size, self.colors, self.clock = iter(keys), size, colors, Clock()
        self.calls, self.shots, self.looks, self.cells, self.wait = [], [], [], [], 0

    def initscr(self):
        self.calls.append("initscr")
        return Window(self, *self.size)

    def has_colors(self):
        return self.colors

    def tigetstr(self, name):
        return b"x"

    def color_pair(self, n):
        return n << 8

    def __getattr__(self, name):
        if name not in ("noecho", "cbreak", "curs_set", "start_color", "use_default_colors", "init_pair", "endwin"):
            raise AttributeError(name)
        return lambda *args: self.calls.append(name)


class Speaker:
    child = None

    def __init__(self):
        self.stops = 0

    def speak(self, text):
        self.child = object()

    def stop(self):
        self.stops += 1
        self.child = None

    def done(self):
        return False


def walk(result, *keys, **kw):
    """The stub after the viewer ran with these keys: shots[k] is what was seen before key k."""
    lib = Lib(keys, kw.pop("size", (24, 80)), kw.pop("colors", True), kw.pop("wide", ""))
    kw.setdefault("alive", lambda: True)
    kw.setdefault("environ", {})
    viewer_curses.run(result, kw.pop("speaker", None) or viewer_plain.Silent(), lib, clock=lib.clock, **kw)
    return lib


def right(shot, top=0):
    return [row[21:].rstrip() for row in shot[top:-1]]


class DrawTests(Base):
    def result(self, leave=(), before=None, after=None, **more):
        repo, got = change(self, before or {"a.py": "1\n", "b.py": "old\n"}, after or {"a.py": "2\n", "b.py": "new\n"})
        return check(repo, tour_of(got, leave, **more))

    def rich(self, text=None):
        repo, got = change(self, {"a.py": "x = 1\n"}, {"a.py": "x = 'two'  # why\n"})
        return check(repo, full(got, text))

    def test_text_pane_holds_example_and_links(self):
        result = self.rich()
        shot = walk(result, "q", size=(140, 130)).shots[0]
        rows = [row[33:].rstrip() for row in shot]
        want = ["Story", "  The story.", "Example", "  an input", "Result", "  an output", "Before", "  it failed", "Now", "  it works", "Links", "Findings",
                "F2 closed nit, a.py line 1 (old side)", "Check by hand", "- Look here", "After merge (shown only, nothing is run)", "1 of 1: first --now"]
        at = [rows.index(row) for row in want]
        self.assertEqual(at, sorted(at))
        href = result.tour["stops"][0]["see_also"][0]["href"]
        self.assertEqual(rows[rows.index("Links") + 1], "1. The title: " + href)
        self.assertLess(rows.index("Summary"), rows.index("Story"))
        self.assertIn("After this stop you can answer: Who wins?", rows[:rows.index("Story")])
        self.assertIn("Tour: The tour", rows)
        self.assertIn("NOT READY: 1 open blocker/important findings", rows)

    def test_the_line_of_a_risk_has_its_colour_and_its_word(self):
        colours = {name: n << 8 for n, name in enumerate(term.COLORS, 1)}
        for risk, name in (("high", "remove"), ("medium", "number"), ("low", "add")):
            result = self.result()
            result.tour["stops"][0].update(risk=risk, risk_reason="why")
            lib = walk(result, "q")
            y = next(y for y, row in enumerate(right(lib.shots[0])) if row == "Risk: %s, why" % risk)
            self.assertEqual(lib.looks[0][y][21], colours[name])

    def test_every_line_of_every_page_is_reachable(self):
        lines = ["%d %s" % (n, "wide " * 30) for n in range(40)]
        result = self.result(after={"a.py": "\n".join(lines) + "\n", "b.py": "new\n"})
        lib = walk(result, *("j" * 200 + "J" * 60 + "q"))
        diff = "".join(shot[row][21:] for shot in lib.shots for row in range(13)).replace("~ ", "")
        for line in lines:
            self.assertIn("+" + line[:50], diff)
        self.assertRegex(lib.shots[-1][-1], r"^diff (\d+)-\1/\1 text (\d+)-\2/\2 ")

    def test_gaps_screen_draws_unclaimed_hunk_with_its_diff(self):
        lib = walk(self.result(["b.py#1"]), "n", "u", "a", "q")
        for shot in (lib.shots[0], lib.shots[2]):
            self.assertTrue(shot[0].startswith(">   Not covered (1)"))
            for row in ("Problems", "Not covered", "b.py#1", "-old", "+new", "NOT READY: check failed (1 errors)"):
                self.assertIn(row, right(shot))
        self.assertTrue(lib.shots[1][1].startswith(">"))
        self.assertIn("+2", right(lib.shots[1]))
        self.assertIn("coverage: 1 of 2 hunks claimed, 1 not covered", right(lib.shots[3]))
        clean = walk(self.result(), "u", "q")
        self.assertFalse([row for shot in clean.shots for row in shot if "Not covered" in row])
        self.assertIn("nothing uncovered", clean.shots[1][-1])

    def test_secret_literal_is_absent(self):
        text = LONG[:39]  # the longest that fits in the name of a part
        repo, got = change(self, {"a.py": "1\n"}, {"a.py": "password = %s\n%s\n" % (SECRET, LONG)})
        for leave in ((), ("a.py#1",)):
            tour = full(got, text)
            tour["stops"][0]["story"] = LONG
            tour["after_merge_source"] = tour["findings"][0]["report"] = "r.md"  # a path is shown as it is, by the rule of term.show
            tour["stops"][0]["hunks"] = ["a.py#1"] if not leave else ["no.py#1"]
            lib = walk(check(repo, tour), "a", "a", *("n" + "J" * 40 + "q"), size=(40, 200))
            seen = "\n".join(row for shot in lib.shots for row in shot)
            self.assertIn("+password = ***", seen)
            for secret in (SECRET, LONG[:20]):
                self.assertNotIn(secret, seen)

    def test_wide_and_combining_characters_keep_the_panes(self):
        text = "\u6f22\u5b57e\u0301\U0001f600" * 40
        repo, got = change(self, {"a.py": "1\n"}, {"a.py": text + "\n"})
        tour = tour_of(got, title="t", parts=[{"id": "P1", "name": "\u6f22" * 40}, {"id": "P2", "name": "e\u0301" * 20}])
        tour["stops"][0].update(heading="\u6f22" * 60, story=text, part_ids=["P2"])
        for size, top in (((24, 80), 1), ((40, 121), 8)):
            lib = walk(check(repo, tour), *("j" * 5 + "J" * 9 + "q"), size=size)  # the stub refuses text past the edge
            left = min(size[1] // 4, 36)
            self.assertEqual({lib.cells[y][left][0] for y in range(top, size[0] - 1)}, {"|"})
        line = Line("diff", "+" + text, "a.py")
        for width in (20, 21, 58):
            rows = viewer_curses.fold(line, width)
            self.assertEqual("".join(line.text[r.start:r.end] for r in rows), line.text)
            self.assertLessEqual(max(diagram.columns(line.text[r.start:r.end]) + 2 * bool(r.start) for r in rows), width)
            self.assertEqual("".join(t for r in rows for t, _ in viewer_curses.pieces(r)), line.text)

    def test_a_folded_line_cannot_pass_for_a_new_one(self):
        lib = walk(self.result(after={"a.py": "x" * 57 + "-removed\n", "b.py": "new\n"}), "q")
        self.assertIn("~ -removed", right(lib.shots[0]))
        rows = viewer_curses.fold(Line("note", "  " + "word " * 20, None), 30)
        self.assertTrue(all(r.line.text[:r.end].endswith(" ") for r in rows))

    def test_a_character_the_terminal_lacks_is_shown_as_its_number(self):
        with mock.patch.object(Window, "encoding", "ascii", create=True):
            lib = walk(self.result(title="caf\u00e9"), "q", size=(60, 100))
        self.assertIn("Tour: caf\\xe9", "\n".join(lib.shots[0]))

    def marked(self, lib, row, text):
        """This row of the right side of the first screen holds the text and then the mark, and the status line says why."""
        self.assertEqual(right(lib.shots[0])[row].rsplit(None, 1), [text, "~"])
        y, x = row, len("".join(c for c in lib.shots[0][row]).rstrip()) - 1
        self.assertEqual(lib.shots[0][y][x], "~")
        self.assertTrue(lib.shots[0][-1].startswith("a line does not fit here; --plain shows it  diff "), lib.shots[0][-1])

    def test_a_row_that_cannot_be_written_ends_with_a_mark_and_the_status_line_says_so(self):
        real = Window.addstr

        def addstr(window, y, x, text, attr=0):
            if "fresh" in text:
                raise curses.error("addwstr() returned ERR")
            real(window, y, x, text, attr)
        with mock.patch.object(Window, "addstr", addstr):
            lib = walk(self.result(after={"a.py": "fresh\n", "b.py": "new\n"}), "q")
        rows = right(lib.shots[0])
        self.marked(lib, rows.index("-1") + 1, "+")
        self.assertNotIn("does not fit", walk(self.result(), "q").shots[0][-1])

    def test_a_character_with_more_cells_than_unicode_says_is_not_written_over(self):
        omega = "\u03a9"
        result = self.result(after={"a.py": omega + "=1\n" + omega * 40 + "\nx\n", "b.py": "new\n"})
        lib = walk(result, "q", wide=omega)
        rows = right(lib.shots[0])
        at = rows.index("-1") + 1
        self.marked(lib, at, "+" + omega + "=1")
        self.assertRegex(rows[at + 1], "^\\+" + omega + "+ *~$")
        self.assertEqual(rows[at + 2], "+x")  # nothing of the row above ran into it
        self.assertEqual({lib.cells[y][20][0] for y in range(23)}, {"|"})
        self.assertNotIn("does not fit", walk(result, "q").shots[0][-1])

    def test_a_row_that_is_full_before_its_last_piece_ends_with_a_mark(self):
        repo, got = change(self, {"a.py": "1\n"}, {"a.py": "2\n"})
        parts = [{"id": "P%d" % n, "name": name} for n, name in enumerate(("a" * 35, "b" * 36, "last"), 1)]
        lib = walk(check(repo, tour_of(got, parts=parts)), "q")
        self.assertEqual(lib.shots[0][0].rstrip(), "Parts: " + "a" * 35 + " " + "b" * 35 + "~")
        self.assertIn("does not fit", lib.shots[0][-1])

    def test_colours_of_a_diff_line_and_of_its_words(self):
        line = Line("diff", "+x = 'two'  # why", "a.py")
        self.assertEqual(viewer_curses.pieces(viewer_curses.Row(line, 0, len(line.text))),
                         [("+", "add"), ("x = ", "add"), ("'two'", "string"), ("  ", "add"), ("# why", "comment")])
        self.assertEqual(viewer_curses.pieces(viewer_curses.Row(line, 6, 12)), [("two'", "string"), ("  ", "add")])
        lib = walk(self.rich(), "q", size=(60, 100))
        looks = {row[26:].rstrip(): lib.looks[0][y][26] for y, row in enumerate(lib.shots[0])}
        pair = {name: n << 8 for n, name in enumerate(term.COLORS, 1)}
        self.assertEqual((looks["-x = 1"], looks["+x = 'two'  # why"]), (pair["remove"], pair["add"]))
        lib = walk(self.rich(), "q", size=(60, 100), color=False)
        self.assertNotIn("start_color", lib.calls)
        self.assertLessEqual({a for row in lib.looks[0] for a in row}, {0, curses.A_REVERSE, curses.A_BOLD | curses.A_REVERSE})

    def test_stop_list_marks_the_risk_and_follows_the_stop(self):
        names = {"f%02d" % n: "x\n" for n in range(40)}
        repo, got = change(self, {}, names)
        tour = tour_of(got)
        for stop, risk in zip(tour["stops"], ("high", "medium", "low")):
            stop.update(risk=risk, risk_reason="r")
            if risk == "low":
                stop.pop("risk_reason")
        lib = walk(check(repo, tour), "g", "4", "0", "\n", "q")
        self.assertEqual([row[:6] for row in lib.shots[0][:3]], [">!! S1", " !  S2", "    S3"])
        self.assertIn("go to stop: 4", lib.shots[2][-1])
        self.assertEqual([row[4:7] for row in lib.shots[4] if row.startswith(">")], ["S40"])

    def test_diagram_or_one_line_of_parts(self):
        lib = walk(self.rich(), "q", size=(32, 100))
        self.assertIn("*two part", "\n".join(lib.shots[0][:8]))
        result = self.rich()
        result.tour["parts"] += [{"id": "P%d" % n, "name": "part %d" % n} for n in range(3, 9)]
        result.tour["ties"] = [{"from": "P%d" % n, "to": "P%d" % (n + 1)} for n in range(1, 8)]
        result.tour["stops"][0]["part_ids"] = ["P7"]
        lib = walk(result, "q", size=(32, 100))
        self.assertIn("*part 7", "\n".join(lib.shots[0][:7]))
        self.assertIn("all of it is in the text of stop 1", lib.shots[0][7])
        self.assertTrue(walk(self.rich(), "q").shots[0][0].startswith("Parts: one part *two part"))

    def test_pulse_toggles_and_no_motion_is_static(self):
        result = self.rich()

        def looks(**kw):
            lib = walk(result, 0.5, 0.5, 0.5, "q", **kw)
            return [shot[0][16] for shot in lib.looks]
        hot = curses.A_BOLD | curses.A_REVERSE
        self.assertEqual(looks(), [hot, 0, hot, 0])
        self.assertEqual(looks(environ={"KUMITE_NO_MOTION": "1"}), [hot] * 4)
        self.assertEqual(looks(colors=False), [hot] * 4)
        self.assertEqual(looks(color=False), [hot] * 4)

    def test_too_small_and_back(self):
        lib = walk(self.result(), (20, 60), (1, 2), (24, 80), "n", (50, 160), "q")
        self.assertEqual(lib.shots[1][0].rstrip(), "terminal too small: need 80x24, have 60x20")
        self.assertEqual(lib.shots[3], lib.shots[0])
        self.assertIn("Stop 2 of 2, S2", lib.shots[5][0])

    def test_the_timer_waits_while_the_terminal_is_too_small(self):
        lib = walk(self.result(), (20, 60), 12, (24, 80), 4, 2, "q", auto=True, auto_seconds=5)
        self.assertIn("Stop 1 of 2, S1", "\n".join(lib.shots[3]))
        self.assertIn("Stop 1 of 2, S1", "\n".join(lib.shots[4]))
        self.assertIn("Stop 2 of 2, S2", "\n".join(lib.shots[5]))

    def test_a_stop_that_was_read_while_the_terminal_is_too_small_is_still_shown(self):
        speaker = Speaker()
        speaker.done = lambda: True
        lib = walk(self.result(), (20, 60), 12, (24, 80), 4, 2, "q", auto=True, speak=True, speaker=speaker)
        for shot, want in ((3, "Stop 1 of 2, S1"), (4, "Stop 1 of 2, S1"), (5, "Stop 2 of 2, S2")):
            self.assertIn(want, "\n".join(lib.shots[shot]))

    def test_a_smaller_text_after_a_resize_is_still_shown(self):
        lib = walk(self.result(after={"a.py": "word " * 400 + "\n", "b.py": "new\n"}), *("j" * 45), (24, 300), "q")
        self.assertRegex(lib.shots[-1][-1], r"^diff (\d+)-\1/\1 ")

    def test_auto_moves_and_a_voice_that_is_not_there_is_said(self):
        lib = walk(self.result(), "a", 6, "s", "q", auto=True, auto_seconds=5)
        self.assertIn("Stop 2 of 2, S2", "\n".join(lib.shots[2]))
        self.assertIn("auto", lib.shots[2][-1])
        self.assertIn("no voice in this viewer", lib.shots[3][-1])


class LeaveTests(Base):
    def setUp(self):
        repo, got, _ = self.made()
        self.result = check(repo, tour_of(got))
        self.before = {n: signal.getsignal(n) for n in (signal.SIGINT, signal.SIGTERM)}

    def leaves(self, kind, *keys, **kw):
        speaker, lib = Speaker(), Lib(keys)
        kw.setdefault("alive", lambda: True)
        with self.assertRaises(kind) if kind else mock.MagicMock() as caught:
            viewer_curses.run(self.result, speaker, lib, clock=lib.clock, environ={}, **kw)
        self.assertEqual(lib.calls[-1], "endwin")
        self.assertGreaterEqual(speaker.stops, 2)  # once by the first stop, once on the way out
        self.assertEqual({n: signal.getsignal(n) for n in self.before}, self.before)
        return caught

    def test_terminal_restored_on_quit_and_on_exception(self):
        self.leaves(None, "q")
        with mock.patch.object(viewer_curses.Viewer, "draw", side_effect=RuntimeError("x")):
            self.leaves(RuntimeError)
        with mock.patch.object(viewer_curses, "_styles", side_effect=curses.error("x")):  # before there is a player
            lib, speaker = Lib("q"), Speaker()
            with self.assertRaises(curses.error):
                viewer_curses.run(self.result, speaker, lib)
            self.assertEqual((lib.calls[-1], speaker.stops), ("endwin", 1))

    def test_the_speaker_is_stopped_when_the_terminal_cannot_be_restored(self):
        lib, speaker = Lib("q"), Speaker()
        lib.endwin = mock.Mock(side_effect=curses.error("endwin() returned ERR"))
        with self.assertRaises(curses.error):
            viewer_curses.run(self.result, speaker, lib, environ={})
        self.assertEqual(speaker.stops, 3)
        self.assertEqual({n: signal.getsignal(n) for n in self.before}, self.before)

    @unittest.skipIf(os.name == "nt", "a signal ends the program at once there")
    def test_signals_leave_by_the_same_way(self):
        self.leaves(KeyboardInterrupt, lambda: os.kill(os.getpid(), signal.SIGINT))
        got = []
        for number in (signal.SIGTERM, signal.SIGHUP):
            old = signal.signal(number, lambda n, frame: got.append(n))
            try:
                self.before[number] = signal.getsignal(number)
                self.assertEqual(str(self.leaves(Problem, lambda: os.kill(os.getpid(), number)).exception), "ended by signal %d" % number)
            finally:
                signal.signal(number, old)
                self.before[number] = old
        self.assertEqual(got, [signal.SIGTERM, signal.SIGHUP])

    def test_a_terminal_that_is_gone_is_an_error(self):
        self.assertIn("the terminal is gone", str(self.leaves(Problem, lambda: None, alive=lambda: False).exception))


class ChoiceTests(Base):
    def view(self, *args, **kw):
        """(exit code, standard error, arguments of the full screen, what the plain viewer was given)."""
        _, _, path = self.made()
        repo = os.path.join(os.path.dirname(path), "repo")
        tty = kw.pop("tty", (True, True))
        streams = [io.StringIO(), io.StringIO()]
        for stream, answer in zip(streams, tty):
            stream.isatty = lambda answer=answer: answer
        err = io.StringIO()
        with mock.patch.object(sys, "stdin", streams[0]), mock.patch.object(sys, "stdout", streams[1]), mock.patch.object(sys, "stderr", err), \
                mock.patch.object(viewer_curses, "run") as full, mock.patch.object(viewer_plain, "run") as plain, \
                mock.patch.object(viewer_curses, "refusal", return_value=kw.pop("refusal", None)), mock.patch.dict(os.environ, {"TERM": "xterm", "KUMITE_NO_SPEECH": "1"}):
            os.environ.pop("NO_COLOR", None)
            code = cli.main(["view", path, "--repo", self.top] + list(args))
        return code, err.getvalue(), full.call_args, plain.called

    def made(self, *args, **kw):
        repo, got, path = super().made(*args, **kw)
        self.top = repo.top
        return repo, got, path

    def test_the_full_screen_needs_two_terminals_and_no_plain(self):
        code, err, call, plain = self.view()
        self.assertEqual((code, err, call[0][2:], plain), (0, "", (curses, False, 20, True), False))
        self.assertIsInstance(call[0][1], viewer_plain.Silent)
        self.assertEqual(self.view("--auto", "--auto-seconds", "600", "--no-color")[2][0][3:], (True, 600, False))
        for args, tty in ((("--plain",), (True, True)), ((), (False, True)), ((), (True, False))):
            self.assertEqual(self.view(*args, tty=tty), (0, "", None, True))
            why = "" if tty[0] else "walkthrough: --auto has no effect: it needs a terminal for the keys, and on Windows the full screen\n"
            self.assertEqual(self.view("--auto", *args, tty=tty)[1], why)

    def test_auto_on_windows_works_in_the_full_screen_only_and_the_sentence_says_so(self):
        with mock.patch.object(viewer_plain, "os", mock.Mock(wraps=os)) as system:
            system.name = "nt"
            code, err, call, plain = self.view("--auto", "--plain")
            self.assertEqual((code, err, call, plain), (0, "walkthrough: --auto has no effect: it needs a terminal for the keys, "
                                                        "and on Windows the full screen\n", None, True))
            code, err, call, plain = self.view("--auto")
        self.assertEqual((code, err, call[0][3], plain), (0, "", True, False))

    def test_failed_curses_import_selects_plain(self):
        with mock.patch.dict(sys.modules, {"curses": None}):
            self.assertEqual(self.view(), (0, "walkthrough: curses not available; using --plain\n", None, True))

    def test_a_terminal_that_cannot_do_it_selects_plain(self):
        self.assertEqual(self.view(refusal="why"), (0, "walkthrough: why; using --plain\n", None, True))
        code = "import sys, curses; sys.path.insert(0, sys.argv[1]); from kumite_walkthrough import viewer_curses as v; sys.stderr.write(str(v.refusal(curses)))"
        for name, want in ((None, "is not known"), ("no-such-type", "is not known"), ("dumb", "cannot show a full screen"), ("xterm", "None")):
            env = dict({k: v for k, v in os.environ.items() if k != "TERM"}, **({"TERM": name} if name else {}))
            done = subprocess.run([sys.executable, "-c", code, str(ROOT)], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
            self.assertIn(want, done.stderr.decode())

    def test_auto_seconds_is_1_to_600(self):
        for bad in ("0", "601", "-1", "x", "1.5", "\u0662", "9" * 5000):
            code, _, err = tool("view", "--auto-seconds=" + bad)
            self.assertEqual(code, 2)
            self.assertEqual(err, "walkthrough: argument --auto-seconds: must be a whole number from 1 to 600; see walkthrough view --help\n")


@unittest.skipIf(pty is None, "this system has no pty module, so no real terminal run")
class TerminalTests(Base):
    # The real command with a speaker whose child leads a session of its own, as the one of speech.py does.
    CHILD = """import os, signal, subprocess, sys
sys.path.insert(0, sys.argv.pop(1))
from kumite_walkthrough import cli, speech, viewer_plain
speech.muted = lambda no_speak: True  # so the stand-in below is used also on macOS
note = sys.argv.pop(1)
class Voice:
    child = None
    def __init__(self):
        self.child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"], start_new_session=True)
        open(note, "w").write(str(self.child.pid))
    def speak(self, text): pass
    def done(self): return False
    def stop(self):
        if self.first: self.first = False
        elif self.child: self.child.kill(); self.child.wait(); self.child = None
    first = True
viewer_plain.Silent = Voice
if "--broken" in sys.argv:
    sys.argv.remove("--broken")
    from kumite_walkthrough import viewer_curses
    viewer_curses.Viewer.draw = lambda self: 1 / 0
kill = os.kill
def last(pid, number):
    # macOS writes a crash report, with a window, for each program that SIGQUIT ends, whatever its core limit is.
    # So there the viewer's own last step, with the default action back in place, ends it by a signal without one.
    if sys.platform == "darwin" and (pid, number) == (os.getpid(), signal.SIGQUIT) and signal.getsignal(number) == signal.SIG_DFL:
        number = signal.SIGKILL
    kill(pid, number)
os.kill = last
sys.exit(cli.main(sys.argv[1:]))
"""
    QUIT = -(signal.SIGKILL if sys.platform == "darwin" else getattr(signal, "SIGQUIT", 3))  # how CHILD ends after Ctrl-\\

    # The leader of the terminal's session: when that one ends the terminal is taken away, so the tool is its child.
    LEADER = """import fcntl, json, resource, signal, subprocess, sys, termios
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
signal.signal(signal.SIGQUIT, lambda number, frame: None)
fcntl.ioctl(1, termios.TIOCSCTTY, 0)
signal.signal(signal.SIGINT, lambda number, frame: None)
before = termios.tcgetattr(1)
tool = subprocess.Popen([sys.executable] + sys.argv[2:])
print("PID %d." % tool.pid, flush=True)
code = tool.wait()
with open(sys.argv[1], "w") as out:
    json.dump([code, before[:4], termios.tcgetattr(1)[:4]], out)
"""

    def real(self, args, act, raw=None, wait=b"Stop 1 of 2"):
        """Run it on a terminal of its own, do act(pid, master) once `wait` was shown: (exit code, all it showed)."""
        folder = tempfile.mkdtemp(dir=self.repo.dir)
        note, end_note = os.path.join(folder, "pid"), os.path.join(folder, "end")
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 100, 0, 0))
        before = termios.tcgetattr(master)[3]
        leader = subprocess.Popen([sys.executable, "-c", self.LEADER, end_note, "-c", self.CHILD, str(ROOT), note] + args, stdin=slave if raw is None else subprocess.PIPE,
                                  stdout=slave, stderr=slave, start_new_session=True, env=dict(os.environ, TERM="xterm-256color"))
        os.close(slave)
        shown, end, acted, changed = b"", time.monotonic() + 60, False, False
        try:
            if raw is not None:
                leader.stdin.write(raw)
                leader.stdin.close()
            while time.monotonic() < end:
                if waiting.select([master], [], [], 0.2)[0]:
                    try:
                        part = os.read(master, 65536)
                    except OSError as err:  # so Linux says that the other end is closed
                        self.assertEqual(err.errno, errno.EIO)
                        part = b""
                    if not part:
                        break
                    shown += part
                if not acted and wait in shown:
                    acted, changed = True, termios.tcgetattr(master)[3] != before
                    act(int(re.search(rb"PID (\d+)\.", shown).group(1)), master)
            else:
                self.fail("no end after 60 seconds: %r" % shown)
        finally:
            os.close(master)  # a program that still runs then gets SIGHUP
            leader.kill()
            leader.wait()
        code, before, after = json.loads(Path(end_note).read_text())
        # PENDIN is no mode: the kernel of macOS sets it itself when canonical input comes back
        before[3], after[3] = (modes[3] & ~getattr(termios, "PENDIN", 0) for modes in (before, after))
        self.assertEqual(before, after, "the modes of the terminal are not back")
        self.assertTrue(changed or b"internal error" in shown, shown)
        self.assertEqual((shown.count(b"\x1b[?1049h"), shown.count(b"\x1b[?1049l")), (1, 1), shown)  # smcup, rmcup
        with self.assertRaises(ProcessLookupError):
            os.kill(int(Path(note).read_text()), 0)
        return code, shown

    def setUp(self):
        self.repo, self.got, self.path = self.made()
        self.args = ["view", self.path, "--repo", self.repo.top]

    def test_every_way_out_restores_the_terminal_and_leaves_no_child(self):
        def types(keys):
            return lambda pid, master: os.write(master, keys)

        def sends(number):
            return lambda pid, master: os.kill(pid, number)
        for name, act, want in (("q", types(b"q"), 0), ("Ctrl-C", types(b"\x03"), 0), ("Ctrl-\\", types(b"\x1c"), self.QUIT), ("SIGTERM", sends(signal.SIGTERM), 2),
                                ("SIGHUP", sends(signal.SIGHUP), 2)):
            with self.subTest(name):
                code, shown = self.real(self.args, act)
                self.assertEqual(code, want, shown)
                self.assertNotIn(b"Traceback", shown)
        code, shown = self.real(self.args + ["--broken"], lambda pid, master: None, wait=b"\x1b[?1049h")
        self.assertEqual(code, 2)
        self.assertGreater(shown.index(b"internal error: ZeroDivisionError"), shown.index(b"\x1b[?1049l"))

    def test_the_exit_code_is_that_of_the_check(self):
        self.args[1] = self.saved(self.repo, tour_of(self.got, ("b.py#1",)))
        self.assertEqual(self.real(self.args, lambda pid, master: os.write(master, b"q"), wait=b"Not covered (1)")[0], 1)

    def test_a_tour_from_a_pipe_takes_its_keys_from_the_terminal(self):
        raw = Path(self.path).read_bytes()
        code, shown = self.real(["view", "-", "--repo", self.repo.top], lambda pid, master: os.write(master, b"nq"), raw=raw)
        self.assertEqual(code, 0, shown)


if __name__ == "__main__":
    unittest.main()
