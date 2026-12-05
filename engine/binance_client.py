"""Thin Binance REST client: Spot, USD-M Futures, SAPI (Simple Earn, transfers).

Only what the engine needs. Signed with HMAC-SHA256. Keeps a server-time offset,
retries transient failures, raises BinanceError on API errors.
"""
import time, hmac, hashlib, logging, urllib.parse, json
import requests

log = logging.getLogger("fable.binance")

SPOT = "https://api.binance.com"
FUT = "https://fapi.binance.com"


class BinanceError(Exception):
    def __init__(self, code, msg, status=None):
        super().__init__(f"Binance error {code}: {msg}")
        self.code = code
        self.msg = msg
        self.status = status


class BinanceClient:
    def __init__(self, api_key="", api_secret="", recv_window=10000, timeout=15):
        self.key = api_key or ""
        self.secret = (api_secret or "").encode()
        self.recv_window = recv_window
        self.timeout = timeout
        self.offset_ms = 0
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": "claude-fable-bot/1.0"})
        if self.key:
            self.s.headers.update({"X-MBX-APIKEY": self.key})

    # ---------- plumbing ----------
    def sync_time(self):
        try:
            r = self.s.get(SPOT + "/api/v3/time", timeout=self.timeout).json()
            self.offset_ms = int(r["serverTime"]) - int(time.time() * 1000)
        except Exception as e:  # noqa
            log.warning("time sync failed: %s", e)

    def _ts(self):
        return int(time.time() * 1000) + self.offset_ms

    def _sign(self, params):
        params = {k: v for k, v in params.items() if v is not None}
        params["timestamp"] = self._ts()
        params["recvWindow"] = self.recv_window
        qs = urllib.parse.urlencode(params, doseq=True)
        sig = hmac.new(self.secret, qs.encode(), hashlib.sha256).hexdigest()
        return qs + "&signature=" + sig

    def _request(self, method, base, path, params=None, signed=False, retries=3):
        params = params or {}
        url = base + path
        last = None
        for attempt in range(retries):
            try:
                if signed:
                    qs = self._sign(dict(params))
                    resp = self.s.request(method, url + "?" + qs, timeout=self.timeout)
                else:
                    resp = self.s.request(method, url, params=params, timeout=self.timeout)
                if resp.status_code == 200:
                    return resp.json()
                try:
                    body = resp.json()
                except Exception:
                    body = {"code": resp.status_code, "msg": resp.text[:200]}
                code = body.get("code", resp.status_code)
                msg = body.get("msg", "")
                if code == -1021 and attempt < retries - 1:  # timestamp drift
                    self.sync_time()
                    continue
                if resp.status_code in (418, 429):
                    wait = int(resp.headers.get("Retry-After", "5"))
                    log.warning("rate limited (%s); sleeping %ss", resp.status_code, wait)
                    time.sleep(min(wait, 60))
                    continue
                if resp.status_code >= 500 and attempt < retries - 1 and method != "POST":
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise BinanceError(code, msg, resp.status_code)
            except (requests.ConnectionError, requests.Timeout) as e:
                last = e
                if method == "POST":
                    # an order / convert / earn request that timed out may already have been executed: never resend it blindly
                    # (a duplicate market order is worse than a missed clip; callers re-check state on the next tick)
                    break
                time.sleep(1.5 * (attempt + 1))
        raise BinanceError(-1, f"network failure: {last}")

    # generic helpers
    def spot_get(self, path, params=None, signed=False):
        return self._request("GET", SPOT, path, params, signed)

    def spot_post(self, path, params=None):
        return self._request("POST", SPOT, path, params, True)

    def spot_delete(self, path, params=None):
        return self._request("DELETE", SPOT, path, params, True)

    def fut_get(self, path, params=None, signed=False):
        return self._request("GET", FUT, path, params, signed)

    def fut_post(self, path, params=None):
        return self._request("POST", FUT, path, params, True)

    def fut_delete(self, path, params=None):
        return self._request("DELETE", FUT, path, params, True)

    # ---------- public market data ----------
    def spot_exchange_info(self, symbols):
        return self.spot_get("/api/v3/exchangeInfo", {"symbols": json.dumps(symbols, separators=(",", ":"))})

    def fut_exchange_info(self):
        return self.fut_get("/fapi/v1/exchangeInfo")

    def spot_klines(self, symbol, interval, limit=500, start=None, end=None):
        p = {"symbol": symbol, "interval": interval, "limit": limit}
        if start:
            p["startTime"] = start
        if end:
            p["endTime"] = end
        return self.spot_get("/api/v3/klines", p)

    def fut_klines(self, symbol, interval, limit=500, start=None, end=None):
        p = {"symbol": symbol, "interval": interval, "limit": limit}
        if start:
            p["startTime"] = start
        if end:
            p["endTime"] = end
        return self.fut_get("/fapi/v1/klines", p)

    def spot_prices(self, symbols=None):
        p = {"symbols": json.dumps(symbols, separators=(",", ":"))} if symbols else None
        r = self.spot_get("/api/v3/ticker/price", p)
        return {x["symbol"]: float(x["price"]) for x in (r if isinstance(r, list) else [r])}

    def spot_ticker24(self, symbols):
        r = self.spot_get("/api/v3/ticker/24hr", {"symbols": json.dumps(symbols, separators=(",", ":"))})
        return {x["symbol"]: x for x in r}

    def fut_premium_index(self, symbol=None):
        return self.fut_get("/fapi/v1/premiumIndex", {"symbol": symbol} if symbol else None)

    def fut_mark_price(self, symbol):
        return float(self.fut_get("/fapi/v1/premiumIndex", {"symbol": symbol})["markPrice"])

    # ---------- account ----------
    def api_restrictions(self):
        return self.spot_get("/sapi/v1/account/apiRestrictions", signed=True)

    def spot_account(self):
        return self.spot_get("/api/v3/account", {"omitZeroBalances": "true"}, signed=True)

    def spot_balances(self):
        acct = self.spot_account()
        return {b["asset"]: {"free": float(b["free"]), "locked": float(b["locked"])} for b in acct.get("balances", [])}

    def fut_balances(self):
        r = self.fut_get("/fapi/v2/balance", signed=True)
        return {b["asset"]: {"balance": float(b["balance"]), "available": float(b["availableBalance"]),
                             "unrealized": float(b.get("crossUnPnl", 0))} for b in r}

    def fut_positions(self):
        r = self.fut_get("/fapi/v2/positionRisk", signed=True)
        out = []
        for p in r:
            amt = float(p["positionAmt"])
            if abs(amt) > 0:
                out.append({"symbol": p["symbol"], "amt": amt, "entry": float(p["entryPrice"]),
                            "mark": float(p["markPrice"]), "unrealized": float(p["unRealizedProfit"]),
                            "liq": float(p.get("liquidationPrice") or 0), "leverage": int(float(p.get("leverage", 1))),
                            "isolated": str(p.get("marginType", p.get("isolated", ""))).lower() in ("isolated", "true")})
        return out

    # ---------- spot trading ----------
    def spot_market_buy_quote(self, symbol, quote_qty):
        return self.spot_post("/api/v3/order", {"symbol": symbol, "side": "BUY", "type": "MARKET",
                                                "quoteOrderQty": quote_qty, "newOrderRespType": "FULL"})

    def spot_market_sell(self, symbol, qty):
        return self.spot_post("/api/v3/order", {"symbol": symbol, "side": "SELL", "type": "MARKET",
                                                "quantity": qty, "newOrderRespType": "FULL"})

    def spot_stop_loss_limit_sell(self, symbol, qty, stop_price, limit_price, client_id=None):
        """client_id (newClientOrderId) tags the engine's own stops so a restart can recognise and re-adopt them."""
        return self.spot_post("/api/v3/order", {"symbol": symbol, "side": "SELL", "type": "STOP_LOSS_LIMIT",
                                                "quantity": qty, "stopPrice": stop_price, "price": limit_price,
                                                "timeInForce": "GTC", "newClientOrderId": client_id})

    def spot_open_orders(self, symbol):
        return self.spot_get("/api/v3/openOrders", {"symbol": symbol}, signed=True)

    def spot_avg_price(self, symbol):
        """the exchange's own average price (PERCENT_PRICE_BY_SIDE measures the allowed band from it, avgPriceMins = 5)"""
        return float(self.spot_get("/api/v3/avgPrice", {"symbol": symbol})["price"])

    def spot_cancel(self, symbol, order_id):
        return self.spot_delete("/api/v3/order", {"symbol": symbol, "orderId": order_id})

    def spot_cancel_all(self, symbol):
        try:
            return self.spot_delete("/api/v3/openOrders", {"symbol": symbol})
        except BinanceError as e:
            if e.code == -2011:  # nothing to cancel
                return []
            raise

    def spot_order(self, symbol, order_id):
        return self.spot_get("/api/v3/order", {"symbol": symbol, "orderId": order_id}, signed=True)

    def spot_my_trades(self, symbol, limit=20):
        return self.spot_get("/api/v3/myTrades", {"symbol": symbol, "limit": limit}, signed=True)

    # ---------- cross margin (promo volume clips only, 14 Oct 2026). NO_SIDE_EFFECT on every order: never borrows ----------
    def margin_account(self):
        return self.spot_get("/sapi/v1/margin/account", signed=True)

    def margin_balances(self):
        return {a["asset"]: {"free": float(a["free"]), "locked": float(a["locked"]), "borrowed": float(a["borrowed"]),
                             "interest": float(a["interest"])} for a in self.margin_account().get("userAssets", [])}

    def margin_pair(self, symbol):
        r = self.spot_get("/sapi/v1/margin/allPairs", {"symbol": symbol}, signed=True)
        return (r[0] if isinstance(r, list) and r else r) or {}

    def margin_order(self, symbol, side, order_type, qty, price=None):
        p = {"symbol": symbol, "isIsolated": "FALSE", "side": side, "type": order_type, "quantity": qty,
             "sideEffectType": "NO_SIDE_EFFECT", "newOrderRespType": "FULL"}
        if price is not None:
            p["price"] = price
        return self.spot_post("/sapi/v1/margin/order", p)

    def margin_get_order(self, symbol, order_id):
        return self.spot_get("/sapi/v1/margin/order", {"symbol": symbol, "isIsolated": "FALSE", "orderId": order_id}, signed=True)

    def margin_cancel(self, symbol, order_id):
        return self.spot_delete("/sapi/v1/margin/order", {"symbol": symbol, "isIsolated": "FALSE", "orderId": order_id})

    def margin_open_orders(self, symbol):
        return self.spot_get("/sapi/v1/margin/openOrders", {"symbol": symbol, "isIsolated": "FALSE"}, signed=True)

    def margin_my_trades(self, symbol, limit=30):
        return self.spot_get("/sapi/v1/margin/myTrades", {"symbol": symbol, "isIsolated": "FALSE", "limit": limit}, signed=True)

    # ---------- futures trading ----------
    def fut_set_leverage(self, symbol, leverage):
        return self.fut_post("/fapi/v1/leverage", {"symbol": symbol, "leverage": leverage})

    def fut_set_isolated(self, symbol):
        try:
            return self.fut_post("/fapi/v1/marginType", {"symbol": symbol, "marginType": "ISOLATED"})
        except BinanceError as e:
            if e.code == -4046:  # already isolated
                return {"ok": True}
            raise

    _dual = None

    def fut_dual(self):
        """True when the futures account is in Hedge Mode (dual-side positions): every order then needs positionSide and
        reduceOnly is refused (error -4061 otherwise). Cached; refreshed after an error."""
        if self._dual is None:
            try:
                self._dual = bool(self.fut_get("/fapi/v1/positionSide/dual", signed=True).get("dualSidePosition"))
            except Exception:
                self._dual = False
        return self._dual

    def fut_market(self, symbol, side, qty, reduce_only=False, position_side=None, retry=False):
        """Market order; in Hedge Mode the position side is inferred: an opening BUY is LONG, an opening SELL is SHORT,
        a closing (reduce_only) SELL closes the LONG and a closing BUY closes the SHORT."""
        p = {"symbol": symbol, "side": side, "type": "MARKET", "quantity": qty, "newOrderRespType": "RESULT"}
        if self.fut_dual():
            p["positionSide"] = position_side or (("LONG" if side == "BUY" else "SHORT") if not reduce_only else ("LONG" if side == "SELL" else "SHORT"))
        elif reduce_only:
            p["reduceOnly"] = "true"
        try:
            return self.fut_post("/fapi/v1/order", p)
        except BinanceError as e:
            if e.code == -4061 and not retry:                 # position mode changed under us: re-read it once and retry
                self._dual = None
                self.fut_dual()
                return self.fut_market(symbol, side, qty, reduce_only, position_side, retry=True)
            raise

    # Binance moved USD-M conditional orders (STOP_MARKET etc.) to the Algo Service: /fapi/v1/order now answers -4120
    # "use the Algo Order API endpoints instead" (seen from 2 Oct 2026; every futures stop since then failed).
    def fut_algo_stop_close(self, symbol, side, trigger_price):
        """Exchange-side stop that closes the whole position, via POST /fapi/v1/algoOrder (side = the closing side).
        Returns the response; its 'algoId' is the handle for query/cancel."""
        p = {"algoType": "CONDITIONAL", "symbol": symbol, "side": side, "type": "STOP_MARKET", "triggerPrice": trigger_price,
             "closePosition": "true", "workingType": "MARK_PRICE"}
        if self.fut_dual():
            p["positionSide"] = "LONG" if side == "SELL" else "SHORT"
        return self.fut_post("/fapi/v1/algoOrder", p)

    def fut_open_algo_orders(self, symbol=None):
        r = self.fut_get("/fapi/v1/openAlgoOrders", {"symbol": symbol} if symbol else {}, signed=True)
        return r.get("orders", []) if isinstance(r, dict) else (r or [])

    def fut_cancel_algo(self, symbol, algo_id):
        return self.fut_delete("/fapi/v1/algoOrder", {"symbol": symbol, "algoId": algo_id})

    def fut_algo_order(self, algo_id):
        return self.fut_get("/fapi/v1/algoOrder", {"algoId": algo_id}, signed=True)

    def fut_stop_market_close(self, symbol, side, stop_price):
        """Exchange-side stop that closes the whole position (side = the closing side)."""
        p = {"symbol": symbol, "side": side, "type": "STOP_MARKET", "stopPrice": stop_price, "closePosition": "true", "workingType": "MARK_PRICE"}
        if self.fut_dual():
            p["positionSide"] = "LONG" if side == "SELL" else "SHORT"
        return self.fut_post("/fapi/v1/order", p)

    def fut_book(self, symbol):
        b = self.fut_get("/fapi/v1/ticker/bookTicker", {"symbol": symbol})
        return float(b["bidPrice"]), float(b["askPrice"])

    def fut_limit(self, symbol, side, qty, price, post_only=True, reduce_only=False, position_side=None):
        """Limit order; post_only = GTX (rejected instead of taking liquidity). Hedge Mode handled like fut_market."""
        p = {"symbol": symbol, "side": side, "type": "LIMIT", "quantity": qty, "price": price,
             "timeInForce": "GTX" if post_only else "GTC", "newOrderRespType": "RESULT"}
        if self.fut_dual():
            p["positionSide"] = position_side or (("LONG" if side == "BUY" else "SHORT") if not reduce_only else ("LONG" if side == "SELL" else "SHORT"))
        elif reduce_only:
            p["reduceOnly"] = "true"
        return self.fut_post("/fapi/v1/order", p)

    def fut_cancel(self, symbol, order_id):
        return self.fut_delete("/fapi/v1/order", {"symbol": symbol, "orderId": order_id})

    def fut_cancel_all(self, symbol):
        return self.fut_delete("/fapi/v1/allOpenOrders", {"symbol": symbol})

    def fut_open_orders(self, symbol=None):
        return self.fut_get("/fapi/v1/openOrders", {"symbol": symbol} if symbol else None, signed=True)

    def fut_order(self, symbol, order_id):
        return self.fut_get("/fapi/v1/order", {"symbol": symbol, "orderId": order_id}, signed=True)

    def fut_user_trades(self, symbol, limit=20):
        return self.fut_get("/fapi/v1/userTrades", {"symbol": symbol, "limit": limit}, signed=True)

    # ---------- transfers & earn (SAPI) ----------
    def transfer(self, kind, asset, amount):
        """kind: MAIN_UMFUTURE (spot to futures) or UMFUTURE_MAIN (futures to spot)."""
        return self.spot_post("/sapi/v1/asset/transfer", {"type": kind, "asset": asset, "amount": amount})

    def funding_assets(self):
        """Funding wallet balances (P2P buys and Pay land here)."""
        r = self.spot_post("/sapi/v1/asset/get-funding-asset", {})
        return {x["asset"]: float(x["free"]) for x in r}

    def convert_quote(self, from_asset, to_asset, from_amount):
        return self.spot_post("/sapi/v1/convert/getQuote", {"fromAsset": from_asset, "toAsset": to_asset, "fromAmount": from_amount, "walletType": "SPOT", "validTime": "10s"})

    def convert_accept(self, quote_id):
        return self.spot_post("/sapi/v1/convert/acceptQuote", {"quoteId": quote_id})

    def earn_flexible_products(self, asset="USDT"):
        return self.spot_get("/sapi/v1/simple-earn/flexible/list", {"asset": asset, "size": 20}, signed=True)

    def earn_flexible_position(self, asset="USDT"):
        return self.spot_get("/sapi/v1/simple-earn/flexible/position", {"asset": asset, "size": 20}, signed=True)

    def earn_subscribe(self, product_id, amount):
        return self.spot_post("/sapi/v1/simple-earn/flexible/subscribe", {"productId": product_id, "amount": amount})

    def earn_redeem(self, product_id, amount=None, redeem_all=False):
        p = {"productId": product_id, "destAccount": "SPOT"}
        if redeem_all:
            p["redeemAll"] = "true"
        else:
            p["amount"] = amount
        return self.spot_post("/sapi/v1/simple-earn/flexible/redeem", p)
