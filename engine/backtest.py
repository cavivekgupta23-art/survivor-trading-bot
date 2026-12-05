"""Backtester for bar-based strategies (trend 4h, breakout 1h, ...).

Realism at small size: exchange lot steps + minimum notionals, fees, slippage,
stop fills intrabar (gap = fill at open), entries at next candle open.

Run:  python -m engine.backtest --strategy trend --interval 4h --days 900 --symbols BTCUSDT,ETHUSDT [--variants]
      python -m engine.backtest --strategy breakout1h --interval 1h --days 365 --universe alts
"""
import sys, time, json, argparse, os, importlib
from . import market as M, risk as R
from .binance_client import BinanceClient
from .util import ROOT, DATA_DIR, interval_ms

SPOT_FEE = 0.001     # 0.10% taker
FUT_FEE = 0.0005     # 0.05% taker
SLIP = 0.0007        # 0.07% (alts are thinner)

STRATS = {"trend": "engine.strategy_trend", "breakout1h": "engine.strategy_breakout1h", "momentum": "engine.strategy_momentum"}
FILTERS = {}


def load_filters(client, symbols):
    """Exchange lot filters for spot (longs) and futures (shorts)."""
    global FILTERS
    ei = client.spot_exchange_info(symbols)
    fut = {}
    try:
        fi = client.fut_exchange_info()
        fut = {x["symbol"]: {y["filterType"]: y for y in x["filters"]} for x in fi["symbols"]}
    except Exception:
        pass
    for s in ei["symbols"]:
        f = {x["filterType"]: x for x in s["filters"]}
        d = {"long": {"step": float(f["LOT_SIZE"]["stepSize"]), "min_notional": float(f.get("NOTIONAL", {}).get("minNotional", 5)),
                      "min_qty": float(f["LOT_SIZE"]["minQty"])}}
        ff = fut.get(s["symbol"])
        if ff:
            d["short"] = {"step": float(ff["LOT_SIZE"]["stepSize"]), "min_notional": float(ff.get("MIN_NOTIONAL", {}).get("notional", 5)),
                          "min_qty": float(ff["LOT_SIZE"]["minQty"])}
        FILTERS[s["symbol"]] = d
    return FILTERS


def load_data(symbols, days, interval="4h", client=None):
    cache = os.path.join(DATA_DIR, f"bt_cache_{interval}.json")
    data = {}
    if os.path.exists(cache):
        with open(cache) as f:
            data = json.load(f)
    c = client or BinanceClient()
    start = int((time.time() - days * 86400) * 1000)
    changed = False
    for s in symbols:
        key = f"{s}_{interval}_{days}"
        if key in data and data[key] and time.time() * 1000 - data[key][-1]["close_time"] < 2 * interval_ms(interval):
            continue
        print(f"downloading {s} {interval} {days}d ...", file=sys.stderr)
        data[key] = M.fetch_klines_range(c, s, interval, start)
        changed = True
    if changed:
        with open(cache, "w") as f:
            json.dump(data, f)
    return {s: M.closed_candles(data[f"{s}_{interval}_{days}"], interval) for s in symbols if data.get(f"{s}_{interval}_{days}")}


def run(candles_by_sym, S, tp, rp, start_equity=100.0, interval="4h", verbose=False, max_positions=None, market=None, market_params=(20, 60)):
    """market: optional BTC candle list (same interval). Longs are only opened while BTC's daily EMA bias is up."""
    from .strategy_trend import htf_bias
    syms = [s for s in candles_by_sym if len(candles_by_sym[s]) > S.min_bars(tp) + 10]
    mbias = {}
    if market:
        hb = htf_bias(market, market_params[0], market_params[1])
        mbias = {c["t"]: b for c, b in zip(market, hb)}
    if not syms:
        return summarize([], [], start_equity, start_equity, 0.0, 0, 0, interval)
    n = max(len(candles_by_sym[s]) for s in syms)
    # align on the global time axis: pad shorter histories (newer listings) at the front with None
    t0 = min(candles_by_sym[s][0]["t"] for s in syms)
    step = interval_ms(interval)
    n = int((max(candles_by_sym[s][-1]["t"] for s in syms) - t0) // step) + 1
    cs, ind, offset = {}, {}, {}
    for s in syms:
        c = candles_by_sym[s]
        offset[s] = int((c[0]["t"] - t0) // step)
        cs[s] = c
        ind[s] = S.compute(c, tp)
    max_pos = max_positions or rp["max_open_positions"]
    cash = start_equity
    pos, pending, trades, curve = {}, {}, [], []
    peak = start_equity
    max_dd = 0.0
    mb = S.min_bars(tp)

    def local(s, gi):
        li = gi - offset[s]
        return li if 0 <= li < len(cs[s]) else None

    def unreal(gi_prev):
        tot = 0.0
        for q, p in pos.items():
            li = local(q, gi_prev)
            price = cs[q][li]["c"] if li is not None else p["entry"]
            tot += _unreal(p, price)
        return tot

    for gi in range(1, n):
        # 1) pending entries/exits at this bar's open
        for s, act in list(pending.items()):
            li = local(s, gi)
            if li is None:
                pending.pop(s, None)
                continue
            o = cs[s][li]["o"]
            if act["type"] == "enter":
                side = act["side"]
                px = o * (1 + SLIP) if side == "long" else o * (1 - SLIP)
                equity = cash + unreal(gi - 1)
                f = FILTERS.get(s, {}).get(side)
                if f is None:
                    pending.pop(s, None)
                    continue
                sz = R.size_position(equity, px, act["stop"], side, f, rp, leverage=rp["futures_leverage"])
                if "error" in sz:
                    if verbose:
                        print(f"{s} skip {side}: {sz['error']}")
                else:
                    fee = SPOT_FEE if side == "long" else FUT_FEE
                    cost = sz["notional"] * fee
                    cash -= cost
                    if side == "long":
                        cash -= sz["notional"]
                    pos[s] = {"side": side, "qty": sz["qty"], "entry": px, "stop": act["stop"], "t": cs[s][li]["t"],
                              "extreme": px, "fees": cost, "risk": sz["risk_usdt"], "reason": act["reason"], "bars": 0, "since_ext": 0}
            elif act["type"] == "exit" and s in pos:
                cr = [cash]
                _close(pos, s, o, cr, trades, cs[s][li]["t"], act["why"])
                cash = cr[0]
            pending.pop(s, None)
        # 2) stops intrabar
        for s in list(pos):
            li = local(s, gi)
            if li is None:
                continue
            p, c = pos[s], cs[s][li]
            if p["side"] == "long" and c["l"] <= p["stop"]:
                cr = [cash]
                _close(pos, s, min(p["stop"], c["o"]) * (1 - SLIP), cr, trades, c["t"], "stop")
                cash = cr[0]
            elif p["side"] == "short" and c["h"] >= p["stop"]:
                cr = [cash]
                _close(pos, s, max(p["stop"], c["o"]) * (1 + SLIP), cr, trades, c["t"], "stop")
                cash = cr[0]
        # 3) manage + signals on closed bar
        for s in syms:
            li = local(s, gi)
            if li is None or li < mb:
                continue
            c = cs[s][li]
            if s in pos:
                p = pos[s]
                p["bars"] += 1
                if p["side"] == "long":
                    if c["h"] > p["extreme"]:
                        p["extreme"], p["since_ext"] = c["h"], 0
                    else:
                        p["since_ext"] += 1
                else:
                    if c["l"] < p["extreme"]:
                        p["extreme"], p["since_ext"] = c["l"], 0
                    else:
                        p["since_ext"] += 1
                p["stop"] = S.trail_stop(cs[s], ind[s], li, tp, p["side"], p["stop"], p["extreme"])
                try:
                    why = S.exit_signal(cs[s], ind[s], li, tp, p["side"], bars_held=p["bars"], bars_since_extreme=p["since_ext"],
                                        entry=p["entry"], risk_per_unit=(p["risk"] / p["qty"]) if p.get("qty") else None)
                except TypeError:
                    why = S.exit_signal(cs[s], ind[s], li, tp, p["side"])
                if why:
                    pending[s] = {"type": "exit", "why": why}
            else:
                if len(pos) + sum(1 for a in pending.values() if a["type"] == "enter") >= max_pos:
                    continue
                sig = S.signal_at(cs[s], ind[s], li, tp)
                if sig and mbias:
                    mb_ = mbias.get(c["t"], 0)
                    if (sig["side"] == "long" and mb_ < 0) or (sig["side"] == "short" and mb_ > 0):
                        sig = None
                if sig:
                    pending[s] = {"type": "enter", "side": sig["side"], "stop": sig["stop"], "reason": sig["reason"]}
        # 3b) cross-sectional strategies rank the whole universe once per bar
        if hasattr(S, "rank_signals"):
            i_by = {s: local(s, gi) for s in syms}
            i_by = {s: li for s, li in i_by.items() if li is not None and li >= mb}
            open_syms = [s for s in pos if s in i_by]
            t_now = t0 + gi * step
            mok = (mbias.get(t_now, 1) >= 0) if mbias else True
            entries, exits = S.rank_signals(cs, ind, i_by, tp, open_syms, market_ok=mok)
            for s, why in exits:
                if s in pos and s not in pending:
                    pending[s] = {"type": "exit", "why": why}
            room = max_pos - len(pos) - sum(1 for a in pending.values() if a["type"] == "enter")
            for e in entries[:max(0, room)]:
                if e["symbol"] not in pos and e["symbol"] not in pending:
                    pending[e["symbol"]] = {"type": "enter", "side": e["side"], "stop": e["stop"], "reason": e["reason"]}
        equity = cash + unreal(gi)
        peak = max(peak, equity)
        max_dd = max(max_dd, (1 - equity / peak) * 100)
        curve.append((t0 + gi * step, equity))
    equity = cash + unreal(n - 1)
    return summarize(trades, curve, start_equity, equity, max_dd, n, len(pos), interval)


def _unreal(p, price):
    if p["side"] == "long":
        return p["qty"] * price
    return (p["entry"] - price) * p["qty"]


def _close(pos, s, fill, cash_ref, trades, t, why):
    p = pos.pop(s)
    fee_rate = SPOT_FEE if p["side"] == "long" else FUT_FEE
    fee = p["qty"] * fill * fee_rate
    if p["side"] == "long":
        pnl = (fill - p["entry"]) * p["qty"] - fee - p["fees"]
        cash_ref[0] += p["qty"] * fill - fee
    else:
        pnl = (p["entry"] - fill) * p["qty"] - fee - p["fees"]
        cash_ref[0] += pnl + p["fees"]
    trades.append({"sym": s, "side": p["side"], "entry": p["entry"], "exit": fill, "qty": p["qty"], "pnl": pnl,
                   "r": pnl / p["risk"] if p["risk"] else 0.0, "t_in": p["t"], "t_out": t, "why": why, "bars": p.get("bars", 0)})


def summarize(trades, curve, start, end, max_dd, nbars, open_n, interval="4h"):
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    gp = sum(t["pnl"] for t in wins)
    gl = -sum(t["pnl"] for t in losses)
    years = nbars * interval_ms(interval) / 3_600_000 / 24 / 365
    out = {
        "start": start, "end": round(end, 2), "return_pct": round((end / start - 1) * 100, 1),
        "cagr_pct": round(((end / start) ** (1 / years) - 1) * 100, 1) if years > 0 and end > 0 else None,
        "max_dd_pct": round(max_dd, 1), "trades": len(trades), "open_now": open_n,
        "win_rate": round(len(wins) / len(trades) * 100, 1) if trades else None,
        "avg_win_r": round(sum(t["r"] for t in wins) / len(wins), 2) if wins else None,
        "avg_loss_r": round(sum(t["r"] for t in losses) / len(losses), 2) if losses else None,
        "profit_factor": round(gp / gl, 2) if gl else None,
        "expectancy_r": round(sum(t["r"] for t in trades) / len(trades), 3) if trades else None,
        "avg_bars": round(sum(t["bars"] for t in trades) / len(trades), 1) if trades else None,
        "years": round(years, 2),
    }
    by = {}
    for t in trades:
        k = f"{t['sym']}-{t['side']}"
        by.setdefault(k, {"n": 0, "pnl": 0.0, "wins": 0})
        by[k]["n"] += 1
        by[k]["pnl"] += t["pnl"]
        by[k]["wins"] += 1 if t["pnl"] > 0 else 0
    out["by_symbol_side"] = {k: {"n": v["n"], "pnl": round(v["pnl"], 2), "win_rate": round(v["wins"] / v["n"] * 100)} for k, v in by.items()}
    out["_trades"] = trades
    out["_curve"] = curve
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strategy", default="trend", choices=list(STRATS))
    ap.add_argument("--interval", default="4h")
    ap.add_argument("--days", type=int, default=900)
    ap.add_argument("--symbols", default="")
    ap.add_argument("--universe", default="", help="alts | all (dynamic from Binance liquidity)")
    ap.add_argument("--equity", type=float, default=100.0)
    ap.add_argument("--max-positions", type=int, default=0)
    ap.add_argument("--variants", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--only", default="", help="comma list of variant names to run (with --variants)")
    ap.add_argument("--btc-filter", action="store_true", help="only open longs while BTC daily EMA bias is up (as the live breakout1h/momentum runners do)")
    a = ap.parse_args()
    S = importlib.import_module(STRATS[a.strategy])
    client = BinanceClient()
    if a.symbols:
        syms = a.symbols.split(",")
    elif a.universe:
        from .universe import binance_liquid_pairs
        pairs = binance_liquid_pairs(client, 10_000_000, 60)
        majors = {"BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"}
        syms = [p["symbol"] for p in pairs if a.universe == "all" or p["symbol"] not in majors]
    else:
        syms = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"]
    load_filters(client, syms)
    data = load_data(syms, a.days, a.interval, client)
    print(f"{len(data)} symbols with data", file=sys.stderr)
    market = load_data(["BTCUSDT"], a.days, a.interval, client).get("BTCUSDT") if a.btc_filter else None
    cfg = json.load(open(os.path.join(ROOT, "config.json"))) if os.path.exists(os.path.join(ROOT, "config.json")) else {}
    # the live config's params for this strategy (names differ: trend = trend4h, momentum = momentum1d). Before 25 Sep the
    # 'a or b if c else {}' precedence gave every strategy but 'trend' default params, so those backtests ignored config.json.
    live = {"trend": "trend4h", "breakout1h": "breakout1h", "momentum": "momentum1d"}[a.strategy]
    scfg = (cfg.get("strategies", {}).get(live, {}) or {}).get("params") or {}
    tp = S.params(scfg)
    rp = R.params(cfg.get("risk"))
    variants = [("base", {}, {})]
    if a.variants and a.strategy == "breakout1h":
        variants += [("vol1.5", {"vol_mult": 1.5}, {}), ("vol3", {"vol_mult": 3.0}, {}), ("don24", {"donchian_entry": 24, "donchian_exit": 12}, {}),
                     ("don72", {"donchian_entry": 72, "donchian_exit": 36}, {}), ("adx25", {"adx_min": 25}, {}), ("nohtf", {"htf_filter": False}, {}),
                     ("stop2", {"atr_stop": 2.0}, {}), ("trail4", {"atr_trail": 4.0}, {}), ("hold48", {"max_hold_bars": 48}, {}),
                     ("risk1", {}, {"risk_per_trade_pct": 1.0}), ("maxpos5", {}, {"max_open_positions": 5}),
                     ("stag12", {"stagnation_bars": 12}, {}), ("stag24", {"stagnation_bars": 24}, {}), ("stag24_r1", {"stagnation_bars": 24, "stagnation_r": 1.0}, {}),
                     ("stag48", {"stagnation_bars": 48}, {}), ("stag48_r0", {"stagnation_bars": 48, "stagnation_r": 0.0}, {})]
    if a.only:
        keep = set(a.only.split(","))
        variants = [v for v in variants if v[0] in keep]
    for name, tv, rv in variants:
        t2 = dict(tp); t2.update(tv)
        r2 = dict(rp); r2.update(rv)
        res = run(data, S, t2, r2, start_equity=a.equity, interval=a.interval, verbose=a.verbose, max_positions=a.max_positions or None, market=market)
        tr = res.pop("_trades"); res.pop("_curve")
        if a.json:
            print(json.dumps({"variant": name, **{k: v for k, v in res.items() if k != "by_symbol_side"}}))
        else:
            print(f"== {name:10} ret {res['return_pct']:7.1f}%  dd {res['max_dd_pct']:5.1f}%  n {res['trades']:4}  wr {res['win_rate']}  pf {res['profit_factor']}  exp {res['expectancy_r']}R  avg_bars {res['avg_bars']}  cagr {res['cagr_pct']}")
        if name == "base" and not a.json:
            worst = sorted(res["by_symbol_side"].items(), key=lambda kv: kv[1]["pnl"])[:4]
            best = sorted(res["by_symbol_side"].items(), key=lambda kv: -kv[1]["pnl"])[:4]
            print("   best:", ", ".join(f"{k} {v['pnl']:+.1f}" for k, v in best), "| worst:", ", ".join(f"{k} {v['pnl']:+.1f}" for k, v in worst))


if __name__ == "__main__":
    main()
