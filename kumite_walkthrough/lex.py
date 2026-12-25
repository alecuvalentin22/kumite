"""A small line-based lexer for colouring diff lines (spec 4.11). One line in, spans out."""
import keyword
import re

_C = ("auto break case char const continue default do double else enum extern float for goto if inline int long "
      "register return short signed sizeof static struct switch typedef union unsigned void volatile while "
      "class namespace new delete template typename public private protected virtual using nullptr true false this")
# group -> (extensions, line comment markers, block comment, quote characters, keywords)
GROUPS = {
    "py": ("py", ("#",), None, "\"'", frozenset(keyword.kwlist)),
    "js": ("js jsx mjs ts tsx", ("//",), ("/*", "*/"), "\"'`", frozenset(
        "async await break case catch class const continue default delete do else export extends false finally for "
        "function if import in instanceof interface let new null of return static super switch this throw true try "
        "type typeof undefined var void while with yield".split())),
    "go": ("go", ("//",), ("/*", "*/"), "\"'`", frozenset(
        "break case chan const continue default defer else fallthrough for func go goto if import interface map "
        "package range return select struct switch type var nil true false".split())),
    "rs": ("rs", ("//",), ("/*", "*/"), '"', frozenset(
        "as async await break const continue crate dyn else enum extern false fn for if impl in let loop match mod "
        "move mut pub ref return self Self static struct super trait true type unsafe use where while".split())),
    "c": ("c h cc cpp hpp", ("//",), ("/*", "*/"), "\"'", frozenset(_C.split())),
    "java": ("java", ("//",), ("/*", "*/"), "\"'", frozenset(
        "abstract boolean break byte case catch char class const continue default do double else enum extends final "
        "finally float for if implements import instanceof int interface long new null package private protected "
        "public return short static super switch this throw throws true false try void volatile while".split())),
    "rb": ("rb", ("#",), None, "\"'`", frozenset(
        "BEGIN END alias and begin break case class def defined? do else elsif end ensure false for if in module "
        "next nil not or redo rescue retry return self super then true undef unless until when while yield".split())),
    "sh": ("sh bash zsh", ("#",), None, "\"'", frozenset(
        "case do done elif else esac fi for function if in select then time until while".split())),
    "json": ("json", (), None, '"', frozenset()),
    "yaml": ("yaml yml", ("#",), None, "\"'", frozenset()),
    "toml": ("toml", ("#",), None, "\"'", frozenset()),
}
BY_EXT = {ext: group for group, row in GROUPS.items() for ext in row[0].split()}
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*[?]?")
_NUMBER = re.compile(r"0[xXbBoO][0-9a-fA-F_]+|[0-9][0-9_]*(?:\.[0-9][0-9_]*)?(?:[eE][+-]?[0-9]+)?")
_CHAR = re.compile(r"'(?:\\.[^']*|[^'\\])'")


def group_of(path):
    """The group of a file path by its extension, or None."""
    return BY_EXT.get(path.rsplit(".", 1)[-1].lower()) if "." in path.rsplit("/", 1)[-1] else None


def _string_end(line, i, quote):
    """Index after the string that opens at i: past its closing quote, else the end of the line."""
    tri = quote * 3
    if quote in "\"'" and line.startswith(tri, i):
        end = line.find(tri, i + 3)
        return len(line) if end < 0 else end + 3
    j = i + 1
    while j < len(line):
        if line[j] == "\\":
            j += 2
        elif line[j] == quote:
            return j + 1
        else:
            j += 1
    return len(line)


def spans(path, line):
    """Split one line into (class, text) spans; the texts joined give the line back."""
    group = group_of(path)
    if group is None or not line:
        return [("plain", line)] if line else []
    _, comments, block, quotes, words = GROUPS[group]
    out, i, mark = [], 0, 0

    def emit(cls, end):
        nonlocal i, mark
        if i > mark:
            out.append(("plain", line[mark:i]))
        out.append((cls, line[i:end]))
        i = mark = end

    while i < len(line):
        ch = line[i]
        if any(line.startswith(m, i) for m in comments) and (group not in ("sh", "yaml", "toml") or i == 0 or line[i - 1] in " \t"):
            emit("comment", len(line))
        elif block and line.startswith(block[0], i):
            end = line.find(block[1], i + 2)
            emit("comment", len(line) if end < 0 else end + 2)
        elif ch in quotes:
            emit("string", _string_end(line, i, ch))
        elif group == "rs" and ch == "'" and _CHAR.match(line, i):
            emit("string", _CHAR.match(line, i).end())
        elif ch in "0123456789" and not (i and (line[i - 1].isalnum() or line[i - 1] == "_")):
            emit("number", _NUMBER.match(line, i).end())
        elif _WORD.match(line, i):
            end = _WORD.match(line, i).end()
            if line[i:end] in words:
                emit("keyword", end)
            else:
                i = end
        else:
            i += 1
    if mark < len(line):
        out.append(("plain", line[mark:]))
    return out
