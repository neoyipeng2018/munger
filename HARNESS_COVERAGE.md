# Harness coverage matrix

Every option named in *Agent harness framework* (Dec 12, 2026), mapped to this effort: a headless agent **judging** one fictional **case** and writing a verdict, scored against a private **answer key**.

Each row ends up in exactly one of these statuses:

- **Test**: a **harness addition**, run as an ablation against the **baseline**. Keep it only if the scores improve.
- **Baseline**: needed for the experiment to be valid (it keeps the answer key and the outcome out of reach). It is always on and never ablated.
- **Infra**: belongs to the experiment machinery, not to the agent under test.
- **N/A**: has no counterpart in a prose-judging task. The reason is recorded so that dropping it is a decision, not something forgotten.

The Result column holds the measured effect once an experiment has run (completion or score delta, and cost per completed case).

## Within a loop

### Context (the agent didn't know something)

| Option | Status | Concrete form here | Result |
|---|---|---|---|
| CLAUDE.md / AGENTS.md | Test | Analysis guidance: apply the lenses, state what the price implies, invert | |
| Per-directory rules | Test | `cases/CLAUDE.md` on how to read a dossier (dates, as-of discipline) | |
| Skills | Test | One skill per lens (Munger/Buffett, Greenblatt/Spitznagel) | |
| ADRs | Infra | Records the experimenters' decisions. The agent has no use for them | |
| Glossary | Test | Financial definitions (ROIC, earnings yield, roundabout ratio) the agent can read | |
| Specs and tickets | Baseline | `TASK.md` comes with every case | |
| Templates | Test | Verdict template with required sections | |
| Reference examples | Test | One worked verdict on a separate, held-out case. Leakage risk: never reuse a scored case | |

### Tools (the agent couldn't do or see something)

| Option | Status | Concrete form here | Result |
|---|---|---|---|
| CLI scripts / make targets | Test | `ratios` script that computes ROIC, EV/EBIT and earnings yield from `financials.csv` | |
| MCP servers | Test | The same calculator served over MCP, to compare MCP delivery with CLI delivery | |
| Read-only DB probes | Test | Financials in SQLite with a read-only query tool | |
| Log access | N/A | There is no running system to read logs from. Earlier run transcripts would contaminate cases | |
| Browser / Playwright | N/A | Web access is blocked in the baseline, because the companies are fictional and the outcome must stay hidden | |
| Seed data | Baseline | The case dossiers are the seed data | |
| One-command dev setup | Infra | `scripts/run_case.sh` | |

### Feedback (the agent couldn't tell it was wrong)

| Option | Status | Concrete form here | Result |
|---|---|---|---|
| Types / schema | Test | Verdict front-matter (rating, fair value, confidence) checked against a schema | |
| Linters / custom lint rules | Test | Verdict lint: every cited figure must appear in the dossier, the price-implied expectation must be stated, no unhedged forecasts. Error messages are written for the agent | |
| Formatters | N/A | Markdown formatting has no bearing on verdict quality | |
| Unit / integration / e2e tests | Test | Numeric fact-check that recomputes the ratios the verdict cites and compares them with `financials.csv` | |
| Architecture / dependency tests | N/A | There is no code structure to constrain. Checks on reasoning structure are covered by lint | |
| Screenshots | N/A | No UI | |
| Evals | Test | A self-check rubric the agent can run (generic, never the answer key). The real eval stays with the experimenters | |
| Reviewer subagent | Test | Inversion/red-team reviewer that argues against the draft verdict | |

### Gates (the agent wasn't stopped)

| Option | Status | Concrete form here | Result |
|---|---|---|---|
| Hook: block a tool call | Baseline | Deny reads of the answer key and deny web access | |
| Hook: lint after edit | Test | Run the verdict lint on every write to the answer file | |
| Hook: test before stop | Test | Stop hook that refuses to end until the required sections and the fact-check pass | |
| Hook: read before stop | Kept (compensating) | Stop hook that blocks (at most 3 times) until each dossier report's last line has appeared in a tool result, naming the unread reports. Enforces F4 (check the full document set) | Experiment 001 on six ~400k-word dossiers, stopped early by the owner and merged on the evidence so far ([RESULT](experiments/001-read-before-stop/RESULT.md), #106): defensible verdicts 6/30 on plain main, 9/9 with the hook (pilot plus treatment). Compensating: Sonnet at medium effort skims large dossiers |
| Permission allow/deny lists | Baseline | Same integrity rules as above, enforced through settings | |
| Sandboxing | Baseline | No network, writes allowed only under `out/` | |
| Pre-commit | Infra | Guards the harness repo, not the agent | |
| CI | Infra | Runs the experiment suite on PRs that touch the harness | |
| Branch protection | Infra | Repo hygiene | |

## Across loops

### Orchestration

| Option | Status | Concrete form here | Result |
|---|---|---|---|
| Plan then implement | Test | Write an analysis plan (questions to answer) before reading in depth | |
| Subagents | Test | One subagent per lens, or per document, with a synthesis step | |
| Parallel worktrees | Infra | Runs cases in parallel. Has no effect on any single verdict | |
| Fresh-context reviewer | Test | Reviewer that sees only the dossier and the draft, compared with in-context self-review | |
| Slash commands | Test | `/judge` packaging the workflow, compared with the same steps written as CLAUDE.md prose | |
| Headless runs in CI | Infra | How experiments are executed | |

### Memory

| Option | Status | Concrete form here | Result |
|---|---|---|---|
| Progress files | Test | Notes file kept during the run. Only meaningful on a case large enough to force compaction | |
| Handoff docs | Test | A two-session case: read and take notes, then judge from the notes | |
| ADRs | Infra | As above | |
| Issue tracker | N/A | A run is a single task with no backlog | |
| *Cross-case lessons file* | Test | Lessons from earlier cases. Score it only on a held-out split to avoid contamination | |

## Runtime config

| Option | Status | Concrete form here | Result |
|---|---|---|---|
| Loop limits | Test | Sweep `--max-turns`, and test whether the limit is visible to the agent | |
| Context management | Test | Compaction behaviour on an oversized case | |
| Request settings | Test | Effort sweep, and the model used by subagents | |
| Lifecycle code | Test | SessionStart hook that injects a checklist, compared with having the checklist in CLAUDE.md | |

## Rules for running the queue

1. **Baseline first.** Run the baseline on the full case set and classify each failure with the seven diagnosis questions. That classification sets the order of the queue. It does not decide which rows get tested.
2. **One addition per experiment**, run on the same case set, with several runs per case to measure variance.
3. **Tag each kept addition** as compensating, per-model setting, or durable when it is merged.
4. **An N/A or Infra row can change status** only by editing this file and giving the reason.
