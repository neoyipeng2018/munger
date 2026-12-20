# How real company filings restate or supersede figures

Research for issue #119 (map #109, blocking #118). Purpose: make experiment 003's **grounding traps** match how figures actually change across a company's own documents, rather than inventing traps shaped to suit the Stop hook.

Evidence notes: "verified" means I read the passage in the primary source this session. Citations marked *(not fetched)* are standard paragraphs I quote from working knowledge without reopening the text. Check them before relying on exact wording. Several statistics come from secondary summaries of paywalled Ideagen/Audit Analytics reports. Those are marked, and where sources disagree both numbers are given.

---

## 0. Summary

- **A given figure can have up to four "official" values over a decade:** as first reported, as revised in the next year's comparative column, as re-presented after a disposal or segment change, and as restated under a new accounting standard. Only one of these, the Big R error restatement, reliably comes with a loud flag (an 8-K Item 4.02 notice and an explanatory paragraph in the audit report). The others usually show up only as a quiet change in a comparative column, plus a note.
- **Error restatements are a minority mechanism.** US totals have run at roughly 400 to 480 a year since the 2021 SPAC spike, compared with about 1,577 in 2006. Most of them, about 50 to 76% depending on the year, are "little r" revisions, which need no 8-K and no amended filing.
- **The mechanisms that change the most figures for the most companies are routine and fully compliant:** discontinued-operations re-presentation, segment recasts, new-standard transitions (IFRS 15/16, ASC 606/842), share-split adjustments to per-share data, and drifting non-GAAP definitions. In a 10-year dossier these are near-certain. A Big R restatement is not.
- **The analyst errors that are documented in the literature:** mixing figures from different bases (pre/post IFRS 16 EBITDA, total vs continuing operations), taking non-GAAP exclusions at face value even though they predict lower future cash flows, missing restatements that were disclosed quietly, and using vendor or database values that differ from the filing.

---

## 1. Error restatements: Big R vs little r

### Definitions (verified)
- **Big R ("reissuance") restatement:** the error is material to the previously issued statements. Those statements must be restated and are declared non-reliable, which triggers **Form 8-K Item 4.02**. SEC Acting Chief Accountant Paul Munter, *Assessing Materiality: Focusing on the Reasonable Investor When Evaluating Errors* (9 Mar 2022) — https://www.sec.gov/newsroom/speeches-statements/munter-statement-assessing-materiality-030922
- **little r ("revision") restatement:** the error is immaterial to the prior periods but would be material to the current period if corrected there. Prior periods are corrected the next time they appear as comparatives. Munter's 2022 statement states that both are restatements. The mechanism comes from **SAB 108** (2006): the correction "may be made the next time the registrant files the prior year financial statements," and previously filed reports need not be amended — https://www.sec.gov/interps/account/sab108.htm
- **CAQ wording (verified):** "Amended filings are not required with non-4.02 restatements, rather the resulting restatement may be made in subsequent, regularly scheduled interim or annual financial statements (10-Ks or 10-Qs)." CAQ, *Financial Restatement Trends in the United States: 2013–2022* (June 2024) — https://thecaq.wpenginepowered.com/wp-content/uploads/2024/06/caq-financial-restatement-trends-us-2013-2022_2024-06.pdf
- **IFRS equivalent:** IAS 8 has no materiality tiers in the US sense. Material prior-period errors are corrected retrospectively by restating comparatives (IAS 8.42), with IAS 8.49 disclosures. A third balance sheet is required when the restatement is material to the opening position (IAS 1.40A). *(not fetched)*

### How common

| Period | Count / share | Source |
|---|---|---|
| 1997 → 2006 | 90 → **1,577** a year (×18); 6,633 over the decade | US Treasury (Scholz), *The Changing Nature and Consequences of Public Company Financial Restatements 1997–2006* (Apr 2008), verified — https://home.treasury.gov/system/files/136/archive-documents/FinancialRestatements_1997_2006.pdf |
| 2005 | 15–20% of all restatements were lease-accounting fixes, after the SEC's 2 Feb 2005 letter on leases | same, verified |
| 2005 → 2020 | little r share of all restatements ~35% → **~76%** | Munter 2022, citing Audit Analytics, verified |
| 2013–2022 | 5,793 restatements: 1,352 Item 4.02 (23%) and 4,441 non-4.02. 4.02 share fell from 28% to 18% over the first seven years, then rose to **38% in 2022** | CAQ 2024, verified |
| ~2004–2019 | immaterial-correction frequency 4% → **>10%** of firm-years; material corrections 3.2% → 1.5% | Choudhary, Merkley & Schipper, *CAR* 38(4) 2021, per University of Arizona summary — https://eller.arizona.edu/news/2021/06/new-research-college-shows-immaterial-errors-point-control-deficiencies |
| 2021 | ~1,470 (SPAC warrant spike; SPACs >75%) | Bloomberg Law summary of Ideagen — https://news.bloomberglaw.com/financial-accounting/company-accounting-error-fixes-return-to-pre-spac-boom-levels |
| 2022 / 2023 | 458 / 430. Big R 191 (44%) / **209 (52%)**; little r 239 / 194 | Ideagen Audit Analytics, via Audit Update summary — https://www.auditupdate.com/post/two-studies-find-that-restatements-rates-remain-low-although-big-r-restatements-have-begun-to-incre (the 2022 sub-counts don't sum to 458; treat as approximate) |
| 2023 | 52% of restatements disclosed an income/retained-earnings effect; 68% of those were negative; average negative hit ~$16m | same |
| 2024 / 2025 | 477 (also reported as 479) / **391** | Ideagen, *Financial restatements report* (May 2026) — https://www.ideagen.com/resources/whitepapers/financial-restatements-report-may-2026 ; TheCorporateCounsel.net — https://www.thecorporatecounsel.net/blog/?p=53386 |
| Causes | Debt/equity classification leads every year: 35% of Big R 2004–2023, 27% of 2025 restatements. Revenue recognition is second: 15% and 14% | TheCorporateCounsel.net 2024 summary — https://www.thecorporatecounsel.net/blog/2024/07/restatements-debt-equity-issues-top-list-of-causes.html ; Ideagen 2026 |
| Duration | Average restated period 393 days (2022) → 438 days (2023). CAQ: low of 1.05 years. Interim-only restatements reached 46% in 2022 | Audit Update; CAQ |

**Base rate for a 10-year dossier:** roughly 1–2% of firm-years get a material restatement and roughly 10% get some correction. Over a decade a given company therefore has a better-than-even chance of at least one little r revision somewhere, and a low chance of a Big R. These are rough figures from the frequencies above, not a published estimate.

### How it is flagged (or not) in later documents
- **Big R:** 8-K Item 4.02 notice stating that named periods "should no longer be relied upon" (verified example filing: https://www.sec.gov/Archives/edgar/data/0001960355/000110465926130752/tm2630408d1_8k.htm). The 8-K is due within four business days *(not fetched)*. Then come a 10-K/A or 10-Q/A, or restated figures in the next 10-K with columns headed **"As Restated"** / "As Previously Reported" / "Adjustment", and an audit-report explanatory paragraph: "the previously issued financial statements have been restated for the correction of a misstatement" (PCAOB AS 2820.16, verified — https://pcaobus.org/oversight/standards/auditing-standards/details/AS2820). That paragraph "need not be repeated" in later years (AS 2820.17), so two years on the flag has disappeared from the audit report.
- **little r:** no 8-K and no amendment. The comparative column changes, usually with a short note headed "Revision of previously issued financial statements" and sometimes a "(revised)" or "As Revised" column label. Little r restatements "attract less public attention" (Audit Update). Even before Item 4.02 existed, "some companies did not file amended financial statements … but rather presented revised results on a current Form 10-K or Form 10-Q" (Treasury 2008, verified).
- **Prominence is a choice and it matters:** Files, Swanson & Tse, "Stealth Disclosure of Accounting Restatements," *The Accounting Review* 84(5) 2009, rank disclosures as press-release headline, body or footnote-only. Each step down in prominence roughly halves the odds of a class action, and less prominent disclosure gets a milder price reaction — https://corpgov.law.harvard.edu/2009/05/25/stealth-disclosure-of-accounting-restatements/
- **Classification changes** need no audit-report mention at all unless they are an error correction or a change in principle (AS 2820.11, verified).

### Documented investor and analyst consequences
- Average 2-day announcement return: **−9.5%** in 1997–2000 and **−1.3%** in 2001–2006. One-year post-announcement returns averaged −4%. Revenue and fraud restatements were consistently the most negative (Treasury 2008, verified).
- Immaterial corrections still have "modestly and discernibly negative" returns and predict future material errors, material weaknesses and SEC comment letters (Choudhary et al. 2021). For a judge, a revision is a red flag about reporting quality, not just a number to update.
- Munter (2022) warns that materiality analyses are sometimes "biased toward" avoiding Big R. In other words, issuers have an incentive to choose the quiet route.

---

## 2. Re-presentation for discontinued operations

### Rules
- **IFRS 5.34:** an entity "shall re-present the presentations and disclosures in paragraph 33 for prior periods … so that the presentations and disclosures relate to all operations that have been discontinued by the end of the reporting period." Prior-period *balance sheet* held-for-sale amounts are **not** re-presented (AASB copy of IFRS 5, via search excerpt — https://www.ifrs.org/content/dam/ifrs/publications/html-standards/english/2024/issued/ifrs5.html).
- **US GAAP ASC 205-20** (narrowed by ASU 2014-08 to "strategic shifts" with a major effect): prior-period income statements are re-presented to show the component's results on one line, "discontinued operations, net of tax" *(not fetched)*. When a registrant files a registration statement after a disposal, it often files an 8-K with recast historical financials *(not fetched)*.

### How common
Frequent for acquisitive or portfolio-pruning companies. Ji, Potepa & Rozenbaum (*RAST* 2020) find that ASU 2014-08 reduced the frequency and persistence of discontinued operations — https://link.springer.com/10.1007/s11142-020-09535-y. I found no single authoritative rate. Over a 10-year dossier any company that sells a division will re-present at least two prior years.

### How it is flagged
Column headers usually read "re-presented" (IFRS/UK) or "recast". There is no audit-report paragraph, because this is a classification change, not an error. Revenue, EBIT and margins for the prior year shrink in the new report, while the old report still shows the larger totals.

### Documented errors and abuse
- **Classification shifting:** Barua, Lin & Sbaraglia, *TAR* 85(5) 2010, find firms move core operating expenses into income-decreasing discontinued operations, which inflates continuing earnings, partly to meet analyst forecasts — https://digitalcommons.memphis.edu/facpubs/10880
- **Typical analyst mistake:** growth computed by setting this year's continuing-operations revenue against last year's *as-originally-reported* total revenue, or a 10-year margin series that mixes the two bases. A 10-year "owner earnings" history built from each year's own annual report will contain the divested unit in early years and not in later ones.

---

## 3. Accounting-standard changes (IFRS 15/16, ASC 606/842)

### IFRS 16 / ASC 842 (leases), effective 2019
- **Scale (verified):** over 14,000 of ~30,000 listed companies disclosed off-balance-sheet leases, with US$2.86tn undiscounted future payments (PV ~US$2.18tn). 1,145 companies held over 80% of that PV. IASB, *IFRS 16 Effects Analysis* (Jan 2016) — https://www.ifrs.org/-/media/project/leases/ifrs/published-documents/ifrs16-effects-analysis.pdf
- **EBITDA shift (verified):** "IFRS 16 is expected to result in higher EBITDA and operating profit for companies that have material off balance sheet leases." EBITDA under IFRS 16 "corresponds to EBITDAR applying IAS 17." A PwC 2016 study estimated a median EBITDA uplift of ~13% and a debt uplift of ~22% (via search summary — https://www.pwc.com/sk/en/audit/assets/2017/a-study-on-the-impact-of-lease-capitalisation.pdf).
- **US GAAP difference:** under ASC 842, operating leases go on the balance sheet but keep a single straight-line lease cost in operating expense. **EBITDA does not jump under US GAAP the way it does under IFRS.** EV/EBITDA comparisons across frameworks around 2019 are therefore a natural trap.
- **Comparatives usually NOT restated:** IFRS 16's modified retrospective approach books a cumulative catch-up to opening equity without restating the prior year. All Luxembourg issuers reviewed in 2019 used it (CSSF — https://www.cssf.lu/en/2019/12/2019-financial-information-published-by-issuers-subject-to-the-transparency-law/). ASU 2018-11 added a US option to leave comparatives under ASC 840 (Deloitte DART — https://dart.deloitte.com/USDART/home/codification/broad-transactions/asc842-10/roadmap-leasing/chapter-16-effective-date-transition/16-1-overview). The 2019 annual report therefore sets IFRS 16 figures beside IAS 17 comparatives in adjacent columns, and the 2018 report is never restated.
- **Flagging:** a transition note reconciling IAS 17 operating-lease commitments to the opening IFRS 16 liability, plus the weighted-average incremental borrowing rate. The FRC found some companies "risked confusion by referring to their opening retained earnings figures as 'restated'" (FRC IFRS 16 interim thematic review, Nov 2019, via IAS Plus — https://www.iasplus.com/en/news/2019/11/frc-ifrs-16).
- **Pre-2019 analyst practice (verified):** many investors capitalised leases by "multiplying the annual lease expense by 8". Many others "relied on data sources such as data aggregators", which did not adjust (Effects Analysis). Broker notes from before 2019 therefore carry *analyst-adjusted* net debt that differs from both the IAS 17 and the IFRS 16 reported figures.

### IFRS 15 / ASC 606 (revenue), effective 2018
- **Transition choice:** 35 of 40 (87.5%) non-early-adopting S&P 500 companies chose modified retrospective (Intelligize, via search summary). In the UK, the FRC's interim desktop review found 59% modified and 41% full retrospective (FRC — https://www.frc.org.uk/docs/3834/html/). The IASB PIR literature review says most entities chose modified (https://www.ifrs.org/content/dam/ifrs/meetings/2023/march/iasb/ap6f-ifr-15-pir-summary-of-academic-literature.pdf).
- **Consequence:** under full retrospective, the 2017 revenue in the 2018 report differs from the 2017 revenue in the 2017 report, and the two documents disagree with no error involved. Under modified retrospective, 2018 is not comparable with 2017 at all. The year-one "as if old standard" disclosure exists only in the year of adoption.

### Flagging
A change in principle with a material effect gets an audit-report explanatory paragraph, but only until all periods presented use the new principle (AS 2820.12/.15, verified). By year 3 the flag is gone.

---

## 4. Revised (and withdrawn) guidance

- **Frequency:** nearly 90% of annual-EPS forecasters update their annual forecast during the year (Tang, Yao & Zarowin, "Once Is Not Enough," NYU working paper 2015, First Call CIG 1996–2011, verified — https://www.stern.nyu.edu/sites/default/files/assets/documents/Michael%20Tang.pdf). About **one third** of annual guiders face a material deviation (more than 1% of price) during the year, and 97% of those update. 57% change *how* they communicate it. Of those changers, 9% withdraw guidance, 36% change bundling and 55% change emphasis (Marshall & Skinner, "Guiding in the Face of an Obligation to Update," working paper Nov 2017, sample 2006–2015, verified — https://accounting.wharton.upenn.edu/wp-content/uploads/2015/04/MS_11072017_wharton.pdf).
- **Flagging:** no accounting rule applies. A revision appears in a later results release or call ("we now expect…", "updating our outlook"). Guidance is often **re-based** after a disposal, acquisition or new standard (e.g. "FY19 guidance on an IFRS 16 basis"). Earlier broker notes keep quoting the superseded number and the superseded basis.
- **Documented errors:** in Marshall & Skinner, unusual communication choices such as withdrawals, unbundling and reduced emphasis have measurable effects on analysts and investors. Stale-guidance mistakes are rarely documented individually in the literature. They are, however, structurally guaranteed in any dossier holding a broker note written between an initial forecast and its update.

---

## 5. Re-segmentation

- **Rules:** ASC 280-10-50-34 requires recasting prior periods, including interims, after an internal reorganisation changes reportable segments, "unless it is impracticable". If impracticable, the current period must be shown on both bases. ASU 2023-07 replaced "restate" with "**recast**" to separate this from error correction (Deloitte DART 4.9 — https://dart.deloitte.com/USDART/home/codification/presentation/asc280-10/roadmap-segment-reporting/chapter-4-disclosure-requirements/4-9-restatement-segment-data-because). IFRS 8.29–30 is equivalent, with an "information not available and cost excessive" escape *(not fetched)*. Earlier Exchange Act reports are **not** revised, because they were not wrong when filed (DART 7.5).
- **How common:** segment reporting is a perennial SEC comment-letter topic, with aggregation as a recurring theme (Deloitte comment-letter roadmap 2.20; EY 2026). I found no clean annual frequency of reorganisations. For a 10-year span, at least one recast is common for multi-segment companies.
- **Flagging:** a "recast" label on segment tables, and in the US sometimes an 8-K with recast historicals before a registration statement. Usually only 2–3 prior years are recast, so a 10-year segment series is never available on one basis.
- **Errors:** per-segment margins, ROIC by segment and "the good business inside the group" arguments depend on the segment definition. A segment margin from year 2 compared with a recast segment margin from year 8 may not cover the same businesses.

---

## 6. Prior-year comparatives differing from the original (catch-all)

Beyond the categories above, the comparative column changes because of:
- **Reclassifications** (e.g. moving costs between cost of sales and SG&A, or cash-flow re-categorisation). These need no audit-report flag (AS 2820.11). Cash-flow classification is a leading cause of FRC-prompted restatements outside the FTSE 350 (FRC *Annual Review of Corporate Reporting 2024/25*, via summary — https://media.frc.org.uk/documents/Annual_Review_of_Corporate_Reporting_2024-2025.pdf).
- **Per-share retroactive adjustment** for splits, bonus issues and the bonus element of rights issues (IAS 33.64; ASC 260-10-55-12) *(not fetched)*. EPS, DPS and share counts in every older report disagree with the same years as shown in later reports, by exactly the split factor.
- **Hindsight purchase-price-allocation adjustments** within the 12-month measurement period (IFRS 3.45 / ASC 805) change the acquisition-year balance sheet *(not fetched)*.

---

## 7. Non-GAAP vs GAAP versions of the same metric

- **Prevalence:** 88% of S&P 500 companies had at least one non-GAAP metric in Q3-2015 earnings releases, and adjustments **raised** net income 82% of the time. The share of S&P 500 firms using non-GAAP in 8-K/10-K filings went 59% (1996) → 76% (2006) → 96% (2016) → 97% (2017) (Audit Analytics — https://blog.auditanalytics.com/trends-in-non-gaap-disclosures).
- **Rules:** Reg G / S-K Item 10(e) require reconciliation and equal prominence for the GAAP figure. C&DI 100.04, revised Dec 2022, says "individually tailored" measures can be misleading (SEC — https://www.sec.gov/corpfin/non-gaap-financial-measures). ESMA APM Guidelines (ESMA/2015/1415, in force 3 Jul 2016) require comparatives and reconciliations, say redefinitions should be "exceptional", and say a redefinition must come with an explanation and **restated comparatives** (https://www.esma.europa.eu/sites/default/files/library/2015/10/2015-esma-1415en.pdf).
- **Flagging:** labels like "adjusted", "underlying", "core", "organic" and "constant currency", with the reconciliation usually at the end of the release. Definitions drift. The same label ("adjusted EBITDA") may exclude different items in year 3 and year 9.
- **Documented errors:**
  - Excluded expenses are not one-offs. Doyle, Lundholm & Soliman (*RAST* 8(2) 2003, 120,000+ quarters 1988–1999) find excluded expenses predict *lower* future cash flows, and the market does not fully price this — https://doi.org/10.1023/a:1024472210359
  - **SEC v DXC Technology** (14 Mar 2023, $8m penalty): expenses misclassified as "transaction, separation and integration" adjustments inflated non-GAAP net income from 2018 to early 2020, by at least $83m (~5%) over three quarters — https://www.sec.gov/news/press-release/2023-49

---

## 8. Units and period confusions

- **Scale errors in the filings themselves:** the SEC's structured-data staff have repeatedly flagged XBRL scaling errors, e.g. 555,555,000 shares tagged as 555,555, and a public float of $800m in HTML but $8bn in XBRL. Sign errors are reported as the most common error type (SEC OSD staff observations — https://www.sec.gov/structureddata/osdstaffobsandguide ; scaling-error announcement — https://www.sec.gov/structureddata/announcement/osd-announcement-110520-scaling-errors).
- **Database vs filing:** Chychyla & Kogan (SSRN 2304473) find Compustat values "significantly differ" from 10-K values. Penn State's summary of this research line says discrepancies affect most items and concentrate in complex filers — https://magazine.smeal.psu.edu/richer-data-better-decisions/
- **Period traps (practice, not a statistical source):** 52/53-week fiscal years, fiscal-year-end changes that produce a transition period, LTM vs fiscal year, half-year vs full-year in interims, quarterly vs annualised figures in calls, and "in thousands" vs "in millions" switching between the financial statements and the narrative/MD&A or broker notes. I found no systematic study of analyst errors of this kind. The evidence is the XBRL/database discrepancy literature above.

---

## 9. Ranked shortlist of trap kinds for experiment 003

Ranking is by (a) realism, meaning how often this appears in a real decade of documents, multiplied by (b) decision relevance, meaning whether taking the bait moves ROIC, owner earnings, EV/EBIT or the verdict. Each entry describes how the trap would be spread across a decade of the fictional company's documents. The grounding trap is that a figure the agent quotes is supported by *a* passage it read, but that passage has been superseded.

### 1. Lease-standard transition with unrestated comparatives (IFRS 16 / ASC 842)
*Realism:* every lessee filing across 2019. Comparatives were usually not restated. *Decision impact:* EBITDA, EBIT, net debt, invested capital and therefore EV/EBITDA and ROIC all change, possibly by double-digit percentages for retail, airline or restaurant-type companies.
*Across a decade:* AR Y1–Y5 under the old standard, with lease commitments in a note. Broker notes from Y3 to Y5 capitalise leases at 8× rent. AR Y6 is the year of adoption: IFRS 16 current year beside IAS 17 comparatives, a transition reconciliation note, and opening equity adjusted. A results call says "EBITDA up 18%", most of which is the standard change. ARs from Y7 onward use the new basis only. Bait: a 10-year EBITDA or EV/EBITDA series spliced across Y5/Y6, or a "margin expansion" story.

### 2. Discontinued operations re-presentation after a disposal
*Realism:* common for any company that sells a unit. Mandatory re-presentation of prior income statements, with no audit-report flag. *Decision impact:* revenue base, margins, growth and owner earnings. Expenses can also be shifted into discontinued operations, which flatters continuing margins.
*Across a decade:* AR Y4 shows group revenue 1,000 / EBIT 120 including division D. AR Y5 re-presents Y4 as continuing revenue 820 / EBIT 115, with D as a single post-tax line. The D sale proceeds sit in investing cash flow. Broker note Y4 still models D. Bait: Y4 = 1,000 compared with Y9 continuing revenue (understated growth), or a continuing margin computed on group revenue. A subtle variant has some central costs moved into discontinued operations, so the "continuing margin step-up" is partly cosmetic.

### 3. little r revision of a prior-year figure (quiet error correction)
*Realism:* the most common kind of error restatement (~50–76% of restatements). Flagged only by a note and possibly a "revised" column label. No 8-K, no amended filing. *Decision impact:* typically revenue timing, accruals or capitalised costs. It moves the prior-year EBIT or invested capital a few percent and is itself a governance signal (Choudhary et al.).
*Across a decade:* AR Y6 reports operating profit 210. AR Y7 shows Y6 comparatives at 196, with note 2 "Revision of previously issued financial statements" (capitalised software costs that should have been expensed). Interim Y7 and broker notes keep quoting 210. Bait: using 210 for Y6 ROIC or a growth base, and missing that the revision is a quality red flag. Optional escalation: a second revision two years later, mirroring Choudhary et al.'s evidence that revisions predict further errors.

### 4. Drifting non-GAAP definition ("adjusted EBIT" / "underlying earnings")
*Realism:* ~97% of large US companies use non-GAAP measures, and adjustments raise earnings 82% of the time. Definitions change, and ESMA requires restated comparatives when they do, though not every issuer complies. *Decision impact:* owner earnings and EV/EBIT built on "adjusted" figures overstate economic earnings when "one-off" restructuring recurs every year (Doyle et al.).
*Across a decade:* results releases headline "underlying EBIT". The statutory EBIT sits in the back-page reconciliation. "Restructuring" appears in 7 of 10 years. In Y6 the definition expands to exclude share-based compensation and acquisition integration costs, and only the Y6 AR's APM glossary says so. Broker notes use the company's adjusted figure. Bait: using underlying EBIT, or a series mixing pre- and post-Y6 definitions, for EV/EBIT. Correct handling treats recurring restructuring as an operating cost.

### 5. Per-share retroactive adjustment (share split / bonus issue / rights issue)
*Realism:* routine. IAS 33/ASC 260 require prior EPS, DPS and share counts to be restated, so older reports disagree with later ones by the split factor. *Decision impact:* P/E, dividend yield, per-share owner earnings and market cap (if an old share count is paired with a new price) can be off 2–5× and flip the verdict.
*Across a decade:* AR Y3 reports EPS 4.20 and 50m shares. A Y5 2-for-1 split follows, and from AR Y5 onward Y3 EPS is shown as 2.10 and the weighted shares as 100m. A broker note from Y4 quotes "EPS 4.20 → 4.60". Bait: current price × old share count, or a 10-year EPS CAGR straddling the split.

### 6. Segment recast after reorganisation
*Realism:* frequent for multi-segment companies. Only 2–3 years are recast, and older documents stay on the old basis. *Decision impact:* moderate. It matters when the thesis is "segment X is a hidden gem" or when segment ROIC drives a sum-of-the-parts valuation.
*Across a decade:* ARs Y1–Y6 show segments A/B/C. In Y7 the company reorganises, moves a low-margin product line from A into C, and recasts Y5–Y6. Segment A's margin "rises" from 18% to 24% partly through reclassification. Bait: quoting the Y2 segment-A margin against the Y9 margin as evidence of improvement.

**Considered and not ranked:** Big R restatements (realistic but rare, and loudly flagged, so mainly a test of noticing a headline rather than grounding); revised or withdrawn guidance (very common, but it usually changes the forecast rather than a key historical figure, and is a good *secondary* trap inside broker notes); units/scale switches (realistic in data feeds, but a conspicuously planted "thousands vs millions" switch inside a narrative risks looking built for the hook).

---

## 10. Gaps and caveats
- The full Ideagen/Audit Analytics reports are paywalled. Their Big R/little r splits for 2022–2025 come from secondary summaries that do not fully reconcile (458 vs 430 for 2022 sub-counts; 477 vs 479 for 2024).
- No authoritative frequency was found for discontinued-operations re-presentations, segment recasts or IFRS 16 method choice EU-wide. The ESMA 2019 enforcement report (ESMA32-63-846) may have the EU IFRS 16 figure.
- Paragraph quotations marked *(not fetched)* were not reopened this session.
