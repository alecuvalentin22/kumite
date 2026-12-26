import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import walkthrough_fixture as fixture  # noqa: E402
from kumite_walkthrough import Problem, cover, describe, gitrun, select, sources  # noqa: E402

SOURCES = ("range", "worktree", "staged")


def codes(result):
    return [(e.code, e.location) for e in result.errors]


class CoverTests(unittest.TestCase):
    def change(self, source="worktree", files=None):
        """A repo with one change (a.py, b.py and what `files` adds) seen as `source`, and a valid tour of it."""
        repo = fixture.make(self)
        repo.write("a.py", "".join("%d\n" % i for i in range(1, 31)))
        repo.write("b.py", "one\n")
        repo.write("same.py", "same\n")
        base = repo.commit("one")
        repo.write("a.py", "".join("%s\n" % ("x" if i in (2, 28) else i) for i in range(1, 31)))
        repo.write("b.py", "two\n")
        for name, data in (files or {}).items():
            repo.write(name, data)
        head = None
        if source == "range":
            head = repo.commit("two")
        elif source == "staged":
            repo.git("add", "-A")
        return repo, self.tour(repo, source, base, head)

    def tour(self, repo, source, base, head=None):
        got = sources.read(repo.top, source, base, head)
        tour = dict(describe.example(), source=source, base=base, diff_sha256=got.sha256)
        if head:
            tour["head"] = head
        tour["stops"] = [dict(tour["stops"][0], id="S%d" % (i + 1), hunks=[hid]) for i, hid in enumerate(got.ids)]
        return tour

    def check(self, repo, tour, path=None):
        return cover.check(repo.top, json.dumps(tour).encode(), path)

    def nothing_shown(self, result, stage):
        self.assertEqual((result.stage, result.ok, result.may_show, result.ready), (stage, False, False, False))
        self.assertEqual((result.tour, result.source, result.coverage, result.holding), (None,) * 4)

    def test_valid_tour_of_each_source(self):
        for source in SOURCES:
            with self.subTest(source):
                repo, tour = self.change(source)
                got = self.check(repo, tour)
                self.assertEqual((got.errors, got.stage, got.ok, got.may_show, got.ready), ((), 0, True, True, True))
                self.assertEqual((got.tour, got.source.source, got.holding, got.not_compared), (tour, source, (), ()))
                self.assertEqual(got.coverage, ({"a.py#1": (0,), "a.py#2": (1,), "b.py#1": (2,)}, ()))
                self.assertEqual(list(got.coverage.claims), list(got.source.ids))

    def test_later_stage_does_not_run_after_an_error(self):
        repo, tour = self.change()
        bad = dict(tour, diff_sha256="0" * 64)
        with mock.patch.object(gitrun, "_call", side_effect=AssertionError("git was run")):
            for raw, want in ((b"", [("E-JSON", "input")]),
                              (json.dumps(dict(bad, title="")).encode(), [("E-FIELD", "title")]),
                              (json.dumps(dict(bad, stops=tour["stops"][:1] * 2)).encode(), [("E-ID", "stops[1].id")])):
                got = cover.check(repo.top, raw)
                self.assertEqual(codes(got), want)
                self.nothing_shown(got, 1 if raw == b"" else 2)
                self.assertIsNone(got.not_compared)
        with mock.patch.object(sources, "read", side_effect=AssertionError("the change was read")):
            got = self.check(repo, dict(bad, base="0" * 40))
        self.assertEqual(codes(got), [("E-REF", "base")])
        self.nothing_shown(got, 3)

    def test_field_and_id_errors_come_together(self):
        repo, tour = self.change()
        tour["stops"][0]["finding_ids"] = ["F9"]
        self.assertEqual(codes(self.check(repo, dict(tour, title=""))), [("E-FIELD", "title"), ("E-ID", "stops[0].finding_ids[0]")])

    def test_unknown_commit_and_moved_head(self):
        for source in SOURCES:
            with self.subTest(source):
                repo, tour = self.change(source)
                repo.git("tag", "-a", "-m", "t", "t1", tour["base"])
                tag = repo.git("rev-parse", "t1")
                for bad in ("0" * 40, "0" * 64, tag, repo.git("rev-parse", "HEAD^{tree}")):
                    self.assertEqual(codes(self.check(repo, dict(tour, base=bad))), [("E-REF", "base")])
                if source == "range":
                    self.assertEqual(codes(self.check(repo, dict(tour, base=tag, head=tag))), [("E-REF", "base"), ("E-REF", "head")])
                repo.git("commit", "-q", "--allow-empty", "-m", "more")
                got = self.check(repo, tour)
                self.assertEqual(codes(got), [] if source == "range" else [("E-REF", "base")])
                if source != "range":
                    self.assertEqual(got.errors[0].text, tour["base"] + " is not HEAD now")

    def test_what_git_cannot_read_is_a_problem(self):
        repo, tour = self.change()
        for folder, message in ((repo.dir, "not a git work tree: " + repo.dir), (repo.top, "no commit yet: worktree and staged need HEAD")):
            repo.git("symbolic-ref", "HEAD", "refs/heads/none")
            with self.assertRaises(Problem) as ctx:
                cover.check(folder, json.dumps(tour).encode())
            self.assertEqual(str(ctx.exception), message)

    def test_tour_file_inside_worktree_diff(self):
        repo, tour = self.change(files={".gitignore": "out/\n", "tour.json": "{}", "out/tour.json": "{}"})
        inside, outside = os.path.join(repo.top, "tour.json"), os.path.join(repo.dir, "link.json")
        default = select.tour_path(repo.top, "worktree", tour["base"])
        got = self.check(repo, tour, inside)
        self.assertEqual(codes(got), [("E-SELF", inside)])
        self.assertIn("save it as " + default, got.errors[0].text)
        self.nothing_shown(got, 3)
        self.assertEqual(codes(self.check(repo, dict(tour, base="0" * 40), inside)), [("E-REF", "base"), ("E-SELF", inside)])
        os.symlink(inside, outside)
        self.assertEqual(codes(self.check(repo, tour, outside)), [("E-SELF", outside)])
        os.makedirs(os.path.dirname(default))
        Path(default).write_text("{}")
        os.unlink(outside)
        Path(outside).write_text("{}")
        for good in (default, outside, os.path.join(repo.top, "out", "tour.json"), None):
            self.assertEqual(codes(self.check(repo, tour, good)), [])
        with self.assertRaises(Problem):
            self.check(repo, tour, os.path.join(repo.dir, "gone.json"))

    def test_tour_file_beside_a_staged_or_range_diff(self):
        for source in ("range", "staged"):
            repo, tour = self.change(source)
            repo.write("tour.json", "{}")
            self.assertEqual(codes(self.check(repo, tour, os.path.join(repo.top, "tour.json"))), [])

    def test_stale_per_source(self):
        def edit(repo):
            repo.write("b.py", "three\n")

        def loose(repo):
            repo.write("new.py", "n\n")

        def add(repo):
            repo.write("b.py", "three\n")
            repo.git("add", "b.py")

        def branch(repo):
            repo.git("checkout", "-q", "-b", "other")
            repo.write("b.py", "three\n")
            repo.commit("three")
        for source, act, stale in (("worktree", edit, 1), ("worktree", loose, 1), ("staged", add, 1), ("staged", edit, 0), ("range", branch, 0)):
            with self.subTest(source=source, act=act.__name__):
                repo, tour = self.change(source)
                self.assertEqual(codes(self.check(repo, tour)), [])
                act(repo)
                got = self.check(repo, tour)
                self.assertEqual(codes(got), [("E-STALE", "diff_sha256")] * stale)
                if stale:
                    self.nothing_shown(got, 4)
        for source in SOURCES:
            repo, tour = self.change(source)
            self.assertEqual(codes(self.check(repo, dict(tour, diff_sha256="0" * 64))), [("E-STALE", "diff_sha256")])

    def test_mask_error_is_stage_4_and_stops_stage_5(self):
        repo, tour = self.change()
        tour["stops"].pop()
        got = self.check(repo, dict(tour, masked_paths=["b.py", "c.py"]))
        self.assertEqual(codes(got), [("E-MASK", "masked_paths[1]")])
        self.nothing_shown(got, 4)
        self.assertEqual(codes(self.check(repo, dict(tour, masked_paths=["c.py"], diff_sha256="0" * 64))), [("E-STALE", "diff_sha256")])
        self.assertEqual(codes(self.check(repo, dict(tour, masked_paths=["b.py"]))), [("E-HUNK-UNCLAIMED", "b.py#1")])

    def test_each_rule_beside_its_valid_twin_for_each_source(self):
        def focus(**kw):
            return lambda t: t["stops"][1]["focus"][0].update(kw)
        wrong = [("E-MASK", "masked_paths[0]", lambda t: t.update(masked_paths=["same.py"])),
                 ("E-HUNK-UNKNOWN", "stops[2].hunks[1]", lambda t: t["stops"][2]["hunks"].append("b.py#2")),
                 ("E-HUNK-TWICE", "stops[2].hunks[1]", lambda t: t["stops"][2]["hunks"].append("a.py#2")),
                 ("E-HUNK-UNCLAIMED", "b.py#1", lambda t: t["stops"].pop()),
                 ("E-FOCUS", "stops[1].focus[0]", focus(first=2, last=2)), ("E-FOCUS", "stops[1].focus[0]", focus(path="b.py")),
                 ("E-TEXT-PATH", "stops[0].story", lambda t: t["stops"][0].update(story="See a.py:15.")),
                 ("E-FINDING", "stops[1].finding_ids[0]", lambda t: t["findings"][0].update(line=2)),
                 ("E-FINDING", "findings[0]", lambda t: t["stops"][1].update(finding_ids=[]))]
        for source in SOURCES:
            repo, tour = self.change(source)
            tour["masked_paths"] = ["b.py"]
            tour["stops"][0]["story"] = "See a.py:2."
            tour["stops"][1].update(focus=[{"path": "a.py", "side": "old", "first": 28, "last": 28}], finding_ids=["F1"])
            tour["findings"] = [{"id": "F1", "level": "nit", "state": "open", "text": "t", "path": "a.py", "line": 28}]
            self.assertEqual(codes(self.check(repo, tour)), [])
            for code, location, spoil in wrong:
                with self.subTest(source=source, code=code):
                    bad = json.loads(json.dumps(tour))
                    spoil(bad)
                    self.assertEqual(codes(self.check(repo, bad)), [(code, location)])

    def test_unknown_hunk(self):
        repo, tour = self.change()
        stop = tour["stops"][0]
        stop["hunks"].append("a.py#9")
        stop["focus"] = [{"path": "a.py", "side": "new", "first": 2, "last": 2}, {"path": "a.py", "side": "new", "first": 28, "last": 28}]
        stop["finding_ids"] = ["F1"]
        stop["story"] = "See same.py here."
        tour["findings"] = [{"id": "F1", "level": "nit", "state": "open", "text": "t", "path": "a.py", "line": 28}]
        got = self.check(repo, tour)
        self.assertEqual(codes(got), [("E-FINDING", "stops[0].finding_ids[0]"), ("E-FOCUS", "stops[0].focus[1]"),
                                      ("E-HUNK-UNKNOWN", "stops[0].hunks[1]"), ("E-TEXT-PATH", "stops[0].story")])
        self.assertEqual((got.stage, got.may_show, got.ready, got.coverage.unclaimed), (5, True, False, ()))
        self.assertNotIn("a.py#9", got.coverage.claims)

    def test_hunk_claimed_twice(self):
        repo, tour = self.change()
        tour["stops"][1]["hunks"].append("a.py#1")
        got = self.check(repo, tour)
        self.assertEqual(codes(got), [("E-HUNK-TWICE", "stops[1].hunks[1]")])
        tour["stops"][2]["hunks"].insert(0, "a.py#1")
        got = self.check(repo, tour)
        self.assertEqual(codes(got), [("E-HUNK-TWICE", "stops[1].hunks[1]")])  # once for each id
        self.assertEqual(got.errors[0].text, "a.py#1 is claimed by more than one stop: S1, S2, S3")
        self.assertEqual(got.coverage.claims["a.py#1"], (0, 1, 2))

    def test_unclaimed_hunk_fails_and_is_listed(self):
        for source in SOURCES:
            with self.subTest(source):
                repo, tour = self.change(source)
                del tour["stops"][1]
                got = self.check(repo, tour)
                self.assertEqual(codes(got), [("E-HUNK-UNCLAIMED", "a.py#2")])
                self.assertEqual((got.stage, got.may_show, got.ready), (5, True, False))
                self.assertEqual((got.coverage.unclaimed, got.coverage.claims["a.py#2"]), (("a.py#2",), ()))

    def test_unclaimed_binary_half_of_a_change_of_type(self):
        repo = fixture.make(self)
        repo.write("x", b"\0one")
        base = repo.commit("one")
        os.unlink(os.path.join(repo.top, "x"))
        os.symlink("target", os.path.join(repo.top, "x"))
        tour = self.tour(repo, "worktree", base)
        self.assertEqual(codes(self.check(repo, tour)), [])
        tour["stops"] = [s for s in tour["stops"] if s["hunks"] == ["x#1"]]
        self.assertEqual(codes(self.check(repo, tour)), [("E-HUNK-UNCLAIMED", "x#0")])

    def test_error_location_with_newline_is_one_line(self):
        try:
            repo, tour = self.change(files={"n\nl": "x\n"})
        except OSError:
            self.skipTest("the file system refuses the name")
        self.assertEqual(codes(self.check(repo, tour)), [])
        tour["stops"] = [s for s in tour["stops"] if s["hunks"] != ["n\nl#1"]]
        got = self.check(repo, tour)
        self.assertEqual(cover.lines(got.errors), ['E-HUNK-UNCLAIMED "n\\u000al#1": no stop claims this hunk'])
        self.assertEqual(got.coverage.unclaimed, ("n\nl#1",))

    def test_unclaimed_hunks_are_sorted_by_number(self):
        repo = fixture.make(self)
        repo.write("a", "".join("%d\n" % i for i in range(120)))
        base = repo.commit("one")
        repo.write("a", "".join("%s\n" % ("x" if i % 10 == 5 else i) for i in range(120)))
        tour = self.tour(repo, "worktree", base)
        del tour["stops"][1:]
        self.assertEqual(codes(self.check(repo, tour)), [("E-HUNK-UNCLAIMED", "a#%d" % i) for i in range(2, 13)])

    def test_errors_sorted_and_capped(self):
        repo, tour = self.change()
        tour["stops"][0]["hunks"] += ["no.py#%d" % i for i in range(249)]
        tour["stops"][0]["story"] = "See same.py."
        got = self.check(repo, tour)
        self.assertEqual(codes(got), [("E-HUNK-UNKNOWN", "stops[0].hunks[%d]" % i) for i in range(1, 250)] + [("E-TEXT-PATH", "stops[0].story")])
        out = cover.lines(got.errors)
        self.assertEqual((len(out), out[199], out[200]), (201, "E-HUNK-UNKNOWN stops[0].hunks[200]: no.py#199 is not a hunk of this diff", "... and 50 more"))
        self.assertEqual(len(cover.lines(got.errors[:200])), 200)
        many = [dict(tour["stops"][0], id="S%d" % i, risk="wrong") for i in range(12)]
        self.assertEqual(codes(self.check(repo, dict(tour, stops=many))), [("E-FIELD", "stops[%d].risk" % i) for i in range(12)])

    def test_an_unknown_key_of_many_digits_is_sorted(self):
        repo, tour = self.change()
        keys = ["[%s]" % ("9" * 5000), "[10]", "[2]", "[\u0663]"]
        got = self.check(repo, dict(tour, **{k: 1 for k in keys}))
        self.assertEqual([e.location for e in got.errors], ["[2]", "[10]", "[%s]" % ("9" * 5000), "[\u0663]"])

    def test_open_findings_hold_the_approval_and_are_no_error(self):
        repo, tour = self.change()
        tour["findings"] = [{"id": "F%d" % i, "level": level, "state": state, "text": "t"} for i, (level, state) in enumerate(
            [("blocker", "open"), ("important", "open"), ("nit", "open"), ("blocker", "closed")])]
        tour["stops"][0]["finding_ids"] = ["F0", "F1", "F2", "F3"]
        got = self.check(repo, tour)
        self.assertEqual((got.ok, got.ready, got.holding), (True, False, ("F0", "F1")))
        for f in tour["findings"][:2]:
            f["state"] = "closed"
        self.assertTrue(self.check(repo, tour).ready)

    def test_files_git_does_not_look_at_are_carried_on(self):
        repo, tour = self.change()
        repo.git("update-index", "--assume-unchanged", "same.py")
        repo.write("same.py", "hidden edit\n")
        self.assertEqual(self.check(repo, tour).not_compared, ("same.py",))
        self.assertEqual(self.check(repo, dict(tour, diff_sha256="0" * 64)).not_compared, ("same.py",))

    def test_the_change_is_read_once(self):
        repo, tour = self.change()
        with mock.patch.object(sources, "read", wraps=sources.read) as read:
            self.check(repo, tour)
        read.assert_called_once_with(repo.top, "worktree", tour["base"], None)


if __name__ == "__main__":
    unittest.main()
