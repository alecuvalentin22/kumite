import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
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

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import kit_version_check  # noqa: E402

SOURCE = ROOT / "tools" / "kit_version_check.py"
REAL_OWN_ROOT = kit_version_check.own_root


def child_env(encoding="utf-8"):
    """The environment of a child process: no PYTHON* variable of the caller, the named output encoding."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("PYTHON")}
    env["PYTHONIOENCODING"] = encoding
    return env


def run_tool(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = kit_version_check.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class World:
    """A temporary HOME with a registry, an own kit, and a focus folder; the real HOME is never read."""

    def __init__(self, test, installed="0.1.9", own=None, registry=True):
        self.test = test
        self.tmp = tempfile.TemporaryDirectory()
        test.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.home = self.root / "home"
        (self.home / ".claude" / "plugins").mkdir(parents=True)
        self.registry = self.home / ".claude" / "plugins" / "installed_plugins.json"
        if registry:
            self.write_registry([installed])
        self.own = self.root / "own"
        self.write_kit(self.own, own or installed)
        patcher = mock.patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home),
                                               "CODEX_HOME": str(self.root / "codex")})
        patcher.start()
        test.addCleanup(patcher.stop)
        owner = mock.patch.object(kit_version_check, "own_root", lambda run: self.own)
        owner.start()
        test.addCleanup(owner.stop)
        self.focus = self.root / "focus"
        self.focus.mkdir()

    def write_registry(self, versions, key="kumite@kumite"):
        entries = [{"scope": "user", "installPath": "cache/kumite/kumite/%s-%d" % (v, i), "version": v}
                   for i, v in enumerate(versions)]
        self.registry.write_text(json.dumps({"version": 2, "plugins": {key: entries}}), encoding="utf-8")

    def write_kit(self, folder, claude, github=None):
        for rel, version in ((".claude-plugin", claude), (".github/plugin", github or claude)):
            (folder / rel).mkdir(parents=True, exist_ok=True)
            (folder / rel / "plugin.json").write_text(json.dumps({"name": "kumite", "version": version}), encoding="utf-8")

    def put(self, rel, text):
        path = self.focus / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def good(self, charter="Kit: 0.1.9\n", log="- Kit: 0.1.9\n"):
        self.put("charter.md", charter)
        self.put("log.md", log)

    def check(self, *extra, harness="claude-code"):
        return run_tool("--harness", harness, "--focus", str(self.focus), *extra)


class ZeroAndOneTests(unittest.TestCase):
    def test_same_version_is_exit_0(self):
        w = World(self)
        w.good()
        code, out, err = w.check()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("installed 0.1.9", out)

    def test_entries_same_version_other_paths_is_exit_0(self):
        w = World(self)
        w.write_registry(["0.1.9", "0.1.9"])
        w.good()
        self.assertEqual(w.check()[0], 0)

    def test_older_charter_field_is_exit_1(self):
        w = World(self)
        w.good(charter="Kit: 0.1.8\n")
        code, out, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("charter.md: older kit 0.1.8", err)

    def test_dash_and_plain_field_forms_both_match(self):
        w = World(self)
        w.good(charter="- Kit: 0.1.8\n", log="Kit: 0.1.7\n")
        code, out, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("charter.md: older kit 0.1.8", err)
        self.assertIn("log.md: older kit 0.1.7", err)

    def test_last_field_in_a_file_counts(self):
        w = World(self)
        w.good(log="- Kit: 0.1.5\n- Kit: 0.1.9\n")
        self.assertEqual(w.check()[0], 0)

    def test_last_field_line_in_another_form_is_exit_1(self):
        w = World(self)
        for line in ("- Kit:  0.1.7", "Kit:0.1.7", "Kit:", "  - Kit: 0.1.7", "* Kit: 0.1.7", "**Kit:** 0.1.7", "kit: 0.1.7"):
            for name in ("charter.md", "log.md", "next.md", "HANDED-BACK"):
                w.good()
                w.put("next.md", "Kit: 0.1.9\n")
                w.put("HANDED-BACK", "Kit: 0.1.9\n")
                w.put(name, "Kit: 0.1.9\n%s\n" % line)
                code, out, err = w.check()
                self.assertEqual(code, 1, (name, line))
                self.assertIn("%s: the last `Kit:` line cannot be read" % name, err)
        w.put("HANDED-BACK", "Kit: 0.1.9\n")
        w.good(log="- Kit:0.1.7\n- Kit: 0.1.9\n")
        self.assertEqual(w.check()[0], 0)

    def test_path_part_is_the_whole_version_up_to_a_boundary(self):
        w = World(self)
        for part in ("0.1.8-backup/tools", "0.1.8_old/tools", "0.1.8b/tools", "0.1.8" + ".1/tools", "0.1.8" + ".9",
                     "0.1.8+local/tools", "0.1.8+local", "0.1.8-", "0.1.8-backup", "0.1.8~old/tools", "0.1.8@old/tools",
                     "0.1.8%20old/tools", "0.1.8=old/tools", "0.1.8.+old/tools", "0.1.8--old/tools", "0.1.10+local/tools"):
            w.good(charter="Kit: 0.1.9\nSee /c/kumite/%s\n" % part)
            self.assertEqual(w.check()[0], 0, part)
        for end in ("/tools", "", ".", "...", ",", ":", ";", " then", "\t", "`", "'", '"', ")", "]", "}", "|x", "*", ">x", "<x",
                    "#top", "&&ls", "\\tools", "-> new", ", then", ":/bin", " - then"):
            w.good(charter="Kit: 0.1.9\nSee /c/kumite/0.1.8%s\n" % end)
            self.assertEqual(w.check()[0], 1, end)
        for name in ("my+kumite", "my-kumite", "my.kumite", "my@kumite", "mykumite"):
            w.good(charter="Kit: 0.1.9\nSee /c/%s/0.1.8/tools\n" % name)
            self.assertEqual(w.check()[0], 0, name)


    def test_dated_changes_line_is_not_a_field(self):
        w = World(self)
        w.good(charter="Kit: 0.1.9\n\n## Changes\n- 2026-12-01: Kit: 0.1.5 became 0.1.9\n")
        self.assertEqual(w.check()[0], 0)
        w.good(charter="## Changes\n- 2026-12-01: Kit: 0.1.9\n")
        code, out, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("charter.md: no kit line", err)

    def test_older_cache_path_in_brief_is_exit_1(self):
        w = World(self)
        brief = w.root / "brief.md"
        brief.write_text("Kit: 0.1.9\nRun /x/cache/kumite/kumite/0.1.8/tools/a.py\n", encoding="utf-8")
        code, out, err = run_tool("--harness", "claude-code", "--brief", str(brief))
        self.assertEqual(code, 1)
        self.assertIn("older kit path kumite/0.1.8", err)

    def test_bare_version_in_prose_does_not_count(self):
        w = World(self)
        w.good(charter="Kit: 0.1.9\nThis ran once on 0.1.5 and on version 0.1.4.\n")
        self.assertEqual(w.check()[0], 0)

    def test_log_path_above_last_kit_field_does_not_count(self):
        w = World(self)
        w.good(log="1 ran /c/kumite/0.1.5/x\n- Kit: 0.1.9\n")
        self.assertEqual(w.check()[0], 0)
        w.good(log="- Kit: 0.1.9\n2 ran /c/kumite/0.1.5/x\n")
        self.assertEqual(w.check()[0], 1)

    def test_copy_field_is_printed_and_not_compared(self):
        w = World(self)
        w.good(charter="Kit: copy (checkout 0.1.2)\n")
        code, out, err = w.check()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("not compared: charter.md", out)

    def test_unknown_kit_is_exit_1(self):
        w = World(self)
        w.good(charter="Kit: unknown (loaded folder not known)\n")
        code, out, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("unknown kit unknown", err)

    def test_newer_version_is_exit_1(self):
        w = World(self)
        w.good(charter="Kit: 0.2.0\n")
        code, out, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("newer kit 0.2.0", err)

    def test_charter_without_kit_line_is_exit_1(self):
        w = World(self)
        w.good(charter="Goal only.\n")
        code, out, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("charter.md: no kit line", err)

    def test_lane_brief_without_kit_line_is_exit_1(self):
        w = World(self)
        brief = w.root / "lane-brief.md"
        brief.write_text("# Brief\nBase sha: abc\n", encoding="utf-8")
        code, out, err = run_tool("--harness", "claude-code", "--brief", str(brief))
        self.assertEqual(code, 1)
        self.assertIn("no kit line", err)

    def test_tool_run_from_older_kit_is_exit_1(self):
        w = World(self, own="0.1.8")
        w.good()
        code, out, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("run from an older kit", err)

    def test_every_file_in_briefs_is_read(self):
        w = World(self)
        w.good()
        w.put("briefs/U1.md", "Kit: 0.1.5\n")
        w.put("briefs/U2.md", "Kit: 0.1.9\n")
        w.put("briefs/U3", "Kit: 0.1.4\n")
        code, out, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("briefs/U1.md: older kit 0.1.5", err)
        self.assertIn("briefs/U3: older kit 0.1.4", err)
        self.assertNotIn("U2", err)

    def test_brief_of_a_merged_unit_warns_and_units_md_makes_no_difference(self):
        w = World(self)
        w.good()
        w.put("briefs/U1.md", "Kit: 0.1.5\n")
        merged = "| unit | state |\n|---|---|\n| U1 add | merged |\n"
        for units in (None, merged, "not a table\n", "| unit | state |\n| U1 |\n", "| unit | state |\n|---|---|\n| U1 | a | b |\n" + merged, b"\xff\xfe"):
            path = w.focus / "units.md"
            if units is None:
                path.unlink() if path.exists() else None
            elif isinstance(units, bytes):
                path.write_bytes(units)
            else:
                path.write_text(units, encoding="utf-8")
            code, out, err = w.check()
            self.assertEqual(code, 1, units)
            self.assertIn("briefs/U1.md: older kit 0.1.5", err)
            self.assertNotIn("units.md", out + err)

    def test_absent_optional_files_are_printed(self):
        w = World(self)
        w.good()
        code, out, err = w.check()
        for name in ("next.md", "HANDED-BACK", "briefs"):
            self.assertIn("absent: %s" % name, out)

    def test_next_and_hand_back_are_read(self):
        w = World(self)
        w.good()
        w.put("next.md", "Kit: 0.1.5\n")
        w.put("HANDED-BACK", "Kit: 0.1.4\n")
        code, out, err = w.check()
        self.assertEqual(code, 1)
        self.assertIn("next.md: older kit 0.1.5", err)
        self.assertIn("HANDED-BACK: older kit 0.1.4", err)

    def test_copilot_kit_root_reads_the_github_manifest(self):
        w = World(self)
        kit = w.root / "kit"
        w.write_kit(kit, "0.1.8", "0.1.9")
        w.good()
        code, out, err = w.check("--kit-root", str(kit), harness="copilot")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("installed 0.1.9", out)

    def test_claude_kit_root_skips_the_registry(self):
        w = World(self, registry=False)
        kit = w.root / "kit"
        w.write_kit(kit, "0.1.9")
        w.good()
        self.assertEqual(w.check("--kit-root", str(kit))[0], 0)


class KeptTests(unittest.TestCase):
    KEPT = "- Kit kept: 0.1.8 (installed 0.1.9) until U1, U2\n"

    def test_kept_line_is_printed_as_a_note_and_changes_no_finding(self):
        w = World(self)
        w.good(charter="Kit: 0.1.8\n", log="- Kit: 0.1.8\n" + self.KEPT)
        w.put("briefs/U1.md", "Kit: 0.1.8\n")
        code, out, err = w.check()
        self.assertEqual(code, 1)
        for label in ("charter.md", "log.md", "briefs/U1.md"):
            self.assertIn("warning: %s: older kit 0.1.8" % label, err)
        self.assertIn("note: log.md:2: " + self.KEPT.strip(), out)
        w.put("log.md", "- Kit: 0.1.8\n")
        self.assertEqual(w.check()[2], err)

    def test_kept_line_never_makes_a_clean_folder_warn_or_fail(self):
        w = World(self)
        w.good(log="- Kit: 0.1.9\n" + self.KEPT)
        code, out, err = w.check()
        self.assertEqual((code, err), (0, ""))
        self.assertIn("note: log.md:2: ", out)

    def test_every_kept_line_is_printed_in_any_case_and_markup(self):
        w = World(self)
        lines = ["**KIT KEPT:** 0.1.8 until U1", "* kit  kept end U1, U2", "Kit kept", "- Kit kept: unreadable ~~",
                 "- _Kit_ _kept_: 0.1.8 until U1"]
        w.good(log="- Kit: 0.1.9\n" + "".join(text + "\n" for text in lines))
        code, out, err = w.check()
        self.assertEqual((code, err), (0, ""))
        for number, text in enumerate(lines, 2):
            self.assertIn("note: log.md:%d: %s" % (number, text), out)

    def test_kept_words_in_other_files_are_not_notes(self):
        w = World(self)
        w.good()
        w.put("next.md", "Kit: 0.1.9\n" + self.KEPT)
        w.put("briefs/U1.md", "Kit: 0.1.9\n" + self.KEPT)
        code, out, err = w.check()
        self.assertEqual((code, err), (0, ""))
        self.assertNotIn("note:", out)

    def test_old_paths_warn_in_every_file_with_a_kept_line(self):
        w = World(self)
        path = "Run /c/kumite/kumite/0.1.8/tools/a.py\n"
        w.good(charter="Kit: 0.1.9\n" + path, log="- Kit: 0.1.9\n" + self.KEPT + path)
        w.put("next.md", "Kit: 0.1.9\n" + path)
        w.put("briefs/U1.md", "Kit: 0.1.9\n" + path)
        code, out, err = w.check()
        self.assertEqual(code, 1)
        for label in ("charter.md", "log.md", "next.md", "briefs/U1.md"):
            self.assertIn("warning: %s: older kit path kumite/0.1.8" % label, err)

    def test_separate_brief_warns_with_a_kept_line(self):
        w = World(self)
        w.good(charter="Kit: 0.1.8\n", log="- Kit: 0.1.8\n" + self.KEPT)
        brief = w.root / "U1.md"
        brief.write_text("Kit: 0.1.8\n", encoding="utf-8")
        code, out, err = w.check("--brief", str(brief))
        self.assertEqual(code, 1)
        self.assertIn("U1.md: older kit 0.1.8", err)


class ExitTwoTests(unittest.TestCase):
    def assert_exit_2(self, result, *fragments):
        code, out, err = result
        self.assertEqual(code, 2, err)
        for fragment in fragments:
            self.assertIn(fragment, err)
        return err

    def test_missing_registry_is_exit_2(self):
        w = World(self, registry=False)
        w.good()
        self.assert_exit_2(w.check(), "installed_plugins.json", "FileNotFoundError")

    def test_unreadable_registry_is_exit_2(self):
        w = World(self, registry=False)
        w.registry.mkdir()
        w.good()
        self.assert_exit_2(w.check(), "installed_plugins.json", "IsADirectoryError")

    def test_bad_json_is_exit_2(self):
        w = World(self)
        w.registry.write_text("{not json", encoding="utf-8")
        w.good()
        self.assert_exit_2(w.check(), "bad JSON")

    def test_constants_outside_json_are_exit_2(self):
        w = World(self)
        w.good()
        kit = w.root / "kit"
        w.write_kit(kit, "0.1.9")
        for constant in ("NaN", "Infinity", "-Infinity"):
            w.registry.write_text('{"plugins": {"kumite@k": [{"version": "0.1.9"}]}, "x": %s}' % constant, encoding="utf-8")
            self.assert_exit_2(w.check(), "installed_plugins.json", "bad JSON")
            (kit / ".claude-plugin" / "plugin.json").write_text('{"version": "0.1.9", "x": %s}' % constant, encoding="utf-8")
            self.assert_exit_2(w.check("--kit-root", str(kit)), "plugin.json", "bad JSON")

    def test_own_root_that_cannot_be_resolved_is_exit_2(self):
        w = World(self)
        w.good()
        gone = str(w.own / "tools" / "gone.py")
        with mock.patch.object(kit_version_check, "own_root", REAL_OWN_ROOT), \
                mock.patch.object(kit_version_check, "__file__", gone):
            self.assert_exit_2(w.check(), "gone.py", "FileNotFoundError")

    def test_registry_wrong_shape_is_exit_2(self):
        w = World(self)
        for body in ("[]", '{"plugins": []}', '{"version": 2}', '{"plugins": {"kumite@k": {"version": "0.1.9"}}}',
                     '{"plugins": {"kumite@k": ["x"]}}'):
            w.registry.write_text(body, encoding="utf-8")
            w.good()
            self.assert_exit_2(w.check())

    def test_no_kumite_entry_is_exit_2(self):
        w = World(self)
        w.registry.write_text('{"plugins": {"other@x": [{"version": "0.1.9"}]}}', encoding="utf-8")
        w.good()
        self.assert_exit_2(w.check(), "no `kumite@` entry")

    def test_empty_entry_list_is_exit_2(self):
        w = World(self)
        w.registry.write_text('{"plugins": {"kumite@kumite": []}}', encoding="utf-8")
        w.good()
        self.assert_exit_2(w.check(), "non-empty list")

    def test_entry_without_version_is_exit_2(self):
        w = World(self)
        w.registry.write_text('{"plugins": {"kumite@kumite": [{"scope": "user"}]}}', encoding="utf-8")
        w.good()
        self.assert_exit_2(w.check(), "`version` is not x.y.z")

    def test_entries_disagree_is_exit_2(self):
        w = World(self)
        w.write_registry(["0.1.8", "0.1.9"])
        w.good()
        self.assert_exit_2(w.check(), "disagree")

    def test_version_not_three_numbers_is_exit_2(self):
        w = World(self)
        # The four-part value is joined here: as one literal the leak scan reads it as an address.
        for value in ("0.1", "0.1.9-rc1", "v0.1.9", "0.1.9" + ".1", ""):
            w.write_registry([value])
            w.good()
            self.assert_exit_2(w.check(), "`version` is not x.y.z")

    def test_invalid_utf8_is_exit_2(self):
        w = World(self)
        w.good()
        (w.focus / "next.md").write_bytes(b"Kit: 0.1.9 \xff\xfe\n")
        self.assert_exit_2(w.check(), "next.md", "UnicodeDecodeError")

    def test_missing_manifest_is_exit_2(self):
        w = World(self)
        w.good()
        self.assert_exit_2(w.check("--kit-root", str(w.root / "nokit")), "plugin.json", "FileNotFoundError")

    def test_unreadable_manifest_is_exit_2(self):
        w = World(self)
        kit = w.root / "kit"
        (kit / ".claude-plugin" / "plugin.json").mkdir(parents=True)
        w.good()
        self.assert_exit_2(w.check("--kit-root", str(kit)), "IsADirectoryError")

    def test_copilot_missing_github_manifest_is_exit_2(self):
        w = World(self)
        kit = w.root / "kit"
        (kit / ".claude-plugin").mkdir(parents=True)
        (kit / ".claude-plugin" / "plugin.json").write_text('{"version": "0.1.9"}', encoding="utf-8")
        w.good()
        self.assert_exit_2(w.check("--kit-root", str(kit), harness="copilot"), ".github")

    def test_codex_manifests_disagree_is_exit_2(self):
        w = World(self)
        kit = w.root / "kit"
        w.write_kit(kit, "0.1.8", "0.1.9")
        w.good()
        self.assert_exit_2(w.check("--kit-root", str(kit), harness="codex"), "manifests disagree")

    def test_missing_charter_is_exit_2(self):
        w = World(self)
        w.put("log.md", "- Kit: 0.1.9\n")
        self.assert_exit_2(w.check(), "charter.md", "required file is missing")

    def test_missing_focus_folder_is_exit_2(self):
        w = World(self)
        code, out, err = run_tool("--harness", "claude-code", "--focus", str(w.root / "nofocus"))
        self.assertEqual(code, 2)
        self.assertIn("nofocus", err)

    def test_unreadable_optional_file_is_exit_2(self):
        w = World(self)
        w.good()
        (w.focus / "next.md").mkdir()
        self.assert_exit_2(w.check(), "next.md", "IsADirectoryError")

    def test_dangling_marker_link_is_exit_2(self):
        w = World(self)
        w.good()
        try:
            os.symlink(str(w.root / "nowhere"), str(w.focus / "HANDED-BACK"))
        except (OSError, NotImplementedError):
            self.skipTest("symbolic links are not available")
        self.assert_exit_2(w.check(), "HANDED-BACK")

    def test_notes_already_read_are_printed_at_exit_2(self):
        w = World(self)
        w.good(log="- Kit: 0.1.9\n- Kit kept: 0.1.8 (installed 0.1.9) until U1\n")
        (w.focus / "briefs" / "old").mkdir(parents=True)
        code, out, err = w.check()
        self.assertEqual(code, 2)
        self.assertIn("IsADirectoryError", err)
        self.assertIn("note: log.md:2: - Kit kept: 0.1.8 (installed 0.1.9) until U1", out)

    def child(self, w, encoding):
        return subprocess.run([sys.executable, str(SOURCE), "--harness", "claude-code", "--focus", str(w.focus)],
                              env=child_env(encoding), stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def test_a_character_the_output_cannot_write_never_raises(self):
        w = World(self)
        w.good(log="- Kit: 0.1.9\n- Kit kept: café until U1\n")
        utf8 = self.child(w, "utf-8")
        plain = self.child(w, "ascii:strict")
        self.assertEqual(plain.returncode, utf8.returncode)
        self.assertIn(b"note: log.md:2: - Kit kept: caf\\xe9 until U1", plain.stdout)
        self.assertNotIn(b"Traceback", plain.stderr)
        (w.focus / "briefs" / "old").mkdir(parents=True)
        plain = self.child(w, "ascii:strict")
        self.assertEqual(plain.returncode, 2)
        self.assertIn(b"IsADirectoryError", plain.stderr)
        self.assertNotIn(b"Traceback", plain.stderr)
        self.assertIn(b"note: log.md:2: - Kit kept: caf\\xe9 until U1", plain.stdout)

    def test_an_encoding_that_refuses_some_ascii_never_raises(self):
        own = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
        w = World(self, installed=own)          # the child reads the real kit manifest: a clean run is exit 0
        w.good(charter="Kit: %s\n" % own, log="- Kit: %s\n- Kit kept: %s until U1\n" % (own, own))
        utf8 = self.child(w, "utf-8")
        odd = self.child(w, "idna:strict")      # this codec holds back the last dotted label of a write
        self.assertEqual(utf8.returncode, 0)
        self.assertEqual(odd.returncode, 0)
        self.assertNotIn(b"Traceback", odd.stderr)

    def run_child(self, encoding, *argv, shell=False):
        command = [sys.executable, str(SOURCE)] + list(argv)
        if shell:       # stdout closed before the tool starts
            command = ["sh", "-c", 'exec "$0" "$@" >&-'] + command
        done = subprocess.run(command, env=child_env(encoding), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertNotIn(b"Traceback", done.stdout + done.stderr)
        return done

    def own_version_world(self):
        own = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
        w = World(self, installed=own)
        w.good(charter="Kit: %s\n" % own, log="- Kit: %s\n" % own)
        return w, own

    def test_a_refused_line_is_exit_2_not_a_traceback(self):
        w, own = self.own_version_world()
        focus = ("--harness", "claude-code", "--focus", str(w.focus))
        w.put("log.md", "- Kit: %s\n- Kit kept: %s until %s.\n" % (own, own, "u" * 64))
        self.assertEqual(self.run_child("idna:strict", *focus).returncode, 2)       # a label of 64 letters
        w.good(charter="Kit: %s\n" % own, log="- Kit: %s\n" % own)
        self.assertEqual(self.run_child("idna:strict", *focus).returncode, 0)
        done = self.run_child("idna:strict", "--harness", "claude-code", "--focus", str(w.root / "no..such"))
        self.assertEqual(done.returncode, 2)                                         # a read error
        brief = w.root / ("b" * 70 + ".md")
        brief.write_text("Kit: 0.0.1\n", encoding="utf-8")
        done = self.run_child("idna:strict", "--harness", "claude-code", "--brief", str(brief))
        self.assertEqual(done.returncode, 2)                                         # an older-kit warning
        done = self.run_child("idna:strict", "--harness", "a..b", "--focus", str(w.focus))
        self.assertEqual(done.returncode, 2)                                         # a usage error

    @unittest.skipUnless(os.name == "posix", "closing stdout needs a POSIX shell")
    def test_closed_stdout_is_exit_2_not_a_traceback(self):
        w, own = self.own_version_world()
        done = self.run_child("utf-8", "--harness", "claude-code", "--focus", str(w.focus), shell=True)
        self.assertEqual(done.returncode, 2)
        self.assertEqual(self.run_child("utf-8", "--harness", "claude-code", "--focus", str(w.focus)).returncode, 0)

    @unittest.skipUnless(os.name == "posix", "a pipe with a closed read end needs POSIX")
    def test_stdout_pipe_with_no_reader_is_exit_2_not_120(self):
        w, own = self.own_version_world()
        w.put("log.md", "- Kit: %s\n- Kit kept: %s until U1\n" % (own, own))
        reader, writer = os.pipe()
        os.close(reader)
        try:
            done = subprocess.run([sys.executable, str(SOURCE), "--harness", "claude-code", "--focus", str(w.focus)],
                                  env=child_env(), stdout=writer, stderr=subprocess.PIPE)
        finally:
            os.close(writer)
        self.assertEqual(done.returncode, 2)
        self.assertNotIn(b"Traceback", done.stderr)

    def test_help_still_prints_and_exits_0(self):
        done = subprocess.run([sys.executable, str(SOURCE), "--help"], env=child_env(),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual((done.returncode, done.stderr), (0, b""))
        self.assertIn(b"usage:", done.stdout)

    def test_folder_inside_briefs_is_exit_2(self):
        w = World(self)
        w.good()
        (w.focus / "briefs" / "old").mkdir(parents=True)
        self.assert_exit_2(w.check(), "briefs", "IsADirectoryError")

    def test_unset_home_is_exit_2(self):
        w = World(self)
        w.good()
        os.environ.pop("HOME")
        self.assert_exit_2(w.check(), "HOME: CheckError: not set")      # USERPROFILE is still set
        os.environ.pop("USERPROFILE")
        self.assert_exit_2(w.check(), "HOME: CheckError: not set")

    def test_codex_without_kit_root_never_reads_the_registry(self):
        w = World(self, registry=False)
        w.registry.mkdir()
        w.good()
        for harness in ("codex", "copilot"):
            err = self.assert_exit_2(w.check(harness=harness), "no installed plugin found")
            self.assertNotIn("installed_plugins.json", err)

    def test_exit_2_wins_over_exit_1(self):
        w = World(self)
        w.good(charter="Kit: 0.1.5\n")
        (w.focus / "next.md").mkdir()
        self.assert_exit_2(w.check(), "next.md")

    def test_usage_errors_are_exit_2(self):
        w = World(self)
        for argv in ([], ["--harness", "claude-code"], ["--harness", "other", "--focus", str(w.focus)]):
            code, out, err = run_tool(*argv)
            self.assertEqual(code, 2, argv)
            self.assertIn("usage error", err)


class SafetyTests(unittest.TestCase):
    def test_tool_writes_nothing(self):
        w = World(self)
        w.good(log="- Kit: 0.1.9\n- Kit kept: 0.1.8 (installed 0.1.9) until U1\n")
        w.put("briefs/U1.md", "Kit: 0.1.9\n")
        before = {str(p): (p.stat().st_mtime_ns, p.read_bytes()) for p in sorted(w.root.rglob("*")) if p.is_file()}
        w.check()
        after = {str(p): (p.stat().st_mtime_ns, p.read_bytes()) for p in sorted(w.root.rglob("*")) if p.is_file()}
        self.assertEqual(before, after)

    def test_source_has_no_error_hiding_call(self):
        text = SOURCE.read_text(encoding="utf-8")
        for word in ("exists", "is_dir", "is_file", "isdir", "expanduser", "FileNotFoundError"):
            self.assertNotIn(word, text, word)
        self.assertIsNone(re.search(r"except\s*:", text))
        self.assertIsNone(re.search(r"except[^\n]*:\s*\n\s*(pass|continue)\b", text))
        self.assertIsNone(re.search(r"suppress|errors=['\"]ignore|errors=['\"]replace", text))


if __name__ == "__main__":
    unittest.main()
