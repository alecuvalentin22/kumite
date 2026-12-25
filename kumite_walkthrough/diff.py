"""Read canonical diff text into hunks (spec 3.6). Bytes in, no git is run.

The reader is strict: a line it does not know, counts that do not match the lines, or a text that
is cut off is a Problem, never a shorter diff."""
import collections
import hashlib
import re

from kumite_walkthrough import Problem, model

# kind: text (an @@ hunk), binary, mode, empty or other. header: the @@ line or None. lines: the
# content lines, or the block's own lines for a block with no hunk (its old_*, new_* are None).
# file: "new" (no old side), "deleted" (no new side) or "changed". new_count == 0 does not mean that
# the file is gone: an emptied file has it too. Only file == "deleted" says that. mode: (old, new) as git
# writes them, None for a side that does not exist, on the first Hunk of a block with a
# mode line, and of a changed link or nested repository (both the same then); else None.
Hunk = collections.namedtuple(
    "Hunk", "id path n old_start old_count new_start new_count added removed kind header lines file mode", defaults=(None,))

_N = rb"([0-9]{1,18})(?:,([0-9]{1,18}))?"
_HEADER = re.compile(rb"@@ -" + _N + rb" \+" + _N + rb" @@(?: .*)?", re.S)
_HEADING = re.compile(rb"(?m)^(@@ -[0-9]+(?:,[0-9]+)? \+[0-9]+(?:,[0-9]+)? @@)[^\n]*")
_NAMED = {ord(c): v for c, v in (("a", 7), ("b", 8), ("t", 9), ("n", 10), ("v", 11), ("f", 12),
                                 ("r", 13), ('"', 34), ("\\", 92))}
# The lines of a file block before its first hunk, in the order git (or untracked.py) writes them.
_HEAD = re.compile(
    rb"(?:old mode (?P<mode>[0-7]{6})\nnew mode (?P<then>[0-7]{6})\n|(?P<made>new|deleted) file mode (?P<bits>[0-7]{6})\n)?"
    rb"(?:index (?P<old>[0-9a-f]+)\.\.(?P<new>[0-9a-f]+)(?: (?P<kept>[0-7]{6}))?\n)?"
    rb"(?:kumite-content-sha256 (?:-|[0-9a-f]{64})\n)?"
    rb"(?:--- (?P<a>[^\n]*)\n\+\+\+ (?P<b>[^\n]*)\n"
    rb"|(?P<binary>Binary files [^\n]* differ)\n(?:kumite-content-sha256 (?:-|[0-9a-f]{64})\n)?"
    rb"|kumite-kind (?P<kind>binary|empty|other)\n)?")
_NULL = b"/dev/null"
_NO_NEWLINE = b"\\ No newline at end of file"
# The id of a file with no bytes, in the two object formats of git.
_NO_BYTES = (b"e69de29bb2d1d6434b8b29ae775ad8c2e48c5391",
             b"473a0f4c3be8a93681a267e3b1e9a7dcda1185436fe141f7749120a303721813")
_BAD_ESCAPE = "git failed: unknown escape in a quoted path"


def canonical(raw):
    """Cut the text after the closing @@ of every hunk header line (3.4)."""
    return _HEADING.sub(rb"\1", raw)


def digest(raw):
    """The diff_sha256: sha256 of the canonical form."""
    return hashlib.sha256(canonical(raw)).hexdigest()


def unquote(token):
    """Decode a quoted name (with its two quotes) by the escape set of 3.5."""
    if len(token) < 2 or token[:1] != b'"' or token[-1:] != b'"':
        raise Problem(_BAD_ESCAPE)
    body, out, i = token[1:-1], bytearray(), 0
    while i < len(body):
        c = body[i]
        i += 1
        if c == 0x22:
            raise Problem("git failed: a quote inside a quoted path")
        if c != 0x5C:
            out.append(c)
            continue
        if i >= len(body):
            raise Problem(_BAD_ESCAPE)
        e = body[i]
        if e in _NAMED:
            out.append(_NAMED[e])
            i += 1
        elif 0x30 <= e <= 0x37:
            j = i
            while j < len(body) and j < i + 3 and 0x30 <= body[j] <= 0x37:
                j += 1
            if int(body[i:j], 8) > 255:
                raise Problem(_BAD_ESCAPE)
            out.append(int(body[i:j], 8))
            i = j
        else:
            raise Problem(_BAD_ESCAPE)
    return bytes(out)


def _names(rest):
    """The two names of a diff --git line as they are written there, and the path they both hold;
    they hold the same one because renames are off."""
    if rest.startswith(b'"'):
        i = 1
        while i < len(rest) and rest[i:i + 1] != b'"':
            i += 2 if rest[i:i + 1] == b"\\" else 1
        old, new = rest[:i + 1], rest[i + 2:]
        name, twin = unquote(old), unquote(new)
    else:
        n = (len(rest) - 5) // 2
        old = name = rest[:n + 2]
        new = twin = rest[n + 3:]
    if rest != old + b" " + new or name[:2] != b"a/" or twin != b"b/" + name[2:] or not name[2:]:
        raise Problem("git failed: the two names of a file block differ")
    return old, new, name[2:]


def path_text(raw):
    """A path as it appears in an id: itself when valid UTF-8, else non-printable bytes and % as %XX."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return "".join(chr(c) if 0x20 <= c < 0x7F and c != 0x25 else "%%%02X" % c for c in raw)


class _Block:
    """One file block. head holds its lines before the first hunk, hunks the hunks."""

    def __init__(self, line):
        self.names = _names(line[len(b"diff --git "):])
        self.head = []
        self.mode = None  # as in Hunk, set by check()
        self.hunks = []  # [the four numbers, header line, content lines]

    def path(self):
        return self.names[2]

    def check(self):
        """Hold the head against its grammar and the hunks; returns (file, kind of a block with no hunk)."""
        where = model.shown(path_text(self.path()))
        m = _HEAD.fullmatch(b"".join(ln + b"\n" for ln in self.head))
        if not m:
            raise Problem("git failed: the block of %s is cut off or has an unknown line" % where)
        if bool(self.hunks) != (m["a"] is not None):
            raise Problem("git failed: the block of %s is cut off" % where)
        old, new = self.names[:2]
        made = {b"new": "new", b"deleted": "deleted"}.get(m["made"], "changed")
        if m["mode"] or m["made"]:
            sides = {"new": (None, m["bits"]), "deleted": (m["bits"], None), "changed": (m["mode"], m["then"])}[made]
            self.mode = tuple(bits and bits.decode("ascii") for bits in sides)
        elif m["kept"] in (b"120000", b"160000"):  # what changed is not the text of a file
            self.mode = (m["kept"].decode("ascii"),) * 2
        if m["a"] is not None or m["binary"]:
            for file, a, b in (("changed", old, new), ("new", _NULL, new), ("deleted", old, _NULL)):
                # git ends a name with a space in it with one tab, on these two lines only
                if m["binary"] == b"Binary files " + a + b" and " + b + b" differ" or (
                        m["a"] in (a, a + b"\t") and m["b"] in (b, b + b"\t")):
                    break
            else:
                raise Problem("git failed: the names in the block of %s differ" % where)
            if m["made"] and made != file:
                raise Problem("git failed: the mode line and the names of %s disagree" % where)
            for nums, _, _ in self.hunks:
                if (file == "new" and nums[1]) or (file == "deleted" and nums[3]):
                    raise Problem("git failed: a hunk of %s has lines on a side that does not exist" % where)
            return file, "binary"
        if m["kind"]:
            if made != "new":
                raise Problem("git failed: the block of %s has a kind line and is not a new file" % where)
            return made, m["kind"].decode("ascii")
        if m["mode"] and m["old"] is None:
            return made, "mode"
        if m["bits"] == b"160000":
            return made, "other"
        # What is left is a file with no bytes, and only its id tells it from a text that was cut here.
        oid = m["new" if made == "new" else "old"]
        if m["made"] and oid and any(e.startswith(oid) for e in _NO_BYTES):
            return made, "empty"
        raise Problem("git failed: the block of %s is cut off" % where)


def _hunk(lines, i):
    """The hunk whose header is lines[i], read by its counts, and the index of the line after it."""
    header, body, last = lines[i], [], None
    m = _HEADER.fullmatch(header)
    if not m:
        raise Problem("git failed: bad hunk header")
    nums = [int(g) if g is not None else 1 for g in m.groups()]
    old, new = nums[1], nums[3]
    i += 1
    while i < len(lines) and (old or new or lines[i] == _NO_NEWLINE):
        line = lines[i]
        mark = line[:1] or b" "  # an empty line is an empty context line
        if line == _NO_NEWLINE:  # only after the last line of a side
            if last is None or (last != b"+" and old) or (last != b"-" and new):
                raise Problem("git failed: a no-newline line in the middle of a hunk")
            mark = None
        elif mark not in (b" ", b"-", b"+"):
            raise Problem("git failed: a hunk is cut off or has an unknown line")
        else:
            old -= mark != b"+"
            new -= mark != b"-"
            if old < 0 or new < 0:
                raise Problem("git failed: the counts of a hunk do not match its lines")
        body.append(line)
        last = mark
        i += 1
    if old or new or not body:
        raise Problem("git failed: a hunk has fewer lines than its header says")
    return [nums, header, body], i


def _blocks(text):
    lines = text.split(b"\n")
    if lines.pop() != b"":
        raise Problem("git failed: the diff text is cut off in a line")
    blocks, i = [], 0
    while i < len(lines):
        if lines[i].startswith(b"diff --git "):
            blocks.append(_Block(lines[i]))
        elif not blocks:
            raise Problem("git failed: the diff text does not start with a file block")
        elif lines[i].startswith(b"@@ "):
            hunk, i = _hunk(lines, i)
            blocks[-1].hunks.append(hunk)
            continue
        elif blocks[-1].hunks:
            raise Problem("git failed: a line after a hunk belongs to no hunk")
        else:
            blocks[-1].head.append(lines[i])
        i += 1
    return blocks


def parse(text):
    """The hunks of diff text (canonical or raw), in output order, each with its id (3.6)."""
    counts, out, names = {}, [], {}  # counts: blocks seen, hunks counted, what the first block was
    blocks = _blocks(text)
    for block in blocks:  # one shown path is one file, so no two ids are the same either
        if names.setdefault(path_text(block.path()), block.path()) != block.path():
            raise Problem("two files are shown with one path: %s" % model.shown(path_text(block.path())))
    for block in blocks:
        raw_path = block.path()
        shown = path_text(raw_path)
        file, kind = block.check()
        state = counts.setdefault(raw_path, [0, 0, file])
        if state[0] == 2:
            raise Problem("more than two blocks for one path: %s" % model.shown(shown))
        state[0] += 1
        if state[0] == 2 and {state[2], file} != {"new", "deleted"}:
            raise Problem("two blocks for one path are not a removal and an addition: %s" % model.shown(shown))
        found = []
        for nums, header, body in block.hunks:
            state[1] += 1
            added = sum(1 for b in body if b.startswith(b"+"))
            removed = sum(1 for b in body if b.startswith(b"-"))
            found.append(Hunk("%s#%d" % (shown, state[1]), shown, state[1], nums[0], nums[1],
                              nums[2], nums[3], added, removed, "text", header, body, file))
        if not found:
            hid = "%s#%s" % (shown, "0" if state[0] == 1 else "0b")
            found.append(Hunk(hid, shown, 0, None, None, None, None, 0, 0, kind, None, block.head, file))
        found[0] = found[0]._replace(mode=block.mode)
        out.extend(found)
    return out
