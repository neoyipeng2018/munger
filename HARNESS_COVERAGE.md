# Harness coverage matrix

Every option named in *Agent harness framework* (Dec 12, 2026), mapped to this effort: a headless agent **judging** one fictional **case** and writing a verdict, scored against a private **answer key**.

The rows are grouped by **stage**: where in judging a verdict goes wrong. Each stage names the **target metric** its rows are expected to move. The framework's own categories survive as the **Lever** column, so every option can still be traced back to it. Terms are defined in [CONTEXT.md](CONTEXT.md).

| Stage | Goes wrong when | Target metric |
|---|---|---|
| Reading | reports that matter are never read | read coverage |
| Grounding | a key figure is not tied to a read passage about the same company, metric and period (trap bait taken) | trap-correct rate |
| Calculation | a derived key figure is wrong though its inputs were available | non-trap key-figure errors (down) |
| Reasoning | the lenses, the price-implied expectation or inversion are skipped | must-notice items hit (*not yet scored by the rig*) |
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
  - **Kept by owner**: merged by the owner without a Win from the rule. This is an exception to "only wins merge", recorded in the experiment's RESULT.
- **Integrity**: always on and never ablated (see below).

The Result column holds the line `rig final` prints (`HARNESS_COVERAGE.md Result column: …`), with a link to the experiment's RESULT.

## Integrity (always on)

Needed for an experiment to be valid: they keep the answer key and the outcome out of the agent's reach. They are never ablated.

| Row | Lever | Concrete form |
|---|---|---|
| Specs and tickets | Context | `TASK.md` comes with every case |
| Seed data | Tools | The case dossiers are the seed data |
| Hook: block a tool call | Gate | Deny reads of the answer key and deny web access |
| Permission allow/deny lists | Gate | Same integrity rules as above, enforced through settings |
| Sandboxing | Gate | No network, writes allowed only under `out/` |

## Reading → read coverage

| Row | Lever | Concrete form | Status | Result |
|---|---|---|---|---|
| Hook: read before stop | Gate | Stop hook that blocks (at most 3 times) until each dossier report's last line has appeared in a tool result, naming the unread reports | Kept by owner (compensating), Exp 001 | Stopped early on six ~400k-word dossiers, merged on the evidence so far ([RESULT](experiments/001-read-before-stop/RESULT.md), #106): defensible verdicts 6/30 on plain main, 9/9 with the hook (pilot plus treatment). Compensating: Sonnet at medium effort skims large dossiers |
| Hook: read plan | Gate | Stop hook that blocks once and lists the unread reports by year and document type, without requiring full reading | Abandoned, Exp 002 | No treatment runs: read-before-stop reached `main` first, and a cheaper way to force reading has nothing to add on top of it ([RESULT](experiments/002-read-plan/RESULT.md), PR #107 closed) |
| Per-directory rules | Context | `cases/CLAUDE.md` on how to read a dossier (dates, as-of discipline). Secondary: stale traps | Candidate | |
| Plan then implement | Orchestration | Write an analysis plan (questions to answer) before reading in depth | Candidate | |
| Subagents per document | Orchestration | One subagent per report or report group, with a synthesis step | Candidate | |
| Progress files | Memory | Notes file kept during the run. Only meaningful on a case large enough to force compaction | Candidate | |
| Handoff docs | Memory | A two-session case: read and take notes, then judge from the notes. Secondary: grounding | Candidate | |

## Grounding → trap-correct rate

| Row | Lever | Concrete form | Status | Result |
|---|---|---|---|---|
| Hook: grounding before stop | Gate + Feedback | Stop hook that has the agent keep a **working ledger** of each key figure's formula inputs and blocks the stop while an input is ungrounded | Exp 003 (frozen, on `exp/003-grounding`) | |
| Linters / custom lint rules | Feedback | Verdict lint: every cited figure must appear in the dossier. Secondary (Reasoning): the price-implied expectation must be stated, no unhedged forecasts. Error messages are written for the agent | Candidate | |
| Read-only DB probes | Tools | Financials in SQLite with a read-only query tool | Candidate | |

## Calculation → non-trap key-figure errors

| Row | Lever | Concrete form | Status | Result |
|---|---|---|---|---|
| CLI scripts / make targets | Tools | `ratios` script that computes ROIC, EV/EBIT and earnings yield from `financials.csv` | Candidate | |
| Glossary | Context | Financial definitions (ROIC, earnings yield, roundabout ratio) the agent can read | Candidate | |
| Unit / integration / e2e tests | Feedback | Numeric fact-check that recomputes the ratios the verdict cites and compares them with `financials.csv` | Candidate | |

## Reasoning → must-notice items

**Blocked:** the rig does not yet score must-notice answer items. No row here is queued until it does. Scoring them on defensible verdicts instead would answer a different question.

| Row | Lever | Concrete form | Status | Result |
|---|---|---|---|---|
| CLAUDE.md / AGENTS.md | Context | Analysis guidance: apply the lenses, state what the price implies, invert | Candidate | |
| Skills | Context | One skill per lens (Munger/Buffett, Greenblatt/Spitznagel) | Candidate | |
| Subagents per lens | Orchestration | One subagent per lens, with a synthesis step | Candidate | |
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

These rows test *how* something is delivered, or sweep a setting. They don't add a capability. A delivery row is queued only once the Win it re-delivers exists. Its target is the target of that Win.

| Row | Lever | Concrete form | Depends on | Status | Result |
|---|---|---|---|---|---|
| MCP servers | Tools | The `ratios` calculator served over MCP, compared with CLI delivery | `ratios` script Win | Candidate | |
| Slash commands | Orchestration | `/judge` packaging the workflow, compared with the same steps written as CLAUDE.md prose | CLAUDE.md guidance Win | Candidate | |
| Lifecycle code | Runtime | SessionStart hook that injects a checklist, compared with having the checklist in CLAUDE.md | A checklist Win | Candidate | |
| Fresh-context reviewer | Orchestration | Reviewer that sees only the dossier and the draft, compared with in-context self-review | Reviewer subagent Win | Candidate | |
| Hook: lint after edit | Gate | Run the verdict lint on every write to the answer file | Verdict lint Win | Candidate | |
| Hook: test before stop | Gate | Stop hook that refuses to end until the required sections and the fact-check pass | Fact-check or template Win | Candidate | |
| Loop limits | Runtime | Sweep `--max-turns`, and test whether the limit is visible to the agent | — | Candidate | |
| Context management | Runtime | Compaction behaviour on an oversized case | — | Candidate | |
| Request settings | Runtime | Effort sweep, and the model used by subagents | — | Candidate | |

## Diagnosing the baseline

Classify each baseline failure by **stage × lever**:
- **Stage**: the earliest stage at which the run went wrong.
- **Lever**: which kind of change would have caught it. The agent didn't know something (Context), couldn't do or see something (Tools), couldn't tell it was wrong (Feedback) or wasn't stopped (Gate). Or the fix lies across loops (Orchestration, Memory) or in Runtime config.

The classification sets the order of the queue. It does not decide which rows get tested.

How an experiment is specified, run and decided (one addition per experiment, the margin rule, guards, the case set) lives in [rig/README.md](rig/README.md), each experiment's PREREG and the glossary. It is not repeated here.

**A row changes status, stage or section only by editing this file and giving the reason.** That includes moving a row in or out of the appendix.

## Appendix: out of scope

Each row is dropped by decision, and the reason is recorded.

| Row | Lever | Why |
|---|---|---|
| Log access | Tools | **N/A.** There is no running system to read logs from. Earlier run transcripts would contaminate cases |
| Browser / Playwright | Tools | **N/A.** Web access is blocked by Integrity, because the companies are fictional and the outcome must stay hidden |
| Formatters | Feedback | **N/A.** Markdown formatting has no bearing on verdict quality |
| Architecture / dependency tests | Feedback | **N/A.** There is no code structure to constrain. Checks on reasoning structure are covered by the verdict lint |
| Screenshots | Feedback | **N/A.** No UI |
| Issue tracker | Memory | **N/A.** A run is a single task with no backlog |
| ADRs | Context, Memory | **Infra.** Records the experimenters' decisions. The agent has no use for them |
| One-command dev setup | Tools | **Infra.** `scripts/run_case.sh` |
| Pre-commit | Gate | **Infra.** Guards the harness repo, not the agent |
| CI | Gate | **Infra.** Runs the experiment suite on PRs that touch the harness |
| Branch protection | Gate | **Infra.** Repo hygiene |
| Parallel worktrees | Orchestration | **Infra.** Runs cases in parallel. Has no effect on any single verdict |
| Headless runs in CI | Orchestration | **Infra.** How experiments are executed |
