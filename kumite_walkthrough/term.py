"""Terminal helpers: the display path of outside text, the colour decision, the key terminal (spec 4.15)."""
import os
import re
import sys

from kumite_walkthrough import Problem, mask

NO_TERMINAL = "view needs a terminal; use render --md or --html"
# control characters, bidi controls (they reorder what a person reads), line separators, lone surrogates
_UNSAFE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ud800-\udfff]")
COLORS = {"add": 32, "remove": 31, "hunk": 36, "comment": 90, "string": 33, "number": 35, "keyword": 34, "strong": 1}


def pieces(value):
    """Tour text cut at its line breaks: a line, a break, a line and so on. Only for what is shown, after the mask: a finer
    cut than \\n could tear a secret apart, so mask.py cuts at \\n alone and counts so too."""
    return re.split("(\r\n|[\n\r\u2028\u2029])", value)


def clean(text, one_line=False):
    """Text safe to write to a terminal: a tab becomes four spaces, every character of _UNSAFE becomes ?, so no
    escape sequence gets through. A newline stays, but in a one-line field a line break is shown as its escape."""
    if one_line:
        parts = pieces(text)
        parts[1::2] = [gap.encode("unicode_escape").decode("ascii") for gap in parts[1::2]]
        text = "".join(parts)
    return _UNSAFE.sub("?", text.replace("\t", "    "))


def show(value, kind):
    """The one way of outside text to a terminal: mask first, then clean. Gives (what to show, how much was masked).
    kind: "line" a one-line tour field, a link's title or address; "story" tour text with newlines, \\r\\n is one;
    "joined" a one-line tour field too, but each run of line breaks is shown as one space;
    "command" an after_merge run; "hunk" and "block" a list of diff lines, as mask.hunk and mask.block take it;
    "name" a path, ref or id: cleaned, never masked, like the header lines of a diff."""
    if kind in ("hunk", "block"):
        lines, hidden = (mask.hunk if kind == "hunk" else mask.block)(value)
        return [clean(line, True) for line in lines], hidden
    if kind == "name":
        return clean(value, True), 0
    if kind not in ("line", "joined", "story", "command"):
        raise ValueError("unknown kind of text: %r" % (kind,))
    text, hidden = (mask.command if kind == "command" else mask.text)(value)
    if kind == "joined":  # after the mask, which looks for a key before any finer cut
        text = re.sub("\n+", " ", "\n".join(pieces(text)[::2]))
    elif kind == "story":
        text = text.replace("\r\n", "\n")
    return clean(text, kind != "story"), hidden


def said(value):
    """What git, the system or another program says (its error text, an exception's), for a message of ours: one
    line, masked by the rules for commands (a git filter is one), then cleaned, and cut after the first ***: the rest
    of a secret could follow it. A name inside a message goes through model.shown instead, and is never masked."""
    before, stars, _ = show(str(value), "command")[0].partition("***")
    return before + stars


def paint(text, color, on):
    """Shown text in a colour of COLORS when colours are on. The only place that writes an escape sequence; the
    text is cleaned here too, so paint the pieces and join them, never paint twice."""
    code, text = COLORS[color], clean(text)
    return "\x1b[%dm%s\x1b[0m" % (code, text) if on else text


def enable_windows_escapes():
    """Turn on virtual-terminal output for the console (GetStdHandle(-11), SetConsoleMode with
    0x0004 added). False when ctypes is missing or either call fails."""
    try:
        import ctypes
        kernel = ctypes.windll.kernel32
        handle = kernel.GetStdHandle(-11)
        mode = ctypes.c_ulong()
        if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel.SetConsoleMode(handle, mode.value | 0x0004))
    except (ImportError, AttributeError, OSError):
        return False


def use_color(stream, environ=None, no_color=False, platform=None):
    """True when colour codes may be written to stream: it is a terminal, TERM
    is not dumb, NO_COLOR is not set, --no-color is not given (and on Windows escapes turned on)."""
    environ = os.environ if environ is None else environ
    platform = sys.platform if platform is None else platform
    try:
        tty = stream.isatty()
    except (AttributeError, ValueError):
        tty = False
    if no_color or not tty or environ.get("TERM") == "dumb" or "NO_COLOR" in environ:
        return False
    return enable_windows_escapes() if platform == "win32" else True


def key_path(platform=None):
    """The terminal device to read keys from: CONIN$ on Windows, /dev/tty elsewhere."""
    return "CONIN$" if (sys.platform if platform is None else platform) == "win32" else "/dev/tty"


def open_keys(path=None, opener=open):
    """Open the terminal as a text stream, for the keys of a tour that was read from standard input."""
    try:
        return opener(path or key_path(), "r", encoding="utf-8", errors="replace")
    except OSError:
        raise Problem(NO_TERMINAL)


def put_on_stdin(stream):
    """Make the opened terminal file descriptor 0, which curses reads."""
    os.dup2(stream.fileno(), 0)
