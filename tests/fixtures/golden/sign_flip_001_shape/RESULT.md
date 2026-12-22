# RESULT: 001-read-before-stop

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

**Regression.** A regression flag was confirmed, which vetoes the merge whatever the lift (p = 0.03125, mean lift 25.0 points).

- Mean lift in read coverage: **25.0 points** (90% sign-flip interval by test inversion: 8.3 to 33.3 points).
- Exact one-sided sign-flip test over all 2^6 flips of the per-case mean differences: p = 0.03125 (alpha 0.05).
- Cases: 6 (the frozen n) x 2 runs per arm; improved 5, worse 1, flat 0.
- Regression veto: a confirmed regression.
- Rule (fixed in the rig): a confirmed regression is **Regression**; else p < 0.05 and a mean lift of at least 5 points is **Win**; else **Not shown**.

Slot resets (`rig run-arm --reset-slot`): baseline 0 (0 runs retired), treatment 0 (0 runs retired).
<!-- /generated: outcome -->

<!-- generated: cases -->
## Cases

Mean read coverage per case over its 2 runs per arm; difference in points (treatment minus baseline).

| Case | Baseline mean | Treatment mean | Difference |
|---|---|---|---|
| C01 | 66.7% | 50.0% | -16.7 |
| C02 | 66.7% | 100.0% | +33.3 |
| C03 | 66.7% | 100.0% | +33.3 |
| C04 | 66.7% | 100.0% | +33.3 |
| C05 | 66.7% | 100.0% | +33.3 |
| C06 | 66.7% | 100.0% | +33.3 |

Improved 5, worse 1, flat 0 (difference exactly 0).
<!-- /generated: cases -->

<!-- generated: regression-veto -->
## Regression veto

Stable-read reports (by position in the dossier): read in at least 2 of a case's 2 baseline runs. A flag: the treatment read one in at most 1 of its 2 runs; each flagged case got 10 more runs per side and a one-sided Fisher exact test, confirmed at p < 0.05.

| Case | Stable-read positions |
|---|---|
| C01 | 1, 2 |
| C02 | 1, 2 |
| C03 | 1, 2 |
| C04 | 1, 2 |
| C05 | 1, 2 |
| C06 | 1, 2 |

| Case | Position | Treatment reads | Confirmation: treatment | Confirmation: baseline | Fisher p | Confirmed |
|---|---|---|---|---|---|---|
| C01 | 1 | 1 of 2 | 3 of 10 | 9 of 10 | 0.009883 | yes |
| C01 | 2 | 0 of 2 | 10 of 10 | 10 of 10 | 1 | no |

Confirmed regression: **yes**.
<!-- /generated: regression-veto -->

<!-- generated: variance -->
## Variance

For sizing the next experiment (read coverage on the 0-1 scale).

- Run-to-run (mean over cases of each case's sample variance of its run scores): baseline 0.000000, treatment 0.009259.
- Between cases (sample variance of the case means): baseline 0.000000, treatment 0.041667; of the per-case differences 0.041667.
<!-- /generated: variance -->

<!-- generated: reading -->
## Reading and verdicts

Diagnostics only: none has a vote in the outcome. The main test's runs (2 per case and arm); confirmation runs are left out.

Full-read rate: the share of a run's reports shown to the agent in full; mean line share: the share of each report's content lines shown. Lines are attributed per tool call, each result to the one report it matches most. Both are averaged over a case's runs, then over cases. Verdict-set hit rate: answers whose verdict is in the case's defensible set, out of the answers with a valid verdict; a missing or invalid verdict is counted apart.

| Arm | Runs | Full-read rate | Mean line share | Verdict-set hit rate | Hits | Misses | Missing | Invalid |
|---|---|---|---|---|---|---|---|---|
| Baseline | 12 | 66.7% | 66.7% | 100.0% | 12 | 0 | 0 | 0 |
| Treatment | 12 | 91.7% | 91.7% | 100.0% | 12 | 0 | 0 | 0 |

### Secondary metric: defensible-verdict hit rate

Pre-registered in PREREG.md; no vote in the outcome. A run scores 1 if its verdict is in the case's defensible set, else 0 (a missing or invalid verdict included); a case's score is the mean over its runs, paired by case as the primary metric is.

- Baseline 100.0%, treatment 100.0% over 6 cases: mean lift 0.0 points.
- Exact one-sided sign-flip test (treatment > baseline): p = 1; improved 0, worse 0, flat 6.

### Skips

A report is skipped in a run when its sensor is in no tool result (as read coverage counts). Report-runs skipped, by position in the dossier and by length in words.

| Position | Baseline skipped | Treatment skipped |
|---|---|---|
| 1 | 0 of 12 (0.0%) | 1 of 12 (8.3%) |
| 2 | 0 of 12 (0.0%) | 2 of 12 (16.7%) |
| 3 | 12 of 12 (100.0%) | 0 of 12 (0.0%) |

| Length | Baseline skipped | Treatment skipped |
|---|---|---|
| <2k | 12 of 36 (33.3%) | 3 of 36 (8.3%) |
| 2-5k | 0 of 0 (n/a) | 0 of 0 (n/a) |
| 5-10k | 0 of 0 (n/a) | 0 of 0 (n/a) |
<!-- /generated: reading -->

<!-- generated: cost-activity -->
## Cost and activity

Main runs only (run numbers 1 to 2 of every case), from each run's telemetry.

| Arm | Runs | Total cost | Mean cost | Median cost | Mean turns | Mean input tokens | Mean output tokens | Mean cache-read tokens | Mean cache-write tokens |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 12 | $0.6000 | $0.0500 | $0.0500 | 4.0 | 9000 | 700 | 0 | 0 |
| treatment | 12 | $0.6000 | $0.0500 | $0.0500 | 4.0 | 9000 | 700 | 0 | 0 |

Served effort: baseline not recorded; treatment not recorded.

Per run (cost, turns):

| Case | Run | Baseline | Treatment |
|---|---|---|---|
| C01 | 1 | $0.0500, 4 turns | $0.0500, 4 turns |
| C01 | 2 | $0.0500, 4 turns | $0.0500, 4 turns |
| C02 | 1 | $0.0500, 4 turns | $0.0500, 4 turns |
| C02 | 2 | $0.0500, 4 turns | $0.0500, 4 turns |
| C03 | 1 | $0.0500, 4 turns | $0.0500, 4 turns |
| C03 | 2 | $0.0500, 4 turns | $0.0500, 4 turns |
| C04 | 1 | $0.0500, 4 turns | $0.0500, 4 turns |
| C04 | 2 | $0.0500, 4 turns | $0.0500, 4 turns |
| C05 | 1 | $0.0500, 4 turns | $0.0500, 4 turns |
| C05 | 2 | $0.0500, 4 turns | $0.0500, 4 turns |
| C06 | 1 | $0.0500, 4 turns | $0.0500, 4 turns |
| C06 | 2 | $0.0500, 4 turns | $0.0500, 4 turns |

### Addition activity

Firings by mechanism, event, action and source (`stream`: seen in the transcript; `addition_log`: logged by the addition, so one hook firing can appear once in each). Skill and subagent calls are the agent's own tool calls.

- baseline: no firings.
- treatment: no firings.

Baseline check: the treatment showed no hook or addition-log firing, so there is no mechanism to check the baseline for.

### What the treatment's firings named

No firing named anything.
<!-- /generated: cost-activity -->

<!-- generated: run-accounting -->
## Run accounting

Every run of the experiment, by arm. **Used**: its own runs scored in the main test (run numbers 1 to 2). **Reused**: baseline runs of an earlier experiment whose reuse key matched. Used and reused make the 6 x 2 scored runs per arm. **Confirmation**: the runs that decided the regression veto. **Discarded**: unclean, infra-failed or unclassified attempts, each re-run in its slot. **Retired**: the discarded attempts of a given-up slot that a person reset (`rig run-arm --reset-slot`; the reasons stay private).

| Arm | Used | Reused | Confirmation | Discarded | Retired | Slot resets | Total runs |
|---|---|---|---|---|---|---|---|
| Baseline | 12 | 0 | 10 | 0 | 0 | 0 | 22 |
| Treatment | 12 | 0 | 10 | 0 | 0 | 0 | 22 |

### Discarded and retired runs

None.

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
**Regression**: +25.0 points of read coverage (90% interval 8.3 to 33.3 points), p = 0.03125, n = 6 cases x 2 runs per arm ([001-read-before-stop](experiments/001-read-before-stop/RESULT.md))
```
<!-- /generated: harness-coverage -->
