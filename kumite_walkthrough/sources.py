"""The change a tour is about, read once into one result (spec 3.3 to 3.5): range, worktree or staged."""
import collections
import errno
import hashlib
import os

from kumite_walkthrough import Problem, diff, gitrun, snapshot, untracked
from kumite_walkthrough.model import shown
from kumite_walkthrough.term import said

NO_COMMIT = "no commit yet: worktree and staged need HEAD"
UNMERGED = "unmerged paths: resolve the conflict first"
# No such file: ELOOP can only come from a folder of the path, and git does not look behind a link either.
_GONE = (errno.ENOENT, errno.ENOTDIR, errno.ELOOP)
_Pass = collections.namedtuple("_Pass", "text files not_compared")


class Source(collections.namedtuple("Source", "source base head text sha256 hunks files not_compared")):
    """source: range, worktree or staged. base, head: full commit ids; head is None but for a range.
    text: the canonical bytes, sha256 their hash, hunks a tuple of diff.Hunk. files: every known file
    path (3.7, R10 step 4), written as in the ids. not_compared: worktree only, the sorted paths whose
    file git was told not to look at, so that an edit there is not in the text."""
    __slots__ = ()

    @property
    def ids(self):
        return tuple(h.id for h in self.hunks)


def head_commit(top):
    """The id of HEAD now. "No commit yet" is said only when git knows no such branch."""
    try:
        return gitrun.resolve(top, "HEAD")
    except gitrun.GitExit as err:
        if _unborn(top):
            raise Problem(NO_COMMIT)
        raise err


def _unborn(top):
    try:
        ref = gitrun.one_path(gitrun.read_all(top, ["symbolic-ref", "-q", "HEAD"]))
    except gitrun.GitExit:  # HEAD names no branch, or git may not look for it
        return False
    # a branch that is there and broken gives a complaint, so a Problem
    return not gitrun.read_all(top, ["for-each-ref", "--format=%(refname)", ref])


def _names(top, args, env=None):
    """The paths (bytes) of a git listing made with -z."""
    out = gitrun.read_all(top, args, env)
    if out and not out.endswith(b"\0"):
        raise Problem("git failed: a list of files is cut off")
    return out.split(b"\0")[:-1]


def _tree(top, commit):
    return _names(top, ["ls-tree", "-r", "-z", "--name-only", "--full-tree", commit])


def _index(top, env):
    """{path: tag} of the index; the tags are those of `git ls-files -v`."""
    out = {}
    for row in _names(top, ["ls-files", "-v", "-z"], env):
        tag, path = row[:1], row[2:]
        if tag not in (b"H", b"h", b"S", b"s", b"M", b"m") or row[1:2] != b" " or not path:
            raise Problem("git failed: an unknown line in the list of the index")
        if tag in b"Mm":
            raise Problem(UNMERGED)
        out[path] = tag
    return out


def _on_disk(top, path):
    """Is there a file? One that cannot be looked at is a Problem: git would show it as deleted."""
    try:
        os.lstat(os.path.join(os.fsencode(top), path))
    except OSError as err:
        if err.errno in _GONE:
            return False
        raise Problem("cannot read %s: %s" % (shown(diff.path_text(path)), said(err.strerror)))
    return True


def _content(top, path):
    """The bytes of a tracked binary file of the work tree; never through a link, never from a pipe."""
    flags = os.O_RDONLY
    for name in ("O_NOFOLLOW", "O_NONBLOCK", "O_BINARY"):
        flags |= getattr(os, name, 0)
    try:
        with open(os.open(os.path.join(os.fsencode(top), path), flags), "rb") as handle:
            return handle.read()
    except OSError:  # git has just read it
        raise Problem(untracked.CHANGED)


def _read(top, source, base):
    """One pass: every part of it reads the same private copy of the index."""
    with snapshot.private_index(top) as env:
        index = _index(top, env)

        def blob(path):
            return gitrun.read_diff(top, ["cat-file", "blob", ":0:" + os.fsdecode(path)], env)
        if source == "staged":
            raw = gitrun.objects_diff(top, ["--cached", base], env=env)
            return _Pass(diff.canonical(gitrun.pin(raw, blob)), frozenset(index), ())
        there = {p for p in index if _on_disk(top, p)}
        # For these git compares the index and never the file. A skipped file that is not there is a
        # sparse checkout; one assumed unchanged that is not there is a removal git does not show.
        unseen = {p for p, tag in index.items() if tag != b"H"}
        raw = gitrun.read_diff(top, gitrun.DIFF + [base, "--"], env)
        text = diff.canonical(gitrun.pin(raw, lambda p: blob(p) if p in unseen else _content(top, p)))
        extra = sorted(_names(top, ["ls-files", "--others", "--exclude-standard", "-z"], env))
        text += b"".join(untracked.from_disk(top, p) for p in extra)
        named = sorted(diff.path_text(p) for p in unseen if p in there or index[p] == b"h")
        return _Pass(text, frozenset(index) | {p for p in extra if not p.endswith(b"/")}, tuple(named))


def read(top, source, base=None, head=None):
    """The Source of the work tree with the top folder `top`.

    range: base and head are full commit ids. worktree, staged: HEAD is the base; a `base` that is given
    must be HEAD still. These two are read twice, and HEAD before and after: a difference is a Problem."""
    if source == "range":
        for oid in (base, head):
            if not gitrun.is_commit(top, oid):
                raise Problem("not a commit of this repository: %s" % shown(oid))
        files = set(_tree(top, base)) | set(_tree(top, head))
        found = _Pass(gitrun.range_text(top, base, head), files, ())
    elif source in ("worktree", "staged") and head is None:
        now = head_commit(top)
        if base not in (None, now):
            raise Problem(untracked.CHANGED)
        base = now
        found = _read(top, source, base)
        if _read(top, source, base) != found or head_commit(top) != base:
            raise Problem(untracked.CHANGED)
        found = found._replace(files=found.files | set(_tree(top, base)))
    else:
        raise ValueError("no such source: %s" % source)
    hunks = tuple(h._replace(lines=tuple(h.lines)) for h in diff.parse(found.text))
    return Source(source, base, head, found.text, hashlib.sha256(found.text).hexdigest(), hunks,
                  frozenset(diff.path_text(p) for p in found.files), found.not_compared)
