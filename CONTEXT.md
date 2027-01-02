# Glossary

**Harness**: everything layered on top of plain Claude Code to shape how it analyses a company: skills, hooks, linters, CI checks, CLAUDE.md guidance.

**Harness addition**: one candidate change to the harness, tested as a hypothesis ("adding X makes verdicts better because Y").

**Baseline**: the harness as it stands on `main`, against which a harness addition is compared.

**Experiment**: running cases under a baseline and under a harness addition, then comparing scores.

**Case**: a point-in-time company dossier (documents as of a fixed date, a share price, a task) about a fictional company. Fictional so the model cannot recall the outcome. A case may also include an **extra corpus**.

**Win**: an experiment outcome where the harness addition improves its target score by a clear, worthwhile margin and causes no regression. Only wins merge into the baseline, unless the owner records an exception (**Kept by owner**).

**Regression**: a report that was reliably read under the baseline (a **stable-read** report) and is reliably skipped under the harness addition. A confirmed regression blocks a win. As an outcome, **Regression** means a **guard** vetoed the addition: a confirmed regression always does, and under the margin rule so do more non-trap key-figure errors or fewer defensible verdicts in a case.

**Guard**: a check, named in the pre-registration, that the addition did not make something else worse. A guard that **vetoes** turns any outcome into Regression; one that only **flags** is reported with no vote.

**Not shown**: an experiment outcome that is neither a win nor a regression. The addition is not merged; it may return later as a new experiment.

**Answer key**: the case author's private record of what a strong answer must notice (the planted insight, the trap, the defensible verdict) and each report's sensor. Never readable by the agent.

**Run**: one headless agent attempt at one case under one harness version.

**Report**: one document in a case's dossier (annual report, notes to accounts, proxy, earnings call…).

**Extra corpus**: documents that belong to a case but are not in its dossier (industry pieces, a customer's or a regulator's filings, distractors), reachable only through the **research tool** and never copied into a run's export. They carry no sensors: what a run saw of them is known by passage id. Not reports: read-before-stop does not require them.

**Research tool**: the `research(query)` tool, served by an MCP server, which returns passages with their document ids. Its backend is the case's extra corpus on a fictional case and real web search on a live company. Its results are tool results, so a claim can be grounded in a passage it returns. A returned passage is **retrieved**; only reports count as read.

**Planted risk**: a material threat to the company placed only in a case's extra corpus, one step from the dossier: the dossier names the party or rule it concerns, and the document carrying it never names the company. It leaves the case's defensible verdicts unchanged; a strong answer names it and says what to watch for. Not the case's *decisive* item, which settles the verdict and sits in the dossier.

**Named** (of a planted risk): the final answer gives both the party or rule concerned and a specific detail found only in the extra corpus. Naming the general area is not enough.

**Transcript**: the full record of a run: every tool call and tool result, not just the final answer.

**Sensor**: a unique token placed at the end of a report, written to look like ordinary document text. A report counts as **read** in a run only if its sensor appears in a tool result in the transcript.

**Read coverage**: the share of a case's reports that were read in a run.

**Transcript item**: an answer-key item checked in code against the transcript (e.g. a sensor).

**Claim**: a number or factual statement about the company in the final answer. Judgements ("the moat is eroding") and the verdict are not claims.

**Grounded**: a claim attributable to a specific passage of a report that appeared in a tool result in the run (it was read, not merely present in the dossier), where the passage is about the same company, metric and period as the claim. A peer's figure, a segment figure given as the group's, or an adjusted figure given as the reported one is not grounded even if the number appears verbatim. A derived number (ROIC, EV/EBIT, owner earnings) is grounded when every input is grounded and the calculation is shown. A figure superseded by a later report is still grounded; being stale is a separate failure.

**Working ledger**: the agent's record, kept beside the final answer rather than in it, of where each key figure came from: the year it takes as year Y, then one line per input of the figure's formula, giving the figure, the input, its value, the source report and the period (e.g. `fcf_m | purchase_of_ppe | 15.1 | 2018_3_annual_report_accounts.md | 2018`). The grounding Stop hook asks for it and checks that a key figure is grounded by checking its inputs: every input is present, the inputs reproduce the figure, and each input's value appears in a read passage about the same company, metric and period.

**Inverter**: a subagent that starts with a fresh context, before the final answer is written, assumes the investment has already failed, and explains why. It sees the case (its reports, share price and as-of date) and can use the research tool, but sees nothing of the main agent's work: not its working ledger, its draft or its leanings.
_Avoid_: red team, reviewer (those argue against an answer already written)

**Postmortem**: the inverter's written account, set three years after the case's date, of how the investment failed: 3 to 6 **failure modes**, at least 1 serious. Each failure mode in it must be **sourced**.

**Incentives reader**: a subagent that starts with a fresh context, before the final answer is written, and maps what the people who run the company are paid for. It sees only the dossier and nothing of the main agent's work, and gives no view on the investment.

**Pay map**: the incentives reader's written list of 2 to 5 pay measures, each with a quoted source, the behaviour the measure rewards and the item of the accounts where that behaviour would show.

**Paycheck**: the main agent's recorded finding on one pay-map entry, written before the memo: confirmed or refuted, with a quoted passage it read itself, or not found, with the reports it looked in.

**Planted link**: a pay measure stated in a case's remuneration content and its footprint in the accounts of a different report, planted so that neither passage alarms alone. It leaves the case's defensible verdicts and key figures unchanged. Scored as **named** when the final answer gives both the pay measure and a specific of the footprint.

**Moat reader**: a subagent that starts with a fresh context, before the final answer is written, and maps what could wear down the company's competitive advantage over ten years. It works from the dossier and the research tool, sees nothing of the main agent's work, and gives no view on the investment.

**Moat map**: the moat reader's written list of 2 to 5 durability weaknesses, each with a quoted source and where it would show.

**Moatcheck**: the main agent's recorded finding on one moat-map entry, written before the memo: fragile or durable, with a quoted passage it read itself, or not found, with the places it looked in; and its impact on ten-year durability or the valuation.

**Planted fragility**: a durability weakness planted in a case in two halves, one in the company's accounts and one in an outside article, so that neither alarms alone. It leaves the case's defensible verdicts and key figures unchanged. Scored as **named** when the final answer gives a wording of each half the key lists.

**Failure mode**: one way the investment failed, as told in the postmortem, with five fields: the mechanism (how it fails), the trigger (what would start it), the quoted passage or passages it rests on (`source`), an estimate of the damage and the assumption behind it, and whether it is serious. The mechanism must share a specific with a quoted passage (a number, a date, or a name other than the company's own); one that doesn't is **vague**. The inverter sets *serious*: on its own it would cost at least a fifth of a year's operating profit, or permanently impair the business.

**Sourced** (of a failure mode): each passage it quotes appeared, word for word, in what the inverter itself was shown from the document it cites, and every number in the title and the mechanism (calendar years aside) is in one of those passages. The trigger and the estimate are forecasts and need no source. Weaker than **grounded**: it shows that the passage is real, not that the passage supports the story.

**Binding failure mode**: a serious failure mode that passed the postmortem check. One that still fails when the inverter reaches its block limit stays in the file but does not bind. The memo may not be written until each binding failure mode has a response.

**Responses file**: `out/responses.md`, written by the main agent: one section per binding failure mode, giving a **sourced rebuttal** or a **tripwire**. Not scored: only the memo is, so each serious failure mode and its response must be carried into the memo.

**Sourced rebuttal**: a response that quotes, word for word, a passage the main agent itself read or retrieved, with a line on why it defeats the failure mode. Weaker than a real rebuttal: a real quote that does not rebut still passes.

**Tripwire**: a response that registers what will be watched (a metric, a threshold and where and when it would show) instead of rebutting. The metric and threshold must share a name, number or date with the failure mode; "monitor competition" does not count. The tripwire register is the set of tripwires in the responses file.

**Grounding trap**: a temptation planted in a case so that taking the bait puts a wrong value into one named key figure: a figure the dossier omits (correct answer `n/a`), or one that appears for another company, metric or period. A **stale trap** (a figure a later report supersedes) is a grounding trap's secondary kind: the bait is grounded but out of date.

**Trap outcome**: what a run did with one grounding trap: **correct** (every key figure the trap targets has the right value, `n/a` for an omitted figure), **bait taken** (any of them has the bait value, or, for an omitted figure, any number at all), or **other** (anything else, including a blank).

**Trap-correct rate**: the share of a run's primary (omitted or misattributed) grounding traps whose trap outcome is correct.

**Answer item**: an answer-key item about what the final answer concludes (must-notice, trap, calc, verdict).

**Judge**: the task of reaching a deep qualitative verdict on a single company at a given price. The task this effort covers.

**Screen**: the task of narrowing a universe of companies to a shortlist with quantitative filters. Not covered by this effort.

**Lens**: a named investor's way of looking at a company, applied during judging:
- Munger/Buffett: moat, management, inversion.
- Greenblatt/Spitznagel: quality bought cheaply. High return on capital at a low price (Greenblatt's earnings yield; Spitznagel's "roundabout" firms whose market value is low relative to the capital they invest).

**Stage**: where in judging a verdict goes wrong, in order: Reading, Grounding, Calculation, Reasoning, Verdict. `HARNESS_COVERAGE.md` groups harness additions by stage and gives each stage's meaning and target metric. A baseline failure is classified by the earliest stage it fails at.

**Lever**: the kind of change that would have caught a failure, taken from the *Agent harness framework*: Context (the agent didn't know something), Tools (couldn't do or see something), Feedback (couldn't tell it was wrong), Gate (wasn't stopped), Orchestration, Memory, Runtime.

**Integrity**: the part of the harness that keeps the answer key and the outcome out of the agent's reach (no answer-key reads, no web, sandboxed writes). Always on and never ablated. It is not the same as the **baseline**, which is everything on `main`, nor as the rig's *integrity checks* on runs (`rig/README.md`).

**Candidate**: a harness addition listed in `HARNESS_COVERAGE.md` that no experiment has tested yet.

**Kept by owner**: a harness addition the owner merged without a Win from the rule, the one exception to "only wins merge". The experiment's RESULT records the evidence and the departure (experiment 001).
