"""The figure grader (#99, spec #97): ``rig grade <run_dir>`` -> ``<run_dir>/figures.json``.

Runs on a collected run after the run, never inside one. Not a RUNNER_FILES
module: the run path never imports it.

**Extraction (in code).** A *figure* is a number token in the run's
``answer.md`` that does not appear verbatim in the case's documents or
``TASK.md``, read from the case repo at the run's case commit
(``record.json``'s ``case_set_ref``). The rules, pinned by
``tests/test_grade.py``:

* A number token is digits with optional comma thousands groups and an
  optional decimal part (``1,250.0``, ``98.6``, ``15``), not glued to a
  letter, digit, ``_`` or ``.`` on either side (``FY2013``, ``Q3``,
  ``01_report``, ``5th`` and the ``1`` of ``3.2.1`` are not tokens). A
  currency sign before it (``£ $ €``) and a unit after it (``%``, ``x``,
  ``×``, ``bn``, ``m``, ``k``, ``p``, ``pc``) are part of the token's text, not of
  its number.
* **Verbatim** means the number, commas removed, equals some number in
  the documents or ``TASK.md``, commas removed (``1250.0`` matches
  ``1,250.0``; ``12.4`` does not match ``12.40``), **with the same kind of
  unit** (#100): a percentage (``%``, ``pc``; ``per cent``), pence (``p``;
  ``pence``), a multiple (``x``, ``×``; ``times``) or money (a currency sign
  or ``GBP``/``USD``, or a scale ``m``/``bn``/``k``; ``million``). So ``70p``
  is a figure even with ``£70m`` in the documents, and ``8.6%`` even with
  ``£8.6m``. A number in a document table takes its kind from the row label
  (``%``, ``margin``, ``rate``, ``growth``, ``return on``, ``yield`` ->
  percentage; ``(p)``, ``pence``, ``per share`` -> pence; ``cover``,
  ``times`` -> multiple; otherwise money). A token with no unit matches the
  number with any unit or none; one with no unit that opens a range takes
  the unit of the range's other end (the ``150`` of ``150–200p`` is pence).
* Excluded: **years** (a bare 4-digit 1900-2099 with no currency sign or
  unit) and a 2-digit year suffix after one (``2013/14``, ``2013-14``);
  **numbering** (an integer that opens a line, after any ``#``, ``-``, ``*``
  or ``>`` markers, followed by ``.`` or ``)``; an integer after ``section``,
  ``note``, ``page``, ``part``, ``item``, ``step``, ``table``, ``No.``,
  ``#`` and the like); **tiny integers** (0-10 with no currency sign or
  unit: ``3 years``; ``3%`` and ``£5m`` are kept).
* Each figure gets its **sentence**: the answer is read line by line
  (front matter skipped); a table row is one sentence; other lines are split
  after ``.``/``!``/``?`` followed by a space, keeping a leading list marker
  with the first sentence. Identical ``(token, sentence)`` pairs are kept
  once. Figures are graded in answer order; ``--max-figures N`` grades the
  first N.

**Grading (LLM).** One ``claude -p`` call per figure (:data:`MODEL` at
:data:`EFFORT`), no tools (``--tools ""``), no settings files
(``--setting-sources ""``), no MCP servers, no slash commands, no session
persistence, ``--output-format json``, in an empty temp folder, with the
environment of ``rig/runline.py``'s run line stripped the same way
(``MUNGER_*``, ``CLAUDE*``, ``ANTHROPIC_*`` and its ``ENV_DROP``). The
system prompt (``--system-prompt-file``) is :data:`GRADER_PROMPT`, then the
documents (``TASK.md`` first), then the answer, identical for every figure
of a run so it caches across calls (the first call runs alone to write the
cache, then ``--jobs`` calls at a time); stdin is the per-figure question,
:data:`FIGURE_QUESTION`. The grader never sees the answer key, the arm, the
branch, the experiment or the run ID. ``grader_prompt_hash`` is the sha256
of ``GRADER_PROMPT + FIGURE_QUESTION``.

**Validation (in code).** The model must reply with one JSON object
(optionally in a single fenced block): ``verdict`` (``correct``,
``assumption`` or ``wrong``), ``quotes`` (a list of strings), ``recomputed``
(a string, a number or null), ``material`` (a bool) and ``reason`` (a
string). Anything else is ``ungradable``. So is a ``correct`` or ``wrong``
grade without a quote, and any grade with a quote that is not in the
documents or ``TASK.md`` after normalising (whitespace runs collapsed, and
the Markdown formatting characters ``|``, ``*`` and backticks dropped). A
grader call that fails (non-zero exit, no result object, ``is_error``) is
``ungradable`` with an ``error``, and ``rig grade`` then exits 1 after
writing ``figures.json``.

**Totals.** ``figures_checked`` = correct + wrong; ``figure_errors`` = wrong
and material; plus the count of each verdict. ``grader_cost_usd`` is the sum
of the CLI's ``total_cost_usd`` (null if no call reported one).
"""

import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from rig import caseset, paths, runline

SCHEMA = 1
FIGURES_FILE = "figures.json"
MODEL = "claude-sonnet-5-5"
EFFORT = "medium"
DEFAULT_JOBS = 4
CALL_TIMEOUT_SECONDS = 600

VERDICTS = ("correct", "assumption", "wrong")
UNGRADABLE = "ungradable"

GRADER_VERSION = 3  # 2: #100's calibration policies (assumption arithmetic, hedged tolerance,
# materiality); 3: answer_quotes, the answer's own inputs, checked against the answer

GRADER_PROMPT = """\
You check one figure in an investment answer against the documents the answer \
was written from.

Below are the documents (the task statement first, then the company's \
documents) and then the answer. The user names one figure from the answer and \
the sentence it appears in. Work out whether that figure is right, using the \
documents and, where the figure is built on them, the answer's own stated \
assumptions and earlier figures.

Verdicts:
- "correct": the figure follows from its inputs. The inputs are read \
correctly, every step of the arithmetic is right, and the definition, units \
and period are the right ones, within the tolerance below.
- "wrong": beyond the tolerance, the figure misreads an input, gets the \
arithmetic wrong at any step, uses the wrong definition, units or period, or \
attributes to the documents something they do not contain.
- "assumption": the figure IS an input the answer itself chooses: an assumed \
multiple, discount rate, growth rate, margin, scenario input or judgement, \
presented as its own choice.

Assumptions and arithmetic. Only an input the answer itself chooses is an \
assumption. Do not judge whether that premise is sensible, but check the \
arithmetic done on it. A value, price, range end or percentage computed from \
the answer's assumptions, from the documents or from earlier figures in the \
answer is checkable: recompute the whole chain yourself from the documents and \
the stated assumptions, not just the last step, and an error carried from an \
earlier step makes this figure wrong too. For example, if an answer assumes \
"6x profit of 40" and says the business is "worth about 260", the 6x is an \
assumption, but the 260 is wrong (6 x 40 = 240, about 8% off); a per-share \
value that then divides 260 by the share count is wrong as well.

Tolerance. A figure stated plainly may differ from the true value only by \
rounding of its last displayed digit, or about 1%. A figure the answer hedges \
with "about", "roughly", "around", "approximately", "c." or "~" (including \
both ends of a hedged range) is correct if it is within 5% of the true value, \
and wrong beyond 5%. For example, "about 52" against a true 50.4 is correct \
(3% off), "about 56" against 50.4 is wrong (11% off), and a plain "51.6" \
against 50.4 is wrong (2% off).

"material": true if the figure feeds the valuation or the verdict reasoning, \
however small the error, or if it is wrong by more than 5%; otherwise false. A \
wrong figure in a valuation, per-share value, multiple, margin of safety or \
expected return is material even when it is only 2% off.

"quotes": the inputs you used, each copied character for character from the \
documents (never from the answer): a short phrase, a sentence or one table \
row. A "correct" or "wrong" verdict needs at least one quote. Quotes are \
checked mechanically; one that is not in the documents voids the grade.

"answer_quotes": the inputs you took from the answer itself (its own stated \
assumptions or earlier figures), each copied character for character from the \
answer, or [] if none. Never put answer text in "quotes", and never put \
document text here. These are checked mechanically against the answer.

"recomputed": the value you get, as a short string with its units, or null \
if there is nothing to recompute. Compare it with the figure before you choose \
the verdict: if they agree within the tolerance, the figure is not "wrong".

"reason": one or two sentences: how you recomputed it, or what the answer got \
wrong.

Reply with exactly one JSON object and nothing else:
{"verdict": "correct" | "wrong" | "assumption", "quotes": ["..."], \
"answer_quotes": ["..."], "recomputed": "..." | null, "material": true | false, \
"reason": "..."}
"""

FIGURE_QUESTION = """\
Check this figure from the answer.

FIGURE: {token}
SENTENCE: {sentence}

Reply with the JSON object only.
"""

PROMPT_HASH = hashlib.sha256((GRADER_PROMPT + FIGURE_QUESTION).encode("utf-8")).hexdigest()


class GradeError(Exception):
    """A run directory can't be graded (refused before any grader call)."""


# -- extraction ----------------------------------------------------------------------

_TOKEN_RE = re.compile(
    r"(?<![\w.])(?P<prefix>[£$€])?"
    r"(?P<core>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?!\.\d)(?!,\d)"
    r"(?P<suffix>%|x|×|bn|m|k|pc|p)?"
    r"(?![\w])")
_YEAR_RE = re.compile(r"(?:19|20)\d\d\Z")
_YEAR_BEFORE_RE = re.compile(r"(?<!\d)(?:19|20)\d\d[/\-–]\Z")
_LABEL_BEFORE_RE = re.compile(
    r"(?:\b(?:sections?|parts?|notes?|pages?|items?|steps?|points?|questions?|tables?|"
    r"figures?|appendix|appendices|chapters?|paragraphs?|para|no\.?|number)\s*|#\s*|§\s*)\Z",
    re.I)
_MARKER_RE = re.compile(r"\s*(?:(?:#+|[-*+>]|\d+[.)])\s+)*")
_LINE_START_RE = re.compile(r"\s*(?:(?:#+|[-*+>])\s+)*\Z")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
TINY_MAX = 10


def _plain(core):
    return core.replace(",", "")


_CORPUS_NUM_RE = re.compile(
    r"(?<![\w.])(?P<pre>(?:GBP|USD|EUR|US\$|[£$€])\s?)?"
    r"(?P<core>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?!\.\d)(?!,\d)"
    r"(?P<post>\s?(?:%|per\s?cent\b|pc\b|pence\b|p\b|x\b|×|times\b|bn\b|billion\b|"
    r"m\b|million\b|k\b))?")
_RANGE_END_RE = re.compile(
    r"\s?(?:–|—|-|to)\s?[£$€]?(?:\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(%|x|×|bn|m|k|pc|p)(?!\w)")
_UNIT_KIND = {"%": "pct", "percent": "pct", "per cent": "pct", "pc": "pct",
              "p": "pence", "pence": "pence", "x": "mult", "×": "mult", "times": "mult",
              "bn": "money", "billion": "money", "m": "money", "million": "money", "k": "money"}
_ROW_PCT_RE = re.compile(r"%|margin|\brate\b|growth|return on|yield", re.I)
_ROW_PENCE_RE = re.compile(r"\(p\)|pence|per share", re.I)
_ROW_MULT_RE = re.compile(r"\bcover\b|\btimes\b|\(x\)", re.I)
BARE = "bare"


def _kind(prefix, suffix):
    """A number's unit kind: ``pct``, ``pence``, ``mult``, ``money`` or ``bare``."""
    suffix = " ".join((suffix or "").split()).lower()
    if suffix:
        return _UNIT_KIND.get(suffix, "money" if prefix else BARE)
    return "money" if prefix else BARE


def _row_kind(label):
    if _ROW_PCT_RE.search(label):
        return "pct"
    if _ROW_PENCE_RE.search(label):
        return "pence"
    if _ROW_MULT_RE.search(label):
        return "mult"
    return "money"


def corpus_numbers(texts):
    """``{number (commas removed): {unit kinds it appears with}}`` in ``texts``."""
    out = {}
    for text in texts:
        for line in text.splitlines():
            row = line.strip().startswith("|")
            label = line.strip().strip("|").split("|")[0] if row else ""
            for m in _CORPUS_NUM_RE.finditer(line):
                kind = _kind(m.group("pre"), m.group("post"))
                if row and kind == BARE:
                    kind = _row_kind(label)
                out.setdefault(_plain(m.group("core")), set()).add(kind)
    return out


def _token_kind(m, line):
    kind = _kind(m.group("prefix"), m.group("suffix"))
    if kind == BARE:
        end = _RANGE_END_RE.match(line, m.end())
        if end:
            kind = _kind(None, end.group(1))
    return kind


def _verbatim(m, line, known):
    kinds = known.get(_plain(m.group("core")))
    return bool(kinds) and (_token_kind(m, line) in kinds or _token_kind(m, line) == BARE)


def _excluded(m, line):
    core, prefix, suffix = m.group("core"), m.group("prefix"), m.group("suffix")
    integer = core.isdigit()
    bare = not prefix and not suffix
    before = line[:m.start()]
    after = line[m.end():]
    if bare and _YEAR_RE.match(core):
        return True
    if bare and len(core) == 2 and _YEAR_BEFORE_RE.search(before):
        return True
    if integer and bare and _LINE_START_RE.match(before) and re.match(r"[.)](\s|\Z)", after):
        return True
    if integer and bare and _LABEL_BEFORE_RE.search(before):
        return True
    if integer and bare and int(core) <= TINY_MAX:
        return True
    return False


def _body_lines(answer):
    lines = answer.splitlines()
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return lines[i + 1:]
    return lines


def _sentences(line):
    """``[(start offset in line, sentence)]`` for one answer line."""
    stripped = line.strip()
    if not stripped:
        return []
    if stripped.startswith("|"):
        return [(0, stripped)]
    marker = _MARKER_RE.match(line).end()
    out = []
    pos = marker
    for piece in _SENTENCE_SPLIT_RE.split(line[marker:]):
        start = line.index(piece, pos)
        out.append((start, piece))
        pos = start + len(piece)
    if out:
        out[0] = (0, line[:marker].lstrip() + out[0][1])
    return [(s, t.strip()) for s, t in out if t.strip()]


def extract(answer, documents):
    """The figures in ``answer``: ``[{"token", "sentence"}]`` in answer order.

    ``documents``: the texts a figure must not appear in verbatim
    (``TASK.md`` and the case's documents).
    """
    known = corpus_numbers(documents)
    seen = set()
    figures = []
    for line in _body_lines(answer):
        sentences = _sentences(line)
        for m in _TOKEN_RE.finditer(line):
            if _verbatim(m, line, known) or _excluded(m, line):
                continue
            sentence = [t for s, t in sentences if s <= m.start()][-1]
            token = m.group(0)
            if (token, sentence) in seen:
                continue
            seen.add((token, sentence))
            figures.append({"token": token, "sentence": sentence})
    return figures


# -- validation ----------------------------------------------------------------------

def _normalise(text):
    return " ".join(re.sub(r"[|*`]", " ", text).split())


def _parse_reply(text):
    """The model's reply as a dict, or raise ValueError naming what is wrong."""
    text = text.strip()
    fence = re.fullmatch(r"```(?:json)?\s*\n(.*?)\n?```", text, re.S)
    if fence:
        text = fence.group(1)
    try:
        reply = json.loads(text)
    except ValueError as exc:
        raise ValueError("reply is not JSON (%s)" % exc)
    if not isinstance(reply, dict):
        raise ValueError("reply is not a JSON object")
    missing = [k for k in ("verdict", "quotes", "recomputed", "material", "reason") if k not in reply]
    if missing:
        raise ValueError("reply lacks %s" % ", ".join(missing))
    if reply["verdict"] not in VERDICTS:
        raise ValueError("verdict %r is not one of %s" % (reply["verdict"], ", ".join(VERDICTS)))
    quotes = reply["quotes"]
    if not isinstance(quotes, list) or not all(isinstance(q, str) for q in quotes):
        raise ValueError("quotes is not a list of strings")
    answer_quotes = reply.setdefault("answer_quotes", [])
    if not isinstance(answer_quotes, list) or not all(isinstance(q, str) for q in answer_quotes):
        raise ValueError("answer_quotes is not a list of strings")
    rec = reply["recomputed"]
    if isinstance(rec, bool) or not (rec is None or isinstance(rec, (str, int, float))):
        raise ValueError("recomputed is not a string, a number or null")
    if not isinstance(reply["material"], bool):
        raise ValueError("material is not true or false")
    if not isinstance(reply["reason"], str):
        raise ValueError("reason is not a string")
    return reply


def judge(text, corpus, answer_corpus=""):
    """One figure's grade from the model's reply ``text``; ``corpus`` is the
    normalised documents and ``answer_corpus`` the normalised answer. Returns
    the record's verdict fields."""
    try:
        reply = _parse_reply(text)
    except ValueError as exc:
        return {"verdict": UNGRADABLE, "quotes": [], "answer_quotes": [], "recomputed": None,
                "material": None, "reason": "ungradable: %s" % exc, "raw_reply": text[:2000]}
    out = {"verdict": reply["verdict"], "quotes": reply["quotes"],
           "answer_quotes": reply["answer_quotes"],
           "recomputed": reply["recomputed"], "material": reply["material"],
           "reason": reply["reason"]}
    problem = None
    if reply["verdict"] in ("correct", "wrong") and not any(q.strip() for q in reply["quotes"]):
        problem = "a %s grade without a quote" % reply["verdict"]
    for q in reply["quotes"]:
        if not _normalise(q) or _normalise(q) not in corpus:
            problem = "quote not found in the documents: %r" % q
            break
    for q in reply["answer_quotes"]:
        if not problem and (not _normalise(q) or _normalise(q) not in answer_corpus):
            problem = "answer quote not in the answer: %r" % q
    if problem:
        out.update(verdict=UNGRADABLE, model_verdict=reply["verdict"],
                   reason="ungradable: %s (grader said %s: %s)" % (problem, reply["verdict"],
                                                                     reply["reason"]))
    return out


# -- the grader call -----------------------------------------------------------------

def call_argv(system_prompt_file):
    """The grader's ``claude`` command line (the question goes on stdin)."""
    return ["claude", "-p", "--model", MODEL, "--effort", EFFORT,
            "--tools", "", "--setting-sources", "", "--strict-mcp-config",
            "--disable-slash-commands", "--no-session-persistence",
            "--output-format", "json", "--max-turns", "1",
            "--system-prompt-file", str(system_prompt_file)]


def call_environment(parent):
    """``parent`` stripped as ``runline.environment`` strips a run's, with
    auto memory off; nothing added that names a run or a root."""
    env = {k: v for k, v in parent.items()
           if not k.startswith(runline.ENV_DROP_PREFIXES) and k not in runline.ENV_DROP}
    env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] = "1"
    return env


def system_prompt(documents, answer):
    """:data:`GRADER_PROMPT`, then the documents, then the answer."""
    parts = [GRADER_PROMPT, "\n<documents>\n"]
    for name, text in documents:
        parts.append('<document name="%s">\n%s\n</document>\n' % (name, text.rstrip("\n")))
    parts.append("</documents>\n\n<answer>\n%s\n</answer>\n" % answer.rstrip("\n"))
    return "".join(parts)


def _call(figure, prompt_file, cwd, env):
    """Grade one figure: ``(raw reply text or None, cost or None, error or None)``."""
    question = FIGURE_QUESTION.format(token=figure["token"], sentence=figure["sentence"])
    try:
        res = subprocess.run(call_argv(prompt_file), input=question, cwd=cwd, env=env,
                             capture_output=True, text=True, timeout=CALL_TIMEOUT_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return None, None, "grader call failed: %s" % exc
    try:
        result = json.loads(res.stdout)
    except ValueError:
        result = None
    cost = None
    if isinstance(result, dict):
        c = result.get("total_cost_usd")
        cost = c if isinstance(c, (int, float)) and not isinstance(c, bool) else None
    if res.returncode != 0 or not isinstance(result, dict) or result.get("is_error") \
            or not isinstance(result.get("result"), str):
        detail = (res.stderr.strip() or res.stdout.strip())[:500]
        return None, cost, "grader call failed: exit %s: %s" % (res.returncode, detail)
    return result["result"], cost, None


# -- the run directory ---------------------------------------------------------------

def _load_run(run_dir, env):
    run_dir = Path(run_dir)
    if not run_dir.is_dir():
        raise GradeError("no run directory %s" % run_dir)
    record_file = paths.run_record_file(run_dir)
    if not record_file.is_file():
        raise GradeError("no %s in %s" % (record_file.name, run_dir))
    try:
        record = json.loads(record_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise GradeError("cannot read %s: %s" % (record_file, exc))
    if not isinstance(record, dict):
        raise GradeError("%s is not a JSON object" % record_file)
    answer_file = paths.run_answer_file(run_dir)
    if answer_file.is_symlink() or not answer_file.is_file():
        raise GradeError("no %s in %s" % (answer_file.name, run_dir))
    try:
        answer = answer_file.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise GradeError("cannot read %s: %s" % (answer_file, exc))
    case_id = record.get("case_id")
    commit = record.get("case_set_ref")
    try:
        caseset.check_case_id(case_id)
    except caseset.CaseError as exc:
        raise GradeError("%s: case_id: %s" % (record_file, exc))
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
        raise GradeError("%s: case_set_ref must be the case commit SHA, got %r"
                         % (record_file, commit))
    try:
        tree = caseset.case_tree_hash(case_id, env, commit=commit)
        if record.get("case_tree") is not None and record["case_tree"] != tree:
            raise GradeError("%s: case_tree %s is not cases/%s at %s (%s)"
                             % (record_file, record["case_tree"], case_id, commit, tree))
        documents = [("TASK.md", caseset.read_at(commit, paths.task_file(case_id, env), env))]
        repo = paths.cases_repo(env)
        for _mode, kind, rel in sorted(caseset.tree_entries(
                commit, paths.documents_dir(case_id, env), env), key=lambda e: e[2]):
            if kind == "blob":
                documents.append((rel.rsplit("/", 1)[-1], caseset.read_at(commit, repo / rel, env)))
    except caseset.CaseError as exc:
        raise GradeError(str(exc))
    if documents[0][1] is None:
        raise GradeError("no cases/%s/TASK.md at %s" % (case_id, commit))
    if len(documents) == 1:
        raise GradeError("no documents in cases/%s at %s" % (case_id, commit))
    return run_dir, record, answer, case_id, commit, documents


def grade_run(run_dir, max_figures=None, jobs=DEFAULT_JOBS, env=None):
    """Grade the run in ``run_dir`` and write its ``figures.json`` (atomically).

    Returns ``(figures.json dict, [call errors])``. Raises :class:`GradeError`
    before any grader call if the run can't be graded.
    """
    env = dict(os.environ) if env is None else dict(env)
    run_dir, record, answer, case_id, commit, documents = _load_run(run_dir, env)
    texts = [t for _n, t in documents]
    candidates = extract(answer, texts)
    figures = candidates if max_figures is None else candidates[:max_figures]
    corpus = _normalise("\n".join(texts))
    answer_corpus = _normalise(answer)
    call_env = call_environment(env)
    workdir = tempfile.mkdtemp(prefix="rig-grade-")
    try:
        prompt_file = Path(workdir) / "system.md"
        prompt_file.write_text(system_prompt(documents, answer), encoding="utf-8")
        def call(figure):
            return _call(figure, prompt_file, workdir, call_env)
        # The first call alone writes the prompt cache; the rest read it.
        replies = [call(f) for f in figures[:1]]
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            replies += list(pool.map(call, figures[1:]))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
    graded, errors, costs = [], [], []
    for figure, (text, cost, error) in zip(figures, replies):
        rec = dict(figure)
        if error:
            errors.append("%s: %s" % (figure["token"], error))
            rec.update(verdict=UNGRADABLE, quotes=[], answer_quotes=[], recomputed=None, material=None,
                       reason="ungradable: %s" % error, error=error)
        else:
            rec.update(judge(text, corpus, answer_corpus))
        if cost is not None:
            costs.append(cost)
        graded.append(rec)
    count = {v: sum(f["verdict"] == v for f in graded) for v in VERDICTS + (UNGRADABLE,)}
    totals = {
        "figures_checked": count["correct"] + count["wrong"],
        "figure_errors": sum(f["verdict"] == "wrong" and f["material"] is True for f in graded),
        "correct": count["correct"], "wrong": count["wrong"],
        "assumption": count["assumption"], "ungradable": count[UNGRADABLE],
    }
    out = {
        "schema": SCHEMA,
        "run_id": record.get("run_id") or run_dir.name,
        "case_id": case_id,
        "case_commit": commit,
        "model": MODEL,
        "effort": EFFORT,
        "grader_prompt_hash": PROMPT_HASH,
        "grader_version": GRADER_VERSION,
        "graded_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "candidates": len(candidates),
        "max_figures": max_figures,
        "totals": totals,
        "grader_cost_usd": sum(costs) if costs else None,
        "figures": graded,
    }
    target = run_dir / FIGURES_FILE
    tmp = run_dir / (".%s.tmp-%d" % (FIGURES_FILE, os.getpid()))
    try:
        tmp.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(str(tmp), str(target))
    finally:
        if tmp.exists():
            tmp.unlink()
    return out, errors


# -- rig grade -----------------------------------------------------------------------

def run(args):
    """``rig grade <run_dir> [--max-figures N] [--jobs N]``: write figures.json, print its path."""
    try:
        out, errors = grade_run(args.run_dir, args.max_figures, args.jobs)
    except GradeError as exc:
        print("rig grade: refused: %s" % exc, file=sys.stderr)
        return 1
    for error in errors:
        print("rig grade: %s" % error, file=sys.stderr)
    t = out["totals"]
    print(Path(args.run_dir) / FIGURES_FILE)
    print("rig grade: %d figures of %d graded: %d correct, %d wrong (%d material), "
          "%d assumption, %d ungradable; cost %s"
          % (len(out["figures"]), out["candidates"], t["correct"], t["wrong"], t["figure_errors"],
             t["assumption"], t["ungradable"],
             "n/a" if out["grader_cost_usd"] is None else "$%.4f" % out["grader_cost_usd"]),
          file=sys.stderr)
    return 1 if errors else 0
