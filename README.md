# oss-kit

**Make a GitHub repo ready to be open source: the files, the workflows and the settings, in two commands.**

<div align="center">

[![Tests](https://github.com/dima-lurie/oss-kit/actions/workflows/tests.yml/badge.svg?branch=main&event=push)](https://github.com/dima-lurie/oss-kit/actions/workflows/tests.yml?query=branch%3Amain) [![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/dima-lurie/oss-kit/badge)](https://scorecard.dev/viewer/?uri=github.com/dima-lurie/oss-kit) [![OpenSSF Best Practices](https://www.bestpractices.dev/projects/18879/badge)](https://www.bestpractices.dev/projects/18879) [![CodeQL](https://github.com/dima-lurie/oss-kit/actions/workflows/codeql.yml/badge.svg?branch=main&event=push)](https://github.com/dima-lurie/oss-kit/actions/workflows/codeql.yml) [![License](https://img.shields.io/github/license/dima-lurie/oss-kit)](LICENSE)<br>
[![Units](https://github.com/dima-lurie/oss-kit/raw/badges/units.svg)](blueprint) [![Spec coverage](https://github.com/dima-lurie/oss-kit/raw/badges/spec.svg)](blueprint)

</div>

Making a repo public is easy. Making it ready for strangers takes more: a way to report a vulnerability privately, a contribution policy they find before they open a pull request, issue forms that keep outsiders' reports apart from your own work, code scanning, a supply-chain score, and settings that keep `main` safe. oss-kit holds all of it, written once, for any project on GitHub, in any language.

This repo uses its own kit.

<p align="center"><img src="assets/demo.svg" alt="Claude Code runs the oss-kit skill on a small repo: it looks at what is there, asks for a name, a description, an email, the pull request policy and a license, writes 12 files, and says what to do next" width="800"></p>
<p align="center"><sub>The skill on a new repo: a real session, both sides edited for length.</sub></p>

## What you get

**Files**, copied into your repo by `plugin/scripts/apply.sh`, with your project's name, owner and contact filled in:

| File | What it does |
|---|---|
| `README.md` | A skeleton: a tagline, badges (Scorecard, CodeQL, license), and the sections a visitor looks for |
| `SECURITY.md` | How to report a vulnerability privately, through GitHub's private vulnerability reporting, and what is covered |
| `CONTRIBUTING.md` | Who may contribute and how: proposals and bug reports as issues, pull requests by your rule |
| `CODE_OF_CONDUCT.md` | The Contributor Covenant 3.0, with your contact for reports |
| `.github/ISSUE_TEMPLATE/` | Two forms open to anyone, **Proposal** and **Bug report**, and blank issues off, with links to `CONTRIBUTING.md` and `SECURITY.md` |
| `.github/workflows/outsider-forms.yml` | Closes, with an explanation, an issue that someone without write access opens through any other form you add for yourself |
| `.github/workflows/lock-own-threads.yml` | Locks the issues and pull requests that people with write access open, so only they comment there |
| `.github/workflows/codeql.yml` | CodeQL code scanning on every PR, every push to main and weekly |
| `.github/workflows/scorecard.yml` | The OpenSSF Scorecard, its result published for the README's badge |
| `.github/dependabot.yml` | Dependabot moves the actions the workflows pin by commit, a week after each release |

Every action in the workflows is pinned to a commit, and every job holds only the permissions it needs.

**Settings**, applied by `plugin/scripts/settings.sh` through the GitHub CLI: squash merges only and branches deleted on merge; the wiki off; secret scanning and push protection; private vulnerability reporting; Dependabot alerts; a read-only workflow token; your approval before any outside contributor's workflow runs; the labels the open forms set; and a ruleset, `protect-main`, under which `main` changes only through a pull request, is never force-pushed or deleted, and requires the checks you name.

## Use it with Claude Code

oss-kit is a Claude Code plugin, from its own marketplace in this repo, which installs the latest release:

```
/plugin marketplace add dima-lurie/oss-kit
/plugin install oss-kit@oss-kit
```

Then ask Claude to make your repo open-source ready. The skill `/oss-kit:oss-kit` walks you through the steps below one at a time: it asks for your project's details, applies the files, helps you fill them in, sets the settings with your yes, and goes through the checklist before you make the repo public. The plugin puts the command `oss-kit` on the PATH: `oss-kit apply`, `oss-kit settings` and `oss-kit template`.

## Use it by hand

It needs git, the [GitHub CLI](https://cli.github.com) logged in as someone who administers the repo, and a POSIX shell (macOS or Linux).

```sh
git clone --branch release https://github.com/dima-lurie/oss-kit   # the latest release
oss-kit/plugin/scripts/apply.sh --repo path/to/your-repo --owner your-account --name "Your Project" --email you@example.com \
  --description "One line that says what it is."
# read what it wrote, fill in the README and SECURITY.md, commit and push, then:
oss-kit/plugin/scripts/settings.sh your-account/your-repo --check tests --dry-run   # says what it would change
oss-kit/plugin/scripts/settings.sh your-account/your-repo --check tests
```

- `apply.sh` never overwrites a file your repo already has. It names it instead, for you to merge by hand.
- `settings.sh --dry-run` reads the repo's settings and says of each whether a run would change it. It changes nothing.
- `settings.sh` can run again: it sets the same values. It creates the ruleset `protect-main` when it does not exist; when it does, a run with `--check` changes only the checks it requires, keeping every rule and bypass you set on it by hand, and a run without leaves it as it is.
- The checks you name are your CI jobs on GitHub Actions: `main` takes a check only when GitHub Actions posts it, so no other app can pass it under the same name.
- `--check` takes one name, and is given once for each: `--check tests --check "Analyze (python)"`.
- Add your languages to `codeql.yml` and your package ecosystem to `dependabot.yml`.
- Two things are left to do by hand, and `settings.sh` ends by naming them: a social preview image, set in GitHub's web UI, and the OpenSSF Best Practices badge, for a project registered at https://www.bestpractices.dev.

## Before you make the repo public

- Look through the whole history for what should not be public: secrets, private names, internal links. Secret scanning finds known secret formats only.
- Pick a license, and add it as `LICENSE` (https://choosealicense.com).
- Decide your contribution policy, and write it in `CONTRIBUTING.md`, before anyone can open a pull request.
- If a GitHub Project holds the board, make it public too, or the links to it lead nowhere.

## What is in this repo

| Path | What it holds | Ships with the plugin |
| --- | --- | --- |
| [`plugin/template/`](plugin/template/) | The files `apply.sh` copies into your repo | Yes |
| [`plugin/scripts/`](plugin/scripts/), [`plugin/bin/`](plugin/bin/) | `apply.sh`, `settings.sh` and the `oss-kit` command that runs them | Yes |
| [`plugin/skills/`](plugin/skills/), [`plugin/.claude-plugin/`](plugin/.claude-plugin/) | The skill that guides you, and the plugin's manifest | Yes |
| [`.claude-plugin/`](.claude-plugin/) | The marketplace that lists the plugin | No |
| [`blueprint/`](blueprint/) | oss-kit's design records, kept with [Blueprint](https://github.com/workbench-agents/blueprint) | No |
| [`.workbench.toml`](.workbench.toml), [`.githooks/`](.githooks/), [`tests/`](tests/) | The repo's tooling, [caliper](https://github.com/workbench-agents/caliper): issues, a board, commits, releases and the tests | No |
| [`assets/`](assets/), [`.bestpractices.json`](.bestpractices.json) | The README's demo, the repo's social preview image, and its answers for the OpenSSF Best Practices badge | No |

## Contributing

Proposals and bug reports are welcome as issues, through the **Proposal** and **Bug report** forms. See [CONTRIBUTING.md](CONTRIBUTING.md), and report a vulnerability privately, as [SECURITY.md](SECURITY.md) says.

## License

Apache-2.0.
