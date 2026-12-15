"""The harness registry: a harness is a reader plugged in by name.

A reader is ``reader(payload, environ) -> Reading``. Adding a harness is one ``register`` call;
nothing in ``decide``, ``config`` or ``evaluate`` names a harness. ``can_block`` says whether
the harness has a confirmed form for refusing a prompt; where it has none, a block level is
reported as a warning instead (never as a refusal nobody has verified).
"""

from __future__ import annotations

import re
from typing import Callable, NamedTuple

NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")


class Harness(NamedTuple):
    name: str
    read: Callable
    can_block: bool = False
    label: str = ""
    top_level_context: bool = False     # also print ``additionalContext`` at the top level


_HARNESSES: dict = {}
_ALIASES: dict = {}
_loaded = False


class UnknownHarness(KeyError):
    pass


def register(name: str, reader: Callable, *, can_block: bool = False, label: str = "",
             aliases=(), top_level_context: bool = False, replace: bool = False) -> Harness:
    """Plug a reader in under ``name``. A name or alias already taken is refused unless ``replace``."""
    if not callable(reader):
        raise TypeError("the reader for %r must be callable" % (name,))
    for each in (name, *aliases):
        if not isinstance(each, str) or not NAME.fullmatch(each):
            raise ValueError("harness name %r must match %s" % (each, NAME.pattern))
        if not replace and (each in _HARNESSES or each in _ALIASES):
            raise ValueError("harness name %r is already registered" % each)
    harness = Harness(name, reader, bool(can_block), label or name, bool(top_level_context))
    _HARNESSES[name] = harness
    for each in aliases:
        _ALIASES[each] = name
    return harness


def unregister(name: str) -> None:
    _HARNESSES.pop(name, None)
    for alias in [a for a, target in _ALIASES.items() if target == name]:
        del _ALIASES[alias]


def _builtins() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    from . import claude, codex, copilot
    register("claude-code", claude.read, can_block=True, label="Claude Code", aliases=("claude",))
    register("codex", codex.read, can_block=True, label="Codex")
    register("copilot", copilot.read, label="Copilot", top_level_context=True)


def canonical(name) -> str:
    _builtins()
    if isinstance(name, str) and name in _ALIASES:
        return _ALIASES[name]
    return name


def get(name) -> Harness:
    _builtins()
    found = _HARNESSES.get(canonical(name))
    if found is None:
        raise UnknownHarness("no harness named %r (registered: %s)" % (name, ", ".join(names()) or "none"))
    return found


def names() -> list:
    _builtins()
    return sorted(_HARNESSES)
