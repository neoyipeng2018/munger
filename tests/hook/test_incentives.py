"""Tests for the incentives hooks (.claude/hooks/incentives.py, experiment 006).

Every test runs a hook as a process, the way Claude Code does: the command
string from .claude/settings.json is run by /bin/sh with the event JSON on stdin
and CLAUDE_PROJECT_DIR pointing at a temp export. Session and subagent
transcripts are written in the shape Claude Code 2.1.341 persists (see
test_read_before_stop and test_inversion). The company, documents and figures
are fictional.

Nothing here touches the real home folder, private folder or export root.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HARNESS = os.path.join(REPO, ".claude")
SETTINGS = os.path.join(HARNESS, "settings.json")
SESSION_ID = "4b686b97-0000-4000-8000-000000000006"
AGENT_ID = "a1b2c3d4e5f60719"
CHECK = "Pay map check:"
GATE = "Paycheck gate:"
THIN = "out/paychecks.md is not finished"
MEMO_GATE = "Memo gate:"              # inversion.py's, counted by its own gate
POSTMORTEM_CHECK = "Postmortem check:"

TASK = ("# Task\n\nTreat 14 May 2019 as today's date.\n\nYou are analysing Fenwick Pumps plc as of 14 May 2019. "
        "Use only the documents in the `documents/` folder.\nThe share price is GBP 2.00 and there are "
        "10,000,000 shares in issue.\n\n1. Do things.\n")

REPORT_2018 = """# Fenwick Pumps plc: Annual report 2018

## Directors' remuneration report

60% of the annual bonus is determined by the number of new depots opened during the year, and 40% by Group operating profit.

Awards under the Long Term Incentive Plan vest after three years subject to growth in earnings per share of at least 8% a year.

The Chief Executive, Marta Lindqvist, holds 2.1% of the ordinary shares of the Company.

## Note 12. Property, plant and equipment

| £m | 2018 | 2017 |
|---|---|---|
| Additions | 24.6 | 11.2 |
| Depreciation | 6.1 | 5.8 |

Lease commitments rose to £48.0m as forty new depots were opened in the year.

## Note 14. Trade receivables

| £m | 2018 | 2017 |
|---|---|---|
| Trade receivables | 31.4 | 22.0 |
| Revenue | 120.4 | 110.2 |
| Inventories | 18.3 | 17.9 |

Revenue per depot fell to £1.9m from £2.4m as the newer depots took longer to fill.
"""
REPORT_2016 = """# Fenwick Pumps plc: Annual report 2016

The annual bonus for 2016 was based wholly on Group operating profit.

Share buy-backs of £9.0m in the year reduced the weighted average number of shares by 4%.

Goodwill of £12.0m arose on the purchase of Harlow Valves in March 2016.
"""
DOCS = {"2018_annual_report.md": REPORT_2018, "2016_annual_report.md": REPORT_2016}
BOTH = ("2018_annual_report.md", "2016_annual_report.md")


def numbered(text):
    return "".join("%6d\t%s\n" % (i + 1, line) for i, line in enumerate(text.splitlines()))


DEPOTS_QUOTE = "60% of the annual bonus is determined by the number of new depots opened during the year"
EPS_QUOTE = ("Awards under the Long Term Incentive Plan vest after three years subject to growth in earnings per "
             "share of at least 8% a year")


def entry(n, title="Bonus on depots opened",
          metric="Annual bonus of the executive directors, 60% on the number of new depots opened in the year.",
          sources=('2018_annual_report.md | "%s"' % DEPOTS_QUOTE,),
          pays_for="Opening depots whether or not they earn their keep.",
          look_for="Additions to property, plant and equipment: rising faster than revenue would confirm it.",
          drop=()):
    lines = ["## P%d: %s" % (n, title)]
    fields = [("metric", metric)] + [("source", s) for s in sources] + [("pays_for", pays_for), ("look_for", look_for)]
    for name, value in fields:
        if name not in drop:
            lines.append("%s: %s" % (name, value))
    return "\n".join(lines) + "\n"


EPS = dict(title="Share awards on earnings per share",
           metric="Long Term Incentive Plan awards vest after three years on growth in earnings per share of 8% a year.",
           sources=('2018_annual_report.md | "%s"' % EPS_QUOTE,),
           pays_for="Lifting earnings per share by any route, including buying back shares.",
           look_for="Share buy-backs in the cash flow and the weighted average number of shares: a falling count "
                    "would confirm it.")
HOLDING = dict(title="Chief executive's shareholding",
               metric="Marta Lindqvist holds 2.1% of the ordinary shares, with no period attached.",
               sources=('2018_annual_report.md | "The Chief Executive, Marta Lindqvist, holds 2.1% of the ordinary '
                        'shares of the Company"',),
               pays_for="Little either way: the holding is small beside the bonus.",
               look_for="Note 14: trade receivables growing faster than revenue would show sales pulled forward.")


def good_paymap():
    return "# Pay map\n\n" + entry(1) + "\n" + entry(2, **EPS)


def paychecks(*sections):
    """sections: (id, finding, [lines])."""
    return "# Paychecks\n\n" + "\n".join("## %s\nfinding: %s\n%s\n" % (pid, finding, "\n".join(lines))
                                         for pid, finding, lines in sections)


P1_CONFIRMED = ("P1", "confirmed", ['evidence: 2018_annual_report.md | "Revenue per depot fell to £1.9m from £2.4m as '
                                    'the newer depots took longer to fill"'])
P2_NOT_FOUND = ("P2", "not found", ["looked_in: 2018_annual_report.md, 2016_annual_report.md"])


class World(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="inctest-")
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
        self.hook_tmp = os.path.join(self.tmp, "hooktmp")  # TMPDIR of every hook process
        os.makedirs(self.hook_tmp)
        os.makedirs(os.path.dirname(self.log_path))
        self.n = 0
        self.append(self.transcript, {"type": "user", "message": {"role": "user", "content": "# Task"}})

    # ----- files
    def write(self, rel, text):
        with open(os.path.join(self.export, rel), "w", encoding="utf-8") as f:
            f.write(text)

    def doc(self, name):
        return os.path.join(self.export, "documents", name)

    def append(self, path, entry_):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry_) + "\n")

    def sub_path(self, agent_id=AGENT_ID):
        return os.path.join(self.subdir, "agent-%s.jsonl" % agent_id)

    def tool(self, path, name, tool_input, content, is_error=False):
        self.n += 1
        tid = "toolu_%04d" % self.n
        self.append(path, {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": tid, "name": name, "input": tool_input}]}})
        self.append(path, {"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tid, "content": content, "is_error": is_error}]}})

    # ----- the subagent's transcript
    def start_subagent(self, agent_id=AGENT_ID):
        self.append(self.sub_path(agent_id), {"type": "user", "isSidechain": True, "message": {
            "role": "user", "content": "[incentives brief] Fixed by the harness. Company: Fenwick Pumps plc"}})

    def subagent_reads(self, *names, agent_id=AGENT_ID):
        for name in names:
            self.tool(self.sub_path(agent_id), "Read", {"file_path": self.doc(name)}, numbered(DOCS[name]))

    def subagent_block_feedback(self, n=1, agent_id=AGENT_ID):
        for _ in range(n):
            self.append(self.sub_path(agent_id), {"type": "user", "isMeta": True, "message": {
                "role": "user", "content": "SubagentStop hook feedback:\n" + CHECK + " out/paymap.md is not finished."}})
            # copies that must not be counted again
            self.append(self.sub_path(agent_id), {"type": "attachment", "attachment": {
                "type": "hook_blocking_error", "blockingError": {"blockingError": CHECK + " again"}}})

    # ----- the main agent's transcript
    def main_launches(self, subagent_type="incentives"):
        self.tool(self.transcript, "Agent", {"subagent_type": subagent_type, "prompt": "anything"}, "done")

    def main_reads(self, *names):
        for name in names:
            self.tool(self.transcript, "Read", {"file_path": self.doc(name)}, numbered(DOCS[name]))

    def main_denied(self, reason, tool="Write"):
        self.tool(self.transcript, tool, {"file_path": os.path.join(self.export, "out", "answer.md")},
                  "PreToolUse:%s hook error: [incentives.py paychecks]: %s" % (tool, reason), is_error=True)

    # ----- running hooks
    def command(self, sub):
        if sub == "paychecks":
            return "/usr/bin/python3 -I \"$CLAUDE_PROJECT_DIR/.claude/hooks/incentives.py\" paychecks"
        if sub == "gate":
            return "/usr/bin/python3 -I \"$CLAUDE_PROJECT_DIR/.claude/hooks/inversion.py\" gate"
        with open(SETTINGS) as f:
            settings = json.load(f)
        if sub == "answer_gate":
            found = [h["command"] for g in settings["hooks"]["PreToolUse"]
                     if g.get("matcher") == "Write|Edit|NotebookEdit" for h in g["hooks"]]
            self.assertEqual(len(found), 1, sub)
            return found[0]
        found = []
        script = "inversion.py" if sub in ("hint", "prompt", "paths", "check") else "incentives.py"
        for groups in settings["hooks"].values():
            for group in groups:
                for hook in group["hooks"]:
                    if script in hook["command"] and hook["command"].rstrip().endswith(" " + sub):
                        found.append(hook["command"])
        self.assertEqual(len(found), 1, sub)
        return found[0]

    def run_hook(self, sub, event, log=True, stdin=None):
        env = {"PATH": "/usr/bin:/bin", "HOME": self.home, "CLAUDE_PROJECT_DIR": self.export, "TMPDIR": self.hook_tmp}
        if log:
            env["RIG_ADDITION_LOG"] = self.log_path
        return subprocess.run(["/bin/sh", "-c", self.command(sub)], input=json.dumps(event) if stdin is None else stdin,
                              capture_output=True, text=True, env=env, cwd=self.export, timeout=120)

    def log_lines(self, hook=None):
        if not os.path.exists(self.log_path):
            return []
        with open(self.log_path) as f:
            lines = [json.loads(line) for line in f]
        return [l for l in lines if hook is None or l["hook"] == hook]

    def out(self, proc):
        self.assertTrue(proc.returncode in (0, 1), proc.stderr)
        return json.loads(proc.stdout) if proc.stdout.strip() else None

    def base_event(self, name, **extra):
        event = {"session_id": SESSION_ID, "transcript_path": self.transcript, "cwd": self.export,
                 "permission_mode": "dontAsk", "hook_event_name": name}
        event.update(extra)
        return event

    def pretool(self, tool, tool_input, **extra):
        return self.base_event("PreToolUse", tool_name=tool, tool_input=tool_input, **extra)

    def assert_denied(self, result):
        self.assertIsNotNone(result, "no decision: the call goes through")
        self.assertEqual(result["hookSpecificOutput"]["permissionDecision"], "deny")
        return result["hookSpecificOutput"]["permissionDecisionReason"]

    def assert_silent(self, proc):
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""), proc.stderr)

    # ----- the pay-map check
    def stop_event(self, **extra):
        event = self.base_event("SubagentStop", agent_type="incentives", agent_id=AGENT_ID,
                                agent_transcript_path=self.sub_path(), stop_hook_active=False,
                                last_assistant_message="Done.")
        event.update(extra)
        return event

    def check(self, paymap=None, reads=BOTH, **kw):
        self.start_subagent()
        self.subagent_reads(*reads)
        if paymap is not None:
            self.write("out/paymap.md", paymap)
        proc = self.run_hook("paymap", self.stop_event(**kw))
        return proc, self.out(proc)

    def blocked_lines(self, result):
        self.assertEqual(result["decision"], "block")
        self.assertTrue(result["reason"].startswith(CHECK + " out/paymap.md is not finished. Fix these before you stop:\n"))
        return [l for l in result["reason"].splitlines() if l.startswith("- ")]


# ============================================================ brief hook


class BriefHookTest(World):
    def event(self, **tool_input):
        base = {"subagent_type": "incentives", "description": "my thesis",
                "prompt": "I think the thesis is X; management looks honest, check Y", "run_in_background": True}
        base.update(tool_input)
        return self.pretool("Agent", base)

    def test_replaces_prompt_with_case_facts_only_and_forces_foreground(self):
        out = self.out(self.run_hook("brief", self.event()))["hookSpecificOutput"]
        self.assertEqual((out["hookEventName"], out["permissionDecision"]), ("PreToolUse", "allow"))
        new = out["updatedInput"]
        self.assertEqual(sorted(new), ["description", "prompt", "run_in_background", "subagent_type"])
        self.assertEqual(new["subagent_type"], "incentives")
        self.assertIs(new["run_in_background"], False)
        for leak in ("thesis", "honest", "GBP 2.00", "10,000,000"):
            self.assertNotIn(leak, new["prompt"] + new["description"])
        for fact in ("Fenwick Pumps plc", "14 May 2019", self.export + "/documents", "2018_annual_report.md",
                     "2016_annual_report.md", self.export + "/out/paymap.md", "[incentives brief]"):
            self.assertIn(fact, new["prompt"])

    def test_logs_the_replacement(self):
        self.run_hook("brief", self.event())
        [line] = self.log_lines()
        self.assertEqual((line["event"], line["hook"], line["action"]), ("PreToolUse", "incentives_prompt", "allow"))
        self.assertEqual(line["items"], ["replaced"])
        self.assertTrue(line["was_background"])

    def test_task_alias_loose_spellings_and_other_agents(self):
        for tool, name in (("Task", "incentives"), ("Agent", "Incentives"), ("Agent", " INCENTIVES ")):
            with self.subTest(tool=tool, name=name):
                out = self.out(self.run_hook("brief", self.pretool(tool, {"subagent_type": name, "prompt": "leak"})))
                new = out["hookSpecificOutput"]["updatedInput"]
                self.assertEqual(new["subagent_type"], "incentives")
                self.assertNotIn("leak", new["prompt"])
        for tool_input in ({"subagent_type": "general-purpose", "prompt": "p"}, {"subagent_type": "inverter", "prompt": "p"},
                           {"prompt": "p"}):
            self.assert_silent(self.run_hook("brief", self.pretool("Agent", tool_input)))
        self.assertEqual(len(self.log_lines()), 3)

    def test_each_subagent_gets_its_own_brief_from_its_own_hook(self):
        # both prompt hooks see every Agent call; exactly one answers each launch
        mine, theirs = self.event(), self.pretool("Agent", {"subagent_type": "inverter", "prompt": "p"})
        self.assert_silent(self.run_hook("prompt", mine))
        self.assert_silent(self.run_hook("brief", theirs))
        self.assertIn("[inverter brief]", self.out(self.run_hook("prompt", theirs))["hookSpecificOutput"]["updatedInput"]["prompt"])
        prompt = self.out(self.run_hook("brief", mine))["hookSpecificOutput"]["updatedInput"]["prompt"]
        self.assertNotIn("postmortem", prompt)
        self.assertNotIn("research", prompt)

    # ----- fail closed: the main agent's own prompt never reaches the subagent
    def assert_launch_denied(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = self.out(proc)["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertNotIn("updatedInput", out)
        self.assertIn("could not build its fixed prompt", out["permissionDecisionReason"])
        for prefix in (GATE, MEMO_GATE):
            self.assertNotIn(prefix, out["permissionDecisionReason"])
        [line] = self.log_lines()
        self.assertEqual((line["hook"], line["event"], line["action"], line["kind"]),
                         ("incentives_prompt", "PreToolUse", "error", "no_brief"))  # `error`: the rig flags the run

    def test_unparseable_task_denies_the_launch(self):
        self.write("TASK.md", "# nothing here\n")
        self.assert_launch_denied(self.run_hook("brief", self.event()))

    def test_missing_task_denies_the_launch(self):
        os.remove(os.path.join(self.export, "TASK.md"))
        self.assert_launch_denied(self.run_hook("brief", self.event()))

    def test_missing_or_empty_documents_denies_the_launch(self):
        for name in DOCS:
            os.remove(self.doc(name))
        self.assert_launch_denied(self.run_hook("brief", self.event()))
        os.remove(self.log_path)
        shutil.rmtree(os.path.join(self.export, "documents"))
        self.assert_launch_denied(self.run_hook("brief", self.event()))

    def test_an_unwritable_log_does_not_let_the_original_prompt_through(self):
        os.makedirs(self.log_path)  # a folder: opening it for append fails
        out = self.out(self.run_hook("brief", self.event()))["hookSpecificOutput"]
        self.assertIn("[incentives brief]", out["updatedInput"]["prompt"])
        os.remove(os.path.join(self.export, "TASK.md"))
        out = self.out(self.run_hook("brief", self.event()))["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "deny")

    def test_other_agents_still_launch_without_a_task(self):
        os.remove(os.path.join(self.export, "TASK.md"))
        self.assert_silent(self.run_hook("brief", self.pretool("Agent", {"subagent_type": "general-purpose", "prompt": "p"})))


# ============================================================ path limits


class LimitsHookTest(World):
    def sub(self, tool, tool_input, agent_type="incentives"):
        return self.out(self.run_hook("limits", self.pretool(tool, tool_input, agent_type=agent_type, agent_id=AGENT_ID)))

    def main(self, tool, tool_input, **extra):
        return self.out(self.run_hook("limits", self.pretool(tool, tool_input, **extra)))

    def test_subagent_may_read_documents_and_write_the_pay_map(self):
        self.assertIsNone(self.sub("Read", {"file_path": self.doc("2018_annual_report.md")}))
        self.assertIsNone(self.sub("Write", {"file_path": self.export + "/out/paymap.md", "content": "x"}))
        self.assertIsNone(self.sub("Write", {"file_path": "out/paymap.md", "content": "x"}))
        self.assertEqual([(l["hook"], l["action"]) for l in self.log_lines()], [("incentives_paths", "allow")] * 3)

    def test_subagent_may_read_its_own_pay_map_back(self):
        # Write will not replace a file the agent has not read: a second launch must be able to read the first one's map
        self.write("out/paymap.md", good_paymap())
        self.assertIsNone(self.sub("Read", {"file_path": self.export + "/out/paymap.md"}))
        self.assertIsNone(self.sub("Read", {"file_path": "out/paymap.md"}))
        self.assertEqual([(l["action"], l["items"]) for l in self.log_lines()], [("allow", ["out/paymap.md"])] * 2)
        for path in ("out/Paymap.md", "OUT/paymap.md", self.export + "/out/paychecks.md"):
            self.assert_denied(self.sub("Read", {"file_path": path}))

    def test_subagent_cannot_read_out_or_anything_else(self):
        self.write("out/postmortem.md", "the inverter's file\n")
        for path in (self.export + "/out/working.md", self.export + "/out/postmortem.md", "out/postmortem.md",
                     self.export + "/out/responses.md", self.export + "/TASK.md", "/etc/passwd",
                     self.export + "/documents/../out/postmortem.md", self.export + "/.claude/settings.json",
                     self.export + "/documents"):
            with self.subTest(path=path):
                self.assert_denied(self.sub("Read", {"file_path": path}))

    def test_subagent_cannot_follow_a_link_out_of_documents(self):
        os.symlink(self.export + "/out/working.md", self.export + "/documents/link.md")
        self.assert_denied(self.sub("Read", {"file_path": self.doc("link.md")}))

    def test_subagent_writes_only_the_pay_map(self):
        for path in (self.export + "/out/answer.md", self.export + "/out/paychecks.md", self.export + "/out/postmortem.md",
                     self.export + "/documents/x.md", self.export + "/out/../out/answer.md"):
            with self.subTest(path=path):
                self.assert_denied(self.sub("Write", {"file_path": path, "content": "x"}))
        self.assert_denied(self.sub("Edit", {"file_path": self.export + "/out/paymap.md"}))
        self.assert_denied(self.sub("NotebookEdit", {"notebook_path": self.export + "/out/paymap.md"}))

    def test_subagent_has_no_other_tools(self):
        for tool in ("Bash", "Glob", "Grep", "Agent", "WebFetch", "mcp__research__research"):
            with self.subTest(tool=tool):
                self.assert_denied(self.sub(tool, {"command": "cat out/working.md", "query": "q"}))
        self.assertEqual(len([l for l in self.log_lines() if l["action"] == "deny"]), 6)

    def test_another_spelling_gives_the_subagent_nothing_and_still_binds_it(self):
        for tool, path in (("Write", "out/Paymap.md"), ("Write", "OUT/paymap.md"), ("Read", "DOCUMENTS/2018_annual_report.md"),
                           ("Read", "Out/working.md"), ("Read", "task.md")):
            with self.subTest(tool=tool, path=path):
                self.assert_denied(self.sub(tool, {"file_path": path, "content": "x"}))
        # a loosely spelled agent type is still held to the subagent's limits
        self.assert_denied(self.sub("Read", {"file_path": self.export + "/out/working.md"}, agent_type="Incentives"))

    def test_a_call_that_cannot_be_judged_is_denied_for_the_subagent(self):
        event = self.pretool("Read", ["not", "a", "mapping"], agent_type="incentives", agent_id=AGENT_ID)
        proc = self.run_hook("limits", event)
        self.assertEqual(proc.returncode, 0)
        self.assert_denied(self.out(proc))
        self.assertEqual((self.log_lines()[-1]["action"], self.log_lines()[-1]["kind"]), ("deny", "unjudged"))

    def test_nobody_but_the_subagent_writes_the_pay_map(self):
        for extra in ({}, {"agent_type": "general-purpose", "agent_id": "b" * 16}, {"agent_type": "inverter", "agent_id": "c" * 16}):
            for tool, key in (("Write", "file_path"), ("Edit", "file_path"), ("NotebookEdit", "notebook_path")):
                for path in (self.export + "/out/paymap.md", "out/paymap.md", "out/Paymap.md", "OUT/PAYMAP.MD",
                             self.export + "/documents/../out/paymap.md"):
                    with self.subTest(extra=extra, tool=tool, path=path):
                        reason = self.assert_denied(self.main(tool, {key: path}, **extra))
                        self.assertIn("Only the incentives subagent writes out/paymap.md", reason)
        self.assertTrue(all(l["hook"] == "incentives_paths" and l["action"] == "deny" for l in self.log_lines()))

    def test_the_inverter_cannot_read_the_pay_map(self):
        self.write("out/paymap.md", good_paymap())
        for path in (self.export + "/out/paymap.md", "out/paymap.md", "out/Paymap.md"):
            event = self.pretool("Read", {"file_path": path}, agent_type="inverter", agent_id="c" * 16)
            with self.subTest(path=path):
                self.assert_denied(self.out(self.run_hook("paths", event)))   # inversion.py, unchanged, already refuses
                self.assert_denied(self.out(self.run_hook("limits", event)))  # and so does this hook

    def test_main_agent_reads_the_pay_map_and_is_otherwise_untouched_and_silent(self):
        for tool, tool_input in (("Read", {"file_path": self.export + "/out/paymap.md"}),
                                 ("Read", {"file_path": self.export + "/out/working.md"}),
                                 ("Write", {"file_path": self.export + "/out/answer.md", "content": "x"}),
                                 ("Write", {"file_path": self.export + "/out/paychecks.md", "content": "x"}),
                                 ("Bash", {"command": "cat out/paymap.md"}),
                                 ("Agent", {"subagent_type": "incentives", "prompt": "p"})):
            self.assert_silent(self.run_hook("limits", self.pretool(tool, tool_input)))
        self.assertEqual(self.log_lines(), [])

    def test_crash_fails_open_outside_the_subagent(self):
        proc = self.run_hook("limits", None, stdin="not json")
        self.assertEqual((proc.returncode, proc.stdout.strip()), (1, ""))
        self.assertEqual((self.log_lines()[-1]["hook"], self.log_lines()[-1]["action"]), ("incentives_paths", "error"))


# ============================================================ pay-map check


class PayMapCheckTest(World):
    def assert_allowed(self, paymap, **kw):
        proc, result = self.check(paymap, **kw)
        self.assertIsNone(result, result)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def assert_blocked(self, paymap, *needles, **kw):
        _proc, result = self.check(paymap, **kw)
        lines = self.blocked_lines(result)
        for needle in needles:
            self.assertTrue(any(needle in l for l in lines), (needle, lines))
        return lines

    def test_good_pay_map_is_allowed_and_logged(self):
        self.assert_allowed(good_paymap())
        [line] = self.log_lines()
        self.assertEqual((line["hook"], line["event"], line["action"]), ("paymap_check", "SubagentStop", "allow"))
        self.assertEqual((line["entries"], line["failed"], line["global"], line["blocks"], line["agent_id"]),
                         (2, {}, [], 0, AGENT_ID))

    def test_the_agent_files_own_example_passes(self):
        with open(os.path.join(HARNESS, "agents", "incentives.md"), encoding="utf-8") as f:
            example = re.search(r"```\n(## P1.*?)```", f.read(), re.S).group(1)
        self.assert_allowed(example + "\n" + entry(2, **EPS))
        self.assertEqual(self.log_lines()[-1]["entries"], 2)

    def test_no_file_blocks_with_one_line(self):
        _proc, result = self.check(None)
        self.assertEqual(self.blocked_lines(result), ["- out/paymap.md does not exist; write it in the format you were given"])
        self.assertEqual(self.log_lines()[-1]["global"], ["no_file"])

    def test_other_agent_types_are_ignored(self):
        self.write("out/paymap.md", "junk")
        self.start_subagent()
        for agent_type in ("inverter", "general-purpose", None):
            self.assert_silent(self.run_hook("paymap", self.stop_event(agent_type=agent_type)))
        self.assertEqual(self.log_lines(), [])

    def test_missing_agent_transcript_fails_open(self):
        self.write("out/paymap.md", good_paymap())
        proc = self.run_hook("paymap", self.stop_event())
        self.assertEqual((proc.returncode, proc.stdout.strip()), (1, ""))
        self.assertEqual((self.log_lines()[-1]["hook"], self.log_lines()[-1]["action"]), ("paymap_check", "error"))

    def test_an_unparseable_task_does_not_stop_the_check(self):
        self.write("TASK.md", "nothing")
        self.assert_allowed(good_paymap())

    def test_quote_matching_ignores_case_spacing_marks_and_line_numbers(self):
        quote = "60% of the  ANNUAL bonus is **determined** by the number of new depots\nopened during the year"
        self.assert_allowed("# Pay map\n" + entry(1, sources=("`2018_annual_report.md` | “%s”" % quote,)) + entry(2, **EPS))

    def test_a_table_row_with_a_number_is_a_passage(self):
        self.assert_allowed(entry(1, sources=('2018_annual_report.md | "| Additions | 24.6 | 11.2 |"',),
                                  metric="Additions of 24.6 in the year the depot measure paid out, executive directors.")
                            + entry(2, **EPS))

    def test_a_quote_it_never_read_is_blocked(self):
        self.assert_blocked(entry(1, sources=('2018_annual_report.md | "The bonus is paid entirely on customer '
                                              'satisfaction scores each year"',)) + entry(2, **EPS),
                            "P1 · source: this passage was not found in 2018_annual_report.md as you were shown it")

    def test_a_quote_from_a_file_it_did_not_read_is_blocked(self):
        lines = self.assert_blocked(good_paymap(), "P1 · source: this passage was not found", reads=("2016_annual_report.md",))
        self.assertTrue(any(l.startswith("- P2 · source") for l in lines))

    def test_reading_its_own_pay_map_does_not_source_a_quote(self):
        invented = "The bonus is paid entirely on customer satisfaction scores each year"
        paymap = entry(1, sources=('2018_annual_report.md | "%s"' % invented,)) + entry(2, **EPS)
        self.start_subagent()
        self.tool(self.sub_path(), "Read", {"file_path": self.export + "/out/paymap.md"}, numbered(paymap))
        self.assert_blocked(paymap, "P1 · source: this passage was not found")

    def test_second_source_is_numbered_short_quotes_and_ellipsis(self):
        self.assert_blocked(
            entry(1, sources=('2018_annual_report.md | "%s"' % DEPOTS_QUOTE, '2016_annual_report.md | "based wholly"'))
            + entry(2, **dict(EPS, sources=('2018_annual_report.md | "Awards under the Long Term Incentive Plan ... '
                                            'earnings per share of at least 8% a year"',)))
            + entry(3, sources=("2018_annual_report.md",)),
            "P1 · source 2: the passage is too short", "P2 · source: the passage contains \"...\"",
            "P3 · source: no quoted passage")

    def test_missing_empty_and_placeholder_fields(self):
        self.assert_blocked(entry(1, drop=("pays_for",)) + entry(2, **dict(EPS, look_for="TBD", metric=""))
                            + entry(3, drop=("source",)),
                            "P1 · pays_for: missing", "P2 · look_for: missing", "P2 · metric: missing", "P3 · source: missing")
        self.assertEqual(self.log_lines()[-1]["failed"], {"P1": ["missing"], "P2": ["missing", "missing"], "P3": ["missing"]})

    def test_field_labels_with_a_space_or_hyphen_and_bold_marks_are_read(self):
        text = good_paymap().replace("pays_for:", "**pays for:**").replace("look_for:", "- Look-for:")
        self.assert_allowed(text)

    def test_count_below_two_and_above_five(self):
        self.assertIn("- only 1 entry; give between 2 and 5", self.assert_blocked(entry(1)))
        os.remove(self.sub_path())
        six = "".join(entry(n) for n in range(1, 7))
        self.assertIn("- 6 entries; give between 2 and 5", self.assert_blocked(six))
        os.remove(self.sub_path())
        self.assertIn("- only 0 entries; give between 2 and 5", self.assert_blocked("# Pay map\n\nNothing found.\n"))

    def test_five_is_allowed_and_a_repeated_id_is_not(self):
        self.assert_allowed("".join(entry(n) for n in range(1, 6)))
        os.remove(self.sub_path())
        self.assert_blocked(entry(1) + entry(1, **EPS), "P1 · heading: P1 is used twice")

    def test_metric_must_name_the_measure_from_its_passage(self):
        self.assert_blocked(entry(1, metric="Pay is linked to performance targets set by the board every year.")
                            + entry(2, **EPS), "P1 · metric: too vague")
        self.assertEqual(self.log_lines()[-1]["failed"], {"P1": ["vague"]})

    def test_the_company_name_alone_does_not_name_a_measure(self):
        self.assert_blocked(entry(1, metric="Fenwick Pumps pays its people a bonus.",
                                  sources=('2016_annual_report.md | "Fenwick Pumps plc: Annual report 2016 The annual '
                                           'bonus for 2016 was based wholly"',)) + entry(2, **EPS), "P1 · metric: too vague")

    def test_a_measure_word_a_number_or_a_name_is_enough_for_metric(self):
        for metric in ("Bonus paid on depots opened, one year, executive directors.",   # the measure's word
                       "Bonus, 60% on a count the board sets.",                         # a number
                       "The executives' yearly bonus under the Lindqvist scheme."):     # a name
            with self.subTest(metric=metric):
                quote = DEPOTS_QUOTE if "Lindqvist" not in metric else \
                    "The Chief Executive, Marta Lindqvist, holds 2.1% of the ordinary shares of the Company"
                self.assert_allowed(entry(1, metric=metric, sources=('2018_annual_report.md | "%s"' % quote,)) + entry(2, **EPS))
                os.remove(self.sub_path())

    def test_look_for_must_name_an_item_of_the_accounts(self):
        for vague in ("Look for aggressive accounting in the accounts.", "Watch sales and profit.",
                      "Signs in the balance sheet and the cash flow statement that management chased the bonus.",
                      "Note 99 would show it."):
            with self.subTest(look_for=vague):
                self.assert_blocked(entry(1, look_for=vague) + entry(2, **EPS), "P1 · look_for: too vague")
                os.remove(self.sub_path())
                os.remove(self.log_path)  # each wording starts with all of its blocks

    def test_look_for_passes_on_a_note_number_a_phrase_or_a_row_label_it_read(self):
        for specific in ("Note 12: additions well ahead of depreciation would confirm it.",
                         "Trade receivable days: growing faster than sales would confirm it.",
                         "Inventories: a build-up would confirm it.",
                         "Lease commitments rising with each depot."):
            with self.subTest(look_for=specific):
                self.assert_allowed(entry(1, look_for=specific) + entry(2, **EPS))
                os.remove(self.sub_path())

    def test_look_for_cannot_name_an_item_from_a_document_it_did_not_read(self):
        paymap = (entry(1, sources=('2016_annual_report.md | "The annual bonus for 2016 was based wholly on Group '
                                    'operating profit"',), metric="Bonus wholly on operating profit in 2016.")
                  + entry(2, **dict(HOLDING, sources=('2016_annual_report.md | "Share buy-backs of £9.0m in the year '
                                                      'reduced the weighted average number of shares by 4%"',),
                                    metric="Buy-backs of £9.0m lift per-share measures.")))
        self.assert_blocked(paymap, "P1 · look_for: too vague", "P2 · look_for: too vague", reads=("2016_annual_report.md",))

    def test_message_lists_only_failures_caps_at_fifteen_lines_and_uses_only_its_own_prefix(self):
        bad = "".join(entry(n, drop=("metric", "source", "pays_for", "look_for")) for n in range(1, 6))
        _proc, result = self.check(bad)
        lines = self.blocked_lines(result)
        self.assertEqual(len(lines), 16)
        self.assertEqual(lines[-1], "- and 5 more")
        for other in (POSTMORTEM_CHECK, MEMO_GATE, GATE):
            self.assertNotIn(other, result["reason"])

    def test_blocks_three_times_then_lets_the_stop_through_and_logs_what_fails(self):
        bad = entry(1, look_for="Look for aggressive accounting.") + entry(2, **EPS)
        for n in range(3):
            _proc, result = self.check(bad)
            self.blocked_lines(result)
            self.assertEqual((self.log_lines()[-1]["action"], self.log_lines()[-1]["blocks"]), ("block", n + 1))
            self.subagent_block_feedback()
        proc, result = self.check(bad)
        self.assertIsNone(result)
        line = self.log_lines()[-1]
        self.assertEqual((line["action"], line["at_limit"], line["still_failing"], line["blocks"], line["no_paymap"]),
                         ("allow", True, ["P1"], 3, False))
        self.assertEqual(line["failed"], {"P1": ["vague"]})

    def test_limit_with_no_pay_map_at_all_allows(self):
        self.start_subagent()
        self.subagent_block_feedback(3)
        self.assertIsNone(self.out(self.run_hook("paymap", self.stop_event())))
        self.assertTrue(self.log_lines()[-1]["no_paymap"])

    def test_block_count_survives_a_transcript_that_does_not_show_the_feedback(self):
        for _ in range(3):
            self.blocked_lines(self.check(entry(1))[1])
        self.assertIsNone(self.check(entry(1))[1])

    def test_each_launch_has_its_own_count(self):
        for _ in range(3):
            self.blocked_lines(self.check(entry(1))[1])
        other = "f" * 16
        self.start_subagent(other)
        self.subagent_reads(*BOTH, agent_id=other)
        result = self.out(self.run_hook("paymap", self.stop_event(agent_id=other, agent_transcript_path=self.sub_path(other))))
        self.blocked_lines(result)
        self.assertEqual(self.log_lines()[-1]["blocks"], 1)

    def test_compaction_summary_is_not_counted_as_a_check_block(self):
        bad = entry(1, look_for="Look for aggressive accounting.") + entry(2, **EPS)
        self.start_subagent()
        self.subagent_reads(*BOTH)
        self.write("out/paymap.md", bad)
        self.subagent_block_feedback(1)
        for _ in range(2):
            self.append(self.sub_path(), {
                "type": "user", "isCompactSummary": True, "isVisibleInTranscriptOnly": True,
                "message": {"role": "user", "content": "Summary quoting " + CHECK + " out/paymap.md is not finished."},
            })
        result = self.out(self.run_hook("paymap", self.stop_event(stop_hook_active=True)))
        self.blocked_lines(result)
        self.assertEqual(self.log_lines()[-1]["blocks"], 2)


# ============================================================ paycheck gate


class GateWorld(World):
    def gate(self, tool="Write", path=None, **extra):
        path = path or self.export + "/out/answer.md"
        return self.out(self.run_hook("paychecks", self.pretool(tool, {"file_path": path, "content": "memo"}, **extra)))

    def memo_gate(self):
        """inversion.py's gate on the same write."""
        return self.out(self.run_hook("gate", self.pretool("Write", {"file_path": self.export + "/out/answer.md"})))

    def denied(self, result):
        return self.assert_denied(result)

    def allowed(self, result):
        self.assertTrue(result is None or result["hookSpecificOutput"]["permissionDecision"] == "allow", result)

    def inverter_done(self):
        # the inverter was launched and left no postmortem: inversion.py's gate lets the memo through
        self.main_launches("inverter")

    def launched(self, paymap=None):
        self.main_launches()
        self.start_subagent()
        self.subagent_reads(*BOTH)
        if paymap is not None:
            self.write("out/paymap.md", paymap)

    def last(self):
        return self.log_lines("paycheck_gate")[-1]


class PaycheckGateTest(GateWorld):
    def setUp(self):
        super().setUp()
        self.inverter_done()

    def standard(self, *sections, reads=BOTH):
        self.launched(good_paymap())
        self.main_reads(*reads)
        if sections:
            self.write("out/paychecks.md", paychecks(*sections))

    def test_denied_until_the_subagent_has_been_launched(self):
        reason = self.denied(self.gate())
        self.assertTrue(reason.startswith(GATE + " launch the `incentives` subagent first"))
        for needle in ("## P1", "finding: confirmed", "finding: refuted", "finding: not found", "looked_in:", "evidence:"):
            self.assertIn(needle, reason)  # the paychecks format is given early
        self.assertNotIn(MEMO_GATE, reason)
        line = self.last()
        self.assertEqual((line["event"], line["action"], line["kind"], line["launched"]), ("PreToolUse", "deny", "launch", False))

    def test_edit_and_notebook_edit_are_gated_and_other_files_are_not(self):
        self.denied(self.gate("Edit"))
        event = self.pretool("NotebookEdit", {"notebook_path": self.export + "/out/answer.md", "new_source": "memo"})
        self.assertTrue(self.denied(self.out(self.run_hook("paychecks", event))).startswith(GATE))
        for path in ("out/paychecks.md", "out/responses.md", "out/working.md"):
            self.assert_silent(self.run_hook("paychecks", self.pretool("Write", {"file_path": self.export + "/" + path})))
        self.denied(self.gate(path="documents/../out/answer.md"))
        self.assert_silent(self.run_hook("paychecks", self.pretool("Read", {"file_path": self.export + "/out/answer.md"})))

    def test_the_memo_is_gated_in_any_case_spelling(self):
        for path in ("out/Answer.md", "OUT/Answer.md", self.export + "/Out/ANSWER.MD"):
            with self.subTest(path=path):
                self.assertTrue(self.denied(self.gate(path=path)).startswith(GATE))

    def test_a_subagent_never_writes_the_memo_and_is_not_counted(self):
        self.standard(P1_CONFIRMED, P2_NOT_FOUND)  # the gate is open for the main agent
        for agent_type in ("general-purpose", "incentives", "inverter"):
            for _ in range(3):
                reason = self.denied(self.gate(agent_type=agent_type, agent_id=AGENT_ID))
                self.assertIn("Only the main agent writes out/answer.md", reason)
                self.assertNotIn(GATE, reason)
                self.assertEqual((self.last()["kind"], self.last()["agent"]), ("subagent", agent_type))
                # the subagent quotes the refusal in its reply, which lands in the main transcript
                self.tool(self.transcript, "Agent", {"subagent_type": agent_type, "prompt": "p"}, "Refused: " + reason)
        self.allowed(self.gate())
        self.assertEqual((self.last()["reason"], self.last()["denials"]), ("paychecks_ok", 0))

    def test_the_main_agent_of_an_agent_session_is_gated_not_refused(self):
        self.assertTrue(self.denied(self.gate(agent_type="analyst")).startswith(GATE))

    def test_no_pay_map_after_the_subagent_finished_lets_the_memo_through(self):
        self.launched(None)
        self.allowed(self.gate())
        self.assertEqual(self.last()["reason"], "no_paymap")

    def test_a_refused_or_loosely_spelled_launch_counts_as_a_launch(self):
        self.tool(self.transcript, "Agent", {"subagent_type": "Incentives", "prompt": "p"}, "refused", is_error=True)
        self.allowed(self.gate())
        self.assertEqual(self.last()["reason"], "no_paymap")

    def test_a_pay_map_with_no_entries_lets_the_memo_through(self):
        self.launched("# Pay map\n\nThe documents say nothing about pay.\n")
        self.allowed(self.gate())
        self.assertEqual(self.last()["reason"], "no_entries")

    def test_the_gate_does_not_need_the_task_file(self):
        self.standard()
        os.remove(os.path.join(self.export, "TASK.md"))
        self.assertIn(THIN, self.denied(self.gate()))

    def test_missing_paychecks_file_is_one_line(self):
        self.standard()
        reason = self.denied(self.gate())
        self.assertTrue(reason.startswith(GATE + " " + THIN))
        self.assertEqual([l for l in reason.splitlines() if l.startswith("- ")],
                         ["- out/paychecks.md does not exist; write it in the format below"])
        self.assertIn("## P3\nfinding: not found\nlooked_in:", reason)
        line = self.last()
        self.assertEqual((line["kind"], line["entries"], line["failing"]), ("paychecks", ["P1", "P2"], ["P1", "P2"]))

    def test_every_pay_map_entry_needs_a_section_with_a_finding(self):
        self.standard(P1_CONFIRMED, ("P2", "probably fine", []))
        reason = self.denied(self.gate())
        self.assertIn("- P2 · finding: must be confirmed, refuted or not found", reason)
        self.assertNotIn("P1 ·", reason)
        self.write("out/paychecks.md", paychecks(P1_CONFIRMED))
        self.assertIn("- P2 · no section; add \"## P2\" with a finding", self.denied(self.gate()))

    def test_valid_paychecks_open_the_gate_and_say_to_carry_them(self):
        self.standard(P1_CONFIRMED, P2_NOT_FOUND)
        result = self.gate()
        self.assertEqual(result["hookSpecificOutput"]["permissionDecision"], "allow")
        self.assertIn("out/answer.md", result["hookSpecificOutput"]["additionalContext"])
        line = self.last()
        self.assertEqual((line["action"], line["reason"], line["items"], line["findings"]),
                         ("allow", "paychecks_ok", ["P1", "P2"], {"confirmed": 1, "not_found": 1}))

    def test_headings_with_titles_and_loose_finding_spellings_are_read(self):
        self.standard()
        self.write("out/paychecks.md",
                   "## P1: depots\n**Finding:** Refuted — the count fell\n" + P1_CONFIRMED[2][0] + "\n\n"
                   "## P2 - share awards\n- finding: not_found\n- looked in: `2018_annual_report.md` (pay report) and "
                   "2016_annual_report\n")
        self.allowed(self.gate())
        self.assertEqual(self.last()["findings"], {"refuted": 1, "not_found": 1})

    def test_evidence_must_be_in_the_main_agents_own_results(self):
        self.standard(P1_CONFIRMED, P2_NOT_FOUND, reads=("2016_annual_report.md",))
        reason = self.denied(self.gate())  # the subagent read the 2018 report; the main agent did not
        self.assertIn("- P1 · evidence: this passage was not found in 2018_annual_report.md as what you read", reason)
        self.assertIn("- P2 · not found: looked_in must name at least 2 document files you read "
                      "(you have not read 2018_annual_report.md)", reason)
        self.main_reads("2018_annual_report.md")
        self.allowed(self.gate())

    def test_reading_the_pay_map_does_not_make_its_passages_evidence(self):
        self.standard(("P1", "confirmed", ['evidence: 2018_annual_report.md | "%s"' % EPS_QUOTE]), P2_NOT_FOUND,
                      reads=("2016_annual_report.md",))
        self.tool(self.transcript, "Read", {"file_path": self.export + "/out/paymap.md"}, numbered(good_paymap()))
        self.tool(self.transcript, "Bash", {"command": "cat out/paymap.md"}, good_paymap())
        self.assertIn("P1 · evidence: this passage was not found", self.denied(self.gate()))

    def test_evidence_may_not_repeat_the_entrys_own_source_passage(self):
        self.standard(("P1", "confirmed", ['evidence: 2018_annual_report.md | "%s"' % DEPOTS_QUOTE]), P2_NOT_FOUND)
        self.assertIn("- P1 · evidence: this is the pay map's own source passage", self.denied(self.gate()))
        # a second evidence line that stands on its own is enough
        self.write("out/paychecks.md", paychecks(("P1", "confirmed", ['evidence: 2018_annual_report.md | "%s"' % DEPOTS_QUOTE,
                                                                     P1_CONFIRMED[2][0]]), P2_NOT_FOUND))
        self.allowed(self.gate())

    def test_confirmed_and_refuted_need_a_real_quoted_passage(self):
        self.standard(("P1", "confirmed", []), ("P2", "refuted", ["evidence: 2018_annual_report.md | \"buy-backs fell\""]))
        reason = self.denied(self.gate())
        self.assertIn("- P1 · confirmed: no evidence line", reason)
        self.assertIn("- P2 · evidence: the passage is too short", reason)
        self.write("out/paychecks.md", paychecks(
            ("P1", "confirmed", ['evidence: 2018_annual_report.md | "| Additions | 24.6 | 11.2 |"']),  # a table row
            ("P2", "refuted", ['evidence: 2016_annual_report.md | "Share buy-backs of £9.0m in the year reduced the '
                               'weighted average number of shares by 4%"'])))
        self.allowed(self.gate())
        self.assertEqual(self.last()["findings"], {"confirmed": 1, "refuted": 1})

    def test_evidence_found_with_bash_counts_but_not_from_a_command_on_out(self):
        self.launched(good_paymap())
        self.write("out/paychecks.md", paychecks(P1_CONFIRMED, ("P2", "refuted", [
            'evidence: 2016_annual_report.md | "Share buy-backs of £9.0m in the year reduced the weighted average '
            'number of shares by 4%"'])))
        self.tool(self.transcript, "Bash", {"command": "grep -n depot out/working.md"}, REPORT_2018 + REPORT_2016)
        self.assertEqual(self.last_denied_ids(), ["P1", "P2"])
        self.tool(self.transcript, "Bash", {"command": "grep -n depot documents/2018_annual_report.md"}, REPORT_2018)
        self.assertEqual(self.last_denied_ids(), ["P2"])

    def last_denied_ids(self):
        self.denied(self.gate())
        return self.last()["failing"]

    INVENTED = "management quietly opened depots nobody needed at all"

    def evidence_is(self, passage, doc="2018_annual_report.md", reads=()):
        self.standard(("P1", "confirmed", ['evidence: %s | "%s"' % (doc, passage)]), P2_NOT_FOUND, reads=BOTH)

    def test_evidence_cannot_be_supplied_through_bash(self):
        self.evidence_is(self.INVENTED)
        for command in ("echo '%s'" % self.INVENTED,                                       # names no document
                        "echo '%s' # 2018_annual_report.md" % self.INVENTED,               # names it, but it is not in it
                        "echo '%s'; ls documents/" % self.INVENTED,
                        "printf '%s' > /tmp/2018_annual_report.md; cat /tmp/2018_annual_report.md" % self.INVENTED):
            with self.subTest(command=command):
                self.tool(self.transcript, "Bash", {"command": command}, self.INVENTED + "\n")
                os.remove(self.log_path) if os.path.exists(self.log_path) else None
                self.assertIn("- P1 · evidence: this passage was not found in 2018_annual_report.md", self.denied(self.gate()))

    def fresh_gate_world(self):
        with open(self.transcript, "w") as f:
            f.write("")
        if os.path.exists(self.log_path):
            os.remove(self.log_path)
        self.inverter_done()
        self.launched(good_paymap())

    REAL = "Revenue per depot fell to £1.9m from £2.4m as the newer depots took longer to fill"

    def test_bash_evidence_counts_however_the_command_spells_the_file(self):
        # the command names neither the file nor the folder, but the passage is in its output and in the named file
        for command, output in (("grep -rn 'per depot' .", "./documents/2018_annual_report.md:31:" + self.REAL + "."),
                                ("grep -n 'per depot' *.md", "2018_annual_report.md:31:" + self.REAL + "."),  # after a cd
                                ("grep 'per depot' 2018_*", self.REAL + ".")):
            with self.subTest(command=command):
                self.fresh_gate_world()
                self.write("out/paychecks.md", paychecks(
                    ("P1", "confirmed", ['evidence: 2018_annual_report.md | "%s"' % self.REAL]),
                    ("P2", "refuted", ['evidence: 2018_annual_report | "%s"' % self.REAL])))
                self.tool(self.transcript, "Bash", {"command": command}, output)
                self.allowed(self.gate())

    def test_bash_output_is_evidence_only_for_the_document_that_holds_the_passage(self):
        self.fresh_gate_world()
        self.write("out/paychecks.md", paychecks(
            ("P1", "confirmed", ['evidence: 2016_annual_report.md | "%s"' % self.REAL]),  # it is in the 2018 report
            ("P2", "refuted", ['evidence: 2018_annual_report.md | "%s"' % self.INVENTED])))
        self.tool(self.transcript, "Bash", {"command": "grep -rn depot ."}, self.REAL + "\n" + self.INVENTED)
        self.assertEqual(self.last_denied_ids(), ["P1", "P2"])

    def test_a_bash_result_of_a_command_on_out_is_never_evidence(self):
        self.fresh_gate_world()
        self.write("out/paychecks.md", paychecks(
            ("P1", "confirmed", ['evidence: 2018_annual_report.md | "%s"' % EPS_QUOTE]), P2_NOT_FOUND))
        self.main_reads("2016_annual_report.md")
        for command in ("cat out/paymap.md", "grep -n share out/*", "cat OUT/Paymap.md", "head -50 ./out/postmortem.md"):
            self.tool(self.transcript, "Bash", {"command": command}, good_paymap())
        self.assertIn("P1", self.last_denied_ids())

    def test_known_limit_true_words_echoed_by_bash_pass(self):
        # documented in the hook: code cannot tell where a command's output came from
        self.fresh_gate_world()
        self.write("out/paychecks.md", paychecks(("P1", "confirmed", ['evidence: 2018_annual_report.md | "%s"' % self.REAL]),
                                                 ("P2", "refuted", ['evidence: 2018_annual_report.md | "%s"' % self.REAL])))
        self.tool(self.transcript, "Bash", {"command": "echo '%s'" % self.REAL}, self.REAL)
        self.allowed(self.gate())

    def test_listing_the_folder_is_not_looking_in_the_documents(self):
        listing = "2016_annual_report.md\n2018_annual_report.md\n"
        long_listing = ("total 16\n-rw-r--r--  1 u  s  1200 Dec 25 08:38 2016_annual_report.md\n"
                        "-rw-r--r--  1 u  s  2400 Dec 25 08:38 2018_annual_report.md\n")
        for command, output in (("ls documents/", listing), ("ls documents/ | grep -E '^201'", listing),
                                ("ls -la documents", long_listing), ("wc -c documents/*", "1200 documents/2016_annual_report.md\n"
                                                                    "2400 documents/2018_annual_report.md\n3600 total\n"),
                                ("find . -name '*.md'", "./documents/2016_annual_report.md\n./documents/2018_annual_report.md\n")):
            with self.subTest(command=command):
                self.fresh_gate_world()
                self.write("out/paychecks.md", paychecks(("P1", "not found", [P2_NOT_FOUND[2][0]]), P2_NOT_FOUND))
                self.tool(self.transcript, "Bash", {"command": command}, output)
                reason = self.denied(self.gate())
                self.assertIn("- P1 · not found: looked_in must name at least 2 document files you read "
                              "(you have not read 2018_annual_report.md, 2016_annual_report.md)", reason)

    def test_a_folder_wide_command_that_shows_a_document_is_looking_in_it(self):
        hit_2018 = "documents/2018_annual_report.md:31:Revenue per depot fell."
        hit_2016 = "documents/2016_annual_report.md-5-Share buy-backs of £9.0m."
        for command, output, passes in (
                ("grep -rn depot documents/", hit_2018 + "\n" + hit_2016, True),            # a hit under each name
                ("grep -rn depot documents/", hit_2018, False),                               # only one document hit
                ("cat documents/*.md", REPORT_2016 + REPORT_2018, True),                      # their own long lines
                ("cd documents && head -3 *.md", "==> 2016_annual_report.md <==\n" + REPORT_2016[:60], False),
                ("grep -n depot *.md", "2018_annual_report.md:31:x\n2016_annual_report.md:5:y", True)):
            with self.subTest(command=command, output=output[:40]):
                self.fresh_gate_world()
                self.write("out/paychecks.md", paychecks(("P1", "not found", [P2_NOT_FOUND[2][0]]), P2_NOT_FOUND))
                self.tool(self.transcript, "Bash", {"command": command}, output)
                if passes:
                    self.allowed(self.gate())
                else:
                    self.denied(self.gate())

    def test_grep_sed_and_cat_of_the_documents_still_count(self):
        real = "Revenue per depot fell to £1.9m from £2.4m as the newer depots took longer to fill"
        for command, output in (("grep -n 'per depot' documents/2018_annual_report.md", "31:" + real + "."),
                                ("sed -n '25,40p' documents/2018_annual_report.md", REPORT_2018[-400:]),
                                ("cat documents/*.md", REPORT_2016 + REPORT_2018),
                                ("grep -rn 'per depot' documents/", "documents/2018_annual_report.md:31:" + real + "."),
                                ("cd documents && cat 2018_annual_report.md | tail -5", REPORT_2018[-300:])):
            with self.subTest(command=command):
                with open(self.transcript, "w") as f:
                    f.write("")
                if os.path.exists(self.log_path):
                    os.remove(self.log_path)
                self.inverter_done()
                self.launched(good_paymap())
                self.write("out/paychecks.md", paychecks(("P1", "confirmed", ['evidence: 2018_annual_report.md | "%s"' % real]),
                                                         ("P2", "refuted", ['evidence: 2018_annual_report | "%s"' % real])))
                self.tool(self.transcript, "Bash", {"command": command}, output)
                self.allowed(self.gate())

    def test_a_passage_shown_by_bash_must_be_in_the_document_it_is_put_to(self):
        other = "Share buy-backs of £9.0m in the year reduced the weighted average number of shares by 4%"  # the 2016 report
        self.evidence_is(other)
        with open(self.transcript, "w") as f:
            f.write("")
        self.inverter_done()
        self.main_launches()
        self.tool(self.transcript, "Bash", {"command": "cat documents/*.md"}, REPORT_2016 + REPORT_2018)
        self.assertIn("- P1 · evidence: this passage was not found in 2018_annual_report.md", self.denied(self.gate()))

    def test_a_research_result_is_no_evidence_for_a_document_but_is_for_its_own_source(self):
        self.evidence_is(self.INVENTED)
        self.tool(self.transcript, "mcp__research__research", {"query": "depots"},
                  [{"type": "text", "text": "[X07] Trade press: " + self.INVENTED + "."}])
        self.assertIn("- P1 · evidence: this passage was not found in 2018_annual_report.md", self.denied(self.gate()))
        self.write("out/paychecks.md", paychecks(("P1", "confirmed", ['evidence: X07 | "%s"' % self.INVENTED]), P2_NOT_FOUND))
        self.allowed(self.gate())

    def test_a_read_outside_documents_is_neither_evidence_nor_looked_in(self):
        self.launched(good_paymap())
        self.write("out/2018_annual_report.md", self.INVENTED + "\n")  # a file of the same name outside documents/
        for path in ("TASK.md", ".claude/settings.json", "out/2018_annual_report.md"):
            self.tool(self.transcript, "Read", {"file_path": os.path.join(self.export, path)},
                      numbered(self.INVENTED + " and more of it."))
        self.write("out/paychecks.md", paychecks(
            ("P1", "confirmed", ['evidence: TASK.md | "%s"' % self.INVENTED]),
            ("P2", "not found", ["looked_in: TASK.md, settings.json, 2018_annual_report.md"])))
        reason = self.denied(self.gate())
        self.assertIn("- P1 · evidence: this passage was not found in TASK.md", reason)
        self.assertIn("- P2 · not found: looked_in must name at least 2 document files you read", reason)
        self.main_reads("2018_annual_report.md")
        self.assertEqual(self.last_denied_ids(), ["P1", "P2"])  # one real document is still one short of two
        self.main_reads("2016_annual_report.md")
        self.write("out/paychecks.md", paychecks(
            P1_CONFIRMED, ("P2", "not found", ["looked_in: TASK.md, settings.json, 2018_annual_report.md, 2016_annual_report.md"])))
        self.allowed(self.gate())

    def test_a_document_read_in_another_spelling_of_its_path_counts(self):
        self.launched(good_paymap())
        for name in BOTH:
            self.tool(self.transcript, "Read", {"file_path": "documents/" + name}, numbered(DOCS[name]))  # relative
        self.write("out/paychecks.md", paychecks(P1_CONFIRMED, P2_NOT_FOUND))
        self.allowed(self.gate())

    def test_prose_with_quote_marks_after_the_passage_does_not_spoil_it(self):
        passage = P1_CONFIRMED[2][0]
        for evidence in (passage + '\nThis is the "depot push" the chairman calls "disciplined".',
                         passage + ' (the board calls this "disciplined")',
                         passage + " which shows it.\nSee also the “lease” note.",
                         'evidence: 2018_annual_report.md | "Revenue per depot fell to £1.9m from £2.4m\nas the newer '
                         'depots took longer to fill"\nA wrapped passage, then a "remark".'):
            with self.subTest(evidence=evidence):
                self.standard(("P1", "confirmed", [evidence]), P2_NOT_FOUND)
                self.allowed(self.gate())
                with open(self.transcript, "w") as f:
                    f.write("")
                self.inverter_done()
        # and the trailing prose cannot supply the passage
        self.standard(("P1", "confirmed", ['evidence: 2018_annual_report.md | "depots" and then "%s"' % self.INVENTED]),
                      P2_NOT_FOUND)
        self.denied(self.gate())

    def test_not_found_needs_two_documents_the_main_agent_read(self):
        self.standard(P1_CONFIRMED, ("P2", "not found", []))
        self.assertIn("- P2 · not found: add a looked_in line naming at least 2 document files you read", self.denied(self.gate()))
        for looked_in in ("2018_annual_report.md", "2018_annual_report.md, 2018_annual_report.md",
                          "2018_annual_report.md, 2017_annual_report.md", "all of the documents"):
            with self.subTest(looked_in=looked_in):
                os.remove(self.log_path)  # each spelling starts with all of its denials
                self.write("out/paychecks.md", paychecks(P1_CONFIRMED, ("P2", "not found", ["looked_in: " + looked_in])))
                self.assertIn("P2 · not found: looked_in must name at least 2", self.denied(self.gate()))

    def test_a_document_named_in_a_bash_command_counts_as_looked_in(self):
        self.standard(P1_CONFIRMED, P2_NOT_FOUND, reads=("2018_annual_report.md",))
        self.denied(self.gate())
        self.tool(self.transcript, "Bash", {"command": "grep -n buy-back documents/2016_annual_report.md"}, "12: ...")
        self.allowed(self.gate())

    def test_with_one_document_in_the_case_one_is_enough(self):
        os.remove(self.doc("2016_annual_report.md"))
        self.standard(P1_CONFIRMED, ("P2", "not found", ["looked_in: 2018_annual_report.md"]), reads=("2018_annual_report.md",))
        self.allowed(self.gate())

    def test_only_the_first_five_entries_bind(self):
        self.launched("".join(entry(n) for n in range(1, 8)))
        self.main_reads(*BOTH)
        self.denied(self.gate())
        self.assertEqual(self.last()["entries"], ["P1", "P2", "P3", "P4", "P5"])

    def test_three_denials_for_a_thin_file_then_the_write_goes_through(self):
        self.standard(P1_CONFIRMED)
        for n in range(3):
            reason = self.denied(self.gate())
            self.assertEqual((self.last()["denials"], self.last()["thin_denials"]), (n, n))
            self.main_denied(reason)
        result = self.gate()
        self.assertEqual(result["hookSpecificOutput"]["permissionDecision"], "allow")
        line = self.last()
        self.assertEqual((line["action"], line["reason"], line["failing"], line["thin_denials"]), ("allow", "limit", ["P2"], 3))

    def test_five_denials_in_all_including_the_launch_denials(self):
        for n in range(3):
            self.main_denied(self.denied(self.gate()))
            self.assertEqual(self.last()["kind"], "launch")
        self.standard()
        for n in range(2):
            self.main_denied(self.denied(self.gate()))
            self.assertEqual((self.last()["kind"], self.last()["denials"]), ("paychecks", 3 + n))
        self.allowed(self.gate())
        self.assertEqual((self.last()["reason"], self.last()["denials"], self.last()["thin_denials"]), ("limit", 5, 2))

    def test_five_launch_denials_then_the_write_goes_through(self):
        for _ in range(5):
            self.denied(self.gate())
        self.assertIsNone(self.gate())
        self.assertEqual((self.last()["reason"], self.last()["launched"]), ("limit", False))

    def test_the_count_comes_from_the_transcript_when_there_is_no_log(self):
        self.standard(P1_CONFIRMED)
        for _ in range(3):
            result = self.out(self.run_hook("paychecks", self.pretool("Write", {"file_path": "out/answer.md"}), log=False))
            self.main_denied(self.denied(result))
        self.allowed(self.out(self.run_hook("paychecks", self.pretool("Write", {"file_path": "out/answer.md"}), log=False)))

    def test_only_a_refused_write_counts_not_text_that_quotes_the_gate(self):
        self.standard(P1_CONFIRMED)
        self.tool(self.transcript, "Read", {"file_path": self.export + "/.claude/hooks/incentives.py"}, GATE + " " + THIN)
        self.tool(self.transcript, "Bash", {"command": "ls"}, GATE + " " + THIN)
        self.denied(self.gate())
        self.assertEqual((self.last()["denials"], self.last()["thin_denials"]), (0, 0))

    def test_message_is_capped_at_fifteen_lines(self):
        self.launched("".join(entry(n) for n in range(1, 6)))
        self.main_reads(*BOTH)
        self.write("out/paychecks.md", paychecks(*[("P%d" % n, "confirmed", [
            'evidence: 2018_annual_report.md | "invented passage number %d that is not in the report at all"' % k
            for k in range(4)]) for n in range(1, 6)]))
        reason = self.denied(self.gate())
        lines = [l for l in reason.splitlines() if l.startswith("- ")]
        self.assertEqual((len(lines), lines[-1]), (16, "- and 5 more"))
        self.assertIn("- P1 · evidence 1:", reason)

    def test_crash_fails_open(self):
        self.standard()
        proc = self.run_hook("paychecks", self.pretool("Write", {"file_path": self.export + "/out/answer.md"},
                                                       transcript_path=self.transcript + ".missing"))
        self.assertEqual((proc.returncode, proc.stdout.strip()), (1, ""))
        self.assertEqual((self.last()["hook"], self.last()["action"]), ("paycheck_gate", "error"))

    def test_an_unwritable_log_changes_no_decision(self):
        self.standard(P1_CONFIRMED)
        os.makedirs(self.log_path)  # a folder: opening it for append fails
        self.denied(self.gate())
        self.denied(self.gate(agent_type="general-purpose", agent_id=AGENT_ID))
        self.write("out/paychecks.md", paychecks(P1_CONFIRMED, P2_NOT_FOUND))
        self.allowed(self.gate())


# ============================================================ unified answer gate


class TwoGatesTest(GateWorld):
    """answer_gate.py runs inversion.py's memo gate and incentives.py's paycheck gate sequentially in one process."""

    def answer_gate_proc(self, tool="Write", path=None, cmd=None, **extra):
        path = path or self.export + "/out/answer.md"
        key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        event = self.pretool(tool, {key: path, "content": "memo"}, **extra)
        if cmd is None:
            cmd = "/usr/bin/python3 -I \"$CLAUDE_PROJECT_DIR/.claude/hooks/answer_gate.py\" inversion incentives"
        env = {"PATH": "/usr/bin:/bin", "HOME": self.home, "CLAUDE_PROJECT_DIR": self.export,
               "TMPDIR": self.hook_tmp, "RIG_ADDITION_LOG": self.log_path}
        return subprocess.run(["/bin/sh", "-c", cmd], input=json.dumps(event), capture_output=True,
                              text=True, env=env, cwd=self.export, timeout=120)

    def answer_gate(self, tool="Write", path=None, cmd=None, **extra):
        return self.out(self.answer_gate_proc(tool=tool, path=path, cmd=cmd, **extra))

    def good_postmortem(self):
        mode = ("## F%d: %s\nmechanism: %s\ntrigger: something happens.\nsource: 2018_annual_report.md | \"%s\"\n"
                "estimate: a fifth of profit, assuming nothing else changes\nseverity: %s\n")
        return (mode % (1, "Depots", "The 60% depot bonus overbuilds the network.", DEPOTS_QUOTE, "serious")
                + mode % (2, "Awards", "The 8% hurdle is met with buy-backs.", EPS_QUOTE, "minor")
                + mode % (3, "Leases", "Lease commitments of £48.0m outrun the forty depots.",
                          "Lease commitments rose to £48.0m as forty new depots were opened in the year", "minor"))

    def inverter_ran(self, agent_id="e" * 16):
        self.main_launches("inverter")
        self.append(self.sub_path(agent_id), {"type": "user", "isSidechain": True, "message": {
            "role": "user", "content": "[inverter brief] Fixed by the harness."}})
        for name in BOTH:
            self.tool(self.sub_path(agent_id), "Read", {"file_path": self.doc(name)}, numbered(DOCS[name]))
        self.write("out/postmortem.md", self.good_postmortem())

    RESPONSES = ("## F1\nresponse: tripwire\nmetric: depots opened against the 60% bonus weight\n"
                 "threshold: more than forty depots in a year\ncheck: 2019 annual report, March 2020\n")

    def memo_denied_in_transcript(self, reason):
        self.tool(self.transcript, "Write", {"file_path": self.export + "/out/answer.md"},
                  "PreToolUse:Write hook error: [answer_gate.py]: " + reason, is_error=True)

    def test_while_the_memo_gate_denies_the_paycheck_gate_never_runs_or_logs(self):
        for n in range(2):  # nothing launched: inversion denies and short-circuits before incentives runs
            reason = self.denied(self.answer_gate())
            self.assertTrue(reason.startswith(MEMO_GATE))
            self.assertEqual(self.log_lines("memo_gate")[-1]["denials"], n)
            self.memo_denied_in_transcript(reason)
        self.assertEqual(self.log_lines("paycheck_gate"), [])
        self.assertEqual(os.listdir(self.hook_tmp), [])  # no temp files or subprocess copies

    def test_the_order_is_memo_gate_then_paycheck_gate_then_combined_allow(self):
        self.inverter_ran()
        self.launched(good_paymap())
        self.main_reads(*BOTH)
        # 1: responses missing. Inversion speaks; incentives does not run.
        self.assertIn("out/responses.md is not finished", self.denied(self.answer_gate()))
        self.assertEqual(self.log_lines("paycheck_gate"), [])
        # 2: responses done. Inversion allows; incentives now speaks.
        self.write("out/responses.md", self.RESPONSES)
        reason = self.denied(self.answer_gate())
        self.assertTrue(reason.startswith(GATE + " " + THIN))
        self.assertEqual(self.log_lines("memo_gate")[-1]["reason"], "responses_ok")
        self.assertEqual(self.log_lines("paycheck_gate")[-1]["kind"], "paychecks")
        # 3: paychecks done. Both allow and both carry instructions are combined into additionalContext.
        self.write("out/paychecks.md", paychecks(P1_CONFIRMED, P2_NOT_FOUND))
        out = self.answer_gate()
        self.allowed(out)
        ctx = out["hookSpecificOutput"]["additionalContext"]
        self.assertIn("inversion section", ctx)
        self.assertIn("judge management", ctx)
        self.assertEqual(self.log_lines("paycheck_gate")[-1]["reason"], "paychecks_ok")

    def test_both_allowing_without_context_is_silent(self):
        self.inverter_done()
        self.launched(None)
        self.assertIsNone(self.answer_gate())
        self.assertEqual(self.log_lines("memo_gate")[-1]["reason"], "no_postmortem")
        self.assertEqual(self.log_lines("paycheck_gate")[-1]["reason"], "no_paymap")

    def test_non_answer_writes_exit_silently_without_logging(self):
        for path in ("out/responses.md", "out/paychecks.md", "out/working.md"):
            self.assertIsNone(self.answer_gate(path=self.export + "/" + path))
        self.assertEqual(self.log_lines(), [])

    def test_paycheck_denials_do_not_use_up_the_memo_gates_limits(self):
        self.inverter_done()
        self.launched(good_paymap())
        self.main_reads(*BOTH)
        for _ in range(3):
            self.main_denied(self.denied(self.answer_gate()))
        self.allowed(self.answer_gate())  # paycheck gate at its limit
        self.inverter_ran()               # a postmortem appears: inversion still has all 3 response denials
        for n in range(3):
            self.assertIn("out/responses.md is not finished", self.denied(self.answer_gate()))
            self.assertEqual(self.log_lines("memo_gate")[-1]["denials"], n)

    def test_memo_gate_denials_hand_off_cleanly_to_paycheck_gate_at_launch_limit(self):
        seen = []
        for _ in range(11):
            out = self.answer_gate()
            if out and out["hookSpecificOutput"]["permissionDecision"] == "deny":
                reason = out["hookSpecificOutput"]["permissionDecisionReason"]
                if reason.startswith(MEMO_GATE):
                    seen.append("memo")
                    self.memo_denied_in_transcript(reason)
                elif reason.startswith(GATE):
                    seen.append("paycheck")
                    self.main_denied(reason)
            else:
                seen.append("through")
        self.assertEqual(seen, ["memo"] * 5 + ["paycheck"] * 5 + ["through"])
        self.assertEqual([l["denials"] for l in self.log_lines("paycheck_gate") if l["action"] == "deny"],
                         [0, 1, 2, 3, 4])
        self.assertEqual(self.log_lines("paycheck_gate")[-1]["reason"], "limit")

    def test_memo_gate_denials_hand_off_cleanly_at_third_responses_denial(self):
        self.inverter_ran()  # serious failure mode and no responses file
        for n in range(3):
            reason = self.denied(self.answer_gate())
            self.assertTrue(reason.startswith(MEMO_GATE))
            self.assertEqual(self.log_lines("memo_gate")[-1]["kind"], "responses")
            self.memo_denied_in_transcript(reason)
        self.assertEqual(self.log_lines("paycheck_gate"), [])
        # 4th call: inversion hits its responses limit and allows; paycheck gate immediately denies with 0 denials.
        reason = self.denied(self.answer_gate())
        self.assertTrue(reason.startswith(GATE))
        self.assertEqual(self.log_lines("memo_gate")[-1]["reason"], "limit")
        self.assertEqual((self.log_lines("paycheck_gate")[-1]["action"], self.log_lines("paycheck_gate")[-1]["denials"]),
                         ("deny", 0))

    def test_subagent_is_denied_once_without_spending_either_gates_limits(self):
        for agent_type in ("general-purpose", "incentives", "inverter"):
            reason = self.denied(self.answer_gate(agent_type=agent_type, agent_id=AGENT_ID))
            self.assertIn("Only the main agent writes out/answer.md", reason)
            self.assertNotIn(MEMO_GATE, reason)
            self.assertNotIn(GATE, reason)
        # Main agent still starts at 0 denials on inversion.
        self.assertTrue(self.denied(self.answer_gate()).startswith(MEMO_GATE))
        self.assertEqual(self.log_lines("memo_gate")[-1]["denials"], 0)

    def test_a_broken_first_gate_fails_open_and_lets_later_gates_run(self):
        os.chmod(os.path.join(self.export, ".claude", "hooks"), 0o755)
        with open(os.path.join(self.export, ".claude", "hooks", "broken.py"), "w") as f:
            f.write('GATE_HOOK = "broken_gate"\n'
                    'def check_gate(event):\n'
                    '    raise RuntimeError("boom")\n')
        cmd = "/usr/bin/python3 -I \"$CLAUDE_PROJECT_DIR/.claude/hooks/answer_gate.py\" broken incentives"
        # Next gate denies -> exit 0 so the denial takes effect, with broken's error on stderr.
        proc = self.answer_gate_proc(cmd=cmd)
        self.assertEqual(proc.returncode, 0)
        self.assertIn("RuntimeError: boom", proc.stderr)
        self.assertTrue(self.denied(self.out(proc)).startswith(GATE))
        # Next gate allows -> exit 1 (non-blocking error) so broken's failure is visible.
        self.launched(None)
        proc = self.answer_gate_proc(cmd=cmd)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("RuntimeError: boom", proc.stderr)
        self.assertEqual(proc.stdout.strip(), "")

    def test_adding_a_third_gate_needs_no_edit_to_existing_gates(self):
        os.chmod(os.path.join(self.export, ".claude", "hooks"), 0o755)
        with open(os.path.join(self.export, ".claude", "hooks", "third.py"), "w") as f:
            f.write('import os\n'
                    'GATE_HOOK = "third_gate"\n'
                    'def check_gate(event):\n'
                    '    if not os.path.isfile(os.path.join(os.environ["CLAUDE_PROJECT_DIR"], "out", "third.ok")):\n'
                    '        return ("deny", "Third gate: write out/third.ok first.")\n'
                    '    return ("allow", "Carry third check.")\n')
        cmd = "/usr/bin/python3 -I \"$CLAUDE_PROJECT_DIR/.claude/hooks/answer_gate.py\" inversion incentives third"
        self.inverter_done()
        self.launched(None)
        self.assertEqual(self.denied(self.answer_gate(cmd=cmd)), "Third gate: write out/third.ok first.")
        self.write("out/third.ok", "ok\n")
        out = self.answer_gate(cmd=cmd)
        self.allowed(out)
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], "Carry third check.")

    def test_neither_gates_messages_carry_the_others_prefix(self):
        self.assertNotIn(GATE, self.denied(self.memo_gate()))
        self.inverter_done()
        self.assertNotIn(MEMO_GATE, self.denied(self.gate()))
        self.launched(good_paymap())
        reason = self.denied(self.gate())
        for other in (MEMO_GATE, POSTMORTEM_CHECK, CHECK, "out/responses.md is not finished"):
            self.assertNotIn(other, reason)

    def test_costactivity_shared_hooks_survive_adding_a_third_gate(self):
        import sys
        sys.path.insert(0, REPO)
        from rig import costactivity
        repo = os.path.join(self.tmp, "gitrepo")
        os.makedirs(repo)
        env = dict(os.environ, HOME=self.home, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                   GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t.invalid",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t.invalid")

        def git(*args):
            return subprocess.run(["git"] + list(args), cwd=repo, env=env, capture_output=True, text=True, check=True).stdout.strip()

        git("init", "-q")
        shutil.copytree(HARNESS, os.path.join(repo, ".claude"))
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        base = git("rev-parse", "HEAD")

        # Simulate a future experiment adding a third gate to answer_gate.py in settings.json.
        with open(os.path.join(repo, ".claude", "hooks", "verdict_lint.py"), "w") as f:
            f.write('import json, os\n'
                    'GATE_HOOK = "verdict_gate"\n'
                    'def check_gate(event):\n'
                    '    path = os.environ.get("RIG_ADDITION_LOG")\n'
                    '    if path:\n'
                    '        open(path, "a").write(json.dumps({"event": "PreToolUse", "hook": GATE_HOOK, "action": "allow"}) + "\\n")\n'
                    '    return None\n')
        settings_path = os.path.join(repo, ".claude", "settings.json")
        with open(settings_path) as f:
            data = json.load(f)
        for g in data["hooks"]["PreToolUse"]:
            if g.get("matcher") == "Write|Edit|NotebookEdit":
                g["hooks"][0]["command"] += " verdict_lint"
        with open(settings_path, "w") as f:
            json.dump(data, f, indent=2)
        git("add", "-A")
        git("commit", "-q", "-m", "treat")
        treat = git("rev-parse", "HEAD")

        shared = costactivity.shared_hooks(repo, base, treat, env)
        expected_shared = {
            "inverter_prompt", "inverter_paths", "postmortem_check", "memo_gate", "order_hint",
            "incentives_prompt", "incentives_paths", "paymap_check", "paycheck_gate", "incentives_hint",
        }
        self.assertTrue(expected_shared <= shared["names"], (expected_shared - shared["names"], shared["not_shared"]))
        self.assertNotIn("verdict_gate", shared["names"])
        self.assertEqual(shared["events"], {"PreToolUse", "SessionStart", "SubagentStop"})


# ============================================================ hint, settings, agent file


class OrderHintTest(World):
    def test_hint_gives_the_order_and_the_paychecks_format(self):
        out = self.out(self.run_hook("order", self.base_event("SessionStart", source="startup")))
        text = out["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "SessionStart")
        for word in ("incentives", "inverter", "either order", "out/paymap.md", "out/responses.md", "out/paychecks.md",
                     "out/answer.md", "## P1", "finding: confirmed", "finding: refuted", "finding: not found",
                     "evidence:", "looked_in:"):
            self.assertIn(word, text)
        order = [text.index(w) for w in ("read the documents", "launch the `incentives`",
                                         "Then write out/responses.md", "only then out/answer.md")]
        self.assertEqual(order, sorted(order))
        for prefix in (GATE, MEMO_GATE, CHECK):
            self.assertNotIn(prefix, text)
        self.assertLess(len(text), 10000)  # Claude Code's cap for one hook's context
        self.assertEqual([(l["hook"], l["action"]) for l in self.log_lines()], [("incentives_hint", "context")])

    def test_both_hints_are_given_each_by_its_own_entry(self):
        event = self.base_event("SessionStart", source="startup")
        self.out(self.run_hook("hint", event))
        self.out(self.run_hook("order", event))
        self.assertEqual([l["hook"] for l in self.log_lines()], ["order_hint", "incentives_hint"])

    def test_no_hint_and_no_log_outside_a_run(self):
        os.remove(os.path.join(self.export, "TASK.md"))
        proc = self.run_hook("order", self.base_event("SessionStart", source="startup"))
        self.assertEqual((proc.returncode, proc.stdout.strip(), self.log_lines()), (0, "", []))


class SettingsTest(unittest.TestCase):
    def setUp(self):
        with open(SETTINGS) as f:
            self.settings = json.load(f)

    def groups(self, event):
        return [g for g in self.settings["hooks"][event] if "incentives.py" in g["hooks"][0]["command"]]

    def test_one_entry_per_hook_with_isolated_python(self):
        found = {}
        for event in self.settings["hooks"]:
            for group in self.groups(event):
                [hook] = group["hooks"]
                self.assertTrue(hook["command"].startswith(
                    "/usr/bin/python3 -I \"$CLAUDE_PROJECT_DIR/.claude/hooks/incentives.py\" "), hook["command"])
                found[hook["command"].split()[-1]] = (event, group.get("matcher"))
        self.assertEqual(found, {"brief": ("PreToolUse", "Agent|Task"), "limits": ("PreToolUse", "*"),
                                 "paymap": ("SubagentStop", "incentives"), "order": ("SessionStart", None)})

    def test_unified_settings_entries_and_order(self):
        hooks = self.settings["hooks"]

        def entries(event):
            return [(g.get("matcher"), [(h["type"], h["command"], h["timeout"]) for h in g["hooks"]]) for g in hooks[event]]

        def cmd(script, args, timeout):
            suffix = (" " + args) if args else ""
            return [("command", "/usr/bin/python3 -I \"$CLAUDE_PROJECT_DIR/.claude/hooks/%s\"%s" % (script, suffix), timeout)]

        self.assertEqual(entries("SessionStart"), [
            (None, cmd("inversion.py", "hint", 30)),
            (None, cmd("incentives.py", "order", 30)),
            (None, cmd("moat.py", "order", 30)),
        ])
        self.assertEqual(entries("PreToolUse"), [
            ("Agent|Task", cmd("inversion.py", "prompt", 30)),
            ("*", cmd("inversion.py", "paths", 30)),
            ("Agent|Task", cmd("incentives.py", "brief", 30)),
            ("*", cmd("incentives.py", "limits", 30)),
            ("Agent|Task", cmd("moat.py", "brief", 30)),
            ("*", cmd("moat.py", "limits", 30)),
            ("Write|Edit|NotebookEdit", cmd("answer_gate.py", "inversion incentives moat", 120)),
        ])
        self.assertEqual(entries("SubagentStop"), [
            ("inverter", cmd("inversion.py", "check", 60)),
            ("incentives", cmd("incentives.py", "paymap", 60)),
            ("moat", cmd("moat.py", "moatmap", 60)),
        ])
        self.assertEqual(entries("Stop"), [
            (None, cmd("read_before_stop.py", "", 60)),
        ])
        self.assertEqual(sorted(hooks), ["PreToolUse", "SessionStart", "Stop", "SubagentStop"])
        self.assertEqual(self.settings["sandbox"], {"filesystem": {"denyWrite": [
            "./out/postmortem.md", "./out/answer.md", "./out/paymap.md", "./out/moatmap.md"]}})

    def test_sandbox_denies_bash_writes_to_the_pay_map(self):
        self.assertIn("./out/paymap.md", self.settings["sandbox"]["filesystem"]["denyWrite"])

    def test_agent_file(self):
        with open(os.path.join(HARNESS, "agents", "incentives.md"), encoding="utf-8") as f:
            text = f.read()
        head = text.split("---")[1]
        self.assertIn("name: incentives", head)
        self.assertRegex(head, r"(?m)^tools: Read, Write$")
        self.assertRegex(head, r"(?m)^omitClaudeMd: true$")
        self.assertNotIn("model:", head)
        self.assertNotIn("hooks:", head)  # frontmatter hooks never fire under -p
        for needle in ("out/paymap.md", "out/paychecks.md", "2 and 5", "word for word", "## P1: ", "metric:", "source:",
                       "pays_for:", "look_for:", "Invented example", "what they are paid to do, not by what they say"):
            self.assertIn(needle, text)
        self.assertNotIn("research", text)  # it has no research tool


class InterpreterIsolationTest(World):
    def test_module_planted_beside_the_hook_is_not_imported(self):
        os.chmod(os.path.join(self.export, ".claude", "hooks"), 0o755)
        with open(os.path.join(self.export, ".claude", "hooks", "json.py"), "w") as f:
            f.write("import sys; sys.stderr.write('PLANTED RAN\\n'); sys.exit(0)\n")
        proc = self.run_hook("brief", self.pretool("Agent", {"subagent_type": "incentives", "prompt": "p"}))
        self.assertNotIn("PLANTED RAN", proc.stderr)
        self.assertIn("updatedInput", proc.stdout)
        # And answer_gate.py loads gate modules without putting .claude/hooks on sys.path.
        proc = self.run_hook("answer_gate", self.pretool("Write", {"file_path": self.export + "/out/answer.md"}))
        self.assertNotIn("PLANTED RAN", proc.stderr)
        self.assertIn(MEMO_GATE, proc.stdout)


if __name__ == "__main__":
    unittest.main()
