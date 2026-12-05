"""Tiny HTTP server for the world: static files + /api/state + /api/curve. Optional password."""
import os, json, gzip, hashlib, logging, mimetypes, urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from http import cookies

log = logging.getLogger("fable.web")
PUBLIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "public")
PUB_MEDIA = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "social", "media"))
mimetypes.add_type("model/gltf-binary", ".glb")
mimetypes.add_type("application/javascript", ".js")

LOGIN_HTML = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>The Survivor Bot</title><style>body{background:#0f1117;color:#e6e6e6;font-family:system-ui;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}
form{background:#1a1d27;padding:28px;border-radius:12px;box-shadow:0 8px 30px #0008;text-align:center}input{padding:10px;border-radius:8px;border:1px solid #333;background:#0f1117;color:#fff;font-size:16px}
button{margin-top:12px;padding:10px 18px;border-radius:8px;border:0;background:#4f8cff;color:#fff;font-size:16px}</style></head>
<body><form method="post" action="/login"><h2>The Survivor Bot</h2><input name="key" type="password" placeholder="password" autofocus><br><button>Enter</button></form></body></html>"""


def make_handler(engine, password):
    token = hashlib.sha256(("fable:" + password).encode()).hexdigest()[:32] if password else ""

    class H(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _authed(self):
            if not token:
                return True
            # direct local access (browser on this PC) needs no password; tunnelled requests carry X-Forwarded-For
            if self.client_address[0] in ("127.0.0.1", "::1") and not self.headers.get("X-Forwarded-For") and not self.headers.get("CF-Connecting-IP"):
                return True
            c = cookies.SimpleCookie(self.headers.get("Cookie", ""))
            if "fable_auth" in c and c["fable_auth"].value == token:
                return True
            q = urllib.parse.urlparse(self.path).query
            key = urllib.parse.parse_qs(q).get("key", [""])[0]
            if key and hashlib.sha256(("fable:" + key).encode()).hexdigest()[:32] == token:
                self._set_cookie = True
                return True
            return False

        def _same_origin(self):
            """no Origin header (curl, the promo desk) or the dashboard's own origin. Any web page open on this PC passes the
            local check in _authed() and CORS preflights are answered for every origin, so another site must not create tasks."""
            o = self.headers.get("Origin")
            return not o or urllib.parse.urlparse(o).netloc.lower() == (self.headers.get("Host") or "").lower()

        def _send(self, code, body, ctype="text/html; charset=utf-8", extra=None):
            if isinstance(body, str):
                body = body.encode("utf-8")
            extra = dict(extra or {})
            # gzip text/JSON/JS: the 115 KB state polled every few seconds was 5 GB/day through the tunnel (ngrok's monthly cap is 1 GB)
            if len(body) > 1024 and "gzip" in (self.headers.get("Accept-Encoding") or "") and (ctype.startswith("text/") or "json" in ctype or "javascript" in ctype):
                body = gzip.compress(body, 6)
                extra["Content-Encoding"] = "gzip"
                extra["Vary"] = "Accept-Encoding"
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", extra.pop("Cache-Control", "no-store"))
            if getattr(self, "_set_cookie", False):
                self.send_header("Set-Cookie", f"fable_auth={token}; Path=/; Max-Age=31536000; SameSite=Lax")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_OPTIONS(self):
            # CORS preflight for the Button Game sampler (runs on www.binance.com, posts through the public URL)
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "content-type, ngrok-skip-browser-warning")
            self.send_header("Access-Control-Allow-Private-Network", "true")
            self.send_header("Access-Control-Max-Age", "86400")
            self.end_headers()

        def do_POST(self):
            path = urllib.parse.urlparse(self.path).path
            if path == "/api/button":
                # samples from a browser-tab sampler (the engine's own headless sampler stores in-process). Local requests pass;
                # anything through the tunnel must carry the dashboard key (?key=...) so nobody can feed the tracker fake numbers
                if not self._authed():
                    return self._send(401, "unauthorized", "text/plain")
                n = min(int(self.headers.get("Content-Length", 0)), 20000)
                try:
                    data = json.loads(self.rfile.read(n).decode() or "{}")
                    if not isinstance(data, dict) or "resets" not in data:
                        return self._send(400, "bad sample", "text/plain")
                    engine.store.add_button_sample(data)
                    return self._send(200, "ok", "text/plain", extra={"Access-Control-Allow-Origin": "*"})
                except Exception as e:
                    return self._send(400, str(e), "text/plain")
            if path == "/api/task/new":                        # promo desk: create a bounded volume task card (engine validates)
                if not self._authed() or not self._same_origin():
                    return self._send(401, "unauthorized", "text/plain")
                n = min(int(self.headers.get("Content-Length", 0)), 20000)
                try:
                    data = json.loads(self.rfile.read(n).decode() or "{}")
                    if not isinstance(data, dict):
                        return self._send(400, "bad task", "text/plain")
                    res = engine.new_volume_task(data)
                    return self._send(200 if res.get("ok") else 400, json.dumps(res, default=str), "application/json")
                except Exception as e:
                    return self._send(400, str(e), "text/plain")
            if path == "/api/task":
                if not self._authed():
                    return self._send(401, "unauthorized", "text/plain")
                n = int(self.headers.get("Content-Length", 0))
                try:
                    data = json.loads(self.rfile.read(n).decode() or "{}")
                    tid, action = int(data.get("id")), data.get("action")
                    if action not in ("done", "dismissed", "pending", "joined", "stop"):
                        return self._send(400, "bad action", "text/plain")
                    res = engine.on_task_action(tid, action)
                    return self._send(200, json.dumps(res, default=str), "application/json")
                except Exception as e:
                    return self._send(400, str(e), "text/plain")
            if path == "/login":
                n = int(self.headers.get("Content-Length", 0))
                data = urllib.parse.parse_qs(self.rfile.read(n).decode())
                key = data.get("key", [""])[0]
                if token and hashlib.sha256(("fable:" + key).encode()).hexdigest()[:32] == token:
                    self._set_cookie = True
                    self.send_response(302)
                    self.send_header("Location", "/")
                    self.send_header("Set-Cookie", f"fable_auth={token}; Path=/; Max-Age=31536000; SameSite=Lax")
                    self.end_headers()
                    return
                return self._send(401, LOGIN_HTML)
            return self._send(404, "not found")

        def do_GET(self):
            path = urllib.parse.urlparse(self.path).path
            if path == "/healthz":
                return self._send(200, "ok", "text/plain")
            host = (self.headers.get("Host") or "").lower()
            live = getattr(engine, "public_url", "") or ""
            if "ngrok" in host and "trycloudflare.com" in live and "ngrok" not in live:      # the fixed bookmark -> the live quick tunnel
                self.send_response(302)
                self.send_header("Location", live.rstrip("/") + self.path)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path.startswith("/pub/"):
                # public media for the social worker (Instagram fetches image_url itself): no password, files only
                fp = os.path.normpath(os.path.join(PUB_MEDIA, path[5:].lstrip("/")))
                if not fp.startswith(PUB_MEDIA) or not os.path.isfile(fp):
                    return self._send(404, "not found", "text/plain")
                with open(fp, "rb") as f:
                    return self._send(200, f.read(), mimetypes.guess_type(fp)[0] or "application/octet-stream", extra={"Cache-Control": "public, max-age=86400"})
            if not self._authed():
                return self._send(401, LOGIN_HTML)
            if path == "/api/state":
                st = engine.get_state() or {"booting": True}
                return self._send(200, json.dumps(st), "application/json")
            if path == "/api/social":
                return self._send(200, json.dumps(engine._social_view()), "application/json")
            if path == "/api/chart":
                # candles + indicators of one symbol from the strategy runners (read-only, for the social worker's chart cards)
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                sym = q.get("symbol", ["BTCUSDT"])[0].upper()
                for r in engine.runners.values():
                    if sym in r.candles and sym in r.ind and len(r.candles[sym]) > 30:
                        ind, i = r.ind[sym], len(r.candles[sym]) - 1
                        out = {"symbol": sym, "tf": r.tf, "candles": r.candles[sym][-150:], "ema_fast": (ind.get("ema_fast") or [])[-150:],
                               "ema_slow": (ind.get("ema_slow") or [])[-150:], "don_hi": (ind.get("don_hi") or [None])[i], "don_lo": (ind.get("don_lo") or [None])[i]}
                        return self._send(200, json.dumps(out, default=str), "application/json")
                return self._send(404, json.dumps({"error": "no candles for " + sym}), "application/json")
            if path == "/api/button/live":
                # second-by-second Button Game clicks for world/public/button-live.html (owner 5 Oct 2026)
                out = engine.button.live_view() if getattr(engine, "button", None) else {}
                try:
                    with open(os.path.join(os.path.dirname(PUB_MEDIA), "..", "button_board_history.jsonl"), "rb") as f:
                        f.seek(max(0, os.path.getsize(f.name) - 8000))
                        top = json.loads(f.read().decode("utf-8", "ignore").strip().splitlines()[-1])["top"]
                    out["record_s"] = top[0][1] / 1000
                    out["top3"] = [[k, v / 1000] for k, v in top[:3]]
                except Exception:
                    pass
                return self._send(200, json.dumps(out), "application/json")
            if path == "/api/curve":
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                hours = int(q.get("hours", ["720"])[0])
                return self._send(200, json.dumps(engine.equity_curve(hours)), "application/json")
            if path == "/":
                path = "/index.html"
            fp = os.path.normpath(os.path.join(PUBLIC, path.lstrip("/")))
            if not fp.startswith(PUBLIC) or not os.path.isfile(fp):
                return self._send(404, "not found", "text/plain")
            ctype = mimetypes.guess_type(fp)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype += "; charset=utf-8"
            cache = {"Cache-Control": "public, max-age=86400"} if fp.endswith((".glb", ".png", ".jpg", ".woff2", ".mp3")) else None   # 3D kit: 50 files per visit
            with open(fp, "rb") as f:
                return self._send(200, f.read(), ctype, extra=cache)

    return H


def serve(engine, port, password=""):
    # the 3D page opens ~50 connections at once (kit models); the default listen backlog of 5 makes Windows refuse the overflow
    ThreadingHTTPServer.request_queue_size = 128
    srv = ThreadingHTTPServer(("0.0.0.0", port), make_handler(engine, password))
    srv.daemon_threads = True
    log.info("world served on http://0.0.0.0:%s", port)
    return srv
