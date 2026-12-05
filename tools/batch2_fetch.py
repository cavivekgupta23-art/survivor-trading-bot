#!/usr/bin/env python3
"""batch2_fetch.py: data fetch for setups batch 2 (owner 17 Oct 2026: "Check for more trading setups").

Runs on the lab VM only (survivor-lab, /opt/lab/research/batch2). Public data only: data.binance.vision archives, every
file verified against its .CHECKSUM (sha256), plus, for the current month's funding only, Binance public REST through
the lab's BinanceGuard (strategy_lab.get). No keys, no account calls, no orders, nothing written outside --base.

FREEZE RULE. This script computes NO signal and NO outcome. The only price-based selections are the two the batch-2 task
states: (a) the universe = every USDT-M perp ever in the point-in-time top 150 by prior-30-day mean quote volume
(monthly ranks from regimes/daily.npz), and (b) stage 1b: which daily metrics files to download (days within +-4 days
of a 4h bar whose close is >= 1.30x the close 18 bars earlier, ranks 29-150), a loose superset for B05-A2. The log only
reports file counts, sizes and data coverage.

Stages (`all` runs them in this order; each one is idempotent and resumable: a re-run skips every file the manifest
holds as verified, so a killed run just restarts with the same command):
  universe  monthly PIT ranks from daily.npz (4 eligibility variants; union of each month's top 150), exclusions
  listing   S3 listing of um/monthly/klines/{SYM}/1d/ per universe symbol -> archive months per symbol
  first1d   stage (4): the first archive 1d monthly file per symbol -> listing.csv first_bar_ms (listing age, R2)
  klines    stage (1): um klines 1h + 4h (all 12 columns): monthly 2022-01..month_end + daily files after month_end
  funding   stage (3): um monthly fundingRate 2022-01..month_end, REST for later settlements, merged funding store
  premium   stage (2): um premiumIndexKlines 1h + 4h, the same files as klines
  metrics   stage (1b, last): um daily metrics on the days selected from the 4h klines
  readme    inventory.csv + README.md
Lab use:
  cd /opt/lab/research/batch2 && nohup nice -n 10 /opt/lab/venv/bin/python -u batch2_fetch.py all >/dev/null 2>>data/fetch.err &
  /opt/lab/venv/bin/python batch2_fetch.py status      # progress from the manifest (read-only)
  /opt/lab/venv/bin/python batch2_fetch.py selftest    # synthetic-data checks only (no network, no real data)
Politeness: 8 download threads (about 10 files/s, < 1 MB/s); no new downloads 00:20-01:10 UTC (06:00 IST strategy_lab cron) or at minutes :31-:35
(paper_runner :33); the process should run under nice -n 10; it stops itself below 4 GB free disk.
"""
import os, io, re, sys, json, time, html, shutil, sqlite3, zipfile, hashlib, argparse, logging, threading, urllib.parse
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import numpy as np
import pandas as pd

DAY_MS = 86_400_000
H_MS = 3_600_000
HERE = os.path.dirname(os.path.abspath(__file__))
REG = "/opt/lab/research/regimes"
NPZ = os.path.join(REG, "daily.npz")                       # 1d O/H/L/C/QV panel of the USDT-M perps (lab, frozen input)
FPKL = os.path.join(REG, "funding.pkl")                    # per-settlement funding (symbol, ts ms, rate)
LAB_FUND = "/opt/lab/data/funding/um"                      # archive fundingRate CSVs, {SYM}/{SYM}-fundingRate-YYYY-MM.csv
XINFO = "/opt/lab/research/events/meta/fapi_exchangeInfo_20261008.json"   # underlyingType per symbol (TradFi/index)
STRATLAB = "/opt/lab/strategy_lab"                         # BinanceGuard lives in strategy_lab.get
DBV = "https://data.binance.vision/"
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
UM = "data/futures/um/"
MONTH0 = "2022-01"                                         # first month of every series and of the universe ranks
TOPN = 150
VARIANTS = ("v1", "v2", "v3", "v4")
R1B_LO, R1B_HI = 29, 150     # stage 1b: overall ranks 29-150 contain the ex-BTC/ETH ranks 29-148 and the overall 31-150
RALLY, RALLY_BARS, PAD_DAYS = 1.30, 18, 4
METRICS_FROM = "2021-12-01"                                # metrics archive starts 2021-12-01 for every symbol but BTC
THREADS = 8
MIN_FREE_GB = 4.0
# exact base assets left out besides exchangeInfo's non-COIN types (delisted symbols are not in the 8 Oct snapshot)
STABLE_FIAT = {"USDC", "FDUSD", "TUSD", "USDP", "BUSD", "USDE", "USD1", "DAI", "USDS", "PYUSD", "RLUSD", "USDD", "UST",
               "XUSD", "BFUSD", "EUR", "EURI", "AEUR", "GBP", "AUD", "JPY", "TRY", "BRL", "BIDR", "IDRT", "UAH", "NGN",
               "RUB", "ZAR", "USDBRL"}
INDEX_PERPS = {"DEFI", "BTCDOM", "ALL", "FOOTBALL", "BLUEBIRD", "DOTECO"}
TRADFI = {"XAU", "XAG", "XPT", "XPD", "PAXG", "XAUT", "COPPER", "NATGAS", "CL", "BZ", "TSLA", "MSTR", "COIN", "HOOD",
          "NVDA", "AAPL", "AMZN", "GOOGL", "META", "MSFT", "SPY", "QQQ", "CRCL"}
KCOLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "count",
         "taker_buy_volume", "taker_buy_quote_volume", "ignore"]
MCOLS = ["sum_open_interest", "sum_open_interest_value", "count_toptrader_long_short_ratio",
         "sum_toptrader_long_short_ratio", "count_long_short_ratio", "sum_taker_long_short_vol_ratio"]
# dataset label -> (archive path template, interval) ; {p} = YYYY-MM (monthly) or YYYY-MM-DD (daily)
DS = {
    "k1h": ("klines/{s}/1h/{s}-1h-{p}.zip", "1h"),
    "k4h": ("klines/{s}/4h/{s}-4h-{p}.zip", "4h"),
    "p1h": ("premiumIndexKlines/{s}/1h/{s}-1h-{p}.zip", "1h"),
    "p4h": ("premiumIndexKlines/{s}/4h/{s}-4h-{p}.zip", "4h"),
    "k1d": ("klines/{s}/1d/{s}-1d-{p}.zip", "1d"),
    "fund": ("fundingRate/{s}/{s}-fundingRate-{p}.zip", None),
    "met": ("metrics/{s}/{s}-metrics-{p}.zip", None),
}
OUTDIR = {"k1h": "klines_1h", "k4h": "klines_4h", "p1h": "premium_1h", "p4h": "premium_4h", "met": "metrics"}
STEP = {"1h": H_MS, "4h": 4 * H_MS, "1d": DAY_MS}

log = logging.getLogger("batch2")
_tls = threading.local()
NOQUIET = False
P = {}            # paths, set by set_paths()


# ---------------------------------------------------------------- paths, log, config
def set_paths(base):
    d = os.path.join(base, "data")
    P.update(base=base, data=d, raw=os.path.join(d, "raw"), uni=os.path.join(d, "universe"),
             fund=os.path.join(d, "funding"), manifest=os.path.join(d, "manifest.sqlite"),
             config=os.path.join(d, "config.json"), log=os.path.join(d, "fetch.log"),
             listing=os.path.join(d, "listing.csv"), mdays=os.path.join(d, "metrics_days.csv"),
             inv=os.path.join(d, "inventory.csv"), readme=os.path.join(d, "README.md"))
    for k in ("data", "raw", "uni", "fund"):
        os.makedirs(P[k], exist_ok=True)
    for k in OUTDIR.values():
        os.makedirs(os.path.join(d, k), exist_ok=True)


def setup_log(to_stdout=True):
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)sZ %(message)s", "%Y-%m-%d %H:%M:%S")
    fmt.converter = time.gmtime
    fh = logging.FileHandler(P["log"], encoding="utf-8")
    fh.setFormatter(fmt)
    log.addHandler(fh)
    if to_stdout:
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        log.addHandler(sh)
    sys.excepthook = lambda t, v, tb: log.error("UNCAUGHT", exc_info=(t, v, tb))


def take_lock():
    import fcntl
    f = open(os.path.join(P["data"], ".fetch.lock"), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("another batch2_fetch.py is running (data/.fetch.lock held)")
    return f


def load_cfg():
    if os.path.exists(P["config"]):
        with open(P["config"], encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_cfg(cfg):
    tmp = P["config"] + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=1, sort_keys=True)
    os.replace(tmp, P["config"])


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def day_str(d):
    return time.strftime("%Y-%m-%d", time.gmtime(int(d) * 86400))


def month_list(a, b):
    return [str(p) for p in pd.period_range(a, b, freq="M")] if a <= b else []


def disk_check():
    free = shutil.disk_usage(P["data"]).free / 1e9
    if free < MIN_FREE_GB:
        log.error(f"STOP: only {free:.1f} GB free on the lab disk (< {MIN_FREE_GB} GB)")
        sys.exit(3)
    return free


def in_quiet(t=None):
    g = time.gmtime(time.time() if t is None else t)
    m = g.tm_hour * 60 + g.tm_min
    return (20 <= m < 70) or (31 <= g.tm_min <= 35)        # 05:50-06:40 IST (strategy_lab 06:00) ; :31-:35 (paper_runner :33)


def wait_quiet():
    said = False
    while not NOQUIET and in_quiet():
        if not said:
            log.info("quiet window (strategy_lab 06:00 IST / paper_runner :33): no new requests until it ends")
            said = True
        time.sleep(15)


# ---------------------------------------------------------------- HTTP (data.binance.vision + S3 listing)
def sess():
    s = getattr(_tls, "s", None)
    if s is None:
        import requests
        s = requests.Session()
        s.headers["User-Agent"] = "survivor-lab batch2 (research, public data)"
        _tls.s = s
    return s


def url_of(key):
    return DBV + urllib.parse.quote(key, safe="/-_.")


def http_get(url, tries=5):
    """(200, bytes) | (404, None) | (-1, reason) after `tries` attempts with backoff"""
    last = ""
    for k in range(tries):
        try:
            r = sess().get(url, timeout=60)
            if r.status_code == 200:
                return 200, r.content
            if r.status_code == 404:
                return 404, None
            last = f"HTTP {r.status_code}"
        except Exception as e:                                       # network error: back off and retry
            last = repr(e)[:160]
        time.sleep(min(60, 2 ** (k + 1)))
    return -1, last


def s3_list(prefix, marker=""):
    """all keys and common prefixes under prefix (delimiter '/'), following the v1 marker pagination"""
    keys, prefixes = [], []
    while True:
        for k in range(6):
            try:
                r = sess().get(S3, params={"delimiter": "/", "prefix": prefix, "marker": marker}, timeout=60)
                r.raise_for_status()
                break
            except Exception:
                if k == 5:
                    raise
                time.sleep(2 ** (k + 1))
        t = r.text
        ks = [html.unescape(x) for x in re.findall(r"<Key>([^<]+)</Key>", t)]
        ps = [html.unescape(x) for x in re.findall(r"<CommonPrefixes><Prefix>([^<]+)</Prefix></CommonPrefixes>", t)]
        keys += ks
        prefixes += ps
        if "<IsTruncated>true</IsTruncated>" in t and (ks or ps):
            nm = re.findall(r"<NextMarker>([^<]+)</NextMarker>", t)
            marker = html.unescape(nm[0]) if nm else max(ks + ps)
        else:
            return keys, prefixes


def checksum_of(ck_bytes):
    """the sha256 in a .CHECKSUM file ('<hex>  <filename>')"""
    tok = ck_bytes.decode("ascii", "replace").split()
    return tok[0].strip().lower() if tok else ""


def fetch_one(job):
    """download one archive zip, verify it against its .CHECKSUM, store zip + .CHECKSUM under data/raw"""
    ds, sym, period, key = job
    path = raw_path(key)
    url = url_of(key)
    code, c = http_get(url)
    if code == 404:
        return job, "missing", 0, ""
    if code != 200:
        return job, "error", 0, str(c)
    code2, ck = http_get(url + ".CHECKSUM")
    got = hashlib.sha256(c).hexdigest()
    if code2 == 200:
        want = checksum_of(ck)
        if got != want:
            code, c = http_get(url)                                  # one fresh download before giving up
            got = hashlib.sha256(c).hexdigest() if code == 200 else ""
            if got != want:
                return job, "bad", 0, f"sha256 {got[:12]} != CHECKSUM {want[:12]}"
        status = "ok"
    elif code2 == 404:
        status = "ok_nock"                                           # kept, flagged: the archive has no CHECKSUM for it
    else:
        return job, "error", 0, "CHECKSUM fetch failed: " + str(ck)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp{threading.get_ident()}"
    with open(tmp, "wb") as f:
        f.write(c)
    os.replace(tmp, path)
    if code2 == 200:
        with open(tmp, "wb") as f:
            f.write(ck)
        os.replace(tmp, path + ".CHECKSUM")
    return job, status, len(c), got


def raw_path(key):
    return os.path.join(P["raw"], key[len(UM):])


def key_of(ds, sym, period):
    tpl = DS[ds][0]
    freq = "daily" if len(period) == 10 else "monthly"
    return f"{UM}{freq}/" + tpl.format(s=sym, p=period)


# ---------------------------------------------------------------- manifest (sqlite; only the main thread writes)
class Manifest:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS files (key TEXT PRIMARY KEY, ds TEXT, sym TEXT, period TEXT, "
                        "status TEXT, bytes INTEGER, sha256 TEXT, note TEXT, t REAL)")
        self.db.execute("CREATE INDEX IF NOT EXISTS files_ds_sym ON files (ds, sym)")
        self.db.commit()

    def status_map(self, ds):
        return {k: (s, b) for k, s, b in self.db.execute("SELECT key, status, bytes FROM files WHERE ds=?", (ds,))}

    def put(self, job, status, nbytes, info):
        ds, sym, period, key = job
        sha = info if status in ("ok", "ok_nock") else ""
        note = "" if status in ("ok", "ok_nock") else info
        self.db.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?,?,?,?,?)",
                        (key, ds, sym, period, status, nbytes, sha, note, time.time()))

    def ok_files(self, ds, sym):
        return list(self.db.execute("SELECT key, period, bytes FROM files WHERE ds=? AND sym=? AND status IN ('ok','ok_nock') "
                                    "ORDER BY period", (ds, sym)))

    def counts(self):
        return list(self.db.execute("SELECT ds, status, COUNT(*), COALESCE(SUM(bytes),0) FROM files GROUP BY ds, status "
                                    "ORDER BY ds, status"))

    def commit(self):
        self.db.commit()


class Progress:
    """per-stage counters; logs every 60 s with rate and ETA (this stage, and every planned stage still to run)"""
    def __init__(self, name, total, later=0):
        self.name, self.total, self.later = name, total, later
        self.n, self.bytes, self.c, self.t0, self.tlog = 0, 0, {}, time.time(), time.time()

    def add(self, status, nbytes):
        self.n += 1
        self.bytes += nbytes
        self.c[status] = self.c.get(status, 0) + 1
        if time.time() - self.tlog >= 60:
            self.show()

    def show(self, final=False):
        self.tlog = time.time()
        el = max(1e-6, time.time() - self.t0)
        rate = self.n / el
        eta = (self.total - self.n) / rate if rate > 0 else float("nan")
        eta_all = (self.total - self.n + self.later) / rate if rate > 0 else float("nan")
        cs = ", ".join(f"{k} {v}" for k, v in sorted(self.c.items()))
        free = disk_check()
        log.info(f"[{self.name}] {'DONE ' if final else ''}{self.n}/{self.total} ({cs}) {self.bytes / 1e6:.1f} MB, "
                 f"{rate:.2f} files/s, stage ETA {eta / 60:.0f} min, ETA incl. later planned stages "
                 f"{eta_all / 3600:.1f} h, disk free {free:.1f} GB")


def run_jobs(man, name, jobs, later=0):
    """download every job not yet verified; 'missing' (404) archive files are not asked again"""
    todo, skipped = [], 0
    smaps = {}
    for job in jobs:
        ds, _, _, key = job
        if ds not in smaps:
            smaps[ds] = man.status_map(ds)
        sm = smaps[ds]
        st = sm.get(key)
        if st and st[0] == "missing":
            skipped += 1
            continue
        if st and st[0] in ("ok", "ok_nock"):
            p = raw_path(key)
            if os.path.exists(p) and os.path.getsize(p) == st[1]:
                skipped += 1
                continue
        todo.append(job)
    log.info(f"[{name}] {len(jobs)} files planned, {skipped} already done, {len(todo)} to fetch")
    pr = Progress(name, len(todo), later)
    if not todo:
        return pr
    it = iter(todo)
    pending = set()
    last_commit = time.time()
    with ThreadPoolExecutor(THREADS) as ex:
        while True:
            while len(pending) < THREADS * 3:
                job = next(it, None)
                if job is None:
                    break
                wait_quiet()
                pending.add(ex.submit(fetch_one, job))
            if not pending:
                break
            done, pending = wait(pending, return_when=FIRST_COMPLETED)
            for f in done:
                job, status, nbytes, info = f.result()
                man.put(job, status, nbytes, info)
                if status in ("bad", "error"):
                    log.warning(f"[{name}] {status}: {job[3]} {info}")
                pr.add(status, nbytes)
            if time.time() - last_commit > 5:
                man.commit()
                last_commit = time.time()
    man.commit()
    pr.show(final=True)
    return pr


# ---------------------------------------------------------------- parsers (pure; covered by selftest)
def zip_member(path_or_bytes):
    src = io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, (bytes, bytearray)) else path_or_bytes
    with zipfile.ZipFile(src) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".csv")] or z.namelist()
        return z.read(names[0])


def _has_header(raw):
    first = raw.lstrip()[:1]
    return not (first.isdigit() or first == b"-")


def to_ms(v):
    """int64 ms; values >= 1e15 are microseconds (spot files from 2025-01 use them; um files should not)"""
    v = pd.to_numeric(pd.Series(v), errors="coerce").astype("float64").values
    v = np.where(v >= 1e15, np.floor(v / 1000.0), v)
    return v.astype(np.int64)


def parse_klines(raw):
    """all 12 kline columns; open_time / close_time in ms UTC; the archive's bar OPEN time is the key"""
    if not raw.strip():
        return pd.DataFrame(columns=KCOLS)
    df = pd.read_csv(io.BytesIO(raw), header=0 if _has_header(raw) else None)
    if df.shape[1] < 12:
        raise ValueError(f"kline file has {df.shape[1]} columns, expected 12")
    df = df.iloc[:, :12].copy()
    df.columns = KCOLS
    out = pd.DataFrame({"open_time": to_ms(df.open_time)})
    for c in ("open", "high", "low", "close", "volume"):
        out[c] = pd.to_numeric(df[c], errors="coerce").astype("float64").values
    out["close_time"] = to_ms(df.close_time)
    for c in ("quote_volume",):
        out[c] = pd.to_numeric(df[c], errors="coerce").astype("float64").values
    out["count"] = pd.to_numeric(df["count"], errors="coerce").fillna(-1).astype(np.int64).values
    for c in ("taker_buy_volume", "taker_buy_quote_volume", "ignore"):
        out[c] = pd.to_numeric(df[c], errors="coerce").astype("float64").values
    return out


def parse_funding(raw):
    """archive fundingRate CSV -> calc_time_ms, interval_h (NaN when the file has no such column), rate"""
    if not raw.strip():
        return pd.DataFrame(columns=["calc_time_ms", "interval_h", "rate"])
    if _has_header(raw):
        df = pd.read_csv(io.BytesIO(raw))
        cols = {c.strip().lower(): c for c in df.columns}
        ct = df[cols.get("calc_time", df.columns[0])]
        rt = df[cols.get("last_funding_rate", df.columns[-1])]
        iv = df[cols["funding_interval_hours"]] if "funding_interval_hours" in cols else np.nan
    else:
        df = pd.read_csv(io.BytesIO(raw), header=None)
        ct, rt = df.iloc[:, 0], df.iloc[:, -1]
        iv = df.iloc[:, 1] if df.shape[1] >= 3 else np.nan
    return pd.DataFrame({"calc_time_ms": to_ms(ct),
                         "interval_h": pd.to_numeric(pd.Series(iv, index=df.index), errors="coerce").astype(float).values,
                         "rate": pd.to_numeric(rt, errors="coerce").astype(float).values})


def parse_metrics(raw):
    """daily metrics CSV -> create_time_ms exactly as stamped (UTC, NOT shifted) + the 6 value columns"""
    if not raw.strip():
        return pd.DataFrame(columns=["create_time_ms"] + MCOLS)
    df = pd.read_csv(io.BytesIO(raw))
    ct = df["create_time"]
    if pd.api.types.is_numeric_dtype(ct):
        ms = to_ms(ct)
    else:
        ms = pd.to_datetime(ct, utc=True, format="mixed").dt.as_unit("ms").astype("int64").values
    out = pd.DataFrame({"create_time_ms": ms})
    for c in MCOLS:
        out[c] = pd.to_numeric(df[c], errors="coerce").astype(float).values if c in df else np.nan
    return out


# ---------------------------------------------------------------- universe (PIT ranks from daily.npz)
def load_xinfo():
    try:
        with open(XINFO, encoding="utf-8") as f:
            js = json.load(f)
        return {s["symbol"]: s for s in (js["symbols"] if isinstance(js, dict) else js)}
    except (OSError, ValueError, KeyError) as e:
        log.warning(f"exchangeInfo snapshot unreadable ({e!r}): TradFi/index exclusion falls back to the name lists")
        return {}


def exclusion_reason(sym, xi):
    if not sym.endswith("USDT"):
        return "not a USDT perp"
    base = sym[:-4]
    if base in STABLE_FIAT:
        return "stablecoin / fiat"
    if base in INDEX_PERPS:
        return "index perp"
    if base in TRADFI:
        return "TradFi (name list)"
    x = xi.get(sym)
    if x is not None:
        ut, ct = x.get("underlyingType"), x.get("contractType")
        sub = [str(t) for t in (x.get("underlyingSubType") or [])]
        if ut != "COIN" or ct != "PERPETUAL" or any(t in ("TradFi", "Index", "Pre-IPO") for t in sub):
            return f"exchangeInfo {ut}/{ct}/{'+'.join(sub)}"
    return None


def stable_like(c):
    c = c[np.isfinite(c) & (c > 0)]
    if len(c) < 60:
        return None
    med = float(np.median(c))
    lo, hi = np.percentile(c, [1, 99])
    if 0.95 <= med <= 1.05 and hi / lo < 1.15:
        return f"stable-like price (median {med:.4f}, p99/p1 {hi / lo:.3f})"
    return None


def month_scores(QV, C, first, d, cols):
    """30-day mean quote volume over rows d-30..d-1 (data through the prior day) for the columns `cols`, 4 variants:
       v1 mean of the available days (>= 1)      the most inclusive (new listings rank at once)
       v2 all 30 days present                    swing_lab.ranking() style
       v3 >= 20 days, >= 60 days since first bar, a bar on day d-1   regime_data.top_members() style
       v4 sum of the 30 days / 30 (missing = 0)
       -inf = not ranked. QV <= 0 everywhere (flat filler bars of delisted perps) is not ranked either."""
    q = QV[d - 30:d][:, cols]
    fin = np.isfinite(q)
    cnt = fin.sum(0)
    s = np.where(fin, q, 0.0).sum(0)
    mean = np.where(cnt > 0, s / np.maximum(cnt, 1), -np.inf)
    ok_pos = s > 0
    out = {}
    out["v1"] = np.where((cnt >= 1) & ok_pos, mean, -np.inf)
    out["v2"] = np.where((cnt == 30) & ok_pos, mean, -np.inf)
    live = np.isfinite(C[d - 1, cols])
    out["v3"] = np.where((cnt >= 20) & ((d - first[cols]) >= 60) & live & ok_pos, mean, -np.inf)
    out["v4"] = np.where((cnt >= 1) & ok_pos, s / 30.0, -np.inf)
    return out


def ranks_of(score):
    """1-based rank by descending score (ties: column order, stable); 0 = not ranked"""
    order = np.argsort(-score, kind="stable")
    rk = np.zeros(len(score), np.int64)
    valid = np.isfinite(score[order])
    rk[order[valid]] = np.arange(1, valid.sum() + 1)
    return rk


def stage_universe(cfg):
    z = np.load(NPZ, allow_pickle=False)
    dnum = (z["days"] // (DAY_MS * 10**6)).astype(np.int64)
    syms = [str(s) for s in z["syms"]]
    QV, C, first = z["QV"], z["C"], z["first"].astype(np.int64)
    xi = load_xinfo()
    excl = {}
    for j, s in enumerate(syms):
        r = exclusion_reason(s, xi) or stable_like(C[:, j])
        if r:
            excl[s] = r
    cols = np.array([j for j, s in enumerate(syms) if s not in excl])
    last_day = int(dnum[-1])
    months = []
    for m in month_list(MONTH0, pd.Timestamp(day_str(last_day)).strftime("%Y-%m")):
        d0 = int(pd.Timestamp(m + "-01").value // (DAY_MS * 10**6))
        if d0 - 1 <= last_day:
            months.append((m, d0))
    rows = []
    for m, d0 in months:
        d = int(np.searchsorted(dnum, d0))
        if d >= len(dnum) or dnum[d] != d0 or d < 30:
            raise RuntimeError(f"daily.npz has no row for {m}-01 (or < 30 prior rows)")
        sc = month_scores(QV, C, first, d, cols)
        rk = {v: ranks_of(sc[v]) for v in VARIANTS}
        keep = np.zeros(len(cols), bool)
        for v in VARIANTS:
            keep |= (rk[v] >= 1) & (rk[v] <= 300)
        for i in np.flatnonzero(keep):
            row = {"month": m, "symbol": syms[cols[i]]}
            for v in VARIANTS:
                row[f"rank_{v}"] = int(rk[v][i])
                row[f"qv30_{v}"] = float(sc[v][i]) if np.isfinite(sc[v][i]) else np.nan
            rows.append(row)
    R = pd.DataFrame(rows)
    rcols = [f"rank_{v}" for v in VARIANTS]
    rr = R[rcols].replace(0, 10**6)
    R["rank_best"] = rr.min(axis=1)
    R["in_top150"] = R.rank_best <= TOPN
    R.to_csv(os.path.join(P["uni"], "ranks_monthly.csv"), index=False)
    T = R[R.in_top150]
    per_var = {v: set(R.loc[(R[f"rank_{v}"] >= 1) & (R[f"rank_{v}"] <= TOPN), "symbol"]) for v in VARIANTS}
    uni = sorted(set(T.symbol))
    # crypto perps in the archive that daily.npz lacks (its builder drops every base starting with an EXCLUDE prefix,
    # e.g. AUDIOUSDT): fetched as flagged supplements when the archive has 1d files from 2022-01 on (never ranked here)
    _, pre = s3_list(UM + "monthly/klines/")
    arch = sorted({p.rstrip("/").split("/")[-1] for p in pre})
    sup = []
    for s in arch:
        if s in syms or exclusion_reason(s, xi):
            continue
        keys, _ = s3_list(f"{UM}monthly/klines/{s}/1d/")
        ms = sorted(re.findall(r"-(\d{4}-\d{2})\.zip$", k)[0] for k in keys if re.search(r"-\d{4}-\d{2}\.zip$", k))
        if ms and ms[-1] >= MONTH0:
            sup.append(s)
    U = []
    for s in uni + sup:
        t = T[T.symbol == s]
        x = xi.get(s, {})
        j = syms.index(s) if s in syms else None
        live_qv = np.flatnonzero(np.isfinite(QV[:, j]) & (QV[:, j] > 0)) if j is not None else []
        rs = R.loc[R.symbol == s, [f"rank_{v}" for v in VARIANTS]].values
        mid = np.flatnonzero(((rs >= R1B_LO) & (rs <= TOPN)).any(axis=1))
        U.append(dict(symbol=s, base=s[:-4], in_daily_npz=int(j is not None), supplement=int(s in sup),
                      first_month_top150=t.month.min() if len(t) else "", last_month_top150=t.month.max() if len(t) else "",
                      n_months_top150=int(len(t)), best_rank=int(t.rank_best.min()) if len(t) else 0,
                      n_months_rank29_150=int(len(mid)),
                      variants=",".join(v for v in VARIANTS if s in per_var[v]),
                      npz_first_day=day_str(dnum[live_qv[0]]) if len(live_qv) else "",
                      npz_last_live_day=day_str(dnum[live_qv[-1]]) if len(live_qv) else "",
                      xinfo_status=x.get("status", "absent"), xinfo_onboard_ms=int(x.get("onboardDate") or 0),
                      xinfo_subtype="+".join(str(t) for t in (x.get("underlyingSubType") or []))))
    U = pd.DataFrame(U)
    U.to_csv(os.path.join(P["uni"], "universe.csv"), index=False)
    pd.DataFrame(sorted(excl.items()), columns=["symbol", "reason"]).to_csv(os.path.join(P["uni"], "exclusions.csv"),
                                                                            index=False)
    cfg["universe"] = dict(n=len(U), n_ranked=len(uni), supplements=sup,
                           per_variant={v: len(per_var[v]) for v in VARIANTS}, months=[months[0][0], months[-1][0]],
                           n_excluded=len(excl), npz_last_day=day_str(last_day),
                           npz_sha256=sha256_file(NPZ), xinfo=os.path.basename(XINFO),
                           universe_sha256=sha256_file(os.path.join(P["uni"], "universe.csv")))
    save_cfg(cfg)
    log.info(f"universe: {len(uni)} perps ever in a monthly PIT top {TOPN} ({months[0][0]}..{months[-1][0]}, union of "
             f"variants {cfg['universe']['per_variant']}), {len(excl)} daily.npz symbols excluded "
             f"(stablecoin/fiat, TradFi, index), supplements not in daily.npz: {sup}")
    return U


# ---------------------------------------------------------------- data end + archive listing
def find_ends(cfg):
    if cfg.get("data_end") and cfg.get("month_end"):
        return
    keys, _ = s3_list(f"{UM}monthly/klines/BTCUSDT/1h/")
    month_end = max(re.findall(r"-(\d{4}-\d{2})\.zip$", k)[0] for k in keys if re.search(r"-\d{4}-\d{2}\.zip$", k))
    nxt = (pd.Period(month_end, "M") + 1).strftime("%Y-%m")
    pre = f"{UM}daily/klines/BTCUSDT/1h/"
    keys, _ = s3_list(pre, marker=f"{pre}BTCUSDT-1h-{month_end}-31.zip.CHECKSUM")
    days = sorted(re.findall(r"-(\d{4}-\d{2}-\d{2})\.zip$", k)[0] for k in keys if re.search(r"-\d{4}-\d{2}-\d{2}\.zip$", k))
    days = [d for d in days if d >= nxt + "-01"]
    cfg["month_end"] = month_end
    cfg["daily_from"] = nxt + "-01"
    cfg["data_end"] = days[-1] if days else (pd.Period(nxt, "M").start_time - pd.Timedelta(days=1)).strftime("%Y-%m-%d")
    cfg["frozen_utc"] = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
    save_cfg(cfg)
    log.info(f"archive ends frozen: monthly files through {month_end}, daily files {cfg['daily_from']}..{cfg['data_end']}")


def stage_listing(cfg, U):
    if os.path.exists(P["listing"]):
        L = pd.read_csv(P["listing"], keep_default_na=False)
        if set(L.symbol) >= set(U.symbol):
            return L
    def one(s):
        wait_quiet()
        keys, _ = s3_list(f"{UM}monthly/klines/{s}/1d/")
        ms = sorted(re.findall(r"-(\d{4}-\d{2})\.zip$", k)[0] for k in keys if re.search(r"-\d{4}-\d{2}\.zip$", k))
        return s, ms
    rows = []
    with ThreadPoolExecutor(THREADS) as ex:
        for s, ms in ex.map(one, list(U.symbol)):
            gaps = [m for m in month_list(ms[0], ms[-1]) if m not in set(ms)] if ms else []
            rows.append(dict(symbol=s, first_month_1d=ms[0] if ms else "", last_month_1d=ms[-1] if ms else "",
                             n_months_1d=len(ms), gap_months_1d=" ".join(gaps), months_1d=" ".join(ms)))
    L = pd.DataFrame(rows).sort_values("symbol").reset_index(drop=True)
    L.to_csv(P["listing"], index=False)
    log.info(f"listing: {len(L)} symbols, {int((L.n_months_1d == 0).sum())} without any 1d monthly file, "
             f"{int((L.gap_months_1d != '').sum())} with month gaps (relists / pauses), "
             f"{int((L.last_month_1d >= cfg['month_end']).sum())} alive through {cfg['month_end']}")
    return L


def series_periods(cfg, row):
    """monthly periods MONTH0..month_end where the symbol has 1d archive months (all of them when it has none listed),
    plus the daily files after month_end for symbols alive through month_end"""
    ms = row.months_1d.split() if row.months_1d else month_list(MONTH0, cfg["month_end"])
    ps = [m for m in ms if MONTH0 <= m <= cfg["month_end"]]
    if (row.last_month_1d or "") >= cfg["month_end"] or not row.months_1d:
        ps += [d.strftime("%Y-%m-%d") for d in pd.date_range(cfg["daily_from"], cfg["data_end"])]
    return ps


def jobs_for(cfg, L, dss):
    jobs = []
    for row in L.itertuples():
        for p in series_periods(cfg, row):
            for ds in dss:
                if ds == "fund" and len(p) == 10:
                    continue                                          # fundingRate has monthly files only
                jobs.append((ds, row.symbol, p, key_of(ds, row.symbol, p)))
    return jobs


# ---------------------------------------------------------------- stage 4: first archive 1d month (listing age)
def stage_first1d(man, cfg, L):
    jobs = [("k1d", r.symbol, r.first_month_1d, key_of("k1d", r.symbol, r.first_month_1d))
            for r in L.itertuples() if r.first_month_1d]
    run_jobs(man, "first1d", jobs)
    fb = {}
    for ds, s, p, key in jobs:
        rp = raw_path(key)
        if os.path.exists(rp):
            try:
                k = parse_klines(zip_member(rp))
                fb[s] = int(k.open_time.min()) if len(k) else 0
            except Exception as e:
                log.warning(f"first1d: {s} {p} unreadable: {e!r}")
    L["first_bar_ms"] = [fb.get(s, 0) for s in L.symbol]
    L["first_bar_day"] = [day_str(v // DAY_MS) if v else "" for v in L.first_bar_ms]
    L.to_csv(P["listing"], index=False)
    log.info(f"first1d: first archive 1d bar known for {sum(1 for v in fb.values() if v)} of {len(L)} symbols")
    return L


# ---------------------------------------------------------------- build per-symbol parquet
def build_series(man, ds, sym, parse=parse_klines, key="open_time", step=None):
    """parse every verified zip of (ds, sym) into data/<outdir>/<sym>.parquet (skipped when its source list is unchanged)"""
    files = man.ok_files(ds, sym)
    out = os.path.join(P["data"], OUTDIR[ds], f"{sym}.parquet")
    fp = hashlib.sha256("|".join(f"{k}:{b}" for k, _, b in files).encode()).hexdigest()
    side = out + ".src.json"
    if os.path.exists(out) and os.path.exists(side):
        try:
            with open(side) as f:
                meta = json.load(f)
            if meta.get("fingerprint") == fp:
                return meta["stats"]
        except (OSError, ValueError):
            pass
    parts = []
    for k, period, _ in files:
        try:
            df = parse(zip_member(raw_path(k)))
        except Exception as e:
            log.warning(f"build {ds} {sym}: {period} unreadable ({e!r}); skipped")
            continue
        df["src"] = "D" if len(period) == 10 else "M"
        if ds == "met":
            df["file_day"] = period
        parts.append(df)
    stats = dict(ds=ds, symbol=sym, files=len(files), rows=0)
    if not parts:
        return stats
    df = pd.concat(parts, ignore_index=True)
    if ds == "met":
        n0 = len(df)
        df = df.sort_values(["create_time_ms", "file_day"], kind="stable").drop_duplicates(
            subset=["create_time_ms"] + MCOLS, keep="first").reset_index(drop=True)
        stats.update(rows=len(df), exact_dupes_dropped=n0 - len(df), first=int(df.create_time_ms.min()),
                     last=int(df.create_time_ms.max()), days=int(df.file_day.nunique()),
                     oi_zero_rows=int((df.sum_open_interest == 0).sum()))
    else:
        df = df.sort_values([key, "src"], kind="stable")
        dup = int(df.duplicated(key, keep="last").sum())
        df = df.drop_duplicates(key, keep="last").reset_index(drop=True)
        t = df[key].values
        d = np.diff(t)
        stats.update(rows=len(df), dupes_dropped=dup, first=int(t[0]), last=int(t[-1]),
                     off_grid=int((t % step != 0).sum()) if step else 0,
                     missing_bars=int(((d[d > step] // step) - 1).sum()) if step and len(d) else 0)
        if ds.startswith("k"):
            live = np.flatnonzero(df.volume.values > 0)
            stats["last_live"] = int(t[live[-1]]) if len(live) else 0
            stats["zero_volume_bars"] = int((df.volume.values <= 0).sum())
    tmp = out + ".tmp"
    df.to_parquet(tmp, index=False)
    os.replace(tmp, out)
    with open(side, "w") as f:
        json.dump(dict(fingerprint=fp, stats=stats), f)
    return stats


def build_all(man, dss, syms):
    st = []
    for ds in dss:
        step = STEP.get(DS[ds][1]) if DS[ds][1] else None
        for s in syms:
            if ds == "met":
                st.append(build_series(man, ds, s, parse=parse_metrics, key="create_time_ms"))
            else:
                st.append(build_series(man, ds, s, step=step))
        n = sum(1 for x in st if x["ds"] == ds and x["rows"])
        log.info(f"build {ds}: {n} symbols written to data/{OUTDIR[ds]}/")
    return st


# ---------------------------------------------------------------- stage 3: funding
def guarded_rest(sym, t0, t1):
    """GET /fapi/v1/fundingRate through strategy_lab.get (BinanceGuard: shared 418/429 holds, weight soft cap)"""
    if STRATLAB not in sys.path:
        sys.path.insert(0, STRATLAB)
    import strategy_lab as SL                                   # module level only defines constants, a session, the guard
    rows, start = [], t0
    while True:
        r = SL.get("https://fapi.binance.com/fapi/v1/fundingRate",
                   params=dict(symbol=sym, startTime=start, endTime=t1, limit=1000))
        if r is None:
            break
        js = r.json()
        rows += js
        if len(js) < 1000:
            break
        start = int(js[-1]["fundingTime"]) + 1
    return rows


def merge_funding(raw):
    """one row per (symbol, settlement hour). Source priority: archive (this fetch, sha256-verified) > lab_um (the same
    archive, fetched earlier) > rest (public API) > regimes_pkl. interval_h: from the chosen file, else from another
    source's file at that settlement, else from the spacing to the previous settlement (interval_src says which)."""
    prio = {"archive": 0, "lab_um": 1, "rest": 2, "regimes_pkl": 3}
    r = raw.copy()
    r["ts_ms"] = (r.calc_time_ms + 1_800_000) // H_MS * H_MS
    r["pr"] = r.src.map(prio)
    r = r.sort_values(["symbol", "ts_ms", "pr"], kind="stable")
    r = r.drop_duplicates(["symbol", "ts_ms", "src"], keep="first")
    g = r.groupby(["symbol", "ts_ms"], sort=False)
    nsrc = g.src.transform("size")
    spread = g.rate.transform("max") - g.rate.transform("min")
    ivf = g.interval_h.transform("first")                      # first non-NaN interval among the sources (priority order)
    r = r.assign(n_src=nsrc.values, max_abs_diff=spread.values, iv_any=ivf.values)
    m = r.drop_duplicates(["symbol", "ts_ms"], keep="first").copy()
    m["interval_src"] = np.where(m.interval_h.notna(), "file", np.where(m.iv_any.notna(), "other_src", "spacing"))
    m["interval_h"] = m.interval_h.fillna(m.iv_any)
    sp = m.groupby("symbol", sort=False).ts_ms.diff() / H_MS
    m["interval_h"] = m.interval_h.fillna(sp)
    m.loc[m.interval_h.isna(), "interval_src"] = "unknown"
    return m[["symbol", "ts_ms", "calc_time_ms", "rate", "interval_h", "interval_src", "src", "n_src",
              "max_abs_diff"]].reset_index(drop=True)


def stage_funding(man, cfg, L, U, later=0):
    jobs = jobs_for(cfg, L, ["fund"])
    run_jobs(man, "funding", jobs, later)
    syms = list(L.symbol)
    parts = []
    nbad = 0
    for s in syms:
        for k, period, _ in man.ok_files("fund", s):
            try:
                f = parse_funding(zip_member(raw_path(k)))
                parts.append(f.assign(symbol=s, src="archive"))
            except Exception as e:
                nbad += 1
                log.warning(f"funding archive {s} {period} unreadable: {e!r}")
        d = os.path.join(LAB_FUND, s)
        if os.path.isdir(d):
            for fn in sorted(os.listdir(d)):
                if fn.endswith(".csv"):
                    try:
                        with open(os.path.join(d, fn), "rb") as fh:
                            parts.append(parse_funding(fh.read()).assign(symbol=s, src="lab_um"))
                    except Exception as e:
                        log.warning(f"funding lab_um {s} {fn} unreadable: {e!r}")
    fp = pd.read_pickle(FPKL)
    fp = fp[fp.symbol.isin(set(syms))]
    parts.append(pd.DataFrame({"calc_time_ms": fp.ts.values.astype(np.int64), "interval_h": np.nan,
                               "rate": fp.rate.values.astype(float), "symbol": fp.symbol.values, "src": "regimes_pkl"}))
    # REST: settlements after the last monthly archive file, for symbols alive through month_end (BinanceGuard only)
    rest_path = os.path.join(P["fund"], "funding_rest.parquet")
    alive = [r.symbol for r in L.itertuples() if (r.last_month_1d or "") >= cfg["month_end"]]
    t0 = int(pd.Timestamp(cfg["daily_from"], tz="UTC").value // 10**6)
    t1 = int(pd.Timestamp(cfg["data_end"], tz="UTC").value // 10**6) + DAY_MS - 1
    have = pd.read_parquet(rest_path) if os.path.exists(rest_path) else pd.DataFrame(columns=["symbol"])
    got = [have] if len(have) else []
    done = set(have.symbol) if len(have) else set()
    todo = [s for s in alive if s not in done]
    log.info(f"funding REST {cfg['daily_from']}..{cfg['data_end']}: {len(alive)} alive symbols, {len(todo)} to call "
             f"(through BinanceGuard, ~1.2 s apart)")
    held, nrest, empty = None, 0, []
    for i, s in enumerate(todo):
        wait_quiet()
        try:
            js = guarded_rest(s, t0, t1)
        except Exception as e:                                     # a guard hold (418/429) or a network error: stop REST
            held = f"{s}: {e!r}"[:240]
            break
        nrest += 1
        df = pd.DataFrame({"symbol": s, "calc_time_ms": [int(x["fundingTime"]) for x in js],
                           "rate": [float(x["fundingRate"]) for x in js], "interval_h": np.nan, "src": "rest"})
        if not len(df):
            empty.append(s)
            df = pd.DataFrame({"symbol": [s], "calc_time_ms": [-1], "rate": [np.nan], "interval_h": [np.nan],
                               "src": ["rest_none"]})                # marks the symbol as asked (no rows)
        got.append(df)
        if (i + 1) % 25 == 0:
            pd.concat(got, ignore_index=True).to_parquet(rest_path, index=False)
            log.info(f"funding REST: {i + 1}/{len(todo)} symbols")
        time.sleep(1.2)
    if got:
        allrest = pd.concat(got, ignore_index=True)
        allrest.to_parquet(rest_path, index=False)
        parts.append(allrest[allrest.src == "rest"][["calc_time_ms", "interval_h", "rate", "symbol", "src"]])
    if held:
        log.warning(f"funding REST stopped ({held}); re-run `funding` later for the rest")
    if empty:
        log.info(f"funding REST: no settlements returned for {len(empty)} symbols: {empty[:20]}")
    raw = pd.concat(parts, ignore_index=True)
    raw["calc_time_ms"] = raw.calc_time_ms.astype(np.int64)
    raw = raw[raw.calc_time_ms >= 0]
    raw.to_parquet(os.path.join(P["fund"], "funding_raw.parquet"), index=False)
    m = merge_funding(raw)
    lo = int(pd.Timestamp(MONTH0 + "-01", tz="UTC").value // 10**6)
    m = m[(m.ts_ms >= lo) & (m.ts_ms <= t1)].reset_index(drop=True)
    m.to_parquet(os.path.join(P["fund"], "funding_merged.parquet"), index=False)
    # cross-check between sources where they overlap
    r = raw.assign(ts_ms=(raw.calc_time_ms + 1_800_000) // H_MS * H_MS).drop_duplicates(["symbol", "ts_ms", "src"])
    pv = r.pivot_table(index=["symbol", "ts_ms"], columns="src", values="rate", aggfunc="first")
    cc = []
    srcs = [c for c in ("archive", "lab_um", "rest", "regimes_pkl") if c in pv.columns]
    for i, a in enumerate(srcs):
        for b in srcs[i + 1:]:
            both = pv[[a, b]].dropna()
            if not len(both):
                continue
            diff = (both[a] - both[b]).abs()
            bad = diff > 1e-9
            per = bad.groupby(level=0).agg(["size", "sum"])
            for s, row in per.iterrows():
                if row["sum"]:
                    cc.append(dict(symbol=s, a=a, b=b, overlap=int(row["size"]), mismatches=int(row["sum"]),
                                   max_abs_diff=float(diff.loc[s].max())))
            log.info(f"funding cross-check {a} vs {b}: {len(both)} common settlements, {int(bad.sum())} differ > 1e-9")
    pd.DataFrame(cc, columns=["symbol", "a", "b", "overlap", "mismatches", "max_abs_diff"]).to_csv(
        os.path.join(P["fund"], "funding_crosscheck.csv"), index=False)
    # coverage per symbol-month: settlements per source and merged
    r["month"] = pd.to_datetime(r.ts_ms, unit="ms").dt.strftime("%Y-%m")
    cov = r.groupby(["symbol", "month", "src"]).size().unstack(fill_value=0)
    mm = m.assign(month=pd.to_datetime(m.ts_ms, unit="ms").dt.strftime("%Y-%m"))
    cov["merged"] = mm.groupby(["symbol", "month"]).size()
    cov["merged_modal_interval_h"] = mm.groupby(["symbol", "month"]).interval_h.agg(
        lambda x: float(x.mode().iloc[0]) if x.notna().any() else np.nan)
    cov = cov.fillna(0).reset_index()
    cov = cov[cov.month >= MONTH0]
    cov.to_csv(os.path.join(P["fund"], "funding_coverage.csv"), index=False)
    # the critic's check: universe symbols without merged funding in a month where they have 1h klines
    gaps = 0
    for row in L.itertuples():
        km = {p for _, p, _ in man.ok_files("k1h", row.symbol) if len(p) == 7}
        fm = set(cov[(cov.symbol == row.symbol) & (cov.merged > 0)].month)
        gaps += len(km - fm)
    cfg["funding"] = dict(merged_rows=len(m), symbols=int(m.symbol.nunique()), rest_called=nrest,
                          rest_held=held or "", kline_months_without_funding=gaps, unreadable_archive_files=nbad)
    save_cfg(cfg)
    log.info(f"funding merged: {len(m)} settlements, {m.symbol.nunique()} symbols, sources "
             f"{m.src.value_counts().to_dict()}, interval_src {m.interval_src.value_counts().to_dict()}; "
             f"symbol-months with 1h klines but no funding: {gaps}")


# ---------------------------------------------------------------- stage 1b: metrics day selection (loose superset)
def rally_days(open_time, close, elig_month, sym, lo_ms, hi_day):
    """days within +-PAD_DAYS of each 4h bar whose close >= RALLY x the close RALLY_BARS bars earlier (bar index) or
    72 h earlier (clock), when the symbol's rank (any variant) that month is in R1B_LO..TOPN (month of the bar's open or
    of its close). Selection of files only; nothing is stored about the bars."""
    ot = np.asarray(open_time, np.int64)
    c = np.asarray(close, float)
    if len(ot) <= RALLY_BARS:
        return set()
    r_idx = np.full(len(c), np.nan)
    r_idx[RALLY_BARS:] = c[RALLY_BARS:] / c[:-RALLY_BARS]
    pos = pd.Series(np.arange(len(ot)), index=ot)
    j = pos.reindex(ot - RALLY_BARS * 4 * H_MS).values
    r_clk = np.where(np.isfinite(j), c / c[np.nan_to_num(j, nan=0).astype(np.int64)], np.nan)
    hit = (np.nan_to_num(r_idx) >= RALLY) | (np.nan_to_num(r_clk) >= RALLY)
    hit &= ot >= lo_ms
    days = set()
    for i in np.flatnonzero(hit):
        tc = ot[i] + 4 * H_MS
        m_o = time.strftime("%Y-%m", time.gmtime(ot[i] // 1000))
        m_c = time.strftime("%Y-%m", time.gmtime(tc // 1000))
        if not (elig_month(sym, m_o) or elig_month(sym, m_c)):
            continue
        for d in range((tc - PAD_DAYS * DAY_MS) // DAY_MS, (tc + PAD_DAYS * DAY_MS) // DAY_MS + 1):
            if d <= hi_day:
                days.add(int(d))
    return days


def stage_metrics_select(cfg):
    R = pd.read_csv(os.path.join(P["uni"], "ranks_monthly.csv"))
    rc = R[[f"rank_{v}" for v in VARIANTS]].values
    ok = ((rc >= R1B_LO) & (rc <= TOPN)).any(axis=1)
    elig = set(zip(R.symbol[ok], R.month[ok]))
    syms = sorted({s for s, _ in elig})
    lo_ms = int(pd.Timestamp(MONTH0 + "-01", tz="UTC").value // 10**6)
    lo_day = int(pd.Timestamp(METRICS_FROM).value // (DAY_MS * 10**6))
    hi_day = int(pd.Timestamp(cfg["data_end"]).value // (DAY_MS * 10**6))
    rows, nobars = [], []
    for s in syms:
        p = os.path.join(P["data"], OUTDIR["k4h"], f"{s}.parquet")
        if not os.path.exists(p):
            nobars.append(s)
            continue
        k = pd.read_parquet(p, columns=["open_time", "close"])
        ds_ = rally_days(k.open_time.values, k.close.values, lambda a, m: (a, m) in elig, s, lo_ms, hi_day)
        rows += [(s, day_str(d)) for d in sorted(ds_) if d >= lo_day]
    M = pd.DataFrame(rows, columns=["symbol", "day"])
    M.to_csv(P["mdays"], index=False)
    cfg["metrics_select"] = dict(symbols_eligible=len(syms), symbols_selected=int(M.symbol.nunique()), files=len(M),
                                 no_4h_bars=nobars, rule=f"4h close >= {RALLY} x close {RALLY_BARS} bars (or 72 h) "
                                 f"earlier, rank {R1B_LO}-{TOPN} any variant, days +-{PAD_DAYS}")
    save_cfg(cfg)
    log.info(f"metrics selection: {len(M)} symbol-days on {M.symbol.nunique()} of {len(syms)} rank-{R1B_LO}-{TOPN} "
             f"symbols (est. {len(M) * 11.5 / 1e3:.0f} MB zipped); symbols without 4h bars: {nobars[:10]}")
    return M


# ---------------------------------------------------------------- README + inventory
README = """# Batch 2 data (setups batch 2, owner 17 Oct 2026: "Check for more trading setups")

Built by `batch2_fetch.py` (copy of tools/batch2_fetch.py in the repo). Public data only. FREEZE: no signal or outcome was
computed while building this; the only price-based selections are the universe ranks and the stage-1b metrics days.
Every timestamp is UTC in milliseconds. Bars are keyed by their OPEN time (`open_time`); a bar covers
[open_time, open_time + interval). daily.npz-derived files use calendar days (00:00 UTC).

## Frozen ends
{ends}

## Layout (data/)
| Path | What |
|---|---|
| `config.json` | frozen data_end / month_end, universe summary (sha256 of universe.csv and daily.npz), funding and metrics-selection summaries |
| `universe/ranks_monthly.csv` | PIT ranks on the 1st of each month {m0}..{m1}: 30-day mean quote volume over the 30 days through the prior day, from regimes/daily.npz (its QV from 2022 is sum of 4h base volume x 4h close, an approximation). 4 eligibility variants: `v1` mean of available days, `v2` all 30 days present, `v3` >= 20 days + >= 60 days since first bar + a bar on the prior day, `v4` sum/30. Columns month, symbol, rank_v1..v4 (0 = not ranked), qv30_v1..v4, rank_best, in_top150. Rows with any rank <= 300. Ranks are OVERALL (BTC/ETH included); ex-BTC/ETH tiers are derived from them. |
| `universe/universe.csv` | every symbol in any month's top {topn} under any variant ({n_uni} symbols) + supplements (crypto perps absent from daily.npz, fetched but never ranked: {sup}). Columns: in_daily_npz, supplement, first/last_month_top150, n_months_top150, best_rank, n_months_rank29_150, variants, npz_first_day, npz_last_live_day, xinfo_status (exchangeInfo 2026-10-08 snapshot: TRADING / SETTLING / absent = delisted earlier), xinfo_onboard_ms, xinfo_subtype |
| `universe/exclusions.csv` | daily.npz symbols left out: stablecoin/fiat bases, TradFi (exchangeInfo underlyingType != COIN or contractType TRADIFI_PERPETUAL, plus a name list for delisted ones), index perps (DEFI, BTCDOM, ALL, ...), stable-like prices. Delisted crypto perps are KEPT. |
| `listing.csv` | per symbol: um 1d archive months (first, last, count, gaps = relists or pauses), `first_bar_ms` / `first_bar_day` = first bar of the first 1d archive file (listing age for R2; for perps listed before 2020-01 the archive start, 2020-01, is a lower bound) |
| `klines_1h/{{SYM}}.parquet`, `klines_4h/{{SYM}}.parquet` | um klines, all 12 archive columns: open_time, open, high, low, close, volume (base), close_time, quote_volume, count, taker_buy_volume, taker_buy_quote_volume, ignore; + `src` (M = monthly file, D = daily file). Monthly {m0_}..{month_end}, daily files {daily_from}..{data_end}. Duplicated open_time rows dropped (kept the last). Delisted perps keep flat filler bars (volume 0) after the last trade: cut at `last_live` (inventory.csv) |
| `premium_1h/{{SYM}}.parquet`, `premium_4h/{{SYM}}.parquet` | um premiumIndexKlines, same 12 columns and files (the premium index is in open/high/low/close; volume columns are 0) |
| `funding/funding_merged.parquet` | one row per (symbol, settlement): ts_ms (settlement hour = calc_time rounded to the hour), calc_time_ms (raw), rate, interval_h, interval_src (file / other_src / spacing), src (archive > lab_um > rest > regimes_pkl priority), n_src, max_abs_diff between sources. From {m0_}-01 to the end of {data_end}. |
| `funding/funding_raw.parquet` | every row of every source (archive = this fetch, lab_um = /opt/lab/data/funding/um, regimes_pkl = regimes/funding.pkl, rest = /fapi/v1/fundingRate for settlements after {month_end}) |
| `funding/funding_crosscheck.csv`, `funding/funding_coverage.csv` | per-symbol source mismatches (> 1e-9); settlements per symbol-month and source + merged + modal interval |
| `funding/funding_rest.parquet` | the REST rows (BinanceGuard), resumable |
| `metrics_days.csv` | stage 1b selection: (symbol, day) of the daily metrics files fetched |
| `metrics/{{SYM}}.parquet` | um daily metrics rows, `create_time_ms` EXACTLY as stamped in the file (no shift), sum_open_interest, sum_open_interest_value, count_toptrader_long_short_ratio, sum_toptrader_long_short_ratio, count_long_short_ratio, sum_taker_long_short_vol_ratio, src, file_day. Sorted by create_time_ms; exact duplicate rows dropped. |
| `raw/` | the verified archive zips and their .CHECKSUM files, mirroring data.binance.vision/data/futures/um/ |
| `manifest.sqlite` | table files(key, ds, sym, period, status, bytes, sha256, note, t): status ok (sha256 = .CHECKSUM), ok_nock (no CHECKSUM published), missing (404), bad (mismatch twice), error (retried on the next run) |
| `inventory.csv` | per (dataset, symbol): files, rows, first, last, last_live, dupes_dropped, missing_bars, off_grid, zero_volume_bars |
| `fetch.log` | progress log |

## Metrics stamping (B05-A2 look-ahead trap)
Binance metrics rows are 5-minute snapshots, and a row stamped T holds the T+5 snapshot (xs_factor_lab round 6;
critic B05 fix 1). The stamps are kept raw here. A causal reader at time t must use only rows stamped <= t - 15 min
(and the same for the value 72 h earlier). Files are not time-sorted, can hold duplicated rows (BTC 2020-09-01), rows
with OI = 0, and NaN ratios after delisting.

## Stage 1b selection (loose superset for B05-A2)
Symbol-days fetched = every day within +-{pad} days of the CLOSE of any 4h bar (from {m0_}-01) whose close is >= {rally}x
the close {rb} bars earlier (bar index) or 72 h earlier (clock), for symbols whose rank under ANY variant is {r1}-{topn}
in the month of that bar's open or close (overall ranks {r1}-{topn} contain the ex-BTC/ETH ranks 29-148 and the overall
ranks 31-150), days {mfrom}..{data_end}. B05's real setup (C_t / C_t-18 >= max(1.30, 3*s30*sqrt(3)), C_t >= 1.25 x EMA20,
listed >= 30 days, funding filters, PIT rank 31-150) selects a subset of these bars, and A2 needs t and t - 72 h - 15 min,
which lie inside +-4 days. {msel}

## Not available / caveats
{caveats}
"""


def stage_readme(man, cfg, stats):
    inv = pd.DataFrame(stats)
    if len(inv):
        inv.to_csv(P["inv"], index=False)
    u = cfg.get("universe", {})
    cav = [
        "- USDT-M liquidations: no archive (um liquidationSnapshot is empty; REST allForceOrders removed).",
        "- Open interest / ratios exist only as daily metrics files (5-min rows) from 2021-12-01 (BTC 2020-09-01); "
        "fetched only for the stage-1b days.",
        "- fundingRate has monthly files only; settlements after month_end come from REST (BinanceGuard).",
        "- No pre-2022 klines/funding were fetched (the critic's B01 2020-21 extension is not covered by this fetch).",
        "- daily.npz lacks AUDIOUSDT (its builder drops bases starting with 'AUD'); supplements are fetched but have no rank.",
        "- Bars after a delisting are flat filler bars (volume 0); LUNAUSDT before 2022-05-13 is old LUNA, after the gap "
        "Terra 2.0 (see listing.csv gaps).",
    ]
    c = man.counts()
    tot = {}
    for ds, st, n, b in c:
        tot.setdefault(ds, {})[st] = n
    cav.append("- Manifest file counts: " + "; ".join(f"{ds}: " + ", ".join(f"{k} {v}" for k, v in sorted(d.items()))
                                                    for ds, d in sorted(tot.items())))
    if cfg.get("funding"):
        cav.append(f"- Funding: {cfg['funding']}")
    ms = cfg.get("metrics_select")
    text = README.format(
        ends=f"- monthly archive files through {cfg.get('month_end')}; daily files {cfg.get('daily_from')}..{cfg.get('data_end')} "
             f"(frozen {cfg.get('frozen_utc')} UTC); daily.npz last day {u.get('npz_last_day')}",
        m0=u.get("months", ["?"])[0], m1=u.get("months", ["?", "?"])[-1], topn=TOPN, n_uni=u.get("n_ranked"),
        sup=u.get("supplements"), m0_=MONTH0, month_end=cfg.get("month_end"), daily_from=cfg.get("daily_from"),
        data_end=cfg.get("data_end"), pad=PAD_DAYS, rally=RALLY, rb=RALLY_BARS, r1=R1B_LO, mfrom=METRICS_FROM,
        msel=f"Result: {ms}" if ms else "(selection not run yet)", caveats="\n".join(cav))
    with open(P["readme"], "w", encoding="utf-8") as f:
        f.write(text)
    log.info("README.md + inventory.csv written")


# ---------------------------------------------------------------- driver
def main(argv=None):
    global NOQUIET, THREADS
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=["all", "universe", "listing", "first1d", "klines", "funding", "premium", "metrics",
                                    "readme", "status", "selftest"])
    ap.add_argument("--base", default=HERE, help="folder holding data/ (default: this script's folder)")
    ap.add_argument("--threads", type=int, default=THREADS)
    ap.add_argument("--no-quiet", action="store_true", help="ignore the 06:00 IST / :33 quiet windows")
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest()
    NOQUIET, THREADS = a.no_quiet, a.threads
    set_paths(a.base)
    if a.cmd == "status":
        return status()
    setup_log()
    _lock = take_lock()
    cfg = load_cfg()
    log.info(f"batch2_fetch {a.cmd} start (pid {os.getpid()}, threads {THREADS}, disk free {disk_check():.1f} GB)")
    man = Manifest(P["manifest"])
    find_ends(cfg)
    upath = os.path.join(P["uni"], "universe.csv")
    if a.cmd == "universe" or not os.path.exists(upath):
        U = stage_universe(cfg)
    else:
        U = pd.read_csv(upath, keep_default_na=False)
    if a.cmd == "universe":
        return
    L = stage_listing(cfg, U)
    L = L[L.symbol.isin(set(U.symbol))].reset_index(drop=True)
    # planned file counts for the ETA (metrics unknown until its selection)
    n_k = len(jobs_for(cfg, L, ["k1h", "k4h"]))
    n_f = len(jobs_for(cfg, L, ["fund"]))
    n_p = n_k
    log.info(f"plan: klines {n_k} files, funding {n_f}, premium {n_p}, first1d {len(L)}, metrics after klines")
    if a.cmd == "all":
        stage_readme(man, cfg, [])                              # layout first; rewritten with the counts at the end
    stats = []
    if a.cmd in ("all", "first1d"):
        L = stage_first1d(man, cfg, L)
    if a.cmd in ("all", "klines"):
        run_jobs(man, "klines", jobs_for(cfg, L, ["k1h", "k4h"]), later=n_f + n_p)
        stats += build_all(man, ["k1h", "k4h"], list(L.symbol))
    if a.cmd in ("all", "funding"):
        stage_funding(man, cfg, L, U, later=n_p)
    if a.cmd in ("all", "premium"):
        run_jobs(man, "premium", jobs_for(cfg, L, ["p1h", "p4h"]))
        stats += build_all(man, ["p1h", "p4h"], list(L.symbol))
    if a.cmd in ("all", "metrics"):
        M = stage_metrics_select(cfg)
        run_jobs(man, "metrics", [("met", r.symbol, r.day, key_of("met", r.symbol, r.day)) for r in M.itertuples()])
        stats += build_all(man, ["met"], sorted(set(M.symbol)))
    if a.cmd in ("all", "readme"):
        if not stats:
            stats = [build_series(man, ds, s, step=STEP.get(DS[ds][1])) for ds in ("k1h", "k4h", "p1h", "p4h")
                     for s in L.symbol]
            if os.path.exists(P["mdays"]):
                stats += [build_series(man, "met", s, parse=parse_metrics, key="create_time_ms")
                          for s in sorted(set(pd.read_csv(P["mdays"]).symbol))]
        stage_readme(man, cfg, stats)
    else:
        stage_readme(man, cfg, [])
    log.info(f"batch2_fetch {a.cmd} finished")


def status():
    if not os.path.exists(P["manifest"]):
        print("no manifest yet")
        return
    db = sqlite3.connect(f"file:{P['manifest']}?mode=ro", uri=True)
    for ds, st, n, b in db.execute("SELECT ds, status, COUNT(*), COALESCE(SUM(bytes),0) FROM files GROUP BY ds, status"):
        print(f"{ds:5s} {st:8s} {n:7d} {b / 1e6:9.1f} MB")
    if os.path.exists(P["config"]):
        print(open(P["config"]).read())


# ---------------------------------------------------------------- selftest (synthetic data only)
def selftest():
    import tempfile
    ok = 0
    # 1. kline parser: header + ms, no header + microseconds, all 12 columns
    rows = [[1640995200000 + i * H_MS, 1.0 + i, 2.0 + i, 0.5, 1.5, 10.0, 1640995200000 + (i + 1) * H_MS - 1, 15.0, 7,
             4.0, 6.0, 0] for i in range(3)]
    hdr = ",".join(KCOLS) + "\n"
    a = (hdr + "\n".join(",".join(str(x) for x in r) for r in rows) + "\n").encode()
    b = ("\n".join(",".join(str(x * 1000 if j in (0, 6) else x) for j, x in enumerate(r)) for r in rows) + "\n").encode()
    ka, kb = parse_klines(a), parse_klines(b)
    assert list(ka.columns) == KCOLS and len(ka) == 3
    assert (ka.open_time.values == kb.open_time.values).all() and (ka.close_time.values == kb.close_time.values).all()
    assert ka.taker_buy_quote_volume.iloc[0] == 6.0 and ka["count"].iloc[0] == 7 and ka.open.iloc[2] == 3.0
    ok += 1
    # 2. checksum + zip member
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("X-1h-2022-01.csv", a)
    zb = buf.getvalue()
    ck = f"{hashlib.sha256(zb).hexdigest()}  X-1h-2022-01.zip\n".encode()
    assert checksum_of(ck) == hashlib.sha256(zb).hexdigest() and zip_member(zb) == a
    ok += 1
    # 3. funding parser (3 columns + header; 2 columns without header) and merge priority / interval
    f3 = parse_funding(b"calc_time,funding_interval_hours,last_funding_rate\n1640995200006,8,0.0001\n1641024000009,8,-0.0002\n")
    f2 = parse_funding(b"1640995200000,0.0001\n1641024000000,-0.0003\n")
    assert f3.interval_h.tolist() == [8.0, 8.0] and np.isnan(f2.interval_h).all() and f2.rate.iloc[1] == -0.0003
    raw = pd.concat([f3.assign(symbol="AUSDT", src="archive"), f2.assign(symbol="AUSDT", src="regimes_pkl"),
                     pd.DataFrame({"calc_time_ms": [1641052800001, 1641056400000], "interval_h": np.nan,
                                   "rate": [0.0005, 0.0006], "symbol": "AUSDT", "src": "rest"})], ignore_index=True)
    m = merge_funding(raw)
    assert len(m) == 4 and m.src.tolist() == ["archive", "archive", "rest", "rest"]
    assert abs(m.max_abs_diff.iloc[1] - 0.0001) < 1e-12 and m.n_src.tolist() == [2, 2, 1, 1]
    assert m.interval_h.tolist() == [8.0, 8.0, 8.0, 1.0] and m.interval_src.tolist() == ["file", "file", "spacing", "spacing"]
    ok += 1
    # 4. metrics parser keeps the stamp raw
    mt = parse_metrics(b"create_time,symbol," + ",".join(MCOLS).encode() + b"\n2022-01-01 00:05:00,AUSDT,1,2,3,4,5,6\n")
    assert mt.create_time_ms.iloc[0] == 1640995200000 + 5 * 60000 and mt.sum_taker_long_short_vol_ratio.iloc[0] == 6
    ok += 1
    # 5. ranking variants: column 0 partial window, column 1 full, column 2 young listing, column 3 delisted (QV 0)
    nd = 100
    QV = np.full((nd, 4), np.nan)
    C = np.ones((nd, 4))
    QV[:, 1] = 5.0
    QV[85:, 0] = 100.0                      # 15 of the 30 days before d=100
    QV[:, 2] = 1.0
    QV[:, 3] = 0.0
    first = np.array([85, 0, 50, 0])
    sc = month_scores(QV, C, first, 100, np.arange(4))
    assert ranks_of(sc["v1"]).tolist() == [1, 2, 3, 0] and ranks_of(sc["v2"]).tolist() == [0, 1, 2, 0]
    assert ranks_of(sc["v3"]).tolist() == [0, 1, 0, 0] and abs(sc["v4"][0] - 50.0) < 1e-12
    ok += 1
    # 6. stage-1b day selection: one +30% bar -> +-4 days around its close; ineligible month -> nothing
    n = 200
    ot = 1640995200000 + np.arange(n) * 4 * H_MS
    c = np.ones(n)
    c[100:] = 1.31
    d = rally_days(ot, c, lambda s, mo: True, "AUSDT", ot[0], 10**9)
    hits = np.arange(100, 100 + RALLY_BARS)
    exp = set()
    for i in hits:
        tc = ot[i] + 4 * H_MS
        exp |= set(range((tc - 4 * DAY_MS) // DAY_MS, (tc + 4 * DAY_MS) // DAY_MS + 1))
    assert d == exp and rally_days(ot, c, lambda s, mo: False, "AUSDT", ot[0], 10**9) == set()
    c2 = np.ones(n)
    c2[100:] = 1.29
    assert rally_days(ot, c2, lambda s, mo: True, "AUSDT", ot[0], 10**9) == set()
    ok += 1
    # 7. exclusions and quiet windows
    assert exclusion_reason("USDCUSDT", {}) and exclusion_reason("BTCDOMUSDT", {}) and exclusion_reason("XAUUSDT", {})
    assert exclusion_reason("AUDIOUSDT", {}) is None and exclusion_reason("1000PEPEUSDT", {}) is None
    assert exclusion_reason("NVDAUSDT", {}) and exclusion_reason("FOOUSDT", {"FOOUSDT": {
        "underlyingType": "EQUITY", "contractType": "TRADIFI_PERPETUAL", "underlyingSubType": ["TradFi"]}})
    t0 = pd.Timestamp("2026-10-17 00:30", tz="UTC").value // 10**9
    assert in_quiet(t0) and in_quiet(t0 + 3 * 3600 + 3 * 60) and not in_quiet(t0 + 3 * 3600 - 10 * 60)
    ok += 1
    # 8. build_series round trip on a temp folder (manifest + raw zip -> parquet)
    with tempfile.TemporaryDirectory() as td:
        set_paths(td)
        man = Manifest(P["manifest"])
        key = key_of("k1h", "AUSDT", "2022-01")
        os.makedirs(os.path.dirname(raw_path(key)), exist_ok=True)
        with open(raw_path(key), "wb") as fh:
            fh.write(zb)
        man.put(("k1h", "AUSDT", "2022-01", key), "ok", len(zb), hashlib.sha256(zb).hexdigest())
        man.commit()
        st = build_series(man, "k1h", "AUSDT", step=H_MS)
        df = pd.read_parquet(os.path.join(P["data"], "klines_1h", "AUSDT.parquet"))
        assert st["rows"] == 3 and st["missing_bars"] == 0 and list(df.columns) == KCOLS + ["src"]
        man.db.close()
    ok += 1
    print(f"selftest: {ok}/8 checks passed (synthetic data only)")


if __name__ == "__main__":
    main()
