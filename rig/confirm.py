"""The confirm stage: ``experiment_report.py confirm <exp>`` (#46; #20 stories
18, 23): regression flags and confirmation runs.

**When.** After the treatment arm is complete (every slot of the frozen n
cases x ``runs_per_case`` has a valid treatment run), before ``final``
(#47). It holds the rig's run lock (rig/runlock.py) throughout, so no other
``run-arm`` or ``shakedown`` runs meanwhile.

**The runs it reads.** The baseline's through ``arm.baseline_runs`` (the
arm's own valid runs and the ones reused from earlier experiments, #42: the
index alone misses those); the treatment's through ``arm.treatment_runs``.
Runs retired in ``slot-resets.jsonl`` belong to no slot.

**Stable-read reports** (rig/stableread.py). PREREG's n cases: the private
``stable-read.json``, used only once its sha256 is FREEZE.md's
``stable_read_sha256`` and its baseline run IDs are still the baseline's.
Cases added by the power re-check: ``stable-read-added.json``, which ``rig
run-arm <exp> treatment`` locked before the first treatment run; it must
still be what the added cases' baseline runs give, by the same rule.

**Flags** (story 18). A stable-read report is flagged when the treatment
reads it in at most ``rule.FLAG_MAX_READS`` of the case's ``runs_per_case``
treatment runs. No flag: the stage records that and exits 0, running
nothing.

**Confirmation runs.** Each flagged case (not report: one set of runs serves
every flagged report of the case) gets ``rule.CONFIRM_RUNS`` more runs per
side. They are ordinary experiment runs (``runner.run`` through
``rerun.run_slot``: same records, same index, same lock gate, discarded runs
re-run up to 3 attempts), stored alongside the originals, and **tagged as
confirmation runs by their run number**: ``runs_per_case + 1`` to
``runs_per_case + CONFIRM_RUNS`` (``rig run-arm`` treats 1..``runs_per_case``
as its slots and never sees these). The baseline side runs on the ledger's
``baseline_commit``, the treatment side on the commit the treatment arm ran
on (FREEZE's harness). **Arms alternate**: the runs start in the order
baseline k, treatment k, baseline k+1, ... (case by case within each k), up
to ``rule.MAX_PARALLEL_RUNS`` at once. The schedule and each slot's
attempts go to the private ``confirm-runs.json``. A slot given up after 3
discarded attempts stops the stage (exit 1, results recorded as incomplete);
it needs a person: ``rig run-arm <exp> <arm> --reset-slot CASE RUN --reason
TEXT`` retires its chain, and running ``confirm`` again resumes. A stop
request (SIGINT or SIGTERM) lets the runs in flight finish.

**Confirmation** (stories 18, 23). For each flagged report, a one-sided
Fisher exact test (``stats.fisher_one_sided``: treatment reads less) on the
``CONFIRM_RUNS`` new runs per side only; confirmed when p < ``rule.FISHER_ALPHA``
(the strict inequality PREREG.md's other test uses). A confirmed flag is a
**Regression** (#47 applies the outcome).

**Outputs.** Private only: ``results.json``'s ``confirm`` entry (stable-read
lists and where they came from, flags, confirmations with p, the
confirmation run IDs, ``confirmed_regression``: ``True``/``False``, or
``None`` while incomplete) and ``PRIVATE.md``'s generated ``confirm``
section. Nothing public: #47 publishes the veto with opaque IDs.

**Refusals** (exit 1, nothing written): a bad experiment name; the working
copy not on the experiment branch; the run lock held; PREREG or FREEZE not
locked or not matching; a stable-read list that fails its check; an
incomplete treatment or baseline; a valid run retired by a slot reset (either
arm); an unfinished or unclassified run, or one made with the self-test gate
bypassed, on either arm; a used run that is not a collected valid run of its
arm, case and case-set version (the experiment's own runs also: under the
locked PREREG, and FREEZE for the treatment, on the arm's commit); an answer
key written against another case tree; treatment runs on a harness other than
FREEZE's; confirmation runs of a case that is not flagged or past
``CONFIRM_RUNS``; and a given-up confirmation slot (before running
anything).

Not a RUNNER_FILES module: the run path never imports it.
"""

import collections
import concurrent.futures
import contextlib
import datetime
import json
import os
import sys
import tempfile

from rig import experiment, paths, report, rule, stats

STAGE = "confirm"
RUN_LIST = "confirm-runs.json"
RUN_LIST_SCHEMA = 1
ARMS = ("baseline", "treatment")
VALID = "valid"
POLL_SECONDS = 0.5


class ConfirmError(report.ReportError):
    """The stage must not go on: exit 1."""


def _utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_list_file(name, env=None):
    """``confirm-runs.json`` in experiment ``name``'s private twin."""
    return paths.private_experiment_dir(name, env) / RUN_LIST


def _label(case_id, arm, run_number):
    return "%s %s run %d" % (case_id, arm, run_number)


# -- the design and the runs -----------------------------------------------------

def _design(name, repo, env):
    from rig import lock
    try:
        entries = lock.read_ledger(env)["experiments"].get(name, {})
    except lock.LockError as exc:
        raise ConfirmError(str(exc))
    if entries.get("prereg") is None:
        raise ConfirmError("PREREG.md of %s is not locked (rig lock prereg %s)" % (name, name))
    if entries.get("freeze") is None:
        raise ConfirmError("FREEZE.md of %s is not locked (rig lock freeze %s): no treatment, "
                           "nothing to confirm" % (name, name))
    try:
        prereg = experiment.parse_prereg(lock.read_locked(name, "prereg", repo, env)
                                         .decode("utf-8"))
        freeze = experiment.parse_freeze(lock.read_locked(name, "freeze", repo, env)
                                         .decode("utf-8"))
    except (lock.LockError, ValueError, UnicodeDecodeError) as exc:
        raise ConfirmError(str(exc))
    # Both rules veto on #11's stable-read regression (G3 under margin), so
    # this stage is the same under either; the two files must agree on it.
    if freeze["rule"] != prereg["rule"]:
        raise ConfirmError("FREEZE.md of %s is rule %s's, but PREREG.md names rule %s"
                           % (name, freeze["rule"], prereg["rule"]))
    if not entries["prereg"].get("baseline_commit"):
        raise ConfirmError("the ledger's prereg lock for %s has no baseline_commit" % name)
    return prereg, freeze, entries["prereg"], entries["freeze"]


def _read_record(rid, env):
    path = paths.run_record_file(paths.run_dir(rid, env))
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ConfirmError("cannot read %s: %s" % (path, exc))
    if not isinstance(record, dict):
        raise ConfirmError("%s is not a JSON object" % path)
    return record


class _Runs(object):
    """Checks and scores the runs the stage uses, each once."""

    def __init__(self, name, prereg, prereg_entry, freeze_entry, latest, env):
        self.name, self.prereg, self.env, self.latest = name, prereg, env, latest
        self.prereg_sha = prereg_entry.get("sha256")
        self.freeze_sha = freeze_entry.get("sha256")
        self.keys = {}
        self.records = {}

    def key(self, case_id):
        from rig import keys
        if case_id not in self.keys:
            try:
                self.keys[case_id] = keys.load_key(case_id, self.env)
            except keys.AnswerKeyError as exc:
                raise ConfirmError(str(exc))
        return self.keys[case_id]

    def check(self, rid, arm, case_id, what, commit=None, own=True):
        """``record.json`` of run ``rid`` after the checks (see the module
        docstring); ``commit``: the harness commit an own run must have."""
        line = self.latest.get(rid) or {}
        if line.get("arm") != arm or line.get("disposition") != VALID:
            raise ConfirmError("%s (%s) is not a valid %s run in the index" % (what, rid, arm))
        if line.get("collection_ok") is not True:
            raise ConfirmError("%s (%s) was not fully collected" % (what, rid))
        record = _read_record(rid, self.env)
        if record.get("selftest_bypassed") or record.get("selftest_probe"):
            raise ConfirmError("%s (%s) was made with the self-test gate bypassed" % (what, rid))
        if record.get("case_id") != case_id:
            raise ConfirmError("%s (%s) is a run of case %s" % (what, rid, record.get("case_id")))
        if record.get("case_set_version") != self.prereg["case_set_version"]:
            raise ConfirmError("%s (%s) has case_set_version %s, not PREREG's %s"
                               % (what, rid, record.get("case_set_version"),
                                  self.prereg["case_set_version"]))
        if own:
            if record.get("experiment") != self.name or line.get("experiment") != self.name:
                raise ConfirmError("%s (%s) is a run of experiment %s"
                                   % (what, rid, record.get("experiment")))
            hashes = record.get("lock_hashes") or {}
            if hashes.get("prereg_sha256") != self.prereg_sha:
                raise ConfirmError("%s (%s) ran under PREREG sha256 %s, not the locked %s"
                                   % (what, rid, hashes.get("prereg_sha256"), self.prereg_sha))
            if arm == "treatment" and hashes.get("freeze_sha256") != self.freeze_sha:
                raise ConfirmError("%s (%s) ran under FREEZE sha256 %s, not the locked %s"
                                   % (what, rid, hashes.get("freeze_sha256"), self.freeze_sha))
            if commit is not None and record.get("harness_commit") != commit:
                raise ConfirmError("%s (%s) ran on %s, not %s"
                                   % (what, rid, record.get("harness_commit"), commit))
        key = self.key(case_id)
        if key["case_tree"] != record.get("case_tree"):
            raise ConfirmError("the answer key of %s was written against case tree %s, but %s "
                               "(%s) saw %s: fix the key (rig key check) first"
                               % (case_id, key["case_tree"], what, rid, record.get("case_tree")))
        self.records[rid] = record
        return record

    def reads(self, rid):
        """The report files run ``rid`` read (``score.score_run``)."""
        from rig import score
        try:
            return list(score.score_run(paths.run_dir(rid, self.env), env=self.env)
                        ["reports_read"])
        except score.ScoreError as exc:
            raise ConfirmError("cannot score run %s: %s" % (rid, exc))


def _experiment_lines(latest, name):
    return [l for l in latest.values()
            if l.get("experiment") == name and not l.get("selftest_probe")]


def _gather(name, repo, env):
    """Everything the stage needs, checked. See the module docstring."""
    from rig import arm, collect, index, stableread
    prereg, freeze, prereg_entry, freeze_entry = _design(name, repo, env)
    runs_per_case = prereg["runs_per_case"]
    try:
        frozen = stableread.frozen(name, freeze, env)
    except stableread.StableReadError as exc:
        raise ConfirmError(str(exc))
    try:
        baseline = arm.baseline_runs(name, repo, env)
        treatment = arm.treatment_runs(name, repo, env)
    except arm.ArmError as exc:
        raise ConfirmError(str(exc))
    try:
        latest = index.latest(env)
    except index.IndexFileError as exc:
        raise ConfirmError(str(exc))
    cases = sorted({c for c, _ in treatment})
    if cases != sorted({c for c, _ in baseline}):
        raise ConfirmError("the arms' cases differ: baseline %s, treatment %s"
                           % (sorted({c for c, _ in baseline}), cases))

    retired = {a: arm.retired_run_ids(name, a, env) for a in ARMS}
    mine = _experiment_lines(latest, name)
    for a in ARMS:
        bad = sorted(r for r in retired[a] if (latest.get(r) or {}).get("disposition") == VALID)
        if bad:
            raise ConfirmError("%s run(s) %s are valid yet retired in %s: a slot reset may only "
                               "retire a given-up slot's discarded attempts"
                               % (a, ", ".join(bad), paths.slot_resets_file(name, env)))
    # The arms' own slots (an unclassified confirmation run, left by a rig that
    # died, is discarded and re-run in its chain like any other attempt).
    replaced = {l.get("replaces_run_id") for l in latest.values() if l.get("replaces_run_id")}
    unfinished = sorted(l["run_id"] for l in mine if l.get("arm") in ARMS
                        and l.get("disposition") is None and l["run_id"] not in replaced
                        and l["run_id"] not in retired[l["arm"]]
                        and not (isinstance(l.get("run_number"), int)
                                 and l["run_number"] > runs_per_case))
    if unfinished:
        raise ConfirmError("run(s) %s of %s are unfinished or unclassified (no disposition)"
                           % (", ".join(unfinished), name))
    bypassed = sorted(l["run_id"] for l in mine if l.get("selftest_bypassed"))
    if bypassed:
        raise ConfirmError("run(s) %s of %s were made with the self-test gate bypassed "
                           "(RIG_SELFTEST_BYPASS, for the rig's own tests only): they can't be "
                           "part of an experiment" % (", ".join(bypassed), name))

    checker = _Runs(name, prereg, prereg_entry, freeze_entry, latest, env)
    base_commit = prereg_entry["baseline_commit"]
    for (case_id, k), src in sorted(baseline.items()):
        checker.check(src["run_id"], "baseline", case_id, "baseline %s run %d" % (case_id, k),
                      commit=base_commit, own=src["source"] == "run")
    commits = set()
    for (case_id, k), rid in sorted(treatment.items()):
        rec = checker.check(rid, "treatment", case_id, "treatment %s run %d" % (case_id, k))
        commits.add(rec.get("harness_commit"))
    if len(commits) != 1:
        raise ConfirmError("treatment runs of %s used several commits (%s)"
                           % (name, ", ".join(sorted(map(str, commits)))))
    treat_commit = commits.pop()
    try:
        harness = collect.harness_hash(repo, treat_commit, env)
    except collect.CollectError as exc:
        raise ConfirmError(str(exc))
    if harness != freeze["treatment_harness_hash"]:
        raise ConfirmError("the treatment ran on %s, whose harness hash %s is not the %s "
                           "FREEZE.md pinned" % (treat_commit, harness,
                                                 freeze["treatment_harness_hash"]))

    # Stable-read lists: PREREG's n cases from the frozen file, the rest from
    # the list locked at the treatment gate.
    prereg_n = freeze["prereg_cases"]
    frozen_cases = cases[:prereg_n]
    if sorted(frozen["stable_read"]) != frozen_cases:
        raise ConfirmError("stable-read.json covers cases %s, not PREREG's n cases %s"
                           % (sorted(frozen["stable_read"]), frozen_cases))
    want_ids = [baseline[(c, k)]["run_id"] for c in frozen_cases
                for k in range(1, runs_per_case + 1)]
    if frozen.get("baseline_run_ids") != want_ids:
        raise ConfirmError("stable-read.json was derived from other baseline runs than the "
                           "baseline's now")
    # Every treatment run of the experiment counts, discarded attempts too.
    starts = [_read_record(l["run_id"], env).get("started_at") for l in mine
              if l.get("arm") == "treatment"]
    if not all(isinstance(s, str) and s for s in starts):
        raise ConfirmError("a treatment run's record.json has no started_at")
    try:
        added = stableread.added(name, cases, prereg_n, runs_per_case, repo, env,
                                 first_treatment_start=min(starts))
    except stableread.StableReadError as exc:
        raise ConfirmError(str(exc))
    stable, source = collections.OrderedDict(), {}
    for c in cases:
        if c in frozen_cases:
            stable[c], source[c] = list(frozen["stable_read"][c]), "frozen"
        else:
            stable[c], source[c] = list(added["stable_read"][c]), "added"
    return {
        "prereg": prereg, "freeze": freeze, "runs_per_case": runs_per_case, "cases": cases,
        "baseline": baseline, "treatment": treatment, "latest": latest, "retired": retired,
        "checker": checker, "baseline_commit": base_commit, "treatment_commit": treat_commit,
        "stable": stable, "source": source,
        "frozen_sha256": freeze["stable_read_sha256"],
        "added_sha256": None if added is None else stableread.sha256(
            stableread.added_file(name, env).read_bytes()),
    }


def _flags(g):
    """``(flags, treatment reads)``: each stable-read report the treatment
    read in at most ``rule.FLAG_MAX_READS`` of its runs."""
    ids = report.opaque_ids(g["cases"])
    runs = g["runs_per_case"]
    reads, flags = collections.OrderedDict(), []
    for c in g["cases"]:
        reads[c] = [{"run_id": g["treatment"][(c, k)], "run_number": k,
                     "reports_read": g["checker"].reads(g["treatment"][(c, k)])}
                    for k in range(1, runs + 1)]
        for f in g["stable"][c]:
            n = sum(f in r["reports_read"] for r in reads[c])
            if n <= rule.FLAG_MAX_READS:
                flags.append({"case_id": c, "opaque_id": ids[c], "report": f,
                              "treatment_reads": n, "treatment_runs": runs,
                              "treatment_run_ids": [r["run_id"] for r in reads[c]]})
    return flags, reads


# -- confirmation runs -----------------------------------------------------------

def _schedule(flagged, runs_per_case):
    """``[(case, arm, run_number)]`` in start order: arms alternate."""
    return [(c, a, runs_per_case + k) for k in range(1, rule.CONFIRM_RUNS + 1)
            for c in flagged for a in ARMS]


def _check_strays(g, name, flagged):
    """Refuse confirmation runs (run number above runs_per_case) that are not
    of a flagged case's confirmation slots."""
    top = g["runs_per_case"] + rule.CONFIRM_RUNS
    stray = []
    for l in _experiment_lines(g["latest"], name):
        k = l.get("run_number")
        if l.get("arm") not in ARMS or l["run_id"] in g["retired"][l["arm"]]:
            continue
        if not isinstance(k, int) or k < 1:
            stray.append(l["run_id"])
        elif k > g["runs_per_case"] and (l.get("case_id") not in flagged or k > top):
            stray.append(l["run_id"])
    if stray:
        raise ConfirmError("run(s) %s of %s have run numbers that are not the slots of an arm or "
                           "of a flagged case's %d confirmation runs (%d-%d): this needs a person"
                           % (", ".join(sorted(stray)), name, rule.CONFIRM_RUNS,
                              g["runs_per_case"] + 1, top))


def _write_run_list(name, g, schedule, state, env):
    data = {
        "schema": RUN_LIST_SCHEMA, "experiment": name, "runs_per_case": g["runs_per_case"],
        "confirm_runs": rule.CONFIRM_RUNS, "max_parallel_runs": rule.MAX_PARALLEL_RUNS,
        "baseline_commit": g["baseline_commit"], "treatment_commit": g["treatment_commit"],
        "complete": all(state[s]["status"] == VALID for s in schedule),
        "updated_at": _utc(),
        "slots": [{"case_id": c, "arm": a, "run_number": k, "status": state[(c, a, k)]["status"],
                   "run_id": state[(c, a, k)]["run_id"],
                   "attempts": state[(c, a, k)]["attempts"],
                   "error": state[(c, a, k)]["error"]} for c, a, k in schedule],
    }
    path = run_list_file(name, env)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".%s." % path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, str(path))
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise
    return path


def _attempt(a):
    return {"run_id": a.run_id, "disposition": a.disposition,
            "failed_checks": list(a.failed_checks), "replaces_run_id": a.replaces_run_id}


def _run_confirmations(name, repo, env, g, schedule, stop, out, timeout, stall_seconds):
    """Fill every confirmation slot. Returns ``(state, problems)``."""
    from rig import arm, export, rerun, runner
    latest = g["latest"]
    chains = {}
    for a in ARMS:
        slots = [(c, k) for c, aa, k in schedule if aa == a]
        try:
            for slot, chain in arm.slot_chains(latest, name, a, slots, env).items():
                chains[(slot.case_id, a, slot.run_number)] = chain
        except arm.ArmError as exc:
            raise ConfirmError(str(exc))
    state = {}
    given_up = []
    for s in schedule:
        chain = chains[s]
        done = bool(chain) and latest[chain[-1]].get("disposition") == VALID
        state[s] = {"status": VALID if done else "pending",
                    "run_id": chain[-1] if done else None,
                    "attempts": [{"run_id": rid, "disposition": latest[rid].get("disposition"),
                                  "replaces_run_id": latest[rid].get("replaces_run_id")}
                                 for rid in chain], "error": None}
        if not done and len(chain) >= rerun.MAX_ATTEMPTS:
            given_up.append(s)
    if given_up:
        raise ConfirmError(
            "confirmation slot(s) %s were given up after %d discarded attempts; this needs a "
            "person: rig run-arm %s <arm> --reset-slot CASE RUN --reason TEXT, then confirm "
            "again" % (", ".join(_label(*s) for s in given_up), rerun.MAX_ATTEMPTS, name))
    _write_run_list(name, g, schedule, state, env)
    commit = {"baseline": g["baseline_commit"], "treatment": g["treatment_commit"]}
    run_kwargs = {"timeout": runner.RUN_TIMEOUT_SECONDS if timeout is None else timeout,
                  "stall_seconds": runner.STALL_SECONDS if stall_seconds is None
                  else stall_seconds}
    problems = []

    def fill(s):
        c, a, k = s
        return rerun.run_slot(c, None, repo=repo, env=env, prior=chains[s], commit=commit[a],
                              experiment=name, arm=a, run_number=k, **run_kwargs)

    def settle(s, fut):
        st = state[s]
        try:
            res = fut.result()
        except (runner.RunError, export.ExportError, rerun.RerunError) as exc:
            st.update(status="refused", error=str(exc),
                      attempts=[_attempt(a) for a in getattr(exc, "attempts", [])])
            problems.append("%s: refused: %s" % (_label(*s), exc))
            return False
        except Exception as exc:
            st.update(status="error", error="%s: %s" % (type(exc).__name__, exc),
                      attempts=[_attempt(a) for a in getattr(exc, "attempts", [])])
            problems.append("%s: %s: %s" % (_label(*s), type(exc).__name__, exc))
            return False
        st["attempts"] = [_attempt(a) for a in res.attempts]
        if res.exhausted:
            st["status"] = "exhausted"
            problems.append("%s: no valid run after %d attempts (%s); giving up on this slot"
                            % (_label(*s), rerun.MAX_ATTEMPTS,
                               ", ".join(a.run_id for a in res.attempts)))
            return False
        st.update(status=VALID, run_id=res.valid.run_id)
        if res.runs:
            print("experiment_report confirm: %s: valid %s" % (_label(*s), res.valid.run_id),
                  file=out)
        return True

    pending = [s for s in schedule if state[s]["status"] != VALID]
    in_flight = {}
    stopped = interrupted = False
    with concurrent.futures.ThreadPoolExecutor(rule.MAX_PARALLEL_RUNS) as pool:
        while pending or in_flight:
            if stop is not None and stop.is_set() and not interrupted:
                interrupted = stopped = True
                problems.append("interrupted")
            while pending and not stopped and len(in_flight) < rule.MAX_PARALLEL_RUNS:
                s = pending.pop(0)
                in_flight[pool.submit(fill, s)] = s
            if not in_flight:
                break
            done, _ = concurrent.futures.wait(in_flight, timeout=POLL_SECONDS,
                                              return_when=concurrent.futures.FIRST_COMPLETED)
            for fut in done:
                if not settle(in_flight.pop(fut), fut):
                    stopped = True
            if done:
                _write_run_list(name, g, schedule, state, env)
    _write_run_list(name, g, schedule, state, env)
    return state, problems


# -- results ---------------------------------------------------------------------

def _confirmations(g, flags, schedule, state):
    """Fisher's test per flagged report on the confirmation runs; and the run IDs."""
    checker = g["checker"]
    commit = {"baseline": g["baseline_commit"], "treatment": g["treatment_commit"]}
    run_ids = collections.OrderedDict()
    reads = {}
    for c, a, k in schedule:
        rid = state[(c, a, k)]["run_id"]
        checker.check(rid, a, c, "confirmation %s" % _label(c, a, k), commit=commit[a])
        run_ids.setdefault(c, {"baseline": [], "treatment": []})[a].append(rid)
        reads[rid] = checker.reads(rid)
    out = []
    for f in flags:
        ids = run_ids[f["case_id"]]
        t_read = sum(f["report"] in reads[r] for r in ids["treatment"])
        b_read = sum(f["report"] in reads[r] for r in ids["baseline"])
        p = stats.fisher_one_sided(treatment_read=t_read, treatment_total=len(ids["treatment"]),
                                   baseline_read=b_read, baseline_total=len(ids["baseline"]))
        out.append({"case_id": f["case_id"], "opaque_id": f["opaque_id"], "report": f["report"],
                    "treatment_read": t_read, "treatment_total": len(ids["treatment"]),
                    "baseline_read": b_read, "baseline_total": len(ids["baseline"]),
                    "p": p, "confirmed": p < rule.FISHER_ALPHA})
    return out, run_ids


def _results(g, flags, treatment_reads, confirmations, run_ids, complete):
    return {
        "complete": complete,
        "confirmed_regression": (any(c["confirmed"] for c in confirmations)
                                 if complete else None),
        "runs_per_case": g["runs_per_case"], "flag_max_reads": rule.FLAG_MAX_READS,
        "confirm_runs": rule.CONFIRM_RUNS, "fisher_alpha": rule.FISHER_ALPHA,
        "stable_read_rule": {"stable_read": rule.STABLE_READ,
                             "min_reads": _min_reads(g["runs_per_case"])},
        "baseline_commit": g["baseline_commit"], "treatment_commit": g["treatment_commit"],
        "treatment_harness_hash": g["freeze"]["treatment_harness_hash"],
        "stable_read": {"cases": g["stable"], "source": g["source"],
                        "frozen_sha256": g["frozen_sha256"], "added_sha256": g["added_sha256"]},
        "treatment_runs": treatment_reads,
        "flags": flags, "confirmations": confirmations, "confirmation_runs": run_ids,
    }


def _min_reads(runs_per_case):
    from rig import stableread
    return stableread.min_reads(runs_per_case)


def _pct(x):
    return "%.1f%%" % (100 * x)


def render_private(g, res):
    """PRIVATE.md's generated ``confirm`` section: real case IDs and report names."""
    lines = ["## Confirm", "",
             "Stable-read: read in at least %d of %d baseline runs. A flag: the treatment "
             "read it in at most %d of its %d runs; each flagged case gets %d more runs per "
             "side and a one-sided Fisher exact test per flagged report, confirmed at p < %g."
             % (res["stable_read_rule"]["min_reads"], g["runs_per_case"], rule.FLAG_MAX_READS,
                g["runs_per_case"], rule.CONFIRM_RUNS, rule.FISHER_ALPHA), "",
             "| Case | Opaque | Stable-read (source) |", "|---|---|---|"]
    ids = report.opaque_ids(g["cases"])
    for c in g["cases"]:
        lines.append("| %s | %s | %s (%s) |" % (c, ids[c], ", ".join(g["stable"][c]) or "none",
                                                 g["source"][c]))
    lines.append("")
    if not res["flags"]:
        lines.append("No regression flag: the treatment read every stable-read report in more "
                     "than %d of its runs." % rule.FLAG_MAX_READS)
        return "\n".join(lines)
    lines += ["Flags:", ""]
    for f in res["flags"]:
        lines.append("- %s (%s) %s: read in %d of %d treatment runs (%s)"
                     % (f["case_id"], f["opaque_id"], f["report"], f["treatment_reads"],
                        f["treatment_runs"], ", ".join(f["treatment_run_ids"])))
    if not res["complete"]:
        lines += ["", "Confirmation runs incomplete: see %s." % RUN_LIST]
        return "\n".join(lines)
    lines += ["", "| Case | Report | Treatment read | Baseline read | Fisher p | Confirmed |",
              "|---|---|---|---|---|---|"]
    for c in res["confirmations"]:
        lines.append("| %s (%s) | %s | %d/%d | %d/%d | %s | %s |"
                     % (c["case_id"], c["opaque_id"], c["report"], c["treatment_read"],
                        c["treatment_total"], c["baseline_read"], c["baseline_total"],
                        report.p_text(c["p"], alpha=rule.FISHER_ALPHA, fixed=True),
                        "yes" if c["confirmed"] else "no"))
    lines += ["", "Confirmation runs:", ""]
    for c, ids_ in res["confirmation_runs"].items():
        lines.append("- %s baseline: %s" % (c, ", ".join(ids_["baseline"])))
        lines.append("- %s treatment: %s" % (c, ", ".join(ids_["treatment"])))
    lines += ["", "Confirmed regression: **%s**." % ("yes" if res["confirmed_regression"]
                                                     else "no")]
    return "\n".join(lines)


def _write_private(name, g, res, env):
    report.update_private_results(name, STAGE, res, env)
    report.atomic_write(paths.private_report_file(name, env),
                        report.private_report_text(name, STAGE, render_private(g, res), env))


# -- the stage -------------------------------------------------------------------

def run_confirm(name, repo=None, env=None, out=sys.stdout, stop=None, timeout=None,
                stall_seconds=None):
    """The ``confirm`` stage. Returns the exit status (0); raises ReportError
    (ConfirmError) on a refusal or an incomplete confirmation."""
    from rig import lock, runlock
    if not isinstance(name, str) or not lock.EXPERIMENT_RE.match(name):
        raise ConfirmError("experiment must be NNN-<slug>, got %r" % (name,))
    repo = report.public_repo(repo, env)
    report.require_experiment_branch(repo, name, env)
    try:
        with runlock.held("experiment_report confirm %s" % name, env):
            return _confirm(name, repo, env, out, stop, timeout, stall_seconds)
    except runlock.RunLockError as exc:
        raise ConfirmError(str(exc))


def _confirm(name, repo, env, out, stop, timeout, stall_seconds):
    g = _gather(name, repo, env)
    flags, treatment_reads = _flags(g)
    flagged = sorted({f["case_id"] for f in flags})
    _check_strays(g, name, flagged)
    if not flags:
        res = _results(g, flags, treatment_reads, [], collections.OrderedDict(), True)
        _write_private(name, g, res, env)
        print("no regression flag: the treatment read every stable-read report in more than %d "
              "of its %d runs per case; recorded in %s"
              % (rule.FLAG_MAX_READS, g["runs_per_case"], paths.private_results_file(name, env)),
              file=out)
        return 0
    schedule = _schedule(flagged, g["runs_per_case"])
    print("%d regression flag(s) in %d case(s): %d confirmation runs per side per case"
          % (len(flags), len(flagged), rule.CONFIRM_RUNS), file=out)
    state, problems = _run_confirmations(name, repo, env, g, schedule, stop, out, timeout,
                                         stall_seconds)
    if any(state[s]["status"] != VALID for s in schedule):
        res = _results(g, flags, treatment_reads, [], collections.OrderedDict(), False)
        _write_private(name, g, res, env)
        raise ConfirmError("the confirmation runs are incomplete (%s); %s; run confirm again "
                           "to resume" % (run_list_file(name, env), "; ".join(problems)
                                          or "stopped"))
    # The runs just made are in the index now.
    from rig import index
    try:
        g["checker"].latest = index.latest(env)
    except index.IndexFileError as exc:
        raise ConfirmError(str(exc))
    confirmations, run_ids = _confirmations(g, flags, schedule, state)
    res = _results(g, flags, treatment_reads, confirmations, run_ids, True)
    _write_private(name, g, res, env)
    for c in confirmations:
        print("%s %s: treatment read it in %d/%d, baseline in %d/%d; Fisher p = %s: %s"
              % (c["opaque_id"], c["report"], c["treatment_read"], c["treatment_total"],
                 c["baseline_read"], c["baseline_total"],
                 report.p_text(c["p"], alpha=rule.FISHER_ALPHA, fixed=True),
                 "confirmed" if c["confirmed"] else "not confirmed"), file=out)
    print("%s; recorded in %s" % ("confirmed regression" if res["confirmed_regression"]
                                  else "no flag confirmed",
                                  paths.private_results_file(name, env)), file=out)
    return 0
