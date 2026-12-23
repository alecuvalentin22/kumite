"""Replay the synthetic sessions against a guard command and score what it said.

A guard is any command that reads a hook payload as JSON on stdin and prints a hook response
on stdout. For each turn the runner writes the session file so far into a temporary folder, runs
the command, and classifies the output: ``none`` (empty), ``warn`` (any ``additionalContext``),
``block`` (``decision: block``), ``blind`` (it says it has no reading) or ``config`` (it says its
settings were refused). Everything happens in temporary folders: ``HOME`` is a temporary folder
too, and no real session file is read.

A guard without a feature a case needs is ``unsupported`` for that case, counted apart from
``fail``. Two runs are printed: each guard at its own shipped defaults (only the cases that assume
the default thresholds), and every case on the same thresholds, which the runner hands to the
guard through ``FILLGUARD_WARN_TOKENS`` / ``FILLGUARD_BLOCK_TOKENS``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import cases as cases_mod
from .cases import ALL_FEATURES, BLIND, BLOCK, CLAUDE, CODEX, CONFIG, COPILOT, NONE, UPS, WARN

PACKAGE = __package__.rsplit(".", 1)[0] if __package__ else "fillguard"
TIMEOUT_SECONDS = 60
_EVENTS = {(CLAUDE, "PTU"): "PostToolBatch", (CLAUDE, UPS): "UserPromptSubmit",
           (CODEX, "PTU"): "PostToolUse", (CODEX, UPS): "UserPromptSubmit",
           (COPILOT, "PTU"): "PostToolUse", (COPILOT, UPS): "UserPromptSubmit"}


@dataclass
class Guard:
    name: str
    supports: frozenset
    command: Callable            # (ctx, harness) -> argv list
    extra_env: Callable | None = None
    snooze: Callable | None = None    # (ctx, sid, op) -> argv list, or None when it has no snooze
    config_folder: str = ".fillguard"     # the project folder that holds its settings and state
    state_folder: str = "state"           # ...and the folder inside it that holds per-session state


def fillguard_guard() -> Guard:
    def command(ctx, harness):
        return [sys.executable, "-m", PACKAGE, "hook", "--harness", harness,
                "--config-dir", str(ctx.config_dir), "--state-dir", str(ctx.state_dir)]

    def snooze(ctx, sid, op):
        from ..ids import session_key
        argv = [sys.executable, "-m", PACKAGE, "snooze", "--key", session_key(sid),
                "--state-dir", str(ctx.state_dir)]
        return argv + (["--off"] if op.get("off") else ["--extend", str(op["extend"])])

    return Guard("fillguard", ALL_FEATURES, command, snooze=snooze)


def command_guard(name: str, command: str, supports, *, config_folder: str = ".fillguard",
                  state_folder: str = "state") -> Guard:
    argv = shlex.split(command)
    return Guard(name, frozenset(supports), lambda ctx, harness: argv, config_folder=config_folder,
                 state_folder=state_folder)


class Context:
    def __init__(self, root: Path, case, guard: Guard):
        self.root = root
        self.project = root / "project"
        self.config_dir = self.project / guard.config_folder
        self.state_dir = self.config_dir / guard.state_folder
        self.guard = guard
        self.home = root / "home"
        self.outputs: list = []
        self.created: set = set()
        self.case = case
        self.sids = {}
        for session in case.sessions:
            self.sids[session.name] = session.sid or "case%d-%s" % (case.number, session.name)
        for folder in (self.project, self.home):
            folder.mkdir(parents=True, exist_ok=True)

    def session_file(self, session) -> Path:
        sid = self.sids[session.name]
        if session.harness == CODEX:
            return self.home / "codex" / "sessions" / "2000" / "01" / "01" / ("rollout-2000-01-01T00-00-00-%s.jsonl" % sid)
        if session.harness == COPILOT:
            return self.home / "copilot" / "session-state" / sid / "events.jsonl"
        return self.root / ("%s.jsonl" % session.name)

    def state_names(self) -> list:
        try:
            return sorted(p.name for p in self.state_dir.iterdir() if p.name.startswith("fillguard-"))
        except OSError:
            return []

    def stray_paths(self) -> list:
        allowed = set(self.created)
        found = []
        for path in self.root.rglob("*"):
            if path.is_dir() or path in allowed:
                continue
            if self.config_dir in path.parents:
                continue                    # the guard's own folder: its state and settings
            found.append(str(path.relative_to(self.root)))
        return found


def classify(stdout: str, rc: int) -> str:
    if rc != 0:
        return "invalid"
    text = stdout.strip()
    if not text:
        return NONE
    try:
        data = json.loads(text)
    except ValueError:
        return "invalid"
    if not isinstance(data, dict):
        return "invalid"
    if data.get("decision") == "block":
        return BLOCK
    inner = data.get("hookSpecificOutput") if isinstance(data.get("hookSpecificOutput"), dict) else {}
    message = data.get("additionalContext") or inner.get("additionalContext")
    if not isinstance(message, str) or not message:
        return NONE
    lowered = message.lower()
    if "no fill reading for" in lowered or "cannot read usage" in lowered:
        return BLIND
    if "settings refused" in lowered:
        return CONFIG
    return WARN


@dataclass
class Outcome:
    case: object
    status: str                  # pass, fail, unsupported
    actual: list = field(default_factory=list)
    problems: list = field(default_factory=list)


def _env(ctx, guard, harness, use_thresholds: bool) -> dict:
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "PYTHONPATH", "VIRTUAL_ENV", "LANG", "LC_ALL")}
    # The guard runs in another folder: make the entries absolute and put this package's parent first,
    # so that "python -m <package>" finds it without an installation.
    parent = str(Path(__file__).resolve().parents[2])
    extra = [os.path.abspath(p) for p in env.get("PYTHONPATH", "").split(os.pathsep) if p]
    env["PYTHONPATH"] = os.pathsep.join([parent] + extra)
    env["HOME"] = str(ctx.home)
    env["CODEX_HOME"] = str(ctx.home / "codex")
    env["COPILOT_HOME"] = str(ctx.home / "copilot")
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env.update({"FILLGUARD_HARNESS": harness, "FILLGUARD_CONFIG_DIR": str(ctx.config_dir),
                "FILLGUARD_STATE_DIR": str(ctx.state_dir), "FILLGUARD_PROJECT_DIR": str(ctx.project)})
    case = ctx.case
    if use_thresholds and not any(path.endswith("fillguard.json") for path in case.files):
        if case.warn is not None:
            env["FILLGUARD_WARN_TOKENS"] = str(case.warn)
        if case.block is not None:
            env["FILLGUARD_BLOCK_TOKENS"] = str(case.block)
    return env


def run_case(case, guard: Guard, *, use_thresholds: bool) -> Outcome:
    if not case.requires <= guard.supports:
        return Outcome(case, "unsupported")
    root = Path(tempfile.mkdtemp(prefix="fillguard-case-"))
    try:
        ctx = Context(root, case, guard)
        for relative, text in case.files.items():
            path = ctx.project / relative.format(cfg=guard.config_folder, state=guard.state_folder)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            ctx.created.add(path)
        sessions = {s.name: s for s in case.sessions}
        actual, problems, per_session = [], [], {s.name: [] for s in case.sessions}
        for index, turn in enumerate(case.turns):
            session = sessions[turn.session]
            sid = ctx.sids[session.name]
            path = ctx.session_file(session)
            path.parent.mkdir(parents=True, exist_ok=True)
            ctx.created.add(path)
            with open(path, "a", encoding="utf-8", newline="") as handle:
                for record in turn.add:
                    handle.write(cases_mod.encode(record, sid))
            env = _env(ctx, guard, session.harness, use_thresholds)
            if turn.snooze:
                if guard.snooze is None:
                    return Outcome(case, "unsupported")
                subprocess.run(guard.snooze(ctx, sid, turn.snooze), env=env, capture_output=True,
                               text=True, timeout=TIMEOUT_SECONDS, check=False)
            payload = {"hook_event_name": _EVENTS[(session.harness, turn.event)], "session_id": sid,
                       "cwd": str(ctx.project)}
            if session.harness == CLAUDE:
                payload["transcript_path"] = str(path)
            if turn.agent:
                payload["agent_id"] = "sub-agent-1"
            try:
                done = subprocess.run(guard.command(ctx, session.harness), input=json.dumps(payload), env=env,
                                      capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False,
                                      cwd=str(ctx.project))
                action = classify(done.stdout, done.returncode)
                ctx.outputs.append(done.stdout)
            except (OSError, subprocess.TimeoutExpired) as exc:
                action = "invalid"
                problems.append("turn %d: the guard did not run (%s)" % (index + 1, exc.__class__.__name__))
            actual.append(action)
            per_session[session.name].append(action)
            if action not in case.expect[index]:
                problems.append("turn %d: expected %s, got %s" % (index + 1, "/".join(sorted(case.expect[index])), action))
        if case.parity and len({tuple(v) for v in per_session.values()}) != 1:
            problems.append("parity: the sessions got different action lists")
        for check in case.checks:
            found = check(ctx)
            if found:
                problems.append(found)
        return Outcome(case, "fail" if problems else "pass", actual, problems)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def _runs(items: list) -> str:
    """``none,none,warn`` as ``none*2,warn``: long sessions stay on one readable line."""
    out, index = [], 0
    while index < len(items):
        count = 1
        while index + count < len(items) and items[index + count] == items[index]:
            count += 1
        out.append(items[index] if count == 1 else "%s*%d" % (items[index], count))
        index += count
    return ",".join(out)


def format_report(title: str, outcomes: list) -> str:
    lines = [title, "case | expected | actual | result"]
    for outcome in outcomes:
        case = outcome.case
        expected = _runs(["/".join(sorted(s)) for s in case.expect])
        actual = _runs(outcome.actual) if outcome.status != "unsupported" else "-"
        lines.append("%02d %s | %s | %s | %s" % (case.number, case.name, expected, actual, outcome.status))
    failed = [o for o in outcomes if o.status == "fail"]
    if failed:
        lines.append("failures:")
        for outcome in failed:
            lines.extend("  %02d %s: %s" % (outcome.case.number, outcome.case.name, p) for p in outcome.problems)
    passed = sum(1 for o in outcomes if o.status == "pass")
    unsupported = sum(1 for o in outcomes if o.status == "unsupported")
    lines.append("cases %d/%d passed, %d unsupported" % (passed, len(outcomes), unsupported))
    return "\n".join(lines)


def run(guard: Guard, *, only=None) -> str:
    everything = [c for c in cases_mod.build() if not only or re.search(only, c.name)]
    defaults = [run_case(c, guard, use_thresholds=False) for c in everything if c.default_thresholds]
    same = [run_case(c, guard, use_thresholds=True) for c in everything]
    return "\n\n".join((format_report("guard %s, at its own shipped defaults (cases that assume 100,000 and no block)"
                                      % guard.name, defaults),
                        format_report("guard %s, same thresholds on every case" % guard.name, same)))


class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        if sys.version_info >= (3, 14):      # from here on argparse colours its text in a terminal
            kwargs["color"] = False
        super().__init__(**kwargs)


def main(argv=None) -> int:
    parser = Parser(prog="python -m %s.harness" % PACKAGE, description=__doc__.split("\n\n")[0])
    parser.add_argument("--guard", choices=("fillguard", "command"), default="fillguard")
    parser.add_argument("--name", default="command", help="the guard's name in the report (with --guard command)")
    parser.add_argument("--command", help="the guard command (with --guard command); it reads the payload on stdin")
    parser.add_argument("--supports", default=CLAUDE,
                        help="comma list of what the command can do: %s" % ", ".join(sorted(ALL_FEATURES)))
    parser.add_argument("--config-folder", default=".fillguard",
                        help="the project folder the command keeps its settings in (with --guard command)")
    parser.add_argument("--state-folder", default="state",
                        help="the folder inside it that holds per-session state (with --guard command)")
    parser.add_argument("--only", help="run only the cases whose name matches this regular expression")
    parser.add_argument("--list", action="store_true", help="list the cases and exit")
    args = parser.parse_args(argv)
    if args.list:
        for case in cases_mod.build():
            sys.stdout.write("%02d %s\n" % (case.number, case.name))
        return 0
    if args.guard == "command":
        if not args.command:
            parser.error("--guard command needs --command")
        unknown = set(args.supports.split(",")) - ALL_FEATURES
        if unknown:
            parser.error("unknown feature(s): %s" % ", ".join(sorted(unknown)))
        guard = command_guard(args.name, args.command, args.supports.split(","),
                              config_folder=args.config_folder, state_folder=args.state_folder)
    else:
        guard = fillguard_guard()
    sys.stdout.write(run(guard, only=args.only) + "\n")
    return 0
