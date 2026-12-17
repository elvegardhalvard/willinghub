import tempfile
import unittest
from pathlib import Path
from shelly_climate import ClimateMonitor, decode_bthome

SALONG = bytes.fromhex("40 00 81 01 64 1e 01 2e 22 45 a9 00")
FORPIGG = bytes.fromhex("40 00 6e 01 64 1e 00 2e 1f 45 cb 00")


class ClimateTest(unittest.TestCase):
    def test_real_packets(self):
        self.assertEqual(decode_bthome(SALONG), dict(packet_id=129, battery_pct=100, humidity_pct=34, temperature_c=16.9))
        self.assertEqual(decode_bthome(FORPIGG)["temperature_c"], 20.3)
        self.assertEqual(decode_bthome(bytes.fromhex("40 2e 25 45 f6 ff"))["temperature_c"], -1)
        for invalid in ("41 2e 25 45 f6 ff", "40 2e 25 45 f6", "40 3a 01", "40 ff 01"):
            self.assertIsNone(decode_bthome(bytes.fromhex(invalid)))

    def test_live_and_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            monitor = ClimateMonitor(Path(tmp) / "data.db", {"saloon": "AA", "forepeak": "BB"})
            monitor.receive("aa", SALONG, now=1000, tick=10)
            monitor.receive("bb", FORPIGG, now=1001, tick=11)
            monitor.receive("other", FORPIGG, now=1002, tick=12)
            monitor.receive("aa", SALONG, now=1050, tick=60)
            result = monitor.snapshot(tick=70)
            self.assertEqual(result["saloon"]["age_seconds"], 60)
            self.assertTrue(result["forepeak"]["fresh"])
            self.assertFalse(monitor.snapshot(tick=190)["saloon"]["fresh"])
            monitor.record(now=1050, tick=60)
            monitor.record(now=1060, tick=70)
            self.assertEqual(len(monitor.history("saloon", now=1060)), 1)
            self.assertEqual(monitor.history("saloon", now=1060)[0]["temperature_c"], 16.9)
            monitor.receive("AA", SALONG[:2] + bytes([130]) + SALONG[3:], now=1320, tick=330)
            monitor.record(now=1320, tick=330)
            self.assertEqual(len(monitor.history("saloon", now=1320)), 2)


if __name__ == "__main__":
    unittest.main()
