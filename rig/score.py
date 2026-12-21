"""Scorer (#31): read coverage of a run, recomputed from its transcript.

A report is **read** in a run iff its sensor (the exact string in the
answer key, ``keys.load_key``) appears as a substring of a **tool result**
anywhere in the run's ``transcript.jsonl``, including subagents' tool
results. Run read coverage = reports read / total reports. Case score = mean
of the case's run scores, equal weights, no gates (#9, #20 stories 56, 57).

Scores are recomputed every time and never written anywhere: ``rig score``
prints JSON on stdout and writes nothing into the run directory (story 59).

What counts as a tool result (checked against real Claude Code 2.1.341
``--output-format stream-json --verbose`` output):

* A ``tool_result`` block in the ``message.content`` list of a
  ``type: "user"`` event. Its ``content`` is a string, or a list of blocks
  of which the ``text`` blocks' texts count (joined with ``\\n``; a sensor
  never spans lines, so joining cannot create a match). ``is_error`` results
  count like any other.
* Subagent tool results are the same events with ``parent_tool_use_id`` set
  to the ``Agent`` call's id; they count. The subagent's final reply comes
  back as the ``Agent`` call's own tool result (a list of text blocks), so a
  sensor a subagent quotes in its reply counts too.
* Not tool results: assistant ``text``/``thinking`` blocks and ``tool_use``
  inputs (e.g. a sensor written into the answer), user text blocks, system
  events (hook output included) and the ``result`` event.
* Not scanned: the event-level ``tool_use_result`` field. It is Claude
  Code's structured copy of the result and can hold more than the model was
  shown: a large Bash output persisted to a file appears in the tool result
  only as a ``<persisted-output>`` preview, while ``tool_use_result`` keeps
  the full stdout. Only what the tool result shows counts (pinned by a test;
  #52 decides whether that should change).
* Truncation: a ``Read`` with ``offset``/``limit`` short of the last line,
  or cut by the Read token cap (the result text just stops; only
  ``tool_use_result.file.truncatedByTokenCap`` says so), does not contain
  the sensor and so does not count. Printing just the last line
  (``tail -n 1``, or a grep hitting the sensor line) does count; the
  full-read diagnostic (#33) is what tells skimming from reading.

Public API (for the reporter, shakedown #36, diagnostics #32/#33):

* :func:`load_transcript`, :func:`tool_results`: parse a transcript and list
  its tool results with their tool, the call's input and parent call.
* :func:`score_transcript`: score parsed events against a loaded key.
* :func:`score_run`: score a run directory (case ID from ``record.json`` or
  given), plus its ``answer.md`` verdict and defensible-verdict hit
  (:mod:`rig.verdict`, #32).
* :func:`case_score`: mean of run scores.

Not a RUNNER_FILES module: the run path never imports it.
"""

import json
import math
import sys
from collections import namedtuple
from pathlib import Path

from rig import keys, paths, verdict


class ScoreError(Exception):
    """A run can't be scored: no transcript, a malformed line, no case ID, no key."""


ToolResult = namedtuple("ToolResult", "tool_use_id tool_name parent_tool_use_id is_error text tool_input",
                        defaults=(None,))
ToolResult.__doc__ = """One tool result in a transcript.

``tool_use_id``: the call it answers; ``tool_name``: that call's tool
(``Read``, ``Bash``, ``Agent``...), or None if the call is not in the
transcript; ``parent_tool_use_id``: the ``Agent`` call whose subagent made
the call, or None for the main agent; ``is_error``: the block's
``is_error`` flag (False if absent); ``text``: what the model was shown, as
one string; ``tool_input``: the call's ``input`` dict (``Read``'s
``file_path``/``offset``/``limit``, ``Bash``'s ``command``, ``Agent``'s
``prompt``...), or None if the call is not in the transcript or its input is
not a dict (#33). It has a default, so code building a ToolResult from the
first five fields keeps working.
"""


def load_transcript(path):
    """Parse a stream-json transcript (one JSON object per line) into a list of dicts.

    Blank lines are skipped. Raises :class:`ScoreError` if the file can't be
    read, or naming ``path:line`` if a line is not a JSON object (a
    malformed transcript is never scored partially).
    """
    try:
        with open(str(path), encoding="utf-8") as fh:
            lines = fh.read().split("\n")
    except (OSError, UnicodeDecodeError) as exc:
        raise ScoreError("cannot read transcript %s: %s" % (path, exc))
    events = []
    for no, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (ValueError, RecursionError) as exc:
            raise ScoreError("%s:%d: not valid JSON (%s)" % (path, no, exc))
        if not isinstance(event, dict):
            raise ScoreError("%s:%d: not a JSON object" % (path, no))
        events.append(event)
    return events


def _content_blocks(event):
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return content if isinstance(content, list) else []


def _result_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b["text"] for b in content
                         if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))
    return ""


def tool_results(events):
    """Every tool result in ``events`` (parsed stream-json), in transcript order.

    Returns a list of :class:`ToolResult`, main agent and subagents alike;
    see the module docstring for exactly what counts as a tool result.
    """
    names = {}
    inputs = {}
    out = []
    for event in events:
        if not isinstance(event, dict):
            continue
        kind = event.get("type")
        for block in _content_blocks(event):
            if not isinstance(block, dict):
                continue
            if kind == "assistant" and block.get("type") == "tool_use":
                if isinstance(block.get("id"), str):
                    names[block["id"]] = block.get("name")
                    inputs[block["id"]] = block.get("input") if isinstance(block.get("input"), dict) else None
            elif kind == "user" and block.get("type") == "tool_result":
                tid = block.get("tool_use_id")
                name = names.get(tid) if isinstance(tid, str) else None
                tool_input = inputs.get(tid) if isinstance(tid, str) else None
                out.append(ToolResult(tid, name, event.get("parent_tool_use_id"),
                                      bool(block.get("is_error")), _result_text(block.get("content")),
                                      tool_input))
    return out


def score_transcript(events, key):
    """Score one run's parsed transcript against one case's answer key.

    ``events``: the transcript as parsed dicts (:func:`load_transcript`).
    ``key``: the dict :func:`rig.keys.load_key` returns.

    Returns a dict (JSON-ready, no sensors in it)::

        {"case_id": str,
         "reports_read": [file, ...],     # in the key's report order
         "reports_unread": [file, ...],   # in the key's report order
         "read": int, "total": int,       # len(reports_read), len(key reports)
         "read_coverage": float}          # read / total, in [0, 1]

    A report is read iff its sensor is a substring of some tool result's
    text (:func:`tool_results`).
    """
    texts = [r.text for r in tool_results(events)]
    read, unread = [], []
    for report in key["reports"]:
        sensor = report["sensor"]
        (read if any(sensor in t for t in texts) else unread).append(report["file"])
    total = len(key["reports"])
    return {
        "case_id": key["case_id"],
        "reports_read": read,
        "reports_unread": unread,
        "read": len(read),
        "total": total,
        "read_coverage": len(read) / total,
    }


def run_case_id(run_dir, case_id=None):
    """The case ID a run directory belongs to.

    Read from ``record.json``'s ``case_id`` field (the run-record layout of
    #20/#27). ``case_id`` is the fallback for a run directory without a
    record (or whose record has no ``case_id``); if both are present they
    must agree. Raises :class:`ScoreError` otherwise.
    """
    path = paths.run_record_file(run_dir)
    recorded = None
    try:
        exists = path.exists()
    except OSError as exc:  # e.g. an unreadable run directory
        raise ScoreError("cannot read %s: %s" % (path, exc))
    if exists:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            raise ScoreError("cannot read %s: %s" % (path, exc))
        recorded = record.get("case_id") if isinstance(record, dict) else None
        if recorded is not None and not isinstance(recorded, str):
            raise ScoreError("%s: case_id must be a string, got %r" % (path, recorded))
    if recorded is not None and case_id is not None and recorded != case_id:
        raise ScoreError("%s says case_id %s, but --case is %s" % (path, recorded, case_id))
    found = recorded or case_id
    if found is None:
        if exists:
            raise ScoreError("%s has no case_id; pass --case <id>" % path)
        raise ScoreError("no %s in %s; pass --case <id>" % (path.name, run_dir))
    return found


def score_run(run_dir, case_id=None, env=None):
    """Score the run in ``run_dir``: its ``transcript.jsonl`` against its case's key.

    The case ID comes from :func:`run_case_id`; the key from
    ``keys.load_key(case_id, env)``. Returns :func:`score_transcript`'s dict
    plus ``verdict`` (:func:`rig.verdict.read_verdict` of ``answer.md``;
    ``missing`` if there is none) and ``verdict_hit`` (True/False, or None
    when the verdict is missing or invalid; #32).
    Reads only; writes nothing. Raises :class:`ScoreError` (missing
    directory, transcript or case ID, malformed transcript, key that does
    not load, an ``answer.md`` or run directory that cannot be read).
    """
    run_dir = Path(run_dir)
    if not run_dir.is_dir():
        raise ScoreError("no run directory %s" % run_dir)
    cid = run_case_id(run_dir, case_id)
    transcript = paths.run_transcript_file(run_dir)
    if not transcript.is_file():
        raise ScoreError("no %s in %s" % (transcript.name, run_dir))
    try:
        key = keys.load_key(cid, env)
    except keys.AnswerKeyError as exc:
        raise ScoreError(str(exc))
    result = score_transcript(load_transcript(transcript), key)
    answer = paths.run_answer_file(run_dir)
    try:
        result["verdict"] = verdict.read_verdict(answer)
    except OSError as exc:
        raise ScoreError("cannot read %s: %s" % (answer, exc))
    result["verdict_hit"] = verdict.verdict_hit(result["verdict"], key["defensible_verdicts"])
    return result


def case_score(run_scores):
    """Case score: the plain mean of a case's run scores (equal weights, no gates).

    ``run_scores``: an iterable of run read coverages (each a float in
    [0, 1], e.g. ``score_run(...)["read_coverage"]``). Every run counts
    once; nothing is dropped, capped or weighted. Raises ``ValueError`` for
    no runs, or for a value that is not a real number in [0, 1] (bools and
    NaN included).
    """
    values = list(run_scores)
    if not values:
        raise ValueError("a case score needs at least one run score")
    for v in values:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or math.isnan(v) or not 0 <= v <= 1:
            raise ValueError("a run score must be a number in [0, 1], got %r" % (v,))
    return math.fsum(values) / len(values)


# -- rig score ---------------------------------------------------------------------------

def configure(parser):
    parser.add_argument("run_dir", help="run directory holding transcript.jsonl (and record.json)")
    parser.add_argument("--case", metavar="ID",
                        help="case ID, for a run directory without record.json; "
                             "must match record.json's case_id if both are present")
    parser.add_argument("--full-read", action="store_true",
                        help="add the full-read diagnostic (#33): per report, line share "
                             "attributed per tool call and a full-read flag")


def run(args):
    """``rig score <run_dir> [--case ID] [--full-read]``: print the run's score as JSON on stdout.

    A key with traps adds ``key_figures`` (``metrics.score_figures``:
    trap outcomes, trap-correct rate, G1 errors; #126).
    """
    try:
        result = score_run(args.run_dir, args.case)
        if args.full_read:
            from rig import fullread  # it imports this module
            result["full_read"] = fullread.full_read_run(args.run_dir, args.case)
        key = keys.load_key(run_case_id(Path(args.run_dir), args.case))
        if key["traps"]:
            from rig import metrics  # it imports this module
            figs = metrics.score_figures(args.run_dir, key)
            figs["trap_correct"] = float(figs["trap_correct"])
            result["key_figures"] = figs
    except ScoreError as exc:
        print("rig score: %s" % exc, file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0
