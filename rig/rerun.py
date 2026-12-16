"""Automatic re-run of discarded runs (#30; #20 story 16).

A **slot** is one place in a schedule that needs a valid run: one case, one
arm, one run number. :func:`run_slot` fills it with ``runner.run``: a run the
validity classifier (rig/validity.py, #29) discards, ``unclean`` or
``infra_failed``, is re-run, up to :data:`MAX_ATTEMPTS` attempts in all; then
the slot is given up and reported (``exhausted``), never looped on.

- **Only discarded runs are re-run.** ``valid`` ends the slot, flags and all
  (``max_turns``, ``no_verdict``, ``addition_error``: story 17, scored as
  they stand). A run whose disposition is ``null`` (the classifier itself
  failed, or the rig died before classifying) is not valid either: it is
  discarded and re-run like the others.
- **Audit trail.** A discarded run's directory, ``record.json`` and index
  lines are left exactly as they are. Its replacement's ``record.json`` and
  index lines carry ``replaces_run_id`` (the previous attempt in the slot:
  attempts chain, 3 replaces 2 replaces 1) and ``replaces_reason``, copied
  from the discarded run: ``{"disposition", "failed_checks"}``.
- **Refusals stop the slot.** A ``runner.RunError`` or
  ``export.ExportError`` (a lock, the Claude Code version, the export
  root...) is raised as is: nothing ran, and running again would not help.
  The one ``RunError`` raised after a run directory exists (``claude`` could
  not start) is raised too; that run is on disk, classified, and counts as an
  attempt if the slot is resumed with it in ``prior``.
- **Resuming** (#41). ``prior`` lists the slot's earlier attempts, oldest
  first, by run ID. They count towards :data:`MAX_ATTEMPTS` and the next
  attempt replaces the last of them; a valid last one fills the slot without
  running anything. Each must be in ``runs/index.jsonl`` (its last line gives
  the disposition) and of the same slot (case, branch, ``commit`` if given,
  experiment, arm, run number), and together they must be the slot's whole
  chain: the first replaces nothing, each later one the one before. Finding them (in the
  arm's run list, or the index) is the caller's job: the index alone does
  not say which slot a plain ``rig run`` belonged to.

Not a RUNNER_FILES module: it decides whether to run again, not how a run
executes, and the run path (rig/runner.py) does not import it.
"""

import collections
import json

from rig import index, paths, runner, validity

MAX_ATTEMPTS = 3
VALID = "valid"

Attempt = collections.namedtuple("Attempt", [
    "run_id",           # str
    "run_dir",          # Path: $MUNGER_PRIVATE/runs/<run_id>
    "disposition",      # "valid", "unclean", "infra_failed" or None (unclassified)
    "failed_checks",    # [str]: the validity checks that failed
    "replaces_run_id",  # str or None
])

SlotResult = collections.namedtuple("SlotResult", [
    "valid",      # Attempt: the slot's valid run, or None if exhausted
    "attempts",   # [Attempt]: every attempt, prior ones included, oldest first
    "exhausted",  # bool: MAX_ATTEMPTS attempts and none valid
    "runs",       # [runner.RunResult]: the runs this call made, oldest first
])


class RerunError(Exception):
    """A ``prior`` attempt is unknown or of another slot, or ``prior`` is not
    the slot's whole chain of attempts, oldest first."""


def reason(attempt):
    """Why ``attempt`` was discarded, as its replacement records it."""
    return {"disposition": attempt.disposition, "failed_checks": list(attempt.failed_checks)}


def _prior_attempt(run_id, slot, latest, env):
    line = latest.get(run_id)
    if line is None:
        raise RerunError("prior run %s is not in %s" % (run_id, paths.runs_index(env)))
    for field, want in slot.items():
        if line.get(field) != want:
            raise RerunError("prior run %s is of another slot: its %s is %r, not %r"
                             % (run_id, field, line.get(field), want))
    run_dir = paths.run_dir(run_id, env)
    failed = []
    try:
        record = json.loads(paths.run_record_file(run_dir).read_text(encoding="utf-8"))
        if isinstance(record, dict) and isinstance(record.get("validity"), dict):
            failed = validity.failed_checks(record["validity"])
    except (OSError, ValueError):
        pass  # the index line still gives the disposition
    return Attempt(run_id, run_dir, line.get("disposition"), failed, line.get("replaces_run_id"))


def run_slot(case_id, branch=None, repo=None, env=None, *, prior=(), **run_kwargs):
    """Fill one slot with a valid run of ``case_id``, re-running discarded
    runs up to :data:`MAX_ATTEMPTS` attempts in all (``prior`` ones
    included). ``branch``, ``repo``, ``env`` and ``run_kwargs`` (``commit``,
    ``timeout``, ``experiment``, ``arm``, ``run_number``, ``stall_seconds``)
    go to every ``runner.run`` call unchanged. Returns a :class:`SlotResult`;
    raises :class:`RerunError` for a bad ``prior`` (before running anything)
    and lets ``runner.RunError`` and ``export.ExportError`` through.

    Whatever an attempt raises (a refusal, ``KeyboardInterrupt``, ...)
    propagates as is, with ``attempts`` set on it: the slot's
    :class:`Attempt` list so far, ``prior`` ones included, oldest first
    (``[]`` if none). A ``RunError`` for a ``claude`` that could not start
    names its own run directory; that run is not in the list."""
    attempts = []
    if prior:
        latest = index.latest(env)
        # The slot, as each of its attempts records it.
        slot = {"case_id": case_id, "branch": branch}
        for field in ("experiment", "arm", "run_number"):
            slot[field] = run_kwargs.get(field)
        if run_kwargs.get("commit") is not None:
            slot["harness_commit"] = run_kwargs["commit"]
        attempts = [_prior_attempt(rid, slot, latest, env) for rid in prior]
        # The slot's whole chain, oldest first (the first replaces nothing,
        # each later one the one before): else the next attempt would replace
        # the wrong run, or earlier attempts would not count towards
        # MAX_ATTEMPTS.
        for i, attempt in enumerate(attempts):
            want = attempts[i - 1].run_id if i else None
            if attempt.replaces_run_id != want:
                raise RerunError("prior run %s replaces %s, not %s: give the slot's attempts "
                                 "in full, oldest first" % (attempt.run_id,
                                                           attempt.replaces_run_id, want))
            if attempt.disposition == VALID and i < len(attempts) - 1:
                raise RerunError("prior run %s is valid, yet replaced" % attempt.run_id)
    if attempts and attempts[-1].disposition == VALID:
        return SlotResult(attempts[-1], attempts, False, [])
    runs = []
    try:
        while len(attempts) < MAX_ATTEMPTS:
            replaces = {}
            if attempts:
                replaces = {"replaces_run_id": attempts[-1].run_id,
                            "replaces_reason": reason(attempts[-1])}
            res = runner.run(case_id, branch, repo=repo, env=env, **dict(run_kwargs, **replaces))
            runs.append(res)
            attempt = Attempt(res.run_id, res.run_dir, res.disposition, list(res.failed_checks),
                              replaces.get("replaces_run_id"))
            attempts.append(attempt)
            if attempt.disposition == VALID:
                return SlotResult(attempt, attempts, False, runs)
    except BaseException as exc:
        # Part-way through the slot (a refusal, an interrupt, a crash): the
        # caller still learns the attempts made so far, to record or resume.
        try:
            exc.attempts = list(attempts)
        except Exception:  # an exception type that takes no attributes
            pass
        raise
    return SlotResult(None, attempts, True, runs)
