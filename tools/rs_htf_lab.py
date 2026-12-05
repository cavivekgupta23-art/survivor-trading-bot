"""Higher-timeframe S/R break-and-retest, traded on 15m with 1m execution (owner 15 Oct 2026: "Do the test you are suggesting").
Research only on the lab VM: public data.binance.vision klines (the rs1m data set), no keys, no orders. Follow-up to
tools/rs_retest_lab.py (1m/3m/15m micro-swing levels: 0/512 pass each), fixing the three gaps the fidelity review found:

  1. LEVELS from the 1h or 4h chart: swing highs with k HTF bars each side, usable only after the k-th bar after the swing has
     CLOSED; >= T swings within 0.3 x ATR14(HTF) of each other form a level (= the highest of them); a level expires 120 HTF bars
     after its last touch and dies on any 15m close beyond it.
  2. BREAKOUT on 15m: a close above the level + 0.1 x ATR14(15m). The breakout must then MOVE AWAY: a 15m high >= level +
     M x ATR15 (ATR at the breakout bar) before any retest counts; a 15m close below level - 0.3 x ATR15 or 48 bars (12 h)
     without an order cancels the setup.
  3. ENTRY by maker limit order (both cut the taker fee), STOP beyond the HTF level, not at the obvious retest low:
       "lvl"       once price has moved away, a buy limit rests at the level, valid until the 48-bar window ends;
       "lvl+0.25"  the same, 0.25 x ATR15 above the level (front-runs the retest);
       "confirm"   after the move-away, a 15m bar trades back to the level (low <= level + 0.3 ATR15), closes at or above it and
                   closes green -> a buy limit at that close, valid 3 bars.
     stop = level - S x ATR14(HTF) at the breakout (confirm: or the retest low if that is lower); target = RR x risk (maker);
     time exit after 60 h. SHORT = the mirror (support breaks down, retest from below holds, sell limits).
  Fills, stops and targets are walked on the 1m bars: a buy limit fills when a 1m low trades BELOW it (at the open if it gapped);
  on the fill minute only the stop counts; the same minute stop and target -> stop; gaps through the stop fill at the open.
  Costs: maker 0.02% entry and target, taker 0.05% + slippage (0.01% BTC/ETH, 0.02% others) on stops and time exits.
  Planned stop distance must be 0.15%..3% of the limit price. A limit already marketable when placed (its first 1m bar
  opens through it) pays taker + slippage (audit wf_607a6b0b, ~0.005R; added after the first run, results unchanged: 0 pass). One position per symbol; an unfilled order blocks nothing.

PRE-REGISTERED before the run (never loosened afterwards):
  Grid: HTF 1h/4h x k 3/5 x T 2/3 x M 1/2 ATR x entry lvl/lvl+0.25/confirm x S 0.5/1.0 x RR 1.5/2/3 = 288 variants.
  Multiple testing: 12,288 earlier tests of this idea (1m/3m/15m) + 288 x 8 = 14,592 -> design daily t >= 4.38.
  PASS: DESIGN (2024-10..2026-03, XAU from Dec 2025) n >= 150, mean >= +0.10R, PF >= 1.2, t >= 4.38 AND HOLDOUT (2026-04..09)
        n >= 60, mean >= +0.05R, PF >= 1.1  -> forward paper test (owner rule: paper first), never straight to live.
  WATCH (near miss, paper only): DESIGN n >= 150, mean >= +0.10R, PF >= 1.2, t >= 2.0 AND HOLDOUT n >= 60, mean >= +0.05R.

    python rs_htf_lab.py run | charts | selftest          (needs the rs1m data from rs_retest_lab.py download)
"""
import os, sys, json, math, time, itertools, datetime as dt
import numpy as np

os.environ.pop("RS_TF", None)                              # rs_retest_lab.load() must return the raw 1m data
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rs_retest_lab as R
from rs_retest_lab import njit, atr_w, resample

OUT = os.path.join(R.BASE, "out", "htf")
SYMS = R.SYMS
GRID = dict(htf=(60, 240), k=(3, 5), T=(2, 3), M=(1.0, 2.0), entry=("lvl", "lvl+0.25", "confirm"), S=(0.5, 1.0), rr=(1.5, 2.0, 3.0))
ENTRY = {"lvl": (0, 0.0), "lvl+0.25": (0, 0.25), "confirm": (1, 0.0)}
L_HTF, TOL_M, BRK_M, W15, H1, MINSTOP, MAXSTOP = 120, 0.3, 0.1, 48, 3600, 0.0015, 0.03
B15 = 900000                                              # 15m bar in ms
N_TESTS = 12288 + 288 * 8
T_BAR = math.sqrt(2 * math.log(N_TESTS))


@njit(cache=True)
def htf_pivots(h, atr, tH, Hms, k, tol_m):
    """swing highs: (price, merge tolerance, usable-from time = close of bar i+k, swing time)"""
    n = len(h)
    pr = np.empty(n); tl = np.empty(n); cf = np.empty(n, np.int64); pt = np.empty(n, np.int64)
    m = 0
    for i in range(k, n - k):
        a = atr[i + k]
        if not (a > 0):
            continue
        hi = h[i]
        ok = True
        for j in range(i - k, i):
            if h[j] >= hi:
                ok = False
                break
        if ok:
            for j in range(i + 1, i + k + 1):
                if h[j] > hi:
                    ok = False
                    break
        if ok:
            pr[m] = hi; tl[m] = tol_m * a; cf[m] = tH[i + k] + Hms; pt[m] = tH[i]
            m += 1
    return pr[:m], tl[:m], cf[:m], pt[:m]


@njit(cache=True)
def detect15(o, h, l, c, t15, atr15, atrH15, pp, ptol, pconf, ptime, T, Lms, M, W, mode, offset, tol_m, brk_m):
    """long side (shorts: negated prices). rows: order_time, limit, level, retest_low (1e300 = none), atrH, expiry_time,
    breakout_time, zone_first_time, signal_bar_time"""
    n = len(c)
    ZM = 4096
    zl = np.zeros(ZM); zn = np.zeros(ZM, np.int64); zf = np.zeros(ZM, np.int64); zt = np.zeros(ZM, np.int64)
    nz = 0
    out = np.empty((n // 4 + 16, 9))
    m = 0
    p = 0
    npv = len(pp)
    w_on = False; moved = False; w_lv = 0.0; w_tb = 0; w_a = 0.0; w_zf = 0; rlow = 1e300
    for t in range(1, n - 1):
        while p < npv and pconf[p] <= t15[t]:            # HTF swings known by this 15m bar's open
            best = -1; bd = 1e300
            for z in range(nz):
                d = abs(pp[p] - zl[z])
                if d <= ptol[p] and d < bd:
                    bd = d; best = z
            if best >= 0:
                zn[best] += 1; zt[best] = ptime[p]
                if pp[p] > zl[best]:
                    zl[best] = pp[p]
            elif nz < ZM:
                zl[nz] = pp[p]; zn[nz] = 1; zf[nz] = ptime[p]; zt[nz] = ptime[p]
                nz += 1
            p += 1
        a = atr15[t]
        if not (a > 0) or not (atrH15[t] > 0):
            continue
        if w_on:
            tol = tol_m * a
            if t > w_tb + W or c[t] < w_lv - tol:
                w_on = False
            elif not moved:
                if h[t] - w_lv >= M * w_a:
                    moved = True; rlow = 1e300
                    if mode == 0:                         # resting limit from the close of this bar to the window end
                        out[m, 0] = t15[t] + B15; out[m, 1] = w_lv + offset * w_a; out[m, 2] = w_lv; out[m, 3] = 1e300
                        out[m, 4] = atrH15[w_tb]; out[m, 5] = t15[w_tb] + (W + 1) * B15; out[m, 6] = t15[w_tb]
                        out[m, 7] = w_zf; out[m, 8] = t15[t]
                        m += 1
                        w_on = False
            else:                                         # confirm: retest after the move-away
                if l[t] < rlow:
                    rlow = l[t]
                if l[t] <= w_lv + tol and c[t] >= w_lv and c[t] > o[t]:
                    out[m, 0] = t15[t] + B15; out[m, 1] = c[t]; out[m, 2] = w_lv; out[m, 3] = rlow
                    out[m, 4] = atrH15[w_tb]; out[m, 5] = t15[t] + 4 * B15; out[m, 6] = t15[w_tb]
                    out[m, 7] = w_zf; out[m, 8] = t15[t]
                    m += 1
                    w_on = False
        bz = -1; blv = -1e300; bzf = 0                    # breakouts on 15m closes, expiry
        z = 0
        while z < nz:
            drop = False
            if t15[t] - zt[z] > Lms:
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
            w_on = True; moved = False; w_lv = blv; w_tb = t; w_a = a; w_zf = bzf
    return out[:m]


@njit(cache=True)
def sim1m(o, h, l, c, t1, ev, dirs, S, rr, H, minstop, maxstop, fee_m, fee_t, slip):
    """ev sorted by order time. rows: order_time, fill_time, exit_time, R_net, R_gross, stop_pct, exit_type, dir, ev_index"""
    n = len(c)
    res = np.empty((len(ev), 9))
    m = 0
    last = -1
    for e in range(len(ev)):
        d = dirs[e]
        start = int(ev[e, 0]); lim = ev[e, 1]; lvl = ev[e, 2]; rx = ev[e, 3]; aH = ev[e, 4]; exp = int(ev[e, 5])
        if start <= last:
            continue
        stop = min(lvl - S * aH, rx) if d > 0 else max(lvl + S * aH, rx)
        plan = d * (lim - stop)
        if not (plan > 0) or plan / lim < minstop or plan / lim > maxstop:
            continue
        j = np.searchsorted(t1, start)
        j0 = j
        fb = -1; px = 0.0
        while j < n and t1[j] < exp:
            if d > 0 and l[j] < lim:
                fb = j; px = min(lim, o[j])
                break
            if d < 0 and h[j] > lim:
                fb = j; px = max(lim, o[j])
                break
            j += 1
        if fb < 0:
            continue
        risk = d * (px - stop)
        if not (risk > 0):
            continue
        tgt = px + d * rr * risk
        ex = 0.0; xt = 0; xb = fb
        end = min(n - 1, fb + H - 1)
        for j in range(fb, end + 1):
            if d > 0:
                if l[j] <= stop:
                    ex = o[j] if (j > fb and o[j] < stop) else stop; xt = 1; xb = j
                    break
                if j > fb and h[j] >= tgt:
                    ex = tgt; xt = 2; xb = j
                    break
            else:
                if h[j] >= stop:
                    ex = o[j] if (j > fb and o[j] > stop) else stop; xt = 1; xb = j
                    break
                if j > fb and l[j] <= tgt:
                    ex = tgt; xt = 2; xb = j
                    break
            if j == end:
                ex = c[j]; xt = 3; xb = j
        fout = fee_m if xt == 2 else fee_t + slip
        fin = fee_t + slip if (fb == j0 and d * (o[fb] - lim) <= 0) else fee_m    # marketable when placed -> taker
        g = d * (ex - px) / risk
        res[m, 0] = start; res[m, 1] = t1[fb]; res[m, 2] = t1[xb]; res[m, 3] = g - (px * fin + ex * fout) / risk
        res[m, 4] = g; res[m, 5] = risk / px; res[m, 6] = xt; res[m, 7] = d; res[m, 8] = e
        m += 1
        last = t1[xb]
    return res[:m]


def prep(s, B1=None):
    B1 = B1 if B1 is not None else R.load(s)
    S = {"m1": B1, "m15": resample(B1, 15), "slip": R.SLIP.get(s, 0.0002)}
    S["m15"]["atr"] = atr_w(S["m15"]["h"], S["m15"]["l"], S["m15"]["c"], 14)
    for hm in GRID["htf"]:
        X = resample(B1, hm)
        X["atr"] = atr_w(X["h"], X["l"], X["c"], 14)
        j = np.searchsorted(X["t"] + hm * 60000, S["m15"]["t"], side="right") - 1      # last HTF bar CLOSED by the 15m open
        S[f"atrH{hm}"] = np.where(j >= 0, X["atr"][np.maximum(j, 0)], np.nan)
        S[f"h{hm}"] = X
    return S


def events(S, htf, k, T, M, entry):
    """both sides in real prices, sorted by order time"""
    X, F = S[f"h{htf}"], S["m15"]
    mode, off = ENTRY[entry]
    Lms = L_HTF * htf * 60000
    out, dirs = [], []
    for d in (1, -1):
        hh = X["h"] if d > 0 else -X["l"]
        piv = htf_pivots(hh, X["atr"], X["t"], htf * 60000, k, TOL_M)
        o, h, l, c = (F["o"], F["h"], F["l"], F["c"]) if d > 0 else (-F["o"], -F["l"], -F["h"], -F["c"])
        ev = detect15(o, h, l, c, F["t"], F["atr"], S[f"atrH{htf}"], *piv, T, Lms, M, W15, mode, off, TOL_M, BRK_M).copy()
        if d < 0:
            ev[:, [1, 2, 3]] *= -1
        out.append(ev); dirs.append(np.full(len(ev), float(d)))
    ev = np.vstack(out); dirs = np.concatenate(dirs)
    order = np.argsort(ev[:, 0], kind="stable")
    return ev[order], dirs[order]


def simulate(S, ev, dirs, Sm, rr):
    B = S["m1"]
    return sim1m(B["o"], B["h"], B["l"], B["c"], B["t"], ev, dirs, Sm, rr, H1, MINSTOP, MAXSTOP, R.FEE_M, R.FEE_T, S["slip"])


def vid(p):
    return "htf{htf}|k{k}|T{T}|M{M}|{entry}|S{S}|rr{rr}".format(**p)


def variants():
    return [dict(zip(GRID, v)) for v in itertools.product(*GRID.values())]


def run():
    os.makedirs(OUT, exist_ok=True)
    D0 = int(dt.datetime(2024, 10, 1, tzinfo=dt.timezone.utc).timestamp() * 1000) // 86400000
    DS = R.SPLIT_MS // 86400000
    ND = {"design": DS - D0, "hold": int(dt.datetime(2026, 10, 1, tzinfo=dt.timezone.utc).timestamp() * 1000) // 86400000 - DS}
    V = variants()
    acc = {vid(p): {per: {"all": R.agg_new(ND[per]), **{s: R.agg_new(ND[per]) for s in SYMS}} for per in ND} for p in V}
    t0 = time.time()
    for s in SYMS:
        S = prep(s)
        cache = {}
        for p in V:
            dk = (p["htf"], p["k"], p["T"], p["M"], p["entry"])
            if dk not in cache:
                cache[dk] = events(S, *dk)
            tr = simulate(S, *cache[dk], p["S"], p["rr"])
            day = tr[:, 1].astype(np.int64) // 86400000
            for per, sel, d0 in (("design", day < DS, D0), ("hold", day >= DS, DS)):
                x = tr[sel]
                for key in ("all", s):
                    R.agg_add(acc[vid(p)][per][key], x[:, 3], (day[sel] - d0).astype(np.int64), x[:, 4])
        print(s, "done", round(time.time() - t0), "s", flush=True)
    rows = []
    for v, A in acc.items():
        r = {"id": v}
        for per in ND:
            r[per] = R.agg_stats(A[per]["all"])
            r[per + "_sym"] = {s: R.agg_stats(A[per][s]) for s in SYMS}
        rows.append(r)
    json.dump(rows, open(os.path.join(OUT, "variants.json"), "w"))
    report(rows)


def passes(d, h):
    return d["n"] >= 150 and d["mean"] >= 0.10 and d["pf"] >= 1.2 and d["t"] >= T_BAR and h["n"] >= 60 and h["mean"] >= 0.05 and h["pf"] >= 1.1


def watch(d, h):
    return d["n"] >= 150 and d["mean"] >= 0.10 and d["pf"] >= 1.2 and d["t"] >= 2.0 and h["n"] >= 60 and h["mean"] >= 0.05


def report(rows):
    L, P = [], None
    P = L.append
    fmt = R.fmt
    P(f"# HTF-level break-and-retest on 15m, 1m execution ({dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC)\n")
    P(f"288 variants, pre-set bar: design t >= {T_BAR:.2f}, n >= 150, mean >= +0.10R, PF >= 1.2; holdout n >= 60, mean >= +0.05R, PF >= 1.1.\n")
    ok = [r for r in rows if passes(r["design"], r["hold"])]
    wt = [r for r in rows if watch(r["design"], r["hold"])]
    ok_s = [(r["id"], s) for r in rows for s in SYMS if passes(r["design_sym"][s], r["hold_sym"][s])]
    P(f"**Passes: pooled {len(ok)}, single-symbol {len(ok_s)}. Watch (near miss, paper only): {len(wt)}.**\n")
    for r in wt:
        P(f"- WATCH `{r['id']}` DESIGN {fmt(r['design'])} | HOLDOUT {fmt(r['hold'])}")
    P(f"Positive after costs: design {sum(r['design']['mean'] > 0 for r in rows)}/288, holdout {sum(r['hold']['mean'] > 0 for r in rows)}/288; "
      f"before costs (design) {sum(r['design']['gross'] > 0 for r in rows)}/288.\n")
    P("## Top 15 by design t (holdout untouched)\n")
    for r in sorted(rows, key=lambda r: -r["design"]["t"])[:15]:
        P(f"- `{r['id']}` DESIGN {fmt(r['design'])} (gross {r['design']['gross']:+.3f}R) | HOLDOUT {fmt(r['hold'])} (gross {r['hold']['gross']:+.3f}R)")
    P("\n## Averages by setting, TRADE-weighted (net R per trade over all variants with it, design | holdout; gross design)\n")
    wm = lambda sel, per, f: sum(r[per][f] * r[per]["n"] for r in sel) / max(1, sum(r[per]["n"] for r in sel))
    for key, vals in GRID.items():
        for v in vals:
            sel = [r for r in rows if f"|{key}{v}|" in "|" + r["id"] + "|" or (key == "entry" and f"|{v}|" in r["id"])]
            P(f"- {key} {v}: {wm(sel, 'design', 'mean'):+.3f} | {wm(sel, 'hold', 'mean'):+.3f}; gross {wm(sel, 'design', 'gross'):+.3f}; "
              f"trades/variant {np.mean([r['design']['n'] for r in sel]):.0f} | {np.mean([r['hold']['n'] for r in sel]):.0f}")
    P("\n## Best variant per symbol (by design t) and its holdout\n")
    for s in SYMS:
        r = max(rows, key=lambda r: r["design_sym"][s]["t"])
        P(f"- {s}: `{r['id']}` DESIGN {fmt(r['design_sym'][s])} | HOLDOUT {fmt(r['hold_sym'][s])}")
    open(os.path.join(OUT, "report.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L))


def parse(v):
    p = {}
    for part in v.split("|"):
        for key in ("htf", "k", "T", "M", "S", "rr"):
            if part.startswith(key) and part[len(key):].replace(".", "").isdigit():
                p[key] = float(part[len(key):])
    p["entry"] = [e for e in ENTRY if f"|{e}|" in v][0]
    return p


def trades_for(v):
    p = parse(v)
    out = []
    for s in SYMS:
        S = prep(s)
        ev, dirs = events(S, int(p["htf"]), int(p["k"]), int(p["T"]), p["M"], p["entry"])
        tr = simulate(S, ev, dirs, p["S"], p["rr"])
        for row in tr:
            e = ev[int(row[8])]
            out.append(dict(sym=s, entry_ms=int(row[1]), exit_ms=int(row[2]), R=row[3], gross=row[4], stop_pct=row[5], xt=int(row[6]),
                            dir=int(row[7]), level=e[2], brk_ms=int(e[6]), zf_ms=int(e[7]), order_ms=int(e[0]), p=p))
    return out


def charts():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rows = json.load(open(os.path.join(OUT, "variants.json")))
    top = sorted(rows, key=lambda r: -r["design"]["t"])[:3]
    lines = ["\n## Deep dive: top 3 by design t\n"]
    for r in top:
        tr = trades_for(r["id"])
        for name, ts in (("design", [t for t in tr if t["entry_ms"] < R.SPLIT_MS]), ("holdout", [t for t in tr if t["entry_ms"] >= R.SPLIT_MS])):
            if not ts:
                continue
            lines.append(f"- `{r['id']}` {name}: {len(ts)} trades, mean {np.mean([t['R'] for t in ts]):+.3f}R, median stop "
                         f"{np.median([t['stop_pct'] for t in ts]) * 100:.2f}%, costs {np.mean([t['gross'] - t['R'] for t in ts]):.2f}R/trade")
            for lev in (2, 3, 5):
                ret, mdd, n = R.leverage(ts, lev)
                lines.append(f"    - {lev}x cap, 1% risk, one trade at a time: {n} trades, account {ret * 100:+.1f}%, max drawdown {mdd * 100:.1f}%")
    tr = [t for t in trades_for(top[0]["id"]) if t["entry_ms"] >= R.SPLIT_MS]
    picks = [c[len(c) // 2] for c in ([t for t in tr if t["dir"] == d and (t["R"] > 0) == w] for d in (1, -1) for w in (True, False)) if c]
    if picks:
        fig, axes = plt.subplots(len(picks), 1, figsize=(12, 4.2 * len(picks)))
        for ax, t in zip(np.atleast_1d(axes), picks):
            F = resample(R.load(t["sym"]), 15)
            i_fill = int(np.searchsorted(F["t"], t["entry_ms"], side="right") - 1)
            i_exit = int(np.searchsorted(F["t"], t["exit_ms"], side="right") - 1)
            a0 = max(0, min(int(np.searchsorted(F["t"], t["zf_ms"])) - 8, i_fill - 60), i_fill - 400)
            a1 = min(len(F["c"]) - 1, i_exit + 16)
            x = np.arange(a0, a1 + 1)
            o, h, l, c = (F[k][a0:a1 + 1] for k in "ohlc")
            col = np.where(c >= o, "#26a69a", "#ef5350")
            ax.vlines(x, l, h, color=col, linewidth=0.6)
            ax.bar(x, np.abs(c - o), bottom=np.minimum(o, c), color=col, width=0.8)
            risk = t["stop_pct"]
            ax.axhline(t["level"], color="#555", ls="--", lw=1, label=f"{int(t['p']['htf'])}m level")
            ax.axvline(int(np.searchsorted(F["t"], t["brk_ms"])), color="orange", lw=1, label="breakout")
            ax.axvline(i_fill, color="blue", lw=1, label="fill")
            ax.axvline(i_exit, color="purple", lw=1, label="exit")
            ax.set_title(f"{t['sym']} {'LONG' if t['dir'] > 0 else 'SHORT'} {dt.datetime.fromtimestamp(t['entry_ms'] / 1000, dt.timezone.utc):%Y-%m-%d %H:%M} UTC "
                         f"{t['R']:+.2f}R (stop {risk * 100:.2f}%, 15m candles)", fontsize=10)
            ax.legend(loc="upper left", fontsize=8)
        fig.tight_layout()
        fig.savefig(os.path.join(OUT, "examples.png"), dpi=90)
    open(os.path.join(OUT, "report.md"), "a").write("\n".join(lines) + "\n")
    print("\n".join(lines))


def selftest():
    """synthetic 1m path: a 1h resistance at ~110 touched twice, 15m breakout, move-away, retest just through the level,
    rally -> one long filled at the level (lvl entry) that hits its 2R target; the confirm entry must not crash"""
    way = [(0, 100), (30 * 60, 95), (32 * 60, 110), (36 * 60, 104), (40 * 60, 110), (46 * 60, 103), (50 * 60, 111),
           (52 * 60, 114), (54 * 60, 109.97), (60 * 60, 130), (75 * 60, 130)]
    xs, ys = zip(*way)
    c = np.interp(np.arange(xs[-1]), xs, ys)
    c = c + 0.001 * np.sin(np.arange(len(c)))           # no exactly flat stretches
    o = np.r_[c[0], c[:-1]]
    B1 = dict(t=np.arange(len(c), dtype=np.int64) * 60000, o=o, h=np.maximum(o, c) + 0.01, l=np.minimum(o, c) - 0.01, c=c, v=np.ones(len(c)))
    S = prep("TEST", B1)
    ev, dirs = events(S, 60, 3, 2, 1.0, "lvl")
    assert len(ev) == 1 and dirs[0] == 1, (ev, dirs)
    assert 109.9 < ev[0, 2] < 110.2, ev[0]               # the 1h level
    tr = simulate(S, ev, dirs, 0.5, 2.0)
    assert len(tr) == 1 and tr[0, 6] == 2 and 1.8 < tr[0, 3] < 2.0, tr    # target, +2R minus maker costs
    assert tr[0, 1] >= ev[0, 0], tr                      # filled after the order was placed (no look-ahead)
    ev2, d2 = events(S, 60, 3, 3, 1.0, "lvl")
    assert len(ev2) == 0, ev2                            # T=3 needs a third touch
    events(S, 60, 3, 2, 1.0, "confirm")
    print("selftest ok:", tr[0, 3:7], "level", round(ev[0, 2], 3))


if __name__ == "__main__":
    {"run": run, "charts": charts, "selftest": selftest}[sys.argv[1]]()
