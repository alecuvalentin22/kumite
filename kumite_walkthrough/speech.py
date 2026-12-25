"""Speak text with the operating system's own command, never blocking (spec 4.17)."""
import os
import shutil
import signal
import subprocess
import sys
import threading

WINDOWS = os.name == "nt"
WAIT = 2  # seconds stop() gives each of its steps (taskkill on Windows, the reaping, the writer)
MISSING = "speech: no speech command found; continuing silent"
# The Windows script reads the text from standard input, as UTF-8 whatever the console code page is;
# the text is never in the arguments.
SCRIPT = ("Add-Type -AssemblyName System.Speech; "
          "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
          "$r = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), [System.Text.Encoding]::UTF8); "
          "$s.Speak($r.ReadToEnd())")


def muted(no_speak, environ=None):
    """True when --no-speak or KUMITE_NO_SPEECH=1 turns speech off for the whole run."""
    return bool(no_speak) or (os.environ if environ is None else environ).get("KUMITE_NO_SPEECH") == "1"


def command(platform=None, which=shutil.which):
    """The argument list that reads text on standard input and speaks it, or None."""
    platform = sys.platform if platform is None else platform
    if platform == "darwin":
        path = which("say")
        return [path] if path else None
    if platform == "win32":
        for name in ("powershell", "pwsh"):
            path = which(name)
            if path:
                return [path, "-NoProfile", "-NonInteractive", "-Command", SCRIPT]
        return None
    for name in ("espeak-ng", "espeak"):
        path = which(name)
        if path:
            return [path, "--stdin"]
    return None


def _kill_group(child):
    """Kill what is left of the child's process group (POSIX; the child leads a group of its own)."""
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except OSError:
        pass  # nothing is left, or on macOS only ended processes that wait to be reaped


def _kill(child):
    """Kill a child that is not reaped yet, so its number is still its own, and all it started."""
    if WINDOWS:
        # By full path: a bare name would be looked up in the current folder first.
        taskkill = os.path.join(os.environ.get("SYSTEMROOT") or "C:\\Windows", "System32", "taskkill.exe")
        try:
            subprocess.run([taskkill, "/F", "/T", "/PID", str(child.pid)], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=WAIT)
        except (OSError, subprocess.TimeoutExpired):
            pass  # the plain kill below still ends the child itself
    else:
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
        self.stop()
        argv = command(self.platform, self.which)
        if argv is None:
            return self._warn()
        data = text.encode("utf-8", "replace")  # a lone surrogate from a JSON escape becomes ?
        try:
            self.child = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL, start_new_session=not WINDOWS)
        except OSError:
            return self._warn()
        self.writer = threading.Thread(target=self._write, args=(self.child, data), daemon=True)
        self.writer.start()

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
        if not WINDOWS:
            _kill_group(child)  # at once: later the number could belong to another process
        return True

    def stop(self):
        """Kill the child with all it started and reap it, in a few seconds at the most.

        False when that did not work out in time: the child is not reaped, or a process outside its
        group still holds the pipe. The writer thread then ends, and closes the pipe, when that one does."""
        child, writer = self.child, self.writer
        self.child = self.writer = None
        if child is None:
            return True
        if child.returncode is None:
            _kill(child)
        try:
            child.wait(WAIT)
        except subprocess.TimeoutExpired:
            return False
        writer.join(WAIT)
        return not writer.is_alive()
