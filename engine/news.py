"""News + sentiment: Fear & Greed, free headline feeds, funding rates, lexicon scoring,
optional LLM scoring (Anthropic or any OpenAI-compatible endpoint).

Output regime: score in [-1, 1], plus a 'shock' flag for events that should freeze trading.
"""
import time, json, logging, re, os, html
import xml.etree.ElementTree as ET
import requests

log = logging.getLogger("fable.news")

FEEDS = [
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/"),
    ("Cointelegraph", "https://cointelegraph.com/rss"),
    ("Decrypt", "https://decrypt.co/feed"),
    ("The Block", "https://www.theblock.co/rss.xml"),
]
JSON_NEWS = "https://cryptocurrency.cv/api/news?limit=40"
FNG = "https://api.alternative.me/fng/?limit=1"

POS = {"surge": 2, "soar": 2, "rally": 2, "record high": 3, "all-time high": 3, "ath": 2, "bullish": 2, "approve": 2,
       "approval": 2, "adopt": 1, "adoption": 1, "inflow": 2, "inflows": 2, "buy": 1, "buys": 1, "bought": 1,
       "accumulate": 1, "partnership": 1, "launch": 1, "upgrade": 1, "gain": 1, "gains": 1, "jump": 1, "jumps": 2,
       "rebound": 1, "recover": 1, "recovery": 1, "breakout": 2, "etf": 1, "institutional": 1, "treasury": 1, "rate cut": 2,
       "climb": 1, "climbs": 1, "rises": 1, "rise": 1, "up ": 1, "green": 1, "optimism": 1, "milestone": 1}
NEG = {"crash": 3, "plunge": 3, "plunges": 3, "dump": 2, "dumps": 2, "bearish": 2, "ban": 2, "bans": 2, "lawsuit": 2,
       "sue": 2, "sues": 2, "sec charges": 3, "hack": 3, "hacked": 3, "exploit": 3, "exploited": 3, "drain": 2,
       "outflow": 2, "outflows": 2, "liquidation": 2, "liquidations": 2, "sell-off": 2, "selloff": 2, "sell off": 2,
       "fear": 1, "panic": 3, "collapse": 3, "bankrupt": 3, "bankruptcy": 3, "insolvent": 3, "depeg": 3, "depegs": 3,
       "halts withdrawals": 4, "halt withdrawals": 4, "paused withdrawals": 4, "fraud": 2, "scam": 1, "arrest": 1,
       "tumble": 2, "tumbles": 2, "slump": 2, "slumps": 2, "drop": 1, "drops": 1, "falls": 1, "fall": 1, "slide": 1,
       "slides": 1, "warning": 1, "fine": 1, "fined": 1, "crackdown": 2, "tariff": 1, "rate hike": 2, "red": 1,
       "worst": 2, "lowest": 1, "delist": 2, "delists": 2, "rug": 2, "raises rates": 2, "rate increase": 2,
       "hikes rates": 2, "demand": 1, "ransom": 2, "breach": 2, "stolen": 2, "seized": 1}
SHOCK = ["binance hack", "binance hacked", "binance halts withdrawals", "binance insolven", "tether depeg", "usdt depeg",
         "usdt loses peg", "binance bankrupt", "binance shut", "binance suspend", "sec sues binance", "exchange hack",
         "usdc depeg", "circle insolven", "binance outage", "binance freeze"]


def _score_text(t):
    t = " " + t.lower() + " "
    s = 0.0
    for k, w in POS.items():
        if k in t:
            s += w
    for k, w in NEG.items():
        if k in t:
            s -= w
    return max(-1.0, min(1.0, s / 4.0))


_yen_cache = {"day": None, "data": None}


def _fetch_yen():
    """USD/JPY over the last 10 daily fixes (ECB via frankfurter.app, free). A sharp yen rally is the carry-trade unwind signal
    that hits crypto liquidity; the BOJ policy rate itself is not. Cached per day."""
    day = time.strftime("%Y-%m-%d")
    if _yen_cache["day"] == day:
        return _yen_cache["data"]
    try:
        start = time.strftime("%Y-%m-%d", time.localtime(time.time() - 14 * 86400))
        r = requests.get(f"https://api.frankfurter.app/{start}..?from=USD&to=JPY", timeout=8).json()["rates"]
        days = sorted(r.items())
        rates = [v["JPY"] for _, v in days]
        chg5 = rates[-1] / rates[-6] - 1 if len(rates) >= 6 else 0.0
        _yen_cache.update(day=day, data={"usdjpy": rates[-1], "chg_5d_pct": round(chg5 * 100, 2), "date": days[-1][0]})
    except Exception as e:
        log.debug("yen fetch failed: %s", e)
        _yen_cache.update(day=day, data=None)
    return _yen_cache["data"]


def _fetch_fng():
    try:
        r = requests.get(FNG, timeout=8).json()["data"][0]
        return {"value": int(r["value"]), "label": r["value_classification"]}
    except Exception as e:
        log.debug("fng failed: %s", e)
        return None


def _fetch_json_news():
    out = []
    try:
        r = requests.get(JSON_NEWS, timeout=8, headers={"User-Agent": "claude-fable-bot/1.0"}).json()
        for a in r.get("articles", [])[:40]:
            ts = a.get("pubDate") or ""
            out.append({"title": html.unescape(a.get("title", "")).strip(), "source": a.get("source", "news"),
                        "url": a.get("link", ""), "ts": ts})
    except Exception as e:
        log.debug("json news failed: %s", e)
    return out


def _fetch_rss(name, url):
    out = []
    try:
        r = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0 (claude-fable-bot)"})
        root = ET.fromstring(r.content)
        for item in root.iter("item"):
            title = item.findtext("title") or ""
            link = item.findtext("link") or ""
            ts = item.findtext("pubDate") or ""
            if title:
                out.append({"title": html.unescape(title).strip(), "source": name, "url": link, "ts": ts})
            if len(out) >= 15:
                break
    except Exception as e:
        log.debug("rss %s failed: %s", name, e)
    return out


TICKER_STOP = {"THE", "ONE", "PUMP", "USD", "ALL", "NEW", "TOP", "BIG", "GAS", "APE", "BOME", "ACT", "RAY", "CAT", "DOG", "MOVE", "NOT", "ACH", "FLOW", "MASK", "REZ", "LSK", "HEI", "SYN", "ENA", "HOLO", "MARS", "TRUMP"}
NAME_ALIAS = {"BTC": ["bitcoin"], "ETH": ["ethereum", "ether"], "SOL": ["solana"], "BNB": ["bnb", "binance coin"], "XRP": ["xrp", "ripple"],
              "DOGE": ["dogecoin"], "ADA": ["cardano"], "AVAX": ["avalanche"], "LINK": ["chainlink"], "DOT": ["polkadot"], "TRX": ["tron"],
              "LTC": ["litecoin"], "SHIB": ["shiba inu"], "PEPE": ["pepe"], "SUI": ["sui network", " sui "], "NEAR": ["near protocol"],
              "UNI": ["uniswap"], "AAVE": ["aave"], "ARB": ["arbitrum"], "OP": ["optimism"], "TON": ["toncoin", " ton "], "XLM": ["stellar"],
              "FIL": ["filecoin"], "TAO": ["bittensor"], "ONDO": ["ondo"], "WLD": ["worldcoin"], "ZEC": ["zcash"], "DASH": ["dash coin"],
              "TRUMP": ["trump coin", "$trump"], "ENA": ["ethena"], "POL": ["polygon"], "HBAR": ["hedera"], "APT": ["aptos"], "ATOM": ["cosmos"]}


class NewsReader:
    def __init__(self, cfg, env):
        self.cfg = cfg
        self.env = env
        self.names = {}
        self.universe_bases = []
        self.last = {"fng": None, "headlines": [], "score": 0.0, "shock": False, "shock_reason": "", "summary": "no news yet",
                     "funding": {}, "ts": 0, "llm": None}
        self.seen = {}
        self.last_llm_ts = 0.0
        self.last_llm = None

    def set_universe(self, universe):
        """Know which coins to tag headlines with."""
        try:
            from .universe import gecko_names
            self.names = gecko_names()
        except Exception:
            self.names = {}
        self.universe_bases = [u["base"] for u in universe]

    def tag_coins(self, title):
        t = title
        tl = " " + title.lower() + " "
        found = set()
        for base in self.universe_bases:
            aliases = [a.lower() for a in NAME_ALIAS.get(base, [])]
            name = self.names.get(base)
            if name and len(name) >= 4 and name.lower() not in aliases:
                aliases.append(name.lower())
            if any(a in tl for a in aliases):
                found.add(base)
                continue
            if len(base) >= 3 and base not in TICKER_STOP and re.search(r"(?<![A-Z0-9$])\$?" + re.escape(base) + r"(?![A-Z0-9])", t):
                found.add(base)
        return sorted(found)

    def fetch(self, funding=None):
        fng = _fetch_fng()
        heads = _fetch_json_news()
        for name, url in FEEDS:
            heads += _fetch_rss(name, url)
        # dedupe by title
        uniq = {}
        for h in heads:
            k = re.sub(r"\W+", " ", h["title"].lower())[:80]
            if k and k not in uniq:
                uniq[k] = h
        heads = list(uniq.values())[:60]
        coins = {}
        for h in heads:
            h["score"] = round(_score_text(h["title"]), 2)
            h["coins"] = self.tag_coins(h["title"]) if self.universe_bases else []
            for c in h["coins"]:
                d = coins.setdefault(c, {"n": 0, "sum": 0.0, "max": -1.0, "titles": [], "sources": set()})
                d["n"] += 1
                d["sum"] += h["score"]
                d["max"] = max(d["max"], h["score"])
                d["titles"].append(h["title"][:100])
                d["sources"].add(h["source"])
        for c, d in coins.items():
            d["score"] = round(d["sum"] / d["n"], 2)
            d["sources"] = sorted(d["sources"])
            d["titles"] = d["titles"][:4]
            del d["sum"]
        score = sum(h["score"] for h in heads) / len(heads) if heads else 0.0
        shock = False
        reason = ""
        hits = [h["title"] for h in heads if any(k in h["title"].lower() for k in SHOCK)]
        if len(hits) >= 2:
            shock = True
            reason = "; ".join(hits[:2])
        # the LLM only every llm_interval_min, or right away when the keyword mood turns clearly negative (possible shock)
        now = time.time()
        due = now - self.last_llm_ts >= self.cfg.get("llm_interval_min", 30) * 60 or (score <= self.cfg.get("llm_check_below", -0.3) and now - self.last_llm_ts >= 300)
        if heads and due:
            self.last_llm_ts = now
            self.last_llm = self._llm_score(heads)
        llm = self.last_llm
        if llm:
            score = 0.5 * score + 0.5 * llm.get("score", score)
            if llm.get("shock") and llm.get("score", 0) <= -0.4:   # a real shock also reads as very negative mood
                shock = True
                reason = reason or llm.get("reason", "LLM flagged a market shock")
        if fng:
            score = 0.8 * score + 0.2 * ((fng["value"] - 50) / 50.0)
        yen = _fetch_yen()
        if yen and yen["chg_5d_pct"] <= -3.0:                    # yen up 3%+ in five days: carry unwind risk, lean risk-off
            score -= 0.3
            reason = reason or f"yen rallied {abs(yen['chg_5d_pct']):.1f}% in 5 days (carry-trade unwind risk)"
        score = max(-1.0, min(1.0, score))
        label = "risk-on" if score > 0.15 else "risk-off" if score < -0.15 else "neutral"
        top = sorted(heads, key=lambda h: abs(h["score"]), reverse=True)[:3]
        summary = f"Mood {label} ({score:+.2f})"
        if fng:
            summary += f", Fear&Greed {fng['value']} {fng['label']}"
        if top:
            summary += ". Loudest: " + top[0]["title"][:90]
        self.last = {"fng": fng, "yen": yen, "headlines": heads[:40], "score": round(score, 3), "label": label, "shock": shock,
                     "shock_reason": reason, "summary": summary, "funding": funding or {}, "ts": int(time.time() * 1000),
                     "llm": llm, "count": len(heads), "coins": coins}
        return self.last

    # ---- optional LLM ----
    def _model(self):
        """Small, non-reasoning model for a 3-field JSON: on Groq it has its own daily budget, separate from the big model."""
        m = self.env.get("NEWS_LLM_MODEL")
        if m:
            return m
        if "groq.com" in (self.env.get("LLM_BASE_URL") or ""):
            return "openai/gpt-oss-20b"
        return self.env.get("LLM_MODEL") or "openai/gpt-oss-120b"

    def _llm_score(self, heads):
        titles = "\n".join("- " + h["title"][:140] for h in heads[:35])
        prompt = ("You are a crypto risk analyst. Given these headlines, answer ONLY with JSON: "
                  '{"score": <-1..1 market mood for BTC/ETH over the next 1-3 days>, "shock": <boolean>, "reason": "<8 words>"}. '
                  "Set shock=true ONLY for a systemic event unfolding right now: Binance or another top-5 exchange halting withdrawals "
                  "or being hacked, USDT/USDC losing their peg, a major protocol exploit above $100M, or BTC falling more than 10% in a day. "
                  "Ordinary bad news (rate hikes, lawsuits, small hacks, fintech breaches, regulation talk) is NOT a shock." + chr(10) + chr(10) + titles)
        try:
            if self.env.get("ANTHROPIC_API_KEY"):
                r = requests.post("https://api.anthropic.com/v1/messages", timeout=30,
                                  headers={"x-api-key": self.env["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01",
                                           "content-type": "application/json"},
                                  json={"model": self.env.get("LLM_MODEL") or "claude-haiku-4-5-20251001", "max_tokens": 200,
                                        "messages": [{"role": "user", "content": prompt}]})
                txt = r.json()["content"][0]["text"]
            elif self.env.get("LLM_BASE_URL") and self.env.get("LLM_API_KEY"):
                r = requests.post(self.env["LLM_BASE_URL"].rstrip("/") + "/chat/completions", timeout=30,
                                  headers={"Authorization": "Bearer " + self.env["LLM_API_KEY"], "content-type": "application/json"},
                                  json={"model": self._model(), "max_tokens": 400, "temperature": 0, "reasoning_effort": "low", "response_format": {"type": "json_object"},
                                        "messages": [{"role": "user", "content": prompt}]})
                j = r.json()
                if "choices" not in j:
                    log.warning("LLM scoring failed: %s", str(j)[:200])
                    return None
                txt = j["choices"][0]["message"].get("content") or ""
                if not txt.strip():
                    log.warning("LLM returned empty content (finish=%s)", j["choices"][0].get("finish_reason"))
                    return None
            else:
                return None
            m = re.search(r"\{.*\}", txt, re.S)
            d = json.loads(m.group(0)) if m else None
            if d:
                d["score"] = max(-1.0, min(1.0, float(d.get("score", 0))))
                d["shock"] = bool(d.get("shock"))
            return d
        except Exception as e:
            log.warning("LLM scoring failed: %s", e)
            return None


# ---------------------------------------------------------------- promotions scout
PROMO_API = "https://www.binance.com/bapi/composite/v1/public/cms/article/list/query?type=1&pageNo=1&pageSize=20&catalogId=93"
PROMO_URL = "https://www.binance.com/en/support/announcement/detail/"
REGION_SKIP = ["latam", "cis ", "cis:", "mena", "africa", "turkey", "türkiye", "pakistan", "venezuela", "bahrain", "brazil",
               "argentina", "nigeria", "kenya", "eea", "europe", "japan", "tjs", "ukraine", "kazakhstan", "vietnam", "thailand",
               "indonesia", "philippines", "australia", "new zealand", "uae", "saudi", "egypt", "morocco", "tunisia", "colombia",
               "mexico", "peru", "chile", "south africa", "ghana", "uganda", "tanzania", "korea", "taiwan", "hong kong", "france",
               "italy", "spain", "poland", "germany", "uk ", "united kingdom", "canada", "cameroon", "senegal", "cote", "gulf"]
REGION_KEEP = ["apac", "south asia", "india", "asia", "global"]
EASY = ["learn", "quiz", "points", "simple earn", "flexible", "apr", "feedback", "summer camp", "word of the day", "new user",
        "first trade", "rewards hub", "voucher", "free", "airdrop", "trial fund", "mission", "task", "cashback", "welcome"]
HARD = ["tournament", "competition", "vip", "alpha", "p2p", "on-chain", "wallet", "launchpool", "megadrop", "hodler",
        "stock", "bstock", "options", "invite", "referral", "affiliate", "kol", "iphone", "lottery"]


def _promo_tag(title):
    t = title.lower()
    if not any(k in t for k in REGION_KEEP) and any(k in t for k in REGION_SKIP):
        return "other-region"
    easy = any(k in t for k in EASY)
    hard = any(k in t for k in HARD)
    if easy and not hard:
        return "easy"
    if hard and not easy:
        return "needs-volume"
    return "maybe"


def fetch_promos():
    """Latest Binance activities, tagged by how realistic they are for a small account."""
    try:
        r = requests.get(PROMO_API, timeout=12, headers={"User-Agent": "Mozilla/5.0"})
        arts = r.json()["data"]["catalogs"][0]["articles"]
    except Exception as e:
        log.debug("promo fetch failed: %s", e)
        return None
    out = []
    for a in arts:
        title = a.get("title", "")
        out.append({"title": title, "url": PROMO_URL + a.get("code", ""), "ts": a.get("releaseDate"), "tag": _promo_tag(title)})
    order = {"easy": 0, "maybe": 1, "needs-volume": 2, "other-region": 3}
    out.sort(key=lambda x: (order.get(x["tag"], 9), -(x["ts"] or 0)))
    return out
