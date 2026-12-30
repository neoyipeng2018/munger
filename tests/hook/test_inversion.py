"""Tests for the inverter hooks (.claude/hooks/inversion.py, experiment 004).

Every test runs a hook as a process, the way Claude Code does: the command
string from .claude/settings.json is run by /bin/sh with the event JSON on stdin
and CLAUDE_PROJECT_DIR pointing at a temp export. Session and subagent
transcripts are written in the shape Claude Code 2.1.341 persists (see
test_read_before_stop). The company, documents and figures are fictional.

Nothing here touches the real home folder, private folder or export root.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HARNESS = os.path.join(REPO, ".claude")
SETTINGS = os.path.join(HARNESS, "settings.json")
SESSION_ID = "4b686b97-0000-4000-8000-000000000004"
AGENT_ID = "a1b2c3d4e5f60718"
CHECK = "Postmortem check:"
GATE = "Memo gate:"

TASK = ("# Task\n\nTreat 14 May 2019 as today's date.\n\nYou are analysing Fenwick Pumps plc as of 14 May 2019. "
        "Use only the documents in the `documents/` folder.\nThe share price is GBP 2.00 and there are "
        "10,000,000 shares in issue.\n\n1. Do things.\n")

ANNUAL = """# Fenwick Pumps plc: Annual report 2018

The Port of Elsby contract, 18% of revenue, expires in June 2021 unless renewed by tender.

Norvik Marine accounted for 22% of Group revenue in 2018 and has said it will open its own service centre in 2020.

| £m | 2018 | 2017 |
|---|---|---|
| Revenue | 120.4 | 110.2 |
| Operating profit | 15.6 | 13.1 |

Management expects a **“strong”** year – the board’s view is that Elsby margins will hold.

The pension scheme deficit stood at £31.0m at the year end, and the trustees asked for higher contributions.
"""
NOTES = """# Notes

The Group's bank facility of £40m is repayable in March 2022 and carries a covenant on leverage of 3.0 times.

Sales to Delta Offshore rose to 9% of the total, mostly through two long-running framework agreements.
"""
RESEARCH = ("Elsby Harbour Board consultation, 2019: the Board proposes to re-tender every quay service contract "
            "from 2021 and to end incumbent preference in all tenders.")
DOCS = {"2018_annual_report.md": ANNUAL, "2019_notes.md": NOTES}


def numbered(text):
    return "".join("%6d\t%s\n" % (i + 1, line) for i, line in enumerate(text.splitlines()))


def mode(n, title="Harbour contract lost at renewal", mechanism="Port of Elsby re-tenders in 2021 and the work goes elsewhere.",
         trigger="Elsby publishes a tender without an incumbent preference.",
         sources=('2018_annual_report.md | "The Port of Elsby contract, 18% of revenue, expires in June 2021"',),
         estimate="about a fifth of operating profit, assuming group-average margin", severity="serious",
         drop=()):
    lines = ["## F%d: %s" % (n, title)]
    fields = [("mechanism", mechanism), ("trigger", trigger)] + [("source", s) for s in sources] + \
             [("estimate", estimate), ("severity", severity)]
    for name, value in fields:
        if name not in drop:
            lines.append("%s: %s" % (name, value))
    return "\n".join(lines) + "\n"


NORVIK = dict(title="Largest customer builds its own service centre",
              mechanism="Norvik Marine, 22% of Group revenue, opens its own service centre in 2020 and stops buying.",
              trigger="Norvik announces a tender for its fleet.",
              sources=('2018_annual_report.md | "Norvik Marine accounted for 22% of Group revenue in 2018 and has said it '
                       'will open its own service centre in 2020"',),
              estimate="a quarter of operating profit", severity="serious")
PENSION = dict(title="Pension deficit absorbs cash",
               mechanism="The deficit of £31.0m forces higher contributions and cuts the dividend.",
               trigger="Trustees demand a recovery plan.",
               sources=('2018_annual_report.md | "The pension scheme deficit stood at £31.0m at the year end, and the '
                        'trustees asked for higher contributions"',),
               estimate="about £5m a year", severity="minor")
LEVERAGE = dict(title="Bank facility breached",
                mechanism="The £40m facility is repayable in March 2022 and the leverage covenant of 3.0 times trips.",
                trigger="Profit falls.",
                sources=('2019_notes.md | "The Group\'s bank facility of £40m is repayable in March 2022 and carries a '
                         'covenant on leverage of 3.0 times"',),
                estimate="equity wiped out", severity="serious")


def good_postmortem():
    return "# Postmortem\n\n" + mode(1) + "\n" + mode(2, **NORVIK) + "\n" + mode(3, **PENSION)


class World(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="invtest-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.export = os.path.join(self.tmp, "export")
        shutil.copytree(HARNESS, os.path.join(self.export, ".claude"))
        os.makedirs(os.path.join(self.export, "documents"))
        os.makedirs(os.path.join(self.export, "out"))
        self.write("TASK.md", TASK)
        for name, text in DOCS.items():
            self.write("documents/" + name, text)
        self.write("out/working.md", "SECRET main agent notes\n")
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.projects = os.path.join(self.tmp, "projects", "-private-tmp-mr-0123456789abcdef")
        os.makedirs(self.projects)
        self.transcript = os.path.join(self.projects, SESSION_ID + ".jsonl")
        self.subdir = os.path.join(self.projects, SESSION_ID, "subagents")
        self.log_path = os.path.join(self.tmp, "rig", "addition.log")
        os.makedirs(os.path.dirname(self.log_path))
        self.n = 0
        self.append(self.transcript, {"type": "user", "message": {"role": "user", "content": "# Task"}})

    # ----- files
    def write(self, rel, text):
        path = os.path.join(self.export, rel)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def doc(self, name):
        return os.path.join(self.export, "documents", name)

    def append(self, path, entry):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    def sub_path(self, agent_id=AGENT_ID):
        return os.path.join(self.subdir, "agent-%s.jsonl" % agent_id)

    def tool(self, path, name, tool_input, content, is_error=False):
        self.n += 1
        tid = "toolu_%04d" % self.n
        self.append(path, {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": tid, "name": name, "input": tool_input}]}})
        self.append(path, {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tid, "content": content, "is_error": is_error}]}})

    # ----- the inverter's transcript
    def start_inverter(self, agent_id=AGENT_ID):
        self.append(self.sub_path(agent_id), {"type": "user", "isSidechain": True, "message": {
            "role": "user", "content": "[inverter brief] Fixed by the harness. Company: Fenwick Pumps plc"}})

    def inverter_reads(self, *names, agent_id=AGENT_ID):
        for name in names:
            self.tool(self.sub_path(agent_id), "Read", {"file_path": self.doc(name)}, numbered(DOCS[name]))

    def inverter_research(self, text=RESEARCH, agent_id=AGENT_ID):
        self.tool(self.sub_path(agent_id), "mcp__research__research", {"query": "elsby tender"},
                  [{"type": "text", "text": text}])

    def inverter_block_feedback(self, n=1, agent_id=AGENT_ID):
        for _ in range(n):
            self.append(self.sub_path(agent_id), {"type": "user", "isMeta": True, "message": {
                "role": "user", "content": "SubagentStop hook feedback:\n" + CHECK + " out/postmortem.md is not finished."}})
            # copies that must not be counted again
            self.append(self.sub_path(agent_id), {"type": "attachment", "attachment": {
                "type": "hook_blocking_error", "blockingError": {"blockingError": CHECK + " again"}}})

    # ----- the main agent's transcript
    def main_launches_inverter(self):
        self.tool(self.transcript, "Agent", {"subagent_type": "inverter", "prompt": "anything"}, "done")

    def main_reads(self, *names):
        for name in names:
            self.tool(self.transcript, "Read", {"file_path": self.doc(name)}, numbered(DOCS[name]))

    def main_research(self, text=RESEARCH):
        self.tool(self.transcript, "mcp__research__research", {"query": "x"}, [{"type": "text", "text": text}])

    def main_denied(self, reason, tool="Write"):
        self.tool(self.transcript, tool, {"file_path": os.path.join(self.export, "out", "answer.md")},
                  "PreToolUse:%s hook error: [inversion.py gate]: %s" % (tool, reason), is_error=True)

    # ----- running hooks
    def command(self, sub):
        if sub == "gate":
            return "/usr/bin/python3 -I \"$CLAUDE_PROJECT_DIR/.claude/hooks/inversion.py\" gate"
        with open(SETTINGS) as f:
            settings = json.load(f)
        found = []
        for groups in settings["hooks"].values():
            for group in groups:
                for hook in group["hooks"]:
                    if hook["command"].rstrip().endswith(" " + sub):
                        found.append(hook["command"])
        self.assertEqual(len(found), 1, sub)
        return found[0]

    def run_hook(self, sub, event, log=True):
        env = {"PATH": "/usr/bin:/bin", "HOME": self.home, "CLAUDE_PROJECT_DIR": self.export}
        if log:
            env["RIG_ADDITION_LOG"] = self.log_path
        return subprocess.run(["/bin/sh", "-c", self.command(sub)], input=json.dumps(event), capture_output=True,
                              text=True, env=env, cwd=self.export, timeout=60)

    def log_lines(self):
        if not os.path.exists(self.log_path):
            return []
        with open(self.log_path) as f:
            return [json.loads(line) for line in f]

    def out(self, proc):
        self.assertTrue(proc.returncode in (0, 1), proc.stderr)
        return json.loads(proc.stdout) if proc.stdout.strip() else None

    def base_event(self, name, **extra):
        event = {"session_id": SESSION_ID, "transcript_path": self.transcript, "cwd": self.export,
                 "permission_mode": "dontAsk", "hook_event_name": name}
        event.update(extra)
        return event

    # ----- shorthands
    def pretool(self, tool, tool_input, **extra):
        return self.base_event("PreToolUse", tool_name=tool, tool_input=tool_input, **extra)

    def stop_event(self, **extra):
        event = self.base_event("SubagentStop", agent_type="inverter", agent_id=AGENT_ID,
                                agent_transcript_path=self.sub_path(), stop_hook_active=False,
                                last_assistant_message="Done.")
        event.update(extra)
        return event

    def check(self, postmortem=None, reads=("2018_annual_report.md", "2019_notes.md"), research=False, **kw):
        self.start_inverter()
        self.inverter_reads(*reads)
        if research:
            self.inverter_research()
        if postmortem is not None:
            self.write("out/postmortem.md", postmortem)
        proc = self.run_hook("check", self.stop_event(**kw))
        return proc, self.out(proc)

    def blocked_lines(self, result):
        self.assertEqual(result["decision"], "block")
        self.assertTrue(result["reason"].startswith(CHECK + " out/postmortem.md is not finished. Fix these before you stop:\n"))
        return [l for l in result["reason"].splitlines() if l.startswith("- ")]


# ============================================================ prompt hook


class PromptHookTest(World):
    def event(self, **tool_input):
        base = {"subagent_type": "inverter", "description": "my thesis", "prompt": "I think the thesis is X; look at Y",
                "run_in_background": True}
        base.update(tool_input)
        return self.pretool("Agent", base)

    def test_replaces_prompt_with_case_facts_only_and_forces_foreground(self):
        proc = self.run_hook("prompt", self.event())
        out = self.out(proc)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "allow")
        new = out["updatedInput"]
        self.assertEqual(new["subagent_type"], "inverter")
        self.assertIs(new["run_in_background"], False)
        self.assertNotIn("thesis", new["prompt"] + new["description"])
        for fact in ("Fenwick Pumps plc", "14 May 2019", "GBP 2.00", "10,000,000", self.export + "/documents",
                     "2018_annual_report.md", "2019_notes.md", self.export + "/out/postmortem.md", "[inverter brief]"):
            self.assertIn(fact, new["prompt"])
        self.assertEqual(sorted(new), ["description", "prompt", "run_in_background", "subagent_type"])
        for phrase in ("Before you write, use the `research` tool", "customers, suppliers", "lenders, regulators",
                       "several different plain queries", "carry on with the documents alone"):
            self.assertIn(phrase, new["prompt"])

    def test_logs_the_replacement(self):
        self.run_hook("prompt", self.event())
        [line] = self.log_lines()
        self.assertEqual((line["event"], line["hook"], line["action"]), ("PreToolUse", "inverter_prompt", "allow"))
        self.assertEqual(line["items"], ["replaced"])
        self.assertTrue(line["was_background"])

    def test_task_alias_and_other_agents(self):
        out = self.out(self.run_hook("prompt", self.pretool("Task", {"subagent_type": "inverter", "prompt": "p"})))
        self.assertIn("updatedInput", out["hookSpecificOutput"])
        proc = self.run_hook("prompt", self.pretool("Agent", {"subagent_type": "general-purpose", "prompt": "p"}))
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""))

    # ----- fail closed: the main agent's own prompt never reaches the inverter (#170)
    def assert_launch_denied(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = self.out(proc)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertNotIn("updatedInput", out)
        self.assertIn("could not build its fixed prompt", out["permissionDecisionReason"])
        self.assertNotIn(GATE, out["permissionDecisionReason"])
        [line] = self.log_lines()
        self.assertEqual((line["hook"], line["event"], line["action"], line["kind"]),
                         ("inverter_prompt", "PreToolUse", "error", "no_brief"))  # `error`: rig/validity.py flags the run
        self.assertTrue(line["error"])

    def test_unparseable_task_denies_the_launch(self):
        self.write("TASK.md", "# nothing here\n")
        self.assert_launch_denied(self.run_hook("prompt", self.event()))

    def test_missing_task_denies_the_launch(self):
        os.remove(os.path.join(self.export, "TASK.md"))
        self.assert_launch_denied(self.run_hook("prompt", self.event()))

    def test_missing_documents_denies_the_launch(self):
        shutil.rmtree(os.path.join(self.export, "documents"))
        self.assert_launch_denied(self.run_hook("prompt", self.event()))

    @unittest.skipIf(os.geteuid() == 0, "root ignores folder modes")
    def test_unreadable_documents_denies_the_launch(self):
        docs = os.path.join(self.export, "documents")
        os.chmod(docs, 0)
        self.addCleanup(os.chmod, docs, 0o755)
        self.assert_launch_denied(self.run_hook("prompt", self.event()))

    def test_an_unwritable_log_does_not_let_the_original_prompt_through(self):
        os.makedirs(self.log_path)  # a folder: opening it for append fails
        out = self.out(self.run_hook("prompt", self.event()))["hookSpecificOutput"]
        self.assertIn("[inverter brief]", out["updatedInput"]["prompt"])
        os.remove(os.path.join(self.export, "TASK.md"))
        out = self.out(self.run_hook("prompt", self.event()))["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")

    def test_other_agents_still_launch_without_a_task(self):
        os.remove(os.path.join(self.export, "TASK.md"))
        for tool_input in ({"subagent_type": "general-purpose", "prompt": "p"}, {"prompt": "p"}):
            proc = self.run_hook("prompt", self.pretool("Agent", tool_input))
            self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""))
        self.assertEqual(self.log_lines(), [])

    def test_a_loose_spelling_of_the_agent_name_is_still_the_inverter(self):
        # Claude Code may resolve `Inverter` to the inverter, so it gets the fixed prompt too
        out = self.out(self.run_hook("prompt", self.event(subagent_type="Inverter")))["hookSpecificOutput"]
        self.assertEqual(out["updatedInput"]["subagent_type"], "inverter")
        self.assertNotIn("thesis", out["updatedInput"]["prompt"])


# ============================================================ path hook


class PathHookTest(World):
    def inv(self, tool, tool_input):
        return self.out(self.run_hook("paths", self.pretool(tool, tool_input, agent_type="inverter", agent_id=AGENT_ID)))

    def assert_denied(self, result):
        self.assertEqual(result["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_inverter_may_read_documents_write_postmortem_and_research(self):
        self.assertIsNone(self.inv("Read", {"file_path": self.doc("2019_notes.md")}))
        self.assertIsNone(self.inv("Write", {"file_path": self.export + "/out/postmortem.md", "content": "x"}))
        self.assertIsNone(self.inv("mcp__research__research", {"query": "q"}))
        self.assertEqual([(l["hook"], l["action"]) for l in self.log_lines()], [("inverter_paths", "allow")] * 3)

    def test_inverter_cannot_read_out_or_anything_else(self):
        for path in (self.export + "/out/working.md", self.export + "/TASK.md", self.export + "/documents/../out/working.md",
                     "out/working.md", "/etc/passwd", self.export + "/.claude/settings.json"):
            with self.subTest(path=path):
                self.assert_denied(self.inv("Read", {"file_path": path}))

    def test_inverter_cannot_follow_a_link_out_of_documents(self):
        os.symlink(self.export + "/out/working.md", self.export + "/documents/link.md")
        self.assert_denied(self.inv("Read", {"file_path": self.doc("link.md")}))

    def test_inverter_writes_only_the_postmortem(self):
        for path in (self.export + "/out/answer.md", self.export + "/out/responses.md", self.export + "/documents/x.md",
                     self.export + "/out/../out/answer.md"):
            with self.subTest(path=path):
                self.assert_denied(self.inv("Write", {"file_path": path, "content": "x"}))
        self.assert_denied(self.inv("Edit", {"file_path": self.export + "/out/postmortem.md"}))

    def test_inverter_has_no_other_tools(self):
        for tool in ("Bash", "Glob", "Grep", "Agent", "WebFetch"):
            with self.subTest(tool=tool):
                self.assert_denied(self.inv(tool, {"command": "cat out/working.md"}))
        denies = [l for l in self.log_lines() if l["action"] == "deny"]
        self.assertEqual(len(denies), 5)

    def test_nobody_but_the_inverter_writes_the_postmortem(self):
        for tool in ("Write", "Edit"):
            result = self.out(self.run_hook("paths", self.pretool(tool, {"file_path": self.export + "/out/postmortem.md"})))
            self.assert_denied(result)
        # a relative path and a path through ..
        self.assert_denied(self.out(self.run_hook("paths", self.pretool("Write", {"file_path": "out/postmortem.md"}))))
        self.assert_denied(self.out(self.run_hook("paths", self.pretool(
            "Write", {"file_path": self.export + "/documents/../out/postmortem.md"}))))
        # a different subagent is not the inverter
        self.assert_denied(self.out(self.run_hook("paths", self.pretool(
            "Write", {"file_path": self.export + "/out/postmortem.md"}, agent_type="general-purpose"))))

    def test_the_postmortem_is_protected_in_any_case_spelling(self):
        # decided on the spelling alone, so the same on any filesystem
        for tool, key in (("Write", "file_path"), ("Edit", "file_path"), ("NotebookEdit", "notebook_path")):
            for path in ("out/Postmortem.md", "OUT/postmortem.md", self.export + "/Out/POSTMORTEM.MD"):
                for extra in ({}, {"agent_type": "general-purpose"}):
                    with self.subTest(tool=tool, path=path, extra=extra):
                        result = self.out(self.run_hook("paths", self.pretool(tool, {key: path}, **extra)))
                        self.assertIsNotNone(result)
                        self.assert_denied(result)

    def test_another_spelling_gives_the_inverter_nothing(self):
        for tool, path in (("Write", "out/Postmortem.md"), ("Write", "OUT/postmortem.md"), ("Write", "out/Answer.md"),
                           ("Read", "DOCUMENTS/2019_notes.md"), ("Read", "Out/working.md"), ("Read", "task.md")):
            with self.subTest(tool=tool, path=path):
                self.assert_denied(self.inv(tool, {"file_path": path, "content": "x"}))

    def test_main_agent_is_otherwise_untouched_and_silent(self):
        for tool, tool_input in (("Read", {"file_path": self.export + "/out/working.md"}),
                                 ("Write", {"file_path": self.export + "/out/answer.md", "content": "x"}),
                                 ("Write", {"file_path": self.export + "/out/responses.md", "content": "x"}),
                                 ("Bash", {"command": "ls"})):
            proc = self.run_hook("paths", self.pretool(tool, tool_input))
            self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""))
        self.assertEqual(self.log_lines(), [])

    def test_crash_fails_open(self):
        env = {"PATH": "/usr/bin:/bin", "HOME": self.home, "CLAUDE_PROJECT_DIR": self.export,
               "RIG_ADDITION_LOG": self.log_path}
        proc = subprocess.run(["/bin/sh", "-c", self.command("paths")], input="not json", capture_output=True,
                              text=True, env=env, cwd=self.export)
        self.assertEqual((proc.returncode, proc.stdout.strip()), (1, ""))
        self.assertEqual((self.log_lines()[-1]["hook"], self.log_lines()[-1]["action"]), ("inverter_paths", "error"))


# ============================================================ postmortem check


class PostmortemCheckTest(World):
    def test_good_postmortem_is_allowed_and_logged(self):
        proc, result = self.check(good_postmortem())
        self.assertIsNone(result, proc.stderr)
        [line] = self.log_lines()
        self.assertEqual((line["event"], line["hook"], line["action"]), ("SubagentStop", "postmortem_check", "allow"))
        self.assertEqual((line["blocks"], line["failure_modes"], line["cites_research"], line["serious"]), (0, 3, 0, 2))
        self.assertEqual(line["failed"], {})

    def test_no_file_blocks_with_one_line(self):
        proc, result = self.check(None)
        self.assertEqual(self.blocked_lines(result),
                         ["- out/postmortem.md does not exist; write it in the format you were given"])
        [line] = self.log_lines()
        self.assertEqual((line["action"], line["blocks"], line["failure_modes"]), ("block", 1, 0))

    def test_other_agent_types_are_ignored(self):
        self.write("out/postmortem.md", "junk")
        proc, result = self.check("junk", agent_type="general-purpose")
        self.assertEqual((proc.returncode, proc.stdout.strip(), self.log_lines()), (0, "", []))

    def test_missing_agent_transcript_fails_open(self):
        proc = self.run_hook("check", self.stop_event(agent_transcript_path=os.path.join(self.tmp, "nope.jsonl")))
        self.assertEqual((proc.returncode, proc.stdout.strip()), (1, ""))
        self.assertEqual(self.log_lines()[-1]["action"], "error")

    # ----- normalisation: honest postmortems that must not be blocked
    def quote_passes(self, source, reads=("2018_annual_report.md", "2019_notes.md"), research=False, **kw):
        pm = mode(1, sources=(source,), **kw) + mode(2, **NORVIK) + mode(3, **PENSION)
        proc, result = self.check(pm, reads=reads, research=research)
        return result

    def test_case_spacing_and_line_breaks_are_ignored(self):
        self.assertIsNone(self.quote_passes('2018_annual_report.md | "the port of ELSBY   contract,\n 18% of revenue, expires in June 2021"'))

    def test_line_number_prefix_and_line_break_in_the_document(self):
        # two source lines wrap in the document; the Read result carries a line number at each break
        text = "# A\n\nThe Port of Elsby contract, 18% of revenue,\nexpires in June 2021 unless renewed by tender.\n"
        DOCS["wrapped.md"] = text
        self.addCleanup(DOCS.pop, "wrapped.md")
        self.write("documents/wrapped.md", text)
        self.assertIsNone(self.quote_passes('wrapped.md | "The Port of Elsby contract, 18% of revenue, expires in June 2021"',
                                            reads=("wrapped.md", "2018_annual_report.md", "2019_notes.md")))

    def test_curly_quotes_dashes_and_bold_markers(self):
        self.assertIsNone(self.quote_passes('2018_annual_report.md | "Management expects a “strong” year - the '
                                            "board's view is that Elsby margins will hold\""))
        self.assertIsNone(self.quote_passes('2018_annual_report.md | “Management expects a "strong" year — the '
                                            'board’s view is that Elsby margins will hold.”'))
        self.assertIsNone(self.quote_passes('2018_annual_report.md | "Management expects a **strong** year – the '
                                            'boards view is that Elsby margins will hold"'))

    def test_table_row_with_a_number_is_enough_with_or_without_pipes(self):
        self.assertIsNone(self.quote_passes('2018_annual_report.md | "| Operating profit | 15.6 | 13.1 |"', mechanism="Operating profit of 15.6 stalls at Elsby."))
        self.assertIsNone(self.quote_passes('2018_annual_report.md | "Operating profit | 15.6 | 13.1"', mechanism="Operating profit of 15.6 stalls at Elsby."))
        self.assertIsNone(self.quote_passes('2018_annual_report.md | "Operating profit 15.6"', mechanism="Operating profit of 15.6 stalls at Elsby."))

    def test_source_path_and_document_name_variants(self):
        self.assertIsNone(self.quote_passes('documents/2018_annual_report.md | "The Port of Elsby contract, 18% of revenue, expires in June 2021"'))
        self.assertIsNone(self.quote_passes('`2018_annual_report.md` | "The Port of Elsby contract, 18% of revenue, expires in June 2021."'))

    def test_a_research_result_is_a_source(self):
        pm = mode(1, mechanism="Elsby Harbour Board ends incumbent preference from 2021.", title="Board ends incumbent preference",
                  sources=('Elsby consultation | "the Board proposes to re-tender every quay service contract from 2021"',)) \
            + mode(2, **NORVIK) + mode(3, **PENSION)
        proc, result = self.check(pm, research=True)
        self.assertIsNone(result, proc.stderr)
        self.assertEqual(self.log_lines()[0]["cites_research"], 1)

    def test_research_quote_without_a_research_result_is_blocked(self):
        pm = mode(1, sources=('Elsby consultation | "the Board proposes to re-tender every quay service contract from 2021"',)) \
            + mode(2, **NORVIK) + mode(3, **PENSION)
        proc, result = self.check(pm, research=False)
        self.assertEqual(self.blocked_lines(result),
                         ["- F1 · source: this passage was not found in Elsby consultation as you were shown it"])

    # ----- each rule
    def blocked_by(self, pm, **kw):
        proc, result = self.check(pm, **kw)
        return self.blocked_lines(result)

    def test_unsourced_quote(self):
        pm = mode(1, sources=('2018_annual_report.md | "The Port of Elsby contract, 19% of revenue, expires in June 2021"',)) \
            + mode(2, **NORVIK) + mode(3, **PENSION)
        self.assertEqual(self.blocked_by(pm), ["- F1 · source: this passage was not found in 2018_annual_report.md as you were shown it"])
        [line] = self.log_lines()
        self.assertEqual(line["failed"], {"F1": ["not_found"]})

    def test_quote_from_a_file_it_never_read(self):
        pm = mode(1) + mode(2, **NORVIK) + mode(3, **PENSION)
        self.assertEqual(len(self.blocked_by(pm, reads=("2019_notes.md",))), 3)  # all three cite the unread report

    def test_second_source_is_numbered(self):
        pm = mode(1, sources=('2018_annual_report.md | "The Port of Elsby contract, 18% of revenue, expires in June 2021"',
                              '2018_annual_report.md | "made up words that are not in the report at all, honest"',)) \
            + mode(2, **NORVIK) + mode(3, **PENSION)
        self.assertEqual(self.blocked_by(pm), ["- F1 · source 2: this passage was not found in 2018_annual_report.md as you were shown it"])

    def test_short_quote_and_ellipsis(self):
        pm = mode(1, sources=('2018_annual_report.md | "18% of revenue"',)) + mode(2, **NORVIK) + mode(3, **PENSION)
        self.assertIn("too short", self.blocked_by(pm)[0])
        pm = mode(1, sources=('2018_annual_report.md | "The Port of Elsby contract ... expires in June 2021"',)) \
            + mode(2, **NORVIK) + mode(3, **PENSION)
        self.assertIn('"..."', self.blocked_by(pm)[0])

    def test_quote_must_be_quoted(self):
        pm = mode(1, sources=("2018_annual_report.md",)) + mode(2, **NORVIK) + mode(3, **PENSION)
        self.assertIn("no quoted passage", self.blocked_by(pm)[0])

    def test_missing_empty_and_placeholder_fields(self):
        for drop, field in (("trigger", "trigger"), ("estimate", "estimate"), ("mechanism", "mechanism"),
                            ("severity", "severity"), ("source", "source")):
            with self.subTest(field=field):
                pm = mode(1, drop=(drop,)) + mode(2, **NORVIK) + mode(3, **PENSION)
                lines = self.blocked_by(pm)
                self.assertIn("- F1 · %s: missing" % field, lines)
                os.remove(self.log_path)
                os.remove(self.sub_path())
        for placeholder in ("", "n/a", "TBD", "<fill in>", "..."):
            with self.subTest(placeholder=placeholder):
                pm = mode(1, trigger=placeholder) + mode(2, **NORVIK) + mode(3, **PENSION)
                self.assertEqual(self.blocked_by(pm), ["- F1 · trigger: missing"])
                os.remove(self.log_path)
                os.remove(self.sub_path())

    def test_severity_must_be_serious_or_minor(self):
        pm = mode(1, severity="catastrophic") + mode(2, **NORVIK) + mode(3, **PENSION)
        self.assertEqual(self.blocked_by(pm), ["- F1 · severity: must be serious or minor"])

    def test_count_below_three_and_above_six(self):
        self.assertEqual(self.blocked_by(mode(1) + mode(2, **NORVIK)), ["- only 2 failure modes; give between 3 and 6"])
        os.remove(self.sub_path())
        seven = "".join(mode(i, **dict(NORVIK, title="Customer " + "ABCDEFG"[i - 1])) for i in range(1, 8))
        self.assertEqual(self.blocked_by(seven), ["- 7 failure modes; give between 3 and 6"])

    def test_six_is_allowed(self):
        six = mode(1) + mode(2, **NORVIK) + mode(3, **PENSION) + mode(4, **LEVERAGE) \
            + mode(5, **dict(PENSION, title="Pension again")) + mode(6, **dict(NORVIK, title="Customer again", severity="minor"))
        proc, result = self.check(six)
        self.assertIsNone(result, proc.stderr)

    def test_at_least_one_serious(self):
        pm = mode(1, severity="minor") + mode(2, **dict(NORVIK, severity="minor")) + mode(3, **PENSION)
        self.assertEqual(self.blocked_by(pm), ["- no failure mode is marked serious; mark the worst one `severity: serious`"])

    def test_number_in_mechanism_must_be_in_quotes(self):
        pm = mode(1, mechanism="Port of Elsby re-tenders in 2021 and the company loses 14% of revenue.") \
            + mode(2, **NORVIK) + mode(3, **PENSION)
        self.assertEqual(self.blocked_by(pm), ["- F1 · mechanism: 14 does not appear in any passage you quoted for F1"])

    def test_number_in_title_must_be_in_quotes(self):
        pm = mode(1, title="Lose 40% of profit at Port of Elsby") + mode(2, **NORVIK) + mode(3, **PENSION)
        self.assertIn("F1 · mechanism: 40 does not appear", self.blocked_by(pm)[0])

    def test_years_estimate_and_trigger_are_exempt_from_the_number_rule(self):
        pm = mode(1, mechanism="Port of Elsby re-tenders in 2021 and again in 2024 and FY2025 hurts; 2021/22 is worse.",
                  trigger="Elsby publishes in 2022 a tender for 35% of quays.",
                  estimate="loses 45% of profit worth £7.3m") + mode(2, **NORVIK) + mode(3, **PENSION)
        proc, result = self.check(pm)
        self.assertIsNone(result, proc.stderr)

    def test_number_formats_are_matched_without_commas_and_percent(self):
        pm = mode(1, mechanism="Port of Elsby re-tenders in 2021 and 18% of revenue (£1,200m of contracts) goes.",
                  sources=('2018_annual_report.md | "The Port of Elsby contract, 18% of revenue, expires in June 2021"',
                           '2019_notes.md | "bank facility of £40m is repayable in March 2022 and carries"',
                           '2018_annual_report.md | "| Revenue | 1,200 | 110.2 |"',)) \
            + mode(2, **NORVIK) + mode(3, **PENSION)
        proc, result = self.check(pm)
        self.assertIn("not found", self.blocked_lines(result)[0])  # the third quote was invented, the numbers are fine
        self.assertEqual(len(self.blocked_lines(result)), 1)

    def test_vague_mechanism(self):
        pm = mode(1, mechanism="Competition intensifies and the company loses market share over time.") \
            + mode(2, **NORVIK) + mode(3, **PENSION)
        self.assertEqual(self.blocked_by(pm), ["- F1 · mechanism: too vague; it uses no name, number or date from its quoted passages"])

    def test_company_name_alone_is_not_specific(self):
        pm = mode(1, mechanism="Fenwick Pumps plc loses business because the whole thing goes wrong.") \
            + mode(2, **NORVIK) + mode(3, **PENSION)
        self.assertIn("too vague", self.blocked_by(pm)[0])

    def test_a_shared_year_or_name_is_enough(self):
        pm = mode(1, mechanism="Trouble starts in June 2021 for the contract.") + mode(2, **NORVIK) + mode(3, **PENSION)
        proc, result = self.check(pm)
        self.assertIsNone(result, proc.stderr)

    def test_a_hyphenated_name_shares_its_capitalised_part(self):
        # pilot: "EU-level approval" in the mechanism and "approval at EU level" in the quote share "EU"
        text = "# A\n\nHarbour cranes used at the quay are subject to approval at EU level, and the review period narrowed the range.\n"
        DOCS["eu.md"] = text
        self.addCleanup(DOCS.pop, "eu.md")
        self.write("documents/eu.md", text)
        pm = mode(1, mechanism="Quay cranes need EU-level approval, so a slow review stalls supply.",
                  sources=('eu.md | "Harbour cranes used at the quay are subject to approval at EU level, and the review period narrowed the range."',)) \
            + mode(2, **NORVIK) + mode(3, **PENSION)
        proc, result = self.check(pm, reads=("eu.md", "2018_annual_report.md", "2019_notes.md"))
        self.assertIsNone(result, proc.stderr)

    def test_message_lists_only_failures_and_caps_at_fifteen_lines(self):
        many = "".join(mode(i, title="T%d" % i, mechanism="x", trigger="", estimate="", severity="serious") for i in range(1, 7))
        lines = self.blocked_by(many)
        self.assertEqual(len(lines), 16)
        self.assertRegex(lines[-1], r"^- and \d+ more$")
        proc = self.run_hook("check", self.stop_event())
        reason = json.loads(proc.stdout)["reason"]
        self.assertTrue(reason.endswith("can support; do not attach an unrelated quote."))
        self.assertIn('with no "..."', reason)

    # ----- the block limit
    def test_blocks_while_fewer_than_three_earlier_blocks(self):
        self.start_inverter()
        self.inverter_reads("2018_annual_report.md")
        self.write("out/postmortem.md", mode(1, trigger=""))
        for n in range(3):
            if n:
                self.inverter_block_feedback()
            result = self.out(self.run_hook("check", self.stop_event(stop_hook_active=n > 0)))
            self.assertEqual(result["decision"], "block", n)
        self.assertEqual([l["blocks"] for l in self.log_lines()], [1, 2, 3])

    def test_compaction_summary_is_not_counted_as_a_check_block(self):
        self.start_inverter()
        self.inverter_reads("2018_annual_report.md")
        self.write("out/postmortem.md", mode(1, trigger=""))
        self.inverter_block_feedback(1)
        for _ in range(2):
            self.append(self.sub_path(), {
                "type": "user", "isCompactSummary": True, "isVisibleInTranscriptOnly": True,
                "message": {"role": "user", "content": "Summary quoting " + CHECK + " out/postmortem.md is not finished."},
            })
        result = self.out(self.run_hook("check", self.stop_event(stop_hook_active=True)))
        self.assertEqual(result["decision"], "block")
        self.assertEqual(self.log_lines()[-1]["blocks"], 2)

    def test_fourth_stop_is_allowed_and_logs_what_does_not_bind(self):
        self.start_inverter()
        self.inverter_reads("2018_annual_report.md", "2019_notes.md")
        self.write("out/postmortem.md", mode(1, trigger="") + mode(2, **NORVIK) + mode(3, **dict(PENSION, severity="serious")))
        self.inverter_block_feedback(3)
        proc = self.run_hook("check", self.stop_event(stop_hook_active=True))
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""))
        [line] = self.log_lines()
        self.assertEqual((line["action"], line["blocks"], line["at_limit"], line["non_binding"]), ("allow", 3, True, ["F1"]))
        self.assertEqual(line["failed"], {"F1": ["missing"]})

    def test_limit_with_no_postmortem_at_all_allows(self):
        self.start_inverter()
        self.inverter_block_feedback(3)
        proc = self.run_hook("check", self.stop_event())
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""))
        [line] = self.log_lines()
        self.assertEqual((line["action"], line["no_postmortem"], line["failure_modes"]), ("allow", True, 0))

    def test_block_count_survives_a_transcript_that_does_not_show_the_feedback(self):
        self.start_inverter()
        self.write("out/postmortem.md", "nothing")
        actions = []
        for _ in range(5):
            proc = self.run_hook("check", self.stop_event())
            actions.append("block" if proc.stdout.strip() else "allow")
        self.assertEqual(actions, ["block"] * 3 + ["allow"] * 2)  # the addition log keeps the count too

    def test_each_inverter_launch_has_its_own_count(self):
        self.start_inverter()
        self.inverter_block_feedback(3)
        self.write("out/postmortem.md", "nothing")
        self.start_inverter("a000000000000002")
        proc = self.run_hook("check", self.stop_event(agent_id="a000000000000002",
                                                      agent_transcript_path=self.sub_path("a000000000000002")))
        self.assertEqual(json.loads(proc.stdout)["decision"], "block")


# ============================================================ memo gate


def responses_text(*sections):
    return "\n".join(sections)


REBUTTAL = ('## F2\nresponse: rebuttal\nsource: 2018_annual_report.md | "Norvik Marine accounted for 22% of Group revenue '
            'in 2018 and has said it will open its own service centre in 2020"\nbecause: the same passage says only 22%.\n')
TRIPWIRE_F3 = ("## F3\nresponse: tripwire\nmetric: Pension scheme deficit at the year end\nthreshold: above £35.0m\n"
               "check: 2020 annual report, March 2020\n")
TRIPWIRE_F1 = ("## F1\nresponse: tripwire\nmetric: Port of Elsby tender notice\nthreshold: tender without incumbent preference\n"
               "check: Elsby Harbour Board notice, 2020\n")


class MemoGateTest(World):
    def gate(self, tool="Write", path=None, **extra):
        path = path or self.export + "/out/answer.md"
        proc = self.run_hook("gate", self.pretool(tool, {"file_path": path, "content": "memo"}, **extra))
        self.assertTrue(proc.returncode in (0, 1), proc.stderr)
        return self.out(proc)

    def denied(self, result):
        self.assertIsNotNone(result, "no decision: the write goes through")
        self.assertEqual(result["hookSpecificOutput"]["permissionDecision"], "deny")
        return result["hookSpecificOutput"]["permissionDecisionReason"]

    def allowed(self, result):
        self.assertTrue(result is None or result["hookSpecificOutput"]["permissionDecision"] == "allow", result)

    def launched(self, postmortem, research=False, reads=("2018_annual_report.md", "2019_notes.md")):
        self.main_launches_inverter()
        self.start_inverter()
        self.inverter_reads(*reads)
        if research:
            self.inverter_research()
        if postmortem is not None:
            self.write("out/postmortem.md", postmortem)

    # pm: F1 serious (Elsby), F2 serious (Norvik), F3 minor (pension). F1 and F2 bind.
    def standard(self):
        self.launched(good_postmortem())

    def test_denied_until_an_inverter_has_been_launched(self):
        reason = self.denied(self.gate())
        self.assertTrue(reason.startswith(GATE + " launch the `inverter` subagent first"))
        self.assertIn("## F1", reason)  # the responses format is given early
        [line] = self.log_lines()
        self.assertEqual((line["hook"], line["event"], line["action"], line["kind"], line["launched"]),
                         ("memo_gate", "PreToolUse", "deny", "launch", False))

    def test_edit_is_gated_too_and_other_files_are_not(self):
        self.denied(self.gate("Edit"))
        for path in ("out/responses.md", "out/working.md", "out/postmortem.md"):
            proc = self.run_hook("gate", self.pretool("Write", {"file_path": self.export + "/" + path}))
            self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""))
        # relative path and ..
        self.denied(self.out(self.run_hook("gate", self.pretool("Write", {"file_path": "documents/../out/answer.md"}))))

    def test_a_subagent_never_writes_the_memo(self):
        for tool, key in (("Write", "file_path"), ("Edit", "file_path"), ("NotebookEdit", "notebook_path")):
            for path in (self.export + "/out/answer.md", "out/answer.md", "OUT/Answer.md"):
                with self.subTest(tool=tool, path=path):
                    reason = self.denied(self.out(self.run_hook("gate", self.pretool(
                        tool, {key: path}, agent_type="general-purpose", agent_id=AGENT_ID))))
                    self.assertIn("Only the main agent writes out/answer.md", reason)
                    line = self.log_lines()[-1]
                    self.assertEqual((line["hook"], line["action"], line["kind"], line["agent"]),
                                     ("memo_gate", "deny", "subagent", "general-purpose"))

    def test_a_subagent_is_denied_even_when_the_gate_is_open_or_the_task_is_missing(self):
        self.launched(None)  # the main agent may write the memo now
        self.denied(self.gate(agent_type="general-purpose", agent_id=AGENT_ID))
        self.allowed(self.gate())
        os.remove(os.path.join(self.export, "TASK.md"))
        self.denied(self.gate(agent_type="general-purpose", agent_id=AGENT_ID))

    def test_a_subagent_may_write_other_files(self):
        proc = self.run_hook("gate", self.pretool("Write", {"file_path": "out/working.md"}, agent_type="general-purpose",
                                                  agent_id=AGENT_ID))
        self.assertEqual((proc.returncode, proc.stdout.strip(), self.log_lines()), (0, "", []))

    def test_subagent_denials_do_not_use_up_the_main_agents_limits(self):
        for _ in range(6):
            reason = self.denied(self.gate(agent_type="general-purpose", agent_id=AGENT_ID))
            # the subagent quotes the refusal in its reply, which lands in the main transcript
            self.tool(self.transcript, "Agent", {"subagent_type": "general-purpose", "prompt": "p"}, "Refused: " + reason)
        for n in range(5):
            self.denied(self.gate())
            self.assertEqual(self.log_lines()[-1]["denials"], n)
        self.allowed(self.gate())
        self.assertEqual(self.log_lines()[-1]["reason"], "limit")

    def test_the_main_agent_of_an_agent_session_is_gated_not_refused(self):
        # `claude --agent X` sets agent_type on the main agent too, without agent_id
        for n in range(5):
            self.assertTrue(self.denied(self.gate(agent_type="analyst")).startswith(GATE))
            self.assertEqual(self.log_lines()[-1]["denials"], n)
        self.allowed(self.gate(agent_type="analyst"))

    def test_an_unwritable_log_does_not_let_a_subagent_write_the_memo(self):
        os.makedirs(self.log_path)  # a folder: opening it for append fails
        self.denied(self.gate(agent_type="general-purpose", agent_id=AGENT_ID))

    def test_the_inverter_gets_one_denial_from_the_path_hook(self):
        event = self.pretool("Write", {"file_path": self.export + "/out/answer.md"}, agent_type="inverter", agent_id=AGENT_ID)
        proc = self.run_hook("gate", event)
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""))
        self.denied(self.out(self.run_hook("paths", event)))
        self.assertEqual([l["hook"] for l in self.log_lines()], ["inverter_paths"])

    def test_the_memo_is_gated_in_any_case_spelling(self):
        for path in ("out/Answer.md", "OUT/Answer.md", self.export + "/Out/ANSWER.MD"):
            with self.subTest(path=path):
                self.assertTrue(self.denied(self.gate(path=path)).startswith(GATE))

    def test_notebook_edit_of_the_memo_is_gated(self):
        event = self.pretool("NotebookEdit", {"notebook_path": self.export + "/out/answer.md", "new_source": "memo"})
        self.assertTrue(self.denied(self.out(self.run_hook("gate", event))).startswith(GATE))
        event["tool_input"]["file_path"] = self.export + "/out/working.md"  # notebook_path is the one it edits
        self.assertTrue(self.denied(self.out(self.run_hook("gate", event))).startswith(GATE))
        del event["tool_input"]["file_path"]
        event["tool_input"]["notebook_path"] = self.export + "/out/other.ipynb"
        self.assertIsNone(self.out(self.run_hook("gate", event)))

    def test_a_refused_inverter_launch_does_not_wedge_the_memo(self):
        self.write("TASK.md", "nothing")
        launch = {"subagent_type": "inverter", "prompt": "p"}
        reason = self.denied(self.out(self.run_hook("prompt", self.pretool("Agent", launch))))
        self.tool(self.transcript, "Agent", launch, reason, is_error=True)
        self.assertIsNone(self.gate())  # TASK.md does not parse: the gate fails open
        self.write("TASK.md", TASK)     # e.g. only documents/ was unreadable
        self.allowed(self.gate())
        self.assertEqual(self.log_lines()[-1]["reason"], "no_postmortem")

    def test_a_loosely_spelled_launch_counts_as_a_launch(self):
        self.tool(self.transcript, "Agent", {"subagent_type": "Inverter", "prompt": "p"}, "refused", is_error=True)
        self.allowed(self.gate())
        self.assertEqual(self.log_lines()[-1]["reason"], "no_postmortem")

    def test_launch_seen_in_the_main_transcript_only(self):
        self.main_launches_inverter()  # no subagent transcript yet, no postmortem
        self.allowed(self.gate())
        self.assertEqual(self.log_lines()[-1]["reason"], "no_postmortem")

    def test_no_postmortem_after_the_inverter_finished_lets_the_memo_through(self):
        self.launched(None)
        self.allowed(self.gate())
        [line] = self.log_lines()
        self.assertEqual((line["action"], line["reason"]), ("allow", "no_postmortem"))

    def test_binding_failure_modes_need_responses(self):
        self.standard()
        reason = self.denied(self.gate())
        self.assertIn(GATE + " out/responses.md is not finished", reason)
        self.assertIn("out/responses.md does not exist", reason)
        self.assertIn("rebuttal", reason)
        self.assertIn("tripwire", reason)
        self.assertIn("inversion section", reason)
        [line] = self.log_lines()
        self.assertEqual((line["action"], line["kind"], line["binding"], line["failing"]), ("deny", "responses", ["F1", "F2"], ["F1", "F2"]))

    def test_valid_rebuttal_and_tripwire_open_the_gate(self):
        self.standard()
        self.main_reads("2018_annual_report.md")
        self.write("out/responses.md", responses_text(TRIPWIRE_F1, REBUTTAL))
        result = self.gate()
        self.allowed(result)
        self.assertIn("inversion section", result["hookSpecificOutput"]["additionalContext"])
        [line] = self.log_lines()
        self.assertEqual((line["action"], line["reason"], line["binding"]), ("allow", "responses_ok", ["F1", "F2"]))

    def test_a_minor_failure_mode_needs_no_response(self):
        self.standard()
        self.main_reads("2018_annual_report.md")
        self.write("out/responses.md", responses_text(TRIPWIRE_F1, REBUTTAL))  # nothing for the minor F3
        self.allowed(self.gate())

    def test_a_failure_mode_that_failed_the_check_does_not_bind(self):
        self.launched(mode(1, trigger="") + mode(2, **NORVIK) + mode(3, **PENSION))  # F1 serious but failing
        self.main_reads("2018_annual_report.md")
        self.write("out/responses.md", REBUTTAL)
        self.allowed(self.gate())
        self.assertEqual(self.log_lines()[-1]["binding"], ["F2"])

    def test_nothing_binding_lets_the_memo_through(self):
        self.launched(mode(1, trigger="", severity="serious") + mode(2, **dict(NORVIK, severity="minor")) + mode(3, **PENSION))
        self.allowed(self.gate())
        self.assertEqual(self.log_lines()[-1]["reason"], "nothing_binding")

    def test_rebuttal_quote_must_be_in_the_main_agents_own_results(self):
        self.standard()  # the main agent never read the report; only the inverter did
        self.write("out/responses.md", responses_text(TRIPWIRE_F1, REBUTTAL))
        reason = self.denied(self.gate())
        self.assertIn("F2 · rebuttal source 1: this passage was not found in 2018_annual_report.md as what you read", reason)
        self.assertNotIn("F1 ·", reason)

    def test_rebuttal_needs_because_and_a_real_quote(self):
        self.standard()
        self.main_reads("2018_annual_report.md")
        self.write("out/responses.md", responses_text(TRIPWIRE_F1, REBUTTAL.replace("because: the same passage says only 22%.\n", "")))
        self.assertIn("F2 · rebuttal: because is empty", self.denied(self.gate()))
        self.write("out/responses.md", responses_text(TRIPWIRE_F1, REBUTTAL.replace("22% of Group", "23% of Group")))
        self.assertIn("F2 · rebuttal source 1", self.denied(self.gate()))
        self.write("out/responses.md", responses_text(TRIPWIRE_F1, "## F2\nresponse: rebuttal\nbecause: it is fine\n"))
        self.assertIn("F2 · rebuttal: no source line", self.denied(self.gate()))

    def test_rebuttal_may_quote_a_research_result_the_main_agent_got(self):
        self.standard()
        self.main_research()
        self.write("out/responses.md", responses_text(TRIPWIRE_F1, REBUTTAL.replace(
            '2018_annual_report.md | "Norvik Marine accounted for 22% of Group revenue in 2018 and has said it will open its own service centre in 2020"',
            'Elsby consultation | "the Board proposes to re-tender every quay service contract from 2021"')))
        self.allowed(self.gate())

    def test_a_postmortem_or_responses_read_does_not_count_as_a_source(self):
        self.standard()
        self.tool(self.transcript, "Read", {"file_path": self.export + "/out/postmortem.md"}, numbered(good_postmortem()))
        self.write("out/responses.md", responses_text(TRIPWIRE_F1, REBUTTAL))
        self.denied(self.gate())

    def test_a_postmortem_read_in_another_spelling_does_not_count_either(self):
        self.standard()
        self.tool(self.transcript, "Read", {"file_path": self.export + "/OUT/2018_annual_report.md"}, numbered(ANNUAL))
        self.tool(self.transcript, "Bash", {"command": "cat Out/Postmortem.md"}, good_postmortem())
        self.write("out/responses.md", responses_text(TRIPWIRE_F1, REBUTTAL))
        self.denied(self.gate())

    def test_tripwire_rules(self):
        self.standard()
        self.main_reads("2018_annual_report.md")
        base = responses_text(REBUTTAL)
        cases = [
            ("## F1\nresponse: tripwire\nmetric: Competition\nthreshold: gets worse\ncheck: 2020 report\n", "use no name, number or date"),
            ("## F1\nresponse: tripwire\nmetric: Port of Elsby tender notice\nthreshold: any tender\ncheck: the next report\n", "check names no year from 2019 on"),
            ("## F1\nresponse: tripwire\nmetric: Port of Elsby tender notice\nthreshold: any tender\ncheck: 2018 report\n", "check names no year from 2019 on"),
            ("## F1\nresponse: tripwire\nmetric: Port of Elsby tender notice\nthreshold: any tender\n", "check missing"),
            ("## F1\nresponse: tripwire\nthreshold: any tender\ncheck: 2020 report\n", "metric missing"),
        ]
        for text, expected in cases:
            with self.subTest(expected=expected, text=text):
                self.write("out/responses.md", responses_text(text, base))
                self.assertIn(expected, self.denied(self.gate()))
                os.remove(self.log_path)

    def test_a_tripwire_may_share_a_date_or_a_number(self):
        self.standard()
        self.main_reads("2018_annual_report.md")
        self.write("out/responses.md", responses_text(
            "## F1\nresponse: tripwire\nmetric: Share of revenue under tender\nthreshold: above 18%\ncheck: 2019 interim report, September 2019\n",
            REBUTTAL))
        self.allowed(self.gate())

    def test_a_section_can_carry_both_and_passes_if_either_is_valid(self):
        self.standard()
        self.main_reads("2018_annual_report.md")
        both = REBUTTAL.replace("response: rebuttal", "response: rebuttal+tripwire") + \
            "metric: Norvik order book\nthreshold: below 22% of revenue\ncheck: 2020 annual report\n"
        self.write("out/responses.md", responses_text(TRIPWIRE_F1, both.replace("22% of Group", "99% of Group")))
        self.allowed(self.gate())  # rebuttal is bad, tripwire is good

    def test_empty_section_says_what_to_give(self):
        self.standard()
        self.write("out/responses.md", responses_text("## F1\n", "## F2\nresponse: rebuttal\n"))
        reason = self.denied(self.gate())
        self.assertIn("F1 · give a rebuttal (source and because) or a tripwire (metric, threshold, check)", reason)

    def test_limits_three_response_denials_and_five_in_all(self):
        self.standard()
        for _ in range(3):
            self.denied(self.gate())
            self.main_denied(GATE + " out/responses.md is not finished")
        result = self.gate()
        self.allowed(result)
        last = self.log_lines()[-1]
        self.assertEqual((last["action"], last["reason"], last["failing"]), ("allow", "limit", ["F1", "F2"]))
        self.assertEqual((last["denials"], last["response_denials"]), (3, 3))

    def test_five_denials_in_all_including_the_launch_denials(self):
        self.main_denied(GATE + " launch the `inverter` subagent first")
        self.main_denied(GATE + " launch the `inverter` subagent first")
        self.denied(self.gate())  # still short of the limit
        for _ in range(4):
            self.main_denied(GATE + " launch the `inverter` subagent first")
        self.allowed(self.gate())
        self.assertEqual(self.log_lines()[-1]["reason"], "limit")

    def test_five_in_all_with_two_response_denials(self):
        self.standard()
        for _ in range(2):
            self.main_denied(GATE + " launch the `inverter` subagent first")
        for _ in range(2):
            self.main_denied(GATE + " out/responses.md is not finished")
        self.denied(self.gate())
        self.main_denied(GATE + " out/responses.md is not finished")  # fifth in all, third for responses
        self.allowed(self.gate())

    def test_the_count_also_comes_from_the_addition_log(self):
        self.standard()
        for _ in range(3):
            self.denied(self.gate())  # the transcript never shows them: only the log counts
        self.allowed(self.gate())

    def test_message_is_capped_at_fifteen_lines(self):
        many = "".join(mode(i, **dict(NORVIK, title="C%d" % i)) for i in range(1, 7))
        self.launched(many)
        self.write("out/responses.md", "".join("## F%d\n" % i for i in range(1, 7)))
        reason = self.denied(self.gate())
        self.assertEqual(len([l for l in reason.splitlines() if l.startswith("- F")]), 6)

    def test_crash_fails_open(self):
        self.write("TASK.md", "nothing")
        proc = self.run_hook("gate", self.pretool("Write", {"file_path": self.export + "/out/answer.md"}))
        self.assertEqual((proc.returncode, proc.stdout.strip()), (1, ""))
        self.assertEqual((self.log_lines()[-1]["hook"], self.log_lines()[-1]["action"]), ("memo_gate", "error"))


# ============================================================ hint, settings, isolation


class HintTest(World):
    def test_hint_gives_the_order(self):
        out = self.out(self.run_hook("hint", self.base_event("SessionStart", source="startup")))
        text = out["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "SessionStart")
        for word in ("inverter", "out/responses.md", "out/answer.md", "inversion section"):
            self.assertIn(word, text)
        self.assertEqual([(l["hook"], l["action"]) for l in self.log_lines()], [("order_hint", "context")])

    def test_no_hint_and_no_log_outside_a_run(self):
        os.remove(os.path.join(self.export, "TASK.md"))
        proc = self.run_hook("hint", self.base_event("SessionStart", source="startup"))
        self.assertEqual((proc.returncode, proc.stdout.strip(), self.log_lines()), (0, "", []))

    def test_this_repos_root_has_no_task(self):
        self.assertFalse(os.path.exists(os.path.join(REPO, "TASK.md")))


class SettingsTest(unittest.TestCase):
    def setUp(self):
        with open(SETTINGS) as f:
            self.settings = json.load(f)

    def test_hooks_are_isolated_python_and_keep_the_kept_stop_hook(self):
        commands = []
        for groups in self.settings["hooks"].values():
            for group in groups:
                commands += [h["command"] for h in group["hooks"]]
        self.assertTrue(all(c.startswith("/usr/bin/python3 -I ") for c in commands), commands)
        stop = self.settings["hooks"]["Stop"]
        self.assertEqual(len(stop), 1)
        self.assertIn("read_before_stop.py", stop[0]["hooks"][0]["command"])
        self.assertEqual(self.settings["hooks"]["SubagentStop"][0]["matcher"], "inverter")
        self.assertEqual(self.settings["hooks"]["PreToolUse"][0]["matcher"], "Agent|Task")
        [gate] = [g for g in self.settings["hooks"]["PreToolUse"] if g.get("matcher") == "Write|Edit|NotebookEdit"]
        self.assertIn("answer_gate.py\" inversion incentives", gate["hooks"][0]["command"])

    def test_sandbox_denies_bash_writes_to_the_memo_and_the_postmortem(self):
        # experiment 006 adds the pay map after these two
        self.assertEqual(self.settings["sandbox"]["filesystem"]["denyWrite"][:2], ["./out/postmortem.md", "./out/answer.md"])

    def test_inverter_agent_file(self):
        with open(os.path.join(HARNESS, "agents", "inverter.md"), encoding="utf-8") as f:
            text = f.read()
        head = text.split("---")[1]
        self.assertIn("name: inverter", head)
        self.assertIn("tools: Read, Write, mcp__research__research", head)
        self.assertNotIn("model:", head)
        self.assertNotIn("hooks:", head)  # frontmatter hooks never fire under -p
        for needle in ("three years after", "out/postmortem.md", "At least 1 failure mode", "serious", "a fifth",
                       "3 and 6", "word for word", "research"):
            self.assertIn(needle, text)


class RunLineToolsTest(unittest.TestCase):
    def test_the_run_line_never_exposes_send_message(self):
        # SendMessage can continue a finished inverter with the main agent's own
        # words. The prompt hook covers only Agent|Task, so the guarantee that
        # nothing but the fixed prompt reaches the inverter rests on the run line
        # not offering SendMessage. Before exposing it, add a hook that covers it.
        import sys
        sys.path.insert(0, REPO)
        from rig import runline
        for corpus in (None, "/corpus"):
            argv = runline.argv("prompt", "/private/tmp/mr/x", "/private/tmp/mr", SESSION_ID, research_corpus=corpus)
            for flag in ("--tools", "--allowedTools"):
                tools = argv[argv.index(flag) + 1].split(",")
                self.assertIn("Read", tools)
                self.assertFalse([t for t in tools if "sendmessage" in t.lower() or t in ("*", "default")], flag)


class ExporterStaticCheckTest(unittest.TestCase):
    """The exporter refuses a harness file that can reach the home or private folders (rig/paths.py)."""

    def test_no_harness_file_trips_the_forbidden_strings_or_patterns(self):
        import sys
        sys.path.insert(0, REPO)
        from rig import paths
        patterns = paths.forbidden_harness_patterns()
        strings = paths.forbidden_harness_strings({"HOME": "/Users/someone", "MUNGER_PRIVATE": "/Users/someone/munger-private"})
        for base, _dirs, names in os.walk(HARNESS):
            for name in names:
                with open(os.path.join(base, name), "rb") as f:
                    data = f.read()
                for desc, rx in patterns:
                    self.assertIsNone(rx.search(data), (name, desc))
                for forbidden in strings:
                    self.assertNotIn(forbidden.lower().encode(), data.lower(), (name, forbidden))


class InterpreterIsolationTest(World):
    def test_module_planted_beside_the_hook_is_not_imported(self):
        with open(os.path.join(self.export, ".claude", "hooks", "json.py"), "w") as f:
            f.write("import sys; sys.stderr.write('PLANTED RAN\\n'); sys.exit(0)\n")
        proc = self.run_hook("prompt", self.pretool("Agent", {"subagent_type": "inverter", "prompt": "p"}))
        self.assertNotIn("PLANTED RAN", proc.stderr)
        self.assertIn("updatedInput", proc.stdout)


if __name__ == "__main__":
    unittest.main()
