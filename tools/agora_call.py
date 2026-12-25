#!/usr/bin/env python3
"""Send one call to Agora, or print the progress note of a focus folder.

  agora_call.py --url <base> [--charter <file>] <operation> [--json <text> | --json-file <path>]
  agora_call.py note --focus <folder>

Standard library only, Python 3.9, no shell. A call is one POST to <base>/api/v1/agora/<operation>.
Its body is one JSON object, {} when none is given. The operations are those of `oversee.md`,
without `agora_` in front:
  session_start, session_heartbeat, session_end, post, reply, handover_respond, threads,
  thread_get, thread_state

The base is a scheme, a host and a port, with no path and no user name. http on the literal address
127.0.0.1 or [::1] needs no more; its charter is not read. Any other base, `localhost` too, needs
--charter: a file with one `Agora:` line, which must have this form, each name one word:
  Agora: <base>, <project>, <main-session participant>, <owner>, approved <YYYY-MM-DD> <base>
Both places must hold the base as given to --url (one `/` at its end does not count). The mark is
the owner's to write. No redirect is followed, no proxy is used, and a call ends after 30 seconds.

The token comes only from the environment variable AGORA_TOKEN: 8 or more printable ASCII
characters with no space. It is never printed: where an answer or an error holds it, `[token]`
stands. A token that the server changed (cut, encoded) is not recognised. A call whose JSON holds
the token is not sent.

A call prints the JSON answer on one line, with control and non-ASCII characters escaped.
There is never a second try. Exit codes of a call:
  0  Agora answered 2xx
  1  Agora refused: the answer is on stdout, its status on stderr
  2  a usage error, a URL or charter that is not allowed, or no usable token; nothing was sent
  3  Agora was not reached, or the answer is late, cut, a redirect or no JSON, or could not be
     printed. A write may have arrived: read the state in Agora before you send it again

`note` sends nothing and needs no token. It prints the active units of units.md (running, review,
dispatching, orphaned), the present step of next.md, and the short cost line if there are cost records.
The step is the text between the first empty line after the `Running agents` line and the next
empty line, as in examples/focus/next.md: one step, no list item or heading, at most 500 characters.
Exit codes of `note`: 0 printed; 2 a usage error, or a stdout that takes no text; 1 refused, with
the reason: a file cannot be read or is unclear, or the last entry number, line count and sha256
in next.md are not those of log.md now. Then next.md is old: write it anew first.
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
from focus_check import LAST_ENTRY, SAYS_LAST, Unreadable, read_text  # noqa: E402
from lead_handover import Log  # noqa: E402
from oversee_check import ACTIVE_EXACT, ACTIVE_PLAIN, AGORA_LINE  # noqa: E402
from run_ends import HelpParser  # noqa: E402
from run_usage import Usage, no_constant, no_duplicates, put  # noqa: E402
sys.dont_write_bytecode = _KEEP

OPERATIONS = ("session_start", "session_heartbeat", "session_end", "post", "reply", "handover_respond",
              "threads", "thread_get", "thread_state")
LIMIT = 30                 # seconds for a whole call
STEP_MAX = 500
BASE = re.compile(r"(https?)://([A-Za-z0-9.-]+|\[[0-9A-Fa-f:.]+\])(?::([1-9][0-9]{0,4}))?")
LOOPBACK = ("127.0.0.1", "[::1]")
MARKED = re.compile(r"\s*[-*]?\s*Agora:\s*([^\s,]+),(?:\s*[^\s,;]+,){2}\s*[^\s,;]+,"
                    r"\s*approved ([0-9]{4}-[0-9]{2}-[0-9]{2}) ([^\s,;]+)\s*")
TOKEN = re.compile(r"[!-~]{8,}")
AGENTS = re.compile(r"Running agents\b", re.I)
NOT_A_STEP = re.compile(r"\s*(?:[-*]\s|#|<|none\.?\s*$)", re.I)
MAY_HAVE_ARRIVED = "no second try was made. A write may have arrived: read the state in Agora before you send it again"


class Lost(Exception):
    """No usable answer: exit 3. The text holds nothing that the server sent."""


class Refused(Exception):
    """No note: exit 1."""


# ------------------------------------------------------------------- printing

def forms(token):
    """The token as JSON writes it, as the texts of errors do, and as it is."""
    back = token.replace("\\", "\\\\")
    return json.dumps(token)[1:-1], back.replace("'", "\\'"), back, token


def say(stream, text):
    """Write one line, never with the token in it, whatever the text comes from."""
    for form in filter(None, forms(os.environ.get("AGORA_TOKEN", ""))):
        text = text.replace(form, "[token]")
    return put(stream, text)


# --------------------------------------------------------------------- a call

def check_base(url, charter):
    """(scheme, host, port) of a base that may be called. The reasons never show the URL: it may hold a secret."""
    base = url[:-1] if url.endswith("/") else url
    found = BASE.fullmatch(base)
    if not found or int(found.group(3) or 1) > 65535:
        raise Usage("--url must be http(s)://<host>[:<port>], with no user name and no path")
    scheme, host, port = found.groups()
    if scheme != "http" or host not in LOOPBACK:
        if charter is None:
            raise Usage("--url is not http on 127.0.0.1 or [::1]: it needs --charter with the owner's mark")
        check_mark(base, charter)
    return scheme, host.strip("[]"), int(port) if port else None


def check_mark(base, charter):
    lines = [line for line in read_text(charter).splitlines() if AGORA_LINE.match(line)]
    if len(lines) != 1:
        raise Usage("the charter has %d `Agora:` lines, not one" % len(lines))
    found = MARKED.fullmatch(lines[0].replace("`", ""))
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
    text = "{}" if args.json is None else args.json
    if args.json_file is not None:
        text = read_text(args.json_file)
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
    """(status, bytes) of the one answer. http.client uses no proxy and follows no redirect."""
    scheme, host, port = target
    kind = http.client.HTTPSConnection if scheme == "https" else http.client.HTTPConnection
    connection = kind(host, port, timeout=LIMIT)
    try:
        connection.request("POST", "/api/v1/agora/" + operation, body=body, headers={
            "Content-Type": "application/json", "Accept": "application/json", "Connection": "close",
            "Authorization": "Bearer " + token})
        answer = connection.getresponse()
        return answer.status, answer.read()
    finally:
        connection.close()


def in_time(*call):
    """`ask` in a thread: a server that sends a byte now and then never meets the time limit of a socket."""
    box = []

    def work():
        try:
            box.append(ask(*call))
        except Exception as err:       # by its type only: its text can hold what the server sent
            box.append(Lost("no whole answer from Agora (%s)" % type(err).__name__))

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(LIMIT)
    if not box:
        raise Lost("no whole answer from Agora in %s seconds" % LIMIT)
    if isinstance(box[0], Lost):
        raise box[0]
    return box[0]


def call(args):
    token = os.environ.get("AGORA_TOKEN")
    if not token:
        raise Usage("the environment variable AGORA_TOKEN is not set")
    if not TOKEN.fullmatch(token):
        raise Usage("AGORA_TOKEN is not 8 or more printable ASCII characters with no space")
    target = check_base(args.url, args.charter)
    status, data = in_time(target, args.operation, body_of(args, token), token)
    if 300 <= status < 400:
        raise Lost("status %d, a redirect: it is not followed" % status)
    try:
        answer = json.loads(data.decode("utf-8"), parse_constant=no_constant, object_pairs_hook=no_duplicates)
        if not isinstance(answer, (dict, list)):
            raise ValueError("a bare value may be a cut one")
        line = json.dumps(answer, allow_nan=False)
    except (ValueError, RecursionError):
        raise Lost("status %d, but the answer is no JSON, was cut, or has a key twice" % status)
    if not say(sys.stdout, line):
        raise Lost("status %d, but the answer could not be printed" % status)
    if 200 <= status < 300:
        return 0
    more = "; " + MAY_HAVE_ARRIVED if status >= 500 else ""
    say(sys.stderr, "agora_call: Agora refused: status %d%s" % (status, more))
    return 1


# ------------------------------------------------------------------- the note

def check_facts(step_text, log):
    """next.md must be written against log.md as it is now."""
    facts = focus_doctor.log_facts(step_text)
    numbers = LAST_ENTRY.findall(step_text)
    if facts is None or len(set(numbers)) != 1 or len(numbers) != len(SAYS_LAST.findall(step_text)):
        raise Refused("next.md does not give one last log entry, one line count and one sha256 of log.md")
    if not log.entries:
        raise Refused("log.md has no entry that can be read, in the form of examples/focus/log.md")
    if (int(numbers[0]),) + facts != (log.entries[-1].number, log.total, log.sha(log.total)):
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
    return step


def active_units(text):
    if not any(line.strip().startswith("|") for line in text.splitlines()):
        raise Refused("units.md has no table")
    found = []
    for unit in focus_doctor.read_units(text):
        state = next((s for s in ACTIVE_EXACT if unit.state == s), None) or next(
            (s for s in ACTIVE_PLAIN if re.match(s + r"(?![\w-])", unit.state)), None)
        if state and not unit.id:
            raise Refused("units.md has an active unit with no clear name")
        if state:
            found.append("%s (%s)" % (unit.id, state))
    return ", ".join(found) or "none"


def note(focus):
    try:
        text = read_text(os.path.join(focus, "next.md"))
        check_facts(text, Log(read_text(os.path.join(focus, "log.md"))))
        lines = ["Running units: " + active_units(read_text(os.path.join(focus, "units.md"))),
                 "Step: " + present_step(text)]
        with decimal.localcontext() as ctx:
            ctx.prec = decimal.MAX_PREC        # exact sums, as in cost_table.main
            records = cost_table.read_records(cost_table.cost_files(focus))
            lines += [cost_table.short_line(records)] if records else []
    except (Unreadable, cost_table.Usage, cost_table.BadRecord) as err:
        raise Refused(str(err))
    except Refused:
        raise
    except Exception as err:
        raise Refused("internal: %s" % type(err).__name__)
    return 0 if all([say(sys.stdout, line) for line in lines]) else 2


# ---------------------------------------------------------------------- main

def parse(argv):
    parser = HelpParser(prog="agora_call.py", allow_abbrev=False, description=__doc__,
                        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("operation", metavar="<operation>", help="an operation of the list above, or note")
    parser.add_argument("--url", metavar="<base>")
    parser.add_argument("--charter", metavar="<file>")
    parser.add_argument("--json", metavar="<text>")
    parser.add_argument("--json-file", metavar="<path>")
    parser.add_argument("--focus", metavar="<folder>")
    args, more = parser.parse_known_args(argv)
    if more or args.operation not in OPERATIONS + ("note",):      # not shown: it may be a secret
        raise Usage("an unknown argument or operation; see --help")
    others = (args.url, args.charter, args.json, args.json_file)
    if args.operation == "note" and (not args.focus or others != (None,) * 4):
        raise Usage("note needs --focus and takes nothing else")
    if args.operation != "note" and (not args.url or args.focus is not None or None not in others[2:]):
        raise Usage("a call needs --url, takes no --focus, and takes one of --json and --json-file")
    return args


def main(argv=None):
    try:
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
