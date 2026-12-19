"""On-demand, bounded maritime weather caches. No browser API keys or polling jobs."""
import json
import math
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

from weather import distance_km, timestamp

MET = "https://api.met.no/weatherapi/"
TIDE = "https://vannstand.kartverket.no/tideapi.php"
WAVES = "https://marine-api.open-meteo.com/v1/marine"
PRESSURE_MAP = "https://ocean.weather.gov/A_east_00hrsfc.gif"
USER_AGENT = "WillingHub/1.0 (+https://github.com/elvegardhalvard/willinghub)"
NORWAY = ZoneInfo("Europe/Oslo")


def url(base, **params):
    return base + "?" + urlencode(params)


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def met_rows(blob, fields):
    properties = json.loads(blob)["properties"]
    rows = []
    for entry in properties["timeseries"]:
        stamp = entry["time"]
        timestamp(stamp)
        values = entry["data"]["instant"]["details"]
        rows.append({"time": stamp, **{key: number(values.get(field)) for key, field in fields.items()}})
    if not rows:
        raise ValueError("Empty timeseries")
    return {"updated": properties.get("meta", {}).get("updated_at"), "rows": sorted(rows, key=lambda row: timestamp(row["time"]))}


def parse_ocean(blob):
    return met_rows(blob, {
        "height": "sea_surface_wave_height", "wave_from": "sea_surface_wave_from_direction",
        "current": "sea_water_speed", "current_to": "sea_water_to_direction", "sea_temp": "sea_water_temperature",
    })


def parse_nowcast(blob):
    return met_rows(blob, {"rain_rate": "precipitation_rate"})


def parse_waves(blob):
    data = json.loads(blob)
    hourly = data["hourly"]
    rows = []
    fields = ("wave_height", "wave_direction", "wave_period", "swell_wave_height", "swell_wave_direction", "swell_wave_period")
    for index, stamp in enumerate(hourly["time"]):
        row = {"time": stamp + "Z"}
        timestamp(row["time"])
        for key in fields:
            values = hourly.get(key) or []
            row[key] = number(values[index]) if index < len(values) else None
        rows.append(row)
    if not rows:
        raise ValueError("Empty wave forecast")
    return {"rows": rows, "model_latitude": data.get("latitude"), "model_longitude": data.get("longitude")}


def parse_tide(blob):
    root = ET.fromstring(blob)
    location = root.find(".//locationdata/location")
    series = []
    for data in root.findall(".//locationdata/data"):
        kind = data.get("type")
        if kind not in ("observation", "prediction", "forecast") or data.get("unit") != "cm":
            continue
        for point in data.findall("waterlevel"):
            try:
                value = float(point.attrib["value"])
                stamp = point.attrib["time"]
                stamp = datetime.fromtimestamp(timestamp(stamp), timezone.utc).isoformat()
                if math.isfinite(value):
                    series.append({"time": stamp, "cm": value, "kind": kind, "flag": point.get("flag")})
            except (KeyError, ValueError, TypeError, OverflowError):
                continue
    if not series:
        raise ValueError("No tide data")
    return {"rows": sorted(series, key=lambda t: timestamp(t["time"])), "station": location.get("name") if location is not None else None}


def parse_alerts(blob):
    root = ET.fromstring(blob)
    channel = root.find("channel")
    if channel is None:
        raise ValueError("Invalid alert feed")
    items = []
    for item in channel.findall("item"):
        title = item.findtext("title")
        if title:
            items.append({"title": title, "description": item.findtext("description") or "", "published": item.findtext("pubDate")})
    return {"alerts": items}


def parse_sun(blob):
    props = json.loads(blob)["properties"]
    # A null time is valid during polar night/day.
    if "sunrise" not in props and "sunset" not in props:
        raise ValueError("Missing solar data")
    return {key: (props.get(key) or {}).get("time") for key in ("sunrise", "sunset", "solarnoon")}


def radar_area(lat, lon):
    # Broad region selection, not exact radar coverage. User can override.
    if 57 <= lat < 62 and 8 <= lon <= 15:
        return "eastern_norway"
    if 57 <= lat < 63 and 4 <= lon < 8:
        return "western_norway"
    if 62 <= lat < 66 and 5 <= lon <= 15:
        return "central_norway"
    if 66 <= lat <= 72 and 8 <= lon <= 32:
        return "norway"
    return "nordic"


def image_data(blob):
    if blob.startswith((b"GIF87a", b"GIF89a")):
        return (blob, "image/gif")
    if blob.startswith(b"\x89PNG\r\n\x1a\n"):
        return (blob, "image/png")
    raise ValueError("Not an image")


class ProductCache:
    """One cached result per product; only reuse identical URLs for conditional GET."""
    def __init__(self, ttl, parser, opener=urlopen, clock=time.time, limit=2_000_000, move_km=5):
        self.ttl, self.parser, self.opener, self.clock = ttl, parser, opener, clock
        self.limit, self.move_km = limit, move_km
        self.lock = threading.Lock()
        self.data = self.loc = self.url = self.checked = self.modified = self.error = None
        self.expires = self.retry = 0

    def get(self, target, loc):
        with self.lock:
            now = self.clock()
            if (self.loc is not None and loc is not None and distance_km(self.loc, loc) < self.move_km
                    and {self.loc[3], loc[3]} == {"gps", "gps_last"}):
                self.loc = (*self.loc[:2], *loc[2:])
            moved = self.loc is not None and loc is not None and (
                distance_km(self.loc, loc) >= self.move_km or self.loc[3] != loc[3]
            )
            same = self.url == target
            # Do not refresh identical URLs before the upstream expiry.
            due = self.data is None or now >= self.expires or (moved and not same)
            if due and now >= self.retry:
                self._fetch(target, loc, now, same)
            mismatch = self.loc is not None and loc is not None and (
                distance_km(self.loc, loc) >= self.move_km or self.loc[3] != loc[3]
            )
            # Cache keys for selected radar area and solar date change independently of distance.
            wrong_key = self.data is not None and self.loc is None and self.url != target
            return {"data": None if wrong_key else self.data, "checked_at": self.checked,
                    "stale": bool(self.error or mismatch or wrong_key or now >= self.expires),
                    "location_mismatch": mismatch, "error": self.error or ("Venter på nytt kart" if wrong_key else None),
                    "location": self.loc or loc}

    def _fetch(self, target, loc, now, same):
        headers = {"User-Agent": os.getenv("WEATHER_USER_AGENT", USER_AGENT)}
        if same and self.modified:
            headers["If-Modified-Since"] = self.modified
        self.retry = now + self.ttl
        try:
            with self.opener(Request(target, headers=headers), timeout=10) as response:
                raw = response.read(self.limit + 1)
                if len(raw) > self.limit:
                    raise ValueError("Response too large")
                parsed = self.parser(raw)
                self.data, self.loc, self.url = parsed, loc, target
                self.modified = response.headers.get("Last-Modified")
                self.expires = self._expiry(response.headers, now)
                self.checked, self.error = now, None
        except HTTPError as exc:
            if exc.code == 304 and same and self.data is not None:
                self.expires = self._expiry(exc.headers or {}, now)
                self.checked, self.error = now, None
            else:
                self.error = "Datakilden er utilgjengelig (HTTP %s)" % exc.code
                retry = (exc.headers or {}).get("Retry-After")
                if retry:
                    try:
                        retry_at = now + float(retry)
                    except ValueError:
                        try:
                            retry_at = parsedate_to_datetime(retry).timestamp()
                        except (ValueError, TypeError, OverflowError):
                            retry_at = now
                    self.retry = max(self.retry, retry_at)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, ET.ParseError):
            self.error = "Kunne ikke hente data"

    def _expiry(self, headers, now):
        try:
            return max(now + self.ttl, parsedate_to_datetime(headers.get("Expires")).timestamp())
        except (ValueError, TypeError, OverflowError):
            return now + self.ttl


class MaritimeWeather:
    def __init__(self, weather):
        self.weather = weather
        self.products = {
            "ocean": ProductCache(1800, parse_ocean),
            "nowcast": ProductCache(300, parse_nowcast, move_km=2),
            "waves": ProductCache(3600, parse_waves),
            "tide": ProductCache(1800, parse_tide),
            "alerts": ProductCache(600, parse_alerts, move_km=1),
            "sun": ProductCache(3600, parse_sun),
        }
        self.images = {"pressure": ProductCache(3600, image_data, limit=12_000_000)}
        # Fixed whitelist, bounded caches per area & image format.
        self.areas = ("eastern_norway", "western_norway", "central_norway", "norway", "nordic")
        self.radar = {(area, kind): ProductCache(300, image_data, limit=8_000_000) for area in self.areas for kind in ("image", "animation")}

    def snapshot(self, name):
        loc = self.weather.current_position()
        lat, lon = loc[:2]
        point = {"lat": lat, "lon": lon}
        now = datetime.now(timezone.utc)
        if name == "ocean":
            target = url(MET + "oceanforecast/2.0/complete", **point)
        elif name == "nowcast":
            target = url(MET + "nowcast/2.0/complete", **point, altitude=0)
        elif name == "waves":
            target = url(WAVES, latitude=lat, longitude=lon, hourly="wave_height,wave_direction,wave_period,swell_wave_height,swell_wave_direction,swell_wave_period", forecast_days=3, timezone="GMT")
        elif name == "tide":
            # Round time to hour, request a recent observation and two days ahead (UTC).
            hour = now.replace(minute=0, second=0, microsecond=0)
            fmt = "%Y-%m-%dT%H:%M"
            target = url(TIDE, **point, tide_request="locationdata", datatype="all", refcode="cd", interval=60,
                         tzone=0, lang="nb", fromtime=(hour-timedelta(hours=3)).strftime(fmt), totime=(hour+timedelta(hours=48)).strftime(fmt))
        elif name == "alerts":
            target = url(MET + "metalerts/2.0/current.rss", **point, lang="no")
        elif name == "sun":
            day = now.astimezone(NORWAY).date().isoformat()
            target = url(MET + "sunrise/3.0/sun", **point, date=day, offset=now.astimezone(NORWAY).strftime("%z")[:3]+":"+now.astimezone(NORWAY).strftime("%z")[3:])
        else:
            raise KeyError(name)
        return self.products[name].get(target, loc)

    def chart(self, name, area=None):
        if name == "pressure":
            return self.images[name].get(PRESSURE_MAP, None)
        lat, lon = self.weather.current_position()[:2]
        area = area or radar_area(lat, lon)
        if area not in self.areas or (area, name) not in self.radar:
            raise KeyError(name)
        target = url(MET + "radar/2.0/", area=area, type="reflectivity", content=name)
        return self.radar[(area, name)].get(target, None)


def init_maritime_weather(app, weather):
    from flask import jsonify, request, Response
    marine = MaritimeWeather(weather)

    @app.get("/api/marine/<name>")
    def get_product(name):
        if name not in marine.products:
            return jsonify(error="Ukjent datakilde"), 404
        result = marine.snapshot(name)
        response = jsonify(result)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/marine/radar-area")
    def get_radar_area():
        lat, lon = weather.current_position()[:2]
        return jsonify(area=radar_area(lat, lon))

    @app.get("/api/marine/chart/<name>")
    def get_chart(name):
        try:
            result = marine.chart(name, request.args.get("area"))
        except KeyError:
            return jsonify(error="Ukjent kart"), 400
        if result["data"] is None:
            return jsonify(error=result["error"] or "Kartet er ikke tilgjengelig"), 503
        body, content_type = result["data"]
        response = Response(body, mimetype=content_type)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Weather-Stale"] = "1" if result["stale"] else "0"
        response.headers["X-Weather-Checked"] = str(result["checked_at"])
        return response
    return marine
