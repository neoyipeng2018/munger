# Experiment 001: read-before-stop on large dossiers. Result

**Outcome: stopped early by the owner. Merged as a kept addition on the evidence below, not on a Win from the rule.**

## How the run ended

- **What was locked:** PREREG and FREEZE. The plain-main baseline arm ran in full: 6 cases × 5 runs.
- **Where it stopped:** the treatment arm's first attempt failed on an account usage limit, which is an infrastructure failure, not a run fault. After the limit reset, the three rate-limited slots were reset and the arm resumed. The owner then stopped the experiment to save time and cost, with 3 of the 30 treatment slots valid.
- **What that means:** the decision rule (read coverage, paired by case) was never run, and the merge criterion pre-registered on #106 was not tested. The owner chose to merge PR #16 on the evidence so far.

This departs from CONTEXT.md ("only wins merge into the baseline"), and is recorded here as such.

## Evidence

Cases are ~375–400k words in 106 reports each. In each case, one decisive fact is stated once, in an older or less prominent report. Missing it leads to the wrong verdict. Two cases are `buy`; four are `pass`.

| | Plain main (baseline arm) | Read-before-stop |
|---|---|---|
| Runs | 30 (5 per case, C01–C06) | 3 treatment runs (C01–C03) + 6 pilot runs (C01 and one pilot case) |
| Defensible verdicts | **6 / 30** (C01 2, C02 3, C03 1, C04 0, C05 0, C06 0) | **9 / 9** |
| Decisive fact cited | 2 / 30 | 9 / 9 |
| Reports read (mean) | ~9 of 106 | 50–106 of 106 |
| Cost per run | ~$0.65 | ~$3–5 |
| Wall time per run | ~1.5 min | ~4–7 min |

**Pilot behaviour:** in every pilot hook run on C01, the agent first wrote the wrong verdict and was blocked. It then read the remaining reports, found the fact and changed its verdict.

**What the evidence does not show:**
- Treatment runs exist for only half the cases, so the effect on C04–C06 is not measured.
- The pilot cases were built by the same process as the experiment cases.
- The hook costs about 5–7× per run and often forces context compaction.

## Kept-addition tag

**Compensating.** Sonnet at medium effort chooses to skim dossiers far larger than it reads unprompted, even with context to spare. The hook makes it read. Re-test it on newer models or higher effort before relying on it.

## Not done

- Experiment 002 (read-plan, PR #107): its PREREG was locked and its baseline reused 001's, but no treatment runs were made. The PR is closed unmerged. Abandoned once read-before-stop merged: see [002's RESULT](../002-read-plan/RESULT.md).
- Key-figure errors were 0 in all scored runs in the pilots. They were not re-scored for this result.
