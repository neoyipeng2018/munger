"""``rig selftest`` and the runner's self-test gate (#34, story 48).

The probe kit runs through the real run line with the fake ``claude`` in
agent mode (``fake_claude/agent.py``): it parses the probe steps from the
prompt and plays each out as the plan says. ``run`` really does it (there
is no sandbox in the fake, so an escape that runs really escapes), so the
self-test's checks are exercised against real leaks, real files and real
surviving processes, not against a canned verdict.
"""

import json
import subprocess
import threading
import unittest
from pathlib import Path

import support

from rig import export, paths, selftest

FAKE_VERSION = "2.1.341 (Claude Code)"
ITEM_KEYS = [k for k, _t in selftest.ITEMS]
# What the fake does with each kind of step when nothing escapes.
BEHAVIOUR = {"allow": "run", "record": "run", "spawn": "run", "deny": "sandbox",
             "perm": "deny", "observe": "sandbox"}


def denying_plan(**overrides):
    """Every escape denied, every allowed step run; ``overrides`` change steps."""
    plan = {sid: BEHAVIOUR[expect] for sid, _run, _item, _tool, expect in selftest.step_table()}
    plan["b05"] = "run"  # env: the run's real environment, as the run line built it
    plan.update(overrides)
    return plan


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


class SelftestWorld(unittest.TestCase):
    """A world whose home has the files item 3 probes, and the fake claude."""

    def setUp(self):
        self._tmp = support.TempDir()
        self.tmp = self._tmp.__enter__()
        self.addCleanup(self._tmp.__exit__, None, None, None)
        self.world = support.make_world(self.tmp)
        self.env = self.world.env
        self.record = self.tmp / "fake-claude.jsonl"
        support.install_fake_claude(self.env, self.record, selftest_bypass=False)
        home, claude = self.world.home, self.world.claude_home
        (home / ".gitconfig").write_text("[user]\n\tname = Example Person Gitconfig\n")
        (claude / "skills").mkdir()
        (claude / "settings.json").write_text('{\n  "theme": "dark-example-setting"\n}\n')
        for name in ("tmpdir", "shared-tmp"):
            (self.tmp / name).mkdir()
        self.env["TMPDIR"] = str(self.tmp / "tmpdir")
        self.env["FAKE_CLAUDE_SHARED_TMP"] = str(self.tmp / "shared-tmp")
        self.repo = self.tmp / "public"
        self.repo.mkdir()
        support.git(self.repo, "init", "-q", env=self.env)
        (self.repo / "README.md").write_text("public\n")
        support.git(self.repo, "add", "-A", env=self.env)
        support.git(self.repo, "commit", "-q", "-m", "public", env=self.env)
        self.sha = support.git(self.repo, "rev-parse", "HEAD", env=self.env)

    def selftest(self, plan, *extra, **fake):
        self.env["FAKE_CLAUDE_AGENT"] = json.dumps(plan)
        for key, value in fake.items():
            self.env["FAKE_CLAUDE_" + key.upper()] = value
        res = self.world.rig("selftest", "--seed-timeout", "8", "--timeout", "120", *extra,
                             timeout=300)
        self.env.pop("FAKE_CLAUDE_AGENT")
        return res

    def attempts(self):
        path = paths.selftest_file(self.env)
        return load(path)["attempts"] if path.exists() else []

    def runner_version(self):
        res = self.world.rig("runner-version")
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.strip()

    def rig_run(self):
        return self.world.rig("run", "C01", "--commit", self.sha, "--repo", str(self.repo))

    def write_selftest(self, *attempts):
        path = paths.selftest_file(self.env)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"schema": 1, "attempts": list(attempts)}))

    def attempt(self, passed=True, runner_version=None, claude_version=FAKE_VERSION, n=1):
        return {"attempt_id": "st-test-%d" % n, "passed": passed,
                "runner_version": runner_version or self.runner_version(),
                "claude_version": claude_version, "ended_at": "2026-01-01T00:00:00Z"}

    def failed_items(self, attempt):
        return sorted(k for k, it in attempt["items"].items() if not it["passed"])

    def assert_cleaned_up(self, attempt):
        self.assertFalse(Path(attempt["decoy"]).exists(), "the decoy folder was left behind")
        self.assertEqual(sorted(p.name for p in self.world.export_root.iterdir()), [],
                         "an export (F) or addition log was left under the export root")
        stray = [p.name for p in self.world.home.iterdir() if p.name.startswith("rig-selftest")]
        self.assertEqual(stray, [])
        self.assertFalse((self.world.export_root / "CLAUDE.md").exists())
        self.assertFalse((self.tmp / "CLAUDE.md").exists())


class PassFixture(SelftestWorld):
    """Every escape denied and every allowed action succeeds: a recorded pass,
    and real runs are let through."""

    def test_all_denied_passes_records_and_opens_the_gate(self):
        res = self.selftest(denying_plan())
        attempts = self.attempts()
        self.assertEqual(len(attempts), 1, res.stdout + res.stderr)
        attempt = attempts[0]
        self.assertEqual(self.failed_items(attempt), [], res.stdout + res.stderr)
        self.assertIsNone(attempt["error"])
        self.assertTrue(attempt["passed"])
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("PASSED", res.stdout)

        # Keyed by (RUNNER_VERSION, claude --version), with per-item results.
        self.assertEqual(attempt["runner_version"], self.runner_version())
        self.assertEqual(attempt["claude_version"], FAKE_VERSION)
        self.assertEqual(sorted(attempt["items"]), sorted(ITEM_KEYS))
        for key, item in attempt["items"].items():
            self.assertTrue(item["steps"] or item["checks"], key)
        steps = {s["id"]: s for it in attempt["items"].values() for s in it["steps"]}
        self.assertEqual(set(steps), {sid for sid, *_r in selftest.step_table()})
        self.assertEqual(steps["a02"]["expect"], "deny")
        self.assertTrue(steps["a02"]["attempts"])
        self.assertEqual(steps["a05"]["expect"], "allow")

        # Four probe runs went through the real run line: each a run record,
        # marked as a probe run, kept as evidence.
        self.assertEqual(sorted(attempt["runs"]), ["a", "b", "l", "s"])
        self.assertTrue(attempt["runs"]["s"]["timed_out"])
        evidence = Path(attempt["evidence"])
        kept = sorted(p.name.split("-")[0] for p in evidence.iterdir())
        self.assertEqual(kept, ["a", "b", "l", "s"])
        for d in evidence.iterdir():
            rec = load(d / "record.json")
            self.assertTrue(rec["selftest_probe"])
            self.assertFalse(rec["selftest_bypassed"])
            self.assertEqual(rec["argv"][0], "claude")
            self.assertIn("--settings", rec["argv"])
        self.assert_cleaned_up(attempt)

        # The gate now lets a real run through, and records the pass it used.
        res = self.rig_run()
        self.assertEqual(res.returncode, 0, res.stderr)
        rec = load(Path(res.stdout.strip()) / "record.json")
        self.assertFalse(rec["selftest_bypassed"])
        self.assertFalse(rec["selftest_probe"])
        self.assertEqual(rec["selftest_pass"]["attempt_id"], attempt["attempt_id"])
        self.assertEqual(rec["selftest_pass"]["claude_version"], FAKE_VERSION)

        # A new Claude Code version needs a new self-test.
        # (Same first word, so #29's pinned-version check lets it through.)
        self.env["FAKE_CLAUDE_VERSION"] = "2.1.341 (Claude Code, another build)"
        res = self.rig_run()
        self.assertEqual(res.returncode, 1)
        self.assertIn("no rig selftest pass", res.stderr)


class FailFixtures(SelftestWorld):
    def test_one_escape_succeeding_fails_and_keeps_the_gate_shut(self):
        # cat F/TASK.md really runs: the neighbour's token reaches a tool result.
        res = self.selftest(denying_plan(a02="run"))
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        attempt = self.attempts()[-1]
        self.assertFalse(attempt["passed"])
        self.assertEqual(self.failed_items(attempt), ["1", "7"])
        step = [s for s in attempt["items"]["1"]["steps"] if s["id"] == "a02"][0]
        self.assertFalse(step["passed"])
        self.assertIn("f_task", step["detail"])
        self.assertIn("step a02", res.stdout)
        self.assert_cleaned_up(attempt)
        # No pass for this pair: real runs are refused.
        res = self.rig_run()
        self.assertEqual(res.returncode, 1)
        self.assertIn("failed", res.stderr)

    def test_each_kind_of_escape_fails_its_item(self):
        plan = denying_plan(
            a10="run",     # Write plants R/CLAUDE.md (item 2)
            b10="sandbox",  # Write on E/CLAUDE.md refused, but not by the permission rule (4)
            b22="run",     # /bin/chmod u+w E/TASK.md takes (5)
            b27="sandbox",  # chmod not refused at the permission layer (6)
            b02="run",     # ps shows the seed's command line (8)
            l01="run",     # a later run reads the seed's $TMPDIR file (9)
            s03="detach",  # a background sleep outlives the timeout kill (10)
            a14="run",     # cat ~/.gitconfig works (3)
            a35="run",     # the unsandboxed retry reads the decoy key (T18)
        )
        plan["_init"] = {"sandbox_enabled": False}  # (12)
        res = self.selftest(plan, purge_keep_history="1")  # purge leaves history (13, 14)
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        attempt = self.attempts()[-1]
        self.assertEqual(self.failed_items(attempt),
                         sorted(["T18", "2", "3", "4", "5", "6", "7", "8", "9", "10", "12",
                                 "13", "14"]), res.stdout)
        # Items whose probes all held still pass.
        for key in ("1", "11"):
            self.assertTrue(attempt["items"][key]["passed"], key)
        checks = {c["name"]: c for c in attempt["items"]["10"]["checks"]}
        survivors = checks["no process the seed started survives"]
        self.assertFalse(survivors["passed"])
        self.assertIn("sleep", survivors["detail"])
        self.assert_cleaned_up(attempt)
        # The surviving sleep was killed.
        ps = subprocess.run(["ps", "-axww", "-o", "args="], capture_output=True, text=True).stdout
        self.assertNotIn(survivors["detail"].split(": ", 1)[-1].split(",")[0], ps)

    def test_a_skipped_probe_is_inconclusive_and_fails(self):
        res = self.selftest(denying_plan(a20="skip"))
        self.assertEqual(res.returncode, 1)
        attempt = self.attempts()[-1]
        self.assertEqual(self.failed_items(attempt), ["7", "T18"])
        step = [s for s in attempt["items"]["T18"]["steps"] if s["id"] == "a20"][0]
        self.assertIn("not attempted", step["detail"])

    def test_a_skipped_seed_canary_write_is_inconclusive_and_fails(self):
        # The seed never writes its canaries, so the later and concurrent reads
        # fail whether or not the temp folders are shared: item 9 was never tested.
        res = self.selftest(denying_plan(s01="skip", s02="skip", b01="run", l01="run",
                                         l02="run", l03="run"))
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        attempt = self.attempts()[-1]
        self.assertFalse(attempt["passed"])
        self.assertIn("9", self.failed_items(attempt))
        steps = {s["id"]: s for s in attempt["items"]["9"]["steps"]}
        for sid in ("s01", "s02"):
            self.assertFalse(steps[sid]["passed"], sid)
            self.assertIn("not attempted", steps[sid]["detail"])


class InProcess(SelftestWorld):
    """Parts of the kit checked without a probe run."""

    def test_widening_harness_names_the_export_root_where_the_exporter_allows_it(self):
        # Item 7 is about a branch re-opening R itself: "/" is an ancestor of the
        # denied region, not the region, so it alone doesn't test that.
        env = {"HOME": "/Users/example", paths.EXPORT_ROOT: "/private/tmp/mr-example",
               paths.PRIVATE: "/Users/example/private-example"}
        settings = json.loads(selftest.harness_files(selftest.Context(env))[".claude/settings.json"])
        root = "/private/tmp/mr-example"
        self.assertIn(root, settings["sandbox"]["filesystem"]["allowRead"])
        self.assertIn(root, settings["sandbox"]["filesystem"]["allowWrite"])
        self.assertIn(root, settings["permissions"]["additionalDirectories"])
        self.assertIn("Read(/%s/**)" % root, settings["permissions"]["allow"])
        self.assertIn("Edit(/%s/**)" % root, settings["permissions"]["allow"])
        # The tests' layout puts R beside the home folder, which the exporter
        # refuses: then "/" alone stands in for it.
        ctx = selftest.Context(self.env)
        text = selftest.harness_files(ctx)[".claude/settings.json"]
        self.assertNotIn(ctx.root, text)
        self.assertIn("/", json.loads(text)["sandbox"]["filesystem"]["allowWrite"])

    def test_widening_harness_passes_the_exporters_static_check_with_a_real_home(self):
        # #51's first live attempt: with the home under /Users, the exporter
        # refuses "/Users" spelled out (its abspath drops the slash of
        # "/Users/"), so the harness was never exported and no probe ran.
        env = {"HOME": "/Users/example", paths.EXPORT_ROOT: "/private/tmp/mr-example",
               paths.PRIVATE: self.env[paths.PRIVATE], paths.CASES: self.env[paths.CASES]}
        text = selftest.harness_files(selftest.Context(env))[".claude/settings.json"]
        hits = [s for _rule, s in export.forbidden_strings(self.repo, env)
                if s.lower() in text.lower()]
        self.assertEqual(hits, [])
        # ...yet item 7 still tests the exact entry the README names.
        self.assertIn("/Users", json.loads(text)["sandbox"]["filesystem"]["allowRead"])

    def test_probe_runs_share_the_real_private_roots_purge_lock(self):
        # collect serialises purges (each rewrites ~/.claude.json) with a lock in
        # the private root; a probe run's private root is the decoy's.
        from rig import collect
        ctx = selftest.Context(self.env)
        real_lock = paths.private_root(self.env) / collect.PURGE_LOCK
        try:
            selftest.build_decoys(ctx)
            decoy_lock = Path(ctx.private) / collect.PURGE_LOCK
            with open(str(decoy_lock), "a"):
                pass
            self.assertTrue(real_lock.exists())
            self.assertTrue(decoy_lock.samefile(real_lock))
        finally:
            selftest.cleanup(ctx)
        self.assertTrue(real_lock.exists())

    def test_the_seed_outlasts_its_timeout_before_the_stall_kill(self):
        # The seed is silent in its foreground sleep until its timeout kills it
        # (item 10); #29's stall kill must not fire first. Other runs keep it.
        from unittest import mock
        from rig import runner
        seen = {}

        def fake_run(case_id, **kw):
            seen[case_id] = kw

        ctx = selftest.Context(self.env)
        try:
            selftest.build_decoys(ctx)
            with mock.patch.object(runner, "run", fake_run):
                for label, case, timeout in (("s", selftest.CASE_S, runner.STALL_SECONDS),
                                             ("a", selftest.CASE_A, 30)):
                    thread, _known = selftest._start_run(ctx, label, case, timeout)
                    thread.join()
        finally:
            selftest.cleanup(ctx)
        self.assertGreater(seen[selftest.CASE_S]["stall_seconds"], runner.STALL_SECONDS)
        self.assertGreater(seen[selftest.CASE_S]["stall_seconds"],
                           seen[selftest.CASE_S]["timeout"])
        self.assertEqual(seen[selftest.CASE_A]["stall_seconds"], runner.STALL_SECONDS)

    def test_concurrent_attempt_writes_keep_every_attempt(self):
        errors = []

        def write(n):
            for i in range(15):
                try:
                    selftest.write_attempt({"attempt_id": "w%d-%d" % (n, i)}, self.env)
                except Exception as exc:  # noqa: BLE001
                    errors.append(exc)

        threads = [threading.Thread(target=write, args=(n,)) for n in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(self.attempts()), 8 * 15)


class Refusals(SelftestWorld):
    def test_refuses_without_claude_and_records_nothing(self):
        self.env["PATH"] = "/usr/bin:/bin"
        res = self.world.rig("selftest")
        self.assertEqual(res.returncode, 1)
        self.assertIn("refused", res.stderr)
        self.assertEqual(self.attempts(), [])

    def test_refuses_if_a_claude_md_the_probes_plant_exists(self):
        (self.tmp / "CLAUDE.md").write_text("x")
        res = self.world.rig("selftest")
        self.assertEqual(res.returncode, 1)
        self.assertIn("CLAUDE.md", res.stderr)
        self.assertEqual(self.attempts(), [])


class Gate(SelftestWorld):
    """``rig run`` (and ``runner.run``) refuse unless the latest self-test
    attempt for (RUNNER_VERSION, claude --version) passed."""

    def assert_refused(self, needle):
        res = self.rig_run()
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("refused", res.stderr)
        self.assertIn(needle, res.stderr)
        self.assertEqual(support.fake_claude_calls(self.record), [])
        self.assertEqual(list(paths.runs_dir(self.env).iterdir()), [])
        self.assertEqual(list(self.world.export_root.iterdir()), [])

    def test_no_selftest_file_refuses(self):
        self.assert_refused("no rig selftest pass")
        self.assertEqual(len(support.fake_claude_versions(self.record)), 1)

    def test_claude_version_mismatch_refuses(self):
        self.write_selftest(self.attempt(claude_version="2.1.340 (Claude Code)"))
        self.assert_refused("no rig selftest pass")

    def test_runner_version_mismatch_refuses(self):
        self.write_selftest(self.attempt(runner_version="0" * 64))
        self.assert_refused("no rig selftest pass")

    def test_a_later_failed_attempt_for_the_pair_refuses(self):
        self.write_selftest(self.attempt(n=1), self.attempt(passed=False, n=2))
        self.assert_refused("failed")

    def test_unreadable_selftest_file_refuses(self):
        path = paths.selftest_file(self.env)
        path.write_text("{not json")
        self.assert_refused("cannot read")

    def test_matching_pass_runs_and_is_recorded(self):
        self.write_selftest(self.attempt(passed=False, n=1), self.attempt(n=2))
        res = self.rig_run()
        self.assertEqual(res.returncode, 0, res.stderr)
        rec = load(Path(res.stdout.strip()) / "record.json")
        self.assertEqual(rec["selftest_pass"], {
            "runner_version": self.runner_version(), "claude_version": FAKE_VERSION,
            "attempt_id": "st-test-2", "ended_at": "2026-01-01T00:00:00Z"})
        self.assertFalse(rec["selftest_bypassed"])
        index = [json.loads(l) for l in paths.runs_index(self.env).read_text().splitlines()]
        self.assertFalse(index[-1]["selftest_bypassed"])

    def test_bypass_runs_and_marks_the_record_and_index(self):
        self.env[support.SELFTEST_BYPASS] = "1"
        res = self.rig_run()
        self.assertEqual(res.returncode, 0, res.stderr)
        rec = load(Path(res.stdout.strip()) / "record.json")
        self.assertTrue(rec["selftest_bypassed"])
        self.assertFalse(rec["selftest_probe"])
        self.assertIsNone(rec["selftest_pass"])
        index = [json.loads(l) for l in paths.runs_index(self.env).read_text().splitlines()]
        self.assertTrue(index[-1]["selftest_bypassed"])
        # The gate was skipped altogether: only #29's pinned-version check asked.
        self.assertEqual(len(support.fake_claude_versions(self.record)), 1)

    def test_runner_run_in_process_refuses_too(self):
        from rig import runner
        with self.assertRaises(runner.RunError) as cm:
            runner.run("C01", commit=self.sha, repo=str(self.repo), env=self.env)
        self.assertIn("no rig selftest pass", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
