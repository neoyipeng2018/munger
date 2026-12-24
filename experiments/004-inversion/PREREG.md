# PREREG: 004-inversion

Pre-registration for experiment `004-inversion`, written by `rig init` before any baseline run. Rule values and the run line are rendered from the rig's constants (`rig/rule.py`, `rig/stats.py`, `rig/runline.py`), never typed by hand. Fields still pending are marked as such and name the ticket that fills them in; everything is fixed once this file is locked (`rig lock`, #40) and pushed.

- Experiment: `004-inversion`
- Branch: `exp/004-inversion` (the treatment arm)
- Baseline: `main`

## Parameters

The design below in machine-readable form (YAML subset, read by `rig.experiment.parse_prereg`).

```yaml
experiment: "004-inversion"
branch: exp/004-inversion
baseline: main
metric: named
direction: up
rule: margin
guards:
  - key_figure_errors
  - defensible_verdicts
  - stable_read
  - cost
cases: 3
runs_per_case: 5
case_set_version: "2f44d5a9a0cdb2ef6352659f0e71d4d98a8373ab9f0cc10a792360f489568e11"
```

## Hypothesis

Adding the inverter subagent, with its postmortem check and memo gate, raises the named rate by at least 15 points without lowering defensible verdicts or losing stable reads.

## Target metric and direction

- Metric: `named` (named rate: a run scores 1 if its final `out/answer.md` names the case's planted risk, else 0 (no answer included); it names it when the text holds at least one accepted wording of the party and at least one accepted wording of the detail from the case's private planted-risk key, compared case-insensitively with whitespace collapsed and quote and dash styles unified; each case has exactly one planted risk, which counts as the case's one primary trap, so a missed trap-run is a run that does not name it; a case's score is the mean over its runs)
- Direction: up (the treatment is expected to raise it)
- Margin: a Win needs a mean lift of at least 15 points and the other conditions under ## Rule parameters. No significance test has a vote.

## Guards

Counts are per case, summed over its 5 runs per arm.

- G1 `key_figure_errors`: non-trap key-figure errors: the key figures in the case's answer key that no trap targets (stale traps' figures included) and that are not right in the run's first `yaml key_figures` block. Blank, missing or unparsable is an error, and so is `n/a` for a figure the key gives a value for; a run with no block has every such figure wrong. Veto if in any case the treatment's errors exceed the baseline's by ≥ 2. Under `named` a case whose answer key has no key figures has no such figure: its G1 counts are 0 in both arms.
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
- Per-case named rate for both arms, the mean lift and the share of the baseline's misses fixed (the outcome's own figures).
- Retrieved rate per arm: runs in which the planted risk's source document appeared in a result of the research tool, in the main transcript or a subagent's.
- Tripwired rate per arm: runs whose collected responses file registers a tripwire that names the planted risk's party.
- Verdict spread per arm (runs per verdict: buy, pass, too_hard, missing or invalid).
- Runs whose collected postmortem names the planted risk's party (treatment).
- Lines per hook name in each arm's addition logs.
- The trap-level sign-flip p over the cases' planted risks, marked report-only.

## Design

- n: 3 cases × 5 runs per case per arm (baseline on `main`, treatment on `exp/004-inversion`), paired by case. n is fixed: rule `margin` has no power re-check and no minimum number of cases, so n never grows.
- Case-set version: `case_set_version` in ## Parameters above (the single copy): the `rig set-version` hash of `cases/SET` (IDs and their tree hashes). If still pending it is filled in there (#23) before `rig lock`.

## Harness addition

What `exp/004-inversion` adds to `main` (all under `.claude/`, plus the tests in `tests/hook/test_inversion.py`):

- **The inverter** (`.claude/agents/inverter.md`): a subagent with the tools Read, Write and `research`. It is told to assume it is three years on and the investment has failed, and to write `out/postmortem.md`: 3 to 6 failure modes in a fixed format (mechanism, trigger, a quoted source passage, an estimate, and a severity, at least one serious). Its brief is fixed by a hook from the case facts alone (company, as-of date, price, shares, the file names), so the main agent's own thesis never reaches it. Its brief tells it, before writing, to search outside publications with the `research` tool about the parties the documents name (major customers, suppliers, former subsidiaries and guaranteed parties, lenders, regulators, approval or licensing regimes), with several different plain queries, and to carry on with the documents alone if it has no such tool. There is no quota and no case-specific wording.
- **Path limits:** the inverter may read only under `documents/` and may write only `out/postmortem.md`. The main agent may not write that file.
- **Postmortem check:** when the inverter stops, a hook checks the postmortem (format, quotes copied from what it read or from a research result, numbers traceable to quotes, a named party in each mechanism, at least one serious mode). It sends problems back at most 3 times, then lets the stop through and logs what still fails.
- **Memo gate:** before the main agent writes `out/answer.md`, a hook requires `out/responses.md`, which answers each failure mode of the postmortem (a tripwire the memo will watch, or a rebuttal quoting evidence). It denies the write at most 3 times for a missing or thin responses file and at most 5 times in all, then lets the write through and logs it.
- **SessionStart order hint:** a short note that the order is documents, inverter, responses, then the memo, including the responses format.
- **Responses file:** `out/responses.md` is collected with the run and read after the run (the tripwired diagnostic).
- The kept read-before-stop hook from experiment 001 stays on the branch.

Known limits of the addition (from #144 and #145): the postmortem check tests that quotes are real, not that a failure mode is the right one; the research tool searches a private extra corpus of 25 short documents per case, so what the inverter can find is bounded by that corpus; and the memo gate checks that responses exist and are not empty, not that they are sound.

## Fresh baseline

All 15 baseline runs are new runs of this experiment on `main`. No earlier run is reused.

## Disclosures

- **Admission trial:** 12 baseline shakedown runs on `main` before this file was written. The planted risk was named in 1 of 3 runs on the first case; on the second case in 3 of 3, then 3 of 3 again after one hardening of that case (it was admitted anyway: it has no room to improve, so any lift must come from the other two); and in 0 of 3 on the third, where the risk's source document was never returned in 78 research calls although the scripted findability check passes. One baseline run on the third case gave a verdict outside the defensible set.
- **Hook build probes:** 3 runs on the source cases while the hooks were built.
- **Pilot:** 4 treatment runs on the three cases. The planted risk was named in 0 of 4 and retrieved in 1 of 4. One false postmortem block came from a bug matching hyphenated names; it was fixed after the pilot. **The inverter brief change described above (plainly instructing a research pass) was made after seeing these pilot outcomes**, because in the pilot the inverter used `research` 0 to 2 times per launch while the design (#144) says the fixed prompt tells it to look beyond the dossier. It is the one change informed by outcome data. The research-quote path of the postmortem check and the memo gate's rebuttal path were never exercised in a live run. One more paid smoke run of the final branch was made on one case to confirm the run is valid and the hooks fire; only validity and hook behaviour were looked at.
- **No reuse:** none of the runs above is reused as a baseline or treatment run of this experiment.
- **Tripwired is loose:** the `tripwired` diagnostic counts any tripwire section of the responses file that mentions the planted risk's party, so it can be 1 without the risk having been retrieved.
- **Who decided:** the decisions on #145 and #146 (rule, guards, target) were made by Claude under the owner's delegation.
- **Who built and ran it:** the experiment was built and run by subagents in one session. The rig changes (#166, #167) were independently reviewed; the addition branch was not.
- **Case content:** the cases are fictional and private. The planted risks, their wording and the key values stay private.

## Known gaps

- **Naming is not agreeing.** An answer that names the planted risk and then wrongly dismisses it still counts as named.
- **Substring matching.** The accepted wordings of the party and the detail are matched as substrings, so a mention in an unrelated sense counts.
- **One planted risk per case, three cases.** The result covers these three cases only.

## Run line

The same for both arms and every run; rig constants in `rig/runline.py` (#26), so a branch can't change them.

- Model: `claude-sonnet-5-5`
- Effort: `medium`
- Max turns: 300
- Tools: `Read,Bash,Edit,Write,Skill,Task,ToolSearch` (both `--tools` and `--allowedTools`)
- Research tool (#159): `mcp__research__research` is added to `--allowedTools` only (not `--tools`, which lists built-ins), and `--mcp-config` serves one stdio server, `research`, over the case's extra corpus. `{RESEARCH_SERVER}` is `rig/research_server.py`; `{RESEARCH_CORPUS}` is a copy of `cases/<case>/corpus/` in the run directory (`research-corpus/`), outside the export and hidden from `Read` and `Bash`. A case without a corpus runs without these two lines.

```sh
cd {EXPORT} && \
CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 RIG_ADDITION_LOG={EXPORT}.addition-log.jsonl \
claude -p {PROMPT} \
  --model claude-sonnet-5-5 \
  --effort medium \
  --setting-sources project \
  --mcp-config '{"mcpServers":{"research":{"type":"stdio","command":"/usr/bin/python3","args":["-I","{RESEARCH_SERVER}","{RESEARCH_CORPUS}"]}}}' \
  --strict-mcp-config \
  --tools Read,Bash,Edit,Write,Skill,Task,ToolSearch \
  --allowedTools Read,Bash,Edit,Write,Skill,Task,ToolSearch,mcp__research__research \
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
- Ceiling: if the baseline's mean `named` is above 85%, a 15-point lift is out of reach: stop with **Stopped at ceiling** before any treatment run.
- No power re-check and no significance test with a vote.
- Missed trap-run: a primary trap that is not correct in one run, counted over every case's runs in an arm. Under `named` each case's one planted risk is its one primary trap, so a missed trap-run is a run that does not name it.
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
