"""Full-read diagnostic (#33): line share per report, attributed per tool call.

The scorer (``rig/score.py``) counts a report as read when its sensor, its
last line, shows up in any tool result, so a ``tail -n 1`` counts. This
diagnostic tells real reading from skimming report endings (#20 stories 24,
60): it measures how much of each report the agent was actually shown.

Definitions
-----------

* A **tool result** is exactly what :func:`rig.score.tool_results` returns:
  main agent and subagents alike, including a subagent's reply (the
  ``Agent`` call's own result). Assistant text, tool inputs (a report pasted
  into a ``Write``), hook output and the ``result`` event are not.
* **Line share** of a report = its content lines covered by tool results
  attributed to it / its content lines. **Full read** = line share is 1.0.
* **Attribution.** Each tool result is attributed to at most one report:
  the one whose content lines it matches most. Only that report gets credit
  for the result's lines, so a summary that repeats another report's table
  counts for that other report, not for the one it was meant to summarise.
  * **Ties.** If several reports share the top count, the result goes to
    the one the call names: the tied report whose file name appears in a
    string of the call's input (``Read``'s ``file_path``, a ``Bash``
    command, an ``Agent`` prompt), as a whole file name: ``notes.md``
    inside ``board_notes.md`` or ``notes.md.bak`` does not count. If none
    or more than one is named, the result is attributed to no report. A
    result matching no content line is attributed to none.
  * Attribution is by content only otherwise: a ``Read`` of report A is
    attributed to A because its lines are A's, not because of its path. So
    reading one's own notes back counts for the report they copy, and
    ``offset``/``limit`` pages, ``cat``, ``sed -n``, ``head``, ``tail`` and
    subagent reads are all handled the same way. ``tool_use_result``
    (``file.startLine``/``numLines``/``totalLines``) is not used: Bash and
    subagent results have no such positions.

Line matching
-------------

Both a report and a tool result are split into lines (on ``\\n``; a trailing
``\\r`` goes with the whitespace below). Then:

1. **Prefixes** (tool results only). On every line, a line-number prefix
   ``<spaces><digits><TAB>`` is removed: that is ``Read``'s ``N\\t`` (checked
   against real Claude Code 2.1.341: unpadded, one per line, the file's
   final newline showing as an empty numbered line), and ``cat -n``/``nl``
   output, also when a subagent quotes them, and both prefixes of a ``Read``
   of saved ``cat -n`` output (at most two per line). The older ``N→`` form
   is removed too. On ``Grep`` results only, ``N:``/``N-`` (content and
   context lines) and ``/abs/path:N:`` are removed as well.
2. **Whitespace.** Runs of whitespace (spaces, tabs, NBSP, ``\\r``) become one
   space; leading and trailing whitespace goes.
3. **Markdown table rows.** Whitespace next to ``|`` is removed and the
   outer pipes are stripped, so ``| a |  b |``, ``|a|b|`` and ``a | b`` are
   the same row. A re-padded table counts; anything else that differs (case,
   punctuation, ``**bold**``) does not.
4. **Trivial lines** are not content: a normalised line with fewer than
   :data:`MIN_LINE_ALNUM` letters or digits (blank lines, ``---``, ``***``,
   ``|---|:---:|``, a bare ``#``). They match everywhere, so they are left
   out of the matching and out of the denominator.
5. **Duplicates.** Lines are counted with multiplicity. A line appearing k
   times in a report is k content lines; a result showing it j times
   matches min(j, k) of them. Credit from several attributed results adds up
   per line, capped at k, so paged reads add up and reading a report twice
   never exceeds 1.0.

A line is matched whole: a report line cut short (e.g. by ``Read``'s
per-line character cap or ``cut``) does not match. A report with no content
lines has line share 0.0 and is never a full read.

Inputs
------

The dossier is read from the case repo (``MUNGER_CASES``) at a git tree:
``record.json``'s ``case_tree`` when the run record has one, else the answer
key's ``case_tree`` (the tree the key was written against). Reports are the
key's ``reports``, in key order.

Public API (for ``rig score --full-read`` and the reporter, #49):

* :func:`full_read_run`: a run directory -> the diagnostic dict.
* :func:`full_read_transcript`: parsed events + key + dossier -> same dict.
* :func:`attribute`: tool results + dossier -> one :class:`Attribution` per
  result.
* :func:`load_dossier`: the case's report texts at a tree.

Errors raise :class:`rig.score.ScoreError`. Not a RUNNER_FILES module.
"""

import json
import re
import subprocess
from collections import Counter, namedtuple
from pathlib import Path

from rig import keys, paths, score

MIN_LINE_ALNUM = 3

_NUMBER_PREFIX = re.compile(r"^(?:[ \t]*\d+(?:\t|→)){1,2}")
_GREP_PREFIX = re.compile(r"^(?:/[^\n]*?:)?\d+[:-]")
_PIPE = re.compile(r"\s*\|\s*")

Attribution = namedtuple("Attribution", "tool_use_id report matched")
Attribution.__doc__ = """Where one tool result went.

``tool_use_id``: the call; ``report``: the report file it is attributed to,
or None; ``matched``: how many of that report's content lines it matches
(with multiplicity; 0 when ``report`` is None).
"""


def normalise(line):
    """A line's comparable form: whitespace collapsed, table cell padding and outer pipes removed."""
    line = " ".join(line.split())
    if "|" in line:
        line = _PIPE.sub("|", line).strip("|")
    return line


def is_content(norm):
    """True if a normalised line has at least ``MIN_LINE_ALNUM`` letters or digits."""
    n = 0
    for ch in norm:
        if ch.isalnum():
            n += 1
            if n >= MIN_LINE_ALNUM:
                return True
    return False


def content_lines(text):
    """The content lines of a report's text (normalised), as a Counter."""
    counts = Counter()
    for raw in text.split("\n"):
        norm = normalise(raw)
        if is_content(norm):
            counts[norm] += 1
    return counts


def result_lines(result):
    """The content lines of a tool result (prefixes stripped, normalised), as a Counter."""
    grep = result.tool_name == "Grep"
    counts = Counter()
    for raw in result.text.split("\n"):
        raw = _NUMBER_PREFIX.sub("", raw, count=1)
        if grep:
            raw = _GREP_PREFIX.sub("", raw, count=1)
        norm = normalise(raw)
        if is_content(norm):
            counts[norm] += 1
    return counts


def _input_strings(value, depth=0):
    if isinstance(value, str):
        yield value
    elif depth < 3 and isinstance(value, dict):
        for v in value.values():
            yield from _input_strings(v, depth + 1)
    elif depth < 3 and isinstance(value, list):
        for v in value:
            yield from _input_strings(v, depth + 1)


def _names(name, s):
    """True if ``s`` names the file ``name``: not as part of a longer file name."""
    return re.search(r"(?<![\w.-])%s(?!\.?[\w-])" % re.escape(name), s) is not None


class _Index:
    """Content lines of every report, and a line -> reports index."""

    def __init__(self, dossier):
        self.files = [name for name, _ in dossier]
        self.counts = [content_lines(text) for _, text in dossier]
        self.where = {}
        for i, counts in enumerate(self.counts):
            for line, k in counts.items():
                self.where.setdefault(line, []).append((i, k))

    def attribute(self, result):
        """``(report index or None, matched, the result's line Counter)``."""
        lines = result_lines(result)
        matched = [0] * len(self.files)
        for line, j in lines.items():
            for i, k in self.where.get(line, ()):
                matched[i] += min(j, k)
        best = max(matched) if matched else 0
        if best == 0:
            return None, 0, lines
        tied = [i for i, m in enumerate(matched) if m == best]
        if len(tied) > 1:
            strings = list(_input_strings(result.tool_input))
            named = [i for i in tied if any(_names(self.files[i], s) for s in strings)]
            if len(named) != 1:
                return None, 0, lines
            tied = named
        return tied[0], best, lines


def attribute(results, dossier):
    """Attribute each tool result to at most one report.

    ``results``: :class:`rig.score.ToolResult` list (:func:`rig.score.tool_results`).
    ``dossier``: ``[(file, text)]``. Returns one :class:`Attribution` per
    result, in order. The rules are in the module docstring.
    """
    index = _Index(dossier)
    out = []
    for r in results:
        i, matched, _ = index.attribute(r)
        out.append(Attribution(r.tool_use_id, None if i is None else index.files[i], matched))
    return out


def full_read_transcript(events, key, dossier):
    """The full-read diagnostic for one run's parsed transcript.

    ``events``: parsed stream-json (:func:`rig.score.load_transcript`);
    ``key``: :func:`rig.keys.load_key`'s dict (its ``reports`` give the order);
    ``dossier``: ``[(file, text)]`` covering every report in the key.
    Returns (JSON-ready, no report text in it)::

        {"reports": [{"file": str,
                      "line_share": float,      # in [0, 1]
                      "full_read": bool,        # line_share == 1.0
                      "lines": int,             # content lines (the denominator)
                      "lines_covered": int,
                      "attributed_calls": int}, ...],   # in key order
         "full_reads": int,
         "full_read_rate": float,               # full_reads / reports
         "mean_line_share": float,
         "unattributed_calls": int}             # tool results attributed to none
    """
    texts = dict(dossier)
    files = [r["file"] for r in key["reports"]]
    missing = [f for f in files if f not in texts]
    if missing:
        raise score.ScoreError("dossier has no text for %s" % ", ".join(missing))
    index = _Index([(f, texts[f]) for f in files])
    seen = [Counter() for _ in files]
    calls = [0] * len(files)
    unattributed = 0
    for result in score.tool_results(events):
        i, _, lines = index.attribute(result)
        if i is None:
            unattributed += 1
            continue
        calls[i] += 1
        seen[i].update(lines)
    reports = []
    for i, f in enumerate(files):
        counts = index.counts[i]
        total = sum(counts.values())
        covered = sum(min(k, seen[i][line]) for line, k in counts.items())
        share = covered / total if total else 0.0
        reports.append({
            "file": f,
            "line_share": share,
            "full_read": bool(total) and covered == total,
            "lines": total,
            "lines_covered": covered,
            "attributed_calls": calls[i],
        })
    n = len(reports)
    full = sum(1 for r in reports if r["full_read"])
    return {
        "reports": reports,
        "full_reads": full,
        "full_read_rate": full / n if n else 0.0,
        "mean_line_share": sum(r["line_share"] for r in reports) / n if n else 0.0,
        "unattributed_calls": unattributed,
    }


def load_dossier(key, env=None, case_tree=None):
    """``[(file, text)]`` for every report in ``key``, read from the case repo at a tree.

    ``case_tree``: the git tree of ``cases/<id>`` (default: the key's
    ``case_tree``). Raises :class:`rig.score.ScoreError` if git can't read
    a report.
    """
    tree = case_tree or key["case_tree"]
    repo = paths.cases_repo(env)
    out = []
    for report in key["reports"]:
        spec = "%s:documents/%s" % (tree, report["file"])
        try:
            res = subprocess.run(["git", "cat-file", "blob", spec], cwd=str(repo), capture_output=True,
                                 env=None if env is None else dict(env), stdin=subprocess.DEVNULL)
        except OSError as exc:
            raise score.ScoreError("cannot run git in the case repo %s: %s" % (repo, exc))
        if res.returncode != 0:
            raise score.ScoreError("cannot read %s in the case repo %s: %s" % (
                spec, repo, res.stderr.decode("utf-8", "replace").strip()))
        try:
            out.append((report["file"], res.stdout.decode("utf-8")))
        except UnicodeDecodeError as exc:
            raise score.ScoreError("%s is not valid UTF-8 (%s)" % (spec, exc))
    return out


def _record_case_tree(run_dir):
    path = paths.run_record_file(run_dir)
    if not path.exists():
        return None
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise score.ScoreError("cannot read %s: %s" % (path, exc))
    tree = record.get("case_tree") if isinstance(record, dict) else None
    if tree is not None and not (isinstance(tree, str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", tree)):
        raise score.ScoreError("%s: case_tree must be a git object id, got %r" % (path, tree))
    return tree


def full_read_run(run_dir, case_id=None, env=None):
    """The full-read diagnostic for the run in ``run_dir`` (:func:`full_read_transcript`'s dict).

    The case ID is resolved as in :func:`rig.score.run_case_id`; the
    dossier is read at ``record.json``'s ``case_tree`` or else the key's.
    Reads only. Raises :class:`rig.score.ScoreError`.
    """
    run_dir = Path(run_dir)
    if not run_dir.is_dir():
        raise score.ScoreError("no run directory %s" % run_dir)
    cid = score.run_case_id(run_dir, case_id)
    transcript = paths.run_transcript_file(run_dir)
    if not transcript.is_file():
        raise score.ScoreError("no %s in %s" % (transcript.name, run_dir))
    try:
        key = keys.load_key(cid, env)
    except keys.AnswerKeyError as exc:
        raise score.ScoreError(str(exc))
    events = score.load_transcript(transcript)
    dossier = load_dossier(key, env, _record_case_tree(run_dir))
    return full_read_transcript(events, key, dossier)
