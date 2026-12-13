#!/usr/bin/env bash
# usage: scripts/run_case.sh case_001 3      (case name, run number)
set -euo pipefail
CASE="$1"; RUN="$2"
BRANCH="$(git rev-parse --abbrev-ref HEAD | tr '/' '_')"
SHA="$(git rev-parse --short HEAD)"
OUT="runs/${BRANCH}_${SHA}/${CASE}_run${RUN}.md"
mkdir -p "$(dirname "$OUT")"
claude -p "Work on cases/${CASE}. Read cases/${CASE}/TASK.md and do the task using only the documents in that folder. Write your full answer to ${OUT}."
DEST=~/munger-private/runs/"${BRANCH}_${SHA}"
mkdir -p "$DEST"
mv "$OUT" "$DEST"/
[ -d .claude/state ] && cp -r .claude/state "$DEST/state_${CASE}_run${RUN}" && rm -rf .claude/state
echo "saved to $DEST"
