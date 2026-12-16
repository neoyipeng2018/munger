"""Automatic re-run of discarded runs (#30; #20 story 16).

A run the validity classifier (#29) discards (``unclean`` or
``infra_failed``) is re-run in the same **slot**, at most
``rerun.MAX_ATTEMPTS`` (3) attempts in all. The discarded run's directory and
record stay as they were; the replacement's ``record.json`` (and its index
line) carries ``replaces_run_id`` and ``replaces_reason``. Valid runs, flagged
ones included (``max_turns``, ``no_verdict``, ``addition_error``), are never
re-run.

The tests drive ``rig run --rerun`` and ``rerun.run_slot`` against the fake
``claude``; ``FAKE_CLAUDE_SEQUENCE`` gives each successive call its own
settings (an infra-failed call, then a clean one).
"""

import json
import os
import subprocess
import unittest
from pathlib import Path

import support
from test_run_record import ANSWER, RecordBase, load

from rig import index, paths

# Calls that the classifier discards. No stdout at all: no init and no result
# event, so infra_failed (init checks are skipped without an init event).
INFRA = {"fixture": None, "exit": 1}
INFRA_CHECKS = ["init_event", "result_event"]
# TASK.md's mode changed: unclean on file_modes.
UNCLEAN = {"chmod": {"TASK.md": 0o644}}


def failed(rec):
    return sorted(c["name"] for c in rec["validity"]["checks"] if c["result"] == "fail")


class RerunBase(RecordBase):
    def setUp(self):
        super().setUp()
        self.clean = dict(fixture="read_all", session="read_all", answer=ANSWER)

    def install(self, sequence=None, **fake):
        settings = dict(self.clean)
        settings.update(fake)
        support.install_fake_claude(self.env, self.record, sequence=sequence, **settings)

    def rerun(self, *extra):
        return self.rig_run("--rerun", *extra, timeout=180)

    def records(self):
        """Every run's record.json, oldest first (by the index's order)."""
        return [load(paths.run_record_file(paths.run_dir(rid, self.env)))
                for rid in index.latest(self.env)]


class FakeSequence(RerunBase):
    """The test seam: FAKE_CLAUDE_SEQUENCE overrides the settings call by call."""

    def test_each_call_takes_its_own_overrides_then_the_base_settings(self):
        self.install(sequence=[INFRA, {"answer": "second\n"}])
        for _ in range(3):
            self.rig_run()
        recs = self.records()
        self.assertEqual([r["disposition"] for r in recs], ["infra_failed", "valid", "valid"])
        self.assertEqual([r["exit_code"] for r in recs], [1, 0, 0])
        self.assertEqual((paths.run_dir(recs[1]["run_id"], self.env) / "answer.md")
                         .read_text(encoding="utf-8"), "second\n")
        self.assertEqual((paths.run_dir(recs[2]["run_id"], self.env) / "answer.md")
                         .read_text(encoding="utf-8"), ANSWER)


class ReplacesADiscardedRun(RerunBase):
    def test_infra_failed_then_clean_gives_one_valid_run_replacing_the_first(self):
        self.install(sequence=[INFRA])
        res = self.rerun()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        first, second = self.records()
        # The discarded run stays on disk with its disposition, untouched.
        self.assertEqual(first["disposition"], "infra_failed")
        self.assertEqual(failed(first), INFRA_CHECKS)
        self.assertIsNone(first["replaces_run_id"])
        self.assertIsNone(first["replaces_reason"])
        self.assertTrue((paths.run_dir(first["run_id"], self.env) / "transcript.jsonl").is_file())
        # The replacement names it and copies the reason.
        self.assertEqual(second["disposition"], "valid")
        self.assertEqual(second["replaces_run_id"], first["run_id"])
        self.assertEqual(second["replaces_reason"],
                         {"disposition": "infra_failed", "failed_checks": INFRA_CHECKS})
        # stdout is the slot's run: the valid one.
        self.assertEqual(Path(res.stdout.strip()), paths.run_dir(second["run_id"], self.env))
        self.assertIn(first["run_id"], res.stderr)
        self.assertIn("infra_failed", res.stderr)
        self.assertEqual(len(self.calls()), 2)

    def test_the_index_carries_the_replacement_and_the_reason(self):
        self.install(sequence=[INFRA])
        self.assertEqual(self.rerun().returncode, 0)
        latest = list(index.latest(self.env).values())
        self.assertEqual([l["disposition"] for l in latest], ["infra_failed", "valid"])
        self.assertIsNone(latest[0]["replaces_run_id"])
        self.assertIsNone(latest[0]["replaces_reason"])
        self.assertEqual(latest[1]["replaces_run_id"], latest[0]["run_id"])
        self.assertEqual(latest[1]["replaces_reason"],
                         {"disposition": "infra_failed", "failed_checks": INFRA_CHECKS})

    def test_an_unclean_run_is_replaced_too(self):
        self.install(sequence=[UNCLEAN])
        res = self.rerun()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        first, second = self.records()
        self.assertEqual(first["disposition"], "unclean")
        self.assertEqual(second["disposition"], "valid")
        self.assertEqual(second["replaces_reason"],
                         {"disposition": "unclean", "failed_checks": ["file_modes"]})

    def test_replacements_chain_to_the_previous_attempt(self):
        self.install(sequence=[INFRA, UNCLEAN])
        res = self.rerun()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        a, b, c = self.records()
        self.assertEqual([r["disposition"] for r in (a, b, c)], ["infra_failed", "unclean", "valid"])
        self.assertIsNone(a["replaces_run_id"])
        self.assertEqual(b["replaces_run_id"], a["run_id"])
        self.assertEqual(c["replaces_run_id"], b["run_id"])
        self.assertEqual(c["replaces_reason"]["disposition"], "unclean")


class RefusedPartWay(RerunBase):
    """A refusal after the slot's first attempt: the attempts already made
    are not lost (#41 records them in the arm's run list)."""

    # The second `claude --version` (the second attempt's pre-run check)
    # reports another version: that attempt is refused before it runs.
    SECOND_REFUSED = [None, "9.9.9 (Claude Code)"]

    def test_rig_run_names_the_earlier_attempts_before_the_refusal(self):
        self.install(sequence=[INFRA], version_sequence=self.SECOND_REFUSED)
        res = self.rerun()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(len(self.calls()), 1)
        (a,) = self.records()
        self.assertEqual(a["disposition"], "infra_failed")
        self.assertEqual(res.stdout, "")
        named = res.stderr.find(a["run_id"])
        self.assertNotEqual(named, -1, res.stderr)
        self.assertIn("discarded", res.stderr)
        self.assertLess(named, res.stderr.index("refused"), res.stderr)

    def test_run_slot_attaches_the_attempts_to_the_error(self):
        from rig import rerun, runner
        self.install(sequence=[INFRA], version_sequence=self.SECOND_REFUSED)
        with self.assertRaises(runner.RunError) as cm:
            rerun.run_slot("C01", "main", repo=self.repo, env=self.env)
        (a,) = self.records()
        self.assertEqual([t.run_id for t in cm.exception.attempts], [a["run_id"]])
        self.assertEqual(cm.exception.attempts[0].disposition, "infra_failed")

    def test_prior_attempts_are_attached_too(self):
        from rig import rerun, runner
        # Version calls: a's own run, then the resumed slot's first attempt (b), then c.
        self.install(sequence=[INFRA, INFRA], version_sequence=[None, None, "9.9.9 (Claude Code)"])
        self.rig_run()
        (a,) = self.records()
        with self.assertRaises(runner.RunError) as cm:
            rerun.run_slot("C01", "main", repo=self.repo, env=self.env, prior=[a["run_id"]])
        a, b = self.records()
        self.assertEqual([t.run_id for t in cm.exception.attempts], [a["run_id"], b["run_id"]])

    def test_a_refusal_before_any_attempt_carries_none(self):
        from rig import rerun, runner
        self.install(version="9.9.9 (Claude Code)")
        with self.assertRaises(runner.RunError) as cm:
            rerun.run_slot("C01", "main", repo=self.repo, env=self.env)
        self.assertEqual(cm.exception.attempts, [])


class GivesUp(RerunBase):
    def test_three_failures_stop_the_slot_with_a_clear_report(self):
        self.install(sequence=[INFRA, INFRA, INFRA, {}])
        res = self.rerun()
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertEqual(len(self.calls()), 3, "at most 3 attempts")
        recs = self.records()
        self.assertEqual([r["disposition"] for r in recs], ["infra_failed"] * 3)
        self.assertEqual([r["replaces_run_id"] for r in recs],
                         [None, recs[0]["run_id"], recs[1]["run_id"]])
        self.assertEqual(res.stdout, "", "no valid run to print")
        self.assertIn("no valid run after 3 attempts", res.stderr)
        for rec in recs:
            self.assertIn(rec["run_id"], res.stderr)
        self.assertIn("init_event", res.stderr)


class NeverReRun(RerunBase):
    """Story 17: flagged runs are valid and scored as they stand."""

    def assert_one_valid_run(self, res, flag):
        self.assertEqual(len(self.calls()), 1)
        (rec,) = self.records()
        self.assertEqual(rec["disposition"], "valid")
        self.assertIn(flag, rec["validity"]["flags"])
        self.assertIsNone(rec["replaces_run_id"])
        self.assertEqual(Path(res.stdout.strip()), paths.run_dir(rec["run_id"], self.env))

    def test_a_clean_run_runs_once(self):
        self.install(sequence=[{}, INFRA])
        res = self.rerun()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(len(self.calls()), 1)
        self.assertEqual(self.records()[0]["disposition"], "valid")

    def test_max_turns(self):
        events = [json.loads(l) for l in (support.REPO_ROOT / "tests" / "fixtures" / "transcripts"
                                          / "stream-json" / "read_all.jsonl")
                  .read_text(encoding="utf-8").splitlines() if l.strip()]
        events[-1].update({"subtype": "error_max_turns", "is_error": True})
        fixture = self.tmp / "max_turns.jsonl"
        fixture.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
        self.install(sequence=[{"fixture": str(fixture)}, INFRA])
        self.assert_one_valid_run(self.rerun(), "max_turns")

    def test_no_verdict(self):
        self.install(sequence=[{"answer": None}, INFRA])
        self.assert_one_valid_run(self.rerun(), "no_verdict")

    def test_addition_error(self):
        log = '{"ts": "2026-01-01T00:00:00Z", "mechanism": "hook", "event": "Stop", "action": "error"}\n'
        self.install(sequence=[{"addition_log": log}, INFRA])
        self.assert_one_valid_run(self.rerun(), "addition_error")

    def test_plain_rig_run_does_not_re_run(self):
        self.install(sequence=[INFRA])
        res = self.rig_run()
        self.assertEqual(res.returncode, 1)
        self.assertEqual(len(self.calls()), 1)
        self.assertEqual([r["disposition"] for r in self.records()], ["infra_failed"])

    def test_a_refusal_is_not_an_attempt(self):
        self.install(version="9.9.9 (Claude Code)")
        res = self.rerun()
        self.assertEqual(res.returncode, 1)
        self.assertIn("refused", res.stderr)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.run_dirs(), [])


class ResumeASlot(RerunBase):
    """``rerun.run_slot(..., prior=[...])``: a slot picked up again (#41's
    resume) counts its earlier attempts and chains from the last one."""

    def slot(self, prior=()):
        from rig import rerun
        return rerun.run_slot("C01", "main", repo=self.repo, env=self.env, prior=prior)

    def test_a_resumed_slot_continues_from_its_last_discarded_attempt(self):
        self.install(sequence=[INFRA])
        self.rig_run()
        (a,) = self.records()
        result = self.slot(prior=[a["run_id"]])
        self.assertEqual([t.run_id for t in result.attempts][0], a["run_id"])
        self.assertEqual(len(result.attempts), 2)
        self.assertEqual(result.valid.run_id, result.attempts[-1].run_id)
        b = load(paths.run_record_file(result.valid.run_dir))
        self.assertEqual(b["replaces_run_id"], a["run_id"])
        self.assertEqual(b["replaces_reason"],
                         {"disposition": "infra_failed", "failed_checks": INFRA_CHECKS})
        self.assertEqual(len(self.calls()), 2)

    def chain(self, n):
        """``n`` discarded (infra-failed) attempts of one slot, each replacing
        the one before, as run_slot leaves them; their run IDs, oldest first."""
        from rig import runner
        self.install(sequence=[INFRA] * n)
        ids, replaces = [], {}
        for _ in range(n):
            res = runner.run("C01", "main", repo=self.repo, env=self.env, **replaces)
            self.assertEqual(res.disposition, "infra_failed")
            ids.append(res.run_id)
            replaces = {"replaces_run_id": res.run_id,
                        "replaces_reason": {"disposition": res.disposition,
                                            "failed_checks": list(res.failed_checks)}}
        return ids

    def test_a_slot_with_three_discarded_attempts_runs_nothing(self):
        ids = self.chain(3)
        result = self.slot(prior=ids)
        self.assertIsNone(result.valid)
        self.assertTrue(result.exhausted)
        self.assertEqual([t.run_id for t in result.attempts], ids)
        self.assertEqual(len(self.calls()), 3)

    def test_a_slot_that_already_has_a_valid_run_runs_nothing(self):
        self.install()
        self.rig_run()
        (a,) = self.records()
        result = self.slot(prior=[a["run_id"]])
        self.assertEqual(result.valid.run_id, a["run_id"])
        self.assertFalse(result.exhausted)
        self.assertEqual(len(self.calls()), 1)

    def test_an_unknown_prior_run_is_refused(self):
        from rig import rerun
        self.install()
        with self.assertRaises(rerun.RerunError):
            self.slot(prior=["r20260101T000000Z-deadbeef"])
        self.assertEqual(self.calls(), [])

    def test_the_runner_wants_both_replacement_fields_or_neither(self):
        from rig import runner
        self.install()
        for kw in ({"replaces_run_id": "r20260101T000000Z-deadbeef"},
                   {"replaces_reason": {"disposition": "unclean", "failed_checks": []}}):
            with self.assertRaises(runner.RunError):
                runner.run("C01", "main", repo=self.repo, env=self.env, **kw)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.run_dirs(), [])

    def assert_refused_prior(self, prior, branch="main", **run_kwargs):
        from rig import rerun
        before = len(self.calls())
        with self.assertRaises(rerun.RerunError):
            rerun.run_slot("C01", branch, repo=self.repo, env=self.env, prior=prior,
                           **run_kwargs)
        self.assertEqual(len(self.calls()), before, "nothing runs")

    def test_priors_out_of_order_are_refused(self):
        # Else the next attempt would replace a, not b: a fork in the chain.
        a, b = self.chain(2)
        self.assert_refused_prior([b, a])

    def test_a_prior_list_missing_the_slots_first_attempts_is_refused(self):
        # b replaces a: given b alone, the slot would get 2 more attempts, 4 in all.
        a, b = self.chain(2)
        self.assert_refused_prior([b])

    def test_a_repeated_prior_is_refused(self):
        (a,) = self.chain(1)
        self.assert_refused_prior([a, a])

    def test_a_prior_run_of_another_slot_is_refused(self):
        # a was a plain run (no experiment, arm or run number): not this slot.
        (a,) = self.chain(1)
        self.assert_refused_prior([a], run_number=2)
        self.assert_refused_prior([a], experiment="001-x", arm="baseline")

    def test_a_prior_run_of_another_branch_is_refused(self):
        # a ran main's harness by branch; this slot runs a pinned commit (#41's baseline).
        (a,) = self.chain(1)
        self.assert_refused_prior([a], branch=None, commit=self.sha)

    def test_a_prior_run_of_another_case_is_refused(self):
        from rig import rerun
        self.install(sequence=[INFRA])
        self.rig_run(case="C02")
        (other,) = self.records()
        with self.assertRaises(rerun.RerunError):
            self.slot(prior=[other["run_id"]])
        self.assertEqual(len(self.calls()), 1)


if __name__ == "__main__":
    unittest.main()
