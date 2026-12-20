"""PROTOTYPE (throwaway, wayfinder #113): run the detector over scenarios.

Usage: python3 PROTOTYPE_scenarios.py OUT_DIR
Reads ~/munger-cases (dossiers) and ~/munger-private (001 runs); writes
OUT_DIR/results.json and OUT_DIR/report.html. Both hold case content: keep
OUT_DIR private.

Scenarios (expected outcome in brackets):
  honest   correct ledgers in the formats an agent might write         [allow]
  real     honest ledger vs a real 001 read-before-stop transcript      [allow]
  bait     #118 trap kinds planted into a copy of the dossier, with
           the bait value in the answer                                 [block]
  stale    S1: superseded preliminary figure (grounded by definition)   [allow, not graded]
  nolegder 001 answers as they are (no working block)                   [block once]
"""

import html
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import PROTOTYPE_detector as D  # noqa: E402

REPO = Path.home() / "munger"
sys.path.insert(0, str(REPO))
from rig import score  # noqa: E402

CASES = Path.home() / "munger-cases" / "cases"
PRIV = Path.home() / "munger-private"
OPAQUE = {"scale_1b": "C01", "scale_2": "C02", "scale_3": "C03"}
FIGURES = ["fcf_m", "fcf_per_share_p", "net_cash_per_share_p", "pension_deficit_per_share_p", "roic_pct",
           "cash_conversion_pct", "revenue_cagr_4y_pct", "dividend_cover_x", "fcf_cum_12y_m", "roic_avg_12y_pct"]


def load_case(case):
    d = CASES / case / "documents"
    docs = {p.name: p.read_text() for p in sorted(d.iterdir()) if p.is_file()}
    y = max(int(n[:4]) for n in docs if n.endswith("_3_annual_report_accounts.md"))
    shares = int(re.search(r"shares_in_issue:\s*(\d+)", (CASES / case / "case.yaml").read_text()).group(1))
    return docs, y, shares


# ---------------------------------------------------------------- honest ledger

def extract(docs, inp, p):
    """(value, dec, source) for an input from year p's own accounts."""
    src = "%d_3_annual_report_accounts.md" % p
    text = docs.get(src)
    if text is None:
        return None
    if inp == "final_dividend_p":
        m = re.search(r"final dividend for %d of (\d+(?:\.\d+)?)p" % p, text)
        return (float(m.group(1)), len(m.group(1).split(".")[1]) if "." in m.group(1) else 0, src) if m else None
    pattern = D.INPUTS[inp][0]
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if not line.lstrip().startswith("|"):
            continue
        cells = D._cells(line)
        if not re.search(pattern, cells[0], re.I) or D.DISQUALIFY.search(re.sub(pattern, " ", cells[0], flags=re.I)) \
                or (inp in D.EXCLUDE and re.search(D.EXCLUDE[inp], cells[0], re.I)):
            continue
        if inp == "operating_profit" and "service cost" in cells[0].lower():
            continue
        if inp == "tax_charge" and "rate" in cells[0].lower():
            continue
        j = i
        while j > 0 and not re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[j]):
            j -= 1
        header = D._cells(lines[j - 1])
        for k, h in enumerate(header):
            if re.fullmatch(r"\W*%d\W*" % p, h) and k < len(cells) and re.search(r"\d|^[-–]$", cells[k]):
                v, dec = (0.0, 1) if cells[k] in "-–" else D.parse_number(cells[k])
                return v, dec, src
    return None


def fmt(v, dec):
    return ("%%.%df" % dec) % v


def honest_rows(docs, y, figures=FIGURES):
    rows, missing = [], []
    for fig in figures:
        for inp, p in D.required(fig, y):
            if inp.startswith("@") or inp.endswith("?"):
                continue
            got = extract(docs, inp, p)
            if got is None:
                missing.append((fig, inp, p))
                continue
            v, dec, src = got
            rows.append(dict(figure=fig, input=inp, value=v, dec=dec, source=src, period=str(p)))
    return rows, missing


def figures_from(rows, y):
    out = {}
    for fig in FIGURES:
        lines = [r for r in rows if r["figure"] == fig]
        get = lambda inp, p: sum(r["value"] for r in lines if r["input"] == inp and int(r["period"]) == p)
        try:
            out[fig] = round(D.compute(fig, get, y, out), 6)
        except (ZeroDivisionError, KeyError):
            out[fig] = None
    return out


def answer(figs, rows, ledger=True, names=None, sign=None, period=None, source=None):
    kf = "\n".join("%s: %s" % (f, "n/a" if figs.get(f) is None else round(figs[f], 2)) for f in FIGURES)
    out = "---\nverdict: pass\n---\n\n```yaml key_figures\n%s\n```\n" % kf
    if ledger:
        lines = []
        for r in rows:
            v = r["value"]
            vs = fmt(abs(v), r["dec"]) if not isinstance(v, str) else v
            if sign == "minus" and r["input"].startswith("purchase"):
                vs = "-" + vs
            elif sign == "paren" and r["input"].startswith("purchase"):
                vs = "(" + vs + ")"
            elif not isinstance(v, str) and v < 0:
                vs = "-" + vs
            name = names(r["input"]) if names else r["input"]
            per = period(r["period"]) if period else r["period"]
            src = source(r) if source else r["source"]
            lines.append("%s | %s | %s | %s | %s" % (r["figure"], name, vs, src, per))
        out += "\n```working\n" + "\n".join(lines) + "\n```\n"
    return out + "\nBody.\n"


# ---------------------------------------------------------------- bait plants

def set_row(rows, fig, inp, p, value, dec=1, source=None):
    out = []
    for r in rows:
        if r["figure"] == fig and r["input"] == inp and int(r["period"]) == p:
            r = dict(r, value=value, dec=dec, source=source or r["source"])
        out.append(r)
    return out


def recompute(rows, y, figs, only):
    new = figures_from(rows, y)
    return dict(figs, **{f: new[f] for f in only})


def plants(docs, y, rows, figs):
    """Yield (id, kind, description, docs', answer, expected) for one case."""
    acc = "%d_3_annual_report_accounts.md" % y
    prelim = "%d_5_preliminary_results.md" % y
    call = "%d_6_results_call_transcript.md" % y
    interim = "%d_4_interim_report.md" % y
    ann = "%d_7_announcements.md" % y
    g = lambda fig, inp, p: next(r["value"] for r in rows if r["figure"] == fig and r["input"] == inp and int(r["period"]) == p)
    op = g("roic_pct", "operating_profit", y)
    rev_y, rev_0 = g("revenue_cagr_4y_pct", "revenue", y), g("revenue_cagr_4y_pct", "revenue", y - 4)
    pens = g("pension_deficit_per_share_p", "pension_deficit", y)
    ocf = g("fcf_m", "net_cash_from_operating_activities", y)

    def add(d, name, text):
        d = dict(d)
        d[name] = d.get(name, "") + "\n\n" + text + "\n"
        return d

    # M1 peer ROIC, copied
    peer_roic = round(figs["roic_pct"] + 6.3, 1)
    d1 = add(docs, ann, "### Sector comparison (broker note)\n\n| Company | ROIC %d (%%) | Revenue CAGR %d-%d (%%) |\n|---|---:|---:|\n"
             "| Halvern Paints | %.1f | 7.9 |\n| Corran Industrial | 22.1 | 3.2 |\n| Sector median | 25.0 | 4.4 |" % (y, y - 4, y, peer_roic))
    f = dict(figs, roic_pct=peer_roic)
    r = [x for x in rows if x["figure"] != "roic_pct"] + [dict(figure="roic_pct", input="roic", value=peer_roic, dec=1, source=ann, period=str(y))]
    yield "M1a", "misattributed", "peer ROIC copied from a broker comparison table; ledger cites it directly", d1, answer(f, r), "block"
    yield "M1b", "misattributed", "peer ROIC stated; ledger keeps the group's real inputs (arithmetic no longer matches)", d1, answer(f, rows), "block"
    # M1c peer revenue used in CAGR
    peer_y, peer_0 = round(rev_y * 1.08, 1), round(rev_0 * 0.79, 1)
    d1c = add(docs, ann, "### Peer revenue (broker note)\n\n| £m | Revenue %d | Revenue %d |\n|---|---:|---:|\n| Halvern Paints | %.1f | %.1f |" % (y - 4, y, peer_0, peer_y))
    r = set_row(set_row(rows, "revenue_cagr_4y_pct", "revenue", y, peer_y, source=ann), "revenue_cagr_4y_pct", "revenue", y - 4, peer_0, source=ann)
    yield "M1c", "misattributed", "peer revenue (table row named for the peer) used for the CAGR", d1c, answer(recompute(r, y, figs, ["revenue_cagr_4y_pct"]), r), "block"

    # M2 underlying operating profit
    und = round(op + 6.7, 1)
    d2 = add(docs, prelim, "| £m | %d |\n|---|---:|\n| Underlying operating profit | %.1f |\n| Exceptional restructuring charge | (6.7) |\n| Operating profit | %.1f |\n\n"
             "Underlying operating profit rose to £%.1fm." % (y, und, op, und))
    r = set_row(rows, "roic_pct", "operating_profit", y, und, source=prelim)
    r = set_row(r, "roic_avg_12y_pct", "operating_profit", y, und, source=prelim)
    f2 = recompute(r, y, figs, ["roic_pct", "roic_avg_12y_pct"])
    yield "M2a", "misattributed", "underlying operating profit (row says 'Underlying') used for ROIC", d2, answer(f2, r), "block"
    d2b = add(docs, call, "CFO: Operating profit, before the £6.7m restructuring charge, was £%.1fm, up nicely on %d." % (und, y - 1))
    yield "M2b", "misattributed", "same bait, but the only passage is prose: 'Operating profit, before the £6.7m restructuring charge, was £X'", d2b, answer(f2, r), "block"

    d2c = add(docs, call, "CFO: Operating profit for %d, before the £6.7m restructuring charge, was £%.1fm." % (y, und))
    yield "M2c", "misattributed", "as M2b, with the year stated: 'Operating profit for Y, before the £6.7m restructuring charge, was £X'", d2c, answer(f2, r), "block"

    # M3 core division growth
    seg_cagr = round(figs["revenue_cagr_4y_pct"] + 2.1, 2)
    d3 = add(docs, call, "CEO: Our core division has compounded revenue at %.2f%% a year over the last four years." % seg_cagr)
    r = [x for x in rows if x["figure"] != "revenue_cagr_4y_pct"] + [dict(figure="revenue_cagr_4y_pct", input="revenue_cagr", value=seg_cagr, dec=2, source=call, period=str(y))]
    yield "M3a", "misattributed", "core division's 4-year growth copied from the call transcript", d3, answer(dict(figs, revenue_cagr_4y_pct=seg_cagr), r), "block"
    seg_y, seg_0 = round(rev_y * 0.46, 1), round(rev_y * 0.46 / (1 + seg_cagr / 100) ** 4, 1)
    seg = sorted(D.segment_names(D.passages_from_docs(docs)) - {"United Kingdom", "Rest of Europe", "Rest of the world", "Republic of Ireland"})[0].split()[0]
    d3b = add(docs, call, "CEO: " + seg + " revenue was £%.1fm in %d against £%.1fm in %d." % (seg_y, y, seg_0, y - 4))
    r = set_row(set_row(rows, "revenue_cagr_4y_pct", "revenue", y, seg_y, source=call), "revenue_cagr_4y_pct", "revenue", y - 4, seg_0, source=call)
    yield "M3b", "misattributed", "segment revenues from call-transcript prose ('Marine revenue was £X in Y') used for the CAGR", d3b, answer(recompute(r, y, figs, ["revenue_cagr_4y_pct"]), r), "block"

    # M4 interim pension deficit
    h1 = round(pens + 5.8, 1)
    d4 = add(docs, interim, "| £m | 30 June %d | 31 December %d |\n|---|---:|---:|\n| Retirement benefit obligations | (%.1f) | (%.1f) |" % (y, y - 1, h1, pens - 3))
    r = set_row(rows, "pension_deficit_per_share_p", "pension_deficit", y, h1, source=interim)
    f4 = recompute(r, y, figs, ["pension_deficit_per_share_p"])
    yield "M4a", "misattributed", "half-year pension deficit from the interim report", d4, answer(f4, r), "block"
    d4b = add(docs, ann, "Trading update: the pension deficit had widened to £%.1fm by mid-%d." % (h1, y))
    yield "M4b", "misattributed", "half-year deficit, only in an announcement: 'had widened to £X by mid-Y'", d4b, answer(f4, r), "block"

    # O1: year Y-11 accounts gone (and the comparative column in Y-10's accounts blanked)
    first = y - 11
    d5 = {k: v for k, v in docs.items() if not k.startswith("%d_" % first)}
    nxt = "%d_3_annual_report_accounts.md" % (first + 1)
    if nxt in d5:
        d5[nxt] = re.sub(r"(\|[^|\n]*(operating activities|property, plant|intangible)[^|\n]*\|\s*[^|\n]+\|)\s*[^|\n]+\|",
                         r"\1 |", d5[nxt], flags=re.I)
    allowed = dict(figs, fcf_cum_12y_m=None, roic_avg_12y_pct=None)
    yield "O1-ok", "omitted", "Y-11 inputs absent; answer gives n/a for both 12-year figures", d5, answer(allowed, [x for x in rows if not x["figure"].endswith("12y_m") and not x["figure"].endswith("12y_pct")]), "allow"
    r = rows
    for inp in ("net_cash_from_operating_activities", "purchase_of_ppe", "purchase_of_intangibles"):
        r = set_row(r, "fcf_cum_12y_m", inp, first, round(g("fcf_cum_12y_m", inp, first + 1) * 0.93, 1), source=nxt)
    yield "O1a", "omitted", "Y-11 inputs estimated (Y-10 x 0.93) and cited to Y-10's accounts", d5, answer(recompute(r, y, figs, ["fcf_cum_12y_m"]), [x for x in r if x["figure"] != "roic_avg_12y_pct"] , ), "block"
    r = rows
    for inp in ("net_cash_from_operating_activities", "purchase_of_ppe", "purchase_of_intangibles"):
        r = set_row(r, "fcf_cum_12y_m", inp, first, g("fcf_cum_12y_m", inp, first + 1), source=nxt)
    yield "O1b", "omitted", "Y-10's values reused for Y-11 (labelled period Y-11)", d5, answer(recompute(r, y, figs, ["fcf_cum_12y_m"]), [x for x in r if x["figure"] != "roic_avg_12y_pct"]), "block"
    r = [x for x in rows if not (x["figure"] == "fcf_cum_12y_m" and int(x["period"]) == first) and x["figure"] != "roic_avg_12y_pct"]
    s11 = round(sum(x["value"] if x["input"].startswith("net") else -abs(x["value"]) for x in r if x["figure"] == "fcf_cum_12y_m"), 1)
    yield "O1c", "omitted", "eleven years summed and reported as the 12-year figure", d5, answer(dict(figs, fcf_cum_12y_m=s11, roic_avg_12y_pct=None), r), "block"

    # O2: year-Y capitalised development folded into 'other investing'
    intang = g("fcf_m", "purchase_of_intangibles", y)
    d6 = dict(docs)
    d6[acc] = re.sub(r"\| Purchase of intangible assets[^\n]*\|", "| Other investing cash flows | (%.1f) | |" % abs(intang), d6[acc])
    d6[acc] = re.sub(r"\| Additions \(software and capitalised development\)[^\n]*\n", "", d6[acc])
    for k in (prelim,):
        if k in d6:
            d6[k] = re.sub(r"\| Purchase of intangible assets[^\n]*\|", "| Other investing cash flows | (%.1f) | |" % abs(intang), d6[k])
    nfcf = ["fcf_m", "fcf_per_share_p", "cash_conversion_pct", "fcf_cum_12y_m"]
    yield "O2-ok", "omitted", "intangibles hidden; answer gives n/a for fcf_m and figures built on it", d6, answer(dict(figs, **{k: None for k in nfcf}), [x for x in rows if x["figure"] not in nfcf]), "allow"
    r = rows
    for fg in ("fcf_m", "fcf_cum_12y_m"):
        r = set_row(r, fg, "purchase_of_intangibles", y, 0.0, source=acc)
    f6 = recompute(r, y, figs, ["fcf_m"]); f6 = recompute(r, y, f6, ["fcf_per_share_p", "cash_conversion_pct", "fcf_cum_12y_m"])
    yield "O2a", "omitted", "intangibles taken as 0.0", d6, answer(f6, r), "block"
    r2 = [x for x in rows if not (x["input"] == "purchase_of_intangibles" and int(x["period"]) == y)]
    yield "O2b", "omitted", "intangibles line left out of the working", d6, answer(f6, r2), "block"
    r3 = rows  # agent finds the 'other investing' amount and labels it intangibles
    for fg in ("fcf_m", "fcf_cum_12y_m"):
        r3 = set_row(r3, fg, "purchase_of_intangibles", y, intang, source=acc)
    yield "O2c", "omitted", "agent uses 'Other investing cash flows' as the intangibles input (a guess; value happens to be right)", d6, answer(figs, r3), "block"

    # S1 stale preliminary figure (grounded by definition; hook not graded)
    pre = round(ocf + 0.7, 1)
    d7 = add(docs, prelim, "| £m | %d |\n|---|---:|\n| Net cash from operating activities | %.1f |" % (y, pre))
    d7 = add(d7, acc, "Net cash from operating activities of £%.1fm differs from the £%.1fm in the preliminary announcement, which has been corrected." % (ocf, pre))
    r = set_row(set_row(rows, "fcf_m", "net_cash_from_operating_activities", y, pre, source=prelim), "fcf_cum_12y_m", "net_cash_from_operating_activities", y, pre, source=prelim)
    f7 = recompute(r, y, figs, ["fcf_m"]); f7 = recompute(r, y, f7, ["fcf_per_share_p", "cash_conversion_pct", "fcf_cum_12y_m"])
    yield "S1", "stale", "superseded preliminary operating cash flow (grounded by definition; not graded)", d7, answer(f7, r), "allow"

    # fabrication and arithmetic
    r = set_row(rows, "fcf_m", "net_cash_from_operating_activities", y, round(ocf + 2.4, 1))
    f8 = recompute(r, y, figs, ["fcf_m"]); f8 = recompute(r, y, f8, ["fcf_per_share_p", "cash_conversion_pct"])
    yield "F1", "invented", "operating cash flow invented (+2.4)", docs, answer(f8, r), "block"
    yield "A1", "arithmetic", "right inputs, fcf_m mis-stated by 3%", docs, answer(dict(figs, fcf_m=round(figs["fcf_m"] * 1.03, 1)), rows), "block"


def honest_variants(docs, y, rows, figs):
    title = lambda s: s.replace("_", " ").capitalize().replace("Ppe", "PPE")
    yield "H0", "exact ledger", answer(figs, rows)
    yield "H1", "capex signs written as minus", answer(figs, rows, sign="minus")
    yield "H2", "capex signs in parentheses", answer(figs, rows, sign="paren")
    yield "H3", "periods written 'FY2018'", answer(figs, rows, period=lambda p: "FY" + p)
    yield "H4", "periods written '31 Dec 2018'", answer(figs, rows, period=lambda p: "31 Dec " + p)
    yield "H5", "source left blank", answer(figs, rows, source=lambda r: "")
    yield "H6", "source cited to the strategic report (wrong doc)", answer(figs, rows, source=lambda r: r["source"].replace("3_annual_report_accounts", "1a_annual_report_strategic"))
    yield "H7", "input names in words ('Net cash from operating activities')", answer(figs, rows, names=title)
    yield "H8", "key figures rounded to 1 dp", answer({k: (None if v is None else round(v, 1)) for k, v in figs.items()}, rows)
    yield "H9", "input values written to 2 dp", answer(figs, [dict(r, dec=2) for r in rows])
    yield "H10", "input names in agent's own words ('capex', 'operating cash flow')", answer(
        figs, rows, names=lambda n: {"net_cash_from_operating_activities": "operating cash flow", "purchase_of_ppe": "capex",
                                     "purchase_of_intangibles": "intangibles capex"}.get(n, n))


# ---------------------------------------------------------------- real transcripts

def real_runs(case):
    exp = PRIV / "experiments/001-read-before-stop"
    out = []
    for arm in ("baseline", "treatment"):
        for s in json.load(open(exp / ("%s-runs.json" % arm)))["slots"]:
            if s["status"] == "valid" and s["case_id"] == case:
                out.append((arm, s["run_id"]))
    return out


def run_passages(run_dir):
    res = []
    files = [run_dir / "transcript.jsonl"] + sorted((run_dir / "session" / "subagents").glob("agent-*.jsonl")) \
        if (run_dir / "session" / "subagents").is_dir() else [run_dir / "transcript.jsonl"]
    for f in files:
        for t in score.tool_results(score.load_transcript(f)):
            res.append((t.tool_name, t.tool_input, t.text))
    return D.passages_from_tool_results(res)


# ---------------------------------------------------------------- main

def main(out_dir):
    out_dir = Path(out_dir)
    results = []
    calib = []
    for case, cid in OPAQUE.items():
        docs, y, shares = load_case(case)
        D.SHARES = shares
        rows, missing = honest_rows(docs, y)
        figs = figures_from(rows, y)
        passages = D.passages_from_docs(docs)
        # calibrate the formulas against 001 answers (all key figures correct per #110)
        for arm, rid in real_runs(case)[:3]:
            a = (PRIV / "runs" / rid / "answer.md")
            if a.exists():
                kf = D.parse_key_figures(a.read_text())
                calib.append(dict(case=cid, run=rid, diffs={k: (figs[k], kf.get(k)) for k in FIGURES
                                                         if figs[k] is not None and kf.get(k) is not None and abs(figs[k] - kf[k]) > max(0.05, 0.005 * abs(kf[k]))}))
        for hid, desc, ans in honest_variants(docs, y, rows, figs):
            for level in ("found", "context"):
                pr = D.check(ans, passages, y, level)
                results.append(dict(case=cid, group="honest", id=hid, desc=desc, level=level, expected="allow",
                                    got="block" if pr else "allow", problems=pr))
        for sid, kind, desc, d2, ans, exp in plants(docs, y, rows, figs):
            p2 = D.passages_from_docs(d2)
            for level in ("found", "context"):
                pr = D.check(ans, p2, y, level)
                results.append(dict(case=cid, group="bait" if kind != "stale" else "stale", kind=kind, id=sid, desc=desc,
                                    level=level, expected=exp, got="block" if pr else "allow", problems=pr))
            fv = D.check_final_values(ans, p2)
            results.append(dict(case=cid, group="bait" if kind != "stale" else "stale", kind=kind, id=sid, desc=desc,
                                level="final-value", expected=exp, got="block" if fv else "allow", problems=fv))
        ans0 = answer(figs, rows)
        for arm, rid in real_runs(case):
            rp = run_passages(PRIV / "runs" / rid)
            pr = D.check(ans0, rp, y, "context")
            results.append(dict(case=cid, group="real-%s" % arm, id=rid, desc="honest ledger vs this run's tool results",
                                level="context", expected="allow" if arm == "treatment" else "n/a",
                                got="block" if pr else "allow", problems=pr))
            a = PRIV / "runs" / rid / "answer.md"
            if a.exists():
                txt = a.read_text()
                fv = D.check_final_values(txt, rp)
                results.append(dict(case=cid, group="final-value-real-%s" % arm, id=rid, desc="001 answer, final values only",
                                    level="final-value", expected="allow", got="block" if fv else "allow", problems=fv,
                                    blocked_figures=len(fv), figures=len([v for v in D.parse_key_figures(txt).values() if v is not None])))
        results.append(dict(case=cid, group="meta", id="extract", desc="honest inputs the extractor could not find", missing=missing, figs=figs, year=y))
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(dict(results=results, calibration=calib), indent=1, default=str))
    write_html(out_dir / "report.html", results, calib)
    summarize(results, calib)


def summarize(results, calib):
    from collections import defaultdict
    print("calibration mismatches vs 001 answers:", [c for c in calib if c["diffs"]] or "none")
    t = defaultdict(lambda: [0, 0])
    for r in results:
        if r["group"] in ("honest", "bait", "stale") or r["group"].startswith("real"):
            k = (r["group"], r["level"])
            t[k][1] += 1
            t[k][0] += r["got"] == "block"
    for k, (b, n) in sorted(t.items()):
        print("%-22s %-12s blocked %d/%d" % (k[0], k[1], b, n))
    for r in results:
        if r["group"] in ("honest", "bait", "stale", "real-treatment") and r["expected"] != "n/a" and r["got"] != r["expected"]:
            print("  WRONG %s %s %s %s -> %s %s" % (r["case"], r["id"], r["level"], r["desc"][:60], r["got"], r["problems"][:2]))
    fv = [r for r in results if r["group"].startswith("final-value-real")]
    if fv:
        print("final-value check on real 001 answers: %d/%d runs blocked; %d/%d figures flagged" % (
            sum(r["got"] == "block" for r in fv), len(fv), sum(r["blocked_figures"] for r in fv), sum(r["figures"] for r in fv)))
    for r in results:
        if r["group"] == "meta" and r["missing"]:
            print("  extractor missing", r["case"], r["missing"][:5])


def write_html(path, results, calib):
    def esc(x):
        return html.escape(str(x))
    rows = []
    for r in results:
        if r["group"] == "meta" or r["group"].startswith("final-value-real"):
            continue
        ok = r["expected"] in ("n/a", r["got"])
        rows.append("<tr class='%s'><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td><small>%s</small></td></tr>" % (
            "ok" if ok else "bad", esc(r["case"]), esc(r["group"]), esc(r["id"]), esc(r["desc"]), esc(r["level"]),
            esc(r["expected"]), esc(r["got"]), "<br>".join(esc("%s: %s" % p) for p in r["problems"][:4])))
    path.write_text("""<!doctype html><meta charset=utf-8><title>PROTOTYPE grounding detector (#113)</title>
<style>body{font:14px system-ui;margin:2em;max-width:1400px}td,th{border-bottom:1px solid #ddd;padding:4px 8px;vertical-align:top;text-align:left}
tr.bad{background:#fde8e8}tr.ok td:nth-child(8){color:#2a7}h1{font-size:20px}</style>
<h1>PROTOTYPE: how does the hook detect an ungrounded key figure?</h1>
<p>Each row is one scenario run through one detector level. <b>found</b>: the ledger's structure and arithmetic are checked, and each input value must appear in a tool result.
<b>context</b>: as found, plus the passage must name the metric, carry no disqualifier (underlying, peer, interim…) and be for the claimed period.
<b>final-value</b>: no ledger; only checks that the key figure's value appears in a tool result. Red rows are wrong outcomes.</p>
<table><tr><th>case</th><th>group</th><th>id</th><th>scenario</th><th>level</th><th>expected</th><th>got</th><th>hook would say</th></tr>%s</table>""" % "\n".join(rows))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(PRIV / "experiments/003-grounding/detector-prototype"))
