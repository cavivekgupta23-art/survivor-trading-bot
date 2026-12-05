# Swing-trading backtest: results and owner summary (17 Oct 2026)

This is the owner summary (prereg §10 item 7) plus the headline tables. The full report, CSVs and charts stay on the lab VM in `/opt/lab/research/swing17/out/`.

- **Rules:** `docs/research/2026-10-17_swing_prereg.md`, frozen before any result.
- **Commits:** prereg 57892b5, code 0fbcaca, freeze 2e633bb.
- **Hashes:** `tools/swing_lab.py` sha256 e24c7032..., `states.csv` ba0ab44e....
- **Run:** 16 Oct 2026 21:43 UTC on the lab. It produced 76,107 trades in 888 cells.
- **Period:** signals from 1 Jan 2022 to 14 Oct 2026. BTC and ETH also have an extra 2018-2021 check.

**How to read R.** R is the amount risked on a trade (entry minus stop). +0.5R means a trade made, on average, half of what it risked, after fees, slippage and funding. The S01 setup splits each trade into 9 small sub-trades, one per lookback. Each sub-trade risks 1/9 of the amount.

---

## 1. Bottom line

None of the 10 famous swing setups passed the strict test. One setup earned **WATCH**: the Donchian close-channel ensemble (S01), long only, on the large coins.

**What S01 did**
- +0.53R per trade, 2022-2026.
- Profit factor 1.88.
- It beat random entries and buy-and-hold at the same exposure.
- It was positive in all five market eras, including the current AI/adoption era (+0.18R).

**Why it is still only WATCH.** It missed the pass bar: design-period t 3.70 against a bar of 4.13. The independent audit also found that the headline is about 2x too flattering:
- The 6 large coins include the 2023-25 winners SOL and XRP.
- Two episodes carry 62% of the profit: XRP in Nov 2024 and SOL in Oct 2023.
- Measured honestly, day by day, the statistical strength is about t 2, not 4.

**Honest expectation:** about +0.1 to +0.3R per trade. At 0.5% risk that is roughly +2 to +5% a year, or about 4 to 9 USDT a year on 175 USDT, with long flat spells between rare big trends.

**The other nine setups.** They lost money or broke even. The short-term reversal and pullback patterns have no edge on daily crypto bars. The pattern setups were too rare to judge.

**Recommendation:** S01 goes to an engine **shadow (paper) only**. Nothing goes live. As frozen it cannot even be executed on USDT-M perps at 175 USDT, because most of its orders are below Binance's minimum order size.

## 2. What swing trading is, in brief

- **What it is.** You hold a position for days to weeks to catch one swing inside a bigger move. It sits between day trading and position trading.
- **Where it comes from:**
  - Livermore's "pivotal points" (1940), Wyckoff (1930s) and Darvas boxes (1960).
  - Donchian channels and the Turtles (1983): 20/55-day breakouts with a 2N stop.
  - O'Neil's CAN SLIM, with its 7-8% loss cut.
  - Crabel's narrow-range days (1990); Raschke and Connors, *Street Smarts* (1995).
  - Larry Williams, Elder's Triple Screen (1986/93), and modern contest winners Minervini, Kell and Kullamägi.
- **The famous records are survivors, not proof.** They are self-reported or one-year contest results, often leveraged.
- **The research is sober:**
  - Momentum works at 3-12 months, and moves of a week to a month tend to reverse.
  - Technical rules fade out of sample once costs count.
  - In crypto, only trend and breakout rules on liquid coins have out-of-sample support.
  - An independent test of Kullamägi's rules lost 0.13R per trade.
  - The lab's own rounds 1-7 produced 0 passes.

## 3. The ten setups and what happened

**What the table shows**
- **Coins:** universe A, 12 coins. LARGE = BTC, ETH, LUNA, SOL, XRP, BNB. MID = DOGE, LINK, AAVE. LOW = ICX, WAVES, ZIL.
- **Numbers:** mean R per trade from 2022 to 2026, as the range over the 3 stop variants (natural, 8%, 2.5 ATR), with the trades per variant in brackets.
- **Pooling:** two-sided setups count long and short trades together, and parameter values are pooled.

| ID | Setup (what it does) | Who uses it | LARGE | MID | LOW | Verdict |
|---|---|---|---|---|---|---|
| S01 | Buy a close above the last L closes (9 lookbacks, 5-360 d); ratcheting channel-middle stop | Donchian / Turtles; Zarattini-Pagani-Barbon 2025 crypto paper | **+0.46 to +0.53** (~220) | +0.05 to +0.06 (~140) | -0.15 to -0.01 (~65) | **WATCH** on LARGE (and on ALL 12); fails on MID/LOW |
| S02 | Breakout to a 52-week or all-time high with Minervini's Trend Template and a volume surge | O'Neil, Minervini | -0.04 to +0.09 (21-22) | -0.16 to +0.36 (5-9) | -1.06 to -0.54 (2-3) | FAIL: too few signals |
| S03 | Momentum flag: big prior run, tight base, breakout, half sold after 3 days | Kullamägi | -0.23 to +0.63 (12) | -0.26 to -0.16 (4) | -1.05 to -0.86 (2) | FAIL: 9 trades in 4.8 years |
| S04 | Parabolic short: short the first crack after a vertical run | Kullamägi | 1 trade | 0 trades | -0.18 to -0.02 (5) | FAIL: 6 trades in total |
| S05 | Holy Grail: strong trend (ADX > 30), pullback to the 20-day average | Raschke | -0.10 to +0.03 (264-355) | -0.02 to +0.15 (132-182) | -0.11 to +0.04 (109-165) | FAIL: no edge |
| S06 | Turtle Soup Plus One: fade a failed 20-day breakout | Raschke & Connors | -0.38 to +0.08 (146) | -0.47 to -0.03 (94) | -0.64 to -0.07 (72) | FAIL |
| S07 | Smash Day: reversal after a close beyond an N-day extreme | Larry Williams | -0.41 to -0.07 (~550) | -0.27 to -0.04 (~365) | -0.40 to -0.09 (~330) | FAIL: the worst |
| S08 | NR7 or ID/NR4: breakout of a quiet day in the trend direction | Crabel; Raschke & Connors | -0.32 to +0.01 (~1,000) | -0.40 to -0.06 (~580) | -0.13 to +0.01 (~490) | FAIL. Best cell: ID/NR4 long on LARGE, +0.11R, t 2.32, did not beat random entries (p 0.10) |
| S09 | Double bottom or double top | Bulkowski; tested by Lo-Mamaysky-Wang 2000 | -0.35 to -0.22 (8) | 0 trades | 1 trade | FAIL, and effectively untested (see §5) |
| S10 | Triple Screen: weekly trend, daily pullback, stop entry | Elder | -0.02 to +0.16 (302-525) | -0.16 to -0.01 (178-301) | -0.23 to +0.10 (128-237) | FAIL |

**The PASS bar.** A setup needed all of the following:
- A design-period (2022-24) daily t of at least 4.13. This bar accounts for the roughly 5,044 strategy variants the lab has ever tested.
- A positive holdout (2025-26).
- A win against random entries.
- A positive result under doubled costs, without its best coin, and on the check universe.

Result for universe A: 0 PASS, 6 WATCH, 438 FAIL.

## 4. The survivor: S01 Donchian ensemble, long, large coins

### The rules in plain words
Every day at the UTC close, for each coin and for each lookback L of 5, 10, 20, 30, 60, 90, 150, 250 and 360 days:

1. **Buy signal.** Today's close is higher than every close of the previous L days. Buy at the next day's open, with 1/9 of the trade's risk.
2. **Filters.** The coin has been listed for at least 365 days, and its median daily volume over the last 30 days is at least 2 million USDT.
3. **Stop.** The stop is the middle of the highest and lowest close of the last L days, and it only ever moves up. In the headline variant (P) it is also never more than 8% below the entry. The trade exits when the stop is touched, or at the open if the price gaps below it. There is no profit target, and the maximum hold is 365 days.

Only 30% of sub-trades win; the median sub-trade loses 0.78R. The profit comes from a few long trends. Average holds run from 2 days (L = 5) to 78 days (L = 360).

### Results by period (headline cell A|LARGE|S01|ens|P|LONG)
| Window | Trades (n_eff) | Mean R | Profit factor | Daily t |
|---|---|---|---|---|
| Design 2022-24 | 146 | +0.665 | 2.08 | 3.70 (bar 4.13) |
| Holdout 2025 - Oct 2026 | 76 | +0.265 | 1.45 | 1.71 |
| Main 2022-26 | 223 (2,005 sub-trades) | +0.528 | 1.88 | 4.07 |
| BTC/ETH 2018-21 (check only) | 61 | +1.200 | 3.28 | 2.81 |

- **Stop variants.** The natural stop and the 2.5 ATR stop give nearly the same results, +0.46R and +0.49R. In 78% of trades the starting stop is the channel middle, not the 8% stop.
- **Walk-forward.** It picks the same cell in both folds and earns +0.265R out of sample.

### By era (signal date; equal-weight buy-and-hold of the large coins alive at the era start, for context)
| Era | Sub-trades (n_eff) | Mean R | Daily t | Share of profit | Large coins buy-and-hold |
|---|---|---|---|---|---|
| A: 2022 bear (LUNA, FTX) | 47 | +0.23 | 0.99 | 9% | -68% |
| B: 2023 recovery | 52 | +0.61 | 2.40 | 27% | +162% |
| C: spot-ETF era | 38 | +0.55 | 1.55 | 18% | +35% |
| D: US policy boom | 47 | +1.01 | 2.77 | 40% | +151% |
| **E: AI/adoption era (since 10 Oct 2025)** | **39** | **+0.18** | **0.82** | **6%** | **-45%** |

- **The current era.** In era E S01 stayed slightly positive while the large coins fell 45%. That is a weak result: its t of 0.82 is close to noise.
- **Most of the profit came from bull years.** 85% of it came in eras B-D (t 3.9).
- **Big wins (+3R or more)** occurred in all five eras.

### By coin (main window, P stop)
| | BTC | ETH | SOL | XRP | BNB | LUNA |
|---|---|---|---|---|---|---|
| Mean R | +0.43 | +0.34 | +0.87 | +0.80 | +0.30 | -0.28 (collapsed) |
| Share of profit | 16% | 13% | 31% | 30% | 11% | -1% |

- **Without one or two coins.** Leaving out SOL gives +0.45R. Leaving out SOL and XRP gives +0.34R. BTC and ETH alone give +0.39R.
- **The 8 unpicked large coins.** The audit also ran S01 on the 8 coins ranked LARGE in 2022 that universe A did not pick: MATIC, SAND, GALA, SHIB, AVAX, MANA, NEAR and ADA. Each fell 64-100% over the window. On these 8 the result was +0.11R, with a holdout of -0.04R.
- **All 14 large coins together:** +0.29R, holdout +0.11R, era E +0.13R.

### Compared with random entries and with buy-and-hold
- **Random entries.** The control drew 1,000 sets of random entries on the same coins and years, with the same stop size and holding time. They averaged +0.11R; S01 made +0.53R, and not one of the 1,000 sets did as well (p 0.001). S01 also caught 1.9x as many big wins (20.6 against 11.0).
  - The control has no trailing exit, which flatters S01. A stricter time-shift test still gives p 0.011.
- **Buy-and-hold at the same exposure.** On the same coins, held at the same average exposure, it would have made 30.6R against the strategy's 117.5R.
  - About 58R of the 87R gap is simply being more invested during bull eras.
  - About 29R is real timing: sitting out most of the 2022 bear, catching the XRP spike in era D, and staying out of most of the era E fall.
  - Inside eras B and C the strategy did worse than buy-and-hold at the same exposure.

### What 175 USDT at 0.5% risk per trade would have done (1 Jan 2022 to 15 Oct 2026)
| Book | Final USDT | Max drawdown | Longest under water |
|---|---|---|---|
| S01 large coins, booked at exits (frozen report) | 312.6 | -5.7% | n/a |
| **S01 large coins, marked to market daily (audit)** | **296.8** | **-11.9%** (2 Dec 2024 to 15 Apr 2025) | **317 days** |
| S01 on all 14 coins ranked LARGE in 2022 (audit) | 314.0 | -23.8% | n/a |
| S01 on all 12 coins of universe A (audit) | 276.4 | -20.7% | 676 days |
| BTC buy-and-hold, fully invested | 301.6 | -66.9% | 770 days |
| BTC held at the strategy's average exposure (0.13x) | 201.3 | -11.9% | 612 days |
| The 6 large coins (incl. LUNA), equal-weight buy-and-hold | 142.5 | -85.0% | 1,063 days |

- **Year by year** (S01 large coins, marked to market):

  | 2022 | 2023 | 2024 | 2025 | 2026 to 15 Oct |
  |---|---|---|---|---|
  | -5.3% | +25.1% | +31.6% | +3.5% | +5.1% |

  The worst month was -8.4%, in Apr 2024.
- **Exposure.** On average 0.13x of equity was invested, never more than 0.56x. Up to 40 sub-positions were open at once.
- **Higher risk.** At 1% risk the book would have ended at 457 USDT with a -20.5% drawdown; at 2% risk, 873 USDT with -33%. Both figures assume the backtest edge holds, and the audit says it is about half as large.

### Why WATCH and not PASS
- **The one failed check.** It failed only PASS check 1: its design t is 3.70, below the 4.13 bar.
- **The other six checks passed:**
  - Holdout mean +0.27R on 76 trades.
  - Random-entry p 0.001.
  - Still +79.6R without the 5 best trades.
  - Doubled costs: design mean +0.51R.
  - Without the best coin (SOL): +0.45R.
  - Check universe B (BTC, ETH, XRP): +0.52R.
- **The WATCH rules are all met:**
  - Design t at least 2.
  - Positive holdout.
  - Era E positive on 39 trades.
  - Big wins in 5 of 5 eras.
  - p_tail 0.001.
- **The audit says the 3.70 itself is too high (§7).** Measured day by day with open positions marked to market, the design t is 1.87.

## 5. What failed, and why

1. **The short-term patterns have no edge (S05-S08, S10).**
   - They made thousands of trades, and the gross result was near zero or negative even before fees: -0.44R to +0.07R per trade after slippage.
   - Fees took only 0.01-0.04R per trade, so costs are not the main reason. On daily crypto bars these entries show no usable edge: the best design t among them was 2.32 (S08 ID/NR4 long on large coins, +0.11R).
2. **The daily-bar worst-case rule makes tight stops look worse than they are (S06, S07).**
   - **What happened.** With the natural stop, 60% of S06 trades and about 35% of S07 trades were stopped out on their entry day. A daily bar cannot show whether the entry or the stop came first, so the frozen rule counts every such day as a loss.
   - **The hourly-bar check.** The audit re-checked these days on hourly bars:
     - S06 moves from -0.47R to between -0.17R and -0.06R.
     - S07 moves from about -0.37R to between -0.13R and -0.07R.
   - **The verdict does not change.** They are still zero or negative, with no hidden edge. Their strongly negative t (down to -6.9) is mostly this convention; it is not a "trade the opposite" signal.
3. **Chop and weak coins.**
   - Even S01 loses small amounts most of the time and lost in falling, volatile markets (-0.14R).
   - On mid and low-volume coins breakouts mostly failed. S01 made about +0.05R on MID and -0.01 to -0.15R on LOW, with a holdout of -0.87R on LOW.
   - The idea that small coins reverse found no support either: the reversal setups also lost on LOW coins.
4. **Some patterns are too rare to judge (S02, S03, S04, S09).**
   - **S02:** the trend template, the volume surge and "within 5% of the pivot" rarely all hold, giving 21 trades. ETH, SOL, DOGE and LINK never closed above their old all-time high in the window.
   - **S04:** only 10 days in 4.8 years had a +50% three-day run.
   - **S09:** of 390 swing-low pairs, only 12 were within 1.5% of each other. S09 is effectively untested, because of how the pattern was translated into rules. It is not evidence against double bottoms.
5. **Costs matter only at the margin.**
   - For S01, fees cost about 0.03R and funding about 0.04R per sub-trade, out of a gross of about +0.33R (all 12 coins).
   - With doubled costs the design mean on large coins is still +0.51R. With spot costs (0.1% fee, no funding) the main-window mean is +0.55R instead of +0.53R.

## 6. Regime findings (descriptive; no regime is a filter)

- **Eras.** S01 earns in bull years (B-D: +0.73R) and makes little in bear or sideways years (era A +0.23R, era E +0.18R). The 2018-21 check on BTC and ETH agrees:
  - +1.28R in 2019-20 and +1.37R in the 2020-21 bull.
  - It lost in the 2018 bust, on very few trades (n_eff 3).
- **BTC trend x volatility** (main window, S01 large coins, P stop):

  | | CALM | VOLATILE | All |
  |---|---|---|---|
  | **BULL** | +0.70 (72) | +0.46 (51) | +0.60 (124) |
  | **BEAR** | **+1.02** (49) | **-0.14** (50) | +0.44 (99) |

  - **The best state is BEAR-CALM.** BTC is still below its 200-day average, but the market is quiet; these are probably the first breakouts of a new up-move.
  - **The only losing state is BEAR-VOLATILE.** Breakouts in a falling, jumpy market fail.
  - The cell works in 3 of the 4 states, so the one-state cap of §7.3 does not apply.
- **Alt season vs BTC season** (from CoinMarketCap BTC dominance):
  - S01 on large coins does the same in both: +0.46R in ALT season and +0.51R in BTC season.
  - On MID coins it is about +0.06R in both. On LOW coins it is -0.27R in ALT season and -0.02R in BTC season.
  - Other setups show differences in both directions, on small samples. Nothing here suggests a rule.

## 7. Verification

Three independent checks ran after the frozen run, all read-only on its outputs.

**1. Causality (look-ahead check, prereg §11 check 2): PASS.**
- The frozen harness re-ran the strategies on data cut at 20 random dates (111 rules, 20 coins). It found 0 differences.
- A coverage count confirms the check really compared things:
  - 636,685 trades.
  - 132.5 million signal values.
  - 2,205 to 65,095 trades at each cut.
- A deliberately injected 2-day look-ahead was caught (1,957 differences).
- **Not covered:** the 2018-21 extension, the point-in-time quality of the 2022 coin ranking and of the regime labels, and funding, which is not cut. The regime labels only slice results and do not drive signals.

**2. Blind replication (§11 check 3): PASS on everything that affects money, with one label difference.**
- A second coder rebuilt S01, S06 and S09 from the prereg text alone. Both versions produce the same 22,982 trades, with nothing missing on either side.
- Every fill, stop, fee, funding and net R agrees to within 1e-9.
- 19,044 trades match in every field. The other 3,938 (S01, stop variants P and A) differ only in the exit label, "stop" versus "trail", for a stop hit at its unraised starting level.
  - The prereg has no rule for that label, and the main code's labelling is the more consistent one.
  - It changes no R, no count and no verdict.
- **Honest note.** The first blind version differed in funding and net R on some trades, by up to 0.95R on 122 S06 trades with hourly funding. The blind coder had not yet applied the appendix readings: open-fill timestamps, real 1h/2h/4h funding, the cost-stress funding rule and the delisting gap. After those 7 logged changes, everything matched. Main followed the prereg in every case.
- **Other lists.** The cost-stress list and the spot-cost list also match.
- **Possible differences with no cases in this data.** Three were found: an undefined ATR on the signal bar, funding on a missing calendar day, and the S09 live-bar rule.
- All six WATCH cells are S01 cells, so their trades are independently reproduced.

**3. Adversarial audit: the edge is real but weak, about half the headline.**
- **What it confirmed:**
  - It reproduced all 6 WATCH cells exactly, and all 5,931 S01 large-coin trades through an untouched copy of the code.
  - It recomputed 10 S06/S07 losing trades by hand and found no code errors.
  - The rare-pattern counts come from the rules, not from bugs.
- **What it challenged:**
  - **Coin picking.** On all 14 coins ranked LARGE in 2022, the result is +0.29R, not +0.53R (holdout +0.11R).
  - **Statistical strength.** The frozen daily t books each trade on its exit day. That hides the swings of the 10-40 overlapping positions open at the same time.

    | Measure (S01 large coins, P stop) | t |
    |---|---|
    | Frozen method, main window | 4.07 |
    | Frozen method, design window | 3.70 |
    | Exit-day P&L, monthly sums | 2.69 |
    | Marked to market daily | 2.04 |
    | Marked to market, design window | 1.87 |
    | All 14 large coins, marked to market | 1.32 |

    The verdict stands under the frozen rules, but the real evidence is weaker than "3.70" suggests.
  - **Concentration.** Without the top 5 coin-month episodes, the mean is +0.11R.
  - **Sizing.** The positive holdout depends on the frozen equal-risk sizing. With equal money per sub-trade, the holdout falls from +0.27R to +0.06R. Long lookbacks (90 days and more) lost in the holdout.
  - **Executability.** 72% of sub-trade orders are under 5 USDT. Binance USDT-M minimums are 50 USDT notional plus 0.001 BTC (about 82 USDT) for BTCUSDT, and 20 USDT for ETHUSDT. BTC and ETH positions peak at about 45 USDT.
- **Report defects (cosmetic; no number or verdict changes):**
  - The report header shows commit "?" because it was run without the commit options. The commits are listed at the top of this file.
  - The per-setup table can show degenerate cells (n 0, or a single trade with "t 1.00, PF inf") as a setup's "best". The S04 and S09 rows there should be ignored.
  - The auto summary prints the main-window t (4.07) next to the 4.13 bar. The bar applies to the design t (3.70).
  - The "n" column is n_eff.
  - The per-coin table pools LONG, SHORT and BOTH for S05-S10.
  - The lab's copy of the prereg differs from commit 2 only in line endings.
  - The frozen outputs were not edited.

## 8. Recommendation

Per the owner's rules, a WATCH cell may go to an engine **shadow** (paper) only. Nothing goes live without:
- the owner's OK,
- an order code,
- engine-reviewer approval.

No stop or halt rule changes.

**Proposed shadow: `swing_s01`, paper, no orders**
- **Coins.** The frozen cell's coins that still trade: BTC, ETH, SOL, XRP, BNB.
- **Rules.** Exactly §4 above, with stop variant P:
  - 9 lookbacks.
  - Signal at the 00:00 UTC daily close, entry at the next open.
  - Stop = the higher of 8% below the entry and the ratcheting channel middle.
  - Maximum hold 365 days, plus the 2 million USDT liquidity gate.
- **Paper book.** 175 USDT, 0.5% x 1/9 risk per sub-trade.
- **What it logs:**
  - Every sub-trade.
  - The netted position per coin.
  - The open price it assumed against the real open.
  - The funding.
  - Whether each netted order would meet Binance's minimum on perps and on spot.
  - How often it is long the same coin as the live trend4h.
- **Optional second paper book.** The same rules on today's top coins by 30-day volume, chosen point in time. It would measure the coin-picking bias forward. It is exploratory and cannot upgrade the verdict.
- **Review:**
  - A 1-2 day owner review checks the mechanics only.
  - With about 7 sub-trades a week, and profit coming from rare big trends, judging the edge needs many months of paper results.
- **Before any live step:**
  - Solve the minimum-order problem, by netting per coin or using spot.
  - Expect at most a few USDT a year at this account size.

## 9. Caveats

- **The edge is weak.** The honest estimate is +0.1 to +0.3R per sub-trade, not +0.53R, and it rests on a few explosive trends. Long flat spells are normal: the longest time under water was 317 days, and 676 days on all 12 coins.
- **Coin choice.** The large-coin slice was hand-picked with 2022 knowledge and includes the later winners. Universe B's large coins are a subset of A's, so they do not independently confirm the result.
- **Daily bars.** They cannot show the order of events inside a day. The worst-case rule biases the tight-stop setups down.
- **Spot prices as a stand-in for perps.** Spot prices with perp funding stand in for perp trading. Real perp stops can fill worse.
- **Trader rules are second-hand,** and the [lab choice] details are listed in prereg §12.
- **A short history.** 12 + 12 coins over 4.8 years covers one bear-bull cycle; 2020-21 is tested on BTC and ETH only.
- **The random-entry control flatters S01,** because the control has no trailing exit.
- **The money figures are illustrative.** They have no position cap and do not apply exchange minimums.
