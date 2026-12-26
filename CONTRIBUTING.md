# Contributing

## Terms

Inbound equals outbound: contributions are licensed under the MIT licence of this project. There is no CLA.

## Notice rule

Text copied or closely adapted from anyone needs their notice in `THIRD_PARTY_NOTICES.md` in the same
pull request. An idea needs only an "Inspired by" line in the README.

## The /correct rule

A repeated mistake becomes a check, proven on the real past case.

A ledger row of kind mistake closes with the name of its check, or with the words `text only`.

## Release checklist

Do the steps in order. Put no pipe behind a command whose exit code counts: the pipe hides a failure.

1. Stop unless this prints `one address`. It does not print the address, since that can hold a password. A group of remotes named `origin` stops it too, because git 2.56.1 pushes to the members of the group.
   `{ git config --get remotes.origin >/dev/null; [ $? -eq 1 ]; } && a=$(git remote get-url --all origin && echo x) && b=$(git remote get-url --push --all origin && echo x) && [ "$a" = "$b" ] && [ "$(printf '%s' "$a" | wc -l)" -eq 1 ] && echo one address`
   Push a branch (`git push --no-follow-tags --no-recurse-submodules origin "<sha>^{commit}:refs/heads/<branch>"`; a bare sha can mean a ref with that name) and wait until CI is green on it, on every
   Python of `.github/workflows/ci.yml`. The newest Python release must be in that list. The green run must be of the very
   sha that you release; after a new commit start again here.
2. Push the release branch in the same way. Read the remote ref back (`git ls-remote origin refs/heads/<branch>`):
   it must show that sha. In every readback a line counts only with the exact full ref name.
3. Only then push the tag (`git push --no-follow-tags --no-recurse-submodules origin refs/tags/<tag>:refs/tags/<tag>`). Read it back
   (`git ls-remote origin "refs/tags/<tag>" "refs/tags/<tag>^{}"`): the `^{}` line, or the only line if there is just one, must show that sha.
4. Only then make the release from that tag.

## Pull request template

> Does this change copy or closely adapt text from anyone? If so, their notice is in
> `THIRD_PARTY_NOTICES.md` in this pull request; an idea needs only an "Inspired by" line in the README.
> Does it fix a repeated mistake? If so, it adds a check, proven on the real past case (the `/correct` rule).

## Report a bug

Use the issue forms in `.github/ISSUE_TEMPLATE/`: a bug report, skill feedback (one finding per issue) or a
feature request. To fill in the versions, run `python3 tools/report.py`. It drafts the report on your
machine, masks secrets and home paths, uses no network and posts nothing. Read the draft, then paste it.
For a security problem, use private reporting described in `SECURITY.md`, not an issue.
