"""R10 steps 3 to 5 (spec 3.7): which words of tour text are file mentions, and are they changed files."""
import re

from kumite_walkthrough import refs, texttok
from kumite_walkthrough.model import EXAMPLE, Error, shown

LISTED = frozenset("Makefile GNUmakefile Dockerfile Containerfile Jenkinsfile Vagrantfile Procfile Gemfile "
                   "Rakefile Brewfile Justfile LICENSE LICENCE COPYING NOTICE README CHANGELOG AUTHORS "
                   "CODEOWNERS VERSION".split())
_EXT = re.compile(r"[^/]+\.[A-Za-z][A-Za-z0-9]{0,7}")
_SHAPED = re.compile(r"[A-Za-z0-9_.-]+( [A-Za-z0-9_.-]+)*\.[A-Za-z][A-Za-z0-9]{0,7}")


class Tree:
    """The known file paths (step 4: base, head, index, untracked, as the caller gathered them,
    in the form of Hunk.path) and the hunks of the diff. problems(text) gives the error texts of one text."""

    def __init__(self, known, hunks):
        self.files = set(known)
        self.folders = {p[:i] for p in self.files for i, c in enumerate(p) if c == "/"}
        self.roots = {p.split("/")[0] for p in self.files}
        self.leaves = {p.rsplit("/", 1)[-1] for p in self.files}
        self.changed = {}  # path -> its hunks
        for h in hunks:
            self.changed.setdefault(h.path, []).append(h)

    def _mention(self, name, line, whole):
        """Step 3: is the trimmed name T a mention? `whole` is true for a backtick span with no white space."""
        if line is None and name in self.folders:
            return False
        if name in self.files:
            return True
        last = name.rsplit("/", 1)[-1]
        shaped = bool(_EXT.fullmatch(last)) or last in LISTED
        if "/" in name:
            return shaped or name.split("/")[0] in self.roots
        return (whole and (last in LISTED or last in self.leaves or bool(_SHAPED.fullmatch(name)))) or (
            line is not None and (shaped or last in self.leaves))

    def _judge(self, name, lines):
        """Step 5: the error texts for a mention with its line parts."""
        if name not in self.changed:
            return ["%s is not a file of this diff; write a changed path, or reword it if it is not a file" % shown(name)]
        own = self.changed[name]
        side = refs.own_side(own)
        return ["%s:%s is outside the changed lines" % (shown(name), first if first == last else "%d-%d" % (first, last))
                for first, last in lines if not any(refs.inside(h, side, first, last) for h in own)]

    def problems(self, text):
        out = []

        def test(candidate, line, whole=False):
            t = texttok.trim(candidate)
            if t.name is not None and self._mention(t.name, line or t.line, whole):
                out.extend(self._judge(t.name, [x for x in (t.line, line) if x]))  # `a.py:9`:3 has two
        for c in texttok.candidates(text):
            if c.kind == "span" and c.runs:  # white space inside: the whole span first (r018-WT-1)
                t = texttok.trim(c.text)
                if t.name in self.folders and not (c.line or t.line):
                    continue
                if t.name is not None and (t.name in self.files or _SHAPED.fullmatch(t.name)):
                    out.extend(self._judge(t.name, [x for x in (t.line, c.line) if x]))
                else:
                    for k, run in enumerate(c.runs):
                        test(run.text, c.line if k == len(c.runs) - 1 else None)
            else:
                test(c.text, c.line, whole=c.kind == "span")
        return out


def _texts(obj):
    """(location, text) of every scanned field: not title, summary, finding text, hrefs or commands."""
    for i, part in enumerate(obj.get("parts", [])):
        yield "parts[%d].name" % i, part.get("name")
    for i, tie in enumerate(obj.get("ties", [])):
        yield "ties[%d].note" % i, tie.get("note")
    for i, stop in enumerate(obj.get("stops", [])):
        at = "stops[%d]" % i
        for key in ("heading", "goal", "story", "risk_reason"):
            yield "%s.%s" % (at, key), stop.get(key)
        for j, item in enumerate(stop.get("check_by_hand", [])):
            yield "%s.check_by_hand[%d]" % (at, j), item
        for key, _ in EXAMPLE:
            yield "%s.example.%s" % (at, key), stop.get("example", {}).get(key)
        for j, link in enumerate(stop.get("see_also", [])):
            yield "%s.see_also[%d].title" % (at, j), link.get("title")


def check(obj, known, hunks):
    """The E-TEXT-PATH errors of a checked tour, in field order."""
    tree = Tree(known, hunks)
    return [Error("E-TEXT-PATH", loc, msg) for loc, text in _texts(obj) if isinstance(text, str)
            for msg in tree.problems(text)]
