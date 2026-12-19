"""Server-side, cached MET location forecasts for Willing Hub."""
import json
import math
import os
import socket
import threading
import time
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

MET_URL = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
DEFAULT_POSITION = (59.9082, 10.7253, "Aker Brygge Marina")
MIN_REFRESH = 1800
RETRY_DELAY = 300


def coordinates(lat, lon):
    lat, lon = float(lat), float(lon)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Ugyldig posisjon")
    return round(lat, 4), round(lon, 4)


def gps_position():
    """Read a fresh TPV from local gpsd, without requiring a Python GPS package."""
    deadline = time.monotonic() + 2
    try:
        with socket.create_connection(("127.0.0.1", 2947), timeout=1) as sock:
            sock.sendall(b'?WATCH={"enable":true,"json":true};\n')
            buffer = b""
            while time.monotonic() < deadline:
                sock.settimeout(max(0.01, deadline - time.monotonic()))
                chunk = sock.recv(8192)
                if not chunk:
                    break
                buffer += chunk
                if len(buffer) > 65536:
                    break
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    try:
                        data = json.loads(line)
                        if data.get("class") != "TPV" or data.get("mode", 0) < 2:
                            continue
                        stamp = datetime.fromisoformat(data["time"].replace("Z", "+00:00"))
                        if abs(time.time() - stamp.timestamp()) > 60:
                            continue
                        return coordinates(data["lat"], data["lon"])
                    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
                        continue
    except OSError:
        pass
    return None


def position():
    fix = gps_position()
    if fix is not None:
        return (*fix, "GPS", "gps")
    return fallback_position()


def position_from_monitor(monitor):
    fix = monitor.snapshot()
    if fix["lat"] is not None and fix["lon"] is not None:
        lat, lon = coordinates(fix["lat"], fix["lon"])
        return (lat, lon, "GPS", "gps") if fix["fresh"] else (lat, lon, "Siste GPS-posisjon", "gps_last")
    return fallback_position()


def fallback_position():
    try:
        lat, lon = coordinates(os.getenv("WEATHER_LAT", DEFAULT_POSITION[0]),
                               os.getenv("WEATHER_LON", DEFAULT_POSITION[1]))
    except (TypeError, ValueError):
        lat, lon = DEFAULT_POSITION[:2]
        return lat, lon, DEFAULT_POSITION[2], "fallback"
    default_name = DEFAULT_POSITION[2] if (lat, lon) == DEFAULT_POSITION[:2] else "Fast posisjon"
    return lat, lon, os.getenv("WEATHER_LOCATION", default_name), "fallback"


def timestamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()


def parse_forecast(data):
    props = data["properties"]
    rows = []
    for item in props["timeseries"]:
        stamp = item["time"]
        timestamp(stamp)  # Validate before caching.
        values = item["data"]["instant"]["details"]
        period = item["data"].get("next_1_hours")
        extended = period or item["data"].get("next_6_hours")
        rows.append({
            "time": stamp,
            "temperature": values.get("air_temperature"),
            "pressure": values.get("air_pressure_at_sea_level"),
            "humidity": values.get("relative_humidity"),
            "cloud": values.get("cloud_area_fraction"),
            "fog": values.get("fog_area_fraction"),
            "precipitation_probability": extended.get("details", {}).get("probability_of_precipitation") if extended else None,
            "period_hours": 1 if period else (6 if extended else None),
            "period_precipitation": extended.get("details", {}).get("precipitation_amount") if extended else None,
            "period_symbol": extended.get("summary", {}).get("symbol_code") if extended else None,
            "wind": values.get("wind_speed"),
            "gust": values.get("wind_speed_of_gust"),
            "direction": values.get("wind_from_direction"),
            "precipitation": period.get("details", {}).get("precipitation_amount") if period else None,
            "symbol": period.get("summary", {}).get("symbol_code") if period else None,
        })
    if not rows:
        raise ValueError("Tom værmelding")
    rows.sort(key=lambda row: timestamp(row["time"]))
    return {"updated": props["meta"]["updated_at"], "rows": rows}


def expires_at(headers, now):
    try:
        return max(now + MIN_REFRESH, parsedate_to_datetime(headers["Expires"]).timestamp())
    except (KeyError, TypeError, ValueError, OverflowError):
        return now + MIN_REFRESH


def distance_km(first, second):
    lat1, lon1, lat2, lon2 = map(math.radians, (*first[:2], *second[:2]))
    a = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 6371 * 2 * math.asin(math.sqrt(min(1, a)))


class Weather:
    def __init__(self, get_position=position, opener=urlopen, clock=time.time):
        self.get_position = get_position
        self.opener = opener
        self.clock = clock
        self.lock = threading.Lock()
        self.position_lock = threading.Lock()
        self.cache = None
        self.location = None
        self.cached_location = None
        self.position_until = 0
        self.next_attempt = 0
        self.last_modified = None
        self.expires = 0
        self.error = None
        self.checked_at = None

    def current_position(self):
        with self.position_lock:
            now = self.clock()
            if self.location is None or now >= self.position_until:
                self.location = self.get_position()
                self.position_until = now + 60
            return self.location

    def snapshot(self, days=1):
        with self.lock:
            now = self.clock()
            self.current_position()
            # Location changes only justify a new request after the global
            # minimum interval, and only if the boat moved meaningfully.
            moved = self.cached_location is not None and distance_km(self.location, self.cached_location) >= 5
            # Turning the plotter off does not invalidate a forecast for the same area.
            if self.cached_location is not None and not moved and {self.location[3], self.cached_location[3]} == {"gps", "gps_last"}:
                self.cached_location = (*self.cached_location[:2], *self.location[2:])
            source_changed = self.cached_location is not None and self.location[3] != self.cached_location[3]
            due = self.cache is None or now >= self.expires or moved or source_changed
            if due and now >= self.next_attempt:
                self._refresh(now)
            rows = [] if self.cache is None else [
                row for row in self.cache["rows"]
                if now - 3600 < timestamp(row["time"]) < now + 86400 * days
            ]
            loc = self.cached_location or self.location
            mismatch = self.cached_location is not None and (
                distance_km(self.location, self.cached_location) >= 5
                or self.location[3] != self.cached_location[3]
            )
            return {
                "location": {"latitude": loc[0], "longitude": loc[1], "name": loc[2], "source": loc[3]},
                "position_source": self.location[3],
                "forecast_location_mismatch": mismatch,
                "updated": self.cache["updated"] if self.cache else None,
                "checked_at": self.checked_at,
                "stale": bool(self.error or mismatch or (self.cache and now >= self.expires)),
                "error": self.error,
                "forecast": rows,
            }

    def _refresh(self, now):
        loc = self.location
        same = self.cached_location is not None and self.cached_location[:2] == loc[:2]
        headers = {
            "User-Agent": os.getenv("WEATHER_USER_AGENT", "WillingHub/1.0 (+https://github.com/elvegardhalvard/willinghub)"),
            "Accept": "application/json",
        }
        if same and self.last_modified:
            headers["If-Modified-Since"] = self.last_modified
        # For identical positions, the upstream Expires always takes precedence.
        if same and self.cache is not None and now < self.expires:
            if self.cached_location[3] != loc[3]:
                self.cached_location = loc
            return
        request = Request(MET_URL + "?" + urlencode({"lat": loc[0], "lon": loc[1], "altitude": 0}), headers=headers)
        self.next_attempt = now + MIN_REFRESH
        try:
            with self.opener(request, timeout=8) as response:
                payload = response.read(2_000_001)
                if len(payload) > 2_000_000:
                    raise ValueError("For stor værmelding")
                cache = parse_forecast(json.loads(payload))
                self.cache = cache
                self.cached_location = loc
                self.last_modified = response.headers.get("Last-Modified")
                self.expires = expires_at(response.headers, now)
                self.checked_at = now
                self.error = None
        except HTTPError as exc:
            if exc.code == 304 and same and self.cache is not None:
                self.expires = expires_at(exc.headers, now)
                self.checked_at = now
                self.cached_location = loc
                self.error = None
            else:
                self.error = "MET er midlertidig utilgjengelig"
                if exc.headers:
                    retry = exc.headers.get("Retry-After", "")
                    try:
                        retry_at = now + float(retry)
                    except ValueError:
                        try:
                            retry_at = parsedate_to_datetime(retry).timestamp()
                        except (TypeError, ValueError, OverflowError):
                            retry_at = now
                    self.next_attempt = max(self.next_attempt, retry_at)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            self.error = "Kunne ikke hente værmelding"
            # When starting without internet, retry after five minutes.
            if self.cache is None:
                self.next_attempt = now + RETRY_DELAY


def init_weather(app, get_position=position):
    from flask import jsonify, request
    weather = Weather(get_position=get_position)

    @app.get("/api/weather")
    def weather_data():
        days = request.args.get("days", 1, type=int)
        response = jsonify(weather.snapshot(days=7 if days == 7 else 1))
        response.headers["Cache-Control"] = "no-store"
        return response
    return weather
