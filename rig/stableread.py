"""Stable-read reports (#45, #46; #20 stories 11, 18): the reports the
regression veto watches.

A report is **stable-read** for a case if it is read in at least
``rule.STABLE_READ`` of the case's baseline runs (``freeze.stable_min_reads``:
``ceil(0.9 x runs_per_case)`` runs), in answer-key order.

**PREREG's n cases** get theirs at the freeze (rig/freeze.py): the private
``stable-read.json`` (``paths.stable_read_file``), whose sha256 FREEZE.md
publishes. :func:`frozen` reads it only after checking it against that hash.

**Cases added by the power re-check** have no baseline runs at the freeze.
Their list comes from their own baseline runs by the same rule, and is
**locked before any treatment run**, so it can't be chosen after seeing
treatment data: ``rig run-arm <exp> treatment`` calls :func:`lock_added`
before it runs anything, which writes the private
``stable-read-added.json`` (:func:`added_file`) the first time, with the
freeze lock's sha256, the baseline runs it came from and ``locked_at``. Once
written it is final: every later treatment run-arm recomputes it and refuses
if the file differs, and refuses to write it at all if a treatment run of
the experiment already exists. :func:`added` (the confirm reporter's read)
makes the same check and also that ``locked_at`` is no later than the first
treatment run's ``started_at``.

The ledger is not used for the added list: it is written only by
rig/lock.py, a RUNNER_VERSION file.

Not a RUNNER_FILES module: the run path never imports it.
"""

import hashlib
import json

from rig import paths, rule

SCHEMA = 1
ADDED_FILE = "stable-read-added.json"


class StableReadError(Exception):
    """A stable-read list is missing, does not match its lock, or can't be derived."""


def _utc():
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def added_file(name, env=None):
    """``stable-read-added.json`` in experiment ``name``'s private twin."""
    return paths.private_experiment_dir(name, env) / ADDED_FILE


def min_reads(runs_per_case):
    from rig import freeze
    return freeze.stable_min_reads(runs_per_case)


def derive(key, runs_read, runs_per_case):
    """The stable-read reports of one case: the key's report files (in key
    order) read in at least ``min_reads(runs_per_case)`` of ``runs_read``
    (one list of read report files per baseline run)."""
    need = min_reads(runs_per_case)
    return [r["file"] for r in key["reports"]
            if sum(r["file"] in read for read in runs_read) >= need]


# -- PREREG's n cases: the frozen list --------------------------------------------

def frozen(name, freeze_params, env=None):
    """The parsed ``stable-read.json``, after checking its sha256 is FREEZE.md's
    ``stable_read_sha256``. StableReadError otherwise."""
    path = paths.stable_read_file(name, env)
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise StableReadError("cannot read the private stable-read.json %s: %s" % (path, exc))
    got = sha256(data)
    if got != freeze_params["stable_read_sha256"]:
        raise StableReadError("the private stable-read.json %s has sha256 %s, not FREEZE.md's "
                              "stable_read_sha256 %s: the frozen stable-read list was changed "
                              "after the freeze" % (path, got,
                                                    freeze_params["stable_read_sha256"]))
    try:
        parsed = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise StableReadError("%s is not valid JSON: %s" % (path, exc))
    if (not isinstance(parsed, dict) or parsed.get("experiment") != name
            or not isinstance(parsed.get("stable_read"), dict)):
        raise StableReadError("%s is not experiment %s's stable-read list" % (path, name))
    return parsed


# -- cases added by the power re-check ---------------------------------------------

def _compute_added(name, cases, prereg_n, runs_per_case, repo, env):
    """The added list's content (without ``locked_at``), or None if no case
    was added. ``cases``: the frozen n cases, sorted."""
    from rig import arm, keys, lock, score
    added_cases = list(cases[prereg_n:])
    if not added_cases:
        return None
    try:
        freeze_entry = lock.read_ledger(env)["experiments"][name]["freeze"]
    except (lock.LockError, KeyError, TypeError) as exc:
        raise StableReadError("cannot read the freeze lock of %s: %s" % (name, exc))
    try:
        baseline = arm.baseline_runs(name, repo, env)
    except arm.ArmError as exc:
        raise StableReadError(str(exc))
    run_ids, stable = {}, {}
    for case_id in added_cases:
        try:
            key = keys.load_key(case_id, env)
        except keys.AnswerKeyError as exc:
            raise StableReadError(str(exc))
        ids = [baseline[(case_id, k)]["run_id"] for k in range(1, runs_per_case + 1)]
        reads = []
        for rid in ids:
            run_dir = paths.run_dir(rid, env)
            try:
                record = json.loads(paths.run_record_file(run_dir).read_text(encoding="utf-8"))
                tree = record.get("case_tree") if isinstance(record, dict) else None
            except (OSError, ValueError) as exc:
                raise StableReadError("cannot read the record of baseline run %s: %s"
                                      % (rid, exc))
            if key["case_tree"] != tree:
                raise StableReadError("the answer key of %s was written against case tree %s, "
                                      "but baseline run %s saw %s: fix the key (rig key check) "
                                      "first" % (case_id, key["case_tree"], rid, tree))
            try:
                reads.append(score.score_run(run_dir, env=env)["reports_read"])
            except score.ScoreError as exc:
                raise StableReadError("cannot score baseline run %s: %s" % (rid, exc))
        run_ids[case_id] = ids
        stable[case_id] = derive(key, reads, runs_per_case)
    return {
        "schema": SCHEMA, "experiment": name, "freeze_sha256": freeze_entry.get("sha256"),
        "rule": {"stable_read": rule.STABLE_READ, "runs_per_case": runs_per_case,
                 "min_reads": min_reads(runs_per_case)},
        "cases": added_cases, "baseline_run_ids": run_ids, "stable_read": stable,
    }


def _read_added(name, env):
    path = added_file(name, env)
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as exc:
        raise StableReadError("cannot read %s: %s" % (path, exc))
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise StableReadError("%s is not valid JSON: %s" % (path, exc))
    if not isinstance(data, dict) or not isinstance(data.get("locked_at"), str):
        raise StableReadError("%s is not a locked stable-read list" % path)
    return data


def _matches(data, want):
    return {k: data.get(k) for k in want} == want and set(data) == set(want) | {"locked_at"}


def _treatment_lines(name, env):
    from rig import index
    try:
        latest = index.latest(env)
    except index.IndexFileError as exc:
        raise StableReadError(str(exc))
    return [l for l in latest.values() if l.get("experiment") == name
            and l.get("arm") == "treatment" and not l.get("selftest_probe")]


def lock_added(name, plan, repo, env=None):
    """The treatment gate: lock the added cases' stable-read list before any
    treatment run (``plan``: ``rig run-arm``'s plan, with ``cases``,
    ``prereg_n`` and ``runs_per_case``). Writes :func:`added_file` the first
    time; afterwards refuses if it differs from the recomputed list.
    StableReadError if it must not go on."""
    want = _compute_added(name, plan["cases"], plan["prereg_n"], plan["runs_per_case"],
                          repo, env)
    if want is None:
        return None
    path = added_file(name, env)
    data = _read_added(name, env)
    if data is None:
        started = _treatment_lines(name, env)
        if started:
            raise StableReadError(
                "there is no %s, yet experiment %s already has treatment run(s) (%s): the "
                "added cases' stable-read list had to be locked before any treatment run, and "
                "can't be locked now; this needs a person"
                % (path, name, ", ".join(sorted(l["run_id"] for l in started))))
        from rig import report
        data = dict(want, locked_at=_utc())
        report.atomic_write(path, json.dumps(data, indent=2, sort_keys=True) + "\n")
        return data
    if not _matches(data, want):
        raise StableReadError("%s is not the stable-read list the added cases' baseline runs "
                              "give: it was edited, or the baseline changed after it was "
                              "locked; this needs a person" % path)
    return data


def added(name, cases, prereg_n, runs_per_case, repo, env=None, first_treatment_start=None):
    """For the reporters: the added cases' locked list (``None`` if no case
    was added), checked against the baseline runs and, if
    ``first_treatment_start`` (a ``started_at``) is given, locked no later
    than it. StableReadError otherwise."""
    want = _compute_added(name, cases, prereg_n, runs_per_case, repo, env)
    if want is None:
        return None
    path = added_file(name, env)
    data = _read_added(name, env)
    if data is None:
        raise StableReadError("there is no %s: the added cases' stable-read list was never "
                              "locked (rig run-arm %s treatment locks it before any treatment "
                              "run)" % (path, name))
    if not _matches(data, want):
        raise StableReadError("%s is not the stable-read list the added cases' baseline runs "
                              "give: it was edited, or the baseline changed after it was "
                              "locked" % path)
    if first_treatment_start is not None and data["locked_at"] > first_treatment_start:
        raise StableReadError("%s was locked at %s, after the first treatment run started (%s)"
                              % (path, data["locked_at"], first_treatment_start))
    return data
