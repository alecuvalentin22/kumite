
Kit location. The kit root is the folder that holds `kumite_models/` and `tools/`; `<kit>` in a skill means this folder. A Copilot install does not
copy it, so use the kit checkout that was installed from, and run the command from anywhere with `PYTHONPATH` set to
that checkout: `PYTHONPATH=<kit checkout> python3 -m kumite_models show --harness copilot --role <role> --project-dir <project folder>`.
After a plugin install the plugin folder is the kit root: search for `**/kumite_models/__main__.py` below the Copilot plugin folder
and use the folder two levels above that file. If more than one folder matches, ask the user which one. If you do not know where the kit is, ask the user.

Kit version. The `Kit:` value is the version of the kit this session loaded: `version` in `.github/plugin/plugin.json` in the kit root. Never write a version whose rules you are not running. A project copy made with `install.py` has no manifest: write `Kit: copy (checkout <version>)`; the kit root is the kit checkout. A copy is never called stale, and the checkout's version is never written as the `Kit:` value. Where Copilot records the installed version is not verified, so a plugin install is compared with no install record; the `Loaded kit:` lines of its loaded skills are compared (`quick-lane.md`, "Roles"). If the manifest cannot be read, write `Kit: unknown (<reason>)`, never a guess.
