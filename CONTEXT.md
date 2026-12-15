# Glossary

**Harness**: everything layered on top of plain Claude Code to shape how it analyses a company: skills, hooks, linters, CI checks, CLAUDE.md guidance.

**Harness addition**: one candidate change to the harness, tested as a hypothesis ("adding X makes verdicts better because Y").

**Baseline**: the harness as it stands on `main`, against which a harness addition is compared.

**Experiment**: running cases under a baseline and under a harness addition, then comparing scores.

**Case**: a point-in-time company dossier (documents as of a fixed date, a share price, a task) about a fictional company. Fictional so the model cannot recall the outcome.

**Answer key**: the case author's private record of what a strong answer must notice (the planted insight, the trap, the defensible verdict). Never readable by the agent.

**Run**: one headless agent attempt at one case under one harness version.

**Report**: one document in a case's dossier (annual report, notes to accounts, proxy, call transcript…).

**Transcript**: the full record of a run: every tool call and tool result, not just the final answer.

**Sensor**: a unique token placed at the end of a report, written to look like ordinary document text. A report counts as **read** in a run only if its sensor appears in a tool result in the transcript.

**Read coverage**: the share of a case's reports that were read in a run.

**Transcript item**: an answer-key item checked in code against the transcript (e.g. a sensor).

**Answer item**: an answer-key item about what the final answer concludes (must-notice, trap, calc, verdict), graded by an LLM grader or in code. Always phrased as a positive claim the grader can back with a quote.

**Judge**: the task of reaching a deep qualitative verdict on a single company at a given price. The task this effort covers.

**Screen**: the task of narrowing a universe of companies to a shortlist with quantitative filters. Not covered by this effort.

**Lens**: a named investor's way of looking at a company, applied during judging:
- Munger/Buffett: moat, management, inversion.
- Greenblatt/Spitznagel: quality bought cheaply. High return on capital at a low price (Greenblatt's earnings yield; Spitznagel's "roundabout" firms whose market value is low relative to the capital they invest).
