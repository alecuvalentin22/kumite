"""The approval view (spec 4.19): what a person needs to decide, from a cover.Result alone. It takes no decision,
records none, and only shows the after-merge commands; nothing here runs one."""
import collections

from kumite_walkthrough import gaps, term

# All text in it is masked and safe for a terminal; a document still escapes it. header: lines. status: one line.
# gaps: the Lines of gaps.lines. stops: Stop rows. checks: lines, in the order to look at them. commands:
# (stop id, command) in the order of the tour. origin: where the commands come from, None for "none".
# hidden: how many lines or fields were masked.
View = collections.namedtuple("View", "header status gaps stops checks commands origin hidden")
# files: the paths of its hunks. findings: (id, level) of its open findings.
Stop = collections.namedtuple("Stop", "id heading risk files findings")
NOT_A_GO = "This approves nothing: a person decides."  # stands right after the status, in every document
WHERE = {"range": "{0.base}..{0.head}", "worktree": "{0.base}..worktree", "staged": "{0.base}..index"}


def status(result):
    """R12: the first that applies. Any error comes before what the findings say."""
    gaps.need_shown(result)
    if not result.ok:
        return "NOT READY: check failed (%d errors)" % len(result.errors)
    if not result.ready:
        return "NOT READY: %d open blocker/important findings" % len(result.holding)
    return "READY"


def complete(result):
    """The same answer for the reader of a document, who could take the word READY for an approval."""
    gaps.need_shown(result)

    def many(count, one, more):
        return "%d %s" % (count, one if count == 1 else more)
    if not result.ok:
        return "Not complete: the check found %s, listed under Details" % many(len(result.errors), "problem", "problems")
    if not result.ready:
        return "Not complete: %s open" % many(len(result.holding), "blocker or important finding is", "blocker or important findings are")
    return "Complete: every piece of the change is explained"


def _header(result, bare):
    hunks, left = result.source.hunks, len(result.coverage.unclaimed)
    return ["source: " + result.source.source,
            "change: " + WHERE[result.source.source].format(result.source),
            "files: %d" % len({h.path for h in hunks}),
            "lines: +%d -%d" % (sum(h.added for h in hunks), sum(h.removed for h in hunks)),
            "coverage: %d of %d hunks claimed" % (len(hunks) - left, len(hunks)) + (", %d not covered" % left if left else ""),
            "blocks without lines: %d" % len(bare)]


def view(result):
    """The View of a check that may be shown."""
    said, (rows, hidden) = status(result), gaps.lines(result)
    tour, by_id = result.tour, {h.id: h for h in result.source.hunks}
    bare = [h for h in result.source.hunks if h.kind != "text"]

    def show(value, kind="line"):
        nonlocal hidden
        text, count = term.show(value, kind)
        hidden += count
        return text
    still = {f["id"]: f["level"] for f in tour["findings"] if f["state"] == "open"}
    stops = []
    for s in tour["stops"]:
        files = dict.fromkeys(gaps.name(by_id[i].path) for i in s["hunks"] if i in by_id)  # an unknown id is under Problems
        found = dict.fromkeys(i for i in s["finding_ids"] if i in still)
        stops.append(Stop(s["id"], show(s["heading"]), s["risk"], tuple(files), tuple((i, still[i]) for i in found)))
    checks = ["%s: no lines shown (%s); look at the file itself" % (gaps.name(h.id), h.kind) for h in bare]
    checks += ["%s, high risk: %s" % (s["id"], show(s["risk_reason"])) for s in tour["stops"] if s["risk"] == "high"]
    checks += ["%s: %s" % (s["id"], show(item)) for s in tour["stops"] for item in s["check_by_hand"]]
    commands = [(c["stop"], show(c["run"], "command")) for c in tour["after_merge"]]
    origin = gaps.name(tour["after_merge_source"]) if commands else None
    return View(_header(result, bare), said, rows, stops, checks, commands, origin, hidden)


def lines(v):
    """The View as plain lines of text."""
    out = v.header + (["%d lines hold masked values" % v.hidden] if v.hidden else []) + [v.status, ""]
    if v.gaps:
        out += [row.text for row in v.gaps] + [""]
    out.append("stop | heading | risk | files | open findings")
    out += [" | ".join((s.id, s.heading, s.risk, str(len(s.files)), ", ".join("%s %s" % f for f in s.findings) or "none"))
            for s in v.stops]
    out += ["", "Check before approving"] + (["- " + c for c in v.checks] or ["none listed"])
    out += ["", "After merge"]
    if not v.commands:
        return out + ["none listed (the tour says so)"]
    return out + ["copied from " + v.origin] + ["%d. [%s] %s" % (n, stop, run) for n, (stop, run) in enumerate(v.commands, 1)]
