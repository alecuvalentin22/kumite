
Kit location. The models command needs the kit root, the folder that holds `kumite_models/`. After a plugin install,
the kit root is five folders above this skill's folder, and the command runs from any folder:

`PYTHONPATH="${CLAUDE_SKILL_DIR}/../../../../.." python3 -m kumite_models show --harness claude-code --role <role> --project-dir <project folder>`

If `${CLAUDE_SKILL_DIR}` was not filled in, or that folder has no `kumite_models/`, find the kit root with a search for
`**/kumite_models/__main__.py` below the user's plugin folder, and use the folder two levels above that file as
`PYTHONPATH`. For a project install made with `install.py`, the kit root is the kit checkout that was installed from.
If it cannot be found, ask the user where the kit is.
