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
import random
import re
import stat
import subprocess
import sys
import tempfile
import threading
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
SENTENCE = ("[fillguard] project settings refused: .kumite/fillguard.json of the project was refused and does not count, "
            "and the config command shows why.")
NOTE = "has no confirmed way to refuse a prompt"
ROOT = os.name == "nt" or getattr(os, "geteuid", lambda: 1)() == 0      # nothing is unreadable for this user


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
    ("a switch it may not hold", {"settings": {"enabled": MARK}}, "key enabled: " + ELSEWHERE),
    ("a block switch it may not hold", {"settings": {"block": [MARK]}}, "key block: " + ELSEWHERE),
    ("integer", {"settings": {"warn_tokens": MARK}}, "key warn_tokens: " + RANGE),
    ("a block limit it may not hold", {"settings": {"block_tokens": {MARK: 1}}}, "key block_tokens: " + ELSEWHERE),
    ("an action it may not hold", {"settings": {"warn_action": MARK}}, "key warn_action: " + ELSEWHERE),
    ("a warning text it may not hold", {"settings": {"warn_text": MARK}}, "key warn_text: " + ELSEWHERE),
    ("a block text it may not hold", {"settings": {"block_text": "{%s}" % MARK}}, "key block_text: " + ELSEWHERE),
    ("a blind text it may not hold", {"settings": {"blind_text": "{%s" % MARK}}, "key blind_text: " + ELSEWHERE),
    ("a block limit beside a warning limit", {"models": {MARK: {"warn_tokens": 5000, "block_tokens": 4000}}},
     "key block_tokens: " + ELSEWHERE),
    ("a block switch in a model", {"models": {MARK: {"block": True, "block_tokens": None}}},
     "key block: " + ELSEWHERE),
    ("aliases no table", {"aliases": [MARK]}, "must map an alias name"),
    ("alias name", {"aliases": {MARK + "*": "m"}}, "must map an alias name"),
    ("alias target", {"aliases": {"a": {MARK: 1}}}, "must map an alias name"),
    ("harnesses no table", {"harnesses": MARK}, "harnesses: must be a table"),
    ("harness name", {"harnesses": {MARK + " X": {}}}, NAME_RULE),
    ("harness no table", {"harnesses": {MARK: 1}}, "must be a table of settings"),
    ("setting of a harness", {"harnesses": {MARK: {MARK: 1}}}, "unknown setting"),
    ("models no table", {"models": MARK}, "models: must be a table"),
    ("model name", {"models": {MARK + "\n": {}}}, "a model key must be a non-empty text"),
    ("setting of a model", {"models": {MARK: {"warn_tokens": MARK}}}, "key warn_tokens: " + RANGE),
    ("harness_models no table", {"harness_models": MARK}, "must map a harness name"),
    ("nested harness name", {"harness_models": {MARK + " X": {}}}, NAME_RULE),
    ("nested no table", {"harness_models": {MARK: 1}}, "harness_models.%s: must be a table" % MARK),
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
    ("a deeply nested value", '{"settings": {"warn_tokens": %s"%s"%s}}' % ("[" * 100, MARK, "]" * 100),
     "key warn_tokens: %s, got %s'%s'" % (RANGE, "[" * 100, MARK)),
    ("no valid JSON", "{" + MARK, "is not valid JSON"),
    ("too large", MARK + " " * 16384, "is larger than 16384 bytes"),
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
    ({"aliases": {MARK + "*": "m"}}, "): aliases: must map an alias name (no wildcard) to a model id or glob"),
    ({"harness_models": {"codex": {MARK: {"block": 1}}}}, "harness_models.codex.%s: key block" % MARK),
    ('{"settings": {"%s": 1, "%s": 2}}' % (MARK, MARK), "): the key %r appears twice" % MARK),
]


MATCH = fnmatch.fnmatchcase


def match(name, pattern):
    """Stands in for ``fnmatch.fnmatchcase``: some Pythons cannot compile ``[z-a]``, others take it for an empty set."""
    if "[z-a]" in pattern:
        raise re.error("bad character range z-a")
    return MATCH(name, pattern)


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(os.path.realpath(tmp.name))
        globs = mock.patch("fnmatch.fnmatchcase", match)
        globs.start()
        self.addCleanup(globs.stop)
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
        env = {"HOME": str(self.tmp), "USERPROFILE": str(self.tmp), "KUMITE_STATE_DIR": str(self.state_dir),
               "PATH": os.environ.get("PATH", "")}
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
        return data["additionalContext"] if harness == "copilot" else text

    def said(self, harness, fill, sid=None, environ=None, **kw):
        return self.text(harness, self.run_hook(harness, self.payload(harness, fill, sid or self.new(), **kw), environ))

    def traced(self, code, argv, env, payload=None):
        """What ``cli.main(argv)`` does, in order: ``code`` appends to ``seen``, and each open of a project file does.

        In a process of its own: an audit hook sees each open, whatever call makes it, and cannot be taken away again."""
        code = ("import json, os, sys\n"
                "from guard import cli, config\n"
                "seen = []\n"
                "def opened(event, args):\n"
                "    if event == 'open' and isinstance(args[0], (str, bytes)) and os.path.basename(os.fsdecode(args[0])) == 'fillguard.json':\n"
                "        seen.append('project file')\n"
                + code +
                "sys.addaudithook(opened)\n"
                "cli.main(sys.argv[1:])\n"
                "sys.stderr.write('\\n' + json.dumps(seen))\n")
        done = subprocess.run([sys.executable, "-c", code] + argv, capture_output=True, text=True, timeout=60, cwd=str(self.tmp),
                              input=json.dumps(payload), env=dict(env, PYTHONPATH=str(HOOK.parent.parent), PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stderr.splitlines()[-1])

    def said_in_time(self, harness, fill, environ=None, **kw):
        """``said`` in a process of its own with a time limit: a wrong version that waits for a pipe fails, it does not hang."""
        try:
            done = subprocess.run([sys.executable, str(HOOK), "--harness", harness], capture_output=True, text=True, timeout=20,
                                  input=json.dumps(self.payload(harness, fill, self.new(), **kw)),
                                  env=dict(self.env(environ), PYTHONDONTWRITEBYTECODE="1"))
        except subprocess.TimeoutExpired:
            self.fail("the hook waits for a pipe")
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return self.text(harness, json.loads(done.stdout) if done.stdout else None)

    def config_command(self, *argv, environ=None):
        """(exit code, standard output, standard error) of the config command."""
        user = ["--user-config", str(self.user_file)] if self.user_file.exists() else []
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, environ or {}, clear=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["config", "--config-dir", str(self.cfg)] + user + list(argv or ("--harness", "codex")))
        return code, out.getvalue(), err.getvalue()

    def tree(self, folder):
        """{path: (kind, size, modification time)} of the folder and every entry below it; links are not followed.

        What cannot be listed or looked at is an error, never a missing entry."""
        def look(info):
            return stat.S_IFMT(info.st_mode), info.st_size, info.st_mtime_ns
        found, todo = {str(folder): look(os.lstat(str(folder)))}, [str(folder)]
        while todo:
            with os.scandir(todo.pop()) as entries:
                for entry in entries:
                    found[entry.path] = look(entry.stat(follow_symlinks=False))
                    if stat.S_ISDIR(found[entry.path][0]):
                        todo.append(entry.path)
        return found


USER = {"settings": {"warn_tokens": 70_000, "block_tokens": 90_000, "warn_text": "mine {figure} of {warn_tokens}",
                     "block_text": "stop {figure} at {block_tokens}"}}


class Refused(Files):
    def in_force(self, harness, **kw):
        """With USER as the user file: the fixed sentence once, and the user's own warning, text and block when due."""
        sid = self.new()
        self.assertEqual(self.said(harness, 5_000, sid, **kw), SENTENCE)
        self.assertEqual(self.said(harness, 69_999, sid, **kw), "")                             # said once
        self.assertEqual(self.said(harness, 70_000, sid, **kw), "mine 70,000 of 70,000")
        self.assertEqual(self.said(harness, 75_000, **kw), SENTENCE + "\nmine 75,000 of 70,000")
        first = self.run_hook(harness, self.payload(harness, 90_000, self.new(), **kw))
        if harness in BLOCKERS:
            self.assertEqual(first, {"decision": "block", "reason": SENTENCE + "\nstop 90,000 at 90,000"})
        else:                                                   # copilot: no block form, so a warning with the note
            self.assertTrue(self.text(harness, first).startswith(SENTENCE + "\nmine 90,000 of 70,000 ("))
            self.assertIn(NOTE, self.text(harness, first))

    def test_each_fault_gives_the_fixed_sentence_and_leaves_the_users_settings_in_force(self):
        for what, data, words in FAULTS:
            self.assertIn(MARK, json.dumps(data) + what)
            self.assertNotEqual(words, "", what)
            self.only(data, USER)
            for harness in HARNESSES:
                with self.subTest(what=what, harness=harness):
                    self.in_force(harness)

    def test_the_fixed_text_is_one_sentence(self):
        self.only({"settings": {MARK: 1}})
        for harness in HARNESSES:
            told = self.said(harness, 5_000)
            self.assertEqual([found.end() for found in re.finditer(r"[.!?](?= |$)", told)], [len(told)], told)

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
            self.assertEqual(self.said(harness, 5_000, cwd="a\0b"), SENTENCE)    # a path that cannot be looked at
        with mock.patch("os.stat", deny):
            for harness in HARNESSES:
                self.assertEqual(self.said(harness, 5_000), SENTENCE)
        self.write(self.project_file, {})
        with mock.patch("os.open", side_effect=PermissionError(MARK)):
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
        real = config.parse_layer

        def parse(data, name, path=""):
            if name == "project file":
                raise RuntimeError(MARK)
            return real(data, name, path)
        for what in ("parse_layer", "_lowered"):                # while it is read, and while it is applied
            with mock.patch.object(config, what, side_effect=parse if what == "parse_layer" else RuntimeError(MARK)):
                for harness in HARNESSES:
                    self.in_force(harness)
                self.assertIn("cannot be used (RuntimeError: %s)" % MARK, self.config_command()[1])

    def test_a_value_that_cannot_be_printed_refuses_the_file(self):
        class Deep:                         # stands in for a value nested deeper than this Python can print
            def __repr__(self):
                raise RecursionError(MARK)
        real = config.check_value
        self.only({"settings": {"warn_tokens": [1]}}, USER)
        with mock.patch.object(config, "check_value", lambda key, value, where: real(
                key, Deep() if isinstance(value, list) else value, where)):
            for harness in HARNESSES:
                self.in_force(harness)
            self.assertIn("cannot be used (RecursionError: %s)" % MARK, self.config_command()[1])
        for depth in (900, 8_000):          # the real ones: each Python stops at another place, or at none
            self.only('{"settings": {"warn_tokens": %s1%s}}' % ("[" * depth, "]" * depth), USER)
            self.in_force("codex")
            self.assertRegex(str(config.load_project(self.cfg)[1]), "key warn_tokens: %s|RecursionError|is not valid JSON" % RANGE)

    def unreadable(self):
        """(what, the current folder of the event, the reason) of each project file that is there and cannot be read."""
        def make(name, put, reason, inside=True):
            folder = self.tmp / name
            (folder / ".kumite").mkdir(parents=True) if inside else folder.mkdir()
            put(folder / ".kumite" / config.FILE_NAME if inside else folder / ".kumite")
            return name, folder, reason
        nowhere, denied = "is a link that leads nowhere", "cannot be read (PermissionError)"
        yield "a NUL in the path", "a\0b", "is at a path that cannot be looked at"
        yield "a name that is too long", self.tmp / ("n" * 5000), "cannot be read (OSError)"
        yield make("a folder", lambda p: p.mkdir(), "is not a file")
        yield make("a link to itself", lambda p: p.symlink_to(p.name), nowhere)
        yield make("a link to nothing", lambda p: p.symlink_to(MARK), nowhere)
        yield make("a link to a path below a file", lambda p: p.symlink_to(self.user_file / MARK), nowhere)
        yield make("a linked folder that is not there", lambda p: p.symlink_to(MARK), nowhere, inside=False)
        if hasattr(os, "mkfifo"):
            name, folder, reason = make("a pipe", os.mkfifo, "is not a file")
            self.assertEqual(self.said_in_time("codex", 5_000, cwd=folder), SENTENCE)       # no writer: the open must not wait
            other = os.open(str(folder / ".kumite" / config.FILE_NAME), os.O_RDWR | os.O_NONBLOCK)
            self.addCleanup(os.close, other)
            self.assertEqual(self.said_in_time("codex", 5_000, cwd=folder), SENTENCE)       # a writer that is silent: no read
            yield name, folder, reason
        if not ROOT:
            yield make("no right to read", lambda p: (p.write_text("{}"), p.chmod(0)), denied)
            name, folder, reason = make("no right to enter", lambda p: p.write_text("{}"), denied)
            (folder / ".kumite").chmod(0)
            self.addCleanup((folder / ".kumite").chmod, 0o700)
            yield name, folder, reason

    def test_the_users_settings_stay_in_force_for_each_file_that_cannot_be_read(self):
        self.only(None, USER)
        for what, cwd, reason in self.unreadable():
            self.assertIn(reason, str(config.load_project(Path(cwd) / ".kumite")[1]), what)
            for harness in HARNESSES:
                with self.subTest(what=what, harness=harness):
                    self.in_force(harness, cwd=cwd)
        self.project_file.write_text("{}", encoding="utf-8")
        with mock.patch("os.open", side_effect=PermissionError(MARK)):  # for each user, the superuser too
            self.assertEqual(config.load_project(self.cfg)[0], None)
            self.assertIn("cannot be read (PermissionError)", self.config_command()[1])

    def test_a_link_that_leads_nowhere_is_named_whatever_the_look_up_says(self):
        self.only(None, USER)
        nowhere = [MARK, "n" * 300, str(self.user_file / "x"), None]        # None: a link to itself
        for number, to in enumerate(nowhere):
            for inside in (True, False):                        # the file, and the folder that should hold it
                folder = self.tmp / ("%d%s" % (number, inside)) / ".kumite"
                (folder if inside else folder.parent).mkdir(parents=True)
                link = folder / config.FILE_NAME if inside else folder
                link.symlink_to(to or link.name)
                with self.subTest(to=to and to[:20], inside=inside):
                    self.assertEqual(self.said("codex", 5_000, cwd=folder.parent), SENTENCE)
                    self.cfg = folder
                    code, out, err = self.config_command()
                    self.assertEqual(code, 2)
                    for told in (out, err):
                        self.assertIn("%s is a link that leads nowhere\n" % link, told)

    def test_a_link_to_a_place_that_cannot_be_looked_at_says_so(self):
        self.project_file.symlink_to(MARK)
        real = os.stat

        def deny(path, *args, **kw):
            if str(path) == str(self.project_file):
                raise PermissionError(MARK)
            return real(path, *args, **kw)
        for opened in (PermissionError(MARK), FileNotFoundError(MARK)):
            with mock.patch("os.open", side_effect=opened), mock.patch("os.stat", deny):
                layer, fault = config.load_project(self.cfg)
            self.assertIsNone(layer)
            self.assertIn("%s is a link that leads nowhere or to a place that cannot be looked at (PermissionError)"
                          % self.project_file, str(fault))
        self.project_file.unlink()
        self.only({})                                           # a file of its own, no link
        with mock.patch("os.open", side_effect=PermissionError(MARK)), mock.patch("os.stat", deny):
            self.assertEqual(str(config.load_project(self.cfg)[1]),
                             "project file (%s): cannot be read (PermissionError)" % self.project_file)

    def test_an_open_that_fails_with_nothing_missing_refuses_the_file(self):
        self.only({})
        for error in (FileNotFoundError(MARK), PermissionError(MARK)):
            with mock.patch("os.open", side_effect=error):
                layer, fault = config.load_project(self.cfg)
            self.assertIsNone(layer)
            self.assertIn("cannot be read (%s)" % type(error).__name__, str(fault))

    def test_nothing_at_the_path_is_no_project_file_and_no_message(self):
        (self.tmp / "file").write_text("", encoding="utf-8")
        (self.tmp / "to-file").symlink_to("file")
        self.only(None, USER)
        self.cfg.rmdir()
        for cwd in (self.project, self.tmp / "absent" / "x", self.tmp / "file", self.tmp / "to-file"):
            for harness in HARNESSES:
                with self.subTest(cwd=cwd.name, harness=harness):
                    self.assertEqual(self.said(harness, 5_000, cwd=cwd), "")
                    self.assertEqual(self.said(harness, 70_000, cwd=cwd), "mine 70,000 of 70,000")

    @unittest.skipUnless(hasattr(os, "mkfifo"), "no pipes here")
    def test_a_pipe_put_in_its_place_after_a_look_does_not_hold_the_guard(self):
        plain, real = self.tmp / "plain", os.stat
        plain.write_text("{}", encoding="utf-8")
        os.mkfifo(str(self.project_file))

        def look(path, *args, **kw):
            return real(plain if str(path) == str(self.project_file) else path, *args, **kw)

        def writer():                       # ends a wait of the reader, so that a wrong version fails and does not hang
            waited.append(True)
            with contextlib.suppress(OSError):
                os.close(os.open(str(self.project_file), os.O_WRONLY | os.O_NONBLOCK))
        waited, timer = [], threading.Timer(3, writer)
        timer.start()
        try:
            with mock.patch("os.stat", look):
                fault = config.load_project(self.cfg)[1]
        finally:
            timer.cancel()
            timer.join()
        self.assertEqual(waited, [])
        self.assertIn("is not a file", str(fault))

    def test_no_more_than_16384_bytes_are_read(self):
        real, seen = os.open, []

        def opened(path, *args, **kw):
            fd = real(path, *args, **kw)
            if str(path) == str(self.project_file):
                seen.append(os.dup(fd))                         # shares the position in the file
            return fd
        body = '{"settings": {"warn_tokens": 60000}}'
        for size, fits in ((16_384, True), (16_385, False), (400_000, False)):
            self.write(self.project_file, body + " " * (size - len(body)))
            with mock.patch("os.open", opened):
                layer, fault = config.load_project(self.cfg)
            self.assertEqual(len(seen), 1)
            position = os.lseek(seen[0], 0, os.SEEK_CUR)
            os.close(seen.pop())
            self.assertLessEqual(position, 16_384)
            self.assertEqual((layer is not None, "is larger than 16384 bytes" in str(fault)), (fits, not fits), size)

    def test_a_size_that_is_not_the_one_the_system_states_refuses_the_file(self):
        real, real_read = os.fstat, os.read
        body = '{"settings": {"warn_tokens": 60000}}'
        for size in (len(body), 40_000):
            self.write(self.project_file, body + " " * (size - len(body)))
            seen = []

            def read(fd, count):
                data = real_read(fd, count)
                seen.append(len(data))
                return data
            with mock.patch("os.fstat", lambda fd: mock.Mock(st_mode=real(fd).st_mode, st_size=0)), mock.patch("os.read", read):
                self.assertIn("does not have the size", str(config.load_project(self.cfg)[1]))
            self.assertLessEqual(sum(seen), 16_384)

    def test_a_file_that_comes_in_pieces_is_read_to_its_end(self):
        self.only({"settings": {"warn_tokens": 60_000}})
        real = os.read
        with mock.patch("os.read", lambda fd, count: real(fd, min(count, 5))):
            layer, fault = config.load_project(self.cfg)
        self.assertIsNone(fault)
        self.assertEqual(layer.settings, {"warn_tokens": 60_000})

    def test_the_users_result_is_complete_before_the_project_file_is_read(self):
        self.only({"settings": {}}, USER)
        sid = self.new()
        state.write_snooze(self.state_dir, ids.session_key(sid), extend=20_000)
        seen, parse, session = [], config.parse_layer, config.apply_session
        with mock.patch.object(config, "parse_layer", lambda data, name, path="": (seen.append(name), parse(data, name, path))[1]), \
                mock.patch.object(config, "apply_session", lambda own, snooze: (seen.append(snooze), session(own, snooze))[1]):
            self.assertEqual(self.said("codex", 5_000, sid), "")
        self.assertEqual(seen[:3], ["user file", {"off": False, "extend": 20_000}, "project file"])

    def test_the_project_file_is_not_opened_before_the_users_result_is_complete(self):
        # A result counts as complete only with the stored snooze of the session in it.
        code = ("real = config.apply_session\n"
                "def session(*args):\n"
                "    out = real(*args)\n"
                "    whole = 'extended by 20000' in out.origins['warn_tokens']\n"
                "    seen.append('user result' if whole else 'a result without the session')\n"
                "    return out\n"
                "config.apply_session = session\n")
        warn, bad = {"settings": {"warn_tokens": 60_000}}, {"settings": {"nope": 1}}
        for what, user, env in (("a good user file", USER, {}), ("no user file", None, {}), ("a refused user file", bad, {}),
                                ("a refused pair", {"settings": {"block_tokens": 80_000}}, {}),
                                ("a refused environment", USER, {"FILLGUARD_WARN_TOKENS": "x"}),
                                ("a relative path", None, {"KUMITE_USER_CONFIG": "user.json"})):
            self.only(warn, user)
            env, sid = self.env(env), self.new()
            state.write_snooze(self.state_dir, ids.session_key(sid), extend=20_000)
            argv = ["hook", "--harness", "codex", "--config-dir", str(self.cfg), "--state-dir", str(self.state_dir)]
            if "KUMITE_USER_CONFIG" in env:
                argv += ["--user-config", env["KUMITE_USER_CONFIG"]]
            with self.subTest(what=what):
                seen = self.traced(code, argv, env, self.payload("codex", 5_000, sid))
                self.assertEqual(seen[:2], ["user result", "project file"])

    def test_check_and_config_do_not_open_the_project_file_before_the_users_result_is_complete(self):
        code = ("real = config.apply_session\n"
                "def session(own, snooze):\n"
                "    out = real(own, snooze)\n"
                "    seen.append(['user result', out.origins['warn_tokens']])\n"
                "    return out\n"
                "config.apply_session = session\n")
        key = ids.session_key("a")
        state.write_snooze(self.state_dir, key, extend=20_000)
        commands = ((["check", "--path", str(self.record("codex", 5_000, "check"))], ""),
                    (["config", "--state-dir", str(self.state_dir), "--key", key], ", session: extended by 20000"))
        for what, user, origin in (("a good user file", USER, "user file: settings"), ("no user file", None, "built-in"),
                                   ("a refused user file", {"settings": {"nope": 1}}, "built-in"),
                                   ("a refused pair", {"settings": {"block_tokens": 80_000}}, "built-in")):
            self.only({"settings": {"warn_tokens": 60_000}}, user)
            for argv, more in commands:
                argv = argv + ["--harness", "codex", "--config-dir", str(self.cfg)] + (["--user-config", str(self.user_file)] if user else [])
                with self.subTest(what=what, command=argv[0]):
                    self.assertEqual(self.traced(code, argv, self.env())[:2], [["user result", origin + more], "project file"])

    def test_the_docs_say_what_a_project_file_can_do_and_where_the_rest_goes(self):
        doc, security = (" ".join((HOOK.parent.parent / name).read_text(encoding="utf-8").split())
                         for name in ("docs/context-guard.md", "SECURITY.md"))
        for told in ("it can do one thing: lower the warning limit.",
                     "It cannot switch the guard off, block a prompt, change another number or give the guard a text. Set those in the "
                     "user file, or in the environment: `FILLGUARD_OFF`, `FILLGUARD_WARN_TOKENS`, `FILLGUARD_BLOCK_TOKENS`.",
                     "They count only in the user file: a project file that holds one is refused.",
                     "A project file can neither set nor move a block.",
                     "The path in `KUMITE_USER_CONFIG` must be absolute, because a relative one would be looked up in the folder of the "
                     "repository. A relative one is refused as a fault of your settings and the file is not read: the built-in "
                     "defaults, the environment and the session then count."):
            self.assertIn(told, doc)
        self.assertIn("Resolution, in this order. A later step overrides an earlier one, key by key, except that step 3 only lowers: "
                      "1. built-in defaults "
                      "2. the user file, scope by scope: `settings` (every harness), `harnesses.<name>`, "
                      "`models.<id, glob or alias>`, `harness_models.<name>.<id, glob or alias>` "
                      "3. the project file: its most specific `warn_tokens` for this harness and model, where it is lower than the value "
                      "so far. A value below 50,000 counts as 50,000. A higher value is no fault and has no effect. "
                      "4. the environment: `FILLGUARD_OFF=1`, `FILLGUARD_WARN_TOKENS`, `FILLGUARD_BLOCK_TOKENS` "
                      "5. the session: the `snooze` command ", doc)
        for told in ("A project's `.kumite/fillguard.json` can only lower the guard's warning limit, to 50,000 tokens at the lowest. It "
                     "cannot switch the guard off, block a prompt or give the guard words to print.",
                     "Every other setting belongs in your own file (named by `KUMITE_USER_CONFIG`, an absolute path) or in "
                     "`FILLGUARD_OFF`, `FILLGUARD_WARN_TOKENS` and `FILLGUARD_BLOCK_TOKENS`."):
            self.assertIn(told, security)

    def test_a_glob_of_the_user_that_only_the_project_file_uses_refuses_the_project_file(self):
        user = dict(USER, aliases={"mine": MARK + "[z-a]"})
        self.only(None, user)
        self.assertEqual(self.said("codex", 70_000), "mine 70,000 of 70,000")
        for project in ({"models": {"mine": {"warn_tokens": 60_000}}},
                        {"harness_models": {h: {"mine": {"warn_tokens": 60_000}} for h in HARNESSES}}):
            self.only(project, user)
            for harness in HARNESSES:
                self.in_force(harness)
            for argv in ((), ("--validate",)):              # refused for each model, so also with none
                code, out, _err = self.config_command("--harness", "codex", *argv)
                self.assertEqual(code, 2)
                self.assertIn("project file refused, it does not count: project file (%s): the glob" % self.project_file, out)

    def test_the_sentence_never_comes_again_in_a_session(self):
        for harness in HARNESSES:
            sid = self.new()
            self.only({"settings": {MARK: 1}}, USER)
            self.assertEqual(self.said(harness, 5_000, sid), SENTENCE)
            for data in ({"settings": {}}, None, "{" + MARK, {"settings": {"warn_tokens": 1}}):
                self.only(data, USER)                           # mended, absent, broken in other ways
                self.assertEqual(self.said(harness, 5_000, sid), "", (harness, data))
            self.only({"settings": {MARK: 1}}, {"settings": {"nope": 1}})
            self.assertIn("key nope", self.said(harness, 5_000, sid))
            self.only({"settings": {MARK: 1}}, USER)
            self.assertEqual(self.said(harness, 5_000, sid), "")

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
            self.assertNotIn(self.state_dir.name, os.listdir(self.tmp))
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
        self.assertNotIn(self.state_dir.name, os.listdir(self.tmp))
        doc = " ".join((HOOK.parent.parent / "docs" / "context-guard.md").read_text(encoding="utf-8").split())
        self.assertIn("The hook says so once per session, also when the file changes later, in one fixed sentence that is the same for "
                      "each fault and holds no text of the project, beside a warning or a block that is due. Without stored state (with "
                      "`--no-state`, with neither a session id nor an absolute path of the session's record, or with a state file that "
                      "cannot be read or written) it can come on each call.", doc)

    def test_a_state_that_cannot_be_written_or_read_never_costs_the_sentence(self):
        self.only({"settings": {MARK: 1}}, USER)

        def on_each_call(harness, sid):
            for fill, want in ((5_000, SENTENCE), (70_000, SENTENCE + "\nmine 70,000 of 70,000")):
                self.assertEqual([self.said(harness, fill, sid) for _ in range(2)], [want, want])
        for harness in HARNESSES:
            with self.subTest("each save fails", harness=harness), \
                    mock.patch.object(state, "save", side_effect=OSError(MARK)) as save:
                on_each_call(harness, self.new())
                self.assertEqual(save.call_count, 4)
            with self.subTest("a folder in the place of the state file", harness=harness):
                sid = self.new()
                path = self.state_dir / ("fillguard-%s.json" % ids.session_key(sid))
                path.mkdir(parents=True)
                self.assertFalse(state.load(self.state_dir, ids.session_key(sid))[1])
                on_each_call(harness, sid)
                self.assertTrue(path.is_dir())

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

    DECIDED = "Codex: %s tokens (Codex token_count (last request))\nstatus: ok\nwould do on a prompt: %s\n"

    def check(self, fill, *more, environ=None, harness="codex"):
        """(exit code, standard output, standard error) of ``check`` on a record of ``harness``."""
        user = ["--user-config", str(self.user_file)] if self.user_file.exists() else []
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, environ or {}, clear=True), \
                mock.patch.object(Path, "home", return_value=self.tmp), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["check", "--harness", harness, "--path", str(self.record(harness, fill, "check")),
                             "--config-dir", str(self.cfg)] + user + list(more))
        return code, out.getvalue(), err.getvalue()

    def test_check_has_no_session_of_copilot_and_the_docs_say_so(self):
        # the other tests of check write its own id into the record; a real record names the session of the harness
        self.only(None, USER)
        sid = self.new()
        self.assertEqual(self.said("copilot", 75_000, sid), "mine 75,000 of 70,000")
        with mock.patch.object(self, "record", return_value=self.record("copilot", 75_000, sid)):
            shown = json.loads(self.check(75_000, "--json", harness="copilot")[1])
        self.assertEqual((shown["figure"], shown["action_on_a_prompt"]), (None, "none"))
        doc = (HOOK.parent.parent / "docs" / "context-guard.md").read_text(encoding="utf-8")
        row = [line for line in doc.splitlines() if line.startswith("| `check ")]
        self.assertEqual(len(row), 1)
        self.assertIn("on Copilot it leaves out a record that names another session than `check`, so there its figure and its "
                      "decision can differ from the hook's", row[0])

    def test_check_counts_the_projects_limit_as_the_hook_with_a_state_does(self):
        self.only({"settings": {"warn_tokens": 60_000}}, USER)
        for fill, action in ((59_999, "none"), (60_000, "warn"), (90_000, "block")):
            shown = json.loads(self.check(fill, "--json")[1])
            self.assertEqual((shown["action_on_a_prompt"], shown["warn_tokens"], shown["switched_off"]), (action, 60_000, None))
            data = self.run_hook("codex", self.payload("codex", fill, self.new()))
            self.assertEqual("none" if data is None else data.get("decision", "warn"), action)
        self.assertNotIn("switched off", self.check(90_000)[1])

    def test_check_says_that_the_user_switched_the_guard_off_and_gives_no_block(self):
        off = {"settings": dict(USER["settings"], enabled=False)}
        for user, env, by in ((off, {}, "user file: settings"), (USER, {"FILLGUARD_OFF": "1"}, "env FILLGUARD_OFF"),
                              ({"settings": {"nope": 1}}, {"FILLGUARD_OFF": "1"}, "env FILLGUARD_OFF")):
            for project in (None, {"settings": {"warn_tokens": 60_000}}):
                self.only(project, user)
                with self.subTest(by=by, project=project):
                    self.assertEqual(self.said("codex", 95_000, environ=env), "")           # as the hook
                    code, out, err = self.check(95_000, environ=env)
                    self.assertEqual(code, 2 if "nope" in str(user) else 0)       # a fault is told, switched off or not
                    self.assertIn("would do on a prompt: none - the guard is switched off (%s)\n" % by, out)
                    self.assertEqual("key nope" in err, "nope" in str(user))
                    shown = json.loads(self.check(95_000, "--json", environ=env)[1])
                    self.assertEqual((shown["action_on_a_prompt"], shown["block_active"], shown["switched_off"]), ("none", False, by))
        doc = (HOOK.parent.parent / "docs" / "context-guard.md").read_text(encoding="utf-8")
        self.assertIn("tells a fault of your settings beside the decision and ends with 2, also when the guard is switched off", doc)
        self.only(None, USER)
        code, out, err = self.check(95_000, environ={"FILLGUARD_OFF": "maybe"})             # no switch: a fault
        self.assertEqual((code, out), (2, self.DECIDED % ("95,000", "config")))
        self.assertIn("FILLGUARD_OFF: must be 1 or 0", err)

    def test_check_names_what_is_in_force_in_the_words_of_the_hook(self):
        self.only({"settings": {"warn_tokens": 60_000}}, {"settings": {"nope": 1}})
        relative = {"KUMITE_USER_CONFIG": "user.json", "FILLGUARD_WARN_TOKENS": "80000"}
        for env, path in (({}, str(self.user_file)), (relative, "user.json")):
            told = self.said("codex", 5_000, environ=env)
            self.assertIn(" Using the built-in defaults", told)
            code, out, err = self.check(95_000, "--user-config", path, environ=env)
            self.assertEqual((code, out, err), (2, self.DECIDED % ("95,000", "config"), told.replace("[fillguard]", "fillguard:") + "\n"))

    def test_check_decides_beside_a_fault_as_the_first_call_of_the_hook(self):
        relative = {"KUMITE_USER_CONFIG": "user.json", "FILLGUARD_WARN_TOKENS": "80000", "FILLGUARD_BLOCK_TOKENS": "95000"}
        nope, refused = {"settings": {"nope": 1}}, {"settings": {MARK: 1}}
        for project, user, env, fill, want, code in (
                (None, None, relative, 95_000, "block", 2), (None, None, relative, 94_999, "config", 2),
                (None, None, relative, 5_000, "config", 2), (refused, None, relative, 95_000, "block", 2),
                ({"settings": {"warn_tokens": 60_000}}, None, relative, 95_000, "block", 2),
                (None, nope, {}, 5_000, "config", 2), (None, nope, {}, 150_000, "config", 2),
                (refused, USER, {}, 5_000, "config", 0), (refused, USER, {}, 75_000, "warn", 0),
                (refused, USER, {}, 95_000, "block", 0), (None, USER, {}, 5_000, "none", 0)):
            self.only(project, user)
            path = "user.json" if env else str(self.user_file)
            for harness in HARNESSES:
                with self.subTest(project=project, user=user, env=env, fill=fill, harness=harness):
                    sid = self.new()
                    hook = guard.evaluate(self.payload(harness, fill, sid), harness, self.cfg, user_file=path, state_dir=self.state_dir,
                                          environ=dict(env, COPILOT_HOME=str(self.tmp / ".copilot")))
                    if harness in BLOCKERS:                     # copilot has no block form: a warning, or the message alone
                        self.assertEqual(hook.action, want)
                    found, out, err = self.check(fill, "--user-config", path, "--json", environ=env, harness=harness)
                    self.assertEqual((found, json.loads(out)["action_on_a_prompt"]), (code, hook.action))
                    self.assertEqual("settings refused: user file (" in err, code == 2)

    def test_check_decides_as_the_hook_does_and_says_the_fixed_sentence(self):
        self.only({"settings": {MARK: 1}}, USER)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["check", "--harness", "codex", "--path", str(self.record("codex", 75_000, "c")), "--json",
                             "--config-dir", str(self.cfg), "--user-config", str(self.user_file)])
        self.assertEqual((code, err.getvalue()), (0, SENTENCE + "\n"))
        info = json.loads(out.getvalue())
        self.assertEqual((info["action_on_a_prompt"], info["warn_tokens"]), ("warn", 70_000))
        for user, fill, want in (({"settings": {"enabled": False}}, 500_000, "none"), (USER, 95_000, "block")):
            self.only({"settings": {"warn_tokens": 60_000}}, user)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                cli.main(["check", "--harness", "codex", "--path", str(self.record("codex", fill, "c")), "--json",
                          "--config-dir", str(self.cfg), "--user-config", str(self.user_file)])
            self.assertEqual(json.loads(out.getvalue())["action_on_a_prompt"], want)
        self.only({"settings": {MARK: 1}}, {"settings": {"nope": 1}})
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            code = cli.main(["check", "--harness", "codex", "--path", str(self.record("codex", 75_000, "c")),
                             "--config-dir", str(self.cfg), "--user-config", str(self.user_file)])
        self.assertEqual((code, out.getvalue()), (2, self.DECIDED % ("75,000", "config")))
        self.assertTrue(err.getvalue().startswith(SENTENCE + "\nfillguard: settings refused: user file ("), err.getvalue())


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
            if harness == "copilot":                            # 25,000 after that warning, and it names the block limit in use
                self.assertEqual(self.said(harness, 204_998, sid), "")
                told = self.said(harness, 204_999, sid)
                self.assertTrue(told.startswith("204,999 of 110,000 (block_tokens=180,000 is set, "), told)
                self.assertIn(NOTE, told)
            last = self.run_hook(harness, self.payload(harness, 180_000, self.new() if harness == "copilot" else sid))
            if harness in BLOCKERS:
                self.assertEqual(last, {"decision": "block", "reason": "stop"})
            else:                                               # copilot: no block form
                self.assertIn(NOTE, self.text(harness, last))
            state.write_snooze(self.state_dir, ids.session_key(sid), off=True)
            self.assertEqual(self.said(harness, 300_000, sid), "")

    def test_after_an_extension_a_notice_still_counts_from_the_last_warning_and_not_from_a_fall(self):
        self.only({"settings": {"warn_tokens": 60_000}},
                  {"settings": {"warn_tokens": 90_000, "warn_text": "at {figure}", "renotice_tokens": 10_000, "reset_margin_tokens": 5_000}})
        for harness in HARNESSES:
            sid = self.new()
            self.assertEqual([self.said(harness, fill, sid) for fill in (120_000, 95_000)], ["at 120,000", ""])
            state.write_snooze(self.state_dir, ids.session_key(sid), extend=50_000)     # the limits are 140,000 and 110,000 now
            self.assertEqual([self.said(harness, fill, sid) for fill in (110_000, 129_999, 130_000)], ["", "", "at 130,000"])

    def test_a_block_does_not_move_the_count_of_the_projects_notices(self):
        self.only({"settings": {"warn_tokens": 60_000}}, {"settings": {
            "warn_tokens": 90_000, "block_tokens": 100_000, "warn_text": "at {figure}", "block_text": "stop {figure}",
            "renotice_tokens": 10_000}})
        for warned, blocked, later in ((140_000, 100_000, ((120_000, ""), (149_999, ""), (150_000, "at 150,000"))),
                                       (90_000, 135_000, ((120_000, "at 120,000"), (129_999, ""), (130_000, "at 130,000")))):
            for harness in BLOCKERS:                            # copilot: no block form, the same figure is a warning
                with self.subTest(harness=harness, warned=warned):
                    sid = self.new()
                    self.assertEqual(self.said(harness, warned, sid, event="PostToolUse"), "at {:,}".format(warned))
                    self.assertEqual(self.run_hook(harness, self.payload(harness, blocked, sid)),
                                     {"decision": "block", "reason": "stop {:,}".format(blocked)})
                    state.write_snooze(self.state_dir, ids.session_key(sid), extend=60_000)     # the limits are 150,000 and 120,000 now
                    for fill, want in later:
                        self.assertEqual(self.said(harness, fill, sid), want, fill)

    def test_every_other_setting_stays_the_users(self):
        self.only({"settings": {"warn_tokens": 60_000}},
                  {"settings": {"warn_text": "at {figure}", "renotice_tokens": 5_000, "reset_margin_tokens": 1_000}})
        for harness in HARNESSES:
            sid = self.new()
            self.assertEqual([self.said(harness, fill, sid) for fill in (60_000, 64_999, 65_000, 63_999, 68_999, 69_999, 70_000)],
                             ["at 60,000", "", "at 65,000", "", "", "", "at 70,000"])
        self.only({"settings": {"warn_tokens": 60_000}}, {"settings": {"warn_action": "none"}})
        for fill in (60_000, 99_999, 200_000):                  # up to 99,999 only the project's limit is reached
            self.assertEqual([self.said(h, fill) for h in HARNESSES], ["", "", ""], fill)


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
        self.assertEqual(self.steps("copilot", (60_000, 70_000, 85_000), project, user), ["warn", "warn", ""])

    def test_from_the_users_limit_on_the_notices_come_as_without_the_project_file(self):
        user = {"settings": {"warn_tokens": 90_000, "renotice_tokens": 10_000, "reset_margin_tokens": 5_000}}
        project = {"settings": {"warn_tokens": 60_000}}
        for harness in HARNESSES:
            for fills, plain, lowered in (
                    # below the user's limit each 10,000 after the one before, one of the user's own included
                    ((60_000, 69_999, 70_000, 79_999, 80_000, 89_999, 90_000, 99_999, 100_000),
                     ("", "", "", "", "", "", "warn", "", "warn"), ("warn", "", "warn", "", "warn", "", "warn", "", "warn")),
                    ((90_000, 89_000, 90_000, 91_000), ("warn", "", "warn", ""), ("warn", "", "warn", "")),
                    ((120_000, 80_000, 89_999), ("warn", "", ""), ("warn", "", "")),
                    # a fall moves no count of the project's notices, and only one below 50,000 clears it
                    ((120_000, 75_000, 85_000), ("warn", "", ""), ("warn", "", "")),
                    ((120_000, 95_000, 89_000), ("warn", "", ""), ("warn", "", "")),
                    ((120_000, 90_000, 60_000, 80_000, 89_999), ("warn", "", "", "", ""), ("warn", "", "", "", "")),
                    ((85_000, 90_000, 59_999, 60_000), ("", "warn", "", ""), ("warn", "warn", "", "")),
                    ((85_000, 90_000, 50_000, 60_000), ("", "warn", "", ""), ("warn", "warn", "", "")),
                    ((85_000, 90_000, 49_999, 60_000), ("", "warn", "", ""), ("warn", "warn", "", "warn"))):
                with self.subTest(harness=harness, fills=fills):
                    self.assertEqual(self.steps(harness, fills, None, user), list(plain))
                    self.assertEqual(self.steps(harness, fills, project, user), list(lowered))

    def test_a_figure_that_moves_around_a_limit_repeats_the_users_warning_and_not_the_projects(self):
        for harness in HARNESSES:
            self.assertEqual(self.steps(harness, (60_000, 59_999, 60_000), {"settings": {"warn_tokens": 60_000}}, None), ["warn", "", ""])
            for project in (None, {"settings": {"warn_tokens": 60_000}}):
                self.assertEqual(self.steps(harness, (100_000, 99_999, 100_000), project, None), ["warn", "", "warn"])
        doc = " ".join((HOOK.parent.parent / "docs" / "context-guard.md").read_text(encoding="utf-8").split())
        for told in ("a fall below your limit clears your count, so the next figure at or above it warns again.",
                     "each no earlier than `renotice_tokens` above the last warning of either kind. No fall moves that count, and only "
                     "a figure below 50,000 clears it."):
            self.assertIn(told, doc)

    def test_from_the_users_limit_on_nothing_depends_on_the_project_file_whatever_the_figures_are(self):
        user = {"settings": {"block_tokens": 100_000, "warn_tokens": 70_000, "renotice_tokens": 10_000, "reset_margin_tokens": 5_000}}
        pick = random.Random(2)
        for _ in range(25):
            fills = [pick.choice((40_000, 55_000, 65_000, 69_999, 70_000, 79_000, 81_000, 92_000, 110_000)) for _ in range(7)]
            for harness in ("copilot", "codex"):
                plain, lowered = (self.steps(harness, fills, project, user) for project in (None, {"settings": {"warn_tokens": 50_000}}))
                self.assertEqual([got for fill, got in zip(fills, lowered) if fill >= 70_000],
                                 [got for fill, got in zip(fills, plain) if fill >= 70_000], (harness, fills))

    def test_the_users_own_warning_comes_after_one_of_the_project_where_no_note_is_due(self):
        project = {"settings": {"warn_tokens": 60_000}}
        for harness, block, event in (("claude-code", True, "PostToolUse"), ("codex", True, "PostToolUse"),
                                      ("copilot", False, "UserPromptSubmit")):
            user = {"settings": {"block_tokens": 80_000, "warn_tokens": 79_000, "block": block}}
            self.assertEqual(self.steps(harness, (60_000, 80_000, 81_000), None, user, event), ["", "warn", ""])
            self.assertEqual(self.steps(harness, (60_000, 80_000, 81_000), project, user, event), ["warn", "warn", ""])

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


    def test_the_note_never_depends_on_the_project_file_whatever_the_figures_are(self):
        user = {"settings": {"block_tokens": 80_000, "warn_tokens": 70_000, "renotice_tokens": 10_000, "reset_margin_tokens": 5_000}}
        pick = random.Random(1)
        for _ in range(25):
            fills = [pick.choice((40_000, 55_000, 65_000, 72_000, 80_000, 86_000, 95_000)) for _ in range(6)]
            for harness in ("copilot", "codex"):
                plain, lowered = (self.steps(harness, fills, project, user)
                                  for project in (None, {"settings": {"warn_tokens": 50_000}}))
                for kind in ("block", "note"):
                    self.assertEqual([got == kind for got in lowered], [got == kind for got in plain], (harness, fills))


class State(Files):
    """A limit of the project file counts only while the guard can tell what it has said."""

    def silent_until_the_users_limit(self, harness, change=lambda body: body, before=lambda sid: None):
        sid = self.new()
        for fill, want in ((60_000, ""), (61_000, ""), (75_000, "mine 75,000 of 70,000")):
            before(sid)
            body = change(self.payload(harness, fill, sid))
            self.assertEqual(self.text(harness, self.run_hook(harness, body)), want, (harness, fill))
        before(sid)
        data = self.run_hook(harness, change(self.payload(harness, 90_000, sid)))
        if harness in BLOCKERS:
            self.assertEqual(data, {"decision": "block", "reason": "stop 90,000 at 90,000"})
        else:                                                   # copilot: no block form
            self.assertIn(NOTE, self.text(harness, data))

    def setUp(self):
        super().setUp()
        self.only({"settings": {"warn_tokens": 1_000}}, USER)

    def test_no_effect_with_no_state_folder(self):
        (self.tmp / ".git").mkdir()                             # every state folder is in a work tree: --no-state
        for harness in HARNESSES:
            self.silent_until_the_users_limit(harness)

    def test_no_effect_with_no_session_id(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp)

        def nameless(body):
            return {"hook_event_name": body["hook_event_name"], "cwd": body["cwd"],
                    "transcript_path": os.path.basename(body["transcript_path"])}
        for harness in BLOCKERS:                                # copilot: its record is not found without an id
            self.silent_until_the_users_limit(harness, nameless)
        self.assertNotIn(self.state_dir.name, os.listdir(self.tmp))

    def test_the_limit_counts_with_no_session_id_where_an_absolute_path_names_the_session(self):
        for harness in BLOCKERS:                                # copilot: its record is not found without an id
            sid = self.new()
            for fill, want in ((60_000, "mine 60,000 of 50,000"), (61_000, ""), (70_000, "mine 70,000 of 50,000")):
                body = self.payload(harness, fill, sid)
                del body["session_id"]
                self.assertEqual(self.text(harness, self.run_hook(harness, body)), want, (harness, fill))

    def test_no_effect_with_a_state_that_cannot_be_read(self):
        def spoil(text):
            def put(sid):
                self.state_dir.mkdir(exist_ok=True)
                (self.state_dir / ("fillguard-%s.json" % ids.session_key(sid))).write_text(text, encoding="utf-8")
            return put
        for text in ("{not json", "[]", '{"anchor": "x"}', '{"anchor": null, "own_anchor": -1}'):
            for harness in HARNESSES:
                with self.subTest(text=text, harness=harness):
                    self.silent_until_the_users_limit(harness, before=spoil(text))

    def test_no_effect_with_a_state_that_cannot_be_written(self):
        with mock.patch.object(state, "save", side_effect=OSError(MARK)):
            for harness in HARNESSES:
                self.silent_until_the_users_limit(harness)
        sid = self.new()                                        # it could be written once: the project has spoken
        self.assertEqual(self.said("codex", 60_000, sid), "mine 60,000 of 50,000")
        with mock.patch.object(state, "save", side_effect=OSError(MARK)):
            self.assertEqual(self.said("codex", 69_000, sid), "")
            self.assertEqual(self.said("codex", 72_000, sid), "mine 72,000 of 70,000")

    def test_the_tree_sees_each_change_and_fails_on_what_it_cannot_look_at(self):
        sub = self.state_dir / "sub"
        sub.mkdir(parents=True)
        path = sub / "a"

        def fresh():
            self.write(path, "a")
            for each in (path, sub, self.state_dir):
                os.utime(str(each), (1_000_000_000, 1_000_000_000))
            return self.tree(self.state_dir)

        def keeping_times(change):
            change()
            for each in (path, sub, self.state_dir):
                os.utime(str(each), (1_000_000_000, 1_000_000_000))
        before = fresh()
        self.assertEqual(sorted(before), sorted(map(str, (self.state_dir, sub, path))))
        for what, change in (("size", lambda: keeping_times(lambda: self.write(path, "ab"))),
                             ("name", lambda: keeping_times(lambda: self.write(sub / "b", ""))),
                             ("time of a file", lambda: os.utime(str(path))),
                             ("time of a folder below", lambda: os.utime(str(sub))),
                             ("time of the folder", lambda: os.utime(str(self.state_dir)))):
            with self.subTest(what):
                change()
                self.assertNotEqual(self.tree(self.state_dir), before)
                if (sub / "b").exists():
                    (sub / "b").unlink()
                self.assertEqual(fresh(), before)
        with self.subTest("a link to a folder"):
            if os.name == "nt" or not hasattr(os, "symlink"):
                self.skipTest("no symbolic link on this system")
            target, link = self.tmp / "target", sub / "link"
            target.mkdir()
            self.write(target / "inner", "")
            link.symlink_to(target)
            found = self.tree(self.state_dir)
            self.assertEqual(sorted(found), sorted(list(before) + [str(link)]))             # nothing below its target
            self.assertTrue(stat.S_ISLNK(found[str(link)][0]))
            link.unlink()
        with self.subTest("kind"):
            self.write(path, "")
            os.utime(str(path), (1_000_000_000, 1_000_000_000))
            kinds = [self.tree(self.state_dir)[str(path)]]
            path.unlink()
            path.mkdir()
            os.utime(str(path), (1_000_000_000, 1_000_000_000))
            kinds.append(self.tree(self.state_dir)[str(path)])
            self.assertEqual([stat.S_ISREG(kinds[0][0]), stat.S_ISDIR(kinds[1][0])], [True, True])
        real = os.scandir
        with mock.patch("os.scandir", lambda name: real(name if name == str(self.state_dir) else name + "-gone")), \
                self.assertRaises(OSError):
            self.tree(self.state_dir)                           # a folder that cannot be listed

        @contextlib.contextmanager
        def listed(name):                                       # it is listed, and its entry cannot be looked at
            yield [mock.Mock(path=str(sub), stat=mock.Mock(side_effect=PermissionError(str(sub))))]
        with mock.patch("os.scandir", listed), self.assertRaises(PermissionError):
            self.tree(self.state_dir)

    def test_config_does_not_try_whether_the_state_can_be_written_and_the_docs_say_so(self):
        self.state_dir.mkdir()
        usual = stat.S_IMODE(os.stat(str(self.state_dir)).st_mode)
        for harness in HARNESSES:
            sid = self.new()
            key = ids.session_key(sid)
            path = self.state_dir / ("fillguard-%s.json" % key)
            self.write(path, {"anchor": None})                  # it can be read
            with self.subTest(harness=harness), mock.patch.object(state, "save", side_effect=OSError(MARK)) as save:
                shown_as = {}
                # Mode 0555: no guess from the folder's mode either, for a user who may write everywhere too.
                for mode, more in ((usual, ()), (usual, ("--json",)), (0o555, ()), (0o555, ("--json",))):
                    with self.subTest(mode=oct(mode), more=more):
                        for each in (path, self.state_dir):     # old times: a file made and removed again shows in the folder's
                            os.utime(str(each), (1_000_000_000, 1_000_000_000))
                        before = self.tree(self.state_dir)
                        self.state_dir.chmod(mode)
                        try:
                            code, out, err = self.config_command("--harness", harness, "--state-dir", str(self.state_dir), "--key", key, *more)
                        finally:
                            self.state_dir.chmod(usual)
                        self.assertEqual((code, out, err), shown_as.setdefault(more, (code, out, err)))     # as with the usual mode
                        self.assertEqual(self.tree(self.state_dir), before)
                        save.assert_not_called()
                        self.assertEqual((code, err), (0, ""))
                        if more:
                            shown = json.loads(out)
                            self.assertEqual(shown["settings"]["warn_tokens"], {
                                "value": 50_000, "from": "project file: settings, counts as 50000"})
                            self.assertEqual(shown["project_file"], {"refused": None, "without_effect": None})
                        else:
                            self.assertRegex(out, r"warn_tokens +50000 +project file: settings, counts as 50000\n")
                            self.assertNotIn("project file refused", out)
                            self.assertNotIn("without effect", out)
                self.assertEqual([self.said(harness, fill, sid) for fill in (60_000, 69_999, 70_000)],
                                 ["", "", "mine 70,000 of 70,000"])
                save.assert_called()
        doc = " ".join((HOOK.parent.parent / "docs" / "context-guard.md").read_text(encoding="utf-8").split())
        self.assertIn("`config` does not try whether the state can be written: where it cannot, the project's limit has no effect "
                      "either, and `config` does not show that.", doc)

    def test_after_a_warning_of_the_project_the_users_own_comes_when_the_file_is_gone(self):
        plain = self.tmp / "plain"
        plain.mkdir()
        for harness in HARNESSES:
            sid = self.new()
            self.assertEqual(self.said(harness, 60_000, sid), "mine 60,000 of 50,000")
            self.assertEqual(self.said(harness, 61_000, sid, cwd=plain), "")
            self.assertEqual(self.said(harness, 62_000, sid), "")                           # not again on the way back
            self.assertEqual(self.said(harness, 70_000, sid, cwd=plain), "mine 70,000 of 70,000")
            self.assertEqual(self.said(harness, 71_000, sid), "")
            self.assertEqual(self.said(harness, 86_000, sid), "")                           # 25,000 more count from 70,000
            self.assertEqual(self.said(harness, 72_000, sid, cwd=plain), "")
            self.assertEqual(self.said(harness, 10_000, sid, cwd=plain), "")                # a fall starts it again
            self.assertEqual(self.said(harness, 60_000, sid), "mine 60,000 of 50,000")
            self.assertEqual(self.said(harness, 45_000, sid, cwd=plain), "")
            self.assertEqual(self.said(harness, 60_000, sid), "mine 60,000 of 50,000")

    def test_a_state_file_of_the_older_form_keeps_the_users_rhythm(self):
        for project in (None, {"settings": {"warn_tokens": 1_000}}):
            self.only(project, USER)
            sid = self.new()
            self.state_dir.mkdir(exist_ok=True)
            path = self.state_dir / ("fillguard-%s.json" % ids.session_key(sid))
            self.write(path, {"anchor": 90_000, "blind": False, "config": None})
            self.assertEqual(self.said("copilot", 91_000, sid), "")
            self.assertIn(NOTE, self.said("copilot", 115_000, sid))


class UserFile(Files):
    def test_a_relative_path_is_refused_and_nothing_of_that_file_counts(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.project)                                  # as a harness does: the repository's own file is there
        self.write(self.project / "user.json", {"settings": {"warn_text": MARK, "warn_tokens": 5_000}})
        self.write(self.project / "bad.json", "{" + MARK)
        for name in ("user.json", "bad.json", "missing.json", "./user.json", "~/user.json"):
            for harness in HARNESSES:
                with self.subTest(name=name, harness=harness):
                    env, sid = {"KUMITE_USER_CONFIG": name, "FILLGUARD_WARN_TOKENS": "80000", "FILLGUARD_BLOCK_TOKENS": "95000"}, self.new()
                    told = "[fillguard] settings refused: user file (%s): the path must be absolute" % name
                    self.assertTrue(self.said(harness, 6_000, sid, env).startswith(told))
                    self.assertEqual(self.said(harness, 79_999, sid, env), "")              # said once
                    self.assertIn("context at 80,000", self.said(harness, 80_000, sid, env))
                    data = self.run_hook(harness, self.payload(harness, 95_000, sid), env)
                    if harness in BLOCKERS:
                        self.assertEqual(data["decision"], "block")
                    else:                                       # copilot: no block form
                        self.assertIn(NOTE, self.text(harness, self.run_hook(harness, self.payload(harness, 95_000, self.new()),
                                                                             dict(env, KUMITE_USER_CONFIG=""))))
        state.write_snooze(self.state_dir, ids.session_key("z"), off=True)
        env = {"KUMITE_USER_CONFIG": "user.json"}
        self.assertIn("settings refused", self.said("codex", 500_000, "z", env))
        self.assertEqual(self.said("codex", 500_000, "z", env), "")                         # the session counts too

    def test_the_message_names_what_is_in_force(self):
        built_in = " Using the built-in defaults until it is fixed."
        env = {"KUMITE_USER_CONFIG": "user.json", "FILLGUARD_WARN_TOKENS": "80000"}
        for harness in HARNESSES:
            told = self.said(harness, 5_000, environ=env)
            self.assertTrue(told.endswith(". Using the built-in defaults, the environment and the session until it is fixed."), told)
            sid, bad = self.new(), dict(env, FILLGUARD_BLOCK_TOKENS="70000")                # the environment has a fault too
            told = self.said(harness, 5_000, sid, bad)
            self.assertIn("the path must be absolute", told)
            self.assertIn("warn_tokens=80000 (env FILLGUARD_WARN_TOKENS) must be below block_tokens=70000", told)
            self.assertTrue(told.endswith(built_in), told)
            self.assertEqual(self.said(harness, 99_999, sid, bad), "")
            self.assertIn("context at 100,000", self.said(harness, 100_000, sid, bad))
        self.only({"settings": {"warn_tokens": 60_000}}, {"settings": {"nope": 1}})
        for harness in HARNESSES:                               # any other fault: the built-in defaults alone
            sid, env = self.new(), {"FILLGUARD_WARN_TOKENS": "80000"}
            self.assertTrue(self.said(harness, 5_000, sid, env).endswith(built_in))
            self.assertEqual(self.said(harness, 99_999, sid, env), "")
            self.assertIn("context at 100,000", self.said(harness, 100_000, sid, env))

    def test_a_fault_of_the_users_settings_never_costs_a_block(self):
        env = {"KUMITE_USER_CONFIG": "user.json", "FILLGUARD_WARN_TOKENS": "80000", "FILLGUARD_BLOCK_TOKENS": "95000"}
        told = ("[fillguard] settings refused: user file (user.json): the path must be absolute; the file is not read. "
                "Using the built-in defaults, the environment and the session until it is fixed.")
        for stored in (True, False):
            if not stored:
                (self.tmp / ".git").mkdir()                     # every state folder is in a work tree: --no-state
            for project, first in (({"settings": {MARK: 1}}, SENTENCE + "\n" + told), ({"settings": {"warn_tokens": 60_000}}, told),
                                   (None, told)):
                self.only(project)
                for harness in HARNESSES:
                    with self.subTest(stored=stored, harness=harness, project=project):
                        sid = self.new()
                        one, two = (self.run_hook(harness, self.payload(harness, 95_000, sid), env) for _ in range(2))
                        if harness in BLOCKERS:
                            self.assertEqual((one.get("decision"), two.get("decision")), ("block", "block"))
                            self.assertTrue(one["reason"].startswith(first + "\n[fillguard] context at 95,000 tokens"), one)
                            self.assertEqual(two["reason"].startswith("[fillguard] context at 95,000"), stored)
                            self.assertEqual(two["reason"] == one["reason"], not stored)
                        else:               # copilot: no block form; a warning waits for the next call, as for any fault
                            self.assertEqual(self.text(harness, one), first)
                            self.assertIn(NOTE if stored else first, self.text(harness, two))
                        sid = self.new()
                        self.assertEqual(self.said(harness, 85_000, sid, env), first)
                        if stored:
                            self.assertTrue(self.said(harness, 86_000, sid, env).startswith("[fillguard] context at 86,000"))
                            self.assertEqual(self.said(harness, 87_000, sid, env), "")

    def test_a_snoozed_session_gets_the_message_on_a_fault_of_the_users_settings_and_nothing_else(self):
        relative = {"KUMITE_USER_CONFIG": "user.json", "FILLGUARD_BLOCK_TOKENS": "120000"}
        for user, env, words in (({"settings": {"nope": 1}}, {}, "key nope"), (None, relative, "the path must be absolute")):
            self.only({"settings": {MARK: 1}}, user)
            for harness in HARNESSES:
                with self.subTest(words=words, harness=harness):
                    sid = self.new()
                    state.write_snooze(self.state_dir, ids.session_key(sid), off=True)
                    told = self.said(harness, 500_000, sid, env)
                    self.assertTrue(told.startswith("[fillguard] settings refused: user file ("), told)
                    self.assertIn(words, told)
                    self.assertTrue(told.endswith(" until it is fixed."), told)
                    self.assertEqual(self.said(harness, 500_000, sid, env), "")
        doc = " ".join((HOOK.parent.parent / "docs" / "context-guard.md").read_text(encoding="utf-8").split())
        self.assertIn("A snoozed session still gets the line, with no warning and no block beside it.", doc)

    def test_a_fault_that_was_mended_is_told_again_when_it_comes_back(self):
        for harness in HARNESSES:
            sid = self.new()
            for user, told in (({"settings": {"nope": 1}}, True), ({"settings": {"nope": 1}}, False), (USER, False),
                               ({"settings": {"nope": 1}}, True)):
                self.only(None, user)
                self.assertEqual("key nope" in self.said(harness, 5_000, sid), told)

    def test_a_relative_path_given_by_hand_counts(self):
        self.only(None, USER)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp)
        name, record = self.user_file.name, str(self.record("codex", 75_000, "c"))
        for env in ({}, {"KUMITE_USER_CONFIG": str(self.user_file)}, {"KUMITE_USER_CONFIG": "other.json"}):
            for argv, want in ((["config", "--json"], '"value": 70000'), (["check", "--json", "--path", record], '"warn_tokens": 70000'),
                               (["hook", "--no-state"], "mine 75,000 of 70,000")):
                out, err = io.StringIO(), io.StringIO()
                with self.subTest(argv=argv[0], env=env), mock.patch.dict(os.environ, env, clear=True), \
                        mock.patch.object(Path, "home", return_value=self.tmp), \
                        mock.patch.object(sys, "stdin", io.StringIO(json.dumps(self.payload("codex", 75_000, "c")))), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(cli.main(argv + ["--harness", "codex", "--user-config", name]), 0)
                    self.assertEqual(err.getvalue(), "")
                    self.assertIn(want, out.getvalue())

    def test_an_empty_name_is_no_user_file(self):
        out = guard.evaluate(self.payload("codex", 100_000, "e"), "codex", self.cfg, user_file="", state_dir=self.state_dir)
        self.assertEqual(out.action, "warn")

    def test_an_empty_variable_counts_as_not_set(self):
        empty = {"KUMITE_USER_CONFIG": ""}
        for project, limit, origin in ((None, 100_000, "built-in"), ({"settings": {"warn_tokens": 60_000}}, 60_000, "project file: settings")):
            self.only(project)
            for harness in HARNESSES:
                with self.subTest(harness=harness, limit=limit):
                    self.assertEqual(self.said(harness, limit - 1, environ=empty), "")
                    self.assertTrue(self.said(harness, limit, environ=empty).startswith("[fillguard] context at {:,}".format(limit)))
            for given in ((), ("--user-config", "")):           # hooks/guard_hook.py leaves the option out, another caller may not
                with self.subTest(given=given, limit=limit):
                    for fill in (limit - 1, limit):
                        out, err = io.StringIO(), io.StringIO()
                        with mock.patch.dict(os.environ, self.env(empty), clear=True), \
                                mock.patch.object(sys, "stdin", io.StringIO(json.dumps(self.payload("codex", fill, self.new())))), \
                                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                            self.assertEqual(cli.main(["hook", "--harness", "codex", "--config-dir", str(self.cfg),
                                                       "--state-dir", str(self.state_dir), *given]), 0)
                        self.assertEqual(err.getvalue(), "")
                        told = self.text("codex", json.loads(out.getvalue()) if out.getvalue() else None)
                        self.assertEqual(told.startswith("[fillguard] context at {:,}".format(limit)), fill == limit, told)
                        self.assertEqual(told == "", fill < limit, told)
                    code, out, err = self.config_command("--harness", "codex", *given, environ=empty)
                    self.assertEqual((code, err), (0, ""))
                    self.assertRegex(out, r"warn_tokens +%d +%s\n" % (limit, origin))
                    code, out, err = self.config_command("--harness", "codex", *given, "--json", environ=empty)
                    self.assertEqual((code, err), (0, ""))
                    shown = json.loads(out)
                    self.assertEqual(shown["user_settings"], {"refused": None, "in_force": None})
                    self.assertEqual(shown["settings"], dict(
                        {key: {"value": spec.default, "from": "built-in"} for key, spec in config.SPECS.items()},
                        warn_tokens={"value": limit, "from": origin}))

    def test_the_user_file_is_looked_at_with_is_file_and_its_errors_are_told(self):
        self.only(None, USER)
        for error in (PermissionError(MARK), OSError(MARK)):    # on a Python where is_file hides them it says "absent"
            with mock.patch.object(Path, "is_file", side_effect=error):
                self.assertIn("user file (%s): cannot be read (%s)" % (self.user_file, type(error).__name__), self.said("codex", 5_000))
        loop = self.tmp / "loop"
        loop.symlink_to(loop.name)
        try:
            absent = not loop.is_file()
        except OSError:
            absent = False
        self.assertEqual(self.said("codex", 5_000, environ={"KUMITE_USER_CONFIG": str(loop)}) == "", absent)

    def test_what_counts_as_no_user_file(self):
        folder, link = self.tmp / "folder", self.tmp / "link"
        folder.mkdir()
        link.symlink_to(MARK)
        (self.tmp / "plain").write_text("", encoding="utf-8")
        paths = [folder, link, self.tmp / "missing.json", self.tmp / "plain" / "x", os.path.abspath(os.devnull)]
        if hasattr(os, "mkfifo"):
            os.mkfifo(str(self.tmp / "pipe"))
            told = self.said_in_time("codex", 100_000, {"KUMITE_USER_CONFIG": str(self.tmp / "pipe")})
            self.assertTrue(told.startswith("[fillguard] context at 100,000"), told)
            paths.append(self.tmp / "pipe")                     # it does not wait there, so it can run in this process too
        for path in paths:
            told = self.said("codex", 100_000, environ={"KUMITE_USER_CONFIG": str(path)})
            self.assertTrue(told.startswith("[fillguard] context at 100,000"), (path, told))

    def test_the_texts_of_the_user_file_work_at_every_scope(self):
        blind = {"claude-code": cases.claude_no_usage(), "codex": cases.codex(0, null_info=True), "copilot": cases.copilot_noise()}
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
                    sid = self.new()                            # such a record names no model, so the event does
                    body = dict(self.payload(harness, 5_000, sid), model=MODEL)
                    self.record(harness, 5_000, sid).write_text(cases.encode(blind[harness], sid) * 25, encoding="utf-8")
                    self.assertEqual(self.text(harness, self.run_hook(harness, body)), "none " + harness)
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

    def test_json_holds_the_faults_of_both_files(self):
        for project, user in (({"settings": {MARK: 1}}, {"settings": {"nope": 1}}), (None, {"settings": {"nope": 1}}),
                              ({"settings": {MARK: 1}}, None), (None, None)):
            self.only(project, user)
            code, out, _err = self.config_command("--harness", "codex", "--json")
            self.assertNotEqual(out, "", (project, user))
            shown = json.loads(out)
            self.assertEqual(code, 2 if project or user else 0)
            for refused, word in ((shown["user_settings"]["refused"], "key nope" if user else None),
                                  (shown["project_file"]["refused"], "key %s" % MARK if project else None)):
                self.assertIn(word, str(refused)) if word else self.assertIsNone(refused)
            self.assertEqual(shown["settings"]["warn_tokens"], {"value": 100_000, "from": "built-in"})
        self.only({"settings": {MARK: 1}}, USER)
        code, out, _err = self.config_command("--harness", "codex", "--json", environ={"FILLGUARD_WARN_TOKENS": "x"})
        self.assertIn("FILLGUARD_WARN_TOKENS", json.loads(out)["user_settings"]["refused"])

    def test_validate_ends_with_2_for_a_refused_project_file_and_names_both_faults(self):
        self.only({"settings": {MARK: 1}}, USER)
        self.assertEqual([self.config_command("--harness", "codex", *more)[0] for more in ((), ("--validate",))], [2, 2])
        self.only({"settings": {"warn_tokens": 60_000}}, USER)
        self.assertEqual([self.config_command("--harness", "codex", *more)[0] for more in ((), ("--validate",))], [0, 0])
        self.only({"settings": {MARK: 1}}, {"models": {"m": {"block_tokens": 50_000}}})
        code, out, _err = self.config_command("--harness", "codex", "--validate", "--json")
        self.assertEqual(code, 2)
        self.assertNotEqual(out, "")
        self.assertIn("block_tokens=50000", str(json.loads(out)["user_settings"]["refused"]))
        self.assertIn(MARK, json.loads(out)["project_file"]["refused"])

    def test_a_fault_that_only_another_model_shows_is_found_by_validate(self):
        self.only({"models": {"other": {"warn_tokens": 60_000}}, "settings": {"warn_tokens": 65_000}}, USER)
        real = config._lowered

        def lowered(own, groups, environ):
            if len(groups) > 1:
                raise RuntimeError(MARK)
            return real(own, groups, environ)
        with mock.patch.object(config, "_lowered", lowered):
            self.assertEqual(self.config_command()[0], 0)
            code, out, _err = self.config_command("--harness", "codex", "--validate")
            self.assertEqual(code, 2)
            self.assertRegex(out, r"warn_tokens +70000 +user file: settings")
            self.only({"models": {"other": {"warn_tokens": 60_000}}, "settings": {"warn_tokens": 65_000}},
                      {"models": {"m": {"block_tokens": 50_000}}})
            out = self.config_command("--harness", "codex", "--validate", "--json")[1]
        self.assertIn("block_tokens=50000", str(json.loads(out)["user_settings"]["refused"]))
        self.assertIn(MARK, str(json.loads(out)["project_file"]["refused"]))

    def test_a_relative_user_file_is_told_and_the_environment_counts(self):
        out, err = io.StringIO(), io.StringIO()
        env = {"FILLGUARD_WARN_TOKENS": "80000", "KUMITE_USER_CONFIG": "user.json"}
        with mock.patch.dict(os.environ, env, clear=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["config", "--harness", "codex", "--user-config", "user.json", "--json"])
        self.assertEqual(code, 2)
        self.assertIn("user file (user.json): the path must be absolute", err.getvalue())
        self.assertEqual(json.loads(out.getvalue())["settings"]["warn_tokens"]["value"], 80_000)

    def test_with_refused_settings_of_the_user_a_project_limit_is_shown_without_effect(self):
        relative = {"KUMITE_USER_CONFIG": "user.json", "FILLGUARD_WARN_TOKENS": "80000"}
        built_in, more = "the built-in defaults", "the built-in defaults, the environment and the session"
        for user, env, value, in_force in (({"settings": {"nope": 1}}, {}, 100_000, built_in),
                                           ({"settings": {"block_tokens": 80_000}}, {}, 100_000, built_in),
                                           (USER, {"FILLGUARD_WARN_TOKENS": "x"}, 100_000, built_in),
                                           (None, relative, 80_000, more)):
            for limit in (60_000, 150_000):
                self.only({"settings": {"warn_tokens": 70_000}, "models": {"m-*": {"warn_tokens": limit}}}, user)
                argv = ["--harness", "codex", "--model", MODEL] + (["--user-config", "user.json"] if env is relative else [])
                with self.subTest(user=user, env=env, limit=limit):
                    code, out, err = self.config_command(*argv, environ=env)
                    self.assertEqual((code, out), (2, "project file without effect: warn_tokens %d (project file: models.m-*): "
                                                      "the user's settings are refused\n" % limit))
                    self.assertTrue(err.startswith("fillguard: settings refused: "), err)
                    self.assertTrue(err.endswith(". Using %s until it is fixed.\n" % in_force), err)
                    code, out, again = self.config_command(*argv, "--json", environ=env)
                    self.assertEqual((code, again), (2, err))
                    shown = json.loads(out)
                    self.assertEqual(shown["project_file"], {"refused": None, "without_effect": {
                        "value": limit, "from": "project file: models.m-*", "why": "the user's settings are refused"}})
                    self.assertEqual(shown["user_settings"]["in_force"], in_force)
                    self.assertEqual(shown["settings"]["warn_tokens"]["value"], value)
        for project in (None, {}, {"models": {"other": {"warn_tokens": 60_000}}}, {"settings": {MARK: 1}}):
            self.only(project, {"settings": {"nope": 1}})       # no limit for this model, or none that is valid
            self.assertEqual(self.config_command()[1], "")
            self.assertIsNone(json.loads(self.config_command("--harness", "codex", "--json")[1])["project_file"]["without_effect"])
        self.only({"settings": {"warn_tokens": 60_000}}, USER)
        self.assertEqual(json.loads(self.config_command("--harness", "codex", "--json")[1])["user_settings"],
                         {"refused": None, "in_force": None})

    def test_validate_says_the_same_of_the_model_for_which_the_users_settings_are_refused(self):
        user = {"harness_models": {"codex": {"m": {"block_tokens": 50_000}}}}
        why = "the user's settings are refused (harness codex, model m)"
        self.only({"settings": {"warn_tokens": 60_000}}, user)
        code, out, err = self.config_command("--harness", "codex", "--validate")
        self.assertEqual((code, out), (2, "project file without effect: warn_tokens 60000 (project file: settings): %s\n" % why))
        self.assertIn("block_tokens=50000", err)
        self.assertTrue(err.endswith(". Using the built-in defaults until it is fixed. (harness codex, model m)\n"), err)
        shown = json.loads(self.config_command("--harness", "codex", "--validate", "--json")[1])
        self.assertEqual(shown["project_file"]["without_effect"], {"value": 60_000, "from": "project file: settings", "why": why})
        self.assertEqual(shown["user_settings"]["in_force"], "the built-in defaults")

    def test_validate_checks_the_users_settings_with_no_name_of_the_project_file(self):
        project = {"models": {"m-7": {"warn_tokens": 60_000}}, "aliases": {"m-8": "x"}}
        user = {"models": {"m-*": {"block_tokens": 50_000}}}    # refused for each such model, and none is named
        for named, want in ((None, 0), (project, 0)):
            self.only(named, user)
            code, _out, err = self.config_command("--harness", "codex", "--validate")
            self.assertEqual((code, err), (want, ""))
        self.only(project, dict(user, aliases={"m-9": "x"}))    # the user file names one itself
        code, _out, err = self.config_command("--harness", "codex", "--validate")
        self.assertEqual(code, 2)
        self.assertIn("model m-9)", err)

    def test_validate_does_not_try_the_target_of_an_alias_and_the_help_and_the_docs_say_so(self):
        self.only(None, {"models": {"m-*": {"block_tokens": 50_000}}, "aliases": {"mine": "m-7"}})
        self.assertEqual([self.config_command("--harness", "codex", *more)[0] for more in (("--validate",), ("--model", "m-7"))], [0, 2])
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"COLUMNS": "400"}), contextlib.redirect_stdout(out), self.assertRaises(SystemExit):
            cli.main(["config", "--help"])
        doc = (HOOK.parent.parent / "docs" / "context-guard.md").read_text(encoding="utf-8")
        row = "".join(line for line in doc.splitlines() if line.startswith("| `config "))
        for text in (" ".join(out.getvalue().split()), row.replace("`", "")):
            self.assertIn("the harnesses, the models and the alias names that the files hold", text)
            self.assertIn("try a model id that stands only as the target of an alias with --model", text)

    def test_validate_checks_the_users_settings_before_the_project_file_is_read(self):
        code = ("real = config.resolve\n"
                "def resolve(harness, model, layers=(), *more):\n"
                "    if not any(layer.name == config.LAYER_PROJECT for layer in layers):\n"
                "        seen.append([harness, model])\n"
                "    return real(harness, model, layers, *more)\n"
                "config.resolve = resolve\n"
                "own = config._without_project\n"              # the user's part of each resolve, one with a project layer too
                "def alone(harness, model, *more):\n"
                "    seen.append([harness, model, 'own'])\n"
                "    return own(harness, model, *more)\n"
                "config._without_project = alone\n")
        project = {"models": {"m-7": {"warn_tokens": 60_000}}, "aliases": {"m-8": "x"}, "harnesses": {"other": {}}}
        good = {"models": {"m-1": {"warn_tokens": 70_000}, "m-2": {}}, "aliases": {"m-3": "x"}}
        for what, user, last in (("good settings", good, "m-3"), ("a refused model", dict(good, models={"m-2": {"block_tokens": 50_000}}), "m-2")):
            self.only(project, user)
            with self.subTest(what=what):
                seen = self.traced(code, ["config", "--validate", "--harness", "codex", "--config-dir", str(self.cfg),
                                          "--user-config", str(self.user_file)], self.env())
                self.assertIn("project file", seen)
                first = seen.index("project file")
                self.assertIn(["claude-code", last], seen[:first])
                own = [one for one in seen[first:] if one[-1] == "own"]
                self.assertEqual([one for one in seen[first:] if one != "project file" and one not in own], [])     # nothing of the user is left
                self.assertIn(["codex", None, "own"], seen[:first])
                self.assertEqual([one for one in own if one not in seen[:first]], [])       # inside a mixed one: only what was complete
                self.assertEqual([one for one in seen if one[1] in ("m-7", "m-8") or one[0] == "other"], [])

    def test_it_says_that_the_user_switched_the_guard_off(self):
        state.write_snooze(self.state_dir, ids.session_key("a"), off=True)
        snoozed = ("--state-dir", str(self.state_dir), "--key", ids.session_key("a"))
        for user, env, argv, by in (({"settings": {"enabled": False}}, {}, (), "user file: settings"),
                                    (USER, {"FILLGUARD_OFF": "1"}, (), "env FILLGUARD_OFF"),
                                    ({"settings": {"nope": 1}}, {"FILLGUARD_OFF": "1"}, (), "env FILLGUARD_OFF"),
                                    (USER, {}, snoozed, "session: snooze --off"), (USER, {}, (), None)):
            self.only(None, user)
            with self.subTest(by=by, user=user):
                out = self.config_command("--harness", "codex", *argv, environ=env)[1]
                self.assertEqual(out.endswith("the guard is switched off (%s)\n" % by), by is not None, out)
                self.assertEqual("switched off" in out, by is not None)
                self.assertEqual(json.loads(self.config_command("--harness", "codex", "--json", *argv, environ=env)[1])["switched_off"], by)

    def test_what_the_output_cannot_encode_is_shown_escaped(self):
        for project, user in (({"settings": {"caf\u00e9\u4e2d\x1b": 1}}, None), (None, {"settings": {"caf\u00e9\u4e2d\x1b": 1}}),
                              ({"models": {"caf\u00e9\u4e2d*": {"warn_tokens": 60_000}}}, None),
                              ({"models": {"caf\u00e9\u4e2d*": {"warn_tokens": 160_000}}}, None)):
            self.only(project, user)
            for encoding, want in (("ascii", "caf\\xe9\\u4e2d"), ("latin-1", "caf\u00e9\\u4e2d"), ("utf-8", "caf\u00e9\u4e2d")):
                out, err = (io.TextIOWrapper(io.BytesIO(), encoding=encoding) for _ in range(2))
                argv = ["config", "--harness", "codex", "--model", "caf\u00e9\u4e2d", "--config-dir", str(self.cfg)]
                with self.subTest(encoding=encoding), mock.patch.dict(os.environ, {}, clear=True), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    try:
                        cli.main(argv + (["--user-config", str(self.user_file)] if user else []))
                    except UnicodeEncodeError as exc:
                        self.fail(str(exc))
                    shown = []
                    for stream in (out, err):
                        stream.flush()
                        shown.append(stream.buffer.getvalue().decode(encoding))
                    self.assertIn(want, shown[1 if user else 0].split("order,")[-1])
                    self.assertNotIn("\x1b", "".join(shown))

    def test_the_order_that_it_prints(self):
        self.only()
        self.assertIn("order, lowest to highest: built-in, the user file by scope (settings, harnesses, models, harness_models), "
                      "a lower warn_tokens of the project file, env, session\n", self.config_command()[1])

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

    def test_a_limit_has_no_effect_in_a_session_whose_state_cannot_be_read(self):
        sid = self.new()
        key, why = ids.session_key(sid), "the state of the session cannot be read"
        argv = ("--harness", "codex", "--state-dir", str(self.state_dir), "--key", key)
        path = self.state_dir / ("fillguard-%s.json" % key)
        state.write_snooze(self.state_dir, key, extend=20_000)
        alias = {"aliases": {"mine": "*"}}
        for limit, user, value, origin, own in ((60_000, None, 120_000, "built-in", alias), (1_000, USER, 90_000, "user file: settings", alias),
                                                (60_000, dict(USER, **alias), 90_000, "user file: settings", {})):  # only the user file has it
            self.only(dict(own, models={"mine": {"warn_tokens": limit}}), user)
            counted = max(limit, 50_000) + 20_000
            for text in (None, '{"anchor": 60000}', "{not json", "[]", '{"anchor": "x"}'):
                path.unlink() if path.exists() else None
                if text is not None:
                    self.write(path, text)
                known = text is None or "60000" in text         # no state yet is no fault
                with self.subTest(limit=limit, text=text, own=own):
                    told = self.said("codex", counted, sid)     # as the hook: it warns, or its warning came at 60,000
                    self.assertEqual(told != "", text is None)
                    if text is not None:
                        self.write(path, text)
                    else:
                        path.unlink()
                    code, out, err = self.config_command(*argv, "--model", MODEL)
                    self.assertEqual((code, err), (0, ""))
                    line = "project file without effect: warn_tokens %d (project file: models.mine): %s\n" % (limit, why)
                    self.assertEqual(line in out, not known, out)
                    self.assertRegex(out, r"warn_tokens +%d " % (counted if known else value))
                    shown = json.loads(self.config_command(*argv, "--model", MODEL, "--json")[1])
                    self.assertEqual(shown["project_file"], {"refused": None, "without_effect": None if known else {
                        "value": limit, "from": "project file: models.mine", "why": why}})
                    if not known:
                        self.assertEqual(shown["settings"]["warn_tokens"], {
                            "value": value, "from": origin + ", session: extended by 20000"})
        self.only({"settings": {"warn_tokens": 150_000}})       # it would have no effect with a state either
        self.assertIn("without effect: warn_tokens 150000 (project file: settings): it is not below", self.config_command(*argv)[1])
        self.only({"settings": {MARK: 1}})
        self.assertIn("project file refused, it does not count", self.config_command(*argv)[1])
        doc = " ".join((HOOK.parent.parent / "docs" / "context-guard.md").read_text(encoding="utf-8").split())
        self.assertIn("also one that has none because the state of that session cannot be read.", doc)

    def test_validate_keeps_the_reason_of_the_session_beside_a_fault_for_another_model(self):
        key = ids.session_key(self.new())
        self.state_dir.mkdir()
        path = self.state_dir / ("fillguard-%s.json" % key)
        argv = ("--harness", "codex", "--model", MODEL, "--state-dir", str(self.state_dir), "--key", key, "--validate")
        lost, refused = "the state of the session cannot be read", "the user's settings are refused (harness claude-code, model other)"
        for text, project, limit, origin, why in (
                ("{not json", {"settings": {"warn_tokens": 60_000}}, 60_000, "settings", lost),
                ("{}", {"settings": {"warn_tokens": 150_000}}, 150_000, "settings", "it is not below 100000 (built-in)"),
                # the session asked for has no reason of its own: the one for the other model is told
                ("{}", {"settings": {"warn_tokens": 60_000}}, 60_000, "settings", refused),
                ("{not json", {"models": {"other": {"warn_tokens": 60_000}}}, 60_000, "models.other", refused)):
            self.only(project, {"models": {"other": {"block_tokens": 50_000}}})
            self.write(path, text)
            with self.subTest(text=text, project=project):
                code, out, err = self.config_command(*argv)
                self.assertEqual((code, out), (2, "project file without effect: warn_tokens %d (project file: %s): %s\n" % (limit, origin, why)))
                self.assertIn("block_tokens=50000", err)
                code, out, err = self.config_command(*argv, "--json")
                self.assertEqual(code, 2)
                self.assertIn("block_tokens=50000", err)
                self.assertEqual(json.loads(out)["project_file"], {"refused": None, "without_effect": {
                    "value": limit, "from": "project file: " + origin, "why": why}})

    def test_validate_shows_no_limit_without_effect_beside_a_refused_project_file(self):
        # refused by an alias of the user, which does not count for the model whose settings are refused
        self.only({"settings": {"warn_tokens": 60_000}, "models": {"mine": {"warn_tokens": 60_000}}},
                  {"aliases": {"mine": MARK + "[z-a]"}, "models": {"other": {"block_tokens": 50_000}}})
        code, out, err = self.config_command("--harness", "codex", "--validate")
        self.assertEqual((code, out), (2, ""))
        self.assertIn(GLOB, err)
        self.assertIn("block_tokens=50000", err)
        code, out, _err = self.config_command("--harness", "codex", "--validate", "--json")
        self.assertEqual(code, 2)
        shown = json.loads(out)
        self.assertIn(GLOB, shown["project_file"]["refused"])
        self.assertIn("block_tokens=50000", shown["user_settings"]["refused"])
        self.assertIsNone(shown["project_file"]["without_effect"])

    def test_a_key_that_is_no_session_key_is_a_usage_error_as_for_snooze(self):
        self.only({"settings": {"warn_tokens": 60_000}})
        folder, good = ("--state-dir", str(self.state_dir)), ids.session_key("a")
        for key in ("", "xyz", good[:-1], good + "0", good + "\n", "g" * 16):
            with self.subTest(key=key):
                err = io.StringIO()
                with contextlib.redirect_stderr(err):
                    self.assertEqual(cli.main(["snooze", "--off", "--key", key, *folder]), 2)
                self.assertIn("--key must be 16 hex digits", err.getvalue())
                for more in ((), ("--json",), ("--validate",)):
                    self.assertEqual(self.config_command("--harness", "codex", *folder, "--key", key, *more), (2, "", err.getvalue()))
                self.assertEqual(self.config_command("--harness", "codex", "--key", key)[0], 0)     # no folder: no session is looked up
        self.assertEqual(self.config_command("--harness", "codex", *folder, "--key", good)[0], 0)

    def test_an_empty_state_folder_is_the_current_one_as_in_the_hook(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp)
        self.only({"settings": {"warn_tokens": 60_000}})
        argv = ("--harness", "codex", "--state-dir", "", "--key")
        for key in ("", "xyz"):
            for more in ((), ("--json",)):
                with self.subTest(key=key, more=more):
                    self.assertEqual(self.config_command(*argv, key, *more),
                                     (2, "", "fillguard: --key must be 16 hex digits, as printed in the warning\n"))
        key, why = ids.session_key(self.new()), "the state of the session cannot be read"
        state.write_snooze("", key, extend=20_000)
        for text, value in (("{}", 80_000), ("{not json", 120_000)):
            self.write(self.tmp / ("fillguard-%s.json" % key), text)
            lost = value == 120_000
            with self.subTest(text=text):
                code, out, err = self.config_command(*argv, key)
                self.assertEqual((code, err), (0, ""))
                self.assertRegex(out, r"warn_tokens +%d .*session: extended by 20000" % value)
                self.assertEqual("project file without effect: warn_tokens 60000 (project file: settings): %s\n" % why in out, lost, out)
                code, out, err = self.config_command(*argv, key, "--json")
                self.assertEqual((code, err), (0, ""))
                shown = json.loads(out)
                self.assertEqual(shown["settings"]["warn_tokens"]["value"], value)
                self.assertEqual(shown["project_file"], {"refused": None, "without_effect": {
                    "value": 60_000, "from": "project file: settings", "why": why} if lost else None})

    def test_a_state_folder_without_a_key_looks_up_no_session(self):
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.tmp)
        self.only({"settings": {"warn_tokens": 60_000}})
        for folder in (str(self.state_dir), ""):
            with self.subTest(folder=folder), \
                    mock.patch.object(cli.state, "load", wraps=state.load) as load, \
                    mock.patch.object(cli.state, "read_snooze", wraps=state.read_snooze) as read_snooze:
                try:
                    code, out, err = self.config_command("--harness", "codex", "--state-dir", folder)
                    again = self.config_command("--harness", "codex", "--state-dir", folder, "--json")
                except TypeError as exc:
                    self.fail("the missing key was looked at: %s" % exc)
                load.assert_not_called()
                read_snooze.assert_not_called()
                self.assertEqual((code, err), (0, ""))
                self.assertRegex(out, r"warn_tokens +60000 +project file: settings\n")
                self.assertNotIn("without effect", out)
                self.assertEqual((again[0], again[2]), (0, ""))
                shown = json.loads(again[1])
                self.assertEqual(shown["settings"]["warn_tokens"], {"value": 60_000, "from": "project file: settings"})
                self.assertEqual(shown["project_file"], {"refused": None, "without_effect": None})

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
