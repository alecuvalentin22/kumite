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

--remote is the name of a remote, never an address; without it, `origin`. Run the printed
command in the checkout, as it is; to `gh pr create` add only --base, --title and --body-file,
to `gh pr edit` only --body-file.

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
# With one of these set, git looks at another repository, index, object store or part of the refs than those of the
# checkout, or `git config` (and no other git command) at another file.
ELSEWHERE = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
             "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_CONFIG")
REF_STORE = "GIT_REFERENCE_BACKEND"      # the same for the refs, in a newer git; an older one does not know it

# A `?`, a `#` or a bracket in front of the `@` can make another word than the one behind it the host.
USER = r"[^/@:?#\\\[\]\s]+@"
HOST = r"(?P<host>[A-Za-z0-9][A-Za-z0-9.-]*)"
PORT = r"(?P<port>:[1-9][0-9]{0,4})?"
PATH = r"(?P<owner>(?!\.\.?/)[A-Za-z0-9._-]+)/(?P<repo>(?!\.\.?$)[A-Za-z0-9._-]+?)"
RECORDED = re.compile(HOST + PORT + "/" + PATH + r"(?<!\.git)")
# Each known form of an address, with the port that is left out because the form has it anyway.
ADDRESSES = [(re.compile(start + PATH + r"(?:\.git)?"), usual) for start, usual in (
    ("https://(?:" + USER + ")?" + HOST + PORT + "/", ":443"), ("ssh://(?:" + USER + ")?" + HOST + PORT + "/", ":22"),
    (USER + HOST + ":", None))]
PASSWORD = re.compile(r"(?:[^/:]+://)?[^/]*:[^/]*@")
FIELD = re.compile(r"(Remote|Word|Allowed|Branch prefix|Review bots|Deploys):(.*)", re.DOTALL)
QUOTE = r'"(?=.*[^\s"])[^\x00-\x1f\x7f]+"'
DAY = r"(?P<day>[0-9]{4}-[0-9]{2}-[0-9]{2})"
WORD = re.compile(r'[^",]*[^",\s][^",]*, ' + DAY + ", " + QUOTE)
TASK_WORD = re.compile("- Word: " + DAY + r' (?P<where>\S+) (?P<acts>[^:"]+): ' + QUOTE)
LOGIN = r"[A-Za-z0-9._-]+(?:\[bot\])?"
JOB = r"(?!none$)\S(?:.*\S)?"
FIRST_TREE = re.compile(r"worktree ((?:[A-Za-z]:)?/[^\n]*)\n(?:(bare)|HEAD (?:[0-9a-f]{40}|[0-9a-f]{64}))\n(?:.*\n)?\n",
                        re.DOTALL)
REF = re.compile(r"[0-9a-f]{40,64} (?:commit|tag|tree|blob)\t\S+")
# What argparse says without the value that it was given: a value can be an address with a password.
SAID = re.compile(r"(?:argument [\w/-]+: )?(?:unrecognized arguments|invalid choice|invalid number value|"
                  r"ignored explicit argument|expected one argument|not allowed with argument [\w/-]+)|"
                  r"the following arguments are required: .*|one of the arguments .* is required")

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


def git(folder, *args, stdin="", refusals=None):
    """The output of one git command. `refusals` gives, for an exit code, the form of the error text with which git says
    no: then the answer is None. Any other exit code or error text is a failure. The text is never shown: it can hold
    an address with a password."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_TRACE")}     # writes a file
    env.update(LC_ALL="C", GIT_NO_LAZY_FETCH="1")
    try:
        done = subprocess.run(["git", "-c", "core.fsmonitor=false", "-C", folder] + list(args), env=env, timeout=30,
                              input=os.fsencode(stdin), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise Unreadable("git", type(exc).__name__)
    refusal = (refusals or {}).get(done.returncode)
    if refusal is not None and not done.stdout and re.fullmatch(refusal, os.fsdecode(done.stderr), re.DOTALL):
        return None
    if done.returncode or done.stderr:
        raise Unreadable(folder, "git %s failed (exit %d)" % (" ".join(args[:2]), done.returncode))
    return os.fsdecode(done.stdout)


def git_records(folder, end, *args, **kwargs):
    """The records of the output, each with `end` behind it; None if git said no."""
    out = git(folder, *args, **kwargs)
    if out and out[-1] != end:
        raise Unreadable(folder, "git %s has another form" % " ".join(args[:2]))
    return out[:-1].split(end) if out else None if out is None else []


def git_line(folder, *args, **kwargs):
    lines = git_records(folder, "\n", *args, **kwargs)
    if lines is not None and (len(lines) != 1 or not lines[0]):
        raise Unreadable(folder, "git %s has another form" % " ".join(args[:2]))
    return lines and lines[0]


def refs(folder, *patterns):
    lines = git_records(folder, "\n", "for-each-ref", *patterns)
    if not all(map(REF.fullmatch, lines)):
        raise Unreadable(folder, "git for-each-ref has another form")
    return lines


def without_secrets(line):
    """The line without what stands before an `@`, and without an address: a path or a name can be given as one."""
    return re.sub(r".*(?:@|://)\S*", "<not shown>", line, flags=re.DOTALL)


def repository(match, usual=None):
    port = match.groupdict().get("port") or ""
    return "%s%s/%s/%s" % (match["host"].lower(), "" if port == usual else port, match["owner"], match["repo"])


def recorded(text):
    match = RECORDED.fullmatch(text)
    return match and repository(match)


def real_day(text):
    try:
        return bool(date.fromisoformat(text))
    except ValueError:
        return False


def parts_of(text, form):
    """The parts of a list, with or without spaces around each comma; None if one has not the form."""
    parts = [part.strip(" ") for part in text.split(",")]
    return parts if all(re.fullmatch(form, part) for part in parts) else None


def acts_in(text):
    """The acts of a list; None if a word in it is none of the five."""
    return parts_of(text, "|".join(ACTS))


def main_checkout(checkout):
    """The top folder of the main checkout that `checkout` belongs to; None if the repository has none. It is the first
    worktree that git lists; for a submodule git lists its git folder, and knows the top folder from there."""
    def place(folder, name):
        return os.path.join(folder, git_line(folder, "rev-parse", name))
    common = place(checkout, "--git-common-dir")
    first = FIRST_TREE.fullmatch(git(checkout, "worktree", "list", "--porcelain"))
    if not first:
        raise Unreadable(checkout, "git worktree list has another form")
    if first[2]:
        return None
    try:
        is_main = os.path.samefile(place(checkout, "--git-dir"), common)
        main = git_line(checkout if is_main else first[1], "rev-parse", "--show-toplevel")
        # `core.worktree` can name a folder of another repository, which then answers for itself
        if not (os.path.samefile(place(main, "--git-common-dir"), common)
                and (os.path.samefile(first[1], main) or os.path.samefile(first[1], common))):
            raise Unreadable(checkout, "its main checkout is not found")
    except (OSError, ValueError) as exc:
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
        held = git_records(top, "\0", "--icase-pathspecs", "ls-files", "-z", "--", STANDING[0])
        if {"/".join(STANDING), STANDING[0]} & {name.lower() for name in held}:      # the folder alone: a submodule
            self.no("the standing word is refused: git tracks %s" % os.path.join(top, *STANDING))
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
        self.fields(path, read_text(path))

    def fields(self, path, text):
        found = {}
        for number, line in enumerate(text.split("\n"), 1):
            match = FIELD.fullmatch(line)
            if match:
                found.setdefault(match[1], []).append((number, match[2]))
        forms = {"Remote": recorded, "Allowed": acts_in, "Branch prefix": str,
                 "Word": lambda text: WORD.fullmatch(text) and real_day(WORD.fullmatch(text)["day"]),
                 "Review bots": lambda text: parts_of(text, LOGIN),
                 "Deploys": lambda text: text == "none" or parts_of(text, JOB)}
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
        remote, folder = self.args.remote, self.args.checkout
        keys = {entry.partition("\n")[0].lower() for entry in git_records(folder, "\0", "config", "-z", "--list")}
        if not re.fullmatch(r"[!-,.-~][!-~]*", remote):      # it stands in the command; no `-` in front
            return self.no("the name of the remote is not usable")
        if "remotes." + remote.lower() in keys:
            self.no("`%s` is also a group of remotes, and a push would go to each member" % remote)
        name = re.escape(remote)
        found = [(kind, git_records(folder, "\n", "remote", "get-url", "--all", *option, "--", remote, refusals={
            2: "error: No such remote '%s'\n" % name, 128: "fatal: No such remote '%s'\n" % name}))
            for kind, option in (("fetch", ()), ("push", ("--push",)))]
        if [] in (lines for _, lines in found):
            raise Unreadable(folder, "git remote get-url has another form")
        if None in (lines for _, lines in found):
            return self.no("there is no remote `%s`" % remote)
        for kind, lines in found:
            for number, address in enumerate(lines, 1):
                named = next((repository(form.fullmatch(address), usual) for form, usual in ADDRESSES
                              if form.fullmatch(address)), None)
                what = "%s address %d of `%s` " % (kind, number, remote)
                if PASSWORD.match(address):
                    self.no(what + "holds a password")
                elif not named:
                    self.no(what + "has a form that is not known here")
                elif self.repo and named != self.repo:
                    self.no(what + "is %s, the word is for %s" % (named, self.repo))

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
        # git may print a control character as another one
        said = "".join(re.escape(char) if " " <= char <= "~" else "." for char in name)
        same = git_line(folder, "check-ref-format", "--branch", name,
                        refusals={128: "fatal: '%s' is not a valid branch name\n" % said}) == name
        if not re.fullmatch("[ -~]*", name):
            self.no("the branch name is not printable ASCII")
        elif not same:
            self.no("the name of the branch is no valid branch name")
        if self.prefix and not name.startswith(self.prefix):
            self.no("the branch does not begin with `%s`" % self.prefix)
        if name.lower() in DEFAULTS:
            self.no("`%s` is a name of a default branch" % name)

    def default_branch(self):
        base = "refs/remotes/%s/" % self.args.remote
        target = git_line(self.args.checkout, "symbolic-ref", "-q", base + "HEAD", refusals={1: ""})
        if target is None and not refs(self.args.checkout, base + "HEAD"):
            self.notes.append("default branch: not read here, the caller must ask the remote")
        elif target is None or not target.startswith(base):
            raise Unreadable(base + "HEAD", "it names no branch of the remote")
        elif target[len(base):].lower() == self.args.branch.lower():
            self.no("`%s` is the default branch of the remote" % self.args.branch)

    def commit(self):
        sha, folder = self.args.sha, self.args.checkout
        if not re.fullmatch("[0-9a-f]{40}", sha):
            return self.no("the sha is not 40 digits (0-9, a-f)")
        kind = re.fullmatch(sha + r" (?:(commit|tag|tree|blob) [0-9]+|missing)", git_line(
            folder, "--no-replace-objects", "cat-file", "--batch-check", stdin=sha + "\n"))
        if not kind:
            raise Unreadable(folder, "git cat-file has another form")
        if kind[1] != "commit":
            self.no("%s is no commit that the checkout has" % sha)
        # `git push` takes a ref of that name before the commit
        if refs(folder, *("refs/" + kind + sha for kind in ("", "tags/", "heads/", "remotes/"))):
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
        for name in ELSEWHERE + (REF_STORE,):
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
    try:
        args = parser.parse_args(argv)
    except Usage as exc:
        said = SAID.match(str(exc))
        raise Usage(said[0] if said else "the arguments are not usable")
    if args.command == "text":
        if not recorded(args.remote):
            raise Usage("--remote is not <host>/<owner>/<repo>")
    elif args.act in ACTS:
        if not args.checkout:
            raise Usage("the checkout is empty")
        if re.search("[:@]", args.remote):
            raise Usage("--remote is the name of a remote, without `:` and `@`")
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
    lines = ([(sys.stderr, "error: " + without_secrets(line)) for line in ask.errors]
             + [(sys.stderr, "not allowed: " + without_secrets(line)) for line in ask.reasons]
             + [(sys.stdout, line) for line in ask.notes])
    written = [put(stream, one_line(line)) for stream, line in lines]
    return code if all(written) else 2


if __name__ == "__main__":
    # put() has flushed every line; a second flush at shutdown could change the exit code
    os._exit(main())
