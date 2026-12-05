"""Market data + indicators in pure Python (no numpy needed).

Candles are lists of dicts: {t, o, h, l, c, v, close_time}. Indicators return lists
aligned with the candle list (None where not yet defined).
"""
import time, logging
from .util import interval_ms

log = logging.getLogger("fable.market")


def parse_klines(raw):
    out = []
    for k in raw:
        out.append({"t": int(k[0]), "o": float(k[1]), "h": float(k[2]), "l": float(k[3]),
                    "c": float(k[4]), "v": float(k[5]), "close_time": int(k[6])})
    return out


def fetch_klines(client, symbol, interval, limit=600, futures=False):
    """Fetch the last `limit` candles (may need multiple requests)."""
    fn = client.fut_klines if futures else client.spot_klines
    out = []
    end = None
    remaining = limit
    while remaining > 0:
        n = min(1000, remaining)
        raw = fn(symbol, interval, limit=n, end=end)
        if not raw:
            break
        chunk = parse_klines(raw)
        out = chunk + out
        remaining -= len(chunk)
        if len(chunk) < n:
            break
        end = chunk[0]["t"] - 1
    return out


def fetch_klines_range(client, symbol, interval, start_ms, end_ms=None, futures=False):
    fn = client.fut_klines if futures else client.spot_klines
    out = []
    cur = start_ms
    end_ms = end_ms or int(time.time() * 1000)
    step = interval_ms(interval)
    while cur < end_ms:
        raw = fn(symbol, interval, limit=1000, start=cur)
        if not raw:
            break
        chunk = parse_klines(raw)
        out.extend(chunk)
        if len(chunk) < 1000:
            break
        cur = chunk[-1]["t"] + step
    return out


def closed_candles(candles, interval):
    """Drop the last candle if it is still forming."""
    if not candles:
        return candles
    now = int(time.time() * 1000)
    if candles[-1]["close_time"] > now:
        return candles[:-1]
    return candles


# ---------------- indicators ----------------

def ema(values, n):
    out = [None] * len(values)
    if len(values) < n:
        return out
    k = 2.0 / (n + 1)
    sma = sum(values[:n]) / n
    out[n - 1] = sma
    prev = sma
    for i in range(n, len(values)):
        prev = values[i] * k + prev * (1 - k)
        out[i] = prev
    return out


def sma(values, n):
    out = [None] * len(values)
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= n:
            s -= values[i - n]
        if i >= n - 1:
            out[i] = s / n
    return out


def true_range(c):
    tr = [None] * len(c)
    for i in range(len(c)):
        if i == 0:
            tr[i] = c[i]["h"] - c[i]["l"]
        else:
            pc = c[i - 1]["c"]
            tr[i] = max(c[i]["h"] - c[i]["l"], abs(c[i]["h"] - pc), abs(c[i]["l"] - pc))
    return tr


def wilder(values, n):
    """Wilder smoothing (RMA)."""
    out = [None] * len(values)
    if len(values) < n:
        return out
    first = sum(values[:n]) / n
    out[n - 1] = first
    prev = first
    for i in range(n, len(values)):
        prev = (prev * (n - 1) + values[i]) / n
        out[i] = prev
    return out


def atr(c, n=14):
    return wilder(true_range(c), n)


def adx(c, n=14):
    """Returns (adx, plus_di, minus_di) lists."""
    L = len(c)
    tr = true_range(c)
    pdm = [0.0] * L
    mdm = [0.0] * L
    for i in range(1, L):
        up = c[i]["h"] - c[i - 1]["h"]
        dn = c[i - 1]["l"] - c[i]["l"]
        pdm[i] = up if (up > dn and up > 0) else 0.0
        mdm[i] = dn if (dn > up and dn > 0) else 0.0
    atr_ = wilder(tr, n)
    pdm_s = wilder(pdm, n)
    mdm_s = wilder(mdm, n)
    pdi = [None] * L
    mdi = [None] * L
    dx = [None] * L
    for i in range(L):
        if atr_[i] and pdm_s[i] is not None and mdm_s[i] is not None:
            pdi[i] = 100.0 * pdm_s[i] / atr_[i]
            mdi[i] = 100.0 * mdm_s[i] / atr_[i]
            s = pdi[i] + mdi[i]
            dx[i] = 100.0 * abs(pdi[i] - mdi[i]) / s if s else 0.0
    # ADX = wilder of dx over n, starting where dx defined
    adx_ = [None] * L
    start = next((i for i, v in enumerate(dx) if v is not None), None)
    if start is not None and L - start >= n:
        seq = dx[start:]
        w = wilder(seq, n)
        for j, v in enumerate(w):
            adx_[start + j] = v
    return adx_, pdi, mdi


def donchian(c, n):
    """Highest high / lowest low of the PREVIOUS n candles (excluding current)."""
    L = len(c)
    hi = [None] * L
    lo = [None] * L
    for i in range(n, L):
        window = c[i - n:i]
        hi[i] = max(x["h"] for x in window)
        lo[i] = min(x["l"] for x in window)
    return hi, lo

