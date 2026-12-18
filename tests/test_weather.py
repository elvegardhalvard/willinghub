import json
import unittest
from datetime import datetime, timezone
from email.utils import formatdate
from unittest.mock import patch
from urllib.error import HTTPError

from weather import Weather, coordinates, position

NOW = 1797595200
FIXED = (59.9082, 10.7253, "Aker Brygge Marina", "fallback")
GPS = (60.0, 11.0, "GPS", "gps")


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def payload():
    return {"properties": {"meta": {"updated_at": iso(NOW)}, "timeseries": [
        {"time": iso(NOW + 3600), "data": {
            "instant": {"details": {"air_temperature": -2, "wind_speed": 5, "wind_from_direction": 270}},
            "next_1_hours": {"details": {"precipitation_amount": 0}, "summary": {"symbol_code": "cloudy"}}
        }},
        {"time": iso(NOW + 7200), "data": {"instant": {"details": {"air_temperature": 0, "wind_speed_of_gust": 12}}}},
    ]}}


class Response:
    def __init__(self, expires=NOW+3600):
        self.headers = {"Expires": formatdate(expires, usegmt=True), "Last-Modified": formatdate(NOW, usegmt=True)}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def read(self, size):
        return json.dumps(payload()).encode()


class WeatherTests(unittest.TestCase):
    def setUp(self):
        self.now = NOW
        self.loc = FIXED
        self.requests = []
        self.result = Response()
        self.weather = Weather(lambda: self.loc, self.open, lambda: self.now)

    def open(self, request, timeout):
        self.requests.append(request)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result

    def test_cache_and_missing_values(self):
        data = self.weather.snapshot()
        self.assertEqual(data["location"]["source"], "fallback")
        self.assertEqual(data["forecast"][0]["precipitation"], 0)
        self.assertIsNone(data["forecast"][0]["gust"])
        self.assertIsNone(data["forecast"][1]["precipitation"])
        self.assertIn("lat=59.9082", self.requests[0].full_url)
        self.assertIn("WillingHub", self.requests[0].get_header("User-agent"))
        self.now += 1801
        self.weather.snapshot()
        self.assertEqual(len(self.requests), 1)  # Expires still in future

    def test_conditional_refresh(self):
        self.weather.snapshot()
        self.now += 3601
        self.result = HTTPError("https://api.met.no", 304, "", {"Expires": formatdate(self.now+3600, usegmt=True)}, None)
        data = self.weather.snapshot()
        self.assertIsNotNone(self.requests[-1].get_header("If-modified-since"))
        self.assertFalse(data["stale"])
        self.assertIsNone(data["error"])
        self.assertEqual(len(data["forecast"]), 2)

    def test_gps_change_and_offline(self):
        self.weather.snapshot()
        self.loc = GPS
        self.now += 60
        cached = self.weather.snapshot()
        self.assertTrue(cached["forecast_location_mismatch"])
        self.assertEqual(cached["location"]["name"], FIXED[2])
        self.now += 1800
        self.result = OSError("offline")
        failed = self.weather.snapshot()
        self.assertTrue(failed["stale"])
        self.assertEqual(failed["location"]["source"], "fallback")
        self.now += 1800
        self.result = Response(self.now+3600)
        updated = self.weather.snapshot()
        self.assertEqual(updated["location"]["source"], "gps")
        self.assertIsNone(self.requests[-1].get_header("If-modified-since"))

    def test_no_network_first_request(self):
        self.result = OSError("offline")
        self.assertEqual(self.weather.snapshot()["forecast"], [])
        self.now += 299
        self.weather.snapshot()
        self.assertEqual(len(self.requests), 1)
        self.now += 1
        self.result = Response()
        self.assertTrue(self.weather.snapshot()["forecast"])

    def test_position_validation(self):
        for coords in [(91, 0), (0, 181), (float("nan"), 0)]:
            with self.assertRaises(ValueError):
                coordinates(*coords)
        with patch("weather.gps_position", return_value=(59.1, 10.1)):
            self.assertEqual(position(), (59.1, 10.1, "GPS", "gps"))
        with patch("weather.gps_position", return_value=None), patch.dict("os.environ", {}, clear=True):
            self.assertEqual(position(), FIXED)

    def test_expired_hours_not_returned(self):
        self.weather.snapshot()
        self.now += 86400
        self.result = OSError("offline")
        self.assertEqual(self.weather.snapshot()["forecast"], [])


if __name__ == "__main__":
    unittest.main()
