
Kit location. The models command needs the kit root, the folder that holds `kumite_models/`. A Copilot install does not
copy it, so use the kit checkout that was installed from, and run the command from anywhere with `PYTHONPATH` set to
that checkout: `PYTHONPATH=<kit checkout> python3 -m kumite_models show --harness copilot --role <role> --project-dir <project folder>`.
If you do not know where the checkout is, ask the user.
