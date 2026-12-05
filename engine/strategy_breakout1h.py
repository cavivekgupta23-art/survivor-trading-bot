"""Intraday breakout on liquid alts (1h candles): Donchian breakout confirmed by a volume surge,
short-term EMA alignment, ADX, and a daily-trend bias. Long-only (spot). ATR stops, chandelier trail,
time stop for dead trades. Same function interface as strategy_trend so the backtester/engine can run it.
"""
from . import market as M
from .strategy_trend import htf_bias

DEFAULTS = {
    "donchian_entry": 48,     # bars (1h) -> 2 days
    "donchian_exit": 24,
    "ema_fast": 20,
    "ema_slow": 100,
    "adx_len": 14,
    "adx_min": 20,
    "atr_len": 14,
    "atr_stop": 2.5,
    "atr_trail": 3.0,
    "vol_len": 48,
    "vol_mult": 2.0,          # candle volume must exceed vol_mult x average
    "max_hold_bars": 120,     # 5 days without a new high -> exit
    "stagnation_bars": 0,     # >0: exit if the trade is below stagnation_r R after this many bars (frees the slot for a live breakout)
    "stagnation_r": 0.5,
    "max_atr_pct": 6.0,
    "htf_filter": True,
    "htf_fast": 10,
    "htf_slow": 30,
    "allow_long": True,
    "allow_short": False,
    "exit_on_ema_cross": False,
}


def params(cfg=None):
    p = dict(DEFAULTS)
    if cfg:
        p.update({k: v for k, v in cfg.items() if k in DEFAULTS})
    return p


def min_bars(p):
    base = max(p["ema_slow"], p["donchian_entry"], p["vol_len"], p["adx_len"] * 3) + 5
    if p.get("htf_filter"):
        base = max(base, (p["htf_slow"] + 2) * 24)
    return base


def compute(candles, p):
    closes = [c["c"] for c in candles]
    vols = [c["v"] for c in candles]
    ind = {
        "htf": htf_bias(candles, p["htf_fast"], p["htf_slow"]) if p.get("htf_filter") else [0] * len(candles),
        "ema_fast": M.ema(closes, p["ema_fast"]),
        "ema_slow": M.ema(closes, p["ema_slow"]),
        "atr": M.atr(candles, p["atr_len"]),
        "vol_avg": M.sma(vols, p["vol_len"]),
    }
    ind["adx"], ind["pdi"], ind["mdi"] = M.adx(candles, p["adx_len"])
    ind["don_hi"], ind["don_lo"] = M.donchian(candles, p["donchian_entry"])
    ind["exit_hi"], ind["exit_lo"] = M.donchian(candles, p["donchian_exit"])
    return ind


def _ready(ind, i):
    return all(ind[k][i] is not None for k in ("ema_fast", "ema_slow", "atr", "adx", "don_hi", "don_lo", "exit_hi", "exit_lo", "vol_avg"))


def signal_at(candles, ind, i, p):
    if i < 1 or not _ready(ind, i):
        return None
    c = candles[i]
    close = c["c"]
    ef, es, adx, atr_ = ind["ema_fast"][i], ind["ema_slow"][i], ind["adx"][i], ind["atr"][i]
    if atr_ <= 0 or atr_ / close * 100 > p["max_atr_pct"]:
        return None
    bias = ind["htf"][i] if p.get("htf_filter") else 0
    if p.get("htf_filter") and bias == 0:
        return None
    vol_ok = ind["vol_avg"][i] and c["v"] >= p["vol_mult"] * ind["vol_avg"][i]
    if p["allow_long"] and bias >= 0 and close > ind["don_hi"][i] and ef > es and adx >= p["adx_min"] and vol_ok:
        return {"side": "long", "stop": close - p["atr_stop"] * atr_, "atr": atr_, "adx": adx,
                "reason": f"1h breakout > {p['donchian_entry']}-bar high on {c['v']/ind['vol_avg'][i]:.1f}x volume, EMA{p['ema_fast']}>EMA{p['ema_slow']}, ADX {adx:.0f}"}
    if p["allow_short"] and bias <= 0 and close < ind["don_lo"][i] and ef < es and adx >= p["adx_min"] and vol_ok:
        return {"side": "short", "stop": close + p["atr_stop"] * atr_, "atr": atr_, "adx": adx,
                "reason": f"1h breakdown < {p['donchian_entry']}-bar low on volume, ADX {adx:.0f}"}
    return None


def trail_stop(candles, ind, i, p, side, cur_stop, extreme):
    if not _ready(ind, i):
        return cur_stop
    atr_ = ind["atr"][i]
    if side == "long":
        return max(cur_stop, max(extreme - p["atr_trail"] * atr_, ind["exit_lo"][i]))
    return min(cur_stop, min(extreme + p["atr_trail"] * atr_, ind["exit_hi"][i]))


def exit_signal(candles, ind, i, p, side, bars_held=None, bars_since_extreme=None, entry=None, risk_per_unit=None, **kw):
    if bars_since_extreme is not None and bars_since_extreme >= p["max_hold_bars"]:
        return "time stop (no new high)"
    if p.get("stagnation_bars") and bars_held is not None and bars_held >= p["stagnation_bars"] and entry and risk_per_unit:
        close = candles[i]["c"]
        r_now = ((close - entry) if side == "long" else (entry - close)) / risk_per_unit
        if r_now < p.get("stagnation_r", 0.5):
            return f"stagnation exit ({r_now:+.1f}R after {bars_held} bars)"
    if p.get("exit_on_ema_cross") and _ready(ind, i):
        ef, es = ind["ema_fast"][i], ind["ema_slow"][i]
        if side == "long" and ef < es:
            return "EMA cross down"
    return None


def describe(candles, ind, i):
    if not _ready(ind, i):
        return {"trend": "warming up", "adx": None}
    ef, es, adx = ind["ema_fast"][i], ind["ema_slow"][i], ind["adx"][i]
    close = candles[i]["c"]
    trend = ("uptrend" if adx >= 20 else "weak uptrend") if ef > es else ("downtrend" if adx >= 20 else "weak downtrend")
    return {"trend": trend, "adx": round(adx, 1), "breakout_above_pct": round((ind["don_hi"][i] / close - 1) * 100, 2),
            "breakdown_below_pct": round((1 - ind["don_lo"][i] / close) * 100, 2), "atr_pct": round(ind["atr"][i] / close * 100, 2),
            "vol_ratio": round(candles[i]["v"] / ind["vol_avg"][i], 2) if ind["vol_avg"][i] else None}
