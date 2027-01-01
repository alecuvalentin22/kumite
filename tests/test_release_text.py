"""The release text says what the tools and the kit do, and what ran live.

Each test pins one claim of the README, the CHANGELOG, the docs or a picture to the rule it summarises.
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import html
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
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


def latest(text=None):
    """The 0.1.11 entry of the CHANGELOG."""
    text = flat("CHANGELOG.md") if text is None else " ".join(text.split())
    return text.split("## [0.1.11]", 1)[1].split("## [0.1.10]", 1)[0]


def newest(text=None):
    """The first entry of the CHANGELOG, whatever its number is: a release, `## [x.y.z]`, or `## x.y.z - not released yet`."""
    return re.split(r"## (?=\[|\d+\.\d+\.\d+ - not released yet)", text or flat("CHANGELOG.md"), maxsplit=2)[1]


def kit_without_walkthrough():
    """The texts under the size limit of 0.1.10: walkthrough.md, new in 0.1.13, has a limit of its own."""
    kit = sorted((ROOT / "kit" / "skills").glob("*.md")) + sorted((ROOT / "kit" / "agents").glob("*.md"))
    return [p for p in kit if p.name != "walkthrough.md"]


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


def alt_of(image):
    """The alt text of one image of docs/reference.md, entities read."""
    text = (ROOT / "docs/reference.md").read_text(encoding="utf-8")
    return " ".join(html.unescape(text.split('src="images/%s"' % image, 1)[1].split('alt="', 1)[1].split('"', 1)[0]).split())


def hand_back_paragraph():
    """The text of docs/reference.md on the hand-back stop, up to its first picture."""
    return "The hand-back stop" + flat("docs/reference.md").split("The hand-back stop", 1)[1].split("<p align", 1)[0]


def reference_section(title):
    """One "## " section of docs/reference.md, where the details of the README stand."""
    text = (ROOT / "docs/reference.md").read_text(encoding="utf-8")
    return " ".join(text.split("\n## " + title, 1)[1].split("\n## ", 1)[0].split())


def kit_as_a_whole():
    """The part of docs/not-verified.md that holds the README's earlier list "Not verified"."""
    text = (ROOT / "docs/not-verified.md").read_text(encoding="utf-8")
    return " ".join(text.split("\n### The kit as a whole\n", 1)[1].split("\n## ", 1)[0].split())


def missing(text, phrases):
    return [p for p in phrases if p not in text]


class LiveRunTests(unittest.TestCase):
    def test_not_verified_names_the_skills_the_live_run_used(self):
        # Wrong version: "No live run is recorded for `integrate`, `correct`, `budget` ... and the revised `quick-lane` steps".
        text = kit_as_a_whole()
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
    def test_readme_hand_back_gives_the_mark_command_in_full(self):
        # Wrong version: `mark` with no `no-file` form, or with only --focus and --kit, which says `none` for agents and processes that still run.
        self.assertIn("python3 tools/lead_handover.py mark --focus <focus folder> --kit <kit version> [--agent <id>=<answer file> ...] [--agent <id>=no-file ...] "
                      "[--process <pid>=<output file> ...] [--undeclared <path> ...]`; it names every agent and process still running and every undeclared path",
                      hand_back_paragraph())

    def test_readme_holds_the_agreed_sentences_and_every_text_names_the_skill_sections(self):
        # Wrong version: one agreed sentence changed or left out, or a page or picture that does not say where the rules are.
        para = hand_back_paragraph()
        self.assertEqual(missing(para, [
            'The main session reads both answers and then follows `kit/skills/oversee.md`, "Start or replace a lead"; an answer alone permits nothing.',
            "A doubt alone gives `WAIT`, never `STOP NOW`.",
            'The next lead starts no new work before the second answer is `YES`; what it does before that is in `kit/skills/handover.md`, "Hand-back".',
            "The tool judges no result and stops, starts and messages nothing."]), [])
        self.assertLessEqual(len(para.split()), 205)
        self.assertEqual(missing(reference_section("Kit version"), [
            "| `current`: a known kit other than a copy passes all comparisons that apply |",
            "| `stale`: a loaded version or folder fails a comparison that applies |",
            "| the lead starts no new chain and the user restarts |",
            'The exact comparison is in `kit/skills/quick-lane.md`, "Roles", and `harnesses/<name>/kit-location.md`.']), [])
        places = {"docs/reference.md": para, "docs/oversee.md": flat("docs/oversee.md").split("## Replacing a lead after a hand-back", 1)[1].split(" ## ", 1)[0]}
        for image in ("lead-handover.svg", "hand-back.svg"):
            places.update({image: visible("docs/images/" + image), image + " description": described("docs/images/" + image), image + " alt": alt_of(image)})
        for name, text in places.items():
            with self.subTest(place=name):
                self.assertEqual(missing(text.replace("`", ""), ['kit/skills/oversee.md, "Start or replace a lead"', 'kit/skills/handover.md, "Hand-back"']), [])

    def test_the_picture_numbers_the_brief_before_the_stop_line(self):
        # Wrong version: "3. stopline" and "4. brief".
        svg = (ROOT / "docs/images/lead-handover.svg").read_text(encoding="utf-8")
        self.assertIn("3. brief", svg)
        self.assertIn("4. stopline", svg)
        self.assertLess(svg.index("3. brief"), svg.index("4. stopline"))
        self.assertNotIn("3. stopline", svg)


class EarlierTrialTests(unittest.TestCase):
    def test_not_verified_keeps_the_earlier_spar_run_apart_from_the_latest_run(self):
        # Wrong version: "No other live run is recorded for those", two lines after a live run of `spar` on a scratch clone.
        text = kit_as_a_whole()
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


class VersionTests(unittest.TestCase):
    def test_manifests_badge_and_changelog_name_one_version(self):
        # Wrong version: a badge or a CHANGELOG heading left at the version before.
        found = {json.loads((ROOT / rel).read_text(encoding="utf-8"))["version"] for rel in (".claude-plugin/plugin.json", ".github/plugin/plugin.json")}
        found.update(re.search(r"!\[version (\S+)\]\(https://img\.shields\.io/badge/version-(\S+?)-informational", flat("README.md")).groups())
        found.add(re.search(r"^## \[(.+?)\]", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M).group(1))
        self.assertEqual(len(found), 1, found)

    def test_readme_and_changelog_name_the_python_versions_of_ci(self):
        # Wrong version: a matrix that still holds 3.9, beside texts that name 3.13 and 3.14 only.
        ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
        named = re.findall(r'"([\d.]+)"', re.search(r"python-version: \[(.*)\]", ci).group(1))
        phrase = "Python " + ", ".join(named[:-1]) + " and " + named[-1]
        self.assertIn("in CI on ubuntu-24.04 with " + phrase, reference_section("What you need"))
        self.assertIn("CI runs the tests with " + phrase, newest())

    def test_readme_and_changelog_say_the_same_of_windows_and_wsl(self):
        # Wrong version: "WSL is not tested.", or the one run by hand named a second time as a run on Linux.
        for name, text in (("README", reference_section("What you need")), ("CHANGELOG", unreleased())):
            with self.subTest(place=name):
                self.assertIn("Windows is not supported and not tested. The test suite passes on Ubuntu 24.04 under WSL 2 (run by hand, Python 3.13 and 3.14); using the kit there is not tested.", text)
                self.assertNotIn("WSL is not tested", text)
                self.assertEqual(text.count("Ubuntu 24.04"), 1)


class FocusDoctorTests(unittest.TestCase):
    def test_every_text_gives_the_doctor_its_harness_and_the_readme_names_lsof_for_it(self):
        # Wrong version: the command with the focus folder only, or `lsof` for the clean-up only.
        readme = reference_section("Intent line and hand-back")
        self.assertIn("`python3 <kit>/tools/focus_doctor.py <focus folder> --harness <name>` at its start", readme)
        self.assertIn("`<kit>` is the folder that holds `tools/` and `kit/`", readme)
        self.assertIn("with `--kit-root <kit>` as for `kit_version_check.py`", readme)
        self.assertIn("`tools/focus_doctor.py <focus folder> --harness <name>` (`--kit-root` as for `kit_version_check.py`)", unreleased())
        self.assertIn("focus_doctor.py <focus folder> --harness <name>", visible("docs/images/focus-doctor.svg"))
        self.assertIn("Three steps also read the machine: ", reference_section("What you need"))
        self.assertIn("`lsof` for the clean-up after a merge (`integrate.md`) and for the focus doctor", reference_section("What you need"))

    def test_the_picture_gives_the_doctor_its_kit_root_as_the_kit_version_picture_does(self):
        # Wrong version: the command with no `--kit-root`, or a text that does not say when it is left out.
        self.assertIn("python3 <kit>/tools/focus_doctor.py <focus folder> --harness <name> --kit-root <kit>", visible("docs/images/focus-doctor.svg"))
        for name in ("focus-doctor.svg", "kit-version.svg"):
            with self.subTest(picture=name):
                self.assertIn("No --kit-root for a load from the Claude Code plugin folder.", visible("docs/images/" + name))
                for text in (described("docs/images/" + name), alt_of(name)):
                    self.assertIn("with --kit-root unless the kit was loaded from the Claude Code plugin folder", text)

    def test_each_text_names_what_nothing_checks(self):
        # Wrong version: the log times or the `Scratch:` line, which the doctor reads; or the size of `next.md`, which the
        # tool notes now. The released entry keeps the words that were true for its version.
        for text in (flat("docs/not-verified.md"), flat("kit/skills/handover.md")):
            self.assertNotIn("`next.md`'s size", text)
        self.assertIn("Checked by nothing: whether every running agent, process and wait was passed to `mark`. `mark` and `check` note a `next.md` over 4,096 bytes or one that cannot be read; the note is advice and stops nothing.", flat("docs/not-verified.md"))      # moved: the long text stands on the page
        self.assertIn("Nothing checks whether an entry or an answer is true, or whether every running agent, process and wait was passed to `mark`", flat("kit/skills/handover.md"))
        self.assertIn("Nothing checks the size of `next.md`, or whether every running agent and process was passed to `mark`.", unreleased())

    def test_every_text_says_that_the_doctor_changes_nothing(self):
        # Wrong version: a text that lets the reader think the doctor repairs a state.
        for name, text in (("README", reference_section("Intent line and hand-back").split("A new lead runs `python3 <kit>/tools/focus_doctor.py <focus folder> --harness <name>` at its start", 1)[1].split("<p align", 1)[0]),
                           ("CHANGELOG", unreleased()), ("alt", alt_of("focus-doctor.svg")),
                           ("picture", visible("docs/images/focus-doctor.svg")), ("description", described("docs/images/focus-doctor.svg"))):
            with self.subTest(place=name):
                self.assertRegex(text, r"[Ii]t writes nothing, repairs nothing, and starts, stops and messages nothing")

    def test_the_picture_gives_the_exit_codes_of_the_help(self):
        # Wrong version: exit 1 and exit 2 the other way round.
        done = subprocess.run([sys.executable, str(ROOT / "tools/focus_doctor.py"), "--help"], stdout=subprocess.PIPE, universal_newlines=True)
        self.assertIn("Exit codes: 0 nothing broken (`noted` and `warning` lines may be there), 1 a broken state, 2 a usage error, "
                      "or something could not be read (one `unreadable:` line each) or printed.", " ".join(done.stdout.split()))
        self.assertIn("Exit 0 nothing broken; noted and warning lines may be there Exit 1 a broken state Exit 2 a usage error, "
                      "or something could not be read (one unreadable: line each) or printed", visible("docs/images/focus-doctor.svg"))

    def test_the_changelog_names_the_answer_of_the_cost_table_with_no_record(self):
        self.assertIn("`tools/cost_table.py` now says `unknown (no records)` in place of 0", unreleased())


class LoadedKitTests(unittest.TestCase):
    def test_the_texts_say_where_the_version_comes_from_and_that_an_installed_folder_is_not_enough(self):
        # Wrong version: the section and the picture say the folder decides, and name no manifest that stops the build.
        section = reference_section("Kit version")
        self.assertIn("`python3 tools/build_harness.py` reads the version from `version` in `.claude-plugin/plugin.json`; a manifest it cannot read, or one with no version of the form `<n>.<n>.<n>` (a suffix such as `-rc.1` may follow), stops the build (exit 2) and nothing is written", section)
        self.assertIn("An installed folder alone does not show that the loaded kit is current", section)
        harnesses = flat("docs/harnesses.md")
        self.assertIn("which reads the version from `version` in `.claude-plugin/plugin.json`; a manifest that cannot be read, or has no version of the form `<n>.<n>.<n>` (a suffix such as `-rc.1` may follow), stops the build with exit 2 and nothing is written", harnesses)
        self.assertIn("An installed folder alone does not show that the loaded kit is current", harnesses)
        self.assertIn("An installed folder alone does not show that the loaded kit is current", visible("docs/images/kit-version.svg"))
        self.assertIn("a manifest it cannot read stops the build", visible("docs/images/kit-version.svg"))
        self.assertIn("An installed folder alone does not show that the loaded kit is current", described("docs/images/kit-version.svg"))
        self.assertIn("An installed folder alone does not show that the loaded kit is current", alt_of("kit-version.svg"))
        self.assertIn("The loaded kit line (#2)", unreleased())


class AgoraAndSizeTests(unittest.TestCase):
    def test_every_text_that_names_the_tried_agora_version_names_rc14(self):
        # Wrong version: the README or the use page still names 0.13.0rc12.
        for rel in ("docs/reference.md", "docs/oversee.md", "tests/test_oversee_text.py"):
            with self.subTest(file=rel):
                text = (ROOT / rel).read_text(encoding="utf-8")
                self.assertIn("0.13.0rc14", text)
                self.assertNotIn("rc12", text)
        self.assertNotIn("rc12", flat("README.md"))      # it names no version of Agora, so no old one either
        self.assertIn("data-olympus 0.13.0rc14", unreleased())
        self.assertIn("One trial on that version tried each call in the table below over REST, except the events stream", flat("docs/oversee.md"))

    def test_the_kit_word_limit_is_the_measured_count_and_the_changelog_names_it(self):
        # Wrong version: a limit above the count, or a placeholder in the CHANGELOG.
        kit = kit_without_walkthrough()
        words = sum(len(p.read_text(encoding="utf-8").split()) for p in kit)
        limit = int(re.search(r"^KIT_WORD_LIMIT = (\d+)", (ROOT / "tests" / "test_skill_text.py").read_text(encoding="utf-8"), re.M).group(1))
        self.assertEqual(limit, 22200)      # the gate is the count at the tag; the text may be shorter (the size gate test holds it)
        self.assertLessEqual(words, limit)
        self.assertIn("went from 21,669 to {:,} words".format(limit), unreleased())
        self.assertNotIn("<WORDS>", unreleased())

    def test_the_limit_of_walkthrough_is_its_count_and_the_changelog_names_it(self):
        # Wrong version: a limit above the count, or a CHANGELOG with the count of an earlier text.
        text = (ROOT / "kit" / "skills" / "walkthrough.md").read_text(encoding="utf-8")
        tests = (ROOT / "tests" / "test_skill_text.py").read_text(encoding="utf-8")
        words, lines = map(int, re.search(r"^WALKTHROUGH_WORD_LIMIT, WALKTHROUGH_LINE_LIMIT = (\d+), (\d+)", tests, re.M).groups())
        self.assertEqual((len(text.split()), len(text.splitlines())), (words, lines))
        self.assertIn("has its own limit of {:,} words and {} lines".format(words, lines), flat("CHANGELOG.md").split("## [0.1.11]", 1)[0])

    def test_the_changelog_names_the_running_comparisons_and_no_figure_of_them(self):
        # Wrong version: a figure in an indented or blank-line continuation of the bullet, or a second bullet on the comparisons.
        raw = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("\n## [0.1.10]", 1)[1].split("\n## [0.1.9]", 1)[0]
        bullets = re.split(r"^(?=- |#)", raw, flags=re.M)
        self.assertEqual([b.rstrip("\n") for b in bullets if re.search(r"comparisons|evidence page|implementer model|plain session", b)], [
            "- Two comparisons: one of a cheaper and a stronger implementer model is running, and one of kumite with a plain session is planned. "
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
        readme = reference_section("Rounds, repeated findings and accepted residuals")
        self.assertIn("In the review rounds a piece is blocked only for", readme)
        self.assertIn("`conduct.md` and `oversee.md` block for their own reasons (a second agent failure, a stall sign, an orphaned or stopped unit)", readme)
        self.assertIn("In the review rounds a piece is `blocked` only for", unreleased())
        self.assertIn("`conduct.md` and `oversee.md` block for their own reasons", unreleased())

    def test_accepted_residual_and_wrong_version_summaries_keep_their_conditions(self):
        readme = reference_section("Rounds, repeated findings and accepted residuals")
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
        readme = reference_section("How the researcher works")
        self.assertIn("prints `pass`, `not verified`, `not checked` or `lead only` for each claim", readme)
        self.assertIn("`--help` and `CHANGELOG.md` say when", readme)
        self.assertIn("`--help` and `CHANGELOG.md` have the conditions of each answer", flat("docs/parts.md"))
        # The CHANGELOG has them all, in the order of the tool. Wrong version: "any snippet is `lead only`", or a fetch for each claim.
        self.assertIn("by the first rule that fits: an absence claim is `not checked`; a claim with a missing or bad field, or with a quote under "
                      "12 characters after each run of white space is made one space, is `not verified`; a `snippet` claim is `lead only`; "
                      "a `fetched` claim whose URL the rules refuse is `not checked`. None of these reads a page.", unreleased())
        self.assertIn("once for each URL in an answer", unreleased())
        for rel in ("README.md", "docs/reference.md", "CHANGELOG.md", "docs/parts.md"):
            with self.subTest(file=rel):
                self.assertNotRegex(flat(rel), r"snippet is only `lead only`|reads (each source|again the sources?)")
        self.assertIn("the version is in the page text or in the URL path, or that the claim says `undated`", readme)
        self.assertIn("only where the harness holds it to its web tools", readme)
        self.assertIn("not verified: read-only unavailable", readme)
        row = (ROOT / "docs/reference.md").read_text(encoding="utf-8").split("| `kumite` |", 1)[1].split("\n", 1)[0]
        self.assertIn("only where the harness holds it to its web tools", row)
        self.assertIn("only with the owner's word", row)
        for rel in ("CHANGELOG.md", "docs/parts.md"):
            with self.subTest(file=rel):
                self.assertIn("the page text or the URL path", flat(rel))
        self.assertNotIn("proves both are on the page", flat("docs/parts.md"))

    def test_run_usage_summaries_name_the_codex_limit(self):
        # Wrong version: a row that promises the real model from `codex exec --json` output with no condition.
        self.assertIn("a `codex exec --json` file names no model, so it prints `not_shown`", flat("docs/reference.md"))
        row = next(line for line in (ROOT / "docs/parts.md").read_text(encoding="utf-8").splitlines() if line.startswith("| Run usage"))
        self.assertIn("`codex exec --json` output (a Codex file names no model, so it prints `not_shown`)", row)

    def test_reviewer_section_names_the_apply_paths_question(self):
        # Wrong version: the section stops after the pattern question.
        readme = reference_section("How the reviewer works")
        self.assertIn("which paths apply it to the same target", readme)
        self.assertIn("a brief that names no CI or deploy file, and gives no search that shows there are none, is an `important` finding", readme)
        self.assertIn("names the CI and deploy files that apply it, or the search that shows there are none", flat("docs/quick-lane.md"))


class Release0111Tests(unittest.TestCase):
    """The 0.1.11 entry, the README and docs/not-verified.md."""

    def steps(self):
        """The five steps of the settings change, by number; the last one ends at the next bullet."""
        raw = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("## [0.1.11]", 1)[1].split("\n- **Changed", 2)[1]
        found = dict(re.findall(r"^  (\d)\. (.*)$", raw, re.M))
        self.assertEqual(sorted(found), list("12345"))
        return found

    def test_the_settings_change_says_what_changed_and_names_its_steps(self):
        # Wrong version: one instruction left out of its step, or a user with a relative path and no project file who is not told.
        text, steps = latest(), self.steps()
        self.assertEqual(missing(text, [
            "can now only lower the warning limit (`warn_tokens`), to 50,000 at the lowest", "is refused whole", "A guard that is on says so",
            "a relative path in `KUMITE_USER_CONFIG`** is refused, whether or not the project has a file"]), [])
        for number, phrases in (
                ("1", ["put only the settings that you want into a file of your own outside the repository.", "Your file counts in every project"]),
                ("2", ["Set `KUMITE_USER_CONFIG` to the absolute path of your file", "`export KUMITE_USER_CONFIG=<path>`"]),
                ("3", ["In the project file keep only `warn_tokens`", "or delete the file", "A higher `warn_tokens` there has no effect"]),
                ("4", ["A Copilot project install and a Codex install hold a copy of the guard.", "This replaces each file whole", "and merges nothing",
                       "copy your own entries back from there", "If it refuses because of an earlier backup, move that backup away and run it again.",
                       "Then restart running sessions, on every tool."]),
                ("5", ["Check it in that same environment.", "if it prints nothing or an empty line, the variable is not set, empty or not exported", "Add `--model <id>` to see",
                       "A setting of yours shows `user file` beside it. Two others are right too: `env` where one of the three variables sets it, and "
                       "`project file` for a lower `warn_tokens`.", "The command ends with 2 when a file is refused."])):
            with self.subTest(step=number):
                self.assertEqual(missing(steps[number], phrases), [])

    def test_the_check_of_the_last_step_shows_whether_the_steps_before_it_were_done(self):
        # Wrong version: a command that takes the path by hand or drops a line end of it, or no look at what is exported: it passes where the hook gets nothing.
        step = self.steps()["5"]
        look = re.search(r"`(printenv [^`]*)` must print the path of your file", step).group(1)
        command = re.search(r"`python3 (-m guard config [^`]*)`", step).group(1)
        own = json.dumps({"version": 1, "settings": {"warn_tokens": 150000, "block_tokens": 300000}, "models": {"m-1": {"warn_tokens": 120000}}})
        lower = '{"version": 1, "settings": {"warn_tokens": 60000}}'
        unset = r"block_tokens +null +built-in"
        with tempfile.TemporaryDirectory() as tmp:
            project, path = Path(tmp) / "it's a $HOME project", str(Path(tmp) / "own.json")
            (project / ".kumite").mkdir(parents=True)
            Path(path).write_text(own, encoding="utf-8")
            Path(path + "\n").write_text(own.replace("300000", "310000"), encoding="utf-8")      # another file, whose name ends with a line end
            Path(path + ".pair").write_text(own.replace('"warn_tokens": 120000', '"block_tokens": 110000'), encoding="utf-8")      # a block below the warning, for one model
            line = shlex.quote(sys.executable) + " " + command.replace("<name>", "claude-code").replace("<project>", shlex.quote(str(project)))
            for name, before, env, body, after, shown, code, rows in (
                    ("done", "", {"KUMITE_USER_CONFIG": path}, lower, "", path, 0, (r"block_tokens +300000 +user file", r"warn_tokens +60000 +project file")),
                    ("a variable sets the limit", "", {"KUMITE_USER_CONFIG": path, "FILLGUARD_WARN_TOKENS": "70000"}, lower, "", path, 0, (r"warn_tokens +70000 +env",)),
                    ("a model", "", {"KUMITE_USER_CONFIG": path}, None, " --model m-1", path, 0, (r"warn_tokens +120000 +user file: models",)),
                    ("the old project file is still there", "", {"KUMITE_USER_CONFIG": path}, own, "", path, 2, (r"block_tokens +300000 +user file",)),
                    ("a line end in the path", "", {"KUMITE_USER_CONFIG": path + "\n"}, None, "", path + "\n", 0, (r"block_tokens +310000 +user file",)),
                    ("a pair of limits that only --validate finds", "", {"KUMITE_USER_CONFIG": path + ".pair"}, None, "", path + ".pair", 2, ()),
                    ("the variable is empty", "", {"KUMITE_USER_CONFIG": ""}, None, "", "", 0, (unset,)),
                    ("the variable is not set", "", {}, None, "", None, 0, (unset,)),
                    ("set in the shell and not exported", "KUMITE_USER_CONFIG=%s; " % shlex.quote(path), {}, None, "", None, 0, ()),
                    ("no file at the path", "", {"KUMITE_USER_CONFIG": path + ".none"}, None, "", path + ".none", 0, (unset,)),
                    ("a relative path", "", {"KUMITE_USER_CONFIG": "own.json"}, None, "", "own.json", 2, ())):
                with self.subTest(case=name):
                    held = project / ".kumite" / "fillguard.json"
                    if held.exists():
                        held.unlink()
                    if body is not None:
                        held.write_text(body, encoding="utf-8")
                    clean = {k: v for k, v in os.environ.items() if not k.startswith(("FILLGUARD_", "KUMITE_"))}
                    looked, done = (subprocess.run(["sh", "-c", before + run], cwd=str(ROOT), env=dict(clean, **env), stdout=subprocess.PIPE,
                                                   stderr=subprocess.PIPE, universal_newlines=True) for run in (look, line + after))
                    self.assertEqual(looked.stdout, "" if shown is None else shown + "\n")
                    self.assertEqual(done.returncode, code, done.stderr)
                    for row in rows:
                        self.assertRegex(done.stdout, row)

    def test_the_install_commands_of_step_4_run_and_keep_the_old_file(self):
        # Wrong version: a command without --harness, or the Copilot one without --target. Each runs with a temporary folder as current folder, HOME and Codex home: a lost --target writes there.
        commands = re.findall(r"`python3 install\.py ([^`]*)`", self.steps()["4"])
        self.assertEqual(len(commands), 2)
        self.assertIn("--target <project>", commands[0])
        for command, own in zip(commands, (".github/copilot-instructions.md", "hooks.json")):
            with self.subTest(command=command), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / own).parent.mkdir(parents=True, exist_ok=True)
                (Path(tmp) / own).write_text("mine", encoding="utf-8")
                args = [sys.executable, str(ROOT / "install.py")] + [a.replace("<project>", tmp) for a in command.split(" ")]
                done = subprocess.run(args, cwd=tmp, env=dict(os.environ, HOME=tmp, CODEX_HOME=tmp), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
                self.assertEqual(done.returncode, 0, done.stdout)
                self.assertNotEqual((Path(tmp) / own).read_text(encoding="utf-8"), "mine")
                self.assertEqual((Path(tmp) / (own + ".kumite-bak")).read_text(encoding="utf-8"), "mine")

    def test_the_entry_names_the_three_issues_that_it_covers_and_no_other(self):
        # Wrong version: (#7), which asks for a step in the kit; only a tool for it is there.
        self.assertEqual(sorted(set(re.findall(r"#\d+", latest()))), ["#10", "#8", "#9"])

    def test_the_tools_that_no_skill_calls_are_named_so(self):
        # Wrong version: a list that holds a tool a skill calls, or lets the reader think that a skill runs them.
        kit = "".join(p.read_text(encoding="utf-8") for p in sorted((ROOT / "kit").rglob("*.md")))
        self.assertIn("tools/save_answer.py", kit)
        for tool in ("repo_word.py", "describe.py", "evidence_table.py"):
            with self.subTest(tool=tool):
                self.assertNotIn(tool, kit)
                self.assertIn("tools/" + tool, latest().split("no skill calls them", 1)[1])
                self.assertIn("tools/" + tool, reference_section("What a lead can do").split("no skill calls them", 1)[1])
                self.assertIn("tools/" + tool, flat("docs/not-verified.md"))

    def test_nothing_that_is_not_in_this_version_is_named(self):
        # Wrong version: the pull-request checker, or a Windows job of the CI, in the text of 0.1.11.
        for rel in ("README.md", "docs/reference.md", "docs/not-verified.md"):
            self.assertNotIn("pr_check", flat(rel))
        self.assertNotIn("pr_check", latest())
        # Wrong version: "CI runs the tests with Python 3.9, 3.13 and 3.14, also on Windows."
        self.assertIn("Windows is still not supported and not tested.", latest())
        self.assertEqual([latest().count("Windows"), reference_section("What you need").count("Windows"), flat("docs/not-verified.md").count("Windows")], [1, 1, 0])
        self.assertEqual(re.findall(r"runs-on: (\S+)", (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")), ["ubuntu-24.04"])
        self.assertIn("Windows is not supported and not tested.", reference_section("What you need"))
        for text in (latest(), flat("docs/not-verified.md")):
            self.assertIn("No comparison of kumite with a plain session was made for this version.", text)

    def test_the_route_picture_and_its_alt_text_start_with_does_it_fit(self):
        # Wrong version: a picture in which every task gets a worktree.
        for text in (described("docs/images/route.svg"), alt_of("route.svg")):
            self.assertIn("first decides whether the work fits. If it does not, one line says that kumite steps aside.", text)
        self.assertIn("Does the work fit? If not, one line says that kumite steps aside.", visible("docs/images/route.svg"))

    def test_the_route_picture_promises_a_review_on_the_routes_only(self):
        # Wrong version: "Every change is reviewed", false for work that stepped aside.
        for text in (described("docs/images/route.svg"), alt_of("route.svg"), visible("docs/images/route.svg")):
            self.assertIn("On every route each change is reviewed, ", text)
            self.assertNotIn("Every change is reviewed", text)

    def test_each_version_says_what_was_compared_with_a_plain_session(self):
        # Wrong version: the sentence of an old version changed after the test of 0.1.15, or that test named without its limit.
        parts = {part.split("\n", 1)[0]: " ".join(part.split()) for part in (ROOT / "docs/not-verified.md").read_text(encoding="utf-8").split("\n### New in ")[1:]}
        for version in ("0.1.11", "0.1.13"):
            self.assertIn("No comparison of kumite with a plain session was made for this version.", parts[version])
        self.assertIn("One test of 6 small tasks compared kumite 0.1.15 with a plain session; its numbers and limits are in `docs/small-jobs.md`. "
                      "Nothing was shown for large or risky work.", parts["0.1.15"])
        self.assertIn("No live run of the small-job way is recorded. It holds by instruction; no tool checks it.", parts.get("0.1.16", ""))

    def test_the_fourth_reason_to_block_stands_in_the_readme(self):
        self.assertIn("or for a review that nobody gave", reference_section("Rounds, repeated findings and accepted residuals"))


class NewestEntryTests(unittest.TestCase):
    def test_the_word_count_of_the_newest_entry_is_the_count_of_the_kit(self):
        kit = kit_without_walkthrough()
        self.assertIn("hold {:,} words".format(sum(len(p.read_text(encoding="utf-8").split()) for p in kit)), newest())

    def test_an_entry_that_is_not_released_yet_is_the_newest_one(self):
        # Wrong versions: the count of the last release is compared with a later text; a heading in other words hides the release.
        old = "## [0.1.13] - 2026-12-26 - b "
        self.assertEqual(newest("# C ## 0.1.14 - not released yet - a " + old), "0.1.14 - not released yet - a ")
        self.assertEqual(newest("# C ## [0.1.14] - 2026-12-28 - a " + old), "[0.1.14] - 2026-12-28 - a ")
        self.assertEqual(newest("# C ## 0.1.14 - soon - a " + old), "[0.1.13] - 2026-12-26 - b ")


class CommandLineSideFixTests(unittest.TestCase):
    def test_the_entry_of_the_fix_and_the_skill_name_the_same_settings_beside_the_same_cli(self):
        # Wrong version: a setting given to the other CLI, or a CLI without them that "is used for these roles".
        entry = [e for e in flat("CHANGELOG.md").split("## [") if "reviewers and arbiters started from the command line" in e]
        self.assertEqual(len(entry), 1)
        self.assertEqual(missing(flat("kit/skills/spar.md"), [
            '`claude -p`, on both rungs, with the variable `CLAUDE_CODE_DISABLE_ATTACHMENTS=1` and `--setting-sources ""`; '
            "`codex exec` with `--ignore-user-config` and `-c project_doc_max_bytes=0`"]), [])
        self.assertEqual(missing(entry[0], [
            'For `claude -p` they are the environment variable `CLAUDE_CODE_DISABLE_ATTACHMENTS=1`, set for that command, and `--setting-sources ""`; '
            "for `codex exec` they are `--ignore-user-config` and `-c project_doc_max_bytes=0`.",
            "A CLI that refuses one of them, or any other CLI, is not used for these roles."]), [])


if __name__ == "__main__":
    unittest.main()
