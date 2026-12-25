import io
import os
import re
import subprocess
import sys
import unittest
import webbrowser
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
from kumite_walkthrough import Problem, sources, viewer_plain  # noqa: E402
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
                 focus=[{"path": "a.py", "side": "new", "first": 3, "last": 3}], example={"given": "in", "yields": "out"},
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
                                "3 of 3: rollout", "- look here", "  in", "  out", "Risk: medium, why", "Parts: Beta",
                                "Look at a.py, lines 3-3, new side", "Tour: The title", "READY", "  READY", "  Stop 9 of 9",
                                "no lines to show: binary (git treats this file as binary)"]
        once += ["%d. Doc %d: https://e.test/%d" % (n, n, n) for n in range(1, 11)]
        self.assertEqual({x: rows.count(x) for x in once}, dict.fromkeys(once, 1))
        self.assertNotIn("Not covered", rows)
        first = pages[0].split("\n")
        order = ["Tour: The title", "Summary", "Diagram", "Stop 1 of 3, S1: First", "Risk: medium, why", "a.py#1", "Story", "Example: given",
                 "Links", "Findings", "Check by hand", "After merge (shown only, nothing is run)", viewer_plain.HELP]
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


if __name__ == "__main__":
    unittest.main()
