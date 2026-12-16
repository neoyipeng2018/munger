"""Telemetry and the activity list in run records (#28).

Every test runs ``rig run`` against the fake ``claude`` (tests/fake_claude/,
protocol in tests/README.md), replaying a hand-written stream-json fixture,
and reads ``record.json``'s ``telemetry`` and ``activity``. Fixtures
(tests/fixtures/transcripts/, shaped like Claude Code 2.1.341's real output):

* ``stream-json/telemetry.jsonl``: a SessionStart hook adding context, a
  skill call, three file/Bash calls of which two are denied (one only in
  ``tool_result_meta`` and the result's ``permission_denials``, as real
  file-tool denials are), a subagent called as ``Agent`` (model
  ``claude-haiku-5-5``, with its own denied Bash), one called as ``Task`` (each
  with its ``task_started`` event), a
  Stop hook that blocks, a first ``result``, more work, a Stop hook that
  allows and a second, cumulative ``result``. Assistant events of one API
  message share ``message.id`` and its usage, as in the real stream.
* ``stream-json/hook_actions.jsonl``: hook firings covering every action.
* ``session-jsonl/telemetry/``: the persisted session, with each request's
  ``effort``.

Variants (a mismatched usage, no result event, a denied skill) are written
by the tests from these fixtures into temp files.
"""

import json
import re
import unittest
from pathlib import Path

import support
from test_run_record import RecordBase

SONNET = "claude-sonnet-5-5"
HAIKU = "claude-haiku-5-5"
STREAM = support.REPO_ROOT / "tests" / "fixtures" / "transcripts" / "stream-json"

ACTIVITY_KEYS = {"ts", "mechanism", "event", "action", "items", "turn_index", "source",
                 "message"}
TELEMETRY_KEYS = {"results", "turns", "models", "total_cost_usd", "wall_seconds", "tool_calls",
                  "permission_denials", "subagents_started", "skills_invoked", "served_effort",
                  "warnings"}

STREAM_ACTIVITY = [
    {"ts": "2026-01-01T00:00:00.900Z", "mechanism": "hook", "event": "SessionStart",
     "action": "context", "items": [], "turn_index": 0, "source": "stream", "message": None},
    {"ts": "2026-01-01T00:00:02.400Z", "mechanism": "skill", "event": "Skill",
     "action": "context", "items": ["placeholder-skill"], "turn_index": 1, "source": "stream",
     "message": None},
    {"ts": "2026-01-01T00:00:07.000Z", "mechanism": "subagent", "event": "Task",
     "action": "context", "items": ["Explore"], "turn_index": 3, "source": "stream",
     "message": None},
    {"ts": "2026-01-01T00:00:13.000Z", "mechanism": "subagent", "event": "Task",
     "action": "context", "items": ["general-purpose"], "turn_index": 4, "source": "stream",
     "message": None},
    {"ts": "2026-01-01T00:00:20.900Z", "mechanism": "hook", "event": "Stop",
     "action": "block", "items": [], "turn_index": 6, "source": "stream",
     "message": "Placeholder block reason."},
    {"ts": "2026-01-01T00:00:25.900Z", "mechanism": "hook", "event": "Stop",
     "action": "allow", "items": [], "turn_index": 8, "source": "stream",
     "message": None},
]


def fixture_events(name):
    text = (STREAM / (name + ".jsonl")).read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def results(events):
    return [e for e in events if e.get("type") == "result"]


def tool_result_event(events, tool_use_id):
    for e in events:
        if e.get("type") != "user":
            continue
        for block in e["message"]["content"]:
            if isinstance(block, dict) and block.get("tool_use_id") == tool_use_id:
                return e, block
    raise AssertionError("no tool result for %s" % tool_use_id)


class TelemetryBase(RecordBase):
    def telemetry_run(self, fixture="telemetry", session="telemetry", addition_log=None, **fake):
        run_dir, rec = self.full_run(fixture=fixture, session=session, addition_log=addition_log,
                                     **fake)
        return rec["telemetry"], rec["activity"]

    def variant(self, edit, name="telemetry", raw=None):
        """Write fixture ``name`` with ``edit(events)`` applied to a temp file; return its path."""
        events = fixture_events(name)
        edit(events)
        path = self.tmp / ("variant-%s.jsonl" % name)
        lines = [json.dumps(e) for e in events] + (raw or [])
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(path)


class Telemetry(TelemetryBase):
    def setUp(self):
        super().setUp()
        self.tel, self.act = self.telemetry_run()

    def test_telemetry_has_exactly_its_fields(self):
        self.assertEqual(set(self.tel), TELEMETRY_KEYS)

    def test_turns_are_summed_across_every_result_event(self):
        # 9 in the first result, 3 in the second.
        self.assertEqual(self.tel["results"], 2)
        self.assertEqual(self.tel["turns"], 12)

    def test_tokens_and_usd_per_model_come_from_the_last_results_cumulative_usage(self):
        self.assertEqual(self.tel["models"], {
            SONNET: {"input_tokens": 16, "output_tokens": 2400, "cache_read_input_tokens": 45100,
                     "cache_creation_input_tokens": 7550, "cost_usd": 0.25},
            HAIKU: {"input_tokens": 5, "output_tokens": 400, "cache_read_input_tokens": 1000,
                    "cache_creation_input_tokens": 4000, "cost_usd": 0.01},
        })
        self.assertEqual(self.tel["total_cost_usd"], 0.26)

    def test_consistent_usage_gives_no_warning(self):
        # The streamed output_tokens are snapshots taken mid-message (far
        # below the result's), and subagent messages are not all streamed:
        # neither is a mismatch.
        self.assertEqual(self.tel["warnings"], [])

    def test_wall_time_spans_the_transcripts_first_and_last_timestamps(self):
        self.assertAlmostEqual(self.tel["wall_seconds"], 25.85, places=3)

    def test_tool_calls_by_tool_count_agent_and_task_as_one(self):
        self.assertEqual(self.tel["tool_calls"],
                         {"Skill": 1, "Read": 4, "Bash": 2, "Task": 2, "Write": 1})

    def test_permission_denials_from_every_source_once_each(self):
        self.assertEqual(self.tel["permission_denials"], [
            {"tool_use_id": "toolu_t03", "tool_name": "Read", "reason": "rule", "in_subagent": False},
            {"tool_use_id": "toolu_t04", "tool_name": "Bash", "reason": "rule", "in_subagent": False},
            {"tool_use_id": "toolu_t07", "tool_name": "Bash", "reason": "subcommandResults",
             "in_subagent": True},
        ])

    def test_subagents_started_and_skills_invoked(self):
        self.assertEqual(self.tel["subagents_started"], 2)
        self.assertEqual(self.tel["skills_invoked"], {"placeholder-skill": 1})

    def test_served_effort_comes_from_the_persisted_session(self):
        # The stream carries no effort; the persisted session records the
        # effort sent with each request, subagents' included.
        self.assertEqual(self.tel["served_effort"], ["medium", "low"])

    def test_activity_lists_hook_skill_and_subagent_firings_in_stream_order(self):
        self.assertEqual(self.act, STREAM_ACTIVITY)

    def test_activity_entries_have_exactly_their_fields(self):
        for entry in self.act:
            self.assertEqual(set(entry), ACTIVITY_KEYS)

    def test_no_scores(self):
        scoreish = re.compile(r"score|coverage|verdict|reports_read|full_read|line_share", re.I)
        for key in _keys(self.tel):
            self.assertNotRegex(key, scoreish)


class AdditionLog(TelemetryBase):
    def test_addition_log_lines_join_the_activity_list(self):
        log = ('{"event": "Stop", "action": "block", "items": ["02_annual_report.md"]}\n'
               '{"ts": "2026-01-01T00:00:25.800Z", "mechanism": "hook", "event": "Stop", '
               '"action": "allow", "items": [], "turn_index": 8}\n')
        tel, act = self.telemetry_run(addition_log=log)
        self.assertEqual(act[:len(STREAM_ACTIVITY)], STREAM_ACTIVITY)
        self.assertEqual(act[len(STREAM_ACTIVITY):], [
            # Only a hook can reach the log (it is outside the sandbox), so a
            # line without a mechanism is a hook's.
            {"ts": None, "mechanism": "hook", "event": "Stop", "action": "block",
             "items": ["02_annual_report.md"], "turn_index": None, "source": "addition_log",
             "message": None},
            {"ts": "2026-01-01T00:00:25.800Z", "mechanism": "hook", "event": "Stop",
             "action": "allow", "items": [], "turn_index": 8, "source": "addition_log",
             "message": None},
        ])
        self.assertEqual(tel["warnings"], [])

    def test_bad_addition_log_lines_are_warned_about_never_dropped_silently(self):
        log = ('not json\n'
               '[1, 2]\n'
               '{"event": "Stop", "action": "explode", "mechanism": "plugin", "items": "x.md"}\n')
        tel, act = self.telemetry_run(addition_log=log)
        extra = act[len(STREAM_ACTIVITY):]
        # Kept as the addition wrote it, so nothing it said is lost.
        self.assertEqual(extra, [{"ts": None, "mechanism": "plugin", "event": "Stop",
                                  "action": "explode", "items": ["x.md"], "turn_index": None,
                                  "source": "addition_log", "message": None}])
        warnings = "\n".join(tel["warnings"])
        self.assertIn("addition log line 1", warnings)
        self.assertIn("addition log line 2", warnings)
        self.assertIn("'explode'", warnings)
        self.assertIn("'plugin'", warnings)

    def test_no_addition_log_adds_nothing(self):
        _tel, act = self.telemetry_run(addition_log=None)
        self.assertEqual(act, STREAM_ACTIVITY)


class HookActions(TelemetryBase):
    def test_every_hook_outcome_maps_to_an_action(self):
        tel, act = self.telemetry_run(fixture="hook_actions", session=None)
        self.assertEqual([(a["event"], a["action"]) for a in act], [
            ("PreToolUse", "deny"),          # permissionDecision deny
            ("PreToolUse", "deny"),          # exit 2 before a tool
            ("Stop", "block"),               # exit 2
            ("PostToolUse", "error"),        # exit 1: a non-blocking error
            ("UserPromptSubmit", "context"), # plain stdout becomes context
            ("PreToolUse", "allow"),         # permissionDecision allow
            ("Notification", "allow"),       # exit 0, nothing said
            ("SubagentStop", "block"),       # decision block
            ("PostToolUse", "block"),        # continue false
            ("PostToolUse", "context"),      # additionalContext
            ("PermissionRequest", "deny"),   # decision.behavior deny
            ("Stop", "error"),               # cancelled
            ("Stop", "no_response"),         # started, never answered
        ])
        # What the hook told the model: a JSON reason, or stderr on exit 2.
        self.assertEqual([a["message"] for a in act], [
            "Placeholder.", "Placeholder.\n", "Placeholder.\n", None, None, None, None,
            "Placeholder.", "Placeholder.", None, None, None, None])
        for a in act:
            self.assertEqual((a["mechanism"], a["items"], a["turn_index"], a["source"]),
                             ("hook", [], 0, "stream"))
        self.assertEqual(act[0]["ts"], "2026-01-01T00:00:01.900Z")
        self.assertEqual(act[-1]["ts"], "2026-01-01T00:00:13.000Z")
        self.assertIsNone(tel["served_effort"])

    def test_a_hook_event_the_rig_has_never_heard_of_passes_through(self):
        def rename(events):
            for e in events:
                if e.get("hook_event") == "Notification":
                    e["hook_event"] = "SomeFutureEvent"
        path = self.variant(rename, name="hook_actions")
        _tel, act = self.telemetry_run(fixture=path, session=None)
        self.assertIn(("SomeFutureEvent", "allow"), [(a["event"], a["action"]) for a in act])


class Variants(TelemetryBase):
    def test_usage_mismatch_is_recorded_as_a_warning(self):
        def edit(events):
            results(events)[-1]["usage"]["cache_read_input_tokens"] += 1
        tel, _act = self.telemetry_run(fixture=self.variant(edit))
        self.assertEqual(len(tel["warnings"]), 1, tel["warnings"])
        self.assertIn("cache_read_input_tokens", tel["warnings"][0])
        self.assertIn("45101", tel["warnings"][0])
        self.assertIn("45100", tel["warnings"][0])
        # The numbers recorded are still the result's.
        self.assertEqual(tel["models"][SONNET]["cache_read_input_tokens"], 45100)

    def test_cost_mismatch_is_recorded_as_a_warning(self):
        def edit(events):
            results(events)[-1]["total_cost_usd"] = 0.5
        tel, _act = self.telemetry_run(fixture=self.variant(edit))
        self.assertEqual(len(tel["warnings"]), 1, tel["warnings"])
        self.assertIn("total_cost_usd", tel["warnings"][0])
        self.assertEqual(tel["total_cost_usd"], 0.5)

    def test_served_model_missing_from_the_results_usage_is_a_warning(self):
        def edit(events):
            del results(events)[-1]["modelUsage"][HAIKU]
            results(events)[-1]["total_cost_usd"] = 0.25
        tel, _act = self.telemetry_run(fixture=self.variant(edit))
        self.assertEqual(len(tel["warnings"]), 1, tel["warnings"])
        self.assertIn(HAIKU, tel["warnings"][0])

    def test_no_result_event(self):
        def edit(events):
            events[:] = [e for e in events if e.get("type") != "result"]
        tel, act = self.telemetry_run(fixture=self.variant(edit))
        self.assertEqual((tel["results"], tel["turns"], tel["models"], tel["total_cost_usd"]),
                         (0, 0, {}, None))
        self.assertEqual(len(tel["warnings"]), 1, tel["warnings"])
        self.assertIn("no result event", tel["warnings"][0])
        # Denials are still found from the stream's own events.
        self.assertEqual([d["tool_use_id"] for d in tel["permission_denials"]],
                         ["toolu_t03", "toolu_t04", "toolu_t07"])
        self.assertEqual(act, STREAM_ACTIVITY)

    def test_denied_skill_and_failed_subagent(self):
        def edit(events):
            e, block = tool_result_event(events, "toolu_t01")
            block.update(content="Permission to use Skill has been denied.", is_error=True)
            e["tool_result_meta"] = [{"id": "toolu_t01", "refused_by": "dont_ask",
                                      "non_execution_kind": "permission-rule",
                                      "permission_decision": {"decision": "reject",
                                                              "source": "config",
                                                              "reason_type": "mode"}}]
            _e, block = tool_result_event(events, "toolu_t08")
            block.update(content="Agent failed.", is_error=True)
        tel, act = self.telemetry_run(fixture=self.variant(edit))
        self.assertEqual(act[1]["action"], "deny")
        # A failed call is the agent's tool failing, not an addition's error.
        self.assertEqual(act[3]["action"], "tool_error")
        self.assertEqual(tel["skills_invoked"], {})
        self.assertEqual(tel["subagents_started"], 2)
        self.assertEqual(tel["permission_denials"][0],
                         {"tool_use_id": "toolu_t01", "tool_name": "Skill", "reason": "mode",
                          "in_subagent": False})

    def test_unanswered_subagent_has_no_response(self):
        def edit(events):
            e, _block = tool_result_event(events, "toolu_t08")
            events.remove(e)
        _tel, act = self.telemetry_run(fixture=self.variant(edit))
        self.assertEqual(act[3]["action"], "no_response")

    def test_cut_and_unparsable_lines_are_skipped(self):
        path = self.variant(lambda events: None, raw=['{"type": "assistant", "mess'])
        tel, act = self.telemetry_run(fixture=path)
        self.assertEqual(tel["turns"], 12)
        self.assertEqual(act, STREAM_ACTIVITY)

    def test_malformed_events_never_break_the_record(self):
        # Odd shapes a damaged transcript could hold: the run is still
        # collected and its record written (telemetry runs before that).
        odd = [
            {"type": "assistant", "message": {"id": ["x"], "content": [
                {"type": "tool_use", "id": {"a": 1}, "name": {"b": 2}},
                {"type": "tool_use", "id": "toolu_x1", "name": None}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": [1]}]},
             "tool_result_meta": [{"id": [2], "permission_decision": {"decision": "reject"}}]},
            {"type": "system", "subtype": "hook_response", "hook_id": ["h"], "hook_event": "Stop",
             "output": 7, "exit_code": "2", "written_at": "2026-13-45T99:00:00Z"},
            {"type": "result", "num_turns": "many", "modelUsage": {"m": {"costUSD": "x"}},
             "usage": None, "permission_denials": [{"tool_use_id": None}], "total_cost_usd": None},
        ]
        path = self.variant(lambda events: events.extend(odd))
        tel, act = self.telemetry_run(fixture=path)
        self.assertEqual(set(tel), TELEMETRY_KEYS)
        self.assertEqual(tel["turns"], 12)
        self.assertEqual(act[:len(STREAM_ACTIVITY)], STREAM_ACTIVITY)
        self.assertEqual(act[-1]["event"], "Stop")
        self.assertTrue(tel["warnings"])

    def test_no_transcript_at_all(self):
        tel, act = self.telemetry_run(fixture=None, session=None)
        self.assertEqual(set(tel), TELEMETRY_KEYS)
        self.assertEqual((tel["results"], tel["turns"], tel["tool_calls"], tel["models"],
                          tel["permission_denials"], tel["wall_seconds"], tel["served_effort"]),
                         (0, 0, {}, {}, [], None, None))
        self.assertEqual(act, [])


class Robustness(TelemetryBase):
    """Review fixes (#82): a hook's stderr, and lines that make the parser raise."""

    def test_a_stop_block_is_read_from_stdout_even_when_the_hook_also_wrote_stderr(self):
        # ``output`` is the hook's whole output (stdout and stderr); Claude Code
        # parses the JSON decision from stdout alone.
        def edit(events):
            for e in events:
                if e.get("subtype") == "hook_response" and e.get("hook_id") == "hook-0002":
                    e["stderr"] = "DeprecationWarning: placeholder\n"
                    e["output"] = e["stdout"] + e["stderr"]
        _tel, act = self.telemetry_run(fixture=self.variant(edit))
        self.assertEqual((act[4]["event"], act[4]["action"]), ("Stop", "block"))

    def test_a_deeply_nested_addition_log_line_is_a_warning_not_a_lost_record(self):
        log = "[" * 100000 + "\n" + '{"event": "Stop", "action": "allow", "items": []}\n'
        tel, act = self.telemetry_run(addition_log=log)
        self.assertIn("addition log line 1 is not a JSON object", tel["warnings"])
        self.assertEqual([a["action"] for a in act if a["source"] == "addition_log"], ["allow"])

    def test_deeply_nested_hook_output_never_breaks_the_record(self):
        def edit(events):
            for e in events:
                if e.get("subtype") == "hook_response" and e.get("hook_id") == "hook-0003":
                    e["stdout"] = e["output"] = "[" * 100000
        _tel, act = self.telemetry_run(fixture=self.variant(edit))
        self.assertEqual((act[5]["event"], act[5]["action"]), ("Stop", "allow"))

    def test_an_out_of_range_timestamp_never_breaks_the_record(self):
        def edit(events):
            events.insert(1, {"type": "system", "subtype": "placeholder",
                              "written_at": "0001-01-01T00:00:00+01:00"})
        tel, act = self.telemetry_run(fixture=self.variant(edit))
        self.assertEqual(tel["turns"], 12)
        self.assertEqual(act, STREAM_ACTIVITY)


class FollowUps(TelemetryBase):
    """Coordinator follow-ups on #82: message, pairing, no_response, tool_error,
    subagents from task_started."""

    def test_a_huge_hook_message_is_capped_and_the_cut_is_warned_about(self):
        def edit(events):
            for e in events:
                if e.get("subtype") == "hook_response" and e.get("hook_id") == "hook-0002":
                    e["stdout"] = e["output"] = json.dumps({"decision": "block",
                                                            "reason": "x" * 10000})
        tel, act = self.telemetry_run(fixture=self.variant(edit))
        self.assertEqual(act[4]["message"], "x" * 4096)
        self.assertEqual(len(tel["warnings"]), 1, tel["warnings"])
        self.assertIn("truncated", tel["warnings"][0])
        self.assertIn("10000", tel["warnings"][0])

    def test_an_addition_log_message_is_kept(self):
        log = '{"event": "Stop", "action": "block", "items": ["a.md"], "message": "Read a.md"}\n'
        tel, act = self.telemetry_run(addition_log=log)
        self.assertEqual(act[-1]["message"], "Read a.md")
        self.assertEqual(tel["warnings"], [])

    def test_a_hook_firing_without_a_hook_id_is_one_entry(self):
        def edit(events):
            for e in events:
                if e.get("hook_id") == "hook-0002":
                    del e["hook_id"]
        _tel, act = self.telemetry_run(fixture=self.variant(edit))
        self.assertEqual(act, STREAM_ACTIVITY)

    def test_only_hooks_and_the_addition_log_can_say_error(self):
        def edit(events):
            for tid in ("toolu_t01", "toolu_t08"):
                _e, block = tool_result_event(events, tid)
                block.update(content="Failed.", is_error=True)
        _tel, act = self.telemetry_run(fixture=self.variant(edit))
        self.assertEqual([a["action"] for a in act if a["mechanism"] != "hook"],
                         ["tool_error", "context", "tool_error"])
        self.assertNotIn("error", [a["action"] for a in act])

    def test_subagents_started_counts_task_started_events(self):
        # The second Task call fails before a subagent starts.
        def edit(events):
            events[:] = [e for e in events if not (e.get("subtype") == "task_started"
                                                   and e.get("tool_use_id") == "toolu_t08")]
            _e, block = tool_result_event(events, "toolu_t08")
            block.update(content="Agent type 'x' not found.", is_error=True)
        tel, _act = self.telemetry_run(fixture=self.variant(edit))
        self.assertEqual(tel["subagents_started"], 1)

    def test_subagents_started_falls_back_to_task_calls_without_task_started(self):
        def edit(events):
            events[:] = [e for e in events if e.get("subtype") != "task_started"]
        tel, _act = self.telemetry_run(fixture=self.variant(edit))
        self.assertEqual(tel["subagents_started"], 2)


class AdditionAgnostic(unittest.TestCase):
    def test_the_parser_names_no_addition_and_no_case_content(self):
        src = (support.REPO_ROOT / "rig" / "telemetry.py").read_text(encoding="utf-8")
        for word in ("read_before_stop", "unread", "sensor", "documents", "answer_key",
                     "REASON_PREFIX", "read these in full"):
            self.assertNotIn(word.lower(), src.lower(), word)

    def test_telemetry_is_a_runner_file(self):
        from rig.version import RUNNER_FILES
        self.assertIn("rig/telemetry.py", RUNNER_FILES)


def _keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _keys(v)


if __name__ == "__main__":
    unittest.main()
