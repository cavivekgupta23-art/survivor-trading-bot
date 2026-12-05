"""Offline check of the catalyst runner variant (owner 12 Oct 2026: trailing stop instead of a fixed target, shadow only).
    python tools/test_catalyst_runner.py"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from engine import strategy_catalyst as C   # noqa: E402

fails = 0


def check(name, ok, info=""):
    global fails
    fails += 0 if ok else 1
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"  ({info})"))


base = C.params({})
run = C.params({"max_hours": 48, "runner_trail_pct": 10.0, "runner_after_pct": 6.0})
sp = {"side": "long", "entry": 100.0, "stop": 97.0, "extreme": 100.0}

check("fixed-target catalyst: no trailing at all", C.shadow_trail(base, sp, 120.0) is None)
check("runner below +6%: stop unchanged, high tracked", C.shadow_trail(run, sp, 105.0) == (97.0, 105.0))
s, e = C.shadow_trail(run, sp, 106.0)
check("runner at +6%: break-even (+0.2%) wins over a trail under entry", abs(s - 100.2) < 1e-9 and e == 106.0, (s, e))
s, e = C.shadow_trail(run, {**sp, "stop": 100.2, "extreme": 106.0}, 150.0)
check("runner at +50%: stop trails 10% under the high", abs(s - 135.0) < 1e-9 and e == 150.0, (s, e))
s, e = C.shadow_trail(run, {**sp, "stop": 135.0, "extreme": 150.0}, 140.0)
check("pullback: the stop never moves down, the high stays", s == 135.0 and e == 150.0, (s, e))
check("shorts are never trailed by this rule", C.shadow_trail(run, {**sp, "side": "short"}, 90.0) is None)
check("runner params: 48 h, original defaults untouched", run["max_hours"] == 48 and base["max_hours"] == 12 and base["runner_trail_pct"] == 0)

cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))["strategies"]
cr = cfg.get("catalyst_runner") or {}
check("config: catalyst_runner is never live (shadow, or off since the owner dropped it 27 Oct) and long-only",
      cr.get("mode") in ("shadow", "off") and cr.get("allow_short") is False, cr)
check("config: catalyst itself unchanged (shadow, fixed target)", cfg["catalyst"].get("mode") == "shadow" and "params" not in cfg["catalyst"])

# ---- catalyst_live pilot (owner 13 Oct): planned exits on live positions + their journal columns
import tempfile, time                                         # noqa: E402
from engine.engine import Engine                              # noqa: E402
from engine.store import Store                                # noqa: E402
now = int(time.time() * 1000)
long_pos = {"side": "long", "target": 106.0, "expires_at": now + 3600_000}
check("planned exit: below target and not expired -> none", Engine._planned_exit(long_pos, 105.0) is None)
check("planned exit: at the target -> 'target'", Engine._planned_exit(long_pos, 106.0) == "target")
check("planned exit: expired -> 'time exit'", Engine._planned_exit({**long_pos, "expires_at": now - 1}, 100.0) == "time exit")
check("planned exit: positions without target/expiry (every other strategy) never exit here",
      Engine._planned_exit({"side": "long", "target": None, "expires_at": None}, 1e9) is None
      and Engine._planned_exit({"side": "long"}, 1e9) is None)
tmp = tempfile.mkdtemp()
st = Store(os.path.join(tmp, "j.db"))
pid = st.add_position({"symbol": "XUSDT", "side": "long", "venue": "spot", "qty": 1, "entry": 100, "stop": 97, "initial_stop": 97,
                       "extreme": 100, "opened_at": now, "strategy": "catalyst_live", "reason": "t", "risk_usdt": 3, "notional": 100,
                       "target": 106.0, "expires_at": now + 5})
p = [x for x in st.open_positions() if x["id"] == pid][0]
check("journal stores target + expires_at", p["target"] == 106.0 and p["expires_at"] == now + 5, p)
st2 = Store(os.path.join(tmp, "j.db"))                         # reopening runs the migration again without error
check("migration is repeatable", [x["target"] for x in st2.open_positions()] == [106.0])
cl = cfg.get("catalyst_live") or {}
check("config: catalyst_live off (owner 27 Oct) or live, long only, 1 position, pilot loss limit 15", cl.get("mode") in ("live", "off") and cl.get("allow_short") is False
      and cl.get("max_positions") == 1 and cl.get("max_loss_usdt") == 15 and cl.get("risk_pct") == 0.75, cl)
check("config: catalyst_live trades spot only (never the 3x perp that futures_longs would pick)", cl.get("spot_only") is True, cl)
src = open(os.path.join(ROOT, "engine", "engine.py"), encoding="utf-8").read()
check("engine: spot_only keeps a long off the perp route", 'not r.cfg.get("spot_only")' in src)
check("catalyst_runner must never be live: live positions get no trailing stop", cfg["catalyst_runner"].get("mode") in ("shadow", "off"))

print("all passed" if not fails else f"{fails} failed")
sys.exit(1 if fails else 0)
