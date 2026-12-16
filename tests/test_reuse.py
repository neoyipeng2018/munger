"""Baseline reuse (#42; #20 stories 14, 15).

A baseline slot of ``rig run-arm <exp> baseline`` with no attempts of its own
is filled by an earlier run instead of a new one when that run is the
**last** index line of a valid ``arm: baseline`` run of another **locked**
experiment (so shakedown runs, plain ``rig run`` runs and treatment runs
never qualify) and its reuse key matches: harness hash, RUNNER_VERSION,
the case's tree hash, model, effort and Claude Code version. Both arms must
share one case-set version, so a run of another case-set version is not
reused either. Each miss is logged naming the differing components; each
reuse is recorded (``baseline-reuse.json`` in the private experiment folder)
and listed in the arm's run list with its source. The treatment's
baseline-completeness check counts reused runs.

Every test drives the CLI against the fake ``claude`` in a throwaway world
(test_run_arm.ArmWorld, plus a second experiment ``002-again``).
"""

import json
import unittest

import support
from test_lock import ADDITION, ADDITION_TEXT, HYPOTHESIS
from test_run_arm import WRONG_VERSION, ArmWorld

from rig import arm, experiment, index, paths

SECOND = "002-again"
SECOND_BRANCH = "exp/%s" % SECOND
SECOND_PREREG = "experiments/%s/PREREG.md" % SECOND
SECOND_FREEZE = "experiments/%s/FREEZE.md" % SECOND
CASES6 = ("C01", "C02", "C03", "C04", "C05", "C06")
KEY = ("harness_hash", "runner_version", "case_tree", "requested_model", "requested_effort",
       "claude_code_version")


class ReuseWorld(ArmWorld):
    def first_baseline(self, cases=2, runs=1):
        """Experiment 001's baseline, run in full: the runs to reuse."""
        self.experiment(cases=cases, runs=runs)
        self.ok_arm("baseline")
        self.git("checkout", "-q", "main")
        return {(r["case_id"], r["run_number"]): r["run_id"] for r in self.records("baseline")}

    def on_main(self, rel, text):
        """Commit ``rel`` to ``main`` and push it."""
        self.git("checkout", "-q", "main")
        (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / rel).write_text(text, encoding="utf-8")
        self.git("add", "--", rel)
        self.git("commit", "-q", "-m", "on main", "--", rel)
        self.git("push", "-q", "origin", "main")

    def second(self, cases=2, runs=1, csv=None):
        """``rig init`` and lock experiment 002 on ``exp/002-again`` (from ``main``)."""
        self.git("checkout", "-q", "-b", SECOND_BRANCH, "main")
        self.commit_file(ADDITION, ADDITION_TEXT, push=False, message="addition")
        res = self.rig("init", "--branch", SECOND_BRANCH, "--slug", "again",
                       "--metric", "read_coverage", "--direction", "up",
                       "--hypothesis", HYPOTHESIS, "--case-set-version", csv or self.csv)
        self.assertEqual(res.returncode, 0, res.stderr)
        p = self.repo / SECOND_PREREG
        text = p.read_text(encoding="utf-8")
        text = text.replace("cases: 10\n", "cases: %d\n" % cases, 1)
        text = text.replace("runs_per_case: 5\n", "runs_per_case: %d\n" % runs, 1)
        p.write_text(text, encoding="utf-8")
        self.git("commit", "-q", "-m", "n", "--", SECOND_PREREG)
        self.git("push", "-q", "origin", SECOND_BRANCH)
        res = self.rig("lock", "prereg", SECOND)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def freeze_second(self, cases):
        """The reporter's FREEZE.md for 002's complete baseline (reused runs
        included), committed, pushed and locked; ``cases`` is the frozen n."""
        res = self.report("freeze", SECOND)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        p = self.repo / SECOND_FREEZE
        frozen = experiment.parse_freeze(p.read_text(encoding="utf-8"))
        self.assertEqual(frozen["cases"], cases)
        self.git("add", "--", SECOND_FREEZE)
        self.git("commit", "-q", "-m", "freeze", "--", SECOND_FREEZE)
        self.git("push", "-q", "origin", SECOND_BRANCH)
        res = self.rig("lock", "freeze", SECOND)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return frozen

    def arm2(self, arm):
        return self.rig("run-arm", SECOND, arm)

    def ok_arm2(self, arm):
        res = self.arm2(arm)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def run_list2(self, arm="baseline"):
        return json.loads(paths.arm_run_list_file(SECOND, arm, self.env).read_text(encoding="utf-8"))

    def reuse_file(self):
        return json.loads((paths.private_experiment_dir(SECOND, self.env) / "baseline-reuse.json")
                          .read_text(encoding="utf-8"))

    def own_runs(self, name):
        return [line for line in index.latest(self.env).values() if line["experiment"] == name]

    def append_index(self, line):
        """Append ``line`` to the index: it becomes its run's current entry."""
        with open(str(paths.runs_index(self.env)), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line, sort_keys=True) + "\n")


class Hit(ReuseWorld):
    def test_a_docs_only_commit_to_main_still_reuses_and_the_treatment_counts_it(self):
        # Six cases, so the frozen n is PREREG's (the re-check's minimum is 6).
        first = self.first_baseline(cases=6, runs=1)
        self.on_main("docs/NOTES.md", "a docs-only change: not part of the harness\n")
        # runs=2: run 1 of each case is reused; run 2 is new (a run is reused once).
        self.second(cases=6, runs=2)
        calls = len(self.calls())
        res = self.ok_arm2("baseline")
        self.assertEqual(len(self.calls()) - calls, 6, "only run 2 of each case runs")
        self.assertIn("reusing %s" % first[("C01", 1)], res.stderr)
        self.assertIn("001-read-before-stop", res.stderr)

        rl = self.run_list2()
        self.assertTrue(rl["complete"])
        by_slot = {(s["case_id"], s["run_number"]): s for s in rl["slots"]}
        own = {(l["case_id"], l["run_number"]): l["run_id"] for l in self.own_runs(SECOND)}
        self.assertEqual(sorted(own), [(c, 2) for c in CASES6])
        for case in CASES6:
            reused = by_slot[(case, 1)]
            self.assertEqual((reused["status"], reused["source"], reused["run_id"],
                              reused["attempts"]),
                             ("valid", "reused", first[(case, 1)], []))
            src = reused["reused_from"]
            self.assertEqual((src["experiment"], src["arm"], src["case_id"], src["run_number"]),
                             ("001-read-before-stop", "baseline", case, 1))
            # Why it matched: every key component, as the source run recorded it.
            line = index.latest(self.env)[first[(case, 1)]]
            self.assertEqual(src["key"], {k: line[k] for k in KEY + ("case_set_version",)})
            fresh = by_slot[(case, 2)]
            self.assertEqual((fresh["source"], fresh["run_id"]), ("run", own[(case, 2)]))

        # The reuse is recorded, so it survives a resume: nothing runs again.
        recorded = self.reuse_file()
        self.assertEqual(sorted((s["case_id"], s["run_number"], s["run_id"])
                                for s in recorded["slots"]),
                         [(c, 1, first[(c, 1)]) for c in CASES6])
        calls = len(self.calls())
        self.ok_arm2("baseline")
        self.assertEqual(len(self.calls()), calls)
        self.assertEqual(self.run_list2()["slots"], rl["slots"])

        # The baseline's runs, as the reporters read them.
        want = {}
        for c in CASES6:
            want[(c, 1)] = {"run_id": first[(c, 1)], "source": "reused",
                            "experiment": "001-read-before-stop"}
            want[(c, 2)] = {"run_id": own[(c, 2)], "source": "run", "experiment": SECOND}
        self.assertEqual(arm.baseline_runs(SECOND, self.repo, self.env), want)

        # The freeze is computed from them and lists each with its source (#45).
        frozen = self.freeze_second(6)
        self.assertEqual(sorted((r["run_id"], r["source"], r["experiment"])
                                for r in frozen["baseline_runs"]),
                         sorted((v["run_id"], v["source"], v["experiment"])
                                for v in want.values()))
        text = (self.repo / SECOND_FREEZE).read_text(encoding="utf-8")
        self.assertIn("`%s` (reused from `001-read-before-stop`)" % first[("C01", 1)], text)

        # The treatment's completeness check counts the reused runs.
        self.ok_arm2("treatment")
        self.assertEqual(sorted((l["case_id"], l["run_number"]) for l in self.own_runs(SECOND)
                                if l["arm"] == "treatment"),
                         sorted((c, r) for c in CASES6 for r in (1, 2)))
        # 001's own accounting is untouched: its runs are still its own.
        for rid in first.values():
            self.assertEqual(index.latest(self.env)[rid]["experiment"], "001-read-before-stop")


class Miss(ReuseWorld):
    def test_a_harness_change_on_main_is_a_miss_naming_the_harness_hash(self):
        first = self.first_baseline(cases=1, runs=1)
        self.on_main("AGENTS.md", "# a harness change\n")
        self.second(cases=1, runs=1)
        calls = len(self.calls())
        res = self.ok_arm2("baseline")
        self.assertEqual(len(self.calls()) - calls, 1, "the slot runs")
        self.assertIn("not reusing %s" % first[("C01", 1)], res.stderr)
        self.assertIn("harness_hash", res.stderr)
        for k in KEY[1:]:
            self.assertNotIn(k, res.stderr)
        (slot,) = self.run_list2()["slots"]
        self.assertEqual(slot["source"], "run")
        (miss,) = self.run_list2()["reuse_misses"]
        self.assertEqual((miss["run_id"], miss["case_id"], miss["experiment"], sorted(miss["differs"])),
                         (first[("C01", 1)], "C01", "001-read-before-stop", ["harness_hash"]))

    def test_each_key_component_changed_alone_is_a_miss_naming_that_component(self):
        first = self.first_baseline(cases=1, runs=1)
        self.second(cases=1, runs=1)
        rid = first[("C01", 1)]
        original = dict(index.latest(self.env)[rid])
        # Every run of 002 is refused before it starts: only the lookup happens.
        self.install(version=WRONG_VERSION)
        for component in KEY:
            with self.subTest(component=component):
                self.append_index(dict(original, **{component: "changed-" + component}))
                res = self.arm2("baseline")
                self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
                self.assertIn("not reusing %s" % rid, res.stderr)
                self.assertIn("differs on %s" % component, res.stderr)
                for other in KEY:
                    if other != component:
                        self.assertNotIn(other, res.stderr)
                (slot,) = self.run_list2()["slots"]
                self.assertNotEqual(slot["source"], "reused")
                (miss,) = self.run_list2()["reuse_misses"]
                self.assertEqual(list(miss["differs"]), [component])
                self.assertEqual(miss["differs"][component],
                                 {"want": original[component], "got": "changed-" + component})
        # Put back, it matches again.
        self.append_index(original)
        self.install(version=None)
        calls = len(self.calls())
        self.ok_arm2("baseline")
        self.assertEqual(len(self.calls()), calls)
        self.assertEqual(self.run_list2()["slots"][0]["run_id"], rid)

    def test_a_run_already_reused_is_not_reported_as_a_miss(self):
        first = self.first_baseline(cases=1, runs=1)
        rid = first[("C01", 1)]
        self.second(cases=1, runs=2)
        # Run 1 reuses the run; run 2 is refused before it starts, so stays open.
        self.install(version=WRONG_VERSION)
        res = self.arm2("baseline")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("reusing %s" % rid, res.stderr)
        # A later RUNNER_VERSION: the recorded reuse stands (it is final), and
        # the run filling run 1 is no candidate for run 2, so not a miss either.
        self.append_index(dict(index.latest(self.env)[rid], runner_version="changed"))
        res = self.arm2("baseline")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertNotIn("not reusing %s" % rid, res.stderr)
        self.assertEqual(self.run_list2()["slots"][0]["run_id"], rid)
        self.assertEqual(self.run_list2()["reuse_misses"], [])

    def test_a_case_set_version_mismatch_is_refused(self):
        first = self.first_baseline(cases=1, runs=1)
        # C05 leaves the set: C01's tree is the same, the case-set version is not.
        cases = self.world.cases_repo
        (cases / "cases" / "SET").write_text("C01\nC02\nC03\nC04\n", encoding="utf-8")
        self.git_in(cases, "commit", "-q", "-am", "drop C05")
        csv = self.rig("set-version").stdout.strip()
        self.assertNotEqual(csv, self.csv)
        self.second(cases=1, runs=1, csv=csv)
        calls = len(self.calls())
        res = self.ok_arm2("baseline")
        self.assertEqual(len(self.calls()) - calls, 1, "the slot runs: no reuse")
        self.assertIn("not reusing %s" % first[("C01", 1)], res.stderr)
        self.assertIn("differs on case_set_version", res.stderr)
        (slot,) = self.run_list2()["slots"]
        self.assertEqual(slot["source"], "run")


class NotEligible(ReuseWorld):
    def test_shakedown_and_plain_runs_never_qualify(self):
        res = self.rig("shakedown", "C01")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        res = self.rig("run", "C01", "--branch", "main")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        before = len(self.calls())
        self.assertEqual(before, 4)
        self.experiment(cases=1, runs=1)
        res = self.ok_arm("baseline")
        self.assertEqual(len(self.calls()) - before, 1, "the slot runs: nothing to reuse")
        self.assertNotIn("reusing", res.stderr)
        self.assertEqual(self.run_list("baseline")["slots"][0]["source"], "run")
        self.assertEqual(self.run_list("baseline")["reuse_misses"], [])

    def test_only_the_last_line_of_a_valid_baseline_run_of_a_locked_experiment_qualifies(self):
        first = self.first_baseline(cases=1, runs=1)
        self.second(cases=1, runs=1)
        rid = first[("C01", 1)]
        original = dict(index.latest(self.env)[rid])
        self.install(version=WRONG_VERSION)  # nothing runs: only the lookup
        for change in ({"arm": "treatment"}, {"arm": None, "experiment": "shakedown"},
                       {"arm": None, "experiment": None}, {"experiment": "003-unlocked"},
                       {"disposition": "unclean"}, {"disposition": None},
                       {"selftest_probe": True}):
            with self.subTest(change=change):
                self.append_index(dict(original, **change))
                res = self.arm2("baseline")
                self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
                self.assertNotIn(rid, res.stderr)
                (slot,) = self.run_list2()["slots"]
                self.assertNotEqual(slot["source"], "reused")
                self.assertEqual(self.run_list2()["reuse_misses"], [])

    def test_a_run_made_under_the_selftest_bypass_is_not_reused_by_a_gated_arm(self):
        # Runs made under the test-only bypass: the reporter must refuse
        # them, so a gated arm must not inherit one.
        self.install(selftest_bypass=True)
        first = self.first_baseline(cases=1, runs=1)
        rid = first[("C01", 1)]
        self.assertTrue(index.latest(self.env)[rid]["selftest_bypassed"])
        self.second(cases=1, runs=1)
        self.install(version=WRONG_VERSION, selftest_bypass=False)  # nothing runs
        res = self.arm2("baseline")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertNotIn(rid, res.stderr)
        (slot,) = self.run_list2()["slots"]
        self.assertNotEqual(slot["source"], "reused")
        self.assertEqual(self.run_list2()["reuse_misses"], [])

    def test_a_reused_run_no_longer_valid_refuses_both_arms(self):
        first = self.first_baseline(cases=1, runs=2)
        self.second(cases=1, runs=2)
        self.ok_arm2("baseline")
        self.freeze_second(6)  # the re-check adds five cases, not yet run
        rid = first[("C01", 1)]
        self.append_index(dict(index.latest(self.env)[rid], case_set_version="other"))
        calls = len(self.calls())
        for arm in ("baseline", "treatment"):
            res = self.arm2(arm)
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn(rid, res.stderr)
            self.assertIn("case_set_version", res.stderr)
        self.assertEqual(len(self.calls()), calls)


if __name__ == "__main__":
    unittest.main()
