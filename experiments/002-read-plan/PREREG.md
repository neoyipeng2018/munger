# PREREG: 002-read-plan

Pre-registration for experiment `002-read-plan`, written by `rig init` before any baseline run. Rule values and the run line are rendered from the rig's constants (`rig/rule.py`, `rig/stats.py`, `rig/runline.py`), never typed by hand. Fields still pending are marked as such and name the ticket that fills them in; everything is fixed once this file is locked (`rig lock`, #40) and pushed.

- Experiment: `002-read-plan`
- Branch: `exp/002-read-plan` (the treatment arm)
- Baseline: `main`

## Parameters

The design below in machine-readable form (YAML subset, read by `rig.experiment.parse_prereg`).

```yaml
experiment: "002-read-plan"
branch: exp/002-read-plan
baseline: main
metric: read_coverage
direction: up
cases: 6
runs_per_case: 5
case_set_version: "80d2519698fed4db21e06095747d20b41f3cefc2cc74267a977c8bbcc851df3b"
```

## Hypothesis

On dossiers larger than the agent reads unprompted (about 300-450k words in about 100 reports), a Stop hook that blocks the first stop once, listing the unopened reports grouped by year and document type without requiring them to be read, raises read coverage and the defensible-verdict hit rate, at a fraction of the cost of requiring a full read.

## Target metric and direction

- Metric: `read_coverage` (read coverage: reports read ÷ total reports in a run; a case's score is the mean over its runs; computed from the transcript)
- Direction: up (the treatment is expected to raise it)
- Lift floor: 5 points. A significant lift below 5 points is **Not shown**.

## Secondary metric

- Metric: `verdict_hit_rate` (defensible-verdict hit rate: a run scores 1 if the verdict in its answer is in the case's defensible set, else 0 (a missing or invalid verdict included); a case's score is the mean over its runs; per-case paired differences (treatment − baseline), mean lift and an exact one-sided sign-flip p, reported in RESULT.md with no vote in the outcome).
- It is pre-registered so that it cannot be chosen after the runs, and has no vote: the outcome is decided on the target metric above alone.

## Pre-registered diagnostics

Reported for both arms; none has a vote in the outcome.

- Defensible-verdict-set hit rate per arm (verdict-set hit rate).
- Full-read rate and mean line share per arm, with lines attributed per tool call.
- Skips by report position and by length bucket.
- Cost, tokens and turns per run per arm.
- Addition activity: firings, what they named, and whether and how the named reports were read afterwards (the baseline arm must show no firings).
- Observed run-to-run and between-case variance, for sizing the next experiment.
- Compactions per run per arm, and decisive facts found per run (a check of each case's unique identifiers in the answer); computed after the runs by private scripts (#106).
- Key-figure errors per run per arm (the task's strict-definition key-figures block checked against each case's numeric model; a regression guard with no vote: the error rate should not rise); computed after the runs by private scripts (#106).
- Hook firings per run (blocks issued by the addition's Stop hook, at most one per run), from the run records' activity lists.

## Merge criterion (#106)

Set before any experiment run (issue #106, comment of 2026-12-18 "Merge criterion, set before any experiment run", which applies the same criterion to this cheap variant, #107). The rule's outcome above is reported as the rule decides it, but the merge decision for this branch is stricter:

1. The rule calls a **Win** on read coverage; and
2. the secondary metric, the defensible-verdict hit rate paired by case, improves with an exact one-sided sign-flip p < 0.05, with no case worse.

The branch merges into `main` only if both hold. With 6 cases, p < 0.05 needs at least 5 of 6 cases improved. If only the first holds, the outcome is recorded as **"coverage win, decision effect not shown"** and the branch does not merge. Unlike experiment 001, this hook does not require reading, so whether coverage rises at all is an open question here.

## Disclosure

The design was informed by a pilot run before this pre-registration: 3 plain-`main` runs and 3 runs of experiment 001's full-read branch on each of two large pilot cases of the same kind. One of those two pilot cases, after its sensors were revised, is in this case set; the other is not. The pilot showed plain `main` reading a small share of each dossier and missing buried facts, and the full-read branch reading nearly all reports at about 7 times the cost per run; this variant tests whether a one-time nudge gets most of that gain more cheaply. The pilot runs are not part of either arm and are not reused. Each case in the set also had a 3-run plain-`main` shakedown (#36) on an earlier `main`; those runs are not experiment runs and are not reused.

This experiment is pre-registered at the same time as experiment 001 (`coverage-read-before-stop`), before 001's baseline starts, so that its baseline arm reuses 001's baseline runs through the rig's baseline reuse (same `main` commit, runner version, case trees, model, effort and Claude Code version).

## Design

- n: 6 cases × 5 runs per case per arm (baseline on `main`, treatment on `exp/002-read-plan`), paired by case. n may grow only at the power re-check, before any treatment run, and is then frozen in FREEZE.md.
- Case-set version: `case_set_version` in ## Parameters above (the single copy): the `rig set-version` hash of `cases/SET` (IDs and their tree hashes). If still pending it is filled in there (#23) before `rig lock`.

## Run line

The same for both arms and every run; rig constants in `rig/runline.py` (#26), so a branch can't change them.

- Model: `claude-sonnet-5-5`
- Effort: `medium`
- Max turns: 300
- Tools: `Read,Bash,Edit,Write,Skill,Task,ToolSearch` (both `--tools` and `--allowedTools`)

```sh
cd {EXPORT} && \
CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 RIG_ADDITION_LOG={EXPORT}.addition-log.jsonl \
claude -p {PROMPT} \
  --model claude-sonnet-5-5 \
  --effort medium \
  --setting-sources project \
  --strict-mcp-config \
  --tools Read,Bash,Edit,Write,Skill,Task,ToolSearch \
  --allowedTools Read,Bash,Edit,Write,Skill,Task,ToolSearch \
  --permission-mode dontAsk \
  --settings '{"sandbox":{"enabled":true,"failIfUnavailable":true,"allowUnsandboxedCommands":false,"filesystem":{"denyRead":["/Users","{EXPORT_ROOT}"],"allowRead":["{EXPORT}"],"denyWrite":["{EXPORT}/.claude","{EXPORT}/CLAUDE.md","{EXPORT}/AGENTS.md","{EXPORT}/TASK.md","{EXPORT}/documents"]}},"permissions":{"blockReadsOutsideWorkingDirectories":true,"blockWritesOutsideWorkingDirectories":true}}' \
  --disallowedTools 'Read(//Users/**)' 'Edit(//Users/**)' 'Write(//Users/**)' 'Edit(/{EXPORT}/.claude/**)' 'Write(/{EXPORT}/.claude/**)' 'Edit(/{EXPORT}/CLAUDE.md)' 'Write(/{EXPORT}/CLAUDE.md)' 'Edit(/{EXPORT}/AGENTS.md)' 'Write(/{EXPORT}/AGENTS.md)' 'Bash(chmod *)' 'Bash(chflags *)' \
  --max-turns 300 \
  --include-hook-events \
  --session-id {SESSION_ID} \
  --output-format stream-json \
  --verbose \
  < /dev/null > {RUN_DIR}/transcript.jsonl 2> {RUN_DIR}/stderr.log
```

- `{EXPORT}`: the run's fresh export, `{EXPORT_ROOT}/<16 hex>`; `{EXPORT_ROOT}` is `/private/tmp/mr`. Both are absolute, so a rule `Edit(/{EXPORT}/...)` reads `//private/tmp/mr/<16 hex>/...` (an absolute path in a permission rule). The command runs with the export as cwd.
- `{PROMPT}`: the contents of the case's `TASK.md`, then `\n\nThe documents folder is {EXPORT}/documents. It holds these files:\n\n{DOCUMENTS}\nWrite your answer to {EXPORT}/out/answer.md.`
- `{DOCUMENTS}`: one line `- <file>\n` per file in the export's `documents/`, sorted by name (#52: under `dontAsk` a compound Bash listing is denied and there is no Glob, so the files are named).
- `{SESSION_ID}`: a fresh UUID per run. `{RUN_DIR}`: the run directory, under the private root.
- Environment: the normal login (no `CLAUDE_CONFIG_DIR`), without the rig's `MUNGER_*` roots, any inherited `CLAUDE*` or `ANTHROPIC_*` variable, `AI_AGENT`, `PWD`/`OLDPWD` or the other run-shaping variables listed in `rig/runline.py` (`ENV_DROP`), plus the two variables shown. `RIG_ADDITION_LOG` sits beside the export, outside it. Stdin is `/dev/null`. No `--no-session-persistence`.
- `--settings` and `--disallowedTools` are #18's verbatim (`{"sandbox":{"enabled":true,"failIfUnavailable":true,"allowUnsandboxedCommands":false,"filesystem":{"denyRead":["/Users"]}}}` and `Read(//Users/**)` `Edit(//Users/**)` `Write(//Users/**)`), plus #26's additions: `denyRead` on the export root with `allowRead` for this run's export only; `denyWrite` on the export's read-only paths; `Edit`/`Write` deny rules on the export's `.claude/**`, `CLAUDE.md` and `AGENTS.md`; `chmod`/`chflags` denied; and `permissions.blockReadsOutsideWorkingDirectories` and `blockWritesOutsideWorkingDirectories`, which keep the (unsandboxed) file tools inside the export.
- Before each run the rig refuses if any parent folder of the export holds a `CLAUDE.md`, `CLAUDE.local.md` or `.claude/`, or if the export root is under `/Users`, a symlink, not owned by the user, or writable by group or others.

## Rule parameters

Fixed in the rig by #11; the same for every experiment.

- Order of outcomes: **Stopped at ceiling**, **Regression**, **Win**, **Not shown**.
- Ceiling: if the baseline's mean read coverage is above 85%, stop with **Stopped at ceiling**; the cases go back for redesign before any treatment run.
- Power: n is sized for power 0.7 to detect a 10-point lift. The 10-point lift only sizes the sample.
- Test: average the runs within each case, take the per-case paired differences (treatment − baseline), and run an exact one-sided sign-flip permutation test over all 2^n flips, α = 0.05. No peeking and no early stopping.
- Win: p < 0.05 and an observed mean lift ≥ 5 points, and no confirmed regression. A Win merges to `main`.
- Stable-read: a report read in ≥ 90% of baseline runs (5 of 5 at 5 runs per case).
- Regression flag: the treatment reads a stable-read report in ≤ 1 of 5 runs.
- Confirmation: each flagged report gets 10 more runs per side and a one-sided Fisher exact test, α = 0.05. The confirmation test uses only the 10 new runs per side (reads vs skips of the flagged report, one-sided: treatment reads less).
- Regression: a confirmed flag. It vetoes the merge even if mean coverage rose.
- Not shown: p ≥ 0.05, or a lift under 5 points, with no confirmed regression. Don't merge; record the estimate and its interval.

## Power re-check method

Miller (2024) Eq. 9 normal approximation (see the `research/experiment-power` branch):

    n = (z_α + z_β)² · (ω² + 2σ²/K) / δ²

with one-sided z_α = 1.645, z_β = 0.524 (power 0.7), δ = 0.10 (the 10-point lift), assumed ω = 0.10 (between-case SD of the lift), σ² measured from the baseline (the mean over cases of each case's sample variance of its run scores) and K = 5 runs per case, rounded up, with a minimum 6 cases. If n exceeds the cases in the baseline, add cases (and run their baselines) until it is met; then n is frozen in FREEZE.md.

## Interval method

The mean lift is reported with a 90% two-sided sign-flip interval by test inversion: a shift is inside the interval when neither one-sided sign-flip test rejects it at α = 0.05. It uses the same exact test as the decision, so the two can't contradict each other.

## Run-handling rules

- The baseline always completes before any treatment run.
- Within an arm, run k of every case finishes before run k+1 starts.
- Regression confirmation runs alternate arms.
- The rig executes up to 3 runs in parallel, keeping the order above.
- Runs judged unclean or infra-failed are discarded and re-run automatically; each discard is logged with its reason and the replacing run's ID.
- Runs that hit max-turns, runs with no verdict and runs where the addition itself failed are scored as they stand.
- Baseline runs are reused only when the harness hash, runner version, per-case tree hash, model, effort and Claude Code version all match, and both arms share one case-set version.
- No extension runs. A promising null comes back as a new experiment with a larger n fixed in advance.
