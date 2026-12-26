"""R9, R11 and R13 (spec 3.7) as pure functions of a checked tour and its hunks (diff.Hunk list)."""
from kumite_walkthrough.model import Error, shown


def own_side(hunks):
    """The side a line with no named side is on, for the hunks of one path (at least one): the new side,
    or the old one when the diff deletes the file. An emptied file still has its new side, with no lines."""
    return "old" if all(h.file == "deleted" for h in hunks) else "new"


def _claimed(stop, by_id):
    """The hunks of a stop that are in the diff; an unknown id is R6's business, not ours."""
    return [by_id[i] for i in stop["hunks"] if i in by_id]


def inside(hunk, side, first, last):
    """Are the lines first to last (not reversed) all in the range of the hunk on that side?"""
    start, count = (hunk.new_start, hunk.new_count) if side == "new" else (hunk.old_start, hunk.old_count)
    return bool(count) and start <= first <= last <= start + count - 1


def focus(obj, hunks):
    """R9: each focus entry names a path and lines inside one hunk the same stop claims, on its side."""
    by_id, found = {h.id: h for h in hunks}, []
    for i, stop in enumerate(obj["stops"]):
        mine = _claimed(stop, by_id)
        for j, entry in enumerate(stop.get("focus", [])):
            at, path = "stops[%d].focus[%d]" % (i, j), entry["path"]
            there = [h for h in mine if h.path == path]
            if not there:
                found.append(Error("E-FOCUS", at, "%s has no hunk that this stop claims" % shown(path)))
            elif not any(inside(h, entry["side"], entry["first"], entry["last"]) for h in there):
                found.append(Error("E-FOCUS", at, "lines %d-%d are not inside one hunk of %s that this stop claims, on the %s side"
                                   % (entry["first"], entry["last"], shown(path), entry["side"])))
    return found


def findings(obj, hunks):
    """R11: every finding is attached to exactly one stop that suits its path and line."""
    by_id, found = {h.id: h for h in hunks}, []
    claims = [_claimed(s, by_id) for s in obj["stops"]]
    attached = {}  # finding id -> {stop index: index of its first entry there}; a repeat is no second stop
    for i, stop in enumerate(obj["stops"]):
        for j, fid in enumerate(stop["finding_ids"]):
            attached.setdefault(fid, {}).setdefault(i, j)
    for k, f in enumerate(obj["findings"]):
        where, path = attached.get(f["id"], {}), f.get("path")
        if len(where) != 1:
            found.append(Error("E-FINDING", "findings[%d]" % k, "%s is attached to %d stops; it needs exactly one" % (f["id"], len(where))))
        if path is None:
            continue
        mine = [h for h in hunks if h.path == path]
        if not mine:
            found.append(Error("E-FINDING", "findings[%d].path" % k, "%s is not a changed path" % shown(path)))
            continue
        side = f.get("side") or own_side(mine)
        first = next((i for i, c in enumerate(claims) if any(h.path == path for h in c)), None)
        for i, j in where.items():
            at, there = "stops[%d].finding_ids[%d]" % (i, j), [h for h in claims[i] if h.path == path]
            if not there:
                found.append(Error("E-FINDING", at, "this stop claims no hunk of %s" % shown(path)))
            elif "line" in f and not any(inside(h, side, f["line"], f["line"]) for h in there):
                found.append(Error("E-FINDING", at, 'line %d is not on the %s side of a hunk this stop claims; '
                                   'for a removed line write "side": "old", else leave line out' % (f["line"], side)))
            elif "line" not in f and i != first:
                found.append(Error("E-FINDING", at, "a finding with no line belongs to the first stop that claims a hunk of %s" % shown(path)))
    return found


def masked(obj, hunks):
    """R13: every masked_paths entry is a changed path."""
    changed = {h.path for h in hunks}
    return [Error("E-MASK", "masked_paths[%d]" % i, "%s is not a changed path; fix masked_paths (nothing is shown until it is right)" % shown(p))
            for i, p in enumerate(obj.get("masked_paths", [])) if p not in changed]
