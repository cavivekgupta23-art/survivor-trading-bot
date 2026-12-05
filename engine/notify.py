"""Optional Telegram notifications. No-op when not configured."""
import logging, time, requests

log = logging.getLogger("fable.notify")


class Notifier:
    def __init__(self, env):
        self.token = env.get("TELEGRAM_BOT_TOKEN", "")
        self.chat = env.get("TELEGRAM_CHAT_ID", "")
        self.enabled = bool(self.token and self.chat)

    def send(self, text):
        if not self.enabled:
            return False
        # Telegram's answer is checked (26 Sep: a new-#1 alert never arrived and nothing was logged) and a failure is retried once
        for attempt in (1, 2):
            try:
                r = requests.post(f"https://api.telegram.org/bot{self.token}/sendMessage", timeout=10,
                                  json={"chat_id": self.chat, "text": text[:3900], "disable_web_page_preview": True})
                body = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
                if r.ok and body.get("ok", True):
                    return True
                log.warning("telegram refused (attempt %d): %s %s", attempt, r.status_code, str(body.get("description") or r.text)[:120])
                retry = (body.get("parameters") or {}).get("retry_after")
            except Exception as e:
                log.warning("telegram failed (attempt %d): %s", attempt, str(e)[:160])
                retry = None
            if attempt == 1:
                time.sleep(min(float(retry or 3), 30))
        return False

    def photo(self, path, caption=""):
        """An image (e.g. the Button timing chart) with a caption; falls back to text if the upload fails."""
        if not self.enabled:
            return False
        try:
            with open(path, "rb") as f:
                r = requests.post(f"https://api.telegram.org/bot{self.token}/sendPhoto", timeout=30,
                                  data={"chat_id": self.chat, "caption": caption[:1000]}, files={"photo": f})
            if r.ok and r.json().get("ok"):
                return True
            log.warning("telegram photo refused: %s %s", r.status_code, r.text[:120])
        except Exception as e:
            log.warning("telegram photo failed: %s", str(e)[:160])
        return self.send(caption) if caption else False
