import json
import math
import os
import re
import sqlite3
from contextlib import closing
from datetime import datetime, time, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo


OSLO = ZoneInfo("Europe/Oslo")
STATE_DIR = Path("/var/lib/willinghub-notifications")
VICTRON_URL = "http://127.0.0.1:5000/api/victron"
SAMPLE_SECONDS = 30


def read_json(url, payload=None):
    headers = {"Content-Type": "application/json"}
    if payload is not None:
        headers["User-Agent"] = "WillingHub/1.0"
    request = Request(url, payload, headers)
    try:
        with urlopen(request, timeout=8) as response:
            body = response.read()
            return json.loads(body) if body else None
    except HTTPError as error:
        status = error.code
        error.close()
        raise RuntimeError(f"HTTP-forespørselen feilet (HTTP {status})") from None
    except (OSError, ValueError) as error:
        # Discord embeds the credential in the request URL.
        raise RuntimeError(f"HTTP-forespørselen feilet ({type(error).__name__})") from None


def send_discord(text, settings):
    webhook = settings["discord_webhook"]
    if not re.fullmatch(r"https://discord\.com/api/webhooks/[0-9]+/[A-Za-z0-9_-]+", webhook):
        raise RuntimeError("Ugyldig Discord-webhook")
    payload = json.dumps({"content": text, "allowed_mentions": {"parse": []}}).encode()
    read_json(webhook, payload)


def save_state(path, state):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state))
    temporary.replace(path)


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def check_battery(data, state, settings):
    battery = data.get("battery", {})
    soc = battery.get("soc")
    voltage = battery.get("voltage")
    if not battery.get("fresh") or not number(voltage) or voltage <= 0 or not number(soc) or not 0 <= soc <= 100:
        return None
    limit = settings.get("battery_limit", 30)
    if state.get("battery_low"):
        if soc >= min(100, limit + 5):
            return False, f"Willing Hub: Batteriet er oppe i {soc:.0f} % igjen."
    elif soc <= limit:
        return True, f"Willing Hub: Lavt batterinivå. SmartShunt viser {soc:.0f} %."


def check_temperature(settings, state):
    location = settings.get("temperature_url")
    if not location:
        return None
    reading = read_json(location)
    temperature = reading.get("temperature_c")
    if reading.get("fresh") is not True or not number(temperature):
        return None
    limit = settings.get("temperature_limit", 5)
    if state.get("temperature_low"):
        if temperature >= limit + 2:
            return False, f"Willing Hub: Temperaturen er oppe i {temperature:.1f} °C igjen."
    elif temperature <= limit:
        return True, f"Willing Hub: Lav temperatur. Sensoren viser {temperature:.1f} °C."


def energy_summary(db_path, day):
    start = datetime.combine(day, time.min, OSLO).timestamp()
    end = datetime.combine(day + timedelta(days=1), time.min, OSLO).timestamp()
    database = Path(db_path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(database, uri=True)) as db:
        rows = db.execute("""
            SELECT voltage, current, solar, forecast_quality FROM victron_history
            WHERE timestamp > ? AND timestamp <= ?
        """, (start, end)).fetchall()

    battery_wh = 0
    discharge_wh = 0
    solar_wh = 0
    battery_count = 0
    solar_count = 0
    for voltage, current, solar, quality in rows:
        # Legacy rows have no freshness marker and can contain cached BLE readings.
        if quality is None:
            continue
        if quality & 1 and number(voltage) and voltage > 0 and number(current):
            interval_wh = -voltage * current * SAMPLE_SECONDS / 3600
            battery_wh += interval_wh
            discharge_wh += max(0, interval_wh)
            battery_count += 1
        if quality & 2 and number(solar) and solar >= 0:
            solar_wh += solar * SAMPLE_SECONDS / 3600
            solar_count += 1

    def line(label, watt_hours, count):
        coverage = min(100, math.floor(count * SAMPLE_SECONDS / (end - start) * 100))
        if count == 0:
            return f"{label}: Ingen ferske målinger."
        return f"{label}: {abs(watt_hours):.0f} Wh målt ({coverage} % dekning)."

    battery_label = "Netto ut av batteriet" if battery_wh >= 0 else "Netto inn på batteriet"
    return "\n".join((
        f"Willing Hub · Energi {day:%d.%m.%Y}",
        line("Forbruk fra batteriet", discharge_wh, battery_count),
        line(battery_label, battery_wh, battery_count),
        line("Solproduksjon", solar_wh, solar_count),
    ))


def run(settings, state_path, db_path, now=None):
    now = datetime.now(OSLO) if now is None else now
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    failed = False

    def notify_threshold(key, check):
        nonlocal failed
        try:
            incident = check()
            if incident is not None:
                active, message = incident
                send_discord(message, settings)
                state[key] = active
                save_state(state_path, state)
        except RuntimeError as error:
            print(f"{key}: {error}", flush=True)
            failed = True

    notify_threshold("battery_low", lambda: check_battery(read_json(VICTRON_URL), state, settings))
    notify_threshold("temperature_low", lambda: check_temperature(settings, state))

    if now.hour >= settings.get("summary_hour", 8):
        day = now.date() - timedelta(days=1)
        if state.get("summary_day") != day.isoformat():
            try:
                send_discord(energy_summary(db_path, day), settings)
                state["summary_day"] = day.isoformat()
                save_state(state_path, state)
            except (RuntimeError, sqlite3.Error) as error:
                print(f"Oppsummering: {error}", flush=True)
                failed = True
    return int(failed)


def main():
    credentials_dir = Path(os.environ["CREDENTIALS_DIRECTORY"])
    settings = json.loads((credentials_dir / "discord.json").read_text())
    return run(settings, STATE_DIR / "state.json", Path("data/willing.db"))


if __name__ == "__main__":
    raise SystemExit(main())
