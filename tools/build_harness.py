#!/usr/bin/env python3
"""Compose per-tool skill and agent files from the neutral kit text.

Usage: python3 tools/build_harness.py [--check]   (run from the repository root)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NEEDS_KIT_ROOT = ("quick-lane", "budget", "oversee", "handover", "kumite", "conduct")     # skills that run a kit command; the note comes from harnesses/<name>/kit-location.md


def compose(front, text):
    lines = ["%s: %s" % (k, v) for k, v in front.items()]
    return "---\n" + "\n".join(lines) + "\n---\n\n" + text


def outputs():
    """Return {relative path: content} for every composed file."""
    result = {}
    for harness, skill_fmt, agent_fmt in (
        ("claude-code", "composed/skills/%s/SKILL.md", "composed/agents/%s.md"),
        ("copilot", "composed/.github/skills/%s/SKILL.md", "composed/.github/agents/%s.agent.md"),
    ):
        base = "harnesses/" + harness + "/"
        fm = json.loads((ROOT / base / "frontmatter.json").read_text(encoding="utf-8"))
        for skill, front in fm["skills"].items():
            text = (ROOT / "kit" / "skills" / (skill + ".md")).read_text(encoding="utf-8")
            if skill in NEEDS_KIT_ROOT and (ROOT / base / "kit-location.md").is_file():
                text = text.rstrip("\n") + "\n" + (ROOT / base / "kit-location.md").read_text(encoding="utf-8")
            result[base + skill_fmt % skill] = compose(front, text)
        for agent, front in fm["agents"].items():
            text = (ROOT / "kit" / "agents" / (agent + ".md")).read_text(encoding="utf-8")
            result[base + agent_fmt % agent] = compose(front, text)
    cp = "harnesses/copilot/"
    result[cp + "composed/.github/hooks/kumite-guard.json"] = (ROOT / cp / "hooks.json").read_text(encoding="utf-8")
    result[cp + "composed/.github/copilot-instructions.md"] = (ROOT / cp / "instructions.md").read_text(encoding="utf-8")
    return result


def main(argv):
    if argv not in ([], ["--check"]):
        print("usage: build_harness.py [--check]", file=sys.stderr)
        return 2
    files = outputs()
    if argv:
        bad = []
        for rel, content in sorted(files.items()):
            p = ROOT / rel
            if not p.is_file() or p.read_text(encoding="utf-8") != content:
                bad.append(rel)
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
