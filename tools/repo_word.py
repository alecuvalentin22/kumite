#!/usr/bin/env python3
"""Does the user's recorded word allow this act for this repository? (standard library, no network)

repo_word.py ask --act <act> --checkout <folder> [--scope pr|repo] [--branch <name>]
                 [--sha <sha>] [--pr <number>] [--remote <name>]
                 (--standing | --task-log <log.md> --word-line <n>)
repo_word.py text --remote <host>/<owner>/<repo>

`ask` answers before one act, and prints the command of the act when it is allowed.
`text` prints a standing word for the user to fill in and save; the tool writes no file.

Acts (what each one needs beside the word):
  read                --scope: pr is what one pull request needs, repo the whole repository
  push-branch         --branch and --sha, the full 40 digits
  open-draft-pr       --branch
  open-pr             --branch
  update-own-pr-body  --branch and --pr
An option that the act does not need is not looked at. Never allowed, whatever a word says:
  merge push-default force-push reply resolve-thread settings secrets start-workflow deploy

The word is one of two kinds:
  --standing          .kumite/remote.md in the main checkout, for good, for one repository
  --task-log          the line <n> of a log, for the task at hand:
                      - Word: <YYYY-MM-DD> <host>/<owner>/<repo> <act>[, <act>...]: "<words>"

The remote is `origin` if none is given. Run the printed command in the checkout, as it is;
to `gh pr create` add only --base, --title and --body-file, to `gh pr edit` only --body-file.

Exit codes: 0 allowed, 1 not allowed (one line for each reason), 2 a usage error, or
something could not be read, looked at, run or printed. 2 wins over 1.

Not shown: who saved the file, whether the user said the words, whether the pull request is
your own, whether a push starts a deploy, and what changes between the answer and the act.
"""
import os
import re
import shlex
import stat
import subprocess
import sys
from datetime import date
from pathlib import Path

_KEEP = sys.dont_write_bytecode
sys.dont_write_bytecode = True      # the tool writes nothing
_TOOLS = str(Path(__file__).resolve().parent)
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)
from focus_check import Unreadable, read_text  # noqa: E402
from kit_version_check import Parser, Usage, put  # noqa: E402
from lead_handover import one_line  # noqa: E402
sys.dont_write_bytecode = _KEEP

ACTS = ("read", "push-branch", "open-draft-pr", "open-pr", "update-own-pr-body")
NEVER = ("merge", "push-default", "force-push", "reply", "resolve-thread", "settings", "secrets", "start-workflow",
         "deploy")
NEEDS = {"read": ("scope",), "push-branch": ("branch", "sha"), "open-draft-pr": ("branch",), "open-pr": ("branch",),
         "update-own-pr-body": ("branch", "pr")}
DEFAULTS = ("main", "master", "develop", "trunk")
STANDING = (".kumite", "remote.md")
# With one of these set, git looks at another repository or index than those of the checkout.
ELSEWHERE = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")

HOST = r"(?P<host>[A-Za-z0-9][A-Za-z0-9.-]*)"
PATH = r"(?P<owner>(?!\.\.?/)[A-Za-z0-9._-]+)/(?P<repo>(?!\.\.?$)[A-Za-z0-9._-]+?)"
RECORDED = re.compile(HOST + "/" + PATH + r"(?<!\.git)")
ADDRESSES = [re.compile(start + PATH + r"(?:\.git)?") for start in (
    r"https://(?:[^/@:\s]+@)?" + HOST + r"(?::443)?/", r"ssh://(?:[^/@:\s]+@)?" + HOST + r"(?::22)?/",
    r"[^/@:\s]+@" + HOST + ":")]
PASSWORD = re.compile(r"(?:[^/:]+://)?[^/]*:[^/]*@")
FIELD = re.compile(r"(Remote|Word|Allowed|Branch prefix|Review bots|Deploys):(.*)", re.DOTALL)
QUOTE = r'"(?=.*[^\s"])[^\x00-\x1f\x7f]+"'
DAY = r"(?P<day>[0-9]{4}-[0-9]{2}-[0-9]{2})"
WORD = re.compile(r'[^",]*[^",\s][^",]*, ' + DAY + ", " + QUOTE)
TASK_WORD = re.compile("- Word: " + DAY + r' (?P<where>\S+) (?P<acts>[^:"]+): ' + QUOTE)
LOGIN = r"[A-Za-z0-9._-]+(?:\[bot\])?"

TEMPLATE = """Save this as .kumite/remote.md in the main checkout, with each <...> filled in.
Acts: %s.

Remote: %s
Word: <who>, <YYYY-MM-DD>, "<the user's words>"
Allowed: <act>[, <act>...]
Branch prefix: <text>

Two more fields; take a line out if you do not use it.
Review bots: <login>[, <login>...]
Deploys: <none, or job[, job...]>

The line for the ignore file (.gitignore, or .git/info/exclude):
.kumite/"""


def git(folder, *args, stdin="", refusal=None):
    """The output of one git command; None if it failed with an error text that `refusal` matches. Any other error text
    is a failure too. The text is never shown: it can hold an address with a password."""
    env = dict(os.environ, LC_ALL="C", GIT_NO_LAZY_FETCH="1")
    try:
        done = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", folder] + list(args), env=env, timeout=30,
                              input=os.fsencode(stdin), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise Unreadable("git", type(exc).__name__)
    said = os.fsdecode(done.stderr)
    if done.returncode and refusal is not None and re.fullmatch(refusal, said, re.DOTALL):
        return None
    if done.returncode or said.strip():
        raise Unreadable(folder, "git %s failed (exit %d)" % (" ".join(args[:2]), done.returncode))
    return os.fsdecode(done.stdout)


def git_line(folder, *args, **kwargs):
    out = git(folder, *args, **kwargs)
    if out is not None and (out[-1:] != "\n" or not out[:-1] or "\n" in out[:-1]):
        raise Unreadable(folder, "git %s has another form" % " ".join(args[:2]))
    return out and out[:-1]


def repository(match):
    return "%s/%s/%s" % (match["host"].lower(), match["owner"], match["repo"])


def recorded(text):
    match = RECORDED.fullmatch(text)
    return match and repository(match)


def real_day(text):
    try:
        return bool(date.fromisoformat(text))
    except ValueError:
        return False


def acts_in(text):
    """The acts of a list; None if a word in it is none of the five."""
    acts = [part.strip(" ") for part in text.split(",")]
    return acts if set(acts) <= set(ACTS) else None


def main_checkout(checkout):
    """The top folder of the main checkout that `checkout` belongs to; None if the repository has none."""
    def common(folder):
        return os.path.join(folder, git_line(folder, "rev-parse", "--git-common-dir"))
    top = git_line(checkout, "rev-parse", "--show-toplevel")
    try:
        if os.path.samefile(os.path.join(top, git_line(top, "rev-parse", "--git-dir")), common(top)):
            return top
        first = git(top, "worktree", "list", "--porcelain").split("\n")
        if first[1] == "bare":
            return None
        # for a submodule the list gives its git folder, and git knows the top folder from there
        main = git_line(first[0].partition(" ")[2], "rev-parse", "--show-toplevel")
        if not os.path.samefile(common(main), common(top)):
            raise Unreadable(checkout, "its main checkout is not found")
    except (OSError, ValueError, IndexError) as exc:
        raise Unreadable(checkout, exc)
    return main


class Ask:
    def __init__(self, args):
        self.args = args
        self.errors, self.reasons, self.notes = [], [], []
        self.repo = self.prefix = None      # what the word names

    def no(self, reason):
        self.reasons.append(reason)

    # -- the word --------------------------------------------------------------

    def permits(self, acts):
        args = self.args
        if not (acts if (args.act, args.scope) == ("read", "pr") else args.act in acts):
            self.no("the word does not name `%s`, only: %s" % (args.act, ", ".join(acts)))

    def standing(self):
        top = main_checkout(self.args.checkout)
        if top is None:
            return self.no("no standing word: the repository has no main checkout")
        path = top
        for name in STANDING:
            path = os.path.join(path, name)
            try:
                mode = os.lstat(path).st_mode
            except (FileNotFoundError, NotADirectoryError):
                return self.no("no standing word: %s is not there" % os.path.join(top, *STANDING))
            except (OSError, ValueError) as exc:
                raise Unreadable(path, exc)
            if stat.S_ISLNK(mode):
                return self.no("the standing word is refused: %s is a link" % path)
        if not stat.S_ISREG(mode):
            return self.no("the standing word is refused: %s is no regular file" % path)
        held = git(top, "--icase-pathspecs", "ls-files", "-z", "--", STANDING[0]).split("\0")
        if {"/".join(STANDING), STANDING[0]} & {name.lower() for name in held}:      # the folder alone: a submodule
            self.no("the standing word is refused: git tracks %s" % path)
        self.fields(path, read_text(path))

    def fields(self, path, text):
        found = {}
        for number, line in enumerate(text.split("\n"), 1):
            match = FIELD.fullmatch(line)
            if match:
                found.setdefault(match[1], []).append((number, match[2]))
        forms = {"Remote": recorded, "Allowed": acts_in, "Branch prefix": str,
                 "Word": lambda text: WORD.fullmatch(text) and real_day(WORD.fullmatch(text)["day"]),
                 "Review bots": re.compile(LOGIN + "(?:, *" + LOGIN + ")*").fullmatch,
                 "Deploys": re.compile(r"none|(?!none *,)[^,\s][^,]*(?:, *(?!none *(?:,|$))[^,\s][^,]*)*").fullmatch}
        good = {}
        for name, form in forms.items():
            lines = found.get(name, [])
            if not lines and name in ("Review bots", "Deploys"):
                continue
            value = lines[0][1].strip() if lines else ""
            if not lines:
                self.no("%s: no field `%s:`" % (path, name))
            elif len(lines) > 1:
                self.no("%s: the field `%s:` is there %d times" % (path, name, len(lines)))
            elif not value:
                self.no("%s: the field `%s:` is empty" % (path, name))
            elif re.search("<[^>]*>", value):
                self.no("%s: the field `%s:` still holds a <...> to fill in" % (path, name))
            elif lines[0][1][0] != " " or not form(value):
                self.no("%s: the field `%s:` has another form%s" % (
                    path, name, " or names an act that is none of the five" if name == "Allowed" else ""))
            else:
                good[name] = form(value)
                if name == "Word":
                    self.notes.append("standing word: %s:%d: Word: %s" % (path, lines[0][0], value))
        self.repo, self.prefix = good.get("Remote"), good.get("Branch prefix")
        if "Allowed" in good:
            self.permits(good["Allowed"])

    def task(self):
        path, wanted = self.args.task_log, None
        for number, line in enumerate(read_text(path).split("\n"), 1):
            if not line.startswith("- Word:"):
                continue
            line = line.rstrip(" \r")
            match = TASK_WORD.fullmatch(line)
            if not (match and real_day(match["day"]) and recorded(match["where"]) and acts_in(match["acts"])):
                raise Unreadable(path, "line %d is a `- Word:` line of another form, or names another act" % number)
            if number == self.args.word_line:
                wanted = match
        if wanted is None:
            raise Unreadable(path, "line %d is no `- Word:` line" % self.args.word_line)
        self.repo = recorded(wanted["where"])
        self.notes += ["task word: quoted by the lead", "%s:%d: %s" % (path, self.args.word_line, wanted[0])]
        self.permits(acts_in(wanted["acts"]))

    # -- the repository and the act --------------------------------------------

    def addresses(self):
        remote = self.args.remote
        if not re.fullmatch(r"[!-,.-~][!-~]*", remote):      # it stands in the command; no `-` in front
            return self.no("the name of the remote is not usable")
        for kind, option in (("fetch", ()), ("push", ("--push",))):
            out = git(self.args.checkout, "remote", "get-url", "--all", *option, "--", remote,
                      refusal="error: No such remote .*")
            if out is None:
                return self.no("there is no remote `%s`" % remote)
            for number, address in enumerate(out[:-1].split("\n"), 1):
                match = next(filter(None, (form.fullmatch(address) for form in ADDRESSES)), None)
                what = "%s address %d of `%s` " % (kind, number, remote)
                if PASSWORD.match(address):
                    self.no(what + "holds a password")
                elif not match:
                    self.no(what + "has a form that is not known here")
                elif self.repo and repository(match) != self.repo:
                    self.no(what + "is %s, the word is for %s" % (repository(match), self.repo))

    def environment(self):
        host, named = os.environ.get("GH_HOST", "").lower(), os.environ.get("GH_REPO", "")
        if not self.repo:
            return
        own = self.repo.split("/")[0]
        if host and host != own:
            self.no("GH_HOST is set to another host")
        if named and recorded(named if named.count("/") > 1 else (host or "github.com") + "/" + named) != self.repo:
            self.no("GH_REPO is set to another repository")

    def branch(self):
        name, folder = self.args.branch, self.args.checkout
        if not re.fullmatch("[ -~]*", name):
            self.no("the branch name is not printable ASCII")
        elif git(folder, "check-ref-format", "--branch", name,
                 refusal="fatal: .* is not a valid branch name\n") != name + "\n":
            self.no("`%s` is no valid branch name" % name)
        if self.prefix and not name.startswith(self.prefix):
            self.no("the branch does not begin with `%s`" % self.prefix)
        if name.lower() in DEFAULTS:
            self.no("`%s` is a name of a default branch" % name)

    def default_branch(self):
        base = "refs/remotes/%s/" % self.args.remote
        target = git_line(self.args.checkout, "symbolic-ref", "-q", base + "HEAD", refusal="")
        if target is None and not git(self.args.checkout, "for-each-ref", base + "HEAD"):
            self.notes.append("default branch: not read here, the caller must ask the remote")
        elif target is None or not target.startswith(base):
            raise Unreadable(base + "HEAD", "it names no branch of the remote")
        elif target[len(base):].lower() == self.args.branch.lower():
            self.no("`%s` is the default branch of the remote" % self.args.branch)

    def commit(self):
        sha, folder = self.args.sha, self.args.checkout
        if not re.fullmatch("[0-9a-f]{40}", sha):
            return self.no("the sha is not 40 digits (0-9, a-f)")
        if not git(folder, "--no-replace-objects", "cat-file", "--batch-check", stdin=sha + "\n").startswith(
                sha + " commit "):
            self.no("%s is no commit that the checkout has" % sha)
        # `git push` takes a ref of that name before the commit
        if git(folder, "for-each-ref", *("refs/" + kind + sha for kind in ("", "tags/", "heads/", "remotes/"))):
            self.no("a ref has the sha as its name, so the push could send another commit")

    def command(self):
        args = self.args
        if args.act == "push-branch":
            return ["git", "-c", "push.followTags=false", "push", "--no-follow-tags", "--no-recurse-submodules",
                    args.remote, "%s:refs/heads/%s" % (args.sha, args.branch)]
        if args.act == "update-own-pr-body":
            return ["gh", "pr", "edit", args.pr, "--repo", self.repo]
        return (["gh", "pr", "create", "--repo", self.repo, "--head", args.branch]
                + (["--draft"] if args.act == "open-draft-pr" else []))

    # -- the answer ------------------------------------------------------------

    def run(self):
        """The exit code and the lines; each step runs, since an error in a later one wins over a reason."""
        args = self.args
        steps = [self.located, self.standing if args.standing else self.task, self.addresses, self.environment]
        if args.act != "read":
            steps += [self.branch, self.default_branch]
        if args.act == "push-branch":
            steps.append(self.commit)
        for step in steps:
            try:
                step()
            except Unreadable as exc:
                self.errors.append(str(exc))
            except Exception as exc:
                self.errors.append("internal: %s in %s" % (type(exc).__name__, step.__name__))
        if self.errors or self.reasons:
            return 2 if self.errors else 1
        if args.act == "read":
            self.notes.append("allowed: read %s, scope %s" % (self.repo, args.scope))
            return 0
        if args.act == "push-branch":
            self.notes.append("before the push: ask the remote for its default branch, and whether it is a fork")
        self.notes.append("allowed, run in the checkout: " + shlex.join(self.command()))
        return 0

    def located(self):
        for name in ELSEWHERE:
            if name in os.environ:
                raise Unreadable(self.args.checkout, "%s is set, so git looks elsewhere" % name)


def number(text):
    if not re.fullmatch("[1-9][0-9]{0,17}", text):
        raise ValueError(text)
    return int(text)


def parse(argv):
    parser = Parser(prog="repo_word.py", allow_abbrev=False, add_help=False)
    commands = parser.add_subparsers(dest="command", required=True)
    ask = commands.add_parser("ask", allow_abbrev=False, add_help=False)
    ask.add_argument("--act", required=True, choices=ACTS + NEVER)
    ask.add_argument("--checkout", required=True)
    ask.add_argument("--scope", choices=("pr", "repo"))
    ask.add_argument("--branch")
    ask.add_argument("--sha")
    ask.add_argument("--pr", type=number)
    ask.add_argument("--remote", default="origin")
    word = ask.add_mutually_exclusive_group(required=True)
    word.add_argument("--standing", action="store_true")
    word.add_argument("--task-log")
    ask.add_argument("--word-line", type=number)
    text = commands.add_parser("text", allow_abbrev=False, add_help=False)
    text.add_argument("--remote", required=True)
    args = parser.parse_args(argv)
    if args.command == "text":
        if not recorded(args.remote):
            raise Usage("--remote is not <host>/<owner>/<repo>")
    elif args.act in ACTS:
        if not args.checkout:
            raise Usage("the checkout is empty")
        if args.standing != (args.word_line is None):
            raise Usage("--word-line goes with --task-log, and --task-log needs it")
        for name in NEEDS[args.act]:
            if getattr(args, name) is None:
                raise Usage("%s needs --%s" % (args.act, name))
        args.pr = args.pr and str(args.pr)
    return args


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "-h" in argv or "--help" in argv:
        return 0 if all([put(sys.stdout, line) for line in __doc__.strip().split("\n")]) else 2
    try:
        args = parse(argv)
    except Usage as exc:
        put(sys.stderr, one_line("usage error: %s" % exc))
        return 2
    if args.command == "text":
        text = TEMPLATE % (", ".join(ACTS), recorded(args.remote))
        return 0 if all([put(sys.stdout, line) for line in text.split("\n")]) else 2
    if args.act in NEVER:
        return 1 if put(sys.stderr, "never allowed: " + args.act) else 2
    ask = Ask(args)
    code = ask.run()
    lines = ([(sys.stderr, "error: " + line) for line in ask.errors]
             + [(sys.stderr, "not allowed: " + line) for line in ask.reasons]
             + [(sys.stdout, line) for line in ask.notes])
    written = [put(stream, one_line(line)) for stream, line in lines]
    return code if all(written) else 2


if __name__ == "__main__":
    # put() has flushed every line; a second flush at shutdown could change the exit code
    os._exit(main())
