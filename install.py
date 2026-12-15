#!/usr/bin/env python3
"""Install the kumite harness files into a project.

Usage: python3 install.py --harness {claude-code,copilot} [--target DIR] [--apply] [--force]
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILLS = ["quick-lane", "correct", "handover"]
AGENTS = ["implementer", "reviewer"]


def plan(harness):
    """Return {relative target path: source Path}."""
    comp = ROOT / "harnesses" / harness / "composed"
    if harness == "claude-code":
        m = {".claude/agents/%s.md" % a: comp / "agents" / (a + ".md") for a in AGENTS}
        m.update({".claude/skills/%s/SKILL.md" % s: comp / "skills" / s / "SKILL.md" for s in SKILLS})
        return m
    g = comp / ".github"
    m = {".github/agents/%s.agent.md" % a: g / "agents" / (a + ".agent.md") for a in AGENTS}
    m.update({".github/skills/%s/SKILL.md" % s: g / "skills" / s / "SKILL.md" for s in SKILLS})
    m[".github/copilot-instructions.md"] = g / "copilot-instructions.md"
    m[".github/hooks/kumite-guard.json"] = g / "hooks" / "kumite-guard.json"
    m[".github/kumite/hooks/guard_hook.py"] = ROOT / "hooks" / "guard_hook.py"
    for p in (ROOT / "guard").glob("*.py"):
        m[".github/kumite/guard/" + p.name] = p
    return m


def main(argv=None):
    ap = argparse.ArgumentParser(description="Install kumite harness files.")
    ap.add_argument("--harness", required=True, choices=["claude-code", "copilot"])
    ap.add_argument("--target", default=".")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)
    if not (ROOT / "harnesses" / args.harness / "composed").is_dir():
        print("composed files are missing: run python3 tools/build_harness.py first", file=sys.stderr)
        return 1
    files = plan(args.harness)
    for rel, src in files.items():
        if not src.is_file():
            print("missing source %s: run python3 tools/build_harness.py" % src.relative_to(ROOT).as_posix(), file=sys.stderr)
            return 1
    target = Path(args.target)
    if not args.apply:
        for rel in sorted(files):
            print("would write " + rel)
    else:
        if not args.force:
            for rel in sorted(files):
                if (target / rel).exists():
                    print("refusing to overwrite %s (use --force)" % rel, file=sys.stderr)
                    return 1
        for rel in sorted(files):
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            backup = dest.with_name(dest.name + ".kumite-bak")
            if dest.exists() and not backup.exists():       # only reached with --force; never replace an earlier backup
                backup.write_bytes(dest.read_bytes())
                print("saved " + backup.relative_to(target).as_posix())
            dest.write_bytes(files[rel].read_bytes())
            print("wrote " + rel)
    if args.harness == "claude-code":
        print("")
        print("A plugin install is the preferred route and registers the hooks:")
        print("  claude plugin marketplace add alecuvalentin22/kumite")
        print("  claude plugin install kumite@kumite")
    return 0


if __name__ == "__main__":
    sys.exit(main())
