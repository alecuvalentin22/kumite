#!/usr/bin/env python3
"""Do the declared inputs of a gate match the real ones? (standard library, read-only, no network)

Usage: gate_inputs.py <pins.json>

A gate script calls it first, before anything slow starts. The pins file is one JSON object
with exactly these keys; a path is absolute, or relative to the folder that holds the pins
file (of a link to one: the folder of the file itself):
  version            1
  repo               the top folder of the worktree under test
  base, head         full shas, 40 digits (0-9, a-f)
  files              {"<path>": "<sha256>", ...}, at least one
  addenda            the same form, for files that must also not be empty; {} for none
  go                 {"file": "<path>", "line": "<the exact line, with the full head sha and
                     no other full sha>"}
  environment_check  the same form: the record that the unit's check ran once in the gate's
                     own environment on this head
A gate that has no go or no environment check writes the reason as a string in its place.
It is printed as `not checked: <reason>`.

Checked: HEAD is the head sha; the worktree is clean (untracked files count); the base is an
ancestor of the head; each sha256; each recorded line is there as a whole line. Each input that
held is read a second time, the worktree and then HEAD last. `-h` or `--help` counts only alone.

Exit codes: 0 every pin holds. 1 a pin does not hold: one line for each on stderr, with what
was expected and what was found; an input that is missing or cannot be read counts here, and so
does a git that fails. 2 a usage error, a pins file that cannot be read or has another form, or
a line that could not be written.

Exit 0 is not a gate result: it says only that the gate may start. Check the pins again after
any change. The tool writes no file and changes no pin; a person corrects an old pin by hand.
The content of a file is never printed. What git may still write, fetch or start (a
filter that is added during the check can run): see the limits in docs/gate-inputs.md.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

_KEEP = sys.dont_write_bytecode
sys.dont_write_bytecode = True      # the tool writes nothing
_TOOLS = str(Path(__file__).resolve(strict=True).parent)
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)
from focus_check import Unreadable, list_folder, present  # noqa: E402
from run_usage import Parser, Untrusted, Usage, no_constant, no_duplicates, put  # noqa: E402
from save_answer import from_text, read_file  # noqa: E402
sys.dont_write_bytecode = _KEEP

VERSION = 1
KEYS = ("version", "repo", "base", "head", "files", "addenda", "go", "environment_check")
RECORDS = ("go", "environment_check")
SHA = re.compile("[0-9a-f]{40}")
ANY_SHA = re.compile("(?<![0-9a-f])[0-9a-f]{40}(?![0-9a-f])", re.IGNORECASE)       # git reads capitals too
SHA256 = re.compile("[0-9a-f]{64}")


# ------------------------------------------------------------- the pins file

def real_path(given):
    """The file behind `given`. A link on the way that cannot be read is an error."""
    try:
        found, real = os.stat(given), str(Path(given).resolve(strict=True))
        last = os.lstat(real)
    except (OSError, ValueError, RuntimeError) as err:         # RuntimeError: a link loop in an old Python
        raise Untrusted("cannot find the file (%s)" % type(err).__name__)
    if not os.path.samestat(found, last):
        raise Untrusted("its real path is another file")
    for look in (found, last):
        if look.st_nlink != 1:                 # the same file in another folder would lead to other inputs
            raise Untrusted("it has %d names (hard links), not one" % look.st_nlink)
    return real


def is_text(value):
    return isinstance(value, str) and bool(value.strip())


def exact_keys(holder, keys, what):
    if not isinstance(holder, dict):
        raise Untrusted("%s is not an object" % what)
    missing = [key for key in keys if key not in holder]
    if missing:
        raise Untrusted("%s has no key %s" % (what, ", ".join(missing)))
    if len(holder) != len(keys):               # the unknown name is not printed: the file may be another one
        raise Untrusted("%s has an unknown key; known: %s" % (what, ", ".join(keys)))


def read_pins(path):
    text = from_text(path)
    try:
        pins = json.loads(text, parse_constant=no_constant, object_pairs_hook=no_duplicates)
    except (ValueError, RecursionError):
        raise Untrusted("not JSON, or a key appears twice")
    exact_keys(pins, KEYS, "the pins file")
    if type(pins["version"]) is not int or pins["version"] != VERSION:     # `true` is equal to 1
        raise Untrusted("version is not %d" % VERSION)
    if not is_text(pins["repo"]):
        raise Untrusted("repo is not a path")
    for key in ("base", "head"):
        if not isinstance(pins[key], str) or not SHA.fullmatch(pins[key]):
            raise Untrusted("%s is not a full sha (40 digits, 0-9 and a-f)" % key)
    for key in ("files", "addenda"):
        table = pins[key]
        if not isinstance(table, dict) or not all(
                is_text(name) and isinstance(value, str) and SHA256.fullmatch(value) for name, value in table.items()):
            raise Untrusted("%s is not an object of paths, each with a sha256 (64 digits, 0-9 and a-f)" % key)
    if not pins["files"]:
        raise Untrusted("files names no file")
    for key in RECORDS:
        record = pins[key]
        if isinstance(record, str):
            if not is_text(record):
                raise Untrusted("%s is a string with no reason in it" % key)
            continue
        exact_keys(record, ("file", "line"), key)
        if not is_text(record["file"]) or not is_text(record["line"]) or re.search("[\r\n]", record["line"]):
            raise Untrusted("%s needs a path as file and one line, without a line end, as line" % key)
    return pins


# ----------------------------------------------------------------------- git

def git(folder, *args, codes=(0,), off=()):
    """(exit code, output) of one git command that only reads. It starts no fsmonitor of the repository
    and none of the filters named in `off`. Anything on stderr counts as a failure: so does a graft file."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env.update(LC_ALL="C", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",      # no index write, no network
               GIT_TRACE2="0", GIT_TRACE2_EVENT="0", GIT_TRACE2_PERF="0")      # no trace that a configuration asks for
    options = ["-c", "core.fsmonitor=false", "-c", "core.trustctime=true", "-c", "core.checkStat=default",
               "-c", "advice.graftFileDeprecated=true"] + [word for name in off for key in (
        ".clean=", ".process=", ".required=false") for word in ("-c", name + key)]
    try:
        done = subprocess.run(["git", "--no-replace-objects"] + options + ["-C", folder] + list(args), env=env,
                              timeout=10, stdin=subprocess.DEVNULL, capture_output=True)
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        raise Untrusted("%s: git did not run (%s)" % (folder, type(err).__name__))
    if done.returncode not in codes or done.stderr:
        raise Untrusted("%s: git %s failed (exit %d)" % (folder, args[0], done.returncode))
    return done.returncode, os.fsdecode(done.stdout)


def filters(folder):
    """The `filter.<name>` sections of the configuration; `git status` can start their programs."""
    keys = git(folder, "config", "-z", "--name-only", "--get-regexp", r"^filter\.", codes=(0, 1))[1].split("\0")
    names = {key.rpartition(".")[0] for key in keys if key.count(".") > 1}
    if any("=" in name for name in names):     # `-c` would set another key
        raise Untrusted("%s: a git filter has a `=` in its name, so it cannot be turned off" % folder)
    return tuple(sorted(names))


def not_top(folder, top):
    """None if `top`, as git gives it, is this folder; a folder below it may be what is left of another worktree."""
    try:
        return None if os.path.samefile(folder, top) else "%s: not the top of a worktree" % folder
    except (OSError, ValueError) as err:
        raise Untrusted("%s: cannot compare the folder (%s)" % (folder, type(err).__name__))


def changes(folder):
    """The lines of `git status`; a checked-out submodule is asked by itself, since it has its own configuration."""
    lines = git(folder, "status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=dirty",
                off=filters(folder))[1].splitlines()
    if lines:
        return lines
    for entry in git(folder, "ls-files", "-s", "-z")[1].split("\0"):
        mode, _, name = entry.partition("\t")
        part = os.path.join(folder, name)
        try:
            if not mode.startswith("160000 "):
                continue
            if present(os.path.join(part, ".git")):
                wrong = not_top(part, git(part, "rev-parse", "--show-toplevel")[1].rstrip("\n"))
                lines += [wrong] if wrong else changes(part)
            elif present(part) and list_folder(part):
                lines.append("%s: a submodule folder with files but no .git" % part)
        except Unreadable:                     # only a proven "not there" is no checkout
            raise Untrusted("%s: cannot see whether the submodule is checked out" % part)
    return lines


# ----- pins: each check returns None when the pin holds, else what was found in place of the expected thing

def check_head(repo, head):
    top, _, found = git(repo, "rev-parse", "--show-toplevel", "HEAD^{commit}")[1].rstrip("\n").rpartition("\n")
    return not_top(repo, top) or (None if found == head else found)


def check_clean(repo):
    lines = changes(repo)
    return "%d changed or untracked, the first: %s" % (len(lines), lines[0]) if lines else None


def check_base(repo, base, head):
    code, out = git(repo, "rev-parse", "-q", "--verify", base + "^{commit}", codes=(0, 1))
    if code or out.strip() != base:
        return "no such commit"
    apart = git(repo, "merge-base", "--is-ancestor", base, head, codes=(0, 1))[0]
    return "a commit that is no ancestor" if apart else None


def check_file(path, sha256, may_be_empty):
    data = read_file(path)
    if not data and not may_be_empty:
        return "an empty file"
    found = hashlib.sha256(data).hexdigest()
    return None if found == sha256 else found


def check_record(path, line, head):
    if not re.search("(?<![0-9A-Za-z])%s(?![0-9A-Za-z])" % head, line):
        return "a pinned line without that sha"
    if any(sha.lower() != head for sha in ANY_SHA.findall(line)):
        return "a pinned line that names another full sha too"
    data, line = read_file(path), line.encode("utf-8", "surrogatepass")
    if line in [found[:-1] if found.endswith(b"\r") else found for found in data.split(b"\n")]:
        return None
    return "only a part of a longer line" if line in data else "no such line"


def checks(pins, folder):
    """(pin, what is expected, function, arguments) for each pin that is checked."""
    def place(path):
        return os.path.join(folder, path)
    repo, base, head = place(pins["repo"]), pins["base"], pins["head"]
    yield "head", head, check_head, (repo, head)
    yield "worktree", "no change", check_clean, (repo,)
    yield "base", "%s, an ancestor of the head" % base, check_base, (repo, base, head)
    for key in ("files", "addenda"):
        for path, sha256 in pins[key].items():
            yield "%s %s" % (key, path), sha256, check_file, (place(path), sha256, key == "files")
    for key in RECORDS:
        if isinstance(pins[key], dict):
            path, line = pins[key]["file"], pins[key]["line"]
            yield "%s %s" % (key, path), "the recorded line with %s" % head, check_record, (place(path), line, head)


def compare(pins, folder):
    """(number of pins checked, one line for each that does not hold)."""
    todo, bad = list(checks(pins, folder)), {}
    for pin, expected, check, args in todo + todo[2:] + todo[1::-1]:      # what can change again, the head last
        try:
            found = None if pin in bad else check(*args)
        except Untrusted as err:
            found = err.reason
        if found is not None:
            bad[pin] = "%s: expected %s, found %s" % (pin, expected, found)
    return len(todo), list(bad.values())


# ---------------------------------------------------------------------- main

def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    path = None
    try:
        if argv in (["-h"], ["--help"]):
            return 0 if all([put(sys.stdout, line) for line in __doc__.strip().split("\n")]) else 2
        if "-h" in argv or "--help" in argv:
            raise Usage("--help goes alone")
        parser = Parser(prog="gate_inputs.py", allow_abbrev=False, add_help=False)
        parser.add_argument("pins")
        path = parser.parse_args(argv).pins
        path = real_path(path)                 # `..` after a link is not the folder before it
        pins = read_pins(path)
        count, bad = compare(pins, os.path.dirname(path))
    except Usage as err:
        reason = "usage error: %s" % err
    except Untrusted as err:
        reason = err.reason if err.reason.startswith(path + ": ") else "%s: %s" % (path, err.reason)
    except Exception as err:                   # fail closed: no traceback, no text of a file
        reason = "internal: %s" % type(err).__name__
    else:
        written = [put(sys.stdout, "%s: not checked: %s" % (key, pins[key])) for key in RECORDS
                   if isinstance(pins[key], str)]
        written += [put(sys.stderr, "refused: " + line) for line in bad]
        if not bad:
            line = "ok: %d pins hold for %s; this is not a gate result" % (count, pins["head"])
            written.append(put(sys.stdout, line))
        return 2 if not all(written) else 1 if bad else 0
    put(sys.stderr, "error: " + reason)
    return 2


if __name__ == "__main__":
    # put() has flushed every line; a second flush at shutdown could change the exit code
    os._exit(main())
