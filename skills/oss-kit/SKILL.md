---
name: oss-kit
description: "Guide the user through making a GitHub repo ready to be open source, or checking one that is: a security policy, a contribution policy, issue forms, code scanning, the OpenSSF Scorecard, Dependabot, and safe repo settings, applied with the oss-kit command. Use it when the user wants to open-source a repo, make it public, harden a public repo, or asks what a repo needs before going public."
---

# Making a repo ready to be open source

The `oss-kit` command copies the kit's files into a repo and sets the repo's GitHub settings. Walk the user through the steps below in order, one at a time, saying what each does before you run it. Change nothing on GitHub, and make nothing public, without the user's yes for that step.

## 1. Look before you change

- Which repo, and is it on GitHub yet (`gh repo view <owner>/<repo>`)? Public or private? Note what it already has: README, LICENSE, SECURITY.md, CONTRIBUTING.md, CODE_OF_CONDUCT.md, `.github/ISSUE_TEMPLATE/`, `.github/workflows/`, `.github/dependabot.yml`. `oss-kit apply` keeps every file the repo has, so say which ones it will leave alone.
- `gh` must be installed and logged in as someone who administers the repo (`gh auth status`).

## 2. Ask what the files need

Ask, in one message: the project's display name, a one-line description, the email for security and conduct reports, and the contribution policy (are pull requests from others welcome?). The owner and the repo's name come from `gh repo view`.

## 3. Apply the files

```bash
oss-kit apply --repo <path> --owner <owner> --name "<name>" --email <email> --description "<one line>"
```

Then go through what it wrote with the user:

- **README.md**: fill in the sections from what the project is; keep the badges.
- **SECURITY.md**: what ships to users and what builds it, and how soon they answer.
- **CONTRIBUTING.md**: their pull request policy, in their words.
- **`.github/workflows/codeql.yml`**: add the repo's languages to the matrix (python, javascript-typescript, go, java-kotlin, ruby, csharp, c-cpp, swift, rust). `build-mode: none` does not work for go, swift or Kotlin: give each of them a job of its own with `autobuild` (Swift's on `runs-on: macos-latest`), and leave the others at `none`.
- **`.github/dependabot.yml`**: add the repo's package ecosystem (pip, uv, npm, cargo, gomod, ...).
- **LICENSE**: if there is none, help them choose one (https://choosealicense.com); do not choose for them.
- A file the repo already had: compare it with the kit's copy (`oss-kit template` prints where it is) and suggest what to merge.

Commit on a branch and open a pull request, as the repo usually works.

## 4. Set the settings

After the files are on the default branch, settle which CI jobs main should require:

1. List the jobs in the repo's `.github/workflows/` whose workflow runs on `pull_request` or `pull_request_target`, the ones the kit added included. Name each as its check is named: by the job's `name`, or its id when it has none. A matrix job has one check for each combination, such as `Analyze (python)`, and a job that calls a reusable workflow has checks named `<job> / <job it calls>`. `gh pr checks <number>` on a recent pull request shows the names as GitHub has them; it also lists checks that are no job, such as `CodeQL`, which must not be required here.
2. Say which of them do not run on every pull request. A required check that never runs blocks the merge, so advise against requiring a job whose workflow has, under its pull request trigger:
   - `paths` or `paths-ignore`: it runs only when certain files change. Name those files.
   - `branches` or `branches-ignore` that leaves the default branch out.
   - `types` that lacks `opened`, or lacks `synchronize`: it does not run on a new pull request, or does not run again on new commits. The kit's own `lock` has only `opened`, so never require it.

   A job skipped by its own `if:` is different: GitHub counts it as passed. That holds only when its workflow runs.
3. Go through the jobs one by one: say what each checks, and ask whether main should require it. None is a valid answer; then leave out `--checks` and `--check`. When `protect-main` already requires checks, that keeps them: have the user remove them in GitHub's web UI.
4. Put the names the user picked into `--checks`, separated by spaces. Give each name that holds a space to a `--check` of its own, such as `--check "Analyze (python)"`; in `--checks` it would be taken for two checks that never run. Leave out the flag that has no name. A run sets all the checks `protect-main` requires, so name every one the user wants, the ones it requires already included.

Then run it with `--dry-run` first: it changes nothing, and says of each setting whether a run would change it. Show the user what would change, then, with their yes, run it without:

```bash
oss-kit settings <owner>/<repo> --checks "<the CI jobs main should require>" --check "<one whose name holds a space>" --dry-run
oss-kit settings <owner>/<repo> --checks "<the CI jobs main should require>" --check "<one whose name holds a space>"
```

It sets squash merges only, branches deleted on merge, the wiki off, secret scanning and push protection, private vulnerability reporting, Dependabot alerts, a read-only workflow token, approval before any outside contributor's workflow runs, the labels `proposal` and `bug`, and a ruleset `protect-main`. The checks must be GitHub Actions jobs: the ruleset takes a check only when GitHub Actions posts it. When `protect-main` already exists, a run with `--checks` or `--check` changes only the checks it requires and keeps the rest of it, and a run without leaves it alone.

## 5. Before the repo goes public

Go through these with the user; the visibility flip is theirs:

- The whole history holds no secret, private name or internal link. Secret scanning finds known formats only; search for what they know is sensitive (`git log -p -S '<word>'`).
- A license is in place.
- If a GitHub Project holds the board, it is made public too.
- After the flip: GitHub's web UI sets the social preview image; the OpenSSF Best Practices badge needs the project registered at https://www.bestpractices.dev; the Scorecard badge fills in after its first run on main.
