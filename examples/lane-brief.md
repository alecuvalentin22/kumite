# Brief: add a `--version` flag to the sample tool

## The request, word for word

> Please add a `--version` flag to `sample-tool`. It prints the name and the version.

Departs from the request: none.
Read against the request before the code: not needed, the change is easy to undo and touches no security, data or production.
(Where it is needed: by a reader of another model family; with only one family, by the single reviewer or the owner.)

## Task

The command `sample-tool` prints its help text but has no way to print its version. Add a `--version`
flag that prints `sample-tool 1.2.0` on one line and exits 0.

Workers: this unit starts no program with its own workers.
(Where a unit does, the brief carries the worker rules of `conduct.md`, "Launch", step 5: each gets a hard memory limit, read back before it works (`ulimit -v`, or Python's `resource.setrlimit`; macOS refuses a small one: `<kit>/docs/rare-cases.md`, part 8); each ends after a fixed number of jobs; a long run is first measured alone for about two minutes: memory per worker, and whether it grows; finished jobs are counted against the planned number, and fewer is no green run; results from a time when the machine did not answer do not count, red ones and timeouts included.)

## Scope

Change only these files:

- `sample_tool/cli.py`
- `tests/test_cli_version.py`

Base sha: `<the sha the worktree starts from>`.
Kit: <kit version, as the lead's kit-location text gives it>
Intent record: `<worktree>/.kumite/intents-<unit>-<run>.md` (one new file per run, never staged).

Do not edit any other file.

## Check

```
/usr/local/bin/python3.14 -m unittest discover -s tests -p test_cli_version.py -q
```

Programs that the check starts use the same interpreter, `/usr/local/bin/python3.14`.
Repeats: none, no test here depends on time, order or parallel work.

## Done means

- The check exits 0.
- `sample-tool --version` prints exactly one line.
- No file outside the scope list is changed.
- The report states the exact result of the check and anything left undone.
