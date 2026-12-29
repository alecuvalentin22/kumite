"""Speak text with the `say` command of macOS, never blocking (spec 4.17). No other system has speech yet."""
import os
import re
import shutil
import signal
import subprocess
import sys
import threading

from kumite_walkthrough import gitrun

WAIT = 2  # seconds stop() gives each of its steps (the reaping, the writer)
MISSING = "speech: the say command did not start; the tour goes on without speech"


def muted(no_speak, environ=None):
    """True when --no-speak or KUMITE_NO_SPEECH=1 turns speech off for the whole run."""
    return bool(no_speak) or (os.environ if environ is None else environ).get("KUMITE_NO_SPEECH") == "1"


def refusal(platform=None, which=shutil.which):
    """Why speech cannot be had here, as one sentence, or None. Asked before a tour is shown."""
    if (sys.platform if platform is None else platform) != "darwin":
        return "speech is not there on this system yet"
    return None if which("say") else "speech needs the macOS command say, and it was not found"


def command(platform=None, which=shutil.which):
    """The argument list that reads text on standard input and speaks it, or None."""
    path = which("say") if (sys.platform if platform is None else platform) == "darwin" else None
    return [path] if path else None


def _kill_group(child):
    """Kill what is left of the child's process group (the child leads a group of its own)."""
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except OSError:
        pass  # nothing is left, or on macOS only ended processes that wait to be reaped


def _kill(child):
    """Kill a child that is not reaped yet, so its number is still its own, and all it started."""
    _kill_group(child)
    try:
        child.kill()
    except OSError:
        pass  # already ended, or not ours to kill: the wait in stop() tells which


class Speaker:
    """One speech child at a time. speak() returns at once; a writer thread feeds the child."""

    def __init__(self, platform=None, which=shutil.which, notice=None):
        self.platform, self.which = platform, which
        self.notice = notice or (lambda text: print(text, file=sys.stderr))
        self.warned = False
        self.child = None
        self.writer = None

    def _warn(self):
        if not self.warned:
            self.warned = True
            self.notice(MISSING)

    def speak(self, text):
        """Start to read the text, with nothing in it taken for a command to say, such as [[slnc 1000]]. Nothing is
        started when the speech before cannot be ended: two voices would speak at once."""
        if not self.stop():
            return
        argv = command(self.platform, self.which)
        if argv is None:
            return self._warn()
        text = re.sub(r"\[(?=\[)", "[ ", text)
        data = text.encode("utf-8", "replace")  # a lone surrogate from a JSON escape becomes ?
        try:
            with gitrun.starting():  # a signal is raised once stop() can find the child
                self.child = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                              stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            return self._warn()
        writer = threading.Thread(target=self._write, args=(self.child, data), daemon=True)
        writer.start()
        self.writer = writer  # only now: stop() cannot join a thread that was not started

    @staticmethod
    def _write(child, data):
        # Only this thread closes the pipe: a close elsewhere would wait for a write that hangs.
        try:
            with child.stdin as pipe:
                pipe.write(data)
        except (OSError, ValueError):
            pass  # the child ended or was killed: a broken pipe ends the writer

    def done(self):
        """True when no child is running. What an ended child left behind is ended with it."""
        child = self.child
        if child is None or child.returncode is not None:
            return True
        if child.poll() is None:
            return False
        _kill_group(child)  # at once: later the number could belong to another process
        return True

    def stop(self):
        """Kill the child with all it started and reap it, in a few seconds at the most.

        False when that did not work out in time: the child is not reaped, or a process outside its
        group still holds the pipe. The writer thread then ends, and closes the pipe, when that one does.
        The child is forgotten only at the end: after False, or a signal in here, the next stop() tries again."""
        child, writer = self.child, self.writer
        if child is None:
            return True
        if child.returncode is None:
            _kill(child)
        try:
            child.wait(WAIT)
        except subprocess.TimeoutExpired:
            return False
        if writer is not None:  # None: a signal came before speak() was done
            writer.join(WAIT)
            if writer.is_alive():
                return False
        self.child = self.writer = None
        return True
