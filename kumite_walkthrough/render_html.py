"""The tour as one HTML page (spec 4.9): no script, nothing fetched, only the tags and attributes of that section.

Every class is a constant of this file or of svg.py. All text comes masked from render_md.blocks and is escaped here."""
import html

from kumite_walkthrough import gaps, lex, svg
from kumite_walkthrough.model import writing_to
from kumite_walkthrough.render_md import blocks

POLICY = "default-src 'none'; style-src 'unsafe-inline'"
CLASSES = ("add", "remove", "context", "hunk", "comment", "string", "number", "keyword", "url", "status", "gaps", "risk-high", "risk-medium", "risk-low")
# svg.CSS holds the only animation, and the rule that stops it when reduced motion is asked for.
CSS = """\
body { margin: 0 auto; max-width: 72rem; padding: 1rem; font: 16px/1.5 sans-serif; background: #ffffff; color: #1f2328; }
h1, h2, h3, p, li, td { overflow-wrap: anywhere; }
p, li { white-space: pre-wrap; }
section { border-top: 1px solid #8c959f; margin-top: 1.5rem; }
section section { border: 0; margin: 0; }
table { border-collapse: collapse; }
th, td { border: 1px solid #8c959f; padding: 0.25rem 0.5rem; text-align: left; vertical-align: top; }
pre { overflow-x: auto; padding: 0.5rem; border: 1px solid #8c959f; font: 13px/1.4 monospace; }
a { color: #0550ae; }
.status { font-weight: bold; }
.url { font-size: 0.85em; }
.risk-high, .risk-medium, .risk-low { font-weight: bold; }
.risk-high { color: #a40e26; }
.risk-medium { color: #7d4e00; }
.risk-low { color: #1a6331; }
.add { background: #dafbe1; }
.remove { background: #ffebe9; }
.hunk { color: #0550ae; }
.comment { color: #57606a; }
.string { color: #0a3069; }
.number { color: #953800; }
.keyword { color: #a40e26; }
@media (prefers-color-scheme: dark) {
body { background: #0d1117; color: #e6edf3; }
a, .hunk { color: #79c0ff; }
.add { background: #12361f; }
.remove { background: #4b1a1d; }
.comment { color: #a5adb8; }
.string { color: #a5d6ff; }
.number { color: #ffa657; }
.keyword { color: #ff9d94; }
.risk-high { color: #ff9d94; }
.risk-medium { color: #ffb454; }
.risk-low { color: #7ee29a; }
}
""" + svg.CSS
_SIDE = {"+": "add", "-": "remove"}


def _esc(text):
    return html.escape(text, quote=True)


def _span(cls, inner):
    return '<span class="%s">%s</span>' % (cls, inner)


def line(row):
    """One "header" or "diff" line of gaps.Line, coloured by its first character and by the lexer."""
    if row.kind == "header":
        return _span("hunk", _esc(row.text))
    mark, code = row.text[:1], row.text[1:]
    spans = [("plain", code)] if mark == "\\" else lex.spans(row.path, code)  # "\ No newline ..." is no code
    return _span(_SIDE.get(mark, "context"), _esc(mark) + "".join(
        _esc(text) if cls == "plain" else _span(cls, _esc(text)) for cls, text in spans))


def _list(items):
    return "<ul>\n%s</ul>\n" % "".join("<li>%s</li>\n" % x for x in items)


def _link(title, address, linked):
    name = '<a href="%s" rel="noopener noreferrer">%s</a>' % (_esc(address), _esc(title)) if linked else _esc(title)
    return name + " " + _span("url", _esc(address))


def _stops(rows):
    """The list of the stops. The colour of a risk only repeats its word."""
    return _list('<a href="#%s">%s: %s</a> %s<p>%s</p>' % (_esc(sid), _esc(sid), _esc(heading), _span("risk-" + risk, risk + " risk"), _esc(line))
                 for sid, heading, risk, line in rows)


def _table(rows):
    head = "".join('<th scope="col">%s</th>' % _esc(x) for x in rows[0])
    body = "".join("<tr>%s</tr>\n" % "".join("<td>%s</td>" % _esc(x) for x in row) for row in rows[1:])
    return "<table>\n<thead><tr>%s</tr></thead>\n<tbody>\n%s</tbody>\n</table>\n" % (head, body)


def render(result):
    """The page of a check that may be shown; it ends with one newline."""
    tour, parts, title = result.tour, [], ""
    tags = {"head": "h2", "sub": "h3", "text": "p"}
    stopped = False  # is a section open?
    with writing_to():  # a document is UTF-8, whatever the terminal is
        found = blocks(result)
    for kind, value in found:
        if kind == "title":
            title = _esc(value)
            parts.append("<h1>%s</h1>\n" % title)
        elif kind in tags:
            parts.append("<%s>%s</%s>\n" % (tags[kind], _esc(value), tags[kind]))
        elif kind == "status":
            parts.append('<p class="status">%s</p>\n' % _esc(value))
        elif kind == "items":
            parts.append(_list(map(_esc, value)))
        elif kind == "links":
            parts.append(_list(_link(*x) for x in value))
        elif kind == "stops":
            parts.append(_stops(value))
        elif kind == "risk":
            parts.append("<p>%s%s</p>\n" % (_span("risk-" + value[0], "Risk: " + value[0]), _esc(". " + value[1] if value[1] else "")))
        elif kind == "table":
            parts.append(_table(value))
        elif kind == "run":
            parts.append("<pre><code>%s\n</code></pre>\n" % _esc("\n".join(value)))
        elif kind == "lines":
            parts.append(gaps.as_html(value, line))
        elif kind == "diagram":
            parts.append(svg.draw(tour["parts"], tour["ties"], title=value) + "\n")
        elif kind == "active":
            parts.append(svg.draw(tour["parts"], tour["ties"], value[0], value[1], notes=False) + "\n")
        elif kind in ("stop", "part"):
            parts.append("</section>\n" * stopped + '<section id="%s">\n' % _esc(value))
            stopped = True
        else:
            raise ValueError("unknown kind of block: %r" % (kind,))
    return ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            '<meta http-equiv="Content-Security-Policy" content="%s">\n<title>%s</title>\n<style>\n%s</style>\n</head>\n'
            "<body>\n<main>\n%s%s</main>\n</body>\n</html>\n" % (
                _esc(POLICY), title, CSS, "".join(parts), "</section>\n" * stopped))
