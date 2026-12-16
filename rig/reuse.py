"""Baseline reuse (#42; #20 stories 14, 15).

``rig run-arm <exp> baseline`` (rig/arm.py) fills a slot with an earlier run
instead of a new one when nothing that matters changed, so a docs-only
commit to ``main`` does not throw baselines away.

**Who may be reused.** A run's **last** index line (``index.latest``) must
say ``disposition: valid``, ``arm: baseline``, not ``selftest_probe``, not
``selftest_bypassed`` (unless this arm runs under that test-only bypass too),
and name an ``experiment`` other than this one that holds a PREREG lock in
the ledger (a **locked** experiment). So shakedown runs (``experiment:
shakedown``, ``arm: null``), plain ``rig run`` runs (no experiment) and
treatment runs never qualify, and are not even reported as misses.

**The reuse key** (:data:`KEY`): ``harness_hash`` (of the experiment's
``baseline_commit``), ``runner_version`` (the rig's RUNNER_VERSION now),
``case_tree`` (the case's tree hash at ``MUNGER_CASES_REF``),
``requested_model`` and ``requested_effort`` (``runline.MODEL``/``EFFORT``)
and ``claude_code_version`` (``runline.CLAUDE_CODE_VERSION``), each compared
with the run's index line. Both arms must share one case-set version, so the
run's ``case_set_version`` must also be PREREG's (:data:`CASE_SET`).
A candidate (an eligible run of the slot's case) that differs on any of
these is a **miss**, logged with every differing component (wanted and
found values: hashes and versions, never case content).

**Which slots.** Only a slot with no index line of its own: one this arm
has attempted keeps its own chain. Matching runs fill a case's open slots
in run-number order, oldest run first (index order); a run fills at most
one slot of an experiment (it may fill a slot in several experiments).

**The record** (:func:`reuse_file`: ``baseline-reuse.json`` in the private
experiment folder) is written once a reuse is decided, before anything runs,
and read back by every later ``run-arm`` of either arm: a reuse is decided
once, so a later change (a new RUNNER_VERSION, say) does not undo a baseline
that is already complete, just as it does not undo the arm's own runs. Each
entry is ``{case_id, run_number, run_id, experiment, arm, source_run_number,
key, reused_at}`` (``key``: the matched components, as the run recorded
them); ``misses`` holds the latest miss per candidate run, ``{case_id,
run_id, experiment, run_number, differs: {component: {want, got}},
checked_at}``. A recorded reuse is re-checked against the index on every
read (:func:`recheck`): its run must still qualify, be of the slot's case
and have PREREG's case-set version; otherwise both arms are refused.

Not a RUNNER_FILES module: it decides what to run, not how a run executes.
"""

import collections
import contextlib
import datetime
import json
import os
import tempfile

from rig import paths

SCHEMA = 1
FILE = "baseline-reuse.json"
VALID = "valid"
BASELINE = "baseline"
# The pre-registered reuse key, in the order misses name it.
KEY = ("harness_hash", "runner_version", "case_tree", "requested_model", "requested_effort",
       "claude_code_version")
# Both arms share one case-set version (#20 story 15): compared like a key component.
CASE_SET = "case_set_version"
COMPARED = KEY + (CASE_SET,)


class ReuseError(Exception):
    """The reuse record is unreadable, or a recorded reuse no longer holds."""


def _utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def reuse_file(name, env=None):
    return paths.private_experiment_dir(name, env) / FILE


# -- the record ------------------------------------------------------------------

def read(name, env=None):
    """The record ``{"slots": [...], "misses": [...]}`` (empty if none yet)."""
    path = reuse_file(name, env)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"schema": SCHEMA, "experiment": name, "slots": [], "misses": []}
    except (OSError, ValueError) as exc:
        raise ReuseError("cannot read %s: %s" % (path, exc))
    if (not isinstance(data, dict) or not isinstance(data.get("slots"), list)
            or not isinstance(data.get("misses"), list)):
        raise ReuseError("%s is not a reuse record" % path)
    return data


def write(name, data, env=None):
    path = reuse_file(name, env)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".%s." % path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(dict(data, schema=SCHEMA, experiment=name), fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, str(path))
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    return path


# -- eligibility and the key -------------------------------------------------------

def locked_experiments(ledger):
    """Names of the experiments with a PREREG lock in ``ledger`` (lock.read_ledger)."""
    return {n for n, e in ledger.get("experiments", {}).items()
            if isinstance(e, dict) and e.get("prereg") is not None}


def eligible(line, name, locked, bypassed=False):
    """Why ``line`` (a run's last index line) may not be reused by experiment
    ``name``, or None if it may. ``bypassed``: whether this arm runs under the
    test-only self-test bypass; only then may a run made under it be reused
    (the reporter refuses such runs, so a gated arm must not inherit one)."""
    if line.get("selftest_probe"):
        return "a self-test probe"
    if line.get("selftest_bypassed") and not bypassed:
        return "made under the test-only self-test bypass"
    if line.get("arm") != BASELINE:
        return "arm %r, not baseline" % (line.get("arm"),)
    exp = line.get("experiment")
    if exp == name:
        return "a run of this experiment"
    if exp not in locked:
        return "experiment %r holds no PREREG lock" % (exp,)
    if line.get("disposition") != VALID:
        return "disposition %r, not valid" % (line.get("disposition"),)
    return None


def wanted(repo, baseline_commit, case_ids, case_set_version, env=None):
    """``{case_id: {component: value}}``: the key a run must match to fill a
    baseline slot of each case now."""
    from rig import caseset, collect, runline, version  # the run path's own values
    try:
        harness = collect.harness_hash(repo, baseline_commit, env)
    except collect.CollectError as exc:
        raise ReuseError(str(exc))
    try:
        runner_version = version.runner_version()
    except OSError as exc:
        raise ReuseError("cannot compute RUNNER_VERSION: %s" % exc)
    try:
        ref = caseset.resolve_ref(env)
        trees = {c: caseset.case_tree_hash(c, env, commit=ref) for c in case_ids}
    except caseset.CaseError as exc:
        raise ReuseError(str(exc))
    return {c: {"harness_hash": harness, "runner_version": runner_version,
                "case_tree": trees[c], "requested_model": runline.MODEL,
                "requested_effort": runline.EFFORT,
                "claude_code_version": runline.CLAUDE_CODE_VERSION,
                CASE_SET: case_set_version} for c in case_ids}


def differs(want, line):
    """``{component: {"want", "got"}}`` for every compared component that differs."""
    return collections.OrderedDict(
        (k, {"want": want[k], "got": line.get(k)}) for k in COMPARED if line.get(k) != want[k])


# -- finding reuses ----------------------------------------------------------------

Found = collections.namedtuple("Found", [
    "hits",    # {(case_id, run_number): entry}: new reuses, as recorded
    "misses",  # [entry]: candidates whose key differs
])


def find(latest, name, open_slots, want, locked, taken=(), bypassed=False):
    """Match ``open_slots`` (``[(case_id, run_number)]``, slots with no line
    of their own and no recorded reuse) against the index. ``want`` is
    :func:`wanted`'s; ``taken`` the run IDs this experiment already reuses
    (no candidate: neither a hit nor a miss)."""
    now = _utc()
    by_case = collections.defaultdict(list)
    for slot in sorted(open_slots, key=lambda s: (s[0], s[1])):
        by_case[slot[0]].append(slot)
    used = set(taken)
    hits, misses = collections.OrderedDict(), []
    for case_id, slots in sorted(by_case.items()):
        for line in latest.values():
            if (line.get("case_id") != case_id or line["run_id"] in used
                    or eligible(line, name, locked, bypassed) is not None):
                continue
            diff = differs(want[case_id], line)
            if diff:
                misses.append({"case_id": case_id, "run_id": line["run_id"],
                               "experiment": line.get("experiment"),
                               "run_number": line.get("run_number"), "differs": diff,
                               "checked_at": now})
            elif slots:
                slot = slots.pop(0)
                used.add(line["run_id"])
                hits[slot] = {"case_id": slot[0], "run_number": slot[1],
                              "run_id": line["run_id"], "experiment": line.get("experiment"),
                              "arm": line.get("arm"), "source_run_number": line.get("run_number"),
                              "key": {k: line.get(k) for k in COMPARED}, "reused_at": now}
    return Found(hits, misses)


def recheck(entry, latest, name, locked, case_set_version, bypassed=False):
    """Why the recorded reuse ``entry`` no longer holds, or None."""
    rid = entry.get("run_id")
    line = latest.get(rid)
    if line is None:
        return "reused run %s is not in the index" % rid
    why = eligible(line, name, locked, bypassed)
    if why is not None:
        return "reused run %s is no longer reusable: %s" % (rid, why)
    if line.get("case_id") != entry.get("case_id"):
        return "reused run %s is of case %s, not %s" % (rid, line.get("case_id"),
                                                       entry.get("case_id"))
    if line.get(CASE_SET) != case_set_version:
        return ("reused run %s has case_set_version %s, not PREREG's %s: both arms must share "
                "one case-set version" % (rid, line.get(CASE_SET), case_set_version))
    return None


def merge_misses(old, new):
    """The latest miss per candidate run: ``new`` replaces ``old``'s entry."""
    out = collections.OrderedDict((m.get("run_id"), m) for m in old)
    for m in new:
        out.pop(m["run_id"], None)
        out[m["run_id"]] = m
    return list(out.values())


def describe_hit(entry):
    return ("reusing %s (%s %s %s run %s): %s match"
            % (entry["run_id"], entry["experiment"], entry["arm"], entry["case_id"],
               entry["source_run_number"], ", ".join(COMPARED)))


def describe_miss(miss):
    return ("not reusing %s (%s baseline %s run %s): differs on %s"
            % (miss["run_id"], miss["experiment"], miss["case_id"], miss["run_number"],
               ", ".join(miss["differs"])))
