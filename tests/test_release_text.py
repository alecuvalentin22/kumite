"""The release text says what the tools and the kit do, and what ran live.

Each test pins one claim of the README, the CHANGELOG, the docs or a picture to the rule it summarises.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def flat(rel):
    return " ".join((ROOT / rel).read_text(encoding="utf-8").split())


def unreleased():
    text = flat("CHANGELOG.md")
    return text.split("## [Unreleased]", 1)[1].split("## [0.1.9]", 1)[0]


def readme_section(title):
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    return " ".join(text.split("\n## " + title, 1)[1].split("\n## ", 1)[0].split())


def missing(text, phrases):
    return [p for p in phrases if p not in text]


class LiveRunTests(unittest.TestCase):
    def test_not_verified_names_the_skills_the_live_run_used(self):
        # Wrong version: "No live run is recorded for `integrate`, `correct`, `budget` ... and the revised `quick-lane` steps".
        text = readme_section("Not verified")
        self.assertEqual(missing(text, [
            "used the texts of `oversee`, `handover`, `conduct`, `quick-lane` and `budget`",
            "It did not exercise a spar, the arbiter, `integrate`, `correct`, the researcher route, an accepted residual, "
            "the apply paths or a hand-back with agents running",
            "`run_limited.py` was not used in the live run of 2026-12-23; `run_usage.py` was run on its transcripts afterwards"]), [])
        self.assertNotIn("`budget`, the researcher route and the revised `quick-lane`", text)

    def test_quick_lane_page_separates_what_ran_from_what_did_not(self):
        # Wrong version: the page says flatly that the revised steps have not run in a live session.
        text = flat("docs/quick-lane.md").split("## Not verified", 1)[1]
        self.assertIn("used in one live run, on 2026-12-23", text)
        self.assertIn("did not exercise an accepted residual, the apply paths or a spar", text)
        self.assertNotIn("have not run in a live session", text)

    def test_changelog_known_limits_say_what_run_usage_and_run_limited_did(self):
        limits = flat("CHANGELOG.md").split("### Known limits", 1)[1].split("## [0.1.9]", 1)[0]
        self.assertIn("`tools/run_limited.py` was not used in the live run of 2026-12-23, and `tools/run_usage.py` was run on its transcripts afterwards", limits)


class HandBackTests(unittest.TestCase):
    def test_readme_hand_back_gives_the_command_in_full_and_the_order(self):
        # Wrong version: `lead_handover.py mark` with no argument; the brief after the stop.
        text = flat("README.md")
        self.assertIn("python3 tools/lead_handover.py mark --focus <focus folder> --kit <kit version>", text)
        para = text.split("The hand-back stop (`handover.md`)", 1)[1].split("The tool judges no result", 1)[0]
        self.assertLess(para.index("runs `check`"), para.index("prints `brief`"))
        self.assertLess(para.index("prints `brief`"), para.index("stops the old lead's task"))
        self.assertLess(para.index("stops the old lead's task"), para.index("writes the stop line with `stopline`"))

    def test_stop_now_lists_the_no_marker_case_and_the_files_that_do_not_count(self):
        # Wrong version: "STOP NOW when a state cannot be read or a line or file is newer than the marker".
        readme = flat("README.md")
        svg = flat("docs/images/lead-handover.svg")
        for name, text in (("README", readme), ("lead-handover.svg", svg)):
            with self.subTest(file=name):
                self.assertRegex(text, r"STOP NOW,? (when )?(there is )?no marker")
                self.assertRegex(text, r"(the answer, \.?exit and output files|not the answer, \.exit and output files)")
        self.assertIn("(the answer, `.exit` and output files that the marker names do not count)", readme)

    def test_brief_exit_one_names_its_conditions_not_a_run_without_result(self):
        # Wrong version: a recovery brief "with exit 1, when a run ended with no result".
        svg = flat("docs/images/lead-handover.svg")
        self.assertNotIn("when a run ended with no result", svg)
        self.assertIn("Exit 1 is a recovery brief: check lists more than the missing stop line", re.sub(r"</?(text|tspan)[^>]*>", "", svg))
        self.assertIn("exits 1 with a recovery brief when check lists more than the missing stop line", svg)

    def test_the_picture_numbers_the_brief_before_the_stop_line(self):
        # Wrong version: "3. stopline" and "4. brief".
        svg = (ROOT / "docs/images/lead-handover.svg").read_text(encoding="utf-8")
        self.assertIn("3. brief", svg)
        self.assertIn("4. stopline", svg)
        self.assertLess(svg.index("3. brief"), svg.index("4. stopline"))
        self.assertNotIn("3. stopline", svg)

    def test_hand_back_texts_hold_the_resume_conditions_and_the_second_check(self):
        # Wrong version: "resumes cut-off agents by id and scans the folder".
        readme = flat("README.md")
        back = readme.split('docs/images/hand-back.svg" alt="', 1)[1].split('"', 1)[0]
        self.assertNotIn("scans the folder", back)
        self.assertIn("resumes by id only a no-file agent that the stop cut off before its final answer", back)
        self.assertIn("runs check again, and starts no work before the second YES", back)
        svg = flat("docs/images/hand-back.svg")
        self.assertIn("resumes by id only a no-file agent that the stop cut off", svg)
        self.assertIn("resumes by id only a no-file agent the stop cut off before its final answer, with no ordinary failure", svg)
        self.assertIn("resumes, by id, only a listed `no-file` agent", readme)


class SparPictureTests(unittest.TestCase):
    def test_spar_picture_names_the_accepted_residual_way(self):
        # Wrong version: every open blocker or important finding goes to the arbiter.
        svg = flat("docs/images/spar.svg")
        desc = svg.split('<desc id="d">', 1)[1].split("</desc>", 1)[0]
        self.assertIn("takes the arbiter route at once, unless it asks the owner for an accepted residual", desc)
        self.assertIn("arbiter route, unless the lead asks the owner", svg)
        self.assertIn("for an accepted residual (the finding stays open)", svg)


class SummaryScopeTests(unittest.TestCase):
    def test_blocked_reasons_are_scoped_to_the_review_rounds(self):
        # Wrong version: "A piece is blocked only for ..." with no scope.
        readme = readme_section("Rounds, repeated findings and accepted residuals")
        self.assertIn("In the review rounds a piece is blocked only for", readme)
        self.assertIn("`conduct.md` and `oversee.md` block for their own reasons (a second agent failure, a stall sign, an orphaned or stopped unit)", readme)
        self.assertIn("In the review rounds a piece is `blocked` only for", unreleased())
        self.assertIn("`conduct.md` and `oversee.md` block for their own reasons", unreleased())

    def test_accepted_residual_and_wrong_version_summaries_keep_their_conditions(self):
        readme = readme_section("Rounds, repeated findings and accepted residuals")
        self.assertIn("and only when the check passes and the review or spar is finished", readme)
        self.assertIn("A text-only unit is exempt.", readme)
        self.assertIn("(a text-only unit is exempt)", flat("docs/quick-lane.md"))

    def test_changelog_holds_no_plan_item_number(self):
        # Wrong version: "(#7)", "(8)" and "(10)" after a heading of a bullet.
        text = unreleased()
        self.assertNotIn("(#7)", text)
        self.assertEqual(re.findall(r"\(\d+\) \(", text), [])
        for issue in ("(#1)", "(#3)", "(#4)", "(#5)", "(#6)"):
            self.assertIn(issue, text)

    def test_changelog_clean_up_keeps_the_owner_ruling_for_a_reused_worktree(self):
        self.assertIn("if a `restart` ruling reused it, the owner has also ruled its removal", unreleased())

    def test_run_limited_summaries_make_stdin_and_exit_file_conditional(self):
        # Wrong version: "an empty stdin ... writes the exit code to the exit file" with no condition.
        self.assertIn("an empty stdin (unless `--stdin` names a file), ends its whole process group, and, with `--exit-file`, writes the exit code", unreleased())
        self.assertIn("with `--exit-file`, writes its exit code to a file", flat("docs/parts.md"))
        self.assertIn("starts one command (a reviewer side or an experiment script)", flat("docs/parts.md"))


class ToolSummaryTests(unittest.TestCase):
    def test_research_check_texts_list_every_value_and_the_real_evidence(self):
        # Wrong version: "pass, not verified or not checked for each claim"; "proves that the quote and the version are on the page".
        readme = readme_section("How the researcher works")
        self.assertIn("prints `pass`, `not verified`, `not checked` or `lead only` for each claim", readme)
        self.assertIn("A `snippet` claim is read nowhere and prints `lead only`; an absence claim prints `not checked`", readme)
        self.assertIn("the version is in the page text or in the URL path, or that the claim says `undated`", readme)
        self.assertIn("only where the harness holds it to its web tools", readme)
        self.assertIn("not verified: read-only unavailable", readme)
        self.assertIn("only where the harness holds it to its web tools", flat("README.md").split("| `kumite` |", 1)[1].split("\n", 1)[0])
        for rel in ("CHANGELOG.md", "docs/parts.md"):
            with self.subTest(file=rel):
                self.assertIn("the page text or the URL path", flat(rel))
        self.assertNotIn("proves both are on the page", flat("docs/parts.md"))

    def test_run_usage_summary_names_the_codex_limit(self):
        self.assertIn("a `codex exec --json` file names no model, so it prints `not_shown`", flat("README.md"))

    def test_reviewer_section_names_the_apply_paths_question(self):
        # Wrong version: the section stops after the pattern question.
        readme = readme_section("How the reviewer works")
        self.assertIn("which paths apply it to the same target", readme)
        self.assertIn("a brief that names no CI or deploy file, and gives no search that shows there are none, is an `important` finding", readme)
        self.assertIn("names the CI and deploy files that apply it, or the search that shows there are none", flat("docs/quick-lane.md"))


if __name__ == "__main__":
    unittest.main()
