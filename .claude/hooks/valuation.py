"""Valuation and working-ledger gate hook (Experiment 007).

Subcommands:
    valuation.py guide   SessionStart: concise guidance on out/working.md and valuation.py
    valuation.py gate    PreToolUse on Write|Edit|NotebookEdit targeting out/answer.md
                         (also called in-process via check_gate(event) by answer_gate.py)

Deterministic and standard library only. Reuses Exp 003's provenance matching
rules (exact printed precision, line-item label, period, disqualified qualifier
and segment exclusion) and recomputes .claude/tools/valuation.py in-process so
out/valuation.md cannot be stale or hand-edited.

Bounded denials: at most MAX_GATE_DENIALS (3) denials per run (counted from
RIG_ADDITION_LOG and the main session transcript, skipping compaction
summaries). Fails open on unexpected exceptions (stderr, error log line,
exit 1 in standalone mode).

Log hook names: ``valuation_gate`` and ``valuation_hint``.
"""

import importlib.util
import json
import os
import re
import sys

GATE_PREFIX = "Valuation gate:"
GATE_HOOK = "valuation_gate"
HINT_HOOK = "valuation_hint"
MAX_GATE_DENIALS = 3
MAX_LINES = 15

TOOLS = ("Write", "Edit", "NotebookEdit")

# Only modelling assumptions may use `assumed` as their source; reported
# financial-statement inputs must be grounded in a read file under documents/
# or explicitly recorded as `n/a` when omitted from the dossier.
ASSUMABLE_INPUTS = frozenset({
    "operating_cash_needed",
    "maintenance_capex",
    "working_capital_maintenance",
})

# (line-item regex, flow|stock) for provenance matching.
INPUT_PATTERNS = {
    "operating_profit": (r"operating profit|operating income|\bebit\b|profit from operations", "flow"),
    "depreciation_and_amortization": (r"depreciation|amortis[ae]tion|amortiz[ae]tion|d&a", "flow"),
    "purchase_of_ppe": (
        r"purchase of property|capital expenditure|capex|additions to property|"
        r"property, plant and equipment|payments for property|acquisition of property",
        "flow",
    ),
    "purchase_of_intangibles": (
        r"purchase of intangibles?|additions to intangibles?|capitalised development|software additions",
        "flow",
    ),
    "maintenance_capex": (
        r"maintenance capex|maintenance capital|sustaining capex|replacement capex|"
        r"stay[- ]in[- ]business|maintain (?:existing |current )?(?:capacity|fleet|operations|asset)",
        "flow",
    ),
    "working_capital_maintenance": (r"working capital|change in working capital", "flow"),
    "other_non_cash_charges": (r"non[- ]cash|impairment|share[- ]based|stock[- ]based|provision", "flow"),
    "net_cash_from_operating_activities": (
        r"net cash (?:from|generated from|provided by) operating activities|"
        r"cash (?:generated from|flow from) operations|operating cash flow",
        "flow",
    ),
    "profit_for_the_year": (
        r"profit(?:/\(loss\))? for the (?:year|period)|net income|net profit|profit attributable",
        "flow",
    ),
    "tax_charge": (
        r"tax(?:ation)?(?: charge| expense)?\W*$|total tax (?:charge|expense)|"
        r"income tax(?: expense| charge)?|^\W*taxation",
        "flow",
    ),
    "profit_before_tax": (
        r"profit(?:/\(loss\))? before tax|earnings before tax|income before (?:income )?tax",
        "flow",
    ),
    "revenue": (r"\brevenue\b|\bturnover\b|\bnet sales\b|\btotal sales\b", "flow"),
    "current_assets_ex_cash": (
        r"current assets|trade and other receivables|trade receivables|inventor(?:y|ies)|"
        r"prepayments|contract assets",
        "stock",
    ),
    "current_liabilities_ex_debt": (
        r"current liabilities|trade and other payables|trade payables|accruals|"
        r"deferred revenue|contract liabilities|provisions|current tax liabilities",
        "stock",
    ),
    "net_fixed_assets": (
        r"property, plant and equipment|net fixed assets|tangible (?:fixed )?assets|right[- ]of[- ]use assets",
        "stock",
    ),
    "goodwill_and_acquired_intangibles": (r"\bgoodwill\b|acquired intangibles?|intangible assets", "stock"),
    "cash_and_short_term_deposits": (
        r"cash and cash equivalents|short[- ]term deposits|cash and bank|"
        r"cash and short[- ]term|marketable securities",
        "stock",
    ),
    "total_debt_and_leases": (
        r"borrowings|bank loans?|overdraft|loan notes|lease liabilit|bonds|"
        r"senior notes|total debt|long[- ]term debt|short[- ]term debt|\bdebt\b",
        "stock",
    ),
    "preferred_and_minority": (
        r"preferred (?:stock|shares|equity)|preference shares|non[- ]controlling interest|minority interest",
        "stock",
    ),
    "pension_deficit": (r"retirement benefit|defined benefit|pension (?:deficit|liabilit|obligation)", "stock"),
    "invested_capital": (r"invested capital|capital employed|total equity|net assets", "stock"),
    "risk_free_rate_pct": (
        r"risk[- ]free|gilt|treasury|sovereign|government bond|10[- ]year yield|long[- ]term bond",
        "flow",
    ),
}

# Nearby phrases that indicate a different accounting line than the target input.
EXCLUDE = {
    "tax_charge": r"before tax|after tax|tax paid|deferred tax|tax rate|tax at|tax on|receivable|payable",
    "pension_deficit": r"remeasurement|cost|interest|contribution|actuarial|service|income",
    "operating_profit": r"service cost|margin|before working capital",
    "depreciation_and_amortization": r"accumulated|useful life",
    "purchase_of_ppe": r"proceeds|disposal|depreciation|net book|carrying",
    "purchase_of_intangibles": r"amortis[ae]tion|amortiz[ae]tion|goodwill|impairment",
    "net_cash_from_operating_activities": r"discontinued|before working capital",
    "profit_for_the_year": r"before tax|operating|gross|discontinued",
    "revenue": r"growth|margin|deferred|unearned|cost of",
    "current_assets_ex_cash": r"non[- ]current|cash and cash|short[- ]term deposits",
    "current_liabilities_ex_debt": r"non[- ]current|borrowings|bank loans|lease liabilit|overdraft",
    "net_fixed_assets": r"purchase of|additions|depreciation|disposal|proceeds|commitments",
    "goodwill_and_acquired_intangibles": r"impairment|amortis[ae]tion|amortiz[ae]tion|purchase of|additions|excluding goodwill",
    "cash_and_short_term_deposits": r"at 1 january|beginning|net (?:increase|decrease)|generated|from operating",
    "total_debt_and_leases": r"interest on|drawdown|repayment|facilit|net debt|covenant",
    "preferred_and_minority": r"dividend",
    "invested_capital": r"return on|at 1 january",
}

# Qualifiers that disqualify a number as the group's reported annual figure.
DISQUALIFY = re.compile(
    r"underlying|adjusted|before exceptional|pre[- ]exceptional|excluding exceptional|"
    r"non[- ]gaap|pro[- ]forma|"
    r"\bpeers?\b|comparable compan|sector median|industry (?:median|average)|"
    r"\binterim\b|half[- ]year|six months|\bH1\b|30 June",
    re.I,
)

YEAR_END = re.compile(r"31 December|year[- ]end|balance sheet date|as at", re.I)
LINE_PREFIX = re.compile(r"^[ \t]*\d+(?:\t|→)", re.M)
GREP_LINE_PREFIX = re.compile(r"^\s*\d+(?:\t|→)|^[^\s:|]+\.md:\d+[:-]")
DOC_IN_COMMAND = re.compile(r"documents/([^\s/'\"*?]+\.md)")
OWN_OUT_RE = re.compile(r"(?:^|[/\s\"'])out/|(?:answer|working|valuation|postmortem|responses|paymap|paychecks)\.md", re.I)
NUMBER_RE = re.compile(r"\(?[-−–]?\d[\d,]*(?:\.\d+)?\)?")
SUMMARY_SHA_RE = re.compile(r"(?m)^ledger_sha256:\s*([0-9a-f]{64})\s*$")

HINT_TEXT = (
    "Valuation workflow (deterministic calculator): Before writing out/answer.md, record the "
    "financial inputs with exact document provenance in out/working.md and run:\n"
    "  python3 \"$CLAUDE_PROJECT_DIR/.claude/tools/valuation.py\" compute\n"
    "which computes Greenblatt, Spitznagel, and Buffett metrics and writes out/valuation.md.\n"
    "Format of out/working.md:\n"
    "  year_y: <YYYY>\n"
    "  risk_free_rate_pct: <value or n/a> | <source_file or assumed> | <period or n/a>\n"
    "  wacc_pct: <value or n/a> | assumed | n/a\n"
    "  maintenance_capex_basis: <stated|d_and_a|d_and_a_or_stated|unestimated> | <source_file or assumed> | <period or n/a>\n"
    "  # metric_group | input | value | source_file | period\n"
    "  core | operating_profit | ... | <file in documents/> | <YYYY>\n"
    "  core | depreciation_and_amortization | ... | ... | <YYYY>\n"
    "  core | purchase_of_ppe | ... | ... | <YYYY>\n"
    "  core | maintenance_capex | ... | ... | <YYYY>\n"
    "  core | net_cash_from_operating_activities | ... | ... | <YYYY>\n"
    "  core | profit_for_the_year | ... | ... | <YYYY>\n"
    "  core | tax_charge | ... | ... | <YYYY>\n"
    "  core | profit_before_tax | ... | ... | <YYYY>\n"
    "  balance | current_assets_ex_cash | ... | ... | <YYYY>\n"
    "  balance | current_liabilities_ex_debt | ... | ... | <YYYY>\n"
    "  balance | net_fixed_assets | ... | ... | <YYYY>\n"
    "  balance | goodwill_and_acquired_intangibles | ... | ... | <YYYY>\n"
    "  balance | cash_and_short_term_deposits | ... | ... | <YYYY>\n"
    "  balance | operating_cash_needed | ... | assumed | n/a\n"
    "  balance | total_debt_and_leases | ... | ... | <YYYY>\n"
    "  balance | preferred_and_minority | ... | ... | <YYYY>\n"
    "  balance | pension_deficit | ... | ... | <YYYY>\n"
    "  history | operating_profit | ... | ... | <prior YYYY>\n"
    "Record every reported number as printed in a document you read under documents/ (do not use "
    "adjusted, underlying, peer, segment, or interim figures). If the dossier omits an input, "
    "record `n/a` explicitly (`... | n/a | n/a | n/a`) so the calculator propagates `n/a` rather "
    "than inventing a number. Carry the verified figures from out/valuation.md into your "
    "`yaml key_figures` block and valuation section of out/answer.md."
)

CARRY_CONTEXT = (
    "out/working.md and out/valuation.md are verified. Copy the verified numbers from "
    "out/valuation.md into the `yaml key_figures` block and valuation section of out/answer.md, "
    "keeping `n/a` for any figure the calculator left as `n/a`, and address every automated flag "
    "reported in out/valuation.md."
)


# ---------------------------------------------------------------- logging


def log(hook, event, action, items=None, **extra):
    """Append one JSON line to RIG_ADDITION_LOG if set."""
    path = os.environ.get("RIG_ADDITION_LOG")
    if not path:
        return
    line = {"event": event, "hook": hook, "action": action, "items": list(items or [])}
    line.update(extra)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(line) + "\n")


def log_or_warn(hook, event, action, items=None, **extra):
    """Log without raising so logging failures never alter hook decisions."""
    try:
        log(hook, event, action, items, **extra)
    except OSError as exc:
        print("valuation: cannot write the addition log: %s" % exc, file=sys.stderr)


def log_lines(hook):
    path = os.environ.get("RIG_ADDITION_LOG")
    out = []
    if not path:
        return out
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return out
    with fh:
        for line in fh:
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict) and obj.get("hook") == hook:
                out.append(obj)
    return out


# ---------------------------------------------------------------- tool loading


def load_valuation_tool(project_dir):
    """Load .claude/tools/valuation.py without modifying sys.path."""
    path = os.path.join(project_dir, ".claude", "tools", "valuation.py")
    if os.path.islink(path) or not os.path.isfile(path):
        raise FileNotFoundError("valuation tool not found: " + path)
    spec = importlib.util.spec_from_file_location("_valuation_tool_runtime", path)
    if spec is None or spec.loader is None:
        raise ImportError("cannot load valuation tool: " + path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- file helpers


def read_export_file(project_dir, *parts):
    """Read a regular file inside project_dir; never follow symlinks."""
    path = project_dir
    for part in parts:
        path = os.path.join(path, part)
        if os.path.islink(path):
            raise ValueError("symlink in the export: " + path)
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def list_documents(project_dir):
    """Set of regular file names under project_dir/documents/."""
    docs_dir = os.path.join(project_dir, "documents")
    if os.path.islink(docs_dir) or not os.path.isdir(docs_dir):
        return set()
    out = set()
    for name in os.listdir(docs_dir):
        full = os.path.join(docs_dir, name)
        if not os.path.islink(full) and os.path.isfile(full):
            out.add(name)
    return out


def resolve_path(project_dir, cwd, file_path):
    if not isinstance(file_path, str) or not file_path:
        return None
    base = cwd if isinstance(cwd, str) and cwd else project_dir
    return os.path.realpath(os.path.join(base, file_path))


def is_answer_write(event, project_dir):
    if event.get("tool_name") not in TOOLS:
        return False
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        return False
    names = [tool_input.get("file_path"), tool_input.get("notebook_path")]
    if event.get("tool_name") == "NotebookEdit":
        names.reverse()
    target = resolve_path(project_dir, event.get("cwd"), names[0] or names[1])
    if target is None:
        return False
    protected = os.path.join(os.path.realpath(project_dir), "out", "answer.md")
    return target.casefold() == protected.casefold()


# ---------------------------------------------------------------- transcript & denial counts


def entries(path):
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return
    with fh:
        for line in fh:
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict):
                yield obj


def block_text(block):
    if isinstance(block, str):
        return block
    if isinstance(block, dict) and isinstance(block.get("text"), str):
        return block["text"]
    return ""


def content_text(content):
    if isinstance(content, list):
        return "\n".join(block_text(part) for part in content)
    if isinstance(content, str):
        return content
    return ""


def earlier_denials(transcript_path):
    """Count earlier non-subagent denials from addition log and main transcript."""
    from_log = sum(
        1 for entry in log_lines(GATE_HOOK)
        if entry.get("action") == "deny" and entry.get("kind") != "subagent"
    )
    from_transcript = 0
    if transcript_path and os.path.isfile(transcript_path):
        for entry in entries(transcript_path):
            if entry.get("type") != "user":
                continue
            if entry.get("isCompactSummary") or entry.get("isVisibleInTranscriptOnly"):
                continue
            content = (entry.get("message") or {}).get("content")
            if isinstance(content, list):
                if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                    # PreToolUse deny feedback lands inside tool_result error blocks too.
                    for b in content:
                        if (isinstance(b, dict) and b.get("type") == "tool_result"
                                and b.get("is_error") and GATE_PREFIX in content_text(b.get("content"))):
                            from_transcript += 1
                    continue
                text = content_text(content)
            elif isinstance(content, str):
                text = content
            else:
                continue
            if GATE_PREFIX in text:
                from_transcript += 1
    return max(from_log, from_transcript)


def session_dir(transcript_path):
    return transcript_path[: -len(".jsonl")] if transcript_path.endswith(".jsonl") else transcript_path


def main_tool_results(transcript_path):
    """Yield (tool_name, tool_input, result_text) for answered non-error calls in main transcript."""
    uses = {}
    for entry in entries(transcript_path):
        content = (entry.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        kind = entry.get("type")
        for block in content:
            if not isinstance(block, dict):
                continue
            if kind == "assistant" and block.get("type") == "tool_use":
                uses[block.get("id")] = (block.get("name"), block.get("input") or {})
            elif kind == "user" and block.get("type") == "tool_result":
                if block.get("is_error"):
                    continue
                name, tool_input = uses.get(block.get("tool_use_id"), (None, {}))
                text = content_text(block.get("content"))
                yield name, (tool_input if isinstance(tool_input, dict) else {}), text


def collect_passages(transcript_path, project_dir, docs):
    """Collect (doc_name, text, verified_via_read) passages from the main transcript.

    Only Read calls targeting files under ``<project_dir>/documents/`` and Bash
    calls that do not touch ``out/`` are included. Bash-derived passages are
    marked ``verified_via_read=False`` so matched lines are cross-checked
    against the real file under ``documents/`` on disk.
    """
    docs_root = os.path.realpath(os.path.join(project_dir, "documents"))
    passages = []

    def process(name, tinput, text):
        if not text:
            return
        if name == "Read":
            raw_path = str(tinput.get("file_path") or "")
            if not raw_path:
                return
            resolved = os.path.realpath(
                raw_path if os.path.isabs(raw_path) else os.path.join(project_dir, raw_path)
            )
            if os.path.dirname(resolved) != docs_root:
                return
            doc = os.path.basename(resolved)
            if doc not in docs:
                return
            cleaned = "\n".join(LINE_PREFIX.sub("", ln) for ln in text.splitlines())
            passages.append((doc, cleaned, True))
            return

        if name == "Bash":
            command = str(tinput.get("command") or "")
            if OWN_OUT_RE.search(command):
                return
            found_docs = {d for d in DOC_IN_COMMAND.findall(command) if d in docs}
            default = next(iter(found_docs)) if len(found_docs) == 1 else None
            by_doc = {}
            for ln in text.splitlines():
                gm = re.match(r"^(?:.*/)?([^/\s:]+\.md):\d+[:-](.*)$", ln)
                if gm and gm.group(1) in docs:
                    by_doc.setdefault(gm.group(1), []).append(gm.group(2))
                elif default is not None:
                    by_doc.setdefault(default, []).append(GREP_LINE_PREFIX.sub("", ln))
            for doc, lines in by_doc.items():
                passages.append((doc, "\n".join(lines), False))

    for name, tinput, text in main_tool_results(transcript_path):
        process(name, tinput, text)

    # Large Bash outputs persisted beside the transcript under tool-results/.
    stored = os.path.join(session_dir(transcript_path), "tool-results")
    if os.path.isdir(stored) and not os.path.islink(stored):
        for fname in sorted(os.listdir(stored)):
            fpath = os.path.join(stored, fname)
            if os.path.isfile(fpath) and not os.path.islink(fpath):
                with open(fpath, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
                by_doc = {}
                for ln in text.splitlines():
                    gm = re.match(r"^(?:.*/)?([^/\s:]+\.md):\d+[:-](.*)$", ln)
                    if gm and gm.group(1) in docs:
                        by_doc.setdefault(gm.group(1), []).append(gm.group(2))
                for doc, lines in by_doc.items():
                    passages.append((doc, "\n".join(lines), False))

    return passages


# ---------------------------------------------------------------- grounding engine


def _parse_num(token):
    s = token.strip().replace(",", "").replace("−", "-").replace("–", "-")
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    v = float(s)
    return -v if neg else v


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _context(lines, idx, pos):
    line = lines[idx]
    ctx = {"line": line.strip(), "table": False}
    if line.lstrip().startswith("|"):
        cells = _cells(line)
        col = line[:pos].count("|") - 1
        header = None
        j = idx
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
        ctx.update(
            table=True,
            label=cells[0] if cells else "",
            col_header=(header[col] if header and 0 <= col < len(header) else ""),
            first_header=(header[0] if header else ""),
            heading=heading,
        )
    return ctx


class PassageIndex:
    """Index of every numeric occurrence in main-session document passages."""

    def __init__(self, passages, project_dir):
        self.by_doc_int = {}
        self.project_dir = project_dir
        self._disk_cache = {}
        for doc, text, via_read in passages:
            lines = text.split("\n")
            for idx, line in enumerate(lines):
                for m in NUMBER_RE.finditer(line):
                    try:
                        val = _parse_num(m.group(0))
                    except ValueError:
                        continue
                    key = (doc, int(abs(val)))
                    self.by_doc_int.setdefault(key, []).append((abs(val), lines, idx, m.start(), via_read))
                if line.lstrip().startswith("|"):
                    for m in re.finditer(r"\|\s*[-–—]\s*(?=\|)", line):
                        key = (doc, 0)
                        self.by_doc_int.setdefault(key, []).append((0.0, lines, idx, m.start() + 1, via_read))

    def _line_in_disk_doc(self, doc, line_text):
        if doc not in self._disk_cache:
            content = read_export_file(self.project_dir, "documents", doc) or ""
            self._disk_cache[doc] = re.sub(r"\s+", " ", content)
        needle = re.sub(r"\s+", " ", line_text).strip()
        return bool(needle) and needle in self._disk_cache[doc]

    def occurrences(self, doc, value, dec):
        tol = 0.5 * (10 ** (-dec)) + 1e-9
        a = abs(value)
        seen = set()
        for bucket in {int(a - tol), int(a), int(a + tol)}:
            for v, lines, idx, pos, via_read in self.by_doc_int.get((doc, bucket), ()):
                if abs(v - a) <= tol and (id(lines), idx, pos) not in seen:
                    seen.add((id(lines), idx, pos))
                    ctx = _context(lines, idx, pos)
                    if not via_read and not self._line_in_disk_doc(doc, ctx["line"]):
                        continue
                    yield ctx


def segment_names(passages):
    """Row labels of any table under a Segment heading."""
    names = set()
    for _doc, text, _via_read in passages:
        lines = text.split("\n")
        for i, line in enumerate(lines):
            if re.match(r"^#+ .*segment", line, re.I):
                for row in lines[i + 1 : i + 20]:
                    if row.lstrip().startswith("|") and not re.match(r"^\s*\|[\s:|-]+\|\s*$", row):
                        lab = re.sub(r"\*", "", _cells(row)[0]).strip()
                        if (
                            lab
                            and not re.search(r"group|total|£m|\$m|€m|margin|^$", lab, re.I)
                            and not any(re.search(pt, lab, re.I) for pt, _k in INPUT_PATTERNS.values())
                        ):
                            names.add(lab)
    return names


def _period_ok(ctx, doc, period):
    if period is None:
        return True
    years_hdr = [int(y) for y in re.findall(r"(?:19|20)\d\d", ctx.get("col_header", ""))]
    if ctx.get("table") and years_hdr:
        return period in years_hdr
    years = [int(y) for y in re.findall(r"(?:19|20)\d\d", ctx["line"])]
    if years:
        return period in years
    dy = re.match(r"((?:19|20)\d\d)_", doc or "")
    return bool(dy) and int(dy.group(1)) == period


def context_ok(ctx, doc, inp, period, segments=()):
    """Check whether one numeric occurrence matches ``inp`` for the group in ``period``."""
    pattern, kind = INPUT_PATTERNS[inp]
    plain = inp.replace("_", " ")
    if ctx.get("table"):
        label, hdr = ctx["label"], ctx["col_header"]
        names_metric = bool(re.search(pattern, label, re.I)) or (
            bool(re.search(pattern, hdr, re.I)) and bool(re.fullmatch(r"\W*(?:group|total)?\W*", label, re.I))
        )
        text = " ".join([label, hdr, ctx.get("first_header", ""), ctx.get("heading", "")])
        subject = label
    else:
        names_metric = bool(re.search(pattern, ctx["line"], re.I))
        text = subject = ctx["line"]

    if names_metric and inp in EXCLUDE:
        where = ctx["label"] if ctx.get("table") and re.search(pattern, ctx["label"], re.I) else ctx["line"]
        hit = re.search(EXCLUDE[inp], where, re.I)
        if hit:
            return False, "passage is about '%s', not %s" % (hit.group(0), plain)

    if not names_metric:
        return False, "passage with this number is not the %s line" % plain

    stripped_text = re.sub(pattern, " ", text, flags=re.I)
    bad = [m.group(0) for m in DISQUALIFY.finditer(stripped_text)]
    if doc and "interim" in doc.lower():
        bad.append("interim report")
    if bad:
        return False, "disqualified qualifier '%s'" % bad[0]

    seg_words = {w for n in segments for w in re.findall(r"[A-Za-z]{4,}", n)}
    seg_hit = [w for w in sorted(seg_words) if re.search(r"\b%s\b" % re.escape(w), subject)]
    if seg_hit:
        return False, "passage is about segment '%s', not the group" % seg_hit[0]

    if kind == "stock" and not ctx.get("table") and period is not None:
        yearend_doc = bool(re.match(r"%d_(?:1a|1b|3|5|annual)" % period, doc or "", re.I))
        if not (yearend_doc or YEAR_END.search(ctx["line"])):
            return False, "passage does not state the %d year-end balance" % period

    if not _period_ok(ctx, doc, period):
        return False, "passage is not for period %s" % period

    return True, ""


# ---------------------------------------------------------------- main validation


def validate_all(project_dir, transcript_path, tool):
    """Run all three valuation gate checks. Return ``(kind, failure_lines)``."""
    working_text = read_export_file(project_dir, "out", "working.md")
    if working_text is None:
        return "missing_working", [
            "out/working.md does not exist. Record the financial inputs with exact provenance in "
            "out/working.md and run `python3 \"$CLAUDE_PROJECT_DIR/.claude/tools/valuation.py\" compute`."
        ]

    headers, rows, problems = tool.parse_working(working_text)
    if problems:
        return "invalid_working", problems

    year_y = headers["year_y"]
    present_base = {
        r["input"] for r in rows
        if r["group"] in ("core", "balance") and (r["period"] == year_y or r["period"] is None)
    }
    missing_base = [inp for inp in tool.REQUIRED_BASE_INPUTS if inp not in present_base]
    if missing_base:
        return "missing_inputs", [
            "out/working.md is missing required base rows for year %d (record the printed value or "
            "explicit `n/a` if omitted): %s" % (year_y, ", ".join(missing_base))
        ]

    # Provenance / grounding checks against main-session document reads
    docs = list_documents(project_dir)
    passages = collect_passages(transcript_path, project_dir, docs)
    index = PassageIndex(passages, project_dir)
    segs = segment_names(passages)
    grounding_errors = []

    # Check non-assumed risk_free_rate_pct header if it cites a document.
    rf_meta = headers.get("risk_free_rate_meta")
    if rf_meta and not rf_meta["is_na"] and rf_meta["value"] is not None:
        rf_src = os.path.basename(rf_meta["source"]) if rf_meta["source"] else ""
        if rf_src and rf_src.lower() not in tool.ASSUMED_SOURCES:
            if rf_src not in docs:
                grounding_errors.append("risk_free_rate_pct: source '%s' is not a file in documents/" % rf_src)
            else:
                occ = list(index.occurrences(rf_src, rf_meta["value"], rf_meta["dec"]))
                if not occ:
                    grounding_errors.append(
                        "risk_free_rate_pct = %s: not found in your Read/Bash results of documents/%s"
                        % (rf_meta["value"], rf_src)
                    )
                else:
                    reasons = []
                    for ctx in occ:
                        ok, why = context_ok(ctx, rf_src, "risk_free_rate_pct", rf_meta["period"], segs)
                        if ok:
                            reasons = None
                            break
                        reasons.append(why)
                    if reasons is not None:
                        grounding_errors.append(
                            "risk_free_rate_pct = %s (%s): %s"
                            % (rf_meta["value"], rf_src, max(sorted(set(reasons)), key=reasons.count))
                        )

    seen_err = set()
    for r in rows:
        if r["is_na"]:
            continue
        inp = r["input"]
        if r["assumed"]:
            if inp not in ASSUMABLE_INPUTS:
                msg = (
                    "%s | %s: reported accounting line cannot use source '%s' — cite a file in "
                    "documents/ or record `n/a` if omitted" % (r["group"], inp, r["source"])
                )
                if msg not in seen_err:
                    seen_err.add(msg)
                    grounding_errors.append(msg)
            continue

        doc = os.path.basename(r["source"])
        if doc not in docs:
            msg = "%s | %s (%s): source '%s' is not a file in documents/" % (
                r["group"], inp, r["period"], r["source"]
            )
            if msg not in seen_err:
                seen_err.add(msg)
                grounding_errors.append(msg)
            continue

        if inp not in INPUT_PATTERNS:
            continue

        occ = list(index.occurrences(doc, r["value"], r["dec"]))
        if not occ:
            msg = (
                "%s | %s (%s) = %s: not found at stated precision in your Read/Bash results of documents/%s "
                "(if it is a sum of separate lines, list each line separately)"
                % (r["group"], inp, r["period"], r["value"], doc)
            )
            if msg not in seen_err:
                seen_err.add(msg)
                grounding_errors.append(msg)
            continue

        reasons = []
        for ctx in occ:
            ok, why = context_ok(ctx, doc, inp, r["period"], segs)
            if ok:
                reasons = None
                break
            reasons.append(why)
        if reasons is not None:
            best = max(sorted(set(reasons)), key=reasons.count)
            msg = "%s | %s (%s) = %s (%s): %s" % (r["group"], inp, r["period"], r["value"], doc, best)
            if msg not in seen_err:
                seen_err.add(msg)
                grounding_errors.append(msg)

    if grounding_errors:
        return "ungrounded", grounding_errors

    # In-process tamper-proof recalculation and out/valuation.md verification
    task_text = read_export_file(project_dir, "TASK.md")
    if task_text is None:
        return "missing_task", ["TASK.md not found in project root"]

    try:
        result = tool.compute_valuation(working_text, task_text)
        expected_report = tool.render_report(result)
    except Exception as exc:
        return "compute_error", ["valuation.py failed on out/working.md: %s" % exc]

    valuation_text = read_export_file(project_dir, "out", "valuation.md")
    if valuation_text is None:
        return "missing_valuation", [
            "out/valuation.md does not exist. Run "
            "`python3 \"$CLAUDE_PROJECT_DIR/.claude/tools/valuation.py\" compute` before writing out/answer.md."
        ]

    m_sha = SUMMARY_SHA_RE.search(valuation_text)
    if not m_sha or m_sha.group(1) != result["ledger_sha256"]:
        return "stale_valuation", [
            "out/valuation.md does not match the current out/working.md digest (stale after edits). "
            "Re-run `python3 \"$CLAUDE_PROJECT_DIR/.claude/tools/valuation.py\" compute`."
        ]

    if valuation_text.replace("\r\n", "\n") != expected_report.replace("\r\n", "\n"):
        return "tampered_valuation", [
            "out/valuation.md does not match the deterministic output of valuation.py for the current "
            "out/working.md. Do not edit out/valuation.md by hand; re-run "
            "`python3 \"$CLAUDE_PROJECT_DIR/.claude/tools/valuation.py\" compute`."
        ]

    return None, []


def format_denial(failures):
    shown = failures[:MAX_LINES]
    more = len(failures) - len(shown)
    body = "\n".join("- " + f for f in shown)
    if more > 0:
        body += "\n- and %d more" % more
    return (
        GATE_PREFIX + " cannot write out/answer.md yet:\n" + body + "\n"
        "Fix out/working.md against the documents you read (or mark omitted items `n/a`), "
        "run `python3 \"$CLAUDE_PROJECT_DIR/.claude/tools/valuation.py\" compute`, then write out/answer.md."
    )


# ---------------------------------------------------------------- entry points


def check_gate(event):
    """Unified PreToolUse gate contract for answer_gate.py."""
    project_dir = os.environ["CLAUDE_PROJECT_DIR"]
    if not is_answer_write(event, project_dir):
        return None

    if event.get("agent_id"):
        reason = GATE_PREFIX + " only the main agent may write out/answer.md."
        log_or_warn(GATE_HOOK, "PreToolUse", "deny", ["out/answer.md"], kind="subagent")
        return ("deny", reason)

    transcript_path = event.get("transcript_path")
    if not transcript_path or not os.path.isfile(transcript_path):
        raise FileNotFoundError("transcript not found: %r" % (transcript_path,))

    if earlier_denials(transcript_path) >= MAX_GATE_DENIALS:
        log_or_warn(GATE_HOOK, "PreToolUse", "allow", [], kind="limit_reached")
        return ("allow", CARRY_CONTEXT)

    tool = load_valuation_tool(project_dir)
    kind, failures = validate_all(project_dir, transcript_path, tool)
    if failures:
        reason = format_denial(failures)
        log_or_warn(GATE_HOOK, "PreToolUse", "deny", failures[:MAX_LINES], kind=kind)
        return ("deny", reason)

    log_or_warn(GATE_HOOK, "PreToolUse", "allow", [], kind="verified")
    return ("allow", CARRY_CONTEXT)


def cmd_hint():
    event = json.load(sys.stdin)
    if not isinstance(event, dict):
        raise TypeError("event must be a JSON object")
    project_dir = os.environ["CLAUDE_PROJECT_DIR"]
    if read_export_file(project_dir, "TASK.md") is None:
        return 0
    log_or_warn(HINT_HOOK, "SessionStart", "context", [])
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": HINT_TEXT,
        }
    }))
    return 0


def cmd_gate():
    event = json.load(sys.stdin)
    if not isinstance(event, dict):
        raise TypeError("event must be a JSON object")
    decision = check_gate(event)
    if not decision:
        return 0
    action, text = decision
    if action == "deny":
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": text,
            }
        }))
    elif action == "allow" and text:
        print(json.dumps({
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "allow",
                "additionalContext": text,
            }
        }))
    return 0


def main(argv):
    if len(argv) != 2 or argv[1] not in ("guide", "hint", "gate"):
        print("usage: valuation.py guide|gate", file=sys.stderr)
        return 1
    cmd = argv[1]
    is_hint = cmd in ("guide", "hint")
    try:
        return cmd_hint() if is_hint else cmd_gate()
    except Exception as exc:
        print("valuation %s: %s: %s" % (cmd, type(exc).__name__, exc), file=sys.stderr)
        hook_name = HINT_HOOK if is_hint else GATE_HOOK
        ev_name = "SessionStart" if is_hint else "PreToolUse"
        log_or_warn(hook_name, ev_name, "error", [], error="%s: %s" % (type(exc).__name__, exc))
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
