# Experiment 002: read-plan. Result

**Outcome: abandoned before any treatment run. Not merged.**

- **What it was:** a cheap variant of read-before-stop. A Stop hook that blocks once, lists the unread reports by year and document type, and does not require full reading. It was a side arm of experiment 001's spec (#106), not an experiment with its own spec.
- **What was locked:** PREREG and FREEZE, on branch `exp/002-read-plan` only (PR #107, closed unmerged). The baseline reused 001's plain-main runs. No treatment runs were made.
- **Why abandoned:** read-before-stop is now on `main` (experiment 001), and experiments build on the current harness. A cheaper way to get reading that `main` already forces has nothing to add on top of it.
