# ---------------- Settings: edit these ----------------

# Wi-Fi (2.4 GHz networks only)
WIFI_SSID = "Siva"
WIFI_PASSWORD = "mahadev2025"

HOSTNAME = "epaper"        # reachable as http://epaper.local
API_KEY = ""               # if not empty, requests must send header  X-API-Key: <this>

# Shown until the first POST /qr (after that, the last one sent is remembered)
DEFAULT_URL = "https://youtube.com"
# Use \n for a new line. {name} placeholders are filled from POST fields, e.g. {bill}.
DEFAULT_MESSAGE = "To receive\nthe bill in\nWhatsApp, please\nscan the QR code"

# Text style used when a request doesn't say otherwise
DEFAULT_FONT = "courier"   # "courier" (Waveshare fonts) or "basic" (MicroPython's built-in font)
DEFAULT_SIZE = 20          # text height in px: courier 8,12,16,20,24,32,40,48 / basic 8,16,24,32,40,48
DEFAULT_BOLD = False
DEFAULT_ALIGN = "center"   # "center", "left" or "right"
DEFAULT_VALUES = {}        # starting values for {placeholders}, e.g. {"bill": "0001"}

MAX_URL_LEN = 200          # after placeholders are filled in
MAX_TEXT_LEN = 300         # all lines together

# Layout (orientation and border can also be changed per request)
DEFAULT_ORIENTATION = "portrait"   # "portrait", "landscape", "portrait_flipped", "landscape_flipped"
LINE_SPACING = 4           # extra pixels between text lines
QR_QUIET_ZONE = 4          # white border around the QR, in modules
BORDER_MARGIN = 2          # white gap between screen edge and border (px)
BORDER_WIDTH = 3           # default border thickness (px); 0 = no border
BORDER_PADDING = 3         # white gap between border and content (px)

# Wiring (ESP32-S3 GPIO numbers)
PIN_SCK = 12               # display CLK
PIN_MOSI = 11              # display DIN
PIN_CS = 10
PIN_DC = 9
PIN_RST = 8
PIN_BUSY = 7
