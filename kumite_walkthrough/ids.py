"""R3 (spec 3.7): ids are unique and every reference names a known id."""
from kumite_walkthrough.model import Error, shown


def _items(obj, key, skip):
    """(index, item) of the object items of a list field; a list with an E-FIELD error gives none."""
    items = obj.get(key) if isinstance(obj, dict) and key not in skip else None
    return [(i, x) for i, x in enumerate(items) if isinstance(x, dict)] if isinstance(items, list) else []


def _ids(rows, name, skip, err):
    """The set of ids of the rows; the second and later holder of an id is an error. An id with an E-FIELD
    error is only collected. None, for not known, when the whole list has an E-FIELD error."""
    if name in skip:
        return None
    seen = set()
    for i, row in rows:
        loc, val = "%s[%d].id" % (name, i), row.get("id")
        if not isinstance(val, str):
            continue
        if val in seen and loc not in skip:
            err(loc, "duplicate id %s" % shown(val))
        seen.add(val)
    return seen


def _refs(loc, value, known, skip, err, label):
    if known is not None and loc not in skip and isinstance(value, str) and value not in known:
        err(loc, "unknown %s id %s" % (label, shown(value)))


def check(obj, field_errors=()):
    """The E-ID errors of a loaded object, in the order found. A field that has an E-FIELD error
    (the errors of model.validate) is left out."""
    skip = {e.location for e in field_errors}
    found = []

    def err(loc, text):
        found.append(Error("E-ID", loc, text))
    stops, parts = _items(obj, "stops", skip), _items(obj, "parts", skip)
    findings = _items(obj, "findings", skip)
    stop_ids = _ids(stops, "stops", skip, err)
    part_ids = _ids(parts, "parts", skip, err)
    finding_ids = _ids(findings, "findings", skip, err)
    for i, stop in stops:
        for key, known, label in (("finding_ids", finding_ids, "finding"), ("part_ids", part_ids, "part")):
            at = "stops[%d].%s" % (i, key)
            if at not in skip and isinstance(stop.get(key), list):
                for j, ref in enumerate(stop[key]):
                    _refs("%s[%d]" % (at, j), ref, known, skip, err, label)
    pairs = set()
    for i, tie in _items(obj, "ties", skip):
        ends = [tie.get(k) for k in ("from", "to")]
        for end, key in zip(ends, ("from", "to")):
            _refs("ties[%d].%s" % (i, key), end, part_ids, skip, err, "part")
        locs = ["ties[%d].from" % i, "ties[%d].to" % i]
        if all(isinstance(e, str) for e in ends) and not skip & set(locs):
            if ends[0] == ends[1]:
                err("ties[%d]" % i, "a tie from %s to itself" % shown(ends[0]))
            elif tuple(ends) in pairs:
                err("ties[%d]" % i, "repeats the tie %s -> %s" % (shown(ends[0]), shown(ends[1])))
            pairs.add(tuple(ends))
    for i, cmd in _items(obj, "after_merge", skip):
        _refs("after_merge[%d].stop" % i, cmd.get("stop"), stop_ids, skip, err, "stop")
    return found
