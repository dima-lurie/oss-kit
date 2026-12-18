# oss-kit

Makes a GitHub repo ready to be open source: template files, workflows and settings, shipped as shell scripts and a Claude Code plugin. Repo: https://github.com/dima-lurie/oss-kit

This repo keeps its design in Blueprint records in `blueprint/`; they change only through the `blueprint` command (the Blueprint plugin, from the workbench marketplace).

Agent contracts are numbered rules with a why, each binding the agent in one area of the repo's tooling or its work with the user. They add to the agent's usual way of working and to any personal configuration it runs with, and win where they disagree.

The repo's tooling is [caliper](https://github.com/workbench-agents/caliper), at the version `.caliper.toml` pins, run by the caliper plugin (installed from the workbench marketplace) or with `uvx`; `caliper repo setup` writes them into `.caliper/contracts/`, and most of `.githooks/` and `.github/`; the caliper plugin loads the contracts into every session and subagent, through their index `.caliper/CONTRACTS.md`. The kit's own copies of `outsider-forms.yml`, `lock-own-threads.yml` and the Proposal and Bug report forms are kept in place of caliper's, as this repo uses its own kit.

The way-of-working rules, how the agent decides with the user, reviews and splits work, come from level (https://github.com/workbench-agents/level): `level repo setup` writes them into `.level/`, pinned in `.level.toml`, and level's plugin loads them into every session and subagent.
