# Security

## Reporting

Open a private security advisory on the hosting site. Please do not open a public issue for a vulnerability.

## In scope

- The install script (`install.py`).
- The context-fill guard (`guard/`).

## The guard is not a security boundary

The guard warns about context fill. It does not isolate, sandbox or protect anything, and must not be
relied on to stop a hostile actor.

A project's `.kumite/fillguard.json` can only lower the guard's warning limit, to 50,000 tokens at the lowest. It
cannot switch the guard off, block a prompt or give the guard words to print. Every other setting belongs in
your own file (named by `KUMITE_USER_CONFIG`, an absolute path) or in `FILLGUARD_OFF`, `FILLGUARD_WARN_TOKENS` and `FILLGUARD_BLOCK_TOKENS`.
