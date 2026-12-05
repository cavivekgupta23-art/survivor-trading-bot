"""News catalyst (event-driven, starts in SHADOW mode).

When several fresh headlines are strongly positive about one coin in our universe AND the tape confirms
(price already moving up on a volume surge in the last 15 minutes), buy with a tight stop, a fixed target and
a time exit. It cannot be backtested (no historical headline feed), so it trades on paper inside the live
engine and earns the right to real money through its shadow scorecard.
"""
import time, logging
from . import market as M

log = logging.getLogger("fable.catalyst")
EVENT_DRIVEN = True

DEFAULTS = {
    "min_headlines": 2,        # distinct headlines about the coin in the window
    "min_mean_score": 0.5,     # keyword sentiment, -1..1
    "single_strong": 0.75,     # or one headline at least this strong
    "window_min": 45,          # headline freshness (news is re-read every few minutes)
    "min_move_pct": 1.0,       # price change over the last 15 minutes
    "vol_mult": 2.0,           # last-15m volume vs the previous 2h average
    "stop_pct": 3.0,
    "target_pct": 6.0,
    "max_hours": 12,
    "cooldown_hours": 12,
    # Runner variant (owner 12 Oct 2026, shadow only as "catalyst_runner"): no fixed target; once the high is +runner_after_pct
    # above entry the stop goes to break-even, then trails runner_trail_pct below the high. 0 = the original fixed-target rule.
    "runner_trail_pct": 0.0,
    "runner_after_pct": 6.0,
}


def params(cfg=None):
    p = dict(DEFAULTS)
    if cfg:
        p.update({k: v for k, v in cfg.items() if k in DEFAULTS})
    return p


def min_bars(p):
    return 30


def compute(candles, p):
    return {}


def signal_at(candles, ind, i, p):
    return None


def trail_stop(candles, ind, i, p, side, cur_stop, extreme):
    return cur_stop


def exit_signal(candles, ind, i, p, side, **kw):
    return None


def describe(candles, ind, i):
    return {}


def event_signals(engine, runner):
    """Called right after each news read. Returns a list of signal dicts with 'symbol'."""
    p = runner.params
    news = engine.news.last
    if not news or time.time() * 1000 - news.get("ts", 0) > p["window_min"] * 60 * 1000:
        return []
    cooldown = getattr(runner, "_cooldown", {})
    runner._cooldown = cooldown
    out = []
    for base, d in (news.get("coins") or {}).items():
        sym = base + "USDT"
        if sym not in runner.symbols:
            continue
        strong = d["n"] >= p["min_headlines"] and d["score"] >= p["min_mean_score"]
        single = d.get("max", -1) >= p["single_strong"]
        if not (strong or single):
            continue
        if cooldown.get(sym, 0) > time.time():
            continue
        try:
            k = M.parse_klines(engine.client.spot_klines(sym, "5m", limit=30))
        except Exception as e:
            log.debug("5m klines %s failed: %s", sym, e)
            continue
        if len(k) < 27:
            continue
        last3 = k[-3:]
        prev = k[-27:-3]
        move = (last3[-1]["c"] / last3[0]["o"] - 1) * 100
        v3 = sum(x["v"] for x in last3) / 3
        vprev = sum(x["v"] for x in prev) / len(prev)
        if move < p["min_move_pct"] or vprev <= 0 or v3 < p["vol_mult"] * vprev:
            cooldown[sym] = time.time() + 20 * 60   # re-check the tape in 20 minutes
            engine.store.event("skip", f"[{runner.name}] {sym}: news hot ({d['n']} headlines, score {d['score']:+.2f}) but tape quiet (move {move:+.1f}%, vol x{v3/vprev if vprev else 0:.1f})")
            continue
        cooldown[sym] = time.time() + p["cooldown_hours"] * 3600
        price = engine.prices.get(sym) or last3[-1]["c"]
        runner_rule = p["runner_trail_pct"] > 0
        out.append({"symbol": sym, "side": "long", "stop": price * (1 - p["stop_pct"] / 100),
                    "target": None if runner_rule else price * (1 + p["target_pct"] / 100),
                    "max_hours": p["max_hours"], "atr": None,
                    "reason": f"{d['n']} positive headlines (score {d['score']:+.2f}: {d['titles'][0][:60]}) + tape {move:+.1f}% on {v3/vprev:.1f}x volume"
                              + (f"; runner: break-even + {p['runner_trail_pct']:g}% trail from +{p['runner_after_pct']:g}%" if runner_rule else "")})
    return out


def shadow_trail(p, sp, price):
    """(stop, extreme) for an open shadow trade of the runner variant, or None (fixed-target rule, or a short).
    The stop only ever rises: break-even (+0.2% for fees) and a trail below the highest price seen, both once +runner_after_pct."""
    if not p.get("runner_trail_pct") or sp.get("side") != "long":
        return None
    entry = float(sp["entry"])
    ext = max(float(sp.get("extreme") or entry), float(price))
    stop = float(sp["stop"])
    if ext >= entry * (1 + p["runner_after_pct"] / 100):
        stop = max(stop, entry * 1.002, ext * (1 - p["runner_trail_pct"] / 100))
    return stop, ext
