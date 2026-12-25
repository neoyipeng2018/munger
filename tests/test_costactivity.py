"""Cost and addition activity in the final reporter (#50; #20 stories 27, 73).

The stage tests run real arms and ``confirm`` against the fake ``claude``, as
test_final.py does, then give some runs activity and telemetry by editing
their ``record.json`` (the fake can't make one arm fire a hook and not the
other). Every run replays the ``own_text`` fixture: its result says
$0.05, 4 turns, 9000 input and 700 output tokens. ``FAKE_CLAUDE_READS``
inserts each read as a ``cat`` of the whole report in its own main-agent
message: a treatment run reads reports 1, 2, 3 in messages 1, 2, 3; a
baseline run reads 1 and 2.

The in-process tests call ``costactivity.named_reports`` on hand-written
transcripts (as test_fullread.py calls the full-read diagnostic) for the
cases the fake can't produce: a sensor-only read, a subagent's read.
"""

import contextlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support
from test_final import FinalWorld
from test_freeze import FILES, RESULT, RESULTS_PUBLIC
from test_lock import EXP

from rig import costactivity, final, leak, paths

HOOK_MESSAGE = ("Before giving your verdict, read these in full: the notes to the accounts "
                "and anything else you skipped so far")
STOP_STREAM = {"ts": "2026-01-01T00:00:00Z", "mechanism": "hook", "event": "Stop",
               "action": "block", "items": [], "source": "stream", "message": HOOK_MESSAGE}
NEW_KEYS = ("cost_activity", "cost", "per_run", "run_number", "cost_usd", "turns",
            "input_tokens", "output_tokens", "cache_read_input_tokens",
            "cache_creation_input_tokens", "runs_without_cost", "total", "mean", "median",
            "served_effort", "activity", "runs_with_firings", "firings", "mechanism", "event",
            "action", "source", "named", "firings_naming_items", "items", "report_items",
            "other_items", "named_reports", "read_after", "full_read_after", "not_read_after",
            "timing_unknown", "read_how", "tool", "baseline_check", "checked",
            "treatment_mechanism", "baseline_firings", "runs_checked")


def stop(turn_index):
    return dict(STOP_STREAM, turn_index=turn_index)


def logged(items, turn_index=None):
    return {"ts": None, "mechanism": "hook", "event": "Stop", "action": "block",
            "items": items, "turn_index": turn_index, "source": "addition_log",
            "message": None}


def subagent_call(turn_index):
    return {"ts": "2026-01-01T00:00:00Z", "mechanism": "subagent", "event": "Task",
            "action": "context", "items": ["general-purpose"], "turn_index": turn_index,
            "source": "stream", "message": None}


class CostActivityWorld(FinalWorld):
    def edit_runs(self, stack, changes):
        """``changes``: ``{(arm, case, run number): change(record)}``, applied
        for the rest of ``stack``."""
        for (arm, case, k), change in changes.items():
            stack.enter_context(self.edited_record(self.main_run(arm, case, k), change))

    def assert_public_keys_allowed(self, value):
        """Every key under ``cost_activity`` is in leak.PUBLIC_JSON_KEYS (or a
        report-position data key)."""
        if isinstance(value, dict):
            for k, v in value.items():
                if not (k.isdigit() or k in leak.PUBLIC_JSON_KEYS):
                    self.fail("%r is not in leak.PUBLIC_JSON_KEYS" % k)
                self.assert_public_keys_allowed(v)
        elif isinstance(value, list):
            for v in value:
                self.assert_public_keys_allowed(v)


def set_activity(*entries):
    def change(record):
        record["activity"] = [dict(e) for e in entries]
    return change


def doc(name):
    return "documents/" + name


class Diagnostics(CostActivityWorld):
    # Treatment activity (reads: report 1 in message 1, 2 in 2, 3 in 3):
    # - C01 run 1: the Stop hook at turn 0 and its log line naming report 3
    #   (paired: turn 0): read afterwards, in full, by Bash.
    # - C01 run 2: a log line with turn_index 3 naming report 3 and a file that
    #   is not a report: nothing is read after message 3.
    # - C02 run 1: two log lines naming report 3 and no stream firing: they
    #   can't be paired, so the timing is unknown.
    # - C02 run 2: the hook at turn 2 and its line naming reports 3 and 1:
    #   3 is read afterwards (message 3), 1 was read before (message 1).
    # Baseline: C04 run 1 starts a subagent (the agent's own call: not the
    # treatment's mechanism, so no refusal).
    # Cost: treatment C01 run 1 says $0.25 and 10 turns; all else $0.05, 4.

    def test_cost_activity_and_what_the_firings_named(self):
        self.through_confirm()

        def costly(record):
            record["telemetry"]["total_cost_usd"] = 0.25
            record["telemetry"]["turns"] = 10

        def both(*changes):
            def change(record):
                for c in changes:
                    c(record)
            return change

        changes = {
            ("treatment", "C01", 1): both(set_activity(stop(0), logged([doc(FILES[2])])),
                                          costly),
            ("treatment", "C01", 2): set_activity(logged([FILES[2], "notes.txt"], 3)),
            ("treatment", "C02", 1): set_activity(logged([FILES[2]]), logged([FILES[2]])),
            ("treatment", "C02", 2): set_activity(stop(2), logged([FILES[2], FILES[0]])),
            ("baseline", "C04", 1): set_activity(subagent_call(1)),
        }
        with contextlib.ExitStack() as stack:
            self.edit_runs(stack, changes)
            self.ok_final()
            pub = self.public()
            text = self.result_md()
            private = self.final_results()

        ca = pub["cost_activity"]
        self.assert_public_keys_allowed(ca)
        for key in NEW_KEYS:
            self.assertIn(key, leak.PUBLIC_JSON_KEYS)

        # Cost per arm and per run (main runs: 6 cases x 2).
        base, treat = ca["cost"]["baseline"], ca["cost"]["treatment"]
        self.assertEqual((base["runs"], treat["runs"]), (12, 12))
        self.assertEqual((base["runs_without_cost"], treat["runs_without_cost"]), (0, 0))
        self.assertAlmostEqual(base["total"]["cost_usd"], 0.60)
        self.assertAlmostEqual(base["mean"]["cost_usd"], 0.05)
        self.assertAlmostEqual(treat["total"]["cost_usd"], 0.80)
        self.assertAlmostEqual(treat["mean"]["cost_usd"], 0.80 / 12)
        self.assertAlmostEqual(treat["median"]["cost_usd"], 0.05)
        self.assertAlmostEqual(treat["mean"]["turns"], 4.5)
        self.assertEqual(base["total"]["input_tokens"], 12 * 9000)
        self.assertEqual(base["mean"]["output_tokens"], 700)
        self.assertEqual(base["total"]["cache_read_input_tokens"], 0)
        rows = {(r["case"], r["run_number"]): r for r in ca["per_run"]["treatment"]}
        self.assertEqual(len(rows), 12)
        self.assertEqual((rows[("C01", 1)]["cost_usd"], rows[("C01", 1)]["turns"]), (0.25, 10))
        self.assertEqual((rows[("C01", 2)]["cost_usd"], rows[("C01", 2)]["turns"]), (0.05, 4))
        self.assertEqual(ca["served_effort"], {"baseline": [], "treatment": []})

        # Firings: one stream firing and one log line describe one hook firing.
        self.assertEqual(ca["activity"]["treatment"], {
            "runs_with_firings": 4,
            "firings": [{"mechanism": "hook", "event": "Stop", "action": "block",
                         "source": "addition_log", "count": 5},
                        {"mechanism": "hook", "event": "Stop", "action": "block",
                         "source": "stream", "count": 2}]})
        self.assertEqual(ca["activity"]["baseline"], {
            "runs_with_firings": 1,
            "firings": [{"mechanism": "subagent", "event": "Task", "action": "context",
                         "source": "stream", "count": 1}]})
        self.assertEqual(ca["baseline_check"], {
            "checked": True, "treatment_mechanism": [{"mechanism": "hook", "event": "Stop"}],
            "baseline_firings": 0, "runs_checked": {"baseline": 12, "treatment": 12}})

        # What they named, and what was read afterwards.
        self.assertEqual(ca["named"]["treatment"], {
            "firings_naming_items": 5, "items": 7, "report_items": 6, "other_items": 1,
            "named_reports": 5, "read_after": 2, "full_read_after": 2, "not_read_after": 2,
            "timing_unknown": 1, "read_how": [{"tool": "Bash", "count": 2}],
            "by_position": {"1": {"named_reports": 1, "read_after": 0, "full_read_after": 0},
                            "3": {"named_reports": 4, "read_after": 2,
                                  "full_read_after": 2}}})
        self.assertEqual(ca["named"]["baseline"]["report_items"], 0)

        # RESULT.md: the section, and never a hook message or a report name.
        self.assertIn("<!-- generated: cost-activity -->", text)
        self.assertIn("## Cost and activity", text)
        self.assertIn("| treatment | 12 | $0.8000 | $0.0667 | $0.0500 | 4.5 |", text)
        self.assertIn("| C01 | 1 | $0.0500, 4 turns | $0.2500, 10 turns |", text)
        self.assertIn("Baseline check: the treatment's mechanism (hook Stop) fired 0 times in "
                      "the baseline's 12 scored runs.", text)
        self.assertIn("Firings that named something: 5, naming 7 items (6 reports, 1 other).",
                      text)
        self.assertIn("read afterwards 2 (in full 2), not read afterwards 2, timing unknown 1",
                      text)
        self.assertIn("| 3 | 4 | 2 | 2 |", text)
        public_text = text + (self.repo / RESULTS_PUBLIC).read_text(encoding="utf-8")
        self.assertNotIn("Before giving your verdict", public_text)
        self.assertNotIn("notes.txt", public_text)
        for name in FILES:
            self.assertNotIn(name.rsplit(".", 1)[0], public_text)

        # Private: real run IDs and report names.
        runs = {(r["arm"], r["case_id"], r["run_number"]): r
                for r in private["cost_activity"]["runs"]}
        c02 = runs[("treatment", "C02", 2)]
        self.assertEqual(c02["run_id"], self.main_run("treatment", "C02", 2))
        self.assertEqual([(x["file"], x["turn"], x["read_after"], x["full_read_after"],
                           x["how"]) for x in c02["named"]["reports"]],
                         [(FILES[2], 2, True, True, "Bash"),
                          (FILES[0], 2, False, False, None)])
        self.assertEqual(private["cost_activity"]["treatment_mechanism"], [["hook", "Stop"]])
        self.assertNotIn("Before giving your verdict", json.dumps(private))

    def test_a_baseline_firing_of_the_treatments_mechanism_refuses(self):
        self.through_confirm()
        treatment = {("treatment", c, k): set_activity(stop(3), logged([FILES[2]]))
                     for c in ("C01", "C02") for k in (1, 2)}
        for name, entry in (("a stream hook", stop(1)),
                            ("an addition-log line", logged([FILES[0]]))):
            with self.subTest(name), contextlib.ExitStack() as stack:
                bad = self.main_run("baseline", "C05", 2)
                self.edit_runs(stack, {**treatment,
                                       ("baseline", "C05", 2): set_activity(entry)})
                res = self.refused_final("baseline arm fired the treatment's mechanism",
                                         "hook Stop", bad)
                self.assertNotIn(HOOK_MESSAGE, res.stderr)
                for rel in (RESULT, RESULTS_PUBLIC):
                    self.assertFalse((self.repo / rel).exists(), rel)
                self.assertNotIn("final", self.private_results())
        # A hook on another event in the baseline is not the treatment's.
        with contextlib.ExitStack() as stack:
            self.edit_runs(stack, {**treatment, ("baseline", "C05", 2): set_activity(
                dict(stop(1), event="SessionStart", action="context"))})
            self.ok_final()


class NoMechanism(CostActivityWorld):
    def test_a_treatment_without_hook_firings_has_nothing_to_check(self):
        self.through_confirm()
        with contextlib.ExitStack() as stack:
            # Both arms' agents call a skill: that is no harness code running.
            skill = {"ts": None, "mechanism": "skill", "event": "Skill", "action": "context",
                     "items": ["addition"], "turn_index": 1, "source": "stream",
                     "message": None}
            self.edit_runs(stack, {("treatment", "C01", 1): set_activity(skill),
                                   ("baseline", "C01", 1): set_activity(skill)})
            self.ok_final()
            ca = self.public()["cost_activity"]
            text = self.result_md()
        self.assertEqual(ca["baseline_check"]["checked"], False)
        self.assertEqual(ca["baseline_check"]["treatment_mechanism"], [])
        # Nothing was checked, so no firing count is claimed.
        self.assertIsNone(ca["baseline_check"]["baseline_firings"])
        self.assertIn("there is no mechanism to check the baseline for", text)
        # The skill's name is an item, but not a report.
        self.assertIn("Firings that named something: 1, naming 1 items (0 reports, 1 other).",
                      text)
        self.assertEqual(ca["named"]["treatment"]["other_items"], 1)
        self.assertEqual(ca["named"]["treatment"]["named_reports"], 0)


class HookChosenNames(CostActivityWorld):
    def test_an_event_name_only_the_addition_log_gives_is_not_published(self):
        # An addition-log line's event is whatever the hook wrote: free text
        # that can quote the case. Only event names Claude Code itself
        # reported (a stream entry's) are published.
        self.through_confirm()
        chosen = "auditor-resigned-before-the-results-announcement"
        line = dict(logged([FILES[2]]), event=chosen)
        with contextlib.ExitStack() as stack:
            self.edit_runs(stack, {("treatment", "C01", 1): set_activity(stop(0), line)})
            self.ok_final()
            ca = self.public()["cost_activity"]
            public_text = self.result_md() + (self.repo / RESULTS_PUBLIC).read_text(
                encoding="utf-8")
            private = self.final_results()
        self.assertNotIn("auditor", public_text)
        self.assertEqual(sorted((f["event"], f["source"])
                                for f in ca["activity"]["treatment"]["firings"]),
                         [("Stop", "stream"), ("other", "addition_log")])
        self.assertEqual(ca["baseline_check"]["treatment_mechanism"],
                         [{"mechanism": "hook", "event": "Stop"},
                          {"mechanism": "hook", "event": "other"}])
        # Private keeps the real name.
        self.assertIn(["hook", chosen], private["cost_activity"]["treatment_mechanism"])


# -- named hooks: the treatment's hook told apart from main's kept one (#149) ---------------

GROUNDING = "grounding"


def named_line(hook, items=(), action="block"):
    """An addition-log entry whose raw line names its ``hook`` (None: no ``hook``
    key, as read-before-stop writes). The record never keeps ``hook``
    (telemetry drops it); :meth:`NamedHooks.set_run` writes it to the raw log."""
    entry = dict(logged(list(items)), action=action)
    entry["hook"] = hook
    return entry


class NamedHooks(CostActivityWorld):
    """003's shape: main keeps read-before-stop (unnamed Stop lines), the
    treatment adds the grounding hook (``"hook": "grounding"`` lines). Each
    edited run's ``addition-log.jsonl`` is written beside its record."""

    @contextlib.contextmanager
    def written(self, path, text):
        before = path.read_bytes() if path.exists() else None
        path.write_text(text, encoding="utf-8")
        try:
            yield
        finally:
            if before is None:
                path.unlink()
            else:
                path.write_bytes(before)

    def set_run(self, stack, arm, case, k, entries, log=True):
        """The run's activity is ``entries`` (without ``hook``); with ``log``,
        its raw addition log holds one line per addition-log entry."""
        rid = self.main_run(arm, case, k)
        stack.enter_context(self.edited_record(rid, set_activity(
            *[{x: v for x, v in e.items() if x != "hook"} for e in entries])))
        if log:
            lines = []
            for e in entries:
                if e["source"] == "addition_log":
                    line = {"event": e["event"], "action": e["action"], "items": e["items"]}
                    if e.get("hook") is not None:
                        line["hook"] = e["hook"]
                    lines.append(json.dumps(line) + "\n")
            stack.enter_context(self.written(
                paths.run_addition_log_file(paths.run_dir(rid, self.env)), "".join(lines)))
        return rid

    def treatment_003(self, stack):
        for c in ("C01", "C02"):
            for k in (1, 2):
                self.set_run(stack, "treatment", c, k, [
                    stop(1), named_line(None), stop(2), named_line(GROUNDING, ["revenue: x"])])

    def baseline_main(self, stack):
        # Main's kept read-before-stop fires in the baseline too.
        for c in ("C04", "C05"):
            self.set_run(stack, "baseline", c, 1, [stop(1), named_line(None, [FILES[0]])])

    def test_mains_kept_hook_in_both_arms_beside_a_named_treatment_hook_passes(self):
        self.through_confirm()
        with contextlib.ExitStack() as stack:
            self.treatment_003(stack)
            self.baseline_main(stack)
            self.ok_final()
            ca = self.public()["cost_activity"]
            text = self.result_md()
            private = self.final_results()
        self.assert_public_keys_allowed(ca)
        self.assertEqual(ca["baseline_check"], {
            "checked": True,
            "treatment_mechanism": [{"mechanism": "hook", "event": "Stop", "hook": GROUNDING}],
            "shared_unnamed": [{"mechanism": "hook", "event": "Stop"}],
            "baseline_firings": 0, "runs_checked": {"baseline": 12, "treatment": 12}})
        self.assertIn("Baseline check: the treatment's mechanism (hook Stop (hook grounding)) "
                      "fired 0 times in the baseline's 12 scored runs.", text)
        self.assertIn("Not counted as the treatment's: unnamed hook Stop firings, in either "
                      "arm.", text)
        self.assertEqual(private["cost_activity"]["treatment_mechanism"],
                         [["hook", "Stop", GROUNDING]])
        self.assertEqual(private["cost_activity"]["shared_unnamed"], [["hook", "Stop"]])
        # The activity counts are as before: the hook name is only in the check.
        self.assertEqual(ca["activity"]["baseline"]["firings"], [
            {"mechanism": "hook", "event": "Stop", "action": "block",
             "source": "addition_log", "count": 2},
            {"mechanism": "hook", "event": "Stop", "action": "block", "source": "stream",
             "count": 2}])

    def test_a_baseline_that_fires_the_named_treatment_hook_refuses(self):
        self.through_confirm()
        cases = (
            ("its line", [stop(1), named_line(None), stop(2), named_line(GROUNDING)], True,
             "hook Stop (hook grounding)"),
            # The record shows a log line, but the raw log is gone: the name is
            # unknown, and the treatment names its hook of that kind.
            ("an unreadable name", [stop(1), named_line(None)], False,
             "hook name could not be read"),
        )
        for name, entries, log, needle in cases:
            with self.subTest(name), contextlib.ExitStack() as stack:
                self.treatment_003(stack)
                self.baseline_main(stack)
                bad = self.set_run(stack, "baseline", "C05", 2, entries, log=log)
                self.refused_final("baseline arm fired the treatment's mechanism", needle, bad)
                for rel in (RESULT, RESULTS_PUBLIC):
                    self.assertFalse((self.repo / rel).exists(), rel)

    def test_a_named_hook_alone_keeps_the_unnamed_stream_firing_in_the_mechanism(self):
        # The treatment's addition logs show no unnamed line, so nothing says
        # its Stop firings include a hook main carries: a baseline Stop hook
        # still refuses, as before.
        self.through_confirm()
        with contextlib.ExitStack() as stack:
            for c in ("C01", "C02"):
                self.set_run(stack, "treatment", c, 1, [stop(1), named_line(GROUNDING)])
            bad = self.set_run(stack, "baseline", "C04", 1, [stop(1), named_line(None)])
            self.refused_final("baseline arm fired the treatment's mechanism", "hook Stop", bad)

    def test_001s_shape_with_raw_logs_is_unchanged(self):
        # Baseline without hooks; the treatment's read-before-stop logs
        # unnamed lines (now read from the raw log too). Same output, same
        # refusal as before #149.
        self.through_confirm()
        treatment = [stop(1), named_line(None, [doc(FILES[2])])]
        with contextlib.ExitStack() as stack:
            for c in ("C01", "C02"):
                self.set_run(stack, "treatment", c, 1, treatment)
            self.ok_final()
            ca = self.public()["cost_activity"]
            text = self.result_md()
        self.assertEqual(ca["baseline_check"], {
            "checked": True, "treatment_mechanism": [{"mechanism": "hook", "event": "Stop"}],
            "baseline_firings": 0, "runs_checked": {"baseline": 12, "treatment": 12}})
        self.assertIn("Baseline check: the treatment's mechanism (hook Stop) fired 0 times in "
                      "the baseline's 12 scored runs.", text)
        self.assertNotIn("Not counted as the treatment's", text)
        for name, entries in (("a stream hook", [stop(1)]),
                              ("an unnamed line", [named_line(None)])):
            with self.subTest(name), contextlib.ExitStack() as stack:
                for c in ("C01", "C02"):
                    self.set_run(stack, "treatment", c, 1, treatment)
                bad = self.set_run(stack, "baseline", "C05", 2, entries)
                self.refused_final("baseline arm fired the treatment's mechanism (hook Stop) 1 "
                                   "time", bad)

    def test_a_hook_name_that_is_not_an_identifier_is_not_published(self):
        self.through_confirm()
        chosen = "the auditor resigned"
        with contextlib.ExitStack() as stack:
            self.set_run(stack, "treatment", "C01", 1,
                         [stop(1), named_line(None), named_line(chosen)])
            self.ok_final()
            ca = self.public()["cost_activity"]
            public_text = self.result_md() + (self.repo / RESULTS_PUBLIC).read_text(
                encoding="utf-8")
            private = self.final_results()
        self.assertNotIn("auditor", public_text)
        self.assertEqual(ca["baseline_check"]["treatment_mechanism"],
                         [{"mechanism": "hook", "event": "Stop", "hook": "other"}])
        self.assertIn(["hook", "Stop", chosen], private["cost_activity"]["treatment_mechanism"])


INVERTER_HOOKS = ("inverter_paths", "inverter_prompt", "memo_gate", "order_hint",
                  "postmortem_check")
INCENTIVES_HOOKS = ("incentives_hint", "incentives_paths", "incentives_prompt", "paycheck_gate",
                    "paymap_check")
# What ``shared_hooks`` reads from 006's two commits: main's harness carries 004's hooks.
HARNESS_006 = {"names": frozenset(INVERTER_HOOKS),
               "events": frozenset(("PreToolUse", "SessionStart", "SubagentStop")),
               "not_shared": {}}


def fired(event, turn_index=1):
    """A hook of ``event`` seen in the transcript (the stream names no hook)."""
    return dict(STOP_STREAM, event=event, action="allow", message=None, turn_index=turn_index)


def hook_line(event, hook):
    return dict(named_line(hook, action="allow"), event=event)


# 006's shape. Main's harness carries 004's named hooks and the unnamed kept Stop
# hook, so both arms fire them; the PreToolUse hooks fire on every tool call and
# log only some. The treatment adds its own named hooks.
BASELINE_006 = [
    stop(1), named_line(None),
    fired("SessionStart", 0), hook_line("SessionStart", "order_hint"),
    fired("PreToolUse"), fired("PreToolUse"), fired("PreToolUse"),
    hook_line("PreToolUse", "inverter_prompt"), hook_line("PreToolUse", "memo_gate"),
    fired("SubagentStop", 2), hook_line("SubagentStop", "postmortem_check")]
TREATMENT_006 = BASELINE_006 + [
    fired("SessionStart", 0), hook_line("SessionStart", "incentives_hint"),
    fired("PreToolUse"), fired("PreToolUse"), hook_line("PreToolUse", "incentives_paths"),
    fired("SubagentStop", 3), hook_line("SubagentStop", "paymap_check")]
MECHANISM_006 = [("hook", "PreToolUse", "incentives_paths"),
                 ("hook", "SessionStart", "incentives_hint"),
                 ("hook", "SubagentStop", "paymap_check")]


class SharedNamedHooks(unittest.TestCase):
    """#187: named hooks the baseline's own harness carries, in process."""

    def check(self, baseline, harness=HARNESS_006, treatment=TREATMENT_006):
        return costactivity.check_arms([("t1", [dict(e) for e in treatment])],
                                       [("b1", [dict(e) for e in baseline])], harness)

    def test_006s_shape_passes(self):
        out = self.check(BASELINE_006)
        self.assertEqual(out["firings"], [])
        self.assertEqual(out["mechanism"], MECHANISM_006)
        self.assertEqual(out["shared"], [("hook", "Stop")])
        self.assertEqual(out["shared_named"], [
            ("hook", "PreToolUse", "inverter_prompt"), ("hook", "PreToolUse", "memo_gate"),
            ("hook", "SessionStart", "order_hint"), ("hook", "SubagentStop", "postmortem_check")])
        self.assertEqual(out["shared_stream"], [
            ("hook", "PreToolUse"), ("hook", "SessionStart"), ("hook", "SubagentStop")])
        # A shared hook that only the baseline happened to fire is no firing either.
        self.assertEqual(self.check(BASELINE_006 + [hook_line("PreToolUse", "inverter_paths")])
                         ["firings"], [])

    def test_stream_firings_are_counted_against_shared_lines_except_pretooluse(self):
        # 004's PreToolUse hooks fire on every tool call and log only some.
        self.assertEqual(self.check(BASELINE_006 + [fired("PreToolUse")] * 50)["firings"], [])
        # Its SessionStart and SubagentStop hooks log every firing: one more stream
        # firing than lines naming a shared hook is a hook that fired without logging.
        for event, hook in (("SessionStart", "order_hint"), ("SubagentStop", "postmortem_check")):
            kind = ("hook", event)
            self.assertEqual(self.check(BASELINE_006 + [fired(event)])["firings"],
                             [("b1", kind)])
            self.assertEqual(self.check(BASELINE_006 + [fired(event)] * 3)["firings"],
                             [("b1", kind)] * 3)
            # A firing with its line passes, and so does a line without a firing.
            self.assertEqual(self.check(
                BASELINE_006 + [fired(event), hook_line(event, hook)] * 2)["firings"], [])
            self.assertEqual(self.check(BASELINE_006 + [hook_line(event, hook)])["firings"], [])
            # Another event's lines don't cover it, and each run is counted alone.
            self.assertEqual(self.check(BASELINE_006 + [
                fired(event), hook_line("PreToolUse", "memo_gate")])["firings"], [("b1", kind)])
            out = costactivity.check_arms(
                [("t1", TREATMENT_006)],
                [("b1", BASELINE_006 + [hook_line(event, hook)]),
                 ("b2", BASELINE_006 + [fired(event)])], HARNESS_006)
            self.assertEqual(out["firings"], [("b2", kind)])
        # The treatment's own firings are never counted.
        self.assertEqual(self.check(BASELINE_006, treatment=TREATMENT_006 + [
            fired("SessionStart")] * 4)["firings"], [])

    def test_without_the_harness_006s_baseline_refuses_as_before(self):
        # Fail closed: the logs alone never make a named hook shared.
        for harness in (None, {"names": frozenset(), "events": frozenset(), "not_shared": {}}):
            out = self.check(BASELINE_006, harness)
            self.assertEqual(len(out["firings"]), 9)  # every entry but the kept Stop hook's
            self.assertEqual((out["shared_named"], out["shared_stream"]), ([], []))
            self.assertIn(("hook", "PreToolUse", "memo_gate"), out["mechanism"])

    def test_a_treatment_only_named_hook_in_the_baseline_refuses(self):
        for hook, event in (("incentives_paths", "PreToolUse"), ("paymap_check", "SubagentStop"),
                            ("incentives_hint", "SessionStart")):
            self.assertEqual(self.check(BASELINE_006 + [hook_line(event, hook)])["firings"],
                             [("b1", ("hook", event, hook))])
        # A treatment hook the treatment's own runs never logged, of a kind it names.
        self.assertEqual(self.check(BASELINE_006 + [hook_line("PreToolUse", "paycheck_gate")])
                         ["firings"], [("b1", ("hook", "PreToolUse", "paycheck_gate"))])

    def test_the_earlier_protections_hold_beside_shared_hooks(self):
        pre = ("hook", "PreToolUse")
        # A line of a shared-stream kind with no name, or an unreadable one.
        self.assertEqual(self.check(BASELINE_006 + [hook_line("PreToolUse", None)])["firings"],
                         [("b1", pre)])
        unknown = {k: v for k, v in hook_line("PreToolUse", "x").items() if k != "hook"}
        self.assertEqual(self.check(BASELINE_006 + [unknown])["firings"], [("b1", pre)])
        # The same where the treatment's own named hooks are of another kind.
        treatment = BASELINE_006 + [stop(2), named_line("grounding")]
        for line in (hook_line("PreToolUse", None), unknown):
            out = self.check(BASELINE_006 + [line], treatment=treatment)
            self.assertEqual(out["firings"], [("b1", pre)])
            self.assertEqual(out["mechanism"], [("hook", "Stop", "grounding")])
        # The kept unnamed hook still has to log each firing (#150).
        self.assertEqual(self.check(BASELINE_006 + [stop(2)])["firings"],
                         [("b1", ("hook", "Stop"))])
        # A kind the treatment logs unreadable lines of is not set aside.
        out = self.check(BASELINE_006, treatment=TREATMENT_006 + [unknown])
        self.assertEqual(out["shared_stream"], [("hook", "SessionStart"), ("hook", "SubagentStop")])
        self.assertEqual([s for _r, s in out["firings"]], [pre] * 3)

    def test_004s_shape_is_unchanged(self):
        # 004's baseline is main before the inverter: its harness carries only the
        # unnamed kept hook, so nothing is shared by name and the result is #164's,
        # written out here as it was before #187.
        nothing = {"names": frozenset(), "events": frozenset(), "not_shared": {}}
        treatment = [stop(1), named_line(None), fired("SessionStart", 0),
                     hook_line("SessionStart", "order_hint"), fired("PreToolUse"),
                     hook_line("PreToolUse", "inverter_prompt"), fired("SubagentStop"),
                     hook_line("SubagentStop", "postmortem_check")]
        mechanism = [("hook", "PreToolUse"), ("hook", "PreToolUse", "inverter_prompt"),
                     ("hook", "SessionStart"), ("hook", "SessionStart", "order_hint"),
                     ("hook", "SubagentStop"), ("hook", "SubagentStop", "postmortem_check")]
        pre, kept = ("hook", "PreToolUse"), ("hook", "Stop")
        unknown = {k: v for k, v in hook_line("PreToolUse", "x").items() if k != "hook"}
        cases = (
            # Main's kept hook alone, each firing logged: passes.
            ([stop(1), named_line(None), stop(2), named_line(None)], []),
            ([], []),
            # The treatment's named hook, its stream firing, an unnamed or unreadable
            # line of a kind it names, a kept-hook firing without its line.
            ([stop(1), named_line(None), hook_line("PreToolUse", "inverter_prompt")],
             [pre + ("inverter_prompt",)]),
            ([fired("PreToolUse")], [pre]),
            ([fired("SessionStart"), fired("SubagentStop")],
             [("hook", "SessionStart"), ("hook", "SubagentStop")]),
            ([hook_line("PreToolUse", None)], [pre]),
            ([unknown], [pre]),
            ([hook_line("PreToolUse", "another")], [pre + ("another",)]),
            ([stop(1)], [kept]),
            ([stop(1), named_line(None), stop(2)], [kept]),
        )
        for baseline, firings in cases:
            for harness in (None, nothing):
                with self.subTest(baseline=baseline, harness=harness):
                    self.assertEqual(self.check(baseline, harness, treatment), {
                        "mechanism": mechanism, "firings": [("b1", s) for s in firings],
                        "shared": [kept], "shared_named": [], "shared_stream": []})
                    self.assertEqual(
                        costactivity.check_baseline([("t1", treatment)], [("b1", baseline)],
                                                    harness),
                        (mechanism, [("b1", s) for s in firings], [kept]))


def hook_script(names, key="hook"):
    """A hook script in the shape of the harness's: one ``log`` writing ``key``,
    called with each of ``names``."""
    return ("import json, os\n\n\ndef log(hook, event):\n"
            "    with open(os.environ['RIG_ADDITION_LOG'], 'a') as f:\n"
            "        f.write(json.dumps({'event': event, %r: hook}) + '\\n')\n\n\n"
            % key + "".join("log(%r, 'PreToolUse')\n" % n for n in names))


def settings(*wired):
    """``.claude/settings.json`` wiring ``(event, script, argument)`` hooks."""
    hooks = {}
    for event, script, arg in wired:
        hooks.setdefault(event, []).append({"matcher": "*", "hooks": [{
            "type": "command", "timeout": 30,
            "command": '/usr/bin/python3 -I "$CLAUDE_PROJECT_DIR/.claude/hooks/%s" %s'
                       % (script, arg)}]})
    return json.dumps({"hooks": hooks}, indent=2)


KEPT = ("Stop", "read_before_stop.py", "")
INVERSION = (("SessionStart", "inversion.py", "hint"), ("PreToolUse", "inversion.py", "paths"),
             ("SubagentStop", "inversion.py", "check"))
INCENTIVES = (("SessionStart", "incentives.py", "order"), ("PreToolUse", "incentives.py", "limits"))


class SharedHooks(unittest.TestCase):
    """``shared_hooks`` on a throwaway git repository's commits."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.repo.mkdir()
        self.env = dict(os.environ, HOME=tmp.name, GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t.invalid",
                        GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t.invalid")
        support.git(self.repo, "init", "-q", env=self.env)

    def commit(self, files):
        """A commit whose ``.claude`` holds exactly ``files`` (``{name: text}``)."""
        support.git(self.repo, "rm", "-rqf", "--ignore-unmatch", ".claude", env=self.env)
        (self.repo / "README").write_text("x", encoding="utf-8")
        for rel, text in files.items():
            path = self.repo / ".claude" / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        support.git(self.repo, "add", "-A", env=self.env)
        support.git(self.repo, "commit", "-q", "--allow-empty", "-m", "c", env=self.env)
        return support.git(self.repo, "rev-parse", "HEAD", env=self.env)

    def main_with_inverter(self):
        return {"settings.json": settings(KEPT, *INVERSION),
                "hooks/read_before_stop.py": hook_script([], key="items"),
                "hooks/inversion.py": hook_script(INVERTER_HOOKS)}

    def with_incentives(self, **changed):
        files = self.main_with_inverter()
        files.update({"settings.json": settings(KEPT, *(INVERSION + INCENTIVES)),
                      "hooks/incentives.py": hook_script(INCENTIVES_HOOKS),
                      "agents/incentives.md": "Map who is paid for what.\n"})
        files.update(changed)
        return files

    def shared(self, base, treat):
        return costactivity.shared_hooks(self.repo, base, treat, self.env)

    def test_006_the_baselines_named_hooks_are_shared_and_the_treatments_are_not(self):
        got = self.shared(self.commit(self.main_with_inverter()),
                          self.commit(self.with_incentives()))
        # Exactly these: the script's other identifier literals ("hook", "event",
        # "PreToolUse", ...) are in the treatment's new files too.
        self.assertEqual(got["names"], frozenset(INVERTER_HOOKS))
        # Against itself nothing is the treatment's own, so every identifier
        # literal of the script is shared, not only its hooks' names.
        base = self.commit(self.main_with_inverter())
        self.assertEqual(self.shared(base, base)["names"], frozenset(
            INVERTER_HOOKS + ("hook", "event", "PreToolUse", "RIG_ADDITION_LOG", "a")))
        self.assertEqual(got["events"], {"PreToolUse", "SessionStart", "SubagentStop"})
        self.assertFalse(set(INVERTER_HOOKS) & set(got["not_shared"]))
        # With the check: 006's shape passes on what the commits say.
        self.assertEqual(costactivity.check_arms(
            [("t1", TREATMENT_006)], [("b1", BASELINE_006)], got)["firings"], [])

    def test_004_a_baseline_with_only_the_unnamed_kept_hook_shares_nothing(self):
        base = self.commit({"settings.json": settings(KEPT),
                            "hooks/read_before_stop.py": hook_script([], key="items")})
        got = self.shared(base, self.commit(self.main_with_inverter()))
        self.assertEqual((got["names"], got["events"], got["not_shared"]),
                         (frozenset(), frozenset(), {}))
        # A baseline with no harness at all (001) is read, and shares nothing.
        got = self.shared(self.commit({}), base)
        self.assertEqual((got["names"], got["events"]), (frozenset(), frozenset()))

    def test_a_script_that_differs_or_is_wired_differently_is_not_shared(self):
        base = self.commit(self.main_with_inverter())
        rewired = settings(KEPT, ("PreToolUse", "inversion.py", "paths"), *INCENTIVES)
        cases = (
            ("edited", self.with_incentives(**{"hooks/inversion.py": hook_script(
                INVERTER_HOOKS) + "# a different brief\n"}), "differs between"),
            ("rewired", self.with_incentives(**{"settings.json": rewired}), "wired differently"),
        )
        for name, files, why in cases:
            with self.subTest(name):
                got = self.shared(base, self.commit(files))
                self.assertEqual((got["names"], got["events"]), (frozenset(), frozenset()))
                self.assertIn(why, got["not_shared"]["memo_gate"])
                out = costactivity.check_arms([("t1", TREATMENT_006)], [("b1", BASELINE_006)],
                                              got)
                self.assertIn(("b1", ("hook", "PreToolUse", "memo_gate")), out["firings"])
        with self.subTest("removed"):
            files = self.with_incentives()
            del files["hooks/inversion.py"]
            got = self.shared(base, self.commit(files))
            self.assertEqual(got["names"], frozenset())
            self.assertIn("not in the treatment's harness", got["not_shared"]["memo_gate"])

    def test_a_name_the_treatments_own_files_carry_is_not_shared(self):
        base = self.commit(self.main_with_inverter())
        script = hook_script(INCENTIVES_HOOKS)
        inline = json.loads(settings(KEPT, *(INVERSION + INCENTIVES)))
        inline["hooks"]["PreToolUse"].append({"matcher": "*", "hooks": [{
            "type": "command",
            "command": "echo '{\"event\": \"PreToolUse\", \"hook\": \"memo_gate\"}' "
                       ">> \"$RIG_ADDITION_LOG\""}]})
        for name, changed in (
                ("a literal of a new script", {"hooks/incentives.py": hook_script(
                    INCENTIVES_HOOKS + ("memo_gate",))}),
                ("a preformatted line", {"hooks/incentives.py": script + (
                    "open(os.environ['RIG_ADDITION_LOG'], 'a').write("
                    "'{\"event\": \"PreToolUse\", \"hook\": \"memo_gate\"}\\n')\n")}),
                ("a bytes literal", {"hooks/incentives.py": script + "NAME = b'memo_gate'\n"}),
                ("a name spelt with an escape", {
                    "hooks/incentives.py": script + "NAME = 'memo\\x5fgate'\n"}),
                ("glued to a hyphen in a shell script", {
                    "hooks/extra.sh": "echo x-memo_gate >> \"$RIG_ADDITION_LOG\"\n"}),
                ("an inline command in the settings", {"settings.json": json.dumps(inline)}),
                ("a word of an agent file", {"agents/incentives.md": "Log as memo_gate.\n"})):
            with self.subTest(name):
                got = self.shared(base, self.commit(self.with_incentives(**changed)))
                self.assertEqual(got["names"], frozenset(INVERTER_HOOKS) - {"memo_gate"})
                self.assertIn("also carries the name", got["not_shared"]["memo_gate"])
        # A longer word holding the name is another word (006's "memo_gate_first").
        got = self.shared(base, self.commit(self.with_incentives(**{
            "hooks/incentives.py": script + "REASON = 'memo_gate_first'\n"})))
        self.assertEqual(got["names"], frozenset(INVERTER_HOOKS))

    def test_a_name_with_a_hyphen_is_not_shared(self):
        # The word scan can't find it whole, so it is never taken as shared.
        files = self.main_with_inverter()
        files["hooks/inversion.py"] = hook_script(INVERTER_HOOKS + ("memo-gate",))
        base = self.commit(files)
        self.assertEqual(self.shared(base, base)["names"] & {"memo-gate", "memo_gate"},
                         {"memo_gate"})

    def test_a_harness_that_cannot_be_read_raises(self):
        base = self.commit(self.main_with_inverter())
        treat = self.commit(self.with_incentives())
        bad_python = self.commit(self.with_incentives(**{"hooks/incentives.py": "def (:\n"}))
        bad_json = self.commit(self.with_incentives(**{"settings.json": "{"}))
        deep_json = self.commit(self.with_incentives(**{"settings.json": "[" * 100000}))
        tree = support.git(self.repo, "rev-parse", treat + "^{tree}", env=self.env)
        with tempfile.TemporaryDirectory() as tmp:
            for name, args, needle in (
                    ("a commit this clone lacks", (self.repo, "0" * 40, treat), "git ls-tree failed"),
                    ("the treatment's too", (self.repo, base, "f" * 40), "git ls-tree failed"),
                    ("no commit recorded", (self.repo, None, treat), "not a commit id"),
                    ("a branch name", (self.repo, "main", treat), "not a commit id"),
                    ("a tree", (self.repo, tree, treat), "git ls-tree failed"),
                    ("not a repository", (tmp, base, treat), "git ls-tree failed"),
                    ("a script that is not Python", (self.repo, base, bad_python),
                     "can't be parsed as Python"),
                    ("settings that are not JSON", (self.repo, base, bad_json), "is not JSON"),
                    ("settings nested too deeply", (self.repo, base, deep_json), "is not JSON")):
                with self.subTest(name), self.assertRaises(costactivity.HarnessError) as ctx:
                    costactivity.shared_hooks(*args, env=self.env)
                self.assertIn(needle, str(ctx.exception))
        with self.subTest("no git"), self.assertRaises(costactivity.HarnessError) as ctx:
            costactivity.shared_hooks(self.repo, base, treat, dict(self.env, PATH="/nonexistent"))
        self.assertIn("git could not be run", str(ctx.exception))


class SharedNamedHooksInFinal(NamedHooks):
    """#187 through ``final.compute``: the fixture's own harness carries no
    named hook, so what ``shared_hooks`` reads from the commits is patched in
    (:class:`SharedHooks` reads real commits)."""

    def arms_006(self, stack, baseline_extra=()):
        for c in ("C01", "C02"):
            self.set_run(stack, "treatment", c, 1, TREATMENT_006)
        self.set_run(stack, "baseline", "C04", 1, BASELINE_006)
        return self.set_run(stack, "baseline", "C05", 2, BASELINE_006 + list(baseline_extra))

    def compute(self):
        return final.compute(EXP, self.repo, self.env)

    def test_006s_shape_passes_and_a_treatment_only_hook_or_unread_harness_refuses(self):
        self.through_confirm()
        with contextlib.ExitStack() as stack:
            self.arms_006(stack)
            with mock.patch.object(costactivity, "shared_hooks",
                                   return_value=HARNESS_006) as read:
                result = self.compute()
            (repo, base, treat, _env), _kw = read.call_args
            self.assertEqual((Path(repo), base, treat),
                             (self.repo, result["baseline_commit"], result["treatment_commit"]))
            # The fixture's real commits: no named hook in the baseline's harness,
            # so the same logs refuse, as before #187.
            with self.assertRaises(costactivity.CostActivityError) as ctx:
                self.compute()
            self.assertIn("hook PreToolUse (hook memo_gate)", str(ctx.exception))
            self.assertNotIn("could not be read", str(ctx.exception))
            # The harness can't be read: nothing is shared, and the refusal says why.
            with mock.patch.object(costactivity, "_git", side_effect=costactivity.HarnessError(
                    "git ls-tree failed: fatal: Not a valid object name")):
                with self.assertRaises(costactivity.CostActivityError) as ctx:
                    self.compute()
            self.assertIn("the baseline arm fired the treatment's mechanism", str(ctx.exception))
            self.assertIn("No hook was counted as one the baseline's own harness carries, "
                          "because the harness files at the baseline's and the treatment's "
                          "commit could not be read (git ls-tree failed: fatal: Not a valid "
                          "object name)", str(ctx.exception))
        check = costactivity.public(result)["baseline_check"]
        self.assert_public_keys_allowed(check)
        kind = lambda s: dict(zip(("mechanism", "event", "hook"), s))
        self.assertEqual(check, {
            "checked": True, "treatment_mechanism": [kind(s) for s in MECHANISM_006],
            "shared_unnamed": [kind(("hook", "Stop"))],
            "shared_named": [kind(("hook", "PreToolUse", "inverter_prompt")),
                             kind(("hook", "PreToolUse", "memo_gate")),
                             kind(("hook", "SessionStart", "order_hint")),
                             kind(("hook", "SubagentStop", "postmortem_check"))],
            "shared_stream": [kind(("hook", "PreToolUse")), kind(("hook", "SessionStart")),
                              kind(("hook", "SubagentStop"))],
            "baseline_firings": 0, "runs_checked": {"baseline": 12, "treatment": 12}})
        text = costactivity.render(result)
        self.assertIn("Baseline check: the treatment's mechanism (hook PreToolUse (hook "
                      "incentives_paths), hook SessionStart (hook incentives_hint), hook "
                      "SubagentStop (hook paymap_check)) fired 0 times", text)
        self.assertIn("Not counted as the treatment's: hooks the baseline's own harness "
                      "carries, in either arm: hook PreToolUse (hook inverter_prompt), hook "
                      "PreToolUse (hook memo_gate), hook SessionStart (hook order_hint), hook "
                      "SubagentStop (hook postmortem_check); and the transcript's hook "
                      "PreToolUse and hook SessionStart and hook SubagentStop firings, which "
                      "name no hook.", text)
        self.assertEqual(costactivity.private(result)["shared_named"][0],
                         ["hook", "PreToolUse", "inverter_prompt"])

    def test_a_treatment_only_named_hook_in_the_baseline_refuses_in_final(self):
        self.through_confirm()
        not_shared = dict(HARNESS_006, not_shared={"x": "unused"})
        with contextlib.ExitStack() as stack:
            bad = self.arms_006(stack, [hook_line("PreToolUse", "incentives_paths")])
            with mock.patch.object(costactivity, "shared_hooks", return_value=not_shared):
                with self.assertRaises(costactivity.CostActivityError) as ctx:
                    self.compute()
        self.assertIn("the baseline arm fired the treatment's mechanism (hook PreToolUse (hook "
                      "incentives_paths)) 1 time, in run %s" % bad, str(ctx.exception))

    def test_a_shared_script_that_differs_is_named_in_the_refusal(self):
        self.through_confirm()
        why = ".claude/hooks/inversion.py differs between the baseline's and the treatment's commit"
        harness = {"names": frozenset(), "events": frozenset(),
                   "not_shared": {n: why for n in INVERTER_HOOKS}}
        with contextlib.ExitStack() as stack:
            self.arms_006(stack)
            with mock.patch.object(costactivity, "shared_hooks", return_value=harness):
                with self.assertRaises(costactivity.CostActivityError) as ctx:
                    self.compute()
        self.assertIn("not counted as shared (inverter_prompt, memo_gate, order_hint, "
                      "postmortem_check: " + why + ")", str(ctx.exception))


class CheckBaseline(unittest.TestCase):
    """``check_baseline`` and ``with_hook_names`` in process."""

    def test_review_fixes_other_named_hooks_and_unlogged_stream_firings(self):
        def run(*entries):
            return [dict(e) for e in entries]
        kept, grounding = named_line(None), named_line(GROUNDING)
        other = named_line(GROUNDING + "_v2")
        sig = ("hook", "Stop")
        treat = [("t1", run(stop(1), kept, stop(2), grounding))]
        # Another named hook of the treatment's kind is neither main's nor the addition.
        self.assertEqual(costactivity.check_baseline(treat, [("b1", run(other))])[1],
                         [("b1", ("hook", "Stop", GROUNDING + "_v2"))])
        # A shared kind's stream firings beyond its unnamed log lines: a hook fired
        # without logging, which may be the treatment's.
        self.assertEqual(costactivity.check_baseline(treat, [("b1", run(stop(1), stop(2), kept))])[1],
                         [("b1", sig)])
        # One stream firing per unnamed log line (003's real shape) passes.
        self.assertEqual(costactivity.check_baseline(
            treat, [("b1", run(stop(1), kept, stop(2), kept))])[1], [])

    def test_the_rule(self):
        def run(*entries):
            return [dict(e) for e in entries]
        kept, grounding = named_line(None), named_line(GROUNDING)
        unknown = {x: v for x, v in kept.items() if x != "hook"}
        sig, named = ("hook", "Stop"), ("hook", "Stop", GROUNDING)
        # 003: the shared unnamed kind is set aside; only the named hook is checked.
        treat = [("t1", run(stop(1), kept, stop(2), grounding))]
        self.assertEqual(costactivity.check_baseline(treat, [("b1", run(stop(1), kept))]),
                         ([named], [], [sig]))
        self.assertEqual(costactivity.check_baseline(treat, [("b1", run(grounding))])[1],
                         [("b1", named)])
        self.assertEqual(costactivity.check_baseline(treat, [("b1", run(unknown))])[1],
                         [("b1", sig)])
        # 001: no named line, so today's signatures.
        treat = [("t1", run(stop(1), kept))]
        self.assertEqual(costactivity.check_baseline(treat, [("b1", run(stop(1), unknown))]),
                         ([sig], [("b1", sig), ("b1", sig)], []))
        # Unknown names in the treatment are no evidence of a shared hook.
        treat = [("t1", run(stop(1), unknown, grounding))]
        self.assertEqual(costactivity.check_baseline(treat, [("b1", run(stop(1)))]),
                         ([sig, named], [("b1", sig)], []))

    def test_the_four_experiment_shapes(self):
        """#164: which unnamed lines are main's kept hook is decided by the
        treatment's named hooks, not by their event kind."""
        def run(*entries):
            return [dict(e) for e in entries]
        kept = named_line(None)

        def line(event, hook):
            return dict(named_line(hook), event=event)
        sig = ("hook", "Stop")
        # 004: named non-Stop hooks beside the kept unnamed Stop hook; the baseline
        # carries only the kept hook, which passes.
        t004 = [("t1", run(stop(1), kept, line("PreToolUse", "inverter_prompt"),
                           line("SubagentStop", "memo_gate")))]
        mech, firings, shared = costactivity.check_baseline(
            t004, [("b1", run(stop(1), kept, stop(2), kept))])
        self.assertEqual((firings, shared), ([], [sig]))
        self.assertEqual(mech, [("hook", "PreToolUse", "inverter_prompt"),
                                ("hook", "SubagentStop", "memo_gate")])
        # Still contamination: a named hook of the treatment, a hook that fired
        # without logging, an unnamed line of a kind the treatment names, a name
        # that can't be read.
        self.assertEqual(costactivity.check_baseline(
            t004, [("b1", run(line("PreToolUse", "inverter_prompt")))])[1],
            [("b1", ("hook", "PreToolUse", "inverter_prompt"))])
        self.assertEqual(costactivity.check_baseline(
            t004, [("b1", run(stop(1), kept, stop(2)))])[1], [("b1", sig)])
        self.assertEqual(costactivity.check_baseline(
            t004, [("b1", run(line("PreToolUse", None)))])[1],
            [("b1", ("hook", "PreToolUse"))])
        unknown = {x: v for x, v in line("PreToolUse", "x").items() if x != "hook"}
        self.assertEqual(costactivity.check_baseline(t004, [("b1", run(unknown))])[1],
                         [("b1", ("hook", "PreToolUse"))])
        # 001: unnamed treatment hook, plain baseline: any firing refuses.
        t001 = [("t1", run(stop(1), kept))]
        self.assertEqual(costactivity.check_baseline(t001, [("b1", run(stop(1), kept))])[1],
                         [("b1", sig)] * 2)
        self.assertEqual(costactivity.check_baseline(t001, [("b1", run())])[1], [])
        # 003: the kept hook and the named hook share the Stop kind.
        t003 = [("t1", run(stop(1), kept, stop(2), named_line(GROUNDING)))]
        self.assertEqual(costactivity.check_baseline(t003, [("b1", run(stop(1), kept))]),
                         ([("hook", "Stop", GROUNDING)], [], [sig]))
        self.assertEqual(costactivity.check_baseline(
            t003, [("b1", run(named_line(GROUNDING)))])[1],
            [("b1", ("hook", "Stop", GROUNDING))])

    def test_names_come_from_the_raw_log_by_position(self):
        act = [stop(1), logged([]), subagent_call(2), logged([])]
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "addition-log.jsonl"
            self.assertEqual(costactivity.with_hook_names(act, log), act)  # missing: unknown
            log.write_text('{"event": "Stop"}\n\n{"event": "Stop", "hook": "grounding"}\n',
                           encoding="utf-8")
            out = costactivity.with_hook_names(act, log)
            self.assertEqual([e.get("hook", "-") for e in out], ["-", None, "-", GROUNDING])
            self.assertNotIn("hook", act[1])
            # A line cut by a kill is no entry either (telemetry's own reader).
            log.write_text('{"event": "Stop"}\n{"event": "Sto\n{"event": "Stop", "hook": 7}\n',
                           encoding="utf-8")
            self.assertEqual([e.get("hook", "-") for e in costactivity.with_hook_names(act, log)],
                             ["-", None, "-", "7"])
            # A log that doesn't match the record leaves the names unknown.
            for text in ('{"event": "Stop"}\n',
                         '{"event": "Stop"}\n{"event": "PreToolUse", "hook": "g"}\n'):
                log.write_text(text, encoding="utf-8")
                self.assertEqual(costactivity.with_hook_names(act, log), act)
                # Only the raw log names a hook, never the record itself.
                self.assertEqual(costactivity.with_hook_names(
                    [stop(1), dict(logged([]), hook="x"), logged([])], log),
                    [stop(1), logged([]), logged([])])


# -- in process: named_reports on hand-written transcripts -----------------------------------

def assistant(mid, tid, name, inp, parent=None):
    return {"type": "assistant", "parent_tool_use_id": parent,
            "message": {"id": mid, "content": [{"type": "tool_use", "id": tid, "name": name,
                                                "input": inp}]}}


def result(tid, text, parent=None):
    return {"type": "user", "parent_tool_use_id": parent,
            "message": {"content": [{"type": "tool_result", "tool_use_id": tid,
                                     "content": text}]}}


class NamedReports(unittest.TestCase):
    def setUp(self):
        self.case = support.SyntheticCase("C01")
        self.files = [n for n, _, _ in self.case.reports]
        self.key = {"case_id": "C01", "reports": [{"file": n, "sensor": s}
                                                  for n, _, s in self.case.reports]}
        self.dossier = [(n, t) for n, t, _ in self.case.reports]

    def named(self, activity, events):
        loaded = []

        def load():
            loaded.append(True)
            return events
        out = costactivity.named_reports(activity, self.key, load, lambda: self.dossier)
        return out, loaded

    def test_a_sensor_only_read_is_read_but_not_in_full(self):
        name, _, sensor = self.case.reports[1]
        events = [assistant("m1", "t1", "Bash", {"command": "tail -n 1 documents/" + name}),
                  result("t1", sensor + "\n")]
        out, _ = self.named([logged([name], 0)], events)
        self.assertEqual([(x["position"], x["read_after"], x["full_read_after"], x["how"])
                          for x in out["reports"]], [(2, True, False, "Bash")])

    def test_a_subagents_read_counts_as_the_subagent_and_at_its_task_call(self):
        name, body, _ = self.case.reports[0]
        events = [assistant("m1", "t1", "Read", {"file_path": "x"}), result("t1", "nothing"),
                  assistant("m2", "a1", "Agent", {"prompt": "read " + name}),
                  assistant("s1", "t2", "Read", {"file_path": "documents/" + name},
                            parent="a1"),
                  result("t2", body, parent="a1"), result("a1", "done")]
        out, _ = self.named([stop(1), logged([name])], events)
        self.assertEqual([(x["turn"], x["read_after"], x["full_read_after"], x["how"])
                          for x in out["reports"]], [(1, True, True, "subagent")])
        # Fired at turn 2 (the Agent call's message): the subagent's read is not after it.
        out, _ = self.named([logged([name], 2)], events)
        self.assertEqual(out["reports"][0]["read_after"], False)

    def test_unknown_timing_reads_no_transcript(self):
        out, loaded = self.named([logged([self.files[0]]), stop(0), stop(1)], [])
        self.assertEqual(out["reports"][0]["read_after"], None)
        self.assertEqual(loaded, [])

    def test_items_match_reports_by_file_name_only(self):
        out, _ = self.named([logged(["/abs/documents/" + self.files[0],
                                     "x" + self.files[0], self.files[0] + ".bak", 7])],
                            [])
        self.assertEqual((out["report_items"], out["other_items"]), (1, 3))


if __name__ == "__main__":
    unittest.main()
