"""The release text says what the tools and the kit do, and what ran live.

Each test pins one claim of the README, the CHANGELOG, the docs or a picture to the rule it summarises.
"""
import html
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def flat(rel):
    return " ".join((ROOT / rel).read_text(encoding="utf-8").split())


def unreleased(text=None):
    """The 0.1.10 entry, under its temporary heading or its release heading."""
    text = flat("CHANGELOG.md") if text is None else " ".join(text.split())
    head = re.search(r"## \[(?:Unreleased|0\.1\.10)\](?: - (?:\d{4}-\d\d-\d\d|<date>))?", text)
    return text[head.end():].split("## [0.1.9]", 1)[0]


def elements(rel, tag):
    """The elements of one kind in an SVG, by local name; the XML parser drops comments."""
    return [el for el in ET.parse(str(ROOT / rel)).iter() if el.tag.split("}")[-1] == tag]


def words(found):
    return " ".join(" ".join("".join(el.itertext()) for el in found).split())


def visible(rel):
    """What a reader sees in an SVG: its `text` elements."""
    return words(elements(rel, "text"))


def described(rel):
    return words(elements(rel, "desc"))


def box(rel, heading):
    """The visible text inside the one box of an SVG that holds this heading."""
    texts = elements(rel, "text")
    head = [el for el in texts if "".join(el.itertext()) == heading]
    assert len(head) == 1, heading

    def inside(el, rect):
        x, y, left, top, width, height = [float(v) for v in (el.get("x"), el.get("y"), *map(rect.get, ("x", "y", "width", "height")))]
        return left <= x <= left + width and top <= y <= top + height
    rect = min((r for r in elements(rel, "rect") if inside(head[0], r)), key=lambda r: float(r.get("width")) * float(r.get("height")))
    return words([el for el in texts if inside(el, rect)])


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


def replacing_a_lead():
    """The one full list of the conditions of a hand-back."""
    return flat("docs/oversee.md").split("## Replacing a lead after a hand-back", 1)[1].split("## Not verified", 1)[0]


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

    def test_one_page_lists_every_condition_of_the_first_answer(self):
        # Wrong version: one exception of `STOP NOW` left out, the newer log left out, or `STOP NOW` for a state that cannot be read.
        self.assertEqual(missing(replacing_a_lead(), [
            "- `WAIT`: a listed agent or process runs, or nothing shows that it ended (a state that cannot be read too",
            "`WAIT` also when the marker is not in the form `mark` prints. `check` then shows every line of the marker, and only the owner's word ends that wait",
            "`STOP NOW`, also when a reason to wait is there: no marker; log lines after the marker;",
            "a `log.md` newer than the marker, because late lines cannot be told;",
            "a file newer than the marker that nothing listed can have written",
            "Not counted: the answer, `.exit` and output files that the marker names, `inbox.md`, `HALT`, the marker files and the records in `stop/`.",
            "A doubt alone is never `STOP NOW`."]), [])

    def test_one_page_lists_every_condition_that_stops_a_start(self):
        # Wrong version: no word of the owner for a lead that left no marker, or no guard for a lead that already runs.
        self.assertEqual(missing(replacing_a_lead(), [
            "Start no lead when: - it already runs; - a `HALT` file is there; - `brief` exits 2; "
            "- the recovery brief says `stop and tell the main session`; - there is no marker, until the harness was asked "
            "whether the old lead ended and the owner gave the word (with Agora: released the hand-over).",
            "`brief` exits 1 with a recovery brief when there is no marker, or when the second answer of `check` (can the next lead work) "
            "lists a reason beyond the missing stop line of the marker; the first answer does not change that exit."]), [])

    def test_the_other_texts_point_to_that_page_and_keep_the_two_start_rules(self):
        # Wrong version: a summary with a part of the conditions, or a start with no marker and no word of the owner.
        for name, text in (("README paragraph", hand_back_paragraph()), ("README alt", alt_of("lead-handover.svg")),
                           ("picture description", described("docs/images/lead-handover.svg"))):
            with self.subTest(place=name):
                self.assertIn("docs/oversee.md", text)
                self.assertRegex(text, r"starts (the next|that) lead, unless (it|that lead) already runs or a start condition forbids it; "
                                       r"with no marker the owner's word comes first")
                self.assertIn("The new lead only reads until the stop line is there", text)
        self.assertIn("`docs/oversee.md`, \"Replacing a lead after a hand-back\", lists when each answer is given and when no next lead starts", unreleased())
        for text in (flat("README.md"), unreleased(), flat("docs/images/lead-handover.svg"), flat("docs/oversee.md")):
            self.assertNotRegex(text, r"[Ee]ach line (it could )?not read is shown")

    def test_the_picture_boxes_hold_their_own_rules(self):
        # Wrong version: the box loses its rule while another box of the picture still holds the same words.
        lead = "docs/images/lead-handover.svg"
        first = box(lead, "May the old lead be stopped?")
        self.assertEqual(missing(first, [
            "WAIT do not stop it yet: something listed may still run, or the marker is in doubt. A doubt alone is never STOP NOW.",
            "STOP NOW do not wait: there is no marker, or a sign that something not listed wrote after it.",
            "The full list of conditions is in docs/oversee.md, Replacing a lead after a hand-back."]), [])
        self.assertIn("The main session starts that lead, unless it already runs or a start condition forbids it. "
                      "With no marker the owner's word comes first. The new lead only reads until the stop line is there.", box(lead, "3. brief"))
        self.assertIn("While check says WAIT, the main session waits; on STOP NOW it does not.", box(lead, "4. stopline"))

    def test_a_state_that_cannot_be_read_waits_in_the_hand_back_picture_too(self):
        # Wrong version: "at once if ... a listed task's state cannot be read", in the title, the description, the box or the alt text.
        image = "docs/images/hand-back.svg"
        self.assertIn("while check says WAIT, also for a state it cannot read; no time limit. No wait on STOP NOW, or if the old lead writes or sends.",
                      box(image, "3. Main session waits"))
        self.assertIn("a listed task's state that cannot be read means WAIT too", described(image))
        self.assertIn("waits while check says WAIT, also for a state that cannot be read, but not on STOP NOW", alt_of("hand-back.svg"))
        self.assertIn("at once if it acts or check says STOP NOW", words(elements(image, "title")))
        for text in (flat(image), alt_of("hand-back.svg")):
            self.assertNotRegex(text, r"a read fails|not at all if|or a (listed )?task's state cannot be read")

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
        self.assertIn("starts the next lead, unless it already runs or a start condition in docs/oversee.md forbids it", back)
        self.assertIn("runs `check --marker HANDED-BACK.<n>` again (without `--marker` it looks for `HANDED-BACK` and finds no marker)", readme)
        self.assertIn("runs check --marker HANDED-BACK.<n> again (without it the tool looks for the old file name)", described("docs/images/hand-back.svg"))
        self.assertIn("It runs check --marker HANDED-BACK.<n> (the old name is gone)", visible("docs/images/hand-back.svg"))
        self.assertIn("starts the next lead, unless it already runs or a start condition forbids it (docs/oversee.md).", box("docs/images/hand-back.svg", "2. Main session"))
        self.assertIn("unless it already runs or a start condition in docs/oversee.md forbids it", described("docs/images/hand-back.svg"))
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
        self.assertIn("`python3 tools/build_harness.py` reads the version from `version` in `.claude-plugin/plugin.json`; a manifest it cannot read, or one with no version of the form `<n>.<n>.<n>` (a suffix such as `-rc.1` may follow), stops the build (exit 2) and nothing is written", section)
        self.assertIn("An installed folder alone does not show that the loaded kit is current", section)
        self.assertIn("A difference means the kit was updated in place under a running session", section)
        harnesses = flat("docs/harnesses.md")
        self.assertIn("which reads the version from `version` in `.claude-plugin/plugin.json`; a manifest that cannot be read, or has no version of the form `<n>.<n>.<n>` (a suffix such as `-rc.1` may follow), stops the build with exit 2 and nothing is written", harnesses)
        self.assertIn("An installed folder alone does not show that the loaded kit is current", harnesses)
        self.assertIn("An installed folder alone does not show that the loaded kit is current", visible("docs/images/kit-version.svg"))
        self.assertIn("a manifest it cannot read stops the build", visible("docs/images/kit-version.svg"))
        self.assertIn("An installed folder alone does not show that the loaded kit is current", described("docs/images/kit-version.svg"))
        self.assertIn("An installed folder alone does not show that the loaded kit is current", alt_of("kit-version.svg"))
        self.assertIn("The loaded kit line (#2)", unreleased())
        self.assertIn("(a suffix such as `-rc.1` may follow), stops the build with exit 2 and nothing is written", unreleased())
        self.assertIn("An installed folder alone does not show that the loaded kit is current", unreleased())


class KitCaseTests(unittest.TestCase):
    def test_the_table_and_the_picture_put_differing_lines_under_stale(self):
        # Wrong version: an installed folder is always current, and stale is only for a folder that is not installed.
        rows = {line.split(":", 1)[0]: line for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines()
                if line.startswith(("| current:", "| stale:"))}
        self.assertIn("the `Loaded kit:` lines agree with each other and with the manifest, and the loaded folder is an installed one", rows["| current"])
        self.assertIn("or the `Loaded kit:` lines differ, in an installed folder too", rows["| stale"])
        for text in (alt_of("kit-version.svg"), described("docs/images/kit-version.svg")):
            self.assertIn("Current: the Loaded kit lines agree with each other and with the manifest, and the loaded folder", text)
            self.assertIn("or the Loaded kit lines differ, in an installed folder too;", text)
        self.assertIn("Loaded kit lines agree;", box("docs/images/kit-version.svg", "Current"))
        self.assertIn("Or Loaded kit lines differ.", box("docs/images/kit-version.svg", "Stale"))
        self.assertIn("stale, in an installed folder too, no new chain", unreleased())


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
        # Wrong version: a figure or a second sentence after the bullet, or a second bullet on the comparisons.
        raw = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("\n## [0.1.9]", 1)[0]
        self.assertEqual([line for line in raw.splitlines() if re.search(r"comparisons|evidence page|implementer model|plain session", line)], [
            "- Two comparisons are running: one of a cheaper and a stronger implementer model, and one of kumite with a plain session. "
            "Their results come with an evidence page in a later release, good or bad."])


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
        self.assertIn("starts one command (a command-line reviewer side or an experiment script)", flat("docs/parts.md"))
        self.assertIn("once the group has ended (a group still there after KILL gets no exit file)", unreleased())
        self.assertIn("writes its exit code to a file once the group has ended", flat("docs/parts.md"))

    def test_the_changelog_names_the_record_that_clears_a_model_mark(self):
        # Wrong version: logging the mismatch is enough.
        self.assertIn("until the lead logs it and adds `ack=<log entry>` to the cost record", unreleased())


class ToolSummaryTests(unittest.TestCase):
    def test_research_check_texts_list_every_value_and_the_real_evidence(self):
        # Wrong version: "pass, not verified or not checked for each claim"; "proves that the quote and the version are on the page".
        readme = readme_section("How the researcher works")
        self.assertIn("prints `pass`, `not verified`, `not checked` or `lead only` for each claim", readme)
        self.assertIn("`--help` and `CHANGELOG.md` say when", readme)
        self.assertIn("`--help` and `CHANGELOG.md` have the conditions of each answer", flat("docs/parts.md"))
        # The CHANGELOG has them all, in the order of the tool. Wrong version: "any snippet is `lead only`", or a fetch for each claim.
        self.assertIn("by the first rule that fits: an absence claim is `not checked`; a claim with a missing or bad field, or with a quote under "
                      "12 characters after each run of white space is made one space, is `not verified`; a `snippet` claim is `lead only`; "
                      "a `fetched` claim whose URL the rules refuse is `not checked`. None of these reads a page.", unreleased())
        self.assertIn("once for each URL in an answer", unreleased())
        for rel in ("README.md", "CHANGELOG.md", "docs/parts.md"):
            with self.subTest(file=rel):
                self.assertNotRegex(flat(rel), r"snippet is only `lead only`|reads (each source|again the sources?)")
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
