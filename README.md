# Rental Tracker

Low-cost theft and location alerts for small equipment-rental businesses, built on [Hubble Network](https://hubble.com)'s Bluetooth-to-cloud and satellite network.

**Status:** early prototype. Backend written; hardware testing starts when the dev kit arrives.

## The problem

Local dumpster haulers, trailer rental yards and party-rental companies own equipment worth $3,000–$10,000 per unit. It sits unattended at job sites, often where there's no power. Cellular GPS trackers cost $15–25/month and need charging. So most small operators track nothing, and theft or "where is unit #12?" costs them real money.

## The idea

A $15–25 tracker built on a standard Bluetooth LE chip, running for years on one battery:

- **Location from Hubble's terrestrial network:** passing phones detect the tracker, so no GPS module is needed in most areas.
- **Satellite backup** (planned) for rural job sites once Hubble's satellite network is generally available.
- **Instant "moved" alert:** a motion sensor triggers a packet; the owner gets a text if the asset moves after hours.
- **Simple web dashboard:** map, last ping, battery, alert history.

Target pricing: about $25 per tracker plus about $7/month.

## How it works

```
[Tracker: BLE chip + motion sensor]
        |  13-byte packet
        v
[Hubble Network: phones / satellites]
        |  webhook
        v
[hubble_alerts.py: decode, store, rules]
        |                \
        v                 v
   [SMS via Twilio]   [Dashboard API /devices]
```

## 13-byte payload

| Bytes | Field | Notes |
|---|---|---|
| 0 | Flags | bit0 moved, bit1 tamper, bit2 low battery, bit3 GPS fix |
| 1–4 | Latitude | int32, degrees × 1e7 (0 if no GPS) |
| 5–8 | Longitude | int32, degrees × 1e7 |
| 9 | Battery | percent |
| 10 | Temperature | int8, °C |
| 11–12 | Sequence | uint16, spots missed packets |

## Run the backend

```bash
pip install flask requests
export TWILIO_SID=... TWILIO_TOKEN=... TWILIO_FROM=+1... ALERT_TO=+1...
export WEBHOOK_SECRET=some-long-random-string
python hubble_alerts.py
```

Visit `http://localhost:5000/test` to send a fake "moved after hours" alert without hardware.

## Roadmap

- [x] Webhook backend with payload decoding and SMS alerts
- [x] Customer dashboard mockup
- [ ] Flash Hubble SDK on dev board and confirm packets in Hubble Dashboard
- [ ] Add motion sensor (LIS3DH) and "moved" trigger
- [ ] One-week drive test: ping timing in town vs. rural roads
- [ ] Rugged IP67 enclosure and battery-life test
- [ ] 30-day pilot with 5 trackers at a local rental company
