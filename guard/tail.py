"""Read a JSON-lines file from its end, growing the window only when it must."""

from __future__ import annotations

import os
import stat

TAIL_INITIAL = 256 * 1024
TAIL_CAP = 8 * 1024 * 1024


def scan_backwards(path, visit, *, initial: int = TAIL_INITIAL, cap: int = TAIL_CAP) -> bool:
    """Call ``visit(line_bytes)`` for each non-blank line, newest first, until it returns True.

    Reads ``initial`` bytes from the end; when ``visit`` has not stopped, the window grows
    four times, up to ``cap`` bytes in all. Each line is visited once. The first line of a
    window that does not start at the file start may be cut and is not visited. Returns
    whether the whole file was covered. Raises ``OSError`` (``FileNotFoundError``) as the
    open does; a path that is not a regular file is treated as empty.
    """
    with open(path, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode):
            return True
        size = info.st_size
        window = max(1, initial)
        visited = 0
        while True:
            start = max(0, size - window)
            handle.seek(start)
            lines = handle.read(size - start).split(b"\n")
            if start > 0:
                lines = lines[1:]
            lines.reverse()
            for line in lines[visited:]:
                visited += 1
                if line.strip() and visit(line):
                    return start == 0
            if start == 0:
                return True
            if window >= cap:
                return False
            window = min(window * 4, cap)
