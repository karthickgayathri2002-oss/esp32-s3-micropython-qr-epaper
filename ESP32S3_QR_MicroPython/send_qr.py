"""
Update the ESP32-S3 e-Paper QR display from the command line.
Every option is optional - anything you leave out keeps its current value on the display.

Examples:
  py send_qr.py --bill 1235                                   # just change the bill number
  py send_qr.py --url "https://wa.me/91XXXXXXXXXX?text=Bill%20{bill}" --bill 1234 \
                --message "Bill No: {bill}\nScan to receive\nyour bill on WhatsApp"
  py send_qr.py --font basic --size 16 --bold                 # restyle the current text
  py send_qr.py --line "BILL {bill}" --line "Scan to receive it" --bill A-77 --size 16
  py send_qr.py --var amount=450 --var name=Arun              # fill {amount} and {name}
  py send_qr.py --json "{\"lines\":[{\"text\":\"BILL {bill}\",\"size\":32,\"bold\":true}],\"bill\":\"9\"}"
  py send_qr.py --orientation landscape                       # text left, QR right
  py send_qr.py --orientation portrait --no-border            # portrait without border
  py send_qr.py --border-width 6                              # thicker border (turns it on)
  py send_qr.py --status                                      # show what is on the screen

Placeholders: write {name} in --url, --message or --line text; fill it with --bill or --var name=value.
Fonts: courier (sizes 8,12,16,20,24,32,40,48) or basic (8,16,24,32,40,48).
Orientation: portrait, landscape, portrait_flipped, landscape_flipped.

Uses only the Python standard library - nothing to install.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request

DISPLAY_HOST = "epaper.local"    # or the board's IP, e.g. "192.168.31.65"
TIMEOUT_S = 15


def call(host, path, payload=None, key=None):
    url = "http://%s%s" % (host, path)
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if key:
        headers["X-API-Key"] = key
    req = urllib.request.Request(url, data=data, headers=headers,
                                 method="POST" if payload is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:            # 400 / 401 etc. - the board explains why
        body = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(body)
        except ValueError:
            return e.code, {"error": body}
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        sys.exit("Could not reach the display at %s: %s\n"
                 "Check the board is powered, on the same Wi-Fi as this PC, and the address "
                 "is right (try --host with the IP it printed)." % (url, getattr(e, "reason", e)))


def show(body):
    print("  url:    %s" % body.get("url"))
    if body.get("url_template") and body.get("url_template") != body.get("url"):
        print("  (template: %s)" % body["url_template"])
    print("  screen:")
    for row in body.get("screen_text", []):
        print("    | %s" % row)
    styles = ["%s %dpx%s%s" % (l["font"], l["size"], " bold" if l["bold"] else "",
                               "" if l["align"] == "center" else " " + l["align"])
              for l in body.get("lines", [])]
    if styles:
        print("  line styles: " + ", ".join(styles))
    if body.get("values"):
        print("  values: " + ", ".join("%s=%s" % kv for kv in body["values"].items()))
    lay = body.get("layout")
    if lay:
        print("  layout: %s, border %s" % (lay.get("orientation"),
              ("%d px" % lay.get("border_width", 0)) if lay.get("border") else "off"))


def main():
    p = argparse.ArgumentParser(description="Update the e-Paper QR display",
                                formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    p.add_argument("url_pos", nargs="?", metavar="URL", help="QR content (same as --url)")
    p.add_argument("--url", help="QR content; may contain {placeholders}")
    p.add_argument("--message", "-m", help=r"text above the QR; \n = new line")
    p.add_argument("--line", action="append", metavar="TEXT",
                   help="one line of text (repeat for more lines); replaces --message")
    p.add_argument("--bill", "-b", help="value for {bill}")
    p.add_argument("--var", action="append", default=[], metavar="NAME=VALUE",
                   help="value for {NAME} (repeatable)")
    p.add_argument("--font", choices=["courier", "basic"])
    p.add_argument("--size", type=int, help="text height in pixels (8-48)")
    p.add_argument("--bold", dest="bold", action="store_true", default=None)
    p.add_argument("--no-bold", dest="bold", action="store_false")
    p.add_argument("--align", choices=["center", "left", "right"])
    p.add_argument("--orientation", "-o",
                   choices=["portrait", "landscape", "portrait_flipped", "landscape_flipped"])
    p.add_argument("--border", dest="border", action="store_true", default=None, help="show the border")
    p.add_argument("--no-border", dest="border", action="store_false", help="hide the border")
    p.add_argument("--border-width", type=int, metavar="PX", help="border thickness 1-10 (0 = off)")
    p.add_argument("--json", help="extra raw JSON fields to send (e.g. per-line styles)")
    p.add_argument("--host", default=DISPLAY_HOST, help="board IP or name (default %s)" % DISPLAY_HOST)
    p.add_argument("--key", help="X-API-Key, if API_KEY is set in config.py")
    p.add_argument("--status", action="store_true", help="show what the display currently shows")
    args = p.parse_args()

    payload = {}
    url = args.url or args.url_pos
    if url:
        payload["url"] = url
    if args.line:
        payload["lines"] = [{"text": t.replace("\\n", " ")} for t in args.line]
    elif args.message is not None:
        payload["message"] = args.message.replace("\\n", "\n")
    if args.bill is not None:
        payload["bill"] = args.bill
    for item in args.var:
        if "=" not in item:
            sys.exit("--var needs NAME=VALUE, got: %s" % item)
        k, v = item.split("=", 1)
        payload[k.strip()] = v
    for name in ("font", "size", "bold", "align", "orientation", "border", "border_width"):
        v = getattr(args, name)
        if v is not None:
            payload[name] = v
    if args.json:
        try:
            extra = json.loads(args.json)
        except ValueError as e:
            sys.exit("--json is not valid JSON: %s" % e)
        if not isinstance(extra, dict):
            sys.exit("--json must be a JSON object {...}")
        payload.update(extra)

    if args.status or not payload:
        if not payload and not args.status:
            p.print_usage()
            print()
        status, body = call(args.host, "/", key=args.key)
        print("Display at %s is showing:" % args.host)
        show(body)
        if body.get("fonts"):
            print("  fonts: " + "; ".join("%s %s" % (f, s) for f, s in body["fonts"].items()))
        return

    status, body = call(args.host, "/qr", payload, key=args.key)
    if status == 200:
        print("OK - %s" % body.get("note", "screen will refresh shortly"))
        show(body)
    else:
        sys.exit("Error %s: %s" % (status, body.get("error", body)))


if __name__ == "__main__":
    main()
