#!/usr/bin/env python3
"""Kit version check (standard library only, read-only, no network).

  kit_version_check.py --harness claude-code|codex|copilot [--kit-root <folder>]
                       [--focus <folder>] [--brief <file> ...]

It reads the installed kit version and warns when a focus folder or a brief names an
older kit. At least one of --focus and --brief is required.

Installed version: with --kit-root, the manifest in that folder (claude-code
.claude-plugin/plugin.json, copilot .github/plugin/plugin.json, codex both, which must
agree). Without it, claude-code reads every `kumite@` entry of
~/.claude/plugins/installed_plugins.json (all must give one version); codex and copilot
then stop with `no installed plugin found`. The tool also reads its own kit's manifest;
a version older than the installed one is a warning.

--focus reads charter.md, log.md, next.md, HANDED-BACK and every file in briefs/.
units.md is not read, so the brief of a finished unit that names an older kit warns
too; the main session judges it. --brief names a brief outside the folder.

A field is a line start `Kit: <value>` or `- Kit: <value>`; the value ends at the first
space and the last field of a file counts. `copy` names no version and is not compared.
A charter or brief with no field is a warning, and so is a last field line in another form
(`Kit:0.1.8`, an empty `Kit:`). A path part `kumite/<x.y.z>` lower than the installed
version is a warning (in log.md only below its last field). The part ends at `/`, a space,
a quote, a backquote, `)`, `]`, `}`, `|`, `*`, `<`, `>`, `#`, `&`, a backslash, `->` or the
line end, and a run of dots or one `,`, `:` or `;` before that end is not part of it. So
`0.1.8-`, `0.1.8+local`, `0.1.8-backup` and a four-part version are other folders and do not
count.
A charter or brief with no `Kit:` line warns too, so a focus folder made before 0.1.9
gives exit 1 at each run.

The tool does not judge a `Kit kept:` exception. Such a line changes no finding and no
exit code. Each line of log.md that holds the words `Kit kept` (any case, any markup) is
printed on stdout as `note: log.md:<line>: <text>`. While a chain stays on the older kit,
or an old brief names one, exit 1 comes back at each run; the main session decides from
the note lines.

Exit codes: 0 nothing older is named, 1 a warning (one line each on stderr), 2 a usage
error or any read failure (one line each on stderr: the path and the error class), or a
line that cannot be written (an encoding, a closed or missing stream).
Exit 2 wins over exit 1.
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

HARNESSES = ("claude-code", "codex", "copilot")
MANIFESTS = {
    "claude-code": (".claude-plugin/plugin.json",),
    "copilot": (".github/plugin/plugin.json",),
    "codex": (".claude-plugin/plugin.json", ".github/plugin/plugin.json"),
}
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
FIELD = re.compile(r"^(?:- )?Kit: (\S+)")
FIELD_LOOSE = re.compile(r"^\s*(?:(?:[-*+>]|[0-9]+[.)])\s*)*[*_`]*kit[*_`]*\s*:", re.IGNORECASE)
KEPT_WORDS = re.compile(r"kit[\W_]+kept", re.IGNORECASE)
# The path part after `kumite/` (read in a lookahead, so `kumite/kumite/0.1.8` matches) ends at the characters in the class; see the docstring.
PATH_PART = re.compile(r"(?<![\w.+@-])kumite/(?=((?:(?!->)[^\s/'\"`)\]}|*<>#&\\])*))")


class Usage(Exception):
    pass


class Stop(Exception):
    """A failure that ends the run at once; it is already recorded."""


class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        if sys.version_info >= (3, 14):      # from here on argparse colours its text in a terminal
            kwargs["color"] = False
        super().__init__(**kwargs)

    def error(self, message):
        raise Usage(message)


def key(version):
    return tuple(int(part) for part in version.split("."))


class Run:
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.notes = []

    def fail(self, path, err, detail=None):
        line = "%s: %s" % (path, type(err).__name__ if err is not None else "CheckError")
        if detail:
            line += ": " + detail
        self.errors.append(line)

    def stop(self, path, detail):
        self.fail(path, None, detail)
        raise Stop()

    def read(self, path):
        try:
            with open(str(path), encoding="utf-8") as handle:
                return handle.read()
        except (OSError, UnicodeDecodeError) as err:
            self.fail(path, err)
            return None

    def listing(self, path):
        try:
            return os.listdir(str(path))
        except OSError as err:
            self.fail(path, err)
            return None


def valid_version(run, path, value):
    if not isinstance(value, str) or not VERSION.fullmatch(value):
        run.stop(path, "`version` is not x.y.z")
    return value


def refuse_constant(name):
    raise ValueError("%s is not JSON" % name)


def load_json(text):
    """Strict JSON: the standard decoder also takes NaN and the infinities."""
    return json.loads(text, parse_constant=refuse_constant)


def manifest_version(run, root, harness):
    versions = []
    for rel in MANIFESTS[harness]:
        path = Path(root) / rel
        text = run.read(path)
        if text is None:
            raise Stop()
        try:
            data = load_json(text)
        except ValueError as err:
            run.fail(path, err, "bad JSON")
            raise Stop()
        if not isinstance(data, dict):
            run.stop(path, "not a JSON object")
        versions.append(valid_version(run, path, data.get("version")))
    if len(set(versions)) != 1:
        run.stop(root, "manifests disagree: " + ", ".join(versions))
    return versions[0]


def registry_version(run):
    home = os.environ.get("HOME")
    if not home:
        run.stop("HOME", "not set")
    path = Path(home) / ".claude" / "plugins" / "installed_plugins.json"
    text = run.read(path)
    if text is None:
        raise Stop()
    try:
        data = load_json(text)
    except ValueError as err:
        run.fail(path, err, "bad JSON")
        raise Stop()
    if not isinstance(data, dict) or not isinstance(data.get("plugins"), dict):
        run.stop(path, "no `plugins` object")
    versions = []
    for name, entries in data["plugins"].items():
        if not name.startswith("kumite@"):
            continue
        if not isinstance(entries, list) or not entries:
            run.stop(path, "`%s` is not a non-empty list" % name)
        for entry in entries:
            if not isinstance(entry, dict):
                run.stop(path, "an entry of `%s` is not an object" % name)
            versions.append(valid_version(run, path, entry.get("version")))
    if not versions:
        run.stop(path, "no `kumite@` entry")
    if len(set(versions)) != 1:
        run.stop(path, "`kumite@` entries disagree: " + ", ".join(sorted(set(versions))))
    return versions[0]


def own_root(run):
    try:
        return Path(__file__).resolve(strict=True).parent.parent
    except (OSError, RuntimeError) as err:
        run.fail(__file__, err)
        raise Stop()


def installed_version(run, harness, kit_root):
    if kit_root is not None:
        return manifest_version(run, kit_root, harness)
    if harness != "claude-code":
        run.stop("--kit-root", "no installed plugin found")
    return registry_version(run)


def last_field(lines):
    """(line number, value) of the last field; the value is None when that line has another form."""
    found = None
    for number, line in enumerate(lines):
        match = FIELD.match(line)
        if match:
            found = (number, match.group(1))
        elif FIELD_LOOSE.match(line):
            found = (number, None)
    return found


def path_versions(line):
    """The versions of the `kumite/<x.y.z>` path parts of one line."""
    for match in PATH_PART.finditer(line):
        part = match.group(1)
        part = re.sub(r"(?:\.+|[,:;])$", "", part)
        if VERSION.fullmatch(part):
            yield part


def scan(run, label, text, installed, role):
    """The warnings of one file. role: charter, brief, log or other."""
    lines = text.splitlines()
    field = last_field(lines)
    warnings = []
    if field is None:
        if role in ("charter", "brief"):
            warnings.append("no kit line")
    else:
        value = field[1]
        if value is None:
            warnings.append("the last `Kit:` line cannot be read (write `Kit: <value>` at line start)")
        elif VERSION.fullmatch(value):
            if key(value) < key(installed):
                warnings.append("older kit %s (installed %s)" % (value, installed))
            elif key(value) > key(installed):
                warnings.append("newer kit %s (installed %s)" % (value, installed))
        elif value == "copy":
            run.notes.append("not compared: %s" % label)
        else:
            warnings.append("unknown kit %s" % value)
    scope = lines[field[0] + 1:] if role == "log" and field is not None else ([] if role == "log" else lines)
    seen = set()
    for line in scope:
        for version in path_versions(line):
            if version not in seen and key(version) < key(installed):
                seen.add(version)
                warnings.append("older kit path kumite/%s (installed %s)" % (version, installed))
    if role == "log":
        for number, line in enumerate(lines, 1):
            if KEPT_WORDS.search(line):
                run.notes.append("note: %s:%d: %s" % (label, number, line.strip()))
    return ["%s: %s" % (label, text) for text in warnings]


def work(run, args):
    installed = installed_version(run, args.harness, args.kit_root)
    run.notes.append("installed %s" % installed)
    own = manifest_version(run, own_root(run), args.harness)
    if key(own) < key(installed):
        run.warnings.append("run from an older kit: this kit is %s, installed is %s" % (own, installed))

    files = []          # (label, text, role)
    focus = args.focus
    if focus is not None:
        listed = run.listing(focus)
        names = set(listed) if listed is not None else set()
        for name, role in (("charter.md", "charter"), ("log.md", "log")):
            if listed is not None and name not in names:
                run.fail(Path(focus) / name, None, "required file is missing")
            elif name in names:
                text = run.read(Path(focus) / name)
                if text is not None:
                    files.append((name, text, role))
        for name in ("next.md", "HANDED-BACK", "briefs"):
            if listed is not None and name not in names:
                run.notes.append("absent: %s" % name)
        for name in ("next.md", "HANDED-BACK"):
            if name in names:
                text = run.read(Path(focus) / name)
                if text is not None:
                    files.append((name, text, "other"))
        if "briefs" in names:
            for name in sorted(run.listing(Path(focus) / "briefs") or []):
                text = run.read(Path(focus) / "briefs" / name)
                if text is not None:
                    files.append(("briefs/" + name, text, "brief"))
    for path in args.brief or []:
        text = run.read(path)
        if text is not None:
            files.append((str(path), text, "brief"))

    for label, text, role in files:
        run.warnings.extend(scan(run, label, text, installed, role))


def parse(argv):
    parser = Parser(prog="kit_version_check.py", description="Warn when a focus folder or brief names an older kit.")
    parser.add_argument("--harness", required=True, choices=HARNESSES)
    parser.add_argument("--kit-root")
    parser.add_argument("--focus")
    parser.add_argument("--brief", nargs="+", action="append")
    args = parser.parse_args(argv)
    args.brief = [path for group in (args.brief or []) for path in group]
    if args.focus is None and not args.brief:
        raise Usage("give --focus or --brief")
    return args


def main(argv=None):
    try:
        args = parse(sys.argv[1:] if argv is None else argv)
    except Usage as err:
        put(sys.stderr, "usage error: %s" % err)
        return 2
    run = Run()
    try:
        work(run, args)
    except Stop:
        return finish(run)
    except Exception as err:
        run.errors.append("internal: %s: %s" % (type(err).__name__, err))
    return finish(run)


def plain(line):
    """The line with each non-ASCII character escaped, so that no output encoding can refuse it."""
    return line.encode("ascii", "backslashreplace").decode("ascii")


def put(stream, line):
    """Write one line; False if the stream refuses it (an encoding, a closed or missing stream)."""
    try:
        stream.write(plain(line) + "\n")
        stream.flush()
    except (OSError, ValueError, AttributeError):
        return False
    return True


def finish(run):
    written = True
    if run.errors:
        for line in run.errors:
            written = put(sys.stderr, "error: %s" % line) and written
        for line in run.notes:
            written = put(sys.stdout, line) and written
        return 2
    for line in run.notes:
        written = put(sys.stdout, line) and written
    for line in run.warnings:
        written = put(sys.stderr, "warning: %s" % line) and written
    if not written:
        return 2
    return 1 if run.warnings else 0


if __name__ == "__main__":
    # put() has flushed every line; a second flush at shutdown could change the exit code
    os._exit(main())
