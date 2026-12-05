# Recent-regime test of every tested strategy: pre-registration (18 Oct 2026)

Owner order (Professor V, chat, 18 Oct 2026 ~19:40 IST, verbatim): "I want you to test those strategies which will work in
short term. For the next 2 months till December. If we keep a strategy which profits for 4 years, we won't find anything.
Test all the strategies you have already done for the last 3, last 6 and last 12 months. If they have profit, do a
backtest at out of sample data. Then give me a report".

This file fixes every rule **before any recent-window number is computed by this study**. Two coders who follow it must
get the same tables.

## In plain English

- **Part A (the literal request).** For every strategy variant the lab has ever tested that has (or can cheaply get)
  trade-by-trade results up to 14 Oct 2026, report its net result in the last 3, 6 and 12 months.
- **Part B (the out-of-sample check).** A strategy that made money in the last 3 months cannot be checked on later data:
  there is none yet. The only honest check is to go back in time and ask: **when we picked strategies because they made
  money in the previous 3/6/12 months, did the picks keep making money in the next 2 months** (the owner's horizon)?
  - B1, the latest test: pick on the months up to 14 Aug 2026, then measure 15 Aug to 14 Oct 2026.
  - B2, the rolling test: do the same at the 14th of every month since 2022/2023 and pool the results.
  - Each pick is compared with all strategies and with 1,000 random picks of the same size. If "recent winners" do not
    beat random picks, recent profit is luck and says nothing about November-December.
- **Outcome.** Only a selection rule that passes Part B may send strategies to **paper trading** (owner rule: paper
  first). Nothing goes live from this study.

Owner rules that bind this study: every trade has a stop (variants without one are out); costs and funding as tested;
regimes frozen (the swing study's `states.csv`, sha256 `ba0ab44e...`, unchanged); paper first; no orders, no keys, no
LLM in any order path; no stop or halt rule is touched.

---

## 0. Freeze protocol and what was seen before

1. **This file** is written before `tools/recent_lab.py` exists and before any window statistic of this study.
2. **Build** (section 8): the strategy-lab trade dump, the satellite re-runs and `recent_lab.py load`. They write trade
   tables and a manifest. `load` prints row counts, variant counts, source ends and hashes only. No step before the
   freeze may compute a window sum, mean, t or selection.
3. **Freeze:** the manifest sha256, the per-source counts and source ends go into Appendix A (the only part of this
   file edited after today). `recent_lab.py` holds `FROZEN_MANIFEST_SHA256`; `run` refuses unless it matches the
   manifest on disk.
4. **Run** once: `run`, then `report`. Bug fixes may not change any rule text; each fix is logged in the report with the
   numbers before and after, and everything is re-run.
5. **Anything added later is EXPLORATORY** (a new rule, window, n minimum, filter, source or regime filter). It is
   reported separately and cannot make a rule "work".

**Already seen before this freeze** (by the inventory agents of this workflow and in earlier reports; the writer of this
file computed nothing and read only file headers, cell-id lists and folder listings):
- Swing study, unweighted all-cell means: last 3 m +0.170R (3,495 trades, 102 rules), 6 m +0.063R, 12 m -0.014R.
  S01 era E +0.18R (t 0.8).
- Batch 2, all cells: 3 m -0.008R (24,315 trades), 6 m -0.060R, 12 m -0.062R; R2 holdout +0.018R.
- Round-7 event shorts: last 3 m delist -0.125R, unlocks -0.114R (6 m +0.206R, 12 m +0.339R); combined book 3 m -0.355R,
  12 m +0.074R.
- Tradebot: Special live5 holdout 12 m -0.195R (2,376 trades); Normal V0 12 m +0.005R, 3 m -0.069R; the S1f file
  12 m +0.27R (476), 3 m +0.57R (104), which conflicts with the 11 Oct note.
- HTF S/R: 12 m -0.21R, 3 m -0.23R. rs1m holdout Apr-Sep 2026: 1m 26/512, 3m 5/512, 15m 0/512 variants positive.
- sl-xs-reversal best variant: 3 m -0.129R (706 trades), 12 m +0.054R.
- Strategy lab: the daily report's last-30-day numbers for its top 10 and 4 watch variants (e.g. tsmom n=30 1d trail
  -7.1R on 13 trades); weekly factor books about 0%/week over 12 m.
- Forward paper: lab paper tracker (27 trades since 10 Oct), Tradebot paper (47 since 11 Oct), engine shadow/live journal.

None of these is a selection-then-forward result. The rules below were not tuned on them, but they are not blind, and
the reader should know it.

---

## 1. Strategy set

### 1.1 Gating pool (enters Part A, Part B and the success test)

Unit: net R per trade (1R = loss at the stop). Every row below has a stop on every trade.

| Code | Source (lab VM unless noted) | Variants | Data | Source end SE | Costs as tested | Flags |
|---|---|---|---|---|---|---|
| SL | strategy lab, fixed 12 perps: 11 families x 15m/1h/4h/1d (5m/15m for orb, vwap) x 4 exits | 336 | `/opt/lab/strategy_lab` via the trade dump (8.1) | 2026-10-14 | 0.16% round trip + flat 0.03%/day funding | coin list picked 9 Oct 2026 (hindsight); 108 variants on 5m/15m have data only from 2025-09-01 |
| SL | strategy lab, top-30 PIT book: 8 families x 4h/1d x long+short/long x 5 exits | 280 | same | 2026-10-14 | same | includes the tsmom1d pilot rule |
| SW | swing study cells: 111 rules (setup x param x stop N/P/A x side) x universe A/B x slice ALL/LARGE/MID/LOW | 888 | `research/swing17/out/trades.csv`, `sim == main` only | 2026-10-14 | fee 0.05%/side, class slippage, real funding | weight w (S01 sub-trades 1/9); ALL overlaps its class slices; universe A hand-picked |
| B2 | batch-2 cells with trades (103 counted + report-only, incl. BTC/ETH controls) | 231 | `research/batch2/out/trades.csv` + `mtm_daily.csv` | 2026-10-14 | real fees, slippage, funding, funding stop 0.5R | weight w (B04 1/4); book legs exit at rebalances |
| SAT | strategy-lab satellites, re-run (8.2): sl-xs-reversal 60, sl-pairs 48, sl-seasonality 44, sl-btc-lead 36, sl2-maker 30, sl2-perp-premium 48, sl2-cb-premium 48 | up to 314 | re-run copies in `research/recent/sat/` | 2026-10-14 | as strategy lab | a satellite enters only if it passes the reproduction gate of 8.2; pairs use spread (sd) stops |
| FRR | 8 Oct futures-RR desk: 50 setups on 6 perps (incl. the trend4h replica) | 50 | worktree `data/claude_scratch/research/futures-rr/trades_grid.pkl`, copied to the lab | panel end (about 2026-10-07) | fees + funding | 6 majors chosen 8 Oct |
| R7D | round-7 delist / monitoring-tag / perp-delist shorts, all specs | 48 | `research/r7/delist/trades_all.csv`; R = `R_net` (real funding) from `trades_funded.csv` where the trade has it, else `R_study` (flat funding), flagged | 2026-10-10 (catalogue end) | 0.16% + funding | rare events |
| TB | owner's Tradebot replications with a full 2022-2026 series: Special base (`tb-special/trades_resolved.csv`) + tb-v2 variants with an exact TRAIN/HOLDOUT name match (8.3) | up to 10 | `research/tb-special`, `research/tb-v2` | 2026-10-09 | fees + slippage; funding only in some runs (flagged) | R definition checked from code (S1f conflict) |
| HTF | rs_htf S/R break-and-retest, 1h/4h levels, 1m execution | 288 | `research/rs1m/verify/audit-htf/trades_all.npz` | 2026-09-30 | maker/taker fees, no funding (max hold 60 h) | data starts 2024-10 |

Expected size: about 2,130 variants without the satellites, up to about 2,450 with them. The exact count is frozen in
Appendix A.

"Near-current" sources (FRR, R7D, TB, HTF) end before 14 Oct. Re-running them is not cheap (event catalogues, 1m or
1h refetch for hundreds of perps). They stay in the pool with their own source end: their literal windows end at SE and
the last forward windows are cut at SE (section 4.4). A core-only run (SL, SW, B2, SAT) is reported as a robustness check.

### 1.2 Report-only (Part A tables and walk-forward diagnostics; never in the success test; never a candidate)

| Code | Source | Variants | Why report-only |
|---|---|---|---|
| UNL | r7 token-unlock shorts (`research/r7/unlocks/trades_all.csv`, `R_study`) | 60 | look-ahead: only 3 of 133 events were provably known before entry (DefiLlama schedule revisions) |
| BK | round-6 weekly books with stops: factor 28 x 4 stops, TSMOM portfolio 12 x 4, crowd 8 x 4 (`research/regimes/series.pkl`, kind week, stop != None) | 192 | unit is % per week, not R; ends 2026-09-29; 2.5xATR stops are nominal (median 22% wide) |

### 1.3 Forward evidence only (quoted in the report, no window tests: one month or less of data)

Engine journal (`data/journal_live.db` on the laptop, read-only): shadow catalyst, catalyst_runner, funding_fade,
breakout1h, tsmom1d; live breakout1h, momentum1d, trend4h, catalyst_live. Lab paper tracker (`/opt/lab/paper`), Tradebot
paper (`/opt/lab/tbpaper`), strategy-lab watch list. Laptop delist shadow replay (rule designed on the same 12 months).

### 1.4 Out, with reasons

| Source | Variants | Reason |
|---|---|---|
| rs_retest_lab 1m/3m/15m S/R | 1,536 | no stored trades; a re-run with a dump is 1-3 h each (heavy); their last 6 months (Apr-Sep 2026) are already known: 31 of 1,536 positive, none with n >= 60 |
| xs4 books without stops (28 factor + 12 TSMOM from rounds 4-5, 8 crowd references) | 48 | no stop (owner rule); their stopped versions are in BK |
| xs4 funding-timing variants | 16 | trades kept in memory only; timing idea negative |
| sl3-cme-gap | 48 | the mechanism is gone: CME crypto futures trade 24/7 since 29 May 2026 (no gaps) |
| sl2-oos-near-misses, sl-tsmom-oos | 10 rules + slices | re-tests of strategy-lab variants on other periods or ranks (duplicates) |
| sl2-delist-events, sl3-token-unlocks, sl3-upbit-listing, sl3-binance-spot-listing | about 210 | best variant only; superseded by round 7 |
| r7 Upbit fade, r7 spot-listing fade | 48 + 32 | only the selected or reference variants have trades after 2024; under 15 events per 3 months |
| 8 Oct EVT desk (listing/delist events) | 199 | not every variant has a stop; returns in %; data start 2025-07 (no 12 m trailing window) |
| 8-9 Oct intraday and volatility desks | 955 | selected variants only; 1m caches archived (no access); already about the last 12 months, all negative |
| Funding carry / basis | grid | hedged positions without a price stop; on the skip list |
| Engine backtests (engine/backtest.py: trend4h, breakout1h, momentum1d) | 3 | `alts`/`all` universes use today's liquidity (hindsight); trend4h is in FRR, tsmom1d is close to SL top30 tsmom n=30 1d |
| Signal/copy audits, Hyperliquid study | 17 sources | not our strategies / descriptive, no stops or costs |

---

## 2. One trade table

`recent_lab.py load` writes one table, `data/trades.parquet`:

`variant_id` (prefixed by the source code, e.g. `SL:top30|tsmom|n=30|1d|both|stop2.0atr|trail|max120`), `source`,
`family` (source + family or setup name), `group` (signal group: the variant id without its exit/stop part; used only for
the candidate short-list), `entry_ts`, `exit_ts` (ms UTC), `R` (net), `w` (weight, 1 unless the source has one),
`side` (+1/-1), `symbol`, `forced` (closed by a mark at the source end), `stop_ok` (a stop exists on the trade),
`unit` (`R` or `pct_week`).

Rules:
- **Times are UTC.** Day k is a UTC calendar day. "Exit by day X" means `exit_ts < X+1 00:00:00`.
- **Common data end DE = 2026-10-14.** No trade with `exit_ts` after DE is used, except as a forced mark (below).
  Per source, SE <= DE is the last day on which the source can generate entries (Appendix A).
- **Weights.** Per variant: n_eff = sum w; mean = sum wR / sum w; sum = sum wR; PF = sum of positive wR / |sum of
  negative wR| (99 if no loss); win % = w-weighted share of R > 0.
- **Open trades at SE.** SW and B2 already close them at the SE close (`exit_type` forced / data_end). The SL dump does
  the same at the DE close (8.1). These rows get `forced = True`. Sources that drop open trades (FRR, R7D, TB, HTF, SAT)
  are flagged; the report counts how many forward entries per D have no exit by SE.
- **Stops.** `load` checks a stop on every row (SL by construction; SW `S0`/`D`; B2 `S0` and `D > 0`; R7D `stop_px`;
  TB the margin-floor stop; HTF `stop_pct > 0`; FRR and SAT their stop fields). A variant with any row without a stop is
  removed and listed.
- **Daily MTM** (`data/mtm.parquet`: variant, day, M in R): B2 from `mtm_daily.csv` (window `main`); SL from the dump.
  Other sources have no daily marks.

---

## 3. Part A: the literal windows

For each variant and each window ending at its SE (DE for SL, SW, B2, SAT):

| Window | Days (inclusive, for SE = DE) |
|---|---|
| 3 m | 2026-07-15 .. 2026-10-14 |
| 6 m | 2026-04-15 .. 2026-10-14 |
| 12 m | 2025-10-15 .. 2026-10-14 |
| era E | 2025-10-10 .. SE (context) |

"N months before X" is the same day of the month N months earlier; the window is (X - N months, X].

- Trades are assigned by **exit time**; forced rows are excluded from these realised numbers and shown in a separate
  column "open P&L at SE (marked)".
- Columns: n, n_eff, sum R, mean R, PF, win %, daily t, t_basis, open P&L at SE.
- **Daily t:** x_k = sum of wR exiting on day k for **every calendar day** in the window (zero on days without exits);
  t = mean(x) / sd(x, ddof 1) x sqrt(days); 0 if sd = 0. (The strategy lab's own t uses active days only; this one does
  not.) Where daily MTM exists (SL, B2), t uses x_k = M_k instead and t_basis = `mtm`; otherwise `realised`.
- Weekly books (BK): the same, with weekly returns in % (13/26/52 weeks to 2026-09-29), t over weeks.

---

## 4. Part B: out-of-sample

### 4.1 Decision dates and windows
- **Decision dates D:** the 14th of each month, end of day, so that the last one is the latest test.
  - W = 3 m: 2022-04-14 .. 2026-08-14 (53 dates).
  - W = 6 m: 2022-07-14 .. 2026-08-14 (50 dates).
  - W = 12 m: 2023-01-14 .. 2026-08-14 (44 dates).
- **Trailing (selection) window:** trades with exit in (D - W, D], forced rows excluded. Nothing that exits after D is
  ever read when selecting at D.
- **Forward window F(D):** the next 2 months, (D, D + 2 months], e.g. 2026-08-15 .. 2026-10-14 for D = 2026-08-14.

### 4.2 Eligible pool E(D, W)
A variant is eligible at (D, W) when both hold:
- its source data start is on or before the first day of the trailing window (starts in Appendix A: SL fixed 1h/4h/1d
  2022-01-01, SL 5m/15m 2025-09-01, SL top30 2022-03-01, SW and B2 2022-01-01, HTF 2024-10-01, R7D, TB, FRR, SAT as
  recorded); and
- trailing n_eff >= n_min(W): **15 for 3 m, 25 for 6 m, 40 for 12 m.**

A date D with fewer than 20 eligible variants is skipped for that W (and listed).

### 4.3 Selection rules (frozen)
- **P_W "profitable":** v in E(D, W) with trailing sum R > 0.
- **T_W "top decile":** the top ceil(10% x |E(D, W)|) of E(D, W) by trailing daily t (calendar-day, realised by exit day,
  as in section 3 but always realised); ties by trailing sum R, then by variant_id. No sign condition.

Two rules x three windows = **6 rule-window combinations.** Nothing else is a primary rule.

### 4.4 Forward result of a selected variant
- **Fresh start:** only trades **entered** in F(D) count (`entry_ts` > D and <= the end of F(D)), each with its full net R
  at its own exit (which may fall after F(D), never after DE; forced marks at SE allowed). Positions already open at D
  never count: their pre-D gains would fake persistence.
- For a near-current source, F(D) is cut at its SE (only the last one or two D are affected; listed).
- f_v(D) = forward mean R (w-weighted); s_v(D) = forward sum R; m_v(D) = forward n_eff. A variant with m_v(D) = 0 has no
  f_v(D) and is left out of every mean below (rule and benchmarks alike); the count is reported.

### 4.5 Statistics
- **Rule at D:** S(D) = mean of f_v(D) over selected variants (each variant weighs the same).
- **Rule pooled:** S = mean of S(D) over the D with at least one selected variant with forward trades (each D weighs the
  same).
- Also reported: the trade-pooled forward mean (sum of all forward wR / sum of all forward w), the mean forward sum R per
  variant (profit at 1R per trade), the selection size per D, and the family mix of the selection.
- **Hit rate:** share of selected (D, v) with s_v(D) > 0, among those with forward trades.

### 4.6 Benchmarks
1. **All eligible, equal weight:** S_E = mean over D of [mean of f_v(D) over E(D, W)].
2. **All variants, equal weight:** S_all, the same over every variant with forward trades in F(D) (no eligibility filter).

S_E, S_all and every random draw use the same dates as S (a draw's date with no forward trades is skipped for that draw).
3. **Random selections:** 1,000 draws. In each draw, at every D, pick k_D variants uniformly without replacement from
   E(D, W), where k_D is the rule's selection size at D. Compute S exactly as for the rule. Report the 95th percentile
   q95, the median, and p = (1 + number of draws with S_b >= S) / 1,001. Seeds: numpy `default_rng(20261018 + 10 r + W)`,
   r = 0 for P, 1 for T, W in months.
4. **Hit-rate benchmark:** the unconditional hit rate in E(D, W), and the random draws' hit rates (same draws).
5. **Family-stratified random (diagnostic):** draws that keep the selection's family counts at each D. It shows whether a
   rule picks the right variants within families or only the right families. Not gating.

### 4.7 B1, the latest test (D* = 2026-08-14)
For each of the 6 combinations: k selected, S(D*), S_E(D*), S_all(D*), the 1,000 random draws at D* alone (percentile of
S(D*)), hit rate, trade-pooled mean, sum R, and the list of selected variants with trailing and forward numbers (all if
k <= 50, else the top 50 by trailing t plus the family counts). For SL and B2 members the forward 2-month MTM sum (which
includes positions open at D*) is shown beside the fresh-start number, flagged.

### 4.8 Robustness rows (reported, not gating unless named in section 6)
- non-overlapping D only (every second D counting back from 2026-08-14: 27 / 25 / 22 dates);
- the 44 common dates 2023-01-14 .. 2026-08-14 for all three windows;
- core sources only (SL, SW, B2, SAT);
- era E dates only (D from 2025-10-14: 11 dates) and the TREND state at D (states.csv): S(D) - S_E(D) by group.

---

## 5. Per-strategy out-of-sample record ("if they have profit, test out of sample")

For every variant and window W:
- **Recent winner (W):** at its SE, trailing n_eff >= n_min(W) and trailing sum R > 0 (Part A).
- **Passes its out-of-sample check (W)** when all hold:
  1. at D* it was also selected by P_W, and its F(D*) has m_v >= 5 and f_v(D*) > 0;
  2. persistence: it was selected by P_W at >= 6 of the rolling dates, and over those dates its mean f_v(D) is > 0 and
     above the mean of S_E(D) on the same dates.
- **Survivor (W)** = recent winner and passes. Shown per variant: trailing numbers, F(D*) numbers, the persistence record
  (dates selected, share with s_v > 0, mean f_v, mean excess).
- **Cross-universe check (SL fixed-12 survivors only):** the same family, parameters, timeframe and exit in the top-30 book
  (exits 1ATR/1.5R, 2ATR/1.5R, 2ATR/3R exist in both), same windows. Reported.
- **Luck check:** within each D, shuffle the forward tuple (f_v, s_v, m_v) across E(D, W) (1,000 permutations, seed
  20261118 + W) and
  recount survivors. Report the observed count against the null mean and 95th percentile. With about 2,000 variants,
  some survivors are expected by chance alone.

---

## 6. Success criterion (frozen)

A rule-window combination **works** only if all three hold:
1. **Beats everything:** S > S_E and S > S_all (rolling, section 4.5).
2. **Beats chance:** S > q95 of its 1,000 random selections (rolling).
3. **Works now:** S(D*) > 0 in the latest test (15 Aug .. 14 Oct 2026).

Labels:
- **Robust** if it works and also p <= 0.05 / 6 = 0.0083 (Bonferroni over the 6 combinations), S - S_E > 0 on the
  non-overlapping dates, and S - S_E > 0 on the era E dates.
- **Weak** if it works but is not robust.
- **Does not work** otherwise.

What follows:
- **A rule works (robust or weak):** apply it at D = DE (14 Oct 2026) with its window (clarified 18 Oct before `run`,
  review F7: for a near-current source, SE before DE, the window ends at its own SE, (SE - W, SE], as in Part A, because
  the source has no trades after SE). From today's selection build a
  short-list of at most 10 variants: highest trailing t first; at most 2 per signal group; gating-pool sources only;
  executable at the account's size (B2 `executable` flag; for the others the builder checks that median stop distance and
  1% risk give a notional at or above the exchange minimum). The short-list goes to **paper only** (lab paper tracker or
  engine shadow, owner's choice) from the day it is set up until 14 Dec 2026 (the owner's horizon), with a review after
  2 weeks. The report states the expected
  edge as S - S_E per trade (not the trailing numbers). Live needs the owner's OK + code + engine-reviewer; halt and cap
  rules unchanged.
- **No rule works, but survivors exceed the luck check's 95th percentile:** survivors may go to paper as EXPLORATORY,
  owner decides.
- **No rule works and survivors are within luck:** no candidate. The report says plainly that, in our data, recent profit
  has not predicted the next 2 months, and lists today's recent winners as information only.

---

## 7. Report (per family, per strategy, regime context)

- **Answer first:** for each of the 6 combinations: works / weak / does not work, S, S_E, q95, p, latest S(D*).
- **Per family** (source + family/setup): variants, share of recent winners in 3/6/12 m, median mean R, best 3 variants
  (n >= n_min), within-family walk-forward of P_W and T_W against the family's own eligible pool and random draws
  (descriptive).
- **Per strategy:** the Part A table for every variant (csv), survivors (section 5), the latest-test selections, and the
  short-list if any.
- **Regime context** (frozen `states.csv`, sha256 `ba0ab44e...`, to 2026-10-14; regimes are context, never a new filter
  here): share of days per TREND x VOL state in each Part A window, the state on 14 Oct, era E results for each survivor
  and short-listed variant, and for these their mean R by TREND state within 12 m (n_eff >= 10 per state).
- **Forward evidence** (1.3) and the report-only tables (1.2) in their own sections.
- Outputs on the lab in `/opt/lab/research/recent/out/` (literal.csv, wf_rules.csv, wf_byD.csv, latest_selected.csv,
  survivors.csv, family.csv, books.csv, regime.csv, candidates.csv, results.json, report.md); results doc
  `docs/research/2026-10-18_recent_regime_results.md`.

---

## 8. Build plan (lazy: reuse trade files, re-run only what is needed)

One new script, `tools/recent_lab.py` (+ `tools/test_recent_lab.py`, synthetic only), copied to
`/opt/lab/research/recent/` on the lab. Lab rules: one heavy job at a time, `nice`, never write into another study's
folder, never write `strategy_lab/state.json` or `report.json`, avoid 06:00-06:15 IST (strategy-lab cron) and minute :33
(paper cron), `PYTHONDONTWRITEBYTECODE=1` when importing another study's code.

### 8.1 `recent_lab.py sldump` (lab, about 6-8 min CPU, the only heavy step)
- Imports the **lab copy** of `strategy_lab.py` and `strategy_probe.py` from `/opt/lab/strategy_lab` (read-only).
- Rebuilds the variant list from `FAM`, `BROAD`, `EXITS`, `EXITS_BROAD` exactly as `run()` does and asserts it equals
  `state.json["tested"]` (616 ids).
- For each id: `strategy_probe.parse`, then the probe's signal and universe masking (as in `strategy_probe.trades`) with
  **two separate caches** (fixed-12 and top-30; the probe's cache key has no book prefix) and one `L.universe()` call.
  The simulation is a local copy of `L.simulate` that is identical except that trades still open at the snapshot end are
  returned (R = NaN, with their entry) instead of dropped, so they can be marked below.
- Writes per trade: variant, sym, entry_ts, exact exit_ts (bar open of the exit bar from the cached bars plus one bar
  length; the probe's `exit_t` is approximate across gaps), R, side, cost_r, entry price e and stop distance d
  (d = e x COST / cost_r).
- **Open trades at DE:** a trade whose exit is after 2026-10-14 (or still open) is valued at the last close at or before
  2026-10-14 23:59 UTC: R = side x (C - e) / d - cost_r - funding to that day; `forced = True`.
- **Daily MTM** per variant: for each day close between entry and exit, mark = side x (C_day - e) / d; daily M = change of
  mark, the exit day books R minus the last mark (so the marks sum to R exactly). Day closes come from the same book's 1d
  bars.
- **Verification gate (must pass before `load`):** run on the same data snapshot as the latest `report.json` (that is,
  before the next 06:00 IST cron, or after 06:15 IST against that day's report) and recompute `stats()` with the report's
  30-day cut for the report's top10, best_per_family and the 4 watch variants, using closed trades only. n, mean, PF and
  t must match exactly. Then every trade exiting after DE (or open) gets the forced mark above. This equals truncating the
  data at DE: the simulation is causal, so trades exiting by DE do not depend on later bars.

### 8.2 Satellite re-runs (lab, sequential, a few minutes each; total budget 90 min wall)
For each of sl-xs-reversal, sl-pairs, sl-seasonality, sl-btc-lead, sl2-maker, sl2-perp-premium, sl2-cb-premium: copy the
folder's script and grid to `research/recent/sat/<name>/`, add a per-variant trade dump (variant, sym, entry, exit, R,
side), and **reproduce its `results.json` per-variant n and mean R on its original data end** (to 1e-6). Only a satellite
that reproduces and has a stop on every trade is re-run on current strategy-lab data with exits by DE. cb-premium needs a
Coinbase 1h refresh (its `download_cb.py`); perp-premium may take the premium index from `research/batch2/data`. A
satellite that does not reproduce within the budget is listed as out (not reproduced). This is decided before the freeze.

### 8.3 Reading the existing files (inside `load`)
- SW: `swing17/out/trades.csv`, `sim == main`; variant = `uni|slice|rule` (the study's cell; slices from uniA/uniB and
  cls); R, w, t_entry/t_exit (unix s), exit_type forced.
- B2: `batch2/out/trades.csv` with usecols (cell, setup, counted, symbol, side, t_entry, t_exit, R, w, exit_type,
  forced, executable); `mtm_daily.csv` rows with window `main`.
- FRR: copy `trades_grid.pkl` and the panel end time from the worktree scratch to `research/recent/data/frr/` (t in hours
  from 2020-01-01).
- R7D: `trades_all.csv` joined to `trades_funded.csv` on (spec, perp, entry_ms); R = R_net if present, else R_study.
- TB: Special base = `tb-special/trades_resolved.csv` (decode the entry_t unit against 1h bar times). tb-v2 variant X is
  in only with an exact pair: `normal-holdout/out/trades_X_HOLDOUT.csv` with `normal-n1/out/trades_X.csv`,
  `normal-n2/out/trades_X.csv` or `normal/out/trades_X_TRAIN.csv`; and `special-holdout/out/X_train_trades.csv` with
  `X_trades.csv`. Expected pairs: V0_current, N1a_fresh1, N1d_fresh1_brk20, N1f_keep_full, C2_wf_restrict, K1_C2+D+E,
  K2_C2+D, ft1, ft2. A pair is kept only if the two files have the same R definition (net R per planned risk, checked in
  the runner code, not from results), no duplicate trades and no seam gap over 30 days. `tb-normal/out/trades_V0.csv` is
  superseded by tb-v2 V0_current.
- HTF: `trades_all.npz` (A, cols, vids); entry = fill ms.
- UNL: `r7/unlocks/trades_all.csv`. BK: `regimes/series.pkl`, kind week, stop != None.
- Then writes `trades.parquet`, `mtm.parquet`, `books.parquet` and `manifest.json` (files and sha256, rows, variants,
  SE, data start, removed rows and why, stop check). Prints counts and hashes only. About 3-5 min, RAM under 4 GB.

### 8.4 Order on the lab

| Step | What | Where | Time |
|---|---|---|---|
| 1 | write `recent_lab.py` + tests; selftest | worktree, then lab | light |
| 2 | `sldump` + verification gate | lab | 6-8 min CPU |
| 3 | satellite re-runs (8.2), one at a time | lab | up to 90 min wall, minutes CPU each |
| 4 | copy FRR trades to the lab | laptop to lab (scp, 5 MB) | seconds |
| 5 | `load` | lab | 3-5 min |
| 6 | freeze: Appendix A + `FROZEN_MANIFEST_SHA256` | worktree | light |
| 7 | `run` (Part A, walk-forward, 6 x 1,000 random draws, latest test, survivors + 6 x 1,000 permutations) + `report` | lab | about 5 min |
| 8 | verification (section 9) | lab | about 15 min |

### 8.5 Self-tests (synthetic trades only)
Window edges (an exit at D 23:59:59 counts at D, at D+1 00:00 does not); exit-time assignment; fresh-start forward (a
trade entered on D is not forward, one entered on D+1 is); forced rows excluded from selection; weights; n_min and the
coverage rule; T ties; random draws reproducible from the seeds; S, S_E and S_all on a hand-computed 3-date example;
survivor rule and permutation count on a tiny example.

---

## 9. Verification

1. **Blind replica:** a second coder, from this text and `trades.parquet` only, recomputes S(D), S_E(D) and the selections
   for 3 dates (one per window) and the latest test for all 6 combinations. They must match to 1e-9.
2. **Look-ahead mutation:** flip the sign of R for every trade exiting after D; the selection at D must not change, for
   every D. Flip the sign of R for every trade entered on or before D; f_v(D) must not change.
3. **Null check:** with f_v(D) shuffled within E(D, W), every rule's p should be uniform-ish (report one run).
4. **SL dump gate** (8.1) and satellite reproduction (8.2) logged in the report.

---

## 10. Risks and limits

- **Luck at scale.** About 2,000-2,450 variants; hundreds will look profitable over any 3 months by chance. Only the random
  benchmark and the luck check separate skill from luck; the per-variant tables alone prove nothing.
- **Short, overlapping forward windows.** 2 months is noisy. Rolling dates overlap by a month (about 22-27 independent
  dates); the non-overlapping rows are the honest count.
- **Correlated variants and family weight.** Exit and stop variants of one signal move together; SW and SL are about 70%
  of the pool. The random draws share that composition; the stratified draws and per-family tables show where any effect
  comes from.
- **Mixed cost models.** SL and SAT charge flat funding; SW, B2, FRR, R7D real funding; HTF none; TB partly. R is not
  perfectly comparable across sources, and cheaply modelled sources may look better.
- **Near-current sources** end 30 Sep - 10 Oct; their last forward windows are short by up to 14 days. The core-only row
  checks this.
- **Hindsight universes.** SL fixed-12 (picked 9 Oct 2026), SW universe A (hand-picked), FRR 6 majors. They inflate full
  history more than recent persistence, but they are flagged.
- **Open trades.** SW, B2 and SL mark open trades at the source end; FRR, R7D, TB, HTF and SAT drop them, which slightly
  favours fast-exit variants in the last forward windows.
- **One regime instance.** The latest test is one 2-month episode. A rule can work on average and still fail in
  Nov-Dec 2026; the real test is the paper period itself (15 Oct .. 14 Dec), which is also the owner's horizon.
- **Already-seen numbers** (section 0): the study is not blind to recent family averages.
- **Execution at our size.** Sub-trades of S01-type books and some event shorts fall below exchange minimums at a
  175-280 USDT account; the short-list checks this.
- **Lab snapshot.** The SL dump must match the strategy-lab report of the same data day; a cron run in between breaks the
  gate (re-run after 06:15 IST).
- **TB file matching and the S1f R definition** may remove some TB variants; decided from code before the freeze.

---

## Appendix A. Frozen manifest (filled at the freeze, before `run`)

Filled 18 Oct 2026 (~17:45 UTC). No window, selection or forward statistic of this study had been computed: the build
printed only counts, date ranges and hashes; the reproduction gates compared full-history numbers that the source files
already held.

- manifest.json sha256: `216eb457873df6995ea41831875af3364190788966348bae11640b0d72b631b9`
  (lab `/opt/lab/research/recent/data/manifest.json`). Files: trades.parquet `56098e1b5205d20cf0ea5738584631f3dfb6a17ac2e29e05bbba3eb86ee788a5`,
  mtm.parquet `c65b96e9a2cc82d8537dc48db4c47cb5791bf69305cfd60ddd4b46cdbfddb513`, books.parquet
  `9e99dbfda65adbfd42a32f9f2c6f5c9df00f82ea2d331aacd7c8251ee8e71159`, variants.parquet
  `953daceac25b402a96d3fa4dc0dfdec488cd2474437da24d6b71e784a6d9bea3`. Frozen states.csv (swing study) sha256
  `ba0ab44eabc0301dd716400287bd71f79281138e3c3710330ef2073067c6d34e`.
- per source (removed variants: none; every row of every source has a stop; no row exits after DE):

| Source | Variants | Rows | Forced rows | Data start | SE | Entries | Exits |
|---|---|---|---|---|---|---|---|
| SL | 616 | 3,604,998 | 2,886 (marked at the 14 Oct close) | 2022-01-01 (fixed 1h/4h/1d), 2025-09-01 (fixed 5m/15m), 2022-03-01 (top-30) | 2026-10-14 | 2022-01-09 .. 2026-10-14 | 2022-01-09 .. 2026-10-14 |
| SW | 819 | 171,554 | 654 (260 trades x their cells) | 2022-01-01 | 2026-10-14 | 2022-01-02 .. 2026-10-13 | 2022-01-02 .. 2026-10-14 |
| B2 | 231 | 431,634 | 850 (data_end) | 2022-01-01 | 2026-10-14 | 2022-01-02 .. 2026-10-14 | 2022-01-02 .. 2026-10-14 |
| SAT | 314 | 1,853,131 | 0 (open trades dropped) | 2022-03-01; seasonality 2022-01-01; maker and btc-lead 15m 2025-09-01 | 2026-10-14 | 2022-01-09 .. 2026-10-14 | 2022-01-09 .. 2026-10-14 |
| FRR | 50 | 35,980 | 52 (panel end) | 2020-01-01 | 2026-10-06 | 2020-03-05 .. 2026-10-05 | 2020-03-07 .. 2026-10-06 |
| R7D | 48 | 5,954 (5,142 R_net real funding, 812 R_study flagged) | 0 | 2022-04-04 (catalogue start) | 2026-10-10 | 2022-04-04 .. 2026-10-10 | 2022-04-05 .. 2026-10-13 |
| TB | 10 | 52,903 | 37 (holdout end_of_data = SE marks; TRAIN end_of_data = seam marks, out of every window) | 2022-01-01 | 2026-10-09 | 2022-01-04 .. 2026-10-10 | 2022-01-04 .. 2026-10-10 |
| HTF | 288 | 98,816 | 0 | 2024-10-01 | 2026-09-30 | 2024-10-02 .. 2026-09-30 | 2024-10-02 .. 2026-09-30 |
| **Gating pool** | **2,376** | 6,254,970 | | | | | |
| UNL (report-only) | 60 | 6,696 | 0 | 2022-01-01 | 2026-10-09 | 2022-02-15 .. 2026-10-09 | 2022-02-15 .. 2026-10-14 |
| BK (report-only, books.parquet) | 192 (factor 112, trend 48, crowd 32) | 45,384 weeks | - | 2022-03 | 2026-09-29 | - | 2022-03-15 .. 2026-09-29 |

  Counts versus section 1.1: SW has 819 of its 888 cells, because 69 cells never traded (they cannot be eligible); the
  gating pool is 2,376 variants. Rows left out or changed, and why (readings K5-K8 in `recent_lab.py`): SL drops 111
  trades still open at the last bar of a coin whose data ends before DE (strategy_lab drops them too); SW's data runs to
  the 15 Oct close, so its 53 real exits on 15 Oct and its 207 forced marks at the 15 Oct close are re-marked at the
  14 Oct close of the study's own bars with its own mark rule; SW's 66 and B2's 537 (delist 302, hole 170, rename 65)
  closes at a dead coin's last bar are real exits, not forced.
- satellites reproduced / not reproduced: all 7 reproduced, none left out. Every grid variant's hist, last30d and
  quarters_up equal its results file exactly, with strategy-lab bars cut at a candidate original data end X (K15):
  sl-xs-reversal (60 variants) X = its run time 10 Oct 13:45 UTC; sl-btc-lead (36) 13:44; sl2-maker (30) 15:35;
  sl2-perp-premium (48) 15:37; sl-pairs (48), sl-seasonality (44) and sl2-cb-premium (48) at 10 Oct 12:58 (the end of the
  strategy-lab run that refreshed the data before the satellites ran; at their own run time only last30d differed, for
  6 / 1 / 6 variants). The simulate() copy equalled strategy_lab.simulate on every call; the point-in-time top-30
  universe equals the 10 Oct file. Re-run to DE on current data: perp premium extended for the 18 current-month members
  from batch2's premium_1h (1,890 hours, 0 difference on 17,118 overlapping hours); Coinbase 1h topped up with
  download_cb.py. Entries by DE dropped because their exit falls after DE: at least xs-reversal 582, pairs 183,
  seasonality 38, btc-lead 1, maker 0, perp-premium 113, cb-premium 51 (lower bounds: these count only trades already
  closed in the re-run's data snapshot; trades still open at that snapshot are dropped inside strategy_lab.simulate and
  are not counted).
- TB pairs kept: all 9 expected pairs plus the Special base (10 variants). Normal V0_current, N1a_fresh1,
  N1d_fresh1_brk20, N1f_keep_full (normal / normal-n1 TRAIN files with normal-holdout h1), C2_wf_restrict, K1_C2+D+E,
  K2_C2+D (normal-n2 TRAIN with h2); Special ft1, ft2 (special-holdout X_train_trades.csv with X_trades.csv). R definition
  checked from code: the h1 engine's common.py / tb.py are byte-identical to normal / normal-n1; h2's n2.py differs from
  normal-n2 only in `P = cm.HOLDOUT`; Normal R = pm / 0.2 (n2: pm / rden); ft1/ft1_train and ft2/ft2_train come from the
  same ho_live5.py. No duplicate trades within or across files; seam gaps 0.11-8.67 days (all <= 30). Special base
  `tb-special/trades_resolved.csv`: entry_t in ms (median 1.72e12, 100% on 1h bar times), 8,505 trades. The S1f file is
  not in the pool (not an expected pair).
- SL dump verification: PASS. Same data snapshot as report.json of the 18 Oct 00:36 UTC run (report.json sha256
  `033edfead9fc45c000886d643fcde3da99be3645a07de64a39f9b1a6c0828584`, state.json `a4f42b656a8b...`, strategy_lab.py
  `1b4490a8b621...`, strategy_probe.py `47b2a9b22a0f...`; data files unchanged during the dump). The rebuilt list equals
  state.json's 616 tested ids. For all 25 report variants (top10, best per family, the 4 watch variants) n, mean, sum, PF,
  t, quarters_up and the last-30-day stats (and the watch forward stats) equal report.json exactly at both ends of the
  possible 30-day cut range (K4), and the simulate() copy equals strategy_lab.simulate on all 25. Dump: 3,604,998 trades,
  2,886 marked at the 14 Oct close (K1-K3), 788,075 daily MTM rows (marks sum to R within 2e-12).
- FRR: `trades_grid.pkl` sha256 `a0f42c1c1f5a77338cb4aa08eae6aefcdf5820dbe0cafd5df2e84f799bcc67f4` copied to the lab with
  the panel end 2026-10-07 00:00 UTC (59,304 hours from 2020-01-01).
- `recent_lab.py` sha256 at the freeze: `e93eafe6dc0429a7c0218c5ebed69462b1d7569e36882621881dc2022b1b061f`
  (FROZEN_MANIFEST_SHA256 set; `run` refuses unless the manifest, its files and this appendix match).
  `test_recent_lab.py` sha256 `1254520f644652f9a7a0073653a61ae6db7e8fd0743b9faf4159945faf36fd9b`: 17/17 on the lab
  (synthetic only). A synthetic full-size check (2,436 variants, 7.7M trades) ran `run` in 317 s and `verify` in 331 s
  (peak RAM 2.8 GB).

### A.1 Pre-run review (18 Oct 2026, ~18:00-19:00 UTC; before `run`)

An adversarial review of `recent_lab.py` e93eafe6 against this text found no code bug that changes a frozen table, and
two flaws in the statistics of sections 4.6.3 and 5. No window, selection or forward statistic of this study had been
computed: every check used synthetic zero-skill data, and `out/` was empty. Nothing below changes the trade table, the
manifest or a frozen rule; the manifest sha256 above is unchanged and there was no re-load or re-freeze.

- **Luck check (5) is anti-conservative.** The Part A windows, F(D*) and earlier forward windows share trades, and the
  per-date shuffle breaks that link. On zero-skill synthetic data, survivors beat its q95 (p <= 0.05) in 12/12, 12/12 and
  9/12 seeds for W 3/6/12 (review); the maintainer's re-run on 3 seeds gave 3/3, 3/3 and 2/3. The frozen numbers are still
  computed and shown. The section 6 branch "survivors beat luck" is not acted on by itself.
- **Random benchmark (4.6.3) is too narrow** for clustered sibling variants that are picked persistently. Zero-skill:
  p <= 0.05 in 12.5-22.5% of seeds per combination with clustered exit variants, and at least one of the 6 combinations
  "works" in 22.5-30% of seeds (review, 40 seeds per setting; maintainer re-run on 5 seeds: 0-20% per combination, at
  least one in 1 of 5). The frozen labels are still computed. "Weak" and the frozen q95 / p are not evidence on their own.
- **Exploratory additions (section 0.5: they cannot make a rule work)**, computed by `recent_lab.py nulls` after `run`:
  (a) sign-flip nulls, R* = s x (R - mean_v) with s = +-1 per UTC entry day (unit day, primary) or per signal group and
  entry day (unit group), 200 replicas each, with every selection, S - S_E and the survivor counts recomputed; (b) a
  persistent random rule (one random score per signal group per draw); (c) coverage by first trade (data start = max(listed
  start, first entry day)). Reading for the owner text: a combination "works" only if it works under section 6 and its
  unit-day sign-flip p <= 0.05; survivors "beat luck" only if their unit-day sign-flip p <= 0.05.
- **Implementation readings and fixes** (K16-K20 in `recent_lab.py`):
  - The short-list window of a near-current source ends at its SE (section 6, clarified above).
  - literal.csv shows real exits after SE (after_se_n / after_se_sum).
  - The executability lookup finds the swing study's bare coin names (BTC -> BTCUSDT, 50 USDT minimum, not 5).
  - wf_byD.csv counts, per D, the variants whose F(D) is cut at SE.
  - states.csv is checked against its full sha256.
  - report.md now shows the 4.7 items at D* per combination, era E for short-listed variants, regime shares, the
    deviations (K5: 111 SL trades open at a dead coin's last bar are dropped, while SW and B2 keep such closes; only the
    total is recorded) and the caveats above.
- **Still open:** the 9.1 blind replica needs a second coder; `verify`'s blind_check is a self-check.
- `recent_lab.py` sha256 after the review: `4fccd15aa468870651fec31777845608f04532b6a2d93b651722e6c6cda65b17`
  (FROZEN_MANIFEST_SHA256 unchanged). `test_recent_lab.py` sha256
  `57b8d2c4fb0e7991de403c0eeb67f696446058de26d1302351f4afc11ad80cac`: 24/24 on the lab (synthetic only). A synthetic
  full-size timing (2,436 variants, 7.7M trades) took 1.2 s per sign-flip replica, so `nulls` takes about 12 min at about
  2 GB RAM.
