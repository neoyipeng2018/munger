"""The confirm reporter, ``experiment_report.py confirm <exp>`` (#46; #20
stories 18, 23): regression flags and confirmation runs.

Every test runs real arms (``rig run-arm``) against the fake ``claude``
through the real self-test gate (a planted pass). ``FAKE_CLAUDE_READS``,
per case and per arm (the treatment export holds the addition's harness
file), decides which reports each run reads: a case's spec lists its runs in
the order the arm makes them, the regular runs (run numbers 1..runs_per_case)
first, then its confirmation runs. So which reports are stable-read, which are
flagged and the Fisher p of each confirmation are known in advance and are
checked against hand-computed values.

The design is 6 cases x 2 runs per case: a report is stable-read if read in
both baseline runs (ceil(0.9 x 2) = 2), and flagged if the treatment reads it
in at most ``rule.FLAG_MAX_READS`` (1) of its 2 runs.
"""

import json
import math
import unittest

import support
from test_freeze import FILES, RESULT, RESULTS_PUBLIC, FreezeWorld, marker
from test_lock import ADDITION, BRANCH, EXP
from test_run_arm import INFRA

from rig import paths

SIX = ("C01", "C02", "C03", "C04", "C05", "C06")
READ_12 = [1, 2]
READ_123 = [1, 2, 3]
CONFIRM = 10  # rule.CONFIRM_RUNS
ADDED_FILE = "stable-read-added.json"


def fisher(t_read, b_read, total=CONFIRM):
    """Hand computation: P(X <= t_read), X hypergeometric (2*total runs, the
    runs that read the report, total treatment draws)."""
    n_all, reads = 2 * total, t_read + b_read
    return sum(math.comb(reads, x) * math.comb(n_all - reads, total - x)
               for x in range(0, t_read + 1)) / math.comb(n_all, total)


class ConfirmWorld(FreezeWorld):
    """``base``/``treat``: ``{case: [reads of run 1, run 2, confirmation runs...]}``;
    a case not given reads 01 and 02 in every baseline run and every report
    in every treatment run (stable-read 01, 02; never flagged)."""

    def specs(self, base, treat, cases):
        spec = {}
        for c in cases:
            spec[marker(c)] = {"baseline": base.get(c, [READ_12]),
                               "treatment": treat.get(c, [READ_123])}
        return spec

    def install_reads(self, base=None, treat=None, cases=SIX, **fake):
        self.install(reads=self.specs(base or {}, treat or {}, cases),
                     treatment_file=ADDITION, **fake)

    def through_treatment(self, base=None, treat=None, prereg_cases=6, frozen=6):
        """PREREG (n = ``prereg_cases``, 2 runs), the baseline, FREEZE (frozen
        n = ``frozen``) locked, the added cases' baseline, the treatment."""
        cases = SIX[:frozen]
        self.experiment(cases=prereg_cases, runs=2)
        self.install_reads(base, treat, cases)
        self.ok_arm("baseline")
        self.freeze(frozen)
        if frozen > prereg_cases:
            self.ok_arm("baseline")
        self.ok_arm("treatment")

    def confirm(self):
        return self.report("confirm", EXP)

    def ok_confirm(self):
        res = self.confirm()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def refused_confirm(self, *needles):
        res = self.confirm()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        for needle in needles:
            self.assertIn(needle, res.stderr)
        return res

    def confirm_results(self):
        return self.private_results().get("confirm")

    def confirmation_records(self, arm=None):
        return [r for r in self.records(arm) if r["experiment"] == EXP and r["run_number"] > 2]

    def assert_no_public(self):
        for rel in (RESULT, RESULTS_PUBLIC):
            self.assertFalse((self.repo / rel).exists(), rel)

    def treatment_commit(self):
        """The commit the treatment arm ran on (the branch tip at its start,
        with FREEZE's harness)."""
        commits = {r["harness_commit"] for r in self.records("treatment") if r["run_number"] <= 2}
        self.assertEqual(len(commits), 1)
        return commits.pop()

    def flags(self):
        return [(f["case_id"], f["report"], f["treatment_reads"])
                for f in self.confirm_results()["flags"]]


class NoFlag(ConfirmWorld):
    def test_no_flag_records_that_and_runs_nothing(self):
        self.through_treatment()
        calls = len(self.calls())
        res = self.ok_confirm()
        self.assertIn("no regression flag", res.stdout)
        self.assertEqual(len(self.calls()), calls, "no confirmation run")
        self.assertEqual(self.confirmation_records(), [])

        c = self.confirm_results()
        self.assertEqual((c["flags"], c["confirmations"], c["confirmed_regression"],
                          c["complete"]), ([], [], False, True))
        self.assertEqual(c["stable_read"]["cases"], {cid: list(FILES[:2]) for cid in SIX})
        self.assertEqual(set(c["stable_read"]["source"].values()), {"frozen"})
        self.assertEqual(c["stable_read"]["frozen_sha256"], self.params()["stable_read_sha256"])
        self.assertEqual((c["runs_per_case"], c["flag_max_reads"], c["confirm_runs"],
                          c["fisher_alpha"]), (2, 1, CONFIRM, 0.05))
        self.assertEqual(c["treatment_commit"], self.treatment_commit())
        self.assertEqual(c["treatment_harness_hash"], self.params()["treatment_harness_hash"])
        # The freeze's entry is kept; the private report gains a confirm section.
        self.assertIn("freeze", self.private_results())
        text = paths.private_report_file(EXP, self.env).read_text(encoding="utf-8")
        self.assertIn("<!-- generated: confirm -->", text)
        self.assertIn("<!-- generated: freeze -->", text)
        self.assert_no_public()


class FlagNotConfirmed(ConfirmWorld):
    # C02: the treatment reads 01 in 1 of its 2 runs (a flag; 02 is read in
    # both). Its 10 confirmation runs per side: the baseline reads 01 in 9,
    # the treatment in 7. p = P(X <= 7), X ~ H(20, 16, 10) = 53768/184756 =
    # 0.291 >= 0.05: not confirmed.
    BASE = {"C02": [READ_12, READ_12] + [READ_12] * 9 + [[2]]}
    TREAT = {"C02": [READ_12, [2]] + [READ_12] * 7 + [[2]] * 3}

    def test_a_flag_gets_ten_runs_per_side_and_is_not_confirmed(self):
        self.through_treatment(self.BASE, self.TREAT)
        before = len(self.calls())
        res = self.ok_confirm()
        self.assertEqual(self.flags(), [("C02", FILES[0], 1)])

        # 10 more runs per side for C02, run numbers 3..12, stored like the
        # originals, on each arm's own harness.
        calls = support.fake_claude_calls(self.record)[before:]
        self.assertEqual(len(calls), 2 * CONFIRM)
        self.assertLessEqual(support.fake_claude_max_concurrent(calls), 3)
        for arm, commit in (("baseline", self.baseline_commit),
                            ("treatment", self.treatment_commit())):
            recs = self.confirmation_records(arm)
            self.assertEqual(sorted(r["run_number"] for r in recs), list(range(3, 13)))
            self.assertEqual({(r["case_id"], r["disposition"], r["harness_commit"])
                              for r in recs}, {("C02", "valid", commit)})
            if arm == "treatment":
                self.assertEqual({r["lock_hashes"]["freeze_sha256"] for r in recs},
                                 {self.entry("freeze")["sha256"]})

        # Arms alternate in the order the runs are started.
        rl = json.loads(paths.private_experiment_dir(EXP, self.env).joinpath(
            "confirm-runs.json").read_text(encoding="utf-8"))
        order = [(s["case_id"], s["arm"], s["run_number"]) for s in rl["slots"]]
        self.assertEqual(order, [("C02", arm, k) for k in range(3, 13)
                                 for arm in ("baseline", "treatment")])
        self.assertTrue(rl["complete"])
        self.assertEqual({s["status"] for s in rl["slots"]}, {"valid"})

        c = self.confirm_results()
        self.assertEqual(len(c["confirmations"]), 1)
        conf = c["confirmations"][0]
        self.assertEqual((conf["case_id"], conf["report"], conf["treatment_read"],
                          conf["treatment_total"], conf["baseline_read"],
                          conf["baseline_total"]), ("C02", FILES[0], 7, 10, 9, 10))
        self.assertAlmostEqual(conf["p"], 53768 / 184756)
        self.assertAlmostEqual(conf["p"], fisher(7, 9))
        self.assertIs(conf["confirmed"], False)
        self.assertIs(c["confirmed_regression"], False)
        self.assertTrue(c["complete"])
        ids = c["confirmation_runs"]["C02"]
        self.assertEqual(sorted(ids["baseline"]),
                         sorted(r["run_id"] for r in self.confirmation_records("baseline")))
        self.assertIn("not confirmed", res.stdout)
        self.assert_no_public()

        # Running it again runs nothing and gives the same result.
        n = len(self.calls())
        self.ok_confirm()
        self.assertEqual(len(self.calls()), n)
        self.assertEqual(self.confirm_results()["confirmations"], c["confirmations"])
        # rig run-arm's slots are run numbers 1..runs_per_case: the
        # confirmation runs are not its slots, and both arms stay complete.
        self.ok_arm("baseline")
        self.ok_arm("treatment")
        self.assertEqual(len(self.calls()), n)
        self.assertTrue(self.run_list("treatment")["complete"])


class FlagConfirmed(ConfirmWorld):
    # C01: the treatment reads nothing in run 1 and only 01 in run 2, so both
    # stable-read reports are flagged (01 read once, 02 never). One set of 10
    # confirmation runs per side serves both. Baseline: 01 in 9, 02 in 10;
    # treatment: 01 in 3, 02 in 10.
    #   01: p = P(X <= 3), X ~ H(20, 12, 10) = (66 + 1760) / 184756 = 0.0099 < 0.05:
    #       confirmed.
    #   02: 10 vs 10: p = 1, not confirmed.
    BASE = {"C01": [READ_12, READ_12] + [READ_12] * 9 + [[2]]}
    TREAT = {"C01": [[], [1]] + [READ_12] * 3 + [[2]] * 7}

    def test_a_confirmed_flag_is_a_regression(self):
        self.through_treatment(self.BASE, self.TREAT)
        res = self.ok_confirm()
        self.assertEqual(self.flags(), [("C01", FILES[0], 1), ("C01", FILES[1], 0)])
        self.assertEqual(len(self.confirmation_records()), 2 * CONFIRM)
        c = self.confirm_results()
        got = {f["report"]: f for f in c["confirmations"]}
        self.assertEqual((got[FILES[0]]["treatment_read"], got[FILES[0]]["baseline_read"]),
                         (3, 9))
        self.assertAlmostEqual(got[FILES[0]]["p"], 1826 / 184756)
        self.assertAlmostEqual(got[FILES[0]]["p"], fisher(3, 9))
        self.assertIs(got[FILES[0]]["confirmed"], True)
        self.assertEqual((got[FILES[1]]["treatment_read"], got[FILES[1]]["baseline_read"]),
                         (10, 10))
        self.assertAlmostEqual(got[FILES[1]]["p"], 1.0)
        self.assertIs(got[FILES[1]]["confirmed"], False)
        self.assertIs(c["confirmed_regression"], True)
        self.assertEqual(got[FILES[0]]["opaque_id"], "C01")
        self.assertIn("confirmed", res.stdout)
        text = paths.private_report_file(EXP, self.env).read_text(encoding="utf-8")
        self.assertIn(FILES[0], text)
        self.assert_no_public()


class GivenUpConfirmationSlot(ConfirmWorld):
    BASE = {"C03": [READ_12]}
    TREAT = {"C03": [[1], READ_123]}  # 02 read once: flagged

    def test_a_given_up_confirmation_slot_is_reset_and_confirm_resumes(self):
        self.through_treatment(self.BASE, self.TREAT)
        self.install(reads=None, **INFRA)  # every run fails: infra_failed
        res = self.refused_confirm("no valid run after 3 attempts")
        # The first three slots (baseline 3, treatment 3, baseline 4) were in
        # flight; each was given up after 3 attempts, and nothing else started.
        given_up = self.confirmation_records()
        self.assertEqual(len(given_up), 9)
        self.assertEqual(sorted({(r["arm"], r["run_number"]) for r in given_up}),
                         [("baseline", 3), ("baseline", 4), ("treatment", 3)])
        self.assertIsNone(self.confirm_results()["confirmed_regression"])
        self.assertFalse(self.confirm_results()["complete"])

        # Resuming without a person refuses at once, naming the slots.
        n = len(self.calls())
        self.install_reads(self.BASE, self.TREAT, fixture="own_text", exit=0)
        res = self.refused_confirm("given up", "C03 baseline run 3", "--reset-slot")
        self.assertEqual(len(self.calls()), n)

        for arm, run in (("baseline", 3), ("treatment", 3), ("baseline", 4)):
            res = self.rig("run-arm", EXP, arm, "--reset-slot", "C03", str(run),
                           "--reason", "infra outage, fixed")
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.ok_confirm()
        c = self.confirm_results()
        self.assertTrue(c["complete"])
        self.assertEqual(c["confirmations"][0]["baseline_total"], CONFIRM)
        self.assertEqual(c["confirmations"][0]["treatment_total"], CONFIRM)
        valid = [r for r in self.confirmation_records() if r["disposition"] == "valid"]
        self.assertEqual(len(valid), 2 * CONFIRM)
        self.assertEqual(len(self.confirmation_records()), 2 * CONFIRM + 9)


class AddedCases(ConfirmWorld):
    # PREREG n = 4; the baseline runs agree (sigma2 = 0), so the re-check needs
    # 6 cases: C05 and C06 are added. C05's stable-read reports (01, 02) come
    # from its own baseline runs, locked by the treatment gate before any
    # treatment run; the treatment reads 01 once in C05: a flag.
    TREAT = {"C05": [READ_123, [2, 3]]}

    def test_added_cases_get_stable_read_locked_before_the_treatment(self):
        self.experiment(cases=4, runs=2)
        self.install_reads({}, self.TREAT, SIX)
        self.ok_arm("baseline")
        self.freeze(6)
        self.ok_arm("baseline")  # C05, C06
        added = paths.private_experiment_dir(EXP, self.env) / ADDED_FILE
        self.assertFalse(added.exists())
        self.ok_arm("treatment")
        data = json.loads(added.read_text(encoding="utf-8"))
        self.assertEqual(data["stable_read"], {"C05": list(FILES[:2]), "C06": list(FILES[:2])})
        self.assertEqual(data["rule"]["min_reads"], 2)
        self.assertEqual(data["freeze_sha256"], self.entry("freeze")["sha256"])
        first_treatment = min(r["started_at"] for r in self.records("treatment"))
        self.assertLessEqual(data["locked_at"], first_treatment)

        self.ok_confirm()
        c = self.confirm_results()
        self.assertEqual(c["stable_read"]["source"],
                         {"C01": "frozen", "C02": "frozen", "C03": "frozen", "C04": "frozen",
                          "C05": "added", "C06": "added"})
        self.assertEqual(self.flags(), [("C05", FILES[0], 1)])
        self.assertEqual(c["confirmations"][0]["case_id"], "C05")

        # The locked list can't be edited afterwards...
        text = added.read_text(encoding="utf-8")
        added.write_text(text.replace('"%s",\n' % FILES[0], "", 1), encoding="utf-8")
        self.assertNotEqual(added.read_text(encoding="utf-8"), text)
        self.refused_confirm(ADDED_FILE)
        # ...nor written once the treatment has started.
        added.unlink()
        self.failed_arm("treatment", ADDED_FILE, "treatment run")
        self.refused_confirm(ADDED_FILE)


class Refusals(ConfirmWorld):
    def test_an_incomplete_treatment_is_refused(self):
        self.experiment(cases=6, runs=2)
        self.install_reads()
        self.ok_arm("baseline")
        self.freeze(6)
        self.refused_confirm("treatment", "incomplete", "C01 run 1")
        self.assertIsNone(self.confirm_results())

    def test_no_freeze_lock_is_refused(self):
        self.experiment(cases=6, runs=2)
        self.install_reads()
        self.ok_arm("baseline")
        self.refused_confirm("FREEZE")
        self.assertFalse(paths.private_results_file(EXP, self.env).exists())

    def test_stable_read_json_must_match_freezes_hash(self):
        self.through_treatment()
        path = paths.stable_read_file(EXP, self.env)
        path.write_text(path.read_text(encoding="utf-8").replace(
            '"%s",\n' % FILES[0], "", 1), encoding="utf-8")
        calls = len(self.calls())
        self.refused_confirm("stable-read.json", "stable_read_sha256")
        self.assertEqual(len(self.calls()), calls)
        self.assertIsNone(self.confirm_results())

    def test_a_retired_valid_treatment_run_is_refused(self):
        self.through_treatment()
        victim = sorted(self.records("treatment"), key=lambda r: r["run_id"])[0]
        path = paths.slot_resets_file(EXP, self.env)
        with open(str(path), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": "2026-01-01T00:00:00Z", "experiment": EXP,
                                 "arm": "treatment", "case_id": victim["case_id"],
                                 "run_number": victim["run_number"],
                                 "retired_run_ids": [victim["run_id"]],
                                 "reason": "did not like it"}) + "\n")
        self.ok_arm("treatment")  # re-fills the slot
        self.refused_confirm(victim["run_id"], "retired")
        self.assertIsNone(self.confirm_results())

    def test_another_branch_checked_out_is_refused(self):
        self.through_treatment()
        self.git("checkout", "-q", "main")
        self.refused_confirm("check out %s" % BRANCH)


if __name__ == "__main__":
    unittest.main()
