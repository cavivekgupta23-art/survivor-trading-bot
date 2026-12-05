"""Synthetic-bar tests for tools/swing_lab.py (prereg docs/research/2026-10-17_swing_prereg.md, §11 'Checks' items 1-2).

Every setup S01-S10 gets a hand-built bar series with a hand-computed trade (entry, exit, fill prices, R), and the cases of
§11 item 1 are covered: a gap through the stop, a stop and a target in the same bar, a stop-entry bar that also hits the
stop, the S03 partial sale, the S01 ratchet, funding at the 00:00 boundary, a delisted coin's forced close. Plus indicator
seeds (§2.2), the regime state machines (§7.2), metrics (§8.2), the control kernel (§8.3), and the causality harness
(§11 item 2) on synthetic random walks with 20 cut dates. No real data is read.

    python test_swing_lab.py                 all tests (the causality test takes a few minutes)
    python test_swing_lab.py quick           everything except the causality harness
    SWING_PIPELINE_TEST=1 python test_swing_lab.py pipeline   synthetic end-to-end fetch-free regimes/run/report in a temp dir
"""
import os, re, sys, math, json, time, hashlib, tempfile, traceback
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import swing_lab as sl

D0 = sl.dnum("2021-01-04")                                    # a Monday
S = 0.001                                                      # LOW-class slippage used in the hand examples
F = 0.0005                                                     # taker fee


def close(a, b, tol=1e-9):
    return abs(a - b) <= tol * max(1.0, abs(b))


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def eq(a, b, what, tol=1e-9):
    check(close(a, b, tol), f"{what}: got {a!r}, want {b!r}")


def zero_fund(day):
    ts = (np.asarray(day, np.int64)[:, None] * 86400 + np.array([0, 28800, 57600])[None, :]).ravel()
    return pd.DataFrame(dict(ts=ts, rate=0.0))


def mk(rows, start=D0, V=None, Q=None, fund="zero", name="ICX", slip=S):
    a = np.array(rows, float)
    O, H, L, C = a[:, 0], a[:, 1], a[:, 2], a[:, 3]
    n = len(C)
    V = np.full(n, 1000.0) if V is None else np.asarray(V, float)
    Q = np.full(n, 3e6) if Q is None else np.asarray(Q, float)
    day = np.arange(start, start + n)
    if isinstance(fund, str) and fund == "zero":
        fund = zero_fund(day)
    return sl.Coin(name, day, O, H, L, C, V, Q, cls="LOW", slip=slip, fund=fund)


def flat(n, c=100.0, h=1.0):
    return [(c, c + h, c - h, c)] * n


def one(cn, setup, param, stop, mode, s, L=None, btc=None, cost=None, expect_signal=True):
    g = sl.make_sig(cn, setup, param, btc=btc or cn, L=L)
    if expect_signal:
        check(bool(g.long[s] or g.short[s]), f"{setup} {param}: no signal at bar {s}")
    skipped = []
    tr = sl.simulate(cn, g, stop, mode, (int(cn.day[s]), int(cn.day[s])), cost=cost, skipped=skipped)
    return tr, g, skipped


def R_long(E, X, D, fund=0.0, f=F):
    return (X - E - f * (E + X) - fund) / D


def R_short(E, X, D, fund=0.0, f=F):
    return (E - X - f * (E + X) + fund) / D


# ================================================================ indicators (§2.2)
def test_indicators():
    H = np.array([10, 11, 12, 11, 13, 14, 13, 15, 16, 15, 17, 18, 17, 19, 20, 19, 21.0])
    L = H - 2
    C = H - 1
    atr, tr = sl.wilder_atr(H, L, C, n=3)
    # TR_1 = max(2, |11-9|, |9-9|) = 2; TR_2 = max(2, |12-10|, |10-10|) = 2; TR_3 = max(2, |11-11|, |9-11|) = 2 -> ATR_3 = 2
    check(np.isnan(tr[0]) and np.isnan(atr[2]), "TR_0 and ATR before bar n are undefined")
    eq(atr[3], 2.0, "first ATR = mean of TR_1..TR_3")
    tr4 = max(H[4] - L[4], abs(H[4] - C[3]), abs(L[4] - C[3]))
    eq(atr[4], (2 * 2.0 + tr4) / 3, "Wilder recursion")
    e = sl.ema(np.array([np.nan, 1, 2, 3, 4, 5.0]), 3)
    check(np.isnan(e[2]), "EMA undefined before the n-th defined value")
    eq(e[3], 2.0, "EMA seed = SMA of the first 3 defined values")
    eq(e[4], 0.5 * 4 + 0.5 * 2.0, "EMA alpha 2/(n+1)")
    s = sl.sma(np.arange(10.0), 4)
    check(np.isnan(s[2]) and close(s[3], 1.5) and close(s[9], 7.5), "SMA window")
    # DMI on a steady uptrend: +DM = 1, -DM = 0 -> +DI = 100 x 14/sum(TR), DX = 100, ADX = 100 from bar 27
    n = 60
    Hh = 100 + np.arange(n) * 1.0 + 0.5
    Ll = Hh - 1.0
    Cc = Hh - 0.5
    p, m, a = sl.wilder_dmi(Hh, Ll, Cc)
    check(np.isnan(a[26]) and close(a[27], 100.0) and close(m[30], 0.0), "first ADX at bar 2n-1 = 27, DX = 100")
    # +DI_14 = 100 x sum(+DM_1..14) / sum(TR_1..14): +DM = 1, TR = max(1, |H - C_prev| = 1.5, |L - C_prev| = 0.5) = 1.5
    eq(p[14], 100.0 * 14 / (14 * 1.5), "+DI seed")


def test_burn_in_and_coin_cuts():
    rows = flat(120)
    rows += [(100, 100, 100, 100)] * 5                         # delisted filler: V 0, H = L
    V = np.r_[np.full(120, 1000.0), np.zeros(5)]
    cn = mk(rows, V=V)
    check(cn.n == 120 and cn.last == 119, "series ends at the last live bar")
    a = cn.get("atr_u")
    check(np.isnan(a[98]) and np.isfinite(a[99]), "Wilder indicators usable from the 100th bar")
    luna = sl.Coin("LUNA", np.arange(sl.dnum("2022-05-01"), sl.dnum("2022-06-10")), np.full(40, 1.0), np.full(40, 3.0),
                   np.full(40, 0.5), np.full(40, 2.0), np.full(40, 5.0), np.full(40, 5.0), cls="LARGE")
    check(sl.dstr(luna.day[-1]) == "2022-05-13", "old LUNA ends by 2022-05-13 (never spliced with Terra 2.0)")


# ================================================================ S01: ratchet (and gap through the stop)
def s01_rows(gap=False):
    rows = flat(370)
    rows += [(100, 104.5, 99.8, 104),                          # 370 s: close breaks the 10-bar closing high
             (104.5, 112.5, 104.2, 112),                       # 371 e
             (112, 112.2, 106.5, 107),                         # 372
             (107, 111.3, 106.8, 111)]                         # 373
    rows += [(111, 111.3, 110.5, 111)] * 8                     # 374..381
    rows += [(109.0, 109.3, 108.5, 109)] if gap else [(111, 111.3, 109.4, 110)]   # 382
    rows += flat(17, 110)
    return rows


def test_s01_ratchet():
    cn = mk(s01_rows())
    tr, g, _ = one(cn, "S01", "ens", "N", "LONG", 370, L=10)
    check(len(tr) == 1, f"one S01 trade, got {len(tr)}")
    t = tr[0]
    E = 104.5 * (1 + S)
    # M_s = (max + min of C_361..370)/2 = (104 + 100)/2 = 102 = S0 = S_eff0. Trail: M_371 = 106, M_379 = 108, M_380 = 109.5,
    # M_381 = (111 + 107)/2 = 109 < 109.5 -> the ratchet keeps 109.5; bar 382's low 109.4 touches 109.5 (not 109).
    eq(t["E"], E, "S01 entry at O_{s+1} x (1 + s)")
    eq(t["S0"], 102.0, "S01 natural stop = channel midpoint M_s")
    eq(t["S_eff0"], 102.0, "S_eff0")
    check(t["x"] == 382 and t["exit_type"] == "trail", f"S01 exits on bar 382 by the raised stop: {t['x']} {t['exit_type']}")
    eq(t["X"], 109.5 * (1 - 2 * S), "stop fill at the ratcheted level 109.5 x (1 - 2s)")
    eq(t["R"], R_long(E, 109.5 * (1 - 2 * S), E - 102.0), "S01 net R")
    check(close(t["fund_R"], 0.0), "zero funding table")
    # variant A: S0 = E - 2.5 ATR_s is below M_s, so S_eff0 = max(S0, M_s) = 102 (the trail level in force counts)
    atr_s = (13 * 2.0 + 4.7) / 14
    trA, _, _ = one(cn, "S01", "ens", "A", "LONG", 370, L=10)
    eq(trA[0]["S0"], E - 2.5 * atr_s, "variant A stop from ATR_s")
    eq(trA[0]["S_eff0"], 102.0, "S01 S_eff0 includes the trail level in force for bar e")
    eq(trA[0]["X"], 109.5 * (1 - 2 * S), "same trail exit in variant A")


def test_gap_through_stop():
    cn = mk(s01_rows(gap=True))
    tr, _, _ = one(cn, "S01", "ens", "N", "LONG", 370, L=10)
    t = tr[0]
    E = 104.5 * (1 + S)
    check(t["x"] == 382 and t["exit_type"] == "trail", "gap bar 382 exits at the open")
    eq(t["X"], 109.0 * (1 - 2 * S), "gap through the stop fills at the open x (1 - 2s)")
    eq(t["t_exit"], int(cn.day[382]) * 86400, "a fill at the open is stamped 00:00:00")
    eq(t["R"], R_long(E, 109.0 * (1 - 2 * S), E - 102.0), "gap R")


# ================================================================ S02
def test_s02_signal_exit():
    n = 420
    C = 100 * 1.001 ** np.arange(n)
    s = 400
    C[s:] = C[s:] * 1.03                                        # a 3% jump at s, then the same 0.1%/day drift
    crash = 406
    C[crash:] = C[crash:] * 0.93
    O = np.r_[C[0], C[:-1]]
    H = np.maximum(O, C) * 1.005
    L = np.minimum(O, C) * np.where(np.arange(n) <= s, 0.95, 0.995)   # a wide base (natural stop), tight bars afterwards
    Q = np.full(n, 1e6)
    Q[s] = 2e6
    rows = list(zip(O, H, L, C))
    cn = mk(rows, Q=Q)
    tr, g, _ = one(cn, "S02", "52w", "N", "LONG", s)
    t = tr[0]
    # hand checks of the rule: pivot = max(H_{s-365..s-1}) = H_{s-1}; C_s within (X, 1.05 X]; Q_s >= 1.5 x mean(Q_{s-50..s-1})
    X = H[s - 365:s].max()
    check(X < C[s] <= 1.05 * X and Q[s] >= 1.5 * Q[s - 50:s].mean(), "S02 trigger by hand")
    sma50 = lambda u: C[u - 49:u + 1].mean()
    first = next(u for u in range(s + 1, n) if C[u] < sma50(u))
    check(first == crash, f"first close below SMA50 after entry is the crash bar ({first})")
    check(L[s + 1:crash + 2].min() > L[s - 9:s + 1].min(), "the natural stop is never touched")
    E = O[s + 1] * (1 + S)
    S0 = L[s - 9:s + 1].min()
    check(t["x"] == crash + 1 and t["exit_type"] == "signal", f"S02 exits at O_(u+1) after C_u < SMA50_u: {t['x']} {t['exit_type']}")
    eq(t["E"], E, "S02 E")
    eq(t["S0"], S0, "S02 natural stop = 10-bar base low")
    eq(t["X"], O[crash + 1] * (1 - S), "market exit fill")
    eq(t["R"], R_long(E, O[crash + 1] * (1 - S), E - S0), "S02 R")


# ================================================================ S03: the partial sale
def s03_rows():
    rows = flat(165)
    prev = 100.0
    for t in range(165, 190):                                   # run-up to 140 at m = 189
        c = 100 + 40 * (t - 164) / 25
        rows.append((prev, c + 1, prev - 1, c))
        prev = c
    for i in range(10):                                         # base 190..199: closes 140.2 .. 142.0, higher lows
        c = 140.2 + 0.2 * i
        rows.append((prev, c + 0.5, c - 0.5, c))
        prev = c
    rows += [(142.6, 144.5, 142.5, 144.0),                      # 200 s: close above the base high 142.5
             (144.5, 146.0, 144.0, 145.5),                      # 201 e
             (145.5, 147.0, 145.0, 146.5),                      # 202
             (146.5, 148.0, 146.0, 147.5),                      # 203 = e+2: C > SMA10 and C > E -> sell half at O_204
             (147.0, 148.0, 146.5, 147.8),                      # 204
             (147.8, 149.5, 147.5, 149.0),
             (149.0, 150.5, 148.5, 150.0),
             (150.0, 151.5, 149.5, 151.0),
             (151.0, 151.2, 146.3, 146.5),                      # 208: C < SMA10 -> the rest exits at O_209
             (146.0, 146.5, 145.0, 145.5)]
    rows += flat(20, 145.5)
    return rows


def test_s03_partial():
    cn = mk(s03_rows())
    tr, g, _ = one(cn, "S03", "k10", "N", "LONG", 200)
    t = tr[0]
    E = 144.5 * (1 + S)
    D = E - 142.5
    X1 = 147.0 * (1 - S)                                        # half sold at O_{e+3}
    X2 = 146.0 * (1 - S)                                        # the rest at O_209 (trail: C_208 < SMA10_208)
    C = np.array([r[3] for r in s03_rows()])
    check(C[208] < C[199:209].mean() and all(C[u] >= C[u - 9:u + 1].mean() for u in range(203, 208)), "SMA10 path by hand")
    check(t["leg1_type"] == "partial" and close(t["leg1_X"], X1), f"leg 1 partial at O_204: {t.get('leg1_type')}")
    check(t["x"] == 209 and t["exit_type"] == "trail", f"leg 2 trail exit at O_209: {t['x']} {t['exit_type']}")
    eq(t["X"], X2, "leg 2 fill")
    eq(t["R"], 0.5 * R_long(E, X1, D) + 0.5 * R_long(E, X2, D), "S03 R = average of the two legs")
    # the remainder's stop is raised to E: a bar 205 low below E stops leg 2 at E x (1 - 2s)
    rows = s03_rows()
    rows[205] = (147.8, 149.5, 144.0, 149.0)
    tr2, _, _ = one(mk(rows), "S03", "k10", "N", "LONG", 200)
    check(tr2[0]["x"] == 205 and tr2[0]["exit_type"] == "trail", "leg 2 stopped at breakeven on bar 205")
    eq(tr2[0]["X"], E * (1 - 2 * S), "breakeven stop fill")


# ================================================================ S04: target, and stop + target in one bar
def s04_rows(both=False):
    rows = flat(150)
    rows += [(100, 110.5, 99.5, 110),                           # 150
             (110, 125.5, 109.5, 125),                          # 151
             (125, 155.5, 124.5, 155),                          # 152 run bar: 155 >= 1.5 x C_149 and 3 higher closes
             (155, 165.0, 150.0, 160),                          # 153
             (158, 159.0, 140.0, 145),                          # 154 s: C < L_153 (first crack while armed)
             (146, 148.0, 130.0, 132),                          # 155 e: cover limit SMA10_154 = 119.5 not touched
             (131, 170.0 if both else 133.0, 121.0, 124)]       # 156: limit SMA10_155 = 122.7 touched
    rows += flat(20, 124)
    return rows


def test_s04_target_and_same_bar():
    cn = mk(s04_rows())
    tr, g, _ = one(cn, "S04", "r50in3", "N", "SHORT", 154)
    t = tr[0]
    E = 146 * (1 - S)
    S0 = 165.0
    tgt = (100 * 4 + 110 + 125 + 155 + 160 + 145 + 132) / 10    # SMA10 at the close of bar 155
    check(t["side"] == -1 and t["x"] == 156 and t["exit_type"] == "target", f"S04 cover at the SMA10 limit: {t['exit_type']}")
    eq(t["E"], E, "short market entry O x (1 - s)")
    eq(t["X"], tgt, "limit fill, no slippage")
    eq(t["R"], R_short(E, tgt, S0 - E), "S04 R")
    cn2 = mk(s04_rows(both=True))
    t2 = one(cn2, "S04", "r50in3", "N", "SHORT", 154)[0][0]
    check(t2["exit_type"] == "stop" and t2["x"] == 156, "stop and target in the same bar: the stop wins")
    eq(t2["X"], 165.0 * (1 + 2 * S), "short stop fill x (1 + 2s)")
    eq(t2["R"], R_short(E, 165.0 * (1 + 2 * S), S0 - E), "same-bar R")


# ================================================================ S05: target; stop-entry bar that hits the stop
def s05_rows(case):
    rows = flat(50)
    for t in range(50, 140):
        c = 100.0 + (t - 49)
        rows.append((c - 1, c + 0.5, c - 0.5, c))
    rows[130] = (rows[130][0], 200.0, rows[130][2], rows[130][3])   # an old spike high: the 20-bar target
    rows.append((190.0, 190.2, 178.0, 185.0))                       # 140 s: pullback low below the EMA20
    if case == "target":
        rows += [(186.0, 191.0, 185.0, 190.8), (191.0, 201.0, 190.0, 199.0)]
    elif case == "entrystop":
        rows += [(176.0, 191.0, 175.0, 180.0), (180.0, 181.0, 179.0, 180.0)]
    else:                                                           # target touched on the stop-entry bar: not checked
        rows += [(186.0, 201.0, 185.0, 195.0), (196.0, 199.0, 194.0, 198.0), (198.0, 200.5, 197.0, 200.0)]
    rows += flat(20, 200.0)
    return rows


def test_s05():
    cn = mk(s05_rows("target"))
    tr, g, _ = one(cn, "S05", "EMA20", "N", "LONG", 140)
    check(g.long[140] and not g.long[139], "Holy Grail long only on the pullback bar")
    t = tr[0]
    E = 190.2 * (1 + 2 * S)
    check(close(t["target"], 200.0) and t["exit_type"] == "target" and t["x"] == 142, "S05 target at max(H_{s-19..s})")
    eq(t["E"], E, "stop entry at the level x (1 + 2s)")
    eq(t["t_entry"], int(cn.day[141]) * 86400 + 43200, "intrabar stop entry stamped 12:00")
    eq(t["R"], R_long(E, 200.0, E - 178.0), "S05 R")
    t2 = one(mk(s05_rows("entrystop")), "S05", "EMA20", "N", "LONG", 140)[0][0]
    check(t2["x"] == 141 and t2["exit_type"] == "stop", "stop-entry bar that also hits the stop exits in bar e")
    check(176.0 < 178.0, "the hand case: O_e 176 is already below the stop 178 (the I1 case)")
    eq(t2["X"], 178.0 * (1 - 2 * S), "I1: exit at the stop price (the open was before the fill)")
    eq(t2["t_exit"], int(mk(s05_rows("entrystop")).day[141]) * 86400 + 43200, "I1: stamped 12:00:00 like the entry")
    eq(t2["R"], R_long(E, 178.0 * (1 - 2 * S), E - 178.0), "entry-bar stop R")
    t3 = one(mk(s05_rows("late")), "S05", "EMA20", "N", "LONG", 140)[0][0]
    check(t3["x"] == 143 and t3["exit_type"] == "target", "target ignored on the stop-entry bar, filled on bar 143")


# ================================================================ S06
def s06_rows(trail_hit=False):
    rows = flat(150)
    rows[140] = (100, 101, 97, 99)                                  # the 20-bar low P = 97, 10 bars before s
    rows += [(100, 100.5, 96.0, 96.8),                              # 150 s: new low, close <= P
             (96.5, 98.5, 96.2, 98.0),                              # 151 e: buy-stop at 97 fills
             (98.0, 99.0, 97.5, 98.8),
             (98.8, 99.5, 98.0, 99.2),
             (99.2, 99.6, 98.5, 99.0),
             (99.0, 99.4, 98.4 if trail_hit else 98.6, 99.1),       # 155
             (99.3, 99.8, 99.0, 99.5)]                              # 156 = e + 5
    rows += flat(10)
    return rows


def test_s06():
    cn = mk(s06_rows())
    tr, g, _ = one(cn, "S06", "ch20", "N", "LONG", 150)
    t = tr[0]
    E = 97.0 * (1 + 2 * S)
    check(t["x"] == 156 and t["exit_type"] == "time", "Turtle Soup time exit at O_{e+5}")
    eq(t["X"], 99.3 * (1 - S), "time exit fill")
    eq(t["R"], R_long(E, 99.3 * (1 - S), E - 96.0), "S06 R")
    t2 = one(mk(s06_rows(trail_hit=True)), "S06", "ch20", "N", "LONG", 150)[0][0]
    # after closes above E the stop trails each bar's low: 96.2, 97.5, 98.0, 98.5 -> bar 155 low 98.4 hits 98.5
    check(t2["x"] == 155 and t2["exit_type"] == "trail", "S06 trailing stop exit")
    eq(t2["X"], 98.5 * (1 - 2 * S), "trail fill")


# ================================================================ S07: bailout; delisted coin's forced close
def test_s07_bailout_and_forced():
    rows = flat(150) + [(100, 100.5, 97.0, 98.0),                   # 150 s: close below the 3-bar low
                        (98.5, 101.0, 98.2, 100.0),                 # 151 e: buy-stop at 100.5
                        (100.5, 101.5, 99.8, 101.0),                # 152: O 100.5 < E: no bailout
                        (101.0, 101.5, 100.5, 101.2)] + flat(10, 101)   # 153: O 101 > E -> bailout
    cn = mk(rows)
    tr, g, _ = one(cn, "S07", "N3", "N", "LONG", 150)
    t = tr[0]
    E = 100.5 * (1 + 2 * S)
    check(t["x"] == 153 and t["exit_type"] == "bailout", "Smash Day bailout at the first profitable open")
    eq(t["R"], R_long(E, 101.0 * (1 - S), E - 97.0), "S07 R")
    # delisted: live bars end at 154, then flat filler with zero volume -> forced close at C_154 x (1 - 2s), flagged
    rows2 = flat(150) + [(100, 100.5, 97.0, 98.0), (98.5, 101.0, 98.2, 100.0), (100.0, 100.4, 99.0, 99.5),
                         (99.5, 100.3, 99.0, 99.8), (99.8, 100.2, 99.1, 99.6)] + [(99.6, 99.6, 99.6, 99.6)] * 6
    V = np.r_[np.full(155, 1000.0), np.zeros(6)]
    cn2 = mk(rows2, V=V)
    t2 = one(cn2, "S07", "N3", "N", "LONG", 150)[0][0]
    check(cn2.last == 154, "the delisted series is cut at its last live bar")
    check(t2["forced"] and t2["exit_type"] == "forced" and t2["x"] == 154, "forced close at the last live bar")
    eq(t2["X"], 99.6 * (1 - 2 * S), "forced close fill C x (1 - 2s)")
    eq(t2["t_exit"], int(cn2.day[154]) * 86400 + 86399, "forced close stamped 23:59:59")


# ================================================================ S08 with funding at the 00:00 boundary
def s08_rows():
    rows = []
    prev = 100.0
    for t in range(110):
        c = 100.0 + 0.1 * t
        rows.append((prev, c + 1, c - 1, c))
        prev = c
    rows += [(110.9, 111.5, 110.5, 111.0),                          # 110 s: NR7 (range 1 < 2) in an up-trend
             (111.6, 113.0, 111.2, 112.5),                          # 111 e: opens above the buy-stop 111.5 -> fill at O
             (112.5, 113.5, 112.0, 113.0),
             (113.0, 114.0, 112.5, 113.5),                          # 113 = e + 2: one settlement without a rate
             (113.5, 114.5, 113.0, 114.0),
             (114.0, 115.0, 113.5, 114.5),
             (114.5, 115.5, 114.0, 115.0)]                          # 116 = e + 5: time exit at the open
    rows += [(115.0, 116.0, 114.0, 115.0)] * 10
    return rows


def test_s08_funding_boundary():
    rows = s08_rows()
    n = len(rows)
    day = np.arange(D0, D0 + n)
    f = zero_fund(day)
    e, x = 111, 116
    t_e0 = int(day[e]) * 86400
    t_x0 = int(day[x]) * 86400
    f.loc[f.ts == t_e0, "rate"] = 0.01                              # at the entry instant: not charged (t_entry < tau fails)
    f.loc[f.ts == t_x0, "rate"] = 0.002                             # at the exit instant: charged (tau <= t_exit)
    f.loc[f.ts == t_x0 + 28800, "rate"] = 0.05                      # after the exit: not charged
    f = f[f.ts != int(day[e + 2]) * 86400 + 57600]                  # no perp rate: the long pays the 0.01% default
    cn = mk(rows, fund=f)
    tr, g, _ = one(cn, "S08", "NR7", "N", "LONG", 110)
    check(not g.short[110], "NR7 short side blocked by the trend filter")
    t = tr[0]
    E = 111.6 * (1 + 2 * S)                                         # gap through the buy-stop: fill at the open
    X = 114.5 * (1 - S)
    fund = 0.002 * 114.5 + 0.0001 * 113.0                           # rate x O of the settlement's UTC day
    eq(t["t_entry"], t_e0, "I2: a stop entry filled at the open is stamped 00:00:00")
    check(t["x"] == x and t["exit_type"] == "time", "S08 time exit at O_{e+5}")
    eq(t["fund_R"], -fund / (E - 110.5), "funding: 00:00 entry settlement excluded, 00:00 exit settlement included")
    eq(t["R"], R_long(E, X, E - 110.5, fund), "S08 R with funding")
    tA = one(cn, "S08", "NR7", "A", "LONG", 110)[0][0]
    eq(tA["S0"], E - 2.5 * (13 * 2.0 + 1.0) / 14, "variant A: E - 2.5 ATR_s")
    tP = one(cn, "S08", "NR7", "P", "LONG", 110)[0][0]
    eq(tP["S0"], E * 0.92, "variant P: E x (1 - 0.08)")
    # a short receives a positive rate and pays/receives nothing where no rate exists
    eq(cn.fund(t_e0, t_x0, -1), 0.002 * 114.5, "short funding: real rates only")
    eq(cn.fund(t_e0, t_x0, +1), 0.002 * 114.5 + 0.0001 * 113.0, "long funding incl. the default")
    eq(cn.fund(t_e0 - 1, t_e0, +1), 0.01 * 111.6, "a settlement exactly at t_exit is charged")


# ================================================================ S09: double bottom with the measured-move target
def s09_rows():
    C = list(200 - 0.8 * np.arange(100))                            # 0..99 decline
    C += [120, 118, 116, 114, 112]                                  # 100..104
    C += [110]                                                      # 105 = i1 (low 108)
    C += [112, 114, 116, 118, 120]                                  # 106..110
    C += [121, 122, 123, 124, 125, 125.5, 126, 126.5, 127, 125]     # 111..120; spike high 126.0 at 120 below
    C += list(124 - np.arange(14))                                  # 121..134: 124 .. 111
    C += [110]                                                      # 135 = i2 (low 109)
    C += list(111 + np.arange(17))                                  # 136..152: 111 .. 127 (first close > P at 152)
    C += list(128.5 + 2 * np.arange(15))                            # 153..
    C = np.array(C, float)
    O = np.r_[C[0], C[:-1]]
    H = np.maximum(O, C) + 1
    L = np.minimum(O, C) - 1
    L[105] = 108.0
    L[135] = 109.0
    H[111:120] = np.minimum(H[111:120], 125.9)
    H[120] = 128.0
    return C, O, H, L


def test_s09():
    C, O, H, L = s09_rows()
    cn = mk(list(zip(O, H, L, C)))
    lows, highs = sl.swing_points(H, L)
    i1, i2 = 105, 135
    check(i1 in lows and i2 in lows and not any(i1 < x < i2 for x in lows), f"consecutive swing lows {lows[:10]}")
    P = H[i1:i2 + 1].max()
    s = next(u for u in range(i2 + 5, i2 + 41) if C[u] > P)
    check(abs(L[i2] - L[i1]) <= 0.015 * min(L[i1], L[i2]) and P >= 1.10 * max(L[i1], L[i2]), "pattern rules by hand")
    tr, g, _ = one(cn, "S09", "tau1.5", "N", "LONG", s)
    t = tr[0]
    S0 = min(L[i1], L[i2])
    tgt = P + (P - S0)
    E = O[s + 1] * (1 + S)
    x = next(u for u in range(s + 1, len(C)) if H[u] >= tgt)
    check(t["exit_type"] == "target" and t["x"] == x, f"S09 measured-move target: {t['exit_type']} {t['x']} vs {x}")
    eq(t["X"], tgt if O[x] < tgt else O[x], "target fill")
    eq(t["R"], R_long(E, t["X"], E - S0), "S09 R")
    # each pattern triggers once: no second signal from the same pattern on later closes above P
    check(g.long.sum() == 1, f"one trigger per pattern, got {int(g.long.sum())}")


# ================================================================ S10: weekly slope exit
def s10_rows():
    rows = []
    prev = 100.0
    for t in range(198):
        c = 100.0 + 0.1 * t
        rows.append((prev, c + 0.3, c - 0.3, c))
        prev = c
    rows.append((119.7, 119.75, 119.0, 119.2))                      # 198 (Wed): down day, FI2 < 0 inside a weekly up-trend
    rows.append((119.3, 120.0, 119.2, 119.9))                       # 199: buy-stop at 119.75 fills
    prev = 119.9
    for t in range(200, 260):                                       # decline 0.3/day until the weekly EMA13 turns down
        c = prev - 0.3 if t < 230 else prev
        rows.append((prev, max(prev, c) + 0.2, min(prev, c) - 0.2, c))
        prev = c
    return rows


def test_s10_weekly_exit():
    rows = s10_rows()
    cn = mk(rows)
    s, e = 198, 199
    check((int(cn.day[s]) + 3) % 7 == 2, "bar 198 is a Wednesday")
    tr, g, _ = one(cn, "S10", "ts", "P", "LONG", s)
    t = tr[0]
    C = np.array([r[3] for r in rows]); O = np.array([r[0] for r in rows])
    sundays = [i for i in range(len(C)) if (int(cn.day[i]) + 3) % 7 == 6]
    w = C[sundays]
    ew = np.full(len(w), np.nan); ew[12] = w[:13].mean()
    for k in range(13, len(w)):
        ew[k] = 2 / 14 * w[k] + 12 / 14 * ew[k - 1]
    u = next(sundays[k] for k in range(1, len(w)) if sundays[k] >= e and ew[k] < ew[k - 1])
    E = 119.75 * (1 + 2 * S)
    check(t["exit_type"] == "signal" and t["x"] == u + 1, f"S10 exit on the Monday after the weekly turn: {t['x']} vs {u + 1}")
    eq(t["X"], O[u + 1] * (1 - S), "Monday open fill")
    eq(t["S0"], E * 0.92, "variant P stop")
    eq(t["R"], R_long(E, O[u + 1] * (1 - S), E - E * 0.92), "S10 R")
    tN = one(cn, "S10", "ts", "N", "LONG", s)[0][0]
    eq(tN["S0"], min(119.0, rows[197][2]), "natural stop = min(L_s, L_{s-1})")


def coin_days(rows, day, name="GTC", V=None, fund="zero", slip=S):
    """a Coin on an explicit (possibly gapped) day array"""
    a = np.array(rows, float)
    n = len(a)
    day = np.asarray(day, np.int64)
    V = np.full(n, 1000.0) if V is None else np.asarray(V, float)
    if isinstance(fund, str) and fund == "zero":                     # a zero rate on every calendar day, gap days included
        fund = zero_fund(np.arange(day[0], day[-1] + 1))
    return sl.Coin(name, day, a[:, 0], a[:, 1], a[:, 2], a[:, 3], V, np.full(n, 3e6), cls="LOW", slip=slip, fund=fund)


def weekly_exit_by_hand(day, C, e, d):
    """independent §3 S10 exit: calendar weeks Mon-Sun, weekly close = C of the week's last bar, EMA13 seeded with the SMA of
    the first 13 weekly closes; the first week completed while the position is open (its Sunday >= the entry day) whose slope
    is against the position exits at the open of the first bar after that week"""
    wk = (np.asarray(day) + 3) // 7
    weeks = sorted(set(wk.tolist()))[:-1]                          # the series' last week is incomplete (no later bar)
    last_bar = [int(np.flatnonzero(wk == w_)[-1]) for w_ in weeks]
    wc = [C[i] for i in last_bar]
    ew = [np.nan] * len(wc)
    ew[12] = float(np.mean(wc[:13]))
    for k in range(13, len(wc)):
        ew[k] = 2 / 14 * wc[k] + 12 / 14 * ew[k - 1]
    for k in range(13, len(wc)):
        sunday = weeks[k] * 7 - 3 + 6
        if sunday >= day[e] and d * (ew[k] - ew[k - 1]) < 0:
            return last_bar[k] + 1, last_bar[k]
    return None, None


def test_s10_week_without_sunday():
    """review finding 1: a week whose Sunday (and Monday) bars are missing completes before the next bar's open; the slope
    exit runs AT that open (GTC 2022-02-26..28 case), not one bar later"""
    rows = s10_rows()
    full = mk(rows)
    s, e = 198, 199
    t_full = one(full, "S10", "ts", "P", "LONG", s)[0][0]
    u_mon = t_full["x"]                                             # full series: exit on the Monday after the turning week
    check((int(full.day[u_mon]) + 3) % 7 == 0, "full-series S10 exit is on a Monday")
    for drop_mon in (True, False):
        drop = {u_mon - 2, u_mon - 1} | ({u_mon} if drop_mon else set())   # Sat, Sun (and Mon) of the turning week missing
        keep = [i for i in range(len(rows)) if i not in drop]
        cn = coin_days([rows[i] for i in keep], full.day[keep])
        C = cn.C; O = cn.O
        x_hand, wk_last = weekly_exit_by_hand(cn.day, C, e, +1)
        check(wk_last == u_mon - 3 and (int(cn.day[wk_last]) + 3) % 7 == 4,
              f"precondition: the turning week is the one without its Sunday bar (last bar Friday): {wk_last}")
        tr = one(cn, "S10", "ts", "P", "LONG", s)[0]
        t = tr[0]
        want_dow = 1 if drop_mon else 0                             # Tuesday when Mon is missing too, else Monday
        check(t["x"] == x_hand and (int(cn.day[t["x"]]) + 3) % 7 == want_dow and t["exit_type"] == "signal",
              f"S10 exits at the first open after the week completed: got bar {t['x']} ({sl.dstr(cn.day[t['x']])}), want {x_hand}")
        eq(t["X"], O[x_hand] * (1 - S), "market exit at that open")
        eq(t["t_exit"], int(cn.day[x_hand]) * 86400, "stamped 00:00:00 of that bar")
        if not drop_mon:
            check(t["exit_day"] == t_full["exit_day"], "Sunday missing, Monday present: same exit day as the full series")
        w = cn.get("weekly")
        # entry screen unchanged: at the Friday close the turning week is not complete yet; at the next bar's close it is
        check(w["up"][wk_last] and w["down"][wk_last + 1], "Up(s) at Friday = previous week; Down(s) from the next bar")
    # the gap week's slope sits in opens[] at the next bar (run at that open), never in ends[] (no extra close-based exit)
    drop = {u_mon - 2, u_mon - 1, u_mon}
    keep = [i for i in range(len(rows)) if i not in drop]
    cn = coin_days([rows[i] for i in keep], full.day[keep])
    w = cn.get("weekly")
    check(np.isfinite(w["opens"][u_mon - 2]) and w["opens"][u_mon - 2] < 0, "opens[] holds the gap week's slope at the next bar")
    check(not np.isfinite(w["ends"][u_mon - 3]) and not np.isfinite(w["ends"][u_mon - 2]), "no close-based exit for that week")


# ================================================================ undefined values in an OR filter (review finding 2, I12)
def s03_early_rows(start):
    rows = flat(start)
    prev = 100.0
    for t in range(start, start + 12):                              # +40% run-up ending at m = s - 11
        c = 100 + 40 * (t - start + 1) / 12
        rows.append((prev, c + 1, prev - 1, c))
        prev = c
    for i in range(10):                                             # tight base with higher lows
        c = prev + 0.1 * (i + 1)
        rows.append((c - 0.05, c + 0.4, c - 0.4 + 0.02 * i, c))
    c = rows[-1][3]
    rows.append((c, c + 2.0, c - 0.2, c + 1.8))                     # breakout bar s = start + 22
    rows += [(c + 1.8, c + 2.5, c + 1.5, c + 2.2)] * 30
    return rows


def test_s03_undefined_or_clause():
    btc_rows = [(100 + 0.1 * i, 100.6 + 0.1 * i, 99.6 + 0.1 * i, 100.1 + 0.1 * i) for i in range(400)]
    btc = mk(btc_rows, name="BTC")
    early = mk(s03_early_rows(100))                                 # s = 122: C_{m-126} is before bar 0
    g = sl.make_sig(early, "S03", "k10", btc=btc)
    check(not g.long[:137].any(), f"S03: no signal before bar 137 (C_(m-126) undefined): {np.flatnonzero(g.long)[:5]}")
    check(not g.defined[:137].any() and g.defined[137:].any(), "S03 defined mask starts at bar 137")
    late = mk(s03_early_rows(200))                                  # s = 222: all three clauses defined, 22-bar clause true
    g2 = sl.make_sig(late, "S03", "k10", btc=btc)
    check(g2.long[222], "the same pattern triggers once every value of filter (a) is defined")


def test_signal_implies_defined():
    """I12: for every setup, a signal bar is always a 'defined' bar of the §8.3 control (same set)"""
    coins = synthetic_coins(n=700, seed=4)
    short = mk(s03_early_rows(100))
    coins["ICX"] = short
    for setup, cfg in sl.SETUPS.items():
        for p in cfg["params"]:
            sigs, defined = sl.all_signals(coins, setup, p)
            for (c, L), g in sigs.items():
                bad = np.flatnonzero((g.long | g.short) & ~g.defined)
                check(not len(bad), f"{setup} {p} {c} L{L}: signal on undefined bars {bad[:5]}")
                bad = np.flatnonzero((g.long | g.short) & ~defined[c])
                check(not len(bad), f"{setup} {p} {c} L{L}: signal outside the control's defined mask {bad[:5]}")


# ================================================================ cost stress funding (review finding 7, I8)
def test_stress_funding_cost_only():
    eq(sl.fund_mult(1.0, +1, sl.COSTS["stress"]), 2.0, "long paying: x2")
    eq(sl.fund_mult(-1.0, +1, sl.COSTS["stress"]), 1.0, "long receiving: x1")
    eq(sl.fund_mult(1.0, -1, sl.COSTS["stress"]), 1.0, "short receiving: x1")
    eq(sl.fund_mult(-1.0, -1, sl.COSTS["stress"]), 2.0, "short paying: x2")
    for rate, want_mult in ((0.001, 1.0), (-0.001, 2.0)):           # S04 short: receives a positive rate, pays a negative one
        rows = s04_rows()
        day = np.arange(D0, D0 + len(rows))
        f = zero_fund(day); f["rate"] = rate
        cn = mk(rows, fund=f)
        base = one(cn, "S04", "r50in3", "N", "SHORT", 154)[0][0]
        st = one(cn, "S04", "r50in3", "N", "SHORT", 154, cost=sl.COSTS["stress"])[0][0]
        Fund = rate * (146 * 2 + 131 * 2)                           # 155 08:00, 16:00; 156 00:00, 08:00 (exit 12:00)
        eq(cn.fund(base["t_entry"], base["t_exit"], -1), Fund, "short funding by hand")
        eq(base["fund_R"] * base["D"], Fund, "base: funding x1")
        eq(st["fund_R"] * st["D"], want_mult * Fund, f"stress short, rate {rate}: funding x{want_mult}")
    rows = s08_rows()                                               # S08 long paying a positive rate: x2 under stress
    day = np.arange(D0, D0 + len(rows))
    f = zero_fund(day); f["rate"] = 0.0005
    cn = mk(rows, fund=f)
    base = one(cn, "S08", "NR7", "N", "LONG", 110)[0][0]
    st = one(cn, "S08", "NR7", "N", "LONG", 110, cost=sl.COSTS["stress"])[0][0]
    Fund = cn.fund(base["t_entry"], base["t_exit"], +1)
    check(Fund > 0, "the long pays")
    eq(base["fund_R"] * base["D"], -Fund, "base long funding")
    eq(st["fund_R"] * st["D"], -2 * Fund, "stress long funding x2")
    # the control kernel applies the same rule (flat coin, constant +0.1% rate, 15 settlements in a 5-day time exit)
    rows = flat(400)                                                # 2021 bars 0..361: every draw has room for its time exit
    day = np.arange(D0, D0 + 400)
    f = zero_fund(day); f["rate"] = 0.001
    cn = mk(rows, fund=f, name="BTC", slip=0.0002)
    cd = sl.CtrlData({"BTC": cn})
    T = pd.DataFrame(dict(coin=["BTC", "BTC"], dkey=["k", "k"], sig_day=[cn.day[110]] * 2, side=[1, -1], k=[10.0, 10.0],
                          x=[116, 116], e=[111, 111], w=[1.0, 1.0]))
    atr = cn.get("atr_u")
    R, XD, rr = sl.control_draws(T, cd, {("BTC", "k"): np.isfinite(atr)}, n_sets=1, cost=sl.COSTS["stress"])
    for i, d in enumerate((1, -1)):
        r = int(rr[0, i]); e_, x_ = r + 1, r + 1 + 5
        s2 = 2 * 0.0002
        E = 100 * (1 + d * s2); X = 100 * (1 - d * s2)
        fu = 0.001 * 100 * 15
        Dk = 10.0 * atr[r]
        want = (X - E - 2 * F * (E + X) - 2 * fu) / Dk if d > 0 else (E - X - 2 * F * (E + X) + fu) / Dk
        check(e_ >= 100 and x_ <= cn.last, "draw inside the flat coin")
        eq(R[0, i], want, f"control stress funding, side {d}")


# ================================================================ delisting holes (review finding 8, I14)
def hole_rows(sig_bar):
    rows = flat(sig_bar) + [(100, 100.5, 97.0, 98.0)]              # S07 N3 long signal at sig_bar
    rows += [(98.5, 101.0, 98.2, 100.0), (100.0, 100.4, 99.0, 99.5), (99.5, 100.3, 99.0, 99.8), (99.8, 100.2, 99.1, 99.6)]
    rows += [(101.0, 101.5, 100.5, 101.2)] + flat(20, 101)          # after the gap: the first open 101 > E (bailout)
    return rows


def hole_days(n, before, missing):
    """bars 0..before on consecutive days, then `missing` calendar days without bars"""
    d = np.arange(D0, D0 + n)
    d[before + 1:] += missing
    return d


def test_delisting_hole():
    rows = hole_rows(150)                                           # signal 150, entry 151, bars to 154, then the gap
    n = len(rows)
    for missing, hole in ((30, True), (3, False), (7, False), (8, True)):
        cn = coin_days(rows, hole_days(n, 154, missing), name="CVC")
        check(bool(cn.hole_after[154]) == hole and cn.hole_after.sum() == int(hole), f"{missing} missing days: hole {hole}")
        t = one(cn, "S07", "N3", "N", "LONG", 150)[0][0]
        E = 100.5 * (1 + 2 * S)
        if hole:
            check(t["x"] == 154 and t["exit_type"] == "forced" and t["forced"] and t["hole"],
                  f"position open at the last bar before a hole is force-closed there: {t['x']} {t['exit_type']}")
            eq(t["X"], 99.6 * (1 - 2 * S), "forced close C x (1 - 2s)")
            eq(t["t_exit"], int(cn.day[154]) * 86400 + 86399, "stamped 23:59:59")
        else:
            check(t["x"] == 155 and t["exit_type"] == "bailout" and not t["hole"], f"a {missing}-day gap is not a hole")
            eq(t["R"], R_long(E, 101.0 * (1 - S), E - 97.0), "held across the short gap")
    rows = hole_rows(154)                                           # the signal is ON the last bar before the gap
    n = len(rows)
    cn = coin_days(rows, hole_days(n, 154, 30), name="CVC")
    g = sl.make_sig(cn, "S07", "N3")
    check(g.long[154], "signal bar exists")
    tr = sl.simulate(cn, g, "N", "LONG", (int(cn.day[0]), int(cn.day[-1])))
    check(all(t["s"] != 154 for t in tr), "no entry across the hole")
    cn3 = coin_days(rows, hole_days(n, 154, 3), name="CVC")
    g3 = sl.make_sig(cn3, "S07", "N3")
    tr3 = sl.simulate(cn3, g3, "N", "LONG", (int(cn3.day[154]), int(cn3.day[154])))
    check(len(tr3) == 1 and tr3[0]["e"] == 155, "across a 3-day gap the entry is the next bar")
    # control: the bar before the hole is never drawn, and a control trade is closed there
    cn = coin_days(hole_rows(150), hole_days(len(hole_rows(150)), 154, 30), name="CVC")
    cd = sl.CtrlData({"CVC": cn})
    el = sl.eligible_bars(cn, np.ones(cn.n, bool), int(str(np.datetime64(int(cn.day[154]), "D"))[:4]))
    check(154 not in el and 153 in el, "eligible bars exclude the last bar before the hole")
    R = np.empty((1, 1)); XD = np.empty((1, 1), np.int64)
    sl._ctrl_kernel(np.array([[152]], np.int64), np.array([1], np.int64), np.array([20.0]), np.array([10], np.int64),
                    np.array([S]), np.array([F]), np.array([1.0]), np.array([1.0]), np.array([cn.last], np.int64),
                    np.array([cd.tofs["CVC"]], np.int64), np.array([cd.tend["CVC"]], np.int64),
                    np.array([cd.cofs["CVC"]], np.int64), cd.O, cd.H, cd.L, cd.C, cd.ATR, cd.DAY, cd.HOLE, cd.tau, cd.cl,
                    cd.cs, R, XD)
    check(XD[0, 0] == cn.day[154], "control trade force-closed at the last bar before the hole")
    E = cn.O[153] * (1 + S); X = cn.C[154] * (1 - 2 * S)
    eq(R[0, 0], (X - E - F * (E + X)) / (20.0 * cn.get("atr_u")[152]), "control forced-close R")


def test_causality_with_hole():
    """§11 item 2 with a delisting hole: cuts before, at and inside the hole and after the relisting. The hole is placed
    one bar after the entry of an S01 (L 20) position, so positions are open into it."""
    base = synthetic_coins()
    win = (int(base["BTC"].day[400]), int(base["BTC"].day[-2]))
    g0 = sl.make_sig(base["ICX"], "S01", "ens", btc=base["BTC"], L=20)
    tr0 = [t for t in sl.simulate(base["ICX"], g0, "N", "LONG", win) if t["x"] - t["e"] >= 3 and t["e"] >= 420]
    check(len(tr0) > 0, "an S01 position to place the hole in")
    k = tr0[0]["e"] + 1                                                 # the last bar before the hole

    def build(cut_day=None):
        coins = synthetic_coins(cut_day=None)
        out = {}
        for nm, cn in coins.items():
            day = cn.day.copy()
            if nm == "ICX":
                day[k + 1:] += 60                                       # 60 missing days after bar k
            out[nm] = sl.Coin(nm, day, cn.O, cn.H, cn.L, cn.C, cn.V, cn.Q, fund=cn.fund_df, cut_day=cut_day)
        return out
    full = build()
    icx = full["ICX"]
    check(icx.hole_after[k] and icx.hole_after.sum() == 1, "synthetic hole")
    dk = int(icx.day[k])
    cuts = [dk - 1, dk, dk + 20, int(icx.day[k + 1]), int(icx.day[k + 4]), int(icx.day[k + 40])]
    rl = [r for r in sl.rules() if r[2] == "N"]
    n_hole = 0
    for (s_, p, v, m) in rl:
        g_ = sl.make_sig(icx, s_, p, btc=full["BTC"], L=sl.S01_L[2] if s_ == "S01" else None)
        n_hole += sum(t["hole"] for t in sl.simulate(icx, g_, v, m, win))
    check(n_hole > 0, "the synthetic data must hold positions into the hole for the cuts to mean anything")
    errs = sl.causality_check(full, lambda cut: build(cut_day=cut), cuts, rules_list=rl, win=win, verbose=False)
    check(not errs, f"{len(errs)} causality differences with a hole, e.g. {errs[:4]}")
    print(f"    causality with a hole: {len(rl)} rules x 3 coins x {len(cuts)} cuts, {n_hole} hole closes, 0 differences")


# ================================================================ engine rules
def test_one_position_and_both_mode():
    cn = mk(s07_like())
    g = sl.make_sig(cn, "S07", "N3")
    tr = sl.simulate(cn, g, "N", "LONG", (int(cn.day[0]), int(cn.day[-1])))
    for a, b in zip(tr[:-1], tr[1:]):
        check(b["s"] >= a["x"], "a signal is taken only when flat (one position per coin)")
    g.short = g.long.copy()                                         # force long and short on the same bars
    trb = sl.simulate(cn, g, "N", "BOTH", (int(cn.day[0]), int(cn.day[-1])))
    check(len(trb) == 0, "BOTH: a long and a short on the same bar are both skipped")


def s07_like():
    rng = np.random.default_rng(5)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, 400)))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) * (1 + rng.uniform(0, 0.02, 400))
    l = np.minimum(o, c) * (1 - rng.uniform(0, 0.02, 400))
    return list(zip(o, h, l, c))


def test_skip_when_D_not_positive():
    rows = flat(150) + [(100, 100.5, 97.0, 98.0), (96.0, 101.0, 95.5, 100.0)] + flat(10)
    cn = mk(rows)
    g = sl.make_sig(cn, "S07", "N3")
    g.xl = g.xl.copy(); g.nl = g.nl.copy()
    g.nl[150] = 200.0                                               # an impossible natural stop above the entry -> D <= 0
    sk = []
    tr = sl.simulate(cn, g, "N", "LONG", (int(cn.day[150]), int(cn.day[150])), skipped=sk)
    check(len(tr) == 0 and len(sk) == 1 and sk[0]["D"] <= 0, "D <= 0: trade skipped and logged")


def test_cost_scenarios():
    cn = mk(s06_rows())
    t = one(cn, "S06", "ch20", "N", "LONG", 150, cost=sl.COSTS["stress"])[0][0]
    E = 97.0 * (1 + 4 * S)
    X = 99.3 * (1 - 2 * S)
    eq(t["R"], R_long(E, X, E - 96.0, f=2 * F), "stress: fees and slippage doubled")
    t2 = one(cn, "S06", "ch20", "N", "LONG", 150, cost=sl.COSTS["spot"])[0][0]
    E2 = 97.0 * (1 + 2 * S)
    eq(t2["R"], R_long(E2, 99.3 * (1 - S), E2 - 96.0, f=0.001), "spot-long: 0.10% fee, no funding")


# ================================================================ regimes (§7.2)
def test_state_machine():
    raw = np.array([0, 1, 1, 0, 1, 1, 1, -1, -1, 1, -1, -1, -1, 0])
    st = sl.state_machine(raw, np.ones(len(raw), bool), np.array([False] * len(raw)), "BULL", "BEAR")
    want = ["BEAR"] * 6 + ["BULL"] * 6 + ["BEAR"] * 2
    check(list(st) == want, f"3-close confirmation: {list(st)}")
    n = 900
    rng = np.random.default_rng(3)
    C = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
    bd = np.arange(sl.dnum("2017-08-17"), sl.dnum("2017-08-17") + n)
    dom = 50 + np.cumsum(rng.normal(0, 0.3, n - 10))
    states, detail, _ = sl.compute_states(bd, C, bd[10:], dom)
    check(states.trend.iloc[198] == "" and states.trend.iloc[199] != "", "TREND defined from the 200th bar")
    check(states.vol.iloc[393] == "" and states.vol.iloc[394] != "", "VOL defined once 365 rv30 values exist (bar 394)")
    first = 199
    s200 = C[:200].mean()
    check(states.trend.iloc[first] == ("BULL" if C[first] >= s200 else "BEAR"), "initial TREND state")
    check(states.dom.iloc[10 + 88] == "" and states.dom.iloc[10 + 89] != "", "DOM defined from the 90th CMC day")
    check(set(states.era[states.date >= "2018-04-01"]) <= {"X1", "X2", "X3", "X4", "A", "B", "C", "D", "E"}, "era labels")
    again = sl.compute_states(bd, C.copy(), bd[10:].copy(), dom.copy())[0]
    check(sl.states_bytes(states) == sl.states_bytes(again), "states.csv bytes are deterministic")
    # hand check of the VOL ratio at bar 400: rv30 = sd(r_{t-29..t}, ddof 1) x sqrt(365); ratio = rv30 / median(rv30_{t-364..t})
    r = np.r_[np.nan, np.log(C[1:] / C[:-1])]
    rv = np.array([np.std(r[t - 29:t + 1], ddof=1) * math.sqrt(365) if t >= 30 else np.nan for t in range(n)])
    eq(detail.ratio.iloc[400], rv[400] / np.median(rv[36:401]), "VOL ratio by hand")


def test_era_bounds():
    check(sl.era_of(np.array([sl.dnum("2022-01-01")]))[0] == "A", "era A start")
    check(sl.era_of(np.array([sl.dnum("2025-10-09")]))[0] == "D" and sl.era_of(np.array([sl.dnum("2025-10-10")]))[0] == "E",
          "era E starts 2025-10-10")
    check(sl.era_of(np.array([sl.dnum("2018-03-31")]))[0] == "", "no era before the extension")


# ================================================================ metrics (§8.2)
def test_metrics():
    lo = sl.dnum("2022-01-01")
    t = pd.DataFrame(dict(w=[1.0, 1.0, 1.0, 1.0], R=[2.0, -1.0, 4.0, -1.0], exit_day=[lo + 1, lo + 3, lo + 3, lo + 9],
                          t_exit=[0, 1, 2, 3], s=[0, 1, 2, 3], e=[1, 2, 3, 4], x=[2, 4, 4, 10], hold=[1, 2, 1, 6],
                          exit_type=["target", "stop", "target", "stop"], D=[1.0] * 4, E=[100.0, 100, 100, 1000],
                          sig_day=[lo, lo, lo + 1, lo + 2], coin=["BTC"] * 4, L=[0] * 4))
    m = sl.cell_metrics(t, lo, lo + 9)
    d = np.zeros(10); d[1] = 2; d[3] = 3; d[9] = -1
    eq(m["t_daily"], d.mean() / (d.std(ddof=1) / math.sqrt(10)), "zero-filled daily t")
    eq(m["mean"], 1.0, "mean R"); eq(m["pf"], 6.0 / 2.0, "PF"); eq(m["win"], 0.5, "win share")
    eq(m["mdd"], 1.0, "max drawdown by exit order: 2, 1, 5, 4 -> 1")
    eq(m["big"], 1.0, "one big win (R >= 3)")
    eq(m["top5"], 1.0, "top-5 share")
    eq(m["sum_ex5"], 0.0, "sum without the 5 largest")
    # feasibility: notional at 0.5% risk on 175 = 0.875 / (D/E): 87.5, 87.5, 87.5, 875 -> one of four exceeds 525
    eq(m["feas"], 0.25, "feasibility share")
    # time under water: cumulative 0 | 0, 2, 2, 5, ... 5, 4 -> highs at day index 2 and 4; from 4 to the end = 6 days
    eq(m["tuw"], 6, "longest time under water")
    w = t.assign(w=1 / 9)
    m9 = sl.cell_metrics(w, lo, lo + 9)
    eq(m9["n_eff"], 4 / 9, "n_eff = sum of weights"); eq(m9["mean"], 1.0, "weights cancel in the mean")


# ================================================================ §7.3 cap (review finding 4, I13)
def cap_case(spec, p_tail=0.05):
    """judge() inputs for one universe-A cell whose 7 PASS checks all hold; spec = [(trend, vol, n, R)] of main-window
    trades. Eras cycle A..E by trade; every 7th trade is a big win (R 3.5) so the WATCH checks can hold."""
    eras = [("A", "2022-03-01"), ("B", "2023-03-01"), ("C", "2024-03-01"), ("D", "2025-03-01"), ("E", "2026-03-01")]
    rows = []
    k = 0
    for trend, vol, n, R in spec:
        for i in range(n):
            era, d0 = eras[k % 5]
            rows.append(dict(coin=("BTC", "ETH", "SOL", "XRP")[k % 4], w=1.0, R=3.5 if (k % 7 == 0 and R > 0) else R,
                             sig_day=sl.dnum(d0) + i, era=era, trend=trend, vol=vol, sim="main", win="design",
                             uniA=True, uniB=False, cls="LARGE"))
            k += 1
    tm = pd.DataFrame(rows)
    des = dict(n_eff=60.0, mean=0.5, pf=2.0, t_daily=5.0)
    hol = dict(n_eff=20.0, mean=0.4)
    main = dict(p_mean=0.01, sum_ex5=10.0, p_tail=p_tail)
    res = {"design": (des, tm), "holdout": (hol, tm), "main": (main, tm)}
    Tst = tm.assign(R=0.3)
    return sl.judge("S99|x|N|LONG", res, tm, Tst, "ALL")


def test_regime_cap():
    v, failed, ex = cap_case([("BULL", "CALM", 15, 1.0), ("BULL", "VOLATILE", 15, 1.0), ("BEAR", "CALM", 15, 0.5),
                              ("BEAR", "VOLATILE", 15, 0.5)])
    check(v == "PASS" and ex["cap_ok"] and ex["cap_trend_works"] == 2 and ex["cap_tv_works"] == 4, f"works everywhere: {v} {ex}")
    spec = [("BULL", "CALM", 15, 1.0), ("BULL", "VOLATILE", 15, 1.0), ("BEAR", "CALM", 15, -0.3), ("BEAR", "VOLATILE", 15, -0.3)]
    v, failed, ex = cap_case(spec)
    check(v == "WATCH" and failed == "7.3" and ex["cap_trend_works"] == 1, f"works only in BULL: capped to WATCH ({v} {failed})")
    v, failed, ex = cap_case(spec, p_tail=0.5)
    check(v == "FAIL" and failed == "7.3|We", f"capped, and WATCH (e) fails: FAIL ({v} {failed})")
    # both TREND states work, but among TREND x VOL only BULL-CALM has n_eff >= 10 and mean R > 0
    v, failed, ex = cap_case([("BULL", "CALM", 20, 1.0), ("BULL", "VOLATILE", 12, -0.2), ("BEAR", "CALM", 9, 1.0),
                              ("BEAR", "VOLATILE", 9, 1.0)])
    check(ex["cap_trend_works"] == 2 and ex["cap_tv_works"] == 1 and v != "PASS" and failed.startswith("7.3"),
          f"one TREND x VOL state: capped ({v} {failed} {ex['cap_states']})")
    # a state with n_eff < 10 never counts as working
    v, failed, ex = cap_case([("BULL", "CALM", 40, 1.0), ("BEAR", "CALM", 9, 1.0), ("BULL", "VOLATILE", 9, 1.0)])
    check(ex["cap_trend_works"] == 1 and v != "PASS", f"BEAR with n_eff 9 does not count ({v})")


# ================================================================ freeze guard (review finding 5, §0)
def test_freeze_guard():
    h1, h2 = "a" * 64, "b" * 64
    keep_c, keep_e = sl.FROZEN_STATES_SHA256, os.environ.get("SWING_PREREG")
    tmp = tempfile.mkdtemp(prefix="swing17_freeze_")
    pre = os.path.join(tmp, "prereg.md")

    def refused(fn):
        try:
            fn()
        except SystemExit:
            return True
        return False
    try:
        open(pre, "w").write("Appendix (filled by commit 2, before any setup runs): `states.csv sha256 = ...`\n")
        os.environ["SWING_PREREG"] = pre
        sl.FROZEN_STATES_SHA256 = ""
        check(refused(lambda: sl.freeze_guard(h1, h1)), "refused while FROZEN_STATES_SHA256 is empty (before commit 2)")
        sl.FROZEN_STATES_SHA256 = h1
        check(refused(lambda: sl.freeze_guard(h2, h1)), "refused when states.csv differs from the frozen hash")
        check(refused(lambda: sl.freeze_guard(h1, h2)), "refused when --states-sha256 differs")
        check(refused(lambda: sl.freeze_guard(h1, h1)), "refused while the prereg appendix still reads '...'")
        open(pre, "w").write(f"Appendix (filled by commit 2, before any setup runs): `states.csv sha256 = {h2}`\n")
        check(refused(lambda: sl.freeze_guard(h1, h1)), "refused when the prereg appendix holds another hash")
        open(pre, "w").write(f"Appendix (filled by commit 2, before any setup runs): `states.csv sha256 = {h1}`\n")
        out = sl.freeze_guard(h1, h1)
        check(out["frozen_states_sha256"] == h1 and out["prereg_checked"] == os.path.abspath(pre)
              and re.fullmatch(r"[0-9a-f]{64}", out["code_sha256"]), f"accepted after commit 2: {out}")
        check(out["code_sha256"] == hashlib.sha256(open(sl.__file__, "rb").read()).hexdigest(), "code hash of swing_lab.py")
    finally:
        sl.FROZEN_STATES_SHA256 = keep_c
        if keep_e is None:
            os.environ.pop("SWING_PREREG", None)
        else:
            os.environ["SWING_PREREG"] = keep_e
    check("I14" in sl.ilist_text() and sl.ilist_text().startswith("  I1 "), "the report prints the I-list verbatim")


# ================================================================ control kernel (§8.3)
def test_control_kernel():
    rows = flat(130)
    rows[121] = (100, 101, 96.0, 100)                               # a stop touch on bar 121
    cn = mk(rows, name="BTC", slip=0.0002)
    cd = sl.CtrlData({"BTC": cn})
    atr = cn.get("atr_u")
    r = 110
    k, h = 1.5, 20
    rr = np.array([[cd.off["BTC"] + r]], np.int64)
    R = np.empty((1, 1)); XD = np.empty((1, 1), np.int64)
    sl._ctrl_kernel(rr, np.array([1], np.int64), np.array([k]), np.array([h], np.int64), np.array([0.0002]),
                    np.array([F]), np.array([1.0]), np.array([1.0]), np.array([cn.last], np.int64),
                    np.array([cd.tofs["BTC"]], np.int64), np.array([cd.tend["BTC"]], np.int64),
                    np.array([cd.cofs["BTC"]], np.int64), cd.O, cd.H, cd.L, cd.C, cd.ATR, cd.DAY, cd.HOLE, cd.tau, cd.cl,
                    cd.cs, R, XD)
    E = 100 * 1.0002
    D = k * atr[r]
    stop = E - D
    check(96.0 <= stop, "the hand example's stop is touched on bar 121")
    X = stop * (1 - 2 * 0.0002)
    eq(R[0, 0], (X - E - F * (E + X)) / D, "control: stop exit, zero funding")
    check(XD[0, 0] == cn.day[121], "control exit day")
    R2 = np.empty((1, 1)); XD2 = np.empty((1, 1), np.int64)
    sl._ctrl_kernel(np.array([[cd.off["BTC"] + 100]], np.int64), np.array([-1], np.int64), np.array([k]), np.array([5], np.int64),
                    np.array([0.0002]), np.array([F]), np.array([1.0]), np.array([1.0]), np.array([cn.last], np.int64),
                    np.array([cd.tofs["BTC"]], np.int64), np.array([cd.tend["BTC"]], np.int64),
                    np.array([cd.cofs["BTC"]], np.int64), cd.O, cd.H, cd.L, cd.C, cd.ATR, cd.DAY, cd.HOLE, cd.tau, cd.cl,
                    cd.cs, R2, XD2)
    E2 = 100 * (1 - 0.0002); X2 = 100 * (1 + 0.0002)
    eq(R2[0, 0], (E2 - X2 - F * (E2 + X2)) / (k * atr[100]), "control: short time exit at O_{r+1+h}")
    check(XD2[0, 0] == cn.day[106], "time exit day r + 1 + h")
    # draws: reproducible, inside the signal year, r + 1 <= last bar
    T = pd.DataFrame(dict(coin=["BTC"] * 3, dkey=["k"] * 3, sig_day=[cn.day[105], cn.day[110], cn.day[115]], side=[1, 1, -1],
                          k=[1.0, 2.0, 1.5], x=[110, 114, 120], e=[106, 111, 116], w=[1.0] * 3))
    defined = {("BTC", "k"): np.isfinite(atr)}
    Ra, XDa, rra = sl.control_draws(T, cd, defined, n_sets=5)
    Rb, XDb, rrb = sl.control_draws(T, cd, defined, n_sets=5)
    check((rra == rrb).all() and np.allclose(Ra, Rb), "seeds 1..N reproduce the same draws")
    check((rra >= 99).all() and (rra + 1 <= cn.last).all(), "draws on bars with ATR defined and r + 1 <= data end")
    want = sl.np.random.default_rng(1).integers(0, np.array([cn.last - 99] * 3))
    check((rra[0] == 99 + want).all(), "draw = eligible[default_rng(seed).integers(0, n_eligible)]")


# ================================================================ causality harness (§11 item 2) on synthetic data
def synthetic_coins(n=900, seed=11, cut_day=None):
    rng = np.random.default_rng(seed)
    out = {}
    for j, name in enumerate(("BTC", "DOGE", "ICX")):
        vol = 0.02 + 0.03 * (np.sin(np.arange(n) / 37.0 + j) > 0.6)
        r = rng.normal(0.0004, vol)
        for p in rng.integers(150, n - 20, 3):                       # pumps for the parabolic-short setup
            r[p:p + 4] += 0.15
        c = 100 * np.exp(np.cumsum(r))
        o = np.r_[c[0], c[:-1]] * np.exp(rng.normal(0, 0.003, n))
        h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, 0.012, n)))
        l = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, 0.012, n)))
        v = rng.uniform(500, 1500, n)
        q = v * c * 3000
        day = np.arange(sl.dnum("2021-03-01"), sl.dnum("2021-03-01") + n)
        f = pd.DataFrame(dict(ts=day[::2] * 86400 + 28800, rate=rng.normal(0.0001, 0.0003, len(day[::2]))))
        out[name] = sl.Coin(name, day, o, h, l, c, v, q, fund=f, cut_day=cut_day)
    return out


def test_causality(n_cuts=20):
    coins = synthetic_coins()
    lo = int(coins["BTC"].day[400])
    win = (lo, int(coins["BTC"].day[-2]))
    rng = np.random.default_rng(17)
    cuts = sorted(int(c) for c in rng.integers(lo + 10, int(coins["BTC"].day[-1]) - 3, n_cuts))
    t0 = time.time()
    errs = sl.causality_check(coins, lambda cut: synthetic_coins(cut_day=cut), cuts, win=win, verbose=False)
    full = 0
    for setup, cfg in sl.SETUPS.items():
        for p in cfg["params"]:
            sigs, _ = sl.all_signals(coins, setup, p)
            for (c, L), g in sigs.items():
                full += len(sl.simulate(coins[c], g, "N", cfg["modes"][-1], win))
    check(full > 300, f"the synthetic data must produce trades for the harness to mean anything ({full})")
    check(not errs, f"{len(errs)} causality differences, e.g. {errs[:5]}")
    print(f"    causality: 111 rules x 3 coins x {n_cuts} cuts, {full} N-variant trades, 0 differences ({time.time() - t0:.0f}s)")


def test_causality_harness_detects_lookahead():
    """mutation check: a signal that peeks one bar ahead must be caught by the harness"""
    orig = sl.make_sig

    def peeking(cn, setup, param, btc=None, L=None):
        g = orig(cn, setup, param, btc=btc, L=L)
        if setup == "S07":
            nxt = sl.lag(cn.C, -peek[0])                            # a close peek[0] bars ahead: look-ahead
            g.long = (nxt > cn.C) & np.isfinite(cn.get("atr_u"))
        return g
    sl.make_sig = peeking
    peek = [1]
    try:
        coins = synthetic_coins()
        lo = int(coins["BTC"].day[400])
        cuts = [lo + 25 * k for k in range(1, 11)]
        run = lambda: sl.causality_check(coins, lambda cut: synthetic_coins(cut_day=cut), cuts,
                                         rules_list=[("S07", "N3", "N", "LONG")], win=(lo, int(coins["BTC"].day[-2])),
                                         verbose=False)
        e1 = run()
        peek[0] = 2
        e2 = run()
    finally:
        sl.make_sig = orig
    check(any("signal differs" in e for e in e1), "the signal check must flag a one-bar look-ahead")
    check(any("signal differs" not in e for e in e2), "the trade check (§11 item 2) must flag a two-bar look-ahead")


def test_signals_all_setups_on_random_walk():
    coins = synthetic_coins()
    win = (int(coins["BTC"].day[0]), int(coins["BTC"].day[-1]))
    counts = {}
    for (s_, p, v, m) in sl.rules():
        sigs, _ = sl.all_signals(coins, s_, p)
        n = 0
        for (c, L), g in sigs.items():
            for t in sl.simulate(coins[c], g, v, m, win):
                check(t["D"] > 0 and coins[c].live[t["s"]] and t["e"] == t["s"] + 1, "D > 0, live signal bar, entry s + 1")
                check(t["x"] >= t["e"] and t["exit_type"] in ("stop", "trail", "target", "time", "signal", "bailout", "forced"),
                      "exit after entry, known exit type")
                check(abs(t["gross_R"] - t["fee_R"] + t["fund_R"] - t["R"]) < 1e-9, "R = gross - fees + funding")
                n += 1
        counts.setdefault(s_, 0)
        counts[s_] += n
    print("    trades per setup on the random walk (all 111 variants):", counts)
    check(len(sl.rules()) == 111, "111 rule variants (§9)")
    missing = [k for k, v in counts.items() if v == 0]
    check(not missing, f"setups without a single trade on the random walk: {missing}")


# ================================================================ synthetic end-to-end pipeline (opt-in)
def test_pipeline():
    tmp = tempfile.mkdtemp(prefix="swing17_synth_")
    sl.DATA = os.path.join(tmp, "data"); sl.OUT = os.path.join(tmp, "out"); sl.REG = tmp
    os.makedirs(os.path.join(sl.DATA, "bars")); os.makedirs(os.path.join(sl.DATA, "funding"))
    rng = np.random.default_rng(2)
    d0, d1 = sl.dnum("2017-08-17"), sl.DATA_END
    for c, *_ in sl.COINS:
        start = d0 if c in ("BTC", "ETH") else sl.dnum("2019-06-01")
        n = d1 - start + 1
        r = rng.normal(0.0003, 0.035, n)
        cc = 100 * np.exp(np.cumsum(r))
        o = np.r_[cc[0], cc[:-1]]
        h = np.maximum(o, cc) * np.exp(np.abs(rng.normal(0, 0.015, n)))
        l = np.minimum(o, cc) * np.exp(-np.abs(rng.normal(0, 0.015, n)))
        v = rng.uniform(1e5, 3e5, n)
        end = n if c not in ("LUNA", "WAVES", "SRM") else n - 900
        b = pd.DataFrame(dict(day=np.arange(start, start + n), open=o, high=h, low=l, close=cc, volume=np.r_[v[:end], np.zeros(n - end)],
                              quote_volume=v * cc, source="spot"))
        if c == "CVC":                                              # a 120-day delisting hole (I14), as CVC 2022-12..2023-05
            b = b[(b.day < sl.dnum("2022-12-10")) | (b.day > sl.dnum("2023-04-08"))]
        if c == "GTC":                                              # a 3-day gap: not a hole
            b = b[~b.day.isin([sl.dnum("2022-02-26"), sl.dnum("2022-02-27"), sl.dnum("2022-02-28")])]
        b.to_csv(os.path.join(sl.DATA, "bars", f"{c}.csv"), index=False)
        ts = np.arange(sl.dnum("2020-01-01"), d1 + 1) * 86400
        pd.DataFrame(dict(ts=ts, rate=rng.normal(0.0001, 0.0002, len(ts)))).to_csv(os.path.join(sl.DATA, "funding", f"{c}.csv"), index=False)
    cm = [dict(date=sl.dstr(d), btc_dom=50 + 5 * math.sin(i / 60)) for i, d in enumerate(range(sl.dnum("2018-01-02"), d1 + 2))]
    json.dump(cm, open(os.path.join(tmp, "cmc_global_daily.json"), "w"))
    sha = sl.regimes(None)
    meta = json.load(open(os.path.join(sl.DATA, "states_meta.json")))
    check(meta["states_sha256"] == sha and meta["code_sha256"] == sl.code_sha256(), "regimes records the code hash")
    sl.N_SETS = 30
    A = lambda h: type("A", (), dict(states_sha256=h))()
    pre = os.path.join(tmp, "prereg.md")
    open(pre, "w").write("Appendix (filled by commit 2, before any setup runs): `states.csv sha256 = ...`\n")
    keep_c, keep_e = sl.FROZEN_STATES_SHA256, os.environ.get("SWING_PREREG")
    os.environ["SWING_PREREG"] = pre
    try:
        for frozen, why in (("", "before commit 2 (constant empty)"), (sha, "prereg appendix still '...'")):
            sl.FROZEN_STATES_SHA256 = frozen
            try:
                sl.run(A(sha))
                raise AssertionError("run must refuse " + why)
            except SystemExit:
                pass
        open(pre, "w").write(f"Appendix (filled by commit 2, before any setup runs): `states.csv sha256 = {sha}`\n")
        sl.run(A(sha))
        sl.report(type("A", (), dict(commit1="c1", commit2="c2"))())
        try:
            sl.run(A("0" * 64))
            raise AssertionError("run must refuse a wrong states hash")
        except SystemExit:
            pass
    finally:
        sl.FROZEN_STATES_SHA256 = keep_c
        if keep_e is None:
            os.environ.pop("SWING_PREREG", None)
        else:
            os.environ["SWING_PREREG"] = keep_e
    C = pd.read_csv(os.path.join(sl.OUT, "cells.csv"))
    check(C.cell.nunique() == 111 * 8, f"cells: {C.cell.nunique()}")
    check(set(C[C.uni == "A"].verdict.dropna()) <= {"PASS", "WATCH", "FAIL"}, "verdicts")
    check({"cap_ok", "cap_trend_works", "cap_tv_works", "cap_states"} <= set(C.columns), "§7.3 cap columns in cells.csv")
    rm = json.load(open(os.path.join(sl.OUT, "run_meta.json")))
    check(rm["code_sha256"] == sl.code_sha256() and rm["frozen_states_sha256"] == sha, "run_meta ties the run to the code")
    holes = [h_ for h_ in rm["holes"] if h_["hole"]]
    check([h_["coin"] for h_ in holes] == ["CVC"] and any(h_["coin"] == "GTC" and not h_["hole"] for h_ in rm["holes"]),
          f"holes listed: {rm['holes']}")
    T = pd.read_csv(os.path.join(sl.OUT, "trades.csv"), low_memory=False)
    hc = T[T.hole == True]
    check(len(hc) > 0 and (hc.coin == "CVC").all() and (hc.exit_day_s == "2022-12-09").all() and (hc.exit_type == "forced").all(),
          "hole closes: CVC at 2022-12-09, forced")
    cv = T[(T.coin == "CVC")]
    check(not ((cv.entry_day_s > "2022-12-09") & (cv.sig_day_s <= "2022-12-09")).any(), "no CVC entry across the hole")
    rep = open(os.path.join(sl.OUT, "report.md")).read()
    check(sl.code_sha256() in rep and "I14" in rep and "delisting hole" in rep, "report: code hash, I-list, hole notes")
    print("    pipeline ok:", tmp)


QUICK = [test_indicators, test_burn_in_and_coin_cuts, test_s01_ratchet, test_gap_through_stop, test_s02_signal_exit,
         test_s03_partial, test_s04_target_and_same_bar, test_s05, test_s06, test_s07_bailout_and_forced,
         test_s08_funding_boundary, test_s09, test_s10_weekly_exit, test_s10_week_without_sunday,
         test_s03_undefined_or_clause, test_signal_implies_defined, test_stress_funding_cost_only, test_delisting_hole,
         test_one_position_and_both_mode, test_skip_when_D_not_positive, test_cost_scenarios, test_state_machine,
         test_era_bounds, test_metrics, test_regime_cap, test_freeze_guard, test_control_kernel,
         test_signals_all_setups_on_random_walk, test_causality_harness_detects_lookahead]


def main(argv):
    which = argv[1] if len(argv) > 1 else "all"
    tests = QUICK + ([test_causality_with_hole, test_causality] if which == "all" else [])
    if which == "pipeline":
        tests = [test_pipeline]
    bad = 0
    for t in tests:
        t0 = time.time()
        try:
            t()
            print(f"PASS {t.__name__} ({time.time() - t0:.1f}s)", flush=True)
        except Exception:
            bad += 1
            print(f"FAIL {t.__name__}", flush=True)
            traceback.print_exc()
    print(f"{len(tests) - bad}/{len(tests)} passed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
