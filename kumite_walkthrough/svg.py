"""The diagram as inline SVG for the HTML page (spec 4.10), and the CSS it needs, which the page puts in its style.

Only the tags and attributes of spec 4.9 are written. There is no id and so no reference to one: many diagrams on
one page cannot collide. Every class is a constant of this file, every number is computed here, and outside text
goes through _safe, then through html.escape where it is written."""
import html
import math
import re

from kumite_walkthrough import diagram, term

CLASSES = ("wt-diagram", "wt-part", "wt-tie", "wt-back", "wt-head", "wt-note", "wt-hot")
CSS = """\
.wt-diagram { overflow-x: auto; }
.wt-diagram text { font: 12px monospace; fill: currentColor; white-space: pre; }
.wt-part rect, .wt-tie line, .wt-tie path { fill: none; stroke: currentColor; stroke-width: 1; }
.wt-back line, .wt-back path { stroke-dasharray: 5 4; }
.wt-tie .wt-head { fill: currentColor; stroke: none; }
.wt-hot { color: #a33a00; animation: wt-pulse 2s ease-in-out infinite; }
.wt-hot rect, .wt-hot line, .wt-hot path { stroke-width: 2.5; }
.wt-hot text { font-weight: bold; }
@keyframes wt-pulse { 50% { opacity: 0.5; } }
@media (prefers-color-scheme: dark) { .wt-hot { color: #ffb454; } }
@media (prefers-reduced-motion: reduce) { .wt-hot { animation: none; opacity: 1; } }
"""
NAME, NOTE = 24, 40  # the most columns of a drawn name and of a drawn note
_COL, _BOX_H, _ROW, _LINE = 7.5, 30, 46, 18  # pixels: a column of 12px monospace, a box, box to box, a line of text
_NOT_XML = re.compile("[\ufffe\uffff]")  # the only characters that term.show lets through and XML does not


def _safe(value):
    """Outside text, masked and cleaned, on one line. Not escaped yet."""
    return _NOT_XML.sub("?", term.show(value, "line")[0])


def _cut(value, room):
    return diagram._cut(value, room + 4)  # _cut keeps 4 columns for the frame of the text form


def _wide(value):
    return math.ceil(diagram.columns(value) * _COL)


def _spoken(title, layers, ties, back, name, hot):
    """The whole diagram in words, nothing cut: the label a screen reader gives."""
    out = ["%s. Parts, layer by layer." % title]
    for n, layer in enumerate(layers, 1):
        out.append("Layer %d: %s." % (n, ", ".join(name[p["id"]] + " (active)" * (p["id"] in hot) for p in layer)))
    for tie in ties:
        note = ", note: " + _safe(tie["note"]) if tie.get("note") else ""
        out.append("%s: %s to %s%s." % ("Back tie" if id(tie) in back else "Tie", name[tie["from"]], name[tie["to"]], note))
    return " ".join(out)


def draw(parts, ties, highlight=(), title="Diagram of the parts", notes=True):
    """The diagram as one div that holds one svg; "" when there are no parts, as the text form has no lines then.

    Layers go left to right. A tie to the next layer is a straight line. Any other tie, a back tie included, runs in
    a lane of its own under the boxes, so no line passes through a box it does not belong to. A part of `highlight`
    has a * before its name and the class wt-hot; a tie at such a part has the class too. Notes are lines of text
    under the drawing. notes=False leaves them out, and the ties out of the label: a page says them once."""
    if not parts:
        return ""
    esc, hot, lay = (lambda s: html.escape(s, quote=True)), set(highlight), diagram.layout(parts, ties)
    name, back, title = {p["id"]: _safe(p["name"]) for p in parts}, {id(t) for t in lay.back}, _safe(title)
    label = {p["id"]: "*" * (p["id"] in hot) + _cut(name[p["id"]], NAME) for p in parts}
    level = {p["id"]: n for n, layer in enumerate(lay.layers) for p in layer}
    # Gap n is left of layer n. Each routed tie has its own upright in the gap it leaves by and the one it enters by.
    slots, routed = [0] * (len(lay.layers) + 1), {}
    for tie in ties:
        out_gap, in_gap = level[tie["from"]] + 1, level[tie["to"]]
        if out_gap != in_gap:
            routed[id(tie)] = (out_gap, slots[out_gap], in_gap, slots[in_gap], len(routed))
            slots[out_gap] += 1
            slots[in_gap] += 1
    gap, box, x = [], {}, 0
    for n, count in enumerate(slots):
        gap.append(x)
        x += (30 if 0 < n < len(lay.layers) else 12) + 5 * count
        if n < len(lay.layers):
            width = max(_wide(label[p["id"]]) for p in lay.layers[n]) + 16
            for row, p in enumerate(lay.layers[n]):
                box[p["id"]] = (x, 8 + row * _ROW, width)
            x += width
    under = 8 + max(len(layer) for layer in lay.layers) * _ROW
    out = []
    for tie in ties:
        (ax, ay, aw), (bx, by, _) = box[tie["from"]], box[tie["to"]]
        ay, by = ay + _BOX_H // 2, by + _BOX_H // 2
        if id(tie) in routed:  # out above the middle, in below it: two ties in one row never share a stretch
            out_gap, i, in_gap, k, lane = routed[id(tie)]
            ay, by = ay - 7, by + 7
            line = '<path d="M%d %d H%d V%d H%d V%d H%d"/>' % (
                ax + aw, ay, gap[out_gap] + 6 + 5 * i, under + 6 * lane, gap[in_gap] + 6 + 5 * k, by, bx)
        else:
            line = '<line x1="%d" y1="%d" x2="%d" y2="%d"/>' % (ax + aw, ay, bx, by)
        kind = "wt-tie" + " wt-back" * (id(tie) in back) + " wt-hot" * bool(hot & {tie["from"], tie["to"]})
        out.append('<g class="%s">%s<path class="wt-head" d="M%d %d L%d %d L%d %dZ"/></g>' % (
            kind, line, bx - 7, by - 4, bx, by, bx - 7, by + 4))
    for p in parts:
        px, py, pw = box[p["id"]]
        out.append('<g class="wt-part%s"><title>%s</title><rect x="%d" y="%d" width="%d" height="%d" rx="4"/>'
                   '<text x="%d" y="%d" text-anchor="middle">%s</text></g>' % (
                       " wt-hot" * (p["id"] in hot), esc(name[p["id"]]), px, py, pw, _BOX_H,
                       px + pw // 2, py + 19, esc(label[p["id"]])))
    y = under + 6 * len(routed)
    for tie in ties:
        if notes and tie.get("note"):
            line = "%s%s -> %s: %s" % ("back: " * (id(tie) in back), _cut(name[tie["from"]], NAME),
                                       _cut(name[tie["to"]], NAME), _cut(_safe(tie["note"]), NOTE))
            y += _LINE
            x = max(x, _wide(line) + 24)
            out.append('<text class="wt-note" x="12" y="%d">%s</text>' % (y, esc(line)))
    return ('<div class="wt-diagram"><svg viewBox="0 0 %d %d" width="%d" height="%d" role="img" aria-label="%s">'
            '<title>%s</title>%s</svg></div>' % (
                x, y + 8, x, y + 8, esc(_spoken(title, lay.layers, ties if notes else (), back, name, hot)), esc(title), "".join(out)))
