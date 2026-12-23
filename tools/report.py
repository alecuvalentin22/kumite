#!/usr/bin/env python3
"""Draft a bug report for kumite on this machine.

Usage: python3 tools/report.py [--skill NAME] [--out FILE]

It collects the kumite version (read from .claude-plugin/plugin.json), the Python
version, the operating system, and the version of each harness (claude, codex,
copilot). A harness that is not installed is recorded as "not found".

It prints a draft issue body in markdown. The headings match the fields of
.github/ISSUE_TEMPLATE/bug_report.yml. Fill the empty headings, then paste the text
into the issue form yourself.

Everything stays local. It never uses the network and never posts anything.
Before printing it replaces your home path with ~ and masks values that look
like secrets (the value becomes ***, the key name stays). Read the draft before you
paste it: masking is a safety net, not a promise.
"""
import argparse
import json
import platform
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN_JSON = ROOT / ".claude-plugin" / "plugin.json"
HARNESSES = ("claude", "codex", "copilot")
NOT_FOUND = "not found"
TIMEOUT = 5
MASK = "***"

# A key name that holds a secret, then : or =, then the value. The key and the separator stay.
_PAIR = re.compile(
    r"""(?ix)
    (\b[\w.-]*(?:token|secret|password|api_key|apikey)[\w.-]*["']?   # key name
     [ \t]*[:=][ \t]*)                                                # separator, same line
    (?:(["'])[^\n]*|[^\s"',;]+)                     # a quoted value runs to the end of the line, or one word
    """)
# Well-known token shapes.
_SHAPES = re.compile(
    r"(?<![A-Za-z0-9])sk-[A-Za-z0-9_-]{16,}"
    r"|ghp_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|xox[bp]-[A-Za-z0-9-]{10,}")
# Long hex runs, and long base64-like runs that mix letters and digits.
_HEX = re.compile(r"(?<![A-Za-z0-9])[0-9a-fA-F]{33,}(?![A-Za-z0-9])")
_B64 = re.compile(
    r"(?<![A-Za-z0-9+/_-])(?=[A-Za-z0-9+/_-]*\d)(?=[A-Za-z0-9+/_-]*[A-Za-z])"
    r"[A-Za-z0-9+/_-]{33,}={0,2}")
# Long runs that mix upper and lower case, with or without digits.
_CASED = re.compile(
    r"(?<![A-Za-z0-9+/_-])(?=[A-Za-z0-9+/_-]*[a-z])(?=[A-Za-z0-9+/_-]*[A-Z])"
    r"[A-Za-z0-9+/_-]{33,}={0,2}")
_RUNS = (_SHAPES, _HEX, _B64, _CASED)
_KEY_RUNS = (_SHAPES, _HEX, _CASED)  # a long lower-case name such as api_key_production_2024_x stays


def mask(text, home=None):
    """Return text with the home path as ~ and secret-looking values as ***."""
    if home is None:
        home = str(Path.home())
    if home and home not in ("/", "~"):
        text = re.sub(re.escape(home.rstrip("/")) + r"(?![A-Za-z0-9_.-])", "~", text)
    out, pos = [], 0
    for m in _PAIR.finditer(text):
        out.append(_mask_runs(text[pos:m.start()]))
        quote = m.group(2) or ""
        out.append(_mask_runs(m.group(1), _KEY_RUNS) + quote + MASK + quote)
        pos = m.end()
    out.append(_mask_runs(text[pos:]))
    return "".join(out)


def _mask_runs(text, patterns=_RUNS):
    for pattern in patterns:
        text = pattern.sub(MASK, text)
    return text


def run_command(cmd, timeout=TIMEOUT):
    """Run a command and return its stdout. Raises OSError or a subprocess error on failure."""
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=True)
    return done.stdout or done.stderr


def harness_version(name, runner=run_command):
    """Return the first line of `<name> --version`, or "not found"."""
    try:
        out = runner([name, "--version"], TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return NOT_FOUND
    lines = (out or "").strip().splitlines()
    return lines[0].strip() if lines else NOT_FOUND


def kumite_version(path=PLUGIN_JSON):
    """Read the version from plugin.json."""
    try:
        version = json.loads(Path(path).read_text(encoding="utf-8"))["version"]
    except (OSError, ValueError, KeyError, TypeError):
        return NOT_FOUND
    return version if isinstance(version, str) and version else NOT_FOUND


def gather(runner=run_command, plugin_json=PLUGIN_JSON):
    return {
        "kumite": kumite_version(plugin_json),
        "python": platform.python_version(),
        "os": "%s %s (%s)" % (platform.system(), platform.release(), platform.machine()),
        "harnesses": {name: harness_version(name, runner) for name in HARNESSES},
    }


def build_body(info, skill=""):
    """Draft issue body. Headings follow the field labels of bug_report.yml."""
    harness_lines = "\n".join("- %s: %s" % (n, v) for n, v in info["harnesses"].items())
    sections = [
        ("Kumite version", info["kumite"]),
        ("Harness", ""),
        ("Harness version", harness_lines),
        ("Python version", info["python"]),
        ("Operating system", info["os"]),
        ("Skill or command used", skill),
        ("What happened", ""),
        ("What you expected", ""),
        ("Steps to reproduce", ""),
        ("Masked excerpt", ""),
        ("Before you submit", "- [ ] I removed secrets, tokens and private paths"),
    ]
    return "\n\n".join("### %s\n\n%s" % (title, value) if value else "### %s\n" % title
                       for title, value in sections) + "\n"


class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        if sys.version_info >= (3, 14):      # from here on argparse colours its text in a terminal
            kwargs["color"] = False
        super().__init__(**kwargs)


def main(argv=None, runner=run_command, home=None, plugin_json=PLUGIN_JSON):
    parser = Parser(
        description="Draft a bug report body on this machine. It never uses the network "
                    "and never posts anything. Home paths become ~ and secret-looking "
                    "values become ***.")
    parser.add_argument("--skill", default="", help="name of the skill or command you used")
    parser.add_argument("--out", metavar="FILE", help="write the draft to FILE (overwrites it, no locking)")
    args = parser.parse_args(argv)
    body = mask(build_body(gather(runner, plugin_json), args.skill), home)
    if args.out:
        Path(args.out).write_text(body, encoding="utf-8")
        print("wrote %s" % mask(args.out, home), file=sys.stderr)
    else:
        sys.stdout.write(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
