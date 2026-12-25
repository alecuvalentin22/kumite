"""Which change is meant (spec 4.3), and where its tour file is (3.1)."""
import collections
import os

from kumite_walkthrough import Problem, gitrun, sources
from kumite_walkthrough.model import shown
from kumite_walkthrough.term import said

# The arguments of sources.read after the top folder.
Selection = collections.namedtuple("Selection", "source base head")


def choose(top, base=None, head=None, since=None, commit=None, worktree=False, staged=False):
    """The Selection for the flags of `hunks`. Each name is resolved once; only ids are used after that."""
    ways = [base is not None, since is not None, commit is not None, bool(worktree), bool(staged)]
    if sum(ways) != 1:
        raise Problem("give exactly one of --base with --head, --since, --commit, --worktree or --staged")
    if base is not None and head is None:
        raise Problem("--base needs --head")
    if head is not None and base is None and since is None:
        raise Problem("--head goes with --base or --since only")
    if worktree or staged:
        return Selection("worktree" if worktree else "staged", sources.head_commit(top), None)
    if commit is not None:
        tip = _resolve(top, commit)
        return Selection("range", _parent(top, tip, commit), tip)
    if since is not None:
        head = "HEAD" if head is None else head
        first, tip = _resolve(top, since), _resolve(top, head)
        return Selection("range", _merge_base(top, first, tip, since, head), tip)
    return Selection("range", _resolve(top, base), _resolve(top, head))


def _resolve(top, name):
    try:
        return gitrun.resolve(top, name)
    except gitrun.GitExit as err:  # git does not say which name it could not read
        raise Problem("%s (%s)" % (err, shown(name)))


def _merge_base(top, first, tip, since, head):
    try:
        out = gitrun.run(top, ["merge-base", first, tip])
    except gitrun.GitExit as err:
        if err.silent == 1:  # the answer "none"; a failure has a reason or another status
            raise Problem("no merge base for %s and %s" % (shown(since), shown(head)))
        raise
    return out.decode("ascii", "replace").strip()


def _parent(top, tip, name):
    """The first parent, from the commit itself: git log hides the parents at the edge of a shallow clone."""
    lines = gitrun.run(top, ["cat-file", "commit", tip]).split(b"\n\n", 1)[0].split(b"\n")
    parents = [ln[len(b"parent "):].decode("ascii", "replace") for ln in lines if ln.startswith(b"parent ")]
    if not parents:
        raise Problem("commit %s has no parent; a root commit cannot be toured" % shown(name))
    if not gitrun.is_commit(top, parents[0]):
        raise Problem("the parent of commit %s is not in this repository (a shallow clone?)" % shown(name))
    return parents[0]


def _folder(top):
    return os.path.abspath(os.path.join(top, gitrun.one_path(gitrun.run(top, ["rev-parse", "--git-path", "kumite"]))))


def tour_path(top, source, base, head=None):
    """The default tour file of this source and these full ids: in the git folder, so never in a diff."""
    key = "-".join([source, base[:12]] + ([head[:12]] if source == "range" else []))
    return os.path.join(_folder(top), "tour-%s.json" % key)


def find_tour(top):
    """The one tour file in the default folder. A folder that cannot be listed is not an empty one."""
    folder = _folder(top)
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        names = []
    except OSError as err:
        raise Problem("cannot read %s: %s" % (shown(folder), said(err.strerror)))
    found = [n for n in names if n.startswith("tour-") and n.endswith(".json")]
    if not found:
        raise Problem("no tour file at %s" % shown(os.path.join(folder, "tour-*.json")))
    if len(found) > 1:
        raise Problem("%d tour files in %s; give FILE" % (len(found), shown(folder)))
    return os.path.join(folder, found[0])
