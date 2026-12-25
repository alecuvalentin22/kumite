"""The block the tool writes for each untracked file of a work tree (spec 3.5)."""
import hashlib
import os
import stat
import sys

from kumite_walkthrough import Problem

CHANGED = "work tree changed during the read; run again"
_NAMES = {7: "a", 8: "b", 9: "t", 10: "n", 11: "v", 12: "f", 13: "r", 34: '"', 92: "\\"}


def quote(prefix, path):
    """prefix ("a/" or "b/") plus path, as it is, or quoted whole when a byte needs it."""
    whole = prefix.encode("ascii") + path
    if not any(c < 0x20 or c in (0x22, 0x5C, 0x7F) for c in whole):
        return whole
    out = bytearray(b'"')
    for c in whole:
        if c in _NAMES:
            out += b"\\" + _NAMES[c].encode()
        elif c < 0x20 or c == 0x7F:
            out += b"\\%03o" % c
        else:
            out.append(c)
    return bytes(out + b'"')


def mode_of(st_mode, windows=None):
    """The mode word of 3.5 for an lstat mode; on Windows a regular file is always 100644."""
    if windows is None:
        windows = sys.platform == "win32"
    if stat.S_ISLNK(st_mode):
        return "120000"
    if stat.S_ISDIR(st_mode):
        return "160000"
    return "100755" if st_mode & 0o111 and not windows else "100644"


def block(path, content, mode):
    """The block for the file `path` (bytes, from the top folder) with these bytes and mode.

    A path ending in "/" is a nested repository: content is not read (pass None)."""
    a, b = quote("a/", path), quote("b/", path)
    head = [b"diff --git " + a + b" " + b, b"new file mode " + mode.encode("ascii")]
    if path.endswith(b"/"):
        kind, digest = "other", "-"
        head[1] = b"new file mode 160000"
    else:
        digest = hashlib.sha256(content).hexdigest()
        kind = "empty" if not content else "binary" if b"\0" in content[:8000] else None
    head.append(b"kumite-content-sha256 " + digest.encode("ascii"))
    if kind:
        return b"\n".join(head + [b"kumite-kind " + kind.encode("ascii")]) + b"\n"
    pieces = content.split(b"\n")
    if pieces[-1] == b"":
        pieces.pop()
    head += [b"--- /dev/null", b"+++ " + b, b"@@ -0,0 +1,%d @@" % len(pieces)]
    text = b"\n".join(head) + b"\n" + b"".join(b"+" + p + b"\n" for p in pieces)
    return text if content.endswith(b"\n") else text + b"\\ No newline at end of file\n"


def from_disk(top, path):
    """Read `path` (bytes, relative to the folder `top`) and build its block; a file that is
    gone or unreadable means the work tree changed under us."""
    full = os.path.join(os.fsencode(top), path.rstrip(b"/"))
    try:
        st = os.lstat(full)
        if path.endswith(b"/"):
            if not stat.S_ISDIR(st.st_mode):
                raise OSError("no longer a folder")
            content = None
        elif stat.S_ISLNK(st.st_mode):
            content = os.fsencode(os.readlink(full))
        else:  # never follow a link or wait on a FIFO: a file swapped after lstat fails to open, or is not the same file
            fd = os.open(full, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
                         | getattr(os, "O_BINARY", 0))
            try:
                now = os.fstat(fd)
                if not stat.S_ISREG(now.st_mode) or (
                        os.name != "nt" and (now.st_dev, now.st_ino) != (st.st_dev, st.st_ino)):
                    raise OSError("the file changed during the read")
                with open(fd, "rb", closefd=False) as handle:
                    content = handle.read()
                st = now  # the mode that goes with these bytes
            finally:
                os.close(fd)
    except OSError:
        raise Problem(CHANGED)
    return block(path, content, mode_of(st.st_mode))
