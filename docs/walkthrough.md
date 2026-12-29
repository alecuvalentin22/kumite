# The walkthrough

`tools/walkthrough.py` shows a person what a change did, stop by stop. An agent writes the tour, a JSON file; the
tool checks it against the real diff and then shows it. A tour that leaves out a hunk, names one that does not exist
or was written for another state of the change does not pass. The tool approves nothing, runs no command of a tour,
opens no link and calls no model. It needs Python 3.13 or later and git, nothing else.

The skill `kit/skills/walkthrough.md` tells an agent how to write a tour. `<kit>` is the kit root.

```
python3 <kit>/tools/walkthrough.py hunks --worktree
python3 <kit>/tools/walkthrough.py check tour.json
python3 <kit>/tools/walkthrough.py view tour.json
```

## Commands

Each command has `--help`, and each but `format` and `demo` has `--repo DIR`: a folder in the git work tree, the current one by
default. A flag is written in full; a shortened one is refused.

### `format`

Prints each field of a tour file with its type and rule, then the error codes. `--json` gives the same as one JSON
object, with the size limit and a small example.

Two optional fields of a stop help the reader. `goal` is the question that the reader can answer after the stop, on one
line. `example` holds `before` and `now`, or `given` and `yields`, shown as "Before", "Now", "Example" and "Result";
`given` may also stand with `before` and `now`, as what both start from, and so may `given` and `yields` together.

### `hunks`

Prints the source, the commit ids, the hash of the diff, the default path of the tour file and one line per hunk: old
lines, new lines, added, removed, kind, id. `--json` gives one JSON object. A change with no hunk is exit 0 with a
message. It takes exactly one selection:

| Selection | The change |
|---|---|
| `--base B` with `--head H` | from commit B to commit H |
| `--since B`, with or without `--head H` | since the branch left B, up to H (`HEAD` by default) |
| `--commit C` | one commit against its first parent; a first commit has none and is refused |
| `--worktree` | the work tree against `HEAD`, new files that git does not ignore included |
| `--staged` | the index against `HEAD` |

With `--worktree` git runs the clean filters that your settings or those of the repository define, as `git diff` does.

`--show ID` prints the id and the lines of that one hunk and nothing else, masked like every other output; the last line says how
many lines hold masked values, if any do. Give the id as `hunks` prints it, in single quotes for the shell: also one in
double quotes, which is a JSON string. `--diff-sha256 HASH` goes with it: the `diff_sha256` of the listing that the id
comes from. When the change is another one by now, nothing is shown: one `E-STALE` line, and exit 1. With `--worktree`
or `--staged` the flag is required; with commits it is optional. For an id that starts with `-`, write `--show='<id>'`. An id that is not in the
diff is exit 2. `--show` does not go with `--json`, and leaves out the `not compared:` lines. It knows no tour, so the
`masked_paths` of one hide nothing here.

A rename is two hunks: a removal and an addition. Each new, removed or mode-changed file, and each changed link or nested
repository, has a note with its mode and what it means. The command does not make the folder of the tour file.

### `check`

`check [FILE]` compares the tour with the change as it is now and prints one line when it passes, else the errors on
standard error. At most 200 errors are printed, then how many more there are.

For `check`, `render`, `approval` and `view`, FILE `-` is standard input. With no FILE the command takes the one tour in the git
folder of the work tree, and refuses when there is none or more than one.

### `render`

`render [FILE]` checks, then writes the tour as a document: `--md OUT` for markdown, `--html OUT` for one HTML page
with no script, or both. It refuses to write over the tour file, through a link or into the git folder. A document of a
worktree tour must be outside the work tree or ignored by git, or it would become part of the change. The folder must
exist.

A document has the title, the summary and the diagram, then a list of the stops as links with their risk and one line
each, the stops, "Approval", and at the end "Details": the source, the commit ids and the counts. The one line is the
`goal` of the stop, always whole. Without a goal it is the first sentence of the story, in which a line end (`\n` or
`\r\n`), with the spaces around it, becomes one space, cut to 160 characters. It ends with `…` whenever anything of the
story is left out, be it by the end of the sentence or by the 160 characters.

A stop says what changed and why, then shows the example and the code, then the findings and what to check by hand. A
risk has a colour beside its word in the page and, unless colours are off, in the full screen; markdown and the plain
viewer have the word.

The status reads `Complete: every piece of the change is explained` or `Not complete:` with the reason, and not
`READY`, which could pass for an approval. `Complete` needs a passed check and no open `blocker` or `important`
finding. When both hold and git was told not to look at a file, it reads `Complete: every compared piece of the change
is explained; 1 file was not compared`; such a file alone never makes it `Not complete`. After a failed check the
status and the hunks that no stop claims come before the list of the stops, and the errors stand under "Details": the
first 200, then how many more there are. A finding that belongs to no stop fails the check; it stands under
"Approval", as it does in `approval` and in both viewers.

On Windows an existing file is never replaced; when the second output is refused, the first stays written. Run
on Windows itself: not verified.

### `approval`

`approval [FILE]` checks, then prints as markdown what a person needs before approving. It holds the line `READY` or
`NOT READY`, a line that says that this approves nothing, the size of the change, the stops with their risk and open
findings, what to check by hand, and the commands for after the merge in the order of the tour. The problems, the hunks
that no stop claims and the notice of masked values come first, when there are any. The errors are also on standard error.

```
python3 <kit>/tools/walkthrough.py approval tour.json > approval.md
```

**Exit code 0 is not a go.** It means that the tour passed the check. With an open `blocker` or `important` finding the
output says `**NOT READY: 1 open blocker/important findings**` and the exit code is still 0. A script must read that
line, and a person decides.

A script goes by the exit code and by the status line, the first line with text under `## Approval`. It must not search
the whole text for `READY`: a command of the tour can hold that word. As with `render`, an output file inside the work
tree that git does not ignore becomes part of the change and makes a worktree tour stale, so write it to another place.

### `view`

`view [FILE]` checks, then shows the tour stop by stop. In a terminal it takes the full screen: the stops with their
risk on the left, the diff and the text on the right, and the parts of the tour above when it names any. It needs 80
columns and 24 rows, and says so in a smaller window; `--auto` waits meanwhile. When you open
the approval screen while the window is too small, `--auto` can go on from there without showing the diff of that stop:
go back to it with `p`. Long names in the diagram are cut with
`~` in every view, and nothing more is said about it; the tour file has them in full. Any other row that the terminal cannot show in full
ends with a `~` in its last column, and the status line then says so.
Without a terminal, without the curses module or with a terminal type that cannot do it, it prints lines instead; the
last two are said in one line on standard error. With FILE `-` the keys are read from the terminal.

| Flag | Does |
|---|---|
| `--plain` | prints one stop at a time and waits for a line |
| `--auto` | goes to the next stop by itself; where it cannot, a line says that it has no effect |
| `--auto-seconds N` | how long `--auto` shows a stop: 1 to 600, 20 by default |
| `--speak` | reads the heading and the story of each stop aloud, masked like what is shown |
| `--no-speak` | no speech in this run, also with `--speak`; the variable `KUMITE_NO_SPEECH=1` does the same |
| `--no-color` | no colours and no motion; the variable `NO_COLOR` does the same |
| `--popup` | shows it in a popup over the panes of tmux, and ends with the exit code from there |

`KUMITE_NO_MOTION=1` stops only the slow blinking of the parts of the current stop.

With `--plain` too, `--auto` works where the keys come from a terminal, but not on Windows: there only the full screen
has a timer. A line that you began to type is kept when the next stop comes.

```
python3 <kit>/tools/walkthrough.py view tour.json --plain --auto --auto-seconds 30
```

Speech is there on macOS only, with its command `say`. Elsewhere, or without `say`, `--speak` is refused with one
sentence and exit 2 before anything is shown, unless speech is turned off. Without `--speak` a tour starts silent, and
`s` turns speech on where it is there. With both `--auto` and speech the next stop comes when the text was read and the
stop has been on the screen for 5 seconds, or for the seconds of `--auto-seconds` when these are fewer. When no speech
could be started, the seconds of `--auto-seconds` count. A story cannot give `say` a command: `[[` is read as two single
brackets. In the text of a tour a word after `password =` is not masked, so it is also read aloud: see [Masking](#masking).
A `say` that still speaks is ended when you go to another stop and on every way out.

```
python3 <kit>/tools/walkthrough.py view tour.json --speak
```

`--popup` needs a tmux session with a terminal attached, and tmux 3.2 or later. The popup takes 90% of the window, so
the full screen needs a window of about 92 columns and 29 rows. What the viewer has for standard error comes when the
popup has closed, in the same words as without a popup, but a popup names the tour by its full path. `--popup` refuses
a path with a backslash, for tmux runs the command in your shell, and some shells read it otherwise. The tour is
checked once, in the popup, as the change is then. A popup has the environment of the tmux server; `PATH`, `HOME`,
`XDG_CONFIG_HOME`, `TMPDIR`, `NO_COLOR`, `KUMITE_NO_MOTION`, `KUMITE_NO_SPEECH` and the variables of git that the tool
reads are taken from the caller instead. Others, such as the language settings and those of Python, are not. When the command outside is
interrupted, the popup closes too; a viewer in it that does not end within a second is ended with SIGKILL. A popup that
does not start, or is closed from outside, is exit 2.

| Key, or line with `--plain` | Does |
|---|---|
| `n` (also right arrow; Enter with `--plain`) | next stop |
| `p` (also left arrow) | the stop before |
| `g`, a number, Enter (`--plain`: the number) | that stop |
| `a` | what to look at before approving, and the commands for after the merge |
| `u` | the problems, and the hunks that no stop claims |
| `j` `k`, `J` `K` | full screen: scroll the diff, scroll the text |
| `t` (full screen: also space) | start or stop going on by itself, where `--auto` works |
| `s` | speech on or off, where it is there; else a line says that there is none |
| `r` | reads this stop again, while speech is on |
| `q` | leave |

Ctrl-C leaves too. The terminal is put back on every way out, a signal that ends the program included.

### `demo`

Shows a small example with three stops, without a tour or a repository of your own. It makes a git repository with two
commits, checks the tour of that change like any other and shows it. It takes the flags of `view` and nothing else:
`--plain`, `--auto`, `--auto-seconds N`, `--speak`, `--no-speak`, `--no-color` and `--popup`. The exit code is that of
`view`.

```
python3 <kit>/tools/walkthrough.py demo
```

It works only in a temporary folder that it made itself. It removes only what it made itself. When you put a file into
that folder, or change one there, it removes nothing, says where the folder is and ends with 2. It cleans up after Ctrl-C
or a signal too. After SIGKILL or Ctrl-\ the folder stays. A signal during the removal does not change the exit code.
A change that leaves the size and both times (mtime and ctime) of a file as they were is not seen: that file is then
removed with the folder.
What is in the folder before its name is shown counts as made by the demo. Another program that changes names in that
folder while it is built or removed, for example by putting a link in place of a folder, is not guarded against: files
behind that link can be lost.

## Names

A path or id is shown as it is, or as a JSON string where it could pass for another one: with blanks at an end or side
by side, a backslash, a quote at the start, accents stored apart from their letter, or a character that the output
cannot write, that Python does not count as printable, or that is on a fixed list of invisible ones (`_UNSEEN` in
`kumite_walkthrough/model.py`). An invisible character outside these is shown as it is.

Two outputs of `render` whose names differ only by case, or by the way an accent is stored, count as one and are
refused, also when both files exist. The same holds for an output and the tour file. A name with a drive and no
separator after it, such as `D:out.md`, is refused as an output and as the tour file of `render`, and so is one with a
drive inside a later part.

## The copy of the index

For `worktree` and `staged` the tool works on a private copy of the index and removes it at the end. The copy goes to the temp
folder, or into the git folder when the temp folder is inside the work tree. Another program that puts a link in place of
that folder while the tool runs is not guarded against: the file `index` behind that link can be lost.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | passed |
| 1 | the tour failed a rule, or the change is not the one of `--diff-sha256`; standard error names each failure |
| 2 | wrong usage, or something could not be read, run or written |

When git takes too long, and on Ctrl-C, git is ended, with all it started that is still in its process group. A process
that left the group stays. On Windows only git itself is ended.

A closed terminal or popup (SIGHUP, SIGTERM) ends every command in the same way: git is ended, the temp files are
removed, and the exit code is 2, also in the middle of `view`. A signal that was ignored before, as `nohup` does, stays
ignored. After SIGKILL nothing is cleaned up: git, what it started and temp files can stay, and `say` reads its stop to the
end. In the viewer that prints lines the same goes for SIGQUIT (Ctrl-\). A signal in the very moment in which git or
`say` is started or a temp file is made can leave that one too.

A complaint of git during the diff is exit 2, also when git itself ends well. A message of git that may hold a secret is
not shown, only git's exit status; what the system says ends at the first `***`. A usage error does not repeat what was
typed.

Exit 2 is also an answer that could not be given in full, for example when the reader of a pipe closes it before the
end (`check | head`). It never means that the tour is wrong or right. In `view`, a closed pipe is a way to leave, like
`q`.

## Error codes

The rules run in five stages: the file (`E-JSON`), its fields and ids (`E-FIELD`, `E-ID`), the commits and the place
of the file (`E-REF`, `E-SELF`), the hash and the masked paths (`E-STALE`, then `E-MASK`), and the rest. A stage runs
only when the ones before it passed. After an error in the first four, `render`, `approval` and `view` show nothing.
After an error in the last they show the tour, marked `NOT READY`, with the problems and the unclaimed hunks first (a
document: marked `Not complete`, with the problems under "Details"), and end with 1.

| Code | Meaning |
|---|---|
| `E-JSON` | the input is empty, too big, not UTF-8, not one JSON object, or repeats a key |
| `E-FIELD` | an unknown or missing key, or a value of the wrong type, size or form |
| `E-ID` | an id used twice, a reference to an unknown id, or a tie that repeats or joins a part to itself |
| `E-REF` | base or head is not a commit here, or base is not HEAD now for worktree or staged |
| `E-SELF` | the tour file is an untracked file of the work tree it describes |
| `E-STALE` | diff_sha256 is not the hash of the diff now |
| `E-MASK` | an entry of masked_paths is not a changed path |
| `E-HUNK-UNKNOWN` | a stop names a hunk that is not in the diff |
| `E-HUNK-TWICE` | more than one stop claims the same hunk |
| `E-HUNK-UNCLAIMED` | no stop claims this hunk of the diff |
| `E-FOCUS` | the focus lines are not inside one hunk that the stop claims |
| `E-TEXT-PATH` | the text names a file or lines that are not in the diff |
| `E-FINDING` | a finding does not belong to exactly one stop that claims its path and line |

## Ready or not

`READY` means that the check passed and that the tour lists no open `blocker` or `important` finding. It says nothing
about findings that the writer left out, and it is no approval. A document says `Complete` or `Not complete` for the same two answers.

A line `not compared: <path>` names a file that is marked in git as assume-unchanged or skip-worktree. The tool did
not look at it, and it is not an error: look at such a file yourself.

## Masking

What is shown is masked, what is checked is not. Hidden are: the content of a file listed in `masked_paths` or with
the name of a secret file (`.env`, `*.pem` and others), and in other text the known forms of passwords, tokens and
keys. The output says how many lines hold masked values: lines of the tour and of the
change, each counted once, however often it is shown. The number is a hint: a line break other than `\n` is not counted
apart. File names and ids are never masked.

In the text of a tour (title, summary, headings, stories, findings) `password = word` and `--password word` are shown as
they are: to mask them would eat ordinary sentences. In the commands for after the merge and in the diff the word is
masked. Tokens of a known form, private key blocks and passwords in a URL are masked in the text of a tour too.

## Tabs

A tab is shown as four spaces, in the terminal and in the markdown and HTML documents. So a change from a tab to four
spaces, or back, looks the same on both sides. `git diff` shows it.

## Not verified

- Nothing was run on Windows. What git started there can go on after git was ended; elsewhere, a process that left
  git's group can.
- `--popup` was run by hand on tmux 3.8, and not again with the flags added later. tmux 3.2 itself was not run; the tests use stand-ins for tmux.
- Nobody has tried speech by ear. The tests use a stand-in for `say`, so none of them makes a sound.
- Masking hides what the fixed corpus of the tests holds (`tests/test_walkthrough_mask.py`). Beyond that it is best
  effort: a secret of another form is shown. The sure way to hide a file is `masked_paths`.
- A masked file that is renamed to an ordinary name is shown under the new name, unless that name is listed too.
- The check cannot tell whether a story is true, whether a risk is right, or whether every finding and command was
  copied. File names in the title, the summary and the text of a finding are not checked either.
- The content of a nested repository is not read; its hunk says so.
- Nothing enforces the rules of the skill, such as reading a diff as untrusted text.
