# Experiment 007: valuation calculator and gate. Result

**Outcome: no pre-registered run was made, so there is no Win from the rule. Merging this is the owner's decision (Kept by owner), on the evidence below.**

## What was added

- A calculator (`.claude/tools/valuation.py`) that applies the house valuation formulas to a working ledger of inputs.
- A session-start hint that says what belongs in each input.
- A gate on `out/answer.md` that checks every input against the reports the agent read, checks each `n/a`, runs the calculator, and refuses key figures that differ from it. It refuses at most 3 times.

## Evidence

Each task named 12 valuation metrics and did not define them. A figure is right when it matches the house definition. Runs are Claude Sonnet at medium effort on dossiers of about 106 reports. "Page" is plain main plus a one-page sheet of the same definitions.

| Cases | Arm | Runs | Figures right (mean of cases) |
|---|---|---|---|
| First three | Plain main | 7 | 29% |
| First three | Page | 8 | 97% |
| First three | Calculator, as first written | 7 | 84% |
| First three | + separate goodwill input, definitions beside inputs | 6 | 81% |
| First three | + gate runs the calculator and checks the answer | 6 | 92% |
| Three new companies | + `n/a` check | 6 | **100%** |
| Three new companies | Page | 6 | **100%** |

On the new companies the gate refused a first answer in 3 of 6 runs, for 4 to 8 wrong figures each. All were corrected at the next attempt.

When a task does spell out its formulas, plain main already gets the figures right, and the calculator adds nothing.

## What the evidence does not show

- **It does not beat the page.** The two tie on the new companies. The owner prefers the calculator because its checks do not depend on the agent following instructions.
- Plain main was not run on the new companies.
- The first three cases were used to find and fix faults, so their later rows are not independent tests.
- All six companies set out their accounts in the same way.
- "Right" means the house definition. Nothing here shows better verdicts.
- **The merged code is newer than the code measured.** A review after the last runs found faults that the cases do not exercise (bracketed amounts, losses, tax credits, other line names, year-ends other than December, accounts in thousands). They were fixed and tested, and the gate makes the same decisions on the inputs and answers of the last 18 live runs, but no new live run was made.

## Kept-addition tag

**Durable** for the house definitions, which a model cannot know. **Compensating** for the gate.
