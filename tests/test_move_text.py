"""Text tests for a pause, going on and a newer kumite in a running chat: kit/skills/move.md, docs/move.md and the texts that point there.

The texts are followed by hand, so these tests pin the sentences that carry each rule. They do not show that a pause or a going on works.
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import re
import subprocess
import tempfile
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
        self.assertIn("The log of a quick lane, `.kumite/lane/<branch>/log.md` in the project checkout, is read in the same way.", logs)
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

    def test_a_pause_with_nothing_open_no_next_lead_the_two_searches_and_an_orphaned_unit(self):
        page, skill, oversee = flat(PAGE), read(SKILL), read("kit/skills/oversee.md")
        # Wrong version: a start file with no place of its own, which then lands in the person's checkout.
        self.assertIn("(no lead worktree, no portfolio), there is nothing to pause. The session says so in one line and writes no file, "
                      "in your own checkout or elsewhere.", page)
        self.assertIn("No lead worktree and no portfolio: write no file; say that there is nothing to pause: close the chat, or say what to keep.", skill)
        # Wrong version: "Start or replace a lead" followed whole, which starts the next lead in the pause.
        self.assertIn("but in a pause no next lead starts. The folder waits with its marker,", page)
        # Wrong version: an exception that lets the main session read the log at any time, or whole.
        self.assertIn("neither prints a log line (`run_ends.py` apart): `wc -l log.md` and `head -n <count> log.md | shasum -a 256`. One exception, only while "
                      "the list of `<kit>/docs/move.md` is read: its two searches print Intents with no Result and registered runs with no exit file.\n", oversee)
        # Wrong version: the restart line alone, which sends an orphaned unit to `planned` before its `ended` ruling.
        self.assertIn('- On a restart the unit (`blocked (orphaned)`: "Units" below first) goes to `planned`', oversee)
        self.assertIn("- Units: before settling or restarting a `planned (dispatching)`, `running`, `review` or `blocked (orphaned)` unit,", oversee)
        # The two searches of the page, run on a small log. Wrong version: a start entry with result `running` closes its Intent.
        one, two = re.findall(r"^```\n((?:awk|grep) .*?)^```$", read(PAGE), re.M | re.S)
        done = "## 1 - 2026-12-29 10:00\n\n- Intent: U1 | run: a\n\n2. 2026-12-29 10:05\n\n- Result: pass - ok | new files: as listed (intent 1)\n"
        started = "- Intent: U2 | run: b\n\n## 3 - 2026-12-29 10:10\n\n- Result: running - start U2 (intent 2)\n- Done: a line of the log\n"
        runs = "- Run: r1 | exit file: runs/r1.exit\n- Run: r2 | exit file: runs/r 2.exit\n"
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "runs").mkdir()
            (Path(tmp) / "runs" / "r1.exit").write_text("0\n", encoding="utf-8")
            (Path(tmp) / "inbox.md").write_text("", encoding="utf-8")
            for log, want in ((done, ("", "")), (done + started + runs, ("2: - Intent: U2 | run: b\n", "- Run: r2 | exit file: runs/r 2.exit\n"))):
                (Path(tmp) / "log.md").write_text(log, encoding="utf-8")
                for command, printed in zip((one, two), want):
                    got = subprocess.run(["sh", "-c", command], cwd=tmp, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
                    self.assertEqual((got.stdout, got.stderr), (printed, ""), command[:4])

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
