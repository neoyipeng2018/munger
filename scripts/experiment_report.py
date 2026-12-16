#!/usr/bin/env python3
"""Experiment reporter: ``experiment_report.py freeze|confirm|final <experiment>``.

A separate entry point from the rig CLI (name fixed by #19). ``freeze``
(#45) is ``rig/freeze.py``; ``confirm`` (#46) and ``final`` (#47) are not
built yet: each exits with code 3 and ``not implemented``.

Exit codes: 0 ok (the freeze written, or the experiment stopped at the
ceiling), 1 a refusal (printed on stderr; nothing public written), 2 a
usage error, 3 not implemented.

The reporter is deliberately *not* a RUNNER_VERSION file: changing how
results are reported cannot change how a run executed.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

EXIT_NOT_IMPLEMENTED = 3

STAGES = (
    ("freeze", "ceiling check, power re-check and FREEZE.md", "#45"),
    ("confirm", "regression flags and confirmation runs", "#46"),
    ("final", "outcome, results files and RESULT.md sections", "#47"),
)


def not_implemented(name, ticket):
    def run(args):
        print("experiment_report %s: not implemented (%s)" % (name, ticket), file=sys.stderr)
        return EXIT_NOT_IMPLEMENTED
    run.is_stub = True
    return run


def run_freeze(args):
    from rig import freeze, leak, report
    try:
        return freeze.run_freeze(args.experiment, repo=args.repo)
    except leak.LeakError as exc:
        print("experiment_report freeze: refused: the public leak check found private text; "
              "nothing was written:", file=sys.stderr)
        for v in exc.violations:
            print("  %s at %s (%s)" % (v["rule"], v["location"], v["detail"]), file=sys.stderr)
        return 1
    except (leak.LeakCheckError, report.ReportError) as exc:
        print("experiment_report freeze: refused: %s" % exc, file=sys.stderr)
        return 1


def build_parser():
    parser = argparse.ArgumentParser(prog="experiment_report.py", description="munger experiment reporter")
    sub = parser.add_subparsers(dest="stage", metavar="<stage>")
    sub.required = True
    for name, help_text, ticket in STAGES:
        if name == "freeze":
            p = sub.add_parser(name, help="%s (%s)" % (help_text, ticket))
            p.add_argument("experiment", help="the experiment, NNN-<slug>")
            p.add_argument("--repo", default=None,
                           help="the public repo (default: the git repo of the current folder)")
            p.set_defaults(func=run_freeze)
            continue
        p = sub.add_parser(name, help="%s [not implemented: %s]" % (help_text, ticket))
        p.add_argument("args", nargs=argparse.REMAINDER, help=argparse.SUPPRESS)
        p.set_defaults(func=not_implemented(name, ticket))
    return parser


def main(argv=None):
    parser = build_parser()
    # A stub accepts any arguments, including options before positionals
    # (which argparse.REMAINDER alone would reject as unrecognized).
    args, extra = parser.parse_known_args(argv)
    if extra and not getattr(args.func, "is_stub", False):
        parser.error("unrecognized arguments: %s" % " ".join(extra))
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
