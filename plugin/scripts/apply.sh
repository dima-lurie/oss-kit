#!/bin/sh
# Copies oss-kit's template into a repo, filling in its placeholders. It never overwrites a file the repo already
# has: it names it instead, so you can merge the two by hand. Run from anywhere:
#
#   plugin/scripts/apply.sh --repo <path> --owner <github-owner> --name <project name> --email <contact email> \
#                           [--slug <repo-name>] [--description <one line>]
#
# --slug defaults to the folder's name. Prints what it wrote and what it kept, then what to do next.
set -eu

kit=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
repo='' owner='' name='' email='' slug='' description=''
while [ $# -gt 0 ]; do
  case $1 in
    --repo) repo=$2 ;;
    --owner) owner=$2 ;;
    --name) name=$2 ;;
    --email) email=$2 ;;
    --slug) slug=$2 ;;
    --description) description=$2 ;;
    *) echo "unknown argument: $1" >&2; exit 2 ;;
  esac
  shift 2
done
[ -n "$repo" ] && [ -n "$owner" ] && [ -n "$name" ] && [ -n "$email" ] || {
  echo "usage: plugin/scripts/apply.sh --repo <path> --owner <github-owner> --name <project name> --email <contact email> [--slug <repo-name>] [--description <one line>]" >&2
  exit 2
}
[ -d "$repo" ] || { echo "no such folder: $repo" >&2; exit 2; }
repo=$(CDPATH='' cd -- "$repo" && pwd)
[ -n "$slug" ] || slug=$(basename -- "$repo")
[ -n "$description" ] || description="One line that says what $name is."

# A value goes into sed's replacement: escape what sed reads there (\, & and the delimiter |).
escape() { printf '%s' "$1" | sed 's/[\\&|]/\\&/g'; }
script="s|{{OWNER}}|$(escape "$owner")|g; s|{{REPO}}|$(escape "$slug")|g; s|{{NAME}}|$(escape "$name")|g"
script="$script; s|{{EMAIL}}|$(escape "$email")|g; s|{{DESCRIPTION}}|$(escape "$description")|g"

written='' kept=''
cd "$kit/template"
for file in $(find . -type f | sed 's|^\./||' | sort); do
  if [ -e "$repo/$file" ]; then
    kept="$kept $file"
    continue
  fi
  mkdir -p "$(dirname -- "$repo/$file")"
  sed "$script" "$file" >"$repo/$file"
  written="$written $file"
done

echo "Written:"; for f in $written; do echo "  $f"; done
if [ -n "$kept" ]; then
  echo "Kept, as the repo already has them (compare with $kit/template/ by hand):"
  for f in $kept; do echo "  $f"; done
fi
cat <<EOF

Next:
  1. Read what was written: fill in the README, say what SECURITY.md covers, and add your languages to
     .github/workflows/codeql.yml and your package ecosystem to .github/dependabot.yml.
  2. Add a LICENSE if the repo has none (https://choosealicense.com).
  3. Commit and push, then run: $kit/scripts/settings.sh $owner/$slug
EOF
