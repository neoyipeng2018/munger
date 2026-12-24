"""Target metrics and guard scorers (#120, #126): the narrow seam the rule reads through.

Not a ``RUNNER_FILES`` module: the run path never scores.

A **metric** is a named per-run scorer: run directory + answer key -> an
exact ``Fraction`` in [0, 1]. A case's score is the mean over its runs. A
**guard scorer** is the same shape but returns a count of errors in the run;
a guard compares an arm's per-case total with the other arm's. There is no
plugin framework: a new metric is an entry in :data:`METRICS`.

* ``read_coverage`` (#31): reports read ÷ reports, from the transcript.
* ``trap_correct`` (#114): correct primary traps ÷ primary traps, from the
  answer's key_figures block (``rig/figures.py``). Needs a key with traps.
* ``named`` (#160): 1 if the answer names the case's planted risk, from the
  sidecar key ``<case>.risk.json`` (``rig/risk.py``); needs that key. A miss
  is a run scoring 0, and the case's one planted risk is its one primary trap.
* guard ``key_figure_errors`` (G1, #115): non-trap key figures not right.

``rule.METRICS`` is what a PREREG may name; every name there is a key of
:data:`METRICS` (a test checks).

API: :func:`run_score`, :func:`guard_count`, :func:`check_key_supports`, :func:`needs_key_check`,
:func:`read_answer`, :func:`score_figures`, :func:`case_mean`; errors are ``score.ScoreError``.
"""

import os
import stat
from fractions import Fraction

from rig import figures, keys, paths, score
from rig.score import ScoreError


def read_answer(run_dir):
    """The run's ``answer.md`` text, or None when there is none or it is not a regular file.

    A symlink is not followed (as ``verdict.read_verdict``). Raises
    :class:`ScoreError` if it cannot be read or decoded.
    """
    path = paths.run_answer_file(run_dir)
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


def _read_coverage(run_dir, key, env=None):
    transcript = paths.run_transcript_file(run_dir)
    if not transcript.is_file():
        raise ScoreError("no %s in %s" % (transcript.name, run_dir))
    s = score.score_transcript(score.load_transcript(transcript), key)
    return Fraction(s["read"], s["total"])


def score_figures(run_dir, key):
    """``figures.score_answer`` for the run's answer; ScoreError for a key without (primary) traps."""
    try:
        return figures.score_answer(read_answer(run_dir), key)
    except figures.FiguresError as exc:
        raise ScoreError(str(exc))


def _trap_correct(run_dir, key, env=None):
    return score_figures(run_dir, key)["trap_correct"]


def _key_figure_errors(run_dir, key, env=None):
    return len(score_figures(run_dir, key)["key_figure_errors"])


def _named(run_dir, key, env=None):
    from rig import risk
    return risk.named_fraction(run_dir, key["case_id"], env)


def _always(key, env=None):
    return None


def _needs_risk(key, env=None):
    """The planted-risk key of the case must load (#160)."""
    from rig import risk
    try:
        risk.load_risk(key["case_id"], env)
    except ScoreError as exc:
        return str(exc)
    return None


def _needs_traps(key, env=None):
    if not key["traps"]:
        return "answer key %s has no traps, so it cannot be scored on trap_correct" % key["case_id"]
    if not any(t["kind"] in keys.PRIMARY_TRAP_KINDS for t in key["traps"]):
        return "answer key %s has no primary (omitted or misattributed) trap" % key["case_id"]
    return None


# name -> (per-run scorer, key check returning a problem or None)
METRICS = {
    "read_coverage": (_read_coverage, _always),
    "trap_correct": (_trap_correct, _needs_traps),
    "named": (_named, _needs_risk),
}
GUARDS = {
    "key_figure_errors": (_key_figure_errors, _needs_traps),
}


def check_key_supports(name, key, env=None):
    """None if metric or guard ``name`` can score runs of ``key``'s case, else the problem."""
    table = METRICS if name in METRICS else GUARDS
    if name not in table:
        raise KeyError("unknown metric or guard %r" % name)
    return table[name][1](key, env)


def needs_key_check(name):
    """Whether metric or guard ``name`` can refuse a key (``read_coverage`` never does)."""
    table = METRICS if name in METRICS else GUARDS
    if name not in table:
        raise KeyError("unknown metric or guard %r" % name)
    return table[name][1] is not _always


def _run(table, what, name, run_dir, key, env=None):
    if name not in table:
        raise KeyError("unknown %s %r" % (what, name))
    scorer, needs = table[name]
    problem = needs(key, env)
    if problem:
        raise ScoreError(problem)
    return scorer(run_dir, key, env)


def run_score(name, run_dir, key, env=None):
    """Metric ``name``'s score for the run in ``run_dir``: an exact Fraction in [0, 1]."""
    return _run(METRICS, "metric", name, run_dir, key, env)


def guard_count(name, run_dir, key, env=None):
    """Guard ``name``'s error count for the run in ``run_dir`` (an int >= 0)."""
    return _run(GUARDS, "guard", name, run_dir, key, env)


def case_mean(run_scores):
    """A case's score: the exact mean of its runs' Fractions. ValueError for no runs."""
    values = list(run_scores)
    if not values:
        raise ValueError("a case score needs at least one run score")
    return sum(values, Fraction(0)) / len(values)
