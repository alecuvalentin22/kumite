#!/usr/bin/env python3
"""Compose per-tool skill and agent files from the neutral kit text.

Usage: python3 tools/build_harness.py [--check]   (run from the repository root)

The first body line of every composed skill and agent is `Loaded kit: <version>`, the
`version` of .claude-plugin/plugin.json.

Exit codes: 0 written, or nothing differs; 1 with --check, a composed file differs or is
missing; 2 a usage error, a manifest with no version that can be read, or another path that cannot
be read or is not a regular file, a link too (nothing is written).
"""
import json
import os
import re
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NEEDS_KIT_ROOT = ("quick-lane", "budget", "oversee", "handover", "kumite", "conduct", "walkthrough")     # skills that run a kit command; the note comes from harnesses/<name>/kit-location.md
SHORT_NOTE = ("budget", "conduct")     # of these, the skills that get only the part on the kit root, and a pointer to the whole note
POINTER = ('\n\nThe whole note, with the `Kit:` value (`version` in `plugin.json`) and what to do when the kit root is not there: '
           'the end of `quick-lane.md`, "Kit location". Read it there if you have not read it in this session.\n')
MANIFEST = ".claude-plugin/plugin.json"
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:(?:\.?[A-Za-z]|[-+][0-9A-Za-z])[0-9A-Za-z.+-]*)?")     # as in kumite_models/reader.py


class Refused(Exception):
    pass


def is_there(rel):
    """True for a regular file, False if nothing is at the path. Anything else there (a link too) and every other error is a refusal."""
    try:
        info = os.lstat(str(ROOT / rel))
    except FileNotFoundError:
        return False
    except (OSError, ValueError) as exc:
        raise Refused("%s: cannot read (%s)" % (rel, exc.__class__.__name__))
    if not stat.S_ISREG(info.st_mode):
        raise Refused("%s: cannot read (not a regular file)" % rel)
    return True


def read(rel, may_be_missing=False):
    """The text of a file, or None if it may be missing and is. Every file that is read here passes through this."""
    if not is_there(rel):
        if may_be_missing:
            return None
        raise Refused("%s: cannot read (not there)" % rel)
    try:
        return (ROOT / rel).read_text(encoding="utf-8")
    except (OSError, ValueError) as exc:
        raise Refused("%s: cannot read (%s)" % (rel, exc.__class__.__name__))


def read_json(rel):
    text = read(rel)
    try:
        return json.loads(text)
    except ValueError as exc:
        raise Refused("%s: cannot read as JSON (%s)" % (rel, exc.__class__.__name__))


def kit_version():
    """The version of the kit that the text is composed from."""
    data = read_json(MANIFEST)
    version = data.get("version") if isinstance(data, dict) else None
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise Refused('%s: "version" is not of the form <n>.<n>.<n>' % MANIFEST)
    return version


def short_note(note, rel):
    """The part of a kit-location note on the kit root, with a pointer to the rest."""
    root, version, _ = note.partition("\n\nKit version.")
    if not version:
        raise Refused('%s: no part "Kit version."' % rel)
    return root + POINTER


def compose(front, loaded, text):
    lines = ["%s: %s" % (k, v) for k, v in front.items()]
    return "---\n" + "\n".join(lines) + "\n---\n\n" + loaded + "\n\n" + text


def outputs():
    """Return {relative path: content} for every composed file."""
    loaded = "Loaded kit: " + kit_version()
    answer = '%s. Put "%s" first in your answer, on its own line.' % (loaded, loaded)
    result = {}
    for harness, skill_fmt, agent_fmt in (
        ("claude-code", "composed/skills/%s/SKILL.md", "composed/agents/%s.md"),
        ("copilot", "composed/.github/skills/%s/SKILL.md", "composed/.github/agents/%s.agent.md"),
    ):
        base = "harnesses/" + harness + "/"
        fm = read_json(base + "frontmatter.json")
        note = read(base + "kit-location.md", may_be_missing=True)
        for skill, front in fm["skills"].items():
            text = read("kit/skills/%s.md" % skill)
            if skill in NEEDS_KIT_ROOT and note is not None:
                text = text.rstrip("\n") + "\n" + (short_note(note, base + "kit-location.md") if skill in SHORT_NOTE else note)
            result[base + skill_fmt % skill] = compose(front, loaded, text)
        for agent, front in fm["agents"].items():
            text = read("kit/agents/%s.md" % agent)
            result[base + agent_fmt % agent] = compose(front, answer, text)
    cp = "harnesses/copilot/"
    result[cp + "composed/.github/hooks/kumite-guard.json"] = read(cp + "hooks.json")
    result[cp + "composed/.github/copilot-instructions.md"] = read(cp + "instructions.md")
    return result


def main(argv):
    if argv not in ([], ["--check"]):
        print("usage: build_harness.py [--check]", file=sys.stderr)
        return 2
    try:
        files = outputs()
        # the build reads no composed file, but it writes only over a regular one
        found = {rel: read(rel, may_be_missing=True) if argv else is_there(rel) for rel in files}
    except Refused as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if argv:
        bad = [rel for rel, content in sorted(files.items()) if found[rel] != content]
        for rel in bad:
            print("differs or missing: " + rel)
        return 1 if bad else 0
    for rel, content in sorted(files.items()):
        p = ROOT / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(content)
        print("wrote " + rel)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
