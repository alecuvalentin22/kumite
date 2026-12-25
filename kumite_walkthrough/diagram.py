"""Diagram layout and its text form (spec 4.10). The SVG form is another unit's and uses layout()."""
import collections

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


def _cut(name, width, extra=0):
    """A name that is longer than the width minus 4 (and minus `extra` for what is added to it) is cut and ends in ~."""
    room = width - 4 - extra
    return name if len(name) <= room else name[:room - 1] + "~"


def _wrap(head, tokens, width):
    """Lines of head and tokens, broken between tokens; continuation lines are indented two spaces."""
    lines, cur = [], head
    for token in tokens:
        trial = cur + " " + token if cur else token
        if len(trial) <= width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = "  " + token if lines else token
    return lines + ([cur] if cur else [])


def text(parts, ties, highlight=(), width=80, boxes=True):
    """The diagram as lines of at most `width` characters (never below 20 wide): rows of boxes,
    or, when a row does not fit, one line per layer; then every tie once."""
    if not parts:
        return []
    width = max(width, MIN_WIDTH)
    lay, name = layout(parts, ties), {p["id"]: p["name"] for p in parts}
    tl, tr, bl, br, h, v = _BOX[boxes]
    rows = [["*" * (p["id"] in highlight) + p["name"] for p in layer] for layer in lay.layers]
    out = []
    if all(sum(len(x) + 5 for x in row) - 1 <= width for row in rows):
        for row in rows:
            out += [" ".join(tl + h * (len(x) + 2) + tr for x in row), " ".join("%s %s %s" % (v, x, v) for x in row),
                    " ".join(bl + h * (len(x) + 2) + br for x in row)]
    else:
        for n, layer in enumerate(lay.layers, 1):
            names = []
            for k, p in enumerate(layer):
                hot, comma = p["id"] in highlight, k < len(layer) - 1
                shown = _cut(p["name"], width, 2 * hot + comma)
                names.append(("[%s]" if hot else "%s") % shown + "," * comma)
            out += _wrap("layer %d:" % n, names, width)
    back = {id(t) for t in lay.back}
    for tie in ties:
        note = ": " + tie["note"] if tie.get("note") else ""
        first = _cut(("back: " if id(tie) in back else "") + name[tie["from"]], width, 3) + " ->"
        out += _wrap("", [first, _cut(name[tie["to"]] + note, width)], width)
    return out
