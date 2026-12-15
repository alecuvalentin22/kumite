"""Hook entry: reads a hook payload on stdin and runs the guard. Never fails."""
import argparse
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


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
            "--state-dir", os.path.join(config_dir, "state")]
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
