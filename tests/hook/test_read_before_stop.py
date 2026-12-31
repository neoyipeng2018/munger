"""Tests for the read-before-stop Stop hook (.claude/hooks/read_before_stop.py).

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
HOOK = os.path.join(HARNESS, "hooks", "read_before_stop.py")
SESSION_ID = "4b686b97-0000-4000-8000-000000000001"
PREFIX = "Before giving your verdict, read these in full: "

REPORTS = {
    "01_results_announcement.md": "# Results\n\nRevenue rose.\n\nRegistered in England No. 0000001. ROSE-17\n",
    "02_annual_report.md": "# Annual report\n\nChairman's statement.\n\nPrinted by Tamber Press on FSC paper. TAMBER-42\n\n\n",
    "03_notes.md": "# Notes\n\nNote 1. Accounting policies.\n\nAuditor: Holm & Reade LLP, Leeds. HOLM-88\n",
}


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

    def _doc(self, name):
        return os.path.join(self.export, "documents", name)

    def read(self, name, offset=1, limit=None, agent_id=None):
        """A Read tool call on a report (optionally only part of it)."""
        path = self.transcript
        if agent_id:
            os.makedirs(self.subagents, exist_ok=True)
            path = os.path.join(self.subagents, "agent-%s.jsonl" % agent_id)
        tool_input = {"file_path": self._doc(name)}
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

    def earlier_block(self, unread):
        """An earlier block by this hook, as a live Claude Code 2.1.341 run
        recorded it: one meta user message, plus a stop_hook_summary, an
        attachment and api-request-blob copies that must not be counted again."""
        reason = PREFIX + ", ".join(unread)
        command = "/usr/bin/python3 -I \"$CLAUDE_PROJECT_DIR/.claude/hooks/read_before_stop.py\""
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

    def compaction(self, text, is_compact_summary=True, visible_only=True):
        """A context compaction boundary and its summary user entry."""
        self._append(self.transcript, {
            "type": "system", "subtype": "compact_boundary", "content": "Conversation compacted",
            "compactMetadata": {"trigger": "auto", "preTokens": 350000}, "sessionId": SESSION_ID,
        })
        entry = {
            "type": "user", "isSidechain": False, "sessionId": SESSION_ID,
            "message": {"role": "user", "content": text},
        }
        if is_compact_summary:
            entry["isCompactSummary"] = True
        if visible_only:
            entry["isVisibleInTranscriptOnly"] = True
        self._append(self.transcript, entry)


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

    def run_hook(self, event=None, log=True, argv=None):
        env = {
            "PATH": "/usr/bin:/bin",
            "HOME": self.home,
            "CLAUDE_PROJECT_DIR": self.export,
        }
        if log:
            env["RIG_ADDITION_LOG"] = self.log_path
        proc = subprocess.run(
            argv or ["/bin/sh", "-c", self.command()],
            input=json.dumps(event or self.stop_event()),
            capture_output=True, text=True, env=env, cwd=self.export, timeout=60,
        )
        return proc

    def assert_allows(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "")

    def assert_blocks(self, proc, unread):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout), {
            "decision": "block",
            "reason": PREFIX + ", ".join(unread),
        })

    def log_lines(self):
        if not os.path.exists(self.log_path):
            return []
        with open(self.log_path) as f:
            return [json.loads(line) for line in f]


class ReadDetectionTest(HookTestCase):
    def test_all_read_allows(self):
        self.session.read("01_results_announcement.md")
        self.session.read("02_annual_report.md")
        self.session.cat("03_notes.md")
        self.assert_allows(self.run_hook())
        self.assertEqual(self.log_lines(), [{"event": "Stop", "action": "allow", "items": []}])

    def test_one_unread_blocks_naming_only_it(self):
        self.session.read("01_results_announcement.md")
        self.session.read("03_notes.md")
        self.assert_blocks(self.run_hook(), ["02_annual_report.md"])
        self.assertEqual(self.log_lines(),
                         [{"event": "Stop", "action": "block", "items": ["02_annual_report.md"]}])

    def test_nothing_read_names_every_report_in_order(self):
        self.assert_blocks(self.run_hook(), sorted(REPORTS))

    def test_read_only_by_a_subagent_allows(self):
        self.session.read("01_results_announcement.md")
        self.session.read("02_annual_report.md", agent_id="a1b2c3d4e5f60718")
        self.session.read("03_notes.md", agent_id="a9f8e7d6c5b4a392")
        with open(os.path.join(self.session.subagents, "agent-a1b2c3d4e5f60718.meta.json"), "w") as f:
            json.dump({"agentType": "general-purpose"}, f)
        self.assert_allows(self.run_hook())

    def test_truncated_read_is_still_unread(self):
        self.session.read("01_results_announcement.md")
        self.session.read("02_annual_report.md", limit=3)  # stops before the last line
        self.session.read("03_notes.md")
        self.assert_blocks(self.run_hook(), ["02_annual_report.md"])

    def test_reading_only_the_tail_counts(self):
        # Read = the last line was seen; a tail-only read counts by design (#12).
        self.session.read("01_results_announcement.md", offset=5, limit=1)
        self.session.read("02_annual_report.md")
        self.session.read("03_notes.md")
        self.assert_allows(self.run_hook())

    def test_last_line_outside_a_tool_result_does_not_count(self):
        self.session.read("01_results_announcement.md")
        self.session.read("02_annual_report.md")
        self.session.assistant_text("Auditor: Holm & Reade LLP, Leeds. HOLM-88")
        self.assert_blocks(self.run_hook(), ["03_notes.md"])

    def test_every_file_in_documents_is_a_report(self):
        with open(os.path.join(self.export, "documents", "04_extra.txt"), "w") as f:
            f.write("Some appendix.\nEnd of appendix. QX-5\n")
        for name in REPORTS:
            self.session.read(name)
        self.assert_blocks(self.run_hook(), ["04_extra.txt"])


class BlockLimitTest(HookTestCase):
    def test_blocks_while_fewer_than_three_earlier_blocks(self):
        self.session.earlier_block(sorted(REPORTS))
        self.session.read("01_results_announcement.md")
        self.session.earlier_block(["02_annual_report.md", "03_notes.md"])
        self.session.read("03_notes.md")
        self.assert_blocks(self.run_hook(self.stop_event(stop_hook_active=True)), ["02_annual_report.md"])

    def test_fourth_stop_allows(self):
        for _ in range(3):
            self.session.earlier_block(["02_annual_report.md"])
        self.session.read("01_results_announcement.md")
        self.session.read("03_notes.md")
        self.assert_allows(self.run_hook(self.stop_event(stop_hook_active=True)))
        self.assertEqual(self.log_lines(),
                         [{"event": "Stop", "action": "allow", "items": ["02_annual_report.md"]}])

    def test_four_stops_in_a_row(self):
        """Feed each block back into the transcript the way Claude Code does."""
        self.session.read("01_results_announcement.md")
        actions = []
        for i in range(4):
            proc = self.run_hook(self.stop_event(stop_hook_active=i > 0))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            if proc.stdout.strip():
                actions.append("block")
                self.session.earlier_block(["02_annual_report.md", "03_notes.md"])
            else:
                actions.append("allow")
        self.assertEqual(actions, ["block", "block", "block", "allow"])
        self.assertEqual([line["action"] for line in self.log_lines()], actions)

    def test_compaction_summaries_quoting_earlier_block_do_not_count(self):
        # #192: one real block followed by two compactions quoting the block message
        # must count as 1 block, not 3.
        self.session.read("01_results_announcement.md")
        self.session.earlier_block(["02_annual_report.md", "03_notes.md"])
        summary = (
            "This session is being continued from a previous conversation that ran out of context.\n\n"
            "Earlier, Stop hook feedback:\n" + PREFIX + "02_annual_report.md, 03_notes.md\n"
            "The user still needs to read 02_annual_report.md and 03_notes.md."
        )
        self.session.compaction(summary)
        self.session.compaction(summary)
        self.assert_blocks(self.run_hook(self.stop_event(stop_hook_active=True)),
                           ["02_annual_report.md", "03_notes.md"])

    def test_compaction_summary_without_flags_and_flagged_summary_starting_with_prefix_do_not_count(self):
        self.session.read("01_results_announcement.md")
        self.session.earlier_block(["02_annual_report.md", "03_notes.md"])
        # Even without isCompactSummary/isVisibleInTranscriptOnly, prose quoting the message does not count.
        self.session.compaction("Summary: the hook said " + PREFIX + "02_annual_report.md",
                                is_compact_summary=False, visible_only=False)
        # Even if a flagged compact summary starts with the feedback prefix, it does not count.
        self.session.compaction("Stop hook feedback:\n" + PREFIX + "02_annual_report.md",
                                is_compact_summary=True, visible_only=False)
        self.session.compaction([{"type": "text", "text": "Stop hook feedback:\n" + PREFIX + "02_annual_report.md"}],
                                is_compact_summary=False, visible_only=True)
        self.assert_blocks(self.run_hook(self.stop_event(stop_hook_active=True)),
                           ["02_annual_report.md", "03_notes.md"])

    def test_three_real_blocks_with_compactions_still_allow_on_fourth_stop(self):
        self.session.read("01_results_announcement.md")
        summary = "This session is being continued.\nQuoted: " + PREFIX + "02_annual_report.md, 03_notes.md"
        actions = []
        for i in range(4):
            proc = self.run_hook(self.stop_event(stop_hook_active=i > 0))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            if proc.stdout.strip():
                actions.append("block")
                self.session.earlier_block(["02_annual_report.md", "03_notes.md"])
                self.session.compaction(summary)
            else:
                actions.append("allow")
        self.assertEqual(actions, ["block", "block", "block", "allow"])


class LogTest(HookTestCase):
    def test_no_log_written_when_unset(self):
        proc = self.run_hook(log=False)
        self.assert_blocks(proc, sorted(REPORTS))
        self.assertEqual(os.listdir(os.path.dirname(self.log_path)), [])

    def test_appends_one_line_per_firing(self):
        self.run_hook()
        self.session.read("01_results_announcement.md")
        self.run_hook()
        self.assertEqual([(l["action"], len(l["items"])) for l in self.log_lines()],
                         [("block", 3), ("block", 2)])


class FailureTest(HookTestCase):
    def test_missing_transcript_fails_open(self):
        event = self.stop_event()
        event["transcript_path"] = os.path.join(self.tmp, "missing.jsonl")
        proc = self.run_hook(event)
        self.assertEqual(proc.returncode, 1)  # non-blocking error: the stop goes ahead
        self.assertEqual(proc.stdout.strip(), "")
        self.assertEqual(self.log_lines(), [{"event": "Stop", "action": "error", "items": []}])


class InterpreterIsolationTest(HookTestCase):
    """Hooks run outside the sandbox, so nothing the agent can write into the
    export (a module beside the hook) and nothing user-level (PYTHONPATH, the
    user site-packages under $HOME) may run inside the hook's interpreter."""

    PLANTED = "import sys; sys.stderr.write('PLANTED RAN\\n'); sys.exit(0)\n"

    def test_module_planted_beside_the_hook_is_not_imported(self):
        with open(os.path.join(self.export, ".claude", "hooks", "json.py"), "w") as f:
            f.write(self.PLANTED)
        proc = self.run_hook()
        self.assertNotIn("PLANTED RAN", proc.stderr)
        self.assert_blocks(proc, sorted(REPORTS))

    def test_user_site_and_pythonpath_are_ignored(self):
        user_site = os.path.join(self.home, "Library", "Python", "%d.%d" % sys.version_info[:2],
                                 "lib", "python", "site-packages")
        pythonpath = os.path.join(self.tmp, "pythonpath")
        for folder in (user_site, pythonpath):
            os.makedirs(folder)
            with open(os.path.join(folder, "json.py"), "w") as f:
                f.write(self.PLANTED)
        with open(os.path.join(user_site, "planted.pth"), "w") as f:
            f.write("import sys; sys.stderr.write('PLANTED RAN\\n')\n")
        env = {"PATH": "/usr/bin:/bin", "HOME": self.home, "CLAUDE_PROJECT_DIR": self.export,
               "PYTHONPATH": pythonpath}
        proc = subprocess.run(["/bin/sh", "-c", self.command()], input=json.dumps(self.stop_event()),
                              capture_output=True, text=True, env=env, cwd=self.export, timeout=60)
        self.assertNotIn("PLANTED RAN", proc.stderr)
        self.assert_blocks(proc, sorted(REPORTS))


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
        os.symlink(target, os.path.join(self.export, "documents", "04_link.md"))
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
        self.session.read("01_results_announcement.md")
        self.session.read("02_annual_report.md", agent_id="a1b2c3d4e5f60718")
        wrapper = os.path.join(self.tmp, "audit_wrapper.py")
        with open(wrapper, "w") as f:
            f.write(self.AUDIT)
        audit_log = os.path.join(self.tmp, "audit.jsonl")
        proc = self.run_hook(argv=["/usr/bin/python3", "-I", wrapper,
                                   os.path.join(self.export, ".claude", "hooks", "read_before_stop.py"),
                                   audit_log])
        self.assert_blocks(proc, ["03_notes.md"])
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
                         [".claude/agents/incentives.md", ".claude/agents/inverter.md",
                          ".claude/hooks/answer_gate.py", ".claude/hooks/incentives.py",
                          ".claude/hooks/inversion.py", ".claude/hooks/read_before_stop.py",
                          ".claude/hooks/valuation.py", ".claude/settings.json",
                          ".claude/tools/valuation.py"])
        for name in ("CLAUDE.md", "AGENTS.md"):
            self.assertFalse(os.path.exists(os.path.join(REPO, name)), name)

    def test_read_before_stop_has_no_hook_key_literal(self):
        # rig/costactivity.py treats a baseline hook script with the string literal "hook"
        # as a named hook script; read_before_stop.py logs unnamed Stop lines (#164, #187).
        import ast
        with open(HOOK, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        literals = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
        self.assertNotIn("hook", literals)

    def test_command_uses_project_dir_and_system_python(self):
        with open(SETTINGS) as f:
            settings = json.load(f)
        self.assertEqual(sorted(settings), ["hooks", "sandbox"])  # experiment 004: hooks + sandbox denyWrite
        self.assertEqual(sorted(settings["hooks"]), ["PreToolUse", "SessionStart", "Stop", "SubagentStop"])
        [group] = settings["hooks"]["Stop"]
        [hook] = group["hooks"]  # the kept Stop hook is unchanged
        self.assertTrue(hook["command"].startswith("/usr/bin/python3 "), hook["command"])
        self.assertIn("$CLAUDE_PROJECT_DIR/.claude/hooks/read_before_stop.py", hook["command"])

    def test_no_home_or_private_paths(self):
        for rel in self.harness_files():
            with open(os.path.join(REPO, rel), encoding="utf-8") as f:
                text = f.read()
            for banned in ("~", "$HOME", "munger-private", "/Users/", REPO):
                self.assertNotIn(banned, text, "%s mentions %r" % (rel, banned))


if __name__ == "__main__":
    unittest.main()
