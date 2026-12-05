"""Public URL: ngrok (fixed domain) with cloudflared quick-tunnel fallback. Supervised subprocess."""
import os, re, json, time, shutil, threading, subprocess, logging
from .util import ROOT

log = logging.getLogger("fable.tunnel")

CANDIDATES = {
    "ngrok": [shutil.which("ngrok"), os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Links\ngrok.exe")],
    "cloudflared": [shutil.which("cloudflared"), r"C:\Program Files (x86)\cloudflared\cloudflared.exe",
                    r"C:\Program Files\cloudflared\cloudflared.exe"],
}


def find_exe(name):
    for p in CANDIDATES.get(name, []):
        if p and os.path.exists(p):
            return p
    return None


TUNNEL_STATE = os.path.join(ROOT, "data", "tunnel.json")          # {pid, url} of the cloudflared process, kept across engine restarts
CF_LOG = os.path.join(ROOT, "data", "cloudflared.log")


def _pid_is_cloudflared(pid):
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=10).stdout
        return "cloudflared" in out.lower()
    except Exception:
        return False


def _stop_cloudflared(port):
    """stop every cloudflared quick tunnel that serves this port (called right before a fresh one starts)"""
    if os.name != "nt":
        return
    ps = (f"Get-CimInstance Win32_Process -Filter \"Name='cloudflared.exe'\" | Where-Object {{ $_.CommandLine -match 'localhost:{int(port)}' }} "
          "| ForEach-Object { Stop-Process -Id $_.ProcessId -Force; $_.ProcessId }")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=30).stdout.split()
        if out:
            log.info("stopped %d older cloudflared tunnel(s): %s", len(out), ", ".join(out))
    except Exception as e:
        log.debug("cloudflared cleanup: %s", e)


def _url_ok(url):
    try:
        import requests
        return requests.get(url.rstrip("/") + "/healthz", timeout=10).status_code == 200
    except Exception:
        return False


class Tunnel(threading.Thread):
    def __init__(self, port, cfg, env, on_url):
        super().__init__(daemon=True, name="tunnel")
        self.port = port
        self.cfg = cfg or {}
        self.env = env
        self.on_url = on_url
        self.url = ""
        self.proc = None
        self.stop_flag = threading.Event()
        self.provider = ""
        self.retry_ngrok = False
        self.redirect_url = ""                              # ngrok's fixed domain when it only redirects to the primary URL
        self.redirect_proc = None

    def stop(self):
        self.stop_flag.set()
        # cloudflared is left running on purpose: the next engine process adopts it, so the address survives restarts
        for pr in ((self.proc,) if self.provider != "cloudflared" else ()) + (self.redirect_proc,):
            if pr and pr.poll() is None:
                try:
                    pr.terminate()
                except Exception:
                    pass

    def run(self):
        order = [self.cfg.get("provider", "ngrok"), self.cfg.get("fallback", "cloudflared")]
        # quick tunnels change address on every restart; ngrok's fixed domain stays up as a bookmark that 302s to the
        # current address (the world server does the redirect), which costs a few hundred bytes per visit, not the traffic
        if order[0] != "ngrok" and self.cfg.get("ngrok_redirect", True) and self.env.get("NGROK_AUTHTOKEN") and self.env.get("NGROK_DOMAIN") and find_exe("ngrok"):
            threading.Thread(target=self._ngrok_forever, daemon=True, name="ngrok-redirect").start()
        while not self.stop_flag.is_set():
            started = False
            for prov in order:
                if prov == "none":
                    return
                if prov == "ngrok" and self.env.get("NGROK_AUTHTOKEN") and find_exe("ngrok"):
                    for attempt in range(8):
                        started = self._run_ngrok()
                        if started or not self.retry_ngrok or self.stop_flag.is_set():
                            break
                        log.info("ngrok endpoint still busy; retrying in 8s (%d/8)", attempt + 1)
                        self.stop_flag.wait(8)
                elif prov == "cloudflared" and find_exe("cloudflared"):
                    started = self._run_cloudflared()
                if started:
                    break
            if not started:
                log.warning("no tunnel provider available; local only")
                self._set_url("")
                return
            # process exited; restart after a pause
            self.stop_flag.wait(10)

    def _set_url(self, url):
        self.url = url
        try:
            with open(os.path.join(ROOT, "PUBLIC_URL.txt"), "w") as f:
                f.write(url + "\n")
        except OSError:
            pass
        if self.on_url:
            self.on_url(url)

    def _ngrok_forever(self):
        while not self.stop_flag.is_set():
            self._run_ngrok(redirect=True)
            self.redirect_url = ""
            self.stop_flag.wait(20)

    def _run_ngrok(self, redirect=False):
        self.retry_ngrok = False
        exe = find_exe("ngrok")
        domain = self.env.get("NGROK_DOMAIN", "").replace("https://", "").strip("/")
        args = [exe, "http", str(self.port), "--log", "stdout", "--log-format", "json", "--authtoken", self.env["NGROK_AUTHTOKEN"]]
        if domain:
            args += ["--url", "https://" + domain]
        if not redirect:
            self.provider = "ngrok"
        try:                                                 # an ngrok left behind by a hard crash still holds the fixed domain
            subprocess.run(["taskkill", "/F", "/IM", "ngrok.exe"], capture_output=True, timeout=10)
        except Exception:
            pass
        log.info("starting ngrok%s%s", f" on {domain}" if domain else "", " (redirector)" if redirect else "")
        try:
            proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as e:
            log.error("ngrok start failed: %s", e)
            return False
        if redirect:
            self.redirect_proc = proc
        else:
            self.proc = proc
        for line in proc.stdout:
            line = line.strip()
            if not line:
                continue
            try:
                j = json.loads(line)
            except ValueError:
                j = {"msg": line}
            if j.get("url", "").startswith("https://") and j.get("msg", "").startswith("started tunnel"):
                if redirect:
                    self.redirect_url = j["url"]
                    log.info("ngrok fixed link (redirects to the live address): %s", j["url"])
                else:
                    self._set_url(j["url"])
                    log.info("ngrok tunnel: %s", j["url"])
            elif j.get("lvl") in ("eror", "error", "crit") or "ERR_NGROK" in line or "authentication failed" in line.lower():
                log.error("ngrok: %s", j.get("err") or j.get("msg") or line)
                if "ERR_NGROK_" in line or "authentication failed" in line.lower() or "too old" in line.lower():
                    self.retry_ngrok = "ERR_NGROK_334" in line   # endpoint still online from the previous process
                    proc.terminate()
                    return False   # config problem: try fallback instead of looping
            if self.stop_flag.is_set():
                break
        proc.wait()
        log.warning("ngrok%s exited with %s", " redirector" if redirect else "", proc.returncode)
        return True

    def _run_cloudflared(self):
        exe = find_exe("cloudflared")
        self.provider = "cloudflared"
        # 1. a tunnel left by the previous engine process (restart) still serves this port: adopt it, same address
        try:
            st = json.load(open(TUNNEL_STATE, encoding="utf-8"))
            if st.get("url") and st.get("pid") and _pid_is_cloudflared(st["pid"]) and _url_ok(st["url"]):
                log.info("adopted the running cloudflared tunnel %s (pid %s)", st["url"], st["pid"])
                self._set_url(st["url"])
                while not self.stop_flag.is_set() and _pid_is_cloudflared(st["pid"]):
                    self.stop_flag.wait(30)
                if self.stop_flag.is_set():
                    return True
                log.warning("adopted cloudflared tunnel is gone; starting a new one")
        except Exception:
            pass
        # 2. a fresh quick tunnel, detached from this process so that an engine restart does not take it down.
        # It replaces every older tunnel on this port: before 25 Sep a restart that could not re-use the old one left it
        # running (5 cloudflared processes, 4 orphans holding memory and connections).
        _stop_cloudflared(self.port)
        args = [exe, "tunnel", "--url", f"http://localhost:{self.port}", "--no-autoupdate"]
        log.info("starting cloudflared quick tunnel")
        try:
            if os.path.exists(CF_LOG) and os.path.getsize(CF_LOG) > 2_000_000:
                os.remove(CF_LOG)
            logf = open(CF_LOG, "ab")
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
            self.proc = subprocess.Popen(args, stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=flags, close_fds=True)
        except Exception as e:
            log.error("cloudflared start failed: %s", e)
            return False
        url, pos, t0 = "", 0, time.time()
        while not self.stop_flag.is_set() and self.proc.poll() is None:
            try:
                with open(CF_LOG, "rb") as f:
                    f.seek(pos); chunk = f.read(); pos += len(chunk)
                m = re.findall(r"https://[a-z0-9-]+\.trycloudflare\.com", chunk.decode("utf-8", "ignore"))
                if m and m[-1] != url:
                    url = m[-1]
                    json.dump({"pid": self.proc.pid, "url": url, "started": int(time.time())}, open(TUNNEL_STATE, "w", encoding="utf-8"))
                    self._set_url(url)
                    log.info("cloudflared tunnel: %s", url)
            except Exception as e:
                log.debug("cloudflared log read: %s", e)
            if not url and time.time() - t0 > 90:
                log.warning("cloudflared gave no address in 90s; restarting it")
                try:
                    self.proc.terminate()
                except Exception:
                    pass
                return True
            self.stop_flag.wait(2 if not url else 15)
        if self.stop_flag.is_set():
            return True
        log.warning("cloudflared exited with %s", self.proc.returncode)
        try:
            os.remove(TUNNEL_STATE)
        except OSError:
            pass
        return True
