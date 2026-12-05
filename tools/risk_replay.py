"""Risk replay: feed the recorded equity readings through the risk rules and report every halt they would have produced,
plus every reading that jumps more than 5% from its neighbours (the signature of a phantom number).

    python tools/risk_replay.py            last 24h (default)
    python tools/risk_replay.py 72         last 72h

Two rule sets are replayed side by side: RAW (the old behaviour: every reading moves the high-water mark and can halt)
and MEDIAN (the live behaviour since 2026-09-19: median of the last 5 readings, HWM rises at most 3% per tick).
Readings come from the per-tick log (`ticks`, every ~30 s) when present and from the 5-minute `equity` table otherwise.
Exit code 1 if the live rule set would have halted on data that the raw peak/trough do not justify, so it can gate deployments.
"""
import os, sys, json, time, sqlite3
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from engine import risk as R

DB = os.path.join(ROOT, "data", "journal_live.db")


def readings(hours):
    db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    since = int((time.time() - hours * 3600) * 1000)
    have_ticks = db.execute("SELECT name FROM sqlite_master WHERE name='ticks'").fetchone()
    rows = []
    if have_ticks:
        rows = db.execute("SELECT ts, equity FROM ticks WHERE ts>=? ORDER BY ts", (since,)).fetchall()
    src = "ticks (30 s)"
    if len(rows) < 20:
        rows = db.execute("SELECT ts, equity FROM equity WHERE ts>=? ORDER BY ts", (since,)).fetchall()
        src = "equity table (5 min)"
    return [(int(t), float(e)) for t, e in rows if e is not None], src


def replay(rows, median):
    cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8")).get("risk", {})
    rm = R.RiskState(R.params(cfg))
    halts = []
    for ts, eq in rows:
        if median:
            evs = rm.update_equity(eq)
        else:                                       # old behaviour: raw reading, unbounded HWM
            if eq > rm.hwm:
                rm.hwm = eq
            evs = []
            if rm.hwm > 0 and eq < rm.hwm * (1 - rm.p["max_drawdown_halt_pct"] / 100.0) and not rm.halted:
                rm.halted = True
                evs = [("halt", f"max drawdown from {rm.hwm:.2f}")]
        for kind, text in evs:
            if kind == "halt":
                halts.append((ts, eq, rm.hwm, text))
    return halts, rm.hwm


def main():
    hours = float(sys.argv[1]) if len(sys.argv) > 1 else 24
    rows, src = readings(hours)
    if len(rows) < 3:
        print("not enough readings"); return 0
    eqs = [e for _, e in rows]
    peak, trough = max(eqs), min(eqs)
    print(f"Risk replay: {len(rows)} readings from {src}, last {hours:g} h | peak {peak:.2f}  trough {trough:.2f}  real drawdown {100 * (1 - trough / peak):.1f}%")
    # suspicious readings: > 5% away from both neighbours
    sus = []
    for i in range(1, len(rows) - 1):
        a, b, c = rows[i - 1][1], rows[i][1], rows[i + 1][1]
        if abs(b / a - 1) > 0.05 and abs(b / c - 1) > 0.05:
            sus.append((rows[i][0], a, b, c))
    if sus:
        print(f"SUSPICIOUS single readings ({len(sus)}): ")
        for ts, a, b, c in sus[:10]:
            print(f"  {time.strftime('%m-%d %H:%M:%S', time.localtime(ts / 1000))}  {a:.2f} -> {b:.2f} -> {c:.2f}")
    else:
        print("no single-reading spikes (> 5% vs both neighbours)")
    bad = 0
    for label, med in (("RAW (old rule)", False), ("MEDIAN (live rule)", True)):
        halts, hwm = replay(rows, med)
        print(f"{label}: final HWM {hwm:.2f}, halts: {len(halts)}")
        for ts, eq, h, text in halts:
            justified = (1 - eq / peak) * 100 >= 25 * 0.95
            print(f"   {time.strftime('%m-%d %H:%M', time.localtime(ts / 1000))} equity {eq:.2f} vs HWM {h:.2f}  ->  {'JUSTIFIED' if justified else 'FALSE (real peak ' + format(peak, '.2f') + ')'}")
            if med and not justified:
                bad += 1
    print("RESULT:", "FAIL - the live rules would have halted on a phantom reading" if bad else "OK - no false halt in the live rules")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
