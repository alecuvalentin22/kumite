import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import io
import os
import re
import signal
import subprocess
import sys
import unittest
import webbrowser
from pathlib import Path
from unittest import mock

try:
    import pty
    import termios
except ImportError:  # Windows
    pty = None

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from kumite_walkthrough import Problem, player, sources, viewer_plain  # noqa: E402
from test_walkthrough_gaps import change, check, tour_of  # noqa: E402

LONG = "Ab1" * 14  # masked everywhere as a long token
SECRET = "hun" + "ter2"
CONTROL = re.compile("[\x00-\x09\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]")


def show(result, *typed, **kw):
    """What the viewer printed: the opening, then one text for each line that was typed."""
    out, marks = io.StringIO(), []

    class Keys:
        lines = iter(typed + ("",))

        def readline(self):
            marks.append(out.tell())
            return next(self.lines)  # StopIteration when it reads on after the end
    viewer_plain.run(result, Keys(), out, **kw)
    text = out.getvalue()
    return [text[a:b] for a, b in zip([0] + marks, marks + [len(text)])][:-1]


def finding(n, **more):
    return dict({"id": "F%d" % n, "level": "nit", "state": "open", "text": "finding text %d" % n}, **more)


class PlainTests(unittest.TestCase):
    def full(self):
        """A valid tour of five hunks in three stops that uses every field."""
        repo, got = change(self, {"a.py": "".join("%d\n" % n for n in range(30)), "b.py": "old\n", "gone.py": "bye\n"},
                           {"a.py": "".join("%s\n" % ("new%d" % n if n in (2, 27) else n) for n in range(30)),
                            "b.py": "fresh\n", "gone.py": None, "x.bin": b"\0\1"})
        tour = tour_of(got, title="The title", summary="Sum one\nREADY", parts=[{"id": "P1", "name": "Alpha"}, {"id": "P2", "name": "Beta"}],
                       ties=[{"from": "P1", "to": "P2", "note": "calls"}], after_merge_source="docs/brief.md",
                       after_merge=[{"run": r, "stop": s} for r, s in (("migrate", "S3"), ("verify", "S1"), ("rollout", "S3"))],
                       findings=[finding(1, path="a.py", line=3, side="old", report="r/one.md"), finding(2, state="closed"), finding(3)])
        one = tour["stops"][0]
        tour["stops"] = [
            dict(one, hunks=["a.py#1", "a.py#2"], heading="First", finding_ids=["F1", "F1"], risk="medium", risk_reason="why",
                 story="Story one\nStop 9 of 9", part_ids=["P2"], check_by_hand=["look here"],
                 focus=[{"path": "a.py", "side": "new", "first": 3, "last": 3}], goal="Who wins?", example={"given": "in", "yields": "out", "before": "was", "now": "is"},
                 see_also=[{"title": "Doc %d" % n, "href": "https://e.test/%d" % n} for n in range(1, 11)]),
            dict(one, id="S2", hunks=["b.py#1", "gone.py#1"], heading="Second", finding_ids=["F2"]),
            dict(one, id="S3", hunks=["x.bin#0"], heading="Third", finding_ids=["F3"])]
        return repo, got, tour

    def test_a_walk_shows_every_hunk_finding_link_and_command_once(self):
        repo, got, tour = self.full()
        result = check(repo, tour)
        self.assertEqual(result.errors, ())
        pages = show(result, "\n", "n\n", "\n")
        self.assertEqual(len(pages), 4)
        self.assertEqual(pages[3], "last stop\n")
        rows = "".join(pages).split("\n")
        once = list(got.ids) + ["+new2", "+new27", "-old", "+fresh", "-bye", "  finding text 1", "  finding text 2", "  finding text 3",
                                "F1 open nit, a.py line 3 (old side), report r/one.md", "F2 closed nit", "1 of 3: migrate", "2 of 3: verify",
                                "3 of 3: rollout", "- look here", "  in", "  out", "  was", "  is", "Risk: medium, why", "After this stop you can answer: Who wins?", "Parts: Beta",
                                "Look at a.py, line 3, new side", "Tour: The title", "READY", "  READY", "  Stop 9 of 9",
                                "no lines to show: binary (git treats this file as binary)"]
        once += ["%d. Doc %d: https://e.test/%d" % (n, n, n) for n in range(1, 11)]
        self.assertEqual({x: rows.count(x) for x in once}, dict.fromkeys(once, 1))
        self.assertNotIn("Not covered", rows)
        first = pages[0].split("\n")
        order = ["Tour: The title", "Summary", "Diagram", "Stop 1 of 3, S1: First", "Risk: medium, why", "After this stop you can answer: Who wins?", "Story", "Example", "Result", "Before", "Now",
                 "The code", "Look at a.py, line 3, new side", "a.py#1", "Links", "Findings", "Check by hand", "After merge (shown only, nothing is run)", viewer_plain.HELP]
        self.assertEqual([x for x in first if x in order], order)
        self.assertIn("Alpha -> Beta: calls", first)
        self.assertIn("Stop 3 of 3, S3: Third", pages[2])

    def test_line_commands_walk_the_tour(self):
        repo, _, tour = self.full()
        result = check(repo, tour)
        head = {n: "Stop %d of 3, S%d: " % (n, n) for n in (1, 2, 3)}
        typed = [("p", "first stop"), ("3", head[3]), ("a", "\nCheck before approving\n"), ("n", head[3]), ("n", "last stop"),
                 ("a", "copied from docs/brief.md"), ("a", head[3]),
                 ("g 2", head[2]), ("2", head[2]), ("p", head[1]), ("a", "copied from docs/brief.md"), ("a", head[1]), ("2", head[2]),
                 ("9", "no stop 9"), ("u", "nothing uncovered"), ("o 1", "unknown command"), ("\u00b2", "unknown command"),
                 ("t", "no timer in this viewer"), ("s", "no voice in this viewer"), (" r ", "no voice in this viewer"), ("n", head[3])]
        pages = show(result, *(t + "\n" for t, _ in typed))[1:]
        self.assertEqual(len(pages), len(typed))
        self.assertEqual(show(result, "x")[1], "unknown command\n" + viewer_plain.HELP + "\n")
        for (line, want), page in zip(typed, pages):
            self.assertIn(want, page, line)
            for other in head.values():
                self.assertEqual(other in page, other == want, line)

    def test_q_and_the_end_of_input_end_it(self):
        repo, _, tour = self.full()
        result = check(repo, tour)
        self.assertEqual(len(show(result, "q\n", "n\n")), 1)
        self.assertEqual(len(show(result, "q")), 1)
        self.assertEqual(len(show(result)), 1)
        self.assertEqual(len(show(result, "n")), 2)  # a last line with no line end still counts

    def test_keys_that_cannot_be_read_are_a_problem_not_the_end(self):
        repo, _, tour = self.full()
        result, closed = check(repo, tour), io.StringIO()
        closed.close()
        for keys in (io.TextIOWrapper(io.BytesIO(b"\xff\n"), encoding="utf-8"), closed, mock.Mock(readline=mock.Mock(side_effect=OSError("gone")))):
            with self.assertRaisesRegex(Problem, "^cannot read the keys: "):
                viewer_plain.run(result, keys, io.StringIO())

    def test_not_covered_is_printed_first_with_its_diff(self):
        repo, _, tour = self.full()
        tour["stops"][1]["hunks"] = ["gone.py#1", "no.py#1"]
        tour["stops"][2]["hunks"] += ["a.py#1"]
        result = check(repo, tour)
        opening, one, two, three, again = show(result, "\n", "\n", "\n", "u\n")
        self.assertIn("NOT READY: check failed (3 errors)\n", opening)
        for page in (opening, again):
            spots = [page.index(t) for t in ("\nProblems\n", "\nE-HUNK-UNKNOWN ", "\nNot covered\n", "\nb.py#1\n", "\n-old\n+fresh\n")]
            self.assertEqual(spots, sorted(spots))
            self.assertNotIn("Stop 1 of 3", page)
        self.assertIn("Stop 1 of 3, S1: First", one)
        self.assertIn("+new2\n", one)
        self.assertNotIn("no.py", two)
        self.assertIn("\na.py#1\nalso claimed by S1\n", three)
        self.assertNotIn("+new2\n", three)
        tour["stops"][1]["hunks"] = ["no.py#1"]
        self.assertIn("No hunk of this stop is in the diff", show(check(repo, tour), "2")[1])

    def test_problems_alone_open_the_screen_and_a_notice_alone_does_not(self):
        repo, got = change(self, {"a.py": "one\n", "b.py": "1\n"},
                           {"a.py": "two\n", "mark": lambda r: r.git("update-index", "--assume-unchanged", "b.py")})
        note, tour = "not compared: b.py (marked assume-unchanged or skip-worktree)\n", tour_of(got)
        opening, again = show(check(repo, tour), "u")
        self.assertIn("\nREADY\n" + note, opening)
        self.assertIn("Stop 1 of 1", opening)
        self.assertEqual(again, "nothing uncovered\n" + note)
        tour["stops"][0]["focus"] = [{"path": "b.py", "side": "new", "first": 1, "last": 1}]
        opening = show(check(repo, tour))[0]
        self.assertIn("\nProblems\nE-FOCUS ", opening)
        self.assertEqual(opening.count(note), 1)
        self.assertNotIn("Stop 1 of 1", opening)

    def test_nothing_is_shown_after_an_early_error(self):
        repo, _, tour = self.full()
        for bad in (dict(title=""), dict(diff_sha256="0" * 64), dict(masked_paths=["no.py"])):
            out = io.StringIO()
            with self.assertRaises(ValueError):
                viewer_plain.run(check(repo, dict(tour, **bad)), io.StringIO("n\n"), out)
            self.assertEqual(out.getvalue(), "")

    def test_hostile_text_sends_no_control_character(self):
        bad = "\x1b]0;x\x07\x9b2J\u202e\u2028\x7f"
        repo, _, tour = self.full()
        repo.write("b.py", "x" + bad + "\r\x1b[2J\n")
        repo.write("E\x1b[2J\u202e.py", "e" + bad + "\n")
        got = sources.read(repo.top, "worktree", tour["base"], None)
        tour["diff_sha256"] = got.sha256
        # a one-line field may not hold a control character, but a bidi one passes the check
        line, text = "x\u202e\u2028", "x" + bad + "\r\nREADY\t"
        tour.update(title=line, summary=text, after_merge_source=text)
        tour["parts"][0]["name"] = tour["ties"][0]["note"] = line
        for f in tour["findings"]:
            f.update(text=text, report=text)
        for c in tour["after_merge"]:
            c["run"] = line
        one = tour["stops"][0]
        one.update(heading=line, story=text, risk_reason=text, check_by_hand=[text], example={"given": text, "yields": text})
        one["see_also"][0]["title"] = line
        tour["stops"][2]["hunks"] += [i for i in got.ids if i.startswith("E")]
        for extra, typed in (([], ("n", "n", "a", bad, "g " + bad)), ([text], ("n", "n", "n", "a", "u", bad))):
            one["hunks"] = ["a.py#1", "a.py#2"] + extra
            result = check(repo, tour)
            self.assertEqual([e.code for e in result.errors], ["E-HUNK-UNKNOWN"] * len(extra))
            text_out = "".join(show(result, *(t + "\n" for t in typed)))
            self.assertIsNone(CONTROL.search(text_out))
            self.assertIn("+x?]0;x??2J", text_out)
            self.assertEqual("\nREADY\n" in text_out, not extra)
        self.assertEqual(text_out.count("\nREADY"), 0)

    def test_the_last_step_cleans_what_a_screen_missed(self):
        out = io.StringIO()
        viewer_plain._write(out, ["a\x1b[2J\nREADY"])
        self.assertEqual(out.getvalue(), "a?[2J\\nREADY\n")

    def test_no_escape_code_on_a_terminal_that_takes_colours(self):
        class Terminal(io.StringIO):
            def isatty(self):
                return True
        repo, _, tour = self.full()
        out = Terminal()
        with mock.patch.dict(os.environ, {"TERM": "xterm-256color"}):
            viewer_plain.run(check(repo, tour), io.StringIO("n\na\n"), out)
        self.assertNotIn("\x1b", out.getvalue())

    def test_a_stream_that_cannot_write_a_character_gets_its_number(self):
        repo, _, tour = self.full()
        tour["stops"][0]["story"] = "caf\u00e9 \U0001f600"
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="ascii", newline="\n")
        viewer_plain.run(check(repo, tour), io.StringIO(), out)
        self.assertIn(b"  caf\\xe9 \\U0001f600\n", raw.getvalue())
        self.assertIn(b"| Alpha |", raw.getvalue())

    def test_secret_literal_is_absent_and_counted_once(self):
        repo, got = change(self, {"a.py": "one\n", "conf.py": "1\n", "plain.txt": "1\n"},
                           {"a.py": "password = " + SECRET + "\n", ".env": "A=" + SECRET + "\n", "conf.py": SECRET + "\n", "plain.txt": "2\n"})
        tour = tour_of(got, masked_paths=["conf.py"], title="T " + LONG, summary=LONG, findings=[finding(1, text=LONG)],
                       parts=[{"id": "P1", "name": LONG[:36]}], after_merge=[{"run": "TOKEN=" + SECRET + " go", "stop": "S1"}],
                       after_merge_source="brief.md")
        tour["stops"][0].update(heading=LONG, story=LONG, risk="high", risk_reason=LONG, check_by_hand=[LONG], finding_ids=["F1"], part_ids=["P1"],
                                example={"given": LONG, "yields": LONG}, see_also=[{"title": LONG, "href": "https://e.test/" + LONG}])
        result = check(repo, tour)
        self.assertEqual(result.errors, ())
        pages = show(result, "\n", "\n", "\n", "a\n")
        text = "".join(pages)
        self.assertNotIn(SECRET, text)
        self.assertNotIn(LONG[:20], text)
        self.assertIn("masked: +1 -1 lines (masked_paths)", text)
        self.assertIn("masked: +1 -0 lines (secret file name)", text)
        # title, summary, part, heading, reason, story, given, yields, link title and address, finding, check item, command, diff line
        self.assertIn("\n14 lines hold masked values\n", pages[0])
        self.assertEqual("".join(pages[1:4]).count("hold masked values"), 0)

    def test_it_runs_and_opens_nothing(self):
        repo, _, tour = self.full()
        result, stop = check(repo, tour), AssertionError("something was started")
        with mock.patch.object(subprocess, "Popen", side_effect=stop), mock.patch.object(os, "system", side_effect=stop), \
                mock.patch.object(webbrowser, "open", side_effect=stop):
            self.assertEqual(len(show(result, "n", "n", "a", "s", "r", "o 1", "u")), 8)


class Voice:
    """A speaker that notes what it is asked. over: what done() says."""
    child = None

    def __init__(self, over=False):
        self.said, self.over = [], over

    def speak(self, text):
        self.child = self
        self.said.append(text.split(".")[0])

    def stop(self):
        self.child = None
        self.said.append("stop")

    def done(self):
        return self.over


@unittest.skipUnless(pty, "no pseudo-terminal here")
class TimedTests(unittest.TestCase):
    full = PlainTests.full

    def setUp(self):
        def late(*_):
            raise AssertionError("the viewer waits for ever")
        self.addCleanup(signal.signal, signal.SIGALRM, signal.signal(signal.SIGALRM, late))
        self.addCleanup(signal.setitimer, signal.ITIMER_REAL, 0)

    def walk(self, result, *script, **kw):
        """What the viewer printed on a terminal. script: (text, keys) in turn: the keys are typed, or called, once
        the text is printed after the text before it. whole=False: a terminal that does not wait for whole lines."""
        whole, script = kw.pop("whole", True), list(script)
        master, slave = pty.openpty()
        self.type = lambda keys: os.write(master, keys)
        self.addCleanup(os.close, master)
        if not whole:
            mode = termios.tcgetattr(slave)
            mode[3] &= ~termios.ICANON
            termios.tcsetattr(slave, termios.TCSANOW, mode)

        class Out(io.StringIO):
            seen = 0

            def flush(out):
                while script and script[0][0] in out.getvalue()[out.seen:]:
                    text, typed = script.pop(0)
                    out.seen = out.getvalue().index(text, out.seen) + len(text)
                    typed() if callable(typed) else self.type(typed)
        out = Out()
        signal.setitimer(signal.ITIMER_REAL, 10)
        with open(slave, encoding="utf-8") as keys:
            self.assertTrue(viewer_plain.timed(keys))
            viewer_plain.run(result, keys, out, **kw)
        self.assertEqual(script, [])
        self.help = re.findall("(?m)^%s(.*)$" % re.escape(viewer_plain.HELP), out.getvalue())
        return re.sub("(?m)^(%s), .*$" % re.escape(viewer_plain.HELP), r"\1", out.getvalue())  # as without a terminal

    def result(self, **more):
        repo, _, tour = self.full()
        return check(repo, dict(tour, **more))

    def test_it_goes_on_by_itself_to_the_end_and_then_waits(self):
        result = self.result()
        first, second, third, again = show(result, "n", "n", "2")
        got = self.walk(result, ("end of tour\n", b"2\n"), ("Stop 2 of 3", b"q\n"), auto=True, auto_seconds=0.02)
        self.assertEqual(got, first + second + third + "end of tour\n" + again)

    def test_typed_lines_count_before_the_timer_and_in_order(self):
        result = self.result()
        for whole in (True, False):  # False: one read gives both lines
            with self.subTest(whole=whole):
                got = self.walk(result, ("Stop 1 of 3", b"3\np\nq\n"), auto=True, auto_seconds=0, whole=whole)
                self.assertEqual(got, "".join(show(result, "3", "p")))

    def test_half_a_line_is_kept_while_the_timer_goes_on(self):
        result = self.result()
        for whole in (True, False):
            with self.subTest(whole=whole):
                got = self.walk(result, ("Stop 1 of 3", b"3"), ("Stop 2 of 3", b"1\nq\n"), auto=True, auto_seconds=0.02, whole=whole)
                self.assertEqual(got, "".join(show(result, "n", "31")))  # the line is 31

    def test_t_works_on_a_terminal_only_and_only_when_asked_for(self):
        result, absent = self.result(), viewer_plain.ABSENT
        first, second = show(result, "n")
        named = [", " + viewer_plain.MORE[key] for key in "tsr"]
        self.assertEqual(self.walk(result, ("Stop 1", b"t\ns\nr\nq\n")), first + "".join(absent[k] + "\n" for k in "tsr"))
        got = self.walk(result, ("Stop 1", b"t\n"), ("Stop 2", b"t\ns\nr\nq\n"), speaker=viewer_plain.Silent(), auto_seconds=0.02)
        self.assertEqual(got, first + "auto on\n" + second + "auto off\n" + absent["s"] + "\n" + absent["r"] + "\n")
        self.assertEqual(self.help, [named[0]] * 2)
        self.walk(result, ("Stop 1", b"q\n"), speaker=Voice())
        self.assertEqual(self.help, ["".join(named)])
        for keys in (io.StringIO("t\n"), io.StringIO("t\n")):
            out = io.StringIO()
            with mock.patch.object(viewer_plain.Player, "tick", side_effect=AssertionError("a timer")):
                viewer_plain.run(result, keys, out, speaker=Voice(), auto=True, auto_seconds=0)
            self.assertEqual(out.getvalue(), first[:-1] + "".join(named[1:]) + "\n" + absent["t"] + "\n")

    def test_timed_says_no_without_a_terminal_and_on_windows(self):
        closed, terminal = io.StringIO(), mock.Mock(closed=False, isatty=lambda: True)
        closed.close()
        self.assertEqual([viewer_plain.timed(k) for k in (io.StringIO(), closed, terminal)], [False, False, True])
        with mock.patch.object(viewer_plain, "os", mock.Mock(name="os")) as system:
            system.name = "nt"
            self.assertFalse(viewer_plain.timed(terminal))
        with self.assertRaisesRegex(Problem, "^cannot read the keys: "):
            viewer_plain.run(self.result(), closed, io.StringIO(), auto=True)

    def test_the_problems_hold_the_timer(self):
        stops = self.full()[2]["stops"]
        result = self.result(stops=[stops[0], dict(stops[1], hunks=["b.py#1"]), stops[2]])
        self.assertTrue(result.errors)
        real, passes = viewer_plain.Player.tick, []

        def tick(player):
            passes.append(real(player))
            if len(passes) == 3:
                self.type(b"\nq\n")
            return passes[-1]
        with mock.patch.object(viewer_plain.Player, "tick", tick), mock.patch.object(viewer_plain, "STEP", 0.01):
            got = self.walk(result, auto=True, auto_seconds=0)
        self.assertEqual(passes, [False] * 3)
        self.assertEqual(got, "".join(show(result, "n")))

    def test_the_end_of_input_while_it_waits_ends_it(self):
        result = self.result()
        self.assertEqual(self.walk(result, ("Stop 1", b"\x04"), auto=True), show(result)[0])
        self.assertEqual(self.walk(result, ("Stop 1", b"n\x04\x04"), ("Stop 2", b"\x04"), auto=True), "".join(show(result, "n")))

    def test_the_speaker_speaks_replays_and_leads_the_timer(self):
        result, voice, quiet = self.result(), Voice(), Voice()
        pages = self.walk(result, ("Stop 1", b"r\n"), ("Stop 1", b"s\n"), ("speech off", b"q\n"), speaker=voice, speak=True, auto=True, auto_seconds=0)
        self.assertEqual(voice.said[:6], ["stop", "First", "stop", "First", "stop", "stop"])  # not over: the timer waits
        self.assertNotIn("Stop 2 of 3", pages)
        with mock.patch.object(player, "LEAST", 0.02):
            self.walk(result, ("end of tour", b"q\n"), speaker=Voice(over=True), speak=True, auto=True)  # over: no 20 seconds
        out = io.StringIO()
        viewer_plain.run(result, io.StringIO("s\nn\n"), out, speaker=quiet)  # no terminal
        self.assertEqual([x for x in quiet.said if x != "stop"], ["First", "Second"])
        self.assertIn("\nspeech on\n", out.getvalue())

    def test_the_speaker_is_stopped_on_every_way_out(self):
        result = self.result()

        def leave(error, *script, **patch):
            voice = Voice()
            with mock.patch.multiple(viewer_plain, STEP=0.01, **patch):
                if error:
                    with self.assertRaises(error) as got:
                        self.walk(result, *script, speaker=voice, speak=True)
                else:
                    self.walk(result, *script, speaker=voice, speak=True)
            self.assertEqual((voice.said[-1], voice.child), ("stop", None))
            return str(got.exception) if error else ""

        def fail(*_):
            raise BrokenPipeError("gone")
        leave(None, ("Stop 1", b"q\n"))
        leave(None, ("Stop 1", b"\x04"))
        self.assertEqual(leave(BrokenPipeError, ("Stop 1", b"n\n"), ("Stop 2", fail)), "gone")  # not a fault of the keys
        leave(KeyboardInterrupt, ("Stop 1", lambda: signal.raise_signal(signal.SIGINT)))
        self.assertIn("cannot read the keys: ", leave(Problem, select=mock.Mock(select=mock.Mock(side_effect=OSError("gone")))))
        leave(ZeroDivisionError, Pages=mock.Mock(side_effect=ZeroDivisionError))


if __name__ == "__main__":
    unittest.main()
