"""``rig shakedown <case>`` (#36; #20 stories 65, 68).

Shakedown runs a candidate case 3 times on plain ``main`` (the harness of
``main``'s HEAD, resolved once) on the real run line, re-running discarded
runs (rig/rerun.py, #30), records them with experiment ``shakedown``, and
prints a per-report read table (read count out of 3, by report file, from
the scorer, #31), each run's verdict (#32), and ``ADMIT`` if the key's
hiding report was skipped in at least one run, else ``REJECT``. With fewer
than 3 valid runs (a slot gave up after 3 attempts, or a refusal part-way)
it prints neither: ``INCONCLUSIVE``, exit 1.

Every test drives the CLI against the fake ``claude``. ``SyntheticCase("C01")``
hides its evidence in report 02; the ``read_all`` fixture reads all three
reports, ``read_partial`` only report 01.
"""

import json
import unittest
from pathlib import Path

import support
from test_run import RunBase

from rig import index, paths

ANSWER = "---\nverdict: pass\n---\n\nPlaceholder reasoning.\n"
READ_ALL = {"fixture": "read_all", "session": "read_all"}
SKIPS_HIDING = {"fixture": "read_partial", "session": "read_partial"}
# No stdout at all: no init and no result event, so infra_failed.
INFRA = {"fixture": None, "exit": 1}
NULL_HASHES = {"prereg_sha256": None, "freeze_sha256": None, "baseline_commit": None}


class ShakedownBase(RunBase):
    def setUp(self):
        super().setUp()
        self.env["PYTHONPATH"] = str(support.REPO_ROOT)
        self.case = support.SyntheticCase("C01")  # make_world's default case
        self.files = [name for name, _, _ in self.case.reports]
        self.hiding = self.case.hiding_report

    def install(self, sequence=None, **fake):
        settings = dict(READ_ALL, answer=ANSWER)
        settings.update(fake)
        support.install_fake_claude(self.env, self.record, sequence=sequence, **settings)

    def shakedown(self, *extra, case="C01", timeout=300):
        args = ["shakedown", case, "--repo", str(self.repo)] + list(extra)
        return support.run_rig(args, self.env, timeout=timeout)

    def records(self):
        """Every run's record.json, oldest first (by the index's order)."""
        return [json.loads(paths.run_record_file(paths.run_dir(rid, self.env))
                           .read_text(encoding="utf-8"))
                for rid in index.latest(self.env)]

    def row(self, res, file):
        """The read table's line for a report file."""
        lines = [l for l in res.stdout.splitlines() if l.split()[:1] == [file]]
        self.assertEqual(len(lines), 1, res.stdout)
        return lines[0]

    def assert_no_decision(self, res):
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        out = res.stdout + res.stderr
        self.assertNotIn("ADMIT", out)
        self.assertNotIn("REJECT", out)


class Decision(ShakedownBase):
    def test_hiding_report_skipped_once_admits(self):
        self.install(sequence=[{}, SKIPS_HIDING])
        res = self.shakedown()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(len(self.calls()), 3)
        self.assertRegex(self.row(res, self.files[0]), r"\b3/3\b")
        self.assertRegex(self.row(res, self.hiding), r"\b2/3\b")
        self.assertIn("hiding report", self.row(res, self.hiding))
        self.assertRegex(self.row(res, self.files[2]), r"\b2/3\b")
        self.assertNotIn("hiding report", self.row(res, self.files[0]))
        last = res.stdout.strip().splitlines()[-1]
        self.assertTrue(last.startswith("ADMIT"), res.stdout)
        self.assertIn("1 of 3", last)
        self.assertNotIn("REJECT", res.stdout)

    def test_hiding_report_read_every_time_rejects(self):
        self.install()
        res = self.shakedown()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(len(self.calls()), 3)
        for file in self.files:
            self.assertRegex(self.row(res, file), r"\b3/3\b")
        last = res.stdout.strip().splitlines()[-1]
        self.assertTrue(last.startswith("REJECT"), res.stdout)
        self.assertNotIn("ADMIT", res.stdout)

    def test_skipped_in_every_run_admits(self):
        self.install(**SKIPS_HIDING)
        res = self.shakedown()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertRegex(self.row(res, self.hiding), r"\b0/3\b")
        self.assertIn("3 of 3", res.stdout.strip().splitlines()[-1])
        self.assertTrue(res.stdout.strip().splitlines()[-1].startswith("ADMIT"))

    def test_each_runs_verdict_is_printed(self):
        self.install(sequence=[{}, {"answer": "---\nverdict: buy\n---\n"}, {"answer": None}])
        res = self.shakedown()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        recs = self.records()
        lines = {r["run_id"]: [l for l in res.stdout.splitlines() if r["run_id"] in l]
                 for r in recs}
        for rid, found in lines.items():
            self.assertEqual(len(found), 1, res.stdout)
        # C01's defensible verdicts are pass and too_hard.
        self.assertRegex(lines[recs[0]["run_id"]][0], r"\bpass\b.*\bdefensible\b")
        self.assertRegex(lines[recs[1]["run_id"]][0], r"\bbuy\b.*\bnot defensible\b")
        self.assertRegex(lines[recs[2]["run_id"]][0], r"\bmissing\b")
        self.assertIn("no_verdict", lines[recs[2]["run_id"]][0])


class Records(ShakedownBase):
    def test_runs_are_recorded_with_experiment_shakedown_on_mains_head(self):
        self.install()
        res = self.shakedown()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        recs = self.records()
        self.assertEqual(len(recs), 3)
        for n, rec in enumerate(recs, 1):
            self.assertEqual(rec["experiment"], "shakedown")
            self.assertIsNone(rec["arm"])
            self.assertEqual(rec["run_number"], n)
            self.assertEqual(rec["case_id"], "C01")
            self.assertEqual(rec["harness_commit"], self.sha)
            self.assertEqual(rec["lock_hashes"], NULL_HASHES)
            self.assertEqual(rec["disposition"], "valid")
        for line in index.latest(self.env).values():
            self.assertEqual(line["experiment"], "shakedown")
        self.assertIn(self.sha[:12], res.stdout)

    def test_mains_harness_even_when_another_branch_is_checked_out(self):
        main_sha = self.sha
        support.git(self.repo, "checkout", "-q", "-b", "exp/addition", env=self.env)
        (self.repo / "CLAUDE.md").write_text("an addition\n", encoding="utf-8")
        support.git(self.repo, "add", "-A", env=self.env)
        support.git(self.repo, "commit", "-q", "-m", "addition", env=self.env)
        self.install()
        res = self.shakedown()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        for rec in self.records():
            self.assertEqual(rec["harness_commit"], main_sha)
        for call in self.calls():
            self.assertNotIn("CLAUDE.md", call["cwd_files"])

    def test_a_discarded_run_is_rerun_in_its_slot(self):
        self.install(sequence=[INFRA, SKIPS_HIDING])
        res = self.shakedown()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(len(self.calls()), 4)
        recs = self.records()
        self.assertEqual([r["disposition"] for r in recs],
                         ["infra_failed", "valid", "valid", "valid"])
        self.assertEqual([r["run_number"] for r in recs], [1, 1, 2, 3])
        self.assertEqual(recs[1]["replaces_run_id"], recs[0]["run_id"])
        self.assertIn(recs[0]["run_id"], res.stderr)
        self.assertIn("infra_failed", res.stderr)
        # The discarded run is not scored: the replacement skipped the hiding report.
        self.assertNotIn(recs[0]["run_id"], res.stdout)
        self.assertRegex(self.row(res, self.hiding), r"\b2/3\b")
        self.assertTrue(res.stdout.strip().splitlines()[-1].startswith("ADMIT"))


class FewerThanThreeValidRuns(ShakedownBase):
    def test_a_slot_that_gives_up_is_inconclusive_and_stops(self):
        self.install(sequence=[INFRA, INFRA, INFRA])
        res = self.shakedown()
        self.assert_no_decision(res)
        self.assertIn("INCONCLUSIVE", res.stdout)
        self.assertEqual(len(self.calls()), 3, "no further slot is run once one gives up")
        for rec in self.records():
            self.assertIn(rec["run_id"], res.stderr)

    def test_a_skip_before_a_slot_gives_up_is_still_inconclusive(self):
        # Run 1 skipped the hiding report, but there are not 3 valid runs.
        self.install(sequence=[SKIPS_HIDING, INFRA, INFRA, INFRA])
        res = self.shakedown()
        self.assert_no_decision(res)
        self.assertIn("INCONCLUSIVE", res.stdout)
        self.assertIn("1 of 3", res.stdout)
        self.assertEqual(len(self.calls()), 4)

    def test_a_refusal_part_way_names_the_runs_so_far_and_is_inconclusive(self):
        # The second run's pre-run version check reports another version.
        self.install(version_sequence=[None, "9.9.9 (Claude Code)"])
        res = self.shakedown()
        self.assert_no_decision(res)
        self.assertIn("refused", res.stderr)
        self.assertEqual(len(self.calls()), 1)
        (rec,) = self.records()
        self.assertIn(rec["run_id"], res.stdout + res.stderr)


class Refusals(ShakedownBase):
    def test_a_case_without_a_key_is_refused_before_anything_runs(self):
        self.install()
        (self.world.private / "keys" / "C01.yaml").unlink()
        res = self.shakedown()
        self.assert_no_decision(res)
        self.assertIn("key", res.stderr)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.run_dirs(), [])

    def test_a_repo_without_main_is_refused(self):
        self.install()
        support.git(self.repo, "branch", "-m", "main", "trunk", env=self.env)
        res = self.shakedown()
        self.assert_no_decision(res)
        self.assertIn("main", res.stderr)
        self.assertEqual(self.calls(), [])

    def test_usage_needs_a_case(self):
        res = support.run_rig(["shakedown"], self.env)
        self.assertEqual(res.returncode, 2)


class ShakedownGate(ShakedownBase):
    """The lock gate (rig/lock.py) lets ``experiment="shakedown"`` through
    only as a plain-main run, so no shakedown record carries an addition."""

    def runner_run(self, branch="main", **kw):
        from rig import runner
        return runner.run("C01", branch, repo=str(self.repo), env=self.env,
                          experiment="shakedown", **kw)

    def test_a_shakedown_run_on_main_is_not_gated(self):
        self.install()
        res = self.runner_run(run_number=1)
        rec = json.loads((res.run_dir / "record.json").read_text(encoding="utf-8"))
        self.assertEqual(rec["experiment"], "shakedown")
        self.assertEqual(rec["lock_hashes"], NULL_HASHES)

    def test_a_shakedown_run_off_main_is_refused(self):
        from rig import runner
        support.git(self.repo, "checkout", "-q", "-b", "exp/addition", env=self.env)
        (self.repo / "CLAUDE.md").write_text("an addition\n", encoding="utf-8")
        support.git(self.repo, "add", "-A", env=self.env)
        support.git(self.repo, "commit", "-q", "-m", "addition", env=self.env)
        self.install()
        with self.assertRaises(runner.RunError) as cm:
            self.runner_run(branch="exp/addition")
        self.assertIn("main", str(cm.exception))
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.run_dirs(), [])

    def test_a_shakedown_run_with_an_arm_is_refused(self):
        from rig import runner
        self.install()
        with self.assertRaises(runner.RunError) as cm:
            self.runner_run(arm="baseline")
        self.assertIn("arm", str(cm.exception))
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
