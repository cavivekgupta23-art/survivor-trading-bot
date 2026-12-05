"""Swing-trading backtest (owner request 17 Oct 2026). The spec is docs/research/2026-10-17_swing_prereg.md; section numbers
below (§) refer to it. Research only, on the lab VM (survivor-lab, /opt/lab/research/swing17): public Binance data only, no
keys, no orders, nothing on the laptop.

    python swing_lab.py fetch                      §5, §11: spot 1d klines (universe A + B), perp fallback, funding, ranking
    python swing_lab.py regimes                    §7: writes data/states.csv and prints its SHA-256 (freeze step 2)
    python swing_lab.py run --states-sha256 HEX    §8-§9: every cell, controls, PASS/WATCH, walk-forward (after commit 2 only)
    python swing_lab.py report [--commit1 H --commit2 H]   §10: tables, equity PNGs, auto summary
    python swing_lab.py causality [--cuts 20]      §11 check 2 on the real data (after commit 2 only)

FREEZE (§0): `run` and `causality` refuse to start unless FROZEN_STATES_SHA256 (a constant in this file, set at commit 2 to
the hash written in the prereg appendix) is set, equals the SHA-256 of data/states.csv and equals --states-sha256; when the
prereg file is found (SWING_PREREG, ../docs/research/ or next to this file) its appendix line must hold the same hash.
run_meta.json, causality.txt and the report record sha256(swing_lab.py), so a run can be tied to the commit-2 code. Nothing
in §2-§9 may change after a result is seen; a bug fix keeps the rule text.

Implementation choices where the text leaves room (each is a coding decision that keeps the rule text; listed in the report;
I1-I3, I8 and I12-I14 are written into the prereg appendix at commit 2 so the §11.3 blind replicator uses the same readings):
  I1  A stop-entry bar that also touches the stop exits AT THE STOP price (x (1 - 2 s_c)), stamped 12:00:00, even when O_e was
      beyond the stop: the stop rests from the fill on (§2.5 item 3), and O_e traded before the position existed, so the
      "open already beyond the stop" clause of §2.5 and min(O, stop) of §2.6 apply to resting stops at an open only. A
      market-entry bar (fill at O_e) uses min(O_e, stop) as written.
  I2  A fill AT the open (market entry, stop entry gapped through its level, stop or target gapped at the open) is stamped
      00:00:00; a fill inside the bar 12:00:00; a forced close 23:59:59 (§2.6). "Stop entry, stop, target" in §2.6 name the
      fills that are intrabar when not gapped.
  I3  Funding: the settlement grid is 00:00/08:00/16:00 UTC (§2.6) PLUS every real settlement in the coin's perp history
      (several coins ran 1h/2h/4h intervals: SOL, ICX, ZIL, LRC, GTC, CVC), i.e. "real perp funding" (§2.6, §6); a grid time
      with no real rate uses the default (long pays 0.01%, short 0).
  I4  Every signal needs ATR14_s usable (bar >= 100), so the N/P/A variants take identical entries and the control can scale
      the stop in ATR units (§4, §8.3). "365 bars of history" (S01, S02-ATH) = bars 0..s inclusive >= 365.
  I5  The main window and the BTC/ETH extension are separate simulations (a 2021 position never blocks a 2022 signal).
  I6  S04 arming and S09 patterns are consumed by their first (live) trigger bar whether or not the trade is taken; two S09
      patterns triggering on the same bar and side: the one with the later i2 sets the stop and target.
  I7  Within a bar several scheduled exits at the same open are one market exit; label priority signal/trail > bailout > time.
  I8  Cost stress (§6, PASS check 5): fees and slippage x 2; funding x 2 where it is a COST to the position and x 1 where it is
      income (per leg: long Fund > 0, short Fund < 0 is a cost), so the stress is never easier than the base case.
  I9  Control draws: for each rule variant, all its trades (main sim of the 20 coins, then the BTC/ETH extension; coin order of
      COINS, then S01 lookback, then signal bar) get one draw per seed j = 1..1000 (default_rng(j).integers(0, n_eligible));
      every cell and window uses the subset of those draws that belongs to its trades.
  I10 Daily t: the day series runs from the window start to max(window end, last exit of the window's trades), zero-filled.
  I11 Causality harness (§11 check 2): the full series is built first (data end, LUNA cut, last live bar), then truncated.
  I12 Undefined values (§2.2): a signal is taken only on a bar where every value its rule references is defined, also when
      the rule is an OR (S03 filter (a) needs C_{m-126}, so S03 signals start at bar 137); signal and the §8.3 control's
      "defined" mask are the same set.
  I13 §7.3 cap: a universe-A cell that meets all 7 PASS checks is capped when it works in only one state. A state "works"
      when the cell's main-window trades with that signal-bar state have n_eff >= 10 and mean R > 0. The cell must work in
      >= 2 TREND states (BULL, BEAR) AND >= 2 TREND x VOL states; otherwise it is WATCH if the §8.7 checks hold, else FAIL,
      with "7.3" in the failed column.
  I14 Calendar holes (§2.1, §2.5): more than HOLE_DAYS = 7 missing days inside a series is a delisting and relisting
      (CVC 2022-12-10..2023-05-11). A position open at the last bar before the hole is closed at its C x (1 -/+ 2 s_c),
      23:59:59, flagged forced (hole); no signal is taken on that bar (its entry would fall across the hole); the control
      treats the bar the same way (forced close; not drawn as r). Shorter gaps (GTC: 3 and 2 days) are not holes; bars are
      counted by index (§2.2 "bars"), and S10 weeks are calendar weeks (a week without its Sunday bar completes before the
      next bar's open, so its slope exit runs at that open).
"""
import os, sys, io, re, json, math, time, zipfile, hashlib, argparse, datetime as dt
from types import SimpleNamespace
import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view as swv

try:
    from numba import njit, prange
    HAVE_NUMBA = True
except ImportError:                                          # pragma: no cover - laptop without numba: slow pure Python
    HAVE_NUMBA = False

    def njit(*a, **k):
        if a and callable(a[0]):
            return a[0]
        return lambda f: f
    prange = range

np.seterr(all="ignore")

BASE = os.environ.get("SWING_BASE", "/opt/lab/research/swing17")
DATA = os.path.join(BASE, "data")
OUT = os.path.join(BASE, "out")
REG = os.environ.get("SWING_REG", "/opt/lab/research/regimes")
DAY_S = 86400
DAY_MS = 86_400_000


def dnum(s):
    """'YYYY-MM-DD' -> days since 1970-01-01 (UTC)"""
    return int(np.datetime64(s, "D").astype(np.int64))


def dstr(d):
    return str(np.datetime64(int(d), "D"))


# ---------------------------------------------------------------- frozen constants (§2, §5, §6, §7, §8, §9)
DATA_END = dnum("2026-10-15")
MAIN = (dnum("2022-01-01"), dnum("2026-10-14"))
DESIGN = (dnum("2022-01-01"), dnum("2024-12-31"))
HOLDOUT = (dnum("2025-01-01"), dnum("2026-10-14"))
EXT = (dnum("2018-04-01"), dnum("2021-12-31"))
LUNA_END = dnum("2022-05-13")
SPOT_COVER = dnum("2021-01-01")                              # §5.3 fallback test
FEE = 0.0005
FUND_DEFAULT = 0.0001
BURN = 99                                                    # Wilder indicators usable from the 100th bar (index 99)
T_BAR = 4.13                                                 # sqrt(2 ln 5044) = 4.129, written as 4.13 in §9
N_TESTS = 5044
RISK, ACCOUNT, LEV = 0.005, 175.0, 3
BIG = 3.0
N_SETS = 1000
HOLE_DAYS = 7                                                # I14: more missing calendar days than this = delisting hole
CAP_MIN_N = 10                                               # I13: a state counts for the §7.3 cap with n_eff >= 10
PREREG_NAME = "2026-10-17_swing_prereg.md"
# §0 step 3 (commit 2): the states.csv SHA-256 written in the prereg appendix. Empty = commit 2 has not happened: no setup
# may run on real data, so `run` and `causality` refuse.
FROZEN_STATES_SHA256 = "ba0ab44eabc0301dd716400287bd71f79281138e3c3710330ef2073067c6d34e"

# coin, class, rank (§5.1 / §5.2), universes
COINS = [("BTC", "LARGE", 1, "AB"), ("ETH", "LARGE", 2, "AB"), ("LUNA", "LARGE", 3, "A"), ("SOL", "LARGE", 6, "A"),
         ("XRP", "LARGE", 12, "AB"), ("BNB", "LARGE", 13, "A"), ("DOGE", "MID", 15, "A"), ("LINK", "MID", 20, "A"),
         ("AAVE", "MID", 34, "A"), ("ICX", "LOW", 60, "AB"), ("WAVES", "LOW", 66, "A"), ("ZIL", "LOW", 90, "A"),
         ("LRC", "MID", 24, "B"), ("GTC", "MID", 36, "B"), ("ZEC", "MID", 48, "B"), ("HBAR", "LOW", 72, "B"),
         ("SRM", "LOW", 84, "B"), ("CELO", "LOW", 96, "B"), ("ARPA", "LOW", 108, "B"), ("CVC", "LOW", 120, "B")]
COIN_INFO = {c: dict(cls=k, rank=r, uni=u, order=i) for i, (c, k, r, u) in enumerate(COINS)}
EXT_COINS = ("BTC", "ETH")
COLLAPSED = ("LUNA", "WAVES")                               # §5.1 hindsight tag (plus the ICX perp), reporting cut only


def class_slip(coin, cls):
    if coin in ("BTC", "ETH"):
        return 0.0002
    return {"LARGE": 0.0004, "MID": 0.0006, "LOW": 0.0010}[cls]


ERAS_MAIN = [("A", "2022-01-01", "2023-01-12"), ("B", "2023-01-13", "2024-01-10"), ("C", "2024-01-11", "2024-11-05"),
             ("D", "2024-11-06", "2025-10-09"), ("E", "2025-10-10", "2026-10-15")]
ERAS_EXT = [("X1", "2018-04-01", "2018-12-15"), ("X2", "2018-12-16", "2020-03-12"), ("X3", "2020-03-13", "2021-11-10"),
            ("X4", "2021-11-11", "2021-12-31")]
ERA_E0 = dnum("2025-10-10")

SETUPS = {  # §3: parameter values, side modes, entry type, max hold H (exit at O_{e+H})
    "S01": dict(params=["ens"], modes=["LONG"], kind="market", hold=365),
    "S02": dict(params=["52w", "ATH"], modes=["LONG"], kind="market", hold=180),
    "S03": dict(params=["k10", "k20"], modes=["LONG"], kind="market", hold=60),
    "S04": dict(params=["r50in3", "r100in5"], modes=["SHORT"], kind="market", hold=10),
    "S05": dict(params=["EMA20", "SMA20"], modes=["LONG", "SHORT", "BOTH"], kind="stop", hold=15),
    "S06": dict(params=["ch20"], modes=["LONG", "SHORT", "BOTH"], kind="stop", hold=5),
    "S07": dict(params=["N3", "N8"], modes=["LONG", "SHORT", "BOTH"], kind="stop", hold=10),
    "S08": dict(params=["NR7", "IDNR4"], modes=["LONG", "SHORT", "BOTH"], kind="stop", hold=5),
    "S09": dict(params=["tau1.5", "tau3.0"], modes=["LONG", "SHORT", "BOTH"], kind="market", hold=40),
    "S10": dict(params=["ts"], modes=["LONG", "SHORT", "BOTH"], kind="stop", hold=60),
}
STOPS = ("N", "P", "A")
S01_L = (5, 10, 20, 30, 60, 90, 150, 250, 360)
SLICES = ("ALL", "LARGE", "MID", "LOW")
WINDOWS = ("design", "holdout", "main", "ext")
# fund = multiplier on funding that is a cost to the position, fund_inc = on funding income (I8)
COSTS = {"base": dict(fee=FEE, slip=1.0, fund=1.0, fund_inc=1.0), "stress": dict(fee=2 * FEE, slip=2.0, fund=2.0, fund_inc=1.0),
         "spot": dict(fee=0.0010, slip=1.0, fund=0.0, fund_inc=0.0)}


def rules():
    """the 111 rule variants of §9, in a fixed order"""
    out = []
    for s, cfg in SETUPS.items():
        for p in cfg["params"]:
            for v in STOPS:
                for m in cfg["modes"]:
                    out.append((s, p, v, m))
    return out


def rule_id(setup, param, stop, mode):
    return f"{setup}|{param}|{stop}|{mode}"


# ---------------------------------------------------------------- numeric helpers (§2.2)
def roll(x, n, fn):
    """out[t] = fn(x[t-n+1 .. t]); NaN where the window starts before bar 0"""
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    if 0 < n <= len(x):
        out[n - 1:] = fn(swv(x, n), axis=1)
    return out


def lag(x, k):
    """out[t] = x[t-k] (k > 0: past, k < 0: future)"""
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    if k == 0:
        return x.copy()
    if 0 < k < len(x):
        out[k:] = x[:len(x) - k]
    elif -len(x) < k < 0:
        out[:k] = x[-k:]
    return out


def sma(x, n):
    return roll(x, n, np.mean)


def ema(x, n):
    """alpha 2/(n+1), seeded with the SMA of the first n defined values at the n-th one"""
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    ok = np.flatnonzero(np.isfinite(x))
    if not len(ok):
        return out
    f = ok[0]
    if f + n - 1 >= len(x):
        return out
    a = 2.0 / (n + 1)
    out[f + n - 1] = x[f:f + n].mean()
    for t in range(f + n, len(x)):
        out[t] = a * x[t] + (1 - a) * out[t - 1]
    return out


def wilder_atr(H, L, C, n=14):
    """TR_t (t >= 1); first ATR = mean of the first n TR values (at bar n); then (13 ATR + TR) / 14"""
    N = len(C)
    tr = np.full(N, np.nan)
    if N > 1:
        tr[1:] = np.maximum(H[1:] - L[1:], np.maximum(np.abs(H[1:] - C[:-1]), np.abs(L[1:] - C[:-1])))
    atr = np.full(N, np.nan)
    if N > n:
        atr[n] = tr[1:n + 1].mean()
        for t in range(n + 1, N):
            atr[t] = ((n - 1) * atr[t - 1] + tr[t]) / n
    return atr, tr


def wilder_dmi(H, L, C, n=14):
    """+DI, -DI, ADX (Wilder): sums S_t = S_{t-1} - S_{t-1}/n + x_t seeded with the sum of the first n values"""
    N = len(C)
    pdi = np.full(N, np.nan); mdi = np.full(N, np.nan); adx = np.full(N, np.nan)
    if N <= 2 * n:
        return pdi, mdi, adx
    _, tr = wilder_atr(H, L, C, n)
    up = np.full(N, np.nan); dn = np.full(N, np.nan)
    up[1:] = H[1:] - H[:-1]
    dn[1:] = L[:-1] - L[1:]
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    pdm[0] = mdm[0] = np.nan
    st, sp, sm = tr[1:n + 1].sum(), pdm[1:n + 1].sum(), mdm[1:n + 1].sum()
    dx = np.full(N, np.nan)
    for t in range(n, N):
        if t > n:
            st = st - st / n + tr[t]
            sp = sp - sp / n + pdm[t]
            sm = sm - sm / n + mdm[t]
        if st > 0:
            pdi[t] = 100.0 * sp / st
            mdi[t] = 100.0 * sm / st
            den = pdi[t] + mdi[t]
            dx[t] = 100.0 * abs(pdi[t] - mdi[t]) / den if den > 0 else 0.0
    if np.isfinite(dx[n:2 * n]).all():
        adx[2 * n - 1] = dx[n:2 * n].mean()
        for t in range(2 * n, N):
            adx[t] = ((n - 1) * adx[t - 1] + dx[t]) / n
    return pdi, mdi, adx


# ---------------------------------------------------------------- coin data (§2.1)
class Coin:
    """one coin's daily series after the §2.1 cuts, its indicators and its funding table (§2.6)"""

    def __init__(self, name, day, O, H, L, C, V, Q, cls=None, slip=None, fund=None, source="spot", cut_day=None,
                 data_end=DATA_END):
        info = COIN_INFO.get(name, {})
        self.name = name
        self.cls = cls or info.get("cls", "LOW")
        self.slip = class_slip(name, self.cls) if slip is None else slip
        self.source = source
        day = np.asarray(day, np.int64)
        keep = day <= data_end
        if name == "LUNA":
            keep &= day <= LUNA_END                          # old Terra only; Terra 2.0 shares the ticker from 2022-05-31
        arr = [np.asarray(a, float)[keep] for a in (O, H, L, C, V, Q)]
        day = day[keep]
        live = (arr[4] > 0) & (arr[1] > arr[2])
        nl = np.flatnonzero(live)
        end = nl[-1] + 1 if len(nl) else 0                   # the series ends at its last live bar (§2.1)
        if cut_day is not None:                              # causality harness (I11): truncate after the full-series cuts
            end = min(end, int(np.searchsorted(day, cut_day, side="right")))
        self.day = day[:end]
        self.O, self.H, self.L, self.C, self.V, self.Q = [a[:end] for a in arr]
        self.live = live[:end]
        self.n = end
        self.last = end - 1
        # I14: bar i is the last bar before a delisting hole (more than HOLE_DAYS missing calendar days before bar i+1)
        self.hole_after = np.r_[np.diff(self.day) - 1 > HOLE_DAYS, False] if end else np.zeros(0, bool)
        self.ind = {}
        self.fund_df = fund
        self._fund = None

    # -- indicators, computed once
    def get(self, key):
        if key in self.ind:
            return self.ind[key]
        C, H, L = self.C, self.H, self.L
        if key.startswith("sma"):
            v = sma(C, int(key[3:]))
        elif key == "ema20":
            v = ema(C, 20)
        elif key in ("atr", "tr"):
            a, t = wilder_atr(H, L, C)
            self.ind["atr"], self.ind["tr"] = a, t
            return self.ind[key]
        elif key == "atr_u":
            v = self.get("atr").copy()
            v[:BURN] = np.nan
        elif key in ("pdi", "mdi", "adx"):
            p, m, a = wilder_dmi(H, L, C)
            for k_, x in (("pdi", p), ("mdi", m), ("adx", a)):
                x = x.copy(); x[:BURN] = np.nan
                self.ind[k_] = x
            return self.ind[key]
        elif key == "fi2":
            fi = np.full(self.n, np.nan)
            fi[1:] = (C[1:] - C[:-1]) * self.V[1:]
            v = ema(fi, 2)
        elif key == "weekly":
            v = weekly(self)
        else:
            raise KeyError(key)
        self.ind[key] = v
        return v

    # -- funding (§2.6, I3)
    def funding_table(self):
        if self._fund is not None:
            return self._fund
        d0, d1 = int(self.day[0]), int(self.day[-1])
        grid = (np.arange(d0, d1 + 1, dtype=np.int64)[:, None] * DAY_S + np.array([0, 28800, 57600])[None, :]).ravel()
        f = self.fund_df
        if f is not None and len(f):
            rt = np.asarray(f["ts"], np.int64); rr = np.asarray(f["rate"], float)
            ok = (rt >= d0 * DAY_S) & (rt < (d1 + 1) * DAY_S) & np.isfinite(rr)
            rt, rr = rt[ok], rr[ok]
            o = np.argsort(rt, kind="stable"); rt, rr = rt[o], rr[o]
            u, iu = np.unique(rt, return_index=True); rt, rr = u, rr[iu]
        else:
            rt, rr = np.zeros(0, np.int64), np.zeros(0)
        taus = np.union1d(grid, rt)
        rate = np.full(len(taus), np.nan)
        if len(rt):
            rate[np.searchsorted(taus, rt)] = rr
        cal = np.arange(d0, d1 + 1)                            # O of the UTC day containing tau, last known O on a gap day
        pos = np.searchsorted(self.day, cal, side="right") - 1
        o_cal = self.O[np.maximum(pos, 0)]
        oday = o_cal[(taus // DAY_S - d0).astype(np.int64)]
        has = np.isfinite(rate)
        lp = np.where(has, rate, FUND_DEFAULT) * oday
        sr = np.where(has, rate, 0.0) * oday
        self._fund = (taus, np.r_[0.0, np.cumsum(lp)], np.r_[0.0, np.cumsum(sr)], has)
        return self._fund

    def fund(self, t0, t1, side):
        """funding per unit charged for t0 < tau <= t1: amount paid by a long (side +1) / received by a short (side -1)"""
        taus, cl, cs, _ = self.funding_table()
        i0 = np.searchsorted(taus, t0, side="right"); i1 = np.searchsorted(taus, t1, side="right")
        return float((cl[i1] - cl[i0]) if side > 0 else (cs[i1] - cs[i0]))


def weekly(cn):
    """Monday-Sunday weeks (UTC). Weekly close = C of the week's last bar (Sunday's C when present). A week is known at the close
    of its Sunday bar (or of the first bar of a later week when its Sunday bar is missing); the incomplete last week has no close.
    Returns per bar: up/down/defined of EMA13w[W] vs EMA13w[W-1] for the last week W completed at or before the close of the
    bar (the entry screen), and the two exit arrays of §3 S10 ("when a week completes ... exit at the next open"):
      ends[u]  = slope of the week whose Sunday bar is u: it completes at the close of u, so the exit runs at O_{u+1};
      opens[u] = slope of a week WITHOUT a Sunday bar whose last bar is u-1: it completed (Sunday 23:59:59) before O_u, so the
                 exit runs at O_u itself (e.g. GTC 2022-02-26..28 missing: the week ends at Fri 02-25, exit at O of Tue 03-01)."""
    day = cn.day
    wk = (day + 3) // 7
    dow = (day + 3) % 7                                       # Monday 0 .. Sunday 6
    n = cn.n
    last_of_week = np.r_[wk[1:] != wk[:-1], True] if n else np.zeros(0, bool)
    idx = np.flatnonzero(last_of_week)
    known = []
    for i in idx:
        if dow[i] == 6:
            known.append(i)
        elif i < n - 1:
            known.append(i + 1)
        else:
            known.append(-1)                                  # incomplete week at the series end
    known = np.array(known, np.int64)
    good = known >= 0
    idx, known = idx[good], known[good]
    ew = ema(cn.C[idx], 13)
    slope = np.full(len(idx), np.nan)
    slope[1:] = np.sign(ew[1:] - ew[:-1])
    slope[~(np.isfinite(ew) & np.isfinite(lag(ew, 1)))] = np.nan
    wpos = np.searchsorted(known, np.arange(n), side="right") - 1   # last week known at or before bar s
    sl_bar = np.where(wpos >= 0, slope[np.maximum(wpos, 0)], np.nan)
    sun = dow[idx] == 6
    ends = np.full(n, np.nan)                                 # Sunday week: known at the close of its Sunday bar u
    ends[idx[sun]] = slope[sun]
    opens = np.full(n, np.nan)                                # week without its Sunday bar: completed before O_{i+1}
    opens[known[~sun]] = slope[~sun]
    return dict(up=sl_bar > 0, down=sl_bar < 0, defined=np.isfinite(sl_bar), ends=ends, opens=opens)


# ---------------------------------------------------------------- signals (§3)
def btc_up_on(btc, days):
    """BTC SMA10 > SMA20 on each given date (S03 filter e)"""
    up = btc.get("sma10") > btc.get("sma20")
    pos = np.searchsorted(btc.day, days)
    pos = np.minimum(pos, btc.n - 1)
    return (btc.day[pos] == days) & up[pos]


def swing_points(H, L):
    """§3 S09: swing low at i: L_i < min(L_{i-5..i-1}) and L_i <= min(L_{i+1..i+5}); swing high mirrored; needs i+5 <= last"""
    lmin_l = lag(roll(L, 5, np.min), 1); lmin_r = lag(roll(L, 5, np.min), -5)
    hmax_l = lag(roll(H, 5, np.max), 1); hmax_r = lag(roll(H, 5, np.max), -5)
    lows = np.flatnonzero((L < lmin_l) & (L <= lmin_r))
    highs = np.flatnonzero((H > hmax_l) & (H >= hmax_r))
    return lows, highs


def make_sig(cn, setup, param, btc=None, L=None):
    """signal arrays for one coin and (setup, param[, S01 lookback]); data up to each bar s only"""
    n = cn.n
    O, H, Lo, C, Q = cn.O, cn.H, cn.L, cn.C, cn.Q
    idx = np.arange(n)
    atr_u = cn.get("atr_u")
    z = np.zeros(n, bool)
    nan = np.full(n, np.nan)
    g = SimpleNamespace(setup=setup, param=param, L=L or 0, kind=SETUPS[setup]["kind"], long=z.copy(), short=z.copy(),
                        xl=nan, xs=nan, nl=nan, ns=nan, tl=nan, ts=nan, M=None, defined=np.isfinite(atr_u))
    if setup == "S01":
        maxprev = lag(roll(C, L, np.max), 1)
        medq = roll(Q, 30, np.median)
        g.long = (idx >= 364) & (medq >= 2_000_000) & (C > maxprev)
        g.M = (roll(C, L, np.max) + roll(C, L, np.min)) / 2.0
        g.nl = g.M
        g.defined = (idx >= 364) & np.isfinite(atr_u)
    elif setup == "S02":
        if param == "52w":
            X = lag(roll(H, 365, np.max), 1)
            hist = idx >= 365
        else:
            X = lag(np.maximum.accumulate(H), 1)
            hist = idx >= 364
        s50, s150, s200 = cn.get("sma50"), cn.get("sma150"), cn.get("sma200")
        tt = ((C > s150) & (C > s200) & (s150 > s200) & (s200 > lag(s200, 30)) & (s50 > s150) & (C > s50)
              & (C >= 1.30 * roll(Lo, 365, np.min)))
        trig = (X < C) & (C <= 1.05 * X) & (Q >= 1.5 * lag(roll(Q, 50, np.mean), 1))
        g.long = hist & tt & trig
        g.nl = roll(Lo, 10, np.min)
        g.defined = hist & np.isfinite(atr_u)
    elif setup == "S03":
        HB = lag(roll(H, 10, np.max), 1); LB = lag(roll(Lo, 10, np.min), 1)
        Cm = lag(C, 11)
        a = (Cm >= 1.25 * lag(C, 33)) | (Cm >= 1.50 * lag(C, 78)) | (Cm >= 2.50 * lag(C, 137))
        b = (HB - LB) <= 2.5 * lag(atr_u, 11)
        c = lag(roll(Lo, 5, np.min), 1) > lag(roll(Lo, 5, np.min), 6)
        s10, s20 = cn.get("sma10"), cn.get("sma20")
        d = (s10 > s20) & (s10 > lag(s10, 1)) & (s20 > lag(s20, 1))
        e = btc_up_on(btc if btc is not None else cn, cn.day)
        f = (C - Lo) <= atr_u
        g.long = a & b & c & d & e & f & (C > HB)
        g.nl = Lo.copy()
        g.defined = (idx >= 137) & np.isfinite(atr_u) & np.isfinite(lag(atr_u, 11))
    elif setup == "S04":
        up3 = (C > lag(C, 1)) & (lag(C, 1) > lag(C, 2)) & (lag(C, 2) > lag(C, 3))
        run = up3 & ((C >= 1.5 * lag(C, 3)) if param == "r50in3" else (C >= 2.0 * lag(C, 5)))
        sh = np.zeros(n, bool)
        armed_until = -1
        for s in range(1, n):
            if cn.live[s] and s <= armed_until and C[s] < Lo[s - 1]:
                sh[s] = True
                armed_until = -1                              # I6: the first crack consumes the arming
            if run[s]:
                armed_until = s + 5                           # arms r+1 .. r+5; a newer run bar restarts the window
        g.short = sh
        g.ns = roll(H, 6, np.max)
    elif setup == "S05":
        ma = cn.get("ema20") if param == "EMA20" else cn.get("sma20")
        adx, pdi, mdi = cn.get("adx"), cn.get("pdi"), cn.get("mdi")
        g.long = (adx > 30) & (pdi > mdi) & (Lo <= ma)
        g.short = (adx > 30) & (mdi > pdi) & (H >= ma)
        g.xl, g.nl, g.tl = H.copy(), Lo.copy(), roll(H, 20, np.max)
        g.xs, g.ns, g.ts = Lo.copy(), H.copy(), roll(Lo, 20, np.min)
        g.defined = np.isfinite(atr_u) & np.isfinite(adx) & np.isfinite(ma)
    elif setup == "S06":
        P_lo = lag(roll(Lo, 20, np.min), 1); P_hi = lag(roll(H, 20, np.max), 1)
        old_lo = lag(roll(Lo, 3, np.min), 1) > P_lo          # latest bar of the 20-bar low is >= 4 bars old
        old_hi = lag(roll(H, 3, np.max), 1) < P_hi
        g.long = old_lo & (Lo < P_lo) & (C <= P_lo)
        g.short = old_hi & (H > P_hi) & (C >= P_hi)
        g.xl, g.nl = P_lo, Lo.copy()
        g.xs, g.ns = P_hi, H.copy()
        g.defined = np.isfinite(atr_u) & (idx >= 20)
    elif setup == "S07":
        N = 3 if param == "N3" else 8
        g.long = C < lag(roll(Lo, N, np.min), 1)
        g.short = C > lag(roll(H, N, np.max), 1)
        g.xl, g.nl = H.copy(), Lo.copy()
        g.xs, g.ns = Lo.copy(), H.copy()
        g.defined = np.isfinite(atr_u) & (idx >= N)
    elif setup == "S08":
        rng = H - Lo
        if param == "NR7":
            nr = rng < lag(roll(rng, 6, np.min), 1)
        else:
            nr = (H <= lag(H, 1)) & (Lo >= lag(Lo, 1)) & (rng < lag(roll(rng, 3, np.min), 1))
        s50 = cn.get("sma50")
        g.long = nr & (C > s50) & (s50 > lag(s50, 10))
        g.short = nr & (C < s50) & (s50 < lag(s50, 10))
        g.xl, g.nl = H.copy(), Lo.copy()
        g.xs, g.ns = Lo.copy(), H.copy()
        g.defined = np.isfinite(atr_u) & np.isfinite(lag(s50, 10))
    elif setup == "S09":
        tau = 0.015 if param == "tau1.5" else 0.030
        s50 = cn.get("sma50")
        lows, highs = swing_points(H, Lo)
        nl, tl, ns, ts_ = nan.copy(), nan.copy(), nan.copy(), nan.copy()
        lg, sh = z.copy(), z.copy()
        for a_, b_ in zip(lows[:-1], lows[1:]):              # consecutive swing lows (double bottom, long)
            if not (22 <= b_ - a_ <= 120):
                continue
            if abs(Lo[b_] - Lo[a_]) > tau * min(Lo[a_], Lo[b_]):
                continue
            P = H[a_:b_ + 1].max()
            if not (P >= 1.10 * max(Lo[a_], Lo[b_])):
                continue
            if not (C[a_] < s50[a_]):
                continue
            if C[b_ + 1:b_ + 5].max() > P:
                continue                                      # void
            for s in range(b_ + 5, min(b_ + 40, n - 1) + 1):
                if cn.live[s] and C[s] > P:
                    lg[s] = True                              # I6: the later i2 overwrites an earlier pattern on the same bar
                    nl[s] = min(Lo[a_], Lo[b_])
                    tl[s] = P + (P - nl[s])
                    break
        for a_, b_ in zip(highs[:-1], highs[1:]):            # consecutive swing highs (double top, short)
            if not (22 <= b_ - a_ <= 120):
                continue
            if abs(H[b_] - H[a_]) > tau * max(H[a_], H[b_]):
                continue
            T = Lo[a_:b_ + 1].min()
            if not (T <= min(H[a_], H[b_]) / 1.10):
                continue
            if not (C[a_] > s50[a_]):
                continue
            if C[b_ + 1:b_ + 5].min() < T:
                continue
            for s in range(b_ + 5, min(b_ + 40, n - 1) + 1):
                if cn.live[s] and C[s] < T:
                    sh[s] = True
                    ns[s] = max(H[a_], H[b_])
                    tgt = T - (ns[s] - T)
                    ts_[s] = tgt if tgt > 0 else np.nan
                    break
        g.long, g.short, g.nl, g.tl, g.ns, g.ts = lg, sh, nl, tl, ns, ts_
        g.defined = np.isfinite(atr_u) & np.isfinite(s50)
    elif setup == "S10":
        w = cn.get("weekly")
        fi2 = cn.get("fi2")
        g.long = w["up"] & (fi2 < 0)
        g.short = w["down"] & (fi2 > 0)
        g.xl, g.nl = H.copy(), np.minimum(Lo, lag(Lo, 1))
        g.xs, g.ns = Lo.copy(), np.maximum(H, lag(H, 1))
        g.defined = np.isfinite(atr_u) & w["defined"] & np.isfinite(fi2)
    else:
        raise ValueError(setup)
    g.defined = np.asarray(g.defined, bool) & np.isfinite(atr_u)
    ok = g.defined                                             # I4 (ATR_s usable) and I12 (every referenced value defined)
    g.long = np.asarray(g.long, bool) & ok
    g.short = np.asarray(g.short, bool) & ok
    return g


# ---------------------------------------------------------------- the position engine (§2.3-§2.6, §3 exits, §4 stops)
class Leg:
    __slots__ = ("open", "stop", "raised", "sched", "x", "X", "t", "typ")

    def __init__(self, stop):
        self.open, self.stop, self.raised, self.sched = True, stop, False, None
        self.x, self.X, self.t, self.typ = -1, np.nan, 0, ""


def simulate(cn, g, stop_v, mode, win, cost=None, skipped=None):
    """trades of one coin for one rule variant (setup g.setup, param g.param[, L], stop variant, side mode) whose signal
    date lies in win = (lo_day, hi_day). Returns a list of dicts. Skipped trades (D <= 0) are appended to `skipped`."""
    cost = cost or COSTS["base"]
    setup = g.setup
    Hmax = SETUPS[setup]["hold"]
    sc = cn.slip * cost["slip"]
    f = cost["fee"]
    O, Hh, Ll, C, day = cn.O, cn.H, cn.L, cn.C, cn.day
    n, last = cn.n, cn.last
    if n < 2:
        return []
    lo, hi = win
    idx = np.arange(n)
    hole = cn.hole_after
    cand = cn.live & (day >= lo) & (day <= hi) & (idx < last) & ~hole     # I14: no entry across a delisting hole
    zl = np.zeros(n, bool)
    sl = (g.long & cand) if mode in ("LONG", "BOTH") else zl
    ss = (g.short & cand) if mode in ("SHORT", "BOTH") else zl
    if mode == "BOTH":
        both = sl & ss
        sl, ss = sl & ~both, ss & ~both
    sigb = np.flatnonzero(sl | ss)
    if not len(sigb):
        return []
    atr = cn.get("atr_u")
    smak = cn.get("sma10" if g.param == "k10" else "sma20") if setup == "S03" else None
    s50 = cn.get("sma50") if setup == "S02" else None
    s10 = cn.get("sma10") if setup == "S04" else None
    wends = cn.get("weekly")["ends"] if setup == "S10" else None
    wopen = cn.get("weekly")["opens"] if setup == "S10" else None
    trades = []
    u = int(sigb[0])
    pend = None
    pos = None
    while u <= last:
        # ---- bar u: a pending entry from the close of u-1
        if pend is not None:
            s, d = pend
            pend = None
            pos = _enter(cn, g, stop_v, s, d, u, sc, skipped)
            if pos is not None:
                legs = pos["legs"]
                stop = legs[0].stop
                if pos["kind"] == "stop":                     # §2.5 item 3: after the fill only the stop is checked (I1)
                    if (d > 0 and Ll[u] <= stop) or (d < 0 and Hh[u] >= stop):
                        _exit_all(pos, u, stop * (1 - 2 * d * sc), day[u] * DAY_S + 43200, "stop")
                else:
                    if d * (O[u] - stop) <= 0:
                        _exit_all(pos, u, O[u] * (1 - 2 * d * sc), day[u] * DAY_S, "stop")
                    elif (d > 0 and Ll[u] <= stop) or (d < 0 and Hh[u] >= stop):
                        _exit_all(pos, u, stop * (1 - 2 * d * sc), day[u] * DAY_S + 43200, "stop")
                    else:
                        _target(pos, g, u, O, Hh, Ll, s10, day)
        elif pos is not None:
            d, e, E = pos["d"], pos["e"], pos["E"]
            for lg in pos["legs"]:                            # §2.5 item 1: at the open
                if not lg.open:
                    continue
                if d * (O[u] - lg.stop) <= 0:
                    _exit_leg(lg, u, O[u] * (1 - 2 * d * sc), day[u] * DAY_S, "trail" if lg.raised else "stop")
                    continue
                why = lg.sched
                if why is None and wopen is not None and d * wopen[u] < 0:
                    why = "signal"                            # S10: a week without its Sunday bar completed before O_u
                if why is None and setup == "S07" and u >= e + 1 and d * (O[u] - E) > 0:
                    why = "bailout"
                if why is None and u == e + Hmax:
                    why = "time"
                if why is not None:
                    _exit_leg(lg, u, O[u] * (1 - d * sc), day[u] * DAY_S, why)
            for lg in pos["legs"]:                            # §2.5 item 2: intrabar, stop before target
                if lg.open and ((d > 0 and Ll[u] <= lg.stop) or (d < 0 and Hh[u] >= lg.stop)):
                    _exit_leg(lg, u, lg.stop * (1 - 2 * d * sc), day[u] * DAY_S + 43200, "trail" if lg.raised else "stop")
            if any(lg.open for lg in pos["legs"]):
                _target(pos, g, u, O, Hh, Ll, s10, day)
        # ---- close of u
        if pos is not None and any(lg.open for lg in pos["legs"]):
            d, e, E = pos["d"], pos["e"], pos["E"]
            if u == last or hole[u]:                          # §2.5: last live bar or data end; I14: delisting hole
                for lg in pos["legs"]:
                    if lg.open:
                        _exit_leg(lg, u, C[u] * (1 - 2 * d * sc), day[u] * DAY_S + 86399, "forced")
                pos["forced"] = True
                pos["hole"] = bool(hole[u] and u != last)
            else:
                _close_rules(pos, g, u, C, Hh, Ll, smak, s50, wends, Hmax)
        if pos is not None and not any(lg.open for lg in pos["legs"]):
            trades.append(_record(cn, g, pos, f, cost))
            pos = None
        # ---- a signal at the close of u (flat, no pending order)
        if pos is None and pend is None and (sl[u] or ss[u]):
            pend = (u, 1 if sl[u] else -1)
        if pos is None and pend is None:
            k = int(np.searchsorted(sigb, u, side="right"))
            if k >= len(sigb):
                break
            u = int(sigb[k])
        else:
            u += 1
    return trades


def _enter(cn, g, stop_v, s, d, u, sc, skipped):
    O, Hh, Ll = cn.O[u], cn.H[u], cn.L[u]
    if g.kind == "market":
        px, at_open = O, True
        E = px * (1 + d * sc)
    else:
        X = g.xl[s] if d > 0 else g.xs[s]
        if d > 0:
            if not Hh >= X:
                return None
            px, at_open = max(O, X), O >= X
        else:
            if not Ll <= X:
                return None
            px, at_open = min(O, X), O <= X
        E = px * (1 + 2 * d * sc)
    atr_s = cn.get("atr_u")[s]
    if stop_v == "N":
        S0 = g.nl[s] if d > 0 else g.ns[s]
    elif stop_v == "P":
        S0 = E * (1 - d * 0.08)
    else:
        S0 = E - d * 2.5 * atr_s
    Seff0 = max(S0, g.M[s]) if g.setup == "S01" else S0
    D = d * (E - Seff0)
    if not D > 0:
        if skipped is not None:
            skipped.append(dict(coin=cn.name, setup=g.setup, param=g.param, L=g.L, stop=stop_v, side=d,
                                sig_day=dstr(cn.day[s]), entry_day=dstr(cn.day[u]), E=E, S0=S0, S_eff0=Seff0, D=D))
        return None
    tgt = np.nan
    if g.setup == "S05":
        t_ = g.tl[s] if d > 0 else g.ts[s]
        tgt = t_ if d * (t_ - E) > 0 else np.nan
    elif g.setup == "S09":
        tgt = g.tl[s] if d > 0 else g.ts[s]
    nlegs = 2 if g.setup == "S03" else 1
    legs = [Leg(Seff0) for _ in range(nlegs)]
    return dict(s=s, e=u, d=d, E=E, S0=S0, Seff0=Seff0, D=D, kind=g.kind, atr_s=atr_s, tgt=tgt, legs=legs, forced=False,
                hole=False, t_entry=int(cn.day[u]) * DAY_S + (0 if at_open else 43200), T=g.M[s] if g.setup == "S01" else np.nan)


def _exit_leg(lg, u, X, t, typ):
    lg.open, lg.x, lg.X, lg.t, lg.typ = False, u, X, int(t), typ


def _exit_all(pos, u, X, t, typ):
    for lg in pos["legs"]:
        if lg.open:
            _exit_leg(lg, u, X, t, typ)


def _target(pos, g, u, O, Hh, Ll, s10, day):
    """§2.5 item 2: a resting limit (S04 cover at SMA10_{u-1} while it is below E, S05/S09 fixed); not on a stop-entry bar"""
    d, E = pos["d"], pos["E"]
    if g.setup == "S04":
        t_ = s10[u - 1] if u >= 1 else np.nan
        tgt = t_ if (np.isfinite(t_) and t_ < E) else np.nan
    else:
        tgt = pos["tgt"]
    if not np.isfinite(tgt):
        return
    if d > 0 and Hh[u] >= tgt:
        X, at_open = (O[u], True) if O[u] >= tgt else (tgt, False)
    elif d < 0 and Ll[u] <= tgt:
        X, at_open = (O[u], True) if O[u] <= tgt else (tgt, False)
    else:
        return
    _exit_all(pos, u, X, day[u] * DAY_S + (0 if at_open else 43200), "target")


def _close_rules(pos, g, u, C, Hh, Ll, smak, s50, wends, Hmax):
    """§2.5 item 4: trailing / breakeven levels (effective from u+1) and close-based exits (executed at O_{u+1})"""
    d, e, E = pos["d"], pos["e"], pos["E"]
    setup = g.setup
    legs = [lg for lg in pos["legs"] if lg.open]
    if setup == "S01":
        Mu = g.M[u]
        if np.isfinite(Mu) and Mu > pos["T"]:
            pos["T"] = Mu
        for lg in legs:
            if pos["T"] > lg.stop:
                lg.stop, lg.raised = pos["T"], True
    elif setup == "S02":
        if C[u] < s50[u]:
            for lg in legs:
                lg.sched = lg.sched or "signal"
    elif setup == "S03":
        if u >= e + 2:
            if C[u] < smak[u]:
                for lg in legs:
                    lg.sched = lg.sched or "trail"
            elif u == e + 2 and C[u] > E and len(legs) == 2:
                legs[0].sched = "partial"
                if E > legs[1].stop:
                    legs[1].stop, legs[1].raised = E, True
    elif setup == "S06":
        for lg in legs:
            if d > 0 and C[u] > E and Ll[u] > lg.stop:
                lg.stop, lg.raised = Ll[u], True
            elif d < 0 and C[u] < E and Hh[u] < lg.stop:
                lg.stop, lg.raised = Hh[u], True
    elif setup == "S10":
        sl = wends[u]
        if np.isfinite(sl) and ((d > 0 and sl < 0) or (d < 0 and sl > 0)):
            for lg in legs:
                lg.sched = lg.sched or "signal"


def fund_mult(fu, d, cost):
    """I8: multiplier on a leg's funding amount fu (paid by a long / received by a short): cost['fund'] where it is a cost
    to the position (long fu > 0, short fu < 0, i.e. d x fu > 0), cost['fund_inc'] where it is income"""
    return cost["fund"] if d * fu > 0 else cost["fund_inc"]


def _record(cn, g, pos, f, cost):
    d, E, D = pos["d"], pos["E"], pos["D"]
    legs = pos["legs"]
    w_leg = 1.0 / len(legs)
    gross = fee = fund = 0.0
    parts = []
    for lg in legs:
        fu = cn.fund(pos["t_entry"], lg.t, d)
        fu *= fund_mult(fu, d, cost)
        g_ = d * (lg.X - E) / D
        fe = f * (E + lg.X) / D
        fr = (-fu if d > 0 else fu) / D
        gross += w_leg * g_; fee += w_leg * fe; fund += w_leg * fr
        parts.append(g_ - fe + fr)
    fin = max(enumerate(legs), key=lambda p: (p[1].x, p[1].t, p[0]))[1]      # the last leg out (leg 2 on a tie)
    rec = dict(coin=cn.name, setup=g.setup, param=g.param, L=g.L, side=d, s=pos["s"], e=pos["e"], x=fin.x,
               sig_day=int(cn.day[pos["s"]]), entry_day=int(cn.day[pos["e"]]), exit_day=int(cn.day[fin.x]),
               t_entry=pos["t_entry"], t_exit=fin.t, E=E, X=fin.X, S0=pos["S0"], S_eff0=pos["Seff0"], D=D,
               atr_s=pos["atr_s"], k=D / pos["atr_s"], target=pos["tgt"], exit_type=fin.typ,
               gross_R=gross, fee_R=fee, fund_R=fund, R=gross - fee + fund, forced=bool(pos["forced"]),
               hole=bool(pos.get("hole", False)), hold=fin.x - pos["e"])
    if len(legs) == 2:
        l1 = legs[0]
        rec.update(leg1_exit_day=int(cn.day[l1.x]), leg1_X=l1.X, leg1_type=l1.typ, leg1_R=parts[0], leg2_R=parts[1])
    return rec


# ---------------------------------------------------------------- data files (fetch output)
def bars_path(coin):
    return os.path.join(DATA, "bars", f"{coin}.csv")


def fund_path(coin):
    return os.path.join(DATA, "funding", f"{coin}.csv")


def load_coin(coin, cut_day=None):
    b = pd.read_csv(bars_path(coin))
    fp = fund_path(coin)
    fund = pd.read_csv(fp) if os.path.exists(fp) else None
    return Coin(coin, b.day.values, b.open.values, b.high.values, b.low.values, b.close.values, b.volume.values,
                b.quote_volume.values, source=str(b.source.iloc[0]) if len(b) else "none", fund=fund, cut_day=cut_day)


# ---------------------------------------------------------------- fetch (§5, §11)
SYMS_ALL = [c for c, *_ in COINS]
SPOT_DAILY_FROM = "2026-10-01"


def _session():
    import requests
    s = requests.Session()
    s.headers["User-Agent"] = "survivor-lab swing17 (research, public data)"
    return s


def http_get(sess, url, tries=4):
    for k in range(tries):
        try:
            r = sess.get(url, timeout=60)
            if r.status_code in (400, 403, 404):
                return None
            r.raise_for_status()
            return r.content
        except Exception:
            time.sleep(2 * (k + 1))
    raise RuntimeError("download failed: " + url)


def s3_list(sess, prefix):
    keys, marker = [], ""
    while True:
        r = sess.get("https://s3-ap-northeast-1.amazonaws.com/data.binance.vision",
                     params={"delimiter": "/", "prefix": prefix, "marker": marker}, timeout=60)
        r.raise_for_status()
        ks = re.findall(r"<Key>([^<]+)</Key>", r.text)
        keys += ks
        if "<IsTruncated>true</IsTruncated>" in r.text and ks:
            marker = ks[-1]
        else:
            return keys


def fetch_zip(sess, url, log):
    """download a data.binance.vision zip and verify it against its .CHECKSUM (sha256)"""
    c = http_get(sess, url)
    if c is None:
        return None
    ck = http_get(sess, url + ".CHECKSUM")
    if ck is not None:
        want = ck.decode().split()[0].strip().lower()
        if hashlib.sha256(c).hexdigest() != want:
            log.append(f"CHECKSUM MISMATCH {url}")
            c = http_get(sess, url)
            if c is None or hashlib.sha256(c).hexdigest() != want:
                raise RuntimeError("checksum mismatch twice: " + url)
    else:
        log.append(f"no CHECKSUM file for {url}")
    return c


def parse_klines(content):
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        raw = z.read(z.namelist()[0])
    first = raw.split(b"\n", 1)[0]
    header = not first[:1].isdigit()
    k = pd.read_csv(io.BytesIO(raw), header=0 if header else None)
    k = k.iloc[:, :8]
    k.columns = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume"]
    ot = k.open_time.astype("float64").astype(np.int64).values
    micro = ot >= 10**15                                       # §5.3: spot files from 2025-01 carry microseconds
    ot = np.where(micro, ot // 1000, ot)
    out = pd.DataFrame(dict(open_time_ms=ot, day=ot // DAY_MS, open=k.open.astype(float), high=k.high.astype(float),
                            low=k.low.astype(float), close=k.close.astype(float), volume=k.volume.astype(float),
                            quote_volume=k.quote_volume.astype(float)))
    out["micro"] = micro
    return out


def fetch_klines(sess, market, sym, log, threads=4):
    """all monthly 1d zips listed for sym, then the daily zips 2026-10-01..2026-10-15 (only if the coin traded in 2026-09)"""
    from concurrent.futures import ThreadPoolExecutor
    pre = f"data/spot/monthly/klines/{sym}/1d/" if market == "spot" else f"data/futures/um/monthly/klines/{sym}/1d/"
    keys = [k for k in s3_list(sess, pre) if k.endswith(".zip")]
    months = sorted(re.findall(r"(\d{4}-\d{2})\.zip$", k)[0] for k in keys)
    urls = [f"https://data.binance.vision/{pre}{sym}-1d-{m}.zip" for m in months]
    if months and months[-1] >= "2026-09":
        dpre = f"data/spot/daily/klines/{sym}/1d/" if market == "spot" else f"data/futures/um/daily/klines/{sym}/1d/"
        for d in pd.date_range(SPOT_DAILY_FROM, dstr(DATA_END)):
            urls.append(f"https://data.binance.vision/{dpre}{sym}-1d-{d.date()}.zip")
    with ThreadPoolExecutor(threads) as ex:
        contents = list(ex.map(lambda u: fetch_zip(sess, u, log), urls))
    parts = [parse_klines(c) for c in contents if c is not None]
    missing = [u.rsplit("/", 1)[1] for u, c in zip(urls, contents) if c is None]
    if missing:
        log.append(f"{sym} {market}: {len(missing)} files not found: {missing[:6]}")
    if not parts:
        return pd.DataFrame(columns=["open_time_ms", "day", "open", "high", "low", "close", "volume", "quote_volume", "micro"]), months
    k = pd.concat(parts, ignore_index=True).sort_values("open_time_ms")
    dup = int(k.duplicated("day").sum())
    if dup:
        log.append(f"{sym} {market}: {dup} duplicate days dropped (kept the last)")
    k = k.drop_duplicates("day", keep="last")
    bad = int((k.open_time_ms % DAY_MS != 0).sum())
    if bad:
        log.append(f"{sym} {market}: {bad} bars not opening at 00:00 UTC")
    return k[k.day <= DATA_END].reset_index(drop=True), months


def guarded_get(url, params):
    """REST through the lab's BinanceGuard (strategy_lab.get) when it is importable, else a plain polite call"""
    try:
        if "/opt/lab/strategy_lab" not in sys.path:
            sys.path.insert(0, "/opt/lab/strategy_lab")
        import strategy_lab as SL                              # its module level only defines constants and the guard
    except ImportError:
        SL = None
    try:
        if SL is not None:
            r = SL.get(url, params=params)                     # waits at the soft weight limit; never retries a 418/429
            return None if r is None else r.json()
        import requests
        time.sleep(0.5)
        r = requests.get(url, params=params, timeout=30)
        return r.json() if r.status_code == 200 else None
    except Exception as e:                                      # a guard hold or a network error: report, keep going
        print("REST unavailable:", url, params.get("symbol"), repr(e)[:200], flush=True)
        return None


def fetch_funding(sess, coin, log, fpkl):
    sym = coin + "USDT"
    rows = []
    x = fpkl[fpkl.symbol == sym]
    if len(x):
        rows.append(pd.DataFrame(dict(ts=((x.ts.values + 1_800_000) // 3_600_000 * 3600).astype(np.int64),
                                      rate=x.rate.values.astype(float), interval_h=np.nan, src="funding.pkl")))
    pre = f"data/futures/um/monthly/fundingRate/{sym}/"
    keys = sorted(k for k in s3_list(sess, pre) if k.endswith(".zip"))
    months = [re.findall(r"(\d{4}-\d{2})\.zip$", k)[0] for k in keys]
    for k in keys:
        c = fetch_zip(sess, "https://data.binance.vision/" + k, log)
        if c is None:
            continue
        with zipfile.ZipFile(io.BytesIO(c)) as z:
            raw = z.read(z.namelist()[0])
        first = raw.split(b"\n", 1)[0]
        df = pd.read_csv(io.BytesIO(raw), header=0 if not first[:1].isdigit() else None)
        df = df.iloc[:, :3]
        df.columns = ["calc_time", "interval_h", "rate"]
        rows.append(pd.DataFrame(dict(ts=((df.calc_time.astype(np.int64).values + 1_800_000) // 3_600_000 * 3600),
                                      rate=df.rate.astype(float).values, interval_h=df.interval_h.astype(float).values,
                                      src="monthly")))
    if months and months[-1] >= "2026-09":                     # the current month: REST (public, no key)
        t0 = int(pd.Timestamp("2026-10-01", tz="UTC").value // 10**6)
        t1 = int(pd.Timestamp(dstr(DATA_END + 1), tz="UTC").value // 10**6)
        js = guarded_get("https://fapi.binance.com/fapi/v1/fundingRate", dict(symbol=sym, startTime=t0, endTime=t1, limit=1000))
        if js:
            rows.append(pd.DataFrame(dict(ts=((np.array([int(r["fundingTime"]) for r in js]) + 1_800_000) // 3_600_000 * 3600),
                                          rate=[float(r["fundingRate"]) for r in js], interval_h=np.nan, src="rest")))
        else:
            log.append(f"{sym}: REST funding for 2026-10 unavailable")
    if not rows:
        return pd.DataFrame(columns=["ts", "rate", "interval_h", "src"]), months
    f = pd.concat(rows, ignore_index=True)
    # cross-check the sources where they overlap, then keep funding.pkl first (§11 main source), then monthly, then REST
    piv = f.pivot_table(index="ts", columns="src", values="rate", aggfunc="first")
    for a_, b_ in (("funding.pkl", "monthly"), ("funding.pkl", "rest"), ("monthly", "rest")):
        if a_ in piv and b_ in piv:
            both = piv[[a_, b_]].dropna()
            mism = int((np.abs(both[a_] - both[b_]) > 1e-12).sum())
            if mism:
                log.append(f"{sym}: {mism} funding rates differ between {a_} and {b_} (kept {a_})")
    order = {"funding.pkl": 0, "monthly": 1, "rest": 2}
    f["o"] = f.src.map(order)
    f = f.sort_values(["ts", "o"]).drop_duplicates("ts", keep="first").drop(columns="o")
    f = f[f.ts < (DATA_END + 1) * DAY_S].reset_index(drop=True)
    return f, months


def ranking(log):
    """§5.1: Binance USDT-M perps of lab daily.npz ranked by mean daily quote volume over the 30 days before 2022-01-01;
    eligible = a bar on each of those 30 days (this reproduces every rank listed in §5.1/§5.2)"""
    z = np.load(os.path.join(REG, "daily.npz"))
    days = pd.to_datetime(z["days"]).values
    lo = np.searchsorted(days, np.datetime64("2021-12-02")); hi = np.searchsorted(days, np.datetime64("2022-01-01"))
    q = z["QV"][lo:hi]
    full = np.isfinite(q).all(0)
    part = np.isfinite(q).any(0) & ~full
    m = np.where(full, np.nanmean(np.where(np.isfinite(q), q, np.nan), axis=0), -np.inf)
    idx = np.flatnonzero(full)
    order = idx[np.argsort(-m[idx], kind="stable")]
    syms = z["syms"]
    rk = pd.DataFrame(dict(rank=np.arange(1, len(order) + 1), symbol=[str(syms[j]) for j in order], mean_qv_30d=m[order]))
    rk["class"] = np.where(rk["rank"] <= 14, "LARGE", np.where(rk["rank"] <= 50, "MID", "LOW"))
    diffs = []
    rmap = dict(zip(rk.symbol, rk["rank"]))
    for c, cls, r, _ in COINS:
        got = rmap.get(c + "USDT")
        if got != r:
            diffs.append(f"{c}: listed rank {r}, regenerated {got}")
    log.append(f"ranking: {len(order)} eligible perps (bars on all 30 days); {int(part.sum())} with partial data left out: "
               f"{[str(syms[j]) for j in np.flatnonzero(part)]}; listed ranks {'all match' if not diffs else 'DIFFER: ' + '; '.join(diffs)}")
    if len(order) != 130:
        log.append(f"ranking: the prereg says 130 eligible perps; regenerated {len(order)} (last: {rk.symbol.iloc[-1]}). "
                   "daily.npz has no AUDIOUSDT (its builder drops every base starting with 'AUD'). Listed coins stand (§5.2).")
    return rk


def fetch(args):
    os.makedirs(os.path.join(DATA, "bars"), exist_ok=True)
    os.makedirs(os.path.join(DATA, "spot"), exist_ok=True)
    os.makedirs(os.path.join(DATA, "perp"), exist_ok=True)
    os.makedirs(os.path.join(DATA, "funding"), exist_ok=True)
    sess = _session()
    log = []
    rk = ranking(log)
    rk.to_csv(os.path.join(DATA, "ranking_2022.csv"), index=False)
    z = np.load(os.path.join(REG, "daily.npz"))
    zdays = (z["days"] // (DAY_MS * 10**6)).astype(np.int64)
    zsyms = [str(s) for s in z["syms"]]
    fpkl = pd.read_pickle(os.path.join(REG, "funding.pkl"))
    log.append("known missing funding symbol-months (BNX, ICP, TLM) touch none of the 20 coins: "
               + str(not any(c in ("BNX", "ICP", "TLM") for c in SYMS_ALL)))
    inv = []
    coins = args.coins.split(",") if getattr(args, "coins", None) else SYMS_ALL
    for coin in coins:
        sym = coin + "USDT"
        t0 = time.time()
        spot, smonths = fetch_klines(sess, "spot", sym, log)
        spot.to_csv(os.path.join(DATA, "spot", f"{coin}.csv"), index=False)
        cover = len(spot) and int(spot.day.iloc[0]) <= SPOT_COVER
        if cover:
            bars, source = spot, "spot"
        else:                                                   # §5.3 fallback: perp daily bars
            perp, _ = fetch_klines(sess, "perp", sym, log)
            perp.to_csv(os.path.join(DATA, "perp", f"{coin}.csv"), index=False)
            bars, source = perp, "perp"
            if sym in zsyms:                                    # the same exchange bars as lab daily.npz: verify
                j = zsyms.index(sym)
                zz = pd.DataFrame(dict(day=zdays, o=z["O"][:, j], h=z["H"][:, j], l=z["L"][:, j], c=z["C"][:, j],
                                       qv=z["QV"][:, j])).dropna()
                mm = perp.merge(zz, on="day")
                rel = max(float(np.max(np.abs(mm[a] / mm[b] - 1))) for a, b in (("open", "o"), ("high", "h"), ("low", "l"),
                                                                              ("close", "c"))) if len(mm) else float("nan")
                qrel = float(np.median(np.abs(mm.quote_volume / mm.qv - 1))) if len(mm) else float("nan")
                log.append(f"{coin}: perp fallback (spot starts {dstr(spot.day.iloc[0]) if len(spot) else 'never'}); "
                           f"archive 1d klines vs daily.npz on {len(mm)} days: max OHLC rel diff {rel:.2e}, "
                           f"median |quote vol / daily.npz QV - 1| {qrel:.3f} (daily.npz QV = sum of 4h v x c)")
        b = bars[["day", "open", "high", "low", "close", "volume", "quote_volume"]].copy()
        b["source"] = source
        b.to_csv(bars_path(coin), index=False)
        fund, fmonths = fetch_funding(sess, coin, log, fpkl)
        fund.to_csv(fund_path(coin), index=False)
        cn = load_coin(coin)
        inv.append(inventory_row(coin, source, b, cn, fund, smonths, fmonths, spot))
        print(f"{coin}: {source} {len(b)} rows, series {cn.n} bars {dstr(cn.day[0])}..{dstr(cn.day[-1])}, "
              f"funding {len(fund)} rows ({time.time() - t0:.0f}s)", flush=True)
    inv = pd.DataFrame(inv)
    inv.to_csv(os.path.join(DATA, "inventory.csv"), index=False)
    with open(os.path.join(DATA, "fetch_log.txt"), "w") as fh:
        fh.write("\n".join(log) + "\n")
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 40)
    print(inv.to_string(index=False))
    print("\n".join(log))


def inventory_row(coin, source, raw, cn, fund, smonths, fmonths, spot):
    day = cn.day
    cal = np.arange(day[0], day[-1] + 1) if cn.n else np.zeros(0)
    gaps = np.setdiff1d(cal, day)
    raw_live = (raw.volume.values > 0) & (raw.high.values > raw.low.values)
    nonlive_inside = int((~cn.live).sum())
    micro = int(spot["micro"].sum()) if "micro" in spot else 0
    row = dict(coin=coin, cls=COIN_INFO[coin]["cls"], rank=COIN_INFO[coin]["rank"], uni=COIN_INFO[coin]["uni"], source=source,
               raw_first=dstr(raw.day.iloc[0]) if len(raw) else "", raw_last=dstr(raw.day.iloc[-1]) if len(raw) else "",
               raw_rows=len(raw), raw_nonlive=int((~raw_live).sum()),
               first_bar=dstr(day[0]) if cn.n else "", first_live=dstr(day[np.flatnonzero(cn.live)[0]]) if cn.live.any() else "",
               last_live=dstr(day[-1]) if cn.n else "", bars=cn.n, nonlive_inside=nonlive_inside, gaps=len(gaps),
               gap_days=";".join(dstr(g_) for g_ in gaps[:8]), spot_micro_rows=micro,
               bars_main=int(((day >= MAIN[0]) & (day <= DATA_END)).sum()), bars_before_2022=int((day < MAIN[0]).sum()))
    if len(fund):
        ts = fund.ts.values
        perp_lo, perp_hi = int(ts.min()), int(ts.max())
        grid = np.arange((perp_lo + 28799) // 28800 * 28800, perp_hi + 1, 28800)   # 00/08/16 grid inside the perp life
        miss = np.setdiff1d(grid, ts)
        offgrid = int((ts % 28800 != 0).sum())
        a, b = max(perp_lo, int(day[0]) * DAY_S), min(perp_hi, int(day[-1] + 1) * DAY_S - 1)
        g_in = np.arange((a + 28799) // 28800 * 28800, b + 1, 28800) if b > a else np.zeros(0)
        row.update(fund_first=str(pd.Timestamp(perp_lo, unit="s")), fund_last=str(pd.Timestamp(perp_hi, unit="s")),
                   fund_rows=len(fund), fund_grid_missing=len(miss), fund_offgrid_rows=offgrid,
                   fund_month_files=len(fmonths), fund_src=";".join(f"{k}:{v}" for k, v in fund.src.value_counts().items()),
                   fund_cover_of_series=round(len(np.intersect1d(g_in, ts)) / max(1, len(g_in)), 4) if len(g_in) else 0.0)
    else:
        row.update(fund_first="", fund_last="", fund_rows=0, fund_grid_missing=0, fund_offgrid_rows=0, fund_month_files=0,
                   fund_src="", fund_cover_of_series=0.0)
    return row


# ---------------------------------------------------------------- regimes (§7, frozen at commit 2)
def state_machine(raw, defined, init_hi, hi_lab, lo_lab):
    """3-close confirmation: lo -> hi after raw = +1 on t-2, t-1, t; hi -> lo after raw = -1 on t-2, t-1, t"""
    n = len(raw)
    out = np.array([""] * n, dtype=object)
    st = None
    for t in range(n):
        if not defined[t]:
            out[t] = "" if st is None else st                  # never happens after the first defined day
            continue
        if st is None:
            st = hi_lab if init_hi[t] else lo_lab
        elif t >= 2 and defined[t - 1] and defined[t - 2]:
            if st == lo_lab and raw[t] == 1 and raw[t - 1] == 1 and raw[t - 2] == 1:
                st = hi_lab
            elif st == hi_lab and raw[t] == -1 and raw[t - 1] == -1 and raw[t - 2] == -1:
                st = lo_lab
        out[t] = st
    return out


def era_of(days):
    out = np.array([""] * len(days), dtype=object)
    for name, a, b in ERAS_EXT + ERAS_MAIN:
        m = (days >= dnum(a)) & (days <= dnum(b))
        out[m] = name
    return out


def compute_states(bd, C, dom_dates=None, dom=None):
    """§7.2 on BTC daily closes (bd = days, C = closes) and the CMC btc_dom series"""
    n = len(C)
    s200 = sma(C, 200)
    d200 = np.isfinite(s200)
    raw_t = np.where(C > 1.02 * s200, 1, np.where(C < 0.98 * s200, -1, 0))
    trend = state_machine(raw_t, d200, C >= s200, "BULL", "BEAR")
    r = np.full(n, np.nan)
    r[1:] = np.log(C[1:] / C[:-1])
    rv30 = roll(r, 30, lambda a, axis: np.std(a, axis=axis, ddof=1)) * math.sqrt(365)
    med = roll(rv30, 365, np.median)
    ratio = rv30 / med
    dr = np.isfinite(ratio)
    raw_v = np.where(ratio >= 1.10, 1, np.where(ratio <= 0.90, -1, 0))
    vol = state_machine(raw_v, dr, ratio >= 1.00, "VOLATILE", "CALM")
    domst = np.array([""] * n, dtype=object)
    dom_detail = None
    if dom is not None and len(dom):
        dd = np.asarray(dom_dates, np.int64); dv = np.asarray(dom, float)
        s90 = sma(dv, 90)
        d90 = np.isfinite(s90)
        raw_d = np.where(dv > s90 + 1.0, 1, np.where(dv < s90 - 1.0, -1, 0))
        dst = state_machine(raw_d, d90, dv >= s90, "BTC", "ALT")
        pos = np.searchsorted(dd, bd, side="right") - 1          # a missing CMC day takes the previous day's state
        ok = pos >= 0
        domst[ok] = dst[pos[ok]]
        dom_detail = pd.DataFrame(dict(date=[dstr(x) for x in dd], btc_dom=dv, sma90=s90, raw=raw_d, dom=dst))
    detail = pd.DataFrame(dict(date=[dstr(x) for x in bd], close=C, sma200=s200, raw_trend=np.where(d200, raw_t, 0),
                               trend=trend, rv30=rv30, ratio=ratio, raw_vol=np.where(dr, raw_v, 0), vol=vol, dom=domst))
    states = pd.DataFrame(dict(date=[dstr(x) for x in bd], era=era_of(bd), trend=trend, vol=vol, dom=domst))
    return states, detail, dom_detail


def states_bytes(states):
    return states.to_csv(index=False, lineterminator="\n").encode()


def regimes(args):
    b = pd.read_csv(bars_path("BTC"))
    b = b[b.day <= DATA_END]
    if dstr(b.day.iloc[0]) != "2017-08-17":
        print("WARNING: BTC spot daily starts", dstr(b.day.iloc[0]), "(prereg: 2017-08-17)")
    gaps = np.setdiff1d(np.arange(b.day.iloc[0], b.day.iloc[-1] + 1), b.day.values)
    if len(gaps):
        print("WARNING: BTC daily gaps:", [dstr(x) for x in gaps[:10]])
    js = json.load(open(os.path.join(REG, "cmc_global_daily.json")))
    cm = pd.DataFrame(js)[["date", "btc_dom"]].dropna()
    bad = cm[~(cm.btc_dom > 0)]
    if len(bad):                                               # a 0% dominance is a missing value: a missing CMC day (§7.2)
        print(f"CMC btc_dom <= 0 on {len(bad)} days, treated as missing days: {list(bad.date)}")
    cm = cm[cm.btc_dom > 0].copy()
    cm["d"] = [dnum(x) for x in cm.date]
    cm = cm.sort_values("d").drop_duplicates("d")
    cgaps = np.setdiff1d(np.arange(cm.d.iloc[0], cm.d.iloc[-1] + 1), cm.d.values)
    states, detail, dom_detail = compute_states(b.day.values.astype(np.int64), b.close.values.astype(float),
                                                cm.d.values, cm.btc_dom.values.astype(float))
    os.makedirs(DATA, exist_ok=True)
    raw = states_bytes(states)
    with open(os.path.join(DATA, "states.csv"), "wb") as fh:
        fh.write(raw)
    detail.to_csv(os.path.join(DATA, "states_detail.csv"), index=False)
    if dom_detail is not None:
        dom_detail.to_csv(os.path.join(DATA, "dom_detail.csv"), index=False)
    sha = hashlib.sha256(raw).hexdigest()
    csha = code_sha256()
    with open(os.path.join(DATA, "states_meta.json"), "w") as fh:             # not hashed; ties the states to the code
        json.dump(dict(states_sha256=sha, code_sha256=csha, utc=f"{dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M:%S}"),
                  fh, indent=1)
    st = states[states.date >= "2022-01-01"]
    print(f"states.csv {len(states)} days {states.date.iloc[0]} .. {states.date.iloc[-1]}; CMC {len(cm)} days "
          f"{cm.date.iloc[0]} .. {cm.date.iloc[-1]}, {len(cgaps)} missing CMC dates {[dstr(x) for x in cgaps[:10]]}")
    print("main-window day counts:", st.groupby(["trend", "vol"]).size().to_dict(), "| DOM", st.dom.value_counts().to_dict(),
          "| eras", st.era.value_counts().sort_index().to_dict())
    tr = states.trend.values
    print("TREND switches:", [(states.date.iloc[i], tr[i]) for i in range(1, len(tr)) if tr[i] != tr[i - 1] and tr[i - 1]])
    print("swing_lab.py sha256 =", csha)
    print("states.csv sha256 =", sha)
    return sha


def code_sha256():
    """sha256 of this file as it runs (recorded with every regimes / run / causality / report output)"""
    return hashlib.sha256(open(os.path.abspath(__file__), "rb").read()).hexdigest()


def ilist_text():
    """the I1.. list of the module docstring, verbatim (printed in the report for the §11.3 blind replicator)"""
    doc = __doc__ or ""
    k = doc.find("  I1 ")
    return doc[k:].rstrip() if k >= 0 else ""


def prereg_path():
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.environ.get("SWING_PREREG", ""), os.path.join(here, "..", "docs", "research", PREREG_NAME),
              os.path.join(here, PREREG_NAME)):
        if p and os.path.exists(p):
            return os.path.abspath(p)
    return None


def prereg_appendix_sha(path):
    """the hash on the prereg's appendix line 'states.csv sha256 = <hex>' ('' while it still reads '...')"""
    txt = open(path, encoding="utf-8").read()
    m = re.findall(r"states\.csv sha256 = `?([0-9a-f]{64})", txt)
    return m[-1] if m else ""


def freeze_guard(states_sha, cli_sha):
    """§0: setups run on real data only after commit 2. Refuses unless FROZEN_STATES_SHA256 is set and equals the states.csv
    hash and --states-sha256; when the prereg file is found, its appendix line must hold the same hash."""
    frozen = FROZEN_STATES_SHA256
    if not re.fullmatch(r"[0-9a-f]{64}", frozen or ""):
        raise SystemExit("FREEZE: FROZEN_STATES_SHA256 is not set in swing_lab.py (commit 2 has not happened); refused (§0)")
    if states_sha != frozen:
        raise SystemExit(f"FREEZE: data/states.csv sha256 {states_sha} != FROZEN_STATES_SHA256 {frozen}; refused (§0)")
    if cli_sha != frozen:
        raise SystemExit(f"FREEZE: --states-sha256 {cli_sha} != FROZEN_STATES_SHA256 {frozen}; refused (§0)")
    p = prereg_path()
    if p is not None:
        got = prereg_appendix_sha(p)
        if got != frozen:
            raise SystemExit(f"FREEZE: prereg appendix {p} holds '{got or '...'}' != FROZEN_STATES_SHA256 {frozen}; refused (§0)")
    return dict(frozen_states_sha256=frozen, prereg_checked=p or "not found (hash constant only)", code_sha256=code_sha256())


def load_states(expect=None):
    """states.csv and its sha256; with expect (the --states-sha256 of run / causality) the §0 freeze guard runs"""
    p = os.path.join(DATA, "states.csv")
    raw = open(p, "rb").read()
    sha = hashlib.sha256(raw).hexdigest()
    if expect is not None:
        freeze_guard(sha, expect)
    s = pd.read_csv(io.BytesIO(raw), keep_default_na=False)
    s["d"] = [dnum(x) for x in s.date]
    return s, sha


# ---------------------------------------------------------------- metrics (§8.2)
def wmean(x, w):
    return float((x * w).sum() / w.sum()) if w.sum() > 0 else float("nan")


def cell_metrics(t, lo, hi):
    """§8.2 for one cell and window; t holds the window's trades (columns w, R, exit_day, t_exit, s, e, x, exit_type, D, E,
    sig_day, coin)"""
    out = dict(n=len(t), n_eff=0.0, win=np.nan, mean=np.nan, median=np.nan, pf=np.nan, sum=0.0, mdd=0.0, tuw=0,
               t_daily=0.0, t_trade=0.0, avg_hold=np.nan, top5=np.nan, big=0.0, feas=np.nan, sum_ex5=0.0)
    for k in ("stop", "trail", "target", "time", "signal", "bailout", "forced"):
        out["ex_" + k] = 0.0
    if not len(t):
        return out
    t = t.sort_values(["t_exit", "sig_day", "coin", "L"], kind="stable")
    w = t.w.values.astype(float); R = t.R.values.astype(float)
    wr = w * R
    ne = w.sum()
    out.update(n_eff=float(ne), win=float(w[R > 0].sum() / ne), mean=float(wr.sum() / ne), median=float(np.median(R)),
               sum=float(wr.sum()))
    neg = -wr[wr < 0].sum()
    out["pf"] = float(wr[wr > 0].sum() / neg) if neg > 0 else float("inf")
    cum = np.cumsum(wr)
    peak = np.maximum.accumulate(np.r_[0.0, cum])[1:]
    out["mdd"] = float(np.max(np.r_[0.0, peak - cum]))
    end = max(hi, int(t.exit_day.max()))
    T = end - lo + 1
    dd = np.zeros(T)
    np.add.at(dd, (t.exit_day.values - lo).astype(np.int64), wr)
    sd = dd.std(ddof=1) if T > 1 else 0.0
    out["t_daily"] = float(dd.mean() / (sd / math.sqrt(T))) if sd > 0 else 0.0
    if len(R) > 1 and R.std(ddof=1) > 0:
        out["t_trade"] = float(out["mean"] / (R.std(ddof=1) / math.sqrt(ne)))
    c0 = np.r_[0.0, np.cumsum(dd)]
    best, best_i, longest = 0.0, 0, 0
    for i in range(1, len(c0)):
        if c0[i] > best + 1e-12:
            longest = max(longest, i - best_i)
            best, best_i = c0[i], i
    out["tuw"] = int(max(longest, len(c0) - 1 - best_i))
    out["avg_hold"] = float(np.average(t.hold.values, weights=w))
    if out["sum"] > 0:
        out["top5"] = float(np.sort(wr)[::-1][:5].sum() / out["sum"])
    out["sum_ex5"] = float(wr.sum() - np.sort(wr)[::-1][:5].sum())
    out["big"] = float(w[R >= BIG].sum())
    notional = RISK * ACCOUNT / (t.D.values / t.E.values)
    out["feas"] = float(w[notional > LEV * ACCOUNT].sum() / ne)
    for k, v in t.groupby("exit_type").w.sum().items():
        out["ex_" + k] = float(v)
    return out


# ---------------------------------------------------------------- random-entry control (§8.3)
class CtrlData:
    """all coins' arrays concatenated for the control kernel; cumulative funding arrays are stored per coin with their own
    leading zero, at offsets cofs[c] (taus at tofs[c])"""

    def __init__(self, coins):
        self.names = list(coins)
        self.off = {}
        O, H, L, C, A, D, HO = [], [], [], [], [], [], []
        tau, cl, cs = [], [], []
        self.tofs, self.tend, self.cofs = {}, {}, {}
        p = 0
        tp = 0
        cp = 0
        for nm in self.names:
            cn = coins[nm]
            self.off[nm] = p
            O.append(cn.O); H.append(cn.H); L.append(cn.L); C.append(cn.C); A.append(cn.get("atr_u")); D.append(cn.day)
            HO.append(cn.hole_after)
            p += cn.n
            taus, c1, c2, _ = cn.funding_table()
            self.tofs[nm] = tp; self.tend[nm] = tp + len(taus); self.cofs[nm] = cp
            tau.append(taus); cl.append(c1); cs.append(c2)
            tp += len(taus); cp += len(c1)
        cat = lambda xs, dt_: np.ascontiguousarray(np.concatenate(xs).astype(dt_))
        self.O, self.H, self.L, self.C, self.ATR = (cat(x, float) for x in (O, H, L, C, A))
        self.DAY = cat(D, np.int64)
        self.HOLE = cat(HO, np.bool_)
        self.tau = cat(tau, np.int64)
        self.cl, self.cs = cat(cl, float), cat(cs, float)
        self.coins = coins


@njit(cache=True, parallel=True)
def _ctrl_kernel(rr, side, k, h, slip, fee, fmult, finc, clast, tofs, tend, cofs, O, H, L, C, ATR, DAY, HOLE, ftau, fcl, fcs,
                  R_out, xd_out):
    """§8.3 control trades; fmult / finc multiply funding that is a cost / income (I8); HOLE marks the last bar before a
    delisting hole, closed like the last bar (I14)"""
    n_sets, n_tr = rr.shape
    for j in prange(n_sets):
        for i in range(n_tr):
            r = rr[j, i]
            d = side[i]
            s = slip[i]
            e = r + 1
            E = O[e] * (1.0 + d * s)
            Dk = k[i] * ATR[r]
            stop = E - d * Dk
            last = clast[i]
            end = e + h[i]
            X = 0.0
            tx = 0
            xb = e
            u = e
            while True:
                if u == end:
                    if d * (O[u] - stop) <= 0:
                        X = O[u] * (1.0 - 2.0 * d * s)
                    else:
                        X = O[u] * (1.0 - d * s)
                    tx = DAY[u] * 86400
                    xb = u
                    break
                if d * (O[u] - stop) <= 0:
                    X = O[u] * (1.0 - 2.0 * d * s)
                    tx = DAY[u] * 86400
                    xb = u
                    break
                if (d > 0 and L[u] <= stop) or (d < 0 and H[u] >= stop):
                    X = stop * (1.0 - 2.0 * d * s)
                    tx = DAY[u] * 86400 + 43200
                    xb = u
                    break
                if u == last or HOLE[u]:
                    X = C[u] * (1.0 - 2.0 * d * s)
                    tx = DAY[u] * 86400 + 86399
                    xb = u
                    break
                u += 1
            te = DAY[e] * 86400
            a = tofs[i]
            b = tend[i]
            i0 = np.searchsorted(ftau[a:b], te, side="right")
            i1 = np.searchsorted(ftau[a:b], tx, side="right")
            c0 = cofs[i]
            if d > 0:
                fu = fcl[c0 + i1] - fcl[c0 + i0]
                fu = fu * (fmult[i] if fu > 0 else finc[i])
                Rr = (X - E - fee[i] * (E + X) - fu) / Dk
            else:
                fu = fcs[c0 + i1] - fcs[c0 + i0]
                fu = fu * (fmult[i] if fu < 0 else finc[i])
                Rr = (E - X - fee[i] * (E + X) + fu) / Dk
            R_out[j, i] = Rr
            xd_out[j, i] = DAY[xb]


def eligible_bars(cn, defined, year):
    """§8.3: live bars of the coin in calendar year y where the setup's indicators and ATR are defined and r + 1 <= data end;
    I14: r is not the last bar before a delisting hole (its entry O_{r+1} would fall across the hole)"""
    y0, y1 = dnum(f"{year}-01-01"), dnum(f"{year}-12-31")
    idx = np.arange(cn.n)
    m = (cn.live & defined & np.isfinite(cn.get("atr_u")) & (idx + 1 <= cn.last) & ~cn.hole_after & (cn.day >= y0)
         & (cn.day <= y1))
    return np.flatnonzero(m)


def ctrl_order(T):
    """I9: main sim before the extension, then the COINS order, then the S01 lookback, then the signal bar"""
    if not len(T):
        return T
    k = pd.DataFrame(dict(a=(T.sim != "main").astype(int).values, b=T.coin.map(lambda c: COIN_INFO[c]["order"]).values,
                          c=T.L.values, d=T.s.values))
    o = np.lexsort((k.d.values, k.c.values, k.b.values, k.a.values))
    return T.iloc[o].reset_index(drop=True)


def control_draws(trades, cd, defined_by, n_sets=None, seeds=None, cost=None):
    """R and exit-day matrices (n_sets x n_trades) for the random-entry control of one rule variant's trades (I9 order)"""
    cost = cost or COSTS["base"]
    n = len(trades)
    seeds = seeds if seeds is not None else range(1, (n_sets or N_SETS) + 1)
    cnt = np.zeros(n, np.int64); off = np.zeros(n, np.int64)
    flat = []
    cache = {}
    p = 0
    years = (trades.sig_day.values.astype("datetime64[D]").astype("datetime64[Y]").astype(int) + 1970)
    for i, (coin, key, y) in enumerate(zip(trades.coin.values, trades.dkey.values, years)):
        ck = (coin, key, int(y))
        if ck not in cache:
            el = eligible_bars(cd.coins[coin], defined_by[(coin, key)], int(y)) + cd.off[coin]
            cache[ck] = (p, len(el))
            flat.append(el)
            p += len(el)
        off[i], cnt[i] = cache[ck]
    flat = np.concatenate(flat) if flat else np.zeros(0, np.int64)
    if (cnt <= 0).any():
        raise RuntimeError("a control trade has no eligible bar")
    rr = np.empty((len(seeds), n), np.int64)
    for j, sd in enumerate(seeds):
        rng = np.random.default_rng(sd)
        rr[j] = flat[off + rng.integers(0, cnt)]
    coins = trades.coin.values
    clast = np.array([cd.off[c] + cd.coins[c].last for c in coins], np.int64)
    side = trades.side.values.astype(np.int64)
    k = trades.k.values.astype(float)
    h = np.maximum(1, (trades.x.values - trades.e.values)).astype(np.int64)
    slip = np.array([cd.coins[c].slip for c in coins]) * cost["slip"]
    fee = np.full(n, cost["fee"]); fm = np.full(n, cost["fund"]); fi = np.full(n, cost["fund_inc"])
    tofs = np.array([cd.tofs[c] for c in coins], np.int64); tend = np.array([cd.tend[c] for c in coins], np.int64)
    cofs = np.array([cd.cofs[c] for c in coins], np.int64)
    R = np.empty(rr.shape); XD = np.empty(rr.shape, np.int64)
    _ctrl_kernel(rr, side, k, h, slip, fee, fm, fi, clast, tofs, tend, cofs, cd.O, cd.H, cd.L, cd.C, cd.ATR, cd.DAY, cd.HOLE,
                  cd.tau, cd.cl, cd.cs, R, XD)
    return R, XD, rr


def control_stats(R, idx, w, actual_mean, actual_big):
    if not len(idx):
        return dict(p_mean=np.nan, p_tail=np.nan, tail_ratio=np.nan, ctrl_mean=np.nan, ctrl_big=np.nan)
    ww = w[idx]
    sub = R[:, idx]
    M = (sub @ ww) / ww.sum()
    B = (sub >= BIG) @ ww
    mb = float(B.mean())
    return dict(p_mean=float((1 + (M >= actual_mean - 1e-12).sum()) / (len(M) + 1)),
                p_tail=float((1 + (B >= actual_big - 1e-12).sum()) / (len(B) + 1)),
                tail_ratio=float(actual_big / mb) if mb > 0 else (np.inf if actual_big > 0 else np.nan),
                ctrl_mean=float(M.mean()), ctrl_big=mb)


# ---------------------------------------------------------------- run (§8, §9): all cells
def build_coins(cut_day=None):
    coins = {c: load_coin(c, cut_day=cut_day) for c in SYMS_ALL}
    return coins


def all_signals(coins, setup, param):
    """{(coin, L): Sig} and the control 'defined' mask per coin"""
    btc = coins["BTC"]
    sigs, defined = {}, {}
    for c, cn in coins.items():
        if setup == "S01":
            for L in S01_L:
                sigs[(c, L)] = make_sig(cn, setup, param, btc=btc, L=L)
            defined[c] = sigs[(c, S01_L[0])].defined
        else:
            sigs[(c, 0)] = make_sig(cn, setup, param, btc=btc)
            defined[c] = sigs[(c, 0)].defined
    return sigs, defined


def sim_rule(coins, sigs, setup, param, stop_v, mode, cost, skipped=None, coin_list=None, wins=None):
    """trades of one rule variant on every coin: main window (all coins) and the extension (BTC, ETH), I5"""
    rows = []
    rid = rule_id(setup, param, stop_v, mode)
    wins = wins or (("main", MAIN), ("ext", EXT))
    for c in (coin_list or SYMS_ALL):
        cn = coins[c]
        for wname, win in wins:
            if wname == "ext" and c not in EXT_COINS:
                continue
            for L in (S01_L if setup == "S01" else (0,)):
                g = sigs[(c, L)]
                for tr in simulate(cn, g, stop_v, mode, win, cost=cost, skipped=skipped):
                    tr.update(rule=rid, stop=stop_v, mode=mode, sim=wname, w=(1 / 9 if setup == "S01" else 1.0),
                              cls=cn.cls, source=cn.source)
                    rows.append(tr)
    return rows


def annotate(df, states):
    if not len(df):
        return df
    smap = states.set_index("d")
    ix = smap.reindex(df.sig_day.values)
    df["era"] = ix.era.values
    df["trend"] = ix.trend.values
    df["vol"] = ix.vol.values
    df["dom"] = ix.dom.values
    df["win"] = np.where(df.sim == "ext", "ext", np.where(df.sig_day <= DESIGN[1], "design", "holdout"))
    df["uniA"] = df.coin.map(lambda c: "A" in COIN_INFO[c]["uni"])
    df["uniB"] = df.coin.map(lambda c: "B" in COIN_INFO[c]["uni"])
    df["collapsed"] = df.coin.isin(COLLAPSED)
    df["fallback"] = df.source == "perp"
    for col in ("sig_day", "entry_day", "exit_day"):
        df[col + "_s"] = [dstr(x) for x in df[col].values]
    return df


WIN_RANGE = {"design": DESIGN, "holdout": HOLDOUT, "main": MAIN, "ext": EXT}


def window_mask(df, wname):
    if wname == "main":
        return (df.sim == "main").values
    if wname == "ext":
        return (df.sim == "ext").values
    return (df.win == wname).values


def slice_mask(df, uni, sl):
    m = df["uni" + uni].values.copy()
    if sl != "ALL":
        m &= (df.cls == sl).values
    return m


def evaluate_rule(rid, T, Tst, ctrl, wf_rows=None):
    """cells.csv rows of one rule variant (both universes, 4 slices, 4 windows) and its PASS/WATCH verdicts"""
    rows = []
    R, XD = ctrl if ctrl is not None else (None, None)
    w_all = T.w.values.astype(float) if len(T) else np.zeros(0)
    for uni in ("A", "B"):
        for sl in SLICES:
            sm = slice_mask(T, uni, sl) if len(T) else np.zeros(0, bool)
            res = {}
            for wn in WINDOWS:
                m = sm & window_mask(T, wn) if len(T) else np.zeros(0, bool)
                t = T[m]
                lo, hi = WIN_RANGE[wn]
                mt = cell_metrics(t, lo, hi)
                if R is not None:
                    mt.update(control_stats(R, np.flatnonzero(m), w_all, mt["mean"], mt["big"]))
                eras = sorted(set(t.era[t.R >= BIG])) if len(t) else []
                mt["big_eras"] = ",".join(eras)
                res[wn] = (mt, t)
                rows.append(dict(cell=f"{uni}|{sl}|{rid}", uni=uni, slice=sl, rule=rid, window=wn, **mt))
            if uni == "A":
                verdict, failed, extra = judge(rid, res, T, Tst, sl)
                for r in rows[-4:]:
                    r.update(verdict=verdict, failed=failed, **extra)
    return rows


TREND_STATES = ("BULL", "BEAR")
TV_STATES = tuple(f"{a}-{b}" for a in TREND_STATES for b in ("CALM", "VOLATILE"))


def regime_cap(tm):
    """I13 (§7.3): the cell 'works' in a state when its main-window trades with that signal-bar state have n_eff >= CAP_MIN_N
    and mean R > 0; it may PASS only if it works in >= 2 TREND states and in >= 2 TREND x VOL states. Returns (ok, detail)."""
    det = {}
    works = {"trend": 0, "tv": 0}
    if len(tm):
        tv = tm.trend.astype(str).values + "-" + tm.vol.astype(str).values
        for key, col, states in (("trend", tm.trend.astype(str).values, TREND_STATES), ("tv", tv, TV_STATES)):
            for s_ in states:
                m = col == s_
                ne = float(tm.w.values[m].sum())
                mu = wmean(tm.R.values[m], tm.w.values[m]) if m.any() else float("nan")
                ok = ne >= CAP_MIN_N and mu > 0
                works[key] += int(ok)
                det[s_] = f"{ne:.1f}/{mu:+.3f}{'*' if ok else ''}"
    detail = dict(cap_trend_works=works["trend"], cap_tv_works=works["tv"],
                  cap_states=";".join(f"{k}:{v}" for k, v in det.items()))
    return works["trend"] >= 2 and works["tv"] >= 2, detail


def judge(rid, res, T, Tst, sl):
    """§8.6 PASS (all 7 checks), capped by §7.3 (I13), and §8.7 WATCH for a universe-A cell"""
    des, hol, main = res["design"][0], res["holdout"][0], res["main"][0]
    tm = res["main"][1]
    extra = {}
    cap_ok, cap_detail = regime_cap(tm)
    extra.update(cap_detail, cap_ok=cap_ok)
    c = {}
    c["P1"] = des["n_eff"] >= 40 and des["mean"] > 0 and des["pf"] >= 1.2 and des["t_daily"] >= T_BAR
    c["P2"] = hol["n_eff"] >= 15 and hol["mean"] > 0
    c["P3"] = main.get("p_mean", np.nan) <= 0.05
    c["P4"] = main["sum_ex5"] > 0
    if len(Tst):
        ms = slice_mask(Tst, "A", sl) & window_mask(Tst, "design")
        st = Tst[ms]
        smean = wmean(st.R.values, st.w.values) if len(st) else np.nan
    else:
        smean = np.nan
    extra["stress_design_mean"] = smean
    c["P5"] = bool(smean > 0)
    if len(tm):
        by = tm.assign(wr=tm.w * tm.R).groupby("coin").wr.sum()
        top = by.idxmax()
        rest = tm[tm.coin != top]
        loo = wmean(rest.R.values, rest.w.values) if len(rest) else np.nan
        extra.update(loo_coin=top, loo_mean=loo)
        c["P6"] = bool(loo > 0)
    else:
        extra.update(loo_coin="", loo_mean=np.nan)
        c["P6"] = False
    mb = slice_mask(T, "B", sl) & window_mask(T, "main") if len(T) else np.zeros(0, bool)
    tb = T[mb]
    bn = float(tb.w.sum()) if len(tb) else 0.0
    bmean = wmean(tb.R.values, tb.w.values) if len(tb) else np.nan
    extra.update(B_n_eff=bn, B_mean=bmean, B_waived=bn < 15)
    c["P7"] = True if bn < 15 else bool(bmean > 0)
    if all(c.values()) and cap_ok:
        return "PASS", "", extra
    if all(c.values()):
        c["7.3"] = False                                       # works in only one state: at most WATCH (§7.3, I13)
    w = {}
    w["Wa"] = des["mean"] > 0 and des["t_daily"] >= 2.0
    w["Wb"] = hol["mean"] > 0
    te = tm[tm.sig_day >= ERA_E0] if len(tm) else tm
    en = float(te.w.sum()) if len(te) else 0.0
    em = wmean(te.R.values, te.w.values) if len(te) else np.nan
    extra.update(eraE_n_eff=en, eraE_mean=em)
    w["Wc"] = bool(em > 0) and en >= 10
    beras = set(tm.era[tm.R >= BIG]) & {"A", "B", "C", "D", "E"} if len(tm) else set()
    extra["big_main_eras"] = len(beras)
    w["Wd"] = len(beras) >= 3
    w["We"] = main.get("p_tail", np.nan) <= 0.10
    failed = ",".join(k for k, v in c.items() if not v)
    if all(w.values()):
        return "WATCH", failed, extra
    return "FAIL", failed + "|" + ",".join(k for k, v in w.items() if not v), extra


def daily_t(t, lo, hi):
    return cell_metrics(t, lo, hi)["t_daily"] if len(t) else 0.0


def walk_forward(T_all):
    """§8.8: per family (setup x slice x side mode), pick (param, stop) by design daily t (ties: higher mean R), trade 2025;
    re-pick on 2022-2025, trade 2026-01-01..2026-10-14; stitched out-of-sample n, mean R, PF"""
    rows = []
    T = T_all[T_all.sim == "main"]
    y25, y26 = (dnum("2025-01-01"), dnum("2025-12-31")), (dnum("2026-01-01"), MAIN[1])
    for setup, cfg in SETUPS.items():
        for mode in cfg["modes"]:
            for sl in SLICES:
                sub = T[(T.setup == setup) & (T["mode"] == mode) & slice_mask(T, "A", sl)]
                picks = []
                for lo_hi in (DESIGN, (DESIGN[0], dnum("2025-12-31"))):
                    best = None
                    for p in cfg["params"]:
                        for v in STOPS:
                            t = sub[(sub.param == p) & (sub["stop"] == v) & (sub.sig_day >= lo_hi[0]) & (sub.sig_day <= lo_hi[1])]
                            mt = cell_metrics(t, *lo_hi)
                            key = (mt["t_daily"], mt["mean"] if np.isfinite(mt["mean"]) else -1e9)
                            if best is None or key > best[0]:
                                best = (key, p, v)
                    picks.append(best)
                f1 = sub[(sub.param == picks[0][1]) & (sub["stop"] == picks[0][2]) & (sub.sig_day >= y25[0]) & (sub.sig_day <= y25[1])]
                f2 = sub[(sub.param == picks[1][1]) & (sub["stop"] == picks[1][2]) & (sub.sig_day >= y26[0]) & (sub.sig_day <= y26[1])]
                oos = pd.concat([f1, f2])
                m = cell_metrics(oos, y25[0], y26[1])
                rows.append(dict(setup=setup, mode=mode, slice=sl, pick1=f"{picks[0][1]}|{picks[0][2]}",
                                 pick1_t=picks[0][0][0], pick2=f"{picks[1][1]}|{picks[1][2]}", pick2_t=picks[1][0][0],
                                 fold1_n=float(f1.w.sum()), fold2_n=float(f2.w.sum()), oos_n=m["n_eff"], oos_mean=m["mean"],
                                 oos_pf=m["pf"]))
    return pd.DataFrame(rows)


def sanity(T, coins, skipped):
    """§11 check 4"""
    lines = []
    for c in ("LUNA", "WAVES", "SRM", "LRC", "ICX"):
        cn = coins[c]
        lines.append(f"{c}: {cn.n} bars, {int(cn.live.sum())} live, last live {dstr(cn.day[-1])}, source {cn.source}")
    if len(T):
        for c, g_ in T.groupby("coin"):
            cn = coins[c]
            if not cn.live[g_.s.values].all():
                raise AssertionError(f"signal on a non-live bar: {c}")
        if not (T.D > 0).all():
            raise AssertionError("D <= 0 in a trade")
        for c, g_ in T.groupby("coin"):
            want = class_slip(c, COIN_INFO[c]["cls"])
            if abs(coins[c].slip - want) > 1e-15:
                raise AssertionError(f"slippage of {c}")
        lines.append(f"trades {len(T)}: all signal bars live, all D > 0, class slippage as §6; skipped (D <= 0): {len(skipped)}")
        if "hole" in T:
            hc = T[T.hole == True]
            lines.append(f"I14 delisting-hole forced closes: {len(hc)} trades "
                         f"({', '.join(f'{c} {n_}' for c, n_ in hc.coin.value_counts().items()) or 'none'})")
    for h_ in holes_of(coins):
        lines.append(f"calendar gap {h_['coin']}: {h_['last_before']} -> {h_['next_bar']}, {h_['missing_days']} missing days, "
                     f"{'DELISTING HOLE (I14: forced close, no entry across)' if h_['hole'] else f'not a hole (<= {HOLE_DAYS} d)'}")
    return lines


def holes_of(coins):
    """I14 data notes: every calendar gap inside each series (holes > HOLE_DAYS missing days are delisting holes)"""
    out = []
    for c, cn in coins.items():
        for i in np.flatnonzero(np.diff(cn.day) > 1):
            miss = int(cn.day[i + 1] - cn.day[i] - 1)
            out.append(dict(coin=c, last_before=dstr(cn.day[i]), next_bar=dstr(cn.day[i + 1]), missing_days=miss,
                            hole=bool(cn.hole_after[i])))
    return out


def run(args):
    states, sha = load_states(args.states_sha256)
    fz = freeze_guard(sha, args.states_sha256)
    print(f"freeze ok: states {sha}, code {fz['code_sha256']}, prereg {fz['prereg_checked']}", flush=True)
    os.makedirs(OUT, exist_ok=True)
    for fn in ("ranking_2022.csv", "inventory.csv", "fetch_log.txt", "states.csv"):   # §11: kept next to the results
        if os.path.exists(os.path.join(DATA, fn)):
            with open(os.path.join(DATA, fn), "rb") as a, open(os.path.join(OUT, fn), "wb") as b:
                b.write(a.read())
    t0 = time.time()
    coins = build_coins()
    cd = CtrlData(coins)
    allT, allS, allP, skipped = [], [], [], []
    cells = []
    for setup, cfg in SETUPS.items():
        for param in cfg["params"]:
            sigs, defined = all_signals(coins, setup, param)
            defined_by = {(c, f"{setup}|{param}"): defined[c] for c in coins}
            for stop_v in STOPS:
                for mode in cfg["modes"]:
                    rid = rule_id(setup, param, stop_v, mode)
                    T = pd.DataFrame(sim_rule(coins, sigs, setup, param, stop_v, mode, COSTS["base"], skipped))
                    Tst = pd.DataFrame(sim_rule(coins, sigs, setup, param, stop_v, mode, COSTS["stress"]))
                    Tsp = (pd.DataFrame(sim_rule(coins, sigs, setup, param, stop_v, mode, COSTS["spot"]))
                           if mode == "LONG" else pd.DataFrame())
                    T, Tst, Tsp = (annotate(x, states) for x in (T, Tst, Tsp))
                    ctrl = None
                    if len(T):
                        T = ctrl_order(T)
                        T["dkey"] = f"{setup}|{param}"
                        R, XD, _ = control_draws(T, cd, defined_by)
                        ctrl = (R, XD)
                    cells += evaluate_rule(rid, T, Tst, ctrl)
                    if len(Tsp):
                        allP.append(Tsp)
                    allT.append(T); allS.append(Tst)
                    print(f"{rid}: {len(T)} trades ({time.time() - t0:.0f}s)", flush=True)
    T = pd.concat(allT, ignore_index=True)
    Tst = pd.concat(allS, ignore_index=True)
    Tsp = pd.concat(allP, ignore_index=True) if allP else pd.DataFrame()
    C = pd.DataFrame(cells)
    C = add_spot(C, Tsp)
    C.to_csv(os.path.join(OUT, "cells.csv"), index=False)
    keep = ["rule", "coin", "cls", "side", "L", "w", "sim", "win", "sig_day_s", "entry_day_s", "exit_day_s", "s", "e", "x",
            "E", "X", "S0", "S_eff0", "D", "atr_s", "k", "target", "exit_type", "gross_R", "fee_R", "fund_R", "R", "hold",
            "era", "trend", "vol", "dom", "forced", "hole", "fallback", "collapsed", "uniA", "uniB", "leg1_exit_day", "leg1_X",
            "leg1_type", "leg1_R", "leg2_R", "setup", "param", "stop", "mode", "sig_day", "exit_day", "t_entry", "t_exit"]
    T[[k for k in keep if k in T]].to_csv(os.path.join(OUT, "trades.csv"), index=False)
    Tst[[k for k in keep if k in Tst]].to_csv(os.path.join(OUT, "trades_stress.csv"), index=False)
    if len(Tsp):
        Tsp[[k for k in keep if k in Tsp]].to_csv(os.path.join(OUT, "trades_spot.csv"), index=False)
    pd.DataFrame(skipped).to_csv(os.path.join(OUT, "skipped.csv"), index=False)
    wf = walk_forward(T)
    wf.to_csv(os.path.join(OUT, "wf.csv"), index=False)
    sel = select_cells(C)
    bands(sel, T, cd, coins, states)
    lines = sanity(T, coins, skipped)
    meta = dict(states_sha256=sha, code_sha256=fz["code_sha256"], frozen_states_sha256=fz["frozen_states_sha256"],
                prereg_checked=fz["prereg_checked"], holes=holes_of(coins),
                trades=len(T), cells=int(C.cell.nunique()), seconds=round(time.time() - t0),
                numba=HAVE_NUMBA, selected=sel, sanity=lines,
                verdicts=C[(C.uni == "A") & (C.window == "main")].verdict.value_counts().to_dict())
    json.dump(meta, open(os.path.join(OUT, "run_meta.json"), "w"), indent=1, default=str)
    print("\n".join(lines))
    print("verdicts:", meta["verdicts"])


def add_spot(C, Tsp):
    """§6 spot-long sensitivity (reported only): mean R per long cell and window with spot costs"""
    C["spot_mean"] = np.nan
    C["spot_n_eff"] = np.nan
    if not len(Tsp):
        return C
    for (rid, ), g_ in Tsp.groupby(["rule"]):
        for uni in ("A", "B"):
            for sl in SLICES:
                for wn in WINDOWS:
                    m = slice_mask(g_, uni, sl) & window_mask(g_, wn)
                    t = g_[m]
                    sel = (C.cell == f"{uni}|{sl}|{rid}") & (C.window == wn)
                    C.loc[sel, "spot_mean"] = wmean(t.R.values, t.w.values) if len(t) else np.nan
                    C.loc[sel, "spot_n_eff"] = float(t.w.sum()) if len(t) else 0.0
    return C


def select_cells(C):
    """the best design-t universe-A cell of each setup, plus every PASS and WATCH cell (§10 items 3, 5, 6)"""
    A = C[(C.uni == "A")]
    des = A[A.window == "design"]
    sel = []
    for setup in SETUPS:
        d = des[des.rule.str.startswith(setup + "|")]
        if len(d):
            sel.append(d.sort_values(["t_daily", "mean"], ascending=False).cell.iloc[0])
    main = A[A.window == "main"]
    sel += list(main[main.verdict.isin(["PASS", "WATCH"])].cell)
    return list(dict.fromkeys(sel))


def bands(sel, T, cd, coins, states):
    """equity curves (§8.4) of the selected cells: actual, control median and 5-95% band, BTC buy-and-hold"""
    os.makedirs(os.path.join(OUT, "bands"), exist_ok=True)
    btc = coins["BTC"]
    for cell in sel:
        uni, sl, rid = cell.split("|", 2)
        setup, param = rid.split("|")[:2]
        Tr = ctrl_order(T[T.rule == rid].copy())
        _, defined = all_signals(coins, setup, param)
        Tr["dkey"] = f"{setup}|{param}"
        R, XD, _ = control_draws(Tr, cd, {(c, f"{setup}|{param}"): defined[c] for c in coins})
        m = np.flatnonzero(slice_mask(Tr, uni, sl) & window_mask(Tr, "main"))
        lo, hi = MAIN[0], DATA_END
        days = np.arange(lo, hi + 1)
        t = Tr.iloc[m]
        lg = lambda x: np.log1p(np.maximum(x, -1 + 1e-12))      # a trade below -200R would wipe the account: floor, no NaN
        eq = np.zeros(len(days))
        np.add.at(eq, t.exit_day.values - lo, lg(RISK * t.w.values * t.R.values))
        act = 100 * np.exp(np.cumsum(eq))
        w = Tr.w.values[m]
        ctl = np.zeros((R.shape[0], len(days)))
        for j in range(R.shape[0]):
            np.add.at(ctl[j], XD[j, m] - lo, lg(RISK * w * R[j, m]))
        ctl = 100 * np.exp(np.cumsum(ctl, axis=1))
        pos = np.searchsorted(btc.day, days, side="right") - 1
        bh = btc.C[pos] / btc.C[pos[0]] * 100
        np.savez(os.path.join(OUT, "bands", cell.replace("|", "_") + ".npz"), days=days, actual=act,
                 p05=np.percentile(ctl, 5, axis=0), p50=np.percentile(ctl, 50, axis=0), p95=np.percentile(ctl, 95, axis=0),
                 btc=bh)


# ---------------------------------------------------------------- report (§10)
def report(args):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    C = pd.read_csv(os.path.join(OUT, "cells.csv"), keep_default_na=False, na_values=[""])
    T = pd.read_csv(os.path.join(OUT, "trades.csv"), keep_default_na=False, na_values=[""], low_memory=False)
    md = lambda x: str(x).replace("|", "\\|")                 # pipes inside markdown table cells
    wf = pd.read_csv(os.path.join(OUT, "wf.csv"))
    meta = json.load(open(os.path.join(OUT, "run_meta.json")))
    sel = meta["selected"]
    os.makedirs(os.path.join(OUT, "equity"), exist_ok=True)
    L = []
    P = L.append
    P(f"# Swing-trading backtest: results ({dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC)\n")
    P(f"Commit 1 `{args.commit1 or '?'}`, commit 2 `{args.commit2 or '?'}`, states.csv sha256 `{meta['states_sha256']}`. "
      f"Bar: design daily t >= {T_BAR} (N = {N_TESTS}). Numba {meta['numba']}.\n")
    P(f"Code of the run: swing_lab.py sha256 `{meta.get('code_sha256', '?')}` (compare with `git show <commit 2>:tools/swing_lab.py "
      f"| sha256sum`); FROZEN_STATES_SHA256 `{meta.get('frozen_states_sha256', '?')}`; prereg check: "
      f"{meta.get('prereg_checked', '?')}. Report written by code sha256 `{code_sha256()}`.\n")
    coins = build_coins()
    fb = [f"{c} (perp bars {dstr(cn.day[0])}..{dstr(cn.day[-1])})" for c, cn in coins.items() if cn.source == "perp"]
    P(f"Perp-fallback coins (§5.3): {', '.join(fb) or 'none'}. Data inventory: data/inventory.csv; fetch notes: data/fetch_log.txt.\n")
    A = C[C.uni == "A"]
    main = A[A.window == "main"]
    vc = main.verdict.value_counts().to_dict()
    P(f"**Universe-A cells: PASS {vc.get('PASS', 0)}, WATCH {vc.get('WATCH', 0)}, FAIL {vc.get('FAIL', 0)}** "
      f"(of {main.cell.nunique()}).\n")
    P("## Per-setup table (main window unless stated; best design-t cell per side mode plus every PASS/WATCH cell)\n")
    P("| Cell | n | win % | mean R | PF | max DD R | design t | holdout mean R | p_mean | top-5 share | big wins (eras) | TUW d | verdict |")
    P("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    des = A[A.window == "design"].set_index("cell")
    hol = A[A.window == "holdout"].set_index("cell")
    mi = main.set_index("cell")
    rowsel = []
    for setup, cfg in SETUPS.items():
        for mode in cfg["modes"]:
            d = des[des.rule.str.startswith(setup + "|") & des.rule.str.endswith("|" + mode)]
            if len(d):
                rowsel.append(d.sort_values(["t_daily", "mean"], ascending=False).index[0])
    rowsel += [c for c in main[main.verdict.isin(["PASS", "WATCH"])].cell]
    for cell in dict.fromkeys(rowsel):
        m = mi.loc[cell]
        P(f"| {md(cell)} | {m.n_eff:.1f} | {100 * m.win:.0f} | {m['mean']:+.3f} | {m.pf:.2f} | {m.mdd:.1f} | {des.loc[cell].t_daily:.2f} | "
          f"{hol.loc[cell]['mean']:+.3f} | {m.p_mean:.3f} | {m.top5 if pd.notna(m.top5) else float('nan'):.2f} | "
          f"{m.big:.1f} ({m.big_eras if isinstance(m.big_eras, str) else ''}) | {int(m.tuw)} | {m.verdict} {md(m.failed) if isinstance(m.failed, str) else ''} |")
    P("\n## Per-coin-class table (universe A, pooled over parameter values; two-sided setups in BOTH mode)\n")
    P("| Setup | Stop | Class | n | mean R | PF | design t | holdout mean R |")
    P("|---|---|---|---|---|---|---|---|")
    TA = T[(T.uniA == True) & (T.sim == "main")]
    for setup, cfg in SETUPS.items():
        mode = "BOTH" if "BOTH" in cfg["modes"] else cfg["modes"][0]
        for v in STOPS:
            for cls in ("LARGE", "MID", "LOW"):
                t = TA[(TA.setup == setup) & (TA["mode"] == mode) & (TA["stop"] == v) & (TA.cls == cls)]
                mt = cell_metrics(t, *MAIN); mdes = cell_metrics(t[t.win == "design"], *DESIGN)
                mh = cell_metrics(t[t.win == "holdout"], *HOLDOUT)
                P(f"| {setup} | {v} | {cls} | {mt['n_eff']:.1f} | {mt['mean']:+.3f} | {mt['pf']:.2f} | {mdes['t_daily']:.2f} | {mh['mean']:+.3f} |")
    P("\nCollapsed-coin cut (LUNA, WAVES) and mean R per coin (universe A, main window, all cells pooled per setup):\n")
    P("| Setup | collapsed n / mean R | others n / mean R | " + " | ".join(c for c, _, _, u in COINS if "A" in u) + " |")
    P("|---|---|---|" + "---|" * sum("A" in u for *_, u in COINS))
    for setup in SETUPS:
        t = TA[TA.setup == setup]
        a_, b_ = t[t.collapsed == True], t[t.collapsed == False]
        per = [wmean(t[t.coin == c].R.values, t[t.coin == c].w.values) if (t.coin == c).any() else float("nan")
               for c, _, _, u in COINS if "A" in u]
        P(f"| {setup} | {a_.w.sum():.0f} / {wmean(a_.R.values, a_.w.values) if len(a_) else float('nan'):+.3f} | "
          f"{b_.w.sum():.0f} / {wmean(b_.R.values, b_.w.values) if len(b_) else float('nan'):+.3f} | "
          + " | ".join(f"{x:+.3f}" for x in per) + " |")
    P("\nDOM state (descriptive only, §7.2): universe A, main window, pooled over parameters and stop variants "
      "(two-sided setups in BOTH mode): n / mean R in ALT and BTC seasons\n")
    P("| Setup | Class | ALT n / mean R | BTC n / mean R |")
    P("|---|---|---|---|")
    for setup, cfg in SETUPS.items():
        mode = "BOTH" if "BOTH" in cfg["modes"] else cfg["modes"][0]
        for cls in ("LARGE", "MID", "LOW"):
            t = TA[(TA.setup == setup) & (TA["mode"] == mode) & (TA.cls == cls)]
            cellv = []
            for dom in ("ALT", "BTC"):
                x = t[t.dom == dom]
                cellv.append(f"{x.w.sum():.0f} / {wmean(x.R.values, x.w.values) if len(x) else float('nan'):+.3f}")
            P(f"| {setup} | {cls} | " + " | ".join(cellv) + " |")
    P("\n## Per-regime table (selected cells: n / mean R / win % / big wins)\n")
    cuts = [("era", e) for e in "ABCDE"] + [("era", e) for e in ("X1", "X2", "X3", "X4")] + \
           [("trend", s) for s in ("BULL", "BEAR")] + [("tv", f"{a}-{b}") for a in ("BULL", "BEAR") for b in ("CALM", "VOLATILE")]
    P("| Cell | " + " | ".join(v for _, v in cuts) + " |")
    P("|---|" + "---|" * len(cuts))
    for cell in sel:
        uni, sl, rid = cell.split("|", 2)
        t = T[(T.rule == rid) & slice_mask(T, uni, sl)]
        t = t.assign(tv=t.trend.astype(str) + "-" + t.vol.astype(str))
        cellv = []
        for col, v in cuts:
            x = t[t[col] == v]
            cellv.append(f"{x.w.sum():.0f}/{wmean(x.R.values, x.w.values) if len(x) else float('nan'):+.2f}/"
                         f"{100 * (x.w[x.R > 0].sum() / x.w.sum()) if len(x) else float('nan'):.0f}/{x.w[x.R >= BIG].sum():.0f}")
        P(f"| {md(cell)} | " + " | ".join(cellv) + " |")
    P("\nMarket context: equal-weight buy-and-hold return of each class per era (coins alive at the era start):\n")
    P("| Era | " + " | ".join(("LARGE", "MID", "LOW")) + " |")
    P("|---|---|---|---|")
    for name, a, b in ERAS_MAIN + ERAS_EXT:
        vals = []
        for cls in ("LARGE", "MID", "LOW"):
            rets = []
            for c, k, _, u in COINS:
                if k != cls or "A" not in u:
                    continue
                cn = coins[c]
                i0 = np.searchsorted(cn.day, dnum(a)); i1 = np.searchsorted(cn.day, dnum(b), side="right") - 1
                if i0 < cn.n and i1 > i0 and cn.day[i0] <= dnum(a) + 3:
                    rets.append(cn.C[i1] / cn.O[i0] - 1)
            vals.append(f"{100 * np.mean(rets):+.0f}% ({len(rets)})" if rets else "-")
        P(f"| {name} | " + " | ".join(vals) + " |")
    P("\n## Recurrence of big wins (selected cells)\n")
    st, _ = load_states()
    st_main = st[(st.d >= MAIN[0]) & (st.d <= MAIN[1])]
    spells = []
    cur, start = None, None
    for d_, s_ in zip(st_main.d.values, st_main.trend.values):
        if s_ != cur:
            if cur is not None:
                spells.append((start, prev, cur))
            cur, start = s_, d_
        prev = d_
    spells.append((start, prev, cur))
    long_sp = [s for s in spells if s[1] - s[0] + 1 >= 30]
    for cell in sel:
        uni, sl, rid = cell.split("|", 2)
        t = T[(T.rule == rid) & slice_mask(T, uni, sl)]
        bw = t[t.R >= BIG]
        eras_m = sorted(set(bw[bw.sim == "main"].era))
        eras_x = sorted(set(bw[bw.sim == "ext"].era))
        hit = sum(any((bw.sig_day >= a) & (bw.sig_day <= b) & (bw.sim == "main")) for a, b, _ in long_sp)
        P(f"- `{cell}`: main eras with a big win {len(eras_m)}/5 ({','.join(eras_m)}); TREND spells >= 30 d with one "
          f"{hit}/{len(long_sp)}; extension eras {','.join(eras_x) or '-'}")
    P("\n## Walk-forward (informational, §8.8): stitched out-of-sample 2025 + 2026\n")
    P("| Setup | Mode | Slice | pick 2022-24 | pick 2022-25 | OOS n | OOS mean R | OOS PF |")
    P("|---|---|---|---|---|---|---|---|")
    for _, r in wf.iterrows():
        P(f"| {r.setup} | {r['mode']} | {r.slice} | {md(r.pick1)} (t {r.pick1_t:.2f}) | {md(r.pick2)} (t {r.pick2_t:.2f}) | {r.oos_n:.1f} | "
          f"{r.oos_mean:+.3f} | {r.oos_pf:.2f} |")
    P("\n## Equity curves (0.5% risk x w per trade, compounded; control band 5-95%)\n")
    for cell in sel:
        fn = os.path.join(OUT, "bands", cell.replace("|", "_") + ".npz")
        if not os.path.exists(fn):
            continue
        z = np.load(fn)
        x = z["days"].astype("datetime64[D]")
        fig, ax = plt.subplots(figsize=(9, 4.5))
        ax.fill_between(x, z["p05"], z["p95"], color="#bbbbbb", alpha=0.5, label="random entries 5-95%")
        ax.plot(x, z["p50"], color="#777777", lw=1, label="random entries median")
        ax.plot(x, z["btc"], color="#d9a400", lw=1, label="BTC buy-and-hold")
        ax.plot(x, z["actual"], color="#1f4e9c", lw=1.6, label=cell)
        ax.set_yscale("log"); ax.set_ylabel("equity (start 100)"); ax.legend(fontsize=7, loc="upper left"); ax.grid(alpha=0.3)
        fig.tight_layout()
        png = os.path.join(OUT, "equity", cell.replace("|", "_") + ".png")
        fig.savefig(png, dpi=110); plt.close(fig)
        P(f"- `{cell}`: final equity {z['actual'][-1]:.1f} (= {ACCOUNT * z['actual'][-1] / 100:.1f} USDT from {ACCOUNT:.0f}), "
          f"control median {z['p50'][-1]:.1f}, BTC {z['btc'][-1]:.1f} -> {os.path.basename(png)}")
    P("\n## Auto summary (numbers for the owner page)\n")
    best = main.sort_values("t_daily", ascending=False).head(5)
    for _, r in best.iterrows():
        P(f"- {r.cell}: main n {r.n_eff:.0f}, mean {r['mean']:+.3f}R, PF {r.pf:.2f}, daily t {r.t_daily:.2f}, verdict {r.verdict}")
    P("\n## Data notes and implementation choices\n")
    P("Calendar gaps inside the series (I14: more than "
      f"{HOLE_DAYS} missing days = delisting hole, forced close at the last bar before it, no entry across it):\n")
    for h_ in meta.get("holes", []):
        P(f"- {h_['coin']}: {h_['last_before']} -> {h_['next_bar']}, {h_['missing_days']} missing days"
          f"{' (delisting hole)' if h_['hole'] else ''}")
    P("\nImplementation choices (verbatim from tools/swing_lab.py; I1-I3, I8, I12-I14 are in the prereg appendix):\n")
    P("```")
    P(ilist_text())
    P("```")
    P("\nSanity lines (§11 check 4):\n")
    for s in meta.get("sanity", []):
        P("- " + s)
    open(os.path.join(OUT, "report.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L[:12]))
    print("report:", os.path.join(OUT, "report.md"))


# ---------------------------------------------------------------- causality harness (§11 check 2)
def trade_key(tr):
    return (tr["coin"], tr["L"], tr["s"])


def compare_truncated(full_trades, cut_trades, cut_day):
    """every trade with a signal before the cut must be identical: entry bar and fill, and its exit if that is before the cut"""
    a = {trade_key(t): t for t in full_trades if t["sig_day"] < cut_day}
    b = {trade_key(t): t for t in cut_trades if t["sig_day"] < cut_day}
    errs = []
    for k in set(a) | set(b):
        if k not in a or k not in b:
            errs.append(f"trade {k} only in {'full' if k in a else 'truncated'}")
            continue
        x, y = a[k], b[k]
        if x["e"] != y["e"] or abs(x["E"] / y["E"] - 1) > 1e-12 or abs(x["D"] / y["D"] - 1) > 1e-12 or x["side"] != y["side"]:
            errs.append(f"entry differs {k}")
        if x["exit_day"] < cut_day:
            if x["x"] != y["x"] or abs(x["X"] / y["X"] - 1) > 1e-12 or x["exit_type"] != y["exit_type"] or \
                    abs(x["R"] - y["R"]) > 1e-9:
                errs.append(f"exit differs {k}: full {x['exit_day']} {x['X']} {x['exit_type']} vs cut {y['exit_day']} {y['X']} {y['exit_type']}")
    return errs


SIG_FIELDS = ("long", "short", "xl", "xs", "nl", "ns", "tl", "ts", "M")


def compare_signals(gf, gc, n):
    """stricter than §11 item 2: every signal array must agree on all bars up to and including the cut bar (a one-bar
    look-ahead changes the signal at the cut bar itself, which the trade comparison alone cannot see)"""
    bad = []
    for k in SIG_FIELDS:
        a, b = getattr(gf, k), getattr(gc, k)
        if a is None and b is None:
            continue
        a, b = np.asarray(a)[:n], np.asarray(b)[:n]
        if a.dtype == bool:
            same = a == b
        else:
            same = (a == b) | (np.isnan(a) & np.isnan(b))
        if not same.all():
            bad.append(f"{k} at bar {int(np.flatnonzero(~same)[0])}")
    return bad


def causality_check(coins_full, make_truncated, cut_days, rules_list=None, win=MAIN, verbose=True):
    """run every rule on the full data and on data truncated at each cut; returns a list of differences (empty = causal)"""
    rules_list = rules_list or rules()
    errs = []
    full = {}
    fsig = {}
    for setup in dict.fromkeys(r[0] for r in rules_list):
        for param in SETUPS[setup]["params"]:
            sigs, _ = all_signals(coins_full, setup, param)
            fsig[(setup, param)] = sigs
            for (s_, p_, v, m) in [r for r in rules_list if r[0] == setup and r[1] == param]:
                for c in coins_full:
                    for L in (S01_L if setup == "S01" else (0,)):
                        full[(s_, p_, v, m, c, L)] = simulate(coins_full[c], sigs[(c, L)], v, m, win)
    for cut in cut_days:
        coins_cut = make_truncated(cut)
        for setup in dict.fromkeys(r[0] for r in rules_list):
            for param in SETUPS[setup]["params"]:
                sigs, _ = all_signals(coins_cut, setup, param)
                for (c, L), g in sigs.items():
                    for x in compare_signals(fsig[(setup, param)][(c, L)], g, coins_cut[c].n):
                        errs.append(f"cut {dstr(cut)} {setup}|{param} {c} L{L}: signal differs: {x}")
                for (s_, p_, v, m) in [r for r in rules_list if r[0] == setup and r[1] == param]:
                    for c in coins_cut:
                        for L in (S01_L if setup == "S01" else (0,)):
                            got = simulate(coins_cut[c], sigs[(c, L)], v, m, win) if coins_cut[c].n >= 2 else []
                            e_ = compare_truncated(full[(s_, p_, v, m, c, L)], got, cut)
                            errs += [f"cut {dstr(cut)} {s_}|{p_}|{v}|{m} {c}: {x}" for x in e_]
        if verbose:
            print(f"cut {dstr(cut)}: {len(errs)} differences so far", flush=True)
    return errs


def causality(args):
    _, sha = load_states(args.states_sha256)                 # setups run on real data: only after commit 2 (§0)
    fz = freeze_guard(sha, args.states_sha256)
    os.makedirs(OUT, exist_ok=True)
    rng = np.random.default_rng(args.seed)
    cuts = np.sort(rng.integers(MAIN[0] + 30, DATA_END - 5, args.cuts))
    coins = build_coins()
    errs = causality_check(coins, lambda cut: build_coins(cut_day=int(cut)), [int(c) for c in cuts])
    print(f"causality: {len(errs)} differences over {len(cuts)} cuts", *errs[:50], sep="\n")
    open(os.path.join(OUT, "causality.txt"), "w").write(f"code sha256 {fz['code_sha256']}, states sha256 {sha}\n"
                                                         f"cuts {[dstr(c) for c in cuts]}\n{len(errs)} differences\n" +
                                                         "\n".join(errs) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    f = sp.add_parser("fetch"); f.add_argument("--coins", default=None)
    sp.add_parser("regimes")
    r = sp.add_parser("run"); r.add_argument("--states-sha256", required=True)
    p = sp.add_parser("report"); p.add_argument("--commit1", default=""); p.add_argument("--commit2", default="")
    c = sp.add_parser("causality"); c.add_argument("--states-sha256", required=True); c.add_argument("--cuts", type=int, default=20)
    c.add_argument("--seed", type=int, default=17)
    a = ap.parse_args(argv)
    {"fetch": fetch, "regimes": regimes, "run": run, "report": report, "causality": causality}[a.cmd](a)


if __name__ == "__main__":
    main()
