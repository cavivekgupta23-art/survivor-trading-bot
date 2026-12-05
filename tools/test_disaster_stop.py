"""Offline self-test for the exchange disaster stop (engine/broker.py, LiveBroker spot side). No network, no keys, no engine.

    python tools/test_disaster_stop.py

A fake Binance spot exchange (FakeSpot) enforces what the real one does for a STOP_LOSS_LIMIT sell: the limit must sit inside
PERCENT_PRICE_BY_SIDE (>= askMultiplierDown 0.8 x the 5-minute average price; real NEARUSDT / ORCAUSDT filters of 9 Oct 2026),
the trigger must be below the last price, the coins must be free (an order locks them), tick / lot / min-notional filters hold.
Checked: the plan math (about -19.8% limit / -19.4% trigger, never below the software stop, falling-market average), placement on
entry and on the first tick after a restart, re-adoption of an order whose id was lost (no duplicates), forced / filled /
part-filled exits, trail moves that only ever tighten, restore after a rejected move, back-off + alert, the off switch.
"""
import os, sys, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import engine.broker as B                         # noqa: E402
from engine.binance_client import BinanceError    # noqa: E402

B.time = types.SimpleNamespace(time=time.time, sleep=lambda s: None)    # the broker's short settle sleeps, skipped here
B.log.disabled = True
FAILS = []
SYM, BASE = "NEARUSDT", "NEAR"
FILT = {"step": 0.1, "min_qty": 0.1, "min_notional": 5.0, "tick": 0.001, "base": BASE, "ask_down": 0.8, "ask_up": 2.0}


def check(name, cond, detail=""):
    print(("ok   " if cond else "FAIL ") + name + (f"  ({detail})" if detail and not cond else ""))
    if not cond:
        FAILS.append(name)


def near(a, b, tol=1e-9):
    return a is not None and b is not None and abs(a - b) <= tol


class FakeSpot:
    """The few spot endpoints the broker uses, with Binance's validation for sell stops."""

    def __init__(self, price=2.0, avg=None, coins=0.0, usdt=200.0):
        self.price, self.avg = price, (price if avg is None else avg)
        self.bal = {BASE: {"free": coins, "locked": 0.0}, "USDT": {"free": usdt, "locked": 0.0}}
        self.orders, self.next_id, self.placed, self.reject, self.query_error = {}, 1000, [], 0, None

    # account
    def spot_balances(self):
        return {a: dict(v) for a, v in self.bal.items()}

    def spot_avg_price(self, symbol):
        if self.avg is False:
            raise BinanceError(-1, "network failure (test)")
        return self.avg

    # orders
    def spot_stop_loss_limit_sell(self, symbol, qty, stop_price, limit_price, client_id=None):
        q, sp, lp = float(qty), float(stop_price), float(limit_price)
        self.placed.append({"qty": q, "stop": sp, "limit": lp, "cid": client_id})
        if self.reject:
            self.reject -= 1
            raise BinanceError(-2010, "rejected (test)")
        avg = self.avg if self.avg is not False else self.price
        if lp < FILT["ask_down"] * avg - 1e-12:
            raise BinanceError(-1013, "Filter failure: PERCENT_PRICE_BY_SIDE")
        if sp >= self.price:
            raise BinanceError(-2010, "Stop price would trigger immediately.")
        if q * lp < FILT["min_notional"]:
            raise BinanceError(-1013, "Filter failure: NOTIONAL")
        if abs(round(q / FILT["step"]) * FILT["step"] - q) > 1e-9 or abs(round(sp / FILT["tick"]) * FILT["tick"] - sp) > 1e-9:
            raise BinanceError(-1013, "Filter failure: LOT_SIZE / PRICE_FILTER")
        if q > self.bal[BASE]["free"] + 1e-9:
            raise BinanceError(-2010, "Account has insufficient balance for requested action.")
        self.bal[BASE]["free"] -= q
        self.bal[BASE]["locked"] += q
        oid = self.next_id
        self.next_id += 1
        self.orders[oid] = {"symbol": symbol, "orderId": oid, "clientOrderId": client_id or f"web_{oid}", "side": "SELL",
                            "type": "STOP_LOSS_LIMIT", "origQty": f"{q:.8f}", "executedQty": "0.00000000",
                            "cummulativeQuoteQty": "0.00000000", "stopPrice": f"{sp:.8f}", "price": f"{lp:.8f}", "status": "NEW"}
        return {"orderId": oid}

    def spot_order(self, symbol, oid):
        if self.query_error:
            raise BinanceError(self.query_error, "query failed (test)")
        if oid not in self.orders:
            raise BinanceError(-2013, "Order does not exist.")
        return dict(self.orders[oid])

    def spot_open_orders(self, symbol):
        return [dict(o) for o in self.orders.values() if o["status"] in ("NEW", "PARTIALLY_FILLED")]

    def _unlock(self, o):
        rest = float(o["origQty"]) - float(o["executedQty"])
        self.bal[BASE]["locked"] -= rest
        self.bal[BASE]["free"] += rest

    def spot_cancel(self, symbol, oid):
        o = self.orders.get(oid)
        if not o or o["status"] not in ("NEW", "PARTIALLY_FILLED"):
            raise BinanceError(-2011, "Unknown order sent.")
        self._unlock(o)
        o["status"] = "CANCELED"
        return {"orderId": oid}

    def spot_cancel_all(self, symbol):
        out = [self.spot_cancel(symbol, oid) for oid, o in list(self.orders.items()) if o["status"] in ("NEW", "PARTIALLY_FILLED")]
        if not out:
            return []
        return out

    def spot_market_sell(self, symbol, qty):
        q = float(qty)
        assert q <= self.bal[BASE]["free"] + 1e-9, "market sell of locked coins"
        self.bal[BASE]["free"] -= q
        self.bal["USDT"]["free"] += q * self.price
        self.sold = getattr(self, "sold", 0.0) + q
        return {"executedQty": f"{q}", "cummulativeQuoteQty": f"{q * self.price}", "fills": []}

    def spot_market_buy_quote(self, symbol, quote):
        q = round(quote / self.price, 1)
        self.bal[BASE]["free"] += q
        self.bal["USDT"]["free"] -= q * self.price
        return {"executedQty": f"{q}", "cummulativeQuoteQty": f"{q * self.price}", "fills": []}

    # test helpers
    def fill(self, oid, qty, px):
        o = self.orders[oid]
        o["executedQty"] = f"{float(o['executedQty']) + qty:.8f}"
        o["cummulativeQuoteQty"] = f"{float(o['cummulativeQuoteQty']) + qty * px:.8f}"
        o["status"] = "FILLED" if float(o["executedQty"]) >= float(o["origQty"]) - 1e-12 else "PARTIALLY_FILLED"
        self.bal[BASE]["locked"] -= qty
        self.bal["USDT"]["free"] += qty * px

    def open_stops(self):
        return [o for o in self.orders.values() if o["status"] in ("NEW", "PARTIALLY_FILLED")]


def broker(fx, cfg=None):
    b = B.LiveBroker(fx, [SYM], 3, backstop=cfg)
    b.filters = {SYM: {"spot": dict(FILT)}}
    b._fee = (0.00075, time.time() + 1e9)           # no commission lookups
    b.alerts = []
    b.alert = b.alerts.append
    return b


def pos(stop, qty=9.9, sid=None, entry=2.0):
    return {"id": 1, "symbol": SYM, "side": "long", "venue": "spot", "qty": qty, "entry": entry, "stop": stop, "stop_order_id": sid}


# ------------------------------------------------------------------ helpers
check("parse_spot_sid plain", B.parse_spot_sid("123") == (123, None, False))
check("parse_spot_sid backstop", B.parse_spot_sid("bs:77@1.614") == (77, 1.614, True))
check("parse_spot_sid empty / junk", B.parse_spot_sid(None) == (None, None, False) and B.parse_spot_sid("algo:5") == (None, None, False))
check("ceil_to_tick rounds up only", B.ceil_to_tick(1.6032, 0.001) == 1.604 and B.ceil_to_tick(1.604, 0.001) == 1.604)
check("backstop defaults", B.backstop_params()["enabled"] is True and B.backstop_params({"enabled": False, "x": 1}) == dict(B.BACKSTOP_DEFAULTS, enabled=False))

# ------------------------------------------------------------------ plan math
fx = FakeSpot(price=2.0)
b = broker(fx)
p = b.backstop_plan(SYM, 9.9, 1.5, 2.0, avg=2.0)
check("plan: limit just inside the band (-19.8%)", near(p["limit"], 1.604) and p["limit"] >= 0.8 * 2.0, p)
check("plan: trigger 0.6% above the limit (-19.3%)", near(p["trigger"], 1.614) and p["trigger"] < 2.0, p)
check("plan: tighter than the -25% software stop", p["trigger"] > 1.5)
p = b.backstop_plan(SYM, 9.9, 1.63, 2.0, avg=2.0)
check("plan: never below the software stop (stop 1.63 > band trigger)", near(p["trigger"], 1.63) and near(p["limit"], 1.621), p)
p = b.backstop_plan(SYM, 9.9, 1.5, 2.0, avg=2.1)
check("plan: falling market uses the higher 5-min average", near(p["limit"], 1.684) and p["limit"] >= 0.8 * 2.1, p)
p = b.backstop_plan(SYM, 9.9, 1.5, 2.0, avg=None)
check("plan: unknown average -> last price + 1%", p["limit"] >= 0.8 * 2.02, p)
check("plan: below min notional -> error", "error" in b.backstop_plan(SYM, 2.0, 1.5, 2.0, avg=2.0))
check("plan: stop through the price -> error", "error" in b.backstop_plan(SYM, 9.9, 2.1, 2.0, avg=2.0))
check("in-band check unchanged (1.8 in, 1.5 out)", b.spot_stop_in_range(SYM, 1.8, 2.0) and not b.spot_stop_in_range(SYM, 1.5, 2.0))

# ------------------------------------------------------------------ entry
fx = FakeSpot(price=2.0)
b = broker(fx)
r = b.open_long(SYM, 19.8, 1.5, 2.0)
oid, trig, is_bs = B.parse_spot_sid(r["stop_order_id"])
o = fx.orders.get(oid, {})
check("entry beyond the band: disaster stop placed", is_bs and near(trig, 1.614) and o.get("status") == "NEW", r)
check("entry: order tagged fbbs, limit inside the band", str(o.get("clientOrderId", "")).startswith("fbbs") and float(o.get("price", 0)) >= 1.6)
check("entry: the whole position is covered", near(float(o.get("origQty", 0)), r["qty"]))
fx2 = FakeSpot(price=2.0)
b2 = broker(fx2)
r2 = b2.open_long(SYM, 19.8, 1.8, 2.0)
o2 = fx2.orders.get(int(r2["stop_order_id"] or 0), {})
check("entry inside the band: plain stop at the software stop (unchanged)", not str(r2["stop_order_id"]).startswith("bs:")
      and near(float(o2.get("stopPrice", 0)), 1.8) and str(o2.get("clientOrderId", "")).startswith("fbst"))

# ------------------------------------------------------------------ check_stop with a live backstop
P = pos(1.5, qty=r["qty"], sid=r["stop_order_id"])
n0 = len(fx.placed)
check("tick above the trigger: nothing to do", b.check_stop(P, 1.9) is None and len(fx.placed) == n0 and len(fx.open_stops()) == 1)
fx.query_error = -1
check("order query fails: no false 'position gone' (coins are locked)", b.check_stop(P, 1.9) is None)
fx.query_error = None

# forced exit: price ran through the triggered limit, order still open
fxf = FakeSpot(price=2.0)
bf = broker(fxf)
rf = bf.open_long(SYM, 19.8, 1.5, 2.0)
fxf.price = 1.59
res = bf.check_stop(pos(1.5, qty=rf["qty"], sid=rf["stop_order_id"]), 1.59)
check("price below the triggered limit: forced exit at market", res and res.get("why") == "disaster stop (forced)" and near(res["exit"], 1.59)
      and not fxf.open_stops() and near(fxf.bal[BASE]["free"], 0.0), res)

# filled
fxl = FakeSpot(price=2.0)
bl = broker(fxl)
rl = bl.open_long(SYM, 19.8, 1.5, 2.0)
lid = B.parse_spot_sid(rl["stop_order_id"])[0]
fxl.fill(lid, rl["qty"], 1.604)
res = bl.check_stop(pos(1.5, qty=rl["qty"], sid=rl["stop_order_id"]), 1.58)
check("backstop filled: closed at its fill price", res and res["why"] == "disaster stop (exchange)" and near(res["exit"], 1.604, 1e-6), res)

# part-filled
fxp = FakeSpot(price=2.0)
bp = broker(fxp)
rp = bp.open_long(SYM, 19.8, 1.5, 2.0)
pid = B.parse_spot_sid(rp["stop_order_id"])[0]
fxp.fill(pid, 4.0, 1.604)
fxp.price = 1.59
res = bp.check_stop(pos(1.5, qty=rp["qty"], sid=rp["stop_order_id"]), 1.59)
blend = (4.0 * 1.604 + (rp["qty"] - 4.0) * 1.59) / rp["qty"]
check("backstop part-filled: rest cancelled and sold, one blended exit", res and "part-filled" in res["why"] and near(res["exit"], blend, 1e-6)
      and not fxp.open_stops() and near(fxp.bal[BASE]["free"], 0.0) and near(getattr(fxp, "sold", 0), rp["qty"] - 4.0, 1e-9), res)

# ------------------------------------------------------------------ restart: software-only position from before this change
fxs = FakeSpot(price=2.0, coins=9.9)
bs = broker(fxs)
res = bs.check_stop(pos(1.5), 2.0)
sid = (res or {}).get("replaced")
check("old software-only position gets its disaster stop on the first tick", sid and sid.startswith("bs:") and len(fxs.open_stops()) == 1, res)
res = bs.check_stop(pos(1.5, sid=sid), 2.0)
check("next tick: re-adopted by id, no second order", res is None and len(fxs.open_stops()) == 1)

# lost id (engine died after placing, or the POST timed out after Binance took it): adopt, do not place again, not 'gone'
res = bs.check_stop(pos(1.5, sid=None), 2.0)
check("lost id: the open backstop is re-adopted", res and res.get("replaced") == sid and len(fxs.open_stops()) == 1, res)
res = bs.check_stop(pos(1.5, sid="bs:99999@1.614"), 2.0)       # id unknown to the exchange (-2013): same
check("unknown id (-2013): re-adopted, not 'position gone'", res and res.get("replaced") == sid and len(fxs.open_stops()) == 1, res)

# duplicates from two lost replies: keep the tightest, cancel the engine's other copy
fxd = FakeSpot(price=2.0, coins=19.8)
bd = broker(fxd)
low = fxd.spot_stop_loss_limit_sell(SYM, "9.9", "1.614", "1.604", client_id="fbbs-1-1")["orderId"]
high = fxd.spot_stop_loss_limit_sell(SYM, "9.9", "1.700", "1.690", client_id="fbbs-2-2")["orderId"]
res = bd.check_stop(pos(1.5, qty=9.9, sid=None), 2.0)
check("duplicates: two copies -> the tighter one kept, the other cancelled",
      res and B.parse_spot_sid(res.get("replaced"))[0] == high and fxd.orders[low]["status"] == "CANCELED" and len(fxd.open_stops()) == 1, res)

# an orphan copy of ours holding 30% (no single order covers the position): still our coins, not 'gone'; one fresh order instead
fxo = FakeSpot(price=2.0, coins=9.9)
bo = broker(fxo)
orph = fxo.spot_stop_loss_limit_sell(SYM, "3.0", "1.700", "1.690", client_id="fbbs-3-3")["orderId"]   # 5.07 USDT
res = bo.check_stop(pos(1.5, qty=9.9, sid=None), 2.0)
live = fxo.open_stops()
check("partial orphan of ours (30% locked): cancelled, one order for the whole position", res and res.get("replaced", "").startswith("bs:")
      and fxo.orders[orph]["status"] == "CANCELED" and len(live) == 1 and near(float(live[0]["origQty"]), 9.9), res)
# a small orphan (free still >= 90%): cleared before the new order
fxo2 = FakeSpot(price=2.0, coins=40.0)
bo2 = broker(fxo2)
orph2 = fxo2.spot_stop_loss_limit_sell(SYM, "3.0", "1.700", "1.690", client_id="fbbs-5-5")["orderId"]   # 7.5% of the position
res = bo2.check_stop(pos(1.5, qty=40.0, sid=None), 2.0)
live = fxo2.open_stops()
check("small orphan copy cancelled before placing: one order for the whole position", res and res.get("replaced", "").startswith("bs:")
      and fxo2.orders[orph2]["status"] == "CANCELED" and len(live) == 1 and near(float(live[0]["origQty"]), 40.0), res)
# coins locked in an order that is not ours and not a stop (an owner's limit sell in the app): unchanged, 'position gone (manual?)'
fxg = FakeSpot(price=2.0, coins=0.0)
check("coins gone (sold or locked elsewhere): reported as before", broker(fxg).check_stop(pos(1.5, qty=9.9), 2.0)["why"] == "position gone (manual?)")
fxe = FakeSpot(price=2.0, coins=9.9)
be = broker(fxe)
fxe.spot_stop_loss_limit_sell(SYM, "9.9", "1.614", "1.604", client_id="fbbs-6-6")
fxe.spot_open_orders = lambda symbol: (_ for _ in ()).throw(BinanceError(-1, "network failure (test)"))
check("open orders unreadable and coins locked: wait a tick, never 'gone'", be.check_stop(pos(1.5, qty=9.9), 2.0) is None)

# ------------------------------------------------------------------ trail moves: tightening only
fxt = FakeSpot(price=2.0, coins=9.9)
bt = broker(fxt)
sid0 = bt.check_stop(pos(1.5), 2.0)["replaced"]                   # backstop at 1.614 (price 2.0, software stop 1.5)
fxt.price = fxt.avg = 2.5
sid1 = bt.replace_stop(pos(1.5, sid=sid0), 1.9, 2.5)            # 1.9 is still beyond the band at 2.5 (needs >= 2.053)
t0, t1 = B.parse_spot_sid(sid0)[1], B.parse_spot_sid(sid1)[1]
check("price up, stop still beyond the band: the backstop ratchets up to the new band edge", near(t0, 1.614) and near(t1, 2.017)
      and len(fxt.open_stops()) == 1 and fxt.orders[B.parse_spot_sid(sid0)[0]]["status"] == "CANCELED", (sid0, sid1))
fxt.price = fxt.avg = 2.4
sid2 = bt.replace_stop(pos(1.9, sid=sid1), 1.92, 2.4)            # 1.92 beyond the band at 2.4; band edge ~1.936 < the 2.017 backstop
check("price down: a lower band edge never moves the backstop down", sid2 == sid1 and len(fxt.open_stops()) == 1)
fxt.price = fxt.avg = 2.3
sid3 = bt.replace_stop(pos(1.92, sid=sid1), 1.95, 2.3)           # 1.95 is inside the band at 2.3 but below the backstop
check("into the band but below the backstop: the tighter backstop stays", sid3 == sid1 and len(fxt.open_stops()) == 1)
sid4 = bt.replace_stop(pos(1.95, sid=sid1), 2.05, 2.3)           # 2.05 is inside the band and above the backstop
o4 = fxt.orders.get(B.parse_spot_sid(sid4)[0], {})
check("into the band above the backstop: a plain stop at the new stop replaces it", not str(sid4).startswith("bs:")
      and near(float(o4.get("stopPrice", 0)), 2.05) and len(fxt.open_stops()) == 1, sid4)
trail = [B.parse_spot_sid(s)[1] or 2.05 for s in (sid0, sid1, sid2, sid3, sid4)]
check("trail sequence: the exchange trigger never went down", all(b2 >= a2 for a2, b2 in zip(trail, trail[1:])), trail)
fxt.price = fxt.avg = 2.4
sid5 = bt.replace_stop(pos(2.05, sid=sid4), 2.1, 2.4)            # plain stop inside the band: moved up as before this change
check("plain in-band stop trails exactly as before", near(float(fxt.orders[int(sid5)]["stopPrice"]), 2.1) and len(fxt.open_stops()) == 1)

fxk = FakeSpot(price=2.0, coins=9.9)
bk = broker(fxk, {"trail": False})
k0 = bk.check_stop(pos(1.5), 2.0)["replaced"]
fxk.price = fxk.avg = 2.5
k1 = bk.replace_stop(pos(1.5, sid=k0), 1.9, 2.5)
check("disaster_stop.trail false: the backstop stays where it was placed", k1 == k0 and len(fxk.open_stops()) == 1)
k2 = bk.replace_stop(pos(1.9, sid=k0), 2.1, 2.5)                 # 2.1 fits the band at 2.5 (>= 2.053) and is above 1.614
check("trail false: a software stop that fits the band still replaces it", not str(k2).startswith("bs:")
      and near(float(fxk.orders[int(k2)]["stopPrice"]), 2.1) and len(fxk.open_stops()) == 1, k2)

# rejected move of a backstop (software stop moved up, still beyond the band): the old backstop goes back, raised and alerted
fxr = FakeSpot(price=2.0, coins=9.9)
br = broker(fxr)
s0 = br.check_stop(pos(1.5), 2.0)["replaced"]                     # 1.614
fxr.reject = 1
s1 = br.replace_stop(pos(1.5, sid=s0), 1.62, 2.0)                # 1.62 beyond the band (needs >= 1.642) but above 1.614
live = fxr.open_stops()
check("rejected backstop move: not raised (the software trail is kept), the old 1.614 backstop is back and returned, alerted",
      s1 and len(live) == 1 and B.parse_spot_sid(s1)[0] == live[0]["orderId"] and near(float(live[0]["stopPrice"]), 1.614)
      and float(live[0]["price"]) >= 1.6 and any("failed" in a for a in br.alerts), (s1, live, br.alerts))
res = br.check_stop(pos(1.5, sid=s0), 2.0)                       # a stale (cancelled) id still finds the restored order
check("after the restore a stale id re-adopts the restored order", res and B.parse_spot_sid(res.get("replaced"))[0] == live[0]["orderId"], res)
# a rejected move after a 25% rise: the old backstop cannot come back (its limit is below today's band); next tick places a new one
fxr2 = FakeSpot(price=2.0, coins=9.9)
br2 = broker(fxr2)
s0 = br2.check_stop(pos(1.5), 2.0)["replaced"]
fxr2.price = fxr2.avg = 2.5
fxr2.reject = 1
s1 = br2.replace_stop(pos(1.5, sid=s0), 1.9, 2.5)
check("old backstop out of today's band: not re-placed below the band, not raised, alert says software only", s1 is None
      and not fxr2.open_stops() and any("software stop only" in a for a in br2.alerts), (s1, br2.alerts))
check("inside the back-off: no retry, no second alert", br2.check_stop(pos(1.9, sid=s1), 2.5) is None and not fxr2.open_stops()
      and len(br2.alerts) == 1, br2.alerts)
br2._bs_wait[SYM] = (0.0, br2._bs_wait[SYM][1])                   # window over
res = br2.check_stop(pos(1.9, sid=s1), 2.5)
check("after the back-off: a fresh backstop at the new band edge", res and near(B.parse_spot_sid(res.get("replaced"))[1], 2.017) and len(fxr2.open_stops()) == 1, res)
# rejected move of a plain in-band stop: the old plain stop goes back
fxq = FakeSpot(price=2.0)
bq = broker(fxq)
rq = bq.open_long(SYM, 19.8, 1.8, 2.0)
fxq.price = fxq.avg = 2.05
fxq.reject = 1
try:
    bq.replace_stop(pos(1.8, qty=rq["qty"], sid=rq["stop_order_id"]), 1.85, 2.05)
except BinanceError:
    pass
live = fxq.open_stops()
check("rejected plain-stop move: the old stop at 1.8 is back", len(live) == 1 and near(float(live[0]["stopPrice"]), 1.8), live)

# ------------------------------------------------------------------ the software stop is never loosened by a live order below it
fxa = FakeSpot(price=2.0, coins=9.9)
ba = broker(fxa, {"trail": False})
a0 = ba.check_stop(pos(1.5), 2.0)["replaced"]                     # backstop 1.614
fxa.price = fxa.avg = 2.5
a1 = ba.replace_stop(pos(1.5, sid=a0), 1.9, 2.5)                  # trail off: kept; the software stop is now 1.9
fxa.price = 1.895
res = ba.check_stop(pos(1.9, sid=a1), 1.895)
check("backstop below the software stop: the software stop fires at 1.9, not 0.4% lower", res and res["why"] == "stop (software)"
      and not fxa.open_stops(), res)
fxa2 = FakeSpot(price=2.0)
ba2 = broker(fxa2, {"enabled": False})
ra2 = ba2.open_long(SYM, 19.8, 1.8, 2.0)                          # plain stop 1.8
fxa2.price = fxa2.avg = 2.5
sa2 = ba2.replace_stop(pos(1.8, qty=ra2["qty"], sid=ra2["stop_order_id"]), 1.9, 2.5)   # 1.9 beyond the band: plain 1.8 kept
fxa2.price = 1.895
res = ba2.check_stop(pos(1.9, qty=ra2["qty"], sid=sa2), 1.895)
check("plain stop kept below the trailed software stop: the software stop fires at 1.9", res and res["why"] == "stop (software)", res)
fxa3 = FakeSpot(price=2.5, coins=9.9)
ba3 = broker(fxa3)
fxa3.reject = 3
s3 = ba3.replace_stop(pos(1.5), 1.9, 2.5)
check("software-only position, backstop rejected on a trail: not raised, the trail is kept", s3 is None and len(ba3.alerts) == 1, (s3, ba3.alerts))
fxa4 = FakeSpot(price=2.0, coins=9.9)
ba4 = broker(fxa4)
s4 = ba4.check_stop(pos(1.5), 2.0)["replaced"]
fxa4.fill(B.parse_spot_sid(s4)[0], 9.9, 1.604)                    # the backstop filled between the check and the trail
fxa4.price = fxa4.avg = 2.5
s5 = ba4.replace_stop(pos(1.5, sid=s4), 1.9, 2.5)
res = ba4.check_stop(pos(1.9, sid=s5), 1.6)
check("backstop filled before a trail: the old id is kept and the close is booked at its fill", s5 == s4 and res
      and res["why"] == "disaster stop (exchange)" and near(res["exit"], 1.604, 1e-6), (s5, res))

# ------------------------------------------------------------------ back-off and alert on a rejected placement
fxb = FakeSpot(price=2.0, coins=9.9)
bb = broker(fxb)
fxb.reject = 1
n0 = len(fxb.placed)
check("placement rejected: software stop only this tick", bb.check_stop(pos(1.5), 2.0) is None and len(bb.alerts) == 1)
check("no retry inside the back-off window", bb.check_stop(pos(1.5), 2.0) is None and len(fxb.placed) == n0 + 1)
bb._bs_wait[SYM] = (0.0, bb._bs_wait[SYM][1])                     # window over
res = bb.check_stop(pos(1.5), 2.0)
check("retried after the window, no second alert", res and res["replaced"].startswith("bs:") and len(bb.alerts) == 1, res)
check("software stop still fires with no order", broker(FakeSpot(price=1.4, coins=9.9)).check_stop(pos(1.5), 1.4)["why"] == "stop (software)")

# ------------------------------------------------------------------ below the exchange minimum, and the off switch
fxm = FakeSpot(price=2.0, coins=2.0)
bm = broker(fxm)
check("position below min notional: no order, no alert", bm.check_stop(pos(1.5, qty=2.0), 2.0) is None and not fxm.placed and not bm.alerts)
fxn = FakeSpot(price=2.0)
bn = broker(fxn, {"enabled": False})
rn = bn.open_long(SYM, 19.8, 1.5, 2.0)
check("disaster_stop.enabled false: old behaviour (software only)", rn["stop_order_id"] is None and not fxn.placed
      and bn.check_stop(pos(1.5, qty=rn["qty"]), 2.0) is None and not fxn.placed)

# ------------------------------------------------------------------ closing cancels the backstop
fxc = FakeSpot(price=2.0)
bc = broker(fxc)
rc = bc.open_long(SYM, 19.8, 1.5, 2.0)
bc.close_position(pos(1.5, qty=rc["qty"], sid=rc["stop_order_id"]), 2.0)
check("close_position cancels the backstop and sells everything", not fxc.open_stops() and near(fxc.bal[BASE]["free"] + fxc.bal[BASE]["locked"], 0.0))

print()
print(f"{'FAILED: ' + ', '.join(FAILS) if FAILS else 'all disaster-stop checks passed'}")
sys.exit(1 if FAILS else 0)
