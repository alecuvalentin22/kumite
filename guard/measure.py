"""The fill rule: how much of a session's context is in use, as one absolute token count.

One figure, one rule, no window and no percent. Unknown is never 0 and never resets
anything. A reader returns a ``Reading``; ``decide`` only looks at ``tokens`` and ``kind``.

Claude Code: ``input_tokens + cache_creation_input_tokens + cache_read_input_tokens`` of
the latest main-thread response. When ``usage.iterations`` has entries of type ``message``,
the LAST one is the context: the top-level counts add the passes together and would count
a shared prefix twice. An ``advisor_message`` entry is another model's context and is
never used.
"""

from __future__ import annotations

from dataclasses import dataclass

#: ``ok``: ``tokens`` is a usable figure. ``unknown``: nothing usable right now (no file yet,
#: a compaction with no response after it, an unreadable newest record); silent, state kept.
#: ``blind``: plenty of records and none with usable usage. ``unsupported``: this harness
#: exposes no figure at all (``note`` says why).
OK, UNKNOWN, BLIND, UNSUPPORTED = "ok", "unknown", "blind", "unsupported"
KINDS = (OK, UNKNOWN, BLIND, UNSUPPORTED)

#: A transcript with at least this many assistant lines and no usable usage is "blind".
BLIND_AFTER_LINES = 20

_INPUT_KEYS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


@dataclass(frozen=True)
class Reading:
    tokens: int | None
    source: str
    kind: str = OK
    model: str | None = None
    window: int | None = None       # a window the harness states; shown, never decisive
    record: str | None = None       # names the call the figure came from, when known
    note: str | None = None         # why the reading is not ok

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError("reading kind %r is not one of %s" % (self.kind, ", ".join(KINDS)))
        if self.kind == OK and not is_count(self.tokens):
            raise ValueError("an ok reading needs a non-negative integer token count")


def is_count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def effective_usage(usage):
    """The usage block that describes the context the session really holds."""
    if not isinstance(usage, dict):
        return usage
    iterations = usage.get("iterations")
    if not isinstance(iterations, list):
        return usage
    last = None
    for entry in iterations:
        if isinstance(entry, dict) and entry.get("type") == "message":
            last = entry
    return usage if last is None else last


def is_unreadable(usage) -> bool:
    """True when the last ``message`` iteration cannot be read: unknown, never the top level."""
    last = effective_usage(usage)
    if last is usage or not isinstance(usage, dict):
        return False
    if not is_count(last.get("input_tokens")):
        return True
    return any(last.get(key) is not None and not is_count(last.get(key))
               for key in _INPUT_KEYS[1:])


def claude_fill(usage) -> int | None:
    """Fill of one Claude Code ``usage`` block, or ``None`` (unknown, or a zero placeholder).

    ``input_tokens`` must be present. A cache count that is absent or null is 0 (a backend
    without prompt caching omits the keys); one that is present but is a bool, a negative or
    a non-integer makes the whole figure unknown. A block that sums to 0 is a placeholder.
    """
    usage = effective_usage(usage)
    if not isinstance(usage, dict):
        return None
    total = 0
    for key in _INPUT_KEYS:
        raw = usage.get(key)
        if raw is None and key != "input_tokens":
            continue
        if not is_count(raw):
            return None
        total += raw
    return total or None
