"""``rig init``: start an experiment and write its PREREG.md skeleton (#39).

``rig init --branch <b> --slug <s> --metric read_coverage --direction up
--hypothesis "..."``, run inside the public repo with ``<b>`` checked out:

1. picks the next free number ``NNN``: one more than the highest ``NNN-*``
   folder in the public ``experiments/`` or in the private twin folder (the
   private root is shared by every branch, so an experiment whose public
   folder lives on another branch still holds its number);
2. checks the branch rule: ``001-read-before-stop`` runs on
   ``coverage-read-before-stop`` (and that branch serves no other
   experiment); every other experiment runs on ``exp/NNN-<slug>``;
3. renders ``experiments/NNN-<slug>/PREREG.md``, commits only that file on
   the branch, and creates the private twin.

Every rule value in PREREG.md comes from ``rig/rule.py`` or ``rig/stats.py``.
Fields a later ticket owns carry ``rule.PENDING_MARK``: the run line (#26)
and, unless ``--case-set-version`` is given, the case-set version (#23).
Locking (#40) and pushing are not done here.
"""

import argparse
import json
import math
import re
import shutil
import subprocess
import sys

from rig import paths, rule, stats

PREREG = "PREREG.md"

# The first experiment kept the branch it was built on (#19).
FIRST_EXPERIMENT = "001-read-before-stop"
FIRST_BRANCH = "coverage-read-before-stop"
BASELINE_BRANCH = "main"

SLUG_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
NAME_RE = re.compile(r"^(\d{3})-(.+)$")
MAX_SLUG = 48


class InitError(Exception):
    """A refusal: printed to stderr, exit 1."""


# -- naming --------------------------------------------------------------------

def slug_arg(value):
    """argparse type for ``--slug``: lowercase words joined by single hyphens."""
    if len(value) > MAX_SLUG or not SLUG_RE.match(value):
        raise argparse.ArgumentTypeError(
            "slug must be lowercase letters, digits and single hyphens, start with a "
            "letter and be at most %d characters: %r" % (MAX_SLUG, value))
    return value


def experiment_name(number, slug):
    return "%03d-%s" % (number, slug)


def expected_branch(name):
    """The only branch experiment ``name`` (``NNN-<slug>``) may run on."""
    return FIRST_BRANCH if name == FIRST_EXPERIMENT else "exp/%s" % name


def existing_experiments(repo_root, env=None):
    """``{NNN-slug: number}`` from the public folder and the private twins."""
    found = {}
    for d in (paths.public_experiments_dir(repo_root), paths.private_experiments_dir(env)):
        if not d.is_dir():
            continue
        for child in d.iterdir():
            m = NAME_RE.match(child.name)
            if m and child.is_dir():
                found[child.name] = int(m.group(1))
    return found


# -- git -------------------------------------------------------------------------

def _git(cwd, *args):
    res = subprocess.run(["git"] + list(args), cwd=str(cwd), capture_output=True, text=True)
    if res.returncode != 0:
        raise InitError("git %s failed: %s" % (" ".join(args), res.stderr.strip()))
    return res.stdout.strip()


def repo_root(cwd):
    try:
        return _git(cwd, "rev-parse", "--show-toplevel")
    except InitError:
        raise InitError("not inside a git repository: run rig init from the public repo")


def current_branch(root):
    res = subprocess.run(["git", "symbolic-ref", "-q", "--short", "HEAD"], cwd=str(root),
                         capture_output=True, text=True)
    return res.stdout.strip() if res.returncode == 0 else None


# -- PREREG.md -------------------------------------------------------------------

def _pct(x):
    return "%g%%" % round(x * 100, 6)


def _points(x):
    return "%g" % round(x * 100, 6)


def render_prereg(name, branch, metric, direction, hypothesis, cases, runs,
                  case_set_version=None):
    """The PREREG.md text. Rule values are read from the constants at call time."""
    pending = rule.PENDING_MARK
    stable_runs = int(math.ceil(rule.STABLE_READ * runs - 1e-9))
    csv = ("`%s`" % case_set_version if case_set_version else
           "%s (#23): the `rig set-version` hash of `cases/SET` (IDs and their tree "
           "hashes); fill in before `rig lock`." % pending)
    lift = _points(stats.TARGET_LIFT)
    floor = _points(rule.LIFT_FLOOR)
    diagnostics = "\n".join("- %s." % d for d in rule.DIAGNOSTICS)

    return """\
# PREREG: {name}

Pre-registration for experiment `{name}`, written by `rig init` before any baseline run. Rule values are rendered from the rig's constants (`rig/rule.py`, `rig/stats.py`), never typed by hand. Fields marked {pending} are filled in by the ticket named next to them; everything is fixed once this file is locked (`rig lock`, #40) and pushed.

- Experiment: `{name}`
- Branch: `{branch}` (the treatment arm)
- Baseline: `{baseline}`

## Hypothesis

{hypothesis}

## Target metric and direction

- Metric: `{metric}` (read coverage: reports read ÷ total reports in a run; a case's score is the mean over its runs; computed from the transcript)
- Direction: {direction} (the treatment is expected to raise it)
- Lift floor: {floor} points. A significant lift below {floor} points is **Not shown**.

## Pre-registered diagnostics

Reported for both arms; none has a vote in the outcome.

{diagnostics}

## Design

- n: {cases} cases × {runs} runs per case per arm (baseline on `{baseline}`, treatment on `{branch}`), paired by case. n may grow only at the power re-check, before any treatment run, and is then frozen in FREEZE.md.
- Case-set version: {csv}

## Run line

<!-- {pending} #26 -->
> **{pending} (#26).** The run line is a rig constant owned by #26 (`rig/runline.py`), which has not landed. #26 fills this section from its constants; until then this PREREG.md must not be locked.

- Model: {pending} (#26)
- Effort: {pending} (#26)
- Command: {pending} (#26)

## Rule parameters

Fixed in the rig by #11; the same for every experiment.

- Order of outcomes: {outcomes}.
- Ceiling: if the baseline's mean read coverage is above {ceiling}, stop with **Stopped at ceiling**; the cases go back for redesign before any treatment run.
- Power: n is sized for power {power} to detect a {lift}-point lift. The {lift}-point lift only sizes the sample.
- Test: average the runs within each case, take the per-case paired differences (treatment − baseline), and run an exact one-sided sign-flip permutation test over all 2^n flips, α = {alpha}. No peeking and no early stopping.
- Win: p < {alpha} and an observed mean lift ≥ {floor} points, and no confirmed regression. A Win merges to `{baseline}`.
- Stable-read: a report read in ≥ {stable} of baseline runs ({stable_runs} of {runs} at {runs} runs per case).
- Regression flag: the treatment reads a stable-read report in ≤ {flag} of {runs} runs.
- Confirmation: each flagged report gets {confirm} more runs per side and a one-sided Fisher exact test, α = {fisher}. The confirmation test uses only the {confirm} new runs per side (reads vs skips of the flagged report, one-sided: treatment reads less).
- Regression: a confirmed flag. It vetoes the merge even if mean coverage rose.
- Not shown: p ≥ {alpha}, or a lift under {floor} points, with no confirmed regression. Don't merge; record the estimate and its interval.

## Power re-check method

Miller (2024) Eq. 9 normal approximation (see the `research/experiment-power` branch):

    n = (z_α + z_β)² · (ω² + 2σ²/K) / δ²

with one-sided z_α = {z_alpha}, z_β = {z_beta} (power {power}), δ = {delta} (the {lift}-point lift), assumed ω = {omega} (between-case SD of the lift), σ² measured from the baseline (the mean over cases of each case's sample variance of its run scores) and K = {runs} runs per case, rounded up, with a minimum {min_cases} cases. If n exceeds the cases in the baseline, add cases (and run their baselines) until it is met; then n is frozen in FREEZE.md.

## Interval method

The mean lift is reported with a {level} two-sided sign-flip interval by test inversion: a shift is inside the interval when neither one-sided sign-flip test rejects it at α = {alpha}. It uses the same exact test as the decision, so the two can't contradict each other.

## Run-handling rules

- The baseline always completes before any treatment run.
- Within an arm, run k of every case finishes before run k+1 starts.
- Regression confirmation runs alternate arms.
- Runs judged unclean or infra-failed are discarded and re-run automatically; each discard is logged with its reason and the replacing run's ID.
- Runs that hit max-turns, runs with no verdict and runs where the addition itself failed are scored as they stand.
- Baseline runs are reused only when the harness hash, runner version, per-case tree hash, model, effort and Claude Code version all match, and both arms share one case-set version.
- No extension runs. A promising null comes back as a new experiment with a larger n fixed in advance.
""".format(
        name=name, branch=branch, baseline=BASELINE_BRANCH, pending=pending,
        hypothesis=hypothesis.strip(), metric=metric, direction=direction,
        floor=floor, diagnostics=diagnostics, cases=cases, runs=runs, csv=csv,
        outcomes=", ".join("**%s**" % o for o in rule.OUTCOMES),
        ceiling=_pct(rule.CEILING), power="%g" % rule.POWER, lift=lift,
        alpha="%g" % rule.ALPHA, stable=_pct(rule.STABLE_READ), stable_runs=stable_runs,
        flag=rule.FLAG_MAX_READS, confirm=rule.CONFIRM_RUNS, fisher="%g" % rule.FISHER_ALPHA,
        z_alpha="%.3f" % stats.Z_ALPHA, z_beta="%.3f" % stats.Z_BETA,
        delta="%.2f" % stats.TARGET_LIFT, omega="%.2f" % stats.ASSUMED_OMEGA,
        min_cases=stats.MIN_CASES, level=_pct(rule.INTERVAL_LEVEL),
    )


# -- init ------------------------------------------------------------------------

def init(branch, slug, metric, direction, hypothesis, cases=None, runs=None,
         case_set_version=None, cwd=".", env=None):
    """Create the experiment; returns a summary dict. Raises InitError."""
    cases = rule.N_CASES if cases is None else cases
    runs = rule.RUNS_PER_CASE if runs is None else runs
    root = repo_root(cwd)

    existing = existing_experiments(root, env)
    used = sorted(n for n in existing if NAME_RE.match(n).group(2) == slug)
    if used:
        raise InitError("slug %r is already used by experiment %s" % (slug, ", ".join(used)))
    number = max(existing.values(), default=0) + 1
    if number > 999:
        raise InitError("no experiment numbers left (NNN is three digits)")
    name = experiment_name(number, slug)

    want = expected_branch(name)
    if branch != want:
        raise InitError("experiment %s must run on branch %s, not %s" % (name, want, branch))
    on = current_branch(root)
    if on != branch:
        raise InitError("check out %s first (the repo is on %s)" % (branch, on or "a detached HEAD"))

    folder = paths.public_experiments_dir(root) / name
    private = paths.private_experiment_dir(name, env)
    text = render_prereg(name, branch, metric, direction, hypothesis, cases, runs,
                         case_set_version)
    rel = "%s/%s/%s" % (paths.EXPERIMENTS, name, PREREG)
    folder.mkdir(parents=True)
    try:
        (folder / PREREG).write_text(text, encoding="utf-8")
        _git(root, "add", "--", rel)
        _git(root, "commit", "-q", "-m", "%s: PREREG skeleton (rig init)" % rel.rsplit("/", 1)[0],
             "--", rel)
    except Exception:
        subprocess.run(["git", "reset", "-q", "--", rel], cwd=str(root), capture_output=True)
        shutil.rmtree(str(folder), ignore_errors=True)
        raise
    commit = _git(root, "rev-parse", "HEAD")
    private.mkdir(parents=True, exist_ok=True)
    return {
        "experiment": name,
        "branch": branch,
        "prereg": str(folder / PREREG),
        "private": str(private),
        "commit": commit,
    }


# -- CLI -------------------------------------------------------------------------

def _positive(minimum, what):
    def parse(value):
        try:
            n = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError("%s must be an integer: %r" % (what, value))
        if n < minimum:
            raise argparse.ArgumentTypeError("%s must be at least %d" % (what, minimum))
        return n
    return parse


def _hypothesis(value):
    if not value.strip():
        raise argparse.ArgumentTypeError("hypothesis must not be blank")
    return value


def configure(parser):
    parser.add_argument("--branch", required=True, help="the experiment branch (checked out)")
    parser.add_argument("--slug", required=True, type=slug_arg, help="short name, e.g. read-before-stop")
    parser.add_argument("--metric", required=True, choices=rule.METRICS, help="target metric")
    parser.add_argument("--direction", required=True, choices=rule.DIRECTIONS,
                        help="expected direction of the effect")
    parser.add_argument("--hypothesis", required=True, type=_hypothesis,
                        help="the hypothesis, as stated in the experiment's ticket")
    parser.add_argument("--cases", type=_positive(stats.MIN_CASES, "--cases"),
                        default=None, help="cases (default %d)" % rule.N_CASES)
    # The power re-check needs at least two runs per case.
    parser.add_argument("--runs", type=_positive(2, "--runs"), default=None,
                        help="runs per case per arm (default %d)" % rule.RUNS_PER_CASE)
    parser.add_argument("--case-set-version", default=None,
                        help="case-set version (rig set-version); left %s if omitted" % rule.PENDING_MARK)


def run(args):
    try:
        out = init(args.branch, args.slug, args.metric, args.direction, args.hypothesis,
                   cases=args.cases, runs=args.runs, case_set_version=args.case_set_version)
    except InitError as e:
        print("rig init: %s" % e, file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0
