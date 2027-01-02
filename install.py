#!/usr/bin/env python3
"""Install the kumite harness files into a project.

Usage: python3 install.py --harness {claude-code,copilot,codex} [--target DIR] [--apply] [--force]
       python3 install.py --harness codex --skills --target PROJECT [--apply] [--force]

For codex there are two installs. Without --skills: the guard hook, and the target is the Codex home (default: $CODEX_HOME,
else ~/.codex), not a project folder. With --skills: the skills, the role texts and the lead's page go into PROJECT/.agents/;
the target must be named and must be a folder that exists.
A link below the target is never written through, also with --force: the run stops before any write.
--force overwrites a changed file only when its bytes stand in a regular <name>.kumite-bak beside it.
All files are looked at before the first write. If a later write or backup fails, the files before it stay written.
"""
import argparse
import json
import os
import shlex
import stat
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SKILLS = ["quick-lane", "correct", "handover", "spar", "split", "conduct", "integrate", "arbiter", "budget", "oversee", "walkthrough", "move", "kumite"]
AGENTS = ["implementer", "reviewer", "researcher"]
CAME_SINCE = "stopped before %s: a file came there during the run; it is not touched"


def codex_hooks_text(guard_hook):
    """The ``hooks.json`` text for Codex, with the command pointing at ``guard_hook``."""
    text = (ROOT / "harnesses" / "codex" / "hooks.json").read_text(encoding="utf-8")
    data = json.loads(text)
    for entries in data["hooks"].values():
        for entry in entries:
            for handler in entry["hooks"]:
                handler["command"] = handler["command"].replace("{guard_hook}", shlex.quote(str(guard_hook)))
    return json.dumps(data, indent=2) + "\n"


def plan(harness, target=None, skills=False):
    """Return {relative target path: source Path, or the bytes to write}."""
    comp = ROOT / "harnesses" / harness / "composed"
    if harness == "claude-code":
        m = {".claude/agents/%s.md" % a: comp / "agents" / (a + ".md") for a in AGENTS}
        m.update({".claude/skills/%s/SKILL.md" % s: comp / "skills" / s / "SKILL.md" for s in SKILLS})
        return m
    if harness == "codex" and skills:
        m = {".agents/skills/%s/SKILL.md" % s: comp / ".agents" / "skills" / s / "SKILL.md" for s in SKILLS}
        m.update({".agents/kumite/agents/%s.md" % a: comp / ".agents" / "kumite" / "agents" / (a + ".md") for a in AGENTS})
        m[".agents/kumite/lead.md"] = comp / ".agents" / "kumite" / "lead.md"
        return m
    if harness == "codex":
        hook = Path(target).resolve() / "kumite" / "hooks" / "guard_hook.py"
        m = {"hooks.json": codex_hooks_text(hook).encode("utf-8"),
             "kumite/hooks/guard_hook.py": ROOT / "hooks" / "guard_hook.py"}
        for p in (ROOT / "guard").glob("*.py"):
            m["kumite/guard/" + p.name] = p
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


def _look(path):
    """True when something is at `path`, False when nothing is, and for a link the path it holds.

    Only "not found" means that nothing is there; any other error comes out."""
    try:
        mode = os.lstat(str(path)).st_mode
    except FileNotFoundError:
        return False
    return os.readlink(str(path)) if stat.S_ISLNK(mode) else True       # an error here is one: the link was there


def blocked(target, files):
    """Why nothing may be written, or None: a link among the paths below the target, or one that cannot be looked at."""
    there = {}                                      # each path looked at once: is something there?
    for rel in sorted(files):
        dest = target / rel
        folders = [target / p for p in reversed(Path(rel).parents) if p.parts]
        for path in folders + [dest, dest.with_name(dest.name + ".kumite-bak")]:
            if path not in there:
                try:
                    there[path] = _look(path)
                except OSError as exc:
                    return "cannot look at %s (%s): nothing is written" % (path, exc.__class__.__name__)
            if there[path] not in (True, False):
                return "refusing to write through the link %s -> %s" % (path, there[path])
            if not there[path] and path in folders:
                break                               # nothing can be below a folder that is not there
    return None


def text_of(src):
    """The bytes that the kit writes for one value of `plan`."""
    return src if isinstance(src, bytes) else src.read_bytes()


def difference(path, new):
    """None when nothing or a file with the bytes `new` is at `path`, else what stands there. Only a regular file is opened."""
    try:
        if not _look(path):
            return None
        if not stat.S_ISREG(os.lstat(str(path)).st_mode):
            return "something that is not a regular file"
        return None if path.read_bytes() == new else "a different file"
    except OSError:
        return "a file that cannot be read"


def unsaved(dest, new, saved=False):
    """Why overwriting `dest` with `new` would lose what stands there, or None.

    A backup that is not there is a reason only when `saved` says that it was made."""
    backup = dest.with_name(dest.name + ".kumite-bak")
    found = difference(dest, new)
    if found is None:
        return None
    if found != "a different file":
        return "%s stands there" % found
    try:
        if _look(backup):
            found = difference(backup, dest.read_bytes())
            if found == "a different file":
                return "it differs from the earlier %s; move or delete that backup first" % backup.name
            if found:
                return "%s stands at %s, so it is no copy; move that away first" % (found, backup.name)
            if os.path.samefile(str(dest), str(backup)):
                return "%s is the same file under a second name, so it is no copy; move that away first" % backup.name
        elif saved:
            return "%s is not there" % backup.name
        names = os.lstat(str(dest)).st_nlink
        if names != 1:
            return ("it has %d names (hard links), so writing here would change the file under its other names too; "
                    "put a copy of it in its place first" % names)
    except OSError as exc:
        return "it cannot be compared with %s, %s" % (backup.name, exc.__class__.__name__)
    return None


class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        if sys.version_info >= (3, 14):      # from here on argparse colours its text in a terminal
            kwargs["color"] = False
        super().__init__(**kwargs)


def main(argv=None):
    ap = Parser(description="Install kumite harness files.")
    ap.add_argument("--harness", required=True, choices=["claude-code", "copilot", "codex"])
    ap.add_argument("--target", default=None,
                    help="project folder (codex without --skills: the Codex home, default $CODEX_HOME or ~/.codex)")
    ap.add_argument("--skills", action="store_true",
                    help="codex only: install the skills into the project folder --target, not the guard into the Codex home")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args(argv)
    if args.skills and args.harness != "codex":
        ap.error("--skills is for --harness codex only")
    if args.skills and args.target is None:
        ap.error("--skills needs --target PROJECT")
    guard_only = args.harness == "codex" and not args.skills
    if args.target is None:
        args.target = (os.environ.get("CODEX_HOME") or str(Path.home() / ".codex")) if args.harness == "codex" else "."
    if args.skills and not os.path.isdir(args.target):
        print("%s is not a folder that exists: nothing is written" % args.target, file=sys.stderr)
        return 1
    if not guard_only and not (ROOT / "harnesses" / args.harness / "composed").is_dir():
        print("composed files are missing: run python3 tools/build_harness.py first", file=sys.stderr)
        return 1
    files = plan(args.harness, args.target, args.skills)
    for rel, src in files.items():
        if isinstance(src, Path) and not src.is_file():
            print("missing source %s: run python3 tools/build_harness.py" % src.relative_to(ROOT).as_posix(), file=sys.stderr)
            return 1
    target = Path(args.target)
    if args.harness == "codex":
        print("target: " + str(target))
    problem = blocked(target, files)
    if problem:
        print(problem, file=sys.stderr)
        return 1
    if not args.apply:
        for rel in sorted(files):
            found = difference(target / rel, text_of(files[rel]))
            print("would write " + rel + (" (%s stands there)" % found if found else ""))
    else:
        if not args.force:
            for rel in sorted(files):
                try:
                    there = _look(target / rel)
                except OSError as exc:
                    print("cannot look at %s (%s): nothing is written" % (rel, exc.__class__.__name__), file=sys.stderr)
                    return 1
                if there:
                    print("refusing to overwrite %s (use --force)" % rel, file=sys.stderr)
                    return 1
        for rel in sorted(files):          # all are looked at before the first write
            problem = unsaved(target / rel, text_of(files[rel]))
            if problem:
                print("refusing to overwrite %s: %s" % (rel, problem), file=sys.stderr)
                return 1
        for rel in sorted(files):
            dest, new = target / rel, text_of(files[rel])
            dest.parent.mkdir(parents=True, exist_ok=True)
            backup = dest.with_name(dest.name + ".kumite-bak")
            try:
                there = _look(dest)
                if there and not args.force:                            # it was not there at the first look
                    raise FileExistsError
                if there and dest.read_bytes() == new:                  # never opened for writing: it can have other names
                    print("unchanged %s (it holds the kit's text)" % rel)
                    continue
                save = there and not _look(backup)                      # only reached with --force
            except FileExistsError:
                print(CAME_SINCE % rel, file=sys.stderr)
                return 1
            except OSError as exc:
                print("stopped before %s: cannot look at it or its backup, %s" % (rel, exc.__class__.__name__), file=sys.stderr)
                return 1
            if save:
                with open(str(backup), "xb") as f:                      # x: never over something that came there since
                    f.write(dest.read_bytes())
                print("saved " + backup.relative_to(target).as_posix())
            problem = unsaved(dest, new, saved=True)                    # reads the backup back
            if problem:
                print("stopped before %s: %s" % (rel, problem), file=sys.stderr)
                return 1
            if there:
                dest.write_bytes(new)
            else:
                try:
                    with open(str(dest), "xb") as f:                     # x: as for the backup
                        f.write(new)
                except FileExistsError:
                    print(CAME_SINCE % rel, file=sys.stderr)
                    return 1
            print("wrote " + rel)
    if args.harness == "claude-code":
        print("")
        print("A plugin install is the preferred route and registers the hooks:")
        print("  claude plugin marketplace add alecuvalentin22/kumite")
        print("  claude plugin install kumite@kumite")
    if args.skills and args.apply:
        print("")
        print("To start: run `codex` in %s and say: use kumite: <the job>" % os.path.realpath(str(target)))
        print("If it asks for the kit checkout, it is %s" % ROOT)
    if guard_only:
        print("")
        print("Codex lists a new hook as untrusted: review and trust it inside Codex before it can run.")
        print("An existing hooks.json is never merged: with --force a changed one is saved as hooks.json.kumite-bak first.")
        print("If hooks.json.kumite-bak already exists and hooks.json differs from both it and the kit's text, --force refuses.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
