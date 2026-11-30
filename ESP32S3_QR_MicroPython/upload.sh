#!/usr/bin/env bash
# Copies the project to the ESP32-S3 (MicroPython), restarts it, and shows its output.
# Usage:   ./upload.sh /dev/ttyACM0      (or just ./upload.sh to auto-detect the port)
# Needs:   mpremote  (python3 -m pip install mpremote, or inside a venv - see README.md)

set -euo pipefail
PORT="${1:-auto}"
cd "$(dirname "$0")"

FILES="main.py config.py epd3in52.py qr.py font8.py font12.py font16.py font20.py font24.py"

if command -v mpremote >/dev/null 2>&1; then
  MP="mpremote"
else
  MP="python3 -m mpremote"
fi

ok=0
for try in 1 2 3; do
  echo "Uploading files to ${PORT} (attempt ${try} of 3) ..."
  if $MP connect "$PORT" cp $FILES : + reset; then ok=1; break; fi
  [ "$try" -lt 3 ] && { echo "The board was busy (probably refreshing the screen). Retrying in 5 seconds..."; sleep 5; }
done
if [ "$ok" -ne 1 ]; then
  echo
  echo "Upload failed. Check:"
  echo "  - the port:          $MP devs"
  echo "  - serial permission: sudo usermod -aG dialout \$USER   (then log out and back in)"
  echo "  - nothing else (Thonny, screen, minicom) has the port open"
  echo "  - stop the program:  $MP connect $PORT repl   then Ctrl+C until >>>, then Ctrl+]"
  exit 1
fi

echo
echo "Files uploaded, board restarting..."
sleep 4
echo "Showing the board's output. Press Ctrl+] to exit."
exec $MP connect "$PORT" repl
