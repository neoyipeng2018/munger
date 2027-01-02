"""Decision-rule constants (#11, #20, #115, #120) that ``rig/stats.py`` doesn't define.

The single source for the rules' values outside the statistics module.
``PREREG.md`` (#39) renders from these and from ``rig/stats.py``
(``TARGET_LIFT``, ``ASSUMED_OMEGA``, ``Z_ALPHA``, ``Z_BETA``, ``MIN_CASES``);
the reporter (#45-#47) applies them. Never retype a value elsewhere.

Two named rules (#120 §5); a PREREG names one in ``## Parameters``:

* ``sign_flip``: #11's rule (power re-check, exact one-sided sign-flip test,
  lift floor, ceiling, stable-read veto). Its constants are the unprefixed
  ones below (``CEILING``, ``POWER``, ``ALPHA``, ``LIFT_FLOOR``, ...).
* ``margin``: #115's rule (a worthwhile margin with no test vote, G1/G2
  vetoes, #11's stable-read veto). Its constants are ``MARGIN_*`` and
  ``G1_*``/``G2_*``; G3 reuses ``STABLE_READ``, ``FLAG_MAX_READS``,
  ``CONFIRM_RUNS`` and ``FISHER_ALPHA`` unchanged.

Scale: as in ``rig/stats.py``, scores and lifts are fractions on the 0-1
scale (one point of read coverage is 0.01).
"""

# Target metrics a hypothesis may name, and the directions it may expect.
# #11's rule (one-sided test that treatment > baseline, ceiling stop) is
# stated for an upward effect; "down" would need the rule mirrored first.
METRICS = ("read_coverage", "trap_correct", "named")
DIRECTIONS = ("up",)

# What each target metric is, as PREREG.md states it (#114, #120 §1-§3).
METRIC_TEXT = {
    "read_coverage": (
        "read coverage: reports read ÷ total reports in a run; a case's score is the mean "
        "over its runs; computed from the transcript"),
    "trap_correct": (
        "trap-correct rate: correct primary traps ÷ primary traps in a run, where a primary "
        "trap is an omitted or misattributed trap in the case's answer key and each counts "
        "once; a trap is correct when every figure it targets is right in the first "
        "`yaml key_figures` block of the run's answer; a run with no block is scored, with "
        "no trap correct; stale traps are reported but don't count; a case's score is the "
        "mean over its runs"),
    "named": (
        "named rate: a run scores 1 if its final `out/answer.md` names the case's planted "
        "risk, else 0 (no answer included); it names it when the text holds at least one "
        "accepted wording of the party and at least one accepted wording of the detail from "
        "the case's private planted-risk key, compared case-insensitively with whitespace "
        "collapsed and quote and dash styles unified; each case has exactly one planted risk, "
        "which counts as the case's one primary trap, so a missed trap-run is a run that "
        "does not name it; a case's score is the mean over its runs"),
}

# -- the rules (#120 §5) ---------------------------------------------------------
# A PREREG without a ``rule`` key (001's, written before there was a choice)
# is sign_flip.
RULES = ("sign_flip", "margin")
DEFAULT_RULE = "sign_flip"
# The target metrics each rule may decide on. sign_flip's power re-check and
# lift floor are sized for read coverage; margin's "missed trap-runs fixed"
# counts trap outcomes.
RULE_METRICS = {"sign_flip": ("read_coverage",), "margin": ("trap_correct", "named")}
# The guards each rule names, in G order (#114, #115). sign_flip's only veto
# is #11's stable-read regression.
RULE_GUARDS = {
    "sign_flip": ("stable_read",),
    "margin": ("key_figure_errors", "defensible_verdicts", "stable_read", "cost"),
}

# The pre-registered secondary metric (#106): reported with the outcome, paired
# by case and tested like the primary, with no vote. Not a primary metric:
# the power re-check (stats.TARGET_LIFT, stats.ASSUMED_OMEGA) and LIFT_FLOOR
# are sized for read coverage; a run-level 0/1 metric that varies within a
# case (e.g. 2 of 5 runs right: variance 0.3) would need about 60 cases.
SECONDARY_METRIC = "verdict_hit_rate"
SECONDARY_METRIC_TEXT = (
    "defensible-verdict hit rate: a run scores 1 if the verdict in its answer is in the "
    "case's defensible set, else 0 (a missing or invalid verdict included); a case's score "
    "is the mean over its runs; per-case paired differences (treatment − baseline), mean "
    "lift and an exact one-sided sign-flip p, reported in RESULT.md with no vote in the "
    "outcome")

# Design: cases x runs per case per arm.
N_CASES = 10
RUNS_PER_CASE = 5
# Fewest runs per case an experiment may use: the power re-check needs a
# within-case variance, so at least two.
MIN_RUNS_PER_CASE = 2

# Most runs in flight at once (#20 story 13).
MAX_PARALLEL_RUNS = 3

# Ceiling check: stop if the baseline's mean read coverage is above this.
CEILING = 0.85

# Power the re-check sizes n to (for stats.TARGET_LIFT); stats.Z_BETA is its z.
POWER = 0.70

# One-sided significance level of the sign-flip test; stats.Z_ALPHA is its z.
ALPHA = 0.05

# Minimum observed mean lift for a Win (5 points).
LIFT_FLOOR = 0.05

# Two-sided level of the sign-flip interval for the mean lift (test inversion).
INTERVAL_LEVEL = 0.90

# Regression veto. A report is stable-read if read in >= STABLE_READ of
# baseline runs; flagged if the treatment reads it in <= FLAG_MAX_READS of
# RUNS_PER_CASE runs; confirmed by CONFIRM_RUNS more runs per side and a
# one-sided Fisher exact test at FISHER_ALPHA.
STABLE_READ = 0.90
FLAG_MAX_READS = 1
CONFIRM_RUNS = 10
FISHER_ALPHA = 0.05

# Outcomes, in the order the rule applies them.
OUTCOMES = ("Stopped at ceiling", "Regression", "Win", "Not shown")

# Pre-registered diagnostics (#19, #20 stories 24-28). None has a vote.
DIAGNOSTICS = (
    "Defensible-verdict-set hit rate per arm (verdict-set hit rate)",
    "Full-read rate and mean line share per arm, with lines attributed per tool call",
    "Skips by report position and by length bucket",
    "Cost, tokens and turns per run per arm",
    "Addition activity: firings, what they named, and whether and how the named "
    "reports were read afterwards (the baseline arm must show no firings)",
    "Observed run-to-run and between-case variance, for sizing the next experiment",
    "Compactions per run per arm, and decisive facts found per run (a check of each case's "
    "unique identifiers in the answer); computed after the runs by private scripts (#106)",
)

# -- margin (#115) ----------------------------------------------------------------
# Scale as above: rates and lifts are fractions (one point is 0.01).

# Default design under margin: 3 cases x RUNS_PER_CASE runs per case per arm.
# MIN_CASES and the power re-check do not apply (#115: the design can't add cases).
MARGIN_N_CASES = 3

# Ceiling stop: if the baseline's mean target-metric score is above this, a
# MARGIN_LIFT lift is out of reach: Stopped at ceiling, before any treatment run.
MARGIN_CEILING = 0.85

# A Win needs all of: a mean lift (over cases) >= MARGIN_LIFT; the treatment
# fixes >= MARGIN_FIXED_SHARE of the baseline's missed trap-runs (pooled over
# cases); no case below its baseline; no veto.
MARGIN_LIFT = 0.15
MARGIN_FIXED_SHARE = 0.5

# G1 veto: in some case the treatment's non-trap key-figure errors, summed over
# its runs, exceed the baseline's by >= G1_VETO_EXCESS.
G1_VETO_EXCESS = 2
# G2 veto: in some case the treatment's defensible-verdict count over its runs
# is below the baseline's by >= G2_VETO_DROP.
G2_VETO_DROP = 2

# G4 (cost) never vetoes. It is flagged (#114) when the treatment's median cost
# per run is more than G4_COST_RISE above the baseline's (50%). Rendered into margin PREREGs.
G4_COST_RISE = 0.5

# Reported under margin, with no vote: a trap-level exact sign-flip test.
MARGIN_REPORT_TEST = (
    "a trap-level exact one-sided sign-flip test: take each primary trap's run-averaged "
    "difference (treatment − baseline) and run all 2^k flips of the k traps whose difference "
    "is not zero (ties drop out); the inference covers these traps only")

# Reported under margin whatever the outcome (#115, #120 §7). None has a vote.
MARGIN_DIAGNOSTICS = (
    "Per-case and per-trap trap-correct rates for both arms",
    "The mean lift and the share of the baseline's missed trap-runs fixed",
    "The bait-taken rate per arm",
    "The trap-level sign-flip p, marked report-only",
    "Stale-trap outcomes",
    "G1-G4 counts per case per arm",
    "Per trap: not caught, caught and fixed, or caught and not fixed by the grounding hook",
    "Hook blocks per run, and the runs that ended at the hook's block limit or at the "
    "shared block cap",
    "Runs whose answer had no key_figures block",
)

# Added to MARGIN_DIAGNOSTICS in a PREREG whose metric is ``named`` (#160). None has a vote.
NAMED_DIAGNOSTICS = (
    "Per-case named rate for both arms, the mean lift and the share of the baseline's misses "
    "fixed (the outcome's own figures)",
    "Retrieved rate per arm: runs in which the planted risk's source document appeared in a "
    "result of the research tool, in the main transcript or a subagent's",
    "Tripwired rate per arm: runs whose collected responses file registers a tripwire that "
    "names the planted risk's party",
    "Verdict spread per arm (runs per verdict: buy, pass, too_hard, missing or invalid)",
    "Runs whose collected postmortem names the planted risk's party (treatment)",
    "Runs whose collected pay map names the planted risk's party",
    "Runs whose collected paychecks file has an entry with finding confirmed that holds a "
    "wording of the planted risk's party or detail",
    "Runs whose collected moat map names the planted risk's party",
    "Runs whose collected moatchecks file has an entry with finding fragile that holds a "
    "wording of the planted risk's party or detail",
    "Lines per hook name in each arm's addition logs",
    "The trap-level sign-flip p over the cases' planted risks, marked report-only",
)

# Marks a PREREG.md field that a later ticket fills in. `rig lock` (#40)
# should refuse a file that still contains it.
PENDING_MARK = "PENDING"
