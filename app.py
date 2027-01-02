from flask import Flask, render_template, jsonify, request
from victron import victron, history
from shelly_charger import init_charger_plug
from shore_power import init_shore_power
from otto_dehumidifier import init_otto
from willinghub_gps import GPSMonitor
from willinghub_autopilot import init_autopilot
from willinghub_ble import BLEMonitor
from weather import init_weather, position_from_monitor
from maritime_weather import init_maritime_weather
from shelly_climate import ClimateMonitor, ROOMS
from maintenance import init_maintenance
from improvements import init_improvements
from battery_forecast import battery_forecast
from willing_ai.routes import init_ai
import sqlite3
import subprocess
import signal
from pathlib import Path
import json
import threading
import time

app = Flask(__name__)
init_charger_plug(app)
init_shore_power(app, history.db_path)
init_otto(app)
init_autopilot(app)
gps = GPSMonitor()
weather = init_weather(app, get_position=lambda: position_from_monitor(gps))
init_maritime_weather(app, weather)
init_maintenance(app, history.db_path)
init_improvements(app, history.db_path)
climate = ClimateMonitor(history.db_path)
blue_smart_reading = None
blue_smart_energy = None


def update_blue_smart(payload):
    global blue_smart_reading

    voltage = payload.get("output_voltage1")
    current = payload.get("output_current1")
    power = voltage * current if voltage is not None and current is not None else None
    blue_smart_reading = (time.monotonic(), {
        "voltage": voltage,
        "current": current,
        "power": power,
        "state": payload.get("charge_state"),
        "error": payload.get("charger_error"),
    })


ble = BLEMonitor({
    "SMARTSHUNT": victron.update_battery_from_payload,
    "SMARTSOLAR": victron.update_solar_from_payload,
    "BLUE_SMART": update_blue_smart,
}, climate, app.logger)


def record_blue_smart_energy(previous):
    global blue_smart_energy

    now = time.time()
    tick = time.monotonic()
    reading = blue_smart_reading
    current = None
    if reading is not None and tick - reading[0] < 15:
        power = reading[1]["power"]
        if power is not None:
            current = (tick, max(0, power))

    with sqlite3.connect(history.db_path) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS blue_smart_energy (
                timestamp REAL PRIMARY KEY, kwh REAL NOT NULL
            )
        """)
        if previous is not None and current is not None:
            seconds = tick - previous[0]
            if 0 < seconds <= 45:
                average_watts = (previous[1] + current[1]) / 2
                db.execute(
                    "INSERT INTO blue_smart_energy (timestamp, kwh) VALUES (?, ?)",
                    (now, average_watts * seconds / 3_600_000),
                )

        day, week, total = db.execute("""
            SELECT
                SUM(CASE WHEN timestamp > ? THEN kwh ELSE 0 END),
                SUM(CASE WHEN timestamp > ? THEN kwh ELSE 0 END),
                SUM(kwh)
            FROM blue_smart_energy
        """, (now - 86400, now - 604800)).fetchone()

    blue_smart_energy = {"day": day, "week": week, "total": total}
    return current


history_status = {"last_tick": None, "error": None}


def history_worker():
    last_average_time = time.monotonic()
    previous_charger_sample = None
    try:
        previous_charger_sample = record_blue_smart_energy(None)
    except Exception as exc:
        history_status["error"] = type(exc).__name__
        app.logger.exception("Kunne ikke lese laderhistorikken")
    while not ble.stop_event.is_set():
        try:
            history.add_sample(victron.to_dict())
            current_time = time.monotonic()
            if current_time - last_average_time >= 30:
                # Advance even on DB errors: avoid hot retries and unbounded sampling.
                last_average_time = current_time
                history.create_average_point()
                previous_charger_sample = record_blue_smart_energy(previous_charger_sample)
                history_status["error"] = None
        except Exception as exc:
            previous_charger_sample = None
            # A failed calculation must not poison subsequent averaging windows.
            with history.lock:
                history.samples.clear()
            if history_status["error"] != type(exc).__name__:
                app.logger.exception("Historikkarbeider: prøver på nytt")
            history_status["error"] = type(exc).__name__
            last_average_time = time.monotonic()
        finally:
            history_status["last_tick"] = time.monotonic()
        ble.stop_event.wait(1)


@app.get("/api/healthz")
def health_status():
    # No database, BLE I/O, GPS or external network calls in the liveness check.
    tick = history_status["last_tick"]
    age = None if tick is None else max(0, time.monotonic() - tick)
    healthy = age is not None and age < 120
    response = jsonify({
        "alive": healthy,
        "history_age_seconds": age,
        "history_error": history_status["error"],
        "ble": ble.snapshot(),
    })
    response.headers["Cache-Control"] = "no-store"
    return response, 200 if healthy else 503


@app.route("/")
def index():

    return render_template(
        "index.html"
    )


@app.get("/api/backup-status")
def public_backup_status():
    def systemctl(*args):
        return subprocess.run(["/usr/bin/systemctl", *args], capture_output=True,
                              text=True, timeout=4).stdout.strip()
    try:
        folder = Path("/var/lib/willinghub-backup-public")
        data = {}
        for filename in ("status.json", "settings.json"):
            path = folder / filename
            if path.exists():
                data.update(json.loads(path.read_text()))
        data = {k: v for k, v in data.items() if k in (
            "timestamp", "bytes", "names", "usage_month", "usage", "outcome",
            "monthly_mb", "upload_mb", "bandwidth_kbs", "weekly_count", "monthly_count")}
        data["timer"] = systemctl("is-enabled", "willinghub-backup.timer")
        data["next"] = systemctl("show", "-p", "NextElapseUSecRealtime", "--value", "willinghub-backup.timer")
        data["running"] = any(systemctl("is-active", unit) in ("active", "activating")
                              for unit in ("willinghub-backup.service", "willinghub-backup-manual.service"))
        response = jsonify(data)
        response.headers["Cache-Control"] = "no-store"
        return response
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return jsonify(error="Backup status unavailable"), 503


@app.route("/api/victron")
def victron_data():

    data = victron.to_dict()
    reading = blue_smart_reading
    data["charger"] = reading[1] if reading and time.monotonic() - reading[0] < 60 else None
    data["charger_energy"] = blue_smart_energy
    return jsonify(data)


@app.get("/api/ble")
def ble_status():
    response = jsonify(ble.snapshot())
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/gps")
def gps_data():
    response = jsonify(gps.snapshot())
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/climate")
def climate_data():
    response = jsonify(climate.snapshot())
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/climate/<room>")
def climate_room(room):
    if room not in ROOMS:
        return jsonify(error="Unknown room"), 404
    return jsonify(climate.snapshot()[room])


@app.get("/api/climate/<room>/history")
def climate_history(room):
    if room not in ROOMS:
        return jsonify(error="Unknown room"), 404
    hours = request.args.get("hours", 24, type=int)
    if hours not in (24, 168):
        return jsonify(error="Use hours=24 or 168"), 400
    return jsonify(climate.history(room, hours))


@app.get("/api/battery-forecast")
def battery_forecast_data():
    return jsonify(battery_forecast(history.db_path, victron.to_dict()["battery"]))


@app.route("/api/history")
def victron_history():

    range_name = request.args.get(
        "range",
        "minute"
    )

    return jsonify(
        history.to_list(range_name)
    )


def ai_snapshot():
    data = victron.to_dict()
    reading = blue_smart_reading
    data["charger"] = reading[1] if reading and time.monotonic() - reading[0] < 60 else None
    data["climate"] = climate.snapshot()
    return data


init_ai(app, ai_snapshot, lambda: battery_forecast(history.db_path, victron.to_dict()["battery"]), history.db_path)


if __name__ == "__main__":
    def terminate(_signum, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, terminate)
    ble_thread = threading.Thread(target=ble.run, daemon=True, name="ble")
    try:
        ble_thread.start()
        threading.Thread(target=gps.run, daemon=True, name="gpsd").start()
        threading.Thread(target=history_worker, daemon=True).start()
        threading.Thread(target=climate.record_worker, args=(ble.stop_event, app.logger),
                         daemon=True, name="climate-history").start()

        app.run(
            host="127.0.0.1",
            port=5000,
            debug=False,
            use_reloader=False
        )
    finally:
        # Release discovery before systemd starts the next application process.
        ble.stop()
        if ble_thread.ident is not None:
            ble_thread.join(timeout=30)
