"""The survivor's brain, v2: several strategy runners (live or shadow) over a dynamic universe,
one risk manager, exchange-side stops, Simple Earn for idle cash, news + promo scouting,
and a narrated character state for the world UI.
"""
import os, time, json, math, random, threading, logging, importlib, datetime as dt
from . import market as M, risk as R
from .strategy_trend import htf_bias
from .binance_client import BinanceClient, BinanceError
from .broker import LiveBroker, PaperBroker, alpha_running, parse_spot_sid, alpha_guard_state, alpha_guard_restore
from .news import NewsReader, fetch_promos
from .notify import Notifier
from .store import Store
from .universe import build_universe, PerpTopMonthly
from .extras import (build_promo_tasks, add_engine_task, fill_missing_campaigns, expire_tasks, apply_card_fixes,
                     VolumeRunner, analyse_campaign, PointsDaily, ButtonSampler, TournamentReviewer,
                     TournamentJoiner, AlphaPlanner)   # not in the public copy: see engine/extras.py
from .earn import EarnOptimizer
from .util import ROOT, DATA_DIR, interval_ms, now_ms
from . import heartbeat

log = logging.getLogger("fable.engine")

IDLE_LINES = {
    "sleep": ["Zzz...", "Resting. Stops are on the exchange.", "Dreaming of clean breakouts.", "Zzz... patience compounds."],
    "roam": ["Stretching my legs.", "Nothing to do until the next candle.", "Walking it off.", "Checking the hallway for alpha. None."],
    "coffee": ["Coffee first.", "Small account, big patience.", "Brewing. Markets can wait.", "Tea break. No FOMO."],
    "charts": ["Watching the candles form.", "Waiting for a clean breakout.", "ADX still weak. Sitting on hands.", "Trend is my only friend."],
}
STRATEGY_DEFAULTS = {
    "trend4h": {"module": "strategy_trend", "timeframe": "4h", "universe": "majors", "mode": "live", "risk_pct": 1.5, "max_positions": 3,
                "btc_filter": False, "allow_short": True, "label": "Trend 4h (majors)"},
    "breakout1h": {"module": "strategy_breakout1h", "timeframe": "1h", "universe": "alts", "mode": "live", "risk_pct": 1.0, "max_positions": 3,
                   "btc_filter": True, "allow_short": False, "label": "Volume breakout 1h (alts)"},
    "momentum1d": {"module": "strategy_momentum", "timeframe": "1d", "universe": "all", "mode": "live", "risk_pct": 1.0, "max_positions": 3,
                   "btc_filter": True, "allow_short": False, "label": "Momentum rotation 1d"},
    "catalyst": {"module": "strategy_catalyst", "timeframe": "5m", "universe": "all", "mode": "shadow", "risk_pct": 0.75, "max_positions": 1,
                 "btc_filter": False, "allow_short": False, "label": "News catalyst (fast)"},
    "funding_fade": {"module": "strategy_funding", "timeframe": "4h", "universe": "all", "mode": "shadow", "risk_pct": 0.75, "max_positions": 2,
                     "btc_filter": False, "allow_short": True, "label": "Funding-rate fade"},
}
LEGACY_NAMES = {"trend-4h": "trend4h"}


class Runner:
    """One strategy over one timeframe and one slice of the universe."""

    def __init__(self, name, cfg):
        c = dict(STRATEGY_DEFAULTS.get(name, {}))
        c.update(cfg or {})
        self.name = name
        self.cfg = c
        self.mod = importlib.import_module("engine." + c["module"])
        self.params = self.mod.params(c.get("params"))
        self.tf = c.get("timeframe", "4h")
        self.tf_ms = interval_ms(self.tf)
        self.mode = c.get("mode", "shadow")          # live | shadow | off
        self.risk_pct = float(c.get("risk_pct", 1.0))
        self.max_positions = int(c.get("max_positions", 3))
        self.btc_filter = bool(c.get("btc_filter", False))
        self.allow_short = bool(c.get("allow_short", False))
        self.label = c.get("label", name)
        self.symbols = []
        self.candles = {}
        self.ind = {}
        self.last_bar = {}
        self.last_scan = 0
        self.event_driven = bool(getattr(self.mod, "EVENT_DRIVEN", False))
        # universe "perp_top30" (owner 19 Oct 2026, emacross1d / xsrev1d): the strategy lab's point-in-time top-N USDT-M perps,
        # futures candles and futures prices. "perp_events" (owner 27 Oct, strategy_labmirror): the lab paper runner's event /
        # Thursday shorts on any USDT-M perp. Live since 27 Oct (owner): their live positions are priced, stopped and closed on
        # the perp's own last price (_pos_px) and always trade on the perp.
        self.perp = c.get("universe") in ("perp_top30", "perp_events")
        self.members = None              # perp_top30: the bar month's members (entries only on these); None = every symbol
        self.members_month = ""
        self.leverage = int(c.get("leverage") or 0)   # futures leverage of this runner's live entries; 0 = risk.futures_leverage
        self.cross = hasattr(self.mod, "rank_signals")
        self.bar_close_only = self.cross or self.tf_ms >= 86_400_000   # rank/enter once per bar, right after the close
        self.rank_bar = 0                                               # open time of the last bar this runner ranked on

    def describe(self, symbol):
        cs = self.candles.get(symbol)
        ind = self.ind.get(symbol)
        if not cs or not ind:
            return {}
        try:
            return self.mod.describe(cs, ind, len(cs) - 1)
        except Exception:
            return {}


class Engine(threading.Thread):
    def __init__(self, cfg, env):
        super().__init__(daemon=True, name="engine")
        self.cfg = cfg
        self.env = env
        self.mode = cfg.get("mode", "auto")
        self.rp = R.params(cfg.get("risk"))
        key0, sec0 = env.get("BINANCE_API_KEY", ""), env.get("BINANCE_API_SECRET", "")
        self.requested_mode = self.mode
        self.auto_min = float(cfg.get("auto_live_min_usdt", 10))
        self.live_probe = BinanceClient(key0, sec0) if (key0 and sec0) else None
        self.live_equity_probe = None
        self.want_restart = ""
        if self.mode == "auto":
            live_open = 0
            try:
                import sqlite3
                fp = os.path.join(DATA_DIR, "journal_live.db")
                if os.path.exists(fp):
                    live_open = sqlite3.connect(f"file:{fp}?mode=ro", uri=True).execute("SELECT COUNT(*) FROM positions WHERE status='open'").fetchone()[0]
            except Exception as ex:
                log.warning("live journal check failed: %s", ex)
            eq = 0.0
            for attempt in range(6):                        # right after a reboot the network may not be up yet: retry for ~90 s
                eq = self.probe_live_equity() if self.live_probe else 0.0
                if eq >= self.auto_min or not self.live_probe:
                    break
                time.sleep(15)
            if live_open and self.live_probe:
                log.info("auto mode: %d open live positions in the journal -> LIVE (probe %.2f USDT)", live_open, eq)
                self.mode = "live"
            else:
                self.mode = "live" if (self.live_probe and eq >= self.auto_min) else "paper"
        if self.mode == "live" and not (key0 and sec0):
            self.mode = "paper"
        self.store = Store(os.path.join(DATA_DIR, f"journal_{self.mode}.db"))
        self.next_probe = 0
        self.lock = threading.RLock()
        self.stop_flag = threading.Event()
        self.client = BinanceClient(key0, sec0) if self.mode == "live" else BinanceClient()
        self.runners = {}
        for name, scfg in (cfg.get("strategies") or {}).items():
            try:
                r = Runner(name, scfg)
                if r.mode != "off":
                    self.runners[name] = r
            except Exception as e:
                log.exception("strategy %s failed to load: %s", name, e)
        if not self.runners:
            self.runners["trend4h"] = Runner("trend4h", {})
        self.universe = []
        self.symbols = []          # everything we quote prices for
        self.tags = {}
        self.next_universe = 0
        if self.mode == "live":
            self.broker = LiveBroker(self.client, [], self.rp["futures_leverage"], backstop=cfg.get("disaster_stop"))
            self.broker.alert = self._broker_alert
            alpha_guard_restore(self.store.get("alpha_guard_live"))
        else:
            self.broker = PaperBroker(self.client, [], cfg.get("paper_start_usdt", 100.0), self.rp["futures_leverage"], saved=self.store.get("paper"))
        self.risk = R.RiskState(self.rp)
        self.risk.from_dict(self.store.get("risk_" + self.mode, {}))
        self.news = NewsReader(cfg.get("news", {}), env)
        self.notify = Notifier(env)
        self.earn_opt = EarnOptimizer(self.client, cfg.get("earn_optimizer"))
        self.volume = VolumeRunner(self, cfg.get("volume"))
        self.points = PointsDaily(self, cfg.get("points_daily"))     # Rewards Hub daily volume top-up; off unless points_daily.enabled
        self.button = ButtonSampler(self.store, cfg.get("button"), notify=self.notify)
        self.tournaments = TournamentReviewer(self, cfg.get("tournament"))
        self.joiner = TournamentJoiner(self, cfg.get("joiner"))       # joins spot tournaments on Binance; routes the Button farm
        self.alpha = AlphaPlanner(self, cfg.get("alpha"))             # plans Alpha competitions; trades only with alpha.auto on
        self.radar_cooldown = {}
        self.next_campaign_fill = 0
        self.prices = {}
        self.all_prices = {}                 # every spot price of the last tick: shadow positions on coins that left the universe
        self.fut_prices = {}                 # every USDT-M last price of the last tick (only fetched while a perp_top30 runner exists)
        self.fut_prices_ts = 0.0             # time of the last good futures price fetch (perp_top30 scans wait while it is stale)
        self.fut_prices_retry = 0.0          # after a failed fetch: no new try before this (a futures outage must not stall the tick)
        self.perp_unis = {}                  # top N -> PerpTopMonthly (the lab's monthly perp universe, built in the background)
        self.shadow_mark_retry = {}          # symbol -> next futures-mark try for an expired shadow with no spot price
        self.ticker24 = {}
        self.snap = {}
        self.btc_bias = 0
        self.next_news = 0
        self.next_promos = 0
        self.promos = self.store.get("promos", []) or []
        self.next_earn = 0
        self.next_snapshot = 0
        self.next_full_sync = 0
        self.activity = {"name": "wake", "room": "bedroom", "bubble": "Booting up...", "until": 0, "mood": "calm"}
        self.public_url = ""
        self.boot_ts = time.time()
        self.errors = []
        self.state = {}
        self.paused = False

    # ------------------------------------------------------------ auto-live
    def probe_live_equity(self):
        if not self.live_probe:
            return 0.0
        try:
            self.live_probe.sync_time()
            bals = self.live_probe.spot_balances()
            b = bals.get("USDT", {"free": 0.0, "locked": 0.0})
            total = b["free"] + b["locked"]
            try:                                     # the account is mostly coins when positions are open: value them, or a reboot lands in paper mode
                prices = self.live_probe.spot_prices()
                for asset, v in bals.items():
                    q = v["free"] + v["locked"]
                    px = prices.get(asset + "USDT")
                    if asset != "USDT" and q > 0 and px:
                        total += q * float(px)
            except BinanceError:
                pass
            for fn in (lambda: sum(float(r.get("totalAmount", 0)) for r in self.live_probe.earn_flexible_position("USDT").get("rows", [])),
                       lambda: self.live_probe.fut_balances().get("USDT", {}).get("balance", 0.0),
                       lambda: self.live_probe.funding_assets().get("USDT", 0.0)):
                try:
                    total += fn()
                except BinanceError:
                    pass
            self.live_equity_probe = total
            return total
        except BinanceError as e:
            log.warning("live probe failed: %s", e)
            return 0.0

    def check_auto_live(self):
        if self.requested_mode != "auto" or self.mode == "live" or time.time() < self.next_probe:
            return
        self.next_probe = time.time() + 300
        eq = self.probe_live_equity()
        if eq >= self.auto_min:
            self.store.event("info", f"real account funded with {eq:.2f} USDT: switching to LIVE")
            self.notify.send(f"Funds detected ({eq:.2f} USDT). Switching to live trading.")
            self.set_activity("celebrate", "hall", f"Real money arrived: {eq:.2f} USDT. Going live!", 120, "happy")
            self.want_restart = "funded: switching to live"

    # ------------------------------------------------------------ lifecycle
    def stop(self):
        self.stop_flag.set()
        self.button.stop()
        self.joiner.stop()
        self.alpha.stop()

    def run(self):
        try:
            self.boot()
        except Exception as e:
            log.exception("boot failed: %s", e)
            self.errors.append(f"boot: {e}")
        if self.mode == "live":
            self.button.start()
            self.joiner.start()
            self.alpha.start()
        tick = self.cfg.get("engine", {}).get("tick_sec", 30)
        while not self.stop_flag.is_set():
            t0 = time.time()
            try:
                self.tick()
            except BinanceError as e:
                log.error("tick binance error: %s", e)
                self._err(str(e))
            except Exception as e:
                log.exception("tick failed: %s", e)
                self._err(str(e))
            try:
                self.publish()
            except Exception as e:
                log.exception("publish failed: %s", e)
            heartbeat.ping("HC_ENGINE_URL")                     # Healthchecks dead-man ping (alerts the owner if the loop stops)
            self.stop_flag.wait(max(1.0, tick - (time.time() - t0)))

    def _err(self, msg):
        self.errors = (self.errors + [f"{time.strftime('%H:%M:%S')} {msg[:160]}"])[-8:]

    def _broker_alert(self, msg):
        """a protective order the broker could not place or move: dashboard errors + an event, not only engine.log"""
        self._err(msg)
        try:
            self.store.event("error", msg[:300])
        except Exception:
            pass

    @staticmethod
    def _stop_note(sid):
        """' (exchange disaster stop at X)' for a spot backstop id, '' otherwise"""
        oid, trig, is_bs = parse_spot_sid(sid) if str(sid or "").startswith("bs:") else (None, None, False)
        return f" (exchange disaster stop at {trig:.6g}; the software stop stays primary)" if is_bs and trig else ""

    def boot(self):
        self.set_activity("wake", "bedroom", "Waking up. Checking the account...", 60)
        self.client.sync_time()
        self.refresh_universe(force=True)
        if self.mode == "live":
            perm = {}
            try:
                perm = self.client.api_restrictions()
                self.store.event("info", "API key permissions", perm)
                if perm.get("enableWithdrawals"):
                    log.warning("API key allows withdrawals - please disable that permission")
            except BinanceError as e:
                log.error("cannot read API permissions: %s", e)
                self._err(f"API key check failed: {e.msg}")
            self.broker.setup_futures()
            self.broker.setup_earn()
            if perm and not perm.get("permitsUniversalTransfer"):
                self.broker.futures_ok = False
                self._err("shorts disabled: API key lacks 'Permits Universal Transfer'")
                self.store.event("error", "Shorts disabled: enable 'Permits Universal Transfer' on the API key")
        else:
            self.broker.futures_ok = True
        for r in self.runners.values():
            self.load_candles(r)
            if r.bar_close_only:   # a restart must not re-rank (and re-enter on) a bar this runner already traded
                r.rank_bar = int(self.store.get(f"rank_bar_{r.name}", 0) or 0)
        self.store.event("info", f"engine booted in {self.mode} mode with {len(self.runners)} strategies over {len(self.universe)} pairs")
        self.publish()

    # ------------------------------------------------------------ universe & data
    def refresh_universe(self, force=False):
        if not force and time.time() < self.next_universe:
            return
        self.next_universe = time.time() + 6 * 3600
        try:
            uni = build_universe(self.client, self.cfg)
        except Exception as e:
            log.warning("universe refresh failed: %s", e)
            if self.universe:
                return
            uni = [{"symbol": s, "base": s[:-4], "quote_volume": 0, "tags": ["major"], "tier": "major"} for s in
                   self.cfg.get("universe", {}).get("majors", ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"])]
        majors = self.cfg.get("universe", {}).get("majors", ["BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"])
        have = {u["symbol"] for u in uni}
        for m in majors:
            if m not in have:
                uni.append({"symbol": m, "base": m[:-4], "quote_volume": 0, "tags": ["major"], "tier": "major"})
        self.universe = uni
        self.tags = {u["symbol"]: u.get("tags", []) for u in uni}
        open_pos = self.store.open_positions()
        for r in self.runners.values():
            sel = r.cfg.get("universe", "all")
            if r.perp:             # perp_top30: symbols per bar month in maybe_scan (_perp_symbols); never in self.symbols, the
                continue           # spot filter request would fail on perp-only names (1000PEPEUSDT, TradFi perps ...)
            if sel == "majors":
                syms = [u["symbol"] for u in uni if u["tier"] == "major"]
            elif sel == "alts":
                syms = [u["symbol"] for u in uni if u["tier"] != "major"]
            elif sel == "meme":
                syms = [u["symbol"] for u in uni if "meme" in u.get("tags", [])]
            else:
                syms = [u["symbol"] for u in uni]
            syms = syms[:int(r.cfg.get("max_symbols", 40))]
            for p in open_pos:  # keep managing whatever this runner still holds
                if LEGACY_NAMES.get(p["strategy"], p["strategy"]) == r.name and p["symbol"] not in syms:
                    syms.append(p["symbol"])
            r.symbols = syms
        # a perp runner's live positions stay out of the spot symbol list (a perp-only name fails the whole spot filter request)
        allsyms = {u["symbol"] for u in uni} | {p["symbol"] for p in open_pos if not self._perp_pos(p)}
        for r in self.runners.values():
            if not r.perp:
                allsyms |= set(r.symbols)
        self.symbols = sorted(allsyms)
        self.broker.symbols = self.symbols
        try:
            self.broker.load_filters()
        except Exception as e:
            log.warning("filters failed: %s", e)
        for p in open_pos:                  # futures filters (step, tick) of every open perp position: its stop and close need them
            if p.get("venue") == "fut" and not self.broker.filt(p["symbol"], "fut"):
                self.broker.ensure_fut_filter(p["symbol"])
        try:
            self.news.set_universe(self.universe)
        except Exception:
            pass

    def load_candles(self, r, symbols=None):
        need = r.mod.min_bars(r.params) + 60
        for s in symbols or r.symbols:
            try:
                cs = M.closed_candles(M.fetch_klines(self.client, s, r.tf, limit=min(1000, need), futures=r.perp), r.tf)
                r.candles[s] = cs
                r.ind[s] = r.mod.compute(cs, r.params)
            except Exception as e:
                log.warning("candles %s %s failed: %s", s, r.tf, e)
        if r.tf == "4h" and "BTCUSDT" in r.candles:
            self._update_btc_bias(r.candles["BTCUSDT"])

    def _update_btc_bias(self, cs4h):
        u = self.cfg.get("universe", {})
        hb = htf_bias(cs4h, u.get("btc_ema_fast", 20), u.get("btc_ema_slow", 60))
        self.btc_bias = hb[-1] if hb else 0

    # ------------------------------------------------------------ main tick
    def process_commands(self):
        """Owner commands dropped as JSON files in data/commands (written by Claude on the owner's order); executed by the engine's own broker."""
        d = os.path.join(DATA_DIR, "commands")
        if not os.path.isdir(d):
            return
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".json"):
                continue
            fp = os.path.join(d, fn)
            try:
                cmd = json.load(open(fp, encoding="utf-8"))
            except Exception:
                cmd = {}
            if cmd.get("after") and time.time() * 1000 < float(cmd["after"]):
                continue                                            # queued for later (e.g. BNB before the churn resumes); file stays
            try:
                if cmd.get("action") == "buy_quote":               # market buy by quote amount, e.g. 8 USDT of BNB for the fee discount
                    self.broker.ensure_cash(float(cmd["quote"]) + 0.5)   # idle cash sits in Simple Earn (24 Sep: 'insufficient balance')
                    r = self.broker.client.spot_market_buy_quote(cmd["symbol"], round(float(cmd["quote"]), 2))
                    self.store.event("task", f"owner command: bought {r.get('executedQty')} {cmd['symbol'][:-4]} for {r.get('cummulativeQuoteQty')} USDT ({cmd.get('why', '')})")
                elif cmd.get("action") == "bnb_burn":              # pay spot fees in BNB (25% off)
                    cur = self.broker.client.spot_get("/sapi/v1/bnbBurn", {}, signed=True)
                    if not cur.get("spotBNBBurn"):
                        self.broker.client.spot_post("/sapi/v1/bnbBurn", {"spotBNBBurn": "true"})
                    self.store.event("task", f"owner command: pay fees in BNB is {'already ' if cur.get('spotBNBBurn') else ''}on")
                elif cmd.get("action") == "convert":               # e.g. USDT -> FDUSD for the zero-fee pair; "all" = the whole free balance
                    amt = cmd["amount"]
                    if amt == "all":
                        amt = self.broker.client.spot_balances().get(cmd["from"], {"free": 0.0})["free"]
                    amt = round(float(amt), int(cmd.get("decimals", 8)))
                    if amt <= 0:
                        raise RuntimeError(f"nothing to convert: {cmd['from']} free balance is 0")
                    cmd["amount"] = amt
                    q = self.broker.client.convert_quote(cmd["from"], cmd["to"], amt)
                    self.broker.client.convert_accept(q["quoteId"])
                    self.store.event("task", f"owner command: converted {cmd['amount']} {cmd['from']} -> {q.get('toAmount')} {cmd['to']}")
                elif cmd.get("action") == "close":
                    pos = next((p for p in self.store.open_positions() if int(p["id"]) == int(cmd["position_id"])), None)
                    if not pos:
                        self.store.event("error", f"owner command: position {cmd.get('position_id')} not open")
                    else:
                        res = self.broker.close_position(pos, self._pos_px(pos))
                        self._record_close(pos, res["exit"], res.get("fees", 0.0), cmd.get("why") or "owner close")
                        self.store.event("task", f"owner command executed: closed {pos['symbol']} #{pos['id']} at {res['exit']:.6g}")
                elif cmd.get("action") == "set_hwm":
                    self.risk.hwm = float(cmd["value"]); self.risk._eq_hist = []
                    self.store.event("info", f"owner command: high-water mark set to {self.risk.hwm:.2f}")
                else:
                    self.store.event("error", f"owner command: unknown action {cmd.get('action')}")
            except Exception as ex:
                log.exception("owner command %s failed: %s", fn, ex)
                self.store.event("error", f"owner command {fn} failed: {ex}")
            finally:
                try:
                    os.replace(fp, fp + ".done")
                except OSError:
                    pass

    def tick(self):
        now = time.time()
        self.check_kill_switch()
        self.refresh_universe()
        allp = self.client.spot_prices()
        self.all_prices = allp
        self.prices = {s: allp[s] for s in self.symbols if s in allp}
        if self.mode == "live":
            self.process_commands()                      # after prices: a close needs the current price
        full = now >= self.next_full_sync
        if full and self.mode == "live" and not alpha_running():   # 17 Oct: Alpha buys pay from Funding; a sweep in the same
            moved = self.broker.sweep_funding()                     # second failed the buy and stopped the run (16:01, 16:51)
            if moved:
                self.store.event("info", f"Moved {moved:.2f} USDT from Funding wallet to Spot")
                self.set_activity("earn", "tradingroom", f"Found {moved:.2f} USDT in the Funding wallet. Moved it to Spot.", 90, "happy")
        self.snap = self.broker.sync(allp if self.mode == "live" else self.prices, full=full)
        if full:
            self.next_full_sync = now + 300
            try:
                self.keep_bnb_float()                            # every full sync (5 min): the fee-discount BNB never runs out
            except Exception as e:
                log.warning("bnb float failed: %s", e)
        # 26 Oct: the risk basis is equity_total (the API wallets + the Alpha account, broker.alpha_counted); sizing keeps "equity"
        equity = self.snap.get("equity_total", self.snap["equity"])
        if equity > 0 and not self.store.get("start_equity_" + self.mode):
            self.store.set("start_equity_" + self.mode, equity)
            self.store.set("start_ts_" + self.mode, now_ms())
        try:
            sn = self.snap
            self.store.add_tick(equity, sn["spot_usdt_free"] + sn["spot_usdt_locked"], sn["earn_usdt"], sn["holdings_value"], sn["fut_wallet"] + sn["fut_unrealized"])
        except Exception as ex:
            log.debug("tick log failed: %s", ex)
        self.apply_deposits()
        self.alpha_switch_over(equity - self.snap["equity"])
        for kind, text in self.risk.update_equity(equity):
            self.store.event("halt", text)
            self.notify.send("HALT: " + text)
            self.flatten_all("halt: " + text)
            self.set_activity("halt", "bedroom", "Drawdown limit hit. Flattened everything. Waiting for RESUME.", 3600, "worried")
        self.check_positions()
        self._refresh_fut_prices()                       # after the live stop checks: a futures outage never delays them
        self.check_shadow()
        if self.risk.halted and self.store.open_positions():
            self.flatten_all("halted")
        if now >= self.next_news:
            self.do_news()
            self.next_news = now + self.cfg.get("news", {}).get("interval_min", 3) * 60
        if now >= self.next_promos:
            self.next_promos = now + 6 * 3600
            self.do_promos()
        for r in self.runners.values():
            self.maybe_scan(r)
        if now >= self.next_earn:
            self.earn_rebalance()
            self.next_earn = now + self.cfg.get("earn", {}).get("rebalance_min", 60) * 60
        if now >= self.next_snapshot:
            s = self.snap
            self.store.snapshot(equity, s["spot_usdt_free"] + s["spot_usdt_locked"], s["earn_usdt"], s["fut_wallet"] + s["fut_unrealized"], s["holdings_value"])
            self.next_snapshot = now + 300
        self.check_auto_live()
        try:
            try:
                self.joiner.route_farm()                     # the Button spot farm fills tournament minimums first
            except Exception as e:
                log.warning("farm routing failed: %s", e)
            self.volume.step()
        except Exception as e:
            log.exception("volume runner failed: %s", e)
        try:
            self.points.step()                               # after the churn: it only tops up what the day's own volume left
        except Exception as e:
            log.exception("points job failed: %s", e)
        try:
            self.tournaments.step()
        except Exception as e:
            log.exception("tournament review failed: %s", e)
        if now >= self.next_campaign_fill:
            self.next_campaign_fill = now + 3600
            try:
                expire_tasks(self.store)
            except Exception as e:
                log.warning("task expiry failed: %s", e)
            try:
                apply_card_fixes(self.store)                 # known-wrong card texts (card #56: returning-traders row)
            except Exception as e:
                log.warning("card fixes failed: %s", e)
            try:
                fill_missing_campaigns(self.store, self.env, self.prices.get("BNBUSDT", 700.0))
            except Exception as e:
                log.debug("campaign fill failed: %s", e)
        self.idle()
        self.persist()

    def keep_bnb_float(self):
        """Keep ~10 USDT of BNB in Spot for the 25% trading-fee discount (owner rule, 24 Sep: 'should have 10 USDT of BNB at all
        times; buy again when it drops below 2 USDT'). Spot USDT is topped up from Simple Earn first. At most one try per 30 min."""
        c = self.cfg.get("bnb_float", {})
        if not c.get("enabled", True) or self.mode != "live" or self.risk.halted:
            return
        if time.time() < float(self.store.get("bnb_float_next", 0) or 0):
            return
        try:
            px = self.prices.get("BNBUSDT") or float(self.client.spot_get("/api/v3/ticker/price", {"symbol": "BNBUSDT"})["price"])
            b = self.client.spot_balances().get("BNB", {"free": 0.0, "locked": 0.0})
        except Exception as e:
            log.warning("bnb float check failed: %s", e)
            return
        value = (b["free"] + b["locked"]) * px
        if value >= float(c.get("min_usdt", 2.0)):
            return
        need = round(max(float(c.get("target_usdt", 10.0)) - value, 6.0), 2)   # Binance's minimum order is 5 USDT
        self.store.set("bnb_float_next", time.time() + 1800)
        try:
            if not self.broker.ensure_cash(need + 0.5):
                self.store.event("error", f"BNB fee float: could not free {need:.2f} USDT in Spot (Earn redeem failed?)")
                return
            r = self.broker.client.spot_market_buy_quote("BNBUSDT", need)
            msg = f"BNB fee float topped up: bought {r.get('executedQty')} BNB for {r.get('cummulativeQuoteQty')} USDT (it was worth {value:.2f} USDT)"
            self.store.event("task", msg)
            try:
                self.notify.send(msg)
            except Exception:
                pass
        except BinanceError as e:
            self.store.event("error", f"BNB fee float buy failed: {e}")

    def apply_deposits(self):
        """Owner deposits (+) / withdrawals (-) recorded in kv deposits_<mode> ({ts, amount, ref}) move today's opening balance by the
        same amount, so they never show as the day's profit or loss and never trip the day-open drawdown halt. start_equity_<mode>
        is raised when the deposit is recorded (all-time P&L). Each entry is applied once, on the UTC day it happened."""
        deps = self.store.get("deposits_" + self.mode) or []
        if not deps or not self.risk.day_start_equity:
            return
        day = self.risk.day or time.strftime("%Y-%m-%d", time.gmtime())
        done = set(self.store.get("deposits_applied_" + day) or [])
        day0 = time.mktime(time.strptime(day, "%Y-%m-%d")) * 1000 - time.timezone * 1000   # UTC midnight of the risk day, in ms
        changed = False
        for d in deps:
            ref = str(d.get("ref") or d.get("ts"))
            if ref in done or float(d.get("ts") or 0) < day0:
                continue
            self.risk.day_start_equity += float(d.get("amount") or 0)
            done.add(ref); changed = True
            self.store.event("info", f"deposit {float(d.get('amount') or 0):+.2f} USDT ({d.get('source', '')}): today's opening balance moved to {self.risk.day_start_equity:.2f}")
        if changed:
            self.store.set("deposits_applied_" + day, sorted(done))

    def alpha_switch_over(self, alpha_add):
        """26 Oct: the first tick that counts the Alpha account (alpha_add = equity_total - equity) moves today's opening balance by
        the same amount, once (kv alpha_counted_<mode>): that balance was taken without it, so the switch-over must not show as the
        day's profit (Shorts: 'today +130') nor leave the 50% halt line at half of the API wallets alone. Not when this tick opens
        a new UTC day (update_equity then takes the opening balance with the Alpha account in it).
        Either way the halt filter's history (risk._eq_hist, the last 5 readings, all without the Alpha account) moves by the same
        amount (engine-reviewer 26 Oct): left as it was, its median stays API-only for this tick and the next two, i.e. a phantom
        50% halt right after the opening balance moved up, and on a new day's first tick update_equity would take that API-only
        median (5.48) as the day's opening balance: a halt line of 2.74 against a 136 total."""
        key = "alpha_counted_" + self.mode
        if self.mode != "live" or abs(alpha_add) < 0.01 or self.store.get(key):
            return
        today = time.strftime("%Y-%m-%d", time.gmtime())
        if self.risk.day == today and self.risk.day_start_equity > 0:
            old = self.risk.day_start_equity
            self.risk.day_start_equity += alpha_add
            self.store.event("info", f"Alpha account counted in equity from now ({alpha_add:+.2f} USDT): today's opening balance "
                                     f"{old:.2f} -> {self.risk.day_start_equity:.2f}")
        self.risk._eq_hist = [x + alpha_add for x in (getattr(self.risk, "_eq_hist", None) or [])]
        self.store.set(key, {"ts": now_ms(), "usd": round(alpha_add, 4)})

    def persist(self):
        self.store.set("risk_" + self.mode, self.risk.to_dict())
        if self.mode == "live":                          # the Alpha hold-back's reference survives a restart (broker._alpha_guard)
            g = alpha_guard_state()
            if g != getattr(self, "_alpha_guard_saved", None):
                self.store.set("alpha_guard_live", g)
                self._alpha_guard_saved = g
        if self.mode == "paper":
            self.store.set("paper", self.broker.to_dict())

    def check_kill_switch(self):
        stop_file = os.path.join(ROOT, "STOP")
        resume_file = os.path.join(ROOT, "RESUME")
        if os.path.exists(stop_file) and not self.risk.halted:
            self.risk.halted = True
            self.risk.halt_reason = "STOP file present"
            self.store.event("halt", "STOP file found: flattening and halting")
            self.flatten_all("STOP file")
            self.set_activity("halt", "bedroom", "Owner said STOP. Flat and halted.", 600, "worried")
        if self.risk.halted and self.risk.halt_reason == "STOP file present" and not os.path.exists(stop_file):
            self.risk.halted = False
            self.risk.halt_reason = ""
            self.store.event("info", "STOP file removed: resuming")
        if os.path.exists(resume_file):
            try:
                txt0 = open(resume_file, encoding="utf-8").read().strip()
            except OSError:
                txt0 = ""
            if txt0.startswith("dayopen="):                # correct today's opening balance (1 Oct: a phantom 516.56 was captured at the
                try:                                       # 05:30 IST day roll; the halt rule and the daily cap measure from it)
                    old = self.risk.day_start_equity
                    self.risk.day_start_equity = float(txt0.split("=")[1])
                    self.store.event("info", f"RESUME dayopen: today's opening balance {old:.2f} -> {self.risk.day_start_equity:.2f}")
                    self.notify.send(f"Today's opening balance corrected: {old:.2f} -> {self.risk.day_start_equity:.2f} USDT.")
                except ValueError:
                    pass
            elif self.risk.halted:
                self.risk.halted = False
                self.risk.halt_reason = ""
                try:                                       # RESUME may carry the true peak, e.g. "hwm=108.5"; otherwise reset to now
                    txt = open(resume_file, encoding="utf-8").read().strip()
                    self.risk.hwm = float(txt.split("=")[1]) if txt.startswith("hwm=") else (self.snap.get("equity_total", self.snap.get("equity", self.risk.hwm)) or self.risk.hwm)
                except Exception:
                    self.risk.hwm = self.snap.get("equity_total", self.snap.get("equity", self.risk.hwm)) or self.risk.hwm
                self.risk._eq_hist = []
                self.store.event("info", f"RESUME file found: halt cleared, high-water mark set to {self.risk.hwm:.2f}")
                self.notify.send("Resumed after halt.")
            try:
                os.remove(resume_file)
            except OSError:
                pass
        self.paused = os.path.exists(os.path.join(ROOT, "PAUSE"))

    # ------------------------------------------------------------ positions
    def _perp_pos(self, pos):
        """a live position of a perp runner (perp_top30 / perp_events), or a futures position on a coin with no spot price"""
        if pos.get("venue") != "fut":
            return False
        r = self.runners.get(LEGACY_NAMES.get(pos.get("strategy"), pos.get("strategy")))
        return (r is not None and r.perp) or bool(self.all_prices and pos["symbol"] not in self.all_prices)

    def _pos_px(self, pos, default=None):
        """the price a live position is stopped, trailed and closed at: the perp's last price for a perp runner's position (fresh
        within 120 s; spot as the fallback when the coin has one), else spot"""
        if self._perp_pos(pos):
            px = self.fut_prices.get(pos["symbol"]) if time.time() - self.fut_prices_ts <= 120 else None
            return px or self.prices.get(pos["symbol"]) or self.all_prices.get(pos["symbol"]) or default
        return self.prices.get(pos["symbol"], default)

    def check_positions(self, skip=None):
        for pos in self.store.open_positions():
            if skip and pos["symbol"] == skip:
                continue
            price = self._pos_px(pos)
            if not price and self._perp_pos(pos) and self.fut_prices and time.time() - self.fut_prices_ts <= 120:
                price = pos.get("extreme") or pos["entry"]   # perp gone from a fresh futures list (delisted/settled): never 'beyond' its
            if not price:                                     # stop; check_stop finds the exchange position gone and closes the row
                continue
            try:
                r = self.broker.check_stop(pos, price)
            except Exception as e:                       # one position's failure never skips the other positions' stops
                log.error("check_stop %s: %s", pos["symbol"], e)
                self._err(f"check_stop {pos['symbol']}: {e}")
                continue
            if not r:
                why = self._planned_exit(pos, price)
                if why:
                    try:
                        res = self.broker.close_position(pos, price)
                    except Exception as e:                   # retried next tick; the exchange stop still guards it
                        log.error("%s exit %s failed: %s", why, pos["symbol"], e)
                        self._broker_alert(f"{why} exit {pos['symbol']} failed, retried next tick: {e}")
                        continue
                    self._record_close(pos, res["exit"], res.get("fees", 0.0), why)
                continue
            if "replaced" in r:
                self.store.update_position(pos["id"], stop_order_id=r["replaced"])
                note = self._stop_note(r["replaced"])
                self.store.event("order", f"{pos['symbol']} " + (f"stop {pos['stop']:.4g} guarded on the exchange{note}" if note
                                                                  else f"stop re-placed at {pos['stop']:.4g}"))
                continue
            self._record_close(pos, r["exit"], r.get("fees", 0.0), r.get("why", "stop"))

    @staticmethod
    def _planned_exit(pos, price):
        """'target' / 'time exit' for a live position that carries them (only event-driven strategies store them: catalyst_live)"""
        tgt, exp = pos.get("target"), pos.get("expires_at")
        if tgt and ((pos["side"] == "long" and price >= tgt) or (pos["side"] == "short" and price <= tgt)):
            return "target"
        if exp and now_ms() >= exp:
            return "time exit"
        return None

    def watch_stops(self, skip=None):
        """The software stops while the engine thread is busy inside a futures churn clip (volume.py holds it in a post-only
        maker leg for up to 2 x fut_maker_wait_sec, so no tick runs): refresh the open positions' own prices and run the normal
        stop check. `skip` is the clip's pair: its futures position and orders are what the clip is working on, so that symbol
        keeps being checked by the regular tick only. Never raises: the clip must finish whatever happens here."""
        try:
            pos = [p for p in self.store.open_positions() if p["symbol"] != skip]
            if not pos:
                return
            syms = sorted({p["symbol"] for p in pos if not self._perp_pos(p)})    # perp positions: one futures price call
            if syms:
                self.prices.update(self.client.spot_prices(syms))
            if len(syms) < len({p["symbol"] for p in pos}):
                try:                                     # a futures outage must not skip the spot positions' check below
                    self.fut_prices.update({x["symbol"]: float(x["price"]) for x in self.client.fut_get("/fapi/v1/ticker/price")})
                    self.fut_prices_ts = time.time()
                except Exception as e:
                    log.warning("stop watch: futures prices failed: %s", e)
            self.check_positions(skip=skip)
        except Exception as e:
            log.warning("stop watch during churn failed: %s", e)

    def _record_close(self, pos, exit_px, exit_fees, why):
        fees = (pos.get("fees") or 0.0) + (exit_fees or 0.0)
        pnl = ((exit_px - pos["entry"]) if pos["side"] == "long" else (pos["entry"] - exit_px)) * pos["qty"] - fees
        self.store.close_position(pos["id"], exit_px, pnl, fees, why)
        r = pnl / pos["risk_usdt"] if pos.get("risk_usdt") else 0.0
        txt = f"CLOSED {pos['side'].upper()} {pos['symbol']} @ {exit_px:.4g} -> {pnl:+.2f} USDT ({r:+.1f}R) [{why}] ({pos.get('strategy')})"
        self.store.event("trade", txt, {"pnl": pnl})
        self.notify.send(txt)
        if pnl >= 0:
            self.set_activity("celebrate", "hall", f"Banked {pnl:+.2f} USDT on {pos['symbol']} ({r:+.1f}R).", 180, "happy")
        else:
            self.set_activity("charts", "tradingroom", f"Stopped out of {pos['symbol']} for {pnl:+.2f} USDT. Small loss, by design.", 180, "meh")
        log.info(txt)

    def flatten_all(self, why):
        for pos in self.store.open_positions():
            price = self._pos_px(pos, pos["entry"])
            try:
                r = self.broker.close_position(pos, price)
                self._record_close(pos, r["exit"], r.get("fees", 0.0), why)
            except Exception as e:
                log.exception("flatten %s failed: %s", pos["symbol"], e)
                self._err(f"flatten {pos['symbol']}: {e}")

    # ------------------------------------------------------------ shadow book (unproven strategies trade on paper inside live)
    def _refresh_fut_prices(self):
        """every USDT-M last price (one public call, weight 2), only while a perp_top30 runner exists. The client spends 9-54 s
        (180 s on a 429) before it gives up on a futures call: after a failure the next try waits 5 min, and maybe_scan holds the
        perp_top30 scans (60 kline calls) while these prices are stale, so a futures outage cannot stall the live stop checks."""
        if time.time() < self.fut_prices_retry or not (any(r.perp for r in self.runners.values())
                                                       or any(self._perp_pos(p) for p in self.store.open_positions())):
            return
        try:
            self.fut_prices = {x["symbol"]: float(x["price"]) for x in self.client.fut_get("/fapi/v1/ticker/price")}
            self.fut_prices_ts = time.time()
        except Exception as e:                           # keep the last prices for the paper stops; scans wait (maybe_scan)
            self.fut_prices_retry = time.time() + 300
            log.warning("futures prices failed (next try in 5 min, perp_top30 scans wait): %s", e)

    def _shadow_px(self, sp, r=None):
        """the price a shadow position is marked, stopped and closed at: the perp's last price for a perp_top30 runner, else spot"""
        r = r or self.runners.get(sp["strategy"])
        if r is not None and r.perp:
            return self.fut_prices.get(sp["symbol"])
        return self.prices.get(sp["symbol"]) or self.all_prices.get(sp["symbol"])

    def check_shadow(self):
        for sp in self.store.open_shadow():
            # A coin that left the universe is not in self.prices: fall back to every spot price of the tick (funding_fade
            # shadows froze at entry from 17 Sep to 12 Oct 2026 without this), and let an expired one close on the futures mark.
            price = self._shadow_px(sp)
            expired = bool(sp.get("expires_at")) and now_ms() >= sp["expires_at"]
            if not price and expired and time.time() >= self.shadow_mark_retry.get(sp["symbol"], 0):
                try:
                    price = self.client.fut_mark_price(sp["symbol"])
                except Exception as e:                    # no perp either: one futures call per symbol per 15 min, not per tick
                    self.shadow_mark_retry[sp["symbol"]] = time.time() + 900
                    log.debug("shadow %s: no spot price and no futures mark: %s", sp["symbol"], e)
            if not price:
                continue
            r = self.runners.get(sp["strategy"])
            trail_fn = getattr(r.mod, "shadow_trail", None) if r else None    # catalyst_runner (owner 12 Oct): paper trailing stop
            try:
                t = trail_fn(r.params, sp, price) if trail_fn else None
                if t and (t[0] != sp["stop"] or t[1] != sp.get("extreme")):
                    self.store.update_shadow(sp["id"], stop=t[0], extreme=t[1])
                    sp["stop"], sp["extreme"] = t
            except Exception as e:                        # a paper trail must never break the tick (halt re-check, news, scans follow)
                log.warning("shadow trail %s #%s failed: %s", sp["symbol"], sp.get("id"), e)
            hit = (sp["side"] == "long" and price <= sp["stop"]) or (sp["side"] == "short" and price >= sp["stop"])
            tgt = sp.get("target")
            hit_t = bool(tgt) and ((sp["side"] == "long" and price >= tgt) or (sp["side"] == "short" and price <= tgt))
            if hit or hit_t or expired:
                self._close_shadow(sp, price, "stop" if hit else "target" if hit_t else "time exit")

    def _close_shadow(self, sp, price, why):
        px = price * (1 - 0.0007) if sp["side"] == "long" else price * (1 + 0.0007)
        pnl = ((px - sp["entry"]) if sp["side"] == "long" else (sp["entry"] - px)) * sp["qty"] - sp["notional"] * 0.002
        r = pnl / sp["risk_usdt"] if sp.get("risk_usdt") else 0.0
        self.store.close_shadow(sp["id"], px, pnl, r, why)
        self.store.event("shadow", f"[{sp['strategy']}] shadow {sp['side']} {sp['symbol']} closed {r:+.2f}R ({why})")

    def open_shadow(self, runner, symbol, sig, price):
        equity = self.snap.get("equity", 100.0) or 100.0
        venue = "spot" if sig["side"] == "long" and not runner.perp else "fut"
        f = self.broker.filt(symbol, venue) or {"step": 0.0, "min_notional": 5, "min_qty": 0}
        rp = dict(self.rp)
        rp["risk_per_trade_pct"] = runner.risk_pct
        sz = R.size_position(equity, price, sig["stop"], sig["side"], f, rp, leverage=self.rp["futures_leverage"])
        if "error" in sz:
            if not runner.perp:
                return None
            # perp_top30 (31 Oct paper review against the lab): the paper book keeps every lab signal, sized at the risk budget
            # without the exchange's minimum lot (R does not depend on size); the event records that a live runner could not open it
            self.store.event("shadow", f"[{runner.name}] live could not open {sig['side']} {symbol} ({sz['error']}); paper keeps it")
            sz = R.size_position(equity, price, sig["stop"], sig["side"], {"step": 0.0, "min_notional": 0.0, "min_qty": 0.0},
                                 dict(rp, min_trade_usdt=0.0), leverage=self.rp["futures_leverage"])
            if "error" in sz:
                return None
        px = price * (1 + 0.0007) if sig["side"] == "long" else price * (1 - 0.0007)
        sp = {"strategy": runner.name, "symbol": symbol, "side": sig["side"], "qty": sz["qty"], "entry": px, "stop": sig["stop"],
              "target": sig.get("target"), "expires_at": now_ms() + int(sig["max_hours"] * 3600 * 1000) if sig.get("max_hours") else None,
              "opened_at": now_ms(), "reason": sig["reason"], "risk_usdt": abs(px - sig["stop"]) * sz["qty"], "notional": sz["notional"],
              "extreme": px}
        self.store.add_shadow(sp)
        self.store.event("shadow", f"[{runner.name}] shadow {sig['side'].upper()} {symbol} @ {px:.4g}, stop {sig['stop']:.4g}. {sig['reason']}")
        self.set_activity("trade", "tradingroom", f"Shadow trade ({runner.label}): {sig['side'].upper()} {symbol[:-4]} on paper. {sig['reason'][:70]}", 150, "focused")
        return sp

    # ------------------------------------------------------------ news & promos
    def do_news(self):
        self.set_activity("news", "newsroom", "Reading the news...", 60)
        funding = {}
        try:
            for row in self.client.fut_premium_index():
                if row["symbol"] in self.symbols:
                    funding[row["symbol"]] = float(row.get("lastFundingRate", 0))
        except Exception as e:
            log.debug("funding fetch failed: %s", e)
        try:
            self.ticker24 = self.client.spot_ticker24(self.symbols[:60])
        except Exception:
            pass
        n = self.news.fetch(funding)
        self.set_activity("news", "newsroom", n["summary"], 75)
        self.store.event("news", n["summary"])
        if n["shock"]:
            hrs = self.rp["halt_hours_after_news_shock"]
            if not self.risk.halt_until or self.risk.halt_until < time.time():
                self.risk.halt_until = time.time() + hrs * 3600
                self.store.event("halt", f"news shock: no new trades for {hrs}h: {n['shock_reason'][:120]}")
                self.notify.send(f"News shock, pausing entries {hrs}h: {n['shock_reason'][:200]}")
                self.set_activity("news", "newsroom", "Bad news. Sitting out for a day.", 300, "worried")
        try:
            self.funding_radar(funding)
        except Exception as e:
            log.debug("funding radar failed: %s", e)
        for r in self.runners.values():   # event-driven strategies react right after a news read
            if r.event_driven:
                try:
                    self.scan_events(r)
                except Exception as e:
                    log.exception("event scan %s failed: %s", r.name, e)

    def funding_radar(self, funding):
        """Flag a real hedged-carry opportunity (positive funding >= 0.15%/8h for 3 straight periods on a spot-listed perp)."""
        for sym, fr in funding.items():
            if fr < 0.0015 or self.radar_cooldown.get(sym, 0) > time.time():
                continue
            self.radar_cooldown[sym] = time.time() + 8 * 3600
            try:
                h = self.client.fut_get("/fapi/v1/fundingRate", {"symbol": sym, "limit": 4})
            except Exception:
                continue
            rates = [float(x["fundingRate"]) for x in h[-3:]]
            if len(rates) == 3 and min(rates) >= 0.0015:
                apr = sum(rates) / 3 * 3 * 365 * 100
                add_engine_task(self.store, f"carry:{sym}:{h[-1]['fundingTime']}", f"Funding carry: {sym} paying {rates[-1]*100:.2f}%/8h (~{apr:.0f}% APR)",
                                ["Hedged carry = buy the coin on Spot and short the same amount on USD-M futures (isolated, 1x).",
                                 "Funding is paid every 8h (00:00, 08:00, 16:00 UTC) to the short leg while the rate stays positive.",
                                 f"Round-trip fees are ~0.3%, so it needs roughly {max(1, round(0.003 / max(rates[-1], 1e-6)))} funding periods just to break even.",
                                 "Exit both legs when the rate drops under 0.03%/8h. Watch the perp/spot basis at exit."],
                                reward=f"~{rates[-1]*100:.2f}% per 8h on the hedged notional", deadline="while funding stays high", kind="carry", fit="maybe",
                                note="The bot does not run carry automatically: its backtest found almost no such setups in 2026 and thin perps slip. This is a heads-up for a manual, small hedged trade.")
                self.store.event("task", f"Funding radar: {sym} {rates[-1]*100:.2f}%/8h for 3 periods")

    def do_promos(self):
        promos = fetch_promos()
        if promos is None:
            return
        known = {q["url"] for q in self.promos}
        new = [p for p in promos if p["url"] not in known]
        self.promos = promos
        self.store.set("promos", promos)
        easy = [p for p in new if p["tag"] == "easy"]
        if easy and known:
            self.store.event("promo", "New claimable promo: " + easy[0]["title"][:110])
            self.notify.send("Promo worth a look: " + easy[0]["title"] + "\n" + easy[0]["url"])
            self.set_activity("news", "newsroom", "Promo spotted: " + easy[0]["title"][:90] + ". Owner, claim it in the app!", 150)
        try:
            made = build_promo_tasks(self.store, self.env, promos)
            if made:
                self.store.event("task", f"{made} new owner task(s) added to the task bar")
        except Exception as e:
            log.exception("task build failed: %s", e)

    # ------------------------------------------------------------ scanning
    def maybe_scan(self, r):
        if r.event_driven:
            return
        now = now_ms()
        delay = self.cfg.get("engine", {}).get("scan_delay_sec", 45) * 1000
        last_closed = (now // r.tf_ms - 1) * r.tf_ms
        if r.perp and time.time() - self.fut_prices_ts > 120:
            return                                       # futures API failing (or no perp price yet): no kline calls this tick
        if r.perp and not self._perp_symbols(r, last_closed, now):
            return                                       # that month's list is still being built (background): scan after it
        if now < last_closed + r.tf_ms + delay:
            return
        due = [s for s in r.symbols if r.last_bar.get(s, 0) < last_closed]
        if not due:
            return
        rank = True
        if r.bar_close_only:
            # Daily / cross-sectional runners rank once per bar, within rank_window_sec of the close. A universe refresh or an
            # engine restart later in the bar used to re-rank the stale daily bar and enter at the live price with the close's
            # stop (MOVR 2 Oct 07:11, RAY 6 Oct 16:27 UTC); now such a scan refreshes candles, manages open positions and runs rank exits, but enters nothing.
            window = self.cfg.get("engine", {}).get("rank_window_sec", 3600) * 1000
            rank = r.rank_bar < last_closed and now < last_closed + r.tf_ms + window
        self.scan(r, due, last_closed, rank=rank)

    def _perp_symbols(self, r, bar_t, now):
        """perp_top30 runner: r.members = the lab's top-N perps for the month of the bar being scanned (the lab's in_universe()
        uses the signal bar's month), r.symbols = those plus whatever the runner still holds (trails and exits ignore the
        universe, like the lab). The current month's list is requested too, so it is built before its first bar closes.
        False while the bar month's list is not ready."""
        top = int(r.cfg.get("max_symbols", 30))
        uni = self.perp_unis.get(top)
        if uni is None:
            uni = self.perp_unis[top] = PerpTopMonthly(top)
        month = time.strftime("%Y-%m", time.gmtime(bar_t / 1000))
        if r.members_month != month:
            members = uni.get(month)
            if not members:
                return False
            r.members, r.members_month = set(members), month
        uni.get(time.strftime("%Y-%m", time.gmtime(now / 1000)))    # on the 1st: builds the new month's list before its bar closes
        held = {p["symbol"] for p in self.store.open_shadow() if p["strategy"] == r.name}
        held |= {p["symbol"] for p in self.store.open_positions() if LEGACY_NAMES.get(p["strategy"], p["strategy"]) == r.name}
        r.symbols = sorted(r.members) + sorted(held - r.members)
        return True

    def scan(self, r, symbols, bar_t, rank=True):
        self.set_activity("scan", "tradingroom", f"{r.tf} candle closed. {r.label}: scanning {len(symbols)} pairs...", 90)
        open_pos = {p["symbol"]: p for p in self.store.open_positions() if LEGACY_NAMES.get(p["strategy"], p["strategy"]) == r.name}
        open_shadow = {p["symbol"]: p for p in self.store.open_shadow() if p["strategy"] == r.name}
        placed, fresh = [], []
        down = 0                                         # perp_top30: futures kline calls failed in a row ('unknown symbol' aside)
        for s in symbols:
            try:
                cs = M.closed_candles(M.fetch_klines(self.client, s, r.tf, limit=min(1000, r.mod.min_bars(r.params) + 60),
                                                     futures=r.perp), r.tf)
                down = 0
                if not cs or cs[-1]["t"] < bar_t:
                    continue
                r.candles[s] = cs
                r.ind[s] = r.mod.compute(cs, r.params)
                r.last_bar[s] = cs[-1]["t"]
                fresh.append(s)
            except BinanceError as e:
                down += getattr(e, "status", None) != 400
                log.error("candles %s: %s", s, e)
            except Exception as e:
                down += 1
                log.exception("candles %s failed: %s", s, e)
            if r.perp and down >= 3:                     # futures API failing (each failed call holds the tick 9-54 s): pause the
                for x in fresh:                          # perp_top30 scans 5 min (maybe_scan) and redo this whole bar later in the
                    r.last_bar.pop(x, None)              # rank window: no partial cross-section, no lost cross
                self.fut_prices_ts, self.fut_prices_retry = 0.0, time.time() + 300
                log.warning("%s: futures candles failing; perp_top30 scans paused 5 min", r.name)
                return
        if r.tf == "4h" and "BTCUSDT" in r.candles:
            self._update_btc_bias(r.candles["BTCUSDT"])
        for s in fresh:   # manage what is open (live + shadow) on the new bar
            i = len(r.candles[s]) - 1
            if s in open_pos:
                try:
                    self.manage_position(r, open_pos[s], r.candles[s], r.ind[s], i)
                except Exception as e:
                    log.exception("manage %s failed: %s", s, e)
                    self._err(f"manage {s}: {e}")
            if s in open_shadow:
                self.manage_shadow(r, open_shadow[s], r.candles[s], r.ind[s], i)
        elig = set(r.symbols) if r.members is None else r.members     # perp_top30: rank and enter only the bar month's members
        try:
            if r.bar_close_only and rank:
                r.rank_bar = bar_t
                self.store.set(f"rank_bar_{r.name}", bar_t)
            if r.cross:   # rank exits run on every scan (a missed close or a restart must not skip them); only entries wait for the close
                i_by = {s: len(r.candles[s]) - 1 for s in r.candles if s in r.symbols and s in elig}
                open_syms = list(open_pos if r.mode == "live" else open_shadow)
                mok = (self.btc_bias >= 0) if r.btc_filter else True
                entries, exits = r.mod.rank_signals(r.candles, r.ind, i_by, r.params, open_syms, market_ok=mok)
                for s, why in exits:
                    if r.mode == "live" and s in open_pos:
                        res = self.broker.close_position(open_pos[s], self._pos_px(open_pos[s], open_pos[s]["entry"]))
                        self._record_close(open_pos[s], res["exit"], res.get("fees", 0.0), why)
                    elif s in open_shadow:
                        self._close_shadow(open_shadow[s], self._shadow_px(open_shadow[s], r) or open_shadow[s]["entry"], why)
                for e in (entries if rank else []):
                    out = self.try_enter(r, e["symbol"], e)
                    if out:
                        placed.append(out)
            elif not r.cross and rank:
                for s in fresh:
                    if s in open_pos or s in open_shadow or s not in elig:
                        continue
                    i = len(r.candles[s]) - 1
                    sig = r.mod.signal_at(r.candles[s], r.ind[s], i, r.params)
                    if sig:
                        out = self.try_enter(r, s, sig)
                        if out:
                            placed.append(out)
        except Exception as e:
            log.exception("entries %s failed: %s", r.name, e)
            self._err(f"{r.name}: {e}")
        r.last_scan = time.time()
        if placed:
            try:
                self.snap = self.broker.sync((self.all_prices or self.prices) if self.mode == "live" else self.prices, full=True)   # all prices: campaign coins (bStocks in margin) count
            except Exception:
                pass
            self.set_activity("trade", "tradingroom", " | ".join(placed)[:220], 300, "focused")
        else:
            bias = "up" if self.btc_bias > 0 else "down" if self.btc_bias < 0 else "?"
            self.set_activity("charts", "tradingroom", f"{r.label}: no setup on {len(fresh)} pairs. BTC daily bias {bias}. Patience.", 120)

    def scan_events(self, r):
        """Event-driven runner (news catalyst): the module derives signals from the latest news + prices."""
        open_pos = {p["symbol"] for p in self.store.open_positions() if p["strategy"] == r.name}
        open_shadow = {p["symbol"] for p in self.store.open_shadow() if p["strategy"] == r.name}
        for sig in r.mod.event_signals(self, r) or []:
            s = sig["symbol"]
            if s in open_pos or s in open_shadow:
                continue
            if self.try_enter(r, s, sig) and sig.get("once_key"):   # labmirror: a lab trade is entered once, never again after its exit
                done = (self.store.get(f"mirror_done_{r.name}", []) or [])[-499:]
                self.store.set(f"mirror_done_{r.name}", done + [sig["once_key"]])

    def try_enter(self, r, symbol, sig):
        price = self.fut_prices.get(symbol) if r.perp else self.prices.get(symbol)
        if not price:
            return None
        if sig["side"] == "short" and not r.allow_short:
            return None
        if r.btc_filter and not r.cross:
            if (sig["side"] == "long" and self.btc_bias < 0) or (sig["side"] == "short" and self.btc_bias > 0):
                self.store.event("skip", f"[{r.name}] {symbol} {sig['side']}: BTC daily bias against it")
                return None
        if r.mode == "shadow":
            sp = self.open_shadow(r, symbol, sig, price)
            return f"shadow {sig['side'].upper()} {symbol[:-4]}" if sp else None
        ok, why = self.gate(r, sig, symbol)
        if not ok:
            self.store.event("skip", f"[{r.name}] {symbol} {sig['side']} skipped: {why}")
            return None
        return self.enter(r, symbol, sig, price)

    def gate(self, r, sig, symbol):
        equity = self.snap.get("equity", 0)
        open_pos = self.store.open_positions()
        for p in open_pos:
            p["price_now"] = self._pos_px(p, p["entry"])
        ok, why = self.risk.can_open(equity, open_pos, time.time(), day_equity=self.snap.get("equity_total", equity))
        if not ok:
            return False, why
        held = [p for p in open_pos if p["symbol"] == symbol]
        if held:                                            # one coin, one slot: two strategies do not stack the same coin
            return False, f"{symbol[:-4]} already held by {LEGACY_NAMES.get(held[0]['strategy'], held[0]['strategy'])}"
        ex = next((p for p in (self.snap.get("fut_positions") or []) if p.get("symbol") == symbol), None)
        if ex:                                              # one-way mode: our order would net with it; a lost entry reply must not double
            return False, f"{symbol[:-4]}: an untracked futures position ({ex.get('amt')}) is open on the exchange"
        farm = next((t for t in self.store.all_tasks() if t["status"] == "running" and (t.get("progress") or {}).get("pair") == symbol
                     and float((t.get("campaign") or {}).get("period_end_ts") or 9e15) > now_ms()), None)
        if farm:                                            # nor a coin the churn farm trades: its perp legs net with ours (one-way mode) and re-lever the symbol
            return False, f"{symbol[:-4]} is the churn farm's pair (task #{farm['id']})"
        mine = [p for p in open_pos if LEGACY_NAMES.get(p["strategy"], p["strategy"]) == r.name]
        if len(mine) >= r.max_positions:
            return False, f"{r.name} at its max of {r.max_positions} positions"
        cap_s = int(self.rp.get("max_short_positions") or 0)   # owner 27 Oct: the short books are one 'alts go down' bet together
        if sig["side"] == "short" and cap_s and sum(p["side"] == "short" for p in open_pos) >= cap_s:
            return False, f"{cap_s} shorts already open (risk.max_short_positions)"
        cap = float(r.cfg.get("max_loss_usdt") or 0)       # a pilot's own loss limit: closed losses plus what its open stops still risk
        if cap > 0:
            at_risk = sum(max(0.0, ((p["entry"] - p["stop"]) if p["side"] == "long" else (p["stop"] - p["entry"])) * p["qty"]) for p in mine)
            if self.store.strategy_stats(r.name)["pnl"] - at_risk <= -cap:
                return False, f"{r.name} pilot loss limit reached ({cap:.0f} USDT incl. open stop risk); owner decides whether it continues"
        if self.paused:
            return False, "PAUSE file present"
        ncfg = self.cfg.get("news", {})
        score = self.news.last.get("score", 0.0)
        if sig["side"] == "long" and score < ncfg.get("block_longs_below", -0.5):
            return False, f"news mood too negative ({score:+.2f})"
        if sig["side"] == "short" and score > ncfg.get("block_shorts_above", 0.5):
            return False, f"news mood too positive ({score:+.2f})"
        fr = self.news.last.get("funding", {}).get(symbol)
        ext = ncfg.get("funding_extreme", 0.001)
        if fr is not None and r.name != "funding_fade":
            if sig["side"] == "long" and fr > ext:
                return False, f"funding extreme {fr*100:.3f}% (crowded longs)"
            if sig["side"] == "short" and fr < -ext:
                return False, f"funding extreme {fr*100:.3f}% (crowded shorts)"
        if sig["side"] == "short" and not self.broker.futures_ok:
            return False, "futures not available"
        return True, "ok"

    def enter(self, r, symbol, sig, price):
        venue = "spot" if sig["side"] == "long" else "fut"
        lev_cfg = min(r.leverage or self.rp["futures_leverage"], self.rp["futures_leverage"])   # a runner's own leverage, never above the account's
        if (sig["side"] == "short" and sig["stop"] <= price) or (sig["side"] == "long" and sig["stop"] >= price):
            self.store.event("skip", f"[{r.name}] {symbol} {sig['side']}: stop {sig['stop']:.6g} is already through the price {price:.6g}")
            return None
        stop_dist = abs(price - sig["stop"]) / price if price else 1.0
        if r.perp:                                          # perp runners trade the perp only, both sides (their signals and prices are the perp's)
            venue = "fut"
            if not self.broker.ensure_fut_filter(symbol):
                self.store.event("skip", f"[{r.name}] {symbol} {sig['side']}: no tradable USDT-M perpetual")
                return None
        elif (sig["side"] == "long" and self.rp.get("futures_longs") and not r.cfg.get("spot_only") and self.broker.mode == "live" and self.broker.futures_ok
                and self.broker.filt(symbol, "fut") and stop_dist <= 0.75 / lev_cfg):
            venue = "fut"                                   # owner 30 Sep 2026: longs on the perp at 3x too (spot if no perp / stop too far)
        if venue == "fut" and sig["side"] == "long" and not hasattr(self.broker, "open_long_fut"):
            self.store.event("skip", f"[{r.name}] {symbol} long: the paper broker has no futures longs")
            return None
        if venue == "fut" and stop_dist > 0.75 / lev_cfg:  # the stop must fire well before an isolated position's liquidation
            self.store.event("skip", f"[{r.name}] {symbol} {sig['side']}: stop {stop_dist * 100:.0f}% away is too far for "
                                     f"{lev_cfg}x futures (max {75 / lev_cfg:.0f}%)")
            return None
        f = self.broker.filt(symbol, venue)
        if not f:
            return None
        equity = self.snap["equity"]
        free = self.snap["spot_usdt_free"] + self.snap.get("earn_usdt_only", self.snap.get("earn_usdt", 0.0))
        if any(t["status"] == "running" for t in self.store.all_tasks()):        # keep cash for the running churn (button windows / tournament tails)
            free -= float((self.cfg.get("volume") or {}).get("reserve_usdt", 0))
        lev = lev_cfg if venue == "fut" else 1
        rp = dict(self.rp)
        rp["risk_per_trade_pct"] = r.risk_pct
        rp["risk_stretch"] = float(r.cfg.get("risk_stretch") or rp["risk_stretch"])   # a runner's own min-lot stretch (27 Oct)
        sz = R.size_position(equity, price, sig["stop"], sig["side"], f, rp, free_cash=free, leverage=lev)
        if "error" in sz:
            self.store.event("skip", f"[{r.name}] {symbol} {sig['side']}: {sz['error']}")
            return None
        cap = float(r.cfg.get("max_loss_usdt") or 0)       # the pilot loss limit counts this trade's own stop risk too (a min lot
        if cap > 0:                                         # stretched to 2x must not carry the pilot past its cap; gate() checks before sizing)
            mine = [p for p in self.store.open_positions() if LEGACY_NAMES.get(p["strategy"], p["strategy"]) == r.name]
            at_risk = sum(max(0.0, ((p["entry"] - p["stop"]) if p["side"] == "long" else (p["stop"] - p["entry"])) * p["qty"]) for p in mine)
            if self.store.strategy_stats(r.name)["pnl"] - at_risk - sz["risk_usdt"] < -cap:
                self.store.event("skip", f"[{r.name}] {symbol} {sig['side']}: its {sz['risk_usdt']:.2f} USDT stop risk would pass the "
                                         f"pilot loss limit ({cap:.0f} USDT incl. open stop risk)")
                return None
        self.set_activity("trade", "tradingroom", f"{r.label}: entering {sig['side'].upper()} {symbol}. {sig['reason']}", 240, "focused")
        try:
            if sig["side"] == "long" and venue == "fut":
                res = self.broker.open_long_fut(symbol, sz["qty"], sig["stop"], price, leverage=lev_cfg)
            elif sig["side"] == "long":
                res = self.broker.open_long(symbol, sz["notional"], sig["stop"], price)
            else:
                res = self.broker.open_short(symbol, sz["qty"], sig["stop"], price, leverage=lev_cfg)
        except Exception as e:
            log.exception("entry %s failed: %s", symbol, e)
            self.store.event("error", f"entry {symbol} {sig['side']} failed: {e}")
            self._err(f"entry {symbol}: {e}")
            return None
        pos = {"symbol": symbol, "side": sig["side"], "venue": res["venue"], "qty": res["qty"], "entry": res["entry"],
               "stop": sig["stop"], "initial_stop": sig["stop"], "extreme": res["entry"], "opened_at": now_ms(),
               "stop_order_id": res.get("stop_order_id"), "strategy": r.name, "reason": sig["reason"],
               "risk_usdt": abs(res["entry"] - sig["stop"]) * res["qty"], "fees": res.get("fees", 0.0), "notional": res["notional"]}
        if r.event_driven or r.perp:     # catalyst_live (owner 13 Oct), perp runners (27 Oct): the shadow book's target + time exit
            pos["target"] = sig.get("target")
            pos["expires_at"] = (int(sig["expires_at"]) if sig.get("expires_at") else
                                 now_ms() + int(sig["max_hours"] * 3600 * 1000) if sig.get("max_hours") else None)
        pid = self.store.add_position(pos)
        txt = (f"OPEN {sig['side'].upper()} {symbol} {res['qty']:.6g} @ {res['entry']:.6g} (~{res['notional']:.2f} USDT), "
               f"stop {sig['stop']:.6g}, risk {pos['risk_usdt']:.2f} USDT ({pos['risk_usdt']/equity*100:.1f}%). [{r.name}] {sig['reason']}")
        self.store.event("trade", txt, {"id": pid})
        self.notify.send(txt)
        log.info(txt)
        if self.mode == "live" and self._stop_note(res.get("stop_order_id")):
            self.store.event("info", f"{symbol}: stop {sig['stop']:.6g} is beyond the exchange's 20% band; the engine watches it every 30s"
                                     f"{self._stop_note(res.get('stop_order_id'))}")
        elif not res.get("stop_order_id") and self.mode == "live":
            if venue == "spot" and not self.broker.spot_stop_in_range(symbol, sig["stop"], res["entry"]):
                self.store.event("info", f"{symbol}: stop is beyond the exchange's 20% band and no exchange disaster stop could be placed yet; "
                                         "the engine watches it every 30s and retries")
            else:
                self.store.event("error", f"{symbol}: stop order NOT placed, will retry every tick")
        return f"{sig['side'].upper()} {symbol[:-4]} {res['notional']:.0f} USDT, stop {sig['stop']:.4g}"

    def manage_position(self, r, pos, cs, ind, i):
        c = cs[i]
        extreme = max(pos["extreme"] or pos["entry"], c["h"]) if pos["side"] == "long" else min(pos["extreme"] or pos["entry"], c["l"])
        new_stop = self._trail(r, pos, cs, ind, i, extreme)
        bars_held = int((now_ms() - pos["opened_at"]) // r.tf_ms)
        since_ext = int((now_ms() - (pos.get("extreme_at") or pos["opened_at"])) // r.tf_ms)
        try:
            why = r.mod.exit_signal(cs, ind, i, r.params, pos["side"], bars_held=bars_held, bars_since_extreme=since_ext,
                                    entry=pos["entry"], risk_per_unit=(pos["risk_usdt"] / pos["qty"]) if pos.get("risk_usdt") and pos.get("qty") else None)
        except TypeError:
            why = r.mod.exit_signal(cs, ind, i, r.params, pos["side"])
        if why:
            res = self.broker.close_position(pos, self._pos_px(pos, c["c"]))
            self._record_close(pos, res["exit"], res.get("fees", 0.0), why)
            return
        fields = {"extreme": extreme}
        if extreme != (pos["extreme"] or pos["entry"]):
            fields["extreme_at"] = now_ms()
        px = self._pos_px(pos)
        if px and ((pos["side"] == "long" and new_stop >= px) or (pos["side"] != "long" and new_stop <= px)):
            # the trail is already through the price (5 Oct: NIGHT trail 0.0486 with the price at 0.0455): the stop it would have
            # placed is hit, so exit now like that stop would have, instead of holding on the old, much wider stop
            res = self.broker.close_position(pos, px)
            self._record_close(pos, res["exit"], res.get("fees", 0.0), f"trail stop {new_stop:.6g} already passed (software)")
            return
        if abs(new_stop - pos["stop"]) / pos["stop"] > 0.001:
            try:
                oid = self.broker.replace_stop(pos, new_stop, self._pos_px(pos))
                fields.update(stop=new_stop, stop_order_id=oid)
                self.store.event("order", f"{pos['symbol']} trail stop {pos['stop']:.6g} -> {new_stop:.6g}" + (self._stop_note(oid) if oid else " (software)"))
            except Exception as e:
                log.error("trail %s failed: %s", pos["symbol"], e)
                self._err(f"trail {pos['symbol']}: {e}")
        self.store.update_position(pos["id"], **fields)

    @staticmethod
    def _trail(r, row, cs, ind, i, extreme):
        """the module's trailing stop for a live or shadow row. A TRAIL_FROM_ENTRY module (emacross1d: the lab trails at the entry's
        stop distance, not today's ATR) also gets entry_dist = |entry - initial stop| = risk_usdt / qty, fixed at the entry."""
        if getattr(r.mod, "TRAIL_FROM_ENTRY", False) and row.get("risk_usdt") and row.get("qty"):
            return r.mod.trail_stop(cs, ind, i, r.params, row["side"], row["stop"], extreme, entry_dist=row["risk_usdt"] / row["qty"])
        return r.mod.trail_stop(cs, ind, i, r.params, row["side"], row["stop"], extreme)

    def manage_shadow(self, r, sp, cs, ind, i):
        c = cs[i]
        extreme = max(sp["extreme"] or sp["entry"], c["h"]) if sp["side"] == "long" else min(sp["extreme"] or sp["entry"], c["l"])
        new_stop = self._trail(r, sp, cs, ind, i, extreme)
        self.store.update_shadow(sp["id"], stop=new_stop, extreme=extreme)

    # owner 14 Oct 2026: "Each and every event should be analysed and joined if needed ... do trade volume as required for the
    # task. Volume will count in multiple promos." The promo desk (Claude, daily) analyses a promo and, when a volume task is worth
    # it, creates the card here; joining it ("joined") still runs volume.analyse(), the fee caps and every risk gate as for any
    # campaign. Validation only: what may be asked for is bounded here, never by the caller.
    NEW_TASK_MAX_VOLUME = {"spot": 5000.0, "futures": 2000.0, "margin": 5000.0}
    NEW_TASK_MAX_DAYS = 62

    def new_volume_task(self, d):
        product = str(d.get("product") or "spot").lower()
        asked = [str(s).upper() for s in (d.get("pairs") or [])]
        pairs = [s for s in asked if s.endswith("USDT")]
        try:
            vol = float(d.get("threshold_volume_usdt") or 0)
            reward = float(d.get("reward_value_usdt") or 0)
            fee = None if d.get("fee_rate") is None else float(d["fee_rate"])
            end_ts = int(d.get("period_end_ts") or 0)
            clip = None if d.get("clip_usdt") is None else float(d["clip_usdt"])
            every = None if d.get("interval_sec") is None else float(d["interval_sec"])
        except (TypeError, ValueError, OverflowError):
            return {"ok": False, "error": "volume, reward, fee_rate, clip_usdt, interval_sec and period_end_ts must be numbers"}
        if not all(math.isfinite(x) for x in (vol, reward, fee or 0.0, clip or 0.0, every or 0.0)):
            return {"ok": False, "error": "volume, reward, fee_rate, clip_usdt and interval_sec must be finite numbers"}
        if product not in self.NEW_TASK_MAX_VOLUME or not pairs or len(pairs) != len(asked) or len(pairs) > 3:
            return {"ok": False, "error": "product must be spot, margin or futures with 1-3 USDT pairs"}
        if not 0 < vol <= self.NEW_TASK_MAX_VOLUME[product]:
            return {"ok": False, "error": f"volume must be > 0 and <= {self.NEW_TASK_MAX_VOLUME[product]:.0f} USDT for {product}"}
        if reward <= 0 or not now_ms() < end_ts <= now_ms() + self.NEW_TASK_MAX_DAYS * 86400000:
            return {"ok": False, "error": f"reward > 0 and a period_end_ts within the next {self.NEW_TASK_MAX_DAYS} days are required"}
        if fee is not None and (product not in ("spot", "margin") or not 0 <= fee <= 0.002):
            return {"ok": False, "error": "fee_rate is the pair's MAKER rate in [0, 0.002] and applies to spot/margin tasks only (their clips are post-only)"}
        if clip is not None and not 10.0 <= clip <= 150.0:
            return {"ok": False, "error": "clip_usdt must be within [10, 150] USDT"}
        if every is not None and not 60.0 <= every <= 3600.0:
            return {"ok": False, "error": "interval_sec must be within [60, 3600]"}
        count = str(d.get("count") or "both").lower()  # 'buy': only the buy legs count toward the threshold (bStocks tasks)
        if count not in ("buy", "both"):
            return {"ok": False, "error": "count must be 'buy' or 'both'"}
        if product == "futures":                      # the futures clip needs the perp's filters, loaded only for universe pairs
            missing = [s for s in pairs if not (self.broker.filt(s, "fut") or self.broker.ensure_fut_filter(s))]
            if missing:
                return {"ok": False, "error": f"no futures filters loaded for {', '.join(missing)}: the churn could not place a clip"}
        if product == "margin":                       # cross margin must list the pair with buying and selling allowed
            bad = []
            for s in pairs:
                try:
                    m = self.client.margin_pair(s)
                except Exception as ex:
                    return {"ok": False, "error": f"cross margin pair check failed: {str(ex)[:120]}"}
                if not (m.get("isMarginTrade") and m.get("isBuyAllowed") and m.get("isSellAllowed")):
                    bad.append(s)
            if bad:
                return {"ok": False, "error": f"{', '.join(bad)} cannot be traded on cross margin"}
        title = str(d.get("title") or f"{product} volume {vol:.0f} USDT on {pairs[0]}")[:120]
        key = f"desk:{product}:{pairs[0]}:{int(vol)}:{end_ts // 86400000}"
        camp = {"threshold_volume_usdt": vol, "reward_value_usdt": reward, "reward_type": "fixed", "product": product, "pairs": pairs,
                "reward_kind": str(d.get("reward_kind") or "token"), "period_end_ts": end_ts}
        if product in ("spot", "margin"):
            camp["maker"] = True                      # post-only clips: a market round trip would pay the taker rate on both legs
        if fee is not None:
            camp["fee_rate"] = fee
        if clip is not None:
            camp["clip_usdt"] = clip
        if every is not None:
            camp["interval_sec"] = every
        if count == "buy":
            camp["count"] = "buy"
        with self.store.lock:                         # check + card + campaign at once: the engine thread never sees the card without
            if any(t.get("key") == key for t in self.store.all_tasks()):      # its campaign (fill_missing_campaigns would fill it)
                return {"ok": False, "error": "this volume task already exists"}
            tid = self.store.add_task({"key": key, "kind": "promo", "title": title, "url": str(d.get("url") or "")[:300], "fit": "good",
                                       "reward": f"~{reward:.2f} USDT", "deadline": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(end_ts / 1000)),
                                       "note": str(d.get("why") or "promo desk")[:300], "why": "promo desk"})
            self.store.update_task(tid, campaign=json.dumps(camp))
        self.store.event("task", f"promo desk created volume task #{tid}: {title[:70]}")
        return {"ok": True, "id": tid, "campaign": camp}

    def on_task_action(self, tid, action):
        """Owner clicked something on a task card."""
        task = next((t for t in self.store.all_tasks() if t["id"] == tid), None)
        if not task:
            return {"ok": False, "error": "no such task"}
        if action == "joined":
            self.store.event("task", f"owner joined '{task['title'][:60]}'")
            a = self.volume.start(task)
            return {"ok": True, "analysis": a}
        if action == "stop":
            prog = task.get("progress") or {}
            prog["state"] = "stopped"
            self.store.update_task(tid, status="joined", progress=json.dumps(prog))
            self.store.event("task", f"owner stopped volume generation for '{task['title'][:60]}'")
            return {"ok": True}
        if action in ("done", "dismissed", "pending"):
            self.store.set_task_status(tid, action)
            self.store.event("task", f"owner marked task #{tid} {action}")
            return {"ok": True}
        return {"ok": False, "error": "bad action"}

    # ------------------------------------------------------------ earn
    def earn_rebalance(self):
        if not self.broker.earn_ok or not self.cfg.get("earn", {}).get("enabled", True) or self.risk.halted:
            return
        if alpha_running():                                   # an Alpha competition run needs its sale proceeds in Spot for the next buy
            return
        e = self.cfg.get("earn", {})
        equity = self.snap.get("equity", 0)
        try:
            self.earn_optimize(equity)
        except Exception as ex:
            log.warning("earn optimizer failed: %s", ex)
        reserve = max(e.get("reserve_usdt", 10), equity * e.get("reserve_pct", 15) / 100.0)
        excess = self.snap.get("spot_usdt_free", 0) - reserve
        if excess >= 5:
            moved = self.broker.earn_deposit(excess)
            if moved:
                apr = self.broker.earn_apr
                self.store.event("earn", f"Parked {moved:.2f} USDT in Simple Earn Flexible" + (f" ({apr*100:.1f}% APR)" if apr else ""))
                self.set_activity("earn", "tradingroom", f"Parked {moved:.2f} idle USDT in Earn. Every cent works.", 90)
                self.next_full_sync = 0
                try:
                    self.snap = self.broker.sync((self.all_prices or self.prices) if self.mode == "live" else self.prices, full=True)   # all prices: campaign coins (bStocks in margin) count
                except Exception:
                    pass

    def earn_optimize(self, equity):
        if self.mode != "live" or not self.cfg.get("earn_optimizer", {}).get("enabled", True):
            return
        other = {}
        for a in self.earn_opt.p["stables"]:
            if a != "USDT":
                v = self.earn_opt.earn_position(a)
                if v >= 1:
                    other[a] = v
        usdt_earn = self.earn_opt.earn_position("USDT")
        action, why = self.earn_opt.decide(equity, self.snap.get("spot_usdt_free", 0), usdt_earn, other)
        if not action:
            return
        src, dst, amt, product = action["from"], action["to"], action["amount"], action["product"]
        self.store.event("earn", f"Earn optimizer: moving {amt:.2f} {src} -> {dst}. {why}")
        self.set_activity("earn", "tradingroom", f"Rotating {amt:.0f} USDT of idle cash into {dst} flexible ({self.earn_opt.last['table'][dst]['apr']:.1f}% APR).", 120)
        try:
            if src == "USDT":
                self.broker.ensure_cash(amt + 0.5)
            else:
                src_product = self.client.earn_flexible_products(src)["rows"][0]["productId"]
                self.client.earn_redeem(src_product, amount=amt)
                time.sleep(3)
            got = self.earn_opt.convert(src, dst, amt)
            time.sleep(2)
            if got >= 1:
                self.client.earn_subscribe(product, math.floor(got * 100) / 100)
            self.earn_opt.last_move = time.time()
            self.store.event("earn", f"Parked {got:.2f} {dst} in flexible Earn")
            self.notify.send(f"Earn: moved {amt:.2f} {src} -> {got:.2f} {dst} for the better rate.")
            self.next_full_sync = 0
        except Exception as ex:
            log.exception("earn move failed: %s", ex)
            self.store.event("error", f"earn move {src}->{dst} failed: {ex}")

    # ------------------------------------------------------------ character
    def set_activity(self, name, room, bubble, hold_sec, mood=None):
        with self.lock:
            self.activity = {"name": name, "room": room, "bubble": bubble, "until": time.time() + hold_sec,
                             "mood": mood or self.activity.get("mood", "calm"), "since": time.time()}

    def idle(self):
        if time.time() < self.activity.get("until", 0):
            return
        if self.risk.halted:
            self.set_activity("halt", "bedroom", "Halted. Waiting for the owner to RESUME.", 600, "worried")
            return
        hour = dt.datetime.now().hour
        night = hour >= 23 or hour < 7
        choice = random.choices(["sleep", "roam", "charts"], [0.85, 0.08, 0.07])[0] if night else \
            random.choices(["sleep", "roam", "coffee", "charts"], [0.2, 0.3, 0.15, 0.35])[0]
        room = {"sleep": "bedroom", "roam": "hall", "coffee": "kitchen", "charts": "tradingroom"}[choice]
        hold = random.randint(1200, 2400) if (choice == "sleep" and night) else random.randint(180, 600)
        mood = "worried" if self.risk.drawdown_pct(self.snap.get("equity_total", self.snap.get("equity", 0))) > 12 else "calm"
        self.set_activity(choice, room, random.choice(IDLE_LINES[choice]), hold, mood)

    # ------------------------------------------------------------ publish
    def publish(self):
        s = self.snap or {}
        equity = s.get("equity_total", s.get("equity", 0.0))           # 26 Oct: with the Alpha account (broker.alpha_counted)
        start_eq = self.store.get("start_equity_" + self.mode) or equity or 0.0
        stats = self.store.stats()
        positions = []
        for p in self.store.open_positions():
            price = self._pos_px(p, p["entry"])
            upnl = ((price - p["entry"]) if p["side"] == "long" else (p["entry"] - price)) * p["qty"]
            positions.append({"id": p["id"], "symbol": p["symbol"], "side": p["side"], "venue": p["venue"], "qty": p["qty"],
                              "entry": p["entry"], "stop": p["stop"], "price": price, "notional": p["qty"] * price,
                              "upnl": upnl, "upnl_pct": upnl / (p["qty"] * p["entry"]) * 100 if p["entry"] else 0,
                              "r": upnl / p["risk_usdt"] if p.get("risk_usdt") else 0, "opened_at": p["opened_at"],
                              "reason": p["reason"], "strategy": p["strategy"], "stop_order_id": p.get("stop_order_id")})
        shadow = []
        for p in self.store.open_shadow():
            price = self._shadow_px(p) or p["entry"]
            upnl = ((price - p["entry"]) if p["side"] == "long" else (p["entry"] - price)) * p["qty"]
            shadow.append({"strategy": p["strategy"], "symbol": p["symbol"], "side": p["side"], "entry": p["entry"], "stop": p["stop"],
                           "price": price, "r": upnl / p["risk_usdt"] if p.get("risk_usdt") else 0, "opened_at": p["opened_at"], "reason": p["reason"]})
        markets = {}
        for sym in [u["symbol"] for u in self.universe][:40]:
            m = {}
            for r in self.runners.values():
                if sym in r.candles and not m:
                    m = dict(r.describe(sym))
                    m["tf"] = r.tf
                    m["spark"] = [round(c["c"], 6) for c in r.candles[sym][-40:]]
            m["price"] = self.prices.get(sym)
            t = self.ticker24.get(sym)
            if t:
                m["change24h"] = float(t.get("priceChangePercent", 0))
                m["quote_volume"] = float(t.get("quoteVolume", 0))
            m["funding"] = self.news.last.get("funding", {}).get(sym)
            m["tags"] = self.tags.get(sym, [])
            markets[sym] = m
        now = now_ms()
        strategies = {}
        for name, r in self.runners.items():
            strategies[name] = {"label": r.label, "mode": r.mode, "timeframe": r.tf, "universe": r.cfg.get("universe"), "symbols": len(r.symbols),
                                "risk_pct": r.risk_pct, "max_positions": r.max_positions, "btc_filter": r.btc_filter,
                                "next_bar_close": None if r.event_driven else (now // r.tf_ms + 1) * r.tf_ms,
                                "last_scan": r.last_scan, "live": self.store.strategy_stats(name), "shadow": self.store.shadow_stats(name),
                                "params": r.params}
        with self.lock:
            act = dict(self.activity)
        next_bar = min((v["next_bar_close"] for v in strategies.values() if v["next_bar_close"]), default=now)
        state = {
            "ts": now, "mode": self.mode, "requested_mode": self.requested_mode, "live_equity_probe": self.live_equity_probe,
            "uptime_sec": int(time.time() - self.boot_ts), "public_url": self.public_url, "activity": act,
            "equity": {"total": equity, "spot_usdt": s.get("spot_usdt_free", 0) + s.get("spot_usdt_locked", 0),
                       "earn_usdt": s.get("earn_usdt", 0), "futures_usdt": s.get("fut_wallet", 0) + s.get("fut_unrealized", 0),
                       "margin_usdt": s.get("margin_value", 0),
                       "holdings_value": s.get("holdings_value", 0), "holdings": s.get("holdings", {}), "earn_apr": self.broker.earn_apr,
                       "alpha_usd": s.get("alpha_usd", 0.0), "alpha_inflight": s.get("alpha_inflight", 0.0),
                       "alpha_as_of": s.get("alpha_ts"), "alpha_stale": s.get("alpha_stale"), "alpha_age_h": s.get("alpha_age_h"),
                       "alpha_unknown": s.get("alpha_unknown"), "alpha_held_back": s.get("alpha_held_back", 0.0),
                       "tradable": s.get("equity", 0.0)},
            "pnl": {"today": self.risk.daily_pnl(equity), "all_time": equity - start_eq, "all_time_pct": (equity / start_eq - 1) * 100 if start_eq else 0,
                    "start_equity": start_eq, "hwm": self.risk.hwm, "drawdown_pct": self.risk.drawdown_pct(equity),
                    "realized": stats["realized_pnl"], "fees": stats["fees"], "trades": stats["trades"], "wins": stats["wins"]},
            "risk": {"halted": self.risk.halted, "halt_reason": self.risk.halt_reason, "halt_until": self.risk.halt_until,
                     "paused": self.paused, "daily_loss_cap_pct": self.rp["daily_loss_cap_pct"], "max_dd_halt_pct": self.rp["max_drawdown_halt_pct"],
                     "risk_per_trade_pct": self.rp["risk_per_trade_pct"], "max_open": self.rp["max_open_positions"],
                     "max_total_risk_pct": self.rp["max_total_risk_pct"], "futures_ok": self.broker.futures_ok, "earn_ok": self.broker.earn_ok},
            "positions": positions, "shadow_positions": shadow,
            "trades": [{k: t.get(k) for k in ("id", "symbol", "side", "qty", "entry", "exit", "pnl", "fees", "opened_at", "exit_at", "why_closed", "reason", "strategy")} for t in self.store.recent_trades(20)],
            "shadow_trades": self.store.recent_shadow(15),
            "log": self.store.recent_events(60),
            "news": {"score": self.news.last.get("score", 0), "label": self.news.last.get("label", "neutral"), "fng": self.news.last.get("fng"),
                     "summary": self.news.last.get("summary", ""), "headlines": self.news.last.get("headlines", [])[:16],
                     "ts": self.news.last.get("ts", 0), "shock": self.news.last.get("shock", False), "coins": self.news.last.get("coins", {}),
                     "llm": bool(self.news.last.get("llm")), "llm_reason": (self.news.last.get("llm") or {}).get("reason", "")},
            "markets": markets,
            "universe": [{"symbol": u["symbol"], "tier": u["tier"], "tags": u.get("tags", []), "quote_volume": u.get("quote_volume", 0)} for u in self.universe],
            "btc_bias": self.btc_bias, "promos": self.promos[:15], "strategies": strategies,
            "tasks": self._tasks_view(now),
            "points": self.points.view(),
            "square": self._social_view(),                    # written by the separate social worker (social/worker.py)
            "started": self.store.get("start_ts_live"),
            "earn_opt": self.earn_opt.last,
            "button": dict(self.store.button_stats(), status=self.button.status, error=self.button.last_error),
            "strategy": {"name": ", ".join(r.label for r in self.runners.values()), "timeframe": "multi", "symbols": self.symbols, "next_bar_close": next_bar},
            "errors": self.errors,
        }
        with self.lock:
            self.state = state
        tmp = os.path.join(DATA_DIR, "state.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(tmp, os.path.join(DATA_DIR, "state.json"))

    def _tasks_view(self, now):
        out = []
        for t in self.store.all_tasks():
            if t["status"] in ("expired", "dismissed"):
                continue
            if t["status"] in ("pending", "joined", "running") or (now - (t.get("updated_at") or 0)) < 3 * 86400000:
                if t.get("campaign") and not (t.get("progress") or {}).get("analysis"):
                    bnb = self.snap.get("holdings", {}).get("BNB", 0) * self.prices.get("BNBUSDT", 0) >= 1.0
                    t["preview"] = analyse_campaign(t["campaign"], self.volume.p, bnb_discount=bnb)
                out.append(t)
        return out[:30]

    def get_state(self):
        with self.lock:
            return self.state

    _social_cache = (0, None)

    def _social_view(self):
        """Read-only view of the social worker's state file (the worker is a separate process; it never touches the engine)."""
        fp = os.path.join(DATA_DIR, "social", "state.json")
        try:
            mt = os.path.getmtime(fp)
            if mt != self._social_cache[0]:
                with open(fp, encoding="utf-8") as f:
                    self._social_cache = (mt, json.load(f))
            return self._social_cache[1]
        except Exception:
            return {"enabled": False, "posts_today": 0, "recent": [], "schedule": [], "last_error": "social worker not running"}

    def equity_curve(self, hours=24 * 30):
        return self.store.equity_curve(since_ms=now_ms() - hours * 3600 * 1000)
