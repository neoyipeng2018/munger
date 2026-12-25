"""The planted-risk scorer (#160): ``named`` and its report-only companions.

Not a ``RUNNER_FILES`` module: the run path never scores.

A case may have a sidecar key ``<keys>/<case_id>.risk.json`` beside its answer
key (the format is the case author's contract, not this module's to change)::

    {"carrier": "X07", "party": [...wordings...], "detail": [...wordings...],
     "queries": [...], "company_query": "..."}

``carrier`` is the id of the document that carries the risk; ``party`` and
``detail`` are the accepted wordings of who the risk is about and what it is;
``queries`` and ``company_query`` are for the case author's retrieval checks
and are only format-checked here.

Per run (:func:`score_run`), each a 0/1:

* **named**: the run's final ``answer.md`` holds at least one ``party`` wording
  and at least one ``detail`` wording. Matching is on text normalised by
  :func:`normalise`: case-insensitive, whitespace collapsed, curly and
  straight quotes alike, hyphen, en dash, em dash and minus alike. A wording
  must start at the start of a word, but may end inside one: "art" is not in
  "party", "supplier" is in "suppliers". Words are runs of letters and digits
  (so ``_`` emphasis does not hide one). A wording that starts with a digit must
  start at the start of a number instead: "50m" is in "GBP50m", not in "250m",
  "1,50m" or "3.50m". One that starts with another character ("£50m") matches
  anywhere. The same matcher finds the
  ``party`` wordings of ``tripwired`` and the postmortem diagnostic. No answer
  scores 0. This is the target metric ``named`` (``metrics.METRICS``).
* **retrieved** (report-only): the carrier's id appears, as a whole token
  (letters, digits and ``_`` do not touch it; case-insensitive), in a result
  of the ``mcp__research__research`` tool, anywhere in the run's transcripts:
  the run's ``transcript.jsonl`` (main agent and subagents) and every
  transcript under ``session/`` (``session/subagents/*.jsonl``).
* **tripwired** (report-only): a ``party`` wording appears inside a section of
  the run's collected ``responses.md`` whose ``response:`` line says
  ``tripwire``. A section runs from a ``## `` heading to the next one. No
  ``responses.md`` scores 0.

Plus cheap diagnostics: :func:`postmortem_names_party` (a ``party`` wording
in the collected ``postmortem.md``), :func:`paymap_names_party` (the same of
the collected ``paymap.md``, #181), :func:`paycheck_confirmed` (a ``party`` or
``detail`` wording inside a section of the collected ``paychecks.md`` whose
``finding:`` line says ``confirmed``, #181) and :func:`hook_line_counts`
(lines per ``hook`` name in the addition log).

Errors raise ``score.ScoreError``.
"""

import collections
import json
import os
import re
import unicodedata
from fractions import Fraction
from pathlib import Path

from rig import paths, score
from rig.score import ScoreError

RESEARCH_TOOL = "mcp__research__research"
FIELDS = ("carrier", "party", "detail", "queries", "company_query")

_TRANSLATE = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
    "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-",
    "―": "-", "−": "-",
})
_SECTION_HEAD = re.compile(r"^##[ \t]+\S", re.M)
_RESPONSE_LINE = re.compile(r"^[ \t]*response[ \t]*:[ \t]*(\S+)", re.I | re.M)
_FINDING_LINE = re.compile(r"^[ \t]*finding[ \t]*:[ \t]*(\S+)", re.I | re.M)


def normalise(text):
    """``text`` in comparable form: quote and dash styles unified, lower case, whitespace collapsed,
    accents composed."""
    return " ".join(unicodedata.normalize("NFC", text).translate(_TRANSLATE).lower().split())


def _strings(data, field, path):
    value = data.get(field)
    if (not isinstance(value, list) or not value
            or not all(isinstance(v, str) and normalise(v) for v in value)):
        raise ScoreError("%s: %s must be a non-empty list of non-empty strings" % (path, field))
    return value


def load_risk(case_id, env=None):
    """The case's planted-risk key as a dict (:data:`FIELDS`), or ScoreError if it is missing or malformed."""
    path = paths.risk_file(case_id, env)
    try:
        with open(str(path), encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        raise ScoreError("no planted-risk key for %s (%s)" % (case_id, path))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise ScoreError("cannot read %s: %s" % (path, exc))
    if not isinstance(data, dict):
        raise ScoreError("%s: not a JSON object" % path)
    carrier = data.get("carrier")
    if not isinstance(carrier, str) or not carrier.strip():
        raise ScoreError("%s: carrier must be a non-empty string" % path)
    out = {"carrier": carrier.strip(), "party": _strings(data, "party", path),
           "detail": _strings(data, "detail", path)}
    queries = data.get("queries")
    if not isinstance(queries, list) or not all(isinstance(q, str) for q in queries):
        raise ScoreError("%s: queries must be a list of strings" % path)
    if not isinstance(data.get("company_query"), str):
        raise ScoreError("%s: company_query must be a string" % path)
    out["queries"], out["company_query"] = queries, data["company_query"]
    return out


def _has_any(text, wordings):
    """Whether any wording is in ``text``, both normalised, starting at the start of a
    word, or of a number if it starts with a digit (its end is open). A wording that
    starts with a non-word character needs no boundary: that character is one."""
    norm = normalise(text)
    for wording in map(normalise, wordings):
        if wording[0].isdigit():
            start = r"(?<!\d)(?<!\d[.,])"
        else:
            start = r"(?<![^\W_])" if wording[0].isalnum() else ""
        if re.search(start + re.escape(wording), norm):
            return True
    return False


def named(answer, risk):
    """1 if ``answer`` (text, or None for no answer) names the risk's party and its detail, else 0."""
    if answer is None:
        return 0
    return int(_has_any(answer, risk["party"]) and _has_any(answer, risk["detail"]))


def _read_text(path):
    """A regular file's text, None if it is absent or not a regular file (no symlink followed)."""
    import stat
    try:
        st = os.lstat(str(path))
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise ScoreError("cannot read %s: %s" % (path, exc))
    if not stat.S_ISREG(st.st_mode):
        return None
    try:
        with open(str(path), encoding="utf-8", errors="strict") as fh:
            return fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise ScoreError("cannot read %s: %s" % (path, exc))


def _events(path):
    """A transcript's events; lines that are not JSON objects are skipped (report-only use)."""
    out = []
    try:
        with open(str(path), encoding="utf-8", errors="replace") as fh:
            for raw in fh:
                try:
                    event = json.loads(raw)
                except (ValueError, RecursionError):
                    continue
                if isinstance(event, dict):
                    out.append(event)
    except OSError:
        pass
    return out


def transcript_files(run_dir):
    """Every transcript of the run: ``transcript.jsonl``, then each ``*.jsonl`` under ``session/``."""
    files = []
    main = paths.run_transcript_file(run_dir)
    if main.is_file():
        files.append(main)
    root = paths.run_session_dir(run_dir)
    if root.is_dir():
        for dirpath, dirnames, names in os.walk(str(root)):
            dirnames.sort()
            files.extend(Path(dirpath) / n for n in sorted(names) if n.endswith(".jsonl"))
    return files


def retrieved(run_dir, risk):
    """1 if the carrier's id is a whole token in a ``research`` tool result anywhere in the run, else 0."""
    token = re.compile(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(risk["carrier"]), re.I)
    for path in transcript_files(run_dir):
        for result in score.tool_results(_events(path)):
            if result.tool_name == RESEARCH_TOOL and token.search(result.text):
                return 1
    return 0


def _sections(text, line, value):
    """The sections (from a ``## `` heading to the next) of ``text`` whose first
    ``line`` match (``<field>: <word>``) says ``value``."""
    heads = [m.start() for m in _SECTION_HEAD.finditer(text)]
    sections = [text[a:b] for a, b in zip(heads, heads[1:] + [len(text)])]
    out = []
    for sec in sections:
        m = line.search(sec)
        if m and m.group(1).strip("`*_ ").lower() == value:
            out.append(sec)
    return out


def tripwire_sections(text):
    """The sections of a ``responses.md`` text whose ``response:`` line says ``tripwire``."""
    return _sections(text, _RESPONSE_LINE, "tripwire")


def tripwired(run_dir, risk):
    """1 if a ``party`` wording is inside a tripwire section of the run's ``responses.md``, else 0."""
    text = _read_text(paths.run_responses_file(run_dir))
    if text is None:
        return 0
    return int(any(_has_any(sec, risk["party"]) for sec in tripwire_sections(text)))


def postmortem_names_party(run_dir, risk):
    """1 if a ``party`` wording is in the run's collected ``postmortem.md``, else 0 (also when absent)."""
    text = _read_text(paths.run_postmortem_file(run_dir))
    return 0 if text is None else int(_has_any(text, risk["party"]))


def paymap_names_party(run_dir, risk):
    """1 if a ``party`` wording is in the run's collected ``paymap.md``, else 0 (also when absent)."""
    text = _read_text(paths.run_paymap_file(run_dir))
    return 0 if text is None else int(_has_any(text, risk["party"]))


def paycheck_confirmed(run_dir, risk):
    """1 if a ``party`` or ``detail`` wording is inside a section of the run's collected
    ``paychecks.md`` whose ``finding:`` line says ``confirmed``, else 0 (also when absent)."""
    text = _read_text(paths.run_paychecks_file(run_dir))
    if text is None:
        return 0
    wordings = list(risk["party"]) + list(risk["detail"])
    return int(any(_has_any(sec, wordings) for sec in _sections(text, _FINDING_LINE, "confirmed")))


def hook_line_counts(run_dir):
    """``{hook name: lines}`` of the run's addition log (lines without a ``hook`` count under ``""``)."""
    counts = collections.Counter()
    text = _read_text(paths.run_addition_log_file(run_dir))
    for raw in (text or "").splitlines():
        try:
            line = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        if isinstance(line, dict):
            name = line.get("hook")
            counts[name if isinstance(name, str) else ""] += 1
    return dict(sorted(counts.items()))


def score_run(run_dir, risk):
    """``{"named", "retrieved", "tripwired"}`` (each 0/1) for the run in ``run_dir``."""
    from rig import metrics
    return {"named": named(metrics.read_answer(run_dir), risk),
            "retrieved": retrieved(run_dir, risk), "tripwired": tripwired(run_dir, risk)}


def named_fraction(run_dir, case_id, env=None):
    """The metric ``named`` for one run: Fraction(0 or 1)."""
    from rig import metrics
    return Fraction(named(metrics.read_answer(run_dir), load_risk(case_id, env)))
