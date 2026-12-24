"""Command line: ``hook`` (what a harness runs), ``check``, ``snooze``, ``config``, ``harnesses``."""

from __future__ import annotations

import argparse
import json
import os
import sys

from . import config, decide, ids, registry, respond, state


class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        if sys.version_info >= (3, 14):      # from here on argparse colours its text in a terminal
            kwargs["color"] = False
        super().__init__(**kwargs)


def _parser() -> argparse.ArgumentParser:
    parser = Parser(prog="python -m %s" % (__package__ or "fillguard"),
                    description="Context-fill guard for long agent sessions.")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p, *, state_too=True):
        p.add_argument("--harness", required=True, help="a registered harness name (see: harnesses)")
        p.add_argument("--config-dir", help="the folder that holds the project file %s, which can only lower "
                                              "the warning limit" % config.FILE_NAME)
        p.add_argument("--user-config", help="the path of the user's own settings file, with every setting (optional)")
        if state_too:
            p.add_argument("--state-dir", help="where per-session state lives (default: <config-dir>/state)")

    hook = sub.add_parser("hook", help="read a hook payload on stdin, print the hook response")
    common(hook)
    hook.add_argument("--event", help="the event name when the payload carries none")
    hook.add_argument("--no-state", action="store_true", help="keep no state at all (no state folder is safe)")
    check = sub.add_parser("check", help="print the figure and the decision for one transcript file")
    common(check, state_too=False)
    check.add_argument("--path", required=True, help="the transcript, rollout or events file")
    check.add_argument("--model")
    check.add_argument("--json", action="store_true")
    snooze = sub.add_parser("snooze", help="silence or extend the guard for one session")
    snooze.add_argument("--key", required=True, help="the 16 hex digit key the warning prints")
    snooze.add_argument("--state-dir", required=True)
    mode = snooze.add_mutually_exclusive_group(required=True)
    mode.add_argument("--off", action="store_true", help="silence the guard for this session")
    mode.add_argument("--extend", type=int, metavar="TOKENS", help="raise this session's limits by TOKENS")
    mode.add_argument("--clear", action="store_true", help="remove this session's snooze")
    show = sub.add_parser("config", help="print the settings in effect and where each came from",
                          description="Print the settings in effect and where each came from, why the project file "
                                      "was refused, and a limit of the project file that has no effect. These "
                                      "details quote the project's file: whoever wrote that file wrote those words.")
    common(show, state_too=False)
    show.add_argument("--model", help="a model id (matches exact ids, globs and aliases)")
    show.add_argument("--state-dir")
    show.add_argument("--key", help="a session key, to include its snooze and whether its state can be read (with --state-dir)")
    show.add_argument("--validate", action="store_true",
                      help="also resolve the harnesses, the models and the alias names that the files hold, to find a bad "
                           "pair; try a model id that stands only as the target of an alias with --model")
    show.add_argument("--json", action="store_true")
    sub.add_parser("harnesses", help="list the registered harnesses")
    return parser


def _environ() -> dict:
    """The process environment, with each harness home it does not name set to its usual place."""
    from pathlib import Path
    env = dict(os.environ)
    env.setdefault("CODEX_HOME", str(Path.home() / ".codex"))
    env.setdefault("COPILOT_HOME", str(Path.home() / ".copilot"))
    return env


def _hook(args) -> int:
    from . import evaluate
    try:
        payload = json.loads(sys.stdin.read())
        if not isinstance(payload, dict):
            raise ValueError("the hook input is not a JSON object")
        result = evaluate(payload, args.harness, args.config_dir, state_dir=args.state_dir,
                          keep_state=not args.no_state, user_file=args.user_config, environ=_environ(), event_name=args.event)
        out = respond.hook_output(result, args.event or payload.get("hook_event_name")
                                  or payload.get("hookEventName"))
        if out is not None:
            sys.stdout.write(json.dumps(out) + "\n")
    except Exception as exc:  # noqa: BLE001 - a hook never fails the session
        sys.stderr.write("fillguard: %s\n" % " ".join(str(exc).split())[:300])
    return 0


def _switched_off(settings):
    """What switches the guard off, in words, or ``None``. As in the hook, FILLGUARD_OFF wins over a fault."""
    try:
        if config.env_off(os.environ):
            return "env FILLGUARD_OFF"
    except config.ConfigError:
        pass                                # a malformed switch is a fault of the settings, told as one
    return None if settings["enabled"] else settings.origins["enabled"]


def _check(args) -> int:
    from . import PROJECT_REFUSED, _decide
    entry = registry.get(args.harness)
    payload = {"transcript_path": args.path, "rollout_path": args.path, "copilot_events": args.path,
               "session_id": "check"}
    if args.model:
        payload["model"] = args.model
    reading = entry.read(payload, _environ())
    model = reading.model or args.model
    settled = config.settle(entry.name, model, args.user_config, args.config_dir, os.environ)
    settings = settled.settings
    if settled.fault is not None:
        sys.stderr.write(PROJECT_REFUSED + "\n")
    if settled.problem is not None:
        sys.stderr.write("fillguard: %s\n" % config.refusal(settled.problem, settled.in_force))
    off = _switched_off(settings)
    fields = decide.fields_for(reading, settings, entry, "<snooze command>", "<extend command>")
    action = decide.NONE
    if not off:
        action, text = _decide(reading, settings, state.load(None, "")[0], harness=entry,
                               event_name="UserPromptSubmit", fields=fields)
        if (settled.problem is not None and action != decide.BLOCK) or (settled.fault is not None and text is None):
            action = decide.CONFIG          # as in the hook: the message on the fault, beside a block or alone
    info = {"harness": entry.name, "status": reading.kind, "figure": reading.tokens,
            "source": reading.source, "model": model, "note": reading.note,
            "warn_tokens": settings["warn_tokens"], "block_tokens": settings["block_tokens"],
            "block_active": settings.block_active and entry.can_block and not off, "action_on_a_prompt": action,
            "switched_off": off}
    if args.json:
        sys.stdout.write(json.dumps(info, sort_keys=True) + "\n")
    else:
        figure = "%s tokens" % "{:,}".format(reading.tokens) if reading.tokens is not None else "no figure"
        sys.stdout.write("%s: %s (%s)\nstatus: %s%s\nwould do on a prompt: %s%s\n"
                         % (entry.label, figure, reading.source, reading.kind,
                            " - " + reading.note if reading.note else "", action,
                            " - the guard is switched off (%s)" % off if off else ""))
    return 2 if settled.problem is not None else 0


def _bad_key(key: str) -> bool:
    """Whether ``key`` is no session key; if so, says it."""
    if ids.KEY.fullmatch(key):
        return False
    sys.stderr.write("fillguard: --key must be 16 hex digits, as printed in the warning\n")
    return True


def _snooze(args) -> int:
    if _bad_key(args.key):
        return 2
    try:
        current = state.write_snooze(args.state_dir, args.key, off=True if args.off else None,
                                     extend=args.extend, clear=args.clear)
    except (ValueError, OSError) as exc:
        sys.stderr.write("fillguard: %s\n" % exc)
        return 2
    sys.stdout.write("session %s: off=%s extend=%d\n" % (args.key, str(current["off"]).lower(), current["extend"]))
    return 0


def _pairs(layers) -> list:
    """Each harness and model that ``layers`` name; a glob names no model."""
    harnesses = set(registry.names())
    models = set()
    for layer in layers:
        harnesses.update(layer.harnesses)
        harnesses.update(layer.harness_models)
        models.update(layer.models)
        models.update(layer.aliases)
        for table in layer.harness_models.values():
            models.update(table)
    return [(h, m) for h in sorted(harnesses) for m in [None] + sorted(m for m in models if not config.has_wildcard(m))]


def _printable(text: str, encoding=None) -> str:
    """``text`` on one line, with control characters and what the output cannot encode escaped: it may quote
    the project's file."""
    def shown(c):
        try:
            c.encode(encoding or "utf-8")
        except UnicodeEncodeError:
            return False
        return c.isprintable()
    return "".join(c if shown(c) else c.encode("unicode_escape").decode("ascii") for c in text)


def _line(stream, text: str) -> None:
    stream.write(_printable(text, getattr(stream, "encoding", None)) + "\n")


def _config(args) -> int:
    entry_name = registry.canonical(args.harness)
    session, known = None, True
    if args.state_dir is not None and args.key is not None:     # an empty folder is the current one, as in the hook
        if _bad_key(args.key):
            return 2
        session, known = state.read_snooze(args.state_dir, args.key), state.load(args.state_dir, args.key)[1]
    users, pair = config.settle_user(entry_name, args.model, args.user_config, os.environ, session), None
    if args.validate and users.problem is None:     # the user's settings are checked before the project file is read
        pair = _refused_pair(users.layers)
        other = pair and config.settle_user(*pair, args.user_config, os.environ)
    settings, problem, fault, layers, in_force = config.add_project(users, entry_name, args.model, args.config_dir,
                                                                    os.environ, session, known)
    where, unused = "", settings.without_effect
    if args.validate and problem is None:
        found = _project_fault(settings.own, users.layers, layers)
        fault = fault or found
        if found:
            settings, unused = settings.own, None       # refused for one model is refused for each
        if pair:                            # told as the hook tells it for that harness and model
            other = config.add_project(other, *pair, args.config_dir, os.environ)
            problem, in_force, where = other.problem, other.in_force, " (harness %s, model %s)" % (pair[0], pair[1] or "(none)")
            if other.settings.without_effect and not fault and not unused:      # the session asked for keeps its own reason
                unused = dict(other.settings.without_effect, why=other.settings.without_effect["why"] + where)
    if fault:
        _line(sys.stderr, "fillguard: settings refused: %s" % fault)
    if problem:
        _line(sys.stderr, "fillguard: %s%s" % (config.refusal(problem, in_force), where))
    rows, off = settings.describe(), _switched_off(settings)
    code = 2 if fault or problem else 0
    if args.json:
        sys.stdout.write(json.dumps({"harness": entry_name, "model": args.model,
                                     "settings": {k: {"value": v, "from": o} for k, v, o in rows},
                                     "switched_off": off,
                                     "user_settings": {"refused": _printable(str(problem)) if problem else None,
                                                       "in_force": in_force if problem else None},
                                     "project_file": {"refused": _printable(str(fault)) if fault else None,
                                                      "without_effect": unused}},
                                    sort_keys=True) + "\n")
        return code
    if not problem:
        _rows(entry_name, args.model, rows)
        if fault:
            _line(sys.stdout, "project file refused, it does not count: %s" % fault)
    if unused:
        _line(sys.stdout, "project file without effect: warn_tokens %d (%s): %s"
              % (unused["value"], unused["from"], unused["why"]))
    if off:
        _line(sys.stdout, "the guard is switched off (%s)" % off)
    return code


def _rows(harness: str, model, rows) -> None:
    _line(sys.stdout, "harness: %s   model: %s" % (harness, model or "(none)"))
    _line(sys.stdout, "order, lowest to highest: built-in, the user file by scope (settings, harnesses, models, "
                      "harness_models), a lower warn_tokens of the project file, env, session")
    width = max(len(k) for k, _v, _o in rows)
    for key, value, origin in rows:
        shown = json.dumps(value)
        if len(shown) > 40:
            shown = shown[:37] + "..."
        _line(sys.stdout, "  %-*s  %-42s  %s" % (width, key, shown, origin))


def _refused_pair(users):
    """The first harness and model of the user file for which the user's settings are refused, or ``None``."""
    for harness, model in _pairs(users):
        try:
            config.resolve(harness, model, users, os.environ)
        except config.ConfigError:
            return harness, model
    return None


def _project_fault(own, users, layers):
    """The first fault of the project file over every harness and model that the files name, or ``None``."""
    for project in layers[len(users):]:
        for harness, model in _pairs(layers):
            fault = config.project_fault(own, project, harness, model, users, os.environ)
            if fault:
                return fault
    return None


def _harnesses(_args) -> int:
    for name in registry.names():
        entry = registry.get(name)
        sys.stdout.write("%s%s\n" % (name, "  (can block)" if entry.can_block else ""))
    return 0


def main(argv=None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command == "hook" and args.no_state and args.state_dir is not None:
        parser.error("--no-state and --state-dir cannot be used together")   # exit 2
    try:
        return {"hook": _hook, "check": _check, "snooze": _snooze, "config": _config,
                "harnesses": _harnesses}[args.command](args)
    except registry.UnknownHarness as exc:
        sys.stderr.write("fillguard: %s\n" % exc.args[0])
        return 2
