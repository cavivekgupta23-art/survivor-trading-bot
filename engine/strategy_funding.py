"""Funding-rate fade (event-driven, starts in SHADOW mode).

Perpetual funding far from zero means one side is crowded. When shorts are paying a lot and price still holds
above its 4h EMA, buy the squeeze; when longs are paying a lot and price is below the EMA, short the flush.
Fixed ATR stop, time exit. Checked after each news read (funding rates ride along with the news fetch).
"""
import time, logging
from . import market as M

log = logging.getLogger("fable.funding")
EVENT_DRIVEN = True

DEFAULTS = {
    "neg_extreme": -0.0005,    # per 8h: shorts pay 0.05% -> crowded shorts
    "pos_extreme": 0.0010,     # longs pay 0.10% -> crowded longs
    "ema_len": 20,             # on 4h candles
    "atr_len": 14,
    "atr_stop": 2.0,
    "target_atr": 4.0,
    "max_hours": 72,
    "cooldown_hours": 24,
}


def params(cfg=None):
    p = dict(DEFAULTS)
    if cfg:
        p.update({k: v for k, v in cfg.items() if k in DEFAULTS})
    return p


def min_bars(p):
    return 60


def compute(candles, p):
    closes = [c["c"] for c in candles]
    return {"ema": M.ema(closes, p["ema_len"]), "atr": M.atr(candles, p["atr_len"])}


def signal_at(candles, ind, i, p):
    return None


def trail_stop(candles, ind, i, p, side, cur_stop, extreme):
    return cur_stop


def exit_signal(candles, ind, i, p, side, **kw):
    return None


def describe(candles, ind, i):
    return {}


def event_signals(engine, runner):
    p = runner.params
    funding = (engine.news.last or {}).get("funding") or {}
    cooldown = getattr(runner, "_cooldown", {})
    runner._cooldown = cooldown
    out = []
    for sym, fr in funding.items():
        if sym not in runner.symbols or cooldown.get(sym, 0) > time.time():
            continue
        side = "long" if fr <= p["neg_extreme"] else "short" if fr >= p["pos_extreme"] else None
        if not side:
            continue
        try:
            cs = M.closed_candles(M.parse_klines(engine.client.spot_klines(sym, "4h", limit=80)), "4h")
        except Exception as e:
            log.debug("4h klines %s failed: %s", sym, e)
            continue
        if len(cs) < min_bars(p):
            continue
        ind = compute(cs, p)
        i = len(cs) - 1
        ema, atr_ = ind["ema"][i], ind["atr"][i]
        if ema is None or not atr_:
            continue
        price = engine.prices.get(sym) or cs[i]["c"]
        cooldown[sym] = time.time() + p["cooldown_hours"] * 3600
        if side == "long" and price < ema:
            engine.store.event("skip", f"[funding_fade] {sym}: funding {fr*100:.3f}% but price under EMA{p['ema_len']}")
            continue
        if side == "short" and price > ema:
            engine.store.event("skip", f"[funding_fade] {sym}: funding {fr*100:+.3f}% but price above EMA{p['ema_len']}")
            continue
        stop = price - p["atr_stop"] * atr_ if side == "long" else price + p["atr_stop"] * atr_
        target = price + p["target_atr"] * atr_ if side == "long" else price - p["target_atr"] * atr_
        out.append({"symbol": sym, "side": side, "stop": stop, "target": target, "max_hours": p["max_hours"], "atr": atr_,
                    "reason": f"funding {fr*100:+.3f}%/8h ({'shorts' if side == 'long' else 'longs'} crowded), price {'above' if side == 'long' else 'below'} 4h EMA{p['ema_len']}"})
    return out
