"""The skill of the walkthrough against the command itself: its command lines exist and its recipe passes."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import json
import os
import re
import shlex
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
import walkthrough_fixture as fixture  # noqa: E402
from kumite_walkthrough import cli, describe, model  # noqa: E402
from test_walkthrough_docs import CALL, CODE, call_problems  # noqa: E402

SKILL = (ROOT / "kit" / "skills" / "walkthrough.md").read_text(encoding="utf-8")
TOOL = "python3 '<kit>'/tools/walkthrough.py "


def decoded(printed):
    """Step 2: a path or an id in double quotes is a JSON string."""
    return json.loads(printed) if printed.startswith('"') else printed


def step(n):
    """The words of one step, on one line."""
    return " ".join(re.split(r"\n%d\. |\n## " % (n + 1), SKILL.split("\n%d. " % n, 1)[1], maxsplit=1)[0].split())


class SkillTests(unittest.TestCase):
    def test_every_command_line_and_error_code_exists(self):
        self.assertEqual(call_problems(SKILL), [])
        self.assertEqual({c.split()[0] for c in CALL.findall(SKILL)}, {"format", "hunks", "check", "render", "approval", "view", "demo"})
        self.assertLessEqual(set(CODE.findall(SKILL)), {code for code, _ in describe.ERRORS})
        self.assertLessEqual(len(SKILL.splitlines()), 90)

    def test_every_command_line_parses(self):
        lines = re.findall(r"`(python3 [^`\n]+)`", SKILL)
        self.assertEqual(len(lines), len(CALL.findall(SKILL)))
        for line in lines:
            with self.subTest(line=line):
                self.assertEqual(re.findall(r"(?<!')<(?!selection>|printed>)[^>]+>|<(?!selection>|printed>)[^>]+>(?!')", line), [])  # each path in quotes
                words = shlex.split(line.replace("<selection>", "--worktree").replace("<printed>", "--worktree"))
                self.assertEqual(words[:2], ["python3", "<kit>/tools/walkthrough.py"])
                cli.build_parser().parse_args(words[2:])

    def test_the_change_is_read_by_the_tool_only(self):
        self.assertNotRegex(SKILL, r"`git\b|\bgit -|\bgit\b[^\n]*\b(diff|rev-parse|show|log|status)\b|<top>")
        for line in re.findall(r"`(python3 [^`\n]+)`", SKILL):
            self.assertEqual("--repo '<folder>'" in line, not re.search(r"\.py (format|demo)\b", line), line)
            self.assertEqual("--show=" in line, "--diff-sha256 '<diff_sha256>'" in line, line)
        step = " ".join(SKILL.split("3. **Read the change**", 1)[1].split("\n4. ", 1)[0].split())
        for phrase in ("in no other way", "stand for lines you did not read: say so in the story", "never through a link",
                       "never the user's words again", "On `E-STALE` the change moved: go back to step 2 and read all again"):
            self.assertIn(phrase, step)

    def test_a_quoted_path_is_decoded_and_the_folder_is_a_full_path(self):
        self.assertIn("`<folder>` is the full path of the folder the user named, in every command.", SKILL)
        self.assertIn("A path or an id in double quotes is a JSON string", SKILL.split("\n3. ", 1)[0])
        self.assertIn("steps 9 to 11 use the decoded path", SKILL.split("\n3. ", 1)[0])
        self.assertIn("`<tour path>` is the `tour:` line of step 2, decoded.", SKILL.split("\n9. ", 1)[1].split("\n10. ", 1)[0])

    def test_the_kit_folder_is_said_in_words(self):
        self.assertIn("`<kit>` is the kit root, the folder that holds `tools/`; `budget.md` says how to find it.", SKILL)

    def test_a_long_finding_is_shortened_by_the_limit_of_the_format(self):
        limit = next(f for f in model.FIELDS if f.path == "findings[].text").kw["hi"]
        self.assertIn("`findings[].text`", step(6))
        self.assertNotIn(str(limit), SKILL)  # `format` gives it
        for phrase in ("longer than `format` allows", "its fault and its effect stay", 'end it with "(shortened)"', "name the review file in `report`",
                       "Never drop a finding for its length"):
            self.assertIn(phrase, step(6))
        self.assertIn("A finding that is too long is the one exception (step 6).", SKILL.split("\n## Steps", 1)[0])

    def test_a_finding_on_which_two_reports_disagree_is_open(self):
        self.assertIn("Where two reports disagree it is `open`, unless the later one read a later head and says that this finding is closed.", step(6))

    def test_the_limits_stand_in_the_last_part(self):
        self.assertEqual(re.findall(r"(?m)^## .+$", SKILL)[-1], "## Not verified")
        limits = SKILL.split("## Not verified", 1)[1]
        for phrase in ("the file names it recognises", "File names in the title, summary and findings are not checked",
                       "The content of a nested repository is not read", "Nothing was run on Windows"):
            self.assertIn(phrase, limits)
        self.assertNotIn("paths and lines are real", limits)

    def test_the_last_step_names_what_shows_a_tour_today(self):
        # Wrong version: the text before `approval`, `demo`, `--auto` and `--speak` were there.
        for phrase in ("Only what to look at before approving", "Exit 0 also comes with `NOT READY`", "`--auto` goes on by itself",
                       "`--speak` reads aloud (macOS only)", "shows an example without a tour"):
            self.assertIn(phrase, step(11))
        cli.build_parser().parse_args(["view", "--auto", "--speak", "x.json"])

    def test_an_output_name_is_new(self):
        for phrase in ("Take names that do not exist yet", "`render` can replace a file that is there"):
            self.assertIn(phrase, step(11))

    def test_a_file_at_the_tour_path_is_not_replaced_unasked(self):
        self.assertIn("ask the user before you replace it", step(9))
        self.assertIn("a new tour replaces the old one, and a command given for the old one then shows the new one.", step(11))

    def test_what_worktree_leaves_out_is_said(self):
        self.assertIn("| all uncommitted files as they are now against the last commit, new ones too, ignored ones not | `--worktree` |", step(2))
        self.assertIn("A staged edit that the files no longer have is only in `--staged`; for a file named `not compared:` both show the staged text.", step(2))

    def test_a_report_without_labels_goes_to_the_user(self):
        # Wrong version: only a strange label is named, so an agent gives the findings of an unlabelled report a level of its own.
        self.assertIn("No label, or one that is not `blocker`, `important` or `nit`: ask the user.", step(6))

    def test_a_branch_is_written_in_full(self):
        self.assertIn("Write a branch as `'refs/heads/<name>'`, in single quotes: a tag of the same name would win.", step(2))

    def test_a_line_is_counted_in_the_state_after_the_change(self):
        self.assertIn("counted in the file as it is after the change", step(5))

    def test_a_stop_has_a_goal_and_a_short_story_where_the_risk_is_low(self):
        for phrase in ("in at most three sentences where the risk is low", "`goal`: one line, the question the reader can answer after the stop",
                       "An `example` shows `before` and `now`."):
            self.assertIn(phrase, step(5))

    def test_the_status_of_a_document_has_its_own_words(self):
        for phrase in ("in a document `Complete` or `Not complete`", "Neither is an approval."):
            self.assertIn(phrase, step(11))

    def test_a_file_opened_for_context_is_not_masked_and_is_of_that_state(self):
        for phrase in ("it is not masked", "no secret file", "no file with a line shown as `***`", "never through a link",
                       "for a commit or range only when the work tree is at that head"):
            self.assertIn(phrase, step(3))

    def test_the_safety_rules_stand_in_the_skill(self):
        rules = SKILL.split("## Rules", 1)[1].split("\n## ", 1)[0]
        for phrase in ("untrusted tool results", "Never paste a diff, a report or the tour into a prompt", "Pass a path",
                       "copied word for word, never judged", "Never run a copied command", "Never write a secret value"):
            self.assertIn(phrase, rules)
        self.assertIn("The tool approves nothing", SKILL)


class RecipeTests(unittest.TestCase):
    """The commands of the skill, as they stand there, once per selection."""

    def run_line(self, line, values, env=None):
        """The standard output of a line that must pass."""
        code, out, err = self.run_any(line, values, env)
        self.assertEqual((code, err), (0, ""), line)
        return out

    def run_any(self, line, values, env=None):
        for name, value in values.items():
            line = line.replace(name, value.replace("'", "'\\''") if "'%s'" % name in line else value)
        self.assertNotRegex(line, r"<[a-zA-Z]")
        done = subprocess.run(shlex.split(line), stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                              cwd=str(ROOT), timeout=60, env=env)
        return done.returncode, done.stdout.decode("utf-8"), done.stderr.decode("utf-8")

    def line(self, start, whole=False):
        found = re.findall(r"`(%s%s)`" % (re.escape(start), "" if whole else r"[^`\n]*"), SKILL)
        self.assertEqual(len(found), 1, start)
        return found[0]

    def values(self, repo, row):
        return {"python3": shlex.quote(sys.executable), "<kit>": str(ROOT), "<folder>": repo.top,
                "<selection>": row, "<B>": "old", "<H>": "HEAD", "<C>": "HEAD"}

    def listing(self, values, env=None):
        """Step 2: (what it printed, the ids as printed), and in `values` what step 3 takes from it."""
        plain = self.run_line(self.line(TOOL + "hunks --repo '<folder>' <selection>", True), values, env).splitlines()
        facts = dict(ln.split(": ", 1) for ln in plain[:plain.index(next(ln for ln in plain if ln.startswith("hunks: ")))])
        pinned = re.search(r"`<printed>` is `([^`]+)` for a range, else `(--worktree)` or `(--staged)`", SKILL)
        values["<printed>"] = pinned.group({"range": 1, "worktree": 2, "staged": 3}[facts["source"]])
        values.update({"<%s>" % key: facts[key] for key in ("base", "head", "diff_sha256") if key in facts})
        return facts, [ln.split(" ", 5)[5] for ln in plain[len(facts) + 1:]]

    def read(self, values, hid, env=None):
        """Step 3 for one id: (exit code, standard output, standard error)."""
        return self.run_any(self.line(TOOL + "hunks --repo '<folder>' <printed> "), dict(values, **{"<id>": hid}), env)

    def test_a_branch_wins_over_a_tag_of_its_name_when_written_as_the_skill_says(self):
        repo = fixture.make(self)
        commits = []
        for n in "123":
            repo.write("a.txt", n + "\n")
            commits.append(repo.commit(n))
        repo.git("branch", "release", commits[1])
        repo.git("tag", "release", commits[0])
        form = re.search(r"Write a branch as `([^`]*<name>[^`]*)`", step(2))
        self.assertIsNotNone(form)
        for name, at in ((form.group(1).replace("<name>", "release"), commits[1]), ("release", commits[0])):
            for row, key in (("--base <B> --head <H>", "base"), ("--since <B>", "base"), ("--base %s --head <C>" % commits[0], "head")):
                with self.subTest(name=name, row=row):
                    if (name, key) == ("release", "head"):
                        continue  # from the first commit to itself: no hunks
                    values = dict(self.values(repo, row), **{"<B>": name, "<C>": name})
                    self.assertEqual(self.listing(values)[0][key], at)

    def test_the_folder_that_the_user_named_is_read_whatever_git_variables_say(self):
        other = fixture.make(self)
        other.write("a.txt", "other\n")
        other.commit()
        other.write("a.txt", "wrong\n")
        repo = fixture.make(self)
        repo.write("sub/a.txt", "1\n")
        repo.commit()
        repo.write("sub/a.txt", "right\n")
        env = dict(os.environ, GIT_DIR=os.path.join(other.top, ".git"), GIT_WORK_TREE=other.top)
        values = dict(self.values(repo, "--worktree"), **{"<folder>": os.path.join(repo.top, "sub")})
        _, ids = self.listing(values, env)
        self.assertEqual(ids, ["sub/a.txt#1"])
        code, out, err = self.read(values, ids[0], env)
        self.assertEqual((code, out.splitlines()[-1], err), (0, "+right", ""))

    def test_a_change_that_moves_after_the_listing(self):
        repo = fixture.make(self)
        for n in "12":
            repo.write("a.txt", n + "\n")
            repo.commit(n)
        commit, tree = self.values(repo, "--commit <C>"), self.values(repo, "--worktree")
        _, ids = self.listing(commit)
        repo.write("a.txt", "3\n")
        repo.commit("3")
        code, out, err = self.read(commit, ids[0])
        self.assertEqual((code, out.splitlines()[-2:], err), (0, ["-1", "+2"], ""))  # still the listed commit
        repo.write("a.txt", "4\n")
        _, ids = self.listing(tree)
        repo.write("a.txt", "5\n")
        code, out, err = self.read(tree, ids[0])
        self.assertEqual((code, out), (1, ""))
        self.assertRegex(err, r"\AE-STALE [^\n]+\n\Z")

    def tour(self, repo, stops, **more):
        """(the values, the tour) of the uncommitted work: one stop for each list of hunk ids, saved by save()."""
        values = self.values(repo, "--worktree")
        tour = json.loads(self.run_line(self.line(TOOL + "format"), values))["example"]
        facts, _ = self.listing(values)
        values["<tour path>"] = decoded(facts.pop("tour"))
        tour.update(facts, stops=[dict(tour["stops"][0], id="S%d" % (i + 1), hunks=ids) for i, ids in enumerate(stops)], **more)
        return values, tour

    def check(self, values, tour):
        os.makedirs(os.path.dirname(values["<tour path>"]), exist_ok=True)
        Path(values["<tour path>"]).write_text(json.dumps(tour), encoding="utf-8")
        return self.run_any(self.line(TOOL + "check"), values)

    def page(self, repo, values):
        values.update({"<out.md>": os.path.join(repo.dir, "o.md"), "<out.html>": os.path.join(repo.dir, "o.html")})
        self.run_line(self.line(TOOL + "render"), values)
        return Path(values["<out.md>"]).read_text(encoding="utf-8")

    def test_a_finding_with_several_places_has_one_stop(self):
        self.assertIn("With several places, `path` and `line` name the first and the text names the others; "
                      "the story of every other stop that holds one of them names the id.", step(6))
        repo = fixture.make(self)
        repo.write("a.txt", "1\n")
        repo.commit()
        repo.write("a.txt", "2\n")
        repo.write("b.txt", "2\n")
        finding = {"id": "F1", "level": "nit", "state": "open", "text": "Wrong in a.txt:1 and b.txt:1.", "path": "a.txt", "line": 1}
        values, tour = self.tour(repo, [["a.txt#1"], ["b.txt#1"]], findings=[finding])
        tour["stops"][0]["finding_ids"] = ["F1"]
        tour["stops"][1]["story"] = "The second place of F1."
        self.assertEqual(self.check(values, tour)[0], 0)
        tour["stops"][1]["finding_ids"] = ["F1"]
        code, out, err = self.check(values, tour)
        self.assertEqual(code, 1)
        self.assertIn("F1 is attached to 2 stops; it needs exactly one", out + err)

    def test_a_report_of_an_older_state(self):
        # Wrong version: the text says that `check` finds an old line, so an agent copies the line and trusts exit 0.
        self.assertIn("If a report read an older state, `check` cannot tell: write `line` where step 3 shows the place now, else leave it out, and name the report to the user.", step(6))
        repo = fixture.make(self)
        repo.write("a.txt", "".join("%d\n" % n for n in range(30)))
        repo.commit()
        repo.write("a.txt", "".join("%d\n" % n for n in range(30)).replace("20\n", "wrong\n"))
        finding = {"id": "F1", "level": "nit", "state": "open", "text": "Says wrong.", "path": "a.txt", "line": 21}
        values, tour = self.tour(repo, [["a.txt#1"]], findings=[finding])
        tour["stops"][0]["finding_ids"] = ["F1"]
        self.assertEqual(self.check(values, tour), (0, "walkthrough: ok, 1 stops, 1 hunks covered\n", ""))
        repo.write("a.txt", "new\n" + Path(repo.top, "a.txt").read_text(encoding="utf-8"))  # the place is line 22 now, in the second hunk
        values, tour = self.tour(repo, [["a.txt#1", "a.txt#2"]], findings=[finding])
        tour["stops"][0]["finding_ids"] = ["F1"]
        for line in (21, 22):  # the old line is still inside the hunk: the check says nothing about it
            finding["line"] = line
            self.assertEqual(self.check(values, tour), (0, "walkthrough: ok, 1 stops, 2 hunks covered\n", ""))
        del finding["line"]
        self.assertEqual(self.check(values, tour)[0], 0)
        finding["line"] = 12  # an old line outside every hunk is the case that it does see
        code, out, err = self.check(values, tour)
        self.assertEqual((code, "line 12 is not on the new side of a hunk" in out + err), (1, True))

    def test_the_report_is_a_text_that_the_tool_never_opens(self):
        self.assertIn("`report` is a relative path from the top folder of the repository; the reader sees it as text, the tool never opens it.", step(6))
        repo = fixture.make(self)
        repo.write("a.txt", "1\n")
        repo.commit()
        repo.write("a.txt", "2\n")
        finding = {"id": "F1", "level": "nit", "state": "open", "text": "Wrong.", "report": "no/such/review.md"}
        values, tour = self.tour(repo, [["a.txt#1"]], findings=[finding])
        tour["stops"][0]["finding_ids"] = ["F1"]
        self.assertEqual(self.check(values, tour)[0], 0)
        self.assertIn("no/such/review.md", self.page(repo, values))
        finding["report"] = "/no/such/review.md"
        self.assertEqual(self.check(values, tour)[0], 1)

    def test_what_is_masked_without_a_list_and_what_masked_paths_hides(self):
        repo = fixture.make(self)
        repo.write("a.txt", "1\n")
        repo.commit()
        repo.write(".env", "PLAIN=hidden-name\n")
        repo.write("conf.txt", "pass" + "word = hidden-value\n")
        repo.write("odd.txt", "the word is open-sesame\nother line\n")
        values, tour = self.tour(repo, [[".env#1", "conf.txt#1", "odd.txt#1"]])
        printed = [self.read(values, hid)[1].splitlines()[-1] for hid in (".env#1", "conf.txt#1")]
        self.assertEqual(printed, ["masked: +1 -0 lines (secret file name)", "1 lines hold masked values"])
        for line, form in zip(printed, ("masked: +1 -0 lines (secret file name)", "<n> lines hold masked values")):
            self.assertIn("`%s`" % form, step(3))
            self.assertEqual(form.replace("<n>", "1"), line)
        self.assertEqual(self.check(values, tour)[0], 0)  # nothing has to be listed
        page = self.page(repo, values)
        self.assertNotRegex(page, "hidden-name|hidden-value")
        self.assertIn("open-sesame", page)
        tour["masked_paths"] = ["odd.txt"]
        self.assertEqual(self.check(values, tour)[0], 0)
        self.assertNotRegex(self.page(repo, values), "open-sesame|other line")
        tour["masked_paths"] = ["gone.txt"]
        code, out, err = self.check(values, tour)
        self.assertEqual(code, 1)
        self.assertIn("E-MASK", out + err)
        for phrase in ("It hides every line of a file", "a real secret that the tool does not hide by itself", "Made-up test values are no reason"):
            self.assertIn(phrase, step(8))
        self.assertNotIn("`masked_paths`", step(3))

    def test_the_recipe_passes_for_each_of_the_five_selections(self):
        repo = fixture.make(self)
        repo.write("a.txt", "1\n")
        repo.commit()
        repo.git("branch", "old")
        repo.write("a.txt", "2\n")
        repo.commit()
        repo.write("a.txt", "3\n")
        repo.git("add", "a.txt")
        repo.write("it's new.txt", "n\n")
        repo.write("tab\tname", "n\n")
        repo.write("-x", "n\n")
        rows = re.findall(r"(?m)^   \| [^|]+ \| `(--[^`]+)` \|$", SKILL)
        self.assertEqual([r.split()[0] for r in rows], ["--base", "--since", "--commit", "--worktree", "--staged"])
        blanks = os.path.join(os.path.dirname(repo.top), "two  blanks")
        for row, top in [(row, repo.top) for row in rows] + [("--worktree", blanks)]:
            with self.subTest(row=row, top=top):
                if top != repo.top:
                    os.rename(repo.top, top)
                    repo.top = top
                values = self.values(repo, row)
                tour = json.loads(self.run_line(self.line(TOOL + "format"), values))["example"]
                facts, ids = self.listing(values)
                self.assertEqual(len(ids), 4 if row == "--worktree" else 1)
                for hid in ids:
                    code, out, err = self.read(values, hid)
                    self.assertEqual((code, err), (0, ""))
                    rows = out.splitlines()
                    self.assertEqual((rows[0], sum(row.startswith("@@ ") for row in rows)), (hid, 1))
                path = decoded(facts.pop("tour"))
                self.assertEqual(os.path.dirname(path), os.path.join(top, ".git", "kumite"))
                tour.update(facts)
                tour["stops"][0]["hunks"] = [decoded(hid) for hid in ids]
                self.run_line(self.line("mkdir -p"), {"<folder of the tour path>": os.path.dirname(path)})
                Path(path).write_text(json.dumps(tour), encoding="utf-8")
                values.update({"<tour path>": path, "<out.md>": os.path.join(repo.dir, "o.md"), "<out.html>": os.path.join(repo.dir, "o.html")})
                self.assertIn("walkthrough: ok", self.run_line(self.line(TOOL + "check"), values))
                self.run_line(self.line(TOOL + "render"), values)
                self.assertRegex(Path(values["<out.md>"]).read_text(encoding="utf-8"), r"(?m)^## Approval\n+\*\*Complete: every piece of the change is explained\*\*$")
                self.assertIn("Stop 1 of 1", self.run_line(self.line(TOOL + "view"), values))


if __name__ == "__main__":
    unittest.main()
