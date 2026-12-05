"""Daily cross-sectional 1-day reversal, short side: short the 5 biggest 1-day gainers of the lab's top-30 perps (owner 19 Oct
2026: "Put both these strategies on paper trading for the next 11 days. We analyse on 31st oct and make these live on 1st nov.").
PAPER ONLY: config mode "shadow"; going live is a separate step (owner OK + engine-reviewer). No LLM anywhere in this path.

Lab variant SAT:sl-xs-reversal:xsrev|k=1,m=5|1d|short|stop2.0atr|time|max7 (/opt/lab/research/sl-xs-reversal/xs_bt.py, copied
unchanged to /opt/lab/research/recent/sat/sl-xs-reversal/; the recent-regime short-list). The exact lab rules, all implemented here:
  bars      UTC daily bars of the USDT-M perpetual (the lab sums its 4h perp bars into whole UTC days)
  ranking   at each daily close: every coin in that month's top-30 universe (engine universe "perp_top30") whose bar closed
            at that same time and whose bar k=1 day earlier exists; return = close / close k days ago - 1. At least 20 such
            coins, else nothing that day. The m=5 highest returns are the short bucket; equal returns rank by symbol name.
            A coin with fewer than 268 daily bars is not ranked at all (the lab's L.load() keeps such a coin out of the
            panel: every TradFi perp, all listed since Apr 2026, holds a top-30 slot but is never ranked)
  entry     SHORT each bucket coin that is not already held (one position per coin: a held coin keeps its slot, nobody else
            is moved up); the next bar's open (engine: the perp price at the first scan after the close, ~45-90 s later)
  stop      entry + 2 x ATR14 of the signal bar, ATR14 = simple 14-bar mean of the true range (NOT Wilder); fixed, no trail;
            a bucket coin without an ATR yet keeps its slot but is not traded (lab: simulate skips atr <= 0)
  target    none (the lab's 50R target is never reached)
  time      out at the close of the 7th bar (the entry bar is bar 1) = signal bar close + 7 days; the signal carries
            expires_at (and max_hours to it), so the shadow book closes on the first tick of that UTC day and the same scan
            can short the coin again if it is still in the bucket (the lab re-enters after a time exit, too)
  universe  ranking only inside the universe; open shorts are managed (stop, time) whether or not the coin is still in it
  costs     lab: 0.16% round trip + 0.03%/day funding in R; shadow book: 0.07% slippage per side + 0.2% of notional, no funding
  side      allow_long false (the tested variant is short-only; allow_long true would add longs on the m worst coins)
  capacity  the lab takes every signal: up to 5 new shorts a day, each held up to 7 days (at most 20 open at once in the 6
            months to 14 Oct). The shadow book does the same (it never applies max_positions or the live gate: news mood,
            funding, risk caps); max_positions 5 only caps a LIVE runner, which would then take a subset of the lab's trades
Known differences to the lab (measured on the lab's own data in tools/test_emacross_xsrev.py --parity):
  - entry price: the perp's last price ~1 min after the close (+0.07% paper slippage) instead of the next 4h-bar open; the
    stop is close + 2 ATR of the signal bar (lab: next open + 2 ATR)
  - stops are checked every 30 s tick on the perp last price (lab: the bar's high, a gap fills at the open)
  - a coin whose candles failed to load at the scan is left out of that day's ranking (lab: always complete)
  - a missing 4h bar makes the lab drop that day for the coin (7 'bars' then span 8 days); fapi daily klines have no gap
  - the universe is rebuilt from fapi data (same formula) among contracts listed now; one delisted inside the month is missing
  - sizing (R does not depend on it): risk_pct of equity; when the exchange's minimum lot would need more than 1.2x that
    budget (BTC / ETH perp minimums on a small account) live could not open the trade: the paper book still keeps it,
    sized without the minimum, and logs "live could not open ..." (shadow event) for the 31 Oct review
  - a daily close the engine misses (down from 00:00 to 01:00 UTC, the rank window) is a missed day: no late entry
  - the 268-bar rule is applied on the signal day (causal); the lab applies it on its run day (hindsight), so a coin that
    was younger than 268 bars that day but older by the lab's run is ranked by the lab only (and shifts the bucket)
Note: TradFi perps (all listed since Apr 2026, under 268 bars) hold 10-12 of the top-30 slots since Aug 2026, leaving 18-20
rankable coins: the lab made 1 trade in Aug, 0 in Sep and 19 on 2-8 Oct; a month with 11+ such slots has no trades at all.
Parity 18 Apr-14 Oct 2026 on the lab's own bars (--parity): the lab-rule replay gives the lab's 272 trades exactly (entries,
exit days, R to 1e-9); the engine path matches 272/272 entries and exit days, R within 0.0025; with the causal 268-bar rule
190/272 over the 6 months (ALLO, ARIA, ASTER, BEAT ... were young then), 18/18 since 1 Sep.
"""
import time

DEFAULTS = {
    "k": 1,                   # days in the ranked return
    "m": 5,                   # coins in the bucket
    "atr_len": 14,
    "atr_stop": 2.0,          # fixed stop in ATR14 of the signal bar
    "max_hold_bars": 7,       # time exit at the close of the 7th bar (the entry bar is bar 1)
    "min_coins": 20,          # the lab's MINC: fewer coins with a return on that bar = no trade that day
    "min_listed_bars": 268,   # lab L.load(): a coin with fewer daily bars (WARM 210 + H 48 + 10) is not in the panel at all
    "allow_long": False,
    "allow_short": True,
}


def params(cfg=None):
    p = dict(DEFAULTS)
    if cfg:
        p.update({k: v for k, v in cfg.items() if k in DEFAULTS})
    return p


def min_bars(p):
    return max(p["atr_len"] + p["k"] + 1, p["min_listed_bars"])     # the engine fetches min(1000, min_bars + 60) bars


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
    return {"close": [c["c"] for c in candles], "atr": atr_sma(candles, p["atr_len"])}


def expiry(bar, p, now_ms=None):
    """the lab's time exit: the close of bar max_hold_bars after the signal bar (= the next bar boundary)"""
    step = bar["close_time"] + 1 - bar["t"]
    exp = bar["close_time"] + 1 + p["max_hold_bars"] * step
    now = time.time() * 1000 if now_ms is None else now_ms
    return {"expires_at": int(exp), "max_hours": max(0.01, (exp - now) / 3_600_000)}


def returns(candles_by_sym, i_by_sym, p):
    """{symbol: k-bar return} on the latest closed bar, for every symbol whose bar i opened at that same time and whose bar
    i-k opened exactly k bars earlier (the lab's regular grid: a missing bar there = no return); plus that bar's open time"""
    last = {s: candles_by_sym[s][i] for s, i in i_by_sym.items()
            if s in candles_by_sym and i is not None and 0 <= i < len(candles_by_sym[s])}
    if not last:
        return {}, None
    T = max(c["t"] for c in last.values())
    out = {}
    for s, c in last.items():
        i, k = i_by_sym[s], p["k"]
        if c["t"] != T or i < max(k, p["min_listed_bars"] - 1):
            continue
        step = c["close_time"] + 1 - c["t"]
        prev = candles_by_sym[s][i - k]
        if prev["t"] != T - k * step or not prev["c"] > 0:
            continue
        out[s] = c["c"] / prev["c"] - 1.0
    return out, T


def buckets(rets, p):
    """(short bucket, long bucket): the m highest / m lowest returns, ties by symbol name (the lab's stable argsort over its
    alphabetically sorted columns); empty when fewer than min_coins coins have a return"""
    if len(rets) < p["min_coins"]:
        return [], []
    hi = sorted(rets, key=lambda s: (-rets[s], s))[:p["m"]]
    lo = sorted(rets, key=lambda s: (rets[s], s))[:p["m"]]
    return hi, lo


def signal_at(candles, ind, i, p):
    """Per-symbol signals are not used; see rank_signals."""
    return None


def rank_signals(candles_by_sym, ind_by_sym, i_by_sym, p, open_syms, market_ok=True, now_ms=None):
    """(entries, exits): shorts on the bucket coins not held; no rank exits (only the stop and the 7-day time exit close)"""
    rets, _ = returns(candles_by_sym, i_by_sym, p)
    hi, lo = buckets(rets, p)
    held = set(open_syms)
    entries = []
    for side, group, ok in (("short", hi, p["allow_short"]), ("long", lo, p["allow_long"])):
        if not ok:
            continue
        for rank, s in enumerate(group, 1):
            if s in held:
                continue                                  # held: keeps its slot, nobody moves up (the lab's bucket is fixed)
            i = i_by_sym[s]
            a = ind_by_sym[s]["atr"][i]
            if a is None or not a > 0:
                continue
            bar = candles_by_sym[s][i]
            c, d = bar["c"], p["atr_stop"] * a
            word = "gain" if side == "short" else "loss"
            sig = {"symbol": s, "side": side, "stop": c + d if side == "short" else c - d, "atr": a,
                   "reason": f"1-day reversal: #{rank} biggest {p['k']}d {word} of {len(rets)} ({rets[s] * 100:+.1f}%); "
                             f"stop {p['atr_stop']:g} ATR, out after {p['max_hold_bars']} days"}
            sig.update(expiry(bar, p, now_ms))
            entries.append(sig)
    return entries, []


def trail_stop(candles, ind, i, p, side, cur_stop, extreme):
    return cur_stop                                       # fixed stop: the lab's time-exit variant never trails


def exit_signal(candles, ind, i, p, side, bars_held=0, **kw):
    """time exit backstop for a live position (the shadow book exits on expires_at, exactly on the bar boundary)"""
    return f"held {bars_held} days (max {p['max_hold_bars']})" if bars_held >= p["max_hold_bars"] else None


def describe(candles, ind, i):
    if i is None or i < 1 or ind["atr"][i] is None:
        return {"trend": "warming up"}
    r1 = candles[i]["c"] / candles[i - 1]["c"] - 1 if candles[i - 1]["c"] else 0.0
    return {"trend": f"1d {r1 * 100:+.1f}%", "atr_pct": round(ind["atr"][i] / candles[i]["c"] * 100, 2) if candles[i]["c"] else None}
