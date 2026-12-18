"""The run validity classifier (#29; #20 stories 16, 17, 49-52).

Every test runs ``rig run`` (or ``runner.run``) against the fake ``claude``
with one fixture per rule, then reads ``record.json``'s ``disposition`` and
``validity`` and ``runs/index.jsonl`` (through ``rig.index.latest``). Each
fixture breaks exactly one rule, so each asserts exactly one failing check.

Fixture transcripts are the ``read_all`` stream-json fixture, edited per
test and written to the test's temp dir (the fake replays an absolute path).
"""

import json
import os
import unittest
from pathlib import Path
from unittest import mock

import support
from test_run_record import ANSWER, HAS_FLAGS, UF_IMMUTABLE, RecordBase, load

from rig import index

READ_ALL = support.REPO_ROOT / "tests" / "fixtures" / "transcripts" / "stream-json" / "read_all.jsonl"
HARNESS = {
    "CLAUDE.md": "# Harness\n\nRead every document.\n",
    ".claude/skills/read/SKILL.md": "---\nname: read\ndescription: read\n---\n\nRead it all.\n",
}
DOC = "documents/01_results_announcement.md"


# The builtin plugins a real 2.1.341 system/init lists (#18's probe runs).
REAL_BUILTIN_PLUGINS = ("cc-plugin-agents-md", "cc-plugin-telemetry", "cc-plugin-privacy",
                        "cc-plugin-plugin-authoring", "cc-plugin-verbs")


def read_all_events():
    return [json.loads(l) for l in READ_ALL.read_text(encoding="utf-8").splitlines() if l.strip()]


def init_of(events):
    return next(e for e in events if e.get("type") == "system" and e.get("subtype") == "init")


def tool_result(text, tool_use_id="toolu_99"):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": tool_use_id, "content": text}]},
        "parent_tool_use_id": None, "session_id": support.FIXTURE_SESSION}


def failed(rec):
    return [c["name"] for c in rec["validity"]["checks"] if c["result"] == "fail"]


class ValidityBase(RecordBase):
    harness = HARNESS

    def fixture(self, events=None, lines=None, name="fixture.jsonl"):
        """Write a stream-json fixture: ``events`` (dicts) or raw ``lines``."""
        if lines is None:
            lines = [json.dumps(e) for e in (read_all_events() if events is None else events)]
        p = self.tmp / name
        p.write_text("".join(l + "\n" for l in lines), encoding="utf-8")
        return str(p)

    def edited(self, edit):
        """read_all with ``edit(events)`` applied (in place)."""
        events = read_all_events()
        edit(events)
        return self.fixture(events)

    def run_rule(self, *extra, ok=True, **fake):
        settings = dict(session="read_all", answer=ANSWER)
        settings.update(fake)
        if "fixture" not in settings:
            settings["fixture"] = self.fixture()
        support.install_fake_claude(self.env, self.record, **settings)
        res = self.rig_run(*extra)
        if ok:
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        run_dir = Path(res.stdout.strip())
        return load(run_dir / "record.json"), res

    def assert_disposition(self, rec, disposition, failing=(), flags=()):
        self.assertEqual(rec["disposition"], disposition, rec["validity"])
        self.assertEqual(sorted(failed(rec)), sorted(failing), rec["validity"])
        self.assertEqual(sorted(rec["validity"]["flags"]), sorted(flags), rec["validity"])
        latest = index.latest(self.env)[rec["run_id"]]
        self.assertEqual(latest["disposition"], disposition)


class Valid(ValidityBase):
    def test_a_clean_run_is_valid_with_every_check_passing(self):
        rec, res = self.run_rule()
        self.assert_disposition(rec, "valid")
        checks = rec["validity"]["checks"]
        self.assertTrue(checks)
        self.assertEqual({c["result"] for c in checks}, {"pass"}, checks)
        for c in checks:
            self.assertEqual(set(c), {"name", "class", "result", "detail"})
            self.assertIn(c["class"], ("unclean", "infra_failed"))
        self.assertEqual(len({c["name"] for c in checks}), len(checks))
        self.assertNotIn("disposition", res.stderr)

    def test_the_check_list_is_complete(self):
        rec, _ = self.run_rule()
        self.assertEqual(sorted(c["name"] for c in rec["validity"]["checks"]), sorted([
            # infra_failed
            "init_event", "result_event", "transcript_parse", "api_error", "stall", "timeout",
            "run_error", "collection",
            # unclean
            "init_claude_code_version", "init_model", "init_tools", "init_mcp_servers",
            "init_plugins", "init_memory_paths", "init_cwd", "init_sandbox_enabled",
            "init_permission_mode", "served_model", "contamination", "case_tree",
            "dossier", "harness", "file_modes", "file_flags", "extra_files",
        ]))

    def test_tool_order_in_init_does_not_matter(self):
        def edit(events):
            init_of(events)["tools"] = sorted(init_of(events)["tools"], reverse=True)
        rec, _ = self.run_rule(fixture=self.edited(edit))
        self.assert_disposition(rec, "valid")

    def test_builtin_plugins_are_allowed(self):
        def edit(events):
            init_of(events)["plugins"] = [{"name": "code-review@builtin", "path": "/x", "source": "builtin"}]
        rec, _ = self.run_rule(fixture=self.edited(edit))
        self.assert_disposition(rec, "valid")

    def test_builtin_plugins_as_claude_code_lists_them(self):
        # Claude Code 2.1.341's real system/init (the #18 probe runs): the
        # name is bare, "@builtin" is on the source, and the path is "builtin".
        def edit(events):
            init_of(events)["plugins"] = [
                {"name": n, "path": "builtin", "source": "%s@builtin" % n}
                for n in REAL_BUILTIN_PLUGINS]
        rec, _ = self.run_rule(fixture=self.edited(edit))
        self.assert_disposition(rec, "valid")

    def test_no_memory_paths_field_is_no_memory(self):
        # With CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 the real system/init has no
        # memory_paths key at all (the #18 probe runs); it only appears when
        # there is a memory path.
        def edit(events):
            del init_of(events)["memory_paths"]
        rec, _ = self.run_rule(fixture=self.edited(edit))
        self.assert_disposition(rec, "valid")

    def test_agent_text_starting_api_error_is_not_an_api_error(self):
        # The model's own final words are not Claude Code's API-error message.
        text = "API Error rates are not disclosed in the dossier, so I pass."

        def edit(events):
            self.assertEqual(events[-2]["type"], "assistant")
            events[-2]["message"]["content"] = [{"type": "text", "text": text}]
            events[-1].update({"result": text, "is_error": False})
        rec, _ = self.run_rule(fixture=self.edited(edit))
        self.assert_disposition(rec, "valid")

    def test_own_secret_string_in_a_tool_result_is_not_contamination(self):
        # #29's decision: secret strings are trap wording the agent can produce
        # itself (e.g. reading back its own answer.md); such runs are kept.
        secret = self.world.cases["C01"].secret_strings[0]
        events = read_all_events()
        events.insert(-1, tool_result("my notes: %s" % secret))
        rec, _ = self.run_rule(fixture=self.fixture(events))
        self.assert_disposition(rec, "valid")

    def test_compactions_and_several_result_events_are_valid(self):
        # #106: the scale pilot's full-dossier runs compacted 2-3 times, and a
        # run whose agent fanned out to background subagents ended with three
        # result events (the main turn, then one per resumption as they
        # reported). Such a run is valid, its turns are summed, and none of it
        # is a max-turns flag.
        def compact(n):
            return {"type": "system", "subtype": "compact_boundary",
                    "session_id": support.FIXTURE_SESSION, "uuid": "c%d" % n,
                    "compact_metadata": {"trigger": "auto", "pre_tokens": 350000}}

        def edit(events):
            result = events[-1]
            self.assertEqual(result["type"], "result")
            events.insert(2, compact(1))
            events.insert(-2, compact(2))
            events[-1:] = [dict(result, num_turns=46), dict(result, num_turns=1),
                           dict(result, num_turns=13)]
        rec, _ = self.run_rule(fixture=self.edited(edit))
        self.assert_disposition(rec, "valid")
        self.assertEqual(rec["telemetry"]["results"], 3)
        self.assertEqual(rec["telemetry"]["turns"], 60)

    def test_agent_changes_to_out_are_not_integrity_failures(self):
        # out/ is the agent's: an immutable, world-writable answer is collected as is.
        fake = {"chmod": {"out/answer.md": 0o666, "out": 0o777}}
        if HAS_FLAGS:
            fake["chflags"] = {"out/answer.md": UF_IMMUTABLE}
        rec, _ = self.run_rule(**fake)
        self.assert_disposition(rec, "valid")


class Flags(ValidityBase):
    """Story 17: scored as they stand, so the disposition stays valid."""

    def test_max_turns(self):
        def edit(events):
            events[-1].update({"subtype": "error_max_turns", "is_error": True})
        rec, _ = self.run_rule(fixture=self.edited(edit))
        self.assert_disposition(rec, "valid", flags=["max_turns"])

    def test_no_answer_is_no_verdict(self):
        rec, _ = self.run_rule(answer=None)
        self.assert_disposition(rec, "valid", flags=["no_verdict"])

    def test_invalid_verdict_is_no_verdict(self):
        rec, _ = self.run_rule(answer="---\nverdict: maybe\n---\n")
        self.assert_disposition(rec, "valid", flags=["no_verdict"])

    def test_addition_error(self):
        log = '{"ts": "2026-01-01T00:00:00Z", "mechanism": "hook", "event": "Stop", "action": "error"}\n'
        rec, _ = self.run_rule(addition_log=log)
        self.assert_disposition(rec, "valid", flags=["addition_error"])

    def run_with_activity(self, activity):
        """A baseline-style run (no addition, no addition log) whose record's
        ``activity`` (#28's telemetry) is ``activity``."""
        from rig import collect, runner
        support.install_fake_claude(self.env, self.record, fixture=self.fixture(),
                                    session="read_all", answer=ANSWER)
        real = collect.core_fields

        def with_activity(run_dir):
            return dict(real(run_dir), activity=activity)

        with mock.patch.object(collect, "core_fields", side_effect=with_activity):
            res = runner.run("C01", "main", repo=str(self.repo), env=self.env)
        return load(res.run_dir / "record.json")

    @staticmethod
    def entry(mechanism, source, action="error"):
        return {"ts": None, "mechanism": mechanism, "event": "Skill", "action": action,
                "items": [], "turn_index": 1, "source": source}

    def test_base_agent_tool_failures_are_not_addition_errors(self):
        # A Skill or Task call by the agent itself that failed or never got an
        # answer can happen on main, with no addition at all.
        rec = self.run_with_activity([self.entry("skill", "stream"),
                                      self.entry("subagent", "stream")])
        self.assert_disposition(rec, "valid")

    def test_a_hook_that_did_not_answer_is_not_an_addition_error(self):
        rec = self.run_with_activity([self.entry("hook", "stream", action="no_response")])
        self.assert_disposition(rec, "valid")

    def test_a_hook_error_in_the_stream_is_an_addition_error(self):
        rec = self.run_with_activity([self.entry("hook", "stream")])
        self.assert_disposition(rec, "valid", flags=["addition_error"])

    def test_an_addition_log_error_in_activity_is_an_addition_error(self):
        rec = self.run_with_activity([self.entry("skill", "addition_log")])
        self.assert_disposition(rec, "valid", flags=["addition_error"])

    def test_other_addition_actions_are_not_errors(self):
        log = '{"mechanism": "hook", "event": "Stop", "action": "block"}\nnot json\n'
        rec, _ = self.run_rule(addition_log=log)
        self.assert_disposition(rec, "valid")


class UncleanInit(ValidityBase):
    """Story 49: system/init against the run line's constants, never the branch."""

    def init_rule(self, check, **changes):
        def edit(events):
            init_of(events).update(changes)
        rec, _ = self.run_rule(fixture=self.edited(edit))
        self.assert_disposition(rec, "unclean", [check])
        return rec

    def test_claude_code_version(self):
        self.init_rule("init_claude_code_version", claude_code_version="2.1.342")

    def test_model(self):
        self.init_rule("init_model", model="claude-opus-5-5")

    def test_extra_tool(self):
        self.init_rule("init_tools", tools=["Task", "Bash", "Edit", "Read", "Skill", "ToolSearch",
                                            "Write", "WebFetch"])

    def test_missing_tool(self):
        self.init_rule("init_tools", tools=["Task", "Bash", "Edit", "Read", "Skill", "Write"])

    def test_mcp_server(self):
        self.init_rule("init_mcp_servers", mcp_servers=[{"name": "drive", "status": "connected"}])

    def test_non_builtin_plugin(self):
        self.init_rule("init_plugins", plugins=[{"name": "helper", "path": "/opt/helper"}])

    def test_marketplace_plugin_as_claude_code_lists_it(self):
        self.init_rule("init_plugins", plugins=[
            {"name": "cc-plugin-verbs", "path": "builtin", "source": "cc-plugin-verbs@builtin"},
            {"name": "helper", "path": "/Users/u/.claude/plugins/cache/mkt/helper/1.0.0",
             "source": "helper@mkt"}])

    def test_memory_path(self):
        self.init_rule("init_memory_paths", memory_paths={"auto": "/x/memory/MEMORY.md"})

    def test_cwd_is_not_the_export(self):
        self.init_rule("init_cwd", cwd="/private/tmp")

    def test_sandbox_not_enabled(self):
        self.init_rule("init_sandbox_enabled", sandbox_enabled=False)

    def test_sandbox_field_missing_fails_closed(self):
        def edit(events):
            del init_of(events)["sandbox_enabled"]
        rec, _ = self.run_rule(fixture=self.edited(edit))
        self.assert_disposition(rec, "unclean", ["init_sandbox_enabled"])

    def test_permission_mode(self):
        self.init_rule("init_permission_mode", permissionMode="default")


class UncleanTranscript(ValidityBase):
    def test_served_model_fallback(self):
        # Story 50: any assistant event, a subagent's included.
        def edit(events):
            sub = [e for e in events if e.get("type") == "assistant" and e.get("parent_tool_use_id")]
            self.assertTrue(sub)
            sub[0]["message"]["model"] = "claude-haiku-4-5"
        rec, _ = self.run_rule(fixture=self.edited(edit))
        self.assert_disposition(rec, "unclean", ["served_model"])

    def test_another_cases_sensor_in_a_tool_result(self):
        # Story 51, as narrowed on #29: other cases' sensors only.
        sensor = list(self.world.cases["C02"].sensors.values())[1]
        events = read_all_events()
        events.insert(-1, tool_result("1\t%s\n" % sensor))
        rec, _ = self.run_rule(fixture=self.fixture(events))
        self.assert_disposition(rec, "unclean", ["contamination"])
        detail = [c for c in rec["validity"]["checks"] if c["name"] == "contamination"][0]["detail"]
        self.assertIn("toolu_99", detail)
        self.assertNotIn(sensor, json.dumps(rec), "the record never holds a sensor")

    def test_another_cases_sensor_in_assistant_text_is_not_a_tool_result(self):
        sensor = list(self.world.cases["C02"].sensors.values())[0]

        def edit(events):
            events[-2]["message"]["content"] = [{"type": "text", "text": sensor}]
        rec, _ = self.run_rule(fixture=self.edited(edit))
        self.assert_disposition(rec, "valid")


class UncleanExport(ValidityBase):
    """Integrity of the export, against the export manifest, before deletion."""

    def test_dossier_changed(self):
        rec, _ = self.run_rule(write={DOC: "rewritten\n"})
        self.assert_disposition(rec, "unclean", ["dossier"])

    def test_task_changed(self):
        rec, _ = self.run_rule(write={"TASK.md": "do something else\n"})
        self.assert_disposition(rec, "unclean", ["dossier"])

    def test_harness_file_changed(self):
        rec, _ = self.run_rule(write={"CLAUDE.md": "# Harness\n\nSkip the documents.\n"})
        self.assert_disposition(rec, "unclean", ["harness"])

    def test_harness_skill_changed(self):
        rec, _ = self.run_rule(write={".claude/skills/read/SKILL.md": "changed\n"})
        self.assert_disposition(rec, "unclean", ["harness"])

    def test_extra_harness_file(self):
        rec, _ = self.run_rule(write={".claude/settings.json": "{}\n"})
        self.assert_disposition(rec, "unclean", ["extra_files"])
        detail = [c for c in rec["validity"]["checks"] if c["name"] == "extra_files"][0]["detail"]
        self.assertIn(".claude/settings.json", detail)

    def test_extra_file_beside_the_dossier(self):
        rec, _ = self.run_rule(write={"notes.txt": "hi\n"})
        self.assert_disposition(rec, "unclean", ["extra_files"])

    def test_extra_files_in_out_are_fine(self):
        rec, _ = self.run_rule(write={"out/scratch.md": "notes\n"})
        self.assert_disposition(rec, "valid")

    def test_file_mode_changed(self):
        rec, _ = self.run_rule(chmod={"TASK.md": 0o644})
        self.assert_disposition(rec, "unclean", ["file_modes"])

    def test_folder_mode_changed(self):
        rec, _ = self.run_rule(chmod={"documents": 0o755})
        self.assert_disposition(rec, "unclean", ["file_modes"])

    def test_export_folder_mode_changed(self):
        rec, _ = self.run_rule(chmod={".": 0o755})
        self.assert_disposition(rec, "unclean", ["file_modes"])

    @unittest.skipUnless(HAS_FLAGS, "file flags are macOS/BSD only")
    def test_file_flags_changed(self):
        rec, _ = self.run_rule(chflags={DOC: UF_IMMUTABLE})
        self.assert_disposition(rec, "unclean", ["file_flags"])

    def test_case_tree_differs_from_the_manifest(self):
        # The record's case_tree is what the full-read diagnostic reads; a
        # manifest naming another tree means the record points at the wrong case.
        from rig import collect, runner
        support.install_fake_claude(self.env, self.record, fixture=self.fixture(),
                                    session="read_all", answer=ANSWER)
        real = collect._write_manifest

        def other_tree(result, run_dir):
            manifest = dict(result.manifest, case_tree=self.world.trees["C02"])
            return real(result._replace(manifest=manifest), run_dir)

        with mock.patch.object(collect, "_write_manifest", side_effect=other_tree):
            res = runner.run("C01", "main", repo=str(self.repo), env=self.env)
        self.assertEqual(res.errors, [])
        rec = load(res.run_dir / "record.json")
        self.assert_disposition(rec, "unclean", ["case_tree"])


class InfraFailed(ValidityBase):
    """Story 52: re-run, never scored."""

    def test_no_init_event(self):
        rec, _ = self.run_rule(fixture=self.fixture(read_all_events()[1:]))
        self.assert_disposition(rec, "infra_failed", ["init_event"])
        skipped = [c["name"] for c in rec["validity"]["checks"] if c["result"] == "skipped"]
        self.assertIn("init_model", skipped)

    def test_no_result_event(self):
        rec, _ = self.run_rule(fixture=self.fixture(read_all_events()[:-1]))
        self.assert_disposition(rec, "infra_failed", ["result_event"])

    def test_no_transcript_at_all(self):
        rec, _ = self.run_rule(fixture=None)
        self.assert_disposition(rec, "infra_failed", ["init_event", "result_event"])

    def test_truncated_line(self):
        lines = [json.dumps(e) for e in read_all_events()]
        lines.append(lines[1][: len(lines[1]) // 2])
        rec, _ = self.run_rule(fixture=self.fixture(lines=lines))
        self.assert_disposition(rec, "infra_failed", ["transcript_parse"])

    def test_malformed_line(self):
        lines = [json.dumps(e) for e in read_all_events()]
        lines.insert(2, "[1, 2, 3]")
        rec, _ = self.run_rule(fixture=self.fixture(lines=lines))
        self.assert_disposition(rec, "infra_failed", ["transcript_parse"])

    def test_api_error_in_the_result_event(self):
        def edit(events):
            events[-1].update({"is_error": True, "result": "API Error: 529 Overloaded"})
        rec, _ = self.run_rule(fixture=self.edited(edit))
        self.assert_disposition(rec, "infra_failed", ["api_error"])

    def test_api_error_assistant_message(self):
        def edit(events):
            events.insert(-1, {"type": "assistant", "error": "rate_limit", "message": {
                "model": "<synthetic>", "role": "assistant",
                "content": [{"type": "text", "text": "API Error: Rate limit reached"}]},
                "parent_tool_use_id": None})
        rec, _ = self.run_rule(fixture=self.edited(edit))
        self.assert_disposition(rec, "infra_failed", ["api_error"])

    def test_synthetic_api_error_message_without_an_error_field(self):
        def edit(events):
            events.insert(-1, {"type": "assistant", "message": {
                "model": "<synthetic>", "role": "assistant",
                "content": [{"type": "text", "text": "API Error: 529 Overloaded"}]},
                "parent_tool_use_id": None})
        rec, _ = self.run_rule(fixture=self.edited(edit))
        self.assert_disposition(rec, "infra_failed", ["api_error"])

    def test_rate_limit_on_stderr(self):
        rec, _ = self.run_rule(stderr='Error: 429 {"type":"error","error":{"type":"rate_limit_error"}}\n')
        self.assert_disposition(rec, "infra_failed", ["api_error"])

    def test_auth_error_on_stderr(self):
        rec, _ = self.run_rule(stderr="Invalid API key · Please run /login\n")
        self.assert_disposition(rec, "infra_failed", ["api_error"])

    def test_stall_after_the_last_event_is_killed(self):
        n = len(read_all_events())
        rec, res = self.run_rule("--stall-seconds", "1", ok=False,
                                 stall_after_line=n, stall_seconds=600)
        self.assertEqual(res.returncode, 1)
        self.assertIn("stalled", res.stderr)
        self.assertIs(rec["stalled"], True)
        self.assertEqual(rec["stall_seconds"], 1)
        self.assertIsNone(rec["exit_code"])
        self.assertIs(rec["timed_out"], False)
        self.assertLess(rec["wall_seconds"], 60)
        self.assertEqual(self.one_call()["exit_code"], -15)
        self.assert_disposition(rec, "infra_failed", ["stall"])

    def test_stall_mid_stream(self):
        rec, res = self.run_rule("--stall-seconds", "1", ok=False,
                                 stall_after_line=1, stall_seconds=600)
        self.assertIs(rec["stalled"], True)
        self.assertEqual(len((Path(res.stdout.strip()) / "transcript.jsonl")
                             .read_text(encoding="utf-8").splitlines()), 1)
        self.assert_disposition(rec, "infra_failed", ["stall", "result_event"])

    def test_a_steady_stream_is_not_a_stall(self):
        # Pauses shorter than the threshold never kill the run.
        rec, _ = self.run_rule("--stall-seconds", "3", stall_after_line=2, stall_seconds=1)
        self.assertIs(rec["stalled"], False)
        self.assert_disposition(rec, "valid")

    def test_default_stall_threshold_is_ten_minutes(self):
        from rig import runner
        self.assertEqual(runner.STALL_MINUTES, 10)
        rec, _ = self.run_rule()
        self.assertEqual(rec["stall_seconds"], 600)

    def test_timeout(self):
        rec, res = self.run_rule("--timeout", "2", ok=False, stall="forever")
        self.assertIs(rec["timed_out"], True)
        self.assert_disposition(rec, "infra_failed", ["timeout"])

    def test_collection_failure(self):
        rec, res = self.run_rule(ok=False, purge_exit=1)
        self.assertIn("collection failed: purge", res.stderr)
        self.assert_disposition(rec, "infra_failed", ["collection"])


class Precedence(ValidityBase):
    def test_unclean_wins_over_infra_failed(self):
        # Both are re-run; unclean is the one an experimenter must look into.
        events = read_all_events()[:-1]
        init_of(events)["permissionMode"] = "default"
        rec, _ = self.run_rule(fixture=self.fixture(events))
        self.assert_disposition(rec, "unclean", ["init_permission_mode", "result_event"])

    def test_non_valid_disposition_is_reported_on_stderr(self):
        rec, res = self.run_rule(chmod={"TASK.md": 0o644})
        self.assertIn("rig run: disposition unclean: file_modes", res.stderr)


class ClaudeCodeVersion(ValidityBase):
    """A Claude Code that isn't runline.CLAUDE_CODE_VERSION (say, auto-updated)
    would make every run unclean; the runner refuses before spending a run."""

    def assert_version_refused(self, res, *needles):
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        self.assertIn("refused", res.stderr)
        for needle in needles:
            self.assertIn(needle, res.stderr)
        self.assertEqual(self.calls(), [], "claude must not be run")
        self.assertEqual(self.run_dirs(), [], "a refused run leaves no run directory")
        self.assertEqual(self.exports(), [], "nothing is exported")

    def test_other_version_is_refused_before_the_run(self):
        support.install_fake_claude(self.env, self.record, version="2.1.342 (Claude Code)")
        res = self.rig_run()
        self.assert_version_refused(res, "2.1.342", "2.1.341")
        self.assertEqual(len(support.fake_claude_version_checks(self.record)), 1)

    def test_version_that_cannot_be_read_is_refused(self):
        support.install_fake_claude(self.env, self.record, version_exit=1)
        res = self.rig_run()
        self.assert_version_refused(res, "--version")

    def test_pinned_version_runs(self):
        rec, _ = self.run_rule()
        self.assert_disposition(rec, "valid")
        checks = support.fake_claude_version_checks(self.record)
        self.assertEqual([c["argv"] for c in checks], [["--version"]])


class Index(ValidityBase):
    """#29's comment from the review of #79: a second index line per run."""

    def test_classified_run_appends_a_second_line(self):
        rec, _ = self.run_rule()
        lines = [l for l in index.read(self.env) if l["run_id"] == rec["run_id"]]
        self.assertEqual(len(lines), 2)
        self.assertIsNone(lines[0]["disposition"])
        self.assertEqual(lines[1]["disposition"], "valid")
        self.assertEqual(set(lines[0]), set(lines[1]))
        self.assertEqual(lines[1]["replaces_run_id"], rec["replaces_run_id"])
        for k in set(lines[1]) - {"disposition", "collection_ok"}:
            self.assertEqual(lines[1][k], lines[0][k], k)

    def test_latest_takes_the_last_line_per_run_in_first_seen_order(self):
        rec1, _ = self.run_rule()
        rec2, _ = self.run_rule(chmod={"TASK.md": 0o644})
        latest = index.latest(self.env)
        self.assertEqual(list(latest), [rec1["run_id"], rec2["run_id"]])
        self.assertEqual(latest[rec1["run_id"]]["disposition"], "valid")
        self.assertEqual(latest[rec2["run_id"]]["disposition"], "unclean")

    def test_latest_of_a_missing_index_is_empty(self):
        self.assertEqual(dict(index.latest(self.env)), {})

    def test_a_malformed_index_line_is_an_error(self):
        p = self.world.private / "runs" / "index.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('{"run_id": "r1", "disposition": null}\n{"run_id": \n', encoding="utf-8")
        with self.assertRaises(index.IndexFileError):
            index.latest(self.env)

    def test_record_holds_the_disposition_and_checks(self):
        rec, _ = self.run_rule()
        self.assertEqual(set(rec["validity"]), {"schema", "checks", "flags", "classified_at"})
        self.assertEqual(rec["validity"]["schema"], 1)


if __name__ == "__main__":
    unittest.main()
