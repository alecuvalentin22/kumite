Loaded kit: 0.1.15

# Codex as the lead (EXPERIMENTAL)

Where this page and a skill differ, this page holds on Codex. Each place where it replaces a rule names that rule. All else in the skills holds as it is written.

`<kit>` is the kit checkout (the end of the skill `kumite` says how to find it). Write every path in a command as an absolute path.

## Approvals

The session stays in the sandbox `workspace-write`, with approvals on. Never advise the user to switch off either one. Git data and every folder beside the checkout are outside that sandbox, so these steps ask:

| Step | Asks for approval? |
|---|---|
| The scratch folder beside the checkout (`conduct.md`, "Around every action"), and each write in it | yes |
| The log and the intents in `.kumite/` of the user's checkout, where the session runs | no |
| The lead's worktree, once for each job: `git worktree add` | yes: it writes git data and a folder beside the checkout |
| The worktree of each unit: `git worktree add` | yes, as above |
| The check on the unchanged base | only if it writes outside the sandbox (a cache or a build folder in the worktree) |
| Start the implementer | yes: a Codex run cannot start inside the sandbox of another one |
| The commit | yes: it writes git data |
| The check on the committed sha | as on the base |
| Only with Claude added: a detached checkout of the reviewed sha | yes: `git worktree add --detach` |
| Start each reviewer | yes, as the implementer |
| The merge into the lead's branch | yes: it writes git data |

A fix round asks again for its own steps. Ask for one command at a time, and say in the request what it does.

Tell the user this before the first request:

- Approve each command once. Give no standing approval for any of them: they begin with `python3 <kit>/tools/run_limited.py`, with `git`, or with the check. A standing approval for the first one would let any command run outside the sandbox.
- An approved command runs outside the lead's sandbox. An approved check runs the code of the repository there.
- For a nested run, read `-s`, `-C` and `approval_policy="never"` in the request before you approve. They are what holds that run.
- With `approvals_reviewer = "auto_review"` in the Codex settings a model answers these requests and no person sees them. In a test it approved a commit, a push to a local remote and a write outside the folder. `approvals_reviewer = "user"` puts the person in charge.

If an approval is refused, stop that step and tell the user. Do not do it another way.

## The implementer

The lead writes the brief to a file: first the whole text of `.agents/kumite/agents/implementer.md`, then the brief of `quick-lane.md`, step 1. From the start the brief says: make no commit; `Commits: none`. `<folder>` is the worktree of the unit.

    python3 <kit>/tools/run_limited.py --minutes 60 --stdin <brief> --exit-file <answer>.exit -- codex exec -m <id> -s workspace-write --ignore-user-config -c 'approval_policy="never"' -c 'model_reasoning_effort="high"' -C <folder> -o <answer> -

The run can write in its worktree and in the temporary folders, and not in git data. Do not use Codex's own agent tool for this: its agents have the lead's sandbox, so each edit in the worktree would ask.

If the run does not start, do as "If the nested run does not start" below says, with this command. Only here, and only if the person chooses it, Codex's own agent tool may do the work instead: the implementer is a writing role.

## The commit

The lead commits, once for each run of the implementer. This replaces the condition in `docs/rare-cases.md`, part 3, to which `quick-lane.md`, step 4, points ("only if the deny is that agent's own tool list"); the rest of that part holds:

1. Read `git -C <folder> status` and the diff. A file outside the brief's list is reported and not committed.
2. Commit the implementer's files unchanged, each by its path: `git -C <folder> add <files>`, then `git -C <folder> commit`. Log who wrote the files and who committed them.
3. Run the check on the committed sha. That output goes to the reviewer. A failure goes back to the implementer; the lead does not repair it.

## The reviewer

The brief begins with the whole text of `.agents/kumite/agents/reviewer.md`. The reviewer always starts with this command (one exception: denied folders, below), never as an agent of Codex's own agent tool, which cannot be held read-only:

    python3 <kit>/tools/run_limited.py --minutes 60 --stdin <brief> --exit-file <answer>.exit -- codex exec -m <id> -s read-only --ignore-user-config -c project_doc_max_bytes=0 -c 'approval_policy="never"' -c 'model_reasoning_effort="high"' -C <folder> -o <answer> -

It is the command of `spar.md`, step 2, with three settings more. Leave none out: `-s read-only` alone does not hold, because a run that may ask for approval can get write access from an automatic reviewer.

- Denied folders: `-s read-only` replaces the user's own permission profile, and with it the folders which that profile denies. A user who has such folders names a READ-ONLY permission profile of their own. Then leave out `-s read-only` and `--ignore-user-config` (it drops the profile), and add `-c 'default_permissions="<profile>"'`. The other settings stay.
- With one reviewer, `<folder>` is the worktree of the unit, after `git -C <folder> rev-parse HEAD` printed the sha to review and `git -C <folder> status --porcelain` showed no change in a tracked file.
- Read `<answer>.exit` first. An exit code other than 0, no answer file or an empty one is `no valid review`, never a pass.
- The header of the run must show the model, `approval: never` and `sandbox: read-only`. If it does not, the review does not count.

### If the nested run does not start

Under a user's own permission profile a nested `codex exec` does not start, also after an approval: `sandbox_apply: Operation not permitted`. The approved command is still in the sandbox of that profile. On this error, or when a run ended with no answer:

1. Tell the user that the run did not start, with its error text.
2. Print the exact command with every path and the model id filled in, for the user to run in a second terminal. Give `<answer>` a new name: `run_limited.py` refuses an exit file that exists.
3. Wait until the new `<answer>.exit` is there. Then read it and `<answer>` by the same rules as above.

An agent that can write never counts as the read-only reviewer. With no answer the unit is not merged.

### One model family

With GPT models only there is one model family: one reviewer, no spar, and the report says "one model family".

## Claude as the second family (optional)

Only if the user asks for it and names the Claude model id: the models command prints none for Codex. Then `spar.md` holds, and `<folder>` of both sides is a clean detached checkout of the reviewed sha (`spar.md`, step 1), not the worktree of the unit. Start this command in that checkout:

    python3 <kit>/tools/run_limited.py --minutes 60 --stdin <brief> --exit-file <answer>.exit -- env CLAUDE_CODE_DISABLE_ATTACHMENTS=1 claude -p --model <id> --tools Read,Grep,Glob --strict-mcp-config --setting-sources "" --output-format json > <answer>

## The researcher

Do not start it. Codex was not seen to hold a run to web tools only, so each question gets the answer `not verified: read-only unavailable`.

## The merge

`git -C <lead worktree> merge --ff-only <reviewed sha>`, never in the user's checkout. Then stop, as `kumite.md`, step 7, says.
