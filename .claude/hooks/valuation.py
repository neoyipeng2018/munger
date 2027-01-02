"""Valuation and working-ledger gate hook (Experiment 007).

Subcommands:
    valuation.py guide   SessionStart: concise guidance on out/working.md and valuation.py
    valuation.py gate    PreToolUse on Write|Edit|NotebookEdit targeting out/answer.md
                         (also called in-process via check_gate(event) by answer_gate.py)

Deterministic and standard library only. Reuses Exp 003's provenance matching
rules (exact printed precision, line-item label, period, disqualified qualifier
and segment exclusion). Once the ledger is grounded it runs .claude/tools/valuation.py
in-process and writes out/valuation.md itself, so the calculator cannot be skipped,
stale or hand-edited. It then compares the answer's key figures with the calculator's:
a difference is refused unless TASK.md gives its own formula for that figure.
An `n/a` is checked too: it is refused when that year's company documents give the figure.

Bounded denials: at most MAX_GATE_DENIALS (3) denials per run (counted from
RIG_ADDITION_LOG and the main session transcript, skipping compaction
summaries). Fails open on unexpected exceptions (stderr, error log line,
exit 1 in standalone mode).

Log hook names: ``valuation_gate`` and ``valuation_hint``.
"""

import errno
import importlib.util
import json
import math
import os
import re
import stat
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
})

# Items a company may simply not have. A `0` for one of these needs no printed
# zero: citing the year's accounts is enough when the statement named here was
# read there and no table read in that file gives a non-zero figure for the item.
ABSENT_AS_ZERO = {
    "preferred_and_minority": r"total equity|net assets|total assets",
    "total_debt_and_leases": r"total equity|net assets|total assets",
    "pension_deficit": r"total equity|net assets|total assets",
    "goodwill": r"total equity|net assets|total assets",
    "other_intangible_assets": r"total equity|net assets|total assets",
    "purchase_of_intangibles": r"operating activities",
}

# (line-item regex, flow|stock) for provenance matching.
INPUT_PATTERNS = {
    "operating_profit": (
        r"operating (?:profit|loss)|operating income|\bebit\b|(?:profit|loss) from operations", "flow"),
    "depreciation_and_amortization": (r"depreciation|amortis[ae]tion|amortiz[ae]tion|d&a", "flow"),
    "purchase_of_ppe": (
        r"(?:purchases?|additions?|payments?|acquisitions?)\b[^|]{0,15}\b(?:property|plant|tangible)|"
        r"capital expenditure|capex",
        "flow",
    ),
    "purchase_of_intangibles": (
        r"(?:purchases?|additions?|payments?|acquisitions?|expenditure|investment)\b[^|]{0,25}"
        r"\b(?:intangibles?|software|development)|capitalised development|software additions",
        "flow",
    ),
    "maintenance_capex": (
        r"(?:maintenance|sustaining|replacement|stay[- ]in[- ]business) (?:capex\b|capital\b|investment\b|spend)|"
        r"stay[- ]in[- ]business|maintain (?:existing |current )?(?:capacity|fleet|operations|asset)",
        "flow",
    ),
    "other_non_cash_charges": (
        r"impairment\b[^|]{0,20}\bgoodwill|goodwill\b[^|]{0,20}\bimpairment|^\W*impairment(?: charge| loss)?\W*$", "flow"),
    "net_cash_from_operating_activities": (
        r"net cash\b[^|]{0,40}\boperating activities|cash flows? from operating activities|operating cash flow",
        "flow",
    ),
    "profit_for_the_year": (
        r"(?:profit|loss)(?: after tax(?:ation)?)? for the (?:financial )?(?:year|period)|(?:profit|loss) after tax|"
        r"net income|net profit|profit attributable",
        "flow",
    ),
    "tax_charge": (
        r"tax(?:ation)?(?: charge| expense)?\W*$|total tax (?:charge|expense)|"
        r"income tax(?: expense| charge)?|^\W*taxation|tax on (?:profit|loss|ordinary)|"
        r"tax(?:ation)?\s*\(?(?:charge|expense)\)?\s*/\s*\(?(?:credit|benefit)\)?",
        "flow",
    ),
    "profit_before_tax": (
        r"(?:profit|loss)(?: on ordinary activities)? before (?:income )?tax|earnings before tax|income before (?:income )?tax",
        "flow",
    ),
    "revenue": (r"\brevenue\b|\bturnover\b|\bnet sales\b|\btotal sales\b", "flow"),
    "current_assets_ex_cash": (
        r"current assets (?:ex\b|excl|other than)|trade and other receivables|trade receivables|inventor(?:y|ies)|"
        r"prepayments|contract assets|\bdebtors\b|\bstocks?\b(?!-)|work in progress",
        "stock",
    ),
    "current_liabilities_ex_debt": (
        r"current liabilities (?:ex\b|excl|other than)|trade and other (?:payables|creditors)|trade (?:payables|creditors)|accruals|"
        r"deferred revenue|contract liabilities",
        "stock",
    ),
    "net_fixed_assets": (
        r"property, plant and equipment|net fixed assets|(?<!in)tangible (?:fixed )?assets|right[- ]of[- ]use assets",
        "stock",
    ),
    "goodwill": (r"\bgoodwill\b", "stock"),
    "other_intangible_assets": (r"\bintangibles?\b|\bsoftware\b|capitalised development|development costs", "stock"),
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
    "pension_deficit": (r"retirement benefit|defined benefit|pension\b[^|]{0,20}\b(?:deficit|liabilit|obligation)", "stock"),
    "invested_capital": (r"invested capital|capital employed", "stock"),
    "risk_free_rate_pct": (
        r"risk[- ]free|gilt|treasury|sovereign|government bond|10[- ]year yield|long[- ]term bond",
        "flow",
    ),
}

# Nearby phrases that indicate a different accounting line than the target input.
EXCLUDE = {
    "tax_charge": r"before tax|after tax|tax paid|deferred tax|tax rate|tax at|tax on (?:items|other)|receivable|payable",
    "pension_deficit": r"\bassets?\b|surplus|present value|fair value|remeasurement|cost|interest|contribution|actuarial|service|income",
    "operating_profit": r"service cost|margin|before working capital",
    "depreciation_and_amortization": r"accumulated|useful life",
    "purchase_of_ppe": r"proceeds|disposal|depreciation|net book|carrying",
    "purchase_of_intangibles": r"amortis[ae]tion|amortiz[ae]tion|goodwill|impairment",
    "net_cash_from_operating_activities": r"discontinued|before working capital",
    "profit_for_the_year": r"before tax|operating|gross|discontinued|non[- ]controlling|minority",
    "other_non_cash_charges": r"tax purposes|accumulated|reversal",
    "revenue": r"growth|margin|deferred|unearned|cost of",
    "current_assets_ex_cash": r"increase|decrease|non[- ]current|cash and cash|short[- ]term deposits",
    "current_liabilities_ex_debt": r"increase|decrease|non[- ]current|borrowings|bank loans|lease liabilit|overdraft",
    "net_fixed_assets": r"intangible|software|goodwill|purchase of|additions|depreciation|disposal|proceeds|commitments",
    "goodwill": r"other intangible|acquired intangible|(?:and|&) intangible|including goodwill|software|development|"
    r"impairment|amortis[ae]tion|amortiz[ae]tion|purchase of|additions|(?:excluding|other than) goodwill",
    "other_intangible_assets": r"goodwill|impairment|amortis[ae]tion|amortiz[ae]tion|purchase of|additions",
    "cash_and_short_term_deposits": r"at 1 january|beginning|net (?:increase|decrease)|generated|from operating",
    "total_debt_and_leases": r"net cash|interest (?:on|expense|payable|cost|paid)|finance cost|drawdown|repayment|facilit|net debt|covenant",
    "preferred_and_minority": r"dividend|profit|loss|income|attributable",
    "invested_capital": r"return on|at 1 january",
}

# Qualifiers that disqualify a number as the group's reported annual figure.
DISQUALIFY = re.compile(
    r"underlying|adjusted|before exceptional|pre[- ]exceptional|excluding exceptional|"
    r"non[- ]gaap|pro[- ]forma|"
    r"\bpeers?\b|comparable compan|sector median|industry (?:median|average)|"
    r"\binterim\b|half[- ]year|six months|\b2[67] weeks\b|\bH1\b",
    re.I,
)

# Depreciation is the same figure before and after exceptional items, so a table
# introduced as "before exceptional items" still gives the reported charge.
EXCEPTIONAL = re.compile(r"(?:before|pre[- ]|excluding) ?exceptional", re.I)

# Names for maintenance capital expenditure when a sentence, not a table, gives it.
MAINTENANCE_NAMED = re.compile(
    r"(?:maintenance|sustaining|replacement|stay[- ]in[- ]business) (?:capex\b|capital\b|investment\b|spend)", re.I)
MONEY = re.compile(r"(?:[£$€¥]|\b(?:GBP|USD|EUR) ?)\d[\d,]*(?:\.\d+)? ?(?:m\b|million|bn\b|billion|k\b|thousand)?", re.I)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z*\"£$€])")
YEAR_END = re.compile(
    r"\b(?:2[89]|3[01]) (?:January|February|March|April|May|June|July|August|September|October|November|December)\b|"
    r"year[- ]end|balance sheet date|as at", re.I)
# "(Loss)/profit", "profit/(loss)": one line that can be either, read as the profit line.
EITHER_WAY = re.compile(r"\(?\bloss\)?\s*/\s*|\s*/\s*\(?loss\b\)?", re.I)
# Inputs whose sign carries meaning: a loss or an outflow must be recorded as negative.
SIGNED_INPUTS = frozenset({
    "operating_profit", "profit_before_tax", "profit_for_the_year", "net_cash_from_operating_activities"})
PROSE_UNIT = re.compile(r"\s*(million|m|billion|bn|thousand|k)\b", re.I)
PROSE_SCALES = {"million": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9, "thousand": 1e3, "k": 1e3}
LINE_PREFIX = re.compile(r"^[ \t]*\d+(?:\t|→)", re.M)
GREP_LINE_PREFIX = re.compile(r"^\s*\d+(?:\t|→|:)|^[^\s:|]+\.md:\d+[:-]")
DOC_IN_COMMAND = re.compile(r"documents/([^\s/'\"*?]+\.md)")
OWN_OUT_RE = re.compile(r"(?:^|[/\s\"'])out/|(?:answer|working|valuation|postmortem|responses|paymap|paychecks)\.md", re.I)
NUMBER_RE = re.compile(r"\(?[-−–]?\d[\d,]*(?:\.\d+)?\)?")

HINT_ROWS = (
    ("core", ("operating_profit", "depreciation_and_amortization", "purchase_of_ppe", "purchase_of_intangibles",
              "maintenance_capex", "net_cash_from_operating_activities", "profit_for_the_year", "tax_charge",
              "profit_before_tax", "other_non_cash_charges")),
    ("balance", ("current_assets_ex_cash", "current_liabilities_ex_debt", "net_fixed_assets", "goodwill",
                 "other_intangible_assets", "cash_and_short_term_deposits", "operating_cash_needed",
                 "total_debt_and_leases", "preferred_and_minority", "pension_deficit")),
)


def hint_text(definitions):
    """SessionStart guidance: the ledger format, with what belongs in each row beside it."""
    rows = "".join(
        "  %s | %s | ... | %s   <- %s\n"
        % (group, inp, "assumed | n/a" if inp == "operating_cash_needed" else "<file in documents/> | <YYYY>", definitions[inp])
        for group, inputs in HINT_ROWS for inp in inputs
    )
    return (
        "Valuation workflow (deterministic calculator): Before writing out/answer.md, record the "
        "financial inputs with exact document provenance in out/working.md. The calculator turns them into "
        "Greenblatt, Spitznagel, and Buffett metrics in out/valuation.md. To see the numbers first, run exactly this, alone:\n"
        "  python3 .claude/tools/valuation.py compute\n"
        "If a shell command is refused, carry on: the calculator runs by itself when you write out/answer.md.\n"
        "Format of out/working.md (the text after <- says what belongs in the row; do not copy it into the file):\n"
        "  year_y: <YYYY>\n"
        "  risk_free_rate_pct: <value or n/a> | <source_file or assumed> | <period or n/a>\n"
        "  wacc_pct: <value or n/a> | assumed | n/a\n"
        "  maintenance_capex_basis: <stated|d_and_a|d_and_a_or_stated|unestimated> | <source_file or assumed> | <period or n/a>\n"
        "  # metric_group | input | value | source_file | period\n"
        + rows +
        "  history | operating_profit | ... | <file in documents/> | <prior YYYY>\n"
        "Give one `history | operating_profit` row for each prior year of the averaging window. For incremental "
        "ROIC, also give `history` rows for the earlier year's tax_charge, profit_before_tax, "
        "current_assets_ex_cash, current_liabilities_ex_debt, net_fixed_assets, goodwill and "
        "other_intangible_assets; they mean the same as in the balance rows.\n"
        "Rows with the same input and year are added together: for a sum, give one row per printed line. "
        "For an item the company does not have (no minority interests, no borrowings, no pension scheme), "
        "record `0` and cite the accounts whose statements show no such line.\n"
        "Record every reported number as printed in a document you read under documents/ (do not use "
        "adjusted, underlying, peer, segment, or interim figures). If the company has the item but the dossier omits its figure, "
        "record `n/a` explicitly (`... | n/a | n/a | n/a`) so the calculator propagates `n/a` rather "
        "than inventing a number. Carry the verified figures from out/valuation.md into your "
        "`yaml key_figures` block and valuation section of out/answer.md. The calculator's `n/a` is a result: do not replace "
        "it with your own number. Only where TASK.md gives its own formula for a figure does TASK.md decide instead."
    )


CARRY_CONTEXT = (
    "out/working.md is verified and out/valuation.md is up to date. Copy the numbers from "
    "out/valuation.md into the `yaml key_figures` block and valuation section of out/answer.md, "
    "and address every automated flag reported in out/valuation.md. Keep the calculator's `n/a` as `n/a`; if it "
    "comes from a row you left as `n/a` although the documents give the figure, fix the row in out/working.md. "
    "Where TASK.md gives its own formula for a figure, TASK.md decides."
)


LIMIT_CONTEXT = (
    "The valuation gate has refused this answer %d times and now lets it through unverified. Its last complaints still "
    "stand: say in out/answer.md which inputs or figures are unverified." % MAX_GATE_DENIALS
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
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except FileNotFoundError:
        return None
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError("symlink in the export: " + path)
        if exc.errno in (errno.EISDIR, errno.ENOTDIR):
            return None
        raise
    with os.fdopen(fd, "rb") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            return None
        return fh.read().decode("utf-8", errors="replace").replace("\r\n", "\n")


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


def earlier_denials(transcript_path, project_dir=None):
    """Count earlier non-subagent denials from addition log and main transcript."""
    from_log = sum(
        1 for entry in log_lines(GATE_HOOK)
        if entry.get("action") == "deny" and entry.get("kind") != "subagent"
    )
    from_transcript = 0
    uses = {}
    if transcript_path and os.path.isfile(transcript_path):
        for entry in entries(transcript_path):
            kind = entry.get("type")
            content = (entry.get("message") or {}).get("content")
            if kind == "assistant" and isinstance(content, list):
                for b in content:
                    if isinstance(b, dict) and b.get("type") == "tool_use":
                        uses[b.get("id")] = (b.get("name"), b.get("input") or {}, entry.get("cwd"))
                continue
            if kind != "user":
                continue
            if entry.get("isCompactSummary") or entry.get("isVisibleInTranscriptOnly"):
                continue
            if isinstance(content, list):
                if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                    # PreToolUse deny feedback lands inside tool_result error blocks too.
                    # Require the refused tool_use to be a Write/Edit/NotebookEdit on
                    # out/answer.md so failing Bash calls cannot spend the denial budget.
                    for b in content:
                        if not (isinstance(b, dict) and b.get("type") == "tool_result"
                                and b.get("is_error") and GATE_PREFIX in content_text(b.get("content"))):
                            continue
                        name, tool_input, use_cwd = uses.get(b.get("tool_use_id"), (None, {}, None))
                        if name not in TOOLS:
                            continue
                        if project_dir is not None and isinstance(tool_input, dict):
                            fake_ev = {"tool_name": name, "tool_input": tool_input,
                                       "cwd": use_cwd or entry.get("cwd")}
                            if not is_answer_write(fake_ev, project_dir):
                                continue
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
    if not math.isfinite(v):
        raise ValueError("non-finite number")
    if neg and v > 0.0:
        v = -v
    return v


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _context(lines, idx, pos):
    line = lines[idx]
    token = NUMBER_RE.match(line, pos)
    start = max([m.end() for m in SENTENCE_END.finditer(line) if m.end() <= pos] or [0])
    ctx = {"line": line.strip(), "table": False, "sentence": SENTENCE_END.split(line[start:], maxsplit=1)[0]}
    if token:
        unit = PROSE_UNIT.match(line, token.end())
        ctx["printed"] = _parse_num(token.group(0))
        ctx["scale"] = PROSE_SCALES[unit.group(1).lower()] if unit else None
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
            in_label=col == 0,
            label=EITHER_WAY.sub("", cells[0]) if cells else "",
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
                for num_ord, m in enumerate(NUMBER_RE.finditer(line)):
                    try:
                        val = _parse_num(m.group(0))
                        key = (doc, int(abs(val)))
                    except (ValueError, OverflowError):
                        continue
                    self.by_doc_int.setdefault(key, []).append(
                        (abs(val), lines, idx, m.start(), via_read, num_ord, False)
                    )
                if line.lstrip().startswith("|"):
                    for m in re.finditer(r"\|\s*[-–—]\s*(?=\|)", line):
                        col = line[: m.start() + 1].count("|") - 1
                        key = (doc, 0)
                        self.by_doc_int.setdefault(key, []).append(
                            (0.0, lines, idx, m.start() + 1, via_read, col, True)
                        )

    def _disk_doc(self, doc):
        if doc not in self._disk_cache:
            content = read_export_file(self.project_dir, "documents", doc) or ""
            disk_lines = content.split("\n")
            by_norm = {}
            for i, ln in enumerate(disk_lines):
                norm = re.sub(r"\s+", " ", ln).strip()
                if norm:
                    by_norm.setdefault(norm, []).append(i)
            self._disk_cache[doc] = (disk_lines, by_norm)
        return self._disk_cache[doc]

    def _disk_contexts(self, doc, line_text, ord_or_col, is_dash):
        """Match a Bash-derived line against exact full lines on disk and rebuild context."""
        needle = re.sub(r"\s+", " ", line_text).strip()
        if not needle:
            return
        disk_lines, by_norm = self._disk_doc(doc)
        for didx in by_norm.get(needle, ()):
            dline = disk_lines[didx]
            if is_dash:
                pos = -1
                pipes_seen = 0
                for ci, ch in enumerate(dline):
                    if ch == "|":
                        if pipes_seen == ord_or_col:
                            pos = ci + 1
                            break
                        pipes_seen += 1
                if pos < 0:
                    continue
            else:
                matches = list(NUMBER_RE.finditer(dline))
                if ord_or_col >= len(matches):
                    continue
                pos = matches[ord_or_col].start()
            yield didx, pos, _context(disk_lines, didx, pos)

    def table_figures(self, doc):
        """Yield ``(value, context)`` for every non-zero number in a table read from ``doc``."""
        for (name, _bucket), found in self.by_doc_int.items():
            if name != doc:
                continue
            for v, lines, idx, pos, via_read, ord_or_col, is_dash in found:
                if v == 0.0 or not lines[idx].lstrip().startswith("|"):
                    continue
                if via_read:
                    yield v, _context(lines, idx, pos)
                else:
                    for _didx, _dpos, ctx in self._disk_contexts(doc, lines[idx].strip(), ord_or_col, is_dash):
                        yield v, ctx

    def occurrences(self, doc, value, dec):
        a = abs(value)
        if not math.isfinite(a):
            return
        tol = 0.5 * (10 ** (-dec)) + 1e-9
        seen = set()
        for bucket in {int(a - tol), int(a), int(a + tol)}:
            for v, lines, idx, pos, via_read, ord_or_col, is_dash in self.by_doc_int.get((doc, bucket), ()):
                if abs(v - a) > tol:
                    continue
                if via_read:
                    key = ("read", id(lines), idx, pos)
                    if key not in seen:
                        seen.add(key)
                        yield _context(lines, idx, pos)
                else:
                    line_text = lines[idx].strip()
                    for didx, dpos, ctx in self._disk_contexts(doc, line_text, ord_or_col, is_dash):
                        key = ("disk", doc, didx, dpos)
                        if key not in seen:
                            seen.add(key)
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
    if ctx.get("in_label"):
        return False, "that number is part of a row's name, not a figure"
    if re.match(r"\W*notes?\b", ctx.get("col_header", ""), re.I):
        return False, "that number is a note reference, not a figure"
    if ctx.get("table"):
        label, hdr = ctx["label"], ctx["col_header"]
        names_metric = bool(re.search(pattern, label, re.I)) or (
            bool(re.search(pattern, hdr, re.I)) and bool(re.fullmatch(r"\W*(?:group|total)?\W*", label, re.I))
        )
        text = " ".join([label, hdr, ctx.get("first_header", ""), ctx.get("heading", "")])
        subject = label
    else:
        names_metric = bool(re.search(pattern, ctx["line"], re.I))
        text, subject = ctx["line"], ctx.get("sentence") or ctx["line"]

    if names_metric and inp in EXCLUDE:
        where = ctx["label"] if ctx.get("table") and re.search(pattern, ctx["label"], re.I) else ctx["line"]
        if inp == "net_fixed_assets":
            where = re.sub(r"net of (?:accumulated )?depreciation", " ", where, flags=re.I)
        elif inp in ("goodwill", "other_intangible_assets"):
            where = re.sub(r"net of (?:accumulated )?(?:amortis[ae]tion|amortiz[ae]tion)", " ", where, flags=re.I)
            if inp == "other_intangible_assets":
                where = re.sub(r"(?:excluding|other than) goodwill", " ", where, flags=re.I)
        elif inp == "current_assets_ex_cash":
            where = re.sub(
                r"\bex(?:cluding)?\s+(?:(?:cash and cash(?: equivalents)?|short[- ]term deposits)(?:\s*(?:,|and|/)\s*)?)+",
                " ", where, flags=re.I,
            )
        elif inp == "current_liabilities_ex_debt":
            where = re.sub(
                r"\bex(?:cluding)?\s+(?:(?:borrowings|bank loans|lease liabilit\w*|overdraft|debt)(?:\s*(?:,|and|/)\s*)?)+",
                " ", where, flags=re.I,
            )
        hit = re.search(EXCLUDE[inp], where, re.I)
        if hit:
            return False, "passage is about '%s', not %s" % (hit.group(0), plain)

    if not names_metric:
        return False, "passage with this number is not the %s line" % plain

    stripped_text = re.sub(pattern, " ", text, flags=re.I)
    if inp == "depreciation_and_amortization":
        stripped_text = EXCEPTIONAL.sub(" ", stripped_text)
    bad = [m.group(0) for m in DISQUALIFY.finditer(stripped_text)]
    if doc and "interim" in doc.lower():
        bad.append("interim report")
    if bad:
        return False, "disqualified qualifier '%s'" % bad[0]

    seg_words = {w for n in segments for w in re.findall(r"[A-Za-z]{4,}", n)}
    beyond = re.sub(pattern, " ", subject, flags=re.I)  # "Trade receivables" is no sign of a "Trade Counters" segment
    seg_hit = [w for w in sorted(seg_words) if re.search(r"\b%s\b" % re.escape(w), beyond)]
    if seg_hit:
        return False, "passage is about segment '%s', not the group" % seg_hit[0]

    if kind == "stock" and not ctx.get("table") and period is not None:
        yearend_doc = bool(re.match(r"%d_(?:1a|1b|3|5|annual)" % period, doc or "", re.I))
        if not (yearend_doc or YEAR_END.search(ctx["line"])):
            return False, "passage does not state the %d year-end balance" % period

    if not _period_ok(ctx, doc, period):
        return False, "passage is not for period %s" % period

    return True, ""


def value_ok(ctx, inp, value, unit_scale):
    """Whether the printed number has the sign and the unit the ledger gives it."""
    printed = ctx.get("printed")
    if not ctx.get("table"):
        scale = ctx.get("scale")
        if scale and printed is not None and abs(abs(printed) * scale - abs(value) * unit_scale) > 0.0006 * scale + 1e-6:
            return False, "the document gives this in another unit; convert it to the ledger's reporting_unit"
        return True, ""
    if inp in SIGNED_INPUTS and printed and value:
        label = ctx["label"]
        loss = printed < 0 or (re.search(r"\bloss\b|outflow|used in", label, re.I) and not re.search(r"\bprofit\b|inflow", label, re.I))
        if bool(loss) != (value < 0):
            return False, "the accounts print this as a %s, so record it as a %s number" % (
                ("loss or outflow", "negative") if loss else ("profit or inflow", "positive"))
    return True, ""


def figure_occurrences(index, doc, value, dec, unit_scale):
    """Places ``doc`` prints ``value``, including prose that states it in a larger or smaller unit."""
    yield from index.occurrences(doc, value, dec)
    for scale in sorted(set(PROSE_SCALES.values())):
        if scale != unit_scale and value:
            for ctx in index.occurrences(doc, value * unit_scale / scale, 3):
                if not ctx.get("table") and ctx.get("scale") == scale:
                    yield ctx


def belongs_elsewhere(occ, doc, inp, period, definitions, segments=()):
    """Say what ``inp`` holds and, when the printed line plainly fits one other input, name it."""
    homes = {
        (other, re.sub(r"\*", "", ctx["label"]).strip())
        for ctx in occ if ctx.get("table")
        for other in INPUT_PATTERNS
        if other != inp and other in definitions and context_ok(ctx, doc, other, period, segments)[0]
    }
    out = ""
    if len({other for other, _label in homes}) == 1:
        other, label = sorted(homes)[0]
        out = ". That number is the '%s' line, which goes under `%s`" % (label, other)
    if inp in definitions:
        out += ". `%s` is: %s" % (inp, definitions[inp])
    return out


# ---------------------------------------------------------------- main validation


def _resolve_doc_source(raw_source):
    """Return the document basename for '<file>' or 'documents/<file>', else None."""
    src = (raw_source or "").strip().replace("\\", "/")
    if not src or src.startswith("/"):
        return None
    if src.startswith("./"):
        src = src[2:]
    if src.startswith("documents/"):
        src = src[len("documents/"):]
    if "/" in src or src in (".", ".."):
        return None
    return src


def check_absent_zero(inp, doc, period, passages, index, segs):
    """Whether ``0`` may stand for an item the company does not have. Return ``""`` or the reason not."""
    anchor = ABSENT_AS_ZERO[inp]
    if not any(d == doc and re.search(anchor, text, re.I) for d, text, _via_read in passages):
        return "to record 0 for an item the company does not have, read that year's statements in documents/%s first" % doc
    for value, ctx in index.table_figures(doc):
        if context_ok(ctx, doc, inp, period, segs)[0]:
            return "recorded as 0, but documents/%s gives %s for '%s'" % (doc, ("%.4f" % value).rstrip("0").rstrip("."), ctx["label"])
    return ""


NOT_COMPANY_ANNUAL = re.compile(r"interim|broker|analyst|industry", re.I)
GOODWILL_IMPAIRMENT = re.compile(r"goodwill", re.I)


def unrecorded_impairment(year, project_dir, docs, definitions):
    """Why the ledger needs an impairment row, when the year's accounts print a goodwill impairment; else ``""``."""
    own = sorted(d for d in docs if d.startswith("%d_" % year) and not NOT_COMPANY_ANNUAL.search(d))
    texts = [(d, read_export_file(project_dir, "documents", d) or "", True) for d in own]
    index = PassageIndex(texts, project_dir)
    for doc in own:
        for _value, ctx in index.table_figures(doc):
            if GOODWILL_IMPAIRMENT.search(ctx["label"]) and context_ok(ctx, doc, "other_non_cash_charges", year)[0]:
                return "core | other_non_cash_charges (%d): no row, but documents/%s prints '%s'. It is: %s" % (
                    year, doc, ctx["label"], definitions["other_non_cash_charges"])
    return ""


def na_problem(row, year, project_dir, docs, read_docs, definitions):
    """Why ``n/a`` cannot stand for ``row`` in ``year``, or ``""``. Looks only in that year's company documents."""
    inp = row["input"]
    said = "recorded as assumed" if row.get("assumed") else "recorded as n/a"
    own = sorted(d for d in docs if d.startswith("%d_" % year) and not NOT_COMPANY_ANNUAL.search(d))
    texts = [(d, read_export_file(project_dir, "documents", d) or "", True) for d in own]
    segs = segment_names(texts)
    if inp == "maintenance_capex":
        for doc, text, _via in texts:
            for sentence in (s for line in text.split("\n") for s in SENTENCE_END.split(line)):
                if not MAINTENANCE_NAMED.search(sentence) or not MONEY.search(sentence):
                    continue
                if any(re.search(r"\b%s\b" % re.escape(s), sentence) for s in segs):
                    continue
                if _resolve_doc_source(row["source"]) == doc and doc in read_docs:
                    return ""
                return (
                    "%s, but documents/%s says: \"%s\" Read it there. If that is the whole-group figure for "
                    "%d, record it; if not, record `n/a` and cite that file as the source" % (said, doc, sentence.strip()[:400], year)
                )
        return ""
    index = PassageIndex(texts, project_dir)
    for doc in own:
        if any(context_ok(ctx, doc, inp, year, segs)[0] for _value, ctx in index.table_figures(doc)):
            return "recorded as n/a, but documents/%s gives it. `%s` is: %s" % (doc, inp, definitions[inp])
    return ""


def refresh_report(project_dir, tool, working_text, task_text):
    """Run the calculator and make out/valuation.md its report, replacing a stale, edited or linked one."""
    result = tool.compute_valuation(working_text, task_text)
    report = tool.render_report(result)
    path = os.path.join(project_dir, "out", "valuation.md")
    if os.path.islink(path):
        os.unlink(path)
    if read_export_file(project_dir, "out", "valuation.md") != report.replace("\r\n", "\n"):
        tool.write_regular(path, report)
    return result["metrics"]


def validate_all(project_dir, transcript_path, tool, answer_text=None):
    """Check the ledger, run the calculator, and check the answer's figures. Return ``(kind, failure_lines)``."""
    try:
        working_text = read_export_file(project_dir, "out", "working.md")
    except ValueError:
        return "invalid_working", ["out/working.md is a symbolic link. Write it as an ordinary file."]
    if working_text is None:
        return "missing_working", [
            "out/working.md does not exist. Record the financial inputs with exact provenance in "
            "out/working.md; the calculator then runs by itself when you write out/answer.md."
        ]

    headers, rows, problems = tool.parse_working(working_text)
    if problems:
        return "invalid_working", problems

    task_text = read_export_file(project_dir, "TASK.md")
    if task_text is not None:
        tool.parse_task(task_text)  # a TASK.md the tool cannot read is not the agent's to fix: raise, and fail open

    year_y = headers["year_y"]
    unit_scale = tool.UNIT_SCALES[headers["reporting_unit"]]
    present_base = {
        r["input"] for r in rows
        if r["group"] in ("core", "balance") and (r["period"] == year_y or r["period"] is None)
    }
    missing_base = [inp for inp in tool.REQUIRED_BASE_INPUTS if inp not in present_base]
    if missing_base:
        return "missing_inputs", [
            "out/working.md is missing required base rows for year %d (record the printed value or "
            "`0` if the company has no such item, or `n/a` if the dossier omits its figure): %s" % (year_y, ", ".join(missing_base))
        ]

    # Provenance / grounding checks against main-session document reads
    docs = list_documents(project_dir)
    passages = collect_passages(transcript_path, project_dir, docs)
    index = PassageIndex(passages, project_dir)
    segs = segment_names(passages)
    grounding_errors = []

    # Check non-assumed risk_free_rate_pct header: must cite a read document or `assumed`.
    rf_meta = headers.get("risk_free_rate_meta")
    if rf_meta and not rf_meta["is_na"] and rf_meta["value"] is not None:
        raw_rf_src = (rf_meta["source"] or "").strip()
        if not raw_rf_src:
            grounding_errors.append(
                "risk_free_rate_pct = %s: must cite a file in documents/ or 'assumed' (or record n/a)"
                % (rf_meta["value"],)
            )
        elif raw_rf_src.lower() not in tool.ASSUMED_SOURCES:
            rf_src = _resolve_doc_source(raw_rf_src)
            if not rf_src or rf_src not in docs:
                grounding_errors.append("risk_free_rate_pct: source '%s' is not a file in documents/" % raw_rf_src)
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
        inp = r["input"]
        if r["is_na"]:
            year = r["period"] or (year_y if r["group"] in ("core", "balance") else None)
            if year and inp in tool.REQUIRED_BASE_INPUTS and inp in INPUT_PATTERNS:
                why = na_problem(r, year, project_dir, docs, {d for d, _t, _v in passages}, tool.INPUT_DEFINITIONS)
                if why:
                    grounding_errors.append("%s | %s (%d): %s" % (r["group"], inp, year, why))
            continue
        if r["assumed"]:
            if inp == "maintenance_capex":
                why = na_problem(r, r["period"] or year_y, project_dir, docs, set(), tool.INPUT_DEFINITIONS)
                if why:
                    grounding_errors.append("%s | %s: %s" % (r["group"], inp, why))
            if inp in ABSENT_AS_ZERO and r["value"] == 0.0:
                msg = (
                    "%s | %s: for an item the company does not have, record 0 and cite the accounts whose "
                    "statements show no such line (`0 | <accounts file> | <YYYY>`), not '%s'"
                    % (r["group"], inp, r["source"])
                )
                if msg not in seen_err:
                    seen_err.add(msg)
                    grounding_errors.append(msg)
            elif inp not in ASSUMABLE_INPUTS:
                msg = (
                    "%s | %s: reported accounting line cannot use source '%s' — cite a file in "
                    "documents/ or record `n/a` if omitted" % (r["group"], inp, r["source"])
                )
                if msg not in seen_err:
                    seen_err.add(msg)
                    grounding_errors.append(msg)
            continue

        doc = _resolve_doc_source(r["source"])
        if not doc or doc not in docs:
            msg = "%s | %s (%s): source '%s' is not a file in documents/" % (
                r["group"], inp, r["period"], r["source"]
            )
            if msg not in seen_err:
                seen_err.add(msg)
                grounding_errors.append(msg)
            continue

        if inp not in INPUT_PATTERNS:
            continue

        occ = list(figure_occurrences(index, doc, r["value"], r["dec"], unit_scale))
        if inp in ABSENT_AS_ZERO and r["value"] == 0.0 and not any(
            context_ok(ctx, doc, inp, r["period"], segs)[0] for ctx in occ
        ):
            why = check_absent_zero(inp, doc, r["period"], passages, index, segs)
            if why:
                msg = "%s | %s (%s): %s" % (r["group"], inp, r["period"], why)
                if msg not in seen_err:
                    seen_err.add(msg)
                    grounding_errors.append(msg)
            continue

        if not occ:
            msg = (
                "%s | %s (%s) = %s: not found at stated precision in your Read/Bash results of documents/%s "
                "(for a sum of printed lines, give one row per line under the same input name; the calculator adds them)"
                % (r["group"], inp, r["period"], r["value"], doc)
            )
            if msg not in seen_err:
                seen_err.add(msg)
                grounding_errors.append(msg)
            continue

        reasons, right_line = [], ""
        for ctx in occ:
            ok, why = context_ok(ctx, doc, inp, r["period"], segs)
            if ok:
                ok, why = value_ok(ctx, inp, r["value"], unit_scale)
                right_line = right_line or why
            if ok:
                reasons = None
                break
            reasons.append(why)
        if reasons is not None:
            best = right_line or max(sorted(set(reasons)), key=reasons.count)
            best += "" if right_line else belongs_elsewhere(occ, doc, inp, r["period"], tool.INPUT_DEFINITIONS, segs)
            msg = "%s | %s (%s) = %s (%s): %s" % (r["group"], inp, r["period"], r["value"], doc, best)
            if msg not in seen_err:
                seen_err.add(msg)
                grounding_errors.append(msg)

    if not any(r["input"] == "other_non_cash_charges" and r["period"] in (None, year_y) for r in rows):
        why = unrecorded_impairment(year_y, project_dir, docs, tool.INPUT_DEFINITIONS)
        if why:
            grounding_errors.append(why)

    if grounding_errors:
        return "ungrounded", grounding_errors

    if task_text is None:
        return "missing_task", ["TASK.md not found in project root"]
    try:
        metrics = refresh_report(project_dir, tool, working_text, task_text)
    except tool.ValuationError as exc:
        return "compute_error", ["valuation.py failed on out/working.md: %s" % exc]

    # A name ending in _m asks for millions, whatever unit the ledger is in.
    metrics = {k: v * unit_scale / 1e6 if k.endswith("_m") and v is not None else v for k, v in metrics.items()}
    wrong = figure_differences(answer_text, task_text, metrics)
    if wrong:
        return "figures_differ", wrong
    return None, []


# ---------------------------------------------------------------- answer against calculator

KEY_BLOCK = re.compile(r"^```+[ \t]*yaml[ \t]+key_figures[ \t]*\n(.*?)^```", re.M | re.S)
# Words that mean TASK.md spells out its own calculation for a figure.
FORMULA = re.compile(
    r"[=÷×]|\s/\s|\b(?:divided by|minus|plus|multiplied by|sum of|median of|ratio of)\b|\btimes \(|\bless\b(?! than)", re.I)
FIGURE_TOLERANCE = 0.055


def key_block(text):
    """``{name: raw value}`` from the first key_figures block, or None."""
    m = KEY_BLOCK.search(text or "")
    if not m:
        return None
    out = {}
    for line in m.group(1).splitlines():
        name, sep, value = line.split(" #")[0].partition(":")
        if sep:
            out.setdefault(name.strip(), value.strip().strip("'\""))
    return out


def task_gives_formula(task_text, name):
    """Whether TASK.md's own definition line for ``name`` spells out a calculation."""
    m = re.search(r"^\s*[-*]\s*`%s`\s*:\s*(.+)$" % re.escape(name), task_text, re.M)
    return bool(m and FORMULA.search(m.group(1)))


def proposed_answer(event, project_dir):
    """Text out/answer.md would hold after this call, or None when it cannot be told."""
    tool_input = event.get("tool_input") or {}
    if event.get("tool_name") == "Write":
        text = tool_input.get("content")
        return text.replace("\r\n", "\n") if isinstance(text, str) else None
    if event.get("tool_name") == "Edit":
        old, new = tool_input.get("old_string"), tool_input.get("new_string")
        current = read_export_file(project_dir, "out", "answer.md")
        if not isinstance(old, str) or not isinstance(new, str) or not old or current is None or old not in current:
            return None
        return current.replace(old, new) if tool_input.get("replace_all") else current.replace(old, new, 1)
    return None


def figure_differences(answer_text, task_text, metrics):
    """One line per key figure that TASK.md asks for, leaves undefined, and the answer gives differently."""
    asked = key_block(task_text)
    if not asked or answer_text is None:
        return []
    given = key_block(answer_text) or {}
    out = []
    for name in asked:
        if name not in metrics or task_gives_formula(task_text, name):
            continue
        want, raw = metrics[name], given.get(name)
        if want is None or not math.isfinite(want):
            same, shown = (raw or "").lower() in ("n/a", "na", "n.a.", "null", "none"), "n/a"
        else:
            shown = "%.2f" % want
            try:
                same = abs(float((raw or "").replace(",", "").replace("%", "")) - want) <= FIGURE_TOLERANCE
            except ValueError:
                same = False
        if not same:
            out.append("%s: the answer gives %s, the calculator gives %s" % (name, raw or "nothing", shown))
    return out


def format_denial(failures, kind=None):
    shown = failures[:MAX_LINES]
    more = len(failures) - len(shown)
    body = "\n".join("- " + f for f in shown)
    if more > 0:
        body += "\n- and %d more" % more
    if kind == "figures_differ":
        fix = (
            "Use the calculator's figures, including its `n/a` (the full report is in out/valuation.md), and write "
            "out/answer.md again. If a figure is wrong because of an input, fix that row in out/working.md instead."
        )
    else:
        fix = (
            "Fix out/working.md against the documents you read (or mark omitted items `n/a`), then write "
            "out/answer.md again. You do not need the shell: the calculator runs by itself at that point."
        )
    return GATE_PREFIX + " cannot write out/answer.md yet:\n" + body + "\n" + fix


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

    tool = load_valuation_tool(project_dir)
    if earlier_denials(transcript_path, project_dir) >= MAX_GATE_DENIALS:
        log_or_warn(GATE_HOOK, "PreToolUse", "allow", [], kind="limit_reached")
        try:
            refresh_report(project_dir, tool, read_export_file(project_dir, "out", "working.md") or "",
                           read_export_file(project_dir, "TASK.md") or "")
        except (tool.ValuationError, ValueError, OSError):
            pass  # the ledger cannot be computed; the write still goes through
        return ("allow", LIMIT_CONTEXT)

    kind, failures = validate_all(project_dir, transcript_path, tool, proposed_answer(event, project_dir))
    if failures:
        reason = format_denial(failures, kind)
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
    text = hint_text(load_valuation_tool(project_dir).INPUT_DEFINITIONS)
    log_or_warn(HINT_HOOK, "SessionStart", "context", [])
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": text,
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
    if len(argv) != 2 or argv[1] not in ("guide", "gate"):
        print("usage: valuation.py guide|gate", file=sys.stderr)
        return 1
    cmd = argv[1]
    is_hint = cmd == "guide"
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
