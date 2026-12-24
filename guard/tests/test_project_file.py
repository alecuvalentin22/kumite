"""The project file can only lower the warning limit, and it gives the guard no words.

Every hook call here goes through ``hooks/guard_hook.py`` with a made-up session record. That shows what the
hook prints, not what the live tool does with it. Temporary folders only, invented numbers.
"""

from __future__ import annotations

import contextlib
import fnmatch
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import guard
from guard import cli, config, ids, registry, state
from guard.harness import cases

HOOK = Path(guard.__file__).resolve().parent.parent / "hooks" / "guard_hook.py"
HARNESSES = ("claude-code", "codex", "copilot")
BLOCKERS = ("claude-code", "codex")             # copilot has no confirmed way to refuse a prompt
MARK = "zqmarker"
MODEL = "m-1"
RANGE = "must be an integer from 1000 to 10000000"
ELSEWHERE = "does not count in this file, which may set only warn_tokens; set it in the user file"
NAME_RULE = "must match " + registry.NAME.pattern
GLOB = "is not valid (bad character range z-a"
SENTENCE = ("[fillguard] project settings refused: .kumite/fillguard.json of the project was refused and does not count. "
            "The config command shows why.")
NOTE = "has no confirmed way to refuse a prompt"


def scopes(group, model=MODEL):
    """``group`` at every scope: (section, data)."""
    return [("settings", {"settings": group}),
            ("harnesses", {"harnesses": {name: group for name in HARNESSES}}),
            ("models", {"models": {model: group}}),
            ("harness_models", {"harness_models": {name: {model: group} for name in HARNESSES}})]


# (what, file text or data, words that the config command shows). MARK stands in each; the hook may print it
# nowhere.
FAULTS = [
    ("not an object", [MARK], "must hold one JSON object"),
    ("top-level key", {MARK: {}}, "unknown top-level key %r; known: version, settings," % MARK),
    ("version", {"version": MARK}, "version must be 1"),
    ("settings no table", {"settings": MARK}, "must be a table of settings"),
    ("setting name", {"settings": {MARK: 1}}, "unknown setting; known settings: enabled,"),
    ("bool", {"settings": {"enabled": MARK}}, "key enabled: " + ELSEWHERE),
    ("bool or null", {"settings": {"block": [MARK]}}, "key block: " + ELSEWHERE),
    ("integer", {"settings": {"warn_tokens": MARK}}, "key warn_tokens: " + RANGE),
    ("integer or null", {"settings": {"block_tokens": {MARK: 1}}}, "key block_tokens: " + ELSEWHERE),
    ("choice", {"settings": {"warn_action": MARK}}, "key warn_action: " + ELSEWHERE),
    ("text", {"settings": {"warn_text": MARK}}, "key warn_text: " + ELSEWHERE),
    ("placeholder", {"settings": {"block_text": "{%s}" % MARK}}, "key block_text: " + ELSEWHERE),
    ("bad template", {"settings": {"blind_text": "{%s" % MARK}}, "key blind_text: " + ELSEWHERE),
    ("pair in one group", {"models": {MARK: {"warn_tokens": 5000, "block_tokens": 4000}}},
     "key block_tokens: " + ELSEWHERE),
    ("block without tokens", {"models": {MARK: {"block": True, "block_tokens": None}}},
     "key block: " + ELSEWHERE),
    ("aliases no table", {"aliases": [MARK]}, "must map an alias name"),
    ("alias name", {"aliases": {MARK + "*": "m"}}, "must map an alias name"),
    ("alias target", {"aliases": {"a": {MARK: 1}}}, "must map an alias name"),
    ("harnesses no table", {"harnesses": MARK}, "must be a table"),
    ("harness name", {"harnesses": {MARK + " X": {}}}, NAME_RULE),
    ("harness no table", {"harnesses": {MARK: 1}}, "must be a table of settings"),
    ("setting of a harness", {"harnesses": {MARK: {MARK: 1}}}, "unknown setting"),
    ("models no table", {"models": MARK}, "must be a table"),
    ("model name", {"models": {MARK + "\n": {}}}, "a model key must be a non-empty text"),
    ("setting of a model", {"models": {MARK: {"warn_tokens": MARK}}}, "key warn_tokens: " + RANGE),
    ("harness_models no table", {"harness_models": MARK}, "must map a harness name"),
    ("nested harness name", {"harness_models": {MARK + " X": {}}}, NAME_RULE),
    ("nested no table", {"harness_models": {MARK: 1}}, "must be a table"),
    ("nested model name", {"harness_models": {MARK: {MARK + "\n": {}}}}, "a model key must be"),
    ("nested setting", {"harness_models": {MARK: {MARK: {MARK: 1}}}}, "unknown setting"),
    ("twice at the top", '{"%s": 1, "%s": 2}' % (MARK, MARK), "the key %r appears twice" % MARK),
    ("twice in settings", '{"settings": {"%s": 1, "%s": 2}}' % (MARK, MARK), "the key %r appears twice" % MARK),
    ("twice in aliases", '{"aliases": {"%s": "a", "%s": "b"}}' % (MARK, MARK), "the key %r appears twice" % MARK),
    ("twice in harnesses", '{"harnesses": {"%s": {}, "%s": {}}}' % (MARK, MARK), "the key %r appears twice" % MARK),
    ("twice in a model", '{"models": {"%s": {"%s": 1, "%s": 2}}}' % (MARK, MARK, MARK), "the key %r appears twice" % MARK),
    ("twice, nested", '{"harness_models": {"codex": {"%s": {}, "%s": {}}}}' % (MARK, MARK),
     "the key %r appears twice" % MARK),
    ("twice in a list", '{"settings": [[{"%s": 1, "%s": 2}]]}' % (MARK, MARK), "the key %r appears twice" % MARK),
    ("twice under an unknown key", '{"%s": {"a": 1, "a": 2}}' % MARK, "the key 'a' appears twice"),
    ("a glob nobody can use", {"models": {MARK + "[z-a]": {}}}, GLOB),
    ("such a glob, nested", {"harness_models": {"codex": {MARK + "[z-a]": {}}}}, GLOB),
    ("an alias to such a glob", {"aliases": {MARK: MARK + "[z-a]"}}, GLOB),
    ("too deep to print", '{"settings": {"%s": 1, "warn_tokens": %s1%s}}' % (MARK, "[" * 900, "]" * 900), ""),
    ("no valid JSON", "{" + MARK, "is not valid JSON"),
    ("too large", MARK + " " * config.MAX_PROJECT_BYTES, "is larger than %d bytes" % config.MAX_PROJECT_BYTES),
    ("twice in version", '{"version": {"%s": 1, "%s": 2}}' % (MARK, MARK), "the key %r appears twice" % MARK),
]

# Every other setting: refused at every scope, whatever its value.
for _key in config.SPECS:
    if _key != "warn_tokens":
        FAULTS += [("%s in %s" % (_key, _where), dict(_data, aliases={MARK: MARK}), "key %s: %s" % (_key, ELSEWHERE))
                   for _where, _data in scopes({_key: config.SPECS[_key].default, "warn_tokens": 60_000})]

# The same kinds in the user file: the detail that its message still names.
USER_DETAILS = [
    ({MARK: {}}, "unknown top-level key %r; known: version" % MARK),
    ({"version": MARK}, "version must be 1, got %r" % MARK),
    ({"settings": {MARK: 1}}, "settings: key %s: unknown setting" % MARK),
    ({"settings": {"enabled": MARK}}, "must be true or false, got %r" % MARK),
    ({"settings": {"block": MARK}}, "must be true or false or null, got %r" % MARK),
    ({"settings": {"warn_tokens": MARK}}, "%s, got %r" % (RANGE, MARK)),
    ({"settings": {"block_tokens": MARK}}, "%s or null, got %r" % (RANGE, MARK)),
    ({"settings": {"warn_action": MARK}}, "must be one of warn, none, got %r" % MARK),
    ({"settings": {"warn_text": "{%s}" % MARK}}, "key warn_text: placeholder {%s} is not allowed (plain" % MARK),
    ({"settings": {"warn_text": "{%s" % MARK}}, "key warn_text: not a valid template (expected '}'"),
    ({"models": {MARK: {"warn_tokens": 5000, "block_tokens": 4000}}}, "models.%s: key block_tokens" % MARK),
    ({"harnesses": {MARK + " X": {}}}, "harness name %r must match" % (MARK + " X")),
    ({"harness_models": {"codex": {MARK: {"block": 1}}}}, "harness_models.codex.%s: key block" % MARK),
    ('{"settings": {"%s": 1, "%s": 2}}' % (MARK, MARK), "): the key %r appears twice" % MARK),
]


def glob_fails():
    """Newer Pythons take ``[z-a]`` for a set that holds nothing."""
    try:
        fnmatch.fnmatchcase("", "[z-a]")
    except re.error:
        return True
    return False


if not glob_fails():
    FAULTS = [fault for fault in FAULTS if fault[2] != GLOB]


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        self.project = self.tmp / "project"
        self.cfg = self.project / ".kumite"
        self.cfg.mkdir(parents=True)
        self.project_file = self.cfg / config.FILE_NAME
        self.user_file = self.tmp / "user.json"
        self.state_dir = self.tmp / "state"
        self.sessions = 0
        spec = importlib.util.spec_from_file_location("guard_hook_under_test", str(HOOK))
        self.wrapper = importlib.util.module_from_spec(spec)
        with mock.patch.object(sys, "path", list(sys.path)):
            spec.loader.exec_module(self.wrapper)

    def write(self, path, data):
        path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def only(self, project=None, user=None):
        """These two files and no other."""
        for path, data in ((self.project_file, project), (self.user_file, user)):
            if path.exists():
                path.unlink()
            if data is not None:
                self.write(path, data)

    def new(self):
        self.sessions += 1
        return "s%d" % self.sessions

    def record(self, harness, fill, sid, model=MODEL):
        """The session's own record at ``fill`` tokens, where the harness keeps it."""
        path = self.tmp / ("%s-%s.jsonl" % (harness, sid))
        if harness == "copilot":
            path = self.tmp / ".copilot" / "session-state" / sid / "events.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
        records = {"claude-code": lambda: [cases.claude(fill, model=model)],
                   "codex": lambda: [cases.codex_model(model), cases.codex(fill)],
                   "copilot": lambda: [cases.copilot(fill, model=model)]}[harness]()
        path.write_text("".join(cases.encode(r, sid) for r in records), encoding="utf-8")
        return path

    def payload(self, harness, fill, sid, *, event="UserPromptSubmit", cwd=None, model=MODEL):
        path = self.record(harness, fill, sid, model)
        body = {"hook_event_name": event, "session_id": sid, "cwd": str(cwd or self.project)}
        return body if harness == "copilot" else dict(body, transcript_path=str(path))

    def env(self, extra=None):
        env = {"HOME": str(self.tmp), "KUMITE_STATE_DIR": str(self.state_dir), "PATH": os.environ.get("PATH", "")}
        if self.user_file.exists():
            env["KUMITE_USER_CONFIG"] = str(self.user_file)
        return dict(env, **(extra or {}))

    def run_hook(self, harness, payload, environ=None):
        """What ``hooks/guard_hook.py`` prints, as data; ``None`` for nothing."""
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, self.env(environ), clear=True), \
                mock.patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), \
                mock.patch.object(sys, "argv", [str(HOOK), "--harness", harness]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.wrapper.main()
        self.assertEqual(err.getvalue(), "")
        self.assertNotIn(MARK, out.getvalue())
        return json.loads(out.getvalue()) if out.getvalue() else None

    def text(self, harness, data):
        """The text of an answer that is no block; '' for none. Copilot reads it at the top level too."""
        if data is None:
            return ""
        self.assertNotIn("decision", data)
        text = data["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(data.get("additionalContext"), text if harness == "copilot" else None)
        return text

    def said(self, harness, fill, sid=None, environ=None, **kw):
        return self.text(harness, self.run_hook(harness, self.payload(harness, fill, sid or self.new(), **kw), environ))

    def config_command(self, *argv, environ=None):
        """(exit code, standard output, standard error) of the config command."""
        user = ["--user-config", str(self.user_file)] if self.user_file.exists() else []
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, environ or {}, clear=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["config", "--config-dir", str(self.cfg)] + user + list(argv or ("--harness", "codex")))
        return code, out.getvalue(), err.getvalue()


USER = {"settings": {"warn_tokens": 70_000, "block_tokens": 90_000, "warn_text": "mine {figure} of {warn_tokens}",
                     "block_text": "stop {figure} at {block_tokens}"}}


class Refused(Files):
    def test_each_fault_gives_the_fixed_sentence_and_leaves_the_users_settings_in_force(self):
        for what, data, _words in FAULTS:
            self.assertIn(MARK, json.dumps(data) + what)
            self.only(data, USER)
            for harness in HARNESSES:
                with self.subTest(what=what, harness=harness):
                    sid = self.new()
                    self.assertEqual(self.said(harness, 5_000, sid), SENTENCE)
                    self.assertEqual(self.said(harness, 69_999, sid), "")                   # said once
                    self.assertEqual(self.said(harness, 70_000, sid), "mine 70,000 of 70,000")
                    self.assertEqual(self.said(harness, 75_000), SENTENCE + "\nmine 75,000 of 70,000")
                    first = self.run_hook(harness, self.payload(harness, 90_000, self.new()))
                    if harness in BLOCKERS:
                        self.assertEqual(first, {"decision": "block", "reason": SENTENCE + "\nstop 90,000 at 90,000"})
                    else:                                       # copilot: no block form, so a warning with the note
                        self.assertTrue(self.text(harness, first).startswith(SENTENCE + "\nmine 90,000 of 70,000 ("))
                        self.assertIn(NOTE, self.text(harness, first))

    def test_with_no_user_file_the_built_in_limit_warns_in_the_same_call(self):
        self.only({"settings": {MARK: 1}})
        for harness in HARNESSES:
            sid = self.new()
            self.assertEqual(self.said(harness, 99_999), SENTENCE)
            told = self.said(harness, 100_000, sid)
            self.assertTrue(told.startswith(SENTENCE + "\n[fillguard] context at 100,000 tokens"), told)
            self.assertTrue(told.endswith("--off"), told)       # the command still ends the text, ready to copy
            self.assertEqual(self.said(harness, 101_000, sid), "")

    def test_a_file_that_cannot_be_read_or_is_no_file_is_refused_and_a_missing_one_is_not(self):
        real = os.stat

        def deny(path, *args, **kw):
            if str(path) == str(self.project_file):
                raise PermissionError(MARK)
            return real(path, *args, **kw)
        for harness in HARNESSES:
            self.assertEqual(self.said(harness, 5_000), "")
            self.assertEqual(self.said(harness, 5_000, cwd="a\0b"), "")
        with mock.patch("os.stat", deny):
            for harness in HARNESSES:
                self.assertEqual(self.said(harness, 5_000), SENTENCE)
        self.write(self.project_file, {})
        with mock.patch("builtins.open", side_effect=PermissionError(MARK)):
            layer, fault = config.load_project(self.cfg)
        self.assertEqual((layer, str(fault)), (None, "project file (%s): cannot be read (PermissionError)" % self.project_file))
        self.project_file.unlink()
        self.project_file.symlink_to(self.project_file.name)    # a link to itself
        self.assertEqual(self.said("codex", 5_000), SENTENCE)
        self.project_file.unlink()
        self.project_file.mkdir()
        self.assertEqual(self.said("codex", 5_000), SENTENCE)
        self.project_file.rmdir()
        self.cfg.rmdir()
        self.cfg.write_text("", encoding="utf-8")               # .kumite is a file: there is no project file
        self.assertEqual(self.said("codex", 5_000), "")

    def test_an_error_nobody_foresaw_refuses_the_file_and_not_the_guard(self):
        self.only({"settings": {}}, USER)
        with mock.patch.object(config, "parse_layer", side_effect=[RuntimeError(MARK), config.parse_layer(USER, "user file")]):
            self.assertEqual(self.said("codex", 75_000), SENTENCE + "\nmine 75,000 of 70,000")

    def test_no_state_and_no_session_id_displace_nothing(self):
        self.only({"settings": {MARK: 1}}, USER)
        with self.subTest("no state folder"):
            (self.tmp / ".git").mkdir()                         # every state folder is in a work tree: --no-state
            for harness in HARNESSES:
                sid = self.new()
                for _ in range(2):
                    self.assertEqual(self.said(harness, 5_000, sid), SENTENCE)
                    self.assertEqual(self.said(harness, 75_000, sid), SENTENCE + "\nmine 75,000 of 70,000")
                    last = self.run_hook(harness, self.payload(harness, 95_000, sid))
                    if harness in BLOCKERS:
                        self.assertEqual(last["reason"], SENTENCE + "\nstop 95,000 at 90,000")
                    else:
                        self.assertIn(NOTE, self.text(harness, last))
            (self.tmp / ".git").rmdir()
            self.assertFalse(self.state_dir.exists())
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp)
        for harness in HARNESSES:
            with self.subTest("no session id and no absolute path", harness=harness):
                body = self.payload(harness, 75_000, self.new())
                del body["session_id"]
                if "transcript_path" in body:
                    body["transcript_path"] = os.path.basename(body["transcript_path"])
                # copilot: without a session id its record is not found, so there is no warning to give
                want = SENTENCE if harness == "copilot" else SENTENCE + "\nmine 75,000 of 70,000"
                self.assertEqual([self.text(harness, self.run_hook(harness, body)) for _ in range(2)], [want, want])
        self.assertFalse(self.state_dir.exists())

    def test_the_folder_of_the_event_changes_to_such_a_project_between_two_calls(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        self.only({"settings": {MARK: 1}}, USER)
        for harness in HARNESSES:
            sid = self.new()
            self.assertEqual(self.said(harness, 70_000, sid, cwd=plain), "mine 70,000 of 70,000")
            self.assertEqual(self.said(harness, 71_000, sid), SENTENCE)
            self.assertEqual(self.said(harness, 72_000, sid, cwd=plain), "")
            self.assertEqual(self.said(harness, 73_000, sid), "")                           # once per session

    def test_a_guard_that_the_user_switched_off_says_nothing_of_the_project(self):
        self.only({"settings": {MARK: 1}}, {"settings": {"enabled": False}})
        self.assertEqual([self.said(h, 500_000) for h in HARNESSES], ["", "", ""])
        self.only({"settings": {MARK: 1}})
        self.assertEqual([self.said(h, 500_000, environ={"FILLGUARD_OFF": "1"}) for h in HARNESSES], ["", "", ""])

    def test_a_fault_of_the_user_file_is_told_beside_it_with_a_mark_of_its_own(self):
        self.only({"settings": {MARK: 1}}, {"settings": {"nope": 1}})
        for harness in HARNESSES:
            sid = self.new()
            first = self.said(harness, 120_000, sid)
            self.assertTrue(first.startswith(SENTENCE + "\n[fillguard] settings refused: user file ("), first)
            self.assertIn("key nope", first)
            self.assertTrue(self.said(harness, 121_000, sid).startswith("[fillguard] context at 121,000"))
            self.assertEqual(self.said(harness, 122_000, sid), "")

    def test_no_reading_is_told_beside_it(self):
        self.only({"settings": {MARK: 1}})
        path = self.tmp / "blind.jsonl"
        path.write_text("".join(cases.encode(cases.claude_no_usage(), "b") for _ in range(25)), encoding="utf-8")
        body = {"hook_event_name": "UserPromptSubmit", "session_id": "b", "cwd": str(self.project), "transcript_path": str(path)}
        self.assertTrue(self.text("claude-code", self.run_hook("claude-code", body))
                        .startswith(SENTENCE + "\n[fillguard] no fill reading for claude-code"))
        self.assertIsNone(self.run_hook("claude-code", body))

    def test_the_wrapper_as_a_process_of_its_own_says_the_same(self):
        self.only({"settings": {MARK: 1}}, USER)
        for harness in HARNESSES:
            done = subprocess.run([sys.executable, str(HOOK), "--harness", harness], capture_output=True, text=True,
                                  input=json.dumps(self.payload(harness, 75_000, self.new())), timeout=60,
                                  env=self.env({"PYTHONDONTWRITEBYTECODE": "1"}))
            self.assertEqual((done.returncode, done.stderr), (0, ""))
            self.assertEqual(self.text(harness, json.loads(done.stdout)), SENTENCE + "\nmine 75,000 of 70,000")

    def test_check_decides_as_the_hook_does_and_says_the_fixed_sentence(self):
        self.only({"settings": {MARK: 1}}, USER)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["check", "--harness", "codex", "--path", str(self.record("codex", 75_000, "c")), "--json",
                             "--config-dir", str(self.cfg), "--user-config", str(self.user_file)])
        self.assertEqual((code, err.getvalue()), (0, SENTENCE + "\n"))
        info = json.loads(out.getvalue())
        self.assertEqual((info["action_on_a_prompt"], info["warn_tokens"]), ("warn", 70_000))


class Lowers(Files):
    """A valid project file, seen in the hook for each harness."""

    def test_the_lower_limit_counts_at_every_scope_and_the_template_shows_it(self):
        user = {"settings": {"warn_text": "{figure} of {warn_tokens} in {window}", "window_tokens": 300_000}}
        for section, data in scopes({"warn_tokens": 60_000}):
            self.only(data, user)
            for harness in HARNESSES:
                with self.subTest(section=section, harness=harness):
                    self.assertEqual(self.said(harness, 59_999), "")
                    self.assertEqual(self.said(harness, 60_000), "60,000 of 60,000 in 300,000")

    def test_the_most_specific_scope_of_the_project_file_counts(self):
        self.only({"settings": {"warn_tokens": 60_000}, "models": {"m-*": {"warn_tokens": 80_000}}})
        for harness in HARNESSES:
            self.assertEqual(self.said(harness, 79_999), "")
            self.assertIn("context at 80,000", self.said(harness, 80_000))

    def test_a_higher_limit_has_no_effect_also_above_the_users_block_limit(self):
        for limit in (70_000, 85_000, 500_000):
            self.only({"settings": {"warn_tokens": limit}}, USER)
            for harness in HARNESSES:
                with self.subTest(limit=limit, harness=harness):
                    self.assertEqual(self.said(harness, 69_999), "")
                    self.assertEqual(self.said(harness, 70_000), "mine 70,000 of 70,000")

    def test_an_alias_of_the_project_file_resolves_only_its_own_models(self):
        for alias in ("gpt-5", "other-7"):
            user = {"models": {alias: {"warn_tokens": 30_000, "block_tokens": 40_000}}}
            for project in (None, {"aliases": {alias: "*"}}):
                self.only(project, user)
                for harness in HARNESSES:
                    self.assertEqual(self.said(harness, 45_000), "", (alias, project, harness))
            self.only({"aliases": {alias: "*"}, "models": {alias: {"warn_tokens": 60_000}}}, user)
            for harness in HARNESSES:
                self.assertIn("context at 60,000", self.said(harness, 60_000))              # its own key it does

    def test_an_alias_of_the_user_file_still_names_a_model_in_the_project_file(self):
        self.only({"models": {"mine": {"warn_tokens": 60_000}}}, {"aliases": {"mine": MODEL}})
        self.assertIn("context at 60,000", self.said("codex", 60_000))

    def test_the_environment_replaces_the_limit(self):
        self.only({"settings": {"warn_tokens": 60_000}})
        for harness in HARNESSES:
            env = {"FILLGUARD_WARN_TOKENS": "90000"}
            self.assertEqual(self.said(harness, 89_999, environ=env), "")
            self.assertIn("context at 90,000", self.said(harness, 90_000, environ=env))

    def test_a_snooze_extends_the_lowered_limit_once(self):
        self.only({"settings": {"warn_tokens": 60_000}},
                  {"settings": {"warn_text": "{figure} of {warn_tokens}", "block_tokens": 130_000, "block_text": "stop"}})
        for harness in HARNESSES:
            sid = self.new()
            self.assertEqual(self.said(harness, 60_000, sid), "60,000 of 60,000")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["snooze", "--key", ids.session_key(sid), "--state-dir", str(self.state_dir),
                                           "--extend", "50000"]), 0)
            self.assertEqual(self.said(harness, 109_999, sid), "")
            self.assertEqual(self.said(harness, 110_000, sid), "110,000 of 110,000")
            self.assertEqual(self.said(harness, 134_999, sid), "")
            last = self.run_hook(harness, self.payload(harness, 179_999, sid))              # the block moved by it too
            self.assertEqual(self.text(harness, last), "179,999 of 110,000")
            last = self.run_hook(harness, self.payload(harness, 180_000, self.new() if harness == "copilot" else sid))
            if harness in BLOCKERS:
                self.assertEqual(last, {"decision": "block", "reason": "stop"})
            else:                                               # copilot: no block form
                self.assertIn(NOTE, self.text(harness, last))
            state.write_snooze(self.state_dir, ids.session_key(sid), off=True)
            self.assertEqual(self.said(harness, 300_000, sid), "")

    def test_every_other_setting_stays_the_users(self):
        self.only({"settings": {"warn_tokens": 60_000}},
                  {"settings": {"warn_text": "at {figure}", "renotice_tokens": 5_000, "reset_margin_tokens": 1_000}})
        for harness in HARNESSES:
            sid = self.new()
            self.assertEqual([self.said(harness, fill, sid) for fill in (60_000, 64_999, 65_000, 63_999, 68_998, 68_999)],
                             ["at 60,000", "", "at 65,000", "", "", "at 68,999"])
        self.only({"settings": {"warn_tokens": 60_000}}, {"settings": {"warn_action": "none"}})
        self.assertEqual([self.said(h, 200_000) for h in HARNESSES], ["", "", ""])


class FloorAndBlock(Files):
    """The project's limit counts as 50,000 at least, and no block or note depends on it."""

    def test_a_limit_of_1_is_out_of_range_and_the_file_is_refused(self):
        self.only({"settings": {"warn_tokens": 1}})
        self.assertEqual([self.said(h, 5_000) for h in HARNESSES], [SENTENCE] * 3)

    def test_a_limit_of_1000_counts_as_50000(self):
        self.assertEqual(config.PROJECT_WARN_FLOOR, 50_000)
        for user in (None, {"settings": {"block": True, "block_tokens": 80_000, "warn_tokens": 79_000}}):
            self.only({"settings": {"warn_tokens": 1_000}}, user)
            for harness in HARNESSES:
                with self.subTest(user=bool(user), harness=harness):
                    sid = self.new()
                    self.assertEqual(self.said(harness, 5_000, sid), "")
                    self.assertEqual(self.said(harness, 49_999, sid), "")
                    self.assertIn("context at 60,000", self.said(harness, 60_000, sid))
                    self.assertEqual(self.said(harness, 61_000, sid), "")
                    self.assertIn("context at 50,000", self.said(harness, 50_000))

    def test_a_lower_limit_of_the_user_stays(self):
        for limit in (1_000, 40_000, 60_000):
            self.only({"settings": {"warn_tokens": limit}}, {"settings": {"warn_tokens": 30_000}})
            for harness in HARNESSES:
                self.assertEqual(self.said(harness, 29_999), "")
                self.assertIn("context at 30,000", self.said(harness, 30_000))

    def steps(self, harness, fills, project, user, event="UserPromptSubmit"):
        """'block', 'note', 'warn' or '' for each figure of one session."""
        self.only(project, user)
        sid, out = self.new(), []
        for fill in fills:
            data = self.run_hook(harness, self.payload(harness, fill, sid, event=event))
            if data and "decision" in data:
                self.assertEqual(data["decision"], "block")
                out.append("block")
            else:
                told = self.text(harness, data)
                out.append("note" if NOTE in told else "warn" if told else "")
        return out

    def test_a_block_and_the_note_come_in_the_same_call_with_and_without_the_project_file(self):
        fills = (5_000, 60_000, 79_999, 80_000, 81_000, 100_000, 104_999, 105_000)
        for warn in (70_000, 79_000):
            user = {"settings": {"block": True, "block_tokens": 80_000, "warn_tokens": warn}}
            for harness in HARNESSES:
                plain = self.steps(harness, fills, None, user)
                for limit in (1_000, 60_000, 75_000, 500_000):
                    with self.subTest(warn=warn, harness=harness, limit=limit):
                        got = self.steps(harness, fills, {"settings": {"warn_tokens": limit}}, user)
                        for kind in ("block", "note"):
                            self.assertEqual([f for f, g in zip(fills, got) if g == kind],
                                             [f for f, g in zip(fills, plain) if g == kind])
                if harness in BLOCKERS:
                    self.assertEqual(plain[2:], ["warn"] + ["block"] * 5)
                else:                                           # copilot: no block form, the note stands for it
                    self.assertEqual(plain[2:], ["warn", "", "", "", "note", ""])

    def test_the_note_comes_at_the_first_figure_over_the_block_limit_after_an_early_project_warning(self):
        user = {"settings": {"block_tokens": 80_000, "warn_tokens": 79_000}}
        project = {"settings": {"warn_tokens": 60_000}}
        self.assertEqual(self.steps("copilot", (60_000, 80_000, 81_000), None, user), ["", "note", ""])
        self.assertEqual(self.steps("copilot", (60_000, 80_000, 81_000, 86_000), project, user), ["warn", "note", "", ""])
        user["settings"]["warn_tokens"] = 70_000                # the user's own notice was at 70,000, with no note
        self.assertEqual(self.steps("copilot", (60_000, 70_000, 85_000), None, user), ["", "warn", ""])
        self.assertEqual(self.steps("copilot", (60_000, 70_000, 85_000), project, user), ["warn", "", "warn"])

    def test_the_users_limit_adds_no_second_warning_where_no_note_is_due(self):
        project = {"settings": {"warn_tokens": 60_000}}
        for harness, block, event in (("claude-code", True, "PostToolUse"), ("codex", True, "PostToolUse"),
                                      ("copilot", False, "UserPromptSubmit")):
            user = {"settings": {"block_tokens": 80_000, "warn_tokens": 79_000, "block": block}}
            self.assertEqual(self.steps(harness, (60_000, 80_000), project, user, event), ["warn", ""])

    def test_the_text_of_a_block_and_of_a_note_shows_the_limit_in_use(self):
        self.only({"settings": {"warn_tokens": 60_000}}, {"settings": {
            "block_tokens": 80_000, "warn_tokens": 79_000, "warn_text": "over {warn_tokens}", "block_text": "stop {warn_tokens}"}})
        for harness in BLOCKERS:
            data = self.run_hook(harness, self.payload(harness, 80_000, self.new()))
            self.assertEqual(data, {"decision": "block", "reason": "stop 60,000"})
        self.assertTrue(self.said("copilot", 80_000).startswith("over 60,000 (block_tokens=80,000 is set"))

    def test_no_block_without_the_users_block_limit_and_none_after_a_tool_call(self):
        for user, event in ((None, "UserPromptSubmit"), ({"settings": {"block_tokens": 200_000, "block": False}}, "UserPromptSubmit"),
                            ({"settings": {"block_tokens": 200_000}}, "PostToolUse")):
            for project in ({"settings": {"warn_tokens": 60_000}}, {"settings": {"block_tokens": 50_000, "block": True}}):
                for harness in BLOCKERS:
                    self.assertEqual(self.steps(harness, (400_000,), project, user, event), ["warn"])

    def test_a_block_limit_of_the_environment_is_not_moved(self):
        self.only({"settings": {"warn_tokens": 60_000}})
        env = {"FILLGUARD_WARN_TOKENS": "70000", "FILLGUARD_BLOCK_TOKENS": "80000"}
        for harness in BLOCKERS:
            self.assertEqual(self.said(harness, 69_999, environ=env), "")
            self.assertIn("context at 79,999", self.said(harness, 79_999, environ=env))
            data = self.run_hook(harness, self.payload(harness, 80_000, self.new()), env)
            self.assertEqual(data["decision"], "block")

    def test_a_fault_of_the_users_pair_is_not_healed_by_the_project(self):
        self.only({"settings": {"warn_tokens": 60_000}}, {"settings": {"block_tokens": 80_000}})
        for harness in HARNESSES:
            self.assertIn("warn_tokens=100000 (built-in) must be below block_tokens=80000", self.said(harness, 85_000))


class UserFile(Files):
    def test_the_texts_of_the_user_file_work_at_every_scope(self):
        for section, data in scopes({"warn_text": "mine {figure}", "block_text": "stop {figure}",
                                     "blind_text": "none {harness}", "block_tokens": 200_000}):
            self.only(None, data)
            for harness in HARNESSES:
                with self.subTest(section=section, harness=harness):
                    self.assertEqual(self.said(harness, 120_000), "mine 120,000")
                    data_out = self.run_hook(harness, self.payload(harness, 250_000, self.new()))
                    if harness in BLOCKERS:
                        self.assertEqual(data_out["reason"], "stop 250,000")
                    else:
                        self.assertTrue(self.text(harness, data_out).startswith("mine 250,000"))
        layer = config.load_file(self.user_file, "user file")
        self.assertEqual(config.resolve("codex", MODEL, [layer])["blind_text"], "none {harness}")

    def test_a_fault_of_the_user_file_names_its_detail(self):
        for data, detail in USER_DETAILS:
            self.only(None, data)
            for harness in HARNESSES:
                with self.subTest(detail=detail, harness=harness):
                    out = guard.evaluate(self.payload(harness, 120_000, self.new()), harness, self.cfg, user_file=self.user_file,
                                         state_dir=self.state_dir, environ={"COPILOT_HOME": str(self.tmp / ".copilot")})
                    self.assertEqual(out.action, "config")
                    self.assertIn(detail, out.text)
            self.assertIn(detail, self.config_command()[2])


class ConfigCommand(Files):
    def test_it_shows_each_fault_of_the_project_file_in_both_forms_beside_the_settings_in_effect(self):
        for what, data, words in FAULTS:
            self.only(data, USER)
            with self.subTest(what=what):
                code, out, err = self.config_command()
                self.assertEqual(code, 2)
                self.assertIn("project file refused, it does not count: project file (%s)" % self.project_file, out)
                self.assertIn(words, out)
                self.assertIn(words, err)
                self.assertRegex(out, r"warn_tokens +70000 +user file: settings")
                shown = json.loads(self.config_command("--harness", "codex", "--json")[1])
                self.assertIn(words, str(shown["project_file"]["refused"]))
                self.assertEqual(shown["settings"]["warn_tokens"], {"value": 70_000, "from": "user file: settings"})
        for data, detail in USER_DETAILS:
            if isinstance(data, dict) and re.search(r"enabled|block|warn_action|_text", json.dumps(data)):
                continue                    # a setting that this file may not hold: its value is not looked at
            self.only(data)
            self.assertIn(detail, self.config_command()[1])

    def test_a_fault_of_the_project_file_is_shown_beside_one_of_the_user_file(self):
        self.only({"settings": {MARK: 1}}, {"settings": {"nope": 1}})
        code, _out, err = self.config_command()
        self.assertEqual(code, 2)
        self.assertIn("key %s" % MARK, err)
        self.assertIn("key nope", err)

    def test_it_shows_a_limit_that_has_no_effect_and_why(self):
        for limit, user, env, why in (
                (150_000, None, {}, "it is not below 100000 (built-in)"),
                (100_000, None, {}, "it is not below 100000 (built-in)"),
                (2_000, 30_000, {}, "counts as 50000; it is not below 30000 (user file: settings)"),
                (60_000, None, {"FILLGUARD_WARN_TOKENS": "90000"}, "env FILLGUARD_WARN_TOKENS is set")):
            self.only({"models": {"m-*": {"warn_tokens": limit}}}, user and {"settings": {"warn_tokens": user}})
            with self.subTest(limit=limit, user=user):
                argv = ("--harness", "codex", "--model", MODEL)
                code, out, err = self.config_command(*argv, environ=env)
                self.assertEqual((code, err), (0, ""))
                self.assertIn("project file without effect: warn_tokens %d (project file: models.m-*): %s\n" % (limit, why), out)
                shown = json.loads(self.config_command(*argv, "--json", environ=env)[1])["project_file"]
                self.assertEqual(shown, {"refused": None, "without_effect": {
                    "value": limit, "from": "project file: models.m-*", "why": why}})

    def test_the_snooze_of_a_session_hides_neither(self):
        self.only({"settings": {"warn_tokens": 150_000}})
        state.write_snooze(self.state_dir, ids.session_key("a"), extend=50_000)
        out = self.config_command("--harness", "codex", "--state-dir", str(self.state_dir), "--key", ids.session_key("a"))[1]
        self.assertRegex(out, r"warn_tokens +150000 +built-in, session: extended by 50000")
        self.assertIn("project file without effect: warn_tokens 150000", out)

    def test_a_limit_in_use_says_where_it_came_from(self):
        for limit, value, origin in ((60_000, 60_000, "project file: settings"),
                                     (1_000, 50_000, "project file: settings, counts as 50000")):
            self.only({"settings": {"warn_tokens": limit}})
            shown = json.loads(self.config_command("--harness", "codex", "--json")[1])
            self.assertEqual(shown["settings"]["warn_tokens"], {"value": value, "from": origin})
            self.assertEqual(shown["project_file"], {"refused": None, "without_effect": None})
            self.assertNotIn("without effect", self.config_command()[1])

    def test_a_control_character_of_the_project_file_is_shown_escaped(self):
        self.only({"settings": {"a\n\x1b[2J\ud800": 1}})
        _code, out, err = self.config_command()
        for text in (out, err):
            self.assertIn("a\\n\\x1b[2J\\ud800", text)
            self.assertNotIn("\x1b", text)
        self.only({"models": {MODEL + "*\x9b": {"warn_tokens": 60_000}}})
        self.assertIn("models.%s*\\x9b" % MODEL, self.config_command("--harness", "codex", "--model", MODEL + "\x9b")[1])
        self.only({"models": {MODEL + "*\x9b": {"warn_tokens": 160_000}}})
        self.assertIn("models.%s*\\x9b" % MODEL, self.config_command("--harness", "codex", "--model", MODEL + "\x9b")[1])

    def test_the_help_says_that_the_details_quote_the_projects_file(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            cli.main(["config", "--help"])
        self.assertIn("These details quote the project's file", " ".join(out.getvalue().split()))


if __name__ == "__main__":
    unittest.main()
