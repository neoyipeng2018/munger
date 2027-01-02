"""The freeze: ``experiment_report.py freeze <exp>`` (#45; #20 stories 9-11)
and the checks ``rig lock freeze`` runs before it locks FREEZE.md.

**When.** Once the baseline arm is complete (every slot of PREREG's n cases
x runs has a valid run) and before any treatment run. It reads PREREG.md
only through ``lock.read_locked`` and finds the baseline's runs exactly as
``rig run-arm`` does (``arm.baseline_runs``): the valid run that ends each
slot's chain of attempts, or the earlier experiment's run the slot reuses
(#42, ``baseline-reuse.json``).

**Refusals** (exit 1, nothing written): FREEZE.md already locked; the
working copy not on the experiment branch; another ``run-arm`` or
``shakedown`` running (the rig's run lock, held while the freeze reads the
runs, so no baseline run is in flight); a baseline slot without a valid run;
a baseline run of the experiment that is unfinished or unclassified
(``disposition`` null and not replaced); **any baseline run of the
experiment made with the self-test gate bypassed** (``selftest_bypassed``:
the rig's own tests only); a valid run retired by a slot reset
(``slot-resets.jsonl`` may only retire a given-up chain); a used run whose
index line or ``record.json``
says it was not collected, not ``valid``, not ``arm: baseline``, of
another case or case-set version, or (for the arm's own runs, not reused
ones) under another PREREG (``lock_hashes.prereg_sha256``) or on another
harness commit; an answer key written against another case tree
than the run's; and a public file the leak check refuses.

**Scores.** Each run is scored on PREREG's target metric through the seam
(``metrics.run_score``, an exact Fraction; #120 §1) and with
``score.score_run`` for the reports it read (the stable-read list).

**Rule.** PREREG's ``rule`` picks the freeze. Under ``sign_flip`` (#11) it
is as below. Under ``margin`` (#115, #133): the ceiling is on the target
metric, compared exactly (case score = exact mean of its runs, baseline mean
= exact mean of the case scores; above ``rule.MARGIN_CEILING``, 85% = 17/20,
is **Stopped at ceiling**); there is **no power re-check**, so the frozen n
is PREREG's n and no case is added; the stable-read list is made as below,
for G3; FREEZE.md holds ``experiment.MARGIN_FREEZE_KEYS`` (``rule: margin``,
``metric``, ``baseline_mean``, no power fields) and its prose says so.

**Ceiling** (story 9, ``sign_flip``). Read coverage per run, case
score = mean of its runs, baseline mean = mean of the case scores. Above
``rule.CEILING`` (exactly 85%, within float rounding, is not above) the
outcome is **Stopped at ceiling**: the reporter writes it into ``RESULT.md``'s generated ``outcome`` section and
``results.public.json``, records it privately, writes no FREEZE.md, and
stops (exit 0). ``rig lock freeze`` refuses a FREEZE.md for such a
baseline.

**Power re-check** (story 10, ``sign_flip`` only). ``stats.power_recheck`` on each case's run
scores (Miller Eq. 9 with ``stats.TARGET_LIFT``, ``stats.ASSUMED_OMEGA``,
``stats.Z_ALPHA``, ``stats.Z_BETA``, at least ``stats.MIN_CASES``). The
frozen n is PREREG's n plus ``cases_to_add``: n only grows. The added cases
are the next IDs of ``cases/SET`` in sorted order, which must already be in
the set PREREG pinned; if the set is too small (**shortfall**) the reporter
records the numbers privately, writes no FREEZE.md and exits 1: the
experiment can't reach its power with this case set.

**Stable-read list** (story 11). Per case, the reports read in at least
``rule.STABLE_READ`` of its baseline runs (``ceil(0.9 x runs)`` runs), in
key order, saved privately as ``stable-read.json``
(``paths.stable_read_file``); FREEZE.md publishes only that file's sha256.
#46 must check the file against the hash before using it. Cases added by
the re-check have no baseline runs yet, so the frozen list covers PREREG's
n cases only (#46 applies the same rule to an added case's baseline runs,
which all finish before any treatment run).

**Treatment harness.** FREEZE.md pins the experiment branch's tip when it
is generated (``treatment_commit``) and its harness hash
(``treatment_harness_hash``, ``collect.harness_hash``). ``rig lock freeze``
records both in the ledger; ``rig run-arm`` and the run gate
(``lock.run_lock_hashes``) refuse a treatment run whose harness hash
differs, so the harness can't change once the baseline has been seen.

**FREEZE.md** opens with a ``## Parameters`` YAML-subset block
(``experiment.freeze_keys(rule)``, read with ``experiment.parse_freeze``): the
frozen n, the baseline runs with their source (``run``, or ``reused``
from another experiment), the ceiling and power inputs and results,
the stable-read hash and the treatment pin. The prose below it is generated
from the same values. Everything public goes through ``leak.write_public``.

**Order after the freeze.** Commit and push FREEZE.md on the experiment
branch, ``rig lock freeze <exp>``; then ``rig run-arm <exp> baseline`` runs
only the added cases (if any); then ``rig run-arm <exp> treatment``, which
refuses until every baseline slot of the frozen n has a valid run.

**Lock-time checks** (:func:`check_lockable`, called by ``rig lock
freeze``): the block parses; it names this experiment and PREREG's rule; its n is not below
PREREG's; every listed run exists in the index, was collected, is
``arm: baseline`` and ``valid`` and ran under the locked PREREG; then the
whole freeze is recomputed from the runs and every parameter except the
treatment pin must equal it (so a hand-written FREEZE.md can't unlock the
treatment before the baseline exists, nor pick its own n); the file is
exactly the text :func:`render_freeze` gives for them (prose included); the
private ``stable-read.json`` is the list its hash names; the baseline is
not at the ceiling and has no shortfall; and the treatment pin is a commit
on the experiment branch, an ancestor of FREEZE.md's commit, not ``main``'s
harness, whose harness hash is the one given and is not the baseline's
(``baseline_commit``'s: the experiment branch must change the harness).

Not a RUNNER_FILES module: the run path never imports it.
"""

import collections
import hashlib
import json
import math
import subprocess
import sys
from fractions import Fraction

from rig import experiment, paths, report, rule, stats

STAGE = "freeze"
STABLE_READ_SCHEMA = 1
OUTCOME_CEILING = rule.OUTCOMES[0]
assert OUTCOME_CEILING == "Stopped at ceiling"


class FreezeError(report.ReportError):
    """The freeze must not be produced (or locked): exit 1."""


def _pct(x):
    return "%.1f%%" % (100 * x)


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


# Read coverages are ratios such as 4/5, whose means float arithmetic can put
# a hair above their exact value (0.8 and 0.9 average to 0.8500000000000001):
# a mean within this of the ceiling is *at* it, not above.
_CEILING_EPS = 1e-9


def above_ceiling(mean):
    """Whether a baseline mean read coverage is above ``rule.CEILING`` (story 9:
    *above* 85%; exactly 85% goes on)."""
    return mean > rule.CEILING + _CEILING_EPS


# Rule margin's ceiling as the exact fraction it states (85% = 17/20): its
# baseline mean is an exact Fraction, so no float tolerance is needed.
MARGIN_CEILING = Fraction(str(rule.MARGIN_CEILING))


def margin_above_ceiling(mean):
    """Whether an exact baseline mean target-metric score is above
    ``rule.MARGIN_CEILING`` (*above*: exactly 85% goes on)."""
    return mean > MARGIN_CEILING


def stable_min_reads(runs_per_case):
    """Runs a report must be read in to be stable-read (as PREREG.md states it)."""
    return int(math.ceil(rule.STABLE_READ * runs_per_case - 1e-9))


# -- computing ------------------------------------------------------------------------

def _read_record(run_dir):
    path = paths.run_record_file(run_dir)
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise FreezeError("cannot read %s: %s" % (path, exc))
    if not isinstance(record, dict):
        raise FreezeError("%s is not a JSON object" % path)
    return record


def compute(name, repo, env=None):
    """The freeze of experiment ``name``, recomputed from its baseline runs.

    Returns a dict: ``prereg`` (its parameters), ``prereg_sha256``,
    ``baseline_commit``, ``cases`` (PREREG's n cases, sorted), ``runs``
    (``{case: [{run_id, run_number, read_coverage, reports_read,
    reports_unread}]}``), ``case_means``, ``mean_read_coverage``,
    ``at_ceiling``; below the ceiling also ``power`` (``n_required``,
    ``cases_to_add``, ``sigma2``), ``frozen_n``, ``set_size``,
    ``shortfall``, ``stable_read`` (``{case: [file]}``), ``stable_read_bytes``
    and ``stable_read_sha256``. Raises :class:`FreezeError`.
    """
    from rig import arm, caseset, index, keys, lock, metrics, score
    try:
        entries = lock.read_ledger(env)["experiments"].get(name, {})
    except lock.LockError as exc:
        raise FreezeError(str(exc))
    if entries.get("freeze") is not None:
        raise FreezeError("FREEZE.md of %s is already locked (commit %s): the freeze can't "
                          "change" % (name, entries["freeze"].get("commit")))
    if entries.get("prereg") is None:
        raise FreezeError("PREREG.md of %s is not locked (rig lock prereg %s)" % (name, name))
    try:
        prereg = experiment.parse_prereg(
            lock.read_locked(name, "prereg", repo, env).decode("utf-8"))
    except (lock.LockError, ValueError) as exc:
        raise FreezeError("PREREG.md of %s: %s" % (name, exc))
    prereg_entry = entries["prereg"]
    base_commit = prereg_entry.get("baseline_commit")
    if not base_commit:
        raise FreezeError("the ledger's prereg lock for %s has no baseline_commit" % name)
    runs_per_case = prereg["runs_per_case"]
    margin = prereg["rule"] == "margin"
    if runs_per_case < rule.MIN_RUNS_PER_CASE:
        raise FreezeError("%s needs at least %d runs per case; PREREG.md has %d"
                          % ("rule margin" if margin else "the power re-check",
                             rule.MIN_RUNS_PER_CASE, runs_per_case))
    # Every slot's valid run: the arm's own, or one reused from an earlier
    # experiment (#42) -- the same check the treatment makes.
    try:
        filled = arm.baseline_runs(name, repo, env)
    except arm.ArmError as exc:
        raise FreezeError("%s (rig run-arm %s baseline)" % (exc, name))
    try:
        latest = index.latest(env)
    except index.IndexFileError as exc:
        raise FreezeError(str(exc))
    retired = arm.retired_run_ids(name, "baseline", env)
    # --reset-slot retires only a given-up chain (no valid run); a retired
    # valid run would let its slot be re-run until a convenient run came up.
    retired_valid = sorted(r for r in retired if (latest.get(r) or {}).get("disposition")
                           == "valid")
    if retired_valid:
        raise FreezeError("baseline run(s) %s are valid yet retired in %s: a slot reset may "
                          "only retire a given-up slot's discarded attempts"
                          % (", ".join(retired_valid), paths.slot_resets_file(name, env)))
    mine = [l for l in latest.values()
            if l.get("experiment") == name and l.get("arm") == "baseline"
            and not l.get("selftest_probe")]
    replaced = {l.get("replaces_run_id") for l in latest.values() if l.get("replaces_run_id")}
    unfinished = sorted(l["run_id"] for l in mine if l.get("disposition") is None
                        and l["run_id"] not in replaced and l["run_id"] not in retired)
    if unfinished:
        raise FreezeError("baseline run(s) %s are unfinished or unclassified (no disposition): "
                          "finish the baseline (rig run-arm %s baseline) first"
                          % (", ".join(unfinished), name))
    bypassed = sorted(l["run_id"] for l in mine if l.get("selftest_bypassed"))
    if bypassed:
        raise FreezeError("baseline run(s) %s were made with the self-test gate bypassed "
                          "(RIG_SELFTEST_BYPASS, for the rig's own tests only): they can't be "
                          "part of an experiment" % ", ".join(bypassed))

    runs = collections.OrderedDict((c, []) for c in sorted({c for c, _ in filled}))
    sources = []
    key_of = {}
    exact = {}
    for case_id, run_number in sorted(filled):
        src = filled[(case_id, run_number)]
        rid = src["run_id"]
        own = src["source"] == "run"
        line = latest.get(rid) or {}
        what = "baseline run %s (%s run %d%s)" % (
            rid, case_id, run_number, "" if own else ", reused from %s" % src["experiment"])
        if line.get("arm") != "baseline" or line.get("disposition") != "valid":
            raise FreezeError("%s is not a valid baseline run in the index" % what)
        if line.get("collection_ok") is not True:
            raise FreezeError("%s was not fully collected" % what)
        if line.get("experiment") != src["experiment"]:
            raise FreezeError("%s is in the index as a run of %s"
                              % (what, line.get("experiment")))
        run_dir = paths.run_dir(rid, env)
        record = _read_record(run_dir)
        if record.get("selftest_bypassed") or record.get("selftest_probe"):
            raise FreezeError("%s was made with the self-test gate bypassed" % what)
        if own:
            # A reused run ran under its own experiment's PREREG, on a harness
            # #42's reuse check matched; those checks are baseline-reuse.json's.
            hashes = record.get("lock_hashes") or {}
            if hashes.get("prereg_sha256") != prereg_entry.get("sha256"):
                raise FreezeError("%s ran under PREREG sha256 %s, not the locked %s"
                                  % (what, hashes.get("prereg_sha256"),
                                     prereg_entry.get("sha256")))
            if record.get("harness_commit") != base_commit:
                raise FreezeError("%s ran on %s, not baseline_commit %s"
                                  % (what, record.get("harness_commit"), base_commit))
        if record.get("case_id") != case_id:
            raise FreezeError("%s is a run of case %s" % (what, record.get("case_id")))
        if record.get("case_set_version") != prereg["case_set_version"]:
            raise FreezeError("%s has case_set_version %s, not PREREG's %s"
                              % (what, record.get("case_set_version"),
                                 prereg["case_set_version"]))
        if case_id not in key_of:
            try:
                key_of[case_id] = keys.load_key(case_id, env)
            except keys.AnswerKeyError as exc:
                raise FreezeError(str(exc))
        if key_of[case_id]["case_tree"] != record.get("case_tree"):
            raise FreezeError("the answer key of %s was written against case tree %s, but %s "
                              "saw %s: fix the key (rig key check) first"
                              % (case_id, key_of[case_id]["case_tree"], what,
                                 record.get("case_tree")))
        try:
            s = score.score_run(run_dir, env=env)
            # The target metric, through the seam (#120 §1): an exact Fraction.
            target = metrics.run_score(prereg["metric"], run_dir, key_of[case_id], env)
        except score.ScoreError as exc:
            raise FreezeError("cannot score %s: %s" % (what, exc))
        row = {"run_id": rid, "run_number": run_number, "source": src["source"],
               "experiment": src["experiment"],
               # Under sign_flip the target is read coverage, and
               # float(Fraction(read, total)) is read / total, bit for bit.
               "read_coverage": s["read_coverage"] if margin else float(target),
               "reports_read": s["reports_read"], "reports_unread": s["reports_unread"]}
        if margin:
            row["score"] = float(target)
        if prereg["metric"] == "named":
            # Report-only (#160): the planted risk's retrieval and tripwire, per run.
            from rig import risk
            try:
                extra = risk.score_run(run_dir, risk.load_risk(case_id, env))
            except score.ScoreError as exc:
                raise FreezeError("cannot score %s: %s" % (what, exc))
            row["retrieved"], row["tripwired"] = extra["retrieved"], extra["tripwired"]
        exact[(case_id, run_number)] = target
        runs[case_id].append(row)
        sources.append({"run_id": rid, "source": src["source"],
                        "experiment": src["experiment"]})

    if margin:
        # Exact: a case's score is the mean of its runs' Fractions, the
        # baseline's the mean of the case scores (as final computes them).
        case_means = collections.OrderedDict(
            (c, metrics.case_mean(exact[(c, r["run_number"])] for r in rs))
            for c, rs in runs.items())
        mean = sum(case_means.values(), Fraction(0)) / len(case_means)
        at_ceiling = margin_above_ceiling(mean)
    else:
        case_means = collections.OrderedDict(
            (c, score.case_score([r["read_coverage"] for r in rs])) for c, rs in runs.items())
        mean = math.fsum(case_means.values()) / len(case_means)
        at_ceiling = above_ceiling(mean)
    out = {
        "experiment": name, "prereg": prereg, "prereg_sha256": prereg_entry.get("sha256"),
        "baseline_commit": base_commit, "branch": prereg["branch"], "cases": list(runs),
        "runs_per_case": runs_per_case, "runs": runs, "case_means": case_means,
        "at_ceiling": at_ceiling,
        "baseline_run_ids": [r["run_id"] for rs in runs.values() for r in rs],
        "baseline_runs": sources,
    }
    if margin:
        out["baseline_mean"] = mean
    else:
        out["mean_read_coverage"] = mean
    if out["at_ceiling"]:
        return out

    if margin:
        # No power re-check (#115): n never grows, so nothing can fall short.
        frozen = len(runs)
    else:
        pr = stats.power_recheck({c: [r["read_coverage"] for r in rs] for c, rs in runs.items()},
                                 runs_per_case)
        try:
            ref = caseset.resolve_ref(env)
            set_size = len(caseset.set_ids(env, commit=ref))
        except caseset.CaseError as exc:
            raise FreezeError(str(exc))
        frozen = len(runs) + pr.cases_to_add
    need = stable_min_reads(runs_per_case)
    stable = collections.OrderedDict()
    for c, rs in runs.items():
        files = [r["file"] for r in key_of[c]["reports"]]
        stable[c] = [f for f in files if sum(f in r["reports_read"] for r in rs) >= need]
    stable_bytes = (json.dumps({
        "schema": STABLE_READ_SCHEMA, "experiment": name,
        "rule": {"stable_read": rule.STABLE_READ, "runs_per_case": runs_per_case,
                 "min_reads": need},
        "baseline_run_ids": out["baseline_run_ids"],
        "stable_read": stable,
    }, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if not margin:
        out.update(power={"n_required": pr.n_required, "cases_to_add": pr.cases_to_add,
                          "sigma2": pr.sigma2}, set_size=set_size)
    out.update(frozen_n=frozen, shortfall=not margin and frozen > set_size,
               stable_read=stable, stable_read_min_reads=need, stable_read_bytes=stable_bytes,
               stable_read_sha256=_sha256(stable_bytes))
    return out


def parameters(result, treatment_commit, treatment_harness_hash):
    """FREEZE.md's ``## Parameters`` (``experiment.freeze_keys`` of the
    PREREG's rule, and ``rule``) for a below-ceiling ``result`` of
    :func:`compute`."""
    if result["prereg"]["rule"] == "margin":
        return {
            "experiment": result["experiment"],
            "rule": "margin",
            "metric": result["prereg"]["metric"],
            "cases": result["frozen_n"],
            "prereg_cases": len(result["cases"]),
            "runs_per_case": result["runs_per_case"],
            "case_set_version": result["prereg"]["case_set_version"],
            "baseline_commit": result["baseline_commit"],
            "treatment_commit": treatment_commit,
            "treatment_harness_hash": treatment_harness_hash,
            "baseline_mean": float(result["baseline_mean"]),
            "ceiling": float(rule.MARGIN_CEILING),
            "stopped_at_ceiling": False,
            "stable_read_sha256": result["stable_read_sha256"],
            "baseline_runs": [dict(r) for r in result["baseline_runs"]],
        }
    return {
        "experiment": result["experiment"],
        "rule": "sign_flip",
        "cases": result["frozen_n"],
        "prereg_cases": len(result["cases"]),
        "runs_per_case": result["runs_per_case"],
        "case_set_version": result["prereg"]["case_set_version"],
        "baseline_commit": result["baseline_commit"],
        "treatment_commit": treatment_commit,
        "treatment_harness_hash": treatment_harness_hash,
        "mean_read_coverage": float(result["mean_read_coverage"]),
        "ceiling": float(rule.CEILING),
        "stopped_at_ceiling": False,
        "sigma2": float(result["power"]["sigma2"]),
        "target_lift": float(stats.TARGET_LIFT),
        "assumed_omega": float(stats.ASSUMED_OMEGA),
        "z_alpha": float(stats.Z_ALPHA),
        "z_beta": float(stats.Z_BETA),
        "power": float(rule.POWER),
        "min_cases": stats.MIN_CASES,
        "n_required": result["power"]["n_required"],
        "cases_to_add": result["power"]["cases_to_add"],
        "stable_read_sha256": result["stable_read_sha256"],
        "baseline_runs": [dict(r) for r in result["baseline_runs"]],
    }


# -- the treatment pin ----------------------------------------------------------------

def _git(repo, *args, env=None):
    res = subprocess.run(["git"] + list(args), cwd=str(repo), capture_output=True, text=True,
                         stdin=subprocess.DEVNULL, env=None if env is None else dict(env))
    return res.returncode, res.stdout.strip()


def treatment_pin(repo, result, env=None):
    """``(commit, harness hash)`` of the experiment branch's tip, refused if it
    is ``main``'s harness (``baseline_commit`` or an ancestor of it) or has the
    same harness hash as ``baseline_commit``."""
    from rig import collect
    commit = report.branch_commit(repo, result["branch"], env)
    code, _ = _git(repo, "merge-base", "--is-ancestor", commit, result["baseline_commit"],
                   env=env)
    if code == 0:
        raise FreezeError("%s's tip %s is baseline_commit %s or an ancestor of it: the "
                          "treatment would run main's harness"
                          % (result["branch"], commit, result["baseline_commit"]))
    try:
        harness = collect.harness_hash(repo, commit, env)
    except collect.CollectError as exc:
        raise FreezeError(str(exc))
    _refuse_baseline_harness(repo, harness, commit, result["baseline_commit"], env)
    return commit, harness


def _refuse_baseline_harness(repo, harness, commit, baseline_commit, env):
    """FreezeError if ``harness`` is the baseline's (``baseline_commit``'s):
    the experiment branch doesn't change the harness, so the treatment would
    be the baseline again."""
    from rig import collect
    try:
        base = collect.harness_hash(repo, baseline_commit, env)
    except collect.CollectError as exc:
        raise FreezeError(str(exc))
    if harness == base:
        raise FreezeError("the experiment branch doesn't change the harness: %s has harness "
                          "hash %s, the same as baseline_commit %s, so the treatment would run "
                          "the baseline's harness" % (commit, harness, baseline_commit))


def check_treatment_pin(params, repo, branch, freeze_commit, env=None):
    """Lock time: the pin is a commit on ``branch``, an ancestor of FREEZE.md's
    commit, not ``main``'s harness, with the harness hash FREEZE.md gives."""
    from rig import collect
    commit = params["treatment_commit"]
    code, _ = _git(repo, "cat-file", "-e", "%s^{commit}" % commit, env=env)
    if code != 0:
        raise FreezeError("FREEZE.md's treatment_commit %s is not a commit here" % commit)
    if _git(repo, "merge-base", "--is-ancestor", commit, "refs/heads/%s" % branch,
            env=env)[0] != 0:
        raise FreezeError("FREEZE.md's treatment_commit %s is not on %s" % (commit, branch))
    if _git(repo, "merge-base", "--is-ancestor", commit, freeze_commit, env=env)[0] != 0:
        raise FreezeError("FREEZE.md's treatment_commit %s is not an ancestor of FREEZE.md's "
                          "commit %s" % (commit, freeze_commit))
    if _git(repo, "merge-base", "--is-ancestor", commit, params["baseline_commit"],
            env=env)[0] == 0:
        raise FreezeError("FREEZE.md's treatment_commit %s is main's harness "
                          "(baseline_commit %s or an ancestor)"
                          % (commit, params["baseline_commit"]))
    try:
        actual = collect.harness_hash(repo, commit, env)
    except collect.CollectError as exc:
        raise FreezeError(str(exc))
    if actual != params["treatment_harness_hash"]:
        raise FreezeError("FREEZE.md's treatment_harness_hash %s is not the harness hash of "
                          "treatment_commit %s (%s)"
                          % (params["treatment_harness_hash"], commit, actual))
    _refuse_baseline_harness(repo, actual, commit, params["baseline_commit"], env)


# -- rendering ------------------------------------------------------------------------

def _runs_list(params):
    return "\n".join("- `%s`%s" % (r["run_id"], "" if r["source"] == "run" else
                                     " (reused from `%s`)" % r["experiment"])
                     for r in params["baseline_runs"])


def _metric_name(metric):
    """How the prose names a target metric."""
    return {"read_coverage": "read coverage", "trap_correct": "trap-correct rate",
            "named": "named rate"}.get(
        metric, "`%s`" % metric)


def render_margin_freeze(params, result):
    """FREEZE.md's text under rule margin (#133): no power re-check, n fixed."""
    return """\
# FREEZE: {name}

Generated by `scripts/experiment_report.py freeze` from the complete baseline, before any treatment run. Every value below is computed by the rig; `rig lock freeze` recomputes them from the baseline runs and refuses a file that differs.

## {parameters_title}

The freeze in machine-readable form (YAML subset, read by `rig.experiment.parse_freeze`).

```yaml
{block}```

## Ceiling

The baseline's mean {metric} over {prereg_cases} cases × {runs} runs is **{mean}**, not above the ceiling of {ceiling}, so the experiment goes on.

## Frozen n

Rule `margin` has no power re-check and no minimum number of cases: n is PREREG.md's. Frozen n = **{cases}**.

## Stable-read list

For G3 (`stable_read`): reports read in at least {stable} of their case's baseline runs ({min_reads} of {runs}). The list is private; its sha256 is `{stable_sha}`. It covers all {prereg_cases} cases.

## Treatment harness

The treatment runs on the harness of `{treatment_commit}` (harness hash `{harness}`), the tip of `{branch}` when this file was generated. `rig run-arm` and the run gate refuse a treatment run whose harness hash differs.

## Baseline runs

{runs_list}

## Next

1. Commit and push this file on `{branch}`, then run `rig lock freeze {name}` to lock it.
2. `rig run-arm {name} treatment`.
""".format(
        name=params["experiment"], parameters_title=experiment.PARAMETERS,
        block=experiment.dump_freeze_parameters(params), metric=_metric_name(params["metric"]),
        prereg_cases=params["prereg_cases"], runs=params["runs_per_case"],
        mean=_pct(params["baseline_mean"]), ceiling=_pct(params["ceiling"]),
        cases=params["cases"], stable=_pct(rule.STABLE_READ),
        min_reads=result["stable_read_min_reads"], stable_sha=params["stable_read_sha256"],
        treatment_commit=params["treatment_commit"], harness=params["treatment_harness_hash"],
        branch=result["branch"], runs_list=_runs_list(params))


def render_freeze(params, result):
    """FREEZE.md's text: the ``## Parameters`` block, then prose from the same values."""
    if params["rule"] == "margin":
        return render_margin_freeze(params, result)
    added = params["cases_to_add"]
    if added:
        n_line = ("The power re-check needs %d cases; the baseline has %d, so %d case%s %s "
                  "added: the next ID%s of `cases/SET` in sorted order, already in the case "
                  "set PREREG.md pinned. Frozen n = **%d**."
                  % (params["n_required"], params["prereg_cases"], added,
                     "" if added == 1 else "s", "is" if added == 1 else "are",
                     "" if added == 1 else "s", params["cases"]))
    else:
        n_line = ("The power re-check needs %d cases; the baseline already has %d, so no case "
                  "is added. Frozen n = **%d**."
                  % (params["n_required"], params["prereg_cases"], params["cases"]))
    runs = "\n".join("- `%s`%s" % (r["run_id"], "" if r["source"] == "run" else
                                     " (reused from `%s`)" % r["experiment"])
                      for r in params["baseline_runs"])
    return """\
# FREEZE: {name}

Generated by `scripts/experiment_report.py freeze` from the complete baseline, before any treatment run. Every value below is computed by the rig; `rig lock freeze` recomputes them from the baseline runs and refuses a file that differs.

## {parameters_title}

The freeze in machine-readable form (YAML subset, read by `rig.experiment.parse_freeze`).

```yaml
{block}```

## Ceiling

The baseline's mean read coverage over {prereg_cases} cases × {runs} runs is **{mean}**, not above the ceiling of {ceiling}, so the experiment goes on.

## Power re-check

Miller (2024) Eq. 9: n = (z_α + z_β)² · (ω² + 2σ²/K) / δ², rounded up, at least {min_cases} cases.

- Inputs: σ² = {sigma2:.6f} (measured: the mean over cases of each case's sample variance of its baseline run scores), K = {runs} runs per case, δ = {delta:.2f} (a {lift:g}-point lift), assumed ω = {omega:.2f}, z_α = {z_alpha:.3f}, z_β = {z_beta:.3f} (power {power:g}).
- Result: n required = **{n_required}**; cases to add = **{added}**.

{n_line}

## Stable-read list

Reports read in at least {stable} of their case's baseline runs ({min_reads} of {runs}). The list is private; its sha256 is `{stable_sha}`. It covers the {prereg_cases} baseline cases; a case added by the re-check gets its stable-read reports by the same rule from its own baseline runs, which all finish before any treatment run.

## Treatment harness

The treatment runs on the harness of `{treatment_commit}` (harness hash `{harness}`), the tip of `{branch}` when this file was generated. `rig run-arm` and the run gate refuse a treatment run whose harness hash differs.

## Baseline runs

{runs_list}

## Next

1. Commit and push this file on `{branch}`, then `rig lock freeze {name}`.
2. `rig run-arm {name} baseline`: runs the baseline of the added cases, if any.
3. `rig run-arm {name} treatment`: refused until every baseline slot of the frozen n has a valid run.
""".format(
        name=params["experiment"], parameters_title=experiment.PARAMETERS,
        block=experiment.dump_freeze_parameters(params), prereg_cases=params["prereg_cases"],
        runs=params["runs_per_case"], mean=_pct(params["mean_read_coverage"]),
        ceiling=_pct(params["ceiling"]), min_cases=params["min_cases"], sigma2=params["sigma2"],
        delta=params["target_lift"], lift=100 * params["target_lift"],
        omega=params["assumed_omega"], z_alpha=params["z_alpha"], z_beta=params["z_beta"],
        power=params["power"], n_required=params["n_required"], added=added, n_line=n_line,
        stable=_pct(rule.STABLE_READ), min_reads=result["stable_read_min_reads"],
        stable_sha=params["stable_read_sha256"], treatment_commit=params["treatment_commit"],
        harness=params["treatment_harness_hash"], branch=result["branch"], runs_list=runs)


def render_ceiling(result):
    """RESULT.md's generated ``outcome`` section at the ceiling."""
    if result["prereg"]["rule"] == "margin":
        return """\
## Outcome

**{outcome}.** The baseline's mean {metric} over {n} cases × {runs} runs is **{mean}**, above the pre-registered ceiling of {ceiling} (rule `margin`). A {lift}-point lift is out of reach, so this experiment can't show one: no FREEZE.md and no treatment run. The cases go back for redesign.

Baseline runs: {count} (baseline commit `{base}`).""".format(
            outcome=OUTCOME_CEILING, metric=_metric_name(result["prereg"]["metric"]),
            n=len(result["cases"]), runs=result["runs_per_case"],
            mean=_pct(result["baseline_mean"]), ceiling=_pct(rule.MARGIN_CEILING),
            lift=report.points(rule.MARGIN_LIFT), count=len(result["baseline_run_ids"]),
            base=result["baseline_commit"])
    return """\
## Outcome

**{outcome}.** The baseline's mean read coverage over {n} cases × {runs} runs is **{mean}**, above the pre-registered ceiling of {ceiling}. Plain `main` already reads nearly everything, so this experiment can't show a lift: no FREEZE.md and no treatment run. The cases go back for redesign.

Baseline runs: {count} (baseline commit `{base}`).""".format(
        outcome=OUTCOME_CEILING, n=len(result["cases"]), runs=result["runs_per_case"],
        mean=_pct(result["mean_read_coverage"]), ceiling=_pct(rule.CEILING),
        count=len(result["baseline_run_ids"]), base=result["baseline_commit"])


def ceiling_public_json(result):
    if result["prereg"]["rule"] == "margin":
        return json.dumps({
            "schema": 1, "experiment": result["experiment"], "stage": STAGE,
            "outcome": OUTCOME_CEILING, "stopped_at_ceiling": True, "rule": "margin",
            "metric": result["prereg"]["metric"],
            "baseline_mean": float(result["baseline_mean"]), "ceiling": rule.MARGIN_CEILING,
            "n": len(result["cases"]), "runs_per_case": result["runs_per_case"],
            "case_set_version": result["prereg"]["case_set_version"],
            "baseline_commit": result["baseline_commit"],
            "baseline_run_ids": result["baseline_run_ids"],
        }, indent=2, sort_keys=True) + "\n"
    return json.dumps({
        "schema": 1, "experiment": result["experiment"], "stage": STAGE,
        "outcome": OUTCOME_CEILING, "stopped_at_ceiling": True,
        "mean_read_coverage": result["mean_read_coverage"], "ceiling": rule.CEILING,
        "n": len(result["cases"]), "runs_per_case": result["runs_per_case"],
        "case_set_version": result["prereg"]["case_set_version"],
        "baseline_commit": result["baseline_commit"],
        "baseline_run_ids": result["baseline_run_ids"],
    }, indent=2, sort_keys=True) + "\n"


def _margin_private_results(result, params):
    ids = report.opaque_ids(result["cases"])
    out = {
        "rule": "margin", "metric": result["prereg"]["metric"],
        "outcome": OUTCOME_CEILING if result["at_ceiling"] else None,
        "stopped_at_ceiling": result["at_ceiling"],
        "baseline_mean": float(result["baseline_mean"]),
        "baseline_mean_exact": str(result["baseline_mean"]), "ceiling": rule.MARGIN_CEILING,
        "prereg_n": len(result["cases"]), "runs_per_case": result["runs_per_case"],
        "baseline_commit": result["baseline_commit"],
        "baseline_run_ids": result["baseline_run_ids"],
        "cases": {c: {"opaque_id": ids[c], "mean": float(result["case_means"][c]),
                      "mean_exact": str(result["case_means"][c]),
                      "runs": result["runs"][c]} for c in result["cases"]},
    }
    if not result["at_ceiling"]:
        out.update(frozen_n=result["frozen_n"], stable_read=result["stable_read"],
                   stable_read_sha256=result["stable_read_sha256"])
    if params is not None:
        out.update(treatment_commit=params["treatment_commit"],
                   treatment_harness_hash=params["treatment_harness_hash"])
    return out


def private_results(result, params=None):
    """The ``freeze`` entry of the private results.json."""
    if result["prereg"]["rule"] == "margin":
        return _margin_private_results(result, params)
    ids = report.opaque_ids(result["cases"])
    out = {
        "outcome": OUTCOME_CEILING if result["at_ceiling"] else None,
        "stopped_at_ceiling": result["at_ceiling"],
        "mean_read_coverage": result["mean_read_coverage"], "ceiling": rule.CEILING,
        "prereg_n": len(result["cases"]), "runs_per_case": result["runs_per_case"],
        "baseline_commit": result["baseline_commit"],
        "baseline_run_ids": result["baseline_run_ids"],
        "cases": {c: {"opaque_id": ids[c], "mean": result["case_means"][c],
                      "runs": result["runs"][c]} for c in result["cases"]},
    }
    if not result["at_ceiling"]:
        out.update(power=dict(result["power"], target_lift=stats.TARGET_LIFT,
                              assumed_omega=stats.ASSUMED_OMEGA, z_alpha=stats.Z_ALPHA,
                              z_beta=stats.Z_BETA, power=rule.POWER, min_cases=stats.MIN_CASES),
                   frozen_n=result["frozen_n"], set_size=result["set_size"],
                   shortfall=result["shortfall"], stable_read=result["stable_read"],
                   stable_read_sha256=result["stable_read_sha256"])
    if params is not None:
        out.update(treatment_commit=params["treatment_commit"],
                   treatment_harness_hash=params["treatment_harness_hash"])
    return out


def _named_baseline_line(result):
    """The baseline's report-only planted-risk rates (#160): retrieved and tripwired, over its runs."""
    rows = [r for c in result["cases"] for r in result["runs"][c]]
    n = len(rows)
    return ("Baseline planted risk, report-only: retrieved in %d of %d runs, tripwired in %d of "
            "%d runs." % (sum(r["retrieved"] for r in rows), n,
                          sum(r["tripwired"] for r in rows), n))


def _render_margin_private(result, params):
    ids = report.opaque_ids(result["cases"])
    lines = ["## Freeze", "",
             "Rule margin. Baseline mean %s %s (ceiling %s)." % (
                 _metric_name(result["prereg"]["metric"]), _pct(result["baseline_mean"]),
                 _pct(rule.MARGIN_CEILING)), "",
             "| Case | Opaque | Mean | Runs (run ID: score; read coverage) |",
             "|---|---|---|---|"]
    for c in result["cases"]:
        cells = "; ".join("%s: %s; %s" % (r["run_id"], _pct(r["score"]),
                                          _pct(r["read_coverage"]))
                          for r in result["runs"][c])
        lines.append("| %s | %s | %s | %s |" % (c, ids[c], _pct(result["case_means"][c]), cells))
    if result["prereg"]["metric"] == "named":
        lines += ["", _named_baseline_line(result)]
    if result["at_ceiling"]:
        lines += ["", "Outcome: **%s**." % OUTCOME_CEILING]
        return "\n".join(lines)
    lines += ["", "No power re-check (rule margin): frozen n %d." % result["frozen_n"],
              "", "Stable-read, for G3 (read in at least %d of %d runs; sha256 %s):" % (
                  result["stable_read_min_reads"], result["runs_per_case"],
                  result["stable_read_sha256"]), ""]
    for c, files in result["stable_read"].items():
        lines.append("- %s: %s" % (c, ", ".join(files) or "none"))
    if params is not None:
        lines += ["", "Treatment pinned: %s (harness hash %s)." % (
            params["treatment_commit"], params["treatment_harness_hash"])]
    return "\n".join(lines)


def render_private(result, params=None):
    """PRIVATE.md's generated ``freeze`` section: per case and run, real IDs."""
    if result["prereg"]["rule"] == "margin":
        return _render_margin_private(result, params)
    ids = report.opaque_ids(result["cases"])
    lines = ["## Freeze", "",
             "Baseline mean read coverage %s (ceiling %s)." % (
                 _pct(result["mean_read_coverage"]), _pct(rule.CEILING)), "",
             "| Case | Opaque | Mean | Runs (run ID: coverage; unread) |", "|---|---|---|---|"]
    for c in result["cases"]:
        cells = "; ".join("%s: %s, unread %s" % (r["run_id"], _pct(r["read_coverage"]),
                                                  ", ".join(r["reports_unread"]) or "none")
                          for r in result["runs"][c])
        lines.append("| %s | %s | %s | %s |" % (c, ids[c], _pct(result["case_means"][c]), cells))
    if result["at_ceiling"]:
        lines += ["", "Outcome: **%s**." % OUTCOME_CEILING]
        return "\n".join(lines)
    pw = result["power"]
    lines += ["", "Power re-check: sigma2 %.6f, n required %d, cases to add %d, frozen n %d "
              "(cases/SET has %d)%s." % (pw["sigma2"], pw["n_required"], pw["cases_to_add"],
                                         result["frozen_n"], result["set_size"],
                                         ": SHORTFALL, no FREEZE.md" if result["shortfall"]
                                         else ""),
              "", "Stable-read (read in at least %d of %d runs; sha256 %s):" % (
                  result["stable_read_min_reads"], result["runs_per_case"],
                  result["stable_read_sha256"]), ""]
    for c, files in result["stable_read"].items():
        lines.append("- %s: %s" % (c, ", ".join(files) or "none"))
    if params is not None:
        lines += ["", "Treatment pinned: %s (harness hash %s)." % (
            params["treatment_commit"], params["treatment_harness_hash"])]
    return "\n".join(lines)


# -- lock-time check ------------------------------------------------------------------

def check_lockable(name, text, repo, freeze_commit, env=None):
    """Refuse (FreezeError) a FREEZE.md that ``rig lock freeze`` must not lock.
    Returns its parameters. See the module docstring."""
    from rig import index, lock
    try:
        params = experiment.parse_freeze(text)
    except ValueError as exc:
        raise FreezeError(str(exc))
    if params["experiment"] != name:
        raise FreezeError("FREEZE.md is for experiment %s, not %s" % (params["experiment"], name))
    try:
        prereg = experiment.parse_prereg(
            lock.read_locked(name, "prereg", repo, env).decode("utf-8"))
        prereg_sha = lock.read_ledger(env)["experiments"][name]["prereg"]["sha256"]
    except (lock.LockError, KeyError, ValueError, UnicodeDecodeError) as exc:
        raise FreezeError("cannot read the locked PREREG.md: %s" % exc)
    if params["rule"] != prereg["rule"]:
        raise FreezeError("FREEZE.md is rule %s's, but PREREG.md names rule %s"
                          % (params["rule"], prereg["rule"]))
    if params["cases"] < prereg["cases"]:
        raise FreezeError("FREEZE.md's frozen n %d is below PREREG.md's n %d: n may only grow"
                          % (params["cases"], prereg["cases"]))
    try:
        latest = index.latest(env)
    except index.IndexFileError as exc:
        raise FreezeError(str(exc))
    for item in params["baseline_runs"]:
        rid = item["run_id"]
        line = latest.get(rid)
        if line is None:
            raise FreezeError("FREEZE.md lists baseline run %s, which is not in the index" % rid)
        if line.get("collection_ok") is not True:
            raise FreezeError("FREEZE.md lists run %s, which was not fully collected" % rid)
        if line.get("arm") != "baseline":
            raise FreezeError("FREEZE.md lists run %s, which is arm %s, not baseline"
                              % (rid, line.get("arm")))
        if line.get("disposition") != "valid":
            raise FreezeError("FREEZE.md lists run %s, whose disposition is %s, not valid"
                              % (rid, line.get("disposition")))
        if line.get("experiment") != item["experiment"]:
            raise FreezeError("FREEZE.md lists run %s as a run of %s, but it is %s's"
                              % (rid, item["experiment"], line.get("experiment")))
        if item["source"] == "reused":
            continue  # under its own experiment's PREREG; compute() checks the reuse
        hashes = _read_record(paths.run_dir(rid, env)).get("lock_hashes") or {}
        if hashes.get("prereg_sha256") != prereg_sha:
            raise FreezeError("FREEZE.md lists run %s, which ran under PREREG sha256 %s, not the "
                              "locked %s" % (rid, hashes.get("prereg_sha256"), prereg_sha))
    result = compute(name, repo, env)
    if result["at_ceiling"]:
        margin = prereg["rule"] == "margin"
        raise FreezeError("the baseline's mean %s %s is above the ceiling %s: the "
                          "outcome is %s and there is no FREEZE"
                          % (_metric_name(prereg["metric"]),
                             _pct(result["baseline_mean" if margin else "mean_read_coverage"]),
                             _pct(rule.MARGIN_CEILING if margin else rule.CEILING),
                             OUTCOME_CEILING))
    if result["shortfall"]:
        raise FreezeError("the power re-check needs %d cases but cases/SET has %d"
                          % (result["frozen_n"], result["set_size"]))
    listed = {r["run_id"] for r in params["baseline_runs"]}
    used = set(result["baseline_run_ids"])
    if listed != used:
        raise FreezeError("FREEZE.md's baseline_runs are not the baseline's valid runs: "
                          "missing %s; not the baseline's %s"
                          % (", ".join(sorted(used - listed)) or "none",
                             ", ".join(sorted(listed - used)) or "none"))
    expected = parameters(result, params["treatment_commit"], params["treatment_harness_hash"])
    differ = [k for k, _ in experiment.freeze_keys(params["rule"]) if expected[k] != params[k]]
    if differ:
        raise FreezeError("FREEZE.md does not match the freeze recomputed from the baseline "
                          "runs: %s differ (regenerate it: experiment_report.py freeze %s)"
                          % (", ".join(differ), name))
    # The whole file, not only its block: the public prose states the same
    # numbers, and a hand edit there would publish a freeze that isn't the one
    # enforced.
    if text != render_freeze(expected, result):
        raise FreezeError("FREEZE.md is not the text the reporter generates for this freeze "
                          "(its prose or layout was edited): regenerate it "
                          "(experiment_report.py freeze %s)" % name)
    # The private list FREEZE.md hashes must exist and be that list (#46 reads it).
    stable_path = paths.stable_read_file(name, env)
    try:
        stable_bytes = stable_path.read_bytes()
    except OSError as exc:
        raise FreezeError("cannot read the private stable-read.json %s: %s (regenerate it: "
                          "experiment_report.py freeze %s)" % (stable_path, exc, name))
    if stable_bytes != result["stable_read_bytes"]:
        raise FreezeError("the private stable-read.json %s is not the stable-read list "
                          "FREEZE.md hashes (sha256 %s, expected %s): regenerate it "
                          "(experiment_report.py freeze %s)"
                          % (stable_path, _sha256(stable_bytes), params["stable_read_sha256"],
                             name))
    check_treatment_pin(params, repo, result["branch"], freeze_commit, env)
    return params


# -- the stage ------------------------------------------------------------------------

def run_freeze(name, repo=None, env=None, out=sys.stdout):
    """The ``freeze`` stage. Returns the exit status; raises ReportError,
    ``leak.LeakError`` or ``leak.LeakCheckError`` on a refusal."""
    from rig import leak, lock, runlock
    if not isinstance(name, str) or not lock.EXPERIMENT_RE.match(name):
        raise FreezeError("experiment must be NNN-<slug>, got %r" % (name,))
    repo = report.public_repo(repo, env)
    report.require_experiment_branch(repo, name, env)
    try:
        with runlock.held("experiment_report freeze %s" % name, env):
            result = compute(name, repo, env)
    except runlock.RunLockError as exc:
        raise FreezeError(str(exc))
    except lock.LockError as exc:
        raise FreezeError(str(exc))
    forbidden = leak.load_forbidden(env)

    if result["at_ceiling"]:
        result_path = report.public_file(repo, name, report.RESULT)
        current = report.read_text(result_path)
        result_text = report.set_section(
            current if current is not None else report.result_skeleton(name), "outcome",
            render_ceiling(result))
        json_path = report.public_file(repo, name, report.RESULTS_PUBLIC)
        public = collections.OrderedDict(
            [(result_path, result_text), (json_path, ceiling_public_json(result))])
        report.check_public(public, forbidden)
        _write_private(name, result, None, env)
        for path, text in public.items():
            leak.write_public(path, text, env, forbidden=forbidden)
        margin = result["prereg"]["rule"] == "margin"
        print("%s: baseline mean %s %s is above the ceiling %s; wrote %s and %s"
              % (OUTCOME_CEILING, _metric_name(result["prereg"]["metric"]),
                 _pct(result["baseline_mean" if margin else "mean_read_coverage"]),
                 _pct(rule.MARGIN_CEILING if margin else rule.CEILING),
                 result_path, json_path), file=out)
        return 0

    if result["shortfall"]:
        _write_private(name, result, None, env)
        raise FreezeError("the power re-check needs %d cases (n required %d, sigma2 %.6f) but "
                          "cases/SET has only %d: this case set can't reach the pre-registered "
                          "power; no FREEZE.md was written (recorded in %s)"
                          % (result["frozen_n"], result["power"]["n_required"],
                             result["power"]["sigma2"], result["set_size"],
                             paths.private_results_file(name, env)))

    commit, harness = treatment_pin(repo, result, env)
    params = parameters(result, commit, harness)
    freeze_path = report.public_file(repo, name, experiment.FREEZE)
    text = render_freeze(params, result)
    # The file must read back as what was computed.
    if experiment.parse_freeze(text) != params:
        raise FreezeError("internal error: FREEZE.md's ## Parameters do not read back")
    report.check_public({freeze_path: text}, forbidden)
    report.atomic_write(paths.stable_read_file(name, env),
                        result["stable_read_bytes"].decode("utf-8"))
    _write_private(name, result, params, env)
    leak.write_public(freeze_path, text, env, forbidden=forbidden)
    if params["rule"] == "margin":
        print("wrote %s: frozen n %d (rule margin: no power re-check), baseline mean %s %s.\n"
              "Next: commit and push it on %s, then rig lock freeze %s."
              % (freeze_path, params["cases"], _metric_name(params["metric"]),
                 _pct(params["baseline_mean"]), result["branch"], name), file=out)
        return 0
    print("wrote %s: frozen n %d (PREREG %d, %d added), baseline mean read coverage %s.\n"
          "Next: commit and push it on %s, then rig lock freeze %s."
          % (freeze_path, params["cases"], params["prereg_cases"], params["cases_to_add"],
             _pct(params["mean_read_coverage"]), result["branch"], name), file=out)
    return 0


def _write_private(name, result, params, env):
    report.update_private_results(name, STAGE, private_results(result, params), env)
    report.atomic_write(paths.private_report_file(name, env),
                        report.private_report_text(name, STAGE, render_private(result, params),
                                                   env))
