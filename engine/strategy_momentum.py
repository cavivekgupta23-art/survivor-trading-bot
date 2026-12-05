"""Daily cross-sectional momentum rotation on the liquid universe.

Each day (UTC close): rank symbols by N-day return; buy the strongest few that are still above their
short EMA and whose N-day return is positive, while BTC is in an uptrend. Exit when a name drops out of
the top band, closes under its EMA, or hits its ATR stop. Long-only, spot.
"""
from . import market as M

DEFAULTS = {
    "lookback": 30,        # days for the momentum score
    "skip_last": 1,        # ignore the most recent day(s) (short-term reversal)
    "top_n": 3,            # names to hold
    "exit_rank": 8,        # exit when rank falls beyond this
    "ema_len": 20,
    "atr_len": 14,
    "atr_stop": 3.0,
    "atr_trail": 4.0,
    "min_ret": 0.05,       # momentum score must exceed +5%
    "max_ret": 3.0,        # skip parabolic names (+300% in the window)
    "max_atr_pct": 12.0,
    "allow_long": True,
    "allow_short": False,
    "exit_on_ema_cross": True,
}


def params(cfg=None):
    p = dict(DEFAULTS)
    if cfg:
        p.update({k: v for k, v in cfg.items() if k in DEFAULTS})
    return p


def min_bars(p):
    return p["lookback"] + p["skip_last"] + max(p["ema_len"], p["atr_len"] * 2) + 3


def compute(candles, p):
    closes = [c["c"] for c in candles]
    return {"ema": M.ema(closes, p["ema_len"]), "atr": M.atr(candles, p["atr_len"]), "close": closes}


def score(ind, i, p):
    """Momentum score at bar i: return over lookback ending skip_last bars ago."""
    j = i - p["skip_last"]
    k = j - p["lookback"]
    if k < 0 or j < 0:
        return None
    a, b = ind["close"][k], ind["close"][j]
    return b / a - 1.0 if a else None


def signal_at(candles, ind, i, p):
    """Per-symbol signals are not used; see rank_signals."""
    return None


def rank_signals(candles_by_sym, ind_by_sym, i_by_sym, p, open_syms, market_ok=True):
    """Return (entries, exits): entries are signal dicts with 'symbol'; exits are symbols to close."""
    scores = {}
    for s, ind in ind_by_sym.items():
        i = i_by_sym.get(s)
        if i is None or i < min_bars(p):
            continue
        sc = score(ind, i, p)
        if sc is None or ind["ema"][i] is None or ind["atr"][i] is None:
            continue
        scores[s] = sc
    ranked = sorted(scores, key=lambda s: -scores[s])
    rank = {s: r + 1 for r, s in enumerate(ranked)}
    exits = []
    for s in open_syms:
        if s not in rank:
            continue
        i = i_by_sym[s]
        close, ema = candles_by_sym[s][i]["c"], ind_by_sym[s]["ema"][i]
        if rank[s] > p["exit_rank"]:
            exits.append((s, f"momentum rank fell to {rank[s]}"))
        elif p["exit_on_ema_cross"] and close < ema:
            exits.append((s, f"closed under EMA{p['ema_len']}"))
    entries = []
    if not market_ok or not p["allow_long"]:
        return entries, exits
    slots = p["top_n"] - (len(open_syms) - len(exits))
    for s in ranked:
        if slots <= 0:
            break
        if s in open_syms or rank[s] > p["top_n"]:
            continue
        i = i_by_sym[s]
        c = candles_by_sym[s][i]
        ind = ind_by_sym[s]
        sc = scores[s]
        atr_ = ind["atr"][i]
        if sc < p["min_ret"] or sc > p["max_ret"] or c["c"] < ind["ema"][i] or atr_ / c["c"] * 100 > p["max_atr_pct"]:
            continue
        entries.append({"symbol": s, "side": "long", "stop": c["c"] - p["atr_stop"] * atr_, "atr": atr_,
                        "reason": f"momentum rank #{rank[s]}: {sc*100:+.0f}% over {p['lookback']}d, above EMA{p['ema_len']}"})
        slots -= 1
    return entries, exits


def trail_stop(candles, ind, i, p, side, cur_stop, extreme):
    atr_ = ind["atr"][i]
    if atr_ is None:
        return cur_stop
    if side == "long":
        return max(cur_stop, extreme - p["atr_trail"] * atr_)
    return min(cur_stop, extreme + p["atr_trail"] * atr_)


def exit_signal(candles, ind, i, p, side, **kw):
    return None   # exits come from rank_signals


def describe(candles, ind, i):
    if i is None or ind["ema"][i] is None:
        return {"trend": "warming up"}
    return {"trend": "above EMA" if candles[i]["c"] > ind["ema"][i] else "below EMA",
            "atr_pct": round(ind["atr"][i] / candles[i]["c"] * 100, 2) if ind["atr"][i] else None}
