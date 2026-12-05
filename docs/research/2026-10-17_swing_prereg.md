# Swing-trading backtest: pre-registration (17 Oct 2026)

Owner request (17 Oct 2026): "do a deep research on swing trading. Understand the concept, check the history and the best traders, list out top 10 swing setups on multiple type of coins (high volume, mkt cap, low volume, alts (about 10 coins)) then backtest these setups on these coins and give me a report".

This file fixes every rule **before any result is computed**. Two coders who follow it must produce the same trade lists.

- **Code:** `tools/swing_lab.py` (new). It runs on the lab VM (survivor-lab, folder `/opt/lab/research/swing17/`) using public Binance data only. It uses no keys, places no orders, and runs nothing on the laptop.
- **Inputs:** the four research reports of 17 Oct (history and evidence, traders, crypto practice, lab inventory).
- **Owner rules that bind this study:**
  - Every trade has a stop, and each setup is tested with 3 stop variants.
  - Results are judged per frozen regime, with convexity checks.
  - Out-of-sample testing is honest, costs are real, and the multiple-testing bar applies.
  - No stop or halt rule is loosened.

---

## 0. Freeze protocol

1. **Commit 1:** this file plus `tools/swing_lab.py`, including the regime code of section 7.
2. **Regimes:** run only `swing_lab.py regimes`. It writes `states.csv` (the daily BTC TREND state, VOL state and era label) and prints the file's SHA-256.
3. **Commit 2:** add that hash to the appendix line at the end of this file. No setup may run before commit 2.
4. **Run:** `swing_lab.py run`. The report quotes both commit hashes and the states hash.
5. **After any result is seen, nothing in sections 2 to 9 changes.**
   - A bug fix is allowed only when the rule text stays the same.
   - Each fix is logged in the report: what changed, and the trade counts before and after.
   - After a fix, every cell is re-run.
6. **Anything added later is EXPLORATORY.** That covers a new parameter, filter, coin, stop, regime or regime filter. It is added to N and cannot PASS in this study.
7. **Status at freeze:**
   - No strategy-by-regime result exists for these setups. The lab inventory of 17 Oct shows `regime_lab eval` was never written.
   - Market behaviour by era was viewed in the 15 Oct regime work. That is allowed, because it is not a strategy result.

---

## 1. Concept, and why these ten setups

### What swing trading is
Swing trading means holding a position for days to weeks to capture one swing inside a larger move. It sits between day trading (closed within the session) and position trading (months to years). No definition is authoritative; broker and education pages differ (IBKR Campus, NerdWallet).

In this study:
- Daily bars, entry on a defined trigger, and a hard stop from the first bar.
- Typical holds run from 1 day to 8 weeks.
- Trend setups are capped at 6 to 12 months.

### History in brief
| Period | Figure | Setup |
|---|---|---|
| 1940 | Livermore | "pivotal points" |
| 1930s | Wyckoff | spring and upthrust |
| 1960 | Darvas | box breakout with a stop just under the buy (claimed profits are disputed) |
| 1950s-60s, 1983 | Donchian, the Turtles | channel breakouts; 20/55-day breakouts with a 2N stop |
| from 1960s | O'Neil | CAN SLIM with a 7-8% loss cut |
| 1990 | Crabel | narrow-range days |
| 1995 | Raschke and Connors, *Street Smarts* | Holy Grail, Turtle Soup, ID/NR4 |
| 1980s-90s | Larry Williams | Smash Day; 1987 futures contest |
| 1986/1993 | Elder | Triple Screen |
| 1997-2021 | Minervini, Kell, Kullamagi (Qullamaggie) | modern contest winners |

These records are self-reported or one-year contest results. They are often leveraged and picked from many entrants. They are survivors, not evidence of an expected edge.

### What the evidence says
**Equities**
- Momentum works at 3 to 12 months (Jegadeesh-Titman 1993).
- Prices reverse at 1 week to 1 month (Lehmann 1990).
- Nearness to the 52-week high predicts returns (George-Hwang 2004).
- Time-series momentum shows up in futures (Moskowitz-Ooi-Pedersen 2012). Huang et al. (2020) dispute it per asset.
- Technical rules fade out of sample. The best rules cannot be picked in advance, and small costs erase them (Bajgrowicz-Scaillet 2012). In FX, Sharpe falls from 0.66 in sample to 0.06 out of sample (Hutchinson et al. 2022).
- Harvey-Liu-Zhu ask for t > 3.

**Crypto**
- Only one family has out-of-sample support after costs: trend and breakout rules on liquid coins.
  - Zarattini-Pagani-Barbon (2025) is the authors' own work, with no independent replication.
  - The AdaptiveTrend preprint is a single team's work.
  - Hudson-Urquhart (2021) found no out-of-sample predictability for BTC.
- The sign of short-horizon effects flips with liquidity. Large liquid coins show momentum; small illiquid coins show reversal (Zaremba et al. 2021; Fičura 2023).
- Survivorship bias is large for small coins: about 62% a year for equal-weighted portfolios (Stöckl et al.).
- One independent test of a famous swing system exists: a translation of Qullamaggie's rules (MQL5 blog, 690 trades). It lost 0.13R per trade, and random entries with the same stop did better.

**Our own lab**
- Rounds 1 to 7 produced 0 passes once stops, costs and honest out-of-sample testing were applied.
- The best result ever was top-30 tsmom 1d at t 2.93, and it failed out of sample.

### Consequences for this design
1. The prior is low. The bar is therefore strict, and every setup is compared with random entries that use the same stop and holding time.
2. Coin class is a first-class variable, because trend setups may work in large coins and reversal setups in small ones.
3. Dead and delisted coins are included.
4. Results are reported by regime, and the regimes are frozen first.

### How the ten were chosen
Each setup meets four criteria:
- (a) It is documented by a named practitioner or a published study.
- (b) It can be coded from daily OHLCV with no discretion.
- (c) It is not one of the lab's tested grids, or it is a materially different practitioner version (stated per setup).
- (d) Together the ten cover five families: trend breakout (S01-S03), trend pullback (S05, S10), volatility-contraction breakout (S08), failed-breakout or exhaustion reversal (S06, S07, S09), and blow-off short (S04).

**Left out on purpose:**
- Episodic pivot and CAN SLIM fundamentals: they are equity-only (earnings, gaps at the open).
- Williams volatility breakout: it is a 1-day hold, and the lab already tested vol_breakout.
- Already tested, and all failed: Connors RSI-2, Bollinger fade, EMA crosses, Donchian 20/55, tsmom, inside bar, S/R bounce and retest, squeeze, capitulation.
- Wyckoff: it is discretionary, and its spring is covered by S06.
- Raschke 80-20: the sources contradict each other on direction.
- Kell wedge pop: it has no numeric definition.
- Funding and OI setups: the lab's funding-fade shadow showed no edge.

| ID | Setup | Family | Side | Main source | Closest lab test, and why this is different |
|---|---|---|---|---|---|
| S01 | Donchian close-channel ensemble | trend breakout | long | Zarattini, Pagani & Barbon 2025 (SSRN 5209907) | Lab donchian 20/55 used high/low channels, ATR stops, R targets, max 48/120 bars. Here: a close channel, 9 lookbacks of 5-360 d, a ratcheting channel-midpoint exit, a liquidity gate, holds up to 1 year |
| S02 | 52-week or all-time-high breakout with Trend Template | trend breakout | long | George & Hwang 2004; Minervini; O'Neil | Never tested (on the lab's untested list) |
| S03 | Momentum flag breakout | trend breakout | long | Kullamagi (secondary notes, systematisations) | Never tested: prior +25-150% move, tight base, partial sale, MA trail |
| S04 | Parabolic short | blow-off reversal | short | Kullamagi; Goren systematisation | Lab event shorts were news- or listing-driven; no price-pattern blow-off short was tested |
| S05 | Holy Grail | trend pullback | both | Raschke & Connors 1995 | Lab pullback (EMA50/200 trend plus EMA20 reclaim, market entry) gave -0.006R. Here: ADX > 30 gate, MA touch, stop entry above the touch bar, prior-extreme target |
| S06 | Turtle Soup Plus One | failed breakout | both | Raschke & Connors 1995 | Never tested |
| S07 | Smash Day | reversal | both | Larry Williams 1999 | Lab engulfing and pin bar were bar shapes with market entry and R targets. Here: a close beyond an N-bar extreme, a reversal stop entry, and the "first profitable open" exit |
| S08 | NR7 or ID/NR4 breakout in trend | contraction breakout | both | Crabel 1990; Raschke & Connors | Lab inside_bar (best t 1.24) and squeeze failed. NR7 is untested. ID/NR4 is close to inside_bar (flagged) but adds the NR4 condition, a stop entry and a 5-bar exit |
| S09 | Double bottom or double top | reversal pattern | both | Lo, Mamaysky & Wang 2000; Bulkowski | Never tested |
| S10 | Triple Screen | weekly trend, daily pullback | both | Elder 1986/1993 | Never tested (weekly filter with daily entry is on the untested list) |

---

## 2. Common mechanics (all setups)

### 2.1 Bars and notation
- **Bars:** daily Binance klines in UTC. Bar t opens at 00:00:00 and closes at 23:59:59.
- **Price and volume:** O, H, L, C; V = base-asset volume; Q = quote volume in USDT.
- **Symbols:**
  - s = the signal bar. Every signal is computed at its close.
  - e = the entry bar.
  - E = the entry fill price.
  - D = the initial risk per unit (section 2.6).
- **Live bars:** a bar is LIVE if V > 0 and H > L.
  - Each coin's series ends at its last live bar. Delisted series keep flat filler bars, which are cut.
  - Old LUNA ends on 2022-05-13 at the latest. From 2022-05-31 the LUNAUSDT ticker is Terra 2.0, and the two are never spliced.
  - No signal is taken on a non-live bar.
- **No look-ahead:** signals use only bars up to and including s. Entry is never on bar s.

### 2.2 Indicators (exact definitions)
- **SMA_n(t)** = mean of C over bars t-n+1 to t.
- **EMA_n:** alpha = 2/(n+1), seeded with SMA_n at the n-th value.
- **ATR (ATR14, Wilder):**
  - TR_t = max(H_t - L_t, |H_t - C_{t-1}|, |L_t - C_{t-1}|).
  - The first value is the mean of the first 14 TR values.
  - After that, ATR_t = (13 x ATR_{t-1} + TR_t) / 14.
  - This matches `xs_factor_lab.atr_daily`. It does not match the simple mean in `strategy_lab`.
- **DMI and ADX14 (Wilder):**
  - +DM_t = H_t - H_{t-1} if that is > (L_{t-1} - L_t) and > 0, else 0.
  - -DM_t = L_{t-1} - L_t if that is > (H_t - H_{t-1}) and > 0, else 0.
  - Wilder sums for TR, +DM and -DM: S_t = S_{t-1} - S_{t-1}/14 + x_t, where the first S is the sum of the first 14 values.
  - +DI = 100 x S(+DM) / S(TR); -DI is defined the same way.
  - DX = 100 x |(+DI) - (-DI)| / ((+DI) + (-DI)).
  - The first ADX is the mean of the first 14 DX; after that, ADX_t = (13 x ADX_{t-1} + DX_t) / 14.
- **Burn-in:** Wilder indicators (ATR, DMI, ADX) are usable only from the coin's 100th bar.
- **Undefined values:** a value that needs bars before the coin's first bar is undefined. A signal that needs an undefined value is not taken.

### 2.3 Entry types
The default entry is **MARKET-AT-NEXT-OPEN**: the fill is O_{s+1}, plus slippage.

Five setups (S05, S06, S07, S08, S10) are documented as stop orders at a price known at the signal close. Coding them as next-open entries would change the setups, so they use a **NEXT-BAR STOP ORDER** instead:
- The level X is fixed at the close of s and is valid on bar s+1 only.
- **Long:** fills if H_{s+1} >= X, at max(O_{s+1}, X).
- **Short:** fills if L_{s+1} <= X, at min(O_{s+1}, X).
- An unfilled order expires. A new qualifying signal at the close of s+1 places a new order for bar s+2.

### 2.4 Positions
- **One position per coin per cell.** A cell is setup x parameter value x stop variant x side mode. For S01, each lookback L counts separately.
- A signal at the close of s is taken only if the coin has no open position and no pending order at that close. A position that exits at O_{s+1} still counts as open.
- **Side modes for two-sided setups:**
  - LONG: long signals only.
  - SHORT: short signals only.
  - BOTH: both kinds, processed in time order under the one-position rule. If a long and a short signal occur on the same bar, both are skipped. An open position is never reversed.
- There is no limit on positions across coins. Evaluation is in R; section 8.4 covers the equity curve.

### 2.5 Stops and exits: the order of events inside a bar u
Every position has a resting **hard stop** from its entry bar on:
- It is hit on touch (long: L_u <= stop).
- It fills at the stop price, or at the open if the open is already beyond the stop.

Within bar u, events are processed in this order:
1. **At the open:**
   - If O_u is at or beyond the active stop, the trade exits at O_u as a stop exit.
   - Otherwise, exits scheduled for this open run at O_u: close-based exits decided at the close of u-1, time exits, the S03 partial sale and the S07 bailout.
2. **Intrabar:**
   - If the stop is touched, the trade exits at the stop.
   - Otherwise, if a target exists and is touched, the trade exits at the target.
   - If both are touched in the same bar, the **STOP** wins (worst case).
3. **On a stop-entry bar:** after the fill, only the stop is checked. For a long, if L_e <= stop the trade is stopped in bar e. Targets are not checked on the entry bar.
4. **At the close:**
   - Trailing and breakeven levels are updated; they take effect from bar u+1.
   - Close-based exits are decided here and executed at O_{u+1}.

Further rules:
- **Time exit:** "max hold H" closes the position at O_{e+H} if it is still open.
- **The active stop never loosens.** For a long it is max(S0, every trailing or breakeven level so far); for a short it is the min.
- **Delisting, collapse and data end:** a position still open at its coin's last live bar, or at the data end (bar 2026-10-15), is closed at that bar's close C with stop-type slippage, and the trade is flagged.

### 2.6 Fills, costs and R (long; short is mirrored)
**Fill prices.** s_c is the class slippage per side (section 6).

| Fill | Long | Short |
|---|---|---|
| Market entry | E = O x (1 + s_c) | E = O x (1 - s_c) |
| Stop entry | E = max(O, X) x (1 + 2 s_c) | E = min(O, X) x (1 - 2 s_c) |
| Market exit | O x (1 - s_c) | O x (1 + s_c) |
| Stop exit | min(O, stop) x (1 - 2 s_c) | max(O, stop) x (1 + 2 s_c) |
| Target (limit) exit, no slippage | max(O, target) if O >= target, else target | min(O, target) if O <= target, else target |
| Forced close | C x (1 - 2 s_c) | C x (1 + 2 s_c) |

**Initial risk**
- S0 is the variant's initial stop (section 4).
- S_eff0 is the active stop right after the fill. It equals S0, except in S01, where the trailing level in force for bar e also counts.
- D = E - S_eff0 for a long, or S_eff0 - E for a short. If D <= 0, the trade is skipped and logged.

**Fees.** f = 0.05% of notional per side, charged on every fill, targets included.

**Funding**
- Settlements happen at 00:00, 08:00 and 16:00 UTC.
- Fill timestamps:
  - A fill at an open is stamped 00:00:00 of that bar.
  - An intrabar fill (stop entry, stop, target) is stamped 12:00:00 of that bar.
  - A forced close is stamped 23:59:59.
- A settlement at time tau is charged if t_entry < tau <= t_exit.
- The amount per unit is rate(tau) x the O of the UTC day containing tau.
- Longs pay rate x price, and shorts receive it. Negative rates reverse the direction.
- Rates come from the coin's real USDT-M perp funding history. When no perp rate exists for a settlement, longs pay 0.01% and shorts pay and receive nothing.

**Net R**
- Fund = the sum, over charged settlements, of rate x O_day (the amount paid by longs).
- Long: R = (X - E - f x (E + X) - Fund) / D.
- Short: R = (E - X - f x (E + X) + Fund) / D.

**Partial exits (S03).** Each half is a leg with the same E and D. Trade R = 0.5 x R_leg1 + 0.5 x R_leg2, and each leg has its own exit fill, fees and funding up to its own exit.

**Weights.** Each trade has weight w = 1, except S01 sub-trades, which have w = 1/9. The trade count is n_eff = sum of w, and all means, PF values and sums are w-weighted.

---

## 3. The ten setups: exact rules

Coding choices that are not in the sources are marked **[lab choice]**.

### S01 Donchian close-channel ensemble (Zarattini-Pagani-Barbon 2025). Long only, 1d.
- **Parameter (1 value):** the lookback set {5, 10, 20, 30, 60, 90, 150, 250, 360}.
  - Each L runs as its own sub-strategy with weight 1/9.
  - At most one sub-trade is open per coin per L.
- **Filters at s:**
  - The coin has at least 365 bars of history (the paper requires coins listed for at least 1 year).
  - median(Q_{s-29..s}) >= 2,000,000 USDT (the paper's liquidity gate).
- **Trigger:** C_s > max(C_{s-L} .. C_{s-1}). Entry: market at O_{s+1}.
- **Trail:**
  - At each close u >= s, M_u = (max(C_{u-L+1..u}) + min(C_{u-L+1..u})) / 2.
  - T_s = M_s, then T_u = max(T_{u-1}, M_u).
  - T_u is the resting stop for bar u+1.
- **Natural stop:** S0 = M_s, the same as the trail.
- **Variants P and A:** the active stop for bar u+1 is max(S0, T_u).
- **Exit:** the hard stop only. Max hold 365 bars.
- **Not modelled:** the paper's volatility-target sizing. Results are in R, and the equity curves use fixed-fraction risk.

### S02 52-week or all-time-high breakout with the Minervini Trend Template. Long only, 1d.
Sources: George & Hwang 2004; Minervini Trend Template (from a third-party script); O'Neil/Minervini breakout volume and the "no more than 5% past the pivot" rule; O'Neil's 50-day line sell rule.
- **Parameter (2 values), the pivot X_s:**
  - [P1 "52w"]: max(H_{s-365..s-1}).
  - [P2 "ATH"]: max(H) over all of the coin's bars before s, and the coin needs at least 365 bars.
- **Trend Template at s (all must hold):**
  - C_s > SMA150_s and C_s > SMA200_s.
  - SMA150_s > SMA200_s.
  - SMA200_s > SMA200_{s-30}.
  - SMA50_s > SMA150_s.
  - C_s > SMA50_s.
  - C_s >= 1.30 x min(L_{s-364..s}).
  - The RS rating is dropped [lab choice]: a 12-coin universe has no meaningful cross-section.
- **Trigger:** X_s < C_s <= 1.05 x X_s, and Q_s >= 1.5 x mean(Q_{s-50..s-1}). Entry: market at O_{s+1}.
- **Natural stop:** S0 = min(L_{s-9..s}), the low of the 10-bar base [lab choice for the "last contraction low"].
- **Exit:** a close C_u < SMA50_u, checked from the close of e onward, triggers an exit at O_{u+1}. Max hold 180 bars.

### S03 Kullamagi momentum breakout (flag or high-tight flag). Long only, 1d.
Sources: Kullamagi interview notes (CTE), the Stonks Capital systematisation and tikamalma's notes. The independent translation of his rules to stocks gave -0.13R.
- **Base window:** bars s-10 to s-1. HB is the max H over the window and LB is the min L.
- **Filters at s (all must hold):**
  - (a) **Prior move,** measured at m = s-11: C_m >= 1.25 x C_{m-22}, OR C_m >= 1.50 x C_{m-67}, OR C_m >= 2.50 x C_{m-126}.
  - (b) **Tight base:** HB - LB <= 2.5 x ATR_m [lab choice].
  - (c) **Higher lows:** min(L_{s-5..s-1}) > min(L_{s-10..s-6}).
  - (d) **Rising averages:** SMA10_s > SMA20_s, SMA10_s > SMA10_{s-1}, and SMA20_s > SMA20_{s-1}.
  - (e) **Market:** BTC SMA10_s > BTC SMA20_s.
  - (f) **Stop width:** C_s - L_s <= ATR_s. Kullamagi skips a trade whose stop is more than 1 ATR away.
- **Trigger:** C_s > HB. Entry: market at O_{s+1} (bar e).
- **Natural stop:** S0 = L_s, the low of the breakout day.
- **Exit:**
  - (1) **Trail.** From the close of e+2 onward, if C_u < SMA_k(u), everything still held exits at O_{u+1}.
  - (2) **Partial.** At the close of e+2, if the trail did not fire and C_{e+2} > E, half the position is sold at O_{e+3}. The remainder's stop is raised to max(active, E).
  - (3) The hard stop. Max hold 60 bars.
- **Parameter (2 values):** the trail MA k = 10 [P1] or 20 [P2]. These are his fast-mover and slow-mover choices.

### S04 Kullamagi parabolic short. Short only, 1d.
Sources: Kullamagi (CTE) and the Goren systematisation: short after a vertical run, stop at the high, cover into the 10-day MA.
- **Run condition at bar r:**
  - [P1] C_r >= 1.50 x C_{r-3}; or [P2] C_r >= 2.00 x C_{r-5}.
  - In both, C_r > C_{r-1} > C_{r-2} > C_{r-3}: at least 3 consecutive higher closes.
- **Arming:** a run at r arms the coin for bars r+1 to r+5. A new run bar inside that window restarts the window from the newest r.
- **Trigger:** the first armed bar s with C_s < L_{s-1}, a "first crack" close below the prior bar's low [lab choice for "first crack"]. Entry: market short at O_{s+1}.
- **Natural stop:** S0 = max(H_{s-5..s}), the high of the run.
- **Exit:**
  - A cover target: a buy limit at SMA10 computed at the close of u-1, filled on touch in bar u. It is active only while SMA10_{u-1} < E.
  - Max hold 10 bars, plus the hard stop.
- **Parameter (2 values):** the run definition, +50% in 3 bars or +100% in 5 bars.

### S05 Raschke Holy Grail. Both sides, 1d.
Source: Raschke & Connors, *Street Smarts* (1995), via secondary summaries. The sources found give no stop or exit, so the touch-bar stop and the prior-extreme target below are [lab choice].
- **Parameter (2 values):** MA20 is EMA20 [P1] or SMA20 [P2]. The sources disagree.
- **Long at s:** ADX_s > 30, +DI_s > -DI_s, and L_s <= MA20_s. Entry: a buy-stop at H_s on bar s+1 only.
  - Natural stop: S0 = L_s.
  - Target: a sell limit at max(H_{s-19..s}) if that is above E; otherwise there is no target.
- **Short at s:** ADX_s > 30, -DI_s > +DI_s, and H_s >= MA20_s. Entry: a sell-stop at L_s.
  - Natural stop: S0 = H_s.
  - Target: min(L_{s-19..s}) if that is below E.
- **Exit:** target, stop, or max hold 15 bars.

### S06 Raschke Turtle Soup Plus One. Both sides, 1d.
Sources: Raschke & Connors (1995); Traders.com article 2414; LuxAlgo summary.
- **Parameter (1 value):** a 20-day channel, with the prior extreme at least 4 bars old.
- **Long at s:**
  - P = min(L_{s-20..s-1}). j is the bar of that minimum (the latest bar if there is a tie). Require s - j >= 4, L_s < P and C_s <= P.
  - Entry: a buy-stop at P on bar s+1 only.
  - Natural stop: S0 = L_s.
- **Short at s:**
  - P = max(H_{s-20..s-1}), at least 4 bars old. Require H_s > P and C_s >= P.
  - Entry: a sell-stop at P on bar s+1.
  - Natural stop: S0 = H_s.
- **Exit:**
  - **Trail.** For a long, after any close C_u > E (u >= e), the stop is raised to max(active, L_u). For a short, after any close C_u < E, it is lowered to min(active, H_u).
  - **Time exit** at O_{e+5}.

### S07 Larry Williams Smash Day. Both sides, 1d.
Sources: Williams, *Long-Term Secrets to Short-Term Trading* (1999); the 2014-2024 futures test by roguequant.
- **Parameter (2 values):** N = 3 or N = 8.
- **Long (Smash Day buy) at s:** C_s < min(L_{s-N..s-1}). Entry: a buy-stop at H_s on bar s+1 only.
  - Natural stop: S0 = L_s.
  - Bailout: exit at the first open O_u with u >= e+1 and O_u > E.
- **Short:** C_s > max(H_{s-N..s-1}). Entry: a sell-stop at L_s.
  - Natural stop: S0 = H_s.
  - Bailout: the first open O_u < E.
- **Exit:** the bailout at the first profitable open, or max hold 10 bars, or the hard stop.

### S08 NR7 (Crabel) or ID/NR4 (Raschke-Connors) breakout in the trend direction. Both sides, 1d.
- **Parameter (2 values):**
  - [P1] NR7: H_s - L_s < min over k = 1..6 of (H_{s-k} - L_{s-k}).
  - [P2] ID/NR4: H_s <= H_{s-1}, L_s >= L_{s-1}, and H_s - L_s < min over k = 1..3 of (H_{s-k} - L_{s-k}).
- **Trend filter** [lab choice, replacing the two-sided OCO order that daily bars cannot resolve; this is the logic of a contraction inside a trend, as in a VCP]:
  - Long only if C_s > SMA50_s and SMA50_s > SMA50_{s-10}.
  - Short only if C_s < SMA50_s and SMA50_s < SMA50_{s-10}.
- **Entry:** a long buy-stop at H_s, or a short sell-stop at L_s, on bar s+1 only.
- **Natural stop:** the opposite end of the narrow-range bar (L_s for a long, H_s for a short).
- **Exit:** time exit at O_{e+5}, or the hard stop.

### S09 Double bottom or double top (Lo-Mamaysky-Wang 2000; Bulkowski). Both sides, 1d.
- **Swing points:**
  - A swing low at bar i: L_i < min(L_{i-5..i-1}) and L_i <= min(L_{i+1..i+5}). It is known from the close of i+5.
  - A swing high at bar i: H_i > max(H_{i-5..i-1}) and H_i >= max(H_{i+1..i+5}).
- **Parameter (2 values):** the band tau = 1.5% (the LMW value) or 3.0%.
- **Double bottom (long).** Take two consecutive swing lows, i1 < i2, with no swing low between them. All of these must hold:
  - 22 <= i2 - i1 <= 120. LMW require at least 22 bars apart; the 120 cap is [lab choice].
  - |L_{i2} - L_{i1}| <= tau x min(L_{i1}, L_{i2}).
  - P = max(H_{i1..i2}), and P >= 1.10 x max(L_{i1}, L_{i2}). The 10% minimum rise is Bulkowski's.
  - C_{i1} < SMA50_{i1}: the pattern follows a decline.
  - The pattern is void if max(C_{i2+1..i2+4}) > P.
- **Long trigger and exit:**
  - Trigger: the first bar s between i2+5 and i2+40 with C_s > P. Entry: market at O_{s+1}.
  - Natural stop: S0 = min(L_{i1}, L_{i2}).
  - Target: a limit at P + (P - min(L_{i1}, L_{i2})), Bulkowski's measure rule.
  - Max hold 40 bars.
- **Double top (short).** The mirror image, using two consecutive swing highs i1 < i2:
  - 22 <= i2 - i1 <= 120.
  - |H_{i2} - H_{i1}| <= tau x max(H_{i1}, H_{i2}).
  - T = min(L_{i1..i2}), and T <= min(H_{i1}, H_{i2}) / 1.10.
  - C_{i1} > SMA50_{i1}.
  - The pattern is void if min(C_{i2+1..i2+4}) < T.
- **Short trigger and exit:**
  - Trigger: the first s between i2+5 and i2+40 with C_s < T. Entry: market short at O_{s+1}.
  - Natural stop: S0 = max(H_{i1}, H_{i2}).
  - Target: T - (max(H_{i1}, H_{i2}) - T) if that is above 0; otherwise there is no target.
  - Max hold 40 bars.
- Each pattern triggers at most once.

### S10 Elder Triple Screen. Both sides, 1d, with a weekly filter.
Sources: Elder, *Futures* magazine (1986) and *Trading for a Living* (1993).
- **Parameter (1 value).**
- **Screen 1 (weekly trend):**
  - A week runs from Monday 00:00 to Sunday 23:59 UTC, and the weekly close is Sunday's C.
  - EMA13w is computed on weekly closes.
  - For bar s, W is the last week completed at or before the close of s.
  - Up(s) means EMA13w[W] > EMA13w[W-1]; Down(s) means EMA13w[W] < EMA13w[W-1].
- **Screen 2 (daily oscillator):** FI_t = (C_t - C_{t-1}) x V_t, and FI2 = EMA2(FI).
- **Screen 3 (entry):**
  - Long: at s, Up(s) and FI2_s < 0. Entry: a buy-stop at H_s on bar s+1 only. A qualifying signal on the next day re-arms the order at the new high, which reproduces Elder's trailing buy-stop.
  - Short: Down(s) and FI2_s > 0. Entry: a sell-stop at L_s.
- **Natural stop:**
  - Long: min(L_s, L_{s-1}), Elder's "below the lower of the trigger day's and the prior day's low".
  - Short: max(H_s, H_{s-1}).
- **Exit** [lab choice; Elder's channel targets are not used]:
  - When a week completes with the weekly slope turned against the position, exit at the next open (Monday's O). For a long, that is EMA13w[W] < EMA13w[W-1].
  - Max hold 60 bars, plus the hard stop.

---

## 4. Stop variants (3 per setup, same entries)

| Variant | Initial hard stop S0 (long; short is mirrored) | Why this level |
|---|---|---|
| **N** natural | as defined per setup in section 3 | the practitioner's own stop |
| **P** fixed 8% | E x (1 - 0.08) | the O'Neil/Minervini 7-8% maximum-loss rule |
| **A** 2.5 ATR | E - 2.5 x ATR_s | the middle of the AdaptiveTrend stop plateau (2.0-3.5 ATR); between the Turtle 2N stop and Basso's 3 ATR stop |

- Entries are identical across the three variants; only S0 differs.
- Every exit rule of the setup applies unchanged in all three variants: trails, breakeven, targets, partials, and time and signal exits.
- Each stop family has one value, shared by all setups, to keep N small.
- No-stop rows are not computed.

---

## 5. Coin universe and data

### 5.1 Universe A (primary, 12 coins)
**Selection rule** (point in time, fixed before any result):
- Binance USDT-M perps are ranked by mean daily quote volume over the 30 days before 2022-01-01. The ranking covers the 130 perps eligible then (from lab `daily.npz`; stablecoins, indices and metals excluded).
- Classes follow that rank: **LARGE** = ranks 1-14, **MID** = 15-50, **LOW** = 51-130.
- Class is a frozen property of each coin and is never reassigned by later volume.
- Within each class, the 17 Oct lab inventory picked the coins before any swing result existed.

| Class | Coin | Rank | Spot daily from | Note |
|---|---|---|---|---|
| LARGE | BTC | 1 | 2017-08 | also the regime source |
| LARGE | ETH | 2 | 2017-08 | |
| LARGE | LUNA (old Terra) | 3 | 2020-08 | collapsed May 2022; series ends by 2022-05-13 |
| LARGE | SOL | 6 | 2020-08 | |
| LARGE | XRP | 12 | 2018-05 | |
| LARGE | BNB | 13 | 2017-11 | hindsight risk: the live trend4h profit came mostly from BNB |
| MID | DOGE | 15 | 2019-07 | |
| MID | LINK | 20 | 2019-01 | |
| MID | AAVE | 34 | 2020-10 | |
| LOW | ICX | 60 | 2018-06 | perp delisted 2026-08-26; spot still trades |
| LOW | WAVES | 66 | 2019-01 | spot and perp delisted 2024-06 |
| LOW | ZIL | 90 | 2019-02 | |

- **Collapsed or delisted coins:** LUNA and WAVES, plus the ICX perp. "Collapsed" is a hindsight tag, used only as an extra reporting cut.
- **Survivorship context:** only 6 of the 130 coins of January 2022 rose by October 2026. Long-only results will therefore partly measure market beta, which is what the random-entry control and the short sides are for.

### 5.2 Universe B (mechanical check, 12 coins)
- Same ranking; take ranks 1 and 2, then every 12th rank:
  - **LARGE:** BTC (1), ETH (2), XRP (12).
  - **MID:** LRC (24), GTC (36), ZEC (48).
  - **LOW:** ICX (60), HBAR (72), SRM (84), CELO (96), ARPA (108), CVC (120).
- Dead or delisted: LRC, SRM, and the ICX perp.
- B is a confirmation universe. It cannot produce a PASS on its own and adds nothing to N.
- If the regenerated ranking differs from the ranks listed in 5.1 and 5.2, the listed coins still stand, and the difference is reported.

### 5.3 Prices, data choice and dates
**Prices** come from Binance **SPOT** daily klines (USDT pairs) on data.binance.vision. Monthly zips cover the history; daily zips or REST cover 2026-10.
- **Why spot:** it has the longest history (needed to warm up the 365-day rules), it is one source for both sides, and the spot archives keep the delisted coins.
- **Shorts** are modelled as USDT-M perp shorts on spot prices, with real perp funding; the basis is ignored.
- **Fallback:** if a coin has no spot USDT history covering 2021-01-01 to its end, its perp daily bars are used instead (from lab `daily.npz`, cut at the last live bar). Each fallback coin is listed in the report.
- **Timestamps:** spot files from 2025-01 may carry microsecond timestamps; detect and convert them.

**Main window**
- Signals from 2022-01-01 to 2026-10-14. The data ends at bar 2026-10-15 (23:59:59 UTC).
- Warm-up uses all earlier bars.

**Pre-2022 extension (BTC and ETH only)**
- Signals from 2018-04-01 to 2021-12-31.
- Only BTC and ETH, because they were #1 and #2 throughout, so choosing them involves no hindsight. The other coins were chosen with 2022 knowledge.
- The extension is reported only. It is not a PASS route and is not in N.

---

## 6. Costs

| Item | Value |
|---|---|
| Taker fee | 0.05% per side (USDT-M VIP0, per the lab's 2026-10-08 opportunities doc §4.5). Charged on every fill, targets included. |
| Slippage per side, market fills | BTC and ETH 0.02%; other LARGE 0.04%; MID 0.06%; LOW 0.10% (classes by the section 5 rank; the same in universe B) |
| Stop exits, stop entries, forced closes | 2 x class slippage |
| Stop gap | Hit on touch. If the open is already beyond the stop, the fill is at the open, then slippage. |
| Funding | Real perp funding per 8 h settlement (section 2.6). Where no perp rate exists, longs pay 0.01% per settlement and shorts pay and receive nothing. |
| Cost stress | Fees, slippage and funding all doubled (PASS check 5) |
| Spot-long sensitivity | Long cells re-run with spot costs (0.10% fee per side, no funding). Reported only. |

---

## 7. Regimes, frozen now

### 7.1 Dated eras
Each trade is assigned to an era by its signal date.

**Main window.** The dates come from the lab's 15 Oct `events_eras.csv`. They are event dates, not strategy results.

| Era | Name | From | To |
|---|---|---|---|
| A | 2022 bear (LUNA, FTX) | 2022-01-01 | 2023-01-12 |
| B | 2023 recovery | 2023-01-13 | 2024-01-10 |
| C | Spot-ETF era | 2024-01-11 | 2024-11-05 |
| D | US policy boom | 2024-11-06 | 2025-10-09 |
| E | **AI / adoption era (current)** | 2025-10-10 | open |

Era E starts on the 10 Oct 2025 liquidation crash, about one year before this study. It is the owner's "current ~1-year AI/adoption era".

**Extension (BTC and ETH only)**

| Era | Name | From | To |
|---|---|---|---|
| X1 | 2018 bust | 2018-04-01 | 2018-12-15 |
| X2 | 2019 recovery to the COVID crash | 2018-12-16 | 2020-03-12 |
| X3 | 2020-21 liquidity bull | 2020-03-13 | 2021-11-10 |
| X4 | Late-2021 top | 2021-11-11 | 2021-12-31 |

### 7.2 Real-time market state (computed from BTCUSDT spot daily closes since 2017-08-17)
**TREND (BULL or BEAR)**
1. Compute SMA200_t of C; it is defined from the 200th bar.
2. raw_t = +1 if C_t > 1.02 x SMA200_t; -1 if C_t < 0.98 x SMA200_t; otherwise 0.
3. Initial state, on the first defined day: BULL if C_t >= SMA200_t, otherwise BEAR.
4. A BEAR state switches to BULL at the close of t if raw = +1 on t-2, t-1 and t. A BULL state switches to BEAR if raw = -1 on t-2, t-1 and t. Otherwise the state is unchanged.

**VOL (CALM or VOLATILE)**
1. r_t = ln(C_t / C_{t-1}).
2. rv30_t = sd(r_{t-29..t}, ddof = 1) x sqrt(365).
3. ratio_t = rv30_t / median(rv30_{t-364..t}). It is defined once 365 rv30 values exist; before that, VOL = NA.
4. raw = +1 if ratio >= 1.10; -1 if ratio <= 0.90; otherwise 0.
5. Initial state: VOLATILE if ratio >= 1.00, otherwise CALM. The state switches with the same 3-close confirmation as TREND.

**Use in trades.** The state at the close of t is known at that close, so it can be computed in real time. Each trade takes the era, TREND and VOL of its signal bar.

This state machine is deliberately simpler than the lab's draft `regimes.py`: it has no SMA50 slope, no 14-day minimum spell and no alt-season breadth. The draft is uncommitted, and its breadth input would need a pre-2022 panel. The draft is not used.

**DOM (ALT or BTC season), descriptive only** (added 17 Oct at freeze, before any result; from CoinMarketCap global metrics, `/opt/lab/research/regimes/cmc_global_daily.json`, field btc_dom, 2018-01-02 to 2026-10-16, fetched with the owner's free CMC key):
1. SMA90_t of btc_dom (percentage points); defined from the 90th day.
2. raw_t = +1 if btc_dom_t > SMA90_t + 1.0; -1 if btc_dom_t < SMA90_t - 1.0; otherwise 0.
3. Initial state: BTC if btc_dom_t >= SMA90_t, otherwise ALT. ALT -> BTC after raw = +1 on 3 consecutive days; BTC -> ALT after raw = -1 on 3 consecutive days.
4. A trade takes the DOM state of the CMC day equal to its signal date (CMC dates are UTC days; a missing day takes the previous day's state). DOM is reported per setup x coin class only; it is never a filter or a PASS route.

### 7.3 What is reported, and what regimes may not do
- Every cell is reported by era (A-E, plus X1-X4 for BTC and ETH), by TREND state, and by TREND x VOL.
- Regime results are descriptive. No regime filter is a PASS route in this study.
- A cell that works only in one state is at most WATCH. Turning that state into a filter would make a new, exploratory variant that must be forward-tested.
- **No regime definition may change after any result is seen.**

---

## 8. Evaluation

### 8.1 Windows
- **Design:** signals from 2022-01-01 to 2024-12-31 (eras A, B, C and the start of D).
- **Holdout:** signals from 2025-01-01 to 2026-10-14 (the rest of D, and all of E).
- A trade belongs to the window of its signal date.

### 8.2 Metrics (per cell and per window, w-weighted)
The report gives:
- n_eff, win % (R > 0), mean R, median R, PF (sum of positive R / |sum of negative R|), and sum R.
- Max drawdown in R, longest time under water, daily t and trade t.
- Exits by type (stop, trail, target, time, signal, bailout, forced), average hold, top-5 share, the count of big wins (R >= 3), and the feasibility share.

Definitions:
- **Daily t:**
  - d_t is computed for every calendar day of the window: the sum of w x R over trades whose exit falls on day t, and 0 on other days.
  - t = mean(d) / (sd(d, ddof = 1) / sqrt(T)), where T is the number of days.
  - The series is zero-filled, unlike `strategy_lab.stats`.
- **Max drawdown in R:** the largest peak-to-trough fall of cumulative w x R, ordered by exit time.
- **Time under water:** the longest gap, in days, between a high of cumulative R and the next higher value, or the window end if it is never exceeded.
- **Top-5 share:** the sum of the 5 largest w x R, divided by total sum R. Reported only when the total is above 0.
- **Feasibility share:** the share of trades whose notional at 0.5% risk on 175 USDT (0.875 / (D/E) USDT) exceeds 3 x 175 USDT. This shows what the real account could actually carry at 3x leverage.

### 8.3 Random-entry control (tail capture)
Each cell gets 1,000 control sets (numpy default_rng, seeds 1 to 1000).

For each actual trade i:
- Record its coin c, its side, its signal year y, its risk k_i = D_i / ATR_s in ATR units, and its hold h_i = max(1, exit bar - entry bar).
- Draw a random bar r, uniformly, among the coin's live bars in calendar year y where the setup's indicators and ATR are defined and r + 1 <= the data end.
- Enter at O_{r+1} (market fill), with the hard stop at k_i x ATR_r from E.
- Exit at O_{r+1+h_i}, unless the stop is hit first.
- Apply the same cost and funding model.

The control therefore keeps each trade's stop size and holding time and changes only the timing of the entry.

Statistics:
- p_mean = (1 + number of sets with mean R >= actual mean R) / 1001.
- p_tail = (1 + number of sets with a big-win count >= actual count) / 1001.
- Tail capture ratio = actual big-win count / mean control big-win count.

### 8.4 Equity curves
- Fixed-fraction risk of 0.5% of equity per trade (times w), compounded in exit order, starting at 100.
- Overlays: the random-control median with its 5-95% band, and BTC buy-and-hold.
- The curves are illustrative: no cap on concurrent positions is applied.

### 8.5 Convexity and recurrence
- A **big win** is a trade with net R >= +3.
- **Recurrence** is reported three ways:
  - The number of main eras (A-E) with at least one big win, by signal date.
  - The share of TREND spells lasting 30 days or more that contain one.
  - The extension eras X1-X4, for BTC and ETH.
- The report also gives the top-5 share and the longest time under water.

### 8.6 PASS rule (fixed; all 7 checks must hold; universe A cell)
1. **Design:** n_eff >= 40, mean R > 0, PF >= 1.2, and **daily t >= 4.13** (section 9).
2. **Holdout:** n_eff >= 15 and mean R > 0.
3. **Beats random entries** over the main window: p_mean <= 0.05.
4. **Not carried by a few trades:** main-window sum R, without the 5 largest trades, is above 0.
5. **Cost stress:** design mean R > 0 with costs and funding doubled.
6. **Leave one coin out:** main-window mean R > 0 after removing the coin with the largest sum R. This controls for BNB-style dependence on one coin.
7. **Universe B,** same cell, main window: mean R > 0. This check is waived, and the waiver flagged, if B has n_eff < 15.

### 8.7 WATCH rule (fixed)
A WATCH cell fails PASS but meets all of these:
- (a) Design mean R > 0 and design daily t >= 2.0.
- (b) Holdout mean R > 0.
- (c) Era E mean R > 0, with n_eff >= 10 in era E.
- (d) Big wins in at least 3 of the 5 main eras.
- (e) p_tail <= 0.10.

What happens next:
- WATCH means a candidate for an engine **shadow** only: paper first, with the owner reviewing 1-2 days.
- Nothing goes live without owner OK, a code and engine-reviewer approval.
- Every other cell is FAIL.

### 8.8 Walk-forward (informational)
- Within each family (setup x slice x side mode), pick the (parameter, stop) pair with the highest design daily t. Ties go to the higher mean R.
- Fold 1 trades 2025 with that pick.
- Fold 2 re-picks on 2022-2025 and trades from 2026-01-01 to 2026-10-14.
- The report gives the stitched out-of-sample n, mean R and PF.

---

## 9. Variant count and the multiple-testing bar

| Setup | Parameter values | Stop variants | Side modes | Rule variants |
|---|---|---|---|---|
| S01 | 1 | 3 | 1 (long) | 3 |
| S02 | 2 | 3 | 1 (long) | 6 |
| S03 | 2 | 3 | 1 (long) | 6 |
| S04 | 2 | 3 | 1 (short) | 6 |
| S05 | 2 | 3 | 3 | 18 |
| S06 | 1 | 3 | 3 | 9 |
| S07 | 2 | 3 | 3 | 18 |
| S08 | 2 | 3 | 3 | 18 |
| S09 | 2 | 3 | 3 | 18 |
| S10 | 1 | 3 | 3 | 9 |
| **Total** | | | | **111** |

- **Tested cells:** 111 rule variants x 4 universe-A slices that can PASS (ALL, LARGE, MID, LOW) = **444**.
- **N0 = 4,600.** The lab inventory of 17 Oct counted about 4,600 distinct variants ever tested: the lab's 2,326, about 195 from the tradebot, 1,824 from the S/R labs, 248 from xs rounds 4-6, and about 15 others. This better count replaces the 3,800 estimate.
- **N = 4,600 + 444 = 5,044.**
- **Bar: t >= sqrt(2 ln 5044) = 4.13.** With N0 = 3,800 it would be 4.09.
- **The bar can only rise.** If a later inventory count is higher, the higher N applies.
- **Not counted in N,** because none of them can PASS on its own: universe B, the BTC/ETH extension, per-coin and per-regime cuts, the cost stress, the spot-long sensitivity, and the walk-forward picks.

---

## 10. Deliverables

1. **`out/cells.csv`:** every cell x window (design, holdout, main, extension). It holds all section 8.2 metrics, the control results, and the verdict (PASS, WATCH or FAIL) with the checks that failed.
2. **`out/trades.csv`:** every trade, with these fields: cell id, coin, side, signal/entry/exit dates, E, X, S0, S_eff0 and D. It also records the exit type, gross R, fees in R, funding in R and net R. Each row carries era, TREND, VOL and flags (forced close, fallback data).
3. **Per-setup table:** for each setup, the best design-t cell per side mode plus every PASS and WATCH cell. Columns: n, win %, mean R, PF, max DD in R, design t, holdout mean R, p_mean, top-5 share, big wins and the eras they fell in, time under water, verdict.
4. **Per-coin-class table:** setup x stop variant x class (LARGE, MID, LOW), giving n, mean R, PF, design t and holdout mean R. It also includes the collapsed-coin cut and mean R per coin.
5. **Per-regime table:** for each setup's best cell and every PASS and WATCH cell. It gives n, mean R, win % and big wins per era (A-E, plus X1-X4) and per TREND and TREND x VOL state. As market context, it adds the buy-and-hold return of each class per era.
6. **Equity curves (PNG):** the best design-t cell of each setup and every PASS and WATCH cell, with the random-control band and BTC buy-and-hold.
7. **Owner summary**, one page in plain language:
   - What swing trading is.
   - Which setups made or lost money after costs, in which coin types and eras.
   - Whether anything passed, and what (if anything) goes to paper trading.
   - What 0.5% risk per trade on 175 USDT would have done.
   - The caveats.
8. **Locations:**
   - The full report, charts and CSVs stay on the lab VM in `/opt/lab/research/swing17/out/` (the owner's rule: reports stay on the cloud).
   - The owner summary and headline tables also go into `docs/research/2026-10-17_swing_results.md`.

---

## 11. Data and tools needed, code, checks

### Answer to the owner's "tell me first"
**No paid tool or API key is needed.** Every price input is a free public Binance archive (data.binance.vision), already reachable from the lab VM.

Owner replies of 17 Oct and how they are used:
- **CoinMarketCap key (free plan):** per-coin history only covers the last 12 months, so coin classes stay on the point-in-time Binance volume rank. The global metrics history (2018-2026) is used for the descriptive DOM state (section 7.2). The key is not stored by Claude.
- **Hyperliquid public data (approved):** a separate descriptive study of verifiable top traders' real swing trades runs alongside this one. Its findings go into the report as context only; they cannot change any rule here. An archetype it finds that is not covered by S01-S10 becomes a follow-up EXPLORATORY test.
- **X posts via Claude in Chrome (approved):** context only, if needed.
- Not used: CoinGlass or Coin Metrics (open interest, liquidations).

### Data to fetch (lab VM)
**Spot USDT daily klines, from each coin's first month:**
- **Universe A:** BTC, ETH, BNB, XRP, SOL, LUNA (cut at 2022-05-13), DOGE, LINK, AAVE, ICX, WAVES, ZIL.
- **Universe B extras:** LRC, GTC, ZEC, HBAR, SRM, CELO, ARPA, CVC. Use the perp fallback of 5.3 where needed.
- **Source:** monthly zips up to 2026-09. For 2026-10-01 to 2026-10-15, use daily zips or REST through the lab's BinanceGuard limiter.

**Funding**
- Main source: lab `regimes/funding.pkl` (2021-12 to 2026-10-15).
- Gaps, plus BTC and ETH from 2020-01 to 2021-11: data.binance.vision `futures/um/monthly/fundingRate`.
- Check that the 7 known missing symbol-months (BNX, ICP, TLM) do not touch these coins.

**Ranking file.** Recompute the 130-perp ranking (30-day quote volume before 2022) from `daily.npz` and store it next to the results.

### Code
- New file: `tools/swing_lab.py`.
- Reuse `xs_factor_lab.atr_daily` (Wilder) and the zero-filled `tstats`, or re-implement them exactly as in sections 2.2 and 8.2.
- **Do not reuse `strategy_lab.simulate`.** It uses a simple-mean ATR and flat funding, and it has no stop-entry orders.
- Commands: `regimes` (writes `states.csv` and prints its SHA-256), `run` (all cells and controls), `report`.

### Checks before the report
1. **Synthetic-bar unit tests** for each setup, with hand-computed trades. They must cover:
   - a gap through the stop;
   - a stop and a target in the same bar;
   - a stop-entry bar that also hits the stop;
   - the S03 partial sale;
   - the S01 ratchet;
   - funding at the 00:00 boundary;
   - a delisted coin's forced close.
2. **Causality:** pick 20 random cut dates and re-run on data truncated at each cut. Every trade with a signal before the cut must be identical (its entry, and any exit before the cut).
3. **Blind replication:** a second coder implements S01, S06, S09 and every PASS and WATCH cell from this text alone. The trade lists must match exactly: dates, sides, and fills to 1e-9 relative.
4. **Sanity checks:**
   - Live-bar counts and last live dates for each coin (LUNA, WAVES, SRM, LRC, ICX).
   - No trade on a non-live bar.
   - D > 0 for every trade.
   - Class slippage applied as specified.

### Compute
- Run on the lab VM only, one job at a time. Daily bars for about 21 coins plus the controls should take minutes.
- Nothing runs on the laptop (8 GB of RAM, live bot).

---

## 12. Known limits (stated before results)

- **Bar order is unknown.** Daily OHLC cannot order events inside a bar. The worst-case rules (stop before target; stop checked on the stop-entry bar) bias results downward for the tight-stop setups (S05-S08).
- **Spot is a proxy for perps.** Spot prices with perp funding approximate a perp book. The basis and perp-only liquidation wicks are ignored, and real perp stops can fill worse.
- **Trader rules are second-hand.** They come from summaries, not the books themselves. Details not found in the sources are marked [lab choice] in section 3:
  - S02: base low.
  - S03: base length and tightness.
  - S04: definition of the "crack".
  - S05: stop and target.
  - S08: trend filter.
  - S09: 120-bar cap.
  - S10: exit.
- **Small universe.** There are only 12 + 12 coins. Universe A's picks within each class were made by hand, before any result; universe B checks that choice.
- **Limited history.** The main window covers 4.8 years and one full bear-bull cycle. The 2020-21 alt bull appears only in the BTC/ETH extension.
- **The bar is strict.** A design-window bar of t 4.13 is hard for daily swing trades over 3 years. A real but small edge will most likely show up as WATCH, not PASS.
- **Eras were drawn after viewing market behaviour,** though not strategy results. That is why they are frozen here, before any setup runs.

Appendix (filled by commit 2, before any setup runs)

Readings fixed before commit 2, from the 17 Oct fidelity review; no setup had run. They keep the rule text of §2-§9, and the §11.3 blind replicator follows them. The I codes refer to the tools/swing_lab.py docstring.

- I1: On a stop-entry bar that also touches the stop, the trade exits at the stop x (1 - 2 s_c) (short: x (1 + 2 s_c)), stamped 12:00:00, even when O_e was beyond the stop. The stop rests only from the fill; min(O, stop) in §2.6 applies to a stop resting at an open.
- I2: A fill at the open price is stamped 00:00:00. This includes a stop entry whose bar opens through its level, and a stop or target gapped at the open. A stop entry, stop or target filled inside the bar is stamped 12:00:00; a forced close 23:59:59.
- I3: Funding is charged at 00:00, 08:00 and 16:00 UTC and at every other real settlement of the coin's perp. 1h, 2h and 4h periods occur on SOL, ICX, ZIL, LRC, GTC and CVC. A 00/08/16 time with no real rate takes the default.
- I8: Cost stress (PASS check 5) doubles fees and slippage. Each leg's funding is doubled where it is a cost to the position (long Fund > 0, short Fund < 0) and kept at 1x where it is income.
- I12: A signal needs every value its rule references, also inside an OR. S03 signals therefore start at bar index 137. The §8.3 control uses the same defined bars.
- I13 (§7.3): A state works for a cell when the cell's main-window trades with that signal-bar state have n_eff >= 10 and mean R > 0. A universe-A cell that meets all 7 PASS checks but works in fewer than 2 TREND states, or in fewer than 2 TREND x VOL states, is WATCH if §8.7 holds, else FAIL. 7.3 is recorded as failed.
- I14: More than 7 missing calendar days inside a series is a delisting (CVC has no bars from 2022-12-10 to 2023-05-11). A position open at the last bar before the gap is force-closed at that bar's C with stop-type slippage, stamped 23:59:59 and flagged. No signal is taken on that bar, and the control does the same. Shorter gaps (GTC 2022-02-26..28 and 2022-04-01..02) are kept, and bars are counted by index.
- S10: A week without its Sunday bar completes before the next bar's open, and its exit runs at that open.
- Data notes (builder, before any run): 131 perps were eligible in the 2022 ranking (BTCSTUSDT is #131; AUDIOUSDT is missing from daily.npz); all 20 listed ranks match. ICX spot ends 2026-09-03. GTC and CELO use the perp 1d archive (OHLC identical to daily.npz). CMC btc_dom = 0.0 on 2019-12-20, 2020-02-02 and 2020-05-18..20 is treated as a missing day (extension window only). BTC/ETH funding before 2020-01 uses the default.
- Freeze: swing_lab.py holds FROZEN_STATES_SHA256 = the hash below; run and causality refuse otherwise. Code at the regimes run: tools/swing_lab.py sha256 baa768b7... (commit 0fbcaca).

`states.csv sha256 = ba0ab44eabc0301dd716400287bd71f79281138e3c3710330ef2073067c6d34e`
