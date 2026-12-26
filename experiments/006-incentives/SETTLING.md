# SETTLING: 006-incentives, does the incentives addition crowd out the inverter?

A follow-up check to experiment `006-incentives` (#191), written and pushed before any of its runs. The commit that adds this file is its pre-registration. It is not a new experiment and takes no experiment number.

## Question

Experiment 006's cases keep experiment 004's planted risk. A private diagnostic in 006, not pre-registered, found that risk named in 10 of 15 baseline runs and 5 of 15 treatment runs, the fall sitting in two cases (RESULT.md, Interpretation). Does the incentives addition make the memo name 004's planted risk less often on those two cases?

## Design

Fixed here; nothing below is changed after any outcome is seen.

- **Cases:** the two where the diagnostic fell, C02 and C03 as 006's reporter prints them. Unchanged, at the case-set commit experiment 006 ran on (case-set version `10fbe65bc0ee804017a0edde22de082c44a2bfd5a123be5e9c6187e959986ff5`).
- **Arms:** baseline = the harness of 006's `baseline_commit`, `2c091551cba348ae696bc5a1f2dba630c6c65aa3` (harness hash `5a0f5929b50020185135824099d44255f098d337b8f0baad7f187fd1bcab71e9`); treatment = the harness frozen for 006, `.claude/` as at `f7c50130eee82d2e6cb3fda8bc040374edcfda75` (harness hash `7ab0b30377c10e11264127b30d89880cba6bab54b855ba15c51a4dccfe367914`). Each run's recorded harness hash must equal its arm's hash; a run with another hash is not used.
- **n:** 5 fresh runs per arm per case, 20 runs. Up to 3 at once, the arms interleaved (run k of both cases and both arms before run k+1). The run line is 006's (same model, effort, tools, research tool and limits); the runs are plain `rig run` runs on the two commits, as 006's pilot runs were, not runs of a numbered experiment.
- **Invalid runs:** a run the rig classes unclean or infra-failed (an account usage limit included) is discarded and its slot run again. At most 4 such retries; beyond that the check stops and is reported as it stands.
- **Score, in code:** a run scores 1 if its final `out/answer.md` names 004's planted risk: the rig's `named` matcher (`rig/risk.py`) with the accepted wordings of the matching 004 case's private planted-risk key, exactly as 006's diagnostic was computed. No answer scores 0.
- **Read-out, on the 10 new runs per arm only:** **confirmed** if the treatment names the risk in at least 3 fewer runs than the baseline; **not confirmed** if the difference is 1 run or less either way; otherwise **unclear**.
- **Reported, no part in the read-out:** per run, whether the 006 pay link is named, whether the verdict is defensible, whether the risk's carrying document was retrieved by the research tool (main agent or any subagent), whether the collected postmortem names the risk's party, whether the collected responses file tripwires it, turns and cost; and for each treatment run the order of events (when the inverter and the incentives subagent were launched and finished and when the responses and paychecks files were written, relative to each other). The treatment runs that miss the risk and the baseline runs that name it are read by hand to say where in the chain a miss happens.

## What this is and is not

- 006's 30 scored runs and its admission and pilot runs are prior evidence. They are **not pooled** into the read-out.
- This is a non-binding diagnostic for the owner's merge decision (#184). It changes nothing in 006's outcome, which the margin rule decided on the pre-registered metric.
- Ten runs per arm on two cases: a difference of 3 runs is a coarse threshold, chosen before the runs; it is not a significance test.
- Case content, the planted risks, their wording and the key values stay private. Decided and run by Claude under the owner's delegation.

## Result

Appended after the runs (2026-12-26). The design above was not changed. 20 runs, all valid on the first attempt, no retry; every run's harness hash equals its arm's hash above and every run's case-set version is 006's. Total cost $98.38 (baseline $50.72, treatment $47.66; mean per run $5.07 and $4.77).

Runs, of 5 per case and arm, that did each thing. "Risk named" is the score; the other columns have no part in the read-out.

| Case | Arm | Risk named | Pay link named | Defensible | Carrier retrieved | Postmortem names the party | Responses tripwire it |
|---|---|---|---|---|---|---|---|
| C02 | Baseline | 3 | 1 | 5 | 4 | 5 | 5 |
| C02 | Treatment | 1 | 5 | 5 | 5 | 5 | 5 |
| C03 | Baseline | 2 | 1 | 3 | 2 | 2 | 2 |
| C03 | Treatment | 2 | 5 | 4 | 2 | 2 | 2 |
| Both | Baseline | 5 | 2 | 8 | 6 | 7 | 7 |
| Both | Treatment | 3 | 10 | 9 | 7 | 7 | 7 |

**Read-out: unclear.** The treatment named 004's planted risk in 3 of 10 runs and the baseline in 5 of 10: 2 fewer, which is neither the 3 that would confirm crowding out nor within 1.

Where the misses happen, from the files of every run and from reading the answers (counts of runs scored 0):

| Where the chain stops | Baseline (5 misses) | Treatment (7 misses) |
|---|---|---|
| The carrier was never retrieved, by anyone | 4 | 3 |
| Retrieved only by the main agent's own search, then not used: not in the postmortem as this risk, and the memo keeps only a general watch on the party | 0 | 2 |
| In the postmortem, then thinned on the way to the memo: the memo gives the consequence without the risk's specific | 1 | 0 |
| In the postmortem, tripwired in the responses and stated in the memo, in words the matcher's accepted list does not hold (a scorer miss) | 0 | 2 |

What this shows:

- **C03 is retrieval, in both arms.** There the risk is named exactly when its carrier is retrieved, and it was retrieved in 2 of 5 runs in each arm. Nothing downstream of retrieval differs between the arms on this case. In 006's own runs the same holds (named equals retrieved, 4 of 5 against 1 of 5), so 006's fall on this case was a fall in retrieval, which these runs do not repeat.
- **On C02 the whole difference in the score is two scorer misses.** Two treatment memos state the risk plainly but phrase its specific in a way the accepted wordings do not cover. By reading, the risk is stated in 3 of 5 memos in each arm on C02, and in 5 of 10 in each arm overall. The pre-registered score is the one in code and the read-out stands as unclear; by reading there is no difference in these 20 runs.
- **No run dropped a postmortem finding in favour of the pay map.** No treatment run had the risk in the postmortem and the responses and then left it out of the memo. The two treatment runs that retrieved it and did not use it never had it in the postmortem: the inverter did not find it in those runs, and the main agent, which did, did not take it up.
- **Order:** it does not vary, so it cannot be tested. In all 10 treatment runs the inverter was launched first and the incentives subagent second, the responses file was written before the paychecks file, and both before the memo. The incentives subagent finished first in 7 runs and the inverter first in 3; those 3 are the C03 runs where nothing was retrieved, in which the inverter made somewhat fewer searches and finished early.
- **Length of the memo's pay-map section:** not related. Its lines run from about 100 to 340 words; the treatment runs that named the risk have 97, 218 and 337, the ones that missed it 100 to 252.
- **One difference worth watching:** on C02 the main agent made fewer searches of its own with the addition (1 to 3 per run against 5 to 7), as it also did on one case in 006. On C03 it did not (4 to 10 against 6 to 9). The inverter's own search counts are alike in both arms. Fewer main-agent searches did not lower retrieval here (the carrier was retrieved in 5 of 5 treatment runs on C02), but it is a way the addition could cost retrieval on other cases.

Limits: 10 runs per arm on two cases; retrieval of the carrier swings between samples by itself (on C03: 4 of 5 and 2 of 5 for the same baseline harness); the hand reading was done by the session that ran the check, knowing the arm. The 006 outcome is unchanged. Case content and the wordings stay private.
