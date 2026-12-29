import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


class CopilotPluginManifest(unittest.TestCase):
    def test_manifest_names_existing_components_and_matches_the_claude_code_version(self):
        copilot = load(".github/plugin/plugin.json")
        claude = load(".claude-plugin/plugin.json")
        self.assertEqual((copilot["name"], copilot["license"]), ("kumite", "MIT"))
        # Wrong version: a release that bumps one of the two manifests; the composed files take the Claude Code one.
        self.assertEqual(copilot["version"], claude["version"])
        for key in ("skills", "agents"):
            self.assertTrue((ROOT / copilot[key]).is_dir(), key)
        self.assertEqual(sorted(p.parent.name for p in (ROOT / copilot["skills"]).glob("*/SKILL.md")),
                         ["arbiter", "budget", "conduct", "correct", "handover", "integrate", "kumite", "move", "oversee", "quick-lane", "spar", "split", "walkthrough"])
        self.assertEqual(sorted(p.name for p in (ROOT / copilot["agents"]).glob("*.agent.md")),
                         ["implementer.agent.md", "researcher.agent.md", "reviewer.agent.md"])
        self.assertTrue((ROOT / copilot["hooks"]).is_file())

    def test_plugin_hooks_run_the_guard_hook_from_the_plugin_root_for_copilot(self):
        hooks = load("harnesses/copilot/plugin-hooks.json")["hooks"]
        self.assertEqual(sorted(hooks), ["postToolUse", "userPromptSubmitted"])
        for entries in hooks.values():
            for entry in entries:
                self.assertIn("${PLUGIN_ROOT}/hooks/guard_hook.py", entry["bash"])
                self.assertIn("--harness copilot", entry["bash"])
        self.assertTrue((ROOT / "hooks" / "guard_hook.py").is_file())


if __name__ == "__main__":
    unittest.main()
