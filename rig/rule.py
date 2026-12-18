"""Decision-rule constants (#11, #20) that ``rig/stats.py`` doesn't define.

The single source for the rule's values outside the statistics module.
``PREREG.md`` (#39) renders from these and from ``rig/stats.py``
(``TARGET_LIFT``, ``ASSUMED_OMEGA``, ``Z_ALPHA``, ``Z_BETA``, ``MIN_CASES``);
the reporter (#45-#47) applies them. Never retype a value elsewhere.

Scale: as in ``rig/stats.py``, scores and lifts are fractions on the 0-1
scale (one point of read coverage is 0.01).
"""

# Target metrics a hypothesis may name, and the directions it may expect.
# #11's rule (one-sided test that treatment > baseline, ceiling stop) is
# stated for an upward effect; "down" would need the rule mirrored first.
METRICS = ("read_coverage",)
DIRECTIONS = ("up",)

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

# Marks a PREREG.md field that a later ticket fills in. `rig lock` (#40)
# should refuse a file that still contains it.
PENDING_MARK = "PENDING"
