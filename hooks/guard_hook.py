"""Hook entry: reads a hook payload on stdin and runs the guard. Never fails."""
import argparse
import io
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def in_work_tree(path):
    """True if the path or any parent holds a .git entry."""
    here = os.path.realpath(path)
    while True:
        if os.path.lexists(os.path.join(here, ".git")):
            return True
        parent = os.path.dirname(here)
        if parent == here:
            return False
        here = parent


def state_dir() -> str:
    """Per user, outside any repository, always absolute.

    KUMITE_STATE_DIR, else XDG_STATE_HOME/kumite/guard, else ~/.local/state/kumite/guard. A candidate
    that is relative, or whose final folder (symlinks resolved) is inside a git working tree, is
    ignored, so state never lands in a checkout, even through a symlink or a home folder that is a
    checkout. If none is left, the state goes to a per-user folder under the temporary folder."""
    candidates = []
    explicit = os.environ.get("KUMITE_STATE_DIR")
    if explicit:
        candidates.append(explicit)
    xdg = os.environ.get("XDG_STATE_HOME")
    if xdg:
        candidates.append(os.path.join(xdg, "kumite", "guard"))
    candidates.append(os.path.join(os.path.expanduser("~"), ".local", "state", "kumite", "guard"))
    for path in candidates:
        if os.path.isabs(path) and not in_work_tree(path):
            return path
    who = os.getuid() if hasattr(os, "getuid") else "user"
    return os.path.join(os.path.abspath(tempfile.gettempdir()), "kumite-guard-%s" % who)


def run() -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--harness", required=True)
    args, _ = parser.parse_known_args()
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
    except ValueError:
        payload = None
    cwd = payload.get("cwd") if isinstance(payload, dict) else None
    project = cwd if isinstance(cwd, str) and cwd else os.environ.get("KUMITE_PROJECT_DIR") or os.getcwd()
    config_dir = os.path.join(project, ".kumite")
    argv = ["hook", "--harness", args.harness, "--config-dir", config_dir,
            "--state-dir", state_dir()]
    if os.environ.get("KUMITE_USER_CONFIG"):
        argv += ["--user-config", os.environ["KUMITE_USER_CONFIG"]]
    from guard import cli
    sys.stdin = io.StringIO(raw)
    out = io.StringIO()
    real, sys.stdout = sys.stdout, out
    try:
        cli.main(argv)
    finally:
        sys.stdout = real
    text = out.getvalue()
    try:
        json.loads(text)
    except ValueError:
        return 0
    sys.stdout.write(text)
    return 0


def main() -> int:
    try:
        return run()
    except BaseException as exc:  # the hook must never fail
        sys.stderr.write("guard_hook: %s\n" % type(exc).__name__)
        return 0


if __name__ == "__main__":
    main()
    sys.exit(0)
