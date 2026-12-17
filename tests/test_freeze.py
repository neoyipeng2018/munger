"""The freeze reporter, ``experiment_report.py freeze <exp>``, and the checks
``rig lock freeze`` runs before locking FREEZE.md (#45; #20 stories 9-11).

Every test runs a real baseline arm (``rig run-arm``) against the fake
``claude`` through the real self-test gate (a planted pass: the reporter
refuses bypassed runs). ``FAKE_CLAUDE_READS`` decides which reports each run
of each case reads, so read coverage per run is known in advance and the
ceiling, the power re-check and the stable-read list can be checked against
hand-computed values.
"""

import hashlib
import json
import math
import re
import unittest

import support
from test_lock import ADDITION, BRANCH, EXP, FREEZE, PREREG
from test_run_arm import ArmWorld

from rig import index, paths

SEVEN = ("C01", "C02", "C03", "C04", "C05", "C06", "C07")
FILES = ("01_results_announcement.md", "02_annual_report.md", "03_notes_to_the_accounts.md")
RESULT = "experiments/%s/RESULT.md" % EXP
RESULTS_PUBLIC = "experiments/%s/results.public.json" % EXP
# A phrase FREEZE.md's prose always holds (its ## Next section).
FREEZE_PHRASE = "runs the baseline of the added cases"


def marker(case_id):
    return "Example Holdings %s" % case_id  # the company in the case's TASK.md


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class FreezeWorld(ArmWorld):
    CASES = SEVEN

    def reads(self, spec, **fake):
        """Install the fake so case ``c``'s k-th run reads the report positions
        ``spec[c][k-1]``."""
        self.install(reads={marker(c): runs for c, runs in spec.items()}, **fake)

    def baseline(self, spec, cases=None, runs=2):
        self.experiment(cases=len(spec) if cases is None else cases, runs=runs)
        self.reads(spec)
        self.ok_arm("baseline")

    def freeze_report(self):
        return self.report("freeze", EXP)

    def params(self):
        from rig import experiment
        return experiment.parse_freeze((self.repo / FREEZE).read_text(encoding="utf-8"))

    def private_results(self):
        return json.loads(paths.private_results_file(EXP, self.env).read_text(encoding="utf-8"))

    def baseline_ids(self):
        """The valid baseline runs, by (case, run number)."""
        return [r["run_id"] for r in sorted(self.records("baseline"),
                                            key=lambda r: (r["case_id"], r["run_number"]))
                if r["disposition"] == "valid"]

    def commit_freeze(self, text=None):
        if text is None:
            text = (self.repo / FREEZE).read_text(encoding="utf-8")
        return self.commit_file(FREEZE, text, message="FREEZE")

    def assert_no_outputs(self):
        for rel in (FREEZE, RESULT, RESULTS_PUBLIC):
            self.assertFalse((self.repo / rel).exists(), rel)
        for path in (paths.private_results_file(EXP, self.env),
                     paths.private_report_file(EXP, self.env),
                     paths.stable_read_file(EXP, self.env)):
            self.assertFalse(path.exists(), path)


class Ceiling(FreezeWorld):
    # C01 reads 3/3 and 3/3, C02 3/3 and 2/3: mean (1 + 5/6) / 2 = 91.7% > 85%.
    SPEC = {"C01": [[1, 2, 3]], "C02": [[1, 2, 3], [1, 2]]}

    def test_above_the_ceiling_stops_and_writes_the_outcome(self):
        self.baseline(self.SPEC)
        res = self.freeze_report()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("Stopped at ceiling", res.stdout)
        self.assertFalse((self.repo / FREEZE).exists(), "no FREEZE.md at the ceiling")

        text = (self.repo / RESULT).read_text(encoding="utf-8")
        self.assertIn("<!-- generated: outcome -->", text)
        self.assertIn("**Stopped at ceiling.**", text)
        self.assertIn("91.7%", text)
        self.assertIn("85.0%", text)
        self.assertIn("## Interpretation", text)  # the human sections, empty

        public = json.loads((self.repo / RESULTS_PUBLIC).read_text(encoding="utf-8"))
        self.assertEqual((public["outcome"], public["stopped_at_ceiling"], public["n"],
                          public["runs_per_case"], public["stage"]),
                         ("Stopped at ceiling", True, 2, 2, "freeze"))
        self.assertAlmostEqual(public["mean_read_coverage"], 11 / 12)
        self.assertEqual(sorted(public["baseline_run_ids"]), sorted(self.baseline_ids()))

        private = self.private_results()["freeze"]
        self.assertEqual(private["outcome"], "Stopped at ceiling")
        self.assertEqual([r["read_coverage"] for r in private["cases"]["C02"]["runs"]],
                         [1.0, 2 / 3])
        self.assertEqual(private["cases"]["C02"]["opaque_id"], "C02")
        self.assertIn("<!-- generated: freeze -->",
                      paths.private_report_file(EXP, self.env).read_text(encoding="utf-8"))

        # And rig lock freeze refuses any FREEZE.md for this baseline.
        self.commit_freeze("# FREEZE\n\n## Parameters\n\n```yaml\ncases: 2\n```\n")
        self.refused(self.lock("freeze"), "FREEZE.md", "Parameters")

    def test_regenerating_keeps_the_prose_a_person_wrote(self):
        self.baseline(self.SPEC)
        self.assertEqual(self.freeze_report().returncode, 0)
        path = self.repo / RESULT
        text = path.read_text(encoding="utf-8").replace(
            "## Interpretation\n\n_To be written._",
            "## Interpretation\n\nThe cases were too easy to skim.")
        text = text.replace("**Stopped at ceiling.**", "**Edited by hand.**")
        path.write_text(text, encoding="utf-8")
        res = self.freeze_report()
        self.assertEqual(res.returncode, 0, res.stderr)
        again = path.read_text(encoding="utf-8")
        self.assertIn("The cases were too easy to skim.", again)
        self.assertIn("**Stopped at ceiling.**", again)
        self.assertNotIn("Edited by hand", again)

    def test_a_leak_in_the_hand_written_prose_refuses_every_write(self):
        self.baseline(self.SPEC)
        path = self.repo / RESULT
        sensor = self.world.cases["C01"].reports[0][2]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("# RESULT\n\n## Interpretation\n\nIt ends: %s\n" % sensor,
                        encoding="utf-8")
        before = path.read_bytes()
        res = self.freeze_report()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("leak check", res.stderr)
        self.assertIn("sensor", res.stderr)
        self.assertNotIn(sensor, res.stderr + res.stdout)
        self.assertEqual(path.read_bytes(), before)
        self.assertFalse((self.repo / RESULTS_PUBLIC).exists())
        self.assertFalse(paths.private_results_file(EXP, self.env).exists())


class AtTheCeiling(FreezeWorld):
    # C01 and C02 have 5 reports. C01 reads 4/5 in both runs (case 0.8), C02
    # 5/5 and 4/5 (case 0.9): the mean is exactly 85%, which is not *above*
    # the ceiling, although 0.8 and 0.9 average to 0.8500000000000001 in
    # floating point. sigma2 = 0.02 / 2 = 0.01, so n = ceil(4.704561 x 2) = 10
    # > the 7 cases in SET: a shortfall, not Stopped at ceiling.
    REPORTS = {"C01": 5, "C02": 5}
    SPEC = {"C01": [[1, 2, 3, 4]], "C02": [[1, 2, 3, 4, 5], [1, 2, 3, 4]]}

    def test_exactly_the_ceiling_is_not_stopped(self):
        self.baseline(self.SPEC)
        res = self.freeze_report()
        self.assertNotIn("Stopped at ceiling", res.stdout + res.stderr)
        self.assertFalse((self.repo / RESULT).exists(), "no outcome at exactly 85%")
        self.assertFalse((self.repo / RESULTS_PUBLIC).exists())
        private = self.private_results()["freeze"]
        self.assertIs(private["stopped_at_ceiling"], False)
        self.assertEqual(private["power"]["n_required"], 10)
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("needs 10 cases", res.stderr)


class BelowCeiling(FreezeWorld):
    # Run scores (3 reports each): C01 1, 1; C02 2/3, 2/3; C03 0, 0; C04 1/3, 1/3.
    # Mean (1 + 2/3 + 0 + 1/3) / 4 = 50%; every case's runs agree, so sigma2 = 0
    # and n = ceil(2.169^2 x 0.10^2 / 0.10^2) = ceil(4.70) = 5, raised to 6:
    # 2 cases to add (C05, C06). Stable-read (both runs): C01 all three, C02 01
    # (02 and 03 are read once each), C03 none, C04 02.
    SPEC = {"C01": [[1, 2, 3], [1, 2, 3]], "C02": [[1, 2], [1, 3]], "C03": [[], []],
            "C04": [[2], [2]]}

    def test_freeze_md_holds_the_expected_freeze(self):
        self.baseline(self.SPEC)
        tip = self.git("rev-parse", BRANCH)
        res = self.freeze_report()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        p = self.params()
        self.assertEqual((p["experiment"], p["cases"], p["prereg_cases"], p["runs_per_case"]),
                         (EXP, 6, 4, 2))
        self.assertEqual(p["mean_read_coverage"], 0.5)
        self.assertEqual((p["ceiling"], p["stopped_at_ceiling"]), (0.85, False))
        self.assertEqual(p["sigma2"], 0.0)
        self.assertEqual((p["target_lift"], p["assumed_omega"], p["z_alpha"], p["z_beta"],
                          p["power"], p["min_cases"]), (0.10, 0.10, 1.645, 0.524, 0.7, 6))
        self.assertEqual((p["n_required"], p["cases_to_add"]), (6, 2))
        self.assertEqual([r["run_id"] for r in p["baseline_runs"]], self.baseline_ids())
        self.assertEqual({(r["source"], r["experiment"]) for r in p["baseline_runs"]},
                         {("run", EXP)})
        self.assertEqual((p["case_set_version"], p["baseline_commit"]),
                         (self.csv, self.baseline_commit))
        self.assertEqual(p["treatment_commit"], tip)
        from rig import collect
        self.assertEqual(p["treatment_harness_hash"], collect.harness_hash(self.repo, tip))

        # The stable-read list is private; FREEZE.md has only its hash.
        stable_path = paths.stable_read_file(EXP, self.env)
        stable = json.loads(stable_path.read_text(encoding="utf-8"))
        self.assertEqual(stable["stable_read"], {"C01": list(FILES), "C02": [FILES[0]],
                                                 "C03": [], "C04": [FILES[1]]})
        self.assertEqual(stable["rule"]["min_reads"], 2)
        self.assertEqual(p["stable_read_sha256"], sha256(stable_path.read_bytes()))
        text = (self.repo / FREEZE).read_text(encoding="utf-8")
        for name in FILES:
            self.assertNotIn(name.rsplit(".", 1)[0], text)
        self.assertIn("50.0%", text)
        self.assertIn("n required = **6**", text)
        self.assertIn("Frozen n = **6**", text)

        private = self.private_results()["freeze"]
        self.assertEqual((private["frozen_n"], private["shortfall"], private["outcome"]),
                         (6, False, None))
        self.assertEqual(private["power"]["n_required"], 6)
        self.assertEqual(private["stable_read"]["C02"], [FILES[0]])
        self.assertEqual(private["treatment_commit"], tip)

        # It locks, and the ledger pins the treatment harness.
        self.commit_freeze()
        self.ok_lock("freeze")
        entry = self.entry("freeze")
        self.assertEqual((entry["cases"], entry["treatment_commit"],
                          entry["treatment_harness_hash"]),
                         (6, tip, p["treatment_harness_hash"]))
        # Regenerating after the lock is refused: the freeze can't change.
        res = self.freeze_report()
        self.assertEqual(res.returncode, 1)
        self.assertIn("already locked", res.stderr)

    def test_power_recheck_with_run_to_run_variance(self):
        # C01 scores 1/3 and 2/3 (sample variance 1/18); the others agree.
        # sigma2 = (1/18) / 4 = 1/72; n = ceil(2.169^2 x (0.01 + 2/72/2) / 0.01)
        # = ceil(4.704561 x 2.38889) = ceil(11.24) = 12 > the 7 cases in SET.
        spec = dict(self.SPEC, C01=[[1], [1, 2]])
        self.baseline(spec)
        res = self.freeze_report()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("needs 12 cases", res.stderr)
        self.assertIn("only 7", res.stderr)
        self.assertFalse((self.repo / FREEZE).exists())
        private = self.private_results()["freeze"]
        self.assertTrue(private["shortfall"])
        self.assertAlmostEqual(private["power"]["sigma2"], 1 / 72)
        z2 = (1.645 + 0.524) ** 2
        self.assertEqual(private["power"]["n_required"],
                         math.ceil(z2 * (0.10 ** 2 + 2 * (1 / 72) / 2) / 0.10 ** 2))
        self.assertEqual(private["power"]["n_required"], 12)

    def test_a_leak_refuses_freeze_md_and_writes_nothing(self):
        # A case whose secret string is a phrase FREEZE.md's prose holds.
        cases = [support.SyntheticCase(c) for c in SEVEN]
        cases[6] = support.SyntheticCase("C07", secret_strings=[FREEZE_PHRASE])
        key = self.world.private / "keys" / "C07.yaml"
        tree = self.git_in(self.world.cases_repo, "rev-parse", "HEAD:cases/C07")
        from rig import keys
        key.write_text(keys.dumps_key(cases[6].key(tree)), encoding="utf-8")
        self.baseline(self.SPEC)
        res = self.freeze_report()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("secret_string", res.stderr)
        self.assertIn("FREEZE.md", res.stderr)
        self.assertNotIn(FREEZE_PHRASE, res.stderr)
        self.assert_no_outputs()


class Refusals(FreezeWorld):
    def test_bypassed_baseline_runs_are_refused(self):
        self.experiment(cases=2, runs=2)
        support.install_fake_claude(self.env, self.record, fixture="own_text",
                                    answer="---\nverdict: pass\n---\n")  # the test-only bypass
        self.ok_arm("baseline")
        self.assertTrue(all(r["selftest_bypassed"] for r in self.records()))
        res = self.freeze_report()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("self-test gate bypassed", res.stderr)
        self.assert_no_outputs()

    def test_a_reset_that_retired_a_valid_run_is_refused(self):
        # rig run-arm --reset-slot only retires a given-up chain. A line added
        # to slot-resets.jsonl by hand that retires a valid run would let its
        # slot be re-run until a more convenient run came up (cherry-picking).
        self.baseline(BelowCeiling.SPEC)
        victim = self.baseline_ids()[0]
        path = paths.slot_resets_file(EXP, self.env)
        with open(str(path), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": "2026-01-01T00:00:00Z", "experiment": EXP,
                                 "arm": "baseline", "case_id": "C01", "run_number": 1,
                                 "retired_run_ids": [victim], "reason": "did not like it"})
                     + "\n")
        self.ok_arm("baseline")  # re-fills C01 run 1
        res = self.freeze_report()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn(victim, res.stderr)
        self.assertIn("valid", res.stderr)
        self.assert_no_outputs()

    def test_a_branch_that_does_not_change_the_harness_is_refused(self):
        self.baseline(BelowCeiling.SPEC)
        self.git("rm", "-q", "--", ADDITION)
        self.git("commit", "-q", "-m", "addition gone")
        res = self.freeze_report()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("doesn't change the harness", res.stderr)
        self.assertFalse((self.repo / FREEZE).exists())
        self.assertFalse(paths.stable_read_file(EXP, self.env).exists())

    def test_an_incomplete_baseline_is_refused(self):
        self.experiment(cases=2, runs=2)
        res = self.freeze_report()
        self.assertEqual(res.returncode, 1)
        self.assertIn("incomplete", res.stderr)
        self.assertIn("C01 run 1", res.stderr)
        self.assert_no_outputs()

    def test_another_branch_checked_out_is_refused(self):
        self.baseline(BelowCeiling.SPEC)
        self.git("checkout", "-q", "main")
        res = self.freeze_report()
        self.assertEqual(res.returncode, 1)
        self.assertIn("check out %s" % BRANCH, res.stderr)


class LockChecks(FreezeWorld):
    """``rig lock freeze`` refuses a FREEZE.md that would leave the experiment
    stuck or that the baseline does not back, and writes nothing then."""

    def frozen(self):
        self.baseline(BelowCeiling.SPEC)
        res = self.freeze_report()
        self.assertEqual(res.returncode, 0, res.stderr)
        return (self.repo / FREEZE).read_text(encoding="utf-8")

    def ids(self):
        return [r["run_id"] for r in self.params()["baseline_runs"]]

    def refused_freeze(self, text, *needles):
        self.commit_freeze(text)
        self.refused(self.lock("freeze"), *needles)
        self.assertNotIn("freeze", self.ledger_data()["experiments"][EXP])

    def test_freeze_without_a_parameters_block_is_refused(self):
        self.baseline(BelowCeiling.SPEC)
        self.refused_freeze("# FREEZE: %s\n\nFrozen n: 6 cases.\n" % EXP, "## Parameters")

    def test_freeze_with_only_the_frozen_n_is_refused(self):
        self.baseline(BelowCeiling.SPEC)
        self.refused_freeze("# FREEZE\n\n## Parameters\n\n```yaml\ncases: 6\n```\n",
                            "must hold exactly")

    def test_frozen_n_below_prereg_is_refused(self):
        text = self.frozen()
        self.refused_freeze(text.replace("\ncases: 6\n", "\ncases: 3\n", 1),
                            "frozen n 3", "PREREG.md's n 4")

    def test_a_frozen_n_the_baseline_does_not_back_is_refused(self):
        text = self.frozen()
        self.refused_freeze(text.replace("\ncases: 6\n", "\ncases: 7\n", 1),
                            "does not match the freeze recomputed", "cases")

    def test_a_listed_run_that_is_not_a_valid_baseline_run_is_refused(self):
        text = self.frozen()
        ids = self.ids()
        self.refused_freeze(text.replace(ids[0], "r20200101T000000Z-0000abcd"),
                            "r20200101T000000Z-0000abcd", "not in the index")

    def test_a_missing_listed_run_is_refused(self):
        text = self.frozen()
        ids = self.ids()
        item = "  - run_id: %s\n    source: run\n    experiment: \"%s\"\n" % (ids[-1], EXP)
        self.assertIn(item, text)
        self.refused_freeze(text.replace(item, "", 1), "baseline_runs", ids[-1])

    def test_an_unclassified_baseline_run_is_refused(self):
        text = self.frozen()
        latest = index.latest(self.env)
        line = dict(latest[self.ids()[0]])
        line.update(run_id="r20200101T000000Z-0000beef", disposition=None, run_number=99)
        with open(str(paths.runs_index(self.env)), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line) + "\n")
        self.refused_freeze(text, "unfinished or unclassified", "r20200101T000000Z-0000beef")

    def test_prose_that_differs_from_the_generated_text_is_refused(self):
        # The ## Parameters block is untouched, but the public prose claims
        # another frozen n: FREEZE.md must be exactly what the reporter writes.
        text = self.frozen()
        self.assertIn("Frozen n = **6**", text)
        self.refused_freeze(text.replace("Frozen n = **6**", "Frozen n = **12**"),
                            "FREEZE.md", "experiment_report.py freeze")

    def test_trailing_text_is_refused(self):
        text = self.frozen()
        self.refused_freeze(text + "\nAdded by hand: the treatment may start early.\n",
                            "experiment_report.py freeze")

    def test_a_stable_read_file_that_does_not_match_the_hash_is_refused(self):
        text = self.frozen()
        path = paths.stable_read_file(EXP, self.env)
        data = json.loads(path.read_text(encoding="utf-8"))
        data["stable_read"]["C03"] = [FILES[0]]
        path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        self.refused_freeze(text, "stable-read.json")

    def test_a_missing_stable_read_file_is_refused(self):
        text = self.frozen()
        paths.stable_read_file(EXP, self.env).unlink()
        self.refused_freeze(text, "stable-read.json")

    def test_a_pin_on_mains_harness_is_refused(self):
        # FREEZE.md re-pinned, consistently, to a later branch commit that drops
        # the addition: its harness is the baseline's.
        text = self.frozen()
        p = self.params()
        self.git("rm", "-q", "--", ADDITION)
        self.git("commit", "-q", "-m", "addition gone")
        commit = self.git("rev-parse", "HEAD")
        from rig import collect
        same = collect.harness_hash(self.repo, commit)
        self.assertEqual(same, collect.harness_hash(self.repo, p["baseline_commit"]))
        # Swap whole lines, as the reporter renders them: whether a SHA is
        # quoted depends on its first character, so a bare string swap could
        # leave the new SHA in the old one's quotes (then the text check, not
        # the harness check, refuses it).
        from rig import yaml_subset
        text = text.replace(p["treatment_commit"], commit).replace(
            p["treatment_harness_hash"], same)
        for k, v in (("treatment_commit", commit), ("treatment_harness_hash", same)):
            text = re.sub(r"(?m)^%s: .*$" % k,
                          lambda m: yaml_subset.dumps({k: v}).rstrip("\n"), text)
        self.refused_freeze(text, "doesn't change the harness")

    def test_a_treatment_pin_with_another_harness_is_refused(self):
        text = self.frozen()
        pinned = self.params()["treatment_harness_hash"]
        self.refused_freeze(text.replace(pinned, "f" * 64), "treatment_harness_hash")

    def test_lock_waits_for_no_run_in_flight(self):
        text = self.frozen()
        from rig import runlock
        self.commit_freeze(text)
        with runlock.held("rig run-arm %s baseline" % EXP, self.env):
            self.refused(self.lock("freeze"), "already running")
        self.ok_lock("freeze")


if __name__ == "__main__":
    unittest.main()
