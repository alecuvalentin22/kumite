"""The player: the state both viewers share (spec 4.12). It takes its clock and its speaker as
arguments (a speaker has speak(text), stop() and done()), so tests drive time by hand."""
import time
import webbrowser

from kumite_walkthrough import mask


class Player:
    """State: i, auto, speech, screen (stop, approval or gaps), diff_top, text_top, status, finished.
    Input is key(name) (a character, or RIGHT, LEFT, ENTER, ESC) or line(text); tick() is called on every
    pass of the viewer's loop; limits(screen, i) gives (diff lines, text lines) for scrolling."""

    KEYS = {"n": ("_step", 1), "RIGHT": ("_step", 1), "p": ("_step", -1), "LEFT": ("_step", -1),
            "j": ("_scroll", 0, 1), "k": ("_scroll", 0, -1), "J": ("_scroll", 1, 1), "K": ("_scroll", 1, -1),
            "a": ("_toggle_approval",), "u": ("_toggle_gaps",), "s": ("_toggle_speech",), "r": ("_replay",),
            "t": ("_toggle_auto",), " ": ("_toggle_auto",), "q": ("_quit",)}

    def __init__(self, tour, speaker, clock=time.monotonic, speak=False, no_speak=False, auto=False,
                 auto_seconds=20, gaps=False, limits=None, opener=webbrowser.open):
        self.tour, self.speaker, self.clock, self.opener = tour, speaker, clock, opener
        self.no_speak, self.auto_seconds, self.has_gaps = no_speak, auto_seconds, gaps
        self.limits = limits or (lambda screen, i: (0, 0))
        self.i, self.auto, self.speech, self.screen = 0, auto, bool(speak) and not no_speak, "gaps" if gaps else "stop"
        self.diff_top = self.text_top = 0
        self.status, self.entry, self.finished, self.voiced, self.shown = "", None, False, False, clock()
        self._say()

    @property
    def stop(self):
        return self.tour["stops"][self.i]

    def _say(self):
        """Stop the child; start a new one for this stop when speech is on and the screen is not `gaps`."""
        self.speaker.stop()
        self.voiced = False
        if self.speech and self.screen != "gaps":
            self.speaker.speak(mask.text("%s. %s" % (self.stop["heading"], self.stop["story"]))[0])  # 4.21
            self.voiced = not self.speaker.done()  # no speech command: the timer decides, not the speaker

    def _go(self, i):
        self.i, self.diff_top, self.text_top, self.status = i, 0, 0, ""
        self.screen = "stop" if self.screen == "gaps" else self.screen
        self.shown = self.clock()
        self._say()

    def _step(self, way):
        if self.screen == "gaps":
            return self._go(self.i)
        if 0 <= self.i + way < len(self.tour["stops"]):
            self._go(self.i + way)
        else:
            self.status = "last stop" if way > 0 else "first stop"

    def _pick(self, kind, n):
        """`g N` jumps to stop N; `o K` opens link K of this stop (both count from 1)."""
        items, word = (self.tour["stops"], "stop") if kind == "g" else (self.stop.get("see_also", []), "link")
        if not 1 <= n <= len(items):
            self.status = "no %s %d" % (word, n)
        elif kind == "g":
            self._go(n - 1)
        else:
            self.opener(items[n - 1]["href"])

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
        if self.entry:
            kind, digits = self.entry
            if len(k) == 1 and k.isdigit():
                self.entry = (kind, digits + k)
            else:
                self.entry = None
                if k == "ENTER" and digits:
                    self._pick(kind, int(digits))
        elif k in ("g", "o"):
            self.entry = (k, "")
        elif k in self.KEYS:
            getattr(self, self.KEYS[k][0])(*self.KEYS[k][1:])

    def _toggle_auto(self):
        self.auto, self.shown = not self.auto, self.clock()
        self.status = "auto on" if self.auto else "auto off"

    def _toggle_approval(self):
        self.screen = "stop" if self.screen == "approval" else "approval"

    def _quit(self):
        self.speaker.stop()
        self.finished = True

    def line(self, text):
        """One line of the plain viewer: Enter or n, p, a, u, s, r, t, q, a number, `g N` or `o K`."""
        words = text.split() or ["n"]
        if words[0].isdigit():
            self._pick("g", int(words[0]))
        elif len(words) == 2 and words[0] in ("g", "o") and words[1].isdigit():
            self._pick(words[0], int(words[1]))
        elif len(words[0]) == 1 and len(words) == 1 and words[0] in "npausrtq":
            self.key(words[0])
        else:
            self.status = "unknown command"

    def tick(self):
        """Auto-advance (4.12). True when something moved. Not on `gaps` or `approval`."""
        if not self.auto or self.screen != "stop" or self.finished:
            return False
        if not (self.speaker.done() if self.voiced else self.clock() - self.shown >= self.auto_seconds):
            return False
        if self.i == len(self.tour["stops"]) - 1:
            self.auto, self.status = False, "end of tour"
        else:
            self._go(self.i + 1)
        return True
