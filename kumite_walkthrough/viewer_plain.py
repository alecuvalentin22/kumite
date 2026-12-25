"""The plain viewer (spec 4.14): prints one stop at a time and waits for a line of input. It is silent, has no
timer, writes no escape code, and runs and opens nothing. Text of the tour that can have more lines is indented,
so that no line of it can pass for a label of ours, such as READY."""
from kumite_walkthrough import Problem, approval, diagram, gaps, term
from kumite_walkthrough.model import writable, writing_to
from kumite_walkthrough.player import Player

HELP = "Enter or n: next, p: back, a number: go to that stop, a: approval, u: problems and not covered, q: quit"
ABSENT = {"t": "no timer in this viewer; Enter goes on", "s": "no voice in this viewer", "r": "no voice in this viewer"}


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
    or fields were masked in all of them, each counted once however many screens show it."""

    def __init__(self, result, width=80, boxes=False):
        self.result, self.tour, self.view = result, result.tour, approval.view(result)
        self.hidden = self.view.hidden  # it has counted the headings, the check items, the commands and the gaps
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

    def _text(self, value):
        return ["  " + line for line in self._show(value, "story").split("\n")]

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
        return ["%s %s %s%s%s" % (f["id"], f["state"], f["level"], where, report)] + self._text(f["text"])

    def _stop(self, i, stop):
        """Heading, risk, parts, diff, then story, example, links, findings, check items and commands."""
        out = ["Stop %d of %d, %s: %s" % (i + 1, len(self.tour["stops"]), stop["id"], self._show(stop["heading"], counted=True))]
        reason = stop.get("risk_reason")
        # the approval view has shown, and counted, the reason of a high risk
        out.append("Risk: " + stop["risk"] + (", " + self._show(reason, counted=stop["risk"] == "high") if reason else ""))
        names = {p["id"]: p["name"] for p in self.tour["parts"]}
        if stop.get("part_ids"):
            out.append("Parts: " + ", ".join(self._show(names[p], counted=True) for p in dict.fromkeys(stop["part_ids"])))
        known = [hid for hid in stop["hunks"] if hid in self.by_id]
        for hid in known:
            out += [""] + self._hunk(i, hid)
        if not known:
            out += ["", "No hunk of this stop is in the diff; see the problems (u)"]
        for f in stop.get("focus", ()):
            out.append("Look at %s, lines %d-%d, %s side" % (gaps.name(f["path"]), f["first"], f["last"], f["side"]))
        out += ["", "Story"] + self._text(stop["story"])
        if "example" in stop:
            out += ["", "Example: given"] + self._text(stop["example"]["given"])
            out += ["Example: yields"] + self._text(stop["example"]["yields"])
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


def run(result, keys, out, width=80):
    """Show the tour of a cover.Result on `out`, led by the lines of `keys`, until q or the end of the input.
    With any error in the check the problems and the uncovered hunks come first. The exit code is the caller's.
    The result comes from cover.again, called inside writing_to(out): the names in its errors are text already."""
    with writing_to(out):
        pages = Pages(result, width, diagram.can_encode(out))
    player = Player(result.tour, Silent(), gaps=bool(result.errors))

    def screen():
        return {"gaps": pages.gaps, "approval": pages.approval, "stop": pages.stops[player.i]}[player.screen]
    _write(out, pages.top + [""] + screen() + ["", HELP])
    while True:
        try:
            line = keys.readline()
        except (OSError, ValueError) as err:  # ValueError: bytes that are no text, or a closed stream
            raise Problem("cannot read the keys: %s" % term.said(err))
        word, player.status = line.strip(), ""
        if word in ABSENT:
            player.status = ABSENT[word]
        else:
            player.line(line if line else "q")
        if player.finished:
            return
        if not player.status:
            _write(out, [""] + screen() + ["", HELP])
        elif player.status == "nothing uncovered":
            _write(out, [player.status] + pages.notices)
        else:
            _write(out, [player.status] + [HELP] * (player.status == "unknown command"))
