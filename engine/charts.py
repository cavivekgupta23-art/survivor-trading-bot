"""Small PNG chart renderer for Binance Square posts (Pillow only, no matplotlib).

Dark Binance-style cards, 1200x675. Every chart is drawn from the bot's own data, so what
readers see is exactly what the journal recorded.
"""
import os, time, logging
from PIL import Image, ImageDraw, ImageFont

log = logging.getLogger("fable.charts")
W, H = 1200, 675
BG, PANEL, GRID = (11, 14, 17), (24, 26, 32), (40, 44, 52)
TXT, DIM = (234, 236, 239), (132, 142, 156)
YEL, GRN, RED, BLU, PUR = (240, 185, 11), (14, 203, 129), (246, 70, 93), (86, 156, 255), (180, 140, 255)
OUT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "charts")

_FONT_CANDIDATES = [r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\arial.ttf",
                    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]


def font(size, bold=False):
    cands = [p for p in _FONT_CANDIDATES if (("b.ttf" in p or "bd.ttf" in p or "Bold" in p) == bold)] + _FONT_CANDIDATES
    for p in cands:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def _card(title, subtitle="", right_room=340):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, W, 8], fill=YEL)
    size = 40
    while size > 22 and d.textlength(title, font=font(size, True)) > W - 48 - right_room:
        size -= 2
    d.text((48, 36 + (40 - size) // 2), title, fill=TXT, font=font(size, True))
    if subtitle:
        d.text((48, 90), subtitle, fill=DIM, font=font(24))
    d.text((W - 48, H - 40), "The Survivor Bot journal  ·  real account numbers  ·  not financial advice", fill=DIM, font=font(18), anchor="ra")
    return im, d


def _save(im, name):
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, f"{name}_{int(time.time())}.png")
    im.save(path, "PNG", optimize=True)
    # keep the folder small
    try:
        files = sorted((os.path.join(OUT_DIR, f) for f in os.listdir(OUT_DIR)), key=os.path.getmtime)
        for f in files[:-40]:
            os.remove(f)
    except Exception:
        pass
    return path


def _fmt(v):
    if v is None:
        return "-"
    if v >= 1000:
        return f"{v:,.0f}"
    if v >= 1:
        return f"{v:,.2f}"
    return f"{v:.4g}"


def _line(d, pts, box, color, width=3, ymin=None, ymax=None):
    x0, y0, x1, y1 = box
    vals = [p for p in pts if p is not None]
    if len(vals) < 2:
        return
    lo = min(vals) if ymin is None else ymin
    hi = max(vals) if ymax is None else ymax
    if hi <= lo:
        hi = lo + 1e-9
    n = len(pts)
    coords = []
    for i, v in enumerate(pts):
        if v is None:
            continue
        x = x0 + (x1 - x0) * i / max(1, n - 1)
        y = y1 - (y1 - y0) * (v - lo) / (hi - lo)
        coords.append((x, y))
    if len(coords) >= 2:
        d.line(coords, fill=color, width=width, joint="curve")
    return coords


def _grid(d, box, lo, hi, n=4, fmt=_fmt):
    x0, y0, x1, y1 = box
    for k in range(n + 1):
        y = y1 - (y1 - y0) * k / n
        d.line([(x0, y), (x1, y)], fill=GRID, width=1)
        d.text((x1 + 10, y), fmt(lo + (hi - lo) * k / n), fill=DIM, font=font(18), anchor="lm")


def equity_chart(points, equity, start_equity, day, open_positions=0, note=""):
    """points: [(ts_ms, equity)], drawn as a line with the start level marked."""
    pnl = equity - start_equity
    pct = (equity / start_equity - 1) * 100 if start_equity else 0
    im, d = _card(f"Day {day}: AI bot trading 100 USDT on Binance", "Equity of the account, updated every few minutes by the bot")
    box = (48, 210, W - 150, H - 110)
    vals = [p[1] for p in points] or [equity]
    lo, hi = min(vals + [start_equity]), max(vals + [start_equity])
    pad = max((hi - lo) * 0.15, 0.5)
    lo, hi = lo - pad, hi + pad
    _grid(d, box, lo, hi, fmt=lambda v: f"{v:,.1f}")
    ys = box[3] - (box[3] - box[1]) * (start_equity - lo) / (hi - lo)
    d.line([(box[0], ys), (box[2], ys)], fill=DIM, width=1)
    d.text((box[0] + 6, ys - 4), "start", fill=DIM, font=font(16), anchor="lb")
    color = GRN if pnl >= 0 else RED
    _line(d, vals, box, color, width=4, ymin=lo, ymax=hi)
    d.text((W - 48, 36), f"{equity:,.2f} USDT", fill=TXT, font=font(44, True), anchor="ra")
    d.text((W - 48, 92), f"{pnl:+,.2f} USDT  ({pct:+.2f}%) since start", fill=color, font=font(24), anchor="ra")
    foot = f"{open_positions} open position(s)" + (f"  ·  {note}" if note else "")
    d.text((48, H - 80), foot, fill=DIM, font=font(20))
    return _save(im, "equity")


def price_chart(symbol, candles, tf, ema_fast=None, ema_slow=None, hi_line=None, lo_line=None, entry=None, stop=None, title=None, note=""):
    """Close line of the last ~120 candles with optional EMAs / range lines / entry+stop."""
    cs = candles[-120:]
    closes = [c["c"] for c in cs]
    if len(closes) < 10:
        return None
    base = symbol[:-4] if symbol.endswith("USDT") else symbol
    chg = (closes[-1] / closes[0] - 1) * 100
    im, d = _card(title or f"{base}/USDT  ·  {tf} chart from the bot's scanner", f"last {len(cs)} candles, close price, {chg:+.1f}% over the window")
    box = (48, 210, W - 170, H - 110)
    series = [closes]
    if ema_fast:
        series.append([v for v in ema_fast[-len(cs):] if v is not None])
    if ema_slow:
        series.append([v for v in ema_slow[-len(cs):] if v is not None])
    flat = [v for s in series for v in s] + [v for v in (hi_line, lo_line, entry, stop) if v]
    lo, hi = min(flat), max(flat)
    pad = (hi - lo) * 0.08 or lo * 0.01
    lo, hi = lo - pad, hi + pad
    _grid(d, box, lo, hi)
    if ema_slow:
        _line(d, ema_slow[-len(cs):], box, PUR, width=2, ymin=lo, ymax=hi)
    if ema_fast:
        _line(d, ema_fast[-len(cs):], box, BLU, width=2, ymin=lo, ymax=hi)
    for lvl, col, lab in ((hi_line, YEL, "range high"), (lo_line, YEL, "range low"), (entry, GRN, "entry"), (stop, RED, "stop")):
        if lvl:
            y = box[3] - (box[3] - box[1]) * (lvl - lo) / (hi - lo)
            d.line([(box[0], y), (box[2], y)], fill=col, width=2)
            d.text((box[2] - 6, y - 4), f"{lab} {_fmt(lvl)}", fill=col, font=font(18), anchor="rb")
    _line(d, closes, box, TXT, width=3, ymin=lo, ymax=hi)
    d.text((W - 48, 36), f"{_fmt(closes[-1])}", fill=TXT, font=font(44, True), anchor="ra")
    d.text((W - 48, 92), f"{chg:+.1f}%", fill=GRN if chg >= 0 else RED, font=font(24), anchor="ra")
    leg = []
    if ema_fast:
        leg.append(("EMA fast", BLU))
    if ema_slow:
        leg.append(("EMA slow", PUR))
    x = 48
    for lab, col in leg:
        d.rectangle([x, H - 78, x + 22, H - 62], fill=col)
        d.text((x + 30, H - 70), lab, fill=DIM, font=font(18), anchor="lm")
        x += 150
    if note:
        d.text((x + 10, H - 70), note, fill=DIM, font=font(18), anchor="lm")
    return _save(im, base.lower())


def bar_chart(title, subtitle, items, unit="%"):
    """items: [(label, value)], horizontal bars sorted as given (max 10)."""
    items = items[:10]
    if not items:
        return None
    im, d = _card(title, subtitle)
    top, bottom = 170, H - 90
    rowh = (bottom - top) / len(items)
    vmax = max(abs(v) for _, v in items) or 1
    x0 = 300
    xmax = W - 200
    for i, (lab, v) in enumerate(items):
        y = top + i * rowh
        d.text((x0 - 16, y + rowh / 2), lab, fill=TXT, font=font(26, True), anchor="rm")
        w = (xmax - x0) * abs(v) / vmax
        col = GRN if v >= 0 else RED
        d.rounded_rectangle([x0, y + rowh * 0.22, x0 + w, y + rowh * 0.78], radius=6, fill=col)
        d.text((x0 + w + 14, y + rowh / 2), f"{v:+.1f}{unit}" if unit == "%" else f"{v:.4g}{unit}", fill=TXT, font=font(24), anchor="lm")
    return _save(im, "bars")
