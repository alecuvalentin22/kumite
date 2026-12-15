"""Claude Code reader: the usage of the latest main-thread response in the transcript."""

from __future__ import annotations

import json

from . import measure
from .measure import Reading
from .tail import scan_backwards

SOURCE = "Claude Code transcript, input+cache of the latest response"


class _Scan:
    def __init__(self):
        self.result = None
        self.assistant_lines = 0

    def visit(self, line: bytes) -> bool:
        if b'"assistant"' not in line and b"compact_boundary" not in line:
            return False
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            return False
        if not isinstance(event, dict) or event.get("isSidechain") is True:
            return False                    # a subagent's turn is not this session's context
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "compact_boundary":
            # Everything older describes a context that no longer exists.
            self.result = Reading(None, SOURCE, measure.UNKNOWN, note="a compaction has no response after it yet")
            return True
        if kind != "assistant":
            return False
        self.assistant_lines += 1
        message = event.get("message")
        usage = message.get("usage") if isinstance(message, dict) else None
        if measure.is_unreadable(usage):
            self.result = Reading(None, SOURCE, measure.UNKNOWN, note="the latest usage cannot be read")
            return True                     # an older response is not the current context
        fill = measure.claude_fill(usage)
        if fill is None:
            return False                    # no usage, or a zero-usage placeholder
        model = message.get("model") if isinstance(message, dict) else None
        if not isinstance(model, str) or not model or model.startswith("<"):
            model = None
        self.result = Reading(fill, SOURCE, model=model)
        return True


def read(payload: dict, environ=None) -> Reading:
    path = payload.get("transcript_path")
    if not isinstance(path, str) or not path:
        return Reading(None, SOURCE, measure.UNKNOWN, note="no transcript path in the hook input")
    scan = _Scan()
    try:
        scan_backwards(path, scan.visit)
    except OSError:
        return Reading(None, SOURCE, measure.UNKNOWN, note="no transcript yet")
    if scan.result is not None:
        return scan.result
    if scan.assistant_lines >= measure.BLIND_AFTER_LINES:
        return Reading(None, SOURCE, measure.BLIND,
                       note="%d assistant lines and none with usable usage" % scan.assistant_lines)
    return Reading(None, SOURCE, measure.UNKNOWN, note="no usable usage yet")
