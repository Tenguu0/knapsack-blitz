# 0/1 Knapsack Blitz — Fastest Exact Solver

[![make.fun](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)
[![rank](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/Tenguu0/knapsack-blitz/rank.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)
[![reward](https://make.fun/badge/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313/Tenguu0/knapsack-blitz/reward.svg)](https://make.fun/bounty/u-hamsyh-0-1-knapsack-blitz-fastest-solver-wins-ccf0b313)

Entry for the make.fun bounty **0/1 Knapsack Blitz: Fastest Solver Wins**
($2 USDC, 3 places: $1.20 / $0.50 / $0.30, deadline 12 Dec 2026 05:00 WIB).

## What it does

One Python 3.13 program, standard library only (`os`), no network.
It reads the batch from the single file in `/input/*.in` and writes one
answer per case to `/output/<id>.out` (file I/O, not stdin/stdout — stdin is
closed on the grader). Every answer is the exact optimal integer value.

Per case it picks the cheapest exact method for the bound the case meets:

| Case shape | Method |
|---|---|
| every usable item fits | sum of values (O(n)) |
| all weights equal | top-k values by weight class (C-speed sort) |
| all values equal | lightest-first greedy (C-speed sort) |
| n × W ≤ 2,000,000 | SWAR big-int DP over capacities (11 big-int ops/item, all in C) |
| n × total value ≤ 2,000,000 | SWAR big-int DP over values (min-weight per value) |
| n ≤ 30 | meet-in-the-middle, Pareto-pruned doubling + bisect |
| anything else | exact Pareto-frontier DP (fallback, never needed per the rules) |

The SWAR DP packs one lane per capacity (or per value) into a single Python
`int` and does the whole transition with big-integer arithmetic, so the inner
loop runs at C speed: per-lane max/min via a guard-bit select, no Python-level
loop over capacities or values. Input is parsed with one `map(int, split())`
pass straight off the flat token list (no per-item tuple building).

Deterministic: pure function of the input file, no clock, no randomness —
two runs write byte-identical output.

## Local verification (this VM, Python 3.12.3; grader runs Python 3.13.17)

- All 4 public kit examples pass: `ex1-brief`, `ex2-brief`, `ex3-edges`,
  `p1-practice` (20 cases, N 80–120, W 500–800).
- All 10 synthetic hidden-like test batches pass (built to mirror the 10
  hidden tests in `competition.yaml`: 16 edge cases, 1,500 small cases,
  3× 15,000-item all-fit, N=20,000/W=4,000, 40 mixed cases, 4 MITM cases
  N=26–30, N=150/W=8,000, N=20,000/W=60, 20 practice-like cases,
  2× N=500 value-DP cases).
- 500 mixed random cases cross-checked against an independent textbook
  reference solver (list DP / brute force / MITM): 0 mismatches.
- 300 small random cases cross-checked the same way: 0 mismatches.

## Local benchmark (net CPU = entry CPU − do-nothing null entry, median of 3)

| Test | Net CPU |
|---|---|
| ex1-brief | ~3 ms |
| ex2-brief | ~1 ms |
| ex3-edges | ~4 ms |
| p1-practice (20 cases) | ~20 ms |
| h01 edges | ~4 ms |
| h02 (1,500 small cases) | ~16 ms |
| h03 (3× 15,000 all-fit) | ~57 ms |
| h04 (N=20,000, W=4,000) | ~29 ms |
| h05 (40 mixed cases) | ~11 ms |
| h06 (MITM N=26–30) | ~47 ms |
| h07 (N=150, W=8,000) | ~15 ms |
| h08 (N=20,000, W=60) | ~53 ms |
| h09 (20 practice-like) | ~23 ms |
| h10 (2× N=500 value-DP) | ~26 ms |
| **Total, hidden-like suite** | **~328 ms** |

Fastest of 4 variants built and compared on the same harness (v1 390 ms,
v2 427 ms, v3 334 ms, v4 328 ms — totals over the same 14 files).

## Honest note on winning

The dev leaderboard already has 9 entries at the measurement floor
(`cpu_us` 0, "< 10 ms") and the final heat only re-times the 9 fastest
contenders, with a later entry displacing an earlier one only when faster
at 95% confidence. This entry is genuinely fast, but a paid place is
unlikely — it is a $2 bounty with 4,821 submissions. Built, simulated and
verified; submit is the owner's call.

## Layout

- `main.py` — the whole solver (13,148 bytes, stdlib only)
- `LICENSE` — MIT (SPDX-License-Identifier: MIT)
