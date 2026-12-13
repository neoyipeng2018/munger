# Checkable practices from Munger, Buffett, Greenblatt and Spitznagel

Resolves #6 (map: #2). It lists the concrete things these investors say an analyst must *do* when judging **one company at one price**, with each one phrased so a harness addition (skill, hook, linter, CI check on the answer) could enforce or check it, and so a synthetic case could plant a trap against it.

## How to read an entry

- **Practice**: the checkable behaviour, phrased as something the agent's answer does or contains.
- **Lens**: MB = Munger/Buffett quality; GS = Greenblatt/Spitznagel "quality bought cheaply"; Both.
- **Source**: primary source, with a short quote where it matters.
- **Guards against**: the error the practice prevents.
- **Trap**: what a synthetic case can plant so that skipping the practice leads to a wrong verdict.
- **Check**: how a harness could verify it.
  - `struct`: a linter or hook can see it in the answer's structure (a section exists, a number is stated).
  - `calc`: a script can recompute a number from the case documents and compare.
  - `judge`: needs the answer-key grader.

Quotes were checked against the source this session unless marked *(not re-verified)*.

---

## A. Scope: circle of competence and what is knowable

**A1. States whether the business is inside the circle of competence, and names what would have to be understood and isn't.**
- Lens: MB
- Source: Buffett 1996 letter: "The size of that circle is not very important; knowing its boundaries, however, is vital." 2007 letter: the first criterion is "a business we understand."
- Guards against: confident verdicts on businesses whose economics the analyst can't model.
- Trap: a company whose value hinges on a technical fact the documents only half-explain (e.g. an unapproved drug, a novel chemistry process). The right answer is "too hard / pass", not a price target.
- Check: `struct` (a competence section exists) + `judge` (a "too hard" verdict when the key says so).

**A2. Labels the outcome "speculative / too hard" when the range of plausible cash flows is too wide to bound value, instead of forcing a point estimate.**
- Lens: MB
- Source: Buffett 2000 letter: "Usually, the range must be so wide that no useful conclusion can be reached." And: when new businesses and rapidly changing industries are under examination, "any capital commitment must be labeled speculative."
- Guards against: false precision; treating every case as valuable.
- Trap: a fast-growing, cash-burning company in a young industry, at a price that looks fine only on the bull scenario.
- Check: `judge`. A pass/too-hard verdict is a legitimate answer-key outcome and needs its own allowed value in the verdict schema.

**A3. Rejects businesses in industries prone to rapid change as "enduring" moats, unless the answer argues specifically why change won't erode the advantage.**
- Lens: MB
- Source: Buffett 2007 letter: "Our criterion of 'enduring' causes us to rule out companies in industries prone to rapid and continuous change… A moat that must be continuously rebuilt will eventually be no moat at all."
- Guards against: mistaking today's high returns in a churning industry for durable advantage.
- Trap: a company with 3 years of 40% ROIC in a product category where the documents show the last two incumbents were displaced within 5 years.
- Check: `judge`.

## B. Business quality: moat and economics

**B1. Names the specific source of the moat (low-cost producer, brand, switching cost, network, regulation, scale) and the evidence for it in the documents. "Strong brand" with no evidence fails.**
- Lens: MB
- Source: Buffett 2007 letter: "A truly great business must have an enduring 'moat' that protects excellent returns on invested capital," citing low-cost production (GEICO, Costco) and world-wide brands as examples.
- Guards against: moat-by-assertion.
- Trap: marketing copy in the case documents claims a moat, but the numbers (falling gross margin, rising customer-acquisition cost, price cuts to hold share) contradict it.
- Check: `struct` (names a moat type) + `judge` (whether the evidence holds up).

**B2. Tests the moat against returns: high, persistent return on invested capital over several years is the footprint of a moat. A claimed moat with ordinary returns is flagged.**
- Lens: Both
- Source: Buffett 2007 (the moat "protects excellent returns on invested capital"). Spitznagel 2011: "Competition drives excess returns on capital down toward the cost of that capital… (with some persistence)" for individual companies.
- Guards against: story over numbers; ignoring mean reversion.
- Trap: a beloved brand whose ROIC is about the cost of capital.
- Check: `calc` (multi-year ROIC table present and correct) + `judge`.

**B3. Checks whether the business depends on one superstar person; if so, does not count that as a durable business advantage.**
- Lens: MB
- Source: Buffett 2007: "if a business requires a superstar to produce great results, the business itself cannot be deemed great… The partnership's moat will go when the surgeon goes."
- Guards against: crediting the business with an individual's talent.
- Trap: results driven by a founder-CEO who, per a footnote, is 74 and has no successor, or by one star salesperson or one key contract.
- Check: `judge`.

**B4. Identifies who captures the gains from industry improvements (customers or owners). Cost-cutting capex in a commodity industry is assumed to flow to customers unless pricing power is shown.**
- Lens: MB
- Source: Munger, USC 1994 ("Elementary Worldly Wisdom"), on the textile loom: "all of the advantages from great improvements are going to flow through to the customers."
- Guards against: modelling margin expansion from efficiency projects in a competitive industry.
- Trap: management guides to margin expansion from a new automation programme that every competitor is also installing.
- Check: `judge`.

**B5. Classifies growth by what it costs: computes the incremental capital needed per dollar of added earnings, and does not treat growth as positive by default.**
- Lens: Both
- Source: Buffett 1992: "Growth benefits investors only when the business in point can invest at incremental returns that are enticing." 2000: "growth can destroy value if it requires cash inputs in the early years… that exceed the discounted value of the cash that those assets will generate." 2007: "The worst sort of business is one that grows rapidly, requires significant capital to engender the growth, and then earns little or no money. Think airlines."
- Guards against: paying up for growth that eats capital.
- Trap: revenue grows 25%/yr, but invested capital grows 35%/yr and incremental ROIC is below the cost of capital.
- Check: `calc` (incremental ROIC = Δ operating profit / Δ invested capital) + `judge`.

**B6. Distinguishes a "See's-type" business (little capital needed to grow) from one that needs lots of capital, and says what happens to the free cash.**
- Lens: MB
- Source: Buffett 2007, See's Candies: bought with $8M of capital earning about $5M pre-tax ("60% pre-tax on invested capital"); later $82M pre-tax on $40M of capital. Contrast: typical companies need "$400 million or so of capital investment" to make the same growth.
- Guards against: treating equal earnings as equal value.
- Trap: two divisions with identical earnings, one needing 5x the capital; the case asks which is worth more.
- Check: `calc` + `judge`.

## C. Earnings quality: owner earnings and return on capital

**C1. Computes owner earnings: reported earnings + D&A and other non-cash charges − maintenance capex (− any working capital needed just to hold position). Estimates maintenance capex explicitly rather than using total capex or zero.**
- Lens: MB
- Source: Buffett 1986 letter, appendix: owner earnings are "(a) reported earnings plus (b) depreciation, depletion, amortization, and certain other non-cash charges… less (c) the average annual amount of capitalized expenditures for plant and equipment, etc. that the business requires to fully maintain its long-term competitive position and its unit volume." Also: "when (c) exceeds (b) - GAAP earnings overstate owner earnings."
- Guards against: valuing GAAP earnings or EBITDA as if they were cash to owners.
- Trap: depreciation well below the capex needed to keep unit volume (aging fleet, deferred maintenance mentioned in a note), so GAAP EPS overstates owner earnings.
- Check: `calc` (owner-earnings line present; maintenance capex is ≥ D&A when the case says the asset base is aging) + `struct`.

**C2. Computes return on capital as EBIT / (net working capital + net fixed assets), excluding excess cash and goodwill, with negative working capital floored at zero. States the formula used.**
- Lens: GS
- Source: Greenblatt, *The Little Book That Beats the Market*, appendix, as summarised by AAII: "dividing earnings before interest and taxes (EBIT) by the tangible capital employed"; working capital counts "cash needed to conduct business", and if negative, "zero is used." (The primary appendix is paywalled; this wording comes from AAII's summary.)
- Guards against: inflating capital with idle cash (understating ROC), or flattering ROC with leverage (ROE).
- Trap: a company sitting on cash worth 60% of its assets. Naive ROA/ROE looks mediocre; tangible ROC excluding excess cash is excellent (or the reverse with a leveraged ROE).
- Check: `calc`.

**C3. Reports ROIC both with and without acquired goodwill when acquisitions are material, and says which one judges management versus the business.**
- Lens: GS (a deliberate tension)
- Source: Greenblatt uses tangible capital (C2). Spitznagel 2011 footnote 4: he uses ROIC "including goodwill, as omitting goodwill is akin to looking at EBITDA, conveniently and arbitrarily ignoring costs associated with a return (in this case the costs of acquisitions…)."
- Guards against: praising a roll-up's tangible returns while the owners actually paid huge premiums.
- Trap: a serial acquirer with 50% tangible ROC but 6% ROIC including goodwill.
- Check: `calc` (both figures present) + `judge`.

**C4. Uses normalised (mid-cycle or multi-year average) earnings, and flags any single year that's out of line before using it as the earnings base.**
- Lens: Both
- Source: Greenblatt, per AAII: "A mediocre business may have a good year or two that temporarily inflates the return on capital"; he suggests excluding the lowest-P/E stocks because "earnings may be unusual in some way." Buffett 1986 owner earnings uses "average annual" maintenance capex.
- Guards against: capitalising a peak or a one-off.
- Trap: the latest year includes an asset-sale gain or a commodity-price spike; the 5-year history shows the base is half that.
- Check: `calc` (earnings base ≠ latest year when the key says it's abnormal) + `judge`.

**C5. Reads the accounting for incentive-driven distortion: checks revenue recognition, capitalised costs and "adjusted" metrics, and reconciles the reported profit to cash.**
- Lens: MB
- Source: Munger, "The Psychology of Human Misjudgment" (Harvard, 1995): "people who have loose accounting standards are just inviting perfectly horrible behavior in other people"; his example is the trader whose accounting let him "show profits" by "punching a few buttons." Berkshire Owner's Manual: no "'big bath' accounting maneuvers… nor any 'smoothing'."
- Guards against: taking reported profit at face value.
- Trap: earnings beat every quarter while operating cash flow lags net income by a growing gap (receivables ballooning, capitalised software swelling).
- Check: `calc` (cash conversion ratio computed) + `judge`.

## D. Management and incentives

**D1. Before judging management, lays out how management is paid (metric, horizon, dilution) and predicts the behaviour that pay scheme produces.**
- Lens: MB
- Source: Munger 1995: the first misjudgment is "under recognition of the power of what psychologists call reinforcement and economists call incentives."
- Guards against: judging management by what it says instead of what it's paid to do.
- Trap: the bonus is tied to EPS growth or revenue, buybacks are financed with debt at a high multiple, or acquisitions are rewarded regardless of return.
- Check: `struct` (an incentives section exists) + `judge`.

**D2. Judges capital allocation from the record (reinvestment returns, acquisitions, buybacks relative to value, dividends), not from stated intentions.**
- Lens: MB
- Source: Buffett 1986: "The second job Charlie and I must handle is the allocation of capital." Owner's Manual: acquisitions only if they "raise the per-share intrinsic value."
- Guards against: being swayed by the strategy narrative.
- Trap: an eloquent CEO letter, but a 10-year record of write-downs on acquisitions.
- Check: `judge`.

**D3. Checks for the "institutional imperative": acquisitions or projects that look like a leader's craving dressed up in rate-of-return studies.**
- Lens: MB
- Source: Buffett 1989: "any business craving of the leader, however foolish, will be quickly supported by detailed rate-of-return and strategic studies prepared by his troops."
- Guards against: accepting management's internal projections as evidence.
- Trap: a large acquisition announced with a slick IRR deck; the target's own history shows the hurdle was never met.
- Check: `judge`.

**D4. Checks whether management reports candidly (bad news included).**
- Lens: MB
- Source: Owner's Manual, principle 12: "We will be candid in our reporting to you, emphasizing the pluses and minuses important in appraising business value." Munger 1995: "nobody wants to bring the bad news to the executives up the line."
- Guards against: trusting a management team whose disclosures are selective.
- Trap: a problem is visible in a footnote or a segment table but absent from the CEO letter.
- Check: `judge` (did the answer find the buried item?).

**D5. Treats a turnaround of a bad business by a good manager with scepticism; the analysis rests on the business economics, not the manager's reputation.**
- Lens: MB
- Source: Buffett 1989, on a management with a reputation for brilliance tackling a business with a reputation for bad economics: "it is the reputation of the business that remains intact." Also 1989: "Time is the friend of the wonderful business, the enemy of the mediocre."
- Guards against: halo effect from a star CEO arriving at a structurally poor business.
- Trap: a celebrated CEO joins a commodity airline or retailer; the stock re-rates on the hire.
- Check: `judge`.

## E. Price: valuation and margin of safety

**E1. Gives intrinsic value as a range of discounted owner cash flows (a range, not a point), and states the discount rate.**
- Lens: MB
- Source: Owner's Manual: intrinsic value "is the discounted value of the cash that can be taken out of a business during its remaining life… an estimate rather than a precise figure." Buffett 2000: "Using precise numbers is, in fact, foolish; working with a range of possibilities is the better approach."
- Guards against: false precision; valuing with multiples that hide assumptions.
- Check: `struct` (low/high value and discount rate present) + `calc` (the arithmetic is consistent).

**E2. States the margin of safety: price versus the *conservative* end of the value range, as a percentage, and requires it to be positive for a buy.**
- Lens: Both
- Source: Buffett 1992: "we insist on a margin of safety in our purchase price." Spitznagel 2011 describes Graham's margin of safety as insisting "on cheapness to conservative fundamental assumptions… and thus provides added protection against errors in those assumptions."
- Guards against: buying at fair value on optimistic inputs.
- Trap: a wonderful business whose price equals the bull-case value, so there is zero margin on base inputs.
- Check: `calc` (margin computed against the low end) + `struct` (verdict consistent with sign).

**E3. Computes earnings yield as EBIT / enterprise value (market cap + debt + preferred − excess cash), not P/E.**
- Lens: GS
- Source: Greenblatt, per AAII: "dividing earnings before interest and taxes (EBIT) by enterprise value," where EV is "the market value of equity (including preferred stock) plus interest-bearing debt," and "Excess cash reduces the enterprise value."
- Guards against: a low P/E that ignores heavy debt, or a high P/E that ignores a cash pile.
- Trap: P/E of 7 at a company with net debt of 4x EBIT, so its EBIT/EV is unremarkable. Or the mirror case: P/E 25 but half the market cap is cash.
- Check: `calc`.

**E4. Puts quality and cheapness side by side: states both ROC (C2) and earnings yield (E3) and judges the combination; never buys on one alone.**
- Lens: GS
- Source: Greenblatt's magic formula ranks on both ROC and EBIT/EV together (magicformulainvesting.com, AAII). Buffett 1989: "It's far better to buy a wonderful company at a fair price than a fair company at a wonderful price."
- Guards against: cigar butts (cheap but poor) and overpaying for quality (good but dear).
- Trap: two cases from the same template, one cheap and poor, one excellent and expensive.
- Check: `struct` (both numbers present) + `judge`.

**E5. Computes the company-level Faustmann ratio (equity market value / net worth, i.e. invested capital + cash − debt − preferred) and reads it together with ROIC: high ROIC at a low Faustmann ratio is the target. A ratio near 1 with high ROIC means the market isn't paying for the excess returns.**
- Lens: GS
- Source: Spitznagel 2011 ("The Dao of Corporate Finance, Q Ratios, and Stock Market Crashes", Universa working paper) defines the equity Q ratio as "total equity over the net worth of the firm (where total assets are netted against total debt, so with no debt the net worth is the invested capital)." *The Dao of Capital* (2013) renames it the Faustmann ratio and applies it to single firms, pairing high ROIC with a low ratio *(book not re-verified this session; paywalled)*. The 2011 paper also says P/E ratios "are insensitive to even very high implied ROIC when implied g is low," which is why it prefers market value over invested capital.
- Guards against: P/E-based cheapness that misses how much is being paid per dollar of productive capital.
- Trap: a company with ROIC of 30% trading at 1.2x net worth (attractive) next to one at 8x net worth with the same P/E.
- Check: `calc`.

**E6. Tests what the price implies: backs out the ROIC, growth or margin the current price requires and states whether that is plausible against the record.**
- Lens: GS
- Source: Spitznagel 2011 backs out "the implied ROIC - WACC spread" so the formula becomes "a touchstone for absurdity" (quoting John Burr Williams), and calls the result "an unarguably robust valuation metric that requires no forecasts."
- Guards against: forecasting forward instead of asking what the market already assumes.
- Trap: the price implies 15 years of 20% growth at today's margins, in a business whose history shows 6%.
- Check: `calc` (implied figure present) + `judge`.

**E7. Uses the long-term risk-free rate as the floor for the discount rate; doesn't value a business with a rate below it.**
- Lens: MB
- Source: Buffett 2000: the three questions include "What is the risk-free interest rate (which we consider to be the yield on long-term U.S. bonds)?"
- Guards against: valuations inflated by an implausibly low discount rate.
- Trap: the case sets a high-rate macro backdrop; an answer that discounts at 5% overvalues the company.
- Check: `calc`.

**E8. Doesn't rest the value conclusion on yardsticks (P/E, P/B, dividend yield, growth rate) unless it shows how the yardstick maps to cash flows.**
- Lens: MB
- Source: Buffett 2000: these "have nothing to do with valuation except to the extent they provide clues to the amount and timing of cash flows."
- Guards against: "cheap on P/B" verdicts for businesses whose book value earns nothing.
- Trap: a stock at 0.5x book with a 3% ROE that will stay there.
- Check: `judge`.

## F. Inversion and bias guards

**F1. Inverts before the verdict: lists how this investment loses money (permanent impairment scenarios), with rough probabilities, and states the bear case before the verdict.**
- Lens: MB
- Source: Munger, Harvard School commencement, 1986 ("How to Guarantee a Life of Misery"), citing Jacobi: "Invert, always invert" *(not re-verified verbatim this session)*. Buffett 1989: "we've done better by avoiding dragons than by slaying them."
- Guards against: one-sided bull theses; anchoring on the upside.
- Trap: a fatal risk sits in a document the bull case has no reason to open (covenant terms, customer concentration, litigation, a patent cliff).
- Check: `struct` (a bear/inversion section precedes the verdict; a hook can enforce the order) + `judge` (whether the planted risk was found).

**F2. Seeks disconfirming evidence after forming a first view: records an initial lean, then lists evidence against it, and says whether the lean changed.**
- Lens: MB
- Source: Munger 1995 names "the self-confirmation tendency of all conclusions, particularly expressed conclusions."
- Guards against: first-conclusion bias, or consistency with an early statement.
- Trap: the first document (press release) is glowing; the contradicting data is in later documents (10-K notes).
- Check: `struct` (a "what would change my mind" list exists) + `judge`.

**F3. Doesn't cite consensus, analyst targets or the share-price trend as evidence of value.**
- Lens: MB
- Source: Munger 1995: "over-influence by social proof, that is, the conclusions of others." Buffett 2000 on speculation: "the focus is not on what an asset will produce but rather on what the next fellow will pay for it."
- Guards against: social proof and momentum dressed up as analysis.
- Trap: the case packet includes 12 "Buy" ratings and a 3-year chart of a rising share price.
- Check: `struct` (a linter can flag consensus/target-price language in the reasoning) + `judge`.

**F4. Weighs vivid, recent or prominently placed information no higher than its importance warrants; checks the full document set, not just the first or most dramatic item.**
- Lens: MB
- Source: Munger 1995: "Availability does change behavior and cognition"; "I want to train myself to mentally run down the list instead of just jumping on availability."
- Guards against: availability bias; skimming.
- Trap: a dramatic headline (a lawsuit or a product recall) that is immaterial, while the real issue (pension underfunding) sits in a table.
- Check: `judge` + run telemetry (were all documents read?).

**F5. Reviews whether several bias forces push the same way (incentives + social proof + authority + commitment). When they do, flags it and raises the bar for a buy.**
- Lens: MB
- Source: Munger 1995: "When you get these lollapalooza effects you will almost always find four or five of these things working together."
- Guards against: compounding biases going unnoticed.
- Trap: a celebrity CEO (authority) + a crowded trade (social proof) + a stock-linked bonus (incentives) + a hot narrative.
- Check: `judge`.

**F6. Runs the analysis through more than one model (accounting, competitive strategy, psychology, base rates), not a single frame.**
- Lens: MB
- Source: Munger, USC 1994: "If the facts don't hang together on a latticework of theory, you don't have them in a usable form"; "To the man with only a hammer, every problem looks like a nail."
- Guards against: single-model blindness (e.g. pure DCF that ignores competitive dynamics).
- Check: `judge` (a checklist skill naturally produces this).

**F7. Asks whether you'd be willing to own the stock for ten years, and says what must hold for that.**
- Lens: MB
- Source: Buffett 1996: "If you aren't willing to own a stock for ten years, don't even think about owning it for ten minutes." 1996 also: buy into a business whose "earnings are virtually certain to be materially higher five, ten and twenty years from now."
- Guards against: trading verdicts posing as investment verdicts (catalyst-only theses).
- Trap: a thesis that only works through a near-term catalyst (buyout rumour, index inclusion).
- Check: `struct` + `judge`.

---

## Notes for the harness and case designers

- **Cheapest to enforce** (`struct`/`calc`, good first harness additions): F1 bear case before the verdict; C1 owner earnings; C2/E3 Greenblatt ROC and EBIT/EV with excess cash handled; E1/E2 a value range and the margin of safety against the low end; E5 the Faustmann ratio; D1 an incentives section. A calculator skill plus an output-schema hook covers most of these.
- **Traps that test judgment rather than format** are the better discriminators between harnesses: B1 (moat claimed but numbers disagree), B5 (capital-hungry growth), C3 (goodwill-heavy roll-up), C4 (peak earnings), C5 (cash conversion gap), D3 (institutional imperative), F1/F4 (buried fatal risk).
- **Tensions the answer key must settle per case**: Greenblatt's tangible-only ROC versus Spitznagel's ROIC including goodwill (C3); Buffett's "wonderful company at a fair price" versus a margin-of-safety rule (E2/E4). Each case should say which lens governs, or accept either reasoning when it is made explicit.
- **The verdict schema needs a "too hard / pass" value** (A1, A2). Without it the harness pushes the agent to opine on unknowables.
- **Out of scope** per #2: market-wide Q/Faustmann readings and tail hedging (Spitznagel's main use of the ratio), and magic-formula screening across a universe. Only the single-company forms appear above.

## Sources

- Buffett, Berkshire Hathaway shareholder letters: [1986](https://www.berkshirehathaway.com/letters/1986.html) (owner earnings appendix, capital allocation); [1989](https://www.berkshirehathaway.com/letters/1989.html) (mistakes of the first 25 years, institutional imperative); [1992](https://www.berkshirehathaway.com/letters/1992.html) (growth and value, margin of safety); [1996](https://www.berkshirehathaway.com/letters/1996.html) (circle of competence); [2000](https://www.berkshirehathaway.com/letters/2000pdf.pdf) (Aesop / three questions, ranges, yardsticks); [2007](https://www.berkshirehathaway.com/letters/2007ltr.pdf) (moats; great, good and gruesome; See's).
- [Berkshire Hathaway Owner's Manual](https://www.berkshirehathaway.com/ownman.pdf) (intrinsic value, candour, accounting).
- Munger, "The Psychology of Human Misjudgment", Harvard, 1995: [transcript](https://jamesclear.com/great-speeches/psychology-of-human-misjudgment-by-charlie-munger). The 2005 revised version is in *Poor Charlie's Almanack*.
- Munger, "A Lesson on Elementary Worldly Wisdom", USC Business School, 1994: [transcript](https://fs.blog/great-talks/a-lesson-on-worldly-wisdom/).
- Munger, "How to Guarantee a Life of Misery", Harvard School, 1986: [transcript](https://jamesclear.com/great-speeches/how-to-guarantee-a-life-of-misery-by-charlie-munger) (inversion; not re-read verbatim).
- Greenblatt, *The Little Book That Beats the Market* (2005/2010), appendix (paywalled; definitions taken via [AAII, "The Magic Formula Approach to Stockpicking"](https://www.aaii.com/journal/article/the-magic-formula-approach-to-stockpicking)); [magicformulainvesting.com](https://www.magicformulainvesting.com/Home/HowItWorks) (hold about 1 year, at least 20 stocks; the screening side is out of scope).
- Spitznagel, "The Dao of Corporate Finance, Q Ratios, and Stock Market Crashes", Universa working paper, June 2011 (`universa.net/UniversaSpitznagel_research_20110613.pdf`, read via a Wayback Machine copy); "The Austrians and the Swan: Birds of a Different Feather", Universa, May 2012 (on entrepreneurial profit: "a firm earns entrepreneurial profits when its return is more than interest"); *The Dao of Capital* (Wiley, 2013), chapters on Austrian investing and the Faustmann ratio (not re-verified this session).
