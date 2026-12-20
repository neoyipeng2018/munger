# How existing methods check that an LLM answer is attributable to its sources

Research for issue #112 (map #109). Feeds experiment 003, which tests a Stop hook that blocks a headless run from finishing while a **Claim** in the final verdict is not **Grounded** (see `CONTEXT.md`), and the experiment's scorer, which must work independently of the hook.

Sources are the primary papers and official docs, read in full text where possible. Section and table references are given so each figure can be checked. Estimates that no source measured are marked **[estimate]**.

---

## 1. Summary

| Method | Claim unit / extraction | Support judgment | Reported agreement with humans | Cost | Weakness on numbers |
|---|---|---|---|---|---|
| ALCE citation recall/precision | Each output **sentence** is a statement. No decomposition. | T5-11B NLI model (TRUE) checks whether the concatenated cited passages entail the sentence | Cohen's κ 0.698 (recall), 0.525 (precision). Accuracy against human labels 85.1% / 77.6% | One 11B forward pass per sentence or citation | General NLI models are weak at quantities (see EQUATE). Cannot score "partial support" |
| RAGAS faithfulness | LLM rewrites each answer sentence into one or more statements | LLM judges each statement against the context; score = supported / total | 0.95 accuracy on 50 **pairwise** comparisons (WikiEval) | About 2 LLM calls per answer | The validation does not test per-statement accuracy or numbers |
| FActScore | LLM splits text into **atomic facts** (about 4.4 per sentence) | Retrieve passages, then ask an LM (plus a nonparametric check) whether the passages support the fact | Aggregate score within 2% of the human score. Per-fact F1 for spotting unsupported facts only 53–83 (Table 9) | Human labelling costs $4 per generation. The estimator is cheap | Good on totals, mediocre on individual facts. Not designed for arithmetic |
| SAFE | LLM splits into facts and rewrites each to be self-contained. Irrelevant facts are dropped | Several rounds of Google search, then an LLM reasons over the results | 72% per-fact agreement with crowd labels. SAFE was right in 76% of 100 disagreements | $0.19 per response vs $4 for human labels | Open-web search. Not built for a closed source set |
| AlignScore | Splits context into chunks and claim into sentences. Takes the max over chunks, then averages over sentences | 355M RoBERTa "alignment" classifier trained on 4.7M examples | 70.4 BAcc on LLM-AggreFact | About $0.20 per 13K claims | Same numeracy limits as NLI models |
| MiniCheck | Sentence-level claims. Decomposition was **not** needed in their tests | 770M Flan-T5 trained on synthetic multi-sentence-reasoning data | 74.7 BAcc, close to GPT-4 (75.3) and Claude-3 Opus (74.1) | About 400× cheaper than GPT-4 | Not evaluated on numbers. The benchmark ceiling is about 75 BAcc, even for frontier LLMs |
| Exact quote matching (GopherCite, Claude Citations API) | The model emits a quote alongside each claim | String or pointer check that the quote really occurs in the source | GopherCite: 80% / 67% of answers rated high-quality (NQ / ELI5). The quote check itself is exact | Free to check | Proves the quote exists, not that it supports the claim. Cannot cover derived numbers |
| Numeric / financial verification (FinQA, TAT-QA, FinDVer, QuanTemp, EQUATE) | Claim given, or question plus table | Program execution, or an LLM with CoT over text and tables | FinDVer: best LLM (GPT-4o) 76.2% vs human experts 93.3%. QuanTemp: best macro-F1 58.3 | Varies | This is the hard case. Errors come from extracting the wrong value, wrong scale or units, and arithmetic slips |

**Bottom line.** Model-based checkers agree with humans about 70–85% of the time per claim, and they are weakest on numbers and derived figures. Exact matching is precise but only proves that a string occurs somewhere. Our setting is unusually favourable to deterministic checking: the sources are closed, the sources are exactly what appeared in tool results, most claims are numbers, and the case author already holds the ground truth.

---

## 2. Method by method

### 2.1 ALCE: citation recall and precision
Gao et al., *Enabling Large Language Models to Generate Text with Citations*, EMNLP 2023 ([arXiv 2305.14627](https://arxiv.org/abs/2305.14627); [repo](https://github.com/princeton-nlp/ALCE)).

- **Claim extraction.** None. Each output sentence `s_i` is a statement, carrying the citations `C_i` attached to it (§2.2).
- **Support judgment.** The NLI model `TRUE` (T5-11B, `google/t5_xxl_true_nli_mixture`) is applied to `ϕ(concat(C_i), s_i)`. Citation recall is 1 for a sentence only if it has at least one citation and the concatenated citations entail it. Citation precision flags a citation as irrelevant if it neither entails the sentence alone nor is needed in combination (§2.2). This follows the AIS framework (Rashkin et al.): "s_i is true based solely on concat(C_i)".
- **Agreement.** §6: Cohen's κ against humans is 0.698 for citation recall ("substantial") and 0.525 for citation precision ("moderate"). App. G.5: accuracy against human gold labels is 85.1% (recall) and 77.6% (precision). For detecting insufficient citations, recall is 82.3% and precision 84.2%.
- **Failure modes.** Limitations section: "the NLI model cannot detect the case of 'partially support'", which lowers citation precision relative to humans. A sentence-level unit bundles several facts, so one correct number can carry an unsupported one. Nothing in the method handles numbers specially.

### 2.2 RAGAS faithfulness
Es et al., *RAGAS: Automated Evaluation of Retrieval Augmented Generation*, EACL 2024 demo ([arXiv 2309.15217](https://arxiv.org/abs/2309.15217)).

- **Claim extraction.** An LLM is prompted to "create one or more statements from each sentence" of the answer (§3).
- **Support judgment.** An LLM gives a verdict for each statement given the context, with a brief explanation first. Faithfulness `F = |V| / |S|`, the share of statements supported.
- **Agreement.** Table 1 reports 0.95 accuracy on WikiEval faithfulness. However, this is a **pairwise** test on 50 Wikipedia pages: the judge only has to pick which of two answers is more faithful, where one was written with the context and one without it (§4). That is an easy contrast. It does not measure per-statement accuracy, and the test set does not target numbers.
- **Takeaway.** The decompose-then-verify recipe is sound, but the headline 0.95 does not carry over to grading individual financial claims.

### 2.3 FActScore
Min et al., *FActScore: Fine-grained Atomic Evaluation of Factual Precision in Long Form Text Generation*, EMNLP 2023 ([arXiv 2305.14251](https://arxiv.org/abs/2305.14251); [repo](https://github.com/shmsw25/FActScore)).

- **Claim extraction.** An **atomic fact** is "a short statement that each contain[s] one piece of information". InstructGPT produced the splits, which humans then edited. ChatGPT output averaged 4.4 atomic facts per sentence (§3).
- **Support judgment.** Each fact is checked for whether it is *supported by a given knowledge source*, not whether it is globally true. Humans label facts Supported or Not-supported, with 96% / 90% / 88% inter-annotator agreement (§3.3). The automatic estimator retrieves passages and asks an LM, optionally combined with a nonparametric masked-LM probability ("Retrieve→LM + NP").
- **Accuracy.** The headline is "<2% error rate", but that is the error in the **aggregate** score per model (§4). Per-fact F1 for detecting Not-supported facts is 83.2 / 70.5 / 53.3 on InstructGPT / ChatGPT / PerplexityAI outputs (App. B.2, Table 9). The authors say plainly that a low aggregate error can coexist with poor individual decisions, because errors in both directions cancel (Fig. 4).
- **Cost.** Human labelling costs $4 per generation (§3.3). The automatic estimator made a $26K human evaluation affordable.
- **Relevance.** Retrieval mattered a lot. Checking without retrieved context did much worse (Table 9). That supports grading each claim against retrieved transcript passages, not the whole transcript at once.

### 2.4 SAFE (Search-Augmented Factuality Evaluator)
Wei et al., *Long-form factuality in large language models*, NeurIPS 2024 ([arXiv 2403.18802](https://arxiv.org/abs/2403.18802); [repo](https://github.com/google-deepmind/long-form-factuality)).

- **Claim extraction.** The LLM (1) splits the response into individual facts, (2) **revises each to be self-contained**, replacing vague references such as "he" or "the company" with the entity (§3, Fig. 1), and (3) drops facts not relevant to the prompt.
- **Support judgment.** Several rounds of Google Search queries, then the LLM reasons over the results.
- **Accuracy.** 72% agreement with FActScore crowd labels on about 16k facts. On 100 sampled disagreements, SAFE was right in 76% of cases versus 19% for the crowd (§4). The researchers relabelled those disagreements themselves with full internet access, so crowd labels are a noisy gold standard.
- **Cost.** $0.19 per response (GPT-3.5-Turbo plus the Serper search API) versus $4 for humans, which is more than 20× cheaper (§4).
- **Failure modes.** The main ones are reasoning errors, search failures, and, less often, revision errors (App. A.3).
- **Relevance.** The self-contained rewrite step is directly useful. "Margin expanded to 18%" needs company, period and metric attached before it can be checked.

### 2.5 NLI and entailment checkers: AlignScore, MiniCheck
- **AlignScore.** Zha et al., ACL 2023 ([arXiv 2305.16739](https://arxiv.org/abs/2305.16739); [repo](https://github.com/yuh-zha/AlignScore)). A 355M RoBERTa alignment function trained on 4.7M examples from 7 tasks. It splits the context into chunks and the claim into sentences, takes the max over chunks and averages over sentences. The authors report it matching or beating ChatGPT- and GPT-4-based metrics on 22 datasets.
- **MiniCheck.** Tang, Laban & Durrett, EMNLP 2024 ([arXiv 2404.10774](https://arxiv.org/abs/2404.10774); [repo](https://github.com/Liyan06/MiniCheck)).
  - It introduces the LLM-AggreFact benchmark of 10 grounding datasets, scored by balanced accuracy.
  - Results (Table 2, no per-dataset threshold): MiniCheck-FT5 (770M) 74.7, GPT-4 75.3, Claude-3 Opus 74.1, AlignScore 70.4, T5-NLI-Mixed (the ALCE-style checker) 61.0.
  - Cost (Table 3): about $0.24 to check the 13K-claim test set on a GPU, "more than 400 times cheaper" than GPT-4.
  - §7: claim decomposition was **not needed** in their setting.
- **Numeracy.** EQUATE (Ravichander et al., CoNLL 2019, [arXiv 1901.03735](https://arxiv.org/abs/1901.03735)) tested 9 NLI models on quantitative reasoning. They "do not achieve an absolute improvement over a majority-class baseline". A symbolic quantity module did better on the numeric cases. Neither AlignScore nor MiniCheck reports results on numeric or derived claims.
- **Takeaway.** Small entailment models are cheap and roughly as good as frontier LLMs on general grounding. But the ceiling is about 75 BAcc, and there is no evidence they handle "EV/EBIT of 7.9×" against a balance sheet. AttributionBench (Li et al., 2024, [arXiv 2402.15089](https://arxiv.org/abs/2402.15089)) reaches the same conclusion: even a fine-tuned GPT-3.5 gets only about 80% macro-F1 on binary attribution. Most errors come from "nuanced information" that the model misses.

### 2.6 Exact quote matching
- **GopherCite.** Menick et al., 2022 ([arXiv 2203.11147](https://arxiv.org/abs/2203.11147)). The answer carries "a verbatim quote extracted from" a source. "Constrained sampling ensures that the model quotes are verbatim from the claimed source", and the expressions can alternatively be parsed post hoc (§2). Humans still had to judge whether the quote *supports* the answer: 80% (NQ) and 67% (ELI5) were rated high-quality. Verbatim does not mean supportive.
- **Claude Citations API** ([docs](https://platform.claude.com/docs/en/build-with-claude/citations)). Citations "are guaranteed to contain valid pointers to the provided documents", and `cited_text` does not count toward output or input tokens. Anthropic reports it is "significantly more likely to cite the most relevant quotes" than prompt-based quoting. This is an API feature for documents passed in the request. It does not apply directly to Claude Code tool results, but it shows that the pointer check is deterministic while relevance is not.
- **Failure modes.**
  - A quote can exist and still not support the claim, for example the right number under the wrong label or period.
  - Paraphrased claims have no quote.
  - Derived figures cannot be quoted at all.
  - Whitespace, markdown and table rendering in tool output (such as `cat -n` line prefixes or PDF-to-text artefacts) break naive substring matching, so normalisation is required.

### 2.7 Numeric and financial claim verification
- **FinQA.** Chen et al., EMNLP 2021 ([arXiv 2109.00122](https://arxiv.org/abs/2109.00122)). QA over earnings reports, graded by executing a gold **program** (execution accuracy). Financial experts scored 91.16% execution accuracy; non-expert crowd workers scored 50.68% (§3.3). Grading numbers needs domain expertise, or a program.
- **TAT-QA.** Zhu et al., ACL 2021 ([arXiv 2105.07624](https://arxiv.org/abs/2105.07624)). Hybrid table and text QA from financial reports. Only 38% of questions are direct lookups. The rest need subtraction, division, averaging, counting and so on (Table 1). Answers carry an explicit **scale** (thousand, million, billion, percent), and scale is part of correctness. Human experts score 90.8 F1.
- **FinDVer.** Zhao et al., EMNLP 2024 ([ACL Anthology](https://aclanthology.org/2024.emnlp-main.818); [arXiv 2411.05764](https://arxiv.org/abs/2411.05764)). Claim verification over long financial documents mixing text and tables, with 4,000 expert-annotated examples (the EMNLP version). Best LLM: GPT-4o at 76.2% versus human experts at 93.3%. Error analysis (§5.5) found four categories: **extraction errors** (wrong context, or the wrong cell even when the right table was found), **numerical reasoning errors**, missing domain knowledge, and **computation errors** in intermediate steps.
- **QuanTemp.** Venktesh et al., SIGIR 2024 ([arXiv 2403.17169](https://arxiv.org/abs/2403.17169)). Real-world numerical claims (comparative, statistical, interval, temporal). The best baseline reaches 58.32 macro-F1. The paper evaluates ClaimDecomp- and ProgramFC-style decomposition for numerical claims.
- **Takeaway.** The literature's answer for derived numbers is to **execute the arithmetic** (FinQA programs) rather than ask a model whether it looks right. An LLM verifier on financial documents loses about 17 points against experts, mostly through mis-extraction and arithmetic.

---

## 3. Failure modes that matter for our Claims

| Failure | Example | Deterministic matcher | NLI / LLM checker |
|---|---|---|---|
| Rounding | Source 12.46%, claim "12.5%" or "~12%" | Misses unless it compares at the claim's precision | Usually fine |
| Scale and units | "$1,234m" vs "1.23bn" vs "1,234,000 (in thousands)" | Needs a scale normaliser. Units stated in table headers are easy to miss | Frequent source of errors (TAT-QA scale; FinDVer extraction errors) |
| Sign and format | "(45)" meaning −45, "–3.2%", basis points vs percent | Needs parsing rules | Error-prone (EQUATE) |
| Right number, wrong label or period | FY23 revenue quoted as FY24 | **Misses.** The number exists in the transcript | Catches it only if the claim states the label and the passage is retrieved |
| Coincidental collision | "12%" occurs somewhere in a 300-page dossier | **Misses.** Short numbers almost always occur somewhere | Not affected |
| Derived figure | ROIC 18% from EBIT, tax and invested capital | Only works if the arithmetic is shown and parseable | Poor. Arithmetic slips (FinDVer computation errors) |
| Non-numeric fact | "The founder still owns 40% and chairs the board" | Only the number is checkable | Needed |
| Non-claims caught by regex | Years, "3 risks", price from the task prompt, the agent's own targets | **False block** unless filtered | Classified correctly in most cases |
| Partial support | Two facts in one sentence, one supported | Fine if each number is checked separately | Sentence-level NLI misjudges it (ALCE Limitations) |

---

## 4. Recommendations

### 4.1 Can the hook be deterministic? Yes for numbers, but only if the agent shows its work. Use a model call only as a fallback.

**Recommended hook design.** A deterministic check, plus a repair request the agent can satisfy.

1. **Extract numeric tokens** from the final verdict with a regex that understands currency, %, ×, bps, m/bn/k, parentheses as negatives, and ranges. Drop years (1900–2100 next to FY or a date), list counts, and any number present in the **task prompt**. The share price comes from the prompt, not from a tool result.
2. **Build the grounded-number set** from tool results only. Normalise each number to a canonical value with scale. Record its report and passage (a line window of about ±2 lines), and whether the report's sensor was seen. The sensor check is the existing "read" definition.
3. **Match at the claim's precision.** A claim value `v` shown to `d` decimal places (or `k` significant figures) matches a source value `s` if `round(s, d) == v` after aligning scale. Also allow ±1 unit in the last digit for "~" or "about". Try the scale variants: ×10³, ×10⁶, %↔fraction.
4. **Require a label in the passage.** A match counts only if the source passage also contains a metric keyword from the claim's sentence, such as revenue, EBIT, net debt or the fiscal year. This is cheap and removes most coincidental collisions.
5. **Derived figures.** Require an explicit calculation in the verdict, for example `EV/EBIT = (mkt cap 412 + net debt 88) / EBIT 63 = 7.9×`. Parse it, check that each operand is grounded (steps 3–4), recompute, and accept within the displayed precision. The price is allowed as an operand because it comes from the prompt. This mirrors FinQA's program execution.
6. **On failure, block with a specific message.** List each unmatched number and ask the agent to read the report it came from, show the calculation, or remove the number. The agent does the repair, so the hook needs no model call.
7. **Non-numeric factual claims cannot be checked with strings.** Either exclude them from the hook (scope it to numbers and say so in the PREREG) or add an optional cheap model call for them (Haiku-class LLM, or MiniCheck-FT5 if a local model is acceptable) against the top-k retrieved tool-result passages. Exclusion is the simpler and more honest first version.

**Expected error rates [estimate].** No primary source measures regex number matching against agent transcripts, so these are reasoned estimates to be replaced by a pilot measurement.
- **False blocks** (a grounded number gets blocked):
  - Without the filters in step 1 and the precision rule in step 3, probably 20–40% of runs would see at least one false block, from years, prompt-supplied price, rounding and scale.
  - With them, probably under 5% of numeric claims. The remainder is mostly derived numbers stated without shown arithmetic, which the rule *intends* to block, and odd formats.
  - A false block costs one extra turn, not a failed run. The hook needs a max-retries guard, as the experiment-001 Stop hook already had.
- **Misses** (an ungrounded number passes):
  - **Fabricated numbers** with 3 or more significant figures: very low (around 1–2%), because random collisions with label co-occurrence are rare.
  - **Short numbers** (one or two significant figures, such as "12%" or "3×"): substantial without the label rule, perhaps 20–50% given hundreds of numbers per dossier. Moderate with it.
  - **Right number, wrong label or period** (mis-attribution): this is the main residual miss, perhaps 10–30% of such errors, because the label rule is keyword-based. The scorer, not the hook, has to catch these.

**Measure before freezing.** Label the numeric claims in about 10 existing transcripts by hand, for example from experiment 001 runs, and report the hook's false-block and miss rates in the PREREG as hook diagnostics.

**Alternative: quotes in the verdict.** Make the agent attach `[Report §, "verbatim quote"]` to each claim, and have the hook verify the quote occurs, after normalisation, in a tool result and contains the number. This is fully deterministic and gives exact passage attribution, as in GopherCite and the Citations API. It changes the verdict's format, though, so it confounds verdict-quality scoring, and quotes can still be non-supportive. It is better as a second experiment than as the first hook.

### 4.2 How the experiment's scorer should extract and grade Claims

The scorer must be **independent of the hook**: a different mechanism, run offline on the full Transcript, and never shown the hook's output.

1. **Case-side ground truth (cheapest, most accurate).** Since the case author writes the dossier, add a machine-readable **fact table** to the answer key. Each row holds the metric, period, value, unit and scale, the report and passage location, and, for key derived metrics (ROIC, EV/EBIT, owner earnings), a formula over other rows. This turns most grading into structured lookups and program execution, which is the FinQA/TAT-QA approach and the only one with expert-level accuracy on finance.
2. **Claim extraction (LLM, SAFE/FActScore style).** A strong model splits the final verdict into **atomic, self-contained** claims. Each record holds:
   - `{text, type: numeric|factual|judgement|verdict, metric, period, value, unit, scale, derived: bool, shown_calc}`
   - The judgement and verdict types are excluded from scoring, per the glossary.

   Run extraction twice, or with two models, and inspect the disagreements, which catches missed claims. Strip the agent's citations and quotes before extraction so that hook-arm verdicts are not graded more leniently just for looking sourced.
3. **Grading, as a cascade.**
   - (a) **Numeric, direct.** Match `(metric, period, value)` against the fact table at the claim's precision (rule 3 above). Then require that the row's report passage appeared in a tool result. The sensor proves the whole report was read; for a finer check, look for the passage text itself. Result: Grounded, or Ungrounded with reason "wrong value" or "not read".
   - (b) **Numeric, derived.** Grounded if every input passes (a) and the shown calculation recomputes within tolerance. Otherwise, if no calculation is shown, grade it as **ungrounded but correct** or **ungrounded and wrong** by comparing with the fact-table formula. Recording both lets the analysis separate "did not show working" from "made it up".
   - (c) **Numeric not in the fact table, or factual claims.** Retrieve the top-k tool-result passages (BM25 over the transcript, plus all passages containing the number) and ask an LLM judge to label Supported / Not supported / Not a claim. Retrieval is essential (FActScore Table 9). Use a different model or prompt family from anything in the harness.
4. **Validate the scorer before trusting it.** Hand-label about 150–200 claims drawn from both arms. Report Cohen's κ for Grounded vs not, overall and separately for numeric, derived and factual claims. Target κ ≥ 0.7, about ALCE's citation-recall level, with per-type accuracy of at least 85%. Expect the LLM-judged factual slice to be weakest (75–85%, consistent with MiniCheck, AttributionBench and FinDVer).
5. **Metrics.**
   - Primary: per-run **grounded-claim precision**, the share of numeric claims that are Grounded. This is FActScore-style, and its aggregate estimate is reliable even when individual labels are noisy, as long as the noise is the same in both arms.
   - Secondary: the count of ungrounded numeric claims; ungrounded-and-wrong as a separate count; and the number of claims per verdict, because an agent can raise precision by making fewer claims (FActScore §3.1 flags this).
   - Report the scorer's measured error from step 4 next to the effect size.

---

## 5. Sources
- Gao et al. 2023, ALCE: https://arxiv.org/abs/2305.14627 · https://github.com/princeton-nlp/ALCE
- Es et al. 2023, RAGAS: https://arxiv.org/abs/2309.15217
- Min et al. 2023, FActScore: https://arxiv.org/abs/2305.14251 · https://github.com/shmsw25/FActScore
- Wei et al. 2024, SAFE: https://arxiv.org/abs/2403.18802 · https://github.com/google-deepmind/long-form-factuality
- Zha et al. 2023, AlignScore: https://arxiv.org/abs/2305.16739
- Tang et al. 2024, MiniCheck / LLM-AggreFact: https://arxiv.org/abs/2404.10774
- Li et al. 2024, AttributionBench: https://arxiv.org/abs/2402.15089
- Ravichander et al. 2019, EQUATE: https://arxiv.org/abs/1901.03735
- Menick et al. 2022, GopherCite: https://arxiv.org/abs/2203.11147
- Anthropic, Citations docs: https://platform.claude.com/docs/en/build-with-claude/citations
- Chen et al. 2021, FinQA: https://arxiv.org/abs/2109.00122
- Zhu et al. 2021, TAT-QA: https://arxiv.org/abs/2105.07624
- Zhao et al. 2024, FinDVer: https://aclanthology.org/2024.emnlp-main.818 · https://arxiv.org/abs/2411.05764
- Venktesh et al. 2024, QuanTemp: https://arxiv.org/abs/2403.17169
