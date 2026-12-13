# How many cases and runs does it take to detect a real improvement?

Resolves issue #4 (map: #2). The question is whether the starting bar of 5 cases × 3 runs per side can separate a real ~10-point lift from noise, which test to use, and how the regression rule should cope with flaky checklist items.

## Answer

- **5 cases × 3 runs per side can't do the job.** A paired permutation test over 5 cases can never reach two-sided p < 0.05. Its smallest possible p-value is 2/32 = 0.0625. One-sided, the smallest is 1/32 = 0.031, and only when all 5 cases improve. In the simulation below, the 5 × 3 design detects a true 10-point lift 18–29% of the time. The current win rule ("treatment mean > baseline mean") declares a win **46% of the time when the treatment does nothing.**
- **Recommended default: 10 cases × 5 runs per side** (100 runs per experiment). Power for a 10-point lift is about 0.7 when the lift varies a lot between cases and about 0.97 when it is uniform. If case authoring is the bottleneck rather than run cost, 8 × 5 is the floor. If cases are cheap, 15 × 3 is better: more cases help more than more runs once runs ≥ 3–5.
- **Test:** a one-sided **paired sign-flip permutation test on per-case mean differences**, at α = 0.05. The case is the unit of analysis. Runs are averaged within each case first, because they are clustered.
- **Regression rule:** replace "no previously-passing case breaks" with an item-level rule that has a confirmation step (below). Applied literally, the current rule fires 96% of the time under a null effect at 5 × 3.

## Why the case, not the run, is the unit

Runs of the same case aren't independent observations. They share the case's difficulty and trap. Miller (2024) treats eval questions as draws from a super-population. He shows that pooling the K resampled answers per question as if they were independent gives inconsistent standard errors: "computing a pooled standard error across all KN answers will be inconsistent" ([arXiv:2411.00640](https://arxiv.org/abs/2411.00640), §3.1). He recommends clustered or per-question-averaged analysis. In his examples, clustering raises standard errors by up to 3× (§2.2). Here each case is a cluster. Averaging a case's runs into one number per side, then working with the n = cases per-case differences, is the clustered analysis in its simplest form.

Resampling still helps, with diminishing returns. Averaging K runs divides the within-case (run-to-run) variance by K: Var = σ²/K (Miller §3.1). The between-case variance ω² doesn't shrink with K at all. Once σ²/K is small compared with ω², more runs buy almost nothing and more cases are the only lever (Miller §3.1, §5).

## Which test

| Option | Fit for n ≈ 5–20 cases | Notes |
|---|---|---|
| **Paired sign-flip permutation on per-case diffs** | **Recommended** | Exact and distribution-free under the null of a symmetric, zero-centred difference ([Ernst 2004, *Statistical Science* 19(4)](https://doi.org/10.1214/088342304000000396)). Enumerate all 2^n sign patterns (n ≤ ~15) or sample them. Easy to explain. Floor on p is 1/2^n one-sided. |
| Paired t / CLT interval with (clustered) SE | Not alone | Miller's paired SE (Eq. 7) is the right *quantity* for planning. But Bowyer, Aitchison & Ivanova (ICML 2025) show that CLT intervals, clustered ones included, "dramatically underestimat[e] uncertainty" below a few hundred datapoints ([arXiv:2503.01747](https://arxiv.org/abs/2503.01747), §3.2). Use it for back-of-envelope sizing only. |
| Bootstrap over cases | Not recommended | Same paper (§5): bootstrap intervals perform poorly at small n. With 10 cases there are few distinct resamples. |
| Paired Bayesian (Beta-Bernoulli) | Good optional complement | Bowyer et al. recommend paired Bayes for comparing two models on the same questions at small n (§3.4), and ship a library (`bayes_evals`). Worth adding later to report a credible interval on the lift. It fits pass/fail per case more naturally than the 0–100 checklist score. |
| Stratified permutation of runs *within* case | Only for "these exact cases" | If the cases are treated as fixed, swap baseline and treatment labels among runs within each case. This is valid, but it only says the treatment helps *on these cases*. It doesn't generalise to new traps, so it overfits a library that `main` keeps ratcheting against. |

Report the permutation p-value together with the mean lift and the count of cases that improved, got worse, or stayed flat. With 5 cases, only a 5/5 sweep can reach one-sided p ≤ 0.05. With 10 cases, the test tolerates a couple of losing cases if the gains elsewhere are large. With fewer than 5 cases, no result can be significant.

## Worked power estimate for a ~10-point lift

**Normal approximation (Miller 2024, §5, Eq. 9)**, one-sided α = 0.05 (z = 1.645), power 0.8 (z = 0.84):

n_cases = (z_α + z_β)² · (ω² + σ_A²/K + σ_B²/K) / δ²

Inputs are on a 0–1 score scale, with an assumed 8-item checklist where 40% of items are flaky (pass probability 0.2–0.8) and the rest are stable (0.05 or 0.95). Under those assumptions:

- Run-to-run variance of a case's score: σ² ≈ Σ p(1−p) / 8² ≈ (3.2·0.22 + 4.8·0.0475)/64 ≈ 0.0146, an SD of about **12 points per run**.
- K = 3: paired noise is 2σ²/3 ≈ 0.0097. K = 5: it is ≈ 0.0058.
- δ = 0.10, and (z_α + z_β)² = 2.485² ≈ 6.18.

| Between-case SD of the true lift (ω) | K = 3 | K = 5 |
|---|---|---|
| 0 (every case gains ~10 pts) | 6.18·0.0097/0.01 ≈ **6 cases** | ≈ **4 cases** (but the permutation floor needs ≥ 5–6) |
| 10 pts (the lift varies as much as its mean) | 6.18·0.0197/0.01 ≈ **12 cases** | 6.18·0.0158/0.01 ≈ **10 cases** |

Treat these figures as optimistic: CLT-based sizing understates the n you need at this scale (Bowyer et al.).

**Simulation** (`research/experiment_power_sim.py`, stdlib Python, 500 sims per cell, Monte Carlo error ±0.02). The treatment is a log-odds shift on every item, calibrated to a 10-point mean lift. The simulation uses the exact one-sided sign-flip test at α = 0.05.

Lift the same across cases (τ = 0):

| cases | R=1 | R=3 | R=5 | R=10 |
|---|---|---|---|---|
| 5 | 0.07 | 0.29 | 0.48 | 0.78 |
| 8 | 0.31 | 0.78 | 0.93 | 0.99 |
| 10 | 0.47 | 0.87 | 0.97 | 1.00 |
| 15 | 0.62 | 0.98 | 1.00 | 1.00 |
| 20 | 0.74 | 1.00 | 1.00 | 1.00 |

Lift heterogeneous across cases (τ equal to the mean shift, so some cases gain nothing or lose):

| cases | R=1 | R=3 | R=5 | R=10 |
|---|---|---|---|---|
| 5 | 0.05 | 0.18 | 0.26 | 0.33 |
| 8 | 0.23 | 0.44 | 0.57 | 0.73 |
| 10 | 0.30 | 0.60 | 0.69 | 0.79 |
| 15 | 0.46 | 0.82 | 0.88 | 0.93 |
| 20 | 0.62 | 0.90 | 0.96 | 0.98 |

The simulation agrees with the formula: about 8 cases at R = 3 when the lift is uniform, about 15 when it is heterogeneous. Harness additions such as an "inversion" prompt plausibly help some traps and not others, so the heterogeneous table is the safer planning assumption. Under that table, 10 × 5 gives about 0.7 and 15 × 3 to 15 × 5 gives 0.82–0.88.

The variance assumptions are guesses. **Re-estimate σ² and ω² from the first real experiment.** The pilot's baseline runs give σ² directly: it is the variance of a case's score across runs. Then rerun the script with matching parameters (`ITEMS`, `FLAKY_SHARE`). Madaan et al. ([arXiv:2406.10229](https://arxiv.org/abs/2406.10229)) make the same general point: measure run variance before trusting small score differences.

**Cost levers that don't spend power:**
- Run baseline and treatment in the same session window with the same pinned model, interleaved, so that drift affects both sides equally. Pairing only helps if the two sides share conditions.
- Baseline runs on an unchanged `main` can accumulate across experiments. That raises the effective K on the baseline side for free, as long as model and harness are unchanged since those runs were made. This feeds the "promotion mechanics" open question in #2.
- Stop early for futility: if after half the runs the treatment trails on most cases, abandon it. Don't stop early for *success*, because peeking inflates false wins unless a sequential design is pre-registered.

## The regression rule and flaky items

Applied literally, "no previously-passing case breaks" is mostly a flakiness detector. The simulation applies it under **no true effect**, item by item: an item that passed in all baseline runs fails in at least one treatment run.

| design | P(rule fires by chance) |
|---|---|
| 5 × 3 | 0.96 |
| 10 × 3 | 1.00 |

An item with a true pass rate of 0.8 passes 3/3 about half the time, then fails at least once in 3 treatment runs about half the time. Any library with flaky items will trip the rule on nearly every experiment.

**Recommended rule (two-stage):**

1. **Define "previously passing" on `main`'s history, not on one batch.** An item is *stable-pass* if it passed in ≥ 90% of all accumulated baseline runs, with at least 5 runs. An item between 20% and 80% is *flaky*. Flaky items count toward the mean score but never trigger the regression rule.
2. **Flag** a stable-pass item if it passes in ≤ 1 of R ≥ 5 treatment runs. At 10 × 5 this fires by chance about 9% of the time per experiment in the simulation, against 100% for the literal rule. (At R = 3 the "≤ 1 pass" rule still fires 57–83% of the time, which is one more reason to prefer R = 5.)
3. **Confirm** every flag by rerunning just that case 10 more times on each side. The regression is real only if the item's pass rate drops by at least 40 points and Fisher's exact test on the 2×2 table gives one-sided p < 0.05. A confirmed regression blocks the merge regardless of the mean. An unconfirmed flag is logged and ignored.

This keeps the intent of the rule (the ratchet must not quietly lose a capability `main` had) without letting coin-flip items veto every experiment.

**Fixing flaky items at the source** is better than tolerating them statistically. An item that sits at 40–60% on the baseline is usually ambiguous wording in the answer key, or a grader judgment call, rather than real agent uncertainty. When an item stays flaky over 10+ baseline runs, review its wording first. This belongs with the answer-key and grading tickets in #2.

## Recommended decision rule (summary)

A treatment wins if all three hold:

1. Mean lift > 0, and a one-sided paired sign-flip permutation p ≤ 0.05 over per-case mean differences (runs averaged within case).
2. Design ≥ 10 cases × 5 runs per side, or ≥ 15 × 3.
3. No *confirmed* regression on a stable-pass item, under the two-stage rule above.

Report: mean lift, the per-case lift distribution (cases up, down, flat), the p-value, flagged and confirmed regressions, and the observed σ² so the next experiment can be re-sized.

## Sources

- Evan Miller, "Adding Error Bars to Evals: A Statistical Approach to Language Model Evaluations," arXiv:2411.00640 (2024). §2.2 clustered SEs, §3.1 resampling K answers, §4.2 paired differences (Eq. 7), §5 power and sample size (Eqs. 9–10). https://arxiv.org/abs/2411.00640
- Sam Bowyer, Laurence Aitchison, Desi R. Ivanova, "Position: Don't Use the CLT in LLM Evals With Fewer Than a Few Hundred Datapoints," ICML 2025, arXiv:2503.01747. §3.2 clustered CLT fails at small n, §3.4 paired Bayes, §5 bootstrap. https://arxiv.org/abs/2503.01747
- Michael D. Ernst, "Permutation Methods: A Basis for Exact Inference," *Statistical Science* 19(4):676–685 (2004). doi:10.1214/088342304000000396
- Lovish Madaan et al., "Quantifying Variance in Evaluation Benchmarks," arXiv:2406.10229 (2024). https://arxiv.org/abs/2406.10229
- Simulation: `research/experiment_power_sim.py` in this branch. Its assumptions (8 items, 40% flaky) are stated in the file and are the main thing to recalibrate.
