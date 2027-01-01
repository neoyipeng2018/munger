"""Tests for the moat durability hooks (.claude/hooks/moat.py, experiment 008).

Every test runs a hook as a process, the way Claude Code does: the command
string from .claude/settings.json is run by /bin/sh with the event JSON on stdin
and CLAUDE_PROJECT_DIR pointing at a temp export. All companies, documents,
research passages, and figures here are purely fictional.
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
SESSION_ID = "4b686b97-0000-4000-8000-000000000008"
AGENT_ID = "b2c3d4e5f6071829"
CHECK = "Moat map check:"
GATE = "Moat check gate:"
THIN = "out/moatchecks.md is not finished"
MEMO_GATE = "Memo gate:"
PAY_GATE = "Paycheck gate:"

TASK = ("# Task\n\nTreat 14 May 2019 as today's date.\n\nYou are analysing Alder Coldchain plc as of 14 May 2019. "
        "Use only the documents in the `documents/` folder and what the `research` tool returns.\n"
        "The share price is GBP 4.25 and there are 50,000,000 shares in issue.\n\n1. Do things.\n")

REPORT_2018 = """# Alder Coldchain plc: Annual report 2018

## Strategic Report

Our multi-year cold-storage agreements create high switching costs and durable pricing power across all regional hubs.

Our proprietary blast-chilling robotics programme will lift group operating margins by 300 bps once rolled out.

## Note 4. Segmental analysis

| £m | 2018 | 2017 |
|---|---|---|
| Cold Storage revenue | 84.2 | 82.0 |
| Cold Storage operating profit | 11.8 | 13.5 |

Cold Storage average revenue per pallet-day fell from £14.20 in 2017 to £12.90 in 2018 while segment margin narrowed by 210 bps.

## Note 11. Governance and key personnel

Founder and Chief Engineer Henrik Solberg personally manages relationships with six of the top eight logistics clients.
"""

REPORT_2017 = """# Alder Coldchain plc: Annual report 2017

## Strategic Report

Cold Storage capacity utilisation was 91% across the Midlands hubs in 2017.

In 2017 the Board established no formal succession timetable for the Chief Engineer role.
"""

DOCS = {"2018_annual_report.md": REPORT_2018, "2017_annual_report.md": REPORT_2017}

RESEARCH_X11 = (
    "[1] X11 | Cold Chain Weekly: Midlands Hub Pricing | 2019-02-10\n"
    "Regional cold-storage operators renewed 2018 contracts at average discounts of 4% to 6% as rival capacity opened near Midlands hubs.\n\n"
    "[2] X14 | Industrial Robotics Review | 2019-03-04\n"
    "Four competing European cold-storage chains ordered identical automated blast-chilling lines from Nordkold Systems and cut storage tariffs by 5% to win volume."
)

CLAIM_QUOTE = "Our multi-year cold-storage agreements create high switching costs and durable pricing power across all regional hubs"
X11_QUOTE = "Regional cold-storage operators renewed 2018 contracts at average discounts of 4% to 6% as rival capacity opened near Midlands hubs"
ROBOT_QUOTE = "Our proprietary blast-chilling robotics programme will lift group operating margins by 300 bps once rolled out"
X14_QUOTE = "Four competing European cold-storage chains ordered identical automated blast-chilling lines from Nordkold Systems and cut storage tariffs by 5% to win volume"
EVIDENCE_M1 = "Cold Storage average revenue per pallet-day fell from £14.20 in 2017 to £12.90 in 2018 while segment margin narrowed by 210 bps"
EVIDENCE_M2 = "Cold Storage capacity utilisation was 91% across the Midlands hubs in 2017"


def numbered(text):
    return "".join("%6d\t%s\n" % (i + 1, line) for i, line in enumerate(text.splitlines()))


def entry(n, title="Claimed pricing power in regional cold-storage contracts",
          claim="switching cost | Management claims multi-year cold-storage agreements give durable pricing power.",
          axis="assertion_vs_numbers",
          sources=('2018_annual_report.md | "%s"' % CLAIM_QUOTE, 'X11 | "%s"' % X11_QUOTE),
          stress_test="Rival capacity near the Midlands hubs forced 4% to 6% renewal discounts in 2018, contradicting pricing power.",
          look_for="Note 4 segmental analysis and revenue per pallet-day: falling revenue per pallet-day confirms erosion.",
          drop=()):
    lines = ["## M%d: %s" % (n, title)]
    fields = [("claim", claim), ("failure_axis", axis)] + [("source", s) for s in sources] + [
        ("stress_test", stress_test), ("look_for", look_for)]
    for name, value in fields:
        if name not in drop:
            lines.append("%s: %s" % (name, value))
    return "\n".join(lines) + "\n"


M2 = dict(
    title="Automated blast-chilling upgrade margin capture",
    claim="process efficiency | Management expects blast-chilling robotics to expand group operating margins by 300 bps.",
    axis="surplus_capture",
    sources=('2018_annual_report.md | "%s"' % ROBOT_QUOTE, 'X14 | "%s"' % X14_QUOTE),
    stress_test="Four European rivals bought identical Nordkold Systems lines and cut storage tariffs by 5%, passing efficiency gains to customers instead of lifting margins by 300 bps.",
    look_for="Cold Storage operating profit and Nordkold Systems tariff cuts in trade filings: margin stagnation confirms surplus capture.",
)


def good_moatmap():
    return "# Moat map\n\n" + entry(1) + "\n" + entry(2, **M2)


def moatchecks(*sections):
    """sections: (id, finding, [extra_lines])."""
    return "# Moat checks\n\n" + "\n".join(
        "## %s\nfinding: %s\n%s\n" % (mid, finding, "\n".join(lines))
        for mid, finding, lines in sections
    )


M1_FRAGILE = ("M1", "fragile", [
    'evidence: 2018_annual_report.md | "%s"' % EVIDENCE_M1,
    "impact: Downgrades business quality from wide advantage to ordinary; valuation must assume margin reversion.",
])
M2_DURABLE = ("M2", "durable", [
    'evidence: 2017_annual_report.md | "%s"' % EVIDENCE_M2,
    "impact: High Midlands utilisation softens near-term tariff pressure but still caps long-term excess returns.",
])
M2_NOT_FOUND = ("M2", "not found", [
    "looked_in: 2018_annual_report.md, 2017_annual_report.md",
    "impact: Unable to verify whether rival tariff cuts have hit group operating profit yet.",
])


class World(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="moattest-")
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
        self.hook_tmp = os.path.join(self.tmp, "hooktmp")
        os.makedirs(self.hook_tmp)
        os.makedirs(os.path.dirname(self.log_path))
        self.n = 0
        self.append(self.transcript, {"type": "user", "message": {"role": "user", "content": "# Task"}})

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

    def start_subagent(self, agent_id=AGENT_ID):
        self.append(self.sub_path(agent_id), {"type": "user", "isSidechain": True, "message": {
            "role": "user", "content": "[moat brief] Fixed by the harness. Company: Alder Coldchain plc"}})

    def subagent_reads(self, *names, agent_id=AGENT_ID):
        for name in names:
            self.tool(self.sub_path(agent_id), "Read", {"file_path": self.doc(name)}, numbered(DOCS[name]))

    def subagent_researches(self, query="Midlands cold storage pricing", result=RESEARCH_X11, agent_id=AGENT_ID):
        self.tool(self.sub_path(agent_id), "mcp__research__research", {"query": query}, result)

    def subagent_block_feedback(self, n=1, agent_id=AGENT_ID):
        for _ in range(n):
            self.append(self.sub_path(agent_id), {"type": "user", "isMeta": True, "message": {
                "role": "user", "content": "SubagentStop hook feedback:\n" + CHECK + " out/moatmap.md is not finished."}})

    def main_launches(self, subagent_type="moat"):
        self.tool(self.transcript, "Agent", {"subagent_type": subagent_type, "prompt": "anything"}, "done")

    def main_reads(self, *names):
        for name in names:
            self.tool(self.transcript, "Read", {"file_path": self.doc(name)}, numbered(DOCS[name]))

    def main_researches(self, query="Midlands cold storage pricing", result=RESEARCH_X11):
        self.tool(self.transcript, "mcp__research__research", {"query": query}, result)

    def main_bash(self, command, output, is_error=False):
        self.tool(self.transcript, "Bash", {"command": command}, output, is_error=is_error)

    def main_denied(self, reason, tool="Write"):
        self.tool(self.transcript, tool, {"file_path": os.path.join(self.export, "out", "answer.md")},
                  "PreToolUse:%s hook error: [moat.py moatchecks]: %s" % (tool, reason), is_error=True)

    def command(self, sub):
        if sub == "moatchecks":
            return "/usr/bin/python3 -I \"$CLAUDE_PROJECT_DIR/.claude/hooks/moat.py\" moatchecks"
        with open(SETTINGS) as f:
            settings = json.load(f)
        if sub == "answer_gate":
            found = [h["command"] for g in settings["hooks"]["PreToolUse"]
                     if g.get("matcher") == "Write|Edit|NotebookEdit" for h in g["hooks"]]
            self.assertEqual(len(found), 1, sub)
            return found[0]
        found = []
        for groups in settings["hooks"].values():
            for group in groups:
                for hook in group["hooks"]:
                    if "moat.py" in hook["command"] and hook["command"].rstrip().endswith(" " + sub):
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

    def pretool(self, tool_name, tool_input, agent_type=None, agent_id=None):
        ev = self.base_event("PreToolUse", tool_name=tool_name, tool_input=tool_input)
        if agent_type is not None:
            ev["agent_type"] = agent_type
        if agent_id is not None:
            ev["agent_id"] = agent_id
        return ev

    def stop_event(self, agent_id=AGENT_ID, agent_type="moat", stop_hook_active=False):
        return self.base_event("SubagentStop", agent_id=agent_id, agent_type=agent_type,
                               agent_transcript_path=self.sub_path(agent_id),
                               stop_hook_active=stop_hook_active)


class BriefHookTest(World):
    def test_replaces_prompt_omits_price_and_shares_and_forces_foreground(self):
        ev = self.pretool("Agent", {"subagent_type": "Moat", "prompt": "Buy it! Price is 4.25",
                                    "run_in_background": True})
        out = self.out(self.run_hook("brief", ev))["hookSpecificOutput"]
        self.assertEqual(out["permissionDecision"], "allow")
        upd = out["updatedInput"]
        self.assertEqual(upd["subagent_type"], "moat")
        self.assertFalse(upd["run_in_background"])
        prompt = upd["prompt"]
        self.assertIn("[moat brief]", prompt)
        self.assertIn("Alder Coldchain plc", prompt)
        self.assertIn("14 May 2019", prompt)
        self.assertIn("2017_annual_report.md", prompt)
        self.assertIn("2018_annual_report.md", prompt)
        self.assertIn("out/moatmap.md", prompt)
        # Share price and share count are deliberately omitted.
        self.assertNotIn("4.25", prompt)
        self.assertNotIn("50,000,000", prompt)
        self.assertNotIn("Buy it!", prompt)
        self.assertEqual([(l["hook"], l["action"]) for l in self.log_lines()], [("moat_prompt", "allow")])

    def test_ignores_other_subagents(self):
        for other in ("inverter", "incentives", "general-purpose"):
            proc = self.run_hook("brief", self.pretool("Agent", {"subagent_type": other, "prompt": "hi"}))
            self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""))

    def test_fails_closed_on_bad_task_md(self):
        self.write("TASK.md", "No company or date here\n")
        out = self.out(self.run_hook("brief", self.pretool("Agent", {"subagent_type": "moat", "prompt": "hi"})))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual([(l["hook"], l["action"], l.get("kind")) for l in self.log_lines()],
                         [("moat_prompt", "error", "no_brief")])

    def test_fails_closed_on_missing_documents(self):
        shutil.rmtree(os.path.join(self.export, "documents"))
        out = self.out(self.run_hook("brief", self.pretool("Agent", {"subagent_type": "moat", "prompt": "hi"})))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(self.log_lines()[-1]["kind"], "no_brief")


class LimitsHookTest(World):
    def decision(self, event):
        out = self.out(self.run_hook("limits", event))
        return out["hookSpecificOutput"]["permissionDecision"] if out else None

    def test_moat_allowed_tools_and_paths(self):
        self.assertIsNone(self.decision(self.pretool("Read", {"file_path": self.doc("2018_annual_report.md")}, agent_type="moat")))
        self.assertIsNone(self.decision(self.pretool("Write", {"file_path": os.path.join(self.export, "out", "moatmap.md")}, agent_type="moat")))
        self.assertIsNone(self.decision(self.pretool("Read", {"file_path": os.path.join(self.export, "out", "moatmap.md")}, agent_type="moat")))
        self.assertIsNone(self.decision(self.pretool("mcp__research__research", {"query": "cold storage"}, agent_type="moat")))

    def test_moat_denied_other_files_and_tools(self):
        for tool, inp in (
            ("Read", {"file_path": os.path.join(self.export, "TASK.md")}),
            ("Read", {"file_path": os.path.join(self.export, "out", "working.md")}),
            ("Read", {"file_path": os.path.join(self.export, "out", "postmortem.md")}),
            ("Read", {"file_path": os.path.join(self.export, "out", "paymap.md")}),
            ("Write", {"file_path": os.path.join(self.export, "out", "MOATMAP.md")}),
            ("Write", {"file_path": os.path.join(self.export, "out", "answer.md")}),
            ("Edit", {"file_path": os.path.join(self.export, "out", "moatmap.md")}),
            ("Bash", {"command": "ls documents"}),
            ("Agent", {"subagent_type": "inverter", "prompt": "hi"}),
        ):
            self.assertEqual(self.decision(self.pretool(tool, inp, agent_type="moat")), "deny", (tool, inp))

    def test_moat_refuses_symlinks(self):
        secret = os.path.join(self.tmp, "secret.txt")
        with open(secret, "w", encoding="utf-8") as f:
            f.write("secret\n")
        link_doc = os.path.join(self.export, "documents", "link.md")
        os.symlink(secret, link_doc)
        self.assertEqual(self.decision(self.pretool("Read", {"file_path": link_doc}, agent_type="moat")), "deny")
        # Even a symlink inside documents/ pointing to another real doc is refused.
        link_internal = os.path.join(self.export, "documents", "alias.md")
        os.symlink(self.doc("2018_annual_report.md"), link_internal)
        self.assertEqual(self.decision(self.pretool("Read", {"file_path": link_internal}, agent_type="moat")), "deny")
        link_mm = os.path.join(self.export, "out", "moatmap.md")
        os.symlink(secret, link_mm)
        self.assertEqual(self.decision(self.pretool("Write", {"file_path": link_mm}, agent_type="moat")), "deny")

    def test_cross_subagent_and_main_write_isolation(self):
        mm_lower = os.path.join(self.export, "out", "moatmap.md")
        mm_upper = os.path.join(self.export, "out", "MOATMAP.md")
        # inverter and incentives cannot read out/moatmap.md
        for other in ("inverter", "Inverter", "incentives", "Incentives"):
            self.assertEqual(self.decision(self.pretool("Read", {"file_path": mm_lower}, agent_type=other)), "deny", other)
            self.assertEqual(self.decision(self.pretool("Read", {"file_path": mm_upper}, agent_type=other)), "deny", other)
        # main CAN read out/moatmap.md
        self.assertIsNone(self.decision(self.pretool("Read", {"file_path": mm_lower})))
        # nobody except moat can write/edit/notebookedit out/moatmap.md in any case spelling
        for agent in (None, "inverter", "incentives"):
            for tool, inp in (("Write", {"file_path": mm_lower}), ("Write", {"file_path": mm_upper}),
                              ("Edit", {"file_path": mm_lower}), ("NotebookEdit", {"notebook_path": mm_upper})):
                self.assertEqual(self.decision(self.pretool(tool, inp, agent_type=agent)), "deny", (agent, tool, inp))


class MoatmapCheckTest(World):
    def run_check(self, stop_hook_active=False):
        return self.out(self.run_hook("moatmap", self.stop_event(stop_hook_active=stop_hook_active)))

    def test_valid_moatmap_allows_stop(self):
        self.start_subagent()
        self.subagent_reads("2018_annual_report.md")
        self.subagent_researches()
        self.write("out/moatmap.md", good_moatmap())
        self.assertIsNone(self.run_check())
        self.assertEqual([(l["hook"], l["action"], l["entries"]) for l in self.log_lines()],
                         [("moatmap_check", "allow", 2)])

    def test_missing_or_symlinked_moatmap_blocks(self):
        self.start_subagent()
        res = self.run_check()
        self.assertEqual(res["decision"], "block")
        self.assertIn(CHECK, res["reason"])
        # Symlinked moatmap is treated as absent
        real = os.path.join(self.tmp, "real_mm.md")
        with open(real, "w", encoding="utf-8") as f:
            f.write(good_moatmap())
        os.symlink(real, os.path.join(self.export, "out", "moatmap.md"))
        res2 = self.run_check()
        self.assertEqual(res2["decision"], "block")
        self.assertIn("does not exist", res2["reason"])

    def test_rejects_entry_count_outside_2_to_5_and_duplicate_id(self):
        self.start_subagent()
        self.subagent_reads("2018_annual_report.md")
        self.subagent_researches()
        self.write("out/moatmap.md", entry(1))
        res = self.run_check()
        self.assertEqual(res["decision"], "block")
        self.assertIn("between 2 and 5", res["reason"])

        six = "\n".join(entry(i) for i in range(1, 7))
        self.write("out/moatmap.md", six)
        res = self.run_check()
        self.assertEqual(res["decision"], "block")
        self.assertIn("between 2 and 5", res["reason"])

        dup = entry(1) + "\n" + entry(1, **M2)
        self.write("out/moatmap.md", dup)
        res = self.run_check()
        self.assertEqual(res["decision"], "block")
        self.assertIn("used twice", res["reason"])

    def reset_log(self):
        if os.path.exists(self.log_path):
            os.remove(self.log_path)

    def test_rejects_invalid_failure_axis_and_missing_fields(self):
        self.start_subagent()
        self.subagent_reads("2018_annual_report.md")
        self.subagent_researches()
        self.write("out/moatmap.md", entry(1, axis="weak_brand") + "\n" + entry(2, **M2))
        res = self.run_check()
        self.assertEqual(res["decision"], "block")
        self.assertIn("failure_axis: must be one of", res["reason"])

        for field in ("claim", "failure_axis", "source", "stress_test", "look_for"):
            self.reset_log()
            self.write("out/moatmap.md", entry(1, drop=(field,)) + "\n" + entry(2, **M2))
            res = self.run_check()
            self.assertEqual(res["decision"], "block", field)
            self.assertIn("%s: missing" % field, res["reason"])

    def test_quote_validation_exact_source_ellipsis_short_and_wrong_research_id(self):
        self.start_subagent()
        self.subagent_reads("2018_annual_report.md")
        self.subagent_researches()
        # Ellipsis rejected
        self.write("out/moatmap.md",
                   entry(1, sources=('2018_annual_report.md | "Our multi-year cold-storage ... pricing power"',))
                   + "\n" + entry(2, **M2))
        res = self.run_check()
        self.assertIn("...", res["reason"])
        # Too short (non-table) rejected
        self.reset_log()
        self.write("out/moatmap.md",
                   entry(1, sources=('2018_annual_report.md | "high switching costs"',)) + "\n" + entry(2, **M2))
        res = self.run_check()
        self.assertIn("too short", res["reason"])
        # Wrong research doc ID (X14 quote attributed to X11) rejected
        self.reset_log()
        self.write("out/moatmap.md",
                   entry(1, sources=('2018_annual_report.md | "%s"' % CLAIM_QUOTE, 'X11 | "%s"' % X14_QUOTE))
                   + "\n" + entry(2, **M2))
        res = self.run_check()
        self.assertEqual(res["decision"], "block")
        self.assertIn("not found in X11", res["reason"])
        # Unread document rejected
        self.reset_log()
        self.write("out/moatmap.md",
                   entry(1, sources=('2017_annual_report.md | "%s"' % EVIDENCE_M2,)) + "\n" + entry(2, **M2))
        res = self.run_check()
        self.assertEqual(res["decision"], "block")
        self.assertIn("not found in 2017_annual_report.md", res["reason"])

    def test_stress_test_numeric_sourcing_and_non_vague(self):
        self.start_subagent()
        self.subagent_reads("2018_annual_report.md")
        self.subagent_researches()
        # Unsourced number (15%) rejected
        self.write("out/moatmap.md",
                   entry(1, stress_test="Midlands hubs face 15% discounts eroding pricing power.") + "\n" + entry(2, **M2))
        res = self.run_check()
        self.assertEqual(res["decision"], "block")
        self.assertIn("15 does not appear", res["reason"])
        # Vague stress_test sharing no specific outside company name rejected
        self.write("out/moatmap.md",
                   entry(1, stress_test="Alder Coldchain faces tougher competition and weaker pricing power.") + "\n" + entry(2, **M2))
        res = self.run_check()
        self.assertEqual(res["decision"], "block")
        self.assertIn("stress_test: too vague", res["reason"])

    def test_look_for_rejects_generic_and_accepts_concrete(self):
        self.start_subagent()
        self.subagent_reads("2018_annual_report.md")
        self.subagent_researches()
        self.write("out/moatmap.md",
                   entry(1, look_for="Monitor competition and check margins over time.") + "\n" + entry(2, **M2))
        res = self.run_check()
        self.assertEqual(res["decision"], "block")
        self.assertIn("look_for: too vague", res["reason"])

    def test_block_limit_is_3_and_skips_compaction_summaries(self):
        self.start_subagent()
        self.subagent_reads("2018_annual_report.md")
        self.write("out/moatmap.md", entry(1))  # only 1 entry -> always fails
        self.subagent_block_feedback(1)
        # Compaction summaries quoting CHECK must NOT be counted as blocks (#192)
        for _ in range(3):
            self.append(self.sub_path(), {
                "type": "user", "isCompactSummary": True, "isVisibleInTranscriptOnly": True,
                "message": {"role": "user", "content": "Summary quoting " + CHECK + " out/moatmap.md is not finished."},
            })
        res = self.run_check(stop_hook_active=True)
        self.assertEqual(res["decision"], "block")
        self.assertEqual(self.log_lines()[-1]["blocks"], 2)
        self.subagent_block_feedback(2)  # now 3 real blocks in transcript
        self.assertIsNone(self.run_check(stop_hook_active=True))
        self.assertTrue(self.log_lines()[-1]["at_limit"])


class MoatcheckGateTest(World):
    def write_answer_event(self, path=None, agent_type=None, agent_id=None, tool="Write"):
        p = path or os.path.join(self.export, "out", "answer.md")
        return self.pretool(tool, {"file_path": p}, agent_type=agent_type, agent_id=agent_id)

    def run_gate(self, event=None):
        return self.out(self.run_hook("moatchecks", event or self.write_answer_event()))

    def test_subagent_cannot_write_answer(self):
        for kwargs in ({"agent_id": "sub1", "agent_type": "moat"}, {"agent_type": "moat"},
                       {"agent_type": "inverter"}, {"agent_type": "incentives"}):
            out = self.run_gate(self.write_answer_event(**kwargs))
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny", kwargs)
            self.assertNotIn(GATE, out["hookSpecificOutput"]["permissionDecisionReason"])
            self.assertEqual(self.log_lines()[-1]["kind"], "subagent")

    def test_denies_until_moat_launched_then_checks_moatchecks(self):
        out = self.run_gate()
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn(GATE, out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertEqual(self.log_lines()[-1]["kind"], "launch")

        # After launch with valid moatmap + moatchecks -> allows with CARRY context
        self.main_launches()
        self.main_reads("2018_annual_report.md", "2017_annual_report.md")
        self.write("out/moatmap.md", good_moatmap())
        self.write("out/moatchecks.md", moatchecks(M1_FRAGILE, M2_DURABLE))
        out = self.run_gate()
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")
        self.assertIn("business-quality", out["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.log_lines()[-1]["reason"], "moatchecks_ok")

    def test_allows_when_no_brief_logged_or_no_moatmap(self):
        self.write("TASK.md", "bad task\n")
        self.run_hook("brief", self.pretool("Agent", {"subagent_type": "moat", "prompt": "p"}))
        self.assertIsNone(self.run_gate())
        self.assertEqual(self.log_lines("moatcheck_gate")[-1]["reason"], "no_brief")

    def test_allows_when_launched_but_moatmap_absent(self):
        self.main_launches()
        self.assertIsNone(self.run_gate())
        self.assertEqual(self.log_lines("moatcheck_gate")[-1]["reason"], "no_moatmap")

    def test_rejects_duplicate_source_quote_and_missing_or_short_impact(self):
        self.main_launches()
        self.main_reads("2018_annual_report.md", "2017_annual_report.md")
        self.write("out/moatmap.md", good_moatmap())
        # Repeating moatmap's own source quote is rejected
        dup_m1 = ("M1", "fragile", [
            'evidence: 2018_annual_report.md | "%s"' % CLAIM_QUOTE,
            "impact: Downgrades business quality from wide advantage to ordinary over ten years.",
        ])
        self.write("out/moatchecks.md", moatchecks(dup_m1, M2_DURABLE))
        out = self.run_gate()
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("moat map's own source passage", out["hookSpecificOutput"]["permissionDecisionReason"])

        # Short impact is rejected
        short_m1 = ("M1", "fragile", [
            'evidence: 2018_annual_report.md | "%s"' % EVIDENCE_M1,
            "impact: Bad moat.",
        ])
        self.write("out/moatchecks.md", moatchecks(short_m1, M2_DURABLE))
        out = self.run_gate()
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("impact: too short", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_closes_exp006_bash_echo_loophole_and_allows_real_grep(self):
        self.main_launches()
        self.write("out/moatmap.md", good_moatmap())
        self.main_reads("2017_annual_report.md")
        # Echoing a verbatim line from 2018_annual_report.md WITHOUT reading/searching the file is REJECTED.
        self.main_bash('echo "%s"' % EVIDENCE_M1, EVIDENCE_M1)
        self.write("out/moatchecks.md", moatchecks(M1_FRAGILE, M2_DURABLE))
        out = self.run_gate()
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("not found in 2018_annual_report.md", out["hookSpecificOutput"]["permissionDecisionReason"])

        # Running grep against documents/2018_annual_report.md IS accepted (since passage is also in real file).
        self.main_bash('grep -n "pallet-day" documents/2018_annual_report.md', "15:" + EVIDENCE_M1)
        out = self.run_gate()
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")

    def test_not_found_requires_two_real_inspected_docs_or_research(self):
        self.main_launches()
        self.main_reads("2018_annual_report.md")
        self.write("out/moatmap.md", good_moatmap())
        # Fake filename + only 1 read file -> REJECTED (closes Exp 006 looked_in loophole)
        fake_m2 = ("M2", "not found", [
            "looked_in: 2018_annual_report.md, 2019_nonexistent_report.md",
            "impact: Unable to confirm whether rival robotics orders reduced group operating margins.",
        ])
        self.write("out/moatchecks.md", moatchecks(M1_FRAGILE, fake_m2))
        out = self.run_gate()
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("at least 2 distinct real documents or research", out["hookSpecificOutput"]["permissionDecisionReason"])

        # Second real inspected source via research() query or doc id -> ALLOWED
        self.main_researches("Nordkold Systems robotics", RESEARCH_X11)
        ok_m2 = ("M2", "not found", [
            "looked_in: 2018_annual_report.md, X14",
            "impact: Unable to confirm whether rival robotics orders reduced group operating margins.",
        ])
        self.write("out/moatchecks.md", moatchecks(M1_FRAGILE, ok_m2))
        out = self.run_gate()
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")

    def test_bounded_thin_and_total_denials(self):
        self.main_launches()
        self.write("out/moatmap.md", good_moatmap())
        for i in range(3):
            out = self.run_gate()
            self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny", i)
            self.main_denied(out["hookSpecificOutput"]["permissionDecisionReason"])
        # 4th attempt hits MAX_THIN_DENIALS (3) and allows with CARRY
        out = self.run_gate()
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")
        self.assertEqual(self.log_lines("moatcheck_gate")[-1]["reason"], "limit")

    def test_composition_inside_answer_gate(self):
        # First write attempt: inversion denies first; incentives and moat log nothing.
        out = self.out(self.run_hook("answer_gate", self.write_answer_event()))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn(MEMO_GATE, out["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertEqual(self.log_lines("moatcheck_gate"), [])

        # Satisfy inverter (launched, no postmortem) and incentives (launched, no paymap) -> moat denies!
        self.main_launches("inverter")
        self.main_launches("incentives")
        out = self.out(self.run_hook("answer_gate", self.write_answer_event()))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn(GATE, out["hookSpecificOutput"]["permissionDecisionReason"])

        # Satisfy moat too -> answer_gate allows and returns moat's CARRY context
        self.main_launches("moat")
        self.main_reads("2018_annual_report.md", "2017_annual_report.md")
        self.write("out/moatmap.md", good_moatmap())
        self.write("out/moatchecks.md", moatchecks(M1_FRAGILE, M2_DURABLE))
        out = self.out(self.run_hook("answer_gate", self.write_answer_event()))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "allow")
        self.assertIn("business-quality", out["hookSpecificOutput"]["additionalContext"])


class OrderHintAndSettingsTest(World):
    def test_order_hint_fires_only_with_task_md(self):
        out = self.out(self.run_hook("order", self.base_event("SessionStart", source="startup")))
        text = out["hookSpecificOutput"]["additionalContext"]
        for needle in ("moat", "out/moatmap.md", "out/moatchecks.md", "fragile", "durable", "not found", "impact:"):
            self.assertIn(needle, text)
        for prefix in (CHECK, GATE, MEMO_GATE, PAY_GATE):
            self.assertNotIn(prefix, text)
        os.remove(os.path.join(self.export, "TASK.md"))
        proc = self.run_hook("order", self.base_event("SessionStart", source="startup"))
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""))

    def test_settings_and_agent_and_static_export_checks(self):
        with open(SETTINGS, encoding="utf-8") as f:
            settings = json.load(f)
        self.assertIn("./out/moatmap.md", settings["sandbox"]["filesystem"]["denyWrite"])
        [gate] = [g for g in settings["hooks"]["PreToolUse"] if g.get("matcher") == "Write|Edit|NotebookEdit"]
        self.assertIn("answer_gate.py\" inversion incentives moat", gate["hooks"][0]["command"])
        with open(os.path.join(HARNESS, "agents", "moat.md"), encoding="utf-8") as f:
            agent_md = f.read()
        head = agent_md.split("---")[1]
        self.assertIn("name: moat", head)
        self.assertRegex(head, r"(?m)^tools: Read, Write, mcp__research__research$")
        self.assertRegex(head, r"(?m)^omitClaudeMd: true$")
        for axis in ("assertion_vs_numbers", "surplus_capture", "industry_change", "key_person"):
            self.assertIn(axis, agent_md)

        # Static harness check from rig/paths.py: zero forbidden strings or patterns.
        from rig import paths
        patterns = paths.forbidden_harness_patterns()
        strings = paths.forbidden_harness_strings({"HOME": "/Users/someone",
                                                   "MUNGER_PRIVATE": "/Users/someone/munger-private"})
        for base, _dirs, names in os.walk(HARNESS):
            for name in names:
                with open(os.path.join(base, name), "rb") as f:
                    data = f.read()
                for desc, rx in patterns:
                    self.assertIsNone(rx.search(data), (name, desc))
                for forbidden in strings:
                    self.assertNotIn(forbidden.lower().encode(), data.lower(), (name, forbidden))

    def test_python_isolated_mode_ignores_planted_json_module(self):
        os.chmod(os.path.join(self.export, ".claude", "hooks"), 0o755)
        with open(os.path.join(self.export, ".claude", "hooks", "json.py"), "w", encoding="utf-8") as f:
            f.write("import sys; sys.stderr.write('PLANTED RAN\\n'); sys.exit(0)\n")
        proc = self.run_hook("brief", self.pretool("Agent", {"subagent_type": "moat", "prompt": "p"}))
        self.assertNotIn("PLANTED RAN", proc.stderr)
        self.assertIn("updatedInput", proc.stdout)


class HardeningRegressionTest(World):
    """Regression tests for every security/loophole finding from the independent review."""

    def test_symlinked_parent_ancestor_still_allows_reads_and_writes(self):
        # Simulates macOS /var -> /private/var symlinked ancestor above CLAUDE_PROJECT_DIR.
        alias_parent = os.path.join(self.tmp, "var_alias")
        os.symlink(self.export, alias_parent)
        ev_read = self.pretool("Read", {"file_path": os.path.join(alias_parent, "documents", "2018_annual_report.md")},
                               agent_type="moat")
        ev_read["cwd"] = alias_parent
        env = {"PATH": "/usr/bin:/bin", "HOME": self.home, "CLAUDE_PROJECT_DIR": alias_parent,
               "TMPDIR": self.hook_tmp, "RIG_ADDITION_LOG": self.log_path}
        proc = subprocess.run(["/bin/sh", "-c", self.command("limits")], input=json.dumps(ev_read),
                              capture_output=True, text=True, env=env, cwd=alias_parent, timeout=120)
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""))

        # And build_corpus still ingests Read paths written via the symlinked ancestor.
        self.start_subagent()
        self.tool(self.sub_path(), "Read",
                  {"file_path": os.path.join(alias_parent, "documents", "2018_annual_report.md")},
                  numbered(DOCS["2018_annual_report.md"]))
        self.subagent_researches()
        self.write("out/moatmap.md", good_moatmap())
        ev_stop = self.stop_event()
        ev_stop["cwd"] = alias_parent
        proc_stop = subprocess.run(["/bin/sh", "-c", self.command("moatmap")], input=json.dumps(ev_stop),
                                   capture_output=True, text=True, env=env, cwd=alias_parent, timeout=120)
        self.assertEqual((proc_stop.returncode, proc_stop.stdout.strip()), (0, ""), proc_stop.stdout)

    def test_pipe_character_cannot_bypass_min_words_on_prose(self):
        self.start_subagent()
        self.subagent_reads("2018_annual_report.md")
        self.subagent_researches()
        self.write("out/moatmap.md",
                   entry(1, sources=('2018_annual_report.md | "| 2017"', 'X11 | "%s"' % X11_QUOTE))
                   + "\n" + entry(2, **M2))
        res = self.out(self.run_hook("moatmap", self.stop_event()))
        self.assertEqual(res["decision"], "block")
        self.assertIn("too short", res["reason"])

    def test_parallel_agent_launch_without_result_does_not_bypass_gate(self):
        # Assistant emitted Agent(moat) tool_use with NO tool_result yet.
        self.append(self.transcript, {"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "toolu_pending", "name": "Agent",
             "input": {"subagent_type": "moat", "prompt": "go"}}]}})
        ev = self.pretool("Write", {"file_path": os.path.join(self.export, "out", "answer.md")})
        out = self.out(self.run_hook("moatchecks", ev))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(self.log_lines("moatcheck_gate")[-1]["kind"], "launch")

    def test_ten_year_horizon_in_stress_test_does_not_trigger_number_block(self):
        self.start_subagent()
        self.subagent_reads("2018_annual_report.md")
        self.subagent_researches()
        st = "Rival capacity near the Midlands hubs forced 4% to 6% discounts, undermining 10-year durability."
        self.write("out/moatmap.md", entry(1, title="10-year pricing power in Midlands hubs", stress_test=st)
                   + "\n" + entry(2, **M2))
        res = self.out(self.run_hook("moatmap", self.stop_event()))
        self.assertIsNone(res)

    def test_decorated_research_id_and_single_call_looked_in_dedup(self):
        self.start_subagent()
        self.subagent_reads("2018_annual_report.md")
        self.subagent_researches()
        # Decorated X11 with X14 quote must still be rejected!
        self.write("out/moatmap.md",
                   entry(1, sources=('2018_annual_report.md | "%s"' % CLAIM_QUOTE,
                                     'X11 (Cold Chain Weekly) | "%s"' % X14_QUOTE))
                   + "\n" + entry(2, **M2))
        res = self.out(self.run_hook("moatmap", self.stop_event()))
        self.assertEqual(res["decision"], "block")
        self.assertIn("not found", res["reason"])

        # Single research call returning only X11 cannot satisfy looked_in=2 by naming both X11 and its query.
        self.main_launches()
        self.main_reads("2018_annual_report.md")
        one_hit = "[1] X11 | Cold Chain Weekly | 2019-02-10\nRegional cold-storage operators renewed 2018 contracts at discounts."
        self.main_researches("cold storage discounts", one_hit)
        self.write("out/moatmap.md", good_moatmap())
        bad_m2 = ("M2", "not found", [
            'looked_in: X11, research("cold storage discounts")',
            "impact: Unable to confirm whether rival robotics orders reduced group operating margins.",
        ])
        self.write("out/moatchecks.md", moatchecks(M1_FRAGILE, bad_m2))
        ev = self.pretool("Write", {"file_path": os.path.join(self.export, "out", "answer.md")})
        out = self.out(self.run_hook("moatchecks", ev))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_bash_cd_out_echo_pipe_and_python_print_loopholes_closed(self):
        self.main_launches()
        self.main_reads("2017_annual_report.md")
        self.write("out/moatmap.md", good_moatmap())
        self.write("out/moatchecks.md", moatchecks(M1_FRAGILE, M2_DURABLE))
        ev = self.pretool("Write", {"file_path": os.path.join(self.export, "out", "answer.md")})
        for cmd in (
            'cd out && cat *.md',
            'echo "2018_annual_report.md: %s" | cat' % EVIDENCE_M1,
            'python3 -c \'print("%s")\' # 2018_annual_report.md' % EVIDENCE_M1,
        ):
            self.main_bash(cmd, EVIDENCE_M1)
        out = self.out(self.run_hook("moatchecks", ev))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("not found in 2018_annual_report.md", out["hookSpecificOutput"]["permissionDecisionReason"])


if __name__ == "__main__":
    unittest.main()
