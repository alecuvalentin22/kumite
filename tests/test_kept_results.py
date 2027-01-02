"""What one `lead_handover.py check` keeps for the next marker that it judges: the stop lines and the parsed log."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_lead_handover as single_tests  # noqa: E402

lead_handover = single_tests.lead_handover


class KeptResults(unittest.TestCase):
    """What one call keeps for its next question is never the answer for another marker."""

    def setUp(self):
        self.focus = Path(tempfile.mkdtemp(prefix="kept-results-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.focus), True)
        self.text, self.stops, self.entries = "# Log: f\n\n## 1 - 2026-12-22 10:00\n\n- Done: x\n", "", 1

    def add(self, *lines):
        self.entries += 1
        self.text += "\n## %d - 2026-12-22 10:05\n\n%s\n" % (self.entries, "\n".join(lines))

    def marker(self, agent):
        """A marker with its correction entry: the first is of entry 2, the next of entry 4, then 6."""
        self.add("- Intent: lead | run: write HANDED-BACK | at: focus@0123abc | files: HANDED-BACK | stop: marker written")
        number, digest = self.entries, hashlib.sha256(self.text.encode("utf-8")).hexdigest()
        lines = ["Kit: 0.1.14", "Time: 2026-12-22 10:11", "Log: entry %d, %d lines, sha256 %s" % (number, self.text.count("\n"), digest),
                 "agents:", "- agent " + agent, "processes: none", "Result: handed back | new files: as listed (intent %d)" % number]
        (self.focus / ("HANDED-BACK.%d" % number)).write_text("\n".join(lines) + "\n", encoding="utf-8")
        self.add("- Correction: written after hand-back %d, writer not known" % number)

    def done(self):
        for name, text in (("next.md", "# Next\n"), ("log.md", self.text), ("inbox.md", self.stops)):
            (self.focus / name).write_text(text, encoding="utf-8")

    def test_the_stop_lines_of_each_marker(self):
        for _ in range(3):
            self.marker("a1: no file")
        for number, state in ((2, "a1 interrupted"), (4, "a1 finished before the stop"), (2, "a1 unknown before, ended after"), (6, "a1 running")):
            self.stops += "old lead stopped %d: 2026-12-22 10:20 L1 stopped; %s\n" % (number, state)
        self.done()
        view = lead_handover.View(mock.Mock(focus=str(self.focus), marker="HANDED-BACK.6", tasks={}, saved=None))
        markers = {m.number: m for m in (view.marker, *view.others)}
        one, two, three, four = "interrupted", "finished before the stop", "unknown before, ended after", "running"
        want = {(2, False): [one, three], (4, False): [two], (6, False): [four],
                (2, True): [one, three], (4, True): [one, two, three], (6, True): [one, two, three, four]}
        for asked in list(want) + list(reversed(list(want))):       # each is asked twice, after another one
            with self.subTest(asked):
                self.assertEqual([dict(line.agents)["a1"] for line in view.stops(markers[asked[0]], asked[1])], want[asked])

    def test_the_lines_before_and_after_each_count(self):
        intent = "- Intent: lead | run: x\n"
        # For each count from 0 on, by hand: the last entry marked, then the lines of others when no entry after the count is the lead's own, when
        # each is, and when only those of `some` are.
        logs = {"numbered": ("1. x\n\n" + intent + "2. x\r3. x\n \n## 7 - x\n4. x\n", (2, 4), [
                    (None, [1, 3, 4, 6, 7], [], [1, 3, 4, 6]),
                    (1, [3, 4, 6, 7], [3], [3, 4, 6]),
                    (1, [3, 4, 6, 7], [3], [3, 4, 6]),
                    (1, [4, 6, 7], [], [4, 6]),         # line 4 is of entry 2 and of entry 3
                    (3, [6, 7], [6], [6]),
                    (3, [6, 7], [6], [6]),
                    (3, [7], [], []),
                    (4, [], [], []),
                    (4, [], [], [])]),
                # up to the first Intent of a `##` entry the log reads as a numbered one
                "hashed": ("1. x\n## 7 - x\n2. x\n" + intent + "\n## 8 - x\n3. x\n", (8,), [
                    (None, [1, 2, 3, 4, 6, 7], [1], [1, 2, 3, 4]),
                    (1, [2, 3, 4, 6, 7], [], [2, 3, 4]),
                    (1, [3, 4, 6, 7], [3, 4], [3, 4]),
                    (2, [4, 6, 7], [4], [4]),
                    (7, [6, 7], [], []),
                    (7, [6, 7], [], []),
                    (8, [7], [7], [7]),
                    (8, [], [], []),
                    (8, [], [], [])])}
        for name, (text, some, want) in logs.items():
            log = lead_handover.Log(text)
            for count in [*range(len(want)), *reversed(range(len(want)))]:
                last, none, each, mixed = want[count]
                with self.subTest(name, count=count):
                    self.assertEqual(log.last_marked(count), last)
                    self.assertEqual(log.foreign(count, lambda e: False), none)
                    self.assertEqual(log.foreign(count, lambda e: True), each)
                    self.assertEqual(log.foreign(count, lambda e: e.number in some), mixed)


if __name__ == "__main__":
    unittest.main()
