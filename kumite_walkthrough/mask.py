"""Hide secret values in what is shown or spoken (spec 4.21). Pure functions on text; never used before hashing.

The claim: these rules hide what the test corpus holds (tests/test_walkthrough_mask.py). Beyond it they are best
effort: a secret of another form is shown. The sure way to hide a file is to name it in masked_paths."""
import re

WORDS = ("password passwd passphrase secret token apikey api_key api-key access_key access-key "
         "private_key private-key credential authorization").split()
_NAMES = {".env", ".netrc", ".npmrc", ".pypirc", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "credentials"}
_SUFFIX = (".pem", ".key", ".p12", ".pfx", ".jks", ".keystore")
_VARREF = re.compile(r"""^["']?(\$[A-Za-z_][A-Za-z0-9_]*|\$\{[A-Za-z_][A-Za-z0-9_]*\}|%[A-Za-z_][A-Za-z0-9_]*%)["']?$""")
_BEARER = re.compile(r"""(?i)\b(bearer|basic) ([^\s"']{8,})""")
_SCHEME_END = re.compile(r"[A-Za-z0-9+.\-]://")
_AUTHORITY = re.compile(r"[^/?#\s]*")
_PORT = re.compile(r"[0-9]{1,5}")
_PAST_SLASH = re.compile(r"(?:(?!://)[^?#\s])*")
_OPTION = re.compile(r"(?<!\S)--?([A-Za-z0-9_.\-]+)(\s+)")
_ASSIGN = re.compile(r"""(?<![A-Za-z0-9_.\-])([A-Za-z0-9_.\-]+)["']?[ \t]*([=:])""")
_LONG = re.compile(r"[A-Za-z0-9+/=_\-]{32,}")
_RUN = re.compile(r"\S*")
_OPTION_WORD = re.compile(r"^(--?[A-Za-z][A-Za-z0-9_.\-]*=)(.*)$", re.S)


def is_secret_file(path):
    """True for the file names 4.21 hides without a list (the last segment, any case)."""
    name = path.rsplit("/", 1)[-1].lower()
    return (name in _NAMES or name.startswith((".env.", "credentials.", "secrets.")) or name.endswith(_SUFFIX))


def _has_word(name):
    return any(w in name.lower() for w in WORDS)


def _value_end(text, i):
    """End of the value that starts at i: a quoted string (to its closing quote, else to the end), else a run.
    A quote right after a backslash does not close the string."""
    if i < len(text) and text[i] in "\"'":
        j = i + 1
        while j < len(text) and text[j] != text[i]:
            j += 2 if text[j] == "\\" else 1
        return min(j + 1, len(text))
    return _RUN.match(text, i).end()


def _long(word):
    return _LONG.sub(lambda m: "***" if all(re.search(p, m.group(0)) for p in ("[A-Z]", "[a-z]", "[0-9]"))
                     else m.group(0), word)


def _spans(text, diff):
    """Rules 4 and 5: (start, end, lead) pieces of text to replace by lead + ***, merged."""
    found = []
    for m in _OPTION.finditer(text):
        end = _value_end(text, m.end())
        value = text[m.end():end]
        if _has_word(m.group(1)) and value and not value.startswith("-") and not _VARREF.match(value):
            found.append((m.end(), end, ""))
    for m in _ASSIGN.finditer(text):
        if not _has_word(m.group(1)):
            continue
        if diff:
            if text[m.end():].strip():
                found.append((m.end(), len(text), " "))
            continue
        start = m.end() + len(text[m.end():]) - len(text[m.end():].lstrip())
        end = _value_end(text, start)
        if end > start and not _VARREF.match(text[start:end]):
            found.append((start, end, ""))
    found.sort()
    merged = []
    for s, e, lead in found:
        if merged and s < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(e, merged[-1][1]), merged[-1][2])
        else:
            merged.append((s, e, lead))
    return merged


def _edit(text, edits, stars=lambda part: "***"):
    for s, e, lead in sorted(edits, reverse=True):
        text = text[:s] + lead + stars(text[s:e]) + text[e:]
    return text


def _url_password(text, start):
    """(start, end) of the password in the URL whose authority begins at start, or None.
    The authority ends at the first / ? # or white space, its user part at the last @ in it, and the password
    follows the first : of the user part. A host in brackets has colons of its own and no user part before it."""
    end = _AUTHORITY.match(text, start).end()
    if text.startswith("[", start):
        return None
    at = text.rfind("@", start, end)
    colon = text.find(":", start, end if at < 0 else at)
    if colon < 0:
        return None
    if at < 0:  # host:port, or a password that holds a /: then to the last @ before ? # white space or the next ://
        if _PORT.fullmatch(text, colon + 1, end):
            return None
        at = text.rfind("@", colon + 1, _PAST_SLASH.match(text, colon + 1).end())
    return (colon + 1, at) if at > colon + 1 else None


def _urls(text):
    """Rule 3, from left to right. Each URL is read no further than the next ://, so the time is linear."""
    out, done = [], 0
    m = _SCHEME_END.search(text)
    while m:
        found, after = _url_password(text, m.end()), m.end()
        if found:
            after = found[1]
            if not _VARREF.match(text[found[0]:after]):
                out += [text[done:found[0]], "***"]
                done = after
        m = _SCHEME_END.search(text, after)
    return "".join(out) + text[done:]


def _simple(text):
    """Rules 2 and 3."""
    text = _BEARER.sub(lambda m: m.group(1) + " ***", text)
    return _urls(text)


def _tokens(text, command):
    """Rule 6; in a command a word -name=value is split at its first = and the parts are tested apart."""
    if not command:
        return _long(text)
    words = re.split(r"(\s+)", text)
    for i, word in enumerate(words):
        m = _OPTION_WORD.match(word)
        words[i] = _long(m.group(1)) + _long(m.group(2)) if m else _long(word)
    return "".join(words)


def _key_blocks(lines):
    """Rule 1 over content strings: a private key block becomes ***, line by line."""
    out, inside = [], False
    for line in lines:
        if not inside and "-----BEGIN" in line and "PRIVATE KEY-----" in line:
            inside = True
        out.append("***" if inside else line)
        if inside and "-----END" in line:
            inside = False
    return out


def pieces(value):
    """Tour text cut at its line breaks: a line, a break, a line and so on. For what is shown and for the count of masked
    lines; never to look for a secret, which a finer cut could tear apart (text looks for key blocks over \\n only)."""
    return re.split("(\r\n|[\n\r\u2028\u2029])", value)


def _stars(value):
    """A hidden text with *** for each of its lines and with its breaks: for the count, never shown."""
    parts = pieces(value)
    last = parts[-1] if len(parts) > 1 else "***"  # nothing after a last break is no line
    parts[::2] = ["***"] * (len(parts) // 2) + [last and "***"]
    return "".join(parts)


def _changed(old, new):
    """How many lines of old are masked in new, which has the same breaks: the one count for tour text and commands."""
    return sum(a != b for a, b in zip(pieces(old)[::2], pieces(new)[::2]))


def command(run):
    """An after_merge run: (masked text, lines changed). Keeps the operation and target."""
    if _key_blocks([run]) != [run]:
        return "***", _changed(run, _stars(run))
    out = _simple(run)
    edits = [(s, e, "") for s, e, _ in _spans(out, False)]  # a value in quotes may go over a break
    return _tokens(_edit(out, edits), True), _changed(run, _tokens(_edit(out, edits, _stars), True))


def text(value):
    """Tour text: rules 1, 2, 3 and 6 only (rules 4 and 5 would eat ordinary sentences). (masked text, lines changed)."""
    old = value.split("\n")
    new = [_tokens(_simple(line), False) if line != "***" else line for line in _key_blocks(old)]
    return "\n".join(new), _changed(value, "\n".join(_stars(a) if b == "***" else b for a, b in zip(old, new)))


def hunk(lines):
    """Diff content lines of one hunk (each with its marker + - or space): (masked lines, lines changed)."""
    kinds = [(l[:1] or " ") for l in lines]  # an empty line is context
    body, hidden = [l[1:] for l in lines], set()
    for side in ("-", "+"):  # rule 1 per side, as for rules 4 and 5: a removed -----END ends no added block
        rows = [i for i, k in enumerate(kinds) if k in (" ", side)]
        hidden.update(i for i, b in zip(rows, _key_blocks([body[i] for i in rows])) if b == "***")
    # a hidden line keeps its text until the end: the other side's join needs its option and its backslash
    body = [b if k == "\\" else _simple(b) for b, k in zip(body, kinds)]
    edits = [[] for _ in lines]
    for side in ("-", "+"):
        group = []
        for i, k in enumerate(kinds):
            if k not in (" ", side):
                continue
            group.append(i)
            if not body[i].rstrip().endswith("\\"):
                _join(group, body, edits)
                group = []
        _join(group, body, edits)
    out = []
    for i, (line, kind, b, e) in enumerate(zip(lines, kinds, body, edits)):
        merged = []
        for s, t, lead in sorted(e):
            if merged and s < merged[-1][1]:
                merged[-1] = (merged[-1][0], max(t, merged[-1][1]), merged[-1][2])
            else:
                merged.append((s, t, lead))
        out.append(line if kind == "\\" else line[:1] + ("***" if i in hidden else _tokens(_edit(b, merged), False)))
    return out, sum(a != b for a, b in zip(lines, out))


def _join(group, body, edits):
    """Rules 4 and 5 over one joined group of continued lines; pieces cut at the line borders."""
    if not group:
        return
    pieces = [body[i].rstrip()[:-1] if body[i].rstrip().endswith("\\") else body[i] for i in group]
    starts, pos = [], 0
    for p in pieces:
        starts.append(pos)
        pos += len(p)
    for s, e, lead in _spans("".join(pieces), True):
        first = True
        for i, p, a in zip(group, pieces, starts):
            lo, hi = max(s, a), min(e, a + len(p))
            if lo < hi:
                edits[i].append((lo - a, hi - a, lead if first else ""))
                first = False


def block(lines):
    """All lines of a file block, headers included: (lines, lines changed). The diff --git, ---, +++
    and @@ lines are never changed; the content lines of each hunk are masked as one hunk."""
    out, content, in_hunk, changed = [], [], False, 0

    def flush():
        nonlocal content, changed
        done, count = hunk(content)
        out.extend(done)
        changed += count
        content = []
    for line in lines:
        if line.startswith("diff --git "):
            flush()
            in_hunk = False
        elif line.startswith("@@ "):
            flush()
            in_hunk = True
        elif in_hunk:
            content.append(line)
            continue
        out.append(line)
    flush()
    return out, changed
