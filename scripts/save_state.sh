#!/usr/bin/env bash
# Commits data/state.json to the `state` branch, creating the branch if needed.
set -euo pipefail
branch=state
src="$PWD/data/state.json"
tree="$(mktemp -d)/state"

git fetch -q --depth=1 origin "+refs/heads/$branch:refs/remotes/origin/$branch" 2>/dev/null || true
if git rev-parse --verify -q "refs/remotes/origin/$branch" >/dev/null; then
  git worktree add -q --detach "$tree" "origin/$branch"
  cd "$tree"
else
  git worktree add -q --detach "$tree"
  cd "$tree"
  git checkout -q --orphan "$branch-new"
  git rm -rfq .
fi
cp "$src" state.json
git add state.json
if ! git diff --cached --quiet; then
  git -c user.name="github-actions[bot]" \
      -c user.email="41898282+github-actions[bot]@users.noreply.github.com" \
      commit -qm "Record examined issues"
  git push -q origin "HEAD:refs/heads/$branch"
fi
