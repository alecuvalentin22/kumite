"""Candidates for a file name in tour text, and their trimming (spec 3.7, R10 steps 1 and 2)."""
import collections
import re

# kind is "span" (a backtick span, outer spaces removed) or "run". line is the (first, last)
# line part that followed the closing backtick, else None. runs holds the runs inside a span
# that has white space (none otherwise): they are tested alone only when the span is no mention.
Candidate = collections.namedtuple("Candidate", "text kind line runs")
Trimmed = collections.namedtuple("Trimmed", "name line")

_PIECE = re.compile(r"`([^`]*)`(?::([0-9]+(?:-[0-9]+)?))?|[^\s`]+")
_LINE = re.compile(r"(.*):([0-9]+)(?:-([0-9]+))?", re.S)
_LEAD, _TRAIL = "([{<\"'", ")]}>\"'.,;:!?"


def _lines(part):
    if part is None:
        return None
    first, _, last = part.partition("-")
    return int(first), int(last or first)


def candidates(text):
    """Step 1: the candidates of a text, in the order they stand."""
    found = []
    for m in _PIECE.finditer(text):
        if not m.group(0).startswith("`"):
            found.append(Candidate(m.group(0), "run", None, ()))
            continue
        inner = m.group(1).strip(" ")
        if not inner:
            continue
        runs = tuple(Candidate(r, "run", None, ()) for r in inner.split()) if re.search(r"\s", inner) else ()
        found.append(Candidate(inner, "span", _lines(m.group(2)), runs))
    return found


def trim(text):
    """Step 2: trim punctuation, split a line part, drop a leading ./. The name is None when
    the text is never a mention (it holds "://", no ASCII letter, or an empty segment). A line part
    is given as written: 4-2 is (4, 2)."""
    old = None
    while old != text:
        old, text = text, text.lstrip(_LEAD).rstrip(_TRAIL)
    line, m = None, _LINE.fullmatch(text)
    if m:
        text, line = m.group(1), _lines(m.group(2) + ("-" + m.group(3) if m.group(3) else ""))
    name = text[2:] if text.startswith("./") else text
    if "://" in name or not re.search("[A-Za-z]", name) or "" in name.split("/"):
        return Trimmed(None, line)
    return Trimmed(name, line)
