"""The tour as one markdown document (spec 4.8), and the blocks both documents are written from."""
import re

from kumite_walkthrough import approval, diagram, gaps, term
from kumite_walkthrough.model import writing_to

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
    """The blocks of the approval view, after Problems and Not covered."""
    # with no error, what git did not look at is a notice, not a section of gaps
    rows = v.gaps if result.errors else [row for row in v.gaps if row.kind == "note"]
    out = [("lines", rows)] if rows else []
    out += [("head", "Approval"), ("status", v.status), ("items", v.header)]
    out.append(("table", [("stop", "heading", "risk", "files", "open findings")] + [
        (s.id, s.heading, s.risk, str(len(s.files)), ", ".join("%s %s" % f for f in s.findings) or "none") for s in v.stops]))
    out += [("sub", "Check before approving"), ("items", v.checks or ["none listed"]), ("sub", "After merge")]
    out.append(("text", "copied from " + v.origin if v.commands else "none listed (the tour says so)"))
    return out + ([("run", _runs(v))] if v.commands else [])


def _masked(hidden, found):
    """The notice of what is masked in these blocks, none when nothing is."""
    whole = sum(row.kind == "note" and row.text.startswith("masked: ") for kind, rows in found if kind == "lines" for row in rows)
    return [("text", "%d lines hold masked values" % hidden)] * bool(hidden) + [
        ("text", "%d hunks are not shown, because of the name of their file or masked_paths" % whole)] * bool(whole)


def blocks(result):
    """The document as a list of (kind, value), in the order of 4.8, for a check that may be shown. All text in it is
    masked and safe for a terminal, and not escaped: that is the work of the writer.

    title, head (a section), sub (a part of one): one line. text: may hold newlines. status: one line. items: lines.
    table: rows, the first is the head. run: the lines of a list of commands. links: (title, address, may be a link).
    lines: gaps.Line rows. stop: the id of the stop that starts here. diagram: the title
    of the whole diagram. active: (part ids to highlight, title), the diagram again for one stop; markdown leaves it out."""
    v, tour = approval.view(result), result.tour
    hunks, same = {h.id: h for h in result.source.hunks}, gaps.same_content(result.source)
    hidden, out = v.hidden, []

    def show(value, kind="line"):
        nonlocal hidden
        text, count = term.show(value, kind)
        hidden += count
        return text

    def put(kind, value):
        if value:
            out.append((kind, value))

    def under(name, kind, value):
        if value:
            out.extend([("sub", name), (kind, value)])

    def finding(f):
        where = ""
        if "path" in f:
            where = " (%s%s%s)" % (gaps.name(f["path"]), ":%d" % f["line"] if "line" in f else "",
                                   ", before the change" if f.get("side") == "old" else "")
        report = "; report: " + gaps.name(f["report"]) if "report" in f else ""
        return "%s, %s, %s%s: %s%s" % (f["id"], f["level"], f["state"], where, show(f["text"], "joined"), report)

    def link(entry):  # a masked address leads nowhere, so it is shown and is no link
        title, address = show(entry["title"]), show(entry["href"])
        return title, address, address == entry["href"]
    names = {p["id"]: show(p["name"]) for p in tour["parts"]}
    for tie in tour["ties"]:  # the diagram masks for itself; here it is counted
        show(tie.get("note", ""))
    top = [("title", show(tour["title"])), ("text", show(tour["summary"], "story"))]
    if names:
        put("diagram", "Diagram of the parts")
    out += _approval(v, result)
    findings = {f["id"]: f for f in tour["findings"]}
    for i, s in enumerate(tour["stops"]):
        out += [("stop", s["id"]), ("head", "%s: %s" % (s["id"], show(s["heading"])))]
        put("text", "Risk: " + s["risk"] + (". " + show(s["risk_reason"]) if "risk_reason" in s else ""))
        hot = list(dict.fromkeys(s.get("part_ids", ())))
        put("text", "Parts: " + ", ".join(names[p] for p in hot) if hot else "")
        if names:
            put("active", (hot, "Diagram of the parts, stop " + s["id"]))
        put("items", ["Look at %s, lines %d-%d, %s side" % (gaps.name(f["path"]), f["first"], f["last"], f["side"]) for f in s.get("focus", ())])
        put("text", show(s["story"], "story"))
        if "example" in s:
            under("Example: given", "text", show(s["example"]["given"], "story"))
            under("Example: yields", "text", show(s["example"]["yields"], "story"))
        under("See also", "links", [link(x) for x in s.get("see_also", ())])
        under("Findings", "items", [finding(findings[f]) for f in dict.fromkeys(s["finding_ids"])])
        under("Check by hand", "items", [show(x) for x in s["check_by_hand"]])
        under("After merge", "run", _runs(v, s["id"]))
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
                         gaps.Line("note", "also claimed by " + tour["stops"][first]["id"], None)]
        put("lines", rows)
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
        elif kind == "table":
            rows = ["| %s |" % " | ".join(map(escape, row)) for row in value]
            out.append("\n".join([rows[0], "|" + " --- |" * len(value[0])] + rows[1:]))
        elif kind == "run":
            out.append(fence("sh", value))
        elif kind == "lines":
            out += _rows(value)
        elif kind == "diagram":
            out.append("\n".join("    " + line for line in diagram.text(tour["parts"], tour["ties"])))
        elif kind not in ("stop", "active"):
            raise ValueError("unknown kind of block: %r" % (kind,))
    return "\n\n".join(out) + "\n"
