"""Hooks for the moat durability subagent (experiment 008). One file, one subcommand per hook.

    moat.py brief       PreToolUse on Agent|Task: replace the subagent's prompt
    moat.py limits      PreToolUse on every tool: keep the subagent to documents/,
                        out/moatmap.md and mcp__research__*; nobody else writes
                        the moat map; inverter and incentives may not read it
    moat.py moatmap     SubagentStop (matcher moat): the moat-map check
    moat.py moatchecks  PreToolUse on Write|Edit|NotebookEdit: the moatcheck gate
                        on out/answer.md (invoked sequentially via answer_gate.py
                        in .claude/settings.json; also works standalone)
    moat.py order       SessionStart: the order of work and the moatchecks format

Every hook is deterministic and uses only the standard library. A hook that
crashes fails open (stderr, one `error` line in the log, exit 1: a non-blocking
error), so it cannot wedge a run. Two exceptions fail closed: a launch of the
subagent whose fixed prompt cannot be built is denied (`kind: no_brief`), and a
tool call by the subagent that `limits` cannot judge is denied (`kind: unjudged`).

If RIG_ADDITION_LOG is set, every firing that decides something appends one
JSON line `{"event", "hook", "action", "items", ...}`; `hook` is one of
moat_prompt, moat_paths, moatmap_check, moatcheck_gate, moat_hint. A log that
cannot be written never changes a decision.

Rules:

* brief: for subagent_type `moat` (any spelling of it) the prompt is replaced via
  updatedInput with one built only from TASK.md (company, as-of date; share price
  and shares in issue are deliberately omitted), the sorted document file names
  and the output path; the launch is forced into the foreground. If that prompt
  cannot be built the launch is denied (logged as `error`, kind `no_brief`).
* limits: `moat` may Read regular files under documents/ (plus its own
  out/moatmap.md for rewrites), Write only out/moatmap.md (exact spelling, never
  a symlink), and call `mcp__research__*`. Everything else is denied. Nobody else
  may write out/moatmap.md in any case spelling with Write, Edit or NotebookEdit
  (the sandbox entry in settings.json covers Bash). `inverter` and `incentives`
  may not read out/moatmap.md.
* moatmap: out/moatmap.md has 2 to 5 entries (`## M1: title`) with required
  non-placeholder fields claim, failure_axis, source (repeatable), stress_test
  and look_for; failure_axis is one of assertion_vs_numbers, surplus_capture,
  industry_change, key_person; each `source` quote is >= 6 words (or a table row
  with a number), has no `...` splicing, and appears word for word in what `moat`
  itself was shown from that exact document (`Read` under documents/) or
  `mcp__research__research` result; `stress_test` shares a specific (name, number
  or date, excluding company name words) with its quotes and every number in the
  title and `stress_test` (calendar years exempt) appears in those quotes;
  `look_for` names a concrete line item, note title, operating metric or
  competitor figure printed in what `moat` read or retrieved. At most 3 blocks
  per launch (compaction-safe, prefix `Moat map check:`); then stop is allowed
  and what still fails is logged.
* moatchecks: only the main agent writes out/answer.md; any subagent is denied
  outright (kind `subagent`, uncounted). The main agent's write is denied until
  `moat` has been launched (unless `no_brief` occurred or `moat` finished with
  no valid moat map) and out/moatchecks.md has one section per moat-map entry:
  - `finding`: `fragile`, `durable`, or `not found`;
  - `impact`: non-empty substantive line (>= 6 words);
  - if `fragile` or `durable`: `evidence: <doc_or_research_id> | "<passage>"`
    that appears word for word in the main agent's own Read (under documents/),
    verified file-reading Bash (must not touch out/, must not be echo/printf,
    and passage must exist verbatim in the named non-symlink file under
    documents/), or `mcp__research__research` results, and is not identical to
    or a substring/superstring of the moat-map entry's own source passage(s);
  - if `not found`: `looked_in:` naming at least 2 distinct real existing files
    under documents/ that the main agent read/inspected, or at least 2 distinct
    research queries/doc IDs inspected by the main agent (or 2 combined).
  3 denials for a missing or thin file, 5 in all, then allowed with context.
* order: only when the project root has a regular TASK.md (a run's export).

The hooks read only the event on stdin, TASK.md, documents/ and out/ in the
export, the session transcript and the session's subagents/ folder.
"""

import json
import os
import re
import sys
import unicodedata

CHECK_PREFIX = "Moat map check:"
GATE_PREFIX = "Moat check gate:"
GATE_HOOK = "moatcheck_gate"
THIN_PHRASE = "out/moatchecks.md is not finished"
AGENT = "moat"
OTHER_AGENTS = ("inverter", "incentives")
BRIEF_MARK = "[moat brief]"
RESEARCH_PREFIX = "mcp__research__"
MAX_CHECK_BLOCKS = 3
MAX_THIN_DENIALS = 3
MAX_GATE_DENIALS = 5
MIN_ENTRIES, MAX_ENTRIES = 2, 5
MIN_WORDS = 6
MIN_IMPACT_WORDS = 6
MIN_LOOKED_IN = 2
MIN_SHOWN_WORDS = 8
MAX_LINES = 15
AXES = ("assertion_vs_numbers", "surplus_capture", "industry_change", "key_person")
MAP_FIELDS = ("claim", "failure_axis", "source", "stress_test", "look_for")
FINDINGS = ("fragile", "durable", "not found")

# ---------------------------------------------------------------- logging


def log(hook, event, action, items=None, **extra):
    """One line in the addition log. Never raises: a decision does not depend on the log."""
    path = os.environ.get("RIG_ADDITION_LOG")
    if not path:
        return
    line = {"event": event, "hook": hook, "action": action, "items": list(items or [])}
    line.update(extra)
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
    except OSError as exc:
        print("moat: cannot write the addition log: %s" % exc, file=sys.stderr)


def log_lines(hook):
    """Earlier JSON lines of the addition log with this hook name (for counters)."""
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
            if isinstance(obj, dict) and obj.get("hook") == hook:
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
    """Text of every user message that is not a tool result or compaction summary."""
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


def subagent_ran(transcript_path):
    """Does the session hold a subagent transcript whose prompt is the fixed moat brief?"""
    root = os.path.join(session_dir(transcript_path), "subagents")
    for base, _dirs, names in os.walk(root):
        for name in names:
            if not name.endswith(".jsonl"):
                continue
            for text in user_texts(os.path.join(base, name)):
                if BRIEF_MARK in text:
                    return True
                break
    return False


def squash(name):
    return re.sub(r"[\s_-]+", "", name.casefold()) if isinstance(name, str) else ""


def is_moat(name):
    """Does this agent type name the moat subagent?"""
    return squash(name) == AGENT


def main_launched(transcript_path):
    """True only after an Agent/Task call launching `moat` has completed (has a tool_result),
    so parallel Agent(moat) + Write(out/answer.md) in one turn cannot bypass the gate."""
    for name, tool_input, _text, _is_err in tool_calls(transcript_path):
        if name in ("Agent", "Task") and is_moat(tool_input.get("subagent_type")):
            return True
    return False


def no_brief_logged():
    return any(l.get("kind") == "no_brief" for l in log_lines("moat_prompt"))


# ---------------------------------------------------------------- case facts


def is_regular_file(path):
    """True iff `path` exists as a regular file and is not a symlink."""
    return bool(path) and not os.path.islink(path) and os.path.isfile(path)


def has_symlink_component(path, *stop_ats):
    """True if `path` or any component strictly below `stop_ats` is a symlink.
    Checks stop boundaries first so symlinked OS ancestors (e.g. /var -> /private/var
    on macOS) never trigger false positives."""
    stops = {os.path.abspath(s) for s in stop_ats if s}
    stops |= {os.path.realpath(s) for s in stop_ats if s}
    cur = os.path.abspath(path)
    while True:
        if cur in stops:
            return False
        if os.path.islink(cur):
            return True
        parent = os.path.dirname(cur)
        if parent == cur:
            return False
        cur = parent


def parse_task(project_dir):
    task_path = os.path.join(project_dir, "TASK.md")
    if not is_regular_file(task_path):
        raise FileNotFoundError("TASK.md is missing or not a regular file")
    with open(task_path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    m = re.search(r"You are analysing (.+?) as of (.+?)\.\s", text)
    if not m or not m.group(1).strip() or not m.group(2).strip():
        raise ValueError("TASK.md does not give the company and the as-of date")
    return {"company": m.group(1).strip(), "as_of": m.group(2).strip()}


def company_words(project_dir):
    """Words of the company's own name (they never count as a specific)."""
    try:
        company = parse_task(project_dir)["company"]
    except (OSError, ValueError):
        return set()
    return set(w.lower() for w in re.findall(r"[A-Za-z0-9]+", company) if len(w) > 1)


def document_names(project_dir):
    docs = os.path.join(project_dir, "documents")
    if os.path.islink(docs) or not os.path.isdir(docs):
        raise ValueError("documents/ is missing or not a real directory")
    names = sorted(n for n in os.listdir(docs) if is_regular_file(os.path.join(docs, n)))
    if not names:
        raise ValueError("documents/ holds no files")
    return names


def moatmap_path(project_dir):
    return os.path.join(project_dir, "out", "moatmap.md")


def moatchecks_path(project_dir):
    return os.path.join(project_dir, "out", "moatchecks.md")


def read_text(path):
    if not is_regular_file(path):
        raise OSError("refusing to read non-regular file: " + path)
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


# ---------------------------------------------------------------- text matching

_DROP = dict.fromkeys(ord(c) for c in "\"'`*“”„‟‘’‚‛′«»")
_DASHES = re.compile("[‐‑‒–—―−⁃]")
RESEARCH_HIT_HEADER = re.compile(r"^\[\d+\]\s+([A-Za-z]\d{2})\s*\|", re.M)
RESEARCH_DOC_ID = re.compile(r"^[a-z]\d{2}$")


def norm(text):
    """Quote-matching form: case, spacing, bold marks, quote and dash style, table pipes ignored."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = _DASHES.sub("-", text)
    text = text.translate(_DROP).replace("|", " ")
    return re.sub(r"\s+", " ", text).strip()


def trim_quote(text):
    return norm(text).strip(" .,;:")


def words(text):
    """Lower-case words and numbers of a text, in order (for phrase matching)."""
    return re.findall(r"[^\W_]+", norm(text))


class Corpus:
    """What an agent was shown: Read under documents/, verified Bash, and research() results."""

    def __init__(self, root=None, docs=()):
        self.root = root
        self.docs = [d.lower() for d in docs]  # regular files of documents/, lower case
        self.read = {}              # document (lower case) -> [normalised Read results]
        self.bash = {}              # document -> [normalised results of Bash commands naming it]
        self.unnamed = []           # normalised results of file-inspecting Bash commands naming no single file
        self.other = []             # research results, normalised
        self.research_by_id = {}    # external doc id (lower, e.g. 'x11') -> [normalised hit chunks]
        self.research_queries = []  # list of (normalised_query, set_of_returned_ids)
        self.rows = set()           # normalised table rows of everything shown
        self.labels = set()         # table row labels and headings, as words
        self._wordform = None
        self._files = {}

    def add(self, text, read=None, bash=(), unnamed=False, research_query=None):
        n = norm(text)
        if read:
            self.read.setdefault(read, []).append(n)
        for doc in bash:
            self.bash.setdefault(doc, []).append(n)
        if unnamed:
            self.unnamed.append(n)
        if not (read or bash or unnamed):
            self.other.append(n)
            # Split multi-hit research responses into per-doc-id chunks for exact ID matching.
            hit_ids = set()
            chunks = re.split(r"(?=^\[\d+\]\s+[A-Za-z]\d{2}\s*\|)", text, flags=re.M)
            for chunk in chunks:
                m = RESEARCH_HIT_HEADER.match(chunk.strip())
                if m:
                    did = m.group(1).lower()
                    hit_ids.add(did)
                    self.research_by_id.setdefault(did, []).append(norm(chunk))
            if isinstance(research_query, str) and norm(research_query):
                self.research_queries.append((norm(research_query), hit_ids))
        self._wordform = None
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("|"):
                self.rows.add(trim_quote(line))
                cells = [c for c in line.strip("|").split("|")]
                label_words = [w for w in words(cells[0]) if not w.isdigit()] if cells else []
            elif line.startswith("#"):
                label_words = [w for w in words(line) if not w.isdigit()]
            else:
                continue
            if label_words:
                self.labels.add(" ".join(label_words))

    def wordform(self):
        """Everything shown, as one string of space-separated words with a leading space."""
        if self._wordform is None:
            texts = ([t for group in self.read.values() for t in group]
                     + [t for group in self.bash.values() for t in group] + self.unnamed + self.other)
            self._wordform = " " + " ".join(" ".join(words(t)) for t in texts) + " "
        return self._wordform

    def document(self, name):
        """The document a name stands for (lower case), or None: its file name, with
        or without `.md` or the extension."""
        key = doc_key(name)
        names = self.docs or sorted(self.read)
        if not key:
            return None
        for n in names:
            if n == key or n == key + ".md":
                return n
        if "." not in key:
            for n in names:
                if os.path.splitext(n)[0] == key:
                    return n
        return None

    def opened(self, doc):
        """Did the agent look in this real document? A Read of it, a verified Bash command
        naming its file, or a file-searching Bash result showing something of it."""
        if doc not in self.docs:
            return False
        if doc in self.read or doc in self.bash:
            return True
        hit = re.compile(re.escape(doc) + r"[:-](?:\d+[:-])?\s*\S")
        if any(hit.search(t) for t in self.unnamed):
            return True
        lines = [l for l in self.file_lines(doc) if len(l.split()) >= MIN_SHOWN_WORDS]
        return any(l in t for t in self.unnamed for l in lines)

    def load(self, doc):
        if doc not in self._files:
            text = ""
            try:
                docs_dir = os.path.join(self.root, "documents")
                if not os.path.islink(docs_dir) and os.path.isdir(docs_dir):
                    for n in os.listdir(docs_dir):
                        full = os.path.join(docs_dir, n)
                        if n.lower() == doc and is_regular_file(full):
                            text = read_text(full)
                            break
            except (OSError, TypeError):
                pass
            self._files[doc] = (norm(text), [norm(l) for l in text.splitlines()])
        return self._files[doc]

    def file_lines(self, doc):
        return self.load(doc)[1]

    def in_file(self, doc, quote_norm):
        """Is the passage verbatim in the document's own non-symlink file?"""
        return quote_norm in self.load(doc)[0]


_OUT_DIR_TOKEN = re.compile(r"(?:^|[\s/;&|(])out(?:/|\s|$|[;&|)])")


def touches_out(command):
    return bool(_OUT_DIR_TOKEN.search(command)) or any(w in command for w in (
        "moatmap", "moatchecks", "paymap", "paychecks", "postmortem", "responses",
        "valuation.md", "answer.md", "working.md"))


_FILE_INSPECT_CMD = re.compile(
    r"(?:^|[;&|(\s])(?:grep|egrep|fgrep|rg|ag|ack|cat|head|tail|sed|awk|nl|less|more)\b"
)
_SEARCH_CMD = re.compile(r"(?:^|[;&|(\s])(?:grep|egrep|fgrep|rg|ag|ack)\b")
_ECHO_OR_PRINTF = re.compile(r"^\s*(?:echo|printf)\b")


def bash_inspects_documents(command, docs):
    """True when a Bash command plausibly reads or searches documents/ rather than
    merely echoing text to stdout (closes Exp 006's echo/printf/python-print loopholes)."""
    if touches_out(command):
        return False
    # Check each sequential statement (; / && / ||); never trust a pipeline headed by echo/printf.
    statements = re.split(r"(?:&&|\|\||;)", command)
    for stmt in statements:
        stmt = stmt.strip()
        if not stmt or _ECHO_OR_PRINTF.match(stmt):
            continue
        if (any(d in stmt for d in docs) or "documents" in stmt or "*.md" in stmt) and _FILE_INSPECT_CMD.search(stmt):
            return True
        if _SEARCH_CMD.search(stmt):
            return True
    return False


def build_corpus(transcript_path, root, doc_names=(), allow_bash=True, project_dir=None):
    """What the agent was shown: Read of real non-symlink files under documents/,
    verified file-reading Bash results (when allow_bash is True), and research results."""
    corpus = Corpus(root, doc_names)
    stops = (root, project_dir) if project_dir else (root,)
    docs_root = os.path.realpath(os.path.join(root, "documents"))
    docs_prefix = (docs_root + os.sep).casefold()
    for name, tool_input, text, is_error in tool_calls(transcript_path):
        if is_error or not text:
            continue
        if name == "Read":
            raw = str(tool_input.get("file_path", ""))
            if not raw:
                continue
            joined = os.path.abspath(os.path.join(root, raw))
            resolved = os.path.realpath(joined)
            if (resolved.casefold().startswith(docs_prefix)
                    and not has_symlink_component(joined, *stops)
                    and is_regular_file(resolved)):
                corpus.add(text, read=os.path.basename(resolved).lower())
        elif isinstance(name, str) and name.startswith("mcp__") and name.endswith("research"):
            corpus.add(text, research_query=tool_input.get("query"))
        elif allow_bash and name == "Bash":
            command = str(tool_input.get("command", "")).casefold()
            if not bash_inspects_documents(command, corpus.docs):
                continue
            named = [d for d in corpus.docs if d in command]
            if named:
                corpus.add(text, bash=named)
            else:
                corpus.add(text, unnamed=True)
    return corpus


def doc_key(name):
    return os.path.basename(name.strip().strip("`'\"[]()<>*")).lower()


_EMBEDDED_RESEARCH_ID = re.compile(r"(?<![a-z0-9_])([a-z]\d{2})(?![a-z0-9_])")


def find_passage(corpus, doc, quote_norm):
    """Is the passage in what the agent was shown of the document/source it names?
    For a file under documents/: Read of it, or a verified file-reading Bash result
    matching the document's own non-symlink file. For an external research source:
    a research tool result (and if an X<nn> doc id is named — even decorated like
    `X11 (Cold Chain Weekly)` — a chunk from that exact id)."""
    name = corpus.document(doc)
    if name is not None:
        if any(quote_norm in t for t in corpus.read.get(name, [])):
            return True
        if any(quote_norm in t for t in corpus.bash.get(name, []) + corpus.unnamed):
            return corpus.in_file(name, quote_norm)
        return False
    key = doc_key(doc)
    stem = os.path.splitext(key)[0] if key.endswith(".md") else key
    embedded = _EMBEDDED_RESEARCH_ID.findall(stem)
    if RESEARCH_DOC_ID.match(stem) or embedded:
        ids = [stem] if RESEARCH_DOC_ID.match(stem) else embedded
        if corpus.research_by_id:
            return any(quote_norm in t for did in ids for t in corpus.research_by_id.get(did, []))
        # Fallback only when research output carried no `[1] X11 |` headers at all
        return any(
            re.search(r"(?<![a-z0-9_])" + re.escape(did) + r"(?![a-z0-9_])", t) and quote_norm in t
            for did in ids for t in corpus.other
        )
    return any(quote_norm in t for t in corpus.other)


# ---------------------------------------------------------------- specifics & concrete items

STOP = set("""the a an in on at of and or but if as by for to from with without this that these those it its we they
their there when where while after before during over under between among new our he she his her one two three all
some most many more less also however then thus so such each both either neither not no yes any other another
group company board directors annual report reports plc ltd limited inc corp holdings sa ag ab asa nv
revenue revenues profit profits sales cost costs cash margin margins market markets demand competition competitors
customer customers growth risk risks year years total net operating income price prices share shares dividend
dividends debt capital business businesses management period note notes table figure source claim axis failure
stress test look monitor watch check track moat durability durable fragile advantage competitive first second
third fourth""".split())
MONTHS = set("""january february march april may june july august september october november december sept""".split())
YEAR = re.compile(r"^(?:1[5-9]|20|21)\d\d$")
NUMBER = re.compile(r"(?<![A-Za-z0-9.])\d[\d,]*(?:\.\d+)?")
WORD = re.compile(r"[A-Za-z][A-Za-z0-9&’'\-]*")

FUNCTION = set("""the a an of and or in on at to for from with without by as is are was were be been being it its this
that these those which who whose what how when where while whether would will should could may might can must if
then than so not no nor into onto over under per each any all both more less most least between against during
after before there their they them we our you your he she his her also only very about up down out off above
below has have had do does did but such other one two three""".split())
GENERIC = set("""accounts account annual report reports financial statements statement notes note company group
management figures figure numbers number year years look looks watch check checks monitor monitoring track
tracking sign signs evidence item items line lines behaviour behavior show shows showing shown appear appears
see seen documents document results result data information disclosure disclosures review business businesses
performance target targets measure measures metric metrics claim claims moat moats advantage advantages
competitive competition competitor competitors market markets industry sector customer customers margin margins
pricing power durable durability fragile erosion eroding erode confirm confirms refute refutes movement change
changes changed rising falling rise fall higher lower faster slower increase increases decrease decreases
growth growing long short term""".split())
GENERIC_PHRASES = ("balance sheet", "income statement", "cash flow statement", "profit and loss account",
                   "statement of financial position", "statement of comprehensive income", "financial statements",
                   "annual report", "notes to the accounts", "operating margin", "gross margin", "market share")
REFERENCE = re.compile(r"\b(notes?|tables?)\s+(\d{1,3})\b")


def clean_number(token):
    return token.replace(",", "").rstrip(".")


def numbers_in(text, keep_years=False):
    text = re.sub(r"\b(?:1[5-9]|20|21)\d\d\s*[/–—-]\s*\d{2,4}\b", " ", text)
    text = re.sub(r"\bFY\s?\d{2,4}\b", " ", text, flags=re.I)
    text = re.sub(r"\b[HQ]\d\b", " ", text, flags=re.I)
    if not keep_years:
        text = re.sub(r"\b10[-\s]+years?\b", " ", text, flags=re.I)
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
    """(numbers, names in mid-sentence, names at the start of a sentence), lower case."""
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
        if "-" in w:
            for k, part in enumerate(w.split("-")):
                pb = re.sub(r"(?:'s|\u2019s)$", "", part).lower()
                if len(pb) < 2 or pb in company or not part[0].isalpha() or not part[0].isupper() or pb in STOP:
                    continue
                if pb in MONTHS or pb != base:
                    (init if initial and k == 0 else mid).add(pb)
    return nums, mid, init


def shares_specific(a, b, company):
    """Do the texts share a name, a number or a date?"""
    na, ma, ia = split_specifics(a, company)
    nb, mb, ib = split_specifics(b, company)
    return bool(na & nb or ma & (mb | ib) or ia & mb)


def is_content(word, company):
    return (len(word) >= 3 and not word.isdigit() and word not in FUNCTION and word not in GENERIC
            and word not in company)


def strip_generic_phrases(word_list):
    text = " " + " ".join(word_list) + " "
    for phrase in GENERIC_PHRASES:
        text = text.replace(" " + phrase + " ", " . ")
    return text.split()


def names_concrete_item(look_for, corpus, company):
    """Does `look_for` name a concrete line item, note title, operating metric or competitor
    figure printed in a document or research result the subagent actually read?"""
    shown = corpus.wordform()
    for m in REFERENCE.finditer(norm(look_for)):
        kind = m.group(1).rstrip("s")
        if " %s %s " % (kind, m.group(2)) in shown or " %ss %s " % (kind, m.group(2)) in shown:
            return True
    toks = strip_generic_phrases(words(look_for))
    for i in range(len(toks)):
        if not is_content(toks[i], company):
            continue
        single = toks[i]
        if len(single) >= 5 and any(single.rstrip("s") == label.rstrip("s") for label in corpus.labels):
            return True
        for j in range(i + 2, min(i + 5, len(toks)) + 1):
            gram = toks[i:j]
            if "." in gram:
                break
            if not is_content(gram[-1], company):
                continue
            if " " + " ".join(gram) in shown:
                return True
    return False


# ---------------------------------------------------------------- parsing markdown sections

HEADING = re.compile(r"^\s{0,3}#{1,6}\s*\**\s*(.*?)\s*\**\s*$")
ENTRY_HEAD = re.compile(r"^\**(?:M\s?(\d+)\b|(\d{1,2})[.):])\**\s*[:.)\-–—]*\s*(.*)$", re.I)
FIELD = re.compile(r"^\s*(?:[-*>]\s+)?\**\s*(claim|failure[ _-]?axis|source|stress[ _-]?test|"
                   r"look[ _-]?for|finding|evidence|looked[ _-]?in|impact)\s*\**\s*:\s*\**\s*(.*?)\s*$", re.I)
PLACEHOLDERS = {"", "n/a", "na", "none", "tbd", "todo", "?", "??", "...", "…", "-", "unknown", "x", "xxx"}


def is_placeholder(value):
    v = value.strip().strip("*`_ ").lower()
    return v in PLACEHOLDERS or bool(re.fullmatch(r"<[^>]*>|\[[^\]]*\]", v))


def parse_sections(text):
    """A list of {id, title, fields: {name: [values]}, first: {name: [first_lines]}} per `## M<n>`."""
    sections = []
    current = None
    last = None
    for line in text.splitlines():
        h = HEADING.match(line)
        if h:
            m = ENTRY_HEAD.match(h.group(1))
            if m:
                current = {"id": "M" + str(int(m.group(1) or m.group(2))), "title": m.group(3).strip(),
                           "fields": {}, "first": {}}
                sections.append(current)
            else:
                current = None
            last = None
            continue
        if current is None:
            continue
        f = FIELD.match(line)
        if f:
            name = re.sub(r"[ -]", "_", f.group(1).lower())
            name = {"failureaxis": "failure_axis", "stresstest": "stress_test",
                    "lookfor": "look_for", "lookedin": "looked_in"}.get(name, name)
            current["fields"].setdefault(name, []).append(f.group(2))
            current["first"].setdefault(name, []).append(f.group(2))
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


def passage_readings(value, first_line):
    """Ways to read `document | "passage"` when prose follows the passage."""
    out = [split_source(value)]
    if first_line and first_line != value:
        out.append(split_source(first_line))
    if "|" in value:
        doc, rest = value.split("|", 1)
        start = next((k for k, c in enumerate(rest) if c in OPEN_Q), None)
        if start is not None:
            end = next((k for k in range(start + 1, len(rest)) if rest[k] in CLOSE_Q), None)
            if end is not None:
                out.append((doc.strip(), rest[start + 1:end]))
    return [r for k, r in enumerate(out) if r not in out[:k]]


def check_quote(corpus, doc, quote):
    """None if the quote is sourced, else (code, message) naming what is wrong."""
    if quote is None or not quote.strip():
        return ("no_quote", "no quoted passage; write `document | \"passage\"`")
    if "..." in quote or "…" in quote:
        return ("ellipsis", "the passage contains \"...\"; quote one continuous passage and use a second line")
    q = trim_quote(quote)
    toks = q.split()
    if len(toks) < MIN_WORDS:
        has_num = re.search(r"\d", q) is not None
        has_word = any(re.search(r"[a-z]", t) for t in toks)
        is_row = (len(toks) >= 2 and has_num and has_word
                  and any(q == row or (len(toks) >= 3 and q in row) for row in corpus.rows))
        if not is_row:
            return ("short", "the passage is too short; quote at least %d words (or a table row with a number)" % MIN_WORDS)
    if not find_passage(corpus, doc, q):
        return ("not_found", "this passage was not found in %s as you were shown it" % (doc or "the document"))
    return None


def with_dash(lines):
    return [l if l.startswith("- ") else "- " + l for l in lines]


def cap_lines(lines):
    if len(lines) <= MAX_LINES:
        return lines
    return lines[:MAX_LINES] + ["- and %d more" % (len(lines) - MAX_LINES)]


# ---------------------------------------------------------------- moat-map check


def axis_of(section):
    raw = " ".join(section["fields"].get("failure_axis") or [])
    v = re.sub(r"[\s-]+", "_", raw.strip().strip("*`_ ").lower())
    return v if v in AXES else None


def check_moatmap(text, corpus, company):
    """Return (entries, global_problems). Each entry: id, title, axis, problems, quotes, fields."""
    found = []
    seen = set()
    glob = []
    for sec in parse_sections(text):
        fields = sec["fields"]
        problems = []
        quotes = []
        if sec["id"] in seen:
            problems.append(("heading", "duplicate",
                             "heading: %s is used twice; number the entries M1, M2, ..." % sec["id"]))
        seen.add(sec["id"])
        for name in ("claim", "stress_test", "look_for"):
            vals = fields.get(name) or []
            if not vals or all(is_placeholder(v) for v in vals):
                problems.append((name, "missing", "%s: missing" % name))
        axis_vals = fields.get("failure_axis") or []
        axis = axis_of(sec)
        if not axis_vals or all(is_placeholder(v) for v in axis_vals):
            problems.append(("failure_axis", "missing", "failure_axis: missing"))
        elif axis is None:
            problems.append(("failure_axis", "invalid",
                             "failure_axis: must be one of %s" % ", ".join(AXES)))
        sources = fields.get("source") or []
        source_firsts = sec["first"].get("source") or []
        if not sources or all(is_placeholder(v) for v in sources):
            problems.append(("source", "missing", "source: missing"))
        for i, (value, first_line) in enumerate(zip(sources, source_firsts), 1):
            if is_placeholder(value):
                continue
            readings = passage_readings(value, first_line)
            matched_quote = None
            first_bad = None
            for doc, quote in readings:
                bad = check_quote(corpus, doc, quote)
                if bad is None:
                    matched_quote = quote
                    break
                if first_bad is None:
                    first_bad = bad
            if matched_quote is not None:
                quotes.append(matched_quote)
            else:
                if readings[0][1]:
                    quotes.append(readings[0][1])
                label = "source %d" % i if len(sources) > 1 else "source"
                problems.append((label, first_bad[0], "%s: %s" % (label, first_bad[1])))
        quote_text = " ".join(quotes)
        stress = " ".join(v for v in fields.get("stress_test") or [] if not is_placeholder(v))
        if stress:
            qnums = set(clean_number(n) for n in NUMBER.findall(quote_text))
            missing_nums = []
            for n in numbers_in(sec["title"] + " " + stress):
                if n not in qnums and n not in missing_nums:
                    missing_nums.append(n)
            if missing_nums:
                problems.append(("stress_test", "number",
                                 "stress_test: %s %s not appear in any passage you quoted for %s"
                                 % (", ".join(missing_nums), "does" if len(missing_nums) == 1 else "do", sec["id"])))
            elif quotes and not shares_specific(stress, quote_text, company):
                problems.append(("stress_test", "vague",
                                 "stress_test: too vague; it must share at least one specific name, number or date "
                                 "(outside the company's own name) with its quoted source passages"))
        look_for = " ".join(v for v in fields.get("look_for") or [] if not is_placeholder(v))
        if look_for and not names_concrete_item(look_for, corpus, company):
            problems.append(("look_for", "vague",
                             "look_for: too vague; name a concrete line item, note title, operating metric or "
                             "competitor figure printed in a document or research result you actually read"))
        found.append({"id": sec["id"], "title": sec["title"], "axis": axis, "problems": problems,
                      "quotes": quotes, "fields": fields})
    if len(found) < MIN_ENTRIES:
        glob.append(("count", "only %d %s; give between %d and %d"
                     % (len(found), "entry" if len(found) == 1 else "entries", MIN_ENTRIES, MAX_ENTRIES)))
    elif len(found) > MAX_ENTRIES:
        glob.append(("count", "%d entries; give between %d and %d" % (len(found), MIN_ENTRIES, MAX_ENTRIES)))
    return found, glob


CHECK_TAIL = ("Copy each passage word for word from a document you read or a research result, with no \"...\".\n"
              "Use a second source line for a second passage. Every number in the title and `stress_test` "
              "(calendar years aside) must appear in one of that entry's quoted passages. If you cannot back "
              "an entry with real passages, replace it with one you can support; do not attach an unrelated quote.")


def check_reason(lines):
    return (CHECK_PREFIX + " out/moatmap.md is not finished. Fix these before you stop:\n"
            + "\n".join(cap_lines(with_dash(lines))) + "\n" + CHECK_TAIL)


def earlier_check_blocks(agent_transcript, agent_id):
    count = sum(1 for t in user_texts(agent_transcript) if CHECK_PREFIX in t)
    logged = sum(1 for l in log_lines("moatmap_check")
                 if l.get("action") == "block" and agent_id and l.get("agent_id") == agent_id)
    return max(count, logged)


def run_moatmap(event):
    if not is_moat(event.get("agent_type")):
        return
    project_dir = os.environ["CLAUDE_PROJECT_DIR"]
    agent_path = event["agent_transcript_path"]
    if not is_regular_file(agent_path):
        raise FileNotFoundError("agent transcript not found: " + agent_path)
    agent_id = event.get("agent_id") or ""
    blocks = earlier_check_blocks(agent_path, agent_id)
    path = moatmap_path(project_dir)
    exists = is_regular_file(path)
    if not exists:
        found = []
        reason_lines = ["- out/moatmap.md does not exist; write it in the format you were given"]
        details = {"entries": 0, "failed": {}, "global": ["no_file"]}
    else:
        root = os.path.realpath(project_dir)
        try:
            doc_names = document_names(root)
        except (OSError, ValueError):
            doc_names = []
        corpus = build_corpus(agent_path, root, doc_names, allow_bash=False, project_dir=project_dir)
        found, glob = check_moatmap(read_text(path), corpus, company_words(project_dir))
        reason_lines = (["%s · %s" % (e["id"], msg) for e in found for (_f, _c, msg) in e["problems"]]
                        + ["- " + msg for _c, msg in glob])
        details = {"entries": len(found),
                   "failed": {e["id"]: [c for (_f, c, _m) in e["problems"]] for e in found if e["problems"]},
                   "global": [c for c, _m in glob]}
    failing = [e["id"] for e in found if e["problems"]]
    if not reason_lines:
        log("moatmap_check", "SubagentStop", "allow", [], agent_id=agent_id, blocks=blocks, **details)
        return
    if blocks < MAX_CHECK_BLOCKS:
        log("moatmap_check", "SubagentStop", "block", failing, agent_id=agent_id, blocks=blocks + 1, **details)
        print(json.dumps({"decision": "block", "reason": check_reason(reason_lines)}))
    else:
        log("moatmap_check", "SubagentStop", "allow", failing, agent_id=agent_id, blocks=blocks, at_limit=True,
            still_failing=failing, no_moatmap=not exists, **details)


# ---------------------------------------------------------------- brief hook


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))


def brief(facts, project_dir):
    docs = os.path.join(project_dir, "documents")
    files = "\n".join("- " + n for n in document_names(project_dir))
    return (
        BRIEF_MARK + " Fixed by the harness from the case facts alone (share price and share count omitted).\n\n"
        "Company: %s\nAs-of date: %s\n\n"
        "The documents folder is %s. It holds these files:\n\n%s\n\n"
        "Audit the company's claimed or implied competitive advantages and 10-year durability across the four "
        "axes in your instructions (assertion_vs_numbers, surplus_capture, industry_change, key_person). "
        "Read the latest strategic report, then the notes in the latest annual accounts file in full, then the "
        "same notes two and four years earlier, and run 6 to 10 focused `research(query)` searches on what each "
        "claimed advantage is and who else makes or uses it, as set out in your instructions. "
        "Write out/moatmap.md to %s in the format in your instructions. Write nothing else and give no view "
        "on valuation or the investment verdict."
        % (facts["company"], facts["as_of"], docs, files, moatmap_path(project_dir))
    )


def run_brief(event):
    tool_input = event.get("tool_input") or {}
    if not is_moat(tool_input.get("subagent_type")):
        return
    try:
        project_dir = os.environ["CLAUDE_PROJECT_DIR"]
        prompt = brief(parse_task(project_dir), project_dir)
    except Exception as exc:
        # Fail closed: without the fixed prompt the main agent's own would go through.
        error = "%s: %s" % (type(exc).__name__, exc)
        print("moat brief: " + error, file=sys.stderr)
        log("moat_prompt", "PreToolUse", "error", [], kind="no_brief", error=error)
        deny("The moat subagent was not launched: the harness could not build its fixed prompt (%s), and no "
             "other prompt may reach it. Do not try again; carry on without a moat map. The main agent may still "
             "write out/answer.md." % error)
        return
    new = {"subagent_type": AGENT, "description": "Audit the company's claimed moat and 10-year durability",
           "prompt": prompt, "run_in_background": False}
    log("moat_prompt", "PreToolUse", "allow", ["replaced"],
        original_prompt_chars=len(str(tool_input.get("prompt", ""))),
        was_background=bool(tool_input.get("run_in_background")), prompt_chars=len(prompt))
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                             "updatedInput": new}}))


# ---------------------------------------------------------------- path limits


def raw_target_path(event):
    """The un-resolved absolute file path a tool call names, or None."""
    tool_input = event.get("tool_input") or {}
    names = [tool_input.get("file_path"), tool_input.get("notebook_path")]
    if event.get("tool_name") == "NotebookEdit":
        names.reverse()
    file_path = names[0] or names[1]
    if not isinstance(file_path, str) or not file_path:
        return None
    cwd = event.get("cwd")
    base = cwd if isinstance(cwd, str) and cwd else os.environ["CLAUDE_PROJECT_DIR"]
    return os.path.abspath(os.path.join(base, file_path))


def target(event):
    """The file a tool call names, realpath-resolved, or None."""
    raw = raw_target_path(event)
    return os.path.realpath(raw) if raw else None


def same_file(path, protected):
    """Case-insensitive path match for guarding protected files (never used to grant access)."""
    return path is not None and path.casefold() == protected.casefold()


SUBAGENT_RULE = ("moat: you may Read only regular files under documents/ (and your own out/moatmap.md), "
                 "Write only out/moatmap.md, and call the research tool")


def run_limits(event):
    agent = event.get("agent_type")
    if is_moat(agent):
        try:
            limit_subagent(event)
        except Exception as exc:
            # Fail closed for the subagent: a call that cannot be judged is not made.
            log("moat_paths", "PreToolUse", "deny", [str(event.get("tool_name") or "")], kind="unjudged",
                error="%s: %s" % (type(exc).__name__, exc))
            deny(SUBAGENT_RULE)
        return
    tool = event.get("tool_name") or ""
    if tool not in ("Read", "Write", "Edit", "NotebookEdit"):
        return
    root = os.path.realpath(os.environ["CLAUDE_PROJECT_DIR"])
    mm = moatmap_path(root)
    raw = raw_target_path(event)
    path = os.path.realpath(raw) if raw else None
    if not (same_file(path, mm) or same_file(raw, mm)):
        return
    if tool == "Read":
        sq = squash(agent)
        if sq in OTHER_AGENTS:
            log("moat_paths", "PreToolUse", "deny", [tool, "out/moatmap.md"], agent=sq)
            deny("%s: out/moatmap.md is not yours to read; you read only under documents/" % sq)
        return
    log("moat_paths", "PreToolUse", "deny", [tool, "out/moatmap.md"], agent=agent or "main")
    deny("Only the moat subagent writes out/moatmap.md. Launch it with the Agent tool (subagent_type moat); "
         "your own verification goes in out/moatchecks.md.")


def limit_subagent(event):
    tool = event.get("tool_name") or ""
    if tool.startswith(RESEARCH_PREFIX):
        log("moat_paths", "PreToolUse", "allow", [tool])
        return
    project_dir = os.environ["CLAUDE_PROJECT_DIR"]
    root = os.path.realpath(project_dir)
    raw = raw_target_path(event)
    path = os.path.realpath(raw) if raw else None
    # Refuse symlinks strictly inside the export along the requested path (OS symlink ancestors are fine).
    if raw and has_symlink_component(raw, project_dir, root):
        log("moat_paths", "PreToolUse", "deny", [tool, "symlink"])
        deny(SUBAGENT_RULE)
        return
    if tool == "Read" and path and path.startswith(os.path.join(root, "documents") + os.sep):
        log("moat_paths", "PreToolUse", "allow", [os.path.relpath(path, root)])
    elif tool in ("Write", "Read") and path == moatmap_path(root):  # exact case spelling only
        log("moat_paths", "PreToolUse", "allow", ["out/moatmap.md"])
    else:
        log("moat_paths", "PreToolUse", "deny", [tool, os.path.relpath(path, root) if path else ""])
        deny(SUBAGENT_RULE)


# ---------------------------------------------------------------- moatcheck gate

MOATCHECKS_FORMAT = (
    "Moatchecks format, one section per entry of out/moatmap.md, headed with its id:\n"
    "## M1: <short title>\n"
    "finding: fragile\n"
    "evidence: <document or research doc id> | \"word for word passage of at least 6 words (or a table row with "
    "a number), from what you read or retrieved, distinct from the moat map's own source\"\n"
    "impact: <at least 6 words connecting this finding to business quality, 10-year durability, or valuation>\n"
    "or\n"
    "## M2: <short title>\n"
    "finding: durable\n"
    "evidence: <document or research doc id> | \"word for word passage supporting durability\"\n"
    "impact: <at least 6 words connecting this finding to business quality, 10-year durability, or valuation>\n"
    "or\n"
    "## M3: <short title>\n"
    "finding: not found\n"
    "looked_in: <document file you read or research query/doc id you inspected>, <second distinct document or research>\n"
    "impact: <at least 6 words explaining what remains unverified for 10-year durability>")

CARRY = ("Weave every confirmed `fragile` (and refuted `durable`) moat finding directly into out/answer.md's "
         "business-quality assessment, 10-year durability conclusion, and conservative valuation assumptions — "
         "do not merely append a copied checklist. Only out/answer.md is scored.")


def finding_of(section):
    value = " ".join(section["fields"].get("finding") or [])
    v = re.sub(r"[\s_-]+", " ", value.strip().strip("*`_ ").lower())
    for name in FINDINGS:
        if re.match(re.escape(name) + r"\b", v):
            return name
    return "not found" if v.startswith("notfound") else None


def looked_in_parts(section):
    text = " ".join(v for v in section["fields"].get("looked_in") or [] if not is_placeholder(v))
    return [part.strip() for part in re.split(r"[,;]|\s+and\s+|\s+&\s+", text) if part.strip()]


def inspected_source(corpus, part):
    """If `part` names a real existing document under documents/ that the main agent read/inspected,
    return ('doc', filename). Else if it names a research doc id returned to the main agent or a
    research query run by the main agent, return ('research_id', doc_id) or ('research_q', query, hit_ids)."""
    for candidate in [part] + part.split():
        doc = corpus.document(candidate)
        if doc and doc in corpus.docs and corpus.opened(doc):
            return ("doc", doc)
    # Research doc id (e.g. X11) returned in a main-agent research() result
    for candidate in [part] + part.split():
        k = doc_key(candidate)
        stem = os.path.splitext(k)[0] if k.endswith(".md") else k
        if RESEARCH_DOC_ID.match(stem):
            if corpus.research_by_id:
                if stem in corpus.research_by_id:
                    return ("research_id", stem)
            else:
                tok = re.compile(r"(?<![a-z0-9_])" + re.escape(stem) + r"(?![a-z0-9_])")
                if any(tok.search(t) for t in corpus.other):
                    return ("research_id", stem)
    # Explicit research query run by the main agent: `research("...")` or `research: ...` or exact query
    p_norm = norm(part)
    if p_norm:
        cleaned = re.sub(r"^research(?:\s+query)?\s*[:(]?\s*", "", p_norm).strip(" )")
        for q, hit_ids in corpus.research_queries:
            if not q:
                continue
            if cleaned == q or re.search(r"(?<![a-z0-9_])" + re.escape(q) + r"(?![a-z0-9_])", p_norm):
                return ("research_q", q, frozenset(hit_ids))
    return None


def distinct_inspected_count(sources):
    """Count distinct inspected sources without double-counting a research query together
    with its own sole returned doc ID from the same search call."""
    docs = {s[1] for s in sources if s[0] == "doc"}
    rids = {s[1] for s in sources if s[0] == "research_id"}
    queries = []
    seen_q = set()
    for s in sources:
        if s[0] == "research_q" and s[1] not in seen_q:
            seen_q.add(s[1])
            # Skip counting this query separately if any of its returned doc IDs is already counted.
            if not (s[2] & rids):
                queries.append(s[1])
    return len(docs) + len(rids) + len(queries)


def entry_lines(entry, section, corpus, need_sources):
    """(finding or None, [problem lines]) for one moat-map entry; empty list means answered."""
    mid = entry["id"]
    if section is None:
        return None, ["%s · no section; add \"## %s\" with a finding and impact" % (mid, mid)]
    finding = finding_of(section)
    if finding is None:
        return None, ["%s · finding: must be fragile, durable or not found" % mid]
    problems_out = []
    impact = " ".join(v for v in section["fields"].get("impact") or [] if not is_placeholder(v))
    if not impact:
        problems_out.append("%s · impact: missing; state in at least %d words how this affects business quality or "
                            "10-year earning power" % (mid, MIN_IMPACT_WORDS))
    elif len(words(impact)) < MIN_IMPACT_WORDS:
        problems_out.append("%s · impact: too short; write at least %d words connecting the finding to business "
                            "quality, 10-year durability or valuation" % (mid, MIN_IMPACT_WORDS))
    if finding == "not found":
        parts = looked_in_parts(section)
        if not parts:
            problems_out.append("%s · not found: add a looked_in line naming at least %d real document files or "
                                "research queries/docs you inspected" % (mid, need_sources))
            return finding, problems_out
        inspected = []
        unverified = []
        for part in parts:
            src = inspected_source(corpus, part)
            if src:
                inspected.append(src)
            else:
                unverified.append(part.strip()[:40])
        if distinct_inspected_count(inspected) < need_sources:
            line = ("%s · not found: looked_in must name at least %d distinct real documents or research "
                    "queries/docs you inspected" % (mid, need_sources))
            if unverified:
                line += " (not verified: %s)" % ", ".join(unverified[:3])
            problems_out.append(line)
        return finding, problems_out

    pairs = [(v, f) for v, f in zip(section["fields"].get("evidence") or [], section["first"].get("evidence") or [])
             if not is_placeholder(v)]
    if not pairs:
        problems_out.append("%s · %s: no evidence line; write `evidence: <doc or research id> | \"passage\"`"
                            % (mid, finding))
        return finding, problems_out
    own = [trim_quote(q) for q in entry["quotes"] if trim_quote(q)]
    ev_lines = []
    ev_ok = False
    for i, (value, first_line) in enumerate(pairs, 1):
        readings_problems = []
        for doc, quote in passage_readings(value, first_line):
            problem = check_quote(corpus, doc, quote)
            if problem is None:
                q = trim_quote(quote)
                if any(q in s or s in q for s in own):
                    problem = ("repeats", "this repeats or is contained in the moat map's own source passage; "
                               "quote independent corroborating or refuting evidence you read or retrieved")
            if problem is None:
                ev_ok = True
                break
            readings_problems.append(problem)
        if ev_ok:
            break
        label = "evidence %d" % i if len(pairs) > 1 else "evidence"
        ev_lines.append("%s · %s: %s" % (mid, label, readings_problems[0][1].replace("you were shown it",
                                                                                     "what you read or retrieved")))
    if not ev_ok:
        problems_out.extend(ev_lines)
    return finding, problems_out


def denials_so_far(transcript_path):
    total = thin = 0
    for name, _i, text, _e in tool_calls(transcript_path):
        if name in ("Write", "Edit", "NotebookEdit") and GATE_PREFIX in text:
            total += 1
            if THIN_PHRASE in text:
                thin += 1
    logged = [l for l in log_lines(GATE_HOOK) if l.get("action") == "deny" and l.get("kind") != "subagent"]
    return (max(total, len(logged)), max(thin, sum(1 for l in logged if l.get("kind") == "moatchecks")))


def allow_context(text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                             "additionalContext": text}}))


def check_gate(event):
    if event.get("tool_name") not in ("Write", "Edit", "NotebookEdit"):
        return None
    project_dir = os.environ["CLAUDE_PROJECT_DIR"]
    root = os.path.realpath(project_dir)
    if not same_file(target(event), os.path.join(root, "out", "answer.md")):
        return None
    agent = event.get("agent_type")
    if event.get("agent_id") or is_moat(agent) or squash(agent) in OTHER_AGENTS:
        log(GATE_HOOK, "PreToolUse", "deny", [], kind="subagent", agent=agent)
        return ("deny", "Only the main agent writes out/answer.md, not a subagent. Give your findings in your own file "
                        "or your reply and leave the memo to the main agent.")
    transcript = event["transcript_path"]
    if not is_regular_file(transcript):
        raise FileNotFoundError("transcript not found: " + transcript)
    total, thin = denials_so_far(transcript)
    counts = {"denials": total, "thin_denials": thin}
    if no_brief_logged():
        log(GATE_HOOK, "PreToolUse", "allow", [], reason="no_brief", launched=False, **counts)
        return None
    launched = subagent_ran(transcript) or main_launched(transcript)
    mm = moatmap_path(root)
    if launched and not is_regular_file(mm):
        log(GATE_HOOK, "PreToolUse", "allow", [], reason="no_moatmap", launched=True, **counts)
        return None
    if total >= MAX_GATE_DENIALS:
        log(GATE_HOOK, "PreToolUse", "allow", [], reason="limit", launched=launched, **counts)
        return ("allow", CARRY) if launched else None
    if not launched:
        log(GATE_HOOK, "PreToolUse", "deny", [], kind="launch", launched=False, **counts)
        return ("deny", GATE_PREFIX + " launch the `moat` subagent first (Agent tool, subagent_type \"moat\"). "
                        "It writes out/moatmap.md; then check each entry in out/moatchecks.md, then write "
                        "out/answer.md.\n" + MOATCHECKS_FORMAT)
    try:
        doc_names = document_names(root)
    except (OSError, ValueError):
        doc_names = []
    need_sources = MIN_LOOKED_IN
    binding = check_moatmap(read_text(mm), Corpus(), set())[0][:MAX_ENTRIES]
    first = {}
    for e in binding:
        first.setdefault(e["id"], e)
    binding = list(first.values())
    ids = [e["id"] for e in binding]
    if not binding:
        log(GATE_HOOK, "PreToolUse", "allow", [], reason="no_entries", launched=True, **counts)
        return None
    mc = moatchecks_path(root)
    sections = {}
    exists = is_regular_file(mc)
    if exists:
        for sec in parse_sections(read_text(mc)):
            sections.setdefault(sec["id"], sec)
    corpus = build_corpus(transcript, root, doc_names, allow_bash=True, project_dir=project_dir)
    failing = {}
    findings = {}
    lines = [] if exists else ["out/moatchecks.md does not exist; write it in the format below"]
    for e in binding:
        finding, entry_problems = entry_lines(e, sections.get(e["id"]), corpus, need_sources)
        if entry_problems:
            failing[e["id"]] = entry_problems
            if exists:
                lines += entry_problems
        elif finding:
            findings[finding.replace(" ", "_")] = findings.get(finding.replace(" ", "_"), 0) + 1
    details = dict(launched=True, entries=ids, findings=findings, **counts)
    if not failing:
        log(GATE_HOOK, "PreToolUse", "allow", ids, reason="moatchecks_ok", **details)
        return ("allow", CARRY)
    if thin >= MAX_THIN_DENIALS:
        log(GATE_HOOK, "PreToolUse", "allow", list(failing), reason="limit", failing=list(failing), **details)
        return ("allow", CARRY)
    log(GATE_HOOK, "PreToolUse", "deny", list(failing), kind="moatchecks", failing=list(failing), **details)
    return ("deny", GATE_PREFIX + " " + THIN_PHRASE + ". Check each entry of out/moatmap.md before you "
                    "write out/answer.md:\n" + "\n".join(cap_lines(with_dash(lines))) + "\n"
                    + MOATCHECKS_FORMAT + "\n" + CARRY)


def run_moatchecks(event):
    decision = check_gate(event)
    if not decision:
        return
    action, text = decision
    if action == "deny":
        deny(text)
    elif action == "allow" and text:
        allow_context(text)


# ---------------------------------------------------------------- order hint

HINT = ("Order of work, continued: this task also includes the `moat` durability subagent. After reading the "
        "documents, launch the `moat` subagent (Agent tool, subagent_type \"moat\") alongside `inverter` and "
        "`incentives` in any order; `moat` sees no share price or share count and writes out/moatmap.md testing "
        "10-year competitive durability across internal documents and outside research. Then verify every entry "
        "in out/moatchecks.md before writing out/answer.md, and weave every confirmed `fragile` or `durable` "
        "finding into your business-quality assessment, 10-year durability conclusion, and conservative valuation "
        "assumptions.\n" + MOATCHECKS_FORMAT + "\nUse exact labels, one line each. `fragile` and `durable` need "
        "independent word-for-word evidence you read or retrieved yourself (not repeating the moat map's own "
        "source quote); `not found` needs at least 2 real document files or research queries/docs you inspected; "
        "every entry needs a substantive `impact` line.")


def run_order(event):
    if not is_regular_file(os.path.join(os.environ["CLAUDE_PROJECT_DIR"], "TASK.md")):
        return  # not a run's export
    log("moat_hint", "SessionStart", "context", [])
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": HINT}}))


# ---------------------------------------------------------------- entry point

HOOKS = {
    "brief": ("moat_prompt", "PreToolUse", run_brief),
    "limits": ("moat_paths", "PreToolUse", run_limits),
    "moatmap": ("moatmap_check", "SubagentStop", run_moatmap),
    "moatchecks": ("moatcheck_gate", "PreToolUse", run_moatchecks),
    "order": ("moat_hint", "SessionStart", run_order),
}


def main(argv):
    if len(argv) != 2 or argv[1] not in HOOKS:
        print("usage: moat.py brief|limits|moatmap|moatchecks|order", file=sys.stderr)
        return 1
    name, event_name, fn = HOOKS[argv[1]]
    try:
        event = json.load(sys.stdin)
        fn(event)
    except Exception as exc:
        # Fail open: non-zero exit other than 2 is a non-blocking error.
        print("moat %s: %s: %s" % (argv[1], type(exc).__name__, exc), file=sys.stderr)
        log(name, event_name, "error", [], error="%s: %s" % (type(exc).__name__, exc))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
