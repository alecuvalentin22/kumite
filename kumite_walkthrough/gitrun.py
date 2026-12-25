"""Run git the pinned way (spec 3.3, 3.4): the top folder, the environment, names to ids, the range text."""
import hashlib
import os
import re
import subprocess

from kumite_walkthrough import Problem, diff

REMOVED = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
           "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_PREFIX", "GIT_CONFIG_PARAMETERS",
           "GIT_CONFIG_COUNT", "GIT_EXTERNAL_DIFF", "GIT_DIFF_OPTS")
# The diff command of 3.4 up to the revisions; callers add them and the `--`.
DIFF = ["--no-pager", "-c", "core.quotepath=off", "-c", "core.bigFileThreshold=512m",
        "-c", "diff.suppressBlankEmpty=false", "-c", "diff.noprefix=false", "-c", "diff.mnemonicPrefix=false",
        "-c", "diff.relative=false", "diff", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames",
        "--diff-algorithm=myers", "--no-indent-heuristic", "--full-index", "--src-prefix=a/",
        "--dst-prefix=b/", "--ignore-submodules=none", "--submodule=short", "--inter-hunk-context=0",
        "-U3", "-O" + os.devnull]
_WHO = {"NAME": "Kumite Test", "EMAIL": "kumite-test", "DATE": "2026-01-01T00:00:00+0000"}


def git_env(environ=None):
    """The user's environment, with the location variables removed and the two settings of 3.4 set."""
    out = {k: v for k, v in (os.environ if environ is None else environ).items() if k not in REMOVED}
    out.update(GIT_OPTIONAL_LOCKS="0", LC_ALL="C")
    return out


def clean_env(home, environ=None):
    """An environment made from nothing (4.18): PATH from the caller, every user file out of reach."""
    src = os.environ if environ is None else environ
    out = {k: src[k] for k in ("PATH", "SYSTEMROOT") if k in src}
    out.update(HOME=home, USERPROFILE=home, XDG_CONFIG_HOME=home, GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_SYSTEM=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_ATTR_NOSYSTEM="1", TZ="UTC")
    for who in ("AUTHOR", "COMMITTER"):
        out.update({"GIT_%s_%s" % (who, k): v for k, v in _WHO.items()})
    return out


def run(top, args, env=None, stdin=None):
    """One git call: an argument list, no shell, in the top folder. Returns stdout bytes."""
    try:
        done = subprocess.run(["git"] + list(args), cwd=top, env=env or git_env(), input=stdin,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except OSError as err:
        raise Problem("git failed: %s" % err)
    if done.returncode:
        first = done.stderr.decode("utf-8", "replace").strip().split("\n")[0]
        raise Problem("git failed: " + first)
    return done.stdout


def top(repo):
    """The top folder of the work tree that holds `repo` (4.1)."""
    try:
        out = run(repo, ["rev-parse", "--show-toplevel"]).decode("utf-8", "surrogateescape").strip()
    except (Problem, OSError):
        out = ""
    if not out:
        raise Problem("not a git work tree: %s" % repo)
    return os.path.normpath(out)


def resolve(folder, name):
    """A branch, tag or short id to the full id of a commit (3.3). Called once per name."""
    return run(folder, ["rev-parse", "--verify", "--end-of-options", name + "^{commit}"]).decode().strip()


def is_commit(folder, oid):
    """True when `git cat-file -t` prints exactly `commit` for this id (3.3, check side)."""
    try:
        return run(folder, ["cat-file", "-t", oid]).decode().strip() == "commit"
    except Problem:
        return False


def pin(text, new_side):
    """The binary pin (3.4): after each file block with no @@ line and a `Binary files ` line, add
    `kumite-content-sha256 <hex or ->`. new_side(path bytes) gives the new-side bytes; a removal is `-`."""
    out = []
    for seg in re.split(rb"(?m)^(?=diff --git )", text):
        found = re.search(rb"(?m)^Binary files .* and (.*) differ\n", seg)
        if found and not re.search(rb"(?m)^@@ ", seg):
            lines = seg.split(b"\n")
            block = diff._Block(lines[0])
            block.head = lines[1:]
            data = None if found.group(1) == b"/dev/null" else new_side(block.path())
            seg += b"kumite-content-sha256 " + (hashlib.sha256(data).hexdigest().encode() if data is not None else b"-") + b"\n"
        out.append(seg)
    return b"".join(out)


def range_text(folder, base, head):
    """The canonical text of the diff between two commit ids (3.4)."""
    raw = run(folder, DIFF + [base, head, "--"])
    return diff.canonical(pin(raw, lambda p: run(folder, ["cat-file", "blob", "%s:%s" % (head, os.fsdecode(p))])))
