"""``rig run-arm <exp> baseline|treatment``: run an arm as pre-registered (#41;
#20 stories 8, 12, 13).

**The design.** PREREG.md (read only through ``lock.read_locked``) gives
``n`` (``cases``), ``runs_per_case``, ``case_set_version`` and the experiment
``branch`` (``experiment.parse_prereg``). Once FREEZE.md is locked, ``n`` is
the frozen n in its ``## Parameters`` block (``experiment.parse_freeze``), for
both arms: n may only grow at the power re-check, so a frozen n below
PREREG's is refused, and a baseline re-run after FREEZE fills the added
cases' slots. The arm's cases are the first ``n`` IDs of ``cases/SET`` in
sorted order (not file order: ``case_set_version`` hashes the sorted IDs, so
a reordered SET keeps its version, and both arms must still pick the same
cases) at ``MUNGER_CASES_REF``, whose case-set version must be PREREG's.

**The harness.** The baseline runs on the ledger's ``baseline_commit``
(``main`` at the PREREG lock). The treatment runs on the experiment branch's
tip, **pinned once**: the first treatment run fixes it, and a resumed arm
keeps the commit its earlier runs used (read from the index) even if the
branch has moved since, so the treatment harness cannot change part-way.
Every run gets ``commit=``; ``runner.run``'s lock gate checks it. The
commit's harness hash must also be the ``treatment_harness_hash`` FREEZE.md
pinned (#45), checked here before anything runs and again by the gate.

**The schedule.** A slot is (case, run number). Round ``k`` is run ``k`` of
every case, in case order; round ``k`` finishes before round ``k+1``
starts ("run order within an arm"), and up to ``rule.MAX_PARALLEL_RUNS``
slots of a round are in flight at once. Each slot is filled by
``rerun.run_slot`` (a discarded run is re-run, up to 3 attempts), in one
worker, so there are never more than ``MAX_PARALLEL_RUNS`` runs at once.

**Resuming.** The index (``index.latest``) is the source of truth: a slot's
earlier attempts are the index lines with this experiment, arm, case and run
number, ordered by ``replaces_run_id`` into one chain and passed as
``prior``. A slot whose chain ends in a valid run is skipped; a half-done
one continues its chain; an exhausted one (3 discarded attempts) stays given
up and stops the arm (it needs a person). Lines that do not form one chain
(a fork, a run replacing one of another slot) are a refusal.

**Recovering a given-up slot** (#45). ``rig run-arm <exp> <arm> --reset-slot
CASE RUN --reason TEXT`` (:func:`reset_slot`) runs nothing: for a slot whose
chain is ``rerun.MAX_ATTEMPTS`` discarded attempts it appends ``{ts,
experiment, arm, case_id, run_number, retired_run_ids, reason}`` to the
private ``slot-resets.jsonl`` (``paths.slot_resets_file``). Retired runs stay
on disk and in the index but belong to no slot (:func:`retired_run_ids`), so
the next ``run-arm`` starts the slot on a fresh chain. A slot with a valid
run, or fewer attempts, can't be reset; the case is never dropped and n never
changes. A given-up **confirmation slot** (#46: run number ``runs_per_case +
1`` to ``runs_per_case + rule.CONFIRM_RUNS`` of one of the arm's cases, with
attempts; rig/confirm.py) is reset the same way.

**The treatment gate's stable-read lock** (#46). Before a treatment arm runs
anything, ``stableread.lock_added`` locks the stable-read list of the cases
the power re-check added (from their own baseline runs, by the freeze's
rule) in the private ``stable-read-added.json``, or checks the one already
locked; it refuses to lock one once a treatment run exists.

**Reuse** (#42, rig/reuse.py). Before scheduling, a baseline slot with no
index line of its own is filled by an earlier run when that run's last index
line is a valid ``arm: baseline`` run of another locked experiment whose
reuse key (harness hash, RUNNER_VERSION, case tree hash, model, effort,
Claude Code version) and case-set version match; each miss is logged with
the differing components. Reuses are recorded (``reuse.reuse_file``) before
anything runs and are then final: every later ``run-arm`` of either arm
reads them back, re-checked against the index, and the treatment's
baseline-completeness check counts them (:func:`baseline_runs` is that
check, for the reporters).

**Stopping.** A refusal (``RunError``/``ExportError``/``RerunError``), an
exhausted slot, a crash or a stop request (SIGINT or SIGTERM to ``rig
run-arm``) stops the arm from starting
more slots; the slots in flight finish and are recorded. ``run-arm`` exits 1
and running it again resumes.

**Refusals before anything runs**: a bad experiment name; another
``run-arm`` (of any experiment) or ``rig shakedown`` running (the rig's run
lock, rig/runlock.py, held for the whole arm, so no slot is ever run by two
processes and ``MAX_PARALLEL_RUNS`` holds for the rig); a lock
not in force or not matching (``read_locked``);
FREEZE without a valid ``## Parameters`` block or with a frozen n below
PREREG's; a case set that differs from PREREG's or has fewer than ``n``
cases; a treatment while any baseline slot lacks a valid run, its own or
reused (unrun, unclassified, discarded or given up); index lines of a slot
that are not one chain; treatment runs on more than one commit; a recorded
reuse that no longer holds (its run is no longer a valid baseline run of a
locked experiment, of the slot's case and PREREG's case-set version), or a
reused slot this arm has run too.

**The run list** (``paths.arm_run_list_file``: ``<arm>-runs.json`` in the
private experiment folder) is rewritten (atomically) as each slot ends:
the design, the commit, and every slot in schedule order with its
``status`` (``valid``, ``exhausted``, ``refused``, ``error`` or
``pending``), the valid ``run_id`` and ``source`` (``run``: a run of this
arm; ``reused``: an earlier experiment's baseline run, with
``reused_from``: its experiment, arm, case, run number, run ID and matched
key), and every attempt; and ``reuse_misses``, the latest miss per
candidate run. It is a report; the index (and, for reuses, the reuse
record) decides what is done.

Not a RUNNER_FILES module: it decides what to run, not how a run executes.
"""

import collections
import concurrent.futures
import contextlib
import datetime
import fcntl
import io
import json
import os
import signal
import sys
import tempfile
import threading

from rig import caseset, experiment, index, lock, paths, reuse, rule, runlock

RUN_LIST_SCHEMA = 1
POLL_SECONDS = 0.5  # how often the scheduler checks for a stop request
ARMS = lock.ARMS
VALID = "valid"

Slot = collections.namedtuple("Slot", ["case_id", "run_number"])


class ArmError(Exception):
    """The arm must not run (or go on running) as asked."""


def _utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# -- the plan ----------------------------------------------------------------------

@contextlib.contextmanager
def _arm_locked(name, arm, env):
    try:
        with runlock.held("rig run-arm %s %s" % (name, arm), env):
            yield
    except runlock.RunLockError as exc:
        raise ArmError(str(exc))


def _read(name, which, repo, env):
    try:
        return lock.read_locked(name, which, repo, env).decode("utf-8")
    except lock.LockError as exc:
        raise ArmError(str(exc))
    except UnicodeDecodeError as exc:
        raise ArmError("%s of %s is not UTF-8: %s" % (which, name, exc))


def _design(name, repo, env):
    """``(prereg, FREEZE parameters or None, ledger prereg entry)`` from the locked files."""
    prereg_text = _read(name, "prereg", repo, env)
    try:
        prereg = experiment.parse_prereg(prereg_text)
    except ValueError as exc:
        raise ArmError("PREREG.md of %s: %s" % (name, exc))
    try:
        entries = lock.read_ledger(env)["experiments"].get(name, {})
    except lock.LockError as exc:
        raise ArmError(str(exc))
    freeze = None
    if entries.get("freeze") is not None:
        try:
            freeze = experiment.parse_freeze(_read(name, "freeze", repo, env))
        except ValueError as exc:
            raise ArmError("%s" % exc)
        if freeze["cases"] < prereg["cases"]:
            raise ArmError("FREEZE.md's frozen n %d is below PREREG.md's n %d: n may only grow"
                           % (freeze["cases"], prereg["cases"]))
    return prereg, freeze, entries["prereg"]


def _cases(prereg, n, env):
    try:
        ref = caseset.resolve_ref(env)
        version = caseset.set_version(env, commit=ref)
        ids = caseset.set_ids(env, commit=ref)
    except caseset.CaseError as exc:
        raise ArmError(str(exc))
    if version != prereg["case_set_version"]:
        raise ArmError("the case set at %s=%s has version %s, not PREREG.md's %s"
                       % (paths.CASES_REF, paths.cases_ref(env), version,
                          prereg["case_set_version"]))
    if len(ids) < n:
        raise ArmError("cases/SET at %s lists %d cases; the arm needs n = %d"
                       % (ref, len(ids), n))
    # Sorted, as case_set_version hashes them: the version pins this choice.
    return sorted(ids)[:n]


def _chain(lines, what):
    """The run IDs of one slot's index ``lines``, oldest first, following
    ``replaces_run_id``. ArmError if they are not one chain."""
    after = collections.defaultdict(list)
    for line in lines:
        after[line.get("replaces_run_id")].append(line["run_id"])
    chain, prev = [], None
    while after.get(prev):
        if len(after[prev]) > 1:
            raise ArmError("%s: runs %s all replace %s: the slot's attempts fork"
                           % (what, ", ".join(after[prev]), prev or "nothing"))
        prev = after[prev][0]
        chain.append(prev)
    if len(chain) != len(lines):
        stray = sorted(set(l["run_id"] for l in lines) - set(chain))
        raise ArmError("%s: runs %s are not in the slot's chain of attempts %s"
                       % (what, ", ".join(stray), chain))
    return chain


def _slot_lines(latest, name, arm, runs_per_case, retired=frozenset(), numbers=None):
    """``{Slot: [index line]}`` for the arm's runs (run numbers 1..runs_per_case,
    or those in ``numbers``), leaving out ``retired`` runs (the chains of
    slots a person reset)."""
    if numbers is None:
        numbers = range(1, runs_per_case + 1)
    out = collections.defaultdict(list)
    for line in latest.values():
        if (line.get("experiment") == name and line.get("arm") == arm
                and not line.get("selftest_probe") and line["run_id"] not in retired
                and isinstance(line.get("run_number"), int)
                and line["run_number"] in numbers):
            out[Slot(line.get("case_id"), line["run_number"])].append(line)
    return out


def slot_chains(latest, name, arm, slots, env=None):
    """``{Slot: [run_id, ...]}``: the chain of attempts of each of ``arm``'s
    ``slots`` (any run numbers: #46's confirmation slots are above
    ``runs_per_case``), oldest first, leaving out retired runs. ArmError if a
    slot's index lines are not one chain."""
    slots = [Slot(*s) for s in slots]
    lines = _slot_lines(latest, name, arm, 0, retired_run_ids(name, arm, env),
                        numbers=set(s.run_number for s in slots))
    return {s: _chain(lines.get(s, []), "%s %s" % (arm, _label(s))) for s in slots}


def _schedule(cases, runs_per_case):
    return [Slot(c, k) for k in range(1, runs_per_case + 1) for c in cases]


def _label(slot):
    return "%s run %d" % slot


def plan(name, arm, repo, env, out=sys.stderr):
    """Everything the arm needs, checked; ArmError if it must not run."""
    prereg, freeze, entry = _design(name, repo, env)
    frozen = None if freeze is None else freeze["cases"]
    n = prereg["cases"] if frozen is None else frozen
    runs = prereg["runs_per_case"]
    cases = _cases(prereg, n, env)
    schedule = _schedule(cases, runs)
    try:
        latest = index.latest(env)
    except index.IndexFileError as exc:
        raise ArmError(str(exc))
    lines = _slot_lines(latest, name, arm, runs, retired_run_ids(name, arm, env))
    chains = {s: _chain(lines.get(s, []), "%s %s" % (arm, _label(s))) for s in schedule}
    locked = _locked(env)
    reused = _recorded_reuse(latest, name, schedule, locked, prereg, env)
    found = reuse.Found({}, [])

    if arm == "baseline":
        commit, branch = entry.get("baseline_commit"), experiment.BASELINE_BRANCH
        if not isinstance(commit, str) or not commit:
            raise ArmError("the ledger's prereg lock for %s has no baseline_commit" % name)
        both = [_label(s) for s in schedule if s in reused and lines.get(s)]
        if both:
            raise ArmError("baseline %s: reused (%s) yet run by this arm too"
                           % (", ".join(both), reuse.reuse_file(name, env)))
        open_slots = [s for s in schedule if not lines.get(s) and s not in reused]
        found = _find_reuse(latest, name, open_slots, reused, locked, repo, commit, prereg, env)
        reused = {**reused, **found.hits}
    else:
        if freeze is None:
            raise ArmError("experiment %s has no FREEZE lock, so no treatment run: "
                           "rig lock freeze %s" % (name, name))
        branch = prereg["branch"]
        _, missing = _baseline_filled(latest, name, schedule, runs, reused, env)
        if missing:
            raise ArmError("the baseline is incomplete, so no treatment run: no valid baseline "
                           "run for %s (rig run-arm %s baseline)" % (", ".join(missing), name))
        from rig import runner  # the run path; imported when needed
        try:
            tip = runner.branch_commit(repo, branch, env)
        except runner.RunError as exc:
            raise ArmError(str(exc))
        used = sorted(set(l.get("harness_commit") for ls in lines.values() for l in ls))
        if len(used) > 1:
            raise ArmError("treatment runs of %s used several commits (%s): the arm's harness "
                           "must not change part-way" % (name, ", ".join(map(str, used))))
        commit = used[0] if used else tip
        if commit != tip:
            print("rig run-arm: keeping the treatment commit %s pinned at the arm's start; "
                  "%s has moved on to %s" % (commit, branch, tip), file=out)
        # FREEZE.md pins the treatment harness (#45): the branch may gain
        # commits (FREEZE.md itself, notes), but not a harness change.
        from rig import collect
        try:
            harness = collect.harness_hash(repo, commit, env)
        except collect.CollectError as exc:
            raise ArmError(str(exc))
        if harness != freeze["treatment_harness_hash"]:
            raise ArmError("the treatment commit %s has harness hash %s, not the %s FREEZE.md "
                           "pinned (treatment_commit %s): the treatment harness must not change "
                           "after the freeze" % (commit, harness, freeze["treatment_harness_hash"],
                                                 freeze["treatment_commit"]))
    return {
        "experiment": name, "arm": arm, "branch": branch, "commit": commit,
        "baseline_commit": entry.get("baseline_commit"), "n": n,
        "prereg_n": prereg["cases"], "frozen_n": frozen, "runs_per_case": runs,
        "case_set_version": prereg["case_set_version"], "cases": cases,
        "schedule": schedule, "chains": chains,
        "done": {s: chains[s][-1] for s in schedule
                 if chains[s] and latest[chains[s][-1]].get("disposition") == VALID},
        "lines": {rid: latest[rid] for s in schedule for rid in chains[s]},
        # Baseline slots filled by an earlier experiment's run (#42): the
        # recorded ones plus ``reuse_new``, found now and not yet recorded.
        "reused": reused if arm == "baseline" else {},
        "reuse_new": found.hits, "reuse_misses": found.misses,
    }


def _locked(env):
    try:
        return reuse.locked_experiments(lock.read_ledger(env))
    except lock.LockError as exc:
        raise ArmError(str(exc))


def _bypassed(env):
    """Whether this arm's runs are made under the test-only self-test bypass."""
    from rig import runner  # the run path; imported when needed
    return runner.selftest_bypassed(dict(os.environ if env is None else env))


def _recorded_reuse(latest, name, schedule, locked, prereg, env):
    """``{Slot: entry}``: the baseline slots of the schedule that an earlier
    ``run-arm`` filled by reuse, each re-checked against the index."""
    try:
        record = reuse.read(name, env)
    except reuse.ReuseError as exc:
        raise ArmError(str(exc))
    out = {}
    for entry in record["slots"]:
        slot = Slot(entry.get("case_id"), entry.get("run_number"))
        if slot not in schedule:
            continue  # n only grows: a slot past it is not the arm's
        if slot in out:
            raise ArmError("baseline %s is reused twice in %s"
                           % (_label(slot), reuse.reuse_file(name, env)))
        problem = reuse.recheck(entry, latest, name, locked, prereg["case_set_version"],
                                _bypassed(env))
        if problem:
            raise ArmError("baseline %s: %s (recorded in %s); it needs a person"
                           % (_label(slot), problem, reuse.reuse_file(name, env)))
        out[slot] = entry
    return out


def _find_reuse(latest, name, open_slots, reused, locked, repo, commit, prereg, env):
    """New reuses for ``open_slots`` (baseline slots with no line of their own
    and no recorded reuse) and the misses (rig/reuse.py)."""
    cases = sorted(set(s.case_id for s in open_slots))
    bypassed = _bypassed(env)
    if not any(l.get("case_id") in cases and reuse.eligible(l, name, locked, bypassed) is None
               for l in latest.values()):
        return reuse.Found({}, [])  # no candidate: skip computing the key
    try:
        want = reuse.wanted(repo, commit, cases, prereg["case_set_version"], env)
    except reuse.ReuseError as exc:
        raise ArmError("cannot compute the reuse key: %s" % exc)
    found = reuse.find(latest, name, open_slots, want, locked,
                       taken=[e["run_id"] for e in reused.values()], bypassed=bypassed)
    return reuse.Found({Slot(*s): e for s, e in found.hits.items()}, found.misses)


def baseline_runs(name, repo=None, env=None):
    """``{(case_id, run_number): {"run_id", "source", "experiment"}}`` for
    every baseline slot of experiment ``name`` at its current n; ``source``
    is ``run`` (the arm's own valid run) or ``reused`` (an earlier
    experiment's run, #42). ArmError if a slot has no valid run. The same
    check the treatment makes; for the freeze reporter (#45) and anything
    else that needs the baseline's run IDs."""
    from rig import export
    try:
        repo = export.repo_root(repo, env)
    except export.ExportError as exc:
        raise ArmError(str(exc))
    prereg, freeze, _ = _design(name, repo, env)
    n = prereg["cases"] if freeze is None else freeze["cases"]
    runs = prereg["runs_per_case"]
    schedule = _schedule(_cases(prereg, n, env), runs)
    try:
        latest = index.latest(env)
    except index.IndexFileError as exc:
        raise ArmError(str(exc))
    reused = _recorded_reuse(latest, name, schedule, _locked(env), prereg, env)
    filled, missing = _baseline_filled(latest, name, schedule, runs, reused, env)
    if missing:
        raise ArmError("the baseline of %s is incomplete: no valid baseline run for %s"
                       % (name, ", ".join(missing)))
    return {tuple(s): v for s, v in filled.items()}


def treatment_runs(name, repo=None, env=None):
    """``{(case_id, run_number): run_id}``: the valid run that ends each
    treatment slot's chain (retired runs left out), at the frozen n.
    ArmError if there is no FREEZE lock or a slot has no valid run. For the
    reporters (#46, #47)."""
    from rig import export
    try:
        repo = export.repo_root(repo, env)
    except export.ExportError as exc:
        raise ArmError(str(exc))
    prereg, freeze, _ = _design(name, repo, env)
    if freeze is None:
        raise ArmError("experiment %s has no FREEZE lock (rig lock freeze %s)" % (name, name))
    runs = prereg["runs_per_case"]
    schedule = _schedule(_cases(prereg, freeze["cases"], env), runs)
    try:
        latest = index.latest(env)
    except index.IndexFileError as exc:
        raise ArmError(str(exc))
    chains = _chains_of_arm(latest, name, "treatment", schedule, runs, env)
    missing = [_label(s) for s in schedule if not chains[s] or chains[s][-1][1] != VALID]
    if missing:
        raise ArmError("the treatment arm of %s is incomplete: no valid treatment run for %s "
                       "(rig run-arm %s treatment)" % (name, ", ".join(missing), name))
    return {tuple(s): chains[s][-1][0] for s in schedule}


def _baseline_filled(latest, name, schedule, runs, reused, env=None):
    """``({Slot: {"run_id", "source", "experiment"}}, [label of each slot
    with no valid run])``: the baseline's own valid runs, and reused ones."""
    base = _chains_of_arm(latest, name, "baseline", schedule, runs, env)
    filled, missing = {}, []
    for s in schedule:
        if s in reused:
            filled[s] = {"run_id": reused[s]["run_id"], "source": "reused",
                         "experiment": reused[s]["experiment"]}
        elif base[s] and base[s][-1][1] == VALID:
            filled[s] = {"run_id": base[s][-1][0], "source": "run", "experiment": name}
        else:
            missing.append(_label(s))
    return filled, missing


def _chains_of_arm(latest, name, arm, schedule, runs, env=None):
    """``{Slot: [(run_id, disposition)]}``, each slot's chain, for ``arm``."""
    lines = _slot_lines(latest, name, arm, runs, retired_run_ids(name, arm, env))
    out = {}
    for s in schedule:
        chain = _chain(lines.get(s, []), "%s %s" % (arm, _label(s)))
        out[s] = [(rid, latest[rid].get("disposition")) for rid in chain]
    return out


# -- resetting a given-up slot -----------------------------------------------------

def _resets(name, env):
    """Every line of the experiment's ``slot-resets.jsonl``; ArmError if malformed."""
    path = paths.slot_resets_file(name, env)
    try:
        fh = open(str(path), encoding="utf-8")
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise ArmError("cannot read %s: %s" % (path, exc))
    with fh:
        fcntl.flock(fh, fcntl.LOCK_SH)
        text = fh.read()
    out = []
    for no, line in enumerate(text.split("\n"), 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            entry = None
        if (not isinstance(entry, dict) or entry.get("arm") not in ARMS
                or not isinstance(entry.get("retired_run_ids"), list)):
            raise ArmError("%s:%d is not a slot reset" % (path, no))
        out.append(entry)
    return out


def slot_resets(name, env=None):
    """Every slot reset of experiment ``name`` (``slot-resets.jsonl``), oldest
    first: ``{ts, experiment, arm, case_id, run_number, retired_run_ids,
    reason}``. For the final reporter (#47), which publishes the count per arm."""
    return list(_resets(name, env))


def retired_run_ids(name, arm, env=None):
    """Run IDs of ``arm``'s slots that a person reset (``--reset-slot``): they no
    longer belong to any slot's chain, so the slot starts a fresh chain."""
    return frozenset(rid for e in _resets(name, env) if e["arm"] == arm
                     for rid in e["retired_run_ids"])


def reset_slot(name, arm, case_id, run_number, reason, repo=None, env=None):
    """Give a slot that was given up (``rerun.MAX_ATTEMPTS`` discarded attempts) a
    fresh chain: its attempts are retired (kept on disk and in the index, left
    out of the slot) and the reset is appended to ``slot-resets.jsonl`` with the
    person's ``reason``. Only a given-up slot can be reset, so a valid run is
    never replaced; nothing runs here. Returns the entry; raises ArmError."""
    from rig import export, rerun
    if arm not in ARMS:
        raise ArmError("arm must be one of %s, got %r" % (", ".join(ARMS), arm))
    if not isinstance(name, str) or not lock.EXPERIMENT_RE.match(name):
        raise ArmError("experiment must be NNN-<slug>, got %r" % (name,))
    if not isinstance(reason, str) or not reason.strip():
        raise ArmError("a slot reset needs a reason (--reason)")
    try:
        run_number = int(run_number)
    except (TypeError, ValueError):
        raise ArmError("the run number must be an integer, got %r" % (run_number,))
    try:
        repo = export.repo_root(repo, env)
    except export.ExportError as exc:
        raise ArmError(str(exc))
    slot = Slot(case_id, run_number)
    with _arm_locked(name, "%s --reset-slot" % arm, env):
        p = plan(name, arm, repo, env, out=io.StringIO())
        if slot in p["chains"]:
            chain = p["chains"][slot]
            done = slot in p["done"]
        else:
            # A confirmation slot (#46): run numbers above runs_per_case, up to
            # rule.CONFIRM_RUNS more, of one of the arm's cases, once attempted.
            chain, done = [], False
            if (case_id in p["cases"] and p["runs_per_case"] < run_number
                    <= p["runs_per_case"] + rule.CONFIRM_RUNS):
                try:
                    latest = index.latest(env)
                except index.IndexFileError as exc:
                    raise ArmError(str(exc))
                chain = slot_chains(latest, name, arm, [slot], env)[slot]
                done = bool(chain) and latest[chain[-1]].get("disposition") == VALID
            if not chain:
                raise ArmError("%s is not a slot of the %s arm (cases %s, runs 1-%d) nor an "
                               "attempted confirmation slot"
                               % (_label(slot), arm, ", ".join(p["cases"]), p["runs_per_case"]))
        if done or len(chain) < rerun.MAX_ATTEMPTS:
            raise ArmError("%s %s was not given up (%d attempt(s)%s): only a slot with no valid "
                           "run after %d attempts can be reset"
                           % (arm, _label(slot), len(chain),
                              ", ending in a valid run" if done else "",
                              rerun.MAX_ATTEMPTS))
        entry = {"ts": _utc(), "experiment": name, "arm": arm, "case_id": case_id,
                 "run_number": run_number, "retired_run_ids": list(chain),
                 "reason": reason.strip()}
        path = paths.slot_resets_file(name, env)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(str(path), "a", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            fh.write(json.dumps(entry, sort_keys=True) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
    return entry


# -- the run list ------------------------------------------------------------------

def _record_reuse(p, env, out):
    """Log the plan's reuse hits and misses and record them (rig/reuse.py)
    before anything runs; ``p["reuse_log"]`` becomes the run list's
    ``reuse_misses``: the latest miss per candidate run not reused since."""
    try:
        record = reuse.read(p["experiment"], env)
    except reuse.ReuseError as exc:
        raise ArmError(str(exc))
    for miss in p["reuse_misses"]:
        print("rig run-arm: %s: %s" % (miss["case_id"], reuse.describe_miss(miss)), file=out)
    for s in sorted(p["reuse_new"]):
        print("rig run-arm: %s: %s" % (_label(s), reuse.describe_hit(p["reuse_new"][s])),
              file=out)
    hit_ids = set(e["run_id"] for e in p["reused"].values())
    misses = [m for m in reuse.merge_misses(record["misses"], p["reuse_misses"])
              if m.get("run_id") not in hit_ids]
    p["reuse_log"] = misses
    if p["reuse_new"] or misses != record["misses"]:
        record["slots"] = record["slots"] + [p["reuse_new"][s] for s in sorted(p["reuse_new"])]
        record["misses"] = misses
        reuse.write(p["experiment"], record, env)


def _reused_from(entry):
    """A reused slot's source, as the run list shows it."""
    return {"experiment": entry.get("experiment"), "arm": entry.get("arm"),
            "case_id": entry.get("case_id"), "run_number": entry.get("source_run_number"),
            "run_id": entry.get("run_id"), "key": entry.get("key"),
            "reused_at": entry.get("reused_at")}


def _attempt(a):
    return {"run_id": a.run_id, "disposition": a.disposition,
            "failed_checks": list(a.failed_checks), "replaces_run_id": a.replaces_run_id}


def _indexed_attempt(line, env):
    """An earlier attempt, as the run list shows it, from its index line (and
    its record's validity checks, if readable)."""
    from rig import validity
    failed = []
    try:
        record = json.loads(paths.run_record_file(paths.run_dir(line["run_id"], env))
                            .read_text(encoding="utf-8"))
        if isinstance(record, dict) and isinstance(record.get("validity"), dict):
            failed = validity.failed_checks(record["validity"])
    except (OSError, ValueError):
        pass
    return {"run_id": line["run_id"], "disposition": line.get("disposition"),
            "failed_checks": failed, "replaces_run_id": line.get("replaces_run_id")}


def _write_run_list(p, state, env):
    slots = []
    for s in p["schedule"]:
        st = state[s]
        source = st.get("source") or ("run" if st["run_id"] else None)
        slots.append({"case_id": s.case_id, "run_number": s.run_number, "round": s.run_number,
                      "status": st["status"], "run_id": st["run_id"], "source": source,
                      "reused_from": st.get("reused_from"),
                      "attempts": st["attempts"], "error": st["error"]})
    data = {
        "schema": RUN_LIST_SCHEMA, "experiment": p["experiment"], "arm": p["arm"],
        "branch": p["branch"], "commit": p["commit"], "baseline_commit": p["baseline_commit"],
        "n": p["n"], "prereg_n": p["prereg_n"], "frozen_n": p["frozen_n"],
        "runs_per_case": p["runs_per_case"], "case_set_version": p["case_set_version"],
        "cases": p["cases"], "max_parallel_runs": rule.MAX_PARALLEL_RUNS,
        "complete": all(state[s]["status"] == VALID for s in p["schedule"]),
        "updated_at": _utc(), "slots": slots, "reuse_misses": p.get("reuse_log", []),
    }
    path = paths.arm_run_list_file(p["experiment"], p["arm"], env)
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


# -- running -----------------------------------------------------------------------

ArmResult = collections.namedtuple("ArmResult", [
    "run_list",  # Path: the run list written
    "complete",  # bool: every slot has a valid run
    "problems",  # [str]: why the arm stopped or is incomplete
])


def run_arm(name, arm, repo=None, env=None, *, timeout=None, stall_seconds=None,
            stop=None, out=sys.stderr):
    """Run (or resume) ``arm`` of experiment ``name``. Returns an
    :class:`ArmResult`; raises :class:`ArmError` if it refused to start.
    ``stop`` (a ``threading.Event``): once set, no more slots start; the
    ones in flight finish (the CLI sets it on SIGINT or SIGTERM)."""
    from rig import export, rerun, runner  # the run path; imported when needed
    if arm not in ARMS:
        raise ArmError("arm must be one of %s, got %r" % (", ".join(ARMS), arm))
    if not isinstance(name, str) or not lock.EXPERIMENT_RE.match(name):
        raise ArmError("experiment must be NNN-<slug>, got %r" % (name,))
    try:
        repo = export.repo_root(repo, env)
    except export.ExportError as exc:
        raise ArmError(str(exc))
    run_kwargs = {"timeout": runner.RUN_TIMEOUT_SECONDS if timeout is None else timeout,
                  "stall_seconds": runner.STALL_SECONDS if stall_seconds is None else stall_seconds}

    with _arm_locked(name, arm, env):
        p = plan(name, arm, repo, env, out=out)
        state = {s: {"status": "pending", "run_id": None, "attempts": [], "error": None}
                 for s in p["schedule"]}
        for s, run_id in p["done"].items():  # filled by an earlier run-arm: skipped
            state[s].update(status=VALID, run_id=run_id,
                            attempts=[_indexed_attempt(p["lines"][rid], env)
                                      for rid in p["chains"][s]])
        if arm == "baseline":
            _record_reuse(p, env, out)
        else:
            # The added cases' stable-read list (#46), locked before any
            # treatment run, so it can't be chosen after seeing treatment data.
            from rig import stableread
            try:
                stableread.lock_added(name, p, repo, env)
            except stableread.StableReadError as exc:
                raise ArmError(str(exc))
        for s, entry in p["reused"].items():  # filled by an earlier experiment's run (#42)
            state[s].update(status=VALID, run_id=entry["run_id"], source="reused",
                            reused_from=_reused_from(entry))
        path = _write_run_list(p, state, env)
        problems = []

        def fill(slot):
            return rerun.run_slot(slot.case_id, None, repo=repo, env=env,
                                  prior=p["chains"][slot], commit=p["commit"], experiment=name,
                                  arm=arm, run_number=slot.run_number, **run_kwargs)

        def settle(slot, fut):
            st = state[slot]
            try:
                res = fut.result()
            except (runner.RunError, export.ExportError, rerun.RerunError) as exc:
                st.update(status="refused", error=str(exc),
                          attempts=[_attempt(a) for a in getattr(exc, "attempts", [])])
                problems.append("%s: refused: %s" % (_label(slot), exc))
                return False
            except Exception as exc:  # a crash in one slot: stop, keep the others' runs
                st.update(status="error", error="%s: %s" % (type(exc).__name__, exc),
                          attempts=[_attempt(a) for a in getattr(exc, "attempts", [])])
                problems.append("%s: %s: %s" % (_label(slot), type(exc).__name__, exc))
                return False
            st["attempts"] = [_attempt(a) for a in res.attempts]
            for n, a in enumerate(res.attempts, 1):
                if a.disposition != VALID:
                    print("rig run-arm: %s: attempt %d of %d discarded: %s %s: %s"
                          % (_label(slot), n, rerun.MAX_ATTEMPTS, a.run_id, a.disposition,
                             ", ".join(a.failed_checks)), file=out)
            for r in res.runs:
                for error in r.errors:
                    print("rig run-arm: %s: %s: collection failed: %s"
                          % (_label(slot), r.run_id, error), file=out)
            if res.exhausted:
                st["status"] = "exhausted"
                problems.append("%s: no valid run after %d attempts (%s); giving up on this slot"
                                % (_label(slot), rerun.MAX_ATTEMPTS,
                                   ", ".join(a.run_id for a in res.attempts)))
                return False
            st.update(status=VALID, run_id=res.valid.run_id)
            if res.runs:
                print("rig run-arm: %s: valid %s" % (_label(slot), res.valid.run_id), file=out)
            return True

        stopped = interrupted = False
        rounds = p["runs_per_case"]
        with concurrent.futures.ThreadPoolExecutor(rule.MAX_PARALLEL_RUNS) as pool:
            for k in range(1, rounds + 1):
                if stopped:
                    break
                pending = [s for s in p["schedule"] if s.run_number == k
                           and s not in p["done"] and s not in p["reused"]]
                in_flight = {}
                while pending or in_flight:
                    if stop is not None and stop.is_set() and not interrupted:
                        interrupted = stopped = True
                        problems.append("interrupted")
                        print("rig run-arm: interrupted; starting no more runs, waiting for "
                              "%d in flight" % len(in_flight), file=out)
                    while pending and not stopped and len(in_flight) < rule.MAX_PARALLEL_RUNS:
                        slot = pending.pop(0)
                        in_flight[pool.submit(fill, slot)] = slot
                    if not in_flight:
                        break
                    done, _ = concurrent.futures.wait(
                        in_flight, timeout=POLL_SECONDS,
                        return_when=concurrent.futures.FIRST_COMPLETED)
                    for fut in done:
                        if not settle(in_flight.pop(fut), fut):
                            stopped = True
                    if done:
                        _write_run_list(p, state, env)
        path = _write_run_list(p, state, env)
        complete = all(state[s]["status"] == VALID for s in p["schedule"])
        return ArmResult(path, complete, problems)


# -- CLI ---------------------------------------------------------------------------

def run(args):
    if args.reset_slot is not None or args.reason is not None:
        if args.reset_slot is None or args.reason is None or not args.reason.strip():
            print("rig run-arm: --reset-slot CASE RUN and a non-blank --reason go together",
                  file=sys.stderr)
            return 2
        try:
            entry = reset_slot(args.experiment, args.arm, args.reset_slot[0], args.reset_slot[1],
                               args.reason, repo=args.repo)
        except ArmError as exc:
            print("rig run-arm: refused: %s" % exc, file=sys.stderr)
            return 1
        print(json.dumps(entry, indent=2, sort_keys=True))
        return 0
    # A SIGINT or SIGTERM stops the arm gracefully: no new slot starts, the
    # runs in flight finish and are recorded (their claude is in its own
    # session, so a terminal's Ctrl-C does not reach it). Later ones do the
    # same: dying here would leave those claude processes running, spending
    # and never collected or indexed. Only SIGKILL stops the rig at once.
    stop = threading.Event()
    previous = {}

    def handler(signum, frame):
        if stop.is_set():  # os.write: print here could re-enter a print in progress
            with contextlib.suppress(OSError):
                os.write(2, b"rig run-arm: still waiting for the runs in flight to finish\n")
        stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        previous[sig] = signal.signal(sig, handler)
    try:
        res = run_arm(args.experiment, args.arm, repo=args.repo, timeout=args.timeout,
                      stall_seconds=args.stall_seconds, stop=stop)
    except ArmError as exc:
        print("rig run-arm: refused: %s" % exc, file=sys.stderr)
        return 1
    finally:
        for sig, old in previous.items():
            signal.signal(sig, old)
    for problem in res.problems:
        print("rig run-arm: %s" % problem, file=sys.stderr)
    print(res.run_list)
    if not res.complete:
        print("rig run-arm: the %s arm of %s is incomplete; run it again to resume"
              % (args.arm, args.experiment), file=sys.stderr)
        return 1
    return 0
