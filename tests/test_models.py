import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kumite_models import reader  # noqa: E402


class ModelsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.proj = self.tmp / "proj"
        self.proj.mkdir()
        self.user = self.tmp / "user.json"
        self.timed_out = False
        patch = mock.patch("pathlib.Path.home", side_effect=RuntimeError("home read"))
        patch.start()
        self.addCleanup(patch.stop)

    def put(self, path, data):
        Path(path).write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def get(self, harness, role, user=False, env=None):
        return reader.resolve(harness, role, self.user if user else None, self.proj, env or {})

    def refusal(self, **kw):
        with self.assertRaises(reader.Refused) as cm:
            self.get("claude-code", "lead", **kw)
        return str(cm.exception)

    def test_defaults_per_role(self):
        self.assertEqual(self.get("claude-code", "lead"), "opus")
        self.assertEqual(self.get("claude-code", "implementer"), "sonnet")
        self.assertEqual(self.get("claude-code", "reviewer"), "fable")

    def test_researcher_default_is_sonnet(self):
        self.assertEqual(self.get("claude-code", "researcher"), "sonnet")
        self.assertEqual(self.get("copilot", "researcher"), "sonnet")

    def test_copilot_builtin_override(self):
        self.assertEqual(self.get("copilot", "lead"), "claude-opus-5.5")
        self.assertEqual(self.get("copilot", "reviewer"), "fable")

    def test_user_beats_builtin(self):
        self.put(self.user, {"roles": {"lead": "u"}})
        self.assertEqual(self.get("claude-code", "lead", user=True), "u")

    def test_project_beats_user(self):
        self.put(self.user, {"roles": {"lead": "u"}})
        self.put(self.proj / "kumite.json", {"roles": {"lead": "p"}})
        self.assertEqual(self.get("claude-code", "lead", user=True), "p")

    def test_harness_layer_beats_roles_layers(self):
        self.put(self.user, {"harness_roles": {"copilot": {"lead": "uh"}}})
        self.put(self.proj / "kumite.json", {"roles": {"lead": "p"}})
        self.assertEqual(self.get("copilot", "lead", user=True), "uh")

    def test_project_harness_beats_user_harness(self):
        self.put(self.user, {"harness_roles": {"copilot": {"lead": "uh"}}})
        self.put(self.proj / "kumite.json", {"harness_roles": {"copilot": {"lead": "ph"}}})
        self.assertEqual(self.get("copilot", "lead", user=True), "ph")

    def test_environment_beats_files(self):
        self.put(self.proj / "kumite.json", {"harness_roles": {"copilot": {"lead": "ph"}}})
        self.assertEqual(self.get("copilot", "lead", env={"KUMITE_MODEL_LEAD": "e"}), "e")

    def test_environment_harness_name_wins(self):
        env = {"KUMITE_MODEL_REVIEWER": "e", "KUMITE_MODEL_REVIEWER_CLAUDE_CODE": "eh"}
        self.assertEqual(self.get("claude-code", "reviewer", env=env), "eh")

    def test_empty_environment_ignored(self):
        self.assertEqual(self.get("claude-code", "lead", env={"KUMITE_MODEL_LEAD": ""}), "opus")

    def test_alias_once_no_chain(self):
        self.put(self.user, {"aliases": {"opus": "a", "a": "b"}})
        self.assertEqual(self.get("claude-code", "lead", user=True), "a")

    def test_alias_project_wins(self):
        self.put(self.user, {"aliases": {"opus": "a"}})
        self.put(self.proj / "kumite.json", {"aliases": {"opus": "pa"}})
        self.assertEqual(self.get("claude-code", "lead", user=True), "pa")

    def test_unknown_role_key_names_file_and_key(self):
        self.put(self.proj / "kumite.json", {"roles": {"leader": "x"}})
        msg = self.refusal()
        self.assertIn("kumite.json", msg)
        self.assertIn("leader", msg)

    def test_unknown_top_key_and_harness_role_key(self):
        self.put(self.user, {"extra": 1})
        msg = self.refusal(user=True)
        self.assertIn("user.json", msg)
        self.assertIn("extra", msg)
        self.put(self.user, {"harness_roles": {"copilot": {"boss": "x"}}})
        msg = self.refusal(user=True)
        self.assertIn("user.json", msg)
        self.assertIn("boss", msg)

    def check(self, data, key, user=False):
        path = self.user if user else self.proj / "kumite.json"
        self.put(path, data)
        msg = self.refusal(user=user)
        self.assertIn(path.name, msg)
        self.assertIn(key, msg)

    def test_bad_json_version_and_values(self):
        self.put(self.proj / "kumite.json", "{not json")
        self.assertIn("kumite.json", self.refusal())
        self.check({"version": 2}, "version")
        self.check({"version": True}, "version")
        self.check({"roles": {"lead": ""}}, "lead")
        self.check({"roles": {"lead": 5}}, "lead")
        self.check({"aliases": {"zz-alias": 3}}, "zz-alias", user=True)
        self.check({"aliases": {"zz-alias": ""}}, "zz-alias")

    def test_non_object_tables(self):
        for key in ("roles", "harness_roles", "aliases"):
            self.check({key: ["x"]}, key)

    def test_bad_harness_key_in_harness_roles(self):
        self.check({"harness_roles": {"claude_code": {"lead": "x"}}}, "claude_code")
        self.check({"harness_roles": {"": {"lead": "x"}}}, 'harness name ""', user=True)

    def test_missing_and_undecodable_user_file(self):
        msg = self.refusal(user=True)
        self.assertIn("user.json", msg)
        self.user.write_bytes(b"\xff\xfe\x80{")
        self.assertIn("user.json", self.refusal(user=True))

    def test_invalid_harness_argument(self):
        with self.assertRaises(reader.Refused) as cm:
            self.get("bad_name", "lead")
        self.assertIn("bad_name", str(cm.exception))

    def test_unknown_role_argument(self):
        with self.assertRaises(reader.Refused) as cm:
            self.get("claude-code", "boss")
        self.assertIn("boss", str(cm.exception))

    def test_command_line(self):
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.tmp), "PYTHONDONTWRITEBYTECODE": "1"}
        done = subprocess.run([sys.executable, "-m", "kumite_models", "show", "--harness", "copilot", "--role", "lead",
                               "--project-dir", str(self.proj)], cwd=str(ROOT), env=env, capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (0, "claude-opus-5.5\n"))
        done = subprocess.run([sys.executable, "-m", "kumite_models", "show", "--harness", "x", "--role", "boss"],
                              cwd=str(ROOT), env=env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)
        self.assertIn("boss", done.stderr)

    def test_the_guard_variable_is_not_read_and_the_models_variable_is(self):
        self.put(self.user, {"version": 1, "roles": {"lead": "from-models-file"}})
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.tmp), "PYTHONDONTWRITEBYTECODE": "1"}
        args = [sys.executable, "-m", "kumite_models", "show", "--harness", "copilot", "--role", "lead", "--project-dir", str(self.proj)]
        done = subprocess.run(args, cwd=str(ROOT), env=dict(env, KUMITE_USER_CONFIG=str(self.user)), capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (0, "claude-opus-5.5\n"))
        done = subprocess.run(args, cwd=str(ROOT), env=dict(env, KUMITE_MODELS_CONFIG=str(self.user)), capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (0, "from-models-file\n"))

    def copy_command(self, manifest):
        """A kit folder with the command, its default models and this manifest (None: no manifest)."""
        kit = self.tmp / "other-kit"
        shutil.copytree(str(ROOT / "kumite_models"), str(kit / "kumite_models"), ignore=shutil.ignore_patterns("__pycache__"))
        (kit / "kit").mkdir()
        shutil.copy(str(ROOT / "kit" / "models.default.json"), str(kit / "kit"))
        (kit / ".claude-plugin").mkdir()
        self.set_manifest(kit, manifest)
        return kit

    def set_manifest(self, kit, manifest):
        path = kit / ".claude-plugin" / "plugin.json"
        if manifest is not None:
            path.write_bytes(manifest)
        elif path.exists():
            path.unlink()

    def show(self, kit, role="lead", harness="copilot"):
        """One run of the command. After a run that timed out, the later ones of the same test fail at once: one wait, not one per subtest."""
        if self.timed_out:
            self.fail("not run: an earlier run of this test timed out")
        env = {"PATH": os.environ.get("PATH", ""), "HOME": str(self.tmp), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": str(kit)}
        try:
            done = subprocess.run([sys.executable, "-m", "kumite_models", "show", "--harness", harness, "--role", role,
                                   "--project-dir", str(self.proj)], cwd=str(self.proj), env=env, capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            self.timed_out = True
            raise
        return done.returncode, done.stdout, done.stderr

    def test_show_names_the_kit_the_command_runs_from_on_stderr_only(self):
        version = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
        self.assertEqual(self.show(ROOT), (0, "claude-opus-5.5\n", "command kit %s\n" % version))
        kit = self.copy_command(b'{"version": "3.2.1-rc.1"}')      # another kit: its own manifest counts
        self.assertEqual(self.show(kit), (0, "claude-opus-5.5\n", "command kit 3.2.1-rc.1\n"))
        self.set_manifest(kit, b'{"version": "3.2.1.dev1"}')
        self.assertEqual(self.show(kit), (0, "claude-opus-5.5\n", "command kit 3.2.1.dev1\n"))

    def test_show_names_the_kit_for_every_harness_and_role(self):
        # Wrong version: the line printed for one harness only.
        kit = self.copy_command(b'{"version": "3.2.1"}')
        for harness in ("claude-code", "copilot", "codex"):
            for role in reader.ROLES:
                with self.subTest(harness=harness, role=role):
                    model = self.get(harness, role)
                    self.assertEqual(self.show(kit, role, harness), (0, model + "\n", "command kit 3.2.1\n"))

    def test_show_never_reads_the_manifest_of_the_working_directory(self):
        # Wrong version: a reader that takes the manifest of the folder it is called from (`show` runs in the project).
        for rel in (".claude-plugin", ".github/plugin"):
            (self.proj / rel).mkdir(parents=True)
            (self.proj / rel / "plugin.json").write_text('{"version": "9.9.9"}', encoding="utf-8")
        kit = self.copy_command(b'{"version": "3.2.1"}')
        self.assertEqual(self.show(kit), (0, "claude-opus-5.5\n", "command kit 3.2.1\n"))
        self.set_manifest(kit, None)
        self.assertEqual(self.show(kit), (0, "claude-opus-5.5\n", "command kit unknown\n"))

    def test_a_kit_version_that_cannot_be_read_is_unknown_and_changes_nothing_else(self):
        kit = self.copy_command(None)
        for manifest in (None, b"{not json", b"\xff\xfe\x80{", b'["3.2.1"]', b"{}", b'{"version": 3}', b'{"version": "3.2"}',
                         b'{"version": "3.2.1\\n"}'):
            with self.subTest(manifest=manifest):
                self.set_manifest(kit, manifest)
                self.assertEqual(self.show(kit), (0, "claude-opus-5.5\n", "command kit unknown\n"))

    def test_a_command_that_blocks_costs_one_wait_per_test(self):
        # Wrong version: a timeout inside a subtest, after which the loop waits again for each of the other cases.
        for name in ("test_show_names_the_kit_for_every_harness_and_role",
                     "test_a_kit_version_that_cannot_be_read_is_unknown_and_changes_nothing_else"):
            result = unittest.TestResult()
            with self.subTest(test=name):
                with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired("show", 60)) as runs:
                    type(self)(name).run(result)
                self.assertEqual((runs.call_count, result.wasSuccessful()), (1, False))

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no FIFO on this system")
    def test_a_manifest_that_is_a_pipe_is_unknown_and_does_not_block(self):
        # Wrong version: a read that waits for a writer that never comes.
        kit = self.copy_command(None)
        os.mkfifo(str(kit / ".claude-plugin" / "plugin.json"))
        self.assertEqual(self.show(kit), (0, "claude-opus-5.5\n", "command kit unknown\n"))

    def test_a_refusal_keeps_its_line_and_its_exit_code_after_the_kit_line(self):
        code, out, err = self.show(self.copy_command(b'{"version": "3.2.1"}'), role="boss")
        self.assertEqual((code, out, err), (2, "", 'command kit 3.2.1\nunknown role "boss"\n'))

    def test_a_stderr_that_takes_no_line_leaves_stdout_and_the_exit_code(self):
        class Full(io.StringIO):
            def write(self, text):
                raise OSError("full")

        argv = ["show", "--harness", "copilot", "--role", "lead", "--project-dir", str(self.proj)]
        for name, stream in (("full", Full()), ("closed", None)):      # with None, print() would write to stdout
            with self.subTest(stderr=name), mock.patch.dict(os.environ, {}, clear=True):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(stream):
                    try:
                        code = reader.main(argv)
                    except OSError as exc:
                        code = repr(exc)
                self.assertEqual((code, out.getvalue()), (0, "claude-opus-5.5\n"))


if __name__ == "__main__":
    unittest.main()
