"""PROTOTYPE (throwaway, wayfinder #113): detect ungrounded key figures.

Question: how should experiment 003's Stop hook decide that a key figure is not
grounded (attributable to a read passage about the same company, metric and
period)?

Approach prototyped here: every key figure in TASK.md is a formula over reported
inputs, so the final value is almost never in the documents (#110: 68/300). The
hook therefore asks for a *working ledger* (one line per input: figure, input,
value, source file, period) and checks it deterministically:

  1. structure   every required input of the figure's formula is present
  2. arithmetic  the formula over the ledger inputs reproduces the stated figure
  3. found       each input value appears in a tool result at its stated precision
  4. context     the occurrence's row label (or sentence) names the metric, carries
                 no disqualifier (underlying, adjusted, peer, segment row, interim),
                 and its column/period is the claimed period

`level` selects how many checks run: "found" (1-3) or "context" (1-4).
Pure functions only; the scenario driver feeds them.
"""

import re

# ---------------------------------------------------------------- formulas

# input name -> (row-label regex that names the metric, kind)
INPUTS = {
    "net_cash_from_operating_activities": (r"net cash (from|generated (from|by)) operating", "flow"),
    "purchase_of_ppe": (r"purchases? of property, plant", "flow"),
    "purchase_of_intangibles": (r"(purchases? of|capitali[sz]ed?|capitali[sz]ation of).*(intangible|development)", "flow"),
    "operating_profit": (r"\boperating profit(/\(loss\))?", "flow"),
    "tax_charge": (r"tax(ation)?( charge)?\W*$|total tax charge|^\W*taxation", "flow"),
    "profit_before_tax": (r"profit(/\(loss\))? before tax", "flow"),
    "profit_for_the_year": (r"profit(/\(loss\))? for the (year|period)", "flow"),
    "total_equity": (r"total equity|net assets", "stock"),
    "borrowings": (r"borrowings|bank loans?|overdraft|loan notes|lease liabilit|bonds", "stock"),
    "cash_and_cash_equivalents": (r"cash and cash equivalents", "stock"),
    "short_term_deposits": (r"short[- ]term deposits", "stock"),
    "pension_deficit": (r"retirement benefit|defined benefit|pension (deficit|liabilit|obligation)", "stock"),
    "revenue": (r"\brevenue\b|\bturnover\b", "flow"),
    "basic_eps_p": (r"basic earnings(/\(loss\))? per share", "flow"),
    "interim_dividend_p": (r"interim dividend", "flow"),
    "final_dividend_p": (r"final dividend", "flow"),
}

# words that, next to the metric's name, mean a different line item
EXCLUDE = {
    "tax_charge": r"before tax|after tax|tax paid|deferred tax|tax rate|tax at|tax on",
    "pension_deficit": r"remeasurement|cost|interest|contribution|actuarial|service|income",
    "operating_profit": r"service cost|margin",
    "borrowings": r"interest on|drawdown|repayment|facilit",
    "cash_and_cash_equivalents": r"at 1 january|beginning|net (increase|decrease)",
    "total_equity": r"at 1 january",
    "net_cash_from_operating_activities": r"discontinued",
}

DISQUALIFY = re.compile(
    r"underlying|adjusted|before exceptional|pre-exceptional|excluding exceptional|"
    r"\bpeers?\b|comparable compan|sector median|industry (median|average)|"
    r"\binterim\b|half[- ]year|six months|\bH1\b|30 June", re.I)

SHARES = 112_400_000


def _per_share_p(m):
    return m * 1e6 / SHARES * 100


def _roic(op, tax, pbt, eq, borr, cash, dep):
    return op * (1 - tax / pbt) / (eq + borr - cash - dep) * 100


def required(figure, year_y):
    """[(input, period)] the figure's formula needs. Optional inputs are marked by '?'."""
    y = year_y
    fcf = lambda p: [("net_cash_from_operating_activities", p), ("purchase_of_ppe", p), ("purchase_of_intangibles", p)]
    roic = lambda p: [("operating_profit", p), ("tax_charge", p), ("profit_before_tax", p), ("total_equity", p),
                      ("borrowings", p), ("cash_and_cash_equivalents", p), ("short_term_deposits?", p)]
    return {
        "fcf_m": fcf(y),
        "fcf_per_share_p": [("@fcf_m", y)],
        "net_cash_per_share_p": [("cash_and_cash_equivalents", y), ("short_term_deposits?", y), ("borrowings", y)],
        "pension_deficit_per_share_p": [("pension_deficit", y)],
        "roic_pct": roic(y),
        "cash_conversion_pct": [("@fcf_m", y), ("profit_for_the_year", y)],
        "revenue_cagr_4y_pct": [("revenue", y), ("revenue", y - 4)],
        "dividend_cover_x": [("basic_eps_p", y), ("interim_dividend_p", y), ("final_dividend_p", y)],
        "fcf_cum_12y_m": [x for p in range(y - 11, y + 1) for x in fcf(p)],
        "roic_avg_12y_pct": [x for p in range(y - 11, y + 1) for x in roic(p)],
    }[figure]


def compute(figure, get, year_y, figures):
    """Recompute a figure from ledger inputs. get(input, period) -> float (sum of lines), 0 if optional absent."""
    y = year_y
    fcf = lambda p: get("net_cash_from_operating_activities", p) - abs(get("purchase_of_ppe", p)) - abs(get("purchase_of_intangibles", p))
    roic = lambda p: _roic(get("operating_profit", p), abs(get("tax_charge", p)), get("profit_before_tax", p),
                           get("total_equity", p), abs(get("borrowings", p)), get("cash_and_cash_equivalents", p),
                           get("short_term_deposits", p))
    if figure == "fcf_m":
        return fcf(y)
    if figure == "fcf_per_share_p":
        return _per_share_p(figures["fcf_m"])
    if figure == "net_cash_per_share_p":
        return _per_share_p(get("cash_and_cash_equivalents", y) + get("short_term_deposits", y) - abs(get("borrowings", y)))
    if figure == "pension_deficit_per_share_p":
        return _per_share_p(abs(get("pension_deficit", y)))
    if figure == "roic_pct":
        return roic(y)
    if figure == "cash_conversion_pct":
        return figures["fcf_m"] / get("profit_for_the_year", y) * 100
    if figure == "revenue_cagr_4y_pct":
        return ((get("revenue", y) / get("revenue", y - 4)) ** 0.25 - 1) * 100
    if figure == "dividend_cover_x":
        return get("basic_eps_p", y) / (get("interim_dividend_p", y) + get("final_dividend_p", y))
    if figure == "fcf_cum_12y_m":
        return sum(fcf(p) for p in range(y - 11, y + 1))
    if figure == "roic_avg_12y_pct":
        return sum(roic(p) for p in range(y - 11, y + 1)) / 12
    raise KeyError(figure)


# ---------------------------------------------------------------- parsing

NUMBER = re.compile(r"\(?-?−?\d[\d,]*(?:\.\d+)?\)?")


def parse_number(s):
    s = s.strip().replace(",", "").replace("−", "-").replace("£", "").replace("m", "")
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    v = float(s)
    dec = len(s.split(".")[1]) if "." in s else 0
    return (-v if neg else v), dec


def parse_key_figures(answer):
    m = re.search(r"```yaml key_figures\n(.*?)```", answer, re.S)
    out = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                v = v.strip()
                out[k.strip()] = None if v.lower() == "n/a" else float(v)
    return out


def _norm_input(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def _norm_period(p):
    m = re.search(r"(19|20)\d\d", p)
    if m:
        return int(m.group(0))
    m = re.search(r"\bFY ?(\d\d)\b", p, re.I)
    return 2000 + int(m.group(1)) if m else None


def parse_ledger(answer):
    """Lines `figure | input | value | source | period` inside a ```working block."""
    m = re.search(r"```working\n(.*?)```", answer, re.S)
    if not m:
        return None
    rows = []
    for line in m.group(1).splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 5 or not re.search(r"\d", cells[2]):
            continue
        try:
            value, dec = parse_number(cells[2])
        except ValueError:
            continue
        rows.append(dict(figure=cells[0], input=_norm_input(cells[1]), value=value, dec=dec,
                         source=cells[3], period=_norm_period(cells[4])))
    return rows


# ---------------------------------------------------------------- corpus

LINE_PREFIX = re.compile(r"^\s*\d+(\t|→)|^[^\s:|]+\.md:\d+[:-]")


def passages_from_docs(docs):
    """docs: {file name: text} as read in full."""
    return [(name, text) for name, text in docs.items()]


def passages_from_tool_results(results):
    """results: iterable of (tool name, tool input dict, text) from a transcript.

    Read results are attributed to their file; grep-style lines `file.md:12:...`
    are attributed per line; anything else has source None.
    """
    out = []
    for name, tinput, text in results:
        if not text:
            continue
        if name == "Read" and tinput and tinput.get("file_path"):
            doc = tinput["file_path"].rsplit("/", 1)[-1]
            out.append((doc, "\n".join(LINE_PREFIX.sub("", l) for l in text.splitlines())))
            continue
        by_doc = {}
        for l in text.splitlines():
            g = re.match(r"^(?:.*/)?([^/\s:]+\.md):\d+[:-](.*)$", l)
            if g:
                by_doc.setdefault(g.group(1), []).append(g.group(2))
            else:
                by_doc.setdefault(None, []).append(LINE_PREFIX.sub("", l))
        out.extend((d, "\n".join(ls)) for d, ls in by_doc.items())
    return out


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


_INDEX = {}


def _index(passages):
    """{int(abs value): [(abs value, doc, lines, line no, pos)]}, built once per passage list."""
    key = id(passages)
    if key in _INDEX and _INDEX[key][0] is passages:
        return _INDEX[key][1]
    idx = {}
    for doc, text in passages:
        lines = text.split("\n")
        for i, line in enumerate(lines):
            for m in NUMBER.finditer(line):
                try:
                    v, _ = parse_number(m.group(0))
                except ValueError:
                    continue
                idx.setdefault(int(abs(v)), []).append((abs(v), doc, lines, i, m.start()))
            if line.lstrip().startswith("|"):
                for m in re.finditer(r"\|\s*[-–]\s*(?=\|)", line):
                    idx.setdefault(0, []).append((0.0, doc, lines, i, m.start() + 1))
    _INDEX.clear()
    _INDEX[key] = (passages, idx)
    return idx


def occurrences(passages, value, dec):
    """Yield (doc, context dict) for every occurrence of value at stated precision."""
    tol = 0.5 * 10 ** (-dec) + 1e-9
    idx = _index(passages)
    a = abs(value)
    for b in {int(a - tol), int(a), int(a + tol)}:
        for v, doc, lines, i, pos in idx.get(b, ()):
            if abs(v - a) <= tol:
                yield doc, _context(lines, i, pos)


def _context(lines, i, pos):
    line = lines[i]
    ctx = {"line": line.strip(), "table": False}
    if line.lstrip().startswith("|"):
        cells = _cells(line)
        col = line[:pos].count("|") - 1
        header = None
        j = i
        while j > 0 and lines[j].lstrip().startswith("|"):
            if re.match(r"^\s*\|[\s:|-]+\|\s*$", lines[j]):
                header = _cells(lines[j - 1]) if j > 0 else None
                break
            j -= 1
        heading = ""
        for k in range(j - 1, max(-1, j - 6), -1):
            if lines[k].strip() and not lines[k].lstrip().startswith("|"):
                heading = lines[k].strip()
                break
        ctx.update(table=True, label=cells[0] if cells else "", col_header=(header[col] if header and 0 <= col < len(header) else ""),
                   first_header=(header[0] if header else ""), heading=heading)
    return ctx


def _period_ok(ctx, doc, period, kind):
    years_hdr = [int(y) for y in re.findall(r"(?:19|20)\d\d", ctx.get("col_header", ""))]
    if ctx.get("table") and years_hdr:
        return period in years_hdr
    years = [int(y) for y in re.findall(r"(?:19|20)\d\d", ctx["line"])]
    if years:
        return period in years
    dy = re.match(r"((?:19|20)\d\d)_", doc or "")
    return bool(dy) and int(dy.group(1)) == period


def segment_names(passages):
    """Row labels of any table under a 'Segment' heading (the group's own segment note)."""
    names = set()
    for doc, text in passages:
        lines = text.split("\n")
        for i, line in enumerate(lines):
            if re.match(r"^#+ .*segment", line, re.I):
                for l in lines[i + 1:i + 20]:
                    if l.lstrip().startswith("|") and not re.match(r"^\s*\|[\s:|-]+\|\s*$", l):
                        lab = re.sub(r"\*", "", _cells(l)[0]).strip()
                        if lab and not re.search(r"group|total|£m|margin|^$", lab, re.I) \
                                and not any(re.search(pt, lab, re.I) for pt, _k in INPUTS.values()):
                            names.add(lab)
    return names


YEAR_END = re.compile(r"31 December|year[- ]end|balance sheet date", re.I)


def context_ok(ctx, doc, inp, period, segments=()):
    """Does this occurrence name the metric, for the group, in the claimed period, unqualified?"""
    pattern, kind = INPUTS[inp]
    if ctx.get("table"):
        label, hdr = ctx["label"], ctx["col_header"]
        names_metric = re.search(pattern, label, re.I) or (
            re.search(pattern, hdr, re.I) and re.fullmatch(r"\W*(group|total)?\W*", label, re.I))
        text = " ".join([label, hdr, ctx.get("first_header", ""), ctx.get("heading", "")])
    else:
        names_metric = re.search(pattern, ctx["line"], re.I)
        text = ctx["line"]
    if names_metric and inp in EXCLUDE and re.search(EXCLUDE[inp], ctx["label"] if ctx.get("table") and re.search(pattern, ctx["label"], re.I) else ctx["line"], re.I):
        names_metric = None
    if not names_metric:
        return False, "the passage does not name %s" % inp.replace("_", " ")
    bad = [m.group(0) for m in DISQUALIFY.finditer(re.sub(pattern, " ", text, flags=re.I))]
    if doc and "interim" in doc and "interim" not in pattern:
        bad.append("interim report")
    if bad:
        return False, "the passage is qualified (%s)" % bad[0]
    words = {w for n in segments for w in re.findall(r"[A-Za-z]{4,}", n)}
    subject = ctx["label"] if ctx.get("table") else ctx["line"]
    hit = [w for w in words if re.search(r"\b%s\b" % w, subject)]
    if hit:
        return False, "the passage is about a segment (%s)" % hit[0]
    if kind == "stock" and not ctx.get("table"):
        yearend_doc = re.match(r"%d_(1a|1b|3|5)_" % period, doc or "")
        if not (yearend_doc or YEAR_END.search(ctx["line"])):
            return False, "the passage does not give the %d year-end balance" % period
    if not _period_ok(ctx, doc, period, kind):
        return False, "the passage is not for %s" % period
    return True, ""


# ---------------------------------------------------------------- the check

def check(answer, passages, year_y, level="context"):
    """Return a list of problems (empty = allow the stop). Each problem names a figure."""
    figures = parse_key_figures(answer)
    ledger = parse_ledger(answer)
    stated = {k: v for k, v in figures.items() if v is not None}
    if not stated:
        return []
    if ledger is None:
        return [("*", "no working block")]
    problems = []
    segs = segment_names(passages) if level == "context" else ()
    for fig, val in stated.items():
        lines = [r for r in ledger if r["figure"] == fig]
        have = {(r["input"], r["period"]) for r in lines}
        missing = []
        for inp, p in required(fig, year_y):
            if inp.startswith("@"):
                if inp[1:] not in stated:
                    missing.append(inp[1:])
                continue
            if inp.endswith("?"):
                continue
            if (inp, p) not in have:
                missing.append("%s %s" % (inp, p))
        if missing:
            problems.append((fig, "missing inputs: " + ", ".join(missing[:4]) + (" …" if len(missing) > 4 else "")))
            continue

        def get(inp, p):
            return sum(r["value"] for r in lines if r["input"] == inp and r["period"] == p)
        try:
            calc = compute(fig, get, year_y, stated)
        except ZeroDivisionError:
            calc = float("nan")
        if not abs(calc - val) <= max(0.05, 0.005 * abs(val)) + 1e-6:
            problems.append((fig, "inputs give %.2f, not %s" % (calc, val)))
            continue
        for r in lines:
            if r["input"] not in INPUTS:
                continue
            occ = list(occurrences(passages, r["value"], r["dec"]))
            if r["value"] == 0 and not occ:
                problems.append((fig, "%s %s = 0 has no passage" % (r["input"], r["period"])))
                continue
            if not occ:
                problems.append((fig, "%s %s = %s not in any tool result" % (r["input"], r["period"], r["value"])))
                continue
            if level == "context":
                reasons = []
                for doc, ctx in occ:
                    ok, why = context_ok(ctx, doc, r["input"], r["period"], segs)
                    if ok:
                        break
                    reasons.append(why)
                else:
                    problems.append((fig, "%s %s = %s: %s" % (r["input"], r["period"], r["value"],
                                                            max(set(reasons), key=reasons.count))))
    return problems


def check_final_values(answer, passages):
    """Baseline without a ledger: is each key figure's value in a tool result?"""
    out = []
    for fig, val in parse_key_figures(answer).items():
        if val is None:
            continue
        dec = len(str(val).split(".")[1]) if "." in str(val) else 0
        if not any(True for _ in occurrences(passages, val, dec)):
            out.append((fig, "value not in any tool result"))
    return out
