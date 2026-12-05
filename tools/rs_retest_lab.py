"""1-minute support/resistance break-and-retest backtest on USDT-M perps (owner 15 Oct 2026). Research only: public data, no keys,
no orders. Runs on the lab VM (/opt/lab/research/rs1m); needs numpy, pandas, numba, matplotlib.

The owner's idea, made mechanical:
  LONG: a "stable" resistance = at least T swing highs (pivot strength k bars each side) within tol = 0.3 x ATR14 of each other,
  the last touch within L = 360 bars, never closed through. A 1m close above it by 0.1 x ATR = breakout (optional filters: breakout
  volume >= 1.5 x the 60-bar average; close above the 1m EMA200). Then the old resistance must act as support within W = 30 bars:
    mode 1 "confirm": a bar trades back to the level (low <= level + tol), closes at or above it and closes green -> buy the next
                      bar's open (taker); stop = the lowest low since the breakout - sm x ATR.
    mode 2 "limit":   a resting buy limit at the level fills when price trades below it (maker); stop = level - sm x ATR.
  A close below level - tol before the entry cancels the setup. Target = RR x risk (resting limit, maker); time exit after
  H = 240 bars (4 h). SHORT = the mirror image (support breaks down, retest from below holds).
  Same-bar stop and target -> stop first; on a limit fill bar only the stop counts; gaps through the stop fill at the open.
  Costs: taker 0.05% + slippage (0.01% BTC/ETH, 0.02% others) on market fills and stops, maker 0.02% on limit fills/targets.
  One position per symbol at a time. Results in R (1R = the amount risked) after costs.

Pre-registered before the run (the lab's rule: never loosen the bar after seeing results):
  DESIGN = 2024-10-01 .. 2026-03-31 UTC (XAU from its Dec 2025 listing), HOLDOUT = 2026-04-01 .. 2026-09-30.
  512 variants x (pooled + 7 symbols) = 4,096 tests -> design daily t >= sqrt(2 ln 4096) = 4.08, n >= 150, mean >= +0.10R,
  PF >= 1.2; then HOLDOUT n >= 100, mean >= +0.05R, PF >= 1.1. Only a pass goes to forward paper (owner rule: paper first).

Other chart timeframes (owner 15 Oct: "try similar for a 3m chart and 15m chart"): RS_TF=3 or RS_TF=15 builds UTC-aligned
N-minute candles from the same 1m data (o first, h max, l min, c last, v sum) and runs the same rules with the same BAR counts
(L 360, W 30, H 240 bars, ATR14, EMA200, volume SMA60), so a 15m level is up to 90 h old and the time exit is 60 h. Output in
out/tf<N>. The bar is raised for the 3 timeframes tested: 512 x 8 x 3 = 12,288 tests -> design t >= 4.34.

    python rs_retest_lab.py download | run | charts | selftest          (RS_TF=3 python rs_retest_lab.py run)
"""
import io, os, sys, json, math, time, zipfile, itertools, datetime as dt
import numpy as np

BASE = os.environ.get("RS_BASE", "/opt/lab/research/rs1m")
TF = int(os.environ.get("RS_TF", "1"))                    # chart timeframe in minutes, built from the 1m data
DATA, OUT = os.path.join(BASE, "data"), os.path.join(BASE, "out") if TF == 1 else os.path.join(BASE, "out", f"tf{TF}")
SYMS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "XRPUSDT", "DOGEUSDT", "SUIUSDT", "XAUUSDT"]
SLIP = {"BTCUSDT": 0.0001, "ETHUSDT": 0.0001}            # others 0.0002
FEE_M, FEE_T = 0.0002, 0.0005
START, END = (2024, 10), (2026, 9)
SPLIT_MS = int(dt.datetime(2026, 4, 1, tzinfo=dt.timezone.utc).timestamp() * 1000)
L, TOL_M, BRK_M, W, H, MAXSTOP = 360, 0.3, 0.1, 30, 240, 0.03
GRID = dict(k=(5, 15), T=(2, 3), vol=(0.0, 1.5), trend=(0, 1), mode=(1, 2), sm=(0.5, 1.0), rr=(1.0, 1.5, 2.0, 3.0), minstop=(0.0, 0.0015))
N_TESTS = 512 * 8 * (1 if TF == 1 else 3)
T_BAR = math.sqrt(2 * math.log(N_TESTS))

try:
    from numba import njit
except ImportError:                                       # selftest without numba (slow but correct)
    def njit(*a, **k):
        return (lambda f: f) if not (a and callable(a[0])) else a[0]


# ---------------------------------------------------------------- data
def months():
    y, m = START
    while (y, m) <= END:
        yield y, m
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)


def download():
    import requests, pandas as pd
    os.makedirs(DATA, exist_ok=True)
    for s in SYMS:
        path = os.path.join(DATA, s + ".npz")
        if os.path.exists(path):
            print(s, "cached"); continue
        parts = []
        for y, m in months():
            u = f"https://data.binance.vision/data/futures/um/monthly/klines/{s}/1m/{s}-1m-{y}-{m:02d}.zip"
            r = requests.get(u, timeout=120)
            if r.status_code == 404:
                continue
            r.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:
                raw = z.read(z.namelist()[0]).decode()
            df = pd.read_csv(io.StringIO(raw), header=None, usecols=range(6), names=["t", "o", "h", "l", "c", "v"])
            df = df[pd.to_numeric(df["t"], errors="coerce").notna()].astype(float)      # newer files carry a header row
            parts.append(df)
            print(s, y, m, len(df), flush=True)
        df = pd.concat(parts).drop_duplicates("t").sort_values("t")
        np.savez(path, t=df.t.values.astype(np.int64), o=df.o.values, h=df.h.values, l=df.l.values, c=df.c.values, v=df.v.values)


def load(s):
    z = np.load(os.path.join(DATA, s + ".npz"))
    B = {k: z[k] for k in z.files}
    return B if TF == 1 else resample(B, TF)


def resample(B, n):
    """UTC-aligned n-minute candles (Binance aligns 3m/15m klines the same way); a bucket with missing minutes keeps what it has"""
    key = B["t"] // (n * 60000)
    start = np.flatnonzero(np.r_[True, key[1:] != key[:-1]])
    end = np.r_[start[1:], len(key)] - 1
    return dict(t=key[start] * n * 60000, o=B["o"][start], h=np.maximum.reduceat(B["h"], start), l=np.minimum.reduceat(B["l"], start),
                c=B["c"][end], v=np.add.reduceat(B["v"], start))


# ---------------------------------------------------------------- indicators
@njit(cache=True)
def atr_w(h, l, c, n):
    a = np.full(len(c), np.nan)
    s = 0.0
    for i in range(len(c)):
        tr = h[i] - l[i] if i == 0 else max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
        if i < n:
            s += tr
            if i == n - 1:
                a[i] = s / n
        else:
            a[i] = (a[i - 1] * (n - 1) + tr) / n
    return a


@njit(cache=True)
def ema(x, n):
    e = np.empty(len(x))
    k = 2.0 / (n + 1)
    e[0] = x[0]
    for i in range(1, len(x)):
        e[i] = e[i - 1] + k * (x[i] - e[i - 1])
    return e


def vol_sma(v, n=60):                                     # mean of the n bars BEFORE each bar
    cs = np.concatenate(([0.0], np.cumsum(v)))
    out = np.full(len(v), np.nan)
    out[n:] = (cs[n:-1] - cs[:-n - 1]) / n
    return out


# ---------------------------------------------------------------- signals (long side; shorts = the same on negated prices)
@njit(cache=True)
def detect(o, h, l, c, v, atr, em, vs, k, T, L, tol_m, brk_m, W, vol_m, trend, mode):
    """events: entry_bar, entry_px, stop_ref, atr, level, breakout_bar, signal_bar, zone_first_bar"""
    n = len(c)
    ZM = 4096
    zl = np.zeros(ZM); zn = np.zeros(ZM, np.int64); zf = np.zeros(ZM, np.int64); zt = np.zeros(ZM, np.int64)
    nz = 0                                                # active zones are zl[:nz] (compact; removal swaps in the last one)
    out = np.empty((n // 20 + 16, 8))
    m = 0
    w_on = False; w_lv = 0.0; w_tb = 0; w_min = 0.0; w_atr = 0.0; w_zf = 0
    for t in range(max(300, 2 * k + 1), n - 1):
        a = atr[t]
        if not (a > 0):
            continue
        tol = tol_m * a
        if w_on:                                          # 1) retest of the broken level (bars after the breakout bar)
            if t > w_tb + W:
                w_on = False
            elif mode == 1:
                if l[t] < w_min:
                    w_min = l[t]
                if c[t] < w_lv - tol:
                    w_on = False
                elif l[t] <= w_lv + tol and c[t] >= w_lv and c[t] > o[t]:
                    out[m, 0] = t + 1; out[m, 1] = o[t + 1]; out[m, 2] = w_min; out[m, 3] = a
                    out[m, 4] = w_lv; out[m, 5] = w_tb; out[m, 6] = t; out[m, 7] = w_zf
                    m += 1
                    w_on = False
            else:
                if l[t] < w_lv:
                    out[m, 0] = t; out[m, 1] = min(w_lv, o[t]); out[m, 2] = w_lv; out[m, 3] = w_atr
                    out[m, 4] = w_lv; out[m, 5] = w_tb; out[m, 6] = t; out[m, 7] = w_zf
                    m += 1
                    w_on = False
        i = t - k                                         # 2) swing high at i, confirmed now (k bars each side)
        hi = h[i]
        ok = True
        for j in range(i - k, i):
            if h[j] >= hi:
                ok = False
                break
        if ok:
            for j in range(i + 1, t + 1):
                if h[j] > hi:
                    ok = False
                    break
        if ok:
            best = -1; bd = 1e300
            for z in range(nz):
                d = abs(hi - zl[z])
                if d <= tol and d < bd:
                    bd = d; best = z
            if best >= 0:
                zn[best] += 1; zt[best] = i
                if hi > zl[best]:
                    zl[best] = hi
            elif nz < ZM:
                zl[nz] = hi; zn[nz] = 1; zf[nz] = i; zt[nz] = i
                nz += 1
        bz = -1; blv = -1e300; bzf = 0                    # 3) breakouts (close beyond level + buffer), expiry
        z = 0
        while z < nz:
            drop = False
            if t - zt[z] > L:
                drop = True
            elif c[t] > zl[z] + brk_m * a:
                if zn[z] >= T and zl[z] > blv:
                    blv = zl[z]; bz = z; bzf = zf[z]
                drop = True
            if drop:
                nz -= 1
                zl[z] = zl[nz]; zn[z] = zn[nz]; zf[z] = zf[nz]; zt[z] = zt[nz]
            else:
                z += 1
        if bz >= 0 and not w_on:
            if (vol_m <= 0 or v[t] >= vol_m * vs[t]) and (trend == 0 or c[t] > em[t]):
                w_on = True; w_lv = blv; w_tb = t; w_min = 1e300; w_atr = a; w_zf = bzf
    return out[:m]


@njit(cache=True)
def sim(o, h, l, c, ev, dirs, sm, rr, H, minstop, maxstop, fee_m, fee_t, slip, mode):
    """ev sorted by entry bar; one position at a time. rows: entry_bar, exit_bar, R_net, R_gross, stop_pct, exit_type
    (1 stop, 2 target, 3 time), dir, event index"""
    n = len(c)
    res = np.empty((len(ev), 8))
    m = 0
    last = -1
    for e in range(len(ev)):
        eb = int(ev[e, 0])
        if eb <= last or eb >= n:
            continue
        d = dirs[e]; px = ev[e, 1]; a = ev[e, 3]
        stop = ev[e, 2] - d * sm * a
        risk = d * (px - stop)
        if not (risk > 0):
            continue
        sp = risk / px
        if sp < minstop or sp > maxstop:
            continue
        tgt = px + d * rr * risk
        fin = fee_m if mode == 2 else fee_t + slip
        ex = 0.0; xt = 0; xb = eb
        end = min(n - 1, eb + H - 1)
        for j in range(eb, end + 1):
            if d > 0:
                if l[j] <= stop:
                    ex = o[j] if (j > eb and o[j] < stop) else stop; xt = 1; xb = j
                    break
                if (j > eb or mode == 1) and h[j] >= tgt:
                    ex = tgt; xt = 2; xb = j
                    break
            else:
                if h[j] >= stop:
                    ex = o[j] if (j > eb and o[j] > stop) else stop; xt = 1; xb = j
                    break
                if (j > eb or mode == 1) and l[j] <= tgt:
                    ex = tgt; xt = 2; xb = j
                    break
            if j == end:
                ex = c[j]; xt = 3; xb = j
        fout = fee_m if xt == 2 else fee_t + slip
        g = d * (ex - px) / risk
        res[m, 0] = eb; res[m, 1] = xb; res[m, 2] = g - (px * fin + ex * fout) / risk; res[m, 3] = g
        res[m, 4] = sp; res[m, 5] = xt; res[m, 6] = d; res[m, 7] = e
        m += 1
        last = xb
    return res[:m]


def events(B, k, T, vol, trend, mode):
    """both sides, sorted by entry bar: (ev, dirs) in real prices"""
    a = (B["o"], B["h"], B["l"], B["c"], B["v"], B["atr"], B["ema"], B["vs"])
    up = detect(*a, k, T, L, TOL_M, BRK_M, W, vol, trend, mode)
    dn = detect(-B["o"], -B["l"], -B["h"], -B["c"], B["v"], B["atr"], -B["ema"], B["vs"], k, T, L, TOL_M, BRK_M, W, vol, trend, mode)
    dn = dn.copy()
    dn[:, [1, 2, 4]] *= -1
    ev = np.vstack([up, dn])
    dirs = np.concatenate([np.ones(len(up)), -np.ones(len(dn))])
    order = np.argsort(ev[:, 0], kind="stable")
    return ev[order], dirs[order]


def prep(s):
    B = load(s)
    B["atr"] = atr_w(B["h"], B["l"], B["c"], 14)
    B["ema"] = ema(B["c"], 200)
    B["vs"] = vol_sma(B["v"])
    B["slip"] = SLIP.get(s, 0.0002)
    return B


# ---------------------------------------------------------------- stats
def agg_new(nd):
    return dict(n=0, sum=0.0, gp=0.0, gl=0.0, wins=0, gsum=0.0, daily=np.zeros(nd))


def agg_add(A, R, days, gross):
    A["n"] += len(R); A["sum"] += float(R.sum()); A["gp"] += float(R[R > 0].sum()); A["gl"] += float(-R[R < 0].sum())
    A["wins"] += int((R > 0).sum()); A["gsum"] += float(gross.sum())
    A["daily"] += np.bincount(days, weights=R, minlength=len(A["daily"]))[:len(A["daily"])]


def agg_stats(A):
    n, d = A["n"], A["daily"]
    if n == 0:
        return dict(n=0, mean=0.0, pf=0.0, win=0.0, t=0.0, sum=0.0, gross=0.0)
    sd = d.std(ddof=1)
    return dict(n=n, mean=A["sum"] / n, pf=A["gp"] / A["gl"] if A["gl"] > 0 else 99.0, win=A["wins"] / n * 100,
                t=float(d.mean() / sd * math.sqrt(len(d))) if sd > 0 else 0.0, sum=A["sum"], gross=A["gsum"] / n)


def variant_id(p):
    return "k{k}|T{T}|vol{vol}|trend{trend}|{m}|sm{sm}|rr{rr}|min{minstop}".format(m="confirm" if p["mode"] == 1 else "limit", **p)


def run():
    os.makedirs(OUT, exist_ok=True)
    keys = list(GRID)
    variants = [dict(zip(keys, vals)) for vals in itertools.product(*GRID.values())]
    D0 = int(dt.datetime(2024, 10, 1, tzinfo=dt.timezone.utc).timestamp() * 1000) // 86400000
    DS = SPLIT_MS // 86400000
    ND = {"design": DS - D0, "hold": int(dt.datetime(2026, 10, 1, tzinfo=dt.timezone.utc).timestamp() * 1000) // 86400000 - DS}
    acc = {variant_id(p): {per: {"all": agg_new(ND[per]), **{s: agg_new(ND[per]) for s in SYMS}} for per in ND} for p in variants}
    t0 = time.time()
    for s in SYMS:
        B = prep(s)
        cache = {}
        for p in variants:
            dk = (p["k"], p["T"], p["vol"], p["trend"], p["mode"])
            if dk not in cache:
                cache[dk] = events(B, *dk)
            ev, dirs = cache[dk]
            tr = sim(B["o"], B["h"], B["l"], B["c"], ev, dirs, p["sm"], p["rr"], H, p["minstop"], MAXSTOP, FEE_M, FEE_T, B["slip"], p["mode"])
            day = B["t"][tr[:, 0].astype(np.int64)] // 86400000
            for per, sel, d0 in (("design", day < DS, D0), ("hold", day >= DS, DS)):
                x = tr[sel]
                dd = (day[sel] - d0).astype(np.int64)
                for key in ("all", s):
                    agg_add(acc[variant_id(p)][per][key], x[:, 2], dd, x[:, 3])
        print(s, "done", round(time.time() - t0), "s", flush=True)
    rows = []
    for vid, A in acc.items():
        r = {"id": vid}
        for per in ND:
            r[per] = agg_stats(A[per]["all"])
            r[per + "_sym"] = {s: agg_stats(A[per][s]) for s in SYMS}
        rows.append(r)
    json.dump(rows, open(os.path.join(OUT, "variants.json"), "w"))
    report(rows)


def passes(d, h):
    return (d["t"] >= T_BAR and d["n"] >= 150 and d["mean"] >= 0.10 and d["pf"] >= 1.2
            and h["n"] >= 100 and h["mean"] >= 0.05 and h["pf"] >= 1.1)


def fmt(x):
    return f"n {x['n']}, {x['mean']:+.3f}R, PF {x['pf']:.2f}, win {x['win']:.0f}%, t {x['t']:.2f}"


def report(rows):
    L_ = []
    P = L_.append
    P(f"# {TF}-minute S/R break-and-retest backtest ({dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC)\n")
    P(f"Symbols {', '.join(SYMS)}; design 2024-10..2026-03 (XAU from 2025-12), holdout 2026-04..2026-09. 512 variants; "
      f"pass bar (pre-set): design t >= {T_BAR:.2f}, n >= 150, mean >= +0.10R, PF >= 1.2, then holdout n >= 100, mean >= +0.05R, PF >= 1.1.\n")
    ok = [r for r in rows if passes(r["design"], r["hold"])]
    ok_sym = [(r["id"], s) for r in rows for s in SYMS if passes(r["design_sym"][s], r["hold_sym"][s])]
    P(f"**Passes: pooled {len(ok)}, single-symbol {len(ok_sym)}.**\n")
    pos_d = sum(r["design"]["mean"] > 0 for r in rows); pos_h = sum(r["hold"]["mean"] > 0 for r in rows)
    pos_gd = sum(r["design"]["gross"] > 0 for r in rows)
    P(f"Variants with a positive mean after costs: design {pos_d}/512, holdout {pos_h}/512; before costs (design) {pos_gd}/512.\n")
    P("## Top 15 pooled variants by design t (with their untouched holdout)\n")
    for r in sorted(rows, key=lambda r: -r["design"]["t"])[:15]:
        P(f"- `{r['id']}`  DESIGN {fmt(r['design'])} (gross {r['design']['gross']:+.3f}R) | HOLDOUT {fmt(r['hold'])}")
    P("\n## By reward:risk (pooled, mean over all variants with that RR)\n")
    for rr in GRID["rr"]:
        sel = [r for r in rows if f"|rr{rr}|" in r["id"]]
        P(f"- RR {rr}: design mean {np.mean([r['design']['mean'] for r in sel]):+.3f}R (gross {np.mean([r['design']['gross'] for r in sel]):+.3f}R), "
          f"holdout mean {np.mean([r['hold']['mean'] for r in sel]):+.3f}R")
    P("\n## Best variant per symbol (by design t) and its holdout\n")
    for s in SYMS:
        r = max(rows, key=lambda r: r["design_sym"][s]["t"])
        P(f"- {s}: `{r['id']}` DESIGN {fmt(r['design_sym'][s])} | HOLDOUT {fmt(r['hold_sym'][s])}")
    P("\n## By entry mode / filters (pooled mean net R, design | holdout)\n")
    for tag in ("|confirm|", "|limit|", "|vol0.0|", "|vol1.5|", "|trend0|", "|trend1|", "|sm0.5|", "|sm1.0|", "|min0.0", "|min0.0015", "k5|", "k15|", "|T2|", "|T3|"):
        sel = [r for r in rows if (r["id"] + "|").find(tag if tag.endswith("|") else tag + "|") >= 0 or r["id"].startswith(tag)]
        P(f"- {tag.strip('|')}: {np.mean([r['design']['mean'] for r in sel]):+.3f} | {np.mean([r['hold']['mean'] for r in sel]):+.3f} "
          f"(trades/variant design {np.mean([r['design']['n'] for r in sel]):.0f})")
    open(os.path.join(OUT, "report.md"), "w").write("\n".join(L_) + "\n")
    print("\n".join(L_))


# ---------------------------------------------------------------- deep dive on the best variants: random baseline, leverage, charts
def trades_for(vid):
    p = {}
    for part in vid.split("|"):
        for key in ("k", "T", "vol", "trend", "sm", "rr", "min"):
            if part.startswith(key) and part[len(key):].replace(".", "").isdigit():
                p[key] = float(part[len(key):])
    p["mode"] = 1 if "|confirm|" in vid else 2
    out = []
    for s in SYMS:
        B = prep(s)
        ev, dirs = events(B, int(p["k"]), int(p["T"]), p["vol"], int(p["trend"]), p["mode"])
        tr = sim(B["o"], B["h"], B["l"], B["c"], ev, dirs, p["sm"], p["rr"], H, p["min"], MAXSTOP, FEE_M, FEE_T, B["slip"], p["mode"])
        for row in tr:
            e = ev[int(row[7])]
            out.append(dict(sym=s, entry_ms=int(B["t"][int(row[0])]), exit_ms=int(B["t"][int(row[1])]), R=row[2], gross=row[3], stop_pct=row[4],
                            xt=int(row[5]), dir=int(row[6]), entry_bar=int(row[0]), exit_bar=int(row[1]), level=e[4], brk=int(e[5]),
                            zf=int(e[7]), entry=e[1], p=p))
    return out


def random_baseline(trades, seeds=100):
    """same symbol, same period (the bars between the first and last trade), direction, stop %, exits and entry fee type,
    random entry bar (audit 15 Oct: the first version drew from the whole file, always paid taker and used only 3 seeds)"""
    rng = np.random.default_rng(7)
    res = []
    by = {}
    for t in trades:
        by.setdefault(t["sym"], []).append(t)
    for s, ts in by.items():
        B = prep(s)
        lo = max(400, min(t["entry_bar"] for t in ts))
        hi = min(len(B["c"]) - H - 1, max(t["entry_bar"] for t in ts) + 1)
        if hi <= lo:
            continue
        dirs = np.array([t["dir"] for t in ts], float)
        p = ts[0]["p"]
        for _ in range(seeds):
            bars = np.sort(rng.integers(lo, hi, len(ts)))
            sp = rng.permutation([t["stop_pct"] for t in ts])
            ev = np.zeros((len(ts), 8))
            ev[:, 0] = bars; ev[:, 1] = B["o"][bars]; ev[:, 2] = B["o"][bars] * (1 - dirs * sp)
            tr = sim(B["o"], B["h"], B["l"], B["c"], ev, dirs, 0.0, p["rr"], H, 0.0, 1.0, FEE_M, FEE_T, B["slip"], p["mode"])
            res.extend(tr[:, 2])
    return float(np.mean(res)) if res else 0.0


def leverage(trades, lev, risk=0.01):
    """whole account, one position at a time across symbols; size = 1% risk capped at lev x equity notional"""
    eq, peak, mdd, taken, last_exit = 1.0, 1.0, 0.0, 0, -1
    for t in sorted(trades, key=lambda t: t["entry_ms"]):
        if t["entry_ms"] <= last_exit:
            continue
        f = min(risk, lev * t["stop_pct"])                # fraction of equity lost at -1R
        eq *= 1 + f * t["R"]
        peak = max(peak, eq); mdd = max(mdd, 1 - eq / peak)
        taken += 1; last_exit = t["exit_ms"]
    return eq - 1, mdd, taken


def charts():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rows = json.load(open(os.path.join(OUT, "variants.json")))
    top = sorted(rows, key=lambda r: -r["design"]["t"])[:3]
    lines = ["\n## Deep dive: top 3 by design t\n"]
    for r in top:
        tr = trades_for(r["id"])
        hold = [t for t in tr if t["entry_ms"] >= SPLIT_MS]
        des = [t for t in tr if t["entry_ms"] < SPLIT_MS]
        rb_h = random_baseline(hold)
        lines.append(f"- `{r['id']}`: holdout {len(hold)} trades, mean {np.mean([t['R'] for t in hold]):+.3f}R vs random entries with the "
                     f"same stops/exits {rb_h:+.3f}R; median stop {np.median([t['stop_pct'] for t in hold]) * 100:.2f}% of price; "
                     f"costs eat {np.mean([t['gross'] - t['R'] for t in hold]):.2f}R per trade on average")
        for lev in (2, 3, 5):
            for name, ts in (("design", des), ("holdout", hold)):
                ret, mdd, n = leverage(ts, lev)
                lines.append(f"    - {lev}x cap, 1% risk, one trade at a time, {name}: {n} trades, account {ret * 100:+.1f}%, max drawdown {mdd * 100:.1f}%")
    # example charts for the best variant: 2 longs + 2 shorts from the holdout (a winner and a loser each)
    tr = [t for t in trades_for(top[0]["id"]) if t["entry_ms"] >= SPLIT_MS]
    picks = []
    for d in (1, -1):
        for win in (True, False):
            c = [t for t in tr if t["dir"] == d and (t["R"] > 0) == win]
            if c:
                picks.append(c[len(c) // 2])
    fig, axes = plt.subplots(len(picks), 1, figsize=(12, 4.2 * len(picks)))
    for ax, t in zip(np.atleast_1d(axes), picks):
        B = load(t["sym"])
        a0, a1 = max(t["zf"] - 20, 0), min(t["exit_bar"] + 20, len(B["c"]) - 1)
        x = np.arange(a0, a1 + 1)
        o, h, l, c = (B[k][a0:a1 + 1] for k in "ohlc")
        col = np.where(c >= o, "#26a69a", "#ef5350")
        ax.vlines(x, l, h, color=col, linewidth=0.6)
        ax.bar(x, np.abs(c - o), bottom=np.minimum(o, c), color=col, width=0.8)
        risk = t["entry"] * t["stop_pct"]
        stop = t["entry"] - t["dir"] * risk
        tgt = t["entry"] + t["dir"] * t["p"]["rr"] * risk
        ax.axhline(t["level"], color="#555", ls="--", lw=1, label="level")
        ax.hlines([stop, tgt], t["entry_bar"], t["exit_bar"], colors=["#ef5350", "#26a69a"], lw=1.2)
        ax.axvline(t["brk"], color="orange", lw=1, label="breakout")
        ax.plot(t["entry_bar"], t["entry"], marker="^" if t["dir"] > 0 else "v", color="blue", ms=10, label="entry")
        ax.axvline(t["exit_bar"], color="purple", lw=1, label="exit")
        ax.set_title(f"{t['sym']} {'LONG' if t['dir'] > 0 else 'SHORT'} {dt.datetime.fromtimestamp(t['entry_ms'] / 1000, dt.timezone.utc):%Y-%m-%d %H:%M} UTC  "
                     f"{t['R']:+.2f}R  (stop {t['stop_pct'] * 100:.2f}%)", fontsize=10)
        ax.legend(loc="upper left", fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "examples.png"), dpi=90)
    open(os.path.join(OUT, "report.md"), "a").write("\n".join(lines) + "\n")
    print("\n".join(lines))


# ---------------------------------------------------------------- self-check
def selftest():
    """synthetic: resistance at 110 touched twice, breakout, retest holds, rally -> one long, target hit (+RR minus costs)"""
    seq = [100.0] * 320
    for peak in (110, 110):                               # two clean swing highs at 110 (k=5)
        seq += [104, 106, 108, 110, 108, 106, 104, 102, 101, 100]
    seq += [103, 106, 109, 112.5, 113, 111, 110.2, 111.5, 113, 116, 120, 125, 130, 132, 133] + [133] * 40
    c = np.array(seq, float)
    o = np.concatenate(([c[0]], c[:-1])); h = np.maximum(o, c) + 0.2; l = np.minimum(o, c) - 0.2
    B = dict(o=o, h=h, l=l, c=c, v=np.ones(len(c)), t=np.arange(len(c)) * 60000)
    B["atr"] = atr_w(h, l, c, 14); B["ema"] = ema(c, 200); B["vs"] = vol_sma(B["v"])
    ev, dirs = events(B, 5, 2, 0.0, 0, 1)
    assert len(ev) >= 1 and dirs[0] == 1, (ev, dirs)
    assert abs(ev[0, 4] - 110.2) < 1e-9, ev[0]           # level = the swing high incl. its wick
    tr = sim(o, h, l, c, ev, dirs, 0.5, 2.0, H, 0.0, MAXSTOP, FEE_M, FEE_T, 0.0002, 1)
    assert len(tr) == 1 and tr[0, 5] == 2 and 1.5 < tr[0, 2] < 2.0, tr   # target hit, +2R gross minus costs
    ev2, dirs2 = events({**B, "o": o, "h": h, "l": l, "c": c}, 5, 3, 0.0, 0, 1)
    assert len(ev2) == 0, ev2                              # only 2 touches: T=3 must not trade
    print("selftest ok:", tr[0, :6])


if __name__ == "__main__":
    {"download": download, "run": run, "charts": charts, "selftest": selftest}[sys.argv[1]]()
