# Harness coverage matrix

Every option named in *Agent harness framework* (Dec 12, 2026), mapped to this effort: a headless agent **judging** one fictional **case** and writing a verdict, scored against a private **answer key**.

The rows are grouped by **stage**: where in judging a verdict goes wrong. Each stage names the **target metric** its rows are expected to move. The framework's own categories survive as the **Lever** column, so every option can still be traced back to it. Terms are defined in [CONTEXT.md](CONTEXT.md).

| Stage | Goes wrong when | Target metric |
|---|---|---|
| Reading | reports that matter are never read | read coverage |
| Grounding | a key figure is not tied to a read passage about the same company, metric and period (trap bait taken) | trap-correct rate |
| Calculation | a derived key figure is wrong though its inputs were available | non-trap key-figure errors, down (guard G1's count; it also counts stale-trap figures) |
| Reasoning | the lenses, the price-implied expectation or inversion are skipped | named rate (a planted risk named in the answer) for rows with an extra corpus; must-notice items hit for the rest (*not yet scored by the rig*) |
| Verdict | the verdict is not defensible or not in the required form | defensible-verdict rate |

## Status

A row's status follows its lifecycle:

- **Candidate**: not yet tested.
- **Exp NNN**: pre-registered or running as experiment NNN.
- Then exactly one outcome:
  - **Win**, tagged *compensating*, *per-model setting* or *durable* when merged.
  - **Not shown**: not merged. It may return as a new experiment.
  - **Regression**: a guard vetoed it. Not merged.
  - **Abandoned**: stopped before a result, with the reason recorded.
  - **Kept by owner**: merged by the owner without a Win from the rule (see CONTEXT.md). Tagged like a Win.
- **Integrity**: always on and never ablated (see below).

The Result column holds the line `rig final` prints (`HARNESS_COVERAGE.md Result column: …`), with a link to the experiment's RESULT. Where `final` never ran, the cell is handwritten and says so.

## Integrity (always on)

See **Integrity** in CONTEXT.md.

| Row | Lever | Concrete form |
|---|---|---|
| Specs and tickets | Context | `TASK.md` comes with every case |
| Seed data | Tools | The case dossiers are the seed data |
| Hook: block a tool call | Gate | Deny reads of the answer key and deny web access |
| Permission allow/deny lists | Gate | Same integrity rules as above, enforced through settings |
| Sandboxing | Gate | No network, writes allowed only under `out/` |
| Research tool | Tools | A case with an extra corpus gets the `research` tool in every arm, so the arms differ only in the addition |

## Reading → read coverage

Read-before-stop was fixed after experiment 006 not to count context-compaction summaries as earlier blocks (#192), so the harness hash differs from the frozen 001, 004 and 006 harnesses. The earlier results were measured before this fix and have not been re-measured.

| Row | Lever | Concrete form | Status | Result |
|---|---|---|---|---|
| Hook: read before stop | Gate | Stop hook that blocks (at most 3 times) until each dossier report's last line has appeared in a tool result, naming the unread reports | Kept by owner (compensating), Exp 001 | *Handwritten: `rig final` never ran.* Stopped early on six ~400k-word dossiers, merged on the evidence so far ([RESULT](experiments/001-read-before-stop/RESULT.md), #106): defensible verdicts 6/30 on plain main, 9/9 with the hook (pilot plus treatment). Compensating: Sonnet at medium effort skims large dossiers |
| Hook: read plan | Gate | Stop hook that blocks once and lists the unread reports by year and document type, without requiring full reading | Abandoned, Exp 002 | No treatment runs: read-before-stop reached `main` first, and a cheaper way to force reading has nothing to add on top of it ([RESULT](experiments/002-read-plan/RESULT.md), PR #107 closed) |
| Per-directory rules | Context | `cases/CLAUDE.md` on how to read a dossier (dates, as-of discipline). Secondary: stale traps | Candidate | |
| Plan then implement | Orchestration | Write an analysis plan (questions to answer) before reading in depth | Candidate | |
| Subagents per document | Orchestration | One subagent per report or report group, with a synthesis step | Candidate | |
| Progress files | Memory | Notes file kept during the run. Only meaningful on a case large enough to force compaction | Candidate | |
| Handoff docs | Memory | A two-session case: read and take notes, then judge from the notes. Secondary: grounding | Candidate | |

## Grounding → trap-correct rate

| Row | Lever | Concrete form | Status | Result |
|---|---|---|---|---|
| Hook: grounding before stop | Gate + Feedback | Stop hook that has the agent keep a **working ledger** of each key figure's formula inputs and blocks the stop while an input is ungrounded | Regression, Exp 003 (not merged, on `exp/003-grounding`) | **Regression**: +28.9 points of trap-correct rate, 13 of 13 baseline missed trap-runs fixed, guards fired: defensible_verdicts, stable_read, n = 3 cases x 5 runs per arm, 2 treatment slot resets ([003-grounding](https://github.com/neoyipeng2018/munger/blob/exp/003-grounding/experiments/003-grounding/RESULT.md)) |
| Linters / custom lint rules | Feedback | Verdict lint: every cited figure must appear in the dossier. Secondary (Reasoning): the price-implied expectation must be stated, no unhedged forecasts. Error messages are written for the agent | Candidate | |
| Read-only DB probes | Tools | Financials in SQLite with a read-only query tool | Candidate | |

## Calculation → non-trap key-figure errors

| Row | Lever | Concrete form | Status | Result |
|---|---|---|---|---|
| CLI scripts / make targets | Tools | `ratios` script that computes ROIC, EV/EBIT and earnings yield from `financials.csv` | Candidate | |
| Glossary | Context | Financial definitions (ROIC, earnings yield, roundabout ratio) the agent can read | Candidate | |
| Unit / integration / e2e tests | Feedback | Numeric fact-check that recomputes the ratios the verdict cites and compares them with `financials.csv` | Candidate | |

## Reasoning → must-notice items

Rows other than the inverter, the incentives subagent and the moat subagent are **not queued** until the rig scores must-notice answer items. Those three rows were scored on the planted-risk named rate instead.

The inverter's hooks were hardened after experiment 004 (#170), so the harness hash differs from the frozen 004 harness. After experiment 006, the two PreToolUse gates on `out/answer.md` (`inversion.py` and `incentives.py`) were unified behind `.claude/hooks/answer_gate.py` so they run sequentially in one process instead of side by side with a dry-run subprocess; the Win results were measured on the frozen versions and have not been re-measured.

| Row | Lever | Concrete form | Status | Result |
|---|---|---|---|---|
| CLAUDE.md / AGENTS.md | Context | Analysis guidance: apply the lenses, state what the price implies, invert | Candidate | |
| Skills | Context | One skill per lens (Munger/Buffett, Greenblatt/Spitznagel) | Candidate | |
| Subagents per lens | Orchestration | One subagent per lens, with a synthesis step | Candidate | |
| Inverter subagent before the memo | Orchestration + Gate | Fresh-context `inverter` subagent with Read, Write and research writes a sourced postmortem before the memo; a SubagentStop check rejects vague or unsourced failure modes; a PreToolUse gate holds the memo until each serious failure mode has a sourced rebuttal or a tripwire | Win (compensating), Exp 004 | **Win**: +40.0 points of named rate, 6 of 12 baseline missed trap-runs fixed, guards fired: none, n = 3 cases x 5 runs per arm, 3 treatment slot resets ([004-inversion](experiments/004-inversion/RESULT.md)) |
| Incentives subagent before the memo | Orchestration + Gate | Fresh-context `incentives` subagent with Read and Write maps what management is paid for and where each incentive would show in the accounts (the **pay map**); a SubagentStop check rejects unsourced or vague entries; a PreToolUse gate holds the memo until the main agent has recorded a finding on each entry | Win (compensating), Exp 006. Merged by the owner's decision after a 20-run settling check on whether it crowds out the inverter read **unclear** (004's planted risk named in 5 of 10 baseline runs and 3 of 10 with the addition; 5 of 10 in each arm by reading the memos). The hooks were hardened after the result (review findings; behaviour of a normal run unchanged in 3 smoke runs). To watch: the main agent makes about a third fewer research calls of its own and leaves about three governance reports per run to the subagent | **Win**: +73.3 points of named rate, 11 of 11 baseline missed trap-runs fixed, guards fired: none, n = 3 cases x 5 runs per arm ([006-incentives](experiments/006-incentives/RESULT.md)). The cases have room only because the pay measure is stated faintly: stated plainly every year, the baseline linked it in 7 of 9 admission runs. Settling check: [SETTLING](experiments/006-incentives/SETTLING.md) |
| Moat subagent before the memo | Orchestration + Gate | Fresh-context `moat` subagent with Read, Write and research maps what could wear down the company's advantage over ten years (the **moat map**); a SubagentStop check rejects unsourced or vague entries; a PreToolUse gate holds the memo until the main agent has recorded a finding on each entry | Win (compensating), Exp 008, at the smallest count that passes. **Not merged**: the owner holds it until experiment 009 has tested the unchanged agent on new companies, because it was tuned on the same three cases. No crowding-out of 004 or 006 shown. To watch: 48 of 60 findings were `fragile`, and 5 of the 13 weaknesses the map held did not reach the memo | **Win**: +53.3 points of named rate, 8 of 15 baseline missed trap-runs fixed, guards fired: none, n = 3 cases x 5 runs per arm, 3 treatment slot resets ([008-moat](experiments/008-moat/RESULT.md)) |
| Reviewer subagent | Feedback | Inversion/red-team reviewer that argues against the draft verdict | Candidate | |
| Cross-case lessons file | Memory | Lessons from earlier cases. Score it only on a held-out split to avoid contamination | Candidate | |

## Verdict → defensible-verdict rate

| Row | Lever | Concrete form | Status | Result |
|---|---|---|---|---|
| Templates | Context | Verdict template with required sections | Candidate | |
| Reference examples | Context | One worked verdict on a separate, held-out case. Leakage risk: never reuse a scored case | Candidate | |
| Types / schema | Feedback | Verdict front-matter (rating, fair value, confidence) checked against a schema | Candidate | |
| Evals | Feedback | A self-check rubric the agent can run (generic, never the answer key). The real eval stays with the experimenters | Candidate | |

## Delivery and settings

These rows test *how* something is delivered, or sweep a setting. They don't add a capability. A delivery row is queued only once the row it re-delivers has a Win, and its target is that row's target. A sweep targets every stage metric plus cost per completed run.

| Row | Lever | Concrete form | Re-delivers | Status | Result |
|---|---|---|---|---|---|
| MCP servers | Tools | The `ratios` calculator served over MCP, compared with CLI delivery | CLI scripts / make targets | Candidate | |
| Slash commands | Orchestration | `/judge` packaging the workflow, compared with the same steps written as CLAUDE.md prose | CLAUDE.md / AGENTS.md | Candidate | |
| Lifecycle code | Runtime | SessionStart hook that injects a checklist, compared with having the checklist in CLAUDE.md | CLAUDE.md / AGENTS.md (the checklist is part of its guidance) | Candidate | |
| Fresh-context reviewer | Orchestration | Reviewer that sees only the dossier and the draft, compared with in-context self-review | Reviewer subagent | Candidate | |
| Hook: lint after edit | Gate | Run the verdict lint on every write to the answer file | Linters / custom lint rules | Candidate | |
| Hook: test before stop | Gate | Stop hook that refuses to end until the required sections and the fact-check pass | Unit / integration / e2e tests, or Templates | Candidate | |
| Loop limits | Runtime | Sweep `--max-turns`, and test whether the limit is visible to the agent | none (setting sweep) | Candidate | |
| Context management | Runtime | Compaction behaviour on an oversized case | none (setting sweep) | Candidate | |
| Request settings | Runtime | Effort sweep, and the model used by subagents | none (setting sweep) | Candidate | |

## Diagnosing the baseline

Classify each baseline failure by **stage × lever**:
- **Stage**: the earliest stage at which the run went wrong.
- **Lever**: which kind of change would have caught it (see CONTEXT.md).

The classification sets the order of the queue. It does not decide which rows get tested.

How an experiment is specified, run and decided (one addition per experiment, the margin rule, guards, the case set) lives in [rig/README.md](rig/README.md), each experiment's PREREG and the glossary. It is not repeated here.

**A row changes status only by editing this file and giving the reason.**

## Appendix: out of scope

Each row is dropped by decision, and the reason is recorded. **N/A**: no counterpart in a prose-judging task. **Infra**: belongs to the experiment machinery, not to the agent under test. Either can return to the queue by editing this file with a reason.

| Row | Lever | Why |
|---|---|---|
| Log access | Tools | **N/A.** There is no running system to read logs from. Earlier run transcripts would contaminate cases |
| Browser / Playwright | Tools | **N/A.** Web access is blocked by Integrity, because the companies are fictional and the outcome must stay hidden |
| Formatters | Feedback | **N/A.** Markdown formatting has no bearing on verdict quality |
| Architecture / dependency tests | Feedback | **N/A.** There is no code structure to constrain. Checks on reasoning structure are covered by the verdict lint |
| Screenshots | Feedback | **N/A.** No UI |
| Issue tracker | Memory | **N/A.** A run is a single task with no backlog |
| ADRs | Context, Memory | **Infra.** Records the experimenters' decisions. The agent has no use for them |
| One-command dev setup | Tools | **Infra.** `python3 -m rig run-arm` |
| Pre-commit | Gate | **Infra.** Guards the harness repo, not the agent |
| CI | Gate | **Infra.** Runs the experiment suite on PRs that touch the harness |
| Branch protection | Gate | **Infra.** Repo hygiene |
| Parallel worktrees | Orchestration | **Infra.** Runs cases in parallel. Has no effect on any single verdict |
| Headless runs in CI | Orchestration | **Infra.** How experiments are executed |
