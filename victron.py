import time
import threading
from collections import deque
import sqlite3
from pathlib import Path
from datetime import datetime, time as midnight, timedelta
from zoneinfo import ZoneInfo


class VictronData:
    def __init__(self):
        # SmartShunt
        self.battery_voltage = 0
        self.battery_current = 0
        self.battery_power = 0
        self.battery_received_at = None
        self.soc = 0
        self.consumed_ah = 0

        # SmartSolar
        self.solar_received_at = None
        self.solar_power = 0
        self.solar_voltage = None
        self.solar_current = 0
        self.charger_state = ""
        self.solar_yield_today = 0


    def update_battery_from_payload(self, payload):
        self.battery_voltage = payload.get(
            "voltage",
            self.battery_voltage
        )

        self.battery_current = payload.get(
            "current",
            self.battery_current
        )

        self.soc = payload.get(
            "soc",
            self.soc
        )

        self.consumed_ah = payload.get(
            "consumed_ah",
            self.consumed_ah
        )

        self.battery_power = (
            self.battery_voltage
            * self.battery_current
        )


        self.battery_received_at = time.monotonic()

    def update_solar_from_payload(self, payload):
        if payload.get("solar_power") is not None:
            self.solar_received_at = time.monotonic()
        self.solar_power = payload.get(
            "solar_power",
            self.solar_power
        )

        self.solar_current = payload.get(
            "battery_charging_current",
            self.solar_current
        )

        self.charger_state = payload.get(
            "charge_state",
            self.charger_state
        )

        self.solar_yield_today = payload.get(
            "yield_today",
            self.solar_yield_today
        )


    def to_dict(self):
        return {
            "battery": {
                "voltage": self.battery_voltage,
                "current": self.battery_current,
                "power": self.battery_power,
                "age_seconds": None if self.battery_received_at is None
                else int(time.monotonic() - self.battery_received_at),
                "fresh": self.battery_received_at is not None
                and time.monotonic() - self.battery_received_at < 60,
                "soc": self.soc,
                "consumed_ah": self.consumed_ah
            },

            "solar": {
                "fresh": self.solar_received_at is not None
                and time.monotonic() - self.solar_received_at < 60,
                "power": self.solar_power,
                "voltage": self.solar_voltage,
                "current": self.solar_current,
                "state": self.charger_state,
                "yield_today": self.solar_yield_today
            }
        }


victron = VictronData()





class VictronHistory:

    def __init__(self):

        # 1-sekundsmålinger brukes bare for å lage
        # neste 30-sekundersgjennomsnitt
        self.samples = []

        self.lock = threading.Lock()

        # Maks historikk
        self.max_age = 365 * 24 * 60 * 60

        # Databasefil
        data_dir = Path("data")
        data_dir.mkdir(exist_ok=True)

        self.db_path = data_dir / "willing.db"

        self.create_database()


    def create_database(self):

        with sqlite3.connect(self.db_path) as connection:

            connection.execute("""
                CREATE TABLE IF NOT EXISTS victron_history (
                    timestamp REAL PRIMARY KEY,
                    soc REAL,
                    voltage REAL,
                    current REAL,
                    solar REAL,
                    forecast_quality INTEGER
                )
            """)

            columns = connection.execute("PRAGMA table_info(victron_history)")
            if not any(column[1] == "forecast_quality" for column in columns):
                connection.execute("ALTER TABLE victron_history ADD COLUMN forecast_quality INTEGER")
            connection.commit()


    def add_sample(self, data):

        sample = {
            "timestamp": time.time(),

            "soc": data["battery"]["soc"],

            "voltage": data["battery"]["voltage"],

            "current": data["battery"]["current"],

            "solar": data["solar"]["power"],
            "battery_fresh": data["battery"].get("fresh", False),
            "solar_fresh": data["solar"].get("fresh", False)
        }

        with self.lock:

            self.samples.append(
                sample
            )


    def create_average_point(self):

        with self.lock:

            if not self.samples:
                return


            count = len(
                self.samples
            )


            point = {

                "forecast_quality": (
                    int(all(sample["battery_fresh"] for sample in self.samples))
                    | int(all(sample["solar_fresh"] for sample in self.samples)) << 1
                ),

                "timestamp":
                    self.samples[-1]["timestamp"],


                "soc":
                    sum(
                        sample["soc"]
                        for sample in self.samples
                    ) / count,


                "voltage":
                    sum(
                        sample["voltage"]
                        for sample in self.samples
                    ) / count,


                "current":
                    sum(
                        sample["current"]
                        for sample in self.samples
                    ) / count,


                "solar":
                    sum(
                        sample["solar"]
                        for sample in self.samples
                    ) / count
            }


            self.samples.clear()


        # Lagre punktet permanent
        self.save_point(
            point
        )

        # Fjern gammel historikk
        self.delete_old_points()


    def save_point(self, point):

        with sqlite3.connect(self.db_path) as connection:

            connection.execute(
                """
                INSERT OR REPLACE INTO victron_history
                (
                    timestamp,
                    soc,
                    voltage,
                    current,
                    solar,
                    forecast_quality
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    point["timestamp"],
                    point["soc"],
                    point["voltage"],
                    point["current"],
                    point["solar"],
                    point.get("forecast_quality")
                )
            )

            connection.commit()


    def delete_old_points(self):

        cutoff = (
            time.time()
            - self.max_age
        )

        with sqlite3.connect(self.db_path) as connection:

            connection.execute(
                """
                DELETE FROM victron_history
                WHERE timestamp < ?
                """,
                (
                    cutoff,
                )
            )

            connection.commit()


    def load_points_since(
        self,
        cutoff
    ):

        with sqlite3.connect(self.db_path) as connection:

            cursor = connection.execute(
                """
                SELECT
                    timestamp,
                    soc,
                    voltage,
                    current,
                    solar

                FROM victron_history

                WHERE timestamp >= ?

                ORDER BY timestamp
                """,
                (
                    cutoff,
                )
            )

            rows = cursor.fetchall()


        return [
            {
                "timestamp": row[0],
                "soc": row[1],
                "voltage": row[2],
                "current": row[3],
                "solar": row[4]
            }
            for row in rows
        ]


    def solar_energy_by_period(self, period, now=None):
        zone = ZoneInfo("Europe/Oslo")
        now = time.time() if now is None else now
        today = datetime.fromtimestamp(now, zone).date()
        if period == "day":
            boundaries = [today + timedelta(days=offset) for offset in range(-29, 2)]
        elif period == "week":
            monday = today - timedelta(days=today.weekday())
            boundaries = [monday + timedelta(weeks=offset) for offset in range(-15, 2)]
        elif period == "month":
            month = today.year * 12 + today.month - 1
            boundaries = [
                today.replace(year=index // 12, month=index % 12 + 1, day=1)
                for index in range(month - 11, month + 2)
            ]
        else:
            raise ValueError("Unknown solar period")

        points = []
        with sqlite3.connect(self.db_path) as connection:
            for start, end in zip(boundaries, boundaries[1:]):
                lower = datetime.combine(start, midnight.min, zone).timestamp()
                upper = datetime.combine(end, midnight.min, zone).timestamp()
                # Each stored value is the average power for a nominal 30-second interval.
                # Missing rows contribute no energy and empty periods remain null.
                energy = connection.execute(
                    """
                    SELECT SUM(solar) * 30.0 / 3600000
                    FROM victron_history
                    WHERE timestamp >= ? AND timestamp < ? AND timestamp <= ?
                    """,
                    (lower, upper, now),
                ).fetchone()[0]
                if period == "week":
                    iso = start.isocalendar()
                    label = f"Uke {iso.week} ({iso.year})"
                elif period == "month":
                    label = start.strftime("%m.%Y")
                else:
                    label = start.strftime("%d.%m.")
                points.append({"label": label, "energy_kwh": energy})
        return points

    def to_list(
        self,
        range_name="minute"
    ):

        if range_name in {"solar-day", "solar-week", "solar-month"}:
            return self.solar_energy_by_period(range_name.split("-", 1)[1])

        now = time.time()


        # ------------------------------------
        # MINUTT
        # Siste 60 minutter
        # 30-sekunders oppløsning
        # ------------------------------------

        if range_name == "minute":

            cutoff = (
                now
                - 60 * 60
            )

            return self.load_points_since(
                cutoff
            )


        # ------------------------------------
        # TIME
        # Siste 24 timer
        # 5-minutters gjennomsnitt
        # ------------------------------------

        if range_name == "hour":

            cutoff = (
                now
                - 24 * 60 * 60
            )

            points = self.load_points_since(
                cutoff
            )

            return self.aggregate(
                points,
                5 * 60
            )


        # ------------------------------------
        # DAG
        # Siste 7 dager
        # 30-minutters gjennomsnitt
        # ------------------------------------

        if range_name == "day":

            cutoff = (
                now
                - 7 * 24 * 60 * 60
            )

            points = self.load_points_since(
                cutoff
            )

            return self.aggregate(
                points,
                30 * 60
            )


        # Fallback
        cutoff = (
            now
            - 60 * 60
        )

        return self.load_points_since(
            cutoff
        )


    def aggregate(
        self,
        points,
        bucket_size
    ):

        if not points:
            return []


        buckets = {}


        for point in points:

            bucket = int(
                point["timestamp"]
                // bucket_size
            ) * bucket_size


            if bucket not in buckets:

                buckets[bucket] = {
                    "timestamp": bucket,
                    "soc": [],
                    "voltage": [],
                    "current": [],
                    "solar": []
                }


            buckets[bucket]["soc"].append(
                point["soc"]
            )

            buckets[bucket]["voltage"].append(
                point["voltage"]
            )

            buckets[bucket]["current"].append(
                point["current"]
            )

            buckets[bucket]["solar"].append(
                point["solar"]
            )


        result = []


        for timestamp in sorted(
            buckets.keys()
        ):

            bucket = buckets[timestamp]


            result.append({

                "timestamp":
                    timestamp,


                "soc":
                    sum(bucket["soc"])
                    / len(bucket["soc"]),


                "voltage":
                    sum(bucket["voltage"])
                    / len(bucket["voltage"]),


                "current":
                    sum(bucket["current"])
                    / len(bucket["current"]),


                "solar":
                    sum(bucket["solar"])
                    / len(bucket["solar"])
            })


        return result


victron = VictronData()
history = VictronHistory()
