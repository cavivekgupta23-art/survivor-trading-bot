"""SQLite journal: positions, trades, events, equity snapshots, key/value."""
import sqlite3, json, os, time, threading
from .util import DATA_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS positions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  symbol TEXT, side TEXT, venue TEXT, qty REAL, entry REAL, stop REAL, initial_stop REAL, extreme REAL,
  opened_at INTEGER, stop_order_id TEXT, strategy TEXT, reason TEXT, status TEXT DEFAULT 'open',
  exit REAL, exit_at INTEGER, pnl REAL, fees REAL DEFAULT 0, risk_usdt REAL, why_closed TEXT, notional REAL
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, kind TEXT, text TEXT, data TEXT
);
CREATE TABLE IF NOT EXISTS equity (
  ts INTEGER PRIMARY KEY, equity REAL, spot REAL, earn REAL, futures REAL, holdings REAL
);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT, kind TEXT, title TEXT, url TEXT, fit TEXT, reward TEXT, deadline TEXT,
  steps TEXT, note TEXT, why TEXT, status TEXT DEFAULT 'pending', created_at INTEGER, updated_at INTEGER
);
CREATE TABLE IF NOT EXISTS button (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, seconds REAL, resets INTEGER, max_gap REAL, gaps TEXT, min_timer REAL, attempts INTEGER, samples INTEGER
);
CREATE TABLE IF NOT EXISTS posts (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER, kind TEXT, text TEXT, link TEXT, post_id TEXT
);
CREATE TABLE IF NOT EXISTS shadow (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  strategy TEXT, symbol TEXT, side TEXT, qty REAL, entry REAL, stop REAL, target REAL, expires_at INTEGER, extreme REAL,
  opened_at INTEGER, reason TEXT, risk_usdt REAL, notional REAL, status TEXT DEFAULT 'open',
  exit REAL, exit_at INTEGER, pnl REAL, r REAL, why_closed TEXT
);
"""


class Store:
    def __init__(self, path=None):
        self.path = path or os.path.join(DATA_DIR, "journal.db")
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.lock:
            self.db.executescript(SCHEMA)
            for stmt in ("ALTER TABLE positions ADD COLUMN extreme_at INTEGER", "ALTER TABLE tasks ADD COLUMN campaign TEXT",
                         "ALTER TABLE tasks ADD COLUMN progress TEXT",
                         # planned exits of event-driven live strategies (catalyst_live pilot, owner 13 Oct 2026)
                         "ALTER TABLE positions ADD COLUMN target REAL", "ALTER TABLE positions ADD COLUMN expires_at INTEGER"):
                try:
                    self.db.execute(stmt)
                except sqlite3.OperationalError:
                    pass
            self.db.commit()

    # ---- kv ----
    def get(self, k, default=None):
        with self.lock:
            r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return json.loads(r["v"]) if r else default

    def set(self, k, v):
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO kv(k,v) VALUES(?,?)", (k, json.dumps(v)))
            self.db.commit()

    # ---- positions ----
    def open_positions(self):
        with self.lock:
            rows = self.db.execute("SELECT * FROM positions WHERE status='open' ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def add_position(self, p):
        cols = ["symbol", "side", "venue", "qty", "entry", "stop", "initial_stop", "extreme", "opened_at",
                "stop_order_id", "strategy", "reason", "risk_usdt", "fees", "notional", "target", "expires_at"]
        vals = [p.get(c) for c in cols]
        with self.lock:
            cur = self.db.execute(f"INSERT INTO positions({','.join(cols)}) VALUES({','.join('?'*len(cols))})", vals)
            self.db.commit()
            return cur.lastrowid

    def update_position(self, pid, **fields):
        if not fields:
            return
        sets = ",".join(f"{k}=?" for k in fields)
        with self.lock:
            self.db.execute(f"UPDATE positions SET {sets} WHERE id=?", list(fields.values()) + [pid])
            self.db.commit()

    def close_position(self, pid, exit_price, pnl, fees, why):
        with self.lock:
            self.db.execute("UPDATE positions SET status='closed', exit=?, exit_at=?, pnl=?, fees=?, why_closed=? WHERE id=?",
                            (exit_price, int(time.time() * 1000), pnl, fees, why, pid))
            self.db.commit()

    def strategy_stats(self, strategy):
        names = (strategy, "trend-4h") if strategy == "trend4h" else (strategy,)
        q = ",".join("?" * len(names))
        with self.lock:
            r = self.db.execute(f"SELECT COUNT(*) n, SUM(pnl) pnl, SUM(CASE WHEN pnl>0 THEN 1 ELSE 0 END) wins, "
                                f"SUM(CASE WHEN risk_usdt>0 THEN pnl/risk_usdt ELSE 0 END) rsum, "
                                f"SUM(CASE WHEN pnl>0 THEN pnl ELSE 0 END) gp, SUM(CASE WHEN pnl<=0 THEN -pnl ELSE 0 END) gl "
                                f"FROM positions WHERE status='closed' AND strategy IN ({q})", names).fetchone()
            o = self.db.execute(f"SELECT COUNT(*) n FROM positions WHERE status='open' AND strategy IN ({q})", names).fetchone()
        n = r["n"] or 0
        return {"trades": n, "open": o["n"] or 0, "pnl": r["pnl"] or 0.0, "win_rate": (r["wins"] or 0) / n * 100 if n else None,
                "expectancy_r": (r["rsum"] or 0.0) / n if n else None, "profit_factor": (r["gp"] / r["gl"]) if r["gl"] else None}

    # ---- owner tasks ----
    def add_task(self, t):
        now = int(time.time() * 1000)
        with self.lock:
            cur = self.db.execute("INSERT INTO tasks(key,kind,title,url,fit,reward,deadline,steps,note,why,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,'pending',?,?)",
                                  (t.get("key"), t.get("kind", "promo"), t.get("title"), t.get("url", ""), t.get("fit", "maybe"), t.get("reward", ""),
                                   t.get("deadline", ""), json.dumps(t.get("steps") or []), t.get("note", ""), t.get("why", ""), now, now))
            self.db.commit()
            return cur.lastrowid

    def all_tasks(self):
        with self.lock:
            rows = self.db.execute("SELECT * FROM tasks ORDER BY CASE fit WHEN 'good' THEN 0 WHEN 'maybe' THEN 1 ELSE 2 END, id DESC").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            for k, default in (("steps", []), ("campaign", None), ("progress", None)):
                try:
                    d[k] = json.loads(d.get(k) or "null") if d.get(k) else default
                except ValueError:
                    d[k] = default
            if d["steps"] is None:
                d["steps"] = []
            out.append(d)
        return out

    def update_task(self, tid, **fields):
        if not fields:
            return
        fields["updated_at"] = int(time.time() * 1000)
        sets = ",".join(f"{k}=?" for k in fields)
        with self.lock:
            self.db.execute(f"UPDATE tasks SET {sets} WHERE id=?", list(fields.values()) + [tid])
            self.db.commit()

    def set_task_status(self, tid, status):
        with self.lock:
            self.db.execute("UPDATE tasks SET status=?, updated_at=? WHERE id=?", (status, int(time.time() * 1000), tid))
            self.db.commit()

    # ---- button game sampler ----
    def add_button_sample(self, d):
        with self.lock:
            self.db.execute("INSERT INTO button(ts,seconds,resets,max_gap,gaps,min_timer,attempts,samples) VALUES(?,?,?,?,?,?,?,?)",
                            (int(d.get("ts") or time.time() * 1000), float(d.get("seconds") or 0), int(d.get("resets") or 0), float(d.get("max_gap") or 0),
                             json.dumps([round(float(g), 2) for g in (d.get("gaps") or [])][:600]), d.get("min_timer"), d.get("attempts"), int(d.get("samples") or 0)))
            self.db.commit()

    def button_stats(self, days=14):
        """Click-rate profile by UTC hour from the sampler, plus the latest sample."""
        since = int((time.time() - days * 86400) * 1000)
        with self.lock:
            # healthy minutes only: the digit-watching sampler (until 22 Sep 14:30 IST) logged ~3,200-3,900 mutations a minute,
            # the state-polling one ~1,200 ticks; stalled feeds and hidden tabs produce far fewer and fake long gaps
            rows = self.db.execute("SELECT ts,seconds,resets,max_gap,min_timer,attempts,samples FROM button WHERE ts>=? AND "
                                   "((ts<1790067600000 AND samples>=2800) OR (ts>=1790067600000 AND samples>=900)) ORDER BY ts", (since,)).fetchall()
        if not rows:
            return {"hours": {}, "last": None, "minutes": 0}
        hours = {}
        for r in rows:
            h = time.gmtime(r["ts"] / 1000).tm_hour
            d = hours.setdefault(h, {"seconds": 0.0, "resets": 0, "max_gap": 0.0, "n": 0})
            d["seconds"] += r["seconds"] or 0
            d["resets"] += r["resets"] or 0
            d["max_gap"] = max(d["max_gap"], r["max_gap"] or 0)
            d["n"] += 1
        out = {}
        for h, d in hours.items():
            rate = d["resets"] / d["seconds"] if d["seconds"] else None
            out[str(h)] = {"rate": round(rate, 3) if rate is not None else None, "max_gap": round(d["max_gap"], 1), "minutes": round(d["seconds"] / 60)}
        last = dict(rows[-1])
        return {"hours": out, "last": last, "minutes": round(sum(r["seconds"] or 0 for r in rows) / 60)}

    # ---- square posts ----
    def add_post(self, kind, text, link, post_id):
        with self.lock:
            self.db.execute("INSERT INTO posts(ts,kind,text,link,post_id) VALUES(?,?,?,?,?)", (int(time.time() * 1000), kind, text, link or "", str(post_id or "")))
            self.db.commit()

    def recent_posts(self, n=10):
        with self.lock:
            rows = self.db.execute("SELECT * FROM posts ORDER BY id DESC LIMIT ?", (n,)).fetchall()
        return [dict(r) for r in rows]

    # ---- shadow book ----
    def add_shadow(self, sp):
        cols = ["strategy", "symbol", "side", "qty", "entry", "stop", "target", "expires_at", "extreme", "opened_at", "reason", "risk_usdt", "notional"]
        with self.lock:
            cur = self.db.execute(f"INSERT INTO shadow({','.join(cols)}) VALUES({','.join('?'*len(cols))})", [sp.get(c) for c in cols])
            self.db.commit()
            return cur.lastrowid

    def open_shadow(self):
        with self.lock:
            rows = self.db.execute("SELECT * FROM shadow WHERE status='open' ORDER BY id").fetchall()
        return [dict(r) for r in rows]

    def update_shadow(self, sid, **fields):
        if not fields:
            return
        sets = ",".join(f"{k}=?" for k in fields)
        with self.lock:
            self.db.execute(f"UPDATE shadow SET {sets} WHERE id=?", list(fields.values()) + [sid])
            self.db.commit()

    def close_shadow(self, sid, exit_price, pnl, r, why):
        with self.lock:
            self.db.execute("UPDATE shadow SET status='closed', exit=?, exit_at=?, pnl=?, r=?, why_closed=? WHERE id=?",
                            (exit_price, int(time.time() * 1000), pnl, r, why, sid))
            self.db.commit()

    def recent_shadow(self, n=15):
        with self.lock:
            rows = self.db.execute("SELECT strategy,symbol,side,entry,exit,pnl,r,opened_at,exit_at,why_closed,reason FROM shadow WHERE status='closed' ORDER BY exit_at DESC LIMIT ?", (n,)).fetchall()
        return [dict(r) for r in rows]

    def shadow_stats(self, strategy):
        with self.lock:
            r = self.db.execute("SELECT COUNT(*) n, SUM(r) rsum, SUM(CASE WHEN pnl>0 THEN 1 ELSE 0 END) wins, "
                                "SUM(CASE WHEN pnl>0 THEN pnl ELSE 0 END) gp, SUM(CASE WHEN pnl<=0 THEN -pnl ELSE 0 END) gl "
                                "FROM shadow WHERE status='closed' AND strategy=?", (strategy,)).fetchone()
            o = self.db.execute("SELECT COUNT(*) n FROM shadow WHERE status='open' AND strategy=?", (strategy,)).fetchone()
        n = r["n"] or 0
        return {"trades": n, "open": o["n"] or 0, "win_rate": (r["wins"] or 0) / n * 100 if n else None,
                "expectancy_r": (r["rsum"] or 0.0) / n if n else None, "profit_factor": (r["gp"] / r["gl"]) if r["gl"] else None,
                "total_r": r["rsum"] or 0.0}

    def recent_trades(self, n=30):
        with self.lock:
            rows = self.db.execute("SELECT * FROM positions WHERE status='closed' ORDER BY exit_at DESC LIMIT ?", (n,)).fetchall()
        return [dict(r) for r in rows]

    def fills_since(self, since_ms):
        """(ts, venue 'spot'|'fut', USDT notional) of every strategy fill since since_ms: entries opened and exits closed.
        The Rewards Hub counts this volume toward its daily trading tasks (engine/points.py tops up only the rest)."""
        with self.lock:
            rows = self.db.execute("SELECT side, venue, qty, entry, exit, opened_at, exit_at, status, notional FROM positions "
                                   "WHERE opened_at>=? OR exit_at>=?", (since_ms, since_ms)).fetchall()
        out = []
        for r in rows:
            venue = r["venue"] or ("spot" if r["side"] == "long" else "fut")
            if (r["opened_at"] or 0) >= since_ms:
                out.append((r["opened_at"], venue, float(r["notional"] or (r["qty"] or 0) * (r["entry"] or 0))))
            if r["status"] == "closed" and (r["exit_at"] or 0) >= since_ms and r["exit"]:
                out.append((r["exit_at"], venue, float(r["qty"] or 0) * float(r["exit"])))
        return out

    def stats(self):
        with self.lock:
            r = self.db.execute("SELECT COUNT(*) n, SUM(pnl) pnl, SUM(CASE WHEN pnl>0 THEN 1 ELSE 0 END) wins, SUM(fees) fees FROM positions WHERE status='closed'").fetchone()
        return {"trades": r["n"] or 0, "realized_pnl": r["pnl"] or 0.0, "wins": r["wins"] or 0, "fees": r["fees"] or 0.0}

    # ---- events ----
    def event(self, kind, text, data=None):
        with self.lock:
            self.db.execute("INSERT INTO events(ts,kind,text,data) VALUES(?,?,?,?)",
                            (int(time.time() * 1000), kind, text, json.dumps(data) if data else None))
            self.db.commit()

    def recent_events(self, n=60):
        with self.lock:
            rows = self.db.execute("SELECT ts,kind,text FROM events ORDER BY id DESC LIMIT ?", (n,)).fetchall()
        return [dict(r) for r in rows]

    # ---- equity ----
    def add_tick(self, equity, spot, earn, holdings, fut):
        """Every engine tick's equity reading (~30 s): the raw material for tools/risk_replay.py. Kept for 14 days."""
        ts = int(time.time() * 1000)
        with self.lock:
            self.db.execute("CREATE TABLE IF NOT EXISTS ticks(ts INTEGER PRIMARY KEY, equity REAL, spot REAL, earn REAL, holdings REAL, fut REAL)")
            self.db.execute("INSERT OR REPLACE INTO ticks VALUES(?,?,?,?,?,?)", (ts, equity, spot, earn, holdings, fut))
            if ts % 100 < 2:
                self.db.execute("DELETE FROM ticks WHERE ts < ?", (ts - 14 * 86400000,))
            self.db.commit()

    def snapshot(self, equity, spot, earn, futures, holdings):
        ts = int(time.time() * 1000)
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO equity VALUES(?,?,?,?,?,?)", (ts, equity, spot, earn, futures, holdings))
            self.db.commit()

    def equity_curve(self, since_ms=0, max_points=600):
        with self.lock:
            rows = self.db.execute("SELECT ts,equity FROM equity WHERE ts>=? ORDER BY ts", (since_ms,)).fetchall()
        pts = [(r["ts"], r["equity"]) for r in rows]
        if len(pts) > max_points:
            step = len(pts) / max_points
            pts = [pts[int(i * step)] for i in range(max_points)] + [pts[-1]]
        return pts
