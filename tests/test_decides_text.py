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
NEVER = ("goal and scope", "caps on tokens, money or time", "`accepted-residual`",
         "a merge with a blocker or important finding open", "a push", "a merge into another branch",
         "anything that leaves the machine", "credentials", "permissions", "the `approved` mark",
         "removing what others made", "the line itself")
CAN = ("rounds", "readings", "gates", "counts", "design", "order", "splitting", "retries")


def skill(name):
    return (SKILLS / (name + ".md")).read_text(encoding="utf-8")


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
        self.assertIn("No line: the owner decides.", line)

    def test_what_can_be_handed_over(self):
        line = focus("- **Who decides.**")
        found = re.search(r"It can hand over ([^.]*), also where the owner had set that limit before\.", line)
        self.assertIsNotNone(found, line)
        self.assertEqual(tuple(found.group(1).split(", ")), CAN)

    def test_what_is_never_covered_is_one_list(self):
        line = focus("- **Never covered:**")
        parts = re.split(r"[;,] (?:and )?", line[len("- **Never covered:** "):].rstrip(".").replace("tokens, money", "tokens# money"))
        self.assertEqual(tuple(p.replace("#", ",") for p in parts), NEVER)
        kit = "\n".join(p.read_text(encoding="utf-8") for p in sorted(SKILLS.glob("*.md")))
        self.assertEqual(kit.count("**Never covered:**"), 1)
        self.assertNotIn("Scope, spend, acceptance", kit)       # the second list, which conduct.md had

    def test_it_is_read_before_each_question(self):
        line = focus("- **Before each question to the owner**")
        for words in ("**Before each question to the owner** read `Decides:`.",
                      "Who it names decides and logs what it covers",
                      "counts in every skill as the owner's decision, but closes no finding",
                      "Coverage unclear: decide and log when it can be undone, else ask once.",
                      "Ask a question once, again only when a named fact changed."):
            self.assertIn(words, line)

    def test_the_skills_that_send_questions_point_to_it(self):
        self.assertIn("Before each question read the charter's `Decides:` line (`handover.md`, \"Who decides\", lists its limits).",
                      one(part(skill("conduct"), "## Questions for the owner"), "- Decide routine choices"))
        self.assertIn("first read any `Decides:` line (`handover.md`, \"Who decides\").",
                      one(part(skill("kumite"), "## Questions"), "Ask only when"))
        self.assertIn("When to ask: `conduct.md`, \"Questions for the owner\".", part(skill("oversee"), "## Questions"))

    def test_facts_only_the_owner_knows_are_asked(self):
        self.assertIn("Ask the owner for facts only they know.", one(part(skill("kumite"), "## Steps"), "2. **Check the facts.**"))


class NoToolReadsTheLineTests(unittest.TestCase):
    def test_the_text_says_so_and_it_is_true(self):
        self.assertIn("No tool checks it.", focus("- **Who decides.**"))
        for tool in sorted((ROOT / "tools").glob("*.py")):
            self.assertNotIn("Decides:", tool.read_text(encoding="utf-8"), tool.name)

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
        self.assertIn("charter.md: older kit 0.1.7", plain["focus_doctor"][1])
        # The runs do read the charter: a line that a tool knows changes its answer.
        changed = self.run_tools(head.replace("0.1.7", "x") + limits.replace("once: 1", "once: 2"))
        self.assertNotEqual(changed["oversee_check"], plain["oversee_check"])
        self.assertNotEqual(changed["focus_doctor"], plain["focus_doctor"])


if __name__ == "__main__":
    unittest.main()
