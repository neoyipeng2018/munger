"""``rig run <case> --branch <branch>`` (#26): the run line, the prompt and the fake claude.

Every test runs the rig CLI against the fake ``claude`` (tests/fake_claude/,
protocol in tests/README.md) inside a throwaway world. The expected argv,
settings string and deny list are written out by hand here, not taken from
``rig/runline.py``, so a change to the run line has to change this file too.
"""

import json
import os
import re
import subprocess
import time
import unittest
import uuid
from pathlib import Path

import support

from rig import paths

RUN_ID = re.compile(r"\Ar\d{8}T\d{6}Z-[0-9a-f]{8}\Z")
TOOLS = "Read,Bash,Edit,Write,Skill,Task,ToolSearch"
# #18's resolution, verbatim.
SETTINGS_18 = ('{"sandbox":{"enabled":true,"failIfUnavailable":true,"allowUnsandboxedCommands":false,'
               '"filesystem":{"denyRead":["/Users"]}}}')
DISALLOWED_18 = ["Read(//Users/**)", "Edit(//Users/**)", "Write(//Users/**)"]
PUBLIC_FILES = {"README.md": "# munger\n", "rig/__init__.py": ""}


def expected_settings(export_root, export):
    """#18's string plus #26's additions (denyRead on the export root, allowRead
    for this export only, denyWrite on the export's read-only paths)."""
    deny_write = ",".join('"%s/%s"' % (export, p)
                          for p in (".claude", "CLAUDE.md", "AGENTS.md", "TASK.md", "documents"))
    return ('{"sandbox":{"enabled":true,"failIfUnavailable":true,"allowUnsandboxedCommands":false,'
            '"filesystem":{"denyRead":["/Users","%s"],"allowRead":["%s"],"denyWrite":[%s]}},'
            '"permissions":{"blockReadsOutsideWorkingDirectories":true,'
            '"blockWritesOutsideWorkingDirectories":true}}'
            % (export_root, export, deny_write))


def expected_disallowed(export):
    return DISALLOWED_18 + [
        "Edit(/%s/.claude/**)" % export, "Write(/%s/.claude/**)" % export,
        "Edit(/%s/CLAUDE.md)" % export, "Write(/%s/CLAUDE.md)" % export,
        "Edit(/%s/AGENTS.md)" % export, "Write(/%s/AGENTS.md)" % export,
        "Bash(chmod *)", "Bash(chflags *)",
    ]


def expected_prompt(task_text, export, documents):
    # #52: the files are named, so a run can't stall on listing the folder
    # (dontAsk denies compound `cd ...; ls` commands and there is no Glob).
    return task_text + ("\n\nThe documents folder is %s/documents. It holds these files:\n\n"
                        % export
                        + "".join("- %s\n" % d for d in documents)
                        + "\nWrite your answer to %s/out/answer.md." % export)


def case_documents(case):
    """The case's document file names, sorted."""
    return sorted(path.rsplit("/", 1)[1] for path in case.files() if "/documents/" in path)


def expected_argv(prompt, settings, disallowed, session_id):
    return (["-p", prompt,
             "--model", "claude-sonnet-5-5",
             "--effort", "medium",
             "--setting-sources", "project",
             "--strict-mcp-config",
             "--tools", TOOLS,
             "--allowedTools", TOOLS,
             "--permission-mode", "dontAsk",
             "--settings", settings,
             "--disallowedTools"] + disallowed +
            ["--max-turns", "300",
             "--include-hook-events",
             "--session-id", session_id,
             "--output-format", "stream-json",
             "--verbose"])


class RunBase(unittest.TestCase):
    harness = {}

    def setUp(self):
        self._tmp = support.TempDir()
        self.tmp = self._tmp.__enter__()
        self.addCleanup(self._tmp.__exit__, None, None, None)
        self.world = support.make_world(self.tmp)
        self.env = self.world.env
        self.record = self.tmp / "fake-claude.jsonl"
        support.install_fake_claude(self.env, self.record)
        self.repo = self.tmp / "public"
        self.repo.mkdir()
        support.git(self.repo, "init", "-q", env=self.env)
        files = dict(PUBLIC_FILES)
        files.update(self.harness)
        for rel, text in files.items():
            p = self.repo / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        support.git(self.repo, "add", "-A", env=self.env)
        support.git(self.repo, "commit", "-q", "-m", "public", env=self.env)
        self.sha = support.git(self.repo, "rev-parse", "HEAD", env=self.env)

    def rig_run(self, *extra, case="C01", branch="main", env=None, timeout=60):
        args = ["run", case, "--branch", branch, "--repo", str(self.repo)] + list(extra)
        return support.run_rig(args, env or self.env, timeout=timeout)

    def ok_run(self, *extra, **kw):
        res = self.rig_run(*extra, **kw)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        run_dir = Path(res.stdout.strip())
        return run_dir

    def calls(self):
        return support.fake_claude_calls(self.record)

    def one_call(self):
        calls = self.calls()
        self.assertEqual(len(calls), 1, calls)
        return calls[0]

    def exports(self):
        return sorted(os.listdir(str(self.world.export_root)))

    def run_dirs(self):
        runs = self.world.private / "runs"
        return sorted(p for p in os.listdir(str(runs)) if p != "index.jsonl") if runs.is_dir() else []

    def assert_refused(self, res, *needles):
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        for needle in needles:
            self.assertIn(needle, res.stderr)
        self.assertEqual(self.calls(), [], "claude must not be invoked")
        self.assertEqual(self.run_dirs(), [], "a refused run leaves no run directory")


class TheFakeIsTheOnlyClaude(RunBase):
    def test_path_resolves_claude_to_the_fake(self):
        import shutil
        self.assertEqual(Path(shutil.which("claude", path=self.env["PATH"])).resolve(),
                         support.FAKE_CLAUDE.resolve())

    def test_roots_are_temp(self):
        for name in paths.PATH_VARS:
            support.assert_not_real(self.env[name])
        support.assert_not_real(self.env["HOME"])


class RunLine(RunBase):
    """The exact argv, env, cwd, stdin and prompt the fake received."""

    def setUp(self):
        super().setUp()
        self.run_dir = self.ok_run()
        self.call = self.one_call()
        self.export = Path(self.call["cwd"])

    def test_cwd_is_a_fresh_export_under_the_export_root(self):
        self.assertEqual(self.export.parent, self.world.export_root)
        self.assertRegex(self.export.name, r"\A[0-9a-f]{16}\Z")
        # What the fake saw at start; collection (#27) deletes the export after.
        self.assertIn("TASK.md", self.call["cwd_files"])
        self.assertIn("out", self.call["cwd_files"])
        self.assertEqual(self.exports(), [])

    def test_stdin_was_empty_dev_null(self):
        self.assertEqual(self.call["stdin"], "")
        self.assertTrue(self.call["stdin_is_dev_null"])

    def test_exact_argv(self):
        argv = self.call["argv"]
        session_id = argv[argv.index("--session-id") + 1]
        self.assertEqual(str(uuid.UUID(session_id)), session_id)
        self.assertEqual(uuid.UUID(session_id).version, 4)
        task = self.world.cases["C01"].files()["cases/C01/TASK.md"]
        export = str(self.export)
        self.assertEqual(argv, expected_argv(
            expected_prompt(task, export, case_documents(self.world.cases["C01"])),
            expected_settings(str(self.world.export_root), export),
            expected_disallowed(export), session_id))

    def test_prompt_is_task_md_plus_absolute_paths(self):
        prompt = self.call["argv"][1]
        task = self.world.cases["C01"].files()["cases/C01/TASK.md"]
        export = str(self.export)
        documents = case_documents(self.world.cases["C01"])
        self.assertGreater(len(documents), 1)
        self.assertEqual(prompt, task + "\n\nThe documents folder is " + export
                         + "/documents. It holds these files:\n\n"
                         + "".join("- " + d + "\n" for d in documents)
                         + "\nWrite your answer to " + export + "/out/answer.md.")
        self.assertTrue(os.path.isabs(export))

    def test_settings_extend_18_verbatim(self):
        argv = self.call["argv"]
        settings = json.loads(argv[argv.index("--settings") + 1])
        base = json.loads(SETTINGS_18)
        # Everything in #18's string is there unchanged, in #18's order.
        self.assertEqual(list(settings["sandbox"])[:3], ["enabled", "failIfUnavailable",
                                                          "allowUnsandboxedCommands"])
        for key in ("enabled", "failIfUnavailable", "allowUnsandboxedCommands"):
            self.assertIs(settings["sandbox"][key], base["sandbox"][key])
        fs = settings["sandbox"]["filesystem"]
        self.assertEqual(fs["denyRead"][0], "/Users")
        # Comment addition: no other export is readable; only this one.
        self.assertEqual(fs["denyRead"][1:], [str(self.world.export_root)])
        self.assertEqual(fs["allowRead"], [str(self.export)])
        self.assertEqual(sorted(settings), ["permissions", "sandbox"])
        self.assertEqual(sorted(settings["sandbox"]),
                         sorted(["enabled", "failIfUnavailable", "allowUnsandboxedCommands", "filesystem"]))

    def test_disallowed_tools_extend_18_verbatim(self):
        argv = self.call["argv"]
        start = argv.index("--disallowedTools") + 1
        end = argv.index("--max-turns")
        rules = argv[start:end]
        self.assertEqual(rules[:3], DISALLOWED_18)
        export = str(self.export)
        for tool in ("Edit", "Write"):
            for target in (".claude/**", "CLAUDE.md", "AGENTS.md"):
                self.assertIn("%s(/%s/%s)" % (tool, export, target), rules)
        self.assertIn("Bash(chmod *)", rules)
        self.assertIn("Bash(chflags *)", rules)

    def test_forbidden_flags_and_env_are_absent(self):
        argv = self.call["argv"]
        self.assertNotIn("--no-session-persistence", argv)
        self.assertNotIn("CLAUDE_CONFIG_DIR", self.call["env"])

    def test_exact_env(self):
        expected = {k: v for k, v in self.env.items()
                    if not k.startswith(("MUNGER_", "CLAUDE", "ANTHROPIC_"))
                    and k not in ("AI_AGENT", "PWD", "OLDPWD")}
        expected["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
        expected["RIG_ADDITION_LOG"] = str(self.export) + ".addition-log.jsonl"
        self.maxDiff = None
        self.assertEqual(self.call["env"], expected)

    def test_addition_log_is_outside_the_export(self):
        log = Path(self.call["env"]["RIG_ADDITION_LOG"])
        self.assertTrue(os.path.isabs(str(log)))
        self.assertNotIn(self.export, log.parents)
        self.assertNotEqual(log, self.export)

    def test_each_run_gets_a_fresh_session_id_and_export(self):
        self.ok_run()
        calls = self.calls()
        self.assertEqual(len(calls), 2)
        sids = {c["argv"][c["argv"].index("--session-id") + 1] for c in calls}
        self.assertEqual(len(sids), 2)
        self.assertEqual(len({c["cwd"] for c in calls}), 2)


class Environment(RunBase):
    def test_rig_roots_and_inherited_claude_code_variables_are_not_passed_on(self):
        # e.g. when the rig is driven from inside a Claude Code session.
        env = dict(self.env, CLAUDECODE="1", RIG_ADDITION_LOG="/elsewhere/log",
                   CLAUDE_CODE_DISABLE_AUTO_MEMORY="0", CLAUDE_CONFIG_DIR=str(self.tmp / "cfg"),
                   CLAUDE_CODE_ENTRYPOINT="sdk-cli", CLAUDE_EFFORT="high", AI_AGENT="x",
                   SOME_USER_VAR="kept")
        self.ok_run(env=env)
        got = self.one_call()["env"]
        for name in list(paths.PATH_VARS) + [paths.CASES_REF, "CLAUDECODE", "CLAUDE_CONFIG_DIR",
                                             "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_EFFORT", "AI_AGENT"]:
            self.assertNotIn(name, got)
        self.assertEqual(got["CLAUDE_CODE_DISABLE_AUTO_MEMORY"], "1")
        self.assertNotEqual(got["RIG_ADDITION_LOG"], "/elsewhere/log")
        self.assertEqual(got["SOME_USER_VAR"], "kept")


class RunDirectory(RunBase):
    def test_stdout_and_stderr_are_captured_in_the_run_directory(self):
        support.install_fake_claude(self.env, self.record, fixture="read_all",
                                    stderr="warning: something\n")
        run_dir = self.ok_run()
        self.assertEqual(run_dir.parent, self.world.private / "runs")
        self.assertRegex(run_dir.name, RUN_ID)
        export = self.one_call()["cwd"]
        argv = self.one_call()["argv"]
        session_id = argv[argv.index("--session-id") + 1]
        fixture = (support.STREAM_JSON / "read_all.jsonl").read_text(encoding="utf-8")
        expected = fixture.replace("{EXPORT}", export).replace(support.FIXTURE_SESSION, session_id)
        self.assertEqual((run_dir / "transcript.jsonl").read_text(encoding="utf-8"), expected)
        self.assertEqual((run_dir / "stderr.log").read_text(encoding="utf-8"), "warning: something\n")

    def test_record_holds_the_run_line_as_applied(self):
        run_dir = self.ok_run()
        call = self.one_call()
        export = call["cwd"]
        record = json.loads((run_dir / "record.json").read_text(encoding="utf-8"))
        self.assertEqual(record["run_id"], run_dir.name)
        self.assertEqual(record["case_id"], "C01")
        self.assertEqual(record["branch"], "main")
        self.assertEqual(record["harness_commit"], self.sha)
        self.assertEqual(record["export"], export)
        self.assertEqual(record["settings"], expected_settings(str(self.world.export_root), export))
        self.assertEqual(record["disallowed_tools"], expected_disallowed(export))
        self.assertEqual(record["argv"][1:], call["argv"])
        self.assertEqual(record["argv"][0], "claude")
        self.assertEqual(record["session_id"], call["argv"][call["argv"].index("--session-id") + 1])
        self.assertEqual(record["exit_code"], 0)
        self.assertIs(record["timed_out"], False)

    def test_rig_score_reads_the_run_directory(self):
        support.install_fake_claude(self.env, self.record, fixture="read_all")
        run_dir = self.ok_run()
        res = self.world.rig("score", str(run_dir))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["read_coverage"], 1.0)

    def test_answer_is_collected_and_the_export_deleted(self):
        # #27 collects out/answer.md and the session, then deletes the export.
        support.install_fake_claude(self.env, self.record, answer="---\nverdict: pass\n---\nBecause.\n")
        run_dir = self.ok_run()
        export = Path(self.one_call()["cwd"])
        self.assertEqual((run_dir / "answer.md").read_text(encoding="utf-8"),
                         "---\nverdict: pass\n---\nBecause.\n")
        self.assertFalse(os.path.lexists(str(export)))

    def test_session_files_are_collected_from_the_runs_project_folder(self):
        support.install_fake_claude(self.env, self.record, session="read_all")
        run_dir = self.ok_run()
        call = self.one_call()
        argv = call["argv"]
        session_id = argv[argv.index("--session-id") + 1]
        project = paths.claude_project_dir(call["cwd"], env=self.env)
        self.assertEqual(project.parent, self.world.claude_home / "projects")
        self.assertEqual(project.name, re.sub(r"[^A-Za-z0-9]", "-", call["cwd"]))
        # Collected into the run directory, then purged (#27).
        self.assertFalse(project.exists())
        self.assertEqual(support.fake_claude_purges(self.record)[0]["argv"],
                         ["purge", call["cwd"], "--yes"])
        main = run_dir / "session" / (session_id + ".jsonl")
        self.assertTrue(main.is_file())
        self.assertIn(session_id, main.read_text(encoding="utf-8"))
        subagents = list((run_dir / "session" / "subagents").glob("*.jsonl"))
        self.assertEqual(len(subagents), 1)
        self.assertIn(call["cwd"], subagents[0].read_text(encoding="utf-8"))

    def test_a_failing_claude_is_reported_and_its_output_kept(self):
        support.install_fake_claude(self.env, self.record, fixture="read_partial", exit=3,
                                    stderr="API Error: overloaded\n")
        res = self.rig_run()
        self.assertEqual(res.returncode, 1, res.stderr)
        run_dir = Path(res.stdout.strip())
        self.assertIn("exited with 3", res.stderr)
        self.assertTrue((run_dir / "transcript.jsonl").read_text(encoding="utf-8"))
        self.assertEqual((run_dir / "stderr.log").read_text(encoding="utf-8"), "API Error: overloaded\n")
        record = json.loads((run_dir / "record.json").read_text(encoding="utf-8"))
        self.assertEqual(record["exit_code"], 3)

    def test_a_stalled_claude_is_killed_at_the_timeout(self):
        support.install_fake_claude(self.env, self.record, fixture="read_all", stall="forever")
        start = time.monotonic()
        res = self.rig_run("--timeout", "2", timeout=30)
        self.assertLess(time.monotonic() - start, 20)
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("timed out", res.stderr)
        run_dir = Path(res.stdout.strip())
        record = json.loads((run_dir / "record.json").read_text(encoding="utf-8"))
        self.assertIs(record["timed_out"], True)
        # The replayed transcript was flushed before the stall.
        self.assertTrue((run_dir / "transcript.jsonl").read_text(encoding="utf-8"))
        pid = self.one_call()["pid"]
        with self.assertRaises(ProcessLookupError):
            for _ in range(50):
                os.kill(pid, 0)
                time.sleep(0.1)


class OneRun(RunBase):
    """One plain run; ``self.call``, ``self.export`` and ``self.run_dir`` describe it."""

    def setUp(self):
        super().setUp()
        self.run_dir = self.ok_run()
        self.call = self.one_call()
        self.export = Path(self.call["cwd"])


class FileToolsStayInTheExport(OneRun):
    """The Read/Edit/Write tools are not sandboxed (#18) and ``--allowedTools``
    names them bare, which pre-approves every path. Without a block, a run's
    Write tool could overwrite a parallel run's ``out/answer.md`` or plant a
    ``CLAUDE.md`` in ``/private/tmp/mr`` or ``/private/tmp``, and its Read tool
    could read another export (other cases, their sensors)."""

    def test_file_tools_are_blocked_outside_the_working_directory(self):
        argv = self.call["argv"]
        perms = json.loads(argv[argv.index("--settings") + 1])["permissions"]
        self.assertEqual(perms, {"blockReadsOutsideWorkingDirectories": True,
                                 "blockWritesOutsideWorkingDirectories": True})


class AdditionLog(OneRun):
    """``$RIG_ADDITION_LOG`` is outside the export and doesn't reveal the private
    root: the agent's Bash sees the whole environment, and hooks run unsandboxed."""

    def test_addition_log_does_not_name_the_private_root(self):
        log = self.call["env"]["RIG_ADDITION_LOG"]
        self.assertNotIn(str(self.world.private), log)
        self.assertNotIn(str(self.world.private), json.dumps(self.call["env"]))
        self.assertEqual(log, str(self.export) + ".addition-log.jsonl")
        self.assertEqual(Path(log).parent, self.world.export_root)

    def test_record_names_the_addition_log(self):
        record = json.loads((self.run_dir / "record.json").read_text(encoding="utf-8"))
        self.assertEqual(record["addition_log"], str(self.export) + ".addition-log.jsonl")
        self.assertEqual(record["env_added"]["RIG_ADDITION_LOG"], record["addition_log"])

    def test_remove_export_deletes_the_addition_log(self):
        log = Path(str(self.export) + ".addition-log.jsonl")
        log.write_text('{"mechanism": "hook"}\n', encoding="utf-8")
        from rig import export
        export.remove_export(self.export, env=self.env)
        self.assertFalse(log.exists())
        self.assertFalse(self.export.exists())


class EnvironmentShapingVariables(RunBase):
    """Variables Claude Code reads that would change a run (#13: the normal stored
    login; one run line for every branch) never reach it."""

    SHAPING = {
        # Credentials and routing: an API key or token beats the stored login in -p.
        "ANTHROPIC_API_KEY": "sk-x", "ANTHROPIC_AUTH_TOKEN": "t", "ANTHROPIC_BASE_URL": "http://x",
        "ANTHROPIC_MODEL": "claude-opus-5-5", "ANTHROPIC_DEFAULT_SONNET_MODEL": "x",
        "ANTHROPIC_DEFAULT_HAIKU_MODEL": "x", "ANTHROPIC_SMALL_FAST_MODEL": "x",
        "ANTHROPIC_CUSTOM_HEADERS": "x", "ANTHROPIC_BETAS": "x", "ANTHROPIC_PROFILE": "x",
        "AWS_BEARER_TOKEN_BEDROCK": "x", "VERTEX_REGION_CLAUDE_5_5_SONNET": "x",
        # Behaviour: thinking, tool output limits, compaction, tool search.
        "MAX_THINKING_TOKENS": "1", "BASH_MAX_OUTPUT_LENGTH": "10", "BASH_DEFAULT_TIMEOUT_MS": "1",
        "BASH_MAX_TIMEOUT_MS": "1", "TASK_MAX_OUTPUT_LENGTH": "1", "DISABLE_AUTO_COMPACT": "1",
        "DISABLE_COMPACT": "1", "DISABLE_INTERLEAVED_THINKING": "1", "ENABLE_TOOL_SEARCH": "0",
        "ENABLE_CLAUDEAI_MCP_SERVERS": "1", "SLASH_COMMAND_TOOL_CHAR_BUDGET": "1",
        "MAX_MCP_OUTPUT_TOKENS": "1", "API_TIMEOUT_MS": "1", "USE_BUILTIN_RIPGREP": "0",
        # The rig's own folder (the public repo's path) and the previous one.
        "PWD": "/somewhere/munger", "OLDPWD": "/somewhere/else",
    }

    def test_run_shaping_variables_are_not_passed_on(self):
        env = dict(self.env, SOME_USER_VAR="kept", **self.SHAPING)
        self.ok_run(env=env)
        got = self.one_call()["env"]
        self.assertEqual(sorted(k for k in self.SHAPING if k in got), [])
        self.assertEqual(got["SOME_USER_VAR"], "kept")
        self.assertEqual(got["HOME"], self.env["HOME"])
        self.assertEqual(got["PATH"], self.env["PATH"])


class ExportRootUnderADeniedPath(RunBase):
    """#18 denies the Read/Edit tools on //Users/**, and no rule can re-open a
    deny: an export root under /Users would leave the agent unable to Read its
    own dossier, silently changing every run."""

    def test_export_root_under_users_is_refused_and_not_created(self):
        root = "/Users/.munger-test-%s/mr" % uuid.uuid4().hex
        self.env[paths.EXPORT_ROOT] = root
        res = self.rig_run()
        self.assert_refused(res, "under /Users", "the run line denies")
        self.assertFalse(os.path.lexists(os.path.dirname(root)))


class HarnessByCommit(RunBase):
    """``--commit <full sha>`` (``runner.run(..., commit=)``) instead of ``--branch``:
    #41 runs the baseline on ``main``'s commit at lock time, not on ``main``."""

    def read_record(self, run_dir):
        return json.loads((Path(run_dir) / "record.json").read_text(encoding="utf-8"))

    def rig_commit(self, *args):
        return support.run_rig(["run", "C01", "--repo", str(self.repo)] + list(args), self.env,
                               timeout=60)

    def test_cli_runs_on_a_commit_and_records_no_branch(self):
        # main moves on after the lock; the run still gets the locked commit's harness.
        (self.repo / "CLAUDE.md").write_text("# later\n", encoding="utf-8")
        support.git(self.repo, "add", "-A", env=self.env)
        support.git(self.repo, "commit", "-q", "-m", "later", env=self.env)
        res = self.rig_commit("--commit", self.sha)
        self.assertEqual(res.returncode, 0, res.stderr)
        record = self.read_record(res.stdout.strip())
        self.assertIsNone(record["branch"])
        self.assertEqual(record["harness_commit"], self.sha)
        self.assertFalse((Path(self.one_call()["cwd"]) / "CLAUDE.md").exists())

    def test_branch_run_records_both(self):
        record = self.read_record(self.ok_run())
        self.assertEqual(record["branch"], "main")
        self.assertEqual(record["harness_commit"], self.sha)

    def test_in_process_commit_is_keyword_only(self):
        from rig import runner
        res = runner.run("C01", commit=self.sha, repo=str(self.repo), env=self.env)
        self.assertEqual(res.exit_code, 0)
        self.assertIsNone(self.read_record(res.run_dir)["branch"])
        with self.assertRaises(TypeError):
            runner.run("C01", None, str(self.repo), self.env, 60, self.sha)

    def test_exactly_one_of_branch_and_commit(self):
        from rig import runner
        for kw in ({}, {"branch": "main", "commit": self.sha}):
            with self.subTest(kw=sorted(kw)):
                with self.assertRaises(runner.RunError):
                    runner.run("C01", repo=str(self.repo), env=self.env, **kw)
        self.assertEqual(self.calls(), [])
        res = self.rig_commit("--branch", "main", "--commit", self.sha)
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertIn("not allowed with", res.stderr)
        res = self.rig_commit()
        self.assertEqual(res.returncode, 2, res.stderr)
        self.assertEqual(self.calls(), [])

    def test_commit_must_be_a_full_known_sha(self):
        for bad in (self.sha[:12], "main", "0" * 40, self.sha.upper()):
            with self.subTest(commit=bad):
                res = self.rig_commit("--commit", bad)
                self.assert_refused(res, "commit")
        self.assertEqual(self.exports(), [])


class Refusals(RunBase):
    def test_unknown_branch(self):
        res = self.rig_run(branch="no-such-branch")
        self.assert_refused(res, "no-such-branch")
        self.assertEqual(self.exports(), [])

    def test_a_commit_is_not_a_branch(self):
        res = self.rig_run(branch=self.sha)
        self.assert_refused(res, "branch")

    def test_unknown_case(self):
        res = self.rig_run(case="C99")
        self.assert_refused(res)
        self.assertEqual(self.exports(), [])

    def test_no_claude_on_path(self):
        env = dict(self.env, PATH="/nonexistent")
        res = self.rig_run(env=env)
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertIn("claude", res.stderr)
        self.assertEqual(self.run_dirs(), [])
        self.assertEqual(self.exports(), [])


class ParentFolderCheck(RunBase):
    """Claude Code loads CLAUDE.md from parent folders: none may hold one, or .claude/."""

    def nested_root(self):
        root = self.tmp / "a" / "b" / "mr"
        root.mkdir(parents=True)
        self.env[paths.EXPORT_ROOT] = str(root)
        return root

    def test_claude_md_in_a_parent_folder_is_refused(self):
        root = self.nested_root()
        (self.tmp / "a" / "CLAUDE.md").write_text("# planted\n", encoding="utf-8")
        res = self.rig_run()
        self.assert_refused(res, str(self.tmp / "a" / "CLAUDE.md"))
        self.assertEqual(os.listdir(str(root)), [])

    def test_dot_claude_in_a_parent_folder_is_refused(self):
        root = self.nested_root()
        (self.tmp / "a" / "b" / ".claude").mkdir()
        res = self.rig_run()
        self.assert_refused(res, ".claude")
        self.assertEqual(os.listdir(str(root)), [])

    def test_claude_md_in_the_export_root_itself_is_refused(self):
        root = self.nested_root()
        (root / "CLAUDE.md").write_text("# planted\n", encoding="utf-8")
        res = self.rig_run()
        self.assert_refused(res, str(root / "CLAUDE.md"))
        self.assertEqual(os.listdir(str(root)), ["CLAUDE.md"])

    def test_a_clean_chain_runs(self):
        self.nested_root()
        self.ok_run()


class ExportRootCheck(RunBase):
    """The export root must be the user's own and writable by nobody else."""

    def test_group_or_other_writable_root_is_refused(self):
        root = self.world.export_root
        for mode in (0o775, 0o757, 0o777):
            with self.subTest(mode=oct(mode)):
                os.chmod(str(root), mode)
                try:
                    res = self.rig_run()
                finally:
                    os.chmod(str(root), 0o755)
                self.assert_refused(res, "writable")
                self.assertEqual(self.exports(), [])

    def test_root_owned_by_another_user_is_refused(self):
        if os.getuid() == 0:
            self.skipTest("running as root")
        other = "/usr"
        if os.stat(other).st_uid == os.getuid():
            self.skipTest("%s is owned by this user" % other)
        self.env[paths.EXPORT_ROOT] = other
        res = self.rig_run()
        self.assert_refused(res, "owned")

    def test_symlinked_root_is_refused(self):
        real = self.tmp / "real-root"
        real.mkdir()
        link = self.tmp / "link-root"
        os.symlink(str(real), str(link))
        self.env[paths.EXPORT_ROOT] = str(link)
        res = self.rig_run()
        self.assert_refused(res, "symlink")
        self.assertEqual(os.listdir(str(real)), [])

    def test_missing_root_is_created_private(self):
        root = self.tmp / "fresh" / "mr"
        self.env[paths.EXPORT_ROOT] = str(root)
        self.ok_run()
        self.assertEqual(os.stat(str(root)).st_mode & 0o022, 0)


class HarnessDenyRules(RunBase):
    """The harness deny rules name this export's harness files whether or not they exist."""

    harness = {"CLAUDE.md": "# Harness\n\nRead every document.\n"}

    def test_harness_is_exported_and_protected(self):
        self.ok_run()
        call = self.one_call()
        export = call["cwd"]
        self.assertIn("CLAUDE.md", call["cwd_files"])
        self.assertIn("Edit(/%s/CLAUDE.md)" % export, call["argv"])
        self.assertIn("Write(/%s/CLAUDE.md)" % export, call["argv"])


class FakeClaudeProtocol(unittest.TestCase):
    """The fake itself: it refuses to run unrecorded or to write under the real home."""

    def run_fake(self, env, cwd):
        return subprocess.run([str(support.FAKE_CLAUDE), "-p", "x"], env=env, cwd=str(cwd),
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)

    def test_refuses_without_a_record_file(self):
        with support.TempDir() as tmp:
            env = support.base_env(tmp)
            env["PATH"] = support.fake_claude_path()
            res = self.run_fake(env, tmp)
            self.assertEqual(res.returncode, 98)
            self.assertIn("FAKE_CLAUDE_RECORD", res.stderr)

    def test_refuses_to_write_sessions_under_the_real_home(self):
        with support.TempDir() as tmp:
            env = support.base_env(tmp)
            support.install_fake_claude(env, tmp / "rec.jsonl", session="read_all")
            env["HOME"] = os.path.expanduser("~")
            (tmp / "out").mkdir()
            res = subprocess.run([str(support.FAKE_CLAUDE), "--session-id", str(uuid.uuid4())],
                                 env=env, cwd=str(tmp), capture_output=True, text=True,
                                 stdin=subprocess.DEVNULL, timeout=30)
            self.assertEqual(res.returncode, 98, res.stderr)
            self.assertIn("real home", res.stderr)

    def test_each_call_records_start_and_end_times(self):
        with support.TempDir() as tmp:
            env = support.base_env(tmp)
            support.install_fake_claude(env, tmp / "rec.jsonl", exit=4, stall="0.3")
            before = time.time()
            res = self.run_fake(env, tmp)
            after = time.time()
            self.assertEqual(res.returncode, 4)
            (call,) = support.fake_claude_calls(tmp / "rec.jsonl")
            self.assertLessEqual(before, call["started"])
            self.assertGreaterEqual(call["ended"] - call["started"], 0.3)
            self.assertLessEqual(call["ended"], after)
            self.assertEqual(call["exit_code"], 4)

    def test_a_terminated_call_records_its_end(self):
        with support.TempDir() as tmp:
            env = support.base_env(tmp)
            support.install_fake_claude(env, tmp / "rec.jsonl", stall="forever")
            proc = subprocess.Popen([str(support.FAKE_CLAUDE), "-p", "x"], env=env, cwd=str(tmp),
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
            for _ in range(100):
                if support.fake_claude_calls(tmp / "rec.jsonl"):
                    break
                time.sleep(0.05)
            proc.terminate()
            proc.wait(10)
            (call,) = support.fake_claude_calls(tmp / "rec.jsonl")
            self.assertEqual(call["pid"], proc.pid)
            self.assertIsNotNone(call["ended"])
            self.assertEqual(call["exit_code"], -15)

    def test_max_concurrent_counts_overlapping_calls(self):
        with support.TempDir() as tmp:
            env = support.base_env(tmp)
            support.install_fake_claude(env, tmp / "rec.jsonl", stall="1")
            procs = [subprocess.Popen([str(support.FAKE_CLAUDE), "-p", "x"], env=env, cwd=str(tmp),
                                      stdin=subprocess.DEVNULL) for _ in range(3)]
            for p in procs:
                p.wait(30)
            calls = support.fake_claude_calls(tmp / "rec.jsonl")
            self.assertEqual(len(calls), 3)
            self.assertEqual(support.fake_claude_max_concurrent(calls), 3)
            support.install_fake_claude(env, tmp / "seq.jsonl", stall=None)
            for _ in range(3):
                self.run_fake(env, tmp)
            self.assertEqual(support.fake_claude_max_concurrent(
                support.fake_claude_calls(tmp / "seq.jsonl")), 1)

    def test_stall_after_line_pauses_mid_stream(self):
        with support.TempDir() as tmp:
            env = support.base_env(tmp)
            support.install_fake_claude(env, tmp / "rec.jsonl", fixture="read_all",
                                        stall_after_line=2, stall_seconds=1)
            start = time.monotonic()
            proc = subprocess.Popen([str(support.FAKE_CLAUDE), "-p", "x"], env=env, cwd=str(tmp),
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True)
            first = [proc.stdout.readline(), proc.stdout.readline()]
            early = time.monotonic() - start
            third = proc.stdout.readline()
            late = time.monotonic() - start
            rest = proc.stdout.read()
            proc.wait(30)
            fixture = (support.STREAM_JSON / "read_all.jsonl").read_text(encoding="utf-8")
            self.assertEqual("".join(first + [third]) + rest, fixture.replace("{EXPORT}", str(tmp)))
            self.assertLess(early, 0.9)
            self.assertGreaterEqual(late - early, 0.9)


    def test_exit_code_and_record(self):
        with support.TempDir() as tmp:
            env = support.base_env(tmp)
            support.install_fake_claude(env, tmp / "rec.jsonl", exit=7)
            res = self.run_fake(env, tmp)
            self.assertEqual(res.returncode, 7)
            calls = support.fake_claude_calls(tmp / "rec.jsonl")
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["argv"], ["-p", "x"])
            self.assertEqual(calls[0]["cwd"], str(tmp))


class StallMidStream(RunBase):
    """#29's stall rule: the transcript stops after line K while claude still runs."""

    def test_runner_timeout_keeps_the_lines_before_the_stall(self):
        support.install_fake_claude(self.env, self.record, fixture="read_all",
                                    stall_after_line=1, stall_seconds=600)
        res = self.rig_run("--timeout", "2", timeout=60)
        self.assertEqual(res.returncode, 1, res.stderr)
        run_dir = Path(res.stdout.strip())
        lines = (run_dir / "transcript.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["type"], "system")
        record = json.loads((run_dir / "record.json").read_text(encoding="utf-8"))
        self.assertIs(record["timed_out"], True)


if __name__ == "__main__":
    unittest.main()
