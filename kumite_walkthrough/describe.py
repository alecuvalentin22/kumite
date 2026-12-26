"""The text and the JSON form of the `format` command (spec 4.4), both made from the field table of model.py."""
import json

from kumite_walkthrough.model import FIELDS, MAX_BYTES

# Each error code of `check` and what it means, in the order the rules run (spec 3.7).
ERRORS = (
    ("E-JSON", "the input is empty, too big, not UTF-8, not one JSON object, or repeats a key"),
    ("E-FIELD", "an unknown or missing key, or a value of the wrong type, size or form"),
    ("E-ID", "an id used twice, a reference to an unknown id, or a tie that repeats or joins a part to itself"),
    ("E-REF", "base or head is not a commit here, or base is not HEAD now for worktree or staged"),
    ("E-SELF", "the tour file is an untracked file of the work tree it describes"),
    ("E-STALE", "diff_sha256 is not the hash of the diff now"),
    ("E-MASK", "an entry of masked_paths is not a changed path"),
    ("E-HUNK-UNKNOWN", "a stop names a hunk that is not in the diff"),
    ("E-HUNK-TWICE", "more than one stop claims the same hunk"),
    ("E-HUNK-UNCLAIMED", "no stop claims this hunk of the diff"),
    ("E-FOCUS", "the focus lines are not inside one hunk that the stop claims"),
    ("E-TEXT-PATH", "the text names a file or lines that are not in the diff"),
    ("E-FINDING", "a finding does not belong to exactly one stop that claims its path and line"),
)


def _least(field):
    """The smallest valid value of a field: only required keys, and as few array items as allowed."""
    kw = field.kw
    if field.type == "array":
        item = kw["item"]["eg"] if kw.get("lo") and kw["of"] == "string" else None
        return [item if kw["of"] == "string" else _object(field.path + "[].") for _ in range(kw.get("lo", 0))]
    if field.type == "object":
        return _object(field.path + ".")
    for key in ("eg", "eq", "enum", "lo"):
        if key in kw:
            return kw[key][0] if key == "enum" else kw[key]
    raise KeyError("the field table has no example for %s" % field.path)


def _object(prefix):
    return {f.path[len(prefix):]: _least(f) for f in FIELDS
            if f.required and f.path.startswith(prefix) and "." not in f.path[len(prefix):]}


def example():
    """A new smallest valid tour object. Its ids and hash are zeros: it passes R1 to R3, not a check in a repo."""
    return _object("")


def plain():
    """One line for each field and for each error code, columns split by tabs."""
    rows = [(f.path, f.type_name, "required" if f.required else "optional", f.rule) for f in FIELDS]
    lines = ["kumite_tour 1"] + ["\t".join(row) for row in rows] + ["errors"] + ["\t".join(row) for row in ERRORS]
    return "\n".join(lines) + "\n"


def as_json():
    """The same facts as one JSON object, with the size limit and the example."""
    return json.dumps({
        "kumite_tour": 1, "max_bytes": MAX_BYTES,
        "fields": [{"path": f.path, "type": f.type_name, "required": f.required, "rule": f.rule} for f in FIELDS],
        "errors": [{"code": code, "meaning": meaning} for code, meaning in ERRORS],
        "example": example(),
    }, indent=2) + "\n"
