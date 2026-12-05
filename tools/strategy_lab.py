"""Strategy lab (owner 10 Oct: "an agent that continuously tests multiple strategies and gives the successful ones to the
team"). Runs daily on the lab VM (cron); public Binance data only, no keys, never places orders.
  1. update 1h (since 2022) + 5m (since 2025-09) USDT-M perp klines: data.binance.vision monthly zips, then the fapi
     REST tail (closed bars only)
  2. backtest every variant (family x params x timeframe x exit) on 12 perps: entry at the next bar's open, stop in ATR,
     target in R, max 48 bars, stop first when both touch in one bar, 0.16% round-trip cost, one position per symbol
  3. pre-set pass bar, never loosened by the lab: >= 150 trades before the last 30 days, mean >= +0.10R, PF >= 1.2,
     profitable in >= 3 of 4 time quarters, last 30 days not negative, and daily t-stat >= sqrt(2 ln N), N = every
     variant ever tested (multiple-testing haircut, seeded with the ~1,100 tested 8-9 Oct)
  4. a pass goes to forward shadow: only trades entered AFTER the pass count (true out-of-sample); >= 30 forward trades
     with mean >= +0.05R and PF >= 1.2 -> READY. Going live still needs an engine strategy, engine-reviewer, owner OK + code.
  5. report.json / report.md for the team (the laptop pulls them: tools/strategy_lab_pull.bat)
    python strategy_lab.py [--no-update] [--selftest]"""
import io, json, math, os, re, sys, time, zipfile
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd, requests
from numpy.lib.stride_tricks import sliding_window_view as swv

np.seterr(all="ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
UDATA = os.path.join(DATA, "u4h")                          # fair-universe 4h bars
TOP_N = 30
SYMS = ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT", "XRPUSDT", "DOGEUSDT",            # the 9 Oct universe, fixed
        "1000PEPEUSDT", "SUIUSDT", "ENAUSDT", "ADAUSDT", "FARTCOINUSDT", "LINKUSDT"]   # before any lab result
SOURCES = {"1h": "2022-01", "5m": "2025-09"}             # stored interval -> first month
COST = 0.0016                                            # round trip: 0.05% taker + 0.03% slippage per side
FUND_DAY = 0.0003                                        # funding paid per day held (0.01% / 8 h), both sides
H, WARM = 48, 210                                        # max bars in a trade; bars before the first signal
EXITS = [(1.0, 1.5), (1.0, 3.0), (2.0, 1.5), (2.0, 3.0)] # (stop in ATR14, target in R)
SEED_TESTED = 1710                                        # 8-9 Oct research (~1,100) + 10 Oct workflows: round 1 190, round 2 184, round 3 236 (incl. a superseded grid)
DAY = 86_400_000
S = requests.Session()


# ---------- data ----------
def get(url, params=None):
    for i in range(4):
        try:
            r = S.get(url, params=params, timeout=30)
            if r.status_code in (400, 404):
                return None
            r.raise_for_status()
            return r
        except requests.RequestException:
            if i == 3:
                raise
            time.sleep(2 * (i + 1))


def rows_df(rows):
    a = np.array([[float(x) for x in r[:6]] for r in rows]) if rows else np.zeros((0, 6))
    return pd.DataFrame({"t": a[:, 0].astype(np.int64), "o": a[:, 1], "h": a[:, 2], "l": a[:, 3], "c": a[:, 4], "v": a[:, 5]})


def update(sym, iv):
    p = f"{DATA}/{sym}_{iv}.pkl"
    if os.path.exists(p):
        df = pd.read_pickle(p)
    else:
        parts, y, m = [], *map(int, SOURCES[iv].split("-"))
        last = time.gmtime()
        while (y, m) < (last.tm_year, last.tm_mon):
            r = get(f"https://data.binance.vision/data/futures/um/monthly/klines/{sym}/{iv}/{sym}-{iv}-{y}-{m:02d}.zip")
            if r is not None:
                z = zipfile.ZipFile(io.BytesIO(r.content))
                lines = z.read(z.namelist()[0]).decode().splitlines()
                parts.append(rows_df([ln.split(",") for ln in lines if ln[:1].isdigit()]))   # skips the header row
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        df = pd.concat(parts) if parts else rows_df([])
    step = {"1h": 3_600_000, "5m": 300_000}[iv]
    y, m = map(int, SOURCES[iv].split("-"))
    since = int(df.t.max()) + step if len(df) else int(pd.Timestamp(year=y, month=m, day=1).value // 1_000_000)
    now = int(time.time() * 1000)
    while True:
        r = get("https://fapi.binance.com/fapi/v1/klines", {"symbol": sym, "interval": iv, "startTime": since, "limit": 1500})
        rows = [x for x in (r.json() if r is not None else []) if x[6] < now]            # closed bars only
        if not rows:
            break
        df, since = pd.concat([df, rows_df(rows)]), rows[-1][0] + step
        if len(rows) < 1400:
            break
        time.sleep(0.3)
    df = df.drop_duplicates("t").sort_values("t").reset_index(drop=True)
    df.to_pickle(p)
    return len(df)


# ---------- fair universe: every USDT perp ever listed (delisted ones too), 4h bars since 2022 ----------
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
NOT_CRYPTO = {"USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDP", "USDE", "EUR", "GBP", "AEUR", "XAU", "XAG", "PAXG", "XAUT",
              "TSLA", "MSTR", "COIN", "HOOD", "NVDA", "AAPL", "AMZN", "GOOGL", "META", "MSFT", "SPY", "QQQ", "CRCL"}


def s3_list(prefix, what):
    out, marker = [], ""
    while True:
        r = get(S3, {"delimiter": "/", "prefix": prefix, "marker": marker})
        x = r.text
        out += re.findall(f"<{what}>([^<]+)</{what}>", x) if what == "Key" else re.findall(r"<Prefix>([^<]+/)</Prefix>", x)
        if "<IsTruncated>true" not in x:
            return out
        marker = re.search(r"<NextMarker>([^<]+)</NextMarker>", x).group(1) if "<NextMarker>" in x else out[-1]


def update_broad_one(sym):
    p, now = f"{UDATA}/{sym}.pkl", time.time()
    df = pd.read_pickle(p) if os.path.exists(p) else None
    if df is not None and len(df) and now * 1000 - df.t.max() > 45 * DAY:
        return                                           # delisted: nothing new will come
    if df is None:                                       # first time: every monthly file that exists since 2022
        keys = [k for k in s3_list(f"data/futures/um/monthly/klines/{sym}/4h/", "Key") if k.endswith(".zip") and k[-11:-4] >= "2022-01"]
    else:                                                # later: only months after the last stored bar
        last = pd.Timestamp(int(df.t.max()), unit="ms")
        keys, (y, m) = [], (last.year, last.month)
        while (y, m) < (time.gmtime().tm_year, time.gmtime().tm_mon):
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
            keys.append(f"data/futures/um/monthly/klines/{sym}/4h/{sym}-4h-{y}-{m:02d}.zip")
    parts = [] if df is None else [df]
    for k in keys:
        r = get(f"https://data.binance.vision/{k}")
        if r is not None:
            z = zipfile.ZipFile(io.BytesIO(r.content))
            lines = z.read(z.namelist()[0]).decode().splitlines()
            parts.append(rows_df([ln.split(",") for ln in lines if ln[:1].isdigit()]))
    df = pd.concat(parts) if parts else rows_df([])
    if len(df) and now * 1000 - df.t.max() < 45 * DAY:   # still (or recently) listed: REST tail, closed bars only
        since = int(df.t.max()) + 14_400_000
        while since < now * 1000:
            r = get("https://fapi.binance.com/fapi/v1/klines", {"symbol": sym, "interval": "4h", "startTime": since, "limit": 499})
            rows = [x for x in (r.json() if r is not None else []) if x[6] < now * 1000]
            if not rows:
                break
            df, since = pd.concat([df, rows_df(rows)]), rows[-1][0] + 14_400_000
    if len(df):
        df.drop_duplicates("t").sort_values("t").reset_index(drop=True).to_pickle(p)


def update_broad():
    os.makedirs(UDATA, exist_ok=True)
    syms = [p.rstrip("/").split("/")[-1] for p in s3_list("data/futures/um/monthly/klines/", "Prefix")]
    syms = [s for s in syms if s.endswith("USDT") and "_" not in s and s[:-4].lstrip("0123456789") not in NOT_CRYPTO]
    with ThreadPoolExecutor(6) as ex:                    # ~1 request per thread at a time; well under the limits
        for s, err in zip(syms, ex.map(lambda s: _safe(update_broad_one, s), syms)):
            if err:
                print("broad update failed", s, err, flush=True)
    return syms


def _safe(fn, *a):
    try:
        fn(*a)
    except Exception as e:                               # one bad symbol must not stop the lab
        return repr(e)[:200]


def universe(top=TOP_N):
    """{sym: bar-time ms -> in the top-N by quote volume of the 30 days before that bar's month}, point in time."""
    syms = [f[:-4] for f in os.listdir(UDATA) if f.endswith(".pkl")]
    vols, first = {}, {}
    for s in syms:
        df = pd.read_pickle(f"{UDATA}/{s}.pkl")
        if len(df):
            vols[s] = (df.t.to_numpy(np.int64), np.cumsum(df.v.to_numpy() * df.c.to_numpy()))
            first[s] = int(df.t.iloc[0])
    members, m = {}, pd.Timestamp("2022-03-01")
    while m <= pd.Timestamp(time.time(), unit="s"):
        ms = int(m.value // 1_000_000)
        qv = {}
        for s, (t, cq) in vols.items():
            if first[s] > ms - 60 * DAY or t[-1] < ms - 2 * DAY:      # 60 days of history, still trading
                continue
            a, b = np.searchsorted(t, [ms - 30 * DAY, ms])
            qv[s] = cq[b - 1] - (cq[a - 1] if a else 0) if b else 0
        members[m.strftime("%Y-%m")] = sorted(qv, key=qv.get, reverse=True)[:top]
        m += pd.DateOffset(months=1)
    return members


def in_universe(B, sym, members):
    ym = pd.to_datetime(B["t"], unit="ms").strftime("%Y-%m")
    ok = {k for k, v in members.items() if sym in v}
    return np.isin(ym, list(ok))


def load(sym, tf, broad=False):
    base = "4h" if broad else "5m" if tf in ("5m", "15m") else "1h"
    p = f"{UDATA}/{sym}.pkl" if broad else f"{DATA}/{sym}_{base}.pkl"
    if not os.path.exists(p):
        return None
    df = pd.read_pickle(p)
    if tf == "1d" and broad:
        df = df.groupby(df.t // DAY).agg(t=("t", "first"), o=("o", "first"), h=("h", "max"), l=("l", "min"),
                                         c=("c", "last"), v=("v", "sum"), n=("t", "size"))
        df = df[df.n == 6]
    elif tf != base:
        ms, k = {"15m": (900_000, 3), "4h": (14_400_000, 4), "1d": (DAY, 24)}[tf]
        df = df.groupby(df.t // ms).agg(t=("t", "first"), o=("o", "first"), h=("h", "max"), l=("l", "min"),
                                        c=("c", "last"), v=("v", "sum"), n=("t", "size"))
        df = df[df.n == k]                                   # whole periods only: drops the unfinished one and gaps
    if len(df) < WARM + H + 10:
        return None
    B = {x: df[x].to_numpy(float) for x in "ohlcv"} | {"t": df.t.to_numpy(np.int64)}
    pc = shift(B["c"])
    tr = np.fmax(B["h"] - B["l"], np.fmax(abs(B["h"] - pc), abs(B["l"] - pc)))
    B["atr"] = pd.Series(tr).rolling(14).mean().to_numpy()
    return B


# ---------- indicators ----------
def shift(x, k=1):
    return np.r_[np.full(k, np.nan), x[:-k]]


def edge(x):
    return x & ~np.r_[False, x[:-1]]


def ema(x, n):
    return pd.Series(x).ewm(span=n, adjust=False).mean().to_numpy()


def roll(x, n, how):                                     # over the n bars BEFORE the current one
    return shift(getattr(pd.Series(x).rolling(n), how)().to_numpy())


def rsi(c, n):
    d = np.diff(c, prepend=c[0])
    up = pd.Series(np.clip(d, 0, None)).ewm(alpha=1 / n, adjust=False).mean()
    dn = pd.Series(np.clip(-d, 0, None)).ewm(alpha=1 / n, adjust=False).mean()
    return (100 - 100 / (1 + up / dn)).to_numpy()


def session(B):
    return B["t"] // DAY, (B["t"] // 60_000) % 1440       # UTC day, minute of the day


# ---------- strategy families: (long, short) signals at a bar's close ----------
def f_ema_cross(B, f, s):                                # swing / trend
    up = ema(B["c"], f) > ema(B["c"], s)
    return edge(up), edge(~up)


def f_donchian(B, n):                                    # breakout
    c = B["c"]
    return edge(c > roll(B["h"], n, "max")), edge(c < roll(B["l"], n, "min"))


def f_sr_bounce(B, k):                                   # support/resistance: wick through the last pivot, close back
    o, h, l, c = B["o"], B["h"], B["l"], B["c"]
    lk, hk = shift(l, k), shift(h, k)
    sup = pd.Series(np.where(pd.Series(l).rolling(2 * k + 1).min().to_numpy() == lk, lk, np.nan)).ffill().shift().to_numpy()
    res = pd.Series(np.where(pd.Series(h).rolling(2 * k + 1).max().to_numpy() == hk, hk, np.nan)).ffill().shift().to_numpy()
    return (l <= sup * 1.001) & (c > sup) & (c > o), (h >= res * 0.999) & (c < res) & (c < o)


def f_break_retest(B, n):                                # break of an n-bar level, retest within 2-10 bars, hold
    h, l, c = B["h"], B["l"], B["c"]
    i = np.arange(len(c))
    out = []
    for lvl_raw, side in ((roll(h, n, "max"), 1), (roll(l, n, "min"), -1)):
        brk = edge(c > lvl_raw) if side > 0 else edge(c < lvl_raw)
        lvl = pd.Series(np.where(brk, lvl_raw, np.nan)).ffill().to_numpy()
        age = i - pd.Series(np.where(brk, i, np.nan)).ffill().to_numpy()
        ok = (age >= 2) & (age <= 10)
        out.append(ok & (l <= lvl * 1.002) & (c > lvl) if side > 0 else ok & (h >= lvl * 0.998) & (c < lvl))
    return tuple(out)


def f_rsi2(B, th):                                       # mean reversion with a 200-bar trend filter
    r, m, c = rsi(B["c"], 2), pd.Series(B["c"]).rolling(200).mean().to_numpy(), B["c"]
    return (r < th) & (c > m), (r > 100 - th) & (c < m)


def f_bb_fade(B, k):                                     # close back inside the Bollinger band
    c = B["c"]
    mid, sd = pd.Series(c).rolling(20).mean().to_numpy(), pd.Series(c).rolling(20).std().to_numpy()
    lb, ub = mid - k * sd, mid + k * sd
    return (shift(c) < shift(lb)) & (c > lb), (shift(c) > shift(ub)) & (c < ub)


def f_inside_bar(B, trend):                              # pattern: inside bar, break of the mother bar
    h, l, c = B["h"], B["l"], B["c"]
    h1, l1, h2, l2 = shift(h), shift(l), shift(h, 2), shift(l, 2)
    ib = (h1 < h2) & (l1 > l2)
    lg, sh = ib & (c > h2), ib & (c < l2)
    if trend:
        e = ema(c, 50)
        lg, sh = lg & (c > e), sh & (c < e)
    return lg, sh


def f_engulfing(B, n):                                   # pattern: engulfing candle at an n-bar extreme
    o, h, l, c = B["o"], B["h"], B["l"], B["c"]
    o1, c1 = shift(o), shift(c)
    bull = (c1 < o1) & (c > o) & (c >= o1) & (o <= c1) & (np.fmin(l, shift(l)) <= roll(l, n, "min"))
    bear = (c1 > o1) & (c < o) & (c <= o1) & (o >= c1) & (np.fmax(h, shift(h)) >= roll(h, n, "max"))
    return bull, bear


def f_pin_bar(B, n):                                     # pattern: long-wick rejection at an n-bar extreme
    o, h, l, c = B["o"], B["h"], B["l"], B["c"]
    body, rng = abs(c - o), h - l
    lw, uw = np.fmin(o, c) - l, h - np.fmax(o, c)
    return ((rng > 0) & (lw >= 2 * body) & (lw >= 0.6 * rng) & (l <= roll(l, n, "min")),
            (rng > 0) & (uw >= 2 * body) & (uw >= 0.6 * rng) & (h >= roll(h, n, "max")))


def f_orb(B, start):                                     # scalping: first break of the 60-min opening range
    day, md = session(B)
    inr = (md >= start) & (md < start + 60)
    g = pd.DataFrame({"d": day[inr], "h": B["h"][inr], "l": B["l"][inr]}).groupby("d")
    rh, rl = pd.Series(day).map(g.h.max()).to_numpy(), pd.Series(day).map(g.l.min()).to_numpy()
    after = (md >= start + 60) & (md < start + 420)
    up, dn = after & (B["c"] > rh), after & (B["c"] < rl)
    first = lambda x: x & (pd.Series(x).groupby(day).cumsum().to_numpy() == 1)
    return first(up), first(dn)


def f_vwap_revert(B, k):                                 # scalping: fade a k-sigma stretch from the session VWAP
    day, md = session(B)
    tp, v = (B["h"] + B["l"] + B["c"]) / 3, B["v"]
    vw = pd.Series(tp * v).groupby(day).cumsum().to_numpy() / pd.Series(v).groupby(day).cumsum().to_numpy()
    dev = B["c"] - vw
    z = dev / pd.Series(dev).rolling(48).std().to_numpy()
    ok = md >= 60
    return edge(ok & (z < -k)), edge(ok & (z > k))


def f_tsmom(B, n):                                       # time-series momentum: the n-bar return changes sign
    r = B["c"] / shift(B["c"], n) - 1
    return edge(r > 0), edge(r < 0)


def f_tsmom_vote(B):                                     # majority of the 20/30/60-day return signs changes side
    unit = max(1, round(DAY / float(np.median(np.diff(B["t"][:200])))))     # bars per day
    c, n = B["c"], (20 * unit, 30 * unit, 60 * unit)
    v = sum(np.sign(c / shift(c, k) - 1) for k in n)
    return edge(v > 0), edge(v < 0)


def f_vol_breakout(B, k):                                # day open +/- k x yesterday's range, first touch of the day
    day = B["t"] // DAY
    g = pd.DataFrame({"d": day, "o": B["o"], "h": B["h"], "l": B["l"]}).groupby("d")
    dopen = g.o.transform("first").to_numpy()
    prng = pd.Series(day).map((g.h.max() - g.l.min()).shift()).to_numpy()
    up, dn = B["c"] > dopen + k * prng, B["c"] < dopen - k * prng
    first = lambda x: x & (pd.Series(x).groupby(day).cumsum().to_numpy() == 1)
    return first(up), first(dn)


def f_pullback(B):                                       # trend (EMA50 vs EMA200) + close back over/under the EMA20
    c = B["c"]
    e20, e50, e200 = ema(c, 20), ema(c, 50), ema(c, 200)
    return (e50 > e200) & (c > e200) & edge(c > e20), (e50 < e200) & (c < e200) & edge(c < e20)


SWING, SCALP = ("15m", "1h", "4h", "1d"), ("5m", "15m")
FAM = {  # name: (timeframes, parameter grid, signal fn); a new family or grid entry adds to N (the haircut)
    "ema_cross": (SWING, [dict(f=9, s=50), dict(f=21, s=100), dict(f=50, s=200)], f_ema_cross),
    "donchian": (SWING, [dict(n=20), dict(n=55)], f_donchian),
    "sr_bounce": (SWING, [dict(k=3), dict(k=6)], f_sr_bounce),
    "break_retest": (SWING, [dict(n=20), dict(n=50)], f_break_retest),
    "rsi2": (SWING, [dict(th=5), dict(th=10)], f_rsi2),
    "bb_fade": (SWING, [dict(k=2.0), dict(k=2.5)], f_bb_fade),
    "inside_bar": (SWING, [dict(trend=0), dict(trend=1)], f_inside_bar),
    "engulfing": (SWING, [dict(n=10), dict(n=20)], f_engulfing),
    "pin_bar": (SWING, [dict(n=10), dict(n=20)], f_pin_bar),
    "orb": (SCALP, [dict(start=0), dict(start=810)], f_orb),               # 00:00 UTC and the 13:30 UTC US open
    "vwap_revert": (SCALP, [dict(k=2.0), dict(k=3.0)], f_vwap_revert),
}
BROAD = {  # fair universe (top 30 by volume each month, delisted coins included); each also long-only
    "ema_cross": (("4h", "1d"), [dict(f=9, s=50), dict(f=21, s=100), dict(f=50, s=200)], f_ema_cross),
    "donchian": (("4h", "1d"), [dict(n=20), dict(n=55)], f_donchian),
    "sr_bounce": (("4h", "1d"), [dict(k=3), dict(k=6)], f_sr_bounce),
    "inside_bar": (("4h", "1d"), [dict(trend=1)], f_inside_bar),
    "tsmom": (("4h", "1d"), [dict(n=30), dict(n=90), dict(n=180)], f_tsmom),
    "tsmom_vote": (("4h", "1d"), [dict()], f_tsmom_vote),
    "pullback": (("4h", "1d"), [dict()], f_pullback),
    "vol_breakout": (("4h",), [dict(k=0.5), dict(k=0.8)], f_vol_breakout),
}
EXITS_BROAD = [(1.0, 1.5, 48), (2.0, 1.5, 48), (2.0, 3.0, 48), (2.0, None, 120), (3.0, None, 120)]  # None = trailing


# ---------- backtest ----------
def simulate(B, lg, sh, s_atr, t_r, hmax=H, detail=False):
    """Trades for one symbol: (entry times, R after costs). Entry at the next open; stop first if both touch.
    t_r None = trailing stop (s_atr x ATR behind the best price of the bars before), exit at the close of bar hmax.
    detail=True also returns {exit_t, side, cost_r} per trade (for tools/strategy_probe.py)."""
    o, h, l, c, atr = B["o"], B["h"], B["l"], B["c"], B["atr"]
    n, hm = len(c), hmax
    if n <= WARM + 2:
        return np.zeros(0, np.int64), np.zeros(0)
    o, h, l, c = (np.r_[x, np.full(hm, np.nan)] for x in (o, h, l, c))   # NaN after the last bar: a trade still
    Wo, Wh, Wl = swv(o[1:], hm), swv(h[1:], hm), swv(l[1:], hm)          # open there has no result yet (R NaN)
    idx_all, xb_all, r_all, sd_all, cr_all = [], [], [], [], []
    bar_days = float(np.median(np.diff(B["t"][:200]))) / DAY
    for sig, side in ((lg, 1), (sh, -1)):
        ok = np.zeros(n, bool)
        ok[WARM:n - 1] = True
        idx = np.flatnonzero(ok & sig & (atr > 0))
        if not len(idx):
            continue
        e, d = o[idx + 1], s_atr * atr[idx]
        rows = np.arange(len(idx))
        if t_r is None:                                  # trailing stop d behind the best price so far, no target
            ext = Wh[idx] if side > 0 else Wl[idx]
            best = (np.maximum if side > 0 else np.minimum).accumulate(ext, axis=1)
            best = np.concatenate([e[:, None], best[:, :-1]], axis=1)          # only bars before this one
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
        stop_px = np.fmin(stop, gap) if side > 0 else np.fmax(stop, gap)      # a gap through the stop fills worse
        x = np.where(s_hit, stop_px, np.where(t_hit, tgt, c[idx + 1 + first]))
        r = side * (x - e) / d - COST * e / d - FUND_DAY * (1 + first) * bar_days * e / d
        idx_all.append(idx); xb_all.append(idx + 1 + first); r_all.append(r)
        sd_all.append(np.full(len(idx), side)); cr_all.append(COST * e / d)
    if not idx_all:
        return (np.zeros(0, np.int64), np.zeros(0)) + (({},) if detail else ())
    idx, xb, r = np.concatenate(idx_all), np.concatenate(xb_all), np.concatenate(r_all)
    order = np.argsort(idx, kind="stable")
    keep, free = [], -1
    for k in order:                                      # one position per symbol: skip signals while in a trade
        if idx[k] >= free:
            keep.append(k); free = xb[k]
    keep = np.array(keep, int)
    keep = keep[np.isfinite(r[keep])]                    # drop trades still open (they blocked later signals)
    if detail:
        step = B["t"][1] - B["t"][0] if n > 1 else 0
        return B["t"][idx[keep] + 1], r[keep], dict(exit_t=B["t"][idx[keep] + 1] + (xb[keep] - idx[keep]) * step,
                                                    side=np.concatenate(sd_all)[keep], cost_r=np.concatenate(cr_all)[keep])
    return B["t"][idx[keep] + 1], r[keep]


def stats(T, R):
    if not len(R):
        return dict(n=0, mean=0.0, pf=0.0, t=0.0, sum=0.0)
    daily = pd.Series(R).groupby(T // DAY).sum().to_numpy()
    sd = daily.std(ddof=1) if len(daily) > 1 else 0.0
    neg = -R[R < 0].sum()
    return dict(n=int(len(R)), mean=round(float(R.mean()), 4), sum=round(float(R.sum()), 2),
                pf=round(float(R[R > 0].sum() / neg), 3) if neg > 0 else 99.0,
                t=round(float(daily.mean() / sd * math.sqrt(len(daily))), 2) if sd > 0 else 0.0)


def quarters_up(T, R):
    if len(R) < 4:
        return 0
    q = np.minimum((T - T.min()) * 4 // max(1, T.max() - T.min()), 3)
    return int(sum(R[q == i].sum() > 0 for i in range(4)))


def run(do_update=True):
    os.makedirs(DATA, exist_ok=True)
    t0 = time.time()
    if do_update:
        for sym in SYMS:
            for iv in SOURCES:
                try:
                    update(sym, iv)
                except Exception as e:                   # one bad symbol must not stop the lab
                    print("update failed", sym, iv, e, flush=True)
        err = _safe(update_broad)
        if err:
            print("broad update failed", err, flush=True)
    sp = os.path.join(HERE, "state.json")
    state = json.load(open(sp)) if os.path.exists(sp) else {"tested": [], "shadow": {}}
    tested, bars, res = set(state["tested"]), {}, {}
    now = int(time.time() * 1000)
    cut = now - 30 * DAY
    books = [("", SYMS, FAM, [(s, t, H) for s, t in EXITS], None)]
    if os.path.isdir(UDATA):
        members = universe()
        books.append(("top30|", sorted({s for v in members.values() for s in v}), BROAD, EXITS_BROAD, members))
    for prefix, syms, fams, exits, members in books:
        broad = members is not None
        for fam, (tfs, grid, fn) in fams.items():
            for tf in tfs:
                for p in grid:
                    sigs = []
                    for sym in syms:
                        if (prefix, sym, tf) not in bars:
                            B = load(sym, tf, broad)
                            if B is not None and broad:
                                B["inU"] = in_universe(B, sym, members)
                            bars[(prefix, sym, tf)] = B
                        B = bars[(prefix, sym, tf)]
                        if B is not None:
                            lg, sh = fn(B, **p)
                            sigs.append((B, lg & B["inU"], sh & B["inU"]) if broad else (B, lg, sh))
                    for side in (("both", "long") if broad else ("both",)):
                        for s_atr, t_r, hm in exits:
                            ex = (f"{side}|stop{s_atr}atr|{'trail' if t_r is None else f'tgt{t_r}R'}|max{hm}" if broad
                                  else f"stop{s_atr}atr|tgt{t_r}R")
                            vid = f"{prefix}{fam}|{','.join(f'{k}={v}' for k, v in p.items())}|{tf}|{ex}"
                            out = [simulate(B, lg, sh if side == "both" else np.zeros_like(sh), s_atr, t_r, hm)
                                   for B, lg, sh in sigs]
                            T = np.concatenate([x[0] for x in out]) if out else np.zeros(0, np.int64)
                            R = np.concatenate([x[1] for x in out]) if out else np.zeros(0)
                            res[vid] = (T, R)
                            tested.add(vid)
    N = SEED_TESTED + len(tested)
    hurdle = round(math.sqrt(2 * math.log(N)), 2)
    rows, passes = [], []
    for vid, (T, R) in res.items():
        hist, fresh = stats(T[T < cut], R[T < cut]), stats(T[T >= cut], R[T >= cut])
        qu = quarters_up(T[T < cut], R[T < cut])
        why = [w for w, bad in (("n<150", hist["n"] < 150), ("mean<0.10R", hist["mean"] < 0.10),
                                ("PF<1.2", hist["pf"] < 1.2), (f"t<{hurdle}", hist["t"] < hurdle),
                                ("quarters<3", qu < 3), ("last30d<0", fresh["sum"] < 0)) if bad]
        rows.append(dict(id=vid, hist=hist, last30d=fresh, quarters_up=qu, fails=why))
        if not why:
            passes.append(vid)
            state["shadow"].setdefault(vid, {"since": now, "status": "shadow"})
        elif hist["n"] >= 150 and hist["mean"] >= 0.10 and hist["pf"] >= 1.2 and qu >= 3 and hist["t"] >= 2.5:
            state["shadow"].setdefault(vid, {"since": now, "status": "watch"})   # near miss: paper-tracked only
    for vid, sh in state["shadow"].items():              # forward test: only trades entered after the pass
        T, R = res.get(vid, (np.zeros(0, np.int64), np.zeros(0)))
        fw = stats(T[T > sh["since"]], R[T > sh["since"]])
        sh["forward"] = fw
        if sh["status"] in ("shadow", "watch") and fw["n"] >= 30:      # a near miss must do better going forward
            m, pf = (0.05, 1.2) if sh["status"] == "shadow" else (0.10, 1.3)
            sh["status"] = "READY" if fw["mean"] >= m and fw["pf"] >= pf else "dropped"
    rows.sort(key=lambda r: -r["hist"]["t"])
    best = {}                                            # best variant of each family (rows are sorted by t)
    for r in rows:
        best.setdefault("|".join(r["id"].split("|")[:2 if r["id"].startswith("top30|") else 1]), r)
    last_bar = {f"{b}{s}_{tf}": int(B["t"][-1]) for (b, s, tf), B in bars.items() if B is not None and s == "BTCUSDT"}
    report = dict(run_utc=time.strftime("%Y-%m-%d %H:%M", time.gmtime()), minutes=round((time.time() - t0) / 60, 1),
                  variants_this_run=len(res), tested_ever=N, t_hurdle=hurdle, cost_round_trip=COST,
                  passes_today=passes, shadow=state["shadow"], top10=rows[:10], best_per_family=best, btc_last_bar_ms=last_bar,
                  families=list(FAM), fair_universe_families=list(BROAD))
    state["tested"] = sorted(tested)
    json.dump(state, open(sp, "w"), indent=1)
    json.dump(report, open(os.path.join(HERE, "report.json"), "w"), indent=1)
    ready = [v for v, s in state["shadow"].items() if s["status"] == "READY"]
    md = [f"# Strategy lab {report['run_utc']} UTC",
          f"{len(res)} variants: {len(SYMS)} fixed perps ({', '.join(FAM)}) + top-{TOP_N} fair universe "
          f"({', '.join(BROAD)}; long+short and long-only; fixed and trailing exits); {N} variants tested ever, so a pass needs "
          f"t >= {hurdle}. Costs {COST:.2%} round trip.",
          f"**Passes today: {len(passes)}** · in forward shadow: {sum(s['status'] == 'shadow' for s in state['shadow'].values())}"
          f" · near misses on paper watch: {sum(s['status'] == 'watch' for s in state['shadow'].values())}"
          f" · READY for owner review: {len(ready)}", ""]
    md += [f"- {s['status']}: {v} since {time.strftime('%d %b', time.gmtime(s['since'] / 1000))}, forward {s['forward']}"
           for v, s in state["shadow"].items() if s["status"] in ("shadow", "watch")]
    md += [f"- READY: {v} forward {state['shadow'][v]['forward']}" for v in ready]
    md += ["", "Closest 10 (history before the last 30 days):"]
    md += [f"- {r['id']}: n {r['hist']['n']}, {r['hist']['mean']:+.3f}R, PF {r['hist']['pf']}, t {r['hist']['t']}, "
           f"last 30d {r['last30d']['sum']:+.1f}R; fails: {', '.join(r['fails']) or 'none'}" for r in rows[:10]]
    md += ["", "Best of each style:"]
    md += [f"- {f}: {r['id'].split('|', 1)[1]}: n {r['hist']['n']}, {r['hist']['mean']:+.3f}R, PF {r['hist']['pf']}, "
           f"t {r['hist']['t']}" for f, r in best.items()]
    open(os.path.join(HERE, "report.md"), "w").write("\n".join(md) + "\n")
    print("\n".join(md[:3]), flush=True)


def selftest():
    n = 400
    B = {"o": np.full(n, 100.0), "h": np.full(n, 101.0), "l": np.full(n, 99.0), "c": np.full(n, 100.0),
         "t": np.arange(n, dtype=np.int64) * 3_600_000}
    B["h"][253] = 104.0                                  # long from bar 251 (signal 250) reaches target 103
    B["h"][302] = 102.5                                  # short from bar 301 (signal 300) hits stop 102
    B["atr"] = np.full(n, 2.0)
    lg, sh = np.zeros(n, bool), np.zeros(n, bool)
    lg[250] = sh[300] = True
    lg[252] = True                                       # inside the open long: must be skipped
    lg[397] = lg[398] = True                             # still open at the last bar: no result, blocks the next
    T, R = simulate(B, lg, sh, 1.0, 1.5)
    assert list(T // 3_600_000) == [251, 301], T
    assert np.allclose(R, [1.5 - 0.08 - 0.0003 * 3 / 24 * 50, -1.0 - 0.08 - 0.0003 * 2 / 24 * 50]), R
    C = {k: v.copy() for k, v in B.items()}              # trailing: highs 105/108/110, then a dip to 107.5
    for i, (o_, h_, l_, c_) in zip(range(322, 326), [(101, 105, 100, 104), (104, 108, 103.5, 107), (107, 110, 106.5, 109),
                                                     (109, 109.5, 107.5, 108)]):
        C["o"][i], C["h"][i], C["l"][i], C["c"][i] = o_, h_, l_, c_
    tl = np.zeros(n, bool)
    tl[320] = True
    T, R = simulate(C, tl, np.zeros(n, bool), 1.0, None, 120)
    assert list(T // 3_600_000) == [321] and np.allclose(R, [(108 - 100) / 2 - 0.08 - 0.0003 * 5 / 24 * 50]), (T, R)   # stop 110-2, open 109
    assert quarters_up(np.array([0, 1, 2, 3]), np.array([1.0, 1.0, -1.0, 1.0])) == 3
    print("selftest OK")


if __name__ == "__main__":
    selftest() if "--selftest" in sys.argv else run(do_update="--no-update" not in sys.argv)
