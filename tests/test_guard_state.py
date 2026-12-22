"""The guard hook keeps its session state per user, outside any repository."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_spec = importlib.util.spec_from_file_location("kumite_guard_hook", ROOT / "hooks" / "guard_hook.py")
hook = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hook)

STATE_VARS = ("KUMITE_STATE_DIR", "XDG_STATE_HOME")


class GuardState(unittest.TestCase):
    def tmp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        return os.path.realpath(d.name)

    def hook_state_dir(self, env, project):
        """Run the hook in-process and return the --state-dir it passes to the guard."""
        calls = []
        from guard import cli
        base = {k: v for k, v in os.environ.items() if k not in STATE_VARS}
        base.update(env)
        with mock.patch.dict(os.environ, base, clear=True), \
                mock.patch.object(sys, "argv", ["guard_hook.py", "--harness", "codex"]), \
                mock.patch.object(sys, "stdin", io.StringIO(json.dumps({"cwd": project}))), \
                mock.patch.object(cli, "main", lambda argv: calls.append(list(argv))), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(hook.main(), 0)
        self.assertEqual(len(calls), 1)
        argv = calls[0]
        self.assertEqual(argv[argv.index("--config-dir") + 1], os.path.join(project, ".kumite"))
        return argv[argv.index("--state-dir") + 1]

    def test_the_state_folder_is_per_user_and_not_in_the_project(self):
        home, project = self.tmp(), self.tmp()
        got = self.hook_state_dir({"HOME": home}, project)
        self.assertEqual(got, os.path.join(home, ".local", "state", "kumite", "guard"))
        self.assertFalse(os.path.exists(os.path.join(project, ".kumite", "state")))
        self.assertEqual(os.listdir(project), [])

    def test_kumite_state_dir_wins_over_xdg_state_home(self):
        home, project, want, xdg = self.tmp(), self.tmp(), self.tmp(), self.tmp()
        got = self.hook_state_dir({"HOME": home, "KUMITE_STATE_DIR": want, "XDG_STATE_HOME": xdg}, project)
        self.assertEqual(got, want)
        self.assertEqual(self.hook_state_dir({"HOME": home, "KUMITE_STATE_DIR": "", "XDG_STATE_HOME": xdg}, project),
                         os.path.join(xdg, "kumite", "guard"))

    def test_a_relative_kumite_state_dir_is_ignored(self):
        home, project = self.tmp(), self.tmp()
        got = self.hook_state_dir({"HOME": home, "KUMITE_STATE_DIR": "rel/state"}, project)
        self.assertEqual(got, os.path.join(home, ".local", "state", "kumite", "guard"))
        xdg = self.tmp()
        self.assertEqual(self.hook_state_dir({"HOME": home, "KUMITE_STATE_DIR": "rel", "XDG_STATE_HOME": xdg}, project),
                         os.path.join(xdg, "kumite", "guard"))

    def test_a_relative_xdg_state_home_is_ignored(self):
        home, project = self.tmp(), self.tmp()
        got = self.hook_state_dir({"HOME": home, "XDG_STATE_HOME": "relative/state"}, project)
        self.assertEqual(got, os.path.join(home, ".local", "state", "kumite", "guard"))

    def test_a_state_override_inside_a_git_work_tree_is_ignored(self):
        home, project, repo = self.tmp(), self.tmp(), self.tmp()
        os.mkdir(os.path.join(repo, ".git"))
        inside = os.path.join(repo, ".kumite", "state")
        want = os.path.join(home, ".local", "state", "kumite", "guard")
        self.assertEqual(self.hook_state_dir({"HOME": home, "KUMITE_STATE_DIR": inside}, project), want)
        self.assertEqual(self.hook_state_dir({"HOME": home, "XDG_STATE_HOME": os.path.join(repo, "x")}, project), want)
        outside = self.tmp()
        self.assertEqual(self.hook_state_dir({"HOME": home, "KUMITE_STATE_DIR": inside, "XDG_STATE_HOME": outside},
                                             project), os.path.join(outside, "kumite", "guard"))
        # a .git file (a linked worktree) counts too
        wt = self.tmp()
        Path(wt, ".git").write_text("gitdir: /elsewhere\n", encoding="utf-8")
        self.assertEqual(self.hook_state_dir({"HOME": home, "KUMITE_STATE_DIR": os.path.join(wt, "s")}, project), want)

    def test_a_symlinked_kumite_folder_into_a_work_tree_is_ignored(self):
        home, project, repo, xdg = self.tmp(), self.tmp(), self.tmp(), self.tmp()
        os.mkdir(os.path.join(repo, ".git"))
        os.symlink(repo, os.path.join(xdg, "kumite"))
        want = os.path.join(home, ".local", "state", "kumite", "guard")
        self.assertEqual(self.hook_state_dir({"HOME": home, "XDG_STATE_HOME": xdg}, project), want)
        # the same through the default folder: HOME/.local/state/kumite points into a checkout
        home2 = self.tmp()
        os.makedirs(os.path.join(home2, ".local", "state"))
        os.symlink(repo, os.path.join(home2, ".local", "state", "kumite"))
        got = self.hook_state_dir({"HOME": home2}, project)
        self.assertTrue(got.startswith(os.path.realpath(tempfile.gettempdir())))
        self.assertFalse(os.path.exists(os.path.join(repo, "guard")))

    def test_a_home_that_is_a_work_tree_falls_back_to_the_temporary_folder(self):
        home, project = self.tmp(), self.tmp()
        os.mkdir(os.path.join(home, ".git"))
        got = self.hook_state_dir({"HOME": home}, project)
        self.assertTrue(os.path.isabs(got))
        self.assertTrue(got.startswith(os.path.realpath(tempfile.gettempdir())))
        self.assertFalse(os.path.exists(os.path.join(home, ".local")))
        outside = self.tmp()
        self.assertEqual(self.hook_state_dir({"HOME": home, "XDG_STATE_HOME": outside}, project),
                         os.path.join(outside, "kumite", "guard"))

    def test_a_temporary_folder_inside_a_work_tree_means_no_state(self):
        home, project, tmp_repo = self.tmp(), self.tmp(), self.tmp()
        os.mkdir(os.path.join(home, ".git"))
        os.mkdir(os.path.join(tmp_repo, ".git"))
        tmp_inside = os.path.join(tmp_repo, "tmp")
        os.mkdir(tmp_inside)
        calls = []
        from guard import cli
        base = {k: v for k, v in os.environ.items() if k not in STATE_VARS}
        base.update(HOME=home)
        with mock.patch.dict(os.environ, base, clear=True), \
                mock.patch.object(tempfile, "gettempdir", lambda: tmp_inside), \
                mock.patch.object(sys, "argv", ["guard_hook.py", "--harness", "codex"]), \
                mock.patch.object(sys, "stdin", io.StringIO(json.dumps({"cwd": project}))), \
                mock.patch.object(cli, "main", lambda argv: calls.append(list(argv))), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(hook.main(), 0)
        self.assertEqual(len(calls), 1)
        self.assertIn("--no-state", calls[0])
        self.assertNotIn("--state-dir", calls[0])
        self.assertEqual(os.listdir(tmp_inside), [])

    def test_a_state_symlink_to_a_folder_outside_a_work_tree_gives_the_resolved_path(self):
        home, project, xdg, real = self.tmp(), self.tmp(), self.tmp(), self.tmp()
        os.makedirs(os.path.join(xdg, "kumite"))
        os.symlink(real, os.path.join(xdg, "kumite", "guard"))
        got = self.hook_state_dir({"HOME": home, "XDG_STATE_HOME": xdg}, project)
        self.assertEqual(got, os.path.realpath(real))
        from guard import state
        state.save(got, "0123456789abcdef", {"anchor": 5, "blind": False, "config": None})
        self.assertTrue(os.path.exists(os.path.join(real, "fillguard-0123456789abcdef.json")))

    def test_an_explicit_folder_with_a_trailing_slash_gives_the_resolved_path(self):
        home, project, real, parent = self.tmp(), self.tmp(), self.tmp(), self.tmp()
        link = os.path.join(parent, "link")
        os.symlink(real, link)
        got = self.hook_state_dir({"HOME": home, "KUMITE_STATE_DIR": link + os.sep}, project)
        self.assertEqual(got, os.path.realpath(real))
        self.assertFalse(os.path.islink(got))
        # a trailing slash on a symlink into a work tree is still refused
        repo = self.tmp()
        os.mkdir(os.path.join(repo, ".git"))
        bad = os.path.join(parent, "bad")
        os.symlink(repo, bad)
        got = self.hook_state_dir({"HOME": home, "KUMITE_STATE_DIR": bad + os.sep}, project)
        self.assertEqual(got, os.path.join(home, ".local", "state", "kumite", "guard"))

    def test_a_temporary_folder_that_is_a_symlink_gives_the_resolved_fallback(self):
        home, project, real, parent = self.tmp(), self.tmp(), self.tmp(), self.tmp()
        os.mkdir(os.path.join(home, ".git"))
        link = os.path.join(parent, "tmplink")
        os.symlink(real, link)
        calls = []
        from guard import cli
        base = {k: v for k, v in os.environ.items() if k not in STATE_VARS}
        base.update(HOME=home)
        with mock.patch.dict(os.environ, base, clear=True), \
                mock.patch.object(tempfile, "gettempdir", lambda: link), \
                mock.patch.object(sys, "argv", ["guard_hook.py", "--harness", "codex"]), \
                mock.patch.object(sys, "stdin", io.StringIO(json.dumps({"cwd": project}))), \
                mock.patch.object(cli, "main", lambda argv: calls.append(list(argv))), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(hook.main(), 0)
        got = calls[0][calls[0].index("--state-dir") + 1]
        self.assertTrue(got.startswith(os.path.realpath(real) + os.sep))
        self.assertFalse(os.path.islink(got))

    def test_a_symlink_planted_at_the_final_temporary_entry_keeps_no_state(self):
        home, project, tmp, elsewhere = self.tmp(), self.tmp(), self.tmp(), self.tmp()
        os.mkdir(os.path.join(home, ".git"))
        who = os.getuid() if hasattr(os, "getuid") else "user"
        os.symlink(elsewhere, os.path.join(tmp, "kumite-guard-%s" % who))
        calls = []
        from guard import cli
        base = {k: v for k, v in os.environ.items() if k not in STATE_VARS}
        base.update(HOME=home)
        with mock.patch.dict(os.environ, base, clear=True), \
                mock.patch.object(tempfile, "gettempdir", lambda: tmp), \
                mock.patch.object(sys, "argv", ["guard_hook.py", "--harness", "codex"]), \
                mock.patch.object(sys, "stdin", io.StringIO(json.dumps({"cwd": project}))), \
                mock.patch.object(cli, "main", lambda argv: calls.append(list(argv))), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(hook.main(), 0)
        self.assertIn("--no-state", calls[0])
        self.assertNotIn("--state-dir", calls[0])
        self.assertEqual(os.listdir(elsewhere), [])

    def test_a_home_that_is_not_absolute_still_gives_an_absolute_state_folder(self):
        project = self.tmp()
        got = self.hook_state_dir({"HOME": "relative-home"}, project)
        self.assertTrue(os.path.isabs(got))
        self.assertTrue(got.startswith(os.path.realpath(tempfile.gettempdir())))
        self.assertFalse(got.startswith(project))

    def test_the_wrapper_end_to_end_writes_state_under_home_not_in_the_project(self):
        home, project = self.tmp(), self.tmp()
        rollout = Path(home) / "rollout.jsonl"
        rollout.write_text(json.dumps({"type": "event_msg", "payload": {"type": "token_count", "info": {
            "last_token_usage": {"input_tokens": 227001}, "model_context_window": 258400}}}) + "\n", encoding="utf-8")
        payload = {"cwd": project, "session_id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                   "transcript_path": str(rollout), "hook_event_name": "UserPromptSubmit"}
        env = {k: v for k, v in os.environ.items() if k not in STATE_VARS}
        env.update(HOME=home, CODEX_HOME=str(Path(home) / "codex"))
        r = subprocess.run([sys.executable, str(ROOT / "hooks" / "guard_hook.py"), "--harness", "codex"],
                           input=json.dumps(payload).encode(), env=env, cwd=project, capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 0)
        state = Path(home) / ".local" / "state" / "kumite" / "guard"
        self.assertTrue(state.is_dir() and any(state.rglob("*")), r.stderr.decode()[:300] + r.stdout.decode()[:300])
        self.assertEqual(os.listdir(project), [])


if __name__ == "__main__":
    unittest.main()
