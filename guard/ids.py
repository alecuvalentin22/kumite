"""Session id checks and the state key. A session id never reaches a path or a command."""

from __future__ import annotations

import hashlib
import re

#: What a session id must look like before it may name a file to look up (a rollout, an events file).
SAFE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
KEY = re.compile(r"[0-9a-f]{16}")


def is_safe_id(value) -> bool:
    return isinstance(value, str) and SAFE_ID.fullmatch(value) is not None and value not in (".", "..")


def session_key(session_id) -> str:
    """``sha256(id)`` first 16 hex digits: the only form of a session id that is stored or printed."""
    text = session_id if isinstance(session_id, str) else ""
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()[:16]
