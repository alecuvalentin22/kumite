"""Every hook command ends with 0, so a missing or broken hook script never blocks a prompt."""
import importlib.util
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_spec = importlib.util.spec_from_file_location("kumite_install", ROOT / "install.py")
install = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(install)

END = " || exit 0"
HOOK_FILES = {
    "claude-code": "harnesses/claude-code/hooks.json",
    "codex": "harnesses/codex/hooks.json",
    "copilot": "harnesses/copilot/hooks.json",
    "copilot-plugin": "harnesses/copilot/plugin-hooks.json",
    "copilot-composed": "harnesses/copilot/composed/.github/hooks/kumite-guard.json",
}
PROMPT = "UserPromptSubmit"


def commands_of(data):
    """(event, command text) of every hook in a hook file. Claude Code and Codex nest the handlers, Copilot does not."""
    for event, entries in data["hooks"].items():
        for entry in entries:
            for handler in entry.get("hooks", [entry]):
                yield event, handler.get("command") or handler["bash"]


def cases(kit, only=None):
    """(label, command, env, folder) for each hook command, filled as the harness (or install.py for Codex) fills it.

    Claude Code and the Copilot plugin hand the plugin root in a variable; a Copilot project install runs
    from the project folder, where the command holds a relative path."""
    out = []
    for name, rel in HOOK_FILES.items():
        if only and name not in only:
            continue
        if name == "codex":
            data = json.loads(install.codex_hooks_text(kit / "hooks" / "guard_hook.py"))
        else:
            data = json.loads((ROOT / rel).read_text(encoding="utf-8"))
        env = {"claude-code": {"CLAUDE_PLUGIN_ROOT": str(kit)}, "copilot-plugin": {"PLUGIN_ROOT": str(kit)}}.get(name, {})
        out += [("%s %s" % (name, event), command, env, kit) for event, command in commands_of(data)]
    return out


def hook_files():
    """Every json file of the repository with a ``hooks`` table, whatever its name or place."""
    for folder, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", ".kumite", "__pycache__")]
        for name in names:
            path = Path(folder) / name
            if name.endswith(".json"):
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except ValueError:
                    continue
                if isinstance(data, dict) and isinstance(data.get("hooks"), dict):
                    yield path, data["hooks"]


def command_texts(node):
    """Every string under a ``command`` or ``bash`` key, at any depth."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("command", "bash") and isinstance(value, str):
                yield value
            else:
                yield from command_texts(value)
    elif isinstance(node, list):
        for item in node:
            yield from command_texts(item)


class HookCommands(unittest.TestCase):
    def tmp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        return Path(os.path.realpath(d.name))

    def kit(self, body=None, name="kit"):
        """A kit folder; with a body it holds a stand-in guard_hook.py where each harness looks for it."""
        kit = self.tmp() / name
        kit.mkdir()
        if body is not None:
            for rel in ("hooks", ".github/kumite/hooks"):
                (kit / rel).mkdir(parents=True)
                (kit / rel / "guard_hook.py").write_text(body, encoding="utf-8")
        return kit

    def path_with_python(self):
        """A PATH folder with one ``python3`` that runs this interpreter."""
        folder = self.tmp()
        wrapper = folder / "python3"
        wrapper.write_text("#!/bin/sh\nexec %s \"$@\"\n" % shlex.quote(sys.executable), encoding="utf-8")
        wrapper.chmod(0o755)
        return str(folder)

    def execute(self, case, path, home=None, stdin=None):
        _, command, env, folder = case
        env = dict(env, HOME=str(home or self.tmp()), PATH=path, PYTHONDONTWRITEBYTECODE="1")
        stdin = json.dumps({"session_id": "s1", "cwd": str(self.tmp()), "hook_event_name": PROMPT}) if stdin is None else stdin
        return subprocess.run(["/bin/sh", "-c", command], input=stdin, env=env, cwd=str(folder),
                              capture_output=True, text=True, timeout=60)

    def test_a_missing_script_ends_with_0_with_nothing_on_stdout_and_a_line_on_stderr(self):
        path = self.path_with_python()
        for case in cases(self.kit()):
            with self.subTest(case[0]):
                r = self.execute(case, path)
                self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
                self.assertEqual(len(r.stderr.strip().splitlines()), 1, r.stderr)
                self.assertIn("guard_hook.py", r.stderr)

    def test_a_missing_python_ends_with_0_with_nothing_on_stdout_and_a_line_on_stderr(self):
        path = str(self.tmp())                                           # an empty folder: no python3 in it
        for case in cases(self.kit("print('never runs')\n")):
            with self.subTest(case[0]):
                r = self.execute(case, path)
                self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
                self.assertIn("python3", r.stderr)

    def test_a_script_that_crashes_or_ends_with_2_ends_with_0(self):
        path = self.path_with_python()
        for body, said in (("raise RuntimeError('boom')\n", "boom"), ("import sys\nsys.exit(2)\n", None)):
            for case in cases(self.kit(body)):
                with self.subTest(case[0], body=body):
                    r = self.execute(case, path)
                    self.assertEqual((r.returncode, r.stdout), (0, ""), r.stderr)
                    if said:
                        self.assertIn(said, r.stderr)

    def test_the_script_gets_stdin_and_its_stdout_and_stderr_are_not_changed(self):
        body = "import sys\nsys.stdout.write(sys.stdin.read())\nsys.stderr.write('oops\\n')\nsys.exit(3)\n"
        path = self.path_with_python()
        for case in cases(self.kit(body)):
            with self.subTest(case[0]):
                r = self.execute(case, path, stdin='{"answer": 1}')
                self.assertEqual((r.returncode, r.stdout, r.stderr), (0, '{"answer": 1}', "oops\n"))

    def test_a_path_with_a_space_and_a_quote_still_runs_the_script(self):
        path = self.path_with_python()
        kit = self.kit("print('ran')\n", name="a b'c")
        for case in cases(kit):
            with self.subTest(case[0]):
                r = self.execute(case, path)
                self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "ran\n", ""))
        for case in cases(self.kit(name="a b'c")):                       # and a missing script there still ends with 0
            with self.subTest("missing " + case[0]):
                self.assertEqual(self.execute(case, path).returncode, 0)

    def test_a_real_block_still_blocks_through_the_command(self):
        path = self.path_with_python()
        for name, transcript in (
                ("claude-code", {"type": "assistant", "message": {"role": "assistant", "model": "m",
                                                                  "usage": {"input_tokens": 250000}}}),
                ("codex", {"type": "event_msg", "payload": {"type": "token_count", "info": {
                    "last_token_usage": {"input_tokens": 250000}, "model_context_window": 272000}}})):
            home, project = self.tmp(), self.tmp()
            (project / ".kumite").mkdir()
            (project / ".kumite" / "fillguard.json").write_text(json.dumps({"settings": {"block_tokens": 200000}}),
                                                                encoding="utf-8")
            rollout = home / "session.jsonl"
            rollout.write_text(json.dumps(transcript) + "\n", encoding="utf-8")
            stdin = json.dumps({"session_id": "s1", "transcript_path": str(rollout), "cwd": str(project),
                                "hook_event_name": PROMPT})
            (case,) = [c for c in cases(ROOT, only=(name,)) if c[0].endswith(PROMPT)]
            with self.subTest(name):
                r = self.execute(case, path, home=home, stdin=stdin)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(json.loads(r.stdout)["decision"], "block")

    def test_every_hook_command_of_every_hook_file_ends_with_0(self):
        found = {path.relative_to(ROOT).as_posix(): hooks for path, hooks in hook_files()}
        self.assertTrue(set(HOOK_FILES.values()) <= set(found), sorted(found))
        for rel, hooks in found.items():
            texts = list(command_texts(hooks))
            self.assertTrue(texts, rel)
            for text in texts:
                with self.subTest(rel, command=text):
                    self.assertTrue(text.endswith(END), text)


if __name__ == "__main__":
    unittest.main()
