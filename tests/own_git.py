"""Importing this module takes every GIT_ variable away that the caller has set.

Such a variable can send git to another repository, configuration or ref store, or change the form of a new repository. A
git hook, or a caller that works on another checkout, sets some. A test that then starts git works on the caller's
repository and not on its own. So each file tests/test*.py starts, below its docstring, with the four lines that
tests/test_own_git.py holds as START, whether it starts git or not. What a test
sets after that stays.

The files of guard/tests are left out: they belong to the guard, which works alone in another repository, without this
file. Run them without these variables.
"""
import os

for _name in [name for name in os.environ if name.startswith("GIT_")]:
    del os.environ[_name]
