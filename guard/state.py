"""Per-session state and the per-session snooze, as small files in one state folder.

The file name is ``fillguard-<key>.json`` where ``key`` is ``ids.session_key``: a session id
never becomes a path. The hook writes the state file; the ``snooze`` command writes its own
file next to it, so the two never overwrite each other. Writes are atomic (a temp file in the
same folder, then ``os.replace``); there is no lock: two hooks racing may both notify once.
A file that cannot be read is an empty state, and ``load`` says so.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

from . import measure
from .ids import KEY

PREFIX = "fillguard-"
MAX_AGE_SECONDS = 30 * 24 * 3600
_PRUNE_LIMIT = 200
EXTEND_LOW, EXTEND_HIGH = 1_000, 10_000_000


def _path(state_dir, key: str, suffix: str) -> Path:
    if not KEY.fullmatch(key):
        raise ValueError("a state key is 16 hex digits")
    return Path(state_dir) / ("%s%s%s" % (PREFIX, key, suffix))


def _read(path: Path):
    """The data of a file, ``{}`` when it is not there, ``None`` when it cannot be read or used."""
    try:
        with open(path, "rb") as handle:
            data = json.loads(handle.read(65536).decode("utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _write(path: Path, data: dict) -> None:
    folder = path.parent
    if folder.is_symlink():
        raise OSError("the state folder is a symlink")
    folder.mkdir(parents=True, exist_ok=True)
    fresh = not path.exists()
    handle, name = tempfile.mkstemp(prefix=".tmp-", dir=str(folder))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(data, out, sort_keys=True)
        os.replace(name, path)
    except BaseException:
        try:
            os.unlink(name)
        except OSError:
            pass
        raise
    if fresh:
        _prune(folder)


def _prune(folder: Path) -> None:
    cutoff = time.time() - MAX_AGE_SECONDS
    try:
        for count, entry in enumerate(folder.iterdir()):
            if count >= _PRUNE_LIMIT:
                return
            if entry.name.startswith(PREFIX) and entry.is_file() and entry.stat().st_mtime < cutoff:
                entry.unlink()
    except OSError:
        pass


def load(state_dir, key: str):
    """``(state, known)``: the saved state, cleaned to the fields the guard uses, and whether it can be
    trusted. ``known`` is false without a ``state_dir`` and for a file that cannot be read or holds a bad
    anchor: the guard then cannot tell what it has said already.

    ``own_anchor`` is the anchor that the user's own limits alone would have; in a file of the older form,
    which has no such field, it is ``anchor``. ``config`` marks the last refusal of the user's settings that
    was told; ``project`` that a refused project file was told."""
    raw = _read(_path(state_dir, key, ".json")) if state_dir is not None else None
    known = raw is not None
    raw = raw or {}
    anchor = raw.get("anchor")
    own = raw.get("own_anchor", anchor)
    known = known and all(value is None or measure.is_count(value) for value in (anchor, own))
    return {"anchor": anchor if measure.is_count(anchor) else None,
            "blind": raw.get("blind") is True,
            "config": raw.get("config") if isinstance(raw.get("config"), str) else None,
            "own_anchor": own if measure.is_count(own) else None,
            "project": raw.get("project") is True}, known


def save(state_dir, key: str, state: dict) -> None:
    _write(_path(state_dir, key, ".json"), state)


def read_snooze(state_dir, key: str) -> dict:
    raw = _read(_path(state_dir, key, ".snooze.json")) or {}
    extend = raw.get("extend")
    return {"off": raw.get("off") is True,
            "extend": extend if measure.is_count(extend) and extend > 0 else 0}


def write_snooze(state_dir, key: str, *, off=None, extend=None, clear: bool = False) -> dict:
    """Change this session's snooze: ``off`` silences the guard, ``extend`` raises its limits."""
    path = _path(state_dir, key, ".snooze.json")
    if clear:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        return {"off": False, "extend": 0}
    if extend is not None and (isinstance(extend, bool) or not isinstance(extend, int)
                               or not EXTEND_LOW <= extend <= EXTEND_HIGH):
        raise ValueError("extend must be an integer from %d to %d" % (EXTEND_LOW, EXTEND_HIGH))
    current = read_snooze(state_dir, key)
    if off is not None:
        current["off"] = bool(off)
    if extend is not None:
        current["extend"] = extend
    _write(path, current)
    return current
