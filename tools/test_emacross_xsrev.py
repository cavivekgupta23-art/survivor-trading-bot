"""Checks for the two lab strategies on paper from 19 Oct 2026 (owner: "Put both these strategies on paper trading for the next
11 days. We analyse on 31st oct and make these live on 1st nov."): engine/strategy_emacross.py (emacross1d), engine/strategy_xsrev.py
(xsrev1d) and the engine plumbing they need (perp_top30 universe, entry-distance trail, perp prices, paper-only guard).
    python tools/test_emacross_xsrev.py            # offline: hand-built candles and a fake exchange; light, runs anywhere
    python tools/test_emacross_xsrev.py --parity   # on the lab VM only (/opt/lab/strategy_lab + the frozen trade dumps): replays
                                                   # both modules over the lab's own daily data and compares them with the lab's
                                                   # trades of the last ~180 days; writes parity.json next to this file's folder"""
import json, os, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from engine import strategy_emacross as EMX, strategy_xsrev as XSR       # noqa: E402

DAY = 86_400_000
fails = 0


def check(name, ok, info=""):
    global fails
    fails += 0 if ok else 1
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  ({info})"), flush=True)


def bars(closes, rng=1.0, t0=1_700_000_000_000 // DAY * DAY):
    return [{"t": t0 + i * DAY, "o": c, "h": c + rng, "l": c - rng, "c": c, "v": 1.0, "close_time": t0 + (i + 1) * DAY - 1}
            for i, c in enumerate(closes)]


def ref_ema(xs, n):                                       # independent reference: pandas ewm(span=n, adjust=False)
    a, e, out = 2 / (n + 1), xs[0], []
    for x in xs:
        e = e + a * (x - e)
        out.append(e)
    return out


def ref_atr(cs, i, n=14):
    trs = []
    for j in range(i - n + 1, i + 1):
        h, l, pc = cs[j]["h"], cs[j]["l"], cs[j - 1]["c"] if j else None
        trs.append(h - l if pc is None else max(h - l, abs(h - pc), abs(l - pc)))
    return sum(trs) / n


# ------------------------------------------------------------------------------------------------ offline checks
def test_emacross():
    p = EMX.params()
    closes = [100.0] * 300 + [100.0 + k for k in range(1, 61)] + [160.0 - k for k in range(1, 121)] + [40.0] * 40
    cs = bars(closes)
    ind = EMX.compute(cs, p)
    f, s = ref_ema(closes, 50), ref_ema(closes, 200)
    check("EMAs = pandas ewm(span, adjust=False) seeded with the first close",
          max(abs(a - b) for a, b in zip(f, ind["fast"])) < 1e-9 and max(abs(a - b) for a, b in zip(s, ind["slow"])) < 1e-9)
    up = [a > b for a, b in zip(f, s)]
    flips = {i: ("long" if up[i] else "short") for i in range(1, len(up)) if up[i] != up[i - 1]}
    sig = {i: EMX.signal_at(cs, ind, i, p, now_ms=cs[i]["close_time"] + 60_001) for i in range(len(cs))}   # scanned 1 min after the close
    fired = {i: x["side"] for i, x in sig.items() if x}
    check("signals exactly on the EMA50/EMA200 cross bars (long up, short down); equal EMAs (flat start) count as down",
          fired == flips and list(fired.values()) == ["long", "short"] and min(fired) == 300, (fired, flips))
    i_l, i_s = sorted(fired)
    check("ATR14 = simple mean of the true range (not Wilder)", abs(ind["atr"][i_l] - ref_atr(cs, i_l)) < 1e-12)
    check("stop = signal close -/+ 3 x ATR14 of the signal bar",
          abs(sig[i_l]["stop"] - (cs[i_l]["c"] - 3 * ind["atr"][i_l])) < 1e-9 and abs(sig[i_s]["stop"] - (cs[i_s]["c"] + 3 * ind["atr"][i_s])) < 1e-9)
    check("time exit on the bar boundary: signal close + 120 days; max_hours counts to it",
          sig[i_l]["expires_at"] == cs[i_l]["close_time"] + 1 + 120 * DAY
          and abs(sig[i_l]["max_hours"] - (120 * 24 - 60_000 / 3.6e6)) < 1e-9, sig[i_l])
    young = bars(closes[60:])                             # the same up-cross at bar 240 < 267: the lab never has such a coin
    yi = EMX.compute(young, p)
    yf = {i: x["side"] for i in range(len(young)) for x in [EMX.signal_at(young, yi, i, p)] if x}
    check("no signal on a coin with fewer than 268 daily bars (lab L.load) or before bar 210 (WARM); the later down-cross counts",
          240 not in yf and list(yf.values()) == ["short"] and min(yf) >= 267, yf)
    p2 = EMX.params({"min_listed_bars": 1})
    check("... the up-cross at bar 240 fires once the listing rule is off (the rule is what blocks it)",
          EMX.signal_at(young, yi, 240, p2)["side"] == "long")
    flat = bars([100.0] * 400)
    fi = EMX.compute(flat, p)
    check("flat prices: no signal", not any(EMX.signal_at(flat, fi, i, p) for i in range(len(flat))))
    check("short-only / long-only switches", EMX.signal_at(cs, ind, i_l, EMX.params({"allow_long": False})) is None
          and EMX.signal_at(cs, ind, i_s, EMX.params({"allow_short": False})) is None)
    t = EMX.trail_stop
    check("trail long: entry distance behind the best price, never loosens",
          t(cs, ind, 330, p, "long", 90.0, 110.0, entry_dist=10.0) == 100.0 and t(cs, ind, 330, p, "long", 105.0, 110.0, entry_dist=10.0) == 105.0)
    check("trail short: entry distance above the best low, never loosens",
          t(cs, ind, 400, p, "short", 110.0, 90.0, entry_dist=10.0) == 100.0 and t(cs, ind, 400, p, "short", 95.0, 90.0, entry_dist=10.0) == 95.0)
    check("trail without entry_dist: 3 x today's ATR (strategy_tsmom fallback)",
          abs(t(cs, ind, 330, p, "long", 0.0, 110.0) - (110.0 - 3 * ind["atr"][330])) < 1e-12)
    check("time exit backstop for a live position at 120 bars",
          EMX.exit_signal(cs, ind, 330, p, "long", bars_held=119) is None and EMX.exit_signal(cs, ind, 330, p, "long", bars_held=120))
    check("min_bars makes the engine fetch 1,000 daily bars (EMA warm-up)", min(1000, EMX.min_bars(p) + 60) == 1000)
    check("describe", EMX.describe(cs, ind, len(cs) - 1)["trend"].startswith("EMA50"))


def xs_panel(rets, n=300, t0=1_700_000_000_000 // DAY * DAY):
    """{sym: candles}: flat at 100, the last bar closes at 100 x (1 + ret); range 2 every bar"""
    out = {}
    for s, r in rets.items():
        cs = bars([100.0] * (n - 1) + [100.0 * (1 + r)], rng=1.0, t0=t0)
        out[s] = cs
    return out


def test_xsrev():
    p = XSR.params()
    rets = {f"C{k:02d}USDT": 0.001 * k for k in range(25)}
    rets.update({"C05USDT": 0.30, "C10USDT": 0.20, "C03USDT": 0.20, "C20USDT": 0.15, "C07USDT": 0.10, "C01USDT": 0.09})
    cbs = xs_panel(rets)
    ind = {s: XSR.compute(cs, p) for s, cs in cbs.items()}
    iby = {s: len(cs) - 1 for s, cs in cbs.items()}
    now = cbs["C05USDT"][-1]["close_time"] + 1 + 60_000
    ent, ex = XSR.rank_signals(cbs, ind, iby, p, [], now_ms=now)
    order = [e["symbol"] for e in ent]
    check("short the 5 biggest 1-day gainers, equal returns ranked by symbol name (lab stable argsort)",
          order == ["C05USDT", "C03USDT", "C10USDT", "C20USDT", "C07USDT"] and all(e["side"] == "short" for e in ent) and ex == [], order)
    e0, s0 = ent[0], "C05USDT"
    a = ind[s0]["atr"][iby[s0]]
    check("stop = signal close + 2 x ATR14 (simple mean), fixed", abs(e0["stop"] - (cbs[s0][-1]["c"] + 2 * a)) < 1e-9
          and abs(a - ref_atr(cbs[s0], iby[s0])) < 1e-12 and XSR.trail_stop(None, None, 0, p, "short", 123.0, 50.0) == 123.0)
    check("time exit on the bar boundary: signal close + 7 days", e0["expires_at"] == cbs[s0][-1]["close_time"] + 1 + 7 * DAY)
    ent, _ = XSR.rank_signals(cbs, ind, iby, p, ["C03USDT"], now_ms=now)
    check("a held bucket coin keeps its slot: nobody moves up (C01 6th stays out)",
          [e["symbol"] for e in ent] == ["C05USDT", "C10USDT", "C20USDT", "C07USDT"], [e["symbol"] for e in ent])
    few = {s: i for s, i in list(iby.items())[:19]}
    check("fewer than 20 rankable coins: no trade that day (lab MINC)", XSR.rank_signals(cbs, ind, few, p, [])[0] == [])
    stale = dict(cbs)
    stale["C05USDT"] = cbs["C05USDT"][:-1]                # its last loaded bar is a day old: not on the ranked bar
    si = dict(ind, C05USDT=XSR.compute(stale["C05USDT"], p))
    ent, _ = XSR.rank_signals(stale, si, {s: len(cs) - 1 for s, cs in stale.items()}, p, [])
    check("a coin whose candles are a bar behind is left out of the ranking", "C05USDT" not in [e["symbol"] for e in ent]
          and len(ent) == 5, [e["symbol"] for e in ent])
    gap = dict(cbs)
    g = [dict(c) for c in cbs["C10USDT"]]
    del g[-2]                                             # bar i-1 missing: the lab's grid has no 1-day return there
    gap["C10USDT"] = g
    gi = dict(ind, C10USDT=XSR.compute(g, p))
    ent, _ = XSR.rank_signals(gap, gi, {s: len(cs) - 1 for s, cs in gap.items()}, p, [])
    check("a coin without yesterday's bar has no 1-day return", "C10USDT" not in [e["symbol"] for e in ent])
    yng = dict(cbs)
    yng["C24USDT"] = bars([100.0] * 199 + [200.0], t0=cbs["C05USDT"][-200]["t"])
    yi = dict(ind, C24USDT=XSR.compute(yng["C24USDT"], p))
    ent, _ = XSR.rank_signals(yng, yi, {s: len(cs) - 1 for s, cs in yng.items()}, p, [])
    check("a coin with fewer than 268 daily bars is not ranked (+100% day ignored; lab L.load)",
          "C24USDT" not in [e["symbol"] for e in ent] and [e["symbol"] for e in ent][0] == "C05USDT")
    pl = XSR.params({"allow_long": True})
    ent, _ = XSR.rank_signals(cbs, ind, iby, pl, [])
    longs = [e["symbol"] for e in ent if e["side"] == "long"]
    check("allow_long adds longs on the 5 worst (off in the tested variant)",
          longs == ["C00USDT", "C02USDT", "C04USDT", "C06USDT", "C08USDT"] and len(ent) == 10, longs)
    p1 = XSR.params({"min_listed_bars": 1})
    tiny = dict(cbs)
    tiny["C05USDT"] = bars([100.0] * 9 + [150.0], t0=cbs["C05USDT"][-10]["t"])     # 10 bars: no ATR14 yet
    ti = dict(ind, C05USDT=XSR.compute(tiny["C05USDT"], p1))
    ent, _ = XSR.rank_signals(tiny, ti, {s: len(cs) - 1 for s, cs in tiny.items()}, p1, [])
    check("a bucket coin without an ATR keeps its slot but is not traded (lab: simulate skips atr <= 0)",
          [e["symbol"] for e in ent] == ["C03USDT", "C10USDT", "C20USDT", "C07USDT"], [e["symbol"] for e in ent])
    check("time exit backstop for a live position at 7 bars",
          XSR.exit_signal(None, None, 0, p, "short", bars_held=6) is None and XSR.exit_signal(None, None, 0, p, "short", bars_held=7))
    check("signal_at unused (cross-sectional), min_bars fetches 328 bars", XSR.signal_at([], {}, 0, p) is None
          and min(1000, XSR.min_bars(p) + 60) == 328)


class FakeErr(Exception):
    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.status = status


class FakeFut:
    """exchangeInfo + 4h klines from a dict {symbol: (meta, [(t, close, volume)])}"""

    def __init__(self, book, fail=()):
        self.book, self.fail, self.calls = book, set(fail), []

    def fut_exchange_info(self):
        return {"symbols": [dict(symbol=s, **m) for s, (m, _) in self.book.items()]}

    def fut_klines(self, symbol, interval, limit=500, start=None, end=None):
        self.calls.append((symbol, interval, limit, start))
        if symbol in self.fail:
            raise FakeErr(400 if symbol.startswith("GONE") else 503)
        rows = [r for r in self.book[symbol][1] if r[0] >= start][:limit]
        return [[t, str(c), str(c), str(c), str(c), str(v), t + 14_399_999] for t, c, v in rows]


def test_universe():
    from engine import universe as U
    month = "2026-10"
    ms = U.month_start_ms(month)
    check("month start = 1 Oct 2026 00:00 UTC", ms == 1790812800000, ms)
    H4 = 14_400_000

    def series(vol, start=ms - 400 * DAY, end=ms + 10 * DAY):
        return [(t, 2.0, vol) for t in range(start, end, H4)]
    old = ms - 400 * DAY
    m = lambda **k: dict(dict(quoteAsset="USDT", contractType="PERPETUAL", status="TRADING", onboardDate=old), **k)
    book = {"AAAUSDT": (m(), series(10.0)), "BBBUSDT": (m(), series(30.0)), "SNDKUSDT": (m(contractType="TRADIFI_PERPETUAL"), series(20.0)),
            "BTCUSDT_261225": (m(contractType="CURRENT_QUARTER"), series(99.0)), "USDCUSDT": (m(), series(98.0)),
            "1000XAUTUSDT": (m(), series(97.0)), "NEWUSDT": (m(onboardDate=ms - 59 * DAY), series(96.0, start=ms - 59 * DAY)),
            "OLDUSDT": (m(status="SETTLING"), series(95.0)), "ETHBTC": (m(quoteAsset="BTC"), series(94.0)),
            "LATEUSDT": (m(), [(t, 2.0, 1000.0 if t >= ms else 1.0) for t in range(ms - 400 * DAY, ms + 10 * DAY, H4)]),
            "GONEUSDT": (m(), series(93.0))}
    fc = FakeFut(book, fail={"GONEUSDT"})
    d = U.build_perp_top(fc, month, top=3, pause=0)
    check("lab universe: PERPETUAL + TRADIFI_PERPETUAL, >= 60 days listed, trading, no NOT_CRYPTO bases (digits stripped), no dated "
          "contracts; ranked by sum(volume x close) of the 4h bars in the 30 days before the 1st (bars after it ignored)",
          d["members"] == ["BBBUSDT", "SNDKUSDT", "AAAUSDT"] and d["candidates"] == 5
          and abs(d["info"]["BBBUSDT"]["quote_volume_30d"] - 180 * 30.0 * 2.0) < 1e-6, d)
    check("a contract the exchange no longer knows (HTTP 400) is skipped; one 4h call per candidate for the 30-day window",
          ("GONEUSDT", "4h", 180, ms - 30 * DAY) in fc.calls and len(fc.calls) == 5
          and all(c[1:] == ("4h", 180, ms - 30 * DAY) for c in fc.calls), fc.calls)
    try:
        U.build_perp_top(FakeFut(book, fail={"AAAUSDT"}), month, top=3, pause=0)
        ok = False
    except RuntimeError:
        ok = True
    check("any other failed kline call: no list at all (a missing big coin would shift the whole top 30)", ok)
    try:
        U.build_perp_top(fc, "2099-01", top=3, pause=0)
        ok = False
    except ValueError:
        ok = True
    check("a month that has not started cannot be built", ok)
    tmp = os.path.join(ROOT, "data", "claude_scratch", "test_emacross_xsrev")
    os.makedirs(tmp, exist_ok=True)
    path = os.path.join(tmp, f"perp_top3_{month}.json")
    if os.path.exists(path):
        os.remove(path)                                   # this test's own cache file from an earlier run
    pu = U.PerpTopMonthly(3, cache_dir=tmp, client_factory=lambda: FakeFut(book, fail={"GONEUSDT"}), pause=0)
    first = pu.get(month)
    pu.thread.join(10)
    check("PerpTopMonthly: None while building in the background, then the list; cached to data/perp_top{N}_YYYY-MM.json",
          first is None and pu.get(month) == ["BBBUSDT", "SNDKUSDT", "AAAUSDT"] and os.path.exists(path))
    pu2 = U.PerpTopMonthly(3, cache_dir=tmp, client_factory=lambda: (_ for _ in ()).throw(AssertionError("no build")), pause=0)
    check("a new engine reads the month's cache file, no rebuild", pu2.get(month) == ["BBBUSDT", "SNDKUSDT", "AAAUSDT"] and pu2.thread is None)
    pu3 = U.PerpTopMonthly(3, cache_dir=tmp, client_factory=lambda: FakeFut(book, fail={"AAAUSDT"}), pause=0)
    pu3.get("2026-09")
    pu3.thread.join(10)
    check("a failed build: no list, retried after 10 min (not every tick)", pu3.get("2026-09") is None and pu3.retry_at > time.time() + 500
          and not pu3.thread.is_alive() and "failed" in pu3.last_error)
    os.remove(path)


def test_engine_plumbing():
    from types import SimpleNamespace as NS
    from engine import engine as E
    r = E.Runner("xsrev1d", {"module": "strategy_xsrev", "timeframe": "1d", "universe": "perp_top30", "mode": "live"})
    check("perp_top30 runner: perp, cross-sectional, ranks once per daily close, and live when configured live (owner 27 Oct)",
          r.perp and r.cross and r.bar_close_only and r.mode == "live" and r.members is None and r.leverage == 0)
    rs = E.Runner("emacross1d", {"module": "strategy_emacross", "timeframe": "1d", "universe": "perp_top30", "mode": "shadow"})
    rt = E.Runner("tsmom1d", {"module": "strategy_tsmom", "timeframe": "1d", "universe": "all", "mode": "shadow"})
    check("other runners unchanged (universe 'all': not perp, no members)", not rt.perp and rt.members is None and rt.mode == "shadow")
    cs = bars([100.0] * 300)
    ind = rs.mod.compute(cs, rs.params)
    row = {"side": "long", "stop": 90.0, "risk_usdt": 20.0, "qty": 2.0}
    check("engine trail: TRAIL_FROM_ENTRY modules get entry_dist = risk_usdt / qty (10)", E.Engine._trail(rs, row, cs, ind, 299, 112.0) == 102.0)
    ti = rt.mod.compute(cs, rt.params)
    check("engine trail: other modules called exactly as before (no entry_dist)",
          E.Engine._trail(rt, row, cs, ti, 299, 112.0) == rt.mod.trail_stop(cs, ti, 299, rt.params, "long", 90.0, 112.0))
    fake = NS(runners={"xsrev1d": r, "tsmom1d": rt}, fut_prices={"ZECUSDT": 2.0, "BTCUSDT": 101.0}, prices={"BTCUSDT": 100.0},
              all_prices={"ETHUSDT": 3.0})
    px = lambda sp: E.Engine._shadow_px(fake, sp)
    check("shadow price: perp last price for perp_top30 runners, spot (then all spot) for the others",
          px({"strategy": "xsrev1d", "symbol": "BTCUSDT"}) == 101.0 and px({"strategy": "xsrev1d", "symbol": "ETHUSDT"}) is None
          and px({"strategy": "tsmom1d", "symbol": "BTCUSDT"}) == 100.0 and px({"strategy": "tsmom1d", "symbol": "ETHUSDT"}) == 3.0
          and px({"strategy": "gone", "symbol": "BTCUSDT"}) == 100.0)

    class Uni:
        def __init__(self, lists):
            self.lists, self.asked = lists, []

        def get(self, month):
            self.asked.append(month)
            return self.lists.get(month)
    store = NS(open_shadow=lambda: [{"strategy": "xsrev1d", "symbol": "OLDUSDT"}, {"strategy": "x", "symbol": "ZZZUSDT"}],
               open_positions=lambda: [])
    uni = Uni({"2026-10": ["BTCUSDT", "ETHUSDT"]})
    fake = NS(perp_unis={30: uni}, store=store)
    oct31, nov1 = 1793404800000, 1793491200000
    ok = E.Engine._perp_symbols(fake, r, oct31, nov1 + 60_000)
    check("perp symbols: members of the BAR's month (31 Oct bar scanned on 1 Nov uses October) + what the runner holds; the "
          "current month is requested so it is built ahead", ok and r.members == {"BTCUSDT", "ETHUSDT"} and r.members_month == "2026-10"
          and r.symbols == ["BTCUSDT", "ETHUSDT", "OLDUSDT"] and uni.asked == ["2026-10", "2026-11"], (r.symbols, uni.asked))
    ok = E.Engine._perp_symbols(fake, r, nov1, nov1 + DAY + 60_000)
    check("perp symbols: the next month's bar waits (False) while its list is not built", ok is False and r.members_month == "2026-10")

    added, events = [], []
    rp = E.R.params({"min_trade_usdt": 6.0, "risk_stretch": 1.2, "max_position_pct": 60.0})
    rp["futures_leverage"] = 3
    btc_fut = {"step": 0.001, "min_notional": 100.0, "min_qty": 0.001}
    shadow_eng = NS(snap={"equity": 300.0}, rp=rp, broker=NS(filt=lambda s, v: btc_fut if v == "fut" else None),
                    store=NS(add_shadow=added.append, event=lambda kind, text, *a: events.append((kind, text))),
                    set_activity=lambda *a, **k: None)
    r.risk_pct = 0.25
    t_now = time.time() * 1000
    sig = {"side": "short", "stop": 63_000.0, "reason": "test", "expires_at": int(t_now + 7 * DAY), "max_hours": 7 * 24.0}
    sp = E.Engine.open_shadow(shadow_eng, r, "BTCUSDT", sig, 60_000.0)
    check("perp paper book keeps a lab signal live could not size (BTC 100 USDT minimum): risk budget, no minimum, event logged",
          sp is not None and added and abs(sp["risk_usdt"] - 0.75) < 0.02 and sp["qty"] == 0.00025 and sp["entry"] == 60_000.0 * (1 - 0.0007)
          and abs(sp["expires_at"] - sig["expires_at"]) < 5_000 and events and "live could not open" in events[0][1], (sp, events))
    added.clear(), events.clear()
    rt.risk_pct = 0.25
    check("other runners unchanged: an unsizable shadow is still dropped silently",
          E.Engine.open_shadow(shadow_eng, rt, "BTCUSDT", sig, 60_000.0) is None and not added and not events)


def test_engine_flow():
    """the engine thread's own path at a daily close, with a real Store (scratch sqlite), a fake futures client and a fake clock:
    maybe_scan -> scan -> try_enter -> open_shadow, then check_shadow (stop, bar-boundary time exit) and manage_shadow (trail)"""
    import threading
    from types import SimpleNamespace as NS
    from engine import engine as E, store as ST
    tmp = os.path.join(ROOT, "data", "claude_scratch", "test_emacross_xsrev")
    os.makedirs(tmp, exist_ok=True)
    db = os.path.join(tmp, "flow.db")
    if os.path.exists(db):
        os.remove(db)                                     # this test's own scratch journal from an earlier run
    D = 1789862400000                                     # 20 Sep 2026 00:00 UTC: the bar that closes at the first scan
    clock = {"now": D + DAY + 50_000}
    series = {}
    rets = {f"C{k:02d}USDT": 0.001 * k for k in range(25)}
    rets.update({"C05USDT": 0.30, "C10USDT": 0.20, "C03USDT": 0.20, "C20USDT": 0.15, "C07USDT": 0.10, "EMXUSDT": 0.01})
    for s, r in rets.items():                             # EMX flat at 100, then +1%: its EMA50 crosses over; the others were
        base = [90.0 if (s != "EMXUSDT" and i < 700) else 100.0 for i in range(999)]       # already in an uptrend: no cross
        series[s] = [[D - (999 - i) * DAY, c, c + 1, c - 1, c] for i, c in enumerate(base)] + [[D, 100.0, 100 * (1 + r) + 1, 99.0, 100 * (1 + r)]]
        series[s].append([D + DAY, 100 * (1 + r), 111.0 if s == "EMXUSDT" else 100 * (1 + r) + 1, 99.0, 110.0 if s == "EMXUSDT" else 100 * (1 + r)])

    class Kl:
        def fut_klines(self, symbol, interval, limit=500, start=None, end=None):
            rows = [x for x in series[symbol] if x[0] + DAY <= clock["now"] and (end is None or x[0] <= end)][-limit:]
            return [[t, str(o), str(h), str(l), str(c), "1", t + DAY - 1] for t, o, h, l, c in rows]

        def spot_klines(self, *a, **k):
            raise AssertionError("a perp runner must not ask for spot candles")

    class Uni:
        def get(self, month):
            return sorted(series) if month in ("2026-09", "2026-10") else None
    saved = (E.now_ms, EMX.time, XSR.time)
    E.now_ms = lambda: clock["now"]
    EMX.time = XSR.time = NS(time=lambda: clock["now"] / 1000)
    try:
        cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
        ra, rb = E.Runner("emacross1d", cfg["strategies"]["emacross1d"]), E.Runner("xsrev1d", cfg["strategies"]["xsrev1d"])
        rp = E.R.params(cfg["risk"])
        eng = E.Engine.__new__(E.Engine)
        eng.__dict__.update(cfg={"engine": {"scan_delay_sec": 45, "rank_window_sec": 3600}}, store=ST.Store(db), lock=threading.RLock(),
                            activity={}, btc_bias=0, prices={}, all_prices={}, shadow_mark_retry={}, snap={"equity": 300.0}, rp=rp,
                            mode="paper", errors=[], perp_unis={30: Uni()}, client=Kl(), runners={"emacross1d": ra, "xsrev1d": rb},
                            broker=NS(filt=lambda s, v: None, sync=lambda *a, **k: eng.snap),
                            fut_prices={s: x[-2][4] for s, x in series.items()}, fut_prices_ts=time.time())
        eng.maybe_scan(rb)
        eng.maybe_scan(ra)
        eng.maybe_scan(rb)                                # a second scan of the same bar enters nothing more
        op = eng.store.open_shadow()
        b = sorted((p for p in op if p["strategy"] == "xsrev1d"), key=lambda p: p["symbol"])
        a = [p for p in op if p["strategy"] == "emacross1d"]
        exp_b = D + DAY + 7 * DAY
        check("engine flow: xsrev1d opens 5 paper shorts on the top-5 gainers at the perp price, stop close + 2 ATR, expiry on the "
              "bar boundary 7 days on; emacross1d opens 1 paper long on the cross",
              [p["symbol"] for p in b] == ["C03USDT", "C05USDT", "C07USDT", "C10USDT", "C20USDT"] and all(p["side"] == "short" for p in b)
              and all(abs(p["expires_at"] - exp_b) < 5 for p in b) and abs(b[1]["entry"] - 130.0 * (1 - 0.0007)) < 1e-9
              and abs(b[1]["stop"] - (130.0 + 2 * (13 * 2 + 32) / 14)) < 1e-9
              and len(a) == 1 and a[0]["symbol"] == "EMXUSDT" and a[0]["side"] == "long" and abs(a[0]["stop"] - (101.0 - 3 * 29 / 14)) < 1e-9
              and abs(a[0]["expires_at"] - (D + DAY + 120 * DAY)) < 5, [(p["strategy"], p["symbol"], p["stop"], p["expires_at"]) for p in op])
        eng.fut_prices["C05USDT"] = 139.0                 # through its stop (138.29)
        eng.check_shadow()
        closed = {p["symbol"] for p in eng.store.open_shadow()}
        check("engine flow: check_shadow stops a paper short on the perp price", "C05USDT" not in closed and len(closed) == 5)
        clock["now"] = D + 2 * DAY + 50_000               # next daily close: the trail moves on the new bar's high
        eng.fut_prices["EMXUSDT"] = 110.0
        eng.maybe_scan(ra)
        a2 = [p for p in eng.store.open_shadow() if p["strategy"] == "emacross1d"][0]
        dist = a[0]["risk_usdt"] / a[0]["qty"]
        check("engine flow: manage_shadow trails emacross1d at the entry distance behind the new high (111 - |entry - stop|)",
              abs(a2["stop"] - (111.0 - dist)) < 1e-9 and a2["extreme"] == 111.0 and abs(dist - (101.0 * 1.0007 - (101.0 - 3 * 29 / 14))) < 1e-9,
              (a2, dist))
        clock["now"] = exp_b + 10_000                     # the first tick of the 7th day after entry
        eng.check_shadow()
        rest = eng.store.open_shadow()
        check("engine flow: the other 4 shorts close on the bar boundary as 'time exit'; the 120-day long stays",
              [p["symbol"] for p in rest] == ["EMXUSDT"] and eng.store.shadow_stats("xsrev1d")["trades"] == 5, rest)
        rows = eng.store.db.execute("SELECT symbol, why_closed FROM shadow WHERE status='closed' ORDER BY symbol").fetchall()
        check("engine flow: closed reasons", [tuple(r) for r in rows] == [("C03USDT", "time exit"), ("C05USDT", "stop"), ("C07USDT", "time exit"),
                                                                           ("C10USDT", "time exit"), ("C20USDT", "time exit")], [tuple(r) for r in rows])
        eng.store.db.close()
    finally:
        E.now_ms, EMX.time, XSR.time = saved
    os.remove(db)


# ------------------------------------------------------------------------------------------------ lab parity (lab VM only)
VA = "top30|ema_cross|f=50,s=200|1d|both|stop3.0atr|trail|max120"
VB = "xsrev|k=1,m=5|1d|short|stop2.0atr|time|max7"
COST, FUND, SLIP, FEE = 0.0016, 0.0003, 0.0007, 0.002
CUT_END = 1792022399999                                  # 14 Oct 2026 23:59:59.999 UTC: the frozen dumps' last exit


def lab_candles(B):
    return [{"t": int(t), "o": float(o), "h": float(h), "l": float(l), "c": float(c), "v": float(v), "close_time": int(t) + DAY - 1}
            for t, o, h, l, c, v in zip(B["t"], B["o"], B["h"], B["l"], B["c"], B["v"])]


def r_lab(side, e, x, d, nbars):
    return side * (x - e) / d - COST * e / d - FUND * nbars * e / d


def sim_emacross(cs, inU, mode, p):
    """one coin through the engine's emacross1d path. mode 'lab': stop from the entry open, bar-count time exit (the lab's
    simulate); 'engine': the shadow book (stop from the signal close, entry +/- 0.07%, trail at |entry - stop|, calendar expiry)"""
    ind = EMX.compute(cs, p)
    out, pos = [], None
    for i, b in enumerate(cs):
        if pos is not None:
            sd = pos["side"]
            hit = b["l"] <= pos["stop"] if sd > 0 else b["h"] >= pos["stop"]
            done = (i - pos["ei"] + 1 >= p["max_hold_bars"]) if mode == "lab" else (b["close_time"] + 1 >= pos["exp"])
            if hit or done:
                x = (min(pos["stop"], b["o"]) if sd > 0 else max(pos["stop"], b["o"])) if hit else b["c"]
                pos.update(xi=i, x=x, exit_ts=b["close_time"], why="stop" if hit else "time")
                out.append(pos)
                pos = None
            else:
                ext = max(pos["ext"], b["h"]) if sd > 0 else min(pos["ext"], b["l"])
                pos["stop"] = EMX.trail_stop(cs, ind, i, p, "long" if sd > 0 else "short", pos["stop"], ext, entry_dist=pos["dist"])
                pos["ext"] = ext
        if pos is None and i + 1 < len(cs) and inU[i]:
            sig = EMX.signal_at(cs, ind, i, p, now_ms=b["close_time"] + 60_001)
            if sig:
                sd, e, a = (1 if sig["side"] == "long" else -1), cs[i + 1]["o"], sig["atr"]
                if mode == "lab":
                    px, stop0 = e, e - sd * p["atr_stop"] * a
                else:
                    px, stop0 = e * (1 + sd * SLIP), sig["stop"]
                pos = dict(sym=None, side=sd, ei=i + 1, entry_ts=cs[i + 1]["t"], e=e, px=px, stop=stop0, dist=abs(px - stop0),
                           d_lab=p["atr_stop"] * a, ext=px, exp=sig["expires_at"])
    return out, pos


def finish(tr, mode):
    sd, nb = tr["side"], tr["xi"] - tr["ei"] + 1
    tr["R_lab"] = r_lab(sd, tr["e"], tr["x"], tr["d_lab"], nb)
    if mode != "lab":
        xp = tr["x"] * (1 - sd * SLIP)
        tr["R_shadow"] = (sd * (xp - tr["px"]) - FEE * tr["px"]) / tr["dist"]
    return tr


def compare(mine, lab, label, cut_entry, by_exit=True):
    """mine: list of trade dicts; lab: DataFrame rows (sym, entry_ts, side, exit_ts, R[, forced])"""
    lk = {(r.sym, int(r.entry_ts), int(r.side)): r for r in lab.itertuples() if r.entry_ts <= cut_entry}
    mk = {(t["sym"], int(t["entry_ts"]), int(t["side"])): t for t in mine if t["entry_ts"] <= cut_entry}
    both = sorted(set(lk) & set(mk))
    exits_cmp = [k for k in both if not getattr(lk[k], "forced", False) and mk[k].get("exit_ts") and mk[k]["exit_ts"] <= CUT_END]
    same_exit = [k for k in exits_cmp if int(mk[k]["exit_ts"]) // DAY == int(lk[k].exit_ts) // DAY]
    dR = [abs(mk[k]["R_lab"] - lk[k].R) for k in exits_cmp]
    SEP = 1788220800000                                   # 1 Sep 2026: the last ~6 weeks, nearest to the paper period
    rl, rm = {k for k in lk if k[1] >= SEP}, {k for k in mk if k[1] >= SEP}
    res = {"lab_trades": len(lk), "module_trades": len(mk), "matched_entries": len(both),
           "entry_match_rate": round(len(both) / max(1, len(set(lk) | set(mk))), 4),
           "since_1_sep": {"lab": len(rl), "module": len(rm), "matched": len(rl & rm), "rate": round(len(rl & rm) / max(1, len(rl | rm)), 4)},
           "exits_compared": len(exits_cmp), "same_exit_day": len(same_exit),
           "exit_match_rate": round(len(same_exit) / max(1, len(exits_cmp)), 4),
           "max_abs_R_diff": round(max(dR), 6) if dR else None, "mean_abs_R_diff": round(sum(dR) / len(dR), 6) if dR else None,
           "lab_only": [f"{k[0]} {time.strftime('%Y-%m-%d', time.gmtime(k[1] / 1000))} {'L' if k[2] > 0 else 'S'}" for k in sorted(set(lk) - set(mk))][:40],
           "module_only": [f"{k[0]} {time.strftime('%Y-%m-%d', time.gmtime(k[1] / 1000))} {'L' if k[2] > 0 else 'S'}" for k in sorted(set(mk) - set(lk))][:40],
           "exit_diffs": [f"{k[0]} in {time.strftime('%m-%d', time.gmtime(k[1] / 1000))}: lab out {time.strftime('%m-%d', time.gmtime(int(lk[k].exit_ts) / 1000))} "
                          f"{lk[k].R:+.3f}R, module out {time.strftime('%m-%d', time.gmtime(mk[k]['exit_ts'] / 1000))} {mk[k]['R_lab']:+.3f}R ({mk[k]['why']})"
                          for k in exits_cmp if k not in same_exit][:40]}
    if mine and "R_shadow" in mine[0]:
        rs = [mk[k]["R_shadow"] for k in exits_cmp]
        res["mean_R_lab_cost"] = round(sum(mk[k]["R_lab"] for k in exits_cmp) / max(1, len(exits_cmp)), 4)
        res["mean_R_shadow_book"] = round(sum(rs) / max(1, len(rs)), 4)
    print(f"{label}: " + json.dumps({k: v for k, v in res.items() if not isinstance(v, list)}), flush=True)
    return res


def parity(days=180):
    import numpy as np, pandas as pd
    sys.path.insert(0, "/opt/lab/strategy_lab")
    import strategy_lab as L
    from engine import universe as U
    RECENT = "/opt/lab/research/recent"
    t0 = time.time()
    members = L.universe()
    W0 = (CUT_END + 1) // DAY * DAY - days * DAY
    months = sorted(m for m in members if m >= time.strftime("%Y-%m", time.gmtime((W0 - 40 * DAY) / 1000)))
    syms = sorted({s for m in months for s in members[m]})
    report = {"window": [time.strftime("%Y-%m-%d", time.gmtime(W0 / 1000)), "2026-10-14"], "months": months}

    # 1. universe formula: build_perp_top() against a fake exchange made of the lab's own 4h bars = L.universe()?
    raw = {}
    for f in os.listdir(L.UDATA):
        if f.endswith(".pkl"):
            df = pd.read_pickle(f"{L.UDATA}/{f}")
            if len(df):
                raw[f[:-4]] = (df.t.to_numpy(np.int64), df.c.to_numpy(float), df.v.to_numpy(float))

    class LabFut:
        def __init__(self, ms):
            self.ms = ms

        def fut_exchange_info(self):
            return {"symbols": [dict(symbol=s, quoteAsset="USDT", contractType="PERPETUAL", onboardDate=int(t[0]),
                                     status="TRADING" if t[-1] >= self.ms - 2 * DAY else "SETTLING") for s, (t, c, v) in raw.items()]}

        def fut_klines(self, s, iv, limit=500, start=None, end=None):
            t, c, v = raw[s]
            a = int(np.searchsorted(t, start))
            return [[int(t[j]), 0, 0, 0, c[j], v[j]] for j in range(a, min(len(t), a + limit))]
    uni_cmp = {}
    for m in months:
        d = U.build_perp_top(LabFut(U.month_start_ms(m)), m, top=30, pause=0)
        uni_cmp[m] = {"same_members": d["members"] == members[m][:30], "same_set": set(d["members"]) == set(members[m])}
    report["universe_formula_vs_lab"] = uni_cmp
    print("universe formula vs L.universe():", json.dumps(uni_cmp), flush=True)

    # 2. the coins: lab daily bars (4h -> whole UTC days); L.load() drops coins with < 268 bars (the lab never trades them)
    data, dropped = {}, {}
    for s in syms:
        B = L.load(s, "1d", broad=True)
        if B is None:
            dropped[s] = len(raw.get(s, ([],))[0]) // 6
            continue
        data[s] = (lab_candles(B), L.in_universe(B, s, members))
    young = {m: [s for s in members[m] if s in dropped] for m in months}
    report["members_not_in_lab_backtest_lt268_bars"] = young
    print("top-30 members the lab never trades (< 268 daily bars):", json.dumps({m: len(v) for m, v in young.items()}), flush=True)

    # 3. A: emacross1d vs the lab's trades (sl_trades.parquet)
    sl = pd.read_parquet(f"{RECENT}/data/sl_trades.parquet", columns=["variant", "sym", "entry_ts", "exit_ts", "R", "side", "forced"])
    la = sl[sl.variant == VA].copy()
    la["sym"] = la.sym.astype(str)
    del sl
    la = la[la.entry_ts >= W0]
    pa = EMX.params()
    resA = {}
    for mode, p in (("lab", EMX.params({"min_listed_bars": 1})), ("engine", pa), ("engine_no_listing_rule", EMX.params({"min_listed_bars": 1}))):
        mine, open_now = [], []
        for s, (cs, inU) in data.items():
            tr, pos = sim_emacross(cs, inU, mode, p)
            for t in tr:
                t["sym"] = s
                if t["entry_ts"] >= W0:
                    mine.append(finish(t, mode))
            if pos and pos["entry_ts"] >= W0:
                pos["sym"] = s
                pos["exit_ts"] = None
                pos["R_lab"] = None
                mine.append(pos)
        resA[mode] = compare(mine, la, f"A emacross1d [{mode}]", CUT_END)
    report["A_emacross1d"] = resA

    # 4. B: xsrev1d vs the lab's trades (trades_de.parquet of the xs-reversal satellite)
    de = pd.read_parquet(f"{RECENT}/sat/sl-xs-reversal/trades_de.parquet")
    lb = de[de.variant == VB].copy()
    lb = lb[lb.entry_ts >= W0]
    resB = {}
    for mode, p in (("lab", XSR.params({"min_listed_bars": 1})), ("engine", XSR.params()), ("engine_no_listing_rule", XSR.params({"min_listed_bars": 1}))):
        pos_by, mine = {}, []
        idx = {s: {c["t"]: j for j, c in enumerate(cs)} for s, (cs, _) in data.items()}
        inds = {s: XSR.compute(cs, p) for s, (cs, _) in data.items()}
        cbs = {s: cs for s, (cs, _) in data.items()}
        counts = []
        for D in range(W0 - 30 * DAY, CUT_END + 1, DAY):
            for s in list(pos_by):                        # exits during bar D (stop on the high, gap at the open) or at its close
                j = idx[s].get(D)
                if j is None:
                    continue
                q, b = pos_by[s], cbs[s][j]
                hit = b["h"] >= q["stop"]
                done = (j - q["ei"] + 1 >= p["max_hold_bars"]) if mode == "lab" else (b["close_time"] + 1 >= q["exp"])
                if hit or done:
                    q.update(xi=j, x=max(q["stop"], b["o"]) if hit else b["c"], exit_ts=b["close_time"], why="stop" if hit else "time")
                    if q["entry_ts"] >= W0:
                        mine.append(finish(q, mode))
                    del pos_by[s]
            i_by = {s: idx[s][D] for s in data if D in idx[s] and data[s][1][idx[s][D]]}
            ent, _ = XSR.rank_signals(cbs, inds, i_by, p, list(pos_by), now_ms=D + DAY + 60_000)
            if D >= W0:
                counts.append(len(XSR.returns(cbs, i_by, p)[0]))
            for e in ent:
                s, j = e["symbol"], i_by[e["symbol"]]
                if j + 1 >= len(cbs[s]):
                    continue                              # no next bar (last day / delisted): ranked, not tradable (lab: idx < n-1)
                eo, a = cbs[s][j + 1]["o"], e["atr"]
                px, stop0 = (eo, eo + p["atr_stop"] * a) if mode == "lab" else (eo * (1 - SLIP), e["stop"])
                pos_by[s] = dict(sym=s, side=-1, ei=j + 1, entry_ts=cbs[s][j + 1]["t"], e=eo, px=px, stop=stop0, dist=abs(px - stop0),
                                 d_lab=p["atr_stop"] * a, exp=e["expires_at"])
        for s, q in pos_by.items():
            if q["entry_ts"] >= W0:
                q.update(exit_ts=None, R_lab=None)
                mine.append(q)
        resB[mode] = compare(mine, lb, f"B xsrev1d [{mode}]", CUT_END - 7 * DAY)
        resB[mode]["rankable_coins_per_day"] = {"min": min(counts), "median": sorted(counts)[len(counts) // 2], "max": max(counts),
                                               "days_below_20": sum(c < 20 for c in counts), "days": len(counts)}
        print(f"B [{mode}] rankable coins per day:", json.dumps(resB[mode]["rankable_coins_per_day"]), flush=True)
    report["B_xsrev1d"] = resB

    # 5. how often they trade and how many are open at once (the lab's own trades in the window)
    def conc(df):
        ev = sorted([(int(a), 1) for a in df.entry_ts] + [(int(b) + 1, -1) for b in df.exit_ts])
        cur = mx = 0
        for _, k in ev:
            cur += k
            mx = max(mx, cur)
        return mx
    report["lab_activity"] = {"A_trades_per_30d": round(len(la) / days * 30, 1), "A_max_open": conc(la),
                              "B_trades_per_30d": round(len(lb) / days * 30, 1), "B_max_open": conc(lb),
                              "A_mean_R": round(float(la.R.mean()), 4), "B_mean_R": round(float(lb.R.mean()), 4)}
    print("lab activity in the window:", json.dumps(report["lab_activity"]), flush=True)
    report["seconds"] = round(time.time() - t0, 1)
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "parity.json")
    json.dump(report, open(out, "w"), indent=1, default=str)
    print("wrote", out, f"in {report['seconds']} s", flush=True)


if __name__ == "__main__":
    if "--parity" in sys.argv:
        parity()
    else:
        test_emacross()
        test_xsrev()
        test_universe()
        test_engine_plumbing()
        test_engine_flow()
        print("all passed" if not fails else f"{fails} failed")
        sys.exit(1 if fails else 0)
