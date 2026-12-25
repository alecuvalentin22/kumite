#!/usr/bin/env python3
"""Send one call to Agora, or print the progress note of a focus folder.

  agora_call.py --url <base> [--charter <file>] <operation> [--json <text> | --json-file <path>]
  agora_call.py note --focus <folder>

A call is one POST to <base>/api/v1/agora/<operation>. Its body is one JSON object, {} when none is
given. The operations are those of `oversee.md`, without `agora_` in front:
  session_start, session_heartbeat, session_end, post, reply, handover_respond, threads,
  thread_get, thread_state

The base is a scheme, a host and a port, with no path and no user name. http on the literal address
127.0.0.1 or [::1] needs no more; its charter is not read. Any other base, `localhost` too, needs
--charter: a file with one `Agora:` line, which must have this form, each name one word:
  Agora: <base>, <project>, <main-session participant>, <owner>, approved <YYYY-MM-DD> <base>
Both places must hold the base as given to --url (one `/` at its end does not count). One pair of
backticks around a whole field does not count; any other backtick is no approval. The mark is the
owner's to write. No redirect is followed, no proxy is used, and a call ends after 30 seconds.

The token comes only from the environment variable AGORA_TOKEN: 8 or more printable ASCII
characters with no space. It is never printed: an answer that holds it is not shown at all, and in
a message of this tool `[token]` stands for it. A token that the server changed (cut, encoded) is
not recognised. A call whose JSON holds the token is not sent.

A call prints the JSON answer on one line, with control and non-ASCII characters escaped.
There is never a second try. An answer counts only if it is proven whole: a first line `HTTP/1.1 `,
three digits, then its end or a space and the reason; exactly one Content-Length in plain digits, a
body of just that length up to the end of the connection, no Transfer-Encoding, no Content-Range.
Exit codes of a call:
  0  Agora answered 200; no other status is a success
  1  Agora refused (4xx or 5xx): the answer is on stdout, its status on stderr
  2  a usage error, a URL or charter that is not allowed, or no usable token; nothing was sent
  3  Agora was not reached, or the answer is late, not proven whole, of another status (201, 204),
     no JSON, holds the token, or could not be printed. A write may have arrived: read the state in Agora
     before you send it again

`note` sends nothing and needs no token. It prints the active units of units.md (running, review,
dispatching, orphaned), the present step of next.md, and the short cost line if there are cost records.
next.md must look like examples/focus/next.md. The last log entry, the line count and the sha256 of
log.md stand in its one facts section, `Written against:`. A second last log entry, number of lines or
sha256 anywhere in the file, of anything, is refused; only the sha256 of charter.md may stand on its
own line. The step is the text between the first empty line after the `Running agents` line and the
next one: one step, no list item or heading, at most 500 characters. It must not begin with one or
two words and a colon, as `Intent:` or `Open decisions:`. units.md must hold one table with each column
name once. A state that only begins as an active one (`running:`) is refused: oversee_check.py skips it.
Exit codes of `note`: 0 printed; 2 a usage error, or a stdout that takes no text; 1 refused, with the
reason: a file cannot be read, is unclear or changed during the read, or next.md is old: write it anew.
--help goes alone, and each option is given once.
"""
import argparse
import decimal
import http.client
import json
import os
import re
import sys
import threading
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
_KEEP = sys.dont_write_bytecode
sys.dont_write_bytecode = True      # the tool writes nothing
import cost_table  # noqa: E402
import focus_doctor  # noqa: E402
from focus_check import LAST_ENTRY, Unreadable, read_text  # noqa: E402
from lead_handover import Log  # noqa: E402
from oversee_check import ACTIVE_EXACT, ACTIVE_PLAIN, AGORA_LINE, count_active, split_row  # noqa: E402
from run_usage import Parser, Usage, no_constant, no_duplicates, put  # noqa: E402
sys.dont_write_bytecode = _KEEP

OPERATIONS = ("session_start", "session_heartbeat", "session_end", "post", "reply", "handover_respond",
              "threads", "thread_get", "thread_state")
LIMIT, STEP_MAX = 30, 500          # seconds for a whole call, characters of a step
BASE = re.compile(r"(https?)://([A-Za-z0-9.-]+|\[[0-9A-Fa-f:.]+\])(?::([1-9][0-9]{0,4}))?")
MARKED = re.compile(r"\s*[-*]?\s*Agora:\s*([^\s,`]+),(?:\s*[^\s,;`]+,){2}\s*[^\s,;`]+,"
                    r"\s*approved ([0-9]{4}-[0-9]{2}-[0-9]{2}) ([^\s,;`]+)\s*")
TICKED = re.compile(r"(Agora:|,)\s*`(?!\s)([^`,]+)(?<!\s)`\s*(?=,|$)")       # around a whole field
TOKEN = re.compile(r"[!-~]{8,}")
AGENTS = re.compile(r"Running agents\b", re.I)
NOT_A_STEP = re.compile(r"\s*(?:[-*]\s|#|<|none\.?\s*$)", re.I)
LABEL = re.compile(r"[\W_]*(?:\d+[.)]\s+)?[^\s:]+(?:\s+[^\s:]+)?\s*:")
STATUS = re.compile(rb"HTTP/1\.1 ([0-9]{3})(?: [\t -~\x80-\xff]*)?\r\n")      # http.client takes more
CHARTER_SHA = re.compile(r"\s*(?:[-+]\s+)?charter\.md:?\s+sha256:?\s+[0-9a-f]{64}\s*", re.I)
ONCE = (re.compile(r"last[\W_]*log[\W_]*entr", re.I), re.compile(r"[0-9a-f]{64}", re.I),   # a fact, wherever it stands
        re.compile(r"[0-9]\s*lines?\b|\bline(?:s|\s+count)\b[\s:=]*[0-9]", re.I))
MAY_HAVE_ARRIVED = "no second try was made. A write may have arrived: read the state in Agora before you send it again"


class Lost(Exception):
    """No usable answer: exit 3. The text holds nothing that the server sent."""


class Refused(Exception):
    """No note: exit 1."""


def forms(token):
    """The token as it is and as the texts of errors write it, each also as JSON writes that; the longest first."""
    back = token.replace("\\", "\\\\")
    texts = {token, back, back.replace("'", "\\'")}
    return sorted(texts | {json.dumps(text)[1:-1] for text in texts}, key=len, reverse=True)


def say(stream, text):
    """Write one line of this tool, never with the token in it."""
    for form in filter(None, forms(os.environ.get("AGORA_TOKEN", ""))):
        text = text.replace(form, "[token]")
    return put(stream, text)


def check_base(url, charter):
    """(scheme, host, port) of a base that may be called. The reasons never show the URL: it may hold a secret."""
    base = url[:-1] if url.endswith("/") else url
    found = BASE.fullmatch(base)
    if not found or int(found.group(3) or 1) > 65535:
        raise Usage("--url must be http(s)://<host>[:<port>], with no user name and no path")
    scheme, host, port = found.groups()
    if scheme != "http" or host not in ("127.0.0.1", "[::1]"):
        if charter is None:
            raise Usage("--url is not http on 127.0.0.1 or [::1]: it needs --charter with the owner's mark")
        check_mark(base, charter)
    # always a port: without one http.client takes the end of an IPv6 address for it
    return scheme, host.strip("[]"), int(port) if port else 443 if scheme == "https" else 80


def check_mark(base, charter):
    lines = [line for line in read_text(charter).splitlines() if AGORA_LINE.match(line)]
    if len(lines) != 1:
        raise Usage("the charter has %d `Agora:` lines, not one" % len(lines))
    found = MARKED.fullmatch(TICKED.sub(r"\1 \2", lines[0]))
    if not found:
        raise Usage("the charter's `Agora:` line has no mark `approved <date> <endpoint>` in the form of --help")
    try:
        datetime.strptime(found.group(2), "%Y-%m-%d")
    except ValueError:
        raise Usage("the mark on the charter's `Agora:` line has no real date")
    for what, given in (("line", found.group(1)), ("mark", found.group(3))):
        if (given[:-1] if given.endswith("/") else given) != base:
            raise Usage("the charter's `Agora:` %s names another endpoint than --url" % what)


def body_of(args, token):
    text = read_text(args.json_file) if args.json_file is not None else "{}" if args.json is None else args.json
    try:
        body = json.loads(text, parse_constant=no_constant, object_pairs_hook=no_duplicates)
        sent = json.dumps(body, allow_nan=False)
    except (ValueError, RecursionError):
        raise Usage("the JSON cannot be read, or a key appears twice")
    if not isinstance(body, dict):
        raise Usage("the JSON is not an object")
    if any(form in sent for form in forms(token)):
        raise Usage("the JSON holds the token")
    return sent.encode("ascii")


def ask(target, operation, body, token):
    """(status, bytes) of the one answer, read as it came. No proxy is used and no redirect followed."""
    scheme, host, port = target
    kind = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
    connection = kind(host, port, timeout=LIMIT)
    try:
        connection.request("POST", "/api/v1/agora/" + operation, body=body, headers={
            "Content-Type": "application/json", "Accept": "application/json", "Connection": "close",
            "Authorization": "Bearer " + token})
        with connection.sock.makefile("rb") as stream:
            found = STATUS.fullmatch(stream.readline(65537))
            if not found:
                raise Lost("the answer does not begin with `HTTP/1.1`, a space and a status of three digits")
            status, head = int(found.group(1)), http.client.parse_headers(stream)
            data = stream.read()       # to the end of the connection
        if 300 <= status < 400:
            raise Lost("status %d, a redirect: it is not followed" % status)
        lengths = head.get_all("Content-Length", [])
        # a header line that cannot be read ends the headers for the parser: the rest is its payload
        if (status != 200 and status // 100 not in (4, 5) or head.defects or head.get_payload()
                or "Content-Range" in head or "Transfer-Encoding" in head
                or len(lengths) != 1 or not re.fullmatch("[0-9]+", lengths[0]) or len(data) != int(lengths[0])):
            raise Lost("status %d, but status, headers and length do not prove a whole answer" % status)
        return status, data
    finally:
        connection.close()


def in_time(*call):
    """`ask` in a thread: a server that sends a byte now and then never meets the time limit of a socket."""
    box = []

    def work():
        try:
            box.append(ask(*call))
        except Exception as err:       # by its type only: its text can hold what the server sent
            box.append(err if isinstance(err, Lost) else Lost("no whole answer from Agora (%s)" % type(err).__name__))

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(LIMIT)
    if not box:
        raise Lost("no whole answer from Agora in %s seconds" % LIMIT)
    if isinstance(box[0], Lost):
        raise box[0]
    return box[0]


def call(args):
    token = os.environ.get("AGORA_TOKEN", "")
    if not TOKEN.fullmatch(token):
        raise Usage("AGORA_TOKEN is not set, or not 8 or more printable ASCII characters with no space")
    target = check_base(args.url, args.charter)
    status, data = in_time(target, args.operation, body_of(args, token), token)
    held = "status %d, but the answer held the token: it is not shown" % status
    if any(form.encode("ascii") in data for form in forms(token)):
        raise Lost(held)
    try:
        answer = json.loads(data.decode("utf-8"), parse_constant=no_constant, object_pairs_hook=no_duplicates)
        if not isinstance(answer, (dict, list)):
            raise ValueError("a bare value may be a cut one")
        line = json.dumps(answer, allow_nan=False)
    except (ValueError, RecursionError):
        raise Lost("status %d, but the answer is no JSON, was cut, or has a key twice" % status)
    if any(form in line for form in forms(token)):
        raise Lost(held)
    if not put(sys.stdout, line):
        raise Lost("status %d, but the answer could not be printed" % status)
    if status == 200:
        return 0
    say(sys.stderr, "agora_call: Agora refused: status %d%s"
        % (status, "; " + MAY_HAVE_ARRIVED if status >= 500 else ""))
    return 1


def check_facts(text, log):
    """next.md must be written against log.md as it is now."""
    lines = re.sub("[`*_]", "", text).splitlines()
    whole = "\n".join(line for line in lines if not CHARTER_SHA.fullmatch(line))
    once = [[line for line in lines if focus_doctor.FACTS.match(line) or re.search("written against", line, re.I)],
            LAST_ENTRY.findall(text)] + [fact.findall(whole) for fact in ONCE]
    facts = focus_doctor.log_facts(text)
    # two line counts in place of the entry: the doctor finds no facts then, if it reads that line at all
    probe = focus_doctor.log_facts(LAST_ENTRY.sub("last log.md 1 lines, 2 lines", text))
    if facts is None or probe is not None or any(len(found) != 1 for found in once):
        raise Refused("the facts of next.md cannot be read: each must stand once in the whole file, in one section")
    if not log.entries:
        raise Refused("log.md has no entry that can be read, in the form of examples/focus/log.md")
    if (int(once[1][0]),) + facts != (log.entries[-1].number, log.total, log.sha(log.total)):
        raise Refused("next.md is old: its last log entry, line count or sha256 is not that of log.md now")


def present_step(text):
    lines = text.splitlines()
    heads = [k for k, line in enumerate(lines) if AGENTS.match(line)]
    if len(heads) != 1:
        raise Refused("next.md has %d `Running agents` lines, not one" % len(heads))
    parts = re.split(r"\n(?:[ \t]*\n)+", "\n".join(lines[heads[0]:]).rstrip() + "\n\n")
    step = parts[1] if len(parts) > 1 else ""
    if not step.strip() or NOT_A_STEP.match(step):
        raise Refused("next.md has no clear step after its list of running agents and an empty line")
    step = " ".join(step.split())
    if len(step) > STEP_MAX:
        raise Refused("the step in next.md is over %d characters: write one step there" % STEP_MAX)
    if LABEL.match(step):
        raise Refused("the step in next.md begins with a label, as `Intent:`: it may be no step")
    return step


def active_units(text):
    lines = text.splitlines()
    heads = [line for before, line in zip([""] + lines, lines)
             if line.strip().startswith("|") and not before.strip().startswith("|")]
    names = [name.strip("`*_ ").lower() for name in split_row("".join(heads))]
    if len(heads) != 1 or len(set(names)) != len(names):
        raise Refused("units.md has not one table, or its table has a column name twice")
    found = []
    for unit in focus_doctor.read_units(text):
        state = unit.state if unit.state in ACTIVE_EXACT else next(
            (s for s in ACTIVE_PLAIN if re.match(s + r"(?![\w-])", unit.state)), None)
        if state and not unit.id:
            raise Refused("units.md has an active unit with no clear name")
        if state:
            found.append("%s (%s)" % (unit.id, state))
    if count_active(text) != len(found):       # `running:` is no running unit for the portfolio
        raise Refused("units.md has a state that begins as an active one, but oversee_check.py does not count it")
    return ", ".join(found) or "none"


def note(focus):
    def sources():
        return [read_text(os.path.join(focus, name)) for name in ("next.md", "log.md", "units.md")]

    try:
        text, log, units = before = sources()
        check_facts(text, Log(log))
        lines = ["Running units: " + active_units(units), "Step: " + present_step(text)]
        with decimal.localcontext() as ctx:
            ctx.prec = decimal.MAX_PREC        # exact sums, as in cost_table.main
            records = cost_table.read_records(cost_table.cost_files(focus))
            lines += [cost_table.short_line(records)] if records else []
        if sources() != before:
            raise Refused("next.md, log.md or units.md changed during the read")
    except (Unreadable, cost_table.Usage, cost_table.BadRecord) as err:
        raise Refused(str(err))
    except Exception as err:
        raise err if isinstance(err, Refused) else Refused("internal: %s" % type(err).__name__)
    return 0 if all([say(sys.stdout, line) for line in lines]) else 2


def parse(argv):
    if "-h" in argv or "--help" in argv:
        raise Usage("--help goes alone")
    parser = Parser(prog="agora_call.py", allow_abbrev=False, add_help=False)
    parser.add_argument("operation")
    for option in ("--url", "--charter", "--json", "--json-file", "--focus"):
        parser.add_argument(option, action="append")
    args, more = parser.parse_known_args(argv)
    if more or args.operation not in OPERATIONS + ("note",):      # not shown: it may be a secret
        raise Usage("an unknown argument or operation; see --help")
    for name, given in vars(args).items():
        if isinstance(given, list) and len(given) > 1:
            raise Usage("an option is given twice")
        setattr(args, name, given[0] if isinstance(given, list) else given)
    others = (args.url, args.charter, args.json, args.json_file)
    if args.operation == "note" and (not args.focus or others != (None,) * 4):
        raise Usage("note needs --focus and takes nothing else")
    if args.operation != "note" and (not args.url or args.focus is not None or None not in others[2:]):
        raise Usage("a call needs --url, takes no --focus, and takes one of --json and --json-file")
    return args


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if argv in (["-h"], ["--help"]):
            return 0 if all([put(sys.stdout, line) for line in __doc__.strip().split("\n")]) else 2
        args = parse(argv)
        return note(args.focus) if args.operation == "note" else call(args)
    except (Usage, Unreadable) as err:
        code, reason = 2, str(err)
    except Refused as err:
        code, reason = 1, "no note: %s" % err
    except Lost as err:
        code, reason = 3, "%s; %s" % (err, MAY_HAVE_ARRIVED)
    except Exception as err:               # no traceback: it could show a value
        code, reason = 3, "internal: %s; %s" % (type(err).__name__, MAY_HAVE_ARRIVED)
    say(sys.stderr, "agora_call: " + reason)
    return code


if __name__ == "__main__":
    # put() has flushed every line; a second flush at shutdown could change the exit code
    os._exit(main())
