# Batch-2 trading setups: results (18 Oct 2026)

Owner request (17 Oct): "Check for more trading setups". Pre-registration `docs/research/2026-10-17_batch2_prereg.md`
(commit 1 `d98f00c`, code `542f1ec`, freeze commit 2 `131813f`). Code `tools/batch2_lab.py` sha256 `3365d632...`.
Frozen run on the lab VM finished 2026-10-18 07:05 UTC; outputs stay on the lab: `/opt/lab/research/batch2/out/`
(report.md, cells.csv, trades.csv, mtm_daily.csv, ...), verification files in `/opt/lab/research/batch2/verify/`.

## In plain English

- **What was tested.** Six setup families that the lab had never tested, chosen after an inventory of everything tried
  before (about 2,500 variants in rounds 1-7 plus the swing study). Five are "buy the panic / fade the move" ideas in the
  segment where the research says reversal should live (small, volatile alts); the sixth (R2) re-tests the swing study's
  only near-edge, the Donchian S01 trend setup, on a fair point-in-time top-20 coin list and in a form a 175 USDT account
  can trade. 662 USDT-M perps (delisted ones included), 2022-01 to 2026-10-14, real fees, slippage and funding, a stop on
  every trade (three stop levels each), frozen regimes, and a random-timing control for every cell.
- **Verdict: 0 PASS, 0 WATCH, 103 FAIL.** Nothing earns money reliably.
- **The reversal ideas do not work even before costs.** Five of the six families lose money with fees, slippage and
  funding switched off. The academic reversal effects exist only as a faint ranking tilt (about 1/20 of the published
  size) and they flipped negative in 2025-26.
- **Closest call: R2 (S01 trend book, top-20 coins, netted).** +0.108R per trade, profit factor 1.48, clearly better than
  random timing (p 0.001), but its strength (t 1.64) is under the WATCH bar (2.0) and it is flat in 2025-26 (+0.018R).
  39% of its profit is XRP; without its 24 big wins it loses money.
- **The swing study's S01 edge was mostly coin choice.** On the 5 hand-picked large coins the same rule makes +0.49R
  (design) / +0.25R (holdout), matching the swing study. On the other point-in-time top-20 members it loses (-0.067R).
  The fair universe removes about 90% of the edge.
- **Recommendation.** Nothing to trade. R2 is at most a cheap paper shadow to watch a convex trend book (owner decides,
  paper only); it should not be expected to help the +100 USDT goal. More price-pattern searching on public data is
  very unlikely to pay: this batch was built from the best remaining evidence and the critics' fixes, and it failed.

## Per-setup results (best cell by design MTM t; main window 2022-01-01 .. 2026-10-14)

| Setup | What it tests | Best cell | n | mean R | PF | design MTM t | holdout mean | p vs random | verdict |
|---|---|---|---|---|---|---|---|---|---|
| B01 | buy a sigma-scaled 1-3 day selloff in alts | SA T1 high S3 | 176 | -0.016 | 0.97 | 0.11 | -0.058 | 0.40 | FAIL |
| B01I | same, only coin-specific (BTC calm) drops | SA idio S2 | 446 | -0.009 | 0.96 | 0.73 | -0.063 | 0.67 | FAIL |
| B03 | buy a forced-flow crash (premium-index 5th pct) | 4h SA100 F1 S1 | 573 | +0.055 | 1.14 | 0.20 | +0.095 | 0.004 | FAIL |
| B04 | 8-10 week cross-sectional reversal (volatile mid caps) | L70 s0 LONG S1 | 750 | -0.119 | 0.80 | 0.41 | -0.430 | 0.74 | FAIL |
| B05 | short a crowded hype rally after a failure candle | SA A0 S2 | 348 | -0.023 | 0.94 | -0.32 | -0.028 | 0.15 | FAIL |
| R1 | daily/weekly cross-sectional reversal, small alts, market-neutral | B LONG S1 | 1,000 | -0.038 | 0.87 | 0.33 | -0.138 | 0.66 | FAIL |
| R2 | S01 trend book on PIT top-20, netted (k = 3) | k3 S1 | 861 | +0.108 | 1.48 | 1.64 | +0.018 | 0.001 | FAIL (t < 2) |
| R2 | same, k = 5 | k5 S1 | 545 | +0.112 | 1.45 | 1.37 | +0.009 | 0.001 | FAIL (t < 2) |

PASS bar: design MTM t >= 4.13 (N = 5,147) plus 10 other checks; WATCH: MTM t >= 2 plus the WATCH checks. R1's daily
cells were significantly negative (MTM t about -2.6). Full cell list: `/opt/lab/research/batch2/out/report.md`.

## Before vs after costs (pooled counted cells, main window, mean R per trade)

| Setup | cost-free | net | slippage | fee | funding |
|---|---|---|---|---|---|
| B01 | -0.042 | -0.048 | 0.012 | 0.005 | -0.010 |
| B01I | -0.011 | -0.013 | | | |
| B03 | +0.005 | -0.027 | 0.033 | 0.014 | -0.015 |
| B04 | -0.075 | -0.112 | 0.010 | 0.004 | +0.023 |
| B05 | -0.038 | -0.056 | 0.016 | 0.005 | -0.003 |
| R1 | -0.008 | -0.024 | 0.012 | 0.005 | -0.001 |
| R2 | +0.112 | +0.082 | 0.013 | 0.009 | +0.008 |

Only 18 of 103 cells are positive even with all costs removed (6 of them R2). Stops (owner rule) cost the reversal books
about 1-3% per period, but the unstopped versions are still flat (t < 1.4) and negative in the holdout.

## Literature checks (audit, independent rebuild from daily.npz without costs or stops)

- **R1 daily** (Bianchi et al. 2022: about 1.26%/day gross): our gross long-short +0.006%/day (t 0.03); an independent
  quintile rebuild +0.064%/day (t 1.0), rank IC -0.039 (t -9.5). The effect exists as a ranking tilt at about 1/20 of the
  published size, against a book cost of about 0.67%/day. The low-volume arm is negative.
- **R1 weekly** (Ficura 2023): gross -2.5%/week; the extremes continue rather than reverse.
- **B04** (Kiefer & Nowotny 2026, +39.6%/yr): quintiles +2.0-2.4% per 28 days in 2022-24 only (t about 1.1); holdout
  -2.7 to -6.2%; the executable 3-name form is about 0.
- **B01** (Hyperliquid meanrev, small alts +2.55 pts): unstopped 5-day hold -0.6 to -1.1% (best +0.32%, t 0.36).

## Near-misses in detail

**R2|TOP20|k3|S1:** design +0.156R, holdout +0.018R; MTM t design 1.64, holdout 0.16, era E 0.22 (mean +0.038R, n 160).
By year: 2022 -0.12, 2023 +0.34, 2024 +0.19, 2025 -0.03, 2026 +0.07. Best states BEAR-CALM +0.31, BULL-CALM +0.18; both
VOLATILE states -0.06. Coins: XRP 39% of profit, ZEC 17%, SOL 15%, BTC 12%, AVAX 11%; without XRP +0.068R, without the
top 5 coins +0.009R. The 24 trades of 3R or more carry +161.5R of +92.7R total; without them -0.082R. The top 5 signal
dates carry 113% (7 Nov 2024 alone 44R). Robust to costs (stress +0.069R), spot routing (+0.095R), hash halves
(+0.106 / +0.109); 97.6% executable at 175 USDT. Walk-forward out of sample: n 301, +0.018R.

**B03|4h|SA100|F1|S1:** +0.055R (cost-free +0.076); design +0.014R, 27.6R of the 31.4R total came in 2025. One PIPPIN
trade (+12R, a -64% 4h crash that fully retraced) is 38% of the profit; the top 5 dates carry 97%. Fails the cost stress
(-0.025R design) and the crash-bar entry-slippage stress (-0.073R). Its p 0.004 reflects a negative control (-0.068R),
not skill. Not a shadow candidate.

**S01 vs a fair universe:** the S01 sub-trade ensemble on the PIT top-20 (R2S, uncounted) +0.055R (holdout -0.006R);
restricted to BTC, ETH, SOL, XRP, BNB it makes design +0.491R / holdout +0.254R (the swing study had +0.665 / +0.265, so
the two implementations agree); on the other members -0.067R.

## Pre-registered hypotheses

- H1 (B01 low-volume beats high, SA beats LA, better in VOLATILE, worse in BEAR): only the regime parts hold
  (VOLATILE > CALM, BEAR < BULL); low > high in 6 of 12; SA did not beat LA. Losses do not cluster on crash dates.
- H2 (B01I >= B01 T2 all): 5 of 6 cells, moot (both about 0 or negative).
- H3 (B03 positive outside the 9 Oct twelve; VOLATILE better): only 4h SA100 (+0.044); VOLATILE better in 1 of 4.
- H4 (B04 state-neutral, skip 7 better): not supported.
- H5 (B05 crowding arms beat A0): untestable (A1 had 6 trades; A2 is nearly A0). Shorts better in BEAR: yes.
- H6 (R1 net positive, beta about 0): not supported.
- H7 (R2 NET-5 PF > NET-3; positive in BULL, negative in BEAR-VOLATILE): partial.

## Verification

- **Causality on real data** (`batch2_lab.py causality --cuts 20`): 0 differences over 20 random cut dates on 7 cells
  (R2 k3 S1, R2 k5 S1, B03 4h SA100 F1 S1, B01 SA T2 low S1, B01I SA idio S2, B01 LA/SA T2 all S2); the injected
  look-ahead (B01 T2 with tomorrow's return) was caught (6 differences). Not run on the B04, B05 and R1 cells (time); the
  audit instead recomputed every book signal from daily closes (max diff 9e-16) and checked all entries sit at the open
  after the signal. Logs: `/opt/lab/research/batch2/verify/causality_*.log`.
- **Audit of all 431,634 trades:** 0 duplicates, 0 overlapping positions, 0 entries before the signal, 0 exits after a
  delisting, every fill inside its day's range (5 report-only post-only fills excepted), R = gross - fee - funding to
  7e-15, no stop fill beyond its stop, funding signs consistent. Missing control draws <= 2.3%.
- **Build-phase blind replication** (synthetic panels, before the freeze): B01, B01I, R1, B05 matched 91,346/91,346 and
  91,044/91,044 trades. A real-data replication was planned but not run (the verification agent declined it); the
  audit's independent rebuilds of R1/B04 signals and the B01 hold returns stand in for it.
- **Audit issues (none changes a verdict):** beta_btc in cells.csv is in R per unit of BTC log return, not a plain beta;
  B05's crowding arms barely differ from A0 (a design weakness); report-only B03 post-only fills can sit above the bar
  high (slightly optimistic, uncounted); some report.md summary rows can mislead a casual reader.

## What was seen before the freeze

Listed in prereg §0.8: B03's trigger and premium filter came from the 9 Oct capitulation test (a selected near-miss);
B01/B01I/B05/R1 triggers came from the Hyperliquid study (2024-07..2026-10 draws), so their holdouts were semi-blind;
R2 re-tests S01, whose swing-study results were known. None of this rescued anything.

## Frozen hashes

ranks.csv `322cca2e...`, manifest.json `52990249...`, states.csv `ba0ab44e...` (the swing study's), daily.npz
`d3ef2fc8...`, events.csv `59b0807d...`, exchangeInfo `95ecbd25...`; full values in prereg Appendix A.
