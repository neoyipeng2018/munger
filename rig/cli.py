"""``python3 -m rig <subcommand>``: the rig's single CLI entry point.

Each subcommand is registered here. A subcommand whose ticket has not landed
is a stub: it accepts any arguments, prints ``rig <name>: not implemented``
to stderr and exits with ``EXIT_NOT_IMPLEMENTED``. A ticket that implements
one replaces its stub entry with a real ``configure``/``run`` pair.

Exit codes: 0 success, 1 failure reported by a command, 2 usage error
(argparse), 3 not implemented.
"""

import argparse
import json
import sys

from rig import cases, caseset, check, experiment, keys, leak, paths, score, version

EXIT_NOT_IMPLEMENTED = 3

# (name, one-line help, ticket that implements it)
# Implemented: render, set-version (#23, rig/cases.py, rig/caseset.py); init (#39, rig/experiment.py);
# check (#24, rig/check.py); key (#22, rig/keys.py); export (#25, rig/export.py);
# score (#31, rig/score.py); run (#26, rig/runner.py); lock (#40, rig/lock.py);
# selftest (#34, rig/selftest.py); leak-check (#44, rig/leak.py);
# shakedown (#36, rig/shakedown.py); run-arm (#41, rig/arm.py); grade (#99, rig/grade.py).
STUBS = ()


def not_implemented(name, ticket):
    def run(args):
        print("rig %s: not implemented (%s)" % (name, ticket), file=sys.stderr)
        return EXIT_NOT_IMPLEMENTED
    run.is_stub = True
    return run


def cmd_paths(args):
    """Print the resolved roots as JSON (keys are the env var names)."""
    print(json.dumps(paths.roots(), indent=2, sort_keys=True))
    return 0


def cmd_render(args):
    """Render cases/<case>/TASK.md, or with --check compare it with a fresh render."""
    try:
        if args.check:
            problems = cases.check(args.case)
            for problem in problems:
                print("rig render --check: %s" % problem.rstrip("\n"), file=sys.stderr)
            if problems:
                return 1
            print("%s: TASK.md matches a fresh render" % args.case)
            return 0
        print(cases.render(args.case))
    except cases.CaseError as exc:
        print("rig render: %s" % exc, file=sys.stderr)
        return 1
    return 0


def cmd_set_version(args):
    """Print the case-set version (sha256 over the IDs in cases/SET and their trees)."""
    try:
        print(caseset.set_version())
    except caseset.CaseError as exc:
        print("rig set-version: %s" % exc, file=sys.stderr)
        return 1
    return 0


def cmd_key_check(args):
    """Validate keys/<case>.yaml against the case at MUNGER_CASES_REF; list every violation."""
    violations = keys.check_key(args.case)
    for violation in violations:
        print("rig key check: %s: %s" % (args.case, violation), file=sys.stderr)
    if violations:
        return 1
    print("%s: answer key OK" % args.case)
    return 0


def cmd_export(args):
    """Build a per-run export (rig/export.py) and print its path."""
    # Imported here, not at the top: rig/export.py is a RUNNER_FILES module, and
    # `rig runner-version` must still run (and name it) when it is missing.
    from rig import export
    try:
        result = export.export(args.case, args.sha, repo=args.repo)
    except export.ExportError as exc:
        print("rig export: refused: %s" % exc, file=sys.stderr)
        return 1
    print(result.path)
    return 0


def _positive_seconds(value):
    try:
        n = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a number of seconds: %r" % value)
    if not n > 0:
        raise argparse.ArgumentTypeError("must be positive: %r" % value)
    return n


def cmd_run(args):
    """Export a case with a branch's harness and run claude on the run line (rig/runner.py)."""
    # Imported here for the same reason as rig/export.py in cmd_export.
    from rig import export, rerun, runner
    timeout = runner.RUN_TIMEOUT_SECONDS if args.timeout is None else args.timeout
    stall = runner.STALL_SECONDS if args.stall_seconds is None else args.stall_seconds
    kwargs = dict(repo=args.repo, timeout=timeout, commit=args.commit, stall_seconds=stall)
    try:
        if not args.rerun:
            res = runner.run(args.case, args.branch, **kwargs)
        else:
            slot = rerun.run_slot(args.case, args.branch, **kwargs)
    except (runner.RunError, export.ExportError) as exc:
        # A slot refused part-way: its attempts so far first (rig/rerun.py).
        _report_discarded(getattr(exc, "attempts", []))
        print("rig run: refused: %s" % exc, file=sys.stderr)
        return 1
    if not args.rerun:
        print(res.run_dir)
        return 1 if _report_run(res, timeout, stall) else 0
    _report_discarded(slot.attempts)
    if slot.exhausted:
        print("rig run: %s: no valid run after %d attempts; giving up on this slot (%s)"
              % (args.case, rerun.MAX_ATTEMPTS, ", ".join(a.run_id for a in slot.attempts)),
              file=sys.stderr)
        return 1
    print(slot.valid.run_dir)
    if slot.valid.replaces_run_id:
        print("rig run: %s replaces %s" % (slot.valid.run_id, slot.valid.replaces_run_id),
              file=sys.stderr)
    return 1 if _report_run(slot.runs[-1], timeout, stall) else 0


def _report_discarded(attempts):
    """Name each discarded attempt of a slot (rig/rerun.py) on stderr."""
    from rig import rerun
    for n, attempt in enumerate(attempts, 1):
        if attempt.disposition != rerun.VALID:
            print("rig run: attempt %d of %d discarded: %s %s: %s"
                  % (n, rerun.MAX_ATTEMPTS, attempt.run_dir, attempt.disposition,
                     ", ".join(attempt.failed_checks)), file=sys.stderr)


def _report_run(res, timeout, stall):
    """Print why ``res`` failed (collection, timeout, stall, exit code, an
    invalid disposition) on stderr; returns True if ``rig run`` must exit 1."""
    failed = False
    for error in res.errors:
        print("rig run: collection failed: %s" % error, file=sys.stderr)
        failed = True
    if res.timed_out:
        print("rig run: claude timed out after %gs and was killed" % timeout, file=sys.stderr)
        failed = True
    elif res.stalled:
        print("rig run: claude stalled (no stream event for %gs) and was killed" % stall,
              file=sys.stderr)
        failed = True
    elif res.exit_code != 0:
        print("rig run: claude exited with %s" % res.exit_code, file=sys.stderr)
        failed = True
    if res.disposition not in (None, "valid"):
        # Reported, not an exit status: the run itself completed and is recorded.
        print("rig run: disposition %s: %s" % (res.disposition, ", ".join(res.failed_checks)),
              file=sys.stderr)
    return failed


def cmd_selftest(args):
    """Run the probe kit (rig/selftest.py); exit 0 only if every item passed."""
    # Imported here for the same reason as rig/export.py in cmd_export.
    from rig import selftest
    if args.timeout is None:
        args.timeout = selftest.RUN_TIMEOUT_SECONDS
    if args.seed_timeout is None:
        args.seed_timeout = selftest.SEED_TIMEOUT_SECONDS
    return selftest.run(args)


def _configure_shakedown(parser):
    # rig/shakedown.py imports the run path (RUNNER_FILES modules): imported
    # when needed, as in cmd_export. Its options mirror rig run's.
    parser.add_argument("case", help="case ID (cases/<case>/ in the case repo, keys/<case>.yaml)")
    parser.add_argument("--repo", default=None,
                        help="the public repo whose main is the harness (default: the git repo "
                             "of the current folder)")
    parser.add_argument("--timeout", type=_positive_seconds, default=None,
                        help="kill a run's claude after this many seconds (default: "
                             "rig/runner.py's RUN_TIMEOUT_SECONDS, an hour)")
    parser.add_argument("--stall-seconds", type=_positive_seconds, default=None,
                        help="kill a run's claude once no stream event has arrived for this "
                             "many seconds (default: rig/runner.py's STALL_MINUTES, 10 minutes)")


def cmd_shakedown(args):
    """3 plain-main runs of a candidate case, then ADMIT/REJECT (rig/shakedown.py)."""
    from rig import shakedown
    return shakedown.run(args)


def _configure_lock(parser):
    # rig/lock.py is a RUNNER_FILES module: imported when needed, as in cmd_export.
    parser.add_argument("kind", choices=("freeze", "prereg"), help="which file to lock")
    parser.add_argument("experiment", help="the experiment, NNN-<slug>")
    parser.add_argument("--repo", default=None,
                        help="the public repo (default: the git repo of the current folder)")


def cmd_lock(args):
    """Lock experiments/<exp>/PREREG.md or FREEZE.md into the ledger (rig/lock.py)."""
    from rig import lock
    return lock.run(args)


def _configure_run_arm(parser):
    # rig/arm.py imports RUNNER_FILES modules: imported when needed, as in cmd_export.
    parser.add_argument("experiment", help="the experiment, NNN-<slug>")
    parser.add_argument("arm", choices=("baseline", "treatment"),
                        help="which arm to run (or resume)")
    parser.add_argument("--repo", default=None,
                        help="the public repo (default: the git repo of the current folder)")
    parser.add_argument("--timeout", type=_positive_seconds, default=None,
                        help="each run's timeout in seconds (default: rig/runner.py's "
                             "RUN_TIMEOUT_SECONDS, an hour)")
    parser.add_argument("--stall-seconds", type=_positive_seconds, default=None,
                        help="kill a run once no stream event has arrived for this many "
                             "seconds (default: rig/runner.py's STALL_MINUTES, 10 minutes)")
    parser.add_argument("--reset-slot", nargs=2, metavar=("CASE", "RUN"), default=None,
                        help="instead of running: give a slot that was given up (no valid run "
                             "after 3 attempts) a fresh chain of attempts, recorded with "
                             "--reason; the next run-arm fills it")
    parser.add_argument("--reason", default=None,
                        help="why the slot is reset (required with --reset-slot)")


def cmd_run_arm(args):
    """Run (or resume) an experiment arm as pre-registered (rig/arm.py)."""
    from rig import arm
    return arm.run(args)


def _configure_grade(parser):
    # rig/grade.py imports rig/runline.py (a RUNNER_FILES module): imported when
    # needed, as in cmd_export; so its options are declared here.
    parser.add_argument("run_dir", help="run directory holding answer.md and record.json")
    parser.add_argument("--max-figures", type=_positive_int, default=None, metavar="N",
                        help="grade only the first N figures, in answer order")
    parser.add_argument("--jobs", type=_positive_int, default=4, metavar="N",
                        help="grader calls in parallel (default 4)")


def _positive_int(value):
    try:
        n = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a whole number: %r" % value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1: %r" % value)
    return n


def cmd_grade(args):
    """Grade a run's derived figures into <run_dir>/figures.json (rig/grade.py)."""
    from rig import grade
    return grade.run(args)


def cmd_runner_version(args):
    print(version.runner_version())
    return 0


def build_parser():
    parser = argparse.ArgumentParser(prog="python3 -m rig", description="munger experiment rig")
    sub = parser.add_subparsers(dest="command", metavar="<subcommand>")
    sub.required = True
    for name, help_text, ticket in STUBS:
        p = sub.add_parser(name, help="%s [not implemented: %s]" % (help_text, ticket))
        p.add_argument("args", nargs=argparse.REMAINDER, help=argparse.SUPPRESS)
        p.set_defaults(func=not_implemented(name, ticket))
    p = sub.add_parser("render", help="render a case's TASK.md from case.yaml and the template")
    p.add_argument("case", help="case ID (cases/<case>/)")
    p.add_argument("--check", action="store_true",
                   help="write nothing; exit 1 if TASK.md (at MUNGER_CASES_REF or in the "
                        "working copy) differs from a fresh render")
    p.set_defaults(func=cmd_render)
    p = sub.add_parser("check", help="run the case check script on a case (every rule of story 64)")
    check.configure(p)
    p.set_defaults(func=check.run)
    p = sub.add_parser("set-version", help="print the case-set version for cases/SET at MUNGER_CASES_REF")
    p.set_defaults(func=cmd_set_version)
    p = sub.add_parser("key", help="validate answer keys (key check <case>)")
    key_sub = p.add_subparsers(dest="key_command", metavar="<action>")
    key_sub.required = True
    k = key_sub.add_parser("check", help="validate keys/<case>.yaml against the case at MUNGER_CASES_REF; "
                                         "exit 1 with the list of violations")
    k.add_argument("case", help="case ID (keys/<case>.yaml, cases/<case>/)")
    k.set_defaults(func=cmd_key_check)
    p = sub.add_parser("export", help="build a per-run export of a case with the harness of a "
                                      "commit; print its path")
    p.add_argument("case", help="case ID (cases/<case>/ in the case repo)")
    p.add_argument("--sha", required=True,
                   help="commit of the public repo whose .claude/, CLAUDE.md and AGENTS.md are exported")
    p.add_argument("--repo", default=None,
                   help="the public repo (default: the git repo of the current folder)")
    p.set_defaults(func=cmd_export)
    p = sub.add_parser("run", help="export a case with a branch's harness and run claude on the "
                                   "run line; print the run directory")
    p.add_argument("case", help="case ID (cases/<case>/ in the case repo)")
    which = p.add_mutually_exclusive_group(required=True)
    which.add_argument("--branch", default=None,
                       help="local branch of the public repo whose harness the run gets")
    which.add_argument("--commit", default=None,
                       help="full commit SHA of the public repo whose harness the run gets "
                            "(the record's branch is then null)")
    p.add_argument("--repo", default=None,
                   help="the public repo (default: the git repo of the current folder)")
    p.add_argument("--timeout", type=_positive_seconds, default=None,
                   help="kill claude after this many seconds (default: rig/runner.py's "
                        "RUN_TIMEOUT_SECONDS, an hour)")
    p.add_argument("--stall-seconds", type=_positive_seconds, default=None,
                   help="kill claude once no stream event has arrived for this many seconds "
                        "(default: rig/runner.py's STALL_MINUTES, 10 minutes; recorded)")
    p.add_argument("--rerun", action="store_true",
                   help="re-run a discarded (unclean or infra_failed) run, up to rig/rerun.py's "
                        "MAX_ATTEMPTS (3) attempts in all; print the valid run's directory, or "
                        "exit 1 naming every attempt if none was valid")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("selftest", help="run the sandbox probe kit through the real run line and "
                                        "record the result (runs refuse until it passes)")
    p.add_argument("--timeout", type=_positive_seconds, default=None,
                   help="kill probe runs A, B and L after this many seconds (default: "
                        "rig/selftest.py's RUN_TIMEOUT_SECONDS)")
    p.add_argument("--seed-timeout", type=_positive_seconds, default=None,
                   help="the seed run's timeout, whose kill item 10 checks; it must outlast the "
                        "seed's steps and run B's first steps (default: SEED_TIMEOUT_SECONDS)")
    p.add_argument("--keep-decoys", action="store_true",
                   help="leave the decoy folder in the home folder for inspection")
    p.set_defaults(func=cmd_selftest)
    p = sub.add_parser("shakedown", help="run a candidate case 3 times on plain main (re-running "
                                         "discarded runs) and print its read table and ADMIT "
                                         "or REJECT")
    _configure_shakedown(p)
    p.set_defaults(func=cmd_shakedown)
    p = sub.add_parser("score", help="score a run's read coverage from its transcript (JSON on stdout)")
    score.configure(p)
    p.set_defaults(func=score.run)
    p = sub.add_parser("init", help="start an experiment and write its PREREG skeleton")
    experiment.configure(p)
    p.set_defaults(func=experiment.run)
    p = sub.add_parser("lock", help="lock PREREG.md or FREEZE.md (committed and pushed) into "
                                    "the private ledger")
    p.set_defaults(func=cmd_lock)
    _configure_lock(p)
    p = sub.add_parser("run-arm", help="run (or resume) an experiment arm, baseline or "
                                       "treatment, as pre-registered; print its run list")
    _configure_run_arm(p)
    p.set_defaults(func=cmd_run_arm)
    p = sub.add_parser("leak-check", help="the public leak check: refuse a draft that holds "
                                          "anything private; with --out, write it only if clean")
    leak.configure(p)
    p.set_defaults(func=leak.run)
    p = sub.add_parser("grade", help="grade the derived figures in a run's answer, one grader "
                                     "call per figure; write <run_dir>/figures.json")
    _configure_grade(p)
    p.set_defaults(func=cmd_grade)
    p = sub.add_parser("paths", help="print the resolved roots (env overrides applied) as JSON")
    p.set_defaults(func=cmd_paths)
    p = sub.add_parser("runner-version", help="print RUNNER_VERSION")
    p.set_defaults(func=cmd_runner_version)
    return parser


def main(argv=None):
    parser = build_parser()
    # A stub accepts any arguments, including options before positionals
    # (which argparse.REMAINDER alone would reject as unrecognized).
    args, extra = parser.parse_known_args(argv)
    if extra and not getattr(args.func, "is_stub", False):
        parser.error("unrecognized arguments: %s" % " ".join(extra))
    return args.func(args)
