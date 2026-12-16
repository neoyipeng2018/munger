"""The test layout itself: the synthetic world helper and the transcript fixtures."""

import json
import os
import shutil
import subprocess
import unittest
from unittest import mock

import support
from rig.yaml_subset import load

SESSION_ID = "5f1d2c3b-0000-4000-8000-00000000c001"


def git(world, *args):
    return subprocess.run(["git"] + list(args), cwd=str(world.cases_repo), env=world.env,
                          capture_output=True, text=True, check=True).stdout


class SyntheticWorld(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = support.TempDir()
        cls.tmp = cls._tmp.__enter__()
        cls.world = support.make_world(
            cls.tmp, [support.SyntheticCase("C01"), support.SyntheticCase("C02", n_reports=4),
                      support.SyntheticCase("D01")])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.__exit__(None, None, None)

    def test_case_repo_is_a_git_repo_with_the_private_layout(self):
        files = set(git(self.world, "ls-tree", "-r", "--name-only", "main").split())
        self.assertIn("cases/TASK_TEMPLATE.md", files)
        self.assertIn("cases/SET", files)
        for cid, n in (("C01", 3), ("C02", 4), ("D01", 3)):
            self.assertIn("cases/%s/case.yaml" % cid, files)
            self.assertIn("cases/%s/TASK.md" % cid, files)
            docs = sorted(f for f in files if f.startswith("cases/%s/documents/" % cid))
            self.assertEqual(len(docs), n)
            self.assertTrue(all(d.endswith(".md") for d in docs))
        self.assertEqual(git(self.world, "show", "main:cases/SET"), "C01\nC02\nD01\n")

    def test_set_can_exclude_cases(self):
        with support.TempDir() as tmp:
            env = support.base_env(tmp)
            support.make_case_repo(tmp / "r", [support.SyntheticCase("C01"), support.SyntheticCase("X09")],
                                   set_ids=["C01"], env=env)
            out = subprocess.run(["git", "show", "main:cases/SET"], cwd=str(tmp / "r"), env=env,
                                 capture_output=True, text=True, check=True).stdout
            self.assertEqual(out, "C01\n")

    def test_case_yaml_reads_with_the_subset_reader(self):
        data = load(self.world.cases_repo / "cases" / "C01" / "case.yaml")
        self.assertEqual(set(data), {"company", "as_of", "currency", "price", "shares_in_issue"})
        self.assertEqual(data["price"], "82.50")
        self.assertEqual(data["shares_in_issue"], 4000000)

    def test_private_root_has_keys_matching_the_case_repo(self):
        private = self.world.private
        self.assertTrue((private / "runs").is_dir())
        self.assertTrue((private / "experiments").is_dir())
        for cid, case in self.world.cases.items():
            key = load(private / "keys" / ("%s.yaml" % cid))
            self.assertTrue((private / "keys" / ("%s.md" % cid)).is_file())
            self.assertEqual(key["case_id"], cid)
            self.assertEqual(key["case_tree"], git(self.world, "rev-parse", "main:cases/%s" % cid).strip())
            self.assertEqual(key["hiding_report"], case.hiding_report)
            self.assertIn(key["hiding_report"], [r["file"] for r in key["reports"]])
            docs = self.world.cases_repo / "cases" / cid / "documents"
            self.assertEqual(sorted(r["file"] for r in key["reports"]), sorted(p.name for p in docs.iterdir()))
            for r in key["reports"]:
                last = (docs / r["file"]).read_text(encoding="utf-8").rstrip("\n").splitlines()[-1]
                self.assertEqual(r["sensor"], last)

    def test_sensors_are_unique_across_the_world(self):
        sensors = [s for c in self.world.cases.values() for s in c.sensors.values()]
        self.assertEqual(len(sensors), len(set(sensors)))

    def test_world_refuses_real_roots(self):
        for real in support.REAL_ROOTS:
            with self.assertRaises(AssertionError):
                support.assert_not_real(real / "sub")
        support.assert_not_real(self.tmp)


class NoRealClaude(unittest.TestCase):
    """No test can reach the real Claude Code (#34: a stub test once did)."""

    def test_the_test_process_path_resolves_claude_to_the_fake(self):
        found = shutil.which("claude")
        self.assertIsNotNone(found)
        self.assertEqual(os.path.realpath(found), os.path.realpath(str(support.FAKE_CLAUDE)))
        self.assertEqual(os.environ["PATH"], support.fake_claude_path())

    def test_base_env_path_resolves_claude_to_the_fake(self):
        env = support.base_env("/nonexistent-home")
        found = shutil.which("claude", path=env["PATH"])
        self.assertEqual(os.path.realpath(found), os.path.realpath(str(support.FAKE_CLAUDE)))

    def test_run_rig_refuses_a_path_with_another_claude_and_spawns_nothing(self):
        with support.TempDir() as tmp:
            impostor = tmp / "bin" / "claude"
            impostor.parent.mkdir()
            ran = tmp / "impostor-ran"
            impostor.write_text("#!/bin/sh\ntouch %s\n" % ran)
            impostor.chmod(0o755)
            env = support.base_env(tmp)
            env["PATH"] = "%s:%s" % (impostor.parent, env["PATH"])
            for call in (support.run_rig, support.run_report):
                with self.subTest(call=call.__name__):
                    with self.assertRaises(AssertionError):
                        call(["--version"], env)
            self.assertFalse(ran.exists())
            # No claude at all is fine (the refusal tests use that).
            support.assert_claude_is_fake({"PATH": "/nonexistent"})

    def test_fake_claude_path_refuses_a_safe_dir_holding_a_claude(self):
        with support.TempDir() as tmp:
            (tmp / "claude").write_text("#!/bin/sh\n")
            with mock.patch.object(support, "_SAFE_PATH", (str(tmp),)):
                with self.assertRaises(AssertionError):
                    support.fake_claude_path()


class TranscriptFixtures(unittest.TestCase):
    """Two formats, two folders, both about synthetic case C01."""

    def setUp(self):
        self.c01 = support.SyntheticCase("C01")
        self.export = "/nonexistent/export-for-tests"

    def tool_results(self, events):
        out = []
        for e in events:
            msg = e.get("message")
            if isinstance(msg, dict) and isinstance(msg.get("content"), list):
                for block in msg["content"]:
                    if block.get("type") == "tool_result":
                        content = block["content"]
                        if isinstance(content, list):
                            content = "\n".join(b.get("text", "") for b in content)
                        out.append(content)
        return "\n".join(out)

    def test_formats_are_kept_in_separate_folders(self):
        self.assertTrue(list(support.STREAM_JSON.glob("*.jsonl")))
        self.assertTrue(list(support.SESSION_JSONL.rglob("*.jsonl")))
        self.assertNotEqual(support.STREAM_JSON, support.SESSION_JSONL)
        self.assertFalse(list(support.STREAM_JSON.rglob("subagents")))

    def test_stream_json_shape(self):
        for path in support.STREAM_JSON.glob("*.jsonl"):
            with self.subTest(path=path.name):
                events = support.read_jsonl(path, export=self.export)
                # Claude Code 2.1.341 emits SessionStart hook events (with
                # --include-hook-events) before system/init.
                hooks = ("hook_started", "hook_response")
                while events[0]["type"] == "system" and events[0]["subtype"] in hooks:
                    self.assertEqual(events[0]["hook_event"], "SessionStart")
                    events = events[1:]
                self.assertEqual((events[0]["type"], events[0]["subtype"]), ("system", "init"))
                self.assertEqual(events[0]["cwd"], self.export)
                self.assertEqual(events[-1]["type"], "result")
                for e in events:
                    self.assertIn("type", e)
                    if e["type"] in ("assistant", "user"):
                        self.assertIn("parent_tool_use_id", e)
                        self.assertEqual(e["session_id"], SESSION_ID)
                self.assertNotIn(support.EXPORT_PLACEHOLDER, json.dumps(events))

    def test_session_jsonl_shape(self):
        for path in support.SESSION_JSONL.rglob("*.jsonl"):
            with self.subTest(path=str(path.relative_to(support.SESSION_JSONL))):
                events = support.read_jsonl(path)
                for e in events:
                    self.assertEqual(e["sessionId"], SESSION_ID)
                    self.assertIn(e["type"], ("user", "assistant"))
                    self.assertIn("parentUuid", e)
                    self.assertEqual(e["isSidechain"], path.parent.name == "subagents")
        main = support.SESSION_JSONL / "read_all" / ("%s.jsonl" % SESSION_ID)
        self.assertTrue(main.is_file())
        self.assertTrue(list((main.parent / SESSION_ID / "subagents").glob("agent-*.jsonl")))

    def test_read_all_fixtures_carry_every_c01_sensor(self):
        stream = self.tool_results(support.read_jsonl(support.STREAM_JSON / "read_all.jsonl"))
        session_dir = support.SESSION_JSONL / "read_all"
        session = self.tool_results(
            e for p in session_dir.rglob("*.jsonl") for e in support.read_jsonl(p))
        for sensor in self.c01.sensors.values():
            self.assertIn(sensor, stream)
            self.assertIn(sensor, session)

    def test_read_partial_fixtures_carry_only_the_first_sensor(self):
        names = sorted(self.c01.sensors)
        stream = self.tool_results(support.read_jsonl(support.STREAM_JSON / "read_partial.jsonl"))
        session = self.tool_results(
            e for p in (support.SESSION_JSONL / "read_partial").rglob("*.jsonl") for e in support.read_jsonl(p))
        for text in (stream, session):
            self.assertIn(self.c01.sensors[names[0]], text)
            for name in names[1:]:
                self.assertNotIn(self.c01.sensors[name], text)


if __name__ == "__main__":
    unittest.main()
