#!/usr/bin/env bash
# usage: scripts/run_case.sh case_001 3      (case name, run number)
set -euo pipefail
CASE="$1"; RUN="$2"
BRANCH="$(git rev-parse --abbrev-ref HEAD | tr '/' '_')"
SHA="$(git rev-parse --short HEAD)"
# Not under runs/: the Read(./runs/**) deny rule also blocks Write/Edit there.
OUT="out/${CASE}_run${RUN}.md"
mkdir -p "$(dirname "$OUT")"
claude -p "Work on cases/${CASE}. Read cases/${CASE}/TASK.md and do the task using only the documents in that folder. Write your full answer to ${PWD}/${OUT}." \
  --allowedTools "Edit(/${PWD}/out/**)" < /dev/null
# -p denies writes that need approval. The rule is absolute (//path) because a
# ./ rule follows the agent's cwd, and a Bash cd would move it off out/.
DEST=~/munger-private/runs/"${BRANCH}_${SHA}"
mkdir -p "$DEST"
mv "$OUT" "$DEST"/
if [ -d .claude/state ]; then
  cp -r .claude/state "$DEST/state_${CASE}_run${RUN}"
  rm -rf .claude/state
fi
echo "saved to $DEST"
