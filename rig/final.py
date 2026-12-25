"""The final stage: ``experiment_report.py final <exp>`` (#47; #20 stories
19-23, 28): the outcome by the pre-registered rule, and the results files.

**When.** After ``confirm`` (#46) has recorded a complete result. It holds
the rig's run lock (rig/runlock.py) while it reads and checks the runs, so
no ``run-arm``, ``confirm`` or shakedown runs meanwhile. A baseline that
stopped at the ceiling has its outcome already (**Stopped at ceiling**,
written by ``freeze``): there is no treatment, and ``final`` refuses.

**The runs it scores.** The main test uses only run numbers 1 to
``runs_per_case`` of every frozen case: the baseline's through
``arm.baseline_runs`` (the arm's own runs and the ones reused from earlier
experiments, #42), the treatment's through ``arm.treatment_runs``. Every
frozen case counts (no early stopping, no dropped case). The confirmation
runs (run numbers above ``runs_per_case``) only decide the veto.

**The veto** is ``results.json["confirm"]["confirmed_regression"]``. It is
refused if ``confirm`` is missing or not ``complete``, and if the entry is
not what the runs give now: the flags are re-derived from the treatment's
runs and the stable-read lists (rig/stableread.py, checked as ``confirm``
checks them), and the Fisher test re-run on the confirmation runs (the valid
run ending each confirmation slot's chain), so a hand-edited veto, or a run
added after ``confirm``, is caught.

**Integrity checks** (#47's review of #80), on every scored run (the main
runs of both arms, reused baseline runs and the confirmation runs). Refused
unless all hold:

- *Run validity* (as ``confirm`` checks it): each used run is a collected,
  valid run of its arm, case and case-set version, not made with the
  self-test gate bypassed, scored against a key written for its case tree;
  no valid run of either arm is retired by a slot reset; nothing is
  unfinished.
- *Lock hashes.* A run's ``lock_hashes`` are the ledger's: ``prereg_sha256``
  and ``baseline_commit`` of the experiment the run belongs to (a reused run:
  its own experiment's), and ``freeze_sha256`` the FREEZE lock's (a baseline
  run may also predate the freeze: ``null``). ``lock_hashes: null`` (records
  from before #40) and a dict of nulls both mean "no locks", which never
  matches a ledger entry.
- *Commits still pushed.* After ``git fetch origin <branch> main``, the
  PREREG and FREEZE commits, FREEZE's ``treatment_commit`` and the commit the
  treatment ran on are ancestors of ``origin/<branch>``, and
  ``baseline_commit`` of ``origin/main``: a force-push after locking is
  caught. ``origin`` must still be the URL the locks were pushed to.
- *Harness hashes.* All baseline runs share one harness hash,
  ``baseline_commit``'s; all treatment runs share one, FREEZE's
  ``treatment_harness_hash``.
- *Case set.* Every run's ``case_set_version`` is PREREG's.
- *Run line.* Every run's ``settings`` and ``disallowed_tools`` are the ones
  the locked PREREG.md's ``## Run line`` gives for that run's export (its
  ``{EXPORT}`` and ``{EXPORT_ROOT}`` filled in).

**Scores.** Each main run is scored on PREREG's target metric through the
seam (``metrics.run_score``, #120 §1), an exact fraction, so a case mean, a
difference of exactly 0 (**flat**) and the thresholds are decided without
float rounding; ``score.score_run`` gives the reports read and the verdict.

**The outcome** (story 19), in ``rule.OUTCOMES`` order, by PREREG's rule.
Under ``sign_flip``: a confirmed regression is **Regression**; else p <
``rule.ALPHA`` and a mean lift of at least ``rule.LIFT_FLOOR`` (5 points,
the fraction 1/20) is **Win**; else **Not shown**. The test is
``stats.sign_flip_p`` on the per-case differences (treatment minus
baseline), the interval ``stats.sign_flip_interval`` at
``rule.INTERVAL_LEVEL`` (an unbounded side is ``null`` in JSON). Under
``margin`` (#133): rig/margin.py (any of the G1, G2 or G3 vetoes is
**Regression**, naming the guards that fired; else the margin win test),
with its own RESULT.md sections and ``results.public.json``.

**Variance** (story 28). Run-to-run, per arm: the mean over cases of each
case's sample variance of its run scores (σ² as the power re-check takes
it). Between cases: the sample variance of the case means, per arm, and of
the per-case differences.

**Slot resets** (#45's review). ``run-arm --reset-slot`` retires a given-up
slot's attempts so it can be re-run; if the addition makes runs unclean,
repeated resets select for the runs that came out valid. The outcome
publishes the resets and retired runs per arm and, for any treatment reset,
says so next to the outcome; the reasons stay private.

**Outputs.** Every public text is checked (``report.check_public``) before
anything is written; then the private ``results.json`` ``final`` entry and
``PRIVATE.md``'s ``final`` section, then, through ``leak.write_public``,
``RESULT.md``'s generated sections (:data:`RESULT_SECTIONS`) and
``results.public.json`` (:func:`public_results`). Cases appear in public
only as opaque IDs (``report.opaque_ids``) and reports only as positions
(1-based, in answer-key order).

**Cost and activity** (#50, rig/costactivity.py): cost, tokens and turns
per run per arm, the addition's firings and what they named; :func:`compute`
refuses if a baseline run fired the treatment's mechanism.

**For #48-#50.** :func:`compute` returns everything the stage read (the
records of every scored run under ``records``, the main runs by arm and
slot, the scores, the resets); a later section is a ``(name, renderer)``
pair added to :data:`RESULT_SECTIONS` and its public numbers a key added in
:func:`public_results` (and to ``leak.PUBLIC_JSON_KEYS``).

Not a RUNNER_FILES module: the run path never imports it.
"""

import collections
import json
import math
import os
import re
import shlex
import statistics
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

from rig import accounting, costactivity, experiment, paths, reading, report, rule, stats

STAGE = "final"
ARMS = ("baseline", "treatment")
LOCK_KEYS = ("prereg_sha256", "freeze_sha256", "baseline_commit")
REMOTE = "origin"
MAIN = experiment.BASELINE_BRANCH
OUTCOME_CEILING, OUTCOME_REGRESSION, OUTCOME_WIN, OUTCOME_NOT_SHOWN = rule.OUTCOMES
# The floor as the exact fraction it states (5 points = 1/20), not the binary
# float 0.05, which is a hair above 1/20.
LIFT_FLOOR = Fraction(str(rule.LIFT_FLOOR))


class FinalError(report.ReportError):
    """The stage must not produce its outputs: exit 1."""


def _pct(x):
    return "%.1f%%" % (100 * x)


_points = report.points


def _floor():
    return "%g" % (100 * rule.LIFT_FLOOR)


def _lift_points(lift):
    """The mean lift (an exact fraction) in points, to one decimal unless that
    would put it on the other side of the floor (4.977 is "4.98", not "5.0")."""
    exact = 100 * lift
    for digits in range(1, 10):
        text = "%.*f" % (digits, exact)
        if (Fraction(text) >= 100 * LIFT_FLOOR) == (lift >= LIFT_FLOOR):
            return text
    return str(float(exact))


def _float(x):
    """JSON-safe: an infinite interval bound is ``None``."""
    x = float(x)
    return x if math.isfinite(x) else None


def _git(repo, *args, env=None):
    res = subprocess.run(["git"] + list(args), cwd=str(repo), capture_output=True, text=True,
                         stdin=subprocess.DEVNULL, env=None if env is None else dict(env))
    return res.returncode, res.stdout.strip(), res.stderr.strip()


# -- the design and the veto ---------------------------------------------------------

def _ledger(env):
    from rig import lock
    try:
        return lock.read_ledger(env)["experiments"]
    except lock.LockError as exc:
        raise FinalError(str(exc))


def _confirm_entry(name, env):
    """``results.json``'s ``confirm`` entry, refused unless complete."""
    results = report.load_private_results(name, env)
    entry = results.get("confirm")
    if not isinstance(entry, dict):
        raise FinalError("no confirm result for %s: run experiment_report.py confirm %s first "
                         "(the regression veto comes from it)" % (name, name))
    if entry.get("complete") is not True or not isinstance(entry.get("confirmed_regression"),
                                                           bool):
        raise FinalError("the confirm result for %s is incomplete (complete: %s, "
                         "confirmed_regression: %s): run experiment_report.py confirm %s again "
                         "until it completes" % (name, entry.get("complete"),
                                                 entry.get("confirmed_regression"), name))
    return results, entry


def _confirmation_state(g, name, flagged, env):
    """``(schedule, state)`` of the confirmation slots of the flagged cases, as
    ``confirm`` lays them out: each slot's valid run, from the index."""
    from rig import arm, confirm
    schedule = confirm._schedule(flagged, g["runs_per_case"])
    state = {}
    for a in ARMS:
        slots = [(c, k) for c, aa, k in schedule if aa == a]
        try:
            chains = arm.slot_chains(g["latest"], name, a, slots, env)
        except arm.ArmError as exc:
            raise FinalError(str(exc))
        for slot, chain in chains.items():
            s = (slot.case_id, a, slot.run_number)
            if not chain or g["latest"][chain[-1]].get("disposition") != confirm.VALID:
                raise FinalError("confirmation %s %s run %d has no valid run: run "
                                 "experiment_report.py confirm %s again" % (s[0], a, s[2], name))
            state[s] = {"run_id": chain[-1]}
    return schedule, state


def _same_veto(recorded, flags, confirmations, run_ids, stable):
    """Why ``confirm``'s recorded entry differs from the recomputed veto, or None."""
    def flag_key(fs):
        return [(f.get("case_id"), f.get("report"), f.get("treatment_reads")) for f in fs]

    def conf_key(cs):
        return [(c.get("case_id"), c.get("report"), c.get("treatment_read"),
                 c.get("treatment_total"), c.get("baseline_read"), c.get("baseline_total"),
                 c.get("confirmed")) for c in cs]

    if flag_key(recorded.get("flags") or []) != flag_key(flags):
        return "its flags"
    if conf_key(recorded.get("confirmations") or []) != conf_key(confirmations):
        return "its confirmations"
    for got, want in zip(recorded.get("confirmations") or [], confirmations):
        if not isinstance(got.get("p"), (int, float)) or not math.isclose(
                got["p"], want["p"], rel_tol=1e-9, abs_tol=1e-12):
            return "a Fisher p"
    if json.loads(json.dumps(recorded.get("confirmation_runs") or {})) != json.loads(
            json.dumps(run_ids)):
        return "its confirmation runs"
    if (recorded.get("stable_read") or {}).get("cases") != json.loads(json.dumps(stable)):
        return "its stable-read lists"
    if recorded.get("confirmed_regression") is not any(c["confirmed"] for c in confirmations):
        return "confirmed_regression"
    return None


# -- integrity checks ----------------------------------------------------------------

def _no_locks():
    return {k: None for k in LOCK_KEYS}


def _lock_hashes(record):
    """The record's ``lock_hashes`` as a dict of :data:`LOCK_KEYS`; ``null``
    and a dict of nulls are both "no locks"."""
    h = record.get("lock_hashes")
    if h is None:
        return _no_locks()
    if not isinstance(h, dict):
        return None
    return {k: h.get(k) for k in LOCK_KEYS}


def _check_lock_hashes(scored, name, ledger):
    """Every scored run's ``lock_hashes`` match the ledger (module docstring)."""
    for run in scored:
        rid, arm, rec = run["run_id"], run["arm"], run["record"]
        owner = run["experiment"]
        entries = ledger.get(owner) or {}
        prereg, freeze = entries.get("prereg"), entries.get("freeze")
        what = "%s (%s)" % (run["label"], rid)
        if prereg is None:
            raise FinalError("%s belongs to experiment %s, which holds no PREREG lock"
                             % (what, owner))
        got = _lock_hashes(rec)
        if got is None:
            raise FinalError("%s: its lock_hashes are not a JSON object" % what)
        want_freeze = [None if freeze is None else freeze.get("sha256")]
        if arm == "baseline" and not run["confirmation"]:
            want_freeze.append(None)  # a baseline run may predate the freeze
        problems = []
        if got["prereg_sha256"] != prereg.get("sha256"):
            problems.append("prereg_sha256 %s, not the locked %s"
                            % (got["prereg_sha256"], prereg.get("sha256")))
        if got["baseline_commit"] != prereg.get("baseline_commit"):
            problems.append("baseline_commit %s, not the locked %s"
                            % (got["baseline_commit"], prereg.get("baseline_commit")))
        if got["freeze_sha256"] not in want_freeze:
            problems.append("freeze_sha256 %s, not the locked %s"
                            % (got["freeze_sha256"], want_freeze[0]))
        if problems:
            raise FinalError("%s: its lock_hashes do not match the ledger of %s: %s"
                             % (what, owner, "; ".join(problems)))


def _check_pushed(repo, name, entries, treatment_commit, env):
    """Each locked commit is still on ``origin`` (after a fetch)."""
    prereg, freeze = entries["prereg"], entries["freeze"]
    branch = prereg.get("branch")
    git_env = dict(os.environ if env is None else env)
    code, url, err = _git(repo, "remote", "get-url", REMOTE, env=git_env)
    if code != 0:
        raise FinalError("the public repo has no %r remote to check the locks against: %s"
                         % (REMOTE, err))
    for kind, entry in (("PREREG", prereg), ("FREEZE", freeze)):
        if entry.get("remote_url") != url:
            raise FinalError("%s is now %s, but %s.md was locked against %s: the locks must "
                             "be checked on the remote they were pushed to"
                             % (REMOTE, url, kind, entry.get("remote_url")))
    refspecs = ["+refs/heads/%s:refs/remotes/%s/%s" % (b, REMOTE, b) for b in (branch, MAIN)]
    code, _, err = _git(repo, "fetch", "-q", REMOTE, *refspecs, env=git_env)
    if code != 0:
        raise FinalError("cannot fetch %s/%s and %s/%s: %s" % (REMOTE, branch, REMOTE, MAIN, err))
    checks = (("PREREG.md's commit", prereg.get("commit"), branch),
              ("FREEZE.md's commit", freeze.get("commit"), branch),
              ("FREEZE.md's treatment_commit", freeze.get("treatment_commit"), branch),
              ("the treatment's commit", treatment_commit, branch),
              ("baseline_commit", prereg.get("baseline_commit"), MAIN))
    for what, commit, b in checks:
        tracking = "refs/remotes/%s/%s" % (REMOTE, b)
        code, _, err = _git(repo, "merge-base", "--is-ancestor", str(commit), tracking,
                            env=git_env)
        if code == 1:
            raise FinalError("%s %s is no longer on %s/%s: the branch was rewritten (a "
                             "force-push?) after it was locked" % (what, commit, REMOTE, b))
        if code != 0:
            raise FinalError("cannot check %s %s against %s/%s: %s"
                             % (what, commit, REMOTE, b, err))


def _check_harness(scored, repo, prereg_entry, freeze_params, env):
    """One harness hash per arm: ``baseline_commit``'s, and FREEZE's."""
    from rig import collect
    try:
        base = collect.harness_hash(repo, prereg_entry["baseline_commit"], env)
    except collect.CollectError as exc:
        raise FinalError(str(exc))
    want = {"baseline": base, "treatment": freeze_params["treatment_harness_hash"]}
    for a in ARMS:
        found = collections.defaultdict(list)
        for run in scored:
            if run["arm"] == a:
                found[run["record"].get("harness_hash")].append(run["run_id"])
        if set(found) != {want[a]}:
            other = sorted(r for h, rids in found.items() if h != want[a] for r in rids)
            raise FinalError("the %s runs do not share one harness hash, %s: %s differ (%s)"
                             % (a, want[a], ", ".join(other),
                                ", ".join(sorted(str(h) for h in found if h != want[a]))))


def _check_case_set(scored, prereg):
    for run in scored:
        got = run["record"].get("case_set_version")
        if got != prereg["case_set_version"]:
            raise FinalError("%s (%s) has case_set_version %s, not PREREG's %s"
                             % (run["label"], run["run_id"], got, prereg["case_set_version"]))


_SH_BLOCK = re.compile(r"^```sh\n(.*?)^```$", re.S | re.M)


def run_line_template(prereg_text):
    """``(settings, disallowed_tools)`` as the PREREG.md ``## Run line`` gives
    them, with ``{EXPORT}`` and ``{EXPORT_ROOT}`` placeholders."""
    from rig import lock
    section = lock._section(prereg_text, lock.RUN_LINE)
    m = _SH_BLOCK.search(section or "")
    if not m:
        raise FinalError("PREREG.md's ## %s has no command block" % lock.RUN_LINE)
    try:
        tokens = shlex.split(m.group(1).replace("\\\n", " "))
    except ValueError as exc:
        raise FinalError("PREREG.md's ## %s does not parse: %s" % (lock.RUN_LINE, exc))
    if tokens.count("--settings") != 1 or tokens.count("--disallowedTools") != 1:
        raise FinalError("PREREG.md's ## %s must give --settings and --disallowedTools once "
                         "each" % lock.RUN_LINE)
    i = tokens.index("--settings")
    settings = tokens[i + 1] if i + 1 < len(tokens) else None
    disallowed = []
    for t in tokens[tokens.index("--disallowedTools") + 1:]:
        if t.startswith("--"):
            break
        disallowed.append(t)
    if not settings or not disallowed:
        raise FinalError("PREREG.md's ## %s gives no --settings or --disallowedTools value"
                         % lock.RUN_LINE)
    return settings, disallowed


def _fill(template, export, root):
    return template.replace("{EXPORT_ROOT}", root).replace("{EXPORT}", export)


def _check_run_line(scored, template):
    settings, disallowed = template
    for run in scored:
        rec = run["record"]
        export = rec.get("export")
        what = "%s (%s)" % (run["label"], run["run_id"])
        if not isinstance(export, str) or not export.startswith("/"):
            raise FinalError("%s has no export path to check its run line against" % what)
        root = os.path.dirname(export)
        if rec.get("settings") != _fill(settings, export, root):
            raise FinalError("%s: its settings are not PREREG's run line for its export"
                             % what)
        if rec.get("disallowed_tools") != [_fill(t, export, root) for t in disallowed]:
            raise FinalError("%s: its disallowed_tools are not PREREG's run line for its "
                             "export" % what)


# -- computing -------------------------------------------------------------------------

def _score(rid, env):
    from rig import score
    try:
        s = score.score_run(paths.run_dir(rid, env), env=env)
    except score.ScoreError as exc:
        raise FinalError("cannot score run %s: %s" % (rid, exc))
    if not isinstance(s.get("total"), int) or s["total"] < 1:
        raise FinalError("run %s scored against a key with no reports" % rid)
    return s


def _target(metric, rid, key, env):
    """Run ``rid``'s score on the target metric, through the seam (#120 §1):
    an exact Fraction."""
    from rig import metrics, score
    try:
        return metrics.run_score(metric, paths.run_dir(rid, env), key, env)
    except score.ScoreError as exc:
        raise FinalError("cannot score run %s on %s: %s" % (rid, metric, exc))


def _mean(values):
    values = list(values)
    return sum(values, Fraction(0)) / len(values)


def compute(name, repo, env=None):
    """The final result of experiment ``name`` (a dict; see the module
    docstring). Raises :class:`FinalError` (or another ``report.ReportError``)."""
    from rig import arm, confirm, lock, stableread
    ledger = _ledger(env)
    entries = ledger.get(name) or {}
    if entries.get("freeze") is None:
        freeze_result = report.load_private_results(name, env).get("freeze") or {}
        if freeze_result.get("stopped_at_ceiling") is True:
            raise FinalError("the outcome of %s is %s: experiment_report.py freeze wrote it "
                             "(RESULT.md and results.public.json); there is no treatment and "
                             "nothing for final to add" % (name, OUTCOME_CEILING))
        raise FinalError("FREEZE.md of %s is not locked (rig lock freeze %s): no treatment, "
                         "no outcome" % (name, name))
    results, recorded = _confirm_entry(name, env)

    # The runs, checked as confirm checks them (retired valid runs on both
    # arms, unfinished or bypassed runs, each used run's validity).
    g = confirm._gather(name, repo, env)
    prereg, freeze = g["prereg"], g["freeze"]
    runs = g["runs_per_case"]
    cases = g["cases"]
    if len(cases) != freeze["cases"]:
        raise FinalError("the arms have %d cases, not the frozen n %d"
                         % (len(cases), freeze["cases"]))

    # The veto, re-derived.
    flags, treatment_reads = confirm._flags(g)
    flagged = sorted({f["case_id"] for f in flags})
    confirm._check_strays(g, name, flagged)
    schedule, state = _confirmation_state(g, name, flagged, env)
    confirmations, run_ids = confirm._confirmations(g, flags, schedule, state)
    why = _same_veto(recorded, flags, confirmations, run_ids, g["stable"])
    if why is not None:
        raise FinalError("results.json's confirm entry does not match what the runs give now "
                         "(%s differ): run experiment_report.py confirm %s again" % (why, name))
    confirmed_regression = any(c["confirmed"] for c in confirmations)

    # Every scored run, for the integrity checks.
    records = g["checker"].records
    scored = []
    for (c, k), src in sorted(g["baseline"].items()):
        scored.append({"run_id": src["run_id"], "arm": "baseline", "experiment": src["experiment"],
                       "confirmation": False, "label": "baseline %s run %d" % (c, k)})
    for (c, k), rid in sorted(g["treatment"].items()):
        scored.append({"run_id": rid, "arm": "treatment", "experiment": name,
                       "confirmation": False, "label": "treatment %s run %d" % (c, k)})
    for c, a, k in schedule:
        scored.append({"run_id": state[(c, a, k)]["run_id"], "arm": a, "experiment": name,
                       "confirmation": True, "label": "confirmation %s %s run %d" % (c, a, k)})
    for run in scored:
        run["record"] = records[run["run_id"]]
    _check_lock_hashes(scored, name, ledger)
    _check_case_set(scored, prereg)
    try:
        prereg_text = lock.read_locked(name, "prereg", repo, env).decode("utf-8")
    except (lock.LockError, UnicodeDecodeError) as exc:
        raise FinalError(str(exc))
    _check_run_line(scored, run_line_template(prereg_text))
    _check_harness(scored, repo, entries["prereg"], freeze, env)
    _check_pushed(repo, name, entries, g["treatment_commit"], env)

    # Scores: run numbers 1..runs_per_case of every frozen case, on the
    # PREREG's target metric (exact Fractions); under margin also each run's
    # trap outcomes, G1 count and verdict (rig/margin.py).
    from rig import margin
    is_margin = prereg["rule"] == "margin"
    ids = report.opaque_ids(cases)
    per_case = collections.OrderedDict()
    for c in cases:
        row = {"opaque_id": ids[c]}
        key = g["checker"].key(c)
        for a in ARMS:
            arm_runs = []
            for k in range(1, runs + 1):
                rid = (g["baseline"][(c, k)]["run_id"] if a == "baseline"
                       else g["treatment"][(c, k)])
                s = _score(rid, env)
                arm_runs.append({"run_id": rid, "run_number": k, "read": s["read"],
                                 "total": s["total"], "read_coverage": s["read_coverage"],
                                 "reports_read": s["reports_read"],
                                 "reports_unread": s["reports_unread"],
                                 "exact": _target(prereg["metric"], rid, key, env)})
                if is_margin:
                    arm_runs[-1].update(margin.run_detail(rid, s, key, env, prereg["metric"]))
                if a == "baseline":
                    arm_runs[-1].update(source=g["baseline"][(c, k)]["source"],
                                        experiment=g["baseline"][(c, k)]["experiment"])
            row[a] = arm_runs
            row["%s_mean" % a] = _mean(r["exact"] for r in arm_runs)
        row["difference"] = row["treatment_mean"] - row["baseline_mean"]
        per_case[c] = row

    diffs = [per_case[c]["difference"] for c in cases]
    lift = _mean(diffs)
    if is_margin:
        key_of = g["checker"].key
        if prereg["metric"] == margin.NAMED:
            key_of = margin.named_key_of(key_of)
        decision = margin.decide(per_case, cases, key_of, lift, confirmed_regression)
        outcome = decision["outcome"]
        sign_flip = {}
    else:
        p = stats.sign_flip_p([float(d) for d in diffs])
        interval = stats.sign_flip_interval([float(d) for d in diffs],
                                            level=rule.INTERVAL_LEVEL)
        significant = p < rule.ALPHA
        over_floor = lift >= LIFT_FLOOR
        if confirmed_regression:
            outcome = OUTCOME_REGRESSION
        elif significant and over_floor:
            outcome = OUTCOME_WIN
        else:
            outcome = OUTCOME_NOT_SHOWN
        sign_flip = {"p": p, "interval": interval, "significant": significant,
                     "over_floor": over_floor}

    variance = {
        "run_to_run": {a: _mean(statistics.variance([r["exact"] for r in per_case[c][a]])
                                for c in cases) for a in ARMS},
        "between_case": {a: statistics.variance([per_case[c]["%s_mean" % a] for c in cases])
                         for a in ARMS},
    }
    variance["between_case"]["difference"] = statistics.variance(diffs)

    resets = {a: [] for a in ARMS}
    try:
        for entry in arm.slot_resets(name, env):
            resets[entry["arm"]].append(entry)
    except arm.ArmError as exc:
        raise FinalError(str(exc))

    out = {
        "experiment": name, "prereg": prereg, "freeze": freeze, "runs_per_case": runs,
        "cases": cases, "opaque_ids": ids, "per_case": per_case,
        "baseline_commit": g["baseline_commit"], "treatment_commit": g["treatment_commit"],
        "harness_hash": {"baseline": next(r["record"]["harness_hash"] for r in scored
                                          if r["arm"] == "baseline"),
                         "treatment": freeze["treatment_harness_hash"]},
        "rule": prereg["rule"], "metric": prereg["metric"],
        "diffs": diffs, "lift": lift, "outcome": outcome,
        "improved": sum(d > 0 for d in diffs), "worse": sum(d < 0 for d in diffs),
        "flat": sum(d == 0 for d in diffs), "variance": variance,
        "confirm": recorded, "confirmed_regression": confirmed_regression,
        "stable": g["stable"], "stable_source": g["source"], "flags": flags,
        "stable_min_reads": stableread.min_reads(runs),
        "treatment_reads": treatment_reads, "confirmations": confirmations,
        "confirmation_runs": run_ids, "resets": resets,
        "baseline_runs": [g["baseline"][(c, k)] for c in cases for k in range(1, runs + 1)],
        "treatment_run_ids": [g["treatment"][(c, k)] for c in cases for k in range(1, runs + 1)],
        "keys": {c: g["checker"].key(c) for c in cases},
        "records": records, "scored": scored, "private_results": results,
        "accounting": accounting.account(name, g, schedule, state, resets, env),
    }
    out.update(sign_flip)
    out["reading"] = reading.compute(out, env)  # #49
    # Cost and addition activity (#50): refuses if the baseline fired the
    # treatment's mechanism.
    out["cost_activity"] = costactivity.compute(out, env, repo)
    if is_margin:
        # G4 (a flag, no vote) and the hook evidence read the cost and activity.
        decision.update(margin.after_cost(out))
        out["margin"] = decision
    return out


# -- public text -----------------------------------------------------------------------

def _position(result, case_id, report_file):
    files = [r["file"] for r in result["keys"][case_id]["reports"]]
    return files.index(report_file) + 1


def _interval_text(interval):
    lo, hi = interval

    def bound(x):
        return "unbounded" if not math.isfinite(x) else "%s" % _points(x)
    return "%s to %s points" % (bound(lo), bound(hi))


def _reason(result):
    floor = _floor()
    if result["outcome"] == OUTCOME_REGRESSION:
        return ("A regression flag was confirmed, which vetoes the merge whatever the lift "
                "(%s)." % ("p = %s, mean lift %s points" % (report.p_text(result["p"]),
                                                              _lift_points(result["lift"]))))
    if result["outcome"] == OUTCOME_WIN:
        return ("The lift is significant (p = %s < %g) and at least the %s-point floor, with "
                "no confirmed regression." % (report.p_text(result["p"]), rule.ALPHA, floor))
    if not result["significant"]:
        return ("The lift is not significant (p = %s, not below %g)."
                % (report.p_text(result["p"]), rule.ALPHA))
    return ("The lift is significant (p = %s < %g) but under the %s-point floor."
            % (report.p_text(result["p"]), rule.ALPHA, floor))


def _reset_lines(result):
    counts = {a: (len(result["resets"][a]),
                  sum(len(e.get("retired_run_ids") or []) for e in result["resets"][a]))
              for a in ARMS}
    lines = ["Slot resets (`rig run-arm --reset-slot`): baseline %d (%d runs retired), "
             "treatment %d (%d runs retired)." % (counts["baseline"] + counts["treatment"])]
    n = counts["treatment"][0]
    if n:
        lines += ["", "**Selection risk:** %d treatment slot reset%s retired %d discarded "
                  "run%s. If the addition makes runs unclean, re-running given-up slots "
                  "selects for the runs that came out valid; read the lift with that in mind."
                  % (n, "" if n == 1 else "s", counts["treatment"][1],
                     "" if counts["treatment"][1] == 1 else "s")]
    return lines


def render_outcome(result):
    n, runs = len(result["cases"]), result["runs_per_case"]
    lines = ["## Outcome", "",
             "**%s.** %s" % (result["outcome"], _reason(result)), "",
             "- Mean lift in read coverage: **%s points** (%g%% sign-flip interval by test "
             "inversion: %s)." % (_lift_points(result["lift"]), 100 * rule.INTERVAL_LEVEL,
                                  _interval_text(result["interval"])),
             "- Exact one-sided sign-flip test over all 2^%d flips of the per-case mean "
             "differences: p = %s (alpha %g)." % (n, report.p_text(result["p"]), rule.ALPHA),
             "- Cases: %d (the frozen n) x %d runs per arm; improved %d, worse %d, flat %d."
             % (n, runs, result["improved"], result["worse"], result["flat"]),
             "- Regression veto: %s." % ("a confirmed regression" if
                                         result["confirmed_regression"] else
                                         "no confirmed regression"),
             "- Rule (fixed in the rig): a confirmed regression is **%s**; else p < %g and a "
             "mean lift of at least %s points is **%s**; else **%s**."
             % (OUTCOME_REGRESSION, rule.ALPHA, _floor(), OUTCOME_WIN,
                OUTCOME_NOT_SHOWN), ""]
    lines += _reset_lines(result)
    return "\n".join(lines)


def render_cases(result):
    lines = ["## Cases", "",
             "Mean read coverage per case over its %d runs per arm; difference in points "
             "(treatment minus baseline)." % result["runs_per_case"], "",
             "| Case | Baseline mean | Treatment mean | Difference |", "|---|---|---|---|"]
    for c in result["cases"]:
        row = result["per_case"][c]
        lines.append("| %s | %s | %s | %s |" % (row["opaque_id"], _pct(row["baseline_mean"]),
                                                 _pct(row["treatment_mean"]),
                                                 _points(float(row["difference"]), sign=True)))
    lines += ["", "Improved %d, worse %d, flat %d (difference exactly 0)."
              % (result["improved"], result["worse"], result["flat"])]
    return "\n".join(lines)


def render_veto(result):
    ids, rpc = result["opaque_ids"], result["runs_per_case"]
    lines = ["## Regression veto", "",
             "Stable-read reports (by position in the dossier): read in at least %d of a "
             "case's %d baseline runs. A flag: the treatment read one in at most %d of its %d "
             "runs; each flagged case got %d more runs per side and a one-sided Fisher exact "
             "test, confirmed at p < %g." % (result["stable_min_reads"],
                                             rpc, rule.FLAG_MAX_READS, rpc, rule.CONFIRM_RUNS,
                                             rule.FISHER_ALPHA), "",
             "| Case | Stable-read positions |", "|---|---|"]
    for c in result["cases"]:
        pos = [_position(result, c, f) for f in result["stable"][c]]
        lines.append("| %s | %s |" % (ids[c], ", ".join(map(str, pos)) or "none"))
    lines.append("")
    if not result["flags"]:
        lines.append("No flag: the treatment read every stable-read report in more than %d of "
                     "its runs." % rule.FLAG_MAX_READS)
        return "\n".join(lines)
    conf = {(x["case_id"], x["report"]): x for x in result["confirmations"]}
    lines += ["| Case | Position | Treatment reads | Confirmation: treatment | "
              "Confirmation: baseline | Fisher p | Confirmed |",
              "|---|---|---|---|---|---|---|"]
    for f in result["flags"]:
        x = conf[(f["case_id"], f["report"])]
        lines.append("| %s | %d | %d of %d | %d of %d | %d of %d | %s | %s |"
                     % (ids[f["case_id"]], _position(result, f["case_id"], f["report"]),
                        f["treatment_reads"], f["treatment_runs"], x["treatment_read"],
                        x["treatment_total"], x["baseline_read"], x["baseline_total"],
                        report.p_text(x["p"], alpha=rule.FISHER_ALPHA),
                        "yes" if x["confirmed"] else "no"))
    lines += ["", "Confirmed regression: **%s**." % ("yes" if result["confirmed_regression"]
                                                     else "no")]
    return "\n".join(lines)


def render_variance(result):
    from rig import freeze
    v = result["variance"]
    return "\n".join([
        "## Variance", "",
        "For sizing the next experiment (%s on the 0-1 scale)."
        % freeze._metric_name(result["metric"]), "",
        "- Run-to-run (mean over cases of each case's sample variance of its run scores): "
        "baseline %.6f, treatment %.6f." % (v["run_to_run"]["baseline"],
                                            v["run_to_run"]["treatment"]),
        "- Between cases (sample variance of the case means): baseline %.6f, treatment %.6f; "
        "of the per-case differences %.6f." % (v["between_case"]["baseline"],
                                               v["between_case"]["treatment"],
                                               v["between_case"]["difference"])])


# RESULT.md's generated sections, in order: (name, renderer of compute()'s
# result). #48-#50 add theirs here.
RESULT_SECTIONS = (
    ("outcome", render_outcome),
    ("cases", render_cases),
    ("regression-veto", render_veto),
    ("variance", render_variance),
    ("reading", reading.render),  # #49
    (costactivity.SECTION, costactivity.render),
    ("run-accounting", accounting.render_accounting),
    ("harness-coverage", accounting.render_coverage),
)


def result_sections(result):
    """RESULT.md's generated sections for ``result``'s rule."""
    if result["rule"] == "margin":
        from rig import margin
        return margin.result_sections(result["metric"])
    return RESULT_SECTIONS


def regression_public(result):
    """The stable-read veto (G3 under margin) for ``results.public.json``, by
    opaque case ID and report position."""
    ids = result["opaque_ids"]
    return collections.OrderedDict([
        ("confirmed_regression", result["confirmed_regression"]),
        ("stable_read_min_reads", result["stable_min_reads"]),
        ("flag_max_reads", rule.FLAG_MAX_READS), ("confirm_runs", rule.CONFIRM_RUNS),
        ("fisher_alpha", rule.FISHER_ALPHA),
        ("stable_read", collections.OrderedDict(
            (ids[c], [_position(result, c, f) for f in result["stable"][c]])
            for c in result["cases"])),
        ("regression_flags", [collections.OrderedDict([
            ("case", ids[f["case_id"]]),
            ("position", _position(result, f["case_id"], f["report"])),
            ("treatment_reads", f["treatment_reads"]),
            ("treatment_runs", f["treatment_runs"])]) for f in result["flags"]]),
        ("confirmations", [collections.OrderedDict([
            ("case", ids[x["case_id"]]),
            ("position", _position(result, x["case_id"], x["report"])),
            ("treatment_read", x["treatment_read"]),
            ("treatment_total", x["treatment_total"]),
            ("baseline_read", x["baseline_read"]),
            ("baseline_total", x["baseline_total"]),
            ("fisher_p", x["p"]), ("confirmed", x["confirmed"])])
            for x in result["confirmations"]]),
    ])


def slot_resets_public(result):
    return {a: {"resets": len(result["resets"][a]),
                "retired_runs": sum(len(e.get("retired_run_ids") or [])
                                    for e in result["resets"][a])}
            for a in ARMS}


def confirmation_ids(result):
    """``{arm: [run ID]}`` of the confirmation runs."""
    conf = collections.OrderedDict()
    for a in ARMS:
        conf[a] = [rid for c in result["confirmation_runs"]
                   for rid in result["confirmation_runs"][c][a]]
    return conf


def public_results(result):
    """``results.public.json``: aggregates, opaque case IDs and report
    positions only (``leak.PUBLIC_JSON_KEYS``)."""
    if result["rule"] == "margin":
        from rig import margin
        return margin.public_results(result)
    ids = result["opaque_ids"]
    v = result["variance"]
    return collections.OrderedDict([
        ("schema", report.RESULTS_SCHEMA), ("experiment", result["experiment"]),
        ("stage", STAGE), ("outcome", result["outcome"]),
        ("n", len(result["cases"])), ("runs_per_case", result["runs_per_case"]),
        ("case_set_version", result["prereg"]["case_set_version"]),
        ("baseline_commit", result["baseline_commit"]),
        ("treatment_commit", result["treatment_commit"]),
        ("harness_hash", result["harness_hash"]),
        ("alpha", rule.ALPHA), ("lift_floor", rule.LIFT_FLOOR),
        ("interval_level", rule.INTERVAL_LEVEL),
        ("mean_lift", float(result["lift"])), ("p", result["p"]),
        ("interval", [_float(x) for x in result["interval"]]),
        ("improved", result["improved"]), ("worse", result["worse"]),
        ("flat", result["flat"]),
        ("cases", [collections.OrderedDict([
            ("case", ids[c]), ("baseline_mean", float(result["per_case"][c]["baseline_mean"])),
            ("treatment_mean", float(result["per_case"][c]["treatment_mean"])),
            ("difference", float(result["per_case"][c]["difference"]))])
            for c in result["cases"]]),
        ("run_to_run_variance", {a: float(v["run_to_run"][a]) for a in ARMS}),
        ("between_case_variance", {k: float(x) for k, x in v["between_case"].items()}),
        ("regression", regression_public(result)),
        ("slot_resets", slot_resets_public(result)),
        ("baseline_run_ids", [r["run_id"] for r in result["baseline_runs"]]),
        ("treatment_run_ids", list(result["treatment_run_ids"])),
        ("confirmation_run_ids", confirmation_ids(result)),
        ("reading", reading.public(result["reading"])),  # #49
        ("cost_activity", costactivity.public(result)),
        ("run_accounting", accounting.public_accounting(result)),
        ("harness_coverage", accounting.coverage_line(result)),
    ])


# -- private outputs -------------------------------------------------------------------

def private_results(result):
    """The ``final`` entry of the private results.json (real IDs and names)."""
    if result["rule"] == "margin":
        from rig import margin
        return margin.private_results(result)

    def run(r):
        return {k: v for k, v in r.items() if k != "exact"}

    v = result["variance"]
    return {
        "outcome": result["outcome"], "p": result["p"], "mean_lift": float(result["lift"]),
        "mean_lift_exact": str(result["lift"]),
        "interval": [_float(x) for x in result["interval"]],
        "interval_level": rule.INTERVAL_LEVEL, "alpha": rule.ALPHA,
        "lift_floor": rule.LIFT_FLOOR, "significant": result["significant"],
        "over_floor": result["over_floor"],
        "confirmed_regression": result["confirmed_regression"],
        "improved": result["improved"], "worse": result["worse"], "flat": result["flat"],
        "runs_per_case": result["runs_per_case"],
        "baseline_commit": result["baseline_commit"],
        "treatment_commit": result["treatment_commit"], "harness_hash": result["harness_hash"],
        "cases": {c: {"opaque_id": row["opaque_id"],
                      "baseline": [run(r) for r in row["baseline"]],
                      "treatment": [run(r) for r in row["treatment"]],
                      "baseline_mean": float(row["baseline_mean"]),
                      "treatment_mean": float(row["treatment_mean"]),
                      "difference": float(row["difference"]),
                      "difference_exact": str(row["difference"])}
                  for c, row in result["per_case"].items()},
        "variance": {"run_to_run": {a: float(x) for a, x in v["run_to_run"].items()},
                     "between_case": {k: float(x) for k, x in v["between_case"].items()}},
        "slot_resets": result["resets"],
        "scored_runs": [{"run_id": r["run_id"], "arm": r["arm"], "experiment": r["experiment"],
                         "confirmation": r["confirmation"], "label": r["label"]}
                        for r in result["scored"]],
        "cost_activity": costactivity.private(result),
        "integrity_checks": ["run validity", "lock hashes", "case set", "run line",
                             "harness hashes", "commits pushed"],
        "reading": reading.private(result["reading"]),  # #49
    }


def render_private(result):
    """PRIVATE.md's generated ``final`` section."""
    if result["rule"] == "margin":
        from rig import margin
        return margin.render_private(result)
    lines = ["## Final", "", "Outcome: **%s**. %s" % (result["outcome"], _reason(result)), "",
             "| Case | Opaque | Baseline runs | Treatment runs | Difference |",
             "|---|---|---|---|---|"]
    for c, row in result["per_case"].items():
        cells = ["; ".join("%s: %d/%d" % (r["run_id"], r["read"], r["total"]) for r in row[a])
                 for a in ARMS]
        lines.append("| %s | %s | %s | %s | %s |" % (c, row["opaque_id"], cells[0], cells[1],
                                                     _points(float(row["difference"]), True)))
    lines += ["", "Slot resets:"]
    if not any(result["resets"].values()):
        lines.append("none.")
    for a in ARMS:
        for e in result["resets"][a]:
            lines.append("- %s %s run %s at %s: retired %s (%s)"
                         % (a, e.get("case_id"), e.get("run_number"), e.get("ts"),
                            ", ".join(e.get("retired_run_ids") or []), e.get("reason")))
    return "\n".join(lines)


# -- the stage -------------------------------------------------------------------------

def run_final(name, repo=None, env=None, out=sys.stdout):
    """The ``final`` stage. Returns the exit status (0); raises
    ``report.ReportError``, ``leak.LeakError`` or ``leak.LeakCheckError`` on a
    refusal (nothing written)."""
    from rig import leak, lock, runlock
    if not isinstance(name, str) or not lock.EXPERIMENT_RE.match(name):
        raise FinalError("experiment must be NNN-<slug>, got %r" % (name,))
    repo = report.public_repo(repo, env)
    report.require_experiment_branch(repo, name, env)
    try:
        with runlock.held("experiment_report final %s" % name, env):
            result = compute(name, repo, env)
    except runlock.RunLockError as exc:
        raise FinalError(str(exc))

    forbidden = leak.load_forbidden(env)
    result_path = report.public_file(repo, name, report.RESULT)
    text = report.read_text(result_path)
    if text is None:
        text = report.result_skeleton(name)
    for section, render in result_sections(result):
        text = report.set_section(text, section, render(result))
    json_path = report.public_file(repo, name, report.RESULTS_PUBLIC)
    public = collections.OrderedDict([
        (result_path, text),
        (json_path, json.dumps(public_results(result), indent=2) + "\n")])
    report.check_public(public, forbidden)

    report.update_private_results(name, STAGE, private_results(result), env)
    report.atomic_write(paths.private_report_file(name, env),
                        report.private_report_text(name, STAGE, render_private(result), env))
    for path, body in public.items():
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        leak.write_public(path, body, env, forbidden=forbidden)
    if result["rule"] == "margin":
        from rig import margin
        print("%s; wrote %s and %s" % (margin.summary(result), result_path, json_path),
              file=out)
    else:
        print("%s: mean lift %s points (%s), p = %s, %d cases; wrote %s and %s"
              % (result["outcome"], _lift_points(result["lift"]),
                 _interval_text(result["interval"]), report.p_text(result["p"]),
                 len(result["cases"]), result_path, json_path), file=out)
    print("HARNESS_COVERAGE.md Result column: %s" % accounting.coverage_line(result), file=out)
    return 0
