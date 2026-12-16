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
import unittest

import support
from test_final import FinalWorld
from test_freeze import FILES, RESULT, RESULTS_PUBLIC
from test_lock import EXP

from rig import costactivity, leak, paths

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
