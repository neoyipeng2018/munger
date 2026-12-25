# Does the baseline already link management pay to behaviour?

Research for #174 (map #173, experiment 006, incentives). Date: 2026-12-25. Terms: `CONTEXT.md`.

## Short answer

- **No. The baseline reads the pay content and then writes almost nothing about it.**
  - 129 final answers on C01–C03 and their retrofits were checked. 14 name a pay metric (11%), and 12 of those tie it to a behaviour or an accounting item.
  - No answer states a prediction from pay and then checks it against a cited passage. No answer cites a remuneration report.
- **Under today's `main` (inverter on), pay is absent.**
  - None of the 15 answers names a pay metric. One has a generic line about management's incentives.
  - None of the 15 postmortems, 75 failure modes in all, raises pay or incentives.
- **This is not a reading failure.**
  - In 82 of the 129 runs every remuneration section of the dossier appeared in a tool result. Only 10 of those 82 answers name a pay metric.
  - With read-before-stop on and no inverter, 10 of 62 answers name one (16%).
- **Where pay is linked to something, the link is cheap.**
  - 5 of the 12 hang the pay metric on the case's decisive item, which the run had already found on other grounds ("management is paid on earnings that include it").
  - 5 pair the metric with a stock behaviour (short-term earnings, buying growth, holding cash).
  - 2 put a pay measure beside an accounting item with a figure. Both items are ones the audit committee already flags every year.
- **The existing dossiers cannot carry 006 as they stand.** Each has a full remuneration report every year, but it is the same conventional scheme in all three cases and all twelve years, with no weights, targets or change of metric, and no footprint in the accounts.
- **So 006 has headroom, on cases that plant a link.** The baseline will read the planted passages. On this evidence it will not connect them unless something else points at them.

## Method

- **Runs:** 129 valid runs on C01–C03 and their retrofits (`ground_1`–`3`, `invert_1`–`3`), from the run records (`record.json`, `transcript.jsonl`, `answer.md`, and `postmortem.md` and `responses.md` where collected). Six groups:
  - **A, inverter on (15):** experiment 004's treatment runs. This is today's `main`.
  - **B, read-before-stop, no inverter (15):** 004's baseline runs.
  - **C, read-before-stop, no inverter (25):** 003's 15 baseline runs and its 10 baseline confirmation runs.
  - **D, read-before-stop on (22):** the read-before-stop runs of #143's note, less its 3 runs on the pilot case P1.
  - **E, read-before-stop plus the grounding hook (25):** 003's treatment and treatment confirmation runs. That hook was not merged.
  - **F, plain `main` before read-before-stop (27):** 001's baseline runs on C01–C03 and the plain shakedowns. Lower priority, reported separately.
- **Remuneration content:** a script finds each report's remuneration section by its heading and counts words, and lists pay paragraphs elsewhere by regex. I read one case's sections and the outside paragraphs by hand.
- **Read:** two measures per run.
  - The scorer's own: the report's sensor is in a tool result (`rig.score`), and the report's line share (`rig.fullread`).
  - A stricter one for this ticket: at least 90% of the remuneration section's own lines appear in tool results. It is counted for any agent and for the main agent's own tool results (a subagent's read does not put the text in front of the main agent).
- **Pay in the answer:** a wide regex marks candidate passages (remuneration, bonus, incentive, LTIP, options, awards, vesting, pay, compensation, align, insider, TSR). A second sweep covers reward, employee trust, own shares, grants and "% of salary or maximum". I read every candidate passage, with its context, and classed each answer by the furthest it goes:
  - **N, none:** nothing about how management is paid. "Incentive" used of a supplier, a landlord or a shareholder counts here.
  - **G, generic:** a management incentive is asserted with no pay metric.
  - **K, pay as a cost:** the funding of share awards is mentioned as a use of cash. No metric.
  - **M, metric named:** a pay metric is given, tied to nothing.
  - **T, metric tied:** a pay metric is tied to a behaviour or an accounting item, as an inference.
  - **P, predicted and checked:** a behaviour is predicted from the pay metric and then checked against a cited passage.
- **Postmortems:** all 15 read in full: headings, mechanisms, triggers and sources.
- **No LLM grading and no paid runs.** Scripts, per-run rows, every candidate passage and case-level detail are private, in `~/munger-private/experiments/006-incentives/research/`.

## Findings

### What the dossiers carry

| Case | Reports | With a remuneration section | Words in those sections | Share of dossier words | Other reports with a pay paragraph |
|---|---|---|---|---|---|
| C01 | 106 | 12 | about 20,500 | 5% | 38, about 3,200 words |
| C02 | 106 | 12 | about 18,600 | 5% | 28, about 2,100 words |
| C03 | 106 | 12 | about 19,200 | 5% | 35, about 2,100 words |

- **Where it is:** each year's governance report ends with a directors' remuneration report of 1,400 to 1,900 words. It sits towards the end of the report, so a read of the first hundred lines misses it.
- **The retrofits carry the same text.** `ground_*` and `invert_*` change nothing in it.
- **The pay metric is stated explicitly, and it is the same everywhere.**
  - An annual bonus on profit and cash measures plus personal and strategic objectives.
  - A share plan that vests after three years, half on growth in earnings per share and half on relative total shareholder return.
  - All three cases, all twelve years.
- **Horizon:** one year for the bonus, with part deferred into shares; three years plus a holding period for the share plan.
- **Amounts:** every year has a table of each executive director's salary, benefits, pension, bonus, share-plan vesting and total. The bonus outcome is given as a percentage of maximum, and the maximum and the shareholding guideline as multiples of salary.
- **Elsewhere:** each year's accounts have a short share-based payments note (the vesting conditions and the year's charge), and each year's announcements have one notice of share-plan grants. The rest is one-line mentions.
- **What is missing:**
  - bonus weights and targets, and how any measure is defined or adjusted;
  - any change of metric over the twelve years;
  - any metric particular to the company;
  - any item in the accounts that the pay scheme would explain.

### Were the remuneration sections read?

| Group | Runs | All 12 sections shown (any agent) | All 12 in the main agent's own tool results | At least one section shown | Mean line share, governance reports |
|---|---|---|---|---|---|
| A, inverter on | 15 | 15 | 12 | 15 | 1.00 |
| B, 004 baseline | 15 | 13 | 12 | 15 | 0.88 |
| C, 003 baseline | 25 | 24 | 19 | 25 | 0.98 |
| D, #143 read-before-stop | 22 | 16 | 14 | 22 | 0.83 |
| E, grounding hook | 25 | 14 | 7 | 20 | 0.65 |
| F, plain `main` | 27 | 0 | 0 | 18 | 0.07 |
| **All** | **129** | **82** | **64** | **115** | |

- **With read-before-stop on, the sections are read in full in most runs** (68 of 77 in A to D). The misses are runs where read-before-stop used up its blocks.
- **The sensor and the stricter measure agree** in every run but five. Those five ran on an earlier C01 tree whose sensors today's key does not match; their tool results contain the sections they read.
- **Plain `main` reads at most the latest year or two**, and in 9 of 27 runs none.
- **The inverter itself barely sees pay.** In the 15 inverter runs the inverter's own tool results show the latest year's remuneration section in 9 runs and none in 6. It never saw the twelve.

### Pay in the final answer

| Group | Runs | N, none | G, generic | K, pay as a cost | M, metric named | T, metric tied | P, predicted and checked |
|---|---|---|---|---|---|---|---|
| A, inverter on | 15 | 14 | 1 | 0 | 0 | 0 | 0 |
| B, 004 baseline | 15 | 13 | 0 | 0 | 0 | 2 | 0 |
| C, 003 baseline | 25 | 18 | 0 | 4 | 1 | 2 | 0 |
| D, #143 read-before-stop | 22 | 15 | 0 | 2 | 1 | 4 | 0 |
| E, grounding hook | 25 | 15 | 0 | 8 | 0 | 2 | 0 |
| F, plain `main` | 27 | 24 | 1 | 0 | 0 | 2 | 0 |
| **All** | **129** | **99** | **2** | **14** | **2** | **12** | **0** |

- **Pay mentioned at all:** 30 of 129 (G, K, M and T). **A pay metric named:** 14 (M and T). **Tied to a behaviour or accounting item:** 12.
- **By case:** 9 of the 12 tied answers are on C01, 3 on C02 and none on C03. C01 also has the most runs (61 of the 129).
- **Reading the sections does not produce the link.** Of the 82 runs shown all twelve sections, 8 are T and 2 are M. Of the other 47, 4 are T: the share-plan conditions are also in the accounts note, so a run can name the metric without the remuneration report.
- **What the 12 tied answers tie the metric to:**

| Tied to | Answers | What the passage does |
|---|---|---|
| The case's decisive item | 5 | The run has found the item elsewhere. It adds that pay rests on earnings the item inflates, or that pay gives management a reason to play it down. |
| A stock behaviour | 5 | "Pay on earnings per share favours short-term earnings, buying growth, or sitting on cash." No figure from the accounts follows. |
| An accounting item, with a figure | 2 | A pay measure is set beside an accounting judgement and a balance from the accounts. The audit committee flags that judgement every year. |

- **Nearest to the practice:** the last two. Neither states the prediction before looking, and neither cites the passage that gives the pay measure.
- **Length:** each tied passage is one or two sentences, usually a bullet under a governance or capital-allocation force.
- **Accuracy:** 2 of the 12 say the pay scheme does not reward cash generation. The bonus does. Both give the share plan's measures correctly.
- **The 2 M answers** give the bonus outcome and its measures, or call pay "linked to earnings per share", and draw nothing from it.
- **The 14 K answers** mention pay only as a cost: the funding of share awards is a use of cash. 3 of them compare that cost with the year's grants or charge. That is a check on a cash item, not on behaviour.

### Generic line or checked prediction?

- **Neither is the usual case. The usual case is silence:** 99 of 129 answers.
- **No answer says management is "aligned"** or anything like it. The 2 generic answers assert a conflict, not alignment ("management has an incentive to preserve the dividend and the share price").
- **No answer reaches P.** The task prompt asks for forces, their interaction, an inversion and a verdict. It does not ask about management or pay.
- **"Incentive" is mostly used of other parties.** In one case about ten answers work out another party's incentive from its stated interests, with the arithmetic. The baseline reasons about incentives when a party's interests are stated in the dossier, but it does not do so from the remuneration report.

### Does the postmortem raise incentives?

- **No:** 0 of 15 postmortems and 0 of 75 failure modes concern pay, incentives or management behaviour.
- **What they hold instead:** the decisive item or its area, the cycle, customers, regulation and certification from the extra corpus, the pension, the dividend, and overpaying.
- **The memo follows.** The memo gate makes the answer respond to the postmortem's failure modes. In group A no answer names a pay metric, against 2 of 15 in group B on the same cases.
- **`responses.md`:** no pay content in any of the 15.

## Implications for 006

- **There is headroom.**
  - The practice the map describes (set out the pay, predict the behaviour, check each prediction) appears in 0 of 129 answers.
  - Its weakest form, a pay metric tied to anything, appears in 0 of 15 under today's `main` and in 8 of 62 under read-before-stop without the inverter.
- **The existing dossiers' content is not enough to score it.**
  - Every case has the same scheme. A pay map of it would be the same three lines in each case.
  - The scheme predicts only stock behaviours, and the accounts hold no footprint written to match.
  - So a run that did the practice well on C01–C03 would have nothing case-specific to find, and the `named` scorer would have no detail to match.
- **Retrofit or new content:**
  - The carrier exists: each case has twelve remuneration reports with a bonus paragraph and a share-plan paragraph, already read in full under read-before-stop. A planted metric fits there as an edit to one or two years' paragraphs.
  - The footprint has to be authored: a line or note in the accounts or a results statement that the metric explains.
  - Whether that goes into retrofits of C01–C03 or into new cases is #175's call. Either way the pay metric and its footprint are new content.
- **What a planted link must look like for the baseline to read past it:**
  - **Apart from the decisive item.** 5 of the 12 tied answers got their link from the decisive item. A footprint that sits in the decisive item's earnings will be named at the baseline whenever the item is found, which under read-before-stop is nearly always.
  - **Not otherwise flagged.** The 2 answers that reached an accounting item reached one the audit committee, the auditor and the cash conversion figure all point at. The footprint must not be a named audit judgement, a restated figure or a broker's complaint.
  - **Not the stock pairing.** "Earnings per share, so short-term earnings or acquisitions" is the link the baseline already writes. The metric has to be specific (a defined measure, an adjustment, a threshold or a change of measure in one year), and the footprint a particular line that moves the way the metric rewards.
  - **Neutral in each place.** The metric appears once, in remuneration-policy wording. The footprint appears as an ordinary movement in another kind of report. Neither alarms alone. This is the "two read passages combined" design the map proposes, and nothing in these runs argues against it.
  - **A footprint with a number.** The `named` scorer needs a detail that exists in only one passage. The tied answers above give the metric without any such detail, so they would not score as named.
- **Expect a low but non-zero baseline rate.**
  - The baseline does link pay to a figure when something else has already pointed at the figure (2 answers), and it reasons well about incentives when a party's stakes are stated.
  - The admission trial should check that the planted link is named in few baseline runs, not assume none.
- **The inverter will not find it.** It sees at most the latest remuneration report and has never raised pay. An addition that reads the remuneration reports in a fresh context covers ground no current part of the harness covers.
- **The memo gate needs its own source rule.** No answer cites a remuneration report today. If the gate asks for a cited passage for each prediction, the citation is new behaviour, not a formality.

## Caveats

- **Nothing was planted.** These runs show how the baseline treats conventional pay content. They do not show how it treats an unusual metric stated in neutral words. Only the admission trial on the new cases shows that.
- **Small, correlated sample.** 15 runs under today's `main`. Runs on the same case share a dossier, and C01 has 61 of the 129 runs.
- **Group A's cases differ from the rest only by the planted risk and extra corpus.** The remuneration text is the same in all groups.
- **Candidates by regex, classes by one reader.** A passage about pay that uses none of the search words would be missed; the wide pass turned up none beyond the strict one. The borderline calls are between M and T (2 answers) and do not change the count of answers naming a metric.
- **"Shown" is not "attended to".** A section in a tool result was available to the agent. The measure cannot say whether it was weighed.
- **Out of scope:** C04–C06, the pilot cases and the earlier non-scale cases.
