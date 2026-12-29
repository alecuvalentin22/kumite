import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import ast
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
import report  # noqa: E402

FORMS = ROOT / ".github" / "ISSUE_TEMPLATE"
FAKE_HOME = "/srv/alice"


def unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        return value[1:-1]
    return value


def read_form(path):
    """Tiny check for the subset the forms use: top-level keys, and per body item its type, id and label."""
    text = Path(path).read_text(encoding="utf-8")
    keys = re.findall(r"^([a-z_]+):", text, re.M)
    body = text.split("\nbody:\n", 1)[1] if "\nbody:\n" in text else ""
    items = []
    for chunk in re.split(r"^  -(?:[ \t]|$)", body, flags=re.M)[1:]:
        lines = ("    " + chunk).splitlines()
        item = {"type": None, "id": None, "label": None, "required": False}
        for line in lines:
            m = re.match(r"^    type: (.+)$", line)
            if m:
                item["type"] = unquote(m.group(1))
            m = re.match(r"^    id: (.+)$", line)
            if m:
                item["id"] = unquote(m.group(1))
            m = re.match(r"^      label: (.+)$", line)
            if m:
                item["label"] = unquote(m.group(1))
            m = re.match(r"^          required: (true|false)$", line)
            if m:
                item["required"] = m.group(1) == "true"
        items.append(item)
    return keys, items


def forms():
    return sorted(p for p in FORMS.glob("*.yml") if p.name != "config.yml")


def no_harness(cmd, timeout):
    raise FileNotFoundError(cmd[0])


class DraftBody(unittest.TestCase):
    def test_body_has_every_bug_report_field_heading(self):
        _, items = read_form(FORMS / "bug_report.yml")
        labels = [i["label"] for i in items]
        self.assertGreaterEqual(len(labels), 10)
        body = report.build_body(report.gather(no_harness))
        for label in labels:
            self.assertIn("### %s\n" % label, body)

    def test_missing_harness_command_gives_not_found(self):
        info = report.gather(no_harness)
        self.assertEqual(set(info["harnesses"].values()), {"not found"})
        body = report.build_body(info)
        for name in ("claude", "codex", "copilot"):
            self.assertIn("- %s: not found" % name, body)

    def test_empty_path_finds_no_harness_without_a_runner(self):
        with tempfile.TemporaryDirectory() as empty:
            with mock.patch.dict(os.environ, {"PATH": empty}):
                self.assertEqual(report.harness_version("claude"), "not found")

    def test_timeout_and_empty_output_give_not_found(self):
        def slow(cmd, timeout):
            raise subprocess.TimeoutExpired(cmd, timeout)
        self.assertEqual(report.harness_version("codex", slow), "not found")
        self.assertEqual(report.harness_version("codex", lambda c, t: "\n"), "not found")

    def test_failed_probe_gives_not_found(self):
        fail = [sys.executable, "-c", "import sys; sys.stderr.write('startup failed'); sys.exit(1)"]
        self.assertEqual(report.harness_version("x", lambda c, t: report.run_command(fail, t)), "not found")

    def test_found_harness_keeps_first_line_of_output(self):
        self.assertEqual(report.harness_version("claude", lambda c, t: "2.3.4 (Tool)\nmore\n"), "2.3.4 (Tool)")

    def test_long_harness_line_is_masked_whole(self):
        secret = "sk-" + "A1b2C3d4E5f6G7h8I9"
        info = {"kumite": "1", "python": "3", "os": "x", "harnesses": {
            "claude": report.harness_version("claude", lambda c, t: "x" * 110 + " " + secret + "\n")}}
        self.assertNotIn("sk-A1b", report.mask(report.build_body(info), FAKE_HOME))

    def test_kumite_version_comes_from_plugin_json(self):
        want = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
        self.assertEqual(report.gather(no_harness)["kumite"], want)
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "plugin.json"
            fake.write_text('{"version": "9.8.7"}', encoding="utf-8")
            self.assertEqual(report.gather(no_harness, fake)["kumite"], "9.8.7")
            self.assertEqual(report.kumite_version(Path(d) / "absent.json"), "not found")
            for bad in ("[]", '{"version": null}', '{"version": ""}'):
                fake.write_text(bad, encoding="utf-8")
                self.assertEqual(report.kumite_version(fake), "not found", bad)

    def test_skill_name_is_filled(self):
        self.assertIn("### Skill or command used\n\nspar\n", report.build_body(report.gather(no_harness), "spar"))

    def test_main_prints_masked_draft_and_writes_out_file(self):
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(report.main(["--skill", "token=hunter2 %s/x" % FAKE_HOME], no_harness, FAKE_HOME), 0)
        self.assertIn("### Skill or command used\n\ntoken=*** ~/x\n", stdout.getvalue())
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "draft.md"
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(report.main(["--skill", "token=hunter2", "--out", str(out)], no_harness, d), 0)
            self.assertEqual(err.getvalue(), "wrote ~/draft.md\n")
            text = out.read_text(encoding="utf-8")
            self.assertIn("### Kumite version", text)
            self.assertIn("token=***", text)
            self.assertNotIn("hunter2", text)


class Masking(unittest.TestCase):
    def check(self, text, secret):
        out = report.mask(text, FAKE_HOME)
        self.assertNotIn(secret, out)
        self.assertIn("***", out)
        return out

    def test_known_token_shapes(self):
        cases = {
            "sk-": "sk-" + "aB3dE5gH7jK9mN1p",
            "ghp_": "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2",
            "github_pat_": "github_pat_" + "11AAAAAA0abcdefghij_klmnop",
            "AKIA": "AKIA" + "ABCDEFGHIJKLMNOP",
            "xoxb-": "xoxb-" + "1234567890-abcdefghij",
            "xoxp-": "xoxp-" + "1234567890-abcdefghij",
        }
        for name, secret in cases.items():
            with self.subTest(name):
                out = self.check("value %s end" % secret, secret)
                self.assertEqual(out, "value *** end")

    def test_key_value_pairs_keep_the_key(self):
        for key in ("token", "secret", "password", "api_key", "GITHUB_TOKEN", "db_password"):
            for sep in ("=", " = ", ": "):
                with self.subTest(key=key, sep=sep):
                    out = self.check("%s%shunter2" % (key, sep), "hunter2")
                    self.assertEqual(out, "%s%s***" % (key, sep))
                    for quote in ('"', "'"):
                        out = self.check("%s%s%stwo words, here%s" % (key, sep, quote, quote), "words")
                        self.assertEqual(out, "%s%s%s***%s" % (key, sep, quote, quote))

    def test_long_hex_and_base64_runs(self):
        hexrun = "0123456789abcdef" * 3
        self.check("digest " + hexrun + " end", hexrun)
        b64 = "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVo0NTY3ODk="
        self.check("blob " + b64, b64)
        self.check("AUTH=" + b64, b64)
        no_digit = "OJIUUImeoDsUmwiENdCsVBUutRtXeVDWYBA="
        self.check("blob " + no_digit, no_digit[:-1])
        self.check("AUTH=" + no_digit, no_digit[:-1])

    def test_quoted_value_is_masked_to_the_end_of_the_line(self):
        self.assertEqual(self.check('password="ab\\"cd ef" more\nnext', "cd ef"), 'password="***"\nnext')
        self.assertEqual(self.check("password='abc def\nnext", "abc def"), "password='***'\nnext")

    def test_token_inside_a_key_name_is_masked(self):
        for token in ("ghp_" + "A1b2C3secretD4e5F6g7H8i9J0", "QUJDtokenREVGR0hJSktMTU5PUFFSU1RVVldYWVo"):
            with self.subTest(token=token[:4]):
                self.check(token + ": x", token[6:])

    def test_long_key_name_stays(self):
        key = "api_key_production_2024_service_account_x"
        self.assertEqual(report.mask(key + "=foo", FAKE_HOME), key + "=***")

    def test_empty_value_does_not_take_the_next_line(self):
        body = report.mask(report.build_body(report.gather(no_harness), "password="), FAKE_HOME)
        self.assertIn("### What happened\n", body)

    def test_short_values_and_plain_words_stay(self):
        text = "kumite 0.1.6, task-management works, deadbeef, see tools/report.py"
        self.assertEqual(report.mask(text, FAKE_HOME), text)

    def test_home_path_becomes_tilde(self):
        out = report.mask("open %s/work/x.py and %s" % (FAKE_HOME, FAKE_HOME), FAKE_HOME)
        self.assertEqual(out, "open ~/work/x.py and ~")
        self.assertEqual(report.mask("/srv/aliceblue/x", FAKE_HOME), "/srv/aliceblue/x")

    def test_default_home_comes_from_the_environment_not_the_test(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.dict(os.environ, {"HOME": d, "USERPROFILE": d}):
                self.assertEqual(report.mask("in %s/a" % d), "in ~/a")


class NoNetwork(unittest.TestCase):
    def test_source_imports_no_network_module(self):
        tree = ast.parse((ROOT / "tools" / "report.py").read_text(encoding="utf-8"))
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
        self.assertFalse(names & {"socket", "urllib", "http", "requests", "ssl", "ftplib", "smtplib"}, names)


class IssueForms(unittest.TestCase):
    def test_forms_exist(self):
        self.assertEqual([p.name for p in forms()], ["bug_report.yml", "feature_request.yml", "skill_feedback.yml"])

    def test_read_form_sees_an_item_without_type(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "f.yml"
            path.write_text("name: x\nbody:\n  - type: input\n    id: a\n    attributes:\n      label: A\n"
                            "  - id: b\n    attributes:\n      label: B\n"
                            "  -\n    id: c\n    attributes:\n      label: C\n", encoding="utf-8")
            _, items = read_form(path)
        self.assertEqual([(i["type"], i["id"]) for i in items], [("input", "a"), (None, "b"), (None, "c")])

    def test_each_form_has_required_keys_and_unique_ids(self):
        for path in forms():
            with self.subTest(path.name):
                keys, items = read_form(path)
                for key in ("name", "description", "labels", "body"):
                    self.assertIn(key, keys)
                self.assertTrue(items)
                ids = [i["id"] for i in items]
                self.assertNotIn(None, ids)
                self.assertEqual(len(ids), len(set(ids)))
                for item in items:
                    self.assertIn(item["type"], {"input", "textarea", "dropdown", "checkboxes", "markdown"})
                    if item["type"] != "markdown":
                        self.assertTrue(item["label"], item["id"])

    def test_bug_report_requires_the_secret_checkbox(self):
        text = (FORMS / "bug_report.yml").read_text(encoding="utf-8")
        self.assertIn("label: I removed secrets, tokens and private paths\n          required: true", text)
        self.assertIn("render: text", text)
        self.assertIn("tools/report.py", text)

    def test_skill_dropdown_lists_the_kit_skills_and_other(self):
        text = (FORMS / "skill_feedback.yml").read_text(encoding="utf-8")
        listed = re.findall(r"^        - (\S+)$", text, re.M)
        base = ["arbiter", "budget", "conduct", "correct", "handover", "integrate", "kumite", "move", "oversee", "quick-lane", "spar", "split", "walkthrough"]
        self.assertEqual(listed, base + ["other"])
        for name in base:
            self.assertTrue((ROOT / "kit" / "skills" / (name + ".md")).is_file(), name)

    def test_config_turns_blank_issues_off_and_links_private_reporting(self):
        text = (FORMS / "config.yml").read_text(encoding="utf-8")
        self.assertIn("blank_issues_enabled: false", text)
        self.assertIn("https://github.com/alecuvalentin22/kumite/security/advisories/new", text)

    def test_forms_hard_code_no_version(self):
        version = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
        for path in list(forms()) + [ROOT / "tools" / "report.py"]:
            self.assertNotIn(version, path.read_text(encoding="utf-8"), path.name)

    def test_pull_request_template_and_contributing_pointer(self):
        pr = (ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
        for phrase in ("THIRD_PARTY_NOTICES.md", "/correct", "90 lines", "Check I ran"):
            self.assertIn(phrase, pr)
        contributing = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
        self.assertIn("## Report a bug", contributing)
        self.assertIn("tools/report.py", contributing)


if __name__ == "__main__":
    unittest.main()
