"""k-walkthrough: a checked, step-by-step tour of a change (stdlib only)."""


class Problem(Exception):
    """A failure with a message for the user. Library code raises it; only cli.py turns it into an exit code."""
