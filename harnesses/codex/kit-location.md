
Codex. Before the first step read `.agents/kumite/lead.md` in the project: how a role starts, who commits, and what asks for approval. Where it and a skill differ, it holds.

Kit location. The kit root is the folder that holds `kumite_models/` and `tools/`; `<kit>` in a skill means this folder. The install does not
copy it, so use the kit checkout that was installed from, and run the command from anywhere with `PYTHONPATH` set to
that checkout: `PYTHONPATH=<kit checkout> python3 -m kumite_models show --harness codex --role <role> --project-dir <project folder>`.
If you do not know where the checkout is, ask the user.

Kit version. The `Kit:` value is the version of the kit this session loaded. A project copy has no manifest: write `Kit: copy (checkout <version>)`, with `version` from `.claude-plugin/plugin.json` in the kit checkout. With `copy` compare nothing, as `quick-lane.md`, "Roles", says, and say so. After an update of the kit checkout, install the skills again. Never write a version whose rules you are not running. If the manifest cannot be read, write `Kit: unknown (<reason>)`, never a guess.
