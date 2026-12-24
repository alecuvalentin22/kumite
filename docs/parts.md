# Parts

Start here to find the file to read first. "Works alone" says whether the part is useful without the others.

| Part | What it is | Read first | Works alone |
|---|---|---|---|
| Skill: quick lane | the lead / implementer / reviewer workflow | `kit/skills/quick-lane.md` | yes, as instructions to an agent |
| Skill: correct | turns a repeated mistake into a check | `kit/skills/correct.md` | yes |
| Skill: handover | template for handing a session to a fresh one, and a focus folder that keeps a long feature's charter, log and next step | `kit/skills/handover.md` | yes |
| Skill: spar | two reviewers from different model families review one change and answer each other's findings | `kit/skills/spar.md` | needs two reviewer runs |
| Skill: arbiter | after a spar ends `merge: no` with a blocker or important finding open, one fresh agent sorts each open finding into fix, new unit, owner question or wrong | `kit/skills/arbiter.md` | needs a spar table |
| Skill: split | cuts a task into small units that merge alone and runs them as quick lanes in dependency order | `kit/skills/split.md` | yes |
| Skill: conduct | runs a feature's ready units in parallel under a cap and a load limit, with a failure ladder and a halt file | `kit/skills/conduct.md` | needs a unit table from split |
| Skill: budget | cost records for each agent run, a headroom check before each start, and a cost table at each checkpoint | `kit/skills/budget.md` | needs a focus folder or a standalone quick lane; `tools/cost_table.py` computes |
| Skill: oversee | one main session runs several features at once, one lead each, through Agora, with a portfolio, a cap on leads and units, a load rule, rulings and stops, and one owner inbox | `kit/skills/oversee.md` | needs a running Agora and focus folders; `tools/oversee_check.py` counts the caps (use page: `docs/oversee.md`) |
| Skill: integrate | a separate merger merges reviewed units in order and runs the full check once | `kit/skills/integrate.md` | needs reviewed units |
| Skill: kumite | the entry point: picks the route, works in a new worktree, reviews, and stops before any push or deploy | `kit/skills/kumite.md` | yes |
| Agent: implementer | works in its own worktree on the files in its brief | `kit/agents/implementer.md` | needs a brief from a lead |
| Agent: reviewer | read-only final review with labelled findings | `kit/agents/reviewer.md` | needs a change and a brief to read |
| Agent: researcher | answers one question from the public web with sourced quotes, with web tools only; judges nothing and changes nothing | `kit/agents/researcher.md` | needs a question, a version and the owner's recorded word in a brief |
| Guard | context-fill guard that warns early | `guard/` (use page: `docs/context-guard.md`) | yes, standard library only |
| Focus check | checks the intent lines of a focus folder (K1 to K5: form, pairing, new files, agent records, hand-back); K3 and K4 prove form, not truth, as `new files:` is the lead's statement (K3) or the agent's (K4) | `tools/focus_check.py` | yes, standard library only, run from the kit root |
| Kit version check | warns when a focus folder or a brief names an older kit than the installed one | `tools/kit_version_check.py` | yes, standard library only, read-only; needs a focus folder or a brief |
| Research check | looks for the quote and the version of a `fetched` claim on its source page; a `pass` shows that the quote is on the page and that the version is in the page text or the URL path (or the claim says `undated`), not that the quote supports the claim; `--help` and `CHANGELOG.md` have the conditions of each answer | `tools/research_check.py` | yes, standard library only, reads public pages over https, writes no file |
| Lead hand-over | prints the text of a lead's `HANDED-BACK` marker, says whether the old lead may be stopped and whether the next lead can work, records the stop in `inbox.md`, and prints the brief of the next lead | `tools/lead_handover.py` | yes, standard library only, run from the kit root; needs a focus folder and `ps`; it stops and starts nothing |
| Focus doctor | lists what is broken in a focus folder after a lead dies or hands over: agents and processes cut off, late lines, wrong numbers, times and hashes, merged units reported as not started, missing cost records, worktrees and scratch folders left behind; each with its next step | `tools/focus_doctor.py` | yes, standard library only, macOS and Linux, run from the kit root; needs a focus folder, `git`, `ps` and `lsof`; it writes nothing, and starts, stops and messages no agent |
| Repo word | says before one act (read, push a branch, open a pull request, edit its text) whether the user's recorded word allows it for this repository, and prints the command that is aimed at that repository only; it cannot see who wrote the word | `tools/repo_word.py` (use page: `docs/repo-word.md`) | yes, standard library only, no network, run from the kit root; needs `git` and a recorded word; it writes nothing and runs no act |
| Run usage | prints the real model and the tokens of one agent run, from its Claude Code transcript or its `codex exec --json` output (a Codex file names no model, so it prints `not_shown`) | `tools/run_usage.py` | yes, standard library only, read-only |
| Evidence table | builds the tables of an evidence page from raw records (the list of planned pairs, the outcome of each pair, the kept values of the list), and says whether page, records and list agree; it compares files, so it does not show that the records are true | `tools/evidence_table.py` | yes, standard library only; needs a folder with the three CSV files and a page with the two marker lines; writes only with `--write`, and only the page |
| Save answer | saves the final message of one agent run word for word in a new file, from the output of `codex exec -o`, of `claude -p --output-format json` or from a Claude Code transcript, and reads it back; with `--head` it also checks the `Head:` and `Commits:` lines of an implementer's report; it does not judge the answer | `tools/save_answer.py` | yes, standard library only, macOS and Linux; `--head` needs `git` |
| Describe | writes a pull-request description from an evidence file (runs with their commit, what was not run, conditions, open findings, limits, state), and checks a body against it: the record sections line by line, secrets, private values, a diff that was cut, mentions of the tools that made the change; a passed check prints a token; it does not show that the prose is right | `tools/describe.py` | yes, standard library only; needs an evidence file like `examples/evidence.json`; writes only the new file of `--out`, publishes nothing |
| Run limited | starts one command (a command-line reviewer side or an experiment script) with a time limit and an empty stdin unless a file is named, ends its whole process group, and, with `--exit-file`, writes its exit code to a file once the group has ended | `tools/run_limited.py` | yes, standard library only, macOS and Linux |
| Models reader | prints the model chosen for a role | `kumite_models/` (use page: `docs/models.md`) | yes, run from the kit root |
| Harness layers | per-tool front matter, hook files and composed files | `harnesses/` (use page: `docs/harnesses.md`) | no, they wrap the kit files |
| Installer | puts the kit into a project | `install.py` | no, it needs the other parts |
| Not verified | what each skill's text was run live and when, and what nobody checks | `docs/not-verified.md` | yes |

How to use the quick lane: `docs/quick-lane.md`. Example inputs: `examples/lane-brief.md`,
`examples/transcript-claude.jsonl`, `examples/evidence.json`. A filled standing word: `examples/remote.md`. Focus folder templates: `examples/focus/`.
