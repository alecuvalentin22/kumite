import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from kumite_walkthrough import mask  # noqa: E402

KEY_BEGIN = "-----BEGIN " + "PRIVATE KEY-----"
MIXED = "Ab1" * 14  # 42 characters with upper, lower and digit


def one(line):
    return mask.hunk([line])[0][0]


class MaskTests(unittest.TestCase):
    def test_key_block_assignment_and_long_token(self):
        out, count = mask.hunk(["+" + KEY_BEGIN, "+MIIEvQIBADANBgkq", " keep", "+-----END " + "PRIVATE KEY-----", "+after"])
        self.assertEqual(out, ["+***", "+***", " ***", "+***", "+after"])
        self.assertEqual(mask.hunk(["+" + KEY_BEGIN, "+body"])[0], ["+***", "+***"])
        self.assertEqual(one('+api_key = "abc"'), "+api_key = ***")
        self.assertEqual(one("+password: hunter2"), "+password: ***")
        self.assertEqual(one("+t = " + MIXED), "+t = ***")
        self.assertEqual(one("-t = " + MIXED), "-t = ***")
        for same in ("+token =", "+token =  ", "+sha = " + "0123456789abcdef" * 2 + "01234567", "+x = " + "a_long_identifier_name" * 3):
            self.assertEqual(one(same), same)
        self.assertEqual(mask.hunk(["+a", "", "\\ No newline at end of file"])[0], ["+a", "", "\\ No newline at end of file"])

    def test_option_url_and_bearer_forms(self):
        self.assertEqual(mask.command("tool --password short-value"), ("tool --password ***", 1))
        self.assertEqual(mask.hunk(["+tool --password \\", "+  short-value"])[0], ["+tool --password \\", "+  ***"])
        self.assertEqual(mask.hunk(["+tool --password \\", "+  \\", "+  short-value"])[0],
                         ["+tool --password \\", "+  \\", "+  ***"])
        self.assertEqual(mask.hunk([" tool --password \\", "+  short-value"])[0], [" tool --password \\", "+  ***"])
        self.assertEqual(mask.hunk(["-tool --password \\", " short-value", "+x"])[0], ["-tool --password \\", " ***", "+x"])
        self.assertEqual(mask.hunk(["+password = \\", "+  value"])[0], ["+password = ***\\", "+***"])
        self.assertEqual(mask.command('tool --api-token "two words" next')[0], "tool --api-token *** next")
        for same in ("tool --password --verbose", "tool --password $PW", "tool --password ${PW}"):
            self.assertEqual(mask.command(same), (same, 0))
        self.assertEqual(one("+u = https://user:pw@host/x"), "+u = https://user:***@host/x")
        self.assertEqual(one("+u = https://user:$PW@host/x"), "+u = https://user:$PW@host/x")
        for run in ("Authorization: Bearer " + "x" * 12, "curl -H 'Authorization: Bearer " + "x" * 12 + "'"):
            self.assertNotIn("xxxx", mask.command(run)[0])
        self.assertNotIn("xxxx", one("+Authorization: Bearer " + "x" * 12))
        self.assertEqual(mask.text("send Bearer " + "x" * 12 + " now")[0], "send Bearer *** now")

    def test_command_keeps_operation_and_target(self):
        self.assertEqual(mask.command("TOKEN=$TOKEN deploy --context production"), ("TOKEN=$TOKEN deploy --context production", 0))
        self.assertEqual(mask.command("TOKEN=abc123 deploy --context production"),
                         ("TOKEN=*** deploy --context production", 1))
        self.assertEqual(one("+TOKEN=abc123 deploy --context production"), "+TOKEN= ***")

    def test_option_value_is_tested_apart_from_its_name(self):
        self.assertEqual(mask.command("deploy --context=ProductionClusterEast01"), ("deploy --context=ProductionClusterEast01", 0))
        self.assertEqual(mask.command("deploy --context=" + MIXED)[0], "deploy --context=***")
        self.assertEqual(one("+--context=" + MIXED), "+***")
        self.assertEqual(one("+CONTEXT=" + MIXED), "+***")

    def test_secret_file_names(self):
        for path in (".env", "conf/.env.local", "keys/server.pem", "id_ed25519", "secrets.yaml", "a/B.KEY", "x/credentials"):
            self.assertTrue(mask.is_secret_file(path), path)
        for path in ("environment.py", "keyboard.py", "README.md", "dir.pem/readme"):
            self.assertFalse(mask.is_secret_file(path), path)

    def test_header_lines_and_tour_text_rules(self):
        lines = ["diff --git a/x b/x", "--- a/x", "+++ b/x", "@@ -1 +1 @@ password = zzz", "-password: old", "+password: new"]
        out, count = mask.block(lines)
        self.assertEqual(out, lines[:4] + ["-password: ***", "+password: ***"])
        self.assertEqual(count, 2)
        self.assertEqual(mask.text("the password: is checked first"), ("the password: is checked first", 0))
        self.assertEqual(mask.text("x " + MIXED + "\nsafe"), ("x ***\nsafe", 1))

    def test_count_of_masked_lines(self):
        lines = ["+a = 1", "+token: abc", " ctx", "-secret = x", "+b = 2"]
        out, count = mask.hunk(lines)
        self.assertEqual(count, sum(a != b for a, b in zip(lines, out)))
        self.assertEqual(count, 2)

    def test_escaped_quote_and_key_block_per_side_and_backslash_name(self):
        self.assertEqual(mask.command('deploy --password "ab\\"cd efg" --x'), ("deploy --password *** --x", 1))
        self.assertEqual(one('+tool --password "ab\\"cd efg" --x'), "+tool --password *** --x")
        end = "-----END " + "PRIVATE KEY-----"
        lines = [" " + KEY_BEGIN, "-oldbody", "-" + end + " ", "+newbody", "+" + end]
        self.assertEqual(mask.hunk(lines)[0], [" ***", "-***", "-***", "+***", "+***"])
        self.assertEqual(mask.hunk(["-" + KEY_BEGIN, "+plain"])[0], ["-***", "+plain"])
        self.assertTrue(mask.is_secret_file(".env.local\\backup"))

    def test_line_hidden_on_one_side_still_joins_on_the_other(self):
        end = "-----END " + "PRIVATE KEY-----"
        lines = ["-" + KEY_BEGIN, " tool --password \\", "-" + end, "+  short-value"]
        self.assertEqual(mask.hunk(lines), (["-***", " ***", "-***", "+  ***"], 4))
        lines = ["+" + KEY_BEGIN, " tool --password \\", "+" + end, "-  short-value"]
        self.assertEqual(mask.hunk(lines), (["+***", " ***", "+***", "-  ***"], 4))

    def test_url_secret_with_slash_or_at_sign(self):
        for url, want in (("postgres://u:pa/ss@h/db", "postgres://u:***@h/db"),
                          ("postgres://u:p@ss@h/db", "postgres://u:***@h/db"),
                          ("git+https://u:pw@h/org/repo.git@v1", "git+https://u:***@h/org/repo.git@v1"),
                          ("1https://u:pw@h", "1https://u:***@h")):
            self.assertEqual(mask.command("get " + url), ("get " + want, 1))
            self.assertEqual(one("+get " + url), "+get " + want)
        for same in ("https://h:8080/pkg@1.2", "https://h:8080/a https://u:$PW@h/b@c", "http://a:b/c,http://h/d@e"):
            self.assertEqual(mask.command(same), (same, 0))

    def everywhere(self, url, want):
        """The same answer in a command, in tour text and on a diff line."""
        self.assertEqual(mask.command("get " + url), ("get " + want, int(url != want)))
        self.assertEqual(mask.text("see " + url), ("see " + want, int(url != want)))
        self.assertEqual(mask.hunk(["+get " + url]), (["+get " + want], int(url != want)))

    def test_url_without_a_literal_password_stays(self):
        for same in ("https://u:$PW" + "@deploy.example?notify=a@b", "https://u:${PW}@h#a@b", "https://[::1]:8080/pkg@1.2",
                     "https://[::1]/pkg:x@1.2", "https://host.example:8080/pkg@1.2", "https://h:8080?to=a@b",
                     "https://h/a:b@c", "https://h?q=a:b@c", "https://u@h:8080/pkg@1.2", "https://u:@h/x", "a://", "://u:pw@h"):
            with self.subTest(same):
                self.everywhere(same, same)

    def test_url_password_ends_at_the_right_at_sign(self):
        for url, want in (("https://u:pw" + "@deploy.example?notify=a@b", "https://u:***" + "@deploy.example?notify=a@b"),
                          ("https://u:pw@h#a@b", "https://u:***@h#a@b"),
                          ("https://u:p@s:s@h:8080/pkg@1.2", "https://u:***@h:8080/pkg@1.2"),
                          ("https://u:pw@[::1]:8080/pkg@1.2", "https://u:***@[::1]:8080/pkg@1.2"),
                          ("https://u:pw@[::1]", "https://u:***@[::1]"),
                          ("https://:pw@h", "https://:***@h"),
                          ("https://u:8080@h/x", "https://u:***@h/x"),
                          ("https://u:p/a@s@h?to=a@b", "https://u:***@h?to=a@b"),
                          ("https://u:12ab/c@h", "https://u:***@h"),
                          ("https://u:1234567/c@h", "https://u:***@h"),
                          ("https://u:$PW/c@h", "https://u:***@h"),
                          ("a://u:pw@h,b://v:qw@i", "a://u:***@h,b://v:***@i"),
                          ("https://u:pw@h/x https://h:80/a@b", "https://u:***@h/x https://h:80/a@b")):
            with self.subTest(url):
                self.everywhere(url, want)

    def test_url_scan_takes_linear_time(self):
        for unit in ("://", "a://", "a://u:", "a://u:p@", "a://u:p/", "a://[", "a://u:$P@h?", "@", ":", "a://u:1/@"):
            for head in ("", "a://u:", "a://u:p/"):
                line = head + unit * (200000 // len(unit))
                for shown in (mask.command, mask.text, one):
                    start = time.process_time()
                    shown(line)
                    self.assertLess(time.process_time() - start, 2, (head, unit))

    def test_long_runs_are_masked_in_linear_time(self):
        for unit in ("0a", "a://b:", "a://b:c/"):
            line = "+" + unit * (200000 // len(unit))
            start = time.process_time()
            self.assertEqual(one(line), line)
            self.assertLess(time.process_time() - start, 2, unit)


if __name__ == "__main__":
    unittest.main()
