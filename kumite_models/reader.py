"""Models reader: resolves one model name from built-in, user, project and environment layers."""

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROLES = ("lead", "implementer", "reviewer", "researcher")
TOP_KEYS = ("version", "roles", "harness_roles", "aliases")
HARNESS_RE = re.compile(r"^[A-Za-z0-9-]+$")
DEFAULTS = Path(__file__).resolve().parent.parent / "kit" / "models.default.json"
MANIFEST = Path(__file__).resolve().parent.parent / ".claude-plugin" / "plugin.json"
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:(?:\.?[A-Za-z]|[-+][0-9A-Za-z])[0-9A-Za-z.+-]*)?")     # as in tools/build_harness.py


class Refused(Exception):
    pass


def _str(name, where, key, value):
    if not isinstance(value, str) or not value:
        raise Refused('%s: value of "%s" in %s must be a non-empty string' % (name, key, where))


def _roles_table(name, where, table):
    if not isinstance(table, dict):
        raise Refused('%s: "%s" must be an object' % (name, where))
    for key, value in table.items():
        if key not in ROLES:
            raise Refused('%s: unknown key "%s" in %s' % (name, key, where))
        _str(name, where, key, value)


def load(path, name):
    """Read and validate one settings file; return its content."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refused("%s: cannot read as JSON (%s)" % (name, exc.__class__.__name__))
    if not isinstance(data, dict):
        raise Refused("%s: top level must be an object" % name)
    for key in data:
        if key not in TOP_KEYS:
            raise Refused('%s: unknown key "%s" at top level' % (name, key))
    if "version" in data and (data["version"] != 1 or isinstance(data["version"], bool)):
        raise Refused('%s: key "version" must be 1' % name)
    if "roles" in data:
        _roles_table(name, "roles", data["roles"])
    if "harness_roles" in data:
        hr = data["harness_roles"]
        if not isinstance(hr, dict):
            raise Refused('%s: "harness_roles" must be an object' % name)
        for harness, table in hr.items():
            if not HARNESS_RE.match(harness):
                raise Refused('%s: invalid harness name "%s" in harness_roles' % (name, harness))
            _roles_table(name, "harness_roles.%s" % harness, table)
    if "aliases" in data:
        al = data["aliases"]
        if not isinstance(al, dict):
            raise Refused('%s: "aliases" must be an object' % name)
        for key, value in al.items():
            _str(name, "aliases", key, value)
    return data


def _env_name(role, harness=None):
    name = "KUMITE_MODEL_" + role.upper()
    if harness:
        name += "_" + harness.upper().replace("-", "_")
    return name


def resolve(harness, role, user_path=None, project_dir=None, environ=None):
    environ = os.environ if environ is None else environ
    if role not in ROLES:
        raise Refused('unknown role "%s"' % role)
    if not HARNESS_RE.match(harness):
        raise Refused('invalid harness name "%s"' % harness)
    builtin = load(DEFAULTS, "models.default.json")
    files = [builtin]
    user = load(user_path, Path(user_path).name) if user_path else {}
    pdir = Path(project_dir) if project_dir else Path.cwd()
    pfile = pdir / "kumite.json"
    project = load(pfile, "kumite.json") if pfile.is_file() else {}

    def hr(data):
        return data.get("harness_roles", {}).get(harness, {})

    layers = [
        builtin.get("roles", {}), hr(builtin),
        user.get("roles", {}), project.get("roles", {}),
        hr(user), hr(project),
    ]
    value = None
    for layer in layers:
        if role in layer:
            value = layer[role]
    for name in (_env_name(role), _env_name(role, harness)):
        if environ.get(name):
            value = environ[name]
    aliases = dict(user.get("aliases", {}))
    aliases.update(project.get("aliases", {}))
    if value in aliases:
        value = aliases[value]
    return value


def kit_version():
    """The version of the kit this command runs from, or "unknown"; it is not the kit that a session loaded."""
    try:
        if not MANIFEST.is_file():      # a pipe would block the read
            return "unknown"
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "unknown"
    version = data.get("version") if isinstance(data, dict) else None
    return version if isinstance(version, str) and VERSION.fullmatch(version) else "unknown"


def say_kit():
    """Print the kit version on stderr. It is a note: a stderr that takes no line changes nothing else."""
    if sys.stderr is None:          # print() would then write to stdout, which holds the model name alone
        return
    try:
        print("command kit " + kit_version(), file=sys.stderr)
    except (OSError, ValueError):
        pass


class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        if sys.version_info >= (3, 14):      # from here on argparse colours its text in a terminal
            kwargs["color"] = False
        super().__init__(**kwargs)


def main(argv=None):
    parser = Parser(prog="kumite_models")
    sub = parser.add_subparsers(dest="command", required=True)
    show = sub.add_parser("show")
    show.add_argument("--harness", required=True)
    show.add_argument("--role", required=True)
    show.add_argument("--user-config")
    show.add_argument("--project-dir")
    args = parser.parse_args(argv)
    say_kit()
    try:
        user = args.user_config or os.environ.get("KUMITE_MODELS_CONFIG") or None
        print(resolve(args.harness, args.role, user, args.project_dir))
    except Refused as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0
