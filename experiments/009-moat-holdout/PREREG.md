# PREREG: 009-moat-holdout

Pre-registration for experiment `009-moat-holdout`, written by `rig init` before any baseline run. Rule values and the run line are rendered from the rig's constants (`rig/rule.py`, `rig/stats.py`, `rig/runline.py`), never typed by hand. Fields still pending are marked as such and name the ticket that fills them in; everything is fixed once this file is locked (`rig lock`, #40) and pushed.

- Experiment: `009-moat-holdout`
- Branch: `exp/009-moat-holdout` (the treatment arm)
- Baseline: `main`

## Parameters

The design below in machine-readable form (YAML subset, read by `rig.experiment.parse_prereg`).

```yaml
experiment: "009-moat-holdout"
branch: exp/009-moat-holdout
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
case_set_version: ecb1a9c754071a6b65b58cd4dab8f238803ee281f538d6ae28d607d555d731a7
```

## Hypothesis

On three companies it was never tuned on, the moat durability subagent of experiment 008, unchanged, with its moat-map check and moatchecks gate raises the named rate of a planted durability weakness by at least 15 points without lowering defensible verdicts, increasing key-figure errors or losing stable reads.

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
- Runs whose collected moat map names the planted risk's party.
- Runs whose collected moatchecks file has an entry with finding fragile that holds a wording of the planted risk's party or detail.
- Lines per hook name in each arm's addition logs.
- The trap-level sign-flip p over the cases' planted risks, marked report-only.

## Design

- n: 3 cases × 5 runs per case per arm (baseline on `main`, treatment on `exp/009-moat-holdout`), paired by case. n is fixed: rule `margin` has no power re-check and no minimum number of cases, so n never grows.
- Case-set version: `case_set_version` in ## Parameters above (the single copy): the `rig set-version` hash of `cases/SET` (IDs and their tree hashes). If still pending it is filled in there (#23) before `rig lock`.

## Harness addition

What `exp/009-moat-holdout` adds to `main` (all under `.claude/`, plus the tests in `tests/hook/test_moat.py`). `main` already carries read-before-stop (001), the inverter (004) and the incentives subagent (006) with their hooks.

- **The moat subagent** (`.claude/agents/moat.md`): tools Read, Write and the research tool. It tests whether the company's claimed advantages will last ten years, on four axes (`assertion_vs_numbers`, `surplus_capture`, `industry_change`, `key_person`), and writes `out/moatmap.md`: 2 to 5 entries, each with the claim, the axis, word-for-word sources, a stress test and what to look for. It gives no view on value or verdict. Its brief is fixed by a hook from the case facts alone.
- **Path limits:** it reads only under `documents/` and writes only `out/moatmap.md`; nobody else may write that file.
- **Moat-map check:** when the subagent stops, a hook checks the format, the quotes and the fields, and sends problems back at most 3 times.
- **Moatchecks gate:** before the main agent writes `out/answer.md`, a hook requires `out/moatchecks.md`, which answers each entry with `fragile`, `durable` or `not found` and evidence. It has denial limits, after which the write goes through and is logged. It runs inside the shared answer gate with 004's and 006's.
- **SessionStart order hint:** gives the order of work and the moatchecks format.

Every file under `.claude/` is identical to experiment 008's treatment (`exp/008-moat`). Nothing in it was changed after seeing these cases, and nothing will be.

## Fresh baseline

All 15 baseline runs are new runs of this experiment on `main`. No earlier run is reused.

## Disclosures

- **Why this experiment exists.** Experiment 008 was a Win at the smallest count that passes (0 of 15 to 8 of 15), on three cases the agent had been tuned on. The owner held the merge until the unchanged agent had been tested on new companies.
- **New companies, blind authors.** The three companies were used in experiments 001 and 007 and never with this agent. Each planted weakness and its 25 outside articles were written by a separate author who was told not to open the agent, its hooks, or 008's cases, keys and results. The three reported opening none of it; one saw the names of 008's output files in the rig's code. The brief did ask for the same kind of plant as 008's: one half in the company's documents, one in an outside article, faint but fair.
- **One plant resembles 008's.** Its theme (a shared standard that lowers the cost of switching) is close to two of 008's plants. The author reached it unprompted. The other two themes are new.
- **The baseline is much higher here.** In admission (3 baseline runs per case) it named the weakness in 6 of 9 runs: 3 of 3, 1 of 3 and 2 of 3, against 1 of 9 on 008's final cases. 008's were rewritten until the baseline stopped naming them. **These were not rewritten,** so this experiment asks what the addition adds to weaknesses the baseline often finds.
- **There is little room on one case.** With that baseline a case at 5 of 5 can only hurt the outcome. By simulation from rates near the admission figures, before any scored run: an addition that names the weakness in about 9 of 10 runs on every case gives a Win about 67% of the time, one that names it in 6 to 9 of 10 about 31%, and one with no effect about 7%. A Not shown is therefore weak evidence against a modest benefit.
- **One key was widened before the lock.** One admission memo made the point in words the key lacked. Twenty wordings were added and that case went from 2 of 3 to 3 of 3. This raises the baseline. No earlier answer on these companies (39 checked) scores under the final keys.
- **Two things were fixed from 008.** The detail half of each key now needs something from the outside article or its subject, not from the company's documents alone. And the keys hold the ten key figures, so G1 has something to check.
- **One verdict set was widened before any run,** from buy alone to buy or pass, as experiment 007 did for the same company: its fair value is about its price, and all 9 earlier runs on it said pass.
- **Crowding-out is not measured.** These cases do not carry 004's or 006's plants.
- **Self-test:** passed for this runner version before any run.
- **Who decided and built it:** the design, the checks and this file are Claude's, under the owner's instruction to hold 008 and test on new companies. Not independently reviewed.
- **Case content:** the cases are fictional and private.

## Known gaps

- **Naming is not agreeing.** A memo that names the weakness and dismisses it still counts.
- **Two mentions count.** The scorer does not require one sentence that joins the two halves.
- **One key accepts the idea as well as the article.** On one case a memo could name the outside half from general knowledge without finding the article. The retrieved rate shows which.
- **The mechanism writes part of its own score.** The gate and the hint tell the agent to carry each entry into the memo.
- **No case has buy as its only defensible verdict,** so G2 cannot see a lean from buy to pass on the case where both are defensible. The verdict spread is reported.
- **Three cases, one weakness each.**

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
