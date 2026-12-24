# Security

## Reporting

Open a private security advisory on the hosting site. Please do not open a public issue for a vulnerability.

## In scope

- The install script (`install.py`).
- The context-fill guard (`guard/`).

## The guard is not a security boundary

The guard warns about context fill. It does not isolate, sandbox or protect anything, and must not be
relied on to stop a hostile actor.

A project's `.kumite/fillguard.json` can still switch the guard off for that project and, on Claude Code and
Codex, block prompts with low limits; look at it before you work in a repository of someone else. It cannot
give the guard words to print: the message texts count only in the user file.
