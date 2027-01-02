"""The texts of the cheaper take-over: parts of the page for recovery only in their case, and the size of the context at four moments.

Each part is compared whole, so a sentence that is taken out, changed or put in fails.
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import hashlib
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = "kit/skills/handover.md"
PAGE = "docs/hand-back.md"
SKILLS = (SKILL, "harnesses/claude-code/composed/skills/handover/SKILL.md", "harnesses/copilot/composed/.github/skills/handover/SKILL.md")


def read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def between(text, first, after):
    """The words between two marks that each stand once or more; the first of each counts."""
    if first not in text or after not in text.partition(first)[2]:
        raise AssertionError("not found: %r ... %r" % (first, after))
    return " ".join(text.partition(first)[2].partition(after)[0].split())


def part(rel, heading):
    """The text under the one heading that matches, up to the next of the same or a higher level; a heading in a fenced block is none."""
    out, level, found, fenced = [], 0, 0, False
    for line in read(rel).split("\n"):
        fenced ^= line.startswith("```")
        marks = 0 if fenced else len(line) - len(line.lstrip("#"))
        if marks and re.fullmatch(heading, line):
            level, found = marks, found + 1
            continue
        if marks and marks <= level:
            level = 0
        if level:
            out.append(line)
    if found != 1:
        raise AssertionError("%s: %d headings %r" % (rel, found, heading))
    return "\n".join(out)


def blocks(text):
    """Each paragraph, bullet and numbered step, whole and on one line."""
    return [" ".join(block.split()) for block in re.split(r"\n\s*\n|\n(?=- |\d+\. )", text) if block.strip()]


# The only changes to the skill since commit 9633950: (now, before). Every other word is as it was.
SKILL_BEFORE = "708d956d973a542ac3778a1dd7c7637466da0290aa0802417df1fba2c16f4bd7"
SKILL_CHANGES = (
    ('the plain lines `Context before first read: <size the harness shows, else "not known">`, `Context after start files: <the same>` and '
     '`Context after settling: <the same>`, each noted at its time, logged after the settling, and in the last entry',
     'the plain line `Context after take-over: <size the harness shows, else "not known">`, and in the last entry'),
    ('When the marker, `next.md` or a line of `check` names an agent or a process, it first reads steps 3, 5 and 7 and "Answer files" in '
     '`<kit>/docs/hand-back.md`. Before its first call of `check` it reads "Before the first call" there; at exit 2 or a line that forbids, also '
     '"What `check` says is left to do".',
     'When the marker or `next.md` names an agent or a process, it first reads steps 3 and 5 in `<kit>/docs/hand-back.md`.'),
    ('what "Answer files" there asks',
     'whether it is no result (exit code 124 or above 128, whatever the file holds: `spar.md`, step 2) or a run of step 6, else open (no `.exit`, no '
     'number in it, or its spellings name two files), saved (only as `check` judges it) or `no valid review` (missing or empty)'),
    ('7. Processes: step 7 there.',
     '7. The output of a process counts only if every stop line of the marker shows it `finished before the stop`; else the step goes back in '
     '`next.md` and starts again once `ps -p <pid>` shows no process.'))
STEP_2 = (
    SKILL_CHANGES[1][0] + ' '
    'A log that does not match a hash was edited: stop and tell the main session. '
    'Same if a `- Group:` entry is visibly cut or names a marker that `log.md` does not cancel. '
    'Else, before its first write, before the rename and before its first start, it calls `<tool> check --marker HANDED-BACK.<n>` for each other marker '
    'that `log.md` does not cancel, with `--task` for each agent listed there, read just then. '
    'If such a call ends with exit 2, or prints a line that begins with `left to do` and says to write or rename nothing, other than '
    '`call check without --marker first`, it does not do that step and tells the main session. '
    'With `--task` for each listed agent at every call of `check`, it settles every reason that `<tool> check` lists: agents first, then lines and files, then the rename. '
    '`check` prints the exact line for each; only such a line, alone on its line in a log entry, settles something. '
    'Its lines from `left to do` on say what comes next, also after `YES`. '
    'It runs `check` again, with `--marker HANDED-BACK.<n>` after the rename, and starts nothing before the second answer is `YES`.')
LOG_LINES = (
    'After a take-over also ' + SKILL_CHANGES[0][0] + ' before the marker `Context at hand-back: <the same>`.')
TEMPLATE = (
    '<what the work is for, in a few lines> ## Done so far <what is finished: files, check results> ## Next step <the one next action, ready to start> '
    '## Open questions <what is undecided or unknown; "none" if empty>')
HEAD = (
    '`kit/skills/handover.md` ("Hand-back", "The next lead") points here from its steps 2 to 7. '
    'This page holds steps 3, 5, 6 and 7 whole, with the same numbers, and of step 4 the part "Answer files". '
    'Steps 1 and 2 and the rest of step 4 stand only in the skill, and "step 4" below means that one. '
    'It is text for people and agents: no tool checks it. '
    'The parts "Name a background run", "Stop a run" and "The size of the context" are for each lead. '
    'The next lead reads "Before the first call" before its first call of `check`, and the other parts only when their case is there: '
    'steps 2 and 6 of the skill name the cases. '
    'The main session reads "Tell the main session" when a line of `check` names it.')
FIRST_CALL = (
    'Each next lead reads this part before its first call of `check`, also when the marker and `next.md` name no agent and no process. '
    '- A state given as `unreadable` is taken as it is, also when the agent could have been read. '
    'Give it only for an agent that cannot be found or read. '
    '- `nothing that check can see` speaks of the correction entry and the rename only. A `recover:` line above it still holds. '
    '- An earlier rename with no Result: no line of `check` shows it. Name it to the owner.')
LATER_PART = (
    'How a state given as `unreadable` is taken, and when to give it: "Before the first call".',
    'What `nothing that check can see` does not speak of: "Before the first call".',
    '- a missing Result of the rename, also one that the gate below held back: name it to the owner;')
CONTEXT = (
    'A new lead notes the size of its context three times at its take-over: before it opens the first file that its brief names, after it has read '
    'all four start files (`charter.md`, `next.md`, and `log.md` and `inbox.md`, each from the line on that the brief of `lead_handover.py brief` names), '
    'and after the settling, when the second answer of `check` is '
    '`YES` after the rename. '
    'It logs these three together, in its first entry after the settling. '
    'The fourth stands in its hand-back, in the last entry before the marker. '
    'Each is a plain line of its own, above the `- Intent:` line: '
    'Context before first read: <size the harness shows, else "not known"> Context after start files: <size the harness shows, else "not known"> Context '
    'after settling: <size the harness shows, else "not known"> Context at hand-back: <size the harness shows, else "not known"> `Context after settling` '
    'takes the place of `Context after take-over`, the name in older logs. '
    'There is no limit for any of them, and no tool checks them.')
CHANGES = (
    'with less to read, and one `check` is faster.** `tools/lead_handover.py check` keeps what it read of the stop lines and the log for the next '
    'marker that it judges in the same call. '
    'Measured on one Mac, on a copy of a real folder with many hand-back markers and a log of 9,713 lines: one call took 0.80 seconds, against 3.17 '
    'before (the middle of five, Python 3.14). '
    'Answers, exit codes and refusals are as before. '
    'The next lead still calls `check` for each marker that the log does not cancel, before its first write, before the rename and before its first start. '
    '- After a hand-back the next lead reads only the short part "Before the first call" of `docs/hand-back.md` to take over, if the marker, '
    '`next.md` and the lines of `check` name no agent and no process, no run ended with no result, and no call of `check` ends with exit 2 or '
    'prints a line that forbids a step. Else it also reads the parts for its case. An agent or a process is named: the two parts "When the '
    'marker, `next.md` or a line of `check` names an agent or a process: read before step 2 goes on", one on agents and one on results. A run '
    'ended with no result: "Before it handles a run that ended with no result". Exit 2 or a line that forbids: "What `check` says is left to do". '
    'Steps 2 and 6 of `handover.md`, "The next lead", name these cases. The main session reads "Tell the main session" when a line of `check` '
    'names it. "Name a background run", "Stop a run" and "The size of the context" are for each lead. '
    'Step 7, on processes, and the part of step 4 on answer files moved to that page, word for word. '
    '- A new lead logs the size of its context before the first read, after the start files and after the settling. '
    '`Context after settling` takes the place of `Context after take-over`, the name in older logs. '
    'There is no limit, and no tool checks it.')
# (the part, what finds the claim there, the whole claim)
NOT_VERIFIED = (
    ('### New in 0.1.16', 'size of the context',
        '- No live run of these rules is recorded, and no tool checks them: the parts of `docs/hand-back.md` that the next lead reads only in their '
        'case, and the size of the context before the first read, after the start files and after the settling.'),
    ('### New in 0.1.14', 'size of the context',
        '- No live run of these rules is recorded, and no tool checks them: the spec read before the code, the promise as a fixed list, the process '
        'group in the log, the stop of a run by its group, and the size of the context after a take-over and at a hand-back.'),
    ('## handover', 'one call of `check` before each step',
        'Each older marker that `log.md` does not cancel costs one call of `check` before each step. In one copied folder with many such markers, a '
        'round of all calls took about 3.5 minutes (124 calls) before the entry of the group and about 16 seconds (37 calls) after it. This was '
        'measured once, on one Mac, with all agents given as ended, and with the tool as it was before 0.1.16, when one call took longer. An agent '
        'that was passed as `no-file` and has ended: with that state given by `--task`, one stop line `running` and no `- Settling:` or `- Settled:` '
        'line on that agent, that stop line alone asks for no settlement and forbids nothing (a file that it wrote can still be named as `- Late '
        'file`).'),
)

# The lines that a person copies, each with its own line end: `between` takes any white space for one space.
CONTEXT_LINES = (
    '\n\n'
    '    Context before first read: <size the harness shows, else "not known">\n'
    '    Context after start files: <size the harness shows, else "not known">\n'
    '    Context after settling: <size the harness shows, else "not known">\n'
    '    Context at hand-back: <size the harness shows, else "not known">\n'
    '\n')


class CheaperTakeOverTests(unittest.TestCase):
    maxDiff = None

    def test_each_sentence_of_the_skill_stands_but_for_the_named_changes(self):
        # Wrong version: any other word of the skill cut, moved or put in.
        text = read(SKILL)
        for now, before in SKILL_CHANGES:
            self.assertEqual(text.count(now), 1, now)
            text = text.replace(now, before)
        self.assertEqual(hashlib.sha256(text.encode("utf-8")).hexdigest(), SKILL_BEFORE)

    def test_step_2_of_the_next_lead_stands_whole(self):
        # Wrong versions: no order to read the part before the first call; a part of the page that is read always, or never.
        for path in SKILLS:
            with self.subTest(path=path):
                self.assertEqual(between(part(path, "### Hand-back"), "\nThe next lead:\n", "\n3. Agents: step 3 there.\n").partition(" 2. ")[2], STEP_2)

    def test_the_log_takes_the_size_of_the_context_at_four_moments(self):
        for path in SKILLS:
            with self.subTest(path=path):
                # Wrong version: the sentence in another part, where nobody who writes the log looks.
                bullet = "".join(block for block in blocks(part(path, "## Focus folder")) if block.startswith("- `log.md`: "))
                self.assertEqual(between(bullet, "the last `Kit:` field counts. ", " One entry per step:"), LOG_LINES)

    def test_the_template_keeps_each_field(self):
        for path in SKILLS:
            with self.subTest(path=path):
                self.assertEqual(between(part(path, "## Template"), "\n## Goal\n", "\n```\n"), TEMPLATE)

    def test_the_page_says_who_reads_it_and_when(self):
        self.assertEqual(between(read(PAGE), "# Hand-back: agents, results and runs with no result\n", "\n## "), HEAD)

    def test_the_rules_for_before_the_first_call_stand_where_step_2_sends_each_lead(self):
        # Wrong version: a rule only in the later part, which a clean take-over does not read.
        self.assertEqual(between(read(PAGE), "\n## Before the first call\n", "\n## What `check` says is left to do\n"), FIRST_CALL)
        later = blocks(part(PAGE, "## What `check` says is left to do"))
        for sentence in LATER_PART:
            self.assertEqual(later.count(sentence), 1, sentence)

    def test_the_page_has_the_four_lines_on_the_context_and_names_the_old_one(self):
        page = read(PAGE)
        self.assertEqual(between(page + "\n<end>", "\n## The size of the context\n", "\n<end>"), CONTEXT)
        self.assertEqual(part(PAGE, "## The size of the context").count(CONTEXT_LINES), 1)      # wrong version: the four lines joined to one

    def test_a_start_of_a_process_looks_for_a_later_lead_first(self):
        # Wrong version: step 7 starts again once the pid is gone, though a later lead ran it already.
        steps = blocks(part(PAGE, "### When .* read before step 2 goes on, results"))
        self.assertEqual([before for before, step in zip(steps, steps[1:]) if step.startswith("7. ")], [
            'Before step 7 starts anything again, read the paragraph "This goes before step 6" below: was it run again by a later lead already? '
            'Then it is not started again.'])

    def test_not_verified_follows(self):
        # Wrong versions: the new limits under an old version, a live run claimed, 3.5 seconds for 3.5 minutes.
        for heading, mark, claim in NOT_VERIFIED:
            with self.subTest(heading):
                self.assertEqual([block for block in blocks(part("docs/not-verified.md", re.escape(heading))) if mark in block], [claim])

    def test_the_changelog_says_it_and_no_more(self):
        self.assertEqual(between(part("CHANGELOG.md", r"## \[?0\.1\.16\b.*"), "\n- **Changed: a new lead takes over ", "\n- After a change of design the lead lists "), CHANGES)


if __name__ == "__main__":
    unittest.main()
