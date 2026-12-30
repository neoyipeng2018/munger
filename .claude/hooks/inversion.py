"""Hooks for the inverter subagent (experiment 004, hardened in #170). One file, one subcommand per hook.

    inversion.py prompt   PreToolUse on Agent|Task: replace the inverter's prompt
    inversion.py paths    PreToolUse on every tool: keep the inverter to documents/
                          and out/postmortem.md; nobody else writes the postmortem
    inversion.py check    SubagentStop (matcher inverter): the postmortem check
    inversion.py gate     PreToolUse on Write|Edit|NotebookEdit: the memo gate on
                          out/answer.md (invoked sequentially via answer_gate.py
                          in .claude/settings.json; also works standalone)
    inversion.py hint     SessionStart: one line of context on the order of work

Every hook is deterministic and uses only the standard library. A hook that
crashes fails open (stderr, one `error` line in the log, exit 1: a non-blocking
error), so it cannot wedge a run. The one exception is a launch of the inverter
itself: if its fixed prompt cannot be built, `prompt` denies the launch, so the
main agent's own prompt never reaches the inverter.

If RIG_ADDITION_LOG is set, every firing appends one JSON line
`{"event", "hook", "action", "items", ...}`; `hook` is the name below
(inverter_prompt, inverter_paths, postmortem_check, memo_gate, order_hint), which is how the rig tells these apart from main's kept hook.

Rules (issues #141, #142, #144, #145):

* prompt: for subagent_type `inverter` the prompt is replaced via updatedInput
  with one built only from TASK.md (company, as-of date, price, shares) and the
  documents folder; the launch is forced into the foreground. If that prompt
  cannot be built the launch is denied (logged as an `error`, kind `no_brief`,
  so the rig flags the run); once the main agent's own launch has been refused,
  the memo gate does not hold the memo.
* paths: the inverter may Read under documents/ and Write only out/postmortem.md
  (and use the `research` tool); everything else is denied. Nobody else may
  write out/postmortem.md, in any upper or lower case spelling.
* check: out/postmortem.md has 3 to 6 failure modes with fields mechanism,
  trigger, source (repeatable), estimate and severity (serious or minor), at
  least one serious; each `source` quote is word for word in the inverter's own
  Read or research results; numbers in the title and mechanism are in the
  quotes (calendar years exempt); the mechanism shares a name, number or date
  with its quotes. At most 3 blocks per inverter launch (counted by the
  opening phrase `Postmortem check:`); then the stop is allowed.
* gate: only the main agent writes out/answer.md: any other subagent is denied
  outright (the inverter by `paths`), and those denials (kind `subagent`) do
  not count towards the limits below. The main agent's write is denied until an
  inverter has run and out/responses.md answers every binding failure mode
  (serious and passing the check) with a sourced rebuttal or a tripwire. 3
  denials for responses, 5 in all, then the write is allowed. If the inverter
  finished with no postmortem the write is allowed. out/answer.md is matched in
  any upper or lower case spelling.
* hint: only when the project root has a TASK.md (a run's export).

The hooks read only the event on stdin, TASK.md, documents/ and out/ in the
export, the session transcript and the session's subagents/ folder.
"""

import json
import os
import re
import sys
import unicodedata

CHECK_PREFIX = "Postmortem check:"
GATE_PREFIX = "Memo gate:"
GATE_HOOK = "memo_gate"
RESPONSES_PHRASE = "out/responses.md is not finished"
INVERTER = "inverter"
BRIEF_MARK = "[inverter brief]"
RESEARCH_PREFIX = "mcp__research__"
MAX_CHECK_BLOCKS = 3
MAX_RESPONSE_DENIALS = 3
MAX_GATE_DENIALS = 5
MIN_MODES, MAX_MODES = 3, 6
MIN_WORDS = 6
MAX_LINES = 15
FIELDS = ("mechanism", "trigger", "source", "estimate", "severity")
ALL_FIELDS = FIELDS + ("response", "because", "metric", "threshold", "check")

# ---------------------------------------------------------------- logging


def log(hook, event, action, items=None, **extra):
    path = os.environ.get("RIG_ADDITION_LOG")
    if not path:
        return
    line = {"event": event, "hook": hook, "action": action, "items": list(items or [])}
    line.update(extra)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(line) + "\n")


def log_or_warn(*args, **kwargs):
    """`log` for a decision that must go out even if the log can't be written."""
    try:
        log(*args, **kwargs)
    except OSError as exc:
        print("inversion: cannot write the addition log: %s" % exc, file=sys.stderr)


def log_lines(hook=None):
    """Earlier JSON lines of the addition log (for counters), optionally one hook's."""
    path = os.environ.get("RIG_ADDITION_LOG")
    out = []
    if not path:
        return out
    try:
        f = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return out
    with f:
        for line in f:
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict) and (hook is None or obj.get("hook") == hook):
                out.append(obj)
    return out


# ---------------------------------------------------------------- transcripts


def entries(path):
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


def content_text(content):
    if isinstance(content, list):
        return "\n".join(block_text(part) for part in content)
    if isinstance(content, str):
        return content
    return ""


LINE_PREFIX = re.compile(r"^[ \t]*\d+(?:\t|→)", re.M)


def tool_calls(path):
    """Yield (tool name, tool input, result text, is_error) for each answered call."""
    calls = {}
    for entry in entries(path):
        content = (entry.get("message") or {}).get("content")
        if not isinstance(content, list):
            continue
        kind = entry.get("type")
        for block in content:
            if not isinstance(block, dict):
                continue
            if kind == "assistant" and block.get("type") == "tool_use":
                calls[block.get("id")] = (block.get("name"), block.get("input") or {})
            elif kind == "user" and block.get("type") == "tool_result":
                name, tool_input = calls.get(block.get("tool_use_id"), (None, {}))
                text = content_text(block.get("content"))
                if name == "Read":
                    text = LINE_PREFIX.sub("", text)
                yield name, tool_input if isinstance(tool_input, dict) else {}, text, bool(block.get("is_error"))


def user_texts(path):
    """Text of every user message that is not a tool result or compaction summary (hook feedback lands here)."""
    for entry in entries(path):
        if entry.get("type") != "user":
            continue
        if entry.get("isCompactSummary") or entry.get("isVisibleInTranscriptOnly"):
            continue
        content = (entry.get("message") or {}).get("content")
        if isinstance(content, list):
            if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in content):
                continue
            yield "\n".join(block_text(b) for b in content)
        elif isinstance(content, str):
            yield content


def session_dir(transcript_path):
    return transcript_path[: -len(".jsonl")] if transcript_path.endswith(".jsonl") else transcript_path


def inverter_transcripts(transcript_path):
    """The session's subagent transcripts whose prompt is the inverter brief, oldest first."""
    root = os.path.join(session_dir(transcript_path), "subagents")
    found = []
    for base, _dirs, names in os.walk(root):
        for name in names:
            if not name.endswith(".jsonl"):
                continue
            path = os.path.join(base, name)
            for text in user_texts(path):
                if BRIEF_MARK in text:
                    found.append((os.path.getmtime(path), path))
                break
    return [p for _t, p in sorted(found)]


def is_inverter(name):
    """Does this subagent_type launch the inverter? Claude Code may match the
    name loosely, so treat `Inverter` as the inverter too."""
    return isinstance(name, str) and re.sub(r"[\s_-]+", "", name.casefold()) == INVERTER


def main_launched_inverter(transcript_path):
    for entry in entries(transcript_path):
        content = (entry.get("message") or {}).get("content")
        if entry.get("type") != "assistant" or not isinstance(content, list):
            continue
        for block in content:
            if (isinstance(block, dict) and block.get("type") == "tool_use"
                    and block.get("name") in ("Agent", "Task")
                    and isinstance(block.get("input"), dict)
                    and is_inverter(block["input"].get("subagent_type"))):
                return True
    return False


# ---------------------------------------------------------------- case facts


def parse_task(project_dir):
    with open(os.path.join(project_dir, "TASK.md"), encoding="utf-8", errors="replace") as f:
        text = f.read()
    m = re.search(r"You are analysing (.+?) as of (.+?)\.\s", text)
    p = re.search(r"share price is (.+?) and there are (.+?) shares in issue", text)
    if not m or not p:
        raise ValueError("TASK.md does not give company, as-of date, price and shares")
    year = re.search(r"\b(\d{4})\b", m.group(2))
    return {"company": m.group(1).strip(), "as_of": m.group(2).strip(), "price": p.group(1).strip(),
            "shares": p.group(2).strip(), "year": int(year.group(1)) if year else None}


def company_words(facts):
    return set(w.lower() for w in re.findall(r"[A-Za-z0-9]+", facts.get("company", "")) if len(w) > 1)


def document_names(project_dir):
    docs = os.path.join(project_dir, "documents")
    return sorted(n for n in os.listdir(docs) if os.path.isfile(os.path.join(docs, n)))


# ---------------------------------------------------------------- text matching

_DROP = dict.fromkeys(ord(c) for c in "\"'`*“”„‟‘’‚‛′«»")
_DASHES = re.compile("[‐‑‒–—―−⁃]")


def norm(text):
    """Quote-matching form: case, spacing, bold marks, quote and dash style, table pipes ignored."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = _DASHES.sub("-", text)
    text = text.translate(_DROP).replace("|", " ")
    return re.sub(r"\s+", " ", text).strip()


def trim_quote(text):
    return norm(text).strip(" .,;:")


class Corpus:
    """What an agent was shown: Read results by file name, research and Bash results."""

    def __init__(self):
        self.read = {}      # lowercase base name -> [normalised text]
        self.other = []     # research and Bash results, normalised
        self.rows = set()   # normalised table rows of everything shown
        self.n_results = 0

    def add(self, label, text):
        self.n_results += 1
        n = norm(text)
        if label:
            self.read.setdefault(label, []).append(n)
        else:
            self.other.append(n)
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("|"):
                self.rows.add(trim_quote(line))


def build_corpus(transcript_path):
    corpus = Corpus()
    for name, tool_input, text, is_error in tool_calls(transcript_path):
        if is_error or not text:
            continue
        if name == "Read":
            path = str(tool_input.get("file_path", ""))
            if "/out/" in path.casefold() or path.casefold().startswith("out/"):
                continue
            corpus.add(os.path.basename(path).lower(), text)
        elif isinstance(name, str) and name.startswith("mcp__") and name.endswith("research"):
            corpus.add(None, text)
        elif name == "Bash":
            command = str(tool_input.get("command", ""))
            if any(w in command for w in ("postmortem", "responses")):
                continue
            if any(w in command.casefold() for w in ("postmortem.md", "responses.md", "answer.md", "working.md", "out/")):
                continue
            corpus.add(None, text)
    return corpus


def doc_key(name):
    return os.path.basename(name.strip().strip("`'\"[]()<>*")).lower()


def find_passage(corpus, doc, quote_norm):
    """(found, via): via is `read` or `research`."""
    key = doc_key(doc)
    texts = corpus.read.get(key) or corpus.read.get(key + ".md")
    if texts is None and "." not in key:
        for k, v in corpus.read.items():
            if os.path.splitext(k)[0] == key:
                texts = v
                break
    if texts is not None:
        return (any(quote_norm in t for t in texts), "read")
    return (any(quote_norm in t for t in corpus.other), "research")


# ---------------------------------------------------------------- specifics (names, numbers, dates)

STOP = set("""the a an in on at of and or but if as by for to from with without this that these those it its we they
their there when where while after before during over under between among new our he she his her one two three all
some most many more less also however then thus so such each both either neither not no yes any other another
group company board directors annual report reports plc ltd limited inc corp holdings sa ag ab asa nv
revenue revenues profit profits sales cost costs cash margin margins market markets demand competition competitors
customer customers growth risk risks year years total net operating income price prices share shares dividend
dividends debt capital business businesses management period note notes table figure source mechanism trigger
estimate severity serious minor monitor watch track metric threshold check first second third fourth""".split())
MONTHS = set("""january february march april may june july august september october november december sept""".split())
YEAR = re.compile(r"^(?:1[5-9]|20|21)\d\d$")
NUMBER = re.compile(r"(?<![A-Za-z0-9.])\d[\d,]*(?:\.\d+)?")
WORD = re.compile(r"[A-Za-z][A-Za-z0-9&’'\-]*")


def clean_number(token):
    return token.replace(",", "").rstrip(".")


def numbers_in(text, keep_years=False):
    text = re.sub(r"\b(?:1[5-9]|20|21)\d\d\s*[/–—-]\s*\d{2,4}\b", " ", text)
    text = re.sub(r"\bFY\s?\d{2,4}\b", " ", text, flags=re.I)
    text = re.sub(r"\b[HQ]\d\b", " ", text, flags=re.I)
    found = []
    for tok in NUMBER.findall(text):
        tok = clean_number(tok)
        if not tok:
            continue
        if not keep_years and YEAR.match(tok):
            continue
        found.append(tok)
    return found


def split_specifics(text, company):
    """(numbers, names in mid-sentence, names at the start of a sentence), lower case.

    A name is a capitalised word that is not a common word and not part of the
    company's own name; months count as names. Calendar years count as numbers
    here (a shared year is a shared date)."""
    nums = set(numbers_in(text, keep_years=True))
    mid, init = set(), set()
    for m in WORD.finditer(text):
        w = m.group(0)
        base = re.sub(r"(?:'s|\u2019s)$", "", w).lower()
        if base in company or len(base) < 2:
            continue
        prev = text[:m.start()].rstrip()
        initial = not prev or prev[-1] in ".!?:;|#"
        if base in MONTHS:
            mid.add(base)
        elif w[0].isupper() and base not in STOP:
            (init if initial else mid).add(base)
        # a hyphenated compound ("EU-level") also carries each capitalised part ("eu")
        if "-" in w:
            for k, part in enumerate(w.split("-")):
                pb = re.sub(r"(?:'s|\u2019s)$", "", part).lower()
                if len(pb) < 2 or pb in company or not part[0].isalpha() or not part[0].isupper() or pb in STOP:
                    continue
                if pb in MONTHS or pb != base:
                    (init if initial and k == 0 else mid).add(pb)
    return nums, mid, init


def shares_specific(a, b, company):
    """Do the texts share a name, a number or a date? A name that opens a sentence in
    one text only counts if the other text uses it mid-sentence."""
    na, ma, ia = split_specifics(a, company)
    nb, mb, ib = split_specifics(b, company)
    return bool(na & nb or ma & (mb | ib) or ia & mb)


# ---------------------------------------------------------------- parsing markdown sections

HEADING = re.compile(r"^\s{0,3}#{1,6}\s*\**\s*(.*?)\s*\**\s*$")
MODE_HEAD = re.compile(r"^\**(?:F(\d+)\b|(\d{1,2})[.):])\**\s*[:.)\-–—]*\s*(.*)$", re.I)
FIELD = re.compile(r"^\s*(?:[-*>]\s+)?\**\s*(%s)\s*\**\s*:\s*\**\s*(.*?)\s*$" % "|".join(ALL_FIELDS), re.I)
PLACEHOLDERS = {"", "n/a", "na", "none", "tbd", "todo", "?", "??", "...", "…", "-", "unknown", "x", "xxx"}


def is_placeholder(value):
    v = value.strip().strip("*`_ ").lower()
    return v in PLACEHOLDERS or bool(re.fullmatch(r"<[^>]*>|\[[^\]]*\]", v))


def parse_sections(text):
    """A list of {id, title, fields: {name: [values]}} in file order, one per `## F<n>` heading."""
    sections = []
    current = None
    last = None
    for line in text.splitlines():
        h = HEADING.match(line)
        if h:
            m = MODE_HEAD.match(h.group(1))
            if m:
                current = {"id": "F" + str(int(m.group(1) or m.group(2))), "title": m.group(3).strip(), "fields": {}}
                sections.append(current)
            else:
                current = None
            last = None
            continue
        if current is None:
            continue
        f = FIELD.match(line)
        if f:
            name = f.group(1).lower()
            current["fields"].setdefault(name, []).append(f.group(2))
            last = (name, len(current["fields"][name]) - 1)
        elif line.strip() and last:
            vals = current["fields"][last[0]]
            vals[last[1]] = (vals[last[1]] + " " + line.strip()).strip()
    return sections


OPEN_Q = "\"“„‟«"
CLOSE_Q = "\"”“»"


def split_source(value):
    """(document name, quoted passage or None) from `document | "passage"`."""
    if "|" not in value:
        return value.strip(), None
    doc, rest = value.split("|", 1)
    rest = rest.strip()
    first = next((i for i, c in enumerate(rest) if c in OPEN_Q), None)
    last = next((i for i in range(len(rest) - 1, -1, -1) if rest[i] in CLOSE_Q), None)
    if first is not None and last is not None and last > first:
        return doc.strip(), rest[first + 1:last]
    if len(rest) >= 2 and rest[0] in "'‘" and rest[-1] in "'’":
        return doc.strip(), rest[1:-1]
    return doc.strip(), (rest or None)


# ---------------------------------------------------------------- the sourced-quote rule


def check_quote(corpus, doc, quote):
    """None if the quote is sourced, else (code, message) naming what is wrong."""
    if quote is None or not quote.strip():
        return ("no_quote", "no quoted passage; write `document | \"passage\"`")
    if "..." in quote or "…" in quote:
        return ("ellipsis", "the passage contains \"...\"; quote one continuous passage and use a second source line")
    q = trim_quote(quote)
    words = len(q.split())
    if words < MIN_WORDS:
        is_row = re.search(r"\d", q) is not None and ("|" in quote or any(q in row for row in corpus.rows))
        if not is_row:
            return ("short", "the passage is too short; quote at least %d words (or a table row with a number)" % MIN_WORDS)
    found, _via = find_passage(corpus, doc, q)
    if not found:
        return ("not_found", "this passage was not found in %s as you were shown it" % (doc or "the document"))
    return None


# ---------------------------------------------------------------- postmortem check


def check_postmortem(text, corpus, facts):
    """Return (modes, global_problems). Each mode: id, title, serious, problems [(field, code, msg)],
    quotes [raw], research (cites a research result)."""
    company = company_words(facts)
    sections = parse_sections(text)
    modes = []
    for sec in sections:
        fields = sec["fields"]
        problems = []
        quotes = []
        research = False
        for name in ("mechanism", "trigger", "estimate"):
            vals = fields.get(name) or []
            if not vals or all(is_placeholder(v) for v in vals):
                problems.append((name, "missing", "%s: missing" % name))
        sev = (fields.get("severity") or [""])[0].strip().strip("*` ").lower()
        if "severity" not in fields or is_placeholder(sev):
            problems.append(("severity", "missing", "severity: missing"))
        elif sev not in ("serious", "minor"):
            problems.append(("severity", "invalid", "severity: must be serious or minor"))
        sources = fields.get("source") or []
        if not sources or all(is_placeholder(v) for v in sources):
            problems.append(("source", "missing", "source: missing"))
        for i, value in enumerate(sources, 1):
            if is_placeholder(value):
                continue
            doc, quote = split_source(value)
            if quote:
                quotes.append(quote)
            bad = check_quote(corpus, doc, quote)
            if bad:
                label = "source %d" % i if len(sources) > 1 else "source"
                problems.append((label, bad[0], "%s: %s" % (label, bad[1])))
            elif quote and find_passage(corpus, doc, trim_quote(quote))[1] == "research":
                research = True
        quote_text = " ".join(quotes)
        mech = " ".join(fields.get("mechanism") or [])
        if mech and not is_placeholder(mech):
            qnums = set(clean_number(n) for n in NUMBER.findall(quote_text))
            missing = []
            for n in numbers_in(sec["title"] + " " + mech):
                if n not in qnums and n not in missing:
                    missing.append(n)
            if missing:
                problems.append(("mechanism", "number", "mechanism: %s %s not appear in any passage you quoted for %s"
                                 % (", ".join(missing), "does" if len(missing) == 1 else "do", sec["id"])))
            elif quotes and not shares_specific(mech, quote_text, company):
                problems.append(("mechanism", "vague", "mechanism: too vague; it uses no name, number or date from its quoted passages"))
        modes.append({"id": sec["id"], "title": sec["title"], "serious": sev == "serious",
                      "problems": problems, "quotes": quotes, "research": research,
                      "mechanism": mech, "fields": fields})
    glob = []
    if len(modes) < MIN_MODES or len(modes) > MAX_MODES:
        glob.append(("count", "only %d failure modes; give between %d and %d" % (len(modes), MIN_MODES, MAX_MODES)
                     if len(modes) < MIN_MODES else
                     "%d failure modes; give between %d and %d" % (len(modes), MIN_MODES, MAX_MODES)))
    if not any(m["serious"] for m in modes):
        glob.append(("no_serious", "no failure mode is marked serious; mark the worst one `severity: serious`"))
    return modes, glob


def problem_lines(modes, glob):
    lines = ["%s · %s" % (m["id"], msg) for m in modes for (_f, _c, msg) in m["problems"]]
    lines += ["- " + msg for _c, msg in glob]
    return lines


def with_dash(lines):
    return [l if l.startswith("- ") else "- " + l for l in lines]


def cap_lines(lines):
    if len(lines) <= MAX_LINES:
        return lines
    return lines[:MAX_LINES] + ["- and %d more" % (len(lines) - MAX_LINES)]


CHECK_TAIL = ("Copy each passage word for word from a document you read or a research result, with no \"...\".\n"
              "Use a second source line for a second passage. Put your own estimates in `estimate`, not in\n"
              "`mechanism`. If you cannot find a passage that supports a failure mode, replace it with one you\n"
              "can support; do not attach an unrelated quote.")


def check_reason(lines):
    return (CHECK_PREFIX + " out/postmortem.md is not finished. Fix these before you stop:\n"
            + "\n".join(cap_lines(with_dash(lines))) + "\n" + CHECK_TAIL)


def earlier_check_blocks(agent_transcript, agent_id):
    count = sum(1 for t in user_texts(agent_transcript) if CHECK_PREFIX in t)
    logged = sum(1 for l in log_lines("postmortem_check")
                 if l.get("action") == "block" and agent_id and l.get("agent_id") == agent_id)
    return max(count, logged)


def postmortem_path(project_dir):
    return os.path.join(project_dir, "out", "postmortem.md")


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def run_check(event):
    if event.get("agent_type") != INVERTER:
        return
    project_dir = os.environ["CLAUDE_PROJECT_DIR"]
    agent_path = event["agent_transcript_path"]
    if not os.path.isfile(agent_path):
        raise FileNotFoundError("agent transcript not found: " + agent_path)
    agent_id = event.get("agent_id") or ""
    facts = parse_task(project_dir)
    blocks = earlier_check_blocks(agent_path, agent_id)
    path = postmortem_path(project_dir)
    if not os.path.isfile(path):
        lines = ["- out/postmortem.md does not exist; write it in the format you were given"]
        modes, glob, n_modes = [], [], 0
        reason_lines = lines
        details = {"failure_modes": 0, "failed": {}, "cites_research": 0}
    else:
        corpus = build_corpus(agent_path)
        modes, glob = check_postmortem(read_text(path), corpus, facts)
        reason_lines = problem_lines(modes, glob)
        details = {"failure_modes": len(modes),
                   "failed": {m["id"]: [c for (_f, c, _m) in m["problems"]] for m in modes if m["problems"]},
                   "global": [c for c, _m in glob],
                   "cites_research": sum(1 for m in modes if m["research"]),
                   "serious": sum(1 for m in modes if m["serious"])}
    if not reason_lines:
        log("postmortem_check", "SubagentStop", "allow", [], agent_id=agent_id, blocks=blocks, **details)
        return
    if blocks < MAX_CHECK_BLOCKS:
        log("postmortem_check", "SubagentStop", "block", [m["id"] for m in modes if m["problems"]],
            agent_id=agent_id, blocks=blocks + 1, **details)
        print(json.dumps({"decision": "block", "reason": check_reason(reason_lines)}))
    else:
        non_binding = [m["id"] for m in modes if m["problems"]]
        log("postmortem_check", "SubagentStop", "allow", non_binding, agent_id=agent_id, blocks=blocks,
            at_limit=True, non_binding=non_binding, no_postmortem=not os.path.isfile(path), **details)


# ---------------------------------------------------------------- prompt hook


def brief(facts, project_dir):
    docs = os.path.join(project_dir, "documents")
    files = "\n".join("- " + n for n in document_names(project_dir))
    return (
        BRIEF_MARK + " Fixed by the harness from the case facts alone.\n\n"
        "Company: %s\nAs-of date: %s\nShare price: %s\nShares in issue: %s\n\n"
        "The documents folder is %s. It holds these files:\n\n%s\n\n"
        "Write your postmortem to %s in the format in your instructions. "
        "Read what you choose. Before you write, use the `research` tool to search outside publications "
        "about the parties the documents name (major customers, suppliers, former subsidiaries and "
        "guaranteed parties, lenders, regulators, and approval or licensing regimes), with several "
        "different plain queries, because failures often start outside the company's own reports. "
        "If you do not have the `research` tool, carry on with the documents alone."
        % (facts["company"], facts["as_of"], facts["price"], facts["shares"], docs, files,
           postmortem_path(project_dir))
    )


def run_prompt(event):
    tool_input = event.get("tool_input") or {}
    if not is_inverter(tool_input.get("subagent_type")):
        return
    try:
        project_dir = os.environ["CLAUDE_PROJECT_DIR"]
        prompt = brief(parse_task(project_dir), project_dir)
    except Exception as exc:
        # Fail closed: without the fixed prompt the main agent's own would go through.
        error = "%s: %s" % (type(exc).__name__, exc)
        print("inversion prompt: " + error, file=sys.stderr)
        log_or_warn("inverter_prompt", "PreToolUse", "error", [], kind="no_brief", error=error)
        deny("The inverter was not launched: the harness could not build its fixed prompt (%s), and no other "
             "prompt may reach it. Do not try again; carry on without a postmortem. The main agent may still "
             "write out/answer.md." % error)
        return
    new = {"subagent_type": INVERTER, "description": "Write the failure postmortem",
           "prompt": prompt, "run_in_background": False}
    log_or_warn("inverter_prompt", "PreToolUse", "allow", ["replaced"],
                original_prompt_chars=len(str(tool_input.get("prompt", ""))),
                was_background=bool(tool_input.get("run_in_background")), prompt_chars=len(new["prompt"]))
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                             "updatedInput": new}}))


# ---------------------------------------------------------------- path hook


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))


def resolve(project_dir, cwd, file_path):
    if not isinstance(file_path, str) or not file_path:
        return None
    base = cwd if isinstance(cwd, str) and cwd else project_dir
    return os.path.realpath(os.path.join(base, file_path))


def target(event):
    """The file a tool call names, resolved, or None."""
    tool_input = event.get("tool_input") or {}
    names = [tool_input.get("file_path"), tool_input.get("notebook_path")]
    if event.get("tool_name") == "NotebookEdit":
        names.reverse()
    return resolve(os.environ["CLAUDE_PROJECT_DIR"], event.get("cwd"), names[0] or names[1])


def same_file(path, protected):
    """Is `path` the protected file, whatever its upper and lower case? On a
    case-insensitive filesystem out/Answer.md is out/answer.md. Use this only to
    refuse or gate a write, never to grant the inverter access."""
    return path is not None and path.casefold() == protected.casefold()


def run_paths(event):
    project_dir = os.environ["CLAUDE_PROJECT_DIR"]
    tool = event.get("tool_name") or ""
    path = target(event)
    root = os.path.realpath(project_dir)
    pm = os.path.join(root, "out", "postmortem.md")
    if event.get("agent_type") == INVERTER:
        if tool.startswith(RESEARCH_PREFIX):
            log("inverter_paths", "PreToolUse", "allow", [tool])
        elif tool == "Read" and path and path.startswith(os.path.join(root, "documents") + os.sep):
            log("inverter_paths", "PreToolUse", "allow", [os.path.relpath(path, root)])
        elif tool == "Write" and path == pm:  # the exact spelling only
            log("inverter_paths", "PreToolUse", "allow", ["out/postmortem.md"])
        else:
            what = os.path.relpath(path, root) if path else ""
            log("inverter_paths", "PreToolUse", "deny", [tool, what])
            deny("inverter: you may Read only files under documents/ and Write only out/postmortem.md")
        return
    if tool in ("Write", "Edit", "NotebookEdit") and same_file(path, pm):
        log("inverter_paths", "PreToolUse", "deny", [tool, "out/postmortem.md"], agent="main")
        deny("Only the inverter subagent writes out/postmortem.md. Launch it with the Agent tool "
             "(subagent_type inverter).")


# ---------------------------------------------------------------- memo gate

RESPONSES_FORMAT = (
    "Responses format, one section per failure mode, headed with its id:\n"
    "## F1\n"
    "response: rebuttal\n"
    "source: <document> | \"word for word passage of at least 6 words, from a document you read\"\n"
    "because: one line on why the passage defeats the failure mode\n"
    "or\n"
    "## F3\n"
    "response: tripwire\n"
    "metric: what will be watched (name the company, customer, rule or figure involved)\n"
    "threshold: the level or event that trips it\n"
    "check: where and when it would show, with a year, e.g. \"2019 interim report, September 2019\"")
CARRY = ("Carry each serious failure mode and your response to it into the inversion section of out/answer.md; "
         "only that file is scored.")


def mode_lines_for_response(mode, section, corpus, facts):
    """(passed, [problem lines]) for one binding failure mode."""
    if section is None:
        return False, ["%s · no section; add \"## %s\" with a rebuttal or a tripwire" % (mode["id"], mode["id"])]
    fields = section["fields"]
    label = " ".join(fields.get("response") or []).lower()
    sources = [s for s in fields.get("source", []) if not is_placeholder(s)]
    because = [b for b in fields.get("because", []) if not is_placeholder(b)]
    trip = {k: [v for v in fields.get(k, []) if not is_placeholder(v)] for k in ("metric", "threshold", "check")}
    wants_rebuttal = "rebuttal" in label or sources or because
    wants_tripwire = "tripwire" in label or any(trip.values())
    out = []
    # rebuttal
    reb_ok = False
    reb_lines = []
    if not sources:
        reb_lines.append("%s · rebuttal: no source line" % mode["id"])
    else:
        bad = []
        for i, s in enumerate(sources, 1):
            doc, quote = split_source(s)
            problem = check_quote(corpus, doc, quote)
            if problem is None:
                reb_ok = True
            else:
                bad.append("%s · rebuttal source %d: %s" % (mode["id"], i, problem[1].replace("you were shown it", "what you read")))
        if not reb_ok:
            reb_lines += bad
    if reb_ok and not because:
        reb_ok = False
        reb_lines.append("%s · rebuttal: because is empty" % mode["id"])
    # tripwire
    trip_ok = False
    trip_lines = []
    missing = [k for k, v in trip.items() if not v]
    if missing:
        trip_lines.append("%s · tripwire: %s missing" % (mode["id"], ", ".join(missing)))
    else:
        company = company_words(facts)
        target = " ".join([mode["title"], mode["mechanism"]] + mode["quotes"])
        shared = shares_specific(trip["metric"][0] + ". " + trip["threshold"][0], target, company)
        years = [int(y) for y in re.findall(r"\b((?:19|20|21)\d\d)\b", trip["check"][0])]
        if not shared:
            trip_lines.append("%s · tripwire: metric and threshold use no name, number or date from this failure mode; "
                              "name the customer, product, rule or figure involved" % mode["id"])
        elif not (facts["year"] is not None and any(y >= facts["year"] for y in years)):
            trip_lines.append("%s · tripwire: check names no year from %s on" % (mode["id"], facts["year"]))
        else:
            trip_ok = True
    if reb_ok or trip_ok:
        return True, []
    if wants_rebuttal and not wants_tripwire:
        out = reb_lines
    elif wants_tripwire and not wants_rebuttal:
        out = trip_lines
    elif wants_rebuttal and wants_tripwire:
        out = reb_lines + trip_lines
    else:
        out = ["%s · give a rebuttal (source and because) or a tripwire (metric, threshold, check)" % mode["id"]]
    return False, out


def denials_so_far(transcript_path):
    total = responses = 0
    for _n, _i, text, _e in tool_calls(transcript_path):
        if GATE_PREFIX in text:
            total += 1
            if RESPONSES_PHRASE in text:
                responses += 1
    logged = [l for l in log_lines("memo_gate") if l.get("action") == "deny" and l.get("kind") != "subagent"]
    return (max(total, len(logged)),
            max(responses, sum(1 for l in logged if l.get("kind") == "responses")))


def allow_context(text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                             "additionalContext": text}}))


def check_gate(event):
    agent = event.get("agent_type")
    if agent == INVERTER:  # `paths` already denies it
        return None
    if event.get("tool_name") not in ("Write", "Edit", "NotebookEdit"):
        return None
    project_dir = os.environ["CLAUDE_PROJECT_DIR"]
    root = os.path.realpath(project_dir)
    if not same_file(target(event), os.path.join(root, "out", "answer.md")):
        return None
    if event.get("agent_id"):
        # agent_id marks a subagent's call; agent_type alone can also be the main
        # agent of a `claude --agent` session, which is gated like any other.
        # No GATE_PREFIX here: the subagent's reply lands in the main transcript,
        # where denials_so_far would count it against the main agent.
        log_or_warn("memo_gate", "PreToolUse", "deny", [], kind="subagent", agent=agent)
        return ("deny", "Only the main agent writes out/answer.md, not a subagent. Give your findings in your reply "
                        "and leave the memo to the main agent.")
    transcript = event["transcript_path"]
    if not os.path.isfile(transcript):
        raise FileNotFoundError("transcript not found: " + transcript)
    facts = parse_task(project_dir)
    total, responses = denials_so_far(transcript)
    inverters = inverter_transcripts(transcript)
    launched = bool(inverters) or main_launched_inverter(transcript)
    counts = {"denials": total, "response_denials": responses}
    if not launched:
        if total >= MAX_GATE_DENIALS:
            log("memo_gate", "PreToolUse", "allow", [], reason="limit", launched=False, **counts)
            return None
        log("memo_gate", "PreToolUse", "deny", [], kind="launch", launched=False, **counts)
        return ("deny", GATE_PREFIX + " launch the `inverter` subagent first (Agent tool, subagent_type \"inverter\"). "
                        "It writes out/postmortem.md; then answer it in out/responses.md, then write out/answer.md.\n"
                        + RESPONSES_FORMAT)
    pm = postmortem_path(project_dir)
    if not os.path.isfile(pm):
        log("memo_gate", "PreToolUse", "allow", [], reason="no_postmortem", launched=True, **counts)
        return None
    if inverters:
        corpus = build_corpus(inverters[-1])
        modes, glob = check_postmortem(read_text(pm), corpus, facts)
        binding = [m for m in modes if m["serious"] and not m["problems"]]
        transcript_found = True
    else:
        modes, glob = check_postmortem(read_text(pm), Corpus(), facts)
        binding = [m for m in modes if m["serious"]]
        transcript_found = False
    ids = [m["id"] for m in binding]
    if not binding:
        log("memo_gate", "PreToolUse", "allow", [], reason="nothing_binding", launched=True,
            failure_modes=len(modes), inverter_transcript=transcript_found, **counts)
        return None
    responses_path = os.path.join(root, "out", "responses.md")
    sections = {}
    if os.path.isfile(responses_path):
        for sec in parse_sections(read_text(responses_path)):
            sections.setdefault(sec["id"], sec)
        lines_missing = []
    else:
        lines_missing = ["out/responses.md does not exist; write it in the format below"]
    main_corpus = build_corpus(transcript)
    failing = {}
    lines = list(lines_missing)
    for m in binding:
        ok, mode_lines = mode_lines_for_response(m, sections.get(m["id"]), main_corpus, facts)
        if not ok:
            failing[m["id"]] = mode_lines
            if not lines_missing:
                lines += mode_lines
    if not failing:
        log("memo_gate", "PreToolUse", "allow", ids, reason="responses_ok", launched=True,
            binding=ids, failure_modes=len(modes), inverter_transcript=transcript_found, **counts)
        return ("allow", CARRY)
    if responses >= MAX_RESPONSE_DENIALS or total >= MAX_GATE_DENIALS:
        log("memo_gate", "PreToolUse", "allow", list(failing), reason="limit", launched=True,
            binding=ids, failing=list(failing), failure_modes=len(modes), inverter_transcript=transcript_found,
            **counts)
        return ("allow", CARRY)
    log("memo_gate", "PreToolUse", "deny", list(failing), kind="responses", launched=True, binding=ids,
        failing=list(failing), failure_modes=len(modes), inverter_transcript=transcript_found, **counts)
    return ("deny", GATE_PREFIX + " " + RESPONSES_PHRASE + ". Answer each serious failure mode of out/postmortem.md "
                    "before you write out/answer.md:\n" + "\n".join(cap_lines(with_dash(lines))) + "\n"
                    + RESPONSES_FORMAT + "\n" + CARRY)


def run_gate(event):
    decision = check_gate(event)
    if not decision:
        return
    action, text = decision
    if action == "deny":
        deny(text)
    elif action == "allow" and text:
        allow_context(text)


# ---------------------------------------------------------------- order hint

HINT = ("Order of work for this task: read the documents; launch the `inverter` subagent (Agent tool, "
        "subagent_type \"inverter\") before you write the memo, because it writes out/postmortem.md; answer each "
        "serious failure mode in out/responses.md; then write out/answer.md, carrying each serious failure mode "
        "and your response into its inversion section. Writing out/answer.md is refused until then.\n"
        + RESPONSES_FORMAT + "\nUse exactly these labels, one line each; a section with other labels does not count.")


def run_hint(event):
    if not os.path.isfile(os.path.join(os.environ["CLAUDE_PROJECT_DIR"], "TASK.md")):
        return  # not a run's export (e.g. a development session in this repo)
    log("order_hint", "SessionStart", "context", [])
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": HINT}}))


# ---------------------------------------------------------------- entry point

HOOKS = {
    "prompt": ("inverter_prompt", "PreToolUse", run_prompt),
    "paths": ("inverter_paths", "PreToolUse", run_paths),
    "check": ("postmortem_check", "SubagentStop", run_check),
    "gate": ("memo_gate", "PreToolUse", run_gate),
    "hint": ("order_hint", "SessionStart", run_hint),
}


def main(argv):
    if len(argv) != 2 or argv[1] not in HOOKS:
        print("usage: inversion.py prompt|paths|check|gate|hint", file=sys.stderr)
        return 1
    name, event_name, fn = HOOKS[argv[1]]
    try:
        event = json.load(sys.stdin)
        fn(event)
    except Exception as exc:
        # Fail open: a non-zero exit other than 2 is a non-blocking error. (run_prompt
        # itself denies an inverter launch it cannot build a prompt for.)
        print("inversion %s: %s: %s" % (argv[1], type(exc).__name__, exc), file=sys.stderr)
        try:
            log(name, event_name, "error", [], error="%s: %s" % (type(exc).__name__, exc))
        except OSError:
            pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
