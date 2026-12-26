"""Diagram layout and its text form (spec 4.10). The SVG form is another unit's and uses layout()."""
import collections
import unicodedata

from kumite_walkthrough import term

Layout = collections.namedtuple("Layout", "layers kept back")  # layers: lists of part dicts; ties are dicts
_BOX = {True: "┌┐└┘─│", False: "++++-|"}
MIN_WIDTH = 20


def can_encode(stream):
    """True when the stream can write the box characters."""
    try:
        "┌┐└┘─│".encode(getattr(stream, "encoding", None) or "ascii")
        return True
    except (UnicodeEncodeError, LookupError):
        return False


def layout(parts, ties):
    """Which ties are kept, which are back ties, and the layers of the parts (4.10)."""
    ahead, kept, back = collections.defaultdict(list), [], []

    def reaches(start, goal):
        seen, todo = set(), [start]
        while todo:
            node = todo.pop()
            if node == goal:
                return True
            if node not in seen:
                seen.add(node)
                todo.extend(ahead[node])
        return False
    for tie in ties:
        if reaches(tie["to"], tie["from"]):
            back.append(tie)
        else:
            ahead[tie["from"]].append(tie["to"])
            kept.append(tie)
    depth = {}

    def longest(pid):  # the longest path that ends at pid over the kept ties
        if pid not in depth:
            depth[pid] = max([longest(t["from"]) + 1 for t in kept if t["to"] == pid], default=0)
        return depth[pid]
    layers = collections.defaultdict(list)
    for part in parts:
        layers[longest(part["id"])].append(part)
    return Layout([layers[n] for n in sorted(layers)], kept, back)


def _steps(text):
    """(character, columns it adds) for each character: two for a wide one, none for a mark that sits on the
    letter before it, for the later parts of a Korean syllable and for an invisible format character."""
    before = ""
    for c in text:
        if c == "\ufe0f":  # asks for the picture form: a one-column symbol then takes two
            symbol = before and unicodedata.category(before) == "So"
            yield c, int(bool(symbol) and unicodedata.east_asian_width(before) not in "WF")
        elif (unicodedata.category(c) in ("Mn", "Me", "Cf") and c != "\u00ad") or (
                "\u1160" <= c <= "\u11ff" or "\ud7b0" <= c <= "\ud7ff"):
            yield c, 0
        else:
            yield c, 2 if unicodedata.east_asian_width(c) in "WF" else 1
        before = c


def columns(text):
    """How many terminal columns a text takes. Emoji joined into one picture count as their parts, so the
    answer may be too high there, on a terminal that joins them, but a line never gets too long."""
    return sum(n for _, n in _steps(text))


def _cut(name, width, extra=0):
    """A name wider than the width minus 4 (and minus `extra` for what is added to it) is cut and ends in ~."""
    room = width - 4 - extra
    if columns(name) <= room:
        return name
    used, kept = 0, ""
    for c, n in _steps(name):
        used += n
        if used > room - 1:
            break
        kept += c
    return kept + "~"


def _wrap(head, tokens, width):
    """Lines of head and tokens, broken between tokens; continuation lines are indented two spaces."""
    lines, cur = [], head
    for token in tokens:
        trial = cur + " " + token if cur else token
        if columns(trial) <= width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = "  " + token if lines else token
    return lines + ([cur] if cur else [])


def text(parts, ties, highlight=(), width=80, boxes=True):
    """The diagram as lines of at most `width` columns (never below 20 wide): rows of boxes,
    or, when a row does not fit, one line per layer; then every tie once. Names and notes are masked and
    made safe here, before they are measured and cut: later, a cut secret is not known as one any more."""
    if not parts:
        return []
    width = max(width, MIN_WIDTH)
    lay, name = layout(parts, ties), {p["id"]: term.show(p["name"], "line")[0] for p in parts}
    tl, tr, bl, br, h, v = _BOX[boxes]
    rows = [["*" * (p["id"] in highlight) + name[p["id"]] for p in layer] for layer in lay.layers]
    out = []
    if all(sum(columns(x) + 5 for x in row) - 1 <= width for row in rows):
        for row in rows:
            out += [" ".join(tl + h * (columns(x) + 2) + tr for x in row),
                    " ".join("%s %s %s" % (v, x, v) for x in row),
                    " ".join(bl + h * (columns(x) + 2) + br for x in row)]
    else:
        for n, layer in enumerate(lay.layers, 1):
            names = []
            for k, p in enumerate(layer):
                hot, comma = p["id"] in highlight, k < len(layer) - 1
                shown = _cut(name[p["id"]], width, 2 * hot + comma)
                names.append(("[%s]" if hot else "%s") % shown + "," * comma)
            out += _wrap("layer %d:" % n, names, width)
    back = {id(t) for t in lay.back}
    for tie in ties:
        note = ": " + term.show(tie["note"], "line")[0] if tie.get("note") else ""
        first = _cut(("back: " if id(tie) in back else "") + name[tie["from"]], width, 3) + " ->"
        out += _wrap("", [first, _cut(name[tie["to"]] + note, width)], width)
    return out
