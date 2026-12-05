"""Batch-2 trading setups backtest (owner 17 Oct 2026: "Check for more trading setups"). The spec is
docs/research/2026-10-17_batch2_prereg.md; section numbers below (§) refer to it. Research only, on the lab VM (survivor-lab,
/opt/lab/research/batch2): public Binance data only, no keys, no orders, nothing on the laptop.

    python batch2_lab.py fetch        §10.2 stage 0/1 extras that batch2_fetch.py does not do: um 1d klines (warm-up and
                                      overlap check), 2021-11/12 warm-up months (1h/4h klines, 1h premium, fundingRate),
                                      the spot S3 listing (spot_pairs). Uses batch2_fetch.py (same folder) and its lock.
    python batch2_lab.py rank         §2.2-§2.3: segments.csv + ranks.csv (QV only, no setup)
    python batch2_lab.py freeze       §0 step 3, §10.3: rank + spot_pairs.csv, ann_seen.csv, states.csv, merged funding,
                                      freeze readings (Appendix A) and manifest.json; prints every hash
    python batch2_lab.py run          §3-§9: every cell, controls, PASS/WATCH (after commit 2 only; fetches stage 2 first)
    python batch2_lab.py report [--commit1 H --commit2 H]   §9: tables, equity PNGs, auto summary
    python batch2_lab.py causality [--cuts 20]               §10.5 check 2 on the real data (after commit 2 only)

FREEZE (§0): `run` and `causality` refuse to start unless FROZEN_MANIFEST_SHA256, FROZEN_RANKS_SHA256 and
FROZEN_STATES_SHA256 (constants below, set at commit 2) are set and equal the sha256 of data/frozen/manifest.json,
data/frozen/ranks.csv and data/frozen/states.csv, every file listed in manifest.json still has its hash, and the prereg
file (BATCH2_PREREG, ../docs/research/ or next to this file; REQUIRED: a missing prereg is a refusal) holds the same three
hashes in its Appendix A lines. Every output records sha256(batch2_lab.py) (run_meta.json, report.md and a code_sha256
column in every CSV).

Implementation readings (J codes; each keeps the rule text; printed verbatim in the report for the §10.5 blind replicator):
  J1  Freeze constants: the prereg names FROZEN_MANIFEST_SHA256 and FROZEN_STATES_SHA256, the batch task names
      FROZEN_RANKS_SHA256; all three are required (the manifest already covers ranks.csv; the extra one is a second lock).
  J2  Funding merge (§10.2): priority funding.pkl > /opt/lab/data/funding/um > archive zips > REST, settlement time =
      calc_time rounded to the nearest hour, re-merged at freeze from batch2_fetch's funding_raw.parquet (batch2_fetch's
      own funding_merged.parquet used archive first and is not used). Rows with a NaN rate are dropped.
  J3  Default funding slot (§2.7): a 00/08/16 UTC slot inside a segment's life is "missing" when the coin has no real
      settlement in (slot - 8 h, slot]; it charges 0.01% x P(slot) to longs AND shorts.
  J4  Recursive indicators (Wilder ATR14, EMA20) run on the segment's live bars of that timeframe only (a missing or
      non-live bar is skipped and has no value; TR then uses the previous live close); ATR14 is usable from the 42nd live
      bar of the segment (the burn-in counts live bars), EMA20 from the 20th (prereg §2.4 as clarified before commit 1).
      Window rules ("bars a..b all live", SMA_n, M20, sd windows, returns) use the time grid, where a missing bar is not
      live. r_u = ln(C_u / C_{u-1}) on the grid.
  J5  A missing bar inside a segment (time grid hole of <= 7 days) has no event; an exit scheduled for its open (time,
      signal, funding stop, rebalance) runs at the next present bar's open.
  J6  A void signal (entry bar missing or not live) is dropped before slots are allocated and logged. A trade skipped after
      its fill because D <= 0 keeps its slot decision (no other signal takes the slot) and is logged.
  J7  §2.5 "a coin whose position exits at an open is never re-entered at that same open" also applies to books: a leg that
      exits at a rebalance open (gap stop, funding stop, deselection or side switch) is not re-entered at that open (void,
      logged). Carry-over (§2.7) is not an exit for this rule.
  J8  A funding stop decided at the close before a rebalance open beats carry-over: the leg exits with costs.
  J9  R1: on a rebalance day with no book (fewer than 8 eligible), the previous legs exit at that open (their 1-day or
      7-day hold has ended). B04: legs always expire at O_{t+28}, whether or not that Monday starts a cohort.
  J10 Cost stress (PASS check 5): a full re-simulation with fees and slippage x 2 and the trade's funding x 2 when its
      running total is a cost to the position (x 1 when income); the funding stop sees the stressed funding. The
      entry-slippage stress (B01, B01I, B03) is a separate re-simulation with base costs and only the entry slippage changed.
  J11 Spot sensitivity: 0.10% fee on every fill (the B03 target included), slippage unchanged, no funding and no funding
      stop; trades whose base has no spot pair in the entry month are dropped after the simulation.
  J12 B05 A1: interval_i = the rounded spacing in hours between settlement i and the previous real settlement (which may
      lie before the 72 h window); a settlement without any predecessor (the coin's first real settlement) is not used
      (nor counted toward the 3). Condition (5) needs the last two real settlements; when only one exists the setup is
      undefined (no setup).
  J13 Control "non-trigger eligibility" (§6.3): B01/B01I tier, listing age, live window, ATR (B01I also its live window
      t-61..t with BTC, its BTC calm filter is a trigger part and is NOT applied, its announcement filter IS applied);
      B03 tier, listing age, live window t-K-1..t, ATR (F1 is a trigger part); B05 tier, listing age, ATR, filters (4)-(5)
      (rally, extension and crowding arm are trigger parts); R2 TOP20 membership, ATR. Volume arms of B01 are trigger parts.
  J14 Control "not within 5 days of any actual entry" = |open time of r - entry time of the actual entry| <= 5 days.
  J15 R2 n_t counts the subs open at the close of t except one whose 365-bar time exit falls on O_{t+1}, plus the subs
      signalled at the close of t (also when that sub's entry is later skipped because D <= 0). n_t is -1 (no close) on a
      missing bar; R2's signal exit needs a close with 0 <= n_u < k.
  J16 R2 entries need ATR14_t defined (entries are identical across the three stops, and S1 needs it).
  J17 Announcements: ann time = the row's release time at full precision, events.csv ann_ms // 1000 (ann_utc is the same
      time floored to the minute; read_events checks 0 <= ann_ms - ann_utc < 60 s), so a notice released at 00:00:40 is
      not known at a 00:00:00 fill; effective time = max(ann time, ann_seen_utc) by announcement code (ann_seen_utc as
      written, minute resolution); an event's sym maps to the identity of that symbol's segment whose life covers the
      effective day (else the last segment that started before it). All event types (delist, fut_delist, monitor) count.
  J18 Intrabar stamps (rule text, §2.6/§2.7): every take-profit and target fill is an intrabar fill stamped at open + half
      bar, also when the bar opens through it (B05: O_u <= TP fills at O_u x (1 + s)); the stop-first tie rule applies
      to such a bar as to any other.
  J19 Uncounted (report-only) cells get no random control (p_mean is reported as blank).
  J20 B04: a cell's statistics pool the trades of its four offset paths (weight 1 per trade); check 11 and executability
      are per offset.
  J21 B04 JT replication (uncounted): 4 offsets x 5 names per side, w = 1/4 per trade, S2; LS needs >= 10 names left after
      the volatility cut, LONG >= 6.
  J22 Daily warm-up bars before a symbol's first daily.npz day come from data/klines_1d/{SYM}.parquet when `fetch` wrote
      them; a symbol without them starts at its first daily.npz day.
  J23 The bar parquet files are hashed into manifest.json as fetched (not rewritten); the data end and the LUNA cut are
      applied when they are loaded.
  J24 B03 premium = the fetched archive premiumIndexKlines 1h close; sl2-perp-premium is used only for the freeze
      overlap check.
  J25 R2's uncounted 25% vol-target sizing is not run: the rule is not specified beyond its name.
  J26 MTM marks: a coin's daily close is carried forward over a missing day inside its segment.
  J27 Exit-day t (swing §8.2): window start to max(window end, last exit day), zero-filled (swing I10). MTM t (§6.2): window
      start to the last exit day of the window's trades.
  J28 Listing age of an intraday signal = days from the listing date to the UTC date of the signal bar's open.
  J29 Book legs: slippage class from the rank in force at the signal bar (day t-1); tier eligibility from t's month (§3.4,
      §3.6).
  J30 B03 target: the resting sell limit fills at exactly C_{t-1} whenever H_u >= C_{t-1} x 1.0005, even when O_u is already
      above it (the rule text; the conservative reading).
  J31 B01 maker entry and B03 post-only entry (report-only): fill when the entry bar trades through by 5 bp, stamped
      intrabar (open + half bar); the hard stop is checked on that bar after the fill.
  J32 §2.5 caps: a position counts against the cap at the close of u unless its exit is a scheduled market exit at
      O_{u+1}; a stop that gaps at O_{u+1} is not known at the close and still counts.
  J33 R2's uncounted sub-trade ensemble: each lookback L is its own book (one position per coin, no cap) on TOP20 members
      at the signal day: entry O_{t+1} when C_t > max(C_{t-L..t-1}), natural stop M_t ratcheted by the L-channel mid at
      every close, time exit O_{e+365}, w = 1/9, the batch-2 cost model (funding stop included, unlike swing S01).
  J34 Spot route and spot sensitivity: the spot pair is {base}USDT with the symbol's own base after the B.3 multiplier
      strip (1000PEPEUSDT -> PEPEUSDT), never an inherited rename identity; a pair "existed in the entry month" when the
      S3 listing has its 1d monthly file for that month (2026-10: when it has 2026-09).
  J35 Frozen files live in data/frozen/ (ranks, segments, spot_pairs, ann_seen, states, manifest.json, funding/{SYM}.csv);
      the prereg's data/states.csv and data/funding/{SYM}.csv are these files (data/funding/ already holds the fetch's
      own merge, which is not used).
  J36 R1 report-only rows: top-30 = rank_all 1-30 (BTC/ETH included); DV <= 1 = QV_{t-1} / mean(QV_{t-31..t-2}) <= 1
      with bars t-31..t-1 live; vol-scaled F = F / sd(r_{t-60..t-1}) with bars t-61..t-1 live.
  J37 Report-only market-wide flags: B01 BTC z_t <= -1.5 (z as in §3.2); B03 BTC z <= -2 on the same bar and timeframe
      with the running-sum sd (a flag, not a rule).
  J38 Walk-forward families (§6.6): B01, B01I, B03 (1h and 4h together), B05, R2 per tier; B04 and R1 per side arm.
  J39 Book limits (§7) are applied in entry-time order and, at one entry time, in the cell's tie order; a carried leg
      re-opens at its rebalance and is checked again like any entry (exits at an open come before entries at it).
  J40 Exit labels when several scheduled exits are decided for the same open (the fill, funding and R are the same): the
      order of the §3 exit lists, i.e. close-based signal exit (B01 SMA5, R2 n < k) > time exit > funding stop. R2's
      fresh-crossing rule therefore does not apply to a trade whose signal exit fell on the same open as its funding stop.
      Books (J8) keep 'fstop' over a rebalance / expiry exit (the funding stop is what removes the carry-over).
  J41 B05 A2: the metrics row search window is closed, create_time in [tau - 15 min - 60 min, tau - 15 min].
  J42 B05 slippage class (§2.7 "tier in force at the signal bar"): the rank in force at the trigger bar s; tier
      membership (SA counted, LA report-only) is the rank in force at the arming close t0 (§3.5).
  J43 R2 virtual subs (follow swing S01, whose series skips missing bars): a sub signalled at a close enters at the next
      present bar's open, live or not (a missing bar inside the segment is skipped, as in swing); "a sub whose L window is
      undefined is flat" applies to opening: an open sub stays open while its M_u window is undefined, and its trail T
      does not rise at such a close. The netted R2 trades keep §2.5 (a non-live or missing entry bar is void).
  J44 Random control, event setups (§6.3): a trade without a valid draw in a set (no eligible bar, D <= 0 or no exit)
      is left out of that set's mean R; the set's big-win count is scaled to the actual trade count, B_j x n_actual /
      n_drawn(j) (weights), before p_tail and the tail capture (identical to the plain count when every trade has a
      draw). cells.csv reports ctrl_nodraw (trades with no eligible bar) and ctrl_nan_share (all missing draws).
  J45 Catalogue coverage flags (report-only): ann_cov = the announcement look-back starts before full coverage (B01I
      signal day <= 2022-04-06; books t < 2022-05-04); ann_end = the window ends after the catalogue's last row (the
      latest ann time in events.csv, recorded at freeze), so later announcements cannot exclude the trade.
  J46 Books (B04, R1): eligibility uses the daily rules only; a coin without a 4h series stays eligible (vol cut, N,
      ranking) and its selected leg is void (no entry bar), logged like every other void leg (J6, J7, D <= 0).
  J47 B03 target (prereg §3.3 as frozen): placed at O_e only if C_{t-1} > E x 1.0005, the same rule as the §6.3 control;
      otherwise the trade has no target (time, funding stop, stop). Once placed it rests until exit: PERCENT_PRICE bounds a
      SELL limit only from below (price >= mark x multiplierDown), so a target above the market is always accepted. The
      tgt_le_E flag is kept in trades.csv and is always False.
  J48 Data coverage of the tiers (freeze reading, logged by run): per month, ranked coins with alt_rank <= 148 and a live
      daily bar in that month but no 4h bar in it, and alt_rank <= 98 without 1h bars or 1h premium in it.
"""
import os, sys, io, re, json, math, time, glob, gzip, shutil, hashlib, argparse, datetime as dt, heapq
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

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("BATCH2_BASE", "/opt/lab/research/batch2")
DATA = os.path.join(BASE, "data")
FROZEN = os.path.join(DATA, "frozen")
OUT = os.path.join(BASE, "out")
REG = "/opt/lab/research/regimes"
NPZ = os.path.join(REG, "daily.npz")
EVENTS = "/opt/lab/research/r7/delist/events.csv"
UNLOCKS = "/opt/lab/research/r7/unlocks/events.csv"
XINFO = "/opt/lab/research/events/meta/fapi_exchangeInfo_20261008.json"
STATES_SRC = "/opt/lab/research/swing17/data/states.csv"
PAPER_STATE = "/opt/lab/paper/state.json"
PAPER_JSON = "/opt/lab/paper/paper.json"
SL2_PREM = "/opt/lab/research/sl2-perp-premium/data"
PREREG_NAME = "2026-10-17_batch2_prereg.md"

DAY = 86400
H1 = 3600
BLEN = {"1d": DAY, "4h": 4 * H1, "1h": H1}


def dnum(s):
    """'YYYY-MM-DD' -> days since 1970-01-01 (UTC)"""
    return int(np.datetime64(s, "D").astype(np.int64))


def dstr(d):
    return str(np.datetime64(int(d), "D"))


def month_of_day(d):
    """month index (months since 1970-01) of day number(s) d"""
    return np.asarray(d, np.int64).astype("datetime64[D]").astype("datetime64[M]").astype(np.int64)


def month_first_day(m):
    return int(np.datetime64(int(m), "M").astype("datetime64[D]").astype(np.int64))


def mstr(m):
    return str(np.datetime64(int(m), "M"))


# ---------------------------------------------------------------- frozen constants (§2, §5, §6, §7, §8)
DATA_END = dnum("2026-10-14")                                # the last daily.npz day (§2.1)
MAIN = (dnum("2022-01-01"), DATA_END)
DESIGN = (dnum("2022-01-01"), dnum("2024-12-31"))
HOLDOUT = (dnum("2025-01-01"), DATA_END)
UNSEEN = (dnum("2022-01-01"), dnum("2024-04-30"))
ERA_E0 = dnum("2025-10-10")
WINDOWS = {"design": DESIGN, "holdout": HOLDOUT, "unseen": UNSEEN, "eraE": (ERA_E0, DATA_END), "main": MAIN}
RANK_MONTHS = ("2022-01", "2026-10")
LUNA_END = dnum("2022-05-13")
ANN_COVER = dnum("2022-04-06")                              # §3.2: signals up to here have no or partial catalogue
ANN_COVER_B = dnum("2022-05-04")                            # §3.4/§3.6: 30-day look-back partial before this
FEE_T = 0.0005
FEE_M = 0.0002
FEE_SPOT = 0.0010
FUND_DEF = 0.0001
FSTOP = 0.5
N0_TESTS = 5044
N_CELLS = 103
N_TESTS = N0_TESTS + N_CELLS
T_BAR = math.sqrt(2.0 * math.log(N_TESTS))                   # 4.134 (compared unrounded, §6.4)
N_SETS = 1000                                                # §6.3 control sets (seeds 1..N_SETS)
BOOT_N = 10000                                               # §6.2 bootstrap resamples
BIG = 3.0
SEED_BOOT = 20261017
SEED_CUTS = 20261017
ACCOUNT = 175.0
RISK_USDT = 0.875
RISK_MAX = 1.75
NOTIONAL_CAP = 525.0
R1_RISK_CAP = 8.75
R2_MAX = 10
HOLE_DAYS = 7
ATR_BURN = 42
CAP_MIN_N = 10
MT_OFFSET = 15 * 60                                          # §3.5 A2: metrics rows stamped <= tau - 15 min
MT_SEARCH = 60 * 60                                          # ... and within 60 minutes before that bound

# §6.4: FROZEN at commit 2 (empty = commit 2 has not happened: no setup may run on real data; run/causality refuse)
FROZEN_MANIFEST_SHA256 = "52990249a8e36e6f1d2de94d8bc827a25a62148aae0e8e124488cdf82a686c04"
FROZEN_RANKS_SHA256 = "322cca2eca9743206f3fc6bb18d2685b4dfe8913cf36ce0efd829408e23c42df"
FROZEN_STATES_SHA256 = "ba0ab44eabc0301dd716400287bd71f79281138e3c3710330ef2073067c6d34e"
STATES_EXPECT = "ba0ab44eabc0301dd716400287bd71f79281138e3c3710330ef2073067c6d34e"    # §5 (the swing study's file)
EVENTS_EXPECT = "59b0807d67701c55011564d132ba15d6fef8189deaf9e224b3d4dfae828b971b"
XINFO_EXPECT = "95ecbd25b54df4320deea994831b0b17e78bd8206008beb58f04188584c28b63"

# §2.2 item 1: COIN-type symbols that track fiat or a commodity (excluded whatever the snapshot says)
EXCL_FIXED = {"USDCUSDT", "PAXGUSDT", "XAUTUSDT", "BTCDOMUSDT", "DEFIUSDT", "FOOTBALLUSDT", "BLUEBIRDUSDT"}
# §2.2 item 2, Appendix B.3: multiplier contracts -> identity
MULT = {"1000000BOBUSDT": "1000000BOB", "1000000MOGUSDT": "MOG", "1000BONKUSDT": "BONK", "1000BTTCUSDT": "BTTC",
        "1000CATUSDT": "CAT", "1000CHEEMSUSDT": "CHEEMS", "1000FLOKIUSDT": "FLOKI", "1000LUNCUSDT": "LUNC",
        "1000PEPEUSDT": "PEPE", "1000RATSUSDT": "RATS", "1000SATSUSDT": "SATS", "1000SHIBUSDT": "SHIB",
        "1000WHYUSDT": "WHY", "1000XECUSDT": "XEC", "1000XUSDT": "X", "1MBABYDOGEUSDT": "BABYDOGE"}
# Appendix B.4: rename candidates (old symbol, old segment or 0 = its last segment, new symbol)
RENAMES = [("MATICUSDT", 0, "POLUSDT"), ("FTMUSDT", 0, "SUSDT"), ("MKRUSDT", 0, "SKYUSDT"), ("EOSUSDT", 0, "AUSDT"),
           ("RNDRUSDT", 0, "RENDERUSDT"), ("KLAYUSDT", 0, "KAIAUSDT"), ("TOMOUSDT", 0, "VICUSDT"), ("GALUSDT", 0, "GUSDT"),
           ("STPTUSDT", 0, "AWEUSDT"), ("BNXUSDT", 0, "FORMUSDT"), ("COCOSUSDT", 0, "COMBOUSDT"), ("DARUSDT", 0, "DUSDT"),
           ("LITUSDT", 1, "HEIUSDT"), ("FXSUSDT", 0, "FRAXUSDT"), ("RAYUSDT", 0, "RAYSOLUSDT"), ("DODOUSDT", 0, "DODOXUSDT")]
RENAME_MAX_GAP = 60
TWELVE = {"BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "PEPE", "SUI", "ENA", "ADA", "FARTCOIN", "LINK"}     # B.5
LARGE14 = {"BTC", "ETH", "LUNA", "MATIC", "SAND", "SOL", "GALA", "SHIB", "AVAX", "MANA", "NEAR", "XRP", "BNB", "ADA"}
UNI_A = {"BTC", "ETH", "LUNA", "SOL", "XRP", "BNB", "DOGE", "LINK", "AAVE", "ICX", "WAVES", "ZIL"}
UNI_B = {"BTC", "ETH", "XRP", "LRC", "GTC", "ZEC", "ICX", "HBAR", "SRM", "CELO", "ARPA", "CVC"}
B6_SEEN = LARGE14 | UNI_A                                    # B.6: coins already examined for S01 (R2 report cut)

TIERS = {"LA": (1, 28), "SA": (29, 148), "SA100": (29, 98), "MV": (9, 148)}
EXIT_NAMES = {1: "stop", 2: "trail", 3: "target", 4: "tp", 5: "time", 6: "signal", 7: "fstop", 8: "forced",
              9: "alive", 10: "rebal", 11: "carry"}
SCHEDULED = {"time", "signal", "fstop", "rebal", "carry"}
ERAS = ("A", "B", "C", "D", "E")
TREND_STATES = ("BULL", "BEAR")
TV_STATES = tuple(f"{a}-{b}" for a in TREND_STATES for b in ("CALM", "VOLATILE"))


def slip_class(ident, alt_rank):
    """§2.7: BTC/ETH 0.02%; alt_rank 1-28 0.06%; alt_rank 29 and above (or unranked) 0.12%"""
    if ident in ("BTC", "ETH"):
        return 0.0002
    if 1 <= alt_rank <= 28:
        return 0.0006
    return 0.0012


COSTS = {"base": dict(fee=FEE_T, maker=FEE_M, slip=1.0, fmc=1.0, fmi=1.0, fstop=FSTOP, eslip=False, name="base"),
         "stress": dict(fee=2 * FEE_T, maker=2 * FEE_M, slip=2.0, fmc=2.0, fmi=1.0, fstop=FSTOP, eslip=False, name="stress"),
         "eslip": dict(fee=FEE_T, maker=FEE_M, slip=1.0, fmc=1.0, fmi=1.0, fstop=FSTOP, eslip=True, name="eslip"),
         "spot": dict(fee=FEE_SPOT, maker=FEE_SPOT, slip=1.0, fmc=0.0, fmi=0.0, fstop=np.inf, eslip=False, name="spot")}


def ident_of(sym):
    """§2.2 item 2: symbol minus USDT, multiplier prefix stripped for the B.3 contracts"""
    if sym in MULT:
        return MULT[sym]
    return sym[:-4] if sym.endswith("USDT") else sym


# ---------------------------------------------------------------- numeric helpers
def roll_all_live(live, a, b):
    """ok[t] = bars t-a .. t-b (a >= b >= 0) all live; False where the window starts before bar 0"""
    live = np.asarray(live, bool)
    n = len(live)
    cs = np.r_[0, np.cumsum(~live)]
    t = np.arange(n)
    lo = t - a
    hi = t - b
    ok = lo >= 0
    lo_c = np.clip(lo, 0, n)
    hi_c = np.clip(hi + 1, 0, n)
    bad = cs[hi_c] - cs[lo_c]
    return ok & (bad == 0)


def lag(x, k):
    """out[t] = x[t-k] (k > 0 past, k < 0 future)"""
    x = np.asarray(x)
    out = np.full(len(x), np.nan) if x.dtype.kind == "f" else np.zeros(len(x), x.dtype)
    if k == 0:
        return x.copy()
    if 0 < k < len(x):
        out[k:] = x[:len(x) - k]
    elif -len(x) < k < 0:
        out[:k] = x[-k:]
    return out


def roll(x, n, fn):
    """out[t] = fn(x[t-n+1 .. t]); NaN where the window starts before bar 0"""
    x = np.asarray(x, float)
    out = np.full(len(x), np.nan)
    if 0 < n <= len(x):
        out[n - 1:] = fn(swv(x, n), axis=1)
    return out


def roll_sd(x, n):
    return roll(x, n, lambda a, axis: np.std(a, axis=axis, ddof=1))


def wilder_atr_live(H, L, C, live, n=14, burn=ATR_BURN):
    """J4: Wilder ATR14 on the live bars only; usable from the burn-th live bar; NaN on non-live bars"""
    out = np.full(len(C), np.nan)
    idx = np.flatnonzero(live)
    m = len(idx)
    if m <= n:
        return out
    h, l, c = H[idx], L[idx], C[idx]
    tr = np.full(m, np.nan)
    tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
    atr = np.full(m, np.nan)
    atr[n] = tr[1:n + 1].mean()
    for t in range(n + 1, m):
        atr[t] = ((n - 1) * atr[t - 1] + tr[t]) / n
    atr[:burn - 1] = np.nan
    out[idx] = atr
    return out


def ema_live(C, live, n):
    """J4: EMA_n (alpha 2/(n+1), seeded with the SMA of the first n values) on the live closes; NaN on non-live bars"""
    out = np.full(len(C), np.nan)
    idx = np.flatnonzero(live)
    m = len(idx)
    if m < n:
        return out
    c = C[idx]
    e = np.full(m, np.nan)
    e[n - 1] = c[:n].mean()
    a = 2.0 / (n + 1)
    for t in range(n, m):
        e[t] = a * c[t] + (1 - a) * e[t - 1]
    out[idx] = e
    return out


@njit(cache=True)
def _roll_sd_exact(r, K, cand):
    """sample sd (ddof 1) of r[t-K .. t-1] at the bars cand (two-pass, exact)"""
    out = np.full(len(cand), np.nan)
    for j in range(len(cand)):
        t = cand[j]
        if t - K < 0:
            continue
        s = 0.0
        for i in range(t - K, t):
            s += r[i]
        mu = s / K
        q = 0.0
        for i in range(t - K, t):
            q += (r[i] - mu) * (r[i] - mu)
        out[j] = math.sqrt(q / (K - 1))
    return out


def roll_sd_prev_fast(r, K):
    """screening only: sd of r[t-K .. t-1] by running sums (NaN-safe: NaN where any value missing)"""
    n = len(r)
    out = np.full(n, np.nan)
    if n <= K:
        return out
    ok = np.isfinite(r)
    rr = np.where(ok, r, 0.0)
    c1 = np.r_[0.0, np.cumsum(rr)]
    c2 = np.r_[0.0, np.cumsum(rr * rr)]
    cb = np.r_[0, np.cumsum(~ok)]
    t = np.arange(K, n)
    s1 = c1[t] - c1[t - K]
    s2 = c2[t] - c2[t - K]
    bad = cb[t] - cb[t - K]
    var = (s2 - s1 * s1 / K) / (K - 1)
    v = np.sqrt(np.maximum(var, 0.0))
    v[bad > 0] = np.nan
    out[K:] = v
    return out


# ---------------------------------------------------------------- data model (§2.1-§2.2)
class Bars:
    """one segment's bars of one timeframe on the time grid (index g = open time // blen); NaN rows = missing bars"""

    def __init__(self, tf, g0, O, H, L, C, V, QV=None, TBV=None, TBQ=None, live=None):
        self.tf, self.blen, self.g0 = tf, BLEN[tf], int(g0)
        self.O, self.H, self.L, self.C = (np.asarray(a, float) for a in (O, H, L, C))
        self.V = np.asarray(V, float)
        n = len(self.C)
        self.QV = np.asarray(QV, float) if QV is not None else np.full(n, np.nan)
        self.TBV = np.asarray(TBV, float) if TBV is not None else np.full(n, np.nan)
        self.TBQ = np.asarray(TBQ, float) if TBQ is not None else np.full(n, np.nan)
        self.present = np.isfinite(self.O) & np.isfinite(self.H) & np.isfinite(self.L) & np.isfinite(self.C)
        if live is None:
            live = self.present & (np.nan_to_num(self.V) > 0)
        self.live = np.asarray(live, bool) & self.present
        self.n = n
        nl = np.flatnonzero(self.live)
        self.last = int(nl[-1]) if len(nl) else -1
        self.P = None                                        # B03 premium close per bar (1h, 4h)
        self.ind = {}

    def t_open(self, i):
        return (self.g0 + np.asarray(i, np.int64)) * self.blen

    def t_close(self, i):
        return (self.g0 + np.asarray(i, np.int64) + 1) * self.blen

    def idx_at(self, t):
        """local index of the bar opening at time t (may be out of range)"""
        return int(t // self.blen) - self.g0

    def first_present_at_or_after(self, t):
        i = max(0, -(-int(t) // self.blen) - self.g0)
        while i <= self.last and not self.present[i]:
            i += 1
        return i if i <= self.last else -1

    def get(self, key):
        if key in self.ind:
            return self.ind[key]
        C = self.C
        if key == "atr":
            v = wilder_atr_live(self.H, self.L, C, self.live)
        elif key == "r":
            v = np.full(self.n, np.nan)
            v[1:] = np.log(C[1:] / C[:-1])
        elif key == "ema20":
            v = ema_live(C, self.live, 20)
        elif key.startswith("sma"):
            k = int(key[3:])
            v = roll(C, k, np.mean)
            v[~roll_all_live(self.live, k - 1, 0)] = np.nan
        elif key == "m20":
            v = (roll(C, 20, np.max) + roll(C, 20, np.min)) / 2.0
            v[~roll_all_live(self.live, 19, 0)] = np.nan
        else:
            raise KeyError(key)
        self.ind[key] = v
        return v

    def sliced(self, n_keep):
        """the first n_keep bars (causality truncation; recomputes last)"""
        b = Bars(self.tf, self.g0, self.O[:n_keep], self.H[:n_keep], self.L[:n_keep], self.C[:n_keep], self.V[:n_keep],
                 self.QV[:n_keep], self.TBV[:n_keep], self.TBQ[:n_keep], self.live[:n_keep])
        if self.P is not None:
            b.P = self.P[:n_keep]
        return b


class Seg:
    """one coin = one segment of one symbol (§2.2 item 3)"""

    def __init__(self, sym, no, first, last):
        self.sym, self.no, self.first, self.last = sym, no, int(first), int(last)
        self.base = ident_of(sym)
        self.ident = self.base if no == 1 else f"{self.base}#{no}"
        self.key = f"{sym}#{no}"
        self.excluded, self.excl_reason = False, ""
        self.listing = int(first)
        self.end_reason = "delist"
        self.rename_to, self.rename_from = "", ""
        self.bars = {}
        self.fund_t = np.zeros(0, np.int64)                  # real settlement times (s) and rates (§2.7)
        self.fund_r = np.zeros(0)
        self.ftab = {}
        self.i = -1                                          # index in world.segs


class World:
    pass


def seg_day_index(seg, day):
    return int(day) - seg.bars["1d"].g0


# ---------------------------------------------------------------- building the world (one code path for real and synthetic data)
def build_segments(daily, xinfo, listing, data_end, renames=RENAMES, log=None):
    """§2.2: cuts, segments, exclusions, identity, renames, listing dates. daily = {sym: dict(day, O, H, L, C, QV)}"""
    log = log if log is not None else []
    segs = []
    by_sym = {}
    for sym in sorted(daily):
        D = daily[sym]
        day = np.asarray(D["day"], np.int64)
        keep = day <= data_end
        if sym == "LUNAUSDT":
            keep &= day <= LUNA_END                          # §2.2 item 4: old LUNA only
        if not keep.any():
            continue
        day = day[keep]
        o = np.argsort(day, kind="stable")
        day = day[o]
        arr = {k: np.asarray(D[k], float)[keep][o] for k in ("O", "H", "L", "C", "QV")}
        live = (np.isfinite(arr["O"]) & np.isfinite(arr["C"]) & np.isfinite(arr["QV"]) & (arr["QV"] > 0)
                & (arr["H"] > arr["L"]))
        lday = day[live]
        if not len(lday):
            continue
        cut = np.flatnonzero(np.diff(lday) - 1 > HOLE_DAYS)
        starts = np.r_[0, cut + 1]
        ends = np.r_[cut, len(lday) - 1]
        out = []
        for k, (a, b) in enumerate(zip(starts, ends), start=1):
            first, last = int(lday[a]), int(lday[b])
            sg = Seg(sym, k, first, last)
            n = last - first + 1
            g = {c: np.full(n, np.nan) for c in ("O", "H", "L", "C", "QV")}
            m = (day >= first) & (day <= last)
            pos = (day[m] - first).astype(np.int64)
            for c in g:
                g[c][pos] = arr[c][m]
            lv = np.zeros(n, bool)
            lv[pos] = live[m]
            sg.bars["1d"] = Bars("1d", first, g["O"], g["H"], g["L"], g["C"], g["QV"], QV=g["QV"], live=lv)
            out.append(sg)
        for k, sg in enumerate(out):
            if k < len(out) - 1:
                sg.end_reason = "hole"
            elif sg.last >= data_end:
                sg.end_reason = "data_end"
        # exclusions (§2.2 item 1)
        xi = (xinfo or {}).get(sym)
        for sg in out:
            if sym in EXCL_FIXED:
                sg.excluded, sg.excl_reason = True, "fiat/commodity COIN symbol"
            elif xi is not None and xi.get("underlying", "COIN") != "COIN":
                ob = int(xi.get("onboard_ms") or 0) // 1000 // DAY
                if sg.first >= ob - 7:
                    sg.excluded, sg.excl_reason = True, f"underlyingType {xi.get('underlying')}"
        # listing date (§2.2 item 6)
        lst = (listing or {}).get(sym)
        out[0].listing = int(lst) if lst is not None else out[0].first
        by_sym[sym] = out
        segs += out
    # renames (§2.2 item 5)
    for old, oseg, new in renames:
        if old not in by_sym or new not in by_sym:
            log.append(f"rename {old} -> {new}: not both in the data")
            continue
        olds = by_sym[old]
        a = olds[oseg - 1] if oseg >= 1 and oseg <= len(olds) else olds[-1]
        b = by_sym[new][0]
        gap = b.first - a.last
        ok = 0 <= gap <= RENAME_MAX_GAP
        log.append(f"rename {a.key} (last live {dstr(a.last)}) -> {b.key} (first live {dstr(b.first)}): gap {gap} d, "
                   f"RENAME {'yes' if ok else 'no'}")
        if ok:
            b.ident, b.listing, b.rename_from = a.ident, a.listing, a.key
            a.end_reason, a.rename_to = "rename", b.key
    segs.sort(key=lambda s: (s.sym, s.no))
    for i, s in enumerate(segs):
        s.i = i
    return segs


def attach_intraday(seg, tf, rows, data_end):
    """§2.8: the segment's intraday bars from its first day, ending at the last live bar at or before its last day.
    rows = dict(t, O, H, L, C, V, QV, TBV, TBQ) for the symbol (open times in s)"""
    t = np.asarray(rows["t"], np.int64)
    lo, hi = seg.first * DAY, min(seg.last + 1, data_end + 1) * DAY
    if seg.sym == "LUNAUSDT":
        hi = min(hi, (LUNA_END + 1) * DAY)
    m = (t >= lo) & (t < hi)
    if not m.any():
        return None
    t = t[m]
    o = np.argsort(t, kind="stable")
    t = t[o]
    blen = BLEN[tf]
    V = np.asarray(rows["V"], float)[m][o]
    live = V > 0
    if not live.any():
        return None
    lastt = t[np.flatnonzero(live)[-1]]
    keep = t <= lastt
    t = t[keep]
    g = t // blen
    g0 = int(g[0])
    n = int(g[-1]) - g0 + 1
    pos = (g - g0).astype(np.int64)
    cols = {}
    for c in ("O", "H", "L", "C", "V", "QV", "TBV", "TBQ"):
        a = np.full(n, np.nan)
        src = rows.get(c)
        if src is not None:
            a[pos] = np.asarray(src, float)[m][o][keep]
        cols[c] = a
    b = Bars(tf, g0, cols["O"], cols["H"], cols["L"], cols["C"], cols["V"], cols["QV"], cols["TBV"], cols["TBQ"])
    seg.bars[tf] = b
    return b


def attach_premium(seg, prem, tf):
    """§2.1: 1h premium close per 1h bar; the 4h premium is the 1h premium close at the 4h bar's close"""
    b = seg.bars.get(tf)
    if b is None or prem is None:
        return
    t = np.asarray(prem["t"], np.int64)
    p = np.asarray(prem["P"], float)
    tclose = t + H1                                          # close time of each 1h premium bar
    P = np.full(b.n, np.nan)
    gc = (tclose // b.blen) - 1 - b.g0                       # the bar whose close equals that time
    ok = (tclose % b.blen == 0) & (gc >= 0) & (gc < b.n)
    P[gc[ok]] = p[ok]
    b.P = P


def funding_tables(seg, fund_t, fund_r):
    """§2.7: settlement times (real + default slots) and cumulative funding paid per unit by a long (cl) and a short (cs),
    per base timeframe (P(tau) = open of that timeframe's bar containing tau; last known open on a missing bar)"""
    seg.fund_t = np.asarray(fund_t, np.int64)
    seg.fund_r = np.asarray(fund_r, float)
    seg.ftab = {}
    lo, hi = seg.first * DAY, (seg.last + 1) * DAY
    m = (seg.fund_t >= lo) & (seg.fund_t <= hi)
    rt, rr = seg.fund_t[m], seg.fund_r[m]
    slots = np.arange(-(-lo // 28800) * 28800, hi + 1, 28800, dtype=np.int64)
    # J3: a slot is missing when no real settlement lies in (slot - 8 h, slot]
    if len(seg.fund_t):
        k = np.searchsorted(seg.fund_t, slots, side="right") - 1
        has = (k >= 0) & (seg.fund_t[np.maximum(k, 0)] > slots - 28800)
    else:
        has = np.zeros(len(slots), bool)
    dslots = slots[~has]
    taus = np.r_[rt, dslots]
    rate = np.r_[rr, np.zeros(len(dslots))]
    isdef = np.r_[np.zeros(len(rt), bool), np.ones(len(dslots), bool)]
    o = np.argsort(taus, kind="stable")
    taus, rate, isdef = taus[o], rate[o], isdef[o]
    seg.fdef = (taus, np.r_[0, np.cumsum(isdef)])
    for tf, b in seg.bars.items():
        oi = (taus // b.blen) - b.g0
        Oc = b.O.copy()
        ok = np.isfinite(Oc)
        if not ok.any():
            continue
        # last known open at or before each bar
        idx = np.where(ok, np.arange(b.n), -1)
        idx = np.maximum.accumulate(idx)
        first_ok = int(np.flatnonzero(ok)[0])
        idx[idx < 0] = first_ok
        P = Oc[idx[np.clip(oi, 0, b.n - 1)]]
        P = np.where(oi < 0, Oc[first_ok], P)
        long_paid = np.where(isdef, FUND_DEF, rate) * P
        short_paid = np.where(isdef, FUND_DEF, -rate) * P
        seg.ftab[tf] = (taus, np.r_[0.0, np.cumsum(long_paid)], np.r_[0.0, np.cumsum(short_paid)])


def fund_between(seg, tf, side, t0, t1):
    """funding paid per unit by the position for t0 < tau <= t1 (positive = paid)"""
    taus, cl, cs = seg.ftab[tf]
    i0 = np.searchsorted(taus, t0, side="right")
    i1 = np.searchsorted(taus, t1, side="right")
    c = cl if side > 0 else cs
    return float(c[i1] - c[i0])


def n_default_between(seg, t0, t1):
    taus, cd = seg.fdef
    return int(cd[np.searchsorted(taus, t1, side="right")] - cd[np.searchsorted(taus, t0, side="right")])


def build_world(daily, intraday=None, premium=None, funding=None, listing=None, xinfo=None, events=None, ann_seen=None,
                states=None, spot=None, metrics=None, ranks=None, unlocks=None, data_end=DATA_END, months=None,
                renames=RENAMES, need_tf=("4h", "1h"), log=None):
    """the whole world from plain dicts (real loader and synthetic tests share this path).
      daily    {sym: dict(day, O, H, L, C, QV)}           intraday {(sym, tf): dict(t, O, H, L, C, V, QV, TBV, TBQ)}
      premium  {sym: dict(t, P)} (1h)                      funding  {sym: dict(ts, rate)} real settlements (s)
      listing  {sym: first archive day}                    xinfo    {sym: dict(underlying, onboard_ms, mn, q, mup, mdown)}
      events   DataFrame(sym, ann_s, type, code)           ann_seen {code: seen_s}
      states   DataFrame(day, era, trend, vol, dom)         spot     set((base, month index))
      metrics  {sym: DataFrame(ct_ms, oiv)}                 ranks    DataFrame like ranks.csv (else computed)"""
    W = World()
    W.log = log if log is not None else []
    W.data_end = int(data_end)
    W.xinfo = xinfo or {}
    W.segs = build_segments(daily, W.xinfo, listing, data_end, renames, W.log)
    W.by_key = {s.key: s for s in W.segs}
    W.by_sym = {}
    for s in W.segs:
        W.by_sym.setdefault(s.sym, []).append(s)
    intraday = intraday or {}
    for s in W.segs:
        for tf in need_tf:
            rows = intraday.get((s.sym, tf))
            if rows is not None:
                attach_intraday(s, tf, rows, data_end)
        if premium and s.sym in premium:
            for tf in ("1h", "4h"):
                attach_premium(s, premium[s.sym], tf)
        f = (funding or {}).get(s.sym)
        funding_tables(s, f["ts"] if f is not None else [], f["rate"] if f is not None else [])
    W.btc = next((s for s in W.segs if s.ident == "BTC" and not s.excluded), None)
    # announcements (§3.2, J17)
    W.ann = {}
    W.ann_rows = []
    W.ann_end = None                                         # J45: the catalogue's last ann time (end of coverage)
    if events is not None and len(events):
        seen = ann_seen or {}
        W.ann_end = int(np.max(np.asarray(events.ann_s, np.int64)))
        unmapped = set()
        for r in events.itertuples(index=False):
            t = int(r.ann_s)
            sv = seen.get(str(r.code))
            eff = max(t, int(sv)) if sv is not None else t
            segs = W.by_sym.get(str(r.sym))
            if not segs:
                unmapped.add(str(r.sym))
                continue
            dday = eff // DAY
            cand = [s for s in segs if s.first <= dday <= s.last] or [s for s in segs if s.first <= dday]
            if not cand:
                cand = segs[:1]
            idn = cand[-1].ident
            W.ann.setdefault(idn, []).append(eff)
            W.ann_rows.append((idn, eff, str(r.type), str(r.code)))
        for k in W.ann:
            W.ann[k] = np.array(sorted(W.ann[k]), np.int64)
        W.log.append(f"announcements: {len(events)} rows, {len(W.ann_rows)} mapped to {len(W.ann)} identities; ann_seen "
                     f"used for {sum(1 for c in set(events.code.astype(str)) if c in seen)} codes; symbols not in the "
                     f"data: {sorted(unmapped)}")
    W.unlock = {}
    if unlocks is not None and len(unlocks):
        for r in unlocks.itertuples(index=False):
            W.unlock.setdefault(ident_of(str(r.perp)), []).append(int(r.day))
        for k in W.unlock:
            W.unlock[k] = np.array(sorted(W.unlock[k]), np.int64)
    W.states = states
    W.st_map = {}
    if states is not None and len(states):
        W.st_map = {int(d): (e, t, v, m) for d, e, t, v, m in zip(states.day, states.era, states.trend, states.vol,
                                                                   states.dom)}
    W.spot = spot or set()
    W.metrics = metrics or {}
    W.months = months
    if ranks is None:
        ranks = compute_ranks(W, months)
    set_ranks(W, ranks)
    return W


# ---------------------------------------------------------------- ranks (§2.3)
def compute_ranks(W, months=None):
    """monthly point-in-time ranks: QV30 = sum of live QV over d_m-30 .. d_m-1 (missing/non-live = 0) / 30"""
    if months is None:
        m0, m1 = (int(np.datetime64(x, "M").astype(np.int64)) for x in RANK_MONTHS)
        months = (m0, min(m1, int(month_of_day(W.data_end))))
    rows = []
    for m in range(months[0], months[1] + 1):
        dm = month_first_day(m)
        recs = []
        for s in W.segs:
            if s.excluded:
                continue
            b = s.bars["1d"]
            a, z = dm - 30 - b.g0, dm - 1 - b.g0
            if z < 0 or a > b.n - 1:
                continue
            lo, hi = max(a, 0), min(z, b.n - 1)
            q = np.where(b.live[lo:hi + 1], b.QV[lo:hi + 1], 0.0)
            if not b.live[lo:hi + 1].any():
                continue
            vals = np.zeros(30)
            vals[lo - a:hi - a + 1] = q
            recs.append((s, float(vals.sum() / 30.0), float(np.median(vals))))
        recs.sort(key=lambda x: (-x[1], x[0].sym, x[0].no))
        alt = 0
        ranked = []
        for i, (s, qv, med) in enumerate(recs, start=1):
            is_alt = s.base not in ("BTC", "ETH")
            if is_alt:
                alt += 1
            ranked.append([mstr(m), s.sym, s.no, s.ident, qv, i, alt if is_alt else 0, med, dstr(s.listing), dm - s.listing])
        el = [r for r in ranked if r[9] >= 365 and r[7] >= 2_000_000]
        top = {(r[1], r[2]) for r in sorted(el, key=lambda r: r[5])[:20]}
        for r in ranked:
            rows.append(r + [int((r[1], r[2]) in top)])
    cols = ["month", "symbol", "segment", "identity", "qv30", "rank_all", "alt_rank", "median_qv30", "listing_date",
            "listing_age", "r2_member"]
    return pd.DataFrame(rows, columns=cols)


def set_ranks(W, R):
    """per segment arrays over the month range: rank_all, alt_rank, r2 member (0 = not ranked)"""
    W.ranks = R.reset_index(drop=True)
    if len(R):
        mi = np.array([int(np.datetime64(m, "M").astype(np.int64)) for m in R.month])
        W.m_lo, W.m_hi = int(mi.min()), int(mi.max())
    else:
        mi = np.zeros(0, np.int64)
        W.m_lo, W.m_hi = 0, -1
    nm = W.m_hi - W.m_lo + 1
    for s in W.segs:
        s.rank_all = np.zeros(max(nm, 0), np.int64)
        s.alt_rank = np.zeros(max(nm, 0), np.int64)
        s.r2 = np.zeros(max(nm, 0), bool)
    for j, (sym, no, ra, aa, r2) in enumerate(zip(R.symbol, R.segment, R.rank_all, R.alt_rank, R.r2_member)):
        s = W.by_key.get(f"{sym}#{int(no)}")
        if s is None:
            continue
        k = mi[j] - W.m_lo
        s.rank_all[k], s.alt_rank[k], s.r2[k] = int(ra), int(aa), bool(r2)


def rank_at(W, s, months, what="alt_rank"):
    """the rank in force for each month index (0 outside the ranked months)"""
    months = np.asarray(months, np.int64)
    k = months - W.m_lo
    ok = (k >= 0) & (k < len(getattr(s, what)))
    out = np.zeros(len(months), getattr(s, what).dtype)
    out[ok] = getattr(s, what)[k[ok]]
    return out


def tier_mask(W, s, months, tier):
    """§2.3 tiers from the rank in force for the given months; 'BE' = the BTC/ETH control"""
    if tier == "BE":
        return np.full(len(months), s.base in ("BTC", "ETH") and s.no == 1)
    if tier == "TOP20":
        return rank_at(W, s, months, "r2").astype(bool)
    if tier == "TOP30":
        ra = rank_at(W, s, months, "rank_all")
        return (ra >= 1) & (ra <= 30)
    lo, hi = TIERS[tier]
    ar = rank_at(W, s, months, "alt_rank")
    return (ar >= lo) & (ar <= hi)


def states_of(W, day):
    return W.st_map.get(int(day), ("", "", "", ""))


def ann_past_end(W, t1):
    """J45: the announcement window ending at t1 extends past the catalogue's last row"""
    end = getattr(W, "ann_end", None)
    return bool(end is None or t1 > end)


def ann_in(W, ident, t0, t1):
    """an announcement of the identity with effective time in [t0, t1] (closed)"""
    a = W.ann.get(ident)
    if a is None or not len(a):
        return False
    i = np.searchsorted(a, t0, side="left")
    return i < len(a) and a[i] <= t1


# ---------------------------------------------------------------- the position path (§2.6, §2.7, §2.8): one kernel for
# actual trades, book legs and the random control, so every exit rule is coded once
@njit(cache=True)
def _fund_cum(ftau, fcum, t):
    return fcum[np.searchsorted(ftau, t, side="right")]


@njit(cache=True)
def sim_path(O, H, L, C, g0, blen, last, e, d, E, sx, fx, S0, rat, cex, texit, tgt, tkind, mup, fmk,
             ftau, fcum, t_entry, D, fstop, fmc, fmi, stop_bar):
    """one position from its entry bar e (filled at O_e or intrabar in e) to its exit.
    O..C: the segment's bars of the base timeframe (NaN = missing bar); g0, blen: grid; last: last live bar (forced close)
    d: +1 long / -1 short; sx: exit slippage per side; fx: taker fee of an exit; S0: initial stop
    rat: ratchet level per bar (len 0 = none), applied at each close u >= e; cex: close-exit flag per bar (len 0 = none)
    texit: bar of the time exit (-1 none); tgt/tkind: 0 none, 1 resting maker sell limit placed at O_e (B03, J47;
    mup is no longer used), 2 TAKE_PROFIT_MARKET buy for a short (B05); fmk: maker fee
    ftau/fcum: settlement times and cumulative funding paid by this side; fmc/fmi: multipliers on funding cost / income
    fstop: funding stop threshold in R (inf = none); stop_bar: books, return 'alive' (code 9) at the open of this bar
    after the gap check (-1 none).
    Returns (code, x, X, t_x, fee_out, fund, stop, pend) with code as EXIT_NAMES."""
    stop = S0
    raised = False
    placed = False
    pend = 0
    half = blen // 2
    f_in = _fund_cum(ftau, fcum, t_entry)
    nrat = len(rat)
    ncex = len(cex)
    u = e
    while u <= last:
        o = O[u]
        if not np.isfinite(o):
            u += 1
            continue
        t_op = (g0 + u) * blen
        if u > e:
            if (d > 0 and o <= stop) or (d < 0 and o >= stop):           # (a) gap through the stop at the open
                X = o * (1.0 - 2.0 * d * sx)
                f = _fund_cum(ftau, fcum, t_op) - f_in
                f = f * (fmc if f > 0 else fmi)
                return (2 if raised else 1), u, X, t_op, fx, f, stop, pend
            if stop_bar >= 0 and u >= stop_bar:                           # books: the rebalance open (caller decides)
                f = _fund_cum(ftau, fcum, t_op) - f_in
                f = f * (fmc if f > 0 else fmi)
                return 9, u, o, t_op, 0.0, f, stop, pend
            if texit >= 0 and u >= texit and (pend == 0 or pend == 7):     # J40: signal > time > funding stop
                pend = 5
            if pend != 0:                                                 # (b) scheduled exit at the open
                X = o * (1.0 - d * sx)
                f = _fund_cum(ftau, fcum, t_op) - f_in
                f = f * (fmc if f > 0 else fmi)
                return pend, u, X, t_op, fx, f, stop, pend
        if tkind == 1 and not placed:                                     # (c) B03 target rests from O_e (J47)
            placed = True
        # intrabar: stop first, then target / take-profit
        if (d > 0 and L[u] <= stop) or (d < 0 and H[u] >= stop):
            px = min(o, stop) if d > 0 else max(o, stop)
            X = px * (1.0 - 2.0 * d * sx)
            t_x = t_op + half
            f = _fund_cum(ftau, fcum, t_x) - f_in
            f = f * (fmc if f > 0 else fmi)
            return (2 if raised else 1), u, X, t_x, fx, f, stop, pend
        if tkind == 1 and placed and H[u] >= tgt * 1.0005:
            t_x = t_op + half
            f = _fund_cum(ftau, fcum, t_x) - f_in
            f = f * (fmc if f > 0 else fmi)
            return 3, u, tgt, t_x, fmk, f, stop, pend
        if tkind == 2 and tgt > 0 and L[u] <= tgt:                       # J18: intrabar fill, also when O_u <= TP
            X = min(o, tgt) * (1.0 + sx)
            t_x = t_op + half
            f = _fund_cum(ftau, fcum, t_x) - f_in
            f = f * (fmc if f > 0 else fmi)
            return 4, u, X, t_x, fx, f, stop, pend
        # close
        if u == last:
            X = C[u] * (1.0 - 2.0 * d * sx)
            t_x = t_op + blen - 1
            f = _fund_cum(ftau, fcum, t_x) - f_in
            f = f * (fmc if f > 0 else fmi)
            return 8, u, X, t_x, fx, f, stop, pend
        if nrat > 0:
            rv = rat[u]
            if np.isfinite(rv):
                if d > 0 and rv > stop:
                    stop = rv
                    raised = True
                elif d < 0 and rv < stop:
                    stop = rv
                    raised = True
        if ncex > 0 and cex[u] and (pend == 0 or pend == 7):            # J40: the signal exit labels first
            pend = 6
        if fstop < 1e300 and pend == 0:
            f = _fund_cum(ftau, fcum, t_op + blen) - f_in
            f = f * (fmc if f > 0 else fmi)
            if f / D >= fstop:
                pend = 7
        u += 1
    return 0, -1, np.nan, 0, 0.0, 0.0, stop, pend


def stop_level(kind, k, p, cap, d, E, atr, ref):
    """S0 of §3/§4: kind 0 = E -/+ k ATR; 1 = E x (1 -/+ p); 2 = ref -/+ k ATR; cap = max distance as a fraction of E"""
    if kind == 0:
        lv = E - d * k * atr
    elif kind == 1:
        lv = E * (1.0 - d * p)
    else:
        lv = ref - d * k * atr
    if np.isfinite(cap):
        lv = max(lv, (1.0 - cap) * E) if d > 0 else min(lv, (1.0 + cap) * E)
    return lv


@njit(cache=True)
def _stop_level(kind, k, p, cap, d, E, atr, ref):
    if kind == 0:
        lv = E - d * k * atr
    elif kind == 1:
        lv = E * (1.0 - d * p)
    else:
        lv = ref - d * k * atr
    if cap < 1e300:
        if d > 0:
            lv = max(lv, (1.0 - cap) * E)
        else:
            lv = min(lv, (1.0 + cap) * E)
    return lv


# §4 stop table: setup -> {variant: (kind, k, p, cap)}
STOP_SPECS = {
    "B01": {"S1": (0, 2.0, 0.0, np.inf), "S2": (0, 3.5, 0.0, 0.30), "S3": (1, 0.0, 0.15, np.inf)},
    "B03": {"S1": (0, 2.0, 0.0, 0.15), "S2": (0, 4.0, 0.0, 0.15), "S3": (2, 1.0, 0.0, 0.15)},
    "B04": {"S1": (0, 2.5, 0.0, 0.30), "S2": (1, 0.0, 0.20, 0.30), "S3": (1, 0.0, 0.30, 0.30)},
    "B05": {"S1": (2, 0.25, 0.0, 0.30), "S2": (2, 1.0, 0.0, 0.30), "S3": (1, 0.0, 0.25, 0.30)},
    "R1": {"S1": (0, 2.5, 0.0, 0.30), "S2": (1, 0.0, 0.15, 0.30), "S3": (1, 0.0, 0.25, 0.30)},
    "R2": {"S1": (0, 2.5, 0.0, np.inf), "S2": (1, 0.0, 0.08, np.inf), "S3": (1, 0.0, 0.15, np.inf)},
}
STOP_SPECS["B01I"] = STOP_SPECS["B01"]
STOP_SPECS["R2S"] = {"N": (2, 0.0, 0.0, np.inf)}             # J33: natural stop = the L-channel mid at the signal


def cost_of(cost):
    return COSTS[cost] if isinstance(cost, str) else cost


def trade_record(cell, W, s, tf, d, e, E, S0, D, fin, res, t_entry, extra):
    """one trade dict from a sim_path result (§9 item 2 columns)"""
    code, x, X, t_x, fout, fund = res[:6]
    b = s.bars[tf]
    gross = d * (X - E) / D
    fee = (fin * E + fout * X) / D
    fr = fund / D
    typ = EXIT_NAMES.get(int(code), str(code))
    forced = ""
    if typ == "forced":
        forced = s.end_reason if x == b.last else "data_end"
    rec = dict(cell=cell["id"], setup=cell["setup"], counted=cell["counted"], coin=s.key, symbol=s.sym, ident=s.ident,
               renamed=bool(s.rename_from or s.rename_to),
               side=d, tf=tf, e=int(e), x=int(x), t_entry=int(t_entry), t_exit=int(t_x), E=float(E), X=float(X),
               S0=float(S0), D=float(D), exit_type=typ, gross_R=gross, fee_R=fee, fund_R=fr, R=gross - fee - fr,
               fin=fin, fout=fout, fund=fund, hold=int(x - e), forced=forced,
               n_default=n_default_between(s, t_entry, t_x) if s.fdef else 0,
               entry_day=int(t_entry // DAY), exit_day=int(t_x // DAY))
    rec.update(extra)
    return rec


def run_path(W, s, tf, cell, cost, d, e, E, S0, D, t_entry, texit=-1, tgt=np.nan, tkind=0, cex=None, rat=None,
             stop_bar=-1, sx=None):
    """sim_path on one segment with the cell's cost model"""
    c = cost_of(cost)
    b = s.bars[tf]
    taus, cl, cs = s.ftab[tf]
    fc = cl if d > 0 else cs
    if sx is None:
        raise ValueError("sx")
    mup = W.xinfo.get(s.sym, {}).get("mup", 1.05)
    return sim_path(b.O, b.H, b.L, b.C, b.g0, b.blen, b.last, int(e), int(d), float(E), float(sx), float(c["fee"]),
                    float(S0), rat if rat is not None else np.zeros(0), cex if cex is not None else np.zeros(0, np.bool_),
                    int(texit), float(tgt), int(tkind), float(mup), float(c["maker"]), taus, fc, int(t_entry), float(D),
                    float(c["fstop"]), float(c["fmc"]), float(c["fmi"]), int(stop_bar))


# ---------------------------------------------------------------- the event engine (B01, B01I, B03, R2): caps, ties,
# cooldowns (§2.5), one position per coin identity
class Book:
    """open positions of one cell, for §2.5 slot counting and §3 eligibility (J32)"""

    def __init__(self, cap, cooldown):
        self.cap, self.cooldown = cap, cooldown
        self.pos = []                                         # (ident, entry_t, exit_t, scheduled)
        self.last_exit = {}
        self.last_exit_code = {}

    def prune(self, T):
        self.pos = [p for p in self.pos if p[2] >= T]

    def coin_open(self, ident, T):
        return any(p[0] == ident and p[2] >= T for p in self.pos)

    def used(self, T):
        return sum(1 for p in self.pos if p[2] > T or (p[2] == T and not p[3]))

    def cooled(self, ident, T):
        le = self.last_exit.get(ident)
        return le is None or T >= le + self.cooldown

    def add(self, ident, t_entry, t_exit, typ):
        self.pos.append((ident, t_entry, t_exit, typ in SCHEDULED))
        self.last_exit[ident] = t_exit
        self.last_exit_code[ident] = typ


def run_events(W, cell, cands, cost, log=None, hook=None):
    """§2.5: candidates grouped by signal close time T (chronological); per group: drop coins with an open position or in
    cooldown, drop void entries (J6), sort by the cell's tie key, fill the free slots. Each taken trade runs to its exit at
    once (positions are independent except for slots and cooldowns). hook(book, cand, T) -> bool for extra state rules
    (R2 fresh crossing)."""
    c = cost_of(cost)
    tf = cell["tf"]
    bk = Book(cell["cap"], cell["cooldown"])
    out = []
    log = log if log is not None else []
    cands = sorted(cands, key=lambda q: (q["T"], q["key"]))
    i = 0
    while i < len(cands):
        T = cands[i]["T"]
        j = i
        while j < len(cands) and cands[j]["T"] == T:
            j += 1
        grp = cands[i:j]
        i = j
        bk.prune(T)
        free = bk.cap - bk.used(T)
        order = 0
        for q in grp:                                         # already sorted by the tie key
            s = W.segs[q["seg"]]
            if bk.coin_open(s.ident, T) or not bk.cooled(s.ident, T):
                continue
            if hook is not None and not hook(bk, q, T):
                continue
            b = s.bars[tf]
            e = q["s"] + 1
            if e > b.last or not b.live[e]:
                log.append(f"{cell['id']} void (no live entry bar) {s.key} {q['sig_day']}")
                continue
            if free <= 0:
                log.append(f"{cell['id']} cap full {s.key} {dstr(q['sig_day'])}")
                continue
            free -= 1
            rec = enter_event(W, cell, c, s, b, q, e, order, log)
            order += 1
            if rec is None:
                continue
            out.append(rec)
            bk.add(s.ident, rec["t_entry"], rec["t_exit"], rec["exit_type"])
    return out


def enter_event(W, cell, c, s, b, q, e, order, log):
    """the entry fill, stop, target and path of one taken event signal"""
    d = cell["side"]
    slip = q["slip"]
    sin = slip * c["slip"]
    if c["eslip"]:                                            # §2.7 entry-slippage stress
        sb = q["s"]
        sin = max(sin, 0.05 * (b.H[sb] - b.L[sb]) / b.C[sb])
    sx = slip * c["slip"]
    t_open = int(b.t_open(e))
    kind = cell.get("entry", "market")
    if kind == "market":
        E = b.O[e] * (1 + d * sin)
        fin = c["fee"]
        t_entry = t_open
    else:                                                     # J31 maker / post-only limit valid for bar e only
        lim = q["limit"]
        if not (np.isfinite(lim) and b.L[e] <= lim * 0.9995):
            log.append(f"{cell['id']} limit not filled {s.key} {dstr(q['sig_day'])}")
            return None
        E = lim
        fin = c["maker"]
        t_entry = t_open + b.blen // 2
    kind_s, k, p, cap = STOP_SPECS[cell["setup"]][cell["stop"]]
    S0 = stop_level(kind_s, k, p, cap, d, E, q["atr"], q.get("ref", np.nan))
    D = d * (E - S0)
    if not D > 0:
        log.append(f"{cell['id']} skipped D <= 0 {s.key} {dstr(q['sig_day'])} E {E} S0 {S0}")
        return None
    tgt, tkind = np.nan, 0
    if cell["setup"] == "B03" and q["tgt"] > E * 1.0005:     # J47: a target at or below the entry is no target
        tgt, tkind = q["tgt"], 1
    texit = e + cell["hold"] if cell.get("hold") else -1
    cex = q.get("cex")
    rat = q.get("rat")
    res = run_path(W, s, cell["tf"], cell, c, d, e, E, S0, D, t_entry, texit=texit, tgt=tgt, tkind=tkind, cex=cex,
                   rat=rat, sx=sx)
    if res[0] == 0:
        log.append(f"{cell['id']} path without exit {s.key}")
        return None
    extra = dict(sig_day=int(q["sig_day"]), sig_t=int(q["T"]), score=float(q["key"][0]), order=order, slip=slip,
                 atr_ref=float(q["atr"]), target=float(tgt), tier=q.get("tier", ""), alt_rank=int(q.get("alt_rank", 0)),
                 state_day=int(q["state_day"]))
    extra.update(q.get("flags", {}))
    if tkind == 1:                                            # J47: the control would not place this target
        extra["tgt_le_E"] = bool(not tgt > E * 1.0005)
    return trade_record(cell, W, s, cell["tf"], d, e, E, S0, D, fin, res, t_entry, extra)


# ---------------------------------------------------------------- setup signals (§3)
_MUTATE = {"on": False}                                       # causality harness: injected look-ahead (B01 trigger)


def wcache(W, key, fn):
    c = W.__dict__.setdefault("cache", {})
    if key not in c:
        c[key] = fn()
    return c[key]


def btc_daily(W):
    """BTC daily returns and z_t = b_t / sd(b_{t-60..t-1}) by day number (§3.2), plus its live mask"""
    def mk():
        if W.btc is None:
            return None
        b = W.btc.bars["1d"]
        r = b.get("r")
        z = r / lag(roll_sd(r, 60), 1)
        z[~roll_all_live(b.live, 61, 0)] = np.nan
        return SimpleNamespace(g0=b.g0, n=b.n, r=r, z=z, live=b.live)
    return wcache(W, ("btc1d",), mk)


def btc_on_days(W, days, what):
    bt = btc_daily(W)
    days = np.asarray(days, np.int64)
    out = np.full(len(days), np.nan) if what != "live" else np.zeros(len(days), bool)
    if bt is None:
        return out
    k = days - bt.g0
    ok = (k >= 0) & (k < bt.n)
    out[ok] = getattr(bt, what)[k[ok]]
    return out


def daily_core(W, s):
    """B01/B01I arrays of one coin (§3.1, §3.2), computed once"""
    def mk():
        b = s.bars["1d"]
        C, live, n = b.C, b.live, b.n
        r = b.get("r")
        if _MUTATE["on"]:
            r = lag(r, -1)                                     # look-ahead: tomorrow's return (must be caught)
        days = b.g0 + np.arange(n)
        sd30 = roll_sd(r, 30)
        s30 = lag(sd30, 3)                                     # sd(r_{t-32} .. r_{t-3})
        s30p = lag(sd30, 1)                                    # sd(r_{t-30} .. r_{t-1})
        v1 = np.log(C / lag(C, 3))
        qv = b.QV
        dv = qv / lag(roll(qv, 30, np.mean), 1)
        o = SimpleNamespace(days=days, r=r, live=live, lw33=roll_all_live(live, 33, 0), s30=s30, s30p=s30p, v1=v1,
                            T1=v1 <= -2.0 * s30 * math.sqrt(3.0), z1=v1 / (s30 * math.sqrt(3.0)),
                            T2=r <= -2.5 * s30p, z2=r / s30p, dv=dv, atr=b.get("atr"), age=days - s.listing,
                            month=month_of_day(days), cex=np.nan_to_num(C > b.get("sma5"), nan=0).astype(bool),
                            sma100=C > b.get("sma100"))
        return o
    return wcache(W, ("d1", s.i, _MUTATE["on"]), mk)


def idio_core(W, s):
    """§3.2: 60-day BTC beta, residual sigma and today's residual (current bar excluded from the fit)"""
    def mk():
        o = daily_core(W, s)
        n = len(o.days)
        bret = btc_on_days(W, o.days, "r")
        blive = btc_on_days(W, o.days, "live").astype(bool)
        lw = roll_all_live(o.live, 61, 0) & roll_all_live(blive, 61, 0)
        e_t = np.full(n, np.nan)
        sig = np.full(n, np.nan)
        bz = np.full(n, np.nan)
        if n > 61:
            R = swv(o.r, 60)[:n - 60]                          # row i = r[i .. i+59] = the window ending at t-1 = i+59
            B = swv(bret, 60)[:n - 60]
            mr = R.mean(1, keepdims=True)
            mb = B.mean(1, keepdims=True)
            cov = ((R - mr) * (B - mb)).sum(1) / 59.0
            vb = ((B - mb) ** 2).sum(1) / 59.0
            beta = cov / vb
            U = R - beta[:, None] * B
            se = U.std(1, ddof=1)
            sb = B.std(1, ddof=1)
            t = np.arange(60, n)
            e_t[t] = o.r[t] - beta * bret[t]
            sig[t] = se
            bz[t] = bret[t] / sb
        return SimpleNamespace(e=e_t, sig=sig, bz=bz, lw=lw)
    return wcache(W, ("idio", s.i, _MUTATE["on"]), mk)


def cands_b01(W, cell, log=None):
    """§3.1 (B01) and §3.2 (B01I) candidate signals at each daily close"""
    out = []
    n_ann = 0
    tier, setup = cell["tier"], cell["setup"]
    for s in W.segs:
        if s.excluded or "1d" not in s.bars:
            continue
        if tier == "BE" and not (s.base in ("BTC", "ETH") and s.no == 1):
            continue
        o = daily_core(W, s)
        tm = tier_mask(W, s, o.month, tier)
        base = (o.lw33 & np.isfinite(o.atr) & (o.age >= 60) & tm & (o.days >= MAIN[0]) & (o.days <= MAIN[1]) & o.live)
        if not base.any():
            continue
        if setup == "B01":
            trig = o.T1 if cell["trig"] == "T1" else o.T2
            z = o.z1 if cell["trig"] == "T1" else o.z2
            if cell["arm"] == "low":
                trig = trig & (o.dv <= 1.0)
            elif cell["arm"] == "high":
                trig = trig & (o.dv >= 3.0)
            ok = base & trig
        else:
            q = idio_core(W, s)
            b = s.bars["1d"]
            ok = base & q.lw & (q.e <= -3.0 * q.sig) & (b.C / lag(b.C, 1) <= 0.95) & (q.bz > -1.5)
            z = q.e / q.sig
        idx = np.flatnonzero(ok)
        if not len(idx):
            continue
        bz = btc_on_days(W, o.days[idx], "z")
        b = s.bars["1d"]
        alt = rank_at(W, s, o.month[idx])
        for j, t in enumerate(idx):
            day = int(o.days[t])
            flags = dict(sma100=bool(o.sma100[t]), mkt=bool(bz[j] <= -1.5), uniA=s.ident in UNI_A, uniB=s.ident in UNI_B,
                         dv=float(o.dv[t]))
            if setup == "B01I":
                has = ann_in(W, s.ident, (day + 1) * DAY - 72 * H1, (day + 1) * DAY)
                n_ann += int(has)
                if has != bool(cell.get("with_ann", False)):
                    continue
                u = W.unlock.get(s.ident)
                flags.update(ann_cov=day <= ANN_COVER, ann_end=ann_past_end(W, (day + 1) * DAY),
                             unlock=bool(u is not None and len(u) and np.any(np.abs(u - day) <= 3)))
            lim = b.O[t + 1] - 0.25 * o.atr[t] if t + 1 < b.n else np.nan
            out.append(dict(seg=s.i, s=int(t), T=(day + 1) * DAY, key=(float(z[t]), s.sym), atr=float(o.atr[t]),
                            slip=slip_class(s.ident, int(alt[j])), sig_day=day, state_day=day, cex=o.cex, limit=lim,
                            tier=tier, alt_rank=int(alt[j]), flags=flags))
    if setup == "B01I" and log is not None:
        log.append(f"{cell['id']}: {n_ann} trigger signals have a delist-type announcement in their 72 h window "
                   f"({'kept, the rest dropped' if cell.get('with_ann') else 'dropped'})")
    return out


def tf_core(W, s, tf, K):
    """B03 arrays of one coin and timeframe: the live window, screening z (§3.3), computed once"""
    def mk():
        b = s.bars[tf]
        r = b.get("r")
        win = roll_all_live(b.live, K + 1, 0)
        zf = r / roll_sd_prev_fast(r, K)
        days = b.t_open(np.arange(b.n)) // DAY
        return SimpleNamespace(r=r, win=win, zf=zf, days=days, month=month_of_day(days), atr=b.get("atr"),
                               age=days - s.listing)
    return wcache(W, ("tf", s.i, tf, K), mk)


def btc_tf_z(W, tf, K):
    """BTC z on the same bar and timeframe (B03 report-only market-wide split), by global bar index"""
    def mk():
        if W.btc is None or tf not in W.btc.bars:
            return None
        b = W.btc.bars[tf]
        r = b.get("r")
        return (b.g0, r / roll_sd_prev_fast(r, K))
    return wcache(W, ("btcz", tf, K), mk)


def cands_b03(W, cell):
    """§3.3 forced-flow capitulation buy: z_t <= thr with the F1 (or report-only none / F2) filter"""
    tf = cell["tf"]
    K, thr = (720, -4.0) if tf == "1h" else (180, -3.0)
    out = []
    bz = btc_tf_z(W, tf, K)
    for s in W.segs:
        if s.excluded or tf not in s.bars:
            continue
        if cell["tier"] == "BE" and not (s.base in ("BTC", "ETH") and s.no == 1):
            continue
        b = s.bars[tf]
        o = tf_core(W, s, tf, K)
        tm = tier_mask(W, s, o.month, cell["tier"])
        pre = (o.win & (o.zf <= thr + 0.05) & np.isfinite(o.atr) & (o.age >= 30) & tm & (o.days >= MAIN[0])
               & (o.days <= MAIN[1]))
        idx = np.flatnonzero(pre)
        if not len(idx):
            continue
        sd = _roll_sd_exact(o.r, K, idx.astype(np.int64))
        z = o.r[idx] / sd
        keep = z <= thr
        idx, z = idx[keep], z[keep]
        for t, zt in zip(idx, z):
            filt = cell.get("filter", "F1")
            if filt == "F1":
                if b.P is None:
                    continue
                prev = b.P[t - K:t]
                pv = prev[np.isfinite(prev)]
                if not np.isfinite(b.P[t]) or len(pv) < 0.9 * K:
                    continue
                if not b.P[t] <= np.percentile(pv, 5):
                    continue
            elif filt == "F2":
                if not (b.V[t] > 0 and 1.0 - b.TBV[t] / b.V[t] >= 0.60 and b.QV[t] >= 3.0 * np.median(b.QV[t - K:t])):
                    continue
            day = int(o.days[t])
            tclose = int(b.t_close(t))
            alt = int(rank_at(W, s, [o.month[t]])[0])
            mk_ = False
            if bz is not None:
                gi = b.g0 + t - bz[0]
                mk_ = bool(0 <= gi < len(bz[1]) and bz[1][gi] <= -2.0)
            out.append(dict(seg=s.i, s=int(t), T=tclose, key=(float(zt), s.sym), atr=float(o.atr[t]), ref=float(b.L[t]),
                            tgt=float(b.C[t - 1]), slip=slip_class(s.ident, alt), sig_day=day,
                            state_day=tclose // DAY - 1, limit=float(b.C[t]), tier=cell["tier"], alt_rank=alt,
                            flags=dict(twelve=s.ident in TWELVE, mkt=mk_, z=float(zt))))
    return out


@njit(cache=True)
def _r2_subs(O, H, L, C, live, Ls, maxhold):
    """§3.7 virtual S01 subs (no costs): n[t] per J15; -1 on a missing bar"""
    n = len(C)
    cnt = np.zeros(n, np.int64)
    for i in range(n):
        if not np.isfinite(C[i]):
            cnt[i] = -1
    for L_ in Ls:
        is_open = False
        pend = False
        pend_S = 0.0
        stop = 0.0
        T = 0.0
        e = -1
        for u in range(n):
            if not np.isfinite(O[u]):
                continue
            if pend:
                pend = False
                if O[u] - pend_S > 0:                          # D > 0 (swing S01: S_eff0 = M_s)
                    is_open = True
                    e = u
                    stop = pend_S
                    T = pend_S
            if is_open and u > e:
                if O[u] <= stop or u >= e + maxhold:
                    is_open = False
            if is_open and L[u] <= stop:
                is_open = False
            # close of u: window values
            okw = u - L_ >= 0
            if okw:
                for k in range(u - L_, u + 1):
                    if not live[k]:
                        okw = False
                        break
            M = np.nan
            okm = u - L_ + 1 >= 0
            if okm:
                for k in range(u - L_ + 1, u + 1):
                    if not live[k]:
                        okm = False
                        break
            if okm:
                mx = -1e300
                mn = 1e300
                for k in range(u - L_ + 1, u + 1):
                    mx = max(mx, C[k])
                    mn = min(mn, C[k])
                M = (mx + mn) / 2.0
            if is_open and np.isfinite(M) and M > T:
                T = M
                stop = T
            sig = False
            if (not is_open) and okw and live[u]:
                mp = -1e300
                for k in range(u - L_, u):
                    mp = max(mp, C[k])
                if C[u] > mp:
                    sig = True
            if sig:
                pend = True
                pend_S = M
                cnt[u] += 1
            elif is_open and not (u + 1 >= e + maxhold):
                cnt[u] += 1
    return cnt


R2_LS = np.array([5, 10, 20, 30, 60, 90, 150, 250, 360], np.int64)


def r2_core(W, s):
    def mk():
        b = s.bars["1d"]
        nn = _r2_subs(b.O, b.H, b.L, b.C, b.live, R2_LS, 365)
        days = b.g0 + np.arange(b.n)
        return SimpleNamespace(n=nn, days=days, month=month_of_day(days), atr=b.get("atr"), m20=b.get("m20"))
    return wcache(W, ("r2", s.i), mk)


def cands_r2(W, cell):
    k = cell["k"]
    out = []
    for s in W.segs:
        if s.excluded or "1d" not in s.bars or not s.r2.any():
            continue
        o = r2_core(W, s)
        b = s.bars["1d"]
        mem = tier_mask(W, s, o.month, "TOP20")
        ok = (o.n >= k) & mem & np.isfinite(o.atr) & b.live & (o.days >= MAIN[0]) & (o.days <= MAIN[1])
        idx = np.flatnonzero(ok)
        if not len(idx):
            continue
        cex = (o.n >= 0) & (o.n < k)
        ra = rank_at(W, s, o.month[idx], "rank_all")
        alt = rank_at(W, s, o.month[idx])
        for j, t in enumerate(idx):
            day = int(o.days[t])
            out.append(dict(seg=s.i, s=int(t), T=(day + 1) * DAY, key=(-float(o.n[t]), int(ra[j]), s.sym),
                            atr=float(o.atr[t]), slip=slip_class(s.ident, int(alt[j])), sig_day=day, state_day=day, cex=cex,
                            rat=o.m20, tier="TOP20", alt_rank=int(alt[j]),
                            flags=dict(n_t=int(o.n[t]), rank_all=int(ra[j]), seenB6=s.ident in B6_SEEN)))
    return out


def r2_hook(W, cell):
    """§3.7 fresh crossing: after a stop, ratchet, funding-stop or forced exit, a close with n < k first"""
    k = cell["k"]

    def hook(bk, q, T):
        s = W.segs[q["seg"]]
        code = bk.last_exit_code.get(s.ident)
        if code not in ("stop", "trail", "fstop", "forced"):
            return True
        xt = bk.last_exit[s.ident]
        o = r2_core(W, s)
        b = s.bars["1d"]
        tc = b.t_close(np.arange(b.n))
        m = (tc > xt) & (tc < T) & (o.n >= 0) & (o.n < k)
        return bool(m.any())
    return hook


def cands_r2subs(W, cell, L_):
    """J33: S01 sub-trades of one lookback on TOP20 members (uncounted comparison with the swing study)"""
    out = []
    for s in W.segs:
        if s.excluded or "1d" not in s.bars or not s.r2.any():
            continue
        b = s.bars["1d"]
        C = b.C
        days = b.g0 + np.arange(b.n)
        month = month_of_day(days)
        okw = roll_all_live(b.live, L_, 0)
        mid = (roll(C, L_, np.max) + roll(C, L_, np.min)) / 2.0
        mid[~roll_all_live(b.live, L_ - 1, 0)] = np.nan
        sig = okw & (C > lag(roll(C, L_, np.max), 1)) & tier_mask(W, s, month, "TOP20") & (days >= MAIN[0]) & (days <= MAIN[1])
        alt = rank_at(W, s, month)
        for t in np.flatnonzero(sig):
            out.append(dict(seg=s.i, s=int(t), T=int(days[t] + 1) * DAY, key=(0.0, s.sym), atr=0.0, ref=float(mid[t]),
                            slip=slip_class(s.ident, int(alt[t])), sig_day=int(days[t]), state_day=int(days[t]), rat=mid,
                            tier="TOP20", alt_rank=int(alt[t]), flags=dict(L=L_, seenB6=s.ident in B6_SEEN)))
    return out


# ---------------------------------------------------------------- B05 hype-rally fade (§3.5): its own loop (arming state)
def real_funding_view(s):
    return s.fund_t, s.fund_r


def fund_latest_iv(rt, rr, ct):
    """§3.5 (4)/(5) at closes ct: has (a real settlement in (ct - 8 h, ct]), latest rate, current interval in hours
    (rounded spacing of the last two real settlements at or before ct; NaN with fewer than two)"""
    ct = np.asarray(ct, np.int64)
    if not len(rt):
        n = len(ct)
        return np.zeros(n, bool), np.full(n, np.nan), np.full(n, np.nan)
    j = np.searchsorted(rt, ct, side="right") - 1
    jj = np.maximum(j, 0)
    has = (j >= 0) & (rt[jj] > ct - 8 * H1)
    latest = np.where(has, rr[jj], np.nan)
    iv = np.where(j >= 1, np.round((rt[jj] - rt[np.maximum(j - 1, 0)]) / H1), np.nan)
    return has, latest, iv


def a1_funding(rt, rr, ct):
    """§3.5 A1 funding leg (J12): mean of rate_i x 8 / interval_i over real settlements in (ct - 72 h, ct] (each with a
    predecessor) >= 0.0003, at least 3 of them"""
    a = np.searchsorted(rt, ct - 72 * H1, side="right")
    b = np.searchsorted(rt, ct, side="right")
    vals = []
    for q in range(max(a, 1), b):
        ivq = round((rt[q] - rt[q - 1]) / H1)
        if ivq > 0:
            vals.append(rr[q] * 8.0 / ivq)
    return len(vals) >= 3 and float(np.mean(vals)) >= 0.0003


def b05_setup(W, s, arm):
    """per 4h bar: conditions (1)-(6) (and the crowding arm) of §3.5; z18; the trigger bars"""
    def mk():
        b = s.bars["4h"]
        d = s.bars["1d"]
        n = b.n
        C = b.C
        idx = np.arange(n)
        ot = b.t_open(idx)
        ct = ot + b.blen
        R18 = np.log(C / lag(C, 18))
        lw18 = roll_all_live(b.live, 18, 0)
        # daily s30 before the rally window: D* = last day whose close <= close of bar t-18
        tstart = ct - 18 * b.blen
        Dst = tstart // DAY - 1
        dr = d.get("r")
        dsd = roll_sd(dr, 30)
        dlw = roll_all_live(d.live, 30, 0)
        k = Dst - d.g0
        okk = (k >= 0) & (k < d.n)
        s30 = np.full(n, np.nan)
        s30[okk] = np.where(dlw[k[okk]], dsd[k[okk]], np.nan)
        thr = np.maximum(math.log(1.30), 3.0 * s30 * math.sqrt(3.0))
        c1 = lw18 & (R18 >= thr)
        z18 = R18 / (s30 * math.sqrt(3.0))
        ema = d.get("ema20")
        kd = ot // DAY - 1 - d.g0
        okd = (kd >= 0) & (kd < d.n)
        e20 = np.full(n, np.nan)
        e20[okd] = ema[kd[okd]]
        c2 = C >= 1.25 * e20
        age = ot // DAY - s.listing
        c3 = age >= 30
        rt, rr = real_funding_view(s)
        has, latest, iv = fund_latest_iv(rt, rr, ct)
        c4 = has & (latest >= 0)
        c5 = has & np.isfinite(iv) & ~((iv == 1) & (np.abs(latest) >= 0.001))
        atr = b.get("atr")
        c6 = np.isfinite(atr) & b.live
        setup = c1 & c2 & c3 & c4 & c5 & c6
        trig = np.zeros(n, bool)
        trig[1:] = b.live[1:] & b.live[:-1] & (C[1:] < b.L[:-1])
        A1 = np.zeros(n, bool)
        A2 = np.zeros(n, bool)
        for t in np.flatnonzero(setup):
            if arm == "A1":
                fund_ok = a1_funding(rt, rr, int(ct[t]))
                lo = t - 17
                tq = b.TBQ[lo:t + 1].sum()
                qq = b.QV[lo:t + 1].sum()
                A1[t] = fund_ok and lo >= 0 and lw18[t] and qq > 0 and tq / qq >= 0.53
            elif arm == "A2":
                a_now = oiv_at(W, s.sym, int(ct[t]))
                a_old = oiv_at(W, s.sym, int(ct[t] - 72 * H1))
                A2[t] = np.isfinite(a_now) and np.isfinite(a_old) and a_now >= 1.5 * a_old
        armok = setup if arm == "A0" else (setup & A1 if arm == "A1" else setup & A2)
        days = ot // DAY
        return SimpleNamespace(setup=setup, armok=armok, z18=z18, trig=trig, days=days, month=month_of_day(days),
                               ct=ct, atr=atr)
    return wcache(W, ("b05", s.i, arm), mk)


def oiv_rows(W, sym):
    """§3.5 A2: metrics rows de-duplicated by stamp (first kept), OI value 0 / NaN dropped"""
    def mk():
        m = W.metrics.get(sym)
        if m is None or not len(m):
            return (np.zeros(0, np.int64), np.zeros(0))
        ct = np.asarray(m["ct_ms"], np.int64)
        v = np.asarray(m["oiv"], float)
        o = np.argsort(ct, kind="stable")
        ct, v = ct[o], v[o]
        first = np.r_[True, ct[1:] != ct[:-1]]
        ct, v = ct[first], v[first]
        ok = np.isfinite(v) & (v != 0)
        return (ct[ok] // 1000, v[ok])
    return wcache(W, ("oiv", sym), mk)


def oiv_at(W, sym, tau):
    """OIV(tau): the row with the latest stamp <= tau - 15 min, and within 60 min before that bound, else NaN"""
    ct, v = oiv_rows(W, sym)
    bound = tau - MT_OFFSET
    i = np.searchsorted(ct, bound, side="right") - 1
    if i < 0 or ct[i] < bound - MT_SEARCH:
        return np.nan
    return float(v[i])


def run_b05(W, cell, cost, log=None):
    """§3.5: arming (12-bar window that never restarts, 168 h cooldown from the last exit to the arming close), trigger
    C_s < L_{s-1}, cap 2 (highest z18 first), market short at O_{s+1}"""
    c = cost_of(cost)
    log = log if log is not None else []
    arm, tier = cell["arm"], cell["tier"]
    arming = []
    for s in W.segs:
        if s.excluded or "4h" not in s.bars or "1d" not in s.bars:
            continue
        o = b05_setup(W, s, arm)
        tm = tier_mask(W, s, o.month, tier)
        ok = o.armok & tm & (o.days >= MAIN[0]) & (o.days <= MAIN[1])
        for t in np.flatnonzero(ok):
            arming.append((int(o.ct[t]), s.i, int(t)))
    arming.sort()
    bk = Book(cell["cap"], 168 * H1)
    win_end = {}                                              # seg -> close time until which it is inside a window
    trig = []                                                 # heap of (close time, seg, s, t0)
    out = []
    i = 0
    while i < len(arming) or trig:
        T = min(arming[i][0] if i < len(arming) else 1 << 62, trig[0][0] if trig else 1 << 62)
        # triggers at the close T (entries at the next open), highest z18 first
        grp = []
        while trig and trig[0][0] == T:
            grp.append(heapq.heappop(trig))
        if grp:
            bk.prune(T)
            free = bk.cap - bk.used(T)
            grp.sort(key=lambda g: (-g[4], W.segs[g[1]].sym))
            order = 0
            for (_, si, sb, t0, z18) in grp:
                s = W.segs[si]
                b = s.bars["4h"]
                e = sb + 1
                if e > b.last or not b.live[e]:
                    log.append(f"{cell['id']} void (no live entry bar) {s.key}")
                    continue
                if free <= 0:
                    log.append(f"{cell['id']} cap full {s.key} {T}")
                    continue
                free -= 1
                rec = enter_b05(W, cell, c, s, b, sb, t0, z18, order, log)
                order += 1
                if rec is not None:
                    out.append(rec)
                    bk.add(s.ident, rec["t_entry"], rec["t_exit"], rec["exit_type"])
        # arming at the close T
        while i < len(arming) and arming[i][0] == T:
            _, si, t0 = arming[i]
            i += 1
            s = W.segs[si]
            if T <= win_end.get(si, -1):
                continue
            bk.prune(T)
            if bk.coin_open(s.ident, T) or not bk.cooled(s.ident, T):
                continue
            o = b05_setup(W, s, arm)
            b = s.bars["4h"]
            hit = -1
            for sb in range(t0 + 1, min(t0 + 12, b.n - 1) + 1):
                if o.trig[sb]:
                    hit = sb
                    break
            if hit >= 0:
                win_end[si] = int(b.t_close(hit))
                heapq.heappush(trig, (int(b.t_close(hit)), si, hit, t0, float(o.z18[t0])))
            else:
                win_end[si] = int(b.t_close(t0 + 12))
    return out


def enter_b05(W, cell, c, s, b, sb, t0, z18, order, log):
    d = -1
    alt = int(rank_at(W, s, month_of_day([b.t_open(sb) // DAY]))[0])
    slip = slip_class(s.ident, alt)
    sx = slip * c["slip"]
    e = sb + 1
    E = b.O[e] * (1 + d * sx)
    Hh = np.nanmax(b.H[t0 - 17:sb + 1])
    atr = b05_setup(W, s, cell["arm"]).atr[sb]
    kind, k, p, cap = STOP_SPECS["B05"][cell["stop"]]
    S0 = stop_level(kind, k, p, cap, d, E, atr, Hh)
    D = d * (E - S0)
    if not D > 0:
        log.append(f"{cell['id']} skipped D <= 0 {s.key}")
        return None
    TP = E - 3.0 * D
    t_entry = int(b.t_open(e))
    res = run_path(W, s, "4h", cell, c, d, e, E, S0, D, t_entry, texit=e + 30, tgt=TP if TP > 0 else np.nan,
                   tkind=2 if TP > 0 else 0, sx=sx)
    gap = res[0] in (1, 2) and res[3] == b.t_open(res[1])
    day = int(b.t_open(sb) // DAY)
    extra = dict(sig_day=day, sig_t=int(b.t_close(sb)), score=float(z18), order=order, slip=slip, atr_ref=float(atr),
                 target=float(TP), tier=cell["tier"], alt_rank=alt, state_day=int(b.t_close(sb)) // DAY - 1,
                 t0_day=int(b.t_open(t0) // DAY), H_ref=float(Hh), gap_stop=bool(gap))
    return trade_record(cell, W, s, "4h", d, e, E, S0, D, c["fee"], res, t_entry, extra)


# ---------------------------------------------------------------- books (B04 §3.4, R1 §3.6): one numba kernel for the
# actual book and the random-book control (§6.3)
class Panel:
    """every segment's bars of one timeframe concatenated, with the funding tables, for the numba kernels"""

    def __init__(self, W, tf):
        self.tf, self.blen = tf, BLEN[tf]
        n = len(W.segs)
        self.off = np.zeros(n + 1, np.int64)
        self.g0 = np.zeros(n, np.int64)
        self.last = np.full(n, -1, np.int64)
        self.ft_off = np.zeros(n + 1, np.int64)
        self.fc_off = np.zeros(n + 1, np.int64)
        O, H, L, C, A, FT, FL, FS = [], [], [], [], [], [], [], []
        p = q = r = 0
        for s in W.segs:
            b = s.bars.get(tf)
            if b is not None and tf in s.ftab:
                O.append(b.O); H.append(b.H); L.append(b.L); C.append(b.C); A.append(b.get("atr"))
                self.g0[s.i], self.last[s.i] = b.g0, b.last
                p += b.n
                taus, cl, cs = s.ftab[tf]
                FT.append(taus); FL.append(cl); FS.append(cs)
                q += len(taus)
                r += len(cl)
            else:
                FL.append(np.zeros(1)); FS.append(np.zeros(1))
                r += 1
            self.off[s.i + 1] = p
            self.ft_off[s.i + 1] = q
            self.fc_off[s.i + 1] = r
        cat = lambda xs, t: np.ascontiguousarray(np.concatenate(xs).astype(t)) if xs else np.zeros(0, t)
        self.O, self.H, self.L, self.C, self.ATR = (cat(x, float) for x in (O, H, L, C, A))
        self.FT = cat(FT, np.int64)
        self.FL, self.FS = cat(FL, float), cat(FS, float)


def panel(W, tf):
    return wcache(W, ("panel", tf), lambda: Panel(W, tf))


@njit(cache=True)
def _book_chain(slot_T, el_seg, el_atr, el_e, el_x, el_slip, sel_off, sel_pos, sel_side,
                skind, sk, sp, scap, slipm, fee, fstop, fmc, fmi,
                PO, PH, PL, PC, seg_off, seg_g0, seg_last, blen, FT, FL, FS, ft_off, fc_off, nseg):
    """one account path (B04 offset / R1): legs enter at the rebalance open, expire at the next rebalance open of the chain
    (carry-over when re-selected on the same side, J7/J8), hard stops on the bars, funding stop, forced close.
    Returns per-trade arrays (one row per started trade)."""
    nsel = len(sel_pos)
    r_slot = np.empty(nsel, np.int64); r_pos = np.empty(nsel, np.int64); r_side = np.empty(nsel, np.int64)
    r_e = np.empty(nsel, np.int64); r_x = np.empty(nsel, np.int64); r_code = np.empty(nsel, np.int64)
    r_E = np.empty(nsel); r_X = np.empty(nsel); r_S0 = np.empty(nsel); r_D = np.empty(nsel)
    r_fin = np.empty(nsel); r_fout = np.empty(nsel); r_fund = np.empty(nsel)
    r_te = np.empty(nsel, np.int64); r_tx = np.empty(nsel, np.int64); r_carry = np.zeros(nsel, np.int64)
    v_slot = np.empty(nsel, np.int64); v_pos = np.empty(nsel, np.int64); v_why = np.empty(nsel, np.int64)
    v_side = np.empty(nsel, np.int64)
    nv = 0
    nr = 0
    busy = np.full(nseg, -1, np.int64)
    maxl = 1
    for k in range(len(slot_T)):
        maxl = max(maxl, sel_off[k + 1] - sel_off[k])
    lg_rec = np.empty(maxl, np.int64); lg_x = np.empty(maxl, np.int64); lg_pend = np.empty(maxl, np.int64)
    lg_seg = np.empty(maxl, np.int64); lg_side = np.empty(maxl, np.int64); lg_sx = np.empty(maxl)
    nl_rec = np.empty(maxl, np.int64); nl_x = np.empty(maxl, np.int64); nl_pend = np.empty(maxl, np.int64)
    nl_seg = np.empty(maxl, np.int64); nl_side = np.empty(maxl, np.int64); nl_sx = np.empty(maxl)
    nopen = 0
    rat = np.zeros(0)
    cex = np.zeros(0, np.bool_)
    for k in range(len(slot_T) + 1):
        T = slot_T[k] if k < len(slot_T) else -1
        a = sel_off[k] if k < len(slot_T) else 0
        b = sel_off[k + 1] if k < len(slot_T) else 0
        consumed = np.zeros(max(b - a, 1), np.bool_)
        nn = 0
        for li in range(nopen):                                 # legs alive at their expiry open
            rec = lg_rec[li]
            sg = lg_seg[li]
            x = lg_x[li]
            d = lg_side[li]
            o = seg_off[sg]
            t_x = (seg_g0[sg] + x) * blen
            Ox = PO[o + x]
            cj = -1
            if t_x == T and lg_pend[li] != 7:
                for j in range(a, b):
                    if (not consumed[j - a]) and el_seg[sel_pos[j]] == sg and sel_side[j] == d:
                        cj = j
                        break
            r_x[rec] = x
            r_tx[rec] = t_x
            if cj >= 0:                                          # carry-over (§2.7): X = O, no fee, no slippage
                r_X[rec] = Ox
                r_fout[rec] = 0.0
                r_code[rec] = 11
                consumed[cj - a] = True
                p = sel_pos[cj]
                E = Ox
                S0 = _stop_level(skind, sk, sp, scap, d, E, el_atr[p], np.nan)
                D = d * (E - S0)
                if not D > 0:
                    busy[sg] = t_x
                    v_slot[nv] = k; v_pos[nv] = p; v_why[nv] = 3; v_side[nv] = d
                    nv += 1
                    continue
                n = seg_off[sg + 1] - o
                fc = FL[fc_off[sg]:fc_off[sg + 1]] if d > 0 else FS[fc_off[sg]:fc_off[sg + 1]]
                sx = el_slip[p] * slipm
                res = sim_path(PO[o:o + n], PH[o:o + n], PL[o:o + n], PC[o:o + n], seg_g0[sg], blen, seg_last[sg], x, d,
                               E, sx, fee, S0, rat, cex, -1, np.nan, 0, 1.0, 0.0, FT[ft_off[sg]:ft_off[sg + 1]], fc,
                               t_x, D, fstop, fmc, fmi, el_x[p])
                r_slot[nr] = k; r_pos[nr] = p; r_side[nr] = d; r_e[nr] = x; r_E[nr] = E; r_S0[nr] = S0; r_D[nr] = D
                r_fin[nr] = 0.0; r_te[nr] = t_x; r_carry[nr] = 1
                if res[0] == 9:
                    nl_rec[nn] = nr; nl_x[nn] = res[1]; nl_pend[nn] = res[7]; nl_seg[nn] = sg; nl_side[nn] = d
                    nl_sx[nn] = sx
                    r_fund[nr] = res[5]
                    nn += 1
                else:
                    r_x[nr] = res[1]; r_X[nr] = res[2]; r_tx[nr] = res[3]; r_fout[nr] = res[4]; r_fund[nr] = res[5]
                    r_code[nr] = res[0]
                    busy[sg] = res[3]
                nr += 1
            else:                                                # rebalance exit or funding stop at the open
                r_X[rec] = Ox * (1.0 - d * lg_sx[li])
                r_fout[rec] = fee
                r_code[rec] = 7 if lg_pend[li] == 7 else 10
                if t_x > busy[sg]:
                    busy[sg] = t_x
        for j in range(a, b):                                    # new legs at this rebalance open
            if consumed[j - a]:
                continue
            p = sel_pos[j]
            sg = el_seg[p]
            e = el_e[p]
            d = sel_side[j]
            if e < 0:                                            # §2.5 / J46: no live entry bar (void, logged)
                v_slot[nv] = k; v_pos[nv] = p; v_why[nv] = 1; v_side[nv] = d
                nv += 1
                continue
            o = seg_off[sg]
            t_e = (seg_g0[sg] + e) * blen
            if busy[sg] >= t_e:                                  # J7: exited at this open (or still open)
                v_slot[nv] = k; v_pos[nv] = p; v_why[nv] = 2; v_side[nv] = d
                nv += 1
                continue
            sx = el_slip[p] * slipm
            E = PO[o + e] * (1.0 + d * sx)
            S0 = _stop_level(skind, sk, sp, scap, d, E, el_atr[p], np.nan)
            D = d * (E - S0)
            if not D > 0:
                v_slot[nv] = k; v_pos[nv] = p; v_why[nv] = 3; v_side[nv] = d
                nv += 1
                continue
            n = seg_off[sg + 1] - o
            fc = FL[fc_off[sg]:fc_off[sg + 1]] if d > 0 else FS[fc_off[sg]:fc_off[sg + 1]]
            res = sim_path(PO[o:o + n], PH[o:o + n], PL[o:o + n], PC[o:o + n], seg_g0[sg], blen, seg_last[sg], e, d,
                           E, sx, fee, S0, rat, cex, -1, np.nan, 0, 1.0, 0.0, FT[ft_off[sg]:ft_off[sg + 1]], fc,
                           t_e, D, fstop, fmc, fmi, el_x[p])
            r_slot[nr] = k; r_pos[nr] = p; r_side[nr] = d; r_e[nr] = e; r_E[nr] = E; r_S0[nr] = S0; r_D[nr] = D
            r_fin[nr] = fee; r_te[nr] = t_e; r_carry[nr] = 0
            if res[0] == 9:
                nl_rec[nn] = nr; nl_x[nn] = res[1]; nl_pend[nn] = res[7]; nl_seg[nn] = sg; nl_side[nn] = d
                nl_sx[nn] = sx
                r_fund[nr] = res[5]
                nn += 1
            else:
                r_x[nr] = res[1]; r_X[nr] = res[2]; r_tx[nr] = res[3]; r_fout[nr] = res[4]; r_fund[nr] = res[5]
                r_code[nr] = res[0]
                busy[sg] = res[3]
            nr += 1
        for li in range(nn):
            lg_rec[li] = nl_rec[li]; lg_x[li] = nl_x[li]; lg_pend[li] = nl_pend[li]; lg_seg[li] = nl_seg[li]
            lg_side[li] = nl_side[li]; lg_sx[li] = nl_sx[li]
        nopen = nn
    return (nr, r_slot[:nr], r_pos[:nr], r_side[:nr], r_e[:nr], r_x[:nr], r_E[:nr], r_X[:nr], r_S0[:nr], r_D[:nr],
            r_fin[:nr], r_fout[:nr], r_fund[:nr], r_code[:nr], r_te[:nr], r_tx[:nr], r_carry[:nr],
            nv, v_slot[:nv], v_pos[:nv], v_why[:nv], v_side[:nv])


@njit(cache=True, parallel=True)
def _book_ctrl(n_chains, ch_slot0, ch_slot1, slot_T, el_seg, el_atr, el_e, el_x, el_slip, sel_off, SEL, sel_side,
               skind, sk, sp, scap, fee, fstop, PO, PH, PL, PC, seg_off, seg_g0, seg_last, blen, FT, FL, FS, ft_off,
               fc_off, nseg, out_n, out_sum, out_big, out_gsum, out_carry):
    """§6.3 books: each set j is a full random book path (SEL[j] = drawn eligible positions); base costs. Report-only
    extras: the R sum before trading costs (fills at the raw open / stop / close, no fee, no slippage, no funding; see
    cost_free_R) and the number of carried-in trades, so a p_mean can be split into skill and turnover"""
    for j in prange(SEL.shape[0]):
        n = 0
        sm = 0.0
        bg = 0
        gs = 0.0
        nc = 0
        for c in range(n_chains):
            k0 = ch_slot0[c]
            k1 = ch_slot1[c]
            so = sel_off[k0:k1 + 1] - sel_off[k0]
            sp_ = SEL[j, sel_off[k0]:sel_off[k1]]
            sd_ = sel_side[sel_off[k0]:sel_off[k1]]
            res = _book_chain(slot_T[k0:k1], el_seg, el_atr, el_e, el_x, el_slip, so, sp_, sd_, skind, sk, sp, scap,
                              1.0, fee, fstop, 1.0, 1.0, PO, PH, PL, PC, seg_off, seg_g0, seg_last, blen, FT, FL, FS,
                              ft_off, fc_off, nseg)
            nr = res[0]
            for i in range(nr):
                d = res[3][i]
                E = res[6][i]; X = res[7][i]; D = res[9][i]
                R = (d * (X - E) - res[10][i] * E - res[11][i] * X - res[12][i]) / D
                n += 1
                sm += R
                sx = el_slip[res[2][i]]
                Em = E / (1.0 + d * sx) if res[10][i] > 0 else E
                cd_ = res[13][i]
                if cd_ == 11:
                    Xm = X
                elif cd_ == 1 or cd_ == 2 or cd_ == 8:
                    Xm = X / (1.0 - 2.0 * d * sx)
                else:
                    Xm = X / (1.0 - d * sx)
                gs += d * (Xm - Em) / D
                nc += res[16][i]
                if R >= 3.0:
                    bg += 1
        out_n[j] = n
        out_sum[j] = sm
        out_big[j] = bg
        out_gsum[j] = gs
        out_carry[j] = nc


def book_spec(cell, end=DATA_END):
    """slot calendar of a book cell: list of chains, each a list of rebalance days (signal day t-1 in the main window,
    t <= the data end), and the hold in days"""
    end = min(int(end), DATA_END)
    if cell["setup"] == "R1":
        if cell["form"] == "A":
            days = list(range(MAIN[0] + 1, end + 1))
            return [days], 1
        mon = [d for d in range(MAIN[0] + 1, end + 1) if (d + 3) % 7 == 0]
        return [mon], 7
    mon = [d for d in range(dnum("2022-01-03"), end + 1) if (d + 3) % 7 == 0]
    chains = [[d for j, d in enumerate(mon) if j % 4 == k] for k in range(4)]
    return chains, 28


def book_core(W, s):
    """per coin daily arrays for the book rules (indexed by rebalance day t: values known at the close of t-1)"""
    def mk():
        b = s.bars["1d"]
        n = b.n
        days = b.g0 + np.arange(n) + 1                         # t = day after bar i
        C, live = b.C, b.live
        r = b.get("r")
        atr = b.get("atr")
        v60 = roll_sd(r, 60)                                   # sd(r_{t-60} .. r_{t-1}) at bar t-1
        lw = {k: roll_all_live(live, k, 0) for k in (1, 7, 30, 60, 63, 70, 77, 90)}
        qv = b.QV
        dv = qv / lag(roll(qv, 30, np.mean), 1)
        a = W.ann.get(s.ident)
        if a is not None and len(a):
            tt = days * DAY
            has = np.searchsorted(a, tt, side="right") - np.searchsorted(a, tt - 30 * DAY, side="left") > 0
        else:
            has = np.zeros(n, bool)
        return SimpleNamespace(days=days, C=C, live=live, atr=atr, v60=v60, lw=lw, dv=dv, ann=has,
                               month_t=month_of_day(days), month_s=month_of_day(days - 1), age=days - s.listing)
    return wcache(W, ("book", s.i), mk)


def book_elig_table(W, cell):
    """§3.4/§3.6 eligibility of every coin on every rebalance day t, vectorized per coin: {t: [(seg, F, v)]} in the
    segment order (symbol, segment)"""
    key = ("belig", cell["setup"], cell.get("form"), cell.get("L"), cell.get("skip"), cell.get("tier"),
           cell.get("volF"), cell.get("dv1"), cell.get("with_ann"))

    def mk():
        setup = cell["setup"]
        table = {}
        removed = {}                                          # coin-days dropped by the 30-day announcement filter
        for s in W.segs:
            if s.excluded or "1d" not in s.bars:                # J46: no 4h series = eligible, its leg is void
                continue
            b = s.bars["1d"]
            o = book_core(W, s)
            C = b.C
            use_ann = not (setup == "R1" and cell.get("with_ann"))
            if setup == "R1":
                ok = (tier_mask(W, s, o.month_t, cell.get("tier", "SA")) & (o.age >= 60) & np.isfinite(o.atr))
                if cell["form"] == "A":
                    ok &= o.lw[1]
                    F = np.log(C / lag(C, 1))
                else:
                    ok &= o.lw[7]
                    F = np.log(C / lag(C, 7))
                if cell.get("volF"):
                    ok &= o.lw[60] & np.isfinite(o.v60) & (o.v60 > 0)
                    F = F / o.v60
                if cell.get("dv1"):
                    ok &= o.lw[30] & (o.dv <= 1.0)
                v = np.zeros(b.n)
            else:
                L_, sk_ = cell["L"], cell["skip"]
                need = max(sk_ + L_, 60)
                ok = (tier_mask(W, s, o.month_t, "MV") & (o.age >= 120) & np.isfinite(o.atr)
                      & roll_all_live(b.live, need, 0))
                F = np.log(lag(C, sk_) / lag(C, sk_ + L_))
                v = o.v60
            ok &= np.isfinite(F)
            if use_ann:
                for i in np.flatnonzero(ok & o.ann):
                    removed[int(o.days[i])] = removed.get(int(o.days[i]), 0) + 1
                ok &= ~o.ann
            for i in np.flatnonzero(ok):
                table.setdefault(int(o.days[i]), []).append((s, float(F[i]), float(v[i])))
        table["__ann_removed__"] = removed                     # per day (logged by run_book for the slot days)
        return table
    return wcache(W, key, mk)


def book_eligible(W, cell, day):
    """the eligible list of rebalance day t = day (B04: after the top-third volatility cut, ties by symbol)"""
    out = list(book_elig_table(W, cell).get(int(day), []))
    if cell["setup"] == "B04":
        out.sort(key=lambda x: (-x[2], x[0].sym))
        out = out[:int(math.ceil(len(out) / 3.0))]
    return out


def book_slots(W, cell):
    """eligible lists and the actual selection of every rebalance slot; cached per formation (independent of stop/cost)"""
    key = ("bslots", cell["setup"], cell.get("form"), cell.get("L"), cell.get("skip"), cell["arm"], cell.get("N"),
           cell.get("tier"), cell.get("volF"), cell.get("dv1"), cell.get("with_ann"))

    def mk():
        chains, hold = book_spec(cell, W.data_end)
        rm = book_elig_table(W, cell)["__ann_removed__"]
        N = cell.get("N", 4 if cell["setup"] == "R1" else 3)
        ls = cell["arm"] == "LS"
        if cell["setup"] == "R1":
            need = 8                                           # §3.6: fewer than 8 eligible = no book (both arms)
        else:
            need = 2 * N if (ls and N > 3) else 6              # §3.4: fewer than 6 left = no cohort; J21 for JT
        slot_T, ch0, ch1 = [], [], []
        el_seg, el_atr, el_e, el_x, el_slip, el_F, el_sym, el_day, el_alt = [], [], [], [], [], [], [], [], []
        el_off = [0]
        sel_off = [0]
        sel_pos, sel_side = [], []
        for chain in chains:
            ch0.append(len(slot_T))
            for t in chain:
                slot_T.append(t * DAY)
                el = book_eligible(W, cell, t)
                base = len(el_seg)
                for (s, F, v) in el:
                    b4 = s.bars.get("4h")
                    if b4 is not None:
                        ie = b4.idx_at(t * DAY)
                        ok = 0 <= ie <= b4.last and b4.live[ie]
                        el_e.append(ie if ok else -1)
                        el_x.append(b4.first_present_at_or_after((t + hold) * DAY))
                    else:                                       # J46: no 4h series -> the leg is void
                        el_e.append(-1)
                        el_x.append(-1)
                    el_seg.append(s.i)
                    el_atr.append(float(book_core(W, s).atr[t - 1 - s.bars["1d"].g0]))
                    o = book_core(W, s)
                    alt = int(rank_at(W, s, [o.month_s[t - 1 - s.bars["1d"].g0]])[0])
                    el_alt.append(alt)
                    el_slip.append(slip_class(s.ident, alt))
                    el_F.append(F)
                    el_sym.append(s.sym)
                    el_day.append(t)
                el_off.append(len(el_seg))
                if len(el) >= need:
                    order = sorted(range(len(el)), key=lambda q: (el[q][1], el[q][0].sym))
                    longs = order[:N]
                    picks = [(base + q, 1) for q in longs]
                    if ls:
                        rest = sorted(range(len(el)), key=lambda q: (-el[q][1], el[q][0].sym))
                        shorts = [q for q in rest if q not in longs][:N]
                        picks += [(base + q, -1) for q in shorts]
                    for p, d in picks:
                        sel_pos.append(p)
                        sel_side.append(d)
                sel_off.append(len(sel_pos))
            ch1.append(len(slot_T))
        A = lambda x, t: np.asarray(x, t)
        return SimpleNamespace(slot_T=A(slot_T, np.int64), ch0=A(ch0, np.int64), ch1=A(ch1, np.int64), hold=hold,
                               el_off=A(el_off, np.int64), el_seg=A(el_seg, np.int64), el_atr=A(el_atr, float),
                               el_e=A(el_e, np.int64), el_x=A(el_x, np.int64), el_slip=A(el_slip, float),
                               el_F=A(el_F, float), el_sym=el_sym, el_day=A(el_day, np.int64), el_alt=A(el_alt, np.int64),
                               sel_off=A(sel_off, np.int64), sel_pos=A(sel_pos, np.int64), sel_side=A(sel_side, np.int64),
                               N=N, need=need, ann_removed=int(sum(rm.get(t, 0) for ch in chains for t in ch)))
    return wcache(W, key, mk)


def run_book(W, cell, cost, log=None, sel_override=None):
    """the actual book of a B04/R1 cell (all chains); returns trade dicts; void legs are logged (§2.5, J6, J7, J46)"""
    log = log if log is not None else []
    c = cost_of(cost)
    bs = book_slots(W, cell)
    pn = panel(W, "4h")
    kind, k, p, cap = STOP_SPECS[cell["setup"]][cell["stop"]]
    out = []
    w = cell.get("w", 1.0)
    for ci in range(len(bs.ch0)):
        k0, k1 = int(bs.ch0[ci]), int(bs.ch1[ci])
        so = bs.sel_off[k0:k1 + 1] - bs.sel_off[k0]
        sp_ = (sel_override if sel_override is not None else bs.sel_pos)[bs.sel_off[k0]:bs.sel_off[k1]]
        sd_ = bs.sel_side[bs.sel_off[k0]:bs.sel_off[k1]]
        res = _book_chain(bs.slot_T[k0:k1], bs.el_seg, bs.el_atr, bs.el_e, bs.el_x, bs.el_slip, so, sp_, sd_,
                          kind, k, p, cap, c["slip"], c["fee"], c["fstop"], c["fmc"], c["fmi"],
                          pn.O, pn.H, pn.L, pn.C, pn.off, pn.g0, pn.last, pn.blen, pn.FT, pn.FL, pn.FS, pn.ft_off,
                          pn.fc_off, len(W.segs))
        nr = res[0]
        for i in range(nr):
            slot = int(res[1][i]) + k0
            pos = int(res[2][i])
            s = W.segs[int(bs.el_seg[pos])]
            d = int(res[3][i])
            code = int(res[13][i])
            E, X, D = float(res[6][i]), float(res[7][i]), float(res[9][i])
            fin, fout, fund = float(res[10][i]), float(res[11][i]), float(res[12][i])
            gross = d * (X - E) / D
            fee = (fin * E + fout * X) / D
            t = int(bs.slot_T[slot] // DAY)
            typ = EXIT_NAMES.get(code, str(code))
            x = int(res[5][i])
            forced = (s.end_reason if x == s.bars["4h"].last else "data_end") if typ == "forced" else ""
            out.append(dict(cell=cell["id"], setup=cell["setup"], counted=cell["counted"], coin=s.key, symbol=s.sym,
                            ident=s.ident, renamed=bool(s.rename_from or s.rename_to), side=d, tf="4h", e=int(res[4][i]),
                            x=x, t_entry=int(res[14][i]),
                            t_exit=int(res[15][i]), E=E, X=X, S0=float(res[8][i]), D=D, exit_type=typ, gross_R=gross,
                            fee_R=fee, fund_R=fund / D, R=gross - fee - fund / D, fin=fin, fout=fout, fund=fund,
                            hold=x - int(res[4][i]), forced=forced,
                            n_default=n_default_between(s, int(res[14][i]), int(res[15][i])),
                            entry_day=int(res[14][i]) // DAY, exit_day=int(res[15][i]) // DAY, sig_day=t - 1,
                            sig_t=t * DAY, score=float(bs.el_F[pos]), order=int(i), slip=float(bs.el_slip[pos]),
                            atr_ref=float(bs.el_atr[pos]), target=np.nan, tier=cell.get("tier", "MV"),
                            alt_rank=int(bs.el_alt[pos]), state_day=t - 1, offset=ci, rebal_day=t, carry_in=int(res[16][i]),
                            F=float(bs.el_F[pos]), w=w, ann_cov=t < ANN_COVER_B, ann_end=ann_past_end(W, t * DAY)))
        nv = int(res[17])
        why = {1: "no live entry bar", 2: "J7 exited at this open", 3: "D <= 0"}
        if ci == 0 and not (cell["setup"] == "R1" and cell.get("with_ann")):
            log.append(f"{cell['id']}: the 30-day announcement filter removed {bs.ann_removed} coin eligibilities on the "
                       f"rebalance days (all offsets)")
        for i in range(nv):
            slot = int(res[18][i]) + k0
            pos = int(res[19][i])
            s = W.segs[int(bs.el_seg[pos])]
            log.append(f"{cell['id']} offset {ci} void leg ({why.get(int(res[20][i]), '?')}) {s.key} side "
                       f"{int(res[21][i])} rebalance {dstr(int(bs.slot_T[slot] // DAY))}")
    return out


def book_control(W, cell, n_sets=None, seeds=None, extra=None):
    """§6.3 books: per set, N names per side drawn uniformly without replacement from each slot's eligible list (LS
    disjoint), chronological slot order across chains; returns (n, mean, big) per set"""
    bs = book_slots(W, cell)
    pn = panel(W, "4h")
    seeds = list(seeds) if seeds is not None else list(range(1, (n_sets or N_SETS) + 1))
    nsel = len(bs.sel_pos)
    SEL = np.zeros((len(seeds), nsel), np.int64)
    order = np.argsort(bs.slot_T, kind="stable")             # chronological across chains
    m_per = np.diff(bs.sel_off)
    ne = np.diff(bs.el_off)
    for j, sd in enumerate(seeds):
        rng = np.random.default_rng(sd)
        for k in order:
            m = int(m_per[k])
            if m == 0:
                continue
            idx = rng.choice(int(ne[k]), size=m, replace=False)
            SEL[j, bs.sel_off[k]:bs.sel_off[k] + m] = bs.el_off[k] + idx
    kind, k_, p, cap = STOP_SPECS[cell["setup"]][cell["stop"]]
    on = np.zeros(len(seeds), np.int64)
    osum = np.zeros(len(seeds))
    obig = np.zeros(len(seeds), np.int64)
    ogs = np.zeros(len(seeds))
    oca = np.zeros(len(seeds), np.int64)
    _book_ctrl(len(bs.ch0), bs.ch0, bs.ch1, bs.slot_T, bs.el_seg, bs.el_atr, bs.el_e, bs.el_x, bs.el_slip, bs.sel_off,
               SEL, bs.sel_side, kind, k_, p, cap, FEE_T, FSTOP, pn.O, pn.H, pn.L, pn.C, pn.off, pn.g0, pn.last, pn.blen,
               pn.FT, pn.FL, pn.FS, pn.ft_off, pn.fc_off, len(W.segs), on, osum, obig, ogs, oca)
    if extra is not None:
        extra.update(gross_mean=np.where(on > 0, ogs / np.maximum(on, 1), np.nan),
                     carry_share=np.where(on > 0, oca / np.maximum(on, 1), np.nan))
    return on, np.where(on > 0, osum / np.maximum(on, 1), np.nan), obig, SEL


# ---------------------------------------------------------------- cells (§8)
def all_cells():
    """the 103 counted cells (§8) in a fixed order, then the uncounted report-only rows"""
    C = []

    def add(**k):
        k.setdefault("counted", True)
        k.setdefault("side", 1)
        k["id"] = "|".join(str(k[x]) for x in k["idkeys"])
        if not k["counted"]:
            k["id"] = "x:" + k["id"]
        C.append(k)
    for tier in ("LA", "SA"):
        for trig in ("T1", "T2"):
            for arm in ("all", "low", "high"):
                for st in ("S1", "S2", "S3"):
                    add(setup="B01", tier=tier, trig=trig, arm=arm, stop=st, tf="1d", cap=5, cooldown=72 * H1, hold=5,
                        idkeys=("setup", "tier", "trig", "arm", "stop"))
    for tier in ("LA", "SA"):
        for st in ("S1", "S2", "S3"):
            add(setup="B01I", tier=tier, arm="idio", stop=st, tf="1d", cap=5, cooldown=72 * H1, hold=5,
                idkeys=("setup", "tier", "arm", "stop"))
    for tf, stops in (("1h", ("S2", "S3")), ("4h", ("S1", "S2", "S3"))):
        for tier in ("LA", "SA100"):
            for st in stops:
                add(setup="B03", tf=tf, tier=tier, arm="F1", filter="F1", stop=st, cap=3, cooldown=24 * H1,
                    hold=24 if tf == "1h" else 12, idkeys=("setup", "tf", "tier", "arm", "stop"))
    for L_ in (56, 70):
        for sk_ in (0, 7):
            for arm in ("LS", "LONG"):
                for st in ("S1", "S2", "S3"):
                    add(setup="B04", L=L_, skip=sk_, arm=arm, stop=st, tf="4h", tier="MV", N=3, Lk=f"L{L_}", sk=f"s{sk_}",
                        idkeys=("setup", "Lk", "sk", "arm", "stop"))
    for arm in ("A0", "A1", "A2"):
        for st in ("S1", "S2", "S3"):
            add(setup="B05", tier="SA", arm=arm, stop=st, tf="4h", cap=2, side=-1, idkeys=("setup", "tier", "arm", "stop"))
    for form in ("A", "B"):
        for arm in ("LS", "LONG"):
            for st in ("S1", "S2", "S3"):
                add(setup="R1", form=form, arm=arm, stop=st, tf="4h", tier="SA", N=4,
                    idkeys=("setup", "form", "arm", "stop"))
    for k in (3, 5):
        for st in ("S1", "S2", "S3"):
            add(setup="R2", tier="TOP20", k=k, kk=f"k{k}", arm=f"k{k}", stop=st, tf="1d", cap=R2_MAX, cooldown=0,
                hold=0, idkeys=("setup", "tier", "kk", "stop"))
    assert sum(c["counted"] for c in C) == N_CELLS, "§8: 103 counted cells"
    # ---- uncounted (§8 'not counted'); no random control (J19)
    for trig in ("T1", "T2"):
        for arm in ("all", "low", "high"):
            for st in ("S1", "S2", "S3"):
                add(setup="B01", tier="BE", trig=trig, arm=arm, stop=st, tf="1d", cap=5, cooldown=72 * H1, hold=5,
                    counted=False, idkeys=("setup", "tier", "trig", "arm", "stop"))
    for tier in ("LA", "SA"):
        for trig in ("T1", "T2"):
            for st in ("S1", "S2", "S3"):
                add(setup="B01", tier=tier, trig=trig, arm="all", stop=st, tf="1d", cap=5, cooldown=72 * H1, hold=5,
                    entry="maker", ek="maker", counted=False, idkeys=("setup", "tier", "trig", "arm", "ek", "stop"))
    for tier in ("LA", "SA"):
        for st in ("S1", "S2", "S3"):
            add(setup="B01I", tier=tier, arm="idio", stop=st, tf="1d", cap=5, cooldown=72 * H1, hold=5, with_ann=True,
                ak="withann", counted=False, idkeys=("setup", "tier", "arm", "ak", "stop"))
    for filt, ent in (("none", "market"), ("F2", "market"), ("F1", "post")):
        for tf, stops in (("1h", ("S2", "S3")), ("4h", ("S1", "S2", "S3"))):
            for tier in ("LA", "SA100"):
                for st in stops:
                    add(setup="B03", tf=tf, tier=tier, arm=filt if ent == "market" else "F1post", filter=filt, entry=ent,
                        stop=st, cap=3, cooldown=24 * H1, hold=24 if tf == "1h" else 12, counted=False,
                        idkeys=("setup", "tf", "tier", "arm", "stop"))
    for tf, stops in (("1h", ("S2", "S3")), ("4h", ("S1", "S2", "S3"))):
        for st in stops:
            add(setup="B03", tf=tf, tier="BE", arm="F1", filter="F1", stop=st, cap=3, cooldown=24 * H1,
                hold=24 if tf == "1h" else 12, counted=False, idkeys=("setup", "tf", "tier", "arm", "stop"))
    for L_ in (56, 70):
        for sk_ in (0, 7):
            for arm in ("LS", "LONG"):
                add(setup="B04", L=L_, skip=sk_, arm=arm, stop="S2", tf="4h", tier="MV", N=5, w=0.25, Lk=f"L{L_}",
                    sk=f"s{sk_}", jt="JT", counted=False, idkeys=("setup", "jt", "Lk", "sk", "arm", "stop"))
    for arm in ("A0", "A1", "A2"):
        for st in ("S1", "S2", "S3"):
            add(setup="B05", tier="LA", arm=arm, stop=st, tf="4h", cap=2, side=-1, counted=False,
                idkeys=("setup", "tier", "arm", "stop"))
    add(setup="R2S", tier="TOP20", arm="subs", stop="N", tf="1d", cap=10**9, cooldown=0, hold=365, counted=False,
        idkeys=("setup", "tier", "arm", "stop"))
    for var in ("volF", "dv1", "top30", "with_ann"):
        for form in ("A", "B"):
            for arm in ("LS", "LONG"):
                for st in ("S1", "S2", "S3"):
                    extra = {var: True} if var != "top30" else {}
                    add(setup="R1", form=form, arm=arm, stop=st, tf="4h", tier="TOP30" if var == "top30" else "SA", N=4,
                        var=var, counted=False, idkeys=("setup", "var", "form", "arm", "stop"), **extra)
    return C


def run_cell(W, cell, cost="base", log=None):
    """trades of one cell under one cost model (DataFrame)"""
    log = log if log is not None else []
    st = cell["setup"]
    if st in ("B01", "B01I"):
        rows = run_events(W, cell, cands_b01(W, cell, log), cost, log)
    elif st == "B03":
        rows = run_events(W, cell, cands_b03(W, cell), cost, log)
    elif st == "R2":
        rows = run_events(W, cell, cands_r2(W, cell), cost, log, hook=r2_hook(W, cell))
    elif st == "R2S":
        rows = []
        for L_ in R2_LS:
            for r in run_events(W, cell, cands_r2subs(W, cell, int(L_)), cost, log):
                r["w"] = 1.0 / len(R2_LS)
                rows.append(r)
    elif st == "B05":
        rows = run_b05(W, cell, cost, log)
    elif st in ("B04", "R1"):
        rows = run_book(W, cell, cost, log)
    else:
        raise ValueError(st)
    T = pd.DataFrame(rows)
    if len(T):
        if "w" not in T:
            T["w"] = 1.0
        T["w"] = T["w"].fillna(1.0)
        annotate(W, T)
    return T


def annotate(W, T):
    """eras and states of the signal date (§5), windows (§6.1), hash half (§6.4 check 7)"""
    st = [states_of(W, d) for d in T.state_day.values]
    T["era"] = [x[0] for x in st]
    T["trend"] = [x[1] for x in st]
    T["vol"] = [x[2] for x in st]
    T["dom"] = [x[3] for x in st]
    T["win"] = np.where(T.sig_day.values <= DESIGN[1], "design", "holdout")
    T["half"] = [hash_half(x) for x in T.ident.values]
    return T


def hash_half(ident):
    return int.from_bytes(hashlib.sha256(str(ident).encode("utf-8")).digest()[:8], "big") % 2


# ---------------------------------------------------------------- executability at 175 USDT (§7)
def executability(W, T, cell):
    """route per trade (perp / sized_up / spot / none) and the §7 book limits in entry-time order; per offset for B04"""
    if not len(T):
        return T
    f = T.D.values / T.E.values
    N0 = RISK_USDT / f
    route, notional, risk, absent = [], [], [], []
    for i, (sym, ident, side, E, ff, n0, te) in enumerate(zip(T.symbol, T.ident, T.side, T.E, f, N0, T.t_entry)):
        xi = W.xinfo.get(sym)
        mn = float(xi["mn"]) if xi and xi.get("mn") is not None else 5.0
        q = float(xi["q"]) if xi and xi.get("q") is not None else 0.0
        absent.append(xi is None)
        nmin = max(mn, q * E)
        base = ident_of(sym)
        if n0 >= nmin:
            route.append("perp"); notional.append(n0); risk.append(RISK_USDT)
        elif nmin * ff <= RISK_MAX:
            route.append("sized_up"); notional.append(nmin); risk.append(nmin * ff)
        elif side > 0 and (base, int(month_of_day([te // DAY])[0])) in W.spot and max(n0, 5.0) * ff <= RISK_MAX:
            route.append("spot"); notional.append(max(n0, 5.0)); risk.append(max(n0, 5.0) * ff)
        else:
            route.append("none"); notional.append(0.0); risk.append(0.0)
    T["route"] = route
    T["notional"] = notional
    T["risk_usdt"] = risk
    T["xinfo_absent"] = absent
    ex = np.array([r != "none" for r in route])
    paths = T.offset.values if "offset" in T and cell["setup"] == "B04" else np.zeros(len(T), np.int64)
    for pth in np.unique(paths):
        idx = np.flatnonzero(paths == pth)
        idx = idx[np.lexsort((T.order.values[idx], T.t_entry.values[idx]))]
        openl = []                                            # (exit_t, notional, risk)
        k = 0
        while k < len(idx):
            te = T.t_entry.values[idx[k]]
            grp = [i for i in idx[k:] if T.t_entry.values[i] == te]
            k += len(grp)
            openl = [o for o in openl if o[0] > te]           # exits at an open come before entries at it
            grp = [i for i in grp if ex[i]]
            if cell["setup"] == "R1":                         # 5% open-risk cap, smallest |F| dropped first
                tot = sum(o[2] for o in openl) + sum(risk[i] for i in grp)
                for i in sorted(grp, key=lambda i: (abs(T.F.values[i]), T.symbol.values[i])):
                    if tot <= R1_RISK_CAP + 1e-12:
                        break
                    ex[i] = False
                    tot -= risk[i]
                grp = [i for i in grp if ex[i]]
            for i in grp:
                if sum(o[1] for o in openl) + notional[i] > NOTIONAL_CAP + 1e-9:
                    ex[i] = False
                    continue
                if cell["setup"] == "R2" and len(openl) >= R2_MAX:
                    ex[i] = False
                    continue
                openl.append((T.t_exit.values[i], notional[i], risk[i]))
    T["executable"] = ex
    return T


# ---------------------------------------------------------------- metrics (§6.2)
def daily_close_panel(W):
    """every segment's daily closes, carried forward over missing days (J26), for the MTM marks"""
    def mk():
        n = len(W.segs)
        off = np.zeros(n + 1, np.int64)
        g0 = np.zeros(n, np.int64)
        nn = np.zeros(n, np.int64)
        parts = []
        p = 0
        for s in W.segs:
            b = s.bars["1d"]
            c = pd.Series(b.C).ffill().values
            parts.append(c)
            g0[s.i] = b.g0
            nn[s.i] = b.n
            p += b.n
            off[s.i + 1] = p
        return SimpleNamespace(C=np.concatenate(parts) if parts else np.zeros(0), off=off, g0=g0, n=nn)
    return wcache(W, ("dclose",), mk)


@njit(cache=True)
def _mtm_add(seg_i, side, E, fin, D, t_entry, eday, xday, Rnet, w, dC, d_off, d_g0, d_n, FT, FL, FS, ft_off, fc_off,
             lo, M):
    """§6.2: m_d = (V(24:00 of d) - V(24:00 of d-1)) / D per trade, summed into M (index day - lo)"""
    for i in range(len(seg_i)):
        s = seg_i[i]
        d = side[i]
        o = d_off[s]
        g0 = d_g0[s]
        n = d_n[s]
        ftau = FT[ft_off[s]:ft_off[s + 1]]
        fc = FL[fc_off[s]:fc_off[s + 1]] if d > 0 else FS[fc_off[s]:fc_off[s + 1]]
        f0 = fc[np.searchsorted(ftau, t_entry[i], side="right")]
        vprev = 0.0
        for day in range(eday[i], xday[i] + 1):
            if day < xday[i]:
                k = day - g0
                if k > n - 1:
                    k = n - 1
                if k < 0:
                    k = 0
                c = dC[o + k]
                f = fc[np.searchsorted(ftau, (day + 1) * 86400, side="right")] - f0
                v = d * (c - E[i]) - fin[i] * E[i] - f
            else:
                v = Rnet[i] * D[i]
            M[day - lo] += w[i] * (v - vprev) / D[i]
            vprev = v


def mtm_series(W, T, tf, lo):
    """M_d from day lo to the last exit day of the trades T (§6.2), base costs"""
    if not len(T):
        return np.zeros(0)
    pn = panel(W, tf)
    dc = daily_close_panel(W)
    seg_i = np.array([W.by_key[k].i for k in T.coin.values], np.int64)
    hi = int(T.exit_day.max())
    M = np.zeros(hi - lo + 1)
    _mtm_add(seg_i, T.side.values.astype(np.int64), T.E.values.astype(float), T.fin.values.astype(float),
             T.D.values.astype(float), T.t_entry.values.astype(np.int64), T.entry_day.values.astype(np.int64),
             T.exit_day.values.astype(np.int64), T.R.values.astype(float), T.w.values.astype(float), dc.C, dc.off, dc.g0,
             dc.n, pn.FT, pn.FL, pn.FS, pn.ft_off, pn.fc_off, int(lo), M)
    return M


def tstat(x):
    x = np.asarray(x, float)
    if len(x) < 2:
        return 0.0
    sd = x.std(ddof=1)
    return float(x.mean() / (sd / math.sqrt(len(x)))) if sd > 0 else 0.0


@njit(cache=True)
def _stat_boot(M, U1, U2, p, out):
    T = len(M)
    for b in range(U1.shape[0]):
        k = int(U1[b, 0] * T)
        s = M[k]
        for i in range(1, T):
            if U2[b, i] < p:
                k = int(U1[b, i] * T)
            else:
                k = k + 1
                if k >= T:
                    k = 0
            s += M[k]
        out[b] = s / T


def block_bootstrap(M, n=None, block=10, seed=SEED_BOOT):
    """§6.2 stationary bootstrap (Politis-Romano), mean block 10 days: 2.5% / 97.5% of mean(M), share of means <= 0"""
    M = np.asarray(M, float)
    n = n or BOOT_N
    if len(M) < 2:
        return dict(boot_lo=np.nan, boot_hi=np.nan, boot_p0=np.nan)
    rng = np.random.default_rng(seed)
    means = np.empty(n)
    done = 0
    while done < n:
        B = min(1000, n - done)
        U1 = rng.random((B, len(M)))
        U2 = rng.random((B, len(M)))
        _stat_boot(M, U1, U2, 1.0 / block, means[done:done + B])
        done += B
    return dict(boot_lo=float(np.percentile(means, 2.5)), boot_hi=float(np.percentile(means, 97.5)),
                boot_p0=float((means <= 0).mean()))


def base_metrics(t, lo, hi):
    """swing §8.2 metrics (w-weighted) for one cell and window"""
    out = dict(n=len(t), n_eff=0.0, win=np.nan, mean=np.nan, median=np.nan, pf=np.nan, sum=0.0, mdd=0.0, tuw=0,
               t_exit=0.0, t_trade=0.0, avg_hold=np.nan, top5=np.nan, big=0.0, sum_ex5=0.0)
    for k in ("stop", "trail", "target", "tp", "time", "signal", "fstop", "forced", "rebal", "carry"):
        out["ex_" + k] = 0.0
    if not len(t):
        return out
    t = t.sort_values(["t_exit", "sig_day", "coin"], kind="stable")
    w = t.w.values.astype(float)
    R = t.R.values.astype(float)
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
    dd = np.zeros(end - lo + 1)
    np.add.at(dd, (t.exit_day.values - lo).astype(np.int64), wr)
    out["t_exit"] = tstat(dd)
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
    srt = np.sort(wr)[::-1]
    if out["sum"] > 0:
        out["top5"] = float(srt[:5].sum() / out["sum"])
    out["sum_ex5"] = float(wr.sum() - srt[:5].sum())
    out["big"] = float(w[R >= BIG].sum())
    for k, v in t.groupby("exit_type").w.sum().items():
        out["ex_" + k] = float(v)
    return out


def wmean(t):
    return float((t.w * t.R).sum() / t.w.sum()) if len(t) and t.w.sum() > 0 else float("nan")


def window_trades(T, wname):
    lo, hi = WINDOWS[wname]
    return T[(T.sig_day >= lo) & (T.sig_day <= hi)] if len(T) else T


def cell_window_metrics(W, cell, T, wname, boot=True):
    lo, hi = WINDOWS[wname]
    t = window_trades(T, wname)
    m = base_metrics(t, lo, hi)
    M = mtm_series(W, t, cell["tf"], lo)
    m["mtm_t"] = tstat(M) if len(t) else np.nan
    m["mtm_days"] = len(M)
    m["mtm_mean"] = float(M.mean()) if len(M) else np.nan
    sm = M.sum()
    m["top5_dates"] = float(np.sort(M)[::-1][:5].sum() / sm) if len(M) and sm > 0 else np.nan
    if boot:
        m.update(block_bootstrap(M))
    else:
        m.update(boot_lo=np.nan, boot_hi=np.nan, boot_p0=np.nan)
    m["beta_btc"] = np.nan
    if cell["setup"] in ("B04", "R1") and len(M) > 2:
        bt = btc_daily(W)
        days = lo + np.arange(len(M))
        b = btc_on_days(W, days, "r")
        ok = np.isfinite(b)
        if ok.sum() > 2 and np.var(b[ok]) > 0:
            m["beta_btc"] = float(np.cov(M[ok], b[ok], ddof=1)[0, 1] / np.var(b[ok], ddof=1))
    if len(t):
        m["exec_share"] = float(t.executable.mean()) if "executable" in t else np.nan
        eras = sorted(set(t.era[t.R >= BIG]) & set(ERAS))
        m["big_eras"] = ",".join(eras)
        m["fund_R_mean"] = wmean(t.assign(R=t.fund_R))
        m["n_default"] = int(t.n_default.sum())
    else:
        m.update(exec_share=np.nan, big_eras="", fund_R_mean=np.nan, n_default=0)
    return m, M


# ---------------------------------------------------------------- random control, event setups (§6.3)
@njit(cache=True, parallel=True)
def _ctrl_event(DR, tr_seg, tr_side, tr_slip, tr_H, skind, sk, sp, scap, refk, tgtk, use_cex, use_rat,
                PO, PH, PL, PC, PA, CEX, RAT, seg_off, seg_g0, seg_last, blen, MUP, FT, FL, FS, ft_off, fc_off,
                fee, fmk, fstop, R_out, XD_out):
    empty_f = np.zeros(0)
    empty_b = np.zeros(0, np.bool_)
    for j in prange(DR.shape[0]):
        for i in range(DR.shape[1]):
            r = DR[j, i]
            R_out[j, i] = np.nan
            XD_out[j, i] = -1
            if r < 0:
                continue
            sg = tr_seg[i]
            o = seg_off[sg]
            n = seg_off[sg + 1] - o
            d = tr_side[i]
            sx = tr_slip[i]
            E = PO[o + r] * (1.0 + d * sx)
            atr = PA[o + r - 1]
            ref = np.nan
            if refk == 1:
                ref = PL[o + r - 1]
            elif refk == 2:
                ref = -1e300
                for q in range(max(0, r - 18), r):
                    if np.isfinite(PH[o + q]) and PH[o + q] > ref:
                        ref = PH[o + q]
            S0 = _stop_level(skind, sk, sp, scap, d, E, atr, ref)
            D = d * (E - S0)
            if not D > 0:
                continue
            tgt = np.nan
            tk = 0
            if tgtk == 1:
                c2 = PC[o + r - 2]
                if c2 > E * 1.0005:
                    tgt = c2
                    tk = 1
            elif tgtk == 2:
                tp = E - 3.0 * D
                if tp > 0:
                    tgt = tp
                    tk = 2
            t_e = (seg_g0[sg] + r) * blen
            fc = FL[fc_off[sg]:fc_off[sg + 1]] if d > 0 else FS[fc_off[sg]:fc_off[sg + 1]]
            cx = CEX[o:o + n] if use_cex else empty_b
            rt = RAT[o:o + n] if use_rat else empty_f
            res = sim_path(PO[o:o + n], PH[o:o + n], PL[o:o + n], PC[o:o + n], seg_g0[sg], blen, seg_last[sg], r, d, E,
                           sx, fee, S0, rt, cx, r + tr_H[i], tgt, tk, MUP[sg], fmk, FT[ft_off[sg]:ft_off[sg + 1]], fc,
                           t_e, D, fstop, 1.0, 1.0, -1)
            if res[0] == 0:
                continue
            R_out[j, i] = (d * (res[2] - E) - fee * E - res[4] * res[2] - res[5]) / D
            XD_out[j, i] = res[3] // 86400


def ctrl_eligible(W, cell, s):
    """J13: bar r-1 meets the cell's non-trigger eligibility; returns a mask over the segment's bars of the cell's
    timeframe, indexed by r (True = r may be drawn: r live, r-1 eligible, r's date in the main window)"""
    st, tf = cell["setup"], cell["tf"]
    b = s.bars[tf]
    n = b.n
    el = np.zeros(n, bool)
    if st in ("B01", "B01I"):
        o = daily_core(W, s)
        tm = tier_mask(W, s, o.month, cell["tier"])
        prev = o.lw33 & np.isfinite(o.atr) & (o.age >= 60) & tm & o.live
        if st == "B01I":
            q = idio_core(W, s)
            prev &= q.lw
            ann = np.array([ann_in(W, s.ident, (d + 1) * DAY - 72 * H1, (d + 1) * DAY) for d in o.days])
            prev &= ann == bool(cell.get("with_ann", False))
        el[1:] = prev[:-1]
        days = o.days
    elif st == "B03":
        K = 720 if tf == "1h" else 180
        o = tf_core(W, s, tf, K)
        tm = tier_mask(W, s, o.month, cell["tier"])
        prev = o.win & np.isfinite(o.atr) & (o.age >= 30) & tm
        el[2:] = prev[1:-1]
        days = o.days
    elif st == "B05":
        o = b05_setup(W, s, "A0")
        tm = tier_mask(W, s, o.month, cell["tier"])
        rt, rr = real_funding_view(s)
        has, latest, iv = fund_latest_iv(rt, rr, o.ct)
        c45 = has & (latest >= 0) & np.isfinite(iv) & ~((iv == 1) & (np.abs(latest) >= 0.001))
        age = o.days - s.listing
        prev = tm & (age >= 30) & np.isfinite(o.atr) & b.live & c45
        el[1:] = prev[:-1]
        days = o.days
    elif st == "R2":
        o = r2_core(W, s)
        mem = tier_mask(W, s, o.month, "TOP20")
        prev = mem & np.isfinite(o.atr) & b.live
        el[1:] = prev[:-1]
        days = o.days
    else:
        raise ValueError(st)
    el &= b.live & (days >= MAIN[0]) & (days <= MAIN[1])
    return el


def event_control(W, cell, T, n_sets=None, seeds=None):
    """§6.3 event setups: per actual trade, a uniform draw among the eligible bars within +-60 days of its entry, not
    within 5 days of any actual entry of the cell on the coin; then the cell's own exits (one kernel, sim_path)"""
    tf = cell["tf"]
    pn = panel(W, tf)
    seeds = list(seeds) if seeds is not None else list(range(1, (n_sets or N_SETS) + 1))
    T = T.sort_values(["t_entry", "coin"], kind="stable").reset_index(drop=True)
    n = len(T)
    blen = BLEN[tf]
    flat, off, cnt = [], np.zeros(n, np.int64), np.zeros(n, np.int64)
    p = 0
    elig_cache = {}
    ent_by_coin = {k: np.sort(g.t_entry.values) for k, g in T.groupby("coin")}
    for i, (coin, te) in enumerate(zip(T.coin.values, T.t_entry.values)):
        s = W.by_key[coin]
        if coin not in elig_cache:
            elig_cache[coin] = ctrl_eligible(W, cell, s)
        el = elig_cache[coin]
        b = s.bars[tf]
        lo = max(0, b.idx_at(te - 60 * DAY))
        hi = min(b.n - 1, b.idx_at(te + 60 * DAY))
        cand = np.arange(lo, hi + 1)
        cand = cand[el[lo:hi + 1]]
        tr = b.t_open(cand)
        ae = ent_by_coin[coin]
        k = np.searchsorted(ae, tr)
        near = np.zeros(len(cand), bool)
        for kk in (k - 1, k):
            ok = (kk >= 0) & (kk < len(ae))
            near[ok] |= np.abs(tr[ok] - ae[kk[ok]]) <= 5 * DAY
        cand = cand[~near]
        off[i], cnt[i] = p, len(cand)
        flat.append(cand)
        p += len(cand)
    flat = np.concatenate(flat) if flat else np.zeros(0, np.int64)
    DR = np.full((len(seeds), n), -1, np.int64)
    for j, sd in enumerate(seeds):
        rng = np.random.default_rng(sd)
        k = rng.integers(0, np.maximum(cnt, 1))
        DR[j] = np.where(cnt > 0, flat[np.minimum(off + k, max(len(flat) - 1, 0))] if len(flat) else -1, -1)
    st = cell["setup"]
    kind, k_, p_, cap = STOP_SPECS[st][cell["stop"]]
    refk = 1 if (st == "B03" and kind == 2) else (2 if (st == "B05" and kind == 2) else 0)
    tgtk = 1 if st == "B03" else (2 if st == "B05" else 0)
    if st in ("B01", "B01I"):
        H = np.full(n, 5, np.int64)
    elif st == "B03":
        H = np.full(n, 24 if tf == "1h" else 12, np.int64)
    elif st == "B05":
        H = np.full(n, 30, np.int64)
    else:
        H = np.maximum(T.x.values - T.e.values, 1).astype(np.int64)
    use_cex = st in ("B01", "B01I")
    use_rat = st == "R2"
    aux = ctrl_aux(W, tf)
    tr_seg = np.array([W.by_key[c].i for c in T.coin.values], np.int64)
    mup = np.array([W.xinfo.get(s.sym, {}).get("mup", 1.05) for s in W.segs], float)
    R = np.empty(DR.shape)
    XD = np.empty(DR.shape, np.int64)
    _ctrl_event(DR, tr_seg, T.side.values.astype(np.int64), T.slip.values.astype(float), H, kind, k_, p_, cap, refk, tgtk,
                use_cex, use_rat, pn.O, pn.H, pn.L, pn.C, pn.ATR, aux.CEX, aux.RAT, pn.off, pn.g0, pn.last, blen, mup,
                pn.FT, pn.FL, pn.FS, pn.ft_off, pn.fc_off, FEE_T, FEE_M, FSTOP, R, XD)
    return T, R, XD, int((cnt == 0).sum())


def ctrl_aux(W, tf):
    """concatenated close-exit (B01 SMA5) and ratchet (R2 M20) arrays aligned with panel(W, tf)"""
    def mk():
        pn = panel(W, tf)
        CEX = np.zeros(len(pn.O), np.bool_)
        RAT = np.full(len(pn.O), np.nan)
        if tf == "1d":
            for s in W.segs:
                b = s.bars.get("1d")
                if b is None:
                    continue
                o = pn.off[s.i]
                CEX[o:o + b.n] = np.nan_to_num(b.C > b.get("sma5"), nan=0).astype(bool)
                RAT[o:o + b.n] = b.get("m20")
        return SimpleNamespace(CEX=CEX, RAT=RAT)
    return wcache(W, ("ctrlaux", tf), mk)


def control_stats(Rm, actual_mean, actual_big, w=None):
    """p_mean, p_tail, tail capture over the sets (rows of Rm; NaN = no valid draw). J44: a set's big-win count is
    scaled to the actual trade count (weights) when some trades have no valid draw in it, so missing draws cannot
    lower the control's count and bias p_tail toward passing; ctrl_nan_share = the mean share of missing draws"""
    ok = np.isfinite(Rm)
    if w is None:
        w = np.ones(Rm.shape[1])
    w = np.asarray(w, float)
    W_ = ok * w[None, :]
    wd = W_.sum(1)
    wt = float(w.sum())
    M = np.where(wd > 0, np.nansum(np.where(ok, Rm, 0.0) * w[None, :], 1) / np.maximum(wd, 1e-300), np.nan)
    B = ((np.where(ok, Rm, -np.inf) >= BIG) * w[None, :]).sum(1)
    Bs = np.where(wd > 0, B * wt / np.maximum(wd, 1e-300), np.nan)
    mb = float(np.nanmean(Bs)) if np.isfinite(Bs).any() else np.nan
    return dict(p_mean=float((1 + np.sum(M >= actual_mean - 1e-12)) / (len(M) + 1)),
                p_tail=float((1 + np.sum(Bs >= actual_big - 1e-12)) / (len(Bs) + 1)),
                tail_ratio=float(actual_big / mb) if mb > 0 else (np.inf if actual_big > 0 else np.nan),
                ctrl_mean=float(np.nanmean(M)) if np.isfinite(M).any() else np.nan, ctrl_big=mb,
                ctrl_nan_share=float(1.0 - wd.mean() / wt) if wt > 0 and len(wd) else np.nan)


def cost_free_R(T):
    """report-only (books, F7 audit): R before fees, slippage and funding, i.e. fills at the raw open, stop level or
    close; a carried leg (fin = 0 / exit 'carry') is already at the raw open"""
    d = T.side.values.astype(float)
    sx = T.slip.values.astype(float)
    E, X, D = T.E.values.astype(float), T.X.values.astype(float), T.D.values.astype(float)
    Em = np.where(T.fin.values > 0, E / (1.0 + d * sx), E)
    et = T.exit_type.values.astype(str)
    Xm = np.where(et == "carry", X, np.where(np.isin(et, ["stop", "trail", "forced"]), X / (1.0 - 2.0 * d * sx),
                                             X / (1.0 - d * sx)))
    return d * (Xm - Em) / D


def control_for_cell(W, cell, T):
    """(stats dict, payload for the equity bands) of the main window"""
    tm = window_trades(T, "main")
    if not len(tm):
        return dict(p_mean=np.nan, p_tail=np.nan, tail_ratio=np.nan, ctrl_mean=np.nan, ctrl_big=np.nan, ctrl_nodraw=0,
                    ctrl_nan_share=np.nan), None
    am = wmean(tm)
    ab = float(tm.w[tm.R >= BIG].sum())
    if cell["setup"] in ("B04", "R1"):
        ext = {}
        on, mean, big, SEL = book_control(W, cell, extra=ext)
        gm = float(np.average(cost_free_R(tm), weights=tm.w.values))
        st = dict(p_mean=float((1 + np.sum(mean >= am - 1e-12)) / (len(mean) + 1)),
                  p_tail=float((1 + np.sum(big >= ab - 1e-12)) / (len(big) + 1)),
                  tail_ratio=float(ab / big.mean()) if big.mean() > 0 else (np.inf if ab > 0 else np.nan),
                  ctrl_mean=float(np.nanmean(mean)), ctrl_big=float(big.mean()), ctrl_nodraw=0, ctrl_nan_share=0.0,
                  carry_share=float(np.average(tm.carry_in.values, weights=tm.w.values)),
                  ctrl_carry_share=float(np.nanmean(ext["carry_share"])), costfree_mean=gm,
                  ctrl_costfree_mean=float(np.nanmean(ext["gross_mean"])),
                  p_mean_costfree=float((1 + np.sum(ext["gross_mean"] >= gm - 1e-12)) / (len(mean) + 1)))
        return st, ("book", SEL)
    Ts, R, XD, nod = event_control(W, cell, tm)
    st = control_stats(R, am, ab, Ts.w.values.astype(float))
    st["ctrl_nodraw"] = nod
    return st, ("event", Ts, R, XD)


# ---------------------------------------------------------------- PASS / WATCH (§6.4, §6.5, §5 I13 cap)
def regime_cap(tm):
    det, works = {}, {"trend": 0, "tv": 0}
    if len(tm):
        tv = tm.trend.astype(str).values + "-" + tm.vol.astype(str).values
        for key, col, states in (("trend", tm.trend.astype(str).values, TREND_STATES), ("tv", tv, TV_STATES)):
            for s_ in states:
                m = col == s_
                x = tm[m]
                ne = float(x.w.sum())
                mu = wmean(x) if len(x) else float("nan")
                ok = ne >= CAP_MIN_N and mu > 0
                works[key] += int(ok)
                det[s_] = f"{ne:.1f}/{mu:+.3f}{'*' if ok else ''}"
    return works["trend"] >= 2 and works["tv"] >= 2, dict(cap_trend_works=works["trend"], cap_tv_works=works["tv"],
                                                          cap_states=";".join(f"{k}:{v}" for k, v in det.items()))


def judge(cell, res, T, extra_runs):
    """§6.4 PASS (checks 1-11 as they apply) + I13 cap, §6.5 WATCH; res[w] = (metrics, trades) of each window"""
    des, hol, main = res["design"][0], res["holdout"][0], res["main"][0]
    tm = res["main"][1]
    st = cell["setup"]
    ex = {}
    c = {}
    c["P1"] = bool(des["n_eff"] >= 40 and des["mean"] > 0 and des["pf"] >= 1.2 and des["mtm_t"] >= T_BAR)
    c["P2"] = bool(hol["n_eff"] >= 15 and hol["mean"] > 0)
    c["P3"] = bool(main.get("p_mean", np.nan) <= 0.05)
    c["P4"] = bool(main["sum_ex5"] > 0)
    sm = []
    for nm in ("stress", "eslip"):
        t = extra_runs.get(nm)
        if t is None:
            continue
        tt = window_trades(t, "design")
        mu = wmean(tt) if len(tt) else np.nan
        ex[f"{nm}_design_mean"] = mu
        sm.append(mu > 0)
    c["P5"] = bool(sm and all(sm))
    if len(tm):
        by = tm.assign(wr=tm.w * tm.R).groupby("ident").wr.sum()
        top = by.idxmax()
        rest = tm[tm.ident != top]
        loo = wmean(rest) if len(rest) else np.nan
        ex.update(loo_coin=top, loo_mean=loo)
        c["P6"] = bool(loo > 0)
        halves = []
        for h in (0, 1):
            x = tm[tm.half == h]
            ne = float(x.w.sum())
            mu = wmean(x) if len(x) else np.nan
            ex[f"half{h}_n"], ex[f"half{h}_mean"] = ne, mu
            halves.append(True if ne < 15 else bool(mu > 0))
            ex[f"half{h}_waived"] = ne < 15
        c["P7"] = all(halves)
    else:
        ex.update(loo_coin="", loo_mean=np.nan)
        c["P6"] = c["P7"] = False
    if st == "B04" and len(tm):
        shares = [float(tm[tm.offset == k].executable.mean()) if (tm.offset == k).any() else 0.0 for k in range(4)]
        ex["exec_by_offset"] = ";".join(f"{x:.3f}" for x in shares)
        c["P8"] = all(x >= 0.80 for x in shares)
    else:
        c["P8"] = bool(len(tm) and tm.executable.mean() >= 0.80)
    if st in ("B01", "B01I", "B05", "R1"):
        u = res["unseen"][0]
        c["P9"] = bool(u["n_eff"] >= 20 and u["mean"] > 0)
    if st == "B03":
        out = tm[~tm.ident.isin(TWELVE)] if len(tm) else tm
        ex["outside12_n"], ex["outside12_mean"] = float(out.w.sum()) if len(out) else 0.0, wmean(out) if len(out) else np.nan
        c["P10"] = bool(len(out) and out.w.sum() >= 15 and wmean(out) > 0)
    if st == "B04":
        mus = [wmean(tm[tm.offset == k]) if len(tm) and (tm.offset == k).any() else np.nan for k in range(4)]
        ex["mean_by_offset"] = ";".join(f"{x:+.4f}" for x in mus)
        c["P11"] = bool(all(np.isfinite(x) and x > 0 for x in mus))
    cap_ok, capd = regime_cap(tm)
    ex.update(capd, cap_ok=cap_ok)
    w = {}
    w["Wa"] = bool(des["mean"] > 0 and des["mtm_t"] >= 2.0)
    w["Wb"] = bool(hol["mean"] > 0)
    te = res["eraE"][0]
    ex["eraE_n"], ex["eraE_mean"] = te["n_eff"], te["mean"]
    w["Wc"] = bool(te["mean"] > 0 and te["n_eff"] >= 10)
    beras = set(tm.era[tm.R >= BIG]) & set(ERAS) if len(tm) else set()
    ex["big_main_eras"] = len(beras)
    w["Wd"] = len(beras) >= 3
    w["We"] = bool(main.get("p_tail", np.nan) <= 0.10)
    failed = ",".join(k for k, v in c.items() if not v)
    if all(c.values()) and cap_ok:
        return "PASS", "", ex
    if all(c.values()):
        failed = "I13"
    if all(w.values()):
        return "WATCH", failed, ex
    return "FAIL", failed + "|" + ",".join(k for k, v in w.items() if not v), ex


# ---------------------------------------------------------------- real inputs (frozen files of §10.3)
def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


_CODE_SHA = {}


def code_sha256():
    p = os.path.abspath(__file__)
    k = (p, os.path.getmtime(p))
    if k not in _CODE_SHA:
        _CODE_SHA[k] = sha256_file(p)
    return _CODE_SHA[k]


def read_xinfo(path=XINFO):
    js = json.load(open(path, encoding="utf-8"))
    out = {}
    for s in js["symbols"]:
        f = {x["filterType"]: x for x in s.get("filters", [])}
        out[s["symbol"]] = dict(underlying=s.get("underlyingType", "COIN"), onboard_ms=int(s.get("onboardDate") or 0),
                                mn=float(f.get("MIN_NOTIONAL", {}).get("notional", 5)),
                                q=float(f.get("LOT_SIZE", {}).get("minQty", 0)),
                                mup=float(f.get("PERCENT_PRICE", {}).get("multiplierUp", 1.05)),
                                mdown=float(f.get("PERCENT_PRICE", {}).get("multiplierDown", 0.95)),
                                status=s.get("status", ""))
    return out


def npz_days(z):
    """daily.npz 'days' as day numbers, whatever the stored unit (datetime64 of any unit, or int64 nanoseconds)"""
    d = np.asarray(z["days"])
    if d.dtype.kind == "M":
        return d.astype("datetime64[D]").astype(np.int64)
    return (d.astype(np.int64) // (DAY * 10**9)).astype(np.int64)


def tier_data_coverage(W, log=None, data=None):
    """J48 / F8: per month, ranked coins of the 4h tiers (alt_rank 1-148) with a live daily bar in that month whose 4h
    file has no bar in it, and of the B03 tiers (alt_rank 1-98) without 1h bars or 1h premium in it. Reads open times
    only (a coverage count, allowed at freeze by §0.3)."""
    data = DATA if data is None else data
    R = W.ranks[(W.ranks.alt_rank >= 1) & (W.ranks.alt_rank <= 148)]
    months_of = {}

    def mset(kind, sym):
        k = (kind, sym)
        if k not in months_of:
            p = os.path.join(data, kind, f"{sym}.parquet")
            if os.path.exists(p):
                t = pd.read_parquet(p, columns=["open_time"]).open_time.values // 1000
                months_of[k] = set(np.unique(month_of_day(t // DAY)).tolist())
            else:
                months_of[k] = set()
        return months_of[k]
    gaps = {"4h": [], "1h": [], "premium": []}
    for r in R.itertuples(index=False):
        sg = W.by_key.get(f"{r.symbol}#{int(r.segment)}")
        if sg is None:
            continue
        b = sg.bars["1d"]
        mi = int(np.datetime64(r.month, "M").astype(np.int64))
        lo, hi = month_first_day(mi) - b.g0, month_first_day(mi + 1) - 1 - b.g0
        if hi < 0 or lo > b.n - 1 or not b.live[max(lo, 0):min(hi, b.n - 1) + 1].any():
            continue                                          # no live daily bar of this coin in the month
        sym = r.symbol
        if mi not in mset("klines_4h", sym):
            gaps["4h"].append(f"{r.month} {sym}")
        if r.alt_rank <= 98:
            if mi not in mset("klines_1h", sym):
                gaps["1h"].append(f"{r.month} {sym}")
            if mi not in mset("premium_1h", sym):
                gaps["premium"].append(f"{r.month} {sym}")
    out = {k: f"{len(v)} coin-months" + (f": {v[:40]}" if v else "") for k, v in gaps.items()}
    if log is not None:
        log.append("tier data coverage (J48): " + "; ".join(f"{k} missing {v}" for k, v in out.items()))
    return out


def read_daily(warmup=True):
    """daily.npz (+ archive 1d warm-up bars before each symbol's first daily.npz day, J22)"""
    z = np.load(NPZ, allow_pickle=False)
    days = npz_days(z)
    syms = [str(x) for x in z["syms"]]
    out = {}
    for j, sym in enumerate(syms):
        c = z["C"][:, j]
        ok = np.isfinite(c)
        if not ok.any():
            continue
        d = dict(day=days[ok], O=z["O"][ok, j], H=z["H"][ok, j], L=z["L"][ok, j], C=c[ok], QV=z["QV"][ok, j])
        p = os.path.join(DATA, "klines_1d", f"{sym}.parquet")
        if warmup and os.path.exists(p):
            k = pd.read_parquet(p, columns=["open_time", "open", "high", "low", "close", "quote_volume"])
            kd = (k.open_time.values // 1000 // DAY).astype(np.int64)
            m = kd < d["day"][0]
            if m.any():
                d = dict(day=np.r_[kd[m], d["day"]], O=np.r_[k.open.values[m], d["O"]], H=np.r_[k.high.values[m], d["H"]],
                         L=np.r_[k.low.values[m], d["L"]], C=np.r_[k.close.values[m], d["C"]],
                         QV=np.r_[k.quote_volume.values[m], d["QV"]])
        out[sym] = d
    return out


def read_bars(tf, syms):
    out = {}
    dirn = os.path.join(DATA, "klines_" + tf)
    for sym in syms:
        p = os.path.join(dirn, f"{sym}.parquet")
        if not os.path.exists(p):
            continue
        k = pd.read_parquet(p, columns=["open_time", "open", "high", "low", "close", "volume", "quote_volume",
                                        "taker_buy_volume", "taker_buy_quote_volume"])
        out[(sym, tf)] = dict(t=(k.open_time.values // 1000).astype(np.int64), O=k.open.values, H=k.high.values,
                              L=k.low.values, C=k.close.values, V=k.volume.values, QV=k.quote_volume.values,
                              TBV=k.taker_buy_volume.values, TBQ=k.taker_buy_quote_volume.values)
    return out


def read_premium(syms):
    out = {}
    for sym in syms:
        p = os.path.join(DATA, "premium_1h", f"{sym}.parquet")
        if os.path.exists(p):
            k = pd.read_parquet(p, columns=["open_time", "close"])
            out[sym] = dict(t=(k.open_time.values // 1000).astype(np.int64), P=k.close.values)
    return out


def utc_seconds(x, fmt="mixed"):
    """epoch seconds of UTC timestamp strings, independent of the datetime64 unit pandas picks (pandas 3 parses strings
    to datetime64[us]; .astype('int64') is then microseconds, which once put every announcement in January 1970)"""
    t = pd.to_datetime(pd.Series(x), utc=True, format=fmt)
    return ((t - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(seconds=1)).astype(np.int64).values


def read_events(path=EVENTS):
    """§3.2 / J17: one row per (announcement, symbol); ann_s = the release time in epoch seconds at full precision
    (ann_ms // 1000; ann_utc is that time floored to the minute and is used only as a cross-check)"""
    e = pd.read_csv(path, keep_default_na=False)
    floor_s = utc_seconds(e.ann_utc, "%Y-%m-%d %H:%M")
    if "ann_ms" in e and len(e) and (e.ann_ms.astype(str) != "").all():
        ann_s = e.ann_ms.astype(np.int64).values // 1000
        d = ann_s - floor_s
        if len(d) and not ((d >= 0) & (d < 60)).all():
            bad = np.flatnonzero(~((d >= 0) & (d < 60)))[:3]
            raise SystemExit(f"events: ann_ms and ann_utc disagree by more than the minute floor in "
                             f"{int((~((d >= 0) & (d < 60))).sum())} rows (e.g. rows {bad.tolist()}); refused")
    else:
        ann_s = floor_s
    return pd.DataFrame(dict(sym=e.sym.astype(str), ann_s=ann_s.astype(np.int64), type=e.type, code=e.code.astype(str)))


def check_events_range(ev, lo=None, hi=None, log=None):
    """the frozen catalogue must lie in 2022-04-04 .. data end + 1 day (a unit error shows as 1970 or far-future dates)"""
    lo = dnum("2022-04-04") * DAY if lo is None else lo
    hi = (DATA_END + 2) * DAY if hi is None else hi
    if not len(ev):
        raise SystemExit("events: empty catalogue; refused")
    a0, a1 = int(ev.ann_s.min()), int(ev.ann_s.max())
    if a0 < lo or a1 >= hi:
        raise SystemExit(f"events: ann times {pd.Timestamp(a0, unit='s')} .. {pd.Timestamp(a1, unit='s')} outside "
                         f"{pd.Timestamp(lo, unit='s')} .. {pd.Timestamp(hi, unit='s')} (unit error?); refused")
    if log is not None:
        log.append(f"events.csv: {len(ev)} rows, ann times {pd.Timestamp(a0, unit='s')} .. {pd.Timestamp(a1, unit='s')} UTC "
                   f"(catalogue end used by the ann_end flag, J45)")
    return a0, a1


def read_frozen_world(cut=None, need_1h=True, log=None):
    """the world of `run` / `causality` from the frozen files (ranks.csv as frozen)"""
    log = log if log is not None else []
    R = pd.read_csv(os.path.join(FROZEN, "ranks.csv"), keep_default_na=False)
    daily = read_daily()
    lst = pd.read_csv(os.path.join(DATA, "listing.csv"), keep_default_na=False)
    listing = {r.symbol: dnum(r.first_bar_day) for r in lst.itertuples() if r.first_bar_day}
    xinfo = read_xinfo()
    syms4 = sorted(set(R.symbol) | {"BTCUSDT", "ETHUSDT"})
    intr = read_bars("4h", syms4)
    syms1 = sorted(set(R.symbol[(R.alt_rank >= 1) & (R.alt_rank <= 98)]) | {"BTCUSDT", "ETHUSDT"}) if need_1h else []
    intr.update(read_bars("1h", syms1))
    prem = read_premium(syms1)
    funding = {}
    for p in glob.glob(os.path.join(FROZEN, "funding", "*.csv")):
        f = pd.read_csv(p)
        funding[os.path.basename(p)[:-4]] = dict(ts=f.ts.values.astype(np.int64), rate=f.rate.values.astype(float))
    events = read_events()
    check_events_range(events, log=log)
    seen = pd.read_csv(os.path.join(FROZEN, "ann_seen.csv"), keep_default_na=False)
    ann_seen = {str(c): int(v) for c, v in zip(seen.code, utc_seconds(seen.ann_seen_utc))} if len(seen) else {}
    unl = pd.read_csv(UNLOCKS, keep_default_na=False)
    states = read_states(os.path.join(FROZEN, "states.csv"))
    sp = pd.read_csv(os.path.join(FROZEN, "spot_pairs.csv"), keep_default_na=False)
    spot = {(str(b), int(np.datetime64(m, "M").astype(np.int64))) for b, m in zip(sp.base, sp.month)}
    W = build_world(daily, intraday=intr, premium=prem, funding=funding, listing=listing, xinfo=xinfo, events=events,
                    ann_seen=ann_seen, states=states, spot=spot, metrics={}, ranks=R, unlocks=unl, log=log)
    return W


def read_states(path):
    s = pd.read_csv(path, keep_default_na=False)
    return pd.DataFrame(dict(day=[dnum(x) for x in s.date], era=s.era.values, trend=s.trend.values, vol=s.vol.values,
                             dom=s.dom.values))


# ---------------------------------------------------------------- causality truncation (I11 style: full series first)
def truncate_world(W, cut):
    """the world as known at the end of day `cut`: every series cut after its full-data segmenting, ranks recomputed"""
    import copy
    W2 = World()
    W2.__dict__.update({k: v for k, v in W.__dict__.items() if k not in ("cache", "segs")})
    W2.data_end = int(cut)
    segs = []
    tend = (cut + 1) * DAY
    for s in W.segs:
        if s.first > cut:
            continue
        s2 = copy.copy(s)
        s2.bars = {}
        for tf, b in s.bars.items():
            keep = int(np.clip(tend // b.blen - b.g0, 0, b.n))
            if keep <= 0:
                continue
            b2 = b.sliced(keep)
            if b2.last >= 0:
                s2.bars[tf] = b2
        if "1d" not in s2.bars:
            continue
        s2.last = s2.bars["1d"].g0 + s2.bars["1d"].last
        if s.last > cut:
            s2.end_reason = "data_end"
        m = s.fund_t <= tend
        funding_tables(s2, s.fund_t[m], s.fund_r[m])
        segs.append(s2)
    for i, s in enumerate(segs):
        s.i = i
    W2.segs = segs
    W2.by_key = {s.key: s for s in segs}
    W2.by_sym = {}
    for s in segs:
        W2.by_sym.setdefault(s.sym, []).append(s)
    W2.btc = next((s for s in segs if s.ident == "BTC" and not s.excluded), None)
    W2.ann = {k: v[v <= tend] for k, v in W.ann.items()}
    W2.ann_end = None if W.ann_end is None else min(W.ann_end, tend)       # J45 flag: the catalogue as known at the cut
    W2.metrics = {k: v[v.ct_ms <= tend * 1000] for k, v in W.metrics.items()}
    m0 = W.m_lo
    R = compute_ranks(W2, (m0, int(month_of_day(cut))))
    set_ranks(W2, R)
    return W2


# ---------------------------------------------------------------- stage 2 (§10.2): B05-A2 metrics files, inside `run`
def stage2_days(W):
    """the frozen rule: every 4h bar where B05 setup conditions (1)-(6) hold for a coin in tier SA or LA -> the coin's
    daily metrics files for every UTC day overlapping [close_t - 74 h, close_t]"""
    need = set()
    for s in W.segs:
        if s.excluded or "4h" not in s.bars or "1d" not in s.bars:
            continue
        o = b05_setup(W, s, "A0")
        tm = tier_mask(W, s, o.month, "SA") | tier_mask(W, s, o.month, "LA")
        ok = o.setup & tm & (o.days >= MAIN[0]) & (o.days <= MAIN[1])
        for t in np.flatnonzero(ok):
            ct = int(o.ct[t])
            for d in range((ct - 74 * H1) // DAY, ct // DAY + 1):
                need.add((s.sym, dstr(d)))
    return sorted(need)


def stage2_fetch(W, log):
    """fetch (through batch2_fetch: checksum-verified, quiet windows, lock) every missing stage-2 file, load metrics"""
    need = stage2_days(W)
    sys.path.insert(0, HERE)
    import batch2_fetch as b2f
    b2f.set_paths(BASE)
    if not b2f.log.handlers:
        b2f.setup_log(to_stdout=False)
    lock = b2f.take_lock()
    man = b2f.Manifest(b2f.P["manifest"])
    jobs = [("met", sym, day, b2f.key_of("met", sym, day)) for sym, day in need]
    b2f.run_jobs(man, "stage2", jobs)
    syms = sorted({s for s, _ in need})
    for sym in syms:
        b2f.build_series(man, "met", sym, parse=b2f.parse_metrics, key="create_time_ms")
    rows = []
    for (ds, sym, period, key) in jobs:
        st = man.db.execute("SELECT status, sha256 FROM files WHERE key=?", (key,)).fetchone()
        rows.append(dict(symbol=sym, day=period, status=st[0] if st else "absent", sha256=st[1] if st else ""))
    man.db.close()
    lock.close()
    mf = pd.DataFrame(rows)
    os.makedirs(OUT, exist_ok=True)
    with_code(mf).to_csv(os.path.join(OUT, "stage2_manifest.csv"), index=False)
    for sym in syms:
        p = os.path.join(DATA, "metrics", f"{sym}.parquet")
        if os.path.exists(p):
            m = pd.read_parquet(p, columns=["create_time_ms", "sum_open_interest_value"])
            W.metrics[sym] = pd.DataFrame(dict(ct_ms=m.create_time_ms.values, oiv=m.sum_open_interest_value.values))
    digest = hashlib.sha256(mf.to_csv(index=False).encode()).hexdigest()
    log.append(f"stage 2: {len(need)} metrics files on {len(syms)} symbols; statuses "
               f"{mf.status.value_counts().to_dict() if len(mf) else {}}; manifest sha256 {digest}")
    return digest


# ---------------------------------------------------------------- run (§6-§9)
TRADE_COLS = ["cell", "setup", "counted", "coin", "symbol", "ident", "tier", "alt_rank", "side", "tf", "sig_day_s",
              "entry_s", "exit_s", "sig_day", "t_entry", "t_exit", "e", "x", "E", "X", "S0", "D", "exit_type", "gross_R",
              "fee_R", "fund_R", "R", "w", "hold", "slip", "score", "order", "executable", "route", "notional",
              "xinfo_absent", "era", "trend", "vol", "dom", "half", "forced", "n_default", "ann_cov", "ann_end", "tgt_le_E",
              "offset", "rebal_day",
              "carry_in", "F", "twelve", "mkt", "sma100", "uniA", "uniB", "unlock", "seenB6", "gap_stop", "dv", "n_t",
              "rank_all", "z", "t0_day", "H_ref", "target", "atr_ref", "fin", "fout", "fund", "renamed", "L", "code_sha256"]
EXTRA_COLS = ["cell", "setup", "counted", "coin", "symbol", "ident", "side", "sig_day", "t_entry", "t_exit", "E", "X", "D",
              "exit_type", "gross_R", "fee_R", "fund_R", "R", "w", "offset"]


def is_long_cell(cell):
    return cell["side"] > 0 and cell.get("arm") not in ("LS",)


def evaluate_cell(W, cell, T, extra_runs, ctrl):
    """cells.csv rows (5 windows) and the verdict of one cell"""
    res = {}
    rows = []
    Ms = {}
    for wn in WINDOWS:
        boot = cell["counted"] or wn == "main"
        m, M = cell_window_metrics(W, cell, T, wn, boot=boot)
        if wn == "main" and ctrl is not None:
            m.update(ctrl)
        res[wn] = (m, window_trades(T, wn) if len(T) else T)
        Ms[wn] = M
        for nm in ("stress", "eslip", "spot"):
            t = extra_runs.get(nm)
            if t is not None and len(t):
                tt = window_trades(t, wn)
                m[f"{nm}_mean"] = wmean(tt) if len(tt) else np.nan
                m[f"{nm}_n"] = float(tt.w.sum()) if len(tt) else 0.0
        rows.append(dict(cell=cell["id"], setup=cell["setup"], counted=cell["counted"], window=wn, **m))
    if cell["counted"]:
        verdict, failed, ex = judge(cell, res, T, extra_runs)
    else:
        verdict, failed, ex = "UNCOUNTED", "", {}
    for r in rows:
        r.update(verdict=verdict, failed=failed, **{k: v for k, v in ex.items()})
    return rows, Ms


def run(args):
    fz = freeze_guard()
    os.makedirs(OUT, exist_ok=True)
    t0 = time.time()
    log = []
    W = read_frozen_world(log=log)
    chk = compute_ranks(W, (W.m_lo, W.m_hi))
    same = len(chk) == len(W.ranks) and np.allclose(chk.qv30.values, W.ranks.qv30.values.astype(float), rtol=1e-12)
    log.append(f"ranks.csv recomputed from the loaded data: {'identical' if same else 'DIFFERS (see sanity)'}")
    tier_data_coverage(W, log)                                # J48: the same gaps as the freeze reading (Appendix A)
    s2 = stage2_fetch(W, log)
    print(f"freeze ok ({fz}); world: {len(W.segs)} coins, stage 2 manifest {s2} ({time.time() - t0:.0f}s)", flush=True)
    cells = all_cells()
    if getattr(args, "only", None):
        cells = [c for c in cells if re.search(args.only, c["id"])]
    run_world(W, cells, fz, s2, log, t0)


def run_world(W, cells, fz="", s2="", log=None, t0=None):
    """every cell of `cells` on the world W: trades, stresses, controls, metrics, verdicts, outputs in OUT"""
    log = log if log is not None else []
    t0 = t0 or time.time()
    os.makedirs(OUT, exist_ok=True)
    allT, extra, crow, mtm_rows = [], {"stress": [], "eslip": [], "spot": []}, [], []
    for cell in cells:
        T = run_cell(W, cell, "base", log)
        T = executability(W, T, cell)
        xr = {}
        if cell["counted"]:
            xr["stress"] = run_cell(W, cell, "stress")
            if cell["setup"] in ("B01", "B01I", "B03"):
                xr["eslip"] = run_cell(W, cell, "eslip")
        if is_long_cell(cell) and (cell["counted"] or cell["setup"] in ("R2",)):
            sp = run_cell(W, cell, "spot")
            if len(sp):
                sp = sp[[(ident_of(s), int(month_of_day([te // DAY])[0])) in W.spot
                         for s, te in zip(sp.symbol, sp.t_entry)]]
            xr["spot"] = sp
        xr = {k: (v[[c for c in EXTRA_COLS if c in v]].copy() if v is not None and len(v) else v) for k, v in xr.items()}
        ctrl = None
        if cell["counted"] and len(T):
            ctrl, payload = control_for_cell(W, cell, T)
        rows, Ms = evaluate_cell(W, cell, T, xr, ctrl)
        crow += rows
        for wn, M in Ms.items():
            if len(M):
                mtm_rows.append(pd.DataFrame(dict(cell=cell["id"], window=wn, day=[dstr(WINDOWS[wn][0] + i)
                                                                                   for i in range(len(M))], M=M)))
        if len(T):
            allT.append(T)
        for nm, t in xr.items():
            if t is not None and len(t):
                extra[nm].append(t)
        v = rows[-1]["verdict"]
        print(f"{cell['id']}: {len(T)} trades, verdict {v} ({time.time() - t0:.0f}s)", flush=True)
    T = pd.concat(allT, ignore_index=True) if allT else pd.DataFrame()
    C = pd.DataFrame(crow)
    with_code(C).to_csv(os.path.join(OUT, "cells.csv"), index=False)
    write_trades(T, os.path.join(OUT, "trades.csv"))
    for nm, lst in extra.items():
        if lst:
            write_trades(pd.concat(lst, ignore_index=True), os.path.join(OUT, f"trades_{nm}.csv"))
    if mtm_rows:
        with_code(pd.concat(mtm_rows, ignore_index=True)).to_csv(os.path.join(OUT, "mtm_daily.csv"), index=False)
    wf = walk_forward(W, T, cells)
    with_code(wf).to_csv(os.path.join(OUT, "wf.csv"), index=False)
    sel = select_cells(C)
    bands(W, sel, T, cells)
    lines = sanity(W, T, log)
    with open(os.path.join(OUT, "run_log.txt"), "w") as fh:
        fh.write("\n".join(log) + "\n")
    meta = dict(code_sha256=code_sha256(), freeze=fz, stage2_manifest_sha256=s2, cells=int(C.cell.nunique()) if len(C) else 0,
                trades=len(T), seconds=round(time.time() - t0), numba=HAVE_NUMBA, selected=sel, sanity=lines,
                verdicts=C[(C.counted == True) & (C.window == "main")].verdict.value_counts().to_dict() if len(C) else {},
                t_bar=T_BAR, n_tests=N_TESTS)
    json.dump(meta, open(os.path.join(OUT, "run_meta.json"), "w"), indent=1, default=str)
    print("\n".join(lines))
    print("verdicts:", meta["verdicts"])


def with_code(df):
    """§10.4: every output records code_sha256 (one column)"""
    df = df.copy()
    df["code_sha256"] = code_sha256()
    return df


def write_trades(T, path):
    if not len(T):
        pd.DataFrame(columns=TRADE_COLS).to_csv(path, index=False)
        return
    T = with_code(T)
    T["sig_day_s"] = [dstr(x) for x in T.sig_day.values]
    T["entry_s"] = pd.to_datetime(T.t_entry, unit="s").dt.strftime("%Y-%m-%d %H:%M:%S").values
    T["exit_s"] = pd.to_datetime(T.t_exit, unit="s").dt.strftime("%Y-%m-%d %H:%M:%S").values
    T[[c for c in TRADE_COLS if c in T]].to_csv(path, index=False)


FAMILIES = {"B01": ("tier",), "B01I": ("tier",), "B03": ("tier",), "B04": ("arm",), "B05": ("tier",), "R1": ("arm",),
            "R2": ("tier",)}


def walk_forward(W, T, cells):
    """§6.6: per setup x tier x side arm, pick by design MTM t (ties: higher mean), fold 1 trades 2025, fold 2 re-picks on
    2022-2025 and trades 2026; stitched out-of-sample n, mean R, PF"""
    rows = []
    if not len(T):
        return pd.DataFrame()
    cc = [c for c in cells if c["counted"]]
    fams = {}
    for c in cc:
        fams.setdefault((c["setup"],) + tuple(c[k] for k in FAMILIES[c["setup"]]), []).append(c)
    y25 = (dnum("2025-01-01"), dnum("2025-12-31"))
    y26 = (dnum("2026-01-01"), DATA_END)
    for fam, lst in fams.items():
        picks = []
        for lo, hi in (DESIGN, (DESIGN[0], dnum("2025-12-31"))):
            best = None
            for c in lst:
                t = T[(T.cell == c["id"]) & (T.sig_day >= lo) & (T.sig_day <= hi)]
                M = mtm_series(W, t, c["tf"], lo)
                key = (tstat(M), wmean(t) if len(t) else -1e9)
                if best is None or key > best[0]:
                    best = (key, c)
            picks.append(best)
        f1 = T[(T.cell == picks[0][1]["id"]) & (T.sig_day >= y25[0]) & (T.sig_day <= y25[1])]
        f2 = T[(T.cell == picks[1][1]["id"]) & (T.sig_day >= y26[0]) & (T.sig_day <= y26[1])]
        oos = pd.concat([f1, f2])
        m = base_metrics(oos, y25[0], y26[1])
        rows.append(dict(family="|".join(map(str, fam)), pick1=picks[0][1]["id"], pick1_t=picks[0][0][0],
                         pick2=picks[1][1]["id"], pick2_t=picks[1][0][0], fold1_n=float(f1.w.sum()) if len(f1) else 0.0,
                         fold2_n=float(f2.w.sum()) if len(f2) else 0.0, oos_n=m["n_eff"], oos_mean=m["mean"], oos_pf=m["pf"]))
    return pd.DataFrame(rows)


def select_cells(C):
    """the best design-MTM-t counted cell per setup, tier and arm, plus every PASS and WATCH cell (§9 items 4, 6)"""
    if not len(C):
        return []
    A = C[C.counted == True]
    des = A[A.window == "design"].copy()
    des["fam"] = des.cell.str.rsplit("|", n=1).str[0]
    sel = []
    for setup in ("B01", "B01I", "B03", "B04", "B05", "R1", "R2"):
        d = des[des.setup == setup]
        if len(d):
            sel.append(d.sort_values(["mtm_t", "mean"], ascending=False).cell.iloc[0])
    main = A[A.window == "main"]
    sel += list(main[main.verdict.isin(["PASS", "WATCH"])].cell)
    return list(dict.fromkeys(sel))


def equity(T, days, risk=0.005):
    eq = np.zeros(len(days))
    if len(T):
        lg = np.log1p(np.maximum(risk * T.w.values * T.R.values, -1 + 1e-12))
        np.add.at(eq, np.clip(T.exit_day.values - days[0], 0, len(days) - 1), lg)
    return 100 * np.exp(np.cumsum(eq))


def bands(W, sel, T, cells):
    """§6.6 equity curves: actual, executable-only, control median and 5-95% band, BTC buy-and-hold"""
    os.makedirs(os.path.join(OUT, "bands"), exist_ok=True)
    byid = {c["id"]: c for c in cells}
    days = np.arange(MAIN[0], DATA_END + 1)
    bt = btc_daily(W)
    for cid in sel:
        cell = byid.get(cid)
        if cell is None:
            continue
        t = window_trades(T[T.cell == cid], "main")
        act = equity(t, days)
        exe = equity(t[t.executable == True], days) if len(t) else equity(t, days)
        curves = []
        if cell["setup"] in ("B04", "R1"):
            _, _, _, SEL = book_control(W, cell)
            for j in range(SEL.shape[0]):
                tj = pd.DataFrame(run_book(W, cell, "base", sel_override=SEL[j]))
                curves.append(equity(tj, days) if len(tj) else np.full(len(days), 100.0))
        else:
            Ts, R, XD, _ = event_control(W, cell, t)
            for j in range(R.shape[0]):
                ok = np.isfinite(R[j])
                tj = pd.DataFrame(dict(w=Ts.w.values[ok], R=R[j][ok], exit_day=XD[j][ok]))
                curves.append(equity(tj, days))
        curves = np.array(curves)
        bh = np.full(len(days), np.nan)
        if bt is not None:
            k = days - bt.g0
            ok = (k >= 0) & (k < bt.n)
            c = np.full(len(days), np.nan)
            c[ok] = W.btc.bars["1d"].C[k[ok]]
            c = pd.Series(c).ffill().values
            bh = c / c[np.isfinite(c)][0] * 100
        np.savez(os.path.join(OUT, "bands", cid.replace("|", "_").replace(":", "") + ".npz"), days=days, actual=act,
                 executable=exe, p05=np.percentile(curves, 5, axis=0), p50=np.percentile(curves, 50, axis=0),
                 p95=np.percentile(curves, 95, axis=0), btc=bh)


def sanity(W, T, log):
    """§10.5 check 4 (per-signal log lines are counted by kind; the full log is out/run_log.txt)"""
    kinds = {"void": r" void ", "cap full": r" cap full ", "skipped D <= 0": r" skipped D <= 0 ",
             "limit not filled": r" limit not filled ", "path without exit": r" path without exit "}
    per = {k: 0 for k in kinds}
    other, annf = [], {}
    for x in log:
        m = re.search(r"^(\S+): (?:the 30-day announcement filter removed (\d+)|(\d+) trigger signals have a delist-type)", x)
        if m:
            annf[m.group(1)] = int(m.group(2) or m.group(3))
            continue
        k = next((k for k, rx in kinds.items() if re.search(rx, x)), None)
        if k is None:
            other.append(x)
        else:
            per[k] += 1
    lines = other[-40:] + [f"per-signal log lines: {per}"]
    if annf:
        lines.append("announcement filters (B01I signals with an announcement in 72 h; B04 / R1 eligibilities removed by "
                     "the 30-day filter on rebalance days): " + "; ".join(f"{k} {v}" for k, v in annf.items()))
    if len(T):
        for (k, tf), g in T.groupby(["coin", "tf"]):
            b = W.by_key[k].bars[tf]
            if not all(b.live[int(e)] for e in g.e.values):
                raise AssertionError(f"entry on a non-live bar: {k} {tf}")
        if not (T.D > 0).all():
            raise AssertionError("D <= 0 in a trade")
        ar = pd.to_numeric(T.alt_rank, errors="coerce").fillna(0).astype(int).values
        want = np.array([slip_class(i, a) for i, a in zip(T.ident.values, ar)])
        bad = np.abs(T.slip.values.astype(float) - want) > 1e-12
        if bad.any():
            x = T[bad].iloc[0]
            raise AssertionError(f"slippage class differs from §2.7 in {int(bad.sum())} trades, e.g. {x.cell} {x.coin} "
                                 f"alt_rank {x.alt_rank} slip {x.slip}")
        lines.append(f"trades {len(T)}: entry bars live, D > 0 everywhere, every slippage class = §2.7 of the recorded "
                     f"rank ({sorted(T.slip.round(6).unique().tolist())})")
        for col, nm in (("ann_cov", "announcement look-back before full catalogue coverage"),
                        ("ann_end", "announcement window past the catalogue's last row"),
                        ("tgt_le_E", "B03 target at or below E x 1.0005 (the control would not place it)")):
            if col in T:
                f = T[col].apply(lambda v: bool(v) if isinstance(v, (bool, np.bool_)) else False).astype(bool)
                lines.append(f"{nm}: {int(f.sum())} trades in {T[f].cell.nunique()} cells")
        dflt = T.groupby([pd.to_datetime(T.t_entry, unit="s").dt.year, "tier"]).n_default.sum()
        lines.append("default funding slots charged per (year, tier): " + "; ".join(f"{a} {b}: {v}" for (a, b), v in dflt.items()))
    nseg = sum(1 for s in W.segs if not s.excluded)
    splits = [(s.key, dstr(s.first), dstr(s.last)) for s in W.segs if s.no > 1]
    lines.append(f"coins (segments) kept: {nseg}; later segments: {splits[:30]}")
    return lines


# ---------------------------------------------------------------- report (§9)
def jlist_text():
    doc = __doc__ or ""
    k = doc.find("  J1 ")
    return doc[k:].rstrip() if k >= 0 else ""


def fmt(x, f="{:+.3f}"):
    try:
        return f.format(x) if x is not None and np.isfinite(float(x)) else "-"
    except (TypeError, ValueError):
        return str(x)


def report(args):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    C = pd.read_csv(os.path.join(OUT, "cells.csv"), keep_default_na=False, na_values=[""], low_memory=False)
    T = pd.read_csv(os.path.join(OUT, "trades.csv"), keep_default_na=False, na_values=[""], low_memory=False)
    meta = json.load(open(os.path.join(OUT, "run_meta.json")))
    wf = pd.read_csv(os.path.join(OUT, "wf.csv")) if os.path.exists(os.path.join(OUT, "wf.csv")) else pd.DataFrame()
    md = lambda x: str(x).replace("|", "\\|")
    L = []
    P = L.append
    P(f"# Batch-2 trading setups: results ({dt.datetime.now(dt.timezone.utc):%Y-%m-%d %H:%M} UTC)\n")
    fz = meta.get("freeze", "")
    P(f"Commit 1 `{args.commit1 or '?'}`, commit 1b/2 `{args.commit2 or '?'}`. Freeze: {fz}. Bar: design MTM t >= "
      f"{T_BAR:.4f} (N = {N_TESTS}). Code of the run: batch2_lab.py sha256 `{meta.get('code_sha256')}`; report code "
      f"`{code_sha256()}`. Stage-2 metrics manifest sha256 `{meta.get('stage2_manifest_sha256')}` (out/stage2_manifest.csv). "
      f"Numba {meta.get('numba')}.\n")
    A = C[C.counted == True]
    main = A[A.window == "main"]
    vc = main.verdict.value_counts().to_dict()
    P(f"**Counted cells: PASS {vc.get('PASS', 0)}, WATCH {vc.get('WATCH', 0)}, FAIL {vc.get('FAIL', 0)}** (of "
      f"{main.cell.nunique()}).\n")
    des = A[A.window == "design"].set_index("cell")
    hol = A[A.window == "holdout"].set_index("cell")
    uns = A[A.window == "unseen"].set_index("cell")
    mi = main.set_index("cell")
    P("## Per-setup table (best design-MTM-t cell per setup, tier and arm, plus every PASS / WATCH cell; main window)\n")
    P("| Cell | n | win % | mean R | PF | max DD R | design MTM t | exit-day t | holdout mean | unseen mean | p_mean | "
      "top-5 dates | big wins (eras) | exec % | verdict |")
    P("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    rowsel = []
    d2 = des.copy()
    d2["fam"] = [c.rsplit("|", 1)[0] for c in d2.index]
    for setup in ("B01", "B01I", "B03", "B04", "B05", "R1", "R2"):
        for fam, g in d2[d2.setup == setup].groupby("fam"):
            rowsel.append(g.sort_values(["mtm_t", "mean"], ascending=False).index[0])
    rowsel += list(main[main.verdict.isin(["PASS", "WATCH"])].cell)
    for cid in dict.fromkeys(rowsel):
        m = mi.loc[cid]
        P(f"| {md(cid)} | {m.n_eff:.0f} | {100 * m.win:.0f} | {fmt(m['mean'])} | {fmt(m.pf, '{:.2f}')} | {fmt(m.mdd, '{:.1f}')} | "
          f"{fmt(des.loc[cid].mtm_t, '{:.2f}')} | {fmt(des.loc[cid].t_exit, '{:.2f}')} | {fmt(hol.loc[cid]['mean'])} | "
          f"{fmt(uns.loc[cid]['mean'])} | {fmt(m.p_mean, '{:.3f}')} | {fmt(m.top5_dates, '{:.2f}')} | "
          f"{m.big:.0f} ({m.big_eras if isinstance(m.big_eras, str) else ''}) | {fmt(100 * m.exec_share, '{:.0f}')} | "
          f"{m.verdict} {md(m.failed) if isinstance(m.failed, str) else ''} |")
    P("\n## Every counted cell (main window): n, mean R, design MTM t, holdout mean, p_mean, verdict and failed checks\n")
    P("| Cell | n | mean R | design MTM t | holdout | stress design | p_mean | exec % | verdict | failed |")
    P("|---|---|---|---|---|---|---|---|---|---|")
    for cid, m in mi.iterrows():
        P(f"| {md(cid)} | {m.n_eff:.0f} | {fmt(m['mean'])} | {fmt(des.loc[cid].mtm_t, '{:.2f}')} | {fmt(hol.loc[cid]['mean'])} | "
          f"{fmt(m.get('stress_design_mean', np.nan))} | {fmt(m.p_mean, '{:.3f}')} | {fmt(100 * m.exec_share, '{:.0f}')} | "
          f"{m.verdict} | {md(m.failed) if isinstance(m.failed, str) else ''} |")
    TM = T[(T.counted == True) & (T.sig_day >= MAIN[0])]
    P("\n## Per-tier and per-regime tables (counted cells pooled per setup; n / mean R)\n")
    cuts = [("era", e) for e in ERAS] + [("trend", s) for s in TREND_STATES] + [("tv", s) for s in TV_STATES] + \
           [("dom", s) for s in ("ALT", "BTC")]
    P("| Setup | Tier | " + " | ".join(v for _, v in cuts) + " |")
    P("|---|---|" + "---|" * len(cuts))
    TM = TM.assign(tv=TM.trend.astype(str) + "-" + TM.vol.astype(str))
    for (setup, tier), g in TM.groupby(["setup", "tier"]):
        vals = []
        for col, v in cuts:
            x = g[g[col] == v]
            vals.append(f"{x.w.sum():.0f} / {fmt(wmean(x)) if len(x) else '-'}")
        P(f"| {setup} | {tier} | " + " | ".join(vals) + " |")
    P("\n## Per-coin table (counted cells pooled per setup; 15 coins with the most trades)\n")
    for setup, g in TM.groupby("setup"):
        top = g.groupby("ident").agg(n=("w", "sum")).sort_values("n", ascending=False).head(15).index
        P(f"- {setup}: " + "; ".join(f"{c} {g[g.ident == c].w.sum():.0f}/{fmt(wmean(g[g.ident == c]))}" for c in top))
    P("\n## Executability at 175 USDT (§7): share of trades by route, per setup and tier (counted cells, main window)\n")
    P("| Setup | Tier | n | perp | sized up | spot | none | executable after book limits |")
    P("|---|---|---|---|---|---|---|---|")
    for (setup, tier), g in TM.groupby(["setup", "tier"]):
        vc_ = g.route.value_counts(normalize=True).to_dict() if "route" in g else {}
        P(f"| {setup} | {tier} | {len(g)} | " + " | ".join(f"{100 * vc_.get(k, 0):.0f}%" for k in ("perp", "sized_up", "spot", "none"))
          + f" | {100 * g.executable.mean():.0f}% |")
    P("\n## B04 per offset; B03 inside / outside the 9 Oct twelve; R2 inside / outside Appendix B.6\n")
    for cid in sorted(set(TM[TM.setup == "B04"].cell)):
        g = TM[TM.cell == cid]
        P(f"- {md(cid)}: " + "; ".join(f"offset {k}: n {g[g.offset == k].w.sum():.0f}, mean {fmt(wmean(g[g.offset == k]))}, "
                                      f"exec {fmt(100 * g[g.offset == k].executable.mean(), '{:.0f}')}%"
                                      for k in range(4)))
    for cid in sorted(set(TM[TM.setup == "B03"].cell)):
        g = TM[TM.cell == cid]
        i, o = g[g.ident.isin(TWELVE)], g[~g.ident.isin(TWELVE)]
        P(f"- {md(cid)}: twelve n {len(i)} mean {fmt(wmean(i))}; others n {len(o)} mean {fmt(wmean(o))}")
    for cid in sorted(set(TM[TM.setup == "R2"].cell)):
        g = TM[TM.cell == cid]
        i, o = g[g.ident.isin(B6_SEEN)], g[~g.ident.isin(B6_SEEN)]
        P(f"- {md(cid)}: B.6 coins n {len(i)} mean {fmt(wmean(i))}; others n {len(o)} mean {fmt(wmean(o))}")
    P("\n## Report-only rows (uncounted; no random control)\n")
    U = C[(C.counted == False) & (C.window == "main")]
    P("| Row | n | mean R | PF | MTM t (main) |")
    P("|---|---|---|---|---|")
    for _, m in U.iterrows():
        P(f"| {md(m.cell)} | {m.n_eff:.0f} | {fmt(m['mean'])} | {fmt(m.pf, '{:.2f}')} | {fmt(m.mtm_t, '{:.2f}')} |")
    P("\nTrade-level cuts (counted cells, main window): ")
    for col, nm in (("sma100", "B01 C > SMA100"), ("mkt", "market-wide shock"), ("uniA", "swing universe A"),
                    ("uniB", "swing universe B (B01 report cut, §3.1)"), ("unlock", "B01I unlock window"),
                    ("twelve", "B03 twelve"), ("ann_cov", "announcement look-back before full catalogue coverage"),
                    ("ann_end", "announcement window after the catalogue's last row (J45)"),
                    ("tgt_le_E", "B03 target at or below E x 1.0005 (J47)")):
        if col in TM:
            x = TM[TM[col] == True]
            P(f"- {nm}: n {x.w.sum():.0f}, mean {fmt(wmean(x))}")
    P("\n## Executable-only results (§6.6; counted cells, main window, trades executable at 175 USDT after the book "
      "limits)\n")
    P("| Cell | n all | mean all | n executable | mean executable | PF executable |")
    P("|---|---|---|---|---|---|")
    for cid, g in TM.groupby("cell"):
        x = g[g.executable == True]
        wr = (x.w * x.R).values if len(x) else np.zeros(0)
        pfx = (wr[wr > 0].sum() / -wr[wr < 0].sum()) if (wr < 0).any() else (np.inf if len(wr) else np.nan)
        P(f"| {md(cid)} | {g.w.sum():.0f} | {fmt(wmean(g))} | {x.w.sum():.0f} | {fmt(wmean(x)) if len(x) else '-'} | "
          f"{fmt(pfx, '{:.2f}')} |")
    P("\n## Spot sensitivity (§2.7 / J11; counted long cells: 0.10% fee per side, no funding, trades with a spot pair)\n")
    P("| Cell | perp n | perp mean R | spot n | spot mean R | spot design mean R |")
    P("|---|---|---|---|---|---|")
    for cid, m in mi.iterrows():
        if "spot_n" in m and pd.notna(m.get("spot_n")):
            dsm = des.loc[cid].get("spot_mean", np.nan) if cid in des.index else np.nan
            P(f"| {md(cid)} | {m.n_eff:.0f} | {fmt(m['mean'])} | {m.spot_n:.0f} | {fmt(m.spot_mean)} | {fmt(dsm)} |")
    g5 = TM[TM.setup == "B05"]
    if len(g5) and "gap_stop" in g5:
        P("\n## B05 gap-through stop losses (§3.5: reported separately; counted cells, main window)\n")
        P("| Cell | n | stops | gap stops | gap-stop mean R | gap-stop worst R | sum R of gap stops |")
        P("|---|---|---|---|---|---|---|")
        for cid, g in g5.groupby("cell"):
            gp = g[g.gap_stop == True]
            P(f"| {md(cid)} | {len(g)} | {int((g.exit_type == 'stop').sum())} | {len(gp)} | {fmt(wmean(gp)) if len(gp) else '-'} | "
              f"{fmt(gp.R.min()) if len(gp) else '-'} | {fmt(gp.R.sum()) if len(gp) else '-'} |")
    P("\n## Control diagnostics (main window): missing draws (J44); books: carry-over share and the cost-free p_mean "
      "(fills at the raw prices, no fee, no slippage, no funding; report-only)\n")
    P("| Cell | ctrl no eligible bar | ctrl missing-draw share | carry share actual | carry share control | "
      "cost-free mean actual | cost-free mean control | p_mean cost-free |")
    P("|---|---|---|---|---|---|---|---|")
    for cid, m in mi.iterrows():
        g = lambda k: m[k] if k in m and pd.notna(m[k]) else np.nan
        P(f"| {md(cid)} | {fmt(g('ctrl_nodraw'), '{:.0f}')} | {fmt(g('ctrl_nan_share'), '{:.3f}')} | "
          f"{fmt(g('carry_share'), '{:.3f}')} | {fmt(g('ctrl_carry_share'), '{:.3f}')} | {fmt(g('costfree_mean'))} | "
          f"{fmt(g('ctrl_costfree_mean'))} | {fmt(g('p_mean_costfree'), '{:.3f}')} |")
    if len(wf):
        P("\n## Walk-forward (informational, §6.6): stitched out-of-sample 2025 + 2026\n")
        P("| Family | pick 2022-24 | pick 2022-25 | OOS n | OOS mean R | OOS PF |")
        P("|---|---|---|---|---|---|")
        for _, r in wf.iterrows():
            P(f"| {md(r.family)} | {md(r.pick1)} (t {r.pick1_t:.2f}) | {md(r.pick2)} (t {r.pick2_t:.2f}) | {r.oos_n:.0f} | "
              f"{fmt(r.oos_mean)} | {fmt(r.oos_pf, '{:.2f}')} |")
    P("\n## Equity curves (0.5% risk per trade, compounded in exit order from 100; control band 5-95%)\n")
    os.makedirs(os.path.join(OUT, "equity"), exist_ok=True)
    for cid in meta.get("selected", []):
        fn = os.path.join(OUT, "bands", cid.replace("|", "_").replace(":", "") + ".npz")
        if not os.path.exists(fn):
            continue
        z = np.load(fn)
        x = z["days"].astype("datetime64[D]")
        fig, ax = plt.subplots(figsize=(9, 4.5))
        ax.fill_between(x, z["p05"], z["p95"], color="#bbbbbb", alpha=0.5, label="random entries 5-95%")
        ax.plot(x, z["p50"], color="#777777", lw=1, label="random entries median")
        ax.plot(x, z["btc"], color="#d9a400", lw=1, label="BTC buy-and-hold")
        ax.plot(x, z["executable"], color="#2e8b57", lw=1, label="executable at 175 USDT")
        ax.plot(x, z["actual"], color="#1f4e9c", lw=1.6, label=cid)
        ax.set_yscale("log"); ax.set_ylabel("equity (start 100)"); ax.legend(fontsize=7, loc="upper left"); ax.grid(alpha=0.3)
        fig.tight_layout()
        png = os.path.join(OUT, "equity", cid.replace("|", "_").replace(":", "") + ".png")
        fig.savefig(png, dpi=110)
        plt.close(fig)
        P(f"- `{cid}`: final {z['actual'][-1]:.1f} (= {ACCOUNT * z['actual'][-1] / 100:.1f} USDT from {ACCOUNT:.0f}); "
          f"executable only {z['executable'][-1]:.1f}; control median {z['p50'][-1]:.1f}; BTC {z['btc'][-1]:.1f} -> "
          f"{os.path.basename(png)}")
    P("\n## Auto summary (for the owner page)\n")
    for _, r in main.sort_values("mtm_t", ascending=False).head(8).iterrows():
        P(f"- {r.cell}: main n {r.n_eff:.0f}, mean {fmt(r['mean'])}R, PF {fmt(r.pf, '{:.2f}')}, main MTM t "
          f"{fmt(r.mtm_t, '{:.2f}')}, verdict {r.verdict}")
    P("\n## Implementation readings (verbatim from tools/batch2_lab.py)\n")
    P("```")
    P(jlist_text())
    P("```")
    P("\n## Sanity lines (§10.5 check 4)\n")
    for s in meta.get("sanity", []):
        P("- " + str(s))
    mp = os.path.join(OUT, "stage2_manifest.csv")
    P("\n## Stage-2 manifest (§0.5: the B05-A2 metrics files fetched inside `run`)\n")
    if os.path.exists(mp):
        mf = pd.read_csv(mp, keep_default_na=False)
        P(f"sha256 of the manifest table `{meta.get('stage2_manifest_sha256')}`; {len(mf)} files on "
          f"{mf.symbol.nunique() if len(mf) else 0} symbols; statuses "
          f"{mf.status.value_counts().to_dict() if len(mf) else {}}.\n")
        P("| symbol | day | status | sha256 |")
        P("|---|---|---|---|")
        for r in mf.itertuples(index=False):
            P(f"| {r.symbol} | {r.day} | {r.status} | {r.sha256} |")
    else:
        P("(no stage-2 manifest in out/)")
    open(os.path.join(OUT, "report.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L[:8]))
    print("report:", os.path.join(OUT, "report.md"))


# ---------------------------------------------------------------- causality harness (§10.5 check 2)
def _r9(x):
    x = float(x)
    return round(x, 9) if np.isfinite(x) else None


def signal_digest(W, cell, cut):
    """every signal of the cell up to and including the cut day, plus the trigger statistics on every eligible bar up to
    it (stricter than §10.5 item 2: a one-bar look-ahead changes the statistic AT the cut bar, which a trade comparison
    alone cannot see; swing_lab compare_signals did the same). Books: rebalance slots with t - 1 < cut."""
    st = cell["setup"]
    out = set()
    if st in ("B01", "B01I", "B03", "R2"):
        cands = {"B01": cands_b01, "B01I": cands_b01, "B03": cands_b03, "R2": cands_r2}[st](W, cell)
        for q in cands:
            if q["sig_day"] <= cut:
                out.add(("sig", W.segs[q["seg"]].key, int(q["T"]), _r9(q["key"][0])))
        for s in W.segs:
            if s.excluded or "1d" not in s.bars:
                continue
            if st in ("B01", "B01I"):
                o = daily_core(W, s)
                m = o.lw33 & (o.days >= MAIN[0]) & (o.days <= cut)
                if st == "B01":
                    z = o.z1 if cell["trig"] == "T1" else o.z2
                else:
                    q = idio_core(W, s)
                    z = q.e / q.sig
                    m &= q.lw
                for t in np.flatnonzero(m):
                    out.add(("z", s.key, int(o.days[t]), _r9(z[t]), _r9(o.dv[t])))
            elif st == "B03":
                tf = cell["tf"]
                if tf not in s.bars:
                    continue
                o = tf_core(W, s, tf, 720 if tf == "1h" else 180)
                m = o.win & (o.days >= MAIN[0]) & (o.days <= cut) & (o.zf <= -2.0)
                for t in np.flatnonzero(m):
                    out.add(("z", s.key, int(t), _r9(o.zf[t])))
            else:
                if not s.r2.any():                            # never a member in the ranked months: no R2 signal
                    continue
                o = r2_core(W, s)
                mem = tier_mask(W, s, o.month, "TOP20")         # n_t compared where it can matter (member in month(t))
                for t in np.flatnonzero((o.days >= MAIN[0]) & (o.days <= cut) & mem):
                    out.add(("n", s.key, int(o.days[t]), int(o.n[t])))
    elif st == "B05":
        for s in W.segs:
            if s.excluded or "4h" not in s.bars or "1d" not in s.bars:
                continue
            o = b05_setup(W, s, cell["arm"])
            for t in np.flatnonzero(o.setup & (o.days <= cut) & (o.days >= MAIN[0])):
                out.add((s.key, int(o.ct[t]), bool(o.armok[t]), _r9(o.z18[t])))
    else:
        bs = book_slots(W, cell)
        for k in range(len(bs.slot_T)):
            t = int(bs.slot_T[k] // DAY)
            if t - 1 >= cut:
                continue
            for p in range(bs.el_off[k], bs.el_off[k + 1]):
                out.add(("el", t, W.segs[int(bs.el_seg[p])].key, _r9(bs.el_F[p]), _r9(bs.el_atr[p])))
            for q in range(bs.sel_off[k], bs.sel_off[k + 1]):
                out.add(("sel", t, W.segs[int(bs.el_seg[bs.sel_pos[q]])].key, int(bs.sel_side[q])))
    return out


def trade_map(T, cut):
    if not len(T):
        return {}
    t = T[T.sig_day < cut]
    key = lambda r: (r.coin, int(r.sig_t), int(r.side), int(getattr(r, "offset", 0) if pd.notna(getattr(r, "offset", 0)) else 0))
    return {key(r): r for r in t.itertuples(index=False)}


def compare_cut(Tf, Tc, cut):
    """trades with a signal before the cut: identical entries; identical exits for every full-run exit before the end of
    the cut day ((cut + 1) x DAY: the truncated world holds every bar of day cut), unless the truncated trade was
    force-closed at its own data end at or before that exit (its series ran out of live bars first)"""
    errs = []
    end = (int(cut) + 1) * DAY
    a, b = trade_map(Tf, cut), trade_map(Tc, cut)
    for k in set(a) | set(b):
        if k not in a or k not in b:
            errs.append(f"trade {k} only in {'full' if k in a else 'truncated'}")
            continue
        x, y = a[k], b[k]
        if x.t_entry != y.t_entry or abs(x.E / y.E - 1) > 1e-12 or abs(x.D / y.D - 1) > 1e-12:
            errs.append(f"entry differs {k}")
        if x.t_exit < end:
            if y.exit_type == "forced" and str(getattr(y, "forced", "")) == "data_end" and y.t_exit <= x.t_exit:
                continue
            if x.t_exit != y.t_exit or abs(x.X / y.X - 1) > 1e-12 or x.exit_type != y.exit_type or abs(x.R - y.R) > 1e-9:
                errs.append(f"exit differs {k}: full {x.t_exit} {x.X} {x.exit_type} vs cut {y.t_exit} {y.X} {y.exit_type}")
    return errs


def causality_check(W, cells, cuts, verbose=True):
    """run every cell on the full world and on worlds truncated at each cut; returns the list of differences"""
    errs = []
    full = {}
    for c in cells:
        full[c["id"]] = run_cell(W, c, "base")
    for cut in cuts:
        Wc = truncate_world(W, int(cut))
        R0 = W.ranks[[month_first_day(int(np.datetime64(m, "M").astype(np.int64))) <= cut for m in W.ranks.month]]
        R1 = Wc.ranks
        k0 = R0[["month", "symbol", "segment", "rank_all", "alt_rank", "r2_member"]].astype(str).agg("|".join, axis=1)
        k1 = R1[["month", "symbol", "segment", "rank_all", "alt_rank", "r2_member"]].astype(str).agg("|".join, axis=1)
        if set(k0) != set(k1):
            errs.append(f"cut {dstr(cut)}: ranks differ ({len(set(k0) ^ set(k1))} rows)")
        for c in cells:
            sf, sc = signal_digest(W, c, cut), signal_digest(Wc, c, cut)
            if sf != sc:
                d = sorted(sf ^ sc, key=str)[:3]
                errs.append(f"cut {dstr(cut)} {c['id']}: {len(sf ^ sc)} signals differ, e.g. {d}")
            Tc = run_cell(Wc, c, "base")
            errs += [f"cut {dstr(cut)} {c['id']}: {e}" for e in compare_cut(full[c["id"]], Tc, cut)]
        if verbose:
            print(f"cut {dstr(cut)}: {len(errs)} differences so far", flush=True)
    return errs


def causality(args):
    fz = freeze_guard()
    os.makedirs(OUT, exist_ok=True)
    log = []
    W = read_frozen_world(log=log)
    stage2_fetch(W, log)
    cells = [c for c in all_cells() if c["counted"]]
    if args.only:
        cells = [c for c in cells if re.search(args.only, c["id"])]
    rng = np.random.default_rng(SEED_CUTS)
    cuts = np.sort(rng.integers(MAIN[0] + 30, DATA_END - 5, args.cuts))
    errs = causality_check(W, cells, cuts)
    _MUTATE["on"] = True                                      # an injected look-ahead must be caught
    W.cache = {}
    mut = [c for c in cells if c["setup"] == "B01" and c["trig"] == "T2" and c["arm"] == "all"][:2]
    merr = causality_check(W, mut, cuts[:3], verbose=False) if mut else []
    _MUTATE["on"] = False
    W.cache = {}
    txt = (f"code sha256 {code_sha256()}; freeze {fz}\ncuts {[dstr(c) for c in cuts]}\n{len(errs)} differences\n"
           + "\n".join(errs[:500]) + f"\n\nmutation test (B01 T2 with tomorrow's return): {len(merr)} differences "
           f"({'CAUGHT' if merr else 'NOT CAUGHT - harness broken'})\n" + "\n".join(merr[:20]) + "\n")
    open(os.path.join(OUT, "causality.txt"), "w").write(txt)
    print(txt[:3000])


# ---------------------------------------------------------------- fetch extras, rank, freeze (§0 step 3, §10.2-§10.3)
def b2f_module():
    sys.path.insert(0, HERE)
    import batch2_fetch as b2f
    b2f.set_paths(BASE)
    return b2f


def fetch(args):
    """the §10.2 extras: um 1d klines up to 2021-12 (warm-up, overlap check), 2021-11/12 1h/4h klines, 2021-12 1h premium,
    2021-11/12 fundingRate, the spot S3 listing. Same lock, quiet windows and checksum rule as batch2_fetch.py."""
    b2f = b2f_module()
    b2f.setup_log()
    lock = b2f.take_lock()
    cfg = b2f.load_cfg()
    man = b2f.Manifest(b2f.P["manifest"])
    b2f.OUTDIR["k1d"] = "klines_1d"
    os.makedirs(os.path.join(DATA, "klines_1d"), exist_ok=True)
    L = pd.read_csv(b2f.P["listing"], keep_default_na=False)
    U = pd.read_csv(os.path.join(b2f.P["uni"], "universe.csv"), keep_default_na=False)
    L = L[L.symbol.isin(set(U.symbol))].reset_index(drop=True)
    jobs, warm = [], set()
    for r in L.itertuples():
        ms = r.months_1d.split() if r.months_1d else []
        for m in ms:
            if m <= "2021-12":
                jobs.append(("k1d", r.symbol, m, b2f.key_of("k1d", r.symbol, m)))
        for m in ("2021-11", "2021-12"):
            if m in ms:
                warm.add(r.symbol)
                for ds in ("k1h", "k4h", "fund"):
                    jobs.append((ds, r.symbol, m, b2f.key_of(ds, r.symbol, m)))
                if m == "2021-12":
                    jobs.append(("p1h", r.symbol, m, b2f.key_of("p1h", r.symbol, m)))
    b2f.run_jobs(man, "warmup", jobs)
    syms1d = sorted({j[1] for j in jobs if j[0] == "k1d"})
    for s in syms1d:
        b2f.build_series(man, "k1d", s, step=DAY * 1000)
    for ds in ("k1h", "k4h", "p1h"):
        for s in sorted(warm):
            b2f.build_series(man, ds, s, step=b2f.STEP[b2f.DS[ds][1]])
    b2f.stage_funding(man, cfg, L, U)
    # spot S3 listing (§7 spot route, J11)
    _, pre = b2f.s3_list("data/spot/monthly/klines/")
    spot_syms = {p.rstrip("/").split("/")[-1] for p in pre}
    rows = []
    for base in sorted({ident_of(s) for s in L.symbol}):
        pair = base + "USDT"
        if pair not in spot_syms:
            continue
        keys, _ = b2f.s3_list(f"data/spot/monthly/klines/{pair}/1d/")
        ms = sorted(re.findall(r"-(\d{4}-\d{2})\.zip$", k)[0] for k in keys if re.search(r"-\d{4}-\d{2}\.zip$", k))
        rows.append(dict(pair=pair, base=base, months=" ".join(ms), last_month=ms[-1] if ms else ""))
    pd.DataFrame(rows).to_csv(os.path.join(DATA, "spot_listing.csv"), index=False)
    man.commit()
    lock.close()
    print(f"fetch extras: {len(jobs)} archive files planned, spot pairs {len(rows)}")


def fetched_world(log):
    """world for rank/freeze: daily.npz (+ warm-up), listing, exchangeInfo; ranks computed (no setup is computed)"""
    daily = read_daily()
    lp = os.path.join(DATA, "listing.csv")
    listing = {}
    if os.path.exists(lp):
        lst = pd.read_csv(lp, keep_default_na=False)
        listing = {r.symbol: dnum(r.first_bar_day) for r in lst.itertuples() if r.first_bar_day}
    return build_world(daily, listing=listing, xinfo=read_xinfo(), need_tf=(), log=log), daily


def write_bytes(path, raw):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(raw)
    return hashlib.sha256(raw).hexdigest()


def rank(args):
    """§2.2-§2.3: segments.csv and ranks.csv (QV, listing dates, identities only)"""
    log = []
    W, _ = fetched_world(log)
    seg = pd.DataFrame([dict(symbol=s.sym, segment=s.no, identity=s.ident, first_live=dstr(s.first), last_live=dstr(s.last),
                             excluded=int(s.excluded), reason=s.excl_reason, listing_date=dstr(s.listing),
                             end_reason=s.end_reason, rename_from=s.rename_from, rename_to=s.rename_to,
                             n_days=s.bars["1d"].n, n_live=int(s.bars["1d"].live.sum())) for s in W.segs])
    h1 = write_bytes(os.path.join(FROZEN, "segments.csv"), seg.to_csv(index=False, lineterminator="\n").encode())
    h2 = write_bytes(os.path.join(FROZEN, "ranks.csv"), W.ranks.to_csv(index=False, lineterminator="\n").encode())
    print("\n".join(log))
    print(f"segments.csv sha256 = {h1}\nranks.csv sha256 = {h2}")
    return W, log


def merge_funding_prereg(raw):
    """J2: one rate per (symbol, settlement hour); priority funding.pkl > lab um > archive > REST"""
    prio = {"regimes_pkl": 0, "lab_um": 1, "archive": 2, "rest": 3}
    r = raw[np.isfinite(raw.rate.astype(float))].copy()
    r["ts"] = ((r.calc_time_ms.astype(np.int64) + 1_800_000) // 3_600_000 * 3600).astype(np.int64)
    r["pr"] = r.src.map(prio).fillna(9)
    r = r.sort_values(["symbol", "ts", "pr"], kind="stable")
    g = r.groupby(["symbol", "ts"])
    diff = (g.rate.transform("max") - g.rate.transform("min")) > 1e-8
    nd = int(r[diff].drop_duplicates(["symbol", "ts"]).shape[0])
    m = r.drop_duplicates(["symbol", "ts"], keep="first")
    return m[["symbol", "ts", "rate", "src"]].reset_index(drop=True), nd


def extract_ann_seen(state_path, paper_path, log):
    """§3.2: ann_seen_utc per Binance announcement code from paper_runner's state.json (delist.events) and paper.json
    (strategies.*.announcements). Entries without a 'code' (e.g. upbit_fade's Upbit notices, keyed 'id') cannot match an
    events.csv code and are skipped and counted; a missing or unreadable file is a refusal (an empty ann_seen.csv would
    silently change the B01I / B04 / R1 filters)."""
    seen, skipped = [], {}
    try:
        st = json.load(open(state_path, encoding="utf-8"))
        pj = json.load(open(paper_path, encoding="utf-8"))
    except (OSError, ValueError) as ex:
        raise SystemExit(f"ann_seen: paper files unreadable ({ex!r}); refused")
    srcs = [("state.json", ((st.get("delist") or {}) if isinstance(st, dict) else {}).get("events") or [])]
    strat = (pj.get("strategies") or {}) if isinstance(pj, dict) else {}
    for nm, sv in strat.items():
        srcs.append((f"paper.json:{nm}", (sv.get("announcements") or []) if isinstance(sv, dict) else []))
    for src, rows in srcs:
        for e in rows:
            if not isinstance(e, dict) or not e.get("ann_seen_utc"):
                continue
            if not e.get("code"):
                skipped[src] = skipped.get(src, 0) + 1
                continue
            seen.append((str(e["code"]), str(e.get("ann_utc", "")), str(e["ann_seen_utc"]), src))
    sdf = pd.DataFrame(seen, columns=["code", "ann_utc", "ann_seen_utc", "source"]).drop_duplicates("code")
    if len(sdf):
        utc_seconds(sdf.ann_seen_utc)                       # every seen time must parse
    log.append(f"ann_seen: {len(sdf)} codes with a seen time; skipped without a code: {skipped or 'none'}")
    return sdf.reset_index(drop=True)


def freeze(args):
    """§0 step 3: frozen inputs + readings + manifest.json. Computes ranks, listing dates, segments, renames, coverage and
    overlap counts only; no trigger, stop, exit or return of any setup."""
    W, log = rank(args)
    out = {}
    # spot pairs (§7)
    sl = pd.read_csv(os.path.join(DATA, "spot_listing.csv"), keep_default_na=False)
    rows = []
    for r in sl.itertuples():
        ms = r.months.split() if r.months else []
        if ms and ms[-1] >= "2026-09":
            ms = ms + ["2026-10"]
        rows += [(r.base, m) for m in ms]
    out["spot_pairs.csv"] = pd.DataFrame(rows, columns=["base", "month"]).to_csv(index=False, lineterminator="\n").encode()
    # ann_seen (§3.2)
    sdf = extract_ann_seen(PAPER_STATE, PAPER_JSON, log)
    out["ann_seen.csv"] = sdf.to_csv(index=False, lineterminator="\n").encode()
    # states (§5)
    raw = open(STATES_SRC, "rb").read()
    if hashlib.sha256(raw).hexdigest() != STATES_EXPECT:
        raise SystemExit("states.csv source hash differs from the prereg (§5); refused")
    out["states.csv"] = raw
    hashes = {k: write_bytes(os.path.join(FROZEN, k), v) for k, v in out.items()}
    # merged funding (J2)
    fraw = pd.read_parquet(os.path.join(DATA, "funding", "funding_raw.parquet"))
    fm, ndiff = merge_funding_prereg(fraw)
    keep_syms = set(W.ranks.symbol) | {"BTCUSDT", "ETHUSDT"}
    fdir = os.path.join(FROZEN, "funding")
    os.makedirs(fdir, exist_ok=True)
    for sym, g in fm.groupby("symbol"):
        if sym in keep_syms:
            g = g[g.ts < (DATA_END + 2) * DAY]
            write_bytes(os.path.join(fdir, f"{sym}.csv"), g[["ts", "rate", "src"]].to_csv(index=False, lineterminator="\n").encode())
    log.append(f"funding merged (J2): {len(fm)} settlements, {fm.symbol.nunique()} symbols, sources "
               f"{fm.src.value_counts().to_dict()}, {ndiff} settlements where sources differ by > 1e-8")
    ev = read_events()
    a0, a1 = check_events_range(ev, log=log)
    readings = freeze_readings(W, fm, log)
    readings["events_catalogue"] = (f"{len(ev)} rows, ann times {pd.Timestamp(a0, unit='s')} .. {pd.Timestamp(a1, unit='s')} "
                                    f"UTC (release time ann_ms; J17); the ann_end flag (J45) marks windows after the last")
    readings["tier_data_coverage"] = tier_data_coverage(W, log)
    # manifest (§10.3, J23)
    files = [NPZ, EVENTS, XINFO, UNLOCKS, os.path.join(DATA, "listing.csv")]
    files += [os.path.join(FROZEN, k) for k in ("ranks.csv", "segments.csv", "spot_pairs.csv", "ann_seen.csv", "states.csv")]
    files += sorted(glob.glob(os.path.join(fdir, "*.csv")))
    for d in ("klines_1d", "klines_4h", "klines_1h", "premium_1h"):
        files += sorted(glob.glob(os.path.join(DATA, d, "*.parquet")))
    man = {"files": {p: sha256_file(p) for p in files}, "data_end": dstr(DATA_END), "readings": readings,
           "code_sha256": code_sha256()}
    mraw = json.dumps(man, indent=1, sort_keys=True).encode()
    mh = write_bytes(os.path.join(FROZEN, "manifest.json"), mraw)
    for k in ("events", "xinfo"):
        p = EVENTS if k == "events" else XINFO
        want = EVENTS_EXPECT if k == "events" else XINFO_EXPECT
        got = man["files"][p]
        log.append(f"{os.path.basename(p)} sha256 {got} ({'= prereg' if got == want else 'DIFFERS from prereg ' + want})")
    print("\n".join(log))
    for k, v in readings.items():
        print(f"{k}: {v}")
    for k, v in hashes.items():
        print(f"{k} sha256 = {v}")
    print(f"ranks.csv sha256 = {sha256_file(os.path.join(FROZEN, 'ranks.csv'))}")
    print(f"segments.csv sha256 = {sha256_file(os.path.join(FROZEN, 'segments.csv'))}")
    print(f"daily.npz sha256 = {man['files'][NPZ]}")
    print(f"events.csv sha256 = {man['files'][EVENTS]}")
    print(f"fapi_exchangeInfo_20261008.json sha256 = {man['files'][XINFO]}")
    print(f"manifest.json sha256 = {mh}")
    print(f"tools/batch2_lab.py sha256 = {code_sha256()}")


def freeze_readings(W, fm, log):
    """Appendix A readings: data end, segment splits, renames, funding coverage of SA members in 2022, overlap checks"""
    rd = {}
    z = np.load(NPZ)
    days = npz_days(z)
    cnt = np.isfinite(z["C"]).sum(1)
    rd["daily_npz_last_day"] = f"{dstr(days[-1])} ({int(cnt[-1])} symbols with a bar; day before {int(cnt[-2])})"
    rd["segment_splits"] = [f"{s.key} {dstr(s.first)}..{dstr(s.last)}" for s in W.segs if s.no > 1]
    rd["renames"] = [x for x in W.log if x.startswith("rename")]
    R = W.ranks
    fsym = fm.groupby("symbol").ts.apply(lambda x: np.sort(x.values)).to_dict()
    cov = {}
    for m in sorted(set(R.month)):
        if not m.startswith("2022"):
            continue
        mem = R[(R.month == m) & (R.alt_rank >= 29) & (R.alt_rank <= 148)].symbol
        m0 = month_first_day(int(np.datetime64(m, "M").astype(np.int64))) * DAY
        m1 = month_first_day(int(np.datetime64(m, "M").astype(np.int64)) + 1) * DAY
        has = sum(1 for s in mem if s in fsym and ((fsym[s] >= m0) & (fsym[s] < m1)).any())
        cov[m] = f"{has}/{len(mem)}"
    rd["funding_cover_SA_2022"] = cov
    # overlap: archive 1d vs daily.npz (2021-06..2021-12) and daily vs 4h aggregates (from 2022)
    syms = [str(x) for x in z["syms"]]
    worst1, n1 = 0.0, 0
    worst4, n4 = 0.0, 0
    for j, sym in enumerate(syms):
        p = os.path.join(DATA, "klines_1d", f"{sym}.parquet")
        if os.path.exists(p):
            k = pd.read_parquet(p, columns=["open_time", "open", "high", "low", "close"])
            kd = k.open_time.values // 1000 // DAY
            m = (kd >= dnum("2021-06-01")) & (kd <= dnum("2021-12-31"))
            ix = np.searchsorted(days, kd[m])
            ok = (ix < len(days)) & (days[np.minimum(ix, len(days) - 1)] == kd[m])
            for col, a in (("open", "O"), ("high", "H"), ("low", "L"), ("close", "C")):
                x = k[col].values[m][ok]
                y = z[a][ix[ok], j]
                g = np.isfinite(y)
                if g.any():
                    worst1 = max(worst1, float(np.max(np.abs(x[g] / y[g] - 1))))
                    n1 += int(g.sum())
        p4 = os.path.join(DATA, "klines_4h", f"{sym}.parquet")
        if os.path.exists(p4):
            k = pd.read_parquet(p4, columns=["open_time", "open", "high", "low", "close"])
            kd = k.open_time.values // 1000 // DAY
            k = k.assign(day=kd)
            k = k[k.day >= dnum("2022-01-01")]
            if not len(k):
                continue
            ag = k.groupby("day").agg(o=("open", "first"), h=("high", "max"), l=("low", "min"), c=("close", "last"),
                                       n=("open", "size"))
            ag = ag[ag.n == 6]
            ix = np.searchsorted(days, ag.index.values)
            ok = (ix < len(days)) & (days[np.minimum(ix, len(days) - 1)] == ag.index.values)
            for col, a in (("o", "O"), ("h", "H"), ("l", "L"), ("c", "C")):
                x = ag[col].values[ok]
                y = z[a][ix[ok], j]
                g = np.isfinite(y)
                if g.any():
                    worst4 = max(worst4, float(np.max(np.abs(x[g] / y[g] - 1))))
                    n4 += int(g.sum())
    rd["overlap_1d_vs_npz"] = f"{n1} values, max rel diff {worst1:.2e}"
    rd["overlap_4h_vs_npz"] = f"{n4} values (full days), max rel diff {worst4:.2e}"
    wp, npm = 0.0, 0
    for p in sorted(glob.glob(os.path.join(SL2_PREM, "*.pkl")))[:40]:
        sym = os.path.basename(p)[:-4]
        q = os.path.join(DATA, "premium_1h", f"{sym}.parquet")
        if not os.path.exists(q):
            continue
        a = pd.read_pickle(p)
        b = pd.read_parquet(q, columns=["open_time", "close"])
        a = a[(a.t >= pd.Timestamp("2024-01-01")) & (a.t < pd.Timestamp("2024-02-01"))] if np.issubdtype(a.t.dtype, np.datetime64) \
            else a[(a.t >= 1704067200000) & (a.t < 1706745600000)]
        ta = (pd.to_datetime(a.t).dt.as_unit("ms").astype("int64").values if np.issubdtype(a.t.dtype, np.datetime64)
              else a.t.values)
        mm = pd.DataFrame(dict(t=ta, p=a.p.values)).merge(pd.DataFrame(dict(t=b.open_time.values, c=b.close.values)),
                                                          on="t")
        if len(mm):
            wp = max(wp, float(np.max(np.abs(mm.p - mm.c))))
            npm += len(mm)
    rd["overlap_premium_sl2_vs_fetch_2024_01"] = f"{npm} rows (open-time match), max abs diff {wp:.2e}"
    rd["live_bars"] = f"{sum(int(s.bars['1d'].live.sum()) for s in W.segs if not s.excluded)} live daily bars in kept coins"
    return rd


def freeze_guard():
    """§0: setups run on real data only after commit 2"""
    consts = (("FROZEN_MANIFEST_SHA256", FROZEN_MANIFEST_SHA256, "manifest.json"),
              ("FROZEN_RANKS_SHA256", FROZEN_RANKS_SHA256, "ranks.csv"),
              ("FROZEN_STATES_SHA256", FROZEN_STATES_SHA256, "states.csv"))
    for name, val, fn in consts:
        if not re.fullmatch(r"[0-9a-f]{64}", val or ""):
            raise SystemExit(f"FREEZE: {name} is not set in batch2_lab.py (commit 2 has not happened); refused (§0)")
        p = os.path.join(FROZEN, fn)
        if not os.path.exists(p) or sha256_file(p) != val:
            raise SystemExit(f"FREEZE: {p} sha256 != {name}; refused (§0)")
    if FROZEN_STATES_SHA256 != STATES_EXPECT:
        raise SystemExit("FREEZE: FROZEN_STATES_SHA256 is not the prereg's states hash (§5); refused")
    man = json.load(open(os.path.join(FROZEN, "manifest.json")))
    bad = [p for p, h in man["files"].items() if not os.path.exists(p) or sha256_file(p) != h]
    if bad:
        raise SystemExit(f"FREEZE: {len(bad)} manifest files changed since the freeze (e.g. {bad[:3]}); refused (§0)")
    pp = prereg_path()
    if pp is None:
        raise SystemExit("FREEZE: the prereg file is not found (set BATCH2_PREREG, or copy the committed "
                         f"docs/research/{PREREG_NAME} next to batch2_lab.py); refused (§0.4)")
    raw = open(pp, "rb").read()
    txt = raw.decode("utf-8")
    a = txt.find("## Appendix A")
    b = txt.find("## Appendix B", a + 1)
    if a < 0:
        raise SystemExit(f"FREEZE: {pp} has no Appendix A; refused (§0.4)")
    app = txt[a:b if b > a else len(txt)]
    for name, val, fn in consts:
        got = re.findall(re.escape(fn) + r" sha256 = `?([0-9a-f]{64})", app)
        if not got or got[0] != val:
            raise SystemExit(f"FREEZE: prereg Appendix A line for {fn} holds {got[:1] or '<fill>'} != {name}; refused (§0.4)")
    return (f"manifest.json sha256 {FROZEN_MANIFEST_SHA256}, ranks.csv sha256 {FROZEN_RANKS_SHA256}, states.csv sha256 "
            f"{FROZEN_STATES_SHA256}; {len(man['files'])} manifest files verified; prereg {pp} sha256 "
            f"{hashlib.sha256(raw).hexdigest()} (Appendix A checked)")


def prereg_path():
    """BATCH2_PREREG when set (it must exist), else the repo copy (../docs/research/) or a copy next to this file"""
    env = os.environ.get("BATCH2_PREREG", "")
    if env:
        return os.path.abspath(env) if os.path.exists(env) else None
    for p in (os.path.join(HERE, "..", "docs", "research", PREREG_NAME), os.path.join(HERE, PREREG_NAME)):
        if os.path.exists(p):
            return os.path.abspath(p)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("fetch")
    sp.add_parser("rank")
    sp.add_parser("freeze")
    r = sp.add_parser("run")
    r.add_argument("--only", default=None, help="regex on cell ids (debugging; a full run has none)")
    p = sp.add_parser("report")
    p.add_argument("--commit1", default="")
    p.add_argument("--commit2", default="")
    c = sp.add_parser("causality")
    c.add_argument("--cuts", type=int, default=20)
    c.add_argument("--only", default=None)
    a = ap.parse_args(argv)
    {"fetch": fetch, "rank": rank, "freeze": freeze, "run": run, "report": report, "causality": causality}[a.cmd](a)


if __name__ == "__main__":
    main()
