"""The text on gates in integrate.md (step 7) and quick-lane.md ("Accepted residual", "Not verified").

Each rule is a function of a text, so that every test also shows one wrong version that it catches. What the text says of
a tool is compared with the tool.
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
SHA = "ab" * 20

GATE = ("A project's gate script, if any, starts with `python3 <kit>/tools/gate_inputs.py <pins.json>` "
        "(`<kit>`: `budget.md`; form: `<kit>/docs/gate-inputs.md`) and stops unless that exits 0, in a fresh checkout (the pins' `repo`, at their `head`): an untracked file, `.kumite/` too, fails it.")
SPLIT = ("In a split check each planned test file starts and ends exactly once, all on one head; "
         "run them side by side on one machine before spreading over machines.")
SKIPS = ("After the run, count and name the skipped tests: one not on the unit's list of allowed skips, fixed before the "
         "review, holds the merge; with no list, one that the base run does not skip does.")
NO_PROOF = "It does not check that the word names every open finding."
K6_LIMIT = ("K6 (\"Accepted residual\"), when run, looks only for a logged PASS or owner's word on a merge's sha; under `Kit:` 0.1.12 or older it only notes a miss. "
            "Nothing enforces the round rule, the recurring class rule, the rest of the merge gate or "
            "the reviewer's read-only rule.")


def skill(name):
    return (ROOT / "kit" / "skills" / (name + ".md")).read_text(encoding="utf-8")


def line(text, start):
    """The one line that begins with `start`; "" if there is none or more than one."""
    found = [ln for ln in text.splitlines() if ln.startswith(start)]
    return found[0] if len(found) == 1 else ""


def step7(text):
    return line(text, "7. **Run the full check once**")


def residual(text):
    return line(text, "**Accepted residual.**")


def limits(text):
    return text.split("\n## Not verified\n", 1)[-1]


def rare_cases():
    return (ROOT / "docs" / "rare-cases.md").read_text(encoding="utf-8")


def form_rule(text):
    """The rule on the form of the owner's word, in part 4 of docs/rare-cases.md."""
    return line(text.split("\n## Part 4: ", 1)[-1].split("\n## ", 1)[0], "K6 of ")


def owner_form(text):
    """The form of the owner's word that the text gives, as a log line."""
    found = re.findall(r"`(- Accepted residual: [^`]*)`", form_rule(text))
    return found[0] if len(found) == 1 else ""


def filled(form, numbers="P1, P3"):
    for name, value in (("<sha>", SHA), ("<P1, P3>", numbers), ("<YYYY-MM-DD>", "2026-01-02"), ("<words>", "merge it")):
        form = form.replace(name, value)
    return form


def focus_check(word, same_entry=False):
    """Run the tool on a log with an ISSUES review, `word` and a merge of the sha: (exit code, output)."""
    log = ("# Log: f\n\n## 1 - 2026-01-02 10:00\n\n- Commit: %s\n- Reviews: model-a: ISSUES, P1 P2 P3 open\n%s%s\n\n"
           "## 3 - 2026-01-02 12:00\n\n- Intent: U1 | run: git merge --ff-only %s | at: /w@%s | files: none | stop: it ends\n"
           % (SHA, "" if same_entry else "\n## 2 - 2026-01-02 11:00\n\n", word, SHA, SHA))
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "log.md").write_text(log, encoding="utf-8")
        Path(folder, "intents").mkdir()
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "focus_check.py"), folder], capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr


class FullCheckTests(unittest.TestCase):
    """integrate.md, step 7."""

    def caught(self, rule, right, wrong):
        text = skill("integrate")
        self.assertIn(rule, step7(text))
        self.assertEqual(text.count(rule), 1)
        self.assertIn(right, rule)
        self.assertNotIn(rule, step7(text.replace(right, wrong)))
        moved = text.replace(" " + rule, "").replace("8. **A failure**", "8. " + rule + " **A failure**")
        self.assertNotIn(rule, step7(moved))        # the rule in another step

    def test_a_gate_script_starts_with_the_check_of_its_inputs(self):
        # Wrong version: the gate goes on after an exit that is not 0.
        self.caught(GATE, "stops unless that exits 0", "reports what it says")
        # Wrong version: the pins may name another checkout than the one that is tested.
        self.caught(GATE, " (the pins' `repo`, at their `head`)", "")

    def test_each_test_file_of_a_split_check_runs_exactly_once_on_one_head(self):
        # Wrong version: a file that was lost, or that ran twice, is accepted.
        self.caught(SPLIT, "starts and ends exactly once", "starts")

    def test_a_skip_that_nobody_allowed_holds_the_merge(self):
        # Wrong version: the list can be written after the review.
        self.caught(SKIPS, ", fixed before the review,", "")

    def test_what_the_step_says_of_gate_inputs_holds_for_the_tool(self):
        tool = ROOT / "tools" / "gate_inputs.py"
        shown = subprocess.run([sys.executable, str(tool), "--help"], capture_output=True, text=True)
        self.assertEqual(shown.returncode, 0)
        self.assertIn("Usage: gate_inputs.py <pins.json>", shown.stdout)
        self.assertIn("Exit codes: 0 every pin holds.", shown.stdout)
        self.assertIn("## The pins file", (ROOT / "docs" / "gate-inputs.md").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as folder:
            bad = subprocess.run([sys.executable, str(tool), str(Path(folder, "none.json"))], capture_output=True, text=True)
        self.assertNotEqual(bad.returncode, 0)

    def test_the_step_names_one_tool_and_the_limits_say_that_nothing_checks_the_skill(self):
        def tools(text):
            return re.findall(r"[a-z_]+\.py", step7(text))
        text = skill("integrate")
        self.assertEqual(tools(text), ["gate_inputs.py"])
        self.assertNotEqual(tools(text.replace("count and name", "`gate_inputs.py` counts")), ["gate_inputs.py"])
        self.assertIn("Nothing checks this skill", limits(text))


class OwnersWordTests(unittest.TestCase):
    """quick-lane.md, "Accepted residual" and "Not verified", and part 4 of docs/rare-cases.md."""

    def test_the_skill_says_where_the_form_stands(self):
        # Wrong version: the word is quoted in a form of the lead's own, which the tool does not read.
        self.assertIn("The word is quoted in a log entry. Its form: `<kit>/docs/rare-cases.md`, part 4.", residual(skill("quick-lane")))

    def test_the_form_in_the_text_is_the_form_that_the_tool_reads(self):
        form = owner_form(rare_cases())
        code, out = focus_check(filled(form))
        self.assertEqual(code, 0, out)
        # Wrong version: the parts that the old sentence named, in another order.
        code, out = focus_check(filled("- Accepted residual: owner, <YYYY-MM-DD> | findings: <P1, P3> | <sha>: \"<words>\""))
        self.assertEqual(code, 1, out)
        self.assertIn("K6", out)

    def test_the_place_of_the_word_is_the_one_that_the_tool_needs(self):
        place = "only in this form, on one line, in an entry after the review's and before the merge's: `- Accepted"
        text = rare_cases()
        self.assertIn(place, form_rule(text))
        self.assertNotIn(place, form_rule(text.replace("in an entry after the review's", "in the review's entry")))
        word = filled(owner_form(text))
        self.assertEqual(focus_check(word)[0], 0)
        self.assertEqual(focus_check(word, same_entry=True)[0], 1)
        self.assertEqual(focus_check(word.replace(": \"", ":\n  \""))[0], 1)

    def test_the_text_says_that_an_open_finding_can_be_left_out_of_the_word(self):
        text = rare_cases()
        self.assertIn(NO_PROOF, form_rule(text))
        self.assertNotIn(NO_PROOF, form_rule(text.replace("It does not check", "It checks")))
        code, out = focus_check(filled(owner_form(text), "P1"))      # the review left P2 and P3 open too
        self.assertEqual(code, 0, out)

    def test_the_limits_name_what_k6_looks_for_and_what_nothing_enforces(self):
        text = skill("quick-lane")
        self.assertIn(K6_LIMIT, " ".join(limits(text).split()))
        # Wrong version: the old sentence, which says that nothing looks at the merge gate at all.
        self.assertNotIn(K6_LIMIT, limits(text.replace("the rest of the merge gate", "the merge gate")))
        self.assertEqual(focus_check("- Done: nothing")[0], 1)       # neither a PASS nor the owner's word


if __name__ == "__main__":
    unittest.main()
