import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import player  # noqa: E402


class Speaker:  # a fake: the test ends the speech by hand
    def __init__(self):
        self.said, self.running = [], False

    def speak(self, text):
        self.said.append(text)
        self.running = True

    def stop(self):
        self.running = False

    def done(self):
        return not self.running


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def make(n=3, links=0, **kw):
    stops = [{"heading": "head %d" % k, "story": "story %d" % k,
              "see_also": [{"title": "t", "href": "https://e.test/%d" % j} for j in range(1, links + 1)]}
             for k in range(1, n + 1)]
    spk, clock, opened = Speaker(), Clock(), []
    kw.setdefault("limits", lambda screen, i: (5, 4))
    return player.Player({"stops": stops}, spk, clock, opener=opened.append, **kw), spk, clock, opened


def feed(p, *keys):
    for k in keys:
        p.key(k)


class PlayerTests(unittest.TestCase):
    def test_silent_by_default_and_no_speak_wins(self):
        p, spk, _, _ = make()
        feed(p, "n", "p", "r")
        q, spk2, _, _ = make(speak=True, no_speak=True)
        feed(q, "s")
        self.assertEqual((spk.said, q.speech, q.status, spk2.said), ([], False, "speech is off (--no-speak)", []))

    def test_each_key_gives_the_listed_state(self):
        p, spk, _, opened = make(n=4, links=2, speak=True)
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
        feed(p, "o", "2", "ENTER", "q")
        self.assertEqual((opened, p.finished, spk.running), (["https://e.test/2"], True, False))

    def test_starts_on_gaps_when_the_check_had_errors(self):
        p, spk, clock, _ = make(speak=True, gaps=True, auto=True)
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

    def test_link_ten_opens_and_eleven_does_not(self):
        p, _, _, opened = make(links=10)
        feed(p, "o", "1", "0", "ENTER", "o", "1", "1", "ENTER")
        self.assertEqual((opened, p.status), (["https://e.test/10"], "no link 11"))
        feed(p, "o", "1", "ESC")
        self.assertEqual(len(opened), 1)

    def test_spoken_text_is_masked(self):
        p, spk, _, _ = make(speak=True)
        p.tour["stops"][0]["story"] = "use " + "Ab1" * 14 + " now"
        feed(p, "r")
        self.assertEqual(spk.said[-1], "head 1. use *** now")

    def test_auto_advances_by_timer_and_by_speech_end(self):
        p, _, clock, _ = make(auto=True)
        clock.now = 19
        self.assertFalse(p.tick())
        clock.now = 20
        self.assertTrue(p.tick())
        self.assertEqual(p.i, 1)
        feed(p, " ", " ")  # pause and resume start the wait again
        clock.now = 39
        self.assertFalse(p.tick())
        p, spk, clock, _ = make(speak=True, auto=True)
        clock.now = 1000
        self.assertFalse(p.tick())
        spk.running = False
        self.assertEqual((p.tick(), p.i, spk.said[-1]), (True, 1, "head 2. story 2"))
        p, spk, clock, _ = make(speak=True, auto=True, auto_seconds=5)
        spk.speak = lambda text: None  # no speech command: done at once, so the timer decides
        feed(p, "r")
        self.assertFalse(p.tick())
        clock.now = 5
        self.assertTrue(p.tick())

    def test_end_of_tour_turns_auto_off(self):
        p, _, clock, _ = make(n=2, auto=True)
        for now in (20, 40):
            clock.now = now
            p.tick()
        self.assertEqual((p.i, p.auto, p.status, p.tick()), (1, False, "end of tour", False))

    def test_plain_lines(self):
        p, _, _, opened = make(links=1)
        self.assertEqual([(p.line(t), p.i)[1] for t in ("", "n", "p", "3", "g 1")], [1, 2, 1, 2, 0])
        p.line("o 1")
        p.line("what")
        self.assertEqual((opened, p.status), (["https://e.test/1"], "unknown command"))
        p.line("q")
        self.assertTrue(p.finished)


if __name__ == "__main__":
    unittest.main()
