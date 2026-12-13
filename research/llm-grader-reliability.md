# Can an LLM grader score runs reliably against a binary checklist?

Resolves issue #3 (map: #2). Researched 2026-12-13.

## Answer

Yes, for **concrete, observable checklist items graded one at a time against a reference**, provided the grader is calibrated against a hand-graded set before you trust it. Expect a **per-item disagreement with a careful human of roughly 5–10% on concrete items** ("noticed X", "verdict in range") and **plausibly 10–20% on judgement-laden items** ("fell for trap Y", "reasoning was sound"). The dominant error is **leniency** (marking a miss as a hit), not random noise. These figures are extrapolations from the literature, not measurements on this rig, so the first job of the rig is to measure them (see Calibration).

## Evidence

### Agreement with humans

- **Binary correctness against a reference, the closest analogue to our checklist.** Thakur et al., *Judging the Judges* (GEM 2025), had 13 judges grade answers as correct/incorrect against reference answers on TriviaQA. Humans agreed with each other at 98.5% (Scott's π 0.96). The best judges (Llama-3/3.1 70B, GPT-4 Turbo) reached π 0.87–0.88, "well below" humans, and their scores could still differ from human scores by up to 5 points. Smaller judges were much worse. Percent agreement was high for almost every judge, so it hides the differences between them; the authors recommend reporting a chance-corrected statistic (π or κ) alongside it. https://arxiv.org/abs/2406.12624 (numbers from https://arxiv.org/html/2406.12624v6)
- **Pairwise open-ended preference.** Zheng et al., *Judging LLM-as-a-Judge* (NeurIPS 2023): GPT-4 agreed with experts 85% of the time when ties are excluded, against 81–82% between humans, and 66% when ties are included. Open-ended preference is a harder, fuzzier task than a binary checklist item. https://arxiv.org/abs/2306.05685 (numbers from https://arxiv.org/html/2306.05685v4)
- **Reliability varies by task.** Bavaresco et al., *JUDGE-BENCH* (ACL 2025), across 20 annotated datasets and 11 LLMs, found "substantial variance across models and datasets": reliability depends on the property judged and on how expert the human annotators are. LLM judges "should be carefully validated against human judgments before being used as evaluators." https://arxiv.org/abs/2406.18403

### Checklists beat holistic scores

- Lee et al., *CheckEval* (EMNLP 2025): decomposing the criteria into binary yes/no questions, instead of Likert scores, raised average agreement across 12 evaluator models by 0.45, cut score variance, and correlated strongly with humans. Each score traces to individual binary decisions. https://arxiv.org/abs/2403.18771
- So the map's binary per-case checklist is already the right shape.

### Known biases and how they apply here

| Bias | Evidence | Applies to this rig? | Mitigation |
|---|---|---|---|
| **Leniency** (marking incorrect as correct) | Most judges in Thakur et al. had an estimated leniency P+ well above 0.5 (GPT-4 Turbo 0.69, Llama-3 70B 0.90), and leniency tracked alignment at r = 0.98 | **Yes, the main risk.** An answer that loosely gestures at X gets credit for "noticed X" | Require a verbatim quote as evidence; check the quote in code; no valid quote ⇒ FAIL |
| **Verbosity / keyword density** | Zheng et al.: a padded "repetitive list" fooled Claude-v1 and GPT-3.5 91% of the time, GPT-4 9% | **Yes, and it differs between arms.** A harness addition that makes answers longer, or makes them name-check every lens ("moat", "inversion"), can win items without better judgement | Items say what must be *concluded*, not which words must appear; give FAIL examples of mention-without-substance; human spot-check targets arms that got longer |
| **Self-preference** (a judge favours its own outputs) | Panickssery et al.: LLMs recognise their own generations, and self-recognition correlates linearly with self-preference. Zheng et al.: Claude-v1 rated itself ~25% higher than humans did | Weakly. Both arms are Sonnet, so the bias mostly cancels in a baseline-vs-treatment comparison. It still inflates absolute scores | Compare arms, not absolute scores. Optional cross-family check later (panels: Verga et al.) |
| **Position bias** | Wang et al.: order alone let Vicuna-13B beat ChatGPT on 66/80 queries. Zheng et al.: Claude-v1 was consistent under swapped order only 23.8% of the time | Barely. Grading is absolute per item, not pairwise. Matters only for the human blind ranking, or if pairwise LLM ranking is added | Grade one answer at a time. For any pairwise comparison, run both orders and count a win only if it holds in both |
| **Anchoring across attributes; inconsistency** | Stureborg et al.: judges anchor in multi-attribute judgements, agree poorly across samples, and are sensitive to trivial prompt changes. They also prefer low-perplexity text | **Yes** if all items share one call | One item per call; run each item ≥3 times and flag splits |
| **Weak reasoning on checkable facts** | Zheng et al.: math-grading failures fell from 70% (default) to 30% (chain-of-thought) to 15% (with a reference answer) | **Yes** for numeric items ("verdict in range") | Give the reference; extract the number with the LLM and compare it in code |
| **Prompt complexity** | Thakur et al.: strong judges held up, or improved slightly, with longer guidelines. Weaker judges degraded | Moderate. Sonnet is a strong judge, but keep each item's prompt short and specific | One short rubric per item |

### Anthropic's own guidance

- Platform docs, *Create strong empirical evaluations* → "Tips for LLM-based grading": "Have detailed, clear rubrics", "Be empirical or specific" (e.g. output only correct/incorrect), "Encourage reasoning: Use a grader model with thinking on … This increases evaluation performance, particularly for tasks requiring complex judgment." The example code notes: "Generally best practice to evaluate with a different model from the one used to generate the evaluated output." The same page favours volume of automated grading over a few hand-graded questions. https://platform.claude.com/docs/en/test-and-evaluate/develop-tests
- Anthropic Engineering, *Demystifying evals for AI agents*: grade "each dimension with an isolated LLM-as-judge rather than using one to grade all dimensions"; give the judge an option to return "Unknown" when it lacks information; model graders "should be closely calibrated with human experts", after which human review "only occasionally" is enough; "read the transcripts and grades from many trials"; model graders are non-deterministic, so run multiple trials. https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents

## Recommended grading protocol

1. **Write answer-key items as observables.** Each item is one binary claim about the answer, with one line saying what counts as PASS and one example of a near-miss that is a FAIL (e.g. "names the customer concentration" without concluding it threatens pricing power → FAIL). Tag each item `concrete` or `judgement` so error rates can be reported separately.
2. **One item per grader call.** Sonnet, thinking on (medium effort). The grader sees the case's reference note for that item and the run's final answer only. Strip branch names, harness metadata and anything else that reveals the arm.
3. **Evidence before verdict.** The output is structured: `quotes` (verbatim spans from the answer), `reasoning`, then `verdict ∈ {PASS, FAIL, UNKNOWN}`. A script checks that every quote occurs verbatim in the answer. For "noticed X" items, a PASS without a valid quote becomes FAIL. For "fell for trap Y" items, a PASS also needs the quote that shows the trap was taken.
4. **Code where possible.** For "verdict in defensible range", the LLM only extracts the verdict and price or value. The range check runs in code.
5. **Three samples per item, majority vote.** Any split (2–1) or UNKNOWN goes to a human-review queue. The split rate is a free uncertainty signal per item.
6. **Same grader, same batch, both arms.** Grade baseline and treatment runs with the same model snapshot and prompt version, interleaved, so that grader bias (self-preference, leniency) is common-mode and cancels in the comparison. Record grader model ID and prompt hash with every score.
7. **Calibrate before trusting, then audit.** Before the first experiment, hand-grade a calibration set: at least the first 2 cases × all runs × all items, which is on the order of 100+ item judgements. Report per-item-type percent agreement **and** Cohen's κ. Proceed when concrete items reach ≥90% agreement and κ ≥ 0.8. Below that, rewrite the item rubric (usually the fix), not the protocol. After that, keep the map's blind human spot-check (e.g. 1 in 5 runs) and look especially for leniency and arm-correlated errors, such as a treatment that pads answers.

## What the error rate means for the experiment

- With 5 cases × 3 runs per side and perhaps 5–8 items per case, a 5–10% per-item grader error is a few wrong items per arm. That is tolerable **if the error is non-differential**, because it adds noise but not bias. Report deltas between arms paired by case, not absolute scores. Miller, *Adding Error Bars to Evals*, gives the statistics for comparing two models on the same questions and for sizing an eval: https://arxiv.org/abs/2411.00640
- The dangerous case is **differential** error: a harness addition that changes answer style (length, lens vocabulary) in a way a lenient grader rewards. Steps 3 and 7 exist to catch this. When an arm "wins", check whether its answers also got longer, and hand-check its newly passed items before merging.

## Gaps and caveats

- No published study measures Sonnet specifically on investment-judgement checklists. The 5–10% and 10–20% figures extrapolate from reference-guided QA (Thakur) and from open-ended preference (Zheng) studies, and need confirming by the calibration step.
- Several sources were read at the abstract level only (Panickssery, Stureborg, Verga, Ye et al. *Justice or Prejudice?* https://arxiv.org/abs/2410.02736, which catalogues 12 judge biases and finds "significant biases persist in certain specific tasks"). Their qualitative claims are cited, not their numbers.
- The grader and the agent are the same family (Sonnet), against Anthropic's stated best practice. That is acceptable for between-arm comparison, as argued above. If absolute scores ever matter, add a cross-family or larger-model check on a sample.
