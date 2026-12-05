"""Dynamic trading universe from Binance liquidity + CoinGecko categories (meme / ai / gaming / defi / l1 ...)."""
import time, json, os, logging, calendar, threading, requests
from .util import DATA_DIR

log = logging.getLogger("fable.universe")

STABLE = {"USDC", "FDUSD", "TUSD", "DAI", "USDP", "BUSD", "EUR", "EURI", "AEUR", "USD1", "RLUSD", "USDE", "PYUSD", "XUSD",
          "TRY", "BRL", "ARS", "JPY", "GBP", "AUD", "ZAR", "UAH", "PLN", "RON", "CZK", "MXN", "COP", "KGST", "U", "USDS", "BFUSD"}
STOCKS = {"CRCL", "TSLA", "NVDA", "AAPL", "MSTR", "COIN", "HOOD", "GOOGL", "GOOG", "AMZN", "META", "MSFT", "SPY", "QQQ", "GME", "AMD",
          "PLTR", "NFLX", "INTC", "MCD", "GLD", "TQQQ", "SQQQ", "NDX", "SPX", "TSM", "ORCL", "BRK", "AVGO", "UNH", "JPM", "LLY", "XOM", "V", "MA"}
PEGGED = {"WBTC", "WBETH", "BTCB", "BETH", "STETH", "WSTETH", "CBBTC", "SOLV", "BNSOL", "SLISBNB", "PAXG", "XAUT", "USYC"}
CATEGORY_IDS = {"meme": "meme-token", "ai": "artificial-intelligence", "gaming": "gaming", "defi": "decentralized-finance-defi",
                "l1": "layer-1", "l2": "layer-2", "rwa": "real-world-assets-rwa", "depin": "depin"}
GECKO = "https://api.coingecko.com/api/v3/coins/markets"


PRODUCTS = "https://www.binance.com/bapi/asset/v2/public/asset-service/product/get-products"
_BSTOCKS = {"ts": 0.0, "set": set()}


def bstock_symbols():
    """USDT pairs Binance itself tags 'bStocks' (tokenized shares) in its public product list, cached 6 h. 14 Oct 2026: MUBUSDT (Micron,
    a 3-letter base) passed the name rule below and sat in the live strategies' universe. Empty on failure: the name rule still applies."""
    if time.time() - _BSTOCKS["ts"] < 6 * 3600:
        return _BSTOCKS["set"]
    try:
        rows = requests.get(PRODUCTS, params={"includeEtf": "true"}, headers={"User-Agent": "Mozilla/5.0"}, timeout=10).json().get("data") or []
        found = {x["s"] for x in rows if "bStocks" in (x.get("tags") or []) and x.get("s")}
        if found:
            _BSTOCKS.update(ts=time.time(), set=found)
    except Exception as e:
        log.warning("bStocks tag list failed: %s", e)
    return _BSTOCKS["set"]


def binance_liquid_pairs(client, min_quote_volume=25_000_000, top=60):
    """USDT spot pairs sorted by 24h quote volume, excluding stables, leveraged tokens, pegged assets and tokenized stocks."""
    rows = client.spot_get("/api/v3/ticker/24hr")
    bstocks = bstock_symbols()
    out = []
    for r in rows:
        s = r["symbol"]
        if not s.endswith("USDT") or s in bstocks:
            continue
        base = s[:-4]
        if not base.isascii() or not base.isupper() and not base.isdigit():
            continue
        if base in STABLE or base in PEGGED:
            continue
        # tokenized stocks (bStocks) use a trailing B: TSLAB, SNDKB, CRCLB ... keep the few real cryptos that end in B
        if base.endswith("B") and len(base) >= 4 and base not in {"SHIB", "ARB", "BNB"} and (base[:-1] in STOCKS or base[:-1].isalpha()):
            continue
        if any(base.endswith(x) for x in ("UP", "DOWN", "BULL", "BEAR")) and len(base) > 4:
            continue
        qv = float(r.get("quoteVolume", 0))
        if qv >= min_quote_volume:
            out.append({"symbol": s, "base": base, "quote_volume": qv, "change24h": float(r.get("priceChangePercent", 0)),
                        "price": float(r.get("lastPrice", 0))})
    out.sort(key=lambda x: -x["quote_volume"])
    return out[:top]


def gecko_categories(force=False):
    """symbol -> set(categories) using CoinGecko public endpoints (cached 24h)."""
    cache = os.path.join(DATA_DIR, "categories.json")
    if not force and os.path.exists(cache) and time.time() - os.path.getmtime(cache) < 86400:
        try:
            return {k: set(v) for k, v in json.load(open(cache)).items()}
        except Exception:
            pass
    tags = {}
    for name, cid in CATEGORY_IDS.items():
        try:
            r = requests.get(GECKO, params={"vs_currency": "usd", "category": cid, "order": "market_cap_desc", "per_page": 100, "page": 1},
                             timeout=15, headers={"User-Agent": "claude-fable-bot/1.0"})
            if r.status_code != 200:
                log.warning("coingecko %s -> %s", cid, r.status_code)
                time.sleep(2)
                continue
            for c in r.json():
                tags.setdefault(c["symbol"].upper(), set()).add(name)
            time.sleep(2.5)  # public rate limit
        except Exception as e:
            log.warning("coingecko %s failed: %s", cid, e)
    if tags:
        json.dump({k: sorted(v) for k, v in tags.items()}, open(cache, "w"))
    return tags


def build_universe(client, cfg):
    """Return list of dicts {symbol, base, quote_volume, tags, tier} for the configured limits."""
    u = cfg.get("universe", {})
    pairs = binance_liquid_pairs(client, u.get("min_quote_volume_usdt", 25_000_000), u.get("max_symbols", 60))
    tags = gecko_categories() if u.get("use_coingecko", True) else {}
    majors = set(u.get("majors", ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"]))
    out = []
    for p in pairs:
        t = set(tags.get(p["base"], set()))
        if p["symbol"] in majors:
            t.add("major")
        p["tags"] = sorted(t)
        p["tier"] = "major" if p["symbol"] in majors else ("meme" if "meme" in t else "alt")
        out.append(p)
    return out


def gecko_names(force=False):
    """symbol -> full name for the top 250 coins (cached 24h). Used to tag headlines."""
    cache = os.path.join(DATA_DIR, "names.json")
    if not force and os.path.exists(cache) and time.time() - os.path.getmtime(cache) < 86400:
        try:
            return json.load(open(cache))
        except Exception:
            pass
    names = {}
    try:
        r = requests.get(GECKO, params={"vs_currency": "usd", "order": "market_cap_desc", "per_page": 250, "page": 1},
                         timeout=15, headers={"User-Agent": "claude-fable-bot/1.0"})
        if r.status_code == 200:
            for c in r.json():
                names.setdefault(c["symbol"].upper(), c["name"])
    except Exception as e:
        log.warning("coingecko names failed: %s", e)
    if names:
        json.dump(names, open(cache, "w"))
    return names


# ---------- the strategy lab's point-in-time perp universe (owner 19 Oct 2026: emacross1d / xsrev1d on paper) ----------
LAB_NOT_CRYPTO = {"USDC", "FDUSD", "TUSD", "BUSD", "DAI", "USDP", "USDE", "EUR", "GBP", "AEUR", "XAU", "XAG", "PAXG", "XAUT",
                  "TSLA", "MSTR", "COIN", "HOOD", "NVDA", "AAPL", "AMZN", "GOOGL", "META", "MSFT", "SPY", "QQQ", "CRCL"}   # tools/strategy_lab.py NOT_CRYPTO
DAY_MS = 86_400_000


def month_start_ms(month):
    y, m = map(int, month.split("-"))
    return calendar.timegm((y, m, 1, 0, 0, 0)) * 1000


def build_perp_top(client, month, top=30, pause=0.15):
    """The strategy lab's universe() for one month (tools/strategy_lab.py): the `top` USDT-M perpetuals (PERPETUAL and
    TRADIFI_PERPETUAL, no dated contracts) by quote volume = sum(volume x close) of the 4h bars that open in the 30 days before
    the month's 1st 00:00 UTC, among contracts listed >= 60 days before it that trade now; the lab's NOT_CRYPTO bases (stables,
    metals, a few stock tickers; leading digits stripped) are left out. Public data only: one exchangeInfo call and one 4h-klines
    call (weight 2) per contract, ~700 calls paced at `pause` s. Raises if any kline call fails: a missing big coin would shift
    the whole top 30, so a partial list is never returned."""
    ms = month_start_ms(month)
    if ms > time.time() * 1000:
        raise ValueError(f"{month} has not started")
    cands = {}
    for x in client.fut_exchange_info()["symbols"]:
        s = x.get("symbol", "")
        if x.get("quoteAsset") != "USDT" or not s.endswith("USDT") or "_" in s or "PERPETUAL" not in (x.get("contractType") or ""):
            continue
        if x.get("status") != "TRADING" or s[:-4].lstrip("0123456789") in LAB_NOT_CRYPTO:
            continue
        if int(x.get("onboardDate") or 0) > ms - 60 * DAY_MS:
            continue
        cands[s] = x
    vols, fails = {}, []
    for s in sorted(cands):
        try:
            rows = client.fut_klines(s, "4h", limit=180, start=ms - 30 * DAY_MS)
        except Exception as e:
            if getattr(e, "status", None) == 400:         # unknown / closed symbol: no data, like a coin the lab has no bars for
                continue
            fails.append(s)
            continue
        finally:
            time.sleep(pause)
        qv = sum(float(r[5]) * float(r[4]) for r in rows if ms - 30 * DAY_MS <= int(r[0]) < ms)
        if qv > 0:
            vols[s] = qv
    if fails:
        raise RuntimeError(f"{len(fails)} of {len(cands)} kline calls failed (first: {', '.join(fails[:3])})")
    members = sorted(vols, key=lambda s: -vols[s])[:top]
    return {"month": month, "top": top, "members": members, "candidates": len(cands),
            "built_utc": time.strftime("%Y-%m-%d %H:%M", time.gmtime()),
            "info": {s: {"contract": cands[s].get("contractType"), "underlying": cands[s].get("underlyingType"),
                         "onboard_ms": int(cands[s].get("onboardDate") or 0), "quote_volume_30d": round(vols[s], 2)} for s in members}}


class PerpTopMonthly:
    """build_perp_top() per month, cached in data/perp_top{N}_YYYY-MM.json and built once in a background thread with its own
    public client (no keys), so the engine tick never waits for the ~700 calls. get(month) returns the member list, or None
    while it is being built (or failed: retried after 10 min)."""

    def __init__(self, top=30, cache_dir=None, client_factory=None, pause=0.15):
        self.top, self.dir, self.pause = top, cache_dir or DATA_DIR, pause
        self.client_factory = client_factory
        self.lists, self.thread, self.retry_at, self.last_error = {}, None, 0.0, ""

    def path(self, month):
        return os.path.join(self.dir, f"perp_top{self.top}_{month}.json")

    def get(self, month):
        if month in self.lists:
            return self.lists[month]
        try:
            with open(self.path(month), encoding="utf-8") as f:
                d = json.load(f)
            if d.get("month") == month and d.get("top") == self.top and d.get("members"):
                self.lists[month] = list(d["members"])
                return self.lists[month]
        except (OSError, ValueError):
            pass
        self._start(month)
        return None

    def _start(self, month):
        if (self.thread and self.thread.is_alive()) or time.time() < self.retry_at:
            return
        self.thread = threading.Thread(target=self._build, args=(month,), daemon=True, name=f"perp-universe-{month}")
        self.thread.start()

    def _build(self, month):
        try:
            if self.client_factory:
                client = self.client_factory()
            else:
                from .binance_client import BinanceClient
                client = BinanceClient()
            d = build_perp_top(client, month, self.top, self.pause)
            tmp = self.path(month) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path(month))
            self.lists[month] = list(d["members"])
            log.info("perp top-%d for %s built from %d contracts: %s", self.top, month, d["candidates"], ", ".join(d["members"]))
        except Exception as e:
            self.last_error = f"{month}: {e}"[:300]
            self.retry_at = time.time() + 600
            log.warning("perp top-%d for %s failed (retry in 10 min): %s", self.top, month, e)
