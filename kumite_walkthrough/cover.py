"""The check (spec 3.7): the five stages in order, over one read of the change, into one Result."""
import collections
import os
import re

from kumite_walkthrough import Problem, gitrun, ids, model, refs, select, snapshot, sources, term, textpath
from kumite_walkthrough.model import Error, shown

CAP = 200  # error lines that are printed
STALE = Error("E-STALE", "diff_sha256", "the change is not the one this tour was written for; run hunks again")

# claims: {hunk id: the indexes of the stops that claim it, in tour order}, one entry for every hunk of
# the diff, in diff order. unclaimed: the ids no stop claims, in diff order.
Coverage = collections.namedtuple("Coverage", "claims unclaimed")


class Result(collections.namedtuple("Result", "errors stage tour source coverage not_compared holding")):
    """What every output is made from; none of them computes any of this again.

    errors: sorted, all of them. stage: the one that failed (1 to 5), 0 when none did. not_compared: that of
    the source as it is, None when no source was read. tour, source, coverage (a Coverage) and holding (the
    ids of the open blocker and important findings, R12) are None when nothing may be shown (4.6)."""
    __slots__ = ()

    @property
    def ok(self):
        return not self.errors

    @property
    def may_show(self):
        """False after an error of stage 1 to 4: then no output is made at all."""
        return self.stage in (0, 5)

    @property
    def ready(self):
        return self.ok and not self.holding


def _key(error):
    """Code, then location with array indexes as numbers. An index is compared as (length, digits): an unknown
    key can hold more digits than int() takes. The errors of R8 keep their order, see _unclaimed."""
    if error.code == "E-HUNK-UNCLAIMED":
        return error.code, []
    bits = re.split(r"\[([0-9]+)\]", error.location)
    bits[1::2] = [(len(d.lstrip("0")), d.lstrip("0")) for d in bits[1::2]]
    return error.code, bits


def lines(errors):
    """The errors as they are printed, one line each: at most CAP, then how many more there are."""
    out = ["%s %s: %s" % e for e in errors[:CAP]]
    return out + ["... and %d more" % (len(errors) - CAP)] if len(errors) > CAP else out


def _commits(top, tour):
    """R4 E-REF. A HEAD that cannot be read is a Problem."""
    if tour["source"] == "range":
        return [Error("E-REF", key, "%s is not a commit of this repository" % tour[key])
                for key in ("base", "head") if not gitrun.is_commit(top, tour[key])]
    if tour["base"] == sources.head_commit(top):
        return []
    known = gitrun.is_commit(top, tour["base"])
    return [Error("E-REF", "base", "%s is not %s" % (tour["base"], "HEAD now" if known else "a commit of this repository"))]


def _itself(top, tour, path):
    """R4 E-SELF: is the tour file one of the untracked files that are part of a worktree diff? Files are
    compared by identity, so a link or another spelling of the name is no way round it."""
    if tour["source"] != "worktree" or path is None:
        return []

    def stat(name, how=os.lstat):
        try:
            return how(name)
        except OSError as err:  # it was there a moment ago
            raise Problem("cannot read %s: %s" % (shown(os.fsdecode(name)), term.said(err.strerror)))
    mine = [stat(path), stat(path, os.stat)]
    with snapshot.private_index(top) as env:
        loose = sources._names(top, ["ls-files", "--others", "--exclude-standard", "-z"], env)
    for name in loose:
        there = stat(os.path.join(os.fsencode(top), name))
        if any(os.path.samestat(there, m) for m in mine):
            return [Error("E-SELF", shown(os.fsdecode(path)), "this tour file is an untracked file, so it is part of the change "
                          "it describes; save it as %s" % shown(select.tour_path(top, "worktree", tour["base"])))]
    return []


def _claims(tour, hunks):
    """R6, R7 and the Coverage. An id claimed by more stops than one is one error, at the second of them; an
    unknown id is R6's business alone."""
    where, errors = {h.id: [] for h in hunks}, []
    for i, stop in enumerate(tour["stops"]):
        for j, hid in enumerate(stop["hunks"]):
            if hid in where:
                where[hid].append((i, j))
            else:
                errors.append(Error("E-HUNK-UNKNOWN", "stops[%d].hunks[%d]" % (i, j), "%s is not a hunk of this diff" % shown(hid)))
    for hid, spots in where.items():
        if len(spots) > 1:
            errors.append(Error("E-HUNK-TWICE", "stops[%d].hunks[%d]" % spots[1], "%s is claimed by more than one stop: %s"
                                % (shown(hid), ", ".join(tour["stops"][i]["id"] for i, _ in spots))))
    claims = {hid: tuple(i for i, _ in spots) for hid, spots in where.items()}
    return errors, Coverage(claims, tuple(hid for hid, stops in claims.items() if not stops))


def _unclaimed(coverage, hunks):
    """R8, sorted by hunk id: by path, then by number (#2 before #10)."""
    left = [h for h in hunks if not coverage.claims[h.id]]
    return [Error("E-HUNK-UNCLAIMED", shown(h.id), "no stop claims this hunk") for h in sorted(left, key=lambda h: (h.path, h.n, h.id))]


def _against(tour, source):
    """Stage 5: the sorted errors, and the Coverage."""
    errors, coverage = _claims(tour, source.hunks)
    errors += (_unclaimed(coverage, source.hunks) + refs.focus(tour, source.hunks)
               + textpath.check(tour, source.files, source.hunks) + refs.findings(tour, source.hunks))
    return tuple(sorted(errors, key=_key)), coverage


def again(result):
    """A Result that may be shown, with the names in its errors as the stream of now can write them (model.writing_to):
    the check itself ran for the terminal."""
    return result._replace(errors=_against(result.tour, result.source)[0])


def check(repo, raw, path=None):
    """The Result for the bytes of a tour file, in the work tree that holds `repo`. path: where the bytes were
    read from, None for standard input. A stage runs only when no earlier one had an error, so a tour that
    fails stage 1 or 2 needs no git. What cannot be read is a Problem, never a Result."""
    not_compared = None

    def stop(stage, errors):
        return Result(tuple(sorted(errors, key=_key)), stage, None, None, None, not_compared, None)
    tour, errors = model.load(raw)
    if errors:
        return stop(1, errors)
    errors = model.validate(tour)
    errors += ids.check(tour, errors)
    if errors:
        return stop(2, errors)
    top = gitrun.top(repo)
    errors = _commits(top, tour) + _itself(top, tour, path)
    if errors:
        return stop(3, errors)
    source = sources.read(top, tour["source"], tour["base"], tour.get("head"))
    not_compared = source.not_compared
    if source.sha256 != tour["diff_sha256"]:
        return stop(4, [STALE])
    errors = refs.masked(tour, source.hunks)
    if errors:
        return stop(4, errors)
    errors, coverage = _against(tour, source)
    holding = tuple(f["id"] for f in tour["findings"] if f["state"] == "open" and f["level"] in ("blocker", "important"))
    return Result(errors, 5 if errors else 0, tour, source, coverage, not_compared, holding)
