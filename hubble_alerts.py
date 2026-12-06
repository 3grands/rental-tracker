"""
hubble_alerts.py: minimal webhook backend for a Hubble Network tracker MVP.

What it does:
  1. Receives packets that Hubble's cloud POSTs to your webhook.
  2. Decodes your 13-byte custom payload.
  3. Saves every ping to a local SQLite file.
  4. Texts you (Twilio) when something important happens.

Setup (one time):
  pip install flask requests
  export TWILIO_SID=ACxxxx TWILIO_TOKEN=xxxx TWILIO_FROM=+1555... ALERT_TO=+1555...
  export WEBHOOK_SECRET=pick-a-long-random-string
  python hubble_alerts.py
  # For testing on your laptop, expose it with:  ngrok http 5000
  # Then paste https://<your-ngrok-id>.ngrok.app/hubble?key=<WEBHOOK_SECRET>
  # into the webhook URL field in the Hubble dashboard.

IMPORTANT: Hubble's exact webhook JSON field names may differ from the ones
guessed in extract_packets(). Print one real request (it is logged below),
then adjust the field names to match.
"""
import base64, json, os, sqlite3, struct, time
import requests
from flask import Flask, request, abort

app = Flask(__name__)
DB = "pings.db"
SECRET = os.environ.get("WEBHOOK_SECRET", "")

# ---- 13-byte payload layout (you program this same layout into firmware) ----
# byte 0      flags: bit0 moved, bit1 opened/tamper, bit2 low battery, bit3 has GPS fix
# bytes 1-4   latitude  int32, degrees * 1e7   (0 if no GPS fix)
# bytes 5-8   longitude int32, degrees * 1e7
# byte 9      battery percent 0-100
# byte 10     temperature, int8, degrees C
# bytes 11-12 sequence counter uint16 (spots missed/duplicate packets)
FMT = "<BiiBbH"  # = 13 bytes exactly
assert struct.calcsize(FMT) == 13

def decode(raw: bytes) -> dict:
    flags, lat, lon, bat, temp_c, seq = struct.unpack(FMT, raw[:13])
    return {
        "moved": bool(flags & 1), "tamper": bool(flags & 2),
        "low_batt": bool(flags & 4), "gps": bool(flags & 8),
        "lat": lat / 1e7 if flags & 8 else None,
        "lon": lon / 1e7 if flags & 8 else None,
        "battery": bat, "temp_f": round(temp_c * 9 / 5 + 32), "seq": seq,
    }

# ---- database ----
def db():
    con = sqlite3.connect(DB)
    con.execute("""CREATE TABLE IF NOT EXISTS pings(
        ts REAL, device TEXT, network TEXT, lat REAL, lon REAL,
        battery INT, temp_f INT, flags TEXT, raw TEXT)""")
    return con

def last_ping(device):
    return db().execute("SELECT ts, flags FROM pings WHERE device=? ORDER BY ts DESC LIMIT 1",
                        (device,)).fetchone()

# ---- SMS ----
def sms(body: str):
    sid, tok = os.environ.get("TWILIO_SID"), os.environ.get("TWILIO_TOKEN")
    if not sid:
        print("[SMS skipped, no Twilio creds]", body); return
    requests.post(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
                  auth=(sid, tok),
                  data={"From": os.environ["TWILIO_FROM"], "To": os.environ["ALERT_TO"], "Body": body},
                  timeout=10)

# ---- rules: edit these to fit the customer ----
NAMES = {"device-id-from-hubble": "Trailer T-04"}   # map Hubble device IDs to friendly names
QUIET_HOURS = range(0, 6)  # moves between midnight and 6 AM are treated as theft

def check_rules(name, p, network):
    where = f"https://maps.google.com/?q={p['lat']},{p['lon']}" if p["lat"] else "(no GPS fix)"
    hour = time.localtime().tm_hour
    if p["moved"] and hour in QUIET_HOURS:
        sms(f"ALERT: {name} moved after hours. {where} via {network}")
    elif p["tamper"]:
        sms(f"ALERT: {name} lid/door opened. {where}")
    if p["low_batt"] or p["battery"] < 15:
        sms(f"{name}: battery at {p['battery']}%. Swap the cell this week.")

# ---- webhook ----
def extract_packets(body):
    """Pull (device_id, payload_bytes, network, lat, lon) out of Hubble's JSON.
    Field names below are placeholders. Check them against a real request."""
    items = body if isinstance(body, list) else body.get("packets", [body])
    for it in items:
        dev = it.get("device_id") or it.get("deviceId")
        raw = base64.b64decode(it.get("payload", ""))
        net = it.get("network", "unknown")       # e.g. terrestrial / satellite
        loc = it.get("location") or {}          # terrestrial network appends detection location
        yield dev, raw, net, loc.get("latitude"), loc.get("longitude")

@app.post("/hubble")
def hubble():
    if SECRET and request.args.get("key") != SECRET:
        abort(403)
    body = request.get_json(force=True, silent=True) or {}
    print(json.dumps(body)[:2000])  # log so you can learn the real format
    con = db()
    for dev, raw, net, nlat, nlon in extract_packets(body):
        if len(raw) < 13:
            continue
        p = decode(raw)
        if p["lat"] is None and nlat:             # no GPS? use network-reported location
            p["lat"], p["lon"] = nlat, nlon
        con.execute("INSERT INTO pings VALUES (?,?,?,?,?,?,?,?,?)",
                    (time.time(), dev, net, p["lat"], p["lon"], p["battery"], p["temp_f"],
                     json.dumps({k: p[k] for k in ("moved", "tamper", "low_batt")}), raw.hex()))
        check_rules(NAMES.get(dev, dev), p, net)
    con.commit()
    return {"ok": True}

@app.get("/devices")
def devices():
    """Latest ping per device as JSON. Your dashboard reads this."""
    rows = db().execute("""SELECT device, MAX(ts), network, lat, lon, battery, temp_f, flags
                           FROM pings GROUP BY device""").fetchall()
    return [dict(zip(["device", "ts", "network", "lat", "lon", "battery", "temp_f", "flags"], r))
            for r in rows]

@app.get("/test")
def test():
    """Fake a 'moved after hours' packet so you can test SMS without hardware."""
    raw = struct.pack(FMT, 1 | 8, int(37.1622e7), int(-93.4011e7), 78, 3, 42)
    p = decode(raw)
    check_rules("Test trailer", p, "satellite")
    return p

if __name__ == "__main__":
    db()
    app.run(host="0.0.0.0", port=5000)
