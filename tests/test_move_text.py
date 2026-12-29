"""Text tests for a pause, going on and a newer kumite in a running chat: kit/skills/move.md, docs/move.md and the texts that point there.

The texts are followed by hand, so these tests pin the sentences that carry each rule. They do not show that a pause or a going on works.
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL, PAGE = "kit/skills/move.md", "docs/move.md"
ANSWERS = ("`kumite <new> is loaded, in the place of <old>; next: <step>`",
           "`paused, read by hand and by no tool. To go on, in a new chat too: use kumite, go on from <start file>`",
           "`kumite goes on from <date>: <n> features as recorded; next: <step>`, or `<k> differences: ...`")
TYPED = ("- `kumite pause`", "- `use kumite, go on from <start file>`", "- `use kumite` alone, after `/reload-plugins`")
OTHER_WAY = (("kit/skills/quick-lane.md", "no new chain starts, and the user restarts. Or, in Claude Code: `move.md`, step 3."),
             ("kit/skills/oversee.md", "starts the next leads from their folders. Or, in Claude Code: `move.md`, step 3."),
             ("kit/skills/handover.md", "tell the user to restart (stale, in Claude Code: or `move.md`, step 3)."),
             ("harnesses/claude-code/kit-location.md", "tell the user to restart the session or reload (`move.md`);"))
# A result that these texts must not claim. `Not verified` is the heading that each skill has.
CLAIM = re.compile(r"\b(?:safe|safely|clean|complete|completely|verified)\b", re.I)


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def flat(rel):
    return " ".join(read(rel).split())


def claims(text):
    """The words of CLAIM in a text, without the name of the page and the heading `Not verified`."""
    return CLAIM.findall(re.sub(r"## Not verified|not-verified\.md", "", text))


class MoveTextTests(unittest.TestCase):
    def test_the_three_answers_stand_word_for_word_in_the_skill_and_on_the_page(self):
        # Wrong version: an answer that drops "by no tool", or a page with other words than the skill.
        for rel in (SKILL, PAGE):
            for answer in ANSWERS:
                with self.subTest(file=rel, answer=answer[:30]):
                    self.assertIn(answer, read(rel))

    def test_the_typed_lines_are_looked_at_before_does_it_fit(self):
        # Wrong version: the part after "Does it fit", which would step aside: a pause changes no file of the repo.
        text = read("kit/skills/kumite.md")
        part = text.split("## Pause, go on, update\n", 1)[1].split("\n## ", 1)
        self.assertTrue(part[1].startswith("Does it fit\n"))
        self.assertEqual(tuple(ln for ln in part[0].splitlines() if ln.startswith("- ")), TYPED)
        self.assertIn("follow `move.md` instead", part[0])

    def test_the_page_is_read_before_a_pause_and_before_going_on(self):
        self.assertIn("Read `<kit>/docs/move.md` (`<kit>`: `budget.md`) before a pause and before going on", read(SKILL))

    def test_the_page_has_the_whole_list_and_the_form_of_the_start_file(self):
        # Wrong version: one letter of the list gone, or a start file that does not say who read.
        part = read(PAGE).split("\n## The list to read by hand\n")[1].split("\n## ")[0]
        self.assertEqual(re.findall(r"^- ([a-z])\. ", part, re.M), list("abcdefg"))
        for phrase in ("## Open", "## Not read", "Read by hand on <date>, by no tool.", "To go on, type: use kumite, go on from <full path of this file>",
                       "`head -n <count> log.md | shasum -a 256`", "The session never writes over a file"):
            self.assertIn(phrase, flat(PAGE) if phrase.startswith("The session") else read(PAGE))

    def test_the_log_of_a_quick_lane_is_on_the_list_and_the_start_file_has_a_place_with_no_portfolio(self):
        # Wrong version: only the logs of focus folders are read; or a path that means nothing in a chat started elsewhere.
        logs = flat(PAGE).split(" - b. ")[1].split(" - c. ")[0]
        self.assertIn("A session that is its own lead reads its own log, that of a quick lane too (`.kumite/lane/<branch>/log.md` in the project checkout)", logs)
        self.assertIn("With no portfolio, `.kumite/focus/main/` lies in the lead's own worktree (`kumite.md`, \"Focus folder\"). "
                      "The line that you type later holds the full path of the start file.", flat(PAGE))
        self.assertNotIn("go on from .kumite/", read(PAGE))

    def test_the_texts_say_that_no_tool_looks_and_claim_no_result(self):
        for rel in (SKILL, PAGE, "README.md"):
            self.assertIn("No tool looks at an open pause", flat(rel), rel)
        for rel in (SKILL, PAGE):
            self.assertEqual(claims(read(rel)), [], rel)
        # Wrong versions: each of them calls the result by one of the words.
        for wrong in ("The pause is safe.", "paused, clean", "The list is complete.", "The pause is verified."):
            self.assertEqual(len(claims(wrong)), 1, wrong)

    def test_the_tools_that_are_not_in_this_version_are_not_named(self):
        for path in [ROOT / "README.md"] + sorted((ROOT / "kit").rglob("*.md")) + sorted((ROOT / "docs").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            for name in ("move.py", "carry.py", "use kumite from here"):
                self.assertNotIn(name, text, path.name)

    def test_a_pause_with_nothing_open_a_lane_no_next_lead_who_reads_a_log_and_an_orphaned_unit(self):
        page, skill, oversee = flat(PAGE), read(SKILL), read("kit/skills/oversee.md")
        # Wrong version: a start file with no place of its own, which then lands in the person's checkout.
        self.assertIn("no lead worktree and no portfolio there is nothing to pause. The session says so in one line and writes no file, "
                      "in your own checkout or elsewhere.", page)
        # Wrong version: "Start or replace a lead" followed whole, which starts the next lead in the pause.
        self.assertIn("but in a pause no next lead starts. The folder waits with its marker,", page)
        # Wrong version: a lane that is told "nothing to pause", as if nothing were open.
        self.assertIn("A quick lane that was started by its own name (its log in `.kumite/lane/<branch>/`, no lead worktree, no portfolio) is not paused. "
                      "The session says so in one line, names the log and writes no file. With no such lane, no lead worktree and no portfolio", page)
        # Wrong versions: "write a file" in the skill; "With none", which can be read as "with no lead worktree" alone.
        self.assertIn("1. **Pause.** No lead worktree and no portfolio: write no file. A quick lane started by its own name (log: `.kumite/lane/`) is not paused: "
                      "say so, name the log. With no such lane, say there is nothing to pause: close the chat, or say what to keep. In other cases start nothing new.", skill)
        self.assertIn("a quick lane started by its own name is not paused: the session names its log.", flat("docs/quick-lane.md"))
        # Wrong version: an exception behind the ban, so that the main session reads lines of a feature's log.
        self.assertIn("- Two commands touch the log, and neither prints a log line (`run_ends.py` apart): `wc -l log.md` and "
                      "`head -n <count> log.md | shasum -a 256`.", oversee.splitlines())
        # Wrong versions: "with a Result after it"; a Result `running` that closes its Intent; no place in `next.md`.
        self.assertIn("- b. An Intent with no Result after it. A Result `running` leaves its Intent open. A lead reads its own `log.md` for it before it hands back, "
                      "and writes what it finds into `next.md` after the next step, one line each (`handover.md`, \"Hand-back\", the old lead's step 2); the main session reads `next.md`. "
                      "A session that is its own lead reads its own log,", page)
        self.assertIn("- e. A registered run with no exit file: read in `log.md` and `inbox.md`, and written down, as in b.", page)
        self.assertIn("A path that stands only in log lines is found and written down as in b.", page)
        self.assertIn("After a lead that ended without a hand-back the open steps in its log are not known. The start file says so under `Not read`, "
                      "and the next lead reads that log first.", page)
        # Wrong version: the restart line alone, which sends an orphaned unit to `planned` before its `ended` ruling.
        self.assertIn('- On a restart the unit (`blocked (orphaned)`: "Units" below first) goes to `planned`', oversee)
        self.assertIn("- Units: before settling or restarting a `planned (dispatching)`, `running`, `review` or `blocked (orphaned)` unit,", oversee)

    def test_each_text_that_says_restart_for_a_new_kit_names_the_other_way(self):
        for rel, phrase in OTHER_WAY:
            self.assertIn(phrase, read(rel), rel)
        # Wrong version: the reload offered on Copilot, which has none.
        self.assertNotIn("reload", read("harnesses/copilot/kit-location.md"))

    def test_the_reload_has_its_two_conditions(self):
        self.assertIn("3. **A newer kumite.** `/reload-plugins`, then `use kumite`, only while no agent runs and no chain is open on the old version;", read(SKILL))
        for rel in (PAGE, "docs/oversee.md", "docs/quick-lane.md", "docs/reference.md", "README.md"):
            self.assertRegex(flat(rel), r"no agent runs and no chain is open on the old version", rel)
        self.assertIn("Copilot and Codex have no reload: there you restart.", flat(PAGE))

    def test_changes_in_the_persons_checkout_are_not_taken_over(self):
        self.assertIn("Changes in your own checkout that are not committed are not taken over: kumite does not touch them.", flat(PAGE))


if __name__ == "__main__":
    unittest.main()
