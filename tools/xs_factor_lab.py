"""Round 4 research (owner 15 Oct 2026: "ok close it, find other strategies that can work"): cross-sectional factors on
Binance USDT-M perps + a funding-settlement timing effect. Research only on the lab VM: public data already there (4h klines of
all 879 perps incl. delisted, /opt/lab/strategy_lab/data/u4h; funding history /opt/lab/research/funding-carry/funding_um.csv);
no keys, no orders. Chart patterns are closed (tools/rs_*_lab.py): these ideas rest on risk premia and flows instead.

A. CROSS-SECTIONAL FACTORS, weekly, dollar-neutral long-short.
   Universe at each rebalance day d (every 7th day from 2022-03-07 UTC): perps with >= 60 days of history, a close on d, ranked
   top N by mean daily quote volume over d-29..d (N 30 or 60); stablecoin, index and commodity perps excluded.
   Signal from data up to d's close; long the 20% with the LOW signal, short the 20% with the HIGH signal (min 3 a side), equal
   weight, 0.5 gross per side; enter at d+1's open, exit at d+8's open (a coin that stops trading exits at its last close).
   Funding actually paid/received over the hold (real history; 0.01%/8h if missing). Costs on every rebalance's turnover: taker
   0.05% + slippage (0.02% BTC/ETH, 0.04% others) per unit traded.
   Factors (direction fixed in advance, from the literature: low-risk, lottery and crowding premia):
     funding   mean daily funding over L (3, 14 d)         long low funding / short high (carry + crowding)
     lowvol    stdev of daily returns over L (30, 90 d)    long low vol / short high vol (betting against beta)
     max       max daily return over L (14, 30 d)          long low MAX / short high MAX (lottery demand)
     skew      skewness of daily returns over L (30, 90 d) long low skew / short high skew
     size      mean quote volume over L (30, 90 d)         long small / short large (within the universe)
     attention mean quote volume 7d / 90d or 3d / 30d       long quiet / short sudden attention
     age       days since the perp's first bar             long old / short young (supply overhang of new listings)
     fundchg   mean funding 3d minus 30d                   long falling / short rising funding (crowding builds)
   28 variants (factor x lookback x N).
B. FUNDING-SETTLEMENT TIMING, 4h bars, top-60 universe of the day. Rates normalised to 8 h. Signal = the PREVIOUS settlement's
   rate (known in advance). "pre": the 4h bar that ends at the next settlement, SHORT if the signal >= +X, LONG if <= -X
   (holders close before paying). "post": the 4h bar that starts at the settlement, LONG if the just-settled rate >= +X, SHORT if
   <= -X (selling pressure released). X = 0.03% or 0.10%. Round trip taker 0.05% x 2 + slippage x 2; no funding (flat at the
   settlement instant). 4 variants.

PRE-REGISTERED (before any result; never loosened afterwards):
  Periods: DESIGN 2022-03..2024-12, HOLDOUT 2025-01..2026-09 (by entry time).
  Multiple testing: 32 variants here + 60 earlier cross-sectional tests (xs-reversal/xs-momentum) = 92 -> t >= sqrt(2 ln 92) = 3.01.
  PASS (A): design weekly t >= 3.01 and annualised Sharpe >= 1.0 after costs and funding; HOLDOUT mean > 0, weekly t >= 1.0,
            Sharpe >= 0.5. PASS (B): design daily t >= 3.01, mean >= +0.05% per trade net; HOLDOUT mean > 0, t >= 1.0.
  WATCH (paper only): design t >= 2.0 and holdout t >= 1.0 with a positive mean. A pass goes to forward paper (owner rule),
  then engine strategy + engine-reviewer + owner OK + code; never straight to live.

    python xs_factor_lab.py build | run | selftest
"""
import os, sys, json, math, glob, time, datetime as dt
import numpy as np
import pandas as pd

U4H = os.environ.get("XS_U4H", "/opt/lab/strategy_lab/data/u4h")
FUND = os.environ.get("XS_FUND", "/opt/lab/research/funding-carry/funding_um.csv")
BASE = os.environ.get("XS_BASE", "/opt/lab/research/xs4")
OUT = os.path.join(BASE, "out")
DAY = 86400000
START = pd.Timestamp("2022-01-01", tz="UTC")
REB0 = pd.Timestamp("2022-03-07", tz="UTC")               # a Monday, after 60 days of history
SPLIT = pd.Timestamp("2025-01-01", tz="UTC")
END = pd.Timestamp("2026-10-01", tz="UTC")
TAKER = 0.0005
SLIP = {"BTCUSDT": 0.0002, "ETHUSDT": 0.0002}             # others 0.0004
FUND_DEFAULT = 0.0003                                     # per day (0.01% / 8 h) when the history has no row
EXCLUDE = ("USDC", "FDUSD", "TUSD", "USDP", "BUSD", "USDE", "USD1", "DAI", "BTCDOM", "DEFI", "FOOTBALL", "BLUEBIRD",
           "XAU", "XAG", "XPT", "XPD", "PAXG", "EUR", "GBP", "AUD", "JPY")
N_TESTS = 92
T_BAR = math.sqrt(2 * math.log(N_TESTS))
FACTORS = [("funding", 3), ("funding", 14), ("lowvol", 30), ("lowvol", 90), ("max", 14), ("max", 30), ("skew", 30), ("skew", 90),
           ("size", 30), ("size", 90), ("attention", 7), ("attention", 3), ("age", 0), ("fundchg", 3)]
UNIVERSES = (30, 60)


# ---------------------------------------------------------------- data
def excluded(sym):
    base = sym[:-4] if sym.endswith("USDT") else sym
    return any(base == x or base.startswith(x) and x in ("BTCDOM", "DEFI", "FOOTBALL", "BLUEBIRD") for x in EXCLUDE) or not sym.endswith("USDT")


def build():
    """daily panel (UTC days) from the 4h bars: open, close, quote volume; daily funding sum; per-settlement funding table"""
    os.makedirs(OUT, exist_ok=True)
    days = pd.date_range(START, END - pd.Timedelta(days=1), freq="D")
    d0 = int(START.value // 10**6) // DAY
    syms = sorted(os.path.basename(f)[:-4] for f in glob.glob(os.path.join(U4H, "*.pkl")))
    syms = [s for s in syms if not excluded(s)]
    nd, ns = len(days), len(syms)
    O = np.full((nd, ns), np.nan); C = np.full((nd, ns), np.nan); QV = np.full((nd, ns), np.nan)
    H = np.full((nd, ns), np.nan); L = np.full((nd, ns), np.nan)                     # daily high/low for the stops
    first = np.full(ns, 10**9)
    for j, s in enumerate(syms):
        x = pd.read_pickle(os.path.join(U4H, s + ".pkl"))
        if not len(x):
            continue
        x = x.sort_values("t")
        di = (x.t.values // DAY - d0).astype(np.int64)
        first[j] = di.min()
        keep = (di >= 0) & (di < nd)
        x, di = x[keep], di[keep]
        if not len(x):
            continue
        g = pd.DataFrame({"d": di, "o": x.o.values, "h": x.h.values, "l": x.l.values, "c": x.c.values,
                          "qv": x.v.values * x.c.values}).groupby("d")
        idx = g.size().index.values
        O[idx, j] = g.o.first().values; C[idx, j] = g.c.last().values; QV[idx, j] = g.qv.sum().values
        H[idx, j] = g.h.max().values; L[idx, j] = g.l.min().values
    f = pd.read_csv(FUND)
    f = f[f.symbol.isin(syms)]
    f["ts"] = (f.calc_time.values + 1800000) // 3600000 * 3600000          # round to the hour
    f["d"] = f.ts // DAY - d0
    F = np.full((nd, ns), np.nan)
    pos = {s: j for j, s in enumerate(syms)}
    fd = f[(f.d >= 0) & (f.d < nd)].groupby(["d", "symbol"]).rate.sum().reset_index()
    F[fd.d.values.astype(int), fd.symbol.map(pos).values] = fd.rate.values
    f8 = f[["symbol", "ts", "interval_h", "rate"]].copy()
    f8["r8"] = f8.rate * 8.0 / f8.interval_h.clip(lower=1)
    f8.to_pickle(os.path.join(BASE, "funding_events.pkl"))
    np.savez(os.path.join(BASE, "panel.npz"), days=days.values.astype("datetime64[ns]").astype(np.int64), syms=np.array(syms),
             O=O, C=C, QV=QV, F=F, H=H, L=L, first=first)
    print("panel", nd, "days x", ns, "perps; funding rows", len(f))


def load_panel():
    z = np.load(os.path.join(BASE, "panel.npz"), allow_pickle=False)
    return {k: z[k] for k in z.files}


# ---------------------------------------------------------------- A: factors
def signals(P, name, L):
    C = pd.DataFrame(P["C"]); QV = pd.DataFrame(P["QV"]); F = pd.DataFrame(P["F"])
    r = C / C.shift(1) - 1
    Ff = F.fillna(FUND_DEFAULT).where(C.notna())
    if name == "funding":
        return Ff.rolling(L, min_periods=max(2, L // 2)).mean()
    if name == "lowvol":
        return r.rolling(L, min_periods=L // 2).std()
    if name == "max":
        return r.rolling(L, min_periods=L // 2).max()
    if name == "skew":
        return r.rolling(L, min_periods=L // 2).skew()
    if name == "size":
        return QV.rolling(L, min_periods=L // 2).mean()
    if name == "attention":
        long_ = 90 if L == 7 else 30
        return QV.rolling(L, min_periods=L).mean() / QV.rolling(long_, min_periods=long_ // 2).mean()
    if name == "age":
        d = np.arange(len(C))[:, None]
        return pd.DataFrame(-(d - P["first"][None, :]).astype(float)).where(C.notna())   # young = high signal
    if name == "fundchg":
        return Ff.rolling(3, min_periods=2).mean() - Ff.rolling(30, min_periods=15).mean()
    raise ValueError(name)


def atr_daily(P, n=14):
    """Wilder ATR of the daily bars (data up to and including each day)"""
    H, L, C = P["H"], P["L"], P["C"]
    cp = np.vstack([np.full((1, C.shape[1]), np.nan), C[:-1]])
    tr = np.fmax(H - L, np.fmax(np.abs(H - cp), np.abs(L - cp)))
    return pd.DataFrame(tr).ewm(alpha=1.0 / n, min_periods=n).mean().values


def backtest(P, sig, N, q=0.2, weigh=None, stop=None):
    """weekly long-low/short-high book (or weights from weigh(d, universe)); returns per-week records.
    stop = None | ("pct", x) | ("atr", k): every position gets an exchange-style stop at entry -/+ x (or k x ATR14 of the
    signal day, as a fraction of its close): hit when the day's low/high touches it, fill at the stop or at the open if that
    day opened beyond it, taker + slippage; the coin stays flat until the next rebalance."""
    O, C, QV, F = P["O"], P["C"], P["QV"], P["F"]
    days = pd.to_datetime(P["days"], utc=True)
    nd, ns = C.shape
    slip = np.array([SLIP.get(s, 0.0004) for s in P["syms"]])
    qv30 = pd.DataFrame(QV).rolling(30, min_periods=20).mean().values
    S = sig.values
    hist = np.arange(nd)[:, None] - P["first"][None, :]
    if stop is not None:
        Hh, Ll = P["H"], P["L"]
        atr = atr_daily(P) if stop[0] == "atr" else None
    w_old = np.zeros(ns)
    recs = []
    d = int((REB0 - days[0]).days)
    while d + 8 < nd:
        ok = (hist[d] >= 60) & np.isfinite(C[d]) & np.isfinite(qv30[d]) & np.isfinite(S[d]) & np.isfinite(O[d + 1])
        cand = np.flatnonzero(ok)
        if len(cand) >= 10:
            uni = cand[np.argsort(-qv30[d, cand])[:N]]
            if weigh is None:
                k = max(3, int(round(q * len(uni))))
                order = uni[np.argsort(S[d, uni], kind="stable")]
                longs, shorts = order[:k], order[-k:]
                w = np.zeros(ns); w[longs] = 0.5 / k; w[shorts] = -0.5 / k
            else:
                w = weigh(d, uni)
                longs, shorts = np.flatnonzero(w > 0), np.flatnonzero(w < 0)
            ret = np.zeros(ns); fund = np.zeros(ns); stopped = np.zeros(ns, bool); scost = 0.0
            for j in np.concatenate([longs, shorts]):
                px = O[d + 1:d + 9, j]                    # opens d+1..d+8
                cl = C[d + 1:d + 8, j]
                exitp, held = None, 7
                if stop is not None:
                    sd = 1.0 if w[j] > 0 else -1.0
                    x = stop[1] if stop[0] == "pct" else (stop[1] * atr[d, j] / C[d, j] if np.isfinite(atr[d, j]) else 0.10)
                    sp = px[0] * (1 - sd * x)
                    for k in range(7):
                        dd = d + 1 + k
                        if not (np.isfinite(Ll[dd, j]) and np.isfinite(Hh[dd, j])):
                            break
                        if (sd > 0 and Ll[dd, j] <= sp) or (sd < 0 and Hh[dd, j] >= sp):
                            o_ = O[dd, j]
                            exitp = o_ if (k > 0 and np.isfinite(o_) and sd * (o_ - sp) < 0) else sp   # gap through -> open
                            stopped[j] = True; held = k
                            scost += abs(w[j]) * (TAKER + slip[j])
                            break
                if exitp is None:
                    if np.isfinite(px[-1]):
                        exitp = px[-1]
                    else:                                 # stopped trading: exit at the last close we have
                        good = np.flatnonzero(np.isfinite(cl))
                        exitp = cl[good[-1]] if len(good) else px[0]
                ret[j] = exitp / px[0] - 1
                fr = F[d + 1:d + 8, j]
                live = np.isfinite(cl)
                fund[j] = np.where(np.isfinite(fr), fr, FUND_DEFAULT)[:held][live[:held]].sum()
            turnover = np.abs(w - w_old)
            cost = float((turnover * (TAKER + slip)).sum()) + scost
            gross = float((w * ret).sum())
            fpnl = float(-(w * fund).sum())
            net = gross + fpnl - cost
            wiped = net <= -1                             # a short squeeze ate the whole book (e.g. MYX +1263% in Sep 2025)
            recs.append(dict(t=days[d + 1], gross=gross, funding=fpnl, cost=cost, net=max(net, -1.0), wiped=wiped,
                             npos=len(longs) + len(shorts), nstop=int(stopped.sum()),
                             long=float(ret[longs].mean()) if len(longs) else 0.0, short=float(ret[shorts].mean()) if len(shorts) else 0.0,
                             ic=float(pd.Series(S[d, uni]).rank().corr(pd.Series([O[min(d + 8, nd - 1), j] / O[d + 1, j] - 1 for j in uni]).rank()))))
            if wiped:
                break                                     # the account is gone: no later weeks
            w_old = w * (1 + ret) / max(0.05, 1 + gross)  # drifted weights for the next turnover
            w_old[stopped] = 0.0                          # stopped coins are already flat
        d += 7
    return pd.DataFrame(recs)


def wstats(x):
    n = len(x)
    if n < 3:
        return dict(n=n, mean=0.0, t=0.0, sharpe=0.0, ann=0.0, mdd=0.0)
    m, s = x.mean(), x.std(ddof=1)
    eq = (1 + x).cumprod()
    return dict(n=n, mean=float(m), t=float(m / s * math.sqrt(n)) if s > 0 else 0.0, sharpe=float(m / s * math.sqrt(52)) if s > 0 else 0.0,
                ann=float((1 + m) ** 52 - 1), mdd=float((1 - eq / eq.cummax()).max()))


# ---------------------------------------------------------------- B: funding-settlement timing
def funding_timing(P, X):
    """per-trade records for the pre/post rules at threshold X (8h-normalised)"""
    fe = pd.read_pickle(os.path.join(BASE, "funding_events.pkl"))
    syms = list(P["syms"])
    days = pd.to_datetime(P["days"], utc=True)
    d0 = int(days[0].value // 10**6) // DAY
    qv30 = pd.DataFrame(P["QV"]).rolling(30, min_periods=20).mean().values
    top = {}
    for d in range(len(days)):
        row = qv30[d]
        ok = np.flatnonzero(np.isfinite(row))
        top[d] = set(ok[np.argsort(-row[ok])[:60]]) if len(ok) else set()
    out = {"pre": [], "post": []}
    for s, g in fe.groupby("symbol"):
        if s not in syms:
            continue
        j = syms.index(s)
        x = pd.read_pickle(os.path.join(U4H, s + ".pkl")).sort_values("t")
        bars = dict(zip(x.t.values, zip(x.o.values, x.h.values, x.l.values, x.c.values)))
        slip = SLIP.get(s, 0.0004)
        cost = 2 * (TAKER + slip)

        def rec(t0, d_, b):                               # gross return, adverse excursion (for a stop inside the bar), cost
            o, h, l, c = b
            return (t0, d_ * (c / o - 1) - cost, d_ * (c / o - 1), (h / o - 1) if d_ < 0 else (1 - l / o), cost)
        g = g.sort_values("ts")
        ts, r8 = g.ts.values, g.r8.values
        for i in range(1, len(ts)):
            day = int(ts[i] // DAY - d0)
            if day < 1 or day >= len(days) or j not in top.get(day - 1, ()):
                continue
            prev = r8[i - 1]                              # known before settlement i
            pre_bar = bars.get(ts[i] - 4 * 3600000)       # the 4h bar ending at settlement i
            if pre_bar and abs(prev) >= X:
                out["pre"].append(rec(ts[i] - 4 * 3600000, -1.0 if prev > 0 else 1.0, pre_bar))
            post_bar = bars.get(ts[i])                    # the 4h bar starting at settlement i
            if post_bar and abs(r8[i]) >= X:
                out["post"].append(rec(ts[i], 1.0 if r8[i] > 0 else -1.0, post_bar))
    return {k: pd.DataFrame(v, columns=["ts", "net", "r", "adv", "cost"]) for k, v in out.items()}


def with_stop(df, s):
    """the same trades with a stop s inside the 4h bar: a touch loses s (no target, so the order inside the bar is irrelevant)"""
    return df.assign(net=np.where(df.adv >= s, -s, df.r) - df.cost)


def tstats(df, lo, hi):
    x = df[(df.ts >= lo) & (df.ts < hi)]
    if len(x) < 3:
        return dict(n=len(x), mean=0.0, t=0.0)
    daily = x.groupby(x.ts // DAY).net.sum()
    alldays = np.zeros(int((hi - lo) // DAY)); idx = (daily.index.values - lo // DAY).astype(int)
    alldays[idx[(idx >= 0) & (idx < len(alldays))]] = daily.values[(idx >= 0) & (idx < len(alldays))]
    sd = alldays.std(ddof=1)
    return dict(n=len(x), mean=float(x.net.mean()), t=float(alldays.mean() / sd * math.sqrt(len(alldays))) if sd > 0 else 0.0)


# ---------------------------------------------------------------- run + report
def run():
    P = load_panel()
    rows = []
    for name, L in FACTORS:
        sig = signals(P, name, L)
        for N in UNIVERSES:
            df = backtest(P, sig, N)
            df.to_pickle(os.path.join(OUT, f"wk_{name}{L}_N{N}.pkl"))
            des, hol = df[df.t < SPLIT], df[df.t >= SPLIT]
            r = dict(id=f"{name}|L{L}|N{N}", design=wstats(des.net), hold=wstats(hol.net),
                     wiped=str(df.t[df.wiped].iloc[0].date()) if df.wiped.any() else "",
                     d_gross=float(des.gross.mean() * 52), d_fund=float(des.funding.mean() * 52), d_cost=float(des.cost.mean() * 52),
                     h_gross=float(hol.gross.mean() * 52), h_fund=float(hol.funding.mean() * 52),
                     d_long=float(des.long.mean() * 52), d_short=float(des.short.mean() * 52),
                     h_long=float(hol.long.mean() * 52), h_short=float(hol.short.mean() * 52), ic=float(df.ic.mean()))
            rows.append(r)
            print(r["id"], "design t %.2f SR %.2f | hold t %.2f SR %.2f" % (r["design"]["t"], r["design"]["sharpe"], r["hold"]["t"], r["hold"]["sharpe"]), flush=True)
    lo, mid, hi = int(REB0.value // 10**6), int(SPLIT.value // 10**6), int(END.value // 10**6)
    trows = []
    for X in (0.0003, 0.0010):
        ev = funding_timing(P, X)
        for k, df in ev.items():
            trows.append(dict(id=f"settle-{k}|X{X * 100:.2f}%", design=tstats(df, lo, mid), hold=tstats(df, mid, hi)))
            print(trows[-1], flush=True)
    json.dump({"factors": rows, "timing": trows}, open(os.path.join(OUT, "results.json"), "w"), default=float)
    report(rows, trows)


def report(rows, trows):
    L = []
    P = L.append
    P(f"# Round 4: cross-sectional factors + funding-settlement timing ({dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC)\n")
    P(f"Pre-set bar: t >= {T_BAR:.2f} (92 tests), factor Sharpe >= 1.0 design; holdout mean > 0, t >= 1.0 (factor Sharpe >= 0.5).\n")
    passA = [r for r in rows if r["design"]["t"] >= T_BAR and r["design"]["sharpe"] >= 1.0 and r["hold"]["mean"] > 0 and r["hold"]["t"] >= 1.0 and r["hold"]["sharpe"] >= 0.5]
    passB = [r for r in trows if r["design"]["t"] >= T_BAR and r["design"]["mean"] >= 0.0005 and r["hold"]["mean"] > 0 and r["hold"]["t"] >= 1.0]
    watch = [r for r in rows + trows if r["design"]["t"] >= 2.0 and r["hold"]["t"] >= 1.0 and r["hold"]["mean"] > 0 and r not in passA + passB]
    P(f"**PASS: factors {len(passA)}, timing {len(passB)}. WATCH (paper only): {len(watch)}.** " +
      " ".join(f"`{r['id']}`" for r in passA + passB + watch) + "\n")
    P("## A. Factors (weekly long-short, after costs and funding; annual figures = weekly mean x 52)\n")
    P("A book that loses 100% in one week is WIPED (column 'Wiped'): the simulation stops there, as the account would.\n")
    P("| Variant | Design t | Design Sharpe | Design %/yr | Hold t | Hold Sharpe | Hold %/yr | Hold max DD | Wiped | gross/funding/cost %/yr (design) | long/short leg %/yr (design; hold) | IC |")
    P("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for r in sorted(rows, key=lambda r: -r["design"]["t"]):
        d, h = r["design"], r["hold"]
        P(f"| {r['id']} | {d['t']:.2f} | {d['sharpe']:.2f} | {d['mean'] * 5200:+.1f} | {h['t']:.2f} | {h['sharpe']:.2f} | {h['mean'] * 5200:+.1f} | "
          f"{h['mdd'] * 100:.0f}% | {r['wiped'] or '-'} | {r['d_gross'] * 100:+.1f}/{r['d_fund'] * 100:+.1f}/{-r['d_cost'] * 100:.1f} | "
          f"{r['d_long'] * 100:+.0f}/{r['d_short'] * 100:+.0f}; {r['h_long'] * 100:+.0f}/{r['h_short'] * 100:+.0f} | {r['ic']:+.3f} |")
    P("\n## B. Funding-settlement timing (per 4h trade, after costs)\n")
    for r in trows:
        P(f"- `{r['id']}` DESIGN n {r['design']['n']}, {r['design']['mean'] * 100:+.3f}%/trade, t {r['design']['t']:.2f} | "
          f"HOLDOUT n {r['hold']['n']}, {r['hold']['mean'] * 100:+.3f}%/trade, t {r['hold']['t']:.2f}")
    open(os.path.join(OUT, "report.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L))


# ---------------------------------------------------------------- round 5: volatility-scaled time-series momentum portfolio
ROUND5 = """Round 5 (owner 15 Oct, same request; the scout's best-evidenced idea, PRE-REGISTERED here before its run):
  weekly time-series momentum PORTFOLIO on the top-N perps by 30-day quote volume (N 1 = BTC in practice, 10, 30): each coin
  long if its L-day return (L 30, 90) is positive, short if negative; weight 1/N ("flat") or min(2, 40% / its annualised
  EWMA vol (lambda 0.94, data to d)) / N ("volscaled", Harvey et al. 2018; Grobys et al. 2025 for crypto momentum crashes).
  Same execution, costs, funding and wipe rule as A. 12 variants; the lab's earlier trade-based tsmom tests (~30) count too ->
  bar design weekly t >= 3.0 and Sharpe >= 1.0; HOLDOUT mean > 0, t >= 1.0, Sharpe >= 0.5, never wiped. WATCH: design
  t >= 2.0 and holdout t >= 1.0 (paper only)."""


def tsmom_weights(P, L, scaled, cap=2.0, target=0.40):
    C = pd.DataFrame(P["C"])
    r = C / C.shift(1) - 1
    mom = (C / C.shift(L) - 1).values
    vol = (r.ewm(alpha=0.06, min_periods=20).std() * math.sqrt(365)).values

    def weigh(d, uni):
        w = np.zeros(C.shape[1])
        sgn = np.sign(np.nan_to_num(mom[d, uni]))
        v = vol[d, uni]
        size = np.minimum(cap, target / np.where(np.isfinite(v) & (v > 0), v, np.inf)) if scaled else np.ones(len(uni))
        w[uni] = sgn * size / len(uni)
        return w
    return weigh


def run5():
    P = load_panel()
    rows = []
    for L in (30, 90):
        for N in (1, 10, 30):
            for scaled in (0, 1):
                df = backtest(P, pd.DataFrame(P["C"]), N, weigh=tsmom_weights(P, L, scaled))
                des, hol = df[df.t < SPLIT], df[df.t >= SPLIT]
                rows.append(dict(id=f"tsmom|L{L}|N{N}|{'volscaled' if scaled else 'flat'}", design=wstats(des.net), hold=wstats(hol.net),
                                 wiped=str(df.t[df.wiped].iloc[0].date()) if df.wiped.any() else "",
                                 d_fund=float(des.funding.mean() * 52), d_cost=float(des.cost.mean() * 52)))
                print(rows[-1]["id"], rows[-1]["design"], rows[-1]["hold"], flush=True)
    ok = [r for r in rows if r["design"]["t"] >= 3.0 and r["design"]["sharpe"] >= 1.0 and r["hold"]["mean"] > 0
          and r["hold"]["t"] >= 1.0 and r["hold"]["sharpe"] >= 0.5 and not r["wiped"]]
    wt = [r for r in rows if r not in ok and r["design"]["t"] >= 2.0 and r["hold"]["t"] >= 1.0 and r["hold"]["mean"] > 0]
    L_ = [f"# Round 5: volatility-scaled time-series momentum portfolio ({dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC)\n",
          ROUND5 + "\n", f"**PASS {len(ok)}, WATCH {len(wt)}** " + " ".join(f"`{r['id']}`" for r in ok + wt) + "\n",
          "| Variant | Design t | Design Sharpe | Design %/yr | Design max DD | Hold t | Hold Sharpe | Hold %/yr | Hold max DD | Wiped | funding/cost %/yr (design) |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: -r["design"]["t"]):
        d, h = r["design"], r["hold"]
        L_.append(f"| {r['id']} | {d['t']:.2f} | {d['sharpe']:.2f} | {d['mean'] * 5200:+.1f} | {d['mdd'] * 100:.0f}% | {h['t']:.2f} | {h['sharpe']:.2f} | "
                  f"{h['mean'] * 5200:+.1f} | {h['mdd'] * 100:.0f}% | {r['wiped'] or '-'} | {r['d_fund'] * 100:+.1f}/{-r['d_cost'] * 100:.1f} |")
    open(os.path.join(OUT, "report5.md"), "w").write("\n".join(L_) + "\n")
    print("\n".join(L_))


# ---------------------------------------------------------------- round 6: crowd positioning + every strategy with stops
ROUND6 = """Round 6 (owner 15 Oct: "test the crowd positioning idea too" and "Every trade must have a stop loss. Re-do those
strategies with multiple levels of stop loss"). PRE-REGISTERED here before its run.
  Crowd positioning (Binance futures 'metrics' files, data.binance.vision): the 5-min row stamped <= 23:45 UTC of each weekly
  rebalance day (a row stamped T holds the T+5 snapshot, so this one is complete before the day closes), top-60 universe:
    crowd      global account long/short ratio            long the crowd's least-liked / short its favourites
    crowd_chg  7-day log change of that ratio             long where the crowd turned short / short where it piled in
    oi_chg     7-day log change of open interest value    long falling leverage / short rising leverage
    toptrader  top-trader ACCOUNT long/short ratio        contrarian (following top traders lost on 9 Oct)
  Every position of every book carries a stop: 5%, 10%, 20% from entry, or 2.5 x ATR14 (daily) of the signal day; stop
  touched on the day's low/high, fill at the stop or at the open on a gap, taker + slippage; flat until the next rebalance.
  Re-done with the 4 stops: round 4 factors (28), round 5 trend books (12), crowd (8); funding-settlement trades (4) with stops
  of 0.5%, 1%, 2% inside their 4h bar. No-stop rows are reference only and can never pass.
  Tests: 92 + 12 (round 5) + 4 x (28 + 12 + 8) + 3 x 4 = 308 -> design t >= sqrt(2 ln 308) = 3.38.
  PASS: design t >= 3.38 and Sharpe >= 1.0 (timing: mean >= +0.05%/trade), HOLDOUT mean > 0, t >= 1.0, Sharpe >= 0.5
  (books), never wiped. WATCH (paper only): design t >= 2.0, holdout t >= 1.0 and mean > 0."""
T_BAR6 = math.sqrt(2 * math.log(308))
STOPS = (("pct", 0.05), ("pct", 0.10), ("pct", 0.20), ("atr", 2.5))
CROWD = (("crowd", "glob", False), ("crowd_chg", "glob", True), ("oi_chg", "oi", True), ("toptrader", "top_acc", False))


def rebalance_days(P):
    days = pd.to_datetime(P["days"], utc=True)
    d, out = int((REB0 - days[0]).days), []
    while d + 8 < len(days):
        out.append(d)
        d += 7
    return out


def build_metrics(N=60, threads=8):
    """weekly snapshots of the positioning metrics for every coin that was in the top-N universe on a rebalance day"""
    import io, zipfile, requests
    from concurrent.futures import ThreadPoolExecutor
    P = load_panel()
    days = pd.to_datetime(P["days"], utc=True)
    qv30 = pd.DataFrame(P["QV"]).rolling(30, min_periods=20).mean().values
    hist = np.arange(len(days))[:, None] - P["first"][None, :]
    jobs = set()
    for d in rebalance_days(P):
        ok = (hist[d] >= 60) & np.isfinite(P["C"][d]) & np.isfinite(qv30[d]) & np.isfinite(P["O"][d + 1])
        cand = np.flatnonzero(ok)
        for j in cand[np.argsort(-qv30[d, cand])[:N]]:
            for dd in (d, d - 7):
                jobs.add((str(P["syms"][j]), str(days[dd].date())))
    path = os.path.join(BASE, "metrics.pkl")
    have = pd.read_pickle(path) if os.path.exists(path) else pd.DataFrame(columns=["sym", "day"])
    done = set(zip(have.sym, have.day))
    todo = sorted(jobs - done)
    print(len(jobs), "snapshots needed,", len(todo), "to fetch", flush=True)
    sess = requests.Session()

    def fetch(job):
        s, day = job
        u = f"https://data.binance.vision/data/futures/um/daily/metrics/{s}/{s}-metrics-{day}.zip"
        for _ in range(3):
            try:
                r = sess.get(u, timeout=30)
                if r.status_code == 404:
                    return (s, day, np.nan, np.nan, np.nan, np.nan)
                r.raise_for_status()
                with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                    df = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])))
                df = df[df.create_time.astype(str) <= f"{day} 23:45:00"]
                if not len(df):
                    return (s, day, np.nan, np.nan, np.nan, np.nan)
                x = df.iloc[-1]
                return (s, day, float(x.sum_open_interest_value), float(x.count_toptrader_long_short_ratio),
                        float(x.count_long_short_ratio), float(x.sum_taker_long_short_vol_ratio))
            except Exception:
                time.sleep(2)
        return None
    rows = []
    with ThreadPoolExecutor(threads) as ex:
        for i, r in enumerate(ex.map(fetch, todo)):
            if r:
                rows.append(r)
            if i % 2000 == 0:
                print(i, "fetched", flush=True)
    new = pd.DataFrame(rows, columns=["sym", "day", "oi", "top_acc", "glob", "taker"])
    pd.concat([have, new]).to_pickle(path)
    print("metrics rows", len(have) + len(new), "missing", int(new.glob.isna().sum()))


def crowd_signal(P, col, change):
    M = pd.read_pickle(os.path.join(BASE, "metrics.pkl")).dropna(subset=[col])
    days = pd.to_datetime(P["days"], utc=True)
    pos = {str(s): j for j, s in enumerate(P["syms"])}
    di = {str(d.date()): i for i, d in enumerate(days)}
    M = M[(M[col] > 0) & M.day.isin(di) & M.sym.isin(pos)]
    V = np.full(P["C"].shape, np.nan)
    V[M.day.map(di).values.astype(int), M.sym.map(pos).values.astype(int)] = np.log(M[col].values)
    if change:
        S = np.full_like(V, np.nan)
        S[7:] = V[7:] - V[:-7]                            # 7-day change, both snapshots taken before their day closed
        return pd.DataFrame(S)
    return pd.DataFrame(V)


def book_row(rid, df, stop):
    des, hol = df[df.t < SPLIT], df[df.t >= SPLIT]
    return dict(id=rid, stop=stop, design=wstats(des.net), hold=wstats(hol.net),
                wiped=str(df.t[df.wiped].iloc[0].date()) if df.wiped.any() else "",
                stop_rate=float(df.nstop.sum() / max(1, df.npos.sum())))


def stop_name(st):
    return "none" if st is None else (f"{st[1] * 100:.0f}%" if st[0] == "pct" else f"{st[1]}xATR")


def run6():
    P = load_panel()
    books, trows = [], []
    jobs = [(f"{n}|L{L}|N{N}", lambda n=n, L=L: signals(P, n, L), N, None) for n, L in FACTORS for N in UNIVERSES]
    jobs += [(f"tsmom|L{L}|N{N}|{'volscaled' if sc else 'flat'}", lambda: pd.DataFrame(P["C"]), N, tsmom_weights(P, L, sc))
             for L in (30, 90) for N in (1, 10, 30) for sc in (0, 1)]
    jobs += [(f"{n}|N{N}", lambda col=col, ch=ch: crowd_signal(P, col, ch), N, None) for n, col, ch in CROWD for N in UNIVERSES]
    for rid, mk, N, weigh in jobs:
        sig = mk()
        stops = ((None,) + STOPS) if rid.split("|")[0] in [c[0] for c in CROWD] else STOPS
        for st in stops:
            books.append(book_row(rid, backtest(P, sig, N, weigh=weigh, stop=st), stop_name(st)))
            b = books[-1]
            print(rid, b["stop"], "design t %.2f | hold t %.2f | stopped %.0f%% %s" % (b["design"]["t"], b["hold"]["t"], b["stop_rate"] * 100, b["wiped"]), flush=True)
    lo, mid, hi = int(REB0.value // 10**6), int(SPLIT.value // 10**6), int(END.value // 10**6)
    for X in (0.0003, 0.0010):
        for k, df in funding_timing(P, X).items():
            for s in (0.005, 0.01, 0.02):
                x = with_stop(df, s)
                trows.append(dict(id=f"settle-{k}|X{X * 100:.2f}%", stop=f"{s * 100:.1f}%", design=tstats(x, lo, mid), hold=tstats(x, mid, hi),
                                  stop_rate=float((df.adv >= s).mean())))
    json.dump({"books": books, "timing": trows}, open(os.path.join(OUT, "results6.json"), "w"), default=float)
    ok = [b for b in books if b["stop"] != "none" and b["design"]["t"] >= T_BAR6 and b["design"]["sharpe"] >= 1.0 and b["hold"]["mean"] > 0
          and b["hold"]["t"] >= 1.0 and b["hold"]["sharpe"] >= 0.5 and not b["wiped"]]
    ok += [r for r in trows if r["design"]["t"] >= T_BAR6 and r["design"]["mean"] >= 0.0005 and r["hold"]["mean"] > 0 and r["hold"]["t"] >= 1.0]
    wt = [b for b in books + trows if b["stop"] != "none" and b not in ok and b["design"]["t"] >= 2.0 and b["hold"]["t"] >= 1.0 and b["hold"]["mean"] > 0]
    L_ = [f"# Round 6: crowd positioning + every strategy with stop losses ({dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC)\n",
          ROUND6 + "\n", f"**PASS {len(ok)}, WATCH {len(wt)}** " + " ".join(f"`{b['id']} stop {b['stop']}`" for b in ok + wt) + "\n",
          "## Books (weekly; annual figures = weekly mean x 52)\n",
          "| Strategy | Stop | Stopped | Design t | Design Sharpe | Design %/yr | Design max DD | Hold t | Hold Sharpe | Hold %/yr | Hold max DD | Wiped |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for b in sorted(books, key=lambda b: -b["design"]["t"]):
        d, h = b["design"], b["hold"]
        L_.append(f"| {b['id']} | {b['stop']} | {b['stop_rate'] * 100:.0f}% | {d['t']:.2f} | {d['sharpe']:.2f} | {d['mean'] * 5200:+.1f} | {d['mdd'] * 100:.0f}% | "
                  f"{h['t']:.2f} | {h['sharpe']:.2f} | {h['mean'] * 5200:+.1f} | {h['mdd'] * 100:.0f}% | {b['wiped'] or '-'} |")
    L_ += ["\n## Funding-settlement trades with stops (per 4h trade, after costs)\n"]
    for r in trows:
        L_.append(f"- `{r['id']}` stop {r['stop']} (hit {r['stop_rate'] * 100:.0f}%): DESIGN n {r['design']['n']}, {r['design']['mean'] * 100:+.3f}%/trade, "
                  f"t {r['design']['t']:.2f} | HOLDOUT n {r['hold']['n']}, {r['hold']['mean'] * 100:+.3f}%/trade, t {r['hold']['t']:.2f}")
    open(os.path.join(OUT, "report6.md"), "w").write("\n".join(L_) + "\n")
    print("\n".join(L_[:4]))


# ---------------------------------------------------------------- self-check
def selftest():
    """synthetic panel: a signal that is minus next week's return must earn (long low = long winners); a random one ~0;
    the backtest must not see the future (signal = next week's return computed one day too late earns nothing extra)"""
    rng = np.random.default_rng(1)
    nd, ns = 400, 40
    days = pd.date_range("2022-01-01", periods=nd, freq="D", tz="UTC")
    r = rng.normal(0, 0.03, (nd, ns))
    C = 100 * np.cumprod(1 + r, axis=0)
    O = np.vstack([C[:1], C[:-1]])                        # open = previous close
    P = dict(O=O, C=C, QV=np.full((nd, ns), 1e6) + rng.random((nd, ns)), F=np.full((nd, ns), 0.0001), first=np.zeros(ns, int),
             days=days.values.astype("datetime64[ns]").astype(np.int64), syms=np.array([f"S{i}USDT" for i in range(ns)]))
    fwd = np.full((nd, ns), np.nan)
    fwd[:-8] = O[8:] / O[1:-7] - 1                         # the return the book earns from a signal at d
    good = backtest(P, pd.DataFrame(-fwd), 30)
    rand = backtest(P, pd.DataFrame(rng.normal(size=(nd, ns))), 30)
    assert good.gross.mean() > 0.02, good.gross.mean()
    assert abs(rand.gross.mean()) < 0.01, rand.gross.mean()
    assert (good.cost > 0).all() and (good.funding < 0.001).all()
    sq = dict(P, O=O.copy(), C=C.copy())                  # a coin the book always shorts goes x40 in one day -> wiped, stop
    sq["C"][200:, 0] *= 40; sq["O"][201:, 0] *= 40
    hot = np.zeros((nd, ns)); hot[:, 0] = 1.0
    wipe = backtest(sq, pd.DataFrame(hot + rng.normal(0, 0.01, (nd, ns))), 30)
    assert wipe.wiped.iloc[-1] and wipe.net.iloc[-1] == -1.0 and wipe.t.iloc[-1] < days[210], wipe.tail(2)
    sq["H"], sq["L"] = np.fmax(sq["O"], sq["C"]) * 1.002, np.fmin(sq["O"], sq["C"]) * 0.998
    capped = backtest(sq, pd.DataFrame(hot + rng.normal(0, 0.01, (nd, ns))), 30, stop=("pct", 0.10))
    assert not capped.wiped.any() and capped.net.min() > -0.1 and capped.nstop.sum() > 0, capped.net.min()   # the stop caps it
    tw = backtest(P, pd.DataFrame(C), 30, weigh=tsmom_weights(P, 30, 1))  # momentum book runs, weights capped at 2/N
    assert len(tw) > 40 and (tw.cost >= 0).all()
    print("selftest ok: perfect-foresight gross %.3f/wk, random %.4f/wk, cost %.4f/wk" % (good.gross.mean(), rand.gross.mean(), good.cost.mean()))


if __name__ == "__main__":
    {"build": build, "run": run, "run5": run5, "metrics": build_metrics, "run6": run6, "selftest": selftest}[sys.argv[1]]()
