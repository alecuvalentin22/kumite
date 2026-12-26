#!/usr/bin/env python3
"""Real model and tokens of one agent run (standard library only, read-only, no network).

  run_usage.py <transcript> [--since <message id>] [--summary]

It reads one file: a Claude Code transcript (JSON lines, session or subagent) or the output
of `codex exec --json`. The records themselves decide which one it is.

Claude Code: the model is the one named in the answers, never a setting. An answer written as
several lines with one message id counts once. Advisor calls are counted apart; their tokens
stand in rows with role=advisor when the file shows them.
Codex: the file names no model (not_shown). A line is a turn, not a request, so `requests` is
the number of turns and a length is only an upper bound (`length<=<n>`). It is not_shown for a
turn above 272000 input tokens. `input` is net of cached and cache-write tokens.
Output of a run and of its resume in one file is refused: the later turn may show a running total
that holds the earlier one. So is a thread with no completed turn beside turns of another thread,
and each thread that starts without a usable id (printable text with no space).

Output, key=value: one line per request, one per model and role, advisor_calls, and the total
tokens of all rows. cache_write_unknown holds cache writes whose lifetime the file does not
show. The total of a `result` record is not compared with the answers, so an answer that is missing
from the file is not seen. --summary leaves out the request lines. --since counts only the answers
after the last line of that message id (Claude Code only).

Exit codes: 0 figures are printed; 2 anything else: a usage error, a file that cannot be read,
or one with a record that cannot be trusted. Then stdout is the one line `unknown` and stderr
has one line with the reason. The text of the file is never printed.
"""
import argparse
import json
import os
import stat
import sys

TOKENS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")
PARTS = ("ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")
COLUMNS = ("input", "cache_read", "cache_write_5m", "cache_write_1h", "cache_write_unknown", "output")
NOT_SHOWN = "not_shown"
SYNTHETIC = "<synthetic>"
CODEX_REQUEST_MAX = 272000                 # a longer turn may be several requests


class Usage(Exception):
    """A usage error: exit 2."""


class Untrusted(Exception):
    """A file that gives no figures: exit 2. The reason never holds text of the file."""

    def __init__(self, reason, line=None):
        super().__init__(reason)
        self.reason = reason
        self.line = line


class Request:
    """One output row: figures in the order of COLUMNS; length is a number or None (not shown)."""

    def __init__(self, ident, model, role, figures, length, bound=False):
        self.ident = ident
        self.model = model
        self.role = role
        self.figures = figures
        self.length = length
        self.bound = bound                 # True: the length is only an upper bound


# ------------------------------------------------------------------- reading

def no_constant(text):
    raise ValueError("not JSON")


def no_duplicates(pairs):
    found = dict(pairs)
    if len(found) != len(pairs):
        raise ValueError("a key appears twice")
    return found


def at_once(path, flags):
    """An opener that does not wait for a writer (a FIFO) or take a terminal."""
    return os.open(path, flags | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOCTTY", 0))


def read_lines(path):
    """[(line number, object)] for every line of the file."""
    try:
        with open(path, "rb", opener=at_once) as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise Untrusted("not a regular file")
            data = handle.read()
    except (OSError, ValueError) as err:
        raise Untrusted("cannot read the file (%s)" % type(err).__name__)
    if not data:
        raise Untrusted("the file is empty")
    lines = data.split(b"\n")
    if lines[-1] == b"":
        lines.pop()
    found = []
    for number, raw in enumerate(lines, 1):
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise Untrusted("not UTF-8", number)
        try:
            item = json.loads(text, parse_constant=no_constant, object_pairs_hook=no_duplicates)
        except (ValueError, RecursionError):
            raise Untrusted("not a JSON object, or a key appears twice", number)
        if not isinstance(item, dict):
            raise Untrusted("not a JSON object", number)
        found.append((number, item))
    return found


def figure(holder, key, line):
    value = holder.get(key)
    if type(value) is not int or value < 0:    # a boolean is not a figure
        raise Untrusted("%s is not a whole number of tokens" % key, line)
    return value


def name_of(holder, key, line):
    """An id or a model: printable and with no space, so it cannot break an output line."""
    value = holder.get(key)
    if not isinstance(value, str) or not value or " " in value or not value.isprintable():
        raise Untrusted("an answer has no usable %s" % key, line)
    return value


# --------------------------------------------------------------- Claude Code

def read_figures(holder, line):
    """The token figures of a usage or of an iterations entry; "parts" is None when not given."""
    figures = {key: figure(holder, key, line) for key in TOKENS}
    parts = holder.get("cache_creation")
    if parts is not None and not isinstance(parts, dict):
        raise Untrusted("cache_creation is not an object", line)
    figures["parts"] = None if parts is None else {key: figure(parts, key, line) for key in PARTS}
    return figures


def largest(old, new):
    """Two readings of the same figures: the largest of each."""
    merged = {key: max(old[key], new[key]) for key in TOKENS}
    if old["parts"] is None or new["parts"] is None:
        merged["parts"] = old["parts"] or new["parts"]
    else:
        merged["parts"] = {key: max(old["parts"][key], new["parts"][key]) for key in PARTS}
    return merged


def read_iterations(usage, line):
    """[(type, model or None, figures)] of a usage. A message entry has no model of its own:
    the answer names it. An entry of an unknown type is left out when it has no tokens."""
    entries = usage.get("iterations")
    if entries is None:
        return []
    if not isinstance(entries, list):
        raise Untrusted("iterations is not a list", line)
    found = []
    for entry in entries:
        kind = entry.get("type") if isinstance(entry, dict) else None
        if not isinstance(kind, str):
            raise Untrusted("an iterations entry has an unknown type", line)
        figures = read_figures(entry, line)
        if kind != "message" and not kind.startswith("advisor"):
            if sum(columns(figures, line)):
                raise Untrusted("an iterations entry has an unknown type", line)
            continue
        model = None if kind == "message" or entry.get("model") is None else name_of(entry, "model", line)
        found.append((kind, model, figures))
    return found


def verify(top, entries, line):
    """One reading of an answer: the cache parts fit every total, and the top-level figures
    are the sum of the message entries."""
    for figures in [top] + [entry[2] for entry in entries]:
        columns(figures, line)
    own = [entry for entry in entries if entry[0] == "message"]
    if not own:
        return
    for key in TOKENS:
        if sum(figures[key] for _, _, figures in own) != top[key]:
            raise Untrusted("%s is not the sum of the message entries" % key, line)
    if top["parts"] is None:
        return
    # what the shown parts leave over must fit in the cache writes of the entries with no parts
    shown = [figures["parts"] for _, _, figures in own if figures["parts"] is not None]
    hidden = sum(figures["cache_creation_input_tokens"] for _, _, figures in own if figures["parts"] is None)
    rest = [top["parts"][key] - sum(parts[key] for parts in shown) for key in PARTS]
    if min(rest) < 0 or sum(rest) > hidden:
        raise Untrusted("cache_creation is not the sum of the message entries", line)


class Answer:
    """One answer, from every line that has its message id."""

    def __init__(self, ident, model, line):
        self.ident = ident
        self.model = model
        self.line = line                   # its first line
        self.top = None
        self.entries = []
        self.advisor_ids = set()           # the ids of its advisor blocks

    def add(self, message, line):
        if name_of(message, "model", line) != self.model:
            raise Untrusted("one message id has two models", line)
        usage = message.get("usage")
        if not isinstance(usage, dict):
            raise Untrusted("an answer has no usage", line)
        top = read_figures(usage, line)
        entries = read_iterations(usage, line)
        verify(top, entries, line)     # each line alone: a merge can hide a bad one
        self.top = top if self.top is None else largest(self.top, top)
        for index, (kind, model, figures) in enumerate(entries):
            if index == len(self.entries):
                self.entries.append((kind, model, figures))
                continue
            old_kind, old_model, old_figures = self.entries[index]
            if kind != old_kind or (None not in (model, old_model) and model != old_model):
                raise Untrusted("two lines of one answer have different iterations", line)
            self.entries[index] = (kind, old_model or model, largest(old_figures, figures))
        content = message.get("content")
        if not isinstance(content, list) or not all(isinstance(block, dict) for block in content):
            raise Untrusted("the content of an answer is not a list of blocks", line)
        for block in content:
            if block.get("type") == "server_tool_use" and block.get("name") == "advisor":
                ident = block.get("id")
                if not isinstance(ident, str) or not ident:
                    raise Untrusted("an advisor block has no usable id", line)
                self.advisor_ids.add(ident)

    def advisor_calls(self):
        """One id is one call, however often it appears; a call may show only as an entry."""
        return max(len(self.advisor_ids), sum(1 for kind, _, _ in self.entries if kind != "message"))

    def check(self):
        """The merged figures must hold as each line did."""
        verify(self.top, self.entries, self.line)

    def requests(self):
        rows = [] if any(kind == "message" for kind, _, _ in self.entries) else [
            self.row(self.model, "main", self.top)]
        for kind, model, figures in self.entries:
            if kind == "message":
                rows.append(self.row(self.model, "main", figures))
            else:
                rows.append(self.row(model or NOT_SHOWN, "advisor", figures))
        return rows

    def row(self, model, role, figures):
        return Request(self.ident, model, role, columns(figures, self.line),
                       sum(figures[key] for key in TOKENS if key != "output_tokens"))


def columns(figures, line):
    """The figures in the order of COLUMNS."""
    parts = figures["parts"] or dict.fromkeys(PARTS, 0)
    unknown = figures["cache_creation_input_tokens"] - sum(parts.values())
    if unknown < 0:
        raise Untrusted("the parts of cache_creation are more than its total", line)
    return [figures["input_tokens"], figures["cache_read_input_tokens"], parts[PARTS[0]],
            parts[PARTS[1]], unknown, figures["output_tokens"]]


def read_claude(records, since):
    answers, last = {}, {}
    for line, item in records:
        if item.get("type") != "assistant":
            continue
        message = item.get("message")
        if not isinstance(message, dict):
            raise Untrusted("an answer has no message", line)
        ident = name_of(message, "id", line)
        if ident not in answers:
            answers[ident] = Answer(ident, name_of(message, "model", line), line)
        answers[ident].add(message, line)
        last[ident] = line
    if since is not None and since not in last:
        raise Untrusted("the --since id is not in the file")
    rows, calls = [], 0
    for answer in answers.values():
        answer.check()                     # also before --since: the whole file must hold
        if answer.model == SYNTHETIC:
            if any(sum(row.figures) for row in answer.requests()):
                raise Untrusted("a synthetic answer has tokens", answer.line)
            continue
        if since is not None and last[answer.ident] <= last[since]:
            continue
        rows.extend(answer.requests())
        calls += answer.advisor_calls()
    return rows, calls


# --------------------------------------------------------------------- Codex

def read_codex(records, since):
    if since is not None:
        raise Untrusted("--since needs a Claude Code transcript")
    rows, started, threads = [], None, []
    empty = None                           # the line of a thread that has no completed turn yet
    for line, item in records:
        kind = item.get("type")
        if kind == "assistant":            # one with a message makes the file both kinds: see work()
            raise Untrusted("an answer has no message", line)
        if kind in ("turn.failed", "error"):
            raise Untrusted("the run has a failed turn or an error", line)
        if kind == "thread.started":
            thread = item.get("thread_id")
            if not isinstance(thread, str) or not thread or " " in thread or not thread.isprintable():
                raise Untrusted("a thread has no usable id (printable text with no space)", line)
            if started is not None:
                raise Untrusted("a turn has no completed end", started)
            if empty is not None and thread != threads[-1]:
                raise Untrusted("a thread has no completed turn", empty)
            if rows and empty is None and (not threads or thread in threads):
                raise Untrusted("a resumed session, or one that cannot be told from it: "
                                "its turns may show a running total", line)
            threads.append(thread)
            empty = line
        elif kind == "turn.started":
            if started is not None:
                raise Untrusted("a turn has no completed end", started)
            started = line
        elif kind == "turn.completed":
            started = empty = None
            rows.append(turn_row(item.get("usage"), len(rows) + 1, line))
    if started is not None:
        raise Untrusted("a turn has no completed end", started)
    if rows and empty is not None:
        raise Untrusted("a thread has no completed turn", empty)
    return rows, 0


def turn_row(usage, number, line):
    if not isinstance(usage, dict):
        raise Untrusted("a turn has no usage", line)
    total = figure(usage, "input_tokens", line)
    cached = figure(usage, "cached_input_tokens", line)
    written = figure(usage, "cache_write_input_tokens", line) if "cache_write_input_tokens" in usage else 0
    net = total - cached - written
    if net < 0:
        raise Untrusted("cached and cache-write tokens are more than input_tokens", line)
    return Request("turn-%d" % number, NOT_SHOWN, "main",
                   [net, cached, 0, 0, written, figure(usage, "output_tokens", line)],
                   total if total <= CODEX_REQUEST_MAX else None, bound=True)


# -------------------------------------------------------------------- output

def show(figures):
    return " ".join("%s=%d" % pair for pair in zip(COLUMNS, figures))


def report(rows, calls, summary):
    out, groups = [], {}
    for row in rows:
        groups.setdefault((row.model, row.role), []).append(row)
        if row.length is None:
            length = "length=" + NOT_SHOWN
        else:
            length = "length%s%d" % ("<=" if row.bound else "=", row.length)
        if not summary:
            out.append("request id=%s model=%s role=%s %s %s"
                       % (row.ident, row.model, row.role, show(row.figures), length))
    for (model, role), group in groups.items():
        lengths = [row.length for row in group]
        out.append("model=%s role=%s requests=%d %s max_length=%s"
                   % (model, role, len(group), show([sum(c) for c in zip(*(row.figures for row in group))]),
                      NOT_SHOWN if None in lengths else max(lengths)))
    out.append("advisor_calls=%d" % calls)
    out.append("total tokens=%d" % sum(sum(row.figures) for row in rows))
    return out


def work(path, since, summary):
    records = read_lines(path)
    claude = any(item.get("type") == "assistant" and isinstance(item.get("message"), dict)
                 for _, item in records)
    codex = any(item.get("type") in ("thread.started", "turn.completed") for _, item in records)
    if claude == codex:
        raise Untrusted("records of both kinds" if claude else "no record of a known kind")
    rows, calls = (read_claude if claude else read_codex)(records, since)
    if not rows:
        raise Untrusted("no answer to count")
    return report(rows, calls, summary)


# ---------------------------------------------------------------------- main

class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        if sys.version_info >= (3, 14):      # from here on argparse colours its text in a terminal
            kwargs["color"] = False
        super().__init__(**kwargs)

    def error(self, message):
        raise Usage(message)


def parse(argv):
    parser = Parser(prog="run_usage.py", description=__doc__, allow_abbrev=False,
                    formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("transcript")
    parser.add_argument("--since", metavar="ID")
    parser.add_argument("--summary", action="store_true")
    return parser.parse_args(argv)


def put(stream, line):
    """Write one line in ASCII; False if the stream refuses it (a closed or missing stream)."""
    try:
        stream.write(plain(line) + "\n")
        stream.flush()
    except (OSError, ValueError, AttributeError):
        return False
    return True


def plain(text):
    """The text on one line, in ASCII."""
    return "".join(c if " " <= c <= "~" else ascii(c)[1:-1] for c in text)


def main(argv=None):
    path = None
    try:
        args = parse(sys.argv[1:] if argv is None else argv)
        path = args.transcript
        lines = work(path, args.since, args.summary)
    except Usage as err:
        reason = "usage error: %s" % err
    except Untrusted as err:
        reason = "%s%s: %s" % (path, "" if err.line is None else ":%d" % err.line, err.reason)
    except Exception as err:               # fail closed: no traceback, no partial figures
        reason = "%s: internal: %s" % (path, type(err).__name__)
    else:
        written = True
        for line in lines:
            written = put(sys.stdout, line) and written
        return 0 if written else 2
    put(sys.stdout, "unknown")
    put(sys.stderr, "run_usage: " + reason)
    return 2


if __name__ == "__main__":
    # put() has flushed every line; a second flush at shutdown could change the exit code
    os._exit(main())
