# ESP32-S3 + Waveshare 3.52" e-Paper: text + QR code, fully set over Wi-Fi (MicroPython)
#
# HTTP API (port 80)
#   GET  /    -> current layout, values, available fonts, IP
#   POST /qr  -> JSON. Every field is optional; anything left out keeps its previous value.
#
#     {
#       "url":     "https://wa.me/91XXXXXXXXXX?text=Bill%20{bill}",   QR content (placeholders allowed)
#       "message": "Bill No: {bill}\nScan to get it\non WhatsApp",     text above the QR, \n = new line
#       "bill":    "1234",               any other field fills the matching {placeholder}
#       "font":    "courier" | "basic",  typeface for the message
#       "size":    8 - 48,               text height in pixels (nearest available size is used)
#       "bold":    true | false,
#       "align":   "center" | "left" | "right",
#       "lines":   [ {"text": "Bill No: {bill}", "size": 24, "bold": true},
#                    {"text": "Scan to receive it", "font": "basic", "size": 16} ],
#       "orientation":  "portrait" | "landscape" | "portrait_flipped" | "landscape_flipped",
#       "border":       true | false,
#       "border_width": 1 - 10           (pixels; also turns the border on)
#     }
#
#   Portrait: text on top, QR below. Landscape: text on the left, QR on the right.
#   "lines" gives each line its own font/size/bold/align (instead of "message").
#   Style fields sent without "message"/"lines" restyle the current text.
#   Sending only {"bill": "1235"} keeps the layout and just changes the number.
#   Replies at once; the screen refreshes over the next ~8 s.
#   Layout and values are saved in state.json and shown again after a restart.
# Settings (Wi-Fi, defaults, border, pins) are in config.py.

import gc
import json
import socket
import time

import framebuf
import network
from machine import Pin

import config
import qr
from epd3in52 import EPD, WIDTH, HEIGHT, BUFFER_SIZE

STATE_FILE = "state.json"


def cfg(name, default):
    return getattr(config, name, default)


DEFAULT_FONT = cfg("DEFAULT_FONT", "courier")
DEFAULT_SIZE = cfg("DEFAULT_SIZE", 20)
DEFAULT_BOLD = cfg("DEFAULT_BOLD", False)
DEFAULT_ALIGN = cfg("DEFAULT_ALIGN", "center")
MAX_URL_LEN = cfg("MAX_URL_LEN", 200)
MAX_TEXT_LEN = cfg("MAX_TEXT_LEN", 300)
MAX_LINES = 12
MIN_QR_SCALE = cfg("MIN_QR_SCALE", 3)   # smallest QR square in px that still scans well

# ---------------- fonts ----------------
# courier: Waveshare fonts (font8/12/16/20/24.py), also drawn at 2x for 32-48 px
# basic:   MicroPython's built-in 8x8 font, scaled 1x-6x (8-48 px)
COURIER_BASE = {8: "font8", 12: "font12", 16: "font16", 20: "font20", 24: "font24"}
_font_cache = {}


def _courier_module(base):
    name = COURIER_BASE[base]
    if name not in _font_cache:
        _font_cache[name] = __import__(name)
    return _font_cache[name]


def font_sizes(font):
    if font == "basic":
        return [8 * s for s in range(1, 7)]
    sizes = set()
    for base in COURIER_BASE:
        for scale in (1, 2):
            if base * scale <= 48:
                sizes.add(base * scale)
    return sorted(sizes)


def pick_font(font, size):
    """Return (font, base, scale, char_w, char_h) for the nearest available size."""
    if font == "basic":
        scale = max(1, min(6, (size + 4) // 8))
        return ("basic", 8, scale, 8 * scale, 8 * scale)
    best = None
    for base in sorted(COURIER_BASE):
        for scale in (1, 2):
            h = base * scale
            if h > 48:
                continue
            d = abs(h - size)
            if best is None or d < best[0] or (d == best[0] and scale < best[2]):
                best = (d, base, scale)
    _, base, scale = best
    mod = _courier_module(base)
    return ("courier", base, scale, mod.WIDTH * scale, mod.HEIGHT * scale)


# ---------------- drawing ----------------
# buf is what the panel shows: 240 x 360 (portrait), 1 = white, 0 = black.
# Portrait layouts are drawn on a 240 x 360 canvas, landscape layouts on a 360 x 240
# canvas; the canvas is then copied / rotated into buf (see to_panel()).
buf = bytearray(BUFFER_SIZE)
_pbuf = bytearray(BUFFER_SIZE)
_lbuf = bytearray(BUFFER_SIZE)
_pfb = framebuf.FrameBuffer(_pbuf, WIDTH, HEIGHT, framebuf.MONO_HLSB)
_lfb = framebuf.FrameBuffer(_lbuf, HEIGHT, WIDTH, framebuf.MONO_HLSB)
WHITE, BLACK = 1, 0
ORIENTATIONS = ("portrait", "landscape", "portrait_flipped", "landscape_flipped")

fb = _pfb                 # current canvas, chosen by render()
CW, CH = WIDTH, HEIGHT    # current canvas size


def _rev8(b):
    r = 0
    for i in range(8):
        r = (r << 1) | ((b >> i) & 1)
    return r


_REV = bytes([_rev8(i) for i in range(256)])     # bit-reversed bytes, for 180-degree flips


def to_panel(orientation):
    """Copy the canvas into buf in the panel's own (portrait) orientation."""
    if orientation == "portrait":
        buf[:] = _pbuf
    elif orientation == "portrait_flipped":                # rotate 180
        n = BUFFER_SIZE
        for i in range(n):
            buf[i] = _REV[_pbuf[n - 1 - i]]
    else:                                                  # landscape: rotate 90 / 270
        flipped = orientation == "landscape_flipped"
        buf[:] = b"\xff" * BUFFER_SIZE
        src = _lbuf
        stride = HEIGHT // 8                               # 45 bytes per landscape row
        pstride = WIDTH // 8                               # 30 bytes per panel row
        for ly in range(WIDTH):
            base = ly * stride
            for bx in range(stride):
                bits = src[base + bx]
                if bits == 0xFF:
                    continue                               # 8 white pixels
                for bit in range(8):
                    if not bits & (0x80 >> bit):
                        lx = bx * 8 + bit
                        if flipped:
                            px, py = ly, HEIGHT - 1 - lx
                        else:
                            px, py = WIDTH - 1 - ly, lx
                        i = py * pstride + (px >> 3)
                        buf[i] &= 0xFF ^ (0x80 >> (px & 7))


def draw_border(width):
    if width <= 0:
        return
    m = config.BORDER_MARGIN
    for t in range(width):
        fb.rect(m + t, m + t, CW - 2 * (m + t), CH - 2 * (m + t), BLACK)


def ascii_only(s):
    return "".join(ch if 32 <= ord(ch) <= 126 else "?" for ch in s)


def draw_text_courier(x, y, text, base, scale, bold):
    mod = _courier_module(base)
    bpr, h, w = mod.BYTES_PER_ROW, mod.HEIGHT, mod.WIDTH
    data = mod.DATA
    for ch in text:
        base_i = (ord(ch) - mod.FIRST) * h * bpr
        for row in range(h):
            for col in range(w):
                if data[base_i + row * bpr + (col >> 3)] & (0x80 >> (col & 7)):
                    px, py = x + col * scale, y + row * scale
                    fb.fill_rect(px, py, scale, scale, BLACK)
                    if bold:
                        fb.fill_rect(px + 1, py, scale, scale, BLACK)
        x += w * scale


def draw_text_basic(x, y, text, scale, bold):
    tmp = framebuf.FrameBuffer(bytearray(len(text) * 8), len(text) * 8, 8, framebuf.MONO_HLSB)
    tmp.fill(0)
    tmp.text(text, 0, 0, 1)
    for row in range(8):
        for col in range(len(text) * 8):
            if tmp.pixel(col, row):
                px, py = x + col * scale, y + row * scale
                fb.fill_rect(px, py, scale, scale, BLACK)
                if bold:
                    fb.fill_rect(px + 1, py, scale, scale, BLACK)


def wrap(text, max_chars):
    """Word-wrap one line of text to max_chars per row."""
    if len(text) <= max_chars:
        return [text.rstrip()]                            # fits: keep spacing exactly as sent
    rows, line = [], ""
    for w in text.split():
        while len(w) > max_chars:                         # a word longer than a row
            if line:
                rows.append(line)
                line = ""
            rows.append(w[:max_chars])
            w = w[max_chars:]
        if not line:
            line = w
        elif len(line) + 1 + len(w) <= max_chars:
            line += " " + w
        else:
            rows.append(line)
            line = w
    if line:
        rows.append(line)
    return rows or [""]                                   # keep empty lines as spacing


# ---------------- placeholders ----------------
def fill(template, values):
    """Replace {name} with values[name]. Unknown placeholders are left as they are."""
    out, i = "", 0
    while True:
        a = template.find("{", i)
        if a < 0:
            return out + template[i:]
        b = template.find("}", a + 1)
        if b < 0:
            return out + template[i:]
        key = template[a + 1:b]
        out += template[i:a]
        out += values[key] if key in values else template[a:b + 1]
        i = b + 1


# ---------------- layout ----------------
def layout_rows(lines, values, width):
    """Turn line specs into drawable rows (text, font info, align, bold) for a column width."""
    rows = []
    for spec in lines:
        f = pick_font(spec["font"], spec["size"])
        max_chars = max(1, width // f[3])
        text = ascii_only(fill(spec["text"], values))
        for row in wrap(text, max_chars):
            rows.append((row, f, spec["align"], spec["bold"]))
    return rows


def rows_height(rows):
    if not rows:
        return 0
    return sum(r[1][4] for r in rows) + config.LINE_SPACING * (len(rows) - 1)


def draw_rows(rows, x0, width, y):
    for text, f, align, bold in rows:
        kind, base, fscale, cw, ch = f
        w = len(text) * cw
        if align == "left":
            x = x0
        elif align == "right":
            x = x0 + width - w
        else:
            x = x0 + (width - w) // 2
        if kind == "basic":
            draw_text_basic(x, y, text, fscale, bold)
        else:
            draw_text_courier(x, y, text, base, fscale, bold)
        y += ch + config.LINE_SPACING


def draw_qr(code, x, y, scale):
    """Draw the QR with its quiet zone; (x, y) is the top-left of the quiet zone."""
    q = config.QR_QUIET_ZONE * scale
    for yy in range(code.size):
        for xx in range(code.size):
            if code.get(xx, yy):
                fb.fill_rect(x + q + xx * scale, y + q + yy * scale, scale, scale, BLACK)


def render(state):
    """Draw border + text + QR for this state into buf. Raises ValueError if it doesn't fit."""
    global fb, CW, CH
    values = state["values"]
    lay = state["layout"]
    url = fill(state["url"], values)
    if not url:
        raise ValueError("url is empty")
    if len(url) > MAX_URL_LEN:
        raise ValueError("url too long after filling placeholders (max %d characters)" % MAX_URL_LEN)
    code = qr.QR(url)

    orientation = lay["orientation"]
    landscape = orientation.startswith("landscape")
    if landscape:
        fb, CW, CH = _lfb, HEIGHT, WIDTH                   # 360 x 240
    else:
        fb, CW, CH = _pfb, WIDTH, HEIGHT                   # 240 x 360
    bw = lay["border_width"] if lay["border"] else 0
    inset = config.BORDER_MARGIN + bw + config.BORDER_PADDING if bw > 0 else 0
    cw, ch = CW - 2 * inset, CH - 2 * inset                # content area
    total = code.size + 2 * config.QR_QUIET_ZONE           # QR width in modules
    lines = state["lines"]

    if not landscape:
        # text on top, QR below, group centred vertically
        rows = layout_rows(lines, values, cw)
        if len(rows) > MAX_LINES:
            raise ValueError("too many lines (max %d after wrapping) - use a smaller size or less text" % MAX_LINES)
        text_h = rows_height(rows)
        scale = min(cw, ch - text_h) // total
        if scale < MIN_QR_SCALE:
            raise ValueError("text is too big to leave room for a scannable QR code - use a smaller size or fewer lines")
        qr_px = total * scale
        top = inset + (ch - (text_h + qr_px)) // 2
        fb.fill(WHITE)
        draw_border(bw)
        draw_rows(rows, inset, cw, top)
        draw_qr(code, (CW - qr_px) // 2, top + text_h, scale)
    else:
        # text on the left, QR on the right
        max_scale = min(cw, ch) // total
        has_text = any(l["text"] for l in lines)
        if not has_text:
            rows, scale, tw = [], max_scale, 0
            if scale < MIN_QR_SCALE:
                raise ValueError("QR code doesn't fit - shorten the url")
        else:
            candidates = []                                # (scale, rows, text width), biggest QR first
            for sc in range(max_scale, MIN_QR_SCALE - 1, -1):
                tw = cw - total * sc
                if tw < 8:
                    continue
                r = layout_rows(lines, values, tw)
                if len(r) <= MAX_LINES and rows_height(r) <= ch:
                    candidates.append((sc, r, tw))
            if not candidates:
                raise ValueError("text is too big for landscape next to a scannable QR code - use a smaller size or fewer lines")
            # Prefer layouts where the QR is at least 60% of the height; among those, the one
            # with the fewest line breaks (then the biggest QR).
            big = [c for c in candidates if total * c[0] * 10 >= ch * 6] or candidates
            fewest = min(len(c[1]) for c in big)
            scale, rows, tw = [c for c in big if len(c[1]) == fewest][0]
        qr_px = total * scale
        fb.fill(WHITE)
        draw_border(bw)
        if rows:
            draw_rows(rows, inset, tw, inset + (ch - rows_height(rows)) // 2)
            qr_x = inset + cw - qr_px
        else:
            qr_x = (CW - qr_px) // 2
        draw_qr(code, qr_x, inset + (ch - qr_px) // 2, scale)
        text_h = rows_height(rows)

    to_panel(orientation)
    print("%s, border %d px: %d rows (%d px), QR version %d (%d modules), scale %d px, size %d px"
          % (orientation, bw, len(rows), text_h, code.version, code.size, scale, total * scale))
    return url, [r[0] for r in rows]


# ---------------- state ----------------
def make_spec(text, font=None, size=None, bold=None, align=None):
    return {"text": text,
            "font": font or DEFAULT_FONT,
            "size": DEFAULT_SIZE if size is None else size,
            "bold": DEFAULT_BOLD if bold is None else bold,
            "align": align or DEFAULT_ALIGN}


def default_layout():
    bw = config.BORDER_WIDTH
    return {"orientation": cfg("DEFAULT_ORIENTATION", "portrait"),
            "border": bw > 0,
            "border_width": bw if bw > 0 else 3}


def default_state():
    return {"url": config.DEFAULT_URL,
            "lines": [make_spec(t) for t in config.DEFAULT_MESSAGE.split("\n")],
            "values": dict(cfg("DEFAULT_VALUES", {})),
            "layout": default_layout()}


def load_state():
    try:
        with open(STATE_FILE) as f:
            s = json.load(f)
    except (OSError, ValueError):
        return default_state()
    if "lines" not in s:                                  # older state.json: {"url", "message"}
        s["lines"] = [make_spec(t) for t in s.get("message", config.DEFAULT_MESSAGE).split("\n")]
    s.setdefault("url", config.DEFAULT_URL)
    s.setdefault("values", {})
    lay = default_layout()
    lay.update(s.get("layout") or {})
    s["layout"] = lay
    return s


def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump({"url": state["url"], "lines": state["lines"], "values": state["values"],
                   "layout": state["layout"]}, f)


# ---------------- request -> new state ----------------
RESERVED = ("url", "message", "lines", "font", "size", "bold", "align", "values",
            "orientation", "border", "border_width")
FONTS = ("courier", "basic")
ALIGNS = ("center", "left", "right")


def to_bool(v):
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "on")
    return bool(v)


def check_style(d, where):
    """Validate optional font/size/bold/align in dict d. Returns them (None if missing)."""
    font, size, bold, align = d.get("font"), d.get("size"), d.get("bold"), d.get("align")
    if font is not None and font not in FONTS:
        raise ValueError('%s: font must be "courier" or "basic"' % where)
    if size is not None:
        try:
            size = int(size)
        except (TypeError, ValueError):
            raise ValueError("%s: size must be a number" % where)
        if not 8 <= size <= 48:
            raise ValueError("%s: size must be between 8 and 48" % where)
    if bold is not None:
        bold = to_bool(bold)
    if align is not None and align not in ALIGNS:
        raise ValueError('%s: align must be "center", "left" or "right"' % where)
    return font, size, bold, align


def apply_request(state, fields):
    """Build the new state from the current one plus the request. Raises ValueError."""
    new = {"url": state["url"], "lines": [dict(l) for l in state["lines"]],
           "values": dict(state["values"]), "layout": dict(state["layout"])}

    # orientation and border
    if "orientation" in fields:
        o = str(fields["orientation"]).strip().lower().replace("-", "_").replace(" ", "_")
        if o not in ORIENTATIONS:
            raise ValueError('orientation must be one of: ' + ", ".join(ORIENTATIONS))
        new["layout"]["orientation"] = o
    if "border_width" in fields:
        try:
            bwv = int(fields["border_width"])
        except (TypeError, ValueError):
            raise ValueError("border_width must be a number")
        if not 0 <= bwv <= 10:
            raise ValueError("border_width must be between 0 and 10")
        if bwv == 0:
            new["layout"]["border"] = False
        else:
            new["layout"]["border_width"] = bwv
            new["layout"]["border"] = True
    if "border" in fields:
        new["layout"]["border"] = to_bool(fields["border"])

    if "url" in fields:
        new["url"] = str(fields["url"]).strip()

    # placeholder values: "values": {...} and any other top-level field
    vals = fields.get("values") or {}
    if not isinstance(vals, dict):
        raise ValueError('"values" must be an object like {"bill": "1234"}')
    for k in fields:
        if k not in RESERVED:
            vals[k] = fields[k]
    for k in vals:
        v = vals[k]
        if isinstance(v, (dict, list)) or v is None:
            raise ValueError('value for "%s" must be text or a number' % k)
        v = str(v)
        if len(v) > 60:
            raise ValueError('value for "%s" is too long (max 60 characters)' % k)
        new["values"][k] = v
    if len(new["values"]) > 20:
        raise ValueError("too many placeholder values (max 20)")

    font, size, bold, align = check_style(fields, "request")

    if "lines" in fields:
        lines = fields["lines"]
        if not isinstance(lines, list) or not lines:
            raise ValueError('"lines" must be a list like [{"text": "..."}]')
        specs = []
        for i, l in enumerate(lines):
            if isinstance(l, str):
                l = {"text": l}
            if not isinstance(l, dict) or "text" not in l:
                raise ValueError('lines[%d] needs a "text"' % i)
            lf, ls, lb, la = check_style(l, "lines[%d]" % i)
            specs.append(make_spec(str(l["text"]),
                                   lf or font, ls if ls is not None else size,
                                   lb if lb is not None else bold, la or align))
        new["lines"] = specs
    elif "message" in fields:
        msg = str(fields["message"])
        new["lines"] = [make_spec(t, font, size, bold, align) for t in msg.split("\n")] if msg else []
    else:                                                 # restyle the current text
        for l in new["lines"]:
            if font is not None:
                l["font"] = font
            if size is not None:
                l["size"] = size
            if bold is not None:
                l["bold"] = bold
            if align is not None:
                l["align"] = align

    if sum(len(l["text"]) for l in new["lines"]) > MAX_TEXT_LEN:
        raise ValueError("text too long (max %d characters in total)" % MAX_TEXT_LEN)
    return new


# ---------------- Wi-Fi ----------------
wlan = network.WLAN(network.STA_IF)


def connect_wifi(timeout_s=20):
    wlan.active(True)
    try:
        network.hostname(config.HOSTNAME)              # also enables http://epaper.local
    except Exception:
        pass
    if not wlan.isconnected():
        print('Connecting to Wi-Fi "%s"' % config.WIFI_SSID, end="")
        wlan.connect(config.WIFI_SSID, config.WIFI_PASSWORD)
        start = time.time()
        while not wlan.isconnected() and time.time() - start < timeout_s:
            print(".", end="")
            time.sleep(0.5)
        print()
    if wlan.isconnected():
        print("Wi-Fi connected. IP address:", wlan.ifconfig()[0])
        print("Also reachable as http://%s.local" % config.HOSTNAME)
    else:
        print("Wi-Fi not connected - check WIFI_SSID / WIFI_PASSWORD in config.py (2.4 GHz only). Will retry.")


def ip():
    return wlan.ifconfig()[0] if wlan.isconnected() else ""


# ---------------- HTTP ----------------
def unquote_plus(s):
    b = s.replace("+", " ").encode()
    out = bytearray()
    i = 0
    while i < len(b):
        if b[i] == 37 and i + 2 < len(b):                # '%XX'
            try:
                out.append(int(bytes(b[i + 1:i + 3]).decode(), 16))
                i += 3
                continue
            except ValueError:
                pass
        out.append(b[i])
        i += 1
    return out.decode()


def parse_form(body):
    fields = {}
    for pair in body.split("&"):
        if "=" in pair:
            k, v = pair.split("=", 1)
            fields[unquote_plus(k)] = unquote_plus(v)
    return fields


def read_request(conn):
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = conn.recv(512)
        if not chunk:
            break
        data += chunk
        if len(data) > 8192:
            raise ValueError("headers too large")
    split = data.find(b"\r\n\r\n")
    if split < 0:
        raise ValueError("incomplete request")
    head, body = data[:split], data[split + 4:]
    lines = head.decode().split("\r\n")
    method, path = lines[0].split(" ")[:2]
    headers = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip().lower()] = v.strip()
    length = int(headers.get("content-length", "0"))
    if length > 8192:
        raise ValueError("body too large")
    while len(body) < length:
        chunk = conn.recv(length - len(body))
        if not chunk:
            break
        body += chunk
    return method, path, headers, body.decode()


def send(conn, code, obj=None):
    reason = {200: "OK", 204: "No Content", 400: "Bad Request", 401: "Unauthorized",
              404: "Not Found", 405: "Method Not Allowed"}.get(code, "OK")
    body = json.dumps(obj) if obj is not None else ""
    conn.sendall(("HTTP/1.1 %d %s\r\n"
                  "Content-Type: application/json\r\n"
                  "Access-Control-Allow-Origin: *\r\n"
                  "Access-Control-Allow-Methods: GET, POST, OPTIONS\r\n"
                  "Access-Control-Allow-Headers: Content-Type, X-API-Key\r\n"
                  "Content-Length: %d\r\n"
                  "Connection: close\r\n\r\n" % (code, reason, len(body))).encode() + body.encode())


def error(conn, code, msg):
    send(conn, code, {"status": "error", "error": msg})


def describe(state, shown_url, shown_rows):
    return {"url": shown_url, "url_template": state["url"],
            "lines": state["lines"], "values": state["values"], "layout": state["layout"],
            "screen_text": shown_rows, "ip": ip(),
            "fonts": {f: font_sizes(f) for f in FONTS}}


def handle(conn, ctx):
    """Returns True if the screen needs updating."""
    method, path, headers, body = read_request(conn)
    path = path.split("?")[0]

    if method == "OPTIONS":
        send(conn, 204)
        return False
    if config.API_KEY and headers.get("x-api-key") != config.API_KEY:
        error(conn, 401, "missing or wrong X-API-Key header")
        return False

    if path == "/" and method == "GET":
        send(conn, 200, describe(ctx["state"], ctx["shown_url"], ctx["shown_rows"]))
        return False
    if path != "/qr":
        error(conn, 404, "use GET / or POST /qr")
        return False
    if method != "POST":
        error(conn, 405, "use POST /qr")
        return False

    if "application/x-www-form-urlencoded" in headers.get("content-type", ""):
        fields = parse_form(body)
    else:
        try:
            fields = json.loads(body) if body else {}
        except ValueError:
            error(conn, 400, "body is not valid JSON")
            return False
        if not isinstance(fields, dict):
            error(conn, 400, 'send a JSON object like {"url":"https://..."}')
            return False

    try:
        new_state = apply_request(ctx["state"], fields)
        shown_url, shown_rows = render(new_state)
    except ValueError as e:
        error(conn, 400, str(e))
        return False

    ctx["state"], ctx["shown_url"], ctx["shown_rows"] = new_state, shown_url, shown_rows
    save_state(new_state)
    print("POST /qr  url=" + shown_url)
    reply = describe(new_state, shown_url, shown_rows)
    reply["status"] = "ok"
    reply["note"] = "screen refreshes in about 8 seconds"
    send(conn, 200, reply)
    return True


def main():
    print()
    print("==========================")
    print("ESP32-S3 QR CODE SERVICE (MicroPython)")
    print("==========================")

    epd = EPD(sck=config.PIN_SCK, mosi=config.PIN_MOSI, cs=config.PIN_CS,
              dc=config.PIN_DC, rst=config.PIN_RST, busy=config.PIN_BUSY)

    ctx = {"state": load_state(), "shown_url": "", "shown_rows": []}
    try:
        ctx["shown_url"], ctx["shown_rows"] = render(ctx["state"])
    except ValueError as e:
        print("Saved layout can't be shown (%s) - using defaults" % e)
        ctx["state"] = default_state()
        ctx["shown_url"], ctx["shown_rows"] = render(ctx["state"])
    print("Updating e-Paper...")
    epd.show(buf)
    print("e-Paper updated, panel asleep.")

    connect_wifi()

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind(("0.0.0.0", 80))
    server.listen(2)
    server.settimeout(1)
    print("API ready:")
    print("  GET  http://%s/" % ip())
    print('  POST http://%s/qr   body: {"url":"https://...", "bill":"1234"}' % ip())

    was_connected = wlan.isconnected()
    last_retry = time.time()
    while True:
        try:
            conn, addr = server.accept()
        except OSError:
            conn = None                                  # timeout: no request this second

        if conn:
            update = False
            try:
                conn.settimeout(5)
                update = handle(conn, ctx)
            except Exception as e:
                print("Request error:", e)
                try:
                    error(conn, 400, "bad request")
                except Exception:
                    pass
            finally:
                conn.close()
            if update:
                print("Updating e-Paper...")
                epd.show(buf)
                print("e-Paper updated, panel asleep.")
            gc.collect()

        # keep Wi-Fi up, and print the IP whenever it (re)connects
        connected = wlan.isconnected()
        if connected and not was_connected:
            print("Wi-Fi connected. IP address:", ip())
        if not connected and time.time() - last_retry > 30:
            last_retry = time.time()
            print("Wi-Fi lost, reconnecting...")
            try:
                wlan.connect(config.WIFI_SSID, config.WIFI_PASSWORD)
            except OSError:
                pass
        was_connected = connected


def start_allowed(seconds=3):
    """Safe start: a few seconds to stay in the REPL before the service takes over.
    Press Ctrl+C, or press and hold the BOOT button, during this time.
    (Holding BOOT *while* pressing RESET puts the chip in download mode instead.)"""
    print()
    print("Starting in %d s - press Ctrl+C or hold the BOOT button to stay in the REPL." % seconds)
    try:
        boot = Pin(0, Pin.IN, Pin.PULL_UP)
    except Exception:
        boot = None
    for _ in range(seconds * 20):
        if boot is not None and boot.value() == 0:
            print("BOOT button held - not starting. Type  import main  to start, or press RESET.")
            return False
        time.sleep_ms(50)
    return True


if start_allowed():
    main()
