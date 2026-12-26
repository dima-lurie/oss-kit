#!/bin/sh
# Sets a GitHub repo's settings for an open-source project, through the GitHub CLI (gh, logged in as someone who
# administers the repo). Each step says what it set; a step that fails stops it, saying which. Running it again
# sets the same values. The ruleset protect-main is created when it does not exist; when it does, a run with
# --checks or --check sets the checks it requires and keeps the rest of it, and a run without leaves it as it is.
#
#   scripts/settings.sh <owner>/<repo> [--checks "tests lint"] [--check "Analyze (python)"]... [--dry-run]
#
# --checks names the status checks main requires, separated by spaces; --check names one, which may hold spaces, and
# can be given again for each. They add up. The names are those of your CI jobs, which run on GitHub Actions: a check
# counts only when GitHub Actions posts it, so no other app can pass it. With none, main requires a pull request
# but no check.
#
# --dry-run reads what the repo has now and says of each setting whether a run would change it, and changes nothing.
set -euf

[ $# -ge 1 ] || { echo "usage: scripts/settings.sh <owner>/<repo> [--checks \"<check> ...\"] [--check \"<check>\"]... [--dry-run]" >&2; exit 2; }
repo=$1; shift
newline='
'
checks=  # one name a line, as a name can hold a space but no control character
dry_run=
# add_check <name>: adds a check to require. The x keeps a newline at the end of the name, which $(...) would drop.
add_check() {
  [ "$(printf '%s' "$1" | LC_ALL=C tr -cd '\001-\037\177'; echo x)" = x ] ||
    { echo "a check name holds no control character" >&2; exit 2; }
  checks="$checks${checks:+$newline}$1"
}
while [ $# -gt 0 ]; do
  case $1 in
    --checks|--check)
      case $1 in --checks) needs="--checks needs one check name or more" ;; *) needs="--check needs a check name" ;; esac
      [ $# -ge 2 ] && [ -n "$(printf '%s' "$2" | tr -d '[:space:]')" ] || { echo "$needs" >&2; exit 2; }
      # A flag here means the value was left out: taken as a name, it would turn --dry-run into a run.
      case $2 in --*) echo "$needs, not the flag $2" >&2; exit 2 ;; esac
      if [ "$1" = --check ]; then
        add_check "$2"
      else
        for check in $2; do
          # GitHub names a matrix job "Analyze (python)" and a called workflow's job "build / test". Taken apart, such
          # a name would require checks that never run, which blocks every merge.
          case $check in
            "("*|/) echo "--checks takes names without spaces; give one that holds a space to --check, as in --check \"Analyze (python)\"" >&2
              exit 2 ;;
          esac
          add_check "$check"
        done
      fi
      shift 2 ;;
    --dry-run) dry_run=1; shift ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
done
command -v gh >/dev/null 2>&1 || { echo "gh is not installed: https://cli.github.com" >&2; exit 1; }
gh repo view "$repo" >/dev/null || { echo "cannot read $repo: is gh logged in, and does the repo exist?" >&2; exit 1; }
api="repos/$repo"
# To anyone else GitHub answers "not found", or leaves fields out, for settings that are on.
if [ -n "$dry_run" ] && [ "$(gh api "$api" --jq .permissions.admin)" != true ]; then
  echo "cannot read the settings of $repo: gh is not logged in as someone who administers it" >&2; exit 1
fi

# step <label> <path> <jq> <command>...: runs the command that sets a setting. In a dry run it reads the setting at
# <path> instead, where <jq> says whether it is set already. "Not found" is how GitHub answers for a setting that is
# off or a label that is missing; any other failure to read stops the script. The label goes through printf, as echo
# would expand a backslash in it.
step() {
  label=$1; path=$2; is_set=$3; shift 3
  if [ -z "$dry_run" ]; then
    if "$@" >/dev/null 2>&1; then printf 'set: %s\n' "$label"; else printf 'failed: %s\n' "$label" >&2; exit 1; fi
  elif now=$(gh api "$path" --jq "$is_set" 2>&1); then
    case $now in
      *false*) printf 'would set: %s\n' "$label" ;;
      *) printf 'already set: %s\n' "$label" ;;
    esac
  else
    case $now in
      *"(HTTP 404)"*) printf 'would set: %s\n' "$label" ;;
      *) printf 'failed: reading: %s\n' "$label" >&2; exit 1 ;;
    esac
  fi
}

# Merging: squash only, so main reads one commit per PR; branches go when merged; no wiki to keep in step.
step "squash merges only, branches deleted on merge, wiki off" "$api" \
  '.allow_squash_merge == true and .allow_merge_commit == false and .allow_rebase_merge == false
    and .delete_branch_on_merge == true and .has_wiki == false' \
  gh repo edit "$repo" --enable-squash-merge --enable-merge-commit=false --enable-rebase-merge=false \
  --delete-branch-on-merge --enable-wiki=false
# Security features GitHub offers free on a public repo.
step "secret scanning and push protection" "$api" \
  '.security_and_analysis | .secret_scanning.status == "enabled" and .secret_scanning_push_protection.status == "enabled"' \
  gh api -X PATCH "$api" -f 'security_and_analysis[secret_scanning][status]=enabled' \
  -f 'security_and_analysis[secret_scanning_push_protection][status]=enabled'
step "private vulnerability reporting (SECURITY.md points at it)" "$api/private-vulnerability-reporting" .enabled \
  gh api -X PUT "$api/private-vulnerability-reporting"
# GitHub answers with no body when the alerts are on, and with "not found" when they are off.
step "Dependabot alerts" "$api/vulnerability-alerts" . gh api -X PUT "$api/vulnerability-alerts"
# Workflows: a read-only token by default, and no run of an outside contributor's PR without a maintainer's approval.
step "workflow token read-only, and it approves no pull request" "$api/actions/permissions/workflow" \
  '.default_workflow_permissions == "read" and .can_approve_pull_request_reviews == false' \
  gh api -X PUT "$api/actions/permissions/workflow" -f default_workflow_permissions=read \
  -F can_approve_pull_request_reviews=false
step "approval before any outside contributor's workflow runs" "$api/actions/permissions/fork-pr-contributor-approval" \
  '.approval_policy == "all_external_contributors"' \
  gh api -X PUT "$api/actions/permissions/fork-pr-contributor-approval" -f approval_policy=all_external_contributors
# The labels the open issue forms set, which outsider-forms.yml reads.
label_step() {
  step "label $1" "$api/labels/$1" "(.color | ascii_upcase) == \"$2\" and .description == \"$3\"" \
    gh label create "$1" --repo "$repo" --color "$2" --force --description "$3"
}
label_step proposal C5DEF5 "A proposal from anyone, through the Proposal form"
label_step bug D73A4A "A bug report from anyone, through the Bug report form"

# main: changed only through a pull request, never deleted or force-pushed, and with the checks named, each posted by
# GitHub Actions (integration 15368), so that another app cannot post a passing check under the same name.
actions=15368
required=
names=
IFS=$newline
for check in $checks; do
  # A quote or a backslash is escaped, for the JSON and for the jq program below, whose strings are written alike.
  check=$(printf '%s' "$check" | LC_ALL=C sed 's/[\\"]/\\&/g')
  required="$required${required:+,}{\"context\": \"$check\", \"integration_id\": $actions}"
  names="$names${names:+, }\"$check\""
done
unset IFS
checks_rule="{\"type\": \"required_status_checks\", \"parameters\": {
  \"strict_required_status_checks_policy\": false, \"required_status_checks\": [$required]}}"
rules='{"type": "deletion"}, {"type": "non_fast_forward"},
  {"type": "pull_request", "parameters": {"required_approving_review_count": 0, "dismiss_stale_reviews_on_push": false,
    "require_code_owner_review": false, "require_last_push_approval": false,
    "required_review_thread_resolution": false, "allowed_merge_methods": ["squash"]}}'
[ -z "$required" ] || rules="$rules, $checks_rule"
id=$(gh api "$api/rulesets?includes_parents=false" --paginate --jq '.[] | select(.name == "protect-main") | .id') ||
  { echo "failed: reading the repo's rulesets" >&2; exit 1; }
if [ -z "$id" ]; then
  printf '{"name": "protect-main", "target": "branch", "enforcement": "active",
    "conditions": {"ref_name": {"include": ["~DEFAULT_BRANCH"], "exclude": []}}, "rules": [%s]}\n' "$rules" |
    step "the ruleset protect-main on the default branch${names:+, requiring: $names}" "$api" false \
    gh api -X POST "$api/rulesets" --input -
elif [ -n "$checks" ]; then
  # Only the checks change: the rule that requires them is replaced, or added, and every other rule, the bypass list
  # and the enforcement stay as they are, so a re-run never undoes what was set on the ruleset by hand.
  rules=$(gh api "$api/rulesets/$id" --jq "{rules: (if any(.rules[]; .type == \"required_status_checks\")
    then .rules | map(if .type == \"required_status_checks\" then .parameters.required_status_checks = [$required] else . end)
    else .rules + [$checks_rule] end)}") || { echo "failed: reading the ruleset protect-main" >&2; exit 1; }
  if [ -n "$dry_run" ]; then
    now=$(gh api "$api/rulesets/$id" --jq '[.rules[] | select(.type == "required_status_checks")
      | .parameters.required_status_checks[].context | tojson] | join(", ")') ||
      { echo "failed: reading the ruleset protect-main" >&2; exit 1; }
    printf 'protect-main requires now: %s\n' "${now:-no check}"
  fi
  printf '%s\n' "$rules" | step "the checks protect-main requires, its other rules kept: $names" "$api/rulesets/$id" \
    "([.rules[] | select(.type == \"required_status_checks\") | .parameters.required_status_checks[]
      | {context, integration_id}] | sort) == ([$required] | sort)" \
    gh api -X PUT "$api/rulesets/$id" --input -
else
  echo "kept: the ruleset protect-main, which exists, as it is; --checks or --check would set the checks it requires"
fi

if [ -n "$dry_run" ]; then
  echo "Dry run: nothing was changed."
  exit 0
fi
cat <<EOF

Done. Left to do by hand, as GitHub offers no API for them:
  - Settings > General > Social preview: an image for links to the repo.
  - https://www.bestpractices.dev: register the project for the OpenSSF Best Practices badge, if you want it.
EOF
