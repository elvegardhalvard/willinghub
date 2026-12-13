from contextlib import closing
import math
import sqlite3
import time


DAY_SECONDS = 86_400
SAMPLE_SECONDS = 30
MINIMUM_COVERAGE = 0.90
BANK_CAPACITY_WH = 200 * 12.8


def battery_forecast(db_path, battery, now=None):
    now = time.time() if now is None else now
    cutoff = now - DAY_SECONDS
    with closing(sqlite3.connect(db_path)) as db:
        rows = db.execute("""
            SELECT voltage, current, solar, forecast_quality
            FROM victron_history
            WHERE timestamp > ? AND timestamp <= ?
        """, (cutoff, now)).fetchall()
        charger_wh = 0
        if db.execute("""
            SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'blue_smart_energy'
        """).fetchone():
            charger_wh = db.execute("""
                SELECT COALESCE(SUM(kwh), 0) * 1000 FROM blue_smart_energy
                WHERE timestamp > ? AND timestamp <= ?
            """, (cutoff, now)).fetchone()[0]

    # Older rows only carry power readings. Require evidence of solar telemetry
    # before treating legacy zero values as measured zero production.
    legacy_solar_seen = any(finite(solar) and solar > 0 for _, _, solar, _ in rows)
    net_watts = []
    without_solar_watts = []
    uses_legacy = False
    for voltage, current, solar, quality in rows:
        if not finite(voltage) or voltage <= 0 or not finite(current):
            continue
        if quality is not None and not quality & 1:
            continue
        net_discharge = -voltage * current
        net_watts.append(net_discharge)
        uses_legacy |= quality is None
        solar_available = legacy_solar_seen if quality is None else bool(quality & 2)
        if solar_available and finite(solar) and solar >= 0:
            without_solar_watts.append(net_discharge + solar)

    soc = battery.get("soc")
    voltage = battery.get("voltage")
    return {
        "soc": soc if battery.get("fresh") and finite(voltage) and voltage > 0
        and finite(soc) and 0 <= soc <= 100 else None,
        "capacity_wh": BANK_CAPACITY_WH,
        "net": summarise(net_watts),
        "without_solar": summarise(without_solar_watts),
        "charger_wh": charger_wh,
        "uses_legacy": uses_legacy,
    }


def finite(value):
    return isinstance(value, (int, float)) and math.isfinite(value)


def summarise(watts):
    coverage = min(1, len(watts) * SAMPLE_SECONDS / DAY_SECONDS)
    daily_wh = sum(watts) / len(watts) * 24 if coverage >= MINIMUM_COVERAGE else None
    return {"coverage": coverage, "daily_wh": daily_wh}
