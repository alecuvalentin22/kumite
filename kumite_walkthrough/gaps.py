"""Problems and Not covered (spec 4.6) as typed lines, built once from a cover.Result, and how one hunk is
shown in every output. Text is masked and safe for a terminal here; a document still escapes it."""
import collections
import html
import re

from kumite_walkthrough import cover, diff, term
from kumite_walkthrough.mask import is_secret_file
from kumite_walkthrough.model import shown

# kind: "title" a section title; "error" a printed error line; "hunk" the id of a hunk; "note" a sentence of
# ours; "header" an @@ line; "diff" a content line, its first character says which. path: the file of a
# "header" or "diff" line, as in the ids, for the choice of a lexer; None for the others.
Line = collections.namedtuple("Line", "kind text path")
_INDEX = re.compile(rb"index ([0-9a-f]+)\.\.([0-9a-f]+)(?: [0-7]{6})?")
_MODES = {"120000": " (symbolic link)", "160000": " (nested repository)", "100755": " (executable)"}
_WHY = {"binary": " (git treats this file as binary)", "other": " (nested repository: content not read)"}


def name(value):
    """A path or id as every view writes it: like the errors do."""
    return shown(value)


def look_at(focus):
    """One entry of `focus` as a line."""
    first, last = focus["first"], focus["last"]
    return "Look at %s, %s, %s side" % (name(focus["path"]), "line %d" % first if first == last else "lines %d-%d" % (first, last), focus["side"])


def finding(f, show):
    """A finding as one line. show: masks its text, and counts what it masked."""
    where = ""
    if "path" in f:
        where = " (%s%s%s)" % (name(f["path"]), ":%d" % f["line"] if "line" in f else "", ", before the change" if f.get("side") == "old" else "")
    report = "; report: " + name(f["report"]) if "report" in f else ""
    return "%s, %s, %s%s: %s%s" % (f["id"], f["level"], f["state"], where, show(f["text"], "joined"), report)


def need_shown(result):
    """No view is made after an error of stage 1 to 4 (4.6)."""
    if not result.may_show:
        raise ValueError("the check stopped at stage %d; nothing may be shown" % result.stage)


def same_content(source):
    """{(path, "deleted" or "new"): path} for each removed file whose blob id an added file has too, and the
    other way round; with more than one, the first in the diff. A path can have a block of each
    kind. For display only. An untracked file has no blob id in the diff, so it is never named here: no entry
    does not mean that the content differs."""
    found = {"deleted": {}, "new": {}}  # blob id: paths
    if {"deleted", "new"} <= {h.file for h in source.hunks}:
        for block in diff._blocks(source.text):
            file, _ = block.check()
            m = next(filter(None, map(_INDEX.fullmatch, block.head)), None)
            oid = m.group(1 if file == "deleted" else 2) if m and file in found else b""
            if oid.strip(b"0") and not any(ln.endswith(b" file mode 160000") for ln in block.head):
                found[file].setdefault(oid, []).append(diff.path_text(block.path()))
    out = {}
    for mine, other in (("deleted", "new"), ("new", "deleted")):
        for oid, paths in found[mine].items():
            for path in paths:
                twin = next((p for p in found[other].get(oid, [])[:2] if p != path), None)
                if twin is not None:
                    out[path, mine] = twin
    return out


def _mode(h):
    """What the head of a file block says of the file itself: is it new or removed, and its mode."""
    old, new = (bits and bits + _MODES.get(bits, "") for bits in h.mode)
    if old == new:
        return "mode " + old
    return "new file, mode " + new if old is None else "removed file, mode " + old if new is None else "mode: %s -> %s" % (old, new)


def hunk(h, tour, same):
    """(Lines, number of lines that were masked) of one hunk: its id, then its diff or why there is none to
    show. same: what same_content gave for the source."""
    out, hidden = [Line("hunk", name(h.id), None)], 0

    def note(text):
        out.append(Line("note", text, None))
    if (h.path, h.file) in same:
        note("same content as " + name(same[h.path, h.file]))
    if h.mode:
        note(_mode(h))
    if h.kind != "text":
        note("no lines to show: %s%s" % (h.kind, _WHY.get(h.kind, "")))
        return out, 0
    out.append(Line("header", term.show(h.header.decode("utf-8", "replace"), "name")[0], h.path))
    listed = h.path in tour.get("masked_paths", ())
    if listed or is_secret_file(h.path):
        note("masked: +%d -%d lines (%s)" % (h.added, h.removed, "masked_paths" if listed else "secret file name"))
    else:
        body, hidden = term.show([ln.decode("utf-8", "replace") for ln in h.lines], "hunk")
        out += [Line("diff", ln, h.path) for ln in body]
    return out, hidden


def lines(result):
    """(Lines, number of lines that were masked): Problems with every error as check prints it, then Not
    covered with each unclaimed hunk, then each path git was told not to look at. That last one is a notice:
    it can be there with no error at all. No line when there is nothing to say."""
    need_shown(result)
    out, hidden = [], 0
    if result.errors:
        out.append(Line("title", "Problems", None))
        out += [Line("error", term.show(ln, "name")[0], None) for ln in cover.lines(result.errors)]
    if result.coverage.unclaimed or result.not_compared:
        out.append(Line("title", "Not covered", None))
    if result.coverage.unclaimed:
        left, same = set(result.coverage.unclaimed), same_content(result.source)
        for h in result.source.hunks:
            if h.id in left:
                more, count = hunk(h, result.tour, same)
                out += more
                hidden += count
    out += [Line("note", "not compared: %s (marked assume-unchanged or skip-worktree)" % name(p), None)
            for p in result.not_compared]
    return out, hidden


def as_html(rows, render_line):
    """The HTML of such Lines, "" for none. render_line(Line) gives the HTML of a "header" or "diff" line; it
    must escape. The rest is escaped here."""
    out, code = [], False
    tags = {"title": "h2", "hunk": "h3"}
    for row in rows:
        inside = row.kind in ("header", "diff")
        if inside != code:
            out.append("<pre><code>" if inside else "</code></pre>\n")
            code = inside
        if inside:
            out.append(render_line(row) + "\n")
        else:
            tag = tags.get(row.kind, "p")
            out.append("<%s>%s</%s>\n" % (tag, html.escape(row.text), tag))
    return '<section class="gaps">\n%s%s</section>\n' % ("".join(out), "</code></pre>\n" if code else "") if out else ""
