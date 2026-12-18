import json
import unittest
from email.utils import formatdate
from urllib.error import HTTPError

from maritime_weather import (
    ProductCache, MaritimeWeather, image_data, parse_alerts, parse_nowcast,
    parse_ocean, parse_sun, parse_tide, parse_waves, radar_area,
)
from weather import parse_forecast

NOW = 1797595200
LOC = (59.9082, 10.7253, "Aker Brygge Marina", "fallback")
GPS = (60.0, 11.0, "GPS", "gps")
STAMP = "2026-12-18T12:00:00Z"


def met(**details):
    return json.dumps({"properties": {"meta": {"updated_at": STAMP}, "timeseries": [
        {"time": STAMP, "data": {"instant": {"details": details}}}
    ]}}).encode()


class Response:
    def __init__(self, content=b'{"ok":true}', expires=NOW+600):
        self.headers = {"Expires": formatdate(expires, usegmt=True), "Last-Modified": formatdate(NOW, usegmt=True)}
        self.content = content

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self, limit):
        return self.content[:limit]


class ProductTests(unittest.TestCase):
    def setUp(self):
        self.now = NOW
        self.requests = []
        self.response = Response()
        self.cache = ProductCache(300, json.loads, opener=self.open, clock=lambda:self.now)

    def open(self, request, timeout):
        self.requests.append(request)
        if isinstance(self.response, Exception):
            raise self.response
        return self.response

    def test_cache_expiry_and_revalidation(self):
        self.assertEqual(self.cache.get("https://example.com/a", LOC)["data"], {"ok":True})
        self.now += 301
        self.cache.get("https://example.com/a", LOC)
        self.assertEqual(len(self.requests), 1)
        self.now += 300
        self.response = HTTPError("https://example.com/a", 304, "", {}, None)
        result = self.cache.get("https://example.com/a", LOC)
        self.assertFalse(result["stale"])
        self.assertTrue(self.requests[-1].get_header("If-modified-since"))

    def test_moved_location_never_relabelled_as_current(self):
        self.cache.get("https://example.com/a", LOC)
        self.now += 30
        result = self.cache.get("https://example.com/b", GPS)
        self.assertTrue(result["location_mismatch"])
        self.assertEqual(result["location"], LOC)
        self.assertEqual(len(self.requests), 1)
        self.now += 300
        self.response = OSError("offline")
        self.assertTrue(self.cache.get("https://example.com/b", GPS)["stale"])
        self.assertIsNone(self.requests[-1].get_header("If-modified-since"))

    def test_empty_and_failed_alert_feed_distinct(self):
        self.response = OSError("offline")
        result = self.cache.get("https://example.com/a", LOC)
        self.assertIsNone(result["data"])
        self.assertTrue(result["stale"])
        self.now += 301
        self.response = Response()
        result = self.cache.get("https://example.com/a", LOC)
        self.assertFalse(result["stale"])

    def test_limit(self):
        self.cache.limit = 5
        self.assertIsNone(self.cache.get("https://example.com/a", LOC)["data"])

    def test_wrong_image_key_not_returned(self):
        self.cache.get("https://example.com/a", None)
        result = self.cache.get("https://example.com/b", None)
        self.assertIsNone(result["data"])
        self.assertTrue(result["stale"])


class ParserTests(unittest.TestCase):
    def test_pressure_extended_period(self):
        data = json.loads(met(air_pressure_at_sea_level=1008, fog_area_fraction=0))
        data["properties"]["timeseries"][0]["data"]["next_6_hours"] = {"details":{"precipitation_amount":3},"summary":{"symbol_code":"rain"}}
        row = parse_forecast(data)["rows"][0]
        self.assertEqual(row["pressure"], 1008)
        self.assertEqual(row["fog"], 0)
        self.assertIsNone(row["precipitation"])
        self.assertEqual(row["period_hours"], 6)
        self.assertEqual(row["period_precipitation"], 3)

    def test_ocean_and_nowcast_missing_not_zero(self):
        row = parse_ocean(met(sea_surface_wave_height=0, sea_water_to_direction=180))["rows"][0]
        self.assertEqual(row["height"], 0)
        self.assertEqual(row["current_to"], 180)
        self.assertIsNone(row["current"])
        self.assertIsNone(parse_nowcast(met())["rows"][0]["rain_rate"])

    def test_wave_model(self):
        rows = parse_waves(json.dumps({"hourly":{"time":["2026-12-18T12:00"],"wave_period":[6],"swell_wave_height":[None]}}).encode())["rows"]
        self.assertEqual(rows[0]["wave_period"], 6)
        self.assertIsNone(rows[0]["swell_wave_height"])
        self.assertTrue(rows[0]["time"].endswith("Z"))

    def test_tide_type_and_timezone(self):
        raw = b'<tide><locationdata><location name="Oslo"/><data type="prediction" unit="cm"><waterlevel value="0" time="2026-12-18T12:00:00+01"/></data><data type="forecast" unit="cm"><waterlevel value="35" time="2026-12-18T12:00:00+01"/></data><data type="observation" unit="cm"><waterlevel value="40" time="2026-12-18T11:00:00+01" flag="pre"/></data></locationdata></tide>'
        data = parse_tide(raw)
        self.assertEqual(data["station"],"Oslo")
        self.assertEqual(data["rows"][0]["flag"],"pre")
        self.assertEqual(data["rows"][1]["cm"],0)
        self.assertEqual(data["rows"][1]["time"],"2026-12-18T11:00:00+00:00")
        self.assertEqual(data["rows"][2]["kind"],"forecast")
        with self.assertRaises(ValueError): parse_tide(b'<tide><nodata/></tide>')

    def test_alerts(self):
        self.assertEqual(parse_alerts(b'<rss><channel/></rss>')["alerts"],[])
        self.assertEqual(parse_alerts(b'<rss><channel><item><title>Gale</title><description>Warning</description></item></channel></rss>')["alerts"][0]["title"],"Gale")
        with self.assertRaises(ValueError): parse_alerts(b'<html/>')

    def test_sun_polar_missing(self):
        self.assertIsNone(parse_sun(b'{"properties":{"sunrise":{"time":null},"sunset":{"time":null}}}')["sunrise"])

    def test_radar_images(self):
        self.assertEqual(radar_area(*LOC[:2]),"eastern_norway")
        self.assertEqual(image_data(b"GIF89a123")[1],"image/gif")
        with self.assertRaises(ValueError): image_data(b"<html>not an image</html>")

    def test_invalid_radar_area(self):
        class Weather:
            def current_position(self):
                return LOC
        with self.assertRaises(KeyError): MaritimeWeather(Weather()).chart("image","https://example.com")


if __name__=="__main__":
    unittest.main()
