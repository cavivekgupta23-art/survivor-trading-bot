"""Risk rules. Every order passes through here. Strategies cannot bypass it."""
import math, logging, datetime as dt
from .util import floor_to_step, decimals_of

log = logging.getLogger("fable.risk")

DEFAULTS = {
    "risk_per_trade_pct": 2.0,      # % of equity lost if the initial stop is hit
    "risk_stretch": 1.6,            # allow up to 1.6x risk to satisfy exchange minimum lot sizes
    "max_open_positions": 3,
    "max_total_risk_pct": 6.0,      # sum of open-position stop risks
    "max_position_pct": 60.0,       # max notional of one position, % of equity
    "max_gross_exposure_pct": 150.0,
    "daily_loss_cap_pct": 6.0,      # no new entries for the rest of the UTC day
    "max_drawdown_halt_pct": 50.0,  # flatten and halt when equity falls this far below the day's opening balance (owner, 24 Sep)
    "futures_leverage": 3,
    "futures_longs": False,         # owner 30 Sep 2026: longs on USDT-M perps too (live broker only; spot when no perp or stop too far)
    "min_trade_usdt": 6.0,
    "halt_hours_after_news_shock": 24,
    "max_short_positions": 0,       # owner 27 Oct 2026: cap on open live shorts across all strategies (0 = no cap); engine.gate
}


def params(cfg=None):
    p = dict(DEFAULTS)
    if cfg:
        p.update({k: v for k, v in cfg.items() if k in DEFAULTS})
    return p


def ceil_to_step(value, step):
    prec = decimals_of(step)
    v = math.ceil(value / step - 1e-9) * step
    return round(v, prec) if prec else float(int(v))


def size_position(equity, price, stop, side, filters, p, free_cash=None, leverage=1):
    """Return dict(qty, notional, risk_usdt, risk_pct, margin) or dict(error=...).

    filters: {"step", "min_notional", "tick", "min_qty"}
    free_cash: USDT available for this trade (after redemptions). None = unchecked.
    """
    dist = abs(price - stop)
    if dist <= 0 or price <= 0:
        return {"error": "bad stop"}
    risk_usdt = equity * p["risk_per_trade_pct"] / 100.0
    qty = risk_usdt / dist
    cap_notional = equity * p["max_position_pct"] / 100.0
    if qty * price > cap_notional:
        qty = cap_notional / price
    step = filters.get("step", 0.0)
    qty = floor_to_step(qty, step) if step else qty
    min_notional = max(filters.get("min_notional", 0.0) * 1.02, p["min_trade_usdt"])
    min_qty = filters.get("min_qty", 0.0)
    if qty < min_qty or qty * price < min_notional:
        # bump to the smallest tradable size if the stretched risk budget allows it
        need = max(min_qty, min_notional / price)
        qty2 = ceil_to_step(need, step) if step else need
        risk_at = qty2 * dist
        if risk_at <= risk_usdt * p["risk_stretch"]:
            qty = qty2
        else:
            return {"error": f"min lot too big: risk would be {risk_at/equity*100:.1f}% (limit {p['risk_per_trade_pct']*p['risk_stretch']:.1f}%)"}
    notional = qty * price
    if step and step * price > 0.3 * notional:
        return {"error": f"lot step too coarse for this size ({step*price:.2f} USDT per step vs {notional:.2f} USDT position)"}
    margin = notional / leverage if leverage > 1 else notional     # futures (either side) tie up margin, spot the full notional
    if free_cash is not None and margin * 1.03 > free_cash:
        return {"error": f"not enough free USDT ({free_cash:.2f} < {margin*1.03:.2f})"}
    return {"qty": qty, "notional": notional, "risk_usdt": qty * dist,
            "risk_pct": qty * dist / equity * 100.0, "margin": margin}


class RiskState:
    """Tracks daily loss, drawdown, halts. Persisted by the engine via to_dict/from_dict."""

    def __init__(self, p):
        self.p = p
        self.hwm = 0.0
        self.day = None
        self.day_start_equity = 0.0
        self.halted = False
        self.halt_reason = ""
        self.halt_until = 0
        self.paused_reason = ""

    def to_dict(self):
        return {"hwm": self.hwm, "day": self.day, "day_start_equity": self.day_start_equity,
                "halted": self.halted, "halt_reason": self.halt_reason, "halt_until": self.halt_until}

    def from_dict(self, d):
        for k in ("hwm", "day", "day_start_equity", "halted", "halt_reason", "halt_until"):
            if k in d:
                setattr(self, k, d[k])

    def update_equity(self, equity, now=None):
        now = now or dt.datetime.now(dt.timezone.utc)
        today = now.strftime("%Y-%m-%d")
        # one bad reading must never move the high-water mark or trigger a halt: judge on the median of the last 5 ticks
        hist = getattr(self, "_eq_hist", None) or []
        hist = (hist + [equity])[-5:]
        self._eq_hist = hist
        ref = sorted(hist)[len(hist) // 2]
        if self.day != today:
            self.day = today
            self.day_start_equity = ref
        if ref > self.hwm:
            self.hwm = ref if self.hwm <= 0 else min(ref, self.hwm * 1.03)    # at most +3% per tick; a real rise catches up in a few ticks
        equity = ref
        events = []
        # measured from the day's opening balance, not the all-time peak (owner rule, 24 Sep)
        if self.day_start_equity > 0 and equity < self.day_start_equity * (1 - self.p["max_drawdown_halt_pct"] / 100.0) and not self.halted:
            self.halted = True
            self.halt_reason = f"equity {equity:.2f} is {self.p['max_drawdown_halt_pct']}% below the day's opening balance {self.day_start_equity:.2f}"
            events.append(("halt", self.halt_reason))
        return events

    def daily_pnl(self, equity):
        return equity - self.day_start_equity if self.day_start_equity else 0.0

    def daily_loss_hit(self, equity):
        if not self.day_start_equity:
            return False
        return equity <= self.day_start_equity * (1 - self.p["daily_loss_cap_pct"] / 100.0)

    def drawdown_pct(self, equity):
        """how far below the day's opening balance we are: the same basis as the halt rule"""
        return max(0.0, (1 - equity / self.day_start_equity) * 100.0) if self.day_start_equity else 0.0

    def can_open(self, equity, open_positions, now_ts, day_equity=None):
        """Return (ok, reason). day_equity (26 Oct): the equity on the day-open balance's basis (with the Alpha account) for the
        daily loss cap; equity (the tradable wallets) for the open-risk and exposure caps. None = equity for both."""
        if self.halted:
            return False, "halted: " + self.halt_reason
        if self.halt_until and now_ts < self.halt_until:
            return False, "cooling off after news shock"
        if self.daily_loss_hit(equity if day_equity is None else day_equity):
            return False, f"daily loss cap {self.p['daily_loss_cap_pct']}% hit"
        if len(open_positions) >= self.p["max_open_positions"]:
            return False, "max open positions"
        # capital at risk = distance from ENTRY to the stop; a trailed stop at or beyond breakeven risks nothing
        # (measuring from the current price would count open profit as risk and block new entries in a strong trend)
        total_risk = sum(max(0.0, (pos["entry"] - pos["stop"]) if pos["side"] == "long" else (pos["stop"] - pos["entry"])) * pos["qty"] for pos in open_positions)
        if equity and total_risk / equity * 100.0 >= self.p["max_total_risk_pct"]:
            return False, "total open risk at cap"
        gross = sum(pos["qty"] * pos.get("price_now", pos["entry"]) for pos in open_positions)
        if equity and gross / equity * 100.0 >= self.p["max_gross_exposure_pct"]:
            return False, "gross exposure at cap"
        return True, "ok"
