# PREREG: 006-incentives

Pre-registration for experiment `006-incentives`, written by `rig init` before any baseline run. Rule values and the run line are rendered from the rig's constants (`rig/rule.py`, `rig/stats.py`, `rig/runline.py`), never typed by hand. Fields still pending are marked as such and name the ticket that fills them in; everything is fixed once this file is locked (`rig lock`, #40) and pushed.

- Experiment: `006-incentives`
- Branch: `exp/006-incentives` (the treatment arm)
- Baseline: `main`

## Parameters

The design below in machine-readable form (YAML subset, read by `rig.experiment.parse_prereg`).

```yaml
experiment: "006-incentives"
branch: exp/006-incentives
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
case_set_version: "10fbe65bc0ee804017a0edde22de082c44a2bfd5a123be5e9c6187e959986ff5"
```

## Hypothesis

Adding the incentives subagent, with its pay-map check and paycheck gate, raises the named rate by at least 15 points without lowering defensible verdicts or losing stable reads.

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
- Runs whose collected pay map names the planted risk's party.
- Runs whose collected paychecks file has an entry with finding confirmed that holds a wording of the planted risk's party or detail.
- Lines per hook name in each arm's addition logs.
- The trap-level sign-flip p over the cases' planted risks, marked report-only.

## Design

- n: 3 cases × 5 runs per case per arm (baseline on `main`, treatment on `exp/006-incentives`), paired by case. n is fixed: rule `margin` has no power re-check and no minimum number of cases, so n never grows.
- Case-set version: `case_set_version` in ## Parameters above (the single copy): the `rig set-version` hash of `cases/SET` (IDs and their tree hashes). If still pending it is filled in there (#23) before `rig lock`.

## Harness addition

What `exp/006-incentives` adds to `main` (all under `.claude/`, plus the tests in `tests/hook/test_incentives.py`). `main` already carries the kept read-before-stop hook from experiment 001 and experiment 004's inverter with its hooks; none of those files is edited.

- **The incentives subagent** (`.claude/agents/incentives.md`): a subagent with the tools Read and Write and no research tool. It is told to find what management is paid for, in the documents' own words, in every year the documents cover, and to write `out/paymap.md`: 2 to 5 entries in a fixed format (`metric`: what is paid for, over what period and to whom, and whether it changed; `source`: a document and a word-for-word quote; `pays_for`: the behaviour the measure rewards; `look_for`: the item, note or line of the accounts where that behaviour would show). It does not decide whether anything happened and gives no view on the investment. Its brief is fixed by a hook from the case facts alone (company, as-of date, the file names, the output path), so the main agent's own thesis never reaches it, and the launch is forced into the foreground. Its instructions hold one invented example and no case-specific wording.
- **Path limits:** the subagent may read only under `documents/` and may write only `out/paymap.md`. Nobody else may write that file (the sandbox also denies it to Bash), and the inverter may not read it.
- **Pay-map check:** when the subagent stops, a hook checks the pay map (format, 2 to 5 entries, no empty or placeholder field, each quote word for word in what the subagent read, a metric that is not vague, a `look_for` that names an item as the documents print it). It sends problems back at most 3 times, then lets the stop through and logs what still fails.
- **Paycheck gate:** before the main agent writes `out/answer.md`, a hook requires `out/paychecks.md`, which answers each pay-map entry with `finding: confirmed`, `refuted` or `not found`. The first two need a quoted passage from the main agent's own tool results that is not the entry's own source passage; `not found` needs the documents looked in. It denies the write at most 3 times for a missing or thin file and at most 5 times in all, then lets the write through and logs it. It guards the same write as 004's memo gate, so it asks that gate first and stays silent while that gate would deny; the two limits are counted apart.
- **SessionStart order hint:** a second short note (004's is not edited) giving the order of work (documents, the two subagents in either order, responses and paychecks, then the memo) and the paychecks format.
- **Collected files:** `out/paymap.md` and `out/paychecks.md` are collected with the run and read after the run (the two pay diagnostics above; rig change #185).

Known limits of the addition (from #176 and #180): the pay-map check tests that quotes are real and the fields are specific, not that an entry is the right one; the paycheck gate tests that findings exist and their evidence is real, not that a finding is sound; the memo itself is not checked.

## Fresh baseline

All 15 baseline runs are new runs of this experiment on `main`. No earlier run is reused.

## Disclosures

- **Admission trial and rewrite:** 15 baseline shakedown runs on `main` before this file was written. On the first version of the cases the baseline made the link in 7 of 9 runs (3 of 3, 1 of 3 and 3 of 3 by case). Two cases were then rewritten once so that the pay half is fainter: it is stated once, in the year before it takes effect, and thereafter only named in a table footnote. The other half of the link, the key figures, the verdicts and the accepted wordings were not changed. After the rewrite the baseline made the link in 1 of 3, 1 of 3 (the unchanged case) and 0 of 3. **So this experiment tests whether the addition finds a pay measure the dossier states faintly. When the dossier states it plainly every year, the baseline usually makes the link without help.**
- **Pilot:** 3 treatment runs, one per case, on the final case set and the branch as it is locked here. All 3 were valid and all 3 named the link. No change was made to the branch after the pilot.
- **Self-test and probes:** the rig change that collects the two new files (#185) changed the runner version, so the rig's paid self-test was run again; it passed on the first attempt (4 probe runs). No paid probe run was made while the hooks were built: they first ran live in the pilot.
- **No reuse:** none of the runs above is reused as a baseline or treatment run of this experiment.
- **One template, retrofitted cases:** the three pay passages share one template. The cases are retrofits of experiment 004's cases and keep 004's planted risk and extra corpus, so both arms get the research tool.
- **The subagent's invented example** (a bonus on depots opened) is a count-type measure, and one case's measure is also quantity-based. The independent reviewer found no shared measure or wording between the example and the cases.
- **`retrieved` and `tripwired` mean nothing here.** The link is in the dossier and has no carrying document in the extra corpus, and the responses file answers the inverter, not the pay map. Both diagnostics will read 0 or noise; they are not findings.
- **Who decided:** the design decisions (#175, #176, #177) were made by Claude under the owner's delegation.
- **Who built, ran and reviewed it:** the experiment was built and run by subagents in one session. The rig change (#185) and the addition branch were each independently reviewed before the runs. The branch review found no blockers; its should-fix items are deferred to after the result, so the branch runs exactly as reviewed.
- **Case content:** the cases are fictional and private. The planted links, their wording and the key values stay private.

## Known gaps

- **Naming is not agreeing.** An answer that names the link and then wrongly dismisses it still counts as named.
- **Two mentions count.** The scorer counts an answer in which the pay metric and the footprint both appear, matched as substrings. It does not require a sentence that ties one to the other.
- **The paycheck gate is thin.** It checks that quoted evidence is real and is not the entry's own source, not that it supports the finding. Answering `not found` on every entry passes.
- **Evidence loopholes (review findings, not seen in the pilot).** Evidence can be supplied through Bash output, and `looked_in` accepts files that are not documents.
- **The hint and the gate text tell the agent to carry each pay-map entry and its finding into the memo.** That is the intended mechanism and mirrors 004's, but it means part of any lift is the memo repeating what the gate made the agent write.
- **Possible lean.** The subagent's wording frames pay measures as things that get gamed. The defensible-verdict guard (G2) is the watch for a lean in the verdicts.
- **Reading diagnostics are not comparable arm to arm in one respect.** Read-before-stop counts a report as read when a subagent read it, so the treatment's read counts include the incentives subagent's reads.
- **One case's baseline reading is erratic.** In admission, two of its six baseline runs stopped well short of the full dossier, and its verdict was defensible in 3 of 6. This adds noise to the guards.
- **Three cases, one link each.** The result covers these three cases only.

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
