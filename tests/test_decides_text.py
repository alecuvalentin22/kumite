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
SKILLS = ROOT / "kit" / "skills"
LINE = 'Decides: "you decide the rounds and the design, ask me about money" | 2026-12-26 | main session'
# What the line can never hand over, each part as the one list names it.
NEVER = ("goal and scope", "spend", "caps on tokens, money or time", "acceptance", "`accepted-residual`",
         "a merge with a blocker or important finding open", "a push", "a merge into another branch",
         "anything that leaves the machine", "credentials", "permissions", "the `approved` mark",
         "removing what others made", "the line itself")
# The files that the scans must find: one that shows fewer fails instead of passing on less text.
SKILL_COUNT, AGENT_COUNT, TOOL_COUNT, DOC_COUNT = 12, 3, 18, 12
COPY_AT = 3                 # this many of the limits in one other section are a second list; today the most is 2
CAN = ("rounds", "readings", "gates", "counts", "design", "order", "splitting", "retries")


def skill(name):
    return (SKILLS / (name + ".md")).read_text(encoding="utf-8")


def listing(folder, ending, count):
    """The COUNT files of FOLDER with ENDING. os.listdir raises on a folder that cannot be read; Path.glob on Python 3.9 shows it empty."""
    found = [Path(folder) / name for name in sorted(os.listdir(str(folder))) if name.endswith(ending)]
    if len(found) != count:
        raise AssertionError("%s holds %d %s files, expected %d" % (folder, len(found), ending, count))
    return found


def kit_texts():
    return {p.name: p.read_text(encoding="utf-8")
            for p in listing(SKILLS, ".md", SKILL_COUNT) + listing(ROOT / "kit" / "agents", ".md", AGENT_COUNT)}


def second_lists(name, text):
    """The sections of the kit file NAME that hold COPY_AT or more of the limits in the limits' own words. Only the one original is left out:
    one line of handover.md, "Focus folder". A copy in wholly other words is not found."""
    found = []
    for section in re.split(r"^#+ ", text, flags=re.M):
        heading = (section.splitlines() or [""])[0]
        if (name, heading) == ("handover.md", "Focus folder"):
            section = re.sub(r"^- \*\*Never covered;.*$", "", section, count=1, flags=re.M)
        if sum(n in section.lower() for n in NEVER) >= COPY_AT:
            found.append(heading)
    return found


def tool_names():
    """The names of the tools: the files of tools/ without `.py`, and the names that docs/parts.md gives the parts with a file there."""
    names = [p.stem for p in listing(ROOT / "tools", ".py", TOOL_COUNT)]
    for row in (ROOT / "docs" / "parts.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in row.split("|")]
        if len(cells) > 4 and "`tools/" in row and not cells[1].startswith(("Skill:", "Agent:")):
            names.append(cells[1])
    return names


def paragraphs(text):
    """The paragraphs of TEXT, each on one line. A blank line, a list item, a heading or a table row starts a new one."""
    return [" ".join(p.split()) for p in re.split(r"\n(?=\s*(?:\n|[-*] |\d+\. |#|\|))", text) if p.strip()]


def tool_claims(text):
    """The sentences of TEXT that name both the line and a tool, whatever they say of it, but for the true one, `No tool checks it.`
    A word search: a tool is found by the word tool, script, guard or doctor, by `.py`, or by a name of tool_names(), not by another name.
    A claim that does not name `Decides` or "Who decides" in its own sentence is found only in the bullets on the line itself, where
    every sentence counts as naming it."""
    tool = re.compile(r"\b(?:tools?|scripts?|guard|doctor|%s)\b|\.py\b" % "|".join(
        r"[-_\s]".join(re.escape(w) for w in re.split(r"[-_\s]", n)) for n in tool_names()), re.I)
    found = []
    for line in paragraphs(text):
        own = line.startswith(("- **Who decides.**", "- **Never covered;", "- **Before each question to the owner**"))
        for sentence in re.split(r"(?<=[.!?])\s+", line):
            if (own or re.search(r"\bDecides\b|Who decides", sentence)) and sentence != "No tool checks it." and tool.search(sentence):
                found.append(sentence)
    return found


def part(text, heading):
    """The text under a `## ` heading, up to the next heading of any level."""
    return re.split(r"^#+ ", text.split("\n" + heading + "\n", 1)[1], maxsplit=1, flags=re.M)[0]


def one(text, start):
    """The one line of TEXT that starts with START."""
    found = [line for line in text.splitlines() if line.startswith(start)]
    if len(found) != 1:
        raise AssertionError("%d lines start with %r" % (len(found), start))
    return found[0]


def focus(start):
    return one(part(skill("handover"), "## Focus folder"), start)


class WhoDecidesTests(unittest.TestCase):
    def test_the_charter_holds_the_owners_words_the_date_and_who_decides(self):
        self.assertIn("any line `Decides:`", focus("- `charter.md`:"))
        line = focus("- **Who decides.**")
        self.assertIn('one line `Decides: "<the owner\'s words, verbatim>" | <YYYY-MM-DD> | <who decides>`.', line)
        self.assertIn("Only the owner's own recorded words make or change it.", line)
        self.assertIn("With no line all stays as the other skills say: what they leave to the lead, what goes to the owner.", line)
        # Wrong version: with no line the owner decides all, so also the rounds and the splitting that other skills leave to the lead.
        self.assertNotIn("No line: the owner decides", line)

    def test_what_can_be_handed_over(self):
        line = focus("- **Who decides.**")
        found = re.search(r"It can hand over ([^.]*), also where the owner had set that limit before\.", line)
        self.assertIsNotNone(found, line)
        self.assertEqual(tuple(found.group(1).split(", ")), CAN)

    def test_what_is_never_covered_is_one_list(self):
        head = "- **Never covered; the owner's also with no line:** "
        line = focus(head)
        parts = re.split(r"[;,] (?:and )?", line[len(head):].split(". ", 1)[0].replace("tokens, money", "tokens# money"))
        self.assertEqual(tuple(p.replace("#", ",") for p in parts), NEVER)
        for name, text in kit_texts().items():
            with self.subTest(file=name):
                self.assertEqual(second_lists(name, text), [])
                self.assertNotIn("Scope, spend, acceptance", text)       # the second list, which conduct.md had
        # Wrong version: the same list again under another heading.
        copied = "\n## What stays the owner's\n\n" + "\n".join("- " + n.capitalize() for n in NEVER) + "\n"
        self.assertEqual(second_lists("conduct.md", skill("conduct") + copied), ["What stays the owner's"])
        # Wrong versions: the bullet itself, word for word, in another skill and in another section of handover.md.
        for name, heading in (("conduct", "Questions for the owner"), ("handover", "Hand-back"), ("handover", "When to use")):
            text = re.sub(r"^(#+ %s\n)" % heading, lambda m: m.group(1) + "\n" + line + "\n", skill(name), flags=re.M)
            self.assertEqual(second_lists(name + ".md", text), [heading])

    def test_an_agora_decision_still_needs_the_owner(self):
        line = focus("- **Never covered;")
        self.assertTrue(line.endswith("the line itself. What the named one decides is logged, not posted as an open decision; where a step needs "
                                      "an Agora decision in state `decided`, only the owner's answer gives it, not the line."), line)

    def test_it_is_read_before_each_question(self):
        line = focus("- **Before each question to the owner**")
        for words in ("**Before each question to the owner** read `Decides:`.",
                      "Who it names decides and logs what it covers",
                      "counts in every skill as the owner's decision, but closes no finding",
                      "Coverage unclear: decide and log when it can be undone, else ask once.",
                      "Ask a question once, again only when a named fact changed."):
            self.assertIn(words, line)

    def test_a_question_already_sent_is_not_sent_again_with_a_later_one(self):
        line = one(part(skill("conduct"), "## Questions for the owner"), "- Keep the other units moving.")
        self.assertIn("Send the open questions not yet sent, or whose named fact changed, together in one message", line)

    def test_the_skills_that_send_questions_point_to_it(self):
        self.assertIn("Before each question read the charter's `Decides:` line (`handover.md`, \"Who decides\", lists its limits).",
                      one(part(skill("conduct"), "## Questions for the owner"), "- Decide routine choices"))
        self.assertIn("first read any `Decides:` line (`handover.md`, \"Who decides\").",
                      one(part(skill("kumite"), "## Questions"), "Ask only when"))
        self.assertIn("When to ask: `conduct.md`, \"Questions for the owner\".", part(skill("oversee"), "## Questions"))

    def test_facts_only_the_owner_knows_are_asked(self):
        self.assertIn("Ask the owner for facts only they know.", one(part(skill("kumite"), "## Steps"), "2. **Check the facts.**"))


class RulesThatStayTests(unittest.TestCase):
    def test_the_rules_that_made_room_for_the_line_still_stand(self):
        # Wrong version: each of these cut, as the first form of this change did.
        text = skill("handover")
        for rule in ("<what is undecided or unknown; \"none\" if empty>", "(a charter older than 0.1.9 gets it)",
                     "one writer gives every number, also to what others append without one.",
                     "With a focus folder too, the template holds the session note; its Goal names the charter path."):
            with self.subTest(rule=rule):
                self.assertEqual(text.count(rule), 1)


class NoToolReadsTheLineTests(unittest.TestCase):
    def test_the_text_says_so_and_it_is_true(self):
        self.assertIn("No tool checks it.", focus("- **Who decides.**"))
        for tool in listing(ROOT / "tools", ".py", TOOL_COUNT):
            self.assertNotIn("Decides:", tool.read_text(encoding="utf-8"), tool.name)

    def test_no_text_says_that_a_tool_checks_the_line(self):
        texts = dict(kit_texts(), **{"docs/" + p.name: p.read_text(encoding="utf-8") for p in listing(ROOT / "docs", ".md", DOC_COUNT)})
        for name, text in texts.items():
            with self.subTest(file=name):
                self.assertEqual(tool_claims(text), [])
        # Wrong versions: a claim in another skill, and one in the bullet itself that does not name the line.
        for claim in ("focus_check.py checks the Decides: line.", "The doctor reads each `Decides:` line."):
            self.assertEqual(tool_claims(skill("budget") + "\n- Costs. " + claim + "\n"), [claim])
        # Wrong versions: a claim wrapped over a line break, and one by the name that docs/parts.md gives a tool.
        self.assertIn("Focus check", tool_names())
        self.assertEqual(tool_claims("- Costs. focus_check.py checks the\n  `Decides:` line.\n"), ["focus_check.py checks the `Decides:` line."])
        self.assertEqual(tool_claims("Focus check verifies the `Decides:` line.\n"), ["Focus check verifies the `Decides:` line."])
        self.assertEqual(tool_claims(skill("handover").replace("No tool checks it.", "No tool checks it. `focus_doctor.py` checks its date.")),
                         ["`focus_doctor.py` checks its date."])

    def test_a_scan_that_finds_fewer_files_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "a.md").write_text("# A\n", encoding="utf-8")
            self.assertEqual([p.name for p in listing(tmp, ".md", 1)], ["a.md"])
            with self.assertRaises(AssertionError):
                listing(tmp, ".md", 2)
            with self.assertRaises(OSError):
                listing(Path(tmp) / "gone", ".md", 0)

    def run_tools(self, charter):
        """Exit code and output of the three tools on a small portfolio whose one charter is CHARTER."""
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve() / "focus" / "a"
            (folder / "intents").mkdir(parents=True)
            for name, text in (("charter.md", charter), ("log.md", "# Log: a\n\n1. 2026-12-26 10:00\n\n- Kit: 0.1.12\n- Result: pass - ok\n"),
                               ("next.md", "# Next\n"), ("units.md", "| unit | state |\n|---|---|\n| U1 | planned |\n")):
                (folder / name).write_text(text, encoding="utf-8")
            portfolio = folder.parent.parent / "portfolio.md"
            portfolio.write_text(
                "# Portfolio\n\nleads: 1\nunits: 1\nload: 4\n\n"
                "| feature | focus folder | scope | hand-over | lead | session | cap | budget | reported | state |\n"
                "|---|---|---|---|---|---|---|---|---|---|\n"
                "| a | focus/a | component:demo/a | th_1 | lead-1 | none | 1 | none | none | offered |\n", encoding="utf-8")
            out = {}
            for tool, args in (("focus_doctor", [str(folder), "--harness", "claude-code", "--kit-root", str(ROOT)]),
                               ("focus_check", [str(folder)]), ("oversee_check", ["--portfolio", str(portfolio)])):
                r = subprocess.run([sys.executable, str(ROOT / "tools" / (tool + ".py"))] + args,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
                out[tool] = (r.returncode, (r.stdout + r.stderr).replace(str(folder.parent.parent), "<tmp>"))
            return out

    def test_the_tools_answer_the_same_with_the_line(self):
        head = "# Charter: a\n\nKit: 0.1.7\n"
        limits = "\n## Limits\n\n- Most units running at once: 1\n- Load limit: 4\n- Agora: http://127.0.0.1:8080, demo, main, owner\n"
        plain = self.run_tools(head + limits)
        self.assertEqual(self.run_tools(head + LINE + "\n" + limits), plain)
        self.assertEqual(self.run_tools(head + limits + "- " + LINE + "\n"), plain)
        self.assertEqual(plain["oversee_check"][0], 0, plain)
        # focus_check.py looks only whether charter.md is there, so its answer shows that the folder passes, not that it read the line.
        self.assertEqual(plain["focus_check"], (0, "focus_check: ok\n"))
        self.assertIn("charter.md: older kit 0.1.7", plain["focus_doctor"][1])
        # These two do read the charter: a line that they know changes their answer.
        changed = self.run_tools(head.replace("0.1.7", "x") + limits.replace("once: 1", "once: 2"))
        self.assertNotEqual(changed["oversee_check"], plain["oversee_check"])
        self.assertNotEqual(changed["focus_doctor"], plain["focus_doctor"])


if __name__ == "__main__":
    unittest.main()
