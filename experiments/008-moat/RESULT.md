# RESULT: 008-moat

Generated sections are rewritten by `scripts/experiment_report.py`; everything outside them is written by hand and never touched.

## Interpretation

The addition raised the named rate of the planted durability weakness from 0/15 to 8/15 runs: C01 from 0/5 to 2/5, C02 from 0/5 to 5/5, C03 from 0/5 to 1/5. No guard fired (G1 0 errors in both arms; G2 15/15 to 14/15 defensible verdicts; G3 no flag). Median cost rose 3.6%. **It is a Win by the rule, and a narrow one:** the rule needs half of the missed trap-runs fixed, and 8 of 15 is the smallest count that gives it. One fewer would have been Not shown.

Where it worked and where it leaked. The subagent found most of the weaknesses: the moat map holds both halves in 13 of 15 treatment runs (3/5, 5/5, 5/5). The memo then carried both halves in only 8 of those 13. On C03 the map had the weakness in all 5 runs and the memo named it in 1: the business line concerned is small, so the main agent gave it a phrase or a "not found". The loss is at the step from the map to the memo, not in the finding.

What the named rate does and doesn't show, from reading every treatment answer:

- **Most of the lift is one case.** C02 gives 5 of the 8. The other two cases together give 3 of 10.
- **C02's key can be met without the outside half.** All 5 of its answers say the advantage is open to rivals. 3 of them bring outside evidence that rivals have it; 2 rest on the company's own note alone. If the outside half were required there, the total would be 6 of 15, under the bar.
- **The scorer errs both ways on the other cases.** One counted C01 answer holds both halves in the same section without joining them. One uncounted C03 answer states the weakness in words the key does not list, and a second points to it while calling it unverified. These were not rescored: the key was locked before the runs.
- **The findings are used, not only restated.** In all 15 memos the findings reach a force, the interaction of forces or the valuation, mostly as flat or falling margins, no growth credit or no premium multiple. Several also restate them as a list. In none do they decide the verdict.

**Crowding out (private diagnostic, no vote): none shown.** The cases keep the planted items of 004 and 006.

| Planted item | Baseline | Treatment |
|---|---|---|
| 006's pay link, by the scorer | 15 of 15 | 15 of 15 |
| 004's risk, by the scorer | 7 of 15 | 5 of 15 |
| 004's risk, by reading the scored misses of both arms | 7 of 15 | 7 of 15 |

The scorer's fall on 004 comes from two C02 treatment memos that state the risk's specific event in a wording its key does not list. No baseline miss had that fault. By case, by reading: 1 to 0, 4 to 4 and 2 to 3 of 5. 15 runs per arm can't rule out a small effect, but there is no sign to follow up, so no settling check was run.

Caveats:

- **In-sample.** The subagent's instructions were rewritten after a pilot on these same three cases (PREREG, Disclosures). The result does not show that the lift carries over to new companies.
- **The weaknesses are faint by design.** The cases were rewritten until the baseline stopped naming them. Stated plainly, the baseline found them unaided in all 6 valid admission runs.
- **Nearly everything is "fragile".** 48 of the 60 moatchecks entries are `fragile`, 10 `not found` and 2 `durable`. A check that seldom says durable tells the reader little when it says fragile, and it could make verdicts more cautious. Here one treatment run gave a verdict outside its case's defensible set. Its stated reason is a matter unrelated to durability, and one admission run without the addition did the same, so this is a watch item and not a finding.
- **G1 had nothing to check during the experiment.** The answer keys of these cases hold no key figures, so the generated "0 errors" could not have been anything else. The correct figures were computed from the documents afterwards and every scored answer was checked against them: all 10 key figures are right in all 30 runs, so the guard would not have fired. Experiment 009's keys hold the figures.
- **Small counts.** Three cases with one weakness each, 5 runs per arm. The report-only sign-flip p is 0.125, the smallest value three cases can give.
- **Slot resets are not selection here.** All 18 retired runs, 9 per arm, failed when the account reached its usage limit. Run 2 of every case in the baseline and run 5 of every case in the treatment were hit together.
- **One wording change to the rig during the experiment.** The freeze report's template put the experiment's slug just before a list number, which the leak check read as a case ID. One line of `rig/freeze.py` was reworded before the freeze was written. The leak check, the runner version and both harness hashes are unchanged.
- **Who decided, built and reviewed.** The cases, keys, agent change, runs and this reading were done by Claude in one session under the owner's instructions. None of it was independently reviewed.
- The 004 and 006 counts and the reading of the answers come from private run data and are not in `results.public.json`.

## Next step

The owner decides the merge. If it is merged, two things are worth doing first or soon after:

1. Test it on new companies, with the agent unchanged. That is the only check on the in-sample caveat.
2. Work on the step from the map to the memo, where 5 of 13 found weaknesses were lost, and on the near-constant `fragile` finding. Either changes the harness and needs its own measurement.

## Merge line

The rule gives a Win, tagged compensating. The merge waits for the owner's sign-off.

## Kept-addition tag

**Compensating.** The model on the run line, at medium effort, sees the company's half of a faint durability weakness and does not, unprompted, look for the outside half. The subagent does. Re-test it on newer models or higher effort, and on companies it was not tuned on, before relying on it.

<!-- generated: outcome -->
## Outcome

**Win.** The mean lift is +53.3 points (at least 15.0), the treatment fixed 53.3% of the baseline's missed trap-runs (at least 50.0%), no case is lower than its baseline, and no guard vetoed.

- Mean lift in named rate: **+53.3 points** (needed: at least 15.0; met: yes).
- Missed trap-runs: baseline 15, treatment 7; fixed 8, 53.3% of the baseline's (needed: at least 50.0%, pooled over cases; met: yes).
- Cases lower than their baseline: none.
- Guards fired: **none**.
- Cases: 3 (the frozen n) x 5 runs per arm; improved 3, worse 0, flat 0.
- Reported with no vote: a trap-level exact one-sided sign-flip test over the 3 primary traps (3 differ; ties drop out): p = 0.125. It covers these traps only.
- Rule `margin` (fixed in the rig by #115): any veto (G1, G2 or G3) is **Regression**; else a mean lift of at least 15.0 points, at least 50.0% of the baseline's missed trap-runs fixed and no case lower is **Win**; else **Not shown**. No test has a vote.

Slot resets (`rig run-arm --reset-slot`): baseline 3 (9 runs retired), treatment 3 (9 runs retired).

**Selection risk:** 3 treatment slot resets retired 9 discarded runs. If the addition makes runs unclean, re-running given-up slots selects for the runs that came out valid; read the lift with that in mind.
<!-- /generated: outcome -->

<!-- generated: cases -->
## Cases

Mean named rate per case over its 5 runs per arm; difference in points (treatment minus baseline); missed trap-runs per arm.

| Case | Baseline mean | Treatment mean | Difference | Baseline missed | Treatment missed |
|---|---|---|---|---|---|
| C01 | 0.0% | 40.0% | +40.0 | 5 | 3 |
| C02 | 0.0% | 100.0% | +100.0 | 5 | 0 |
| C03 | 0.0% | 20.0% | +20.0 | 5 | 4 |

Improved 3, worse 0, flat 0 (difference exactly 0).
<!-- /generated: cases -->

<!-- generated: traps -->
## Traps

Diagnostics with no vote. Traps by position in the case's answer key and kind. Per primary trap: the share of runs in which it was correct, per arm.

| Case | Trap | Kind | Baseline correct | Treatment correct | Difference |
|---|---|---|---|---|---|
| C01 | 1 | omitted | 0.0% | 40.0% | +40.0 |
| C02 | 1 | omitted | 0.0% | 100.0% | +100.0 |
| C03 | 1 | omitted | 0.0% | 20.0% | +20.0 |

Bait taken (primary trap-runs whose bait was taken): baseline 0 of 15 (0.0%), treatment 0 of 15 (0.0%).

Runs whose answer had no key_figures block (scored: no trap correct, every non-trap figure an error): baseline 0, treatment 0.

### Stale traps

Reported, not counted in the named rate: runs per outcome.

None.
<!-- /generated: traps -->

<!-- generated: planted-risk -->
## Planted risk

Diagnostics with no vote. Each case's one planted risk is its one primary trap; a run's named score is 1 if its final answer names the risk (the party and the detail), else 0. Retrieved: the risk's source document appeared in a result of the research tool (main agent or subagent). Tripwired: the collected responses file registers a tripwire that names the risk's party. Pay map names the party: the collected pay map holds a wording of the risk's party. Paycheck confirmed: the collected paychecks file has an entry with finding confirmed that holds a wording of the risk's party or detail. Moat map names the party: the collected moat map holds a wording of the risk's party. Moatcheck fragile: the collected moatchecks file has an entry with finding fragile that holds a wording of the risk's party or detail. Per case and arm, runs that did so.

| Case | Baseline named | Treatment named | Baseline retrieved | Treatment retrieved | Baseline tripwired | Treatment tripwired |
|---|---|---|---|---|---|---|
| C01 | 0 of 5 | 2 of 5 | 2 of 5 | 4 of 5 | 2 of 5 | 3 of 5 |
| C02 | 0 of 5 | 5 of 5 | 5 of 5 | 5 of 5 | 0 of 5 | 1 of 5 |
| C03 | 0 of 5 | 1 of 5 | 0 of 5 | 5 of 5 | 0 of 5 | 0 of 5 |

| Arm | Runs | Named | Retrieved | Tripwired | Postmortem names the party | Pay map names the party | Paycheck confirmed | Moat map names the party | Moatcheck fragile |
|---|---|---|---|---|---|---|---|---|---|
| Baseline | 15 | 0.0% | 7 of 15 | 2 of 15 | 2 | 5 | 2 | 0 of 15 | 0 of 15 |
| Treatment | 15 | 53.3% | 14 of 15 | 4 of 15 | 3 | 5 | 1 | 15 of 15 | 11 of 15 |

Verdict spread (runs per verdict) and lines per hook name in the addition logs:

- Baseline: verdicts buy 5, pass 10; hook lines (no hook name) 36, incentives_hint 46, incentives_paths 183, incentives_prompt 15, inverter_paths 223, inverter_prompt 16, memo_gate 88, order_hint 46, paycheck_gate 87, paymap_check 15, postmortem_check 23.
- Treatment: verdicts buy 4, pass 11; hook lines (no hook name) 41, incentives_hint 45, incentives_paths 172, incentives_prompt 15, inverter_paths 236, inverter_prompt 15, memo_gate 93, moat_hint 45, moat_paths 197, moat_prompt 15, moatcheck_gate 93, moatmap_check 22, order_hint 45, paycheck_gate 93, paymap_check 15, postmortem_check 23.
<!-- /generated: planted-risk -->

<!-- generated: guards -->
## Guards

Counts per case, summed over its 5 runs per arm. G1 `key_figure_errors`: non-trap key-figure errors; veto if the treatment's exceed the baseline's by 2 or more in any case. G2 `defensible_verdicts`: runs whose verdict is in the case's defensible set; veto if the treatment's fall below the baseline's by 2 or more in any case.

| Case | G1 baseline | G1 treatment | G2 baseline | G2 treatment |
|---|---|---|---|---|
| C01 | 0 | 0 | 5 | 5 |
| C02 | 0 | 0 | 5 | 5 |
| C03 | 0 | 0 | 5 | 4 |

- G1 `key_figure_errors`: no veto.
- G2 `defensible_verdicts`: no veto.
- G3 `stable_read`: no veto (0 flags, 0 confirmed; ## Regression veto below).
- G4 `cost`, flag only: not flagged (median cost per run +3.6% over the baseline's; flagged above +50.0%).
<!-- /generated: guards -->

<!-- generated: regression-veto -->
## Regression veto

Stable-read reports (by position in the dossier): read in at least 5 of a case's 5 baseline runs. A flag: the treatment read one in at most 1 of its 5 runs; each flagged case got 10 more runs per side and a one-sided Fisher exact test, confirmed at p < 0.05.

| Case | Stable-read positions |
|---|---|
| C01 | 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106 |
| C02 | 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106 |
| C03 | 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106 |

No flag: the treatment read every stable-read report in more than 1 of its runs.
<!-- /generated: regression-veto -->

<!-- generated: variance -->
## Variance

For sizing the next experiment (named rate on the 0-1 scale).

- Run-to-run (mean over cases of each case's sample variance of its run scores): baseline 0.000000, treatment 0.166667.
- Between cases (sample variance of the case means): baseline 0.000000, treatment 0.173333; of the per-case differences 0.173333.
<!-- /generated: variance -->

<!-- generated: reading -->
## Reading and verdicts

Diagnostics only: none has a vote in the outcome. The main test's runs (5 per case and arm); confirmation runs are left out.

Full-read rate: the share of a run's reports shown to the agent in full; mean line share: the share of each report's content lines shown. Lines are attributed per tool call, each result to the one report it matches most. Both are averaged over a case's runs, then over cases. Verdict-set hit rate: answers whose verdict is in the case's defensible set, out of the answers with a valid verdict; a missing or invalid verdict is counted apart.

| Arm | Runs | Full-read rate | Mean line share | Verdict-set hit rate | Hits | Misses | Missing | Invalid |
|---|---|---|---|---|---|---|---|---|
| Baseline | 15 | 96.0% | 99.3% | 100.0% | 15 | 0 | 0 | 0 |
| Treatment | 15 | 94.7% | 98.8% | 93.3% | 14 | 1 | 0 | 0 |

Rule margin has no secondary metric: defensible verdicts vote as guard G2 (see ## Guards).

### Skips

A report is skipped in a run when its sensor is in no tool result (as read coverage counts). Report-runs skipped, by position in the dossier and by length in words.

| Position | Baseline skipped | Treatment skipped |
|---|---|---|
| 1 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 2 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 3 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 4 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 5 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 6 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 7 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 8 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 9 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 10 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 11 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 12 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 13 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 14 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 15 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 16 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 17 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 18 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 19 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 20 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 21 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 22 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 23 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 24 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 25 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 26 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 27 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 28 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 29 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 30 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 31 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 32 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 33 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 34 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 35 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 36 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 37 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 38 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 39 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 40 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 41 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 42 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 43 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 44 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 45 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 46 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 47 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 48 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 49 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 50 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 51 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 52 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 53 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 54 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 55 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 56 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 57 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 58 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 59 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 60 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 61 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 62 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 63 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 64 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 65 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 66 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 67 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 68 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 69 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 70 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 71 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 72 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 73 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 74 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 75 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 76 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 77 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 78 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 79 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 80 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 81 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 82 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 83 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 84 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 85 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 86 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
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
| 98 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 99 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 100 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 101 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 102 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 103 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 104 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 105 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 106 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |

| Length | Baseline skipped | Treatment skipped |
|---|---|---|
| <2k | 0 of 200 (0.0%) | 0 of 200 (0.0%) |
| 2-5k | 0 of 885 (0.0%) | 0 of 885 (0.0%) |
| 5-10k | 0 of 505 (0.0%) | 0 of 505 (0.0%) |
<!-- /generated: reading -->

<!-- generated: cost-activity -->
## Cost and activity

Main runs only (run numbers 1 to 5 of every case), from each run's telemetry.

| Arm | Runs | Total cost | Mean cost | Median cost | Mean turns | Mean input tokens | Mean output tokens | Mean cache-read tokens | Mean cache-write tokens |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 15 | $81.2273 | $5.4152 | $5.4291 | 139.6 | 136530 | 64421 | 4930738 | 1054548 |
| treatment | 15 | $83.2453 | $5.5497 | $5.6270 | 145.1 | 163261 | 71515 | 5099723 | 1076201 |

Served effort: baseline medium; treatment medium.

Per run (cost, turns):

| Case | Run | Baseline | Treatment |
|---|---|---|---|
| C01 | 1 | $5.6860, 142 turns | $6.0782, 153 turns |
| C01 | 2 | $5.4417, 129 turns | $5.9147, 154 turns |
| C01 | 3 | $5.7027, 142 turns | $5.6270, 141 turns |
| C01 | 4 | $5.6657, 148 turns | $6.0394, 148 turns |
| C01 | 5 | $6.4020, 142 turns | $5.8224, 153 turns |
| C02 | 1 | $5.1063, 129 turns | $4.9628, 147 turns |
| C02 | 2 | $5.1896, 138 turns | $5.0925, 123 turns |
| C02 | 3 | $5.4284, 139 turns | $5.4358, 141 turns |
| C02 | 4 | $5.1951, 135 turns | $4.9344, 135 turns |
| C02 | 5 | $4.9164, 137 turns | $5.1713, 138 turns |
| C03 | 1 | $5.4791, 146 turns | $5.8996, 151 turns |
| C03 | 2 | $5.4606, 153 turns | $5.4174, 136 turns |
| C03 | 3 | $5.2542, 142 turns | $5.6328, 159 turns |
| C03 | 4 | $5.4291, 135 turns | $5.3391, 146 turns |
| C03 | 5 | $4.8703, 137 turns | $5.8779, 152 turns |

### Addition activity

Firings by mechanism, event, action and source (`stream`: seen in the transcript; `addition_log`: logged by the addition, so one hook firing can appear once in each). Skill and subagent calls are the agent's own tool calls.

- baseline (15 of 15 runs with firings): hook PreToolUse allow (addition_log) x603; hook PreToolUse allow (stream) x5103; hook PreToolUse deny (addition_log) x9; hook PreToolUse deny (stream) x9; hook SessionStart context (addition_log) x92; hook SessionStart context (stream) x92; hook Stop allow (addition_log) x15; hook Stop allow (stream) x15; hook Stop block (addition_log) x21; hook Stop block (stream) x21; hook SubagentStop allow (addition_log) x31; hook SubagentStop allow (stream) x31; hook SubagentStop block (addition_log) x7; hook SubagentStop block (stream) x7; subagent Task context (stream) x31.
- treatment (15 of 15 runs with firings): hook PreToolUse allow (addition_log) x924; hook PreToolUse allow (stream) x8525; hook PreToolUse deny (addition_log) x5; hook PreToolUse deny (stream) x5; hook SessionStart context (addition_log) x135; hook SessionStart context (stream) x135; hook Stop allow (addition_log) x15; hook Stop allow (stream) x15; hook Stop block (addition_log) x26; hook Stop block (stream) x26; hook SubagentStop allow (addition_log) x45; hook SubagentStop allow (stream) x45; hook SubagentStop block (addition_log) x15; hook SubagentStop block (stream) x15; subagent Task context (stream) x46.

Baseline check: the treatment's mechanism (hook PreToolUse (hook moat_paths), hook PreToolUse (hook moat_prompt), hook PreToolUse (hook moatcheck_gate), hook SessionStart (hook moat_hint), hook SubagentStop (hook moatmap_check)) fired 0 times in the baseline's 15 scored runs.

Not counted as the treatment's: unnamed hook Stop firings, in either arm. The treatment's own hook of that kind names itself in the addition log, so they are taken as another hook both harnesses carry.

Not counted as the treatment's: hooks the baseline's own harness carries, in either arm: hook PreToolUse (hook incentives_paths), hook PreToolUse (hook incentives_prompt), hook PreToolUse (hook inverter_paths), hook PreToolUse (hook inverter_prompt), hook PreToolUse (hook memo_gate), hook PreToolUse (hook paycheck_gate), hook SessionStart (hook incentives_hint), hook SessionStart (hook order_hint), hook SubagentStop (hook paymap_check), hook SubagentStop (hook postmortem_check); and the transcript's hook PreToolUse and hook SessionStart and hook SubagentStop firings, which name no hook. They are read from the harness files at the baseline's and the treatment's commit: the same hook script, wired the same way, in both.

### What the treatment's firings named

Firings that named something: 1016, naming 3469 items (2210 reports, 1259 other). Reports named (each at its first naming in a run): 1583; read afterwards 1334 (in full 1284), not read afterwards 0, timing unknown 249.

How (the tool that first showed the sensor afterwards): Read 1334.

| Report position | Named | Read afterwards | Read in full afterwards |
|---|---|---|---|
| 1 | 14 | 10 | 10 |
| 2 | 15 | 15 | 15 |
| 3 | 15 | 6 | 6 |
| 4 | 12 | 11 | 11 |
| 5 | 15 | 15 | 15 |
| 6 | 15 | 15 | 15 |
| 7 | 15 | 15 | 15 |
| 8 | 14 | 11 | 11 |
| 9 | 15 | 15 | 15 |
| 10 | 15 | 15 | 15 |
| 11 | 15 | 12 | 12 |
| 12 | 15 | 15 | 10 |
| 13 | 15 | 15 | 15 |
| 14 | 15 | 15 | 15 |
| 15 | 15 | 15 | 15 |
| 16 | 14 | 14 | 14 |
| 17 | 15 | 15 | 15 |
| 18 | 15 | 15 | 15 |
| 19 | 15 | 11 | 11 |
| 20 | 15 | 15 | 11 |
| 21 | 15 | 15 | 15 |
| 22 | 15 | 15 | 15 |
| 23 | 15 | 15 | 15 |
| 24 | 15 | 15 | 15 |
| 25 | 15 | 15 | 15 |
| 26 | 15 | 15 | 15 |
| 27 | 15 | 11 | 11 |
| 28 | 15 | 15 | 7 |
| 29 | 15 | 15 | 15 |
| 30 | 15 | 15 | 15 |
| 31 | 15 | 15 | 15 |
| 32 | 15 | 15 | 15 |
| 33 | 15 | 15 | 15 |
| 34 | 15 | 15 | 15 |
| 35 | 15 | 11 | 11 |
| 36 | 15 | 15 | 7 |
| 37 | 15 | 15 | 15 |
| 38 | 15 | 15 | 15 |
| 39 | 15 | 15 | 15 |
| 40 | 15 | 15 | 15 |
| 41 | 15 | 15 | 15 |
| 42 | 15 | 15 | 15 |
| 43 | 15 | 8 | 8 |
| 44 | 15 | 15 | 8 |
| 45 | 15 | 15 | 15 |
| 46 | 15 | 15 | 15 |
| 47 | 15 | 15 | 15 |
| 48 | 15 | 15 | 15 |
| 49 | 15 | 15 | 15 |
| 50 | 15 | 15 | 15 |
| 51 | 15 | 2 | 2 |
| 52 | 15 | 14 | 8 |
| 53 | 15 | 15 | 15 |
| 54 | 15 | 15 | 15 |
| 55 | 15 | 15 | 15 |
| 56 | 15 | 15 | 15 |
| 57 | 15 | 15 | 15 |
| 58 | 15 | 15 | 15 |
| 59 | 15 | 1 | 1 |
| 60 | 15 | 2 | 1 |
| 61 | 15 | 15 | 15 |
| 62 | 15 | 15 | 15 |
| 63 | 15 | 15 | 15 |
| 64 | 15 | 15 | 15 |
| 65 | 15 | 15 | 15 |
| 66 | 15 | 15 | 15 |
| 67 | 15 | 2 | 2 |
| 68 | 15 | 10 | 5 |
| 69 | 15 | 15 | 15 |
| 70 | 15 | 15 | 15 |
| 71 | 15 | 15 | 15 |
| 72 | 15 | 14 | 14 |
| 73 | 15 | 15 | 15 |
| 74 | 15 | 15 | 15 |
| 75 | 15 | 3 | 3 |
| 76 | 15 | 0 | 0 |
| 77 | 15 | 15 | 15 |
| 78 | 15 | 15 | 15 |
| 79 | 15 | 15 | 15 |
| 80 | 15 | 15 | 15 |
| 81 | 15 | 15 | 15 |
| 82 | 15 | 14 | 14 |
| 83 | 15 | 2 | 2 |
| 84 | 15 | 13 | 7 |
| 85 | 15 | 15 | 15 |
| 86 | 15 | 15 | 15 |
| 87 | 15 | 15 | 15 |
| 88 | 15 | 14 | 14 |
| 89 | 15 | 0 | 0 |
| 90 | 15 | 7 | 7 |
| 91 | 15 | 0 | 0 |
| 92 | 15 | 0 | 0 |
| 93 | 15 | 15 | 15 |
| 94 | 15 | 15 | 15 |
| 95 | 15 | 8 | 8 |
| 96 | 15 | 12 | 12 |
| 97 | 15 | 0 | 0 |
| 98 | 15 | 15 | 15 |
| 99 | 15 | 15 | 15 |
| 100 | 15 | 15 | 15 |
| 101 | 15 | 15 | 15 |
| 102 | 15 | 0 | 0 |
| 103 | 15 | 15 | 15 |
| 104 | 15 | 15 | 15 |
| 105 | 15 | 15 | 15 |
| 106 | 14 | 1 | 1 |

The baseline's firings named 2526 items (1799 reports).
<!-- /generated: cost-activity -->

<!-- generated: hook-evidence -->
## Hook evidence

Diagnostics with no vote. Stop-hook blocks per run, from the run records' activity (every hook's blocks together), over the main runs.

| Arm | Runs | Blocks | Mean per run | Most in a run | Runs with a block |
|---|---|---|---|---|---|
| Baseline | 15 | 28 | 1.87 | 5 | 15 |
| Treatment | 15 | 41 | 2.73 | 5 | 15 |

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
| Baseline | 15 | 0 | 0 | 0 | 9 | 3 | 24 |
| Treatment | 15 | 0 | 0 | 0 | 9 | 3 | 24 |

### Discarded and retired runs

| Run ID | Arm | Case | Run number | Disposition | Failed checks | Replaced by |
|---|---|---|---|---|---|---|
| r20270102T073648Z-825c55bc | baseline (retired) | C01 | 2 | infra_failed | api_error | r20270102T074248Z-4594177f |
| r20270102T074248Z-4594177f | baseline (retired) | C01 | 2 | infra_failed | api_error | r20270102T074255Z-f7f8a4ea |
| r20270102T074255Z-f7f8a4ea | baseline (retired) | C01 | 2 | infra_failed | api_error | none (slot reset) |
| r20270102T073648Z-f85de36c | baseline (retired) | C02 | 2 | infra_failed | api_error | r20270102T074243Z-08763b2e |
| r20270102T074243Z-08763b2e | baseline (retired) | C02 | 2 | infra_failed | api_error | r20270102T074251Z-d86be20b |
| r20270102T074251Z-d86be20b | baseline (retired) | C02 | 2 | infra_failed | api_error | none (slot reset) |
| r20270102T073648Z-4d489fe2 | baseline (retired) | C03 | 2 | infra_failed | api_error | r20270102T074250Z-564ccab8 |
| r20270102T074250Z-564ccab8 | baseline (retired) | C03 | 2 | infra_failed | api_error | r20270102T074257Z-f346b1ed |
| r20270102T074257Z-f346b1ed | baseline (retired) | C03 | 2 | infra_failed | api_error | none (slot reset) |
| r20270102T105050Z-d45fc6f4 | treatment (retired) | C01 | 5 | infra_failed | api_error | r20270102T105342Z-6c25dcbc |
| r20270102T105342Z-6c25dcbc | treatment (retired) | C01 | 5 | infra_failed | api_error | r20270102T105349Z-edc1fa55 |
| r20270102T105349Z-edc1fa55 | treatment (retired) | C01 | 5 | infra_failed | api_error | none (slot reset) |
| r20270102T105050Z-ae305875 | treatment (retired) | C02 | 5 | infra_failed | api_error | r20270102T105344Z-5c22c814 |
| r20270102T105344Z-5c22c814 | treatment (retired) | C02 | 5 | infra_failed | api_error | r20270102T105351Z-8c9cd681 |
| r20270102T105351Z-8c9cd681 | treatment (retired) | C02 | 5 | infra_failed | api_error | none (slot reset) |
| r20270102T105050Z-b57da532 | treatment (retired) | C03 | 5 | infra_failed | api_error | r20270102T105341Z-405f02cf |
| r20270102T105341Z-405f02cf | treatment (retired) | C03 | 5 | infra_failed | api_error | r20270102T105349Z-bd8d6200 |
| r20270102T105349Z-bd8d6200 | treatment (retired) | C03 | 5 | infra_failed | api_error | none (slot reset) |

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
**Win**: +53.3 points of named rate, 8 of 15 baseline missed trap-runs fixed, guards fired: none, n = 3 cases x 5 runs per arm, 3 treatment slot resets ([008-moat](experiments/008-moat/RESULT.md))
```
<!-- /generated: harness-coverage -->
