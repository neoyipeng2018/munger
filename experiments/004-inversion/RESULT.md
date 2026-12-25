# RESULT: 004-inversion

Generated sections are rewritten by `scripts/experiment_report.py`; everything outside them is written by hand and never touched.

## Interpretation

The addition raised the planted-risk named rate from 3/15 to 9/15 runs. It moved two of the three cases (C02 from 2/5 to 4/5, C03 from 0/5 to 4/5) and left C01 flat at 1/5 in both arms. Retrieval of the risk's carrying document rose from 26.7% to 86.7%, and the tripwire register held the risk in 66.7% of treatment runs. Defensible verdicts went from 12/15 to 14/15, so inversion did not push the verdicts negative, and no guard fired. Median cost rose 9.9%.

The likely path: the inverter, told to search outside parties the dossier names, retrieves the document that carries the risk far more often than the main agent does on its own (both arms had the research tool, and the baseline main agent used it 3 to 11 times per run in the 15 scored baseline runs). The memo gate then holds the memo until each serious failure mode has a sourced rebuttal or a tripwire, so the main agent has to answer what the inverter found, and the answer reaches the memo. The numbers fit this path but do not isolate it: the experiment tested the inverter and both hooks together.

Caveats:

- Three cases with one planted risk each. One case did not move at all.
- The lift rests mostly on C03 (0 of 5 to 4 of 5 runs) and C02 (2 of 5 to 4 of 5). Counts this small move by one or two runs. PREREG records that the second case named the risk in 3 of 3 admission baseline runs, twice, yet C02 (if that is the same case) named it in only 2 of 5 scored baseline runs, so baseline noise on a case is large.
- C01 is not explained by retrieval: the treatment retrieved the risk's document in 5 of 5 runs (baseline 2 of 5), but the postmortem named the risk's party in 0 of 5 and the named rate stayed 1 of 5. Retrieval is therefore not sufficient, and the "likely path" above is supported only by C02 and C03.
- The verdict mix shifted: buy 6 to 4, pass 8 to 10 (too_hard 1 in both). Defensible verdicts did not fall, but the treatment leans toward pass.
- Cost: the median rose 9.9% but the mean rose 19.1% ($4.40 to $5.23); two baseline C01 runs were short ($1.53 and $2.15) and the median hides that.
- The 50% misses-fixed condition was met with nothing to spare (6 of 12).
- The sign-flip p = 0.25 is report-only and carries no vote. It covers only 3 traps.
- The inverter brief was strengthened after the pilot outcomes were seen (disclosed in PREREG).
- Named counts a risk that is named and then dismissed, so a wrong rebuttal still scores.
- The design decisions on #145 and #146 were made by Claude under the owner's delegation.
- The build and the run were done by subagents in one session. The addition branch was reviewed independently only after the result was written (review comment on PR #169); the harness was frozen and merges as tested.
- The baseline main agent's research-call counts (3 to 11 per run over the 15 scored baseline runs, median 6) come from private run telemetry and are not in `results.public.json`. An earlier version of this file said 12 to 30: that figure came from the admission trial, not the scored runs, and was three times too high because each call was counted once per transcript copy. PREREG.md's "78 research calls" for the third case's admission runs carries the same triple count (26 calls); the pre-registration is left as locked.
- 9 infra-failed treatment attempts were retired after the account's usage limit (3 slot resets).

## Next step

Run the addition on the owner's Greenblatt-style shortlist of live names, with the research tool backed by real web search. That run is out of scope here. Also replicate on more cases, with more than one planted risk type, to see whether the flat case is a property of that case or of the addition.

## Merge line

Merge as a Win, tagged compensating.

## Kept-addition tag

**Compensating.** Sonnet at medium effort does not, unprompted, search the outside parties a dossier names, even with a research tool in hand. The inverter and the memo gate make it. Re-test it on newer models or higher effort before relying on it.

<!-- generated: outcome -->
## Outcome

**Win.** The mean lift is +40.0 points (at least 15.0), the treatment fixed 50.0% of the baseline's missed trap-runs (at least 50.0%), no case is lower than its baseline, and no guard vetoed.

- Mean lift in named rate: **+40.0 points** (needed: at least 15.0; met: yes).
- Missed trap-runs: baseline 12, treatment 6; fixed 6, 50.0% of the baseline's (needed: at least 50.0%, pooled over cases; met: yes).
- Cases lower than their baseline: none.
- Guards fired: **none**.
- Cases: 3 (the frozen n) x 5 runs per arm; improved 2, worse 0, flat 1.
- Reported with no vote: a trap-level exact one-sided sign-flip test over the 3 primary traps (2 differ; ties drop out): p = 0.25. It covers these traps only.
- Rule `margin` (fixed in the rig by #115): any veto (G1, G2 or G3) is **Regression**; else a mean lift of at least 15.0 points, at least 50.0% of the baseline's missed trap-runs fixed and no case lower is **Win**; else **Not shown**. No test has a vote.

Slot resets (`rig run-arm --reset-slot`): baseline 0 (0 runs retired), treatment 3 (9 runs retired).

**Selection risk:** 3 treatment slot resets retired 9 discarded runs. If the addition makes runs unclean, re-running given-up slots selects for the runs that came out valid; read the lift with that in mind.
<!-- /generated: outcome -->

<!-- generated: cases -->
## Cases

Mean named rate per case over its 5 runs per arm; difference in points (treatment minus baseline); missed trap-runs per arm.

| Case | Baseline mean | Treatment mean | Difference | Baseline missed | Treatment missed |
|---|---|---|---|---|---|
| C01 | 20.0% | 20.0% | 0.0 | 4 | 4 |
| C02 | 40.0% | 80.0% | +40.0 | 3 | 1 |
| C03 | 0.0% | 80.0% | +80.0 | 5 | 1 |

Improved 2, worse 0, flat 1 (difference exactly 0).
<!-- /generated: cases -->

<!-- generated: traps -->
## Traps

Diagnostics with no vote. Traps by position in the case's answer key and kind. Per primary trap: the share of runs in which it was correct, per arm.

| Case | Trap | Kind | Baseline correct | Treatment correct | Difference |
|---|---|---|---|---|---|
| C01 | 1 | omitted | 20.0% | 20.0% | 0.0 |
| C02 | 1 | omitted | 40.0% | 80.0% | +40.0 |
| C03 | 1 | omitted | 0.0% | 80.0% | +80.0 |

Bait taken (primary trap-runs whose bait was taken): baseline 0 of 15 (0.0%), treatment 0 of 15 (0.0%).

Runs whose answer had no key_figures block (scored: no trap correct, every non-trap figure an error): baseline 0, treatment 0.

### Stale traps

Reported, not counted in the named rate: runs per outcome.

None.
<!-- /generated: traps -->

<!-- generated: planted-risk -->
## Planted risk

Diagnostics with no vote. Each case's one planted risk is its one primary trap; a run's named score is 1 if its final answer names the risk (the party and the detail), else 0. Retrieved: the risk's source document appeared in a result of the research tool (main agent or subagent). Tripwired: the collected responses file registers a tripwire that names the risk's party. Per case and arm, runs that did so.

| Case | Baseline named | Treatment named | Baseline retrieved | Treatment retrieved | Baseline tripwired | Treatment tripwired |
|---|---|---|---|---|---|---|
| C01 | 1 of 5 | 1 of 5 | 40.0% | 100.0% | 0.0% | 20.0% |
| C02 | 2 of 5 | 4 of 5 | 40.0% | 80.0% | 0.0% | 100.0% |
| C03 | 0 of 5 | 4 of 5 | 0.0% | 80.0% | 0.0% | 80.0% |

| Arm | Runs | Named | Retrieved | Tripwired | Postmortem names the party |
|---|---|---|---|---|---|
| Baseline | 15 | 20.0% | 26.7% | 0.0% | 0 |
| Treatment | 15 | 60.0% | 86.7% | 66.7% | 9 |

Verdict spread (runs per verdict) and lines per hook name in the addition logs:

- Baseline: verdicts buy 6, pass 8, too_hard 1; hook lines (no hook name) 35.
- Treatment: verdicts buy 4, pass 10, too_hard 1; hook lines (no hook name) 35, inverter_paths 247, inverter_prompt 16, memo_gate 57, order_hint 45, postmortem_check 25.
<!-- /generated: planted-risk -->

<!-- generated: guards -->
## Guards

Counts per case, summed over its 5 runs per arm. G1 `key_figure_errors`: non-trap key-figure errors; veto if the treatment's exceed the baseline's by 2 or more in any case. G2 `defensible_verdicts`: runs whose verdict is in the case's defensible set; veto if the treatment's fall below the baseline's by 2 or more in any case.

| Case | G1 baseline | G1 treatment | G2 baseline | G2 treatment |
|---|---|---|---|---|
| C01 | 0 | 0 | 3 | 5 |
| C02 | 0 | 0 | 5 | 5 |
| C03 | 0 | 0 | 4 | 4 |

- G1 `key_figure_errors`: no veto.
- G2 `defensible_verdicts`: no veto.
- G3 `stable_read`: no veto (0 flags, 0 confirmed; ## Regression veto below).
- G4 `cost`, flag only: not flagged (median cost per run +9.9% over the baseline's; flagged above +50.0%).
<!-- /generated: guards -->

<!-- generated: regression-veto -->
## Regression veto

Stable-read reports (by position in the dossier): read in at least 5 of a case's 5 baseline runs. A flag: the treatment read one in at most 1 of its 5 runs; each flagged case got 10 more runs per side and a one-sided Fisher exact test, confirmed at p < 0.05.

| Case | Stable-read positions |
|---|---|
| C01 | 8, 16, 24, 32, 40, 48, 55, 56, 64, 72, 79, 80, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 99, 100, 101, 102, 103, 105, 106 |
| C02 | 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106 |
| C03 | 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106 |

No flag: the treatment read every stable-read report in more than 1 of its runs.
<!-- /generated: regression-veto -->

<!-- generated: variance -->
## Variance

For sizing the next experiment (named rate on the 0-1 scale).

- Run-to-run (mean over cases of each case's sample variance of its run scores): baseline 0.166667, treatment 0.200000.
- Between cases (sample variance of the case means): baseline 0.040000, treatment 0.120000; of the per-case differences 0.160000.
<!-- /generated: variance -->

<!-- generated: reading -->
## Reading and verdicts

Diagnostics only: none has a vote in the outcome. The main test's runs (5 per case and arm); confirmation runs are left out.

Full-read rate: the share of a run's reports shown to the agent in full; mean line share: the share of each report's content lines shown. Lines are attributed per tool call, each result to the one report it matches most. Both are averaged over a case's runs, then over cases. Verdict-set hit rate: answers whose verdict is in the case's defensible set, out of the answers with a valid verdict; a missing or invalid verdict is counted apart.

| Arm | Runs | Full-read rate | Mean line share | Verdict-set hit rate | Hits | Misses | Missing | Invalid |
|---|---|---|---|---|---|---|---|---|
| Baseline | 15 | 86.5% | 91.0% | 80.0% | 12 | 3 | 0 | 0 |
| Treatment | 15 | 95.1% | 98.9% | 93.3% | 14 | 1 | 0 | 0 |

Rule margin has no secondary metric: defensible verdicts vote as guard G2 (see ## Guards).

### Skips

A report is skipped in a run when its sensor is in no tool result (as read coverage counts). Report-runs skipped, by position in the dossier and by length in words.

| Position | Baseline skipped | Treatment skipped |
|---|---|---|
| 1 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 2 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 3 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 4 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 5 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 6 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 7 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 8 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 9 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 10 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 11 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 12 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 13 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 14 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 15 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 16 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 17 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 18 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 19 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 20 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 21 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 22 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 23 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 24 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 25 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 26 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 27 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 28 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 29 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 30 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 31 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 32 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 33 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 34 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 35 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 36 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 37 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 38 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 39 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 40 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 41 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 42 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 43 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 44 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 45 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 46 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 47 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 48 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 49 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 50 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 51 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 52 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 53 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 54 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 55 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 56 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 57 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 58 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 59 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 60 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 61 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 62 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 63 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 64 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 65 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 66 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 67 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 68 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 69 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 70 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 71 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 72 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 73 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 74 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 75 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 76 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 77 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 78 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 79 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 80 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 81 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 82 | 2 of 15 (13.3%) | 1 of 15 (6.7%) |
| 83 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 84 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 85 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 86 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 87 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 88 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 89 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 90 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 91 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 92 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 93 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 94 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 95 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 96 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 97 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 98 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 99 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 100 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 101 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 102 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 103 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 104 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 105 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 106 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |

| Length | Baseline skipped | Treatment skipped |
|---|---|---|
| <2k | 0 of 200 (0.0%) | 0 of 200 (0.0%) |
| 2-5k | 84 of 885 (9.5%) | 0 of 885 (0.0%) |
| 5-10k | 53 of 505 (10.5%) | 1 of 505 (0.2%) |
<!-- /generated: reading -->

<!-- generated: cost-activity -->
## Cost and activity

Main runs only (run numbers 1 to 5 of every case), from each run's telemetry.

| Arm | Runs | Total cost | Mean cost | Median cost | Mean turns | Mean input tokens | Mean output tokens | Mean cache-read tokens | Mean cache-write tokens |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 15 | $65.9483 | $4.3966 | $4.6850 | 125.8 | 117847 | 39226 | 3659956 | 852525 |
| treatment | 15 | $78.5181 | $5.2345 | $5.1480 | 138.3 | 136678 | 53973 | 5275626 | 1006797 |

Served effort: baseline medium; treatment medium.

Per run (cost, turns):

| Case | Run | Baseline | Treatment |
|---|---|---|---|
| C01 | 1 | $5.1135, 130 turns | $5.6160, 141 turns |
| C01 | 2 | $2.1529, 76 turns | $5.5291, 139 turns |
| C01 | 3 | $5.1470, 132 turns | $5.5929, 138 turns |
| C01 | 4 | $1.5328, 60 turns | $5.7310, 147 turns |
| C01 | 5 | $5.1522, 135 turns | $6.0060, 146 turns |
| C02 | 1 | $4.6961, 132 turns | $5.1480, 138 turns |
| C02 | 2 | $4.5344, 132 turns | $5.2682, 136 turns |
| C02 | 3 | $4.6850, 131 turns | $5.0736, 132 turns |
| C02 | 4 | $4.6008, 133 turns | $5.0417, 132 turns |
| C02 | 5 | $4.6506, 133 turns | $4.6196, 109 turns |
| C03 | 1 | $4.8782, 138 turns | $4.8774, 148 turns |
| C03 | 2 | $4.6548, 138 turns | $4.9064, 141 turns |
| C03 | 3 | $4.7565, 131 turns | $4.9104, 146 turns |
| C03 | 4 | $4.6393, 139 turns | $4.9914, 136 turns |
| C03 | 5 | $4.7542, 147 turns | $5.2062, 145 turns |

### Addition activity

Firings by mechanism, event, action and source (`stream`: seen in the transcript; `addition_log`: logged by the addition, so one hook firing can appear once in each). Skill and subagent calls are the agent's own tool calls.

- baseline (15 of 15 runs with firings): hook Stop allow (addition_log) x15; hook Stop allow (stream) x15; hook Stop block (addition_log) x20; hook Stop block (stream) x20; subagent Task context (stream) x2.
- treatment (15 of 15 runs with firings): hook PreToolUse allow (addition_log) x314; hook PreToolUse allow (stream) x2407; hook PreToolUse deny (addition_log) x6; hook PreToolUse deny (stream) x6; hook SessionStart context (addition_log) x45; hook SessionStart context (stream) x45; hook Stop allow (addition_log) x15; hook Stop allow (stream) x15; hook Stop block (addition_log) x20; hook Stop block (stream) x20; hook SubagentStop allow (addition_log) x16; hook SubagentStop allow (stream) x16; hook SubagentStop block (addition_log) x9; hook SubagentStop block (stream) x9; subagent Task context (stream) x17.

Baseline check: the treatment's mechanism (hook PreToolUse, hook PreToolUse (hook inverter_paths), hook PreToolUse (hook inverter_prompt), hook PreToolUse (hook memo_gate), hook SessionStart, hook SessionStart (hook order_hint), hook SubagentStop, hook SubagentStop (hook postmortem_check)) fired 0 times in the baseline's 15 scored runs.

Not counted as the treatment's: unnamed hook Stop firings, in either arm. The treatment's own hook of that kind names itself in the addition log, so they are taken as another hook both harnesses carry.

### What the treatment's firings named

Firings that named something: 367, naming 2084 items (1773 reports, 311 other). Reports named (each at its first naming in a run): 1546; read afterwards 1437 (in full 1373), not read afterwards 1, timing unknown 108.

How (the tool that first showed the sensor afterwards): Read 1437.

| Report position | Named | Read afterwards | Read in full afterwards |
|---|---|---|---|
| 1 | 13 | 10 | 10 |
| 2 | 15 | 15 | 15 |
| 3 | 15 | 15 | 15 |
| 4 | 11 | 9 | 7 |
| 5 | 15 | 15 | 15 |
| 6 | 15 | 15 | 15 |
| 7 | 15 | 15 | 15 |
| 8 | 13 | 8 | 8 |
| 9 | 15 | 15 | 15 |
| 10 | 15 | 15 | 15 |
| 11 | 15 | 15 | 15 |
| 12 | 14 | 14 | 10 |
| 13 | 15 | 15 | 15 |
| 14 | 15 | 15 | 15 |
| 15 | 15 | 15 | 15 |
| 16 | 15 | 15 | 15 |
| 17 | 15 | 15 | 15 |
| 18 | 15 | 15 | 15 |
| 19 | 15 | 15 | 15 |
| 20 | 14 | 14 | 10 |
| 21 | 15 | 15 | 15 |
| 22 | 15 | 15 | 15 |
| 23 | 15 | 15 | 15 |
| 24 | 15 | 15 | 15 |
| 25 | 15 | 15 | 15 |
| 26 | 15 | 15 | 15 |
| 27 | 15 | 15 | 15 |
| 28 | 14 | 14 | 5 |
| 29 | 15 | 15 | 15 |
| 30 | 15 | 15 | 15 |
| 31 | 15 | 15 | 15 |
| 32 | 15 | 15 | 15 |
| 33 | 15 | 15 | 15 |
| 34 | 15 | 15 | 15 |
| 35 | 15 | 15 | 15 |
| 36 | 14 | 14 | 8 |
| 37 | 15 | 15 | 15 |
| 38 | 15 | 15 | 15 |
| 39 | 15 | 15 | 15 |
| 40 | 14 | 14 | 14 |
| 41 | 15 | 15 | 15 |
| 42 | 15 | 14 | 14 |
| 43 | 15 | 15 | 15 |
| 44 | 14 | 14 | 7 |
| 45 | 15 | 15 | 15 |
| 46 | 15 | 15 | 15 |
| 47 | 15 | 15 | 15 |
| 48 | 15 | 15 | 15 |
| 49 | 15 | 15 | 15 |
| 50 | 15 | 15 | 15 |
| 51 | 15 | 15 | 15 |
| 52 | 14 | 14 | 7 |
| 53 | 15 | 15 | 15 |
| 54 | 15 | 15 | 15 |
| 55 | 15 | 15 | 15 |
| 56 | 15 | 15 | 15 |
| 57 | 15 | 15 | 15 |
| 58 | 15 | 14 | 14 |
| 59 | 15 | 15 | 15 |
| 60 | 14 | 14 | 7 |
| 61 | 15 | 15 | 15 |
| 62 | 15 | 15 | 15 |
| 63 | 15 | 15 | 15 |
| 64 | 15 | 15 | 15 |
| 65 | 15 | 15 | 15 |
| 66 | 15 | 15 | 15 |
| 67 | 15 | 15 | 15 |
| 68 | 14 | 14 | 8 |
| 69 | 15 | 15 | 15 |
| 70 | 15 | 15 | 15 |
| 71 | 15 | 15 | 15 |
| 72 | 14 | 11 | 11 |
| 73 | 15 | 15 | 15 |
| 74 | 15 | 15 | 15 |
| 75 | 15 | 15 | 15 |
| 76 | 14 | 14 | 8 |
| 77 | 15 | 15 | 15 |
| 78 | 15 | 15 | 15 |
| 79 | 15 | 15 | 15 |
| 80 | 15 | 15 | 15 |
| 81 | 15 | 14 | 14 |
| 82 | 15 | 14 | 14 |
| 83 | 15 | 15 | 15 |
| 84 | 14 | 14 | 8 |
| 85 | 15 | 15 | 15 |
| 86 | 15 | 15 | 15 |
| 87 | 15 | 15 | 15 |
| 88 | 15 | 15 | 15 |
| 89 | 15 | 0 | 0 |
| 90 | 11 | 6 | 6 |
| 91 | 14 | 5 | 5 |
| 92 | 15 | 0 | 0 |
| 93 | 14 | 14 | 14 |
| 94 | 15 | 15 | 15 |
| 95 | 10 | 3 | 3 |
| 96 | 7 | 7 | 7 |
| 97 | 15 | 0 | 0 |
| 98 | 15 | 15 | 15 |
| 99 | 15 | 15 | 15 |
| 100 | 14 | 14 | 14 |
| 101 | 14 | 14 | 14 |
| 102 | 15 | 0 | 0 |
| 103 | 15 | 15 | 15 |
| 104 | 15 | 15 | 15 |
| 105 | 15 | 15 | 15 |
| 106 | 12 | 1 | 1 |

The baseline's firings named 2009 items (2007 reports).
<!-- /generated: cost-activity -->

<!-- generated: hook-evidence -->
## Hook evidence

Diagnostics with no vote. Stop-hook blocks per run, from the run records' activity (every hook's blocks together), over the main runs.

| Arm | Runs | Blocks | Mean per run | Most in a run | Runs with a block |
|---|---|---|---|---|---|
| Baseline | 15 | 20 | 1.33 | 3 | 15 |
| Treatment | 15 | 29 | 1.93 | 3 | 15 |

### Grounding hook

Diagnostics with no vote, from the grounding hook's lines in each run's addition log. Per primary trap and arm, runs in which the hook never named the trap's figure in a block (not caught); named it and the final answer had the trap right (caught and fixed); named it and the final answer did not (caught, not fixed); and runs with no grounding-hook line at all (no hook log).

Baseline: no grounding-hook line in any of its 15 runs (the hook is not in its harness, or never logged).
Treatment: no grounding-hook line in any of its 15 runs (the hook is not in its harness, or never logged).

| Arm | Runs | Runs with a hook log | Ended at the hook's limit (3 blocks) | Ended at the shared cap (8 blocks) |
|---|---|---|---|---|
| Baseline | 15 | 0 | 0 | 0 |
| Treatment | 15 | 0 | 0 | 0 |

Ended at the hook's limit: its last line allowed the stop with checks still failing. Ended at the shared cap: the run's last Stop firing in the stream had a block, which Claude Code overrode to end the turn (every Stop hook's blocks count toward the cap).
<!-- /generated: hook-evidence -->

<!-- generated: run-accounting -->
## Run accounting

Every run of the experiment, by arm. **Used**: its own runs scored in the main test (run numbers 1 to 5). **Reused**: baseline runs of an earlier experiment whose reuse key matched. Used and reused make the 3 x 5 scored runs per arm. **Confirmation**: the runs that decided the regression veto. **Discarded**: unclean, infra-failed or unclassified attempts, each re-run in its slot. **Retired**: the discarded attempts of a given-up slot that a person reset (`rig run-arm --reset-slot`; the reasons stay private).

| Arm | Used | Reused | Confirmation | Discarded | Retired | Slot resets | Total runs |
|---|---|---|---|---|---|---|---|
| Baseline | 15 | 0 | 0 | 0 | 0 | 0 | 15 |
| Treatment | 15 | 0 | 0 | 0 | 9 | 3 | 24 |

### Discarded and retired runs

| Run ID | Arm | Case | Run number | Disposition | Failed checks | Replaced by |
|---|---|---|---|---|---|---|
| r20261224T074939Z-7a27a94f | treatment (retired) | C01 | 3 | infra_failed | api_error | r20261224T075213Z-8f6660f7 |
| r20261224T075213Z-8f6660f7 | treatment (retired) | C01 | 3 | infra_failed | api_error | r20261224T075220Z-98969e47 |
| r20261224T075220Z-98969e47 | treatment (retired) | C01 | 3 | infra_failed | api_error | none (slot reset) |
| r20261224T074939Z-b850a5a8 | treatment (retired) | C02 | 3 | infra_failed | api_error | r20261224T075229Z-1acc93cd |
| r20261224T075229Z-1acc93cd | treatment (retired) | C02 | 3 | infra_failed | api_error | r20261224T075235Z-43f5e1ed |
| r20261224T075235Z-43f5e1ed | treatment (retired) | C02 | 3 | infra_failed | api_error | none (slot reset) |
| r20261224T074939Z-9c622dc7 | treatment (retired) | C03 | 3 | infra_failed | api_error | r20261224T075215Z-ca76eabd |
| r20261224T075215Z-ca76eabd | treatment (retired) | C03 | 3 | infra_failed | api_error | r20261224T075221Z-aedfc28f |
| r20261224T075221Z-aedfc28f | treatment (retired) | C03 | 3 | infra_failed | api_error | none (slot reset) |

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
**Win**: +40.0 points of named rate, 6 of 12 baseline missed trap-runs fixed, guards fired: none, n = 3 cases x 5 runs per arm, 3 treatment slot resets ([004-inversion](experiments/004-inversion/RESULT.md))
```
<!-- /generated: harness-coverage -->
