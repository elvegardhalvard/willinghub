"""Local Shelly BLU H&T (BTHome v2) receiver and climate history."""
import asyncio
import os
import sqlite3
import threading
import time

BTHOME_UUID = "0000fcd2-0000-1000-8000-00805f9b34fb"
ROOMS = {"forepeak": "Forpigg", "saloon": "Salong"}
FRESH_SECONDS = 180
HISTORY_INTERVAL = 300
HISTORY_RETENTION = 365 * 86400
# BTHome object sizes for the H&T, including the binary field in SBHT-103C.
SIZES = {0x00: 1, 0x01: 1, 0x02: 2, 0x03: 2, 0x1e: 1,
         0x2e: 1, 0x3a: 1, 0x45: 2}


def decode_bthome(data):
    """Return full climate measurements only; ignore encrypted/partial packets."""
    if not data or data[0] >> 5 != 2 or data[0] & 1:
        return None
    result = {}
    i = 1
    while i < len(data):
        obj = data[i]
        size = SIZES.get(obj)
        i += 1
        if size is None or i + size > len(data):
            return None
        value = int.from_bytes(data[i:i + size], "little", signed=obj in (0x02, 0x45))
        i += size
        if obj == 0x00:
            result["packet_id"] = value
        elif obj == 0x01:
            result["battery_pct"] = value
        elif obj == 0x02:
            result["temperature_c"] = value / 100
        elif obj == 0x45:
            result["temperature_c"] = value / 10
        elif obj == 0x03:
            result["humidity_pct"] = value / 100
        elif obj == 0x2e:
            result["humidity_pct"] = value
    if not all(k in result for k in ("temperature_c", "humidity_pct")):
        return None
    if not -50 <= result["temperature_c"] <= 100 or not 0 <= result["humidity_pct"] <= 100:
        return None
    if not 0 <= result.get("battery_pct", -1) <= 100:
        result["battery_pct"] = None
    return result


class ClimateMonitor:
    def __init__(self, db_path, addresses=None):
        self.db_path = db_path
        self.addresses = {k: v.strip().upper() for k, v in
                          (addresses if addresses is not None else {
                              "forepeak": os.environ.get("SHELLY_FOREPEAK_ADDRESS", ""),
                              "saloon": os.environ.get("SHELLY_SALOON_ADDRESS", ""),
                          }).items() if k in ROOMS and v.strip()}
        self.lock = threading.Lock()
        self.readings = {}
        self.logged = {}
        self.last_cleanup = 0

    def receive(self, address, data, now=None, tick=None):
        room = next((k for k, v in self.addresses.items() if v == address.upper()), None)
        if room is None:
            return
        reading = decode_bthome(data)
        if reading is None:
            return
        now = time.time() if now is None else now
        tick = time.monotonic() if tick is None else tick
        with self.lock:
            previous = self.readings.get(room)
            if (previous and reading.get("packet_id") is not None
                    and previous.get("packet_id") == reading["packet_id"]
                    and tick - previous["tick"] < FRESH_SECONDS):
                return
            self.readings[room] = dict(reading, timestamp=now, tick=tick)

    def snapshot(self, tick=None):
        tick = time.monotonic() if tick is None else tick
        result = {}
        with self.lock:
            for room, name in ROOMS.items():
                reading = self.readings.get(room)
                age = max(0, int(tick - reading["tick"])) if reading else None
                result[room] = {
                    "name": name, "configured": room in self.addresses,
                    "temperature_c": reading["temperature_c"] if reading else None,
                    "humidity_pct": reading["humidity_pct"] if reading else None,
                    "battery_pct": reading["battery_pct"] if reading else None,
                    "timestamp": reading["timestamp"] if reading else None,
                    "age_seconds": age, "fresh": age is not None and age < FRESH_SECONDS,
                }
        return result

    def ensure_table(self, db):
        db.execute("""CREATE TABLE IF NOT EXISTS climate_history (
            room TEXT NOT NULL, timestamp REAL NOT NULL, temperature_c REAL NOT NULL,
            humidity_pct REAL NOT NULL, battery_pct REAL,
            PRIMARY KEY (room, timestamp))""")

    def record(self, now=None, tick=None):
        now = time.time() if now is None else now
        readings = self.snapshot(tick)
        pending = {}
        for room, reading in readings.items():
            stamp = reading["timestamp"]
            if reading["fresh"] and (room not in self.logged or stamp - self.logged[room] >= HISTORY_INTERVAL):
                pending[room] = reading
        cleanup = now - self.last_cleanup >= 86400
        if not pending and not cleanup:
            return
        with sqlite3.connect(self.db_path) as db:
            self.ensure_table(db)
            for room, reading in pending.items():
                db.execute("INSERT OR IGNORE INTO climate_history VALUES (?, ?, ?, ?, ?)",
                           (room, reading["timestamp"], reading["temperature_c"],
                            reading["humidity_pct"], reading["battery_pct"]))
            if cleanup:
                db.execute("DELETE FROM climate_history WHERE timestamp < ?", (now - HISTORY_RETENTION,))
        self.logged.update({room: reading["timestamp"] for room, reading in pending.items()})
        if cleanup:
            self.last_cleanup = now

    def history(self, room, hours=24, now=None):
        now = time.time() if now is None else now
        with sqlite3.connect(self.db_path) as db:
            self.ensure_table(db)
            rows = db.execute("""SELECT timestamp, temperature_c, humidity_pct, battery_pct
                FROM climate_history WHERE room = ? AND timestamp >= ? ORDER BY timestamp""",
                (room, now - hours * 3600)).fetchall()
        return [dict(zip(("timestamp", "temperature_c", "humidity_pct", "battery_pct"), row))
                for row in rows]

    def run(self, logger):
        if not self.addresses:
            logger.info("Shelly: ingen sensoradresser konfigurert")
            return

        async def scan():
            from bleak import BleakScanner

            def callback(device, advertisement):
                data = advertisement.service_data.get(BTHOME_UUID)
                if data is not None:
                    self.receive(device.address, data)

            async with BleakScanner(detection_callback=callback):
                logger.info("Shelly: BLE-lytter startet")
                while True:
                    try:
                        await asyncio.to_thread(self.record)
                    except sqlite3.Error:
                        logger.exception("Shelly: kunne ikke lagre klimahistorikk")
                    await asyncio.sleep(10)

        while True:
            try:
                asyncio.run(scan())
            except Exception:
                logger.exception("Shelly: BLE-lytter feilet; prøver igjen om 15 sekunder")
                time.sleep(15)
