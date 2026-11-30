# ESP32-S3 e-Paper QR Display

A Wi-Fi connected e-Paper sign that shows a message and a QR code, updated through a simple HTTP API.
Built for counters and shops: send a bill number from your billing system and the display shows
*"Bill No: 1234 — scan to receive your bill on WhatsApp"* with a matching QR code.

Runs on **MicroPython** on an **ESP32-S3** driving a **Waveshare 3.52" e-Paper** (240 × 360, black/white).

---

## Contents

- [Features](#features)
- [Hardware](#hardware)
- [Wiring](#wiring)
- [Project structure](#project-structure)
- [Installation — Windows](#installation--windows)
- [Installation — Linux](#installation--linux)
- [Configuration](#configuration)
- [Running and stopping](#running-and-stopping)
- [API reference](#api-reference)
- [Examples](#examples)
- [Command-line client](#command-line-client)
- [How it works](#how-it-works)
- [Limits](#limits)
- [Troubleshooting](#troubleshooting)
- [Arduino (C++) version](#arduino-c-version)
- [Credits](#credits)

---

## Features

- **HTTP API** on your local network — `POST /qr` to change the screen, `GET /` to read it.
- **Placeholders** — write `{bill}`, `{amount}`, `{name}` … in the text or URL and send the values.
- **Templates are remembered** — set the layout once, then send only `{"bill": "1235"}`.
- **Fonts and sizes per line** — `courier` (8–48 px) or `basic` (8–48 px), bold, left/center/right.
- **Portrait or landscape** — text above the QR, or text left and QR right; flipped variants for either mounting.
- **Border on/off** — 1–10 px frame, or none.
- **Automatic layout** — text is word-wrapped and the QR code is drawn as large as the space allows.
- **Persistent** — the last layout is saved on the board and shown again after a power cut.
- **No backlight, no power to hold the image** — the picture stays even when unplugged.
- **Standard-library only** — the board needs nothing beyond MicroPython; the PC client needs only Python.

## Hardware

| Part | Notes |
|---|---|
| ESP32-S3 development board | Any ESP32-S3; tested with 8 MB PSRAM (ESP32-S3R8). Wi-Fi is 2.4 GHz only. |
| Waveshare 3.52" e-Paper HAT | Black/white, 240 × 360, SPI. 8-pin version (no PWR pin). |
| USB cable | Data-capable. Any 5 V USB supply works once set up. |

## Wiring

| e-Paper pin | ESP32-S3 | Function |
|---|---|---|
| VCC  | 3V3     | Power |
| GND  | GND     | Ground |
| DIN  | GPIO 11 | SPI MOSI |
| CLK  | GPIO 12 | SPI clock |
| CS   | GPIO 10 | Chip select |
| DC   | GPIO 9  | Data / command |
| RST  | GPIO 8  | Reset |
| BUSY | GPIO 7  | Busy (LOW while refreshing) |

Pins can be changed in `config.py`.

## Project structure

```
ESP32S3_QR_MicroPython/
├── main.py          # Board: web server, layout, rendering, state (runs on boot)
├── config.py        # Board: Wi-Fi, defaults, layout, pins  ← edit this
├── epd3in52.py      # Board: e-Paper driver (port of Waveshare's driver, BUSY fixed)
├── qr.py            # Board: QR encoder (byte mode, ECC M, versions 1–10)
├── font8.py … font24.py   # Board: Waveshare fonts 8/12/16/20/24 px
├── state.json       # Board: created automatically — last layout and values
├── upload.bat       # PC (Windows): copy files to the board and show output
├── upload.sh        # PC (Linux):   same as upload.bat
├── send_qr.py       # PC: command-line client for the API
└── README.md
```

---

## Installation — Windows

Use **Command Prompt**. If `python` is not recognised, use `py` (as below).

### 1. Install the tools
```bat
py -m pip install esptool mpremote
```

### 2. Download MicroPython
From <https://micropython.org/download/ESP32_GENERIC_S3/> download the latest **Releases** `.bin`
(e.g. `ESP32_GENERIC_S3-20260824-v1.29.0.bin`).

### 3. Flash MicroPython (once)
Close the Arduino IDE / any serial monitor, then:
```bat
cd %USERPROFILE%\Downloads
py -m esptool --chip esp32s3 --port COM11 erase-flash
py -m esptool --chip esp32s3 --port COM11 --baud 460800 write-flash 0 ESP32_GENERIC_S3-20260824-v1.29.0.bin
```
If it cannot connect: hold **BOOT**, tap **RESET**, release **BOOT**, retry.

After flashing, the board appears on a **new COM port** (MicroPython uses native USB). Find it with:
```bat
py -m mpremote devs
```

### 4. Configure and upload
Edit `config.py` (Wi-Fi name and password), then:
```bat
cd %USERPROFILE%\Documents\Arduino\ESP32S3_QR_MicroPython
upload.bat COM12
```

## Installation — Linux

Tested commands for Debian/Ubuntu; other distributions are noted.

### 1. Install the tools (in a virtual environment)
Recent distributions block system-wide `pip install`, so use a venv:
```bash
sudo apt install python3-venv          # Debian/Ubuntu (Fedora/Arch: included with python)
python3 -m venv ~/esp-venv
source ~/esp-venv/bin/activate
pip install esptool mpremote
```
Run `source ~/esp-venv/bin/activate` again in each new terminal (or use `pipx install esptool mpremote`).

### 2. Allow access to the serial port (once)
```bash
sudo usermod -aG dialout $USER          # Arch: uucp   Fedora: dialout
```
**Log out and back in** for this to take effect.

### 3. Find the port
Plug in the board:
```bash
ls /dev/ttyACM* /dev/ttyUSB*            # usually /dev/ttyACM0
```

### 4. Flash MicroPython (once)
```bash
cd ~/Downloads
esptool --chip esp32s3 --port /dev/ttyACM0 erase-flash
esptool --chip esp32s3 --port /dev/ttyACM0 --baud 460800 write-flash 0 ESP32_GENERIC_S3-20260824-v1.29.0.bin
```
(Older esptool versions use `esptool.py` and `erase_flash` / `write_flash`.)
If it cannot connect: hold **BOOT**, tap **RESET**, release **BOOT**, retry. Afterwards check the port again with `mpremote devs`.

### 5. Configure and upload
```bash
cd ESP32S3_QR_MicroPython
nano config.py                          # set WIFI_SSID and WIFI_PASSWORD
chmod +x upload.sh
./upload.sh /dev/ttyACM0
```

`http://epaper.local` works on Linux when Avahi is running (default on Ubuntu desktop); otherwise use the IP address.

---

## Configuration

All settings are in `config.py`:

| Setting | Default | Description |
|---|---|---|
| `WIFI_SSID`, `WIFI_PASSWORD` | — | Your 2.4 GHz Wi-Fi |
| `HOSTNAME` | `"epaper"` | mDNS name → `http://epaper.local` |
| `API_KEY` | `""` | If set, requests must send header `X-API-Key: <value>` |
| `DEFAULT_URL` | `"https://youtube.com"` | QR content before the first request |
| `DEFAULT_MESSAGE` | `"To receive\n…"` | Text before the first request |
| `DEFAULT_FONT` / `DEFAULT_SIZE` | `"courier"` / `20` | Style when a request doesn't give one |
| `DEFAULT_BOLD` / `DEFAULT_ALIGN` | `False` / `"center"` | |
| `DEFAULT_VALUES` | `{}` | Starting placeholder values |
| `MAX_URL_LEN` / `MAX_TEXT_LEN` | `200` / `300` | Input limits |
| `MIN_QR_SCALE` | `3` | Smallest QR square (px) allowed; protects scannability |
| `DEFAULT_ORIENTATION` | `"portrait"` | Starting orientation (changeable per request) |
| `LINE_SPACING` | `4` | Pixels between text rows |
| `BORDER_MARGIN` / `BORDER_WIDTH` / `BORDER_PADDING` | `2` / `3` / `3` | Starting border (changeable per request); `BORDER_WIDTH = 0` starts without one |
| `PIN_*` | see [Wiring](#wiring) | GPIO numbers |

After editing, run `upload.bat` / `upload.sh` again.

## Running and stopping

| Action | How |
|---|---|
| Start | Power the board (USB) or press **RESET** — `main.py` runs automatically |
| Stop | Unplug (the image stays), or open the REPL and press **Ctrl+C** |
| Restart | **RESET**, or **Ctrl+D** in the REPL |
| Watch output | `mpremote connect <port> repl` — leave with **Ctrl+]** (does not stop the board) |
| Upload changes | `upload.bat <port>` / `./upload.sh <port>` |

At startup the board prints its address:
```
Wi-Fi connected. IP address: 192.168.31.65
Also reachable as http://epaper.local
```

---

## API reference

Base URL: `http://<board-ip>` (port 80) or `http://epaper.local`. All responses are JSON. CORS is enabled.

### `GET /`
Returns what is on the screen.

**Response `200`**
```json
{
  "url": "https://wa.me/91XXXXXXXXXX?text=Bill%201235",
  "url_template": "https://wa.me/91XXXXXXXXXX?text=Bill%20{bill}",
  "lines": [
    {"text": "Bill No: {bill}", "font": "courier", "size": 20, "bold": false, "align": "center"},
    {"text": "Scan to receive", "font": "courier", "size": 20, "bold": false, "align": "center"}
  ],
  "values": {"bill": "1235"},
  "layout": {"orientation": "portrait", "border": true, "border_width": 3},
  "screen_text": ["Bill No: 1235", "Scan to receive"],
  "ip": "192.168.31.65",
  "fonts": {"courier": [8, 12, 16, 20, 24, 32, 40, 48], "basic": [8, 16, 24, 32, 40, 48]}
}
```

| Field | Description |
|---|---|
| `url` | QR content as shown (placeholders filled) |
| `url_template` | QR content as stored (with `{placeholders}`) |
| `lines` | Text lines as stored, with their style |
| `values` | Current placeholder values |
| `layout` | Orientation and border settings |
| `screen_text` | Rows actually on screen (after filling and word-wrap) |
| `ip` | Board IP |
| `fonts` | Available fonts and sizes |

### `POST /qr`
Changes the screen. **Every field is optional**; anything not sent keeps its current value.

**Headers:** `Content-Type: application/json` (or `application/x-www-form-urlencoded`). Add `X-API-Key` if `API_KEY` is set.

**Request body**

| Field | Type | Description |
|---|---|---|
| `url` | string | QR content. May contain `{placeholders}`. Max 200 chars after filling. |
| `message` | string | Text above the QR. `\n` = new line. Uses the request's style fields. `""` = no text. |
| `lines` | array | Alternative to `message`: one object per line (see below). |
| `font` | `"courier"` \| `"basic"` | Typeface |
| `size` | integer 8–48 | Text height in px; nearest available size is used |
| `bold` | boolean | Bold text |
| `align` | `"center"` \| `"left"` \| `"right"` | Horizontal alignment |
| `orientation` | `"portrait"` \| `"landscape"` \| `"portrait_flipped"` \| `"landscape_flipped"` | Portrait: text above QR. Landscape: text left, QR right. `_flipped` = rotated 180° |
| `border` | boolean | Show or hide the border |
| `border_width` | integer 0–10 | Border thickness in px; 1–10 also turns the border on, 0 turns it off |
| `values` | object | Placeholder values, e.g. `{"bill": "1234"}` |
| *any other field* | string/number | Also a placeholder value, e.g. `"bill": "1234"` fills `{bill}` |

**Line object** (inside `lines`)

| Field | Type | Description |
|---|---|---|
| `text` | string | **Required.** May contain `{placeholders}`. |
| `font`, `size`, `bold`, `align` | | Per-line style; falls back to the request-level style, then config defaults. |

**Rules**
- `lines` wins over `message` if both are sent.
- Style fields sent **without** `message`/`lines` restyle the current text.
- Values are merged with the stored ones; unknown `{placeholders}` are left as written.
- `orientation`, `border` and `border_width` are saved and apply to later requests until changed.
- Lines that fit are kept exactly (spacing preserved); longer lines are word-wrapped.

**Response `200`** — same fields as `GET /`, plus:
```json
{ "status": "ok", "note": "screen refreshes in about 8 seconds", "...": "..." }
```
The reply is sent immediately; the panel refreshes afterwards (≈ 8 s, flashes twice — normal).

**Errors**

| Status | When | Example `error` |
|---|---|---|
| `400` | Invalid input or doesn't fit | `request: size must be between 8 and 48` |
| | | `lines[0] needs a "text"` |
| | | `orientation must be one of: portrait, landscape, portrait_flipped, landscape_flipped` |
| | | `border_width must be between 0 and 10` |
| | | `text is too big for landscape next to a scannable QR code - ...` |
| | | `text is too big to leave room for a scannable QR code - use a smaller size or fewer lines` |
| | | `url too long after filling placeholders (max 200 characters)` |
| | | `body is not valid JSON` |
| `401` | `API_KEY` set and header missing/wrong | `missing or wrong X-API-Key header` |
| `404` | Unknown path | `use GET / or POST /qr` |
| `405` | Wrong method on `/qr` | `use POST /qr` |

Error body: `{"status": "error", "error": "<reason>"}`. On error the screen is not changed.

---

## Examples

Replace `192.168.31.65` with your board's IP (or use `epaper.local`).

**1. Set up a bill template** (do this once)
```json
{
  "url": "https://wa.me/91XXXXXXXXXX?text=Bill%20{bill}",
  "message": "Bill No: {bill}\nScan to receive\nyour bill on\nWhatsApp",
  "bill": "1234"
}
```

**2. Next customer — only the number**
```json
{"bill": "1235"}
```

**3. Big bold number, smaller text**
```json
{
  "lines": [
    {"text": "BILL #{bill}", "size": 32, "bold": true},
    {"text": "Scan to receive your", "size": 16},
    {"text": "bill on WhatsApp", "size": 16}
  ],
  "bill": "1237"
}
```

**4. UPI payment QR**
```json
{
  "url": "upi://pay?pa=yourshop@upi&pn=My%20Store&am={amount}&cu=INR&tn=Bill%20{bill}",
  "lines": [
    {"text": "PAY Rs {amount}", "size": 32, "bold": true},
    {"text": "Bill {bill}", "size": 20},
    {"text": "Scan with any UPI app", "size": 12}
  ],
  "bill": "1238", "amount": "450"
}
```

**5. Receipt layout**
```json
{
  "lines": [
    {"text": "MY STORE", "size": 24, "bold": true},
    {"text": "Bill No : {bill}", "size": 16, "align": "left"},
    {"text": "Date    : {date}", "size": 16, "align": "left"},
    {"text": "Amount  : Rs {amount}", "size": 16, "align": "left"},
    {"text": "Scan for e-bill", "size": 16}
  ],
  "bill": "1239", "date": "30-11-2026", "amount": "1,250"
}
```

**6. Restyle only**
```json
{"font": "basic", "size": 16, "bold": true}
```

**7. Landscape** (text left, QR right)
```json
{
  "orientation": "landscape",
  "lines": [
    {"text": "BILL", "size": 24, "bold": true},
    {"text": "#{bill}", "size": 32, "bold": true},
    {"text": "Scan to get it", "size": 16},
    {"text": "on WhatsApp", "size": 16}
  ],
  "bill": "1238"
}
```

**8. Border off / thicker border / back to portrait**
```json
{"border": false}
{"border_width": 7}
{"orientation": "portrait"}
```
If the display is mounted the other way up, use `"landscape_flipped"` or `"portrait_flipped"`.

Replace `91XXXXXXXXXX` with your WhatsApp number (country code + number, no `+`).

### Sending a request

**Linux / macOS (curl)**
```bash
curl -X POST http://192.168.31.65/qr -H "Content-Type: application/json" -d '{"bill":"1235"}'
curl http://192.168.31.65/
```

**Windows PowerShell**
```powershell
Invoke-RestMethod -Uri http://192.168.31.65/qr -Method Post -ContentType "application/json" -Body '{"bill":"1235"}'
Invoke-RestMethod -Uri http://192.168.31.65/
```
(In PowerShell `curl` is an alias for `Invoke-WebRequest`; use `curl.exe` or the command above.)

**Windows Command Prompt**
```bat
curl -X POST http://192.168.31.65/qr -H "Content-Type: application/json" -d "{\"bill\":\"1235\"}"
```

**Python**
```python
import json, urllib.request

def update_display(host="192.168.31.65", **fields):
    req = urllib.request.Request(f"http://{host}/qr", data=json.dumps(fields).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)

update_display(bill="1235")
```

**Postman** — `POST http://192.168.31.65/qr` → Body → raw → JSON → paste an example → Send.

---

## Command-line client

`send_qr.py` (Python 3, no dependencies) wraps the API:

```bash
py send_qr.py --bill 1235                                  # Windows (use python3 on Linux)
py send_qr.py --url "https://wa.me/91XXXXXXXXXX?text=Bill%20{bill}" \
              -m "Bill No: {bill}\nScan to receive" --bill 1234
py send_qr.py --line "BILL {bill}" --line "Scan me" --size 24 --bold
py send_qr.py --var amount=450 --var name=Arun
py send_qr.py --font basic --size 16 --align left
py send_qr.py --orientation landscape                     # or portrait / *_flipped
py send_qr.py --no-border                                 # --border, --border-width 6
py send_qr.py --json '{"lines":[{"text":"BILL {bill}","size":32,"bold":true}]}'
py send_qr.py --status
```
Options: `--host` (default `epaper.local`), `--key` (API key). Run `py send_qr.py -h` for all options.

---

## How it works

```
 PC / billing app ──HTTP──▶ ESP32-S3 (MicroPython) ──SPI──▶ e-Paper 240×360
                            1. parse & validate request
                            2. merge with saved template + values
                            3. fill {placeholders}
                            4. build QR code (qr.py)
                            5. draw border, text, QR (portrait or landscape canvas)
                               and rotate into the 10,800-byte panel buffer
                            6. save state.json, reply 200
                            7. wake panel → white refresh → image → refresh → sleep
```

- **Image format:** 1 bit per pixel, row-major, MSB = leftmost, 1 = white — 240 × 360 / 8 = 10,800 bytes
  (identical to `framebuf.MONO_HLSB`).
- **Layout (portrait):** inside the border (224 × 344 px; 240 × 360 without) the text rows are stacked
  at the top; the remaining height goes to the QR, using the largest whole-pixel module size that fits
  (minimum `MIN_QR_SCALE`). The group is centred vertically.
- **Layout (landscape):** drawn on a 360 × 240 canvas — text column on the left, QR on the right. The board
  picks a QR size of at least 60% of the height (when possible) that breaks the fewest lines.
- **Orientation:** the canvas is copied (portrait) or rotated 90° / 270° / 180° into the panel's
  240 × 360 buffer.
- **Refresh sequence** (from Waveshare's reference): reset → init → full white refresh → `0x50 = 0x17`
  → image → GC waveform → refresh → deep sleep. BUSY is **LOW while busy**.
- **QR:** byte mode, error-correction level M, smallest version that fits (1–10), mask chosen by penalty score.
- **Fonts:** `courier` = Waveshare Font8/12/16/20/24 (drawn at 2× for 32/40/48 px);
  `basic` = MicroPython's built-in 8×8 font scaled 1–6×.

## Limits

| Item | Limit |
|---|---|
| URL (after placeholders) | 200 characters |
| Text (all lines) | 300 characters |
| Rows after wrapping | 12 |
| Placeholder values | 20 values, 60 characters each |
| Characters | ASCII 32–126 only (others shown as `?`; write "Rs" instead of ₹) |
| Refresh time | ≈ 8 s per update (requests during a refresh wait) |
| Network | Local network only (no internet access to the board) |

Characters per line (portrait, inside the default border; landscape fits fewer because the QR shares the width):

| Size (px) | 12 | 16 | 20 | 24 | 32 | 40 | 48 |
|---|---|---|---|---|---|---|---|
| courier | 32 | 20 | 16 | 13 | 10 | 8 | 6 |
| basic | – | 14 | – | 9 | 7 | 5 | 4 |

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `failed to access COMxx` / port busy | Wrong port or in use. `mpremote devs`; close Thonny / Arduino Serial Monitor / screen. |
| Linux: `Permission denied: /dev/ttyACM0` | `sudo usermod -aG dialout $USER`, then log out and in. |
| `Python was not found` (Windows) | Use `py` instead of `python`. |
| Linux: `externally-managed-environment` | Use the venv from [Installation — Linux](#installation--linux). |
| Not reachable from PC | Use the IP printed at startup; PC and board must be on the same Wi-Fi. |
| Wi-Fi never connects | Check `config.py`; the ESP32 supports **2.4 GHz** only. |
| PowerShell `Cannot bind parameter 'Headers'` | Use `Invoke-RestMethod` (see Examples) or `curl.exe`. |
| `{"bill": …}` accepted but text unchanged | The current text has no `{bill}`. Send a template first (Example 1). |
| `BUSY timeout` in output | Check BUSY wire (GPIO 7), VCC/GND, ribbon cable seated and latched. |
| `busy release after 0 ms`, no image | BUSY stuck HIGH — check BUSY wire. |
| Screen never flickers | Check DIN/CLK/CS/DC/RST wiring and power. |
| `KeyboardInterrupt` in output | Ctrl+C was pressed in the REPL. Press Ctrl+D to restart. Leave the REPL with Ctrl+]. |
| `text is too big … scannable QR` | Smaller `size`, fewer lines, or shorter URL. In landscape, sizes 12–24 work best. |
| Landscape/portrait shows upside down | Use `"landscape_flipped"` / `"portrait_flipped"`. |

## Arduino (C++) version

The same project (earlier API: `url` and `message` only) exists as an Arduino sketch in
`ESP32S3_QR_Display/`. Uploading it from the Arduino IDE replaces MicroPython; flash MicroPython again
to return. Board: *ESP32S3 Dev Module*, *USB CDC On Boot: Enabled*.

## Credits

- e-Paper driver and fonts derived from the **Waveshare** e-Paper reference code
  (fonts © STMicroelectronics, BSD-style licence; driver under Waveshare's MIT-style licence).
- QR encoder written for this project, following ISO/IEC 18004.
- Runs on [MicroPython](https://micropython.org).
