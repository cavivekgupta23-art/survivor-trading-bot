"""Synthetic tests for tools/recent_lab.py (prereg docs/research/2026-10-18_recent_regime_prereg.md, section 8.5).

No real trade file is read: every trade, variant and bar below is made up, and the module is imported with RECENT_DIR and
RECENT_RESEARCH pointing at fresh temp folders. Covered: window edges by exit time (an exit at D 23:59:59.999 counts at D,
one at D+1 00:00 does not), the (D - W, D] trailing window, fresh-start forward (an entry on D is not forward, one on D+1
is; full R at its own exit; forced source-end marks in, seam marks out; the source-end cut), forced rows out of the
selection, weights (n_eff, mean, PF, win %), n_min and the data-start coverage rule, T ties (t, then sum R, then
variant_id) and ceil(10%), random draws reproducible from the seeds, S / S_E / S_all on a hand-computed 3-date example,
the survivor rule and the luck-check permutation count, the success labels, the strategy-lab dump helpers (the simulate()
copy against strategy_lab.simulate, forced marks at DE, daily MTM summing to R), the freeze refusal, the blind-check hook
against the Panel path, the look-ahead mutations (including an injected leak that they must catch) and a synthetic
end-to-end run -> nulls -> report -> verify. Review fixes of 18 Oct (K16-K20): symbol lookup for executability, the full
states.csv hash, exits after SE, the short-list window at a near-current source's SE, forward-cut counts, the sign-flip
view (identical statistics on the original R; mean-zero deviations; clusters), the frozen luck check firing on
zero-skill data while the sign-flip null does not, persistent group-level random picks, and coverage by first trade.

    python test_recent_lab.py            all tests
    python test_recent_lab.py NAME ...   selected tests (function names without 'test_')
"""
import os, sys, json, math, shutil, atexit, tempfile, traceback, time, types
import numpy as np
import pandas as pd

os.environ["RECENT_DIR"] = tempfile.mkdtemp(prefix="recent_test_")          # never the real study folder
os.environ["RECENT_RESEARCH"] = tempfile.mkdtemp(prefix="recent_research_")
os.environ["RECENT_PAPER"] = os.environ["RECENT_TBPAPER"] = os.environ["RECENT_RESEARCH"]   # no forward trackers read
atexit.register(shutil.rmtree, os.environ["RECENT_DIR"], True)
atexit.register(shutil.rmtree, os.environ["RECENT_RESEARCH"], True)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import recent_lab as lab

DAY = lab.DAY
dn, ds = lab.dnum, lab.dstr


def ms(s):
    return int(pd.Timestamp(s, tz="UTC").value // 1_000_000)


def trades(rows):
    """rows: (variant, entry, exit, R[, w[, forced[, exit_type]]]) with entry/exit as 'YYYY-MM-DD HH:MM:SS.fff'."""
    out = []
    for r in rows:
        v, e, x, R = r[:4]
        w = r[4] if len(r) > 4 else 1.0
        f = r[5] if len(r) > 5 else False
        et = r[6] if len(r) > 6 else ("se_mark" if f else "")
        out.append(dict(variant_id=v, entry_ts=ms(e), exit_ts=ms(x), R=float(R), w=float(w), forced=bool(f), exit_type=et,
                        symbol="X", stop_pct=0.02, executable=np.nan))
    return pd.DataFrame(out)


def vm_of(ids, **kw):
    d = pd.DataFrame(dict(variant_id=list(ids)))
    d["source"] = kw.get("source", "SW")
    d["family"] = kw.get("family", [v.rsplit("|", 1)[0] for v in ids])
    d["group"] = list(ids)
    d["data_start"] = kw.get("data_start", "2022-01-01")
    d["se"] = kw.get("se", lab.DE)
    d["report_only"] = kw.get("report_only", False)
    return d


# ------------------------------------------------------------------------------------------------- dates and windows
def test_dates():
    assert [len(lab.decision_dates(W)) for W in (3, 6, 12)] == [53, 50, 44]
    assert all(ds(lab.decision_dates(W)[-1]) == "2026-08-14" for W in (3, 6, 12))
    assert ds(lab.decision_dates(3)[0]) == "2022-04-14" and ds(lab.decision_dates(12)[0]) == "2023-01-14"
    assert [len(lab.decision_dates(W)[::-2]) for W in (3, 6, 12)] == [27, 25, 22]
    assert sum(ds(d) >= lab.ERA_E_DATES_FROM for d in lab.decision_dates(3)) == 11
    assert ds(lab.add_months(dn("2026-08-31"), -6)) == "2026-02-28"
    de = dn(lab.DE)
    assert [ds(lab.add_months(de, -m) + 1) for m in (3, 6, 12)] == ["2026-07-15", "2026-04-15", "2025-10-15"]
    assert ds(lab.add_months(dn("2026-08-14"), 2)) == "2026-10-14"
    assert lab.k_top(20) == 2 and lab.k_top(21) == 3 and lab.k_top(30) == 3 and lab.k_top(1) == 1


def test_daily_t():
    x = np.array([[1.0, 0.0, -1.0, 2.0], [0.0, 0.0, 0.0, 0.0], [1.0, 1.0, 1.0, 1.0]])
    t = lab.tstat_rows(x)
    m, sd = 0.5, np.std([1, 0, -1, 2], ddof=1)
    assert abs(t[0] - m / sd * 2.0) < 1e-12 and t[1] == 0.0 and t[2] == 0.0


def test_window_edges_exit_time():
    D = dn("2026-08-14")
    tr = trades([("A", "2026-08-10", "2026-08-14 23:59:59.999", 1.0), ("A", "2026-08-10", "2026-08-15 00:00:00", 5.0),
                 ("A", "2026-05-01", "2026-05-14 23:59:59", 7.0), ("A", "2026-05-01", "2026-05-15 00:00:00", 3.0)])
    P = lab.Panel(tr, vm_of(["A"]))
    t3 = P.trailing(D, 3)
    assert ds(t3["first"]) == "2026-05-15"
    assert t3["sum"][0] == 4.0 and t3["n"][0] == 2                # 1 (D 23:59:59.999) + 3 (first day); not 5, not 7


def test_forward_fresh_start():
    D = dn("2026-06-14")
    tr = trades([("A", "2026-06-14 23:00:00", "2026-06-16", 9.0),          # entered on D: not forward
                 ("A", "2026-06-15 00:00:00", "2026-09-30", 2.0),          # entered D+1, exits after F(D): full R counts
                 ("A", "2026-08-14 12:00:00", "2026-08-20", -1.0),         # entered on the last day of F(D)
                 ("A", "2026-08-15 00:00:00", "2026-08-16", 4.0),          # after F(D)
                 ("A", "2026-07-01", "2026-10-14 23:59:59.999", 1.5, 1.0, True, "se_mark"),   # forced source-end mark: in
                 ("A", "2026-07-02", "2026-07-03", 8.0, 1.0, True, "seam_mark"),            # seam mark: out
                 ("B", "2026-06-20", "2026-06-21", 1.0), ("B", "2026-07-10", "2026-07-11", 3.0)])
    P = lab.Panel(tr, vm_of(["A", "B"], se=[lab.DE, "2026-07-05"]))
    fw = P.forward(D)
    assert fw["n"][0] == 3 and abs(fw["s"][0] - 2.5) < 1e-12 and abs(fw["f"][0] - 2.5 / 3) < 1e-12
    assert fw["n"][1] == 1 and fw["s"][1] == 1.0                    # B: F(D) cut at its SE (5 Jul)
    # a position open at D (entered D-1, exits D+1) is in neither the selection window nor the forward result
    P2 = lab.Panel(trades([("C", "2026-06-13 10:00", "2026-06-15 10:00", 6.0)]), vm_of(["C"]))
    assert P2.trailing(D, 3)["n"][0] == 0 and P2.trailing(D, 3)["sum"][0] == 0.0 and P2.forward(D)["n"][0] == 0
    assert P2.trailing(D + 1, 3)["sum"][0] == 6.0                   # it counts in the selection only once it has exited


def test_forced_out_of_selection_weights_partA():
    D = dn("2026-08-14")
    tr = trades([("A", "2026-07-01", "2026-07-02", 2.0, 0.5), ("A", "2026-07-03", "2026-07-04", -1.0, 1.0),
                 ("A", "2026-07-05", "2026-07-06", 10.0, 1.0, True, "se_mark")])
    P = lab.Panel(tr, vm_of(["A"]))
    t = P.trailing(D, 3)
    assert t["n_eff"][0] == 1.5 and t["sum"][0] == 0.0 and t["n"][0] == 2
    tr2 = trades([("A", "2026-07-20", "2026-07-21", 2.0, 0.5), ("A", "2026-07-22", "2026-07-23", -1.0, 1.0),
                  ("A", "2026-09-01", "2026-10-14 23:59:59.999", 4.0, 1.0, True, "se_mark"),
                  ("B", "2026-08-01", "2026-08-02", 1.0)])
    P2 = lab.Panel(tr2, vm_of(["A", "B"]))
    pa = lab.part_a(P2, 3)
    assert pa["n"][0] == 2 and pa["n_eff"][0] == 1.5 and pa["sum"][0] == 0.0 and pa["mean"][0] == 0.0
    assert pa["pf"][0] == 1.0 and abs(pa["win"][0] - 100 / 3) < 1e-9 and pa["open"][0] == 4.0
    assert pa["pf"][1] == 99.0 and pa["t_basis"][0] == "realised"


def test_eligibility_nmin_coverage():
    D = dn("2026-08-14")
    rows = [("A", f"2026-07-{d:02d}", f"2026-07-{d:02d} 12:00", 0.1) for d in range(1, 16)]          # 15 trades
    rows += [("B", f"2026-07-{d:02d}", f"2026-07-{d:02d} 12:00", 0.1, 0.99) for d in range(1, 16)]   # n_eff 14.85
    rows += [("C", f"2026-07-{d:02d}", f"2026-07-{d:02d} 12:00", 0.1) for d in range(1, 16)]         # data start too late
    P = lab.Panel(trades(rows), vm_of(["A", "B", "C"], data_start=["2022-01-01", "2022-01-01", "2026-05-16"]))
    e = P.eligible(D, 3, P.gating)
    assert list(e) == [True, False, False]
    P = lab.Panel(trades(rows), vm_of(["A", "B", "C"], data_start=["2022-01-01", "2022-01-01", "2026-05-15"]))
    assert list(P.eligible(D, 3, P.gating)) == [True, False, True]
    for W, nmin in ((6, 25), (12, 40)):                             # n_min 25 / 40 for the 6 / 12 month windows
        r2 = [("A", f"2026-0{3 + k // 28}-{1 + k % 28:02d}", f"2026-0{3 + k // 28}-{1 + k % 28:02d} 12:00", 0.1)
              for k in range(nmin)]
        r2 += [("B", e, x, R, 0.999) for (_, e, x, R) in r2]
        P = lab.Panel(trades(r2), vm_of(["A", "B"]))
        assert list(P.eligible(D, W, P.gating)) == [True, False], W


def test_T_ties_and_P():
    trl = dict(sum=np.array([1.0, 2.0, 2.0, -1.0, 3.0]), t=np.array([1.0, 1.0, 1.0, 0.5, 0.9]))
    elig = np.ones(5, bool)
    assert list(lab.select("P", trl, elig)) == [0, 1, 2, 4]
    trl2 = dict(sum=np.array([1.0, 2.0, 2.0] + [0.0] * 17), t=np.array([1.0, 1.0, 1.0] + [0.0] * 17))
    assert list(lab.select("T", trl2, np.ones(20, bool))) == [1, 2]            # t ties -> sum R -> variant order
    trl3 = dict(sum=np.array([5.0] * 3 + [0.0] * 18), t=np.array([2.0] * 3 + [0.0] * 18))
    assert list(lab.select("T", trl3, np.ones(21, bool))) == [0, 1, 2]


def hand_panel():
    """3 decision dates with hand-set forward results; 22 eligible variants each date."""
    rows, ids = [], [f"V{i:02d}" for i in range(22)]
    for i, v in enumerate(ids):
        for D in ("2024-06-14", "2025-06-14", "2026-08-14"):
            d0 = pd.Timestamp(D)
            for k in range(16):                                    # trailing: 16 trades in the month before D
                e = (d0 - pd.Timedelta(days=20 - k)).strftime("%Y-%m-%d")
                rows.append((v, e, e + " 06:00", (1.0 if i < 5 else -0.1) * (1 + 0.01 * i)))
        # forward: one trade per date window, values chosen by hand
    return rows, ids


def test_S_SE_Sall_hand_example():
    rows, ids = hand_panel()
    fwd = {"2024-06-14": {"V00": 1.0, "V01": 2.0, "V05": -1.0},
           "2025-06-14": {"V00": -0.5, "V06": 0.5},
           "2026-08-14": {"V02": 3.0, "V07": 1.0, "V08": -1.0}}
    for D, m in fwd.items():
        e = (pd.Timestamp(D) + pd.Timedelta(days=3)).strftime("%Y-%m-%d")
        for v, R in m.items():
            rows.append((v, e + " 01:00", e + " 02:00", R))
    tr = trades(rows)
    P = lab.Panel(tr, vm_of(ids))
    dates = [dn(x) for x in fwd]
    o, recs, _ = lab.wf_combo(P, "P", 3, P.gating, seed=None, n_draws=0, dates=dates)
    # P selects V00..V04 at every date (positive trailing). Forward means: date1 {V00 1, V01 2} -> 1.5;
    # date2 {V00 -0.5} -> -0.5; date3 {V02 3} -> 3.0. S = (1.5 - 0.5 + 3) / 3
    assert [r["S_D"] for r in recs] == [1.5, -0.5, 3.0] and abs(o["S"] - 4.0 / 3) < 1e-12
    # S_E: all 22 eligible: date1 (1+2-1)/3, date2 0/2, date3 (3+1-1)/3
    assert abs(o["S_E"] - (2 / 3 + 0.0 + 1.0) / 3) < 1e-12 and abs(o["S_all"] - o["S_E"]) < 1e-12
    assert abs(o["hit"] - 3 / 4) < 1e-12 and abs(o["hit_E"] - 5 / 8) < 1e-12
    assert abs(o["trade_pooled"] - (1 + 2 - 0.5 + 3) / 4) < 1e-12
    # random draws: reproducible from the seed; with k = |E| every draw equals S_E
    a1 = lab.random_draws([(1, np.arange(4), 2, np.array([1.0, np.nan, 3.0, -1.0]), np.zeros(4), np.array([1, 0, 1, 1]),
                            np.array(["a"] * 4), np.array(["a"] * 2))], 7, 50)
    a2 = lab.random_draws([(1, np.arange(4), 2, np.array([1.0, np.nan, 3.0, -1.0]), np.zeros(4), np.array([1, 0, 1, 1]),
                            np.array(["a"] * 4), np.array(["a"] * 2))], 7, 50)
    assert np.array_equal(a1["S_b"], a2["S_b"], equal_nan=True)
    full = lab.random_draws([(1, np.arange(4), 4, np.array([1.0, np.nan, 3.0, -1.0]), np.zeros(4), np.array([1, 0, 1, 1]),
                              np.array(["a"] * 4), np.array(["a"] * 4))], 7, 20)
    assert np.allclose(full["S_b"], 1.0)
    o2, _, _ = lab.wf_combo(P, "P", 3, P.gating, seed=lab.SEED_RULE + 3, n_draws=200, dates=dates)
    o3, _, _ = lab.wf_combo(P, "P", 3, P.gating, seed=lab.SEED_RULE + 3, n_draws=200, dates=dates)
    assert o2["q95"] == o3["q95"] and o2["p"] == o3["p"]


def test_survivor_rule_and_luck():
    rng = np.random.default_rng(3)
    ids = [f"V{i:02d}" for i in range(25)]
    rows = []
    dates = lab.decision_dates(3)[-8:]
    for i, v in enumerate(ids):
        for D in dates:
            d0 = pd.Timestamp(ds(D))
            for k in range(16):
                e = (d0 - pd.Timedelta(days=25 - k)).strftime("%Y-%m-%d")
                rows.append((v, e, e + " 06:00", 0.5 if i < 3 else -0.2))
            e = (d0 + pd.Timedelta(days=2 + i % 5)).strftime("%Y-%m-%d")
            for k in range(6):                                     # 6 forward trades: winners keep winning
                rows.append((v, e + f" 0{k}:00", e + f" 0{k}:30", 1.0 if i < 3 else rng.normal(-0.1, 0.5)))
    tr = trades(rows)
    P = lab.Panel(tr, vm_of(ids))
    o, recs, _ = lab.wf_combo(P, "P", 3, P.gating, seed=None, n_draws=0, dates=dates)
    pa = lab.part_a(P, 3)
    so = lab.survivors(P, 3, pa, recs, recs[-1], rng_seed=lab.SEED_LUCK + 3, n_perm=200)
    assert so["survivors"] == 3 and list(so["surv_idx"]) == [0, 1, 2]
    assert so["luck_null_mean"] < 1.0 and so["luck_p"] < 0.05
    so2 = lab.survivors(P, 3, pa, recs, recs[-1], rng_seed=lab.SEED_LUCK + 3, n_perm=200)
    assert so2["luck_null_mean"] == so["luck_null_mean"]
    # fewer than 6 selected dates -> no survivor
    o, recs5, _ = lab.wf_combo(P, "P", 3, P.gating, seed=None, n_draws=0, dates=dates[-5:])
    assert lab.survivors(P, 3, pa, recs5, recs5[-1])["survivors"] == 0


def test_labels():
    o = dict(S=0.2, S_E=0.1, S_all=0.05, q95=0.15, S_Dstar=0.1, p=0.001)
    rob = dict(nonoverlap_excess=0.1, eraE_excess=0.05)
    assert lab.label_combo(o, rob) == ("robust", True)
    assert lab.label_combo(dict(o, p=0.01), rob)[0] == "weak"
    assert lab.label_combo(dict(o, S_Dstar=-0.1), rob)[0] == "does not work"
    assert lab.label_combo(dict(o, q95=0.25), rob)[0] == "does not work"
    assert lab.label_combo(o, dict(rob, eraE_excess=-0.01))[0] == "weak"


# ------------------------------------------------------------------------------------------------- review fixes (18 Oct)
def test_exchange_min_symbols():
    """F3 / K18: SW's bare coin names find their USDT perp; unknown symbols fall back to 5 USDT and are counted."""
    xinfo = {"BTCUSDT": 50.0, "ETHUSDT": 20.0, "1000PEPEUSDT": 5.0}
    assert lab.exchange_min("BTC", xinfo) == (50.0, True) and lab.exchange_min("BTCUSDT", xinfo) == (50.0, True)
    assert lab.exchange_min("ETH", xinfo) == (20.0, True) and lab.exchange_min("PEPE", xinfo) == (5.0, True)
    assert lab.exchange_min("LUNA", xinfo) == (5.0, False) and lab.exchange_min("BNB/ADA", xinfo) == (5.0, False)
    P = types.SimpleNamespace(source=np.array(["SW", "SL", "SW"]))
    out = []
    for vi, sym in ((0, "BTC"), (1, "BTCUSDT"), (2, "LUNA")):
        tw = pd.DataFrame(dict(vi=[vi] * 5, symbol=[sym] * 5, stop_pct=[0.04] * 5, executable=[np.nan] * 5))
        out.append(lab.executable(P, tw, vi, xinfo))
    assert out[0][0] is False and out[1][0] is False, out                # 1.75 / 0.04 = 43.75 < 50 for both now
    assert out[2][0] is True and "not in exchangeInfo" in out[2][1], out  # unknown: 5 USDT, counted in the note


def test_states_full_hash():
    """F8: states.csv must match the full frozen sha256, not only its first 8 hex characters."""
    p = os.path.join(lab.RESEARCH, "swing17", "out", "states.csv")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    pd.DataFrame(dict(date=["2026-10-14"], era="E", trend="UP", vol="LOW", dom="BTC")).to_csv(p, index=False)
    sha, saved = lab.sha256_file(p), lab.STATES_SHA256
    try:
        lab.STATES_SHA256 = sha[:8] + ("0" if sha[8] != "0" else "1") + sha[9:]   # same 8-char prefix, other hash
        try:
            lab.states_frame()
            raise RuntimeError("a hash with the right prefix but a different body was accepted")
        except AssertionError:
            pass
        lab.STATES_SHA256 = sha
        s, got = lab.states_frame()
        assert got == sha and len(s) == 1
    finally:
        lab.STATES_SHA256 = saved


def near_current_panel():
    """A near-current variant (SE 30 Sep) with trades 1 Jul .. 30 Sep plus a real exit on 5 Oct, and 21 core variants."""
    rows, ids = [], [f"SL:v{i:02d}" for i in range(21)] + ["HTF:a"]
    for v in ids:
        for d in pd.date_range("2026-04-01", "2026-09-30", freq="4D"):
            e = d.strftime("%Y-%m-%d")
            rows.append((v, e + " 01:00", e + " 05:00", 0.3 if v == "HTF:a" else -0.2))
    for d in pd.date_range("2026-08-16", "2026-09-29", freq="3D"):       # forward trades after D* for everyone
        e = d.strftime("%Y-%m-%d")
        for v in ids:
            rows.append((v, e + " 06:00", e + " 07:00", 0.1))
    rows.append(("HTF:a", "2026-09-30 20:00", "2026-10-05 10:00", 2.0))   # entered by SE, exits after SE
    tr = trades(rows)
    vm = vm_of(ids, source=["SL"] * 21 + ["HTF"], se=[lab.DE] * 21 + ["2026-09-30"],
               data_start=["2022-01-01"] * 21 + ["2024-10-01"])
    vm["group"] = ids
    return tr, vm


def test_near_current_after_se_shortlist_and_cut():
    """F7 (K16, K17) and F4 (K19): exits after SE are shown; the short-list window of a near-current source ends at its
    SE; wf_byD counts the variants whose F(D) is cut at SE."""
    tr, vm = near_current_panel()
    P = lab.Panel(tr, vm)
    n, s = lab.after_se(P)
    h = list(P.vids).index("HTF:a")
    assert n[h] == 1 and s[h] == 2.0 and n[np.arange(P.nv) != h].sum() == 0
    trl = lab.trailing_at_se(P, 3)
    assert ds(trl["first"][h]) == "2026-07-01" and ds(trl["end"][h]) == "2026-09-30"
    c0 = list(P.vids).index("SL:v00")
    assert ds(trl["first"][c0]) == "2026-07-15" and ds(trl["end"][c0]) == lab.DE
    at_de = P.trailing(dn(lab.DE), 3)
    assert trl["n"][h] > at_de["n"][h]                                    # (DE - 3m, DE] misses 1-14 Jul for HTF
    pa = {"eraE": lab.part_a(P, era=True)}
    tr2 = tr.assign(symbol="BTCUSDT")
    c = lab.build_shortlist(P, tr2, "P3", pa, {"BTCUSDT": 5.0}, 0.01)
    assert [x["variant_id"] for x in c] == ["HTF:a"] and c[0]["window"] == "2026-07-01 .. 2026-09-30", c
    assert c[0]["shortlisted"] and np.isfinite(c[0]["eraE_sum"])
    o, recs, _ = lab.wf_combo(P, "P", 3, P.gating, seed=None, n_draws=0, dates=[dn(lab.DSTAR)])
    r = recs[0]
    assert r["cut_elig"] == 1 and r["cut_sel"] == 1 and not r["skipped"]  # HTF's F(D*) ends at 30 Sep, not 14 Oct


def zero_skill(seed, nv=150, rate=0.4):
    """iid mean-zero trades (no edge, no persistence), as in the review probes."""
    rng = np.random.default_rng(seed)
    d0, d1 = dn("2022-01-01"), lab.DE_END_MS // DAY - 1
    parts = []
    for i in range(nv):
        k = rng.poisson(rate * (d1 - d0 + 1))
        ent = np.sort(rng.integers(d0 * DAY, (d1 + 1) * DAY, k))
        ext = ent + rng.integers(3_600_000, 6 * DAY, k)
        m = ext < lab.DE_END_MS
        R = rng.standard_t(4, k) * rng.uniform(0.5, 2.0)
        parts.append(pd.DataFrame(dict(variant_id=f"SW:f{i % 8}|g{i // 3:03d}|v{i:03d}", entry_ts=ent[m], exit_ts=ext[m],
                                       R=R[m])))
    tr = pd.concat(parts, ignore_index=True)
    tr["w"], tr["forced"], tr["exit_type"] = 1.0, False, ""
    ids = sorted(tr.variant_id.unique())
    vm = pd.DataFrame(dict(variant_id=ids, source="SW", family=[v.split("|")[0] for v in ids],
                           group=[v.rsplit("|", 1)[0] for v in ids], data_start="2022-01-01", se=lab.DE, report_only=False))
    return tr, vm


def test_signflip_view_and_setup():
    """K20: with_R(R) on the original R reproduces every statistic; the deviations have mean zero per variant; the day
    unit gives one cluster per entry day, the group unit splits them by signal group."""
    tr, vm = zero_skill(1, nv=60)
    P = lab.Panel(tr, vm, keep_rows=True)
    a, b = lab.null_stats(P), lab.null_stats(P.with_R(tr.R.to_numpy()))
    assert set(a) == set(b) and all(a[k] == b[k] or (a[k] != a[k] and b[k] != b[k]) for k in a), (a, b)
    o, _, _ = lab.wf_combo(P, "T", 6, P.gating, seed=None, n_draws=0)
    assert abs(a["T6"] - (o["S"] - o["S_E"])) < 1e-12
    dev, inv, nk = lab.signflip_setup(P, "day")
    vc = pd.Categorical(tr.variant_id).codes
    assert np.abs(pd.Series(dev).groupby(vc).mean().to_numpy()).max() < 1e-12
    ed = tr.entry_ts.to_numpy() // DAY
    assert nk == len(np.unique(ed)) and all(len(np.unique(inv[ed == d])) == 1 for d in np.unique(ed)[:50])
    _, inv_g, nk_g = lab.signflip_setup(P, "group")
    assert nk_g > nk
    s = np.random.default_rng(0).choice([-1.0, 1.0], nk)
    Rs = s[inv] * dev
    assert np.allclose(np.abs(Rs), np.abs(dev)) and abs(np.mean(Rs)) < 0.1


def test_luck_check_anticonservative_signflip_calibrated():
    """F1 regression: on zero-skill data the frozen luck check flags survivors (p <= 0.05) while the sign-flip null
    (K20 a, unit day) does not (seed fixed; the review probes repeat this over many seeds)."""
    tr, vm = zero_skill(4)
    P = lab.Panel(tr, vm, keep_rows=True)
    W = 3
    o, recs, _ = lab.wf_combo(P, "P", W, P.gating, seed=None, n_draws=0)
    pa = lab.part_a(P, W)
    d_rec = next(r for r in recs if r["D"] == lab.DSTAR)
    so = lab.survivors(P, W, pa, recs, d_rec, rng_seed=lab.SEED_LUCK + W, n_perm=200)
    obs = {"surv3": so["survivors"]}
    nl = lab.signflip_null(P, "day", 40, lab.SEED_NULL["day"], dict(lab.null_stats(P)), log_every=1000)
    assert nl["surv3"]["obs"] == obs["surv3"]
    print(f"    frozen luck: obs {so['survivors']} null mean {so['luck_null_mean']:.1f} p {so['luck_p']:.3f}; "
          f"sign-flip: null mean {nl['surv3']['null_mean']:.1f} p {nl['surv3']['p']:.3f}")
    assert so["luck_p"] <= 0.05 and so["survivors"] > so["luck_null_q95"]
    assert nl["surv3"]["p"] > 0.05


def test_persistent_draws_pick_whole_groups():
    """K20 (b): one random score per signal group per draw, the same picks at every date."""
    groups = np.repeat([f"g{i}" for i in range(5)], 4)                   # 5 groups x 4 sibling variants
    f = np.repeat(np.arange(5, dtype=float), 4)                           # f_v = its group index
    fw = dict(f=f, n=np.ones(20))
    P = types.SimpleNamespace(group=groups, nv=20, forward=lambda d: fw)
    recs = [dict(D=f"d{j}", d=j, skipped=False, S_D=0.0, E=np.arange(20), k=4) for j in range(6)]
    Sb = lab.persistent_draws(P, recs, 11, n_draws=200)
    assert np.allclose(Sb, np.round(Sb)) and len(set(Sb)) == 5          # one whole group, the same at every date
    assert np.array_equal(Sb, lab.persistent_draws(P, recs, 11, n_draws=200))


def test_first_entry_start():
    """K20 (c), review F6: data start = max(listed start, first entry); eligibility on a W = 6 date changes."""
    rows = [("A", f"2022-{m:02d}-{d:02d}", f"2022-{m:02d}-{d:02d} 12:00", 0.1) for m in (8, 9, 10) for d in range(1, 29, 2)]
    rows += [("B", f"2022-{m:02d}-{d:02d}", f"2022-{m:02d}-{d:02d} 12:00", 0.1) for m in range(4, 11) for d in range(1, 29, 6)]
    P = lab.Panel(trades(rows), vm_of(["A", "B"]), keep_rows=True)
    D = dn("2022-10-14")
    assert list(P.eligible(D, 6, P.gating)) == [True, True]
    fe = lab.first_entry_start(P)
    assert ds(fe[0]) == "2022-08-01" and ds(fe[1]) == "2022-04-01"
    Pc = P.with_start(fe)
    assert list(Pc.eligible(D, 6, Pc.gating)) == [False, True] and list(P.eligible(D, 6, P.gating)) == [True, True]


# ------------------------------------------------------------------------------------------------- strategy-lab dump
def sl_module():
    try:
        return lab.sl_import()[0]
    except Exception:
        sys.dont_write_bytecode = True
        import strategy_lab as L                                    # the repo copy (same backtest code)
        return L


def test_sim_open_equals_simulate():
    L = sl_module()
    rng = np.random.default_rng(11)
    n = 900
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, n)))
    o = np.r_[c[0], c[:-1]]
    h, l = np.maximum(o, c) * (1 + rng.random(n) * 0.01), np.minimum(o, c) * (1 - rng.random(n) * 0.01)
    B = dict(o=o, h=h, l=l, c=c, v=np.ones(n), t=np.arange(n, dtype=np.int64) * 3_600_000)
    pc = np.r_[np.nan, c[:-1]]
    tr_ = np.fmax(h - l, np.fmax(abs(h - pc), abs(l - pc)))
    B["atr"] = pd.Series(tr_).rolling(14).mean().to_numpy()
    lg, sh = rng.random(n) < 0.05, rng.random(n) < 0.05
    for s_atr, t_r, hm in ((1.0, 1.5, 48), (2.0, 3.0, 48), (2.0, None, 120), (3.0, None, 120)):
        T, R = L.simulate(B, lg, sh, s_atr, t_r, hm)
        sim = lab.sim_open(L, B, lg, sh, s_atr, t_r, hm)
        fin = np.isfinite(sim["r"])
        assert np.array_equal(B["t"][sim["idx"][fin] + 1], T) and np.array_equal(sim["r"][fin], R)
        assert (~fin).sum() >= 0 and (sim["xb"][~fin] >= n).all()    # open trades only beyond the data
    rows, nd = lab.sl_trade_rows(L, B, "1h", lab.sim_open(L, B, lg, sh, 2.0, None, 120), de_end=int(B["t"][600]))
    assert nd == 0 and (rows["entry_ts"] < B["t"][600]).all() and (rows["exit_ts"] < B["t"][600]).all()
    f = rows["forced"]
    if f.any():                                                       # the DE mark at the close of bar 599
        i = np.flatnonzero(f)[0]
        e, d, s = rows["e"][i], rows["d"][i], rows["side"][i]
        ent_bar = int((rows["entry_ts"][i] - B["t"][0]) // 3_600_000)
        held = 599 - (ent_bar - 1)
        want = s * (c[599] - e) / d - rows["cost_r"][i] - L.FUND_DAY * held / 24 * e / d
        assert abs(rows["R"][i] - want) < 1e-12 and rows["exit_ts"][i] == B["t"][599] + 3_600_000 - 1
    d0, dc = lab.day_closes(B, "1h")
    dd, M = lab.sl_mtm(rows, d0, dc, int(B["t"][599] // DAY))
    assert abs(M.sum() - rows["R"].sum()) < 1e-9


def test_sl_trade_rows_dead_coin():
    L = sl_module()
    n = 400
    B = dict(o=np.full(n, 100.0), h=np.full(n, 100.5), l=np.full(n, 99.5), c=np.full(n, 100.0), v=np.ones(n),
             t=np.arange(n, dtype=np.int64) * 3_600_000, atr=np.full(n, 1.0))
    lg = np.zeros(n, bool)
    lg[n - 5] = True                                                  # still open at the coin's last bar
    sim = lab.sim_open(L, B, lg, np.zeros(n, bool), 2.0, 1.5, 48)
    rows, nd = lab.sl_trade_rows(L, B, "1h", sim, de_end=int(B["t"][-1] + 10 * 3_600_000))
    assert nd == 1 and len(rows["R"]) == 0                            # K5: dropped, as strategy_lab drops it
    rows, nd = lab.sl_trade_rows(L, B, "1h", sim, de_end=int(B["t"][-1] + 3_600_000))
    assert nd == 0 and rows["forced"].all()                           # coin alive at DE: marked


def test_group_and_frames():
    assert lab.group_of("ema_cross|f=50,s=200|4h|stop2.0atr|tgt1.5R".split("|")) == "ema_cross|f=50,s=200|4h"
    assert lab.group_of("xsrev|k=6,m=5|4h|both|stop2.0atr|time|max6".split("|")) == "xsrev|k=6,m=5|4h|both"
    assert lab.group_of("B01|LA|T1|all|S1".split("|")) == "B01|LA|T1|all"
    assert lab.group_of("htf60|k3|T2|M1.0|lvl|S0.5|rr1.5".split("|")) == "htf60|k3|T2|M1.0|lvl"
    assert lab.group_of("PB_ema20_stop1.5_T2".split("_"), "_") == "PB_ema20"
    assert lab.group_of("pairs|core6|1h|lb5d|k2.0|stop1.5sd|exitz0|max5d".split("|")) == "pairs|core6|1h|lb5d|k2.0"
    assert lab.group_of("maker|thu|entry=maker,off=0.1atr,win=60m|exit=maker,win=15m".split("|")) == \
        "maker|thu|entry=maker,off=0.1atr,win=60m|exit=maker,win=15m"            # 'exit=..,..' keeps (no stop token)
    a = lab.frame(2, variant_id=np.array(["x", "y"]), source="SL", family="f", group="g", entry_ts=[1, 2], exit_ts=[3, 4], R=[1, 2])
    b = lab.frame(1, variant_id=np.array(["z"]), source="SW", family="f2", group="g2", entry_ts=[5], exit_ts=[6], R=[3])
    c = lab.concat_frames([a, b])
    assert list(c.variant_id.astype(str)) == ["x", "y", "z"] and isinstance(c.variant_id.dtype, pd.CategoricalDtype)
    assert c.side.dtype == np.int8 and c.forced.dtype == bool
    r = lab.recode(pd.Categorical(["b", "a", "b"]), lambda x: "P:" + x)
    assert list(r.astype(str)) == ["P:b", "P:a", "P:b"]


def test_freeze_refusal():
    saved = lab.FROZEN_MANIFEST_SHA256
    os.makedirs(lab.DATA, exist_ok=True)
    lab.jdump(dict(files={}), os.path.join(lab.DATA, "manifest.json"))
    try:
        lab.FROZEN_MANIFEST_SHA256 = None
        try:
            lab.check_freeze()
            raise AssertionError("no refusal without a frozen hash")
        except SystemExit as e:
            assert "REFUSED" in str(e)
        lab.FROZEN_MANIFEST_SHA256 = "0" * 64
        try:
            lab.check_freeze()
            raise AssertionError("no refusal on a hash mismatch")
        except SystemExit as e:
            assert "REFUSED" in str(e)
        lab.FROZEN_MANIFEST_SHA256 = lab.sha256_file(os.path.join(lab.DATA, "manifest.json"))
        try:
            lab.check_freeze()                                         # the prereg cannot hold this test manifest's hash
            raise AssertionError("no refusal: the prereg Appendix A does not hold this hash")
        except SystemExit as e:
            assert "REFUSED" in str(e) and ("prereg" in str(e)), str(e)
    finally:
        lab.FROZEN_MANIFEST_SHA256 = saved


# ------------------------------------------------------------------------------------------------- synthetic pipeline
def synth(seed=5, nv=48):
    rng = np.random.default_rng(seed)
    ids, rows, src = [], [], []
    days = pd.date_range("2022-01-01", lab.DE, freq="D")
    for i in range(nv):
        source = "SW" if i < 30 else "SL" if i < 40 else "FRR" if i < 45 else "UNL"
        v = f"{source}:fam{i % 4}|v{i:02d}|stop{i % 2}"
        ids.append(v)
        src.append(source)
        edge = 0.15 if i % 7 == 0 else 0.0
        se = {"FRR": "2026-10-06", "UNL": "2026-10-09"}.get(source, lab.DE)
        pick = np.sort(rng.choice(len(days), 500, replace=False))
        for k in pick:
            e = days[k] + pd.Timedelta(hours=int(rng.integers(0, 23)))
            x = e + pd.Timedelta(hours=int(rng.integers(1, 96)))
            if x.normalize() > pd.Timestamp(se):
                continue
            rows.append((v, str(e), str(x), rng.normal(edge, 1.0), 1.0 if source != "SW" or i % 3 else 0.5))
    tr = trades(rows)
    vm = vm_of(ids, source=src, family=[v.split("|")[0] for v in ids],
               se=[{"FRR": "2026-10-06", "UNL": "2026-10-09"}.get(s, lab.DE) for s in src],
               report_only=[s == "UNL" for s in src],
               data_start=["2024-10-01" if s == "FRR" else "2022-01-01" for s in src])
    tr = tr.merge(vm[["variant_id", "source", "family", "group"]], on="variant_id")
    return tr, vm


def test_blind_check_matches_panel():
    tr, vm = synth()
    P = lab.Panel(tr, vm)
    for rule, W, D in (("P", 3, dn("2024-03-14")), ("T", 6, dn("2026-08-14")), ("T", 12, dn("2025-05-14"))):
        b = lab.blind_check(tr, vm, D, W, rule)
        o, recs, _ = lab.wf_combo(P, rule, W, P.gating, seed=None, n_draws=0, dates=[D])
        r = recs[0]
        assert b is not None and not r["skipped"]
        assert sorted(P.vids[r["sel"]]) == b["sel"], (rule, W)
        for k in ("S_D", "SE_D", "SA_D"):
            assert abs(b[k] - r[k]) < 1e-9, (k, b[k], r[k])


def test_mutation_catches_leak():
    tr, vm = synth(seed=8)
    P = lab.Panel(tr, vm)
    D = dn("2025-06-14")
    xd = tr.exit_ts.to_numpy() // DAY
    P1 = lab.Panel(tr, vm, R=np.where(xd > D, -tr.R.to_numpy(), tr.R.to_numpy()))
    s0 = lab.select("T", P.trailing(D, 6), P.eligible(D, 6, P.gating))
    s1 = lab.select("T", P1.trailing(D, 6), P1.eligible(D, 6, P1.gating))
    assert np.array_equal(s0, s1)                                     # honest selection: unchanged

    def leaky(Pp):                                                    # a 30-day look-ahead bug must be visible
        a, b = Pp.rel(lab.add_months(D, -6) + 1), Pp.rel(D) + 30
        trl = dict(sum=Pp.XR[:, a:b + 1].sum(1), t=lab.tstat_rows(Pp.XR[:, a:b + 1]))
        return lab.select("T", trl, Pp.eligible(D, 6, Pp.gating))
    assert not np.array_equal(leaky(P), leaky(P1))
    ed = tr.entry_ts.to_numpy() // DAY
    P2 = lab.Panel(tr, vm, R=np.where(ed <= D, -tr.R.to_numpy(), tr.R.to_numpy()))
    assert np.allclose(np.nan_to_num(P.forward(D)["f"]), np.nan_to_num(P2.forward(D)["f"]))


def test_end_to_end_run_report_verify():
    tr, vm = synth(seed=13)
    P = lab.Panel(tr, vm, keep_rows=True)
    os.makedirs(lab.DATA, exist_ok=True)
    lab.jdump(dict(sources=dict(SL=dict(gate_pass=True, gate_variants=25, snapshot_report_run_utc="x",
                                        dropped_open_at_dead_coin_end=111),
                                SW=dict(remarked_at_de_close=dict(real_exits_on_15oct=53, forced_marks_15oct=207)),
                                SAT={"sl-x": dict(included=True, reproduced_at_X="y",
                                                  de=dict(entered_by_de_exit_after_de_dropped=582))}, TB=dict(pairs={}))),
              os.path.join(lab.DATA, "manifest.json"))
    res = lab.cmd_run(types.SimpleNamespace(), P=P, tr=tr, frozen=False, n_draws=60)
    assert set(res["combos"]) == {"P3", "P6", "P12", "T3", "T6", "T12"}
    for n, o in res["combos"].items():
        assert o["label"] in ("robust", "weak", "does not work") and 0 < o["p"] <= 1
        assert o["robustness"]["nonoverlap_dates"] <= len(lab.decision_dates(int(n[1:])))
    for f in ("literal.csv", "wf_rules.csv", "wf_byD.csv", "latest_selected.csv", "survivors.csv", "family.csv",
              "candidates.csv", "regime.csv", "results.json"):
        assert os.path.exists(os.path.join(lab.OUT, f)), f
    lit = pd.read_csv(os.path.join(lab.OUT, "literal.csv"))
    assert len(lit) == len(vm) and (lit[lit.source == "FRR"].se == "2026-10-06").all()
    assert {"after_se_n", "after_se_sum"} <= set(lit.columns)                       # K17
    byd = pd.read_csv(os.path.join(lab.OUT, "wf_byD.csv"))
    assert {"cut_sel", "cut_elig"} <= set(byd.columns)                              # K19
    assert (byd[(byd.D == lab.DSTAR) & ~byd.skipped.astype(bool)].cut_elig > 0).all()   # FRR's F(D*) is cut at 6 Oct
    lab.cmd_report(types.SimpleNamespace())
    rep = open(os.path.join(lab.OUT, "report.md"), encoding="utf-8").read()
    assert "nulls.json is missing" in rep and "anti-conservative" in rep
    nl = lab.cmd_nulls(types.SimpleNamespace(), P=P, reps=6, n_draws=30)                # K20 (exploratory)
    assert nl["observed_vs_results_max_abs_diff"] < 1e-9
    for unit in ("day", "group"):
        assert all(0 < nl[f"signflip_{unit}"][k]["p"] <= 1 for k in ("P3", "T12", "surv6"))
    assert set(nl["persistent_random"]) == set(res["combos"]) and set(nl["coverage_first_trade"]) == set(res["combos"])
    lab.cmd_report(types.SimpleNamespace())
    rep = open(os.path.join(lab.OUT, "report.md"), encoding="utf-8").read()
    for s in ("Exploratory checks (K20", "works, calibrated reading", "S_E(D*)", "at least 582", "K5: the SL dump drops 111",
              "K8: the swing study's 53 real exits", "How to read the frozen labels", "Dates whose F(D) is cut"):
        assert s in rep, s
    assert "nulls.json is missing" not in rep
    out = lab.cmd_verify(types.SimpleNamespace(quick=True, draws=40), P=P, tr=tr, vm=vm)
    assert out["blind_pass"] and out["mutation"]["pass_"], (out["blind"], out["mutation"])


# -------------------------------------------------------------------------------------------------
def main(names):
    tests = [(k[5:], v) for k, v in globals().items() if k.startswith("test_") and callable(v)]
    if names:
        tests = [t for t in tests if t[0] in names]
    ok = 0
    for name, fn in tests:
        t0 = time.time()
        try:
            fn()
            ok += 1
            print(f"PASS {name} ({time.time() - t0:.1f}s)", flush=True)
        except Exception:
            print(f"FAIL {name}", flush=True)
            traceback.print_exc()
    print(f"{ok}/{len(tests)} passed", flush=True)
    return ok == len(tests)


if __name__ == "__main__":
    sys.exit(0 if main(sys.argv[1:]) else 1)
