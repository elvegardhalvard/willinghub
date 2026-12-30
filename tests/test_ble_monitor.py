import asyncio
import logging
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from shelly_climate import ClimateMonitor, BTHOME_UUID
from willinghub_ble import BLEMonitor, VIC, QUIET_SECONDS, valid_payload


class BLEMonitorTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.tick = 100
        self.climate = ClimateMonitor(Path(self.directory.name) / "test.sqlite",
                                      {"saloon": "AA:BB:CC:11:22:33"})
        self.update = Mock()
        self.decoder = Mock(return_value={"voltage": 13.2, "current": 0.0, "soc": 90})
        self.monitor = BLEMonitor({"SMARTSHUNT": self.update}, self.climate,
                                  logging.getLogger("test"), env={
            "SMARTSHUNT_ADDRESS": "11:22:33:44:55:66",
            "SMARTSHUNT_KEY": "00" * 16,
        }, decoder=self.decoder, clock=lambda: self.tick)

    def adv(self, address, raw=None, service=None):
        self.monitor.receive(SimpleNamespace(address=address), SimpleNamespace(
            manufacturer_data={VIC: raw} if raw else {},
            service_data={BTHOME_UUID: service} if service else {}))

    def test_routes_both_protocols_and_filters_other_devices(self):
        self.adv("unknown", b"\x10abc")
        self.update.assert_not_called()
        self.adv("11:22:33:44:55:66", b"\x10abc")
        self.update.assert_called_once_with({"voltage": 13.2, "current": 0.0, "soc": 90})
        self.adv("aa:bb:cc:11:22:33", service=bytes.fromhex("40 00 81 01 64 1e 01 2e 22 45 a9 00"))
        self.assertEqual(self.climate.snapshot()["saloon"]["temperature_c"], 16.9)
        status = self.monitor.snapshot()
        self.assertTrue(status["devices"]["SMARTSHUNT"]["fresh"])
        self.assertTrue(status["devices"]["shelly_saloon"]["fresh"])
        self.assertNotIn("00" * 16, str(status))

    def test_duplicate_does_not_renew_age_and_new_packet_recovers(self):
        self.adv("11:22:33:44:55:66", b"\x10abc")
        self.tick += 65
        self.adv("11:22:33:44:55:66", b"\x10abc")
        self.assertFalse(self.monitor.snapshot()["devices"]["SMARTSHUNT"]["fresh"])
        self.update.assert_called_once()
        self.adv("11:22:33:44:55:66", b"\x10new")
        self.assertTrue(self.monitor.snapshot()["devices"]["SMARTSHUNT"]["fresh"])

    def test_decode_failure_isolated_and_recovers(self):
        self.decoder.side_effect = ValueError("private data")
        self.adv("11:22:33:44:55:66", b"\x10bad")
        self.assertEqual(self.monitor.snapshot()["devices"]["SMARTSHUNT"]["error"], "ValueError")
        self.adv("aa:bb:cc:11:22:33", service=bytes.fromhex("40 00 81 01 64 1e 01 2e 22 45 a9 00"))
        self.assertTrue(self.monitor.snapshot()["devices"]["shelly_saloon"]["fresh"])
        self.decoder.side_effect = None
        self.adv("11:22:33:44:55:66", b"\x10bad")
        self.assertTrue(self.monitor.snapshot()["devices"]["SMARTSHUNT"]["fresh"])
        self.assertIsNone(self.monitor.snapshot()["devices"]["SMARTSHUNT"]["error"])

    def test_zero_values_valid(self):
        self.assertTrue(valid_payload("SMARTSOLAR", {"solar_power": 0}))
        self.assertTrue(valid_payload("BLUE_SMART", {"output_current1": 0}))
        self.assertFalse(valid_payload("SMARTSHUNT", {"voltage": 13, "current": None}))

    def test_quiet_scan_restarts_and_releases(self):
        scanner = SimpleNamespace(start=AsyncMock(), stop=AsyncMock())
        self.monitor.scanner_factory = Mock(return_value=scanner)
        async def advance(_):
            self.tick += QUIET_SECONDS + 1
        with patch("willinghub_ble.asyncio.sleep", side_effect=advance):
            result = asyncio.run(self.monitor._session())
        self.assertIn("180", result)
        scanner.start.assert_awaited_once()
        scanner.stop.assert_awaited_once()

    def test_active_shelly_allows_one_recycle_for_missing_victron(self):
        scanner = SimpleNamespace(start=AsyncMock(), stop=AsyncMock())
        self.monitor.scanner_factory = Mock(return_value=scanner)
        async def advance(_):
            self.tick += QUIET_SECONDS - 1
            self.monitor._mark("shelly_saloon")
            if self.tick > QUIET_SECONDS * 3:
                self.monitor.stop()
        with patch("willinghub_ble.asyncio.sleep", side_effect=advance):
            self.assertIn("SMARTSHUNT", asyncio.run(self.monitor._session()))
            # The same outage must not interrupt the functioning Shelly again.
            self.monitor.stop_event.clear()
            self.assertIsNone(asyncio.run(self.monitor._session()))
        self.assertEqual(scanner.stop.await_count, 2)

    def test_start_failure_retries_and_clean_stop(self):
        broken = SimpleNamespace(start=AsyncMock(side_effect=OSError("BlueZ")), stop=AsyncMock())
        async def stop_on_start():
            self.monitor.stop()
        good = SimpleNamespace(start=AsyncMock(side_effect=stop_on_start), stop=AsyncMock())
        self.monitor.scanner_factory = Mock(side_effect=[broken, good])
        with patch.object(self.monitor.stop_event, "wait", return_value=False):
            self.monitor.run()
        self.assertEqual(self.monitor.snapshot()["state"], "stopped")
        self.assertEqual(self.monitor.snapshot()["scan_attempts"], 2)
        broken.stop.assert_awaited_once()
        good.stop.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
