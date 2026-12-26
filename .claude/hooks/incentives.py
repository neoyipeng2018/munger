"""Hooks for the incentives subagent (experiment 006). One file, one subcommand per hook.

    incentives.py brief      PreToolUse on Agent|Task: replace the subagent's prompt
    incentives.py limits     PreToolUse on every tool: keep the subagent to documents/
                             and out/paymap.md; nobody else writes the pay map
    incentives.py paymap     SubagentStop (matcher incentives): the pay-map check
    incentives.py paychecks  PreToolUse on Write|Edit|NotebookEdit: the paycheck gate
                             on out/answer.md
    incentives.py order      SessionStart: the order of work and the paychecks format

The subcommand names differ from inversion.py's (prompt, paths, check, gate,
hint) on purpose: the two scripts sit side by side in .claude/settings.json and
neither is edited for the other.

Every hook is deterministic and uses only the standard library. A hook that
crashes fails open (stderr, one `error` line in the log, exit 1: a non-blocking
error), so it cannot wedge a run. Two exceptions fail closed: a launch of the
subagent whose fixed prompt cannot be built is denied, and a tool call by the
subagent that `limits` cannot judge is denied.

If RIG_ADDITION_LOG is set, every firing that decides something appends one
JSON line `{"event", "hook", "action", "items", ...}`; `hook` is one of
incentives_prompt, incentives_paths, paymap_check, paycheck_gate,
incentives_hint. A log that cannot be written never changes a decision.

Rules (issue #176):

* brief: for subagent_type `incentives` (any spelling of it) the prompt is
  replaced via updatedInput with one built only from TASK.md (company, as-of
  date), the document file names and the output path; the launch is forced
  into the foreground. If that prompt cannot be built the launch is denied
  (logged as an `error`, kind `no_brief`).
* limits: the subagent may Read under documents/ and Write only out/paymap.md,
  in exactly those spellings; everything else is denied. It may also Read its
  own out/paymap.md back (Claude Code's Write will not replace a file the agent
  has not read, so a second launch needs this to rewrite the first one's map). Nobody else may write
  out/paymap.md, in any upper or lower case spelling, with Write, Edit or
  NotebookEdit (the sandbox entry in settings.json covers Bash). The inverter
  may not read it (inversion.py already keeps the inverter to documents/).
* paymap: out/paymap.md has 2 to 5 entries (`## P1: title`) with fields metric,
  source (repeatable), pays_for and look_for; each `source` quote is word for
  word in the subagent's own Read results; `metric` shares a name, number,
  date or measure word with its quotes; `look_for` names an item of the
  accounts as the documents the subagent read print it. At most 3 blocks per
  launch (counted by the opening phrase `Pay map check:`); then the stop is
  allowed and what still fails is logged.
* paychecks: only the main agent writes out/answer.md; a subagent is denied
  outright (kind `subagent`, not counted). The main agent's write is denied
  until the subagent has been launched and out/paychecks.md has one section
  per pay-map entry: `finding: confirmed|refuted|not found`; confirmed and
  refuted need an `evidence: <document> | "<passage>"` whose passage is word
  for word in what the main agent was shown of that document and is not the
  entry's own `source` passage; `not found` needs `looked_in:` naming at least
  2 files of documents/ that the main agent looked in. "Shown of a document"
  means a Read of its file under documents/, or the output of a Bash command
  (one that does not touch out/, and does not name other documents only); a
  passage that only Bash showed must also be in the named file itself, so
  `echo` of invented words supplies nothing. A research result counts only for
  a source that is not one of the documents. Reads outside documents/ count
  for nothing. "Looked in" means a Read of the file, a Bash command that names
  it, or a Bash result that shows something of it (a search hit under its
  name, or one of its lines of 8 words or more); a listing of the folder is
  not looking in it.
  Known limit: words that are truly in the named file pass as evidence when
  any Bash result of the main agent shows them, even one that did not read the
  file (`echo "<passage>"`, with the passage copied from elsewhere). Code
  cannot tell where a command's output came from. 3 denials for a missing or thin file, 5 in all,
  then the write is allowed. If the subagent finished with no pay map, or the
  pay map has no entries, the write is allowed.
  The inverter's memo gate (inversion.py gate) guards the same write. So that
  the main agent is never refused for a reason it is not shown, this gate asks
  that gate first (a dry run on a copy of the log): while it would deny, this
  gate stays silent and counts nothing. The two limits are counted apart, by
  different opening phrases and different `hook` names. The two gates run side
  by side, so the memo gate may already have logged its denial of this call;
  the copy leaves that line out (log_for_dry_run), which it recognises by the
  log holding exactly one more memo-gate denial than the transcript shows.
  Known limit: if a memo-gate refusal did not appear in the transcript (or
  appeared late), the count is off by one at the memo gate's limit: the two
  gates could both refuse the memo gate's last denial, or the paycheck gate
  could stay silent on the call where the memo gate reaches its limit and
  lets the write through.
* order: only when the project root has a TASK.md (a run's export).

The hooks read only the event on stdin, TASK.md, documents/ and out/ in the
export, the session transcript and the session's subagents/ folder.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata

CHECK_PREFIX = "Pay map check:"
GATE_PREFIX = "Paycheck gate:"
THIN_PHRASE = "out/paychecks.md is not finished"
AGENT = "incentives"
OTHER_AGENT = "inverter"
BRIEF_MARK = "[incentives brief]"
MAX_CHECK_BLOCKS = 3
MAX_THIN_DENIALS = 3
MAX_GATE_DENIALS = 5
MIN_ENTRIES, MAX_ENTRIES = 2, 5
MIN_WORDS = 6
MIN_LOOKED_IN = 2
MIN_SHOWN_WORDS = 8   # a line of a document this long, in a Bash result, shows the document was looked in
MAX_LINES = 15
MAP_FIELDS = ("metric", "source", "pays_for", "look_for")
FINDINGS = ("confirmed", "refuted", "not found")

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
        print("incentives: cannot write the addition log: %s" % exc, file=sys.stderr)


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
    """Text of every user message that is not a tool result (hook feedback lands here)."""
    for entry in entries(path):
        if entry.get("type") != "user":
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
    """Does the session hold a subagent transcript whose prompt is the fixed brief?"""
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


def is_incentives(name):
    """Does this agent type name the incentives subagent? Claude Code may match
    the name loosely, so `Incentives` is the subagent too."""
    return squash(name) == AGENT


def main_launched(transcript_path):
    for entry in entries(transcript_path):
        content = (entry.get("message") or {}).get("content")
        if entry.get("type") != "assistant" or not isinstance(content, list):
            continue
        for block in content:
            if (isinstance(block, dict) and block.get("type") == "tool_use"
                    and block.get("name") in ("Agent", "Task")
                    and isinstance(block.get("input"), dict)
                    and is_incentives(block["input"].get("subagent_type"))):
                return True
    return False


# ---------------------------------------------------------------- case facts


def parse_task(project_dir):
    with open(os.path.join(project_dir, "TASK.md"), encoding="utf-8", errors="replace") as f:
        text = f.read()
    m = re.search(r"You are analysing (.+?) as of (.+?)\.\s", text)
    if not m or not m.group(1).strip() or not m.group(2).strip():
        raise ValueError("TASK.md does not give the company and the as-of date")
    return {"company": m.group(1).strip(), "as_of": m.group(2).strip()}


def company_words(project_dir):
    """Words of the company's own name (they never count as a specific). Empty if TASK.md does not parse."""
    try:
        company = parse_task(project_dir)["company"]
    except (OSError, ValueError):
        return set()
    return set(w.lower() for w in re.findall(r"[A-Za-z0-9]+", company) if len(w) > 1)


def document_names(project_dir):
    docs = os.path.join(project_dir, "documents")
    names = sorted(n for n in os.listdir(docs) if os.path.isfile(os.path.join(docs, n)))
    if not names:
        raise ValueError("documents/ holds no files")
    return names


def paymap_path(project_dir):
    return os.path.join(project_dir, "out", "paymap.md")


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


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


def words(text):
    """Lower-case words and numbers of a text, in order (for phrase matching)."""
    return re.findall(r"[^\W_]+", norm(text))


class Corpus:
    """What an agent was shown of the documents: by document, from Read and from Bash."""

    def __init__(self, root=None, docs=()):
        self.root = root
        self.docs = [d.lower() for d in docs]  # the files of documents/, lower case
        self.read = {}        # document (lower case) -> [normalised Read results]
        self.bash = {}        # document -> [normalised results of Bash commands that name its file]
        self.unnamed = []     # normalised results of Bash commands that name no document's file
        self.other = []       # research results, normalised
        self.rows = set()     # normalised table rows of everything shown
        self.labels = set()   # table row labels and headings, as words
        self._wordform = None
        self._files = {}

    def add(self, text, read=None, bash=(), unnamed=False):
        n = norm(text)
        if read:
            self.read.setdefault(read, []).append(n)
        for doc in bash:
            self.bash.setdefault(doc, []).append(n)
        if unnamed:
            self.unnamed.append(n)
        if not (read or bash or unnamed):
            self.other.append(n)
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
        """Did the agent look in this document? A Read of it, a Bash command that names
        its file, or a Bash result that names no file but shows something of it: a
        search hit under its name (`<file>:<text>`) or one of its longer lines. A bare
        listing of the folder shows nothing of it."""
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
                for n in os.listdir(os.path.join(self.root, "documents")):
                    if n.lower() == doc:
                        text = read_text(os.path.join(self.root, "documents", n))
                        break
            except (OSError, TypeError):
                pass
            self._files[doc] = (norm(text), [norm(l) for l in text.splitlines()])
        return self._files[doc]

    def file_lines(self, doc):
        return self.load(doc)[1]

    def in_file(self, doc, quote_norm):
        """Is the passage in the document's own file? (A Bash result proves nothing by itself:
        `echo` prints whatever it is given.)"""
        return quote_norm in self.load(doc)[0]


def touches_out(command):
    return "out/" in command or any(w in command for w in ("paymap", "paychecks", "postmortem", "responses",
                                                           "answer.md", "working.md"))


def build_corpus(transcript_path, root, doc_names=()):
    """The agent's own results: Read of a file under documents/, Bash results (by the
    documents the command names, or unnamed) and research results. Never a Read
    outside documents/ (the pay map quotes the documents, and copying its quotes is
    not reading them; TASK.md and the harness are not documents), and never the
    result of a Bash command that touches out/. What a Bash result is worth is
    decided by find_passage and Corpus.opened."""
    corpus = Corpus(root, doc_names)
    docs_dir = (os.path.join(root, "documents") + os.sep).casefold()
    for name, tool_input, text, is_error in tool_calls(transcript_path):
        if is_error or not text:
            continue
        if name == "Read":
            path = os.path.realpath(os.path.join(root, str(tool_input.get("file_path", ""))))
            if path.casefold().startswith(docs_dir):
                corpus.add(text, read=os.path.basename(path).lower())
        elif isinstance(name, str) and name.startswith("mcp__") and name.endswith("research"):
            corpus.add(text)
        elif name == "Bash":
            command = str(tool_input.get("command", "")).casefold()
            if touches_out(command):
                continue
            named = [d for d in corpus.docs if d in command]
            if named:
                corpus.add(text, bash=named)
            else:
                corpus.add(text, unnamed=True)
    return corpus


def doc_key(name):
    return os.path.basename(name.strip().strip("`'\"[]()<>*")).lower()


def find_passage(corpus, doc, quote_norm):
    """Is the passage in what the agent was shown of the document it names? In a Read
    of it; or in a Bash result (not one of a command that names other documents
    only) and also in the document's own file, so that it does not matter how the
    command spelt the file (`grep -rn x .`, `grep x 2018_*`) and `echo` of invented
    words supplies nothing. A research result counts only when the name is not one
    of the documents."""
    name = corpus.document(doc)
    if name is None:
        return any(quote_norm in t for t in corpus.other)
    if any(quote_norm in t for t in corpus.read.get(name, [])):
        return True
    if any(quote_norm in t for t in corpus.bash.get(name, []) + corpus.unnamed):
        return corpus.in_file(name, quote_norm)
    return False


# ---------------------------------------------------------------- specifics (names, numbers, dates)

STOP = set("""the a an in on at of and or but if as by for to from with without this that these those it its we they
their there when where while after before during over under between among new our he she his her one two three all
some most many more less also however then thus so such each both either neither not no yes any other another
group company board directors annual report reports plc ltd limited inc corp holdings sa ag ab asa nv
revenue revenues profit profits sales cost costs cash margin margins market markets demand competition competitors
customer customers growth risk risks year years total net operating income price prices share shares dividend
dividends debt capital business businesses management period note notes table figure source metric bonus award
awards plan scheme executive executives remuneration committee chief officer chairman finance director
first second third fourth""".split())
MONTHS = set("""january february march april may june july august september october november december sept""".split())
NUMBER = re.compile(r"(?<![A-Za-z0-9.])\d[\d,]*(?:\.\d+)?")
WORD = re.compile(r"[A-Za-z][A-Za-z0-9&’'\-]*")

# Words that name nothing: grammar, and the general vocabulary of pay and of accounts.
FUNCTION = set("""the a an of and or in on at to for from with without by as is are was were be been being it its this
that these those which who whose what how when where while whether would will should could may might can must if
then than so not no nor into onto over under per each any all both more less most least between against during
after before there their they them we our you your he she his her also only very about up down out off above
below has have had do does did but such other one two three""".split())
GENERIC = set("""accounts account annual report reports financial statements statement notes note company group
management figures figure numbers number year years look looks watch check checks sign signs evidence item items
line lines behaviour behavior show shows showing shown appear appears see seen documents document results result
data information disclosure disclosures review business performance target targets measure measures metric metrics
condition conditions objective objectives strategic personal bonus bonuses award awards pay paid pays paying
remuneration incentive incentives plan plans scheme schemes executive executives director directors based
confirm confirms refute refutes movement change changes changed rising falling rise fall higher lower faster
slower increase increases decrease decreases growth growing long short term""".split())
GENERIC_PHRASES = ("balance sheet", "income statement", "cash flow statement", "profit and loss account",
                   "statement of financial position", "statement of comprehensive income", "financial statements",
                   "annual report", "notes to the accounts")
REFERENCE = re.compile(r"\b(notes?|tables?)\s+(\d{1,3})\b")


def clean_number(token):
    return token.replace(",", "").rstrip(".")


def split_specifics(text, company):
    """(numbers, names in mid-sentence, names at the start of a sentence), lower case.

    A name is a capitalised word that is not a common word and not part of the
    company's own name; months count as names; calendar years count as numbers."""
    nums = set(n for n in (clean_number(t) for t in NUMBER.findall(text)) if n)
    mid, init = set(), set()
    for m in WORD.finditer(text):
        w = m.group(0)
        base = re.sub(r"(?:'s|’s)$", "", w).lower()
        if base in company or len(base) < 2:
            continue
        prev = text[:m.start()].rstrip()
        initial = not prev or prev[-1] in ".!?:;|#"
        if base in MONTHS:
            mid.add(base)
        elif w[0].isupper() and base not in STOP:
            (init if initial else mid).add(base)
    return nums, mid, init


def shares_specific(a, b, company):
    """Do the texts share a name, a number or a date? A name that opens a sentence in
    one text only counts if the other text uses it mid-sentence."""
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


def shares_measure_word(metric, quote_text, company):
    """Does `metric` use a word of its quotes that could name a pay measure (not grammar,
    not the general vocabulary of pay, at least 4 letters)?"""
    quote_words = set(words(quote_text))
    return any(len(w) >= 4 and is_content(w, company) and w in quote_words for w in words(metric))


def names_account_item(look_for, corpus, company):
    """Does `look_for` name an item of the accounts as the agent's documents print it?

    Yes if it gives a note or table number that is in what the agent read; or a
    phrase of 2 to 5 words, at least 2 of them content words, that is in what
    it read; or a single content word that is, on its own, a table row label
    or a heading there (plural or singular)."""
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
            if " " + " ".join(gram) in shown:  # open at the end: "trade receivable" finds "trade receivables"
                return True
    return False


# ---------------------------------------------------------------- parsing markdown sections

HEADING = re.compile(r"^\s{0,3}#{1,6}\s*\**\s*(.*?)\s*\**\s*$")
ENTRY_HEAD = re.compile(r"^\**(?:P\s?(\d+)\b|(\d{1,2})[.):])\**\s*[:.)\-–—]*\s*(.*)$", re.I)
FIELD = re.compile(r"^\s*(?:[-*>]\s+)?\**\s*(metric|source|pays[ _-]?for|look[ _-]?for|finding|evidence|"
                   r"looked[ _-]?in)\s*\**\s*:\s*\**\s*(.*?)\s*$", re.I)
PLACEHOLDERS = {"", "n/a", "na", "none", "tbd", "todo", "?", "??", "...", "…", "-", "unknown", "x", "xxx"}


def is_placeholder(value):
    v = value.strip().strip("*`_ ").lower()
    return v in PLACEHOLDERS or bool(re.fullmatch(r"<[^>]*>|\[[^\]]*\]", v))


def parse_sections(text):
    """A list of {id, title, fields: {name: [values]}} in file order, one per `## P<n>` heading."""
    sections = []
    current = None
    last = None
    for line in text.splitlines():
        h = HEADING.match(line)
        if h:
            m = ENTRY_HEAD.match(h.group(1))
            if m:
                current = {"id": "P" + str(int(m.group(1) or m.group(2))), "title": m.group(3).strip(), "fields": {},
                           "first": {}}  # first: each value's own line, without the lines that follow it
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
            name = {"paysfor": "pays_for", "lookfor": "look_for", "lookedin": "looked_in"}.get(name, name)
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
    """The ways to read `document | "passage"` when prose follows the passage: the whole
    value up to its last closing quote, the field's own line alone, and the value up
    to the first closing quote. [(document, passage or None)], the first as written."""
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
    if len(q.split()) < MIN_WORDS:
        is_row = re.search(r"\d", q) is not None and ("|" in quote or any(q in row for row in corpus.rows))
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


# ---------------------------------------------------------------- pay-map check


def check_paymap(text, corpus, company):
    """Return (entries, global_problems). Each entry: id, title, problems [(field, code, msg)],
    quotes [raw passages], fields."""
    found = []
    seen = set()
    glob = []
    for sec in parse_sections(text):
        fields = sec["fields"]
        problems = []
        quotes = []
        if sec["id"] in seen:
            problems.append(("heading", "duplicate", "heading: %s is used twice; number the entries P1, P2, ..." % sec["id"]))
        seen.add(sec["id"])
        for name in ("metric", "pays_for", "look_for"):
            vals = fields.get(name) or []
            if not vals or all(is_placeholder(v) for v in vals):
                problems.append((name, "missing", "%s: missing" % name))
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
        quote_text = " ".join(quotes)
        metric = " ".join(v for v in fields.get("metric") or [] if not is_placeholder(v))
        if metric and quotes and not (shares_specific(metric, quote_text, company)
                                      or shares_measure_word(metric, quote_text, company)):
            problems.append(("metric", "vague", "metric: too vague; name what is paid for in the words of the passage "
                             "you quoted (the measure's name, a number or a date from it)"))
        look_for = " ".join(v for v in fields.get("look_for") or [] if not is_placeholder(v))
        if look_for and not names_account_item(look_for, corpus, company):
            problems.append(("look_for", "vague", "look_for: too vague; name the item, note or line of the accounts as "
                             "a document you read prints it (a row label, a note's title or a note number)"))
        found.append({"id": sec["id"], "title": sec["title"], "problems": problems, "quotes": quotes, "fields": fields})
    if len(found) < MIN_ENTRIES:
        glob.append(("count", "only %d %s; give between %d and %d"
                     % (len(found), "entry" if len(found) == 1 else "entries", MIN_ENTRIES, MAX_ENTRIES)))
    elif len(found) > MAX_ENTRIES:
        glob.append(("count", "%d entries; give between %d and %d" % (len(found), MIN_ENTRIES, MAX_ENTRIES)))
    return found, glob


CHECK_TAIL = ("Copy each passage word for word from a document you read, with no \"...\". Use a second source\n"
              "line for a second passage. If you cannot find a passage that supports an entry, replace the\n"
              "entry with one you can support; do not attach an unrelated quote.")


def check_reason(lines):
    return (CHECK_PREFIX + " out/paymap.md is not finished. Fix these before you stop:\n"
            + "\n".join(cap_lines(with_dash(lines))) + "\n" + CHECK_TAIL)


def earlier_check_blocks(agent_transcript, agent_id):
    count = sum(1 for t in user_texts(agent_transcript) if CHECK_PREFIX in t)
    logged = sum(1 for l in log_lines("paymap_check")
                 if l.get("action") == "block" and agent_id and l.get("agent_id") == agent_id)
    return max(count, logged)


def run_paymap(event):
    if not is_incentives(event.get("agent_type")):
        return
    project_dir = os.environ["CLAUDE_PROJECT_DIR"]
    agent_path = event["agent_transcript_path"]
    if not os.path.isfile(agent_path):
        raise FileNotFoundError("agent transcript not found: " + agent_path)
    agent_id = event.get("agent_id") or ""
    blocks = earlier_check_blocks(agent_path, agent_id)
    path = paymap_path(project_dir)
    exists = os.path.isfile(path)
    if not exists:
        found = []
        reason_lines = ["- out/paymap.md does not exist; write it in the format you were given"]
        details = {"entries": 0, "failed": {}, "global": ["no_file"]}
    else:
        root = os.path.realpath(project_dir)
        try:
            doc_names = document_names(root)
        except (OSError, ValueError):
            doc_names = []
        corpus = build_corpus(agent_path, root, doc_names)
        found, glob = check_paymap(read_text(path), corpus, company_words(project_dir))
        reason_lines = (["%s · %s" % (e["id"], msg) for e in found for (_f, _c, msg) in e["problems"]]
                        + ["- " + msg for _c, msg in glob])
        details = {"entries": len(found),
                   "failed": {e["id"]: [c for (_f, c, _m) in e["problems"]] for e in found if e["problems"]},
                   "global": [c for c, _m in glob]}
    failing = [e["id"] for e in found if e["problems"]]
    if not reason_lines:
        log("paymap_check", "SubagentStop", "allow", [], agent_id=agent_id, blocks=blocks, **details)
        return
    if blocks < MAX_CHECK_BLOCKS:
        log("paymap_check", "SubagentStop", "block", failing, agent_id=agent_id, blocks=blocks + 1, **details)
        print(json.dumps({"decision": "block", "reason": check_reason(reason_lines)}))
    else:
        log("paymap_check", "SubagentStop", "allow", failing, agent_id=agent_id, blocks=blocks, at_limit=True,
            still_failing=failing, no_paymap=not exists, **details)


# ---------------------------------------------------------------- brief hook


def deny(reason):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}))


def brief(facts, project_dir):
    docs = os.path.join(project_dir, "documents")
    files = "\n".join("- " + n for n in document_names(project_dir))
    return (
        BRIEF_MARK + " Fixed by the harness from the case facts alone.\n\n"
        "Company: %s\nAs-of date: %s\n\n"
        "The documents folder is %s. It holds these files:\n\n%s\n\n"
        "Find for yourself, from the file names, where these documents say what the people who run this company "
        "are paid for, and read it in every year the documents cover. Then write the pay map to %s in the "
        "format in your instructions. Write nothing else."
        % (facts["company"], facts["as_of"], docs, files, paymap_path(project_dir))
    )


def run_brief(event):
    tool_input = event.get("tool_input") or {}
    if not is_incentives(tool_input.get("subagent_type")):
        return
    try:
        project_dir = os.environ["CLAUDE_PROJECT_DIR"]
        prompt = brief(parse_task(project_dir), project_dir)
    except Exception as exc:
        # Fail closed: without the fixed prompt the main agent's own would go through.
        error = "%s: %s" % (type(exc).__name__, exc)
        print("incentives brief: " + error, file=sys.stderr)
        log("incentives_prompt", "PreToolUse", "error", [], kind="no_brief", error=error)
        deny("The incentives subagent was not launched: the harness could not build its fixed prompt (%s), and no "
             "other prompt may reach it. Do not try again; carry on without a pay map. The main agent may still "
             "write out/answer.md." % error)
        return
    new = {"subagent_type": AGENT, "description": "Map what management is paid for",
           "prompt": prompt, "run_in_background": False}
    log("incentives_prompt", "PreToolUse", "allow", ["replaced"],
        original_prompt_chars=len(str(tool_input.get("prompt", ""))),
        was_background=bool(tool_input.get("run_in_background")), prompt_chars=len(prompt))
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                             "updatedInput": new}}))


# ---------------------------------------------------------------- path limits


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
    """Is `path` the protected file, whatever its upper and lower case? Use this only
    to refuse or gate, never to grant the subagent access."""
    return path is not None and path.casefold() == protected.casefold()


SUBAGENT_RULE = ("incentives: you may Read only files under documents/ (and your own out/paymap.md) and Write "
                 "only out/paymap.md")


def run_limits(event):
    agent = event.get("agent_type")
    if is_incentives(agent):
        try:
            limit_subagent(event)
        except Exception as exc:
            # Fail closed for the subagent: a call that cannot be judged is not made.
            log("incentives_paths", "PreToolUse", "deny", [str(event.get("tool_name") or "")], kind="unjudged",
                error="%s: %s" % (type(exc).__name__, exc))
            deny(SUBAGENT_RULE)
        return
    tool = event.get("tool_name") or ""
    if tool not in ("Read", "Write", "Edit", "NotebookEdit"):
        return
    path = target(event)
    pm = paymap_path(os.path.realpath(os.environ["CLAUDE_PROJECT_DIR"]))
    if not same_file(path, pm):
        return
    if tool == "Read":
        if squash(agent) == OTHER_AGENT:
            log("incentives_paths", "PreToolUse", "deny", [tool, "out/paymap.md"], agent=OTHER_AGENT)
            deny("inverter: out/paymap.md is not yours to read; you read only under documents/")
        return
    log("incentives_paths", "PreToolUse", "deny", [tool, "out/paymap.md"], agent=agent or "main")
    deny("Only the incentives subagent writes out/paymap.md. Launch it with the Agent tool (subagent_type "
         "incentives); your own findings go in out/paychecks.md.")


def limit_subagent(event):
    tool = event.get("tool_name") or ""
    root = os.path.realpath(os.environ["CLAUDE_PROJECT_DIR"])
    path = target(event)
    if tool == "Read" and path and path.startswith(os.path.join(root, "documents") + os.sep):
        log("incentives_paths", "PreToolUse", "allow", [os.path.relpath(path, root)])
    elif tool in ("Write", "Read") and path == paymap_path(root):  # the exact spelling only
        # Read too: Claude Code's Write will not replace a file the agent has not read,
        # so a second launch could never rewrite the pay map the first one left.
        log("incentives_paths", "PreToolUse", "allow", ["out/paymap.md"])
    else:
        log("incentives_paths", "PreToolUse", "deny", [tool, os.path.relpath(path, root) if path else ""])
        deny(SUBAGENT_RULE)


# ---------------------------------------------------------------- paycheck gate

PAYCHECKS_FORMAT = (
    "Paychecks format, one section per entry of out/paymap.md, headed with its id:\n"
    "## P1\n"
    "finding: confirmed\n"
    "evidence: <document> | \"word for word passage of at least 6 words (or a table row with a number), from a "
    "document you read, showing the behaviour in the accounts\"\n"
    "or\n"
    "## P2\n"
    "finding: refuted\n"
    "evidence: <document> | \"word for word passage showing the accounts moved the other way\"\n"
    "or\n"
    "## P3\n"
    "finding: not found\n"
    "looked_in: <document you read>, <another document you read>")
CARRY = ("Carry each pay-map entry and your finding on it into out/answer.md, where you judge management; "
         "only that file is scored.")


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


def read_name(corpus, part):
    """The document this part of a looked_in line names, if it is a file of documents/
    that the agent looked in: the whole part, or any one word of it
    ("2018_report.md (pay section)")."""
    for candidate in [part] + part.split():
        doc = corpus.document(candidate)
        if doc and doc in corpus.docs and corpus.opened(doc):
            return doc
    return None


def entry_lines(entry, section, corpus, need_docs):
    """(finding or None, [problem lines]) for one pay-map entry; no lines means it is answered."""
    pid = entry["id"]
    if section is None:
        return None, ["%s · no section; add \"## %s\" with a finding" % (pid, pid)]
    finding = finding_of(section)
    if finding is None:
        return None, ["%s · finding: must be confirmed, refuted or not found" % pid]
    if finding == "not found":
        parts = looked_in_parts(section)
        if not parts:
            return finding, ["%s · not found: add a looked_in line naming at least %d document files you read"
                             % (pid, need_docs)]
        read = set()
        unread = []
        for part in parts:
            name = read_name(corpus, part)
            if name:
                read.add(name)
            else:
                unread.append(doc_key(part))
        if len(read) >= need_docs:
            return finding, []
        line = "%s · not found: looked_in must name at least %d document files you read" % (pid, need_docs)
        if unread:
            line += " (you have not read %s)" % ", ".join(unread[:3])
        return finding, [line]
    pairs = [(v, f) for v, f in zip(section["fields"].get("evidence") or [], section["first"].get("evidence") or [])
             if not is_placeholder(v)]
    if not pairs:
        return finding, ["%s · %s: no evidence line; write `evidence: <document> | \"passage\"`" % (pid, finding)]
    own = [trim_quote(q) for q in entry["quotes"] if trim_quote(q)]
    lines = []
    for i, (value, first_line) in enumerate(pairs, 1):
        problems = []
        for doc, quote in passage_readings(value, first_line):
            problem = check_quote(corpus, doc, quote)
            if problem is None:
                q = trim_quote(quote)
                if any(q in s or s in q for s in own):
                    problem = ("repeats", "this is the pay map's own source passage; quote where the behaviour shows, "
                               "or fails to show, in the accounts")
            if problem is None:
                return finding, []
            problems.append(problem)
        label = "evidence %d" % i if len(pairs) > 1 else "evidence"
        lines.append("%s · %s: %s" % (pid, label, problems[0][1].replace("you were shown it", "what you read")))
    return finding, lines


def denials_so_far(transcript_path):
    total = thin = 0
    for name, _i, text, _e in tool_calls(transcript_path):
        if name in ("Write", "Edit", "NotebookEdit") and GATE_PREFIX in text:  # the refused call's own result
            total += 1
            if THIN_PHRASE in text:
                thin += 1
    logged = [l for l in log_lines("paycheck_gate") if l.get("action") == "deny" and l.get("kind") != "subagent"]
    return (max(total, len(logged)), max(thin, sum(1 for l in logged if l.get("kind") == "paychecks")))


MEMO_GATE_PREFIX = "Memo gate:"  # inversion.py's GATE_PREFIX, which its gate counts in the transcript


def log_for_dry_run(real_log, transcript_path):
    """The addition log's lines as the memo gate saw them when it judged this call.

    The real memo gate runs beside this hook on the same call. If it has already
    appended its own deny line, a dry run on a plain copy would count one denial
    more than the real gate did, and at the real gate's last denial would say
    "allow" while the real gate denies: two refusals of one write. So a trailing
    `memo_gate` deny that the transcript does not show yet (the log holds exactly
    one more than the transcript) is this call's, and is left out."""
    with open(real_log, encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    shown = sum(1 for _n, _i, text, _e in tool_calls(transcript_path) if MEMO_GATE_PREFIX in text)
    denies = []
    last = None
    for k, line in enumerate(lines):
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("hook") == "memo_gate" and obj.get("kind") != "subagent":
            last = (k, obj.get("action"))
            if obj.get("action") == "deny":
                denies.append(k)
    if last and last[1] == "deny" and len(denies) == shown + 1:
        del lines[last[0]]
    return lines


def other_gate_denies(event):
    """Would the inverter's memo gate deny this same write? A dry run of
    inversion.py beside this file, on a copy of the addition log (see
    log_for_dry_run) so that it counts as the real one did and logs nothing.
    False if it cannot be asked."""
    script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inversion.py")
    if not os.path.isfile(script):
        return False
    env = dict(os.environ)
    real_log = env.pop("RIG_ADDITION_LOG", None)
    tmp = None
    try:
        if real_log and os.path.isfile(real_log):
            tmp = tempfile.mkdtemp(prefix="paycheck-gate-")
            env["RIG_ADDITION_LOG"] = os.path.join(tmp, "log.jsonl")
            with open(env["RIG_ADDITION_LOG"], "w", encoding="utf-8") as f:
                f.writelines(log_for_dry_run(real_log, str(event.get("transcript_path") or "")))
        proc = subprocess.run([sys.executable, "-I", script, "gate"], input=json.dumps(event),
                              capture_output=True, text=True, env=env, timeout=40)
        out = json.loads(proc.stdout) if proc.stdout.strip() else {}
        return (out.get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"
    except Exception:
        return False
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def allow_context(text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                             "additionalContext": text}}))


def run_paychecks(event):
    if event.get("tool_name") not in ("Write", "Edit", "NotebookEdit"):
        return
    project_dir = os.environ["CLAUDE_PROJECT_DIR"]
    root = os.path.realpath(project_dir)
    if not same_file(target(event), os.path.join(root, "out", "answer.md")):
        return
    agent = event.get("agent_type")
    if event.get("agent_id") or is_incentives(agent) or squash(agent) == OTHER_AGENT:
        # A subagent's call (agent_id), whatever its type. agent_type alone can be the
        # main agent of a `claude --agent` session, which is gated like any other.
        # No GATE_PREFIX here: the subagent's reply lands in the main transcript,
        # where denials_so_far would count it against the main agent.
        log("paycheck_gate", "PreToolUse", "deny", [], kind="subagent", agent=agent)
        deny("Only the main agent writes out/answer.md, not a subagent. Give your findings in your own file "
             "or your reply and leave the memo to the main agent.")
        return
    transcript = event["transcript_path"]
    if not os.path.isfile(transcript):
        raise FileNotFoundError("transcript not found: " + transcript)
    total, thin = denials_so_far(transcript)
    counts = {"denials": total, "thin_denials": thin}
    launched = subagent_ran(transcript) or main_launched(transcript)
    pm = paymap_path(root)
    if launched and not os.path.isfile(pm):
        log("paycheck_gate", "PreToolUse", "allow", [], reason="no_paymap", launched=True, **counts)
        return
    if total >= MAX_GATE_DENIALS:
        log("paycheck_gate", "PreToolUse", "allow", [], reason="limit", launched=launched, **counts)
        if launched:
            allow_context(CARRY)
        return
    if not launched:
        if other_gate_denies(event):
            log("paycheck_gate", "PreToolUse", "allow", [], reason="memo_gate_first", launched=False, **counts)
            return
        log("paycheck_gate", "PreToolUse", "deny", [], kind="launch", launched=False, **counts)
        deny(GATE_PREFIX + " launch the `incentives` subagent first (Agent tool, subagent_type \"incentives\"). "
             "It writes out/paymap.md; then check each entry against the accounts in out/paychecks.md, then write "
             "out/answer.md.\n" + PAYCHECKS_FORMAT)
        return
    try:
        doc_names = document_names(root)
    except (OSError, ValueError):
        doc_names = []
    need_docs = min(MIN_LOOKED_IN, len(doc_names)) or MIN_LOOKED_IN
    binding = check_paymap(read_text(pm), Corpus(), set())[0][:MAX_ENTRIES]
    first = {}
    for e in binding:
        first.setdefault(e["id"], e)
    binding = list(first.values())
    ids = [e["id"] for e in binding]
    if not binding:
        log("paycheck_gate", "PreToolUse", "allow", [], reason="no_entries", launched=True, **counts)
        return
    paychecks = os.path.join(root, "out", "paychecks.md")
    sections = {}
    exists = os.path.isfile(paychecks)
    if exists:
        for sec in parse_sections(read_text(paychecks)):
            sections.setdefault(sec["id"], sec)
    corpus = build_corpus(transcript, root, doc_names)
    failing = {}
    findings = {}
    lines = [] if exists else ["out/paychecks.md does not exist; write it in the format below"]
    for e in binding:
        finding, entry_problems = entry_lines(e, sections.get(e["id"]), corpus, need_docs)
        if entry_problems:
            failing[e["id"]] = entry_problems
            if exists:
                lines += entry_problems
        elif finding:
            findings[finding.replace(" ", "_")] = findings.get(finding.replace(" ", "_"), 0) + 1
    details = dict(launched=True, entries=ids, findings=findings, **counts)
    if not failing:
        log("paycheck_gate", "PreToolUse", "allow", ids, reason="paychecks_ok", **details)
        allow_context(CARRY)
        return
    if thin >= MAX_THIN_DENIALS:
        log("paycheck_gate", "PreToolUse", "allow", list(failing), reason="limit", failing=list(failing), **details)
        allow_context(CARRY)
        return
    if other_gate_denies(event):
        log("paycheck_gate", "PreToolUse", "allow", list(failing), reason="memo_gate_first", failing=list(failing),
            **details)
        return
    log("paycheck_gate", "PreToolUse", "deny", list(failing), kind="paychecks", failing=list(failing), **details)
    deny(GATE_PREFIX + " " + THIN_PHRASE + ". Check each entry of out/paymap.md against the accounts before you "
         "write out/answer.md:\n" + "\n".join(cap_lines(with_dash(lines))) + "\n" + PAYCHECKS_FORMAT + "\n" + CARRY)


# ---------------------------------------------------------------- order hint

HINT = ("Order of work, continued: this task has a second subagent beside the inverter. After you have read the "
        "documents, launch the `incentives` subagent (Agent tool, subagent_type \"incentives\") as well as the "
        "`inverter`, in either order; each works from the documents alone and neither sees the other's file. "
        "`incentives` writes out/paymap.md: what management is paid for and where in the accounts that would show. "
        "Then write out/responses.md (your answers to the postmortem) and out/paychecks.md (your check of each "
        "pay-map entry against the accounts), and only then out/answer.md, carrying each entry and your finding "
        "into the memo where you judge management. Writing out/answer.md is refused until both files are done.\n"
        + PAYCHECKS_FORMAT + "\nUse exactly these labels, one line each. `confirmed` and `refuted` need a passage "
        "you read yourself in the documents, not the pay map's own source passage; `not found` is an honest "
        "answer when you looked and the accounts show nothing either way.")


def run_order(event):
    if not os.path.isfile(os.path.join(os.environ["CLAUDE_PROJECT_DIR"], "TASK.md")):
        return  # not a run's export (e.g. a development session in this repo)
    log("incentives_hint", "SessionStart", "context", [])
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": HINT}}))


# ---------------------------------------------------------------- entry point

HOOKS = {
    "brief": ("incentives_prompt", "PreToolUse", run_brief),
    "limits": ("incentives_paths", "PreToolUse", run_limits),
    "paymap": ("paymap_check", "SubagentStop", run_paymap),
    "paychecks": ("paycheck_gate", "PreToolUse", run_paychecks),
    "order": ("incentives_hint", "SessionStart", run_order),
}


def main(argv):
    if len(argv) != 2 or argv[1] not in HOOKS:
        print("usage: incentives.py brief|limits|paymap|paychecks|order", file=sys.stderr)
        return 1
    name, event_name, fn = HOOKS[argv[1]]
    try:
        event = json.load(sys.stdin)
        fn(event)
    except Exception as exc:
        # Fail open: a non-zero exit other than 2 is a non-blocking error. (run_brief
        # and run_limits deny by themselves what must not go through.)
        print("incentives %s: %s: %s" % (argv[1], type(exc).__name__, exc), file=sys.stderr)
        log(name, event_name, "error", [], error="%s: %s" % (type(exc).__name__, exc))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
