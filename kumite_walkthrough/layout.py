"""Pane sizes of the curses viewer as plain arithmetic (spec 4.13); no terminal needed."""
import collections

MIN_COLS, MIN_ROWS = 80, 24
DIAGRAM_COLS, DIAGRAM_ROWS_NEEDED, DIAGRAM_HEIGHT = 100, 32, 8
# y, x, h, w of a pane; top holds the diagram or the one-line part list.
Pane = collections.namedtuple("Pane", "y x h w")
Layout = collections.namedtuple("Layout", "top mode left diff text status")


def too_small_message(cols, rows):
    return "terminal too small: need %dx%d, have %dx%d" % (MIN_COLS, MIN_ROWS, cols, rows)


def compute(cols, rows, has_parts):
    """The Layout for a terminal of cols x rows, or None when it is smaller than 80x24.

    mode is "diagram" (parts and at least 100x32), "parts" (a one-line part list) or "none"
    (no parts: the top pane has no rows)."""
    if cols < MIN_COLS or rows < MIN_ROWS:
        return None
    if has_parts and cols >= DIAGRAM_COLS and rows >= DIAGRAM_ROWS_NEEDED:
        mode, top_h = "diagram", DIAGRAM_HEIGHT
    else:
        mode, top_h = ("parts", 1) if has_parts else ("none", 0)
    body = rows - top_h - 1
    left_w = min(max(cols // 4, 20), 36)
    right_x, right_w = left_w + 1, cols - left_w - 1
    diff_h = body * 3 // 5
    return Layout(Pane(0, 0, top_h, cols), mode, Pane(top_h, 0, body, left_w),
                  Pane(top_h, right_x, diff_h, right_w), Pane(top_h + diff_h, right_x, body - diff_h, right_w),
                  Pane(rows - 1, 0, 1, cols))
