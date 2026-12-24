"""A context-fill guard for long coding-agent sessions.

``evaluate(payload, harness, config_dir)`` reads the latest context figure of a session from
the harness's own record, compares it with absolute token settings and answers ``Result``.
It warns early, never blocks unless block is switched on, and says so when it cannot read a
figure. Python standard library only. See ``config`` for the settings and how they resolve,
``registry`` for adding a harness.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

from . import config, decide, ids, measure, registry, respond, state
from .config import ConfigError
from .decide import ACTIONS, BLIND, BLOCK, CONFIG, NONE, WARN
from .ids import session_key
from .measure import Reading
from .registry import register

__all__ = ["evaluate", "Result", "Reading", "ConfigError", "register", "registry", "config", "respond",
           "ACTIONS", "NONE", "WARN", "BLOCK", "BLIND", "CONFIG", "session_key"]

#: All that the hook says of a refused project file, whatever the fault: no text of the project.
PROJECT_REFUSED = ("[fillguard] project settings refused: .kumite/fillguard.json of the project was refused and "
                   "does not count, and the config command shows why.")

_CAMEL = {"sessionId": "session_id", "agentId": "agent_id", "transcriptPath": "transcript_path",
          "hookEventName": "hook_event_name", "rolloutPath": "rollout_path"}


@dataclass(frozen=True)
class Result:
    action: str
    text: str | None
    figure: int | None
    source: str
    key: str
    harness: str
    model: str | None = None


def _normalize(payload: dict) -> dict:
    out = dict(payload)
    for camel, snake in _CAMEL.items():
        if camel in out and snake not in out:
            out[snake] = out[camel]
    return out


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:16]


# The path each reader reads first, in its own order. The session key uses the same one.
_READ_FIRST = {"claude-code": ("transcript_path",),
               "codex": ("rollout_path", "transcript_path"),
               "copilot": ("copilot_events", "events_path")}


_PATH_NAMES = ("transcript_path", "rollout_path", "copilot_events", "events_path")
# Every spelling of those keys in the raw payload: _normalize keeps only one of two spellings.
_RAW_PATH_NAMES = _PATH_NAMES + tuple(c for c, s in _CAMEL.items() if s in _PATH_NAMES)


def _can_name(value) -> bool:
    """True if a payload value can be a session identity: a non-empty string that is an absolute
    path (os.path.isabs) with no NUL and, on Windows, a non-empty drive (os.path.splitdrive), so
    ``\\rollout.jsonl`` does not count. It does not check that the file exists."""
    if not isinstance(value, str) or not value or "\0" in value or not os.path.isabs(value):
        return False
    return os.name != "nt" or bool(os.path.splitdrive(value)[0])


def _identity(payload: dict, harness: str):
    """What names the session: its id, else a path (hashed whole).

    For a harness in ``_READ_FIRST`` the path is the first one its reader reads; it counts only if
    ``_can_name`` accepts it, else the answer is None. For any other harness it is the first path
    among ``_PATH_NAMES`` that ``_can_name`` accepts. If nothing names the session the answer is
    None and the call keeps no state: the empty key is never shared."""
    sid = payload.get("session_id")
    if isinstance(sid, str) and sid:
        return sid
    names = _READ_FIRST.get(harness)
    for name in names or _PATH_NAMES:
        value = payload.get(name)
        if names is None:
            if _can_name(value):
                return value
        elif isinstance(value, str) and value:
            return value if _can_name(value) else None
    return None


def _decide(reading, settings, saved: dict, *, harness, event_name, fields: dict):
    """``decide.decide`` for the limit in use, which never changes what the user's own settings give.

    The own settings are followed with an anchor of their own. From their warning limit on (every block lies
    above it) the answer is theirs alone; a limit of the project file only adds notices below it. These count from
    ``anchor``, the last warning of either kind: no block and no fall moves it, and only a figure below the floor
    clears it."""
    own = settings.own
    followed = {"anchor": saved["own_anchor"], "blind": saved["blind"]}
    action, text = decide.decide(reading, own, followed, harness=harness, event_name=event_name, fields=fields)
    saved["own_anchor"], saved["blind"] = followed["anchor"], followed["blind"]
    if reading.kind != measure.OK:
        return action, text
    if reading.tokens >= own["warn_tokens"]:
        if action == WARN:                  # an anchor that followed a fall or a block is no warning
            saved["anchor"] = followed["anchor"]
    elif reading.tokens < config.PROJECT_WARN_FLOOR:
        saved["anchor"] = None
    elif settings is not own:
        counted = {"anchor": saved["anchor"], "blind": saved["blind"]}
        action, text = decide.decide(reading, settings, counted, harness=harness, event_name=event_name, fields=fields)
        if action != NONE:                  # what a fall does to the count is for the user's own rhythm alone
            saved["anchor"] = counted["anchor"]
    return action, text


def evaluate(payload: dict, harness: str, config_dir=None, *, state_dir=None, user_file=None,
             environ=None, event_name=None, keep_state: bool = True) -> Result:
    """The guard's answer for one hook call.

    ``keep_state=False`` keeps no state at all, even with a ``config_dir`` or a ``state_dir``; a payload
    that names no session (no id, no usable absolute path) keeps none either, and a payload with a NUL
    in any session path gets no warning, keeps no state and is not read. ``harness`` names a registered reader; ``config_dir`` holds the project file
    ``fillguard.json``, which can only lower the warning limit and whose refusal is told in the fixed
    words of ``PROJECT_REFUSED``. Its limit counts only while the state of the session can be read and
    written, or the guard would repeat its warning; ``state_dir`` holds the per-session state (default ``<config_dir>/state``,
    and with neither the state is not kept). ``user_file`` is the optional settings file of the user,
    with every setting; a relative path is refused when it is the one that ``KUMITE_USER_CONFIG`` holds.
    ``environ`` is the environment mapping for ``FILLGUARD_*``, that variable and the harness's own home folder; it defaults to empty, so the library never reads the real one.
    Raises ``registry.UnknownHarness`` for a name nobody registered; never ``ConfigError``.
    """
    entry = registry.get(harness)
    raw = payload if isinstance(payload, dict) else {}
    payload = _normalize(raw)
    event = event_name or payload.get("hook_event_name")
    identity = _identity(payload, entry.name)
    key = session_key(identity)
    if identity is None:
        keep_state = False                  # nothing names this session: no state, never the shared empty key
    quiet = Result(NONE, None, None, "", key, entry.name)
    if any(isinstance(raw.get(n), str) and "\0" in raw[n] for n in _RAW_PATH_NAMES):
        return quiet                        # a path with a NUL: no warning, no state, the reader is not called
    if payload.get("agent_id"):
        return quiet                        # a subagent's tool call is not the session's context
    try:
        if config.env_off(environ):
            return quiet                    # the switch wins over everything and reads nothing
    except ConfigError:
        pass                                # a malformed switch is reported below
    if not keep_state:
        state_dir = None                    # keeps no state at all, whatever state_dir says
    elif state_dir is None and config_dir is not None:
        state_dir = Path(config_dir) / "state"
    reading = entry.read(payload, environ)
    model = reading.model or (payload["model"] if isinstance(payload.get("model"), str) else None)
    before, known = state.load(state_dir, key)
    session = state.read_snooze(state_dir, key) if state_dir is not None else None
    settled = config.settle(entry.name, model, user_file, config_dir, environ, session)
    settings = settled.settings if known else settled.settings.own

    def answer(settings):
        """(action, text, the state after it) with these settings."""
        package, saved = __package__ or "fillguard", dict(before)
        command = decide.snooze_command(package, state_dir, key, "--off")
        extend = decide.snooze_command(package, state_dir, key, "--extend", str(settings["snooze_extend_tokens"]))
        if not keep_state:
            command = extend = "(not possible: the guard keeps no state here; set FILLGUARD_OFF=1 to silence it)"
        fields = decide.fields_for(reading, settings, entry, command, extend)
        problem = None if settled.problem is None else str(settled.problem)
        action, text = NONE, None
        news = problem is not None and saved["config"] != _digest(problem)
        saved["config"] = None if problem is None else _digest(problem)     # once fixed, a later breakage is news again
        due = dict(saved)
        if settings["enabled"]:
            action, text = _decide(reading, settings, due, harness=entry, event_name=event, fields=fields)
        if news:
            told = "[fillguard] " + config.refusal(" ".join(problem.split())[:500], settled.in_force)
            # it comes before a warning, which then waits for the next call, but it never costs a block
            action, text = (BLOCK, "%s\n%s" % (told, text)) if action == BLOCK else (CONFIG, told)
        if action != CONFIG:
            saved = due
        if settled.fault is not None and settings["enabled"] and not saved["project"]:
            saved["project"] = True         # once per session, and beside what else is due, never instead of it
            action, text = (CONFIG, PROJECT_REFUSED) if text is None else \
                (action, "%s\n%s" % (PROJECT_REFUSED, text))
        return action, text, saved

    action, text, saved = answer(settings)
    if saved != before and state_dir is not None:
        try:
            state.save(state_dir, key, saved)
        except OSError:                     # no state means a repeat notice, never a failed hook
            action, text, _ = answer(settings.own)          # and no limit of the project, which could repeat it
    return Result(action, text, reading.tokens, reading.source, key, entry.name, model)
