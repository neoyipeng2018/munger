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

from rig import experiment, paths, version

EXIT_NOT_IMPLEMENTED = 3

# (name, one-line help, ticket that implements it)
# Implemented: init (#39, rig/experiment.py).
STUBS = (
    ("render", "render a case's TASK.md from case.yaml and the template", "#23"),
    ("check", "run the case check script on a case", "#24"),
    ("set-version", "print the case-set version for cases/SET", "#23"),
    ("key", "validate answer keys (key check <case>)", "#22"),
    ("export", "build a per-run export for a case at a commit", "#25"),
    ("run", "run one case on a branch with the run line", "#26"),
    ("score", "score runs from their transcripts", "#31"),
    ("selftest", "run the sandbox probe kit self-test", "#34"),
    ("shakedown", "run 3 plain-main runs of a candidate case", "#36"),
    ("lock", "lock PREREG.md or FREEZE.md into the private ledger", "#40"),
    ("run-arm", "run an experiment arm (baseline or treatment)", "#41"),
)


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
    p = sub.add_parser("init", help="start an experiment and write its PREREG skeleton")
    experiment.configure(p)
    p.set_defaults(func=experiment.run)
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
