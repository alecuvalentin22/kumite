"""Settings: every number and switch is a setting, resolved from layers and scopes.

Resolution order, lowest to highest (a later step overrides an earlier one, key by key):

  1. built-in defaults
  2. for each scope in this order: ``settings`` (all harnesses), ``harnesses.<name>``,
     ``models.<id, glob or alias>``, ``harness_models.<name>.<id, glob or alias>``:
       the user file, then the project file
  3. the environment overrides (``FILLGUARD_OFF``, ``FILLGUARD_WARN_TOKENS``,
     ``FILLGUARD_BLOCK_TOKENS``)
  4. the session (the ``snooze`` command): ``--off`` and ``--extend``

So the most specific scope wins, and within one scope the project file wins over the user file.
Inside a ``models`` table an exact id beats a glob or alias, and a glob with more literal
characters beats one with fewer. An unknown key, a value out of range and a ``warn_tokens`` that
is not below ``block_tokens`` are refused with the file, scope and key named. Nothing is dropped
silently.

The project file comes with the repository, which someone else may have written, and what the hook
prints enters the model's context. So the message texts (``TEXT_KEYS``) are refused there, and the
message of an error about that file holds none of its text (see ``ConfigError``).
"""

from __future__ import annotations

import fnmatch
import json
import re
import string
from pathlib import Path
from typing import NamedTuple

from . import registry

FILE_NAME = "fillguard.json"
MAX_FILE_BYTES = 256 * 1024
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
TEXT_KEYS = tuple(key for key, spec in SPECS.items() if spec.kind == "text")   # user file only
TOP_KEYS = ("version", "settings", "aliases", "harnesses", "models", "harness_models")
_TOP_LEVEL = "top level"
_SCOPE_ORDER = ("settings", "harnesses", "models", "harness_models")
_WILDCARD = re.compile(r"[*?\[]")
_TRUTHY, _FALSY = ("1", "true", "yes", "on"), ("0", "false", "no", "off", "")


class ConfigError(ValueError):
    """A refused setting. ``where`` names the layer and scope, ``key`` the setting.

    ``problem`` is the kind of fault in fixed words and never holds text of a file; ``detail`` says the
    same with that text and takes its place in the message. An error about the project file is raised
    again by ``_without_text``: its message has no detail, and ``full`` keeps the first message for the
    ``config`` command, which the user runs by hand.
    """

    def __init__(self, problem: str, *, where: str = "", key: str = "", detail: str = "", full: str = ""):
        self.problem, self.where, self.key, self.detail = problem, where, key, detail
        prefix = ": ".join(part for part in (where, ("key %s" % key) if key else "") if part)
        text = detail or problem
        message = "%s: %s" % (prefix, text) if prefix else text
        self.full = full or message
        super().__init__(message)


def _without_text(exc: ConfigError, where: str) -> ConfigError:
    """``exc`` in fixed words: the place ``where``, the key only if it is a known setting, the problem."""
    return ConfigError(exc.problem, where=where, key=exc.key if exc.key in SPECS else "", full=exc.full)


class Layer(NamedTuple):
    name: str                   # "user file" or "project file"
    path: str
    settings: dict
    aliases: dict
    harnesses: dict
    models: dict
    harness_models: dict


class Settings:
    """Resolved values and where each came from."""

    def __init__(self, values: dict, origins: dict):
        self.values, self.origins = values, origins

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
            problem = "must be true or false%s" % (" or null" if kind.endswith("?") else "")
            raise ConfigError(problem, where=where, key=key, detail="%s, got %r" % (problem, value))
        return value
    if kind.startswith("int"):
        if isinstance(value, bool) or not isinstance(value, int) or not spec.low <= value <= spec.high:
            problem = "must be an integer from %d to %d%s" % (spec.low, spec.high,
                                                              " or null" if kind.endswith("?") else "")
            raise ConfigError(problem, where=where, key=key, detail="%s, got %r" % (problem, value))
        return value
    if kind == "choice":
        if value not in spec.choices:
            problem = "must be one of %s" % ", ".join(spec.choices)
            raise ConfigError(problem, where=where, key=key, detail="%s, got %r" % (problem, value))
        return value
    if not isinstance(value, str) or not value.strip() or len(value) > 1000:
        raise ConfigError("must be a non-empty text of at most 1000 characters", where=where, key=key)
    _check_template(key, value, where)
    return value


def _check_template(key: str, text: str, where: str) -> None:
    try:
        parsed = list(string.Formatter().parse(text))
    except ValueError as exc:
        raise ConfigError("not a valid template", where=where, key=key,
                          detail="not a valid template (%s)" % exc) from None
    for _literal, field, spec, conversion in parsed:
        if field is None:
            continue
        if field not in PLACEHOLDERS or spec or conversion:
            allowed = "is not allowed (plain names only: %s)" % ", ".join(sorted(PLACEHOLDERS))
            raise ConfigError("a placeholder %s" % allowed, where=where, key=key,
                              detail="placeholder {%s} %s" % (field, allowed))


def check_group(values, where: str, texts: bool = True) -> dict:
    """A table of settings: every key known, every value in range, the pair consistent.

    With ``texts=False`` (the project file) a key of ``TEXT_KEYS`` is refused, whatever its value."""
    if not isinstance(values, dict):
        raise ConfigError("must be a table of settings", where=where)
    for key in TEXT_KEYS:
        if key in values and not texts:
            raise ConfigError("%s count only in the user file" % ", ".join(TEXT_KEYS), where=where, key=key)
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
            raise ConfigError("a key appears twice", detail="the key %r appears twice" % key)
        seen[key] = value
    return seen


class _Twice:
    """Stands for a JSON object in which a key appears twice."""

    def __init__(self, error: ConfigError):
        self.error = error


def _mark_duplicates(pairs):
    """As ``_no_duplicates``, but the answer for a bad object is a ``_Twice``, so its place can be told."""
    try:
        return _no_duplicates(pairs)
    except ConfigError as exc:
        return _Twice(exc)


def _refuse_duplicates(data, where: str) -> None:
    """Raise for the first ``_Twice`` in ``data``, with the section that holds it."""
    todo = [(_TOP_LEVEL, data)]
    while todo:                             # no recursion: the file decides how deep it goes
        section, value = todo.pop()
        if isinstance(value, _Twice):
            full = ConfigError(value.error.problem, where=where, detail=value.error.detail)
            raise _without_text(full, "%s: %s" % (where, section))
        if value is data and isinstance(value, dict):
            todo += [(key if key in TOP_KEYS and key != "version" else _TOP_LEVEL, each)
                     for key, each in value.items()]
        elif isinstance(value, (dict, list)):
            todo += [(section, each) for each in (value.values() if isinstance(value, dict) else value)]


def load_file(path, name: str):
    """The validated layer in ``path``, or ``None`` when the file does not exist."""
    if path is None:
        return None
    path = Path(path)
    where = "%s (%s)" % (name, path)
    try:
        if not path.is_file():
            return None
        with open(path, "rb") as handle:
            raw = handle.read(MAX_FILE_BYTES + 1)
    except OSError as exc:
        raise ConfigError("cannot be read (%s)" % exc.__class__.__name__, where=where) from None
    if len(raw) > MAX_FILE_BYTES:
        raise ConfigError("is larger than %d bytes" % MAX_FILE_BYTES, where=where)
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_mark_duplicates if name == LAYER_PROJECT
                          else _no_duplicates)
    except ConfigError as exc:
        raise ConfigError(exc.problem, where=where, detail=exc.detail) from None
    except (ValueError, RecursionError):
        raise ConfigError("is not valid JSON", where=where) from None
    if name == LAYER_PROJECT:
        _refuse_duplicates(data, where)
    return parse_layer(data, name, str(path))


def parse_layer(data, name: str, path: str = "") -> Layer:
    where = _file_place(name, path)
    if name != LAYER_PROJECT:
        return _parse(data, name, path, where, [], True)
    section = [_TOP_LEVEL]
    try:
        return _parse(data, name, path, where, section, False)
    except ConfigError as exc:
        raise _without_text(exc, "%s: %s" % (where, section[-1])) from None


def _file_place(name: str, path: str) -> str:
    return "%s (%s)" % (name, path) if path else name


def _parse(data, name: str, path: str, where: str, section: list, texts: bool) -> Layer:
    """The layer; ``section`` gets the name of each section when its check starts."""
    if not isinstance(data, dict):
        raise ConfigError("must hold one JSON object", where=where)
    for key in data:
        if key not in TOP_KEYS:
            known = "known: %s" % ", ".join(TOP_KEYS)
            raise ConfigError("unknown top-level key; %s" % known, where=where,
                              detail="unknown top-level key %r; %s" % (key, known))
    if "version" in data and data["version"] != 1:
        raise ConfigError("version must be 1", where=where, detail="version must be 1, got %r" % (data["version"],))
    section.append("settings")
    settings = check_group(data.get("settings", {}), "%s: settings" % where, texts)
    section.append("aliases")
    aliases = data.get("aliases", {})
    if not isinstance(aliases, dict) or not all(
            isinstance(k, str) and k and not _WILDCARD.search(k) and isinstance(v, str) and v
            for k, v in aliases.items()):
        raise ConfigError("must map an alias name (no wildcard) to a model id or glob", where="%s: aliases" % where)
    section.append("harnesses")
    harnesses = _table(data.get("harnesses", {}), "harnesses", where, texts)
    section.append("models")
    models = _table(data.get("models", {}), "models", where, texts)
    section.append("harness_models")
    harness_models = data.get("harness_models", {})
    if not isinstance(harness_models, dict):
        raise ConfigError("must map a harness name to a table of models", where="%s: harness_models" % where)
    nested = {}
    for harness, table in harness_models.items():
        _check_harness_name(harness, "%s: harness_models" % where)
        nested[harness] = _table(table, "harness_models.%s" % harness, where, texts)
    return Layer(name, path, settings, dict(aliases), harnesses, models, nested)


def _check_harness_name(name, where: str) -> None:
    if not isinstance(name, str) or not registry.NAME.fullmatch(name):
        rule = "must match %s" % registry.NAME.pattern
        raise ConfigError("a harness name %s" % rule, where=where, detail="harness name %r %s" % (name, rule))


def _table(table, label: str, where: str, texts: bool) -> dict:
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
        out[key] = check_group(values, scope, texts)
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


def resolve(harness: str, model, layers=(), environ=None, session=None) -> Settings:
    """The settings for ``harness`` and ``model`` (``None`` when unknown), with their origins."""
    values = {key: spec.default for key, spec in SPECS.items()}
    origins = {key: LAYER_BUILTIN for key in SPECS}
    places = dict(origins)                  # as origins, but with no text of the project file
    layers = [layer for layer in layers if layer is not None]
    aliases = {}
    for layer in layers:
        aliases.update(layer.aliases)

    def apply(group: dict, origin: str, layer: Layer, scope: str) -> None:
        place = "%s: %s" % (_file_place(layer.name, layer.path), scope) if layer.name == LAYER_PROJECT else origin
        for key, value in group.items():
            values[key], origins[key], places[key] = value, origin, place

    for scope in _SCOPE_ORDER:
        for layer in layers:
            if scope == "settings":
                apply(layer.settings, "%s: settings" % layer.name, layer, scope)
            elif scope == "harnesses":
                if harness in layer.harnesses:
                    apply(layer.harnesses[harness], "%s: harnesses.%s" % (layer.name, harness), layer, scope)
            elif scope == "models":
                for key in _in_order(layer.models, model, aliases):
                    apply(layer.models[key], "%s: models.%s" % (layer.name, key), layer, scope)
            else:
                table = layer.harness_models.get(harness, {})
                for key in _in_order(table, model, aliases):
                    apply(table[key], "%s: harness_models.%s.%s" % (layer.name, harness, key), layer, scope)
    for key, (value, origin) in env_overrides(environ).items():
        values[key], origins[key], places[key] = value, origin, origin
    warn, block = values["warn_tokens"], values["block_tokens"]
    if block is not None and warn >= block:
        def refusal(names: dict, full: str = "") -> ConfigError:
            return ConfigError("warn_tokens=%d (%s) must be below block_tokens=%d (%s)"
                               % (warn, names["warn_tokens"], block, names["block_tokens"]),
                               where=names["block_tokens"], key="block_tokens", full=full)
        raise refusal(places, refusal(origins).full)
    if values["block"] is True and block is None:
        def refusal(names: dict, full: str = "") -> ConfigError:
            return ConfigError("block is true (%s) but block_tokens is not set" % names["block"],
                               where=names["block"], key="block", full=full)
        raise refusal(places, refusal(origins).full)
    settings = Settings(values, origins)
    return apply_session(settings, session)


def apply_session(settings: Settings, session) -> Settings:
    """The per-session overrides of the ``snooze`` command, applied last."""
    if not session:
        return settings
    values, origins = dict(settings.values), dict(settings.origins)
    if session.get("off") is True:
        values["enabled"], origins["enabled"] = False, "session: snooze --off"
    extend = session.get("extend")
    if isinstance(extend, int) and not isinstance(extend, bool) and extend > 0:
        for key in ("warn_tokens", "block_tokens"):
            if values[key] is not None:
                values[key] += extend
                origins[key] = "%s, session: extended by %d" % (origins[key], extend)
    return Settings(values, origins)


def load_layers(config_dir, user_file=None) -> list:
    """The user file then the project file (``<config_dir>/fillguard.json``), as layers."""
    layers = []
    user = load_file(user_file, LAYER_USER) if user_file else None
    if user:
        layers.append(user)
    project = load_file(Path(config_dir) / FILE_NAME, LAYER_PROJECT) if config_dir else None
    if project:
        layers.append(project)
    return layers
