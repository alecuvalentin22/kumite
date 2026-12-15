"""The hook output for a decision: what a harness is told, as a JSON-able dict (or ``None``)."""

from __future__ import annotations

from . import decide, registry


def hook_output(result, event_name=None):
    """``None`` for no action; ``decision: block`` for a block; else ``additionalContext``."""
    if result.action == decide.NONE or not result.text:
        return None
    if result.action == decide.BLOCK:
        return {"decision": "block", "reason": result.text}
    out = {"hookSpecificOutput": {"hookEventName": event_name or "UserPromptSubmit",
                                  "additionalContext": result.text}}
    try:
        top = registry.get(result.harness).top_level_context
    except KeyError:
        top = False
    if top:
        out["additionalContext"] = result.text
    return out
