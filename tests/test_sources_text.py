"""Text tests for the source, absence and fresh-report rules in the implementer and reviewer agents, quick-lane.md and handover.md.

The texts are read by an agent and followed by hand, so these tests pin the phrases that carry each rule, in the step or
section where it belongs. Each test names the wrong version that it catches. They do not show how an agent behaves.
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

IMPLEMENTER = (ROOT / "kit" / "agents" / "implementer.md").read_text(encoding="utf-8")
REVIEWER = (ROOT / "kit" / "agents" / "reviewer.md").read_text(encoding="utf-8")
QUICK_LANE = (ROOT / "kit" / "skills" / "quick-lane.md").read_text(encoding="utf-8")
HANDOVER = (ROOT / "kit" / "skills" / "handover.md").read_text(encoding="utf-8")
CONDUCT = (ROOT / "kit" / "skills" / "conduct.md").read_text(encoding="utf-8")

SOURCE_RULE = ("In a text for people (a doc, a description, a comment, a commit message), each claim you add about what a system does, "
               "a number, a date or what was run has its source in your report: the command and its output line, the file and line "
               "at the sha, or the document and its version. A claim with no source is written in the text as not verified, or left out. "
               "For absence or non-use write `not found in <repos, branches, accounts, tools searched>`; that something was made "
               "elsewhere needs its own evidence.")
FRESH_REPORT = ("Name `Head: <full sha>` and `Commits: <this run's shas, or none>`. A fix run writes a new report from `git log` "
                "as it is now, with an answer to each finding number; copy nothing from an older report.")
REVIEWER_START = ("- You take no action and owe no intent line. You write no file: your final message is the report, "
                  "and the lead saves it word for word, but for a word that the owner forbids.")
UNSOURCED_CLAIM = ("- A claim in a text for people (a doc, a description, a comment, a commit message) stated as fact with no source, "
                   "or whose source does not say it, is `important`; so is one that something is absent, unused or made elsewhere "
                   "when no searched place is named, or when the search does not show it. One marked as not verified is allowed, "
                   "and is no evidence for anything.")
LANE_TEXT_CLAIMS = ("For a text for people the lead adds the author's list of claims and sources and the commit message; "
                    "the lead's own texts follow the same rule (`implementer.md`, \"Rules\").")
LANE_ZONE = "A time in a brief has its zone. Name each other repo, account or tool that may own what the work touches."
FIX_TESTS = ("- Each fixed blocker or important finding in code leaves a test, named in its numbered record. Every later fix brief "
             "and review brief lists these tests, and each later fix runs all of them. Removing or weakening existing test "
             "coverage, or the check itself, is `important` unless the brief orders it. Where no test can show it, say why; the reviewer decides.")
COMPACTION = ("After a compaction, read the charter and `next.md` where they exist, the last log entries, and older ones the next "
              "action needs; write a fact you will need later (an id, an address, a decision) in the log when you learn it.")
MERGE_SENTENCES = ("Merging into the lead's own branch needs no approval, except with an accepted residual (`quick-lane.md`, \"Rounds\").",
                   "Merging into any other branch needs the task to ask for that merge in words; naming a branch is not asking.",
                   "The default branch is never merged into unless the task asks for exactly that.")


def section(text, heading):
    """The lines under a heading line such as "## Rules" or "### Each new generation", up to the next heading of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    out, inside = [], False
    for line in text.splitlines():
        if line.startswith("#"):
            depth = len(line) - len(line.lstrip("#"))
            if inside and depth <= level:
                break
            if line.strip() == heading:
                inside = True
                continue
        if inside:
            out.append(line)
    return "\n".join(out)


def line_starting(text, start):
    found = [ln for ln in text.splitlines() if ln.startswith(start)]
    if len(found) != 1:
        raise AssertionError("%d lines start with %r" % (len(found), start))
    return found[0]


class ImplementerTests(unittest.TestCase):
    def test_the_source_rule_is_one_bullet_in_rules(self):
        # Wrong versions: the rule is in another section (Report or Intent lines), or it is split off the list as a loose paragraph.
        self.assertIn("- " + SOURCE_RULE, section(IMPLEMENTER, "## Rules").splitlines())
        self.assertNotIn(SOURCE_RULE, section(IMPLEMENTER, "## Report"))
        self.assertNotIn(SOURCE_RULE, section(IMPLEMENTER, "## Intent lines"))

    def test_absence_needs_the_places_searched_and_made_elsewhere_needs_evidence(self):
        # Wrong version: a rule on sources that leaves absence to a bare "none found" or lets "made elsewhere" stand with no evidence.
        rules = section(IMPLEMENTER, "## Rules")
        self.assertIn("`not found in <repos, branches, accounts, tools searched>`", rules)
        self.assertIn("that something was made elsewhere needs its own evidence", rules)
        self.assertIn("A claim with no source is written in the text as not verified, or left out.", rules)

    def test_the_head_and_commits_line_is_joined_to_report_item_one(self):
        # Wrong version: the sentence stands in Rules (not in the report's list), or as a new line, or an older report may be copied.
        item = line_starting(section(IMPLEMENTER, "## Report"), "1. ")
        self.assertEqual(item, "1. What you changed, file by file. " + FRESH_REPORT)
        self.assertNotIn("Commits:", section(IMPLEMENTER, "## Rules"))


class ReviewerTests(unittest.TestCase):
    def test_the_report_is_the_final_message_and_the_lead_saves_it(self):
        # Wrong version: the old bullet, "write no file", which a reviewer may read as "write no report".
        bullet = line_starting(section(REVIEWER, "## Rules"), "- You take no action")
        self.assertTrue(bullet.startswith(REVIEWER_START), bullet)
        self.assertNotIn("owe no intent line and write no file", REVIEWER)
        # The rest of the bullet stays.
        self.assertIn("You run no command that is not a read, a test run included.", bullet)
        self.assertIn("Name as `could not check`", bullet)

    def test_a_claim_with_no_source_or_no_search_is_important(self):
        # Wrong versions: the bullet stands in another section; the label is `nit`; a marked claim counts as evidence.
        rules = section(REVIEWER, "## Rules").splitlines()
        self.assertIn(UNSOURCED_CLAIM, rules)
        for part in ("`important`", "whose source does not say it", "when no searched place is named, or when the search does not show it",
                     "is no evidence for anything"):
            self.assertIn(part, UNSOURCED_CLAIM)
        self.assertNotIn(UNSOURCED_CLAIM[2:], section(REVIEWER, "## Four questions"))
        self.assertNotIn(UNSOURCED_CLAIM[2:], section(REVIEWER, "## Answer format"))


class QuickLaneTests(unittest.TestCase):
    def setUp(self):
        self.steps = section(QUICK_LANE, "## Steps")

    def step(self, number):
        return line_starting(self.steps, "%d. " % number)

    def test_step_one_gives_the_time_zone_and_the_other_owners(self):
        # Wrong version: the sentence stands in step 5 or 2, or only the zone is there.
        self.assertTrue(self.step(1).endswith(" " + LANE_ZONE), self.step(1))
        self.assertNotIn(LANE_ZONE, self.step(2))
        self.assertNotIn("A time in a brief has its zone", QUICK_LANE.replace(LANE_ZONE, ""))

    def test_step_five_adds_the_claims_list_and_the_commit_message(self):
        # Wrong version: the sentence stands in step 4 or 6, so the review brief of a text unit lacks the list.
        self.assertTrue(self.step(5).endswith(" " + LANE_TEXT_CLAIMS), self.step(5))
        self.assertNotIn("author's list of claims", self.step(4))
        self.assertNotIn("author's list of claims", self.step(6))

    def test_fix_rounds_keep_a_test_for_each_fixed_finding(self):
        # Wrong versions: the bullet stands in "Rounds" or "Review labels"; a test is kept for blockers only; removing one is a nit.
        self.assertIn(FIX_TESTS, section(QUICK_LANE, "## Fix rounds").splitlines())
        self.assertNotIn("leaves a test", section(QUICK_LANE, "## Rounds"))
        self.assertNotIn("leaves a test", section(QUICK_LANE, "## Review labels"))
        self.assertIn("Removing or weakening existing test coverage, or the check itself, is `important` unless the brief orders it.", FIX_TESTS)
        self.assertNotIn("unless the reviewer agrees", QUICK_LANE)

    def test_the_merge_step_points_to_conduct_and_no_longer_repeats_its_rule(self):
        # Wrong versions: one of the three sentences is still in step 8 (two places to keep equal), or the pointer is gone.
        merge = self.step(8)
        self.assertTrue(merge.startswith("8. **Merge.** The target is set by the merge rule in `conduct.md`. Merge with `git merge --ff-only"), merge)
        for sentence in MERGE_SENTENCES:
            self.assertNotIn(sentence.split(" (")[0], merge)
        self.assertNotIn("needs no approval", merge)
        self.assertNotIn("naming a branch is not asking", merge)
        self.assertNotIn("never merged into unless", merge)

    def test_conduct_still_holds_the_three_merge_sentences_word_for_word(self):
        # Wrong version: a rule cut from step 8 that conduct.md does not hold, so it is lost.
        rule = line_starting(CONDUCT, "- Merge rule")
        for sentence in MERGE_SENTENCES:
            self.assertIn(sentence, rule)
        self.assertEqual(rule.count("Merging into any other branch"), 1)
        # The exception is still stated where the lead merges under kumite.
        self.assertIn("except with an accepted residual", (ROOT / "kit" / "skills" / "kumite.md").read_text(encoding="utf-8"))


class HandoverTests(unittest.TestCase):
    def test_after_a_compaction_the_resume_reads_and_logs_facts(self):
        # Wrong versions: the sentence is in "Hand-back" or "Several features at once"; the log write is left out.
        before = HANDOVER.split("### Each new generation")[0]
        self.assertIn(COMPACTION, before)
        self.assertIn("## Focus folder", before)
        self.assertGreater(before.index(COMPACTION), before.index("## Focus folder"))
        self.assertNotIn("After a compaction", HANDOVER.split("### Hand-back")[1])
        self.assertIn("write a fact you will need later (an id, an address, a decision) in the log when you learn it", COMPACTION)
        self.assertIn("the charter and `next.md` where they exist", COMPACTION)


if __name__ == "__main__":
    unittest.main()
