"""The final reporter, ``experiment_report.py final <exp>`` (#47; #20 stories
19-23, 28): the outcome by the pre-registered rule, and the results files.

Every test runs real arms (``rig run-arm``) and ``confirm`` against the fake
``claude`` through the real self-test gate (a planted pass), as
test_confirm.py does: ``FAKE_CLAUDE_READS`` decides which reports each run
reads, so every case's mean read coverage, the per-case differences, p, the
90% interval and the variances are known in advance and checked against
values computed by hand below.

The design is 6 cases x 2 runs per case (3 reports a case unless said
otherwise), so a case's mean coverage is a multiple of 1/6 and p is a
multiple of 1/64.

**Hand computation of p and the interval.** With per-case differences d_i,
p = #{flip sets F: sum over F of d_i <= 0} / 2^n (flipping F lowers the sum
by 2 x that amount; ties count). The 90% interval is the set of shifts delta
where neither one-sided test of d - delta rejects at 0.05, i.e. where at
least 4 of the 64 flips (4/64 = 0.0625 >= 0.05; 3/64 = 0.047 < 0.05) are at
least as extreme on each side.
"""

import contextlib
import json
import os
import re
import unittest
from fractions import Fraction

import support
from test_confirm import CONFIRM, READ_12, READ_123, SIX, ConfirmWorld, fisher
from test_freeze import FILES, RESULT, RESULTS_PUBLIC
from test_freeze import marker
from test_lock import ADDITION, BRANCH, EXP, FREEZE, PREREG
from test_reuse import SECOND, ReuseWorld
from test_run_arm import INFRA

from rig import paths, report, rule

# Cases C03-C05 read 3 then 2 reports in the treatment (+1/6); C06 reads the
# same as the baseline (0); C01 and C02 read everything (+2/6).
WIN_TREAT = {"C03": [READ_123, READ_12], "C04": [READ_123, READ_12],
             "C05": [READ_123, READ_12], "C06": [READ_12]}


def pct(x):
    return "%.1f%%" % (100 * x)


class FinalWorld(ConfirmWorld):
    def through_confirm(self, base=None, treat=None):
        self.through_treatment(base, treat)
        self.ok_confirm()

    def final(self):
        return self.report("final", EXP)

    def ok_final(self):
        res = self.final()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def refused_final(self, *needles):
        res = self.final()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        for needle in needles:
            self.assertIn(needle, res.stderr)
        return res

    def public(self):
        return json.loads((self.repo / RESULTS_PUBLIC).read_text(encoding="utf-8"))

    def result_md(self):
        return (self.repo / RESULT).read_text(encoding="utf-8")

    def final_results(self):
        return self.private_results().get("final")

    def record_path(self, rid):
        return paths.run_record_file(paths.run_dir(rid, self.env))

    @contextlib.contextmanager
    def edited(self, path, edit):
        """``path`` changed by ``edit(text) -> text`` inside the block, then restored."""
        before = path.read_bytes()
        text = edit(before.decode("utf-8"))
        self.assertNotEqual(text.encode("utf-8"), before, "the edit changed nothing")
        path.write_text(text, encoding="utf-8")
        try:
            yield
        finally:
            path.write_bytes(before)

    def edited_record(self, rid, change):
        """A run's record.json with ``change(record)`` applied, inside the block."""
        def edit(text):
            record = json.loads(text)
            change(record)
            return json.dumps(record, indent=2, sort_keys=True) + "\n"
        return self.edited(self.record_path(rid), edit)

    def edited_confirm(self, change):
        def edit(text):
            data = json.loads(text)
            change(data["confirm"])
            return json.dumps(data, indent=2, sort_keys=True) + "\n"
        return self.edited(paths.private_results_file(EXP, self.env), edit)

    def main_run(self, arm, case_id="C01", run_number=1):
        recs = [r for r in self.records(arm) if r["case_id"] == case_id
                and r["run_number"] == run_number and r["disposition"] == "valid"]
        self.assertEqual(len(recs), 1)
        return recs[0]["run_id"]

    def assert_case_rows(self, public, expected):
        """``expected``: ``{case: (baseline mean, treatment mean)}`` as Fractions."""
        rows = {r["case"]: r for r in public["cases"]}
        self.assertEqual(sorted(rows), sorted(expected))
        for case, (b, t) in expected.items():
            self.assertAlmostEqual(rows[case]["baseline_mean"], float(b))
            self.assertAlmostEqual(rows[case]["treatment_mean"], float(t))
            self.assertAlmostEqual(rows[case]["difference"], float(t - b))


class Win(FinalWorld):
    # Differences (in sixths): C01 +2, C02 +2, C03 +1, C04 +1, C05 +1, C06 0.
    # Mean lift 7/36 = 19.4 points. p: only F = {} and F = {C06} have a sum
    # <= 0, so p = 2/64 = 1/32 < 0.05: a Win.
    # Interval: at delta = 1/12, d - delta = (3, 3, 1, 1, 1, -1)/12 and the
    # flip sets {}, {C06}, {C06, C03}, {C06, C04}, {C06, C05} have a sum <= 0:
    # 5/64 >= 0.05, accepted; just below 1/12 only the first two do: 2/64,
    # rejected. So the lower bound is 1/12. At delta = 1/3, d - delta =
    # (0, 0, -1, -1, -1, -2)/6 and the sets of C01/C02 (4 of them) have a sum
    # >= 0: 4/64, accepted; above 1/3 only {} does: rejected. Upper bound 1/3.
    # Variances: baseline runs all agree (0); treatment C03-C05 runs 1 and
    # 2/3, sample variance 1/18 each, so the mean over cases is 3/18/6 = 1/36.
    # Between cases: baseline means all 2/3 (0); treatment means and the
    # differences: deviations from 7/36 of (5, 5, -1, -1, -1, -7)/36, squares
    # summing to 102/1296, over n - 1 = 5: 17/1080.

    def test_a_significant_lift_over_the_floor_is_a_win(self):
        self.through_confirm(treat=WIN_TREAT)
        res = self.ok_final()
        self.assertIn("Win", res.stdout)

        pub = self.public()
        self.assertEqual((pub["stage"], pub["outcome"], pub["experiment"], pub["n"],
                          pub["runs_per_case"]), ("final", "Win", EXP, 6, 2))
        self.assertEqual(pub["p"], 1 / 32)
        self.assertAlmostEqual(pub["mean_lift"], 7 / 36)
        self.assertAlmostEqual(pub["interval"][0], 1 / 12)
        self.assertAlmostEqual(pub["interval"][1], 1 / 3)
        self.assertEqual((pub["alpha"], pub["lift_floor"], pub["interval_level"]),
                         (0.05, 0.05, 0.9))
        two, five, four, six = (Fraction(2, 3), Fraction(5, 6), Fraction(4, 6), Fraction(1))
        self.assert_case_rows(pub, {"C01": (two, six), "C02": (two, six), "C03": (two, five),
                                    "C04": (two, five), "C05": (two, five), "C06": (four, four)})
        self.assertEqual((pub["improved"], pub["worse"], pub["flat"]), (5, 0, 1))
        self.assertEqual(pub["run_to_run_variance"]["baseline"], 0.0)
        self.assertAlmostEqual(pub["run_to_run_variance"]["treatment"], 1 / 36)
        self.assertEqual(pub["between_case_variance"]["baseline"], 0.0)
        self.assertAlmostEqual(pub["between_case_variance"]["treatment"], 17 / 1080)
        self.assertAlmostEqual(pub["between_case_variance"]["difference"], 17 / 1080)
        self.assertEqual(pub["case_set_version"], self.csv)
        self.assertEqual((pub["baseline_commit"], pub["treatment_commit"]),
                         (self.baseline_commit, self.treatment_commit()))
        self.assertEqual(sorted(pub["baseline_run_ids"]),
                         sorted(r["run_id"] for r in self.records("baseline")))
        self.assertEqual(sorted(pub["treatment_run_ids"]),
                         sorted(r["run_id"] for r in self.records("treatment")))
        # The veto, published with opaque IDs and report positions: no flag.
        reg = pub["regression"]
        self.assertIs(reg["confirmed_regression"], False)
        self.assertEqual(reg["stable_read"], {c: [1, 2] for c in SIX})
        self.assertEqual((reg["regression_flags"], reg["confirmations"]), ([], []))
        self.assertEqual(pub["slot_resets"], {"baseline": {"resets": 0, "retired_runs": 0},
                                              "treatment": {"resets": 0, "retired_runs": 0}})

        text = self.result_md()
        self.assertIn("<!-- generated: outcome -->", text)
        self.assertIn("**Win.**", text)
        self.assertIn("19.4 points", text)
        self.assertIn("| C03 | 66.7% | 83.3% | +16.7 |", text)
        self.assertIn("| C06 | 66.7% | 66.7% | 0.0 |", text)
        self.assertIn("## Interpretation", text)
        for name in FILES:
            self.assertNotIn(name.rsplit(".", 1)[0], text)

        private = self.final_results()
        self.assertEqual(private["outcome"], "Win")
        self.assertEqual(private["cases"]["C03"]["opaque_id"], "C03")
        self.assertEqual([r["read_coverage"] for r in private["cases"]["C03"]["treatment"]],
                         [1.0, 2 / 3])
        self.assertIn("<!-- generated: final -->",
                      paths.private_report_file(EXP, self.env).read_text(encoding="utf-8"))
        self.assertIn("confirm", self.private_results(), "the other stages' entries stay")

        # Regenerating keeps the prose a person wrote and restores the numbers.
        path = self.repo / RESULT
        path.write_text(text.replace("## Interpretation\n\n_To be written._",
                                     "## Interpretation\n\nThe hook did its job.")
                        .replace("**Win.**", "**Edited.**"), encoding="utf-8")
        self.ok_final()
        again = self.result_md()
        self.assertIn("The hook did its job.", again)
        self.assertIn("**Win.**", again)
        self.assertNotIn("**Edited.**", again)
        self.assertEqual(self.public(), pub)


class NotShownNotSignificant(FinalWorld):
    # As Win, but C05 reads the same as the baseline too: differences (2, 2,
    # 1, 1, 0, 0)/6, mean 1/6 (16.7 points, over the floor). Only F = {}, {C05},
    # {C06} and {C05, C06} have a sum <= 0, so p = 4/64 = 1/16 >= 0.05: Not
    # shown, though no case got worse. The
    # lower bound is 0 (at delta = 0 those 4 sets count, 4/64; just below 0
    # only {} does, 1/64); the upper bound is 1/3, as in Win (the four subsets
    # of C01 and C02 count, 4/64).
    #
    # (A negative difference needs a baseline whose runs disagree, since with
    # 2 runs the treatment must read every stable-read report in both or be
    # flagged; that variance would make the power re-check add cases.)
    #
    # Before the treatment completes, three of its slots are given up and
    # reset (rig run-arm --reset-slot): the outcome reports the resets per
    # arm, with the selection risk they carry.
    TREAT = {"C03": [READ_123, READ_12], "C04": [READ_123, READ_12], "C05": [READ_12],
             "C06": [READ_12]}

    def test_a_lift_that_is_not_significant_is_not_shown(self):
        self.experiment(cases=6, runs=2)
        self.install_reads({}, self.TREAT)
        self.ok_arm("baseline")
        self.freeze(6)
        self.install(reads=None, treatment_file=ADDITION, **INFRA)
        self.failed_arm("treatment", "no valid run after 3 attempts")
        for case in ("C01", "C02", "C03"):
            res = self.rig("run-arm", EXP, "treatment", "--reset-slot", case, "1",
                           "--reason", "infra outage, fixed")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.install_reads({}, self.TREAT)
        self.ok_arm("treatment")
        self.ok_confirm()
        self.ok_final()

        pub = self.public()
        self.assertEqual(pub["outcome"], "Not shown")
        self.assertEqual(pub["p"], 1 / 16)
        self.assertAlmostEqual(pub["mean_lift"], 1 / 6)
        self.assertAlmostEqual(pub["interval"][0], 0.0)
        self.assertAlmostEqual(pub["interval"][1], 1 / 3)
        self.assertEqual((pub["improved"], pub["worse"], pub["flat"]), (4, 0, 2))
        two = Fraction(2, 3)
        self.assert_case_rows(pub, {"C01": (two, Fraction(1)), "C02": (two, Fraction(1)),
                                    "C03": (two, Fraction(5, 6)), "C04": (two, Fraction(5, 6)),
                                    "C05": (two, two), "C06": (two, two)})
        # Treatment run-to-run: C03 and C04's runs 1 and 2/3 (1/18 each), over 6 cases.
        self.assertAlmostEqual(pub["run_to_run_variance"]["treatment"], 1 / 54)
        text = self.result_md()
        self.assertIn("**Not shown.**", text)
        self.assertIn("not significant", text)

        self.assertEqual(pub["slot_resets"], {"baseline": {"resets": 0, "retired_runs": 0},
                                              "treatment": {"resets": 3, "retired_runs": 9}})
        self.assertIn("Selection risk", text)
        self.assertIn("3 treatment slot resets", text)
        resets = self.final_results()["slot_resets"]["treatment"]
        self.assertEqual([r["reason"] for r in resets], ["infra outage, fixed"] * 3)


class NotShownUnderTheFloor(FinalWorld):
    # 9 reports a case: the baseline reads the first 6 in both runs (6/9);
    # the treatment C01-C05 read 7 then 6 (13/18: +1/18 each), C06 the same 6
    # (0). Differences (1, 1, 1, 1, 1, 0)/18: p = 2/64 = 1/32 < 0.05, but the
    # mean lift is 5/108 = 4.6 points, under the 5-point floor: Not shown.
    # Interval: at delta = 1/36, d - delta = (1, 1, 1, 1, 1, -1)/36, and F =
    # {}, {C06} and {C06, Ck} for each of the 5 others have a sum <= 0: 7/64,
    # accepted; just below 1/36 only {} and {C06} do: 2/64, rejected. Lower
    # bound 1/36. At delta = 1/18, d - delta = (0, 0, 0, 0, 0, -1)/18 and the
    # 32 subsets of the zeros have a sum >= 0: accepted; above 1/18 only {}
    # does: rejected. Upper bound 1/18.
    REPORTS = {c: 9 for c in SIX}
    SIX_READ = [1, 2, 3, 4, 5, 6]
    SEVEN_READ = [1, 2, 3, 4, 5, 6, 7]

    def test_a_significant_lift_under_the_floor_is_not_shown(self):
        base = {c: [self.SIX_READ] for c in SIX}
        treat = {c: [self.SEVEN_READ, self.SIX_READ] for c in SIX[:5]}
        treat["C06"] = [self.SIX_READ]
        self.through_confirm(base, treat)
        self.ok_final()
        pub = self.public()
        self.assertEqual(pub["outcome"], "Not shown")
        self.assertEqual(pub["p"], 1 / 32)
        self.assertAlmostEqual(pub["mean_lift"], 5 / 108)
        self.assertAlmostEqual(pub["interval"][0], 1 / 36)
        self.assertAlmostEqual(pub["interval"][1], 1 / 18)
        self.assertEqual((pub["improved"], pub["worse"], pub["flat"]), (5, 0, 1))
        text = self.result_md()
        self.assertIn("**Not shown.**", text)
        self.assertIn("under the 5-point floor", text)
        self.assertIn("4.6 points", text)


class NotShownJustUnderTheFloor(FinalWorld):
    # C01-C04 have 8 reports, C05-C06 have 9 (#20 allows 8-10). The baseline
    # reads the first 6 in both runs; the treatment reads 7 then 6 in C01-C03
    # (+1/16 each) and in C05-C06 (+1/18 each), and 6 in C04 (0). Mean lift
    # (3/16 + 2/18) / 6 = 43/864 = 4.977 points: under the 5-point floor,
    # though "%.1f" rounds it to 5.0. p = 2/64 (F = {} and {C04}): significant.
    # Interval: at delta = 1/36, F = {}, {C04}, {C04, C05} and {C04, C06} have
    # a sum <= 0 (4/64, accepted; just below, 2/64); at delta = 1/16 the 8
    # subsets of C01-C03 have a sum >= 0 (8/64, accepted; above, 1/64). So
    # 1/36 to 1/16.
    REPORTS = {"C01": 8, "C02": 8, "C03": 8, "C04": 8, "C05": 9, "C06": 9}
    SIX_READ = [1, 2, 3, 4, 5, 6]
    SEVEN_READ = [1, 2, 3, 4, 5, 6, 7]

    def test_the_lift_is_never_printed_as_reaching_the_floor_it_misses(self):
        base = {c: [self.SIX_READ] for c in SIX}
        treat = {c: [self.SEVEN_READ, self.SIX_READ] for c in ("C01", "C02", "C03", "C05",
                                                                "C06")}
        treat["C04"] = [self.SIX_READ]
        self.through_confirm(base, treat)
        res = self.ok_final()
        pub = self.public()
        self.assertEqual(pub["outcome"], "Not shown")
        self.assertEqual(pub["p"], 1 / 32)
        self.assertAlmostEqual(pub["mean_lift"], 43 / 864)
        self.assertAlmostEqual(pub["interval"][0], 1 / 36)
        self.assertAlmostEqual(pub["interval"][1], 1 / 16)
        text = self.result_md()
        self.assertIn("under the 5-point floor", text)
        # Not "5.0 points", which reads as meeting the floor.
        self.assertIn("**4.98 points**", text)
        self.assertNotIn("5.0 points", text)
        self.assertIn("mean lift 4.98 points", res.stdout)


class Worse(FinalWorld):
    # Cases where the treatment does worse than the baseline. With 2 runs the
    # treatment must read every stable-read report in both runs (or be
    # flagged), so a negative difference comes from a baseline that read an
    # extra, not stable-read, report in one run. 9 reports a case: C01-C04's
    # baseline reads the first 6 in both runs and the treatment 7 then 6
    # (+1/18 each); C05-C06's baseline reads 7 then 6 and the treatment 6 in
    # both (-1/18 each). Baseline sigma2 = 2 x (1/162) / 6 = 1/486, so the
    # power re-check still needs only 6 cases (2.169^2 x 1.206 = 5.7).
    # Differences (1, 1, 1, 1, -1, -1)/18, mean 1/54 (1.9 points). p: F has a
    # sum <= 0 when it holds at least as many of C01-C04 as... none of them
    # more than of C05-C06: 1 (no negative case) + 2 x (1 + 4) (one) + (1 + 4 +
    # 6) (both) = 22, p = 22/64 = 11/32. Interval: at delta = -1/18, d - delta
    # = (2, 2, 2, 2, 0, 0)/18 and the 4 subsets of C05-C06 have a sum >= 0
    # (4/64, accepted; below, 1/64): lower bound -1/18. Mirror image above:
    # upper bound 1/18. Variances: run-to-run 2/162/6 = 1/486 (baseline) and
    # 4/162/6 = 1/243 (treatment); between cases, case means (12, 12, 12, 12,
    # 13, 13)/18 and the mirror: 1/1215 each; the differences 4/1215.
    REPORTS = {c: 9 for c in SIX}
    SIX_READ = [1, 2, 3, 4, 5, 6]
    SEVEN_READ = [1, 2, 3, 4, 5, 6, 7]

    def test_cases_that_got_worse_are_counted_and_widen_the_interval(self):
        base = {c: [self.SIX_READ] for c in SIX[:4]}
        base.update({c: [self.SEVEN_READ, self.SIX_READ] for c in SIX[4:]})
        treat = {c: [self.SEVEN_READ, self.SIX_READ] for c in SIX[:4]}
        treat.update({c: [self.SIX_READ] for c in SIX[4:]})
        self.through_confirm(base, treat)
        self.ok_final()
        pub = self.public()
        self.assertEqual(pub["outcome"], "Not shown")
        self.assertEqual(pub["p"], 11 / 32)
        self.assertAlmostEqual(pub["mean_lift"], 1 / 54)
        self.assertAlmostEqual(pub["interval"][0], -1 / 18)
        self.assertAlmostEqual(pub["interval"][1], 1 / 18)
        self.assertEqual((pub["improved"], pub["worse"], pub["flat"]), (4, 2, 0))
        self.assertIs(pub["regression"]["confirmed_regression"], False)
        self.assertEqual(pub["regression"]["regression_flags"], [])
        six, seven = Fraction(6, 9), Fraction(7, 9)
        mid = (six + seven) / 2
        self.assert_case_rows(pub, {"C01": (six, mid), "C02": (six, mid), "C03": (six, mid),
                                    "C04": (six, mid), "C05": (mid, six), "C06": (mid, six)})
        self.assertAlmostEqual(pub["run_to_run_variance"]["baseline"], 1 / 486)
        self.assertAlmostEqual(pub["run_to_run_variance"]["treatment"], 1 / 243)
        self.assertAlmostEqual(pub["between_case_variance"]["baseline"], 1 / 1215)
        self.assertAlmostEqual(pub["between_case_variance"]["treatment"], 1 / 1215)
        self.assertAlmostEqual(pub["between_case_variance"]["difference"], 4 / 1215)
        text = self.result_md()
        self.assertIn("| C05 | 72.2% | 66.7% | -5.6 |", text)
        self.assertIn("Improved 4, worse 2, flat 0", text)
        self.assertIn("-5.6 to 5.6 points", text)


class Regression(FinalWorld):
    # C01: the baseline reads 01 and 02 in both runs; the treatment reads 03,
    # then 01 and 03 (mean 3/6 against 4/6: -1/6), so 01 (read once) and 02
    # (never) are flagged. Confirmation (test_confirm.FlagConfirmed's): 01
    # read in 9 of 10 baseline and 3 of 10 treatment runs, p = 1826/184756 <
    # 0.05, confirmed; 02 in 10 and 10, p = 1, not confirmed. The other cases
    # read everything in the treatment (+2/6): differences (-1, 2, 2, 2, 2,
    # 2)/6, mean 1/4, p = 2/64 (F = {} and {C01}) < 0.05 and 25 points over
    # the floor -- a Win but for the confirmed regression, which vetoes it.
    BASE = {"C01": [READ_12, READ_12] + [READ_12] * 9 + [[2]]}
    TREAT = {"C01": [[3], [1, 3]] + [READ_12] * 3 + [[2]] * 7}

    def test_a_confirmed_regression_vetoes_a_win(self):
        self.through_confirm(self.BASE, self.TREAT)
        res = self.ok_final()
        self.assertIn("Regression", res.stdout)
        pub = self.public()
        self.assertEqual(pub["outcome"], "Regression")
        self.assertEqual(pub["p"], 1 / 32)
        self.assertAlmostEqual(pub["mean_lift"], 1 / 4)
        self.assertAlmostEqual(pub["interval"][0], 1 / 12)
        self.assertAlmostEqual(pub["interval"][1], 1 / 3)
        self.assertEqual((pub["improved"], pub["worse"], pub["flat"]), (5, 1, 0))

        reg = pub["regression"]
        self.assertIs(reg["confirmed_regression"], True)
        self.assertEqual(reg["stable_read"]["C01"], [1, 2])
        self.assertEqual(reg["regression_flags"], [
            {"case": "C01", "position": 1, "treatment_reads": 1, "treatment_runs": 2},
            {"case": "C01", "position": 2, "treatment_reads": 0, "treatment_runs": 2}])
        got = {c["position"]: c for c in reg["confirmations"]}
        self.assertEqual(sorted(got), [1, 2])
        self.assertEqual((got[1]["case"], got[1]["treatment_read"], got[1]["treatment_total"],
                          got[1]["baseline_read"], got[1]["baseline_total"], got[1]["confirmed"]),
                         ("C01", 3, CONFIRM, 9, CONFIRM, True))
        self.assertAlmostEqual(got[1]["fisher_p"], fisher(3, 9))
        self.assertAlmostEqual(got[1]["fisher_p"], 1826 / 184756)
        self.assertEqual((got[2]["treatment_read"], got[2]["baseline_read"], got[2]["confirmed"]),
                         (CONFIRM, CONFIRM, False))
        self.assertAlmostEqual(got[2]["fisher_p"], 1.0)
        conf_ids = pub["confirmation_run_ids"]
        self.assertEqual(len(conf_ids["baseline"]), CONFIRM)
        self.assertEqual(len(conf_ids["treatment"]), CONFIRM)
        self.assertEqual(sorted(conf_ids["baseline"] + conf_ids["treatment"]),
                         sorted(r["run_id"] for r in self.confirmation_records()))

        text = self.result_md()
        self.assertIn("**Regression.**", text)
        self.assertIn("| C01 | 1 | 1 of 2 |", text)
        for name in FILES:
            self.assertNotIn(name.rsplit(".", 1)[0], text)
        self.assertEqual(self.final_results()["outcome"], "Regression")

        # The integrity checks cover the confirmation runs too.
        rid = conf_ids["treatment"][0]
        with self.edited_record(rid, lambda r: r.update(settings=r["settings"] + " ")):
            self.refused_final("run line", rid)
        with self.edited_record(rid, lambda r: r["lock_hashes"].update(
                baseline_commit="0" * 40)):
            self.refused_final("lock_hashes", rid)
        rid = conf_ids["baseline"][0]
        with self.edited_record(rid, lambda r: r.update(harness_hash="f" * 64)):
            self.refused_final("harness hash")
        self.ok_final()


GOLDEN = support.FIXTURES / "golden" / "sign_flip_001_shape"
_RUN_ID = re.compile(r"r\d{8}T\d{6}Z-[0-9a-f]{8}")
_HEX = re.compile(r"\b[0-9a-f]{64}\b|\b[0-9a-f]{40}\b")


def normalized(texts):
    """``texts`` with run IDs, commits and hashes replaced by placeholders
    numbered in order of first appearance (over all of them, in order), and
    unquoted."""
    seen = {}

    def sub(kind, rx, text):
        def repl(m):
            return seen.setdefault((kind, m.group(0)), "<%s %d>" % (
                kind, sum(1 for k, _ in seen if k == kind) + 1))
        return rx.sub(repl, text)

    # YAML quotes a value that starts with a digit: whether a hash is quoted
    # varies with the hash.
    return [re.sub(r'"(<(?:hex|run) \d+>)"', r"\1", sub("hex", _HEX, sub("run", _RUN_ID, t)))
            for t in texts]


class SignFlipUnchanged(FinalWorld):
    maxDiff = None

    """#133: ``freeze`` and ``final`` on experiment 001's shape (a PREREG with
    no ``rule`` or ``guards``: sign_flip deciding on read coverage) give
    exactly what they gave before the margin rule existed: FREEZE.md,
    RESULT.md, results.public.json and final's stdout are compared byte for
    byte with outputs recorded before #133 (run IDs, commits and hashes
    numbered, as they differ from run to run). The scenario is Regression's
    (flags, Fisher confirmations, a vetoed Win). ``RIG_WRITE_GOLDEN=1``
    rewrites the recording."""

    def experiment(self, cases=4, runs=2, lock=True):
        # 001's PREREG predates #132: its ## Parameters has no rule or guards.
        super().experiment(cases=cases, runs=runs, lock=False)
        text = self.edit_prereg("rule: sign_flip\n", "")
        text = re.sub(r"guards:\n(  - \w+\n)+", "", text, count=1)
        self.assertNotIn("guards:", text.split("## Hypothesis")[0])
        self.commit_file(PREREG, text)
        if lock:
            self.ok_lock()
        self.baseline_commit = self.git("rev-parse", "main")

    def test_freeze_and_final_outputs_are_byte_for_byte_unchanged(self):
        self.through_confirm(Regression.BASE, Regression.TREAT)
        from rig import experiment, lock
        prereg = experiment.parse_prereg(
            lock.read_locked(EXP, "prereg", self.repo, self.env).decode("utf-8"))
        self.assertEqual((prereg["rule"], prereg["metric"]), ("sign_flip", "read_coverage"))
        res = self.ok_final()
        names = ("FREEZE.md", "results.public.json", "RESULT.md", "final.stdout")
        got = normalized([(self.repo / FREEZE).read_text(encoding="utf-8"),
                          (self.repo / RESULTS_PUBLIC).read_text(encoding="utf-8"),
                          self.result_md(), res.stdout.replace(str(self.tmp), "<tmp>")])
        if os.environ.get("RIG_WRITE_GOLDEN") == "1":
            GOLDEN.mkdir(parents=True, exist_ok=True)
            for name, text in zip(names, got):
                (GOLDEN / name).write_text(text, encoding="utf-8")
        for name, text in zip(names, got):
            with self.subTest(file=name):
                self.assertEqual(text, (GOLDEN / name).read_text(encoding="utf-8"))
        self.assertEqual(self.public()["outcome"], "Regression")


class Refusals(FinalWorld):
    def test_every_integrity_check_refuses_and_nothing_is_written(self):
        self.through_treatment(treat=WIN_TREAT)
        # Before confirm: no veto to read.
        self.refused_final("confirm")
        self.ok_confirm()
        public = (self.repo / RESULT, self.repo / RESULTS_PUBLIC)

        def refused(*needles):
            self.refused_final(*needles)
            for path in public:
                self.assertFalse(path.exists(), path)
            self.assertNotIn("final", self.private_results())

        with self.edited_confirm(lambda c: c.update(complete=False, confirmed_regression=None)):
            refused("confirm", "incomplete")
        with self.edited_confirm(lambda c: c.update(confirmed_regression=True)):
            refused("confirm", "does not match")

        base = self.main_run("baseline", "C02", 2)
        treat = self.main_run("treatment", "C04", 1)
        # Lock hashes (PREREG; FREEZE for the treatment), as the ledger holds them.
        with self.edited_record(base, lambda r: r["lock_hashes"].update(baseline_commit="0" * 40)):
            refused("lock_hashes", base)
        with self.edited_record(treat, lambda r: r.update(lock_hashes=None)):
            refused(treat)
        # One harness hash per arm.
        with self.edited_record(base, lambda r: r.update(harness_hash="f" * 64)):
            refused("harness hash", base)
        # The case set.
        with self.edited_record(treat, lambda r: r.update(case_set_version="csv-other")):
            refused("case_set_version", treat)
        # The run line: settings and disallowed tools as PREREG's run line gives them.
        with self.edited_record(treat, lambda r: r.update(
                settings=r["settings"].replace('"failIfUnavailable":true',
                                               '"failIfUnavailable":false'))):
            refused("run line", "settings", treat)
        with self.edited_record(base, lambda r: r["disallowed_tools"].pop()):
            refused("run line", "disallowed_tools", base)

        # Every locked commit is still on the remote: a force-push that drops
        # them is refused (after a fetch).
        self.git("push", "-q", "-f", "origin", "%s:refs/heads/%s" % (self.baseline_commit,
                                                                      BRANCH))
        refused("origin/%s" % BRANCH, "force-push")
        self.git("push", "-q", "-f", "origin", BRANCH)
        # origin must still be the remote the locks were pushed to.
        self.git("remote", "set-url", "origin", self.origin_url + "-elsewhere")
        refused("origin")
        self.git("remote", "set-url", "origin", self.origin_url)

        # A leak in the hand-written prose refuses every write.
        path = self.repo / RESULT
        path.parent.mkdir(parents=True, exist_ok=True)
        sensor = self.world.cases["C01"].reports[0][2]
        path.write_text("# RESULT\n\n## Interpretation\n\nIt ends: %s\n" % sensor,
                        encoding="utf-8")
        res = self.refused_final("leak check", "sensor")
        self.assertNotIn(sensor, res.stdout + res.stderr)
        self.assertFalse((self.repo / RESULTS_PUBLIC).exists())
        self.assertNotIn("final", self.private_results())
        path.unlink()

        # With everything restored it goes through.
        self.ok_final()
        self.assertEqual(self.public()["outcome"], "Win")

        # A valid treatment run retired by a hand-written slot reset is refused.
        victim = self.main_run("treatment", "C02", 2)
        with open(str(paths.slot_resets_file(EXP, self.env)), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": "2026-01-01T00:00:00Z", "experiment": EXP,
                                 "arm": "treatment", "case_id": "C02", "run_number": 2,
                                 "retired_run_ids": [victim], "reason": "did not like it"})
                     + "\n")
        self.ok_arm("treatment")  # re-fills the slot
        self.refused_final(victim, "retired")

    def test_the_ceiling_outcome_belongs_to_the_freeze(self):
        self.experiment(cases=6, runs=2)
        self.install_reads({c: [READ_123] for c in SIX}, {})
        self.ok_arm("baseline")
        res = self.report("freeze", EXP)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        before = self.result_md()
        self.refused_final("Stopped at ceiling")
        self.assertEqual(self.result_md(), before)
        self.assertNotIn("final", self.private_results())


class ReusedBaseline(ReuseWorld, FinalWorld):
    # Experiment 002's baseline reuses run 1 of every case from 001's (#42).
    # Every case: baseline reads 01 and 02 (2/3), treatment all three (+1/3).

    def test_reused_runs_are_scored_and_checked_against_their_own_ledger(self):
        self.install(reads={marker(c): {"baseline": [READ_12], "treatment": [READ_123]}
                            for c in SIX}, treatment_file=ADDITION)
        first = self.first_baseline(cases=6, runs=1)
        self.on_main("docs/NOTES.md", "a docs-only change: not part of the harness\n")
        self.second(cases=6, runs=2)
        self.ok_arm2("baseline")
        self.freeze_second(6)
        self.ok_arm2("treatment")
        self.assertEqual(self.report("confirm", SECOND).returncode, 0)
        res = self.report("final", SECOND)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        pub = json.loads((self.repo / "experiments" / SECOND / "results.public.json")
                         .read_text(encoding="utf-8"))
        self.assertEqual((pub["outcome"], pub["p"], pub["worse"]), ("Win", 1 / 64, 0))
        self.assertAlmostEqual(pub["mean_lift"], 1 / 3)
        self.assertTrue(set(first.values()) <= set(pub["baseline_run_ids"]))

        # A reused run's lock hashes are its own experiment's (001's), not 002's.
        rid = first[("C01", 1)]
        mine = self.entry("prereg")  # 001's PREREG lock
        theirs = self.ledger_data()["experiments"][SECOND]["prereg"]
        self.assertNotEqual(mine["sha256"], theirs["sha256"])
        with self.edited_record(rid, lambda r: r["lock_hashes"].update(
                prereg_sha256=theirs["sha256"], baseline_commit=theirs["baseline_commit"])):
            res = self.report("final", SECOND)
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("lock_hashes do not match the ledger of 001-read-before-stop",
                          res.stderr)
        res = self.report("final", SECOND)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


class PText(unittest.TestCase):
    """report.p_text: a p-value is never printed on the other side of alpha
    (#48's review; the p counterpart of #47's lift-floor fix)."""

    def test_a_p_just_under_alpha_is_not_printed_as_alpha(self):
        p = 6553 / 2 ** 17  # 0.049995..., a sign-flip p for 17 cases
        self.assertLess(p, rule.ALPHA)
        text = report.p_text(p)
        self.assertNotEqual(text, "0.05")
        self.assertLess(float(text), rule.ALPHA)
        self.assertEqual(text, "0.049995")

    def test_exactly_alpha_and_just_above_print_as_alpha(self):
        self.assertEqual(report.p_text(Fraction(1, 20)), "0.05")
        self.assertEqual(report.p_text(1 / 20), "0.05")
        self.assertEqual(report.p_text(0.0500001), "0.05")

    def test_ordinary_values_keep_four_significant_digits(self):
        self.assertEqual(report.p_text(1 / 32), "0.03125")
        self.assertEqual(report.p_text(0.123456), "0.1235")
        self.assertEqual(report.p_text(1.0), "1")

    def test_fisher_p_with_four_decimals_and_its_own_alpha(self):
        p = 0.04997
        self.assertEqual(report.p_text(p, alpha=rule.FISHER_ALPHA, fixed=True), "0.04997")
        self.assertEqual(report.p_text(0.25, alpha=rule.FISHER_ALPHA, fixed=True), "0.2500")


if __name__ == "__main__":
    unittest.main()
