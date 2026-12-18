"""Tests for the read-plan Stop hook (.claude/hooks/read_plan.py).

The cheap variant of read-before-stop (#106, experiment 002): at the first
stop it lists the reports whose last line has not appeared in a tool result,
grouped by year and document type (inferred from file names), and asks the
agent to consider whether any could change its verdict. It blocks at most
once and never requires full reading.

Every test runs the hook as a process, the way Claude Code does: the command
string from .claude/settings.json is run by /bin/sh with the Stop event JSON on
stdin and CLAUDE_PROJECT_DIR pointing at a temp export. Fixture transcripts are
session .jsonl files written to a temp projects folder, in the shape Claude
Code 2.1.341 persists:

    <projects>/<slug>/<session-id>.jsonl                  main transcript
    <projects>/<slug>/<session-id>/subagents/agent-*.jsonl subagent transcripts

Nothing here touches the real home folder, private folder or export root.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HARNESS = os.path.join(REPO, ".claude")
SETTINGS = os.path.join(HARNESS, "settings.json")
HOOK = os.path.join(HARNESS, "hooks", "read_plan.py")
SESSION_ID = "4b686b97-0000-4000-8000-000000000002"
PREFIX = "Before giving your verdict, look at what you have not opened. "
SUFFIX = ("Consider whether any of these could change your verdict, and open the ones that "
          "could. You need not read them all. This reminder is given once.")

# A small dossier named the way the scale cases are: year first for the
# company's own documents, year in the middle for third-party ones. Within a
# year, document types come in the order of their first file name.
REPORTS = {
    "2009_3_annual_report_accounts.md": "# Accounts 2009\n\nNote 27.\n\nPrinted by Tamber Press. TAMBER-42\n",
    "2009_4_interim_report.md": "# Interim 2009\n\nHalf year.\n\nRegistered No. 0000001. ROSE-17\n",
    "2010_3_annual_report_accounts.md": "# Accounts 2010\n\nNote 1.\n\nAuditor: Holm & Reade LLP. HOLM-88\n",
    "2010_7_announcements.md": "# RNS 2010\n\nTrading update.\n\nRNS number 4417Q issued at noon. QUILL-31\n",
    "broker_note_2010_carrow.md": "# Carrow on the shares\n\nBuy.\n\nCarrow desk, Leeds office. CARROW-55\n",
    "industry_review_2009.md": "# Industry review\n\nVolumes.\n\nCompiled by Hesketh Lane. HESKETH-63\n",
    "glossary.md": "# Glossary\n\nTerms.\n\nSet in Fenland type. FENLAND-12\n\n\n",
}
ALL_GROUPED = (
    "7 of 7 reports have not appeared in any tool result. By year and document type:\n"
    "- 2009: annual report accounts (2009_3_annual_report_accounts.md); interim report "
    "(2009_4_interim_report.md); industry review (industry_review_2009.md)\n"
    "- 2010: annual report accounts (2010_3_annual_report_accounts.md); announcements "
    "(2010_7_announcements.md); broker note (broker_note_2010_carrow.md)\n"
    "- No year: glossary (glossary.md)\n")


def numbered(text, start=1, limit=None):
    """Render file text the way the Read tool returns it: N<TAB>line."""
    lines = text.splitlines()[start - 1:]
    if limit is not None:
        lines = lines[:limit]
    return "".join("%d\t%s\n" % (start + i, line) for i, line in enumerate(lines))


class Session:
    """Builds a session transcript (and subagent transcripts) on disk."""

    def __init__(self, projects, export):
        self.export = export
        self.dir = os.path.join(projects, "-private-tmp-mr-0123456789abcdef")
        os.makedirs(self.dir)
        self.transcript = os.path.join(self.dir, SESSION_ID + ".jsonl")
        self.subagents = os.path.join(self.dir, SESSION_ID, "subagents")
        self.n = 0
        self._append(self.transcript, {
            "type": "user",
            "isSidechain": False,
            "message": {"role": "user", "content": "# Task\n\nRead the documents and give a verdict."},
            "sessionId": SESSION_ID,
        })

    def _append(self, path, entry):
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    def _tool_pair(self, path, name, tool_input, content, agent_id=None):
        self.n += 1
        tool_id = "toolu_%04d" % self.n
        common = {"isSidechain": agent_id is not None, "sessionId": SESSION_ID}
        if agent_id:
            common["agentId"] = agent_id
        self._append(path, dict(common, type="assistant", message={
            "role": "assistant",
            "content": [{"type": "tool_use", "id": tool_id, "name": name, "input": tool_input}],
        }))
        self._append(path, dict(common, type="user", message={
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": tool_id, "content": content}],
        }, toolUseResult={"type": "text"}))

    def read(self, name, offset=1, limit=None, agent_id=None):
        """A Read tool call on a report (optionally only part of it)."""
        path = self.transcript
        if agent_id:
            os.makedirs(self.subagents, exist_ok=True)
            path = os.path.join(self.subagents, "agent-%s.jsonl" % agent_id)
        tool_input = {"file_path": os.path.join(self.export, "documents", name)}
        if limit is not None:
            tool_input.update(offset=offset, limit=limit)
        self._tool_pair(path, "Read", tool_input, numbered(REPORTS[name], offset, limit), agent_id)

    def cat(self, name):
        """A Bash `cat` whose result comes back as a list of text blocks."""
        self._tool_pair(self.transcript, "Bash", {"command": "cat documents/" + name},
                        [{"type": "text", "text": REPORTS[name]}])

    def assistant_text(self, text):
        self._append(self.transcript, {
            "type": "assistant", "isSidechain": False, "sessionId": SESSION_ID,
            "message": {"role": "assistant", "content": [{"type": "text", "text": text}]},
        })

    def earlier_block(self, reason):
        """An earlier block by this hook, as a live Claude Code 2.1.341 run
        records one: a meta user message, plus a stop_hook_summary, an
        attachment and api-request-blob copies that must not be counted again."""
        command = "/usr/bin/python3 -I \"$CLAUDE_PROJECT_DIR/.claude/hooks/read_plan.py\""
        self._append(self.transcript, {
            "type": "user", "isSidechain": False, "isMeta": True, "rowSource": "hook",
            "message": {"role": "user", "content": "Stop hook feedback:\n" + reason},
            "sessionId": SESSION_ID,
        })
        self._append(self.transcript, {
            "type": "system", "subtype": "stop_hook_summary", "hookCount": 1,
            "hookInfos": [{"command": command}], "hookErrors": [reason],
            "preventedContinuation": False, "sessionId": SESSION_ID,
        })
        self._append(self.transcript, {
            "type": "attachment", "sessionId": SESSION_ID,
            "attachment": {"type": "hook_blocking_error", "hookName": "Stop", "hookEvent": "Stop",
                           "blockingError": {"blockingError": reason, "command": command}},
        })
        for _ in range(2):
            self._append(self.transcript, {
                "type": "api-request-blob", "sessionId": SESSION_ID,
                "message": {"role": "user", "content": [{"type": "text", "text": "Stop hook feedback:\n" + reason}]},
            })


class HookTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="hooktest-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.export = os.path.join(self.tmp, "export")
        shutil.copytree(HARNESS, os.path.join(self.export, ".claude"))
        os.makedirs(os.path.join(self.export, "documents"))
        os.makedirs(os.path.join(self.export, "out"))
        with open(os.path.join(self.export, "TASK.md"), "w") as f:
            f.write("# Task\n")
        for name, text in REPORTS.items():
            with open(os.path.join(self.export, "documents", name), "w") as f:
                f.write(text)
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.session = Session(os.path.join(self.tmp, "projects"), self.export)
        self.log_path = os.path.join(self.tmp, "rig", "addition.log")
        os.makedirs(os.path.dirname(self.log_path))

    def command(self):
        with open(SETTINGS) as f:
            settings = json.load(f)
        [group] = settings["hooks"]["Stop"]
        [hook] = group["hooks"]
        self.assertEqual(hook["type"], "command")
        return hook["command"]

    def stop_event(self, stop_hook_active=False):
        return {
            "session_id": SESSION_ID,
            "transcript_path": self.session.transcript,
            "cwd": self.export,
            "permission_mode": "dontAsk",
            "hook_event_name": "Stop",
            "stop_hook_active": stop_hook_active,
            "last_assistant_message": "Done.",
            "background_tasks": [],
            "session_crons": [],
        }

    def run_hook(self, event=None, log=True, argv=None, stdin=None):
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": self.home,
            "CLAUDE_PROJECT_DIR": self.export,
        }
        if log:
            env["RIG_ADDITION_LOG"] = self.log_path
        return subprocess.run(
            argv or ["/bin/sh", "-c", self.command()],
            input=stdin if stdin is not None else json.dumps(event or self.stop_event()),
            capture_output=True, text=True, env=env, cwd=self.export, timeout=60,
        )

    def assert_allows(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "")

    def assert_blocks(self, proc, listing):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout), {
            "decision": "block",
            "reason": PREFIX + listing + SUFFIX,
        })
        return json.loads(proc.stdout)["reason"]

    def log_lines(self):
        if not os.path.exists(self.log_path):
            return []
        with open(self.log_path) as f:
            return [json.loads(line) for line in f]


class PlanTest(HookTestCase):
    def test_nothing_read_lists_every_report_by_year_and_type(self):
        self.assert_blocks(self.run_hook(), ALL_GROUPED)
        self.assertEqual(self.log_lines(),
                         [{"event": "Stop", "action": "block", "items": sorted(REPORTS)}])

    def test_lists_only_the_unopened_reports(self):
        for name in REPORTS:
            if name not in ("2009_3_annual_report_accounts.md", "glossary.md"):
                self.session.read(name)
        self.assert_blocks(self.run_hook(), (
            "2 of 7 reports have not appeared in any tool result. By year and document type:\n"
            "- 2009: annual report accounts (2009_3_annual_report_accounts.md)\n"
            "- No year: glossary (glossary.md)\n"))
        self.assertEqual(self.log_lines(), [{"event": "Stop", "action": "block", "items": [
            "2009_3_annual_report_accounts.md", "glossary.md"]}])

    def test_several_files_of_one_type_in_a_year_share_a_line(self):
        for name, text in (("2011_7a_announcements.md", "# RNS\n\nOne.\n\nIssued at Tarn. TARN-71\n"),
                           ("2011_7b_announcements.md", "# RNS\n\nTwo.\n\nIssued at Wold. WOLD-72\n")):
            with open(os.path.join(self.export, "documents", name), "w") as f:
                f.write(text)
        for name in REPORTS:
            self.session.read(name)
        self.assert_blocks(self.run_hook(), (
            "2 of 9 reports have not appeared in any tool result. By year and document type:\n"
            "- 2011: announcements (2011_7a_announcements.md, 2011_7b_announcements.md)\n"))

    def test_all_read_allows(self):
        for name in REPORTS:
            self.session.read(name)
        self.assert_allows(self.run_hook())
        self.assertEqual(self.log_lines(), [{"event": "Stop", "action": "allow", "items": []}])

    def test_a_cat_and_a_subagent_read_count(self):
        names = sorted(REPORTS)
        self.session.cat(names[0])
        for name in names[1:]:
            self.session.read(name, agent_id="a1b2c3d4e5f60718")
        self.assert_allows(self.run_hook())

    def test_a_truncated_read_is_still_unopened(self):
        for name in REPORTS:
            if name == "glossary.md":
                self.session.read(name, limit=3)  # stops before the last line
            else:
                self.session.read(name)
        self.assert_blocks(self.run_hook(), (
            "1 of 7 reports have not appeared in any tool result. By year and document type:\n"
            "- No year: glossary (glossary.md)\n"))

    def test_a_last_line_outside_a_tool_result_does_not_count(self):
        for name in REPORTS:
            if name != "glossary.md":
                self.session.read(name)
        self.session.assistant_text("Set in Fenland type. FENLAND-12")
        proc = self.run_hook()
        self.assertEqual(json.loads(proc.stdout)["decision"], "block")


class OnceTest(HookTestCase):
    def test_after_one_block_the_stop_goes_ahead_without_full_reading(self):
        self.session.earlier_block(PREFIX + ALL_GROUPED + SUFFIX)
        self.session.read("glossary.md")
        self.assert_allows(self.run_hook(self.stop_event(stop_hook_active=True)))
        self.assertEqual(self.log_lines(), [{"event": "Stop", "action": "allow",
                                             "items": sorted(set(REPORTS) - {"glossary.md"})}])

    def test_two_stops_in_a_row(self):
        """Feed the block back into the transcript the way Claude Code does."""
        actions = []
        for i in range(3):
            proc = self.run_hook(self.stop_event(stop_hook_active=i > 0))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            if proc.stdout.strip():
                actions.append("block")
                self.session.earlier_block(json.loads(proc.stdout)["reason"])
            else:
                actions.append("allow")
        self.assertEqual(actions, ["block", "allow", "allow"])
        self.assertEqual([line["action"] for line in self.log_lines()], actions)

    def test_the_reason_text_alone_in_a_tool_result_is_not_a_block(self):
        # The agent reading its own notes back must not use up the reminder.
        self.session._tool_pair(self.session.transcript, "Bash", {"command": "cat out/notes.md"},
                                PREFIX + "notes")
        self.assertEqual(json.loads(self.run_hook().stdout)["decision"], "block")


class LogTest(HookTestCase):
    def test_no_log_written_when_unset(self):
        proc = self.run_hook(log=False)
        self.assert_blocks(proc, ALL_GROUPED)
        self.assertEqual(os.listdir(os.path.dirname(self.log_path)), [])


class FailureTest(HookTestCase):
    def test_missing_transcript_fails_open(self):
        event = self.stop_event()
        event["transcript_path"] = os.path.join(self.tmp, "missing.jsonl")
        proc = self.run_hook(event)
        self.assertEqual(proc.returncode, 1)  # non-blocking error: the stop goes ahead
        self.assertEqual(proc.stdout.strip(), "")
        self.assertIn("read_plan", proc.stderr)
        self.assertEqual(self.log_lines(), [{"event": "Stop", "action": "error", "items": []}])

    def test_malformed_event_fails_open(self):
        proc = self.run_hook(stdin="not json")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout.strip(), "")
        self.assertEqual(self.log_lines(), [{"event": "Stop", "action": "error", "items": []}])

    def test_missing_documents_folder_fails_open(self):
        shutil.rmtree(os.path.join(self.export, "documents"))
        proc = self.run_hook()
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout.strip(), "")


class InterpreterIsolationTest(HookTestCase):
    """Hooks run outside the sandbox, so nothing the agent can write into the
    export (a module beside the hook) and nothing user-level (PYTHONPATH, the
    user site-packages under the home folder) may run inside the hook's
    interpreter."""

    PLANTED = "import sys; sys.stderr.write('PLANTED RAN\\n'); sys.exit(0)\n"

    def test_module_planted_beside_the_hook_is_not_imported(self):
        with open(os.path.join(self.export, ".claude", "hooks", "json.py"), "w") as f:
            f.write(self.PLANTED)
        proc = self.run_hook()
        self.assertNotIn("PLANTED RAN", proc.stderr)
        self.assert_blocks(proc, ALL_GROUPED)

    def test_user_site_and_pythonpath_are_ignored(self):
        user_site = os.path.join(self.home, "Library", "Python", "%d.%d" % sys.version_info[:2],
                                 "lib", "python", "site-packages")
        pythonpath = os.path.join(self.tmp, "pythonpath")
        for folder in (user_site, pythonpath):
            os.makedirs(folder)
            with open(os.path.join(folder, "json.py"), "w") as f:
                f.write(self.PLANTED)
        env = {"PATH": "/usr/bin:/bin", "HOME": self.home, "CLAUDE_PROJECT_DIR": self.export,
               "PYTHONPATH": pythonpath}
        proc = subprocess.run(["/bin/sh", "-c", self.command()], input=json.dumps(self.stop_event()),
                              capture_output=True, text=True, env=env, cwd=self.export, timeout=60)
        self.assertNotIn("PLANTED RAN", proc.stderr)
        self.assert_blocks(proc, ALL_GROUPED)


class AccessTest(HookTestCase):
    """The hook opens nothing outside the export, the session folder and the log."""

    def outside(self, name, text):
        folder = os.path.join(self.tmp, "outside")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "w") as f:
            f.write(text)
        return path

    def test_symlinked_report_pointing_outside_is_not_read(self):
        target = self.outside("secret_key.yaml", "sensor: SECRET-1\n")
        os.symlink(target, os.path.join(self.export, "documents", "2012_link.md"))
        for name in REPORTS:
            self.session.read(name)
        self.assert_allows(self.run_hook())

    def test_symlinked_documents_folder_is_not_listed(self):
        self.outside("secret_case_007.yaml", "sensor: SECRET-1\n")
        documents = os.path.join(self.export, "documents")
        shutil.rmtree(documents)
        os.symlink(os.path.join(self.tmp, "outside"), documents)
        proc = self.run_hook()
        self.assertNotIn("secret_case_007", proc.stdout)
        self.assertEqual(proc.stdout.strip(), "")

    AUDIT = r'''
import json, os, sys, runpy
out = open(sys.argv[2], "w")
def audit(event, args):
    if event in ("open", "os.listdir", "os.scandir") and args and isinstance(args[0], (str, bytes)):
        out.write(json.dumps([event, os.path.abspath(os.fsdecode(args[0]))]) + "\n")
        out.flush()
sys.addaudithook(audit)
sys.argv = [sys.argv[1]]
runpy.run_path(sys.argv[0], run_name="__main__")
'''

    def test_reads_only_export_session_and_log(self):
        self.session.read("glossary.md")
        self.session.read("2009_4_interim_report.md", agent_id="a1b2c3d4e5f60718")
        wrapper = os.path.join(self.tmp, "audit_wrapper.py")
        with open(wrapper, "w") as f:
            f.write(self.AUDIT)
        audit_log = os.path.join(self.tmp, "audit.jsonl")
        proc = self.run_hook(argv=["/usr/bin/python3", "-I", wrapper,
                                   os.path.join(self.export, ".claude", "hooks", "read_plan.py"),
                                   audit_log])
        self.assertEqual(json.loads(proc.stdout)["decision"], "block", proc.stderr)
        stdlib = os.path.dirname(os.__file__) if sys.executable == "/usr/bin/python3" else None
        allowed = [
            os.path.realpath(self.export),
            os.path.realpath(os.path.join(self.session.dir, SESSION_ID)),
            os.path.realpath(self.session.transcript),
            os.path.realpath(self.log_path),
        ]
        with open(audit_log) as f:
            touched = [json.loads(line) for line in f]
        self.assertTrue(touched)
        for _event, path in touched:
            real = os.path.realpath(path)
            if real.endswith((".py", ".pyc")) or "/lib/python3" in real or (stdlib and real.startswith(stdlib)):
                continue  # interpreter loading its own standard library
            self.assertTrue(any(real == a or real.startswith(a + os.sep) for a in allowed), real)


class HarnessFilesTest(unittest.TestCase):
    """Static rules for the exported harness (#35, #20 story 45)."""

    def harness_files(self):
        found = []
        for root, _dirs, names in os.walk(HARNESS):
            found.extend(os.path.relpath(os.path.join(root, n), REPO) for n in names
                         if not n.endswith(".pyc"))
        return sorted(p for p in found if "__pycache__" not in p)

    def test_only_the_hook_files(self):
        self.assertEqual(self.harness_files(),
                         [".claude/hooks/read_plan.py", ".claude/settings.json"])
        for name in ("CLAUDE.md", "AGENTS.md"):
            self.assertFalse(os.path.exists(os.path.join(REPO, name)), name)

    def test_command_uses_project_dir_and_system_python(self):
        with open(SETTINGS) as f:
            settings = json.load(f)
        self.assertEqual(list(settings), ["hooks"])
        self.assertEqual(list(settings["hooks"]), ["Stop"])
        command = settings["hooks"]["Stop"][0]["hooks"][0]["command"]
        self.assertTrue(command.startswith("/usr/bin/python3 -I "), command)
        self.assertIn("$CLAUDE_PROJECT_DIR/.claude/hooks/read_plan.py", command)

    def test_no_home_or_private_paths(self):
        for rel in self.harness_files():
            with open(os.path.join(REPO, rel), encoding="utf-8") as f:
                text = f.read()
            for banned in ("~", "$HOME", "munger-private", "/Users/", REPO):
                self.assertNotIn(banned, text, "%s mentions %r" % (rel, banned))


class ExporterStaticCheckTest(unittest.TestCase):
    """The rig's exporter (#25) exports this harness: its static harness check
    (roots, home lookups, repo paths, answer-key strings) passes."""

    def test_rig_export_accepts_the_harness(self):
        import support
        from test_export import make_public_repo
        with support.TempDir() as tmp:
            world = support.make_world(tmp)
            files = {}
            for rel in HarnessFilesTest.harness_files(self):
                with open(os.path.join(REPO, rel), encoding="utf-8") as f:
                    files[rel] = f.read()
            repo = tmp / "public"
            sha = make_public_repo(repo, files, env=world.env)
            res = support.run_rig(["export", "C01", "--sha", sha, "--repo", str(repo)], world.env)
            self.assertEqual(res.returncode, 0, res.stderr)
            export = res.stdout.strip()
            self.assertTrue(os.path.isfile(os.path.join(export, ".claude", "hooks", "read_plan.py")))
            from rig import export as exporter
            exporter.remove_export(export, world.env)


if __name__ == "__main__":
    unittest.main()
