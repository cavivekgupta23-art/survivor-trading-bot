# The Survivor Bot

A rule-based crypto trading system for a very small account. It starts with about 100 USDT on Binance and has one job: **survive first, grow second.** Every decision it makes is visible on a live dashboard drawn as a small house the bot walks around in.

Built by [Vivek Gupta](https://github.com/cavivekgupta23-art) (Chartered Accountant, CFA Level III cleared) with Claude Code. I wrote the rules, the risk limits and the acceptance tests; Claude wrote the code under review.

![The dashboard in paper mode](docs/img/dashboard.png)

| 2D dashboard | 3D view of the same state |
|---|---|
| ![2D dashboard](docs/img/dashboard.png) | ![3D world](docs/img/world3d.png) |

Both screenshots are from this repository running in paper mode on 5 Dec 2026.

## The problem

Most retail trading bots are a strategy with an order button attached. They fail on everything around the strategy: position sizing, stops that stop working when the PC is off, fees and minimum lot sizes that eat a small account, and backtests that were tuned until they looked good.

This project treats those as the main work:

- **Risk is decided before the trade.** Every position has a stop, and its size comes from the stop distance and a per-strategy risk budget.
- **Stops live on the exchange**, so an open position stays protected if the machine running the bot dies.
- **Hard limits sit above the strategies:** a daily loss cap, a cap on total open risk, a maximum number of positions, and a drawdown level at which the bot flattens everything and halts.
- **New ideas trade on paper first.** A strategy runs in shadow mode inside the live engine and has to earn its way to real money.
- **Research is pre-registered.** Rules, costs and pass marks are written down and committed before any result is computed. Most ideas fail, and the failures are published here too.

## What it does

| Part | Behaviour |
|---|---|
| Universe | Every Binance USDT pair above a daily volume floor, with stablecoins, pegged assets and tokenised stocks removed, tagged by sector. Refreshed every few hours. |
| Strategies | Trend following on the majors (Donchian breakout with EMA, ADX and a higher-timeframe filter, long and short). Volume breakout on alts. Momentum rotation. A news-catalyst strategy. EMA cross and one-day reversal on the top perpetuals. Each one is a small module in `engine/strategy_*.py`. |
| Shadow mode | Each strategy is `live`, `shadow` or `off` in `config.json`. Shadow strategies take the same signals on paper inside the same engine, and the dashboard keeps their scorecard. |
| Stops | ATR-based initial stop, then a trailing stop. Live stops are placed on the exchange. Where the exchange rejects a far-away stop order, the engine watches the level itself until the trail comes close enough to place. |
| Risk engine | `engine/risk.py`: position size from stop distance, per-strategy risk budgets, total open risk cap, daily loss cap, drawdown halt, lot-size and minimum-notional rounding. |
| Brokers | `engine/broker.py` has a live Binance broker (spot and USDT-M futures) and a paper broker with the same interface, so the engine code is the same in both modes. |
| Idle cash | Cash that is not in a trade is parked in Binance Simple Earn and redeemed when a trade needs it. An optimiser compares stablecoin rates and only moves when the extra yield clearly beats the conversion cost. |
| News and mood | Fear and Greed plus headline feeds become a mood score. A hostile mood blocks entries against it. A detected exchange or stablecoin shock pauses new entries for a day. Extreme funding rates block the crowded side. |
| Journal | Every position, trade, event and equity reading goes to SQLite (`engine/store.py`). |
| Dashboard | `world/`: a small HTTP server and a browser front end. The 2D pixel house and the Three.js 3D view are both driven by the engine's live state: rooms show what the bot is doing, monitors show the equity curve, positions and news. |

## Backtests

The backtester (`engine/backtest.py`) uses public Binance candles, charges fees and slippage, and respects lot minimums, starting from 100 USDT.

Re-run from this repository on 5 Dec 2026:

```
python -m engine.backtest --strategy trend --days 1500
== base   ret 137.2%   dd 22.9%   n 238   wr 35.7   pf 1.47   exp 0.321R   cagr 23.4
```

That is the 4-hour trend strategy on BTC, ETH, SOL and BNB over about four years: +137% with a 22.9% maximum drawdown, 238 trades, a 36% win rate and a profit factor of 1.47. A low win rate with a positive expectancy is what a trend follower should look like.

Tests on altcoins use today's liquid pairs, which flatters them (survivorship bias), so discount those. Past results are not a promise.

## Research that failed

The `docs/research/` folder holds three studies run in October 2026. Each has a pre-registration file committed before the run and a results file after it.

| Study | What was tested | Verdict |
|---|---|---|
| Swing setups (`2026-10-17_swing_*`) | Ten classic swing-trading setups across coin groups, three stop variants each, judged per frozen market regime | **None of the 10 passed.** One (a Donchian close-channel trend setup, long only, large coins) was rated "watch", and an independent audit found its headline about 2x too flattering |
| Batch 2 (`2026-10-17_batch2_prereg`, `2026-10-18_batch2_results`) | Six new setup families on 662 USDT-M perpetuals (delisted ones included), 2022 to Oct 2026, real fees, slippage and funding, with a random-timing control for every cell | **0 pass, 0 watch, 103 fail** |
| Recent regime (`2026-10-18_recent_regime_prereg`, `2026-10-19_recent_regime_results`) | All 2,376 variants ever tested (6.25 million trades), asking whether "profitable lately" keeps working for the next two months | **No.** 3-month and 6-month winners did no better than random picks. 12-month winners lost about half as much, but still lost |

The code for these is in `tools/` (`strategy_lab.py`, `swing_lab.py`, `batch2_lab.py`, `recent_lab.py`, `xs_factor_lab.py`). Publishing "nothing works reliably" is the point: it is what keeps untested ideas away from real money.

## Run it

Developed and tested on Python 3.14.

```
pip install -r requirements.txt
python run.py
```

With no `.env` file the bot runs in **paper mode** on public market data with a virtual 100 USDT, and serves the dashboard at http://localhost:8787 (3D view at `/3d.html`). No keys are needed.

Other things to try:

```
python -m engine.backtest --strategy trend --days 1500      # the backtest above
python tools/test_disaster_stop.py                          # exchange-side backstop stop checks
python tools/test_emacross_xsrev.py                         # strategy and engine-flow checks
```

Live mode needs a Binance API key in `.env` (see `.env.example`) and `"mode": "live"` in `config.json`. Withdrawals should be off on that key. Trading real money with this code is at your own risk.

## Layout

```
run.py              start the engine, the dashboard server and the optional public tunnel
config.json         mode, universe, strategy parameters and risk limits
engine/
  engine.py         the main loop: scan, signals, entries, stop management, halts, state for the dashboard
  strategy_*.py     one module per strategy
  risk.py           sizing and the portfolio limits
  broker.py         live Binance broker and paper broker behind one interface
  binance_client.py signed REST client
  backtest.py       backtester with fees, slippage and lot minimums
  market.py         candles and indicators in pure Python
  universe.py       which pairs are tradable, and sector tags
  news.py           mood score from headlines, Fear and Greed, funding
  earn.py           idle cash into Simple Earn and back
  store.py          SQLite journal
  extras.py         inert stand-ins for modules that are not in this copy (see below)
world/              dashboard server and the 2D and 3D front ends
tools/              research lab and self-check tests
docs/research/      pre-registrations and results
.github/workflows/  CI: compile everything and run the self-check tests on every push
```

## What is not in this copy

This is a public copy of a larger private repository (450+ commits since September 2026). It contains the trading system: engine, strategies, risk, brokers, backtester, dashboard, research lab and tests. Left out are the exchange-promotion features, the social media worker that posts the bot's journal, day-to-day operations scripts and all runtime data. `engine/extras.py` holds no-op stand-ins so the main loop runs without them. No keys, journals or account data are in this repository or its history.

## How it was built

I am a finance professional, not a career software engineer. I specified behaviour in plain English, set the risk rules, reviewed every change that touched live money and made Claude Code prove changes with tests before they shipped. The house rules for that process: engine changes are small, each one explains its risk, and no stop or halt rule is ever loosened to make a result look better.

## Disclaimer

This is a personal engineering and research project, not investment advice. Crypto trading can lose all the money put into it.

© 2026 Vivek Gupta. The code is shared for review. Please ask before reusing it. The 3D furniture is the Kenney furniture kit (CC0, licence file in `world/public/assets/3d/kit/`). The 3D character is a Mixamo model, included only as part of this app and not for separate reuse.
