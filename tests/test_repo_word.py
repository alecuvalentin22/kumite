import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import contextlib
import io
import itertools
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import repo_word  # noqa: E402

SOURCE = ROOT / "tools" / "repo_word.py"
REPO = "code.example/demo/app"
URL = "https://" + REPO + ".git"
AT = "git" + "@"
ACTS = ("read", "push-branch", "open-draft-pr", "open-pr", "update-own-pr-body")
NEVER = ("merge", "push-default", "force-push", "reply", "resolve-thread", "settings", "secrets", "start-workflow", "deploy")
FIELDS = {"Remote": REPO, "Word": 'Sam, 2026-01-15, "push it"', "Allowed": ", ".join(ACTS), "Branch prefix": "agent/"}
NOT_READ = "default branch: not read here, the caller must ask the remote"


def table_rows(text):
    """The rows of the parts table, cut in cells: the lines from the one below its separator to the first that is no
    row. Without the separator right below the heading there is no table, and so no row."""
    lines = text.partition("\n| Part | What it is | Read first | Works alone |\n")[2].splitlines()
    if not lines or not re.fullmatch(r"\|(?: *:?-+:? *\|){4}", lines[0]):
        return []
    return [line.split("|") for line in itertools.takewhile(lambda line: line.startswith("|"), lines[1:])]


def list_items(section):
    """The items of the list in a section, each with its own line ends."""
    return [item.rstrip("\n") for item in re.split(r"^(?=- )", section, flags=re.MULTILINE)[1:]]


class Base(unittest.TestCase):
    """A main checkout with a remote, a commit and a good standing word; each test breaks one thing."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="repo-word-")).resolve()
        self.addCleanup(shutil.rmtree, str(self.tmp), True)
        env = {name: value for name, value in os.environ.items() if not name.startswith(("GIT_", "GH_"))}
        env.update(HOME=str(self.tmp), GIT_CONFIG_GLOBAL=str(self.tmp / "gitconfig"), GIT_CONFIG_NOSYSTEM="1")
        (self.tmp / "gitconfig").write_text("[user]\nname = t\nemail = t\n[protocol \"file\"]\nallow = always\n"
                                            "[init]\ndefaultBranch = main\n", encoding="utf-8")
        patcher = mock.patch.dict(os.environ, env, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.main = self.tmp / "main"
        self.sha = self.make(self.main)
        self.git("remote", "add", "origin", URL)
        self.file = self.main / ".kumite" / "remote.md"
        self.save()

    def git(self, *args, at=None):
        return subprocess.run(["git", "-C", str(at or self.main)] + list(args), check=True, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE).stdout.decode("utf-8").strip()

    def make(self, folder):
        self.git("init", "-q", str(folder), at=self.tmp)
        return self.commit(folder)

    def commit(self, folder):
        self.git("commit", "-q", "--allow-empty", "-m", "c", at=folder)
        return self.git("rev-parse", "HEAD", at=folder)

    def save(self, extra="", **fields):
        self.file.parent.mkdir(exist_ok=True)
        values = dict(FIELDS, **{name.replace("_", " "): value for name, value in fields.items()})
        self.file.write_text("# Word\n\n" + "".join("%s: %s\n" % (name, value) for name, value in values.items()
                                                    if value is not None) + extra, encoding="utf-8")

    def log(self, *lines):
        path = self.tmp / "log.md"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return ("--task-log", str(path), "--word-line", "1")

    def ask(self, act="push-branch", *extra, word=("--standing",), at=None, child=None, **options):
        given = {"push-branch": {"branch": "agent/x", "sha": self.sha}, "read": {"scope": "repo"},
                 "update-own-pr-body": {"branch": "agent/x", "pr": "7"}}.get(act, {"branch": "agent/x"})
        given = {name: value for name, value in dict(given, **options).items() if value is not None}
        return self.run_tool("ask", "--act", act, "--checkout", str(at or self.main), *word,
                             *("--%s=%s" % pair for pair in given.items()), *extra, child=child)

    def run_tool(self, *argv, child=None):
        """With `child`, variables that send git elsewhere, the tool runs in a process that alone has them."""
        if child:
            done = subprocess.run([sys.executable, "-B", str(SOURCE)] + list(argv), env=dict(os.environ, **child), timeout=60,
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            return done.returncode, done.stdout.decode("utf-8"), done.stderr.decode("utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = repo_word.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def allowed(self, answer):
        self.assertEqual((answer[0], answer[2]), (0, ""), answer)
        return answer[1]

    def refused(self, answer, *reasons, code=1):
        """Exactly these reasons, one line each, and no command."""
        self.assertEqual(answer[0], code, answer)
        self.assertNotIn("allowed", answer[1])
        lines = answer[2].splitlines()
        self.assertEqual(len(lines), len(reasons), answer)
        for line, reason in zip(lines, reasons):
            self.assertIn(reason, line)
            self.assertTrue(line.startswith("not allowed: " if code == 1 else ("error: ", "not allowed: ", "usage error: ")), line)

    def command(self, answer):
        last = self.allowed(answer).splitlines()[-1]
        self.assertTrue(last.startswith("allowed, run in the checkout: "), last)
        return last.split(": ", 1)[1]


class ActTests(Base):
    def test_push_prints_the_word_and_the_command(self):
        out = self.allowed(self.ask())
        self.assertIn('standing word: %s:4: Word: Sam, 2026-01-15, "push it"' % self.file, out)
        self.assertIn("ask the remote for its default branch, and whether it is a fork", out)
        self.assertIn(NOT_READ, out)
        self.assertEqual(self.command(self.ask()), "git -c push.followTags=false push --no-follow-tags "
                         "--no-recurse-submodules origin %s:refs/heads/agent/x" % self.sha)

    def test_pull_request_commands(self):
        create = "gh pr create --repo %s --head agent/x" % REPO
        self.assertEqual(self.command(self.ask("open-pr")), create)
        self.assertEqual(self.command(self.ask("open-draft-pr")), create + " --draft")
        self.assertEqual(self.command(self.ask("update-own-pr-body")), "gh pr edit 7 --repo " + REPO)

    def test_words_are_quoted_for_the_shell(self):
        self.assertTrue(self.command(self.ask(branch="agent/$(x)'&")).endswith(
            """ '%s:refs/heads/agent/$(x)'"'"'&'""" % self.sha))
        self.git("remote", "rename", "origin", "o;x")
        self.assertIn(" 'o;x' ", self.command(self.ask("push-branch", "--remote", "o;x")))

    def test_read_prints_the_repository_and_the_scope(self):
        for scope in ("pr", "repo"):
            self.assertIn("allowed: read %s, scope %s\n" % (REPO, scope), self.allowed(self.ask("read", scope=scope)))

    def test_scope_pr_needs_any_act_and_repo_needs_read(self):
        for act in ACTS:
            self.save(Allowed=act)
            self.allowed(self.ask("read", scope="pr"))
            task = self.log('- Word: 2026-01-15 %s %s: "go"' % (REPO, act))
            self.allowed(self.ask("read", scope="pr", word=task))
            if act != "read":
                self.refused(self.ask("read"), "does not name `read`")
                self.refused(self.ask("read", word=task), "does not name `read`")

    def test_each_act_is_named_by_itself(self):
        for named in ACTS:
            self.save(Allowed=named)
            for act in ACTS[1:]:
                if act == named:
                    self.allowed(self.ask(act))
                else:
                    self.refused(self.ask(act), "does not name `%s`" % act)

    def test_never_allowed_whatever_the_word_says(self):
        for act in NEVER:
            self.save(Allowed="read, " + act)
            for word in (("--standing",), self.log('- Word: 2026-01-15 %s %s: "go"' % (REPO, act))):
                self.assertEqual(self.ask(act, word=word), (1, "", "never allowed: %s\n" % act))

    def test_usage_errors(self):
        task = self.log("x")
        for answer in (self.ask("fly"), self.ask("push-branch", branch=None), self.ask("push-branch", sha=None),
                       self.ask("read", scope=None), self.ask("read", scope="all"), self.ask("open-pr", branch=None),
                       self.ask("open-draft-pr", branch=None), self.ask("update-own-pr-body", branch=None),
                       self.ask("update-own-pr-body", pr=None), self.ask("update-own-pr-body", pr="0"),
                       self.ask("update-own-pr-body", pr="7;x"), self.ask(word=()), self.ask(word=task[:2]),
                       self.ask(word=("--standing",) + task[2:]), self.ask(word=("--standing",) + task),
                       self.ask(word=task[:3] + ("0",)), self.run_tool(), self.run_tool("text", "--remote", "a/b"),
                       self.run_tool("ask", "--act", "read", "--scope", "pr", "--checkout", "", "--standing")):
            self.assertEqual((answer[0], answer[1]), (2, ""), answer)
            self.assertTrue(answer[2].startswith("usage error: "), answer)


class StandingTests(Base):
    def test_field_reasons(self):
        for fields, reason in (
                (dict(Remote=None), "no field `Remote:`"), (dict(Word=None), "no field `Word:`"),
                (dict(Allowed=None), "no field `Allowed:`"), (dict(Branch_prefix=None), "no field `Branch prefix:`"),
                (dict(Remote=""), "`Remote:` is empty"), (dict(Deploys=" "), "`Deploys:` is empty"),
                (dict(extra="Remote: %s\n" % REPO), "`Remote:` is there 2 times"),
                (dict(extra="Review bots: a\nReview bots: a\n"), "`Review bots:` is there 2 times"),
                (dict(Remote="demo/app"), "`Remote:` has another form"),
                (dict(Remote=REPO + "/x"), "`Remote:` has another form"), (dict(Remote=URL), "`Remote:` has another form"),
                (dict(Remote=REPO + ".git"), "`Remote:` has another form"),
                (dict(Remote="code.example/demo/.."), "`Remote:` has another form"),
                (dict(Word='Sam, 2026-02-30, "x"'), "`Word:` has another form"),
                (dict(Word='Sam, 2026-1-15, "x"'), "`Word:` has another form"),
                (dict(Word="Sam, 2026-01-15, x"), "`Word:` has another form"),
                (dict(Word='Sam, 2026-01-15, " "'), "`Word:` has another form"),
                (dict(Word='2026-01-15, "x"'), "`Word:` has another form"),
                (dict(Allowed="push-branch, merge"), "none of the five"),
                (dict(Allowed="push-branch,"), "none of the five"), (dict(Allowed="push-branch read"), "none of the five"),
                (dict(Word='<who>, 2026-01-15, "x"'), "`Word:` still holds a <...>"),
                (dict(Branch_prefix="<text>"), "`Branch prefix:` still holds a <...>"),
                (dict(Review_bots="<login>"), "`Review bots:` still holds a <...>"),
                (dict(Review_bots="a, "), "`Review bots:` has another form"),
                (dict(Review_bots="a, , b"), "`Review bots:` has another form"),
                (dict(Review_bots="a, b c"), "`Review bots:` has another form"),
                (dict(Review_bots="a,b c"), "`Review bots:` has another form"), (dict(Review_bots="a,,b"), "`Review bots:` has another form"),
                (dict(Allowed="push-branch,,read"), "none of the five"), (dict(Allowed=",push-branch"), "none of the five"),
                (dict(Deploys="site,none"), "`Deploys:` has another form"), (dict(Deploys="none , site"), "`Deploys:` has another form"),
                (dict(Deploys="site, "), "`Deploys:` has another form"), (dict(Deploys=", site"), "`Deploys:` has another form"),
                (dict(Review_bots="a b"), "`Review bots:` has another form"),
                (dict(Deploys="site, none"), "`Deploys:` has another form"),
                (dict(Deploys="none, site"), "`Deploys:` has another form"),
                (dict(Deploys="site,, b"), "`Deploys:` has another form"),
                (dict(Deploys=None, extra="Deploys:none\n"), "`Deploys:` has another form")):
            with self.subTest(fields=fields):
                self.save(**fields)
                self.refused(self.ask(), reason)

    def test_free_text_and_the_optional_fields(self):
        self.save("  Remote: other\n<free>\nReview bots: a-b[bot], c.d\nDeploys: site one, nonesuch\n")
        self.allowed(self.ask())
        self.save(Deploys="none")
        self.allowed(self.ask())

    def test_a_comma_separates_with_or_without_spaces(self):
        for comma in (",", ", ", " ,", "  ,  "):
            with self.subTest(comma=comma):
                self.save(Allowed=comma.join(("read", "push-branch")), Review_bots=comma.join(("a", "b[bot]", "c")),
                          Deploys=comma.join(("site one", "nonesuch", "b")))
                self.allowed(self.ask())
                self.refused(self.ask("open-pr"), "does not name `open-pr`, only: read, push-branch")
                task = self.log('- Word: 2026-01-15 %s read%spush-branch: "go"' % (REPO, comma))
                self.allowed(self.ask(word=task))
                self.refused(self.ask("open-pr", word=task), "does not name `open-pr`, only: read, push-branch")

    def test_line_ends_with_a_carriage_return(self):
        self.save("Review bots: a, b\nDeploys: site\n")
        self.file.write_bytes(self.file.read_bytes().replace(b"\n", b"\r\n"))
        self.assertIn('Word: Sam, 2026-01-15, "push it"\n', self.allowed(self.ask()))
        self.save(Deploys="")
        self.file.write_bytes(self.file.read_bytes().replace(b"\n", b"\r\n"))
        self.refused(self.ask(), "`Deploys:` is empty")

    def test_each_reason_has_a_line(self):
        self.save(Word="x", Allowed="read")
        self.refused(self.ask(branch="main"), "`Word:`", "does not name `push-branch`", "does not begin with `agent/`",
                     "name of a default branch")

    def test_not_there(self):
        self.file.unlink()
        self.refused(self.ask(), "no standing word")
        self.file.parent.rmdir()
        self.refused(self.ask(), "no standing word")
        self.file.parent.write_text("x", encoding="utf-8")
        self.refused(self.ask(), "no standing word")

    def test_a_link_at_each_place(self):
        real = self.file.rename(self.tmp / "remote.md")
        for target in (real, self.tmp / "nothing"):
            self.file.symlink_to(target)
            self.refused(self.ask(), "remote.md is a link")
            self.file.unlink()
        real.rename(self.file)
        folder = self.file.parent.rename(self.tmp / "folder")
        (self.main / ".kumite").symlink_to(folder)
        self.refused(self.ask(), ".kumite is a link")

    def test_a_link_above_the_checkout_is_no_reason(self):
        (self.tmp / "way").symlink_to(self.main)
        self.allowed(self.ask(at=self.tmp / "way"))

    def test_no_regular_file(self):
        self.file.unlink()
        self.file.mkdir()
        self.refused(self.ask(), "no regular file")
        self.file.rmdir()
        os.mkfifo(str(self.file))
        self.refused(self.ask(), "no regular file")

    def test_a_tracked_file(self):
        self.git("add", ".kumite/remote.md")
        self.refused(self.ask(), "git tracks")
        self.git("worktree", "add", "-q", "-b", "w", str(self.tmp / "tree"), "HEAD")
        self.refused(self.ask(at=self.tmp / "tree"), "git tracks")

    def test_a_tracked_file_in_other_letters_and_a_submodule(self):
        blob = self.git("hash-object", "-w", str(self.file))
        self.git("update-index", "--add", "--cacheinfo", "100644,%s,.Kumite/Remote.md" % blob)
        self.refused(self.ask(), "git tracks")
        self.git("read-tree", "--empty")
        self.git("update-index", "--add", "--cacheinfo", "160000,%s,.kumite" % self.sha)
        self.refused(self.ask(), "git tracks")

    def test_another_tracked_file_in_the_folder_is_no_reason(self):
        (self.file.parent / "notes.md").write_text("x", encoding="utf-8")
        self.git("add", ".kumite/notes.md")
        self.allowed(self.ask())

    def test_a_worktree_and_a_folder_use_the_file_of_the_main_checkout(self):
        tree = self.tmp / "tree"
        self.git("worktree", "add", "-q", "-b", "w", str(tree))
        (tree / ".kumite").mkdir()
        (tree / ".kumite" / "remote.md").write_text("Remote: other\n", encoding="utf-8")
        (tree / "sub").mkdir()
        for at in (tree, tree / "sub"):
            self.assertIn("standing word: %s:" % self.file, self.allowed(self.ask(at=at)))

    def test_the_worktree_of_a_submodule(self):
        self.git("submodule", "--quiet", "add", str(self.make_bare("part")), "part")
        part = self.main / "part"
        self.git("remote", "set-url", "origin", URL, at=part)
        shutil.copytree(str(self.file.parent), str(part / ".kumite"))
        self.git("worktree", "add", "-q", "-b", "w", str(self.tmp / "tree"), at=part)
        out = self.allowed(self.ask("read", at=self.tmp / "tree"))
        self.assertIn("standing word: %s:" % (part / ".kumite" / "remote.md"), out)

    def make_bare(self, name):
        self.make(self.tmp / name)
        self.git("clone", "-q", "--bare", str(self.tmp / name), str(self.tmp / (name + ".git")), at=self.tmp)
        return self.tmp / (name + ".git")

    def test_a_bare_repository_has_no_main_checkout(self):
        bare, tree = self.make_bare("b"), self.tmp / "tree"
        self.git("remote", "set-url", "origin", URL, at=bare)
        self.git("worktree", "add", "-q", "-b", "w", str(tree), at=bare)
        self.refused(self.ask("read", at=tree), "no main checkout")

    def test_a_main_checkout_that_moved_is_exit_2(self):
        tree = self.tmp / "tree"
        self.git("worktree", "add", "-q", "-b", "w", str(tree))
        self.main.rename(self.tmp / "moved")
        self.assertEqual(self.ask(at=tree)[0], 2)

    def test_a_main_checkout_that_git_places_in_another_repository_is_exit_2(self):
        other, tree = self.tmp / "other", self.tmp / "tree"
        self.make(other)
        shutil.copytree(str(self.file.parent), str(other / ".kumite"))
        self.git("worktree", "add", "-q", "-b", "w", str(tree))
        self.git("config", "core.worktree", str(other))
        self.refused(self.ask(at=tree), "its main checkout is not found", code=2)

    def test_a_checkout_that_git_places_in_another_repository_is_exit_2(self):
        other = self.tmp / "other"
        self.make(other)
        shutil.copytree(str(self.file.parent), str(other / ".kumite"))
        self.git("config", "core.worktree", str(other))
        self.refused(self.ask(), "its main checkout is not found", code=2)

    def test_a_checkout_that_git_places_in_a_worktree_of_its_own_is_exit_2(self):
        tree = self.tmp / "tree"
        self.git("worktree", "add", "-q", "-b", "w", str(tree))
        shutil.copytree(str(self.file.parent), str(tree / ".kumite"))
        self.git("config", "core.worktree", str(tree))
        self.refused(self.ask(), "its main checkout is not found", code=2)

    def test_a_submodule_that_git_places_in_another_repository_is_exit_2(self):
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": "2001-01-01T00:00:00Z"}):
            bare = self.make_bare("bare")
        self.git("submodule", "--quiet", "add", str(bare), "part")
        other, part = self.tmp / "other", self.main / "part"
        self.make(other)
        shutil.copytree(str(self.file.parent), str(other / ".kumite"))
        self.git("remote", "set-url", "origin", URL, at=part)
        head = self.git("rev-parse", "HEAD", at=part)
        self.assertNotEqual(head, self.sha)     # so the sha of the main checkout is no commit of the submodule
        self.git("config", "core.worktree", str(other), at=part)
        self.refused(self.ask(at=part, sha=head), "its main checkout is not found", code=2)

    def test_a_main_checkout_with_its_git_folder_elsewhere(self):
        self.git("init", "-q", "--separate-git-dir", str(self.tmp / "store"))
        self.assertIn("standing word: %s:" % self.file, self.allowed(self.ask()))

    def test_a_broken_index_is_not_hidden_behind_a_reason(self):
        self.file.unlink()
        self.refused(self.ask(), "no standing word")
        (self.main / ".git" / "index").write_bytes(b"broken")
        self.refused(self.ask(), "ls-files failed", code=2)
        self.file.symlink_to(self.tmp / "gitconfig")
        self.refused(self.ask(), "ls-files failed", code=2)

    def test_what_cannot_be_read_is_exit_2(self):
        self.file.write_bytes(b"\xff\n")
        self.refused(self.ask(), "cannot read", code=2)
        self.save()
        with mock.patch.object(repo_word.os, "lstat", side_effect=PermissionError("no")):
            self.refused(self.ask(), "cannot read", code=2)
        self.refused(self.ask("read", at=self.tmp / "none"), "cannot read", "cannot read", code=2)
        (self.main / ".git" / "index").write_bytes(b"broken")
        self.refused(self.ask(), "git --icase-pathspecs ls-files failed", code=2)

    def test_exit_2_wins_over_a_reason(self):
        self.save(Allowed="read")
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/heads/main")
        self.refused(self.ask(), "names no branch of the remote", "does not name", code=2)


class TaskTests(Base):
    GOOD = '- Word: 2026-01-15 %s push-branch, open-pr: "push it, then open it"' % REPO

    def test_the_line_is_printed(self):
        self.file.unlink()
        out = self.allowed(self.ask(word=self.log(self.GOOD), branch="any/name"))
        self.assertIn("task word: quoted by the lead\n", out)
        self.assertIn("log.md:1: %s\n" % self.GOOD, out)
        self.allowed(self.ask("open-pr", word=self.log(self.GOOD)))

    def test_another_repository_or_act_is_exit_1(self):
        other = self.GOOD.replace("demo/app", "demo/other")
        self.refused(self.ask(word=self.log(other, self.GOOD)), *["is %s, the word is for code.example/demo/other" % REPO] * 2)
        self.refused(self.ask("open-draft-pr", word=self.log(self.GOOD)), "does not name `open-draft-pr`")

    def test_only_the_named_line_counts(self):
        read = '- Word: 2026-01-15 %s read: "look"' % REPO
        task = self.log(read, self.GOOD, "- Done: x")
        self.refused(self.ask(word=task), "does not name `push-branch`")
        self.allowed(self.ask(word=task[:3] + ("2",)))
        for line in ("3", "4", "9"):
            self.refused(self.ask(word=task[:3] + (line,)), "line %s is no `- Word:` line" % line, code=2)

    def test_lines_end_at_a_line_feed_only(self):
        task = self.log("a\x0cb\u2028c", self.GOOD)
        self.allowed(self.ask(word=task[:3] + ("2",)))

    def test_lines_of_a_log_may_end_with_a_carriage_return(self):
        task = self.log("# Log\r", self.GOOD + "\r", "- Done: x\r")
        out = self.allowed(self.ask(word=task[:3] + ("2",)))
        self.assertIn("log.md:2: %s\n" % self.GOOD, out)

    def test_a_line_of_another_form_anywhere_is_exit_2(self):
        for bad in ("- Word:", "- Word: x", self.GOOD.replace("2026-01-15", "2026-02-30"), self.GOOD[:-1],
                    self.GOOD.replace("open-pr", "merge"), self.GOOD.replace("open-pr", "fly"),
                    self.GOOD.replace("code.example/", ""), self.GOOD.replace("demo/app", "demo/app/x"),
                    self.GOOD.replace(", open-pr", ",, open-pr"), self.GOOD.replace(", open-pr", ","),
                    '- Word: 2026-01-15 %s : "x"' % REPO, '- Word: 2026-01-15 %s read: ""' % REPO, self.GOOD + " x"):
            with self.subTest(bad=bad):
                self.refused(self.ask(word=self.log(self.GOOD, bad)), "line 2 is a `- Word:` line of another form", code=2)

    def test_a_log_that_cannot_be_read_is_exit_2(self):
        word = ("--task-log", str(self.tmp / "none.md"), "--word-line", "1")
        self.refused(self.ask(word=word), "cannot read", code=2)
        os.mkfifo(str(self.tmp / "none.md"))
        done = subprocess.run([sys.executable, "-B", str(SOURCE), "ask", "--act", "read", "--scope", "pr", "--checkout",
                               str(self.main)] + list(word), stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        self.assertEqual(done.returncode, 2)
        self.assertIn(b"not a regular file", done.stderr)

    def test_each_printed_line_is_one_line(self):
        folder = self.tmp / "a\nb\x1bc"
        folder.mkdir()
        (folder / "log.md").write_text(self.GOOD + "\n", encoding="utf-8")
        out = self.allowed(self.ask(word=("--task-log", str(folder / "log.md"), "--word-line", "1")))
        self.assertIn("a\\x0ab\\x1bc/log.md:1: ", out)
        self.refused(self.ask(word=("--task-log", str(folder / "none.md"), "--word-line", "1")), "a\\x0ab\\x1bc", code=2)


class RepositoryTests(Base):
    def urls(self, *fetch, push=()):
        for key, values in (("remote.origin.url", fetch), ("remote.origin.pushurl", push)):
            subprocess.run(["git", "-C", str(self.main), "config", "--unset-all", key], check=False)
            for value in values:
                self.git("config", "--add", key, value)

    def test_the_known_forms(self):
        for url in ("https://" + REPO, URL, "https://CODE.Example/demo/app", "https://sam@" + REPO, "https://code.example:443/demo/app",
                    "ssh://" + AT + REPO, "ssh://" + AT + "code.example:22/demo/app.git", "ssh://" + REPO,
                    AT + "code.example:demo/app", AT + "Code.example:demo/app.git"):
            with self.subTest(url=url):
                self.urls(url)
                self.allowed(self.ask())
        self.save(Remote="CODE.example/demo/app")
        self.assertIn("--repo %s " % REPO, self.command(self.ask("open-pr")))

    def test_another_repository(self):
        for url in ("https://code.example/demo/App", "https://code.example/other/app", "https://code2.example/demo/app",
                    AT + "other.example:demo/app", "ssh://" + AT + "code.example/demo/app2"):
            with self.subTest(url=url):
                self.urls(url)
                self.refused(self.ask(), "fetch address 1", "push address 1")
                self.assertIn("the word is for " + REPO, self.ask()[2])

    def test_a_form_that_is_not_known(self):
        for url in ("http://" + REPO, "git://" + REPO, "file:///demo/app", "/demo/app", "../app", "code.example:demo/app",
                    URL + "/x", "https://code.example:/demo/app", "https://code.example:08/demo/app", AT + "code.example:/demo/app", "ext::sh -c x",
                    "https://code.example:0443/demo/app", "ssh://" + AT + "code.example:022/demo/app", "https://code.example:0/demo/app",
                    "https://[::1]/demo/app", "ssh://" + AT + "[::1]:22/demo/app", "git" + AT[-1] + "[::1]:demo/app",
                    URL + "?x", URL + "#x", URL + "\\x", URL + " ", URL + "\r", "https://code.example//demo/app", "https://code.example/demo/%61pp"):
            with self.subTest(url=url):
                self.urls(url)
                self.refused(self.ask(), *["has a form that is not known here"] * 2)

    def test_a_sign_before_the_at_that_can_name_another_host(self):
        """With `?` or `#` there, git goes to the host before the sign; with `[other]x` there, to the host `other`."""
        for sign in ("?", "#", "\\", " ", "\t", "[", "]"):
            for start, end in (("https://", "/"), ("ssh://", "/"), ("", ":")):
                url = start + "other.example" + sign + "x" + AT[-1] + "code.example" + end + "demo/app"
                with self.subTest(url=url):
                    self.urls(url)
                    self.refused(self.ask(), *["has a form that is not known here"] * 2)
                    self.urls(URL, push=[url])
                    self.refused(self.ask(), "push address 1 of `origin` has a form that is not known here")

    def test_a_port_belongs_to_the_host(self):
        for url, host in (("https://code.example:8443/demo/app", "code.example:8443"),
                          ("ssh://" + AT + "code.example:2222/demo/app.git", "code.example:2222"),
                          ("ssh://code.example:443/demo/app", "code.example:443"),
                          ("https://sam" + AT[-1] + "code.example:22/demo/app", "code.example:22")):
            with self.subTest(url=url):
                self.urls(url)
                self.save()
                self.refused(self.ask(), *["is %s/demo/app, the word is for %s" % (host, REPO)] * 2)
                self.save(Remote=host + "/demo/app")
                self.assertTrue(self.command(self.ask("open-pr")).startswith("gh pr create --repo %s/demo/app " % host))
                self.allowed(self.ask(word=self.log('- Word: 2026-01-15 %s/demo/app push-branch: "go"' % host)))
                for given, good in ((host, True), ("code.example", False)):
                    with mock.patch.dict(os.environ, {"GH_HOST": given}):
                        self.assertEqual(self.ask()[0], 0 if good else 1)
        self.urls(URL)
        self.refused(self.ask(), *["is %s, the word is for code.example:22/demo/app" % REPO] * 2)
        self.assertIn("\nRemote: code.example:8443/demo/app\n", self.run_tool("text", "--remote", "code.example:8443/demo/app")[1])

    def test_an_address_with_a_line_feed(self):
        """Each line that `git remote get-url` prints is judged by itself; it is not compared with the settings."""
        for rest, reason in (("x", "form that is not known here"), ("", "form that is not known here"),
                             ("https://code.example/demo/other", "is code.example/demo/other")):
            self.urls(URL + "\n" + rest)
            self.refused(self.ask(), "fetch address 2 of `origin` ", "push address 2 of `origin` ")
            self.assertEqual(self.ask()[2].count(reason), 2)
            self.urls(URL, push=[URL + "\n" + rest])
            self.refused(self.ask(), "push address 2 of `origin` ")
        self.urls(URL + "\n" + URL)
        self.allowed(self.ask())
        self.urls(URL)
        self.git("config", "remote.other.url", URL + "\n" + URL)
        self.allowed(self.ask())

    def test_a_group_with_the_name_of_the_remote(self):
        self.git("config", "remotes.origin", "origin other")
        self.refused(self.ask(), "`origin` is also a group of remotes")
        self.git("config", "--unset", "remotes.origin")
        self.git("config", "remotes.others", "origin other")
        self.allowed(self.ask())
        self.git("remote", "rename", "origin", "Others")
        self.refused(self.ask("push-branch", "--remote", "Others"), "`Others` is also a group of remotes")

    def test_a_config_file_for_the_check_alone_hides_no_group(self):
        """GIT_CONFIG sends `git config` to another file, and no other git command: the push would not follow."""
        self.git("config", "remotes.origin", "origin other")
        for value in (str(self.tmp / "gitconfig"), ""):
            with mock.patch.dict(os.environ, {"GIT_CONFIG": value}):
                code, out, err = self.ask()
            self.assertEqual(code, 2, err)
            self.assertIn("GIT_CONFIG is set, so git looks elsewhere", err)
            self.assertNotIn("allowed, run", out)

    def test_an_address_in_place_of_a_name_is_a_usage_error_and_not_shown(self):
        for name in ("https://sam:hidden" + AT[-1] + REPO, "sam:hidden" + AT[-1] + "code.example:demo/app", "hidden" + AT[-1] + "x",
                     "hidden:demo/app", "https://hidden/demo"):
            for act in ("read", "push-branch", "open-pr"):
                answer = self.ask(act, "--remote", name)
                self.refused(answer, "--remote is the name of a remote", code=2)
                self.assertTrue(answer[2].startswith("usage error: "))
                self.assertNotIn("hidden", answer[1] + answer[2])

    def test_no_option_shows_a_password(self):
        # The "+" cannot stand in the random name of the folder, which the tool prints.
        for start in ("https://sam:h+dden", "sam:h+dden", "https://sam:h+d h+dden", "sam:h+d h+dden", "sam:h+d\nh+dden"):
            secret = start + AT[-1] + REPO
            standing = ("ask", "--checkout", str(self.main), "--standing")
            for answer in (self.ask("read", at=secret), self.ask(branch=secret), self.ask(sha=secret), self.ask(secret),
                           self.ask("push-branch", secret), self.ask("push-branch", "--" + secret), self.ask("read", scope=secret),
                           self.ask("update-own-pr-body", pr=secret), self.ask(word=("--standing=" + secret,)),
                           self.ask(word=("--task-log", secret, "--word-line", "1")),
                           self.ask(word=("--task-log", "x", "--word-line", secret)), self.run_tool(secret),
                           self.run_tool("text", "--remote", secret), self.run_tool("text", "--remote", REPO, secret),
                           self.run_tool(*standing, "--act", secret)):
                self.assertIn(answer[0], (1, 2), answer)
                self.assertTrue(answer[2])
                self.assertNotIn("h+d", answer[1] + answer[2])
        self.assertNotIn("hidden", "".join(self.ask("read", at="https://hidden/demo/app")[1:]))
        with mock.patch.dict(os.environ, {"GH_REPO": "hidden/x", "GH_HOST": "hidden", "GIT_DIR": "hidden"}):
            self.assertNotIn("hidden", "".join(self.ask()[1:]))

    def test_names_with_an_at_sign_are_not_shown(self):
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/agent/hidden" + AT[-1] + "x")
        self.refused(self.ask(branch="agent/hidden" + AT[-1] + "x"), "is the default branch of the remote")
        self.assertNotIn("hidden", self.ask(branch="agent/hidden" + AT[-1] + "x")[2])

    def test_a_usage_error_says_which_option(self):
        for answer, text in ((self.ask("fly"), "argument --act: invalid choice"), (self.run_tool("ask", "--act", "read"), "--checkout"),
                             (self.ask("push-branch", "--nothing"), "unrecognized arguments")):
            self.refused(answer, text, code=2)

    def test_a_password_is_refused_and_never_shown(self):
        for url in ("https://sam:h+dden@" + REPO, "https://:h+dden@" + REPO, "ssh://sam:h+dden@" + REPO,
                    "https://sam:h+d@den@" + REPO, "sam:h+dden" + AT[-1] + "code.example:demo/app"):
            with self.subTest(url=url):
                self.urls(url)
                answer = self.ask()
                self.refused(answer, *["holds a password"] * 2)
                self.assertNotIn("h+d", answer[1] + answer[2])
        self.urls("https://hidden" + AT[-1] + "code.example/x")
        self.assertNotIn("hidden", "".join(self.ask()[1:]))

    def test_every_fetch_and_push_address_counts(self):
        other = "https://code.example/demo/other"
        self.urls(URL, push=[other])
        self.refused(self.ask(), "push address 1 of `origin` is code.example/demo/other")
        self.urls(URL, push=[URL, other])
        self.refused(self.ask(), "push address 2")
        self.urls(other, push=[URL])
        self.refused(self.ask(), "fetch address 1")
        self.urls(URL, other, push=[URL])
        self.refused(self.ask(), "fetch address 2")
        self.urls(URL, "https://" + REPO, push=[URL, AT + "code.example:demo/app"])
        self.allowed(self.ask())

    def test_rewrite_rules(self):
        for key, count in (("insteadOf", 2), ("pushInsteadOf", 1)):
            name = "url.https://other.example/.%s" % key
            self.git("config", name, "https://code.example/")
            self.refused(self.ask(), *["is other.example/demo/app"] * count)
            self.git("config", "--unset", name)
            given = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": name, "GIT_CONFIG_VALUE_0": "https://code.example/"}
            with mock.patch.dict(os.environ, given):
                self.refused(self.ask(), *["is other.example/demo/app"] * count)
        self.urls("short:demo/app")
        self.git("config", "url.https://code.example/.insteadOf", "short:")
        self.allowed(self.ask())

    def test_a_remote_that_is_not_there(self):
        self.refused(self.ask("push-branch", "--remote", "up"), "there is no remote `up`")
        for name in ("-x", "", "a b", "\u00e9"):
            self.refused(self.ask("read", "--remote=" + name), "name of the remote is not usable")

    def test_another_remote_than_origin(self):
        self.git("remote", "add", "up", "https://code.example/demo/up")
        self.save(Remote="code.example/demo/up")
        self.refused(self.ask(), "fetch address 1 of `origin`", "push address 1 of `origin`")
        self.assertIn(" up ", self.command(self.ask("push-branch", "--remote", "up")))

    def test_a_config_that_git_cannot_read_is_exit_2(self):
        with mock.patch.dict(os.environ, {"GIT_CONFIG_COUNT": "x"}):
            self.assertEqual(self.ask()[0], 2)

    def test_gh_variables(self):
        for name, value, good in (("GH_REPO", REPO, True), ("GH_REPO", "CODE.example/demo/app", True), ("GH_REPO", "", True),
                                  ("GH_REPO", "demo/app", False), ("GH_REPO", "code.example/demo/other", False),
                                  ("GH_REPO", "app", False), ("GH_HOST", "Code.example", True), ("GH_HOST", "", True),
                                  ("GH_HOST", "github.com", False)):
            for act in ("read", "push-branch", "open-pr"):
                with self.subTest(name=name, value=value, act=act), mock.patch.dict(os.environ, {name: value}):
                    self.allowed(self.ask(act)) if good else self.refused(self.ask(act), name + " is set to another")
        with mock.patch.dict(os.environ, {"GH_REPO": "demo/app", "GH_HOST": "code.example"}):
            self.allowed(self.ask())
        self.urls("https://github.com/demo/app")
        self.save(Remote="github.com/demo/app")
        with mock.patch.dict(os.environ, {"GH_REPO": "demo/app"}):
            self.allowed(self.ask())

    def test_a_variable_that_sends_git_elsewhere_is_exit_2(self):
        for name, value in (("GIT_DIR", ".git"), ("GIT_COMMON_DIR", ".git"), ("GIT_WORK_TREE", "."),
                            ("GIT_INDEX_FILE", str(self.tmp / "index")), ("GIT_CONFIG", str(self.tmp / "gitconfig")),
                            ("GIT_OBJECT_DIRECTORY", ".git/objects"), ("GIT_ALTERNATE_OBJECT_DIRECTORIES", ".git/objects"),
                            ("GIT_NAMESPACE", "n"), ("GIT_REFERENCE_BACKEND", "files://other")):
            for act in ("read", "push-branch", "open-pr"):
                with self.subTest(name=name, act=act):
                    answer = self.ask(act, child={name: str(self.main / value)})
                    self.assertEqual(answer[0], 2, answer)
                    self.assertIn(name + " is set", answer[2])
                    self.assertNotIn("allowed", answer[1])

    def test_a_commit_that_only_another_object_store_has_is_not_allowed(self):
        other = self.tmp / "other"
        self.git("init", "-q", str(other), at=self.tmp)
        self.git("commit", "-q", "--allow-empty", "-m", "only here", at=other)
        foreign = self.git("rev-parse", "HEAD", at=other)
        self.assertNotEqual(foreign, self.sha)
        for name in ("GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
            with self.subTest(name=name):
                code, out, err = self.ask(sha=foreign, child={name: str(other / ".git" / "objects")})
                self.assertEqual(code, 2, err)
                self.assertIn(name + " is set", err)
                self.assertNotIn("allowed", out)
        plain = {"LC_ALL": "C"}                                # a child too, without the variable
        self.assertEqual(self.ask(sha=foreign, child=plain)[0], 1)         # the checkout does not have it
        self.assertIn(self.sha, self.command(self.ask(child=plain)))      # the twin: its own commit

    def test_the_forms_of_the_first_path_that_git_lists(self):
        head, more = "HEAD " + self.sha + "\nbranch refs/heads/main\n\n", "worktree /other\nHEAD " + self.sha + "\ndetached\n\n"
        for path, good in (("/a/b", True), ("C:/a b", True), ("z:/a", True), ("//server/share", True), ("/", True),
                           ("C:/", True), ("a/b", False), ("C:x", False), ("C:\\x", False), ("CC:/x", False), ("1:/x", False), (":/x", False)):
            for rest, bare in ((head, None), ("bare\n\n", "bare")):
                with self.subTest(path=path, bare=bare):
                    first = repo_word.FIRST_TREE.fullmatch("worktree " + path + "\n" + rest + more)
                    self.assertEqual(first and first.groups(), (path, bare) if good else None)
        for digits, good in ((40, True), (41, False), (63, False), (64, True)):
            with self.subTest(digits=digits):
                first = repo_word.FIRST_TREE.fullmatch("worktree /a\nHEAD " + "a" * digits + "\ndetached\n\n" + more)
                self.assertEqual(first and first.groups(), ("/a", None) if good else None)


class BranchTests(Base):
    def test_names(self):
        task = self.log('- Word: 2026-01-15 %s %s: "go"' % (REPO, ", ".join(ACTS)))
        for act in ACTS[1:]:
            self.refused(self.ask(act, branch="other/x"), "does not begin with `agent/`")
            self.refused(self.ask(act, branch="agent/a..b"), "no valid branch name")
            for name in ("agent/\u00e9", "agent/\x01", "agent/a\nb"):
                self.refused(self.ask(act, branch=name), "not printable ASCII")
            for name in ("main", "Master", "DEVELOP", "trunk"):
                self.refused(self.ask(act, branch=name, word=task), "name of a default branch")
            self.allowed(self.ask(act, branch="main2", word=task))
        self.git("checkout", "-q", "-b", "agent/y")
        self.git("checkout", "-q", "main")
        for name in ("@{-1}", "", "-x", "a b"):
            self.refused(self.ask(branch=name, word=task), "no valid branch name")

    def test_the_default_branch_that_the_checkout_knows(self):
        ref = "refs/remotes/origin/HEAD"
        self.git("symbolic-ref", ref, "refs/remotes/origin/agent/Live")
        for act in ACTS[1:]:
            for name in ("agent/Live", "agent/live"):
                self.refused(self.ask(act, branch=name), "is the default branch of the remote")
        self.assertNotIn(NOT_READ, self.allowed(self.ask()))
        self.git("symbolic-ref", "-d", ref)
        code, out, err = self.ask(branch="main")
        self.assertEqual(code, 1)
        self.assertIn(NOT_READ, out)

    def test_a_default_branch_that_cannot_be_read_is_exit_2(self):
        ref = self.main / ".git" / "refs" / "remotes" / "origin" / "HEAD"
        ref.parent.mkdir(parents=True)
        for text, reason in (("garbage\n", "symbolic-ref"), ("", "symbolic-ref"), (self.sha + "\n", "names no branch"),
                             ("ref: refs/heads/main\n", "names no branch")):
            ref.write_text(text, encoding="utf-8")
            self.refused(self.ask(), reason, code=2)

    def test_the_sha(self):
        blob = self.git("hash-object", "-w", str(self.file))
        self.git("tag", "-a", "-m", "x", "v1")
        for sha in (self.sha[:12], "HEAD", self.sha + "0", ""):
            self.refused(self.ask(sha=sha), "the sha is not 40 digits")
        for sha in ("1" * 40, blob, self.git("rev-parse", "v1")):
            self.refused(self.ask(sha=sha), "is no commit that the checkout has")

    def test_a_commit_that_only_a_replace_ref_gives(self):
        blob = self.git("hash-object", "-w", str(self.file))
        self.git("update-ref", "refs/replace/" + blob, self.sha)
        self.refused(self.ask(sha=blob), "is no commit that the checkout has")

    def test_a_ref_with_the_sha_as_its_name(self):
        other = self.commit(self.main)
        for ref in ("refs/tags/", "refs/heads/", "refs/remotes/", "refs/"):
            self.git("update-ref", ref + self.sha, other)
            self.refused(self.ask(), "a ref has the sha as its name")
            self.git("update-ref", "-d", ref + self.sha)

    def test_a_partial_clone_fetches_nothing(self):
        source = self.tmp / "source"
        self.make(source)
        self.git("config", "uploadpack.allowFilter", "true", at=source)
        self.git("config", "uploadpack.allowAnySHA1InWant", "true", at=source)
        clone = self.tmp / "clone"
        self.git("clone", "-q", "--filter=blob:none", "file://%s" % source, str(clone), at=self.tmp)
        late = self.commit(source)
        shutil.copytree(str(self.file.parent), str(clone / ".kumite"))
        self.git("remote", "rename", "origin", "far", at=clone)
        self.git("remote", "add", "origin", URL, at=clone)
        def has(folder):
            return subprocess.run(["git", "-C", str(folder), "cat-file", "-e", late], stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=dict(os.environ, GIT_NO_LAZY_FETCH="1")).returncode == 0
        copy = self.tmp / "copy"
        shutil.copytree(str(clone), str(copy))
        if has(copy):
            self.skipTest("this git does not know GIT_NO_LAZY_FETCH")
        # an older git says `missing`; a newer one warns that it fetches nothing, and that is an error text
        code, out, err = self.ask(at=clone, sha=late)
        self.assertIn((code, "is no commit that the checkout has" in err), ((1, True), (2, False)), err)
        self.assertNotIn("allowed", out)
        self.assertFalse(has(clone))

    def test_the_environment_of_git(self):
        seen = []
        real = subprocess.run

        def run(argv, **kwargs):
            seen.append((argv[0], kwargs["env"]))
            self.assertEqual(argv[1:3], ["-c", "core.fsmonitor=false"])
            return real(argv, **kwargs)
        with mock.patch.dict(os.environ, {"LC_ALL": "xx", "SOME_NAME": "kept", "GIT_SSH_COMMAND": "kept"}), \
                mock.patch.object(repo_word.subprocess, "run", run):
            self.allowed(self.ask())
            want = dict(os.environ, LC_ALL="C", GIT_NO_LAZY_FETCH="1")
        self.assertTrue(seen)
        for name, env in seen:
            self.assertEqual((name, env), ("git", want))


class PushTests(Base):
    """The printed command, run by a shell against local bare repositories. A rewrite rule that is set after the answer
    sends the address there."""

    def bare(self, name, url):
        path = self.tmp / name
        self.git("init", "-q", "--bare", str(path), at=self.tmp)
        self.git("config", "--global", "url.%s.insteadOf" % path, url)
        return path

    def refs(self, bare):
        return dict(line.split(" ")[::-1] for line in self.git(
            "for-each-ref", "--format=%(objectname) %(refname)", at=bare).splitlines())

    def shell(self, command):
        return subprocess.run(["/bin/sh", "-c", command], cwd=str(self.main), stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def test_only_the_commit_goes_out(self):
        self.git("config", "push.followTags", "true")
        self.git("tag", "-a", "-m", "x", "v1")
        command = self.command(self.ask())
        bare = self.bare("far.git", URL)
        done = self.shell(command)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.refs(bare), {"refs/heads/agent/x": self.sha})

    def test_a_push_that_is_no_fast_forward_is_refused(self):
        later = self.commit(self.main)
        first, second = self.command(self.ask(sha=later)), self.command(self.ask())
        bare = self.bare("far.git", URL)
        self.assertEqual(self.shell(first).returncode, 0)
        self.assertNotEqual(self.shell(second).returncode, 0)
        self.assertEqual(self.refs(bare), {"refs/heads/agent/x": later})

    def test_a_submodule_is_not_pushed(self):
        part_url = "https://code.example/demo/part"
        part_bare = self.bare("part.git", part_url)
        self.make(self.tmp / "part")
        self.git("push", "-q", str(part_bare), "main", at=self.tmp / "part")
        self.git("submodule", "--quiet", "add", part_url, "part")
        before = self.refs(part_bare)
        self.commit(self.main / "part")
        self.git("add", "part")
        self.sha = self.commit(self.main)
        self.git("config", "push.recurseSubmodules", "on-demand")
        command = self.command(self.ask())
        bare = self.bare("far.git", URL)
        done = self.shell(command)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.refs(bare), {"refs/heads/agent/x": self.sha})
        self.assertEqual(self.refs(part_bare), before)


class TextTests(Base):
    def test_text_prints_a_word_that_is_refused_until_it_is_filled_in(self):
        code, out, err = self.run_tool("text", "--remote", REPO)
        self.assertEqual((code, err), (0, ""))
        self.assertIn("\nRemote: %s\n" % REPO, out)
        self.assertTrue(out.endswith("\n.kumite/\n"), out)
        self.file.write_text(out, encoding="utf-8")
        self.refused(self.ask(), *["still holds a <...>"] * 5)
        for old, new in (("<who>, <YYYY-MM-DD>, \"<the user's words>\"", 'Sam, 2026-01-15, "go"'), ("<text>", "agent/"),
                         ("Allowed: <act>[, <act>...]", "Allowed: push-branch"), ("<login>[, <login>...]", "a[bot]"),
                         ("<none, or job[, job...]>", "none")):
            self.assertIn(old, out)
            out = out.replace(old, new)
        self.file.write_text(out, encoding="utf-8")
        self.allowed(self.ask())

    def test_the_example_is_a_good_word(self):
        shutil.copy(str(ROOT / "examples" / "remote.md"), str(self.file))
        self.assertIn("\nAllowed: push-branch, open-draft-pr\n", self.file.read_text(encoding="utf-8"))      # as its words say
        self.git("remote", "set-url", "origin", "https://github.com/demo/sample-tool")
        self.allowed(self.ask())

    def test_help(self):
        for argv in (("--help",), ("ask", "--help"), ("text", "-h")):
            code, out, err = self.run_tool(*argv)
            self.assertEqual((code, err), (0, ""))
            self.assertLess(len(out.splitlines()), 45)
            for word in ACTS + NEVER + ("--standing", "--task-log", "Exit codes: 0 allowed, 1 not allowed", "Not shown:"):
                self.assertIn(word, out)

    def test_docs(self):
        page = (ROOT / "docs" / "repo-word.md").read_text(encoding="utf-8")
        self.assertLessEqual(len(page.splitlines()), 60)
        for word in ("remote.<name>.vcs", "ssh setting", "push option", "hooks", "`trace2.*`", "`GIT_NO_LAZY_FETCH`"):
            self.assertIn(word, page.partition("## What it does not show")[2])
        for name in repo_word.ELSEWHERE:
            self.assertIn("`%s`" % name, page)

    def test_docs_name_what_is_checked(self):
        """What the page says of the addresses is what test_an_address_with_a_line_feed shows of the tool."""
        page = (ROOT / "docs" / "repo-word.md").read_text(encoding="utf-8")
        items = [" ".join(item.split()) for item in list_items(page.partition("## What is checked\n")[2].partition("\n\nAfter ")[0])]
        for words in (("Each line that `git remote get-url --all` prints", "the same with `--push`", "judged by itself as one address",
                       "line feed in it, each printed line is judged; the configured value is not looked at"),
                      ("Known forms of such a line:", "A line with `?`, `#`, a backslash, white space or a square bracket in it, "
                       "or with a port that begins with 0, is no known form."),
                      ("(a task word sets none)", "For `push-branch` the sha is a commit"),
                      ["`%s`" % name for name in repo_word.ELSEWHERE] + ["the answer is exit 2"]):
            self.assertEqual(len([item for item in items if all(word in item for word in words)]), 1, words)

    def test_docs_name_each_exception_in_one_line_of_its_own(self):
        page = (ROOT / "docs" / "repo-word.md").read_text(encoding="utf-8")
        items = list_items(page.partition("## What it does not show\n")[2])
        named = []
        for word, says in (("`trace2.*`", "git still writes it"), (
                "`GIT_NO_LAZY_FETCH`", "A git that does not know `GIT_NO_LAZY_FETCH`: in a partial clone it may fetch a missing object.")):
            found = [item for item in items if word in item]
            self.assertEqual(len(found), 1, word)
            self.assertIn(says, found[0])
            self.assertNotIn("\n", found[0], "more than one line")
            named += found
        self.assertNotEqual(*named, "one line for both")
        together = [item for item in items if all(word in item for word in (
            "remote.<name>.vcs", "ssh setting", "push option", "hooks"))]
        self.assertEqual(len(together), 1)
        self.assertIn("none of them is looked at", " ".join(together[0].split()))

    def test_the_parts_table_has_the_row(self):
        text = (ROOT / "docs" / "parts.md").read_text(encoding="utf-8")

        def found(text):
            return [(len(row), row[3].strip()) for row in table_rows(text) if row[1].strip() == "Repo word"]
        self.assertEqual(found(text), [(6, "`tools/repo_word.py` (use page: `docs/repo-word.md`)")])
        # the same row at each place outside the table, and a table that is none, are not taken
        row = next(line for line in text.splitlines(True) if line.startswith("| Repo word |"))
        rest = text.replace(row, "")
        heading, separator = "| Part | What it is | Read first | Works alone |\n", "|---|---|---|---|\n"
        last = rest[rest.index(heading):].partition("\n\n")[0].splitlines(True)[-1] + "\n"
        for old, new in ((heading, row + heading), (separator, row + separator), (last, last + "\n" + row)):
            self.assertEqual(rest.count(old), 1)
            self.assertEqual(found(rest.replace(old, new)), [], old)
        self.assertEqual(found(text.replace(separator, "")), [])
        self.assertEqual(len(found(rest.replace(separator, separator + row))), 1)

    def test_nothing_is_changed(self):
        def state():
            return {str(p): (p.lstat().st_mtime_ns, p.read_bytes()) for p in sorted(self.tmp.rglob("*")) if p.is_file()}
        before = state()
        for act in ACTS:
            self.allowed(self.ask(act))
        self.run_tool("text", "--remote", REPO)
        self.assertEqual(state(), before)

    def test_a_stream_that_is_closed_is_exit_2(self):
        done = subprocess.run(["/bin/sh", "-c", 'exec "$0" "$@" >&-', sys.executable, "-B", str(SOURCE), "text", "--remote", REPO],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.assertEqual(done.returncode, 2)
        for act in ("read", "merge"):
            with mock.patch.object(repo_word, "put", return_value=False):
                self.assertEqual(self.ask(act)[0], 2)

    def test_an_error_inside_is_exit_2(self):
        for error in (RuntimeError("x"), subprocess.TimeoutExpired("git", 1), FileNotFoundError("git")):
            with mock.patch.object(repo_word.subprocess, "run", side_effect=error):
                self.assertEqual(self.ask()[0], 2)

    def test_one_git_command_that_cannot_run_is_exit_2(self):
        real = subprocess.run
        for name in ("ls-files", "for-each-ref"):
            def run(argv, **kwargs):
                if name in argv:
                    raise subprocess.TimeoutExpired(argv, 1)
                return real(argv, **kwargs)
            with self.subTest(name=name), mock.patch.object(repo_word.subprocess, "run", run):
                answer = self.ask()
                self.assertEqual(answer[0], 2, answer)
                self.assertIn("cannot read git: TimeoutExpired", answer[2])

    def faulty(self, wanted, fault, known, **options):
        """The answer when call number `wanted` of git goes wrong, and the words of that call; None after the last.
        `known` keeps what git really answered, for as long as the repository stays as it is."""
        real, calls = subprocess.run, []

        def run(argv, **kwargs):
            key = tuple(argv), kwargs["input"]
            if key not in known:
                known[key] = real(argv, **kwargs)
            done = known[key]
            calls.append(argv)
            return fault(done) if len(calls) == wanted + 1 else done
        with mock.patch.object(repo_word.subprocess, "run", run):
            answer = self.ask(**options)
        return (answer, calls[wanted]) if wanted < len(calls) else None

    def test_each_git_call_that_goes_wrong_is_exit_2(self):
        """Also when there is a reason beside it. A call that git may end so (no such ref) is asked again another way."""
        def ended(code, out=None, err=b""):
            return lambda done: subprocess.CompletedProcess(done.args, code, done.stdout if out is None else out, err)
        def cut(done):
            return subprocess.CompletedProcess(done.args, 0, done.stdout[:-1], b"")
        faults = {"killed": ended(-9, b""), "killed late": ended(-9), "exit 1": ended(1, b""), "exit 1 late": ended(1),
                  "exit 2": ended(2, b""), "exit 128": ended(128, b""), "a warning": ended(0, None, b"warning: x\n"),
                  "a line feed": ended(0, None, b"\n"), "cut": cut,
                  "no remote and more": ended(2, b"", b"error: No such remote 'origin'\nerror: x\n"),
                  "no remote, and an output": ended(2, None, b"error: No such remote 'origin'\n"),
                  "another remote": ended(2, b"", b"error: No such remote 'up'\n"),
                  "no branch and more": ended(128, b"", b"warning: x\nfatal: 'agent/x' is not a valid branch name\n")}
        ref = "refs/remotes/origin/HEAD"
        tree = self.tmp / "tree"
        self.git("worktree", "add", "-q", "-b", "w", str(tree))
        for head in (True, False):
            if head:
                self.git("symbolic-ref", ref, "refs/remotes/origin/main")
                self.git("update-ref", "refs/remotes/origin/main", self.sha)
            else:
                self.git("symbolic-ref", "-d", ref)
            known = {}
            for options in ({}, {"at": tree}, {"branch": "other/x"}):
                self.assertEqual(self.ask(**options)[0], 1 if "branch" in options else 0)
                for name, fault in faults.items():
                    wanted = 0
                    while True:
                        found = self.faulty(wanted, fault, known, **options)
                        if found is None:
                            break
                        wanted += 1
                        (code, out, err), argv = found
                        with self.subTest(head=head, name=name, options=options, argv=argv[5:]):
                            if name == "cut" and ("ls-files" in argv or "for-each-ref" in argv):
                                continue      # there is no output to cut
                            if name in ("exit 1", "exit 1 late") and "symbolic-ref" in argv and not head:
                                continue      # what git says when the ref is not there
                            self.assertEqual(code, 2, (out, err))
                            self.assertNotIn("allowed, run", out)
                    self.assertGreater(wanted, 9)

    def test_an_output_of_another_form_is_exit_2(self):
        def says(text):
            return lambda done: subprocess.CompletedProcess(done.args, 0, text.encode(), b"")
        forms = {"cat-file": (self.sha + " commit \n", self.sha + " commit\n", self.sha + " commit 1x\n", self.sha + " fly 9\n",
                              "1" * 40 + " commit 9\n", self.sha + " missing 9\n", "x\n", ""),
                 "worktree": ("", "worktree %s\n" % self.main, "worktree %s\nx\n\n" % self.main,
                              "worktree %s\nHEAD %s\n\n" % (os.path.relpath(str(self.main)), self.sha), "worktree %s\nHEAD %s\n" % (self.main, self.sha)),
                 "for-each-ref": ("x\n", self.sha + " commit\n"), "ls-files": (".kumite/remote.md",), "get-url": ("", URL),
                 "config": ("a.b\nc",), "check-ref-format": ("", "\n", "agent/x", "agent/x\nagent/x\n"),
                 "symbolic-ref": ("", "\n", "refs/remotes/origin/main")}
        known = {}
        for word, texts in forms.items():
            for text in texts:
                with self.subTest(word=word, text=text):
                    seen = [found for found in (self.faulty(n, says(text), known) for n in range(16)) if found and word in found[1]]
                    self.assertTrue(seen)
                    for answer, _ in seen:
                        self.assertEqual(answer[0], 2, answer)

    def test_an_empty_answer_for_one_kind_of_address_is_not_hidden(self):
        def empty(done):
            return subprocess.CompletedProcess(done.args, 0, b"", b"")
        self.git("remote", "set-url", "origin", "https://code.example/demo/other")
        for remote in ("origin", "up"):
            self.assertEqual(self.ask(remote=remote)[0], 1)
            hit = [found for found in (self.faulty(n, empty, {}, remote=remote) for n in range(16)) if found and "get-url" in found[1]]
            self.assertEqual([answer[0] for answer, _ in hit], [2, 2])

    def test_a_missing_remote_hides_no_error(self):
        def failed(done):
            return subprocess.CompletedProcess(done.args, 1, b"", b"")
        self.assertEqual(self.ask(remote="up")[0], 1)
        hit = [found for found in (self.faulty(n, failed, {}, remote="up") for n in range(16)) if found and "--push" in found[1]]
        self.assertEqual([answer[0] for answer, _ in hit], [2])

    def test_the_older_sentence_of_git_for_a_missing_remote(self):
        def older(done):
            return subprocess.CompletedProcess(done.args, 128, b"", b"fatal: No such remote 'origin'\n")
        hit = [found for found in (self.faulty(n, older, {}) for n in range(16)) if found and "get-url" in found[1]]
        self.assertEqual(len(hit), 2)
        for answer, _ in hit:
            self.refused(answer, "there is no remote `origin`")

    def test_a_trace_writes_no_file(self):
        for number, name in enumerate(("GIT_TRACE", "GIT_TRACE_SETUP", "GIT_TRACE2", "GIT_TRACE2_EVENT", "GIT_TRACE2_PERF")):
            path = self.tmp / ("trace%d" % number)
            with mock.patch.dict(os.environ, {name: str(path)}):
                self.allowed(self.ask())
            self.assertNotIn(path.name, os.listdir(str(self.tmp)), name)

    def test_an_error_text_of_git_is_exit_2_and_not_shown(self):
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        real = subprocess.run

        def run(argv, **kwargs):
            done = real(argv, **kwargs)
            done.stderr += b"warning: hidden\n"
            return done
        with mock.patch.object(repo_word.subprocess, "run", run):
            code, out, err = self.ask()
        self.assertEqual(code, 2)
        self.assertNotIn("hidden", out + err)

    def test_source_has_no_error_hiding_call(self):
        text = SOURCE.read_text(encoding="utf-8")
        for word in ("exists", "is_dir", "is_file", "isdir", "isfile", "islink", "expanduser"):
            self.assertNotIn(word, text, word)
        self.assertIsNone(re.search(r"except\s*:", text))
        self.assertIsNone(re.search(r"except[^\n]*:\s*\n\s*(pass|continue)\b", text))
        self.assertIsNone(re.search(r"suppress|errors=['\"]ignore|errors=['\"]replace", text))


if __name__ == "__main__":
    unittest.main()
