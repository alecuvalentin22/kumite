"""Terminal helpers: safe text, the colour and link decision, the key terminal (spec 4.15)."""
import os
import re
import sys

from kumite_walkthrough import Problem

NO_TERMINAL = "view needs a terminal; use render --md or --html"
_UNSAFE = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def clean(text):
    """Text safe to write to a terminal: a tab becomes four spaces; every other character below
    U+0020 (newline stays), U+007F and U+0080-U+009F becomes ?, so no escape sequence gets through."""
    return _UNSAFE.sub("?", text.replace("\t", "    "))


def link(text, href, on):
    """text as a terminal hyperlink when links are on, else the text alone."""
    return "\x1b]8;;%s\x1b\\%s\x1b]8;;\x1b\\" % (href, text) if on else text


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
    """True when colour codes and hyperlinks may be written to stream: it is a terminal, TERM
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
