"""Brokers: LiveBroker (real Binance) and PaperBroker (simulated fills on real prices).

Both expose the same interface so the engine does not care which one it runs on.
All quantities are floats; formatting to exchange precision happens here.
"""
import os, json, time, logging, math
from .binance_client import BinanceError
from .util import floor_to_step, fmt_qty, fmt_price, decimals_of

log = logging.getLogger("fable.broker")

ALPHA_ACTIVE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "alpha_active.json")


def _alpha_file():
    try:
        with open(ALPHA_ACTIVE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def alpha_inflight(cash_now=None):
    """USD that tools/alpha_trade.py has in an Alpha token mid round trip. Alpha balances are invisible to the API, so without
    this a 45 USD clip reads as a 45 USD loss (and can trip the drawdown halt). Left in place when a run stops holding the token.
    With cash_before in the note, it counts only while Spot+Funding really is down by the clip: a note left by a run that was
    closed before its buy filled (24 Sep: equity read 131 instead of 71) counts nothing."""
    a = _alpha_file()
    amt = float(a.get("inflight_usd") or 0) if time.time() - float(a.get("ts") or 0) < 12 * 3600 else 0.0
    if amt and cash_now is not None and a.get("cash_before") is not None and cash_now > float(a["cash_before"]) - amt * 0.5:
        return 0.0
    return amt


def alpha_running():
    """an Alpha competition run is live (heartbeat within 10 min): its sale proceeds must stay in Spot for the next buy"""
    return time.time() - float(_alpha_file().get("ts") or 0) < 600


# 26 Oct 2026 (owner: "why are you not counting the alpha tokens value in equity"): the Alpha account (tokens bought on the Alpha
# page) is invisible to the API; the engine read 5.48 USDT while the app showed ~136 (and halted on it). tools/alpha_holdings.py
# reads that account in the bot Chrome every 2 h (08:10-22:10 IST) into data/alpha_holdings.json. LiveBroker.sync adds it as
# equity_total = equity + alpha: the basis of the day-open balance, the daily loss cap, the 50% halt, P&L and the dashboard.
# `equity` itself is unchanged (the API wallets + an in-flight clip): position sizing and the churn clips keep it, so illiquid
# Alpha tokens never enlarge a trade. A snapshot older than 6 h is held back against API-side rises (_alpha_guard).
ALPHA_HOLDINGS = os.path.join(os.path.dirname(ALPHA_ACTIVE), "alpha_holdings.json")
ALPHA_FRESH_SEC = 3 * 3600            # older: still counted (the last good read), flagged alpha_stale; never a silent 0
ALPHA_TRUST_SEC = 6 * 3600            # older: the Alpha value is unknown (the tracker stopped); _alpha_guard holds back API-side rises
_ALPHA_LAST = {"mtime": None, "snap": None}
_ALPHA_GUARD = {"ts": None, "e0": None, "peak": None, "hist": []}   # see _alpha_guard; the engine keeps ts/e0/peak in kv


def alpha_holdings():
    """{"usd", "by_sym", "ts"} of the last good read of data/alpha_holdings.json, or None if there never was one. A file that
    cannot be read this instant (the tool replacing it) or a bad one keeps the previous read: no 0 that would read as a loss."""
    try:
        m = os.path.getmtime(ALPHA_HOLDINGS)
    except OSError:
        return _ALPHA_LAST["snap"]
    if m == _ALPHA_LAST["mtime"]:
        return _ALPHA_LAST["snap"]
    for _ in range(3):
        try:
            with open(ALPHA_HOLDINGS, encoding="utf-8") as f:
                d = json.load(f)
            by = {str(k).upper(): float(v["usd"]) for k, v in (d.get("tokens") or {}).items()}
            usd, ts = float(d["alpha_usd"]), float(d["ts"])
            if not all(math.isfinite(x) and x >= 0 for x in [usd, ts, *by.values()]) or abs(sum(by.values()) - usd) > 0.01:
                raise ValueError(f"alpha_usd {usd} does not match its tokens")
            _ALPHA_LAST.update(mtime=m, snap={"usd": usd, "by_sym": by, "ts": ts})
            break
        except PermissionError:                                   # Windows: the tool's replace in this instant; next try
            time.sleep(0.05)
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
            log.warning("alpha holdings file unreadable (%s): the last good read stays counted", e)
            _ALPHA_LAST["mtime"] = m                              # once per bad file, not every tick
            break
    return _ALPHA_LAST["snap"]


def alpha_counted(inflight, now=None, equity=None):
    """(USD to add to `equity`, facts) for the whole Alpha account. `equity` already holds alpha_trade's in-flight clip (inflight =
    alpha_inflight()). A note newer than the snapshot means Alpha trading since: the note's token is the note's (alpha_trade sells
    every unit of its token before it buys) and the rest of the account is the snapshot's. Otherwise the snapshot already shows
    whatever the note counts (its tokens while held, or nothing once sold and the USDT is in Funding): the account is the
    snapshot and the clip comes out once (20 Oct: a leftover note lapsed after 12 h and halted the engine; a snapshot keeps
    counting held tokens for as long as they are held). equity (LiveBroker.sync passes it): the API side, for _alpha_guard once
    the snapshot is older than ALPHA_TRUST_SEC; None = no guard (the call without it)."""
    s = alpha_holdings()
    if not s:
        return 0.0, {"alpha_usd": 0.0, "alpha_ts": None, "alpha_stale": None, "alpha_age_h": None, "alpha_unknown": None,
                     "alpha_held_back": 0.0}
    now = time.time() if now is None else now
    note = _alpha_file()
    excl = 0.0                                                    # the note's token, left out of the snapshot (note newer)
    if float(note.get("ts") or 0) > s["ts"]:
        excl = s["by_sym"].get(str(note.get("sym") or "").upper(), 0.0)
        usd = s["usd"] - excl
        add = usd
    else:
        usd = s["usd"]
        add = usd - inflight
    held = 0.0
    if equity is not None:
        add, held = _alpha_guard(add, equity, s["ts"], now, credit=excl)
    return add, {"alpha_usd": round(usd, 4), "alpha_ts": s["ts"], "alpha_stale": now - s["ts"] >= ALPHA_FRESH_SEC,
                 "alpha_age_h": round((now - s["ts"]) / 3600, 2), "alpha_unknown": now - s["ts"] >= ALPHA_TRUST_SEC,
                 "alpha_held_back": round(held, 4)}


def _alpha_guard(add, equity, snap_ts, now, credit=0.0):
    """(add after the hold-back, the hold-back). 26 Oct, engine-reviewer: a snapshot older than ALPHA_TRUST_SEC (6 h: the tracker
    stopped, is logged out, the page changed, or its sanity check keeps refusing reads) no longer tells what the Alpha account
    holds. Money that left it since (a sale in the app pays into Funding, which `equity` counts) would be counted twice for as
    long as the tracker stays down, and that double count would hide a real loss of up to the Alpha value from the daily loss
    cap and the 50% halt. So from that age on, every rise of the API side (`equity`) above its level at the snapshot's first
    sight (e0) is taken as Alpha money moved over and held back from the Alpha value, up to all of it; the hold-back follows the
    highest API side since e0 (kept as the median of its last 5 readings, the halt's own filter, so one bad reading never stays;
    this tick's own reading counts for this tick) and never shrinks before a fresh snapshot, so a later fall of `equity` (a real
    loss after a sale) shows in full.
    What that means: equity_total never rises above the last fresh total (e0 + the snapshot) unless the API side alone does;
    the tracker's normal 22:10 -> 08:10 IST gap has it on from 04:10 IST, and the UTC day opens at 05:30 IST inside it (that
    opening balance is short by any API-side gain since 22:10, which the 08:10 snapshot gives back); API-side gains, deposits
    included, do not count while it is on: a deposit recorded in that window reads as a loss of its size (at most the Alpha
    value: it can block new entries by the loss cap until the next snapshot; on its own it cannot trip the 50% halt, but that
    money spent on Alpha tokens in the app before a fresh snapshot, or an Alpha sale + buy (a rotation), reads as a loss of the
    buy and can: run tools/alpha_holdings.py after any Alpha buy or sell); Alpha PRICE moves stay unseen, as between any two
    snapshots. Below 6 h nothing is held back (the 2-hourly snapshots; a sale shows twice until the next one, as documented in
    the 26 Oct commit).
    credit (engine-reviewer 26 Oct, second pass): the snapshot value of alpha_trade's note token when the note is newer than the
    snapshot (alpha_counted already left that token out): an API-side rise up to that much is that token's own sale or its
    in-flight count, never held back a second time (a run on a held token read as a false loss of up to the rest of the account)."""
    g = _ALPHA_GUARD
    g["hist"] = (list(g.get("hist") or []) + [float(equity)])[-5:]
    med = sorted(g["hist"])[len(g["hist"]) // 2]
    if g.get("ts") != snap_ts or g.get("e0") is None:             # a new snapshot: the API side's level when it was first counted
        g.update(ts=snap_ts, e0=med, peak=med)
    elif len(g["hist"]) >= 3:                                     # one bad reading never moves the peak (it never shrinks back)
        g["peak"] = max(float(g["peak"] if g.get("peak") is not None else med), med)
    if now - snap_ts < ALPHA_TRUST_SEC or add <= 0:
        return add, 0.0
    held = min(add, max(0.0, max(float(g["peak"]), float(equity)) - float(g["e0"]) - float(credit)))
    return add - held, held


def alpha_guard_state():
    """the guard's reference for the engine's kv (alpha_guard_live): kept across restarts, so a sale between the snapshot and a
    restart is still held back"""
    return {k: _ALPHA_GUARD.get(k) for k in ("ts", "e0", "peak")}


def alpha_guard_restore(d):
    """back from kv at boot; anything unreadable is ignored (the next snapshot sets a fresh reference)"""
    try:
        if d and all(isinstance(d.get(k), (int, float)) and math.isfinite(d[k]) for k in ("ts", "e0", "peak")):
            _ALPHA_GUARD.update(ts=float(d["ts"]), e0=float(d["e0"]), peak=max(float(d["peak"]), float(d["e0"])))
    except (AttributeError, TypeError):
        pass


def _is_fut(pos):
    """the venue decides how a position is closed/stopped: longs can live on futures too (30 Sep 2026); old rows lack 'venue'"""
    return (pos.get("venue") or ("spot" if pos["side"] == "long" else "fut")) == "fut"


def _close_side(side):
    return "SELL" if side == "long" else "BUY"


SPOT_FEE = 0.001
FUT_FEE = 0.0005
PAPER_SLIP = 0.0005
PAPER_EARN_APR = 0.035

# Exchange disaster stop (owner OK 8 Oct 2026, research report 5.1 item 6b). A spot long whose software stop sits further below
# the price than Binance's PERCENT_PRICE_BY_SIDE band allows (askMultiplierDown 0.8 x the 5-minute average price, i.e. ~20%)
# used to have NO exchange order at all (NEAR/ORCA, 25-28% stops): with the laptop or engine down nothing protected it. Such a
# position now carries a STOP_LOSS_LIMIT whose limit sits just inside the band (band_margin_pct above it, about -19.8%) and whose
# trigger sits limit_gap_pct above the limit (about -19.4%), never below the software stop. The software stop stays the primary
# stop; the backstop only ever moves UP (tightening only), is cancelled with the position (close_position cancels every order on
# the symbol) and is re-adopted after a restart (its id is saved as stop_order_id "bs:<orderId>@<trigger>"; an order whose id was
# lost is found again by its clientOrderId tag instead of being placed twice).
BACKSTOP_DEFAULTS = {"enabled": True, "band_margin_pct": 0.2, "limit_gap_pct": 0.6,
                     "trail": True,              # when the software stop trails, lift the backstop to the new band edge (up only);
                                                 # false: it stays where it was first placed until the stop itself fits the band
                     "retry_sec": 120,           # an exchange rejection is retried after this long (alerted once per alert_sec)
                     "alert_sec": 1800,
                     "skip_retry_sec": 1800}     # a plan that cannot work (below the exchange minimum) is re-checked this often
STOP_TAG, BACKSTOP_TAG = "fbst", "fbbs"          # newClientOrderId prefixes of the engine's spot stops / disaster stops
STOP_TYPES = ("STOP_LOSS_LIMIT", "STOP_LOSS")


def backstop_params(cfg=None):
    p = dict(BACKSTOP_DEFAULTS)
    if cfg:
        p.update({k: v for k, v in cfg.items() if k in BACKSTOP_DEFAULTS})
    return p


def ceil_to_tick(value, tick):
    """Round UP to a multiple of tick: a sell stop's limit and trigger may only move towards the price, never away from it."""
    if tick <= 0:
        return value
    return round(math.ceil(value / tick - 1e-9) * tick, decimals_of(tick))


def parse_spot_sid(sid):
    """A spot position's stop_order_id -> (order id or None, trigger or None, is_backstop).
    '123' = a plain exchange stop at the software stop; 'bs:123@0.806' = an exchange disaster stop triggering at 0.806."""
    s = str(sid or "")
    if not s:
        return None, None, False
    if s.startswith("bs:"):
        oid, _, trig = s[3:].partition("@")
        try:
            return int(oid), (float(trig) if trig else None), True
        except ValueError:
            return None, None, True
    try:
        return int(s), None, False
    except ValueError:
        return None, None, False


_SEQ = [0]


def _client_id(tag):
    _SEQ[0] = (_SEQ[0] + 1) % 10000
    return f"{tag}-{int(time.time() * 1000)}-{_SEQ[0]}"


def _base(symbol):
    return symbol[:-4] if symbol.endswith("USDT") else symbol


class BrokerBase:
    mode = "base"

    def __init__(self, client, symbols, leverage=3):
        self.client = client
        self.symbols = symbols
        self.leverage = leverage
        self.filters = {}
        self.futures_ok = False
        self.earn_ok = False
        self.earn_product = None
        self.earn_apr = None
        self.last_error = ""

    def load_filters(self):
        ei = self.client.spot_exchange_info(self.symbols)
        for s in ei["symbols"]:
            f = {x["filterType"]: x for x in s["filters"]}
            pp = f.get("PERCENT_PRICE_BY_SIDE", {})
            self.filters.setdefault(s["symbol"], {})["spot"] = {
                "step": float(f["LOT_SIZE"]["stepSize"]), "min_qty": float(f["LOT_SIZE"]["minQty"]),
                "min_notional": float(f.get("NOTIONAL", {}).get("minNotional", 5)),
                "tick": float(f["PRICE_FILTER"]["tickSize"]), "base": s["baseAsset"],
                "ask_down": float(pp.get("askMultiplierDown", 0.2)), "ask_up": float(pp.get("askMultiplierUp", 5))}
        try:
            fi = self.client.fut_exchange_info()
            for x in fi["symbols"]:
                if x["symbol"] in self.symbols:
                    f = {y["filterType"]: y for y in x["filters"]}
                    self.filters.setdefault(x["symbol"], {})["fut"] = {
                        "step": float(f["LOT_SIZE"]["stepSize"]), "min_qty": float(f["LOT_SIZE"]["minQty"]),
                        "min_notional": float(f.get("MIN_NOTIONAL", {}).get("notional", 5)),
                        "tick": float(f["PRICE_FILTER"]["tickSize"])}
        except Exception as e:
            log.warning("futures exchange info failed: %s", e)
        return self.filters

    def filt(self, symbol, venue):
        return self.filters.get(symbol, {}).get(venue)

    def ensure_filter(self, symbol):
        """Filters for a symbol outside the universe (campaign pairs)."""
        if self.filt(symbol, "spot"):
            return True
        try:
            ei = self.client.spot_exchange_info([symbol])
            for x in ei["symbols"]:
                f = {y["filterType"]: y for y in x["filters"]}
                pp = f.get("PERCENT_PRICE_BY_SIDE", {})
                self.filters.setdefault(x["symbol"], {})["spot"] = {
                    "step": float(f["LOT_SIZE"]["stepSize"]), "min_qty": float(f["LOT_SIZE"]["minQty"]),
                    "min_notional": float(f.get("NOTIONAL", {}).get("minNotional", 5)),
                    "tick": float(f["PRICE_FILTER"]["tickSize"]), "base": x["baseAsset"],
                    "ask_down": float(pp.get("askMultiplierDown", 0.2)), "ask_up": float(pp.get("askMultiplierUp", 5))}
            return bool(self.filt(symbol, "spot"))
        except Exception as e:
            log.warning("filters for %s failed: %s", symbol, e)
            return False

    def ensure_fut_filter(self, symbol):
        """USDT-M filters for a perpetual outside the universe (promo-desk futures campaigns, 14 Oct 2026: load_filters() only loads
        universe pairs, so a clip on e.g. METUSDT failed with 'no futures filters'). Plain PERPETUAL contracts only: TradFi stock
        perps need a separate agreement. Loaded on demand, kept until the next restart."""
        if self.filt(symbol, "fut"):
            return True
        try:
            for x in self.client.fut_exchange_info()["symbols"]:
                if x["symbol"] == symbol and x.get("status") == "TRADING" and x.get("contractType") == "PERPETUAL":
                    f = {y["filterType"]: y for y in x["filters"]}
                    self.filters.setdefault(symbol, {})["fut"] = {
                        "step": float(f["LOT_SIZE"]["stepSize"]), "min_qty": float(f["LOT_SIZE"]["minQty"]),
                        "min_notional": float(f.get("MIN_NOTIONAL", {}).get("notional", 5)),
                        "tick": float(f["PRICE_FILTER"]["tickSize"])}
            return bool(self.filt(symbol, "fut"))
        except Exception as e:
            log.warning("futures filters for %s failed: %s", symbol, e)
            return False


# =====================================================================
class PaperBroker(BrokerBase):
    mode = "paper"

    def __init__(self, client, symbols, start_usdt=100.0, leverage=3, saved=None):
        super().__init__(client, symbols, leverage)
        self.cash = start_usdt
        self.holdings = {}
        self.earn = 0.0
        self.fut_wallet = 0.0
        self.fut_pos = {}          # symbol -> {qty, entry}
        self.stops = {}            # pos_id -> stop price
        self.last_accrual = time.time()
        self.futures_ok = True
        self.earn_ok = True
        self.earn_apr = PAPER_EARN_APR
        self._next_id = 1
        if saved:
            self.cash = saved.get("cash", self.cash)
            self.holdings = saved.get("holdings", {})
            self.earn = saved.get("earn", 0.0)
            self.fut_wallet = saved.get("fut_wallet", 0.0)
            self.fut_pos = saved.get("fut_pos", {})
            self.stops = {int(k): v for k, v in saved.get("stops", {}).items()}
            self._next_id = saved.get("next_id", 1)

    def to_dict(self):
        return {"cash": self.cash, "holdings": self.holdings, "earn": self.earn, "fut_wallet": self.fut_wallet,
                "fut_pos": self.fut_pos, "stops": self.stops, "next_id": self._next_id}

    def setup_futures(self):
        return True

    def sync(self, prices, full=False):
        now = time.time()
        if self.earn > 0:
            self.earn += self.earn * PAPER_EARN_APR * (now - self.last_accrual) / (365 * 86400)
        self.last_accrual = now
        holdings_value = sum(q * prices.get(a + "USDT", 0.0) for a, q in self.holdings.items())
        unreal = 0.0
        fpos = []
        for s, p in self.fut_pos.items():
            mark = prices.get(s, p["entry"])
            u = (p["entry"] - mark) * p["qty"] if p["qty"] > 0 else 0.0  # short only
            unreal += u
            fpos.append({"symbol": s, "amt": -p["qty"], "entry": p["entry"], "mark": mark, "unrealized": u, "liq": 0.0})
        equity = self.cash + self.earn + holdings_value + self.fut_wallet + unreal
        return {"spot_usdt_free": self.cash, "spot_usdt_locked": 0.0, "holdings": dict(self.holdings),
                "holdings_value": holdings_value, "earn_usdt": self.earn, "fut_wallet": self.fut_wallet,
                "fut_available": self.fut_wallet, "fut_unrealized": unreal, "fut_positions": fpos, "equity": equity}

    def ensure_cash(self, usdt):
        if self.cash >= usdt:
            return True
        need = usdt - self.cash + 0.5
        take = min(need, self.earn)
        if take > 0:
            self.earn -= take
            self.cash += take
            log.info("paper: redeemed %.2f from Earn", take)
        return self.cash >= usdt

    def open_long(self, symbol, quote_usdt, stop, price):
        f = self.filt(symbol, "spot")
        px = price * (1 + PAPER_SLIP)
        qty = floor_to_step(quote_usdt / px, f["step"])
        notional = qty * px
        if notional < f["min_notional"] or qty <= 0:
            raise RuntimeError("paper: below min notional")
        if not self.ensure_cash(notional):
            raise RuntimeError("paper: insufficient cash")
        fee = notional * SPOT_FEE
        self.cash -= notional + fee
        base = _base(symbol)
        self.holdings[base] = self.holdings.get(base, 0.0) + qty
        oid = self._next_id; self._next_id += 1
        self.stops[oid] = stop
        return {"qty": qty, "entry": px, "fees": fee, "stop_order_id": str(oid), "notional": notional, "venue": "spot"}

    def open_short(self, symbol, qty, stop, price, leverage=None):
        f = self.filt(symbol, "fut")
        qty = floor_to_step(qty, f["step"])
        px = price * (1 - PAPER_SLIP)
        notional = qty * px
        margin = notional / self.leverage * 1.1 + 1
        if self.fut_wallet < margin:
            need = margin - self.fut_wallet
            if not self.ensure_cash(need):
                raise RuntimeError("paper: insufficient cash for margin")
            self.cash -= need
            self.fut_wallet += need
        fee = notional * FUT_FEE
        self.fut_wallet -= fee
        self.fut_pos[symbol] = {"qty": qty, "entry": px}
        oid = self._next_id; self._next_id += 1
        self.stops[oid] = stop
        return {"qty": qty, "entry": px, "fees": fee, "stop_order_id": str(oid), "notional": notional, "venue": "fut"}

    def _fill_long_exit(self, symbol, qty, px):
        base = _base(symbol)
        have = self.holdings.get(base, 0.0)
        qty = min(qty, have)
        fee = qty * px * SPOT_FEE
        self.cash += qty * px - fee
        self.holdings[base] = have - qty
        if self.holdings[base] <= 1e-12:
            self.holdings.pop(base, None)
        return fee

    def _fill_short_exit(self, symbol, px):
        p = self.fut_pos.pop(symbol, None)
        if not p:
            return 0.0
        pnl = (p["entry"] - px) * p["qty"]
        fee = p["qty"] * px * FUT_FEE
        self.fut_wallet += pnl - fee
        # sweep futures wallet back to spot
        self.cash += self.fut_wallet
        self.fut_wallet = 0.0
        return fee

    def close_position(self, pos, price):
        self.stops.pop(int(pos["stop_order_id"]), None) if pos.get("stop_order_id") else None
        if pos["side"] == "long":
            px = price * (1 - PAPER_SLIP)
            fee = self._fill_long_exit(pos["symbol"], pos["qty"], px)
        else:
            px = price * (1 + PAPER_SLIP)
            fee = self._fill_short_exit(pos["symbol"], px)
        return {"exit": px, "fees": fee}

    def replace_stop(self, pos, new_stop, price=None):
        if pos.get("stop_order_id"):
            self.stops[int(pos["stop_order_id"])] = new_stop
            return pos["stop_order_id"]
        oid = self._next_id; self._next_id += 1
        self.stops[oid] = new_stop
        return str(oid)

    def check_stop(self, pos, price):
        stop = self.stops.get(int(pos["stop_order_id"])) if pos.get("stop_order_id") else pos["stop"]
        if pos["side"] == "long" and price <= stop:
            px = stop * (1 - PAPER_SLIP)
            fee = self._fill_long_exit(pos["symbol"], pos["qty"], px)
            self.stops.pop(int(pos["stop_order_id"]), None)
            return {"exit": px, "fees": fee, "why": "stop"}
        if pos["side"] == "short" and price >= stop:
            px = stop * (1 + PAPER_SLIP)
            fee = self._fill_short_exit(pos["symbol"], px)
            self.stops.pop(int(pos["stop_order_id"]), None)
            return {"exit": px, "fees": fee, "why": "stop"}
        return None

    def earn_deposit(self, amount):
        amount = min(amount, self.cash)
        if amount <= 0:
            return 0.0
        self.cash -= amount
        self.earn += amount
        return amount

    def earn_redeem(self, amount):
        amount = min(amount, self.earn)
        self.earn -= amount
        self.cash += amount
        return amount


# =====================================================================
class LiveBroker(BrokerBase):
    mode = "live"

    def __init__(self, client, symbols, leverage=3, backstop=None):
        super().__init__(client, symbols, leverage)
        self._earn_cache = (0.0, 0.0)  # (value, ts)
        self._earn_usdt = 0.0          # the USDT flexible position alone (the only one ensure_cash can redeem)
        self._fee = (SPOT_FEE, 0.0)    # (spot taker rate actually charged, ts)
        self._px_cache = {}            # asset -> (usdt price, ts) for valuing commissions paid in BNB etc.
        self.backstop = backstop_params(backstop)   # exchange disaster stops for spot longs beyond the band (config disaster_stop)
        self._bs_wait = {}             # symbol -> (retry not before, last alert ts): failed placements back off, alerts stay rare
        self.alert = None              # engine hook: placement failures reach the dashboard errors + events, not just the log

    def _alert(self, msg):
        """A protective order could not be placed or moved (5 Oct lesson: four futures stops failed silently for two days)."""
        log.error(msg)
        self.last_error = msg[:160]
        if self.alert:
            try:
                self.alert(msg)
            except Exception:
                pass

    # ---- fees ----
    def fee_rate(self):
        """Spot taker rate the account really pays: commissionRates.taker x 0.75 when 'pay fees in BNB' is on and BNB is held."""
        rate, ts = self._fee
        if time.time() - ts > 600:
            try:
                acct = self.client.spot_account()
                rate = float((acct.get("commissionRates") or {}).get("taker") or SPOT_FEE)
                bnb = next((float(b["free"]) + float(b["locked"]) for b in acct.get("balances", []) if b["asset"] == "BNB"), 0.0)
                if bnb > 0:
                    burn = self.client.spot_get("/sapi/v1/bnbBurn", {}, signed=True)
                    if burn.get("spotBNBBurn"):
                        rate *= 0.75
                self._fee = (rate, time.time())
            except BinanceError as e:
                log.debug("fee rate check failed: %s", e)
                self._fee = (rate, time.time())
        return rate

    def asset_usdt(self, asset):
        """USDT value of one unit of an asset (for commissions paid in BNB or the base coin)."""
        if asset in ("USDT", "FDUSD", "USDC", "USD1", "TUSD"):
            return 1.0
        px, ts = self._px_cache.get(asset, (0.0, 0.0))
        if time.time() - ts > 300:
            try:
                px = float(self.client.spot_prices([asset + "USDT"]).get(asset + "USDT") or 0.0)
            except BinanceError:
                px = px or 0.0
            self._px_cache[asset] = (px, time.time())
        return px

    def fills_fee(self, fills, base=None, base_px=0.0, fallback_quote=0.0):
        """Commission of an order's fills in USDT, whatever asset it was charged in; falls back to the real rate."""
        total, seen = 0.0, False
        for x in fills or []:
            c, a = float(x.get("commission", 0) or 0), x.get("commissionAsset", "")
            seen = True
            total += c * (base_px if (base and a == base and base_px) else self.asset_usdt(a))
        return total if seen else fallback_quote * self.fee_rate()

    # ---- setup ----
    def setup_futures(self):
        ok = True
        for s in self.symbols:
            if not self.filt(s, "fut"):
                continue
            try:
                self.client.fut_set_isolated(s)
            except BinanceError as e:
                # -4046 already isolated; -4067/-4048: a symbol with an open position/orders can't switch margin type (5 Oct: NIGHT's
                # stop made this 'fail' and the whole account read as futures-off: wallet uncounted, no futures entries). Not fatal.
                if e.code not in (-4046, -4067, -4048):
                    log.warning("futures setup %s failed: %s", s, e)
                    ok = False
                    self.last_error = f"futures: {e.msg}"
                    break
            try:
                self.client.fut_set_leverage(s, self.leverage)
            except BinanceError as e:
                if self._fut_position_open(s):
                    # a position there refuses the leverage change (a 20x churn / points clip that a restart cut short is closed by
                    # its clean-up on the first tick): not a reason to read the whole account as futures-off (wallet and its P&L
                    # uncounted in equity). Every entry re-asserts the leverage first and refuses to trade if that fails (_open_fut).
                    log.warning("futures leverage %s not set (%s): a position is open there; entries re-assert it", s, e)
                    continue
                log.warning("futures leverage %s failed: %s", s, e)
                ok = False
                self.last_error = f"futures: {e.msg}"
                break
        self.futures_ok = ok
        return ok

    def _fut_position_open(self, symbol):
        try:
            return any(p["symbol"] == symbol and float(p.get("amt") or 0) for p in self.client.fut_positions())
        except Exception:
            return False

    def setup_earn(self):
        try:
            rows = self.client.earn_flexible_products("USDT").get("rows", [])
            for r in rows:
                if r.get("canPurchase") and r.get("canRedeem"):
                    self.earn_product = r["productId"]
                    self.earn_apr = float(r.get("latestAnnualPercentageRate", 0))
                    self.earn_ok = True
                    return True
        except BinanceError as e:
            log.warning("Simple Earn unavailable: %s", e)
            self.last_error = f"earn: {e.msg}"
        self.earn_ok = False
        return False

    # ---- account ----
    def sweep_funding(self):
        """Move any USDT sitting in the Funding wallet to Spot so the engine can use it. Returns amount moved."""
        try:
            amt = self.client.funding_assets().get("USDT", 0.0)
            amt = math.floor(amt * 100) / 100
            if amt >= 1.0:
                self.client.transfer("FUNDING_MAIN", "USDT", amt)
                log.info("swept %.2f USDT Funding -> Spot", amt)
                return amt
        except BinanceError as e:
            log.warning("funding sweep failed: %s", e)
        return 0.0

    def earn_balance(self, force=False):
        val, ts = self._earn_cache
        if not self.earn_ok:
            return 0.0
        if force or time.time() - ts > 300:
            try:
                val = 0.0
                for asset in ("USDT", "USDC", "USD1"):
                    rows = self.client.earn_flexible_position(asset).get("rows", [])
                    amt = sum(float(r.get("totalAmount", 0)) for r in rows)
                    val += amt
                    if asset == "USDT":
                        self._earn_usdt = amt
                self._earn_cache = (val, time.time())
            except BinanceError as e:
                log.warning("earn position failed: %s", e)
        return val

    def sync(self, prices, full=False):
        bal = self.client.spot_balances()
        usdt = bal.get("USDT", {"free": 0.0, "locked": 0.0})
        holdings = {}
        for b, v in bal.items():                      # every coin with a USDT price counts (campaign pairs too), so a churn clip
            if b == "USDT" or b.startswith("LD"):     # mid-flight never looks like a loss; LD* are Earn wrapper tokens (counted as Earn)
                continue
            q = v["free"] + v["locked"]
            if q * prices.get(b + "USDT", 0) >= 1.0:
                holdings[b] = q
        holdings_value = sum(q * prices.get(a + "USDT", 0.0) for a, q in holdings.items())
        fut_wallet = fut_avail = unreal = 0.0
        fpos = []
        if self.futures_ok:
            try:
                fb = self.client.fut_balances().get("USDT", {})
                fut_wallet = fb.get("balance", 0.0)
                fut_avail = fb.get("available", 0.0)
                fpos = self.client.fut_positions()
                unreal = sum(p["unrealized"] for p in fpos)
            except BinanceError as e:
                log.warning("futures sync failed: %s", e)
        earn = self.earn_balance(force=True)          # fresh every tick: a cached value double counts a redemption in progress
        fa = {}
        try:                                          # USDT parked in Funding (a transfer made in the app) is still ours: counting it
            fa = self.client.funding_assets()         # stops a Spot->Funding move reading as a loss. 29 Sep 23:30: an Alpha sale paid
            funding_usdt = float(fa.get("USDT", 0.0) or 0.0)
            funding = sum(float(fa.get(s, 0.0) or 0.0) for s in ("USDT", "USDC", "FDUSD", "USD1", "TUSD"))   # 178 USDC into Funding,
            # uncounted, equity read 84 instead of 262 and the 50% halt flattened every position. Stablecoins count 1:1.
        except BinanceError as e:
            funding = funding_usdt = 0.0
            log.debug("funding balance failed: %s", e)
        q = str(_alpha_file().get("quote") or "USDT").upper()
        if q == "USDT":
            cash_now = usdt["free"] + usdt["locked"] + funding_usdt          # the Alpha tool's cash_before is in its quote coin
            if not alpha_running():           # run over: the engine may have parked the sale proceeds in Earn (30 Sep 02:16: a stopped
                cash_now += self._earn_usdt   # run's note + 162 USDT parked in Earn read as 257 still in AEON; equity 516 instead of 259)
        else:                                 # 28 Oct: a USDC run (AXIS trades against USDC only): its cash test reads that coin's Spot
            qb = bal.get(q, {"free": 0.0, "locked": 0.0})                    # + Funding (the engine parks only USDT in Earn)
            cash_now = qb["free"] + qb["locked"] + float(fa.get(q, 0.0) or 0.0)
        alpha = alpha_inflight(cash_now)
        margin = self.margin_value(prices)
        equity = usdt["free"] + usdt["locked"] + holdings_value + earn + fut_wallet + unreal + funding + alpha + margin
        add, alpha_facts = alpha_counted(alpha, equity=equity)    # the Alpha account (tools/alpha_holdings.py): equity_total only
        return {"spot_usdt_free": usdt["free"], "spot_usdt_locked": usdt["locked"], "holdings": holdings, "alpha_inflight": alpha,
                "holdings_value": holdings_value, "earn_usdt": earn, "earn_usdt_only": self._earn_usdt, "fut_wallet": fut_wallet,
                "fut_available": fut_avail, "fut_unrealized": unreal, "fut_positions": fpos, "margin_value": margin, "equity": equity,
                "equity_total": equity + add, **alpha_facts}

    def margin_value(self, prices):
        """Cross margin wallet at USDT prices, net of any loan (14 Oct 2026: the promo churn's margin clips park USDT and coins
        there; uncounted, a 100 USDT clip would read as a 49% loss against the 50% halt). A failed read keeps the last value for
        2 minutes only: older, the clip's sweep may already have moved that USDT back to Spot, and counting it twice would hide a
        real loss from the halt rule."""
        try:
            v = 0.0
            for a in self.client.margin_account().get("userAssets", []):
                n = float(a.get("netAsset") or 0)
                if n:
                    v += n if a["asset"] in ("USDT", "USDC", "FDUSD") else n * prices.get(a["asset"] + "USDT", 0.0)
            self._margin_val = (v, time.time())
        except Exception as e:
            log.warning("margin balance failed: %s", e)
        v, ts = getattr(self, "_margin_val", (0.0, 0.0))
        return v if time.time() - ts <= 120 else 0.0

    def _spot_free(self, asset):
        return self.client.spot_balances().get(asset, {"free": 0.0})["free"]

    def ensure_cash(self, usdt):
        free = self._spot_free("USDT")
        if free >= usdt:
            return True
        if not self.earn_ok:
            return False
        need = round(usdt - free + 0.5, 2)
        self.earn_balance(force=True)
        have = self._earn_usdt                     # only the USDT product can be redeemed straight into USDT
        if have <= 0:
            return False
        try:
            self.client.earn_redeem(self.earn_product, amount=min(need, math.floor(have * 100) / 100))
            log.info("redeemed %.2f USDT from Simple Earn", need)
            for _ in range(6):
                time.sleep(2)
                if self._spot_free("USDT") >= usdt:
                    self._earn_cache = (0.0, 0.0)
                    return True
        except BinanceError as e:
            log.warning("earn redeem failed: %s", e)
        return self._spot_free("USDT") >= usdt

    # ---- trading ----
    def open_long(self, symbol, quote_usdt, stop, price):
        f = self.filt(symbol, "spot")
        quote = math.floor(quote_usdt * 100) / 100
        if not self.ensure_cash(quote * 1.001):
            raise RuntimeError("insufficient USDT")
        r = self.client.spot_market_buy_quote(symbol, quote)
        executed = float(r.get("executedQty", 0))
        cum = float(r.get("cummulativeQuoteQty", 0))
        if executed <= 0:
            raise RuntimeError(f"buy not filled: {r}")
        entry = cum / executed
        base = f["base"]
        base_fee = sum(float(x["commission"]) for x in r.get("fills", []) if x.get("commissionAsset") == base)
        fees_usdt = self.fills_fee(r.get("fills"), base, entry, cum)
        net_qty = executed - base_fee
        time.sleep(0.5)
        free = self._spot_free(base)
        qty = floor_to_step(min(net_qty, free), f["step"])
        oid = None
        if self.spot_stop_in_range(symbol, stop, entry):
            try:
                oid = self._place_spot_stop(symbol, qty, stop)
            except BinanceError as e:
                log.error("stop placement failed for %s: %s", symbol, e)
        else:
            log.info("%s: stop %.6g is further below price than the exchange allows; the engine manages it in software and an "
                     "exchange disaster stop guards the band edge", symbol, stop)
            oid = self.place_backstop({"symbol": symbol, "stop": stop, "qty": qty}, entry, qty=qty)
        return {"qty": qty, "entry": entry, "fees": fees_usdt, "stop_order_id": oid, "notional": cum, "venue": "spot"}

    def spot_stop_in_range(self, symbol, stop, price):
        """Binance rejects sell stops below askMultiplierDown x price (usually 0.8x = 20% below)."""
        f = self.filt(symbol, "spot") or {}
        return stop * 0.994 >= price * f.get("ask_down", 0.2) * 1.02

    def _place_spot_stop(self, symbol, qty, stop):
        f = self.filt(symbol, "spot")
        limit = stop * 0.994
        r = self.client.spot_stop_loss_limit_sell(symbol, fmt_qty(qty, f["step"]), fmt_price(stop, f["tick"]), fmt_price(limit, f["tick"]),
                                                  client_id=_client_id(STOP_TAG))
        return str(r["orderId"])

    # ---- exchange disaster stop (spot longs whose software stop is beyond the PERCENT_PRICE_BY_SIDE band) ----
    def _avg_price(self, symbol):
        try:
            return self.client.spot_avg_price(symbol)
        except (BinanceError, KeyError, TypeError, ValueError) as e:
            log.debug("avg price %s failed: %s", symbol, e)
            return None

    def _band_limit(self, symbol, price, avg=None):
        """The lowest sell limit PERCENT_PRICE_BY_SIDE accepts now (askMultiplierDown x the 5-minute average), plus band_margin_pct,
        rounded up. The average sits ABOVE the last price in a falling market, so the higher of the two is used (unknown: +1 %)."""
        f = self.filt(symbol, "spot") or {}
        ref = max(price, avg) if avg else price * 1.01
        return ceil_to_tick(ref * f.get("ask_down", 0.2) * (1 + self.backstop["band_margin_pct"] / 100.0), f.get("tick", 0.0))

    def backstop_plan(self, symbol, qty, stop, price, avg=None):
        """Where the disaster stop goes now: {'trigger', 'limit', 'qty'} or {'error': why}. The band is measured from the
        exchange's 5-minute average price, which sits ABOVE the last price in a falling market, so the higher of the two is used
        (unknown average: last price + 1 %). Trigger and limit are rounded up (towards the price), never down."""
        f = self.filt(symbol, "spot") or {}
        if not f or not price or price <= 0:
            return {"error": "no filters or price"}
        gap = self.backstop["limit_gap_pct"] / 100.0
        limit = self._band_limit(symbol, price, avg)
        trigger = ceil_to_tick(limit / (1 - gap), f["tick"])
        if stop and stop > trigger:                    # never looser than the software stop: then the software stop itself fits
            trigger = ceil_to_tick(stop, f["tick"])
            limit = max(limit, ceil_to_tick(trigger * (1 - gap), f["tick"]))
        if trigger >= price:
            return {"error": f"trigger {trigger:.6g} is not below the price {price:.6g}"}
        qty = floor_to_step(qty, f["step"])
        if qty <= 0 or qty < f.get("min_qty", 0.0) or qty * limit < f.get("min_notional", 5.0):
            return {"error": f"{qty:g} x {limit:.6g} = {qty * limit:.2f} USDT is below the exchange minimum ({f.get('min_notional', 5.0):g})"}
        return {"trigger": trigger, "limit": limit, "qty": qty}

    def _place_backstop(self, symbol, plan):
        f = self.filt(symbol, "spot")
        trig = fmt_price(plan["trigger"], f["tick"])
        r = self.client.spot_stop_loss_limit_sell(symbol, fmt_qty(plan["qty"], f["step"]), trig, fmt_price(plan["limit"], f["tick"]),
                                                  client_id=_client_id(BACKSTOP_TAG))
        return f"bs:{r['orderId']}@{trig}"

    def _backstop_wait(self, symbol, why, retry_sec, alert):
        nxt, last_alert = self._bs_wait.get(symbol, (0.0, 0.0))
        now = time.time()
        if alert and now - last_alert >= self.backstop["alert_sec"]:
            self._alert(f"{symbol}: exchange disaster stop not placed ({why}); the software stop still watches it, retry in {retry_sec / 60:.0f} min")
            last_alert = now
        else:
            log.info("%s: disaster stop not placed: %s", symbol, why)
        self._bs_wait[symbol] = (now + retry_sec, last_alert)

    def place_backstop(self, pos, price, qty=None):
        """Place the disaster stop for a spot long that has no exchange order. Returns its stop_order_id or None (the software
        stop keeps working either way; a failure backs off for retry_sec and reaches the dashboard)."""
        symbol = pos["symbol"]
        if not self.backstop.get("enabled", True) or time.time() < self._bs_wait.get(symbol, (0.0, 0.0))[0]:
            return None
        f = self.filt(symbol, "spot")
        if not f:
            return None
        if qty is None:
            qty = min(pos["qty"], self._spot_free(f["base"]))
        plan = self.backstop_plan(symbol, qty, pos["stop"], price, self._avg_price(symbol))
        if "error" in plan:
            self._backstop_wait(symbol, plan["error"], self.backstop["skip_retry_sec"], alert=False)
            return None
        try:
            sid = self._place_backstop(symbol, plan)
        except BinanceError as e:
            self._backstop_wait(symbol, str(e), self.backstop["retry_sec"], alert=True)
            return None
        self._bs_wait.pop(symbol, None)
        log.info("%s: exchange disaster stop %s qty %s, trigger %.6g / limit %.6g (%.1f%% below %.6g); software stop %.6g stays primary",
                 symbol, sid, plan["qty"], plan["trigger"], plan["limit"], (1 - plan["trigger"] / price) * 100, price, pos["stop"])
        return sid

    def _sid_of(self, o):
        cid = str(o.get("clientOrderId") or "")
        if cid.startswith(BACKSTOP_TAG):
            f = self.filt(o.get("symbol", ""), "spot") or {}
            trig = float(o.get("stopPrice") or 0)
            return f"bs:{o['orderId']}@{fmt_price(trig, f['tick']) if f.get('tick') else trig}"
        return str(o["orderId"])

    def _open_sell_stops(self, symbol):
        """open SELL stop orders on the symbol (engine-tagged or not), or None if they cannot be listed"""
        try:
            orders = self.client.spot_open_orders(symbol) or []
        except BinanceError as e:
            log.warning("open orders %s: %s", symbol, e)
            return None
        return [dict(o, symbol=o.get("symbol") or symbol) for o in orders if o.get("side") == "SELL" and o.get("type") in STOP_TYPES]

    def _cancel_engine_copies(self, symbol, stops, keep=None):
        """cancel the engine's own (tagged) stop orders except `keep`: no duplicate stops on one position"""
        n = 0
        for o in stops:
            if o is keep or not str(o.get("clientOrderId") or "").startswith((STOP_TAG, BACKSTOP_TAG)):
                continue
            try:
                self.client.spot_cancel(symbol, int(o["orderId"]))
                n += 1
                log.warning("%s: cancelled duplicate engine stop %s (stop %s)", symbol, o["orderId"], o.get("stopPrice"))
            except BinanceError as e:
                if e.code != -2011:
                    log.warning("%s: cancel duplicate stop %s: %s", symbol, o.get("orderId"), e)
        return n

    def adopt_spot_stop(self, pos, free=0.0):
        """The position's coins are locked but no live order is recorded on it: the engine died between placing a stop and saving
        its id, or a POST timed out after Binance accepted it. Adopt the tightest sell stop that covers >= 90 % of the position and
        cancel the engine's other copies. Returns (stop_order_id or None, alive): alive = the coins are still ours (free + the
        engine's own stop orders cover the position; such partial copies are cancelled so one fresh order can cover everything) or
        the orders could not be listed (an API error is never read as 'position gone')."""
        symbol = pos["symbol"]
        stops = self._open_sell_stops(symbol)
        if stops is None:
            return None, True
        rest = lambda o: float(o.get("origQty") or 0) - float(o.get("executedQty") or 0)
        cover = [o for o in stops if rest(o) >= pos["qty"] * 0.9]
        if cover:
            best = max(cover, key=lambda o: float(o.get("stopPrice") or 0))
            self._cancel_engine_copies(symbol, stops, keep=best)
            sid = self._sid_of(best)
            log.warning("%s: re-adopted the exchange stop already in place (%s, trigger %s) instead of placing another", symbol, sid, best.get("stopPrice"))
            return sid, True
        mine = [o for o in stops if str(o.get("clientOrderId") or "").startswith((STOP_TAG, BACKSTOP_TAG))]
        if mine and free + sum(rest(o) for o in mine) >= pos["qty"] * 0.9:
            self._cancel_engine_copies(symbol, stops)
            return None, True
        return None, False

    def _finish_backstop(self, pos, o, price):
        """The disaster stop fired but only part of it filled (the price ran through its limit, or it was cancelled midway):
        cancel the rest and sell what is left at market, so the journal closes the whole position at one blended price."""
        ex = float(o.get("executedQty") or 0)
        cum = float(o.get("cummulativeQuoteQty") or 0)
        rest = max(0.0, pos["qty"] - ex)
        r = self.close_position(dict(pos, qty=rest), price) if rest > 0 else {"exit": price, "fees": 0.0}
        sold = ex + rest
        exit_px = (cum + r["exit"] * rest) / sold if sold else price
        log.warning("%s: disaster stop part-filled (%s of %s at %.6g): rest %s sold at %.6g", pos["symbol"], ex, pos["qty"],
                    cum / ex if ex else 0.0, rest, r["exit"])
        return {"exit": exit_px, "fees": cum * self.fee_rate() + r.get("fees", 0.0), "why": "disaster stop (exchange, part-filled; rest at market)"}

    def open_short(self, symbol, qty, stop, price, leverage=None):
        return self._open_fut(symbol, "short", qty, stop, price, leverage)

    def open_long_fut(self, symbol, qty, stop, price, leverage=None):
        """a long on the USDT-M perpetual at the account's futures leverage (owner 30 Sep 2026: futures 3x, both sides)"""
        return self._open_fut(symbol, "long", qty, stop, price, leverage)

    def _open_fut(self, symbol, side, qty, stop, price, leverage=None):
        """leverage: the runner's own (27 Oct: the new live books at 2x), never above the account's risk.futures_leverage"""
        lev = min(int(leverage or self.leverage), self.leverage)
        f = self.filt(symbol, "fut")
        try:                                          # every entry re-asserts isolated + the configured leverage: a symbol outside the
            self.client.fut_set_isolated(symbol)      # boot list (or left at Binance's 20x default) must never open at more than 3x
        except BinanceError:
            pass                                      # -4046 "no need to change margin type"
        self.client.fut_set_leverage(symbol, lev)     # raises: better no trade than a trade at the wrong leverage
        qty = floor_to_step(qty, f["step"])
        notional = qty * price
        margin = notional / lev * 1.1 + 1.0
        fb = self.client.fut_balances().get("USDT", {"available": 0.0})
        if fb["available"] < margin:
            need = round(margin - fb["available"] + 0.5, 2)
            if not self.ensure_cash(need):
                raise RuntimeError("insufficient USDT for margin")
            self.client.transfer("MAIN_UMFUTURE", "USDT", need)
            time.sleep(1.0)
        r = self.client.fut_market(symbol, "BUY" if side == "long" else "SELL", fmt_qty(qty, f["step"]))
        executed = float(r.get("executedQty", 0))
        entry = float(r.get("avgPrice", 0)) or price
        if executed <= 0:
            raise RuntimeError(f"{side} not filled: {r}")
        oid = None
        try:
            oid = self._place_fut_stop(symbol, _close_side(side), stop)
        except BinanceError as e:
            log.error("futures stop placement failed for %s: %s", symbol, e)
        return {"qty": executed, "entry": entry, "fees": executed * entry * FUT_FEE, "stop_order_id": oid,
                "notional": executed * entry, "venue": "fut"}

    def _place_fut_stop(self, symbol, side, stop):
        """close-all STOP_MARKET via the Algo Service (5 Oct 2026: the old /fapi/v1/order route answers -4120).
        The id is stored as 'algo:<algoId>' so the rest of the broker knows which API owns it."""
        f = self.filt(symbol, "fut")
        r = self.client.fut_algo_stop_close(symbol, side, fmt_price(stop, f["tick"]))
        return f"algo:{r['algoId']}"

    def _cancel_fut_stops(self, symbol):
        """remove every protective stop on the symbol: algo (current) and classic (legacy) conditional orders"""
        try:
            for o in self.client.fut_open_algo_orders(symbol):
                try:
                    self.client.fut_cancel_algo(symbol, o["algoId"])
                except BinanceError as e:
                    log.warning("cancel algo order %s %s: %s", symbol, o.get("algoId"), e)
        except BinanceError as e:
            log.warning("list algo orders %s: %s", symbol, e)
        try:
            self.client.fut_cancel_all(symbol)
        except BinanceError:
            pass

    def _fut_stop_alive(self, symbol):
        try:
            if any(o.get("orderType", o.get("type")) == "STOP_MARKET" for o in self.client.fut_open_algo_orders(symbol)):
                return True
        except BinanceError as e:
            log.warning("list algo orders %s: %s", symbol, e)
        return any(o.get("type") == "STOP_MARKET" for o in self.client.fut_open_orders(symbol))

    def _close_via_convert(self, base, qty, price):
        """Binance Convert takes amounts under the spot minimum notional; zero fee, price from the quote."""
        q = self.client.convert_quote(base, "USDT", qty)
        if not q.get("quoteId"):
            raise RuntimeError(f"convert quote failed for {base}: {q}")
        r = self.client.convert_accept(q["quoteId"])
        if str(r.get("orderStatus", "")).upper() not in ("PROCESS", "ACCEPT_SUCCESS", "SUCCESS"):
            raise RuntimeError(f"convert accept failed for {base}: {r}")
        to_amt = float(q.get("toAmount") or qty * price)
        log.info("closed %s dust via Convert: %s -> %.4f USDT", base, qty, to_amt)
        return {"exit": to_amt / qty, "fees": 0.0, "note": "convert"}

    def close_position(self, pos, price):
        symbol = pos["symbol"]
        if not _is_fut(pos):
            f = self.filt(symbol, "spot")
            self.client.spot_cancel_all(symbol)
            time.sleep(0.3)
            free = self._spot_free(f["base"])
            qty = floor_to_step(min(pos["qty"], free), f["step"])
            if qty * price < 1.0:
                return {"exit": price, "fees": 0.0, "note": "nothing to sell"}
            if qty * price < f.get("min_notional", 5.0) * 1.02:
                return self._close_via_convert(f["base"], qty, price)         # below the exchange minimum: market orders are rejected
            r = self.client.spot_market_sell(symbol, fmt_qty(qty, f["step"]))
            executed = float(r.get("executedQty", 0)) or qty
            cum = float(r.get("cummulativeQuoteQty", 0)) or executed * price
            return {"exit": cum / executed, "fees": self.fills_fee(r.get("fills"), f["base"], cum / executed, cum)}
        else:
            f = self.filt(symbol, "fut")
            self._cancel_fut_stops(symbol)
            r = self.client.fut_market(symbol, _close_side(pos["side"]), fmt_qty(pos["qty"], f["step"]), reduce_only=True)
            exit_px = float(r.get("avgPrice", 0)) or price
            self._sweep_futures()
            return {"exit": exit_px, "fees": pos["qty"] * exit_px * FUT_FEE}

    def _sweep_futures(self):
        try:
            time.sleep(1.0)
            if self.client.fut_positions():
                return
            fb = self.client.fut_balances().get("USDT", {"available": 0.0})
            amt = math.floor(fb["available"] * 100) / 100
            if amt >= 1.0:
                self.client.transfer("UMFUTURE_MAIN", "USDT", amt)
                log.info("swept %.2f USDT futures -> spot", amt)
        except BinanceError as e:
            log.warning("sweep failed: %s", e)

    def _replace_spot_stop(self, pos, new_stop, price=None):
        """Move a spot long's exchange order with its trailed software stop. Tightening only: the order on the exchange is replaced
        only by a HIGHER one (a plain stop at new_stop inside the band, else a disaster stop at the band edge), and everything is
        decided before the live order is touched (5 Oct futures lesson: a replacement rejected after the cancel left a position
        bare). If the new order is rejected anyway, the old one is put back and the error raised (the engine keeps the old stop)."""
        symbol = pos["symbol"]
        f = self.filt(symbol, "spot")
        old_sid = pos.get("stop_order_id")
        old_id, old_trig, old_bs = parse_spot_sid(old_sid)
        if old_id and old_trig is None:
            old_trig = float(pos["stop"])                 # a plain exchange stop sits at the (old) software stop
        in_range = (not price) or self.spot_stop_in_range(symbol, new_stop, price)
        plan = None
        if in_range:
            new_trig = new_stop
        elif old_bs and not self.backstop.get("trail", True):
            return old_sid                                # disaster_stop.trail off: the backstop stays where it was placed
        elif self.backstop.get("enabled", True):
            plan = self.backstop_plan(symbol, pos["qty"], new_stop, price, self._avg_price(symbol))
            new_trig = plan.get("trigger")
        else:
            new_trig = None
        if old_id and (new_trig is None or new_trig <= old_trig * (1 + 1e-9)):
            if new_trig is None:
                log.info("%s: stop %.6g stays in software; the exchange order at %.6g stays as it is (%s)", symbol, new_stop, old_trig,
                         (plan or {}).get("error", "disaster stops off"))
            return old_sid                                # the order on the exchange is already as tight, or tighter
        if new_trig is None:
            if plan and "error" in plan:
                log.info("%s: stop %.6g beyond the band, no disaster stop: %s", symbol, new_stop, plan["error"])
            return None                                   # software-managed until the trail comes within the exchange band
        old_gone = False                                  # -2011: the old order already ended (filled / cancelled elsewhere)
        if old_id:
            try:
                self.client.spot_cancel(symbol, old_id)
            except BinanceError as e:
                if e.code != -2011:
                    raise
                old_gone = True
            time.sleep(0.3)
        else:
            stops = self._open_sell_stops(symbol)            # nothing recorded: clear the engine's orphan copies before placing
            if stops and self._cancel_engine_copies(symbol, stops):
                time.sleep(0.3)
        free = self._spot_free(f["base"])
        qty = floor_to_step(min(pos["qty"], free), f["step"])
        try:
            if in_range:
                return self._place_spot_stop(symbol, qty, new_stop)
            if qty <= 0 or qty * plan["limit"] < f.get("min_notional", 5.0):   # same trigger/limit as decided above, real quantity
                raise BinanceError(-1013, f"{qty:g} x {plan['limit']:.6g} is below the exchange minimum")
            return self._place_backstop(symbol, dict(plan, qty=qty))
        except BinanceError as e:
            back = None
            if old_id and qty > 0:
                try:
                    if old_bs:                            # its old limit sat at the old band edge: after a rise it must move up
                        gap = self.backstop["limit_gap_pct"] / 100.0           # into today's band, and stay at or below the trigger
                        lim = max(ceil_to_tick(old_trig * (1 - gap), f["tick"]), self._band_limit(symbol, price, self._avg_price(symbol)) if price else 0.0)
                        if lim <= old_trig:
                            back = self._place_backstop(symbol, {"trigger": old_trig, "limit": lim, "qty": qty})
                    else:
                        back = self._place_spot_stop(symbol, qty, old_trig)
                except BinanceError as e2:
                    log.error("%s: putting the old exchange stop back failed: %s", symbol, e2)
            self._alert(f"{symbol}: moving the exchange stop to {new_trig:.6g} failed ({e}); "
                        + (f"the old one at {old_trig:.6g} is back ({back})" if back else "software stop only until the next check re-places it"))
            if in_range:
                raise                                     # a plain in-band stop: unchanged behaviour (the engine keeps the old stop)
            # a disaster stop is only the backup: its failure must never stop the SOFTWARE stop from trailing up (the engine stores
            # new_stop with whatever this returns). The restored order, else the old id when it had already ended (the next check
            # reads its real state: FILLED -> closed at its fill), else None (check_stop re-places it after the back-off).
            self._bs_wait[symbol] = (time.time() + self.backstop["retry_sec"], time.time())
            return back or (old_sid if old_gone else None)

    def replace_stop(self, pos, new_stop, price=None):
        symbol = pos["symbol"]
        if not _is_fut(pos):
            return self._replace_spot_stop(pos, new_stop, price)
        else:
            if price and ((pos["side"] == "long" and new_stop >= price) or (pos["side"] != "long" and new_stop <= price)):
                # 5 Oct 01:32: a trail past the price was rejected (-2021) AFTER the old stop had been cancelled, leaving the
                # position bare until the next check: refuse before touching the live stop (the software backstop still watches)
                raise RuntimeError(f"new stop {new_stop:.6g} is already through the price {price:.6g}; the old stop stays")
            self._cancel_fut_stops(symbol)
            return self._place_fut_stop(symbol, _close_side(pos["side"]), new_stop)

    def check_stop(self, pos, price):
        """Detect a filled/missing stop. Returns exit dict, {"replaced": id}, or None."""
        symbol = pos["symbol"]
        if not _is_fut(pos):
            f = self.filt(symbol, "spot")
            oid, trig, is_bs = parse_spot_sid(pos.get("stop_order_id"))
            if oid:
                try:
                    o = self.client.spot_order(symbol, oid)
                except BinanceError as e:
                    o = {"status": "MISSING" if e.code == -2013 else "UNKNOWN"}   # -2013: no such order (gone/archived)
                st = o.get("status")
                if st == "FILLED":
                    ex = float(o["executedQty"]); cum = float(o["cummulativeQuoteQty"])
                    return {"exit": cum / ex if ex else price, "fees": cum * self.fee_rate(), "why": "disaster stop (exchange)" if is_bs else "stop"}
                if is_bs and float(o.get("executedQty") or 0) > 0:
                    return self._finish_backstop(pos, o, price)    # fired, part filled (or cancelled midway): finish the exit
                if st in ("NEW", "PARTIALLY_FILLED"):
                    # the software stop stays primary: when the order on the exchange sits BELOW it (a backstop kept by the
                    # tightening-only rule or with trail off, a plain stop kept while the trail left the band, an adopted order),
                    # the software stop fires at pos["stop"] itself, exactly as it did with no exchange order
                    o_trig = float(o.get("stopPrice") or 0) or trig or pos["stop"]
                    if price <= pos["stop"] and (is_bs or o_trig < pos["stop"] * 0.999):
                        r = self.close_position(pos, price)
                        r["why"] = "stop (software)"
                        return r
                    # triggered but running away below the limit price? force out. A disaster stop sits above the software stop,
                    # so it is judged at its own trigger: the exit it was placed for, never a looser one.
                    level = max(trig or 0.0, pos["stop"]) if is_bs else pos["stop"]
                    if price < level * 0.996:
                        log.warning("%s price %.4f below %s %.4f with order still open: forcing exit", symbol, price,
                                    "disaster stop" if is_bs else "stop", level)
                        r = self.close_position(pos, price)
                        r["why"] = "disaster stop (forced)" if is_bs else "stop (forced)"
                        return r
                    return None
                if st == "UNKNOWN":
                    # the order could not be read: its coins may be locked in it, so a low free balance proves nothing this tick
                    # (it used to read as "position gone"). The software stop still acts.
                    if price <= pos["stop"]:
                        r = self.close_position(pos, price)
                        r["why"] = "stop (software)"
                        return r
                    return None
            # no live exchange order: the engine is the stop
            free = self._spot_free(f["base"])
            if free < pos["qty"] * 0.9:
                adopted, alive = self.adopt_spot_stop(pos, free)  # coins locked in a stop whose id was never saved (restart)
                if adopted:
                    return {"replaced": adopted}
                if not alive:
                    return {"exit": price, "fees": 0.0, "why": "position gone (manual?)"}
                time.sleep(0.3)
                free = self._spot_free(f["base"])
                if free < pos["qty"] * 0.9:
                    return None                                  # still locked, or the orders could not be listed: next tick
            if price <= pos["stop"]:
                r = self.close_position(pos, price)
                r["why"] = "stop (software)"
                return r
            in_range = self.spot_stop_in_range(symbol, pos["stop"], price)
            if not in_range and (not self.backstop.get("enabled", True) or time.time() < self._bs_wait.get(symbol, (0.0, 0.0))[0]):
                return None
            stops = self._open_sell_stops(symbol)                   # an orphan copy of ours would double up with a new order
            if stops and self._cancel_engine_copies(symbol, stops):
                time.sleep(0.3)
                free = self._spot_free(f["base"])
            qty = floor_to_step(min(pos["qty"], free), f["step"])
            if in_range:
                try:
                    oid = self._place_spot_stop(symbol, qty, pos["stop"])
                    return {"replaced": oid}
                except BinanceError as e:
                    log.error("re-placing spot stop failed: %s", e)
                return None
            sid = self.place_backstop(pos, price, qty=qty)
            return {"replaced": sid} if sid else None
        else:
            fpos = {p["symbol"]: p for p in self.client.fut_positions()}
            if symbol in fpos and abs(fpos[symbol]["amt"]) > 0:
                # position alive. Software backstop first (5 Oct 2026: four futures longs sat with NO exchange stop for 2 days
                # because every placement failed; MOVR ran 17% past its stop): beyond the stop = close now, whatever the exchange.
                beyond = price <= pos["stop"] if pos["side"] == "long" else price >= pos["stop"]
                if beyond:
                    log.warning("%s %s price %.6g is beyond its stop %.6g: closing at market (software stop)", symbol, pos["side"], price, pos["stop"])
                    r = self.close_position(pos, price)
                    r["why"] = "stop (software)"
                    return r
                if not self._fut_stop_alive(symbol):                      # make sure an exchange stop exists
                    try:
                        return {"replaced": self._place_fut_stop(symbol, _close_side(pos["side"]), pos["stop"])}
                    except BinanceError as e:
                        log.error("re-placing futures stop failed: %s", e)
                return None
            # position closed on exchange: find the exit price
            exit_px = price
            try:
                sid = str(pos.get("stop_order_id") or "")
                if sid.startswith("algo:"):                               # the algo order points at the market order it fired
                    a = self.client.fut_algo_order(int(sid[5:]))
                    oid = a.get("actualOrderId")
                    if oid:
                        o = self.client.fut_order(symbol, int(oid))
                        if float(o.get("avgPrice", 0)) > 0:
                            exit_px = float(o["avgPrice"])
                elif sid:
                    o = self.client.fut_order(symbol, int(sid))
                    if o.get("status") == "FILLED" and float(o.get("avgPrice", 0)) > 0:
                        exit_px = float(o["avgPrice"])
                else:
                    tr = self.client.fut_user_trades(symbol, limit=5)
                    exits = [t for t in tr if t.get("side") == _close_side(pos["side"])]
                    if exits:
                        exit_px = float(exits[-1]["price"])
            except BinanceError:
                pass
            self._sweep_futures()
            return {"exit": exit_px, "fees": pos["qty"] * exit_px * FUT_FEE, "why": "stop"}

    # ---- earn ----
    def earn_deposit(self, amount):
        if not self.earn_ok or amount < 1:
            return 0.0
        amount = math.floor(amount * 100) / 100
        try:
            self.client.earn_subscribe(self.earn_product, amount)
            self._earn_cache = (0.0, 0.0)
            self._earn_fail = 0
            return amount
        except BinanceError as e:
            log.warning("earn subscribe failed: %s", e)
            self.last_error = f"earn: {e.msg}"
            self._earn_fail = getattr(self, "_earn_fail", 0) + 1
            if self._earn_fail >= 3:
                log.warning("Simple Earn disabled after 3 failures")
                self.earn_ok = False
            return 0.0

    def earn_redeem(self, amount):
        if not self.earn_ok:
            return 0.0
        amount = math.floor(amount * 100) / 100
        try:
            self.client.earn_redeem(self.earn_product, amount=amount)
            self._earn_cache = (0.0, 0.0)
            return amount
        except BinanceError as e:
            log.warning("earn redeem failed: %s", e)
            return 0.0
