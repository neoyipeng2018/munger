"""Arm execution: ``rig run-arm <exp> baseline|treatment`` (#41; #20 stories 8, 12, 13).

An arm is ``n`` cases x ``runs_per_case`` slots, read from the locked
PREREG.md (and, once FREEZE.md is locked, the frozen ``n`` from its
``## Parameters`` block). The cases are the first ``n`` IDs of ``cases/SET``, sorted.
Round ``k`` (run number ``k`` of every case) finishes before round ``k+1``
starts; up to ``rule.MAX_PARALLEL_RUNS`` (3) runs are in flight at once. Each
slot is filled by ``rerun.run_slot`` (discarded runs are re-run), and a
second ``run-arm`` resumes: slots with a valid run are skipped and a
half-done slot continues its chain of attempts. The baseline runs on the
ledger's ``baseline_commit``; the treatment on the experiment branch's tip,
pinned once for the whole arm. The run list goes to the private experiment
folder.

Every test drives the CLI against the fake ``claude`` in a throwaway world
(test_lock.LockWorld: a public repo with a bare ``origin``).
"""

import json
import signal
import subprocess
import sys
import time
import unittest

import support
from test_lock import BRANCH, EXP, FREEZE, PREREG, SIX, LockWorld
from test_run_record import ANSWER

from rig import index, paths

INFRA = {"fixture": None, "exit": 1}  # discarded: infra_failed
WRONG_VERSION = "9.9.9 (Claude Code)"  # the runner refuses the run before it starts


class ArmWorld(LockWorld):
    CASES = SIX

    def setUp(self):
        super().setUp()
        # The real self-test gate (a planted pass), not the bypass: the
        # freeze reporter (#45) refuses bypassed baseline runs.
        support.plant_selftest_pass(self.env)
        self.install()

    # -- setup -----------------------------------------------------------------

    def install(self, **fake):
        settings = dict(fixture="own_text", answer=ANSWER,  # no sensor in a tool result: valid for any case
                        selftest_bypass=False)
        settings.update(fake)
        support.install_fake_claude(self.env, self.record, **settings)

    def experiment(self, cases=4, runs=2, lock=True):
        """``rig init``, then set n and runs in PREREG's ## Parameters, commit,
        push and (by default) lock it."""
        self.init()
        text = self.edit_prereg("cases: 10\n", "cases: %d\n" % cases)
        text = text.replace("runs_per_case: 5\n", "runs_per_case: %d\n" % runs, 1)
        self.commit_file(PREREG, text)
        if lock:
            self.ok_lock()
        self.baseline_commit = self.git("rev-parse", "main")

    def freeze(self, cases):
        """The reporter's FREEZE.md for the complete baseline, locked; ``cases``
        is the frozen n it must give (the re-check's minimum is 6)."""
        self.lock_freeze(baseline=False)
        self.assertEqual(self.entry("freeze")["cases"], cases)

    # -- running ---------------------------------------------------------------

    def arm(self, arm, *extra):
        return self.rig("run-arm", EXP, arm, *extra)

    def rig(self, *args):
        return support.run_rig(list(args), self.env, cwd=self.repo, timeout=600)

    def ok_arm(self, arm, *extra):
        res = self.arm(arm, *extra)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def failed_arm(self, arm, *needles):
        res = self.arm(arm)
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        for needle in needles:
            self.assertIn(needle, res.stderr)
        return res

    # -- reading ---------------------------------------------------------------

    def calls(self):
        return support.fake_claude_calls(self.record)

    def records(self, arm=None):
        """record.json of every run in the index, oldest first."""
        out = []
        for rid in index.latest(self.env):
            rec = json.loads(paths.run_record_file(paths.run_dir(rid, self.env))
                             .read_text(encoding="utf-8"))
            if arm is None or rec["arm"] == arm:
                out.append(rec)
        return out

    def valid_slots(self, arm):
        return sorted((r["case_id"], r["run_number"]) for r in self.records(arm)
                      if r["disposition"] == "valid")

    def run_list(self, arm):
        return json.loads(paths.arm_run_list_file(EXP, arm, self.env).read_text(encoding="utf-8"))

    def slots(self, cases, runs):
        return sorted((c, k) for c in cases for k in range(1, runs + 1))


class Baseline(ArmWorld):
    def test_runs_round_by_round_on_the_baseline_commit_at_most_three_at_a_time(self):
        self.experiment(cases=4, runs=2)
        self.install(stall=1)  # each run takes a second, so runs overlap
        res = self.ok_arm("baseline")
        cases = ["C01", "C02", "C03", "C04"]  # the first n of cases/SET, sorted (not C05)

        recs = self.records()
        self.assertEqual(len(recs), 8)
        self.assertEqual(self.valid_slots("baseline"), self.slots(cases, 2))
        for rec in recs:
            self.assertEqual((rec["experiment"], rec["arm"], rec["branch"], rec["harness_commit"],
                              rec["replaces_run_id"]),
                             (EXP, "baseline", None, self.baseline_commit, None))

        # Never more than 3 at once, and parallel at all.
        calls = self.calls()
        self.assertEqual(len(calls), 8)
        self.assertEqual(support.fake_claude_max_concurrent(calls), 3)
        # Round 1 (run 1 of every case) ends before round 2 starts.
        round_of = {rec["export"]: rec["run_number"] for rec in recs}
        by_round = {1: [], 2: []}
        for call in calls:
            by_round[round_of[call["cwd"]]].append(call)
        self.assertEqual([len(by_round[1]), len(by_round[2])], [4, 4])
        self.assertLessEqual(max(c["ended"] for c in by_round[1]),
                             min(c["started"] for c in by_round[2]))

        # The run list, in schedule order, in the private experiment folder.
        path = paths.arm_run_list_file(EXP, "baseline", self.env)
        self.assertEqual(res.stdout.strip(), str(path))
        self.assertTrue(str(path).startswith(str(self.world.private / "experiments" / EXP)))
        rl = self.run_list("baseline")
        self.assertEqual((rl["experiment"], rl["arm"], rl["commit"], rl["cases"],
                          rl["runs_per_case"], rl["complete"]),
                         (EXP, "baseline", self.baseline_commit, cases, 2, True))
        self.assertEqual([(s["case_id"], s["run_number"]) for s in rl["slots"]],
                         [(c, k) for k in (1, 2) for c in cases])
        by_slot = {(r["case_id"], r["run_number"]): r["run_id"] for r in recs}
        for slot in rl["slots"]:
            self.assertEqual(slot["status"], "valid")
            self.assertEqual(slot["run_id"], by_slot[(slot["case_id"], slot["run_number"])])
            self.assertEqual(slot["source"], "run")
            self.assertEqual([a["run_id"] for a in slot["attempts"]], [slot["run_id"]])

    def test_a_discarded_run_is_rerun_in_its_slot(self):
        self.experiment(cases=2, runs=1)
        self.install(sequence=[INFRA])
        self.ok_arm("baseline")
        recs = self.records()
        self.assertEqual(len(recs), 3)
        self.assertEqual(self.valid_slots("baseline"), self.slots(["C01", "C02"], 1))
        discarded = [r for r in recs if r["disposition"] != "valid"]
        self.assertEqual(len(discarded), 1)
        replacement = [r for r in recs if r["replaces_run_id"] == discarded[0]["run_id"]]
        self.assertEqual(len(replacement), 1)
        self.assertEqual(replacement[0]["case_id"], discarded[0]["case_id"])
        slot = [s for s in self.run_list("baseline")["slots"]
                if s["case_id"] == discarded[0]["case_id"]][0]
        self.assertEqual([(a["run_id"], a["disposition"]) for a in slot["attempts"]],
                         [(discarded[0]["run_id"], "infra_failed"),
                          (replacement[0]["run_id"], "valid")])
        self.assertEqual(slot["attempts"][0]["failed_checks"], ["init_event", "result_event"])

    def test_an_exhausted_slot_stops_the_arm_and_stays_given_up(self):
        self.experiment(cases=1, runs=2)
        self.install(sequence=[INFRA, INFRA, INFRA])
        self.failed_arm("baseline", "no valid run after 3 attempts")
        self.assertEqual(len(self.calls()), 3, "round 2 never starts")
        rl = self.run_list("baseline")
        self.assertFalse(rl["complete"])
        self.assertEqual([(s["run_number"], s["status"]) for s in rl["slots"]],
                         [(1, "exhausted"), (2, "pending")])
        # Resuming runs nothing more: the slot needs a person.
        self.failed_arm("baseline", "no valid run after 3 attempts")
        self.assertEqual(len(self.calls()), 3)


class Resume(ArmWorld):
    def test_an_interrupted_arm_resumes_and_skips_filled_slots(self):
        self.experiment(cases=4, runs=2)
        # The third run's version check fails: that run is refused, the
        # arm stops starting new ones and lets the runs in flight finish.
        self.install(stall=1, version_sequence=[None, None, WRONG_VERSION])
        self.failed_arm("baseline", "refused")
        done = self.valid_slots("baseline")
        self.assertEqual(len(done), 2)
        rl = self.run_list("baseline")
        self.assertFalse(rl["complete"])
        self.assertEqual(sum(s["status"] == "valid" for s in rl["slots"]), 2)
        first = len(self.calls())

        self.install(version_sequence=None)
        self.ok_arm("baseline")
        self.assertEqual(len(self.calls()) - first, 6, "only the empty slots run")
        self.assertEqual(self.valid_slots("baseline"),
                         self.slots(["C01", "C02", "C03", "C04"], 2))  # each slot once
        self.assertTrue(self.run_list("baseline")["complete"])
        # Nothing to do the third time; the run list still names every run.
        before = self.run_list("baseline")["slots"]
        calls = len(self.calls())
        self.ok_arm("baseline")
        self.assertEqual(len(self.calls()), calls)
        self.assertEqual(self.run_list("baseline")["slots"], before)

    def start_arm(self, arm="baseline"):
        return subprocess.Popen([sys.executable, "-m", "rig", "run-arm", EXP, arm],
                                cwd=str(self.repo), env=self.env, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True)

    def wait_for_calls(self, n):
        deadline = time.time() + 60
        while len(self.calls()) < n and time.time() < deadline:
            time.sleep(0.05)
        self.assertGreaterEqual(len(self.calls()), n)

    def test_sigint_lets_the_runs_in_flight_finish_and_starts_no_more(self):
        self.experiment(cases=4, runs=1)
        self.install(stall=3)
        proc = self.start_arm()
        try:
            self.wait_for_calls(3)  # the first three slots are in flight
            proc.send_signal(signal.SIGINT)
        finally:
            out, err = proc.communicate(timeout=120)
        self.assertEqual(proc.returncode, 1, out + err)
        self.assertIn("interrupted", err)
        self.assertEqual(len(self.calls()), 3, "the fourth slot never starts")
        self.assertTrue(all(c["exit_code"] == 0 for c in self.calls()), "in-flight runs finish")
        self.assertEqual(len(self.valid_slots("baseline")), 3)
        rl = self.run_list("baseline")
        self.assertEqual([s["status"] for s in rl["slots"]], ["valid"] * 3 + ["pending"])

        self.install(stall=None)
        self.ok_arm("baseline")
        self.assertEqual(len(self.calls()), 4)
        self.assertEqual(self.valid_slots("baseline"), self.slots(["C01", "C02", "C03", "C04"], 1))

    def test_resume_continues_a_half_done_slots_chain(self):
        self.experiment(cases=1, runs=1)
        self.install(sequence=[INFRA], version_sequence=[None, WRONG_VERSION])
        self.failed_arm("baseline", "refused")
        (first,) = self.records()
        self.assertEqual(first["disposition"], "infra_failed")

        self.install(sequence=None, version_sequence=None)
        self.ok_arm("baseline")
        _, second = self.records()
        self.assertEqual((second["replaces_run_id"], second["disposition"]),
                         (first["run_id"], "valid"))
        (slot,) = self.run_list("baseline")["slots"]
        self.assertEqual([a["run_id"] for a in slot["attempts"]],
                         [first["run_id"], second["run_id"]])

    def test_a_second_run_arm_of_the_experiment_is_refused_while_one_runs(self):
        self.experiment(cases=1, runs=1)
        self.install(stall=4)
        first = self.start_arm()
        try:
            self.wait_for_calls(1)
            for arm in ("baseline", "treatment"):
                self.failed_arm(arm, "already running")
        finally:
            out, err = first.communicate(timeout=120)
        self.assertEqual(first.returncode, 0, out + err)
        self.assertEqual(len(self.calls()), 1)


    def signalled_twice(self, sig):
        # An impatient second SIGINT, or a supervisor's second SIGTERM, must
        # not kill the rig under its runs: their claude is in its own session
        # and would go on running (and spending) uncollected and unindexed.
        self.experiment(cases=4, runs=1)
        self.install(stall=3)
        proc = self.start_arm()
        try:
            self.wait_for_calls(3)
            proc.send_signal(sig)
            time.sleep(0.5)
            proc.send_signal(sig)
        finally:
            out, err = proc.communicate(timeout=120)
        self.assertEqual(proc.returncode, 1, out + err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(len(self.calls()), 3)
        self.assertEqual(len(self.valid_slots("baseline")), 3, err)
        self.assertEqual([s["status"] for s in self.run_list("baseline")["slots"]],
                         ["valid"] * 3 + ["pending"])

    def test_a_second_sigint_still_lets_the_runs_in_flight_finish(self):
        self.signalled_twice(signal.SIGINT)

    def test_a_second_sigterm_still_lets_the_runs_in_flight_finish(self):
        self.signalled_twice(signal.SIGTERM)

    def test_a_run_arm_of_another_experiment_is_refused_while_one_runs(self):
        # MAX_PARALLEL_RUNS is the rig's limit, not one experiment's: two
        # experiments' arms at once would have 6 runs in flight.
        self.experiment(cases=1, runs=1)
        self.install(stall=4)
        first = self.start_arm()
        try:
            self.wait_for_calls(1)
            res = self.rig("run-arm", "002-other", "baseline")
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("already running", res.stderr)
        finally:
            out, err = first.communicate(timeout=120)
        self.assertEqual(first.returncode, 0, out + err)

    # One run lock for the rig (paths.runs_lock_file): a shakedown (#36) and
    # an arm together would also go past MAX_PARALLEL_RUNS.
    def start_shakedown(self):
        return subprocess.Popen([sys.executable, "-m", "rig", "shakedown", "C01"],
                                cwd=str(self.repo), env=self.env, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True)

    def test_a_shakedown_is_refused_while_an_arm_runs(self):
        self.experiment(cases=1, runs=1)
        self.install(stall=4)
        first = self.start_arm()
        try:
            self.wait_for_calls(1)
            res = self.rig("shakedown", "C01")
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("already running", res.stderr)
            self.assertIn("run-arm", res.stderr)
        finally:
            out, err = first.communicate(timeout=120)
        self.assertEqual(first.returncode, 0, out + err)
        self.assertEqual(len(self.calls()), 1)
        self.assertTrue(paths.runs_lock_file(self.env).exists())

    def test_an_arm_is_refused_while_a_shakedown_runs(self):
        self.experiment(cases=1, runs=1)
        self.install(stall=2)
        first = self.start_shakedown()
        try:
            self.wait_for_calls(1)
            for arm in ("baseline", "treatment"):
                res = self.arm(arm)
                self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
                self.assertIn("already running", res.stderr)
                self.assertIn("shakedown", res.stderr)
        finally:
            out, err = first.communicate(timeout=120)
        self.assertEqual(first.returncode, 0, out + err)
        self.assertEqual(len(self.calls()), 3, "only the shakedown's runs")
        self.assertEqual(self.records("baseline"), [])


class CaseSet(ArmWorld):
    def reorder_set(self, ids):
        cases = self.world.cases_repo
        (cases / "cases" / "SET").write_text("".join(i + "\n" for i in ids), encoding="utf-8")
        self.git_in(cases, "commit", "-q", "-am", "reorder SET")

    def test_both_arms_run_the_same_cases_when_set_order_changes_but_not_its_version(self):
        # case_set_version hashes the sorted IDs, so reordering cases/SET
        # keeps the version: the arm's cases must not depend on file order.
        self.experiment(cases=6, runs=2)
        self.ok_arm("baseline")
        self.assertEqual(self.valid_slots("baseline"), self.slots(list(SIX), 2))
        self.reorder_set(["C06", "C05", "C04", "C03", "C02", "C01"])
        res = self.rig("set-version")
        self.assertEqual(res.stdout.strip(), self.csv, "the version is unchanged")
        self.freeze(6)
        self.ok_arm("treatment")
        self.assertEqual(self.valid_slots("treatment"), self.valid_slots("baseline"))


class Refusals(ArmWorld):
    def assert_nothing_ran(self):
        self.assertEqual(self.calls(), [])
        self.assertEqual(index.latest(self.env), {})

    def test_baseline_without_a_prereg_lock_is_refused(self):
        self.experiment(lock=False)
        self.failed_arm("baseline", "rig lock prereg")
        self.assert_nothing_ran()

    def test_prereg_edited_after_the_lock_is_refused(self):
        self.experiment()
        (self.repo / PREREG).write_text("# edited\n", encoding="utf-8")
        self.failed_arm("baseline", "does not match its lock")
        self.assert_nothing_ran()

    def test_treatment_without_a_freeze_lock_is_refused(self):
        self.experiment(cases=1, runs=1)
        self.ok_arm("baseline")
        calls = len(self.calls())
        self.failed_arm("treatment", "rig lock freeze")
        self.assertEqual(len(self.calls()), calls)

    def test_treatment_is_refused_while_the_baseline_is_incomplete(self):
        # FREEZE adds cases (n 4 -> 6): their baseline must finish first.
        self.experiment(cases=4, runs=2)
        self.ok_arm("baseline")
        self.freeze(6)
        calls = len(self.calls())
        self.failed_arm("treatment", "baseline is incomplete", "C05 run 1", "C06 run 2")
        self.assertEqual(len(self.calls()), calls)
        # Baseline slots discarded and given up are still incomplete.
        self.install(sequence=[{}] * calls + [INFRA] * 6)
        self.failed_arm("baseline", "giving up")
        calls = len(self.calls())
        self.failed_arm("treatment", "baseline is incomplete", "C05 run 1", "C06 run 1")
        self.assertEqual(len(self.calls()), calls)

    def test_too_few_cases_in_the_set_is_refused(self):
        self.experiment(cases=7, runs=1)
        self.failed_arm("baseline", "cases/SET", "7")
        self.assert_nothing_ran()

    def test_unknown_arm_is_a_usage_error(self):
        res = self.rig("run-arm", EXP, "control")
        self.assertEqual(res.returncode, 2, res.stderr)


class Treatment(ArmWorld):
    def test_treatment_runs_on_the_branch_tip_pinned_for_the_whole_arm(self):
        self.experiment(cases=6, runs=2)
        self.ok_arm("baseline")
        self.freeze(6)
        tip = self.git("rev-parse", BRANCH)
        base_calls = len(self.calls())
        # Interrupted part-way through round 1 (up to 3 slots are in flight
        # when the second run's version check fails).
        self.install(version_sequence=[None] * (base_calls + 1) + [WRONG_VERSION])
        self.failed_arm("treatment", "refused")
        self.assertIn(len(self.records("treatment")), (1, 2))
        # The branch moves on; the resumed arm keeps the commit it started with.
        moved = self.commit_file("experiments/%s/NOTES.md" % EXP, "later\n")
        self.assertNotEqual(moved, tip)
        self.install(version_sequence=None)
        res = self.ok_arm("treatment")
        self.assertIn(tip, res.stderr)  # says which commit it kept, and that the tip moved
        self.assertIn(moved, res.stderr)

        recs = self.records("treatment")
        self.assertEqual(self.valid_slots("treatment"), self.slots(list(SIX), 2))
        self.assertEqual(len(recs), 12)
        self.assertEqual({(r["branch"], r["harness_commit"]) for r in recs}, {(None, tip)})
        rl = self.run_list("treatment")
        self.assertEqual((rl["arm"], rl["commit"], rl["branch"], rl["complete"]),
                         ("treatment", tip, BRANCH, True))
        # The baseline's run list is untouched by the treatment.
        self.assertEqual(self.run_list("baseline")["commit"], self.baseline_commit)

    def test_frozen_n_grows_both_arms(self):
        # The order #45 settles: FREEZE (with the grown n) is locked first,
        # then the added cases' baseline runs, then the treatment.
        self.experiment(cases=4, runs=2)
        self.ok_arm("baseline")
        first = self.slots(["C01", "C02", "C03", "C04"], 2)
        self.assertEqual(self.valid_slots("baseline"), first)
        self.freeze(6)
        # The baseline lacks the added cases, so no treatment yet.
        self.failed_arm("treatment", "baseline is incomplete", "C05 run 1", "C06 run 1")
        # The baseline arm now runs to the frozen n: only C05 and C06 are new.
        calls = len(self.calls())
        self.ok_arm("baseline")
        self.assertEqual(len(self.calls()) - calls, 4)
        self.assertEqual(self.valid_slots("baseline"), self.slots(list(SIX), 2))
        self.assertEqual(self.run_list("baseline")["frozen_n"], 6)
        self.ok_arm("treatment")
        self.assertEqual(self.valid_slots("treatment"), self.slots(list(SIX), 2))

    def test_a_harness_edit_after_the_freeze_refuses_the_treatment(self):
        self.experiment(cases=6, runs=2)
        self.ok_arm("baseline")
        self.freeze(6)
        self.commit_file("CLAUDE.md", "Read everything.\n", message="harness edit")
        calls = len(self.calls())
        self.failed_arm("treatment", "harness hash", "must not change after the freeze")
        self.assertEqual(len(self.calls()), calls)


class ResetSlot(ArmWorld):
    """A slot given up after 3 discarded attempts needs a person: ``--reset-slot
    CASE RUN --reason TEXT`` retires its chain (kept on disk and in the index)
    and the next run-arm starts a fresh one (#45's recovery path)."""

    def reset(self, case, run, reason="infra outage, fixed", arm="baseline"):
        return self.rig("run-arm", EXP, arm, "--reset-slot", case, str(run), "--reason", reason)

    def test_a_given_up_slot_is_reset_and_refilled(self):
        self.experiment(cases=1, runs=2)
        self.install(sequence=[INFRA, INFRA, INFRA])
        self.failed_arm("baseline", "no valid run after 3 attempts")
        given_up = [r["run_id"] for r in self.records()]
        self.assertEqual(len(given_up), 3)

        res = self.reset("C01", 1)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        entry = json.loads(res.stdout)
        self.assertEqual((entry["case_id"], entry["run_number"], entry["arm"], entry["reason"]),
                         ("C01", 1, "baseline", "infra outage, fixed"))
        self.assertEqual(entry["retired_run_ids"], given_up)
        logged = support.read_jsonl(paths.slot_resets_file(EXP, self.env))
        self.assertEqual(logged, [entry])
        self.assertEqual(len(self.calls()), 3, "a reset runs nothing")

        self.install(sequence=None)
        self.ok_arm("baseline")
        recs = self.records()
        self.assertEqual(len(recs), 5)  # the 3 retired attempts stay on disk and in the index
        fresh = [r for r in recs if r["run_id"] not in given_up and r["run_number"] == 1]
        self.assertEqual(len(fresh), 1)
        self.assertIsNone(fresh[0]["replaces_run_id"], "a fresh chain")
        self.assertEqual(self.valid_slots("baseline"), [("C01", 1), ("C01", 2)])
        slot = self.run_list("baseline")["slots"][0]
        self.assertEqual([a["run_id"] for a in slot["attempts"]], [fresh[0]["run_id"]])

    def test_only_a_given_up_slot_can_be_reset(self):
        self.experiment(cases=1, runs=2)
        self.install(sequence=[INFRA])
        self.ok_arm("baseline")
        for case, run, needle in (("C01", 1, "not given up"), ("C01", 2, "not given up"),
                                  ("C02", 1, "not a slot"), ("C01", 3, "not a slot")):
            res = self.reset(case, run)
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn(needle, res.stderr)
        self.assertFalse(paths.slot_resets_file(EXP, self.env).exists())

    def test_a_reset_needs_a_reason(self):
        self.experiment(cases=1, runs=2)
        for args in (["--reset-slot", "C01", "1"], ["--reset-slot", "C01", "1", "--reason", " "],
                     ["--reason", "why"]):
            res = self.rig("run-arm", EXP, "baseline", *args)
            self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
