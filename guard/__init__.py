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


def _identity(payload: dict, harness: str):
    """What names the session: its id, else the path the reader reads first (hashed whole).

    That path counts only if it is absolute and has no NUL. If it is relative, or nothing names
    the session, the answer is None and the call keeps no state: the empty key is never shared."""
    sid = payload.get("session_id")
    if isinstance(sid, str) and sid:
        return sid
    for name in _READ_FIRST.get(harness, ("transcript_path",)):
        value = payload.get(name)
        if isinstance(value, str) and value:
            return value if os.path.isabs(value) and "\0" not in value else None
    return None


def evaluate(payload: dict, harness: str, config_dir=None, *, state_dir=None, user_file=None,
             environ=None, event_name=None, keep_state: bool = True) -> Result:
    """The guard's answer for one hook call.

    ``keep_state=False`` keeps no state at all, even with a ``config_dir`` or a ``state_dir``; a payload that names no session (no id, no absolute path) keeps none either. ``harness`` names a registered reader; ``config_dir`` holds the project file
    ``fillguard.json``; ``state_dir`` holds the per-session state (default ``<config_dir>/state``,
    and with neither the state is not kept). ``user_file`` is an optional second settings file
    below the project file. ``environ`` is the environment mapping for ``FILLGUARD_*`` and the
    harness's own home folder; it defaults to empty, so the library never reads the real one.
    Raises ``registry.UnknownHarness`` for a name nobody registered; never ``ConfigError``.
    """
    entry = registry.get(harness)
    payload = _normalize(payload if isinstance(payload, dict) else {})
    event = event_name or payload.get("hook_event_name")
    identity = _identity(payload, entry.name)
    key = session_key(identity)
    if identity is None:
        keep_state = False                  # nothing names this session: no state, never the shared empty key
    quiet = Result(NONE, None, None, "", key, entry.name)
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
    saved = state.load(state_dir, key) if state_dir is not None else \
        {"anchor": None, "blind": False, "config": None}
    before = dict(saved)
    session = state.read_snooze(state_dir, key) if state_dir is not None else None
    problem = None
    try:
        settings = config.resolve(entry.name, model, config.load_layers(config_dir, user_file),
                                  environ, session)
    except ConfigError as exc:
        problem = str(exc)
        settings = config.apply_session(config.defaults(), session)
    package = __package__ or "fillguard"
    command = decide.snooze_command(package, state_dir, key, "--off")
    extend = decide.snooze_command(package, state_dir, key, "--extend", str(settings["snooze_extend_tokens"]))
    if not keep_state:
        command = extend = "(not possible: the guard keeps no state here; set FILLGUARD_OFF=1 to silence it)"
    fields = decide.fields_for(reading, settings, entry, command, extend)
    action, text = NONE, None
    if problem is None:
        saved["config"] = None              # fixed: a later breakage is news again
    if problem is not None and saved["config"] != _digest(problem):
        saved["config"] = _digest(problem)
        action, text = CONFIG, "[fillguard] settings refused: %s. Using the built-in defaults until it is fixed." \
            % " ".join(problem.split())[:500]
    elif settings["enabled"]:
        action, text = decide.decide(reading, settings, saved, harness=entry, event_name=event, fields=fields)
    if saved != before and state_dir is not None:
        try:
            state.save(state_dir, key, saved)
        except OSError:
            pass                            # no state means a repeat notice, never a failed hook
    return Result(action, text, reading.tokens, reading.source, key, entry.name, model)
