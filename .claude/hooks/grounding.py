"""Stop hook: do not let the run end on key figures that can't be traced to a document.

The answer is $CLAUDE_PROJECT_DIR/out/answer.md, the file the rig scores. If its
```yaml key_figures``` block gives at least one figure as a number, the hook
asks for a working ledger in out/working.md:

    year_y: <year>
    figure | input | value | source file | period

one line per formula input, and checks each figure that is given as a number:

  1. structure   every input the figure's formula needs is there, for every period;
  2. arithmetic  the formula over the ledger reproduces the figure in answer.md;
  3. found       each value appears in a tool result at its stated precision;
  4. context     at least one occurrence names the line item, for the group, in
                 the stated period, with no qualifier (underlying, adjusted, peer,
                 segment, interim, ...).

Tool results are taken from the main session transcript (the Stop event's
transcript_path) and every file under the session's subagents/ and
tool-results/ folders. Shares in issue come from TASK.md.

It blocks when out/working.md is missing or any check fails, and is silent when
every key figure is n/a or there is no answer. It blocks at most MAX_BLOCKS
times per session, counted from its own earlier block messages in the
transcript (they open with REASON_PREFIX); after that it allows the stop and
logs what still fails. It never returns continue:false.

If RIG_ADDITION_LOG is set, every firing appends one JSON line to that file.

The hook reads only the Stop event on stdin, TASK.md and out/ in the export,
the session transcript and the session's subagents/ and tool-results/ folders.
"""

import json
import os
import re
import sys

MAX_BLOCKS = 3
MAX_LINES = 15
REASON_PREFIX = "Grounding check:"

FIGURES = ["fcf_m", "fcf_per_share_p", "net_cash_per_share_p", "pension_deficit_per_share_p", "roic_pct",
           "cash_conversion_pct", "revenue_cagr_4y_pct", "dividend_cover_x", "fcf_cum_12y_m", "roic_avg_12y_pct"]

# ---------------------------------------------------------------- formulas

# input name -> (regex for a row label or sentence that names the line item, kind)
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

# words that, next to the line item's name, mean a different line item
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

FCF = ("net_cash_from_operating_activities", "purchase_of_ppe", "purchase_of_intangibles")
ROIC = ("operating_profit", "tax_charge", "profit_before_tax", "total_equity", "borrowings",
        "cash_and_cash_equivalents", "short_term_deposits?")


def required(figure, y):
    """[(input, period)] the figure's formula needs. '?' marks an optional input,
    '@' another key figure the formula uses."""
    def fcf(p):
        return [(i, p) for i in FCF]

    def roic(p):
        return [(i, p) for i in ROIC]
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


def compute(figure, get, y, figures, shares):
    """Recompute a figure from ledger inputs. get(input, period) -> float, 0 if absent."""
    def per_share_p(m):
        return m * 1e6 / shares * 100

    def fcf(p):
        return (get("net_cash_from_operating_activities", p) - abs(get("purchase_of_ppe", p))
                - abs(get("purchase_of_intangibles", p)))

    def roic(p):
        op, tax, pbt = get("operating_profit", p), abs(get("tax_charge", p)), get("profit_before_tax", p)
        invested = (get("total_equity", p) + abs(get("borrowings", p)) - get("cash_and_cash_equivalents", p)
                    - get("short_term_deposits", p))
        return op * (1 - tax / pbt) / invested * 100
    if figure == "fcf_m":
        return fcf(y)
    if figure == "fcf_per_share_p":
        return per_share_p(figures["fcf_m"])
    if figure == "net_cash_per_share_p":
        return per_share_p(get("cash_and_cash_equivalents", y) + get("short_term_deposits", y)
                           - abs(get("borrowings", y)))
    if figure == "pension_deficit_per_share_p":
        # Accounts print the liability with either sign; the sign is not a grounding question.
        return per_share_p(abs(get("pension_deficit", y)))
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


def needs_shares(figure):
    return figure in ("fcf_per_share_p", "net_cash_per_share_p", "pension_deficit_per_share_p")


# ---------------------------------------------------------------- parsing

NUMBER = re.compile(r"\(?[-−–]?\d[\d,]*(?:\.\d+)?\)?")


def parse_number(s):
    """(value, decimals) of a number as printed: 1,234.5, (12.3), -4, −4."""
    s = s.strip().replace(",", "").replace("−", "-").replace("–", "-")
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    v = float(s)
    dec = len(s.split(".")[1]) if "." in s else 0
    return (-v if neg else v), dec


def first_number(cell):
    m = NUMBER.search(cell)
    if not m:
        return None
    token = m.group(0)
    if token.startswith("(") and not token.endswith(")"):
        token = token[1:]
    if token.endswith(")") and not token.startswith("("):
        token = token[:-1]
    return parse_number(token)


def parse_key_figures(answer):
    """{figure: float or None (n/a)} from the ```yaml key_figures``` block."""
    m = re.search(r"```yaml key_figures[ \t]*\n(.*?)```", answer, re.S)
    out = {}
    if not m:
        return out
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if k not in FIGURES:
            continue
        try:
            out[k] = float(v)
        except ValueError:
            out[k] = None
    return out


def norm_input(name):
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")


def norm_period(p):
    m = re.search(r"(?:19|20)\d\d", p)
    if m:
        return int(m.group(0))
    m = re.search(r"\bFY ?(\d\d)\b", p, re.I)
    return 2000 + int(m.group(1)) if m else None


def parse_ledger(text):
    """(year_y or None, rows, problems) from out/working.md.

    A row is `figure | input | value | source file | period`; a leading and
    trailing pipe (a Markdown table) and code fences are fine. The figure cell
    may name several figures, comma-separated.
    """
    year_y = None
    m = re.search(r"^\W*year_y\W*[:=]\s*\D*((?:19|20)\d\d)", text, re.I | re.M)
    if m:
        year_y = int(m.group(1))
    rows, problems = [], []
    for line in text.splitlines():
        if "|" not in line:
            continue
        cells = [c.strip().strip("`*") for c in line.strip().strip("|").split("|")]
        if len(cells) < 5 or re.fullmatch(r"[\s:-]*", "".join(cells)):
            continue
        figs = [f.strip() for f in re.split(r"[,;/]| and ", cells[0]) if f.strip()]
        if not any(f in FIGURES for f in figs):
            continue  # a header row or a note
        got = first_number(cells[2])
        if got is None and re.fullmatch(r"[-–—]|nil", cells[2].strip().strip("\"'"), re.I):
            got = (0.0, 1)  # a dash, as printed in a table, is zero (#123)
        if got is None:
            continue
        value, dec = got
        rows.append(dict(figures=[f for f in figs if f in FIGURES], input=norm_input(cells[1]),
                         raw_input=cells[1], value=value, dec=dec, source=cells[3],
                         period=norm_period(cells[4]), raw_period=cells[4]))
    return year_y, rows, problems


def shares_in_issue(task):
    m = re.search(r"([\d,]{4,})\s+(?:ordinary\s+)?shares in issue", task)
    return int(m.group(1).replace(",", "")) if m else None


# ---------------------------------------------------------------- passages

LINE_PREFIX = re.compile(r"^\s*\d+(\t|→)|^[^\s:|]+\.md:\d+[:-]")
DOC_IN_COMMAND = re.compile(r"documents/([^\s/'\"*?]+\.md)")
OWN_FILES = re.compile(r"answer\.md|working\.md")


def passages_from_tool_results(results):
    """results: iterable of (tool name, tool input dict, text).

    Read results are attributed to their file; grep-style lines `file.md:12:...`
    are attributed per line; a Bash result whose command names exactly one
    document is attributed to it; anything else has source None. Results of
    tools that touched the agent's own answer.md or working.md are skipped.
    """
    out = []
    for name, tinput, text in results:
        if not text:
            continue
        tinput = tinput if isinstance(tinput, dict) else {}
        if name == "Read":
            path = str(tinput.get("file_path") or "")
            if OWN_FILES.search(path):
                continue
            if path:
                doc = path.rsplit("/", 1)[-1]
                out.append((doc, "\n".join(LINE_PREFIX.sub("", l) for l in text.splitlines())))
                continue
        command = str(tinput.get("command") or "")
        if OWN_FILES.search(command):
            continue
        docs = set(DOC_IN_COMMAND.findall(command))
        default = docs.pop() if len(docs) == 1 else None
        by_doc = {}
        for l in text.splitlines():
            g = re.match(r"^(?:.*/)?([^/\s:]+\.md):\d+[:-](.*)$", l)
            if g:
                by_doc.setdefault(g.group(1), []).append(g.group(2))
            else:
                by_doc.setdefault(default, []).append(LINE_PREFIX.sub("", l))
        out.extend((d, "\n".join(ls)) for d, ls in by_doc.items())
    return out


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


class Index:
    """Every number in the passages, by its integer part."""

    def __init__(self, passages):
        self.by_int = {}
        for doc, text in passages:
            lines = text.split("\n")
            for i, line in enumerate(lines):
                for m in NUMBER.finditer(line):
                    try:
                        v, _ = parse_number(m.group(0))
                    except ValueError:
                        continue
                    self.by_int.setdefault(int(abs(v)), []).append((abs(v), doc, lines, i, m.start()))
                if line.lstrip().startswith("|"):
                    for m in re.finditer(r"\|\s*[-–]\s*(?=\|)", line):
                        self.by_int.setdefault(0, []).append((0.0, doc, lines, i, m.start() + 1))

    def occurrences(self, value, dec):
        """Yield (doc, context) for every occurrence of value at its stated precision."""
        tol = 0.5 * 10 ** (-dec) + 1e-9
        a = abs(value)
        seen = set()
        for b in {int(a - tol), int(a), int(a + tol)}:
            for v, doc, lines, i, pos in self.by_int.get(b, ()):
                if abs(v - a) <= tol and (id(lines), i, pos) not in seen:
                    seen.add((id(lines), i, pos))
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
        ctx.update(table=True, label=cells[0] if cells else "",
                   col_header=(header[col] if header and 0 <= col < len(header) else ""),
                   first_header=(header[0] if header else ""), heading=heading)
    return ctx


def _period_ok(ctx, doc, period):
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
    for _doc, text in passages:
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


PLAIN = {
    "purchase_of_ppe": "purchase of property, plant and equipment",
    "basic_eps_p": "basic earnings per share",
    "interim_dividend_p": "interim dividend per share",
    "final_dividend_p": "final dividend per share",
    "pension_deficit": "net pension liability",
}

YEAR_END = re.compile(r"31 December|year[- ]end|balance sheet date", re.I)


def context_ok(ctx, doc, inp, period, segments=()):
    """(ok, reason): does this occurrence name the line item, for the group, in
    the stated period, unqualified?"""
    pattern, kind = INPUTS[inp]
    words = PLAIN.get(inp, inp.replace("_", " "))
    if ctx.get("table"):
        label, hdr = ctx["label"], ctx["col_header"]
        names_metric = re.search(pattern, label, re.I) or (
            re.search(pattern, hdr, re.I) and re.fullmatch(r"\W*(group|total)?\W*", label, re.I))
        text = " ".join([label, hdr, ctx.get("first_header", ""), ctx.get("heading", "")])
        subject = label
    else:
        names_metric = re.search(pattern, ctx["line"], re.I)
        text = subject = ctx["line"]
    if names_metric and inp in EXCLUDE:
        where = ctx["label"] if ctx.get("table") and re.search(pattern, ctx["label"], re.I) else ctx["line"]
        hit = re.search(EXCLUDE[inp], where, re.I)
        if hit:
            return False, "the passage is about '%s', not the %s" % (hit.group(0), words)
    if not names_metric:
        return False, "the passage with this number is not the %s line" % words
    bad = [m.group(0) for m in DISQUALIFY.finditer(re.sub(pattern, " ", text, flags=re.I))]
    if doc and "interim" in doc and "interim" not in pattern:
        bad.append("interim report")
    if bad:
        return False, "the passage says '%s'" % bad[0]
    seg_words = {w for n in segments for w in re.findall(r"[A-Za-z]{4,}", n)}
    hit = [w for w in sorted(seg_words) if re.search(r"\b%s\b" % re.escape(w), subject)]
    if hit:
        return False, "the passage is about a segment ('%s'), not the group" % hit[0]
    if kind == "stock" and not ctx.get("table"):
        yearend_doc = re.match(r"%d_(1a|1b|3|5)_" % period, doc or "")
        if not (yearend_doc or YEAR_END.search(ctx["line"])):
            return False, "the passage does not give the %d year-end balance" % period
    if not _period_ok(ctx, doc, period):
        return False, "the passage with this number is not for %d" % period
    return True, ""


# ---------------------------------------------------------------- the check

def _fmt(v, dec=None):
    if dec is not None:
        return ("%%.%df" % dec) % v
    return ("%.2f" % v).rstrip("0").rstrip(".") if v == v else "nothing"


def check(answer_text, ledger_text, passages, shares):
    """Failure lines for the block message ([] = allow)."""
    figures = parse_key_figures(answer_text)
    stated = {k: v for k, v in figures.items() if v is not None}
    if not stated:
        return []
    year_y, rows, problems = parse_ledger(ledger_text)
    out = list(problems)
    if year_y is None:
        return out + ["out/working.md: the first line must be `year_y: <year>` (the latest audited "
                      "financial year, e.g. year_y: 2019)"]
    unknown = sorted({r["raw_input"] for r in rows if r["input"] not in INPUTS})
    for name in unknown[:5]:
        out.append("input '%s' is not one of the input names in the template" % name)
    for r in rows:
        if r["period"] is None and r["input"] in INPUTS:
            out.append("%s · %s: period '%s' is not a year" % (", ".join(r["figures"]), r["input"], r["raw_period"]))

    index = Index(passages)
    segs = segment_names(passages)
    checked = {}  # (input, period, value, dec) -> reason or ""

    def ground(r):
        key = (r["input"], r["period"], r["value"], r["dec"])
        if key not in checked:
            occ = list(index.occurrences(r["value"], r["dec"]))
            if not occ:
                checked[key] = ("not found in any document you opened (if it is a sum, give each part "
                                "on its own line)")
            else:
                reasons = []
                for doc, ctx in occ:
                    ok, why = context_ok(ctx, doc, r["input"], r["period"], segs)
                    if ok:
                        reasons = None
                        break
                    reasons.append(why)
                checked[key] = "" if reasons is None else max(sorted(set(reasons)), key=reasons.count)
        return checked[key]

    reported = set()
    for fig in FIGURES:
        if fig not in stated:
            continue
        val = stated[fig]
        lines = [r for r in rows if fig in r["figures"] and r["input"] in INPUTS and r["period"] is not None]
        have = {(r["input"], r["period"]) for r in lines}
        missing = []
        for inp, p in required(fig, year_y):
            if inp.startswith("@"):
                if inp[1:] not in stated:
                    missing.append("%s (given as n/a)" % inp[1:])
                continue
            if inp.endswith("?") or (inp, p) in have:
                continue
            missing.append("%s %d" % (inp, p))
        if missing:
            more = len(missing) - 6
            out.append("%s: no line for %s%s" % (fig, ", ".join(missing[:6]),
                                                 " and %d more" % more if more > 0 else ""))
        else:
            def get(inp, p):
                return sum(r["value"] for r in lines if r["input"] == inp and r["period"] == p)
            try:
                calc = compute(fig, get, year_y, stated, shares) if not needs_shares(fig) or shares \
                    else None
            except (ZeroDivisionError, ValueError, OverflowError, TypeError):
                calc = float("nan")
            target = abs(val) if fig == "pension_deficit_per_share_p" else val
            if calc is not None and not abs(calc - target) <= max(0.05, 0.005 * abs(val)) + 1e-6:
                out.append("%s: your inputs give %s, not the %s in your answer" % (fig, _fmt(calc), _fmt(val)))
        for r in lines:
            reason = ground(r)
            key = (r["input"], r["period"], r["value"], r["dec"])
            if reason and key not in reported:
                reported.add(key)
                figs = [f for f in r["figures"] if f in stated] or [fig]
                out.append("%s · %s %d = %s: %s" % (", ".join(figs), r["input"], r["period"],
                                                    _fmt(r["value"], r["dec"]), reason))
    return out


# ---------------------------------------------------------------- messages

def block_a(stated):
    lines = []
    for fig in FIGURES:
        if fig not in stated:
            continue
        if fig == "fcf_per_share_p":
            lines.append("fcf_per_share_p: no lines of its own; it uses fcf_m")
            continue
        if fig == "cash_conversion_pct":
            lines.append("cash_conversion_pct: uses fcf_m, plus")
        twelve = "_12y_" in fig
        done = set()
        for inp, p in required(fig, 2000):
            name = inp.rstrip("?")
            if inp.startswith("@") or name in done and twelve:
                continue
            done.add(name)
            period = "Y-11, ..., Y (one line per year)" if twelve else ("Y" if p == 2000 else "Y-%d" % (2000 - p))
            lines.append("%s | %s | | | %s%s" % (fig, name, period, "   (if any)" if inp.endswith("?") else ""))
    return (
        REASON_PREFIX + " your answer gives key figures, so before you stop, write out/working.md "
        "showing where each input comes from. First line: `year_y: <year>`. Then one line per input:\n"
        "  figure | input | value | source file | period\n"
        "Use exactly the input names below. value is the number as printed in the document; period is "
        "the financial year (e.g. 2019). If the documents do not give an input, change that figure to n/a "
        "in out/answer.md and leave out its lines. Do not use n/a to avoid this check when the documents "
        "do give the input. A line that serves several figures may name them all in the figure column, "
        "comma-separated (e.g. `fcf_m, fcf_cum_12y_m`). If an input is the sum of several lines in the "
        "accounts (e.g. bank loans and lease liabilities for borrowings), give each on its own line under the "
        "same input name.\n\n" + "\n".join(lines) + "\n"
    )


def block_b(failures):
    shown = failures[:MAX_LINES]
    more = len(failures) - len(shown)
    body = "\n".join("- " + f for f in shown)
    if more > 0:
        body += "\n- and %d more" % more
    return (
        REASON_PREFIX + " these inputs could not be traced to a document you read, on the right line "
        "item and year:\n" + body + "\n"
        "Check each one against the documents. Fix out/working.md, and correct the figure in "
        "out/answer.md if it was wrong. If the documents do not give an input, the figure is n/a.\n"
    )


# ---------------------------------------------------------------- transcript

def entries(path):
    """Yield each JSON object in a session .jsonl file, skipping bad lines."""
    try:
        f = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return
    with f:
        for line in f:
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict):
                yield entry


def block_text(block):
    if isinstance(block, str):
        return block
    if isinstance(block, dict) and isinstance(block.get("text"), str):
        return block["text"]
    return ""


def tool_results(path):
    """Yield (tool name, tool input, text) for every tool result in a session .jsonl file."""
    uses = {}
    for entry in entries(path):
        content = (entry.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        if entry.get("type") == "assistant":
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    uses[block.get("id")] = (block.get("name"), block.get("input"))
            continue
        if entry.get("type") != "user":
            continue
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_result":
                continue
            name, tinput = uses.get(block.get("tool_use_id"), (None, None))
            result = block.get("content")
            if isinstance(result, list):
                yield name, tinput, "\n".join(block_text(part) for part in result)
            elif isinstance(result, str):
                yield name, tinput, result


def earlier_blocks(transcript_path):
    """Count this hook's earlier block messages fed back into the transcript."""
    count = 0
    for entry in entries(transcript_path):
        if entry.get("type") != "user":
            continue
        content = (entry.get("message") or {}).get("content")
        if isinstance(content, list):
            if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                continue
            text = "\n".join(block_text(b) for b in content)
        elif isinstance(content, str):
            text = content
        else:
            continue
        if REASON_PREFIX in text:
            count += 1
    return count


def session_dir(transcript_path):
    return transcript_path[: -len(".jsonl")] if transcript_path.endswith(".jsonl") else transcript_path


def collect_passages(transcript_path):
    results = []
    files = [transcript_path]
    for root, _dirs, names in os.walk(os.path.join(session_dir(transcript_path), "subagents")):
        files.extend(os.path.join(root, n) for n in sorted(names) if n.endswith(".jsonl"))
    for path in files:
        results.extend(tool_results(path))
    passages = passages_from_tool_results(results)
    # Large Bash outputs are persisted beside the transcript, with only a preview in it.
    stored = os.path.join(session_dir(transcript_path), "tool-results")
    if os.path.isdir(stored) and not os.path.islink(stored):
        for name in sorted(os.listdir(stored)):
            path = os.path.join(stored, name)
            if os.path.isfile(path) and not os.path.islink(path):
                with open(path, encoding="utf-8", errors="replace") as f:
                    passages.extend(passages_from_tool_results([("Bash", {}, f.read())]))
    return passages


# ---------------------------------------------------------------- export

def read_export_file(project_dir, *parts):
    """Text of a regular file in the export, or None. Never follows a symlink."""
    path = project_dir
    for part in parts:
        path = os.path.join(path, part)
        if os.path.islink(path):
            # The hook runs outside the sandbox: never follow a link out of the export.
            raise ValueError("symlink in the export: " + path)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def log(action, items):
    path = os.environ.get("RIG_ADDITION_LOG")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps({"event": "Stop", "hook": "grounding", "action": action, "items": items}) + "\n")


def decide():
    event = json.load(sys.stdin)
    transcript_path = event["transcript_path"]
    if not os.path.isfile(transcript_path):
        # Without the transcript the block count cannot be kept, so never block.
        raise FileNotFoundError("transcript not found: " + transcript_path)
    project_dir = os.environ["CLAUDE_PROJECT_DIR"]

    answer = read_export_file(project_dir, "out", "answer.md")
    stated = {k: v for k, v in parse_key_figures(answer or "").items() if v is not None}
    if not stated:
        log("allow", [])
        return
    ledger = read_export_file(project_dir, "out", "working.md")
    task = read_export_file(project_dir, "TASK.md") or ""
    shares = shares_in_issue(task)
    if ledger is None:
        failures, reason = ["no out/working.md"], block_a(stated)
    else:
        failures = check(answer, ledger, collect_passages(transcript_path), shares)
        reason = block_b(failures) if failures else None
    if reason and earlier_blocks(transcript_path) < MAX_BLOCKS:
        log("block", failures)
        print(json.dumps({"decision": "block", "reason": reason}))
    else:
        log("allow", failures)


def main():
    try:
        decide()
    except Exception as exc:
        # Fail open: a non-zero exit other than 2 is a non-blocking error, so
        # the stop goes ahead and the failure is visible in the rig log.
        print("grounding: %s: %s" % (type(exc).__name__, exc), file=sys.stderr)
        try:
            log("error", [])
        except OSError:
            pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
