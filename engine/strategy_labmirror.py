"""Lab paper mirror (owner 27 Oct 2026: "go live with events short, thursday short ... the safer version").

The lab VM's paper runner (tools/paper_runner.py, /opt/lab/paper, hourly) decides the event shorts (delist_short, upbit_fade,
upbit_fade_add6h, unlock_short, spot_listing_fade) and thursday_short from public data. The laptop task SurvivorBot_LabPaperPull
copies its state.json to data/lab_paper/state.json every 10 min (tools/lab_paper_pull.py). This module turns a lab trade whose
entry time has come into a live signal on the same USDT-M perp: same side (shorts only), the lab's stop rule (stop_atr x ATR14
of the bars closed before the entry: 4h bars, 1h for thursday_short) measured from the live price, and the lab's time exit
(entry_t + hold bars) stored on the position. The lab keeps the paper book; exits here are the engine's own (exchange stop,
software stop, time exit), so a lab outage only stops NEW entries. Deterministic code, no LLM.

Safer version (owner 27 Oct, until the params27 study says otherwise): small risk per trade, low leverage, one try per lab trade
(at most `tries` attempts, `retry_min` apart, within `grace_min` of the lab entry), no entry into a perp whose last funding rate is
below `min_funding` (crowded shorts pay every interval; a price stop does not cap funding), a stale lab file means no entries.
"""
import json, logging, os, time
from . import market as M
from .util import DATA_DIR, interval_ms

log = logging.getLogger("fable.labmirror")
EVENT_DRIVEN = True

DEFAULTS = {
    "strategies": [],          # lab strategy names this runner mirrors
    "state_file": os.path.join("lab_paper", "state.json"),
    "max_file_age_min": 45,    # the pull runs every 10 min
    "max_run_age_min": 100,    # the lab runner writes every hour (state last_run_ms)
    "grace_min": 90,           # enter only within this long after the lab's entry time
    "min_hours_left": 2.0,     # never enter a trade that is about to time out
    "tries": 3,                # attempts per lab trade (a gate / size skip is retried this often)
    "retry_min": 15,
    "stop_atr": 0.0,           # 0 = the lab trade's own stop_atr
    "max_stop_pct": 25.0,      # sanity cap on the stop distance
    "min_funding": -0.0005,    # skip a short when the perp's last funding rate is below this (per funding interval)
    "skip_types": ["fut_delist"],   # Binance settles a delisted perp before the 7-day exit; the research dropped those trades
    "hold_mult": {},           # per lab strategy: the live time exit = hold x this (params27 study 27 Oct: Upbit fades 2x)
}
ATR_TF = {"thursday_short": "1h"}   # every other lab strategy measures ATR14 on 4h bars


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


def load_state(p, now_ms):
    """the pulled lab state, or (None, why) when it is missing, unreadable or stale"""
    path = os.path.join(DATA_DIR, p["state_file"])
    try:
        age = now_ms / 1000 - os.path.getmtime(path)
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError) as e:
        return None, f"lab state unreadable: {e}"
    if not isinstance(st, dict) or not isinstance(st.get("trades"), list):
        return None, "lab state malformed"
    if age > p["max_file_age_min"] * 60:
        return None, f"lab state file {age / 60:.0f} min old (pull task down?)"
    run_age = (now_ms - float(st.get("last_run_ms") or 0)) / 60_000
    if run_age > p["max_run_age_min"]:
        return None, f"lab runner last ran {run_age:.0f} min ago"
    return st, ""


def atr14(bars):
    """the lab's ATR14 (paper_runner.atr14_at): mean true range of the last 14 bars, each against the previous close"""
    if len(bars) < 15:
        return None
    b = bars[-15:]
    return sum(max(b[i]["h"] - b[i]["l"], abs(b[i]["h"] - b[i - 1]["c"]), abs(b[i]["l"] - b[i - 1]["c"])) for i in range(1, 15)) / 14


def entry_atr(client, t):
    """ATR14 at the lab trade's signal bar: the lab's own value once it filled, else the bars closed before the entry"""
    if t.get("atr"):
        return float(t["atr"])
    tf = ATR_TF.get(t["strategy"], "4h")
    step = interval_ms(tf)
    bars = [b for b in M.fetch_klines(client, t["sym"], tf, limit=40, futures=True) if b["t"] + step <= int(t["entry_t"])]
    return atr14(bars)


def candidates(st, p, now_ms, done):
    """lab trades of this runner whose entry has come and is still within the grace window (oldest entry first)"""
    out = []
    for t in st.get("trades") or []:
        if t.get("strategy") not in p["strategies"] or t.get("status") not in ("pending", "open") or t.get("side") != -1:
            continue
        if t.get("id") in done or not str(t.get("sym", "")).endswith("USDT") or t.get("ann_type") in p["skip_types"]:
            continue
        e = int(t.get("entry_t") or 0)
        if not (e <= now_ms < e + p["grace_min"] * 60_000):
            continue
        exp = e + int(int(t.get("hold") or 0) * float(p["hold_mult"].get(t["strategy"], 1.0))) * int(t.get("tf") or 0)
        if (exp - now_ms) / 3_600_000 < p["min_hours_left"]:
            continue
        out.append((e, t, exp))
    return [(t, exp) for _, t, exp in sorted(out, key=lambda x: x[0])]


def event_signals(engine, runner):
    """Called after each news read (every few minutes). Signals carry 'once_key' (the lab trade id): the engine marks it done
    once an entry was placed, so a stopped-out trade is never re-entered while the lab still shows it open."""
    p = runner.params
    now = int(time.time() * 1000)
    st, why = load_state(p, now)
    if st is None:
        if why != getattr(runner, "_last_why", ""):
            log.warning("%s: no entries: %s", runner.name, why)
            runner._last_why = why
        return []
    runner._last_why = ""
    done = set(engine.store.get(f"mirror_done_{runner.name}", []) or [])
    tried = getattr(runner, "_tried", {})
    runner._tried = tried
    if time.time() - engine.fut_prices_ts > 120:
        return []                                       # no fresh perp prices: wait (the engine refreshes them every tick)
    out = []
    for t, exp in candidates(st, p, now, done):
        n, last = tried.get(t["id"], (0, 0.0))
        if n >= p["tries"] or time.time() - last < p["retry_min"] * 60:
            continue
        tried[t["id"]] = (n + 1, time.time())
        sym = t["sym"]
        price = engine.fut_prices.get(sym)
        if not price:
            continue
        try:
            fr = float(engine.client.fut_get("/fapi/v1/premiumIndex", {"symbol": sym}).get("lastFundingRate") or 0)
            if fr < p["min_funding"]:
                engine.store.event("skip", f"[{runner.name}] {sym} short: funding {fr * 100:.3f}% below {p['min_funding'] * 100:.3f}% (shorts pay)")
                continue
            a = entry_atr(engine.client, t)
        except Exception as e:                          # one bad symbol never blocks the others
            log.warning("%s %s: %s", runner.name, sym, e)
            continue
        k = float(p["stop_atr"] or t.get("stop_atr") or 3.0)
        if not a or a <= 0 or not k > 0 or k * a / price * 100 > p["max_stop_pct"]:
            engine.store.event("skip", f"[{runner.name}] {sym} short: no usable ATR or stop over {p['max_stop_pct']:g}% away")
            continue
        hours = (exp - now) / 3_600_000
        out.append({"symbol": sym, "side": "short", "stop": price + k * a, "target": None, "expires_at": exp, "max_hours": hours,
                    "once_key": t["id"],
                    "reason": f"lab {t['strategy']}: {(t.get('ann_title') or 'Thursday 00:00 UTC short')[:90]}; stop {k:g} ATR, out in {hours:.0f} h"})
    return out
