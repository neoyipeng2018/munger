"""Tests for the valuation gate hook (.claude/hooks/valuation.py) and 3-gate answer_gate chaining (Experiment 007).

Runs the hooks as isolated subprocesses (``python3 -I``), the way Claude Code
does, against temporary exports with fictional companies and figures. Never
touches the real home directory, private directory, or export root.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import support
from rig import costactivity, export

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HARNESS = os.path.join(REPO, ".claude")
SETTINGS = os.path.join(HARNESS, "settings.json")
TOOL = os.path.join(HARNESS, "tools", "valuation.py")
HOOK = os.path.join(HARNESS, "hooks", "valuation.py")
ANSWER_GATE = os.path.join(HARNESS, "hooks", "answer_gate.py")

SESSION_ID = "7a11b2c3-0000-4000-8000-000000000007"
GATE_PREFIX = "Valuation gate:"

TASK = (
    "# Task\n\nTreat 14 May 2019 as today's date.\n\n"
    "You are analysing Calder Valves plc as of 14 May 2019. "
    "Use only the documents in the `documents/` folder.\n"
    "The share price is GBP 4.00 and there are 100,000,000 shares in issue.\n\n"
    "1. Judge the business.\n"
)

ACCOUNTS_2018 = """# Calder Valves plc: Annual Report 2018 — Financial Statements

## Consolidated Income Statement

| £m | 2018 | 2017 |
|---|---|---|
| Revenue | 250.0 | 230.0 |
| Operating profit | 42.3 | 39.0 |
| Adjusted operating profit (before exceptional items) | 55.0 | 48.0 |
| Profit before tax | 40.7 | 37.5 |
| Taxation | (9.5) | (8.7) |
| Profit for the year | 31.2 | 28.8 |

## Consolidated Balance Sheet as at 31 December 2018

| £m | 2018 | 2017 |
|---|---|---|
| Goodwill | 110.0 | 105.0 |
| Other intangible assets | 7.0 | 6.0 |
| Property, plant and equipment | 62.0 | 58.0 |
| Trade and other receivables | 25.0 | 22.0 |
| Inventories | 20.0 | 19.0 |
| Cash and cash equivalents | 24.0 | 20.0 |
| Trade and other payables | 30.0 | 28.0 |
| Borrowings | 48.0 | 44.0 |
| Non-controlling interest | 0.0 | 0.0 |
| Retirement benefit obligation | 0.0 | 0.0 |

## Consolidated Cash Flow Statement

| £m | 2018 | 2017 |
|---|---|---|
| Net cash from operating activities | 38.4 | 35.1 |
| Depreciation and amortisation | 8.1 | 7.6 |
| Purchase of property, plant and equipment | (15.1) | (12.4) |

## Note 4. Segment analysis

| £m | 2018 | 2017 |
|---|---|---|
| Marine Valves | 19.5 | 17.2 |
| Industrial Flow | 22.8 | 21.8 |
| Group total | 42.3 | 39.0 |
"""

NOTES_2018 = """# Calder Valves plc: Annual Report 2018 — Notes

## Note 11. Capital expenditure and maintenance

Management estimates annual maintenance capex required to sustain current unit volume at £12.0m in 2018.

## Note 18. Market backdrop

Long-term UK government bond (10-year gilt) risk-free yield averaged 4.5% during 2018.
Sector median operating profit for comparable companies was £60.0m in 2018.
"""

INTERIM_2018 = """# Calder Valves plc: Interim Report — Six Months to 30 June 2018

| £m | H1 2018 | H1 2017 |
|---|---|---|
| Operating profit | 21.0 | 19.0 |
"""

ACCOUNTS_2015 = """# Calder Valves plc: Annual Report 2015 — Financial Statements

| £m | 2015 | 2014 |
|---|---|---|
| Revenue | 200.0 | 185.0 |
| Operating profit | 34.0 | 31.0 |
"""

VALID_WORKING = """year_y: 2018
risk_free_rate_pct: 4.5 | 2018_annual_report_notes.md | 2018
wacc_pct: 9.0 | assumed | n/a
maintenance_capex_basis: stated | 2018_annual_report_notes.md | 2018

# metric_group | input | value | source_file | period
core | operating_profit | 42.3 | 2018_annual_report_accounts.md | 2018
core | depreciation_and_amortization | 8.1 | 2018_annual_report_accounts.md | 2018
core | purchase_of_ppe | 15.1 | 2018_annual_report_accounts.md | 2018
core | purchase_of_intangibles | 0 | 2018_annual_report_accounts.md | 2018
core | maintenance_capex | 12.0 | 2018_annual_report_notes.md | 2018
core | net_cash_from_operating_activities | 38.4 | 2018_annual_report_accounts.md | 2018
core | profit_for_the_year | 31.2 | 2018_annual_report_accounts.md | 2018
core | tax_charge | 9.5 | 2018_annual_report_accounts.md | 2018
core | profit_before_tax | 40.7 | 2018_annual_report_accounts.md | 2018
balance | current_assets_ex_cash | 25.0 | 2018_annual_report_accounts.md | 2018
balance | current_assets_ex_cash | 20.0 | 2018_annual_report_accounts.md | 2018
balance | current_liabilities_ex_debt | 30.0 | 2018_annual_report_accounts.md | 2018
balance | net_fixed_assets | 62.0 | 2018_annual_report_accounts.md | 2018
balance | goodwill | 110.0 | 2018_annual_report_accounts.md | 2018
balance | other_intangible_assets | 7.0 | 2018_annual_report_accounts.md | 2018
balance | cash_and_short_term_deposits | 24.0 | 2018_annual_report_accounts.md | 2018
balance | operating_cash_needed | 5.0 | assumed | n/a
balance | total_debt_and_leases | 48.0 | 2018_annual_report_accounts.md | 2018
balance | preferred_and_minority | 0.0 | 2018_annual_report_accounts.md | 2018
balance | pension_deficit | 0.0 | 2018_annual_report_accounts.md | 2018
history | operating_profit | 34.0 | 2015_annual_report_accounts.md | 2015
"""

DOCS = {
    "2018_annual_report_accounts.md": ACCOUNTS_2018,
    "2018_annual_report_notes.md": NOTES_2018,
    "2018_interim_report.md": INTERIM_2018,
    "2015_annual_report_accounts.md": ACCOUNTS_2015,
}


def numbered(text):
    return "".join("%6d\t%s\n" % (i + 1, ln) for i, ln in enumerate(text.splitlines()))


class GateWorld(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.export = os.path.join(self.tmp, "export")
        os.makedirs(os.path.join(self.export, "documents"))
        os.makedirs(os.path.join(self.export, "out"))
        shutil.copytree(HARNESS, os.path.join(self.export, ".claude"))
        with open(os.path.join(self.export, "TASK.md"), "w", encoding="utf-8") as fh:
            fh.write(TASK)
        for name, body in DOCS.items():
            with open(os.path.join(self.export, "documents", name), "w", encoding="utf-8") as fh:
                fh.write(body)
        self.transcript = os.path.join(self.tmp, SESSION_ID + ".jsonl")
        self.log_path = os.path.join(self.tmp, "addition.jsonl")
        self._call_seq = 0
        self.write_transcript_reads(list(DOCS.keys()))

    def tearDown(self):
        self._tmp.cleanup()

    def _append_transcript(self, entry):
        with open(self.transcript, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")

    def write_transcript_reads(self, doc_names):
        if os.path.exists(self.transcript):
            os.remove(self.transcript)
        for name in doc_names:
            self._call_seq += 1
            cid = "toolu_%04d" % self._call_seq
            self._append_transcript({
                "type": "assistant",
                "message": {"content": [{
                    "type": "tool_use",
                    "id": cid,
                    "name": "Read",
                    "input": {"file_path": os.path.join(self.export, "documents", name)},
                }]},
            })
            self._append_transcript({
                "type": "user",
                "message": {"content": [{
                    "type": "tool_result",
                    "tool_use_id": cid,
                    "content": numbered(DOCS[name]),
                    "is_error": False,
                }]},
            })

    def add_bash_call(self, command, output):
        self._call_seq += 1
        cid = "toolu_%04d" % self._call_seq
        self._append_transcript({
            "type": "assistant",
            "message": {"content": [{
                "type": "tool_use",
                "id": cid,
                "name": "Bash",
                "input": {"command": command},
            }]},
        })
        self._append_transcript({
            "type": "user",
            "message": {"content": [{
                "type": "tool_result",
                "tool_use_id": cid,
                "content": output,
                "is_error": False,
            }]},
        })

    def write_working(self, text=VALID_WORKING):
        with open(os.path.join(self.export, "out", "working.md"), "w", encoding="utf-8") as fh:
            fh.write(text)

    def run_compute(self):
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.export)
        proc = subprocess.run(
            [sys.executable, "-I", os.path.join(self.export, ".claude", "tools", "valuation.py"), "compute"],
            cwd=self.export,
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc.stdout

    def run_valuation_hook(self, subcmd, event):
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.export, RIG_ADDITION_LOG=self.log_path)
        return subprocess.run(
            [sys.executable, "-I", os.path.join(self.export, ".claude", "hooks", "valuation.py"), subcmd],
            input=json.dumps(event),
            cwd=self.export,
            env=env,
            capture_output=True,
            text=True,
        )

    def run_answer_gate(self, event, gates=("inversion", "incentives", "valuation")):
        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.export, RIG_ADDITION_LOG=self.log_path)
        return subprocess.run(
            [sys.executable, "-I", os.path.join(self.export, ".claude", "hooks", "answer_gate.py")] + list(gates),
            input=json.dumps(event),
            cwd=self.export,
            env=env,
            capture_output=True,
            text=True,
        )

    def answer_event(self, tool="Write", path=None, agent_id=None):
        ev = {
            "hook_event_name": "PreToolUse",
            "session_id": SESSION_ID,
            "transcript_path": self.transcript,
            "cwd": self.export,
            "tool_name": tool,
            "tool_input": {"file_path": path or os.path.join(self.export, "out", "answer.md")},
        }
        if agent_id:
            ev["agent_id"] = agent_id
        return ev

    def parse_out(self, proc):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(proc.stdout.strip(), "expected hook JSON output")
        return json.loads(proc.stdout)["hookSpecificOutput"]

    def log_entries(self):
        if not os.path.exists(self.log_path):
            return []
        with open(self.log_path, encoding="utf-8") as fh:
            return [json.loads(ln) for ln in fh if ln.strip()]


class ValuationGateTests(GateWorld):
    def rewrite_accounts(self, old, new):
        path = os.path.join(self.export, "documents", "2018_annual_report_accounts.md")
        body = ACCOUNTS_2018.replace(old, new)
        self.assertNotEqual(body, ACCOUNTS_2018)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(body)
        saved = dict(DOCS)
        self.addCleanup(DOCS.update, saved)
        DOCS["2018_annual_report_accounts.md"] = body
        self.write_transcript_reads(list(DOCS))

    def decide(self, working=VALID_WORKING):
        self.write_working(working)
        self.run_compute()
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        return out["permissionDecision"], out.get("permissionDecisionReason", "")

    def test_zero_for_an_item_the_accounts_have_no_line_for_is_allowed(self):
        # The 007 pilot: no minority line is printed, and only `n/a` got through (EV became n/a).
        self.rewrite_accounts("| Non-controlling interest | 0.0 | 0.0 |\n", "| Total equity | 73.0 | 60.0 |\n")
        self.assertEqual(self.decide(), ("allow", ""))
        with open(os.path.join(self.export, "out", "valuation.md"), encoding="utf-8") as fh:
            self.assertNotIn("enterprise_value_m: n/a", fh.read())

    def test_zero_is_denied_when_a_table_gives_a_figure_or_the_statements_were_not_read(self):
        self.rewrite_accounts("| Non-controlling interest | 0.0 | 0.0 |\n",
                              "| Non-controlling interest | 7.5 | 6.0 |\n| Total equity | 73.0 | 60.0 |\n")
        decision, reason = self.decide()
        self.assertEqual(decision, "deny")
        self.assertIn("gives 7.5 for 'Non-controlling interest'", reason)
        self.rewrite_accounts("| Non-controlling interest | 0.0 | 0.0 |\n", "")
        decision, reason = self.decide()
        self.assertEqual(decision, "deny")
        self.assertIn("read that year's statements", reason)

    def test_assumed_zero_is_denied_with_the_way_to_record_it(self):
        decision, reason = self.decide(VALID_WORKING.replace(
            "preferred_and_minority | 0.0 | 2018_annual_report_accounts.md", "preferred_and_minority | 0.0 | assumed"))
        self.assertEqual(decision, "deny")
        self.assertIn("record 0 and cite the accounts", reason)

    def test_depreciation_from_a_before_exceptional_items_table_is_allowed_but_profit_is_not(self):
        table = ("\nOperating costs (before exceptional items) comprise:\n\n| £m | 2018 | 2017 |\n|---|---|---|\n"
                 "| Depreciation and amortisation | 9.4 | 8.8 |\n| Operating profit | 44.4 | 40.0 |\n\n## Note 4.")
        self.rewrite_accounts("\n## Note 4.", table)
        self.assertEqual(self.decide(VALID_WORKING.replace("amortization | 8.1", "amortization | 9.4")), ("allow", ""))
        decision, reason = self.decide(VALID_WORKING.replace("operating_profit | 42.3", "operating_profit | 44.4"))
        self.assertEqual(decision, "deny")
        self.assertIn("before exceptional", reason)

    def test_software_under_goodwill_or_fixed_assets_is_denied_with_where_it_goes(self):
        for inp in ("goodwill", "net_fixed_assets"):
            self.write_working(VALID_WORKING + "balance | %s | 7.0 | 2018_annual_report_accounts.md | 2018\n" % inp)
            out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
            self.assertEqual(out["permissionDecision"], "deny")
            self.assertIn("'Other intangible assets' line, which goes under `other_intangible_assets`",
                          out["permissionDecisionReason"])

    def test_intangible_capex_row_is_required(self):
        self.write_working("\n".join(l for l in VALID_WORKING.splitlines() if "purchase_of_intangibles" not in l) + "\n")
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertIn("purchase_of_intangibles", out["permissionDecisionReason"])

    def test_the_command_the_hint_gives_runs_without_the_project_dir_variable(self):
        hint = self.parse_out(self.run_valuation_hook("guide", {"hook_event_name": "SessionStart"}))["additionalContext"]
        command = next(l.strip() for l in hint.splitlines() if l.strip().startswith("python3 "))
        self.write_working()
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
        proc = subprocess.run(["/bin/sh", "-c", command], cwd=self.export, env=env, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.export, "out", "valuation.md")))

    def test_valid_ledger_and_fresh_valuation_allows_with_carry_context(self):
        self.write_working()
        self.run_compute()
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out["permissionDecision"], "allow")
        self.assertIn("out/valuation.md", out["additionalContext"])
        self.assertIn("key_figures", out["additionalContext"])
        logs = self.log_entries()
        self.assertEqual([(l["hook"], l["action"], l["kind"]) for l in logs],
                         [("valuation_gate", "allow", "verified")])

    def test_ignores_other_files_and_matches_case_insensitively(self):
        proc = self.run_valuation_hook("gate", self.answer_event(path=os.path.join(self.export, "out", "working.md")))
        self.assertEqual((proc.returncode, proc.stdout.strip(), self.log_entries()), (0, "", []))
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event(path=os.path.join(self.export, "out", "ANSWER.MD"))))
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn(GATE_PREFIX, out["permissionDecisionReason"])

    def test_subagent_write_denied_without_counting_against_limit(self):
        for _ in range(4):
            out = self.parse_out(self.run_valuation_hook("gate", self.answer_event(agent_id="agent-1")))
            self.assertEqual(out["permissionDecision"], "deny")
        # Main agent still gets its own denial because subagent denials do not spend the cap.
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertEqual(self.log_entries()[-1]["kind"], "missing_working")

    def test_missing_inputs_denied_while_explicit_na_is_allowed(self):
        # Drop pension_deficit row entirely -> denied
        missing = "\n".join(ln for ln in VALID_WORKING.splitlines() if "pension_deficit" not in ln) + "\n"
        self.write_working(missing)
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("pension_deficit", out["permissionDecisionReason"])

        # Mark omitted inputs explicitly as n/a -> allowed once computed
        na_working = VALID_WORKING.replace(
            "core | maintenance_capex | 12.0 | 2018_annual_report_notes.md | 2018",
            "core | maintenance_capex | n/a | 2018_annual_report_notes.md | 2018",
        ).replace(
            "balance | pension_deficit | 0.0 | 2018_annual_report_accounts.md | 2018",
            "balance | pension_deficit | n/a | n/a | n/a",
        )
        self.replace_in_doc("2018_annual_report_accounts.md", "| Retirement benefit obligation | 0.0 | 0.0 |\n", "")
        self.write_working(na_working)
        self.run_compute()
        out2 = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out2["permissionDecision"], "allow")

    def test_grounding_rejects_disqualified_qualifiers_segments_wrong_period_and_unread(self):
        def reset_log():
            if os.path.exists(self.log_path):
                os.remove(self.log_path)

        # 1. Adjusted operating profit (55.0)
        adj = VALID_WORKING.replace(
            "core | operating_profit | 42.3 |",
            "core | operating_profit | 55.0 |",
        )
        self.write_working(adj)
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("Adjusted", out["permissionDecisionReason"])
        reset_log()

        # 2. Comparable / sector median (60.0 in notes)
        peer = VALID_WORKING.replace(
            "core | operating_profit | 42.3 | 2018_annual_report_accounts.md | 2018",
            "core | operating_profit | 60.0 | 2018_annual_report_notes.md | 2018",
        )
        self.write_working(peer)
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("disqualified qualifier", out["permissionDecisionReason"])
        reset_log()

        # 3. Interim report (21.0 in 2018_interim_report.md)
        interim = VALID_WORKING.replace(
            "core | operating_profit | 42.3 | 2018_annual_report_accounts.md | 2018",
            "core | operating_profit | 21.0 | 2018_interim_report.md | 2018",
        )
        self.write_working(interim)
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("disqualified qualifier", out["permissionDecisionReason"])
        reset_log()

        # 4. Wrong period (quoting 2017 EBIT 39.0 as 2018)
        wrong_yr = VALID_WORKING.replace(
            "core | operating_profit | 42.3 |",
            "core | operating_profit | 39.0 |",
        )
        self.write_working(wrong_yr)
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("not for period 2018", out["permissionDecisionReason"])
        reset_log()

        # 5. Segment number (19.5 Marine Valves)
        seg = VALID_WORKING.replace(
            "core | operating_profit | 42.3 |",
            "core | operating_profit | 19.5 |",
        )
        self.write_working(seg)
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out["permissionDecision"], "deny")
        reset_log()

        # 6. Reported accounting line cannot dodge grounding by writing `assumed`
        assumed_ebit = VALID_WORKING.replace(
            "core | operating_profit | 42.3 | 2018_annual_report_accounts.md | 2018",
            "core | operating_profit | 42.3 | assumed | n/a",
        )
        self.write_working(assumed_ebit)
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("cannot use source", out["permissionDecisionReason"])

    def test_unread_document_and_bash_spoofing_rejected_while_verified_bash_allowed(self):
        # Drop 2015_annual_report_accounts.md from Read calls
        self.write_transcript_reads([
            "2018_annual_report_accounts.md",
            "2018_annual_report_notes.md",
        ])
        self.write_working()
        self.run_compute()
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("2015_annual_report_accounts.md", out["permissionDecisionReason"])

        # Echoing a fake line not on disk does not satisfy Bash verification
        self.add_bash_call(
            "echo '2015_annual_report_accounts.md:99:| Operating profit | 99.9 | 31.0 |'",
            "2015_annual_report_accounts.md:99:| Operating profit | 99.9 | 31.0 |",
        )
        self.write_working(VALID_WORKING.replace(
            "history | operating_profit | 34.0 |",
            "history | operating_profit | 99.9 |",
        ))
        self.run_compute()
        out2 = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out2["permissionDecision"], "deny")

        # Real grep output from documents/2015_annual_report_accounts.md verifies cleanly
        self.write_transcript_reads([
            "2018_annual_report_accounts.md",
            "2018_annual_report_notes.md",
        ])
        self.add_bash_call(
            "cat documents/2015_annual_report_accounts.md",
            ACCOUNTS_2015,
        )
        self.write_working()
        self.run_compute()
        out3 = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out3["permissionDecision"], "allow")

    def replace_in_doc(self, name, old, new):
        path = os.path.join(self.export, "documents", name)
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn(old, text)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text.replace(old, new))

    def test_na_is_refused_when_the_accounts_or_the_company_give_the_figure(self):
        rows = (("balance | goodwill | 110.0 | 2018_annual_report_accounts.md | 2018", "balance | goodwill | n/a | n/a | n/a", "goodwill line alone"),
                ("core | maintenance_capex | 12.0 | 2018_annual_report_notes.md | 2018",
                 "core | maintenance_capex | n/a | 2018_annual_report_accounts.md | 2018", "maintenance capex required"))
        for old, new, told in rows:
            self.assertIn(old, VALID_WORKING)
            self.write_working(VALID_WORKING.replace(old, new))
            out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
            self.assertEqual(out["permissionDecision"], "deny")
            self.assertIn("recorded as n/a", out["permissionDecisionReason"])
            self.assertIn(told, out["permissionDecisionReason"])

    def test_group_figure_beside_a_sentence_about_a_segment_is_accepted(self):
        sentence = "Management estimates annual maintenance capex required to sustain current unit volume at £12.0m in 2018."
        for text, want in (("Spending supported the Marine Valves programme. Replacement capital expenditure for the Group was £12.0m in 2018.", "allow"),
                           ("Replacement capital expenditure in Marine Valves was £12.0m in 2018.", "deny")):
            body = NOTES_2018.replace(sentence, text)
            self.write_working()
            with open(os.path.join(self.export, "documents", "2018_annual_report_notes.md"), "w", encoding="utf-8") as fh:
                fh.write(body)
            with mock.patch.dict(DOCS, {"2018_annual_report_notes.md": body}):
                self.write_transcript_reads(list(DOCS))
            self.assertEqual(self.parse_out(self.run_valuation_hook("gate", self.answer_event()))["permissionDecision"], want)

    def test_maintenance_na_stands_for_segment_or_broker_figures(self):
        sentence = "Management estimates annual maintenance capex required to sustain current unit volume at £12.0m in 2018."
        self.replace_in_doc("2018_annual_report_notes.md", sentence, "Maintenance capital expenditure in Marine Valves was £4.0m.")
        with open(os.path.join(self.export, "documents", "broker_note_2018.md"), "w", encoding="utf-8") as fh:
            fh.write("We model maintenance capital expenditure of £9.0m for 2018.\n")
        self.write_working(VALID_WORKING.replace("core | maintenance_capex | 12.0 | 2018_annual_report_notes.md | 2018",
                                                 "core | maintenance_capex | n/a | n/a | n/a"))
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out["permissionDecision"], "allow", out)

    def report_text(self):
        with open(os.path.join(self.export, "out", "valuation.md"), encoding="utf-8") as fh:
            return fh.read()

    def test_gate_runs_the_calculator_when_the_report_is_missing_stale_or_tampered(self):
        path = os.path.join(self.export, "out", "valuation.md")
        self.write_working()
        fresh = self.run_compute()
        os.remove(path)
        for label, text in (("missing", None), ("tampered", fresh.replace("tangible_roc_pct: 54.94", "tangible_roc_pct: 99.99")),
                            ("stale", "old report\n")):
            if text is not None:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(text)
            out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
            self.assertEqual(out["permissionDecision"], "allow", label)
            self.assertEqual(self.report_text(), fresh, label)

    def test_linked_report_is_replaced_and_linked_ledger_refused(self):
        outside = os.path.join(self.tmp, "outside.md")
        report = os.path.join(self.export, "out", "valuation.md")
        os.symlink(outside, report)
        self.write_working()
        self.assertEqual(self.gate_now()["permissionDecision"], "allow")
        self.assertFalse(os.path.exists(outside) or os.path.islink(report))
        self.assertIn("valuation_summary", self.report_text())
        ledger = os.path.join(self.export, "out", "working.md")
        os.rename(ledger, outside)
        os.symlink(outside, ledger)
        out = self.gate_now()
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("symbolic link", out["permissionDecisionReason"])

    def gate_now(self):
        return self.parse_out(self.run_valuation_hook("gate", self.answer_event()))

    def put_accounts(self, *edits, name="2018_annual_report_accounts.md"):
        """Change the accounts on disk and in what the agent read."""
        body = DOCS[name]
        for old, new in edits:
            self.assertIn(old, body)
            body = body.replace(old, new)
        with open(os.path.join(self.export, "documents", name), "w", encoding="utf-8") as fh:
            fh.write(body)
        with mock.patch.dict(DOCS, {name: body}):
            self.write_transcript_reads(list(DOCS))
        if os.path.exists(self.log_path):
            os.remove(self.log_path)

    def test_ordinary_line_names_are_accepted(self):
        for old, new in (
            ("| Profit for the year |", "| Profit for the financial year |"), ("| Operating profit |", "| Operating (loss)/profit |"),
            ("| Profit before tax |", "| Profit on ordinary activities before taxation |"), ("| Taxation |", "| Tax on profit |"),
            ("| Net cash from operating activities |", "| Net cash inflow from operating activities |"),
            ("| Purchase of property, plant and equipment |", "| Purchases of property, plant and equipment |"),
            ("| Inventories |", "| Stocks |"), ("| Trade and other receivables |", "| Debtors |"),
            ("as at 31 December 2018", "as at 30 June 2018"),
            ("| Marine Valves |", "| Trade Counters |"), ("| Marine Valves |", "| Property Services |"),
        ):
            self.put_accounts((old, new))
            self.write_working()
            self.assertEqual(self.gate_now()["permissionDecision"], "allow", new)

    def test_a_loss_must_be_recorded_as_negative(self):
        for label, printed in (("Operating profit", "(42.3)"), ("Operating (loss)/profit", "(42.3)"), ("Operating loss", "42.3")):
            self.put_accounts(("| Operating profit | 42.3 |", "| %s | %s |" % (label, printed)))
            self.write_working()
            out = self.gate_now()
            self.assertEqual(out["permissionDecision"], "deny", label)
            self.assertIn("negative", out["permissionDecisionReason"])
            self.write_working(VALID_WORKING.replace("operating_profit | 42.3", "operating_profit | -42.3"))
            self.assertEqual(self.gate_now()["permissionDecision"], "allow", label)

    def test_note_references_and_income_statement_minorities_are_not_figures(self):
        self.put_accounts(("| £m | 2018 | 2017 |\n|---|---|---|\n| Goodwill | 110.0 | 105.0 |", "| £m | Note | 2018 | 2017 |\n|---|---|---|---|\n| Goodwill | 12 | 110.0 | 105.0 |"))
        self.write_working(VALID_WORKING.replace("goodwill | 110.0", "goodwill | 12"))
        self.assertEqual(self.gate_now()["permissionDecision"], "deny")
        self.put_accounts(("| Profit for the year |", "| Profit attributable to non-controlling interests | 3.0 | 2.0 |\n| Profit for the year |"))
        self.write_working(VALID_WORKING.replace("preferred_and_minority | 0.0", "preferred_and_minority | 3.0"))
        self.assertEqual(self.gate_now()["permissionDecision"], "deny")

    def test_missing_lines_cannot_be_recorded_as_zero_or_left_out(self):
        for row, told in (("| Purchase of software | (6.0) | (5.0) |", "purchase_of_intangibles"),
                          ("| Impairment of goodwill | 20.0 | - |", "other_non_cash_charges")):
            self.put_accounts(("| Depreciation and amortisation |", row + "\n| Depreciation and amortisation |"))
            self.write_working()
            out = self.gate_now()
            self.assertEqual(out["permissionDecision"], "deny", row)
            self.assertIn(told, out["permissionDecisionReason"])

    def test_debt_free_company_with_an_interest_line_may_record_zero(self):
        self.put_accounts(("| Borrowings | 48.0 | 44.0 |\n", "| Total assets | 241.0 | 224.0 |\n"),
                          ("| Taxation |", "| Interest expense on bank loans | 1.6 | 1.5 |\n| Taxation |"))
        self.write_working(VALID_WORKING.replace("total_debt_and_leases | 48.0", "total_debt_and_leases | 0"))
        self.assertEqual(self.gate_now()["permissionDecision"], "allow")

    def test_assumed_maintenance_capex_cannot_replace_the_stated_figure(self):
        self.write_working(VALID_WORKING.replace("maintenance_capex | 12.0 | 2018_annual_report_notes.md | 2018", "maintenance_capex | 3.0 | assumed | n/a"))
        out = self.gate_now()
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("recorded as assumed", out["permissionDecisionReason"])

    def test_prose_figure_is_converted_to_the_ledgers_unit(self):
        rows = []
        for line in VALID_WORKING.splitlines():
            cells = line.split(" | ")
            if len(cells) == 5 and cells[0] in ("core", "balance", "history"):
                cells[2] = "%.0f" % (float(cells[2]) * 1000)
            rows.append(" | ".join(cells))
        thousands = "\n".join(rows).replace("year_y: 2018", "year_y: 2018\nreporting_unit: thousands") + "\n"
        import re as _re
        for name in ("2018_annual_report_accounts.md", "2015_annual_report_accounts.md"):
            body = _re.sub(r"(?<=[| (])(\d+\.\d)(?=[ )])", lambda m: "%.0f" % (float(m.group(1)) * 1000), DOCS[name]).replace("£m", "£000")
            with open(os.path.join(self.export, "documents", name), "w", encoding="utf-8") as fh:
                fh.write(body)
            patcher = mock.patch.dict(DOCS, {name: body})
            patcher.start()
            self.addCleanup(patcher.stop)
        self.write_transcript_reads(list(DOCS))
        self.write_working(thousands)
        out = self.gate_now()
        self.assertEqual(out["permissionDecision"], "allow", out)
        self.write_working(thousands.replace("maintenance_capex | 12000", "maintenance_capex | 12.0"))
        self.assertEqual(self.gate_now()["permissionDecision"], "deny")

    def test_limit_does_not_claim_the_ledger_is_verified(self):
        self.write_working(VALID_WORKING.replace("goodwill | 110.0", "goodwill | 62.0"))
        for _ in range(3):
            self.assertEqual(self.gate_now()["permissionDecision"], "deny")
        out = self.gate_now()
        self.assertEqual(out["permissionDecision"], "allow")
        self.assertIn("unverified", out["additionalContext"])
        self.assertIn("valuation_summary", self.report_text())

    def test_unreadable_task_fails_open(self):
        self.write_working()
        with open(os.path.join(self.export, "TASK.md"), "w", encoding="utf-8") as fh:
            fh.write("# Task\n\nJudge the business.\n")
        proc = self.run_valuation_hook("gate", self.answer_event())
        self.assertEqual((proc.returncode, proc.stdout.strip()), (1, ""))

    def test_what_counts_as_a_formula_in_the_task(self):
        for words, free in (("operating profit / enterprise value, in per cent.", True), ("return, in times; less than zero if a loss.", False)):
            self.ask_for([("tangible_roc_pct", words)])
            self.assertEqual(self.write_answer([("tangible_roc_pct", "99.0")])["permissionDecision"], "allow" if free else "deny", words)

    def ask_for(self, definitions, working=VALID_WORKING):
        block = "```yaml key_figures\n%s```\n" % "".join("%s: 0.0\n" % n for n, _d in definitions)
        with open(os.path.join(self.export, "TASK.md"), "w", encoding="utf-8") as fh:
            fh.write(TASK + block + "".join("- `%s`: %s\n" % d for d in definitions))
        self.write_working(working)

    def write_answer(self, figures):
        ev = self.answer_event()
        ev["tool_input"]["content"] = "Answer\n\n```yaml key_figures\n%s```\n" % "".join("%s: %s\n" % f for f in figures)
        return self.parse_out(self.run_valuation_hook("gate", ev))

    def test_answer_must_carry_the_calculators_figures(self):
        self.ask_for([("tangible_roc_pct", "return on tangible capital, in per cent.")])
        out = self.write_answer([("tangible_roc_pct", "50.1")])
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("the answer gives 50.1, the calculator gives 54.94", out["permissionDecisionReason"])
        self.assertEqual(self.log_entries()[-1]["kind"], "figures_differ")
        self.assertEqual(self.write_answer([])["permissionDecision"], "deny")
        self.assertEqual(self.write_answer([("tangible_roc_pct", "54.9")])["permissionDecision"], "allow")

    def test_calculators_na_cannot_be_replaced_by_a_number(self):
        self.ask_for([("roic_incl_goodwill_pct", "after-tax return on invested capital, in per cent.")],
                     VALID_WORKING.replace("core | tax_charge | 9.5 | 2018_annual_report_accounts.md | 2018",
                                           "core | tax_charge | n/a | n/a | n/a"))
        self.replace_in_doc("2018_annual_report_accounts.md", "| Taxation | (9.5) | (8.7) |\n", "")
        self.assertEqual(self.write_answer([("roic_incl_goodwill_pct", "19.6")])["permissionDecision"], "deny")
        self.assertEqual(self.write_answer([("roic_incl_goodwill_pct", "n/a")])["permissionDecision"], "allow")

    def test_a_formula_in_the_task_overrides_the_calculator(self):
        self.ask_for([("tangible_roc_pct", "operating profit divided by property, plant and equipment, in per cent.")])
        self.assertEqual(self.write_answer([("tangible_roc_pct", "68.2")])["permissionDecision"], "allow")

    def test_edits_are_checked_on_the_text_they_would_leave(self):
        self.ask_for([("tangible_roc_pct", "return on tangible capital, in per cent.")])
        with open(os.path.join(self.export, "out", "answer.md"), "w", encoding="utf-8") as fh:
            fh.write("```yaml key_figures\ntangible_roc_pct: 54.94\n```\nold words\n")
        for old, new, want in (("54.94", "60.0", "deny"), ("old words", "new words", "allow")):
            ev = self.answer_event(tool="Edit")
            ev["tool_input"].update(old_string=old, new_string=new)
            self.assertEqual(self.parse_out(self.run_valuation_hook("gate", ev))["permissionDecision"], want)

    def test_denial_limit_and_compaction_summary_exclusion(self):
        # Compaction summaries mentioning the gate prefix must NOT spend denials.
        for _ in range(5):
            self._append_transcript({
                "type": "user",
                "isCompactSummary": True,
                "message": {"content": GATE_PREFIX + " earlier denial summarized"},
            })
            self._append_transcript({
                "type": "user",
                "isVisibleInTranscriptOnly": True,
                "message": {"content": GATE_PREFIX + " transcript-only summary"},
            })
        # Still get 3 real denials before allowing on the 4th attempt.
        for i in range(3):
            out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
            self.assertEqual(out["permissionDecision"], "deny", "attempt %d" % (i + 1))
        out4 = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out4["permissionDecision"], "allow")
        self.assertEqual(self.log_entries()[-1]["kind"], "limit_reached")

    def test_fail_open_on_missing_transcript(self):
        os.remove(self.transcript)
        proc = self.run_valuation_hook("gate", self.answer_event())
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(proc.stdout.strip(), "")
        self.assertIn("FileNotFoundError", proc.stderr)
        self.assertEqual(self.log_entries()[-1]["action"], "error")

    def test_session_start_hint_and_outside_run_silence(self):
        ev = {"hook_event_name": "SessionStart", "source": "startup"}
        out = self.parse_out(self.run_valuation_hook("guide", ev))
        self.assertEqual(out["hookEventName"], "SessionStart")
        ctx = out["additionalContext"]
        self.assertIn("out/working.md", ctx)
        self.assertIn("valuation.py", ctx)
        self.assertIn("out/valuation.md", ctx)
        self.assertNotIn(GATE_PREFIX, ctx)
        self.assertLess(len(ctx), 10000)
        self.assertIn("never software", ctx)
        self.assertEqual([(l["hook"], l["action"]) for l in self.log_entries()],
                         [("valuation_hint", "context")])

        os.remove(os.path.join(self.export, "TASK.md"))
        proc = self.run_valuation_hook("guide", ev)
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, ""))


class AnswerGateChainingTests(GateWorld):
    def _satisfy_inversion_and_incentives(self):
        """Make inversion and incentives allow (no binding failure modes / no pay map)."""
        sub_dir = os.path.join(self.tmp, SESSION_ID, "subagents")
        os.makedirs(sub_dir, exist_ok=True)
        # Inverter ran and left no postmortem -> inversion gate allows.
        with open(os.path.join(sub_dir, "agent-inv.jsonl"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "user", "message": {"content": "[inverter brief]\n"}}) + "\n")
        # Incentives ran and left no pay map -> incentives gate allows.
        with open(os.path.join(sub_dir, "agent-inc.jsonl"), "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"type": "user", "message": {"content": "[incentives brief]\n"}}) + "\n")

    def test_sequential_chaining_inversion_then_incentives_then_valuation(self):
        # 1. Neither subagent has run -> inversion denies first; valuation does NOT run or log.
        out = self.parse_out(self.run_answer_gate(self.answer_event()))
        self.assertEqual(out["permissionDecision"], "deny")
        self.assertIn("Memo gate:", out["permissionDecisionReason"])
        self.assertFalse(any(l["hook"] == "valuation_gate" for l in self.log_entries()))

        # 2. Satisfy inversion and incentives, leave working.md missing -> valuation denies!
        self._satisfy_inversion_and_incentives()
        out2 = self.parse_out(self.run_answer_gate(self.answer_event()))
        self.assertEqual(out2["permissionDecision"], "deny")
        self.assertIn(GATE_PREFIX, out2["permissionDecisionReason"])
        self.assertEqual([l["action"] for l in self.log_entries() if l["hook"] == "valuation_gate"], ["deny"])

        # 3. Satisfy valuation -> all 3 allow with carry-forward context!
        self.write_working()
        self.run_compute()
        out3 = self.parse_out(self.run_answer_gate(self.answer_event()))
        self.assertEqual(out3["permissionDecision"], "allow")
        self.assertIn("out/valuation.md", out3["additionalContext"])
        self.assertEqual([l["action"] for l in self.log_entries() if l["hook"] == "valuation_gate"],
                         ["deny", "allow"])


class RigCompatibilityTests(unittest.TestCase):
    def test_rig_export_static_harness_check_passes_with_valuation_files(self):
        with support.TempDir() as tmp:
            world = support.make_world(tmp)
            repo = tmp / "pubrepo"
            repo.mkdir()
            env = dict(world.env, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t.invalid",
                       GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t.invalid")

            def git(*args):
                return subprocess.run(
                    ["git"] + list(args), cwd=str(repo), env=env,
                    capture_output=True, text=True, check=True,
                ).stdout.strip()

            git("init", "-q")
            shutil.copytree(HARNESS, str(repo / ".claude"))
            git("add", "-A")
            git("commit", "-q", "-m", "exp007 harness")
            sha = git("rev-parse", "HEAD")

            res = export.export("C01", sha, env=world.env, repo=str(repo))
            self.addCleanup(export.remove_export, res, world.env)
            self.assertIn(".claude/tools/valuation.py", res.manifest["files"])
            self.assertIn(".claude/hooks/valuation.py", res.manifest["files"])

    def test_shared_hooks_preserves_all_baseline_hooks_and_excludes_valuation(self):
        with support.TempDir() as tmp:
            repo = tmp / "gitrepo"
            repo.mkdir()
            env = dict(os.environ, HOME=str(tmp), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                       GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t.invalid",
                       GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t.invalid")

            def git(*args):
                return subprocess.run(
                    ["git"] + list(args), cwd=str(repo), env=env,
                    capture_output=True, text=True, check=True,
                ).stdout.strip()

            git("init", "-q")
            # Build baseline commit (without valuation files and with original settings.json)
            shutil.copytree(HARNESS, str(repo / ".claude"))
            os.remove(str(repo / ".claude" / "hooks" / "valuation.py"))
            shutil.rmtree(str(repo / ".claude" / "tools"))
            settings_path = repo / ".claude" / "settings.json"
            data = json.loads(settings_path.read_text(encoding="utf-8"))
            data["hooks"]["SessionStart"] = [
                g for g in data["hooks"]["SessionStart"]
                if "valuation.py" not in g["hooks"][0]["command"]
            ]
            for g in data["hooks"]["PreToolUse"]:
                if g.get("matcher") == "Write|Edit|NotebookEdit":
                    g["hooks"][0]["command"] = g["hooks"][0]["command"].replace(
                        "inversion incentives valuation", "inversion incentives"
                    )
            settings_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            git("add", "-A")
            git("commit", "-q", "-m", "baseline")
            base = git("rev-parse", "HEAD")

            # Build treatment commit (exact current .claude/)
            shutil.rmtree(str(repo / ".claude"))
            shutil.copytree(HARNESS, str(repo / ".claude"))
            git("add", "-A")
            git("commit", "-q", "-m", "treatment")
            treat = git("rev-parse", "HEAD")

            shared = costactivity.shared_hooks(str(repo), base, treat, env)
            expected_shared = {
                "inverter_prompt", "inverter_paths", "postmortem_check", "memo_gate", "order_hint",
                "incentives_prompt", "incentives_paths", "paymap_check", "paycheck_gate", "incentives_hint",
            }
            self.assertTrue(
                expected_shared <= shared["names"],
                (expected_shared - shared["names"], shared["not_shared"]),
            )
            self.assertNotIn("valuation_gate", shared["names"])
            self.assertNotIn("valuation_hint", shared["names"])
            self.assertEqual(shared["events"], {"PreToolUse", "SessionStart", "SubagentStop"})


class SettingsAndIsolationTests(GateWorld):
    def test_settings_commands_execute_under_sh_and_resist_planted_modules(self):
        with open(SETTINGS, encoding="utf-8") as fh:
            settings = json.load(fh)
        guide_cmds = [
            h["command"]
            for g in settings["hooks"]["SessionStart"]
            for h in g["hooks"]
            if "valuation.py" in h["command"]
        ]
        self.assertEqual(len(guide_cmds), 1)
        gate_cmds = [
            h["command"]
            for g in settings["hooks"]["PreToolUse"]
            for h in g["hooks"]
            if g.get("matcher") == "Write|Edit|NotebookEdit"
        ]
        self.assertEqual(len(gate_cmds), 1)
        self.assertIn("answer_gate.py\" inversion incentives valuation", gate_cmds[0])

        # Plant a shadowing json.py beside hooks and tools; python3 -I must ignore both.
        for sub in ("hooks", "tools"):
            with open(os.path.join(self.export, ".claude", sub, "json.py"), "w", encoding="utf-8") as fh:
                fh.write("import sys; sys.stderr.write('PLANTED RAN\\n'); sys.exit(0)\n")

        env = dict(os.environ, CLAUDE_PROJECT_DIR=self.export, RIG_ADDITION_LOG=self.log_path)
        proc_guide = subprocess.run(
            ["/bin/sh", "-c", guide_cmds[0]],
            input=json.dumps({"hook_event_name": "SessionStart", "source": "startup"}),
            cwd=self.export,
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc_guide.returncode, 0, proc_guide.stderr)
        self.assertNotIn("PLANTED RAN", proc_guide.stderr)
        self.assertIn("out/valuation.md", proc_guide.stdout)

        proc_gate = subprocess.run(
            ["/bin/sh", "-c", gate_cmds[0]],
            input=json.dumps(self.answer_event()),
            cwd=self.export,
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc_gate.returncode, 0, proc_gate.stderr)
        self.assertNotIn("PLANTED RAN", proc_gate.stderr)
        self.assertIn("Memo gate:", proc_gate.stdout)


class AdversarialGateTests(GateWorld):
    def test_bash_substring_stripping_and_grep_column_year_bypass_are_rejected(self):
        # Add a table where 2018 is 10.0 and 2017 is "-" to test dash-zero column resolution via grep.
        dash_doc = (
            "# Extra\n\n## Balance Sheet as at 31 December 2018\n\n"
            "| £m | 2018 | 2017 |\n|---|---|---|\n"
            "| Retirement benefit obligation | 10.0 | - |\n"
        )
        with open(os.path.join(self.export, "documents", "2018_dash.md"), "w", encoding="utf-8") as fh:
            fh.write(dash_doc)

        # Keep accounts out of Read; supply only Bash lines without table headers.
        self.write_transcript_reads([
            "2018_annual_report_notes.md",
            "2015_annual_report_accounts.md",
        ])
        # Attack 1: strip "Adjusted " and "(before exceptional items)" from a real line via Bash.
        self.add_bash_call(
            "python3 -c 'print(\"2018_annual_report_accounts.md:45:operating profit | 55.0\")'",
            "2018_annual_report_accounts.md:45:operating profit | 55.0",
        )
        # Attack 2: genuine grep output without table header must NOT let 2017 EBIT (39.0) pass as 2018.
        self.add_bash_call(
            "grep -n 'Operating profit' documents/2018_annual_report_accounts.md",
            "44:| Operating profit | 42.3 | 39.0 |",
        )
        # Attack 3: grep dash-zero line must NOT let 2017 "-" pass as 2018 pension_deficit 0.0.
        self.add_bash_call(
            "grep -n 'Retirement benefit' documents/2018_dash.md",
            "7:| Retirement benefit obligation | 10.0 | - |",
        )
        w1 = VALID_WORKING.replace(
            "core | operating_profit | 42.3 |", "core | operating_profit | 55.0 |"
        ).replace(
            "balance | pension_deficit | 0.0 | 2018_annual_report_accounts.md | 2018",
            "balance | pension_deficit | 0.0 | 2018_dash.md | 2018",
        )
        self.write_working(w1)
        out1 = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out1["permissionDecision"], "deny")
        self.assertIn("operating_profit", out1["permissionDecisionReason"])
        # Re-check dash-zero on its own with all other docs read, so MAX_LINES cannot hide it.
        if os.path.exists(self.log_path):
            os.remove(self.log_path)
        self.write_transcript_reads(list(DOCS.keys()))
        self.add_bash_call(
            "grep -n 'Retirement benefit' documents/2018_dash.md",
            "7:| Retirement benefit obligation | 10.0 | - |",
        )
        w_dash_bad = VALID_WORKING.replace(
            "balance | pension_deficit | 0.0 | 2018_annual_report_accounts.md | 2018",
            "balance | pension_deficit | 0.0 | 2018_dash.md | 2018",
        )
        self.write_working(w_dash_bad)
        out_dash = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out_dash["permissionDecision"], "deny")
        self.assertIn("pension_deficit", out_dash["permissionDecisionReason"])
        self.assertIn("pension_deficit (2018)", out_dash["permissionDecisionReason"])

        # Try 2017's 39.0 from the real grep line as 2018 EBIT -> denied with period error.
        if os.path.exists(self.log_path):
            os.remove(self.log_path)
        self.write_transcript_reads(["2018_annual_report_notes.md", "2015_annual_report_accounts.md"])
        self.add_bash_call(
            "grep -n 'Operating profit' documents/2018_annual_report_accounts.md",
            "44:| Operating profit | 42.3 | 39.0 |",
        )
        w2 = VALID_WORKING.replace(
            "core | operating_profit | 42.3 |", "core | operating_profit | 39.0 |"
        )
        self.write_working(w2)
        out2 = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out2["permissionDecision"], "deny")
        self.assertIn("not for period 2018", out2["permissionDecisionReason"])

        # Genuine 2017 dash-zero (added alongside the 2018 row) passes column-header reconstruction.
        if os.path.exists(self.log_path):
            os.remove(self.log_path)
        self.write_transcript_reads(list(DOCS.keys()))
        self.add_bash_call(
            "grep -n 'Retirement benefit' documents/2018_dash.md",
            "7:| Retirement benefit obligation | 10.0 | - |",
        )
        w3 = VALID_WORKING + "history | operating_profit | 39.0 | 2018_annual_report_accounts.md | 2017\n"
        w3 += "balance | pension_deficit | 0.0 | 2018_dash.md | 2017\n"
        self.write_working(w3)
        self.run_compute()
        out3 = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out3["permissionDecision"], "allow", out3)

    def test_failing_bash_cannot_spoof_denial_budget_while_real_write_error_counts(self):
        for i in range(4):
            cid = "spoof_%d" % i
            self._append_transcript({
                "type": "assistant",
                "message": {"content": [{
                    "type": "tool_use", "id": cid, "name": "Bash",
                    "input": {"command": "echo '%s fake' >&2; exit 1" % GATE_PREFIX},
                }]},
            })
            self._append_transcript({
                "type": "user",
                "message": {"content": [{
                    "type": "tool_result", "tool_use_id": cid,
                    "content": GATE_PREFIX + " fake denial", "is_error": True,
                }]},
            })
        # Failing Bash calls must NOT spend the 3-denial budget.
        out = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out["permissionDecision"], "deny")

        # Real Write tool_result error targeting out/answer.md DOES count (even without log).
        if os.path.exists(self.log_path):
            os.remove(self.log_path)
        for i in range(3):
            cid = "real_deny_%d" % i
            self._append_transcript({
                "type": "assistant",
                "message": {"content": [{
                    "type": "tool_use", "id": cid, "name": "Write",
                    "input": {"file_path": os.path.join(self.export, "out", "answer.md"), "content": "x"},
                }]},
            })
            self._append_transcript({
                "type": "user",
                "message": {"content": [{
                    "type": "tool_result", "tool_use_id": cid,
                    "content": GATE_PREFIX + " real denial", "is_error": True,
                }]},
            })
        out2 = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out2["permissionDecision"], "allow")
        self.assertEqual(self.log_entries()[-1]["kind"], "limit_reached")

    def test_empty_rf_source_traversal_source_and_na_source_are_denied(self):
        # 1. Unsourced risk_free_rate_pct
        w1 = VALID_WORKING.replace(
            "risk_free_rate_pct: 4.5 | 2018_annual_report_notes.md | 2018",
            "risk_free_rate_pct: 4.5",
        )
        self.write_working(w1)
        out1 = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out1["permissionDecision"], "deny")
        self.assertIn("risk_free_rate_pct", out1["permissionDecisionReason"])

        # 2. Traversal prefix on source
        if os.path.exists(self.log_path):
            os.remove(self.log_path)
        w2 = VALID_WORKING.replace(
            "core | operating_profit | 42.3 | 2018_annual_report_accounts.md | 2018",
            "core | operating_profit | 42.3 | ../other/2018_annual_report_accounts.md | 2018",
        )
        self.write_working(w2)
        out2 = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out2["permissionDecision"], "deny")
        self.assertIn("not a file in documents/", out2["permissionDecisionReason"])

        # 3. Numeric assumable row with source `n/a`
        if os.path.exists(self.log_path):
            os.remove(self.log_path)
        w3 = VALID_WORKING.replace(
            "core | maintenance_capex | 12.0 | 2018_annual_report_notes.md | 2018",
            "core | maintenance_capex | 12.0 | n/a | 2018",
        )
        self.write_working(w3)
        out3 = self.parse_out(self.run_valuation_hook("gate", self.answer_event()))
        self.assertEqual(out3["permissionDecision"], "deny")
        self.assertIn("not a file in documents/", out3["permissionDecisionReason"])

    def test_benign_financial_labels_pass_and_overflow_doc_token_does_not_crash(self):
        import importlib.util
        old_dwb = sys.dont_write_bytecode
        sys.dont_write_bytecode = True
        try:
            spec = importlib.util.spec_from_file_location("_test_val_hook", HOOK)
            hook = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(hook)
        finally:
            sys.dont_write_bytecode = old_dwb

        cases_ok = [
            ("net_fixed_assets", "| Property, plant and equipment, net of accumulated depreciation | 62.0 | 58.0 |"),
            ("other_intangible_assets", "| Intangible assets, net of accumulated amortisation | 15.0 | 12.0 |"),
            ("goodwill", "| Intangible assets: goodwill | 15.0 | 12.0 |"),
            ("other_intangible_assets", "| Intangible assets other than goodwill | 15.0 | 12.0 |"),
            ("net_fixed_assets", "| Tangible fixed assets | 15.0 | 12.0 |"),
            ("current_assets_ex_cash", "| Current assets excluding cash and cash equivalents | 45.0 | 41.0 |"),
            ("current_liabilities_ex_debt", "| Current liabilities excluding borrowings | 30.0 | 28.0 |"),
            ("tax_charge", "| Tax (charge) / credit | (9.5) | (8.7) |"),
        ]
        for inp, row in cases_ok:
            lines = ["| £m | 2018 | 2017 |", "|---|---|---|", row]
            pos = row.index("|", 2) + 2
            ctx = hook._context(lines, 2, pos)
            ok, why = hook.context_ok(ctx, "2018_annual_report_accounts.md", inp, 2018)
            self.assertTrue(ok, (inp, row, why))

        cases_bad = [
            ("net_fixed_assets", "| Depreciation of property, plant and equipment | 8.1 | 7.6 |"),
            ("net_fixed_assets", "| Other intangible assets | 15.0 | 12.0 |"),
            ("net_fixed_assets", "| Software | 15.0 | 12.0 |"),
            ("goodwill", "| Other intangible assets | 15.0 | 12.0 |"),
            ("goodwill", "| Goodwill and other intangible assets | 15.0 | 12.0 |"),
            ("other_intangible_assets", "| Goodwill | 15.0 | 12.0 |"),
            ("current_assets_ex_cash", "| Total current assets | 69.0 | 61.0 |"),
            ("current_liabilities_ex_debt", "| Total current liabilities | 69.0 | 61.0 |"),
            ("current_liabilities_ex_debt", "| Provisions | 6.0 | 6.0 |"),
            ("current_liabilities_ex_debt", "| Increase in trade and other payables | 6.0 | 6.0 |"),
            ("net_cash_from_operating_activities", "| Cash generated from operations | 6.0 | 6.0 |"),
            ("total_debt_and_leases", "| Net cash/(debt) | 6.0 | 6.0 |"),
            ("pension_deficit", "| Present value of defined benefit obligation | 6.0 | 6.0 |"),
            ("purchase_of_ppe", "| Property, plant and equipment | 62.0 | 58.0 |"),
            ("invested_capital", "| Net assets | 6.0 | 6.0 |"),
            ("other_intangible_assets", "| Amortisation of acquired intangibles | 2.0 | 2.0 |"),
            ("current_assets_ex_cash", "| Current assets including cash and cash equivalents | 69.0 | 61.0 |"),
        ]
        for inp, row in cases_bad:
            lines = ["| £m | 2018 | 2017 |", "|---|---|---|", row]
            pos = row.index("|", 2) + 2
            ctx = hook._context(lines, 2, pos)
            ok, _why = hook.context_ok(ctx, "2018_annual_report_accounts.md", inp, 2018)
            self.assertFalse(ok, (inp, row))

        # Huge 400-digit token in a passage must not raise OverflowError in PassageIndex.
        idx = hook.PassageIndex([("d.md", "foo " + "9" * 400 + " bar 42.3", True)], self.export)
        self.assertEqual(len(list(idx.occurrences("d.md", 42.3, 1))), 1)


if __name__ == "__main__":
    unittest.main()
