"""Synthetic-bar tests for tools/batch2_lab.py (prereg docs/research/2026-10-17_batch2_prereg.md, §10.5 items 1-2).

No real market data is read: every bar, funding row, rank, announcement and metrics row here is made up, and the lab
module is imported with BATCH2_BASE pointing at a fresh temp folder. Each setup (B01, B01I, B03, B04, B05, R1, R2) gets
hand-built bars and at least three hand-computed trades (fills, stop, R), and the §10.5 cases are covered: gaps through a
stop at a daily and a 4h open, stop and target / take-profit in the same bar (also on the entry bar), the B03
target resting from O_e and its no-target case (J47), the funding stop on a 1h-interval coin, a default funding slot charged to a short,
the settlement boundary at an entry and an exit open, forced closes at a delisting, a hole and a rename, segment
splitting and the LUNA cut, rank zero-fill and ties, the B05 window that never restarts and its cooldown, the metrics
T+5 alignment, B01's cap and z tie-break, B01I's announcement window with ann_seen_utc, B04 offsets and carry-over, the
R1 risk cap, R2's n_t and the fresh crossing, executability sizing, causality with an injected look-ahead, and a
synthetic end-to-end pipeline. Regressions of the 18 Oct review: read_events in epoch seconds through the real loader
(pandas 3 datetime64[us]) at release-second precision, the ann_seen extraction on paper_runner's file layout, the
prereg-required freeze guard, exit labels (J40) and the gapped take-profit stamp (J18), the p_tail scaling for missing
draws (J44), same-day exits in the causality comparison, the slippage-class sanity check, books keeping 4h-less coins
eligible (J46), the catalogue coverage flags (J45) and the tier data coverage reading (J48).

    python test_batch2_lab.py            all tests
    python test_batch2_lab.py quick      all but the causality and pipeline tests
    python test_batch2_lab.py NAME ...   selected tests (function names without 'test_')
"""
import os, sys, math, json, shutil, atexit, tempfile, traceback, time
import numpy as np
import pandas as pd

os.environ["BATCH2_BASE"] = tempfile.mkdtemp(prefix="b2test_")     # never the real data folder
atexit.register(shutil.rmtree, os.environ["BATCH2_BASE"], True)
os.environ["BATCH2_PREREG"] = os.path.join(os.environ["BATCH2_BASE"], "no_prereg.md")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import batch2_lab as lab

DAY = 86400
H1 = 3600
H4 = 4 * H1
dn = lab.dnum
F = 0.0005                                                     # taker fee
FM = 0.0002                                                    # maker fee
S_SA = 0.0012                                                  # alt_rank >= 29
S_LA = 0.0006                                                  # alt_rank 1-28


# ---------------------------------------------------------------- helpers
def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def eq(a, b, what, tol=1e-9):
    check(abs(a - b) <= tol * max(1.0, abs(b)), f"{what}: got {a!r}, want {b!r}")


def daily(day0, closes, h=0.5, qv=1e6, rows=None):
    """daily bars: O = previous close, H/L = max/min(O, C) +- h; rows {index: (O, H, L, C)} override"""
    C = np.asarray(closes, float).copy()
    n = len(C)
    O = np.r_[C[0], C[:-1]]
    H = np.maximum(O, C) + h
    L = np.minimum(O, C) - h
    for i, (o, hh, ll, c) in (rows or {}).items():
        O[i], H[i], L[i], C[i] = o, hh, ll, c
    return dict(day=np.arange(day0, day0 + n), O=O, H=H, L=L, C=C, QV=np.full(n, float(qv)))


def bars(t0, closes, blen, h=0.001, rows=None, V=1000.0, tbq=None):
    """intraday bars from closes: O = previous close, H/L = max/min(O, C) x (1 +- h); rows override (O, H, L, C)"""
    C = np.asarray(closes, float).copy()
    n = len(C)
    O = np.r_[C[0], C[:-1]]
    H = np.maximum(O, C) * (1 + h)
    L = np.minimum(O, C) * (1 - h)
    for i, (o, hh, ll, c) in (rows or {}).items():
        O[i], H[i], L[i], C[i] = o, hh, ll, c
    QV = C * V
    return dict(t=t0 + np.arange(n, dtype=np.int64) * blen, O=O, H=H, L=L, C=C, V=np.full(n, V), QV=QV,
                TBV=np.full(n, V / 2), TBQ=QV / 2 if tbq is None else np.asarray(tbq, float))


def agg_daily(b):
    """daily bars aggregated from intraday bars (O first, H max, L min, C last, QV sum)"""
    d = pd.DataFrame(dict(day=b["t"] // DAY, O=b["O"], H=b["H"], L=b["L"], C=b["C"], QV=b["QV"]))
    g = d.groupby("day").agg(O=("O", "first"), H=("H", "max"), L=("L", "min"), C=("C", "last"), QV=("QV", "sum"))
    return dict(day=g.index.values.astype(np.int64), O=g.O.values, H=g.H.values, L=g.L.values, C=g.C.values,
                QV=g.QV.values)


def fund_grid(d0, d1, step_h=8, rate=0.0, rate_from=None, rate2=None):
    """real settlements every step_h hours from day d0 to day d1 (inclusive); rate2 from time rate_from on"""
    ts = np.arange(d0 * DAY, (d1 + 1) * DAY + 1, step_h * H1, dtype=np.int64)
    r = np.full(len(ts), float(rate))
    if rate_from is not None:
        r[ts >= rate_from] = rate2
    return dict(ts=ts, rate=r)


def ranks_df(alt, months=("2021-12", "2022-12"), rank_all=None, r2=()):
    """frozen-style ranks: alt = {symbol: alt_rank} (0 = BTC/ETH), constant over the months"""
    m0, m1 = (int(np.datetime64(x, "M").astype(np.int64)) for x in months)
    rows = []
    for m in range(m0, m1 + 1):
        for i, (sym, ar) in enumerate(sorted(alt.items(), key=lambda x: (x[1], x[0]))):
            ra = (rank_all or {}).get(sym, i + 1)
            rows.append(dict(month=lab.mstr(m), symbol=sym, segment=1, identity=lab.ident_of(sym), qv30=1e6, rank_all=ra,
                             alt_rank=ar, median_qv30=1e6, listing_date="2021-01-01", listing_age=400,
                             r2_member=int(sym in r2)))
    return pd.DataFrame(rows)


def states_df(d0, d1, trend="BULL", vol="CALM"):
    days = np.arange(d0, d1 + 1)
    era = np.where(days >= dn("2025-10-10"), "E", np.where(days >= dn("2024-11-06"), "D", np.where(
        days >= dn("2024-01-11"), "C", np.where(days >= dn("2023-01-13"), "B", "A"))))
    return pd.DataFrame(dict(day=days, era=era, trend=trend, vol=vol, dom="ALT"))


def make_world(daily_d, alt, intraday=None, premium=None, funding=None, listing=None, xinfo=None, events=None,
               ann_seen=None, r2=(), rank_all=None, metrics=None, spot=None, ranks=None):
    d0 = min(int(v["day"][0]) for v in daily_d.values())
    d1 = max(int(v["day"][-1]) for v in daily_d.values())
    if funding is None:
        funding = {s: fund_grid(d0, d1) for s in daily_d}
    if listing is None:
        listing = {s: int(v["day"][0]) for s, v in daily_d.items()}
    return lab.build_world(daily_d, intraday=intraday or {}, premium=premium, funding=funding, listing=listing,
                           xinfo=xinfo or {}, events=events, ann_seen=ann_seen, states=states_df(d0, d1), spot=spot or set(),
                           metrics=metrics or {}, ranks=ranks if ranks is not None else ranks_df(alt, rank_all=rank_all, r2=r2),
                           data_end=d1)


def cell_of(cid):
    for c in lab.all_cells():
        if c["id"] == cid:
            return c
    raise KeyError(cid)


def run(W, cid, cost="base", log=None):
    return lab.run_cell(W, cell_of(cid), cost, log if log is not None else [])


def one(T, coin, what="trade"):
    t = T[T.coin == coin]
    check(len(t) == 1, f"{what}: want 1 trade on {coin}, got {len(t)}: {t[['coin', 'sig_day', 'exit_type']].values.tolist() if len(t) else []}")
    return t.iloc[0]


def R_long(E, X, D, fin=F, fout=F, fund=0.0):
    return (X - E - fin * E - fout * X - fund) / D


def R_short(E, X, D, fin=F, fout=F, fund=0.0):
    return (E - X - fin * E - fout * X - fund) / D


def wilder_live(H, L, C, n=14, burn=42):
    """independent Wilder ATR14 (all bars live) usable from bar burn-1"""
    tr = np.full(len(C), np.nan)
    tr[1:] = np.maximum(H[1:] - L[1:], np.maximum(np.abs(H[1:] - C[:-1]), np.abs(L[1:] - C[:-1])))
    a = np.full(len(C), np.nan)
    a[n] = np.mean(tr[1:n + 1])
    for t in range(n + 1, len(C)):
        a[t] = (13 * a[t - 1] + tr[t]) / 14
    a[:burn - 1] = np.nan
    return a


# ================================================================ B01 (§3.1)
B01_S = dn("2021-10-01")
B01_T0 = dn("2022-01-20")


def b01_pre():
    n = B01_T0 - B01_S                                         # indices 0 .. n-1 before the shock
    return [100.0 if k % 2 == 0 else 101.0 for k in range(n)]


def b01_coin(post, extra=10, shock=90.0):
    """pre-path (100/101 alternating), shock day t0 (C = shock), then post rows [(O, H, L, C)], then flat bars"""
    pre = b01_pre()
    n = len(pre)
    C = pre + [shock] + [r[3] for r in post] + [post[-1][3]] * extra
    rows = {n: (pre[-1], pre[-1] + 0.2, shock - 0.5, shock)}
    for j, r in enumerate(post):
        rows[n + 1 + j] = r
    return daily(B01_S, C, rows=rows)


def test_b01_trades():
    """four hand-computed B01 trades (T2, all, S3): SMA5 exit, intrabar stop, time exit, gap through the stop at a daily
    open; plus the funding stop with the settlement boundary at the entry and the exit open"""
    e = B01_T0 + 1
    D_ = {"AAUSDT": b01_coin([(91, 93, 90.6, 92), (92, 95.5, 91.8, 95), (95, 100.5, 94.8, 100), (100.2, 101, 99.8, 100.5)]),
          "BBUSDT": b01_coin([(91, 92, 90, 90.5), (90, 90.5, 76, 77)]),
          "CCUSDT": b01_coin([(90, 90.3, 88.7, 89), (89, 89.3, 87.7, 88), (88, 88.3, 86.7, 87), (87, 87.3, 85.7, 86),
                              (86, 86.3, 84.7, 85), (85, 85.3, 84.7, 85)]),
          "DDUSDT": b01_coin([(90, 90.5, 89, 89.5), (70, 72, 69, 71)]),
          "FFUSDT": b01_coin([(90, 90.5, 89.5, 90), (90.5, 91, 90, 90.6)])}
    alt = {s: 50 for s in D_}
    funding = {s: fund_grid(B01_S, B01_T0 + 30) for s in D_}
    funding["FFUSDT"] = fund_grid(B01_S, B01_T0 + 30, rate=0.0, rate_from=e * DAY, rate2=0.03)
    W = make_world(D_, alt, funding=funding)
    T = run(W, "B01|SA|T2|all|S3")
    check(len(T) == 5, f"five B01 trades, got {len(T)}")
    # signal check by hand: s30' = sd of 30 alternating returns, r_t = ln(90/100)
    r = np.log(np.array([101 / 100, 100 / 101] * 15))
    check(math.log(0.9) <= -2.5 * r.std(ddof=1), "the shock passes T2")
    s = S_SA
    # A: SMA5 exit. SMA5 at e: (100+101+100+90+92)/5 = 96.6 > 92; e+1: 95.6 > 95; e+2: (100+90+92+95+100)/5 = 95.4 < 100
    a = one(T, "AAUSDT#1")
    E = 91 * (1 + s)
    D = 0.15 * E
    X = 100.2 * (1 - s)
    eq(a.E, E, "A entry at O_{t+1} x (1 + s)")
    eq(a.S0, 0.85 * E, "A S3 = 0.85 E")
    check(a.exit_type == "signal" and a.t_exit == (e + 3) * DAY, f"A SMA5 exit at O_(e+3), got {a.exit_type} {a.t_exit}")
    eq(a.X, X, "A exit fill")
    eq(a.R, R_long(E, X, D), "A net R")
    eq(a.sig_day, B01_T0, "A signal day")
    # B: intrabar stop at 0.85 E, doubled slippage, stamped 12:00
    b = one(T, "BBUSDT#1")
    E = 91 * (1 + s)
    S0 = 0.85 * E
    check(b.exit_type == "stop" and b.t_exit == (e + 1) * DAY + 43200, "B stopped intrabar on e+1 at 12:00")
    eq(b.X, S0 * (1 - 2 * s), "B stop fill")
    eq(b.R, R_long(E, S0 * (1 - 2 * s), 0.15 * E), "B net R")
    # C: time exit at O_{e+5} (closes stay below SMA5)
    c = one(T, "CCUSDT#1")
    E = 90 * (1 + s)
    check(c.exit_type == "time" and c.t_exit == (e + 5) * DAY, "C time exit at O_(e+5)")
    eq(c.X, 85 * (1 - s), "C time-exit fill")
    eq(c.R, R_long(E, 85 * (1 - s), 0.15 * E), "C net R")
    # D: gap through the stop at a daily open: X = O x (1 - 2 s), stamped at the open
    d = one(T, "DDUSDT#1")
    E = 90 * (1 + s)
    check(d.exit_type == "stop" and d.t_exit == (e + 1) * DAY, "D gap stop at the open of e+1")
    eq(d.X, 70 * (1 - 2 * s), "D gap fill")
    eq(d.R, R_long(E, 70 * (1 - 2 * s), 0.15 * E), "D net R")
    # F: funding 3% per settlement from the entry open on. The 00:00 settlement AT the entry is not charged; 08:00 and
    # 16:00 use O_e = 90, the 24:00 one (= 00:00 of e+1, the exit open) uses O_(e+1) = 90.5 and IS charged
    f = one(T, "FFUSDT#1")
    E = 90 * (1 + s)
    D = 0.15 * E
    fund = 0.03 * (90 + 90 + 90.5)
    check(fund / D >= 0.5, "the funding stop is due at the close of e")
    check(f.exit_type == "fstop" and f.t_exit == (e + 1) * DAY, f"F funding stop at O_(e+1), got {f.exit_type}")
    eq(f.fund, fund, "F funding paid (entry-open settlement excluded, exit-open settlement included)")
    eq(f.R, R_long(E, 90.5 * (1 - s), D, fund=fund), "F net R")
    check(int(f.n_default) == 0, "no default slot when real settlements exist")


def test_b01_cap_ties():
    """cap 5: the most negative z first; equal z goes to the alphabetically first symbol"""
    xs = {"Z1USDT": 0.10, "Z2USDT": 0.12, "Z3USDT": 0.14, "Z4USDT": 0.16, "Z5USDT": 0.18, "Z6USDT": 0.20, "Z7USDT": 0.14}
    post = [(85, 86, 84, 85.5), (85.5, 86, 85, 85.6), (85.6, 86, 85, 85.7)]
    D_ = {s: b01_coin(post, shock=100 * (1 - x)) for s, x in xs.items()}
    W = make_world(D_, {s: 60 for s in D_})
    log = []
    T = run(W, "B01|SA|T2|all|S3", log=log)
    got = list(T.sort_values("order").symbol)
    check(got == ["Z6USDT", "Z5USDT", "Z4USDT", "Z3USDT", "Z7USDT"], f"cap and z tie-break order: {got}")
    check(sum("cap full" in x for x in log) == 2, f"two signals refused by the cap: {[x for x in log if 'cap' in x]}")
    eq(float(T[T.symbol == "Z3USDT"].score.iloc[0]), float(T[T.symbol == "Z7USDT"].score.iloc[0]), "equal z")


def test_b01_s1_atr_and_volume_arms():
    """S1 = E - 2 ATR14_t (Wilder on the live bars); DV arms: QV_t / mean(QV_{t-30..t-1})"""
    post = [(90, 90.5, 89.5, 90), (90, 90.5, 89.5, 90.2), (90.2, 90.6, 89.9, 90.3)]
    d = b01_coin(post)
    d2 = b01_coin(post)
    d2["QV"] = d2["QV"].copy()
    n = B01_T0 - B01_S
    d2["QV"][n] = 3.5e6                                      # DV = 3.5 on the shock day: 'high' only
    W = make_world({"S1USDT": d, "S2USDT": d2}, {"S1USDT": 40, "S2USDT": 41})
    T = run(W, "B01|SA|T2|all|S1")
    t = one(T, "S1USDT#1")
    atr = wilder_live(d["H"], d["L"], d["C"])[n]
    E = 90 * (1 + S_SA)
    eq(t.S0, E - 2 * atr, "S1 = E - 2 ATR14_t")
    eq(t.D, 2 * atr, "D = 2 ATR")
    lo = run(W, "B01|SA|T2|low|S1")
    hi = run(W, "B01|SA|T2|high|S1")
    check(set(lo.symbol) == {"S1USDT"} and set(hi.symbol) == {"S2USDT"}, f"DV arms: low {set(lo.symbol)} high {set(hi.symbol)}")


def test_forced_closes_and_segments():
    """forced close at a delisting, at a hole (later segment BASE#2) and at a rename; LUNA cut; identities"""
    post = [(90, 90.5, 89.5, 90), (90, 90.4, 89.6, 90.1)]
    dl = b01_coin(post, extra=0)                               # delisted: the series ends at e+1
    n = len(dl["C"])
    hole = b01_coin(post, extra=0)
    tail = daily(int(hole["day"][-1]) + 12, [90.0] * 20)       # 11 days without a live bar -> a new segment
    hole = {k: np.r_[hole[k], tail[k]] for k in hole}
    mat = b01_coin(post, extra=0)
    pol = daily(int(mat["day"][-1]) + 5, [90.0] * 20)          # POL starts 5 days after MATIC's last live bar
    luna = daily(dn("2022-04-01"), [50.0] * 60)
    big = daily(B01_S, [100.0] * (dn("2022-03-15") - B01_S))   # keeps the world's data end later than the delisting
    D_ = {"DLUSDT": dl, "HOUSDT": hole, "MATICUSDT": mat, "POLUSDT": pol, "LUNAUSDT": luna, "BIGUSDT": big}
    W = make_world(D_, {s: 70 for s in D_})
    check([s.key for s in W.by_sym["HOUSDT"]] == ["HOUSDT#1", "HOUSDT#2"], "hole splits the symbol")
    check(W.by_key["HOUSDT#2"].ident == "HO#2" and W.by_key["HOUSDT#1"].end_reason == "hole", "later segment identity")
    check(W.by_key["POLUSDT#1"].ident == "MATIC" and W.by_key["MATICUSDT#1"].end_reason == "rename", "rename identity")
    eq(W.by_key["POLUSDT#1"].listing, W.by_key["MATICUSDT#1"].listing, "rename inherits the listing date")
    check(lab.dstr(W.by_key["LUNAUSDT#1"].last) == "2022-05-13", "old LUNA ends 2022-05-13")
    T = run(W, "B01|SA|T2|all|S3")
    e1 = B01_T0 + 2                                            # the last live bar of the three
    for coin, why in (("DLUSDT#1", "delist"), ("HOUSDT#1", "hole"), ("MATICUSDT#1", "rename")):
        t = one(T, coin)
        check(t.exit_type == "forced" and t.forced == why, f"{coin}: forced close flagged {why}, got {t.exit_type}/{t.forced}")
        check(t.t_exit == (e1 + 1) * DAY - 1, f"{coin}: stamped at the close minus 1 s")
        eq(t.X, 90.1 * (1 - 2 * 0.0012), f"{coin}: X = C x (1 - 2 s)")


# ================================================================ B01I (§3.2)
def test_b01i_idio_and_announcements():
    """B01I trigger by hand (60-day BTC beta, residual sigma, BTC calm); the announcement window uses
    max(ann_utc, ann_seen_utc); the with-announcement contrast row takes exactly the excluded signal"""
    n = B01_T0 - B01_S
    btc = daily(B01_S, [100.0 if k % 2 == 0 else 101.0 for k in range(n + 40)], qv=5e8)
    cyc = [0.02, 0.02, -0.02, -0.02]
    lr = np.array([cyc[k % 4] for k in range(n)])
    pre = list(100 * np.exp(np.r_[0.0, np.cumsum(lr[1:])]))

    def coin(post):
        C = pre + [pre[-1] * 0.9] + [r[3] for r in post] + [post[-1][3]] * 8
        rows = {n: (pre[-1], pre[-1] + 0.2, pre[-1] * 0.9 - 0.5, pre[-1] * 0.9)}
        for j, r in enumerate(post):
            rows[n + 1 + j] = r
        return daily(B01_S, C, rows=rows)
    sh = pre[-1] * 0.9
    tdown = [(sh, sh + 0.3, sh - 1.3, sh - 1), (sh - 1, sh - 0.7, sh - 2.3, sh - 2), (sh - 2, sh - 1.7, sh - 3.3, sh - 3),
             (sh - 3, sh - 2.7, sh - 4.3, sh - 4), (sh - 4, sh - 3.7, sh - 5.3, sh - 5), (sh - 5, sh - 4.7, sh - 5.3, sh - 5)]
    tstop = [(sh, sh + 0.3, sh - 0.7, sh - 0.2), (sh - 0.2, sh, 0.8 * sh, 0.82 * sh)]
    tsma = [(sh, sh + 0.4, sh - 0.3, sh + 0.2), (sh + 0.2, sh + 12, sh + 0.1, sh + 11), (sh + 11.2, sh + 11.5, sh + 10.8, sh + 11)]
    D_ = {"BTCUSDT": btc, "I1USDT": coin(tdown), "I2USDT": coin(tdown), "I3USDT": coin(tdown), "I4USDT": coin(tdown),
          "I5USDT": coin(tstop), "I6USDT": coin(tsma), "I7USDT": coin(tdown), "I8USDT": coin(tdown)}
    t1 = (B01_T0 + 1) * DAY                                   # the window is [t1 - 72 h, t1]
    # the catalogue goes through read_events (the real loader): ann_ms at full precision, ann_utc floored to the minute.
    # I7's notice is released 40 s AFTER the 00:00:00 fill (its ann_utc reads 00:00): not known at the fill, traded.
    # I8's notice is released at exactly 00:00:00.000: inside the closed window, excluded.
    ann_ms = [((B01_T0 - 4) * DAY + 36000) * 1000] * 2 + [(B01_T0 - 1) * DAY * 1000 + 17_250, t1 * 1000 + 40_000,
                                                          t1 * 1000]
    rows = [(ms, pd.Timestamp(ms // 60_000 * 60, unit="s").strftime("%Y-%m-%d %H:%M"), typ, sym, sym, "title coins", code, "x")
            for ms, typ, sym, code in zip(ann_ms, ["delist", "monitor", "fut_delist", "delist", "monitor"],
                                          ["I2USDT", "I3USDT", "I4USDT", "I7USDT", "I8USDT"], ["c2", "c3", "c4", "c7", "c8"])]
    pth = os.path.join(os.environ["BATCH2_BASE"], "events_b01i.csv")
    pd.DataFrame(rows, columns=["ann_ms", "ann_utc", "type", "name", "sym", "how", "code", "title"]).to_csv(pth, index=False)
    ev = lab.read_events(pth)
    check(ev.ann_s.tolist() == [x // 1000 for x in ann_ms], f"read_events: release seconds at full precision {ev.ann_s.tolist()}")
    seen = {"c2": (B01_T0 - 1) * DAY + 43200}                 # seen inside the window although released before it
    alt = {"BTCUSDT": 0, "I1USDT": 50, "I2USDT": 51, "I3USDT": 52, "I4USDT": 53, "I5USDT": 54, "I6USDT": 55,
           "I7USDT": 56, "I8USDT": 57}
    W = make_world(D_, alt, events=ev, ann_seen=seen, rank_all={"BTCUSDT": 1})
    blog = []
    T = run(W, "B01I|SA|idio|S3", log=blog)
    check(any("3 trigger signals have a delist-type announcement" in x for x in blog), f"filter count logged: {blog[:2]}")
    check(set(T.symbol) == {"I1USDT", "I3USDT", "I5USDT", "I6USDT", "I7USDT"},
          f"announcement filter (ann_seen used, release seconds): {sorted(T.symbol)}")
    X = run(W, "x:B01I|SA|idio|withann|S3")
    check(set(X.symbol) == {"I2USDT", "I4USDT", "I8USDT"}, f"with-announcement contrast: {sorted(X.symbol)}")
    check(not T.ann_end.astype(bool).any(), "the window ends before the catalogue's last row: no ann_end flag")
    check(lab.ann_past_end(W, t1 + 41) and not lab.ann_past_end(W, t1 + 40), "ann_end boundary = the last ann time")
    # the trigger by hand: OLS slope with intercept over k = t-60 .. t-1, residual sigma, today's residual
    C = D_["I1USDT"]["C"]
    r = np.diff(np.log(C))
    b = np.diff(np.log(btc["C"][:len(C)]))
    t = n - 1                                                 # r index of the shock day (returns start at day 1)
    rw, bw = r[t - 60:t], b[t - 60:t]
    beta = np.cov(rw, bw, ddof=1)[0, 1] / np.var(bw, ddof=1)
    sig = np.std(rw - beta * bw, ddof=1)
    e_t = r[t] - beta * b[t]
    check(e_t <= -3 * sig and b[t] / np.std(bw, ddof=1) > -1.5, "hand trigger holds")
    t1r = one(T, "I1USDT#1")
    eq(t1r.score, e_t / sig, "B01I score z = e_t / sigma_e", tol=1e-9)
    check(bool(t1r.ann_cov), "signal before 2022-04-06 flagged (catalogue coverage)")
    # trades: closes fall 1 a day (below SMA5) -> time exit at O_{e+5}
    E = sh * (1 + S_SA)
    check(t1r.exit_type == "time" and t1r.t_exit == (B01_T0 + 6) * DAY, "B01I time exit at O_(e+5)")
    eq(t1r.R, R_long(E, (sh - 5) * (1 - S_SA), 0.15 * E), "B01I net R")
    t3r = one(T, "I3USDT#1")
    eq(t3r.R, t1r.R, "same bars, same trade")
    t5 = one(T, "I5USDT#1")
    check(t5.exit_type == "stop" and t5.t_exit == (B01_T0 + 2) * DAY + 43200, "I5 intrabar stop on e+1")
    eq(t5.R, R_long(E, 0.85 * E * (1 - 2 * S_SA), 0.15 * E), "I5 net R")
    t6 = one(T, "I6USDT#1")
    C6 = D_["I6USDT"]["C"]
    sma5 = lambda u: C6[u - 4:u + 1].mean()
    e = n + 1
    check(C6[e] <= sma5(e) and C6[e + 1] > sma5(e + 1), "I6: C > SMA5 first at the close of e+1 (by hand)")
    check(t6.exit_type == "signal" and t6.t_exit == (B01_T0 + 3) * DAY, "I6 SMA5 exit at O_(e+2)")
    eq(t6.R, R_long(E, (sh + 11.2) * (1 - S_SA), 0.15 * E), "I6 net R")


# ================================================================ B03 (§3.3)
B03_S = dn("2021-11-01")


def b03_coin(ks, shock, post, n_after=30, blen=H4, a=0.5, base=100.0, start=None):
    pre = [base if k % 2 == 0 else base + a for k in range(ks)]
    C = pre + [shock] + [r[3] for r in post] + [post[-1][3]] * n_after
    rows = {ks: (pre[-1], pre[-1] * 1.001, shock - 0.1, shock)}
    for j, r in enumerate(post):
        rows[ks + 1 + j] = r
    t0 = (start if start is not None else B03_S) * DAY
    b = bars(t0, C, blen, rows=rows)
    P = np.array([1e-4 if k % 2 == 0 else -1e-4 for k in range(len(C))])
    P[ks] = -0.01
    prem = dict(t=b["t"] + blen - H1, P=P)                     # the 1h premium bar ending at each bar's close
    return b, prem


def test_b03_trades():
    """B03 4h, F1, S2: target hit (maker), stop and target in one bar (stop wins), the same on the entry bar, a target
    resting from O_e that fills in the entry bar (PERCENT_PRICE never bounds a sell limit from above, J47), time exit at
    O_{e+12}, and no target when C_{t-1} <= E x 1.0005 (J47)"""
    specs = {"T1USDT": (400, 95.0, [(95.2, 96, 94.95, 95.8), (95.8, 100.6, 95.6, 100.3)]),
             "T2USDT": (440, 95.0, [(95.2, 96, 94.95, 95.8), (95.8, 101, 85, 90)]),
             "T3USDT": (480, 95.0, [(95.2, 101, 85, 90)]),
             "T4USDT": (520, 94.0, [(94.0, 100.6, 93.95, 95), (96.0, 100.6, 95.8, 100.2)]),
             "T5USDT": (560, 95.0, [(95.2 + 0.1 * (j % 2), 96.2, 95.0, 95.3 + 0.1 * (j % 2)) for j in range(14)]),
             "T6USDT": (600, 95.0, [(100.6, 100.9, 100.4, 100.7)])}
    intr, prem, D_ = {}, {}, {}
    for s, (ks, shock, post) in specs.items():
        b, p = b03_coin(ks, shock, post)
        intr[(s, "4h")] = b
        prem[s] = p
        D_[s] = agg_daily(b)
    xi = {s: dict(underlying="COIN", onboard_ms=0, mn=5.0, q=0.0, mup=1.15, mdown=0.85) for s in specs if s != "T4USDT"}
    W = make_world(D_, {s: 10 + i for i, s in enumerate(specs)}, intraday=intr, premium=prem, xinfo=xi)
    T = run(W, "B03|4h|LA|F1|S2")
    check(set(T.symbol) == set(specs), f"one B03 trade per coin: {sorted(T.symbol)}")
    s = S_LA
    for sym, (ks, shock, post) in specs.items():
        b = intr[(sym, "4h")]
        t = one(T, sym + "#1")
        e = ks + 1
        atr = wilder_live(b["H"], b["L"], b["C"])[ks]
        E = b["O"][e] * (1 + s)
        S0 = max(E - 4 * atr, 0.85 * E)
        D = E - S0
        tgt = b["C"][ks - 1]
        eq(t.E, E, f"{sym} entry")
        eq(t.S0, S0, f"{sym} S2 = max(E - 4 ATR, 0.85 E)")
        if sym == "T6USDT":
            check(tgt <= E * 1.0005 and math.isnan(t.target), "T6 no target: C_(t-1) <= E x 1.0005")
        else:
            eq(t.target, tgt, f"{sym} target = C_(t-1)")
        to = lambda i: int(b["t"][i])
        if sym == "T1USDT":
            check(t.exit_type == "target" and t.t_exit == to(e + 1) + 7200, "T1 maker target in e+1")
            eq(t.R, R_long(E, tgt, D, fout=FM), "T1 net R (maker fee, no slippage)")
        elif sym in ("T2USDT", "T3USDT"):
            bar = e + 1 if sym == "T2USDT" else e
            check(t.exit_type == "stop" and t.t_exit == to(bar) + 7200, f"{sym} stop wins the same-bar tie")
            eq(t.R, R_long(E, S0 * (1 - 2 * s), D), f"{sym} net R")
        elif sym == "T4USDT":
            check(tgt > b["O"][e] * 1.05, "T4 target more than 5% above O_e")
            check(t.exit_type == "target" and t.t_exit == to(e) + 7200, "T4 target rests from O_e and fills in bar e")
            eq(t.R, R_long(E, tgt, D, fout=FM), "T4 net R")
        else:
            check(t.exit_type == "time" and t.t_exit == to(e + 12), f"{sym} time exit at O_(e+12)")
            eq(t.R, R_long(E, b["O"][e + 12] * (1 - s), D), f"{sym} net R")
        z = math.log(shock / b["C"][ks - 1]) / np.std(np.diff(np.log(b["C"][ks - 181:ks])), ddof=1)
        eq(t.z, z, f"{sym} z_t", tol=1e-9)


def test_b03_1h_funding_stop():
    """B03 1h on a 1h-interval coin: hourly real settlements; the funding stop closes the trade at the next open"""
    ks = 800
    b, p = b03_coin(ks, 96.0, [(96.0, 96.1, 95.9, 96.0)], n_after=60, blen=H1, a=0.3, start=dn("2021-12-01"))
    sym = "FHUSDT"
    D_ = {sym: agg_daily(b)}
    rate = 0.003
    fund = dict(ts=np.arange(dn("2021-12-01") * DAY, (dn("2021-12-01") + 40) * DAY, H1, dtype=np.int64))
    fund["rate"] = np.full(len(fund["ts"]), rate)
    W = make_world(D_, {sym: 12}, intraday={(sym, "1h"): b}, premium={sym: p}, funding={sym: fund})
    T = run(W, "B03|1h|LA|F1|S2")
    t = one(T, sym + "#1")
    e = ks + 1
    atr = wilder_live(b["H"], b["L"], b["C"])[ks]
    E = b["O"][e] * (1 + S_LA)
    D = E - max(E - 4 * atr, 0.85 * E)
    # Fund at the close of e+j = rate x (O_(e+1) + ... + O_(e+j+1)) (each hourly settlement priced at its bar's open)
    acc, j = 0.0, 0
    while True:
        acc += rate * b["O"][e + j + 1]
        if acc / D >= 0.5:
            break
        j += 1
    check(t.exit_type == "fstop" and t.e == e and t.x == e + j + 1, f"funding stop at O_(e+{j + 1}), got {t.exit_type} x {t.x - e}")
    eq(t.fund, acc, "funding paid up to the exit open (that settlement included)")
    eq(t.R, R_long(E, b["O"][e + j + 1] * (1 - S_LA), D, fund=acc), "net R with funding")


# ================================================================ B05 (§3.5)
B05_S = dn("2021-11-01")


def b05_coin(J, mid, post, n_after=40, jump=135.0):
    """4h path: 100/100.2 alternating, a jump to `jump` at bar J, `mid` rows after it, then post rows, then flat"""
    pre = [100.0 if k % 2 == 0 else 100.2 for k in range(J)]
    rows_ = [(pre[-1], jump + 0.5, pre[-1] * 0.999, jump)] + mid + post
    C = pre + [r[3] for r in rows_] + [rows_[-1][3]] * n_after
    rows = {J + j: r for j, r in enumerate(rows_)}
    return bars(B05_S * DAY, C, H4, rows=rows)


def test_b05_trades_window_cooldown():
    """B05 A0 S2 (short): take-profit market fill, stop and TP in one bar (stop wins), time exit at O_{e+30} with default
    funding slots charged to the short; the 12-bar window that never restarts; the 168 h cooldown"""
    J = 6 * 65 + 2                                             # 2022-01-05 08:00
    mid = [(135, 136.5, 134.8, 136), (136, 137.5, 135.9, 137), (137, 137.2, 133, 133.5)]   # trigger at s = J+3
    specs = {}
    specs["P1USDT"] = b05_coin(J, mid, [(133.5, 134, 132, 132.5), (132, 132.5, 105, 106)] +
                               [(106, 106.3, 105.8, 106.2)] * 20 + [(106.2, 212.5, 106, 212)])
    specs["P2USDT"] = b05_coin(J, mid, [(133.5, 134, 132, 132.5), (132, 150, 100, 120)])
    J3 = J + 60                                                # P3 triggers 10 days later (cap 2: P1 and P2 fill it)
    specs["P3USDT"] = b05_coin(J3, mid, [(133.5, 134, 132.8, 133.2)] + [(133.2, 133.9, 132.6, 133.1)] * 34)
    J5, J6 = J + 120, J + 180
    specs["P5USDT"] = b05_coin(J5, mid, [(133.5, 134, 132, 132.5), (100, 101, 99, 100)])
    specs["P6USDT"] = b05_coin(J6, mid, [(133.5, 134, 132, 132.5), (150, 151, 149, 150)])
    J7 = J + 240                                               # opens through the TP but the same bar reaches the stop
    specs["P7USDT"] = b05_coin(J7, mid, [(133.5, 134, 132, 132.5), (100, 190, 99, 120)])
    rise = [(135 + k - 1, 135 + k + 0.4, (135 + k - 1) * 0.9995, 135 + k) for k in range(1, 13)]
    specs["P4USDT"] = b05_coin(J, rise, [(147, 148.4, 146.9, 148), (148, 149.5, 147.8, 149), (149, 149.2, 145, 145.5),
                                         (145.5, 146, 144, 145)])
    D_ = {s: agg_daily(b) for s, b in specs.items()}
    intr = {(s, "4h"): b for s, b in specs.items()}
    d1 = max(int(v["day"][-1]) for v in D_.values())
    funding = {s: fund_grid(B05_S, d1) for s in specs}
    jday = int(specs["P3USDT"]["t"][J3] // DAY)
    funding["P3USDT"] = fund_grid(B05_S, jday)                 # P3: no real settlement after the jump day
    W = make_world(D_, {s: 60 + i for i, s in enumerate(specs)}, intraday=intr, funding=funding)
    T = run(W, "B05|SA|A0|S2")
    s = S_SA
    for sym in ("P1USDT", "P2USDT", "P3USDT", "P5USDT", "P6USDT", "P7USDT"):
        b = specs[sym]
        t = one(T, sym + "#1")
        Jx = {"P3USDT": J3, "P5USDT": J5, "P6USDT": J6, "P7USDT": J7}.get(sym, J)
        sb = Jx + 3
        e = sb + 1
        atr = wilder_live(b["H"], b["L"], b["C"])[sb]
        E = b["O"][e] * (1 - s)
        Hh = max(b["H"][Jx - 17:sb + 1])
        S0 = min(Hh + atr, 1.30 * E)
        D = S0 - E
        TP = E - 3 * D
        eq(t.E, E, f"{sym} short entry at O_(s+1) x (1 - s)")
        eq(t.S0, S0, f"{sym} S2 = min(H + ATR_s, 1.30 E)")
        eq(t.target, TP, f"{sym} TP = E - 3D")
        check(t.t0_day == int(b["t"][Jx] // DAY), f"{sym} armed at the jump bar")
        if sym == "P1USDT":
            check(t.exit_type == "tp" and t.t_exit == int(b["t"][e + 1]) + 7200, "P1 take-profit in e+1")
            eq(t.R, R_short(E, TP * (1 + s), D), "P1 net R (taker fill with slippage)")
        elif sym == "P2USDT":
            check(t.exit_type == "stop", "P2 stop wins over the TP in the same bar")
            eq(t.R, R_short(E, S0 * (1 + 2 * s), D), "P2 net R")
        elif sym == "P5USDT":
            check(TP >= 100, "P5 opens through the TP")
            check(t.exit_type == "tp" and t.t_exit == int(b["t"][e + 1]) + 7200,
                  "P5 TP gapped at the open: an intrabar fill stamped at open + 2 h (§2.7, J18)")
            eq(t.R, R_short(E, 100 * (1 + s), D), "P5 TP fill min(O, TP) x (1 + s)")
        elif sym == "P7USDT":
            check(TP >= 100 and 190 >= S0 > 100, "P7 opens through the TP and reaches the stop in the same bar")
            check(t.exit_type == "stop" and t.t_exit == int(b["t"][e + 1]) + 7200 and not bool(t.gap_stop),
                  f"P7: the stop-first tie rule applies to a bar that opens through the TP ({t.exit_type})")
            eq(t.R, R_short(E, S0 * (1 + 2 * s), D), "P7 intrabar stop fill")
        elif sym == "P6USDT":
            check(t.exit_type == "stop" and t.t_exit == int(b["t"][e + 1]) and bool(t.gap_stop), "P6 gap through the stop at a 4h open")
            eq(t.R, R_short(E, 150 * (1 + 2 * s), D), "P6 gap fill O x (1 + 2 s)")
        else:
            check(t.exit_type == "time" and t.x == e + 30, "P3 time exit at O_(e+30)")
            # default slots 00/08/16 after the last real settlement (end of the jump day), priced at the 4h open
            tx = int(b["t"][e + 30])
            te = int(b["t"][e])
            slots = [x for x in range(-(-te // 28800) * 28800, tx + 1, 28800) if x > te and x > (jday + 1) * DAY]
            fund = sum(0.0001 * b["O"][(x - B05_S * DAY) // H4] for x in slots)
            check(t.n_default == len(slots) and len(slots) > 0, f"P3 default slots charged: {t.n_default} vs {len(slots)}")
            eq(t.fund, fund, "P3 default funding paid by the short")
            eq(t.R, R_short(E, b["O"][e + 30] * (1 + s), D, fund=fund), "P3 net R")
    # P4: the window from the jump never restarts (no trigger in J+1..J+12); re-armed at J+13, trigger at J+15
    t4 = one(T, "P4USDT#1")
    b4 = specs["P4USDT"]
    check(t4.t0_day == int(b4["t"][J + 13] // DAY) and t4.sig_t == int(b4["t"][J + 15]) + H4,
          f"P4 armed at J+13, trigger at J+15 (got t0 day {lab.dstr(t4.t0_day)})")
    eq(t4.E, b4["O"][J + 16] * (1 - s), "P4 entry")
    # P1: a second rally inside the 168 h cooldown after the exit is never armed
    s1 = W.by_key["P1USDT#1"]
    o = lab.b05_setup(W, s1, "A0")
    q = J + 3 + 2 + 21
    check(bool(o.setup[q]), "P1: the setup holds again at the second jump")
    check(int(o.ct[q]) < one(T, "P1USDT#1").t_exit + 168 * H1, "P1: the second jump is inside the cooldown")
    check((T.symbol == "P1USDT").sum() == 1, "P1: no second trade (cooldown)")


# ================================================================ B04 (§3.4)
def walk_4h(day0, rets, start=100.0, h=0.001, wicks=None):
    """daily log returns -> 4h bars moving geometrically inside each day; wicks {(day, bar): (low or None, high or None)}"""
    C_d = start * np.exp(np.cumsum(rets))
    prev = np.r_[start, C_d[:-1]]
    closes = []
    for p, c in zip(prev, C_d):
        closes += [p * (c / p) ** (j / 6.0) for j in range(1, 7)]
    b = bars(day0 * DAY, np.r_[start, closes][1:], H4, h=h)
    b["O"][0] = start
    b["H"][0] = max(start, b["C"][0]) * (1 + h)
    b["L"][0] = min(start, b["C"][0]) * (1 - h)
    for (d, j), (lo, hi) in (wicks or {}).items():
        i = (d - day0) * 6 + j
        if lo is not None:
            b["L"][i] = lo
        if hi is not None:
            b["H"][i] = hi
    return b


def test_b04_offsets_carry_stop():
    """B04 L56 s0 LS S2: volatility cut (top third), 3 lowest F long / 3 highest F short, four offset paths, carry-over
    at the next cohort of the same offset (X = O, no fee), a stopped leg re-entered with full costs"""
    d0 = dn("2021-08-01")
    t1 = dn("2022-01-03")
    nd = dn("2022-03-15") - d0
    mus = {12: -0.004, 13: -0.002, 14: 0.0, 15: 0.002, 16: 0.004, 17: 0.006}
    intr, D_ = {}, {}
    for i in range(18):
        a = 0.005 + 0.002 * i
        mu = mus.get(i, 0.0005 * (i - 6))
        r = np.array([(mu if d0 + k < t1 else 0.0) + a * (1 if k % 2 == 0 else -1) for k in range(nd)])
        wick = {}
        if i == 12:
            wick = {(dn("2022-01-05"), 2): (1.0, None)}
        sym = f"V{i:02d}USDT"
        b = walk_4h(d0, r, wicks=wick)
        intr[(sym, "4h")] = b
        D_[sym] = agg_daily(b)
    W = make_world(D_, {f"V{i:02d}USDT": 30 + i for i in range(18)}, intraday=intr)
    T = run(W, "B04|L56|s0|LS|S2")
    c0 = T[(T.offset == 0) & (T.rebal_day == t1)]
    got = sorted((r.symbol, r.side) for r in c0.itertuples())
    want = sorted([("V12USDT", 1), ("V13USDT", 1), ("V14USDT", 1), ("V17USDT", -1), ("V16USDT", -1), ("V15USDT", -1)])
    check(got == want, f"first cohort of offset 0: {got}")
    firsts = sorted(T.groupby("offset").rebal_day.min().items())
    check([x[1] for x in firsts] == [t1, t1 + 7, t1 + 14, t1 + 21], f"offsets start on consecutive Mondays: {firsts}")
    s = S_SA
    i0 = lambda sym, day: int((day * DAY - d0 * DAY) // H4)
    # V13 long: carried at the offset-0 cohort of t1 + 28
    b13 = intr[("V13USDT", "4h")]
    a = T[(T.symbol == "V13USDT") & (T.offset == 0)].sort_values("t_entry")
    E = b13["O"][i0("V13USDT", t1)] * (1 + s)
    Ox = b13["O"][i0("V13USDT", t1 + 28)]
    r0 = a.iloc[0]
    eq(r0.E, E, "V13 entry at the Monday open")
    check(r0.exit_type == "carry" and r0.t_exit == (t1 + 28) * DAY, "V13 carried at the next cohort of its offset")
    eq(r0.X, Ox, "carry exit at O, no slippage")
    eq(r0.R, R_long(E, Ox, 0.2 * E, fout=0.0), "carry exit R (no exit fee)")
    r1 = a.iloc[1]
    check(r1.carry_in == 1 and r1.fin == 0.0, "the carried trade has no entry fee")
    eq(r1.E, Ox, "carried entry E = O")
    eq(r1.S0, 0.8 * Ox, "fresh stop from the new E")
    # V12 long: stopped by the wick, flat until expiry, re-entered at t1 + 28 with full costs
    b12 = intr[("V12USDT", "4h")]
    a = T[(T.symbol == "V12USDT") & (T.offset == 0)].sort_values("t_entry")
    E = b12["O"][i0("V12USDT", t1)] * (1 + s)
    r0 = a.iloc[0]
    check(r0.exit_type == "stop" and r0.t_exit == dn("2022-01-05") * DAY + 2 * H4 + 7200, "V12 stopped by the wick")
    eq(r0.R, R_long(E, 0.8 * E * (1 - 2 * s), 0.2 * E), "V12 stop R")
    r1 = a.iloc[1]
    check(r1.rebal_day == t1 + 28 and r1.carry_in == 0 and r1.fin == F, "V12 re-entered with full costs")
    # V17 short: carried
    b17 = intr[("V17USDT", "4h")]
    a = T[(T.symbol == "V17USDT") & (T.offset == 0)].sort_values("t_entry")
    E = b17["O"][i0("V17USDT", t1)] * (1 - s)
    Ox = b17["O"][i0("V17USDT", t1 + 28)]
    eq(a.iloc[0].R, R_short(E, Ox, 0.2 * E, fout=0.0), "V17 short carried")


# ================================================================ R1 (§3.6)
def test_r1_rebalance_carry_switch_stop():
    """R1 A LS S2: 4 lowest F long / 4 highest short, daily rebalance, carry-over, a side switch exits and is NOT
    re-entered at the same open (J7), a deselected leg exits at the open, a short leg stopped by a 4h wick"""
    d0 = dn("2021-09-01")
    nd = dn("2022-02-15") - d0
    k9 = dn("2022-01-09") - d0
    k10 = dn("2022-01-10") - d0
    sw = {0: -0.05, 1: -0.04, 2: -0.03, 4: -0.02, 5: -0.01, 6: 0.0, 7: 0.01, 8: 0.02, 9: 0.03, 3: 0.04}
    intr, D_ = {}, {}
    for i in range(10):
        r = np.array([0.001 * (i + 1) * (1 if k % 2 == 0 else -1) for k in range(nd)])
        r[k9] = (i - 5) * 0.01
        r[k10] = sw[i]
        wick = {}
        sym = f"R{i}USDT"
        b = walk_4h(d0, r)
        if i == 9:
            i11 = (dn("2022-01-11") - d0) * 6
            b["H"][i11 + 2] = b["O"][i11] * 1.2                # above 1.15 E of the leg carried at 01-11
        intr[(sym, "4h")] = b
        D_[sym] = agg_daily(b)
    W = make_world(D_, {f"R{i}USDT": 30 + i for i in range(10)}, intraday=intr)
    log = []
    T = run(W, "R1|A|LS|S2", log=log)
    t10, t11 = dn("2022-01-10"), dn("2022-01-11")
    check(any("void leg (J7 exited at this open) R3USDT#1 side -1 rebalance 2022-01-11" in x for x in log),
          f"the J7 side switch is a logged void leg: {[x for x in log if 'void' in x][:3]}")
    check((T.alt_rank == T.symbol.map(lambda x: 30 + int(x[1]))).all(), "book legs record the rank of their slippage class")
    lab.sanity(W, T, [])
    sel10 = sorted((r.symbol, r.side) for r in T[T.rebal_day == t10].itertuples())
    check(sel10 == sorted([(f"R{i}USDT", 1) for i in (0, 1, 2, 3)] + [(f"R{i}USDT", -1) for i in (6, 7, 8, 9)]),
          f"01-10 book: {sel10}")
    sel11 = sorted((r.symbol, r.side, r.carry_in) for r in T[T.rebal_day == t11].itertuples())
    want = sorted([("R0USDT", 1, 1), ("R1USDT", 1, 1), ("R2USDT", 1, 1), ("R4USDT", 1, 0), ("R9USDT", -1, 1),
                   ("R8USDT", -1, 1), ("R7USDT", -1, 1)])
    check(sel11 == want, f"01-11 book (R3 switched long -> short: not re-entered at the same open): {sel11}")
    s = S_SA
    i0 = lambda day: (day - d0) * 6
    b3 = intr[("R3USDT", "4h")]
    x3 = T[(T.symbol == "R3USDT") & (T.rebal_day == t10)].iloc[0]
    check(x3.exit_type == "rebal" and x3.t_exit == t11 * DAY, "R3 long leg exits at the 01-11 open")
    eq(x3.X, b3["O"][i0(t11)] * (1 - s), "deselected long exit fill")
    b6 = intr[("R6USDT", "4h")]
    x6 = T[(T.symbol == "R6USDT") & (T.rebal_day == t10)].iloc[0]
    check(x6.exit_type == "rebal", "R6 short deselected")
    eq(x6.X, b6["O"][i0(t11)] * (1 + s), "deselected short exit fill")
    eq(x3.R, R_long(x3.E, x3.X, 0.15 * x3.E, fin=x3.fin), "R3 net R (entry fee as recorded: new or carried)")
    eq(x6.R, R_short(x6.E, x6.X, 0.15 * x6.E, fin=x6.fin), "R6 net R")
    b4 = intr[("R4USDT", "4h")]
    n4 = T[(T.symbol == "R4USDT") & (T.rebal_day == t11)].iloc[0]
    eq(n4.E, b4["O"][i0(t11)] * (1 + s), "new long entry with slippage")
    eq(n4.F, -0.02, "formation F = ln(C_(t-1) / C_(t-2))", tol=1e-6)
    b9 = intr[("R9USDT", "4h")]
    s9 = T[(T.symbol == "R9USDT") & (T.rebal_day == t11)].iloc[0]
    E = b9["O"][i0(t11)]
    check(s9.exit_type == "stop" and s9.t_exit == t11 * DAY + 2 * H4 + 7200, "R9 short stopped by the 4h wick")
    eq(s9.R, R_short(E, 1.15 * E * (1 + 2 * s), 0.15 * E, fin=0.0), "R9 stop R (carried entry: no entry fee)")


# ================================================================ R2 (§3.7)
def test_r2_subs_counting():
    """n_t by hand with L in {2, 3}: signalled subs count at their close, open subs count, and a sub whose time exit
    falls on the next open does not (J15)"""
    C = np.array([10.0, 10.5, 10.2, 10.6, 10.4, 11.0, 11.2, 11.1, 10.0, 10.1])
    O = np.r_[C[0], C[:-1]]
    H = np.maximum(O, C) + 0.1
    L = np.minimum(O, C) - 0.1
    live = np.ones(len(C), bool)
    n = lab._r2_subs(O, H, L, C, live, np.array([2, 3], np.int64), 365)
    check(n.tolist() == [0, 0, 0, 2, 0, 2, 2, 1, 0, 0], f"n_t {n.tolist()}")
    n2 = lab._r2_subs(O, H, L, C, live, np.array([2, 3], np.int64), 2)
    check(n2.tolist() == [0, 0, 0, 2, 0, 2, 2, 0, 0, 0], f"n_t with max hold 2: {n2.tolist()}")


def test_r2_netted_trades():
    """R2 NET-3: entry when n_t >= k, signal exit when n < k, hard stop, M20 ratchet ('trail'), fresh crossing"""
    d0 = dn("2021-06-01")
    nd = dn("2022-04-30") - d0
    i1 = dn("2022-01-20") - d0
    # X1: flat then a steady rise; n >= 3 from i1 to i1 + 9, then 2 -> signal exit
    c1 = np.r_[[100.0 + 0.2 * (k % 2) for k in range(i1)], 100 + 0.5 * np.arange(1, nd - i1 + 1)]
    # X2: flat, a jump at i1, a crash at i1 + 3 (hard stop), n stays >= 3, drops at i1 + 10, back at i1 + 11
    c2 = np.r_[[100.0 + 0.2 * (k % 2) for k in range(i1)], [130.0, 130.5, 131.0, 105.0], [105.0] * (nd - i1 - 4)]
    rows2 = {i1 + 3: (131.0, 131.2, 100.0, 105.0)}
    # X3: a rise for 40 days, then a drop through the M20 ratchet
    c3 = np.r_[[100.0 + 0.2 * (k % 2) for k in range(i1)], 100 + 0.5 * np.arange(1, 41), [110.0] * (nd - i1 - 40)]
    D_ = {"X1USDT": daily(d0, c1, h=0.3), "X2USDT": daily(d0, c2, h=0.3, rows=rows2), "X3USDT": daily(d0, c3, h=0.3)}
    W = make_world(D_, {"X1USDT": 30, "X2USDT": 31, "X3USDT": 32}, r2=("X1USDT", "X2USDT", "X3USDT"))
    nn = {"X1USDT": np.zeros(nd, np.int64), "X2USDT": np.zeros(nd, np.int64), "X3USDT": np.zeros(nd, np.int64)}
    nn["X1USDT"][i1:i1 + 10] = 4
    nn["X1USDT"][i1 + 10] = 2
    nn["X2USDT"][i1:i1 + 10] = 5
    nn["X2USDT"][i1 + 10] = 1
    nn["X2USDT"][i1 + 11:i1 + 14] = 3
    nn["X3USDT"][i1:] = 9
    for sym, arr in nn.items():
        s = W.by_key[sym + "#1"]
        b = s.bars["1d"]
        days = b.g0 + np.arange(b.n)
        W.__dict__.setdefault("cache", {})[("r2", s.i)] = lab.SimpleNamespace(
            n=arr[days - d0], days=days, month=lab.month_of_day(days), atr=b.get("atr"), m20=b.get("m20"))
    T = run(W, "R2|TOP20|k3|S2")
    s = S_SA
    t1 = one(T, "X1USDT#1")
    E = D_["X1USDT"]["O"][i1 + 1] * (1 + s)
    check(t1.exit_type == "signal" and t1.t_exit == (d0 + i1 + 11) * DAY, f"X1 signal exit at O after n < k ({t1.exit_type})")
    eq(t1.R, R_long(E, D_["X1USDT"]["O"][i1 + 11] * (1 - s), 0.08 * E), "X1 net R")
    t2 = T[T.symbol == "X2USDT"].sort_values("t_entry")
    check(len(t2) == 2, f"X2: stop, then a fresh crossing re-entry: {len(t2)} trades")
    a = t2.iloc[0]
    E = D_["X2USDT"]["O"][i1 + 1] * (1 + s)
    check(a.exit_type == "stop" and a.t_exit == (d0 + i1 + 3) * DAY + 43200, f"X2 hard stop ({a.exit_type})")
    eq(a.R, R_long(E, 0.92 * E * (1 - 2 * s), 0.08 * E), "X2 stop R")
    check(t2.iloc[1].sig_day == d0 + i1 + 11, "X2 re-entry only after a close with n < k")
    t3 = one(T, "X3USDT#1")
    check(t3.exit_type == "trail", f"X3 exits on the M20 ratchet ({t3.exit_type})")
    b = W.by_key["X3USDT#1"].bars["1d"]
    m20 = b.get("m20")
    u = int(t3.x)
    lv = max(0.92 * t3.E, np.nanmax(m20[int(t3.e):u]))
    eq(t3.X, min(b.O[u], lv) * (1 - 2 * s), "trail exit at the ratcheted level")


# ================================================================ units: funding, metrics, ranks, executability
def test_funding_units():
    """interval detection (§3.5 (5)), the A1 funding leg, a default slot charged to a short (J3)"""
    rt = np.array([0, 8, 16, 17, 18], np.int64) * H1
    rr = np.array([0.0001, 0.0001, 0.0002, -0.0005, 0.0012])
    has, lat, iv = lab.fund_latest_iv(rt, rr, np.array([18 * H1, 16 * H1 + 1800, 30 * H1, 20 * H1]))
    check(has.tolist() == [True, True, False, True], f"has {has.tolist()}")
    check(iv[0] == 1 and iv[1] == 8 and lat[0] == 0.0012, "1h interval at 18:00, 8h at 16:30")
    h0, _, i0 = lab.fund_latest_iv(np.array([5 * H1], np.int64), np.array([0.0001]), np.array([6 * H1]))
    check(bool(h0[0]) and np.isnan(i0[0]), "one settlement: the interval is undefined")
    ts = np.arange(0, 72 * H1 + 1, H1, dtype=np.int64)
    check(lab.a1_funding(ts, np.full(len(ts), 0.0001), int(72 * H1)), "hourly 0.01% = 0.08% per 8h-equivalent")
    ts8 = np.arange(0, 72 * H1 + 1, 8 * H1, dtype=np.int64)
    check(not lab.a1_funding(ts8, np.full(len(ts8), 0.0002), int(72 * H1)), "8h 0.02% is below 0.03%")
    check(not lab.a1_funding(np.array([0, 48, 72], np.int64) * H1, np.array([0.01] * 3), int(72 * H1)),
          "fewer than 3 settlements with a predecessor in the window")
    # a segment with real settlements on its first day only: later 00/08/16 slots are defaults for both sides
    d0 = dn("2022-01-01")
    D_ = {"QQUSDT": daily(d0, [100.0 + k for k in range(5)])}
    W = make_world(D_, {"QQUSDT": 50}, funding={"QQUSDT": dict(ts=np.array([d0 * DAY + 8 * H1, d0 * DAY + 16 * H1]),
                                                                rate=np.array([0.001, 0.002]))})
    s = W.by_key["QQUSDT#1"]
    t0, t1 = d0 * DAY + 4 * H1, (d0 + 2) * DAY + 9 * H1
    # real: 08:00 (0.001 x O_0) and 16:00 (0.002 x O_0); defaults: day 1 00/08/16, day 2 00/08 (each 0.0001 x O_day)
    O = D_["QQUSDT"]["O"]
    want_short = -0.001 * O[0] - 0.002 * O[0] + 0.0001 * (3 * O[1] + 2 * O[2])
    want_long = 0.001 * O[0] + 0.002 * O[0] + 0.0001 * (3 * O[1] + 2 * O[2])
    eq(lab.fund_between(s, "1d", -1, t0, t1), want_short, "short: receives the real rates, pays the default slots")
    eq(lab.fund_between(s, "1d", 1, t0, t1), want_long, "long pays both")
    check(lab.n_default_between(s, t0, t1) == 5, "five default slots")
    eq(lab.fund_between(s, "1d", 1, d0 * DAY + 8 * H1, d0 * DAY + 16 * H1), 0.002 * O[0],
       "boundary: a settlement at t_entry is excluded, at t_exit included")


def test_metrics_t5_alignment():
    """B05 A2: OIV(tau) uses the row stamped <= tau - 15 min (a row stamped T holds the T+5 snapshot), duplicates keep the
    first, zero rows are dropped, no row within 60 minutes of the bound = undefined"""
    t0 = dn("2022-02-01") * DAY
    st = list(range(0, 2 * 3600, 300)) + list(range(4 * 3600, 5 * 3600, 300))
    ct = [(t0 + x) * 1000 for x in st]
    v = [float(x // 60) + 1 for x in st]
    ct.insert(8, (t0 + 35 * 60) * 1000)                       # a second row stamped 00:35 (first kept)
    v.insert(8, 999.0)
    i40 = ct.index((t0 + 40 * 60) * 1000)
    v[i40] = 0.0                                              # 00:40 row has OI value 0 (dropped)
    W = lab.World()
    W.metrics = {"MMUSDT": pd.DataFrame(dict(ct_ms=ct, oiv=v))}
    eq(lab.oiv_at(W, "MMUSDT", t0 + 3600), 46.0, "tau 01:00 -> the row stamped 00:45")
    eq(lab.oiv_at(W, "MMUSDT", t0 + 50 * 60), 36.0, "duplicate stamp 00:35: first row kept")
    eq(lab.oiv_at(W, "MMUSDT", t0 + 55 * 60), 36.0, "00:40 row with OI 0 dropped -> 00:35")
    check(np.isnan(lab.oiv_at(W, "MMUSDT", t0 + 3 * 3600 + 50 * 60)), "no row within 60 min of the bound: undefined")
    eq(lab.oiv_at(W, "MMUSDT", t0 + 4 * 3600 + 20 * 60), 246.0, "04:20 -> 04:05")


def test_ranks_zero_fill_ties():
    """§2.3: QV30 = sum of live QV / 30 (missing days count 0), ties by symbol, BTC/ETH out of alt_rank, R2 filters"""
    d0 = dn("2020-12-01")
    nd = dn("2022-03-01") - d0
    big = lambda q: daily(d0, [100.0 + 0.1 * (k % 2) for k in range(nd)], qv=q)
    A = daily(d0, [100.0 + 0.1 * (k % 2) for k in range(nd)], qv=3e6)
    keep = np.array([(d0 + k) % 3 == 0 for k in range(nd)])
    A = {k: v[keep] for k, v in A.items()}                   # A trades every third day: 10 live days in 30
    D_ = {"BTCUSDT": big(1e9), "ETHUSDT": big(5e8), "AUSDT": A, "BUSDT": big(1e6), "CUSDT": big(2e6)}
    W = lab.build_world(D_, funding={}, listing={s: d0 for s in D_}, states=states_df(d0, d0 + nd),
                        months=(int(np.datetime64("2022-02", "M").astype(np.int64)),) * 2, data_end=d0 + nd - 1)
    R = W.ranks.set_index("symbol")
    check(R.loc["AUSDT"].qv30 == R.loc["BUSDT"].qv30 == 1e6, f"zero-filled QV30: {R.loc['AUSDT'].qv30}")
    check([R.loc[s].rank_all for s in ("BTCUSDT", "ETHUSDT", "CUSDT", "AUSDT", "BUSDT")] == [1, 2, 3, 4, 5],
          f"rank_all with the tie by symbol: {R.rank_all.to_dict()}")
    check([R.loc[s].alt_rank for s in ("BTCUSDT", "ETHUSDT", "CUSDT", "AUSDT", "BUSDT")] == [0, 0, 1, 2, 3], "alt_rank")
    check(R.loc["AUSDT"].median_qv30 == 0.0 and R.loc["CUSDT"].median_qv30 == 2e6, "zero-filled median")
    check(R.loc["CUSDT"].r2_member == 1 and R.loc["AUSDT"].r2_member == 0 and R.loc["BUSDT"].r2_member == 0,
          "R2: listing >= 365 and median >= 2M first")


def test_executability():
    """§7: perp at 0.5%, sized up to the minimum (<= 1%), spot route for a long, not executable; absent symbols; the
    525 USDT notional cap; the R1 5% open-risk cap dropping the smallest |F| first"""
    W = lab.World()
    W.xinfo = {"PPUSDT": dict(mn=5.0, q=0.001), "SZUSDT": dict(mn=15.0, q=0.0), "SPUSDT": dict(mn=50.0, q=0.0),
               "QQUSDT": dict(mn=5.0, q=1.0)}
    m = int(lab.month_of_day([dn("2022-03-01")])[0])
    W.spot = {("SP", m)}
    te = dn("2022-03-01") * DAY
    T = pd.DataFrame(dict(symbol=["PPUSDT", "SZUSDT", "SPUSDT", "SPUSDT", "ABUSDT", "QQUSDT"], ident=["PP", "SZ", "SP", "SP", "AB", "QQ"],
                          side=[1, 1, 1, -1, 1, 1], E=[100.0, 100, 100, 100, 100, 100], D=[10.0, 10, 10, 10, 10, 1],
                          t_entry=[te + i for i in range(6)], t_exit=[te + 10**6] * 6, order=list(range(6)), F=0.0))
    X = lab.executability(W, T, dict(setup="B01"))
    check(X.route.tolist() == ["perp", "sized_up", "spot", "none", "perp", "sized_up"], f"routes {X.route.tolist()}")
    eq(X.notional[1], 15.0, "sized up to MIN_NOTIONAL")
    eq(X.notional[5], 100.0, "minQty x E sets the minimum")
    check(bool(X.xinfo_absent[4]) and X.executable.tolist() == [True, True, True, False, True, True], "flags")
    n = 70
    T2 = pd.DataFrame(dict(symbol=["PPUSDT"] * n, ident=[f"C{i}" for i in range(n)], side=1, E=100.0, D=10.0,
                           t_entry=[te + i for i in range(n)], t_exit=te + 10**6, order=0, F=0.0))
    X2 = lab.executability(W, T2, dict(setup="B01"))
    check(int(X2.executable.sum()) == 60, f"525 USDT notional cap: 60 positions of 8.75, got {int(X2.executable.sum())}")
    T3 = pd.DataFrame(dict(symbol=["SZUSDT"] * 9, ident=[f"C{i}" for i in range(9)], side=1, E=100.0, D=10.0,
                           t_entry=te, t_exit=te + DAY, order=list(range(9)), F=[0.09, -0.08, 0.07, -0.06, 0.05, 0.04, -0.03, 0.02, 0.01],
                           offset=0))
    X3 = lab.executability(W, T3, dict(setup="R1"))
    check(X3.executable.tolist() == [True, True, True, True, True, False, False, False, False],
          f"R1 risk cap drops the 4 smallest |F|: {X3.executable.tolist()}")


def test_freeze_units():
    """J2 funding merge priority; the freeze guard refuses while the commit-2 constants are empty; the stage-2 file rule
    (days overlapping [close_t - 74 h, close_t] of every B05 setup bar); exchangeInfo filter parsing; the underlyingType
    exclusion with its onboard-date rule"""
    raw = pd.DataFrame(dict(symbol="AUSDT", calc_time_ms=[1640995200006, 1640995199990, 1640995200000, 1640995201000,
                                                          1641024000000, 1641024000000, 1641052800000],
                            rate=[0.1, 0.2, 0.3, 0.4, 0.5, np.nan, 0.7],
                            src=["archive", "regimes_pkl", "lab_um", "rest", "archive", "regimes_pkl", "rest"],
                            interval_h=np.nan))
    m, nd = lab.merge_funding_prereg(raw)
    check(m.ts.tolist() == [1640995200, 1641024000, 1641052800], f"settlement hours {m.ts.tolist()}")
    check(m.rate.tolist() == [0.2, 0.5, 0.7] and m.src.tolist() == ["regimes_pkl", "archive", "rest"],
          f"priority funding.pkl > lab um > archive > REST, NaN dropped: {m.rate.tolist()} {m.src.tolist()}")
    check(nd == 1, "one settlement with sources differing by more than 1e-8")
    try:
        lab.freeze_guard()
        raise AssertionError("freeze_guard accepted empty commit-2 constants")
    except SystemExit as e:
        check("not set" in str(e), f"refusal message: {e}")
    J = 6 * 65 + 2
    mid = [(135, 136.5, 134.8, 136), (136, 137.5, 135.9, 137), (137, 137.2, 133, 133.5)]
    b = b05_coin(J, mid, [(133.5, 134, 132, 132.5)])
    W = make_world({"SXUSDT": agg_daily(b)}, {"SXUSDT": 20}, intraday={("SXUSDT", "4h"): b})
    need = lab.stage2_days(W)
    o = lab.b05_setup(W, W.by_key["SXUSDT#1"], "A0")
    want = set()
    for t in np.flatnonzero(o.setup):
        ct = int(o.ct[t])
        want |= {("SXUSDT", lab.dstr(d)) for d in range((ct - 74 * H1) // DAY, ct // DAY + 1)}
    check(len(want) > 0 and set(need) == want, f"stage-2 files: {sorted(need)[:4]} vs {sorted(want)[:4]}")
    js = dict(symbols=[dict(symbol="AUSDT", underlyingType="COIN", onboardDate=1567965300000, status="TRADING", filters=[
        dict(filterType="LOT_SIZE", minQty="0.001"), dict(filterType="MIN_NOTIONAL", notional="20"),
        dict(filterType="PERCENT_PRICE", multiplierUp="1.1000", multiplierDown="0.9000")]),
        dict(symbol="NVDAUSDT", underlyingType="EQUITY", onboardDate=1767225600000, filters=[])])
    pth = os.path.join(os.environ["BATCH2_BASE"], "xinfo.json")
    json.dump(js, open(pth, "w"))
    xi = lab.read_xinfo(pth)
    check(xi["AUSDT"]["mn"] == 20 and xi["AUSDT"]["q"] == 0.001 and xi["AUSDT"]["mup"] == 1.1, f"filters {xi['AUSDT']}")
    check(xi["NVDAUSDT"]["underlying"] == "EQUITY" and xi["NVDAUSDT"]["mn"] == 5.0, "defaults for a symbol without filters")
    ob = dn("2026-01-01")
    a1, a2 = daily(ob - 200, [5.0] * 30), daily(ob - 3, [180.0] * 30)
    d_ = {"NVDAUSDT": {k: np.r_[a1[k], a2[k]] for k in a1}}
    W2 = make_world(d_, {"NVDAUSDT": 30}, xinfo=xi)
    segs = W2.by_sym["NVDAUSDT"]
    check(len(segs) == 2 and not segs[0].excluded and segs[1].excluded, "underlyingType exclusion with the onboard rule")


# ================================================================ regressions of the 18 Oct review (replication, fidelity,
# look-ahead / cost / statistics checks)
def test_read_events_units():
    """read_events returns epoch SECONDS whatever datetime64 unit pandas parses to (pandas 3: [us] once put every
    announcement in 1970); ann_ms gives the release second; a row whose ann_ms is not inside its ann_utc minute is a
    refusal; check_events_range refuses 1970-style or far-future catalogues; without ann_ms the minute is used"""
    base = os.environ["BATCH2_BASE"]
    p = os.path.join(base, "ev_units.csv")
    open(p, "w").write("ann_ms,ann_utc,type,name,sym,how,code,title\n"
                       "1649049710096,2022-04-04 05:21,fut_delist,X,AUSDT,title coins,c1,t\n"
                       "1791958859999,2026-10-14 06:20,monitor,Y,BUSDT,title coins,c2,t\n")
    ev = lab.read_events(p)
    check(ev.ann_s.tolist() == [1649049710, 1791958859], f"release seconds {ev.ann_s.tolist()}")
    check(pd.Timestamp(int(ev.ann_s[0]), unit="s") == pd.Timestamp("2022-04-04 05:21:50"), "2022, not 1970")
    a0, a1 = lab.check_events_range(ev, hi=(dn("2026-10-14") + 2) * DAY)
    check((a0, a1) == (1649049710, 1791958859), "range check passes on a 2022-2026 catalogue")
    try:
        lab.check_events_range(ev.assign(ann_s=ev.ann_s // 1000))
        raise AssertionError("a 1970 catalogue was accepted")
    except SystemExit as e:
        check("outside" in str(e), f"refusal: {e}")
    q = os.path.join(base, "ev_bad.csv")
    open(q, "w").write("ann_ms,ann_utc,type,name,sym,how,code,title\n"
                       "1649049830000,2022-04-04 05:21,delist,X,AUSDT,title coins,c1,t\n")
    try:
        lab.read_events(q)
        raise AssertionError("ann_ms two minutes after ann_utc was accepted")
    except SystemExit as e:
        check("disagree" in str(e), f"refusal: {e}")
    r = os.path.join(base, "ev_noms.csv")
    open(r, "w").write("ann_utc,type,name,sym,how,code,title\n2022-04-04 05:21,delist,X,AUSDT,title coins,c1,t\n")
    check(lab.read_events(r).ann_s.tolist() == [1649049660], "minute fallback in seconds")


def test_extract_ann_seen_layout():
    """freeze's ann_seen extraction on the paper files' real layout: delist events keyed 'code', Upbit notices keyed 'id'
    (skipped and counted, no KeyError); unreadable files are a refusal, not an empty ann_seen.csv"""
    base = os.environ["BATCH2_BASE"]
    sp, pp = os.path.join(base, "state_t.json"), os.path.join(base, "paper_t.json")
    st = {"delist": {"seen": [], "events": [{"code": "c1", "ann_utc": "2026-10-14 06:00", "ann_seen_utc": "2026-10-14 06:03"},
                                            {"code": "c0", "ann_utc": "2026-10-01 01:00", "ann_seen_utc": ""}]}}
    pj = {"strategies": {"delist_short": {"announcements": [{"code": "c1", "ann_utc": "2026-10-14 06:00",
                                                              "ann_seen_utc": "2026-10-14 06:03"}]},
                         "upbit_fade": {"announcements": [{"id": 7, "ann_utc": "2026-10-15 04:40",
                                                            "ann_seen_utc": "2026-10-15 05:03"}] * 3},
                         "thursday_short": {"positions": []}, "spot_listing_fade": {"announcements": []}}}
    json.dump(st, open(sp, "w"))
    json.dump(pj, open(pp, "w"))
    log = []
    sdf = lab.extract_ann_seen(sp, pp, log)
    check(sdf.code.tolist() == ["c1"] and sdf.ann_seen_utc.tolist() == ["2026-10-14 06:03"], f"codes {sdf.to_dict('records')}")
    check("paper.json:upbit_fade': 3" in log[-1], f"skipped entries counted: {log[-1]}")
    try:
        lab.extract_ann_seen(os.path.join(base, "missing.json"), pp, [])
        raise AssertionError("a missing state.json was accepted")
    except SystemExit as e:
        check("unreadable" in str(e), f"refusal: {e}")


def test_freeze_guard_prereg():
    """§0.4: run / causality refuse without the prereg file, with '<fill>' in Appendix A, or with a hash only outside
    Appendix A; with matching Appendix A lines the guard passes and quotes the full hashes and the prereg sha256"""
    import hashlib
    fz = lab.FROZEN
    os.makedirs(fz, exist_ok=True)
    keep = (lab.FROZEN_MANIFEST_SHA256, lab.FROZEN_RANKS_SHA256, lab.FROZEN_STATES_SHA256, lab.STATES_EXPECT,
            os.environ.get("BATCH2_PREREG"))
    h = lambda b: hashlib.sha256(b).hexdigest()
    try:
        data = os.path.join(fz, "x.csv")
        open(data, "wb").write(b"a,b\n1,2\n")
        open(os.path.join(fz, "ranks.csv"), "wb").write(b"month,symbol\n")
        open(os.path.join(fz, "states.csv"), "wb").write(b"date,era\n")
        man = json.dumps({"files": {data: h(b"a,b\n1,2\n")}}).encode()
        open(os.path.join(fz, "manifest.json"), "wb").write(man)
        hm, hr, hs = h(man), h(b"month,symbol\n"), h(b"date,era\n")
        lab.FROZEN_MANIFEST_SHA256, lab.FROZEN_RANKS_SHA256, lab.FROZEN_STATES_SHA256, lab.STATES_EXPECT = hm, hr, hs, hs
        pre = os.path.join(os.environ["BATCH2_BASE"], "prereg_t.md")
        os.environ["BATCH2_PREREG"] = pre                       # set but missing: a refusal, no fallback
        for body, want in (
                (None, "not found"),
                ("# x\n\n## Appendix A: freeze readings\n- `ranks.csv sha256 = <fill at commit 2>`\n## Appendix B\n", "holds"),
                (f"# x\n`ranks.csv sha256 = {hr}` `manifest.json sha256 = {hm}` `states.csv sha256 = {hs}`\n"
                 "## Appendix A: freeze readings\n- `ranks.csv sha256 = <fill>`\n## Appendix B\n", "holds")):
            if body is not None:
                open(pre, "w", encoding="utf-8").write(body)
            try:
                lab.freeze_guard()
                raise AssertionError(f"guard accepted ({want})")
            except SystemExit as e:
                check(want in str(e), f"refusal '{want}': {e}")
        txt = (f"# x\n\n## Appendix A: freeze readings\n- `ranks.csv sha256 = {hr}`\n- `states.csv sha256 = {hs}` (must equal)\n"
               f"- `manifest.json sha256 = {hm}`\n\n## Appendix B: lists\n")
        open(pre, "wb").write(txt.encode("utf-8"))
        out = lab.freeze_guard()
        check(hm in out and hr in out and hs in out and h(txt.encode()) in out and "Appendix A checked" in out,
              f"guard string quotes the full hashes and the prereg sha256: {out}")
    finally:
        (lab.FROZEN_MANIFEST_SHA256, lab.FROZEN_RANKS_SHA256, lab.FROZEN_STATES_SHA256, lab.STATES_EXPECT, pv) = keep
        if pv is None:
            os.environ.pop("BATCH2_PREREG", None)
        else:
            os.environ["BATCH2_PREREG"] = pv
        shutil.rmtree(fz, True)


def _path(O, H, L, C, e, d, E, S0, D, cex=None, texit=-1, tgt=np.nan, tkind=0, ftau=(), fcum=(0.0,), sx=0.0):
    n = len(C)
    return lab.sim_path(np.asarray(O, float), np.asarray(H, float), np.asarray(L, float), np.asarray(C, float), 0, DAY,
                        n - 1, e, d, float(E), sx, F, float(S0), np.zeros(0),
                        np.asarray(cex, np.bool_) if cex is not None else np.zeros(0, np.bool_), texit, float(tgt), tkind,
                        1.05, FM, np.asarray(ftau, np.int64), np.asarray(fcum, float), e * DAY, float(D), 0.5, 1.0, 1.0, -1)


def test_exit_labels_and_gapped_tp():
    """J40: a signal exit and a funding stop decided at the same close are labelled 'signal'; a funding stop decided at
    the close before the time-exit open is labelled 'time' (same fill and funding). J18: a take-profit through which the
    bar opens is an intrabar fill stamped at open + half bar, and the stop still wins when the same bar reaches it"""
    n = 10
    O, H, L, C = [100.0] * n, [101.0] * n, [99.0] * n, [100.0] * n
    cex = np.zeros(n, bool)
    cex[1] = True
    r = _path(O, H, L, C, 1, 1, 100.0, 50.0, 50.0, cex=cex, ftau=[int(1.5 * DAY)], fcum=[0.0, 30.0])
    check(lab.EXIT_NAMES[int(r[0])] == "signal" and r[1] == 2 and r[3] == 2 * DAY, f"signal over fstop: {r[:4]}")
    eq(r[5], 30.0, "the funding of the settlement before the exit is charged")
    r = _path(O, H, L, C, 1, 1, 100.0, 50.0, 50.0, texit=3, ftau=[int(2.5 * DAY)], fcum=[0.0, 30.0])
    check(lab.EXIT_NAMES[int(r[0])] == "time" and r[1] == 3 and r[3] == 3 * DAY, f"time over fstop: {r[:4]}")
    r = _path(O, H, L, C, 1, 1, 100.0, 50.0, 50.0, ftau=[int(2.5 * DAY)], fcum=[0.0, 30.0])
    check(lab.EXIT_NAMES[int(r[0])] == "fstop" and r[1] == 3, f"a lone funding stop keeps its label: {r[:4]}")
    O2, H2, L2, C2 = list(O), list(H), list(L), list(C)
    O2[2], H2[2], L2[2], C2[2] = 60.0, 65.0, 58.0, 62.0
    r = _path(O2, H2, L2, C2, 1, -1, 100.0, 130.0, 30.0, tgt=70.0, tkind=2, sx=0.001)
    check(lab.EXIT_NAMES[int(r[0])] == "tp" and r[3] == 2 * DAY + DAY // 2, f"gapped TP stamped at open + half bar: {r[:4]}")
    eq(r[2], 60.0 * 1.001, "gapped TP fill min(O, TP) x (1 + s)")
    H2[2] = 140.0
    r = _path(O2, H2, L2, C2, 1, -1, 100.0, 130.0, 30.0, tgt=70.0, tkind=2, sx=0.001)
    check(lab.EXIT_NAMES[int(r[0])] == "stop" and r[3] == 2 * DAY + DAY // 2, f"stop first in a gapped-TP bar: {r[:4]}")
    eq(r[2], 130.0 * 1.002, "intrabar stop fill with doubled slippage")


def test_control_ptail_scaling():
    """J44: a set with missing draws has its big-win count scaled to the actual trade count before p_tail; missing
    draws are reported as ctrl_nan_share; with every draw present the plain count is used"""
    Rm = np.array([[4.0, 0.1, -1.0, 0.2], [4.0, np.nan, np.nan, 0.1], [0.5, 0.2, -1.0, 0.3]])
    st = lab.control_stats(Rm, actual_mean=0.0, actual_big=2.0)
    eq(st["p_tail"], 2.0 / 4.0, "set 2: 1 big win in 2 draws = 2 per 4 trades >= the actual 2")
    eq(st["ctrl_big"], (1.0 + 2.0 + 0.0) / 3.0, "scaled mean control big-win count")
    eq(st["ctrl_nan_share"], (0.0 + 0.5 + 0.0) / 3.0, "share of missing draws")
    st2 = lab.control_stats(Rm[[0, 2]], actual_mean=0.0, actual_big=1.0)
    eq(st2["p_tail"], 2.0 / 3.0, "complete sets: the plain count")
    eq(st2["ctrl_nan_share"], 0.0, "no missing draw")


def test_compare_cut_same_day():
    """the causality comparison covers exits during the cut day itself (not only before 00:00 of it); a truncated
    trade force-closed at its own data end is skipped only when that close is not earlier than the full-run exit"""
    cut = dn("2022-03-10")
    base = dict(coin="AUSDT#1", side=1, offset=0, sig_day=cut - 2, sig_t=(cut - 1) * DAY, t_entry=(cut - 1) * DAY, E=100.0,
                D=10.0, X=95.0, R=-0.5, exit_type="stop", forced="")
    full = pd.DataFrame([dict(base, t_exit=cut * DAY + 43200)])
    trunc = pd.DataFrame([dict(base, t_exit=(cut + 1) * DAY - 1, X=97.0, R=-0.3, exit_type="forced", forced="data_end")])
    errs = lab.compare_cut(full, trunc, cut)
    check(len(errs) == 1 and "exit differs" in errs[0], f"a same-day exit difference is caught: {errs}")
    full2 = pd.DataFrame([dict(base, t_exit=(cut + 1) * DAY, exit_type="signal")])
    check(not lab.compare_cut(full2, trunc, cut), "an exit at the next open is not comparable with a data-end close")
    full3 = pd.DataFrame([dict(base, t_exit=(cut + 1) * DAY - 1, X=97.0, R=-0.3, exit_type="forced", forced="delist")])
    check(not lab.compare_cut(full3, trunc.assign(forced="delist"), cut), "identical same-day exits pass")


def test_sanity_slip_class():
    """sanity asserts every trade's slippage = the §2.7 class of its recorded rank"""
    xs = {"Z1USDT": 0.10, "Z2USDT": 0.12}
    post = [(85, 86, 84, 85.5), (85.5, 86, 85, 85.6), (85.6, 86, 85, 85.7)]
    D_ = {s: b01_coin(post, shock=100 * (1 - x)) for s, x in xs.items()}
    W = make_world(D_, {"Z1USDT": 20, "Z2USDT": 60})
    T = pd.concat([run(W, "B01|SA|T2|all|S3"), run(W, "B01|LA|T2|all|S3")], ignore_index=True)
    check(sorted(zip(T.symbol, T.slip)) == [("Z1USDT", S_LA), ("Z2USDT", S_SA)], f"classes {list(zip(T.symbol, T.slip))}")
    lab.sanity(W, T, [])
    try:
        lab.sanity(W, T.assign(slip=S_SA), [])
        raise AssertionError("sanity accepted a wrong class")
    except AssertionError as e:
        check("slippage class" in str(e), f"message: {e}")


def test_books_no_4h_coin_and_flags():
    """J46: a coin without a 4h series stays eligible (8 eligible -> a book forms) and its selected leg is void and
    logged; J45: ann_cov for t < 2022-05-04 only, ann_end after the catalogue's last row; J48: tier data coverage"""
    d0 = dn("2021-09-01")
    nd = dn("2022-05-10") - d0
    intr, D_ = {}, {}
    for i in range(8):
        r = np.array([0.002 * (i - 4) + 0.0005 * (1 if k % 2 == 0 else -1) for k in range(nd)])   # stable ranking
        b = walk_4h(d0, r)
        sym = f"N{i}USDT"
        D_[sym] = agg_daily(b)
        if i > 0:
            intr[(sym, "4h")] = b                               # N0 (lowest F on 01-10) has no 4h series
    ev = pd.DataFrame(dict(sym=["ZZUSDT"], ann_s=[dn("2022-05-03") * DAY + 43200], type=["delist"], code=["z1"]))
    W = make_world(D_, {f"N{i}USDT": 30 + i for i in range(8)}, intraday=intr, events=ev)
    log = []
    T = run(W, "R1|A|LS|S2", log=log)
    t10 = dn("2022-01-10")
    sel = sorted((r.symbol, r.side) for r in T[T.rebal_day == t10].itertuples())
    want = sorted([("N1USDT", 1), ("N2USDT", 1), ("N3USDT", 1), ("N4USDT", -1), ("N5USDT", -1), ("N6USDT", -1),
                   ("N7USDT", -1)])
    check(sel == want, f"8 eligible incl. N0 (no 4h): book of 01-10 {sel}")
    check(any("void leg (no live entry bar) N0USDT#1 side 1 rebalance 2022-01-10" in x for x in log),
          f"N0's void leg is logged: {[x for x in log if 'N0USDT' in x][:2]}")
    a, b_ = T[T.rebal_day == dn("2022-05-03")], T[T.rebal_day == dn("2022-05-04")]
    check(len(a) and len(b_), "trades on both sides of the coverage boundaries")
    check(a.ann_cov.all() and not b_.ann_cov.any(), "ann_cov: t < 2022-05-04 (was <=)")
    check(not a.ann_end.any() and b_.ann_end.all(), "ann_end: the window [t - 30 d, t] ends after the last catalogue row")
    lab.sanity(W, T, [])
    dd = os.path.join(os.environ["BATCH2_BASE"], "covdata")
    os.makedirs(os.path.join(dd, "klines_4h"), exist_ok=True)
    for (sym, tf), bb in intr.items():
        pd.DataFrame(dict(open_time=bb["t"] * 1000)).to_parquet(os.path.join(dd, "klines_4h", f"{sym}.parquet"))
    cov = lab.tier_data_coverage(W, data=dd)
    months = len([m for m in range(int(np.datetime64("2021-12", "M").astype(np.int64)),
                                   int(np.datetime64("2022-05", "M").astype(np.int64)) + 1)])
    check(cov["4h"].startswith(f"{months} coin-months") and "N0USDT" in cov["4h"], f"4h gaps: {cov['4h']}")
    check(cov["1h"].startswith(f"{8 * months} coin-months") and cov["premium"].startswith(f"{8 * months} coin-months"),
          f"1h / premium gaps (alt_rank <= 98, no files): {cov['1h'][:40]} / {cov['premium'][:40]}")


# ================================================================ causality and the end-to-end pipeline (synthetic only)
def agg_bars(b, k):
    """k consecutive bars -> one (O first, H max, L min, C last, volumes summed)"""
    n = len(b["C"]) // k * k
    g = lambda a: np.asarray(a)[:n].reshape(-1, k)
    return dict(t=g(b["t"])[:, 0], O=g(b["O"])[:, 0], H=g(b["H"]).max(1), L=g(b["L"]).min(1), C=g(b["C"])[:, -1],
                V=g(b["V"]).sum(1), QV=g(b["QV"]).sum(1), TBV=g(b["TBV"]).sum(1), TBQ=g(b["TBQ"]).sum(1))


def synth_world(seed=7, n=40, d0=dn("2021-08-01"), d1=dn("2022-06-30")):
    """random 1h walks (4h and 1d aggregated) with shocks and rallies, random premium and funding (two coins on a 1h
    funding interval), ranks COMPUTED from the synthetic QV; a two-month TREND and a weekly VOL state"""
    rng = np.random.default_rng(seed)
    nh = (d1 - d0 + 1) * 24
    t = d0 * DAY + np.arange(nh, dtype=np.int64) * H1
    syms = ["BTCUSDT", "ETHUSDT"] + [f"S{i:02d}USDT" for i in range(n)]
    D_, intr, prem, fund = {}, {}, {}, {}
    for k, sym in enumerate(syms):
        r = rng.normal(0, 0.004, nh)
        for _ in range(8):
            r[rng.integers(900, nh - 60)] -= rng.uniform(0.05, 0.12)
        for _ in range(3):
            j = int(rng.integers(1500, nh - 300))
            r[j:j + 40] += rng.uniform(0.006, 0.01)
            r[j + 40:j + 46] -= 0.02
        C = 100 * np.exp(np.cumsum(r))
        O = np.r_[100.0, C[:-1]]
        H = np.maximum(O, C) * (1 + np.abs(rng.normal(0, 0.002, nh)))
        L = np.minimum(O, C) * (1 - np.abs(rng.normal(0, 0.002, nh)))
        V = (2e5 if k == 0 else (1e5 if k == 1 else 2e4 / (k - 1))) * (1 + np.abs(rng.normal(0, 0.3, nh)))
        QV = C * V
        tb = rng.uniform(0.35, 0.65, nh)
        b1 = dict(t=t, O=O, H=H, L=L, C=C, V=V, QV=QV, TBV=V * tb, TBQ=QV * tb)
        intr[(sym, "1h")] = b1
        b4 = agg_bars(b1, 4)
        intr[(sym, "4h")] = b4
        D_[sym] = agg_daily(b4)
        P = rng.normal(0, 2e-4, nh)
        P[r < -0.04] -= 0.004
        prem[sym] = dict(t=t, P=P)
        step = 1 if k in (5, 6) else 8
        ft = np.arange(d0 * DAY, (d1 + 1) * DAY, step * H1, dtype=np.int64)
        fund[sym] = dict(ts=ft, rate=rng.normal(1e-4, 1.5e-4, len(ft)) * step / 8.0)
    st = states_df(d0, d1)
    mo = lab.month_of_day(st.day.values)
    st["trend"] = np.where(mo % 2 == 0, "BULL", "BEAR")
    st["vol"] = np.where(((st.day.values + 3) // 7) % 2 == 0, "CALM", "VOLATILE")
    months = (int(np.datetime64("2021-12", "M").astype(np.int64)), int(np.datetime64("2022-06", "M").astype(np.int64)))
    spot = {(lab.ident_of(s), m) for s in syms[::2] for m in range(months[0], months[1] + 1)}
    xi = {s: dict(underlying="COIN", onboard_ms=0, mn=5.0 if i % 7 else 20.0, q=0.0, mup=1.15 if i % 3 else 1.05,
                  mdown=0.85) for i, s in enumerate(syms)}
    W = lab.build_world(D_, intraday=intr, premium=prem, funding=fund, listing={s: dn("2020-01-01") for s in syms},
                        xinfo=xi, states=st, spot=spot, months=months, data_end=d1)
    return W


CAUSAL_CELLS = ["B01|LA|T2|all|S3", "B01|SA|T1|all|S1", "B01I|SA|idio|S3", "B03|4h|LA|F1|S2", "B03|1h|SA100|F1|S3",
                "B04|L56|s0|LS|S2", "B05|SA|A0|S2", "R1|A|LS|S2", "R1|B|LONG|S1", "R2|TOP20|k3|S2"]


def test_causality():
    """§10.5 item 2 on synthetic data: 5 random cuts (ranks recomputed on the truncated data), every signal and statistic
    up to the cut and every trade with a signal before it identical; an injected one-day look-ahead must be caught"""
    W = synth_world()
    cells = [cell_of(c) for c in CAUSAL_CELLS]
    counts = {c["id"]: len(lab.run_cell(W, c)) for c in cells}
    check(sum(v > 0 for v in counts.values()) >= 7, f"the causality test must have trades in most cells: {counts}")
    rng = np.random.default_rng(lab.SEED_CUTS)
    cuts = np.sort(rng.integers(dn("2022-02-01"), dn("2022-06-20"), 5))
    errs = lab.causality_check(W, cells, cuts, verbose=False)
    check(not errs, f"{len(errs)} causality differences, e.g. {errs[:5]}")
    lab._MUTATE["on"] = True
    W.cache = {}
    try:
        merr = lab.causality_check(W, [cell_of("B01|LA|T2|all|S3"), cell_of("B01|SA|T2|all|S3")], cuts[:3], verbose=False)
    finally:
        lab._MUTATE["on"] = False
        W.cache = {}
    check(len(merr) > 0, "the injected look-ahead (tomorrow's return in B01) was NOT caught")
    print(f"    trades per cell {counts}; mutation caught with {len(merr)} differences")


def test_pipeline():
    """synthetic end-to-end: every cell (counted and report-only) through run_world, then report"""
    W = synth_world(seed=11)
    out = tempfile.mkdtemp(prefix="b2out_")
    keep = (lab.OUT, lab.N_SETS, lab.BOOT_N)
    lab.OUT, lab.N_SETS, lab.BOOT_N = out, 6, 40
    try:
        cells = lab.all_cells()
        lab.run_world(W, cells, fz="synthetic", s2="synthetic")
        lab.report(lab.SimpleNamespace(commit1="", commit2=""))
        C = pd.read_csv(os.path.join(out, "cells.csv"), keep_default_na=False, na_values=[""], low_memory=False)
        T = pd.read_csv(os.path.join(out, "trades.csv"), keep_default_na=False, na_values=[""], low_memory=False)
        check(C.cell.nunique() == len(cells) and set(C.window) == set(lab.WINDOWS), "cells x windows")
        cv = C[(C.counted == True) & (C.window == "main")]
        check(len(cv) == lab.N_CELLS and set(cv.verdict) <= {"PASS", "WATCH", "FAIL"}, f"verdicts {set(cv.verdict)}")
        for st in ("B01", "B03", "B04", "R1", "R2"):
            check(((T.setup == st) & (T.counted == True)).sum() > 0, f"{st} has trades in the pipeline world")
        check(cv.p_mean.dropna().between(0, 1).all(), "p_mean in [0, 1]")
        # MTM marks telescope: the sum of M_d over the main window = sum of w x R of its trades
        M = pd.read_csv(os.path.join(out, "mtm_daily.csv"))
        for cid in cv[cv.n_eff > 0].cell.head(12):
            msum = M[(M.cell == cid) & (M.window == "main")].M.sum()
            tt = T[(T.cell == cid)]
            eq(msum, float((tt.w * tt.R).sum()), f"MTM sum = sum R for {cid}", tol=1e-7)
        for fn in ("report.md", "wf.csv", "run_meta.json", "trades_stress.csv", "trades_spot.csv"):
            check(os.path.exists(os.path.join(out, fn)), f"{fn} written")
        check(len(os.listdir(os.path.join(out, "equity"))) >= 1, "equity PNGs written")
        rep = open(os.path.join(out, "report.md")).read()
        check("Counted cells: PASS" in rep and "J1" in rep and "J48" in rep, "report sections")
        for sec in ("Executable-only results", "Spot sensitivity", "Control diagnostics", "Stage-2 manifest",
                    "swing universe B"):
            check(sec in rep, f"report section '{sec}'")
        code = lab.code_sha256()
        for fn in ("cells.csv", "trades.csv", "mtm_daily.csv", "wf.csv", "trades_stress.csv"):
            d = pd.read_csv(os.path.join(out, fn), nrows=5)
            check("code_sha256" in d and (d.code_sha256 == code).all(), f"{fn} records code_sha256")
        check(cv.ctrl_nan_share.dropna().between(0, 1).all(), "ctrl_nan_share in [0, 1]")
        bk = cv[cv.setup.isin(["B04", "R1"]) & (cv.n_eff > 0)]
        check(len(bk) and bk.p_mean_costfree.between(0, 1).all() and bk.carry_share.between(0, 1).all(),
              "book control diagnostics (cost-free p_mean, carry shares)")
        print(f"    pipeline: {len(T)} trades, verdicts {cv.verdict.value_counts().to_dict()}")
    finally:
        lab.OUT, lab.N_SETS, lab.BOOT_N = keep
        shutil.rmtree(out, True)


# ================================================================ runner
def main(argv):
    names = [k for k in globals() if k.startswith("test_")]
    if argv and argv[0] == "quick":
        names = [n for n in names if n not in ("test_causality", "test_pipeline")]
    elif argv:
        names = ["test_" + a if not a.startswith("test_") else a for a in argv]
    ok = 0
    fails = []
    t0 = time.time()
    for nm in names:
        t1 = time.time()
        try:
            globals()[nm]()
            ok += 1
            print(f"PASS {nm} ({time.time() - t1:.1f}s)", flush=True)
        except Exception:
            fails.append(nm)
            print(f"FAIL {nm}\n{traceback.format_exc()}", flush=True)
    print(f"\n{ok}/{len(names)} tests passed ({time.time() - t0:.0f}s; numba {lab.HAVE_NUMBA})")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
