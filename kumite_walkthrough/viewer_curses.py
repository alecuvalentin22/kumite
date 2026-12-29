"""The full-screen viewer (spec 4.13). What it shows comes from the pages of the plain viewer, so it is masked and
counted there; here it is only folded, coloured and drawn. The caller imports curses and passes it in, for not
every Python has it."""
import collections
import math
import os
import signal
import time

from kumite_walkthrough import Problem, approval, diagram, gaps, layout, lex, term, viewer_plain
from kumite_walkthrough.gaps import Line
from kumite_walkthrough.model import EXAMPLE
from kumite_walkthrough.player import Player

# The text pane of the smallest screen; it is never narrower. The last column of a pane stays free.
WIDTH = layout.compute(layout.MIN_COLS, layout.MIN_ROWS, False).text.w - 1
HELP = "q quit n/p/g stop a approval u gaps jk/JK scroll"
MARKS = {"high": ("!!", "remove"), "medium": ("! ", "number"), "low": ("  ", None)}
RISKS = {"risk-high": "remove", "risk-medium": "number", "risk-low": "add"}  # the line says the word too
SECTIONS = {title for _, title in EXAMPLE} | {"Summary", "Diagram", "Story", "Links", "Findings", "Check by hand", "Check before approving", "After merge",
            approval.LOOSE, "After merge (shown only, nothing is run)"}
KINDS = {"@": "header", "+": "diff", "-": "diff", " ": "diff", "\\": "diff"}  # by the first character of a line of a hunk
WAIT = 0.1  # seconds: the longest wait for a key, and so for a signal or the end of speech
BEAT = 0.5
Row = collections.namedtuple("Row", "line start end")  # one row of a pane: a part of the text of a Line


def refusal(lib):
    """Why this terminal cannot show the full screen, or None. Asked first: initscr would end the program."""
    try:
        lib.setupterm()
    except lib.error:
        return "the terminal type (TERM) is not known"
    return None if lib.tigetstr("cup") and lib.tigetstr("clear") else "this terminal type (TERM) cannot show a full screen"


class Screens(viewer_plain.Pages):
    """The pages of the plain viewer, cut in two for each stop: diff (heading, risk, goal, parts, hunks) and text (from
    the story on). on_gaps and on_approval fill both panes."""

    def __init__(self, result, boxes=False):
        self.diff, self.text = [], []
        super().__init__(result, WIDTH, boxes)
        about = self.stops[0][:-self.first - 1]  # the summary and the diagram, which the first stop has before its own rows
        cut = about.index("Diagram") if "Diagram" in about else len(about)
        self.text[0] = self._lines(self.top + [""] + about[:cut] + [""]) + self.text[0] + self._lines([""] + about[cut:])
        self.on_gaps = self._lines(self.top + [""]) + list(self.view.gaps)
        self.on_approval = self._lines(self.approval)

    @staticmethod
    def _lines(rows):
        return [Line("title" if row in SECTIONS else "note", row, None) for row in rows]

    def _hunk(self, i, hid):
        rows, path = super()._hunk(i, hid), self.by_id[hid].path
        self.hunks += [Line("note", "", None), Line("hunk", rows[0], None)] + [Line(KINDS.get(row[:1], "note"), row, path) for row in rows[1:]]
        return []

    def _code(self, i, stop):
        self.hunks = []
        self.where = self._lines(row for row in super()._code(i, stop)[2:] if row)  # without its title: it has a pane of its own
        return []

    def _stop(self, i, stop):
        rows = super()._stop(i, stop)
        at = rows.index("Story")  # what stands before it is one line each, with a word of ours in front
        self.diff.append(self._lines(rows[:1]) + [Line("risk-" + stop["risk"], rows[1], None)] + self._lines(row for row in rows[2:at] if row) + self.where + self.hunks)
        self.text.append(self._lines(rows[at:]))
        if i == 0:
            self.first = len(rows)
        return rows


def fold(line, width):
    """The Rows of a Line at this width, by terminal columns: nothing is cut off. A row after the first is drawn
    with "~ " before it, so it cannot pass for a line of its own. Prose breaks after a space where it can."""
    text = line.text
    if text.isascii() and len(text) <= width:
        return [Row(line, 0, len(text))]
    rows, start, used, room, space = [], 0, 0, width, 0
    for at, (c, n) in enumerate(diagram._steps(text)):
        if used + n > room:
            end = space if space > start + room // 2 and line.kind not in ("header", "diff") else at
            rows.append(Row(line, start, end))
            start, used, room = end, diagram.columns(text[end:at]), width - 2
        used += n
        if c == " ":
            space = at + 1
    return rows + [Row(line, start, len(text))]


def pieces(row):
    """[(text, colour)] of a Row; the texts joined are its text. The sign of a diff line always keeps its colour."""
    line, start, end = row
    if line.kind != "diff":
        return [(line.text[start:end], RISKS.get(line.kind) or {"title": "strong", "hunk": "strong", "header": "hunk", "error": "remove"}.get(line.kind))]
    base = {"+": "add", "-": "remove"}.get(line.text[:1])
    out, at = [], 0
    for kind, text in [("plain", line.text[:1])] + lex.spans(line.path, line.text[1:]):
        part = text[max(start - at, 0):max(end - at, 0)]
        at += len(text)
        if part:
            out.append((part, base if kind == "plain" else kind))
    return out


class Viewer:
    """Draws the state of a Player. styles: {colour: attribute}, empty without colours."""

    def __init__(self, screen, lib, screens, styles, motion, clock):
        self.screen, self.lib, self.screens, self.styles, self.motion, self.clock = screen, lib, screens, styles, motion, clock
        self.encoding, self.boxes = getattr(screen, "encoding", None) or "utf-8", diagram.can_encode(screen)
        self.tour, self.player, self.folded, self.short = screens.tour, None, {}, False

    def layout(self):
        rows, cols = self.screen.getmaxyx()
        return layout.compute(cols, rows, bool(self.tour["parts"]))

    def rows(self, screen, i, width):
        """(rows of the upper pane, rows of the lower one); `gaps` and `approval` have one pane."""
        key = (screen, i if screen == "stop" else 0, width)
        if key not in self.folded:
            s = self.screens
            both = {"gaps": (s.on_gaps, []), "approval": (s.on_approval, []), "stop": (s.diff[i], s.text[i])}[screen]
            self.folded = {key: tuple([row for line in lines for row in fold(line._replace(text=self._fit(line.text)), width)] for lines in both)}
        return self.folded[key]

    def limits(self, screen, i):
        """How far the Player may scroll."""
        lay = self.layout()
        return tuple(len(rows) for rows in self.rows(screen, i, lay.diff.w - 1)) if lay else (0, 0)

    def _fit(self, text):
        """A character that the terminal's encoding does not have is shown as its number, before it is measured."""
        return text.encode(self.encoding, "backslashreplace").decode(self.encoding)

    def _put(self, window, y, parts, width):
        """The only place that writes text: one row of [(text, colour or attribute)], cut at `width` columns with a ~.
        Where curses gives a character other cells than we count, or refuses a text, the row ends with a ~ in its last
        column and `short` is set. The rows of a window are written from the top down, so what ran on below goes."""
        x, whole = 0, True
        for text, look in parts:
            text = term.clean(text, True)
            if not text:
                continue
            if x >= width:
                whole = False
                break
            if diagram.columns(text) > width - x:
                text = diagram._cut(text, width - x + 4)
            want = (y, x + diagram.columns(text))
            try:
                window.addstr(y, x, text, look if isinstance(look, int) else self.styles.get(look, 0))
            except self.lib.error:
                whole = False
                break
            whole = whole and window.getyx() == want
            row, x = window.getyx()
            if row != y:
                break
        if not whole and width > 0:
            self.short = True
            window.addstr(y, width - 1, "~", self.lib.A_REVERSE)
            window.clrtobot()

    def _pane(self, pane, rows, top=0):
        """The rows from `top` on, in a window of their own: no row can run into another pane."""
        window = self.screen.derwin(pane.h, pane.w, pane.y, pane.x)
        for y, parts in enumerate(rows[top:top + pane.h]):
            self._put(window, y, parts, pane.w - 1)

    def _scrolled(self, pane, rows, top):
        shown = [([("~ ", None)] if row.start else []) + pieces(row) for row in rows[top:top + pane.h]]
        self._pane(pane, shown)
        return "%d-%d/%d" % (top + 1, top + len(shown), len(rows))

    def _top(self, pane, mode, hot):
        """The diagram, or one line of part names; the parts of this stop have a * and the look `hot`."""
        parts, mine = self.tour["parts"], self.tour["stops"][self.player.i].get("part_ids", ())
        names = {p["id"]: term.show(p["name"], "line")[0] for p in parts}
        if mode == "parts":
            row = [("Parts:", "strong")]
            for p in parts:
                row += [(" ", None), ("*" + self._fit(names[p["id"]]), hot) if p["id"] in mine else (self._fit(names[p["id"]]), None)]
            return self._pane(pane, [row])
        rows, first = [], None
        for text in diagram.text(parts, self.tour["ties"], mine, pane.w - 1, self.boxes):
            row = [(self._fit(text), None)]
            for mark in dict.fromkeys(m + names[p] for p in mine for m in "*["):  # as diagram.text marks them
                before, found, after = row[-1][0].partition(self._fit(mark))
                if found:
                    row[-1:] = [(before, None), (found, hot), (after, None)]
                    first = len(rows) if first is None else first
            rows.append(row)
        if len(rows) > pane.h:
            start = max(0, min((first or 0) - 2, len(rows) - pane.h + 1))
            rows = rows[start:start + pane.h - 1] + [[("part of the diagram; all of it is in the text of stop 1", "strong")]]
        self._pane(pane, rows)

    def _list(self, pane):
        """The stops with their risk, and `Not covered (N)` first when the check had errors."""
        player, view, result = self.player, self.screens.view, self.screens.result
        rows = [("  ", None, "Not covered (%d)" % len(result.coverage.unclaimed))] if result.errors else []
        chosen = 0 if player.screen == "gaps" else len(rows) + player.i
        rows += [MARKS[s.risk] + ("%s %s" % (s.id, self._fit(s.heading)),) for s in view.stops]
        top = max(0, min(chosen - pane.h // 2, len(rows) - pane.h))
        self._pane(pane, [[(">" if n == chosen else " ", None), (mark, color), (" " + text, self.lib.A_REVERSE if n == chosen else None)]
                          for n, (mark, color, text) in enumerate(rows)], top)

    def beat(self):
        return int(self.clock() / BEAT) % 2 if self.motion else 0

    def draw(self):
        player, screen, lay = self.player, self.screen, self.layout()
        screen.erase()
        self.short = False
        if lay is None:
            rows, cols = screen.getmaxyx()
            self._put(screen, 0, [(layout.too_small_message(cols, rows), None)], cols - 1)
            return screen.refresh()
        upper, lower = self.rows(player.screen, player.i, lay.diff.w - 1)
        player.diff_top = min(player.diff_top, max(len(upper) - 1, 0))  # a new size folds the text anew
        player.text_top = min(player.text_top, max(len(lower) - 1, 0))
        if lay.top.h:
            self._top(lay.top, lay.mode, 0 if self.beat() else self.lib.A_BOLD | self.lib.A_REVERSE)
        self._list(lay.left)
        screen.vline(lay.left.y, lay.left.w, ord("|"), lay.left.h)
        if player.screen == "stop":
            where = "diff %s text %s" % (self._scrolled(lay.diff, upper, player.diff_top), self._scrolled(lay.text, lower, player.text_top))
        else:
            where = player.screen + " " + self._scrolled(lay.diff._replace(h=lay.diff.h + lay.text.h), upper, player.diff_top)
        said = "go to stop: " + player.entry if player.entry is not None else player.status
        short = "a line does not fit here; --plain shows it  " * self.short
        self._pane(lay.status, [[(short, "strong"), (where + "  ", None), ("auto  " * player.auto, "strong"), (said or HELP, "strong" if said else None)]])
        screen.touchwin()  # the panes share its cells, but it does not know what they changed
        screen.refresh()


def _key(lib, code):
    """The name of a key as the Player knows it, or None; so for KEY_RESIZE, for the loop looks at the size itself."""
    names = {lib.KEY_LEFT: "LEFT", lib.KEY_RIGHT: "RIGHT", lib.KEY_ENTER: "ENTER", 10: "ENTER", 13: "ENTER", 27: "ESC"}
    return names.get(code) or (chr(code) if 32 <= code < 127 else None)


def _styles(lib, color):
    """{name in term.COLORS: attribute}, with colours of the terminal on its own background; {} without."""
    if not (color and lib.has_colors()):
        return {}
    lib.start_color()
    try:
        lib.use_default_colors()
        ground = -1
    except lib.error:  # the terminal has no colour of its own to go back to
        ground = 0
    out = {}
    for n, (name, code) in enumerate(term.COLORS.items(), 1):
        if 30 <= code <= 37:
            lib.init_pair(n, code - 30, ground)
            out[name] = lib.color_pair(n)
        else:
            out[name] = {1: lib.A_BOLD, 90: lib.A_DIM}[code]
    return out


class Signals:
    """While the viewer runs, these signals are only noted: its loop sees them, so that nothing cuts the way out
    short. One that was ignored before stays ignored."""

    def __init__(self):
        self.got, self.old = None, {}
        for name in ("SIGINT", "SIGTERM", "SIGHUP", "SIGQUIT"):
            number = getattr(signal, name, None)
            if number is not None and signal.getsignal(number) not in (signal.SIG_IGN, None):
                self.old[number] = signal.signal(number, self._note)

    def _note(self, number, frame):
        self.got = self.got or number
    _note.only_notes = True  # for gitrun.starting(): held back there, a first signal would count after a SIGQUIT

    def restore(self):
        for number, handler in self.old.items():
            signal.signal(number, handler)

    def deliver(self):
        """Do now what the signal asked for: the run ends as it would have without the viewer."""
        if self.got == signal.SIGINT:
            raise KeyboardInterrupt
        if self.got:
            os.kill(os.getpid(), self.got)
            raise Problem("ended by signal %d" % self.got)


def _loop(viewer, signals, alive):
    player, screen, drawn = viewer.player, viewer.screen, None
    while not (player.finished or signals.got):
        state = (screen.getmaxyx(), viewer.beat(), player.i, player.screen, player.diff_top, player.text_top, player.status, player.entry, player.auto)
        if state != drawn:
            viewer.draw()
            drawn = state
        now = viewer.clock()
        screen.timeout(max(1, math.ceil(1000 * min(WAIT, BEAT - now % BEAT))))
        code = screen.getch()
        if code == -1:
            if not signals.got and not alive():
                raise Problem("cannot read the keys: the terminal is gone")
        elif _key(viewer.lib, code):
            name, player.status = _key(viewer.lib, code), ""
            if name == "s" and player.entry is None and isinstance(player.speaker, viewer_plain.Silent):
                player.status = viewer_plain.ABSENT[name]
            else:
                player.key(name)
        if viewer.layout():
            player.tick()
        else:  # no stop is on the screen: the timer starts again when one is
            player.shown = viewer.clock()


def run(result, speaker, lib, auto=False, auto_seconds=20, color=True, environ=None, clock=time.monotonic, alive=lambda: os.isatty(0), speak=False):
    """Show the tour of a cover.Result until q. lib: the curses module, after refusal(lib) gave None. On every way out
    the terminal is restored and the speaker stopped. Ctrl-C raises KeyboardInterrupt; SIGTERM, SIGHUP and
    SIGQUIT then do what they do without a viewer."""
    environ = os.environ if environ is None else environ
    signals = Signals()
    try:
        os.environ.setdefault("ESCDELAY", "25")  # milliseconds until Esc alone counts as a key
        screen = lib.initscr()
        try:
            lib.noecho()
            lib.cbreak()
            screen.keypad(True)
            styles = _styles(lib, color)
            if lib.tigetstr("civis"):
                lib.curs_set(0)
            motion = bool(styles) and environ.get("KUMITE_NO_MOTION") != "1"
            viewer = Viewer(screen, lib, Screens(result, diagram.can_encode(screen)), styles, motion, clock)
            viewer.player = Player(result.tour, speaker, clock, speak=speak, auto=auto, auto_seconds=auto_seconds, gaps=bool(result.errors), limits=viewer.limits)
            _loop(viewer, signals, alive)
        finally:
            lib.endwin()
    finally:
        try:
            speaker.stop()
        finally:
            signals.restore()
    signals.deliver()
