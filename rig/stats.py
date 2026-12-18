"""Statistics for the experiment decision rule (#11, #20, #43).

Pure functions, standard library only, no I/O.

Scale: scores and differences are fractions on the 0-1 scale, so one
"point" of read coverage is 0.01 (a 5-point lift is 0.05, a 10-point lift
is 0.10).

- ``sign_flip_p``: exact one-sided sign-flip permutation test on per-case
  mean differences (H1: treatment > baseline).
- ``sign_flip_interval``: two-sided interval for the mean lift, found by
  inverting the same test.
- ``fisher_one_sided``: one-sided Fisher exact test that the treatment reads
  a report less often than the baseline (regression confirmation).
- ``power_recheck``: how many cases the experiment needs, from the
  baseline's run-to-run variance.
"""

import math
import statistics
from collections import namedtuple
from itertools import product

# Two sums that differ by less than this fraction of the sum of the absolute
# (shifted) differences are treated as equal (a tie), so that floating-point
# noise in sums of decimal fractions such as 0.1 + 0.2 can't decide whether
# a flip is "at least as extreme". Relative, so it holds at any scale.
_TIE_EPS = 1e-9

# z-values for the power re-check: one-sided alpha = 0.05, power = 0.7.
Z_ALPHA = 1.645
Z_BETA = 0.524
# Lift the experiment is sized to detect (delta = 10 points).
TARGET_LIFT = 0.10
# Between-case SD of that lift assumed by #43 (omega = 10 points).
ASSUMED_OMEGA = 0.10
MIN_CASES = 6


def _flip_sums(diffs):
    """Return (sum of s_i * d_i, sum of s_i) for every sign vector s.

    The sign flips of ``diffs - delta`` have sum ``A - delta * B``, so this
    lets one enumeration serve every shift ``delta``.
    """
    pairs = []
    for signs in product((1, -1), repeat=len(diffs)):
        pairs.append(
            (sum(s * d for s, d in zip(signs, diffs)), sum(signs))
        )
    return pairs


def _tail_ps(diffs, delta, pairs):
    """One-sided p-values of the sign-flip test applied to ``diffs - delta``.

    Returns ``(p_upper, p_lower)``: the share of the 2**n flips whose sum is
    >= the observed sum, and the share whose sum is <= it. Ties count as at
    least as extreme on both sides.
    """
    n = len(diffs)
    observed = sum(diffs) - delta * n
    tol = _TIE_EPS * (sum(abs(d) for d in diffs) + n * abs(delta))
    upper = lower = 0
    for a, b in pairs:
        t = a - delta * b
        if t >= observed - tol:
            upper += 1
        if t <= observed + tol:
            lower += 1
    total = len(pairs)
    return upper / total, lower / total


def _check_diffs(diffs):
    diffs = [float(d) for d in diffs]
    if not diffs:
        raise ValueError("need at least one per-case difference")
    if not all(math.isfinite(d) for d in diffs):
        raise ValueError("per-case differences must be finite numbers")
    return diffs


def sign_flip_p(diffs):
    """Exact one-sided sign-flip p-value for H1: treatment > baseline.

    ``diffs`` holds one number per case: the treatment's mean run score minus
    the baseline's mean run score for that case. The statistic is the sum of
    the differences (equivalently their mean). Under H0 each difference is
    symmetric about zero, so all 2**n sign patterns are equally likely; all
    of them are enumerated, and

        p = #{sign patterns whose sum >= observed sum} / 2**n.

    Ties: a flipped sum equal to the observed sum counts as at least as
    extreme (``>=``), which keeps the test exact and conservative. The
    identity pattern always counts, so p >= 1/2**n. Sums within 1e-9 times
    sum(|d_i|) of each other are treated as equal, so float rounding can't
    break a tie at any scale.

    Zero differences: a case with difference exactly 0 stays in n and is
    flipped like any other, but flipping it changes nothing. Each zero
    doubles both the count of patterns at least as extreme and the total,
    so the p-value is the same as if the zero cases were dropped. In
    particular, n cases with k zeros and the rest positive give
    p = 1/2**(n - k), not 1/2**n.
    """
    diffs = _check_diffs(diffs)
    p_upper, _ = _tail_ps(diffs, 0.0, _flip_sums(diffs))
    return p_upper


def sign_flip_interval(diffs, level=0.90):
    """Two-sided ``level`` interval for the mean lift, by test inversion.

    Returns ``(lower, upper)`` on the scale of ``diffs``. A shift ``delta``
    is inside the interval iff neither one-sided sign-flip test rejects at
    ``alpha = (1 - level) / 2`` (0.05 for the default 90%) when applied to
    ``diffs - delta``:

        p_upper(delta) = #{flips with sum >= observed} / 2**n >= alpha, and
        p_lower(delta) = #{flips with sum <= observed} / 2**n >= alpha.

    The p-values are the ones ``sign_flip_p`` computes, with the same tie
    and zero-difference handling, so the interval can't contradict the test:
    ``sign_flip_p(diffs) < 0.05`` exactly when the 90% interval's lower
    bound is above 0. Both bounds are closed (the bound itself is inside).

    How the bounds are searched: flipping a set F of cases of
    ``diffs - delta`` lowers the sum by ``2 * sum(d_i - delta for i in F)``,
    so p_upper only changes where ``delta`` equals the mean of some
    non-empty subset of the diffs, and it never decreases as ``delta``
    grows (p_lower is the mirror image). Each bound is therefore one of the
    2**n - 1 subset means. These are sorted and binary-searched, testing
    each candidate with the actual sign-flip test: the lower bound is the
    smallest candidate the upper-tail test accepts, the upper bound the
    largest candidate the lower-tail test accepts. The result is exact up
    to float rounding, well inside the 0.1-point (0.001) tolerance #43
    allows. Cost is O(n * 2**n) per test and O(n) tests.

    Unbounded sides: if even the most extreme flip can't reach alpha
    (1/2**n >= alpha, i.e. n <= 4 at the 90% level), no shift is ever
    rejected on that side and the bound is ``-inf`` / ``+inf``.
    """
    diffs = _check_diffs(diffs)
    if not 0 < level < 1:
        raise ValueError("level must be between 0 and 1")
    alpha = (1 - level) / 2
    pairs = _flip_sums(diffs)
    n = len(diffs)

    candidates = sorted(
        sum(d for d, s in zip(diffs, mask) if s) / sum(mask)
        for mask in product((0, 1), repeat=n)
        if any(mask)
    )

    def accepted_upper(delta):
        return _tail_ps(diffs, delta, pairs)[0] >= alpha

    def accepted_lower(delta):
        return _tail_ps(diffs, delta, pairs)[1] >= alpha

    # Lower bound: p_upper is non-decreasing in delta. Find the first
    # candidate it accepts. If even the smallest is accepted, every shift
    # below it is too (p_upper is constant there at its minimum, 1/2**n).
    if accepted_upper(candidates[0] - 1.0):
        lower = -math.inf
    else:
        lo, hi = 0, len(candidates) - 1  # candidates[hi] is accepted:
        # the largest subset mean is max(diffs), where every flip ties or
        # lies above, so p_upper = 1.
        while lo < hi:
            mid = (lo + hi) // 2
            if accepted_upper(candidates[mid]):
                hi = mid
            else:
                lo = mid + 1
        lower = candidates[lo]

    # Upper bound: p_lower is non-increasing in delta. Find the last
    # candidate it accepts.
    if accepted_lower(candidates[-1] + 1.0):
        upper = math.inf
    else:
        lo, hi = 0, len(candidates) - 1  # candidates[lo] is accepted.
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if accepted_lower(candidates[mid]):
                lo = mid
            else:
                hi = mid - 1
        upper = candidates[lo]

    return lower, upper


def fisher_one_sided(*, treatment_read, treatment_total, baseline_read,
                     baseline_total):
    """One-sided Fisher exact p that the treatment reads a report less.

    The report was read in ``treatment_read`` of ``treatment_total``
    treatment runs and ``baseline_read`` of ``baseline_total`` baseline
    runs. The arguments are keyword-only because swapping the arms would
    silently test the opposite direction. Conditioning on the margins, the
    number of treatment runs that read it is hypergeometric, and

        p = P(X <= treatment_read),
        X ~ Hypergeometric(N = treatment_total + baseline_total,
                           K = treatment_read + baseline_read,
                           draws = treatment_total).
    """
    a_read, a_total = treatment_read, treatment_total
    b_read, b_total = baseline_read, baseline_total
    for name, v in (("treatment_read", a_read),
                    ("treatment_total", a_total),
                    ("baseline_read", b_read),
                    ("baseline_total", b_total)):
        if not isinstance(v, int) or v < 0:
            raise ValueError("%s must be a non-negative integer" % name)
    if a_read > a_total or b_read > b_total:
        raise ValueError("reads can't exceed totals")
    n_all = a_total + b_total
    reads = a_read + b_read
    denom = math.comb(n_all, a_total)
    tail = sum(
        math.comb(reads, x) * math.comb(n_all - reads, a_total - x)
        for x in range(0, a_read + 1)
    )
    return tail / denom


PowerRecheck = namedtuple("PowerRecheck", "n_required cases_to_add sigma2")
PowerRecheck.__doc__ = """Result of ``power_recheck``.

n_required: cases needed (at least 6).
cases_to_add: max(0, n_required - cases in the baseline).
sigma2: the run-to-run variance estimate used (a power input for FREEZE.md).
"""


def power_recheck(run_scores_by_case, runs_per_case):
    """Cases needed for power 0.7 to detect a 10-point lift.

    ``run_scores_by_case`` maps each case to the list of its baseline run
    scores (a list of lists also works); every case needs at least two runs.
    ``runs_per_case`` is K, the runs per case per arm in the design.

    sigma2 is the mean over cases of each case's within-case variance, using
    the sample variance (n - 1 denominator, ``statistics.variance``). Then

        n = ceil((1.645 + 0.524)**2 * (0.10**2 + 2 * sigma2 / K) / 0.10**2),

    raised to at least 6, and cases_to_add = max(0, n - number of cases).
    """
    if isinstance(run_scores_by_case, dict):
        cases = list(run_scores_by_case.values())
    else:
        cases = list(run_scores_by_case)
    if not cases:
        raise ValueError("need at least one case")
    if not isinstance(runs_per_case, int) or runs_per_case < 1:
        raise ValueError("runs_per_case must be a positive integer")
    variances = []
    for scores in cases:
        scores = [float(s) for s in scores]
        if len(scores) < 2:
            raise ValueError("each case needs at least two baseline runs")
        variances.append(statistics.variance(scores))
    sigma2 = sum(variances) / len(variances)
    raw = ((Z_ALPHA + Z_BETA) ** 2
           * (ASSUMED_OMEGA ** 2 + 2 * sigma2 / runs_per_case)
           / TARGET_LIFT ** 2)
    # Guard against float noise pushing an exact integer up by one.
    n_required = max(MIN_CASES, math.ceil(raw - 1e-9))
    return PowerRecheck(n_required, max(0, n_required - len(cases)), sigma2)
