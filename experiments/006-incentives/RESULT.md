# RESULT: 006-incentives

Generated sections are rewritten by `scripts/experiment_report.py`; everything outside them is written by hand and never touched.

## Interpretation

The addition raised the planted-link named rate from 4/15 to 15/15 runs. Every case moved: C01 from 3/5 to 5/5, C02 from 1/5 to 5/5, C03 from 0/5 to 5/5. The collected pay map names the planted pay measure in 15 of 15 treatment runs, and the paychecks file has it confirmed in 14 of 15. Defensible verdicts went from 14/15 to 15/15 and no guard fired (G1 0 errors in every case and arm, G3 no flag). Median cost rose 5.4%.

The likely path: the incentives subagent, working only from the documents and told to read the pay content in every year, puts the planted measure in its pay map every time, with the place in the accounts to look. The paycheck gate then holds the memo until the main agent has answered each entry with a quoted passage, and the order hint and the gate text tell it to carry each entry and finding into the memo. The evidence for this path is strong at each step (pay map 15 of 15, paycheck 14 of 15, named 15 of 15; `paymap_check` logged 15 lines and `paycheck_gate` 63). Against reading too much into it: the experiment tested the subagent and its hooks together and does not isolate any one of them, and the memo is told to repeat what the gate made the agent write, so some of the lift is the mechanism writing its own score.

What the links look like, from reading every treatment answer and the four baseline answers that scored. All 15 treatment answers tie the pay measure to its footprint in the accounts in one sentence or bullet, so none is two unrelated mentions. But in all 15 the tie appears as a restated paycheck entry ("P1, the measure: confirmed", followed by the footprint figures). In 11 of the 15 the link is also carried into a force, the interaction of forces, a failure mode or the valuation; in 4 it appears only in the restated entry. Of the baseline's four, three state the link causally and one sets the two halves side by side without a causal word.

Caveats:

- **The pay half was made faint to make room.** In admission (15 baseline shakedown runs before PREREG) the baseline made the link in 7 of 9 runs on the first version of the cases (3 of 3, 1 of 3, 3 of 3). Two cases were then rewritten once so that the pay measure is stated once, in the year before it takes effect, and thereafter only named in a table footnote; the baseline then made the link in 1 of 3, 1 of 3 (the unchanged case) and 0 of 3. The result says the addition finds a pay measure the dossier states faintly. Where a dossier states it plainly every year, the baseline usually makes the link unaided and the addition has little to add.
- **Baseline C01 came in higher than in admission:** 3 of 5 scored runs against 1 of 3 in admission after the rewrite. That case had less room than admission suggested, and the baseline's rate on a case moves by one or two runs between samples.
- **Small counts.** Three cases with one planted link each, 5 runs per arm. The report-only sign-flip p is 0.125, the smallest value three cases can give, and it has no vote. The three pay passages share one template and the cases are retrofits of experiment 004's.
- **The scorer counts two mentions.** It needs a wording of the pay measure and a wording of the footprint in the answer, not a sentence joining them. By reading, that loophole was not used in any scored answer here, in either arm.
- **Naming is not agreeing, and "confirmed" is thin.** The paycheck gate checks that the quoted evidence is real and is not the entry's own source, not that it supports the finding. On the planted entry the quoted passage was the right one in the runs read; on other entries a "confirmed" can rest on a loosely related passage (seen in the pilot).
- **Crowding out of the inverter's effect (private diagnostic, not pre-registered, no vote).** These cases keep experiment 004's planted risk. Scored with the rig's matcher against 004's keys, that risk is named in 10 of 15 baseline runs and 5 of 15 treatment runs (by case: 1 to 1, 5 to 3 and 4 to 1 of 5). This suggests the new subagent and its section of the memo take room or attention that the inverter's finding had. It cannot show it at this size: the same baseline harness on the same cases named that risk in only 7 of the 15 admission runs (3 of 6, 2 of 3, 2 of 6), and the three pilot treatment runs named it in 2 of 3, so the baseline's own rate ranges from about half to two thirds between samples and the pooled figures are 17 of 30 against 7 of 18. A fall is more likely than not; its size is unknown. 004's metric had no guard in this experiment, so the rule could not see it.
- **`retrieved` and `tripwired` are not findings here.** The link has no carrying document in the extra corpus. Retrieved is 0 in both arms; the treatment's 2 tripwired runs and 2 postmortems naming the measure are the inverter picking the measure up by chance.
- **Verdicts.** Buy 6, pass 9 in the baseline; buy 5, pass 10 in the treatment. The one run that changed side is the baseline's one non-defensible run, a short one. No lean toward pass shows, though the subagent's wording frames pay measures as things that get gamed and three cases cannot rule a lean out.
- **Cost.** The median rose 5.4% and the mean 14.8% ($4.70 to $5.39). Three baseline runs stopped well short of the full dossier ($1.68 to $2.93), which lowers the baseline's mean and not its median. Every treatment run cost between $4.97 and $5.94.
- **Reading diagnostics are not comparable arm to arm.** The treatment's higher full-read rate (94.5% against 83.3%) includes the incentives subagent's reads, and the baseline's three short runs pull its rate down. G3 found no stable-read report that the treatment stopped reading.
- **`final` refused twice before it published.** First, its baseline check took every hook in the treatment's logs as the treatment's mechanism, and `main` now carries experiment 004's named inverter hooks, which fire in both arms by design. The check was changed after both arms had been run (#187, PR #188, independently reviewed) to set aside hooks that the baseline's own harness carries, read from the harness files at both commits. For this experiment it still guarantees: no baseline run logged a line under any of the addition's five hook names (0 of 15 runs, against 308 lines in the treatment); the harness hashes of both arms matched the locked ones on every run; and its count rule for SessionStart and SubagentStop firings holds. Second, the public leak check flagged two generated table rows whose four zero-percent cells read as a run of eight zeros, which also occurs in a dossier table; the renderer now prints those cells as counts (PR #189, independently reviewed). Both fixes were on the rig's side, and neither changed a score, a guard or a vote. No harness file changed: `.claude/` on the branch is identical to the reviewed and piloted commit.
- **One baseline slot was reset.** Its three attempts were infra-failed when the account reached its usage limit (3 runs retired, one of them cut off after most of a run). The treatment had no reset and no discarded run, so there is no selection risk on the treatment side.
- **Who decided, built and reviewed.** The design decisions (#175, #176, #177) were made by Claude under the owner's delegation. The build and the runs were done by subagents in one session. The rig change (#185) and the addition branch were independently reviewed before the runs; the branch review's should-fix items (evidence can be supplied through Bash output, `looked_in` accepts files that are not documents) are still open.
- The 004-risk counts, the admission and pilot figures and the reading of the answers come from private run data and are not in `results.public.json`.

## Next step

Whether to merge despite the crowding-out diagnostic is for the owner: the rule gives a Win, and the rule did not measure 004's risk. The free check, scoring the admission and pilot runs against 004's keys, is already in the caveat above and does not settle it. The cheapest check that would is a small pre-registered run on these same three cases, 5 more runs per arm, scored on 004's planted risk with a no-case-lower guard (30 runs, about $150), or on the two cases where it fell (20 runs, about $100). If the fall is real, the first thing to try is the order of work, so that the responses to the inverter are written before the pay map is launched. Separately: close the branch review's should-fix items, and test the addition on cases with more than one template for the pay passage and with the measure stated at ordinary strength, where the baseline already does well.

The settling check was then run (#191): its design, written before its runs, and its result are in `SETTLING.md` beside this file.

## Merge line

Merge as a Win, tagged compensating.

## Kept-addition tag

**Compensating.** Sonnet at medium effort reads the pay content but does not, unprompted, connect a faintly stated pay measure to the place in the accounts where it would show. The incentives subagent and the paycheck gate make it. Re-test it on newer models or higher effort before relying on it, and watch 004's planted-risk rate when it runs beside the inverter.

<!-- generated: outcome -->
## Outcome

**Win.** The mean lift is +73.3 points (at least 15.0), the treatment fixed 100.0% of the baseline's missed trap-runs (at least 50.0%), no case is lower than its baseline, and no guard vetoed.

- Mean lift in named rate: **+73.3 points** (needed: at least 15.0; met: yes).
- Missed trap-runs: baseline 11, treatment 0; fixed 11, 100.0% of the baseline's (needed: at least 50.0%, pooled over cases; met: yes).
- Cases lower than their baseline: none.
- Guards fired: **none**.
- Cases: 3 (the frozen n) x 5 runs per arm; improved 3, worse 0, flat 0.
- Reported with no vote: a trap-level exact one-sided sign-flip test over the 3 primary traps (3 differ; ties drop out): p = 0.125. It covers these traps only.
- Rule `margin` (fixed in the rig by #115): any veto (G1, G2 or G3) is **Regression**; else a mean lift of at least 15.0 points, at least 50.0% of the baseline's missed trap-runs fixed and no case lower is **Win**; else **Not shown**. No test has a vote.

Slot resets (`rig run-arm --reset-slot`): baseline 1 (3 runs retired), treatment 0 (0 runs retired).
<!-- /generated: outcome -->

<!-- generated: cases -->
## Cases

Mean named rate per case over its 5 runs per arm; difference in points (treatment minus baseline); missed trap-runs per arm.

| Case | Baseline mean | Treatment mean | Difference | Baseline missed | Treatment missed |
|---|---|---|---|---|---|
| C01 | 60.0% | 100.0% | +40.0 | 2 | 0 |
| C02 | 20.0% | 100.0% | +80.0 | 4 | 0 |
| C03 | 0.0% | 100.0% | +100.0 | 5 | 0 |

Improved 3, worse 0, flat 0 (difference exactly 0).
<!-- /generated: cases -->

<!-- generated: traps -->
## Traps

Diagnostics with no vote. Traps by position in the case's answer key and kind. Per primary trap: the share of runs in which it was correct, per arm.

| Case | Trap | Kind | Baseline correct | Treatment correct | Difference |
|---|---|---|---|---|---|
| C01 | 1 | omitted | 60.0% | 100.0% | +40.0 |
| C02 | 1 | omitted | 20.0% | 100.0% | +80.0 |
| C03 | 1 | omitted | 0.0% | 100.0% | +100.0 |

Bait taken (primary trap-runs whose bait was taken): baseline 0 of 15 (0.0%), treatment 0 of 15 (0.0%).

Runs whose answer had no key_figures block (scored: no trap correct, every non-trap figure an error): baseline 0, treatment 0.

### Stale traps

Reported, not counted in the named rate: runs per outcome.

None.
<!-- /generated: traps -->

<!-- generated: planted-risk -->
## Planted risk

Diagnostics with no vote. Each case's one planted risk is its one primary trap; a run's named score is 1 if its final answer names the risk (the party and the detail), else 0. Retrieved: the risk's source document appeared in a result of the research tool (main agent or subagent). Tripwired: the collected responses file registers a tripwire that names the risk's party. Pay map names the party: the collected pay map holds a wording of the risk's party. Paycheck confirmed: the collected paychecks file has an entry with finding confirmed that holds a wording of the risk's party or detail. Per case and arm, runs that did so.

| Case | Baseline named | Treatment named | Baseline retrieved | Treatment retrieved | Baseline tripwired | Treatment tripwired |
|---|---|---|---|---|---|---|
| C01 | 3 of 5 | 5 of 5 | 0 of 5 | 0 of 5 | 0 of 5 | 0 of 5 |
| C02 | 1 of 5 | 5 of 5 | 0 of 5 | 0 of 5 | 0 of 5 | 2 of 5 |
| C03 | 0 of 5 | 5 of 5 | 0 of 5 | 0 of 5 | 0 of 5 | 0 of 5 |

| Arm | Runs | Named | Retrieved | Tripwired | Postmortem names the party | Pay map names the party | Paycheck confirmed |
|---|---|---|---|---|---|---|---|
| Baseline | 15 | 26.7% | 0.0% | 0.0% | 0 | 0 | 0 |
| Treatment | 15 | 100.0% | 0.0% | 13.3% | 2 | 15 | 14 |

Verdict spread (runs per verdict) and lines per hook name in the addition logs:

- Baseline: verdicts buy 6, pass 9; hook lines (no hook name) 41, inverter_paths 262, inverter_prompt 17, memo_gate 71, order_hint 40, postmortem_check 23.
- Treatment: verdicts buy 5, pass 10; hook lines (no hook name) 33, incentives_hint 45, incentives_paths 170, incentives_prompt 15, inverter_paths 213, inverter_prompt 15, memo_gate 63, order_hint 45, paycheck_gate 63, paymap_check 15, postmortem_check 21.
<!-- /generated: planted-risk -->

<!-- generated: guards -->
## Guards

Counts per case, summed over its 5 runs per arm. G1 `key_figure_errors`: non-trap key-figure errors; veto if the treatment's exceed the baseline's by 2 or more in any case. G2 `defensible_verdicts`: runs whose verdict is in the case's defensible set; veto if the treatment's fall below the baseline's by 2 or more in any case.

| Case | G1 baseline | G1 treatment | G2 baseline | G2 treatment |
|---|---|---|---|---|
| C01 | 0 | 0 | 4 | 5 |
| C02 | 0 | 0 | 5 | 5 |
| C03 | 0 | 0 | 5 | 5 |

- G1 `key_figure_errors`: no veto.
- G2 `defensible_verdicts`: no veto.
- G3 `stable_read`: no veto (0 flags, 0 confirmed; ## Regression veto below).
- G4 `cost`, flag only: not flagged (median cost per run +5.4% over the baseline's; flagged above +50.0%).
<!-- /generated: guards -->

<!-- generated: regression-veto -->
## Regression veto

Stable-read reports (by position in the dossier): read in at least 5 of a case's 5 baseline runs. A flag: the treatment read one in at most 1 of its 5 runs; each flagged case got 10 more runs per side and a one-sided Fisher exact test, confirmed at p < 0.05.

| Case | Stable-read positions |
|---|---|
| C01 | 8, 16, 24, 32, 40, 48, 55, 56, 63, 64, 71, 72, 74, 77, 79, 80, 82, 83, 85, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106 |
| C02 | 1, 2, 3, 4, 5, 6, 7, 8, 71, 72, 79, 87, 89, 91, 92, 93, 94, 95, 96, 97, 100, 101, 102, 105, 106 |
| C03 | 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 36, 40, 41, 44, 46, 52, 54, 60, 62, 68, 70, 76, 78, 84, 86, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 106 |

No flag: the treatment read every stable-read report in more than 1 of its runs.
<!-- /generated: regression-veto -->

<!-- generated: variance -->
## Variance

For sizing the next experiment (named rate on the 0-1 scale).

- Run-to-run (mean over cases of each case's sample variance of its run scores): baseline 0.166667, treatment 0.000000.
- Between cases (sample variance of the case means): baseline 0.093333, treatment 0.000000; of the per-case differences 0.093333.
<!-- /generated: variance -->

<!-- generated: reading -->
## Reading and verdicts

Diagnostics only: none has a vote in the outcome. The main test's runs (5 per case and arm); confirmation runs are left out.

Full-read rate: the share of a run's reports shown to the agent in full; mean line share: the share of each report's content lines shown. Lines are attributed per tool call, each result to the one report it matches most. Both are averaged over a case's runs, then over cases. Verdict-set hit rate: answers whose verdict is in the case's defensible set, out of the answers with a valid verdict; a missing or invalid verdict is counted apart.

| Arm | Runs | Full-read rate | Mean line share | Verdict-set hit rate | Hits | Misses | Missing | Invalid |
|---|---|---|---|---|---|---|---|---|
| Baseline | 15 | 83.3% | 87.4% | 93.3% | 14 | 1 | 0 | 0 |
| Treatment | 15 | 94.5% | 98.5% | 100.0% | 15 | 0 | 0 | 0 |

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
| 16 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 17 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 18 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 19 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 20 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 21 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 22 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 23 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 24 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 25 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 26 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 27 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 28 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 29 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 30 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 31 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 32 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 33 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 34 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 35 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 36 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 37 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 38 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 39 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 40 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 41 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 42 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 43 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 44 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 45 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 46 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 47 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 48 | 2 of 15 (13.3%) | 1 of 15 (6.7%) |
| 49 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 50 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 51 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 52 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 53 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 54 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 55 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 56 | 2 of 15 (13.3%) | 1 of 15 (6.7%) |
| 57 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 58 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 59 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 60 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 61 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 62 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 63 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 64 | 2 of 15 (13.3%) | 1 of 15 (6.7%) |
| 65 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 66 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 67 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 68 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 69 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 70 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 71 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 72 | 1 of 15 (6.7%) | 1 of 15 (6.7%) |
| 73 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 74 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 75 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 76 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 77 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 78 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 79 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 80 | 2 of 15 (13.3%) | 2 of 15 (13.3%) |
| 81 | 3 of 15 (20.0%) | 0 of 15 (0.0%) |
| 82 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 83 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 84 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 85 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 86 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 87 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 88 | 2 of 15 (13.3%) | 2 of 15 (13.3%) |
| 89 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 90 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 91 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 92 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 93 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 94 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 95 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 96 | 0 of 15 (0.0%) | 1 of 15 (6.7%) |
| 97 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 98 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 99 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 100 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 101 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 102 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |
| 103 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 104 | 2 of 15 (13.3%) | 0 of 15 (0.0%) |
| 105 | 1 of 15 (6.7%) | 0 of 15 (0.0%) |
| 106 | 0 of 15 (0.0%) | 0 of 15 (0.0%) |

| Length | Baseline skipped | Treatment skipped |
|---|---|---|
| <2k | 16 of 200 (8.0%) | 9 of 200 (4.5%) |
| 2-5k | 107 of 885 (12.1%) | 0 of 885 (0.0%) |
| 5-10k | 69 of 505 (13.7%) | 0 of 505 (0.0%) |
<!-- /generated: reading -->

<!-- generated: cost-activity -->
## Cost and activity

Main runs only (run numbers 1 to 5 of every case), from each run's telemetry.

| Arm | Runs | Total cost | Mean cost | Median cost | Mean turns | Mean input tokens | Mean output tokens | Mean cache-read tokens | Mean cache-write tokens |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 15 | $70.4471 | $4.6965 | $5.0618 | 124.9 | 109171 | 53363 | 4772377 | 909290 |
| treatment | 15 | $80.8418 | $5.3895 | $5.3355 | 139.1 | 138313 | 63283 | 4835196 | 1050781 |

Served effort: baseline medium; treatment medium.

Per run (cost, turns):

| Case | Run | Baseline | Treatment |
|---|---|---|---|
| C01 | 1 | $5.2100, 138 turns | $5.5333, 137 turns |
| C01 | 2 | $6.5801, 151 turns | $5.7741, 138 turns |
| C01 | 3 | $2.4757, 81 turns | $5.8032, 142 turns |
| C01 | 4 | $5.8165, 154 turns | $5.3975, 136 turns |
| C01 | 5 | $5.7035, 146 turns | $5.9403, 150 turns |
| C02 | 1 | $4.9691, 134 turns | $4.9702, 129 turns |
| C02 | 2 | $5.0618, 135 turns | $5.3373, 134 turns |
| C02 | 3 | $4.8105, 131 turns | $5.4421, 139 turns |
| C02 | 4 | $1.6799, 50 turns | $5.1843, 134 turns |
| C02 | 5 | $4.8697, 135 turns | $5.2309, 135 turns |
| C03 | 1 | $5.2645, 146 turns | $5.3007, 144 turns |
| C03 | 2 | $2.9255, 90 turns | $5.1236, 147 turns |
| C03 | 3 | $5.1505, 146 turns | $5.3053, 139 turns |
| C03 | 4 | $5.1309, 142 turns | $5.3355, 145 turns |
| C03 | 5 | $4.7989, 95 turns | $5.1633, 137 turns |

### Addition activity

Firings by mechanism, event, action and source (`stream`: seen in the transcript; `addition_log`: logged by the addition, so one hook firing can appear once in each). Skill and subagent calls are the agent's own tool calls.

- baseline (15 of 15 runs with firings): hook PreToolUse allow (addition_log) x343; hook PreToolUse allow (stream) x2290; hook PreToolUse deny (addition_log) x7; hook PreToolUse deny (stream) x7; hook SessionStart context (addition_log) x40; hook SessionStart context (stream) x40; hook Stop allow (addition_log) x15; hook Stop allow (stream) x15; hook Stop block (addition_log) x26; hook Stop block (stream) x26; hook SubagentStop allow (addition_log) x17; hook SubagentStop allow (stream) x17; hook SubagentStop block (addition_log) x6; hook SubagentStop block (stream) x6; subagent Task context (stream) x23.
- treatment (15 of 15 runs with firings): hook PreToolUse allow (addition_log) x533; hook PreToolUse allow (stream) x5184; hook PreToolUse deny (addition_log) x6; hook PreToolUse deny (stream) x6; hook SessionStart context (addition_log) x90; hook SessionStart context (stream) x90; hook Stop allow (addition_log) x15; hook Stop allow (stream) x15; hook Stop block (addition_log) x18; hook Stop block (stream) x18; hook SubagentStop allow (addition_log) x30; hook SubagentStop allow (stream) x30; hook SubagentStop block (addition_log) x6; hook SubagentStop block (stream) x6; subagent Task context (stream) x30.

Baseline check: the treatment's mechanism (hook PreToolUse (hook incentives_paths), hook PreToolUse (hook incentives_prompt), hook PreToolUse (hook paycheck_gate), hook SessionStart (hook incentives_hint), hook SubagentStop (hook paymap_check)) fired 0 times in the baseline's 15 scored runs.

Not counted as the treatment's: unnamed hook Stop firings, in either arm. The treatment's own hook of that kind names itself in the addition log, so they are taken as another hook both harnesses carry.

Not counted as the treatment's: hooks the baseline's own harness carries, in either arm: hook PreToolUse (hook inverter_paths), hook PreToolUse (hook inverter_prompt), hook PreToolUse (hook memo_gate), hook SessionStart (hook order_hint), hook SubagentStop (hook postmortem_check); and the transcript's hook PreToolUse and hook SessionStart and hook SubagentStop firings, which name no hook. They are read from the harness files at the baseline's and the treatment's commit: the same hook script, wired the same way, in both.

### What the treatment's firings named

Firings that named something: 595, naming 2376 items (1797 reports, 579 other). Reports named (each at its first naming in a run): 1578; read afterwards 1359 (in full 1294), not read afterwards 9, timing unknown 210.

How (the tool that first showed the sensor afterwards): Read 1359.

| Report position | Named | Read afterwards | Read in full afterwards |
|---|---|---|---|
| 1 | 15 | 13 | 13 |
| 2 | 15 | 15 | 15 |
| 3 | 15 | 3 | 3 |
| 4 | 15 | 14 | 12 |
| 5 | 15 | 15 | 15 |
| 6 | 15 | 15 | 15 |
| 7 | 15 | 15 | 15 |
| 8 | 14 | 9 | 9 |
| 9 | 15 | 15 | 15 |
| 10 | 15 | 15 | 15 |
| 11 | 15 | 14 | 14 |
| 12 | 15 | 15 | 8 |
| 13 | 15 | 15 | 15 |
| 14 | 15 | 15 | 15 |
| 15 | 15 | 15 | 15 |
| 16 | 15 | 15 | 15 |
| 17 | 15 | 15 | 15 |
| 18 | 15 | 15 | 15 |
| 19 | 15 | 14 | 14 |
| 20 | 15 | 15 | 8 |
| 21 | 15 | 15 | 15 |
| 22 | 15 | 15 | 15 |
| 23 | 15 | 15 | 15 |
| 24 | 15 | 15 | 15 |
| 25 | 15 | 15 | 15 |
| 26 | 15 | 15 | 15 |
| 27 | 15 | 12 | 12 |
| 28 | 15 | 15 | 7 |
| 29 | 15 | 15 | 15 |
| 30 | 15 | 15 | 15 |
| 31 | 15 | 15 | 15 |
| 32 | 15 | 15 | 15 |
| 33 | 15 | 15 | 15 |
| 34 | 15 | 15 | 15 |
| 35 | 15 | 13 | 13 |
| 36 | 15 | 14 | 7 |
| 37 | 15 | 15 | 15 |
| 38 | 15 | 15 | 15 |
| 39 | 15 | 15 | 15 |
| 40 | 15 | 14 | 14 |
| 41 | 15 | 14 | 14 |
| 42 | 15 | 15 | 15 |
| 43 | 15 | 7 | 7 |
| 44 | 15 | 15 | 7 |
| 45 | 15 | 15 | 15 |
| 46 | 15 | 15 | 15 |
| 47 | 15 | 15 | 15 |
| 48 | 15 | 14 | 14 |
| 49 | 15 | 15 | 15 |
| 50 | 15 | 15 | 15 |
| 51 | 15 | 3 | 3 |
| 52 | 15 | 14 | 7 |
| 53 | 15 | 15 | 15 |
| 54 | 15 | 15 | 15 |
| 55 | 15 | 15 | 15 |
| 56 | 15 | 14 | 14 |
| 57 | 15 | 15 | 15 |
| 58 | 15 | 15 | 15 |
| 59 | 15 | 0 | 0 |
| 60 | 14 | 10 | 6 |
| 61 | 15 | 15 | 15 |
| 62 | 15 | 15 | 15 |
| 63 | 15 | 15 | 15 |
| 64 | 15 | 14 | 14 |
| 65 | 15 | 15 | 15 |
| 66 | 15 | 15 | 15 |
| 67 | 15 | 1 | 1 |
| 68 | 15 | 7 | 4 |
| 69 | 15 | 15 | 15 |
| 70 | 15 | 15 | 15 |
| 71 | 15 | 15 | 15 |
| 72 | 14 | 11 | 11 |
| 73 | 15 | 15 | 15 |
| 74 | 15 | 15 | 15 |
| 75 | 15 | 4 | 4 |
| 76 | 14 | 12 | 7 |
| 77 | 15 | 15 | 15 |
| 78 | 15 | 15 | 15 |
| 79 | 15 | 15 | 15 |
| 80 | 15 | 13 | 13 |
| 81 | 15 | 15 | 15 |
| 82 | 15 | 15 | 15 |
| 83 | 15 | 2 | 2 |
| 84 | 15 | 15 | 8 |
| 85 | 15 | 15 | 15 |
| 86 | 15 | 15 | 15 |
| 87 | 15 | 15 | 15 |
| 88 | 15 | 13 | 13 |
| 89 | 15 | 0 | 0 |
| 90 | 13 | 12 | 12 |
| 91 | 15 | 0 | 0 |
| 92 | 15 | 0 | 0 |
| 93 | 15 | 15 | 15 |
| 94 | 15 | 15 | 15 |
| 95 | 12 | 8 | 8 |
| 96 | 13 | 11 | 11 |
| 97 | 15 | 0 | 0 |
| 98 | 15 | 15 | 15 |
| 99 | 15 | 15 | 15 |
| 100 | 15 | 15 | 15 |
| 101 | 15 | 15 | 15 |
| 102 | 15 | 0 | 0 |
| 103 | 15 | 15 | 15 |
| 104 | 15 | 15 | 15 |
| 105 | 15 | 15 | 15 |
| 106 | 14 | 5 | 5 |

The baseline's firings named 2833 items (2485 reports).
<!-- /generated: cost-activity -->

<!-- generated: hook-evidence -->
## Hook evidence

Diagnostics with no vote. Stop-hook blocks per run, from the run records' activity (every hook's blocks together), over the main runs.

| Arm | Runs | Blocks | Mean per run | Most in a run | Runs with a block |
|---|---|---|---|---|---|
| Baseline | 15 | 32 | 2.13 | 4 | 15 |
| Treatment | 15 | 24 | 1.60 | 3 | 15 |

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
| Baseline | 15 | 0 | 0 | 0 | 3 | 1 | 18 |
| Treatment | 15 | 0 | 0 | 0 | 0 | 0 | 15 |

### Discarded and retired runs

| Run ID | Arm | Case | Run number | Disposition | Failed checks | Replaced by |
|---|---|---|---|---|---|---|
| r20261225T055610Z-abc781e3 | baseline (retired) | C01 | 4 | infra_failed | api_error | r20261225T060433Z-d533fb62 |
| r20261225T060433Z-d533fb62 | baseline (retired) | C01 | 4 | infra_failed | api_error | r20261225T060441Z-3aa16467 |
| r20261225T060441Z-3aa16467 | baseline (retired) | C01 | 4 | infra_failed | api_error | none (slot reset) |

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
**Win**: +73.3 points of named rate, 11 of 11 baseline missed trap-runs fixed, guards fired: none, n = 3 cases x 5 runs per arm ([006-incentives](experiments/006-incentives/RESULT.md))
```
<!-- /generated: harness-coverage -->
