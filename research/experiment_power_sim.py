#!/usr/bin/env python3
"""Power simulation for baseline-vs-treatment harness experiments.

Stdlib only. Run: python3 research/experiment_power_sim.py [--sims N] [--seed S]

Model (assumptions, see research/experiment-power.md):
- Each case has ITEMS binary checklist items. A run's score is the fraction
  of items passed (0-100 points).
- Each item has a baseline pass probability. A share of items is "stable"
  (p near 0 or 1); the rest are "flaky" (p uniform in 0.2-0.8).
- Treatment shifts every item's log-odds by a per-case amount drawn from
  Normal(mu, tau): tau is how much the lift varies between cases.
  mu is calibrated so the average lift is ~LIFT points.
- Test: one-sided paired sign-flip permutation test on per-case mean
  differences (treatment mean over runs minus baseline mean over runs).
"""
import argparse
import itertools
import math
import random

ITEMS = 8
FLAKY_SHARE = 0.4
ALPHA = 0.05


def logit(p):
    return math.log(p / (1 - p))


def expit(x):
    return 1 / (1 + math.exp(-x))


def draw_case(rng):
    ps = []
    for _ in range(ITEMS):
        if rng.random() < FLAKY_SHARE:
            ps.append(rng.uniform(0.2, 0.8))
        else:
            ps.append(rng.choice([0.05, 0.95]))
    return ps


def run_score(rng, ps, shift):
    return sum(rng.random() < expit(logit(p) + shift) for p in ps) / len(ps) * 100


def signflip_p(diffs, rng, mc=2000):
    """One-sided p-value for mean(diffs) > 0 under random sign flips."""
    obs = sum(diffs)
    n = len(diffs)
    if n <= 12:
        flips = itertools.product((1, -1), repeat=n)
        total = 0
        hits = 0
        for s in flips:
            total += 1
            if sum(a * b for a, b in zip(s, diffs)) >= obs - 1e-9:
                hits += 1
        return hits / total
    hits = 1
    for _ in range(mc):
        if sum(d if rng.random() < 0.5 else -d for d in diffs) >= obs - 1e-9:
            hits += 1
    return hits / (mc + 1)


def calibrate_mu(lift, rng, n=4000):
    lo, hi = 0.0, 3.0
    cases = [draw_case(rng) for _ in range(n)]
    for _ in range(30):
        mid = (lo + hi) / 2
        gain = sum(
            sum(expit(logit(p) + mid) - p for p in ps) / ITEMS * 100 for ps in cases
        ) / n
        lo, hi = (mid, hi) if gain < lift else (lo, mid)
    return (lo + hi) / 2


def power(cases, runs, mu, tau, sims, rng):
    wins = 0
    for _ in range(sims):
        diffs = []
        for _ in range(cases):
            ps = draw_case(rng)
            shift = rng.gauss(mu, tau)
            b = sum(run_score(rng, ps, 0.0) for _ in range(runs)) / runs
            t = sum(run_score(rng, ps, shift) for _ in range(runs)) / runs
            diffs.append(t - b)
        if signflip_p(diffs, rng) <= ALPHA:
            wins += 1
    return wins / sims


def naive_win_rate(cases, runs, mu, tau, sims, rng):
    """How often 'treatment mean > baseline mean' alone declares a win."""
    wins = 0
    for _ in range(sims):
        d = 0.0
        for _ in range(cases):
            ps = draw_case(rng)
            shift = rng.gauss(mu, tau)
            d += sum(run_score(rng, ps, shift) - run_score(rng, ps, 0.0) for _ in range(runs))
        wins += d > 0
    return wins / sims


def regression_false_alarm(cases, runs, sims, rng):
    """Null (no effect). Rule A: any item that passed in all baseline runs
    fails in any treatment run. Rule B: any such item passes in at most
    1 of the treatment runs (and the baseline had >= 3 runs)."""
    a = b = 0
    for _ in range(sims):
        fa = fb = False
        for _ in range(cases):
            for p in draw_case(rng):
                base = [rng.random() < p for _ in range(runs)]
                if not all(base):
                    continue
                treat = sum(rng.random() < p for _ in range(runs))
                fa |= treat < runs
                fb |= treat <= 1
        a += fa
        b += fb
    return a / sims, b / sims


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sims", type=int, default=500)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--lift", type=float, default=10.0)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    mu = calibrate_mu(args.lift, rng)
    print(f"logit shift for ~{args.lift:.0f}-pt mean lift: mu={mu:.2f}")
    print(f"min achievable one-sided p with 5 cases: {1/32:.3f}; two-sided: {2/32:.3f}")
    for tau in (0.0, mu):
        print(f"\nPower (one-sided paired sign-flip, alpha={ALPHA}), tau={tau:.2f}")
        rs = (1, 3, 5, 10)
        print("cases " + " ".join(f"R={r:<4}" for r in rs))
        for c in (5, 8, 10, 15, 20):
            row = [power(c, r, mu, tau, args.sims, rng) for r in rs]
            print(f"{c:5d} " + " ".join(f"{x:6.2f}" for x in row))
    print("\nNaive rule 'treatment mean > baseline mean', 5x3:")
    print(f"  win rate with ~10-pt lift: {naive_win_rate(5, 3, mu, 0.0, args.sims, rng):.2f}")
    print(f"  win rate with NO effect:   {naive_win_rate(5, 3, 0.0, 0.0, args.sims, rng):.2f}")
    print("\nRegression-rule false alarms under NO effect (P(any flag)):")
    for c, r in ((5, 3), (10, 3), (10, 5), (20, 5)):
        fa, fb = regression_false_alarm(c, r, args.sims, rng)
        print(f"  {c}x{r}: any-fail rule {fa:.2f}; <=1-pass rule {fb:.2f}")


if __name__ == "__main__":
    main()
