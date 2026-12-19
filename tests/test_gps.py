import datetime
import json
import unittest
from unittest.mock import MagicMock, patch

from willinghub_gps import GPSMonitor
from weather import position_from_monitor


class GPSTests(unittest.TestCase):
    def setUp(self):
        self.wall = 1_800_000_000
        self.tick = 100
        self.gps = GPSMonitor(lambda: self.wall, lambda: self.tick)

    def advance(self, seconds):
        self.wall += seconds
        self.tick += seconds

    def tpv(self, stamp=None, **kwargs):
        return dict({
            "class": "TPV", "mode": 3, "lat": 60.1234, "lon": 11.5678,
            "time": datetime.datetime.fromtimestamp(self.wall if stamp is None else stamp,
                                                     datetime.timezone.utc).isoformat(),
            "speed": 1, "track": 90, "eph": 16.15,
        }, **kwargs)

    def test_valid_fix_and_sky(self):
        self.gps.ingest(self.tpv())
        self.gps.ingest({"class": "SKY", "hdop": 0.85, "nSat": 16, "uSat": 12})
        self.gps.ingest({"class": "SKY", "uSat": 13})
        data = self.gps.snapshot()
        self.assertTrue(data["fresh"])
        self.assertEqual(data["status"], "connected")
        self.assertAlmostEqual(data["speed_knots"], 1.94384, places=4)
        self.assertEqual(data["course"], 90)
        self.assertEqual(data["satellites_visible"], 16)
        self.assertEqual(data["satellites_used"], 13)

    def test_freeze_duplicates_and_recovery(self):
        old = self.tpv()
        self.gps.ingest(old)
        self.advance(6)
        self.gps.ingest(dict(old, eph=12))
        self.assertEqual(self.gps.snapshot()["status"], "delayed")
        self.advance(10)
        self.gps.ingest(old)
        data = self.gps.snapshot()
        self.assertEqual(data["status"], "lost")
        self.assertEqual(data["lat"], 60.1234)
        self.assertEqual(data["age_seconds"], 16)
        self.assertIsNone(data["speed_knots"])
        self.assertEqual(position_from_monitor(self.gps)[3], "gps_last")
        self.gps.ingest(self.tpv(lat=60.2))
        self.assertEqual(self.gps.snapshot()["lat"], 60.2)
        self.assertTrue(self.gps.snapshot()["fresh"])
        self.assertEqual(position_from_monitor(self.gps)[3], "gps")

    def test_no_fix_cannot_reuse_cached_position(self):
        old = self.tpv()
        self.gps.ingest(old)
        self.advance(1)
        self.gps.ingest({"class": "TPV", "mode": 1})
        self.assertEqual(self.gps.snapshot()["status"], "searching")
        self.gps.ingest(old)
        self.assertFalse(self.gps.snapshot()["fresh"])
        self.advance(16)
        self.assertEqual(self.gps.snapshot()["status"], "lost")
        self.gps.ingest(self.tpv())
        self.assertTrue(self.gps.snapshot()["fresh"])

    def test_reject_stale_future_invalid_fix_at_start(self):
        for data in (self.tpv(stamp=self.wall-60), self.tpv(stamp=self.wall+60),
                     self.tpv(lat=91), self.tpv(lon=float("nan")),
                     self.tpv(mode=0), self.tpv(time="bad"), self.tpv(time=None)):
            self.gps.ingest(data)
            self.assertIsNone(self.gps.snapshot()["lat"])
        self.assertEqual(self.gps.snapshot()["status"], "unavailable")

    def test_old_fixes_not_renewed_on_start_and_cog_hidden_at_rest(self):
        self.gps.ingest(self.tpv(stamp=self.wall-8, speed=0))
        self.assertEqual(self.gps.snapshot()["status"], "delayed")
        self.gps.ingest(self.tpv(speed=0))
        self.assertEqual(self.gps.snapshot()["speed_knots"], 0)
        self.assertIsNone(self.gps.snapshot()["course"])

    def test_transport_reconnect_and_split_json(self):
        first = MagicMock()
        first.__enter__.return_value = first
        first.recv.side_effect = OSError("GPSD stopped")
        second = MagicMock()
        second.__enter__.return_value = second
        line = json.dumps(self.tpv()).encode() + b"\n"
        second.recv.side_effect = [b"broken json\n" + line[:20], line[20:], b""]
        # Stop the infinite worker after its second cycle.
        with patch("willinghub_gps.socket.create_connection", side_effect=[first, second]) as connect:
            with patch("willinghub_gps.time.sleep", side_effect=[None, StopIteration]):
                with self.assertRaises(StopIteration):
                    self.gps.run()
        self.assertEqual(connect.call_count, 2)
        self.assertTrue(self.gps.snapshot()["fresh"])
        self.assertFalse(self.gps.snapshot()["gpsd_connected"])
        self.assertIn(b'"json":true', second.sendall.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
