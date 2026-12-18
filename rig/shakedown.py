"""``rig shakedown <case>`` (#36; #20 stories 65, 68).

Runs a candidate case :data:`RUNS` (3) times on plain ``main`` on the real
run line and says whether it leaves room for a lift: ``ADMIT`` if the key's
hiding report (``keys.load_key``, #22) was skipped in at least one run with a
verdict, else ``REJECT``. A run without a verdict (``missing`` or ``invalid``
answer) doesn't count, whatever it read: in #52's smoke run two runs were
denied their first Bash call, read nothing, gave no verdict, and alone made
the case ``ADMIT``.

- **Plain main.** The harness is ``refs/heads/main``'s commit in the public
  repo (``--repo``, default the current one), resolved once, so all three runs
  use the same harness whatever is checked out. Each run is recorded with
  experiment ``shakedown`` (``lock.SHAKEDOWN``), no arm and run number 1-3;
  the lock gate lets that label through only for a commit on the pushed
  ``main`` (``origin/main``, rig/lock.py), so no shakedown record carries an
  addition's harness. A local ``main`` ahead of ``origin/main`` is refused
  before anything runs.
- **The key must match the case.** ``keys.check_key`` must pass before
  anything runs (a key written against an older render would score its
  sensors as unread: a false ``ADMIT``); each valid run's ``case_tree``
  must be the key's, and the key must not change during the shakedown,
  else ``INCONCLUSIVE``. Key problems are counted, never quoted (they can
  hold sensors).
- **Re-runs.** Each run number is a slot filled by ``rerun.run_slot`` (#30):
  an ``unclean`` or ``infra_failed`` run is discarded and run again, at most 3
  attempts per slot. Discarded attempts are named on stderr; only valid runs
  are scored (flagged ones included: ``no_verdict``, ``max_turns``,
  ``addition_error`` are scored as they stand, as everywhere).
- **Scores.** ``score.score_run`` (#31) on each valid run: which reports'
  sensors reached a tool result, and the ``answer.md`` verdict (#32).
- **The rig's run lock** (rig/runlock.py, ``paths.runs_lock_file``) is held
  for the runs: a shakedown is refused at once while ``rig run-arm`` or
  another shakedown runs, so together they never go past
  ``rule.MAX_PARALLEL_RUNS``.
- **Fewer than 3 valid runs** (a slot gave up after 3 attempts, or a refusal
  part-way: a lock, the Claude Code version, the self-test gate...): the
  remaining slots are not run (a case that can't get a valid run would only
  burn more), the valid runs so far are shown, and the decision is
  ``INCONCLUSIVE``, never ``ADMIT``/``REJECT``, even if a run already skipped
  the hiding report: story 65 asks about 3 runs. Exit 1. A new ``rig
  shakedown`` starts again from run 1 (no resume; the earlier runs stay on
  disk and in the index under experiment ``shakedown``).

Output (stdout): a header naming the case and the harness commit; one line
per valid run (run number, run ID, verdict and whether it is defensible,
reports read, validity flags); the per-report table (read count out of the
valid runs, by report file, in key order, the hiding report marked); then the
decision line, starting ``ADMIT``, ``REJECT`` or ``INCONCLUSIVE``. Report
file names only, never sensors or report text.

Exit codes: 0 for ``ADMIT`` or ``REJECT`` (the shakedown ran; the decision is
the output), 1 for ``INCONCLUSIVE``, a refusal before anything ran (no key,
no ``main``) or a run that could not be scored, 2 for a usage error.

Addition-agnostic: nothing here knows what a harness addition does. Not a
RUNNER_FILES module: the run path never imports it.
"""

import collections
import json
import sys

from rig import experiment, export, keys, lock, paths, rerun, runlock, runner, score

RUNS = 3

ScoredRun = collections.namedtuple("ScoredRun", [
    "run_number",  # int, 1-based
    "attempt",     # rerun.Attempt: the slot's valid run
    "score",       # score.score_run's dict
    "flags",       # [str]: record.json's validity flags
])

ShakedownResult = collections.namedtuple("ShakedownResult", [
    "case_id",
    "commit",      # main's commit, the harness of every run
    "key",         # the loaded answer key
    "runs",        # [ScoredRun]: the valid runs, by run number
    "attempts",    # [rerun.Attempt]: every attempt, every slot, oldest first
    "decision",    # "ADMIT", "REJECT" or "INCONCLUSIVE"
    "problem",     # why INCONCLUSIVE (a message), else None
])


class ShakedownError(Exception):
    """A refusal before anything ran: no key, no ``main``, a bad repo."""


def _record(run_dir):
    try:
        record = json.loads(paths.run_record_file(run_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def _flags(record):
    try:
        flags = record["validity"]["flags"]
    except (KeyError, TypeError):
        return []
    return [f for f in flags if isinstance(f, str)] if isinstance(flags, list) else []


def _key_problem(case_id, what, count):
    # Never the violations themselves: they can quote sensors and secret strings.
    return ("the answer key for %s %s (%d problem%s); python3 -m rig key check %s lists them"
            % (case_id, what, count, "" if count == 1 else "s", case_id))


def _has_verdict(s):
    # verdict_hit is None exactly when the verdict is missing or invalid (#32).
    return s.score["verdict_hit"] is not None


def _skipped(key, s):
    return key["hiding_report"] in s.score["reports_unread"]


def decide(key, scored, complete=True):
    """``ADMIT`` if the hiding report is unread in at least one scored run
    with a verdict, else ``REJECT``; ``INCONCLUSIVE`` unless ``complete``
    (:data:`RUNS` valid runs)."""
    if not complete or len(scored) != RUNS:
        return "INCONCLUSIVE"
    return ("ADMIT" if any(_has_verdict(s) and _skipped(key, s) for s in scored)
            else "REJECT")


def shakedown(case_id, repo=None, env=None, timeout=runner.RUN_TIMEOUT_SECONDS,
              stall_seconds=runner.STALL_SECONDS, on_attempt=None):
    """Run the shakedown; returns a :class:`ShakedownResult`.

    Raises :class:`ShakedownError` before anything runs (the key doesn't
    load or doesn't match the case, the repo has no ``main``, ``main`` is
    not pushed, another ``rig shakedown`` or ``rig run-arm`` holds the rig's
    run lock, rig/runlock.py). A refusal part-way, or a slot that gives
    up, ends it ``INCONCLUSIVE`` with ``problem`` set. A ``score.ScoreError``
    on a valid run propagates. ``on_attempt(n, attempt)`` is called for every
    discarded attempt, as it becomes known."""
    try:
        key = keys.load_key(case_id, env)
    except keys.AnswerKeyError as exc:
        if exc.violations:
            raise ShakedownError(_key_problem(case_id, "does not load", len(exc.violations)))
        raise ShakedownError("the answer key does not load: %s" % exc)
    # A key that does not match the case (written against an older render,
    # say) would score its sensors as unread: a false ADMIT.
    violations = keys.check_key(case_id, env)
    if violations:
        raise ShakedownError(_key_problem(case_id, "does not match the case at %s"
                                          % paths.CASES_REF, len(violations)))
    try:
        repo = export.repo_root(env=env) if repo is None else export.repo_root(repo, env)
        commit = runner.branch_commit(repo, experiment.BASELINE_BRANCH, env)
        # The run gate's own check (pushed main), before anything runs.
        lock.run_lock_hashes(lock.SHAKEDOWN, None, repo, env, commit=commit)
    except (runner.RunError, export.ExportError, lock.LockError) as exc:
        raise ShakedownError(str(exc))

    try:
        with runlock.held("rig shakedown %s" % case_id, env):
            return _shake(case_id, key, repo, commit, env, timeout, stall_seconds, on_attempt)
    except runlock.RunLockError as exc:
        raise ShakedownError(str(exc))


def _shake(case_id, key, repo, commit, env, timeout, stall_seconds, on_attempt):
    """The runs, under the rig's run lock."""
    scored, attempts, problem = [], [], None
    for n in range(1, RUNS + 1):
        try:
            slot = rerun.run_slot(case_id, None, repo=repo, env=env, commit=commit,
                                  experiment=lock.SHAKEDOWN, run_number=n, timeout=timeout,
                                  stall_seconds=stall_seconds)
        except (runner.RunError, export.ExportError) as exc:
            part = list(getattr(exc, "attempts", []))
            attempts.extend(part)
            _discarded(n, part, on_attempt)
            problem = "run %d refused: %s" % (n, exc)
            break
        attempts.extend(slot.attempts)
        _discarded(n, slot.attempts, on_attempt)
        if slot.exhausted:
            problem = ("run %d: no valid run after %d attempts (%s)"
                       % (n, rerun.MAX_ATTEMPTS, ", ".join(a.run_id for a in slot.attempts)))
            break
        valid = slot.valid
        record = _record(valid.run_dir)
        if record.get("case_tree") != key["case_tree"]:
            problem = ("run %d (%s) is of another version of the case: its case_tree is %s, "
                       "the key's %s" % (n, valid.run_id, record.get("case_tree"),
                                         key["case_tree"]))
            break
        result = score.score_run(valid.run_dir, case_id, env)
        try:
            same_key = keys.load_key(case_id, env) == key
        except keys.AnswerKeyError:
            same_key = False
        if not same_key:
            problem = "run %d (%s): the answer key changed during the shakedown" % (n, valid.run_id)
            break
        scored.append(ScoredRun(n, valid, result, _flags(record)))
    decision = decide(key, scored, complete=problem is None)
    return ShakedownResult(case_id, commit, key, scored, attempts, decision, problem)


def _discarded(n, attempts, on_attempt):
    if on_attempt is None:
        return
    for attempt in attempts:
        if attempt.disposition != rerun.VALID:
            on_attempt(n, attempt)


# -- output ------------------------------------------------------------------------

def format_result(res):
    """The stdout lines for a :class:`ShakedownResult`."""
    key = res.key
    defensible = key["defensible_verdicts"]
    lines = ["shakedown %s at %s %s (experiment %s): %d of %d runs valid"
             % (res.case_id, experiment.BASELINE_BRANCH, res.commit[:12], lock.SHAKEDOWN,
                len(res.runs), RUNS), ""]
    lines.append("run  %-28s %-9s %-15s %-6s %s" % ("run_id", "verdict", "", "read", "flags"))
    for s in res.runs:
        v = s.score["verdict"]
        hit = s.score["verdict_hit"]
        judged = "" if hit is None else ("defensible" if hit else "not defensible")
        lines.append("%-4d %-28s %-9s %-15s %-6s %s"
                     % (s.run_number, s.attempt.run_id, v, judged,
                        "%d/%d" % (s.score["read"], s.score["total"]),
                        ", ".join(s.flags) or "-"))
    lines.append("")
    n = len(res.runs)
    width = max([len("report")] + [len(r["file"]) for r in key["reports"]])
    lines.append("%-*s  read" % (width, "report"))
    for report in key["reports"]:
        f = report["file"]
        read = sum(1 for s in res.runs if f in s.score["reports_read"])
        mark = "  <- hiding report" if f == key["hiding_report"] else ""
        lines.append("%-*s  %d/%d%s" % (width, f, read, n, mark))
    lines.append("")
    skipped = sum(1 for s in res.runs if _skipped(key, s))
    with_verdict = [s for s in res.runs if _has_verdict(s)]
    without = n - len(with_verdict)
    counted = ("%d of %d runs with a verdict" %
               (sum(1 for s in with_verdict if _skipped(key, s)), len(with_verdict)))
    if without:
        counted += ("; %d run without a verdict doesn't count" if without == 1
                    else "; %d runs without a verdict don't count") % without
    if res.decision == "INCONCLUSIVE":
        lines.append("INCONCLUSIVE: %d of %d runs valid, and a decision needs all %d (hiding "
                     "report %s skipped in %d of %d valid runs). %s. Run rig shakedown again."
                     % (n, RUNS, RUNS, key["hiding_report"], skipped, n, res.problem))
    elif res.decision == "ADMIT":
        lines.append("ADMIT: hiding report %s skipped in %s" % (key["hiding_report"], counted))
    else:
        lines.append("REJECT: hiding report %s skipped in %s" % (key["hiding_report"], counted))
    return lines


# -- rig shakedown -------------------------------------------------------------------

def run(args):
    """``rig shakedown`` (options parsed in rig/cli.py): print, return the exit code."""
    def discarded(n, attempt):
        print("rig shakedown: run %d: attempt discarded: %s %s: %s"
              % (n, attempt.run_dir, attempt.disposition, ", ".join(attempt.failed_checks)),
              file=sys.stderr)

    timeout = runner.RUN_TIMEOUT_SECONDS if args.timeout is None else args.timeout
    stall = runner.STALL_SECONDS if args.stall_seconds is None else args.stall_seconds
    try:
        res = shakedown(args.case, repo=args.repo, timeout=timeout, stall_seconds=stall,
                        on_attempt=discarded)
    except ShakedownError as exc:
        print("rig shakedown: refused: %s" % exc, file=sys.stderr)
        return 1
    except score.ScoreError as exc:
        print("rig shakedown: cannot score a run: %s" % exc, file=sys.stderr)
        return 1
    if res.problem:
        print("rig shakedown: %s" % res.problem, file=sys.stderr)
    for line in format_result(res):
        print(line)
    return 0 if res.decision in ("ADMIT", "REJECT") else 1
