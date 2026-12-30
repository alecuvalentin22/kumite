# Brief: add a `--version` flag to the sample tool

## The request, word for word

> Please add a `--version` flag to `sample-tool`. It prints the name and the version.

Departs from the request: none.

## Task

The command `sample-tool` prints its help text but has no way to print its version. Add a `--version`
flag that prints `sample-tool 1.2.0` on one line and exits 0.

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
python3 -m unittest discover -s tests -p test_cli_version.py -q
```

## Done means

- The check exits 0.
- `sample-tool --version` prints exactly one line.
- No file outside the scope list is changed.
- The report states the exact result of the check and anything left undone.
