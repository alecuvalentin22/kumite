"""R10 steps 3 to 5 (spec 3.7): which words of tour text are file mentions, and are they changed files."""
import json
import re

from kumite_walkthrough import texttok
from kumite_walkthrough.model import Error

LISTED = frozenset("Makefile GNUmakefile Dockerfile Containerfile Jenkinsfile Vagrantfile Procfile Gemfile "
                   "Rakefile Brewfile Justfile LICENSE LICENCE COPYING NOTICE README CHANGELOG AUTHORS "
                   "CODEOWNERS VERSION".split())
_EXT = re.compile(r"^[^/]+\.[A-Za-z][A-Za-z0-9]{0,7}$")
_SHAPED = re.compile(r"^[A-Za-z0-9_.-]+( [A-Za-z0-9_.-]+)*\.[A-Za-z][A-Za-z0-9]{0,7}$")
_ODD = re.compile("[\x00-\x1f\x7f-\x9f]")


def _shown(name):
    """A name inside an error line: a JSON string when it holds a control character or starts with a quote."""
    return json.dumps(name, ensure_ascii=False) if _ODD.search(name) or name.startswith('"') else name


class Tree:
    """The known file paths (step 4: base, head, index, untracked, as the caller gathered them) and the
    hunks of the diff. problems(text) gives the error texts of one text."""

    def __init__(self, known, hunks):
        self.files = set(known)
        self.folders = {p[:i] for p in self.files for i, c in enumerate(p) if c == "/"}
        self.roots = {p.split("/")[0] for p in self.files}
        self.leaves = {p.rsplit("/", 1)[-1] for p in self.files}
        self.hunks = hunks
        self.changed = {h.path for h in hunks}

    def _mention(self, name, line, whole):
        """Step 3: is the trimmed name T a mention? `whole` is true for a backtick span with no white space."""
        if line is None and name in self.folders:
            return False
        if name in self.files:
            return True
        last = name.rsplit("/", 1)[-1]
        shaped = bool(_EXT.match(last)) or last in LISTED
        if "/" in name:
            return shaped or name.split("/")[0] in self.roots
        return (whole and (last in LISTED or last in self.leaves or bool(_SHAPED.match(name)))) or (
            line is not None and (shaped or last in self.leaves))

    def _judge(self, name, line):
        """Step 5: the error text for a mention, or None."""
        if name not in self.changed:
            return "%s is not a file of this diff; write a changed path, or reword it if it is not a file" % _shown(name)
        if line is not None:
            own = [h for h in self.hunks if h.path == name]
            side = "new" if any(h.new_count for h in own) else "old"
            for h in own:
                start, count = (h.new_start, h.new_count) if side == "new" else (h.old_start, h.old_count)
                if count and start <= line[0] and line[1] <= start + count - 1:
                    return None
            first, last = line
            return "%s:%s is outside the changed lines" % (_shown(name), first if first == last else "%d-%d" % line)
        return None

    def problems(self, text):
        out = []

        def test(candidate, line, whole=False):
            t = texttok.trim(candidate)
            if t.name is not None and self._mention(t.name, line or t.line, whole):
                out.append(self._judge(t.name, line or t.line))
        for c in texttok.candidates(text):
            if c.kind == "span" and c.runs:  # white space inside: the whole span first (r018-WT-1)
                t = texttok.trim(c.text)
                if t.name is not None and (t.name in self.files or _SHAPED.match(t.name)):
                    out.append(self._judge(t.name, c.line or t.line))
                else:
                    for k, run in enumerate(c.runs):
                        test(run.text, c.line if k == len(c.runs) - 1 else None)
            else:
                test(c.text, c.line, whole=c.kind == "span")
        return [x for x in out if x]


def _texts(obj):
    """(location, text) of every scanned field: not title, summary, finding text, hrefs or commands."""
    for i, part in enumerate(obj.get("parts", [])):
        yield "parts[%d].name" % i, part.get("name")
    for i, tie in enumerate(obj.get("ties", [])):
        yield "ties[%d].note" % i, tie.get("note")
    for i, stop in enumerate(obj.get("stops", [])):
        at = "stops[%d]" % i
        for key in ("heading", "story", "risk_reason"):
            yield "%s.%s" % (at, key), stop.get(key)
        for j, item in enumerate(stop.get("check_by_hand", [])):
            yield "%s.check_by_hand[%d]" % (at, j), item
        for key in ("given", "yields"):
            yield "%s.example.%s" % (at, key), stop.get("example", {}).get(key)
        for j, link in enumerate(stop.get("see_also", [])):
            yield "%s.see_also[%d].title" % (at, j), link.get("title")


def check(obj, known, hunks):
    """The E-TEXT-PATH errors of a checked tour, in field order."""
    tree = Tree(known, hunks)
    return [Error("E-TEXT-PATH", loc, msg) for loc, text in _texts(obj) if isinstance(text, str)
            for msg in tree.problems(text)]
