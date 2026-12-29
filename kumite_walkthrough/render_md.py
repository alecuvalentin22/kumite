"""The tour as one markdown document (spec 4.8), and the blocks both documents are written from."""
import re

from kumite_walkthrough import approval, diagram, gaps, term
from kumite_walkthrough.model import EXAMPLE, writing_to

# What means something to markdown: marks anywhere; at the start of a line the marks of headings, lists, rules and
# table rows, and the number of a list; a # at the end, which a heading would drop. A bare address would become a
# link by itself, so its :// or www. is broken up.
_MARKUP = re.compile(r"(?m)(^[0-9]+(?=[.)])|[wW]{3}(?=\.))|[\\`*_\[\]<>&|~$]|^[#+=:-]|:(?=//)|(?<= )#(?=#*$)")
_HREF = re.compile(r'[()<>"`\\]')


def _runs(v, stop=None):
    """The commands for after the merge, all or those of one stop, each under its number in the whole list."""
    return [line for n, (sid, run) in enumerate(v.commands, 1) if stop in (None, sid)
            for line in ("# %d of %d%s" % (n, len(v.commands), "" if stop else ", " + sid), run)]


def _approval(v, result):
    """The blocks of the `approval` command, after Problems and Not covered. Scripts read its status line."""
    # with no error, what git did not look at is a notice, not a section of gaps
    rows = v.gaps if result.errors else [row for row in v.gaps if row.kind == "note"]
    out = [("lines", rows)] if rows else []
    out += [("head", "Approval"), ("status", v.status), ("text", approval.NOT_A_GO), ("items", v.header)]
    out.append(("table", [("stop", "heading", "risk", "files", "open findings")] + [
        (s.id, s.heading, s.risk, str(len(s.files)), ", ".join("%s %s" % f for f in s.findings) or "none") for s in v.stops]))
    return out + _loose(v) + _to_do(v)


def _loose(v):
    """What no stop shows, for no finding may vanish."""
    return [("sub", approval.LOOSE), ("items", [line for *_, line in v.loose])] if v.loose else []


def _to_do(v):
    out = [("sub", "Check before approving"), ("items", v.checks or ["none listed"]), ("sub", "After merge")]
    out.append(("text", "copied from " + v.origin if v.commands else "none listed (the tour says so)"))
    return out + ([("run", _runs(v))] if v.commands else [])


def _ending(v, result):
    """The last two parts of a document: what to do before approving, then the facts for machines."""
    found = ["%s, %s, in %s" % (fid, level, s.id) for s in v.stops for fid, level in s.findings]
    found += ["%s, %s, in no stop" % (fid, level) for fid, level, state, _ in v.loose if state == "open"]
    out = [("part", "approval"), ("head", "Approval"), ("status", approval.complete(result)), ("text", approval.NOT_A_GO),
           ("sub", "Open findings"), ("items", found or ["none"])] + _loose(v) + _to_do(v)
    out += [("part", "details"), ("head", "Details"), ("items", v.header), ("table", [("stop", "files")] + [(s.id, str(len(s.files))) for s in v.stops])]
    problems = [row.text for row in v.gaps if row.kind == "error"]
    return out + ([("sub", "Problems"), ("items", problems)] if problems else [])


def _first(text):
    """The first sentence of a shown text, on one line: a line end, with the spaces around it, is one space. It may go over
    line ends, but not over an empty line. Where a sentence ends is a guess, so whatever is left out leaves a … at the end."""
    part, *more = re.split(r"\n\s*\n", text.strip(), maxsplit=1)
    part = " ".join(line.strip(" ") for line in part.split("\n"))
    line = re.match(r".*?[.!?](?=\s+[^\sa-z]|\s*$)|.*", part).group()  # not at "e.g. this"
    return line if line == part and not more and len(line) <= 160 else line[:159].rstrip() + "…"


def _masked(hidden, found):
    """The notice of what is masked in these blocks, none when nothing is."""
    whole = sum(row.kind == "note" and row.text.startswith("masked: ") for kind, rows in found if kind == "lines" for row in rows)
    return [("text", "%d lines hold masked values" % hidden)] * bool(hidden) + [
        ("text", "%d pieces of the change are not shown, because of the name of their file or masked_paths" % whole)] * bool(whole)


def blocks(result):
    """The document as a list of (kind, value), for a check that may be shown: the title, the summary, the diagram, what
    no stop explains, the list of the stops, the stops, Approval, Details. All text in it is masked and safe for a
    terminal, and not escaped: that is the work of the writer.

    title, head (a section), sub (a part of one): one line. text: may hold newlines. status: one line. items: lines.
    table: rows, the first is the head. run: the lines of a list of commands. links: (title, address, may be a link).
    lines: gaps.Line rows. stops: (id, heading, risk, one line) of each stop, the first two as a link. stop: the id of the stop
    that starts here. part: the id of a section after the stops. risk: (risk, reason or ""). diagram: the title of the whole
    diagram. active: (part ids to highlight, title), the diagram again for one stop, without its notes; markdown leaves it out."""
    v, tour = approval.view(result), result.tour
    hunks, same = {h.id: h for h in result.source.hunks}, gaps.same_content(result.source)
    hidden, out = v.hidden, []  # it has counted the headings, the check items, the commands, the gaps and the reasons of a high risk

    def show(value, kind="line", counted=False):
        nonlocal hidden
        text, count = term.show(value, kind)
        hidden += 0 if counted else count
        return text

    def put(kind, value):
        if value:
            out.append((kind, value))

    def under(name, kind, value):
        if value:
            out.extend([("sub", name), (kind, value)])

    def link(entry):  # a masked address leads nowhere, so it is shown and is no link
        title, address = show(entry["title"]), show(entry["href"])
        return title, address, address == entry["href"]
    names = {p["id"]: show(p["name"]) for p in tour["parts"]}
    for tie in tour["ties"]:  # the diagram masks for itself; here it is counted
        show(tie.get("note", ""))
    top = [("title", show(tour["title"])), ("text", show(tour["summary"], "story"))]
    if names:
        put("diagram", "Diagram of the parts")
    if result.errors:
        out.append(("status", approval.complete(result)))
    # the errors are for the writer of the tour and stand under Details; what git did not look at is a notice, not a section
    put("lines", [row for row in v.gaps if row.kind != "error" and row.text != "Problems"] if result.errors else [
        row for row in v.gaps if row.kind == "note"])
    out += [("head", "Stops"), ("stops", [(row.id, row.heading, row.risk, term.show(s["goal"], "line")[0] if "goal" in s else _first(
        term.show(s["story"], "story")[0])) for row, s in zip(v.stops, tour["stops"])])]  # counted where the stop itself shows it
    loose = {fid for fid, *_ in v.loose}  # counted in the view
    findings = {f["id"]: gaps.finding(f, show) for f in tour["findings"] if f["id"] not in loose}  # each once, however many stops name it
    for i, (row, s) in enumerate(zip(v.stops, tour["stops"])):
        out += [("stop", s["id"]), ("head", "%s: %s" % (s["id"], row.heading))]
        out.append(("risk", (s["risk"], show(s["risk_reason"], counted=s["risk"] == "high") if "risk_reason" in s else "")))
        put("text", "After this stop you can answer: " + show(s["goal"]) if "goal" in s else "")
        put("text", show(s["story"], "story"))
        hot = list(dict.fromkeys(s.get("part_ids", ())))
        put("text", "Parts: " + ", ".join(names[p] for p in hot) if hot else "")
        if hot:
            put("active", (hot, "Diagram of the parts, stop " + s["id"]))
        for key, name in EXAMPLE:
            if key in s.get("example", ()):
                under(name, "text", show(s["example"][key], "story"))
        rows = []
        for hid in s["hunks"]:
            if hid not in hunks:  # it is under Problems, and there is no diff of it
                continue
            first = result.coverage.claims[hid][0]
            if first == i:
                more, count = gaps.hunk(hunks[hid], tour, same)
                rows += more
                hidden += count
            else:
                rows += [gaps.Line("hunk", gaps.name(hid), None),
                         gaps.Line("note", "already shown in " + tour["stops"][first]["id"], None)]
        put("sub", "The code" if rows or s.get("focus") else "")
        put("items", [gaps.look_at(f) for f in s.get("focus", ())])
        put("lines", rows)
        under("See also", "links", [link(x) for x in s.get("see_also", ())])
        under("Findings", "items", [findings[f] for f in dict.fromkeys(s["finding_ids"])])
        under("Check by hand", "items", [show(x, counted=True) for x in s["check_by_hand"]])
        under("After merge", "run", _runs(v, s["id"]))
    out += _ending(v, result)
    return top + _masked(hidden, out) + out


def escape(text):
    """Shown text as markdown that reads as the same text, line by line, with no space at the ends of a line."""
    text = "\n".join(line.strip(" \t") for line in text.split("\n"))
    return _MARKUP.sub(lambda m: m.group() + "\\" if m.group(1) else "\\" + m.group(), text)


def fence(lang, lines):
    """A fence that no line of its content can close."""
    longest = max((len(run) for line in lines for run in re.findall("`+", line)), default=0)
    ticks = "`" * max(3, longest + 1)
    return "\n".join([ticks + lang] + list(lines) + [ticks])


def _link(title, address, linked):
    target = _HREF.sub(lambda m: "%%%02X" % ord(m.group()), address).replace("&", "&amp;")
    return "- " + ("[%s](%s)" % (escape(title), target) if linked else escape(title)) + " " + escape(address)


def _rows(rows):
    """The Lines of gaps as markdown pieces: what is diff goes into fences, the rest is text."""
    out, code = [], []
    before = {"title": "## ", "hunk": "### ", "error": "- "}
    for row in rows:
        if row.kind in ("header", "diff"):
            code.append(row.text)
            continue
        if code:
            out.append(fence("diff", code))
            code = []
        out.append(before.get(row.kind, "") + escape(row.text))
    return out + ([fence("diff", code)] if code else [])


def render(result):
    """The markdown document of a check that may be shown; it ends with one newline."""
    with writing_to():  # a document is UTF-8, whatever the terminal is
        found = blocks(result)
    return _written(found, result.tour)


def render_approval(result):
    """Only the approval view of that document, with what comes before it: for the stream of now (model.writing_to)."""
    v = approval.view(result)
    found = _approval(v, result)
    return _written(_masked(v.hidden, found) + found, result.tour)


def _written(found, tour):
    """The blocks as markdown."""
    out, marks = [], {"title": "# ", "head": "## ", "sub": "### ", "text": ""}
    for kind, value in found:
        if kind in marks:
            out.append(marks[kind] + escape(value))
        elif kind == "status":
            out.append("**%s**" % escape(value))
        elif kind == "items":
            out.append("\n".join("- " + escape(x) for x in value))
        elif kind == "links":
            out.append("\n".join(_link(*x) for x in value))
        elif kind == "stops":
            out.append("\n".join("- [%s: %s](#%s), %s risk: %s" % (sid, escape(heading), sid.lower(), risk, escape(line)) for sid, heading, risk, line in value))
        elif kind == "stop":
            out.append('<a id="%s"></a>' % value.lower())  # the form of an id is checked; each reader makes the name of a heading in its own way
        elif kind == "risk":
            out.append("Risk: " + value[0] + (". " + escape(value[1]) if value[1] else ""))
        elif kind == "table":
            rows = ["| %s |" % " | ".join(map(escape, row)) for row in value]
            out.append("\n".join([rows[0], "|" + " --- |" * len(value[0])] + rows[1:]))
        elif kind == "run":
            out.append(fence("sh", value))
        elif kind == "lines":
            out += _rows(value)
        elif kind == "diagram":
            out.append("\n".join("    " + line for line in diagram.text(tour["parts"], tour["ties"])))
        elif kind not in ("part", "active"):
            raise ValueError("unknown kind of block: %r" % (kind,))
    return "\n\n".join(out) + "\n"
