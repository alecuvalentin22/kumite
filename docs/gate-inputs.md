# The inputs of a gate

A gate can run for a long time and then stop because one of its inputs is old: a spec was corrected, and the gate still
holds the sha256 of the text before. `tools/gate_inputs.py` compares the declared inputs with the real ones before
anything slow starts. It only reads, writes no file and uses no network.

## The pins file

One JSON file names the inputs. Each key is needed, and no other key is allowed. A path is relative to the folder of
the pins file, or absolute.

```json
{
  "version": 1,
  "repo": "../worktree",
  "base": "<base sha>",
  "head": "<head sha>",
  "files": {"spec.md": "<sha256 of spec.md>"},
  "addenda": {"addendum-1.md": "<sha256 of addendum-1.md>"},
  "go": {"file": "log.md", "line": "- Go: gate for <head sha>"},
  "environment_check": "the gate runs on this machine, in the same environment"
}
```

- `repo`, `base`, `head`: HEAD is the head, the worktree is clean (an untracked file counts), and the base is an
  ancestor of the head. Both shas have 40 digits. Keep the pins file outside the worktree, or in an ignored folder.
- `files`: each file has this sha256. At least one is named.
- `addenda`: the same, and the file is not empty. Write `{}` if there is none.
- `go`: the file holds this exact line, as a whole line, and the full head sha is in it. A go for another head is
  refused.
- `environment_check`: the same form. It is the record that the unit's check ran once in the gate's own environment on
  this head.

A gate that has no go or no environment check writes the reason as a string, as in the example. The tool prints
`environment_check: not checked: <reason>`.

## First in a gate script

```sh
python3 <kit>/tools/gate_inputs.py gate-pins.json || exit
```

`exit` alone hands on the exit code of the tool.

## Exit codes

- 0: every pin holds. This is not a gate result; it says only that the gate may start.
- 1: a pin does not hold. Each one has its line, with what was expected and what was found. A missing or unreadable
  input and a git that fails are here too.
- 2: a usage error, a pins file that cannot be read or has another form, or a line that could not be written.

The tool never changes a pin. Read what changed, correct the pin by hand, and run it again after any change.

## What it does not show

- Whether the go is really the user's, or was taken back on another line.
- A change after the answer, an ignored file, and a file that git was told not to look at (`assume-unchanged`).
- With a git filter (LFS is one): its program is not started, so git can show such a file as changed after a fresh
  checkout. The answer is then exit 1.
