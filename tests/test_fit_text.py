"""Text tests for the "Does it fit" part of kit/skills/kumite.md, the two descriptions of the kumite skill and the README.

The part is read by an agent and followed by hand, so these tests pin the sentences that carry each rule.
They do not show an agent stepping aside; only a live trial does.
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = (ROOT / "kit" / "skills" / "kumite.md").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
REFERENCE = (ROOT / "docs" / "reference.md").read_text(encoding="utf-8")
STEP_ASIDE_LINES = ('`kumite steps aside: <reason>; no kumite review; say "kumite full" to run it anyway`',
                    '`kumite steps aside: small job in your own checkout, review by <who>; say "kumite full" to run it anyway`')
DESCRIPTION_SENTENCE = "It steps aside when the work does not fit."
HARNESSES = ("claude-code", "copilot")
COMPOSED = ("harnesses/claude-code/composed/skills/kumite/SKILL.md", "harnesses/copilot/composed/.github/skills/kumite/SKILL.md")


def section(text, heading):
    """The lines under a "## " heading, up to the next "## " heading."""
    out, inside = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line.strip() == "## " + heading
            continue
        if inside:
            out.append(line)
    return "\n".join(out)


def numbered(text):
    """The numbered lines of a part, whole."""
    return [line for line in text.splitlines() if re.match(r"\d+\. ", line)]


def description(harness):
    path = ROOT / "harnesses" / harness / "frontmatter.json"
    return json.loads(path.read_text(encoding="utf-8"))["skills"]["kumite"]["description"]


def do_not_use_sentence(text):
    """The paragraph of "When to use it, and when not" that starts "Do not use it for"."""
    paragraphs = section(text, "When to use it, and when not").split("\n\n")
    found = [p for p in paragraphs if p.startswith("Do not use it for")]
    return found[0] if found else ""


class DoesItFitTests(unittest.TestCase):
    PART = section(SKILL, "Does it fit")

    def test_the_part_stands_before_steps_and_has_no_number(self):
        # Wrong version: the part after "## Steps" (the lead has made a worktree by then), numbered like a step, or missing.
        headings = re.findall(r"^## (.+)$", SKILL, re.M)
        self.assertIn("Does it fit", headings)
        self.assertLess(headings.index("Does it fit"), headings.index("Steps"))
        self.assertEqual(headings[headings.index("Does it fit") + 1], "Steps")
        self.assertNotIn("Not for", headings)           # both of its lines are in the part

    def test_the_first_line_says_who_it_is_for(self):
        # Wrong version: the old first line, which says how a request starts and who picks the route, not what work it is for.
        self.assertEqual(SKILL.splitlines()[2],
                         "For work where an agent changes files in a git repo and someone reviews or merges the result.")
        self.assertNotIn("The entry point:", SKILL)

    def test_the_part_has_three_numbered_lines_in_this_order(self):
        # Wrong version: "Anything else" before the small-job line (it would then decide for every task), or a fourth line.
        lines = numbered(self.PART)
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith("1. No repo file changes ("), lines[0])
        self.assertTrue(lines[1].startswith("2. A small job: one change in one repo, "), lines[1])
        self.assertTrue(lines[2].startswith("3. Anything else: go on, "), lines[2])
        self.assertTrue(self.PART.rstrip().endswith(lines[2]))
        self.assertIn("First match wins:", self.PART)

    def test_line_1_names_the_cases_and_the_own_checkout(self):
        # Wrong version: a line 1 without the live system or the user's own checkout, or one that does not say that nobody reviews.
        self.assertEqual(numbered(self.PART)[0], "1. No repo file changes (lookup, live-system action), or the user wants their own checkout: %s." % STEP_ASIDE_LINES[0])

    def test_line_2_says_what_a_small_job_is_what_is_none_and_who_reviews_it(self):
        # Wrong version: a small job with no exception for risk or doubt, a line written before the reviewer is known, or the old condition on CI.
        self.assertEqual(numbered(self.PART)[1],
                         '2. A small job: one change in one repo, a few dozen lines, one known check. Never if risky ("The route"), for production, CI or deploy, '
                         "in files with uncommitted work, for an open focus folder, under stricter repo rules, or in doubt. Follow `<kit>/docs/small-jobs.md`; "
                         "first find `<who>`: another allowed family, else your own, else nobody. %s. "
                         "Review against the user's own words; if it grows, offer the lane." % STEP_ASIDE_LINES[1])

    def test_line_3_goes_on_keeps_to_the_part_that_changes_files_and_gives_small_work_one_lane(self):
        # Wrong version: a mixed task that goes whole under kumite, or two small changes that get a focus folder.
        self.assertEqual(numbered(self.PART)[2], "3. Anything else: go on, for file changes only. Up to two small changes: one quick lane, no new focus folder.")

    def test_the_text_around_the_three_lines_is_whole(self):
        # Wrong version: a condition or an exception added before, between or after the numbered lines, where no test of a line sees it.
        around = ("For each new task, before making or logging anything, decide from the task, the repo's rules and workflows, `git status` and focus folders. "
                  '"kumite full" goes to 3. Step aside: one line, then plain work under the repo\'s rules; make no worktree or kit file; no new permission. '
                  "First match wins:")
        self.assertEqual([line for line in self.PART.splitlines() if line.strip()], [around] + numbered(self.PART))

    def test_the_step_aside_line_is_one_line_with_the_way_to_run_it_anyway(self):
        # Wrong version: a step aside that makes a worktree or a log, or takes a permission; or a third line in other words.
        flat = " ".join(self.PART.split())
        self.assertIn("Step aside: one line, then plain work under the repo's rules; make no worktree or kit file; no new permission.", flat)
        self.assertEqual(re.findall(r"`kumite steps aside: [^`]*`", flat), list(STEP_ASIDE_LINES))

    def test_the_check_comes_before_anything_is_made_and_again_for_each_task(self):
        # Wrong version: a check made once per session, or after the worktree and the log exist; or "kumite full" that can step aside.
        flat = " ".join(self.PART.split())
        self.assertTrue(flat.startswith("For each new task, before making or logging anything, decide from the task, the repo's rules and workflows, "
                                        '`git status` and focus folders. "kumite full" goes to 3. '), flat[:200])

    def test_the_route_is_no_question_unless_a_job_grows(self):
        # Wrong version: "Never ask which route to use.", against the offer of line 2.
        self.assertIn("Never ask which route to use, unless a job grows.", section(SKILL, "Questions"))

    def test_nothing_is_said_twice_when_to_use_has_the_start_only(self):
        # Wrong version: the old second bullet and the old "Not for" lines, left beside the new part.
        use = section(SKILL, "When to use")
        self.assertEqual([l for l in use.splitlines() if l.strip()], ['- A request starts with "use kumite" or "kumite" and a task.'])
        self.assertNotIn("A task that needs no change to files, such as a question.", SKILL)
        self.assertNotIn("Work the user asked to do in their own checkout.", SKILL)

    def test_the_composed_copies_hold_the_part(self):
        # Wrong version: a composed copy that was not written again.
        for rel in COMPOSED:
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("## Does it fit", text, rel)
            for line in STEP_ASIDE_LINES:
                self.assertIn(line, text, rel)
            self.assertNotIn("## Not for", text, rel)


class DescriptionTests(unittest.TestCase):
    def test_both_descriptions_say_that_it_steps_aside_when_the_work_does_not_fit(self):
        # Wrong version: the old description in one harness, which tells the model to use kumite for every request that starts so.
        for harness in HARNESSES:
            text = description(harness)
            self.assertTrue(text.endswith(DESCRIPTION_SENTENCE), harness)
            self.assertTrue(text.startswith("Entry point for any request that starts with 'use kumite' or 'kumite'."), harness)
        self.assertEqual(description("claude-code"), description("copilot"))

    def test_the_composed_skills_carry_the_description(self):
        # Wrong version: a composed SKILL.md written before the description changed.
        for rel in COMPOSED:
            self.assertIn(DESCRIPTION_SENTENCE, (ROOT / rel).read_text(encoding="utf-8"), rel)


class ReadmeTests(unittest.TestCase):
    def test_the_first_lines_say_who_it_is_for(self):
        # Wrong version: the old opening, which does not say what work kumite is for.
        opening = " ".join(README.split("\n## ")[0].split())
        self.assertIn("It is for work where an agent changes files in a git repo and someone reviews or merges the result.", opening)

    def test_do_not_use_it_matches_the_part(self):
        # Wrong version: the old condition on CI and a person's review, or a small job with no word on the checkout and the reviewer.
        text = do_not_use_sentence(README)
        for phrase in ("work that changes no file in a git repo, or for work you want in your own checkout: kumite steps aside with one line and gives no review.",
                       "the work then happens in your own checkout, and one fresh reviewer checks it against your request.",
                       "It is of another model family only if you allowed that; if none can run, the line says so ([small jobs](docs/small-jobs.md)).",
                       '"kumite full" runs it anyway.'):
            self.assertIn(phrase, text)
        for gone in ("a one-line change", "hooks and CI already enforce a lane", "design work", "CI", "a person's review"):
            self.assertNotIn(gone, text)

    def test_do_not_use_it_keeps_the_risk_condition_and_says_a_risky_change_stays_under_kumite(self):
        # Wrong version: "a small job" with no risk condition, so that a risky change also looks like it needs no lane.
        text = " ".join(do_not_use_sentence(README).split())
        self.assertIn("It also steps aside for a small job that is not risky:", text)
        self.assertIn("A risky change to files (hard to undo, one that touches security or data, or one that a single reviewer could easily miss) still comes under kumite", text)
        self.assertNotRegex(text, r"a small (change|job)(?! that is not risky)")

    def test_a_risky_change_stays_under_kumite_except_in_the_users_own_checkout(self):
        # Wrong version: the sentence on a risky change with no word on the own checkout, which reads as if kumite also
        # runs on risky work that the user wants in their own checkout, against line 1 of "Does it fit".
        text = " ".join(do_not_use_sentence(README).split())
        self.assertNotIn("in such a repo", text)
        self.assertTrue(text.endswith("A risky change to files (hard to undo, one that touches security or data, or one that a single reviewer could easily miss) "
                                      "still comes under kumite, unless you want it in your own checkout."))
        # The own checkout is named first (line 1), then the small job (line 2), then the risky one.
        self.assertLess(text.index("your own checkout"), text.index("a small job that is not risky"))
        self.assertLess(text.index("a small job that is not risky"), text.index("A risky change"))

    def test_the_call_promises_a_worktree_and_a_review_only_when_the_work_fits(self):
        # Wrong version: the old text under `use kumite: <task>`, which says the lead works in a new worktree and has every
        # change reviewed, for every request, with no word on a step aside.
        for page in (README, REFERENCE):
            start = section(page, "What a lead can do")
            text = " ".join(start.split("| Skill |")[0].split())
            self.assertIn("When the work fits, the lead picks the route, works in a new worktree on its own branch, has every change reviewed,", text)
            self.assertIn("When it does not fit, one line says that kumite steps aside; any change then happens in your own checkout.", text)
            self.assertNotIn(" The lead picks the route, works in a new worktree", text)


class RouteTableTests(unittest.TestCase):
    def test_the_several_parts_row_is_for_more_than_small_work(self):
        # Wrong version: the row "Several parts" with no limit, which sends one or two small changes to a focus folder,
        # against "Does it fit", line 3 ("no new focus folder").
        rows = [l for l in section(SKILL, "The route").splitlines() if l.startswith("| Several parts")]
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0].startswith('| Several parts, more than small work ("Does it fit", 3) | '), rows[0])
        for rel in COMPOSED:
            self.assertIn(rows[0], (ROOT / rel).read_text(encoding="utf-8"), rel)


if __name__ == "__main__":
    unittest.main()
