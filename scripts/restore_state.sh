#!/usr/bin/env bash
# Copies the files on the `state` branch into data/. Fails if the branch exists
# but can't be read, because an empty record would repeat emails.
set -euo pipefail
mkdir -p data
heads=$(git ls-remote --heads origin state)
if [ -n "$heads" ]; then
  git fetch -q --depth=1 origin state
  git archive FETCH_HEAD | tar -x -C data
fi
