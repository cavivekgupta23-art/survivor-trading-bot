"""Recent-regime test of every tested strategy (owner 18 Oct 2026: "test those strategies which will work in short term ...
for the last 3, last 6 and last 12 months. If they have profit, do a backtest at out of sample data. Then give me a report").
The spec is docs/research/2026-10-18_recent_regime_prereg.md; section numbers below refer to it. Research only, on the lab VM
(/opt/lab/research/recent): reads other studies' trade files read-only, public data only, no keys, no orders.

    python recent_lab.py sldump [--only ID ...]   8.1: strategy-lab trade dump (616 variants) + verification gate against
                                                  the same-day report.json; never writes state.json / report.json
    python recent_lab.py satellites [--only NAME] 8.2: satellite re-runs in sat/<name>/ with the reproduction gate
    python recent_lab.py load                     2, 8.3: one trade table + mtm + books + manifest (counts, ranges, hashes)
    python recent_lab.py freeze                   0.3: prints the Appendix A block; --write patches FROZEN_MANIFEST_SHA256
    python recent_lab.py run                      3-6: refuses unless the manifest matches FROZEN_MANIFEST_SHA256
    python recent_lab.py nulls [--reps 200]       K20: EXPLORATORY calibrated nulls (sign-flip, persistent random rule,
                                                  coverage by first trade) -> out/nulls.json; cannot make a rule work
    python recent_lab.py report                   7: report.md from out/results.json (+ out/nulls.json when present)
    python recent_lab.py verify                   9: blind-check hooks, look-ahead mutations, null check

Implementation readings (K codes; decisions the prereg left open, each keeps the rule text):
  K1  Bar close time = bar open + bar length - 1 ms (the Binance kline convention; batch2 and swing write 23:59:59 the same
      way), so a trade that exits at the close of the 14 Oct daily bar has exit_ts 2026-10-14 23:59:59.999 and counts on
      14 Oct ("exit by day X" = exit_ts < X+1 00:00). 8.1's "bar open of the exit bar plus one bar length" is read this way.
  K2  SL forced mark at DE: the close of the variant's own last bar whose close is at or before 2026-10-14 23:59:59.999;
      funding to that day = FUND_DAY x (bars held to that bar) x bar_days x e / d, exactly as simulate() counts it.
  K3  SL daily MTM day close = the close of the variant's own last bar closing at or before that day's end (equal to the
      book's 1d close; a day without a bar keeps the previous close).
  K4  SL gate cut: report.json keeps run_utc to the minute and minutes to 0.1, so run()'s "now" lies in
      [run_end_lo - minutes_hi, run_end_hi); the gate recomputes stats at both ends of that range and both must match.
  K5  SL trades still open at the last bar of a coin whose data ends before DE (delisted or renamed) are dropped, as
      strategy_lab.simulate drops them (they are not open at DE, so no DE mark applies); the count is in the dump meta.
  K6  Other sources keep their own recorded times (ms UTC): SW/B2 t_entry/t_exit x 1000, R7D/UNL entry_ms/exit_ms, TB
      et/xt (entry/exit strings when a file has no et/xt) and Special entry_t/exit_t, HTF fill/exit, FRR origin + t_in h
      (entry) and the close of the exit hour (origin + t_out h + 1 h - 1 ms; 'end' closes at the panel end - 1 ms).
  K7  forced = closed by a mark at the source end only (SL DE marks, SW data-end marks, B2 forced == data_end, FRR 'end',
      TB holdout end_of_data -> exit_type se_mark). Closes at a dead coin's last bar (SW forced delist closes, B2 delist /
      hole / rename) are real exits. TB TRAIN end_of_data rows (force-closed at the 1 Jan 2025 seam) are forced with
      exit_type seam_mark: out of realised windows and out of forward results.
  K8  The swing study's data runs to the 15 Oct close: its 53 real exits on 15 Oct and its 207 forced marks at the 15 Oct
      close are re-marked at the 14 Oct close of the study's own 1d bars with its own mark rule X = C x (1 - side x 2 x
      class slippage): R_DE = R + side x (X_DE - X) / D (recorded fees and funding kept); forced, exit 14 Oct 23:59:59.999.
  K9  Random draws (4.6.3): one numpy default_rng(seed) per rule-window combination; draws outer, dates of S inner in
      chronological order; at each date rng.choice(len(E), k, replace=False) on E(D, W) sorted by variant_id; the rng is
      advanced only on the dates of S. S(D*)'s percentile uses the same draws' D* component. Core-only robustness rows
      reuse the combination's seed. Family-stratified draws: seed + 500, families in sorted order, rng.choice within the
      family's part of E(D, W).
  K10 Luck check (5): default_rng(20261118 + W); permutations outer, the non-skipped P_W dates inner (chronological);
      rng.permutation(len(E(D, W))) maps (f, s, m) of E's k-th variant (by variant_id) to the variant at position k.
  K11 Persistence (5.2): "selected at >= 6 rolling dates" counts the P_W selection dates (D* included); the mean f_v and
      the mean S_E(D) are over the selected dates on which the variant has forward trades.
  K12 T_W selects (|E| + 9) // 10 variants (integer ceil of 10%).
  K13 Executability (6): 1% of 175 USDT over the median stop distance of the variant's trailing-window trades must reach
      the median exchange minimum notional of their symbols (fapi exchangeInfo of 8 Oct, 5 USDT when unknown); B2 uses its
      executable flag (at least half of the trailing trades); pairs (no single-leg stop distance) are not short-listed.
  K14 Descriptive extras outside the success test: within-family walk-forward with >= 5 eligible variants and 200 draws
      (seed crc32(family) + 10 r + W); the UNL walk-forward diagnostic with >= 5 eligible (no draws); the null check with
      seed 20261218 and 200 draws; regime mean R by the TREND state of the entry day.
  K15 Satellite reproduction (8.2): the original data end is not recorded, so the copy is run with strategy_lab bars
      truncated at a candidate end X (bar close <= X): the satellite's own run time, then the end of the strategy-lab run
      that last refreshed the data before the satellites ran (10 Oct 12:58 UTC). A satellite is reproduced when every
      grid variant's hist, last30d and quarters_up equal its results file exactly at one X; the re-run to DE then uses
      current data, keeps trades exiting by DE and drops the rest (SAT drops open trades, as prereg 2 says). The dropped
      count is a lower bound: trades still open at the re-run's data snapshot never leave strategy_lab.simulate.

Pre-run review readings (18 Oct 2026, after the freeze and before `run`; nothing real had been computed; no table, manifest
or frozen rule changed):
  K16 Short-list (6) for a source whose SE is before DE (FRR, R7D, TB, HTF): its trailing window is (SE - W, SE], the same
      window as its Part A row, because the source cannot have trades in (SE, DE]. Sources with SE = DE: (DE - W, DE].
  K17 Part A (3): realised exits after a source's SE (in (SE, DE]; R7D, UNL, TB) belong to no literal window; literal.csv
      shows them in the columns after_se_n / after_se_sum so they do not vanish.
  K18 Executability (6, K13): a symbol is looked up as written, then + "USDT" (the swing study's bare coin names), then
      "1000" + symbol + "USDT"; symbols still unknown (delisted coins, pair spreads) use 5 USDT and are counted in the note.
  K19 Forward cut (4.4): wf_byD.csv counts, per combination and D, the selected (cut_sel) and eligible (cut_elig) variants
      whose F(D) was cut at their SE.
  K20 EXPLORATORY checks (`nulls`; added after the freeze, so by section 0.5 they cannot make a rule work; reported
      separately). The review found the frozen luck check (5) anti-conservative (Part A windows, F(D*) and earlier forward
      windows share trades; the per-date shuffle breaks that link) and the frozen random draws (4.6.3) too narrow for
      clustered sibling variants picked persistently. `nulls` adds: (a) sign-flip nulls: R* = s x (R - mu_v), mu_v the
      variant's w-weighted mean R over its realised rows, s = +-1 per cluster, times and weights unchanged; unit 'day' (one
      sign per UTC entry day for every variant: keeps all same-day cross-variant correlation; the primary reading) and unit
      'group' (one sign per signal group and entry day); NULL_REPS replicas each, seeds SEED_NULL[unit]; per replica the
      frozen code path recomputes every selection, S - S_E of the 6 combinations and the section-5 survivor counts;
      p = (1 + #(null >= observed)) / (1 + reps). (b) a persistent random rule: per draw one random score per signal
      group (ties by a per-variant score), the top k_D of E(D, W) at every date of S; 1,000 draws, seed SEED_RULE + 10 r +
      W + 700. (c) coverage by first trade (review F6): data start = max(listed start, the variant's first entry day),
      which is known at D; the frozen draws and seeds. A combination is called 'works' in the owner text only if it works
      (6) and its sign-flip p (unit 'day') is <= 0.05; survivors 'beat luck' only if their sign-flip p (unit 'day') is
      <= 0.05.
"""
import os, sys, io, re, copy, json, math, time, glob, gzip, shutil, hashlib, argparse, subprocess, datetime as dt
import numpy as np
import pandas as pd

np.seterr(all="ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
REC = os.environ.get("RECENT_DIR") or "/opt/lab/research/recent"
RESEARCH = os.environ.get("RECENT_RESEARCH") or "/opt/lab/research"
SL_DIR = os.environ.get("RECENT_SL_DIR") or "/opt/lab/strategy_lab"
DATA = os.path.join(REC, "data")
OUT = os.path.join(REC, "out")
SAT = os.path.join(REC, "sat")
PREREG = "2026-10-18_recent_regime_prereg.md"
FROZEN_MANIFEST_SHA256 = "216eb457873df6995ea41831875af3364190788966348bae11640b0d72b631b9"   # set at the freeze (section 0.3); `run` refuses unless it matches

DAY = 86_400_000
DE = "2026-10-14"                             # common data end (section 2)
DE_END_MS = 1_792_022_400_000                 # 2026-10-15 00:00:00 UTC: "exit by DE" = exit_ts < DE_END_MS
TF_MS = {"1m": 60_000, "3m": 180_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000, "4h": 14_400_000, "1d": DAY}


def day_ms(s):
    return int(pd.Timestamp(s, tz="UTC").value // 1_000_000)


assert day_ms("2026-10-15") == DE_END_MS


def sha256_file(p, chunk=1 << 20):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def jdump(obj, p):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, default=lambda x: x.item() if hasattr(x, "item") else str(x))
    os.replace(tmp, p)


def utc(ms):
    return "" if ms is None or not np.isfinite(ms) else time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(int(ms) // 1000))


# =====================================================================================================================
# 8.1 sldump: the strategy-lab trade dump
# =====================================================================================================================
def sl_import():
    """The lab copy of strategy_lab.py / strategy_probe.py, read-only (no .pyc written into its folder)."""
    sys.dont_write_bytecode = True
    if SL_DIR not in sys.path:
        sys.path.insert(0, SL_DIR)
    import strategy_lab as L
    import strategy_probe as P
    assert os.path.realpath(os.path.dirname(L.__file__)) == os.path.realpath(SL_DIR), L.__file__
    assert os.path.realpath(os.path.dirname(P.__file__)) == os.path.realpath(SL_DIR), P.__file__
    return L, P


def sl_ids(L, broad_book=True):
    """The variant ids exactly as strategy_lab.run() builds them (same loops, same order)."""
    ids = []
    books = [("", L.FAM, [(s, t, L.H) for s, t in L.EXITS], False)]
    if broad_book:
        books.append(("top30|", L.BROAD, L.EXITS_BROAD, True))
    for prefix, fams, exits, broad in books:
        for fam, (tfs, grid, fn) in fams.items():
            for tf in tfs:
                for p in grid:
                    for side in (("both", "long") if broad else ("both",)):
                        for s_atr, t_r, hm in exits:
                            ex = (f"{side}|stop{s_atr}atr|{'trail' if t_r is None else f'tgt{t_r}R'}|max{hm}" if broad
                                  else f"stop{s_atr}atr|tgt{t_r}R")
                            ids.append(f"{prefix}{fam}|{','.join(f'{k}={v}' for k, v in p.items())}|{tf}|{ex}")
    return ids


def sim_open(L, B, lg, sh, s_atr, t_r, hmax):
    """A copy of strategy_lab.simulate() that is identical except that trades still open at the snapshot end are returned
    (R = NaN) instead of dropped. Returns per kept trade: idx (signal bar), xb (exit bar), r, side, cost_r, e, d."""
    from numpy.lib.stride_tricks import sliding_window_view as swv
    o, h, l, c, atr = B["o"], B["h"], B["l"], B["c"], B["atr"]
    n, hm = len(c), hmax
    empty = dict(idx=np.zeros(0, np.int64), xb=np.zeros(0, np.int64), r=np.zeros(0), side=np.zeros(0),
                 cost_r=np.zeros(0), e=np.zeros(0), d=np.zeros(0))
    if n <= L.WARM + 2:
        return empty
    o, h, l, c = (np.r_[x, np.full(hm, np.nan)] for x in (o, h, l, c))
    Wo, Wh, Wl = swv(o[1:], hm), swv(h[1:], hm), swv(l[1:], hm)
    idx_all, xb_all, r_all, sd_all, cr_all, e_all, d_all = [], [], [], [], [], [], []
    bar_days = float(np.median(np.diff(B["t"][:200]))) / L.DAY
    for sig, side in ((lg, 1), (sh, -1)):
        ok = np.zeros(n, bool)
        ok[L.WARM:n - 1] = True
        idx = np.flatnonzero(ok & sig & (atr > 0))
        if not len(idx):
            continue
        e, d = o[idx + 1], s_atr * atr[idx]
        rows = np.arange(len(idx))
        if t_r is None:
            ext = Wh[idx] if side > 0 else Wl[idx]
            best = (np.maximum if side > 0 else np.minimum).accumulate(ext, axis=1)
            best = np.concatenate([e[:, None], best[:, :-1]], axis=1)
            best = np.fmax(best, e[:, None]) if side > 0 else np.fmin(best, e[:, None])
            stop = best - side * d[:, None]
            hs = (Wl[idx] <= stop) if side > 0 else (Wh[idx] >= stop)
            first = np.where(hs.any(1), hs.argmax(1), hm - 1)
            s_hit, t_hit, stop, tgt = hs[rows, first], np.zeros(len(idx), bool), stop[rows, first], e
        else:
            stop, tgt = e - side * d, e + side * t_r * d
            hs = (Wl[idx] <= stop[:, None]) if side > 0 else (Wh[idx] >= stop[:, None])
            ht = (Wh[idx] >= tgt[:, None]) if side > 0 else (Wl[idx] <= tgt[:, None])
            hit = hs | ht
            first = np.where(hit.any(1), hit.argmax(1), hm - 1)
            s_hit, t_hit = hs[rows, first], ht[rows, first]
        gap = Wo[idx][rows, first]
        stop_px = np.fmin(stop, gap) if side > 0 else np.fmax(stop, gap)
        x = np.where(s_hit, stop_px, np.where(t_hit, tgt, c[idx + 1 + first]))
        r = side * (x - e) / d - L.COST * e / d - L.FUND_DAY * (1 + first) * bar_days * e / d
        idx_all.append(idx); xb_all.append(idx + 1 + first); r_all.append(r)
        sd_all.append(np.full(len(idx), side)); cr_all.append(L.COST * e / d); e_all.append(e); d_all.append(d)
    if not idx_all:
        return empty
    idx, xb, r = np.concatenate(idx_all), np.concatenate(xb_all), np.concatenate(r_all)
    order = np.argsort(idx, kind="stable")
    keep, free = [], -1
    for k in order:
        if idx[k] >= free:
            keep.append(k); free = xb[k]
    keep = np.array(keep, int)                   # (simulate() drops the non-finite r here; this copy keeps them)
    return dict(idx=idx[keep], xb=xb[keep], r=r[keep], side=np.concatenate(sd_all)[keep],
                cost_r=np.concatenate(cr_all)[keep], e=np.concatenate(e_all)[keep], d=np.concatenate(d_all)[keep])


def day_closes(B, tf):
    """(first day, closes): close of the last bar of B closing at or before the end of each UTC day (K3)."""
    t = B["t"]
    d0, d1 = int(t[0] // DAY), int(t[-1] // DAY)
    days = np.arange(d0, d1 + 1, dtype=np.int64)
    j = np.searchsorted(t, (days + 1) * DAY - TF_MS[tf], side="right") - 1
    return d0, B["c"][np.maximum(j, 0)]


def sl_trade_rows(L, B, tf, sim, de_end=DE_END_MS):
    """Trades of one symbol with exact times, the DE cut and the forced marks (8.1). Returns a dict of arrays."""
    t, n, L_ms = B["t"], len(B["c"]), TF_MS[tf]
    ent_bar = sim["idx"] + 1
    entry_ts = t[ent_bar]
    open_snap = ~np.isfinite(sim["r"])
    xb = sim["xb"]
    exit_ts = np.where(xb < n, t[np.minimum(xb, n - 1)] + L_ms - 1, np.iinfo(np.int64).max)
    live_at_de = t[-1] >= de_end - L_ms                                   # the symbol still has a bar closing at DE
    dropped_delist = open_snap & ~live_at_de                              # K5: open at a dead coin's last bar
    keep = (entry_ts < de_end) & ~dropped_delist
    forced = keep & (open_snap | (exit_ts >= de_end))
    R = sim["r"].copy()
    jde = int(np.searchsorted(t, de_end - L_ms, side="right") - 1)      # last bar closing by DE (K2)
    bar_days = float(np.median(np.diff(t[:200]))) / L.DAY
    if forced.any():
        f = np.flatnonzero(forced)
        assert jde >= ent_bar[f].max()
        C = B["c"][jde]
        e, d, s = sim["e"][f], sim["d"][f], sim["side"][f]
        held = jde - sim["idx"][f]                                       # bars from the entry bar to jde, inclusive
        R[f] = s * (C - e) / d - sim["cost_r"][f] - L.FUND_DAY * held * bar_days * e / d
        exit_ts = exit_ts.copy()
        exit_ts[f] = t[jde] + L_ms - 1
    k = np.flatnonzero(keep)
    return dict(entry_ts=entry_ts[k], exit_ts=exit_ts[k], R=R[k], side=sim["side"][k].astype(np.int8),
                cost_r=sim["cost_r"][k], e=sim["e"][k], d=sim["d"][k], forced=forced[k],
                open_snap=open_snap[k]), int((dropped_delist & (entry_ts < de_end)).sum())


def sl_mtm(rows, d0, dc, de_day):
    """Daily mark-to-market (8.1): mark_k = side x (C_k - e) / d for each day close from the entry day to the day before
    the exit day; the exit day books R minus the last mark, so the marks sum to R. Returns (days, M) summed per day."""
    ed = rows["entry_ts"] // DAY
    xd = rows["exit_ts"] // DAY
    nd = (xd - ed + 1).astype(np.int64)
    if not len(nd):
        return np.zeros(0, np.int64), np.zeros(0)
    tid = np.repeat(np.arange(len(nd)), nd)
    off = np.arange(nd.sum()) - np.repeat(np.cumsum(nd) - nd, nd)
    day = ed[tid] + off
    last = off == nd[tid] - 1
    C = dc[np.clip(day - d0, 0, len(dc) - 1)]
    mark = np.where(last, np.nan, rows["side"][tid] * (C - rows["e"][tid]) / rows["d"][tid])
    prev = np.r_[0.0, mark[:-1]]
    prev[off == 0] = 0.0
    M = np.where(last, rows["R"][tid] - prev, mark - prev)
    ok = day <= de_day
    day, M = day[ok], M[ok]
    if not len(day):
        return np.zeros(0, np.int64), np.zeros(0)
    u, inv = np.unique(day, return_inverse=True)
    return u, np.bincount(inv, weights=M)


def report_cut_range(report):
    end_lo = pd.Timestamp(report["run_utc"], tz="UTC").value // 1_000_000
    end_hi = end_lo + 60_000
    el_hi = (report["minutes"] + 0.05) * 60_000
    return int(end_lo - el_hi - 30 * DAY), int(end_hi - 30 * DAY)


def sl_snapshot(L):
    files = sorted(glob.glob(os.path.join(L.DATA, "*.pkl")) + glob.glob(os.path.join(L.UDATA, "*.pkl")))
    return dict(n_files=len(files), max_mtime=max(os.path.getmtime(f) for f in files),
                report_mtime=os.path.getmtime(os.path.join(SL_DIR, "report.json")),
                state_mtime=os.path.getmtime(os.path.join(SL_DIR, "state.json")))


def cmd_sldump(a):
    L, P = sl_import()
    t0 = time.time()
    os.makedirs(DATA, exist_ok=True)
    rp, sp = os.path.join(SL_DIR, "report.json"), os.path.join(SL_DIR, "state.json")
    report, state = json.load(open(rp)), json.load(open(sp))
    snap0 = sl_snapshot(L)
    hashes = {f: sha256_file(os.path.join(SL_DIR, f)) for f in ("report.json", "state.json", "strategy_lab.py",
                                                               "strategy_probe.py")}
    assert snap0["max_mtime"] <= snap0["report_mtime"], "data changed after report.json: wait for the next cron run"
    members = L.universe()
    ids = sl_ids(L)
    assert len(ids) == len(set(ids)) == 616 and sorted(ids) == state["tested"], "variant list != state.json tested"
    if a.only:
        ids = [i for i in ids if i in set(a.only)]
    cut_lo, cut_hi = report_cut_range(report)
    gate_rows = {r["id"]: r for r in report["top10"]} | {r["id"]: r for r in report["best_per_family"].values()}
    gate_ids = sorted(set(gate_rows) | set(report["shadow"]))
    caches, sigc, dcs = {False: {}, True: {}}, {}, {}
    usyms = sorted({x for v in members.values() for x in v})
    symcode = {s: i for i, s in enumerate(sorted(set(usyms) | set(L.SYMS)))}
    trade_parts, mtm_parts, gate, simcheck = [], [], {}, {}
    de_day = DE_END_MS // DAY - 1
    cur_cfg, n_dropped_delist = None, 0
    for vi, vid in enumerate(ids):
        broad, fam, p, tf, side, s_atr, t_r, hm = P.parse(vid)
        fn = (L.BROAD if broad else L.FAM)[fam][2]
        cfg = (broad, fam, json.dumps(p, sort_keys=True), tf)
        if cfg != cur_cfg:                               # ids are config-major: keep only this config's signals
            sigc, cur_cfg = {}, cfg
        cache = caches[broad]
        closedT, closedR = [], []
        check = vid in gate_ids
        lsT, lsR = [], []
        parts, mparts = [], []
        for sym in (usyms if broad else L.SYMS):          # the probe's loop (strategy_probe.trades)
            if (sym, tf) not in cache:
                B = L.load(sym, tf, broad)
                if B is not None and broad:
                    B["inU"] = L.in_universe(B, sym, members)
                cache[(sym, tf)] = B
                if B is not None:
                    dcs[(broad, sym, tf)] = day_closes(B, tf)
            B = cache[(sym, tf)]
            if B is None:
                continue
            if sym not in sigc:
                lg, sh = fn(B, **p)
                if broad:
                    lg, sh = lg & B["inU"], sh & B["inU"]
                sigc[sym] = (lg, sh)
            lg, sh = sigc[sym]
            if side == "long":
                sh = np.zeros_like(sh)
            sim = sim_open(L, B, lg, sh, s_atr, t_r, hm)
            fin = np.isfinite(sim["r"])
            closedT.append(B["t"][sim["idx"][fin] + 1]); closedR.append(sim["r"][fin])
            if check:                                    # the copy must equal strategy_lab.simulate on closed trades
                T2, R2 = L.simulate(B, lg, sh, s_atr, t_r, hm)
                lsT.append(T2); lsR.append(R2)
            rows, ndrop = sl_trade_rows(L, B, tf, sim)
            n_dropped_delist += ndrop
            if len(rows["R"]):
                d0, dc = dcs[(broad, sym, tf)]
                mparts.append(sl_mtm(rows, d0, dc, de_day))
                rows["sym"] = np.full(len(rows["R"]), symcode[sym], np.int32)
                parts.append(rows)
        if parts:
            df = pd.DataFrame({k: np.concatenate([x[k] for x in parts]) for k in parts[0]})
            df.insert(0, "vcode", np.int32(ids.index(vid)))
            trade_parts.append(df)
            dd = np.concatenate([x[0] for x in mparts])
            u, inv = np.unique(dd, return_inverse=True)
            mtm_parts.append(pd.DataFrame({"vcode": np.int32(ids.index(vid)), "day": u,
                                           "M": np.bincount(inv, weights=np.concatenate([x[1] for x in mparts]))}))
        T = np.concatenate(closedT) if closedT else np.zeros(0, np.int64)
        R = np.concatenate(closedR) if closedR else np.zeros(0)
        if check:
            T2 = np.concatenate(lsT) if lsT else np.zeros(0, np.int64)
            R2 = np.concatenate(lsR) if lsR else np.zeros(0)
            simcheck[vid] = bool(np.array_equal(T, T2) and np.array_equal(R, R2))
            g = {}
            for cname, cut in (("cut_lo", cut_lo), ("cut_hi", cut_hi)):
                h = T < cut
                mine = dict(hist=L.stats(T[h], R[h]), last30d=L.stats(T[~h], R[~h]), quarters_up=L.quarters_up(T[h], R[h]))
                if vid in gate_rows:
                    rr = gate_rows[vid]
                    g[cname] = all(mine[k] == rr[k] for k in ("hist", "last30d", "quarters_up"))
            if vid in report["shadow"]:
                since = report["shadow"][vid]["since"]
                g["forward"] = L.stats(T[T > since], R[T > since]) == report["shadow"][vid]["forward"]
            gate[vid] = g
        if (vi + 1) % 50 == 0:
            print(f"{vi + 1}/{len(ids)} variants, {time.time() - t0:.0f}s", flush=True)
    snap1 = sl_snapshot(L)
    same_snap = snap1 == snap0 and all(sha256_file(os.path.join(SL_DIR, f)) == h for f, h in hashes.items())
    n_gate = len([v for v in gate_ids if v in gate])
    ok = (same_snap and (a.only or n_gate == len(gate_ids)) and all(all(g.values()) for g in gate.values())
          and all(simcheck.values()))
    tr = pd.concat(trade_parts, ignore_index=True)
    syms_sorted = sorted(symcode, key=symcode.get)
    tr.insert(0, "variant", pd.Categorical.from_codes(tr.pop("vcode").to_numpy(), categories=ids))
    tr["sym"] = pd.Categorical.from_codes(tr["sym"].to_numpy(), categories=syms_sorted)
    mt = pd.concat(mtm_parts, ignore_index=True)
    mt.insert(0, "variant", pd.Categorical.from_codes(mt.pop("vcode").to_numpy(), categories=ids))
    meta = dict(made_utc=time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), seconds=round(time.time() - t0, 1),
                variants=int(tr.variant.nunique()), ids_requested=len(ids), rows=int(len(tr)),
                forced=int(tr.forced.sum()), open_at_snapshot=int(tr.open_snap.sum()), mtm_rows=int(len(mt)),
                dropped_open_at_dead_coin_end=n_dropped_delist,
                entry_range=[utc(tr.entry_ts.min()), utc(tr.entry_ts.max())],
                exit_range=[utc(tr.exit_ts.min()), utc(tr.exit_ts.max())],
                sl_hashes=hashes, snapshot=snap0, snapshot_unchanged=same_snap, report_run_utc=report["run_utc"],
                btc_last_bar_ms=report["btc_last_bar_ms"], cut_range=[cut_lo, cut_hi],
                gate_ids=gate_ids, gate={k: v for k, v in gate.items()}, simulate_copy_equal=simcheck,
                gate_pass=bool(ok), only=a.only or None, de_end_ms=DE_END_MS)
    suffix = "_partial" if a.only else ""
    if ok or a.only:
        tr.to_parquet(os.path.join(DATA, f"sl_trades{suffix}.parquet"), index=False)
        mt.to_parquet(os.path.join(DATA, f"sl_mtm{suffix}.parquet"), index=False)
        meta["files"] = {f: sha256_file(os.path.join(DATA, f)) for f in (f"sl_trades{suffix}.parquet", f"sl_mtm{suffix}.parquet")}
    jdump(meta, os.path.join(DATA, f"sl_dump_meta{suffix}.json"))
    print(json.dumps({k: meta[k] for k in ("variants", "rows", "forced", "open_at_snapshot", "mtm_rows",
                                           "dropped_open_at_dead_coin_end", "entry_range",
                                           "exit_range", "snapshot_unchanged", "gate_pass", "seconds")}), flush=True)
    print("gate:", sum(all(g.values()) for g in gate.values()), "of", len(gate), "match; simulate copy equal:",
          sum(simcheck.values()), "of", len(simcheck), flush=True)
    bad = [k for k, g in gate.items() if not all(g.values())] + [k for k, v in simcheck.items() if not v]
    if bad:
        print("gate mismatch:", bad, flush=True)
    if not ok and not a.only:
        raise SystemExit("sldump gate FAILED: no trade table written")


# =====================================================================================================================
# 8.2 satellites: copies in sat/<name>/, a reproduction gate on the original data end, then a re-run to DE
# =====================================================================================================================
HERE_PATCH = ("HERE = os.path.dirname(os.path.abspath(__file__))", "import os; HERE = os.path.dirname(os.path.abspath(__file__))")
SAT_SPEC = {   # script, extra files/dirs copied, the original results file, textual patches of the copy (logged)
    "sl-xs-reversal": dict(script="xs_bt.py", files=["grid.json"], results="results.json", patches=[]),
    "sl-pairs": dict(script="pairs_bt.py", files=["grid.json", "universe_top30.json"], results="results.json",
                     patches=[("exit_t=t[idx[keep] + 1] + (xb[keep] - idx[keep] - 1) * step", "exit_t=t[xb[keep]]")]),
    "sl-seasonality": dict(script="seasonality.py", files=["grid.json", "design.json"], results="final.json", patches=[]),
    "sl-btc-lead": dict(script="btc_lead.py", files=["grid.json"], results="results.json",
                        patches=[('HERE = "/opt/lab/research/sl-btc-lead"', HERE_PATCH[1]),
                                 ('"side": d["side"], "cost_r": d["cost_r"]}))', '"side": d["side"], "cost_r": d["cost_r"], "exit_t": d["exit_t"]}))')]),
    "sl2-maker": dict(script="maker.py", files=["grid.json", "ticks.json"], results="results.json",
                      patches=[('HERE = "/opt/lab/research/sl2-maker"', HERE_PATCH[1]),
                               ("rows.append(dict(E=E, side=sd, filled=True, R=", "rows.append(dict(E=E, side=sd, filled=True, xt=xt, R=")]),
    "sl2-perp-premium": dict(script="premium_bt.py", files=["grid.json", "grid.json.sha256", "download.json",
                                                            "universe_top30.json", "data"], results="results.json",
                             patches=[('"side": d["side"], "cost_r": d["cost_r"]}))', '"side": d["side"], "cost_r": d["cost_r"], "exit_t": d["exit_t"]}))')]),
    "sl2-cb-premium": dict(script="cb_premium.py", files=["grid.json", "download_cb.py", "data"], results="results.json",
                           patches=[('HERE = "/opt/lab/research/sl2-cb-premium"', HERE_PATCH[1]),
                                    ('cb = pd.read_pickle(f"{HERE}/data/cb_{coin}_1h.pkl")',
                                     'cb = pd.read_pickle(f"{HERE}/{os.environ.get(\'CB_DATA\', \'data\')}/cb_{coin}_1h.pkl")')],
                           extra_patches={"download_cb.py": [('HERE = "/opt/lab/research/sl2-cb-premium"', HERE_PATCH[1]),
                                                             ('p = f"{HERE}/data/cb_{coin}_1h.pkl"',
                                                              'p = f"{HERE}/{os.environ.get(\'CB_DATA\', \'data\')}/cb_{coin}_1h.pkl"')]}),
}
SAT_RUN2_END = day_ms("2026-10-10") + (12 * 60 + 58) * 60_000      # strategy-lab run2 on 10 Oct finished 12:58 UTC


def sat_prepare(name):
    """Copy the satellite's script + grid (+ files) into sat/<name>/ (once) and apply the logged textual patches."""
    spec, src, dst = SAT_SPEC[name], os.path.join(RESEARCH, name), os.path.join(SAT, name)
    os.makedirs(dst, exist_ok=True)
    log = dict(source=src, copied={}, patches=[])
    for f in [spec["script"]] + spec["files"]:
        s, d = os.path.join(src, f), os.path.join(dst, f)
        if os.path.isdir(s):
            if not os.path.isdir(d):
                shutil.copytree(s, d)
            log["copied"][f] = dict(files=len(os.listdir(s)),
                                    sha256=hashlib.sha256("".join(sha256_file(os.path.join(s, x))
                                                                  for x in sorted(os.listdir(s))).encode()).hexdigest())
            continue
        if not os.path.exists(d):
            shutil.copy2(s, d)
        log["copied"][f] = sha256_file(s)
    for fname, pats in [(spec["script"], spec["patches"])] + list(spec.get("extra_patches", {}).items()):
        p = os.path.join(dst, fname)
        txt = open(os.path.join(src, fname), encoding="utf-8").read()
        for old, new in pats:
            assert txt.count(old) == 1, (name, fname, old)
            txt = txt.replace(old, new)
            log["patches"].append(dict(file=fname, old=old, new=new))
        open(p, "w", encoding="utf-8").write(txt)
        log.setdefault("copy_sha256", {})[fname] = sha256_file(p)
    return log


def sat_install(L, state):
    """Wrap strategy_lab.load (truncation at state['X']: bars whose close is <= X) and strategy_lab.simulate (exact exit
    times; the closed trades are checked against the original simulate on every call)."""
    if getattr(L, "_recent_wrapped", False):
        return
    orig_load, orig_sim = L.load, L.simulate

    def load(sym, tf, broad=False):
        B = orig_load(sym, tf, broad)
        X = state.get("X")
        if B is None or X is None:
            return B
        m = B["t"] + TF_MS[tf] - 1 <= X
        if m.all():
            return B
        if m.sum() < L.WARM + L.H + 10:
            return None
        return {k: (v[m] if isinstance(v, np.ndarray) and len(v) == len(m) else v) for k, v in B.items()}

    def simulate(B, lg, sh, s_atr, t_r, hmax=L.H, detail=False):
        res = orig_sim(B, lg, sh, s_atr, t_r, hmax, detail)
        sim = sim_open(L, B, lg, sh, s_atr, t_r, hmax)
        fin = np.isfinite(sim["r"])
        T, R = B["t"][sim["idx"][fin] + 1], sim["r"][fin]
        same = np.array_equal(T, res[0]) and np.array_equal(R, res[1])
        state["sim_calls"] = state.get("sim_calls", 0) + 1
        if not same:
            state["sim_mismatch"] = state.get("sim_mismatch", 0) + 1
        if not detail:
            return res
        d = res[2] if len(res) > 2 else {}
        if not len(res[0]):
            return res[0], res[1], dict(exit_t=np.zeros(0, np.int64), side=np.zeros(0), cost_r=np.zeros(0))
        step = int(np.median(np.diff(B["t"][:200])))
        return res[0], res[1], dict(exit_t=B["t"][sim["xb"][fin]] + step - 1, side=d["side"], cost_r=d["cost_r"])

    L.load, L.simulate, L._recent_wrapped = load, simulate, True


def sat_import(name, tag):
    import importlib.util
    p = os.path.join(SAT, name, SAT_SPEC[name]["script"])
    spec = importlib.util.spec_from_file_location(f"sat_{name.replace('-', '_')}_{tag}", p)
    mod = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(mod)
    return mod


def sat_results(name):
    r = json.load(open(os.path.join(RESEARCH, name, SAT_SPEC[name]["results"])))
    if name == "sl-seasonality":
        return r["cut_ms"], {k: v for k, v in r["rows"].items()}
    if name == "sl-xs-reversal":
        return r["cut_ms"], r["results"]
    if name == "sl2-perp-premium":
        return r["cut_ms"], {x["id"]: x for x in r["rows"]}
    return r["cut_ms"], {x["id"]: x for x in r["results"]}


def sat_variants(mod, name):
    return json.load(open(os.path.join(SAT, name, "grid.json"), encoding="utf-8"))["variants"]


def sat_stop(name, v, mod):
    """The variant's stop parameter (ATR multiple, or sd multiple for pairs); every trade of the variant has this stop."""
    if name == "sl2-maker":
        return float(mod.GRID["strategies"][v["strat"]]["stop_atr"])
    return float(v[{"sl-xs-reversal": "stop", "sl-pairs": "stop_sd"}.get(name, "stop_atr")])


def sat_context(L, mod, name):
    if name == "sl-xs-reversal":
        mod.setup()
        return {}
    if name == "sl-pairs":
        return dict(mem=L.universe(30))
    if name == "sl-seasonality":
        return dict(books=mod.load_books())
    if name == "sl-btc-lead":
        mem = L.universe()
        return dict(data={tf: mod.prep(tf, mem) for tf in ("1h", "15m")})
    if name == "sl2-maker":
        sigs, b5 = mod.prep({"usopen", "thu", "btclead"})
        return dict(sigs=sigs, b5=b5)
    if name == "sl2-perp-premium":
        dl = json.load(open(os.path.join(SAT, name, "download.json")))
        return dict(data=mod.load_all(dl["symbols"], L.universe(top=30)))
    if name == "sl2-cb-premium":
        prem, Z, bars = mod.prep(L.universe())
        return dict(Z=Z, bars=bars)
    raise KeyError(name)


def sat_trades(mod, name, ctx, v):
    """(module's own trade frame, normalised frame: sym, entry_ts, exit_ts, R, side)."""
    if name == "sl-xs-reversal":
        df = mod.run_variant(v, mod.PANELS[v["tf"]])
        sym, ent, ext = df["sym"], df["T"], df["exit_t"]
    elif name == "sl-pairs":
        df = mod.run_variant(v, ctx["mem"])
        sym, ent, ext = df["pair"], df["T"], df["exit_t"]
    elif name == "sl-seasonality":
        df = mod.trades(ctx["books"], v)
        sym, ent, ext = df["sym"], df["T"], df["exit_t"]
    elif name == "sl-btc-lead":
        df = mod.run_variant(v, ctx["data"][v["tf"]])
        sym, ent, ext = df["sym"], df["T"], df["exit_t"]
    elif name == "sl2-maker":
        df = mod.run_variant(v, ctx["sigs"][v["strat"]], ctx["b5"])
        f = df[df.filled == True] if len(df) else df
        if not len(f):
            return df, pd.DataFrame(columns=["sym", "entry_ts", "exit_ts", "R", "side", "stop_pct"])
        out = pd.DataFrame({"sym": f["sym"].astype(str).to_numpy(), "entry_ts": f["E"].to_numpy(np.int64),
                            "exit_ts": f["xt"].to_numpy(np.int64) - 1, "R": f["R"].to_numpy(float),
                            "side": f["side"].to_numpy(np.int8), "stop_pct": f["d_pct"].to_numpy(float) / 100})
        return df, out
    elif name == "sl2-perp-premium":
        df = mod.run_variant(v, ctx["data"])
        sym, ent, ext = df["sym"], df["T"], df["exit_t"]
    elif name == "sl2-cb-premium":
        df = mod.run_variant(v, ctx["Z"], ctx["bars"])
        sym, ent, ext = df["sym"], df["T"], df["exit_t"]
    else:
        raise KeyError(name)
    cr = df["cost_r"].to_numpy(float) if "cost_r" in df else np.full(len(df), np.nan)
    if name == "sl-pairs":
        stop_pct = np.full(len(df), np.nan)                 # spread stop in sd units: no single-leg price distance
    else:
        stop_pct = 0.0016 / cr                              # cost_r = COST x e / d  ->  d / e = COST / cost_r
    out = pd.DataFrame({"sym": sym.astype(str).to_numpy(), "entry_ts": np.asarray(ent, np.int64),
                        "exit_ts": np.asarray(ext, np.int64), "R": df["R"].to_numpy(float),
                        "side": df["side"].to_numpy(np.int8), "stop_pct": stop_pct})
    return df, out


def sat_eval(L, mod, name, df, cut, v):
    if name == "sl-xs-reversal":
        mod.CUT = cut
        return mod.judge(df)
    if name == "sl-pairs":
        return mod.evaluate(df, cut, mod.GRID["pass_bar"]["t_hurdle"])
    if name == "sl-seasonality":
        h, f = df[df["T"] < cut], df[df["T"] >= cut]
        return dict(hist=mod.st(h), last30d=mod.st(f), quarters_up=mod.qu(h))
    if name in ("sl-btc-lead", "sl2-maker", "sl2-cb-premium"):
        return mod.evaluate(df, cut)
    if name == "sl2-perp-premium":
        return mod.evaluate(df, cut, json.load(open(os.path.join(SAT, name, "grid.json")))["t_hurdle"])
    raise KeyError(name)


def sat_extend_premium(name, members):
    """sl2-perp-premium to DE: the satellite's own 1h premium files, extended for the current month's members with the
    batch-2 premium index (research/batch2/data/premium_1h, close = premium) for hours after the file's last row and
    before DE end. Overlapping hours are compared (logged)."""
    src, dst = os.path.join(SAT, name, "data"), os.path.join(SAT, name, "data_de")
    os.makedirs(dst, exist_ok=True)
    cur = members.get("2026-10", [])
    log = dict(extended=0, rows_added=0, overlap_rows=0, overlap_max_abs_diff=0.0, no_batch2=[])
    for f in sorted(os.listdir(src)):
        df = pd.read_pickle(os.path.join(src, f))
        sym = f[:-4]
        if sym in cur:
            bp = os.path.join(RESEARCH, "batch2", "data", "premium_1h", f"{sym}.parquet")
            if os.path.exists(bp):
                b = pd.read_parquet(bp, columns=["open_time", "close"]).rename(columns={"open_time": "t", "close": "p"})
                ov = df.merge(b, on="t", suffixes=("", "_b"))
                ov = ov[ov.t >= day_ms("2026-09-01")]
                log["overlap_rows"] += int(len(ov))
                if len(ov):
                    log["overlap_max_abs_diff"] = max(log["overlap_max_abs_diff"], float((ov.p - ov.p_b).abs().max()))
                add = b[(b.t > df.t.max()) & (b.t + 3_600_000 - 1 < DE_END_MS)]
                if len(add):
                    df = pd.concat([df, add], ignore_index=True)
                    log["extended"] += 1
                    log["rows_added"] += int(len(add))
            else:
                log["no_batch2"].append(sym)
        df.to_pickle(os.path.join(dst, f))
    return log


def sat_extend_cb(name):
    """sl2-cb-premium to DE: copy data/ to data_de/ and top it up with the satellite's own download_cb.py (Coinbase
    public candles, no keys)."""
    src, dst = os.path.join(SAT, name, "data"), os.path.join(SAT, name, "data_de")
    if not os.path.isdir(dst):
        shutil.copytree(src, dst)
    env = dict(os.environ, CB_DATA="data_de", PYTHONDONTWRITEBYTECODE="1")
    r = subprocess.run([sys.executable, "-u", os.path.join(SAT, name, "download_cb.py")], env=env, capture_output=True,
                       text=True, timeout=900)
    out = dict(rc=r.returncode, stdout=r.stdout[-2000:], stderr=r.stderr[-2000:])
    for c in ("BTC", "ETH"):
        d = pd.read_pickle(os.path.join(dst, f"cb_{c}_1h.pkl"))
        out[c] = dict(rows=int(len(d)), last=utc(d.t.max()))
    return out


def sat_one(name, phases=("repro", "de")):
    """One satellite in this process: reproduction gate (candidate data ends), then the re-run to DE if reproduced."""
    L, _ = sl_import()
    state = {}
    sat_install(L, state)
    t0 = time.time()
    meta = dict(name=name, made_utc=time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), prepare=sat_prepare(name))
    cut, orig = sat_results(name)
    now_orig = cut + 30 * DAY
    meta["orig_cut_ms"], meta["orig_now"] = cut, utc(now_orig)
    u_ref = os.path.join(RESEARCH, "sl-pairs", "universe_top30.json")
    meta["universe_equal_10oct_file"] = (json.load(open(u_ref)) == L.universe(30))
    attempts, reproduced = [], None
    if "repro" in phases:
        for X in sorted({now_orig, SAT_RUN2_END}, reverse=True):
            state.update(X=X, sim_calls=0, sim_mismatch=0)
            os.environ["CB_DATA"] = "data"
            mod = sat_import(name, f"r{len(attempts)}")
            ctx = sat_context(L, mod, name)
            mism, nvar, stop_bad = [], 0, []
            for v in sat_variants(mod, name):
                raw, _ = sat_trades(mod, name, ctx, v)
                e = sat_eval(L, mod, name, raw, cut, v)
                o = orig.get(v["id"])
                nvar += 1
                if o is None or any(e[k] != o[k] for k in ("hist", "last30d", "quarters_up")):
                    mism.append(dict(id=v["id"], parts=[k for k in ("hist", "last30d", "quarters_up")
                                                        if o is None or e[k] != o[k]]))
                s = sat_stop(name, v, mod)
                if not s > 0:
                    stop_bad.append(v["id"])
            att = dict(X=utc(X), variants=nvar, in_results=len(orig), mismatches=len(mism),
                       mismatch_ids=mism[:20], hist_mismatches=sum("hist" in m["parts"] for m in mism),
                       sim_calls=state["sim_calls"], sim_copy_mismatch=state["sim_mismatch"], stop_missing=stop_bad,
                       seconds=round(time.time() - t0, 1))
            attempts.append(att)
            print(name, "repro attempt", json.dumps({k: att[k] for k in ("X", "variants", "in_results", "mismatches",
                                                                         "hist_mismatches", "sim_copy_mismatch")}),
                  flush=True)
            if not mism and nvar == len(orig) and not state["sim_mismatch"] and not stop_bad:
                reproduced = X
                break
            del mod, ctx
    meta["repro_attempts"], meta["reproduced"] = attempts, reproduced is not None
    meta["reproduced_at_X"] = utc(reproduced) if reproduced else None
    if reproduced is not None and "de" in phases:
        state.update(X=None, sim_calls=0, sim_mismatch=0)
        if name == "sl2-perp-premium":
            meta["extend"] = sat_extend_premium(name, L.universe(top=30))
        if name == "sl2-cb-premium":
            meta["extend"] = sat_extend_cb(name)
            os.environ["CB_DATA"] = "data_de"
        mod = sat_import(name, "de")
        if name == "sl2-perp-premium":
            mod.DATA = os.path.join(SAT, name, "data_de")
        ctx = sat_context(L, mod, name)
        parts, dropped_after_de = [], 0
        for v in sat_variants(mod, name):
            _, df = sat_trades(mod, name, ctx, v)
            ok = (df.exit_ts < DE_END_MS) & (df.entry_ts < DE_END_MS)
            dropped_after_de += int(((df.entry_ts < DE_END_MS) & ~ok).sum())
            df = df[ok].copy()
            df.insert(0, "variant", v["id"])
            df["stop_val"] = sat_stop(name, v, mod)
            parts.append(df)
        tr = pd.concat(parts, ignore_index=True)
        p = os.path.join(SAT, name, "trades_de.parquet")
        tr.to_parquet(p, index=False)
        meta["de"] = dict(variants=int(tr.variant.nunique()), grid_variants=len(parts), rows=int(len(tr)),
                          entered_by_de_exit_after_de_dropped=dropped_after_de,
                          entry_range=[utc(tr.entry_ts.min()), utc(tr.entry_ts.max())],
                          exit_range=[utc(tr.exit_ts.min()), utc(tr.exit_ts.max())],
                          sim_calls=state["sim_calls"], sim_copy_mismatch=state["sim_mismatch"],
                          file=os.path.relpath(p, REC), sha256=sha256_file(p))
        print(name, "de", json.dumps({k: meta["de"][k] for k in ("variants", "rows", "entered_by_de_exit_after_de_dropped",
                                                                 "entry_range", "exit_range", "sim_copy_mismatch")}),
              flush=True)
    meta["seconds"] = round(time.time() - t0, 1)
    jdump(meta, os.path.join(SAT, name, "sat_meta.json"))
    return meta


def cmd_satellites(a):
    names = a.only or list(SAT_SPEC)
    if len(names) == 1:
        sat_one(names[0], tuple(a.phases))
        return
    for n in names:                                       # one process per satellite (isolated caches and memory)
        r = subprocess.run([sys.executable, "-u", os.path.abspath(__file__), "satellites", "--only", n, "--phases",
                            *a.phases], env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        print(n, "exit code", r.returncode, flush=True)


# =====================================================================================================================
# 2 / 8.3 load: one trade table (+ mtm, books, manifest). Prints counts, date ranges and hashes only.
# =====================================================================================================================
CORE = ("SL", "SW", "B2", "SAT")
GATING = ("SL", "SW", "B2", "SAT", "FRR", "R7D", "TB", "HTF")
REPORT_ONLY = ("UNL",)
SE_DAY = {"SL": DE, "SW": DE, "B2": DE, "SAT": DE, "FRR": "2026-10-06", "R7D": "2026-10-10", "TB": "2026-10-09",
          "HTF": "2026-09-30", "UNL": "2026-10-09"}
SAT_START = {"sl-xs-reversal": "2022-03-01", "sl-pairs": "2022-03-01", "sl-seasonality": "2022-01-01",
             "sl-btc-lead": "2022-03-01", "sl2-maker": "2025-09-01", "sl2-perp-premium": "2022-03-01",
             "sl2-cb-premium": "2022-03-01"}
TB_NORMAL = ["V0_current", "N1a_fresh1", "N1d_fresh1_brk20", "N1f_keep_full", "C2_wf_restrict", "K1_C2+D+E", "K2_C2+D"]
TB_SPECIAL = ["ft1", "ft2"]
COLS = ["variant_id", "source", "family", "group", "entry_ts", "exit_ts", "R", "w", "side", "symbol", "forced", "stop_ok",
        "unit", "exit_type", "stop_pct", "executable"]
EXIT_TOKEN = re.compile(r"^(stop[\d.]*\w*|tgt[\d.]+R|trail|time|max\d+d?|hold\d+|exitz\d+|exit=\w+|S\d|S[\d.]+|rr[\d.]+|"
                        r"time\d+bars.*)$")
FRR_EXIT_TOKEN = re.compile(r"^(stop[\d.]+|T2|T3|TR|TIME\d+)$")


def group_of(tokens, sep="|"):
    """The signal group: the variant id without its exit / stop tokens (used only for the short-list, section 6)."""
    pat = FRR_EXIT_TOKEN if sep == "_" else EXIT_TOKEN
    return sep.join(t for t in tokens if not pat.match(t))


STR_COLS = ("variant_id", "source", "family", "group", "symbol", "unit", "exit_type")


def cat(v, n):
    """A categorical column (low memory for millions of rows): scalars, Categoricals and string arrays."""
    if isinstance(v, pd.Categorical):
        return v
    if isinstance(v, pd.Series) and isinstance(v.dtype, pd.CategoricalDtype):
        return v.array
    if np.ndim(v) == 0:
        return pd.Categorical.from_codes(np.zeros(n, np.int8), categories=[str(v)])
    return pd.Categorical(np.asarray(v).astype(str))


def frame(n, **cols):
    out = {}
    for c in COLS:
        v = cols.get(c)
        if v is None:
            v = {"w": 1.0, "forced": False, "stop_ok": True, "unit": "R", "exit_type": "", "stop_pct": np.nan,
                 "executable": np.nan, "side": 0, "symbol": ""}[c]
        if c in STR_COLS:
            out[c] = cat(v, n)
        else:
            out[c] = np.full(n, v) if np.ndim(v) == 0 else np.asarray(v)
    df = pd.DataFrame(out)
    df["side"] = df.side.astype(np.int8)
    df["forced"] = df.forced.astype(bool)
    df["stop_ok"] = df.stop_ok.astype(bool)
    return df


def concat_frames(frames):
    """Concatenate trade frames keeping the string columns categorical (sorted categories)."""
    from pandas.api.types import union_categoricals
    out = {}
    for c in frames[0].columns:
        if c in STR_COLS:
            out[c] = union_categoricals([f[c].array for f in frames], sort_categories=True)
        else:
            out[c] = np.concatenate([f[c].to_numpy() for f in frames])
    return pd.DataFrame(out)


def recode(codes_cat, fn):
    """Apply fn to the categories of a categorical and keep the codes (cheap per-category string building)."""
    c = pd.Categorical(codes_cat)
    newcats = [fn(x) for x in c.categories]
    u = sorted(set(newcats))
    pos = {x: i for i, x in enumerate(u)}
    m = np.array([pos[x] for x in newcats], np.int32)
    return pd.Categorical.from_codes(np.where(c.codes >= 0, m[c.codes], -1), categories=u)


def read_sl(log):
    p = os.path.join(DATA, "sl_trades.parquet")
    meta = json.load(open(os.path.join(DATA, "sl_dump_meta.json")))
    assert meta["gate_pass"] and meta["files"]["sl_trades.parquet"] == sha256_file(p), "SL dump gate / hash"
    t = pd.read_parquet(p)
    v = t["variant"]
    top = lambda x: x.startswith("top30|")
    fam = recode(v, lambda x: "SL:top30|" + x.split("|")[1] if top(x) else "SL:fixed12|" + x.split("|")[0])
    grp = recode(v, lambda x: "SL:" + "|".join(x.split("|")[:5] if top(x) else x.split("|")[:3]))
    vid = recode(v, lambda x: "SL:" + x)
    startc = recode(v, lambda x: "2022-03-01" if top(x) else "2025-09-01" if x.split("|")[2] in ("5m", "15m") else "2022-01-01")
    log["SL"] = dict(file=p, sha256=meta["files"]["sl_trades.parquet"], dump_meta=os.path.join(DATA, "sl_dump_meta.json"),
                     gate_pass=meta["gate_pass"], gate_variants=len(meta["gate"]), snapshot_report_run_utc=meta["report_run_utc"],
                     dropped_open_at_dead_coin_end=meta["dropped_open_at_dead_coin_end"],
                     data_start={"fixed12 1h/4h/1d": "2022-01-01", "fixed12 5m/15m": "2025-09-01", "top30": "2022-03-01"})
    df = frame(len(t), variant_id=vid, source="SL", family=fam, group=grp, entry_ts=t.entry_ts.to_numpy(),
               exit_ts=t.exit_ts.to_numpy(), R=t.R.to_numpy(), side=t.side.to_numpy(np.int8),
               symbol=pd.Categorical(t.sym), forced=t.forced.to_numpy(),
               stop_ok=(t.d > 0).to_numpy() & np.isfinite(t.d.to_numpy()),
               exit_type=pd.Categorical(np.where(t.forced.to_numpy(), "se_mark", "")),
               stop_pct=(t.d / t.e).to_numpy())
    st = pd.DataFrame({"variant_id": np.asarray(vid.astype(str)), "data_start": np.asarray(startc.astype(str))})
    return df, st.drop_duplicates("variant_id")


def read_sw(log):
    p = os.path.join(RESEARCH, "swing17", "out", "trades.csv")
    cols = ["rule", "coin", "cls", "side", "w", "sim", "t_entry", "t_exit", "R", "exit_type", "forced", "uniA", "uniB", "S0",
            "D", "E", "X", "gross_R", "exit_day_s"]
    t = pd.read_csv(p, usecols=cols)
    t = t[t.sim == "main"].reset_index(drop=True)
    cells = pd.read_csv(os.path.join(RESEARCH, "swing17", "out", "cells.csv"), usecols=["cell"]).cell.unique()
    ent, ext = t.t_entry.to_numpy(np.int64) * 1000, t.t_exit.to_numpy(np.int64) * 1000
    # K8: the swing study's data runs to the 15 Oct close; every trade exiting after DE (real exits on 15 Oct and its
    # forced marks at the 15 Oct close) is re-marked at the 14 Oct close of its own 1d bars with the study's own mark rule
    # X = C x (1 - side x 2 x class slippage): R_DE = R + side x (X_DE - X) / D (fees and funding as recorded)
    late = ext >= DE_END_MS
    de_day = DE_END_MS // DAY - 1
    c14 = {}
    for c in t.coin[late].unique():
        b = pd.read_csv(os.path.join(RESEARCH, "swing17", "data", "bars", f"{c}.csv"), usecols=["day", "close"])
        c14[c] = float(b.close[b.day == de_day].iloc[0])
    slip = np.where(t.coin.isin(["BTC", "ETH"]), 0.0002, t.cls.map({"LARGE": 0.0004, "MID": 0.0006, "LOW": 0.0010}))
    x_de = t.coin.map(c14).to_numpy(float) * (1 - t.side.to_numpy() * 2 * slip)
    lin = np.abs(t.side * (t.X - t.E) / t.D - t.gross_R).to_numpy()
    assert (lin[late] < 1e-9).all(), "SW: a late trade with partial legs"
    R_sw = np.where(late, t.R.to_numpy() + t.side.to_numpy() * (x_de - t.X.to_numpy()) / t.D.to_numpy(), t.R.to_numpy())
    end_forced = pd.Series(late, index=t.index)
    other_forced = t.forced.astype(bool) & ~end_forced           # K7: closes at a dead coin's last bar are real exits
    ext = np.where(late, DE_END_MS - 1, ext)
    t["R"] = R_sw
    parts = []
    for uni in ("A", "B"):
        m = t[f"uni{uni}"].astype(bool).to_numpy()
        for sl in ("ALL", "cls"):
            slc = np.full(m.sum(), "ALL") if sl == "ALL" else t.cls.to_numpy()[m]
            sub = t[m]
            vid = (f"SW:{uni}|" + pd.Series(slc, index=sub.index).astype(str) + "|" + sub.rule.astype(str)).to_numpy()
            rp = sub.rule.str.split("|")
            grp = (f"SW:{uni}|" + pd.Series(slc, index=sub.index) + "|" + rp.str[0] + "|" + rp.str[1] + "|" + rp.str[3]).to_numpy()
            parts.append(frame(len(sub), variant_id=vid, source="SW", family=("SW:" + rp.str[0]).to_numpy(), group=grp,
                               entry_ts=ent[m], exit_ts=ext[m], R=sub.R.to_numpy(), w=sub.w.to_numpy(),
                               side=sub.side.to_numpy(np.int8), symbol=sub.coin.astype(str).to_numpy(),
                               forced=end_forced.to_numpy()[m],
                               stop_ok=(sub.S0.notna() & (sub.D > 0)).to_numpy(),
                               exit_type=np.where(end_forced.to_numpy()[m], "se_mark",
                                                  np.where(other_forced.to_numpy()[m], "delist_close", sub.exit_type.astype(str))),
                               stop_pct=(sub.D / sub.E).to_numpy()))
    df = concat_frames(parts)
    have = set(str(x)[3:] for x in df.variant_id.cat.categories)
    log["SW"] = dict(file=p, sha256=sha256_file(p), main_trades=int(len(t)), cells_in_cells_csv=int(len(cells)),
                     cells_with_trades=len(have), cells_without_trades=sorted(set(cells) - have)[:50],
                     unknown_cells=sorted(have - set(cells))[:20], forced_at_se=int(end_forced.sum()),
                     remarked_at_de_close=dict(real_exits_on_15oct=int((late & ~t.forced.astype(bool).to_numpy()).sum()),
                                               forced_marks_15oct=int((late & t.forced.astype(bool).to_numpy()).sum()),
                                               day=utc(de_day * DAY)[:10]),
                     forced_delist_kept_as_exits=int(other_forced.sum()), data_start="2022-01-01")
    assert not (have - set(cells)), "SW variant ids differ from cells.csv"
    return df, pd.DataFrame({"variant_id": [str(x) for x in df.variant_id.cat.categories], "data_start": "2022-01-01"})


def read_b2(log):
    p = os.path.join(RESEARCH, "batch2", "out", "trades.csv")
    cols = ["cell", "setup", "counted", "symbol", "side", "t_entry", "t_exit", "R", "w", "exit_type", "forced", "executable",
            "S0", "D", "E"]
    t = pd.read_csv(p, usecols=cols, dtype={"forced": "string"}, low_memory=False)
    forced = (t.forced == "data_end").fillna(False).to_numpy(bool)
    ext = t.t_exit.to_numpy(np.int64) * 1000
    assert (ext < DE_END_MS).all(), "B2: an exit after DE"
    tok = t.cell.astype(str).str.split("|")
    grp = ("B2:" + tok.apply(lambda x: group_of(x))).to_numpy()
    df = frame(len(t), variant_id=("B2:" + t.cell.astype(str)).to_numpy(), source="B2",
               family=("B2:" + t.setup.astype(str)).to_numpy(), group=grp, entry_ts=t.t_entry.to_numpy(np.int64) * 1000,
               exit_ts=ext, R=t.R.to_numpy(), w=t.w.to_numpy(), side=t.side.to_numpy(np.int8),
               symbol=t.symbol.astype(str).to_numpy(), forced=forced, stop_ok=(t.S0.notna() & (t.D > 0)).to_numpy(),
               exit_type=np.where(forced, "se_mark", np.where(t.forced.notna(), t.forced.fillna("").astype(str) + "_close",
                                                                 t.exit_type.astype(str))),
               stop_pct=(t.D / t.E).to_numpy(), executable=t.executable.astype(float).to_numpy())
    mp = os.path.join(RESEARCH, "batch2", "out", "mtm_daily.csv")
    m = pd.read_csv(mp, usecols=["cell", "window", "day", "M"])
    m = m[m.window == "main"]
    mtm = pd.DataFrame({"variant_id": "B2:" + m.cell.astype(str), "day": (pd.to_datetime(m.day).values.astype("datetime64[D]")
                                                                           .astype(np.int64)), "M": m.M.to_numpy()})
    log["B2"] = dict(file=p, sha256=sha256_file(p), mtm_file=mp, mtm_sha256=sha256_file(mp), rows=int(len(t)),
                     cells=int(t.cell.nunique()), counted_cells=int(t[t.counted.astype(bool)].cell.nunique()),
                     forced_at_se=int(forced.sum()), forced_other_kept_as_exits=t.forced[~forced].value_counts().to_dict(),
                     mtm_rows=int(len(mtm)), mtm_cells=int(mtm.variant_id.nunique()), data_start="2022-01-01")
    return df, pd.DataFrame({"variant_id": [str(x) for x in df.variant_id.cat.categories], "data_start": "2022-01-01"}), mtm


def read_sat(log):
    parts, starts, info = [], [], {}
    for name in SAT_SPEC:
        mp = os.path.join(SAT, name, "sat_meta.json")
        meta = json.load(open(mp)) if os.path.exists(mp) else {}
        tp = os.path.join(SAT, name, "trades_de.parquet")
        ok = bool(meta.get("reproduced")) and "de" in meta and os.path.exists(tp) and meta["de"]["sha256"] == sha256_file(tp)
        info[name] = dict(reproduced=bool(meta.get("reproduced")), reproduced_at_X=meta.get("reproduced_at_X"),
                          attempts=[{k: a[k] for k in ("X", "variants", "mismatches", "hist_mismatches", "sim_copy_mismatch")}
                                    for a in meta.get("repro_attempts", [])],
                          universe_equal_10oct_file=meta.get("universe_equal_10oct_file"),
                          included=ok, why_out=None if ok else "not reproduced or no DE re-run",
                          extend=meta.get("extend"), de=meta.get("de"))
        if not ok:
            continue
        t = pd.read_parquet(tp)
        vc = pd.Categorical(t.variant.astype(str))
        k = 1 if name in ("sl-seasonality", "sl2-maker") else 0
        vid = recode(vc, lambda x: f"SAT:{name}:" + x)
        start = recode(vc, lambda x: "2025-09-01" if (name == "sl-btc-lead" and "|15m|" in x) else SAT_START[name])
        df = frame(len(t), variant_id=vid, source="SAT", family=recode(vc, lambda x: f"SAT:{name}|" + x.split("|")[k]),
                   group=recode(vc, lambda x: f"SAT:{name}:" + group_of(x.split("|"))), entry_ts=t.entry_ts.to_numpy(np.int64),
                   exit_ts=t.exit_ts.to_numpy(np.int64), R=t.R.to_numpy(), side=t.side.to_numpy(np.int8),
                   symbol=pd.Categorical(t.sym.astype(str)), stop_ok=(t.stop_val > 0).to_numpy(), stop_pct=t.stop_pct.to_numpy())
        parts.append(df)
        starts.append(pd.DataFrame({"variant_id": np.asarray(vid.astype(str)),
                                    "data_start": np.asarray(start.astype(str))}).drop_duplicates("variant_id"))
        info[name].update(file=tp, sha256=meta["de"]["sha256"], rows=int(len(t)), variants=int(len(vc.categories)),
                          data_start=SAT_START[name] + (" (15m variants 2025-09-01)" if name == "sl-btc-lead" else ""))
    log["SAT"] = info
    return concat_frames(parts), pd.concat(starts, ignore_index=True)


def read_frr(log):
    p = os.path.join(DATA, "frr", "trades_grid.pkl")
    pan = json.load(open(os.path.join(DATA, "frr", "panel.json")))
    g = pd.read_pickle(p)
    origin, H1 = int(g["origin_ms"]), 3_600_000
    assert origin == pan["origin_ms"]
    rows = []
    for name, trs in g["trades"].items():
        for x in trs:
            end = x["why"] == "end"
            rows.append((name, x["sym"], x["dir"], origin + x["t_in"] * H1,
                         origin + x["t_out"] * H1 - 1 if end else origin + x["t_out"] * H1 + H1 - 1, x["R"], end, x["why"],
                         x["risk"] / x["notional"] if x["notional"] else np.nan, x["risk"] > 0))
    t = pd.DataFrame(rows, columns=["name", "sym", "dir", "ent", "ext", "R", "end", "why", "stop_pct", "stop_ok"])
    tok = t.name.str.split("_")
    df = frame(len(t), variant_id=("FRR:" + t.name).to_numpy(), source="FRR", family=("FRR:" + tok.str[0]).to_numpy(),
               group=("FRR:" + tok.apply(lambda x: group_of(x, "_"))).to_numpy(), entry_ts=t.ent.to_numpy(np.int64),
               exit_ts=t.ext.to_numpy(np.int64), R=t.R.to_numpy(), side=t.dir.to_numpy(np.int8), symbol=t.sym.to_numpy(),
               forced=t.end.to_numpy(), stop_ok=t.stop_ok.to_numpy(), exit_type=np.where(t.end, "se_mark", t.why),
               stop_pct=t.stop_pct.to_numpy())
    log["FRR"] = dict(file=p, sha256=sha256_file(p), panel=pan, rows=int(len(t)), variants=int(t.name.nunique()),
                      forced_at_panel_end=int(t.end.sum()), data_start="2020-01-01", se=SE_DAY["FRR"])
    return df, pd.DataFrame({"variant_id": [str(x) for x in df.variant_id.cat.categories], "data_start": "2020-01-01"})


def read_r7d(log):
    d0 = os.path.join(RESEARCH, "r7", "delist")
    a = pd.read_csv(os.path.join(d0, "trades_all.csv"))
    f = pd.read_csv(os.path.join(d0, "trades_funded.csv"), usecols=["spec", "perp", "entry_ms", "R_net"])
    k = ["spec", "perp", "entry_ms"]
    assert not a.duplicated(k).any() and not f.duplicated(k).any()
    t = a.merge(f, on=k, how="left")
    real = t.R_net.notna().to_numpy()
    R = np.where(real, t.R_net, t.R_study)
    ev = pd.read_csv(os.path.join(d0, "events.csv"), usecols=["ann_ms"])
    start = utc(ev.ann_ms.min())[:10]
    tok = t.spec.astype(str).str.split("|")
    df = frame(len(t), variant_id=("R7D:" + t.spec.astype(str)).to_numpy(), source="R7D",
               family=("R7D:" + tok.str[0] + "|" + tok.str[1]).to_numpy(), group=("R7D:" + tok.apply(group_of)).to_numpy(),
               entry_ts=t.entry_ms.to_numpy(np.int64), exit_ts=t.exit_ms.to_numpy(np.int64), R=R, side=-1,
               symbol=t.perp.astype(str).to_numpy(), stop_ok=(np.isfinite(t.stop_px) & (t.stop_px != t.entry_px)).to_numpy(),
               exit_type=np.where(real, t.exit_type.astype(str), t.exit_type.astype(str) + "|flat_funding"),
               stop_pct=t.stop_frac.to_numpy())
    log["R7D"] = dict(files={x: sha256_file(os.path.join(d0, x)) for x in ("trades_all.csv", "trades_funded.csv", "events.csv")},
                      rows=int(len(t)), variants=int(t.spec.nunique()), r_net_rows=int(real.sum()),
                      r_study_flat_funding_rows=int((~real).sum()), data_start=start, se=SE_DAY["R7D"])
    return df, pd.DataFrame({"variant_id": [str(x) for x in df.variant_id.cat.categories], "data_start": start})


def tb_ms(x):
    x = np.asarray(x, np.float64)
    med = np.nanmedian(x)
    return (x * (1000 if med < 1e11 else 1)).astype(np.int64)


def read_tb(log):
    base = os.path.join(RESEARCH, "tb-v2")
    info, parts = dict(engine_checks={}, pairs={}), []
    same = lambda a, b: sha256_file(os.path.join(base, a)) == sha256_file(os.path.join(base, b))
    eng = {"h1 common.py == normal/common.py": same("normal-holdout/h1/common.py", "normal/common.py"),
           "h1 common.py == normal-n1/common.py": same("normal-holdout/h1/common.py", "normal-n1/common.py"),
           "h1 tb.py == normal-n1/tb.py": same("normal-holdout/h1/tb.py", "normal-n1/tb.py"),
           "h2 common.py == normal-n2/common.py": same("normal-holdout/h2/common.py", "normal-n2/common.py"),
           "h2 tb.py == normal-n2/tb.py": same("normal-holdout/h2/tb.py", "normal-n2/tb.py")}
    a = open(os.path.join(base, "normal-holdout/h2/n2.py"), encoding="utf-8").read().splitlines()
    b = open(os.path.join(base, "normal-n2/n2.py"), encoding="utf-8").read().splitlines()
    diff = [(x, y) for x, y in zip(a, b) if x != y]
    eng["h2 n2.py == normal-n2/n2.py except P = cm.HOLDOUT"] = (len(a) == len(b) and len(diff) == 1
                                                                and diff[0][0].startswith("P = cm.HOLDOUT")
                                                                and diff[0][1].startswith("P = cm.TRAIN"))
    nt = open(os.path.join(base, "normal/tb.py"), encoding="utf-8").read()
    n1t = open(os.path.join(base, "normal-n1/tb.py"), encoding="utf-8").read()
    fee = lambda s: re.search(r"^FEE, SLIP, FUND_DAY = .*$", s, re.M).group(0)
    eng["normal/tb.py and normal-n1/tb.py same FEE, SLIP, FUND_DAY"] = fee(nt) == fee(n1t)
    rdef = lambda f: bool(re.search(r"R=pm / 0\.2", open(os.path.join(base, f), encoding="utf-8").read()))
    eng["normal/common.py R = pm / 0.2"] = rdef("normal/common.py")
    eng["n2.py R = pm / rden (0.2 or lev x sdp)"] = "R=pm / rden" in open(os.path.join(base, "normal-n2/n2.py")).read()
    sh = open(os.path.join(base, "special-holdout/run_all.sh")).read()
    eng["special-holdout ft*/ft*_train by the same ho_live5.py"] = all(f"ho_live5.py {x}" in sh for x in
                                                                     ("ft1", "ft2", "ft1_train", "ft2_train"))
    info["engine_checks"] = eng
    engine_ok = all(eng.values())

    def normal_file(p, vid, period):
        d = pd.read_csv(p)
        if "et" in d:
            ent, ext = d.et.to_numpy(np.int64), d.xt.to_numpy(np.int64)
            chk = int(np.abs(pd.to_datetime(d.entry).values.astype("datetime64[ms]").astype(np.int64) - ent).max())
        else:
            ent = pd.to_datetime(d.entry).values.astype("datetime64[ms]").astype(np.int64)
            ext = pd.to_datetime(d.exit).values.astype("datetime64[ms]").astype(np.int64)
            chk = None
        end = (d.exit_type == "end_of_data").to_numpy()
        sdp = d.sdp.to_numpy(float) if "sdp" in d else np.zeros(len(d))
        sp = np.where(sdp > 0, sdp / 100, 0.2 / d.lev.to_numpy(float))
        return frame(len(d), variant_id=f"TB:normal|{vid}", source="TB", family="TB:normal", group=f"TB:normal|{vid}",
                     entry_ts=ent, exit_ts=ext, R=d.R.to_numpy(), side=d.d.to_numpy(np.int8), symbol=d.sym.astype(str).to_numpy(),
                     forced=end, stop_ok=(d.lev > 0).to_numpy(),
                     exit_type=np.where(end, "seam_mark" if period == "TRAIN" else "se_mark", d.exit_type.astype(str)),
                     stop_pct=sp), chk

    def special_file(p, vid):
        d = pd.read_csv(p)
        return frame(len(d), variant_id=f"TB:special|{vid}", source="TB", family="TB:special", group=f"TB:special|{vid}",
                     entry_ts=tb_ms(d.entry_t), exit_ts=tb_ms(d.exit_t), R=d.R.to_numpy(), side=d.side.to_numpy(np.int8),
                     symbol=d.sym.astype(str).to_numpy(), stop_ok=(d.risk > 0).to_numpy(), exit_type=d.type.astype(str).to_numpy(),
                     stop_pct=d.risk.to_numpy())

    def pair_ok(tr, ho):
        dup_in = int(tr.duplicated(["symbol", "entry_ts", "side"]).sum() + ho.duplicated(["symbol", "entry_ts", "side"]).sum())
        both = pd.concat([tr, ho])
        dup_x = int(both.duplicated(["symbol", "entry_ts", "side"]).sum()) - dup_in
        seam = (ho.entry_ts.min() - tr.entry_ts.max()) / DAY
        overlap = bool(ho.entry_ts.min() <= tr.entry_ts.max())
        return dict(dup_within=dup_in, dup_across=dup_x, seam_gap_days=round(float(seam), 2), overlap=overlap,
                    train_rows=int(len(tr)), holdout_rows=int(len(ho)),
                    train_range=[utc(tr.entry_ts.min()), utc(tr.entry_ts.max())],
                    holdout_range=[utc(ho.entry_ts.min()), utc(ho.entry_ts.max())])

    for vid in TB_NORMAL:
        hp = os.path.join(base, "normal-holdout", "out", f"trades_{vid}_HOLDOUT.csv")
        cands = [os.path.join(base, "normal-n1", "out", f"trades_{vid}.csv"), os.path.join(base, "normal-n2", "out", f"trades_{vid}.csv"),
                 os.path.join(base, "normal", "out", f"trades_{vid}_TRAIN.csv")]
        tp = next((c for c in cands if os.path.exists(c)), None)
        rec = dict(train=tp, holdout=hp)
        if tp is None or not os.path.exists(hp):
            rec.update(kept=False, why="no exact TRAIN/HOLDOUT pair")
            info["pairs"][f"normal|{vid}"] = rec
            continue
        tr, c1 = normal_file(tp, vid, "TRAIN")
        ho, c2 = normal_file(hp, vid, "HOLDOUT")
        chk = pair_ok(tr, ho)
        rec.update(chk, et_vs_entry_string_max_ms=[c1, c2], train_sha256=sha256_file(tp), holdout_sha256=sha256_file(hp))
        ok = engine_ok and chk["dup_within"] == 0 and chk["dup_across"] == 0 and chk["seam_gap_days"] <= 30 and not chk["overlap"]
        rec.update(kept=ok, why=None if ok else "engine / duplicate / seam check failed")
        info["pairs"][f"normal|{vid}"] = rec
        if ok:
            parts += [tr, ho]
    for vid in TB_SPECIAL:
        tp = os.path.join(base, "special-holdout", "out", f"{vid}_train_trades.csv")
        hp = os.path.join(base, "special-holdout", "out", f"{vid}_trades.csv")
        rec = dict(train=tp, holdout=hp)
        if not (os.path.exists(tp) and os.path.exists(hp)):
            rec.update(kept=False, why="no exact TRAIN/HOLDOUT pair")
            info["pairs"][f"special|{vid}"] = rec
            continue
        tr, ho = special_file(tp, vid), special_file(hp, vid)
        chk = pair_ok(tr, ho)
        rec.update(chk, train_sha256=sha256_file(tp), holdout_sha256=sha256_file(hp))
        ok = engine_ok and chk["dup_within"] == 0 and chk["dup_across"] == 0 and chk["seam_gap_days"] <= 30 and not chk["overlap"]
        rec.update(kept=ok, why=None if ok else "engine / duplicate / seam check failed")
        info["pairs"][f"special|{vid}"] = rec
        if ok:
            parts += [tr, ho]
    sp = os.path.join(RESEARCH, "tb-special", "trades_resolved.csv")
    sb = special_file(sp, "base")
    raw = pd.read_csv(sp, usecols=["entry_t"]).entry_t
    info["special_base"] = dict(file=sp, sha256=sha256_file(sp), rows=int(len(sb)), entry_t_median_raw=float(raw.median()),
                                entry_t_unit="ms" if raw.median() > 1e11 else "s",
                                share_on_1h_bar_times=round(float((sb.entry_ts % 3_600_000 == 0).mean()), 4),
                                dup=int(sb.duplicated(["symbol", "entry_ts", "side"]).sum()),
                                range=[utc(sb.entry_ts.min()), utc(sb.entry_ts.max())])
    parts.append(sb)
    info.update(data_start="2022-01-01", se=SE_DAY["TB"])
    log["TB"] = info
    df = concat_frames(parts)
    return df, pd.DataFrame({"variant_id": [str(x) for x in df.variant_id.cat.categories], "data_start": "2022-01-01"})


def read_htf(log):
    p = os.path.join(RESEARCH, "rs1m", "verify", "audit-htf", "trades_all.npz")
    z = np.load(p)
    A, cols, vids = z["A"], list(z["cols"]), list(z["vids"])
    src = open(os.path.join(RESEARCH, "rs1m", "verify", "audit-htf", "rs_retest_lab.py"), encoding="utf-8").read()
    syms = json.loads(re.search(r"^SYMS = (\[.*?\])", src, re.M).group(1))
    c = {k: A[:, cols.index(k)] for k in cols}
    vid = np.array(vids)[c["vi"].astype(int)]
    tok = pd.Series(vid).str.split("|")
    df = frame(len(A), variant_id=np.char.add("HTF:", vid.astype(str)), source="HTF",
               family=("HTF:" + tok.str[0]).to_numpy(), group=("HTF:" + tok.apply(group_of)).to_numpy(),
               entry_ts=c["fill"].astype(np.int64), exit_ts=c["exit"].astype(np.int64), R=c["R"],
               side=c["dir"].astype(np.int8), symbol=np.array(syms)[c["sym"].astype(int)], stop_ok=c["stop_pct"] > 0,
               exit_type=c["xt"].astype(int).astype(str), stop_pct=c["stop_pct"] / (100 if np.nanmedian(c["stop_pct"]) > 0.05 else 1))
    log["HTF"] = dict(file=p, sha256=sha256_file(p), rows=int(len(A)), variants=len(set(vid)), symbols=syms,
                      data_start="2024-10-01", se=SE_DAY["HTF"])
    return df, pd.DataFrame({"variant_id": [str(x) for x in df.variant_id.cat.categories], "data_start": "2024-10-01"})


def read_unl(log):
    p = os.path.join(RESEARCH, "r7", "unlocks", "trades_all.csv")
    t = pd.read_csv(p)
    tok = t.variant.astype(str).str.split("|")
    df = frame(len(t), variant_id=("UNL:" + t.variant.astype(str)).to_numpy(), source="UNL",
               family=("UNL:" + tok.str[0] + "|" + tok.str[1]).to_numpy(), group=("UNL:" + tok.apply(group_of)).to_numpy(),
               entry_ts=t.entry_ms.to_numpy(np.int64), exit_ts=t.exit_ms.to_numpy(np.int64), R=t.R_study.to_numpy(), side=-1,
               symbol=t.perp.astype(str).to_numpy(), stop_ok=np.isfinite(t.stop_px).to_numpy(), exit_type=t.exit_type.astype(str),
               stop_pct=t.stop_frac.to_numpy())
    log["UNL"] = dict(file=p, sha256=sha256_file(p), rows=int(len(t)), variants=int(t.variant.nunique()), report_only=True,
                      data_start="2022-01-01", se=SE_DAY["UNL"])
    return df, pd.DataFrame({"variant_id": [str(x) for x in df.variant_id.cat.categories], "data_start": "2022-01-01"})


def read_bk(log):
    p = os.path.join(RESEARCH, "regimes", "series.pkl")
    s = pd.read_pickle(p)
    w = s[(s.kind == "week") & ~s.strategy.astype(str).str.endswith("stop=none")]
    bk = pd.DataFrame({"variant_id": ("BK:" + w.family.astype(str) + "|" + w.strategy.astype(str)).to_numpy(),
                       "family": ("BK:" + w.family.astype(str)).to_numpy(), "entry_ts": w.t_entry.to_numpy(np.int64),
                       "exit_ts": w.t_exit.to_numpy(np.int64), "ret_pct": w.ret.to_numpy() * 100})
    log["BK"] = dict(file=p, sha256=sha256_file(p), rows=int(len(bk)), variants=int(bk.variant_id.nunique()), report_only=True,
                     unit="pct_week", by_family=bk.groupby("family").variant_id.nunique().to_dict(),
                     exit_range=[utc(bk.exit_ts.min()), utc(bk.exit_ts.max())])
    return bk


def cmd_load(a):
    t0 = time.time()
    log, frames, starts, removed = {}, [], [], {}
    for code, fn in (("SL", read_sl), ("SW", read_sw), ("B2", read_b2), ("SAT", read_sat), ("FRR", read_frr),
                     ("R7D", read_r7d), ("TB", read_tb), ("HTF", read_htf), ("UNL", read_unl)):
        out = fn(log)
        if code == "B2":
            df, st, mtm_b2 = out
        else:
            df, st = out
        frames.append(df)
        starts.append(st)
        print(code, "rows", len(df), "variants", df.variant_id.nunique(), f"{time.time() - t0:.0f}s", flush=True)
    tr = concat_frames(frames)
    del frames
    starts = pd.concat(starts, ignore_index=True).drop_duplicates("variant_id")
    bad = tr.groupby("variant_id", observed=True).stop_ok.all()
    bad = [str(x) for x in bad[~bad].index]
    stop_check = {str(k): dict(rows=int(len(g)), rows_without_stop=int((~g.stop_ok).sum()))
                  for k, g in tr[["source", "stop_ok"]].groupby("source", observed=True)}
    for v in bad:
        removed[v] = "a row without a stop"
    late = tr.exit_ts >= DE_END_MS
    if late.any():                                            # section 2: no trade with exit after DE (forced marks are <= DE)
        removed["_rows_exit_after_DE"] = int(late.sum())
    tr = tr[~tr.variant_id.isin(bad) & ~late].reset_index(drop=True)
    for c in STR_COLS:
        tr[c] = tr[c].cat.remove_unused_categories()
    tr = tr.sort_values(["variant_id", "entry_ts", "exit_ts", "symbol"], kind="stable").reset_index(drop=True)
    vmeta = tr.groupby("variant_id", observed=True).agg(source=("source", "first"), family=("family", "first"),
                                                        group=("group", "first")).reset_index()
    vmeta["variant_id"] = vmeta.variant_id.astype(str)
    vmeta = vmeta.merge(starts.assign(variant_id=starts.variant_id.astype(str)), on="variant_id", how="left")
    assert vmeta.data_start.notna().all()
    vmeta["se"] = vmeta.source.astype(str).map(SE_DAY)
    vmeta["report_only"] = vmeta.source.astype(str).isin(REPORT_ONLY)
    sl_m = pd.read_parquet(os.path.join(DATA, "sl_mtm.parquet"))
    mtm = pd.concat([pd.DataFrame({"variant_id": np.asarray(recode(sl_m.variant, lambda x: "SL:" + x).astype(str)),
                                   "day": sl_m.day.to_numpy(np.int64), "M": sl_m.M.to_numpy()}), mtm_b2], ignore_index=True)
    mtm = mtm[mtm.variant_id.isin(set(vmeta.variant_id))].sort_values(["variant_id", "day"]).reset_index(drop=True)
    mtm["variant_id"] = mtm.variant_id.astype("category")
    bk = read_bk(log)
    os.makedirs(DATA, exist_ok=True)
    paths = {k: os.path.join(DATA, f) for k, f in (("trades", "trades.parquet"), ("mtm", "mtm.parquet"),
                                                     ("books", "books.parquet"), ("variants", "variants.parquet"))}
    tr.to_parquet(paths["trades"], index=False)
    mtm.to_parquet(paths["mtm"], index=False)
    bk.to_parquet(paths["books"], index=False)
    vmeta.to_parquet(paths["variants"], index=False)
    per = {}
    for s, g in tr.groupby("source", observed=True):
        vm = vmeta[vmeta.source == s]
        per[str(s)] = dict(variants=int(g.variant_id.nunique()), rows=int(len(g)), forced_rows=int(g.forced.sum()),
                           entry_range=[utc(g.entry_ts.min()), utc(g.entry_ts.max())],
                           exit_range=[utc(g.exit_ts.min()), utc(g.exit_ts.max())], se=SE_DAY[str(s)],
                           data_start=sorted(vm.data_start.unique().tolist()), report_only=str(s) in REPORT_ONLY,
                           removed_variants=sorted(v for v in bad if v.startswith(str(s) + ":")))
    man = dict(study="recent-regime test (prereg docs/research/2026-10-18_recent_regime_prereg.md)",
               made_utc=time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), de=DE, de_end_ms=DE_END_MS,
               code_sha256=sha256_file(os.path.abspath(__file__)),
               files={k: dict(path=os.path.relpath(p, REC), sha256=sha256_file(p)) for k, p in paths.items()},
               rows=int(len(tr)), variants=int(vmeta.variant_id.nunique()),
               gating_variants=int((~vmeta.report_only).sum()), report_only_variants=int(vmeta.report_only.sum()),
               mtm_rows=int(len(mtm)), mtm_variants=int(mtm.variant_id.nunique()), books=log.pop("BK"),
               per_source=per, removed=removed, stop_check=stop_check, sources=log,
               states_csv=dict(path=os.path.join(RESEARCH, "swing17", "out", "states.csv"),
                               sha256=sha256_file(os.path.join(RESEARCH, "swing17", "out", "states.csv"))))
    jdump(man, os.path.join(DATA, "manifest.json"))
    print(json.dumps({s: {k: v[k] for k in ("variants", "rows", "forced_rows", "entry_range", "exit_range", "se", "data_start")}
                      for s, v in per.items()}, indent=1), flush=True)
    print("removed:", json.dumps(removed)[:2000])
    print("books:", json.dumps({k: man["books"][k] for k in ("rows", "variants", "by_family", "exit_range")}))
    print("manifest sha256", sha256_file(os.path.join(DATA, "manifest.json")), "files",
          {k: v["sha256"][:12] for k, v in man["files"].items()}, f"{time.time() - t0:.0f}s", flush=True)


# =====================================================================================================================
# 3-6 run: Part A, Part B, survivors, success criterion
# =====================================================================================================================
NMIN = {3: 15, 6: 25, 12: 40}
WINDOWS = (3, 6, 12)
RULES = ("P", "T")
DSTAR = "2026-08-14"
D_FIRST = {3: "2022-04-14", 6: "2022-07-14", 12: "2023-01-14"}
ERA_E = "2025-10-10"
ERA_E_DATES_FROM = "2025-10-14"
COMMON_FROM = "2023-01-14"
FWD_MONTHS = 2
N_DRAWS = 1000
SEED_RULE, SEED_LUCK = 20261018, 20261118
MIN_ELIG = 20
DAY0_S = "2022-01-01"
ACCOUNT_USDT, RISK_FRAC = 175.0, 0.01
STATES_SHA256 = "ba0ab44eabc0301dd716400287bd71f79281138e3c3710330ef2073067c6d34e"   # the swing study's frozen states.csv
NULL_REPS = 200                                         # K20 (exploratory): sign-flip replicas per unit
SEED_NULL = {"day": 20261019, "group": 20261020}
SEED_PERS = 700                                         # K20 (b): persistent random rule seed offset


def dnum(s):
    return int(np.datetime64(s, "D").astype(np.int64))


def dstr(d):
    return str(np.datetime64(int(d), "D"))


def add_months(d, n):
    """The same day of the month n months away (clamped to the month's last day), as a day number."""
    return dnum((pd.Timestamp(dstr(d)) + pd.DateOffset(months=n)).strftime("%Y-%m-%d"))


def decision_dates(W):
    out, d = [], dnum(D_FIRST[W])
    while d <= dnum(DSTAR):
        out.append(d)
        d = add_months(d, 1)
    return out


def tstat_rows(x):
    """Daily t of each row over every column (calendar days): mean / sd(ddof 1) x sqrt(days); 0 if sd = 0."""
    n = x.shape[1]
    if n < 2:
        return np.zeros(x.shape[0])
    m, sd = x.mean(1), x.std(1, ddof=1)
    return np.where(sd > 0, m / np.where(sd > 0, sd, 1.0) * np.sqrt(n), 0.0)


def k_top(n):
    return (n + 9) // 10                                    # ceil(10% x n) in integer arithmetic


class Panel:
    """Dense per-variant x per-day arrays built from the trade table (rows = variants sorted by variant_id)."""

    def __init__(self, tr, vm, mtm=None, day0=None, day1=None, R=None, keep_rows=False):
        day0 = dnum(DAY0_S) if day0 is None else day0
        day1 = (DE_END_MS // DAY - 1) if day1 is None else day1
        vm = vm.copy()
        vm["variant_id"] = vm.variant_id.astype(str)
        vm = vm.sort_values("variant_id").reset_index(drop=True)
        self.vm, self.day0, self.day1 = vm, day0, day1
        self.vids = vm.variant_id.to_numpy()
        self.nv, nd = len(vm), day1 - day0 + 1
        self.nd = nd
        pos = {v: i for i, v in enumerate(self.vids)}
        vc = pd.Categorical(tr.variant_id.astype(str) if not isinstance(tr.variant_id.dtype, pd.CategoricalDtype)
                            else tr.variant_id)
        cmap = np.array([pos.get(str(c), -1) for c in vc.categories], np.int64)
        vi = cmap[vc.codes]
        ed = tr.entry_ts.to_numpy(np.int64) // DAY - day0
        xd = tr.exit_ts.to_numpy(np.int64) // DAY - day0
        Rr = tr.R.to_numpy(float) if R is None else np.asarray(R, float)
        w = tr.w.to_numpy(float)
        forced = tr.forced.to_numpy(bool)
        seam = (tr.exit_type == "seam_mark").to_numpy(bool)
        semark = forced & (tr.exit_type == "se_mark").to_numpy(bool)
        wr = w * Rr
        size = self.nv * nd

        def mat(mask, day, weights=None):
            m = mask & (vi >= 0) & (day >= 0) & (day < nd)
            flat = vi[m] * nd + day[m]
            return np.bincount(flat, weights=None if weights is None else weights[m], minlength=size).reshape(self.nv, nd)

        real = ~forced
        self.XR, self.XW, self.XN = mat(real, xd, wr), mat(real, xd, w), mat(real, xd)
        self.XP = mat(real, xd, np.where(Rr > 0, wr, 0.0))
        self.XL = mat(real, xd, np.where(Rr < 0, -wr, 0.0))
        self.XWin = mat(real, xd, np.where(Rr > 0, w, 0.0))
        fwd = ~seam
        self.FR, self.FW, self.FN = mat(fwd, ed, wr), mat(fwd, ed, w), mat(fwd, ed)
        self.OPEN = mat(semark, xd, wr)
        self.M = np.zeros((self.nv, nd))
        self.has_mtm = np.zeros(self.nv, bool)
        if mtm is not None and len(mtm):
            mv = pd.Categorical(mtm.variant_id.astype(str))
            mm = np.array([pos.get(str(c), -1) for c in mv.categories], np.int64)[mv.codes]
            md = mtm.day.to_numpy(np.int64) - day0
            ok = (mm >= 0) & (md >= 0) & (md < nd)
            self.M = np.bincount(mm[ok] * nd + md[ok], weights=mtm.M.to_numpy(float)[ok], minlength=size).reshape(self.nv, nd)
            self.has_mtm[np.unique(mm[mm >= 0])] = True
        self.start = np.array([dnum(x) for x in vm.data_start.astype(str)])
        self.se = np.array([dnum(x) for x in vm.se.astype(str)])
        self.report_only = vm.report_only.to_numpy(bool)
        self.source = vm.source.astype(str).to_numpy()
        self.family = vm.family.astype(str).to_numpy()
        self.group = vm.group.astype(str).to_numpy()
        self.gating = ~self.report_only
        self.core = np.isin(self.source, CORE) & self.gating
        self._trl, self._fwd = {}, {}
        self._rows = None
        if keep_rows:                                       # K20: row arrays for the exploratory R-resampled views
            okx = real & (vi >= 0) & (xd >= 0) & (xd < nd)
            oke = fwd & (vi >= 0) & (ed >= 0) & (ed < nd)
            self._rows = dict(vi=vi, ed=ed + day0, w=w, R=Rr, real=real, fwd=fwd, ix=np.flatnonzero(okx),
                              fx=vi[okx] * nd + xd[okx], ie=np.flatnonzero(oke), fe=vi[oke] * nd + ed[oke])

    def with_R(self, R):
        """K20 (exploratory): a view whose R-dependent day sums (XR, FR) are rebuilt from new per-row R. Everything that
        does not depend on R (counts, weights, n_eff, eligibility, data starts, SE) is shared. Selection, forward results,
        part_a(lite=True) and survivors() run on it; XP / XL / XWin / OPEN / M are not rebuilt (None)."""
        assert self._rows is not None, "Panel(keep_rows=True) needed"
        r = self._rows
        wr = r["w"] * np.asarray(R, float)
        size = self.nv * self.nd
        c = copy.copy(self)
        c.XR = np.bincount(r["fx"], weights=wr[r["ix"]], minlength=size).reshape(self.nv, self.nd)
        c.FR = np.bincount(r["fe"], weights=wr[r["ie"]], minlength=size).reshape(self.nv, self.nd)
        c.XP = c.XL = c.XWin = c.OPEN = c.M = None
        c._trl, c._fwd = {}, {}
        return c

    def with_start(self, start):
        """K20 (c): a view with other data starts (coverage rule 4.2); trailing and forward caches do not depend on it."""
        c = copy.copy(self)
        c.start = np.asarray(start, np.int64)
        return c

    def rel(self, d):
        return d - self.day0

    def trailing(self, D, W):
        key = (D, W)
        if key not in self._trl:
            a, b = self.rel(add_months(D, -W) + 1), self.rel(D)
            x = self.XR[:, a:b + 1]
            self._trl[key] = dict(first=add_months(D, -W) + 1, n=self.XN[:, a:b + 1].sum(1), n_eff=self.XW[:, a:b + 1].sum(1),
                                  sum=x.sum(1), t=tstat_rows(x))
        return self._trl[key]

    def eligible(self, D, W, pool):
        tr = self.trailing(D, W)
        return pool & (self.start <= tr["first"]) & (tr["n_eff"] >= NMIN[W])

    def forward(self, D):
        """Fresh start (4.4): trades entered in (D, D + 2 months], cut at the source end; full R at their own exit."""
        if D not in self._fwd:
            lo = self.rel(D + 1)
            hi_nom = add_months(D, FWD_MONTHS)
            hi = np.minimum(hi_nom, self.se)
            m, s, n = np.zeros(self.nv), np.zeros(self.nv), np.zeros(self.nv)
            for h in np.unique(hi):
                rows = hi == h
                b = self.rel(h)
                if b < lo:
                    continue
                m[rows] = self.FW[rows, lo:b + 1].sum(1)
                s[rows] = self.FR[rows, lo:b + 1].sum(1)
                n[rows] = self.FN[rows, lo:b + 1].sum(1)
            f = np.where(n > 0, s / np.where(m > 0, m, 1.0), np.nan)
            self._fwd[D] = dict(f=f, s=s, m=m, n=n, cut=(hi < hi_nom))
        return self._fwd[D]


def select(rule, trl, elig):
    """P: trailing sum R > 0. T: top ceil(10%) by trailing daily t, ties by trailing sum R, then variant_id."""
    E = np.flatnonzero(elig)
    if rule == "P":
        return E[trl["sum"][E] > 0]
    order = np.lexsort((E, -trl["sum"][E], -trl["t"][E]))
    return np.sort(E[order[:k_top(len(E))]])


def mean_defined(f, idx, n):
    ok = idx[n[idx] > 0]
    return (float(np.mean(f[ok])) if len(ok) else np.nan), ok


def wf_combo(P, rule, W, pool, seed=None, n_draws=N_DRAWS, strat_seed=None, min_elig=MIN_ELIG, dates=None):
    """Part B for one rule-window combination on one pool (4.2-4.6). Returns per-date records + pooled statistics."""
    dates = decision_dates(W) if dates is None else dates
    recs, draws_in = [], []
    for D in dates:
        trl, fw = P.trailing(D, W), P.forward(D)
        elig = P.eligible(D, W, pool)
        E = np.flatnonzero(elig)
        r = dict(D=dstr(D), d=D, n_elig=int(len(E)), skipped=bool(len(E) < min_elig))
        if r["skipped"]:
            recs.append(r)
            continue
        sel = select(rule, trl, elig)
        S_D, ok = mean_defined(fw["f"], sel, fw["n"])
        SE_D, okE = mean_defined(fw["f"], E, fw["n"])
        allv = np.flatnonzero(pool)
        SA_D, okA = mean_defined(fw["f"], allv, fw["n"])
        r.update(k=int(len(sel)), k_fwd=int(len(ok)), S_D=S_D, SE_D=SE_D, SA_D=SA_D,
                 cut_sel=int(fw["cut"][sel].sum()), cut_elig=int(fw["cut"][E].sum()),          # K19
                 hit_n=int((fw["s"][ok] > 0).sum()), hitE_n=int((fw["s"][okE] > 0).sum()), nE_fwd=int(len(okE)),
                 pooled_s=float(fw["s"][ok].sum()), pooled_m=float(fw["m"][ok].sum()),
                 mean_s=float(np.mean(fw["s"][ok])) if len(ok) else np.nan, sel=sel, E=E,
                 fam_mix=pd.Series(P.family[sel]).value_counts().to_dict() if len(sel) else {})
        recs.append(r)
        if np.isfinite(S_D):
            draws_in.append((D, E, len(sel), fw["f"][E], fw["s"][E], fw["n"][E], P.family[E], P.family[sel]))
    used = [r for r in recs if not r["skipped"] and np.isfinite(r.get("S_D", np.nan))]
    out = dict(rule=rule, W=W, dates=len(recs), dates_used=len(used), skipped=[r["D"] for r in recs if r["skipped"]],
               no_fwd=[r["D"] for r in recs if not r["skipped"] and not np.isfinite(r.get("S_D", np.nan))])
    if not used:
        out.update(S=np.nan, S_E=np.nan, S_all=np.nan, q95=np.nan, median=np.nan, p=np.nan, S_Dstar=np.nan)
        return out, recs, None
    S = float(np.mean([r["S_D"] for r in used]))
    out.update(S=S, S_E=float(np.mean([r["SE_D"] for r in used])), S_all=float(np.mean([r["SA_D"] for r in used])),
               trade_pooled=float(sum(r["pooled_s"] for r in used) / max(1e-300, sum(r["pooled_m"] for r in used))),
               mean_fwd_sum=float(np.mean([r["mean_s"] for r in used])),
               hit=float(sum(r["hit_n"] for r in used) / max(1, sum(r["k_fwd"] for r in used))),
               hit_E=float(sum(r["hitE_n"] for r in used) / max(1, sum(r["nE_fwd"] for r in used))),
               k_mean=float(np.mean([r["k"] for r in used])))
    ds = [r for r in recs if r["D"] == DSTAR]
    out["S_Dstar"] = ds[0].get("S_D", np.nan) if ds and not ds[0]["skipped"] else np.nan
    dr = None
    if seed is not None and n_draws:
        dr = random_draws(draws_in, seed, n_draws)
        Sb = dr["S_b"]
        out.update(q95=float(np.nanpercentile(Sb, 95)), median=float(np.nanmedian(Sb)),
                   p=float((1 + np.sum(Sb >= S)) / (1 + n_draws)), draws=n_draws,
                   hit_rand_mean=float(np.nanmean(dr["hit_b"])), hit_rand_q95=float(np.nanpercentile(dr["hit_b"], 95)))
        sd = dr["S_b_dstar"]
        if np.isfinite(out["S_Dstar"]) and np.isfinite(sd).any():
            v = sd[np.isfinite(sd)]
            out.update(Dstar_pct_below=float(100 * np.mean(v < out["S_Dstar"])),
                       Dstar_p=float((1 + np.sum(v >= out["S_Dstar"])) / (1 + len(v))),
                       Dstar_rand_q95=float(np.percentile(v, 95)), Dstar_rand_median=float(np.median(v)))
    if strat_seed is not None and n_draws:
        st = random_draws(draws_in, strat_seed, n_draws, stratified=True)
        out.update(strat_q95=float(np.nanpercentile(st["S_b"], 95)), strat_median=float(np.nanmedian(st["S_b"])),
                   strat_p=float((1 + np.sum(st["S_b"] >= S)) / (1 + n_draws)))
    return out, recs, dr


def random_draws(draws_in, seed, n_draws, stratified=False):
    """4.6.3: n_draws draws; in each, at every date of S (chronological), k_D variants uniformly without replacement from
    E(D, W) (sorted by variant_id): rng.choice(len(E), k, replace=False). Stratified (diagnostic): the selection's family
    counts, families in sorted order, rng.choice(len(E_f), c_f, replace=False) within E(D, W) of family f."""
    rng = np.random.default_rng(seed)
    S_b, hit_b, dstar = np.full(n_draws, np.nan), np.full(n_draws, np.nan), np.full(n_draws, np.nan)
    di = [i for i, x in enumerate(draws_in) if x[0] == dnum(DSTAR)]
    prep = []
    for (D, E, k, f, s, n, famE, famS) in draws_in:
        if stratified:
            cnt = pd.Series(famS).value_counts()
            parts = [(np.flatnonzero(famE == fam), int(c)) for fam, c in sorted(cnt.items())]
            prep.append((parts, f, s, n))
        else:
            prep.append((len(E), k, f, s, n))
    for b in range(n_draws):
        vals, hn, hd = [], 0, 0
        for j, x in enumerate(prep):
            if stratified:
                parts, f, s, n = x
                pick = np.concatenate([idx[rng.choice(len(idx), c, replace=False)] for idx, c in parts])
            else:
                nE, k, f, s, n = x
                pick = rng.choice(nE, k, replace=False)
            ok = pick[n[pick] > 0]
            if len(ok):
                v = float(np.mean(f[ok]))
                vals.append(v)
                hn += int((s[ok] > 0).sum())
                hd += len(ok)
                if di and j == di[0]:
                    dstar[b] = v
        if vals:
            S_b[b] = float(np.mean(vals))
            hit_b[b] = hn / hd
    return dict(S_b=S_b, hit_b=hit_b, S_b_dstar=dstar)


def part_a(P, months=None, era=False, t_basis_mtm=True, lite=False):
    """Section 3 literal window ending at each variant's SE: realised (non-forced) trades by exit day. lite: n, n_eff,
    sum and mean only (the exploratory R-resampled views of K20)."""
    out = {k: np.full(P.nv, np.nan) for k in ("n", "n_eff", "sum", "mean", "pf", "win", "t", "open")}
    out["t_basis"] = np.array([""] * P.nv, dtype=object)
    out["first"] = np.zeros(P.nv, np.int64)
    for se in np.unique(P.se):
        rows = P.se == se
        first = dnum(ERA_E) if era else add_months(se, -months) + 1
        a, b = P.rel(first), P.rel(se)
        sl = slice(a, b + 1)
        n, ne, s = P.XN[rows, sl].sum(1), P.XW[rows, sl].sum(1), P.XR[rows, sl].sum(1)
        out["n"][rows], out["n_eff"][rows], out["sum"][rows] = n, ne, s
        out["mean"][rows] = np.where(ne > 0, s / np.where(ne > 0, ne, 1), np.nan)
        out["first"][rows] = first
        if lite:
            continue
        pos, neg, win = P.XP[rows, sl].sum(1), P.XL[rows, sl].sum(1), P.XWin[rows, sl].sum(1)
        out["pf"][rows] = np.where(n == 0, np.nan, np.where(neg > 0, pos / np.where(neg > 0, neg, 1), 99.0))
        out["win"][rows] = np.where(ne > 0, 100 * win / np.where(ne > 0, ne, 1), np.nan)
        tr = tstat_rows(P.XR[rows, sl])
        hm = P.has_mtm[rows] & t_basis_mtm
        tm = tstat_rows(P.M[rows, sl])
        out["t"][rows] = np.where(hm, tm, tr)
        out["t_basis"][rows] = np.where(hm, "mtm", "realised")
        out["open"][rows] = P.OPEN[rows, P.rel(se):].sum(1)
    return out


def after_se(P):
    """K17: realised (non-forced) exits after the variant's SE and by DE: (n, sum wR). Zero for SE = DE."""
    n, s = np.zeros(P.nv), np.zeros(P.nv)
    for se in np.unique(P.se):
        a = P.rel(se) + 1
        if a >= P.nd:
            continue
        rows = P.se == se
        n[rows], s[rows] = P.XN[rows, a:].sum(1), P.XR[rows, a:].sum(1)
    return n, s


def trailing_at_se(P, W):
    """K16: the trailing window of each variant ending at its own SE ((SE - W, SE]; = (DE - W, DE] when SE = DE)."""
    out = dict(first=np.zeros(P.nv, np.int64), n=np.zeros(P.nv), n_eff=np.zeros(P.nv), sum=np.zeros(P.nv),
               t=np.zeros(P.nv), end=P.se.copy())
    for se in np.unique(P.se):
        rows = P.se == se
        trl = P.trailing(int(se), W)
        out["first"][rows] = trl["first"]
        for k in ("n", "n_eff", "sum", "t"):
            out[k][rows] = trl[k][rows]
    return out


def survivors(P, W, pa, recs_P, dstar_rec, rng_seed=None, n_perm=N_DRAWS):
    """Section 5 for window W: recent winners, the out-of-sample pass, survivors and the luck check."""
    winner = P.gating & (pa["n_eff"] >= NMIN[W]) & (pa["sum"] > 0)
    used = [r for r in recs_P if not r["skipped"]]
    sel_cnt = np.zeros(P.nv, int)
    f_sum, f_cnt, se_sum, s_pos = np.zeros(P.nv), np.zeros(P.nv), np.zeros(P.nv), np.zeros(P.nv)
    for r in used:
        fw = P.forward(r["d"])
        sel = r["sel"]
        sel_cnt[sel] += 1
        ok = sel[fw["n"][sel] > 0]
        f_sum[ok] += fw["f"][ok]
        f_cnt[ok] += 1
        s_pos[ok] += (fw["s"][ok] > 0)
        if np.isfinite(r.get("SE_D", np.nan)):
            se_sum[ok] += r["SE_D"]
    fwd = P.forward(dnum(DSTAR))
    in_dstar = np.zeros(P.nv, bool)
    if dstar_rec is not None and not dstar_rec["skipped"]:
        in_dstar[dstar_rec["sel"]] = True
    c1 = in_dstar & (fwd["m"] >= 5) & (fwd["f"] > 0)
    mean_f = np.where(f_cnt > 0, f_sum / np.where(f_cnt > 0, f_cnt, 1), np.nan)
    mean_se = np.where(f_cnt > 0, se_sum / np.where(f_cnt > 0, f_cnt, 1), np.nan)
    c2 = (sel_cnt >= 6) & (mean_f > 0) & (mean_f > mean_se)
    surv = winner & c1 & c2
    out = dict(W=W, winners=int(winner.sum()), pass1=int((winner & c1).sum()), pass2=int((winner & c2).sum()),
               survivors=int(surv.sum()), surv_idx=np.flatnonzero(surv), sel_cnt=sel_cnt, mean_f=mean_f,
               mean_excess=mean_f - mean_se, share_pos=np.where(f_cnt > 0, s_pos / np.where(f_cnt > 0, f_cnt, 1), np.nan),
               winner=winner, c1=c1, c2=c2)
    if rng_seed is None:
        return out
    rng = np.random.default_rng(rng_seed)
    di = next((i for i, r in enumerate(used) if r["D"] == DSTAR), None)
    pre = []
    for r in used:
        fw = P.forward(r["d"])
        E = r["E"]
        pos_in_E = np.searchsorted(E, r["sel"])
        pre.append((E, r["sel"], pos_in_E, fw["f"][E], fw["s"][E], fw["m"][E], fw["n"][E], r.get("SE_D", np.nan)))
    null = np.zeros(n_perm, int)
    wsel = winner & (sel_cnt >= 6)
    for b in range(n_perm):
        fs, fc, ses = np.zeros(P.nv), np.zeros(P.nv), np.zeros(P.nv)
        c1p = np.zeros(P.nv, bool)
        for j, (E, sel, pe, f, s, m, n, SE_D) in enumerate(pre):
            perm = rng.permutation(len(E))
            fp, mp, np_ = f[perm][pe], m[perm][pe], n[perm][pe]
            ok = np_ > 0
            fs[sel[ok]] += fp[ok]
            fc[sel[ok]] += 1
            if np.isfinite(SE_D):
                ses[sel[ok]] += SE_D
            if j == di:
                c1p[sel] = (mp >= 5) & (np.where(ok, fp, -np.inf) > 0)
        mf = np.where(fc > 0, fs / np.where(fc > 0, fc, 1), np.nan)
        ms = np.where(fc > 0, ses / np.where(fc > 0, fc, 1), np.nan)
        null[b] = int((winner & c1p & wsel & (mf > 0) & (mf > ms)).sum())
    out.update(luck_null_mean=float(null.mean()), luck_null_q95=float(np.percentile(null, 95)),
               luck_p=float((1 + np.sum(null >= out["survivors"])) / (1 + n_perm)))
    return out


def states_frame():
    p = os.path.join(RESEARCH, "swing17", "out", "states.csv")
    sha = sha256_file(p)
    assert sha == STATES_SHA256, f"states.csv changed ({sha[:12]})"          # the full frozen hash (review F8)
    s = pd.read_csv(p)
    s["d"] = [dnum(x) for x in s.date]
    return s.set_index("d"), sha


def check_freeze():
    mp = os.path.join(DATA, "manifest.json")
    if FROZEN_MANIFEST_SHA256 is None:
        raise SystemExit("REFUSED: FROZEN_MANIFEST_SHA256 is not set (freeze first, section 0.3)")
    sha = sha256_file(mp)
    if sha != FROZEN_MANIFEST_SHA256:
        raise SystemExit(f"REFUSED: manifest.json sha256 {sha} != FROZEN_MANIFEST_SHA256")
    man = json.load(open(mp))
    for k, v in man["files"].items():
        if sha256_file(os.path.join(REC, v["path"])) != v["sha256"]:
            raise SystemExit(f"REFUSED: {v['path']} changed after the freeze")
    pre = [os.path.join(HERE, PREREG), os.path.join(HERE, "..", "docs", "research", PREREG)]
    pre = next((p for p in pre if os.path.exists(p)), None)
    if pre is None:
        raise SystemExit("REFUSED: the prereg file is missing (next to recent_lab.py or ../docs/research/)")
    txt = open(pre, encoding="utf-8").read()
    app = txt[txt.find("## Appendix A"):]
    if FROZEN_MANIFEST_SHA256 not in app:
        raise SystemExit("REFUSED: the prereg Appendix A does not hold the frozen manifest sha256")
    return man


def load_inputs():
    tr = pd.read_parquet(os.path.join(DATA, "trades.parquet"))
    vm = pd.read_parquet(os.path.join(DATA, "variants.parquet"))
    mtm = pd.read_parquet(os.path.join(DATA, "mtm.parquet"))
    bk = pd.read_parquet(os.path.join(DATA, "books.parquet"))
    return tr, vm, mtm, bk


def label_combo(o, rob):
    works = (o["S"] > o["S_E"]) and (o["S"] > o["S_all"]) and (o["S"] > o["q95"]) and (o["S_Dstar"] > 0)
    robust = works and o["p"] <= 0.05 / 6 and rob["nonoverlap_excess"] > 0 and rob["eraE_excess"] > 0
    return "robust" if robust else "weak" if works else "does not work", works


def subset_excess(recs, keep):
    u = [r for r in recs if not r["skipped"] and np.isfinite(r.get("S_D", np.nan)) and keep(r)]
    if not u:
        return np.nan, np.nan, np.nan, 0
    S, SE = float(np.mean([r["S_D"] for r in u])), float(np.mean([r["SE_D"] for r in u]))
    return S, SE, S - SE, len(u)


def executable(P, tr_win, v, xinfo):
    """Section 6: B2 by its executable flag (>= half of the trailing trades); others: 1% of 175 USDT over the median stop
    distance >= the median exchange minimum notional of the traded symbols (5 USDT when unknown); pairs: not checked."""
    g = tr_win[tr_win.vi == v]
    if not len(g):
        return False, "no trailing trades"
    if P.source[v] == "B2":
        x = g.executable.to_numpy(float)
        return bool(np.nanmean(x) >= 0.5), f"B2 flag share {np.nanmean(x):.2f}"
    sp = g.stop_pct.to_numpy(float)
    sp = sp[np.isfinite(sp) & (sp > 0)]
    if not len(sp):
        return False, "stop distance unknown"
    notional = ACCOUNT_USDT * RISK_FRAC / float(np.median(sp))
    found = [exchange_min(s, xinfo) for s in g.symbol.astype(str)]
    need = float(np.median([m for m, _ in found]))
    unknown = sum(not k for _, k in found)
    return bool(notional >= need), (f"notional {notional:.1f} vs min {need:.1f}"
                                    + (f" ({unknown} of {len(found)} trades on symbols not in exchangeInfo: 5 USDT)" if unknown else ""))


def build_shortlist(P, tr, name, pa, xinfo, edge):
    """Section 6: the rule applied at DE with its window (K16: a near-current source's window ends at its own SE); at
    most 10 executable variants, highest trailing t first (ties by sum R, then variant_id), at most 2 per signal group,
    gating pool only. Returns candidate rows (non-executable ones are listed, not short-listed)."""
    rule, W = name[0], int(name[1:])
    trl = trailing_at_se(P, W)
    elig = P.gating & (P.start <= trl["first"]) & (trl["n_eff"] >= NMIN[W])
    sel = select(rule, trl, elig)
    order = sel[np.lexsort((sel, -trl["sum"][sel], -trl["t"][sel]))]
    vi_of = {v: i for i, v in enumerate(P.vids)}
    vc = pd.Categorical(tr.variant_id)
    cmap = np.array([vi_of.get(str(c), -1) for c in vc.categories] + [-1], np.int64)
    vi_all = cmap[vc.codes]                                  # code -1 (missing) -> the trailing -1
    xday = tr.exit_ts.to_numpy(np.int64) // DAY
    okr = (vi_all >= 0) & ~tr.forced.to_numpy(bool)
    vv = np.where(okr, vi_all, 0)
    m = okr & (xday >= trl["first"][vv]) & (xday <= trl["end"][vv])
    tw = tr.loc[m, ["symbol", "stop_pct", "executable"]].copy()
    tw["vi"] = vi_all[m]
    out, per_group, picked = [], {}, 0
    for v in order:
        if picked >= 10:
            break
        if per_group.get(P.group[v], 0) >= 2 or not P.gating[v]:
            continue
        ok, why = executable(P, tw, v, xinfo)
        out.append(dict(combo=name, variant_id=P.vids[v], source=P.source[v], group=P.group[v],
                        se=dstr(P.se[v]), window=f"{dstr(trl['first'][v])} .. {dstr(trl['end'][v])}",
                        trail_t=float(trl["t"][v]), trail_sum=float(trl["sum"][v]), trail_n_eff=float(trl["n_eff"][v]),
                        eraE_n_eff=float(pa["eraE"]["n_eff"][v]), eraE_sum=float(pa["eraE"]["sum"][v]),
                        eraE_mean=float(pa["eraE"]["mean"][v]),
                        executable=ok, exec_note=why, shortlisted=ok, expected_edge_per_trade=edge))
        if ok:
            per_group[P.group[v]] = per_group.get(P.group[v], 0) + 1
            picked += 1
    return out


def exchange_min(sym, xinfo):
    """K18: (minimum notional, found) for a symbol written as the source writes it: as is, + 'USDT' (bare coin names),
    '1000' + sym + 'USDT'; else 5 USDT (delisted coins, pair spreads)."""
    for k in (sym, sym + "USDT", "1000" + sym + "USDT"):
        if k in xinfo:
            return xinfo[k], True
    return 5.0, False


def exchange_minimums():
    p = os.path.join(RESEARCH, "events", "meta", "fapi_exchangeInfo_20261008.json")
    out = {}
    try:
        for s in json.load(open(p))["symbols"]:
            for f in s.get("filters", []):
                if f.get("filterType") == "MIN_NOTIONAL":
                    out[s["symbol"]] = float(f.get("notional", 5.0))
    except (OSError, ValueError, KeyError):
        pass
    return out


def cmd_run(a, P=None, tr=None, frozen=True, n_draws=N_DRAWS):
    t0 = time.time()
    man = check_freeze() if frozen else None
    if P is None:
        tr, vm, mtm, bk = load_inputs()
        P = Panel(tr, vm, mtm)
    else:
        bk = None
    os.makedirs(OUT, exist_ok=True)
    res = dict(made_utc=time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), code_sha256=sha256_file(os.path.abspath(__file__)),
               manifest_sha256=FROZEN_MANIFEST_SHA256, variants=int(P.nv), gating=int(P.gating.sum()), de=DE, dstar=DSTAR)
    # ---- Part A
    pa = {f"{m}m": part_a(P, m) for m in WINDOWS}
    pa["eraE"] = part_a(P, era=True)
    lit = pd.DataFrame({"variant_id": P.vids, "source": P.source, "family": P.family, "group": P.group,
                        "se": [dstr(x) for x in P.se], "data_start": [dstr(x) for x in P.start], "report_only": P.report_only})
    for wname, o in pa.items():
        for k in ("n", "n_eff", "sum", "mean", "pf", "win", "t", "t_basis", "open"):
            lit[f"{wname}_{k}"] = o[k]
    lit["after_se_n"], lit["after_se_sum"] = after_se(P)              # K17: realised exits in (SE, DE], in no window
    lit.to_csv(os.path.join(OUT, "literal.csv"), index=False)
    # ---- Part B
    combos, byd, latest, recs_all, draws_all = {}, [], [], {}, {}
    for ri, rule in enumerate(RULES):
        for W in WINDOWS:
            seed = SEED_RULE + 10 * ri + W
            o, recs, dr = wf_combo(P, rule, W, P.gating, seed=seed, n_draws=n_draws, strat_seed=seed + 500)
            name = f"{rule}{W}"
            recs_all[name], draws_all[name] = recs, dr
            rob = {}
            rob["nonoverlap_S"], rob["nonoverlap_SE"], rob["nonoverlap_excess"], rob["nonoverlap_dates"] = subset_excess(
                recs, lambda r, ds=set(dstr(x) for x in decision_dates(W)[::-2]): r["D"] in ds)
            rob["common_S"], rob["common_SE"], rob["common_excess"], rob["common_dates"] = subset_excess(
                recs, lambda r: r["D"] >= COMMON_FROM)
            rob["eraE_S"], rob["eraE_SE"], rob["eraE_excess"], rob["eraE_dates"] = subset_excess(
                recs, lambda r: r["D"] >= ERA_E_DATES_FROM)
            oc, _, _ = wf_combo(P, rule, W, P.core, seed=seed, n_draws=n_draws)
            rob["core"] = {k: oc.get(k) for k in ("S", "S_E", "S_all", "q95", "p", "S_Dstar", "dates_used")}
            o["label"], o["works"] = label_combo(o, rob)
            o["robustness"] = rob
            combos[name] = o
            for r in recs:
                byd.append(dict(combo=name, **{k: v for k, v in r.items() if k not in ("sel", "E", "fam_mix")},
                                fam_mix=json.dumps(r.get("fam_mix", {}))))
            d_rec = next((r for r in recs if r["D"] == DSTAR), None)
            if d_rec is not None and not d_rec["skipped"]:
                fw, trl = P.forward(dnum(DSTAR)), P.trailing(dnum(DSTAR), W)
                sel = d_rec["sel"]
                mtm_fwd = P.M[:, P.rel(dnum(DSTAR) + 1):P.rel(add_months(dnum(DSTAR), 2)) + 1].sum(1)
                order = sel[np.lexsort((sel, -trl["sum"][sel], -trl["t"][sel]))]
                for i, v in enumerate(order):
                    latest.append(dict(combo=name, rank_by_t=i + 1, variant_id=P.vids[v], source=P.source[v], family=P.family[v],
                                       trail_n=int(trl["n"][v]), trail_n_eff=float(trl["n_eff"][v]), trail_sum=float(trl["sum"][v]),
                                       trail_mean=float(trl["sum"][v] / trl["n_eff"][v]) if trl["n_eff"][v] > 0 else np.nan,
                                       trail_t=float(trl["t"][v]), fwd_n=int(fw["n"][v]), fwd_m=float(fw["m"][v]),
                                       fwd_sum=float(fw["s"][v]), fwd_mean=float(fw["f"][v]),
                                       fwd_mtm_sum_incl_open=float(mtm_fwd[v]) if P.has_mtm[v] else np.nan,
                                       top50=i < 50))
            print(name, "done", f"{time.time() - t0:.0f}s", flush=True)
    pd.DataFrame(byd).to_csv(os.path.join(OUT, "wf_byD.csv"), index=False)
    pd.DataFrame(latest).to_csv(os.path.join(OUT, "latest_selected.csv"), index=False)
    rows = []
    for name, o in combos.items():
        flat = {k: v for k, v in o.items() if k not in ("robustness",)}
        flat.update({f"rob_{k}": (json.dumps(v) if isinstance(v, dict) else v) for k, v in o["robustness"].items()})
        rows.append(dict(combo=name, **{k: (json.dumps(v) if isinstance(v, list) else v) for k, v in flat.items()}))
    pd.DataFrame(rows).to_csv(os.path.join(OUT, "wf_rules.csv"), index=False)
    # ---- TREND state at D (context)
    try:
        st, st_sha = states_frame()
    except (OSError, AssertionError) as e:
        st, st_sha = None, repr(e)
    res["states_sha256"] = st_sha
    trend_rows = []
    if st is not None:
        for name, recs in recs_all.items():
            for r in recs:
                if not r["skipped"] and np.isfinite(r.get("S_D", np.nan)):
                    trend_rows.append(dict(combo=name, D=r["D"], trend=st.trend.get(r["d"], ""), excess=r["S_D"] - r["SE_D"]))
    tdf = pd.DataFrame(trend_rows)
    res["trend_excess"] = (tdf.groupby(["combo", "trend"]).excess.agg(["mean", "count"]).reset_index().to_dict("records")
                           if len(tdf) else [])
    # ---- Section 5 survivors
    surv_rows, surv_out = [], {}
    for W in WINDOWS:
        recs = recs_all[f"P{W}"]
        d_rec = next((r for r in recs if r["D"] == DSTAR), None)
        so = survivors(P, W, pa[f"{W}m"], recs, d_rec, rng_seed=SEED_LUCK + W, n_perm=n_draws)
        fwd = P.forward(dnum(DSTAR))
        for v in so["surv_idx"]:
            cross = None
            p_ = P.vids[v][3:].split("|")
            if P.source[v] == "SL" and not P.vids[v].startswith("SL:top30|") and len(p_) == 5:
                cid = f"SL:top30|{p_[0]}|{p_[1]}|{p_[2]}|both|{p_[3]}|{p_[4]}|max48"
                ci = np.searchsorted(P.vids, cid)
                if ci < P.nv and P.vids[ci] == cid:
                    cross = dict(id=cid, sum=float(pa[f"{W}m"]["sum"][ci]), n_eff=float(pa[f"{W}m"]["n_eff"][ci]),
                                 fwd_dstar_mean=float(fwd["f"][ci]), fwd_dstar_m=float(fwd["m"][ci]),
                                 survivor=bool(ci in set(so["surv_idx"])))
            surv_rows.append(dict(W=W, variant_id=P.vids[v], source=P.source[v], family=P.family[v], group=P.group[v],
                                  trail_n_eff=float(pa[f"{W}m"]["n_eff"][v]), trail_sum=float(pa[f"{W}m"]["sum"][v]),
                                  trail_mean=float(pa[f"{W}m"]["mean"][v]), trail_t=float(pa[f"{W}m"]["t"][v]),
                                  fwd_dstar_m=float(fwd["m"][v]), fwd_dstar_sum=float(fwd["s"][v]), fwd_dstar_mean=float(fwd["f"][v]),
                                  dates_selected=int(so["sel_cnt"][v]), share_fwd_pos=float(so["share_pos"][v]),
                                  mean_fwd=float(so["mean_f"][v]), mean_excess=float(so["mean_excess"][v]),
                                  eraE_sum=float(pa["eraE"]["sum"][v]), eraE_mean=float(pa["eraE"]["mean"][v]),
                                  cross_universe=json.dumps(cross) if cross else ""))
        surv_out[W] = {k: v for k, v in so.items() if not isinstance(v, np.ndarray)}
        print("survivors W", W, "done", f"{time.time() - t0:.0f}s", flush=True)
    pd.DataFrame(surv_rows).to_csv(os.path.join(OUT, "survivors.csv"), index=False)
    # ---- Section 6 what follows
    xinfo = exchange_minimums()
    cands, follow = [], "none"
    working = [n for n, o in combos.items() if o["works"]]
    if working:
        follow = "rule works"
        res["follow_caveat"] = ("frozen random draws are too narrow for clustered, persistent picks (review F2): call a "
                                "combination 'works' in the owner text only if its sign-flip p (unit day, `nulls`) is <= 0.05")
        if tr is None:
            tr = pd.read_parquet(os.path.join(DATA, "trades.parquet"))
        for name in working:
            cands += build_shortlist(P, tr, name, pa, xinfo, float(combos[name]["S"] - combos[name]["S_E"]))
    else:
        beat = [W for W in WINDOWS if surv_out[W]["survivors"] > surv_out[W].get("luck_null_q95", np.inf)]
        follow = "survivors beat luck (exploratory)" if beat else "no candidate"
        res["survivors_beat_luck_windows"] = beat
        # review F1: the frozen luck check is anti-conservative; this branch is read only together with the sign-flip
        # null of `nulls` (K20), never on its own
        res["follow_caveat"] = ("frozen luck check is anti-conservative (review F1): act on this branch only if the "
                                "sign-flip survivors p (unit day, `nulls`) is <= 0.05") if beat else ""
    pd.DataFrame(cands).to_csv(os.path.join(OUT, "candidates.csv"), index=False)
    res.update(combos=combos, survivors=surv_out, follow=follow, n_candidates=int(sum(c["shortlisted"] for c in cands)))
    # ---- per family (7) with within-family walk-forward (descriptive: 200 draws, >= 5 eligible)
    fam_rows = []
    for fam in sorted(set(P.family[P.gating])):
        mask = P.gating & (P.family == fam)
        row = dict(family=fam, variants=int(mask.sum()))
        for W in WINDOWS:
            o = pa[f"{W}m"]
            win = mask & (o["n_eff"] >= NMIN[W]) & (o["sum"] > 0)
            withn = mask & (o["n_eff"] >= NMIN[W])
            row[f"winners_{W}m"] = int(win.sum())
            row[f"share_winners_{W}m"] = float(win.sum() / max(1, mask.sum()))
            mm = o["mean"][mask & (o["n_eff"] > 0)]
            row[f"median_mean_{W}m"] = float(np.median(mm)) if len(mm) else np.nan
            idx = np.flatnonzero(withn)
            best = idx[np.argsort(-o["sum"][idx], kind="stable")[:3]]
            row[f"best3_{W}m"] = "; ".join(f"{P.vids[i]} {o['sum'][i]:+.2f}R/{o['n_eff'][i]:.0f}" for i in best)
            for ri, rule in enumerate(RULES):
                fs = (zlib_crc(fam) + 10 * ri + W) % (2 ** 31)
                of, _, _ = wf_combo(P, rule, W, mask, seed=fs, n_draws=min(200, n_draws), min_elig=5)
                row[f"wf_{rule}{W}_S"], row[f"wf_{rule}{W}_SE"] = of.get("S"), of.get("S_E")
                row[f"wf_{rule}{W}_q95"], row[f"wf_{rule}{W}_dates"] = of.get("q95"), of.get("dates_used")
        fam_rows.append(row)
    pd.DataFrame(fam_rows).to_csv(os.path.join(OUT, "family.csv"), index=False)
    print("families done", f"{time.time() - t0:.0f}s", flush=True)
    # ---- report-only: UNL walk-forward diagnostic, BK Part A
    unl = P.report_only & (P.source == "UNL")
    res["unl_wf"] = {f"{rule}{W}": {k: v for k, v in wf_combo(P, rule, W, unl, seed=None, n_draws=0, min_elig=5)[0].items()
                                    if not isinstance(v, (list, np.ndarray))} for rule in RULES for W in WINDOWS}
    if bk is not None:
        books_part_a(bk).to_csv(os.path.join(OUT, "books.csv"), index=False)
    # ---- regime context
    reg = []
    if st is not None:
        DEd = dnum(DE)
        for wname, first in (("3m", add_months(DEd, -3) + 1), ("6m", add_months(DEd, -6) + 1),
                             ("12m", add_months(DEd, -12) + 1), ("eraE", dnum(ERA_E))):
            s = st.loc[(st.index >= first) & (st.index <= DEd)]
            for (tnd, vol), g in s.groupby(["trend", "vol"]):
                reg.append(dict(window=wname, trend=tnd, vol=vol, days=int(len(g)), share=float(len(g) / max(1, len(s)))))
        res["state_on_DE"] = {k: str(st.loc[DEd][k]) for k in ("era", "trend", "vol", "dom")} if DEd in st.index else None
    pd.DataFrame(reg).to_csv(os.path.join(OUT, "regime.csv"), index=False)
    res["regime_by_trend"] = regime_by_trend(P, tr, st, surv_rows, cands) if st is not None else []
    res["seconds"] = round(time.time() - t0, 1)
    jdump(res, os.path.join(OUT, "results.json"))
    print(json.dumps({n: {k: o.get(k) for k in ("S", "S_E", "S_all", "q95", "p", "S_Dstar", "label")} for n, o in combos.items()},
                     indent=1), flush=True)
    print("survivors", {W: surv_out[W]["survivors"] for W in WINDOWS}, "follow:", follow, f"{time.time() - t0:.0f}s", flush=True)
    return res


def zlib_crc(s):
    import zlib
    return zlib.crc32(s.encode())


def books_part_a(bk):
    end = dnum("2026-09-29")
    out = []
    for v, g in bk.groupby("variant_id"):
        g = g.sort_values("exit_ts")
        g = g[g.exit_ts // DAY <= end]
        row = dict(variant_id=v, family=g.family.iloc[0] if len(g) else "")
        for nw in (13, 26, 52):
            x = g.ret_pct.to_numpy()[-nw:]
            sd = x.std(ddof=1) if len(x) > 1 else 0.0
            row.update({f"{nw}w_n": len(x), f"{nw}w_sum_pct": float(x.sum()), f"{nw}w_mean_pct": float(x.mean()) if len(x) else np.nan,
                        f"{nw}w_t": float(x.mean() / sd * math.sqrt(len(x))) if sd > 0 else 0.0,
                        f"{nw}w_win_pct": float(100 * (x > 0).mean()) if len(x) else np.nan})
        out.append(row)
    return pd.DataFrame(out)


def regime_by_trend(P, tr, st, surv_rows, cands):
    """Mean R by TREND state at the trade's entry day within the 12 m window to SE (n_eff >= 10 per state), for survivors
    and short-listed variants (context only)."""
    ids = sorted({r["variant_id"] for r in surv_rows} | {c["variant_id"] for c in cands if c.get("shortlisted")})
    if not ids or tr is None:
        return []
    out = []
    sub = tr[tr.variant_id.isin(ids) & ~tr.forced]
    for v, g in sub.groupby(sub.variant_id.astype(str)):
        i = int(np.searchsorted(P.vids, v))
        se = P.se[i]
        g = g[(g.exit_ts // DAY >= add_months(se, -12) + 1) & (g.exit_ts // DAY <= se)]
        tnd = st.trend.reindex(g.entry_ts // DAY).to_numpy()
        for s_ in sorted(set(x for x in tnd if isinstance(x, str))):
            m = tnd == s_
            ne = float(g.w.to_numpy()[m].sum())
            if ne >= 10:
                out.append(dict(variant_id=v, trend=s_, n_eff=ne, mean_R=float((g.w * g.R).to_numpy()[m].sum() / ne)))
    return out


# =====================================================================================================================
# 7 report
# =====================================================================================================================
def fmt(x, nd=3, sign=True):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return "-"
    return f"{x:+.{nd}f}" if sign else f"{x:.{nd}f}"


def forward_evidence():
    """Section 1.3: the lab paper tracker and the Tradebot paper book, read-only (closed trades per strategy)."""
    out = []
    p = os.path.join(os.environ.get("RECENT_PAPER") or "/opt/lab/paper", "state.json")
    try:
        t = pd.DataFrame(json.load(open(p)).get("trades", []))
        c = t[t.get("status", pd.Series(dtype=str)) == "closed"] if len(t) else t
        for s_, g in (c.groupby("strategy") if len(c) else []):
            col = "R_real" if "R_real" in g and g.R_real.notna().any() else "R"
            out.append(f"- lab paper {s_}: closed {len(g)}, mean {col} {fmt(float(g[col].mean()))}, open "
                       f"{int(((t.strategy == s_) & (t.status != 'closed')).sum())}")
    except (OSError, ValueError, KeyError, AttributeError) as e:
        out.append(f"- lab paper tracker not read ({type(e).__name__})")
    p = os.path.join(os.environ.get("RECENT_TBPAPER") or "/opt/lab/tbpaper", "state", "trades.csv")
    try:
        t = pd.read_csv(p)
        c = t[t.exit_time.notna()]
        for b, g in c.groupby("book"):
            out.append(f"- Tradebot paper {b}: closed {len(g)}, mean R_net {fmt(float(g.R_net.mean()))}")
    except (OSError, ValueError, KeyError, AttributeError) as e:
        out.append(f"- Tradebot paper not read ({type(e).__name__})")
    return out or ["- no forward trades"]


def read_opt(p):
    try:
        return pd.read_csv(p)
    except (OSError, pd.errors.EmptyDataError):
        return pd.DataFrame()


REVIEW_PROBES = dict(   # synthetic, zero-skill review probes (18 Oct, before `run`; /opt/lab/research/recent/review_probes)
    luck=("frozen luck check (5) on zero-skill data (400 iid mean-zero variants): survivors above its q95 with luck p <= 0.05 "
          "in 12/12, 12/12 and 9/12 seeds for W 3/6/12 (probe_luck.py; re-run by the maintainer on 3 seeds: 3/3, 3/3, "
          "2/3), because Part A windows, F(D*) and earlier forward windows share trades and the per-date shuffle breaks "
          "that link"),
    rule=("frozen beat-chance test (4.6.3) on zero-skill data: p <= 0.05 in 0-10% of seeds per combination with independent "
          "variants but 12.5-22.5% with groups of 4 correlated exit variants; at least one of the 6 combinations reached "
          "'works' in 22.5% (independent) and 30% (clustered) of seeds (probe_rule_null2.py, 40 seeds per setting; re-run by "
          "the maintainer on 5 seeds per setting: clustered 0-20% per combination, at least one 'works' in 1 of 5 seeds in "
          "both settings)"),
    signflip=("the sign-flip null (K20 a) on the same zero-skill data: survivors p <= 0.05 in 0/8, 1/8, 0/8 seeds "
              "(probe_signflip.py) and rule p <= 0.05 in 0-10% of seeds on clustered variants (probe_signflip_rule.py); "
              "test_recent_lab.py keeps one such case: frozen luck p 0.005 (20 survivors vs null mean 10.4), sign-flip "
              "p 0.585 (null mean 20.3)"))


def nulls_reading(res, nl):
    """K20: the calibrated reading for the owner text. A combination 'works' only if it works (frozen, section 6) and
    its sign-flip p (unit day) is <= 0.05; survivors 'beat luck' only if their sign-flip p (unit day) is <= 0.05."""
    if not nl:
        return dict(available=False)
    sd = nl.get("signflip_day", {})
    combos = {n: dict(works_frozen=bool(o.get("works")), p_day=sd.get(n, {}).get("p"),
                      p_group=nl.get("signflip_group", {}).get(n, {}).get("p"))
              for n, o in res["combos"].items()}
    def p_or_1(x):
        return 1.0 if x is None or not np.isfinite(x) else x
    for n in combos:
        combos[n]["works_calibrated"] = combos[n]["works_frozen"] and p_or_1(combos[n]["p_day"]) <= 0.05
    surv = {}
    for W in WINDOWS:
        s, q = res["survivors"][str(W)], res["survivors"][str(W)].get("luck_null_q95")
        surv[W] = dict(frozen_beats=q is not None and s["survivors"] > q, p_day=sd.get(f"surv{W}", {}).get("p"),
                       beats_calibrated=p_or_1(sd.get(f"surv{W}", {}).get("p")) <= 0.05)
    return dict(available=True, combos=combos, survivors=surv)


def report_exploratory(res, nl, rd):
    """K20 section of report.md (exploratory; cannot make a rule work)."""
    L = ["## Exploratory checks (K20; added after the freeze, review 18 Oct; cannot make a rule work, section 0.5)", ""]
    if not nl:
        return L + ["`nulls` has not been run: out/nulls.json is missing.", ""]
    sd, sg, pr, cv = (nl.get(k, {}) for k in ("signflip_day", "signflip_group", "persistent_random", "coverage_first_trade"))
    L += [f"Sign-flip nulls: {nl.get('reps')} replicas per unit; R* = s x (R - mu_v), s = +-1 per UTC entry day (unit day, "
          "primary) or per signal group and entry day (unit group); every selection recomputed. Observed statistics equal "
          "`run`'s to " + (f"{nl['observed_vs_results_max_abs_diff']:.1e}" if nl.get("observed_vs_results_max_abs_diff")
                           is not None else "- (results.json was missing)") + " (max abs diff).", "",
          "| combo | S - S_E | day: null mean / q95 / p | group: null mean / q95 / p | persistent random rule: S vs q95 / p | "
          "coverage by first trade: S / S_E / q95 / p / S(D*) |", "|---|---|---|---|---|---|"]
    for n in res["combos"]:
        a, b, p, c = sd.get(n, {}), sg.get(n, {}), pr.get(n, {}), cv.get(n, {})
        L.append(f"| {n} | {fmt(a.get('obs'))} | {fmt(a.get('null_mean'))} / {fmt(a.get('null_q95'))} / {fmt(a.get('p'), 4, False)} | "
                 f"{fmt(b.get('null_mean'))} / {fmt(b.get('null_q95'))} / {fmt(b.get('p'), 4, False)} | "
                 f"{fmt(p.get('S'))} vs {fmt(p.get('q95'))} / {fmt(p.get('p'), 4, False)} | "
                 f"{fmt(c.get('S'))} / {fmt(c.get('S_E'))} / {fmt(c.get('q95'))} / {fmt(c.get('p'), 4, False)} / {fmt(c.get('S_Dstar'))} |")
    L += ["", "| W | survivors | day: null mean / q95 / p | group: null mean / q95 / p | beats luck, calibrated reading |",
          "|---|---|---|---|---|"]
    for W in WINDOWS:
        a, b = sd.get(f"surv{W}", {}), sg.get(f"surv{W}", {})
        L.append(f"| {W} | {a.get('obs')} | {fmt(a.get('null_mean'), 1, False)} / {fmt(a.get('null_q95'), 1, False)} / "
                 f"{fmt(a.get('p'), 4, False)} | {fmt(b.get('null_mean'), 1, False)} / {fmt(b.get('null_q95'), 1, False)} / "
                 f"{fmt(b.get('p'), 4, False)} | {'yes' if rd['survivors'][W]['beats_calibrated'] else 'no'} |")
    L += ["", f"Coverage by first trade changed the data start of {nl.get('coverage_first_trade_changed_variants')} variants.",
          "Unit 'group' breaks same-day correlation between groups, so it is the less conservative of the two; unit 'day' "
          "is the reading used above. Sign flips symmetrise skewed R (a limitation of the null).", ""]
    return L


def cmd_report(a):
    res = json.load(open(os.path.join(OUT, "results.json")))
    man = json.load(open(os.path.join(DATA, "manifest.json")))
    lit = pd.read_csv(os.path.join(OUT, "literal.csv"))
    surv, lat = read_opt(os.path.join(OUT, "survivors.csv")), read_opt(os.path.join(OUT, "latest_selected.csv"))
    fam = pd.read_csv(os.path.join(OUT, "family.csv"))
    byd = read_opt(os.path.join(OUT, "wf_byD.csv"))
    cands = read_opt(os.path.join(OUT, "candidates.csv"))
    np_ = os.path.join(OUT, "nulls.json")
    nl = json.load(open(np_)) if os.path.exists(np_) else None
    rd = nulls_reading(res, nl)
    sfd = (nl or {}).get("signflip_day", {})
    L = [f"# Recent-regime test: results ({res['made_utc']} UTC)", "",
         f"Spec: docs/research/{PREREG}. Manifest sha256 {res['manifest_sha256']}; code sha256 {res['code_sha256']}.",
         f"Variants: {res['gating']} in the gating pool, {res['variants'] - res['gating']} report-only. DE {res['de']}; latest test D* {res['dstar']}.",
         "", "## Answer first (section 6)", "",
         "| combo | label (frozen) | S | S_E | S_all | q95 | p | S(D*) | dates | hit | hit_E | sign-flip p, day (exploratory) | "
         "works, calibrated reading |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for n, o in res["combos"].items():
        cal = (("yes" if rd["combos"][n]["works_calibrated"] else "no") if rd["available"] else "nulls not run")
        L.append(f"| {n} | {o['label']} | {fmt(o['S'])} | {fmt(o['S_E'])} | {fmt(o['S_all'])} | {fmt(o.get('q95'))} | "
                 f"{fmt(o.get('p'), 4, False)} | {fmt(o['S_Dstar'])} | {o['dates_used']} | {fmt(o.get('hit'), 3, False)} | "
                 f"{fmt(o.get('hit_E'), 3, False)} | {fmt(sfd.get(n, {}).get('p'), 4, False)} | {cal} |")
    L += ["", f"What follows (frozen section 6): **{res['follow']}**." + (f" Caveat: {res['follow_caveat']}." if res.get("follow_caveat") else ""),
          "", "How to read the frozen labels (review 18 Oct, before `run`):", "",
          f"- 'Weak', and the frozen q95 / p on their own, are not evidence of an edge: {REVIEW_PROBES['rule']}. The "
          "verify null check (9.3) shuffles within E per date, so it cannot show this.",
          f"- The frozen luck check is anti-conservative: {REVIEW_PROBES['luck']}. Do not act on 'survivors beat luck' alone.",
          f"- Calibrated reading (exploratory, K20): {REVIEW_PROBES['signflip']}. In the owner text a combination 'works' only "
          "if it works (frozen) and its sign-flip p (unit day) is <= 0.05; survivors 'beat luck' only if their sign-flip p "
          "(unit day) is <= 0.05." + ("" if rd["available"] else " **nulls.json is missing: run `nulls` before reading the labels.**"),
          ""]
    L += report_exploratory(res, nl, rd)
    L += ["## Robustness rows (4.8)", "",
          "| combo | non-overlap S-S_E (dates) | common S-S_E | era E S-S_E (dates) | core-only S / S_E / q95 / p | strat q95 |",
          "|---|---|---|---|---|---|"]
    for n, o in res["combos"].items():
        r = o["robustness"]
        c = r["core"]
        L.append(f"| {n} | {fmt(r['nonoverlap_excess'])} ({r['nonoverlap_dates']}) | {fmt(r['common_excess'])} | "
                 f"{fmt(r['eraE_excess'])} ({r['eraE_dates']}) | {fmt(c.get('S'))} / {fmt(c.get('S_E'))} / {fmt(c.get('q95'))} / "
                 f"{fmt(c.get('p'), 4, False)} | {fmt(o.get('strat_q95'))} |")
    L += ["", "## Latest test (B1, D* = 2026-08-14 -> forward 15 Aug .. 14 Oct)", "",
          "| combo | k | k with fwd trades | S(D*) | S_E(D*) | S_all(D*) | hit | trade-pooled mean | sum R (selected) | "
          "random median / q95 | S(D*) above % of draws | F(D*) cut at SE: selected / eligible |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for n, o in res["combos"].items():
        r = byd[(byd.combo == n) & (byd.D == DSTAR)] if len(byd) else byd
        if len(r) and not bool(r.skipped.iloc[0]):
            r = r.iloc[0]
            hit = r.hit_n / r.k_fwd if r.k_fwd > 0 else np.nan
            pool = r.pooled_s / r.pooled_m if r.pooled_m > 0 else np.nan
            L.append(f"| {n} | {int(r.k)} | {int(r.k_fwd)} | {fmt(r.S_D)} | {fmt(r.SE_D)} | {fmt(r.SA_D)} | {fmt(hit, 3, False)} | "
                     f"{fmt(pool)} | {fmt(r.pooled_s, 2)} | {fmt(o.get('Dstar_rand_median'))} / {fmt(o.get('Dstar_rand_q95'))} | "
                     f"{fmt(o.get('Dstar_pct_below'), 1, False)} | {int(r.get('cut_sel', 0))} / {int(r.get('cut_elig', 0))} |")
        else:
            L.append(f"| {n} | skipped | | | | | | | | | | |")
    if len(byd) and "cut_elig" in byd:
        cut = byd[byd.cut_elig.fillna(0) > 0]
        L += ["", "Dates whose F(D) is cut at a near-current source's SE (4.4; selected / eligible variants affected): "
              + ("; ".join(f"{c} " + ", ".join(f"{r.D} {int(r.cut_sel)}/{int(r.cut_elig)}" for _, r in g.iterrows())
                           for c, g in cut.groupby("combo")) if len(cut) else "none")]
    if len(lat):
        L += ["", "Top selected at D* (first 10 per combo by trailing t; full list in latest_selected.csv):", ""]
        for n, g in lat.groupby("combo"):
            for _, r in g.head(10).iterrows():
                L.append(f"- {n} #{r.rank_by_t}: {r.variant_id} trail {fmt(r.trail_sum, 2)}R/{r.trail_n_eff:.0f} t {fmt(r.trail_t, 2)} "
                         f"-> fwd {fmt(r.fwd_sum, 2)}R/{r.fwd_m:.0f} mean {fmt(r.fwd_mean)}")
    L += ["", "## Per strategy (section 5)", "",
          "The frozen luck check below is anti-conservative (review F1; see 'How to read'): its q95 and p are shown as frozen "
          "but are not evidence. The calibrated count comparison is the sign-flip column (exploratory, K20).", ""]
    for W in WINDOWS:
        s = res["survivors"][str(W)]
        sf = sfd.get(f"surv{W}", {})
        L.append(f"- W {W} m: recent winners {s['winners']}, pass (1) {s['pass1']}, pass (2) {s['pass2']}, survivors "
                 f"**{s['survivors']}**; frozen luck check null mean {fmt(s.get('luck_null_mean'), 1, False)}, q95 "
                 f"{fmt(s.get('luck_null_q95'), 1, False)}, p {fmt(s.get('luck_p'), 4, False)} (anti-conservative); "
                 f"sign-flip (day) null mean {fmt(sf.get('null_mean'), 1, False)}, q95 {fmt(sf.get('null_q95'), 1, False)}, "
                 f"p {fmt(sf.get('p'), 4, False)}")
    if len(surv):
        L += ["", "| W | survivor | trail sum/n_eff | F(D*) sum/m | dates sel | mean fwd | excess |", "|---|---|---|---|---|---|---|"]
        for _, r in surv.iterrows():
            L.append(f"| {r.W} | {r.variant_id} | {fmt(r.trail_sum, 2)}/{r.trail_n_eff:.0f} | {fmt(r.fwd_dstar_sum, 2)}/{r.fwd_dstar_m:.0f} | "
                     f"{r.dates_selected} | {fmt(r.mean_fwd)} | {fmt(r.mean_excess)} |")
    L += ["", "## Per family (7)", "", "| family | variants | winners 3/6/12 m | median mean 3/6/12 m |", "|---|---|---|---|"]
    for _, r in fam.iterrows():
        L.append(f"| {r.family} | {r.variants} | {r.winners_3m}/{r.winners_6m}/{r.winners_12m} | "
                 f"{fmt(r.median_mean_3m)}/{fmt(r.median_mean_6m)}/{fmt(r.median_mean_12m)} |")
    if len(cands):
        L += ["", "## Short-list (section 6; paper only)", "",
              "| combo | variant | source | window (K16) | trail t | trail sum / n_eff | era E sum / n_eff | executable (note) | "
              "short-listed |", "|---|---|---|---|---|---|---|---|---|"]
        for _, r in cands.iterrows():
            L.append(f"| {r.combo} | {r.variant_id} | {r.source} | {r.get('window', '')} | {fmt(r.trail_t, 2)} | "
                     f"{fmt(r.trail_sum, 2)} / {r.trail_n_eff:.0f} | {fmt(r.get('eraE_sum'), 2)} / {fmt(r.get('eraE_n_eff'), 0, False)} | "
                     f"{r.executable} ({r.exec_note}) | {r.shortlisted} |")
    L += ["", "## Regime context (frozen states.csv)", "", f"State on 14 Oct: {res.get('state_on_DE')}", ""]
    reg = read_opt(os.path.join(OUT, "regime.csv"))
    if len(reg):
        L += ["Share of days per TREND x VOL state in each Part A window:", "", "| window | trend | vol | days | share |",
              "|---|---|---|---|---|"]
        L += [f"| {r.window} | {r.trend} | {r.vol} | {r.days} | {r.share:.2f} |" for _, r in reg.iterrows()]
        L.append("")
    if res.get("regime_by_trend"):
        L += ["Mean R by TREND state within 12 m (survivors and short-listed variants, n_eff >= 10 per state):", ""]
        L += [f"- {x['variant_id']} {x['trend']}: mean {fmt(x['mean_R'])} R over n_eff {x['n_eff']:.0f}" for x in res["regime_by_trend"]]
        L.append("")
    L += ["## Build gates (section 9.4)", ""]
    s = man["sources"]
    L.append(f"- SL dump: gate pass {s['SL']['gate_pass']} ({s['SL']['gate_variants']} report variants, snapshot "
             f"{s['SL']['snapshot_report_run_utc']} UTC)")
    for k, v in s["SAT"].items():
        L.append(f"- SAT {k}: included {v['included']}, reproduced at {v.get('reproduced_at_X')}")
    for k, v in s["TB"]["pairs"].items():
        L.append(f"- TB {k}: kept {v['kept']}" + (f" ({v['why']})" if v.get("why") else ""))
    for k, v in s["SAT"].items():
        if v.get("de"):
            L.append(f"- SAT {k}: entries by DE whose exit falls after DE (dropped, 4.4): at least "
                     f"{v['de'].get('entered_by_de_exit_after_de_dropped')} (a lower bound: trades still open at the re-run's "
                     "data snapshot are dropped inside strategy_lab.simulate and never counted)")
    L.append("- FRR, R7D, TB, HTF and SAT drop trades still open at their own data end; their count is not recoverable from "
             "the files (section 2 asks for it; it would need re-runs and a new freeze).")
    L += ["", "## Deviations and implementation readings (K codes in recent_lab.py)", ""]
    sl = s.get("SL", {})
    L += [f"- K5: the SL dump drops {sl.get('dropped_open_at_dead_coin_end', '?')} trades still open at the last bar of a coin "
          "whose data ends before DE (delisted or renamed), as strategy_lab does. SW and B2 keep such closes as real exits "
          "(K7), and the prereg 8.1 text would value them at the coin's last close. The trades are missing from both the "
          "trailing and the forward results (a small survivorship effect); only the total is recorded (no split by date).",
          f"- K8: the swing study's {s.get('SW', {}).get('remarked_at_de_close', {}).get('real_exits_on_15oct', '?')} real exits "
          f"and {s.get('SW', {}).get('remarked_at_de_close', {}).get('forced_marks_15oct', '?')} forced marks on 15 Oct are "
          "re-marked at the 14 Oct close.",
          "- K16: the short-list window of a near-current source (SE before DE) ends at its own SE (clarified in the prereg "
          "before `run`).",
          "- K17: realised exits after a near-current source's SE are in no literal window; literal.csv columns after_se_n / "
          "after_se_sum show them.",
          "- Coverage (4.2) uses the listed data starts. Strategy-lab variants need WARM = 210 bars before their first "
          "signal: SL 1d variants (fixed 12 and top-30) first trade on 31 Jul 2022, top-30 4h and most satellites on "
          "1 Apr 2022, so some trailing windows of W = 6 / 12 dates until about Jul 2023 are only partly covered. The "
          "exploratory row 'coverage by first trade' (K20 c) shows the effect.",
          "- 9.1 blind replica: verify's blind_check is a self-check written by the same author; the independent replica "
          "is done separately and reported in the results doc."]
    L += ["", "## Forward evidence (1.3, lab trackers; the engine journal is quoted from the laptop)", ""]
    L += forward_evidence()
    L += ["", "## Report-only (1.2)", "", "UNL walk-forward diagnostic (no draws, >= 5 eligible):", ""]
    for n, o in res.get("unl_wf", {}).items():
        L.append(f"- {n}: S {fmt(o.get('S'))}, S_E {fmt(o.get('S_E'))}, dates {o.get('dates_used')}")
    L.append("- Weekly books (BK): out/books.csv (13/26/52 weeks to 2026-09-29, % per week).")
    L += ["", "## Literal windows (Part A)", "", f"Every variant: out/literal.csv ({len(lit)} rows)."]
    open(os.path.join(OUT, "report.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("report.md written:", len(L), "lines")


# =====================================================================================================================
# 9 verify: blind-check hooks, look-ahead mutations, null check
# =====================================================================================================================
def blind_check(tr, vm, D, W, rule):
    """An independent re-implementation from the trade table (pandas, no Panel): selection, S(D), S_E(D), S_all(D)."""
    vm = vm.copy()
    vm["variant_id"] = vm.variant_id.astype(str)
    gating = vm[~vm.report_only.astype(bool)].copy()
    t = tr[tr.variant_id.astype(str).isin(set(gating.variant_id))].copy()
    t["v"] = t.variant_id.astype(str)
    t["xd"], t["ed"] = t.exit_ts // DAY, t.entry_ts // DAY
    first = add_months(D, -W) + 1
    days = np.arange(first, D + 1)
    tw = t[(t.xd >= first) & (t.xd <= D) & ~t.forced]
    tw = tw.assign(wr=tw.w * tw.R)
    g = tw.groupby("v")
    n_eff, ssum = g.w.sum(), g.wr.sum()
    daily = tw.groupby(["v", "xd"]).wr.sum().unstack(fill_value=0.0).reindex(columns=days, fill_value=0.0)
    sd = daily.std(axis=1, ddof=1)
    tt = (daily.mean(axis=1) / sd * math.sqrt(len(days))).where(sd > 0, 0.0)
    gating["start"] = [dnum(x) for x in gating.data_start.astype(str)]
    gating = gating.set_index("variant_id")
    E = sorted(v for v in gating.index if gating.start[v] <= first and n_eff.get(v, 0.0) >= NMIN[W])
    if len(E) < MIN_ELIG:
        return None
    if rule == "P":
        sel = [v for v in E if ssum.get(v, 0.0) > 0]
    else:
        sel = sorted(E, key=lambda v: (-tt.get(v, 0.0), -ssum.get(v, 0.0), v))[:k_top(len(E))]
    hi_nom = add_months(D, 2)
    fw = {}
    tf = t[(t.exit_type.astype(str) != "seam_mark") & (t.ed > D)]
    for v, gg in tf.groupby("v"):
        hi = min(hi_nom, dnum(str(gating.se[v])))
        x = gg[gg.ed <= hi]
        if len(x):
            fw[v] = float((x.w * x.R).sum() / x.w.sum())
    mean = lambda vs: float(np.mean([fw[v] for v in vs if v in fw])) if any(v in fw for v in vs) else np.nan
    return dict(sel=sorted(sel), S_D=mean(sel), SE_D=mean(E), SA_D=mean(list(gating.index)), E=E)


def cmd_verify(a, P=None, tr=None, vm=None):
    t0 = time.time()
    if P is None:
        check_freeze()
        tr, vm, mtm, _ = load_inputs()
        P = Panel(tr, vm, mtm)
    out = dict(blind={}, mutation={}, null={})
    byd = pd.read_csv(os.path.join(OUT, "wf_byD.csv")) if os.path.exists(os.path.join(OUT, "wf_byD.csv")) else None
    # 1. blind-check hook: 3 dates (one per window, the middle date) + D* for all 6 combinations
    checks = [(rule, W, decision_dates(W)[len(decision_dates(W)) // 2]) for rule in RULES for W in WINDOWS if
              (rule == "P")] + [(rule, W, dnum(DSTAR)) for rule in RULES for W in WINDOWS]
    worst = 0.0
    for rule, W, D in checks:
        b = blind_check(tr, vm, D, W, rule)
        o, recs, _ = wf_combo(P, rule, W, P.gating, seed=None, n_draws=0, dates=[D])
        r = recs[0]
        key = f"{rule}{W}@{dstr(D)}"
        if b is None or r["skipped"]:
            out["blind"][key] = dict(skipped=True, both=(b is None) == r["skipped"])
            continue
        mine = sorted(P.vids[r["sel"]])
        dif = max(abs(b[k] - r[k]) if np.isfinite(b[k]) or np.isfinite(r[k]) else 0.0 for k in ("S_D", "SE_D", "SA_D"))
        worst = max(worst, dif)
        out["blind"][key] = dict(selection_equal=mine == b["sel"], k=len(mine), max_abs_diff=dif)
    out["blind_max_abs_diff"] = worst
    out["blind_pass"] = all(x.get("selection_equal", x.get("both", False)) for x in out["blind"].values()) and worst <= 1e-9
    print("blind:", out["blind_pass"], f"max diff {worst:.2e}", f"{time.time() - t0:.0f}s", flush=True)
    # 2. look-ahead mutations, every D of every window (via the full Panel path from the mutated trade table)
    Rr = tr.R.to_numpy(float)
    xd, ed = tr.exit_ts.to_numpy(np.int64) // DAY, tr.entry_ts.to_numpy(np.int64) // DAY
    all_d = sorted(set(d for W in WINDOWS for d in decision_dates(W)))
    if getattr(a, "quick", False):
        all_d = all_d[::6] + [dnum(DSTAR)]
    bad_sel, bad_fwd = [], []
    for D in all_d:
        P1 = Panel(tr, vm, None, R=np.where(xd > D, -Rr, Rr))
        for W in WINDOWS:
            if D not in decision_dates(W):
                continue
            for rule in RULES:
                e0, e1 = P.eligible(D, W, P.gating), P1.eligible(D, W, P1.gating)
                s0, s1 = select(rule, P.trailing(D, W), e0), select(rule, P1.trailing(D, W), e1)
                if not np.array_equal(s0, s1) or not np.array_equal(e0, e1):
                    bad_sel.append(f"{rule}{W}@{dstr(D)}")
        P2 = Panel(tr, vm, None, R=np.where(ed <= D, -Rr, Rr))
        f0, f2 = P.forward(D), P2.forward(D)
        if not (np.array_equal(np.isnan(f0["f"]), np.isnan(f2["f"])) and
                np.allclose(np.nan_to_num(f0["f"]), np.nan_to_num(f2["f"]), atol=1e-12, rtol=0)):
            bad_fwd.append(dstr(D))
    out["mutation"] = dict(dates=len(all_d), selection_changed=bad_sel, forward_changed=bad_fwd,
                           pass_=not bad_sel and not bad_fwd)
    print("mutation:", out["mutation"]["pass_"], f"{time.time() - t0:.0f}s", flush=True)
    # 3. null check: forward tuples shuffled within E(D, W) (one run, seed 20261218)
    rng = np.random.default_rng(20261218)
    for ri, rule in enumerate(RULES):
        for W in WINDOWS:
            Pn = NullPanel(P, W, rng)
            o, _, _ = wf_combo(Pn, rule, W, Pn.gating, seed=SEED_RULE + 10 * ri + W, n_draws=getattr(a, "draws", 200) or 200)
            out["null"][f"{rule}{W}"] = dict(S=o.get("S"), q95=o.get("q95"), p=o.get("p"))
    print("null p:", {k: round(v["p"], 3) if v["p"] == v["p"] else None for k, v in out["null"].items()}, flush=True)
    out["seconds"] = round(time.time() - t0, 1)
    jdump(out, os.path.join(OUT, "verify.json"))
    return out


class NullPanel:
    """A Panel view whose forward results are permuted within E(D, W) at each date (9.3 null check)."""

    def __init__(self, P, W, rng):
        self.P, self.W, self.rng = P, W, rng
        for k in ("nv", "vids", "family", "gating", "core", "source", "start", "se", "has_mtm", "report_only"):
            setattr(self, k, getattr(P, k))
        self._fwd = {}

    def trailing(self, D, W):
        return self.P.trailing(D, W)

    def eligible(self, D, W, pool):
        return self.P.eligible(D, W, pool)

    def forward(self, D):
        if D not in self._fwd:
            fw = {k: v.copy() for k, v in self.P.forward(D).items()}
            E = np.flatnonzero(self.P.eligible(D, self.W, self.P.gating))
            perm = E[self.rng.permutation(len(E))]
            for k in ("f", "s", "m", "n"):
                fw[k][E] = self.P.forward(D)[k][perm]
            self._fwd[D] = fw
        return self._fwd[D]


# =====================================================================================================================
# K20 nulls: EXPLORATORY calibrated checks, added after the freeze (review 18 Oct). Section 0.5: they cannot make a rule
# work; the frozen labels stay as computed by `run`. They tell the owner how far the frozen 'weak' label, the frozen
# random benchmark and the frozen luck check can be read as evidence.
# =====================================================================================================================
def null_stats(P):
    """The statistics the exploratory nulls compare, recomputed by the frozen code path (wf_combo without draws,
    survivors without permutations) on a Panel or a with_R view: S and S - S_E per combination, survivors per window."""
    out, recsP = {}, {}
    for rule in RULES:
        for W in WINDOWS:
            o, recs, _ = wf_combo(P, rule, W, P.gating, seed=None, n_draws=0)
            out[f"{rule}{W}"] = float(o["S"] - o["S_E"])
            out[f"{rule}{W}_S"] = float(o["S"])
            if rule == "P":
                recsP[W] = recs
    for W in WINDOWS:
        recs = recsP[W]
        d_rec = next((r for r in recs if r["D"] == DSTAR), None)
        out[f"surv{W}"] = int(survivors(P, W, part_a(P, W, lite=True), recs, d_rec)["survivors"])
    return out


def signflip_setup(P, unit):
    """K20 (a): per-row deviation R - mu_v (mu_v = w-weighted mean over the variant's realised rows) and each row's
    cluster: unit 'day' = its UTC entry day (one sign for every variant), 'group' = (signal group, entry day)."""
    r = P._rows
    vi, R, w = r["vi"], r["R"], r["w"]
    okv = vi >= 0
    vv = np.where(okv, vi, 0)
    m = okv & r["real"]
    num = np.bincount(vi[m], weights=(w * R)[m], minlength=P.nv)
    den = np.bincount(vi[m], weights=w[m], minlength=P.nv)
    mu = np.where(den > 0, num / np.where(den > 0, den, 1.0), 0.0)
    dev = np.where(okv, R - mu[vv], R)
    if unit == "day":
        key = r["ed"].astype(np.int64)
    elif unit == "group":
        gcode = pd.factorize(pd.Series(P.group))[0].astype(np.int64)
        key = np.where(okv, gcode[vv], -1) * 1_000_000 + r["ed"].astype(np.int64)
    else:
        raise ValueError(unit)
    _, inv = np.unique(key, return_inverse=True)
    return dev, inv.ravel(), int(inv.max()) + 1


def summarise_null(obs, null):
    out = {}
    for k, o in obs.items():
        x = np.asarray(null[k], float)
        v = x[np.isfinite(x)]
        fin = np.isfinite(o) and len(v) > 0
        out[k] = dict(obs=o, reps=int(len(v)), null_mean=float(v.mean()) if len(v) else np.nan,
                      null_q95=float(np.percentile(v, 95)) if len(v) else np.nan,
                      p=float((1 + np.sum(v >= o)) / (1 + len(v))) if fin else np.nan)
    return out


def signflip_null(P, unit, reps, seed, obs, log_every=20):
    """K20 (a): reps replicas of R* = s x (R - mu_v), s = +-1 per cluster (rng.choice([-1, 1], clusters) per replica)."""
    dev, inv, nk = signflip_setup(P, unit)
    rng = np.random.default_rng(seed)
    null = {k: np.full(reps, np.nan) for k in obs}
    t0 = time.time()
    for b in range(reps):
        s = rng.choice(np.array([-1.0, 1.0]), nk)
        st = null_stats(P.with_R(s[inv] * dev))
        for k in obs:
            null[k][b] = st[k]
        if (b + 1) % log_every == 0:
            print(f"signflip {unit}: {b + 1}/{reps} replicas, {time.time() - t0:.0f}s", flush=True)
    out = summarise_null(obs, null)
    out["_meta"] = dict(unit=unit, seed=seed, clusters=nk, reps=reps, seconds=round(time.time() - t0, 1))
    return out


def persistent_draws(P, recs, seed, n_draws=N_DRAWS):
    """K20 (b): a persistent random rule. Per draw one random score per signal group (ties by a per-variant score); at
    every date of S the top k_D of E(D, W) by that score; S_b as for the rule (mean over dates of the mean f_v)."""
    rng = np.random.default_rng(seed)
    gcode = pd.factorize(pd.Series(P.group))[0]
    ng = int(gcode.max()) + 1
    used = [r for r in recs if not r["skipped"] and np.isfinite(r.get("S_D", np.nan))]
    fw = [(r["E"], r["k"], P.forward(r["d"])) for r in used]
    S_b = np.full(n_draws, np.nan)
    for b in range(n_draws):
        sg, sv = rng.random(ng)[gcode], rng.random(P.nv)
        vals = []
        for E, k, f in fw:
            pick = E[np.lexsort((-sv[E], -sg[E]))[:k]]
            ok = pick[f["n"][pick] > 0]
            if len(ok):
                vals.append(float(np.mean(f["f"][ok])))
        if vals:
            S_b[b] = float(np.mean(vals))
    return S_b


def first_entry_start(P):
    """K20 (c): max(listed data start, the variant's first entry day); known at any D on or after that day."""
    r = P._rows
    m = (r["vi"] >= 0) & r["fwd"]
    first = pd.Series(r["ed"][m]).groupby(r["vi"][m]).min()
    fe = np.array(P.start, np.int64).copy()
    fe[first.index.to_numpy()] = np.maximum(fe[first.index.to_numpy()], first.to_numpy(np.int64))
    return fe


def cmd_nulls(a, P=None, reps=None, n_draws=N_DRAWS):
    """K20: the exploratory checks; writes out/nulls.json (report.md reads it)."""
    t0 = time.time()
    reps = (getattr(a, "reps", None) or NULL_REPS) if reps is None else reps
    if P is None:
        check_freeze()
        tr, vm, _, _ = load_inputs()
        P = Panel(tr, vm, None, keep_rows=True)
        del tr
    os.makedirs(OUT, exist_ok=True)
    out = dict(made_utc=time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), code_sha256=sha256_file(os.path.abspath(__file__)),
               manifest_sha256=FROZEN_MANIFEST_SHA256, exploratory=True, reps=reps,
               note="EXPLORATORY (added after the freeze, review 18 Oct; section 0.5): cannot make a rule work")
    obs = null_stats(P)
    out["observed"] = obs
    rp = os.path.join(OUT, "results.json")
    if os.path.exists(rp):                                # the observed statistics must equal `run`'s
        res = json.load(open(rp))
        d = [abs((o["S"] - o["S_E"]) - obs[n]) for n, o in res["combos"].items()
             if o["S"] is not None and np.isfinite(o["S"] - o["S_E"])]
        d += [abs(res["survivors"][str(W)]["survivors"] - obs[f"surv{W}"]) for W in WINDOWS]
        out["observed_vs_results_max_abs_diff"] = float(max(d)) if d else None
    print("observed:", json.dumps({k: round(v, 4) if isinstance(v, float) else v for k, v in obs.items()}), flush=True)
    for unit in ("day", "group"):
        out[f"signflip_{unit}"] = signflip_null(P, unit, reps, SEED_NULL[unit], obs)
        print(f"signflip {unit} p:", {k: round(v["p"], 4) for k, v in out[f"signflip_{unit}"].items() if k[0] != "_"},
              f"{time.time() - t0:.0f}s", flush=True)
    pers, cov = {}, {}
    for ri, rule in enumerate(RULES):
        for W in WINDOWS:
            name = f"{rule}{W}"
            o, recs, _ = wf_combo(P, rule, W, P.gating, seed=None, n_draws=0)
            Sb = persistent_draws(P, recs, SEED_RULE + 10 * ri + W + SEED_PERS, n_draws)
            v = Sb[np.isfinite(Sb)]
            pers[name] = dict(S=o["S"], q95=float(np.percentile(v, 95)) if len(v) else np.nan,
                              median=float(np.median(v)) if len(v) else np.nan,
                              p=float((1 + np.sum(v >= o["S"])) / (1 + len(v))) if len(v) and np.isfinite(o["S"]) else np.nan,
                              draws=int(len(v)))
    out["persistent_random"] = pers
    print("persistent random p:", {k: round(v["p"], 4) for k, v in pers.items()}, f"{time.time() - t0:.0f}s", flush=True)
    Pc = P.with_start(first_entry_start(P))
    out["coverage_first_trade_changed_variants"] = int((Pc.start != P.start).sum())
    for ri, rule in enumerate(RULES):
        for W in WINDOWS:
            o, _, _ = wf_combo(Pc, rule, W, Pc.gating, seed=SEED_RULE + 10 * ri + W, n_draws=n_draws)
            cov[f"{rule}{W}"] = {k: o.get(k) for k in ("S", "S_E", "S_all", "q95", "p", "S_Dstar", "dates_used")}
    out["coverage_first_trade"] = cov
    out["seconds"] = round(time.time() - t0, 1)
    jdump(out, os.path.join(OUT, "nulls.json"))
    print("nulls.json written", f"{out['seconds']:.0f}s", flush=True)
    return out


# =====================================================================================================================
# 0.3 freeze
# =====================================================================================================================
def cmd_freeze(a):
    mp = os.path.join(DATA, "manifest.json")
    sha = sha256_file(mp)
    man = json.load(open(mp))
    L = [f"- manifest.json sha256: `{sha}`", "- per source (variants, rows, forced rows, removed variants, data start, SE):", ""]
    L += ["| source | variants | rows | forced rows | removed | data start | SE | entries | exits |", "|---|---|---|---|---|---|---|---|---|"]
    for s, v in man["per_source"].items():
        L.append(f"| {s} | {v['variants']} | {v['rows']} | {v['forced_rows']} | {len(v['removed_variants'])} | "
                 f"{', '.join(v['data_start'])} | {v['se']} | {v['entry_range'][0][:10]} .. {v['entry_range'][1][:10]} | "
                 f"{v['exit_range'][0][:10]} .. {v['exit_range'][1][:10]} |")
    b = man["books"]
    L.append(f"| BK (books.parquet) | {b['variants']} | {b['rows']} | - | - | 2022-03 | 2026-09-29 | - | "
             f"{b['exit_range'][0][:10]} .. {b['exit_range'][1][:10]} |")
    print("\n".join(L))
    print("\nfiles:", json.dumps(man["files"]))
    if a.write:
        p = os.path.abspath(a.write)
        txt = open(p, encoding="utf-8").read()
        new = re.sub(r"^FROZEN_MANIFEST_SHA256 = .*$", f'FROZEN_MANIFEST_SHA256 = "{sha}"                 '
                     f'# set at the freeze (section 0.3); `run` refuses unless it matches', txt, count=1, flags=re.M)
        open(p, "w", encoding="utf-8", newline="\n").write(new)
        print("patched", p, "sha256 now", sha256_file(p))


# =====================================================================================================================
def main(argv=None):
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("sldump")
    s.add_argument("--only", nargs="*")
    s = sp.add_parser("satellites")
    s.add_argument("--only", nargs="*")
    s.add_argument("--phases", nargs="*", default=["repro", "de"])
    sp.add_parser("load")
    s = sp.add_parser("freeze")
    s.add_argument("--write", help="path of recent_lab.py whose FROZEN_MANIFEST_SHA256 line is patched")
    sp.add_parser("run")
    s = sp.add_parser("nulls")
    s.add_argument("--reps", type=int, default=NULL_REPS, help="sign-flip replicas per unit (K20, exploratory)")
    sp.add_parser("report")
    s = sp.add_parser("verify")
    s.add_argument("--quick", action="store_true", help="mutation tests on every 6th date only (smoke run)")
    s.add_argument("--draws", type=int, default=200, help="random draws in the null check")
    a = ap.parse_args(argv)
    {"sldump": cmd_sldump, "satellites": cmd_satellites, "load": cmd_load, "freeze": cmd_freeze, "run": cmd_run,
     "nulls": cmd_nulls, "report": cmd_report, "verify": cmd_verify}[a.cmd](a)


if __name__ == "__main__":
    main()
