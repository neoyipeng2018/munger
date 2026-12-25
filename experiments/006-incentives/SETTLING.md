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
