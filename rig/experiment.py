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
3. reserves the number by creating the private twin, then renders
   ``experiments/NNN-<slug>/PREREG.md`` and commits only that file on the
   branch. A failure undoes both.

``PREREG.md`` opens with a ``## Parameters`` block (YAML subset) holding the
design; ``parse_prereg`` reads it back for ``rig run-arm`` (#41) and the
reporter (#45).

Every rule value in PREREG.md comes from ``rig/rule.py`` or ``rig/stats.py``,
and the run line from ``rig/runline.py`` (#26). The case-set version carries
``rule.PENDING_MARK`` unless ``--case-set-version`` is given (#23).
Locking (#40) and pushing are not done here.
"""

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys

from rig import paths, rule, runline, stats, yaml_subset

PREREG = "PREREG.md"

# The first experiment kept the branch it was built on (#19).
FIRST_EXPERIMENT = "001-read-before-stop"
FIRST_BRANCH = "coverage-read-before-stop"
BASELINE_BRANCH = "main"

SLUG_RE = re.compile(r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
NAME_RE = re.compile(r"^(\d{3})-(.+)$")
MAX_SLUG = 48
# A case-set version must survive a round trip through PREREG.md.
CASE_SET_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
PARAMETERS = "Parameters"
PARAMETER_KEYS = ("experiment", "branch", "baseline", "metric", "direction", "cases",
                  "runs_per_case", "case_set_version")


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


def render_run_line():
    """PREREG's ## Run line body, from ``rig/runline.py`` (no environment-dependent text)."""
    return """\
The same for both arms and every run; rig constants in `rig/runline.py` (#26), so a branch can't change them.

- Model: `{model}`
- Effort: `{effort}`
- Max turns: {max_turns}
- Tools: `{tools}` (both `--tools` and `--allowedTools`)

```sh
{command}
```

- `{{EXPORT}}`: the run's fresh export, `{{EXPORT_ROOT}}/<16 hex>`; `{{EXPORT_ROOT}}` is `{default_root}`. Both are absolute, so a rule `Edit(/{{EXPORT}}/...)` reads `/{default_root}/<16 hex>/...` (an absolute path in a permission rule). The command runs with the export as cwd.
- `{{PROMPT}}`: the contents of the case's `TASK.md`, then `{suffix}`
- `{{DOCUMENTS}}`: one line `- <file>\\n` per file in the export's `documents/`, sorted by name (#52: under `dontAsk` a compound Bash listing is denied and there is no Glob, so the files are named).
- `{{SESSION_ID}}`: a fresh UUID per run. `{{RUN_DIR}}`: the run directory, under the private root.
- Environment: the normal login (no `CLAUDE_CONFIG_DIR`), without the rig's `MUNGER_*` roots, any inherited `CLAUDE*` or `ANTHROPIC_*` variable, `AI_AGENT`, `PWD`/`OLDPWD` or the other run-shaping variables listed in `rig/runline.py` (`ENV_DROP`), plus the two variables shown. `RIG_ADDITION_LOG` sits beside the export, outside it. Stdin is `/dev/null`. No `--no-session-persistence`.
- `--settings` and `--disallowedTools` are #18's verbatim (`{settings_18}` and {disallowed_18}), plus #26's additions: `denyRead` on the export root with `allowRead` for this run's export only; `denyWrite` on the export's read-only paths; `Edit`/`Write` deny rules on the export's `.claude/**`, `CLAUDE.md` and `AGENTS.md`; `chmod`/`chflags` denied; and `permissions.blockReadsOutsideWorkingDirectories` and `blockWritesOutsideWorkingDirectories`, which keep the (unsandboxed) file tools inside the export.
- Before each run the rig refuses if any parent folder of the export holds a `CLAUDE.md`, `CLAUDE.local.md` or `.claude/`, or if the export root is under `/Users`, a symlink, not owned by the user, or writable by group or others.""".format(
        model=runline.MODEL, effort=runline.EFFORT, max_turns=runline.MAX_TURNS,
        tools=",".join(runline.TOOLS), command=runline.command_text(),
        default_root=paths.DEFAULTS[paths.EXPORT_ROOT],
        suffix=runline.PROMPT_SUFFIX.format(export="{EXPORT}",
                                            documents="{DOCUMENTS}").replace("\n", "\\n"),
        settings_18=runline.SANDBOX_SETTINGS_18,
        disallowed_18=" ".join("`%s`" % r for r in runline.DISALLOWED_TOOLS_18))


def render_prereg(name, branch, metric, direction, hypothesis, cases, runs,
                  case_set_version=None):
    """The PREREG.md text. Rule values are read from the constants at call time."""
    pending = rule.PENDING_MARK
    stable_runs = int(math.ceil(rule.STABLE_READ * runs - 1e-9))
    parameters = yaml_subset.dumps({
        "experiment": name, "branch": branch, "baseline": BASELINE_BRANCH,
        "metric": metric, "direction": direction, "cases": cases, "runs_per_case": runs,
        "case_set_version": case_set_version or pending,
    }).rstrip("\n")
    lift = _points(stats.TARGET_LIFT)
    floor = _points(rule.LIFT_FLOOR)
    diagnostics = "\n".join("- %s." % d for d in rule.DIAGNOSTICS)

    return """\
# PREREG: {name}

Pre-registration for experiment `{name}`, written by `rig init` before any baseline run. Rule values and the run line are rendered from the rig's constants (`rig/rule.py`, `rig/stats.py`, `rig/runline.py`), never typed by hand. Fields still pending are marked as such and name the ticket that fills them in; everything is fixed once this file is locked (`rig lock`, #40) and pushed.

- Experiment: `{name}`
- Branch: `{branch}` (the treatment arm)
- Baseline: `{baseline}`

## {parameters_title}

The design below in machine-readable form (YAML subset, read by `rig.experiment.parse_prereg`).

```yaml
{parameters}
```

## Hypothesis

{hypothesis}

## Target metric and direction

- Metric: `{metric}` (read coverage: reports read ÷ total reports in a run; a case's score is the mean over its runs; computed from the transcript)
- Direction: {direction} (the treatment is expected to raise it)
- Lift floor: {floor} points. A significant lift below {floor} points is **Not shown**.

## Secondary metric

- Metric: `{secondary}` ({secondary_text}).
- It is pre-registered so that it cannot be chosen after the runs, and has no vote: the outcome is decided on the target metric above alone.

## Pre-registered diagnostics

Reported for both arms; none has a vote in the outcome.

{diagnostics}

## Design

- n: {cases} cases × {runs} runs per case per arm (baseline on `{baseline}`, treatment on `{branch}`), paired by case. n may grow only at the power re-check, before any treatment run, and is then frozen in FREEZE.md.
- Case-set version: `case_set_version` in ## {parameters_title} above (the single copy): the `rig set-version` hash of `cases/SET` (IDs and their tree hashes). If still pending it is filled in there (#23) before `rig lock`.

## Run line

{run_line}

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
- The rig executes up to {parallel} runs in parallel, keeping the order above.
- Runs judged unclean or infra-failed are discarded and re-run automatically; each discard is logged with its reason and the replacing run's ID.
- Runs that hit max-turns, runs with no verdict and runs where the addition itself failed are scored as they stand.
- Baseline runs are reused only when the harness hash, runner version, per-case tree hash, model, effort and Claude Code version all match, and both arms share one case-set version.
- No extension runs. A promising null comes back as a new experiment with a larger n fixed in advance.
""".format(
        name=name, branch=branch, baseline=BASELINE_BRANCH, run_line=render_run_line(),
        parameters_title=PARAMETERS, parameters=parameters,
        hypothesis=hypothesis.strip(), metric=metric, direction=direction,
        floor=floor, diagnostics=diagnostics, cases=cases, runs=runs,
        secondary=rule.SECONDARY_METRIC, secondary_text=rule.SECONDARY_METRIC_TEXT,
        outcomes=", ".join("**%s**" % o for o in rule.OUTCOMES),
        ceiling=_pct(rule.CEILING), power="%g" % rule.POWER, lift=lift,
        alpha="%g" % rule.ALPHA, stable=_pct(rule.STABLE_READ), stable_runs=stable_runs,
        flag=rule.FLAG_MAX_READS, confirm=rule.CONFIRM_RUNS, fisher="%g" % rule.FISHER_ALPHA,
        z_alpha="%.3f" % stats.Z_ALPHA, z_beta="%.3f" % stats.Z_BETA,
        delta="%.2f" % stats.TARGET_LIFT, omega="%.2f" % stats.ASSUMED_OMEGA,
        min_cases=stats.MIN_CASES, parallel=rule.MAX_PARALLEL_RUNS, level=_pct(rule.INTERVAL_LEVEL),
    )


_PARAMETERS_BLOCK = re.compile(
    r"^## %s\n.*?^```yaml\n(.*?)^```$" % PARAMETERS, re.S | re.M)


def parse_prereg(text):
    """The ``## Parameters`` block of a PREREG.md, as a dict.

    Keys are ``PARAMETER_KEYS``; ``cases`` and ``runs_per_case`` are ints and a
    pending ``case_set_version`` is None. The block precedes the hypothesis,
    so free text can't imitate it. Raises ValueError if it is missing or
    malformed.
    """
    m = _PARAMETERS_BLOCK.search(text)
    if not m:
        raise ValueError("PREREG.md has no ## %s block" % PARAMETERS)
    data = yaml_subset.loads(m.group(1), source="PREREG.md ## %s" % PARAMETERS)
    if not isinstance(data, dict) or tuple(sorted(data)) != tuple(sorted(PARAMETER_KEYS)):
        raise ValueError("PREREG.md ## %s must hold exactly: %s"
                         % (PARAMETERS, ", ".join(PARAMETER_KEYS)))
    for key in ("cases", "runs_per_case"):
        if not isinstance(data[key], int) or isinstance(data[key], bool) or data[key] < 1:
            raise ValueError("PREREG.md %s must be a positive integer" % key)
    for key in PARAMETER_KEYS:
        if key not in ("cases", "runs_per_case") and not isinstance(data[key], str):
            raise ValueError("PREREG.md %s must be a string" % key)
    if data["case_set_version"] == rule.PENDING_MARK:
        data["case_set_version"] = None
    return data


FREEZE = "FREEZE.md"


_INT, _FLOAT, _STR, _BOOL, _RUNS = "int", "float", "str", "bool", "runs"
# FREEZE.md's ## Parameters block (#45): key -> type, in the order it is written.
FREEZE_KEYS = (
    ("experiment", _STR),
    ("cases", _INT),                   # the frozen n, for both arms
    ("prereg_cases", _INT),            # PREREG's n
    ("runs_per_case", _INT),
    ("case_set_version", _STR),
    ("baseline_commit", _STR),
    ("treatment_commit", _STR),        # the experiment branch's tip when FREEZE was generated
    ("treatment_harness_hash", _STR),  # its harness hash: every treatment run must have it
    ("mean_read_coverage", _FLOAT),    # the baseline's, over PREREG's n cases
    ("ceiling", _FLOAT),
    ("stopped_at_ceiling", _BOOL),     # always false in a FREEZE.md
    ("sigma2", _FLOAT),
    ("target_lift", _FLOAT),
    ("assumed_omega", _FLOAT),
    ("z_alpha", _FLOAT),
    ("z_beta", _FLOAT),
    ("power", _FLOAT),
    ("min_cases", _INT),
    ("n_required", _INT),
    ("cases_to_add", _INT),
    ("stable_read_sha256", _STR),
    ("baseline_runs", _RUNS),          # [{run_id, source: run|reused, experiment}]
)
# One item of baseline_runs: a baseline slot's run, the arm's own ("run") or
# one reused from an earlier experiment ("reused", #42).
FREEZE_RUN_KEYS = ("run_id", "source", "experiment")
FREEZE_RUN_SOURCES = ("run", "reused")
_SHA256_RE = re.compile(r"\A[0-9a-f]{64}\Z")
_COMMIT_RE = re.compile(r"\A[0-9a-f]{40}\Z")


def _type_ok(value, kind):
    if kind == _INT:
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == _FLOAT:
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if kind == _STR:
        return isinstance(value, str) and bool(value)
    if kind == _BOOL:
        return isinstance(value, bool)
    return (isinstance(value, list) and bool(value)
            and all(isinstance(v, dict) and sorted(v) == sorted(FREEZE_RUN_KEYS)
                    and all(isinstance(v[k], str) and v[k] for k in FREEZE_RUN_KEYS)
                    and v["source"] in FREEZE_RUN_SOURCES for v in value))


def parse_freeze(text):
    """The ``## Parameters`` block of a FREEZE.md, as a dict.

    The same YAML-subset block as PREREG's, holding exactly ``FREEZE_KEYS``
    (#45, written by ``experiment_report.py freeze``): ``cases`` is the
    frozen n (``rig run-arm``, #41, reads it for both arms),
    ``baseline_runs`` the baseline runs the freeze was computed from (each
    ``{run_id, source, experiment}``, ``source`` ``run`` or ``reused``),
    ``treatment_harness_hash`` the treatment harness every treatment run must
    have, and the ceiling and power re-check inputs and results. Floats are
    returned as floats (an integer-valued one may be written as an int).
    Raises ValueError if the block is missing, a key is missing or extra, or
    a value has the wrong type.
    """
    m = _PARAMETERS_BLOCK.search(text)
    if not m:
        raise ValueError("%s has no ## %s block" % (FREEZE, PARAMETERS))
    data = yaml_subset.loads(m.group(1), source="%s ## %s" % (FREEZE, PARAMETERS))
    if not isinstance(data, dict):
        raise ValueError("%s ## %s must be a mapping" % (FREEZE, PARAMETERS))
    cases = data.get("cases")
    if not isinstance(cases, int) or isinstance(cases, bool) or cases < 1:
        raise ValueError("%s ## %s must give cases, the frozen n, as a positive integer"
                         % (FREEZE, PARAMETERS))
    want = [k for k, _ in FREEZE_KEYS]
    missing = [k for k in want if k not in data]
    extra = sorted(k for k in data if k not in want)
    if missing or extra:
        raise ValueError("%s ## %s must hold exactly: %s (missing: %s; unexpected: %s)"
                         % (FREEZE, PARAMETERS, ", ".join(want), ", ".join(missing) or "none",
                            ", ".join(extra) or "none"))
    for key, kind in FREEZE_KEYS:
        if not _type_ok(data[key], kind):
            raise ValueError("%s ## %s: %s must be %s" % (
                FREEZE, PARAMETERS, key, {"int": "an integer", "float": "a number",
                                          "str": "a non-empty string", "bool": "true or false",
                                          "runs": "a non-empty list of {run_id, source: run or reused, "
                                                   "experiment}"}[kind]))
        if kind == _FLOAT:
            data[key] = float(data[key])
    for key in ("prereg_cases", "runs_per_case", "min_cases"):
        if data[key] < 1:
            raise ValueError("%s %s must be a positive integer" % (FREEZE, key))
    for key in ("n_required", "cases_to_add"):
        if data[key] < 0:
            raise ValueError("%s %s must not be negative" % (FREEZE, key))
    for key in ("baseline_commit", "treatment_commit"):
        if not _COMMIT_RE.match(data[key]):
            raise ValueError("%s %s must be a full commit SHA" % (FREEZE, key))
    for key in ("treatment_harness_hash", "stable_read_sha256"):
        if not _SHA256_RE.match(data[key]):
            raise ValueError("%s %s must be a sha256 hex digest" % (FREEZE, key))
    ids = [r["run_id"] for r in data["baseline_runs"]]
    if len(set(ids)) != len(ids):
        raise ValueError("%s baseline_runs lists a run twice" % FREEZE)
    for r in data["baseline_runs"]:
        if (r["source"] == "run") != (r["experiment"] == data["experiment"]):
            raise ValueError("%s baseline_runs: run %s is source %s of experiment %s"
                             % (FREEZE, r["run_id"], r["source"], r["experiment"]))
    return data


def dump_freeze_parameters(params):
    """``params`` (``FREEZE_KEYS``) as the YAML-subset text of the block."""
    return yaml_subset.dumps({k: params[k] for k, _ in FREEZE_KEYS})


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

    exps = paths.public_experiments_dir(root)
    folder = exps / name
    private = paths.private_experiment_dir(name, env)
    text = render_prereg(name, branch, metric, direction, hypothesis, cases, runs,
                         case_set_version)
    rel = "%s/%s/%s" % (paths.EXPERIMENTS, name, PREREG)

    # The private root is shared by every branch and worktree: the twin
    # reserves the number before anything is committed.
    try:
        private.mkdir(parents=True)
    except FileExistsError:
        raise InitError("experiment %s already exists in %s" % (name, private.parent))
    except OSError as e:
        raise InitError("cannot create the private twin %s: %s" % (private, e))
    made_exps = not exps.exists()
    try:
        taken = sorted(n for n, k in existing_experiments(root, env).items()
                       if k == number and n != name)
        if taken:
            raise InitError("number %03d was taken by %s meanwhile; run rig init again"
                            % (number, ", ".join(taken)))
        folder.mkdir(parents=True)
        (folder / PREREG).write_text(text, encoding="utf-8")
        _git(root, "add", "--", rel)
        _git(root, "commit", "-q", "-m", "%s: PREREG skeleton (rig init)" % rel.rsplit("/", 1)[0],
             "--", rel)
    except BaseException as e:
        subprocess.run(["git", "reset", "-q", "--", rel], cwd=str(root), capture_output=True)
        shutil.rmtree(str(folder), ignore_errors=True)
        # Only empty directories this call created; never anyone else's work.
        for d in ([exps] if made_exps else []) + [private]:
            try:
                os.rmdir(str(d))
            except OSError:
                pass
        if isinstance(e, OSError):
            raise InitError("cannot write %s: %s" % (rel, e))
        raise
    commit = _git(root, "rev-parse", "HEAD")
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


def _case_set_version(value):
    if not CASE_SET_VERSION_RE.match(value) or value == rule.PENDING_MARK:
        raise argparse.ArgumentTypeError(
            "case-set version must be letters, digits, '.', '_', ':' or '-': %r" % value)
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
    parser.add_argument("--runs", type=_positive(rule.MIN_RUNS_PER_CASE, "--runs"), default=None,
                        help="runs per case per arm (default %d)" % rule.RUNS_PER_CASE)
    parser.add_argument("--case-set-version", default=None, type=_case_set_version,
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
