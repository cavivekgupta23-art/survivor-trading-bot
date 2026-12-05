"""EMA 50/200 daily crossover, long and short, on the lab's point-in-time top-30 USDT-M perps (owner 19 Oct 2026: "Put both
these strategies on paper trading for the next 11 days. We analyse on 31st oct and make these live on 1st nov."). PAPER ONLY:
config mode "shadow"; going live is a separate step (owner OK + engine-reviewer). No LLM anywhere in this path.

Lab variant top30|ema_cross|f=50,s=200|1d|both|stop3.0atr|trail|max120 (tools/strategy_lab.py f_ema_cross + simulate; the
recent-regime short-list, docs/research/2026-10-19_recent_regime_results.md). The exact lab rules, all implemented here:
  bars      UTC daily bars of the USDT-M perpetual (the lab sums its 4h perp bars into whole UTC days)
  EMAs      ewm(span=n, adjust=False): seeded with the first close of the coin's history, then a*close + (1-a)*prev, a=2/(n+1)
  signal    up = EMA50 > EMA200 at a bar's close; LONG on the bar where up turns true, SHORT where it turns false (equal = down)
  universe  a signal counts only on a bar whose month has the coin in the lab's top 30 (engine universe "perp_top30": top 30
            perps by quote volume of the 30 days before the month's 1st, >= 60 days listed); exits ignore the universe
  warm-up   no signal before bar 210 of the coin's history (lab WARM), and none on a coin with fewer than 268 daily bars
            (the lab's L.load() drops a coin with < WARM + H + 10 = 268 bars from the whole backtest: every TradFi perp, all
            listed since Apr 2026, is in its top 30 but never traded); the engine fetches 1,000 daily bars for the EMAs
  entry     the next bar's open (engine: the perp price at the first scan after the daily close, ~45-90 s later)
  stop      3 x ATR14 at the signal bar, ATR14 = simple 14-bar mean of the true range (NOT Wilder; first TR = high - low)
  trail     the stop stays that same distance (3 x ATR of the SIGNAL bar, fixed for the trade) behind the best price since
            entry, best = max(entry, highs of the bars before the current one) for a long (lows for a short); it never loosens
  exits     only the trail or the time exit: NO target, the opposite cross does NOT close the trade, and every signal on a coin
            that is held is ignored (one position per coin; a signal on the exit bar itself may enter at the next open)
  time      out at the close of the 120th bar (the entry bar is bar 1) = signal bar close + 120 days; the signal carries
            expires_at (and max_hours to it) so the shadow book exits on that bar boundary exactly
  costs     lab: 0.16% round trip + 0.03%/day funding in R; shadow book: 0.07% slippage per side + 0.2% of notional, no funding
Known differences to the lab (measured on the lab's own data in tools/test_emacross_xsrev.py --parity):
  - entry price: the perp's last price ~1 min after the close (+0.07% paper slippage) instead of the next 4h-bar open
  - the stop is set from the signal bar's CLOSE (close -/+ 3 ATR; lab: next open -/+ 3 ATR) and the trail distance is
    |entry - initial stop| (engine passes it as entry_dist, TRAIL_FROM_ENTRY): 3 ATR plus the close-to-fill drift
  - stops are checked every 30 s tick on the perp last price (lab: the daily bar's high/low, a gap fills at the open)
  - EMA history 1,000 bars (lab: since Jan 2022 or the listing): the seed's weight after 1,000 bars is (199/201)^1000 ~ 5e-5
  - the universe is rebuilt from fapi data (same formula) among contracts listed now; one delisted inside the month is missing
  - a missing 4h bar makes the lab drop that day (its 'previous bar' is then two days back); fapi daily klines have no gap
  - sizing (R does not depend on it): risk_pct of equity; when the exchange's minimum lot would need more than 1.2x that
    budget (BTC's 100 USDT perp minimum on a small account) live could not open the trade: the paper book still keeps it,
    sized without the minimum, and logs "live could not open ..." (shadow event) for the 31 Oct review
  - the shadow book takes every signal (it never applies max_positions or the live gate: news mood, funding, risk caps)
  - a daily close the engine misses (down from 00:00 to 01:00 UTC, the rank window) is a missed cross: no late entry
  - the 268-bar rule is applied on the signal day (causal); the lab applies it on its run day (hindsight), so a coin that
    was younger than 268 bars at a signal but older by the lab's run is traded by the lab only
  - the paper book starts empty: the lab's trades still open on 14 Oct (CYS short, 1000PEPE, XRP, WLD long) are not in it;
    only new crosses enter (the lab averaged 4 trades per 30 days, at most 11 open, over the 6 months to 14 Oct)
Parity 18 Apr-14 Oct 2026 on the lab's own bars (--parity): the lab-rule replay gives the lab's 24 trades exactly (entries,
exit days, R to 1e-9); the engine path matches all 24 entries and 18/18 exit days, R within 0.008 (stop from the close +
slippage); with the causal 268-bar rule 23/24 (ARIAUSDT 15 May: under 268 bars that day), 12/12 since 1 Sep.
"""
import time

DEFAULTS = {
    "fast": 50,
    "slow": 200,
    "atr_len": 14,
    "atr_stop": 3.0,          # stop distance in ATR14 of the signal bar; the trail keeps that distance for the whole trade
    "max_hold_bars": 120,     # time exit at the close of the 120th bar (the entry bar is bar 1)
    "min_history": 210,       # lab WARM: no signal before bar 210 of the coin's history
    "min_listed_bars": 268,   # lab L.load(): a coin with fewer daily bars (WARM 210 + H 48 + 10) is not in the backtest at all
    "history_bars": 1000,     # daily bars the engine fetches (EMA200 warm-up; one request, the API maximum)
    "allow_long": True,
    "allow_short": True,
}
TRAIL_FROM_ENTRY = True       # engine: call trail_stop(..., entry_dist=|entry - initial stop|), live and shadow alike


def params(cfg=None):
    p = dict(DEFAULTS)
    if cfg:
        p.update({k: v for k, v in cfg.items() if k in DEFAULTS})
    return p


def min_bars(p):
    return max(p["min_history"] + 2, p["history_bars"] - 60)     # the engine fetches min(1000, min_bars + 60) bars


def ewm(values, n):
    """pandas Series.ewm(span=n, adjust=False).mean(), the lab's ema(): seeded with the first value"""
    a, out, prev = 2.0 / (n + 1), [], None
    for v in values:
        prev = v if prev is None else a * v + (1 - a) * prev
        out.append(prev)
    return out


def atr_sma(candles, n):
    """the lab's ATR: simple n-bar mean of the true range (the first bar's TR is its high - low); None before bar n-1"""
    tr = []
    for i, c in enumerate(candles):
        if i == 0:
            tr.append(c["h"] - c["l"])
        else:
            pc = candles[i - 1]["c"]
            tr.append(max(c["h"] - c["l"], abs(c["h"] - pc), abs(c["l"] - pc)))
    return [sum(tr[i - n + 1:i + 1]) / n if i >= n - 1 else None for i in range(len(tr))]


def compute(candles, p):
    closes = [c["c"] for c in candles]
    ef, es = ewm(closes, p["fast"]), ewm(closes, p["slow"])
    return {"close": closes, "fast": ef, "slow": es, "up": [a > b for a, b in zip(ef, es)], "atr": atr_sma(candles, p["atr_len"])}


def expiry(bar, p, now_ms=None):
    """the lab's time exit: the close of bar max_hold_bars after the signal bar (= the next bar boundary). max_hours is the time
    from now to it: the shadow book sets expires_at = now + max_hours, so it closes on the first tick of that UTC day"""
    step = bar["close_time"] + 1 - bar["t"]
    exp = bar["close_time"] + 1 + p["max_hold_bars"] * step
    now = time.time() * 1000 if now_ms is None else now_ms
    return {"expires_at": int(exp), "max_hours": max(0.01, (exp - now) / 3_600_000)}


def signal_at(candles, ind, i, p, now_ms=None):
    if i < max(1, p["min_history"], p["min_listed_bars"] - 1) or i >= len(candles):
        return None
    a = ind["atr"][i]
    if a is None or not a > 0:
        return None
    up, was = ind["up"][i], ind["up"][i - 1]
    if up and not was and p["allow_long"]:
        side = "long"
    elif was and not up and p["allow_short"]:
        side = "short"
    else:
        return None
    c, d = candles[i]["c"], p["atr_stop"] * a
    sig = {"side": side, "stop": c - d if side == "long" else c + d, "atr": a,
           "reason": f"EMA{p['fast']} crossed {'over' if side == 'long' else 'under'} EMA{p['slow']} "
                     f"({ind['fast'][i]:.6g} vs {ind['slow'][i]:.6g}); stop {p['atr_stop']:g} ATR, trailed, max {p['max_hold_bars']} days"}
    sig.update(expiry(candles[i], p, now_ms))
    return sig


def trail_stop(candles, ind, i, p, side, cur_stop, extreme, entry_dist=None):
    """the stop at entry_dist (the entry's stop distance, fixed) behind the best price since entry; never loosens. Without
    entry_dist (an engine that does not pass it) it falls back to atr_stop x today's ATR, like strategy_tsmom."""
    d = entry_dist if entry_dist and entry_dist > 0 else (p["atr_stop"] * ind["atr"][i] if ind["atr"][i] else None)
    if not d:
        return cur_stop
    return max(cur_stop, extreme - d) if side == "long" else min(cur_stop, extreme + d)


def exit_signal(candles, ind, i, p, side, bars_held=0, **kw):
    """time exit backstop for a live position (the shadow book exits on expires_at, exactly on the bar boundary)"""
    return f"held {bars_held} days (max {p['max_hold_bars']})" if bars_held >= p["max_hold_bars"] else None


def describe(candles, ind, i):
    if i is None or i < 0 or ind["atr"][i] is None:
        return {"trend": "warming up"}
    return {"trend": "EMA50 over EMA200" if ind["up"][i] else "EMA50 under EMA200",
            "atr_pct": round(ind["atr"][i] / candles[i]["c"] * 100, 2) if candles[i]["c"] else None}
