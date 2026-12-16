"""Tests for rig.stats, checked against hand-computed values.

Scores and differences are on the 0-1 scale (1 point = 0.01).
"""

import math
import random
import unittest
from unittest import mock

from rig import stats
from rig.stats import (
    fisher_one_sided,
    power_recheck,
    sign_flip_interval,
    sign_flip_p,
)


class SignFlipPTest(unittest.TestCase):
    def test_n3_hand_computed(self):
        # diffs = 0.20, 0.10, -0.05; observed sum = 0.25.
        # All 8 sign patterns and their sums:
        #   + + +   0.20 + 0.10 - 0.05 =  0.25   >= 0.25  (the observed one)
        #   + + -   0.20 + 0.10 + 0.05 =  0.35   >= 0.25
        #   + - +   0.20 - 0.10 - 0.05 =  0.05
        #   + - -   0.20 - 0.10 + 0.05 =  0.15
        #   - + +  -0.20 + 0.10 - 0.05 = -0.15
        #   - + -  -0.20 + 0.10 + 0.05 = -0.05
        #   - - +  -0.20 - 0.10 - 0.05 = -0.35
        #   - - -  -0.20 - 0.10 + 0.05 = -0.25
        # 2 of 8 are >= 0.25, so p = 2/8 = 0.25.
        self.assertAlmostEqual(sign_flip_p([0.20, 0.10, -0.05]), 2 / 8)

    def test_n5_hand_computed_with_a_tie(self):
        # diffs = 0.30, 0.20, 0.10, -0.10, 0.05; observed sum = 0.55.
        # Flipping a set F of cases changes the sum to 0.55 - 2*sum(F), so a
        # pattern is >= observed iff sum(F) <= 0. Subsets with sum <= 0:
        #   {}                 0.00
        #   {-0.10}           -0.10
        #   {-0.10, 0.05}     -0.05
        #   {-0.10, 0.10}      0.00   (tie: counts as at least as extreme)
        # Every other subset has sum > 0 (e.g. {-0.10, 0.05, 0.10} = 0.05,
        # {-0.10, 0.20} = 0.10). So p = 4/32 = 0.125.
        self.assertAlmostEqual(
            sign_flip_p([0.30, 0.20, 0.10, -0.10, 0.05]), 4 / 32
        )

    def test_all_positive_gives_one_over_two_to_the_n(self):
        # Only the identity pattern reaches the observed sum.
        for n in range(1, 11):
            diffs = [0.01 * (i + 1) for i in range(n)]
            self.assertAlmostEqual(sign_flip_p(diffs), 1 / 2 ** n)

    def test_tie_tolerance_is_relative_to_the_scale(self):
        # Five positive diffs give p = 1/32 whatever their scale. A fixed
        # absolute tie tolerance treated every pattern of tiny diffs as a
        # tie with the observed sum and returned p = 1.
        for scale in (1e-12, 1e-10, 1.0, 1e6):
            diffs = [scale * d for d in (0.1, 0.2, 0.3, 0.4, 0.5)]
            self.assertAlmostEqual(sign_flip_p(diffs), 1 / 32)
            lower, upper = sign_flip_interval(diffs)
            self.assertAlmostEqual(lower / scale, 0.1)
            self.assertAlmostEqual(upper / scale, 0.5)

    def test_zero_differences_act_as_if_dropped(self):
        # diffs = 0.10, 0.00, 0.20. Subsets F with sum(F) <= 0: {} and {0.00}.
        # p = 2/8 = 1/4, the same as for [0.10, 0.20] alone.
        self.assertAlmostEqual(sign_flip_p([0.10, 0.0, 0.20]), 1 / 4)
        self.assertAlmostEqual(sign_flip_p([0.10, 0.20]), 1 / 4)

    def test_all_zero_gives_one(self):
        self.assertEqual(sign_flip_p([0.0, 0.0, 0.0]), 1.0)

    def test_all_negative_gives_one(self):
        self.assertEqual(sign_flip_p([-0.1, -0.2, -0.3]), 1.0)

    def test_empty_raises(self):
        with self.assertRaises(ValueError):
            sign_flip_p([])

    def test_non_finite_raises(self):
        # A NaN compares false with everything, so no pattern (not even the
        # observed one) would count as at least as extreme and p would be 0:
        # a silent "significant" result from bad input.
        for bad in (math.nan, math.inf, -math.inf):
            with self.assertRaises(ValueError):
                sign_flip_p([0.1, bad, 0.2, 0.3, 0.4])
            with self.assertRaises(ValueError):
                sign_flip_interval([0.1, bad, 0.2, 0.3, 0.4])


class SignFlipIntervalTest(unittest.TestCase):
    def test_n3_is_unbounded(self):
        # With 2**3 = 8 patterns the smallest possible one-sided p is
        # 1/8 = 0.125 >= 0.05, so no shift is ever rejected on either side.
        self.assertEqual(
            sign_flip_interval([0.20, 0.10, -0.05]), (-math.inf, math.inf)
        )

    def test_n5_hand_computed(self):
        # diffs = 0.30, 0.20, 0.10, -0.10, 0.05; alpha = 0.05 per side.
        # Lower bound. Shift delta = -0.10: diffs - delta =
        #   0.40, 0.30, 0.20, 0.00, 0.15.
        # Upper-tail patterns >= observed are those whose flipped set has
        # sum <= 0: {} and {0.00}, so p_upper = 2/32 = 0.0625 >= 0.05: kept.
        # Any delta < -0.10 makes all five shifted diffs > 0, so only {}
        # qualifies: p_upper = 1/32 = 0.03125 < 0.05: rejected.
        # Lower bound = -0.10 (= min diff).
        # Upper bound, mirror image. Shift delta = 0.30: diffs - delta =
        #   0.00, -0.10, -0.20, -0.40, -0.25.
        # Lower-tail patterns <= observed are those whose flipped set has
        # sum >= 0: {} and {0.00}, so p_lower = 2/32 >= 0.05: kept; any
        # delta > 0.30 leaves only {}: 1/32, rejected.
        # Upper bound = 0.30 (= max diff).
        lower, upper = sign_flip_interval([0.30, 0.20, 0.10, -0.10, 0.05])
        self.assertAlmostEqual(lower, -0.10, delta=0.001)
        self.assertAlmostEqual(upper, 0.30, delta=0.001)

    def test_n6_bound_is_an_inner_subset_mean(self):
        # diffs = -0.2, -0.1, 0.0, 0.1, 0.2, 0.3; 2**6 = 64 patterns.
        # p_upper(delta) = (1 + #{non-empty F: mean(F) <= delta}) / 64 must
        # be >= 0.05, i.e. >= 3.2/64, so at least 3 subset means <= delta.
        # Smallest subset means: {-0.2} = -0.2, {-0.2,-0.1} = -0.15, then
        # {-0.1}, {-0.2,0.0}, {-0.2,-0.1,0.0} all = -0.1. Third smallest is
        # -0.1, so the lower bound is -0.1 (just below it p = 3/64 = 0.047).
        # Largest subset means: {0.3} = 0.3, {0.2,0.3} = 0.25, then {0.2},
        # {0.1,0.3}, {0.1,0.2,0.3} all = 0.2. Upper bound = 0.2.
        lower, upper = sign_flip_interval([-0.2, -0.1, 0.0, 0.1, 0.2, 0.3])
        self.assertAlmostEqual(lower, -0.1, delta=0.001)
        self.assertAlmostEqual(upper, 0.2, delta=0.001)

    def test_never_contradicts_the_test(self):
        # p < 0.05 exactly when the 90% interval's lower bound is above 0,
        # and the bounds sit on the accept/reject edge of the test.
        rng = random.Random(43)
        for _ in range(40):
            n = rng.randint(5, 10)
            diffs = [round(rng.uniform(-0.3, 0.5), 2) for _ in range(n)]
            p = sign_flip_p(diffs)
            lower, upper = sign_flip_interval(diffs)
            self.assertEqual(p < 0.05, lower > 0, diffs)
            self.assertLessEqual(lower, sum(diffs) / n)
            self.assertGreaterEqual(upper, sum(diffs) / n)
            # Just outside the bound, the shifted diffs are rejected; at the
            # bound they are not.
            self.assertLess(sign_flip_p([d - lower + 0.002 for d in diffs]),
                            0.05)
            self.assertGreaterEqual(sign_flip_p([d - lower for d in diffs]),
                                    0.05)
            self.assertLess(sign_flip_p([upper + 0.002 - d for d in diffs]),
                            0.05)
            self.assertGreaterEqual(sign_flip_p([upper - d for d in diffs]),
                                    0.05)

    def test_all_positive_n5_excludes_zero(self):
        lower, upper = sign_flip_interval([0.1, 0.2, 0.3, 0.4, 0.5])
        self.assertAlmostEqual(lower, 0.1, delta=0.001)
        self.assertAlmostEqual(upper, 0.5, delta=0.001)


def fisher(t_read, t_total, b_read, b_total):
    """Shorthand for the tables below: treatment first, then baseline."""
    return fisher_one_sided(
        treatment_read=t_read, treatment_total=t_total,
        baseline_read=b_read, baseline_total=b_total,
    )


class FisherOneSidedTest(unittest.TestCase):
    def test_arms_must_be_named(self):
        # Swapping the arms flips the tail tested, so a positional call
        # (which arm is first?) is refused.
        with self.assertRaises(TypeError):
            fisher_one_sided(1, 4, 3, 4)
        self.assertAlmostEqual(
            fisher_one_sided(baseline_read=3, baseline_total=4,
                             treatment_read=1, treatment_total=4),
            17 / 70,
        )

    def test_lady_tasting_tea(self):
        # Fisher (1935): 8 cups, 4 of each kind, 3 of 4 identified correctly.
        # As a 2x2 table: treatment read 1 of 4, baseline read 3 of 4.
        # Margins: 8 runs, 4 reads, 4 treatment runs.
        # P(X = 0) = C(4,0)C(4,4)/C(8,4) = 1/70
        # P(X = 1) = C(4,1)C(4,3)/C(8,4) = 16/70
        # One-sided p = P(X <= 1) = 17/70 = 0.2429 (the textbook value).
        self.assertAlmostEqual(fisher(1, 4, 3, 4), 17 / 70)

    def test_confirmation_sized_regression(self):
        # Treatment reads 2 of 10, baseline 10 of 10. 12 reads in 20 runs.
        # Only 8 runs skipped the report, so treatment has at least 2 reads:
        # P(X <= 2) = P(X = 2) = C(12,2)C(8,8)/C(20,10) = 66/184756.
        self.assertAlmostEqual(fisher(2, 10, 10, 10), 66 / 184756)

    def test_edge_tables(self):
        # Treatment never reads, baseline always: P(X <= 0) = 1/C(20,10).
        self.assertAlmostEqual(fisher(0, 10, 10, 10), 1 / 184756)
        # Treatment always reads: X <= 10 is certain.
        self.assertEqual(fisher(10, 10, 0, 10), 1.0)
        # Nobody reads: the margins force X = 0.
        self.assertEqual(fisher(0, 10, 0, 10), 1.0)

    def test_no_difference_when_everyone_reads(self):
        self.assertEqual(fisher(5, 5, 5, 5), 1.0)

    def test_treatment_reading_more_is_not_significant(self):
        # Mirror of the tea table: P(X <= 3) = 1 - P(X = 4) = 69/70.
        self.assertAlmostEqual(fisher(3, 4, 1, 4), 69 / 70)

    def test_reads_over_total_raise(self):
        with self.assertRaises(ValueError):
            fisher(6, 5, 1, 5)


class PowerRecheckTest(unittest.TestCase):
    # (1.645 + 0.524)**2 = 2.169**2 = 4.704561.

    def test_hand_computed(self):
        # Case A runs 0.0, 0.5, 0.5, 0.5, 0.5: mean 0.4, squared deviations
        #   0.16 + 4 * 0.01 = 0.20, sample variance 0.20 / 4 = 0.05.
        # Case B runs all 0.8: variance 0.
        # sigma2 = (0.05 + 0) / 2 = 0.025. K = 5: 2 * 0.025 / 5 = 0.01.
        # n = ceil(4.704561 * (0.01 + 0.01) / 0.01) = ceil(9.409122) = 10.
        # 2 cases so far, so add 8.
        result = power_recheck(
            {"C01": [0.0, 0.5, 0.5, 0.5, 0.5], "C02": [0.8] * 5}, 5
        )
        self.assertEqual(result.n_required, 10)
        self.assertEqual(result.cases_to_add, 8)
        self.assertAlmostEqual(result.sigma2, 0.025)

    def test_ten_cases_hand_computed(self):
        # Ten cases each with sample variance 0.05: sigma2 = 0.05.
        # K = 5: 2 * 0.05 / 5 = 0.02.
        # n = ceil(4.704561 * 0.03 / 0.01) = ceil(14.113683) = 15; add 5.
        runs = {"C%02d" % i: [0.0, 0.5, 0.5, 0.5, 0.5] for i in range(10)}
        n_required, cases_to_add, sigma2 = power_recheck(runs, 5)
        self.assertEqual((n_required, cases_to_add), (15, 5))
        self.assertAlmostEqual(sigma2, 0.05)

    def test_fewer_runs_need_more_cases(self):
        # Same data as test_hand_computed with K = 1: 2 * 0.025 / 1 = 0.05.
        # n = ceil(4.704561 * 0.06 / 0.01) = ceil(28.227366) = 29.
        result = power_recheck([[0.0, 0.5, 0.5, 0.5, 0.5], [0.8] * 5], 1)
        self.assertEqual(result.n_required, 29)
        self.assertEqual(result.cases_to_add, 27)

    def test_floor_of_six(self):
        # sigma2 = 0: n = ceil(4.704561) = 5, raised to 6. 10 cases: add 0.
        runs = {"C%02d" % i: [0.7] * 5 for i in range(10)}
        result = power_recheck(runs, 5)
        self.assertEqual(result.n_required, 6)
        self.assertEqual(result.cases_to_add, 0)

    def test_omega_is_separate_from_the_target_lift(self):
        # Same data as test_hand_computed (sigma2 = 0.025, K = 5) with
        # omega = 0.20 and delta still 0.10:
        # n = ceil(4.704561 * (0.04 + 0.01) / 0.01) = ceil(23.522805) = 24.
        runs = {"C01": [0.0, 0.5, 0.5, 0.5, 0.5], "C02": [0.8] * 5}
        with mock.patch.object(stats, "ASSUMED_OMEGA", 0.20):
            result = power_recheck(runs, 5)
        self.assertEqual(result.n_required, 24)
        self.assertEqual(result.cases_to_add, 22)

    def test_single_run_case_raises(self):
        with self.assertRaises(ValueError):
            power_recheck({"C01": [0.5]}, 5)


if __name__ == "__main__":
    unittest.main()
