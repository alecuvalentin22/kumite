"""Settings: every number and switch is a setting, resolved from layers and scopes.

Resolution order, lowest to highest (a later step overrides an earlier one, key by key):

  1. built-in defaults
  2. the user file, scope by scope in this order: ``settings`` (all harnesses), ``harnesses.<name>``,
     ``models.<id, glob or alias>``, ``harness_models.<name>.<id, glob or alias>``
  3. the environment overrides (``FILLGUARD_OFF``, ``FILLGUARD_WARN_TOKENS``,
     ``FILLGUARD_BLOCK_TOKENS``)
  4. the session (the ``snooze`` command): ``--off`` and ``--extend``

These are the user's own settings. They are resolved and checked without the project file.

The project file comes with the repository. It may hold only ``warn_tokens`` (``PROJECT_KEYS``), in the
same scopes, and can only lower the limit: its value, taken as at least ``PROJECT_WARN_FLOOR``, counts
where it is below the one of steps 1 and 2; steps 3 and 4 then apply as they do without it. Any fault in
it refuses that whole file (``load_project``) and changes nothing else.

The most specific scope wins. Inside a ``models`` table an exact id beats a glob or alias, and a glob with more literal
characters beats one with fewer. An unknown key, a value out of range and a ``warn_tokens`` that
is not below ``block_tokens`` are refused with the file, scope and key named. Nothing is dropped
silently.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import stat
import string
from pathlib import Path
from typing import NamedTuple

from . import registry

FILE_NAME = "fillguard.json"
MAX_FILE_BYTES = 256 * 1024
MAX_PROJECT_BYTES = 16 * 1024               # so that matching its globs stays far below the hook's time limit
LAYER_BUILTIN, LAYER_USER, LAYER_PROJECT, LAYER_ENV, LAYER_SESSION = (
    "built-in", "user file", "project file", "env", "session")

DEFAULT_WARN_TEXT = ("[fillguard] context at {figure} tokens ({source}). Consider finishing the step "
                     "and starting a fresh session. Silence for this session: {command}")
DEFAULT_BLOCK_TEXT = ("[fillguard] context at {figure} tokens ({source}). This prompt is blocked "
                      "because block_tokens={block_tokens} is set. Start a fresh session, or lift "
                      "the block for this session: {command}")
DEFAULT_BLIND_TEXT = ("[fillguard] no fill reading for {harness}: {note}. The guard cannot warn "
                      "in this session.")
PLACEHOLDERS = frozenset({"figure", "source", "harness", "model", "warn_tokens", "block_tokens",
                          "window", "command", "extend_command", "note"})


class Spec(NamedTuple):
    kind: str                   # bool, bool?, int, int?, choice, text
    default: object
    low: int = 0
    high: int = 0
    choices: tuple = ()


SPECS = {
    "enabled": Spec("bool", True),
    "warn_tokens": Spec("int", 100_000, 1_000, 10_000_000),
    "renotice_tokens": Spec("int", 25_000, 1_000, 10_000_000),
    "reset_margin_tokens": Spec("int", 20_000, 0, 10_000_000),
    "block_tokens": Spec("int?", None, 1_000, 10_000_000),
    "block": Spec("bool?", None),
    "window_tokens": Spec("int?", None, 1_000, 100_000_000),
    "snooze_extend_tokens": Spec("int", 50_000, 1_000, 10_000_000),
    "warn_action": Spec("choice", "warn", choices=("warn", "none")),
    "warn_text": Spec("text", DEFAULT_WARN_TEXT),
    "block_text": Spec("text", DEFAULT_BLOCK_TEXT),
    "blind_text": Spec("text", DEFAULT_BLIND_TEXT),
}
PROJECT_KEYS = ("warn_tokens",)             # all that a scope of the project file may hold
PROJECT_WARN_FLOOR = 50_000                 # a lower limit of the project file counts as this one
TOP_KEYS = ("version", "settings", "aliases", "harnesses", "models", "harness_models")
_WILDCARD = re.compile(r"[*?\[]")
_TRUTHY, _FALSY = ("1", "true", "yes", "on"), ("0", "false", "no", "off", "")


class ConfigError(ValueError):
    """A refused setting. ``where`` names the layer and scope, ``key`` the setting."""

    def __init__(self, problem: str, *, where: str = "", key: str = ""):
        self.problem, self.where, self.key = problem, where, key
        prefix = ": ".join(part for part in (where, ("key %s" % key) if key else "") if part)
        super().__init__("%s: %s" % (prefix, problem) if prefix else problem)


class Layer(NamedTuple):
    name: str                   # "user file" or "project file"
    path: str
    settings: dict
    aliases: dict
    harnesses: dict
    models: dict
    harness_models: dict


class Settings:
    """Resolved values and where each came from.

    ``own`` holds the settings without the project file; every block depends on those alone.
    ``without_effect`` tells of a limit of the project file that does not count: value, from, why."""

    def __init__(self, values: dict, origins: dict, own: Settings | None = None, without_effect: dict | None = None):
        self.values, self.origins = values, origins
        self.own = self if own is None else own
        self.without_effect = without_effect

    def __getitem__(self, key):
        return self.values[key]

    @property
    def block_active(self) -> bool:
        return self.values["block_tokens"] is not None and self.values["block"] is not False

    def describe(self) -> list:
        return [(key, self.values[key], self.origins[key]) for key in SPECS]


def defaults() -> Settings:
    return Settings({key: spec.default for key, spec in SPECS.items()},
                    {key: LAYER_BUILTIN for key in SPECS})


# -- one value ---------------------------------------------------------------

def check_value(key: str, value, where: str):
    spec = SPECS.get(key)
    if spec is None:
        raise ConfigError("unknown setting; known settings: %s" % ", ".join(SPECS), where=where, key=key)
    kind = spec.kind
    if value is None and kind.endswith("?"):
        return None
    if kind.startswith("bool"):
        if not isinstance(value, bool):
            raise ConfigError("must be true or false%s, got %r" % (" or null" if kind.endswith("?") else "", value),
                              where=where, key=key)
        return value
    if kind.startswith("int"):
        if isinstance(value, bool) or not isinstance(value, int) or not spec.low <= value <= spec.high:
            raise ConfigError("must be an integer from %d to %d%s, got %r"
                              % (spec.low, spec.high, " or null" if kind.endswith("?") else "", value),
                              where=where, key=key)
        return value
    if kind == "choice":
        if value not in spec.choices:
            raise ConfigError("must be one of %s, got %r" % (", ".join(spec.choices), value), where=where, key=key)
        return value
    if not isinstance(value, str) or not value.strip() or len(value) > 1000:
        raise ConfigError("must be a non-empty text of at most 1000 characters", where=where, key=key)
    _check_template(key, value, where)
    return value


def _check_template(key: str, text: str, where: str) -> None:
    try:
        parsed = list(string.Formatter().parse(text))
    except ValueError as exc:
        raise ConfigError("not a valid template (%s)" % exc, where=where, key=key) from None
    for _literal, field, spec, conversion in parsed:
        if field is None:
            continue
        if field not in PLACEHOLDERS or spec or conversion:
            raise ConfigError("placeholder {%s} is not allowed (plain names only: %s)"
                              % (field, ", ".join(sorted(PLACEHOLDERS))), where=where, key=key)


def check_group(values, where: str, allowed=tuple(SPECS)) -> dict:
    """A table of settings: every key known and allowed, every value in range, the pair consistent."""
    if not isinstance(values, dict):
        raise ConfigError("must be a table of settings", where=where)
    for key in values:
        if key in SPECS and key not in allowed:
            raise ConfigError("does not count in this file, which may set only %s; set it in the user file"
                              % ", ".join(allowed), where=where, key=key)
    out = {key: check_value(key, value, where) for key, value in values.items()}
    warn, block = out.get("warn_tokens"), out.get("block_tokens")
    if warn is not None and block is not None and warn >= block:
        raise ConfigError("warn_tokens=%d must be below block_tokens=%d" % (warn, block),
                          where=where, key="block_tokens")
    if out.get("block") is True and "block_tokens" in out and block is None:
        raise ConfigError("block is true but block_tokens is null", where=where, key="block")
    return out


# -- files -------------------------------------------------------------------

def _no_duplicates(pairs):
    seen = {}
    for key, value in pairs:
        if key in seen:
            raise ConfigError("the key %r appears twice" % key)
        seen[key] = value
    return seen


def load_file(path, name: str):
    """The validated layer in ``path``, or ``None`` when the file does not exist.

    Only a missing file counts as not there. Something else than a file in its place is a fault in
    the project file and no layer for the user file."""
    if path is None:
        return None
    path = Path(path)
    where = "%s (%s)" % (name, path)
    limit = MAX_PROJECT_BYTES if name == LAYER_PROJECT else MAX_FILE_BYTES
    raw = None
    try:
        if stat.S_ISREG(os.stat(path).st_mode):
            with open(path, "rb") as handle:
                raw = handle.read(limit + 1)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except ValueError:
        return None                         # a path that no file can have (a NUL in it)
    except OSError as exc:
        raise ConfigError("cannot be read (%s)" % exc.__class__.__name__, where=where) from None
    if raw is None:
        if name == LAYER_PROJECT:
            raise ConfigError("is not a file", where=where)
        return None
    if len(raw) > limit:
        raise ConfigError("is larger than %d bytes" % limit, where=where)
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_no_duplicates)
    except ConfigError as exc:
        raise ConfigError(exc.problem, where=where) from None
    except (ValueError, RecursionError):
        raise ConfigError("is not valid JSON", where=where) from None
    return parse_layer(data, name, str(path))


def parse_layer(data, name: str, path: str = "") -> Layer:
    where = "%s (%s)" % (name, path) if path else name
    if not isinstance(data, dict):
        raise ConfigError("must hold one JSON object", where=where)
    for key in data:
        if key not in TOP_KEYS:
            raise ConfigError("unknown top-level key %r; known: %s" % (key, ", ".join(TOP_KEYS)), where=where)
    if "version" in data and data["version"] != 1:
        raise ConfigError("version must be 1, got %r" % (data["version"],), where=where)
    allowed = PROJECT_KEYS if name == LAYER_PROJECT else tuple(SPECS)
    settings = check_group(data.get("settings", {}), "%s: settings" % where, allowed)
    aliases = data.get("aliases", {})
    if not isinstance(aliases, dict) or not all(
            isinstance(k, str) and k and not _WILDCARD.search(k) and isinstance(v, str) and v
            for k, v in aliases.items()):
        raise ConfigError("must map an alias name (no wildcard) to a model id or glob", where="%s: aliases" % where)
    harnesses = _table(data.get("harnesses", {}), "harnesses", where, allowed)
    models = _table(data.get("models", {}), "models", where, allowed)
    harness_models = data.get("harness_models", {})
    if not isinstance(harness_models, dict):
        raise ConfigError("must map a harness name to a table of models", where="%s: harness_models" % where)
    nested = {}
    for harness, table in harness_models.items():
        _check_harness_name(harness, "%s: harness_models" % where)
        nested[harness] = _table(table, "harness_models.%s" % harness, where, allowed)
    if name == LAYER_PROJECT:
        _check_globs([*aliases.values(), *models, *(key for table in nested.values() for key in table)], where)
    return Layer(name, path, settings, dict(aliases), harnesses, models, nested)


def _check_globs(names, where: str) -> None:
    """Refuse a glob that this Python cannot compile: matching it would stop the whole guard."""
    for name in names:
        try:
            _WILDCARD.search(name) and fnmatch.fnmatchcase("", name)
        except re.error as exc:
            raise ConfigError("the glob %r is not valid (%s)" % (name, exc), where=where) from None


def _check_harness_name(name, where: str) -> None:
    if not isinstance(name, str) or not registry.NAME.fullmatch(name):
        raise ConfigError("harness name %r must match %s" % (name, registry.NAME.pattern), where=where)


def _table(table, label: str, where: str, allowed) -> dict:
    if not isinstance(table, dict):
        raise ConfigError("must be a table", where="%s: %s" % (where, label))
    out = {}
    for key, values in table.items():
        scope = "%s: %s.%s" % (where, label, key)
        if label == "harnesses":
            _check_harness_name(key, scope)
        elif not isinstance(key, str) or not key.strip() or len(key) > 200 \
                or any(ord(c) < 32 for c in key):
            raise ConfigError("a model key must be a non-empty text without control characters", where=scope)
        out[key] = check_group(values, scope, allowed)
    return out


# -- environment and resolution ------------------------------------------------

def env_off(environ) -> bool:
    """True when ``FILLGUARD_OFF`` switches the guard off. Reads that one variable only."""
    environ = {} if environ is None else environ
    off = environ.get("FILLGUARD_OFF")
    if off is None:
        return False
    word = off.strip().lower()
    if word in _TRUTHY:
        return True
    if word not in _FALSY:
        raise ConfigError("must be 1 or 0, got %r" % off, where="env", key="FILLGUARD_OFF")
    return False


def env_overrides(environ) -> dict:
    """``{key: (value, origin)}`` from the ``FILLGUARD_*`` variables; a bad value is refused."""
    environ = {} if environ is None else environ
    found = {}
    off = environ.get("FILLGUARD_OFF")
    if off is not None:
        word = off.strip().lower()
        if word in _TRUTHY:
            found["enabled"] = (False, "env FILLGUARD_OFF")
        elif word not in _FALSY:
            raise ConfigError("must be 1 or 0, got %r" % off, where="env", key="FILLGUARD_OFF")
    for name, key in (("FILLGUARD_WARN_TOKENS", "warn_tokens"), ("FILLGUARD_BLOCK_TOKENS", "block_tokens")):
        raw = environ.get(name)
        if raw is None or (raw.strip() == "" and key == "block_tokens"):
            continue
        if not re.fullmatch(r"[0-9]{1,12}", raw.strip()):
            raise ConfigError("must be a whole number, got %r" % raw, where="env", key=name)
        found[key] = (check_value(key, int(raw.strip()), "env %s" % name), "env %s" % name)
    return found


def has_wildcard(text: str) -> bool:
    return _WILDCARD.search(text) is not None


def _specificity(key: str) -> int:
    return len(_WILDCARD.sub("", key))


def _matches(model, key: str, aliases: dict) -> int | None:
    """The rank of ``key`` for ``model`` (higher is more specific), or ``None``."""
    if not isinstance(model, str):
        return None
    if key == model:
        return 10_000
    target = aliases.get(key, key)
    if target == model:
        return 5_000
    if _WILDCARD.search(target) and fnmatch.fnmatchcase(model, target):
        return _specificity(target)
    return None


def _in_order(table: dict, model, aliases: dict) -> list:
    ranked = [(rank, key) for key in table if (rank := _matches(model, key, aliases)) is not None]
    return [key for _rank, key in sorted(ranked)]


def _groups(layer: Layer, harness: str, model, aliases: dict) -> list:
    """``(settings, origin)`` of each scope of ``layer`` that fits, the most specific one last."""
    found = [(layer.settings, "%s: settings" % layer.name)]
    if harness in layer.harnesses:
        found.append((layer.harnesses[harness], "%s: harnesses.%s" % (layer.name, harness)))
    for key in _in_order(layer.models, model, aliases):
        found.append((layer.models[key], "%s: models.%s" % (layer.name, key)))
    table = layer.harness_models.get(harness, {})
    for key in _in_order(table, model, aliases):
        found.append((table[key], "%s: harness_models.%s.%s" % (layer.name, harness, key)))
    return found


def resolve(harness: str, model, layers=(), environ=None, session=None) -> Settings:
    """The settings for ``harness`` and ``model`` (``None`` when unknown), with their origins.

    A ``ConfigError`` is about the user's own settings; a project layer in ``layers`` never causes one."""
    values = {key: spec.default for key, spec in SPECS.items()}
    origins = {key: LAYER_BUILTIN for key in SPECS}
    aliases, project = {}, None
    for layer in layers:
        if layer is None:
            continue
        if layer.name == LAYER_PROJECT:
            project = layer
            continue
        aliases.update(layer.aliases)
        for group, origin in _groups(layer, harness, model, aliases):
            for key, value in group.items():
                values[key], origins[key] = value, origin
    overrides = env_overrides(environ)
    for key, (value, origin) in overrides.items():
        values[key], origins[key] = value, origin
    warn, block = values["warn_tokens"], values["block_tokens"]
    if block is not None and warn >= block:
        raise ConfigError("warn_tokens=%d (%s) must be below block_tokens=%d (%s)"
                          % (warn, origins["warn_tokens"], block, origins["block_tokens"]),
                          where=origins["block_tokens"], key="block_tokens")
    if values["block"] is True and block is None:
        raise ConfigError("block is true (%s) but block_tokens is not set" % origins["block"],
                          where=origins["block"], key="block")
    settings = Settings(values, origins)
    if project is not None:
        groups = _groups(project, harness, model, {**aliases, **project.aliases})
        settings = _lowered(settings, groups, "warn_tokens" in overrides)
    return apply_session(settings, session)


def _lowered(own: Settings, groups: list, from_env: bool) -> Settings:
    """``own`` with the limit of the project file where that is the lower one; nothing else changes."""
    limits = [(group["warn_tokens"], origin) for group, origin in groups if "warn_tokens" in group]
    if not limits:
        return own
    value, origin = limits[-1]
    counted, note = value, ""
    if value < PROJECT_WARN_FLOOR:
        counted, note = PROJECT_WARN_FLOOR, "counts as %d" % PROJECT_WARN_FLOOR
    why = "%s is set" % own.origins["warn_tokens"] if from_env else \
        "it is not below %d (%s)" % (own["warn_tokens"], own.origins["warn_tokens"])
    if from_env or counted >= own["warn_tokens"]:
        return Settings(own.values, own.origins, None, {
            "value": value, "from": origin, "why": "%s; %s" % (note, why) if note else why})
    return Settings(dict(own.values, warn_tokens=counted),
                    dict(own.origins, warn_tokens="%s, %s" % (origin, note) if note else origin), own)


def apply_session(settings: Settings, session) -> Settings:
    """The per-session overrides of the ``snooze`` command, applied last."""
    if not session:
        return settings
    own = None if settings.own is settings else apply_session(settings.own, session)
    values, origins = dict(settings.values), dict(settings.origins)
    if session.get("off") is True:
        values["enabled"], origins["enabled"] = False, "session: snooze --off"
    extend = session.get("extend")
    if isinstance(extend, int) and not isinstance(extend, bool) and extend > 0:
        for key in ("warn_tokens", "block_tokens"):
            if values[key] is not None:
                values[key] += extend
                origins[key] = "%s, session: extended by %d" % (origins[key], extend)
    return Settings(values, origins, own, settings.without_effect)


def load_project(config_dir):
    """``(layer, fault)`` for the project file ``<config_dir>/fillguard.json``; one of them is ``None``,
    both when there is no file.

    It never raises: whatever is wrong with that file, the user's own settings count. The fault quotes the
    file, so only the ``config`` command, which the user runs by hand, may print it."""
    try:
        return (load_file(Path(config_dir) / FILE_NAME, LAYER_PROJECT) if config_dir else None), None
    except ConfigError as exc:
        return None, exc
    except Exception as exc:  # noqa: BLE001 - an error nobody foresaw refuses the file too
        return None, ConfigError("cannot be used (%s)" % exc.__class__.__name__, where=LAYER_PROJECT)
