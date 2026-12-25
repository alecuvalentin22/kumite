# The inputs of a gate

A gate can run for a long time and then stop because one of its inputs is old: a spec was corrected, and the gate still
holds the sha256 of the text before. `tools/gate_inputs.py` compares the declared inputs with the real ones before
anything slow starts. It only reads, writes no file and uses no network; the last section has the limits of that.

## The pins file

One JSON file names the inputs. Each key is needed, and no other key is allowed. A path is absolute, or relative to the
folder that holds the pins file. Of a link to a pins file, that is the folder of the file itself. A pins file with more
than one name (a hard link) is refused with exit 2.

```json
{
  "version": 1,
  "repo": "../worktree",
  "base": "<base sha>", "head": "<head sha>",
  "files": {"spec.md": "<sha256 of spec.md>"},
  "addenda": {"addendum-1.md": "<sha256 of addendum-1.md>"},
  "go": {"file": "log.md", "line": "- Go: gate for <head sha>"},
  "environment_check": "the gate runs on this machine, in the same environment"
}
```

- `repo`, `base`, `head`: HEAD is the head, the worktree is clean (an untracked file counts), and the base is an
  ancestor of the head. The worktree and then HEAD are read again as the last two checks, each only if it held the
  first time. Both shas have 40 digits. Keep the pins file outside the worktree, or in an ignored folder.
- `files`: each file has this sha256; at least one is named. `addenda`: the same, and not empty; write `{}` for none.
- `go`: the file holds this exact line, as a whole line, and the full head sha is in it. A go for another head is
  refused, and so is a line that names a second full sha.
- `environment_check`: the same form. It is the record that the unit's check ran once in the gate's own environment on
  this head.

A gate without a go or an environment check writes the reason as a string. Printed: `<key>: not checked: <reason>`.

## First in a gate script

```sh
python3 <kit>/tools/gate_inputs.py gate-pins.json || exit
```

## Exit codes (`exit` alone hands them on)

- 0: every pin holds. This is not a gate result; it says only that the gate may start.
- 1: a pin does not hold, an input is missing or unreadable, or git fails. Each has a line: expected and found.
- 2: a usage error, a pins file that cannot be read or has another form, or a line that could not be written.

The tool never changes a pin. Read what changed, correct the pin by hand, and run it again after any change.

## What it does not show

- Whether the go is really the user's, or was taken back on another line.
- A change after the answer, one that goes away and back during the check (a HEAD that returns), a second name of the
  pins file made after its look, or an edit of the same size and old time in the same second as git's own look.
- An ignored file, one that git must not look at (`assume-unchanged`), and a new mode if `core.fileMode` is false.
- A trace of git (`trace2.*`) is switched off. With a split index git can still set the time of its shared index file.
- An old git: without `GIT_NO_LAZY_FETCH` it may fetch a missing object in a partial clone, and one that takes
  `core.fsmonitor` only as the path of a program may start a program with the name `false`.
- Git filters are switched off as they are configured when the check begins. One that is added during the check can run.
  With a filter off (LFS is one), git can show such a file as changed after a fresh checkout: exit 1.
