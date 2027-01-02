"""Run collection and the core run record (#27).

Every test runs ``rig run`` (or ``runner.run``) against the fake ``claude``
(tests/fake_claude/, protocol in tests/README.md) in a throwaway world, then
looks at what is left: the run directory, ``runs/index.jsonl``, the export
root, the Claude projects folder and the fake's record of its calls.
"""

import hashlib
import json
import os
import re
import subprocess
import threading
import unittest
from pathlib import Path
from unittest import mock

import support
from test_run import RunBase, expected_disallowed, expected_settings

from rig import index, paths

RUN_ID = re.compile(r"\Ar\d{8}T\d{6}Z-[0-9a-f]{8}\Z")
ANSWER = "---\nverdict: pass\n---\n\nPlaceholder reasoning.\n"
ADDITION = '{"mechanism": "hook", "event": "Stop", "action": "block"}\n'
UF_IMMUTABLE = 0x2  # chflags uchg
UF_APPEND = 0x4     # chflags uappnd
HAS_FLAGS = hasattr(os, "chflags") and hasattr(os.stat_result, "st_flags")

# record.json's fields (#27): the core record, plus the placeholders later
# tickets fill. Spelled out here, not imported, so a change must change the test.
RECORD_FIELDS = {
    "schema", "run_id", "experiment", "arm", "run_number", "replaces_run_id", "replaces_reason",
    "case_id", "case_tree", "case_set_ref", "case_set_version",
    "branch", "harness_commit", "harness_hash", "exported_files", "runner_version",
    "requested_model", "requested_effort", "served_models", "claude_code_version",
    "system_init", "transcript_unparsed_lines",
    "settings", "disallowed_tools", "argv", "env_added", "claude_path",
    "export", "session_id", "session_dir", "addition_log",
    "timeout_seconds", "started_at", "ended_at", "wall_seconds", "exit_code", "timed_out",
    "stall_seconds", "stalled", "error", "collection", "collected_at",
    "validity", "disposition", "telemetry", "activity", "lock_hashes",
    "selftest_bypassed", "selftest_probe", "selftest_pass",  # the self-test gate, #34
}
INDEX_FIELDS = {"run_id", "experiment", "arm", "run_number", "replaces_run_id", "replaces_reason",
                "case_id", "case_tree", "case_set_version", "branch", "harness_commit",
                "harness_hash", "runner_version", "requested_model", "requested_effort",
                "claude_code_version", "exit_code", "timed_out", "disposition",
                "selftest_bypassed", "selftest_probe", "collection_ok"}
SCOREISH = re.compile(r"score|coverage|verdict|reports_read|full_read|line_share", re.I)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def keys_deep(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from keys_deep(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from keys_deep(v)


def ls_tree_hash(repo, ref, env):
    out = subprocess.run(["git", "ls-tree", "-r", ref, "--", ".claude", "CLAUDE.md", "AGENTS.md"],
                         cwd=str(repo), env=env, capture_output=True, check=True).stdout
    return hashlib.sha256(out).hexdigest()


class RecordBase(RunBase):
    def full_run(self, **fake):
        settings = dict(fixture="read_all", session="read_all", answer=ANSWER,
                        addition_log=ADDITION)
        settings.update(fake)
        support.install_fake_claude(self.env, self.record, **settings)
        run_dir = self.ok_run()
        return run_dir, load(run_dir / "record.json")

    def purges(self):
        return support.fake_claude_purges(self.record)

    def raw_index(self):
        p = self.world.private / "runs" / "index.jsonl"
        if not p.exists():
            return []
        return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l]

    def index(self):
        """One entry per run: the last line per run_id, as every reader takes it (#29)."""
        return list(index.latest(self.env).values())


class Layout(RecordBase):
    def setUp(self):
        super().setUp()
        self.run_dir, self.rec = self.full_run()
        self.call = self.one_call()
        self.export = Path(self.call["cwd"])
        self.sid = self.rec["session_id"]

    def test_run_directory_is_named_by_run_id_under_private_runs(self):
        self.assertRegex(self.run_dir.name, RUN_ID)
        self.assertEqual(self.run_dir.parent, self.world.private / "runs")
        self.assertEqual(self.rec["run_id"], self.run_dir.name)

    def test_full_layout(self):
        files = sorted(str(p.relative_to(self.run_dir)) for p in self.run_dir.rglob("*"))
        self.assertEqual(files, sorted([
            "record.json", "transcript.jsonl", "stderr.log", "answer.md",
            "export-manifest.json", "addition-log.jsonl",
            "session", "session/%s.jsonl" % self.sid, "session/subagents",
            "session/subagents/agent-a0f1c2d3e4.jsonl",
        ]), files)

    def test_answer_is_copied(self):
        self.assertEqual((self.run_dir / "answer.md").read_text(encoding="utf-8"), ANSWER)
        self.assertEqual(self.rec["collection"]["answer"], "copied")

    def test_session_files_are_copied_with_this_runs_ids(self):
        main = (self.run_dir / "session" / (self.sid + ".jsonl")).read_text(encoding="utf-8")
        self.assertIn(self.sid, main)
        self.assertNotIn(support.FIXTURE_SESSION, main)
        sub = (self.run_dir / "session" / "subagents" / "agent-a0f1c2d3e4.jsonl").read_text(encoding="utf-8")
        self.assertIn(str(self.export), sub)
        self.assertEqual(self.rec["collection"]["session"]["files"],
                         ["%s.jsonl" % self.sid, "subagents/agent-a0f1c2d3e4.jsonl"])

    def test_purge_is_invoked_once_for_the_runs_project_after_the_copy(self):
        purges = self.purges()
        self.assertEqual(len(purges), 1)
        self.assertEqual(purges[0]["argv"], ["purge", str(self.export), "--yes"])
        self.assertEqual(purges[0]["exit_code"], 0)
        self.assertTrue(purges[0]["stdin_is_dev_null"])
        # The purge ran after the copy: the project is gone, the copy is not.
        project = paths.claude_project_dir(self.export, env=self.env)
        self.assertFalse(project.exists())
        self.assertTrue((self.run_dir / "session" / (self.sid + ".jsonl")).is_file())
        self.assertEqual(self.rec["collection"]["purge"]["argv"][1:],
                         ["purge", str(self.export), "--yes"])
        self.assertGreaterEqual(purges[0]["started"], self.one_call()["ended"])

    def test_purge_gets_the_run_environment(self):
        env = self.purges()[0]["env"]
        for name in env:
            self.assertFalse(name.startswith(("MUNGER_", "ANTHROPIC_")), name)
        self.assertNotIn("CLAUDE_CONFIG_DIR", env)

    def test_export_its_manifest_and_addition_log_are_deleted(self):
        self.assertFalse(os.path.lexists(str(self.export)))
        self.assertFalse(os.path.lexists(str(self.export) + ".addition-log.jsonl"))
        self.assertEqual(os.listdir(str(self.world.export_root)), [])
        self.assertEqual(os.listdir(str(self.world.private / "exports")), [])
        self.assertIs(self.rec["collection"]["export_removed"], True)
        self.assertEqual(self.rec["collection"]["errors"], [])

    def test_addition_log_is_copied_before_the_export_is_removed(self):
        self.assertEqual((self.run_dir / "addition-log.jsonl").read_text(encoding="utf-8"), ADDITION)
        self.assertEqual(self.rec["collection"]["addition_log"], "copied")

    def test_export_manifest_is_the_exporters(self):
        manifest = load(self.run_dir / "export-manifest.json")
        self.assertEqual(manifest["export"], str(self.export))
        self.assertEqual(manifest["case_id"], "C01")
        self.assertEqual(manifest["case_commit"], self.world.cases_sha)
        self.assertEqual(manifest["harness_commit"], self.sha)
        # Every file the agent saw, with its sha256.
        seen = set(self.call["cwd_files"])
        self.assertEqual(seen - set(manifest["files"]), {"documents", "out"})
        task = self.world.cases["C01"].files()["cases/C01/TASK.md"].encode("utf-8")
        self.assertEqual(manifest["files"]["TASK.md"], hashlib.sha256(task).hexdigest())
        self.assertEqual(self.rec["exported_files"], manifest["files"])

    def test_record_has_exactly_the_core_fields(self):
        self.assertEqual(set(self.rec), RECORD_FIELDS)

    def test_record_core_values(self):
        rec, export = self.rec, str(self.export)
        self.assertEqual(rec["schema"], 1)
        # Every run in these tests goes through the test-only gate bypass (#34).
        self.assertTrue(rec["selftest_bypassed"])
        self.assertFalse(rec["selftest_probe"])
        self.assertIsNone(rec["selftest_pass"])
        self.assertIsNone(rec["experiment"])
        self.assertIsNone(rec["arm"])
        self.assertIsNone(rec["run_number"])
        self.assertIsNone(rec["replaces_run_id"])
        self.assertIsNone(rec["replaces_reason"])
        self.assertEqual(rec["case_id"], "C01")
        self.assertEqual(rec["case_tree"], self.world.trees["C01"])
        # The case-set ref is the one resolved case commit the export used.
        self.assertEqual(rec["case_set_ref"], self.world.cases_sha)
        set_version = self.world.rig("set-version")
        self.assertEqual(rec["case_set_version"], set_version.stdout.strip(), set_version.stderr)
        self.assertEqual(rec["branch"], "main")
        self.assertEqual(rec["harness_commit"], self.sha)
        self.assertEqual(rec["harness_hash"], ls_tree_hash(self.repo, self.sha, self.env))
        self.assertEqual(rec["runner_version"], self.world.rig("runner-version").stdout.strip())
        self.assertEqual(rec["requested_model"], "claude-sonnet-5-5")
        self.assertEqual(rec["requested_effort"], "medium")
        self.assertEqual(rec["settings"], expected_settings(str(self.world.export_root), export))
        self.assertEqual(rec["disallowed_tools"], expected_disallowed(export))
        self.assertEqual(rec["exit_code"], 0)
        self.assertIs(rec["timed_out"], False)
        self.assertIsNone(rec["error"])
        for field in ("started_at", "ended_at", "collected_at"):
            self.assertRegex(rec[field], r"\A\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ\Z")
        self.assertGreaterEqual(rec["wall_seconds"], 0)
        # Filled from the transcript (#28; tests/test_telemetry.py).
        self.assertIsInstance(rec["telemetry"], dict)
        self.assertIsInstance(rec["activity"], list)
        # #29 classifies every run (tests/test_validity.py).
        self.assertEqual(rec["disposition"], "valid")
        self.assertIs(rec["stalled"], False)
        # A plain run has no PREREG/FREEZE in force (#40; gated runs: test_lock.py).
        self.assertEqual(rec["lock_hashes"], {"prereg_sha256": None, "freeze_sha256": None,
                                              "baseline_commit": None})

    def test_claude_code_version_and_verbatim_init_come_from_the_transcript(self):
        first = (self.run_dir / "transcript.jsonl").read_text(encoding="utf-8").splitlines()[0]
        init = json.loads(first)
        self.assertEqual(init["subtype"], "init")
        self.assertEqual(self.rec["system_init"], init)
        self.assertEqual(self.rec["claude_code_version"], "2.1.341")
        self.assertEqual(self.rec["served_models"], ["claude-sonnet-5-5"])
        self.assertEqual(self.rec["transcript_unparsed_lines"], 0)

    def test_record_uses_case_id_and_rig_score_reads_it(self):
        res = self.world.rig("score", str(self.run_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["case_id"], "C01")

    def test_one_index_entry_per_run(self):
        # Two lines (first indexed, then classified, #29); the last one counts.
        raw = self.raw_index()
        self.assertEqual([l["run_id"] for l in raw], [self.rec["run_id"]] * 2)
        self.assertEqual([l["disposition"] for l in raw], [None, "valid"])
        lines = self.index()
        self.assertEqual(len(lines), 1)
        self.assertEqual(set(lines[0]), INDEX_FIELDS)
        for k in INDEX_FIELDS - {"collection_ok"}:
            self.assertEqual(lines[0][k], self.rec[k], k)
        self.assertIs(lines[0]["collection_ok"], True)
        self.assertEqual((lines[0]["branch"], lines[0]["harness_commit"]), ("main", self.sha))
        self.assertEqual((lines[0]["exit_code"], lines[0]["timed_out"]), (0, False))
        run_dir2, rec2 = self.full_run()
        lines = self.index()
        self.assertEqual([l["run_id"] for l in lines], [self.rec["run_id"], rec2["run_id"]])


class NoScores(RecordBase):
    def test_record_and_index_never_hold_a_score(self):
        run_dir, rec = self.full_run()
        # Scoring the run writes nothing back.
        self.assertEqual(self.world.rig("score", str(run_dir), "--full-read").returncode, 0)
        rec = load(run_dir / "record.json")
        found = [k for k in keys_deep(rec) if SCOREISH.search(k)]
        self.assertEqual(found, [])
        for line in self.index():
            self.assertEqual([k for k in keys_deep(line) if SCOREISH.search(k)], [])
        self.assertEqual(sorted(p.name for p in run_dir.glob("*score*")), [])


class ServedModels(RecordBase):
    def test_every_distinct_served_model_in_order_and_unparsed_lines_counted(self):
        events = support.read_jsonl(support.STREAM_JSON / "read_all.jsonl")
        sub = dict(events[1], parent_tool_use_id="toolu_99")
        sub["message"] = dict(sub["message"], model="claude-haiku-5-5")
        lines = [json.dumps(e) for e in events[:2]] + [json.dumps(sub), '{"type": "assist']
        lines += [json.dumps(e) for e in events[2:]]
        fixture = self.tmp / "models.jsonl"
        fixture.write_text("\n".join(lines) + "\n", encoding="utf-8")
        run_dir, rec = self.full_run(fixture=str(fixture))
        self.assertEqual(rec["served_models"], ["claude-sonnet-5-5", "claude-haiku-5-5"])
        self.assertEqual(rec["transcript_unparsed_lines"], 1)

    def test_a_deeply_nested_transcript_line_is_unparsed_not_a_lost_record(self):
        events = support.read_jsonl(support.STREAM_JSON / "read_all.jsonl")
        lines = [json.dumps(e) for e in events[:2]] + ["[" * 100000]
        lines += [json.dumps(e) for e in events[2:]]
        fixture = self.tmp / "deep.jsonl"
        fixture.write_text("\n".join(lines) + "\n", encoding="utf-8")
        run_dir, rec = self.full_run(fixture=str(fixture))
        self.assertEqual(rec["transcript_unparsed_lines"], 1)

    def test_no_transcript_gives_nulls(self):
        run_dir, rec = self.full_run(fixture=None)
        self.assertIsNone(rec["system_init"])
        self.assertIsNone(rec["claude_code_version"])
        self.assertEqual(rec["served_models"], [])


class HarnessHash(RecordBase):
    """sha256 of ``git ls-tree -r <sha> -- .claude CLAUDE.md AGENTS.md``: it moves
    with the harness and with nothing else."""

    def commit_on(self, branch, files, base="main"):
        support.git(self.repo, "checkout", "-q", "-b", branch, base, env=self.env)
        for rel, text in files.items():
            p = self.repo / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        support.git(self.repo, "add", "-A", env=self.env)
        support.git(self.repo, "commit", "-q", "-m", branch, env=self.env)
        support.git(self.repo, "checkout", "-q", "main", env=self.env)

    def hash_of(self, branch):
        support.install_fake_claude(self.env, self.record)
        rec = load(self.ok_run(branch=branch) / "record.json")
        return rec["harness_hash"]

    def test_differs_with_dot_claude_and_not_with_other_files(self):
        self.commit_on("docs", {"README.md": "# munger\n\nMore docs.\n", "rig/x.py": "# x\n"})
        self.commit_on("hook", {".claude/settings.json": '{"hooks": {}}\n'})
        self.commit_on("hook2", {".claude/settings.json": '{"hooks": {"Stop": []}}\n'})
        self.commit_on("hook-docs", {"README.md": "# changed\n"}, base="hook")
        main, docs = self.hash_of("main"), self.hash_of("docs")
        hook, hook2, hook_docs = self.hash_of("hook"), self.hash_of("hook2"), self.hash_of("hook-docs")
        self.assertEqual(main, docs)
        self.assertEqual(hook, hook_docs)
        self.assertNotEqual(main, hook)
        self.assertNotEqual(hook, hook2)
        self.assertEqual(hook, ls_tree_hash(self.repo, "hook", self.env))
        self.assertEqual(main, hashlib.sha256(b"").hexdigest())

    def test_user_git_config_does_not_change_it(self):
        # The reuse key (#42) must not depend on the experimenter's git config:
        # core.quotePath changes how ls-tree prints a non-ASCII path.
        self.commit_on("accent", {".claude/skills/café/SKILL.md": "# Café\n"})
        hashes = []
        for quote in ("true", "false"):
            cfg = self.tmp / ("gitconfig-%s" % quote)
            cfg.write_text("[core]\n\tquotePath = %s\n" % quote, encoding="utf-8")
            self.env["GIT_CONFIG_GLOBAL"] = str(cfg)
            hashes.append(self.hash_of("accent"))
        self.assertEqual(hashes[0], hashes[1])
        self.env["GIT_CONFIG_GLOBAL"] = os.devnull
        self.assertEqual(hashes[0], ls_tree_hash(self.repo, "accent", self.env))

    def test_claude_md_and_agents_md_count(self):
        self.commit_on("cmd", {"CLAUDE.md": "# Harness\n"})
        self.commit_on("agents", {"AGENTS.md": "# Harness\n"})
        hashes = {self.hash_of(b) for b in ("main", "cmd", "agents")}
        self.assertEqual(len(hashes), 3)


class WholeProjectFolderIsCopied(RecordBase):
    def test_everything_the_purge_deletes_is_copied_first(self):
        extra = {"other.jsonl.superseded-1700000000": '{"set": "aside"}\n',
                 "memory/MEMORY.md": "# notes\n"}
        run_dir, rec = self.full_run(project_files=extra)
        self.assertEqual(rec["collection"]["errors"], [])
        for rel, text in extra.items():
            self.assertEqual((run_dir / "session" / "project" / rel).read_text(encoding="utf-8"),
                             text)
        sid = rec["session_id"]
        self.assertEqual(rec["collection"]["session"]["files"], sorted([
            "%s.jsonl" % sid, "subagents/agent-a0f1c2d3e4.jsonl",
            "project/other.jsonl.superseded-1700000000", "project/memory/MEMORY.md"]))
        self.assertEqual(len(self.purges()), 1)


class AnswerHandling(RecordBase):
    def test_no_answer_means_no_answer_file(self):
        run_dir, rec = self.full_run(answer=None)
        self.assertFalse((run_dir / "answer.md").exists())
        self.assertEqual(rec["collection"]["answer"], "absent")
        self.assertEqual(rec["collection"]["errors"], [])

    def test_no_working_ledger_is_absent(self):
        run_dir, rec = self.full_run()
        self.assertFalse((run_dir / "working.md").exists())
        self.assertEqual(rec["collection"]["working"], "absent")
        self.assertEqual(rec["collection"]["errors"], [])

    def test_working_ledger_is_copied(self):
        # The working ledger experiment 003's hook asks for sits beside the answer (#121).
        ledger = "year_y: 2019\nfcf_m | purchase_of_ppe | 5.2 | accounts.md | 2019\n"
        run_dir, rec = self.full_run(write={"out/working.md": ledger})
        self.assertEqual((run_dir / "working.md").read_text(encoding="utf-8"), ledger)
        self.assertEqual(rec["collection"]["working"], "copied")
        self.assertEqual(rec["collection"]["errors"], [])
        self.assertFalse(os.path.lexists(rec["export"]))

    def test_postmortem_and_responses_are_absent_or_copied(self):
        # Experiment 004's inverter and the main agent's responses (#160).
        run_dir, rec = self.full_run()
        for name in ("postmortem", "responses"):
            self.assertFalse((run_dir / (name + ".md")).exists())
            self.assertEqual(rec["collection"][name], "absent")
        self.assertEqual(rec["collection"]["errors"], [])
        run_dir, rec = self.full_run(write={"out/postmortem.md": "pm\n", "out/responses.md": "rs\n"})
        self.assertEqual((run_dir / "postmortem.md").read_text(encoding="utf-8"), "pm\n")
        self.assertEqual((run_dir / "responses.md").read_text(encoding="utf-8"), "rs\n")
        self.assertEqual((rec["collection"]["postmortem"], rec["collection"]["responses"]),
                         ("copied", "copied"))
        self.assertEqual(rec["collection"]["errors"], [])
        self.assertFalse(os.path.lexists(rec["export"]))

    def test_paymap_and_paychecks_are_absent_or_copied(self):
        # Experiment 006's incentives subagent and the main agent's checks (#181).
        run_dir, rec = self.full_run()
        for name in ("paymap", "paychecks"):
            self.assertFalse((run_dir / (name + ".md")).exists())
            self.assertEqual(rec["collection"][name], "absent")
        self.assertEqual(rec["collection"]["errors"], [])
        run_dir, rec = self.full_run(write={"out/paymap.md": "pm\n", "out/paychecks.md": "pc\n"})
        self.assertEqual((run_dir / "paymap.md").read_text(encoding="utf-8"), "pm\n")
        self.assertEqual((run_dir / "paychecks.md").read_text(encoding="utf-8"), "pc\n")
        self.assertEqual((rec["collection"]["paymap"], rec["collection"]["paychecks"]),
                         ("copied", "copied"))
        self.assertEqual(rec["collection"]["errors"], [])
        self.assertFalse(os.path.lexists(rec["export"]))

    def test_a_symlinked_paymap_is_not_followed(self):
        secret = self.tmp / "elsewhere.txt"
        secret.write_text("not the agent's to give\n", encoding="utf-8")
        run_dir, rec = self.full_run(write={"out/paymap.md": "x\n"},
                                     symlink={"out/paymap.md": str(secret)})
        self.assertFalse(os.path.lexists(str(run_dir / "paymap.md")))
        self.assertEqual(rec["collection"]["paymap"], "not a regular file")
        run_dir, rec = self.full_run(write={"out/paychecks.md": "x\n"},
                                     symlink={"out/paychecks.md": str(secret)})
        self.assertFalse(os.path.lexists(str(run_dir / "paychecks.md")))
        self.assertEqual(rec["collection"]["paychecks"], "not a regular file")

    def test_valuation_is_absent_or_copied(self):
        # Experiment 007's deterministic valuation calculator output.
        run_dir, rec = self.full_run()
        self.assertFalse((run_dir / "valuation.md").exists())
        self.assertEqual(rec["collection"]["valuation"], "absent")
        self.assertEqual(rec["collection"]["errors"], [])
        run_dir, rec = self.full_run(write={"out/valuation.md": "# Valuation\n"})
        self.assertEqual((run_dir / "valuation.md").read_text(encoding="utf-8"), "# Valuation\n")
        self.assertEqual(rec["collection"]["valuation"], "copied")
        self.assertEqual(rec["collection"]["errors"], [])
        self.assertFalse(os.path.lexists(rec["export"]))

    def test_a_symlinked_valuation_is_not_followed(self):
        secret = self.tmp / "elsewhere.txt"
        secret.write_text("not the agent's to give\n", encoding="utf-8")
        run_dir, rec = self.full_run(write={"out/valuation.md": "x\n"},
                                     symlink={"out/valuation.md": str(secret)})
        self.assertFalse(os.path.lexists(str(run_dir / "valuation.md")))
        self.assertEqual(rec["collection"]["valuation"], "not a regular file")

    def test_moatmap_and_moatchecks_are_absent_or_copied(self):
        # Experiment 008's moat subagent and the main agent's checks.
        run_dir, rec = self.full_run()
        for name in ("moatmap", "moatchecks"):
            self.assertFalse((run_dir / (name + ".md")).exists())
            self.assertEqual(rec["collection"][name], "absent")
        self.assertEqual(rec["collection"]["errors"], [])
        run_dir, rec = self.full_run(write={"out/moatmap.md": "mm\n", "out/moatchecks.md": "mc\n"})
        self.assertEqual((run_dir / "moatmap.md").read_text(encoding="utf-8"), "mm\n")
        self.assertEqual((run_dir / "moatchecks.md").read_text(encoding="utf-8"), "mc\n")
        self.assertEqual((rec["collection"]["moatmap"], rec["collection"]["moatchecks"]),
                         ("copied", "copied"))
        self.assertEqual(rec["collection"]["errors"], [])
        self.assertFalse(os.path.lexists(rec["export"]))

    def test_a_symlinked_moatmap_is_not_followed(self):
        secret = self.tmp / "elsewhere.txt"
        secret.write_text("not the agent's to give\n", encoding="utf-8")
        run_dir, rec = self.full_run(write={"out/moatmap.md": "x\n"},
                                     symlink={"out/moatmap.md": str(secret)})
        self.assertFalse(os.path.lexists(str(run_dir / "moatmap.md")))
        self.assertEqual(rec["collection"]["moatmap"], "not a regular file")
        run_dir, rec = self.full_run(write={"out/moatchecks.md": "x\n"},
                                     symlink={"out/moatchecks.md": str(secret)})
        self.assertFalse(os.path.lexists(str(run_dir / "moatchecks.md")))
        self.assertEqual(rec["collection"]["moatchecks"], "not a regular file")

    def test_a_symlinked_postmortem_is_not_followed(self):
        secret = self.tmp / "elsewhere.txt"
        secret.write_text("not the agent's to give\n", encoding="utf-8")
        run_dir, rec = self.full_run(write={"out/postmortem.md": "x\n"},
                                     symlink={"out/postmortem.md": str(secret)})
        self.assertFalse(os.path.lexists(str(run_dir / "postmortem.md")))
        self.assertEqual(rec["collection"]["postmortem"], "not a regular file")

    def test_a_symlinked_working_ledger_is_not_followed(self):
        secret = self.tmp / "elsewhere.txt"
        secret.write_text("not the agent's to give\n", encoding="utf-8")
        run_dir, rec = self.full_run(write={"out/working.md": "x\n"}, symlink={"out/working.md": str(secret)})
        self.assertFalse(os.path.lexists(str(run_dir / "working.md")))
        self.assertEqual(rec["collection"]["working"], "not a regular file")
        self.assertEqual((run_dir / "answer.md").read_text(encoding="utf-8"), ANSWER)
        self.assertFalse(os.path.lexists(rec["export"]))

    def test_an_unreadable_working_ledger_in_an_unsearchable_out_is_still_collected(self):
        run_dir, rec = self.full_run(write={"out/working.md": "ledger\n"},
                                     chmod={"out/working.md": 0, "out": 0})
        self.assertEqual((run_dir / "working.md").read_text(encoding="utf-8"), "ledger\n")
        self.assertEqual((run_dir / "answer.md").read_text(encoding="utf-8"), ANSWER)
        self.assertFalse(os.path.lexists(rec["export"]))

    def test_a_symlinked_answer_is_not_followed(self):
        secret = self.tmp / "elsewhere.txt"
        secret.write_text("not the agent's to give\n", encoding="utf-8")
        run_dir, rec = self.full_run(symlink={"out/answer.md": str(secret)})
        self.assertFalse(os.path.lexists(str(run_dir / "answer.md")))
        self.assertEqual(rec["collection"]["answer"], "not a regular file")
        self.assertTrue(secret.exists())
        self.assertFalse(os.path.lexists(rec["export"]))

    def test_an_unreadable_answer_is_still_collected(self):
        run_dir, rec = self.full_run(chmod={"out/answer.md": 0})
        self.assertEqual((run_dir / "answer.md").read_text(encoding="utf-8"), ANSWER)
        self.assertFalse(os.path.lexists(rec["export"]))

    def test_an_unsearchable_out_folder_still_yields_the_answer(self):
        # `chmod 0 out` must not cost the run its answer (it is deleted with the export).
        run_dir, rec = self.full_run(chmod={"out": 0})
        self.assertEqual((run_dir / "answer.md").read_text(encoding="utf-8"), ANSWER)
        self.assertEqual(rec["collection"]["answer"], "copied")
        self.assertEqual(rec["collection"]["errors"], [])
        self.assertFalse(os.path.lexists(rec["export"]))

    def test_a_symlinked_out_folder_is_not_followed(self):
        # out -> a folder holding someone else's answer.md (e.g. a parallel run's,
        # which the agent cannot read): never copied, never chmodded.
        other = self.tmp / "other-out"
        other.mkdir()
        foreign = other / "answer.md"
        foreign.write_text("another run's answer\n", encoding="utf-8")
        os.chmod(str(foreign), 0)
        self.addCleanup(os.chmod, str(foreign), 0o600)
        # The export folder is read-only; the agent owns it, so it can chmod it first.
        run_dir, rec = self.full_run(chmod={".": 0o755}, symlink={"out": str(other)})
        self.assertFalse(os.path.lexists(str(run_dir / "answer.md")))
        self.assertEqual(rec["collection"]["answer"], "not a regular file")
        self.assertEqual(os.stat(str(foreign)).st_mode & 0o777, 0)
        self.assertTrue(foreign.exists())
        self.assertFalse(os.path.lexists(rec["export"]))


@unittest.skipUnless(HAS_FLAGS, "file flags (chflags) are macOS/BSD only")
class LockedAnswer(RecordBase):
    """The agent can set user file flags on out/ and out/answer.md; cleanup clears them."""

    def test_immutable_answer_is_collected_and_the_export_deleted(self):
        run_dir, rec = self.full_run(chflags={"out/answer.md": UF_IMMUTABLE})
        self.assertEqual((run_dir / "answer.md").read_text(encoding="utf-8"), ANSWER)
        self.assertFalse(os.path.lexists(rec["export"]))
        self.assertEqual(os.listdir(str(self.world.export_root)), [])
        self.assertEqual(rec["collection"]["errors"], [])

    def test_immutable_and_append_only_out_folder(self):
        run_dir, rec = self.full_run(chflags={"out/answer.md": UF_IMMUTABLE | UF_APPEND,
                                              "out": UF_IMMUTABLE})
        self.assertFalse(os.path.lexists(rec["export"]))
        self.assertEqual(rec["collection"]["errors"], [])

    def test_immutable_unsearchable_out_folder_still_yields_the_answer(self):
        run_dir, rec = self.full_run(chmod={"out": 0}, chflags={"out": UF_IMMUTABLE})
        self.assertEqual((run_dir / "answer.md").read_text(encoding="utf-8"), ANSWER)
        self.assertEqual(rec["collection"]["errors"], [])
        self.assertFalse(os.path.lexists(rec["export"]))

    def test_world_writable_answer(self):
        run_dir, rec = self.full_run(chmod={"out/answer.md": 0o666, "out": 0o777})
        self.assertFalse(os.path.lexists(rec["export"]))


class CollectionFailuresAreNotSilent(RecordBase):
    def test_a_failed_purge_fails_the_run_and_is_recorded(self):
        support.install_fake_claude(self.env, self.record, fixture="read_all", session="read_all",
                                    answer=ANSWER, purge_exit=1)
        res = self.rig_run()
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("collection failed: purge", res.stderr)
        run_dir = Path(res.stdout.strip())
        rec = load(run_dir / "record.json")
        self.assertTrue(any(e.startswith("purge:") for e in rec["collection"]["errors"]))
        self.assertEqual(rec["collection"]["purge"]["exit_code"], 1)
        # The rest of collection still happened, and the run is indexed.
        self.assertTrue((run_dir / "session" / (rec["session_id"] + ".jsonl")).is_file())
        self.assertFalse(os.path.lexists(rec["export"]))
        self.assertEqual([l["run_id"] for l in self.index()], [rec["run_id"]])

    def test_nothing_to_purge_is_not_an_error(self):
        # claude persisted no session (it failed early): purge finds no state, exits 1.
        support.install_fake_claude(self.env, self.record, fixture="read_partial", exit=3)
        res = self.rig_run()
        self.assertEqual(res.returncode, 1)
        self.assertIn("exited with 3", res.stderr)
        self.assertNotIn("collection failed", res.stderr)
        rec = load(Path(res.stdout.strip()) / "record.json")
        self.assertEqual(rec["collection"]["errors"], [])
        self.assertEqual(rec["collection"]["purge"]["exit_code"], 1)
        self.assertEqual(len(self.purges()), 1)
        self.assertFalse(os.path.lexists(rec["export"]))


class TimedOutRunIsCollected(RecordBase):
    def test_a_killed_run_is_still_collected_and_cleaned_up(self):
        support.install_fake_claude(self.env, self.record, fixture="read_all", session="read_all",
                                    answer=ANSWER, stall="forever")
        res = self.rig_run("--timeout", "2", timeout=60)
        self.assertEqual(res.returncode, 1)
        rec = load(Path(res.stdout.strip()) / "record.json")
        self.assertIs(rec["timed_out"], True)
        self.assertIsNone(rec["exit_code"])
        self.assertEqual(rec["collection"]["errors"], [])
        self.assertFalse(os.path.lexists(rec["export"]))
        self.assertEqual(len(self.purges()), 1)
        self.assertEqual(rec["claude_code_version"], "2.1.341")


class ConcurrentPurgesAreSerialised(RecordBase):
    """``claude purge`` rewrites the shared ``~/.claude.json`` and ``history.jsonl``
    (read, filter, write back), so two at once could lose one's edits. Up to 3
    runs go in parallel (#20); the rig takes a lock under the private root."""

    def test_two_parallel_runs_never_purge_at_the_same_time(self):
        support.install_fake_claude(self.env, self.record, fixture="read_all", session="read_all",
                                    answer=ANSWER, purge_stall=1.5)
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.rig_run(timeout=120)))
                   for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        for res in results:
            self.assertEqual(res.returncode, 0, res.stderr)
        purges = sorted(self.purges(), key=lambda c: c["started"])
        self.assertEqual(len(purges), 2)
        self.assertGreaterEqual(purges[1]["started"], purges[0]["ended"], purges)
        # The lock lives in the private root, not among the run directories.
        runs = self.world.private / "runs"
        self.assertEqual(sorted(p.name for p in runs.iterdir() if not RUN_ID.match(p.name)),
                         ["index.jsonl"])


class UncollectedAnswerKeepsTheExport(RecordBase):
    def test_a_failed_answer_copy_keeps_the_export(self):
        # The export holds the only copy of out/answer.md: deleting it after a
        # failed copy (e.g. a full disk) would lose the answer for good.
        from rig import collect, export, runner
        support.install_fake_claude(self.env, self.record, fixture="read_all", session="read_all",
                                    answer=ANSWER)
        with mock.patch.object(collect, "_copy_answer", side_effect=OSError(28, "No space left")):
            res = runner.run("C01", "main", repo=str(self.repo), env=self.env)
        self.addCleanup(export.remove_export, res.export, self.env)
        self.assertTrue(any(e.startswith("answer:") for e in res.errors), res.errors)
        self.assertTrue(any(e.startswith("export_removed: skipped") for e in res.errors), res.errors)
        self.assertEqual((res.export.path / "out" / "answer.md").read_text(encoding="utf-8"), ANSWER)

    def test_a_failed_responses_copy_keeps_the_export(self):
        from rig import collect, export, runner
        support.install_fake_claude(self.env, self.record, fixture="read_all", session="read_all",
                                    answer=ANSWER, write={"out/responses.md": "rs\n"})
        with mock.patch.object(collect, "_copy_responses", side_effect=OSError(28, "No space left")):
            res = runner.run("C01", "main", repo=str(self.repo), env=self.env)
        self.addCleanup(export.remove_export, res.export, self.env)
        self.assertTrue(any(e.startswith("responses:") for e in res.errors), res.errors)
        self.assertTrue(any(e.startswith("export_removed: skipped") for e in res.errors), res.errors)
        self.assertEqual((res.export.path / "out" / "responses.md").read_text(encoding="utf-8"), "rs\n")

    def test_a_failed_paymap_copy_keeps_the_export(self):
        from rig import collect, export, runner
        support.install_fake_claude(self.env, self.record, fixture="read_all", session="read_all",
                                    answer=ANSWER, write={"out/paymap.md": "pm\n"})
        with mock.patch.object(collect, "_copy_paymap", side_effect=OSError(28, "No space left")):
            res = runner.run("C01", "main", repo=str(self.repo), env=self.env)
        self.addCleanup(export.remove_export, res.export, self.env)
        self.assertTrue(any(e.startswith("paymap:") for e in res.errors), res.errors)
        self.assertIn("export_removed: skipped, the pay map was not copied", res.errors)
        self.assertEqual((res.export.path / "out" / "paymap.md").read_text(encoding="utf-8"), "pm\n")

    def test_a_failed_paychecks_copy_keeps_the_export(self):
        from rig import collect, export, runner
        support.install_fake_claude(self.env, self.record, fixture="read_all", session="read_all",
                                    answer=ANSWER, write={"out/paychecks.md": "pc\n"})
        with mock.patch.object(collect, "_copy_paychecks", side_effect=OSError(28, "No space left")):
            res = runner.run("C01", "main", repo=str(self.repo), env=self.env)
        self.addCleanup(export.remove_export, res.export, self.env)
        self.assertTrue(any(e.startswith("paychecks:") for e in res.errors), res.errors)
        self.assertTrue(any(e.startswith("export_removed: skipped") for e in res.errors), res.errors)
        self.assertEqual((res.export.path / "out" / "paychecks.md").read_text(encoding="utf-8"), "pc\n")

    def test_a_failed_valuation_copy_keeps_the_export(self):
        from rig import collect, export, runner
        support.install_fake_claude(self.env, self.record, fixture="read_all", session="read_all",
                                    answer=ANSWER, write={"out/valuation.md": "# Val\n"})
        with mock.patch.object(collect, "_copy_valuation", side_effect=OSError(28, "No space left")):
            res = runner.run("C01", "main", repo=str(self.repo), env=self.env)
        self.addCleanup(export.remove_export, res.export, self.env)
        self.assertTrue(any(e.startswith("valuation:") for e in res.errors), res.errors)
        self.assertIn("export_removed: skipped, the valuation report was not copied", res.errors)
        self.assertEqual((res.export.path / "out" / "valuation.md").read_text(encoding="utf-8"), "# Val\n")

    def test_a_failed_moatmap_copy_keeps_the_export(self):
        from rig import collect, export, runner
        support.install_fake_claude(self.env, self.record, fixture="read_all", session="read_all",
                                    answer=ANSWER, write={"out/moatmap.md": "mm\n"})
        with mock.patch.object(collect, "_copy_moatmap", side_effect=OSError(28, "No space left")):
            res = runner.run("C01", "main", repo=str(self.repo), env=self.env)
        self.addCleanup(export.remove_export, res.export, self.env)
        self.assertTrue(any(e.startswith("moatmap:") for e in res.errors), res.errors)
        self.assertIn("export_removed: skipped, the moat map was not copied", res.errors)
        self.assertEqual((res.export.path / "out" / "moatmap.md").read_text(encoding="utf-8"), "mm\n")

    def test_a_failed_moatchecks_copy_keeps_the_export(self):
        from rig import collect, export, runner
        support.install_fake_claude(self.env, self.record, fixture="read_all", session="read_all",
                                    answer=ANSWER, write={"out/moatchecks.md": "mc\n"})
        with mock.patch.object(collect, "_copy_moatchecks", side_effect=OSError(28, "No space left")):
            res = runner.run("C01", "main", repo=str(self.repo), env=self.env)
        self.addCleanup(export.remove_export, res.export, self.env)
        self.assertTrue(any(e.startswith("moatchecks:") for e in res.errors), res.errors)
        self.assertIn("export_removed: skipped, the moatchecks file was not copied", res.errors)
        self.assertEqual((res.export.path / "out" / "moatchecks.md").read_text(encoding="utf-8"), "mc\n")

    def test_a_failed_working_ledger_copy_keeps_the_export(self):
        from rig import collect, export, runner
        support.install_fake_claude(self.env, self.record, fixture="read_all", session="read_all",
                                    answer=ANSWER, write={"out/working.md": "ledger\n"})
        with mock.patch.object(collect, "_copy_working", side_effect=OSError(28, "No space left")):
            res = runner.run("C01", "main", repo=str(self.repo), env=self.env)
        self.addCleanup(export.remove_export, res.export, self.env)
        self.assertTrue(any(e.startswith("working:") for e in res.errors), res.errors)
        self.assertTrue(any(e.startswith("export_removed: skipped") for e in res.errors), res.errors)
        self.assertEqual((res.export.path / "out" / "working.md").read_text(encoding="utf-8"), "ledger\n")


class UnwritableRecordIsStillIndexed(RecordBase):
    """A run whose record.json cannot be written still has its run directory,
    its index line, and its export cleaned up."""

    def test_record_write_failure(self):
        from rig import runner
        support.install_fake_claude(self.env, self.record, fixture="read_all", session="read_all",
                                    answer=ANSWER)
        with mock.patch.object(runner, "_write_record", side_effect=OSError(28, "No space left")):
            with self.assertRaises(OSError):
                runner.run("C01", "main", repo=str(self.repo), env=self.env)
        lines = self.index()
        self.assertEqual(len(lines), 1, lines)
        self.assertRegex(lines[0]["run_id"], RUN_ID)
        self.assertTrue((self.world.private / "runs" / lines[0]["run_id"]).is_dir())
        self.assertEqual(os.listdir(str(self.world.export_root)), [])

    def test_a_failure_building_the_run_line_is_still_collected_and_indexed(self):
        from rig import runline, runner
        support.install_fake_claude(self.env, self.record, fixture="read_all")
        with mock.patch.object(runline, "prompt", side_effect=ValueError("bad TASK.md")):
            with self.assertRaises(ValueError):
                runner.run("C01", "main", repo=str(self.repo), env=self.env)
        self.assertEqual(self.calls(), [])
        lines = self.index()
        self.assertEqual(len(lines), 1, lines)
        run_dir = self.world.private / "runs" / lines[0]["run_id"]
        rec = load(run_dir / "record.json")
        self.assertIn("bad TASK.md", rec["error"])
        self.assertIsNone(rec["exit_code"])
        self.assertEqual(os.listdir(str(self.world.export_root)), [])

    def test_final_record_write_failure_is_reported(self):
        from rig import runner
        support.install_fake_claude(self.env, self.record, fixture="read_all", session="read_all",
                                    answer=ANSWER)
        real = runner._write_record
        calls = []

        def flaky(run_dir, record):
            calls.append(1)
            if len(calls) > 1:
                raise OSError(28, "No space left")
            real(run_dir, record)

        with mock.patch.object(runner, "_write_record", side_effect=flaky):
            res = runner.run("C01", "main", repo=str(self.repo), env=self.env)
        self.assertTrue(any(e.startswith("record:") for e in res.errors), res.errors)
        self.assertEqual([l["run_id"] for l in self.index()], [res.run_id])
        self.assertIs(self.index()[0]["collection_ok"], False)


class InProcessExperimentFields(RecordBase):
    def test_an_experiment_run_without_a_lock_is_refused(self):
        # Experiment runs need the PREREG lock (#40). That experiment, arm and
        # run_number are recorded is tested with a real lock in test_lock.py.
        from rig import runner
        support.install_fake_claude(self.env, self.record, fixture="read_all")
        with self.assertRaises(runner.RunError):
            runner.run("C01", "main", repo=str(self.repo), env=self.env,
                       experiment="001-read-before-stop", arm="baseline", run_number=2)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.index(), [])


class FakePurgeProtocol(unittest.TestCase):
    """The fake's ``claude purge``: like the real one, it takes a project path,
    needs ``--yes`` to run unattended and exits 1 when nothing matches."""

    def purge(self, tmp, *args, **settings):
        env = support.base_env(tmp / "home")
        support.install_fake_claude(env, tmp / "rec.jsonl", **settings)
        res = subprocess.run([str(support.FAKE_CLAUDE), "purge"] + list(args), env=env,
                             cwd=str(tmp), capture_output=True, text=True,
                             stdin=subprocess.DEVNULL, timeout=30)
        return res, support.fake_claude_purges(tmp / "rec.jsonl")

    def project(self, tmp, path):
        p = tmp / "home" / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(path))
        p.mkdir(parents=True)
        (p / "s.jsonl").write_text("{}\n", encoding="utf-8")
        return p

    def test_deletes_the_projects_folder_and_records_the_call(self):
        with support.TempDir() as tmp:
            proj = self.project(tmp, tmp / "e")
            res, calls = self.purge(tmp, str(tmp / "e"), "--yes")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertFalse(proj.exists())
            self.assertEqual([c["argv"] for c in calls], [["purge", str(tmp / "e"), "--yes"]])
            self.assertEqual(calls[0]["exit_code"], 0)
            self.assertEqual(support.fake_claude_calls(tmp / "rec.jsonl"), [])

    def test_without_yes_it_refuses(self):
        with support.TempDir() as tmp:
            proj = self.project(tmp, tmp / "e")
            res, _ = self.purge(tmp, str(tmp / "e"))
            self.assertEqual(res.returncode, 2)
            self.assertTrue(proj.exists())

    def test_no_state_exits_1(self):
        with support.TempDir() as tmp:
            res, _ = self.purge(tmp, str(tmp / "nothing"), "--yes")
            self.assertEqual(res.returncode, 1)

    def test_forced_failure_deletes_nothing(self):
        with support.TempDir() as tmp:
            proj = self.project(tmp, tmp / "e")
            res, calls = self.purge(tmp, str(tmp / "e"), "--yes", purge_exit=3)
            self.assertEqual(res.returncode, 3)
            self.assertTrue(proj.exists())
            self.assertEqual(calls[0]["exit_code"], 3)

    def test_refuses_to_purge_under_the_real_home(self):
        with support.TempDir() as tmp:
            env = support.base_env(tmp)
            support.install_fake_claude(env, tmp / "rec.jsonl")
            env["HOME"] = os.path.expanduser("~")
            res = subprocess.run([str(support.FAKE_CLAUDE), "purge", "/nonexistent/x", "--yes"],
                                 env=env, cwd=str(tmp), capture_output=True, text=True,
                                 stdin=subprocess.DEVNULL, timeout=30)
            self.assertEqual(res.returncode, 98)
            self.assertIn("real home", res.stderr)


if __name__ == "__main__":
    unittest.main()
