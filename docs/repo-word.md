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

- Each line that `git remote get-url --all` prints for the remote, and the same with `--push`, is judged by itself as
  one address, after the rewrite rules of git, and must be the recorded repository. Of a configured address with a
  line feed in it, each printed line is judged; the configured value is not looked at.
- Known forms of such a line: `https://`, `ssh://` and `user@host:owner/repo`, with no password. A port belongs to the
  host, also in `Remote:` (`<host>:<port>/<owner>/<repo>`); 443 with `https` and 22 with `ssh` are left out. A line with
  `?`, `#`, a backslash, white space or a square bracket in it, or with a port that begins with 0, is no known form.
- `--remote` is a name, never an address, and no group of remotes (`remotes.<name>`) has that name.
- `GH_REPO` and `GH_HOST` name no other repository or host. With `GIT_DIR`, `GIT_COMMON_DIR`, `GIT_WORK_TREE`,
  `GIT_INDEX_FILE`, `GIT_OBJECT_DIRECTORY`, `GIT_ALTERNATE_OBJECT_DIRECTORIES`, `GIT_NAMESPACE`,
  `GIT_REFERENCE_BACKEND` or `GIT_CONFIG` set the answer is exit 2, since git then looks elsewhere.
- The branch has the prefix of the standing word (a task word sets none) and is no default branch. For `push-branch`
  the sha is a commit that the checkout has.

After exit 0 for a push, ask the remote for its default branch and whether it is a fork, then run the command as it is.

## What it does not show

- Who saved the file, and whether the user said the words. The tool prints what it relied on.
- An act done without asking. Whether a pull request is your own: look before you edit one.
- A change between the answer and the act. Whether a push starts a deploy.
- What git's hooks, a credential helper, an ssh setting, a push option or `remote.<name>.vcs` do during the push: none
  of them is looked at.
- A trace that your own git settings turn on (`trace2.*`): git still writes it.
- A git that does not know `GIT_NO_LAZY_FETCH`: in a partial clone it may fetch a missing object.
