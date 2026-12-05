"""Self-check for engine/strategy_tsmom.py (daily 30-day momentum pilot).   python tools/test_tsmom.py"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from engine import strategy_tsmom as T                                    # noqa: E402

p = T.params()
closes = [100.0] * 250 + [101.0] * 30 + [99.0] * 20                      # 30d return: 0 ... turns + at 250, - at 280
cs = [{"t": i * 86_400_000, "o": c, "h": c + 1, "l": c - 1, "c": c, "v": 1.0} for i, c in enumerate(closes)]
ind = T.compute(cs, p)
sig = {i: T.signal_at(cs, ind, i, p) for i in range(len(cs))}
fired = {i: s["side"] for i, s in sig.items() if s}
assert fired == {250: "long", 280: "short"}, fired
a = ind["atr"][250]
assert abs(sig[250]["stop"] - (101 - 2 * a)) < 1e-9 and abs(sig[280]["stop"] - (99 + 2 * ind["atr"][280])) < 1e-9
assert T.signal_at(cs, ind, 200, p) is None                               # under min_history: never trades
assert T.trail_stop(cs, ind, 260, p, "long", 97.0, 110.0) == 110.0 - 2 * ind["atr"][260]
assert T.trail_stop(cs, ind, 260, p, "long", 109.0, 110.0) == 109.0      # a trail never loosens
assert T.trail_stop(cs, ind, 290, p, "short", 103.0, 90.0) == 90.0 + 2 * ind["atr"][290]
assert T.exit_signal(cs, ind, 260, p, "long", bars_held=119) is None and T.exit_signal(cs, ind, 260, p, "long", bars_held=120)
print("tsmom OK")
