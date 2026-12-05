# Batch 2 trading setups: pre-registration (17 Oct 2026)

Owner request (17 Oct 2026): "Check for more trading setups". This is batch 2, after the swing study of the same day (`docs/research/2026-10-17_swing_prereg.md`, `tools/swing_lab.py`, results in `docs/research/2026-10-17_swing_results.md`: 0 PASS, 6 WATCH, all S01).

This file fixes every rule **before any result is computed**. Two coders who follow it must produce the same trade lists.

- **Code:** `tools/batch2_lab.py` and `tools/test_batch2_lab.py` (new). They run on the lab VM (survivor-lab, folder `/opt/lab/research/batch2/`, with `data/` and `out/`) using public Binance data only. They use no keys, place no orders and run nothing on the laptop.
- **Inputs:** the batch-2 scout file `data/claude_scratch/setups2_scout.json`. It holds the lab inventory of every tested family (`inv`), the evidence review (`evid`), the trader review (`trad`), the data inventory (`data`), the shortlist with design notes (`pick`) and the critic's verdicts (`critic`). This batch is the critic's recommended batch.
- **Owner rules that bind this study:**
  - Every trade has a hard stop from its entry bar, live and in the backtest, and each setup is tested with 3 stop levels. No position is ever unstopped, including every short leg of a book.
  - Regimes are frozen before any result: the swing study's `states.csv` (sha256 `ba0ab44e...`) is reused unchanged, and no new state is added.
  - Costs and funding are real, out-of-sample testing is honest, and the multiple-testing bar applies.
  - Paper first: PASS or WATCH leads only to an engine shadow. Nothing goes live without the owner's OK, a code and engine-reviewer approval.
  - LLMs are never in the order path. Every rule here is mechanical.
  - No stop or halt rule is loosened.

---

## 0. Freeze protocol

1. **Commit 1:** this file. No setup has been computed on market data.
2. **Commit 1b:** `tools/batch2_lab.py` plus `tools/test_batch2_lab.py`. The tests use synthetic bars only. Still no setup on market data.
3. **Fetch and freeze readings (lab):**
   - `batch2_lab.py fetch` runs data stages 0 and 1 (section 10).
   - `batch2_lab.py freeze` writes the frozen input files of section 10.3 (`ranks.csv`, `segments.csv`, `spot_pairs.csv`, `ann_seen.csv`, the merged funding files) and `manifest.json` (sha256 of every input file), and prints the hashes.
   - `freeze` may compute ranks, listing dates, segments, rename checks, coverage counts and live-bar counts. It may not compute any trigger, stop, exit or return of a setup.
4. **Commit 2:** the hashes and data notes go into Appendix A. `batch2_lab.py` holds `FROZEN_MANIFEST_SHA256` and `FROZEN_STATES_SHA256`. `run` and `causality` refuse to start unless both match the files on disk and the lines in Appendix A. The committed prereg must be readable where the study runs (copied next to `batch2_lab.py` on the lab, or named by `BATCH2_PREREG`); a missing prereg is a refusal, not a skipped check.
5. **Run:** `batch2_lab.py run`, then `report`. Data stage 2 (the B05-A2 metrics files) is fetched inside `run`. The frozen rule of section 10.2 decides which files; their manifest is printed in the report. The report quotes the commit hashes, the states hash and the manifest hash.
6. **After any result is seen, nothing in sections 2 to 9 changes.**
   - A bug fix is allowed only when the rule text stays the same.
   - Each fix is logged in the report: what changed, and the trade counts before and after.
   - After a fix, every cell is re-run.
7. **Anything added later is EXPLORATORY.** That covers a new parameter, filter, coin group, stop, timeframe, regime or regime filter. It raises N for later studies and cannot PASS in this one.
8. **What has been seen before this freeze** (so the reader can judge how blind each test is):
   - No result exists for any batch-2 rule on these universes.
   - **B03:** the 9 Oct capitulation test (`data/claude_scratch/vol_strategy/capitulation-reversal/`) used the same z trigger and the same premium filter (F1, called ZP there) on 12 perps over 2022-01-01 to 2026-07-31. Its ZP long branch was the only positive one: 1h +0.15 to +0.17R (t 1.5-1.6, n about 725). F1 is therefore a selected near-miss, and both B03 windows are partly seen for 10 of its 12 coins.
   - **B01, B01-idio, B05, R1:** their triggers come from the Hyperliquid companion study (`data/claude_scratch/swing/hl/report.json`), whose mechanical results were measured on 2024-07 to 2026-10 draws (median June 2026). Their holdouts are only semi-blind. The design window 2022-01-01 to 2024-04-30 is fully unseen for these triggers.
   - **B04:** Kiefer & Nowotny publish results for 2021 to early 2026 Binance spot. Our holdout lies inside their sample, so it is semi-blind as well.
   - **R2:** S01's results on swing universes A and B and on the 14 LARGE-2022 coins (2022-2026) are known from the swing study and its audit.
   - **R1:** the lab's `sl-xs-reversal` (top-30 coins, 1-7 day formation) is known: best t 0.9. R1 uses a different universe (alt ranks 29-148).
   - **The critic's lab checks** counted funding rows per month. No returns were read.
   - **This writer's metadata probe (17 Oct)** read symbol names, the `daily.npz` keys and `first` index, exchangeInfo filter values, the `ranking_2022.csv` file of the swing study, and file hashes. No price, volume or return array was read.

---

## 1. Why these six, and what was dropped

### 1.1 The common thread
The swing study and lab rounds 1 to 7 found nothing that passes once stops, costs and honest out-of-sample testing are applied. The only near-edge is S01, a slow trend book on large coins.

The evidence review of 17 Oct points to one segment the lab never tested properly: **short-horizon reversal in small, illiquid, volatile coins**.
- In crypto the sign of short-horizon returns flips with liquidity. The largest coins show momentum, and small illiquid coins show reversal (Zaremba et al. 2021; Fičura 2023; Kozlowski, Puleo & Zhou 2021; Kiefer & Nowotny 2026).
- Every daily mean-reversion test in the lab so far ran on the 12 big perps or the top 30, exactly where the literature expects reversal to fail.
- The average reversal edge is tiny (about 1.3 bp per 15-minute trade against 5 bp or more of costs; arXiv 2608.21888). Only the tails can pay costs: large shocks, forced flow, or multi-week formation.

Five of the six setups are therefore reversal tests in the segment where reversal should live, each built to answer one known objection. The sixth (R2) re-tests the only WATCH the lab ever produced, S01, in a form the account can actually trade.

### 1.2 The six

| ID | Setup | Family | Timeframe | Side | Universe | Counted cells |
|---|---|---|---|---|---|---|
| B01 | Alt selloff buy (the "S11" offered to the owner) | time-series reversal | 1d, hold 1-5 days | long | alt ranks 1-28 and 29-148 | 36 |
| B01I | Idiosyncratic arm of B01 (ex-B02) | residual reversal | 1d, hold 1-5 days | long | alt ranks 1-28 and 29-148 | 6 |
| B03 | Forced-flow capitulation buy (F1 only) | capitulation reversal | 1h and 4h, hold 24-48 h | long | alt ranks 1-28 and 29-98 | 10 |
| B04 | 8-10 week cross-sectional reversal, executable form | medium-horizon reversal | weekly cohorts on 1d, hold 4 weeks | long-short and long | alt ranks 9-148, most volatile third | 24 |
| B05 | Hype-rally fade | blow-off short | 4h, hold up to 5 days | short | alt ranks 29-148 | 9 |
| R1 | Cross-sectional short-horizon reversal, market-neutral | short-horizon reversal | daily or weekly rebalance | long-short and long | alt ranks 29-148 | 12 |
| R2 | S01 on a point-in-time top 20, netted | trend | 1d, open-ended | long | top 20 incl. BTC/ETH | 6 |

**B01, alt selloff buy.**
- **Evidence for:**
  - Zaremba et al. 2021 (IRFA, 3,600+ coins): daily reversal in illiquid coins, momentum in the largest.
  - Fičura 2023: weekly reversal in small illiquid coins (t -7.31).
  - Bianchi, Babiak & Dickerson 2022 (J. Banking & Finance, 2017-22, in-sample): reversal concentrated in low de-trended-volume pairs, 1.26%/day gross. This is why B01 has a low-volume arm. The high-volume arm tests the opposite "selling climax" view (Campbell, Grossman & Wang 1993).
  - Hyperliquid study, 36 verified traders: mean reversion is their main habit (used 2.7x more than random timing). The mechanical rule made +2.55 points on small alts, gross and without stops, so this is an upper bound.
- **Evidence against:** Dashyan 2026 (SSRN 7363482): flush reversion in 20 crypto perps is negative net of beta in every year, and the effect collapses once each date is counted once. The mark-to-market t in check 1 counts each date once for exactly this reason.
- **Why untested:** rsi2, bb_fade, S06 and S07 ran on the 12 big perps, and xs-reversal on a top-30 book. None used a trigger scaled by each coin's own volatility, the 31-150 liquidity tier, the volume split, or Connors' SMA5/time exits with wide stops.
- **Sources:**
  - ideas.repec.org/a/eee/finana/v78y2021ics1057521921002349
  - wp.ffu.vse.cz wps-202301-0003
  - wrap.warwick.ac.uk/id/eprint/165914
  - papers.ssrn.com abstract_id=7363482
  - academic.oup.com/rfs 25/7/2005 (Nagel 2012)

**B01I, idiosyncratic arm (ex-B02, merged by the critic).** This is the same book as B01, with the trigger replaced by a drop in the coin's own residual after removing its BTC beta, on a day when BTC is calm.
- **Evidence:**
  - In equities, extreme moves without news reverse and moves with news drift (Chan 2003, JFE; Savor 2012, JFE).
  - Residual reversal is stronger and more consistent than raw reversal (Blitz, Huij, Lansdorp & Verbeek 2013, J. Financial Markets; Da, Liu & Schaumburg 2014, NY Fed SR 513).
  - In crypto, arXiv 2608.21888 finds sign reversal in 90% of 183 Binance pairs.
- **What it answers:** if B01 is positive but B01I is flat, B01 is crash-date beta, not reversal.
- **Caveats and choices:**
  - The filter excludes only Binance delist-type announcements (`r7/delist/events.csv`), so it is named "no Binance delist-type announcement", not "no news".
  - The exits, stops, caps and tie-break are B01's exactly, so the contrast with B01 is clean.
  - The 4h arm was dropped: it overlaps B03, and its half-retrace target was concave.

**B03, forced-flow capitulation buy.**
- **Evidence:**
  - Xue & Zhou 2026 (J. Econ. Dynamics & Control): the past 1-hour return negatively predicts the next 1-4 hours in 289-305 of 319 Binance pairs.
  - arXiv 2608.21888: the reversal concentrates after aggressive taker flow.
  - Hourly BTC drops of 5% were followed by +2.4% at 6 hours and +3.1% at 24 hours (J. Applied Economics 2022, gross, before 2022).
  - Our own 9 Oct test: the perp-discount branch was the only positive one.
- **Why it runs again:** the 9 Oct test used 12 perps, a 0.1-ATR stop with far targets (22% win rate), and one test month. Here the stops are wide, the exits are a full retrace or a time limit, and the universe is a point-in-time top 100 with delisted coins.
- **Caveats:**
  - F1 is a selected near-miss, so B03 must also be positive on coins outside the 9 Oct twelve (extra PASS check).
  - F2 resembles the strongly negative 9 Oct ZVW branch (t -4.2) and is report-only.
  - The 1h S1 stop is dropped: at 2-4% wide, costs would eat 0.1-0.2R per trade.

**B04, 8-10 week cross-sectional reversal.**
- **Evidence:**
  - Kiefer & Nowotny 2026 (SSRN 6703978) find 8-10 week losers-minus-winners reversal on Binance USDT spot pairs over 2021-2026, nearly orthogonal to the market. It is stronger among volatile tokens and once the largest tokens are excluded. Section 3.4 records exactly what was read.
  - Dobrynskaya 2023 and Kozlowski, Puleo & Zhou 2021 (SSRN 4256709, 3913263) find reversal beyond about one month, strongest in small coins.
  - Nagel 2012 explains reversal as pay for providing liquidity.
- **Why untested:** xs-reversal used 1-7 day formation, xs-momentum 7-30 days, weekly TSMOM L30/L90, and the round-4 factor books had no price-reversal factor at 8-10 weeks.
- **What is counted:** the critic's executable form (3 names per side, one cohort every 4 weeks). The academic overlapping book cannot pass the executability check at 175 USDT, so it runs as an uncounted replication.

**B05, hype-rally fade.**
- **Evidence for:**
  - Hyperliquid "short after a rally": verified traders made +5.8 points vs random timing (n 239, CI90 +2.8 to +8.7).
  - The mechanical rule made +1.78 points, on small alts only; large alts lost about 5.7%.
  - Li, Shin & Wang 2025 (JFQA): pumps reverse soon after the spike.
  - Schmeling, Schrimpf & Todorov 2026 (Management Science; BIS WP 1087): high carry predicts crashes and long liquidations.
- **Evidence against:**
  - S04 had only 6 trades on 12 coins.
  - The round-7 event shorts failed in holdout (+0.084R, t 1.35).
  - Upbit-fade shorts lost about 0.22R per trade to funding.
  - MYX-type squeezes.
  - Arm A1 resembles the short side of the engine's funding_fade, whose forward shadow made -0.27R over 71 trades.
- **Why untested:** no continuous rally trigger was ever run on the broad small-alt universe with crowding confirmation, a failure-candle entry, a hard stop and a funding stop.

**R1, cross-sectional short-horizon reversal in small alts.** This replaces B08 (critic).
- **Evidence:** Fičura 2023 (weekly, t -7.31), Zaremba 2021 (daily), Kozlowski, Puleo & Zhou 2021, and Bianchi et al. 2022 all place short-horizon reversal in small illiquid coins.
- **Why untested here:** our only cross-sectional reversal test ran on the top 30, where the literature predicts failure.
- **Why it matters:** being market-neutral, R1 answers Dashyan's crash-date critique directly. Its breadth (8 legs, about 1,000 daily or about 150 weekly rebalances) gives it one of the few realistic shots at the bar.

**R2, S01 on a point-in-time top 20, netted.** This replaces B07 (critic).
- S01 (Zarattini, Pagani & Barbon 2025, SSRN 5209907) is the only WATCH in the lab's history. It has two known defects:
  - **Hindsight coin choice:** +0.53R on the hand-picked large coins becomes +0.29R on all 14 LARGE-2022 coins (marked-to-market t about 1.9-2.0).
  - **Not executable:** 72% of its sub-orders are under 5 USDT.
- R2 tests both defects at once, on the universe the paper actually used, in a netted form with one position per coin.

### 1.3 Honest priors (corrected per critic.overall §4)
- **The bar.** Check 1 needs a mark-to-market daily t of at least 4.13 over the 3-year design window. Since t = annualised Sharpe x sqrt(years), that takes a design Sharpe of at least **4.134 / sqrt(3.0) = 2.39**. WATCH (t >= 2) takes a Sharpe of at least **1.15**.
- **Who can reach it.** Slow books (B04, R2) cannot realistically reach the PASS bar. Only high-breadth designs (B01, R1, B03) have a real chance.
- **WATCH is hard for capped exits.** WATCH checks (d) and (e) of section 6.5 need trades of +3R or more. Setups whose exits cap the upside (B01, B01I, B03, R1, and B05, whose take-profit sits near +3R) will rarely meet them. This is stated now, as a consequence of the frozen exits, and is not a reason to change them.

| Setup | Scout prior P(PASS) | Corrected P(PASS) | Corrected P(WATCH) | Main reason |
|---|---|---|---|---|
| B01 | about 4% | about 2% | about 10% | a 5-slot book needs a design Sharpe of 2.4; Dashyan's crash-date clustering; capped exits make WATCH (d) hard |
| B01I | about 3% (as B02) | about 1% | about 5% | thin sample: >= 5% residual drops on BTC-calm days |
| B03 | about 4% | about 2% | about 5% | re-test of a selected near-miss (t 1.5-1.6 on 12 coins); 1-2 day holds rarely reach +3R |
| B04 | about 6% | under 1% | about 10% | slow book; the paper's own Sharpe of 1.0-1.7 comes before our small-coin costs and with only 3 names per side |
| B05 | about 3% | about 1% | about 5% | squeeze tails; A1 starts from a negative prior; a 2-slot book has low breadth |
| R1 | about 3% (critic) | about 3% | about 10% | highest breadth; but daily rebalancing costs about 0.34% per leg round trip |
| R2 | (not priced) | about 0% | about 20% | slow trend book; WATCH feeds the planned swing_s01 shadow |

**Batch expectation:** 0 PASS and 0 to 2 WATCH. R2 is the likeliest WATCH. P(at least one PASS) is about 5-8%.

### 1.4 Dropped (with reasons)
- **B06, deleveraging-then-confirmation rebound.**
  - The weakest evidence: one vendor study on BTC with n = 13 events, which its authors say does not survive multiple testing.
  - It needs the heaviest fetch (about 100k metrics files).
  - The rule as written had a look-ahead (the 00:00 metrics row holds the 00:05 snapshot).
  - Its arms repeat tested ideas: E2 is close to the long side of funding_fade (-0.27R), E1/E3 sit inside B01, and round 6 found OI change negative.
- **B07, S01 short mirror.**
  - A repeat in substance: tsmom 'both' on the top 30 (shorts t 3.1 in-sample, -0.19R in 2020-21), the top-30 Donchian 'both' and trend4h shorts.
  - Both windows are already seen, and 124 of 130 alts of January 2022 fell, so the raw mean is bear beta.
  - The ensemble form cannot pass the executability check. R2 takes the slot.
- **B08, relative strength after BTC stress.**
  - A regime-gated slice of the flat xs-momentum.
  - Screener-only evidence, about 25-35 design-window events, clustered in bear markets. R1 takes the slot.
- **B09, liquidation-wick limit ladder.**
  - Execution risk: the resting bids reserve margin for about 28 orders at once (about 250 USDT of notional at 175 USDT equity). (The scout also said PERCENT_PRICE rejects deep buy limits; that was wrong: for USDⓈ-M, PERCENT_PRICE bounds a BUY only from above, price <= mark x multiplierUp, and a SELL only from below, price >= mark x multiplierDown. Corrected before commit 1; the drop stands on the other reasons.)
  - "Cancel after the 2nd fill" is unrealistic in sub-minute cascades: up to 28 x 0.5% = 14% of equity could fill in one minute.
- **B02 stand-alone:** merged into B01 as B01I (6 cells, B01's exits).
- **B03 F2 arm:** report-only (resembles the 9 Oct ZVW long, t -4.2).
- **B03 1h S1 stop:** dropped (costs of 0.1-0.2R per trade).
- **B04 overlapping research book:** uncounted replication (not executable).
- **The 2020-21 extension:** `daily.npz` holds non-BTC perps only from 2021-06, and only coins alive in 2022. The extension is unavailable and survivor-biased, so it is not run.
- **Every candidate rejected in `pick.rejected`** (27 items), in short:
  - **Merged, not dropped:** C3 low-volume reversal and C10 selling climax are B01's volume arms.
  - **Already tested:** C4 RSI-2/IBS (rsi2 -0.025R, bb_fade -0.044R).
  - **Families the owner closed:** sweep and reclaim (C02/C8, S06 failed, the 1m-4h sweeps failed) and all other sweep/S&R variants (C03 SFP, C04 range deviation, C05 Monday range, C06 ICT daily open, C13 Asia range). Their support is vendor claims only.
  - **Event-short idea closed after round 7:** C9 post-listing decay short.
  - **Not executable at 175 USDT or not a setup:**
    - C11 carry-extreme filter: an overlay, judged only on survivors.
    - ALT/BTC and ETH/BTC ratio trends: they need a BTC leg.
    - BTC ETF flow (C14): BTC only, too few trades, and price drives the flows.
  - **Low prior or repeats:**
    - C09 spot-led breakout: breakouts were worse than random in the Hyperliquid study.
    - C11 anchored VWAP: no crypto evidence.
    - C12 funding-reset pullback: a pullback-family variant.
    - The CTREND/ML composite: survives only in large coins, where momentum books were flat.
    - The classic-patterns batch.
    - 6h/8h/12h/3d/weekly variants of tested families.
    - Daily-state with a 4h-entry multi-timeframe version.
  - **No data or no catalogue:**
    - Sector baskets: no free point-in-time sector map.
    - TradFi perps: under a year of history.
    - Order-book depth and aggTrades CVD: bookDepth starts 2023, and depth conditions nothing.
    - Options: BTC/ETH only, from 2023.
    - Stablecoin supply, Fear & Greed and social volume: overlays only.
    - Korea premium: the Upbit API is blocked from the lab.
    - Cross-venue derivatives: Hyperliquid history is too short.
    - Macro calendar: too few events, BTC only.
    - New event types: no timestamp-proven catalogue.
  - **Not a backtest:** a forward copy of the 36 Hyperliquid wallets.
  - **Regime-gated variants:** forward tests only, never a pass route.
  - **S01 on Zarattini's universe:** first parked by the pick, then adopted by the critic as R2.

### 1.5 Pre-registered directional hypotheses (fixed before any result)
- **H1 (B01):**
  - The 'low' DV arm has a higher main-window mean R than the 'high' arm in both tiers and all stops.
  - The SMALL tier (29-148) beats the LARGE tier (1-28).
  - Mean R is higher in VOLATILE than in CALM, and lower in BEAR than in BULL.
  - Losses cluster on market-wide crash dates (BTC z <= -1.5 cut).
- **H2 (B01I):** mean R of B01I is at least that of the matching B01 cells (T2, 'all', same tier and stop). A positive B01 with a flat B01I is read as crash-date beta.
- **H3 (B03):**
  - F1 cells are positive on coins outside the 9 Oct twelve.
  - Mean R is higher in VOLATILE states.
  - Losses cluster on a few cascade dates (10 Oct 2025, Aug 2024).
- **H4 (B04):**
  - The long-short arm is roughly state-neutral, and its daily marks have a BTC beta near 0.
  - Skip 7 does at least as well as skip 0.
- **H5 (B05):**
  - Arms A1 and A2 beat A0.
  - Shorts do better in BEAR.
  - The report-only LARGE tier does worse than the counted SMALL tier.
- **H6 (R1):**
  - The long-short arm is positive with book beta near 0.
  - The LONG arm is worse in BEAR.
  - Gross reversal is larger for daily formation, but net results may favour weekly because of costs.
- **H7 (R2):**
  - NET-5 has a higher PF than NET-3.
  - Results are positive in BULL and negative in BEAR-VOLATILE, as for S01.

---

## 2. Common mechanics (all setups)

### 2.1 Data, bars and timestamps
- **Daily bars (1d)** come from `/opt/lab/research/regimes/daily.npz`: 872 USDT-M perps, UTC days 2020-01-01 to 2026-10-14, arrays O, H, L, C, QV.
  - Day d opens at 00:00:00 UTC and closes at 24:00:00 (the next day's 00:00:00).
  - Non-BTC perps start at 2021-06-01 in this file. For days before a symbol's first `daily.npz` day, bars come from the archive um 1d klines (section 10). They serve as warm-up only; no signal is taken before 2022-01-01.
  - QV is quote volume in USDT. From 2022 it is the sum over the day's 4h bars of base volume x 4h close, an approximation used only for ranks, the R2 liquidity gate and B01's DV ratio.
- **4h and 1h bars** are archive um klines (`futures/um/monthly/klines/{SYM}/{4h,1h}/` plus daily files for 2026-10). They have 12 columns, including quote_volume and taker_buy_quote_volume.
  - A 4h bar opens at 00, 04, ..., 20 UTC; a 1h bar opens on the hour.
- **Premium index:** 1h premiumIndexKlines. The close of the 1h bar is the premium at that bar's close. The 4h premium is the 1h premium close at the 4h bar's close.
- **Live bars:** a daily bar is LIVE if QV > 0 and H > L. An intraday bar is live if V > 0. No signal is taken on a non-live bar, and every window a rule uses must consist of live bars only. Otherwise the value is undefined and no signal is taken.
- **Signals and entries:** a signal on bar u is computed at its close. It is acted on at the open of u+1, the same instant. No signal uses any value after the close of its bar.
- **Data end:** the daily bar of 2026-10-14 (the last `daily.npz` day; freeze readings confirm it is complete). Intraday bars after 2026-10-14 23:59:59 UTC are dropped.
- **Notation:**
  - O, H, L, C, V, QV per bar.
  - r_u = ln(C_u / C_{u-1}).
  - s = signal bar, e = entry bar, E = entry fill, X = exit fill, S0 = initial stop, D = initial risk per unit.
  - "sd" is the sample standard deviation (ddof 1). "Percentile" is numpy's default (linear interpolation).
  - Bar counts are in the setup's own timeframe unless a unit is named.

### 2.2 Coin identity, exclusions, renames
1. **Excluded symbols:**
   - Every `daily.npz` symbol whose `underlyingType` in the frozen exchangeInfo snapshot (`/opt/lab/research/events/meta/fapi_exchangeInfo_20261008.json`) is not COIN. There are 196 such symbols (Appendix B.1: equities, HK/KR/CN equities, commodities, an index, pre-IPO PREMARKET and FX).
     - The exclusion applies to a symbol's segments (item 3) that start on or after its snapshot `onboardDate` minus 7 days. An earlier segment of a reused ticker is judged as a crypto coin.
   - Also excluded: the COIN-type symbols that track fiat or a commodity: USDCUSDT, PAXGUSDT, XAUTUSDT, BTCDOMUSDT, DEFIUSDT, FOOTBALLUSDT and BLUEBIRDUSDT. None is in `daily.npz` today; the list makes the rule complete.
   - The 25 `daily.npz` symbols absent from the snapshot are all crypto and are kept (Appendix B.2).
   - USTCUSDT is kept: it lost its peg in May 2022 and trades as a volatile coin.
2. **Base identity:** the symbol minus "USDT".
   - For the 16 multiplier contracts of Appendix B.3, the multiplier prefix is stripped (1000PEPEUSDT gives PEPE; 1MBABYDOGEUSDT gives BABYDOGE). The exception is a stripped base that equals another eligible symbol's base; then the full name is kept (1000000BOBUSDT stays 1000000BOB because BOBUSDT exists).
   - No other prefix is stripped (1INCHUSDT gives 1INCH).
3. **Segments:**
   - A symbol's daily series is split wherever more than 7 consecutive calendar days have no live bar. Each segment is a separate coin and ends at its last live bar.
   - The first segment keeps the base identity. Later segments become "BASE#2", "BASE#3" and so on.
   - This covers ticker reuse: LITUSDT was Litentry until 2025, then Lighter from 2025-12-23. It also covers delisting holes such as CVC's.
4. **Old LUNA:**
   - LUNAUSDT bars dated after 2022-05-13 are dropped before segmenting.
   - LUNA2USDT (Terra 2.0) and 1000LUNCUSDT (Terra Classic) are separate coins and are never spliced with old LUNA.
5. **Renames:** Appendix B.4 lists the candidate pairs (old to new).
   - **Test (checked at freeze, recorded in Appendix A):** a pair is a RENAME if the new symbol's first live daily bar is 0 to 60 days after the old symbol's last live daily bar.
   - **For a RENAME:**
     - The new symbol's first segment takes the old identity and the old listing date, and cooldowns carry over.
     - Prices are NOT spliced: indicators restart on the new symbol's own bars.
     - A position open at the old symbol's last live bar is force-closed there (flag "rename").
   - A candidate that fails the test is two separate coins.
   - Mergers are not renames (AGIX and OCEAN into FET; KEEP and NU into T).
6. **Listing date:**
   - For the first segment of a symbol: the open date of the first row of its earliest um 1d archive file on data.binance.vision (monthly or daily), from the S3 listing at freeze. If no 1d archive file exists, the first live `daily.npz` bar.
   - For later segments: the segment's first live bar.
   - RENAMEs inherit the old listing date.
   - Listing age on day d = d minus the listing date, in days.

### 2.3 Point-in-time ranks and tiers
- **Computing the ranks.** On the 1st of each month m (00:00 UTC, day d_m), for every eligible coin with at least one live daily bar in days d_m-30 to d_m-1:
  - QV30 = (sum of QV over those 30 days, with a non-live or missing day counted as 0) / 30 [lab choice: zero-fill, so a fresh listing is not ranked on a few hype days].
  - **rank_all:** 1 = largest QV30. Ties go to the alphabetically first symbol.
  - **alt_rank:** the same order with BTC and ETH removed (critic fix: BTC and ETH are not always ranks 1-2).
  - median_QV30 = the median of the same 30 daily QV values, zero-filled (used by R2).
- **When ranks apply.** The ranks of month m are in force for every bar whose open time falls in month m. A trade's tier is fixed by the rank in force at its signal bar. Later rank changes never close a position.
- **Tiers:**

| Tier | alt_rank | Scout name |
|---|---|---|
| LA (large alts) | 1-28 | ranks 3-30 |
| SA (small alts) | 29-148 | ranks 31-150 |
| SA100 | 29-98 | ranks 31-100 (B03) |
| MV (B04 base) | 9-148 | ranks 11-150 |
| TOP20 (R2) | rank_all 1-20 after R2's filters (section 3.7) | |
| BTC/ETH | the two coins | report-only control |

- **Output:** `ranks.csv` holds every month from 2022-01 to 2026-10, with columns month, symbol, segment, identity, qv30, rank_all, alt_rank, median_qv30, listing_date, listing_age, r2_member. Its sha256 is frozen at commit 2.

### 2.4 Indicators
- **SMA_n, EMA_n (seeded with SMA_n), ATR14 (Wilder):** exactly as in swing §2.2, computed on the setup's own timeframe.
- **Recursive indicators (ATR14, EMA_n) skip non-live bars:** the recursion runs over the segment's live bars of that timeframe only. A missing or non-live bar inside the segment is skipped and has no value, and the next TR uses the previous live close.
- **ATR14 burn-in:** usable from the 42nd live bar of a segment in that timeframe (3 x 14) [lab choice; the swing study used 100 daily bars, too long for a 60-day listing filter].
- **Missing history:** a value that needs bars before the segment's first bar is undefined.

### 2.5 Books, positions, caps
- **Books:** each cell is an independent book. A cell is setup x tier x parameter x arm x stop.
- **One position per coin:** at most one position per coin identity per cell.
- **Caps and ties:** concurrency caps, cooldowns and tie-breaks are set per setup in section 3.
- **Cooldowns** are measured between the last exit fill time and the new entry fill time (B05: the arming time; see section 3.5).
- **Free slots:** the free slots for entries at the open of bar u+1 are the cap minus the positions open at the close of u, not counting positions scheduled to exit at that same open. A coin whose position exits at an open is never re-entered at that same open.
- **When a signal is not taken:** a signal whose entry bar does not exist or is not live is void and logged. The same applies when the cap is full; signals are not queued.

### 2.6 Order of events inside a bar u (every timeframe)
1. **At the open:**
   - (a) If O_u is at or beyond the active stop (long: O_u <= stop; short: O_u >= stop), the position exits at O_u as a stop fill.
   - (b) Otherwise, exits scheduled for this open run at O_u. These are: close-based exits decided at the close of u-1, time exits, funding-stop exits, rebalance and cohort exits, and carry-over accounting (section 2.7).
   - (c) Entries decided at the close of u-1 fill at O_u. The hard stop rests from the fill. The B03 target, when the trade has one, is placed at O_e (section 3.3).
2. **Intrabar:**
   - If the stop is touched (long: L_u <= stop; short: H_u >= stop), the trade exits at the stop.
   - Otherwise, if a target or take-profit trigger is touched, the trade exits there.
   - If both are touched in the same bar, **the stop wins**.
   - This also applies on the entry bar (every batch-2 entry is at an open).
   - It also applies to a bar that opens through the take-profit or target (B05: O_u <= TP). That fill is still an intrabar fill: it is checked after the stop and stamped at the open plus half the bar.
   - No 1m data resolves ties. The same rule holds for every coin.
3. **At the close:**
   - Ratchet levels are updated and take effect from u+1.
   - Close-based exits and the funding stop are decided and execute at O_{u+1}.
   - When several exits fall on the same open (a signal exit, a time exit, a funding stop), the fill is the same. The trade is labelled by the first of them in the setup's exit list (signal exit, then time exit, then funding stop). For R2 the label decides whether the fresh-crossing rule applies. In books, a funding stop keeps its label over a rebalance or expiry exit (it removes the carry-over).
   - New signals are computed.
- **The active stop never loosens.** For a long it is the max of S0 and every ratchet level so far; for a short, the min.

### 2.7 Fills, costs, funding and R
**Fill prices** (s = class slippage per side, fixed at entry by the tier in force at the signal bar):

| Fill | Long | Short |
|---|---|---|
| Market at an open (entry) | E = O x (1 + s) | E = O x (1 - s) |
| Market at an open (exit: scheduled, time, rebalance, funding stop) | X = O x (1 - s) | X = O x (1 + s) |
| Stop exit, intrabar or gapped at the open | X = min(O, stop) x (1 - 2s) | X = max(O, stop) x (1 + 2s) |
| B05 take-profit (TAKE_PROFIT_MARKET, taker) | none | X = min(O, TP) x (1 + s) |
| B03 target (resting maker limit, trade-through rule) | X = target price, no slippage | none |
| Forced close | X = C x (1 - 2s) | X = C x (1 + 2s) |

**Costs**

| Item | Value |
|---|---|
| Taker fee | 0.05% of notional per fill: market, stop, take-profit-market and forced fills |
| Maker fee | 0.02%, only for a resting limit that fills, and only when the bar trades through it by at least 5 bp (sell limit: H >= limit x 1.0005; buy limit: L <= limit x 0.9995) |
| Slippage s per side | BTC/ETH 0.02%; alt_rank 1-28: 0.06%; alt_rank 29 and above: 0.12% |
| Doubled slippage | stop fills (intrabar or gapped) and forced closes |
| Funding | real, per settlement (1h/2h/4h/8h), from the merged table of section 10 |
| Missing funding | for each 00:00, 08:00 and 16:00 UTC slot with no real settlement of the coin in the 8 hours before it, a default settlement of 0.01% of notional is charged to the position, **long or short** (this replaces swing_lab's "shorts pay 0", because this batch holds shorts) |
| Funding stop | 0.5R on every position (below) |
| Cost stress (PASS check 5) | fees and slippage x2; funding x2 where it is a cost to the position, x1 where it is income (swing reading I8) |
| Entry-slippage stress (B01, B01I, B03; PASS check 5) | entry slippage = max(s, 0.05 x (H_s - L_s) / C_s): 5% of the signal bar's range, for crash-day spreads |
| Spot sensitivity (longs, report-only) | 0.10% fee per side, no funding, no funding stop; trades whose base has no spot pair in the entry month are dropped from this run |

**Time stamps of fills:**
- A fill at an open is stamped at the bar's open time.
- An intrabar fill (stop, target, take-profit) is stamped at the open time plus half the bar length (daily 12:00:00; 4h +2 h; 1h +30 min).
- A forced close is stamped at the bar's close minus 1 second.

**Funding:**
- **Which settlements are charged:** a settlement at time tau is charged when t_entry < tau <= t_exit. The settlement times are the coin's real settlement times (calc_time rounded to the nearest hour) plus the default slots above.
- **Amount at a real settlement:** rate(tau) x P(tau) per unit. P(tau) is the open of the bar of the setup's **base timeframe** that contains tau:
  - daily: B01, B01I, R2;
  - 4h: B04, B05, R1;
  - 1h or 4h: B03's own arm.
- **Direction:** longs pay positive rates, and shorts receive them. Negative rates reverse the direction.
- **Fund** = the sum over charged settlements of the funding paid per unit (positive = paid, negative = received).

**Initial risk and R:**
- S0 is the variant's initial stop, computed from E after the fill. D = E - S0 for a long, S0 - E for a short. If D <= 0, the trade is skipped and logged.
- Long: R = (X - E - f_in x E - f_out x X - Fund) / D.
- Short: R = (E - X - f_in x E - f_out x X - Fund) / D.
- f_in and f_out are the fees of the entry and exit fills (0 for a carry-over).
- Every trade has weight 1, so n_eff is the number of trades.

**Funding stop.** At every close u >= e of the base timeframe, if Fund(t_entry, close of u) / D >= 0.5, the position exits at O_{u+1}. A price stop does not cap funding (the BABY lesson).

**Carry-over (B04, R1).** When a leg's coin is selected on the same side at the next rebalance, the leg is not traded.
- Its trade closes at that rebalance open at X = O, with no fee and no slippage.
- A new trade opens at E = O, with no fee and no slippage, and a fresh stop computed from that E.
- Funding continues without a break.

### 2.8 Delisting, holes, renames, data end
- **Forced close:** a position still open at the last live bar of its segment (delisting, hole or rename) or at the data end is closed at that bar's C, with doubled slippage. It is stamped at the bar's close minus 1 second and flagged (delist / hole / rename / data_end).
- **Intraday series** end at the last live intraday bar at or before the end of the daily segment.
- **Entries need a live next bar.** An entry needs bar s+1 to exist and be live. A signal on a segment's last live bar is therefore void.

---

## 3. The setups: exact rules

Coding choices that are not in the sources are marked **[lab choice]**.

### 3.1 B01 alt selloff buy. Long only, 1d. 36 counted cells.
- **Tiers (counted):** LA (alt_rank 1-28) and SA (alt_rank 29-148), from the rank in force on signal day t. BTC/ETH run the same rules as a report-only control.
- **Eligibility at the close of day t (all must hold):**
  - The coin is not excluded and is in the cell's tier.
  - Listing age >= 60 days.
  - Bars t-33 to t are all live.
  - ATR14_t (daily) is defined.
  - The coin has no open position in this cell.
  - The cooldown has passed: the entry time O_{t+1} is >= the coin's last exit fill time in this cell + 72 h.
- **Triggers, one per cell:**
  - s30_t = sd(r_{t-32} .. r_{t-3}), 30 returns that exclude the trigger window.
  - **T1:** ln(C_t / C_{t-3}) <= -2 x s30_t x sqrt(3). Score z = ln(C_t / C_{t-3}) / (s30_t x sqrt(3)).
  - s30'_t = sd(r_{t-30} .. r_{t-1}).
  - **T2:** r_t <= -2.5 x s30'_t. Score z = r_t / s30'_t.
- **Volume arm, one per cell:** DV_t = QV_t / mean(QV_{t-30} .. QV_{t-1}).
  - 'all': no condition.
  - 'low': DV_t <= 1.0 (Bianchi liquidity shock).
  - 'high': DV_t >= 3.0 (selling climax).
- **Entry:** market long at O_{t+1}.
- **Cap and ties:**
  - At most 5 open positions per cell.
  - When signals at one close outnumber the free slots, the most negative z of the cell's own trigger goes first; ties go to the alphabetically first symbol.
- **Stops:**

| Stop | S0 |
|---|---|
| S1 | E - 2.0 x ATR14_t |
| S2 | max(E - 3.5 x ATR14_t, 0.70 x E), i.e. capped at 30% |
| S3 | 0.85 x E |

- **Exits:**
  - (1) **SMA5 exit:** at every close u >= e (checked from the entry bar's own close, never the signal bar), if C_u > SMA5_u, exit at O_{u+1}.
  - (2) **Time exit:** at O_{e+5}, after 5 daily closes.
  - (3) The funding stop.
  - (4) The hard stop.
  - (5) A forced close.
  - No profit target.
- **Report-only, not counted:**
  - The C_t > SMA100_t filter.
  - The market-wide vs idiosyncratic split: BTC z_t <= -1.5, with z defined as in 3.2.
  - The BTC/ETH control.
  - The swing universe A/B cut.
  - A maker-entry variant: a limit buy at O_{t+1} - 0.25 x ATR14_t, valid for bar t+1 only. It fills at the limit if L_{t+1} <= limit x 0.9995, with a 0.02% fee and no slippage; the stop is computed from that fill. It stays inside the PERCENT_PRICE band.

### 3.2 B01I idiosyncratic arm (ex-B02). Long only, 1d. 6 counted cells.
- **Same as B01 in everything except the trigger:** tiers, eligibility, cap of 5, cooldown, entry, stops S1-S3 and exits.
- **Additional eligibility:** bars t-61 to t are live for the coin and for BTCUSDT.
- **Beta and residual (excluding the current bar):**
  - Over days k = t-60 .. t-1, using the coin's r_k and BTC's b_k:
    - beta = cov(r, b) / var(b), both with ddof 1 (the OLS slope with an intercept);
    - u_k = r_k - beta x b_k;
    - sigma_e = sd(u_{t-60..t-1}).
  - e_t = r_t - beta x b_t.
  - BTC z_t = b_t / sd(b_{t-60..t-1}).
- **Trigger at the close of t (all must hold):**
  - e_t <= -3 x sigma_e.
  - C_t / C_{t-1} <= 0.95 (a drop of at least 5%).
  - BTC z_t > -1.5.
  - **No Binance delist-type announcement:**
    - **The rule:** no row of `/opt/lab/research/r7/delist/events.csv` (types delist, monitor and fut_delist) matches the coin's identity with an effective time in [00:00 of day t+1 - 72 h, 00:00 of day t+1].
    - **Effective time** = max(ann time, ann_seen_utc). The ann time is the row's release time at full precision: its `ann_ms` column. The `ann_utc` column is the same time floored to the minute, so a notice released at 00:00:40 is not known at a 00:00:00 fill. ann_seen_utc is used, as written, only where `paper_runner` logged it for the same announcement code (`ann_seen.csv`, frozen from `/opt/lab/paper/state.json` and `paper.json`; entries without a code, such as Upbit notices, are skipped). A backdated releaseDate must not exclude a trade on information that was not yet public.
    - **Matching:** the row's `sym` maps to an identity through section 2.2.
    - **Coverage:** the catalogue starts on 2022-04-04. Signals from 2022-01-01 to 2022-04-06 run with no or partial coverage and are flagged. Signals whose window ends after the catalogue's last row (recorded in Appendix A) are flagged as well (report-only).
- **Score for ties:** z = e_t / sigma_e, most negative first, then by symbol.
- **Volume:** no volume arm ('all'). There is no 4h arm.
- **Report-only:**
  - The same trigger with an announcement present (the contrast).
  - Trades inside DefiLlama unlock windows (±3 days of `r7/unlocks/events.csv`; that schedule has look-ahead).

### 3.3 B03 forced-flow capitulation buy, F1 only. Long only, 1h and 4h. 10 counted cells.
This is flagged as a **re-test of the 9 Oct selected near-miss** (section 0.8).
- **Arms:**
  - 1h: K = 720 bars (30 days), z threshold -4, hold 24 bars.
  - 4h: K = 180 bars, z threshold -3, hold 12 bars.
- **Tiers (counted):** LA (alt_rank 1-28) and SA100 (alt_rank 29-98), from the rank in force at the signal bar. BTC/ETH are report-only.
- **Eligibility at the close of bar t:**
  - Listing age >= 30 days [lab choice: the length of the z window].
  - Bars t-K-1 to t are all present and live (the z window needs C_{t-K-1}).
  - ATR14 (same timeframe) is defined.
  - The coin has no open position in this cell.
  - The cooldown has passed: the entry time is >= the last exit fill time + 24 h.
- **Trigger:**
  - z_t = r_t / sd(r_{t-K} .. r_{t-1}).
  - The 1h arm needs z_t <= -4; the 4h arm needs z_t <= -3.
- **F1 filter:**
  - P_t (the premium close of bar t) <= the 5th percentile of {P_{t-1} .. P_{t-K}}.
  - At least 0.9 x K of those premium values must be present; the percentile uses the ones present. Otherwise F1 is undefined.
- **Entry:** market long at O_{t+1} = bar e.
- **Cap and ties:**
  - At most 3 open positions per cell.
  - Simultaneous signals go most negative z_t first, then by symbol.
- **Stops (all capped at 15% below entry: S0 = max(level, 0.85 x E)):**

| Stop | Level | Arms |
|---|---|---|
| S1 | E - 2 x ATR14_t | 4h only |
| S2 | E - 4 x ATR14_t | 1h and 4h |
| S3 | L_t - 1 x ATR14_t | 1h and 4h |

- **Exits:**
  - (1) **Target:** a resting maker sell limit at C_{t-1}, the close before the shock bar, i.e. a full retrace.
    - It fills in bar u >= e when H_u >= C_{t-1} x 1.0005, at exactly C_{t-1}, with the maker fee.
    - It is placed at O_e only if C_{t-1} > E x 1.0005, the same rule as the random control (section 6.3); otherwise the trade has no target and exits by time, funding stop or stop.
    - Once placed, it rests until exit. PERCENT_PRICE never blocks it: for USDⓈ-M it bounds a SELL limit only from below (price >= mark x multiplierDown), and this target sits above the market. (Corrected before commit 1; the first draft had a multiplierUp placement rule with re-tries.)
  - (2) **Time exit:** at O_{e+24} (1h) or O_{e+12} (4h).
  - (3) The funding stop, checked at every bar close of the arm's timeframe.
  - (4) The hard stop. A stop and target touched in the same bar resolve as stop first, for every coin (one tie rule; no 1m data).
  - (5) A forced close.
- **Extra PASS condition (check 10):** over the main window, n_eff >= 15 and mean R > 0 on the trades of coins outside the 9 Oct twelve (Appendix B.5).
- **Report-only:**
  - No filter (close to the 9 Oct test; never a pass route).
  - The F2 arm: taker-sell share 1 - taker_buy_base_t / V_t >= 0.60 AND QV_t >= 3 x the median QV of bars t-K to t-1.
  - A post-only limit entry at C_t, valid for bar e only (maker trade-through rule).
  - The market-wide vs coin-only split (BTC z <= -2 on the same bar and timeframe).

### 3.4 B04 8-10 week cross-sectional reversal, executable form. Daily data, weekly cohorts. 24 counted cells.
**What was read for the skip and hold (17 Oct, before freezing):**
- **Read:**
  - The SSRN abstract page of Kiefer & Nowotny, "Reversal in Cryptocurrency Returns" (SSRN 6703978, posted 3 May 2026, revised 1 Jun 2026).
  - The authors' Substack summary "The Cryptocurrency Reversal Cycle" (13 May 2026).
- **Not retrievable:** the PDF. SSRN served the abstract page to three automated requests, including one through a stealth proxy.
- **What the two sources state:**
  - 8-10 week formation; losers minus winners; Jegadeesh-Titman overlapping portfolios.
  - Binance USDT spot, 2021-2026; seven universes; delisting handled by marking to the next delisting.
  - About 70 tokens in the Substack sample. The 8-week book made 39.6% a year (Sharpe 0.96).
  - High-past-volatility conditioning: Sharpe 1.19-1.35 in the abstract (NW t up to 3.31); the Substack gives 1.37.
  - Excluding the largest tokens: 1.38 (t 3.44) in the abstract; the Substack gives 1.69 without the top five mega-caps.
  - Circular block bootstrap: mean Sharpe 1.38, with 95% of draws above 0.67.
  - High-volatility version at 25 bp round trip: Sharpe 1.08 and 64.4% a year; robust to 50 bp.
  - The effect is equal-weighted and concentrated in midsize volatile tokens.
- **Not stated in either:** the skip period, the holding period, the turnover and the exact volatility cut.
- **Consequences, fixed here without any data:**
  - Formation is L = 56 or 70 days (8 and 10 weeks).
  - Skip s = 0 or 7 days, both counted, because the paper's skip is unknown.
  - Hold = 28 days [lab choice: the 4-week JT convention the scout fixed before any data].
  - Volatile = the top third by 60-day volatility.
  - Large tokens are excluded through alt_rank >= 9 (overall ranks 11 and above).
  - A later reading of the PDF can only add an uncounted replication row with the paper's own skip and hold.

**Rules:**
- **Calendar:** Mondays from 2022-01-03 (index j = 0) to the data end.
  - Offset k in {0, 1, 2, 3} starts a cohort on every Monday with j mod 4 = k.
  - Each offset is a separate account path. All four are computed for every cell.
- **Eligibility for the cohort of Monday t (00:00 UTC; data through the Sunday close t-1):**
  - Tier MV (alt_rank 9-148) in the rank in force for t's month.
  - Listing age >= 120 days.
  - Bars t-1-max(s+L, 60) to t-1 are all live (the formation and the 60-day volatility window).
  - ATR14_{t-1} (daily) is defined.
  - No events.csv announcement (any type) with an effective time in [t - 30 days, t]. Cohorts before 2022-05-04 run with a partial look-back and are flagged. Cohorts after the catalogue's last row are flagged as well (report-only).
- **Volatility cut:**
  - v = sd(r_{t-60} .. r_{t-1}).
  - Keep the ceil(n/3) eligible coins with the highest v (ties by symbol).
  - If fewer than 6 coins remain, no cohort starts that Monday.
- **Formation:** F = ln(C_{t-1-s} / C_{t-1-s-L}).
- **Arms:**
  - LS: long the 3 lowest F and short the 3 highest F.
  - LONG: only the 3 lowest F.
  - Ties go to the alphabetically first symbol.
- **Entry:** market at O_t, the Monday open. Each leg is one trade at equal risk. Eligibility uses the daily rules above only: a coin without a 4h series stays eligible (it counts in the volatility cut and the ranking), and if it is selected its leg is void (no entry bar) and logged (section 2.5). The same holds for R1.
- **Hold:**
  - The cohort expires at O_{t+28}, 4 Mondays later, when the same offset starts its next cohort.
  - Legs exit at that open, apart from carry-over legs (section 2.7).
  - A stopped or funding-stopped leg stays flat until expiry.
- **Stops per leg (base timeframe 4h; checked on every 4h bar from the entry bar; a gap through the stop fills at that 4h open with doubled slippage):**

| Stop | Long S0 | Short S0 |
|---|---|---|
| S1 | max(E - 2.5 x ATR14_{t-1}, 0.70 x E) | min(E + 2.5 x ATR14_{t-1}, 1.30 x E) |
| S2 | 0.80 x E | 1.20 x E |
| S3 | 0.70 x E | 1.30 x E |

  S1 is capped at 30% [lab choice; it can only tighten the scout's uncapped S1].
- **Other exits:**
  - The funding stop, checked at every 4h close; exit at the next 4h open.
  - A forced close at delisting.
- **How the counted cell is judged (decided here, flagged):**
  - All statistics pool the four offsets with equal weight.
  - Check 11 also requires each offset's main-window mean R to be above 0, so a lucky phase cannot carry the cell.
  - Executability (check 8) is judged per offset book, because one account runs one offset.
- **Uncounted replication:** the Jegadeesh-Titman overlapping book.
  - Weekly cohorts, 5 names per side, 4 cohorts live, each with 1/4 of the risk.
  - Stop S2 only.
  - L and s as above.
  - It is never unstopped.

### 3.5 B05 hype-rally fade. Short only, 4h. 9 counted cells.
- **Tiers:** SA (alt_rank 29-148) is counted. LA (alt_rank 1-28) runs the same rules as report-only.
- **Setup at the close of 4h bar t (all must hold):**
  - (1) **The rally:** R18 = ln(C_t / C_{t-18}) >= max(ln 1.30, 3 x s30 x sqrt(3)).
    - The rally window starts at the close of bar t-18.
    - D* = the last UTC day whose daily close is at or before that time.
    - s30 = sd of the daily returns r_{D*-29} .. r_{D*} (30 returns, before the window).
    - Score z18 = R18 / (s30 x sqrt(3)).
  - (2) **Extension:** C_t >= 1.25 x EMA20 of daily closes, computed through the last full UTC day before the day that contains bar t's open.
  - (3) **Listing age** >= 30 days.
  - (4) **Latest funding rate >= 0**, i.e. shorts are not already crowded.
    - "Latest" = the last real settlement at or before the close of t.
    - If no real settlement exists in the 8 hours before that close, the condition is undefined and the setup does not qualify.
  - (5) **Not on a 1h interval with an extreme rate:** NOT (current interval = 1 h AND |latest rate| >= 0.10%).
    - The current interval = the spacing in hours, rounded, between the last two real settlements at or before the close of t (critic fix).
  - (6) **Defined values:** every bar used is present and live, and ATR14 (4h) is defined.
- **Crowding arm, one per cell:**
  - **A0:** none.
  - **A1:** both of these:
    - Funding: over the real settlements in (close_t - 72 h, close_t], the mean of rate_i x 8 / interval_i is >= 0.0003 (0.03% per 8h-equivalent). This needs at least 3 settlements. interval_i is the rounded spacing in hours between settlement i and the coin's previous real settlement, which may lie before the window; the coin's first-ever settlement has no interval and is not used (nor counted).
    - Taker buying: sum(taker_buy_quote over bars t-17 .. t) / sum(quote_volume over bars t-17 .. t) >= 0.53.
  - **A2:** OIV(close_t) >= 1.5 x OIV(close_t - 72 h).
    - OIV(tau) = `sum_open_interest_value` from the raw um daily metrics files, in the row with the latest create_time <= tau - 15 min.
    - Why minus 15 minutes: a row stamped T holds the T+5 snapshot, so this is the critic's look-ahead fix. The same rule applies to the value 72 h earlier.
    - Rows are de-duplicated (first kept), and rows with OI value 0 or NaN are dropped.
    - If no row has a create_time in the closed window [bound - 60 min, bound] (bound = tau - 15 min) for either tau, A2 is undefined.
- **Arming (per coin and cell; the 12-bar window never restarts):**
  - A coin in state IDLE arms at the first close t0 where the setup and the arm hold, provided:
    - it has no open position;
    - close_t0 >= its last exit fill time + 168 h (the 7-day cooldown);
    - it is in tier SA in the rank in force at t0.
  - The window is bars t0+1 .. t0+12. Qualifying setup bars inside the window are ignored; they do not restart or extend it.
- **Trigger:**
  - The first bar s in the window with C_s < L_{s-1} (a close below the prior 4h bar's low).
  - The entry is a market short at O_{s+1}.
  - s is the signal bar of section 2.7: the slippage class comes from the rank in force at s. Tier membership (SA counted, LA report-only) is fixed at t0, as above.
  - Either way the window ends and the coin returns to IDLE: a trigger, a trigger refused because the cap is full (logged), or no trigger by the close of t0+12 (the setup is void).
- **Cap and ties:** at most 2 open positions per cell. Simultaneous triggers go highest z18 (from t0) first, then by symbol.
- **Stops:**
  - H = max(H_{t0-17} .. H_s): the highest high from the rally window through the trigger bar.
  - All stops are capped at 30% above entry: S0 = min(level, 1.30 x E).
  - They rest as stop-market orders on the last price. A gap through the stop fills at the open with doubled slippage; gap-through losses are reported separately.

| Stop | Level |
|---|---|
| S1 | H + 0.25 x ATR14_s (4h) |
| S2 | H + 1.0 x ATR14_s |
| S3 | 1.25 x E |

- **Exits:**
  - (1) **Take-profit:** a TAKE_PROFIT_MARKET buy at TP = E - 3D, which is valid only if TP > 0.
    - It triggers when L_u <= TP and fills at min(O_u, TP) x (1 + s), with the taker fee.
    - It is modelled as a TAKE_PROFIT_MARKET (taker fee and slippage), the conservative choice. (The critic's reason, that PERCENT_PRICE would reject a resting buy limit that far below the price, was wrong: PERCENT_PRICE bounds a BUY only from above. Corrected before commit 1; the rule is unchanged.)
  - (2) **Time exit** at O_{e+30}.
  - (3) **Funding stop**, checked at every 4h close against real 1h/2h/4h/8h settlements.
  - (4) The hard stop. A stop and TP in the same bar resolve as stop first.
  - (5) A forced close.

### 3.6 R1 cross-sectional short-horizon reversal in small alts, market-neutral. 12 counted cells.
- **Eligibility at rebalance day t (00:00 UTC):**
  - Tier SA (alt_rank 29-148) in the rank in force for t's month.
  - Listing age >= 60 days.
  - Formation (A): bars t-2 and t-1 are live. Formation (B): bars t-8 to t-1 are all live.
  - ATR14_{t-1} (daily) is defined.
  - No events.csv announcement (any type) with an effective time in [t - 30 days, t]. Rebalances before 2022-05-04 (partial look-back) and after the catalogue's last row are flagged (report-only).
  - The with-announcement version is report-only.
- **Formation, one per cell:**
  - **(A) Daily:** F = ln(C_{t-1} / C_{t-2}). Rebalanced every day at 00:00 UTC and held 1 day.
  - **(B) Weekly:** F = ln(C_{t-1} / C_{t-8}). Rebalanced every Monday at 00:00 UTC and held 7 days.
- **Arms:**
  - LS: long the 4 lowest F and short the 4 highest F.
  - LONG: only the 4 lowest F.
  - Ties go to the alphabetically first symbol.
  - If fewer than 8 coins are eligible, no book is formed that day (both arms).
- **Entry:** market at O_t. Each leg is one trade with equal risk.
- **Holding:**
  - A coin that stays selected on the same side is carried over (section 2.7), not re-traded.
  - A deselected leg exits at the rebalance open.
  - A stopped or funding-stopped leg stays flat until the next rebalance. It may then be selected again with full costs.
- **Stops per leg (resting from entry, capped at 30%; checked on 4h bars; a gap through the stop fills at the 4h open with doubled slippage):**

| Stop | Long S0 | Short S0 |
|---|---|---|
| S1 | max(E - 2.5 x ATR14_{t-1}, 0.70 x E) | min(E + 2.5 x ATR14_{t-1}, 1.30 x E) |
| S2 | 0.85 x E | 1.15 x E |
| S3 | 0.75 x E | 1.25 x E |

- **Other exits:**
  - The funding stop, checked at every 4h close.
  - A forced close at the last live bar.
- **Report-only:**
  - Vol-scaled F (F / sd of the 60 prior daily returns).
  - The DV <= 1 subset.
  - The book's BTC beta.
  - The top-30 version (link to sl-xs-reversal).
  - The with-announcement version.

### 3.7 R2 S01 on a point-in-time top 20, netted (NET-k). Long only, 1d. 6 counted cells.
- **Universe (members of month m):**
  - Filters first: on day d_m, keep eligible coins with listing age >= 365 days and median_QV30 >= 2,000,000 USDT.
  - Then take the 20 with the lowest rank_all (BTC and ETH included) [lab choice: filters first, so the universe has 20 members when possible].
  - Listing age uses section 2.2: archive-based and inherited through renames. It never uses `daily.npz` `first`, which truncates pre-2021-06 listings to 2021-06.
  - A coin that leaves the universe takes no new entries; an open position runs to its own exits.
- **Virtual S01 sub-positions:**
  - They run on every eligible coin's full daily series, archive warm-up included, whether or not it is a member. They have no costs and serve only to count.
  - For each L in {5, 10, 20, 30, 60, 90, 150, 250, 360}, they follow swing §3 S01 exactly:
    - A sub opens at O_{t+1} when C_t > max(C_{t-L} .. C_{t-1}) and the sub is flat.
    - M_u = (max(C_{u-L+1..u}) + min(C_{u-L+1..u})) / 2.
    - T_t = M_t and T_u = max(T_{u-1}, M_u). T_u rests as the sub's stop for bar u+1 and is hit on touch.
    - Max hold 365 bars.
  - S01's coin filters (365 bars and the 2M median at the signal) are replaced by the universe rule.
  - A sub whose L window is undefined is flat: it cannot open while C_{t-L} .. C_t are not all live. An open sub stays open while its M_u window is undefined, and its trail T does not rise at such a close.
  - As in swing S01 (whose series skips missing days), a signalled sub enters at the next present bar, live or not. This applies to the virtual subs only; the netted trades keep section 2.5.
- **n_t** = the number of L whose sub is open at the close of t or is signalled at the close of t (the subs that will be long during bar t+1 before any intrabar stop).
- **Netted trade, NET-k with k in {3, 5}:**
  - **Entry:** market long at O_{t+1} when all of these hold:
    - n_t >= k;
    - the coin is a member for month(t);
    - the coin is flat in this cell;
    - the cell has fewer than 10 open positions.
  - **Fresh crossing:** after an exit by stop, ratchet, funding stop or forced close, a new entry on that coin needs a close with n < k after the exit first [lab choice: stops a stopped trade from re-entering the next morning and stops a funding-stop exit from resetting itself].
  - **Ties** when more coins qualify than free slots: the higher n_t first, then the lower rank_all.
  - **Signal exit:** at O_{u+1} after the first close u >= e with n_u < k.
- **Hard stop (never loosened):**

| Stop | S0 |
|---|---|
| S1 | E - 2.5 x ATR14_t |
| S2 | 0.92 x E |
| S3 | 0.85 x E |

  - **Ratchet:** at every close u >= e, active stop_{u+1} = max(stop_u, M20_u), where M20_u = (max(C_{u-19..u}) + min(C_{u-19..u})) / 2.
  - D = E - S0. The ratchet never enters D.
- **Other exits:**
  - The funding stop.
  - A forced close.
  - There is no max hold.
- **Uncounted:**
  - The sub-trade ensemble on the same universe (for comparison with the swing study).
  - 25% vol-target sizing.
  - The cut outside the 20 coins already examined (Appendix B.6), reported because R2's PASS is out of reach anyway.

---

## 4. Stop variants (3 per setup, same entries)

| Setup | S1 | S2 | S3 | Cap |
|---|---|---|---|---|
| B01, B01I | E - 2.0 ATR14 (1d) | E - 3.5 ATR14 | 0.85 E | S2 at 30% |
| B03 | E - 2 ATR14 (tf), 4h only | E - 4 ATR14 (tf) | L_s - 1 ATR14 (tf) | all at 15% |
| B04 | 2.5 ATR14 (1d) | 20% | 30% | all at 30% |
| B05 | H + 0.25 ATR14 (4h) | H + 1.0 ATR14 (4h) | 1.25 E | all at 30% |
| R1 | 2.5 ATR14 (1d) | 15% | 25% | all at 30% |
| R2 | E - 2.5 ATR14 (1d) | 0.92 E | 0.85 E | plus the L=20 mid-channel ratchet |

- Entries are identical across the three variants of a setup. Every other exit applies unchanged in all three.
- Stop levels are as specified in the scout and critic, and each family is tested at several distances (owner rule of 15 Oct). No no-stop row is computed.

---

## 5. Regimes (frozen; reused unchanged)

- **The states file:** `/opt/lab/research/swing17/data/states.csv`, sha256 `ba0ab44eabc0301dd716400287bd71f79281138e3c3710330ef2073067c6d34e`. It is copied to `batch2/data/states.csv`, and the hash is checked by `freeze`, `run` and `causality`.
  - **Do not confuse it with** `/opt/lab/research/regimes/states.csv` (a different draft file, sha256 `a11382e1...`). That file is not used.
- **Contents:**
  - Eras A-E, with E = the AI/adoption era from 2025-10-10.
  - TREND (BULL/BEAR) and VOL (CALM/VOLATILE), defined as in swing §7.2.
  - DOM (ALT/BTC), descriptive only.
  - No new state is added.
- **Which state a trade takes:**
  - A daily signal at the close of day d takes the states of day d.
  - An intraday signal takes the states of the latest day whose close is at or before the signal bar's close.
  - A book leg takes the states of its signal date, the day t-1 whose close ends the formation (section 6.1).
- **Use:**
  - Every cell is reported by era, TREND, TREND x VOL and DOM, per tier.
  - Regimes are descriptive. No regime filter is a pass route.
- **I13 regime cap:**
  - A state works for a cell when its main-window trades with that state have n_eff >= 10 and mean R > 0.
  - A cell that meets every PASS check but works in fewer than 2 TREND states, or fewer than 2 TREND x VOL states, is WATCH if section 6.5 holds, otherwise FAIL.
- **No regime definition may change after any result is seen.**

---

## 6. Evaluation

### 6.1 Windows
- **Signal date:**
  - Daily setups: the signal day.
  - Intraday setups: the UTC date of the signal bar's open.
  - Books (B04, R1): day t-1, the last close the formation uses; the legs enter at O_t.
  - A trade belongs to the window of its signal date.
- **The windows:**

| Window | Signal dates |
|---|---|
| Design | 2022-01-01 to 2024-12-31 |
| Holdout | 2025-01-01 to the data end |
| Unseen sub-window (for the Hyperliquid-derived triggers) | 2022-01-01 to 2024-04-30 |
| Era E | from 2025-10-10 |
| Main | design + holdout |

### 6.2 Metrics (per cell and window)
- **Swing §8.2 metrics:** n_eff, win %, mean R, median R, PF, sum R, max drawdown in R (exit order), longest time under water, exits by type, average hold, top-5 trade share, sum R without the 5 largest trades, and big wins (net R >= 3) with their eras.
- **Executable share:** see section 7.
- **Mark-to-market (MTM) daily t, used in PASS check 1:**
  - For a trade, V(tau) = its net value per unit at time tau:
    - For a long before exit: C(tau) - E - f_in x E - Fund(t_entry, tau).
    - After exit: X - E - f_in x E - f_out x X - Fund(t_entry, t_exit).
    - Mirrored for shorts.
    - V = 0 before entry.
    - C(tau) at a daily mark is the coin's daily close.
  - Its mark for day d: m_d = (V(24:00 of d) - V(24:00 of d-1)) / D.
  - The cell's series M_d is the sum of m_d over the window's trades (those with signal dates in the window). It runs from the window's first day to the last exit day of those trades, zero-filled.
  - MTM t = mean(M) / (sd(M) / sqrt(T)), where T is the number of days.
  - Each date counts once, which answers Dashyan's date clustering and the overlap of trades.
- **Also reported:**
  - The exit-day t (swing §8.2, the same span) and the trade t.
  - A stationary block bootstrap of M (Politis-Romano, mean block 10 days, 10,000 resamples, seed 20261017): the 2.5% and 97.5% quantiles of mean(M) and the share of resamples with mean <= 0.
  - The top-5-dates share: the sum of the 5 largest M_d divided by the sum of M, reported when the sum is above 0.
  - For books, the OLS beta of M_d on BTC's daily log return.

### 6.3 Random control (1,000 sets per cell; numpy default_rng with seeds 1 to 1000)
**Event setups (B01, B01I, B03, B05, R2).** For each actual trade i on coin c with entry bar e_i:
1. **Draw:** pick an entry bar r uniformly among the bars of the setup's timeframe in [e_i - 60 days, e_i + 60 days] that meet all of these:
   - r lies in the main window and bar r is live;
   - r is not within 5 days of any actual entry of this cell on coin c;
   - bar r-1 meets every non-trigger eligibility rule of the cell: tier at r-1, listing age, live windows, defined indicators. B01I also applies its announcement filter, B05 its funding filters (4) and (5), and R2 TOP20 membership.
   - If no bar qualifies, trade i has no draw in that set (logged).
2. **Enter** at market at O_r, on the same side.
3. **Stop:** the cell's stop formula, using bar r-1 in place of the signal bar. That means ATR14_{r-1} and, for B03 S3, L_{r-1}. For B05, H = max(H_{r-18} .. H_{r-1}).
4. **Exits:** the cell's own exit logic:
   - B01/B01I: SMA5 from the close of r, time O_{r+5}, the funding stop.
   - B03: the target at C_{r-2}, only if it is above E x 1.0005 (the same rule as real trades, section 3.3); time O_{r+24} or O_{r+12}.
   - B05: TP = E - 3D, time O_{r+30}.
   - R2: the M20 ratchet from the close of r, plus a time exit at O_{r+h_i}, where h_i is trade i's actual hold. The netted "n < k" exit cannot be placed at a random time, so the actual hold stands in for it. This keeps the critic's "same coin, same hold, same ratchet".
5. **Costs:** the same costs, funding and funding stop. No caps or cooldowns apply in the control.

**Books (B04, R1):**
- On every actual rebalance date (and, for B04, every offset), draw the cell's N names per side uniformly without replacement from the same eligible set the cell ranked (for B04, after the volatility cut).
- For LS, the long and short draws are disjoint.
- Stops, expiry, carry-over (when the same coin is drawn on the same side consecutively), funding and the funding stop are the same.
- Each set is a full random book path.

**Statistics (main window):**
- p_mean = (1 + number of sets with mean R >= actual mean R) / 1001.
- p_tail = (1 + number of sets with a big-win count >= the actual count) / 1001.
- Tail capture = the actual big-win count / the mean control big-win count.
- **Missing draws:** a trade with no valid draw in a set (no eligible bar, D <= 0, or no exit) is left out of that set's mean R, and the set's big-win count is scaled by n_actual / n_drawn (weights) before p_tail and the tail capture, so missing draws cannot lower the control's count. This is identical to the plain count when every trade has a draw. The share of missing draws is reported per cell.

### 6.4 PASS rule (fixed; every listed check must hold; counted cells only)
1. **Design:** n_eff >= 40, mean R > 0, PF >= 1.2 and **MTM daily t >= sqrt(2 ln 5147) = 4.134** (the code compares against the unrounded value).
2. **Holdout:** n_eff >= 15 and mean R > 0. For B01, B01I, B05 and R1 it is reported as semi-blind (Hyperliquid); for B04 as semi-blind (published sample).
3. **Beats random entries:** p_mean <= 0.05.
4. **Not carried by a few trades:** main-window sum R without the 5 largest trades > 0.
5. **Cost stress:** design mean R > 0 with costs x2 (section 2.7). For B01, B01I and B03, also under the entry-slippage stress.
6. **Leave one coin out:** main-window mean R > 0 after removing the coin identity with the largest sum R.
7. **Hash split (replaces swing universe B):**
   - Coins split by h = (first 8 bytes of sha256(identity as UTF-8), read big-endian) mod 2.
   - Both halves need a main-window mean R > 0.
   - A half with n_eff < 15 is waived, and the waiver is flagged.
8. **Executable:** at least 80% of main-window trades are executable at 175 USDT (section 7). For B04, every offset book must reach it.
9. **Unseen window (B01, B01I, B05, R1):** signals from 2022-01-01 to 2024-04-30 have n_eff >= 20 and mean R > 0. This puts the deciding weight on the fully unseen part of the design window (critic fix).
10. **B03 only:** n_eff >= 15 and mean R > 0 on coins outside the 9 Oct twelve (main window).
11. **B04 only:** each of the 4 offsets has a main-window mean R > 0.
- **Plus the I13 regime cap (section 5).**

### 6.5 WATCH rule (fixed)
A WATCH cell fails PASS but meets all of these:
- (a) Design mean R > 0 and **design MTM t >= 2.0**.
- (b) Holdout mean R > 0.
- (c) Era E mean R > 0, with n_eff >= 10 in era E.
- (d) Big wins (net R >= 3) in at least 3 of the 5 main eras.
- (e) p_tail <= 0.10.

Every other cell is FAIL.

What happens next:
- WATCH and PASS mean an engine or `paper_runner` **shadow** only: paper first, with the owner reviewing 1-2 days.
- R2 feeds the planned swing_s01 shadow.
- Nothing goes live without the owner's OK, a code and engine-reviewer approval.
- The order path is mechanical code; no LLM is in it.

### 6.6 Informational (never a pass route)
- **Walk-forward** (swing §8.8): for each setup x tier x side arm, take the cell with the best design MTM t (ties go to the higher mean). Fold 1 trades 2025. Fold 2 re-picks on 2022-2025 and trades 2026-01-01 to the data end. The report gives the stitched out-of-sample n, mean R and PF.
- **Per-tier, per-regime and per-coin tables.** B04 per offset; B03 inside vs outside the twelve; R2 inside vs outside Appendix B.6.
- **Executable-only results.** For longs, the spot sensitivity.
- **Book control diagnostics (B04, R1).** The random books rarely carry a leg over, so they pay more turnover than the actual book. The report gives the carry-over share of the actual book and of the control, and a cost-free p_mean: fills at the raw open, stop or close, with no fee, slippage or funding, for both. A p_mean <= 0.05 can then be split into ranking skill and lower turnover. This is report-only.
- **Equity curves:** fixed-fraction risk of 0.5% of equity per trade, compounded in exit order from 100. Overlays: the random-control median and its 5-95% band, and BTC buy-and-hold. A second curve uses only executable trades at 175 USDT with the book limits of section 7.

---

## 7. Executability at 175 USDT (PASS check 8)

- **Equity** is fixed at 175 USDT for this check, without compounding. Base risk = 0.5% = 0.875 USDT.
- **Sizing for each trade at entry:**
  - f = D / E and N0 = 0.875 / f (USDT notional).
  - From the frozen snapshot: mn = MIN_NOTIONAL.notional and q = LOT_SIZE.minQty. A symbol absent from the snapshot uses mn = 5 USDT and q = 0 (flagged). Nmin = max(mn, q x E).
  - (1) If N0 >= Nmin, the trade is executable at 0.5% risk.
  - (2) Otherwise, size up to Nmin if Nmin x f <= 1.75 USDT (1.0% risk): executable, flagged "sized up".
  - (3) Otherwise, a long is executable through spot if a Binance spot pair {base}USDT existed in the entry month (`spot_pairs.csv`, from the S3 listing at freeze) and max(N0, 5) x f <= 1.75 USDT. It is flagged "spot route". Its R stays the perp R; the spot costs show in the spot sensitivity.
  - (4) Otherwise, the trade is not executable.
- **Book limits** (applied in entry-time order to the cell's executable positions; a trade that breaches one is not executable and uses no capacity):
  - Total notional of open executable positions <= 525 USDT (3 x equity).
  - R1: total open risk <= 8.75 USDT (5%). When a rebalance's legs exceed it, the legs with the smallest |F| are dropped first.
  - R2: at most 10 open, which is also the strategy rule.
- **Share** = executable trades / all trades in the main window. B04 is judged per offset book.
- **Reported:** the share by tier and by route (perp, sized up, spot).
- **Snapshot:** `/opt/lab/research/events/meta/fapi_exchangeInfo_20261008.json`, sha256 `95ecbd25b54df4320deea994831b0b17e78bd8206008beb58f04188584c28b63`, read 17 Oct.
  - Coin USDT perps: minNotional 5 USDT for 650, 20 for 5 and 50 for 1 (BTCUSDT 50, ETHUSDT 20).
  - multiplierUp/Down: 1.15/0.85 for 506 of them, 1.10/0.90 for 101 and 1.05/0.95 for 21 (BTC, ETH, SOL and XRP among them).
  - The 2026 filter values are applied to 2022-2026, because no history of them exists (a known limit).

---

## 8. Variant count and the multiple-testing bar

| Setup | Timeframe | Tiers | Parameters | Arms | Stops | Counted cells |
|---|---|---|---|---|---|---|
| B01 | 1d | LA, SA | T1, T2 | all, low, high | S1-S3 | 2 x 2 x 3 x 3 = **36** |
| B01I (ex-B02) | 1d | LA, SA | none | idio | S1-S3 | 2 x 3 = **6** |
| B03 | 1h | LA, SA100 | F1 | none | S2, S3 | 2 x 2 = **4** |
| B03 | 4h | LA, SA100 | F1 | none | S1-S3 | 2 x 3 = **6** |
| B04 | 1d, weekly cohorts | MV | L 56/70 x skip 0/7 | LS, LONG | S1-S3 | 2 x 2 x 2 x 3 = **24** |
| B05 | 4h | SA | none | A0, A1, A2 | S1-S3 | 3 x 3 = **9** |
| R1 | daily / weekly rebalance | SA | formation A (1d), B (1w) | LS, LONG | S1-S3 | 2 x 2 x 3 = **12** |
| R2 | 1d | TOP20 | k = 3, 5 | none | S1-S3 | 2 x 3 = **6** |
| **Total** | | | | | | **103** |

- **N0 = 5,044**: the swing study's N, which already includes its 444 cells.
- **N = 5,044 + 103 = 5,147.**
- **Bar: MTM t >= sqrt(2 ln 5147) = 4.134** (written 4.13). A slow book needs a design Sharpe of 2.39 to reach it; WATCH needs 1.15 (section 1.3).
- **The bar can only rise.** A higher later inventory count applies. Every cell added after commit 2 is EXPLORATORY.
- **Not counted, because none can PASS on its own:**
  - The BTC/ETH controls.
  - B05's LA tier.
  - B03's F2 arm, its no-filter row and its post-only entry.
  - B01's SMA100, market-wide split, maker entry and universe A/B cuts.
  - B01I's with-announcement and unlock cuts.
  - The B04 JT replication and the 4 offset paths shown separately.
  - R1's vol-scaled, DV<=1, top-30 and with-announcement rows.
  - R2's sub-trade ensemble, vol-target and outside-set cut.
  - The cost and entry-slippage stresses, the spot sensitivity, the walk-forward, and the per-tier, per-coin and per-regime cuts.
  - Any Hyperliquid descriptive probe.

---

## 9. Deliverables

1. **`out/cells.csv`:** every cell x window (design, holdout, unseen, era E, main). It holds every section 6.2 metric, the control results, the executable share, and the verdict (PASS, WATCH or FAIL) with the checks that failed.
2. **`out/trades.csv`:** every trade, with cell id, coin, symbol, identity, tier, side, signal/entry/exit times, E, X, S0, D, exit type and gross R. It also records fees in R, funding in R, net R, executable flag and route, era, TREND, VOL, DOM, and flags (forced close type, announcement-catalogue coverage, default-funding count, rename).
3. **`out/mtm_daily.csv`:** M_d per cell and window.
4. **Per-setup table:** the best design-MTM-t cell per tier and arm, plus every PASS and WATCH cell. Columns: n, win %, mean R, PF, max DD, MTM t, exit-day t, holdout mean, unseen-window mean, p_mean, top-5-dates share, big wins and their eras, executable share, verdict.
5. **Per-tier, per-regime and per-coin tables;** B04 per offset; the B03 and R2 inside/outside cuts.
6. **Equity curves (PNG)** for the best cell of each setup and every PASS and WATCH cell.
7. **Owner summary,** one page in plain language:
   - What each setup is.
   - Which made or lost money after costs, in which coin tiers and eras.
   - Whether anything passed, and what (if anything) goes to paper.
   - What 0.5% risk per trade on 175 USDT would have done.
   - The caveats.
8. **Locations:** the full outputs stay on the lab VM (`/opt/lab/research/batch2/out/`). The summary and headline tables go to `docs/research/2026-10-17_batch2_results.md`.

---

## 10. Data plan, code and checks

### 10.1 Answer to "what do we need?"
No paid tool or API key is needed. Every input is a free public Binance archive (data.binance.vision) or a file already on the lab. No REST call is planned. If one is needed, it goes through the lab's BinanceGuard (`strategy_lab.get`).

### 10.2 Data sources and fetch stages (lab only; one heavy job at a time, run with `nice`)
**Already on the lab (read only; copied or hashed at freeze):**

| Input | Path | Notes |
|---|---|---|
| Daily panel | `/opt/lab/research/regimes/daily.npz` | keys days, syms, first, O, H, L, C, QV; 872 symbols; 2020-01-01 to 2026-10-14 |
| Funding (master) | `/opt/lab/research/regimes/funding.pkl` | columns symbol, ts, rate; 546 symbols; 2021-12-01 to 2026-10-15 04:00 |
| Funding (2023+) | `/opt/lab/data/funding/um/{SYM}/*.csv` | 481 symbols, 2022-01 to 2026-09; not yet merged |
| Premium 1h | `/opt/lab/research/sl2-perp-premium/data/{SYM}.pkl` | 139 symbols, columns t, p, 2022-01 to 2026-09 |
| Announcements | `/opt/lab/research/r7/delist/events.csv` | 283 rows from 2022-04-04; columns ann_ms, ann_utc, type, name, sym, how, code, title; sha256 `59b0807d67701c55011564d132ba15d6fef8189deaf9e224b3d4dfae828b971b` (read 17 Oct) |
| Seen times | `/opt/lab/paper/state.json`, `/opt/lab/paper/paper.json` | ann_seen_utc per announcement code; extracted to `ann_seen.csv` |
| Exchange filters | `/opt/lab/research/events/meta/fapi_exchangeInfo_20261008.json` | sha256 `95ecbd25...` |
| States | `/opt/lab/research/swing17/data/states.csv` | sha256 `ba0ab44e...` |
| Unlocks (report-only) | `/opt/lab/research/r7/unlocks/events.csv` | |
| 2022 ranking (lists only) | `/opt/lab/research/swing17/data/ranking_2022.csv` | |

**Stage 0 (tiny; run before freeze):**
- Compute the ranks, so that the "ever in the tier" symbol sets below are known. That is QV only, no setup.
- The S3 listing of um 1d klines for every eligible symbol (listing dates) and of spot 1d klines for every base (`spot_pairs.csv`).
- um 1d klines for every symbol ever in rank_all <= 150 from 2022, from its first archive month: warm-up for R2 and the overlap check against `daily.npz`.
- **The 2022 funding fetch (critic fix):** the monthly fundingRate zips from 2021-11 to 2022-12 for every symbol ever in rank_all <= 150 (2022-01 to 2026-10), about 1-2k small files. Also fetched: any later symbol-month up to 2026-09 that is missing from both lab funding sources for those symbols. October 2026 comes from `funding.pkl` (to 2026-10-15 04:00, past the data end).
- **Merge:**
  - Priority order: `funding.pkl`, then `data/funding/um`, then the archive zips.
  - calc_time is rounded to the nearest hour.
  - Overlaps are cross-checked (differences above 1e-8 are logged).
  - Output: `batch2/data/funding/{SYM}.csv`.

**Stage 1 (about 1 GB, about 1-3 h):**
- um 4h klines (12 columns) from 2021-11 for every symbol ever in rank_all <= 150, plus BTC and ETH.
- um 1h klines from 2021-11 for every symbol ever in alt_rank <= 98, plus BTC and ETH.
- 1h premiumIndexKlines for 2021-12 (warm-up), 2026-10 (to the 14th), and every month missing from `sl2-perp-premium` for the B03 symbols.
- **Tooling:**
  - Use `swing_lab.fetch_zip` (sha256 checked against each `.CHECKSUM`, one retry).
  - Generalise the hard-coded "1d" interval.
  - Guard the regex against non-dated keys (the stray `part-00000` zip).
  - Detect microsecond timestamps.

**Stage 2 (inside `run`, after commit 2):** the B05-A2 metrics files.
- For every 4h bar t where setup conditions (1) to (6) hold for a coin in tier SA or LA, fetch the coin's um daily metrics files for every UTC day that overlaps [close_t - 74 h, close_t]. This covers the 72 h look-back plus the 15-minute stamp offset and the 60-minute row search. Positions and cooldowns are ignored here, so the file set does not depend on any trade.
- The rule fixes the file set. Files are checksum-verified, and their manifest goes into the report.
- Estimate: a few thousand files, under 0.2 GB.

**Scheduling:**
- Avoid 00:00-01:00 UTC (the 06:00 IST strategy_lab cron), minute :33 (paper_runner) and the 5-minute tbpaper job.
- Reports stay on the lab. Nothing runs on the laptop (8 GB RAM, live bot).

### 10.3 Frozen input files (written by `freeze`, hashed in `manifest.json`)
- `ranks.csv`.
- `segments.csv`: symbol, segment, identity, first and last live day, excluded flag and reason, listing date, rename link.
- `spot_pairs.csv`, `ann_seen.csv`, `states.csv`.
- The merged funding files.
- The 1d, 4h, 1h and premium bar files, truncated at the data end.
- The sha256 of `daily.npz`, `events.csv` and the exchangeInfo snapshot.

### 10.4 Code
- **New files:** `tools/batch2_lab.py` and `tools/test_batch2_lab.py`.
- **Reuse:** swing_lab's fetch helpers, `parse_klines`, `wilder_atr`, the funding-table logic (generalised to default slots for both sides), `freeze_guard`, `code_sha256` and the control kernel pattern, where they match these rules exactly.
- **Do not reuse** `strategy_lab.simulate`: it has a simple-mean ATR and flat funding.
- **Commands:** `fetch`, `freeze`, `run`, `report`, `causality`. Every output records `code_sha256`.

### 10.5 Checks before the report
1. **Synthetic-bar unit tests:** at least 3 hand-computed trades per setup, plus these cases:
   - A gap through a stop at a daily and at a 4h open.
   - A stop and target (B03) and a stop and TP (B05) touched in the same bar, including on the entry bar.
   - The B03 target resting from O_e, and the no-target case when C_{t-1} <= E x 1.0005.
   - The funding stop triggering, on a 1h-interval coin.
   - A default funding slot charged to a short.
   - The funding settlement boundary at an entry or exit open.
   - A forced close at delisting, at a hole and at a rename.
   - Segment splitting (a reused ticker) and the LUNA cut.
   - Rank zero-fill and ties.
   - The B05 12-bar window that never restarts, and its cooldown.
   - The metrics T+5 alignment (the row at <= t - 15 min).
   - B01's cap and its z tie-break.
   - B01I's announcement window using ann_seen_utc.
   - B04 offsets and carry-over.
   - The R1 risk cap and its smallest-|F| drops.
   - R2's n_t counting same-close signals, plus the fresh-crossing rule.
   - Executability sizing: sized up, spot route and not executable.
2. **Causality:**
   - Pick 20 random cut dates (seed 20261017) and re-run on data truncated at each cut, ranks included.
   - Every signal and every trade with a signal before the cut must be identical: its entry, and any exit before the cut.
   - An injected look-ahead mutation must be caught.
3. **Blind replication:**
   - A second coder implements, from this text alone: B01 (T1, all, S1, both tiers), B01I (S2, SA), R1 (A, LS, S2), B05 (A0, S2) and every PASS and WATCH cell.
   - The trade lists must match exactly: dates, sides, and fills to 1e-9 relative.
4. **Sanity checks:**
   - Segment and live-bar counts; no trade on a non-live bar; D > 0 for every trade; slippage classes as specified.
   - Default-funding counts per year and tier, after the 2022 merge.
   - `daily.npz` against the archive 4h bars (daily H/L/O/C equal the 4h aggregates, 1e-9 relative, from 2022).
   - The archive 1d against `daily.npz` on the 2021-06 to 2021-12 overlap.
   - The `sl2-perp-premium` `p` column against the fetched premium close on one month.

---

## 11. Known limits (stated before results)

- **Bar order is unknown inside a bar.** The stop-first tie rule biases the setups with targets down (B03, B05). No 1m data is used, so every coin gets the same rule.
- **QV is approximate** from 2022 (base volume x 4h close). It drives the ranks and B01's DV arm.
- **Funding gaps:** small-alt funding in 2022 is incomplete until the stage-0 fetch. Default slots are counted and reported.
- **The announcement catalogue** covers Binance delist, monitoring and futures-delist notices only, from 2022-04-04. Hacks, unlocks, the June 2023 SEC suits and Upbit warnings pass the filter.
- **Exchange filters** come from one 2026 snapshot and are applied to 2022-2026.
- **Semi-blind holdouts:** B01, B01I, B05 and R1 (Hyperliquid study); B04 (published sample); B03 (9 Oct test on 12 coins); R2 (the S01 audit coins).
- **No 2020-21 data** for the broad universe (truncated and survivor-biased), so there is one bear-to-bull cycle only.
- **Thin books:** 3 names per side (B04) and 4 per side (R1) are far fewer than academic deciles.
- **Prices are perp-only.** The spot sensitivity changes costs, not prices.
- **The Hyperliquid numbers** are gross upper bounds without stops.
- **The Kiefer & Nowotny PDF** was not readable. B04's skip and hold are lab choices (section 3.4).
- **The bar is strict.** Slow books (B04, R2) cannot realistically PASS. A real but modest edge will most likely show up as WATCH or FAIL.

---

## Appendix A: freeze readings (filled at commit 2, before any setup runs)

Written from the `batch2_lab.py freeze` output on the lab, 2026-10-18 04:39-04:41 UTC (after `fetch` warm-up and `rank`). No setup has been computed on real data.

- `ranks.csv sha256 = 322cca2eca9743206f3fc6bb18d2685b4dfe8913cf36ce0efd829408e23c42df`
- `states.csv sha256 = ba0ab44eabc0301dd716400287bd71f79281138e3c3710330ef2073067c6d34e` (equal; source `/opt/lab/research/swing17/data/states.csv`)
- `manifest.json sha256 = 52990249a8e36e6f1d2de94d8bc827a25a62148aae0e8e124488cdf82a686c04`
- `segments.csv sha256 = 164f42b0213dbf82f385b2ebed64b676ec1c22f2c89d52834b20a8fa6043264c`; `spot_pairs.csv sha256 = 72ab26e06fbf33d040ac9f4b7dbbf607c01e42f1788bc55d1cf7311d9251786c`; `ann_seen.csv sha256 = efac2fd1e661697d4882fb83cdd1776944f262cc935e43d0e2e61626ec306024` (1 code with a seen time; 6 paper.json entries without a code skipped)
- `events.csv sha256 = 59b0807d67701c55011564d132ba15d6fef8189deaf9e224b3d4dfae828b971b` (re-verified, = prereg)
- `fapi_exchangeInfo_20261008.json sha256 = 95ecbd25b54df4320deea994831b0b17e78bd8206008beb58f04188584c28b63` (re-verified, = prereg)
- `daily.npz sha256 = d3ef2fc823fc53cdd328615f70aac39324bf7348302b63e2a9d0743ee21ac495`; its last complete day = `2026-10-14` (846 symbols with a bar; 846 the day before)
- Rename verification (Appendix B.4) = MATIC->POL gap 9 d yes; FTM->S 10 d yes; MKR->SKY 1 d yes; EOS->A 7 d yes; RNDR->RENDER 10 d yes; KLAY->KAIA 43 d yes; TOMO->VIC 484 d no; GAL->G 35 d yes; STPT->AWE 373 d no; BNX#2->FORM 2 d yes; COCOS->COMBO 8 d yes; DAR->D 14 d yes; LIT#1->HEI 13 d yes; FXS->FRAX 9 d yes; RAY->RAYSOL 756 d no; DODO->DODOX 438 d no
- Segment splits found = AERGOUSDT#2 2025-04-16..2026-06-30; AIAUSDT#2 2026-01-20..2026-10-14; BNXUSDT#2 2023-02-22..2025-03-17; CTKUSDT#2 2025-04-30..2026-10-14; CVCUSDT#2 2025-05-16..2026-10-14; CVXUSDT#2 2025-07-23..2026-10-14; ICPUSDT#2 2022-09-27..2026-10-14; LITUSDT#2 2025-12-23..2026-10-14; MAVIAUSDT#2 2025-03-26..2026-10-14; PUMPUSDT#2 2025-07-10..2026-10-14; SLPUSDT#2 2025-07-23..2026-10-14; TLMUSDT#2 2023-03-30..2026-10-14
- Funding coverage after the merge (SA members with real funding / SA members, 2022) = Jan 101/103, Feb 103/105, Mar 104/107, Apr 106/108, May 108/113, Jun 106/112, Jul 106/109, Aug 105/106, Sep 107/108, Oct 112/113, Nov 114/115, Dec 114/115. Merged store: 2,512,555 settlements, 662 symbols, 0 settlements where sources differ by > 1e-8
- Overlap checks = archive 1d vs `daily.npz`: 103,528 values, max rel diff 0; 4h vs `daily.npz` (full days): 2,312,396 values, max rel diff 0; premium sl2 vs fetch (2024-01): 12,648 rows, max abs diff 0
- events.csv catalogue = 283 rows, release times (ann_ms) 2022-04-04 05:21:50 .. 2026-10-09 07:00:14 UTC; the last is the end of coverage for the report-only ann_end flag (J45)
- Tier data coverage (J48) = 4h missing 0 coin-months; 1h missing 0 coin-months; premium missing 10 coin-months (2025-11, 2025-12, 2026-02, 2026-03, 2026-05, 2026-06, 2026-07 for 币安人生USDT; 2026-02, 2026-03 for 我踏马来了USDT; 2026-09 for 龙虾USDT): their B03 signals are void in those months
- Live daily bars in kept coins = 584,199
- Code: `tools/batch2_lab.py sha256 = 3365d632eaecc6191990dde5fb566976e5bfe957a32c62a70a273b8754626b28` (commit 2, constants set; commit 1b `542f1ec` had `cf3543efdb5f07ac4c2212e528f23b4f88acc5a4a183efadb036ea37a0bd795f`, identical apart from the three FROZEN_* constants)
- Readings (I codes) for wording resolved before commit 2 = J1-J48 in the `batch2_lab.py` docstring, printed verbatim in the report; J47 (B03 target) rewritten before commit 1. Rule text unchanged.

## Appendix B: frozen lists

**B.1 Excluded `daily.npz` symbols (underlyingType not COIN in the 2026-10-08 snapshot; 196).**
- **EQUITY:** AAOI ACN ADBE AGPU ALAB AMAT AMC AMD ANET APLD APP ARM ASML ASTS AVGO AXTI BABA BBX BE BITO BMNR BNC BOT BRKB BSP BWET BX CAT CBRS CIEN COHR COST CRDO CRML CRM CRWD CRWV CSCO CVNA CYPH DDOG DELL DIS DJT DKNG DRAM EBAY EWJ EWT EWY EWZ FLEX FLNC FWDI GDX GEV GLW GME GPRO GS GTLB HD HIMS HPE HUT IBM INTC INTW IONQ IREN IWM JPM KLAC KORU KO KSTR LITE LLY LRCX LYTE MARA MDB MP MRK MRNA MRVL MU MUU MVLL NBIS NET NFLX NKE NOK NOW NVDL NVO OKLO ONDS ORCL PANW PATH PAYP PDD PENG PLTR PYPL QCOM QNTX RAM RDDT RIVN RKLB RUM SECZ SHAZ SHOP SKDD SKHY SKUU SMCI SMH SNDK SNOW SNXX SOFI SONY SOXL SOXS SPCX SQQQ STRC STXX TBT TEAM TEM TER TMF TQQQ TSLL TSM TTWO TWST TXN TZA UBER UNH URNM USAR UVXY VRT VST V WDC WEN WMT XBI XLE XOM ZM ZS
- **HK_EQUITY:** BYD CSOPSAMSUNG2L CSOPSKHYNIX2L GIGADEV HK0625 HK0700 HK0992 HK1810 KUAISHOU MEITUAN MINIMAX POPMART TENCENT ZHIPU ZHONGJI
- **KR_EQUITY:** HANMI HYUNDAI KODEX200 LGELECTRONICS NAVER SAMSUNGEM SAMSUNG SKHYNIX
- **CN_EQUITY:** CXMT UNITREE
- **COMMODITY:** BZ CL COPPER NATGAS
- **INDEX:** ALL
- **PREMARKET:** ANTHROPIC MOONSHOT OPENAI OURA
- **FX:** USDBRL

(Each name above carries the suffix USDT.) The onboardDate rule of section 2.2 keeps any earlier crypto segment of a reused ticker.

**B.2 `daily.npz` symbols absent from the snapshot (25; all crypto; kept; defaults mn = 5 USDT, multiplierUp/Down 1.05/0.95).**
1000BTTC AERGO AKRO ANC ANT BDXN BTCST BTS BTT COCOS DODO EOS FRONT GAL HNT KEEP LUNA MATIC MBL NU RNDR SRM SXP TOMO YFII (each name carries the suffix USDT).

**B.3 Multiplier contracts (identity after stripping).**

| Contract | Identity |
|---|---|
| 1000000BOBUSDT | 1000000BOB (kept: BOBUSDT exists) |
| 1000000MOGUSDT | MOG |
| 1000BONKUSDT | BONK |
| 1000BTTCUSDT | BTTC |
| 1000CATUSDT | CAT |
| 1000CHEEMSUSDT | CHEEMS |
| 1000FLOKIUSDT | FLOKI |
| 1000LUNCUSDT | LUNC |
| 1000PEPEUSDT | PEPE |
| 1000RATSUSDT | RATS |
| 1000SATSUSDT | SATS |
| 1000SHIBUSDT | SHIB |
| 1000WHYUSDT | WHY |
| 1000XECUSDT | XEC |
| 1000XUSDT | X |
| 1MBABYDOGEUSDT | BABYDOGE |

**B.4 Rename candidates (old to new; each verified at freeze by the 0-60 day live-bar test of section 2.2).**
MATIC to POL, FTM to S, MKR to SKY, EOS to A, RNDR to RENDER, KLAY to KAIA, TOMO to VIC, GAL to G, STPT to AWE, BNX to FORM, COCOS to COMBO, DAR to D, LIT (segment 1) to HEI, FXS to FRAX, RAY to RAYSOL, DODO to DODOX.

Snapshot dates for orientation (the rule uses live bars, not these dates):

| Pair | Old delivery | New onboard |
|---|---|---|
| FTM to S | 2025-01-06 | 2025-01-16 |
| MKR to SKY | 2025-09-08 | 2025-09-09 |
| KLAY to KAIA | 2024-10-22 | 2024-12-04 |
| STPT to AWE | 2024-05-13 | 2025-05-21 |
| BNX to FORM | 2025-03-17 | 2025-03-19 |
| DAR to D | 2024-12-26 | 2025-01-09 |
| FXS to FRAX | 2026-01-06 | 2026-01-15 |
| RAY to RAYSOL | 2022-11-15 | 2024-12-10 |

Other new onboard dates: POL 2024-09-13, A 2025-05-28, RENDER 2024-07-26, G 2024-08-15, HEI 2025-02-13, COMBO 2023-06-02, DODOX 2023-08-08.

Mergers, not renames: AGIX and OCEAN into FET; KEEP and NU into T.

**B.5 The 9 Oct twelve (B03 check 10):** BTC ETH SOL BNB XRP DOGE 1000PEPE SUI ENA ADA FARTCOIN LINK.

**B.6 Coins already examined for S01 (R2 report cut):**
- **The 14 LARGE-2022 coins:** BTC ETH LUNA MATIC SAND SOL GALA 1000SHIB AVAX MANA NEAR XRP BNB ADA.
- **Plus swing universe A:** DOGE LINK AAVE ICX WAVES ZIL.
- **Swing universe B** (for the B01 report cut): BTC ETH XRP LRC GTC ZEC ICX HBAR SRM CELO ARPA CVC.
