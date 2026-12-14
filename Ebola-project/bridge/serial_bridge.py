"""Forward micro:bit temperature readings to the EbolaGuard API.

Three ways to feed it:

  Real micro:bit over USB (needs `pip install pyserial`):
      python bridge/serial_bridge.py --port /dev/ttyACM0        (Mac: /dev/tty.usbmodem*, Windows: COM3)

  MakeCode simulator data (the browser simulator can't reach your API directly):
      In MakeCode click "Show data Simulator" -> download icon -> save the CSV, then
      python bridge/serial_bridge.py --csv microbit-data.csv

  No micro:bit at all (fake readings, includes a fever spike):
      python bridge/serial_bridge.py --fake

Optional: --ambient 12 to send the outdoor temperature with every reading.
"""
import argparse
import csv
import json
import random
import re
import time
import urllib.request

API = "http://127.0.0.1:8000"
LINE = re.compile(r"temp\s*:\s*(-?\d+(?:\.\d+)?)")


def post_reading(device_id, temp_c, ambient):
    body = json.dumps({"device_id": device_id, "temp_c": temp_c, "ambient_temp_c": ambient}).encode()
    req = urllib.request.Request(f"{API}/readings", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req) as resp:
        result = json.load(resp)
    flag = f"  <-- {result['alert'].upper()}" if result["alert"] else ""
    print(f"{temp_c:5.1f} °C -> adjusted {result['adjusted_temp_c']:5.1f} °C{flag}")


def from_serial(port, device_id, ambient):
    import serial  # pyserial
    with serial.Serial(port, 115200, timeout=2) as ser:
        print(f"Listening on {port} ... (Ctrl+C to stop)")
        while True:
            match = LINE.search(ser.readline().decode(errors="ignore"))
            if match:
                post_reading(device_id, float(match.group(1)), ambient)


def from_csv(path, device_id, ambient):
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        col = next(c for c in reader.fieldnames if "temp" in c.lower())
        for row in reader:
            if row[col].strip():
                post_reading(device_id, float(row[col]), ambient)


def fake(device_id, ambient):
    temps = [36.6, 36.8, 37.0, 37.2] + [38.1, 38.4, 38.7, 38.9] + [37.5, 36.9]
    for t in temps:
        post_reading(device_id, round(t + random.uniform(-0.1, 0.1), 1), ambient)
        time.sleep(0.5)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--port")
    src.add_argument("--csv")
    src.add_argument("--fake", action="store_true")
    p.add_argument("--device", default="microbit-01")
    p.add_argument("--ambient", type=float, default=None, help="outdoor temperature in °C")
    a = p.parse_args()

    if a.port:
        from_serial(a.port, a.device, a.ambient)
    elif a.csv:
        from_csv(a.csv, a.device, a.ambient)
    else:
        fake(a.device, a.ambient)
