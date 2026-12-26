import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import player, speech  # noqa: E402


class Speaker:  # a fake: the test ends the speech by hand
    def __init__(self):
        self.said, self.running, self.child = [], False, None

    def speak(self, text):
        self.said.append(text)
        self.running, self.child = True, object()

    def stop(self):
        self.running, self.child = False, None

    def done(self):
        return not self.running


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def make(n=3, **kw):
    stops = [{"heading": "head %d" % k, "story": "story %d" % k,
              "see_also": [{"title": "t", "href": "https://e.test/1"}]} for k in range(1, n + 1)]
    spk, clock = Speaker(), Clock()
    kw.setdefault("limits", lambda screen, i: (5, 4))
    return player.Player({"stops": stops}, spk, clock, **kw), spk, clock


def feed(p, *keys):
    for k in keys:
        p.key(k)


class PlayerTests(unittest.TestCase):
    def test_silent_by_default_and_no_speak_wins(self):
        p, spk, _ = make()
        feed(p, "n", "p", "r")
        q, spk2, _ = make(speak=True, no_speak=True)
        feed(q, "s")
        self.assertEqual((spk.said, q.speech, q.status, spk2.said), ([], False, "speech is off (--no-speak)", []))

    def test_each_key_gives_the_listed_state(self):
        p, spk, _ = make(n=4, speak=True)
        self.assertEqual((p.i, p.screen, p.auto, p.speech, spk.said), (0, "stop", False, True, ["head 1. story 1"]))
        feed(p, "j", "J", "n")
        self.assertEqual((p.i, p.diff_top, p.text_top, spk.said[-1]), (1, 0, 0, "head 2. story 2"))
        feed(p, "RIGHT", "LEFT", "p", "p")
        self.assertEqual((p.i, p.status), (0, "first stop"))
        feed(p, *"JJJJjjjjjj")
        self.assertEqual((p.diff_top, p.text_top), (4, 3))
        feed(p, "k", "K")
        self.assertEqual((p.diff_top, p.text_top), (3, 2))
        feed(p, "g", "3", "ENTER", "n", "n")
        self.assertEqual((p.i, p.status, p.entry), (3, "last stop", None))
        feed(p, "g", "9", "9", "ENTER")
        self.assertEqual((p.i, p.status), (3, "no stop 99"))
        feed(p, "g", "1", "ESC", "a")
        self.assertEqual((p.i, p.screen), (3, "approval"))
        feed(p, "a", "u")
        self.assertEqual((p.screen, p.status), ("stop", "nothing uncovered"))
        said = len(spk.said)
        feed(p, "r")
        self.assertEqual(len(spk.said), said + 1)
        feed(p, "s")
        self.assertEqual((p.speech, spk.running, p.status), (False, False, "speech off"))
        feed(p, "s")
        self.assertEqual((p.speech, spk.running), (True, True))
        feed(p, " ")
        self.assertTrue(p.auto)
        feed(p, "t")
        self.assertFalse(p.auto)
        feed(p, "q")
        self.assertEqual((p.finished, spk.running), (True, False))

    def test_starts_on_gaps_when_the_check_had_errors(self):
        p, spk, clock = make(speak=True, gaps=True, auto=True)
        self.assertEqual((p.screen, p.i, spk.said), ("gaps", 0, []))
        clock.now = 500
        self.assertFalse(p.tick())
        feed(p, "n", "n", "u")
        self.assertEqual((p.screen, p.i, spk.running, len(spk.said)), ("gaps", 1, False, 2))
        feed(p, "s")
        self.assertEqual((p.speech, p.status), (False, "speech off"))
        feed(p, "s", "r")
        self.assertEqual((p.speech, p.status, len(spk.said), spk.running), (True, "speech on; nothing is spoken here", 2, False))
        feed(p, "u")
        self.assertEqual((p.screen, p.i, spk.said[-1]), ("stop", 1, "head 2. story 2"))
        clean = make()[0]
        feed(clean, "u")
        self.assertEqual((clean.screen, clean.status), ("stop", "nothing uncovered"))

    def test_a_step_or_a_jump_from_approval_shows_the_stop(self):
        for start, key, want in ((0, "n", 0), (1, "p", 1), (2, "n", 2), (0, "RIGHT", 0)):
            p = make()[0]
            p.i = start
            feed(p, "a", key)
            self.assertEqual((p.screen, p.i, p.status), ("stop", want, ""))
        p = make()[0]
        feed(p, "a", "g", "3", "ENTER")
        self.assertEqual((p.screen, p.i), ("stop", 2))
        p = make(gaps=True)[0]
        feed(p, "a", "n")  # stop 1 was not shown yet
        self.assertEqual((p.screen, p.i), ("stop", 0))

    def test_no_key_and_no_line_opens_a_link(self):
        p = make()[0]
        before = dict(vars(p))
        feed(p, "o", "1", "ENTER")
        self.assertEqual(vars(p), before)
        for text in ("o 1", "o"):
            p.status = ""
            p.line(text)
            self.assertEqual((p.i, p.status), (0, "unknown command"))
        self.assertFalse(hasattr(player, "webbrowser"))
        with self.assertRaises(TypeError):
            player.Player(p.tour, Speaker(), opener=print)

    def test_a_jump_is_ascii_digits_only_and_nothing_after_them(self):
        for bad in ("2 extra", "g 2 extra", "\u00b2", "g \u00b2", "\u0662", "g \uff12", "2\u00b2", "-2", "+2", "2.0", "1_0",
                    "g", "g2", "2 2"):
            p = make()[0]
            p.line(bad)
            self.assertEqual((p.i, p.status), (0, "unknown command"), ascii(bad))
        for good in ("2", "g 2", " 2 \n", "02"):
            p = make()[0]
            p.line(good)
            self.assertEqual((p.i, p.status), (1, ""), good)
        for bad in ("\u00b2", "\u0662", "\uff12", "x", "ESC"):
            p = make()[0]
            feed(p, "g", "2", bad, "ENTER")
            self.assertEqual((p.i, p.entry), (0, None), ascii(bad))
            feed(p, "g", "2", "ENTER")
            self.assertEqual(p.i, 1)

    def test_a_number_out_of_range_changes_only_the_status(self):
        p = make()[0]
        for text, want in (("0", "no stop 0"), ("4", "no stop 4"), ("g 004", "no stop 4"),
                           ("9" * 5000, "no stop 999999999~")):  # int() refuses that many digits
            p.line(text)
            self.assertEqual((p.i, p.status), (0, want))
        feed(p, "g", *"9" * 5000)
        feed(p, "ENTER")
        self.assertEqual((p.i, p.status), (0, "no stop 999999999~"))
        p.line("0" * 5000 + "3")
        self.assertEqual((p.i, p.status), (2, ""))

    def test_spoken_text_is_masked(self):
        p, spk, _ = make(speak=True)
        p.tour["stops"][0]["story"] = "use " + "Ab1" * 14 + " now"
        feed(p, "r")
        self.assertEqual(spk.said[-1], "head 1. use *** now")

    def test_a_heading_does_not_switch_off_the_masking_of_the_story(self):
        line, body = "-" * 5 + "%s PRIVATE" + " KEY" + "-" * 5, "MIIE" + "vQIBADANBgkq"
        for heading in ("-" * 5 + "END", "head"):
            p, spk, _ = make(speak=True)
            p.tour["stops"][0].update(heading=heading, story="\n".join((line % "BEGIN", body, line % "END", "after")))
            feed(p, "r")
            self.assertEqual(spk.said[-1], heading + ". ***\n***\n***\nafter")

    def test_auto_advances_by_timer_and_by_speech_end(self):
        p, _, clock = make(auto=True)
        clock.now = 19
        self.assertFalse(p.tick())
        clock.now = 20
        self.assertTrue(p.tick())
        self.assertEqual(p.i, 1)
        feed(p, " ", " ")  # pause and resume start the wait again
        clock.now = 39
        self.assertFalse(p.tick())
        p, spk, clock = make(speak=True, auto=True)
        clock.now = 1000
        self.assertFalse(p.tick())
        spk.running = False
        self.assertEqual((p.tick(), p.i, spk.said[-1]), (True, 1, "head 2. story 2"))
        p, spk, clock = make(speak=True, auto=True, auto_seconds=5)
        spk.speak = lambda text: None  # child stays None: no speech command: done at once, so the timer decides
        feed(p, "r")
        self.assertFalse(p.tick())
        clock.now = 5
        self.assertTrue(p.tick())

    def test_a_stop_that_was_read_stays_for_five_seconds_or_the_shorter_time_asked_for(self):
        for seconds, least in ((20, 5), (600, 5), (5, 5), (2, 2)):
            with self.subTest(seconds=seconds):
                p, spk, clock = make(speak=True, auto=True, auto_seconds=seconds)
                spk.running = False
                clock.now = least - 0.1
                self.assertEqual((p.tick(), p.i), (False, 0))
                clock.now = least
                self.assertEqual((p.tick(), p.i), (True, 1))
                spk.running = False
                self.assertEqual((p.tick(), p.i), (False, 1))  # each stop has this time of its own
                clock.now = 2 * least
                self.assertEqual((p.tick(), p.i), (True, 2))

    def test_the_time_of_a_stop_starts_when_the_old_speech_was_ended(self):
        p, spk, clock = make(auto=True)

        def slow():
            clock.now += 4
        spk.stop = slow
        feed(p, "n")
        clock.now = 23
        self.assertFalse(p.tick())
        clock.now = 24
        self.assertTrue(p.tick())

    def test_an_old_speech_that_cannot_be_ended_is_not_taken_for_the_new_one(self):
        p, spk, clock = make(speak=True, auto=True)
        spk.stop = lambda: False
        spk.speak = lambda text: None  # as speech.Speaker does then: the old child stays, none is started
        feed(p, "n")
        self.assertEqual((p.i, p.voiced), (1, False))
        clock.now = 20
        self.assertEqual((p.tick(), p.i), (True, 2))

    def test_speech_that_ends_before_the_first_look_is_not_missing_speech(self):
        class Quick(speech.Speaker):  # a real child, already over when speak() returns
            def speak(self, text):
                super().speak(text)
                if self.child:
                    self.child.wait()
        for path, moved in ((sys.executable, True), (None, False)):
            spk = Quick(platform="darwin", which=lambda name: path, notice=lambda text: None)
            self.addCleanup(spk.stop)
            clock = Clock()
            p = player.Player(make()[0].tour, spk, clock, speak=True, auto=True)
            clock.now = 5
            self.assertEqual((p.tick(), p.i), (moved, int(moved)))

    def test_the_timer_and_the_end_of_speech_move_on_from_approval(self):
        p, _, clock = make(auto=True)
        clock.now = 12
        feed(p, "a")  # reading the approval view does not start the wait again
        clock.now = 19
        self.assertFalse(p.tick())
        clock.now = 20
        self.assertEqual((p.tick(), p.i, p.screen), (True, 1, "stop"))  # the next stop is shown, not passed unseen
        p, spk, clock = make(speak=True, auto=True)
        feed(p, "a")
        clock.now = 1000
        self.assertFalse(p.tick())
        spk.running = False
        self.assertEqual((p.tick(), p.i, p.screen, spk.said[-1]), (True, 1, "stop", "head 2. story 2"))

    def test_pause_replay_and_gaps_with_the_timer(self):
        p, _, clock = make(auto=True, gaps=True)
        clock.now = 500
        self.assertFalse(p.tick())
        feed(p, "n")
        clock.now = 510
        feed(p, "r")  # the wait starts again
        clock.now = 529
        self.assertFalse(p.tick())
        feed(p, " ")
        clock.now = 600
        self.assertEqual((p.tick(), p.i, p.status), (False, 0, "auto off"))
        feed(p, " ")
        clock.now = 619
        self.assertFalse(p.tick())
        clock.now = 620
        self.assertEqual((p.tick(), p.i), (True, 1))

    def test_approval_from_gaps_starts_the_wait_and_passes_no_stop(self):
        p, spk, clock = make(auto=True, gaps=True)
        clock.now = 500
        feed(p, "a")
        self.assertFalse(p.tick())
        clock.now = 520
        self.assertEqual((p.tick(), p.i, p.screen), (True, 0, "stop"))  # stop 1 was not shown before
        clock.now = 540
        self.assertEqual((p.tick(), p.i), (True, 1))
        p, spk, clock = make(speak=True, gaps=True)
        feed(p, "a", "a")
        self.assertEqual((p.screen, p.i, spk.said), ("stop", 0, ["head 1. story 1"]))

    def test_approval_starts_at_its_top(self):
        p = make()[0]
        feed(p, *"jjJJa")
        self.assertEqual((p.diff_top, p.text_top), (0, 0))
        feed(p, *"jja")
        self.assertEqual((p.screen, p.diff_top), ("stop", 0))

    def test_end_of_tour_turns_auto_off(self):
        p, _, clock = make(n=2, auto=True)
        for now in (20, 40):
            clock.now = now
            p.tick()
        self.assertEqual((p.i, p.auto, p.status, p.tick()), (1, False, "end of tour", False))

    def test_plain_lines(self):
        p = make()[0]
        self.assertEqual([(p.line(t), p.i)[1] for t in ("", "n", "p", "3", "g 1")], [1, 2, 1, 2, 0])
        p.line("what")
        self.assertEqual(p.status, "unknown command")
        p.line("q")
        self.assertTrue(p.finished)


if __name__ == "__main__":
    unittest.main()
