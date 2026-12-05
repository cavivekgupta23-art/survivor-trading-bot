"""Trend-following strategy: Donchian breakout with EMA regime + ADX strength filter,
ATR initial stop, chandelier/Donchian trailing stop.

Pure functions over candle arrays so the same code runs in backtests and live.
"""
from . import market as M

DEFAULTS = {
    "donchian_entry": 20,
    "donchian_exit": 10,
    "ema_fast": 50,
    "ema_slow": 200,
    "adx_len": 14,
    "adx_min": 20,
    "atr_len": 14,
    "atr_stop": 2.0,
    "atr_trail": 3.0,
    "allow_short": True,
    "allow_long": True,
    "exit_on_ema_cross": False,
    "htf_filter": True,      # only trade in the direction of the daily EMA trend
    "htf_fast": 20,
    "htf_slow": 60,
    "max_atr_pct": 8.0,      # skip entries when 4h ATR is more than this % of price (crash chaos)
}


def params(cfg=None):
    p = dict(DEFAULTS)
    if cfg:
        p.update({k: v for k, v in cfg.items() if k in DEFAULTS})
    return p


def min_bars(p):
    base = max(p["ema_slow"], p["donchian_entry"], p["adx_len"] * 3, p["atr_len"] * 2) + 5
    if p.get("htf_filter"):
        base = max(base, (p["htf_slow"] + 2) * 6)
    return base


def htf_bias(candles, fast, slow):
    """Daily-trend bias per candle (+1 up / -1 down / 0 unknown) using completed UTC days only."""
    days = []          # list of (day_index, last_close)
    day_of = []
    for c in candles:
        d = c["t"] // 86400000
        day_of.append(d)
        if days and days[-1][0] == d:
            days[-1] = (d, c["c"])
        else:
            days.append((d, c["c"]))
    closes = [x[1] for x in days]
    ef, es = M.ema(closes, fast), M.ema(closes, slow)
    pos_of_day = {d: k for k, (d, _) in enumerate(days)}
    out = [0] * len(candles)
    for i, c in enumerate(candles):
        k = pos_of_day[day_of[i]] - 1   # last completed day
        if k >= 0 and ef[k] is not None and es[k] is not None:
            out[i] = 1 if ef[k] > es[k] else -1
    return out


def compute(candles, p):
    closes = [c["c"] for c in candles]
    ind = {
        "htf": htf_bias(candles, p["htf_fast"], p["htf_slow"]) if p.get("htf_filter") else [0] * len(candles),
        "ema_fast": M.ema(closes, p["ema_fast"]),
        "ema_slow": M.ema(closes, p["ema_slow"]),
        "atr": M.atr(candles, p["atr_len"]),
    }
    ind["adx"], ind["pdi"], ind["mdi"] = M.adx(candles, p["adx_len"])
    ind["don_hi"], ind["don_lo"] = M.donchian(candles, p["donchian_entry"])
    ind["exit_hi"], ind["exit_lo"] = M.donchian(candles, p["donchian_exit"])
    return ind


def _ready(ind, i):
    return all(ind[k][i] is not None for k in ("ema_fast", "ema_slow", "atr", "adx", "don_hi", "don_lo", "exit_hi", "exit_lo"))


def signal_at(candles, ind, i, p):
    """Entry signal on closed candle i. Returns dict or None."""
    if i < 1 or not _ready(ind, i):
        return None
    c = candles[i]
    close = c["c"]
    ef, es, adx, atr_ = ind["ema_fast"][i], ind["ema_slow"][i], ind["adx"][i], ind["atr"][i]
    if atr_ <= 0:
        return None
    if atr_ / close * 100 > p["max_atr_pct"]:
        return None
    bias = ind["htf"][i] if p.get("htf_filter") else 0
    if p.get("htf_filter") and bias == 0:
        return None
    if p["allow_long"] and bias >= 0 and close > ind["don_hi"][i] and ef > es and adx >= p["adx_min"]:
        stop = close - p["atr_stop"] * atr_
        return {"side": "long", "stop": stop, "atr": atr_, "adx": adx,
                "reason": f"4h breakout > {p['donchian_entry']}-bar high, EMA{p['ema_fast']}>EMA{p['ema_slow']}, ADX {adx:.0f}"}
    if p["allow_short"] and bias <= 0 and close < ind["don_lo"][i] and ef < es and adx >= p["adx_min"]:
        stop = close + p["atr_stop"] * atr_
        return {"side": "short", "stop": stop, "atr": atr_, "adx": adx,
                "reason": f"4h breakdown < {p['donchian_entry']}-bar low, EMA{p['ema_fast']}<EMA{p['ema_slow']}, ADX {adx:.0f}"}
    return None


def trail_stop(candles, ind, i, p, side, cur_stop, extreme):
    """New stop after closed candle i. `extreme` = highest high (long) / lowest low (short) since entry."""
    if not _ready(ind, i):
        return cur_stop
    atr_ = ind["atr"][i]
    if side == "long":
        cand = max(extreme - p["atr_trail"] * atr_, ind["exit_lo"][i])
        return max(cur_stop, cand)
    else:
        cand = min(extreme + p["atr_trail"] * atr_, ind["exit_hi"][i])
        return min(cur_stop, cand)


def exit_signal(candles, ind, i, p, side):
    """Optional discretionary exit (besides the stop)."""
    if not p.get("exit_on_ema_cross") or not _ready(ind, i):
        return None
    ef, es = ind["ema_fast"][i], ind["ema_slow"][i]
    if side == "long" and ef < es:
        return "EMA cross down"
    if side == "short" and ef > es:
        return "EMA cross up"
    return None


def describe(candles, ind, i):
    """Human summary of the market state at candle i (for the world UI)."""
    if not _ready(ind, i):
        return {"trend": "warming up", "adx": None}
    ef, es, adx = ind["ema_fast"][i], ind["ema_slow"][i], ind["adx"][i]
    close = candles[i]["c"]
    if ef > es:
        trend = "uptrend" if adx >= 20 else "weak uptrend"
    else:
        trend = "downtrend" if adx >= 20 else "weak downtrend"
    dist_hi = (ind["don_hi"][i] / close - 1) * 100
    dist_lo = (1 - ind["don_lo"][i] / close) * 100
    return {"trend": trend, "adx": round(adx, 1), "ema_fast": round(ef, 2), "ema_slow": round(es, 2),
            "breakout_above_pct": round(dist_hi, 2), "breakdown_below_pct": round(dist_lo, 2),
            "atr_pct": round(ind["atr"][i] / close * 100, 2)}
