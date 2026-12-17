"""Three configurable shore-power outlets, separate from the battery charger."""
import os
import sqlite3
import threading
import time

from shelly_charger import ChargerPlug, PlugError

SLOTS = {"1": "Julelys", "2": "Enhet 2", "3": "Enhet 3"}


class ShorePower:
    def __init__(self, db_path, plugs=None):
        self.db_path = db_path
        self.plugs = plugs if plugs is not None else {
            slot: ChargerPlug(os.environ.get(f"SHELLY_SHORE_{slot}_ADDRESS", ""),
                              os.environ.get(f"SHELLY_SHORE_{slot}_ID", ""))
            for slot in SLOTS
        }
        self.locks = {slot: threading.Lock() for slot in SLOTS}
        # A separately configured charger must not also be controlled by a shore slot.
        charger_id = os.environ.get("SHELLY_CHARGER_ID", "").strip().lower()
        charger_address = os.environ.get("SHELLY_CHARGER_ADDRESS", "").strip()
        seen_ids = {charger_id} if charger_id else set()
        seen_addresses = {charger_address} if charger_address else set()
        for plug in self.plugs.values():
            if plug.configured and (plug.device_id in seen_ids or plug.address in seen_addresses):
                plug.configured = False
            if plug.configured:
                seen_ids.add(plug.device_id)
                seen_addresses.add(plug.address)
        with sqlite3.connect(self.db_path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS shore_power_devices (
                slot TEXT PRIMARY KEY, name TEXT NOT NULL, device_id TEXT,
                last_meter_wh REAL, consumption_wh REAL, reset_at REAL)""")
            db.executemany("INSERT OR IGNORE INTO shore_power_devices(slot, name) VALUES (?, ?)",
                           SLOTS.items())

    def row(self, db, slot):
        db.row_factory = sqlite3.Row
        return dict(db.execute("SELECT * FROM shore_power_devices WHERE slot=?", (slot,)).fetchone())

    @staticmethod
    def meter_wh(state):
        value = state.get("energy_kwh")
        return value * 1000 if value is not None and value >= 0 else None

    def result(self, slot, state, row):
        same_device = row["device_id"] == self.plugs[slot].device_id
        consumption = row["consumption_wh"] if same_device else None
        return dict(state, slot=slot, name=row["name"],
                    consumption_kwh=consumption / 1000 if consumption is not None else None,
                    reset_at=row["reset_at"] if same_device else None)

    def record(self, slot, state, reset=False):
        meter = self.meter_wh(state) if state.get("online") else None
        with sqlite3.connect(self.db_path) as db:
            row = self.row(db, slot)
            device = self.plugs[slot].device_id
            if reset and meter is None:
                raise PlugError("Måleren er utilgjengelig; forbruket er ikke nullstilt")
            if meter is not None and (reset or row["device_id"] != device or row["last_meter_wh"] != meter):
                if reset:
                    total, reset_at = 0.0, time.time()
                elif row["device_id"] != device or row["last_meter_wh"] is None:
                    # A new device starts at its own measured total.
                    total, reset_at = meter, None
                else:
                    last = row["last_meter_wh"]
                    # A counter decrease is treated as a device-side reset.
                    delta = meter - last if meter >= last else meter
                    total = row["consumption_wh"] + delta
                    reset_at = row["reset_at"]
                db.execute("""UPDATE shore_power_devices SET device_id=?, last_meter_wh=?,
                    consumption_wh=?, reset_at=? WHERE slot=?""",
                           (device, meter, total, reset_at, slot))
                row = self.row(db, slot)
            return self.result(slot, state, row)

    def status(self, slot):
        with self.locks[slot]:
            plug = self.plugs[slot]
            try:
                state = plug.status()
            except PlugError as exc:
                state = plug.offline(str(exc))
            return self.record(slot, state)

    def power(self, slot, on):
        with self.locks[slot]:
            state = self.plugs[slot].set_power(on)
            return self.record(slot, state)

    def reset(self, slot):
        with self.locks[slot]:
            state = self.plugs[slot].status()
            return self.record(slot, state, reset=True)

    def rename(self, slot, name):
        with self.locks[slot], sqlite3.connect(self.db_path) as db:
            db.execute("UPDATE shore_power_devices SET name=? WHERE slot=?", (name, slot))
        return {"slot": slot, "name": name}


def init_shore_power(app, db_path, plugs=None):
    from flask import jsonify, request
    shore = ShorePower(db_path, plugs)

    def response(payload, status=200):
        result = jsonify(payload)
        result.headers["Cache-Control"] = "no-store"
        return result, status

    @app.get("/api/shore-power/<slot>")
    def shore_status(slot):
        if slot not in SLOTS:
            return response({"error": "Ukjent plass"}, 404)
        return response(shore.status(slot))

    @app.post("/api/shore-power/<slot>/<action>")
    def shore_action(slot, action):
        if slot not in SLOTS or action not in ("power", "name", "reset"):
            return response({"error": "Ukjent handling"}, 404)
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            return response({"error": "Cross-site control denied"}, 403)
        payload = request.get_json(silent=True) if request.is_json else None
        if not isinstance(payload, dict):
            return response({"error": "JSON kreves"}, 400)
        try:
            if action == "name":
                name = payload.get("name")
                if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
                    return response({"error": "Navnet må ha 1–60 tegn"}, 400)
                return response(shore.rename(slot, name.strip()))
            if action == "power":
                if type(payload.get("on")) is not bool:
                    return response({"error": "Expected JSON boolean on"}, 400)
                return response(shore.power(slot, payload["on"]))
            return response(shore.reset(slot))
        except PlugError as exc:
            return response({"error": str(exc)}, 503)

    return shore
