"""Small shared helpers: env loading, logging, time, rounding."""
import os, time, math, logging, json, datetime as dt
from logging.handlers import RotatingFileHandler

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ROOT, "data")
os.makedirs(DATA_DIR, exist_ok=True)


def single_instance(port):
    """Hold a localhost port as a process-wide mutex. Returns the socket (keep it referenced) or None if another copy runs."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", port))
        s.listen(1)
        return s
    except OSError:
        s.close()
        return None


def load_env(path=None):
    """Load KEY=VALUE lines from .env into os.environ (does not override existing)."""
    path = path or os.path.join(ROOT, ".env")
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            out[k] = v
            if k not in os.environ:
                os.environ[k] = v
    return out


def load_config(path=None):
    path = path or os.path.join(ROOT, "config.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def setup_logging(name="fable"):
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = RotatingFileHandler(os.path.join(DATA_DIR, "engine.log"), maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler()
    sh.setFormatter(fmt)
    logger.addHandler(fh)
    logger.addHandler(sh)
    return logger


def now_ms():
    return int(time.time() * 1000)


def utc_now():
    return dt.datetime.now(dt.timezone.utc)


def floor_to_step(value, step):
    """Round DOWN to a multiple of step (as float, safe for exchange filters)."""
    if step <= 0:
        return value
    prec = decimals_of(step)
    return math.floor(value / step + 1e-9) * step if prec == 0 else round(math.floor(value / step + 1e-9) * step, prec)


def decimals_of(step):
    s = ("%.12f" % step).rstrip("0")
    if "." not in s:
        return 0
    return len(s.split(".")[1])


def fmt_qty(value, step):
    prec = decimals_of(step)
    return ("%." + str(prec) + "f") % floor_to_step(value, step) if prec else str(int(floor_to_step(value, step)))


def fmt_price(value, tick):
    prec = decimals_of(tick)
    v = round(round(value / tick) * tick, prec) if tick > 0 else value
    return ("%." + str(prec) + "f") % v if prec else str(int(v))


def interval_ms(tf):
    unit = tf[-1]
    n = int(tf[:-1])
    return n * {"m": 60_000, "h": 3_600_000, "d": 86_400_000, "w": 604_800_000}[unit]


def pct(a, b):
    return (a / b - 1.0) * 100.0 if b else 0.0
