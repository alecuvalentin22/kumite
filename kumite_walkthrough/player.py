"""The player: the state both viewers share (spec 4.12). It takes its clock and its speaker as
arguments (a speaker has speak(text), stop(), done() and child, None when no speech was started), so tests
drive time by hand. It opens no link: both viewers show a link as text, its title and its full address."""
import re
import time

from kumite_walkthrough import mask

LEAST = 5  # seconds a stop is on the screen at the least, also when its text was read sooner
_NUMBER = re.compile("[0-9]+")  # ASCII only; use fullmatch


class Player:
    """State: i, auto, speech, screen (stop, approval or gaps), diff_top, text_top, status, finished.
    Input is key(name) (a character, or RIGHT, LEFT, ENTER, ESC) or line(text); tick() is called on every
    pass of the viewer's loop; limits(screen, i) gives (diff lines, text lines) for scrolling."""

    KEYS = {"n": ("_step", 1), "RIGHT": ("_step", 1), "p": ("_step", -1), "LEFT": ("_step", -1),
            "j": ("_scroll", 0, 1), "k": ("_scroll", 0, -1), "J": ("_scroll", 1, 1), "K": ("_scroll", 1, -1),
            "a": ("_toggle_approval",), "u": ("_toggle_gaps",), "s": ("_toggle_speech",), "r": ("_replay",),
            "t": ("_toggle_auto",), " ": ("_toggle_auto",), "q": ("_quit",)}

    def __init__(self, tour, speaker, clock=time.monotonic, speak=False, no_speak=False, auto=False,
                 auto_seconds=20, gaps=False, limits=None):
        self.tour, self.speaker, self.clock = tour, speaker, clock
        self.no_speak, self.auto_seconds, self.has_gaps = no_speak, auto_seconds, gaps
        self.limits = limits or (lambda screen, i: (0, 0))
        self.i, self.auto, self.speech, self.screen = 0, auto, bool(speak) and not no_speak, "gaps" if gaps else "stop"
        self.diff_top = self.text_top = 0
        self.status, self.entry, self.finished, self.voiced, self.shown = "", None, False, False, clock()
        self.seen = not gaps  # False until the stop i was on the screen
        self._say()

    @property
    def stop(self):
        return self.tour["stops"][self.i]

    def _say(self):
        """Stop the child; start a new one for this stop when speech is on and the screen is not `gaps`."""
        self.speaker.stop()
        self.voiced = False
        if self.speech and self.screen != "gaps":
            old = self.speaker.child  # None, but for one that could not be ended: then no new one is started
            # 4.21, each alone as on the screen: joined, a heading could switch off the masking of the story
            self.speaker.speak(". ".join(mask.text(self.stop[name])[0] for name in ("heading", "story")))
            # Not done(): a short speech may be over by now. No new child: nothing is read, so the timer decides.
            self.voiced = self.speaker.child not in (None, old)

    def _go(self, i):
        self.i, self.diff_top, self.text_top, self.status = i, 0, 0, ""
        self.screen, self.seen = "stop", True
        self._say()
        self.shown = self.clock()  # after it: to end the old speech can take seconds

    def _step(self, way):
        if self.screen != "stop":  # back to the stop; to go on from here would pass one that was not shown
            return self._go(self.i)
        if 0 <= self.i + way < len(self.tour["stops"]):
            self._go(self.i + way)
        else:
            self.status = "last stop" if way > 0 else "first stop"

    def _jump(self, digits):
        """Go to the stop with this number, counted from 1. A very long number never reaches int(), which refuses it."""
        digits = digits.lstrip("0") or "0"
        if len(digits) < 10 and 1 <= int(digits) <= len(self.tour["stops"]):
            self._go(int(digits) - 1)
        else:
            self.status = "no stop " + (digits if len(digits) < 10 else digits[:9] + "~")

    def _scroll(self, which, way):
        name = ("diff_top", "text_top")[which]
        room = max(self.limits(self.screen, self.i)[which] - 1, 0)
        setattr(self, name, min(max(getattr(self, name) + way, 0), room))

    def _toggle_gaps(self):
        if not self.has_gaps:
            self.status = "nothing uncovered"
        elif self.screen == "gaps":
            self._go(self.i)
        else:
            self.screen, self.diff_top = "gaps", 0
            self._say()

    def _replay(self):
        if self.screen != "gaps":
            self.shown = self.clock()
            self._say()

    def _toggle_speech(self):
        if self.no_speak:
            self.status = "speech is off (--no-speak)"
            return
        self.speech = not self.speech
        self._say()
        self.status = ("speech on; nothing is spoken here" if self.screen == "gaps" else "speech on") if self.speech else "speech off"

    def key(self, k):
        if self.entry is not None:  # the digits typed after g
            digits = self.entry
            if len(k) == 1 and _NUMBER.fullmatch(k):
                self.entry = digits + k
            else:
                self.entry = None
                if k == "ENTER" and digits:
                    self._jump(digits)
        elif k == "g":
            self.entry = ""
        elif k in self.KEYS:
            getattr(self, self.KEYS[k][0])(*self.KEYS[k][1:])

    def _toggle_auto(self):
        self.auto, self.shown = not self.auto, self.clock()
        self.status = "auto on" if self.auto else "auto off"

    def _toggle_approval(self):
        if self.screen == "approval" and not self.seen:
            return self._go(self.i)
        if self.screen == "gaps":  # which held the timer
            self.shown = self.clock()
        self.screen, self.diff_top, self.text_top = "stop" if self.screen == "approval" else "approval", 0, 0

    def _quit(self):
        self.speaker.stop()
        self.finished = True

    def line(self, text):
        """One line of the plain viewer: Enter or n, p, a, u, s, r, t, q, a number or `g N`."""
        words = text.split() or ["n"]
        number = words[1:] if words[0] == "g" else words
        if len(number) == 1 and _NUMBER.fullmatch(number[0]):
            self._jump(number[0])
        elif len(words[0]) == 1 and len(words) == 1 and words[0] in "npausrtq":
            self.key(words[0])
        else:
            self.status = "unknown command"

    def tick(self):
        """Auto-advance (4.12). True when something moved. Only `gaps` holds it; from `approval` it shows the next
        stop, or this one when it was not shown yet. A stop that is read aloud stays until its text was read, and
        for LEAST seconds or auto_seconds, whichever is less."""
        if not self.auto or self.screen == "gaps" or self.finished:
            return False
        if self.clock() - self.shown < (min(self.auto_seconds, LEAST) if self.voiced else self.auto_seconds):
            return False
        if self.voiced and not self.speaker.done():
            return False
        if not self.seen:
            self._go(self.i)
        elif self.i == len(self.tour["stops"]) - 1:
            self.auto, self.status = False, "end of tour"
        else:
            self._go(self.i + 1)
        return True
