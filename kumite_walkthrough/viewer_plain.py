"""The plain viewer (spec 4.14): prints one stop at a time and waits for a line of input. On a terminal it
can go on by itself, and it speaks only through the speaker it is given. It writes no escape code, and runs and
opens nothing itself. Text of the tour that can have more lines is indented,
so that no line of it can pass for a label of ours, such as READY."""
import os
import select

from kumite_walkthrough import Problem, approval, diagram, gaps, term
from kumite_walkthrough.model import EXAMPLE, writable, writing_to
from kumite_walkthrough.player import Player

HELP = "Enter or n: next, p: back, a number: go to that stop, a: approval, u: problems and not covered, q: quit"
ABSENT = {"t": "no timer in this viewer; Enter goes on", "s": "no voice in this viewer", "r": "no voice in this viewer"}
MORE = {"t": "t: start or stop going on by itself", "s": "s: speech on or off", "r": "r: say this stop again"}  # named where they work
STEP = 0.1  # seconds: the longest wait for a line before the timer is asked


class Silent:
    """The speaker of a viewer with no voice."""
    child = None

    def speak(self, text):
        pass

    def stop(self):
        pass

    def done(self):
        return True


class Pages:
    """Every screen as a list of lines, made once from a cover.Result that may be shown. hidden: how many lines
    or fields were masked in all of them, each counted once however many screens or stops show it."""

    def __init__(self, result, width=80, boxes=False):
        self.result, self.tour, self.view = result, result.tour, approval.view(result)
        self.seen = set()  # the findings that are counted
        self.hidden = self.view.hidden  # it has counted the headings, the check items, the commands, the gaps and the findings of no stop
        self.by_id = {h.id: h for h in result.source.hunks}
        self.same, self.findings = gaps.same_content(result.source), {f["id"]: f for f in self.tour["findings"]}
        rows = [row.text for row in self.view.gaps]
        self.gaps = rows if result.errors else []
        self.notices = [] if result.errors else [row.text for row in self.view.gaps if row.kind == "note"]
        about = ["Summary"] + self._text(self.tour["summary"])
        if self.tour["parts"]:
            for named in [p["name"] for p in self.tour["parts"]] + [t["note"] for t in self.tour["ties"] if "note" in t]:
                self._show(named)  # the diagram masks them but does not say how many
            about += ["", "Diagram"] + diagram.text(self.tour["parts"], self.tour["ties"], (), width, boxes)
        self.stops = [self._stop(i, stop) for i, stop in enumerate(self.tour["stops"])]
        self.stops[0] = about + [""] + self.stops[0]
        self.approval = approval.lines(self.view)
        self.top = ["Tour: " + self._show(self.tour["title"]), self.view.status]
        self.top += ["%d lines hold masked values" % self.hidden] * bool(self.hidden) + self.notices

    def _show(self, value, kind="line", counted=False):
        text, count = term.show(value, kind)
        self.hidden += 0 if counted else count
        return text

    def _text(self, value, counted=False):
        return ["  " + line for line in self._show(value, "story", counted).split("\n")]

    def _hunk(self, i, hid):
        first = self.result.coverage.claims[hid][0]
        if first != i:
            return [gaps.name(hid), "also claimed by " + self.tour["stops"][first]["id"]]
        rows, count = gaps.hunk(self.by_id[hid], self.tour, self.same)
        self.hidden += count
        return [row.text for row in rows]

    def _finding(self, f):
        where = ""
        if "path" in f:
            where = ", " + gaps.name(f["path"])
            if "line" in f:
                where += " line %d" % f["line"] + (" (%s side)" % f["side"] if "side" in f else "")
        report = ", report " + gaps.name(f["report"]) if "report" in f else ""
        counted = f["id"] in self.seen
        self.seen.add(f["id"])
        return ["%s %s %s%s%s" % (f["id"], f["state"], f["level"], where, report)] + self._text(f["text"], counted)

    def _code(self, i, stop):
        """Where to look, then the hunks."""
        out = ["", "The code"] + [gaps.look_at(f) for f in stop.get("focus", ())]
        known = [hid for hid in stop["hunks"] if hid in self.by_id]
        for hid in known:
            out += [""] + self._hunk(i, hid)
        return out if known else out + ["", "No hunk of this stop is in the diff; see the problems (u)"]

    def _stop(self, i, stop):
        """Heading, risk, goal, parts, then story, example, diff, links, findings, check items and commands."""
        out = ["Stop %d of %d, %s: %s" % (i + 1, len(self.tour["stops"]), stop["id"], self._show(stop["heading"], counted=True))]
        reason = stop.get("risk_reason")
        # the approval view has shown, and counted, the reason of a high risk
        out.append("Risk: " + stop["risk"] + (", " + self._show(reason, counted=stop["risk"] == "high") if reason else ""))
        if "goal" in stop:
            out.append("After this stop you can answer: " + self._show(stop["goal"]))
        names = {p["id"]: p["name"] for p in self.tour["parts"]}
        if stop.get("part_ids"):
            out.append("Parts: " + ", ".join(self._show(names[p], counted=True) for p in dict.fromkeys(stop["part_ids"])))
        out += ["", "Story"] + self._text(stop["story"])
        shown = [(title, stop["example"][key]) for key, title in EXAMPLE if key in stop.get("example", ())]
        out += [""] * bool(shown)
        for title, text in shown:
            out += [title] + self._text(text)
        out += self._code(i, stop)
        if stop.get("see_also"):
            out += ["", "Links"]
            out += ["%d. %s: %s" % (n, self._show(link["title"]), self._show(link["href"])) for n, link in enumerate(stop["see_also"], 1)]
        if stop["finding_ids"]:
            out += ["", "Findings"]
            for fid in dict.fromkeys(stop["finding_ids"]):
                out += self._finding(self.findings[fid])
        if stop["check_by_hand"]:
            out += ["", "Check by hand"] + ["- " + self._show(item, counted=True) for item in stop["check_by_hand"]]
        runs = ["%d of %d: %s" % (n, len(self.view.commands), run) for n, (sid, run) in enumerate(self.view.commands, 1) if sid == stop["id"]]
        return out + (["", "After merge (shown only, nothing is run)"] + runs if runs else [])


def _write(out, rows):
    """The only place that writes. Every line is cleaned once more here; a character that the stream cannot
    write is shown as its number."""
    for row in rows:
        out.write(writable(out, term.clean(row, True)) + "\n")
    out.flush()


def timed(keys):
    """True where a line of `keys` can be waited for with a time limit: a terminal, and not on Windows."""
    return os.name != "nt" and not keys.closed and keys.isatty()


class Lines:
    """The lines of a terminal, waited for with a time limit. It reads the file descriptor itself: what a stream of
    Python holds back cannot be seen by select. So nothing else may read from the stream before or meanwhile."""

    def __init__(self, keys):
        self.keys, self.held = keys, b""

    def next(self, limit):
        """The next line, "" at the end of the input, None when no whole line came in time; its start is kept."""
        if b"\n" not in self.held:
            if not select.select([self.keys], [], [], limit)[0]:
                return None
            got = os.read(self.keys.fileno(), 4096)
            self.held += got
            if got and b"\n" not in got:
                return None
        line, end, self.held = self.held.partition(b"\n")
        return (line + end).decode(self.keys.encoding, self.keys.errors)


def run(result, keys, out, width=80, speaker=None, speak=False, auto=False, auto_seconds=20):
    """Show the tour of a cover.Result on `out`, led by the lines of `keys`, until q or the end of the input.
    With any error in the check the problems and the uncovered hunks come first. The exit code is the caller's.
    The result comes from cover.again, called inside writing_to(out): the names in its errors are text already.
    With a speaker (Silent() where there is no voice) or with auto, the timer and `t` work where timed(keys) is
    true; with neither there is no timer. The speaker is stopped on every way out."""
    timer = (speaker is not None or auto) and timed(keys)
    speaker = Silent() if speaker is None else speaker
    try:
        _run(result, keys, out, width, speaker, speak, timer, auto, auto_seconds)
    finally:
        speaker.stop()


def _run(result, keys, out, width, speaker, speak, timer, auto, auto_seconds):
    with writing_to(out):
        pages = Pages(result, width, diagram.can_encode(out))
    player = Player(result.tour, speaker, speak=speak, auto=auto, auto_seconds=auto_seconds, gaps=bool(result.errors))
    absent = ("" if timer else "t") + ("sr" if isinstance(speaker, Silent) else "")
    lines = Lines(keys) if timer else None
    hint = ", ".join([HELP] + [MORE[key] for key in "tsr" if key not in absent])

    def screen():
        return {"gaps": pages.gaps, "approval": pages.approval, "stop": pages.stops[player.i]}[player.screen]
    _write(out, pages.top + [""] + screen() + ["", hint])
    while True:
        try:
            line = lines.next(STEP) if lines else keys.readline()
        except (OSError, ValueError) as err:  # ValueError: bytes that are no text, or a closed stream
            raise Problem("cannot read the keys: %s" % term.said(err))
        if line is None:
            if not player.tick():
                continue
        else:
            word, player.status = line.strip(), ""
            if word in ABSENT and word in absent:
                player.status = ABSENT[word]
            else:
                player.line(line if line else "q")
        if player.finished:
            return
        if not player.status:
            _write(out, [""] + screen() + ["", hint])
        elif player.status == "nothing uncovered":
            _write(out, [player.status] + pages.notices)
        else:
            _write(out, [player.status] + [hint] * (player.status == "unknown command"))
