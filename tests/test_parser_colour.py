"""Each tool prints the same bytes in every terminal: its argparse text holds no colour.

argparse colours its help and its usage errors from Python 3.14 on. On an older Python these
tests pass by nature; they are skipped on no version.
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import os
import re
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import lead_handover  # noqa: E402

BAD = "--no-such-option"
# (file with the parser, the arguments behind python3, what to add for a usage error).
# A subcommand is called with nothing more: its own parser then misses an option that it needs.
# None: the subcommand needs no option, so its usage error is the one of the parent.
COMMANDS = (
    ("guard/cli.py", "-m guard", BAD),
    ("guard/cli.py", "-m guard hook", ""),
    ("guard/cli.py", "-m guard check", ""),
    ("guard/cli.py", "-m guard snooze", ""),
    ("guard/cli.py", "-m guard config", ""),
    ("guard/cli.py", "-m guard harnesses", None),
    ("guard/harness/run.py", "-m guard.harness", BAD),
    ("install.py", "install.py", BAD),
    ("kumite_models/reader.py", "-m kumite_models", BAD),
    ("kumite_models/reader.py", "-m kumite_models show", ""),
    ("kumite_walkthrough/cli.py", "-m kumite_walkthrough", BAD),
    ("kumite_walkthrough/cli.py", "-m kumite_walkthrough format", None),
    ("kumite_walkthrough/cli.py", "-m kumite_walkthrough hunks", ""),
    ("kumite_walkthrough/cli.py", "-m kumite_walkthrough check", None),
    ("kumite_walkthrough/cli.py", "-m kumite_walkthrough render", ""),
    ("kumite_walkthrough/cli.py", "-m kumite_walkthrough approval", None),
    ("kumite_walkthrough/cli.py", "-m kumite_walkthrough view", None),
    ("kumite_walkthrough/cli.py", "-m kumite_walkthrough demo", None),
    ("tools/cost_table.py", "tools/cost_table.py", BAD),
    ("tools/describe.py", "tools/describe.py", BAD),
    ("tools/describe.py", "tools/describe.py write", ""),
    ("tools/describe.py", "tools/describe.py check", ""),
    ("tools/evidence_table.py", "tools/evidence_table.py", BAD),
    ("tools/focus_doctor.py", "tools/focus_doctor.py", BAD),
    ("tools/gate_inputs.py", "tools/gate_inputs.py", BAD),
    ("tools/kit_version_check.py", "tools/kit_version_check.py", BAD),
    ("tools/lead_handover.py", "tools/lead_handover.py", BAD),
    ("tools/lead_handover.py", "tools/lead_handover.py mark", ""),
    ("tools/lead_handover.py", "tools/lead_handover.py check", ""),
    ("tools/lead_handover.py", "tools/lead_handover.py stopline", ""),
    ("tools/lead_handover.py", "tools/lead_handover.py brief", ""),
    ("tools/oversee_check.py", "tools/oversee_check.py", BAD),
    ("tools/repo_word.py", "tools/repo_word.py", BAD),
    ("tools/repo_word.py", "tools/repo_word.py ask", ""),
    ("tools/repo_word.py", "tools/repo_word.py text", ""),
    ("tools/report.py", "tools/report.py", BAD),
    ("tools/research_check.py", "tools/research_check.py", BAD),
    ("tools/run_ends.py", "tools/run_ends.py", BAD),
    ("tools/run_limited.py", "tools/run_limited.py", BAD),
    ("tools/run_usage.py", "tools/run_usage.py", BAD),
    ("tools/save_answer.py", "tools/save_answer.py", BAD),
    ("tools/waits.py", "tools/waits.py", BAD),
)
# Not covered: this hook has no --help and exits 0 on a usage error. That error is still coloured.
NOT_A_TOOL = "hooks/guard_hook.py"


class ParserColourTests(unittest.TestCase):
    def test_the_table_names_each_file_that_makes_a_parser(self):
        listed = subprocess.run(["git", "ls-files", "-z", "--", "*.py"], cwd=str(ROOT), check=True,
                                stdout=subprocess.PIPE).stdout.decode("utf-8").split("\0")
        found = set()
        for rel in filter(None, listed):
            if "tests" not in rel.split("/"):
                with open(str(ROOT / rel), encoding="utf-8") as file:
                    if "Parser(" in file.read():
                        found.add(rel)
        self.assertEqual(found, {rel for rel, _, _ in COMMANDS} | {NOT_A_TOOL})

    def test_the_table_names_each_subcommand_of_a_parser(self):
        for rel in sorted({rel for rel, _, _ in COMMANDS}):
            text = (ROOT / rel).read_text(encoding="utf-8")
            calls = re.findall(r"""\.add_parser\(\s*(?:["']([\w-]+)["'])?""", text)
            named = list(lead_handover.PART_HELP) if rel == "tools/lead_handover.py" else calls      # there: in a loop
            base = [command for file, command, error in COMMANDS if file == rel and error == BAD]
            with self.subTest(file=rel):
                self.assertEqual(len(base), 1)
                self.assertEqual(sorted(command for file, command, _ in COMMANDS if file == rel),
                                 sorted(base + ["%s %s" % (base[0], name) for name in named]))

    def test_help_and_usage_errors_hold_no_escape_byte(self):
        env = {name: value for name, value in os.environ.items()
               if not name.startswith("PYTHON") and name != "NO_COLOR"}
        env.update(FORCE_COLOR="1", TERM="xterm-256color", PYTHONDONTWRITEBYTECODE="1")
        runs = [(command.split() + ["--help"], 0) for _, command, _ in COMMANDS]
        runs += [(command.split() + error.split(), 2) for _, command, error in COMMANDS if error is not None]

        with tempfile.TemporaryDirectory() as home, ThreadPoolExecutor(4) as pool:
            env["HOME"] = home

            def child(run):
                return subprocess.run([sys.executable] + run[0], cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
            for (args, code), done in zip(runs, pool.map(child, runs)):
                with self.subTest(args=args):
                    self.assertEqual(done.returncode, code, done.stderr)
                    self.assertTrue(done.stderr if code else done.stdout)
                    self.assertNotIn(b"\x1b", done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
