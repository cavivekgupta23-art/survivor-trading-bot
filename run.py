"""The Survivor Bot: start the engine, the dashboard server and the optional public tunnel.

    python run.py            (uses config.json + .env in this folder)
"""
import os, sys, time, signal, logging

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

from engine.util import load_env, load_config, setup_logging, single_instance  # noqa: E402
from engine.engine import Engine  # noqa: E402
from engine.tunnel import Tunnel  # noqa: E402
from world.server import serve  # noqa: E402


def main():
    log = setup_logging()
    env = load_env()
    cfg = load_config()
    port = int(cfg.get("web", {}).get("port", 8787))
    log.info("Claude Fable Bot starting (mode=%s, port=%s)", cfg.get("mode"), port)

    engine = Engine(cfg, env)
    engine.start()

    def on_url(url):
        changed = url and url != engine.public_url
        engine.public_url = url
        if url:
            log.info("PUBLIC URL: %s", url)
            if changed and getattr(engine, "notify", None):
                try:
                    engine.notify.send("Dashboard URL: " + url)          # cloudflared quick tunnels get a new address on every start
                except Exception:
                    pass
            print("\n==============================\n  WORLD IS LIVE AT: " + url + "\n==============================\n", flush=True)

    tunnel = Tunnel(port, cfg.get("tunnel", {}), env, on_url)
    tunnel.start()

    srv = serve(engine, port, env.get("DASH_PASSWORD", ""))
    print(f"local: http://localhost:{port}  (LAN: http://<this-pc-ip>:{port})", flush=True)
    exit_code = [0]

    def shutdown(*_):
        log.info("shutting down")
        engine.stop()
        tunnel.stop()
        srv.shutdown()

    def watcher():
        """Restart (exit code 3, start.bat relaunches) when config.json/.env change or the engine asks for it."""
        import threading
        files = [os.path.join(ROOT, "config.json"), os.path.join(ROOT, ".env")]
        stamp = lambda: tuple(os.path.getmtime(f) if os.path.exists(f) else 0 for f in files)
        base = stamp()
        while True:
            time.sleep(10)
            reason = ""
            if stamp() != base:
                reason = "config.json/.env changed"
            elif engine.want_restart:
                reason = engine.want_restart
            if reason:
                log.info("restarting: %s", reason)
                print("*** restarting: " + reason + " ***", flush=True)
                exit_code[0] = 3
                shutdown()
                return
    import threading
    threading.Thread(target=watcher, daemon=True, name="watcher").start()

    signal.signal(signal.SIGINT, shutdown)
    try:
        signal.signal(signal.SIGTERM, shutdown)
    except Exception:
        pass
    try:
        srv.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        shutdown()
    time.sleep(1.0)
    sys.exit(exit_code[0])


def supervised():
    """One engine per machine, and a crash never turns into a tight relaunch loop against Binance."""
    lock = single_instance(18787)
    if lock is None:
        print("another engine instance is already running; exiting", flush=True)
        sys.exit(4)
    backoff = 15
    while True:
        started = time.time()
        try:
            main()
            return                                          # clean exit or code 3 handled by sys.exit inside main
        except SystemExit:
            raise
        except Exception as e:
            logging.getLogger("fable").exception("engine crashed: %s", e)
            if time.time() - started > 600:
                backoff = 15                               # it ran for a while: not a boot loop
            print(f"*** engine crashed ({e}); restarting in {backoff}s ***", flush=True)
            time.sleep(backoff)
            backoff = min(300, backoff * 2)


if __name__ == "__main__":
    supervised()
