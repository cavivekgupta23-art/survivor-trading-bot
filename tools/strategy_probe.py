"""Robustness probe for one strategy-lab variant (runs on the lab VM next to strategy_lab.py; read-only research).
By year, longs vs shorts, by coin (without the best 5 coins / best 10 trades), costs x2, funding, last 12 months,
neighbouring parameters, and random entries with the same exits (is the edge in the signal or only in the exit?).
    python strategy_probe.py "top30|tsmom|n=30|1d|both|stop2.0atr|trail|max120" [n=20 n=45 ...]"""
import sys
import numpy as np, pandas as pd
import strategy_lab as L

FUND_DAY = L.FUND_DAY      # the lab already charges this once; the probe adds it again as a stress test


def kv(s):
    return {k: float(v) if "." in v else int(v) for k, v in (x.split("=") for x in s.split(",") if x)}


def parse(vid):
    parts = vid.split("|")
    broad = parts[0] == "top30"
    parts = parts[1:] if broad else parts
    fam, p, tf = parts[0], kv(parts[1]), parts[2]
    if broad:
        side, stop, ex, mx = parts[3:7]
        return broad, fam, p, tf, side, float(stop[4:-3]), None if ex == "trail" else float(ex[3:-1]), int(mx[3:])
    return broad, fam, p, tf, "both", float(parts[3][4:-3]), float(parts[4][3:-1]), L.H


def trades(broad, fam, p, tf, side, s_atr, t_r, hm, members, cache, rand=None):
    fn = (L.BROAD if broad else L.FAM)[fam][2]
    rows = []
    for sym in (sorted({x for v in members.values() for x in v}) if broad else L.SYMS):
        if (sym, tf) not in cache:
            B = L.load(sym, tf, broad)
            if B is not None and broad:
                B["inU"] = L.in_universe(B, sym, members)
            cache[(sym, tf)] = B
        B = cache[(sym, tf)]
        if B is None:
            continue
        lg, sh = fn(B, **p)
        if broad:
            lg, sh = lg & B["inU"], sh & B["inU"]
        if side == "long":
            sh = np.zeros_like(sh)
        if rand is not None:                             # same number of entries, random bars (inside the universe)
            pool = np.flatnonzero(B["inU"] if broad else np.ones(len(lg), bool))
            pool = pool[pool >= L.WARM]
            k1, k2 = int(lg.sum()), int(sh.sum())
            lg, sh = np.zeros_like(lg), np.zeros_like(sh)
            if 0 < k1 + k2 <= len(pool):
                pick = rand.choice(pool, k1 + k2, replace=False)
                lg[pick[:k1]], sh[pick[k1:]] = True, True
        T, R, d = L.simulate(B, lg, sh, s_atr, t_r, hm, detail=True)
        if len(T):
            rows.append(pd.DataFrame({"sym": sym, "T": T, "R": R, **d}))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["sym", "T", "R", "exit_t", "side", "cost_r"])


def show(label, df):
    s = L.stats(df["T"].to_numpy(np.int64), df["R"].to_numpy(float))
    print(f"{label:34s} n {s['n']:5d}  mean {s['mean']:+.3f}R  PF {s['pf']:5.2f}  t {s['t']:5.2f}  sum {s['sum']:+7.1f}R", flush=True)
    return s


def main():
    vid, alts = sys.argv[1], sys.argv[2:]
    broad, fam, p, tf, side, s_atr, t_r, hm = parse(vid)
    members, cache = (L.universe() if broad else None), {}
    df = trades(broad, fam, p, tf, side, s_atr, t_r, hm, members, cache)
    print("==", vid)
    show("all", df)
    for y, g in df.groupby(pd.to_datetime(df["T"], unit="ms").dt.year):
        show(f"year {y}", g)
    show("longs", df[df.side > 0]), show("shorts", df[df.side < 0])
    by = df.groupby("sym").R.sum().sort_values(ascending=False)
    print("best coins: ", ", ".join(f"{k} {v:+.1f}R" for k, v in by.head(8).items()))
    print("worst coins:", ", ".join(f"{k} {v:+.1f}R" for k, v in by.tail(5).items()))
    print(f"coins traded {len(by)}, profitable {int((by > 0).sum())}")
    show("without the best 5 coins", df[~df.sym.isin(by.index[:5])])
    show("without the best 10 trades", df.drop(df.R.nlargest(10).index))
    show("BTC + ETH only", df[df.sym.isin(["BTCUSDT", "ETHUSDT"])])
    hold = (df.exit_t - df["T"]) / L.DAY
    print(f"hold days: median {hold.median():.1f}, mean {hold.mean():.1f}, max {hold.max():.0f}")
    fund = FUND_DAY * hold * df.cost_r / L.COST          # cost_r / COST = entry / stop distance
    show("costs x2", df.assign(R=df.R - df.cost_r))
    show("funding x2", df.assign(R=df.R - fund))
    show("costs x2 + funding x2", df.assign(R=df.R - df.cost_r - fund))
    show("last 365 days", df[df["T"] > df["T"].max() - 365 * L.DAY])
    mon = df.groupby(pd.to_datetime(df["T"], unit="ms").dt.to_period("M")).R.sum()
    print(f"months {len(mon)}, positive {int((mon > 0).sum())}, worst {mon.min():+.1f}R ({mon.idxmin()}), "
          f"best {mon.max():+.1f}R ({mon.idxmax()}), last 6: " + ", ".join(f"{v:+.1f}" for v in mon.tail(6)))
    for a in alts:
        show(f"neighbour {a}", trades(broad, fam, {**p, **kv(a)}, tf, side, s_atr, t_r, hm, members, cache))
    rnd = [show(f"random entries, seed {i}", trades(broad, fam, p, tf, side, s_atr, t_r, hm, members, cache,
                                                     rand=np.random.default_rng(i)))["mean"] for i in range(5)]
    print(f"random entries: mean {np.mean(rnd):+.3f}R (max {max(rnd):+.3f}R) vs the signal {df.R.mean():+.3f}R")


if __name__ == "__main__":
    main()
