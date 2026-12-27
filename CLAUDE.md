# oss-kit

Makes a GitHub repo ready to be open source: template files, workflows and settings, shipped as shell scripts and a Claude Code plugin. Repo: https://github.com/dima-lurie/oss-kit

Agent contracts are numbered rules, each binding the agent in one area of the repo's tooling or its work with the user. They add to the agent's usual way of working and to any personal configuration it runs with, and win where they disagree.

The repo's tooling is [caliper](https://github.com/workbench-agents/caliper), at the version `.workbench.toml` pins, run by the caliper plugin (installed from the workbench marketplace) or with `uvx`; `caliper repo setup` writes most of `.githooks/` and `.github/`; the caliper plugin loads the contracts of that version into every session and subagent. The kit's own copies of `outsider-forms.yml`, `lock-own-threads.yml` and the Proposal and Bug report forms are kept in place of caliper's, as this repo uses its own kit.

One departure from caliper's contract gate, C4, which runs CI on Linux only, as the comment in `tests.yml`, a file caliper writes, still says: the tests also run on macOS, in `.github/workflows/kit.yml`, because the README says the kit's scripts run there. A PR merges only when that run and shellcheck's, in the same file, pass. **Enforced by:** nothing (judgement); `protect-main` requires neither.

The way-of-working rules, how the agent decides with the user, reviews and splits work, come from level (https://github.com/workbench-agents/level): level's plugin loads them, at the version `.workbench.toml` pins, into every session and subagent.
