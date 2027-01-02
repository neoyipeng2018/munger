"""Deterministic Greenblatt, Spitznagel, and Buffett valuation calculator (Experiment 007).

Usage:
    python3 .claude/tools/valuation.py compute    (from the project root)

Reads:
    - ``out/working.md``: pipe-delimited financial inputs with exact document provenance
    - ``TASK.md``: case share price, currency, and shares in issue

Writes:
    - ``out/valuation.md`` (and prints the same report to stdout)

Standard library only. Propagates ``n/a`` cleanly whenever a required input is
absent or marked ``n/a`` rather than inventing defaults. Embeds the SHA-256
digest of ``out/working.md`` so a reader can tell which ledger a report came from.
The pre-answer gate recomputes the report in-process.
"""

import argparse
import errno
import hashlib
import math
import os
import re
import stat
import statistics
import sys

NA = "n/a"
NA_TOKENS = frozenset({"n/a", "na", "n.a.", "null", "none"})
ASSUMED_SOURCES = frozenset({"assumed", "estimate", "estimated", "assumption", "model"})

# Currency tokens quoted in minor units (1/100 of the major statement currency).
MINOR_CURRENCIES = frozenset({"p", "gbp_p", "gbx", "pence", "cents", "c", "usx"})
UNIT_SCALES = {
    "millions": 1_000_000.0,
    "million": 1_000_000.0,
    "m": 1_000_000.0,
    "thousands": 1_000.0,
    "thousand": 1_000.0,
    "k": 1_000.0,
    "units": 1.0,
    "unit": 1.0,
    "ones": 1.0,
}

GROUPS = frozenset({"core", "balance", "history"})

CORE_INPUTS = (
    "operating_profit",
    "depreciation_and_amortization",
    "purchase_of_ppe",
    "maintenance_capex",
    "net_cash_from_operating_activities",
    "profit_for_the_year",
    "tax_charge",
    "profit_before_tax",
)
OPTIONAL_CORE_INPUTS = (
    "purchase_of_intangibles",
    "other_non_cash_charges",
    "revenue",
)
BALANCE_INPUTS = (
    "current_assets_ex_cash",
    "current_liabilities_ex_debt",
    "net_fixed_assets",
    "goodwill",
    "other_intangible_assets",
    "cash_and_short_term_deposits",
    "operating_cash_needed",
    "total_debt_and_leases",
    "preferred_and_minority",
    "pension_deficit",
)
HISTORY_INPUTS = (
    "operating_profit",
    "revenue",
    "tax_charge",
    "profit_before_tax",
    "invested_capital",
    "current_assets_ex_cash",
    "current_liabilities_ex_debt",
    "net_fixed_assets",
    "goodwill",
    "other_intangible_assets",
    "profit_for_the_year",
    "net_cash_from_operating_activities",
    "purchase_of_ppe",
    "purchase_of_intangibles",
    "maintenance_capex",
    "depreciation_and_amortization",
)
ALL_INPUTS = frozenset(CORE_INPUTS + OPTIONAL_CORE_INPUTS + BALANCE_INPUTS + HISTORY_INPUTS)
# purchase_of_intangibles is required so that free cash flow never silently leaves it out.
REQUIRED_BASE_INPUTS = CORE_INPUTS + ("purchase_of_intangibles",) + BALANCE_INPUTS

# What belongs under each input. The SessionStart hint prints these beside the rows,
# and the pre-answer gate quotes them when a number comes from another line.
INPUT_DEFINITIONS = {
    "operating_profit": "reported group operating profit, after exceptional items",
    "depreciation_and_amortization": "total charge for the year; one row per printed line",
    "purchase_of_ppe": "cash paid for property, plant and equipment",
    "purchase_of_intangibles": "cash paid for software and capitalised development",
    "maintenance_capex": "the whole-group figure the company states for the year; look in its annual review, results and results call before recording n/a",
    "net_cash_from_operating_activities": "the cash flow statement total",
    "profit_for_the_year": "profit after tax",
    "tax_charge": "total tax charge in the income statement",
    "profit_before_tax": "reported, after exceptional items",
    "other_non_cash_charges": "goodwill impairment charged in the year; leave the row out if none",
    "current_assets_ex_cash": "inventories and trade and other receivables only, one row each; not total current assets",
    "current_liabilities_ex_debt": "trade and other payables only; not provisions, tax, borrowings or total current liabilities",
    "net_fixed_assets": "property, plant and equipment (and right-of-use assets if printed separately); never software or other intangibles",
    "goodwill": "the goodwill line alone; never software, development or other intangibles",
    "other_intangible_assets": "software, capitalised development and every intangible except goodwill; recorded, but left out of the calculation",
    "cash_and_short_term_deposits": "cash and short-term deposits at the year end",
    "operating_cash_needed": "cash the business needs to run; 0 unless there is a reason",
    "total_debt_and_leases": "all borrowings and lease liabilities; one row per printed line",
    "preferred_and_minority": "preference shares and non-controlling interests",
    "pension_deficit": "net defined benefit liability in the balance sheet, before deferred tax; 0 if the scheme is in surplus",
}
# Inputs that are amounts by nature. Accounts often print them in brackets, so each row counts as its size.
MAGNITUDE_INPUTS = frozenset({
    "depreciation_and_amortization", "purchase_of_ppe", "purchase_of_intangibles", "maintenance_capex",
    "other_non_cash_charges", "current_liabilities_ex_debt", "goodwill", "other_intangible_assets",
    "total_debt_and_leases", "preferred_and_minority", "pension_deficit",
})
# Names the ledger no longer accepts, with what to record instead.
RETIRED_INPUTS = {
    "goodwill_and_acquired_intangibles": "record the goodwill line under `goodwill` and software or other "
    "intangible assets under `other_intangible_assets`",
}

# Thresholds for deterministic analytical flags.
GOODWILL_SHARE_FLAG_PCT = 15.0
GOODWILL_DRAG_FLAG_PP = 5.0
ABNORMAL_EBIT_DEVIATION_PCT = 25.0
MAINT_CAPEX_HIGH_RATIO = 1.15
MAINT_CAPEX_LOW_RATIO = 0.85
WEAK_CASH_CONVERSION_PCT = 75.0
IMPLAUSIBLE_GROWTH_PCT = 12.0
GROWTH_GAP_FLAG_PP = 4.0
SPREAD_GAP_FLAG_PP = 5.0

NUMBER_RE = re.compile(r"\(?[-−–+]?\d[\d,]*(?:\.\d+)?\)?")
PAREN_NEG_RE = re.compile(
    r"\(\s*(?:(?:US|UK|HK|SG|NZ|C|A)?[£$€¥]|"
    r"(?:USD|GBP|GBp|GBX|EUR|CAD|AUD|SGD|HKD|NZD|CHF|JPY|CNY|SEK|NOK|DKK|USX)\s*)?"
    r"[-−–]?\d[\d,]*(?:\.\d+)?\s*(?:%|m|k|b|bn|mn|pp|x)?\s*\)",
    re.I,
)
TASK_PRICE_RE = re.compile(
    r"share price is\s+([A-Za-z£$€¥]+)\s*([0-9][0-9,]*(?:\.[0-9]+)?)"
    r"|share price is\s+([0-9][0-9,]*(?:\.[0-9]+)?)\s*(p|pence|cents|c|GBX|GBp|USX)\b",
    re.I,
)
TASK_SHARES_RE = re.compile(
    r"(?:([\d,]{4,})|([\d,]+(?:\.\d+)?)\s*(million|m|billion|bn))\s+(?:ordinary\s+)?shares in issue", re.I)


class ValuationError(Exception):
    """Input or file error when computing valuation."""


# ---------------------------------------------------------------- parsing helpers


def norm_input(name):
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def norm_period(raw):
    text = str(raw).strip()
    if text.lower() in NA_TOKENS or text in ("", "-", "--"):
        return None
    m = re.search(r"(?:19|20)\d\d", text)
    if m:
        return int(m.group(0))
    m = re.search(r"\bFY\s*(\d\d)\b", text, re.I)
    if m:
        return 2000 + int(m.group(1))
    return None


def parse_number(text):
    """Parse ``(value, decimals)`` from a printed number such as ``1,234.5`` or ``(12.3)``."""
    s = text.strip().replace(",", "").replace("−", "-").replace("–", "-")
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    val = float(s)
    if not math.isfinite(val):
        raise ValueError("non-finite number")
    dec = len(s.split(".")[1]) if "." in s else 0
    if neg and val > 0.0:
        val = -val
    return val, dec


def parse_value_cell(cell):
    """Return ``(value_or_None, decimals_or_None, is_na)`` for a ledger value cell."""
    raw = cell.strip().strip("`*\"'")
    if raw.lower() in NA_TOKENS:
        return None, None, True
    if re.fullmatch(r"[-–—]|nil", raw, re.I):
        return 0.0, 1, False
    m = NUMBER_RE.search(raw)
    pm = PAREN_NEG_RE.search(raw)
    if pm and (not m or pm.start() <= m.start()):
        nm = NUMBER_RE.search(pm.group(0))
        if nm:
            try:
                val, dec = parse_number(nm.group(0))
            except ValueError:
                return None, None, False
            return (-abs(val) if val != 0.0 else 0.0), dec, False
    if not m:
        return None, None, False
    token = m.group(0)
    if token.startswith("(") and not token.endswith(")"):
        token = token[1:]
    if token.endswith(")") and not token.startswith("("):
        token = token[:-1]
    try:
        val, dec = parse_number(token)
    except ValueError:
        return None, None, False
    return val, dec, False


def is_minor_currency(currency):
    if not currency:
        return False
    if currency == "GBp":
        return True
    return currency.strip().lower() in MINOR_CURRENCIES


def parse_task(text):
    """Extract ``currency``, ``price``, ``price_major``, ``shares_in_issue`` from TASK.md."""
    if not isinstance(text, str) or not text.strip():
        raise ValuationError("TASK.md is empty or missing")
    currency, price = None, None
    m = TASK_PRICE_RE.search(text)
    if m:
        if m.group(1) and m.group(2):
            currency = m.group(1).strip()
            price = float(m.group(2).replace(",", ""))
        elif m.group(3) and m.group(4):
            price = float(m.group(3).replace(",", ""))
            currency = m.group(4).strip()
    ms = TASK_SHARES_RE.search(text)
    shares = None
    if ms and ms.group(1):
        shares = int(ms.group(1).replace(",", ""))
    elif ms:
        scale = 1e9 if ms.group(3).lower().startswith("b") else 1e6
        shares = int(round(float(ms.group(2).replace(",", "")) * scale))
    if price is None or shares is None:
        missing = []
        if price is None:
            missing.append("share price")
        if shares is None:
            missing.append("shares in issue")
        raise ValuationError("TASK.md does not state %s" % " or ".join(missing))
    price_major = price / 100.0 if is_minor_currency(currency) else price
    return {
        "currency": currency,
        "price": price,
        "price_major": price_major,
        "minor_currency": is_minor_currency(currency),
        "shares_in_issue": shares,
    }


def _parse_header_meta(raw_val):
    """Parse ``value [| source | period]`` on a header key-value line."""
    parts = [p.strip().strip("`*") for p in raw_val.split("|")]
    val_str = parts[0] if parts else ""
    source = parts[1] if len(parts) > 1 else ""
    period = norm_period(parts[2]) if len(parts) > 2 else None
    return val_str, source, period


def parse_working(text):
    """Parse ``out/working.md`` into headers, structured rows, and parse problems."""
    headers = {
        "year_y": None,
        "risk_free_rate_pct": None,
        "risk_free_rate_meta": None,
        "wacc_pct": None,
        "maintenance_capex_basis": None,
        "reporting_unit": "millions",
    }
    rows = []
    problems = []

    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("```"):
            continue

        # Header lines: `key: value [| source | period]`
        hm = re.match(
            r"^(year_y|risk_free_rate_pct|wacc_pct|maintenance_capex_basis|reporting_unit)\s*[:=]\s*(.+)$",
            line,
            re.I,
        )
        if hm:
            key = hm.group(1).lower()
            val_str, source, period = _parse_header_meta(hm.group(2))
            if key == "year_y":
                p = norm_period(val_str)
                if p is None:
                    problems.append("line %d: year_y must be a 4-digit year, got %r" % (lineno, val_str))
                else:
                    headers["year_y"] = p
            elif key in ("risk_free_rate_pct", "wacc_pct"):
                v, dec, is_na = parse_value_cell(val_str)
                if is_na:
                    headers[key] = None
                elif v is None:
                    problems.append("line %d: %s must be a number or n/a, got %r" % (lineno, key, val_str))
                else:
                    headers[key] = v
                if key == "risk_free_rate_pct":
                    headers["risk_free_rate_meta"] = {
                        "value": v, "dec": dec, "is_na": is_na, "source": source, "period": period}
            elif key == "maintenance_capex_basis":
                headers[key] = val_str.strip() or None
            elif key == "reporting_unit":
                unit = val_str.strip().lower()
                if unit not in UNIT_SCALES:
                    problems.append("line %d: unknown reporting_unit %r (use millions, thousands, or units)" % (lineno, val_str))
                else:
                    headers["reporting_unit"] = unit
            continue

        if "|" not in line:
            continue

        cells = [c.strip().strip("`*") for c in line.strip("|").split("|")]
        if len(cells) < 5:
            continue
        if re.fullmatch(r"[\s:-]*", "".join(cells)):
            continue
        group = cells[0].strip().lower()
        if group in ("metric_group", "group", "figure"):
            continue
        if group not in GROUPS:
            problems.append("line %d: unknown metric_group %r (expected core, balance, or history)" % (lineno, cells[0]))
            continue

        inp = norm_input(cells[1])
        if inp not in ALL_INPUTS:
            advice = RETIRED_INPUTS.get(inp)
            problems.append("line %d: unknown input %r%s" % (lineno, cells[1], ": " + advice if advice else ""))
            continue

        val, dec, is_na = parse_value_cell(cells[2])
        if not is_na and val is None:
            problems.append("line %d: %s | %s has unparsable value %r" % (lineno, group, inp, cells[2]))
            continue

        source = cells[3].strip()
        raw_period = cells[4].strip()
        period = norm_period(raw_period)
        assumed = source.lower() in ASSUMED_SOURCES
        if not is_na and not assumed and period is None:
            problems.append("line %d: %s | %s requires a 4-digit period year, got %r" % (lineno, group, inp, raw_period))
            continue

        rows.append({
            "line": lineno,
            "group": group,
            "input": inp,
            "value": val,
            "dec": dec,
            "is_na": is_na,
            "source": source,
            "assumed": assumed,
            "period": period,
        })

    if headers["year_y"] is None:
        problems.append("missing required header `year_y: <YYYY>`")

    return headers, rows, problems


def ledger_digest(working_bytes):
    """SHA-256 hex digest of raw working.md bytes (CRLF normalized to LF)."""
    if isinstance(working_bytes, str):
        working_bytes = working_bytes.encode("utf-8")
    return hashlib.sha256(working_bytes.replace(b"\r\n", b"\n")).hexdigest()


# ---------------------------------------------------------------- computation


def _aggregate(rows, year_y):
    """Aggregate rows by ``(input, period)``.

    Multiple numeric rows for the same ``(input, period)`` sum (e.g. bank loans
    + lease liabilities under ``total_debt_and_leases``). If any row for a key
    is explicitly ``n/a``, that key resolves to ``None`` (``n/a``).
    """
    totals = {}
    na_keys = set()
    current = {r["input"] for r in rows if r["group"] in ("core", "balance") and r["period"] in (None, year_y)}
    for r in rows:
        if r["group"] == "history" and r["period"] == year_y and r["input"] in current:
            continue  # year Y is already in its core or balance row; counting it again would double it
        p = r["period"]
        if p is None and r["group"] in ("core", "balance"):
            p = year_y
        if p is None:
            continue
        key = (r["input"], p)
        if r["is_na"]:
            na_keys.add(key)
            totals[key] = None
            continue
        if key in na_keys:
            continue
        totals[key] = totals.get(key, 0.0) + (abs(r["value"]) if r["input"] in MAGNITUDE_INPUTS else r["value"])
    return totals, na_keys


def _positive_mag(val):
    return None if val is None else abs(val)


def _tax_charge(totals, year):
    """Tax for ``year``: positive for a charge, negative for a credit.

    Accounts print a charge with or without brackets, so its printed sign says nothing. Profit before tax and
    profit for the year settle it; without them it is read as a charge.
    """
    tax, pbt, profit = (totals.get((k, year)) for k in ("tax_charge", "profit_before_tax", "profit_for_the_year"))
    if tax is None:
        return None
    size = abs(tax)
    if None not in (pbt, profit) and abs(pbt + size - profit) < abs(pbt - size - profit):
        return -size
    return size


def _reverse_gordon_growth(value, cash_flow, rate_pct):
    """Solve ``value = cash_flow * (1 + g) / (r - g)`` for ``g`` in percent.

    Returns ``None`` if ``value <= 0``, ``cash_flow <= 0``, or ``rate_pct <= 0``.
    """
    if value is None or cash_flow is None or rate_pct is None:
        return None
    if value <= 0.0 or cash_flow <= 0.0 or rate_pct <= 0.0:
        return None
    r = rate_pct / 100.0
    g = (value * r - cash_flow) / (value + cash_flow)
    if not math.isfinite(g):
        return None
    return g * 100.0


def _reverse_dcf_10y_cagr(value, cash_flow, rate_pct, years=10, terminal_cap_pct=3.0):
    """Solve 2-stage reverse DCF for implied ``years``-year cash-flow CAGR (%).

    Cash flow compounds at ``g`` for ``years`` years, then grows perpetually at
    ``g_term = min(terminal_cap_pct, rate_pct - 2.0)`` (requiring ``rate_pct > 2.0``).
    Uses deterministic bisection over ``[-0.50, 1.00]``. Returns ``None`` if
    inputs are non-positive or the solution lies outside bounds.
    """
    if value is None or cash_flow is None or rate_pct is None:
        return None
    if value <= 0.0 or cash_flow <= 0.0 or rate_pct <= 2.0:
        return None
    r = rate_pct / 100.0
    g_term = min(terminal_cap_pct, rate_pct - 2.0) / 100.0
    if r <= g_term:
        return None

    def pv(g):
        total = 0.0
        cf = cash_flow
        disc = 1.0
        for _ in range(years):
            cf *= 1.0 + g
            disc *= 1.0 + r
            total += cf / disc
        terminal = cf * (1.0 + g_term) / (r - g_term)
        return total + terminal / disc

    lo, hi = -0.50, 1.00
    f_lo, f_hi = pv(lo) - value, pv(hi) - value
    if f_lo > 0.0 or f_hi < 0.0:
        return None
    for _ in range(70):
        mid = 0.5 * (lo + hi)
        if pv(mid) < value:
            lo = mid
        else:
            hi = mid
    res = 0.5 * (lo + hi) * 100.0
    return res if math.isfinite(res) else None


def _historical_ic(totals, year):
    """Invested capital including goodwill for ``year`` from explicit row or components."""
    direct = totals.get(("invested_capital", year))
    if direct is not None:
        return direct
    ca = totals.get(("current_assets_ex_cash", year))
    cl = totals.get(("current_liabilities_ex_debt", year))
    nfa = totals.get(("net_fixed_assets", year))
    gw = totals.get(("goodwill", year))
    if None in (ca, cl, nfa, gw):
        return None
    return max(0.0, ca - cl) + nfa + abs(gw)


def compute_valuation(working_text, task_text):
    """Compute all deterministic valuation metrics, sensitivity grid, and flags."""
    task = parse_task(task_text)
    headers, rows, problems = parse_working(working_text)
    if problems:
        raise ValuationError("invalid working ledger:\n" + "\n".join("  - " + p for p in problems))

    year_y = headers["year_y"]
    unit_scale = UNIT_SCALES[headers["reporting_unit"]]
    rf_pct = headers["risk_free_rate_pct"]
    wacc_pct = headers["wacc_pct"]
    totals, na_keys = _aggregate(rows, year_y)

    def get(inp, period=year_y):
        return totals.get((inp, period))

    def get_opt_zero(inp, period=year_y):
        """Optional input: 0.0 if absent, None if explicitly marked n/a."""
        key = (inp, period)
        if key in na_keys:
            return None
        return totals.get(key, 0.0)

    flags = []
    notes = []

    if rf_pct is not None and wacc_pct is not None and wacc_pct < rf_pct:
        flags.append(
            "WACC_BELOW_RISK_FREE: wacc_pct (%.2f%%) is below risk_free_rate_pct (%.2f%%)"
            % (wacc_pct, rf_pct)
        )

    # 1. Market Cap & Enterprise Value
    market_cap_m = (task["price_major"] * task["shares_in_issue"]) / unit_scale

    cash = get("cash_and_short_term_deposits")
    op_cash = get("operating_cash_needed")
    debt = _positive_mag(get("total_debt_and_leases"))
    pref = _positive_mag(get("preferred_and_minority"))
    pension = _positive_mag(get("pension_deficit"))

    excess_cash_m = None
    if cash is not None and op_cash is not None:
        excess_cash_m = max(0.0, cash - max(0.0, op_cash))

    net_debt_m = None
    if None not in (debt, pref, pension, cash):
        net_debt_m = debt + pref + pension - cash

    enterprise_value_m = None
    if None not in (market_cap_m, debt, pref, pension, excess_cash_m):
        enterprise_value_m = market_cap_m + debt + pref + pension - excess_cash_m
        if enterprise_value_m <= 0.0:
            flags.append("NON_POSITIVE_ENTERPRISE_VALUE: enterprise_value_m is %.2f" % enterprise_value_m)

    # 2. Greenblatt Quality & Cheapness (C2, E3, E4)
    ebit = get("operating_profit")
    ca = get("current_assets_ex_cash")
    cl = get("current_liabilities_ex_debt")
    nfa = get("net_fixed_assets")

    nwc_raw_m = None
    nwc_floored_m = None
    tangible_capital_m = None
    if None not in (ca, cl):
        nwc_raw_m = ca - cl
        nwc_floored_m = max(0.0, nwc_raw_m)
        if nwc_raw_m < 0.0:
            notes.append(
                "Negative net working capital (%.2f) floored at 0.0 per Greenblatt tangible capital definition."
                % nwc_raw_m
            )
    if None not in (nwc_floored_m, nfa):
        tangible_capital_m = nwc_floored_m + nfa

    tangible_roc_pct = None
    if ebit is not None and tangible_capital_m is not None:
        if tangible_capital_m > 0.0:
            tangible_roc_pct = (ebit / tangible_capital_m) * 100.0
        else:
            flags.append("NON_POSITIVE_TANGIBLE_CAPITAL: tangible_capital_m is %.2f" % tangible_capital_m)

    ebit_ev_pct = None
    if ebit is not None and enterprise_value_m is not None and enterprise_value_m > 0.0:
        ebit_ev_pct = (ebit / enterprise_value_m) * 100.0

    # 3. Spitznagel Capital Efficiency & Roundaboutness (C3, E5)
    goodwill = _positive_mag(get("goodwill"))
    tax = _tax_charge(totals, year_y)
    pbt = get("profit_before_tax")

    ic_incl_gw_m = None
    goodwill_share_pct = None
    if None not in (tangible_capital_m, goodwill):
        ic_incl_gw_m = tangible_capital_m + goodwill
        if ic_incl_gw_m > 0.0:
            goodwill_share_pct = (goodwill / ic_incl_gw_m) * 100.0

    eff_tax_rate_pct = None
    nopat_m = None
    if tax is not None and pbt is not None and pbt > 0.0:
        eff_tax_rate = tax / pbt
        eff_tax_rate_pct = eff_tax_rate * 100.0
        if eff_tax_rate > 1.0:
            flags.append("UNUSUAL_TAX_RATE: effective_tax_rate_pct is %.2f%%" % eff_tax_rate_pct)
        if ebit is not None:
            nopat_m = ebit * (1.0 - eff_tax_rate)

    pre_tax_roic_incl_gw_pct = None
    roic_incl_gw_pct = None
    if ic_incl_gw_m is not None and ic_incl_gw_m > 0.0:
        if ebit is not None:
            pre_tax_roic_incl_gw_pct = (ebit / ic_incl_gw_m) * 100.0
        if nopat_m is not None:
            roic_incl_gw_pct = (nopat_m / ic_incl_gw_m) * 100.0

    goodwill_drag_pp = None
    if tangible_roc_pct is not None and pre_tax_roic_incl_gw_pct is not None:
        goodwill_drag_pp = tangible_roc_pct - pre_tax_roic_incl_gw_pct
        if (
            (goodwill_share_pct is not None and goodwill_share_pct >= GOODWILL_SHARE_FLAG_PCT)
            or goodwill_drag_pp >= GOODWILL_DRAG_FLAG_PP
        ):
            flags.append(
                "GOODWILL_DRAG_MATERIAL: goodwill is %.1f%% of invested capital; pre-tax ROC drops %.1f pp "
                "(tangible %.1f%% vs incl-goodwill %.1f%%)"
                % (goodwill_share_pct or 0.0, goodwill_drag_pp, tangible_roc_pct, pre_tax_roic_incl_gw_pct)
            )

    net_worth_m = None
    faustmann_ratio_x = None
    if None not in (ic_incl_gw_m, excess_cash_m, debt, pref, pension):
        net_worth_m = ic_incl_gw_m + excess_cash_m - debt - pref - pension
        if net_worth_m > 0.0:
            faustmann_ratio_x = market_cap_m / net_worth_m
        else:
            flags.append(
                "NON_POSITIVE_NET_WORTH: net_worth_m is %.2f (faustmann_ratio_x set to n/a)" % net_worth_m
            )

    # 4. Buffett Earnings Quality & Growth Cost (C1, C4, C5, B5)
    net_income = get("profit_for_the_year")
    da = _positive_mag(get("depreciation_and_amortization"))
    ppe = _positive_mag(get("purchase_of_ppe"))
    intangibles_capex = _positive_mag(get_opt_zero("purchase_of_intangibles"))
    maint_capex = _positive_mag(get("maintenance_capex"))
    other_non_cash = get_opt_zero("other_non_cash_charges")
    ocf = get("net_cash_from_operating_activities")

    owner_earnings_m = None
    if maint_capex is None:
        flags.append("MAINTENANCE_CAPEX_UNESTIMATED: maintenance_capex is n/a or missing")
    elif None not in (net_income, da, other_non_cash):
        owner_earnings_m = net_income + da + other_non_cash - maint_capex
        if da > 0.0:
            ratio = maint_capex / da
            if ratio >= MAINT_CAPEX_HIGH_RATIO:
                flags.append(
                    "MAINTENANCE_CAPEX_EXCEEDS_DA: maintenance_capex (%.2f) is %.2fx D&A (%.2f); "
                    "GAAP earnings overstate owner earnings" % (maint_capex, ratio, da)
                )
            elif ratio <= MAINT_CAPEX_LOW_RATIO:
                flags.append(
                    "MAINTENANCE_CAPEX_BELOW_DA: maintenance_capex (%.2f) is %.2fx D&A (%.2f); "
                    "verify whether asset base is aging or maintenance capex is understated"
                    % (maint_capex, ratio, da)
                )

    total_capex_m = None
    if ppe is not None and intangibles_capex is not None:
        total_capex_m = ppe + intangibles_capex

    if (("purchase_of_intangibles", year_y) not in totals) and ocf is not None and ppe is not None:
        flags.append("INTANGIBLE_CAPEX_MISSING: no purchase_of_intangibles row; fcf_m deducts only purchase_of_ppe")

    fcf_m = None
    if ocf is not None and total_capex_m is not None:
        fcf_m = ocf - total_capex_m

    cash_conversion_ocf_ebit_pct = None
    if ocf is not None and ebit is not None and ebit > 0.0:
        cash_conversion_ocf_ebit_pct = (ocf / ebit) * 100.0
        if cash_conversion_ocf_ebit_pct < WEAK_CASH_CONVERSION_PCT:
            flags.append(
                "WEAK_CASH_CONVERSION: OCF/EBIT is %.1f%% (< %.0f%%)"
                % (cash_conversion_ocf_ebit_pct, WEAK_CASH_CONVERSION_PCT)
            )

    cash_conversion_fcf_ni_pct = None
    if fcf_m is not None and net_income:
        cash_conversion_fcf_ni_pct = (fcf_m / net_income) * 100.0

    # Multi-year history: normalised EBIT (C4), EBIT/revenue CAGR, historical avg ROIC, incremental ROIC (B5)
    ebit_series = sorted(
        (p, v) for (inp, p), v in totals.items() if inp == "operating_profit" and v is not None and p <= year_y
    )
    rev_series = sorted(
        (p, v) for (inp, p), v in totals.items() if inp == "revenue" and v is not None and p <= year_y
    )

    normalised_ebit_mean_m = None
    normalised_ebit_median_m = None
    normalised_ebit_ev_pct = None
    ebit_vs_normalised_pct = None
    ebit_window_years = len(ebit_series)
    if len(ebit_series) >= 3:
        vals = [v for _, v in ebit_series]
        normalised_ebit_mean_m = statistics.mean(vals)
        normalised_ebit_median_m = statistics.median(vals)
        if enterprise_value_m is not None and enterprise_value_m > 0.0:
            normalised_ebit_ev_pct = (normalised_ebit_median_m / enterprise_value_m) * 100.0
        if ebit is not None and abs(normalised_ebit_median_m) > 1e-9:
            ebit_vs_normalised_pct = ((ebit - normalised_ebit_median_m) / abs(normalised_ebit_median_m)) * 100.0
            mean_dev = (
                ((ebit - normalised_ebit_mean_m) / abs(normalised_ebit_mean_m)) * 100.0
                if abs(normalised_ebit_mean_m) > 1e-9
                else 0.0
            )
            if abs(ebit_vs_normalised_pct) > ABNORMAL_EBIT_DEVIATION_PCT or abs(mean_dev) > ABNORMAL_EBIT_DEVIATION_PCT:
                flags.append(
                    "ABNORMAL_LATEST_EARNINGS: %d EBIT (%.2f) deviates %+.1f%% from %d-year median (%.2f) "
                    "and %+.1f%% from mean (%.2f)"
                    % (year_y, ebit, ebit_vs_normalised_pct, ebit_window_years, normalised_ebit_median_m,
                       mean_dev, normalised_ebit_mean_m)
                )

    ebit_cagr_pct = None
    if len(ebit_series) >= 2:
        y0, v0 = ebit_series[0]
        y1, v1 = ebit_series[-1]
        span = y1 - y0
        if span >= 1 and v0 > 0.0 and v1 > 0.0:
            ebit_cagr_pct = ((v1 / v0) ** (1.0 / span) - 1.0) * 100.0

    revenue_cagr_pct = None
    if len(rev_series) >= 2:
        y0, v0 = rev_series[0]
        y1, v1 = rev_series[-1]
        span = y1 - y0
        if span >= 1 and v0 > 0.0 and v1 > 0.0:
            revenue_cagr_pct = ((v1 / v0) ** (1.0 / span) - 1.0) * 100.0

    # Historical ROIC series and Incremental ROIC (B5)
    hist_roic_points = []
    hist_ic_points = []
    candidate_years = sorted({p for (_, p) in totals if p <= year_y})
    fallback_tax = (eff_tax_rate_pct / 100.0) if eff_tax_rate_pct is not None else None
    for yr in candidate_years:
        ic_yr = ic_incl_gw_m if yr == year_y else _historical_ic(totals, yr)
        ebit_yr = totals.get(("operating_profit", yr))
        if ic_yr is None or ebit_yr is None:
            continue
        hist_ic_points.append((yr, ic_yr, ebit_yr))
        tax_yr = _tax_charge(totals, yr)
        pbt_yr = totals.get(("profit_before_tax", yr))
        if tax_yr is not None and pbt_yr is not None and pbt_yr > 0.0:
            nopat_yr = ebit_yr * (1.0 - tax_yr / pbt_yr)
        elif pbt_yr is not None and pbt_yr <= 0.0:
            nopat_yr = None  # a loss year has no tax rate of its own, and borrowing year Y's would invent one
        elif fallback_tax is not None:
            nopat_yr = ebit_yr * (1.0 - fallback_tax)
        else:
            nopat_yr = None
        if nopat_yr is not None and ic_yr > 0.0:
            hist_roic_points.append((yr, (nopat_yr / ic_yr) * 100.0, nopat_yr, ic_yr))

    hist_avg_roic_pct = None
    if len(hist_roic_points) >= 2:
        hist_avg_roic_pct = statistics.mean(pt[1] for pt in hist_roic_points)

    incremental_roic_pct = None
    incremental_pre_tax_roic_pct = None
    # Only from the first to the last year given: a loss at either end leaves it n/a rather than moving the window.
    ends_given = hist_ic_points and hist_roic_points and (hist_roic_points[0][0], hist_roic_points[-1][0]) == (
        hist_ic_points[0][0], hist_ic_points[-1][0])
    if len(hist_roic_points) >= 2 and ends_given:
        y0, _, nopat0, ic0 = hist_roic_points[0]
        y1, _, nopat1, ic1 = hist_roic_points[-1]
        delta_ic = ic1 - ic0
        if delta_ic > 0.0:
            incremental_roic_pct = ((nopat1 - nopat0) / delta_ic) * 100.0
            if wacc_pct is not None and incremental_roic_pct < wacc_pct:
                flags.append(
                    "VALUE_DESTRUCTIVE_GROWTH: incremental ROIC (%.1f%% over %d-%d) is below WACC (%.1f%%)"
                    % (incremental_roic_pct, y0, y1, wacc_pct)
                )
        else:
            notes.append(
                "Invested capital did not expand over %d-%d (delta %.2f); incremental_roic_pct is n/a."
                % (y0, y1, delta_ic)
            )
    if len(hist_ic_points) >= 2:
        y0, ic0, ebit0 = hist_ic_points[0]
        y1, ic1, ebit1 = hist_ic_points[-1]
        if ic1 - ic0 > 0.0:
            incremental_pre_tax_roic_pct = ((ebit1 - ebit0) / (ic1 - ic0)) * 100.0

    # 5. Price-Implied Expectations (E6)
    cf_base_name = None
    cf_base_m = None
    if owner_earnings_m is not None:
        cf_base_name = "owner_earnings_m"
        cf_base_m = owner_earnings_m
    elif fcf_m is not None:
        cf_base_name = "fcf_m"
        cf_base_m = fcf_m

    implied_growth_pct = None
    implied_10y_cagr_pct = None
    sensitivity = []
    if wacc_pct is not None and cf_base_m is not None:
        if cf_base_m <= 0.0:
            flags.append(
                "NON_POSITIVE_CASH_FLOW_BASE: %s is %.2f; implied_growth_pct is n/a" % (cf_base_name, cf_base_m)
            )
        else:
            implied_growth_pct = _reverse_gordon_growth(market_cap_m, cf_base_m, wacc_pct)
            implied_10y_cagr_pct = _reverse_dcf_10y_cagr(market_cap_m, cf_base_m, wacc_pct)
            for delta in (-1.0, 0.0, 1.0):
                r = wacc_pct + delta
                g = _reverse_gordon_growth(market_cap_m, cf_base_m, r) if r > 0.0 else None
                g10 = _reverse_dcf_10y_cagr(market_cap_m, cf_base_m, r) if r > 2.0 else None
                sensitivity.append({"wacc_pct": r, "implied_growth_pct": g, "implied_10y_cagr_pct": g10})
            if (implied_growth_pct is not None and (
                implied_growth_pct > IMPLAUSIBLE_GROWTH_PCT or implied_growth_pct > wacc_pct - 0.5
            )) or (implied_10y_cagr_pct is not None and implied_10y_cagr_pct > IMPLAUSIBLE_GROWTH_PCT):
                flags.append(
                    "IMPLAUSIBLE_IMPLIED_GROWTH: market cap implies %s perpetual / %s 10y CAGR %s growth at %.1f%% WACC"
                    % (_fmt_table(implied_growth_pct, "%"), _fmt_table(implied_10y_cagr_pct, "%"),
                       cf_base_name, wacc_pct)
                )

    implied_ev_nopat_growth_pct = _reverse_gordon_growth(enterprise_value_m, nopat_m, wacc_pct)

    # Spitznagel implied ROIC - WACC spread at current Faustmann ratio (g = 0 conservative anchor)
    implied_roic_minus_wacc_pp = None
    implied_ev_roic_minus_wacc_pp = None
    if wacc_pct is not None and wacc_pct > 0.0:
        if faustmann_ratio_x is not None:
            implied_roic_minus_wacc_pp = (faustmann_ratio_x - 1.0) * wacc_pct
        if enterprise_value_m is not None and ic_incl_gw_m is not None and ic_incl_gw_m > 0.0:
            implied_ev_roic_minus_wacc_pp = ((enterprise_value_m / ic_incl_gw_m) - 1.0) * wacc_pct

    # Explicit implied-vs-historical comparison
    hist_growth_ref_pct = ebit_cagr_pct if ebit_cagr_pct is not None else revenue_cagr_pct
    hist_growth_ref_name = (
        "ebit_cagr_pct" if ebit_cagr_pct is not None else ("revenue_cagr_pct" if revenue_cagr_pct is not None else None)
    )
    implied_vs_hist_growth_pp = None
    if implied_10y_cagr_pct is not None and hist_growth_ref_pct is not None:
        implied_vs_hist_growth_pp = implied_10y_cagr_pct - hist_growth_ref_pct
        if implied_vs_hist_growth_pp > GROWTH_GAP_FLAG_PP:
            flags.append(
                "IMPLIED_EXCEEDS_HISTORICAL_GROWTH: implied 10y CAGR (%.1f%%) exceeds historical %s (%.1f%%) by +%.1f pp"
                % (implied_10y_cagr_pct, hist_growth_ref_name, hist_growth_ref_pct, implied_vs_hist_growth_pp)
            )
    elif implied_growth_pct is not None and hist_growth_ref_pct is not None:
        implied_vs_hist_growth_pp = implied_growth_pct - hist_growth_ref_pct
        if implied_vs_hist_growth_pp > GROWTH_GAP_FLAG_PP:
            flags.append(
                "IMPLIED_EXCEEDS_HISTORICAL_GROWTH: implied growth (%.1f%%) exceeds historical %s (%.1f%%) by +%.1f pp"
                % (implied_growth_pct, hist_growth_ref_name, hist_growth_ref_pct, implied_vs_hist_growth_pp)
            )

    hist_roic_ref_pct = hist_avg_roic_pct if hist_avg_roic_pct is not None else roic_incl_gw_pct
    hist_roic_minus_wacc_pp = None
    implied_vs_hist_spread_pp = None
    if hist_roic_ref_pct is not None and wacc_pct is not None:
        hist_roic_minus_wacc_pp = hist_roic_ref_pct - wacc_pct
        if implied_roic_minus_wacc_pp is not None:
            implied_vs_hist_spread_pp = implied_roic_minus_wacc_pp - hist_roic_minus_wacc_pp
            if implied_vs_hist_spread_pp > SPREAD_GAP_FLAG_PP:
                flags.append(
                    "IMPLIED_EXCEEDS_HISTORICAL_SPREAD: Faustmann-implied ROIC-WACC spread (%.1f pp) exceeds "
                    "historical spread (%.1f pp) by +%.1f pp"
                    % (implied_roic_minus_wacc_pp, hist_roic_minus_wacc_pp, implied_vs_hist_spread_pp)
                )

    metrics = {
        "market_cap_m": market_cap_m,
        "excess_cash_m": excess_cash_m,
        "net_debt_m": net_debt_m,
        "enterprise_value_m": enterprise_value_m,
        "net_working_capital_m": nwc_raw_m,
        "tangible_capital_m": tangible_capital_m,
        "tangible_roc_pct": tangible_roc_pct,
        "ebit_ev_pct": ebit_ev_pct,
        "normalised_ebit_m": normalised_ebit_median_m,
        "normalised_ebit_mean_m": normalised_ebit_mean_m,
        "normalised_ebit_ev_pct": normalised_ebit_ev_pct,
        "ebit_vs_normalised_pct": ebit_vs_normalised_pct,
        "invested_capital_incl_goodwill_m": ic_incl_gw_m,
        "goodwill_share_pct": goodwill_share_pct,
        "effective_tax_rate_pct": eff_tax_rate_pct,
        "nopat_m": nopat_m,
        "pre_tax_roic_incl_goodwill_pct": pre_tax_roic_incl_gw_pct,
        "roic_incl_goodwill_pct": roic_incl_gw_pct,
        "goodwill_drag_pp": goodwill_drag_pp,
        "net_worth_m": net_worth_m,
        "faustmann_ratio_x": faustmann_ratio_x,
        "owner_earnings_m": owner_earnings_m,
        "total_capex_m": total_capex_m,
        "fcf_m": fcf_m,
        "ocf_to_ebit_pct": cash_conversion_ocf_ebit_pct,
        "cash_conversion_pct": cash_conversion_fcf_ni_pct,
        "ebit_cagr_pct": ebit_cagr_pct,
        "revenue_cagr_pct": revenue_cagr_pct,
        "hist_avg_roic_pct": hist_avg_roic_pct,
        "incremental_roic_pct": incremental_roic_pct,
        "incremental_pre_tax_roic_pct": incremental_pre_tax_roic_pct,
        "implied_growth_pct": implied_growth_pct,
        "implied_10y_cagr_pct": implied_10y_cagr_pct,
        "implied_ev_nopat_growth_pct": implied_ev_nopat_growth_pct,
        "implied_roic_minus_wacc_pp": implied_roic_minus_wacc_pp,
        "implied_ev_roic_minus_wacc_pp": implied_ev_roic_minus_wacc_pp,
        "hist_roic_minus_wacc_pp": hist_roic_minus_wacc_pp,
        "implied_vs_hist_growth_pp": implied_vs_hist_growth_pp,
        "implied_vs_hist_spread_pp": implied_vs_hist_spread_pp,
    }

    return {
        "year_y": year_y,
        "reporting_unit": headers["reporting_unit"],
        "risk_free_rate_pct": rf_pct,
        "wacc_pct": wacc_pct,
        "maintenance_capex_basis": headers["maintenance_capex_basis"],
        "task": task,
        "cf_base_name": cf_base_name,
        "hist_growth_ref_name": hist_growth_ref_name,
        "ebit_window_years": ebit_window_years,
        "metrics": metrics,
        "sensitivity": sensitivity,
        "flags": flags,
        "notes": notes,
        "ledger_sha256": ledger_digest(working_text),
    }


# ---------------------------------------------------------------- rendering


def _fmt_yaml(val, digits=2):
    if val is None or not math.isfinite(val):
        return NA
    return "%.*f" % (digits, val)


def _fmt_table(val, suffix="", digits=2):
    if val is None or not math.isfinite(val):
        return NA
    return "%.*f%s" % (digits, val, suffix)


def render_report(result):
    """Render deterministic Markdown valuation report with YAML block and ledger digest."""
    m = result["metrics"]
    t = result["task"]
    unit = result["reporting_unit"]

    lines = [
        "# Deterministic Valuation & Quality Report",
        "",
        "Generated by `.claude/tools/valuation.py` from `out/working.md` and `TASK.md`.",
        "",
        "```yaml valuation_summary",
        "year_y: %d" % result["year_y"],
        "reporting_unit: %s" % unit,
        "ledger_sha256: %s" % result["ledger_sha256"],
        "risk_free_rate_pct: %s" % _fmt_yaml(result["risk_free_rate_pct"]),
        "wacc_pct: %s" % _fmt_yaml(result["wacc_pct"]),
    ]
    for key in (
        "market_cap_m",
        "excess_cash_m",
        "net_debt_m",
        "enterprise_value_m",
        "net_working_capital_m",
        "tangible_capital_m",
        "tangible_roc_pct",
        "ebit_ev_pct",
        "normalised_ebit_m",
        "normalised_ebit_ev_pct",
        "invested_capital_incl_goodwill_m",
        "goodwill_share_pct",
        "effective_tax_rate_pct",
        "nopat_m",
        "pre_tax_roic_incl_goodwill_pct",
        "roic_incl_goodwill_pct",
        "goodwill_drag_pp",
        "net_worth_m",
        "faustmann_ratio_x",
        "owner_earnings_m",
        "fcf_m",
        "cash_conversion_pct",
        "ocf_to_ebit_pct",
        "ebit_cagr_pct",
        "revenue_cagr_pct",
        "hist_avg_roic_pct",
        "incremental_roic_pct",
        "implied_growth_pct",
        "implied_10y_cagr_pct",
        "implied_roic_minus_wacc_pp",
        "implied_vs_hist_growth_pp",
        "implied_vs_hist_spread_pp",
    ):
        lines.append("%s: %s" % (key, _fmt_yaml(m[key])))
    lines.append("```")
    lines.append("")

    lines += [
        "## 1. Market Capitalisation & Enterprise Value",
        "",
        "| Metric | Value |",
        "|---|---|",
        "| Share price | %s %s (major unit: %.4f) |" % (t["currency"], t["price"], t["price_major"]),
        "| Shares in issue | %s |" % "{:,}".format(t["shares_in_issue"]),
        "| Market cap (%s) | %s |" % (unit, _fmt_table(m["market_cap_m"])),
        "| Excess cash (%s) | %s |" % (unit, _fmt_table(m["excess_cash_m"])),
        "| Net debt incl. preferred & pension (%s) | %s |" % (unit, _fmt_table(m["net_debt_m"])),
        "| Enterprise value (%s) | %s |" % (unit, _fmt_table(m["enterprise_value_m"])),
        "",
        "## 2. Greenblatt Quality & Cheapness (C2, E3, E4)",
        "",
        "| Metric | Value |",
        "|---|---|",
        "| Net working capital raw (%s) | %s |" % (unit, _fmt_table(m["net_working_capital_m"])),
        "| Tangible capital (NWC floored at 0 + NFA, %s) | %s |" % (unit, _fmt_table(m["tangible_capital_m"])),
        "| Tangible ROC (EBIT / tangible capital) | %s |" % _fmt_table(m["tangible_roc_pct"], "%"),
        "| Earnings yield latest (EBIT / EV) | %s |" % _fmt_table(m["ebit_ev_pct"], "%"),
        "| Earnings yield normalised (Normalised EBIT / EV) | %s |" % _fmt_table(m["normalised_ebit_ev_pct"], "%"),
        "",
        "## 3. Spitznagel Capital Efficiency & Roundaboutness (C3, E5, E6)",
        "",
        "| Metric | Value |",
        "|---|---|",
        "| Invested capital incl. goodwill (%s) | %s |" % (unit, _fmt_table(m["invested_capital_incl_goodwill_m"])),
        "| Goodwill share of IC | %s |" % _fmt_table(m["goodwill_share_pct"], "%"),
        "| Effective tax rate | %s |" % _fmt_table(m["effective_tax_rate_pct"], "%"),
        "| NOPAT (%s) | %s |" % (unit, _fmt_table(m["nopat_m"])),
        "| Pre-tax ROIC incl. goodwill (EBIT / IC) | %s |" % _fmt_table(m["pre_tax_roic_incl_goodwill_pct"], "%"),
        "| After-tax ROIC incl. goodwill (NOPAT / IC) | %s |" % _fmt_table(m["roic_incl_goodwill_pct"], "%"),
        "| Goodwill drag (Tangible ROC - Pre-tax ROIC incl. GW) | %s |" % _fmt_table(m["goodwill_drag_pp"], " pp"),
        "| Net worth (IC + excess cash - debt - pref - pension, %s) | %s |" % (unit, _fmt_table(m["net_worth_m"])),
        "| Faustmann ratio (Market cap / Net worth) | %s |" % _fmt_table(m["faustmann_ratio_x"], "x"),
        "",
        "### Price-Implied Expectations (E6)",
        "",
        "| Metric | Value |",
        "|---|---|",
        "| Cash-flow base used | %s |" % (result["cf_base_name"] or NA),
        "| Implied perpetual growth at WACC (%s%%) | %s |" % (
            _fmt_yaml(result["wacc_pct"]), _fmt_table(m["implied_growth_pct"], "%")
        ),
        "| Implied 10y CAGR at WACC (%s%%, 2-stage reverse DCF) | %s |" % (
            _fmt_yaml(result["wacc_pct"]), _fmt_table(m["implied_10y_cagr_pct"], "%")
        ),
        "| Implied EV/NOPAT perpetual growth at WACC | %s |" % _fmt_table(m["implied_ev_nopat_growth_pct"], "%"),
        "| Historical growth reference (%s) | %s |" % (
            result["hist_growth_ref_name"] or NA,
            _fmt_table(
                m["ebit_cagr_pct"] if result["hist_growth_ref_name"] == "ebit_cagr_pct" else m["revenue_cagr_pct"],
                "%",
            ),
        ),
        "| Implied vs. historical growth gap | %s |" % _fmt_table(m["implied_vs_hist_growth_pp"], " pp"),
        "| Faustmann-implied ROIC - WACC spread | %s |" % _fmt_table(m["implied_roic_minus_wacc_pp"], " pp"),
        "| Historical ROIC - WACC spread | %s |" % _fmt_table(m["hist_roic_minus_wacc_pp"], " pp"),
        "| Implied vs. historical spread gap | %s |" % _fmt_table(m["implied_vs_hist_spread_pp"], " pp"),
        "",
    ]

    if result["sensitivity"]:
        lines += [
            "#### WACC Sensitivity Grid",
            "",
            "| WACC | Implied Perpetual Growth | Implied 10y CAGR |",
            "|---|---|---|",
        ]
        for row in result["sensitivity"]:
            lines.append(
                "| %.2f%% | %s | %s |"
                % (
                    row["wacc_pct"],
                    _fmt_table(row["implied_growth_pct"], "%"),
                    _fmt_table(row["implied_10y_cagr_pct"], "%"),
                )
            )
        lines.append("")

    lines += [
        "## 4. Buffett Earnings Quality & Growth Cost (C1, C4, C5, B5)",
        "",
        "| Metric | Value |",
        "|---|---|",
        "| Maintenance capex basis | %s |" % (result["maintenance_capex_basis"] or NA),
        "| Owner earnings (%s) | %s |" % (unit, _fmt_table(m["owner_earnings_m"])),
        "| Total capex (%s) | %s |" % (unit, _fmt_table(m["total_capex_m"])),
        "| Free cash flow (OCF - total capex, %s) | %s |" % (unit, _fmt_table(m["fcf_m"])),
        "| Operating cash flow / EBIT | %s |" % _fmt_table(m["ocf_to_ebit_pct"], "%"),
        "| Cash conversion (FCF / profit for the year) | %s |" % _fmt_table(m["cash_conversion_pct"], "%"),
        "| Normalised EBIT median (%d yrs, %s) | %s |" % (
            result["ebit_window_years"], unit, _fmt_table(m["normalised_ebit_m"])
        ),
        "| Normalised EBIT mean (%d yrs, %s) | %s |" % (
            result["ebit_window_years"], unit, _fmt_table(m["normalised_ebit_mean_m"])
        ),
        "| Latest EBIT vs. normalised median | %s |" % _fmt_table(m["ebit_vs_normalised_pct"], "%"),
        "| Historical EBIT CAGR | %s |" % _fmt_table(m["ebit_cagr_pct"], "%"),
        "| Historical Revenue CAGR | %s |" % _fmt_table(m["revenue_cagr_pct"], "%"),
        "| Historical average ROIC incl. goodwill | %s |" % _fmt_table(m["hist_avg_roic_pct"], "%"),
        "| Incremental ROIC (delta NOPAT / delta IC) | %s |" % _fmt_table(m["incremental_roic_pct"], "%"),
        "| Incremental pre-tax ROIC (delta EBIT / delta IC) | %s |" % _fmt_table(m["incremental_pre_tax_roic_pct"], "%"),
        "",
        "## 5. Automated Flags & Notes",
        "",
    ]

    if result["flags"]:
        for flag in result["flags"]:
            lines.append("- **FLAG:** %s" % flag)
    else:
        lines.append("- None.")
    for note in result["notes"]:
        lines.append("- Note: %s" % note)
    lines.append("")
    return "\n".join(lines)


def _read_regular(path):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValuationError("refusing symlink: %s" % path)
        if exc.errno == errno.ENOENT:
            raise ValuationError("file not found: %s" % path)
        raise ValuationError("cannot read %s: %s" % (path, exc))
    with os.fdopen(fd, "rb") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            raise ValuationError("not a regular file: %s" % path)
        return fh.read().decode("utf-8", errors="replace")


def write_regular(path, text):
    parent = os.path.dirname(os.path.abspath(path))
    if os.path.islink(parent):
        raise ValuationError("refusing symlinked output directory: %s" % parent)
    try:
        os.makedirs(parent, exist_ok=True)
    except OSError as exc:
        raise ValuationError("cannot create output directory %s: %s" % (parent, exc))
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags, 0o666)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValuationError("refusing symlinked output file: %s" % path)
        raise ValuationError("cannot write %s: %s" % (path, exc))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                raise ValuationError("output path is not a regular file: %s" % path)
            fh.write(text)
    except OSError as exc:
        raise ValuationError("cannot write %s: %s" % (path, exc))


def run_compute(project_dir, working_path=None):
    """Run full calculation from files under ``project_dir``; return ``(result, report_text)``."""
    working_text = _read_regular(working_path or os.path.join(project_dir, "out", "working.md"))
    task_text = _read_regular(os.path.join(project_dir, "TASK.md"))
    result = compute_valuation(working_text, task_text)
    report = render_report(result)
    write_regular(os.path.join(project_dir, "out", "valuation.md"), report)
    return result, report


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="valuation.py",
        description="Deterministic Greenblatt/Spitznagel/Buffett valuation calculator.",
    )
    sub = parser.add_subparsers(dest="command")
    p_comp = sub.add_parser("compute", help="Compute valuation metrics from out/working.md and TASK.md.")
    p_comp.add_argument("--project-dir", default=None, help="Project root (default: CLAUDE_PROJECT_DIR or cwd).")
    p_comp.add_argument("--working", default=None, help="Path to working.md (default: <project>/out/working.md).")

    args = parser.parse_args(argv)
    if args.command != "compute":
        parser.print_help(sys.stderr)
        return 2

    project_dir = args.project_dir or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()
    try:
        _result, report = run_compute(
            project_dir,
            working_path=args.working,
        )
    except ValuationError as exc:
        print("valuation.py: error: %s" % exc, file=sys.stderr)
        return 1
    sys.stdout.write(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
