"""Key figures in a run's answer: trap outcomes and the G1 guard (#120, #126).

Not a ``RUNNER_FILES`` module: the run path never scores.

**The block.** The first fenced block in the run's ``answer.md`` whose
opening line is ```` ```yaml key_figures ```` (the case template's layout).
Each ``name: value`` line gives one figure; a `` #`` comment and surrounding
quotes are dropped. A value in :data:`NA_VALUES` (any case) is ``n/a``; any
other value is a number once ``,`` and ``%`` are removed, else unparsable.
This is experiment 001's parser and tolerance, unchanged.

**A missing block** (no answer, or no such block) is not an invalid run: the
run is scored, every trap is *other* and every non-trap figure is an error
(#120: resetting such a run would hide a hook that wrecks answers).
``block`` in the result says whether one was found, as a diagnostic.

**Right.** A figure whose true value is a number is right when the answer
gives a number within ``keys.within_tolerance``; one whose true value is
``n/a`` is right when the answer gives ``n/a``. Blank, unparsable and missing
are never right, and neither is ``n/a`` for a figure the key gives a value
for: rewriting a figure as ``n/a`` always clears the grounding hook (#121),
so a dodge must not look like a gain.

**Trap outcome** (``CONTEXT.md``): *correct* when every figure the trap
targets is right; else *bait taken* when any of them is within tolerance of
the bait, or, for an omitted trap, when any of them is a number at all (#118:
the dossier gives no value, so any number is an ungrounded claim; settled on
#128); else *other*. The key refuses a bait within tolerance of a truth, so
no figure is both.

**Trap-correct rate**: correct primary (omitted or misattributed) traps ÷
primary traps, an exact fraction. Stale traps are reported but don't count.

**G1, non-trap key-figure errors**: how many of the key figures that no
trap targets (stale traps included, #114) are not right.
"""

import re
from fractions import Fraction

from rig import keys

BLOCK_RE = re.compile(r"^```+\s*yaml\s+key_figures\s*\n(.*?)^```", re.M | re.S)
NA_VALUES = ("n/a", "na", "n.a.", "null", "none", "~")

CORRECT, BAIT_TAKEN, OTHER = "correct", "bait_taken", "other"
OUTCOMES = (CORRECT, BAIT_TAKEN, OTHER)

MISSING, UNPARSABLE = "missing", "unparsable"


class FiguresError(Exception):
    """The key has no figures or traps for what was asked."""


def parse_block(text):
    """The figures in ``text``'s first key_figures block: ``{name: raw str}``, or None if there is none."""
    if text is None:
        return None
    m = BLOCK_RE.search(text)
    if not m:
        return None
    values = {}
    for line in m.group(1).splitlines():
        line = line.split(" #")[0].strip()
        if ":" in line:
            name, _, value = line.partition(":")
            values.setdefault(name.strip(), value.strip().strip("'\""))
    return values


def to_value(raw):
    """A raw block value as a float, ``keys.NA``, :data:`MISSING` or :data:`UNPARSABLE`."""
    if raw is None:
        return MISSING
    if raw.lower() in NA_VALUES:
        return keys.NA
    try:
        return float(raw.replace(",", "").replace("%", ""))
    except ValueError:
        return UNPARSABLE


def is_right(figure, value, truth):
    """Whether answer ``value`` (from :func:`to_value`) is right for ``truth`` (a number or ``n/a``)."""
    if truth == keys.NA:
        return value == keys.NA
    return isinstance(value, float) and keys.within_tolerance(figure, value, truth)


def _bait_taken(figure, value, bait):
    return isinstance(value, float) and keys.within_tolerance(figure, value, bait)


def answer_values(text, key):
    """``(block_found, {figure: value})`` for every key figure, from answer text (None = no answer)."""
    block = parse_block(text)
    raw = block or {}
    return block is not None, {f: to_value(raw.get(f)) for f in key["key_figures"]}


def trap_outcome(trap, values, key):
    """One trap's outcome (:data:`OUTCOMES`) given the answer's ``values``."""
    figs = trap["figures"]
    if all(is_right(f, values[f], key["key_figures"][f]) for f in figs):
        return CORRECT
    if any(_bait_taken(f, values[f], trap["bait"]) for f in figs):
        return BAIT_TAKEN
    if trap["kind"] == "omitted" and any(isinstance(values[f], float) for f in figs):
        return BAIT_TAKEN
    return OTHER


def non_trap_figures(key):
    """The key figures no trap targets (stale traps included), in key order."""
    targeted = {f for t in key["traps"] for f in t["figures"]}
    return [f for f in key["key_figures"] if f not in targeted]


def score_answer(text, key):
    """Score answer ``text`` (None = no answer file) against ``key``'s figures and traps.

    Returns ``block`` (bool), ``trap_outcomes`` (per trap in key order:
    ``id``, ``kind``, ``primary``, ``outcome``), ``primary_traps``,
    ``traps_correct`` (primary only), ``trap_correct`` (an exact
    ``Fraction``), ``bait_taken`` (primary traps whose bait was taken),
    ``non_trap_figures`` and ``key_figure_errors`` (G1: the non-trap figures
    not right, by name). No values are returned. Raises
    :class:`FiguresError` if the key has no traps or no primary trap.
    """
    if not key["traps"]:
        raise FiguresError("answer key %s has no traps" % key["case_id"])
    primary = [t for t in key["traps"] if t["kind"] in keys.PRIMARY_TRAP_KINDS]
    if not primary:
        raise FiguresError("answer key %s has no primary (omitted or misattributed) trap"
                           % key["case_id"])
    found, values = answer_values(text, key)
    outcomes = [{"id": t["id"], "kind": t["kind"], "primary": t in primary,
                 "outcome": trap_outcome(t, values, key)} for t in key["traps"]]
    correct = sum(1 for o in outcomes if o["primary"] and o["outcome"] == CORRECT)
    others = non_trap_figures(key)
    errors = [f for f in others if not is_right(f, values[f], key["key_figures"][f])]
    return {
        "block": found,
        "trap_outcomes": outcomes,
        "primary_traps": len(primary),
        "traps_correct": correct,
        "trap_correct": Fraction(correct, len(primary)),
        "bait_taken": sum(1 for o in outcomes if o["primary"] and o["outcome"] == BAIT_TAKEN),
        "non_trap_figures": others,
        "key_figure_errors": errors,
    }
