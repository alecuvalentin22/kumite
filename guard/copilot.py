"""Copilot CLI reader: ``session.usage_record`` events in the session's ``events.jsonl``.

Observed on CLI 1.0.116: ``{"type": "session.usage_record", "data": {"usage": {"inputTokens": N,
"maxPromptTokens": W, "model": M, "accounting": {"sourceSessionId": S}}}}``. ``inputTokens``
already includes the cache reads and writes, so it is the whole figure and nothing is added.
A record whose ``accounting.sourceSessionId`` names another session is skipped.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import measure
from .ids import is_safe_id
from .measure import Reading
from .tail import scan_backwards

SOURCE = "Copilot session.usage_record (latest call, inputTokens)"


class _Scan:
    def __init__(self, session_id):
        self.session_id = session_id
        self.result = None
        self.lines = 0

    def visit(self, line: bytes) -> bool:
        self.lines += 1
        if b"usage_record" not in line:
            return False
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            return False
        if not isinstance(event, dict) or event.get("type") != "session.usage_record":
            return False
        data = event.get("data")
        usage = data.get("usage") if isinstance(data, dict) else None
        if not isinstance(usage, dict):
            return False
        accounting = usage.get("accounting") if isinstance(usage.get("accounting"), dict) else {}
        origin = accounting.get("sourceSessionId")
        if self.session_id and isinstance(origin, str) and origin and origin != self.session_id:
            return False
        tokens = usage.get("inputTokens")
        if not measure.is_count(tokens) or tokens == 0:
            self.result = Reading(None, SOURCE, measure.UNKNOWN, note="the latest call's usage cannot be read")
            return True                     # unknown, not the older call
        window = usage.get("maxPromptTokens")
        model = usage.get("model")
        self.result = Reading(tokens, SOURCE, model=model if isinstance(model, str) and model else None,
                              window=window if measure.is_count(window) and window > 0 else None)
        return True


def _locate(payload: dict, environ) -> str | None:
    for key in ("copilot_events", "events_path"):
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
    session_id = payload.get("session_id")
    if not is_safe_id(session_id):
        return None
    home = (environ or {}).get("COPILOT_HOME")
    if not home:
        return None                         # the caller names the home; no default is guessed
    return str(Path(home) / "session-state" / session_id / "events.jsonl")


def read(payload: dict, environ=None) -> Reading:
    path = _locate(payload, environ)
    if path is None:
        return Reading(None, SOURCE, measure.UNKNOWN, note="no events file for this session")
    session_id = payload.get("session_id")
    scan = _Scan(session_id if isinstance(session_id, str) else None)
    try:
        scan_backwards(path, scan.visit)
    except OSError:
        return Reading(None, SOURCE, measure.UNKNOWN, note="no events file yet")
    if scan.result is not None:
        return scan.result
    if scan.lines >= measure.BLIND_AFTER_LINES:
        return Reading(None, SOURCE, measure.BLIND,
                       note="%d event lines and none is a usable session.usage_record" % scan.lines)
    return Reading(None, SOURCE, measure.UNKNOWN, note="no usable usage record yet")
