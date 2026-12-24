#!/usr/bin/env python3
"""Save the final message of one agent run word for word (standard library only, no network).

Usage: save_answer.py --from <file> --kind text|claude-json|transcript --to <new file>
                      [--exit-file <file>] [--head <worktree>]

Kinds: text, the whole file is the message (`codex exec -o`); it needs --exit-file.
claude-json, the object that `claude -p --output-format json` prints.
transcript, the JSON lines of one Claude Code agent. The endings known are those of Claude
Code 2.1.337: one text block with `end_turn`, or one SubagentHandback call with its result.
--exit-file holds only the exit status of the run: digits and a line feed.
--head, for an implementer's report: the one `Head:` line must name the HEAD of the worktree,
and the one `Commits:` line `none` or a list of shas that are the HEAD or its ancestors.

The target is new, mode 0600, holds the message byte for byte, and is read back. A save
prints `saved <n> bytes sha256 <hex> <target>`. The message is never printed.

Exit codes: 0 saved, no finding. 1 an empty message, a failed or cut run (nothing is saved),
or a finding of --head (the message is saved). 2 anything else: a usage error, an existing
target, a file that cannot be read, an unknown shape or completion, git or a write that
fails. 2 wins over 1. On an error do not count the message as saved.
The target may be there after exit 2: git or a printed line failed, or it cannot be removed.

Not shown: whether the answer is right, and whether the file is the answer of the agent
that was asked. The tool masks no word.
"""
import contextlib
import hashlib
import json
import os
import re
import stat
import subprocess
import sys

_KEEP = sys.dont_write_bytecode
sys.dont_write_bytecode = True      # the tool writes only its target
_TOOLS = os.path.dirname(os.path.realpath(__file__))
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)
from run_usage import Parser, Untrusted, Usage, at_once, no_constant, no_duplicates, put, read_lines  # noqa: E402
sys.dont_write_bytecode = _KEEP

HANDBACK = "SubagentHandback"
BLOCKS = ("text", "thinking", "redacted_thinking", "tool_use")      # any other one may be a call too
STATUS = re.compile(rb"(0|[1-9][0-9]*)\n")
FIELD = r"[ \t]*[-*]?[ \t]*[`*]*%s[`*]*:(.*)"
FULL_SHA = re.compile(r"[0-9a-f]{40}")
SHA = re.compile(r"[0-9a-fA-F]{7,40}")


class Failed(Exception):
    """An empty message, or a run that failed or was cut: exit 1."""


# ------------------------------------------------------------------- reading

def read_file(path):
    try:
        with open(path, "rb", opener=at_once) as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise Untrusted("%s: not a regular file" % path)
            return handle.read()
    except (OSError, ValueError) as err:
        raise Untrusted("%s: cannot read the file (%s)" % (path, type(err).__name__))


def finished(path):
    """True or False: the run ended with 0 or with another number."""
    match = STATUS.fullmatch(read_file(path))
    if not match:
        raise Untrusted("%s: not an exit status (digits and a line feed)" % path)
    return match.group(1) == b"0"


# --------------------------------------------------------------------- kinds

def from_text(path):
    try:
        return read_file(path).decode("utf-8")
    except UnicodeDecodeError:
        raise Untrusted("%s: not UTF-8" % path)


def from_claude_json(path):
    try:
        item = json.loads(from_text(path), parse_constant=no_constant, object_pairs_hook=no_duplicates)
    except (ValueError, RecursionError):
        item = None
    if not isinstance(item, dict):
        raise Untrusted("the file is not one JSON object, or a key appears twice")
    if item.get("type") != "result":
        raise Untrusted("the object is not of type result")
    if "is_error" not in item or "subtype" not in item:
        raise Untrusted("is_error or subtype is missing")
    if item["is_error"] is not False or item["subtype"] != "success":
        raise Failed("is_error and subtype show a failed run")
    return item.get("result")


def from_transcript(path):
    records = read_lines(path)
    answers = []                               # (line number, message)
    for line, item in records:
        if item.get("type") == "assistant":
            message = item.get("message")
            if not isinstance(message, dict) or not isinstance(message.get("id"), str):
                raise Untrusted("an answer has no message or no id", line)
            answers.append((line, message))
    last = [(line, message) for line, message in answers if message["id"] == answers[-1][1]["id"]]
    blocks = []                                # (line number, block) of the last answer
    for line, message in last:
        content = message.get("content")
        if not isinstance(content, list) or not all(isinstance(block, dict) for block in content):
            raise Untrusted("the content of the last answer is not a list of blocks", line)
        if not all(block.get("type") in BLOCKS for block in content):
            raise Untrusted("the last answer has a block of an unknown type", line)
        blocks.extend((line, block) for block in content)
    # a line written before the end of its message has no reason yet
    reasons = [message["stop_reason"] for _, message in last if message.get("stop_reason") is not None]
    if reasons and all(reason == "max_tokens" for reason in reasons):
        raise Failed("the run was cut (max_tokens)")
    calls = [(line, block) for line, block in blocks if block.get("type") == "tool_use"]
    if calls and all(reason == "tool_use" for reason in reasons):
        return handed_back(records, calls)
    if calls or not reasons or any(reason != "end_turn" for reason in reasons):
        raise Untrusted("there is no last answer that stopped with end_turn or a hand-back")
    texts = [block.get("text") for _, block in blocks if block.get("type") == "text"]
    if len(texts) != 1:
        raise Untrusted("the last answer has %d text blocks, not one" % len(texts))
    return texts[0]


def handed_back(records, calls):
    line, call = calls[0]
    if len(calls) != 1 or call.get("name") != HANDBACK:
        raise Untrusted("the last answer has a tool call that is not one %s alone" % HANDBACK, line)
    if not isinstance(call.get("id"), str) or not isinstance(call.get("input"), dict):
        raise Untrusted("the %s call has no usable id or input" % HANDBACK, line)
    results = []
    for number, item in records:
        message = item.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if number > line and item.get("type") == "user" and isinstance(content, list):
            results += [block.get("is_error") for block in content if isinstance(block, dict)
                        and block.get("type") == "tool_result" and block.get("tool_use_id") == call["id"]]
    if not results or any(results):
        raise Untrusted("the %s call has no result, or one with an error" % HANDBACK, line)
    return call["input"].get("message")


KINDS = {"text": from_text, "claude-json": from_claude_json, "transcript": from_transcript}


# -------------------------------------------------------------------- saving

def check_free(target):
    """Before the run is judged: an existing target is exit 2, also after a failed run."""
    try:
        os.lstat(target)
    except FileNotFoundError:
        return
    except (OSError, ValueError) as err:
        raise Untrusted("%s: cannot look at the target (%s)" % (target, type(err).__name__))
    raise Untrusted("%s: the target exists" % target)


def save(target, data):
    handle = made = None
    try:
        handle = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)     # O_EXCL follows no link
        made = os.fstat(handle)
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        if read_file(target) != data:
            raise Untrusted("%s: the read-back differs" % target)
    except BaseException as err:
        if handle is not None:
            with contextlib.suppress(OSError):         # the stream has closed it, if there was one
                os.close(handle)
            remove(target, made)
        if isinstance(err, OSError):
            raise Untrusted("%s: cannot %s the target (%s)" % (target, "create" if handle is None else "write",
                                                               type(err).__name__))
        raise


def remove(target, made):
    """Remove the file that this run made; another one in its place stays. `made` is None when
    the look at the new file failed: then nothing has run since O_EXCL made it."""
    try:
        if made is None or os.path.samestat(os.lstat(target), made):
            os.unlink(target)
    except OSError as err:
        raise Untrusted("%s: not saved, and the file could not be removed (%s)" % (target, type(err).__name__))


# -------------------------------------------------------------------- --head

def git(folder, *args, codes=(0,)):
    """(exit code, output) of one git command that only reads. Anything on stderr counts as a failure."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env.update(LC_ALL="C", GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1")      # no network
    try:
        done = subprocess.run(["git", "-C", folder] + list(args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=10, env=env)
    except (OSError, ValueError, subprocess.SubprocessError) as err:
        raise Untrusted("%s: git did not run (%s)" % (folder, type(err).__name__))
    if done.returncode not in codes or done.stderr:
        raise Untrusted("%s: git %s failed (exit %d)" % (folder, args[0], done.returncode))
    return done.returncode, os.fsdecode(done.stdout)


def check_worktree(folder):
    """A folder below the top of a worktree may be what is left of another one."""
    top = git(folder, "rev-parse", "--show-toplevel")[1]
    try:
        same = os.path.samefile(folder, top[:-1])
    except OSError as err:
        raise Untrusted("%s: cannot compare the folder (%s)" % (folder, type(err).__name__))
    if not same:
        raise Untrusted("%s: not the top of a worktree" % folder)


def head_of(folder):
    check_worktree(folder)
    head = git(folder, "rev-parse", "--verify", "HEAD^{commit}")[1].strip()
    if not FULL_SHA.fullmatch(head):
        raise Untrusted("%s: the HEAD is no sha of 40 digits" % folder)
    return head


def words(value):
    """The words of a field's value: every white space, comma, semicolon, backquote and asterisk separates."""
    value = value.replace("`", " ").replace("*", " ").strip()
    if value.endswith("."):
        value = value[:-1]
    return value.replace(",", " ").replace(";", " ").split()


def findings(text, folder):
    """One line for each thing that the report names wrongly; no text of the message but shas."""
    head, found, values = head_of(folder), [], {}
    for name in ("Head", "Commits"):
        lines = [match.group(1) for match in (re.match(FIELD % name, line) for line in text.split("\n")) if match]
        if len(lines) == 1:
            values[name] = words(lines[0])
        else:
            found.append("%s: %d such lines, not one" % (name, len(lines)))
    value = " ".join(values.get("Head", [head]))
    if value.lower() != head:                  # git reads a sha in capitals too
        found.append("Head: %s is not the HEAD %s" % (value if SHA.fullmatch(value) else "a value that is no sha", head))
    tokens = values.get("Commits", ["none"])
    if tokens == ["none"]:
        return found
    if not tokens or not all(SHA.fullmatch(token) for token in tokens):
        found.append("Commits: the value is not `none` or a list of shas of 7 to 40 digits")
    for token in filter(SHA.fullmatch, tokens):
        # --disambiguate looks at objects only: a branch may have the name of a sha
        objects = git(folder, "rev-parse", "--disambiguate=" + token)[1].split()
        commits = [name for name in objects if git(folder, "cat-file", "-t", name)[1].strip() == "commit"]
        if not objects:
            found.append("Commits: %s names no object" % token)
        elif len(commits) != 1:
            found.append("Commits: %s names %d commits, not one" % (token, len(commits)))
        elif git(folder, "merge-base", "--is-ancestor", commits[0], head, codes=(0, 1))[0]:
            found.append("Commits: %s is not the HEAD %s or an ancestor of it" % (token, head))
    return found


# ---------------------------------------------------------------------- main

def parse(argv):
    parser = Parser(prog="save_answer.py", allow_abbrev=False, add_help=False)
    parser.add_argument("--from", required=True, dest="source")
    parser.add_argument("--kind", required=True, choices=sorted(KINDS))
    parser.add_argument("--to", required=True)
    parser.add_argument("--exit-file")
    parser.add_argument("--head")
    args = parser.parse_args(argv)
    if args.kind == "text" and args.exit_file is None:
        raise Usage("--kind text needs --exit-file")
    return args


def message_of(args):
    """(text, bytes) of the message. Every reason for exit 2 is looked for before one for exit 1."""
    check_free(args.to)
    good = args.exit_file is None or finished(args.exit_file)
    text = KINDS[args.kind](args.source)
    if not isinstance(text, str):
        raise Untrusted("the message is not a string")
    try:
        data = text.encode("utf-8")
    except UnicodeEncodeError:
        raise Untrusted("the message cannot be written as UTF-8")
    if not good:
        raise Failed("the exit status shows a failed run")
    if not text.strip():
        raise Failed("the message is empty")
    return text, data


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    unwritten = "a line could not be written"
    try:
        if "-h" in argv or "--help" in argv:
            if all([put(sys.stdout, line) for line in __doc__.strip().split("\n")]):
                return 0
            raise Untrusted(unwritten)
        args = parse(argv)
        try:
            text, data = message_of(args)
        except Failed:
            if args.head is not None:
                check_worktree(args.head)      # a folder that is no worktree is exit 2, which wins over 1
            raise
        save(args.to, data)
        written = put(sys.stdout, "saved %d bytes sha256 %s %s" % (len(data), hashlib.sha256(data).hexdigest(), args.to))
        found = [] if args.head is None else findings(text, args.head)
        for line in found:
            written = put(sys.stderr, "finding: %s" % line) and written
        if not written:
            raise Untrusted(unwritten)
        return 1 if found else 0
    except Failed as err:
        return 1 if put(sys.stderr, "not saved: %s" % err) else 2
    except Usage as err:
        reason = "usage error: %s" % err
    except Untrusted as err:
        reason = err.reason if err.line is None else "%s:%d: %s" % (args.source, err.line, err.reason)
    except Exception as err:                   # fail closed: no traceback, no text of the message
        reason = "internal: %s" % type(err).__name__
    put(sys.stderr, "error: %s" % reason)
    return 2


if __name__ == "__main__":
    # put() has flushed every line; a second flush at shutdown could change the exit code
    os._exit(main())
