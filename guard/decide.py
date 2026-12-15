"""The decision: none, warn or block, from one figure, the settings and the session's state.

* A figure below ``warn_tokens`` clears the session's anchor, so a fall (after a reset or a
  compaction) re-arms the warning.
* At or above it, the first figure notifies and becomes the anchor; the next notice comes only
  after ``renotice_tokens`` more tokens. A fall of more than ``reset_margin_tokens`` that stays
  above the warn point re-anchors without a notice.
* ``block`` happens only on a prompt event, only when block is on and ``block_tokens`` is set,
  only for a harness that has a confirmed block form, and on every such prompt (it is a refusal,
  not a notice). Without that form the same figure is a warning.
"""

from __future__ import annotations

import shlex
import sys

from . import measure
from .measure import Reading

NONE, WARN, BLOCK, BLIND, CONFIG = "none", "warn", "block", "blind", "config"
ACTIONS = (NONE, WARN, BLOCK, BLIND, CONFIG)
_PROMPT_EVENTS = ("userpromptsubmit", "userpromptsubmitted")


def is_prompt_event(name) -> bool:
    return isinstance(name, str) and name.replace("_", "").lower() in _PROMPT_EVENTS


def snooze_command(package: str, state_dir, key: str, *flags: str) -> str:
    """The exact command that changes one session's snooze. Built from the hash key only."""
    parts = [sys.executable or "python3", "-m", package, "snooze", "--key", key]
    if state_dir is not None:
        parts += ["--state-dir", str(state_dir)]
    return " ".join(shlex.quote(part) for part in parts + list(flags))


def render(template: str, **fields) -> str:
    return template.format_map({name: str(value) for name, value in fields.items()})


def fields_for(reading: Reading, settings, harness, command: str, extend_command: str) -> dict:
    window = settings["window_tokens"] or reading.window
    block = settings["block_tokens"]
    return {
        "figure": "{:,}".format(reading.tokens) if reading.tokens is not None else "unknown",
        "source": reading.source,
        "harness": harness.name,
        "model": reading.model or "unknown",
        "warn_tokens": "{:,}".format(settings["warn_tokens"]),
        "block_tokens": "{:,}".format(block) if block is not None else "not set",
        "window": "{:,}".format(window) if window else "not stated",
        "command": command,
        "extend_command": extend_command,
        "note": reading.note or "no reason given",
    }


def decide(reading: Reading, settings, state: dict, *, harness, event_name, fields: dict):
    """``(action, text)``; ``state`` is updated in place."""
    if reading.kind in (measure.BLIND, measure.UNSUPPORTED):
        if state.get("blind"):
            return NONE, None
        state["blind"] = True
        return BLIND, render(settings["blind_text"], **fields)
    if reading.kind != measure.OK:
        return NONE, None                   # unknown: silent, and the state is not touched
    fill = reading.tokens
    warn = settings["warn_tokens"]
    if fill < warn:
        state["anchor"] = None
        return NONE, None
    block = settings["block_tokens"] if settings.block_active else None
    blocks_here = block is not None and fill >= block
    if blocks_here and harness.can_block and is_prompt_event(event_name):
        state["anchor"] = fill
        return BLOCK, render(settings["block_text"], **fields)
    anchor = state.get("anchor")
    if anchor is not None and fill < anchor - settings["reset_margin_tokens"]:
        state["anchor"] = fill              # fell a long way, still above the warn point
        return NONE, None
    if anchor is None or fill >= anchor + settings["renotice_tokens"]:
        state["anchor"] = fill
        if settings["warn_action"] == "none":
            return NONE, None
        text = render(settings["warn_text"], **fields)
        if blocks_here and not harness.can_block:
            text += (" (block_tokens=%s is set, but %s has no confirmed way to refuse a prompt, "
                     "so this is a warning)" % (fields["block_tokens"], harness.label))
        return WARN, text
    return NONE, None
