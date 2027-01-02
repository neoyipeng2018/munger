"""Unit tests for .claude/tools/valuation.py (Experiment 007)."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL_PATH = os.path.join(REPO_ROOT, ".claude", "tools", "valuation.py")


def load_tool():
    spec = importlib.util.spec_from_file_location("_test_valuation_tool", TOOL_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


VAL = load_tool()

BASE_TASK = """# Task

Treat 14 May 2019 as today's date.

You are analysing Example Holdings plc as of 14 May 2019. Use only the documents in the `documents/` folder.
The share price is GBP 4.00 and there are 100,000,000 shares in issue.
"""

BASE_WORKING = """year_y: 2018
risk_free_rate_pct: 4.5 | 2018_annual_report.md | 2018
wacc_pct: 9.0 | assumed | n/a
maintenance_capex_basis: stated | 2018_annual_report_notes.md | 2018

# metric_group | input | value | source_file | period
core | operating_profit | 42.3 | 2018_annual_report_accounts.md | 2018
core | depreciation_and_amortization | 8.1 | 2018_annual_report_accounts.md | 2018
core | purchase_of_ppe | 15.1 | 2018_annual_report_accounts.md | 2018
core | maintenance_capex | 12.0 | 2018_annual_report_notes.md | 2018
core | net_cash_from_operating_activities | 38.4 | 2018_annual_report_accounts.md | 2018
core | profit_for_the_year | 31.2 | 2018_annual_report_accounts.md | 2018
core | tax_charge | 9.5 | 2018_annual_report_accounts.md | 2018
core | profit_before_tax | 40.7 | 2018_annual_report_accounts.md | 2018
core | revenue | 250.0 | 2018_annual_report_accounts.md | 2018
balance | current_assets_ex_cash | 45.0 | 2018_annual_report_accounts.md | 2018
balance | current_liabilities_ex_debt | 30.0 | 2018_annual_report_accounts.md | 2018
balance | net_fixed_assets | 62.0 | 2018_annual_report_accounts.md | 2018
balance | goodwill | 110.0 | 2018_annual_report_accounts.md | 2018
balance | other_intangible_assets | 7.0 | 2018_annual_report_accounts.md | 2018
balance | cash_and_short_term_deposits | 24.0 | 2018_annual_report_accounts.md | 2018
balance | operating_cash_needed | 5.0 | assumed | n/a
balance | total_debt_and_leases | 48.0 | 2018_annual_report_accounts.md | 2018
balance | preferred_and_minority | 0.0 | 2018_annual_report_accounts.md | 2018
balance | pension_deficit | 0.0 | 2018_annual_report_notes.md | 2018
history | operating_profit | 34.0 | 2015_annual_report_accounts.md | 2015
history | operating_profit | 36.5 | 2016_annual_report_accounts.md | 2016
history | operating_profit | 39.0 | 2017_annual_report_accounts.md | 2017
history | revenue | 200.0 | 2015_annual_report_accounts.md | 2015
history | invested_capital | 150.0 | 2015_annual_report_accounts.md | 2015
"""


class FormulaTests(unittest.TestCase):
    def test_baseline_full_calculation(self):
        res = VAL.compute_valuation(BASE_WORKING, BASE_TASK)
        m = res["metrics"]
        # Market cap = 4.00 * 100m = 400.0
        self.assertAlmostEqual(m["market_cap_m"], 400.0, places=4)
        # Excess cash = 24 - 5 = 19; EV = 400 + 48 + 0 + 0 - 19 = 429
        self.assertAlmostEqual(m["excess_cash_m"], 19.0, places=4)
        self.assertAlmostEqual(m["net_debt_m"], 24.0, places=4)
        self.assertAlmostEqual(m["enterprise_value_m"], 429.0, places=4)
        # NWC = 45 - 30 = 15; Tangible capital = 15 + 62 = 77
        self.assertAlmostEqual(m["net_working_capital_m"], 15.0, places=4)
        self.assertAlmostEqual(m["tangible_capital_m"], 77.0, places=4)
        self.assertAlmostEqual(m["tangible_roc_pct"], 42.3 / 77.0 * 100.0, places=4)
        self.assertAlmostEqual(m["ebit_ev_pct"], 42.3 / 429.0 * 100.0, places=4)
        # IC incl goodwill = 77 + 110 = 187
        self.assertAlmostEqual(m["invested_capital_incl_goodwill_m"], 187.0, places=4)
        self.assertAlmostEqual(m["effective_tax_rate_pct"], 9.5 / 40.7 * 100.0, places=4)
        nopat = 42.3 * (1.0 - 9.5 / 40.7)
        self.assertAlmostEqual(m["nopat_m"], nopat, places=4)
        self.assertAlmostEqual(m["pre_tax_roic_incl_goodwill_pct"], 42.3 / 187.0 * 100.0, places=4)
        self.assertAlmostEqual(m["roic_incl_goodwill_pct"], nopat / 187.0 * 100.0, places=4)
        self.assertAlmostEqual(
            m["goodwill_drag_pp"],
            (42.3 / 77.0 - 42.3 / 187.0) * 100.0,
            places=4,
        )
        # Net worth = 187 + 19 - 48 = 158; Faustmann = 400 / 158
        self.assertAlmostEqual(m["net_worth_m"], 158.0, places=4)
        self.assertAlmostEqual(m["faustmann_ratio_x"], 400.0 / 158.0, places=4)
        # Owner earnings = 31.2 + 8.1 - 12.0 = 27.3
        self.assertAlmostEqual(m["owner_earnings_m"], 27.3, places=4)
        # FCF = 38.4 - 15.1 = 23.3
        self.assertAlmostEqual(m["fcf_m"], 23.3, places=4)
        self.assertAlmostEqual(m["ocf_to_ebit_pct"], 38.4 / 42.3 * 100.0, places=4)
        self.assertAlmostEqual(m["cash_conversion_pct"], 23.3 / 31.2 * 100.0, places=4)
        # Normalised EBIT over [34.0, 36.5, 39.0, 42.3]: median = 37.75
        self.assertAlmostEqual(m["normalised_ebit_m"], 37.75, places=4)
        # Incremental ROIC over 2015-2018: delta IC = 187 - 150 = 37; delta NOPAT = (42.3 - 34.0)*(1 - 9.5/40.7)
        delta_nopat = (42.3 - 34.0) * (1.0 - 9.5 / 40.7)
        self.assertAlmostEqual(m["incremental_roic_pct"], delta_nopat / 37.0 * 100.0, places=4)
        # Flags: goodwill drag + maintenance capex > 1.15x D&A
        flag_text = "\n".join(res["flags"])
        self.assertIn("GOODWILL_DRAG_MATERIAL", flag_text)
        self.assertIn("MAINTENANCE_CAPEX_EXCEEDS_DA", flag_text)
        # Sensitivity grid has 3 WACC steps: 8%, 9%, 10%
        self.assertEqual([row["wacc_pct"] for row in res["sensitivity"]], [8.0, 9.0, 10.0])

    def test_negative_nwc_floored_at_zero(self):
        working = BASE_WORKING.replace(
            "balance | current_assets_ex_cash | 45.0 |",
            "balance | current_assets_ex_cash | 10.0 |",
        )
        res = VAL.compute_valuation(working, BASE_TASK)
        m = res["metrics"]
        self.assertAlmostEqual(m["net_working_capital_m"], -20.0, places=4)
        # Tangible capital = max(0, -20) + 62 = 62
        self.assertAlmostEqual(m["tangible_capital_m"], 62.0, places=4)
        self.assertAlmostEqual(m["tangible_roc_pct"], 42.3 / 62.0 * 100.0, places=4)
        self.assertTrue(any("floored at 0.0" in n for n in res["notes"]))

    def test_zero_and_negative_net_worth_returns_na_faustmann(self):
        working = BASE_WORKING.replace(
            "balance | total_debt_and_leases | 48.0 |",
            "balance | total_debt_and_leases | 250.0 |",
        )
        res = VAL.compute_valuation(working, BASE_TASK)
        m = res["metrics"]
        self.assertLess(m["net_worth_m"], 0.0)
        self.assertIsNone(m["faustmann_ratio_x"])
        self.assertIsNone(m["implied_roic_minus_wacc_pp"])
        self.assertTrue(any("NON_POSITIVE_NET_WORTH" in f for f in res["flags"]))

    def test_na_propagation_never_invents_defaults(self):
        working = BASE_WORKING.replace(
            "core | maintenance_capex | 12.0 | 2018_annual_report_notes.md | 2018",
            "core | maintenance_capex | n/a | n/a | n/a",
        ).replace(
            "balance | goodwill | 110.0 | 2018_annual_report_accounts.md | 2018",
            "balance | goodwill | n/a | n/a | n/a",
        )
        res = VAL.compute_valuation(working, BASE_TASK)
        m = res["metrics"]
        self.assertIsNone(m["owner_earnings_m"])
        self.assertIsNone(m["invested_capital_incl_goodwill_m"])
        self.assertIsNone(m["roic_incl_goodwill_pct"])
        self.assertIsNone(m["goodwill_drag_pp"])
        self.assertIsNone(m["net_worth_m"])
        self.assertIsNone(m["faustmann_ratio_x"])
        # Tangible ROC and FCF still compute because their inputs are present.
        self.assertIsNotNone(m["tangible_roc_pct"])
        self.assertIsNotNone(m["fcf_m"])
        # Implied growth falls back cleanly to fcf_m when owner_earnings_m is n/a.
        self.assertEqual(res["cf_base_name"], "fcf_m")
        self.assertIsNotNone(m["implied_growth_pct"])
        self.assertTrue(any("MAINTENANCE_CAPEX_UNESTIMATED" in f for f in res["flags"]))

    def test_minor_currency_pence_conversion(self):
        task = BASE_TASK.replace("GBP 4.00", "GBp 400.0")
        res = VAL.compute_valuation(BASE_WORKING, task)
        self.assertTrue(res["task"]["minor_currency"])
        self.assertAlmostEqual(res["metrics"]["market_cap_m"], 400.0, places=4)

        task_suffix = BASE_TASK.replace("GBP 4.00", "400p")
        res2 = VAL.compute_valuation(BASE_WORKING, task_suffix)
        self.assertTrue(res2["task"]["minor_currency"])
        self.assertAlmostEqual(res2["metrics"]["market_cap_m"], 400.0, places=4)

    def test_multi_row_summing_and_parentheses_negatives(self):
        working = BASE_WORKING.replace(
            "balance | total_debt_and_leases | 48.0 | 2018_annual_report_accounts.md | 2018",
            "balance | total_debt_and_leases | 35.0 | 2018_annual_report_accounts.md | 2018\n"
            "balance | total_debt_and_leases | (13.0) | 2018_annual_report_notes.md | 2018",
        )
        # Signed sum of 35.0 + (-13.0) = 22.0; check positive debt parts sum cleanly.
        working_pos = BASE_WORKING.replace(
            "balance | total_debt_and_leases | 48.0 | 2018_annual_report_accounts.md | 2018",
            "balance | total_debt_and_leases | 35.0 | 2018_annual_report_accounts.md | 2018\n"
            "balance | total_debt_and_leases | 13.0 | 2018_annual_report_notes.md | 2018",
        )
        res = VAL.compute_valuation(working_pos, BASE_TASK)
        self.assertAlmostEqual(res["metrics"]["enterprise_value_m"], 429.0, places=4)
        # Outflow printed as negative (15.1) still gives FCF = 38.4 - 15.1 = 23.3.
        working_neg_capex = BASE_WORKING.replace(
            "core | purchase_of_ppe | 15.1 |",
            "core | purchase_of_ppe | (15.1) |",
        )
        res2 = VAL.compute_valuation(working_neg_capex, BASE_TASK)
        self.assertAlmostEqual(res2["metrics"]["fcf_m"], 23.3, places=4)
        _ = VAL.compute_valuation(working, BASE_TASK)

    def test_reverse_dcf_convergence_and_absurd_pricing_flag(self):
        # Verify exact algebraic identity on reverse Gordon growth:
        # CF = 20, r = 9%, g = 4% -> V = 20 * 1.04 / 0.05 = 416.0
        self.assertAlmostEqual(VAL._reverse_gordon_growth(416.0, 20.0, 9.0), 4.0, places=9)
        # Verify 2-stage 10y reverse DCF round-trip at g = 17%, r = 9%, g_term = 3%:
        cf = 20.0
        r = 0.09
        g = 0.17
        g_term = 0.03
        pv = sum(cf * ((1 + g) ** t) / ((1 + r) ** t) for t in range(1, 11))
        pv += (cf * ((1 + g) ** 10) * (1 + g_term) / (r - g_term)) / ((1 + r) ** 10)
        solved = VAL._reverse_dcf_10y_cagr(pv, cf, 9.0)
        self.assertAlmostEqual(solved, 17.0, places=6)
        # Bounds & invalid inputs return None
        self.assertIsNone(VAL._reverse_dcf_10y_cagr(100.0, -5.0, 9.0))
        self.assertIsNone(VAL._reverse_dcf_10y_cagr(100.0, 5.0, 1.5))
        self.assertIsNone(VAL._reverse_dcf_10y_cagr(1e12, 1.0, 9.0))

        # High share price triggers IMPLAUSIBLE_IMPLIED_GROWTH and IMPLIED_EXCEEDS_HISTORICAL_GROWTH
        expensive_task = BASE_TASK.replace("GBP 4.00", "GBP 15.00")
        res = VAL.compute_valuation(BASE_WORKING, expensive_task)
        flag_text = "\n".join(res["flags"])
        self.assertIn("IMPLAUSIBLE_IMPLIED_GROWTH", flag_text)
        self.assertIn("IMPLIED_EXCEEDS_HISTORICAL_GROWTH", flag_text)
        self.assertGreater(res["metrics"]["implied_10y_cagr_pct"], 15.0)

    def test_peak_earnings_and_weak_cash_conversion_and_wacc_floor_flags(self):
        working = (
            BASE_WORKING
            .replace("wacc_pct: 9.0", "wacc_pct: 4.0")
            .replace("core | operating_profit | 42.3 |", "core | operating_profit | 80.0 |")
            .replace("core | net_cash_from_operating_activities | 38.4 |",
                     "core | net_cash_from_operating_activities | 45.0 |")
        )
        res = VAL.compute_valuation(working, BASE_TASK)
        flag_text = "\n".join(res["flags"])
        self.assertIn("WACC_BELOW_RISK_FREE", flag_text)
        self.assertIn("ABNORMAL_LATEST_EARNINGS", flag_text)
        self.assertIn("WEAK_CASH_CONVERSION", flag_text)

    def test_value_destructive_incremental_roic_flag(self):
        # Invested capital jumps from 100 -> 187 (+87) while EBIT only grows 40 -> 42.3 (+2.3)
        working = BASE_WORKING.replace(
            "history | operating_profit | 34.0 | 2015_annual_report_accounts.md | 2015",
            "history | operating_profit | 40.0 | 2015_annual_report_accounts.md | 2015",
        ).replace(
            "history | invested_capital | 150.0 | 2015_annual_report_accounts.md | 2015",
            "history | invested_capital | 100.0 | 2015_annual_report_accounts.md | 2015",
        )
        res = VAL.compute_valuation(working, BASE_TASK)
        self.assertLess(res["metrics"]["incremental_roic_pct"], 3.0)
        self.assertTrue(any("VALUE_DESTRUCTIVE_GROWTH" in f for f in res["flags"]))


class CliTests(unittest.TestCase):
    def test_cli_compute_writes_report_and_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "out"))
            with open(os.path.join(tmp, "TASK.md"), "w", encoding="utf-8") as fh:
                fh.write(BASE_TASK)
            with open(os.path.join(tmp, "out", "working.md"), "w", encoding="utf-8") as fh:
                fh.write(BASE_WORKING)

            env = dict(os.environ, CLAUDE_PROJECT_DIR=tmp)
            proc = subprocess.run(
                [sys.executable, "-I", TOOL_PATH, "compute"],
                cwd=tmp,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            out_path = os.path.join(tmp, "out", "valuation.md")
            self.assertTrue(os.path.isfile(out_path))
            with open(out_path, encoding="utf-8") as fh:
                written = fh.read()
            self.assertEqual(proc.stdout, written)
            self.assertIn("ledger_sha256: " + VAL.ledger_digest(BASE_WORKING), written)
            self.assertIn("faustmann_ratio_x: 2.53", written)
            self.assertIn("tangible_roc_pct: 54.94", written)

    def test_cli_refuses_missing_working_or_bad_args(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = subprocess.run(
                [sys.executable, "-I", TOOL_PATH],
                cwd=tmp,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 2)

            proc2 = subprocess.run(
                [sys.executable, "-I", TOOL_PATH, "compute", "--project-dir", tmp],
                cwd=tmp,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc2.returncode, 1)
            self.assertIn("file not found", proc2.stderr)

    def test_cli_refuses_symlinked_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "out"))
            with open(os.path.join(tmp, "TASK.md"), "w", encoding="utf-8") as fh:
                fh.write(BASE_TASK)
            with open(os.path.join(tmp, "out", "working.md"), "w", encoding="utf-8") as fh:
                fh.write(BASE_WORKING)
            target = os.path.join(tmp, "outside.txt")
            open(target, "w", encoding="utf-8").close()
            os.symlink(target, os.path.join(tmp, "out", "valuation.md"))

            proc = subprocess.run(
                [sys.executable, "-I", TOOL_PATH, "compute", "--project-dir", tmp],
                cwd=tmp,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("symlink", proc.stderr)

    def test_cli_reports_clean_error_when_out_parent_is_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "TASK.md"), "w", encoding="utf-8") as fh:
                fh.write(BASE_TASK)
            working_path = os.path.join(tmp, "working.md")
            with open(working_path, "w", encoding="utf-8") as fh:
                fh.write(BASE_WORKING)
            blocker = os.path.join(tmp, "out")
            with open(blocker, "w", encoding="utf-8") as fh:
                fh.write("not a dir\n")

            proc = subprocess.run(
                [sys.executable, "-I", TOOL_PATH, "compute", "--project-dir", tmp, "--working", working_path],
                cwd=tmp,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("valuation.py: error:", proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)


class AdversarialParsingTests(unittest.TestCase):
    def test_parenthesized_negatives_footnotes_and_overflow(self):
        for raw, expected in [
            ("(12.3m)", -12.3),
            ("(12.3%)", -12.3),
            ("($12.3)", -12.3),
            ("(£12.3m)", -12.3),
            ("(-4.5)", -4.5),
            ("12.3 (1)", 12.3),
            ("42.3 (note 4)", 42.3),
        ]:
            val, _dec, is_na = VAL.parse_value_cell(raw)
            self.assertFalse(is_na, raw)
            self.assertAlmostEqual(val, expected, places=6, msg=raw)
        # Huge digit run overflows float -> reported cleanly, never raises.
        val, _dec, is_na = VAL.parse_value_cell("9" * 400)
        self.assertEqual((val, is_na), (None, False))
        _h, _r, probs = VAL.parse_working("year_y: 2018\ncore | operating_profit | " + "9" * 400 + " | doc.md | 2018\n")
        self.assertTrue(any("unparsable" in p for p in probs), probs)

    def test_na_is_not_an_assumed_source_and_usx_c_minor_currencies_parse(self):
        self.assertNotIn("n/a", VAL.ASSUMED_SOURCES)
        _h, _r, probs = VAL.parse_working("year_y: 2018\ncore | maintenance_capex | 5.0 | n/a | n/a\n")
        self.assertTrue(any("period" in p for p in probs), probs)

        for price_str in ("400 USX", "400c"):
            res = VAL.parse_task("The share price is %s and there are 100,000,000 shares in issue." % price_str)
            self.assertTrue(res["minor_currency"], price_str)
            self.assertAlmostEqual(res["price_major"], 4.0, places=6, msg=price_str)

    def metrics(self, *edits, extra=""):
        text = BASE_WORKING
        for old, new in edits:
            self.assertIn(old, text)
            text = text.replace(old, new)
        return VAL.compute_valuation(text + extra, BASE_TASK)["metrics"]

    def test_bracketed_amounts_count_as_their_size(self):
        base = self.metrics()
        for inp in ("current_liabilities_ex_debt", "goodwill", "total_debt_and_leases", "maintenance_capex"):
            line = next(ln for ln in BASE_WORKING.splitlines() if "| %s |" % inp in ln)
            cells = line.split("|")
            cells[2] = " (%s) " % cells[2].strip()
            self.assertEqual(self.metrics((line, "|".join(cells))), base, inp)
        row = "core | other_non_cash_charges | %s | 2018_annual_report_accounts.md | 2018\n"
        self.assertEqual(self.metrics(extra=row % "(20.0)"), self.metrics(extra=row % "20.0"))
        self.assertAlmostEqual(self.metrics(extra=row % "(20.0)")["owner_earnings_m"], base["owner_earnings_m"] + 20.0)

    def test_year_y_history_row_does_not_double_the_core_row(self):
        self.assertEqual(self.metrics(extra="history | operating_profit | 42.3 | 2018_annual_report_accounts.md | 2018\n"),
                         self.metrics())

    def test_tax_credit_is_told_from_a_charge_by_the_profit_lines(self):
        line = next(ln for ln in BASE_WORKING.splitlines() if "| profit_for_the_year |" in ln)
        credit = self.metrics((line, "core | profit_for_the_year | 50.2 | 2018_annual_report_accounts.md | 2018"))
        self.assertLess(credit["effective_tax_rate_pct"], 0)
        self.assertGreater(self.metrics()["effective_tax_rate_pct"], 0)

    def test_loss_in_the_first_year_leaves_incremental_roic_na(self):
        row = "history | %s | %s | 2015_annual_report_accounts.md | 2015\n"
        taxed = row % ("tax_charge", "5.0") + row % ("profit_before_tax", "30.0")
        loss = row % ("tax_charge", "5.0") + row % ("profit_before_tax", "-3.0")
        self.assertIsNotNone(self.metrics(extra=taxed)["incremental_roic_pct"])
        self.assertIsNone(self.metrics(extra=loss)["incremental_roic_pct"])

    def test_share_count_in_words(self):
        for text, want in (("100 million", 100000000), ("1.25 billion", 1250000000), ("100,000,000", 100000000)):
            self.assertEqual(VAL.parse_task("The share price is GBP 4.00 and there are %s shares in issue." % text)["shares_in_issue"], want)

    def test_other_intangibles_are_recorded_but_never_counted(self):
        base = VAL.compute_valuation(BASE_WORKING, BASE_TASK)["metrics"]
        more = VAL.compute_valuation(BASE_WORKING.replace(
            "other_intangible_assets | 7.0", "other_intangible_assets | 70.0"), BASE_TASK)["metrics"]
        self.assertEqual(base, more)
        self.assertAlmostEqual(base["invested_capital_incl_goodwill_m"], 187.0, places=4)

    def test_retired_goodwill_name_is_refused_with_the_new_names(self):
        _h, _r, problems = VAL.parse_working(
            BASE_WORKING.replace("| goodwill |", "| goodwill_and_acquired_intangibles |"))
        self.assertEqual(len(problems), 1)
        self.assertIn("`goodwill`", problems[0])
        self.assertIn("`other_intangible_assets`", problems[0])

    def test_every_required_input_has_a_definition(self):
        self.assertLessEqual(set(VAL.REQUIRED_BASE_INPUTS), set(VAL.INPUT_DEFINITIONS))


if __name__ == "__main__":
    unittest.main()
