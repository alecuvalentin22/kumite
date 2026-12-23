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
# Each hook file has one command, used for every event. The expected command stands here in full, with its end, and
# the test builds the whole expected ``hooks`` value from it: name -> (file, command, events, extra keys of a handler).
# Claude Code and Codex nest the handlers under an entry; Copilot (key ``bash``) does not.
HOOK_TABLE = {
    "claude-code": ("harnesses/claude-code/hooks.json",
                    'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/guard_hook.py" --harness claude-code || exit 0',
                    ("UserPromptSubmit", "PostToolUse"), {}),
    "codex": ("harnesses/codex/hooks.json",
              "python3 {guard_hook} --harness codex || exit 0",
              ("UserPromptSubmit", "PostToolUse"), {"timeout": 10, "statusMessage": "kumite guard"}),
    "copilot": ("harnesses/copilot/hooks.json",
                "python3 .github/kumite/hooks/guard_hook.py --harness copilot || exit 0",
                ("userPromptSubmitted", "postToolUse"), {}),
    "copilot-plugin": ("harnesses/copilot/plugin-hooks.json",
                       'python3 "${PLUGIN_ROOT}/hooks/guard_hook.py" --harness copilot || exit 0',
                       ("userPromptSubmitted", "postToolUse"), {}),
    "copilot-composed": ("harnesses/copilot/composed/.github/hooks/kumite-guard.json",
                         "python3 .github/kumite/hooks/guard_hook.py --harness copilot || exit 0",
                         ("userPromptSubmitted", "postToolUse"), {}),
}
# The two plugin manifests, with their exact ``hooks`` value (a path to a hook file).
MANIFEST_TABLE = {
    ".claude-plugin/plugin.json": "./harnesses/claude-code/hooks.json",
    ".github/plugin/plugin.json": "harnesses/copilot/plugin-hooks.json",
}
HOOK_FILES = {name: spec[0] for name, spec in HOOK_TABLE.items()}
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


def expected_hooks(name):
    """The whole ``hooks`` value that the file of this table row must hold."""
    _, command, events, extra = HOOK_TABLE[name]
    if name.startswith("copilot"):
        return {event: [{"type": "command", "bash": command}] for event in events}
    return {event: [{"hooks": [dict({"type": "command", "command": command}, **extra)]}] for event in events}


def pinned(name, text):
    """(found, expected) ``hooks`` value of a hook file's text, both as JSON text.

    Python takes 10.0 as equal to 10; their JSON texts differ."""
    return tuple(json.dumps(hooks, indent=1, sort_keys=True) for hooks in (json.loads(text)["hooks"], expected_hooks(name)))


def unlisted(root=ROOT):
    """Relative paths of the ``.json`` files under root that hold ``guard_hook`` or ``"hooks"`` and are not in a table.

    The bytes are read as they are, so a file that is no valid JSON is reported too."""
    known = {spec[0] for spec in HOOK_TABLE.values()} | set(MANIFEST_TABLE)
    found = []
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".git", ".kumite", "__pycache__")]
        for name in names:
            path = Path(folder) / name
            rel = path.relative_to(root).as_posix()
            if name.endswith(".json") and rel not in known:
                data = path.read_bytes()
                if b"guard_hook" in data or b'"hooks"' in data:
                    found.append(rel)
    return sorted(found)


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

    def test_each_hook_file_holds_exactly_its_hooks_from_the_table(self):
        for name, (rel, _, _, _) in HOOK_TABLE.items():
            with self.subTest(name):
                self.assertEqual(*pinned(name, (ROOT / rel).read_text(encoding="utf-8")))

    def test_a_number_that_python_only_rounds_to_the_expected_one_is_not_accepted(self):
        text = (ROOT / HOOK_FILES["codex"]).read_text(encoding="utf-8")
        self.assertEqual(*pinned("codex", text))
        for number in ("10.0000000000000001", "10.0", "1e1"):
            with self.subTest(number):
                changed = text.replace('"timeout": 10,', '"timeout": %s,' % number, 1)
                self.assertNotEqual(changed, text)
                self.assertNotEqual(*pinned("codex", changed))

    def test_every_command_of_the_table_ends_with_0(self):
        self.assertEqual([c for _, c, _, _ in HOOK_TABLE.values() if not c.endswith(END)], [])

    def test_each_plugin_manifest_holds_its_exact_hooks_value(self):
        for rel, hooks in MANIFEST_TABLE.items():
            with self.subTest(rel):
                self.assertEqual(json.loads((ROOT / rel).read_text(encoding="utf-8"))["hooks"], hooks)

    def test_no_json_file_of_the_repo_with_hooks_is_missing_from_the_tables(self):
        self.assertEqual(unlisted(), [], "add it to the table")

    def test_a_new_json_file_with_hooks_is_reported_also_one_that_is_no_valid_json(self):
        root = self.tmp()
        files = {"new.json": b'{"hooks": {}}', "sub/broken.json": b'{"x": guard_hook', "sub/bad.json": b'\xff"hooks"',
                 "plain.json": b'{"x": 1}', "note.txt": b'"hooks"',
                 ".git/a.json": b'"hooks"', ".kumite/a.json": b'"hooks"', "sub/__pycache__/a.json": b'"hooks"',
                 ".claude-plugin/plugin.json": b'"hooks"'}
        for rel, body in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(body)
        self.assertEqual(unlisted(root), ["new.json", "sub/bad.json", "sub/broken.json"])


if __name__ == "__main__":
    unittest.main()
