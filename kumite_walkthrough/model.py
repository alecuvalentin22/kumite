"""Load a tour file and check its fields (R1 and R2 of spec 3.7) from one field table."""
import collections
import contextlib
import json
import re
import unicodedata

from kumite_walkthrough import term

MAX_BYTES = 2 * 1024 * 1024
MAX_DIGITS = 4300  # newer Pythons refuse a longer whole number, older ones take minutes over it
_BLANKS = re.compile(r"\A +| {2,}| +\Z")
# printable for Python, and yet they draw nothing
_UNSEEN = re.compile("[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]")
Error = collections.namedtuple("Error", "code location text")
_codes = ("utf-8",)  # the encodings of what the current command writes to, see writing_to


def _code(stream):
    """The encoding of a stream; one that names none, or none that Python knows, is taken to write ASCII only."""
    try:
        "".encode(stream.encoding)
        return stream.encoding
    except (AttributeError, TypeError, LookupError):
        return "ascii"


@contextlib.contextmanager
def writing_to(*streams):
    """Inside it, shown() gives what each of these streams can write. None is a closed stream and does not count;
    with no stream it is UTF-8, as in a document."""
    global _codes
    before, _codes = _codes, tuple(_code(s) for s in streams if s is not None) or ("utf-8",)
    try:
        yield
    finally:
        _codes = before


def writable(stream, text):
    """The text with each character that the stream cannot write as its number."""
    code = _code(stream)
    return text.encode(code, "backslashreplace").decode(code)


def _plain(char):
    """May this character of a name stand as it is? Some encodings write two characters as one, so it must come back."""
    if not char.isprintable() or _UNSEEN.match(char) or term.clean(char, True) != char:
        return False
    try:
        return char.isascii() or all(char.encode(code).decode(code) == char for code in _codes)
    except UnicodeError:
        return False


def shown(name):
    """The one form in which a path, an id or a location is printed: as it is, or a JSON string where it could pass
    for another one. That is so when it is empty, starts with a quote, holds a backslash, a blank at an end or two
    side by side (a document folds them), a character that _plain refuses, or accents that are not in the composed
    form. json.loads gives the name back, and two names never have one form."""
    composed = unicodedata.normalize("NFC", name) == name
    odd = {i for i, char in enumerate(name) if not _plain(char) or not (composed or char.isascii())}
    odd.update(i for m in _BLANKS.finditer(name) for i in range(*m.span()))
    if name and not odd and name[0] != '"' and "\\" not in name:
        return name

    def number(char):
        units = char.encode("utf-16-be", "surrogatepass").hex()
        return "".join("\\u" + units[i:i + 4] for i in range(0, len(units), 4))
    return '"%s"' % "".join(number(c) if i in odd else "\\" + c if c in '"\\' else c for i, c in enumerate(name))


class Field(collections.namedtuple("Field", "path type required kw")):
    """A row of the field table. kw: eq, lo, hi, enum, pat, line; of and item for arrays; note.
    eg: the value in the smallest valid tour, for a required field whose value no other entry gives."""

    @property
    def type_name(self):
        return "array of " + self.kw["of"] if self.type == "array" else self.type

    @property
    def rule(self):
        kw, parts = self.kw, []
        if "eq" in kw:
            parts.append("must be %s" % kw["eq"])
        if "enum" in kw:
            parts.append("one of " + ", ".join(kw["enum"]))
        if "pat" in kw:
            parts.append("matches " + kw["pat"])
        unit = {"string": " chars", "array": " items"}.get(self.type, "")
        if "hi" in kw:
            parts.append("%s-%s%s" % (kw.get("lo", 0), kw["hi"], unit))
        elif "lo" in kw:
            parts.append("at least %s%s" % (kw["lo"], unit[:-1] if kw["lo"] == 1 else unit))
        if kw.get("line"):
            parts.append("one line")
        if kw.get("item"):
            item = kw["item"]
            parts.append("each item " + ("%s-%s chars" % (item.get("lo", 0), item["hi"]) if "hi" in item else "a non-empty string"))
        if kw.get("rel"):
            parts.append("a relative path")
        if "note" in kw:
            parts.append(kw["note"])
        return ", ".join(parts) or "any"


FIELDS = []
EXAMPLE = (("given", "Example"), ("yields", "Result"), ("before", "Before"), ("now", "Now"))  # the fields of an example, in the order they are shown, and their titles


def _f(path, type_, required=True, **kw):
    FIELDS.append(Field(path, type_, required, kw))


_f("kumite_tour", "int", eq=1)
_f("source", "string", enum=["range", "worktree", "staged"], eg="worktree")
_f("base", "string", pat=r"^([0-9a-f]{40}|[0-9a-f]{64})$", eg="0" * 40)
_f("head", "string", False, pat=r"^([0-9a-f]{40}|[0-9a-f]{64})$", note="required for range, absent otherwise")
_f("diff_sha256", "string", pat=r"^[0-9a-f]{64}$", eg="0" * 64)
_f("title", "string", lo=1, hi=120, line=True, eg="A title")
_f("summary", "string", lo=1, hi=2000, eg="What changed and why.")
_f("parts", "array", lo=0, hi=40, of="object")
_f("parts[].id", "string", pat=r"^P[0-9]{1,2}$", note="unique")
_f("parts[].name", "string", lo=1, hi=40, line=True)
_f("ties", "array", lo=0, hi=120, of="object", note="from is not to, each from and to pair once")
_f("ties[].from", "string", note="a known part id")
_f("ties[].to", "string", note="a known part id")
_f("ties[].note", "string", False, lo=1, hi=40, line=True)
_f("stops", "array", lo=1, hi=200, of="object")
_f("stops[].id", "string", pat=r"^S[0-9]{1,3}$", note="unique", eg="S1")
_f("stops[].heading", "string", lo=1, hi=120, line=True, eg="A heading")
_f("stops[].goal", "string", False, lo=1, hi=200, line=True, note="the question that the reader can answer after this stop")
_f("stops[].story", "string", lo=1, hi=4000, eg="What this step shows.")
_f("stops[].risk", "string", enum=["low", "medium", "high"])
_f("stops[].risk_reason", "string", False, lo=1, hi=300, note="required unless risk is low")
_f("stops[].hunks", "array", lo=1, of="string", item={"lo": 1, "eg": "a.py#1"}, note="unique")
_f("stops[].part_ids", "array", False, of="string", item={}, note="each a known part id")
_f("stops[].focus", "array", False, lo=0, hi=20, of="object")
_f("stops[].focus[].path", "string", lo=1)
_f("stops[].focus[].side", "string", enum=["new", "old"])
_f("stops[].focus[].first", "int", lo=1)
_f("stops[].focus[].last", "int", lo=1, note="not before first")
_f("stops[].check_by_hand", "array", lo=0, hi=20, of="string", item={"lo": 1, "hi": 300})
_f("stops[].finding_ids", "array", of="string", item={}, note="each a known finding id")
_f("stops[].example", "object", False, note="holds given and yields, or before and now; given, or given and yields, may stand with before and now")
_f("stops[].example.given", "string", False, lo=1, hi=1000, note="required unless before and now are there, and with yields")
_f("stops[].example.yields", "string", False, lo=1, hi=1000, note="required unless before and now are there")
_f("stops[].example.before", "string", False, lo=1, hi=1000, note="required with now")
_f("stops[].example.now", "string", False, lo=1, hi=1000, note="required with before")
_f("stops[].see_also", "array", False, lo=0, hi=10, of="object")
_f("stops[].see_also[].title", "string", lo=1, hi=120, line=True)
_f("stops[].see_also[].href", "string", pat=r"^https://[!-~]+$", lo=9, hi=2000)
_f("findings", "array", lo=0, hi=500, of="object")
_f("findings[].id", "string", pat=r"^F[0-9]{1,3}$", note="unique")
_f("findings[].level", "string", enum=["blocker", "important", "nit"])
_f("findings[].state", "string", enum=["open", "closed"])
_f("findings[].text", "string", lo=1, hi=1000)
_f("findings[].path", "string", False, lo=1)
_f("findings[].line", "int", False, lo=1, note="only with path")
_f("findings[].side", "string", False, enum=["new", "old"], note="only with line")
_f("findings[].report", "string", False, lo=1, hi=200, rel=True)
_f("after_merge", "array", lo=0, hi=200, of="object")
_f("after_merge[].run", "string", lo=1, hi=500, line=True)
_f("after_merge[].stop", "string", note="a known stop id")
_f("after_merge_source", "string", lo=1, hi=200, rel=True, note="none if and only if after_merge is empty", eg="none")
_f("masked_paths", "array", False, lo=0, hi=200, of="string", item={"lo": 1, "hi": 1000}, note="unique")


def _no_constant(name):
    raise ValueError("%s is not a JSON number" % name)


def _int(digits):
    if len(digits) > MAX_DIGITS:
        raise ValueError("a number has over %d digits" % MAX_DIGITS)
    return int(digits)


def load(raw):
    """R1: raw bytes -> (object, []) or (None, [E-JSON error])."""
    def fail(text):
        return None, [Error("E-JSON", "input", text)]
    def pairs(items):
        if len(dict(items)) != len(items):
            raise ValueError("duplicate key")
        return dict(items)

    if not raw:
        return fail("the input is empty")
    if len(raw) > MAX_BYTES:
        return fail("the input is over %d bytes" % MAX_BYTES)
    try:
        text = raw.decode("utf-8")
        obj = json.loads(text, object_pairs_hook=pairs, parse_int=_int, parse_constant=_no_constant)
    except UnicodeDecodeError:
        return fail("the input is not UTF-8")
    except (ValueError, RecursionError) as err:
        return fail("the input is not valid JSON: %s" % term.said(err))
    return (obj, []) if isinstance(obj, dict) else fail("the input is not a JSON object")


def _scalar(kw, typ, loc, val, err):
    if typ == "int":
        if isinstance(val, bool) or not isinstance(val, int):
            return err(loc, "must be an integer")
        size = val
    else:
        if not isinstance(val, str):
            return err(loc, "must be a string")
        size = len(val)
        if "\0" in val:
            return err(loc, "must not hold U+0000")
        if re.search("[\ud800-\udfff]", val):
            return err(loc, "must not hold half of a surrogate pair")
        if kw.get("line") and re.search("[\x00-\x1f\x7f-\x9f]", val):
            return err(loc, "must be one line")
        if "enum" in kw and val not in kw["enum"]:
            return err(loc, "must be one of " + ", ".join(kw["enum"]))
        if "pat" in kw and not re.fullmatch(kw["pat"], val):
            return err(loc, "does not match " + kw["pat"])
        if kw.get("rel") and re.match(r"[/\\]|[A-Za-z]:|~\Z|~[^/\\]*[/\\]", val):
            return err(loc, "must be a relative path")
    if "eq" in kw and val != kw["eq"]:
        return err(loc, "must be %s" % kw["eq"])
    if size < kw.get("lo", size) or size > kw.get("hi", size):
        return err(loc, "is outside the allowed size or range")


def _object(prefix, loc, obj, err):
    names = {f.path[len(prefix):]: f for f in FIELDS if f.path.startswith(prefix) and "." not in f.path[len(prefix):]}
    for key in obj:
        if key not in names:
            err(_join(loc, key), "unknown key")
    for name, f in names.items():
        if name not in obj:
            if f.required:
                err(_join(loc, name), "missing key")
        else:
            _value(f, _join(loc, name), obj[name], err)


def _join(loc, key):
    return "%s.%s" % (loc, key) if loc else key


def _value(f, loc, val, err):
    if f.type == "array":
        if not isinstance(val, list):
            return err(loc, "must be an array")
        if len(val) < f.kw.get("lo", 0) or len(val) > f.kw.get("hi", len(val)):
            return err(loc, "has too few or too many items")
        for i, item in enumerate(val):
            at = "%s[%d]" % (loc, i)
            if f.kw["of"] == "string":
                _scalar(f.kw["item"], "string", at, item, err)
            elif isinstance(item, dict):
                _object(f.path + "[].", at, item, err)
            else:
                err(at, "must be an object")
    elif f.type == "object":
        if not isinstance(val, dict):
            return err(loc, "must be an object")
        _object(f.path + ".", loc, val, err)
    else:
        _scalar(f.kw, f.type, loc, val, err)


def _cross(obj, err):
    if obj.get("source") in ("range", "worktree", "staged") and ("head" in obj) != (obj["source"] == "range"):
        err("head", "is required for range and absent otherwise")
    am, src = obj.get("after_merge"), obj.get("after_merge_source")
    if isinstance(am, list) and isinstance(src, str) and (src == "none") != (not am):
        err("after_merge_source", "must be none if and only if after_merge is empty")
    _unique(obj.get("masked_paths"), "masked_paths", err)
    for i, f in _objects(obj.get("findings")):
        if "line" in f and "path" not in f:
            err("findings[%d].line" % i, "needs a path")
        if "side" in f and "line" not in f:
            err("findings[%d].side" % i, "needs a line")
    for i, s in _objects(obj.get("stops")):
        if s.get("risk") in ("medium", "high") and "risk_reason" not in s:
            err("stops[%d].risk_reason" % i, "is required unless risk is low")
        ex = s.get("example")
        if isinstance(ex, dict):
            compared = "before" in ex or "now" in ex
            for key in (("before", "now") if compared else ("given", "yields")) + (("given",) if compared and "yields" in ex else ()):
                if key not in ex:
                    err("stops[%d].example.%s" % (i, key), "is required here: an example holds given and yields, or before and now")
        _unique(s.get("hunks"), "stops[%d].hunks" % i, err)
        for j, fo in _objects(s.get("focus")):
            a, b = fo.get("first"), fo.get("last")
            if isinstance(a, int) and isinstance(b, int) and a > b:
                err("stops[%d].focus[%d].last" % (i, j), "must not be before first")


def _objects(items):
    """(index, item) for each object in a list, indexed in the whole list; none when it is not a list."""
    return [(i, x) for i, x in enumerate(items) if isinstance(x, dict)] if isinstance(items, list) else []


def _unique(items, loc, err):
    if isinstance(items, list):
        seen = set()
        for j, v in enumerate(items):
            if not isinstance(v, str):
                continue  # its type error is already recorded
            if v in seen:
                err("%s[%d]" % (loc, j), "repeats an earlier entry")
            seen.add(v)


def validate(obj):
    """R2: the E-FIELD errors of a loaded object, one per location, in the order found."""
    found = collections.OrderedDict()

    def err(loc, text):
        found.setdefault(loc, Error("E-FIELD", shown(loc), text))
    _object("", "", obj, err)
    _cross(obj, err)
    return list(found.values())
