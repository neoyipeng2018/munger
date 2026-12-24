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

``--rule`` (#132) picks the decision rule: ``sign_flip`` (#11, the default)
or ``margin`` (#115); ``## Parameters`` names it and its guards, and the
rule sections render that rule's constants. Each rule decides on its own
metrics (``rule.RULE_METRICS``: ``read_coverage`` under ``sign_flip``,
``trap_correct`` under ``margin``); ``MIN_CASES`` applies under
``sign_flip`` only. A metric whose scorer needs something of the answer
keys (``trap_correct``: a primary trap) needs ``--case-set-version``, and
``rig init`` refuses a case set any of whose first n cases' keys can't be
scored (``check_case_set``). Freeze, confirm and final apply the rule the
PREREG names (#133); FREEZE.md's ``## Parameters`` keys depend on it
(``freeze_keys``).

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
# Written by rig init since #132; a PREREG without them (001's) is
# rule.DEFAULT_RULE with that rule's guards.
OPTIONAL_PARAMETER_KEYS = ("rule", "guards")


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


RESEARCH_NOTE = """
- Research tool (#159): `{tool}` is added to `--allowedTools` only (not `--tools`, which lists built-ins), and `--mcp-config` serves one stdio server, `research`, over the case's extra corpus. `{{RESEARCH_SERVER}}` is `rig/research_server.py`; `{{RESEARCH_CORPUS}}` is a copy of `cases/<case>/corpus/` in the run directory (`research-corpus/`), outside the export and hidden from `Read` and `Bash`. A case without a corpus runs without these two lines."""


def render_run_line(research=False):
    """PREREG's ## Run line body, from ``rig/runline.py`` (no environment-dependent text).
    ``research``: show the run line as it is for a case with an extra corpus (#159)."""
    return """\
The same for both arms and every run; rig constants in `rig/runline.py` (#26), so a branch can't change them.

- Model: `{model}`
- Effort: `{effort}`
- Max turns: {max_turns}
- Tools: `{tools}` (both `--tools` and `--allowedTools`){research_tool}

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
        tools=",".join(runline.TOOLS), command=runline.command_text(research=research),
        research_tool=RESEARCH_NOTE.format(tool=runline.RESEARCH_TOOL) if research else "",
        default_root=paths.DEFAULTS[paths.EXPORT_ROOT],
        suffix=runline.PROMPT_SUFFIX.format(export="{EXPORT}",
                                            documents="{DOCUMENTS}").replace("\n", "\\n"),
        settings_18=runline.SANDBOX_SETTINGS_18,
        disallowed_18=" ".join("`%s`" % r for r in runline.DISALLOWED_TOOLS_18))


def render_prereg(name, branch, metric, direction, hypothesis, cases, runs,
                  case_set_version=None, rule_name=None, research=False):
    """The PREREG.md text. Rule values are read from the constants at call time.

    ``rule_name`` (default ``rule.DEFAULT_RULE``) picks the rule sections:
    ``sign_flip`` (#11) or ``margin`` (#115). ``## Parameters`` names the
    rule and its guards (``rule.RULE_GUARDS``); the metric's description is
    ``rule.METRIC_TEXT``.
    """
    rule_name = rule.DEFAULT_RULE if rule_name is None else rule_name
    if rule_name not in rule.RULES:
        raise ValueError("unknown rule %r" % (rule_name,))
    parameters = yaml_subset.dumps({
        "experiment": name, "branch": branch, "baseline": BASELINE_BRANCH,
        "metric": metric, "direction": direction, "rule": rule_name,
        "guards": list(rule.RULE_GUARDS[rule_name]), "cases": cases, "runs_per_case": runs,
        "case_set_version": case_set_version or rule.PENDING_MARK,
    }).rstrip("\n")
    render = _render_margin if rule_name == "margin" else _render_sign_flip
    return render(name, branch, metric, direction, hypothesis, cases, runs, parameters, research)


_HEADER = """\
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

- Metric: `{metric}` ({metric_text})
- Direction: {direction} (the treatment is expected to raise it)
"""

_DESIGN_TAIL = """\
- Case-set version: `case_set_version` in ## {parameters_title} above (the single copy): the `rig set-version` hash of `cases/SET` (IDs and their tree hashes). If still pending it is filled in there (#23) before `rig lock`.

## Run line

{run_line}
"""

# #11's stable-read regression veto (G3 under margin), the same under both rules.
_STABLE_READ = """\
- Stable-read: a report read in ≥ {stable} of baseline runs ({stable_runs} of {runs} at {runs} runs per case).
- Regression flag: the treatment reads a stable-read report in ≤ {flag} of {runs} runs.
- Confirmation: each flagged report gets {confirm} more runs per side and a one-sided Fisher exact test, α = {fisher}. The confirmation test uses only the {confirm} new runs per side (reads vs skips of the flagged report, one-sided: treatment reads less).
"""

_RUN_HANDLING = """\
## Run-handling rules

- The baseline always completes before any treatment run.
- Within an arm, run k of every case finishes before run k+1 starts.
- Regression confirmation runs alternate arms.
- The rig executes up to {parallel} runs in parallel, keeping the order above.
- Runs judged unclean or infra-failed are discarded and re-run automatically; each discard is logged with its reason and the replacing run's ID.
- Runs that hit max-turns, runs with no verdict and runs where the addition itself failed are scored as they stand.
- Baseline runs are reused only when the harness hash, runner version, per-case tree hash, model, effort and Claude Code version all match, and both arms share one case-set version.
- No extension runs. A promising null comes back as a new experiment with a larger n fixed in advance.
"""


def _shared(name, branch, metric, direction, hypothesis, runs, parameters, research=False):
    """The parts both rules render the same: (header, design tail, stable-read, run handling)."""
    values = dict(
        name=name, branch=branch, baseline=BASELINE_BRANCH, parameters_title=PARAMETERS,
        parameters=parameters, hypothesis=hypothesis.strip(), metric=metric,
        metric_text=rule.METRIC_TEXT[metric], direction=direction, runs=runs,
        run_line=render_run_line(research), stable=_pct(rule.STABLE_READ),
        stable_runs=int(math.ceil(rule.STABLE_READ * runs - 1e-9)), flag=rule.FLAG_MAX_READS,
        confirm=rule.CONFIRM_RUNS, fisher="%g" % rule.FISHER_ALPHA,
        parallel=rule.MAX_PARALLEL_RUNS)
    return tuple(t.format(**values) for t in (_HEADER, _DESIGN_TAIL, _STABLE_READ,
                                               _RUN_HANDLING))


def _render_sign_flip(name, branch, metric, direction, hypothesis, cases, runs, parameters,
                      research=False):
    header, design_tail, stable, handling = _shared(name, branch, metric, direction,
                                                    hypothesis, runs, parameters, research)
    lift = _points(stats.TARGET_LIFT)
    floor = _points(rule.LIFT_FLOOR)
    diagnostics = "\n".join("- %s." % d for d in rule.DIAGNOSTICS)

    return header + """\
- Lift floor: {floor} points. A significant lift below {floor} points is **Not shown**.

## Secondary metric

- Metric: `{secondary}` ({secondary_text}).
- It is pre-registered so that it cannot be chosen after the runs, and has no vote: the outcome is decided on the target metric above alone.

## Pre-registered diagnostics

Reported for both arms; none has a vote in the outcome.

{diagnostics}

## Design

- n: {cases} cases × {runs} runs per case per arm (baseline on `{baseline}`, treatment on `{branch}`), paired by case. n may grow only at the power re-check, before any treatment run, and is then frozen in FREEZE.md.
""".format(
        floor=floor, secondary=rule.SECONDARY_METRIC, secondary_text=rule.SECONDARY_METRIC_TEXT,
        diagnostics=diagnostics, cases=cases, runs=runs, baseline=BASELINE_BRANCH,
        branch=branch,
    ) + design_tail + """
## Rule parameters

Rule `sign_flip`, fixed in the rig by #11; the same for every experiment that names it.

- Order of outcomes: {outcomes}.
- Ceiling: if the baseline's mean read coverage is above {ceiling}, stop with **Stopped at ceiling**; the cases go back for redesign before any treatment run.
- Power: n is sized for power {power} to detect a {lift}-point lift. The {lift}-point lift only sizes the sample.
- Test: average the runs within each case, take the per-case paired differences (treatment − baseline), and run an exact one-sided sign-flip permutation test over all 2^n flips, α = {alpha}. No peeking and no early stopping.
- Win: p < {alpha} and an observed mean lift ≥ {floor} points, and no confirmed regression. A Win merges to `{baseline}`.
""".format(
        outcomes=", ".join("**%s**" % o for o in rule.OUTCOMES), ceiling=_pct(rule.CEILING),
        power="%g" % rule.POWER, lift=lift, alpha="%g" % rule.ALPHA, floor=floor,
        baseline=BASELINE_BRANCH,
    ) + stable + """\
- Regression: a confirmed flag. It vetoes the merge even if mean coverage rose.
- Not shown: p ≥ {alpha}, or a lift under {floor} points, with no confirmed regression. Don't merge; record the estimate and its interval.

## Power re-check method

Miller (2024) Eq. 9 normal approximation (see the `research/experiment-power` branch):

    n = (z_α + z_β)² · (ω² + 2σ²/K) / δ²

with one-sided z_α = {z_alpha}, z_β = {z_beta} (power {power}), δ = {delta} (the {lift}-point lift), assumed ω = {omega} (between-case SD of the lift), σ² measured from the baseline (the mean over cases of each case's sample variance of its run scores) and K = {runs} runs per case, rounded up, with a minimum {min_cases} cases. If n exceeds the cases in the baseline, add cases (and run their baselines) until it is met; then n is frozen in FREEZE.md.

## Interval method

The mean lift is reported with a {level} two-sided sign-flip interval by test inversion: a shift is inside the interval when neither one-sided sign-flip test rejects it at α = {alpha}. It uses the same exact test as the decision, so the two can't contradict each other.

""".format(
        alpha="%g" % rule.ALPHA, floor=floor, power="%g" % rule.POWER, lift=lift,
        z_alpha="%.3f" % stats.Z_ALPHA, z_beta="%.3f" % stats.Z_BETA,
        delta="%.2f" % stats.TARGET_LIFT, omega="%.2f" % stats.ASSUMED_OMEGA, runs=runs,
        min_cases=stats.MIN_CASES, level=_pct(rule.INTERVAL_LEVEL),
    ) + handling


def _render_margin(name, branch, metric, direction, hypothesis, cases, runs, parameters,
                   research=False):
    header, design_tail, stable, handling = _shared(name, branch, metric, direction,
                                                    hypothesis, runs, parameters, research)
    lift = _points(rule.MARGIN_LIFT)
    share = _pct(rule.MARGIN_FIXED_SHARE)
    named = metric == "named"
    diagnostics = "\n".join("- %s." % d for d in rule.MARGIN_DIAGNOSTICS + rule.DIAGNOSTICS
                            + (rule.NAMED_DIAGNOSTICS if named else ()))
    g1_note = (" Under `named` a case whose answer key has no key figures has no such figure: "
               "its G1 counts are 0 in both arms." if named else "")
    missed_note = (" Under `named` each case's one planted risk is its one primary trap, so a "
                   "missed trap-run is a run that does not name it." if named else "")
    g1, g2, g3, g4 = rule.RULE_GUARDS["margin"]

    return header + """\
- Margin: a Win needs a mean lift of at least {lift} points and the other conditions under ## Rule parameters. No significance test has a vote.

## Guards

Counts are per case, summed over its {runs} runs per arm.

- G1 `{g1}`: non-trap key-figure errors: the key figures in the case's answer key that no trap targets (stale traps' figures included) and that are not right in the run's first `yaml key_figures` block. Blank, missing or unparsable is an error, and so is `n/a` for a figure the key gives a value for; a run with no block has every such figure wrong. Veto if in any case the treatment's errors exceed the baseline's by ≥ {g1_excess}.{g1_note}
- G2 `{g2}`: defensible verdicts: runs whose verdict is in the case's defensible set (a missing or invalid verdict is not). Veto if in any case the treatment's count is below the baseline's by ≥ {g2_drop}.
- G3 `{g3}`: #11's stable-read rule, unchanged (## Rule parameters).
- G4 `{g4}`: cost, tokens and turns per run per arm. Flagged when the treatment's median cost per run is more than {g4_rise} above the baseline's; no flag when either median is unknown or the baseline's is 0. Flagged only, no veto.

## Pre-registered diagnostics

Reported for both arms; none has a vote in the outcome.

{diagnostics}

## Design

- n: {cases} cases × {runs} runs per case per arm (baseline on `{baseline}`, treatment on `{branch}`), paired by case. n is fixed: rule `margin` has no power re-check and no minimum number of cases, so n never grows.
""".format(
        lift=lift, runs=runs, g1=g1, g2=g2, g3=g3, g4=g4, g4_rise=_pct(rule.G4_COST_RISE), g1_excess=rule.G1_VETO_EXCESS,
        g2_drop=rule.G2_VETO_DROP, diagnostics=diagnostics, cases=cases,
        baseline=BASELINE_BRANCH, branch=branch, g1_note=g1_note,
    ) + design_tail + """
## Rule parameters

Rule `margin`, fixed in the rig by #115; the same for every experiment that names it.

- Order of outcomes: {outcomes}.
- Ceiling: if the baseline's mean `{metric}` is above {ceiling}, a {lift}-point lift is out of reach: stop with **Stopped at ceiling** before any treatment run.
- No power re-check and no significance test with a vote.
- Missed trap-run: a primary trap that is not correct in one run, counted over every case's runs in an arm.{missed_note}
- Win: all of (1) a mean lift of at least {lift} points (the mean over cases of treatment − baseline case scores); (2) the treatment fixes at least {share} of the baseline's missed trap-runs (baseline missed trap-runs − treatment missed trap-runs ≥ {share} of the baseline's); (3) no case's treatment score is lower than its baseline score; (4) no veto. A Win merges to `{baseline}`.
- Vetoes: G1 and G2 veto directly at the thresholds under ## Guards, with no confirmation runs; G3 vetoes on a confirmed flag (below); G4 never vetoes.
""".format(
        outcomes=", ".join("**%s**" % o for o in rule.OUTCOMES), metric=metric,
        ceiling=_pct(rule.MARGIN_CEILING), lift=lift, share=share, baseline=BASELINE_BRANCH,
        missed_note=missed_note,
    ) + stable + """\
- Regression: any veto. It vetoes the merge even if the target metric rose; RESULT.md names the guards that fired.
- Not shown: anything else, with no veto. Don't merge; there are no extension runs.
- Reported with no vote: {report_test}.

""".format(report_test=rule.MARGIN_REPORT_TEST) + handling


_PARAMETERS_BLOCK = re.compile(
    r"^## %s\n.*?^```yaml\n(.*?)^```$" % PARAMETERS, re.S | re.M)


def parse_prereg(text):
    """The ``## Parameters`` block of a PREREG.md, as a dict.

    Keys are ``PARAMETER_KEYS`` plus ``rule`` and ``guards``; ``cases`` and
    ``runs_per_case`` are ints and a pending ``case_set_version`` is None.
    ``rule`` and ``guards`` (``OPTIONAL_PARAMETER_KEYS``) may be absent, as
    in PREREGs written before #132 (001's): then ``rule`` is
    ``rule.DEFAULT_RULE`` (``sign_flip``) and ``guards`` that rule's. The
    metric must be one the rule decides on (``rule.RULE_METRICS``) and the
    guards exactly the rule's (``rule.RULE_GUARDS``), so a hand edit can't
    pair them otherwise. The block precedes the hypothesis, so free text
    can't imitate it. Raises ValueError if it is missing or malformed.
    """
    m = _PARAMETERS_BLOCK.search(text)
    if not m:
        raise ValueError("PREREG.md has no ## %s block" % PARAMETERS)
    data = yaml_subset.loads(m.group(1), source="PREREG.md ## %s" % PARAMETERS)
    if (not isinstance(data, dict) or not set(PARAMETER_KEYS) <= set(data)
            or not set(data) <= set(PARAMETER_KEYS + OPTIONAL_PARAMETER_KEYS)):
        raise ValueError("PREREG.md ## %s must hold exactly: %s (and optionally %s)"
                         % (PARAMETERS, ", ".join(PARAMETER_KEYS),
                            ", ".join(OPTIONAL_PARAMETER_KEYS)))
    for key in ("cases", "runs_per_case"):
        if not isinstance(data[key], int) or isinstance(data[key], bool) or data[key] < 1:
            raise ValueError("PREREG.md %s must be a positive integer" % key)
    for key in PARAMETER_KEYS + ("rule",):
        if key in data and key not in ("cases", "runs_per_case") and not isinstance(data[key], str):
            raise ValueError("PREREG.md %s must be a string" % key)
    name = data.setdefault("rule", rule.DEFAULT_RULE)
    if name not in rule.RULES:
        raise ValueError("PREREG.md rule %r is not one of: %s" % (name, ", ".join(rule.RULES)))
    if data["metric"] not in rule.RULE_METRICS[name]:
        raise ValueError("PREREG.md metric %r is not decided by rule %s (it decides on: %s)"
                         % (data["metric"], name, ", ".join(rule.RULE_METRICS[name])))
    guards = data.setdefault("guards", list(rule.RULE_GUARDS[name]))
    if guards != list(rule.RULE_GUARDS[name]):
        raise ValueError("PREREG.md guards must be rule %s's: %s"
                         % (name, ", ".join(rule.RULE_GUARDS[name])))
    if data["case_set_version"] == rule.PENDING_MARK:
        data["case_set_version"] = None
    return data


FREEZE = "FREEZE.md"


_INT, _FLOAT, _STR, _BOOL, _RUNS = "int", "float", "str", "bool", "runs"
# FREEZE.md's ## Parameters block (#45): key -> type, in the order it is written.
# Rule sign_flip's (#11); its block has no ``rule`` key (001's FREEZE.md
# predates the choice), and parse_freeze reads it as sign_flip.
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
# Rule margin's (#115, #133): no power re-check, so n never grows (cases is
# prereg_cases); the ceiling is on the target metric; the stable-read list is
# still frozen, for G3.
MARGIN_FREEZE_KEYS = (
    ("experiment", _STR),
    ("rule", _STR),                    # always margin
    ("metric", _STR),                  # PREREG's target metric
    ("cases", _INT),                   # the frozen n: PREREG's n
    ("prereg_cases", _INT),
    ("runs_per_case", _INT),
    ("case_set_version", _STR),
    ("baseline_commit", _STR),
    ("treatment_commit", _STR),
    ("treatment_harness_hash", _STR),
    ("baseline_mean", _FLOAT),         # the baseline's mean target-metric score
    ("ceiling", _FLOAT),
    ("stopped_at_ceiling", _BOOL),     # always false in a FREEZE.md
    ("stable_read_sha256", _STR),
    ("baseline_runs", _RUNS),
)


def freeze_keys(rule_name):
    """FREEZE.md's ``## Parameters`` keys (``(key, type)``, in order) under ``rule_name``."""
    if rule_name == "sign_flip":
        return FREEZE_KEYS
    if rule_name == "margin":
        return MARGIN_FREEZE_KEYS
    raise ValueError("unknown rule %r" % (rule_name,))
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

    The same YAML-subset block as PREREG's, holding exactly
    ``freeze_keys(rule)`` (#45, written by ``experiment_report.py freeze``):
    a block without a ``rule`` key is rule ``sign_flip``'s (``FREEZE_KEYS``),
    one with ``rule: margin`` is margin's (``MARGIN_FREEZE_KEYS``, #133:
    ``cases`` equals ``prereg_cases``); the result always holds ``rule``.
    ``cases`` is the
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
    rule_name = data.get("rule", "sign_flip")
    if "rule" in data and rule_name != "margin":
        raise ValueError("%s ## %s: rule must be margin, or absent for sign_flip (got %r)"
                         % (FREEZE, PARAMETERS, rule_name))
    keys = freeze_keys(rule_name)
    want = [k for k, _ in keys]
    missing = [k for k in want if k not in data]
    extra = sorted(k for k in data if k not in want)
    if missing or extra:
        raise ValueError("%s ## %s must hold exactly: %s (missing: %s; unexpected: %s)"
                         % (FREEZE, PARAMETERS, ", ".join(want), ", ".join(missing) or "none",
                            ", ".join(extra) or "none"))
    for key, kind in keys:
        if not _type_ok(data[key], kind):
            raise ValueError("%s ## %s: %s must be %s" % (
                FREEZE, PARAMETERS, key, {"int": "an integer", "float": "a number",
                                          "str": "a non-empty string", "bool": "true or false",
                                          "runs": "a non-empty list of {run_id, source: run or reused, "
                                                   "experiment}"}[kind]))
        if kind == _FLOAT:
            data[key] = float(data[key])
    for key in ("prereg_cases", "runs_per_case", "min_cases"):
        if key in data and data[key] < 1:
            raise ValueError("%s %s must be a positive integer" % (FREEZE, key))
    for key in ("n_required", "cases_to_add"):
        if key in data and data[key] < 0:
            raise ValueError("%s %s must not be negative" % (FREEZE, key))
    if rule_name == "margin":
        if data["metric"] not in rule.RULE_METRICS["margin"]:
            raise ValueError("%s metric %r is not decided by rule margin"
                             % (FREEZE, data["metric"]))
        if data["cases"] != data["prereg_cases"]:
            raise ValueError("%s cases %d must equal prereg_cases %d: rule margin has no power "
                             "re-check, so n never grows"
                             % (FREEZE, data["cases"], data["prereg_cases"]))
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
    data["rule"] = rule_name
    return data


def dump_freeze_parameters(params):
    """``params`` (``freeze_keys(params["rule"])``) as the YAML-subset text of the block."""
    return yaml_subset.dumps({k: params[k] for k, _ in freeze_keys(params["rule"])})


# -- init ------------------------------------------------------------------------

def design_problem(metric, rule_name, cases):
    """Why ``metric``/``rule_name``/``cases`` can't be pre-registered together, or None."""
    if rule_name not in rule.RULES:
        return "rule must be one of %s, not %r" % (", ".join(rule.RULES), rule_name)
    if metric not in rule.RULE_METRICS[rule_name]:
        others = [r for r in rule.RULES if metric in rule.RULE_METRICS[r]]
        return ("metric %s is not decided by rule %s (it decides on %s)%s"
                % (metric, rule_name, ", ".join(rule.RULE_METRICS[rule_name]),
                   "; pass --rule %s" % others[0] if others else ""))
    # MIN_CASES is the power re-check's floor; margin has no re-check (#115).
    if rule_name == "sign_flip" and cases is not None and cases < stats.MIN_CASES:
        return "--cases must be at least %d under rule sign_flip" % stats.MIN_CASES
    return None


def check_case_set(metric, rule_name, cases, case_set_version, env=None):
    """Refuse (InitError) a case set whose answer keys can't be scored on the
    metric or the rule's guards (``metrics.check_key_supports``): e.g. a key
    with no primary trap under ``trap_correct``.

    A no-op when neither the metric nor any guard with a scorer can refuse a
    key (``read_coverage``). Otherwise the case set must be known, so
    ``case_set_version`` is required and must be the version of ``cases/SET``
    at ``MUNGER_CASES_REF``; the cases checked are the first ``cases`` IDs in
    sorted order, the ones ``rig run-arm`` runs.
    """
    from rig import caseset, keys, metrics
    # Under ``named`` the case's planted risk is its one primary trap and G1 is
    # 0/0 for a key without key figures, so no case needs traps (#160).
    guards = () if metric == "named" else rule.RULE_GUARDS[rule_name]
    names = [n for n in (metric,) + guards if n in metrics.METRICS or n in metrics.GUARDS]
    if not any(metrics.needs_key_check(n) for n in names):
        return
    if case_set_version is None:
        raise InitError("metric %s needs every case's answer key to support it, so the case set "
                        "must be known now: pass --case-set-version (rig set-version)" % metric)
    try:
        ref = caseset.resolve_ref(env)
        version = caseset.set_version(env, commit=ref)
        ids = caseset.set_ids(env, commit=ref)
    except caseset.CaseError as exc:
        raise InitError(str(exc))
    if version != case_set_version:
        raise InitError("the case set at %s=%s has version %s, not --case-set-version %s"
                        % (paths.CASES_REF, paths.cases_ref(env), version, case_set_version))
    if len(ids) < cases:
        raise InitError("cases/SET at %s lists %d cases; the design needs %d"
                        % (ref, len(ids), cases))
    problems = []
    for case_id in sorted(ids)[:cases]:
        try:
            key = keys.load_key(case_id, env)
        except keys.AnswerKeyError as exc:
            problems.append(str(exc))
            continue
        problems.extend(p for p in (metrics.check_key_supports(n, key, env) for n in names) if p)
    if problems:
        raise InitError("the case set can't be scored on %s: %s" % (metric, "; ".join(problems)))


def init(branch, slug, metric, direction, hypothesis, cases=None, runs=None,
         case_set_version=None, cwd=".", env=None, rule_name=None, research=False):
    """Create the experiment; returns a summary dict. Raises InitError."""
    rule_name = rule.DEFAULT_RULE if rule_name is None else rule_name
    problem = design_problem(metric, rule_name, cases)
    if problem:
        raise InitError(problem)
    if cases is None:
        cases = rule.MARGIN_N_CASES if rule_name == "margin" else rule.N_CASES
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
    check_case_set(metric, rule_name, cases, case_set_version, env)

    exps = paths.public_experiments_dir(root)
    folder = exps / name
    private = paths.private_experiment_dir(name, env)
    text = render_prereg(name, branch, metric, direction, hypothesis, cases, runs,
                         case_set_version, rule_name=rule_name, research=research)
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
    parser.add_argument("--rule", choices=rule.RULES, default=rule.DEFAULT_RULE,
                        help="decision rule (default %s; %s decides on %s)"
                        % (rule.DEFAULT_RULE, "margin", ", ".join(rule.RULE_METRICS["margin"])))
    parser.add_argument("--cases", type=_positive(1, "--cases"), default=None,
                        help="cases (default %d; %d under margin; at least %d under sign_flip)"
                        % (rule.N_CASES, rule.MARGIN_N_CASES, stats.MIN_CASES))
    parser.add_argument("--runs", type=_positive(rule.MIN_RUNS_PER_CASE, "--runs"), default=None,
                        help="runs per case per arm (default %d)" % rule.RUNS_PER_CASE)
    parser.add_argument("--research", action="store_true",
                        help="the cases have an extra corpus: show the research tool in the run line (#159)")
    parser.add_argument("--case-set-version", default=None, type=_case_set_version,
                        help="case-set version (rig set-version); left %s if omitted" % rule.PENDING_MARK)


def run(args):
    # A metric/rule pairing or n the rule doesn't allow is a usage error (exit 2).
    problem = design_problem(args.metric, args.rule, args.cases)
    if problem:
        print("rig init: %s" % problem, file=sys.stderr)
        return 2
    try:
        out = init(args.branch, args.slug, args.metric, args.direction, args.hypothesis,
                   cases=args.cases, runs=args.runs, case_set_version=args.case_set_version,
                   rule_name=args.rule, research=args.research)
    except InitError as e:
        print("rig init: %s" % e, file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2, sort_keys=True))
    return 0
