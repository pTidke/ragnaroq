#!/usr/bin/env bash
# Prints tested=true when the commit checked out is the merge of a pull request whose last run of checks.yml
# passed on these very files, and tested=false in every other case, also when GitHub gives no answer.
#
# That run tested the branch merged into the `main` of its time. The files are surely the same only when the
# branch held all of `main` at the merge, and the merge changed nothing: both are asked of git here.
# Needs the whole history, and a GH_TOKEN that may read the runs.
set -euo pipefail

tested=false
if head=$(git rev-parse --quiet --verify 'HEAD^2') &&
  git merge-base --is-ancestor 'HEAD^1' "$head" &&
  git diff --quiet "$head" HEAD; then
  runs="repos/$GITHUB_REPOSITORY/actions/workflows/checks.yml/runs"
  last=$(gh api "$runs?head_sha=$head&event=pull_request&per_page=1" --jq '.workflow_runs[0].conclusion') || last=
  if [ "$last" = success ]; then tested=true; fi
fi
echo "tested=$tested"
