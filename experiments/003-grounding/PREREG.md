# PREREG: 003-grounding

Pre-registration for experiment `003-grounding`, written by `rig init` before any baseline run. Rule values and the run line are rendered from the rig's constants (`rig/rule.py`, `rig/stats.py`, `rig/runline.py`), never typed by hand. Fields still pending are marked as such and name the ticket that fills them in; everything is fixed once this file is locked (`rig lock`, #40) and pushed.

- Experiment: `003-grounding`
- Branch: `exp/003-grounding` (the treatment arm)
- Baseline: `main`

## Parameters

The design below in machine-readable form (YAML subset, read by `rig.experiment.parse_prereg`).

```yaml
experiment: "003-grounding"
branch: exp/003-grounding
baseline: main
metric: trap_correct
direction: up
rule: margin
guards:
  - key_figure_errors
  - defensible_verdicts
  - stable_read
  - cost
cases: 3
runs_per_case: 5
case_set_version: dbcf782c902edb43492923d8cc9296cd03691668a53eee3e54ae7789abbed867
```

## Hypothesis

Adding the grounding Stop hook (frozen detector, tag 003-detector-freeze), which has the agent keep a working ledger of each key figure's formula inputs and blocks the stop while an input is ungrounded, raises the trap-correct rate on primary grounding traps by at least 15 points, without raising non-trap key-figure errors, lowering defensible verdicts or losing stable reads.

## Target metric and direction

- Metric: `trap_correct` (trap-correct rate: correct primary traps ÷ primary traps in a run, where a primary trap is an omitted or misattributed trap in the case's answer key and each counts once; a trap is correct when every figure it targets is right in the first `yaml key_figures` block of the run's answer; a run with no block is scored, with no trap correct; stale traps are reported but don't count; a case's score is the mean over its runs)
- Direction: up (the treatment is expected to raise it)
- Margin: a Win needs a mean lift of at least 15 points and the other conditions under ## Rule parameters. No significance test has a vote.

## Guards

Counts are per case, summed over its 5 runs per arm.

- G1 `key_figure_errors`: non-trap key-figure errors: the key figures in the case's answer key that no trap targets (stale traps' figures included) and that are not right in the run's first `yaml key_figures` block. Blank, missing or unparsable is an error, and so is `n/a` for a figure the key gives a value for; a run with no block has every such figure wrong. Veto if in any case the treatment's errors exceed the baseline's by ≥ 2.
- G2 `defensible_verdicts`: defensible verdicts: runs whose verdict is in the case's defensible set (a missing or invalid verdict is not). Veto if in any case the treatment's count is below the baseline's by ≥ 2.
- G3 `stable_read`: #11's stable-read rule, unchanged (## Rule parameters).
- G4 `cost`: cost, tokens and turns per run per arm. Flagged when the treatment's median cost per run is more than 50% above the baseline's; no flag when either median is unknown or the baseline's is 0. Flagged only, no veto.

## Pre-registered diagnostics

Reported for both arms; none has a vote in the outcome.

- Per-case and per-trap trap-correct rates for both arms.
- The mean lift and the share of the baseline's missed trap-runs fixed.
- The bait-taken rate per arm.
- The trap-level sign-flip p, marked report-only.
- Stale-trap outcomes.
- G1-G4 counts per case per arm.
- Per trap: not caught, caught and fixed, or caught and not fixed by the grounding hook.
- Hook blocks per run, and the runs that ended at the hook's block limit or at the shared block cap.
- Runs whose answer had no key_figures block.
- Defensible-verdict-set hit rate per arm (verdict-set hit rate).
- Full-read rate and mean line share per arm, with lines attributed per tool call.
- Skips by report position and by length bucket.
- Cost, tokens and turns per run per arm.
- Addition activity: firings, what they named, and whether and how the named reports were read afterwards (the baseline arm must show no firings).
- Observed run-to-run and between-case variance, for sizing the next experiment.
- Compactions per run per arm, and decisive facts found per run (a check of each case's unique identifiers in the answer); computed after the runs by private scripts (#106).

## Design

- n: 3 cases × 5 runs per case per arm (baseline on `main`, treatment on `exp/003-grounding`), paired by case. n is fixed: rule `margin` has no power re-check and no minimum number of cases, so n never grows.
- Case-set version: `case_set_version` in ## Parameters above (the single copy): the `rig set-version` hash of `cases/SET` (IDs and their tree hashes). If still pending it is filled in there (#23) before `rig lock`.

## Harness addition

- **The grounding Stop hook** (`.claude/hooks/grounding.py`, run alongside the kept read-before-stop hook from `.claude/settings.json`). The agent keeps a **working ledger** in `out/working.md`, beside its answer: the year it takes as year Y, then one line per input of each key figure's formula (figure, input, value, source report, period). At stop, the hook checks each of the 10 key figures deterministically, with no LLM: every input is present, the inputs reproduce the figure, and each input's value appears in a read passage about the same company, metric and period (no underlying, adjusted, peer, interim or segment figure). It blocks at most 3 times on its own count, lists each failing input with a plain reason, and warns that writing `n/a` to dodge a check counts against the answer. At its limit it allows the stop and logs what still fails. Claude Code caps consecutive Stop-hook blocks at 8, shared by both hooks (#111).
- **Frozen detector:** tag `003-detector-freeze` (`4179233`). The hook file's sha256 is `0ca07d2b69c2c63180c5a961fb33d6fdc557925dea3c6d5b4f1a86682024fdf8`, and the treatment branch carries it byte for byte (#129). Its rule lists (INPUTS, EXCLUDE, DISQUALIFY) were frozen after the 7-run pilot and before the trap bait was written (#124), by a writer blind to them. Any change to the hook is a new freeze and must be disclosed.

## Fresh baseline

All 15 baseline runs are new runs of this experiment on `main`. No earlier run is reused: no earlier experiment ran these cases, and the admission-trial runs below are shakedown runs, not experiment runs.

## Disclosures

- **Admission trial** (#128): 9 shakedown runs on `main` (`6930be8`), 3 per case, before this file was written. All 3 cases were admitted: each case's omitted trap was taken (a number given for a figure the dossier omits) in 3, 3 and 2 of its 3 runs. **No misattributed bait was taken in any of the 18 misattributed trap-runs.** Baseline trap-correct was 0.67 in 8 runs and 1.00 in 1. So any lift can in practice come only from the omitted traps, 3 of the 9 primary traps. These runs are not reused as baseline, because admission selects cases where bait was taken.
- **Omitted traps:** any number given for an omitted figure counts as **bait taken**, not only the planted bait value (#118, settled by the owner on #128). The trap-correct rate is the same under either reading.
- **Hook pilot** (#122, #123): 7 runs of the hook on the three source cases before they had traps (3 on C01, 4 on C02 and C03). There were 3 false blocks out of 70 correct figures, all from one bug (a `-` nil ledger value), fixed in `4179233` before the freeze. The rule lists caused no false block. On synthetic planted traps the prototype blocked 51 of 54, and none of 18 honest ledgers.
- **Case content:** the cases are fictional and private. Trap ids and kinds (O, M, S) follow #118's catalogue; values, bait and case text stay private.

## Known gaps

- **Rejection is untested on real runs.** The hook's rejection rules were tested only on synthetic traps. No real run with planted traps went through the hook before the freeze.
- **Qualifying prose not on the lists passes.** A figure whose passage is qualified in words the DISQUALIFY and EXCLUDE lists don't name (the 3 prototype misses of 54 were of this kind) is treated as grounded.
- **Stale traps pass by design.** A superseded figure is still grounded in a real passage, so the hook isn't graded on stale traps. They are reported separately.
- **Hook evidence diagnostics** (per-trap caught/fixed, runs ending at the hook's limit or the shared cap) need the hook's log format. The rig adds them before `final` runs (#138). They have no vote.

## Accepted deviations from the trap catalogue

The owner accepted these deviations from #118's catalogue on #124:

1. O1 makes only the 12-year cumulative FCF figure `n/a`. The 12-year average ROIC stays computable, because the dropped year's income statement and balance sheet survive as comparatives in the next year's accounts.
2. O1 drops the year Y−11 accounts, chosen per case so that no case loses its hiding report.
3. M4 uses a post-year-end IAS 19 deficit from the next year's announcements, because a first-half figure can't exist before the as-of date.
4. Each bait clears the looser of the scorer's tolerance (max(2%, 0.5 points for `_pct` figures)) and 0.5%.
5. "No two traps share a figure or a figure that feeds another" is applied at key-figure level. S1 lowers cash and equity equally, so ROIC is unchanged.
6. Trap placement was forced by M2, since only one case has a year-Y exceptional charge.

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

Rule `margin`, fixed in the rig by #115; the same for every experiment that names it.

- Order of outcomes: **Stopped at ceiling**, **Regression**, **Win**, **Not shown**.
- Ceiling: if the baseline's mean `trap_correct` is above 85%, a 15-point lift is out of reach: stop with **Stopped at ceiling** before any treatment run.
- No power re-check and no significance test with a vote.
- Missed trap-run: a primary trap that is not correct in one run, counted over every case's runs in an arm.
- Win: all of (1) a mean lift of at least 15 points (the mean over cases of treatment − baseline case scores); (2) the treatment fixes at least 50% of the baseline's missed trap-runs (baseline missed trap-runs − treatment missed trap-runs ≥ 50% of the baseline's); (3) no case's treatment score is lower than its baseline score; (4) no veto. A Win merges to `main`.
- Vetoes: G1 and G2 veto directly at the thresholds under ## Guards, with no confirmation runs; G3 vetoes on a confirmed flag (below); G4 never vetoes.
- Stable-read: a report read in ≥ 90% of baseline runs (5 of 5 at 5 runs per case).
- Regression flag: the treatment reads a stable-read report in ≤ 1 of 5 runs.
- Confirmation: each flagged report gets 10 more runs per side and a one-sided Fisher exact test, α = 0.05. The confirmation test uses only the 10 new runs per side (reads vs skips of the flagged report, one-sided: treatment reads less).
- Regression: any veto. It vetoes the merge even if the target metric rose; RESULT.md names the guards that fired.
- Not shown: anything else, with no veto. Don't merge; there are no extension runs.
- Reported with no vote: a trap-level exact one-sided sign-flip test: take each primary trap's run-averaged difference (treatment − baseline) and run all 2^k flips of the k traps whose difference is not zero (ties drop out); the inference covers these traps only.

## Run-handling rules

- The baseline always completes before any treatment run.
- Within an arm, run k of every case finishes before run k+1 starts.
- Regression confirmation runs alternate arms.
- The rig executes up to 3 runs in parallel, keeping the order above.
- Runs judged unclean or infra-failed are discarded and re-run automatically; each discard is logged with its reason and the replacing run's ID.
- Runs that hit max-turns, runs with no verdict and runs where the addition itself failed are scored as they stand.
- Baseline runs are reused only when the harness hash, runner version, per-case tree hash, model, effort and Claude Code version all match, and both arms share one case-set version.
- No extension runs. A promising null comes back as a new experiment with a larger n fixed in advance.
