"""Speak text with the operating system's own command, never blocking (spec 4.17)."""
import os
import shutil
import subprocess
import sys
import threading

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
                                          stderr=subprocess.DEVNULL)
        except OSError:
            return self._warn()
        self.writer = threading.Thread(target=self._write, args=(self.child, data), daemon=True)
        self.writer.start()

    @staticmethod
    def _write(child, data):
        try:
            child.stdin.write(data)
            child.stdin.close()
        except (OSError, ValueError):
            pass  # the child ended or was killed: a broken pipe ends the writer

    def done(self):
        """True when no child is running."""
        return self.child is None or self.child.poll() is not None

    def stop(self):
        """Kill the child, close its pipe and reap it."""
        child, writer = self.child, self.writer
        self.child = self.writer = None
        if child is None:
            return
        child.kill()
        child.wait()
        writer.join(2)
        try:
            child.stdin.close()
        except (OSError, ValueError):
            pass
