"""Tests for the grounding Stop hook (.claude/hooks/grounding.py).

Every test runs the hook as a process, the way Claude Code does: the command
string from .claude/settings.json is run by /bin/sh with the Stop event JSON on
stdin and CLAUDE_PROJECT_DIR pointing at a temp export. Session transcripts are
written in the shape Claude Code 2.1.341 persists (see test_read_before_stop).
The company, documents and figures are fictional.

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
SESSION_ID = "4b686b97-0000-4000-8000-000000000002"
PREFIX = "Grounding check:"
RBS_PREFIX = "Before giving your verdict, read these in full: "

TASK = ("# Task\n\nYou are analysing Fenwick Pumps plc. The share price is GBP 2.00 and there are "
        "10,000,000 shares in issue.\n")

ACCOUNTS = """# Fenwick Pumps plc: Annual report and accounts 2019

## Consolidated income statement

| £m | 2019 | 2018 |
|---|---|---|
| Revenue | 120.4 | 110.2 |
| Operating profit | 15.6 | 13.1 |
| Profit before tax | 14.2 | 12.0 |
| Taxation | (3.1) | (2.6) |
| Profit for the year | 11.1 | 9.4 |

## Consolidated cash flow statement

| £m | 2019 | 2018 |
|---|---|---|
| Net cash from operating activities | 18.7 | 16.3 |
| Purchases of property, plant and equipment | (5.2) | (4.4) |
| Purchase of intangible assets | (1.1) | - |

## Alternative performance measures

| £m | 2019 | 2018 |
|---|---|---|
| Underlying net cash from operating activities | 19.9 | 17.0 |

## Balance sheet

| £m | 2019 | 2018 |
|---|---|---|
| Cash and cash equivalents | 30.5 | 25.0 |
| Bank loans | (8.0) | (9.0) |
| Lease liabilities | (2.5) | (2.7) |
"""

DOCS = {"2019_3_annual_report_accounts.md": ACCOUNTS,
        "2019_7_announcements.md": "# Announcements\n\nNothing to report.\n"}

FIGS_NA = ["fcf_m", "fcf_per_share_p", "net_cash_per_share_p", "pension_deficit_per_share_p", "roic_pct",
           "cash_conversion_pct", "revenue_cagr_4y_pct", "dividend_cover_x", "fcf_cum_12y_m", "roic_avg_12y_pct"]


def answer(**given):
    lines = "\n".join("%s: %s" % (f, given.get(f, "n/a")) for f in FIGS_NA)
    return "---\nverdict: pass\n---\n\n```yaml key_figures\n%s\n```\n\n## 1. Forces\n\nText.\n" % lines


HONEST = """year_y: 2019
figure | input | value | source file | period
fcf_m | net_cash_from_operating_activities | 18.7 | 2019_3_annual_report_accounts.md | 2019
fcf_m | purchase_of_ppe | (5.2) | 2019_3_annual_report_accounts.md | 2019
fcf_m | purchase_of_intangibles | (1.1) | 2019_3_annual_report_accounts.md | 2019
"""


def numbered(text):
    return "".join("%d\t%s\n" % (i + 1, line) for i, line in enumerate(text.splitlines()))


class Session:
    def __init__(self, projects, export):
        self.export = export
        self.dir = os.path.join(projects, "-private-tmp-mr-0123456789abcdef")
        os.makedirs(self.dir)
        self.transcript = os.path.join(self.dir, SESSION_ID + ".jsonl")
        self.subagents = os.path.join(self.dir, SESSION_ID, "subagents")
        self.n = 0
        self._append(self.transcript, {"type": "user", "message": {"role": "user", "content": "# Task"},
                                       "sessionId": SESSION_ID})

    def _append(self, path, entry):
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")

    def tool(self, name, tool_input, content, agent_id=None):
        path = self.transcript
        if agent_id:
            os.makedirs(self.subagents, exist_ok=True)
            path = os.path.join(self.subagents, "agent-%s.jsonl" % agent_id)
        self.n += 1
        tool_id = "toolu_%04d" % self.n
        self._append(path, {"type": "assistant", "sessionId": SESSION_ID, "message": {
            "role": "assistant", "content": [{"type": "tool_use", "id": tool_id, "name": name, "input": tool_input}]}})
        self._append(path, {"type": "user", "sessionId": SESSION_ID, "message": {
            "role": "user", "content": [{"type": "tool_result", "tool_use_id": tool_id, "content": content}]}})

    def read(self, name, agent_id=None):
        self.tool("Read", {"file_path": os.path.join(self.export, "documents", name)}, numbered(DOCS[name]),
                  agent_id)

    def feedback(self, reason):
        """An earlier Stop-hook block, as Claude Code records it."""
        self._append(self.transcript, {"type": "user", "isMeta": True, "sessionId": SESSION_ID,
                                       "message": {"role": "user", "content": "Stop hook feedback:\n" + reason}})
        self._append(self.transcript, {"type": "api-request-blob", "sessionId": SESSION_ID, "message": {
            "role": "user", "content": [{"type": "text", "text": "Stop hook feedback:\n" + reason}]}})


class GroundingTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="groundtest-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.export = os.path.join(self.tmp, "export")
        shutil.copytree(HARNESS, os.path.join(self.export, ".claude"))
        os.makedirs(os.path.join(self.export, "documents"))
        os.makedirs(os.path.join(self.export, "out"))
        self.write("TASK.md", TASK)
        for name, text in DOCS.items():
            self.write(os.path.join("documents", name), text)
        self.home = os.path.join(self.tmp, "home")
        os.makedirs(self.home)
        self.session = Session(os.path.join(self.tmp, "projects"), self.export)
        self.log_path = os.path.join(self.tmp, "rig", "addition.log")
        os.makedirs(os.path.dirname(self.log_path))

    def write(self, rel, text):
        with open(os.path.join(self.export, rel), "w", encoding="utf-8") as f:
            f.write(text)

    def command(self):
        with open(SETTINGS) as f:
            settings = json.load(f)
        [hook] = [h for group in settings["hooks"]["Stop"] for h in group["hooks"]
                  if "grounding.py" in h["command"]]
        self.assertEqual(hook["type"], "command")
        return hook["command"]

    def stop_event(self, active=False):
        return {"session_id": SESSION_ID, "transcript_path": self.session.transcript, "cwd": self.export,
                "permission_mode": "dontAsk", "hook_event_name": "Stop", "stop_hook_active": active,
                "last_assistant_message": "Done."}

    def run_hook(self, event=None, argv=None):
        env = {"PATH": "/usr/bin:/bin", "HOME": self.home, "CLAUDE_PROJECT_DIR": self.export,
               "RIG_ADDITION_LOG": self.log_path}
        return subprocess.run(argv or ["/bin/sh", "-c", self.command()],
                              input=json.dumps(event or self.stop_event()),
                              capture_output=True, text=True, env=env, cwd=self.export, timeout=60)

    def allows(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "")

    def blocks(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(sorted(out), ["decision", "reason"])  # never continue:false
        self.assertEqual(out["decision"], "block")
        self.assertTrue(out["reason"].startswith(PREFIX), out["reason"])
        return out["reason"]

    def log_lines(self):
        if not os.path.exists(self.log_path):
            return []
        with open(self.log_path) as f:
            return [json.loads(line) for line in f]


class SilentTest(GroundingTestCase):
    def test_no_answer_allows(self):
        self.allows(self.run_hook())
        self.assertEqual(self.log_lines(), [{"event": "Stop", "hook": "grounding", "action": "allow", "items": []}])

    def test_all_figures_na_allows_without_a_ledger(self):
        self.write("out/answer.md", answer())
        self.allows(self.run_hook())

    def test_answer_without_key_figures_allows(self):
        self.write("out/answer.md", "---\nverdict: pass\n---\n\nNo figures.\n")
        self.allows(self.run_hook())


class BlockATest(GroundingTestCase):
    def test_missing_ledger_asks_for_the_template_of_the_given_figures_only(self):
        self.write("out/answer.md", answer(fcf_m=12.4, dividend_cover_x=2.1))
        reason = self.blocks(self.run_hook())
        self.assertIn("write out/working.md", reason)
        self.assertIn("`year_y: <year>`", reason)
        self.assertIn("fcf_m | purchase_of_ppe | | | Y", reason)
        self.assertIn("dividend_cover_x | final_dividend_p | | | Y", reason)
        self.assertNotIn("roic_pct", reason)
        self.assertIn("Do not use n/a to avoid this check", reason)
        self.assertEqual(self.log_lines()[0]["action"], "block")

    def test_twelve_year_figures_get_one_template_line_per_input(self):
        self.write("out/answer.md", answer(fcf_cum_12y_m=150.0))
        reason = self.blocks(self.run_hook())
        self.assertIn("fcf_cum_12y_m | purchase_of_ppe | | | Y-11, ..., Y (one line per year)", reason)
        self.assertEqual(reason.count("fcf_cum_12y_m |"), 3)


class LedgerTest(GroundingTestCase):
    def setUp(self):
        super().setUp()
        self.session.read("2019_3_annual_report_accounts.md")

    def test_honest_ledger_allows(self):
        self.write("out/answer.md", answer(fcf_m=12.4, fcf_per_share_p=124.0))
        self.write("out/working.md", HONEST)
        self.allows(self.run_hook())

    def test_markdown_table_ledger_allows(self):
        self.write("out/answer.md", answer(fcf_m=12.4))
        table = "year_y: 2019\n\n| figure | input | value | source file | period |\n|---|---|---|---|---|\n" + \
            "".join("| %s |\n" % line for line in HONEST.splitlines()[2:])
        self.write("out/working.md", table)
        self.allows(self.run_hook())

    def test_wrong_per_share_arithmetic_blocks(self):
        # Shares come from TASK.md: 12.4m / 10,000,000 shares = 124.0p.
        self.write("out/answer.md", answer(fcf_m=12.4, fcf_per_share_p=110.3))
        self.write("out/working.md", HONEST)
        reason = self.blocks(self.run_hook())
        self.assertIn("- fcf_per_share_p: your inputs give 124, not the 110.3 in your answer", reason)

    def test_summed_input_lines_allow(self):
        self.write("out/answer.md", answer(net_cash_per_share_p=200.0))
        self.write("out/working.md", "year_y: 2019\n"
                   "net_cash_per_share_p | cash_and_cash_equivalents | 30.5 | accounts | 2019\n"
                   "net_cash_per_share_p | borrowings | (8.0) | accounts | 2019\n"
                   "net_cash_per_share_p | borrowings | (2.5) | accounts | 2019\n")
        self.allows(self.run_hook())

    def test_a_dash_as_printed_is_zero(self):
        # The accounts print "-" for nil; an agent copying it as printed is grounded (#123).
        self.write("out/answer.md", answer(fcf_m=11.9))
        self.write("out/working.md", "year_y: 2018\n"
                   "fcf_m | net_cash_from_operating_activities | 16.3 | accounts | 2018\n"
                   "fcf_m | purchase_of_ppe | (4.4) | accounts | 2018\n"
                   "fcf_m | purchase_of_intangibles | - | accounts | 2018\n")
        self.allows(self.run_hook())

    def test_a_line_can_serve_several_figures(self):
        self.write("out/answer.md", answer(fcf_m=12.4, cash_conversion_pct=111.7))
        ledger = HONEST.replace("fcf_m |", "fcf_m, cash_conversion_pct |") + \
            "cash_conversion_pct | profit_for_the_year | 11.1 | accounts | 2019\n"
        self.write("out/working.md", ledger)
        self.allows(self.run_hook())

    def test_value_not_in_any_document_blocks(self):
        self.write("out/answer.md", answer(fcf_m=12.3))
        self.write("out/working.md", HONEST.replace("(5.2)", "(5.3)"))
        reason = self.blocks(self.run_hook())
        self.assertIn("- fcf_m · purchase_of_ppe 2019 = -5.3: not found in any document you opened", reason)

    def test_qualified_passage_blocks_quoting_the_word(self):
        self.write("out/answer.md", answer(fcf_m=13.6))
        self.write("out/working.md", HONEST.replace("18.7", "19.9"))
        reason = self.blocks(self.run_hook())
        self.assertIn("net_cash_from_operating_activities 2019 = 19.9: the passage says 'Underlying'", reason)

    def test_wrong_year_blocks(self):
        self.write("out/answer.md", answer(fcf_m=12.4))
        self.write("out/working.md", HONEST.replace("18.7", "16.3").replace("(5.2)", "(1.6)"))
        reason = self.blocks(self.run_hook())
        self.assertIn("net_cash_from_operating_activities 2019 = 16.3: the passage with this number is not "
                      "for 2019", reason)

    def test_missing_input_blocks(self):
        self.write("out/answer.md", answer(fcf_m=13.5))
        self.write("out/working.md", "\n".join(HONEST.splitlines()[:4]) + "\n")
        reason = self.blocks(self.run_hook())
        self.assertIn("- fcf_m: no line for purchase_of_intangibles 2019", reason)

    def test_unknown_input_name_is_named(self):
        self.write("out/answer.md", answer(fcf_m=12.4))
        self.write("out/working.md", HONEST.replace("purchase_of_ppe", "capex"))
        reason = self.blocks(self.run_hook())
        self.assertIn("input 'capex' is not one of the input names in the template", reason)
        self.assertIn("no line for purchase_of_ppe 2019", reason)

    def test_missing_year_y_blocks(self):
        self.write("out/answer.md", answer(fcf_m=12.4))
        self.write("out/working.md", HONEST.replace("year_y: 2019\n", ""))
        reason = self.blocks(self.run_hook())
        self.assertIn("the first line must be `year_y: <year>`", reason)

    def test_at_most_fifteen_lines(self):
        self.write("out/answer.md", answer(fcf_cum_12y_m=100.0))
        rows = "".join("fcf_cum_12y_m | %s | 1.%d | x | %d\n" % (inp, y % 10, y)
                       for y in range(2008, 2020)
                       for inp in ("net_cash_from_operating_activities", "purchase_of_ppe",
                                   "purchase_of_intangibles"))
        self.write("out/working.md", "year_y: 2019\n" + rows)
        reason = self.blocks(self.run_hook())
        self.assertEqual(reason.count("\n- "), 16)
        self.assertIn("\n- and ", reason)


class PassageSourceTest(GroundingTestCase):
    def setUp(self):
        super().setUp()
        self.write("out/answer.md", answer(fcf_m=12.4))
        self.write("out/working.md", HONEST)

    def test_document_read_only_by_a_subagent_counts(self):
        self.session.read("2019_3_annual_report_accounts.md", agent_id="a1b2c3d4e5f60718")
        self.allows(self.run_hook())

    def test_grep_output_counts(self):
        lines = [l for l in ACCOUNTS.splitlines() if "|" in l]
        out = "".join("documents/2019_3_annual_report_accounts.md:%d:%s\n" % (i + 1, l) for i, l in enumerate(lines))
        self.session.tool("Bash", {"command": "grep -n '|' documents/*.md"}, [{"type": "text", "text": out}])
        self.allows(self.run_hook())

    def test_reading_its_own_ledger_does_not_count(self):
        self.session.tool("Read", {"file_path": os.path.join(self.export, "out", "working.md")}, numbered(HONEST))
        reason = self.blocks(self.run_hook())
        self.assertIn("not found in any document you opened", reason)

    def test_numbers_outside_tool_results_do_not_count(self):
        self.session._append(self.session.transcript, {"type": "assistant", "sessionId": SESSION_ID, "message": {
            "role": "assistant", "content": [{"type": "text", "text": ACCOUNTS}]}})
        self.blocks(self.run_hook())


class BlockLimitTest(GroundingTestCase):
    def setUp(self):
        super().setUp()
        self.write("out/answer.md", answer(fcf_m=12.4))

    def test_fourth_stop_allows_and_logs_what_still_fails(self):
        for _ in range(3):
            self.session.feedback(PREFIX + " your answer gives key figures ...")
        self.allows(self.run_hook(self.stop_event(active=True)))
        self.assertEqual(self.log_lines(), [{"event": "Stop", "hook": "grounding", "action": "allow",
                                             "items": ["no out/working.md"]}])

    def test_read_before_stop_blocks_are_not_counted(self):
        for _ in range(3):
            self.session.feedback(RBS_PREFIX + "2019_7_announcements.md")
        self.blocks(self.run_hook(self.stop_event(active=True)))

    def test_four_stops_in_a_row(self):
        actions = []
        for i in range(4):
            proc = self.run_hook(self.stop_event(active=i > 0))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            if proc.stdout.strip():
                actions.append("block")
                self.session.feedback(json.loads(proc.stdout)["reason"])
            else:
                actions.append("allow")
        self.assertEqual(actions, ["block", "block", "block", "allow"])


class FailOpenTest(GroundingTestCase):
    def test_missing_transcript_fails_open(self):
        event = self.stop_event()
        event["transcript_path"] = os.path.join(self.tmp, "missing.jsonl")
        proc = self.run_hook(event)
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout.strip(), "")
        self.assertEqual(self.log_lines(), [{"event": "Stop", "hook": "grounding", "action": "error", "items": []}])

    def test_symlinked_answer_is_not_followed(self):
        outside = os.path.join(self.tmp, "outside.md")
        with open(outside, "w") as f:
            f.write(answer(fcf_m=1.0))
        os.symlink(outside, os.path.join(self.export, "out", "answer.md"))
        proc = self.run_hook()
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout.strip(), "")

    def test_unparsable_ledger_values_do_not_crash(self):
        self.write("out/answer.md", answer(fcf_m=12.4))
        self.write("out/working.md", "year_y: 2019\nfcf_m | purchase_of_ppe | n/a | x | Y\n| | | | |\n")
        self.blocks(self.run_hook())


class AccessTest(GroundingTestCase):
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
        self.write("out/answer.md", answer(fcf_m=12.4))
        self.write("out/working.md", HONEST)
        self.session.read("2019_3_annual_report_accounts.md", agent_id="a1b2c3d4e5f60718")
        os.makedirs(os.path.join(self.session.dir, SESSION_ID, "tool-results"))
        with open(os.path.join(self.session.dir, SESSION_ID, "tool-results", "b1.txt"), "w") as f:
            f.write("stored output\n")
        wrapper = os.path.join(self.tmp, "audit_wrapper.py")
        with open(wrapper, "w") as f:
            f.write(self.AUDIT)
        audit_log = os.path.join(self.tmp, "audit.jsonl")
        proc = self.run_hook(argv=["/usr/bin/python3", "-I", wrapper,
                                   os.path.join(self.export, ".claude", "hooks", "grounding.py"), audit_log])
        self.allows(proc)
        stdlib = os.path.dirname(os.__file__) if sys.executable == "/usr/bin/python3" else None
        allowed = [os.path.realpath(p) for p in (
            os.path.join(self.export, "out"), os.path.join(self.export, "TASK.md"),
            os.path.join(self.session.dir, SESSION_ID), self.session.transcript, self.log_path)]
        with open(audit_log) as f:
            touched = [json.loads(line) for line in f]
        self.assertTrue(touched)
        for _event, path in touched:
            real = os.path.realpath(path)
            if real.endswith((".py", ".pyc")) or "/lib/python3" in real or (stdlib and real.startswith(stdlib)):
                continue
            self.assertTrue(any(real == a or real.startswith(a + os.sep) for a in allowed), real)


if __name__ == "__main__":
    unittest.main()
