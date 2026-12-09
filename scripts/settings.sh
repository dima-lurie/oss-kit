#!/bin/sh
# Sets a GitHub repo's settings for an open-source project, through the GitHub CLI (gh, logged in as someone who
# administers the repo). Each step says what it set; a step that fails stops it, saying which. Running it again
# sets the same values, except the ruleset, which it creates only when no ruleset named protect-main exists.
#
#   scripts/settings.sh <owner>/<repo> [--checks "tests lint"]
#
# --checks names the status checks main requires, the names of your CI jobs; with none, main requires a pull
# request but no check.
set -eu

[ $# -ge 1 ] || { echo "usage: scripts/settings.sh <owner>/<repo> [--checks \"<check> ...\"]" >&2; exit 2; }
repo=$1; shift
checks=
while [ $# -gt 0 ]; do
  case $1 in
    --checks) checks=$2; shift 2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
command -v gh >/dev/null 2>&1 || { echo "gh is not installed: https://cli.github.com" >&2; exit 1; }
gh repo view "$repo" >/dev/null || { echo "cannot read $repo: is gh logged in, and does the repo exist?" >&2; exit 1; }
api="repos/$repo"

step() {
  label=$1; shift
  if "$@" >/dev/null 2>&1; then echo "set: $label"; else echo "failed: $label" >&2; exit 1; fi
}

# Merging: squash only, so main reads one commit per PR; branches go when merged; no wiki to keep in step.
step "squash merges only, branches deleted on merge, wiki off" \
  gh repo edit "$repo" --enable-squash-merge --enable-merge-commit=false --enable-rebase-merge=false \
  --delete-branch-on-merge --enable-wiki=false
# Security features GitHub offers free on a public repo.
step "secret scanning and push protection" \
  gh api -X PATCH "$api" -f 'security_and_analysis[secret_scanning][status]=enabled' \
  -f 'security_and_analysis[secret_scanning_push_protection][status]=enabled'
step "private vulnerability reporting (SECURITY.md points at it)" gh api -X PUT "$api/private-vulnerability-reporting"
step "Dependabot alerts" gh api -X PUT "$api/vulnerability-alerts"
# Workflows: a read-only token by default, and no run of an outside contributor's PR without a maintainer's approval.
step "workflow token read-only, and it approves no pull request" \
  gh api -X PUT "$api/actions/permissions/workflow" -f default_workflow_permissions=read \
  -F can_approve_pull_request_reviews=false
step "approval before any outside contributor's workflow runs" \
  gh api -X PUT "$api/actions/permissions/fork-pr-contributor-approval" -f approval_policy=all_external_contributors
# The labels the open issue forms set, which outsider-forms.yml reads.
step "label proposal" gh label create proposal --repo "$repo" --color C5DEF5 --force \
  --description "A proposal from anyone, through the Proposal form"
step "label bug" gh label create bug --repo "$repo" --color D73A4A --force \
  --description "A bug report from anyone, through the Bug report form"

# main: changed only through a pull request, never deleted or force-pushed, and with the checks named.
if gh api "$api/rulesets" --jq '.[].name' | grep -qx protect-main; then
  echo "kept: the ruleset protect-main, which exists"
else
  required=
  for check in $checks; do
    required="$required${required:+,}{\"context\": \"$check\"}"
  done
  rules='{"type": "deletion"}, {"type": "non_fast_forward"},
    {"type": "pull_request", "parameters": {"required_approving_review_count": 0, "dismiss_stale_reviews_on_push": false,
      "require_code_owner_review": false, "require_last_push_approval": false,
      "required_review_thread_resolution": false, "allowed_merge_methods": ["squash"]}}'
  [ -z "$required" ] || rules="$rules, {\"type\": \"required_status_checks\", \"parameters\": {
      \"strict_required_status_checks_policy\": false, \"required_status_checks\": [$required]}}"
  printf '{"name": "protect-main", "target": "branch", "enforcement": "active",
    "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}, "rules": [%s]}' "$rules" |
    step "the ruleset protect-main on the default branch" gh api -X POST "$api/rulesets" --input -
fi

cat <<EOF

Done. Left to do by hand, as GitHub offers no API for them:
  - Settings > General > Social preview: an image for links to the repo.
  - https://www.bestpractices.dev: register the project for the OpenSSF Best Practices badge, if you want it.
EOF
