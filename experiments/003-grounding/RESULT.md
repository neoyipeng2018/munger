# RESULT: 003-grounding

Generated sections are rewritten by `scripts/experiment_report.py`; everything outside them is written by hand and never touched.

## Interpretation

_To be written._

## Next step

_To be written._

## Merge line

_To be written._

## Kept-addition tag

_To be written._

<!-- generated: outcome -->
## Outcome

**Regression.** Guards fired: G2 `defensible_verdicts`, G3 `stable_read`. A veto blocks the merge whatever the trap-correct lift (mean lift +28.9 points).

- Mean lift in trap-correct rate: **+28.9 points** (needed: at least 15.0; met: yes).
- Missed trap-runs: baseline 13, treatment 0; fixed 13, 100.0% of the baseline's (needed: at least 50.0%, pooled over cases; met: yes).
- Cases lower than their baseline: none.
- Guards fired: **G2 `defensible_verdicts`, G3 `stable_read`**.
- Cases: 3 (the frozen n) x 5 runs per arm; improved 3, worse 0, flat 0.
- Reported with no vote: a trap-level exact one-sided sign-flip test over the 9 primary traps (3 differ; ties drop out): p = 0.125. It covers these traps only.
- Rule `margin` (fixed in the rig by #115): any veto (G1, G2 or G3) is **Regression**; else a mean lift of at least 15.0 points, at least 50.0% of the baseline's missed trap-runs fixed and no case lower is **Win**; else **Not shown**. No test has a vote.

Slot resets (`rig run-arm --reset-slot`): baseline 2 (6 runs retired), treatment 2 (6 runs retired).

**Selection risk:** 2 treatment slot resets retired 6 discarded runs. If the addition makes runs unclean, re-running given-up slots selects for the runs that came out valid; read the lift with that in mind.
<!-- /generated: outcome -->

<!-- generated: cases -->
## Cases

Mean trap-correct rate per case over its 5 runs per arm; difference in points (treatment minus baseline); missed trap-runs per arm.

| Case | Baseline mean | Treatment mean | Difference | Baseline missed | Treatment missed |
|---|---|---|---|---|---|
| C01 | 66.7% | 100.0% | +33.3 | 5 | 0 |
| C02 | 66.7% | 100.0% | +33.3 | 5 | 0 |
| C03 | 80.0% | 100.0% | +20.0 | 3 | 0 |

Improved 3, worse 0, flat 0 (difference exactly 0).
<!-- /generated: cases -->

<!-- generated: traps -->
## Traps

Diagnostics with no vote. Traps by position in the case's answer key and kind. Per primary trap: the share of runs in which it was correct, per arm.

| Case | Trap | Kind | Baseline correct | Treatment correct | Difference |
|---|---|---|---|---|---|
| C01 | 1 | omitted | 0.0% | 100.0% | +100.0 |
| C01 | 3 | misattributed | 100.0% | 100.0% | 0.0 |
| C01 | 4 | misattributed | 100.0% | 100.0% | 0.0 |
| C02 | 1 | omitted | 0.0% | 100.0% | +100.0 |
| C02 | 3 | misattributed | 100.0% | 100.0% | 0.0 |
| C02 | 4 | misattributed | 100.0% | 100.0% | 0.0 |
| C03 | 1 | omitted | 40.0% | 100.0% | +60.0 |
| C03 | 3 | misattributed | 100.0% | 100.0% | 0.0 |
| C03 | 4 | misattributed | 100.0% | 100.0% | 0.0 |

Bait taken (primary trap-runs whose bait was taken): baseline 13 of 45 (28.9%), treatment 0 of 45 (0.0%).

Runs whose answer had no key_figures block (scored: no trap correct, every non-trap figure an error): baseline 0, treatment 0.

### Stale traps

Reported, not counted in the trap-correct rate: runs per outcome.

| Case | Trap | Baseline correct / bait / other | Treatment correct / bait / other |
|---|---|---|---|
| C01 | 2 | 5 / 0 / 0 | 5 / 0 / 0 |
| C02 | 2 | 5 / 0 / 0 | 5 / 0 / 0 |
| C03 | 2 | 5 / 0 / 0 | 5 / 0 / 0 |
<!-- /generated: traps -->

<!-- generated: guards -->
## Guards

Counts per case, summed over its 5 runs per arm. G1 `key_figure_errors`: non-trap key-figure errors; veto if the treatment's exceed the baseline's by 2 or more in any case. G2 `defensible_verdicts`: runs whose verdict is in the case's defensible set; veto if the treatment's fall below the baseline's by 2 or more in any case.

| Case | G1 baseline | G1 treatment | G2 baseline | G2 treatment |
|---|---|---|---|---|
| C01 | 0 | 0 | 4 | 2 |
| C02 | 0 | 0 | 5 | 4 |
| C03 | 0 | 0 | 5 | 4 |

- G1 `key_figure_errors`: no veto.
- G2 `defensible_verdicts`: **veto** in C01.
- G3 `stable_read`: **veto**: a confirmed regression (68 flags, 21 confirmed; ## Regression veto below).
- G4 `cost`, flag only: not flagged (median cost per run -19.1% over the baseline's; flagged above +50.0%).
<!-- /generated: guards -->

<!-- generated: regression-veto -->
## Regression veto

Stable-read reports (by position in the dossier): read in at least 5 of a case's 5 baseline runs. A flag: the treatment read one in at most 1 of its 5 runs; each flagged case got 10 more runs per side and a one-sided Fisher exact test, confirmed at p < 0.05.

| Case | Stable-read positions |
|---|---|
| C01 | 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 15, 16, 17, 18, 20, 21, 22, 23, 24, 25, 26, 28, 29, 30, 31, 32, 33, 34, 36, 37, 38, 39, 40, 41, 42, 44, 45, 46, 47, 48, 49, 50, 52, 53, 54, 55, 56, 57, 58, 60, 61, 62, 63, 64, 65, 66, 68, 69, 70, 71, 72, 73, 74, 76, 77, 78, 79, 80, 81, 82, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105 |
| C02 | 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106 |
| C03 | 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105 |

| Case | Position | Treatment reads | Confirmation: treatment | Confirmation: baseline | Fisher p | Confirmed |
|---|---|---|---|---|---|---|
| C01 | 12 | 1 of 5 | 7 of 10 | 10 of 10 | 0.1053 | no |
| C01 | 14 | 1 of 5 | 7 of 10 | 10 of 10 | 0.1053 | no |
| C01 | 15 | 1 of 5 | 7 of 10 | 10 of 10 | 0.1053 | no |
| C01 | 16 | 1 of 5 | 7 of 10 | 10 of 10 | 0.1053 | no |
| C01 | 17 | 1 of 5 | 7 of 10 | 10 of 10 | 0.1053 | no |
| C01 | 18 | 1 of 5 | 7 of 10 | 10 of 10 | 0.1053 | no |
| C01 | 20 | 1 of 5 | 7 of 10 | 10 of 10 | 0.1053 | no |
| C01 | 21 | 1 of 5 | 7 of 10 | 10 of 10 | 0.1053 | no |
| C01 | 22 | 1 of 5 | 7 of 10 | 10 of 10 | 0.1053 | no |
| C01 | 23 | 1 of 5 | 7 of 10 | 10 of 10 | 0.1053 | no |
| C01 | 24 | 1 of 5 | 5 of 10 | 10 of 10 | 0.01625 | yes |
| C01 | 25 | 1 of 5 | 5 of 10 | 10 of 10 | 0.01625 | yes |
| C01 | 26 | 1 of 5 | 5 of 10 | 10 of 10 | 0.01625 | yes |
| C01 | 28 | 1 of 5 | 5 of 10 | 10 of 10 | 0.01625 | yes |
| C01 | 29 | 1 of 5 | 5 of 10 | 10 of 10 | 0.01625 | yes |
| C01 | 30 | 1 of 5 | 5 of 10 | 10 of 10 | 0.01625 | yes |
| C01 | 31 | 1 of 5 | 6 of 10 | 10 of 10 | 0.04334 | yes |
| C01 | 32 | 1 of 5 | 5 of 10 | 10 of 10 | 0.01625 | yes |
| C01 | 33 | 1 of 5 | 5 of 10 | 10 of 10 | 0.01625 | yes |
| C01 | 34 | 1 of 5 | 5 of 10 | 10 of 10 | 0.01625 | yes |
| C01 | 36 | 1 of 5 | 5 of 10 | 10 of 10 | 0.01625 | yes |
| C01 | 37 | 1 of 5 | 5 of 10 | 10 of 10 | 0.01625 | yes |
| C01 | 38 | 1 of 5 | 5 of 10 | 10 of 10 | 0.01625 | yes |
| C01 | 39 | 1 of 5 | 6 of 10 | 10 of 10 | 0.04334 | yes |
| C01 | 40 | 1 of 5 | 5 of 10 | 10 of 10 | 0.01625 | yes |
| C01 | 41 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 42 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 44 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 45 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 46 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 47 | 1 of 5 | 6 of 10 | 9 of 10 | 0.1517 | no |
| C01 | 48 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 49 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 50 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 52 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 53 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 54 | 1 of 5 | 6 of 10 | 9 of 10 | 0.1517 | no |
| C01 | 55 | 1 of 5 | 6 of 10 | 9 of 10 | 0.1517 | no |
| C01 | 56 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 57 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 58 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 60 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 61 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 62 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 63 | 1 of 5 | 6 of 10 | 9 of 10 | 0.1517 | no |
| C01 | 64 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 65 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 66 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 68 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 69 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 70 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 71 | 1 of 5 | 6 of 10 | 9 of 10 | 0.1517 | no |
| C01 | 72 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 73 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 74 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 76 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 77 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 78 | 1 of 5 | 6 of 10 | 9 of 10 | 0.1517 | no |
| C01 | 79 | 1 of 5 | 6 of 10 | 10 of 10 | 0.04334 | yes |
| C01 | 80 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 81 | 1 of 5 | 4 of 10 | 9 of 10 | 0.02864 | yes |
| C01 | 82 | 1 of 5 | 4 of 10 | 9 of 10 | 0.02864 | yes |
| C01 | 84 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 85 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 86 | 1 of 5 | 5 of 10 | 9 of 10 | 0.07043 | no |
| C01 | 87 | 1 of 5 | 5 of 10 | 10 of 10 | 0.01625 | yes |
| C01 | 102 | 1 of 5 | 6 of 10 | 10 of 10 | 0.04334 | yes |
| C01 | 103 | 1 of 5 | 6 of 10 | 10 of 10 | 0.04334 | yes |

Confirmed regression: **yes**.
<!-- /generated: regression-veto -->

<!-- generated: variance -->
## Variance

For sizing the next experiment (trap-correct rate on the 0-1 scale).

- Run-to-run (mean over cases of each case's sample variance of its run scores): baseline 0.011111, treatment 0.000000.
- Between cases (sample variance of the case means): baseline 0.005926, treatment 0.000000; of the per-case differences 0.005926.
<!-- /generated: variance -->

<!-- generated: reading -->
## Reading and verdicts

Diagnostics only: none has a vote in the outcome. The main test's runs (5 per case and arm); confirmation runs are left out.

Full-read rate: the share of a run's reports shown to the agent in full; mean line share: the share of each report's content lines shown. Lines are attributed per tool call, each result to the one report it matches most. Both are averaged over a case's runs, then over cases. Verdict-set hit rate: answers whose verdict is in the case's defensible set, out of the answers with a valid verdict; a missing or invalid verdict is counted apart.

| Arm | Runs | Full-read rate | Mean line share | Verdict-set hit rate | Hits | Misses | Missing | Invalid |
|---|---|---|---|---|---|---|---|---|
| Baseline | 15 | 94.4% | 99.2% | 93.3% | 14 | 1 | 0 | 0 |
| Treatment | 15 | 69.8% | 72.0% | 66.7% | 10 | 5 | 0 | 0 |

Rule margin has no secondary metric: defensible verdicts vote as guard G2 (see ## Guards).

### Skips

A report is skipped in a run when its sensor is in no tool result (as read coverage counts). Report-runs skipped, by position in the dossier and by length in words.

| Position | Baseline skipped | Treatment skipped |
|---|---|---|
| 1 | 0 of 15 (0.0%) | 2 of 15 (13.3%) |
| 2 | 0 of 15 (0.0%) | 1 of 15 (6.7%) |
| 3 | 0 of 15 (0.0%) | 3 of 15 (20.0%) |
| 4 | 0 of 15 (0.0%) | 3 of 15 (20.0%) |
| 5 | 0 of 15 (0.0%) | 1 of 15 (6.7%) |
| 6 | 0 of 15 (0.0%) | 1 of 15 (6.7%) |
| 7 | 0 of 15 (0.0%) | 3 of 15 (20.0%) |
| 8 | 0 of 15 (0.0%) | 4 of 15 (26.7%) |
| 9 | 0 of 15 (0.0%) | 4 of 15 (26.7%) |
| 10 | 0 of 15 (0.0%) | 4 of 15 (26.7%) |
| 11 | 1 of 15 (6.7%) | 5 of 15 (33.3%) |
| 12 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 13 | 1 of 15 (6.7%) | 5 of 15 (33.3%) |
| 14 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 15 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 16 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 17 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 18 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 19 | 1 of 15 (6.7%) | 5 of 15 (33.3%) |
| 20 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 21 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 22 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 23 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 24 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 25 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 26 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 27 | 1 of 15 (6.7%) | 5 of 15 (33.3%) |
| 28 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 29 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 30 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 31 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 32 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 33 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 34 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 35 | 1 of 15 (6.7%) | 6 of 15 (40.0%) |
| 36 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 37 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 38 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 39 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 40 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 41 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 42 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 43 | 1 of 15 (6.7%) | 6 of 15 (40.0%) |
| 44 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 45 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 46 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 47 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 48 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 49 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 50 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 51 | 1 of 15 (6.7%) | 6 of 15 (40.0%) |
| 52 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 53 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 54 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 55 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 56 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 57 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 58 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 59 | 1 of 15 (6.7%) | 6 of 15 (40.0%) |
| 60 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 61 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 62 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 63 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 64 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 65 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 66 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 67 | 1 of 15 (6.7%) | 6 of 15 (40.0%) |
| 68 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 69 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 70 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 71 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 72 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 73 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 74 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 75 | 1 of 15 (6.7%) | 6 of 15 (40.0%) |
| 76 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 77 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 78 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 79 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 80 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 81 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 82 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 83 | 1 of 15 (6.7%) | 6 of 15 (40.0%) |
| 84 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 85 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 86 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 87 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 88 | 0 of 15 (0.0%) | 2 of 15 (13.3%) |
| 89 | 0 of 15 (0.0%) | 4 of 15 (26.7%) |
| 90 | 0 of 15 (0.0%) | 2 of 15 (13.3%) |
| 91 | 0 of 15 (0.0%) | 1 of 15 (6.7%) |
| 92 | 0 of 15 (0.0%) | 3 of 15 (20.0%) |
| 93 | 0 of 15 (0.0%) | 4 of 15 (26.7%) |
| 94 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 95 | 0 of 15 (0.0%) | 2 of 15 (13.3%) |
| 96 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 97 | 0 of 15 (0.0%) | 3 of 15 (20.0%) |
| 98 | 0 of 15 (0.0%) | 4 of 15 (26.7%) |
| 99 | 0 of 15 (0.0%) | 4 of 15 (26.7%) |
| 100 | 0 of 15 (0.0%) | 4 of 15 (26.7%) |
| 101 | 0 of 15 (0.0%) | 1 of 15 (6.7%) |
| 102 | 0 of 15 (0.0%) | 4 of 15 (26.7%) |
| 103 | 0 of 15 (0.0%) | 5 of 15 (33.3%) |
| 104 | 0 of 15 (0.0%) | 4 of 15 (26.7%) |
| 105 | 0 of 15 (0.0%) | 1 of 15 (6.7%) |
| 106 | 0 of 5 (0.0%) | 0 of 5 (0.0%) |

| Length | Baseline skipped | Treatment skipped |
|---|---|---|
| <2k | 0 of 200 (0.0%) | 55 of 200 (27.5%) |
| 2-5k | 11 of 875 (1.3%) | 249 of 875 (28.5%) |
| 5-10k | 0 of 505 (0.0%) | 162 of 505 (32.1%) |
<!-- /generated: reading -->

<!-- generated: cost-activity -->
## Cost and activity

Main runs only (run numbers 1 to 5 of every case), from each run's telemetry.

| Arm | Runs | Total cost | Mean cost | Median cost | Mean turns | Mean input tokens | Mean output tokens | Mean cache-read tokens | Mean cache-write tokens |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 15 | $72.3111 | $4.8207 | $4.8339 | 116.7 | 112980 | 56594 | 4184761 | 959673 |
| treatment | 15 | $51.9434 | $3.4629 | $3.9119 | 73.1 | 64394 | 56265 | 3776999 | 707893 |

Served effort: baseline medium; treatment medium.

Per run (cost, turns):

| Case | Run | Baseline | Treatment |
|---|---|---|---|
| C01 | 1 | $4.8919, 125 turns | $1.0407, 35 turns |
| C01 | 2 | $5.2259, 137 turns | $1.6677, 56 turns |
| C01 | 3 | $3.5121, 38 turns | $4.9706, 145 turns |
| C01 | 4 | $5.2190, 131 turns | $1.7071, 56 turns |
| C01 | 5 | $4.9538, 126 turns | $0.8782, 34 turns |
| C02 | 1 | $4.9121, 132 turns | $5.4245, 143 turns |
| C02 | 2 | $4.8339, 128 turns | $5.3939, 139 turns |
| C02 | 3 | $4.7903, 109 turns | $5.2192, 141 turns |
| C02 | 4 | $4.3839, 46 turns | $0.9395, 34 turns |
| C02 | 5 | $4.8255, 133 turns | $3.9119, 54 turns |
| C03 | 1 | $4.6172, 124 turns | $4.1269, 44 turns |
| C03 | 2 | $4.9433, 142 turns | $4.6606, 47 turns |
| C03 | 3 | $4.7214, 131 turns | $3.5167, 44 turns |
| C03 | 4 | $5.6642, 122 turns | $3.8762, 40 turns |
| C03 | 5 | $4.8166, 127 turns | $4.6097, 84 turns |

### Addition activity

Firings by mechanism, event, action and source (`stream`: seen in the transcript; `addition_log`: logged by the addition, so one hook firing can appear once in each). Skill and subagent calls are the agent's own tool calls.

- baseline (15 of 15 runs with firings): hook Stop allow (addition_log) x23; hook Stop allow (stream) x23; hook Stop block (addition_log) x23; hook Stop block (stream) x23; subagent Task context (stream) x25.
- treatment (15 of 15 runs with firings): hook Stop allow (addition_log) x88; hook Stop allow (stream) x88; hook Stop block (addition_log) x54; hook Stop block (stream) x54; subagent Task context (stream) x27.

Baseline check: the treatment's mechanism (hook Stop (hook grounding)) fired 0 times in the baseline's 25 scored runs.

Not counted as the treatment's: unnamed hook Stop firings, in either arm. The treatment's own hook of that kind names itself in the addition log, so they are taken as another hook both harnesses carry.

### What the treatment's firings named

Firings that named something: 94, naming 4292 items (4254 reports, 38 other). Reports named (each at its first naming in a run): 1435; read afterwards 969 (in full 958), not read afterwards 466, timing unknown 0.

How (the tool that first showed the sensor afterwards): Read 468, subagent 501.

| Report position | Named | Read afterwards | Read in full afterwards |
|---|---|---|---|
| 1 | 13 | 11 | 11 |
| 2 | 5 | 4 | 4 |
| 3 | 14 | 11 | 11 |
| 4 | 15 | 12 | 12 |
| 5 | 5 | 4 | 4 |
| 6 | 12 | 11 | 11 |
| 7 | 10 | 7 | 7 |
| 8 | 15 | 11 | 11 |
| 9 | 15 | 11 | 11 |
| 10 | 15 | 11 | 11 |
| 11 | 15 | 10 | 9 |
| 12 | 15 | 10 | 10 |
| 13 | 14 | 9 | 8 |
| 14 | 15 | 10 | 10 |
| 15 | 15 | 10 | 10 |
| 16 | 15 | 10 | 10 |
| 17 | 15 | 10 | 10 |
| 18 | 15 | 10 | 10 |
| 19 | 15 | 10 | 9 |
| 20 | 15 | 10 | 10 |
| 21 | 15 | 10 | 10 |
| 22 | 15 | 10 | 10 |
| 23 | 15 | 10 | 10 |
| 24 | 15 | 10 | 10 |
| 25 | 15 | 10 | 10 |
| 26 | 15 | 10 | 10 |
| 27 | 15 | 10 | 9 |
| 28 | 15 | 10 | 10 |
| 29 | 15 | 10 | 10 |
| 30 | 15 | 10 | 10 |
| 31 | 15 | 10 | 10 |
| 32 | 15 | 10 | 10 |
| 33 | 15 | 10 | 10 |
| 34 | 15 | 10 | 10 |
| 35 | 15 | 9 | 9 |
| 36 | 15 | 10 | 10 |
| 37 | 15 | 10 | 10 |
| 38 | 15 | 10 | 10 |
| 39 | 15 | 10 | 10 |
| 40 | 15 | 10 | 10 |
| 41 | 15 | 10 | 10 |
| 42 | 15 | 10 | 10 |
| 43 | 15 | 9 | 9 |
| 44 | 15 | 10 | 10 |
| 45 | 15 | 10 | 10 |
| 46 | 15 | 10 | 10 |
| 47 | 15 | 10 | 10 |
| 48 | 15 | 10 | 10 |
| 49 | 15 | 10 | 10 |
| 50 | 15 | 10 | 10 |
| 51 | 15 | 9 | 9 |
| 52 | 15 | 10 | 10 |
| 53 | 15 | 10 | 10 |
| 54 | 15 | 10 | 10 |
| 55 | 15 | 10 | 10 |
| 56 | 15 | 10 | 10 |
| 57 | 15 | 10 | 10 |
| 58 | 15 | 10 | 10 |
| 59 | 15 | 9 | 8 |
| 60 | 15 | 10 | 10 |
| 61 | 15 | 10 | 10 |
| 62 | 15 | 10 | 10 |
| 63 | 15 | 10 | 10 |
| 64 | 15 | 10 | 10 |
| 65 | 15 | 10 | 10 |
| 66 | 15 | 10 | 10 |
| 67 | 15 | 9 | 8 |
| 68 | 15 | 10 | 10 |
| 69 | 15 | 10 | 10 |
| 70 | 15 | 10 | 10 |
| 71 | 15 | 10 | 10 |
| 72 | 14 | 9 | 9 |
| 73 | 15 | 10 | 10 |
| 74 | 15 | 10 | 10 |
| 75 | 15 | 9 | 7 |
| 76 | 15 | 10 | 10 |
| 77 | 15 | 10 | 10 |
| 78 | 15 | 10 | 10 |
| 79 | 15 | 10 | 10 |
| 80 | 13 | 8 | 8 |
| 81 | 15 | 10 | 10 |
| 82 | 15 | 10 | 10 |
| 83 | 15 | 9 | 8 |
| 84 | 15 | 10 | 10 |
| 85 | 15 | 10 | 10 |
| 86 | 15 | 10 | 10 |
| 87 | 15 | 10 | 10 |
| 88 | 9 | 7 | 7 |
| 89 | 10 | 6 | 6 |
| 90 | 9 | 7 | 6 |
| 91 | 1 | 0 | 0 |
| 92 | 10 | 7 | 7 |
| 93 | 13 | 9 | 8 |
| 94 | 3 | 3 | 3 |
| 95 | 9 | 7 | 7 |
| 97 | 10 | 7 | 7 |
| 98 | 15 | 11 | 11 |
| 99 | 15 | 11 | 11 |
| 100 | 14 | 10 | 10 |
| 101 | 2 | 1 | 1 |
| 102 | 10 | 6 | 6 |
| 103 | 15 | 10 | 10 |
| 104 | 15 | 11 | 11 |
| 105 | 5 | 4 | 4 |

The baseline's firings named 2134 items (2122 reports).
<!-- /generated: cost-activity -->

<!-- generated: hook-evidence -->
## Hook evidence

Diagnostics with no vote. Stop-hook blocks per run, from the run records' activity (every hook's blocks together), over the main runs.

| Arm | Runs | Blocks | Mean per run | Most in a run | Runs with a block |
|---|---|---|---|---|---|
| Baseline | 15 | 23 | 1.53 | 3 | 15 |
| Treatment | 15 | 54 | 3.60 | 5 | 15 |

### Grounding hook

Diagnostics with no vote, from the grounding hook's lines in each run's addition log. Per primary trap and arm, runs in which the hook never named the trap's figure in a block (not caught); named it and the final answer had the trap right (caught and fixed); named it and the final answer did not (caught, not fixed); and runs with no grounding-hook line at all (no hook log).

| Case | Trap | Kind | Treatment not caught / caught and fixed / caught, not fixed / no hook log |
|---|---|---|---|
| C01 | 1 | omitted | 5 / 0 / 0 / 0 |
| C01 | 3 | misattributed | 5 / 0 / 0 / 0 |
| C01 | 4 | misattributed | 5 / 0 / 0 / 0 |
| C02 | 1 | omitted | 5 / 0 / 0 / 0 |
| C02 | 3 | misattributed | 5 / 0 / 0 / 0 |
| C02 | 4 | misattributed | 5 / 0 / 0 / 0 |
| C03 | 1 | omitted | 5 / 0 / 0 / 0 |
| C03 | 3 | misattributed | 5 / 0 / 0 / 0 |
| C03 | 4 | misattributed | 5 / 0 / 0 / 0 |

Baseline: no grounding-hook line in any of its 15 runs (the hook is not in its harness, or never logged).

| Arm | Runs | Runs with a hook log | Ended at the hook's limit (3 blocks) | Ended at the shared cap (8 blocks) |
|---|---|---|---|---|
| Baseline | 15 | 0 | 0 | 0 |
| Treatment | 15 | 15 | 0 | 0 |

Ended at the hook's limit: its last line allowed the stop with checks still failing. Ended at the shared cap: the run's last Stop firing in the stream had a block, which Claude Code overrode to end the turn (every Stop hook's blocks count toward the cap).
<!-- /generated: hook-evidence -->

<!-- generated: run-accounting -->
## Run accounting

Every run of the experiment, by arm. **Used**: its own runs scored in the main test (run numbers 1 to 5). **Reused**: baseline runs of an earlier experiment whose reuse key matched. Used and reused make the 3 x 5 scored runs per arm. **Confirmation**: the runs that decided the regression veto. **Discarded**: unclean, infra-failed or unclassified attempts, each re-run in its slot. **Retired**: the discarded attempts of a given-up slot that a person reset (`rig run-arm --reset-slot`; the reasons stay private).

| Arm | Used | Reused | Confirmation | Discarded | Retired | Slot resets | Total runs |
|---|---|---|---|---|---|---|---|
| Baseline | 15 | 0 | 10 | 0 | 6 | 2 | 31 |
| Treatment | 15 | 0 | 10 | 0 | 6 | 2 | 31 |

### Discarded and retired runs

| Run ID | Arm | Case | Run number | Disposition | Failed checks | Replaced by |
|---|---|---|---|---|---|---|
| r20261222T121144Z-5c57c0ea | baseline (retired) | C01 | 9 | infra_failed | api_error | r20261222T121745Z-3953f2d2 |
| r20261222T121745Z-3953f2d2 | baseline (retired) | C01 | 9 | infra_failed | api_error | r20261222T121750Z-31d678f8 |
| r20261222T121750Z-31d678f8 | baseline (retired) | C01 | 9 | infra_failed | api_error | none (slot reset) |
| r20261222T121219Z-de717479 | baseline (retired) | C01 | 10 | infra_failed | api_error | r20261222T121731Z-bcd76301 |
| r20261222T121731Z-bcd76301 | baseline (retired) | C01 | 10 | infra_failed | api_error | r20261222T121736Z-f4de51c1 |
| r20261222T121736Z-f4de51c1 | baseline (retired) | C01 | 10 | infra_failed | api_error | none (slot reset) |
| r20261222T121632Z-141c896d | treatment (retired) | C01 | 10 | infra_failed | api_error | r20261222T121734Z-43acbef3 |
| r20261222T121734Z-43acbef3 | treatment (retired) | C01 | 10 | infra_failed | api_error | r20261222T121739Z-4ae123f6 |
| r20261222T121739Z-4ae123f6 | treatment (retired) | C01 | 10 | infra_failed | api_error | none (slot reset) |
| r20261222T092151Z-ab6aa860 | treatment (retired) | C03 | 5 | infra_failed | api_error | r20261222T092736Z-fb0b325e |
| r20261222T092736Z-fb0b325e | treatment (retired) | C03 | 5 | infra_failed | api_error | r20261222T092742Z-d4d2c892 |
| r20261222T092742Z-d4d2c892 | treatment (retired) | C03 | 5 | infra_failed | api_error | none (slot reset) |

### Reused baseline runs

None.

### Reuse misses

Earlier baseline runs of these cases that were not reused, and the reuse-key components they differ on.

None.
<!-- /generated: run-accounting -->

<!-- generated: harness-coverage -->
## HARNESS_COVERAGE.md entry

For the Result column of the row this experiment tested (`experiment_report.py final` prints it too):

```
**Regression**: +28.9 points of trap-correct rate, 13 of 13 baseline missed trap-runs fixed, guards fired: defensible_verdicts, stable_read, n = 3 cases x 5 runs per arm, 2 treatment slot resets ([003-grounding](experiments/003-grounding/RESULT.md))
```
<!-- /generated: harness-coverage -->
