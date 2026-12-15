"""Codex reader: ``token_count`` events in a rollout file.

Observed record: ``{"type": "event_msg", "payload": {"type": "token_count", "info": {...}}}``
with ``info.last_token_usage`` (the latest request) and ``info.total_token_usage``
(cumulative over the session). ``input_tokens`` already contains ``cached_input_tokens``, so
nothing is added to it, and the cumulative total is never read: it overstates fill.
"""

from __future__ import annotations

import json
from pathlib import Path

from . import measure
from .ids import is_safe_id
from .measure import Reading
from .tail import scan_backwards

SOURCE = "Codex token_count (last request)"


class _Scan:
    def __init__(self):
        self.tokens = None
        self.window = None
        self.model = None
        self.events = 0

    def visit(self, line: bytes) -> bool:
        if self.tokens is None:
            if b"token_count" not in line:
                return False
            try:
                event = json.loads(line)
            except (ValueError, RecursionError):
                return False
            payload = event.get("payload") if isinstance(event, dict) else None
            if not isinstance(payload, dict) or event.get("type") != "event_msg" \
                    or payload.get("type") != "token_count":
                return False
            self.events += 1
            info = payload.get("info")
            last = info.get("last_token_usage") if isinstance(info, dict) else None
            value = last.get("input_tokens") if isinstance(last, dict) else None
            if not measure.is_count(value) or value == 0:
                return False                # null info and unreadable counts are skipped
            self.tokens = value
            window = info.get("model_context_window")
            self.window = window if measure.is_count(window) and window > 0 else None
            return False                    # keep going for the model name, below
        if b"turn_context" not in line:
            return False
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            return False
        payload = event.get("payload") if isinstance(event, dict) else None
        if isinstance(event, dict) and event.get("type") == "turn_context" and isinstance(payload, dict):
            model = payload.get("model")
            self.model = model if isinstance(model, str) and model else None
            return True
        return False


def _named(payload: dict) -> list:
    """The rollout paths the payload names itself, in order."""
    found = []
    for key in ("rollout_path", "transcript_path"):
        value = payload.get(key)
        if isinstance(value, str) and value and value not in found:
            found.append(value)
    return found


def _lookup_rollout(payload: dict, environ) -> str | None:
    session_id = payload.get("session_id")
    if not is_safe_id(session_id):
        return None
    home = (environ or {}).get("CODEX_HOME")
    if not home:
        return None                         # the caller names the home; no default is guessed
    suffix = "-%s.jsonl" % session_id
    sessions = Path(home) / "sessions"
    try:
        found = sorted(p for p in sessions.glob("*/*/*/rollout-*" + suffix) if p.is_file())
    except OSError:
        return None
    return str(found[-1]) if found else None


def _candidates(payload: dict, environ) -> list:
    """Named paths first; the session lookup is the fallback when none of them gives a figure."""
    paths = _named(payload)
    looked_up = _lookup_rollout(payload, environ)
    if looked_up is not None and looked_up not in paths:
        paths.append(looked_up)
    return paths


def _reading_of(path: str) -> Reading:
    scan = _Scan()
    try:
        scan_backwards(path, scan.visit)
    except OSError:
        return Reading(None, SOURCE, measure.UNKNOWN, note="no rollout file yet")
    if scan.tokens is not None:
        return Reading(scan.tokens, SOURCE, model=scan.model, window=scan.window)
    if scan.events >= measure.BLIND_AFTER_LINES:
        return Reading(None, SOURCE, measure.BLIND,
                       note="%d token_count events and none with usable usage" % scan.events)
    return Reading(None, SOURCE, measure.UNKNOWN, note="no usable token_count yet")


def read(payload: dict, environ=None) -> Reading:
    paths = _candidates(payload, environ)
    if not paths:
        return Reading(None, SOURCE, measure.UNKNOWN, note="no rollout file found for this session")
    first = None
    for path in paths:
        reading = _reading_of(path)
        if reading.tokens is not None:
            return reading
        first = first or reading            # report the named file's reason, not the fallback's
    return first
