"""Dead-man pings to Healthchecks.io (owner 28 Sep 2026). Each process pings its own check URL (from .env, loaded into
os.environ by engine.util.load_env) at most once per `every` seconds; when the pings stop (PC off, crash, stalled loop, no
internet, Binance session logged out for the tracker) Healthchecks alerts the owner after the 5 + 5 min period/grace.
Fire-and-forget in a daemon thread: never raises, never blocks the caller.

    HC_ENGINE_URL   engine main loop            (.env)
    HC_BUTTON_URL   Button sampler, logged in   (.env)
    HC_SOCIAL_URL   social worker loop          (social/.env)
"""
import os, time, logging, threading
import requests

log = logging.getLogger("fable.heartbeat")
_last = {}


def ping(key, every=60):
    url = os.environ.get(key, "").strip()
    if not url:
        return
    now = time.time()
    if now - _last.get(key, 0) < every:
        return
    _last[key] = now

    def go():
        try:
            requests.get(url, timeout=10)
        except Exception as e:
            log.debug("heartbeat %s: %s", key, e)
    threading.Thread(target=go, name="heartbeat-" + key, daemon=True).start()
