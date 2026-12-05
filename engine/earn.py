"""Earn optimizer: keep idle cash in the best *stablecoin* flexible product, only when the extra yield
clearly beats the Convert spread. Trading cash stays in USDT so entries never wait on a conversion.

Effective APR = base real-time APR + bonus tier APR that applies to our amount.
Move rule: best stable beats the current one by >= min_gain_pct, expected extra yield over hold_days
is >= cost_multiple x the round-trip Convert cost, the same product won the last `stable_checks`
checks, and no move happened in the last cooldown_days.
"""
import time, math, logging
from .binance_client import BinanceError

log = logging.getLogger("fable.earn")

DEFAULTS = {
    "stables": ["USDT", "USDC", "USD1"],
    "min_gain_pct": 2.5,        # percentage points of APR
    "hold_days": 60,
    "cost_multiple": 3.0,
    "stable_checks": 3,         # consecutive hourly checks the same product must win
    "cooldown_days": 30,
    "trading_reserve_pct": 45,  # % of equity that must stay as USDT (spot + USDT earn)
    "convert_spread_pct": 0.12, # observed one-way USDT<->USDC/USD1 cost
}


def params(cfg=None):
    p = dict(DEFAULTS)
    if cfg:
        p.update({k: v for k, v in cfg.items() if k in DEFAULTS})
    return p


def effective_apr(product, amount):
    base = float(product.get("latestAnnualPercentageRate", 0) or 0)
    bonus = 0.0
    for band, rate in (product.get("tierAnnualPercentageRate") or {}).items():
        try:
            lo, hi = band.replace(product.get("asset", ""), "").split("-")
            lo, hi = float(lo), float(hi)
        except Exception:
            continue
        if amount <= hi:            # whole amount sits inside the bonus band
            bonus = max(bonus, float(rate))
        elif lo <= 0 < hi:          # partial: pro-rate the bonus on the covered slice
            bonus = max(bonus, float(rate) * hi / amount)
    return base + bonus, base, bonus


class EarnOptimizer:
    def __init__(self, client, cfg):
        self.client = client
        self.p = params(cfg)
        self.wins = []          # recent winners
        self.last_move = 0
        self.last = {"checked": 0, "table": {}, "best": None, "current": "USDT", "decision": "not checked yet"}

    def snapshot(self, equity, usdt_earn):
        """Rank stable products for our amount. Returns the table (asset -> dict)."""
        table = {}
        amount = max(1.0, usdt_earn)
        for asset in self.p["stables"]:
            try:
                rows = self.client.earn_flexible_products(asset).get("rows", [])
            except BinanceError as e:
                log.debug("earn products %s: %s", asset, e)
                continue
            for pr in rows[:1]:
                if not pr.get("canPurchase"):
                    continue
                eff, base, bonus = effective_apr(pr, amount)
                table[asset] = {"product": pr["productId"], "apr": round(eff * 100, 2), "base": round(base * 100, 2), "bonus": round(bonus * 100, 2)}
        self.last["table"] = table
        self.last["checked"] = time.time()
        return table

    def decide(self, equity, spot_usdt, usdt_earn, other_earn):
        """other_earn: {asset: amount} in non-USDT stables. Returns (action or None, explanation)."""
        table = self.snapshot(equity, usdt_earn + sum(other_earn.values()))
        if "USDT" not in table:
            return None, "USDT product unavailable"
        current = max(other_earn, key=other_earn.get) if other_earn else "USDT"
        best = max(table, key=lambda a: table[a]["apr"])
        self.wins = (self.wins + [best])[-self.p["stable_checks"]:]
        self.last.update({"best": best, "current": current})
        reserve = equity * self.p["trading_reserve_pct"] / 100.0
        movable = max(0.0, (spot_usdt + usdt_earn) - reserve) if current == "USDT" else sum(other_earn.values())
        gain_pts = table[best]["apr"] - table[current]["apr"]
        cost = movable * self.p["convert_spread_pct"] / 100.0 * 2
        extra = movable * gain_pts / 100.0 * self.p["hold_days"] / 365.0
        expl = (f"best {best} {table[best]['apr']:.2f}% vs {current} {table[current]['apr']:.2f}% on ~{movable:.0f} USDT movable: "
                f"+{extra:.2f} USDT over {self.p['hold_days']}d vs {cost:.2f} USDT convert cost")
        if best == current:
            self.last["decision"] = f"staying in {current} ({table[current]['apr']:.2f}% effective)"
            return None, self.last["decision"]
        if best != "USDT" and gain_pts < self.p["min_gain_pct"]:
            self.last["decision"] = "no move: gain under threshold. " + expl
            return None, self.last["decision"]
        if movable < 10 or extra < self.p["cost_multiple"] * cost:
            self.last["decision"] = "no move: not worth the spread. " + expl
            return None, self.last["decision"]
        if len(self.wins) < self.p["stable_checks"] or len(set(self.wins)) != 1:
            self.last["decision"] = f"waiting for {best} to stay best for {self.p['stable_checks']} checks. " + expl
            return None, self.last["decision"]
        if time.time() - self.last_move < self.p["cooldown_days"] * 86400 and best != "USDT":
            self.last["decision"] = "no move: cooldown. " + expl
            return None, self.last["decision"]
        self.last["decision"] = "MOVE: " + expl
        return {"from": current, "to": best, "amount": math.floor(movable * 100) / 100, "product": table[best]["product"]}, self.last["decision"]

    # ---- execution helpers (live only) ----
    def convert(self, from_asset, to_asset, amount):
        q = self.client.spot_post("/sapi/v1/convert/getQuote", {"fromAsset": from_asset, "toAsset": to_asset, "fromAmount": amount, "walletType": "SPOT"})
        r = self.client.spot_post("/sapi/v1/convert/acceptQuote", {"quoteId": q["quoteId"]})
        log.info("convert %s %s -> %s: %s", amount, from_asset, to_asset, r.get("orderStatus"))
        return float(q.get("toAmount", 0))

    def earn_position(self, asset):
        try:
            return sum(float(r.get("totalAmount", 0)) for r in self.client.earn_flexible_position(asset).get("rows", []))
        except BinanceError:
            return 0.0
