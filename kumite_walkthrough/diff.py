"""Read canonical diff text into hunks (spec 3.6). Bytes in, no git is run."""
import collections
import hashlib
import re

from kumite_walkthrough import Problem

# kind: text (an @@ hunk), binary, mode, empty or other. header: the @@ line or None. lines: the
# content lines, or the block's own lines for a block with no hunk (its old_*, new_* are None).
# file: "new" (the old side is /dev/null), "deleted" (the new side is /dev/null) or "changed", so an
# emptied file and a deleted file differ although both end in a hunk with no new lines.
Hunk = collections.namedtuple(
    "Hunk", "id path n old_start old_count new_start new_count added removed kind header lines file",
    defaults=("changed",))

_HEADER = re.compile(rb"@@ -([0-9]+)(?:,([0-9]+))? \+([0-9]+)(?:,([0-9]+))? @@")
_HEADING = re.compile(rb"(?m)^(@@ -[0-9]+(?:,[0-9]+)? \+[0-9]+(?:,[0-9]+)? @@)[^\n]*")
_NAMED = {ord(c): v for c, v in (("a", 7), ("b", 8), ("t", 9), ("n", 10), ("v", 11), ("f", 12),
                                 ("r", 13), ('"', 34), ("\\", 92))}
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


def _strip_prefix(name):
    return name[2:] if name[:2] in (b"a/", b"b/") else name


def _marker_name(rest):
    """The name on a --- or +++ line."""
    if rest.endswith(b"\t"):
        rest = rest[:-1]
    return _strip_prefix(unquote(rest) if rest.startswith(b'"') else rest)


def _git_line_name(rest):
    """The name on a diff --git line; both names are equal because renames are off."""
    if rest.startswith(b'"'):
        i = 1
        while i < len(rest) and rest[i:i + 1] != b'"':
            i += 2 if rest[i:i + 1] == b"\\" else 1
        return _strip_prefix(unquote(rest[:i + 1]))
    n = (len(rest) - 5) // 2
    return rest[2:n + 2]


def path_text(raw):
    """A path as it appears in an id: itself when valid UTF-8, else non-printable bytes and % as %XX."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return "".join(chr(c) if 0x20 <= c < 0x7F and c != 0x25 else "%%%02X" % c for c in raw)


class _Block:
    def __init__(self, line):
        self.git_line = line[len(b"diff --git "):]
        self.head = []
        self.hunks = []  # [match, header line, content lines]

    def path(self):
        for marker in (b"+++ ", b"--- "):
            for ln in self.head:
                if ln.startswith(marker) and ln[4:] != b"/dev/null":
                    return _marker_name(ln[4:])
        return _git_line_name(self.git_line)

    def file(self):
        for ln in self.head:
            if ln.startswith(b"new file mode ") or ln == b"--- /dev/null":
                return "new"
            if ln.startswith(b"deleted file mode ") or ln == b"+++ /dev/null":
                return "deleted"
        return "changed"

    def kind(self):
        heads = self.head
        for ln in heads:
            if ln.startswith(b"kumite-kind "):
                return ln[len(b"kumite-kind "):].decode("ascii", "replace").strip()
        if any(ln.startswith(b"Binary files ") for ln in heads):
            return "binary"
        if any(ln.startswith(b"old mode ") for ln in heads):
            return "mode"
        for ln in heads:
            for mark in (b"new file mode ", b"deleted file mode "):
                if ln.startswith(mark) and ln[len(mark):].strip() != b"160000":
                    return "empty"
        return "other"


def _blocks(text):
    lines = text.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    blocks, hunk = [], None
    for ln in lines:
        if ln.startswith(b"diff --git "):
            blocks.append(_Block(ln))
            hunk = None
        elif not blocks:
            raise Problem("git failed: the diff text does not start with a file block")
        elif ln.startswith(b"@@ "):
            m = _HEADER.match(ln)
            if not m:
                raise Problem("git failed: bad hunk header")
            hunk = [m, ln, []]
            blocks[-1].hunks.append(hunk)
        elif hunk is not None:
            hunk[2].append(ln)  # an empty line here is a context line
        else:
            blocks[-1].head.append(ln)
    return blocks


def parse(text):
    """The hunks of diff text (canonical or raw), in output order, each with its id (3.6)."""
    counts, out, ids = {}, [], set()
    for block in _blocks(text):
        raw_path = block.path()
        shown = path_text(raw_path)
        state = counts.setdefault(raw_path, [0, 0])  # blocks seen, hunks counted
        if state[0] == 2:
            raise Problem("more than two blocks for one path: %s" % shown)
        state[0] += 1
        found = []
        for m, header, body in block.hunks:
            state[1] += 1
            nums = [int(g) if g is not None else 1 for g in m.groups()]
            added = sum(1 for b in body if b.startswith(b"+"))
            removed = sum(1 for b in body if b.startswith(b"-"))
            found.append(Hunk("%s#%d" % (shown, state[1]), shown, state[1], nums[0], nums[1],
                              nums[2], nums[3], added, removed, "text", header, body, block.file()))
        if not found:
            hid = "%s#%s" % (shown, "0" if state[0] == 1 else "0b")
            found.append(Hunk(hid, shown, 0, None, None, None, None, 0, 0, block.kind(), None, block.head, block.file()))
        for h in found:
            if h.id in ids:
                raise Problem("two paths give the same hunk id: %s" % h.id)
            ids.add(h.id)
        out.extend(found)
    return out
