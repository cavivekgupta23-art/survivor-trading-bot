# Recent-regime test: results (19 Oct 2026)

Owner request (18 Oct): "test those strategies which will work in short term. For the next 2 months till December ...
Test all the strategies you have already done for the last 3, last 6 and last 12 months. If they have profit, do a
backtest at out of sample data. Then give me a report".

Spec `docs/research/2026-10-18_recent_regime_prereg.md` (commit 1 `d6bee02`, freeze commit 2 `2eb05f7`); code
`tools/recent_lab.py` sha256 `4fccd15a...`; manifest `216eb457...`. Run on the lab VM 19 Oct 00:16-00:29 IST; outputs stay
on the lab: `/opt/lab/research/recent/out/` (report.md, literal.csv, wf_byD.csv, wf_rules.csv, survivors.csv,
candidates.csv, nulls.json, results.json), verification `logs/verify.log`.

## In plain English

- **What was tested.** Every strategy variant the lab has ever tested that has trade-level results with a stop on every
  trade: 2,376 variants and 6.25 million trades (strategy lab grid 616, swing study 819, batch 2 231, seven satellite
  grids 314, futures-RR desk 50, delisting shorts 48, Tradebot 10, higher-timeframe S/R 288), all with their own costs and
  funding, to 14 Oct 2026.
- **Your question, literally.** 491 variants were profitable over the last 3 months, 346 over 6 months and 370 over
  12 months. With 2,376 variants that is roughly what luck alone produces, so on its own it proves nothing.
- **The real test: does "profitable lately" keep working for the next 2 months?** At every month (44-53 past dates
  since 2022) I picked the variants that were profitable over the previous 3, 6 or 12 months and measured only their
  trades opened in the following 2 months.
  - **3-month and 6-month winners: no better than picking at random.** Their next 2 months averaged -0.069R and -0.077R
    per trade against -0.076R and -0.083R for everything. They made money in only about 1 in 5 of the 2-month periods.
  - **12-month winners: better than average, but still losing.** Their next 2 months averaged -0.035R per trade against
    -0.082R for everything (statistically real: p 0.005 on the calibrated test), beating the pool in 75% of periods, but
    they were profitable in only 36% of the 2-month periods. Picking them halves the loss; it does not make money.
  - **Latest test (picked on 14 Aug, measured 15 Aug-14 Oct):** 12-month winners +0.045R per variant on average, but
    pooled over all their trades about 0 (+0.004R). Break-even.
  - **"Profitable now and also survived Aug-Oct" (survivors):** 28 / 32 / 77 variants for 3 / 6 / 12 months, fewer than
    chance alone produces (about 160-190 on the calibrated luck check). No survivor is evidence of an edge.
- **Answer.** Nothing in the lab's history is reliably profitable for the next 2 months. Recent performance helps a
  little only on a 12-month lookback, and only as "loses less". The 12-month short-list is almost entirely one idea:
  daily trend following on the top-30 coins (EMA crossovers 50/200, 21/100, 9/50 and 90-day momentum, long and short),
  plus shorting the day's biggest gainers. If you want something running until December it can only be a paper test
  of a few of these, expecting roughly -0.03 to +0.05R per trade. The engine already runs close cousins (trend4h live,
  tsmom1d in shadow).

## Out-of-sample results (rolling walk-forward, forward = next 2 months, entries after the pick date only)

| Rule | Lookback | Dates | Picked: next-2-month mean R | All eligible | Picked beat all | Picked > 0 | Calibrated p (sign-flip, day) | Works? |
|---|---|---|---|---|---|---|---|---|
| P (profitable) | 3 m | 53 | -0.069 | -0.076 | 47% | 19% | 0.055 | no |
| P | 6 m | 50 | -0.077 | -0.083 | 44% | 22% | 0.114 | no |
| P | 12 m | 44 | **-0.035** | -0.082 | 75% | 36% | **0.005** | relative only |
| T (top 10% by t) | 3 m | 53 | -0.073 | -0.076 | 49% | 25% | 0.378 | no |
| T | 6 m | 50 | -0.071 | -0.083 | 50% | 20% | 0.124 | no |
| T | 12 m | 44 | **-0.031** | -0.082 | 66% | 32% | **0.005** | relative only |

By year, 12-month rule P picked vs all: 2023 -0.044 / -0.093, 2024 -0.032 / -0.070, 2025 -0.019 / -0.072,
2026 -0.048 / -0.095. The relative edge is steady; the picks never made money on average in any year.

Latest test (pick 14 Aug, forward 15 Aug-14 Oct): P3 +0.031 (pool -0.026), P6 -0.001 (-0.035), P12 +0.045 (-0.001),
T3 -0.019, T6 -0.020, T12 +0.043 (means per variant); trade-pooled means -0.009, -0.015, +0.004, -0.040, -0.031, +0.000.

## Per family (winners 3/6/12 m and median mean R per trade 3/6/12 m)

Most recent winners at 12 months: strategy-lab top-30 ema_cross 28/60 (median +0.082R), top-30 inside_bar 10/20,
top-30 tsmom 16/60, delisting shorts on fut_delist 12/12 (+0.167R) and on any event 12/12 (+0.047R), Thursday maker
re-test 10/10 (+0.201R), futures-RR Donchian 5/6, batch-2 R2 4/6. Families with no winner at any horizon include B04,
B05, B01I, ORB, VWAP reversion and most seasonality rules. Full table: report.md "Per family".

## The 12-month short-list (paper only, owner decides)

| Variant | Trailing 12 m (sum R / trades, t) | Picked 14 Aug: Aug-Oct | Executable at 175 USDT |
|---|---|---|---|
| top-30 EMA 50/200, daily, long+short, 3 ATR stop, trailing exit | +23.65R / 45, t 3.32 | +2.42R / 13 | yes (6.8 USDT) |
| top-30 EMA 50/200, daily, 2 ATR stop, 1.5R target | +28.00R / 45, t 3.25 | +7.62R / 13 | yes |
| short the top-30's biggest 1-day gainers, 2 ATR, 7-day max | +75.41R / 751, t 2.83 | +10.38R / 19 | yes |
| swing S05 Holy Grail (EMA20), hand-picked large coins | +14.59R / 56, t 2.46 | (0 trades) | yes |
| top-30 EMA 21/100, daily, trailing exit | +26.15R / 71, t 2.38 | +2.00R / 15 | yes |
| top-30 EMA 9/50, daily, 3 ATR trailing | +30.41R / 115, t 2.38 | +2.85R / 14 | yes |
| top-30 90-day momentum, daily, 2 ATR trailing | +44.60R / 121, t 2.18 | +2.28R / 18 | yes |

These are close siblings (one trend signal with different exits), so they are about two independent bets, not seven.

## Verification

- Blind self-check of 3 dates and the latest test: max difference 2.8e-17. (A second, independent coder was planned in
  the spec; not done, so this is a self-check.)
- Mutation tests passed: changing results after a pick date never changes the pick; changing trades opened before the
  pick date never changes the forward result (no look-ahead).
- Shuffled-forward null: with forward results shuffled, the rule test gives p 0.35-0.91 (no false significance).
- Reproduction gates: the strategy-lab trade dump reproduced the same-day report.json exactly; all seven satellite grids
  reproduced their stored results.
- The pre-run review found the frozen random benchmark and luck check too generous for clustered sibling variants; the
  calibrated sign-flip test (declared before the run) is the one used above. On it, only the 12-month rules hold.

## Caveats

- Costs differ by source (flat vs real funding), so R is only roughly comparable across families.
- Some coin lists were chosen by hand (strategy-lab fixed-12, swing universe A, futures-RR majors); the top-30 lists are
  point-in-time.
- Two months is short and the test dates overlap (about 22-27 independent periods).
- November-December is one more episode; only a paper test can tell.
