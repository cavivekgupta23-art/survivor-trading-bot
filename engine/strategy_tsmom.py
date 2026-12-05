"""Time-series momentum, daily (owner 10 Oct 2026: live pilot of the strategy lab's best candidate).

Lab variant top30|tsmom|n=30|1d|both|stop2.0atr|trail|max120 (tools/strategy_lab.py, probe tools/strategy_probe.py):
long when a coin's 30-day return turns positive, short when it turns negative; stop 2 ATR, trailed 2 ATR behind the best
price since entry; out after 120 days. Backtest 2022-26 on the monthly top-30 perps after fees, slippage and funding:
+0.12R/trade, PF 1.35, t 2.95 (below the lab's 3.85 bar; paper-watched since 10 Oct). Known differences from the lab:
the engine's universe is the top spot pairs by 24h volume (lab: top 30 perps by 30-day volume), the trail uses today's
Wilder ATR (lab: the entry ATR), entry at the price right after the daily close (lab: the next open).
"""
from . import market as M

DEFAULTS = {
    "lookback": 30,          # days for the return whose sign is traded
    "atr_len": 14,
    "atr_stop": 2.0,
    "atr_trail": 2.0,
    "max_hold_bars": 120,
    "min_history": 210,      # daily bars a coin needs before it can trade (the lab's warm-up; keeps out fresh listings)
    "allow_long": True,
    "allow_short": True,
}


def params(cfg=None):
    p = dict(DEFAULTS)
    if cfg:
        p.update({k: v for k, v in cfg.items() if k in DEFAULTS})
    return p


def min_bars(p):
    return p["min_history"] + 2


def compute(candles, p):
    return {"close": [c["c"] for c in candles], "atr": M.atr(candles, p["atr_len"])}


def _ret(ind, i, p):
    k = i - p["lookback"]
    if k < 0 or not ind["close"][k]:
        return None
    return ind["close"][i] / ind["close"][k] - 1.0


def signal_at(candles, ind, i, p):
    if i < p["min_history"] or ind["atr"][i] is None:
        return None
    now, prev = _ret(ind, i, p), _ret(ind, i - 1, p)
    if now is None or prev is None:
        return None
    c, a = candles[i]["c"], ind["atr"][i]
    why = f"{p['lookback']}d return turned {now * 100:+.1f}% (was {prev * 100:+.1f}%)"
    if now > 0 >= prev and p["allow_long"]:
        return {"side": "long", "stop": c - p["atr_stop"] * a, "atr": a, "reason": "momentum up: " + why}
    if now < 0 <= prev and p["allow_short"]:
        return {"side": "short", "stop": c + p["atr_stop"] * a, "atr": a, "reason": "momentum down: " + why}
    return None


def trail_stop(candles, ind, i, p, side, cur_stop, extreme):
    a = ind["atr"][i]
    if a is None:
        return cur_stop
    if side == "long":
        return max(cur_stop, extreme - p["atr_trail"] * a)
    return min(cur_stop, extreme + p["atr_trail"] * a)


def exit_signal(candles, ind, i, p, side, bars_held=0, **kw):
    return f"held {bars_held} days (max {p['max_hold_bars']})" if bars_held >= p["max_hold_bars"] else None


def describe(candles, ind, i):
    if i is None or ind["atr"][i] is None:
        return {"trend": "warming up"}
    r = _ret(ind, i, DEFAULTS)
    return {"trend": "30d up" if r and r > 0 else "30d down", "ret30_pct": round(r * 100, 1) if r is not None else None,
            "atr_pct": round(ind["atr"][i] / candles[i]["c"] * 100, 2)}
