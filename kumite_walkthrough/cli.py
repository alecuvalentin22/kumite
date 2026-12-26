"""The commands (spec 4.1 to 4.7): the only place that gives an exit code or writes to standard error.

0: passed. 1: the tour failed a rule, or the change is not the listed one. 2: wrong usage, or something could not be read, run or written. An answer
that could not be given in full is never 0 or 1."""
import argparse
import json
import os
import re
import sys

from kumite_walkthrough import Problem, cover, demo, describe, files, gaps, gitrun, popup, render_html, render_md, select, sources, speech, term, viewer_curses, viewer_plain
from kumite_walkthrough.model import shown, writable, writing_to

EMPTY = "the diff is empty; there is nothing to walk through"
KEYS = ("id", "path", "n", "old_start", "old_count", "new_start", "new_count", "added", "removed", "kind")
SECONDS = "must be a whole number from 1 to 600"
# What argparse says of an argument, in the words of 3.9 to 3.14, and what we say instead: its text holds what was typed.
FORMS = ((r"invalid choice: ", "invalid choice"), (r"invalid \S+ value: ", "invalid value"), (r"expected .*\bargument", "expected an argument"),
         ("%s$" % SECONDS, SECONDS), (r"ignored explicit argument ", "takes no value"), (r"not allowed with argument ", "not allowed with another argument"))


class Parser(argparse.ArgumentParser):
    def __init__(self, **kwargs):
        if sys.version_info >= (3, 14):  # from here on argparse colours its text in a terminal
            kwargs["color"] = False
        super().__init__(allow_abbrev=False, **kwargs)

    def error(self, message):
        raise Problem("%s; see %s --help" % (self._usage(message), self.prog))

    def _usage(self, message):
        """A usage error in words of our own. Of the message only the names of our own arguments are taken; a form
        that is not known here is "wrong usage"."""
        actions = {"/".join(a.option_strings) or a.metavar or a.dest: a for a in self._actions}
        start, _, rest = message.partition(": ")
        if start == "unrecognized arguments":
            return start
        if start == "the following arguments are required":
            return "%s: %s" % (start, ", ".join(name for name in rest.split(", ") if name in actions))
        action = actions.get(start[len("argument "):]) if start.startswith("argument ") else None
        ours = next((ours for form, ours in FORMS if re.match(form, rest)), None)
        if action is None or ours is None:
            return "wrong usage"
        return "%s: %s" % (start, ours) + (" (choose from %s)" % ", ".join(action.choices) if action.choices else "")

    def print_help(self, file=None):
        _out(self.format_help())


def _put(stream, text):
    """Write and flush. After a failure the stream leads nowhere: else Python would try the rest again at its end,
    and end with a code of its own."""
    try:
        stream.write(writable(stream, text))
        stream.flush()
    except OSError:
        _drop(stream)
        raise


def _drop(stream):
    null = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(null, stream.fileno())
    finally:
        os.close(null)


def _stdout():
    if sys.stdout is None:
        raise Problem("cannot write standard output: it is closed")
    return sys.stdout


def _out(text):
    try:
        _put(_stdout(), text)
    except OSError as err:
        raise Problem("cannot write standard output: %s" % term.said(err.strerror))


def _err(line):
    """One line on standard error, by the display path of term.py. With standard error closed there is no reader."""
    if sys.stderr is not None:
        try:
            _put(sys.stderr, term.show(line, "name")[0] + "\n")
        except OSError as err:
            raise Problem("cannot write standard error: %s" % term.said(err.strerror))


def _say(message):
    _err("walkthrough: " + message)


def _not_compared(paths):
    for path in paths or ():
        _say("not compared: %s (marked assume-unchanged or skip-worktree)" % gaps.name(path))


def _format(args):
    _out(describe.as_json() if args.json else describe.plain())
    return 0


def _show(source, asked):
    """One hunk by its id, or by the form in which `hunks` prints it. The two never clash: an id ends with a number,
    a JSON string with a quote."""
    try:
        hid = json.loads(asked) if re.fullmatch('(?s)".*"', asked) else asked
    except ValueError:
        hid = None
    h = next((h for h in source.hunks if h.id == hid), None)
    if h is None:
        raise Problem("no hunk with this id in the diff; give an id as hunks prints it")
    rows, hidden = gaps.hunk(h, {}, gaps.same_content(source))
    rows = [row.text for row in rows] + ["%d lines hold masked values" % hidden] * bool(hidden)
    _out("\n".join(rows) + "\n")
    return 0


def _hunks(args):
    if args.show is not None and args.json:
        raise Problem("--show prints text; leave out --json")
    listed = args.diff_sha256
    if args.show is None and listed is not None:
        raise Problem("--diff-sha256 goes with --show only")
    if args.show is not None and listed is None and (args.worktree or args.staged):
        raise Problem("--show with --worktree or --staged needs --diff-sha256; hunks without --show prints that hash")
    if listed is not None and not re.fullmatch("[0-9a-f]{64}", listed):
        raise Problem("--diff-sha256 takes the 64 lower-case hex digits that hunks prints after diff_sha256:")
    top = gitrun.top(args.repo)
    source = sources.read(top, *select.choose(top, args.base, args.head, args.since, args.commit, args.worktree, args.staged))
    if listed not in (None, source.sha256):
        _err(cover.lines([cover.STALE])[0])
        return 1
    if args.show is not None:
        return _show(source, args.show)
    facts = [("source", source.source), ("base", source.base)] + [("head", source.head)] * (source.head is not None)
    facts += [("diff_sha256", source.sha256), ("tour", select.tour_path(top, source.source, source.base, source.head))]
    if args.json:
        rows = [{key: getattr(h, key) for key in KEYS} for h in source.hunks]
        _out(json.dumps(dict([("kumite_hunks", 1)] + facts + [("hunks", rows)]), indent=2) + "\n")
    else:
        lines = ["%s: %s" % (key, shown(value)) for key, value in facts] + ["hunks: %d" % len(source.hunks)]
        for h in source.hunks:
            old, new = ("%d,%d" % (h.old_start, h.old_count), "%d,%d" % (h.new_start, h.new_count)) if h.kind == "text" else "--"
            lines.append("%s %s +%d -%d %s %s" % (old, new, h.added, h.removed, h.kind, shown(h.id)))
        _out("\n".join(lines) + "\n")
    _not_compared(source.not_compared)
    if not source.hunks:
        _say(EMPTY)
    return 0


def _checked(args, quiet=False):
    """The tour and its Result, with the errors and what was not compared on standard error. quiet: say nothing
    when the result may be shown, for the output then holds both."""
    tour = files.read(args.file, args.repo)
    result = cover.check(args.repo, tour.raw, tour.path)
    if not (quiet and result.may_show):
        for line in cover.lines(result.errors):
            _err(line)
        _not_compared(result.not_compared)
    return tour, result


def _check(args):
    _, result = _checked(args)
    if not result.ok:
        return 1
    _out("walkthrough: ok, %d stops, %d hunks covered\n" % (len(result.tour["stops"]), len(result.coverage.claims)))
    return 0


def _render(args):
    if args.md is None and args.html is None:
        raise Problem("render needs --md OUT, --html OUT or both")
    tour, result = _checked(args)
    if result.may_show:
        with writing_to():  # a document is UTF-8, whatever the terminal is
            fresh = cover.again(result)
        outs = [(name, how(fresh).encode("utf-8")) for name, how in ((args.md, render_md.render), (args.html, render_html.render))
                if name is not None]
        files.write(gitrun.top(args.repo), result.source.source, tour, outs)
    return 0 if result.ok else 1


def _approval(args):
    """The exit code is that of the check: 0 also when open findings make the line NOT READY."""
    _, result = _checked(args)
    if result.may_show:
        with writing_to(_stdout()):
            text = render_md.render_approval(cover.again(result))
        _out(text)
    return 0 if result.ok else 1


def _may_speak(args):
    """A Problem when --speak cannot be done here; asked before anything is shown. A run that is muted needs no voice."""
    why = speech.refusal() if args.speak and not speech.muted(args.no_speak) else None
    if why:
        raise Problem(why)


def _view(args):
    if args.popup:
        _may_speak(args)
        return popup.run(args, _err)
    if args.status_dir is not None:
        return popup.report(args.status_dir, _coded, lambda: _here(args))
    return _here(args)


def _demo(args):
    _may_speak(args)  # before a folder is made
    return demo.run(args, _view)


def _here(args):
    """The viewer in this terminal."""
    _may_speak(args)
    _, result = _checked(args, quiet=True)
    if result.may_show:
        if args.file == "-":  # standard input was the tour, so the keys come from the terminal (4.15)
            with term.open_keys() as keys:
                _walk(result, keys, args)
        elif sys.stdin is None:
            raise Problem("cannot read the keys: standard input is closed")
        else:
            _walk(result, sys.stdin, args)
    return 0 if result.ok else 1


def _full_screen():
    """The curses module when it is there and can use this terminal, else None and one line that says why."""
    try:
        import curses
    except ImportError:
        _say("curses not available; using --plain")
        return None
    why = viewer_curses.refusal(curses)
    if why:
        _say(why + "; using --plain")
    return None if why else curses


def _walk(result, keys, args):
    """The viewer until its end. Ctrl-C and a reader that closed the output are ways to leave it, like q;
    a signal that ends the run is not."""
    out = _stdout()
    curses = None if args.plain or not (keys.isatty() and out.isatty()) else _full_screen()
    if args.auto and curses is None and not viewer_plain.timed(keys):
        _say("--auto has no effect: it needs a terminal for the keys, and on Windows the full screen")
    late = []  # what would be printed into the full screen
    voice = not speech.muted(args.no_speak) and speech.refusal() is None
    speaker = speech.Speaker(notice=_say if curses is None else late.append) if voice else viewer_plain.Silent()
    try:
        with writing_to(out):
            fresh = cover.again(result)
            if curses is None:
                viewer_plain.run(fresh, keys, out, speaker=speaker, speak=args.speak and voice, auto=args.auto, auto_seconds=args.auto_seconds)
            else:
                if keys is not sys.stdin:  # curses reads file descriptor 0
                    term.put_on_stdin(keys)
                viewer_curses.run(fresh, speaker, curses, args.auto, args.auto_seconds, term.use_color(out, no_color=args.no_color),
                                  speak=args.speak and voice)
    except popup.Ended:
        raise
    except KeyboardInterrupt:
        return
    except BrokenPipeError:
        _drop(out)
    except OSError as err:  # what goes wrong with the keys is a Problem already
        _drop(out)
        raise Problem("cannot write standard output: %s" % term.said(err.strerror))
    finally:
        for line in late:
            _say(line)


def _seconds(text):
    if not re.fullmatch("[0-9]{1,3}", text) or not 1 <= int(text) <= 600:
        raise argparse.ArgumentTypeError(SECONDS)
    return int(text)


def build_parser():
    parser = Parser(prog="walkthrough", description="A checked, step-by-step tour of a change.",
                    epilog="exit code: 0 passed, 1 the tour failed a rule (--show: another change), 2 usage or environment error")
    commands = parser.add_subparsers(dest="command", metavar="COMMAND", required=True)

    def repo(command):
        command.add_argument("--repo", metavar="DIR", default=os.curdir, help="a folder in the git work tree (default: the current one)")

    def file(command):
        command.add_argument("file", metavar="FILE", nargs="?", help="the tour file; - is standard input (default: the one in the git folder)")
        repo(command)

    def viewer(command):
        command.add_argument("--plain", action="store_true", help="the viewer that prints lines; also used when the full screen cannot be shown")
        command.add_argument("--auto", action="store_true", help="go to the next stop by itself; needs a terminal for the keys, and on Windows the full screen")
        command.add_argument("--auto-seconds", metavar="N", type=_seconds, default=20, help="how long --auto shows a stop, in either viewer, 1 to 600 (default: 20)")
        command.add_argument("--speak", action="store_true", help="read each stop aloud; macOS only, with its command say")
        command.add_argument("--no-speak", action="store_true", help="no speech in this run, also with --speak; KUMITE_NO_SPEECH=1 does the same")
        command.add_argument("--no-color", action="store_true", help="no colours")
        command.add_argument("--popup", action="store_true", help="in a popup over the panes of tmux")
    p = commands.add_parser("format", help="print the fields of a tour file and the error codes")
    p.add_argument("--json", action="store_true", help="as one JSON object, with an example")
    p.set_defaults(run=_format)
    p = commands.add_parser("hunks", help="print the hash and the hunk ids of a change")
    p.add_argument("--base", metavar="B", help="with --head: the change from commit B to commit H")
    p.add_argument("--head", metavar="H", help="the end of --base or --since (default for --since: HEAD)")
    p.add_argument("--since", metavar="B", help="what was changed since the branch left B")
    p.add_argument("--commit", metavar="C", help="one commit against its first parent")
    p.add_argument("--worktree", action="store_true", help="the work tree against HEAD, new files included")
    p.add_argument("--staged", action="store_true", help="the index against HEAD")
    p.add_argument("--show", metavar="ID", help="print the lines of this one hunk instead; ID as hunks prints it")
    p.add_argument("--diff-sha256", metavar="HASH", help="with --show: the hash that hunks printed; another change is refused")
    p.add_argument("--json", action="store_true", help="as one JSON object")
    repo(p)
    p.set_defaults(run=_hunks)
    p = commands.add_parser("check", help="check a tour against the change")
    file(p)
    p.set_defaults(run=_check)
    p = commands.add_parser("render", help="check, then write the tour as a document")
    file(p)
    p.add_argument("--md", metavar="OUT", help="write markdown to OUT")
    p.add_argument("--html", metavar="OUT", help="write one HTML page to OUT")
    p.set_defaults(run=_render)
    p = commands.add_parser("approval", help="check, then print what to look at before approving, as markdown",
                            epilog="exit code 0 means that the tour passed the check, also when the output says NOT READY")
    file(p)
    p.set_defaults(run=_approval)
    p = commands.add_parser("view", help="check, then show the tour stop by stop")
    file(p)
    viewer(p)
    p.add_argument("--status-dir", help=argparse.SUPPRESS)  # for the run inside the popup
    p.set_defaults(run=_view)
    p = commands.add_parser("demo", help="show a small example, in a temp folder that is removed at the end",
                            epilog="exit code: as of view; 2 also when the folder, or a part of it, could not be removed")
    viewer(p)
    p.set_defaults(run=_demo, status_dir=None)
    return parser


def main(argv=None):
    """Run one command and give its exit code."""
    def work():
        args = build_parser().parse_args(argv)
        return args.run(args)
    with writing_to(sys.stdout, sys.stderr), popup.signals():
        return _coded(work)


def _coded(work):
    """The exit code that work() gives; 2 and a message for everything that it raises."""
    try:
        return work()
    except Problem as err:
        message = str(err)
    except KeyboardInterrupt:
        message = "interrupted"
    except Exception as err:  # a fault of ours: without this Python would end with 1, "the tour failed a rule"
        message = "internal error: " + term.said("%s: %s" % (type(err).__name__, err))
    try:
        _say(message)
    except Problem:  # nobody can be told; the exit code still says it
        pass
    return 2
