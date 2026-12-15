import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ["quick-lane", "correct", "handover"]
AGENTS = ["implementer", "reviewer"]
CLAUDE = sorted([".claude/agents/%s.md" % a for a in AGENTS] + [".claude/skills/%s/SKILL.md" % s for s in SKILLS])


def copilot():
    guard = sorted(p.name for p in (ROOT / "guard").glob("*.py"))
    return sorted([".github/agents/%s.agent.md" % a for a in AGENTS] + [".github/skills/%s/SKILL.md" % s for s in SKILLS]
                  + [".github/copilot-instructions.md", ".github/hooks/kumite-guard.json", ".github/kumite/hooks/guard_hook.py"]
                  + [".github/kumite/guard/" + n for n in guard])


def run(*args):
    return subprocess.run([sys.executable] + list(args), cwd=str(ROOT), capture_output=True, text=True)


def files(folder):
    return sorted(p.relative_to(folder).as_posix() for p in Path(folder).rglob("*") if p.is_file())


class ComposeTests(unittest.TestCase):
    def test_frontmatter_values_are_plain_scalars(self):
        import json
        for h in ("claude-code", "copilot"):
            data = json.loads((ROOT / "harnesses" / h / "frontmatter.json").read_text(encoding="utf-8"))
            for kind in data.values():
                for entry in kind.values():
                    for key, value in entry.items():
                        self.assertNotIn(": ", value, "%s %s" % (h, key))
                        self.assertNotIn(" #", value, "%s %s" % (h, key))

    def test_fresh_composition_equals_committed(self):
        r = run("tools/build_harness.py", "--check")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_reviewer_has_no_write_tool(self):
        text = (ROOT / "harnesses/claude-code/composed/agents/reviewer.md").read_text(encoding="utf-8")
        front = text.split("---\n")[1]
        tools = [l for l in front.splitlines() if l.startswith("tools:")]
        self.assertEqual(len(tools), 1)
        self.assertIsNone(re.search(r"\b(Edit|Write|MultiEdit)\b", tools[0]))


class InstallTests(unittest.TestCase):
    CASES = (("claude-code", CLAUDE), ("copilot", None))

    def expected(self, harness):
        return CLAUDE if harness == "claude-code" else copilot()

    def test_dry_run(self):
        for harness, _ in self.CASES:
            with tempfile.TemporaryDirectory() as tmp:
                r = run("install.py", "--harness", harness, "--target", tmp)
                self.assertEqual(r.returncode, 0, r.stderr)
                got = [l[len("would write "):] for l in r.stdout.splitlines() if l.startswith("would write ")]
                self.assertEqual(got, self.expected(harness))
                self.assertEqual(files(tmp), [])

    def test_claude_code_prints_documented_plugin_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = run("install.py", "--harness", "claude-code", "--target", tmp)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("claude plugin marketplace add alecuvalentin22/kumite", r.stdout)
            self.assertIn("claude plugin install kumite@kumite", r.stdout)

    def test_apply_and_refuse(self):
        for harness, _ in self.CASES:
            with tempfile.TemporaryDirectory() as tmp:
                r = run("install.py", "--harness", harness, "--target", tmp, "--apply")
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(files(tmp), self.expected(harness))
                r = run("install.py", "--harness", harness, "--target", tmp, "--apply")
                self.assertEqual(r.returncode, 1)
                r = run("install.py", "--harness", harness, "--target", tmp, "--apply", "--force")
                self.assertEqual(r.returncode, 0, r.stderr)

    def test_force_saves_the_existing_file_as_kumite_bak_and_nothing_else_is_saved(self):
        for harness, _ in self.CASES:
            with tempfile.TemporaryDirectory() as tmp:
                first = self.expected(harness)[0]
                mine = Path(tmp) / first
                mine.parent.mkdir(parents=True, exist_ok=True)
                mine.write_text("my own file\n", encoding="utf-8")
                r = run("install.py", "--harness", harness, "--target", tmp, "--apply")
                self.assertEqual(r.returncode, 1)
                self.assertEqual(mine.read_text(encoding="utf-8"), "my own file\n")
                self.assertEqual(files(tmp), [first])                                   # refused before writing anything
                r = run("install.py", "--harness", harness, "--target", tmp, "--apply", "--force")
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(Path(str(mine) + ".kumite-bak").read_text(encoding="utf-8"), "my own file\n")
                self.assertNotEqual(mine.read_text(encoding="utf-8"), "my own file\n")
                self.assertEqual([f for f in files(tmp) if f.endswith(".kumite-bak")], [first + ".kumite-bak"])

    def test_a_second_force_keeps_the_first_backup_with_the_users_original_text(self):
        for harness, _ in self.CASES:
            with tempfile.TemporaryDirectory() as tmp:
                first = self.expected(harness)[0]
                mine = Path(tmp) / first
                mine.parent.mkdir(parents=True, exist_ok=True)
                mine.write_text("my own file\n", encoding="utf-8")
                for _ in range(2):
                    r = run("install.py", "--harness", harness, "--target", tmp, "--apply", "--force")
                    self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(Path(str(mine) + ".kumite-bak").read_text(encoding="utf-8"), "my own file\n")
                self.assertNotEqual(mine.read_text(encoding="utf-8"), "my own file\n")


if __name__ == "__main__":
    unittest.main()
