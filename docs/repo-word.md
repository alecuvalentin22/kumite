# The user's word for a repository

The kit stops before anything leaves the machine. A user who wants a branch pushed or a pull request opened says so,
once for a task or for good for one repository. `tools/repo_word.py` answers one question before each act: does the
recorded word allow this act for this repository? If it does, the tool prints the command, aimed at that repository
only. It runs no act, writes no file and uses no network. `--help` has the acts, the options and the exit codes.

## For good: the standing word

1. `python3 <kit>/tools/repo_word.py text --remote <host>/<owner>/<repo>` prints the text.
2. The user fills it in and saves it as `.kumite/remote.md` in the main checkout. Worktrees use that file too.
   `examples/remote.md` is a filled one.
3. Add `.kumite/` to the ignore file. A file that git tracks is refused, and so is a link.

`Remote:`, `Word:`, `Allowed:` and `Branch prefix:` are needed; `Review bots:` and `Deploys:` are not. Each field
stands once, at the start of a line. A comma separates the parts of a list, with or without spaces. Ask with
`--standing`.

## For one task: the task word

The lead quotes the user in the log:

    - Word: <YYYY-MM-DD> <host>/<owner>/<repo> <act>[, <act>...]: "<the user's words>"

Ask with `--task-log <log.md> --word-line <n>`. Only line `<n>` counts, because a log lives longer than a task. One
`- Word:` line of another form anywhere in the log is exit 2.

## The acts

- `read` needs `--scope`. `pr`, what one pull request needs, is allowed by a word for any act; `repo`, the whole
  repository, only by a word that names `read`.
- `open-pr` does not hold `push-branch`: the word names each act.
- `merge`, `deploy` and the others that `--help` lists are never allowed, whatever the word says.

## What is checked

- Every fetch and push address of the remote, after the rewrite rules of git, is the recorded repository. Known forms:
  `https://`, `ssh://` and `user@host:owner/repo`, with no password. A port belongs to the host, also in `Remote:`
  (`<host>:<port>/<owner>/<repo>`); 443 with `https` and 22 with `ssh` are left out. An address with `?`, `#`, a
  backslash, white space or a bracket in it, or with a port that begins with 0, is no known form.
- `--remote` is a name, never an address, and no group of remotes (`remotes.<name>`) has that name.
- `GH_REPO` and `GH_HOST` name no other repository or host. With `GIT_DIR`, `GIT_COMMON_DIR`, `GIT_WORK_TREE`,
  `GIT_INDEX_FILE` or `GIT_CONFIG` set the answer is exit 2, since git then looks elsewhere.
- The branch has the prefix of the standing word and is no default branch. The sha is a commit that the checkout has.

After exit 0 for a push, ask the remote for its default branch and whether it is a fork, then run the command as it is.

## What it does not show

- Who saved the file, and whether the user said the words. The tool prints what it relied on.
- An act done without asking. Whether a pull request is your own: look before you edit one.
- A change between the answer and the act. Whether a push starts a deploy.
- What git's hooks, a credential helper, an ssh setting, a push option or `remote.<name>.vcs` do during the push: none
  of them is looked at.
- A trace that your own git settings turn on (`trace2.*`): git still writes it.
- A git that does not know `GIT_NO_LAZY_FETCH`: in a partial clone it may fetch a missing object.
