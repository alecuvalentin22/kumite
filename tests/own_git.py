"""Importing this module takes the variables away that send git to another repository or to another configuration.

A git hook, or a caller that works on another checkout, sets them. A test that then starts git works on the caller's
repository and not on its own. So each test file that starts git, or a tool that does, has `import own_git` at its top
level; tests/test_own_git.py finds a file without it. Every other GIT_ variable stays.
"""
import os

NAMES = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
         "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE")
PREFIX = "GIT_CONFIG"                      # GIT_CONFIG_GLOBAL, GIT_CONFIG_COUNT, GIT_CONFIG_KEY_0, ...

for _name in [name for name in os.environ if name in NAMES or name.startswith(PREFIX)]:
    del os.environ[_name]
