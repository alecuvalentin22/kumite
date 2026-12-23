"""Content rules for kit/skills/*.md and kit/agents/*.md.

Each rule is a pure function: it takes the text and returns a list of problems.
An empty list means the text passes. Files are found by glob at run time, so a
new skill is covered without editing this file.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAX_LINES = 90
LINE_LIMITS = {"oversee.md": 110}     # the one skill whose cap is raised; every other skill keeps 90
NOT_VERIFIED = "## Not verified"
# Built from parts so this file does not hold the literal home-path strings.
HOME_PREFIXES = ("/" + "Users" + "/", "/" + "home" + "/")


def check_length(text, limit=MAX_LINES):
    count = len(text.splitlines())
    if count > limit:
        return [f"{count} lines, limit is {limit}"]
    return []


def check_title(text):
    lines = text.splitlines()
    if not lines or not lines[0].startswith("# ") or not lines[0][2:].strip():
        return ['first line is not a "# " title']
    return []


def _headings(text):
    """Return "## " headings outside code; a heading has at most 3 leading spaces.

    A fence opens on 3 or more backticks or tildes and closes only on a line of
    the same character at least as long. A line indented 4 or more spaces is code.
    """
    headings, fence = [], None
    for ln in text.splitlines():
        indent = len(ln) - len(ln.lstrip(" "))
        s = ln.strip()
        if fence:
            if indent < 4 and s and set(s) == {fence[0]} and len(s) >= len(fence):
                fence = None
            continue
        if indent >= 4:
            continue
        if s[:3] in ("```", "~~~"):
            fence = s[: len(s) - len(s.lstrip(s[0]))]
            continue
        if s.startswith("## "):
            headings.append(s)
    return headings


def check_not_verified_last(text):
    headings = _headings(text)
    if NOT_VERIFIED not in headings:
        return [f'no "{NOT_VERIFIED}" section']
    if headings[-1] != NOT_VERIFIED:
        return [f'"{NOT_VERIFIED}" is not the last "## " heading (last is "{headings[-1]}")']
    return []


def check_no_tabs(text):
    return [f"tab character on line {n}" for n, ln in enumerate(text.splitlines(), 1) if "\t" in ln]


def check_no_home_path(text):
    problems = []
    for n, ln in enumerate(text.splitlines(), 1):
        for prefix in HOME_PREFIXES:
            if prefix in ln:
                problems.append(f"absolute home path on line {n}")
                break
    return problems


SKILL_RULES = (
    check_length,
    check_title,
    check_not_verified_last,
    check_no_tabs,
    check_no_home_path,
)
AGENT_RULES = (check_length,)

GOOD = "# Title\n\nBody line.\n\n## Not for\n\nNothing.\n\n## Not verified\n\nNothing.\n"


class RuleTests(unittest.TestCase):
    def test_good_text_passes_every_rule(self):
        for rule in SKILL_RULES:
            with self.subTest(rule=rule.__name__):
                self.assertEqual(rule(GOOD), [])

    def test_length_fails_on_long_text(self):
        self.assertEqual(MAX_LINES, 90)
        self.assertTrue(check_length("line\n" * 91))
        self.assertEqual(check_length("line\n" * 90), [])

    def test_title_fails_without_title(self):
        self.assertTrue(check_title("Body\n## Not verified\n"))
        self.assertTrue(check_title("#Title\n"))
        self.assertTrue(check_title(""))
        self.assertTrue(check_title("# \n"))
        self.assertTrue(check_title("#   \nBody\n"))

    def test_not_verified_fails_when_missing(self):
        self.assertTrue(check_not_verified_last("# T\n\n## Not for\n\nx\n"))

    def test_not_verified_fails_when_not_last(self):
        self.assertTrue(check_not_verified_last("# T\n\n## Not verified\n\nx\n\n## Not for\n\ny\n"))
        self.assertTrue(check_not_verified_last("# T\n\n## Not verified\n\nx\n\n  ## Not for\n\ny\n"))

    def test_not_verified_in_fence_does_not_count(self):
        self.assertTrue(check_not_verified_last("# T\n\n```\n## Not verified\n```\n"))
        self.assertTrue(check_not_verified_last("# T\n\n## Not verified\n\n~~~\n## Not verified\n~~~\n\n## Not for\n"))

    def test_heading_in_fence_is_ignored(self):
        self.assertEqual(check_not_verified_last("# T\n\n## Not verified\n\n```\n## Goal\n```\n"), [])

    def test_shorter_fence_does_not_close_longer_one(self):
        self.assertEqual(check_not_verified_last("# T\n\n````\n```\n## Goal\n````\n\n## Not verified\n"), [])

    def test_heading_in_indented_code_does_not_count(self):
        self.assertTrue(check_not_verified_last("# T\n\n## Not for\n\n    ## Not verified\n"))

    def test_tabs_fail(self):
        self.assertTrue(check_no_tabs("# T\n\tindented\n"))

    def test_home_path_fails(self):
        for top in ("Users", "home"):
            with self.subTest(top=top):
                self.assertTrue(check_no_home_path("# T\nsee /" + top + "/name/file\n"))


def _files(sub):
    return sorted((ROOT / "kit" / sub).glob("*.md"))


class KitFileTests(unittest.TestCase):
    def test_files_are_found(self):
        self.assertTrue(_files("skills"))
        self.assertTrue(_files("agents"))

    def test_skills(self):
        for path in _files("skills"):
            text = path.read_text(encoding="utf-8")
            for rule in SKILL_RULES:
                with self.subTest(file=path.name, rule=rule.__name__):
                    if rule is check_length:
                        self.assertEqual(rule(text, LINE_LIMITS.get(path.name, MAX_LINES)), [])
                    else:
                        self.assertEqual(rule(text), [])

    def test_only_oversee_has_a_raised_line_cap(self):
        self.assertEqual(LINE_LIMITS, {"oversee.md": 110})
        self.assertEqual(MAX_LINES, 90)
        text = (ROOT / "kit" / "skills" / "oversee.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(text.splitlines()), 110)

    def test_agents(self):
        for path in _files("agents"):
            text = path.read_text(encoding="utf-8")
            for rule in AGENT_RULES:
                with self.subTest(file=path.name, rule=rule.__name__):
                    self.assertEqual(rule(text), [])


def section(text, heading):
    """Return the text under a heading, up to the next heading of the same or higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    lines = text.splitlines()
    out = []
    inside = False
    for line in lines:
        if not inside:
            if line.strip() == heading:
                inside = True
            continue
        stripped = line.lstrip("#")
        hashes = len(line) - len(stripped)
        if 0 < hashes <= level and stripped.startswith(" "):
            break
        out.append(line)
    return "\n".join(out)


def missing_phrases(text, phrases):
    return [f"missing: {p}" for p in phrases if p not in text]


HAND_BACK = "### Hand-back"
WHILE_RUNNING = "## While units run"


class HandBackRuleTests(unittest.TestCase):
    def sections(self):
        handover = (ROOT / "kit" / "skills" / "handover.md").read_text(encoding="utf-8")
        conduct = (ROOT / "kit" / "skills" / "conduct.md").read_text(encoding="utf-8")
        return section(handover, HAND_BACK), section(conduct, WHILE_RUNNING)

    def test_stop_rule_is_in_both_sections(self):
        hand_back, running = self.sections()
        both = ["stops the old lead's task", "next lead is running", "sends the old lead nothing"]
        self.assertEqual(missing_phrases(hand_back, both), [])
        self.assertEqual(missing_phrases(running, both), [])
        only = ["old lead stopped <n>:", "stop failed <n>:", "write nothing"]
        self.assertEqual(missing_phrases(hand_back, only), [])

    def test_file_only_rule_is_in_both_sections(self):
        hand_back, running = self.sections()
        self.assertEqual(missing_phrases(hand_back, ["report by file only"]), [])
        self.assertEqual(missing_phrases(running, ["report by file only"]), [])
        only = ["no file", "test -s", "writes no result file"]
        self.assertEqual(missing_phrases(hand_back, only), [])

    def test_stop_waits_for_tasks(self):
        hand_back, running = self.sections()
        self.assertEqual(missing_phrases(hand_back, ["also interrupts"]), [])
        running_has = ["also interrupts", "only after those agents have ended", "or at once if it cannot wait"]
        self.assertEqual(missing_phrases(running, running_has), [])
        only = [
            "only after every task the marker lists has ended",
            "or its task shows ended",
            "It stops none of those tasks itself",
            "The wait has no time limit",
            "again after it",
            "with `stopped`",
            "`finished before the stop`",
            "`interrupted`",
            "`running`",
            "`unknown before, ended after`",
            "`unknown before, running after`",
            "`running before, unknown after`",
            "`unknown before and after`",
        ]
        self.assertEqual(missing_phrases(hand_back, only), [])

    def test_resume_rule_is_in_both_sections(self):
        hand_back, running = self.sections()
        both = [
            "by its id",
            "ended before its final answer",
            "not only its result file",
            "before the scan",
            "at once resumes",
            "reads its state again",
        ]
        self.assertEqual(missing_phrases(hand_back, both), [])
        self.assertEqual(missing_phrases(running, both), [])
        only = [
            "goes through every stop line of this marker",
            "from the harness or the end of its transcript",
            "never sends anything to the old lead's id",
            "no `resumed <id>` entry citing that line's count closes yet",
            "shows an ordinary failure",
            "started again under a fresh tag or run number",
            "is still open",
            "`resumed <id>: running`",
            "the ladder applies",
            "A resume is not a start",
            "A CLI wrapper is never resumed",
            "A CLI wrapper shown `running` keeps its wait",
            "whatever the read after shows",
            "`unknown before, ended after`) and that has no `.exit` older than that line's time, is a run that ended with no result",
            "it does not poll",
        ]
        self.assertEqual(missing_phrases(hand_back, only), [])

    def test_no_file_result_is_an_exception(self):
        hand_back, running = self.sections()
        handover = (ROOT / "kit" / "skills" / "handover.md").read_text(encoding="utf-8")
        focus = section(handover, "## Focus folder")
        phrase = "or, for a `no file` agent, from the agent itself or the end of its transcript"
        self.assertEqual(missing_phrases(focus, [phrase]), [])
        hand_back_has = ["the one exception is a `no file` agent", "takes that answer from the end of its transcript"]
        self.assertEqual(missing_phrases(hand_back, hand_back_has), [])
        self.assertEqual(missing_phrases(running, ["the one exception: a `no file` agent"]), [])

    def test_old_stop_text_is_gone(self):
        hand_back, _ = self.sections()
        handover = (ROOT / "kit" / "skills" / "handover.md").read_text(encoding="utf-8")
        not_verified = section(handover, NOT_VERIFIED)
        self.assertNotIn("and each `no file` agent (the harness's stop", hand_back)
        self.assertNotIn("is never run again", hand_back)
        self.assertNotIn("shows as running or unknown", hand_back)
        self.assertNotIn("as a mismatch", hand_back)
        self.assertNotIn("also stops its children", not_verified)
        self.assertEqual(missing_phrases(not_verified, ["also interrupted"]), [])

    def test_missing_phrase_is_found(self):
        text = "# T\n\n### Hand-back\n\nthe old lead stops\n\n### Next\n\nother words\n"
        body = section(text, HAND_BACK)
        self.assertIn("old lead", body)
        self.assertNotIn("other words", body)
        self.assertEqual(missing_phrases(body, ["old lead"]), [])
        self.assertEqual(missing_phrases(body, ["other words"]), ["missing: other words"])


def read_kit(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


class IntentLineTests(unittest.TestCase):
    """Key phrases of the intent line rule (conduct.md "Around every action")."""

    def test_conduct_has_the_two_forms_and_the_steps(self):
        text = read_kit("kit/skills/conduct.md")
        body = section(text, "## Around every action")
        phrases = [
            "- Intent: <unit or \"lead\"> | run:",
            "| at: <where> | files:",
            "| stop: <what ends it>",
            "new files:",
            "(intent <n>)",
            "intents/<n>.stamp",
            "closed list",
            "rev-parse HEAD",
            "-cnewer intents/<n>.stamp",
            "undeclared:",
            "Handled: intent <n>",
            "dispatch Intent lists in `files:`",
            "kumite-scratch-",
        ]
        self.assertEqual(missing_phrases(body, phrases), [])

    def test_conduct_has_record_handling(self):
        text = read_kit("kit/skills/conduct.md")
        running = section(text, WHILE_RUNNING)
        phrases = ["intents/<unit>-<run>.md", "mask a copy in the scratch folder", "interrupted:", "no actions", "no record:"]
        self.assertEqual(missing_phrases(running, phrases), [])
        launch = section(text, "## Launch")
        self.assertEqual(missing_phrases(launch, ["dispatch Intent", ".kumite/intents-<unit>-<run>.md", "\"Intent lines\""]), [])

    def test_conduct_not_verified_names_the_limits(self):
        text = read_kit("kit/skills/conduct.md")
        body = section(text, "## Not verified")
        self.assertEqual(missing_phrases(body, ["-cnewer", "`Intent:` line of `next.md`", "`new files:` is true"]), [])

    def test_handover_carries_the_fields(self):
        text = read_kit("kit/skills/handover.md")
        phrases = [
            "- Intent:",
            "Intent: <n> <the text of the latest \"- Intent:\" field>",
            "Scratch: <path> (<repo path>, <branch>)",
            "Result: unknown (found, not reviewed)",
            "`intents/`",
        ]
        self.assertEqual(missing_phrases(text, phrases), [])
        hand_back = section(text, HAND_BACK)
        phrases = ["run: write HANDED-BACK", "Result: handed back", "The rename is an action"]
        self.assertEqual(missing_phrases(hand_back, phrases), [])

    def test_lane_and_start_text(self):
        quick = read_kit("kit/skills/quick-lane.md")
        phrases = ["the base sha and the path of the agent's record", ".kumite/lane/<branch>/", "under an Intent that names that sha"]
        self.assertEqual(missing_phrases(quick, phrases), [])
        kumite = read_kit("kit/skills/kumite.md")
        self.assertEqual(missing_phrases(kumite, ["`start.md`", "`start.stamp`", "- Copied from: start.md"]), [])
        self.assertNotIn("or the merger it starts", kumite)
        self.assertNotIn("or the merger it starts", read_kit("kit/skills/integrate.md"))

    def test_agent_briefs_carry_the_intent_lines(self):
        for name in ("spar", "arbiter"):
            with self.subTest(skill=name):
                text = read_kit(f"kit/skills/{name}.md")
                self.assertIn("after-run compare", text)
                self.assertIn("\"Intent lines\" section of `kit/agents/implementer.md`", text)
        self.assertIn("\"Intent lines\" section", read_kit("kit/skills/integrate.md"))
        implementer = read_kit("kit/agents/implementer.md")
        phrases = ["the files named in your brief and the intent record it names", "## Intent lines", "I<k> | run:", "R<k> |", "undeclared:"]
        self.assertEqual(missing_phrases(implementer, phrases), [])
        self.assertLess(implementer.index("## Intent lines"), implementer.index("## Report"))
        self.assertIn("You take no action", read_kit("kit/agents/reviewer.md"))

    def test_examples_show_the_fields(self):
        log = read_kit("examples/focus/log.md")
        self.assertEqual(missing_phrases(log, ["- Intent:", "new files:", "(intent <n>)"]), [])
        self.assertEqual(missing_phrases(read_kit("examples/focus/next.md"), ["Intent: <n>", "Scratch: <path>"]), [])
        brief = read_kit("examples/lane-brief.md")
        self.assertEqual(missing_phrases(brief, ["Base sha:", "Intent record:"]), [])
        self.assertLess(brief.index("Intent record:"), brief.index("Do not edit any other file."))


class R019TextTests(unittest.TestCase):
    def test_checker_rule_is_in_reviewer_and_split(self):
        reviewer = section(read_kit("kit/agents/reviewer.md"), "## Checkers")
        phrases = ["Every error counts as unsafe", "No call hides an error", "Sweep the class, not one case"]
        self.assertEqual(missing_phrases(reviewer, phrases), [])
        self.assertIn("every error counts as unsafe", read_kit("kit/skills/split.md"))
        self.assertIn("You take no action", read_kit("kit/agents/reviewer.md"))

    def test_hand_back_lists_processes(self):
        hand_back = section(read_kit("kit/skills/handover.md"), HAND_BACK)
        phrases = ["each OS process", "other than a listed agent's wrapper", "processes: none",
                   "a listed process has exited", "runs it from its own shell",
                   "waits for each of its runners to end", "any stop line for that marker does not show",
                   "is no result",
                   "and `ps -p <pid>` for each listed process, just before the stop"]
        self.assertEqual(missing_phrases(hand_back, phrases), [])
        running = section(read_kit("kit/skills/conduct.md"), WHILE_RUNNING)
        self.assertEqual(missing_phrases(running, ["each OS process", "not an agent's wrapper", "those processes have exited"]), [])
        self.assertIn("resumes by its id each agent that a stop line shows cut off", running)
        self.assertNotIn("reads the state of each one", running)
        self.assertNotIn("comes before the `blocked` rule", hand_back)

    def test_report_cites_the_commit(self):
        body = section(read_kit("kit/skills/conduct.md"), "## Questions for the owner")
        phrases = ["Before you report a unit as merged or as not started", "the target and the default branch",
                   "cite both tip shas", "for every sha", "not only the newest", "not only its subject",
                   "`log.md` has for the unit", "git log --name-only", "git show --stat", "as `unknown`",
                   "means the unit is not unstarted, even with no commit"]
        self.assertEqual(missing_phrases(body, phrases), [])
        self.assertNotIn("git show <sha>", body)

    def test_spar_forbids_exported_home(self):
        steps = section(read_kit("kit/skills/spar.md"), "## Steps")
        self.assertEqual(missing_phrases(steps, ["Never `export` a temporary `HOME`", "HOME=<dir> <command>"]), [])

    def test_runner_waits_for_its_background_steps(self):
        launch = section(read_kit("kit/skills/conduct.md"), "## Launch")
        phrases = ["has ended and you have read its result", "its own output file", "PARTIAL"]
        self.assertEqual(missing_phrases(launch, phrases), [])
        self.assertIn("\"Intent lines\"", launch)
        running = section(read_kit("kit/skills/conduct.md"), WHILE_RUNNING)
        phrases = ["is not its result", "the unit stays `running`", "keeps its slot", "each step's own output file"]
        self.assertEqual(missing_phrases(running, phrases), [])
        for dropped in (".exit` is there", "meets no wait"):
            self.assertNotIn(dropped, launch + running)


if __name__ == "__main__":
    unittest.main()
