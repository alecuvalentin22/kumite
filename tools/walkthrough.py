#!/usr/bin/env python3
"""A checked, step-by-step tour of a change. `walkthrough.py --help` names the commands.

It works from any folder: the package is found beside the folder of this file."""
import os
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True  # the kit may be part of the work tree that is looked at
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from kumite_walkthrough.cli import main
    sys.exit(main())
