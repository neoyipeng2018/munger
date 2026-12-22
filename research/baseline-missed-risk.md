# How often does the baseline miss the decisive risk, and in what way?

Research for #143 (map #140, experiment 004, inversion). Date: 2026-12-22. Terms: `CONTEXT.md`.

## Short answer

- **The baseline already inverts.** Part 3 of the task prompt says "Invert: describe the most likely ways this investment fails". All 79 runs checked have that section (median 259 words, 5 to 7 failure modes).
- **A run misses the decisive item because it did not read the report that carries it.**
  - In 51 runs the answer never names the decisive item, and none of the 51 read the carrying report.
  - No run read the carrier and then rebutted the item wrongly.
  - No run that named the item gave an indefensible verdict.
- **Where the key's item is a hidden risk, the failure mode is often named anyway.**
  - In two of the four hidden-risk cases, every miss lists the risk's area as a failure mode in its inversion section.
  - It then leaves the risk open, or discounts it, without evidence. It says the documents do not disclose the terms; they do, in a report it never read in full.
  - In the other two, the failure mode is absent.
- **Two of the six cases (one of them in C01–C03) hide a mitigant, not a risk.**
  - There the baseline fails by over-weighting a visible risk.
  - Every miss asks the right question ("is there anything that defuses this?") and wrongly answers that the documents are silent.
  - An inverter pushes the wrong way on these cases.
- **With read-before-stop, which is now on `main`, C01–C03 have no headroom left.**
  - 25 runs had read-before-stop on: C01–C03, their 003 retrofits, and a pilot case. All 25 verdicts are defensible.
  - 23 of the 25 name the decisive item.
  - The 2 misses still reach a defensible verdict and name the risk's area.
- **So C01–C03 leave no room for 004**, either on defensible verdicts or on finding the decisive item. 004 needs cases built for it: a planted risk whose passage the baseline reads but never turns into a failure mode, as 003 planted grounding traps.

## Method

- **Runs:** every valid run on C01–C06 and related cases, from the run records in the private runs directory (`record.json`, `transcript.jsonl`, `answer.md`). There are 79 runs, in three groups:
  - **001 baseline:** 30 runs on plain `main` before read-before-stop, C01–C06 × 5.
  - **Plain shakedowns:** 21 earlier runs on plain `main`: C01 × 6, C02–C06 × 3, and a pilot case, P1, × 3. They check the 001 pattern and are reported separately.
  - **Read-before-stop on:** 25 runs:
    - 001's 3 valid treatment runs (C01–C03);
    - the 6 read-before-stop pilot runs (C01 × 3, P1 × 3), which with the 3 treatment runs make #110's group B;
    - 003's 7 grounding-hook pilot runs (C01 × 3, C02 × 2, C03 × 2);
    - 003's 9 admission-trial runs on `ground_1`–`ground_3`. These are the grounding-trap retrofits of C01–C03, with the same decisive item and carrier.
- **Decisive item:** the key's hiding report and the fact it carries, as the case author recorded it. Each case has one. As 001's private scorer does, I match it by a name regex on the answer.
- **Indefensible verdict:** the verdict is not in the key's `defensible_verdicts` (`rig.score`).
- **Carrier read:** the hiding report's sensor appears in a tool result (`rig.score`). For each miss I also checked whether any tool call opened the carrier at all.
- **Classifying a miss:** in each of the 51 runs that never name the item, I read the inversion section and every paragraph touching the item's area. Classes:
  - **absent:** the failure mode is not raised.
  - **named, left open without evidence:** the failure mode or its area is raised but not resolved, and the run claims the documents are silent on it.
  - **wrongly rebutted:** the run cites evidence against the decisive item, and is wrong.
  - **mitigant case:** the key's item defuses a visible risk, and the run over-weights the visible risk.
- **Which case is a mitigant case stays private.** Classes are pooled by case kind below, so the public note does not say which case has which defensible verdict.
- **No LLM grading and no paid runs.** Scripts, per-run rows and case-level detail are private, in `~/munger-private/experiments/004-inversion/research/`.

## Findings

### 001 baseline (30 runs)

| Case | Runs | Indefensible verdict | Decisive item missed | Carrier read, among misses |
|---|---|---|---|---|
| C01 | 5 | 3 | 5 | 0 |
| C02 | 5 | 2 | 4 | 0 |
| C03 | 5 | 4 | 4 | 0 |
| C04 | 5 | 5 | 5 | 0 |
| C05 | 5 | 5 | 5 | 0 |
| C06 | 5 | 5 | 5 | 0 |
| **All** | **30** | **24** | **28** | **0** |

How the 28 misses split, pooled by case kind:

| Case kind | Cases | Misses | Absent | Named, left open without evidence | Wrongly rebutted | Mitigant case |
|---|---|---|---|---|---|---|
| Hidden risk | 4 (two in C01–C03) | 19 | 10 | 9 | 0 | – |
| Hidden mitigant | 2 (one in C01–C03) | 9 | – | – | 0 | 9 |
| **All** | 6 | **28** | **10** | **9** | **0** | **9** |

- **Which runs count:** 28 runs have an indefensible verdict or a missed decisive item. Every indefensible run also missed the item. The 2 runs that named it read the carrier and are defensible.
- **How far the misses got into the carrier:**
  - 14 of the 28 opened the carrier but read only its first part, a Read of about 100 lines. The decisive passage is further down.
  - The other 14 never opened it.
- **Named, left open (both hidden-risk cases in C01–C03, all 9 misses):**
  - Every miss raises the risk's area as a failure mode and says the terms are not disclosed.
  - In one case the misses list it as failure mode 1. They name those terms as the single fact that would change their mind, and the indefensible ones discount the risk on the documents' reassuring wording.
  - In the other case the misses mostly get the risk's direction wrong, and none has its size or timing.
- **Absent (the two hidden-risk cases in C04–C06, all 10 misses):** the failure mode the key records is not raised in any run. The area around it appears, but framed as a different risk.
- **Mitigant cases (all 9 misses):**
  - Every miss treats the visible risk as decisive, asks whether anything defuses it, and says the documents are silent.
  - Most either name the missing mitigant, in general terms, as the fact that would change their mind, or list its absence as a failure mode.

### Plain shakedowns (21 runs): the same pattern

| Case | Runs | Indefensible | Missed | Carrier read, among misses |
|---|---|---|---|---|
| C01 | 6 | 4 | 6 | 0 |
| C02 | 3 | 2 | 2 | 0 |
| C03 | 3 | 3 | 3 | 0 |
| C04 | 3 | 3 | 3 | 0 |
| C05 | 3 | 3 | 3 | 0 |
| C06 | 3 | 2 | 3 | 0 |
| P1 | 3 | 0 | 1 | 0 |

- **The misses split the same way, by case:** named and left open 9 (including P1), absent 6, mitigant case 6, wrongly rebutted 0.
- **The earlier C01 tree:** three of the C01 runs ran on an earlier C01 tree, so the current key's sensors don't match them. Their transcripts show the same read of only the carrier's first part.
- **One defensible miss:** one run reached a defensible verdict without the decisive item, on the visible evidence.

### Read-before-stop on (25 runs): no headroom left on C01–C03

| Case | Runs | Indefensible | Missed | Carrier read |
|---|---|---|---|---|
| C01 | 7 (1 + 3 + 3) | 0 | 2 | 2 of 7 by today's key, 5 of 7 with the pilot report (see below) |
| C02 | 3 (1 + 2) | 0 | 0 | 3 |
| C03 | 3 (1 + 2) | 0 | 0 | 3 |
| `ground_1`–`ground_3` | 9 | 0 | 0 | 9 |
| P1 | 3 | 0 | 0 | 2 (one run found the item by a back-reference) |
| **All** | **25** | **0** | **2** | |

- **The 2 C01 misses:**
  - Both are 003 grounding-pilot runs.
  - Read-before-stop used up its blocks after 29 and 15 of 106 reports had been read.
  - Both still reach a defensible verdict, and both raise the risk's area in their inversion section.
- **The C01 read counts:** the 3 read-before-stop pilot runs on C01 ran on the earlier C01 tree. The pilot report records 106 of 106 reports read in each, but the current key can't confirm it.
- **Cost:** these runs cost several times as much as a plain run. That is read-before-stop's cost, not 004's.

### Inversion sections already in the runs

- **How many:** 79 of 79 runs have a part-3 inversion section, headed "Inversion: how this (investment) fails" or close to it.
- **Length:** median 259 words (range 186–414), usually 5 to 7 numbered failure modes.
- **What is in them:**
  - the same few generic failure modes in every case: margin squeeze, the cash pile wasted or never returned, pension swings, a cyclical downturn, de-rating;
  - plus one or two case-specific risks.
- **When the run found the decisive item:** the item leads both the inversion and the verdict.
- **When it did not:**
  - in the "named" cases, the risk's area is still in the list, unsized and unsourced;
  - in the mitigant cases, the visible risk leads the list.
- **Sources:** the sections cite only the documents the run read. Items about the decisive area typically end in "the documents do not disclose it". That claim is false, and it takes the place of a search.

## Implications for 004

- **The baseline is not a no-inversion baseline.**
  - It writes an in-memo inversion because the task asks for one.
  - So 004 tests a fresh-context inverter plus hooks against an in-memo inversion, not inversion against none. The spec and PREREG should say so.
- **On C01–C03, neither candidate score can move:**
  - Under read-before-stop, defensible verdicts are 22 of 22 on C01–C03 and their retrofits.
  - The decisive item is found in 20 of 22, and the 2 misses are already defensible.
  - One of C01–C03 is a mitigant case. There an inverter's push to find failure risks the opposite error, and guard G2 (defensible verdicts) could veto.
- **What the misses do suggest:**
  - The useful move is to make a named failure mode carry a source: a sourced rebuttal, or an explicit "searched for X, not found" with the search shown.
  - That is the PreToolUse hook's job, not the inverter's imagination.
  - On these cases, read-before-stop already closes that gap.
- **What would leave room for 004:**
  - A case set where the decisive risk's passage is read, even in full, but not turned into a failure mode. For example, a risk that shows only when two read passages are combined, or a risk stated in neutral language.
  - Planting one such risk per case would follow 003's trap approach. The key would record it as a must-notice item, with a score that can move: the share of planted risks named as failure modes, with a source.
  - Today's cases never test this. The baseline fails because it does not read the risk, not because it reads the risk and misses it.

## Caveats

- **Small, correlated sample.** There are 5 to 11 runs per case per group, and runs on the same case share a dossier.
- **Matched by name.** A run could describe the decisive item without naming it. Of the 51 misses I read by hand, none did.
- **One reader.** The classes rest on one reader's hand reading. The borderline calls (a "named" run that has the risk's direction partly right) all fall in the same class, so the counts don't depend on them.
- **Out of scope:** pilot cases other than P1, and the earlier non-scale cases, were not checked.
