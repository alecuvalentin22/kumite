"""The release text says what the tools and the kit do, and what ran live.

Each test pins one claim of the README, the CHANGELOG, the docs or a picture to the rule it summarises.
"""
import html
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def flat(rel):
    return " ".join((ROOT / rel).read_text(encoding="utf-8").split())


def unreleased(text=None):
    """The 0.1.10 entry, under its temporary heading or its release heading."""
    text = flat("CHANGELOG.md") if text is None else " ".join(text.split())
    head = re.search(r"## \[(?:Unreleased|0\.1\.10)\](?: - (?:\d{4}-\d\d-\d\d|<date>))?", text)
    return text[head.end():].split("## [0.1.9]", 1)[0]


def visible(rel):
    """What a reader sees in an SVG: no title, no description, no tags, entities read."""
    svg = re.sub(r"<(title|desc)\b.*?</\1>", " ", (ROOT / rel).read_text(encoding="utf-8"), flags=re.S)
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", svg)).split())


def described(rel):
    """The description of an SVG, entities read."""
    svg = (ROOT / rel).read_text(encoding="utf-8")
    return " ".join(html.unescape(svg.split('<desc id="d">', 1)[1].split("</desc>", 1)[0]).split())


def alt_of(image):
    """The alt text of one README image, entities read."""
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    return " ".join(html.unescape(text.split("docs/images/%s" % image, 1)[1].split('alt="', 1)[1].split('"', 1)[0]).split())


def hand_back_paragraph():
    text = flat("README.md")
    return text.split("The hand-back stop (`handover.md`)", 1)[1].split("The tool judges no result", 1)[0]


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

    def test_stop_now_lists_the_no_marker_case_the_late_lines_and_what_does_not_count(self):
        # Wrong version: "STOP NOW when a state cannot be read or a line or file is newer than the marker", in any one of the
        # four places, the visible panel of the picture apart from its description.
        for name, text in (("README paragraph", hand_back_paragraph()), ("README alt", alt_of("lead-handover.svg")),
                           ("picture description", described("docs/images/lead-handover.svg")),
                           ("picture panel", visible("docs/images/lead-handover.svg"))):
            with self.subTest(place=name):
                text = text.replace("`", "") if name == "README paragraph" else text
                self.assertRegex(text, r"STOP NOW,? (when )?(there is )?no marker")
                self.assertIn("log lines after the marker", text)
                self.assertIn("nothing listed can have written", text)
                self.assertRegex(text, r"[Nn]ever for a doubt")
                self.assertIn("inbox.md", text)
                self.assertIn("HALT", text)
                self.assertNotIn("when a state or a marker field cannot be read, or when a line or file", text)
        self.assertIn("the records in `stop/` do not count", hand_back_paragraph())
        self.assertIn("(the answer, `.exit` and output files that the marker names, `inbox.md`", hand_back_paragraph())
        self.assertIn("the marker files", visible("docs/images/lead-handover.svg"))

    def test_a_marker_that_is_not_in_the_form_of_mark_waits_and_only_the_owner_ends_it(self):
        # Wrong version: "STOP NOW ... when a state or a marker field cannot be read", or no word of the owner.
        for name, text in (("README paragraph", hand_back_paragraph()), ("README alt", alt_of("lead-handover.svg")),
                           ("picture description", described("docs/images/lead-handover.svg")),
                           ("picture panel", visible("docs/images/lead-handover.svg")),
                           ("oversee page", flat("docs/oversee.md")), ("CHANGELOG", unreleased())):
            with self.subTest(place=name):
                text = text.replace("`", "")
                self.assertIn("not in the form", text)
                self.assertRegex(text, r"only the owner's word ends (that|the) wait")
        self.assertIn("each line it could not read is shown", hand_back_paragraph())
        self.assertIn("Each line not read is shown", visible("docs/images/lead-handover.svg"))

    def test_brief_exit_one_names_the_second_answer_and_the_start_conditions(self):
        # Wrong version: "exits 1 when check lists more than the missing stop line", with no word of which answer decides, and
        # a start of the next lead with no condition.
        para = hand_back_paragraph()
        self.assertIn("exits 1 with a recovery brief when the second answer of `check` (can the next lead work) lists a reason beyond the missing stop line of the marker, as it does with no marker, and the first answer does not change that exit", para)
        self.assertIn("unless a `HALT` file is there, `brief` exits 2, or its recovery brief says to stop and tell the main session", para)
        for name, text in (("README alt", alt_of("lead-handover.svg")), ("picture description", described("docs/images/lead-handover.svg"))):
            with self.subTest(place=name):
                self.assertIn("the second answer of check lists a reason beyond the missing stop line", text)
                self.assertIn("unless HALT is there, brief exits 2, or the recovery brief says to stop and tell the main session", text.replace("which the main session starts and which only reads, ", ""))
        panel = visible("docs/images/lead-handover.svg")
        self.assertIn("the second answer of check lists a reason beyond the missing stop line", panel)
        self.assertIn("which only reads, unless HALT is there, brief exits 2, or the brief says stop and tell the main session", panel)
        for text in (para, panel, described("docs/images/lead-handover.svg"), alt_of("lead-handover.svg")):
            self.assertNotIn("when check lists more than the missing stop line", text)
            self.assertNotIn("when `check` lists more than the missing stop line", text)
            self.assertNotIn("when a run ended with no result", text)
        self.assertIn("(exit 1, when the second answer of `check` lists a reason beyond the missing stop line of the marker, or there is no marker; the first answer does not change the exit)", unreleased())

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
        self.assertIn("renames the marker and runs check --marker HANDED-BACK.<n> again, and starts no work before the second YES", back)
        self.assertIn("(not with a HALT file, a brief that exits 2 or a recovery brief that says to stop and tell the main session)", back)
        self.assertIn("runs `check --marker HANDED-BACK.<n>` again (without `--marker` it looks for `HANDED-BACK` and finds no marker)", readme)
        self.assertIn("runs check --marker HANDED-BACK.<n> again (without it the tool looks for the old file name)", described("docs/images/hand-back.svg"))
        self.assertIn("It runs check --marker HANDED-BACK.<n> (the old name is gone)", visible("docs/images/hand-back.svg"))
        self.assertIn("not with a HALT file, a brief that exits 2 or one that says to stop and tell it", visible("docs/images/hand-back.svg"))
        self.assertIn("unless a HALT file is there, brief exits 2 or the recovery brief says to stop and tell the main session", described("docs/images/hand-back.svg"))
        svg = flat("docs/images/hand-back.svg")
        self.assertIn("resumes by id only a no-file agent that the stop cut off", svg)
        self.assertIn("resumes by id only a no-file agent the stop cut off before its final answer, with no ordinary failure", svg)
        self.assertIn("resumes, by id, only a listed `no-file` agent", readme)


class EarlierTrialTests(unittest.TestCase):
    def test_not_verified_keeps_the_earlier_spar_run_apart_from_the_latest_run(self):
        # Wrong version: "No other live run is recorded for those", two lines after a live run of `spar` on a scratch clone.
        text = readme_section("Not verified")
        self.assertIn("`split`, `spar` and `handover` ran live once on a scratch clone, before later fixes", text)
        self.assertNotIn("No other live run is recorded for those", text)
        self.assertIn("The one earlier live run of `spar`, on the scratch clone above, came before later fixes. No live run is recorded for the arbiter, `integrate`, `correct`, the researcher route, an accepted residual, the apply paths or a hand-back with agents running", text)


class ReleaseHeadingTests(unittest.TestCase):
    def test_the_changelog_checks_read_the_entry_under_either_heading(self):
        # Wrong version: a reader that splits on the temporary heading only and raises IndexError on the release heading.
        body = "\n- first bullet\n\n### Known limits\n\n- a limit\n\n## [0.1.9] - 2026-12-23\n\n- old bullet\n"
        for head in ("## [Unreleased]", "## [0.1.10] - 2026-12-24", "## [0.1.10]"):
            with self.subTest(head=head):
                text = unreleased("# Changelog\n\n" + head + "\n" + body)
                self.assertIn("first bullet", text)
                self.assertIn("a limit", text)
                self.assertNotIn("old bullet", text)
        self.assertIn("one bullet", unreleased("## [0.1.10] - 2026-12-24\n\none\nbullet\n## [0.1.9] - x\n"))


class LoadedKitTests(unittest.TestCase):
    def test_the_texts_say_where_the_version_comes_from_and_that_an_installed_folder_is_not_enough(self):
        # Wrong version: the section and the picture say the folder decides, and name no manifest that stops the build.
        section = readme_section("Kit version")
        self.assertIn("`python3 tools/build_harness.py` reads the version from `version` in `.claude-plugin/plugin.json`; a manifest it cannot read, or one with no version of the form `<n>.<n>.<n>`, stops the build (exit 2) and nothing is written", section)
        self.assertIn("An installed folder alone does not show that the loaded kit is current", section)
        self.assertIn("A difference means the kit was updated in place under a running session", section)
        harnesses = flat("docs/harnesses.md")
        self.assertIn("which reads the version from `version` in `.claude-plugin/plugin.json`; a manifest that cannot be read, or has no version of the form `<n>.<n>.<n>`, stops the build with exit 2 and nothing is written", harnesses)
        self.assertIn("An installed folder alone does not show that the loaded kit is current", harnesses)
        self.assertIn("An installed folder alone does not show that the loaded kit is current", visible("docs/images/kit-version.svg"))
        self.assertIn("a manifest it cannot read stops the build", visible("docs/images/kit-version.svg"))
        self.assertIn("An installed folder alone does not show that the loaded kit is current", described("docs/images/kit-version.svg"))
        self.assertIn("An installed folder alone does not show that the loaded kit is current", alt_of("kit-version.svg"))
        self.assertIn("The loaded kit line (#2)", unreleased())
        self.assertIn("stops the build with exit 2 and nothing is written", unreleased())
        self.assertIn("An installed folder alone does not show that the loaded kit is current", unreleased())


class AgoraAndSizeTests(unittest.TestCase):
    def test_every_text_that_names_the_tried_agora_version_names_rc14(self):
        # Wrong version: the README or the use page still names 0.13.0rc12.
        for rel in ("README.md", "docs/oversee.md", "tests/test_oversee_text.py"):
            with self.subTest(file=rel):
                text = (ROOT / rel).read_text(encoding="utf-8")
                self.assertIn("0.13.0rc14", text)
                self.assertNotIn("rc12", text)
        self.assertIn("data-olympus 0.13.0rc14", unreleased())
        self.assertIn("One trial on that version tried each call in the table below over REST, except the events stream", flat("docs/oversee.md"))

    def test_the_kit_word_limit_is_the_measured_count_and_the_changelog_names_it(self):
        # Wrong version: a limit above the count, or a placeholder in the CHANGELOG.
        kit = sorted((ROOT / "kit" / "skills").glob("*.md")) + sorted((ROOT / "kit" / "agents").glob("*.md"))
        words = sum(len(p.read_text(encoding="utf-8").split()) for p in kit)
        limit = int(re.search(r"^KIT_WORD_LIMIT = (\d+)", (ROOT / "tests" / "test_skill_text.py").read_text(encoding="utf-8"), re.M).group(1))
        self.assertEqual(limit, words)
        self.assertLessEqual(limit, 22200)
        self.assertIn("went from 21,669 to {:,} words".format(words), unreleased())
        self.assertNotIn("<WORDS>", unreleased())

    def test_the_changelog_names_the_running_comparisons_and_no_figure_of_them(self):
        text = unreleased()
        self.assertIn("Two comparisons are running: one of a cheaper and a stronger implementer model, and one of kumite with a plain session. Their results come with an evidence page in a later release, good or bad.", text)
        self.assertNotIn("evidence page and", text)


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
        self.assertIn("A complete `snippet` claim is read nowhere and prints `lead only`; an absence claim prints `not checked` before any fetch, even when it is labelled `fetched`; a claim with a missing or bad field or a short quote prints `not verified` before any fetch, even when it is labelled `snippet`", readme)
        self.assertIn("For each `fetched` claim that has every field and a quote of at least 12 characters, the tool reads the source again over https", readme)
        self.assertNotIn("The tool reads each `fetched` source again", readme)
        self.assertNotIn("reads the sources of a research answer again", flat("README.md"))
        self.assertIn("reads again the sources of the complete `fetched` claims of a research answer", flat("README.md"))
        parts = flat("docs/parts.md")
        self.assertIn("reads again the source of each complete `fetched` claim of a research answer", parts)
        self.assertIn("both before any fetch", parts)
        self.assertNotIn("reads each source", parts)
        self.assertNotIn("reads each source", unreleased())
        self.assertIn("the source of each `fetched` claim that has every field and a quote of at least 12 characters", unreleased())
        self.assertIn("an absence claim prints `not checked` before any fetch, even when it is labelled `fetched`", unreleased())
        self.assertIn("a claim with a missing or bad field or a short quote prints `not verified` before any fetch", unreleased())
        self.assertIn("the version is in the page text or in the URL path, or that the claim says `undated`", readme)
        self.assertIn("only where the harness holds it to its web tools", readme)
        self.assertIn("not verified: read-only unavailable", readme)
        row = (ROOT / "README.md").read_text(encoding="utf-8").split("| `kumite` |", 1)[1].split("\n", 1)[0]
        self.assertIn("only where the harness holds it to its web tools", row)
        self.assertIn("only with the owner's word", row)
        for rel in ("CHANGELOG.md", "docs/parts.md"):
            with self.subTest(file=rel):
                self.assertIn("the page text or the URL path", flat(rel))
        self.assertNotIn("proves both are on the page", flat("docs/parts.md"))

    def test_run_usage_summaries_name_the_codex_limit(self):
        # Wrong version: a row that promises the real model from `codex exec --json` output with no condition.
        self.assertIn("a `codex exec --json` file names no model, so it prints `not_shown`", flat("README.md"))
        row = next(line for line in (ROOT / "docs/parts.md").read_text(encoding="utf-8").splitlines() if line.startswith("| Run usage"))
        self.assertIn("`codex exec --json` output (a Codex file names no model, so it prints `not_shown`)", row)

    def test_reviewer_section_names_the_apply_paths_question(self):
        # Wrong version: the section stops after the pattern question.
        readme = readme_section("How the reviewer works")
        self.assertIn("which paths apply it to the same target", readme)
        self.assertIn("a brief that names no CI or deploy file, and gives no search that shows there are none, is an `important` finding", readme)
        self.assertIn("names the CI and deploy files that apply it, or the search that shows there are none", flat("docs/quick-lane.md"))


if __name__ == "__main__":
    unittest.main()
