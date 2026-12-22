"""Hook entry: reads a hook payload on stdin and runs the guard. Never fails."""
import argparse
import io
import json
import os
import sys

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


def _nearest_existing(path):
    """The path itself if it exists, else its nearest ancestor that does."""
    while not os.path.lexists(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    return path


def state_dir():
    """Per user, outside any repository, always absolute.

    The first of KUMITE_STATE_DIR, XDG_STATE_HOME/kumite/guard, ~/.local/state/kumite/guard that is
    usable. A candidate is not usable if it is relative, if its nearest existing ancestor after
    os.path.realpath (the path itself when it exists) is not a directory, or if its resolved path is
    inside a git working tree. The result is that resolved path, so a symlinked folder outside a work
    tree is used where it points. If no candidate is usable, the result is None and the guard
    keeps no state."""
    candidates = []
    explicit = os.environ.get("KUMITE_STATE_DIR")
    if explicit:
        candidates.append(explicit)
    xdg = os.environ.get("XDG_STATE_HOME")
    if xdg:
        candidates.append(os.path.join(xdg, "kumite", "guard"))
    candidates.append(os.path.join(os.path.expanduser("~"), ".local", "state", "kumite", "guard"))
    for path in candidates:
        if os.path.isabs(path):
            real = os.path.realpath(path)
            if not os.path.isdir(_nearest_existing(real)):
                continue
            if not in_work_tree(real):
                return real
    return None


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
    folder = state_dir()
    argv = ["hook", "--harness", args.harness, "--config-dir", config_dir,
            "--state-dir", folder] if folder else ["hook", "--harness", args.harness,
                                                   "--config-dir", config_dir, "--no-state"]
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
