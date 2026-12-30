"""Text tests for the clauses that `oversee` adds to the shared skills.

Each clause is one line-local edit in an existing skill. The rules themselves live in kit/skills/oversee.md
and are tested in test_oversee_text.py.
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOT_VERIFIED_URL = "https://github.com/alecuvalentin22/kumite/blob/main/docs/not-verified.md"      # the pointer at the end of each skill


def skill(name):
    return (ROOT / "kit" / "skills" / (name + ".md")).read_text(encoding="utf-8")


def step(text, prefix):
    """The one line that starts with the prefix."""
    lines = [l for l in text.splitlines() if l.startswith(prefix)]
    assert len(lines) == 1, prefix
    return lines[0]


def page_part(name, start):
    """The part of a page in docs/ whose heading starts with START."""
    return (ROOT / "docs" / name).read_text(encoding="utf-8").split("\n## " + start, 1)[1].split("\n## ", 1)[0]


REUSE = "Its worktree and branch are reused as they are: no `git worktree add` runs once the old agent has ended"
TO_REUSE = "after a `restart` ruling: `<kit>/docs/oversee.md`, \"Restart a unit\"."


class SharedClauseTests(unittest.TestCase):
    def test_conduct_launch_steps_2_and_3_name_restart(self):
        conduct = skill("conduct")
        launch = conduct.split("## Launch")[1].split("## While units run")[0]
        two, three = step(launch, "2. "), step(launch, "3. ")
        self.assertIn("after a `restart` ruling", two)
        self.assertIn("old worktree and branch", two)
        self.assertIn(TO_REUSE, three)
        self.assertIn(REUSE, page_part("oversee.md", "Restart a unit\n"))

    def test_conduct_before_each_launch_step_5_applies_open_rulings(self):
        before = skill("conduct").split("## Before each launch")[1].split("## Launch")[0]
        five = step(before, "5. ")
        self.assertIn("`Agora:` line", five)
        self.assertIn("open rulings", five)
        self.assertIn("a list of 200 means start nothing", five)
        self.assertIn("as `oversee.md` says", five)      # and there stands the one exception
        self.assertIn("as if the charter had no `Agora:` line (`conduct.md` too) until it accepts one", skill("oversee"))

    def test_conduct_cap_counts_orphaned_rows(self):
        launch = skill("conduct").split("## Launch")[1]
        self.assertIn("`blocked (orphaned)` rows count toward the cap", step(launch, "4. "))

    def test_conduct_names_gates_md_around_every_action(self):
        after = skill("conduct").split("## Around every action")[1].split("## Questions")[0]
        self.assertIn("`gates.md`", after)
        self.assertIn("command, result and sha", after)

    def test_conduct_question_clause_names_decided_thread(self):
        questions = skill("conduct").split("## Questions for the owner")[1].split("\n## ")[0]
        third = [l for l in questions.splitlines() if l.startswith("- Keep the other units moving")]
        self.assertEqual(len(third), 1)
        self.assertIn("post each as one Agora decision instead (`oversee.md`, \"Questions\").", third[0])
        # The rule that only a decided thread is an answer stands in oversee.md, "Questions"; conduct.md points there.
        self.assertNotIn("decided", third[0])
        self.assertIn("Only a thread in state `decided` is an answer.", skill("oversee").split("\n## Questions\n")[1].split("\n## ")[0])

    def test_remote_endpoint_clause_is_in_kumite_step_7_and_conduct(self):
        clause = "A call to an endpoint with the owner's recorded approval (`oversee.md`"
        self.assertIn(clause, step(skill("kumite"), "7. **Stop**"))
        conduct = skill("conduct")
        self.assertIn(clause, step(conduct.split("## Questions for the owner")[1], "- Decide routine choices"))

    def test_handover_charter_mark_is_the_owners_own_edit(self):
        line = step(skill("handover"), "- `charter.md`:")
        self.assertIn("Only the main session changes it, except the owner's mark `approved <date> <endpoint>`", line)

    def test_handover_several_features_reads_the_oversee_set(self):
        several = skill("handover").split("### Several features at once")[1].split("## Not verified")[0]
        last = [l for l in several.splitlines() if l.startswith("- ")][-1]
        # The read set and the rule that the main session reads no log line stand in oversee.md; the bullet points there.
        self.assertIn("as `oversee.md`, \"What the main session reads\", says", last)
        self.assertNotIn("from its last log entry", last)
        oversee = skill("oversee")
        self.assertIn("without reading their work", oversee)
        self.assertIn("Two commands touch the log, and neither prints a log line", oversee)

    def test_split_states_line_counts_blocked_reason(self):
        states = step(skill("split"), "States:")
        self.assertIn("`blocked (orphaned)` or `blocked (stopped)`", states)
        self.assertIn("counts toward the cap (`oversee.md`)", states)

    def test_split_and_quick_lane_name_reuse(self):
        # The reuse rule stands in docs/oversee.md; the rule for a resumed branch (docs/rare-cases.md, part 1) and the quick lane name the exception.
        split = step(skill("split"), "4. **Order them.**")
        lane = step(skill("quick-lane"), "2. **Worktree and baseline.**")
        pointer = "`restart` ruling (`oversee.md`, \"Rulings and stops\")"
        self.assertIn("For a resumed branch: `<kit>/docs/rare-cases.md`, part 1.", split)
        self.assertIn("except after a " + pointer, page_part("rare-cases.md", "Part 1: "))
        self.assertIn("after a `restart` ruling: `oversee.md`, \"Rulings and stops\"", lane)
        # oversee.md points to its page for the restart, where the rule stands whole.
        self.assertIn("first read `<kit>/docs/oversee.md`, \"Restart a unit\".", skill("oversee"))
        self.assertIn(REUSE, page_part("oversee.md", "Restart a unit\n"))
        self.assertIn(TO_REUSE, skill("conduct"))

    def test_arbiter_step_5_points_to_questions(self):
        five = step(skill("arbiter"), "5. **Route the rest.**")
        self.assertIn("Ask every (c) as `conduct.md` \"Questions for the owner\" says.", five)
        self.assertNotIn("Batch every (c)", five)

    def test_shared_skills_stay_within_the_line_cap(self):
        for name in ("conduct", "handover", "kumite", "split", "quick-lane", "arbiter"):
            self.assertLessEqual(len(skill(name).splitlines()), 90, name)

    def test_no_shared_skill_links_to_agora(self):
        for name in ("conduct", "handover", "kumite", "split", "quick-lane", "arbiter"):
            text = skill(name).replace(NOT_VERIFIED_URL, "")      # the one pointer to docs/not-verified.md is no Agora link
            self.assertNotIn("http", text, name)
            self.assertNotIn("0.13", text, name)


if __name__ == "__main__":
    unittest.main()
