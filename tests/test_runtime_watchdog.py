import unittest
from unittest.mock import patch
from types import SimpleNamespace
import logging

import willinghub_watchdog as wd
from willinghub_ble import BLEMonitor

PROFILE = "01234567-89ab-cdef-0123-456789abcdef"
HEALTH = {"alive": True, "ble": {"devices": {}}}


class WatchdogTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.state = {}
        self.config = {}
        self.w = wd.Watchdog(self.state, clock=lambda: self.now, config=self.config)
        self.health = self.mock("local_health", return_value=HEALTH)
        self.internet = self.mock("internet_ok", return_value=True)
        self.units = self.mock("unit_state", return_value="active")
        self.tail = self.mock("tailscale_state", return_value="healthy")
        self.cmd = self.mock("command", return_value=(0, ""))

    def mock(self, name, **kwargs):
        p = patch.object(wd, name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def runs(self, count):
        for _ in range(count):
            self.w.run()
            self.now += 60

    def actions(self):
        return [call.args for call in self.cmd.call_args_list
                if "restart" in call.args or "up" in call.args]

    def test_local_app_restart_and_cooldown(self):
        self.health.return_value = None
        self.runs(2)
        self.assertEqual(self.actions(), [])
        self.runs(1)
        self.assertEqual(self.actions(), [("/usr/bin/systemctl", "restart", "willinghub.service")])
        self.runs(6)
        self.assertEqual(len(self.actions()), 1)
        self.now += 900
        self.runs(1)
        self.assertEqual(len(self.actions()), 2)

    def test_intentional_stop(self):
        self.health.return_value = None
        self.units.side_effect = lambda u: "inactive" if u == "willinghub.service" else "active"
        self.runs(8)
        self.assertEqual(self.actions(), [])

    def test_upstream_failure_does_not_restart_tailscale_or_connected_wifi(self):
        self.internet.return_value = False
        self.config["WILLINGHUB_WIFI_UUID"] = PROFILE
        self.cmd.return_value = (0, PROFILE + ":wlan0")
        self.runs(8)
        self.assertEqual(self.actions(), [])
        self.tail.assert_not_called()

    def test_explicit_profile_reconnect_when_disconnected(self):
        self.internet.return_value = False
        self.config["WILLINGHUB_WIFI_UUID"] = PROFILE
        self.runs(4)
        self.assertEqual(self.actions(), [])
        self.runs(1)
        self.assertEqual(self.actions(), [("/usr/bin/nmcli", "--wait", "25", "connection",
                                          "up", "uuid", PROFILE, "ifname", "wlan0")])

    def test_never_replace_other_active_profile(self):
        self.config["WILLINGHUB_WIFI_UUID"] = PROFILE
        self.cmd.return_value = (0, "different:wlan0")
        self.runs(8)
        self.assertEqual(self.actions(), [])

    def test_tail_recover_only_when_internet_works(self):
        self.tail.return_value = "unhealthy"
        self.runs(3)
        self.assertEqual(self.actions(), [("/usr/bin/systemctl", "restart", "tailscaled.service")])

    def test_tailscale_manual_state(self):
        self.tail.return_value = "manual"
        self.runs(6)
        self.assertEqual(self.actions(), [])

    def test_bluetooth_recover_opt_in_and_only_after_fault(self):
        self.health.return_value = {"alive": True, "ble": {"devices": {
            "SMARTSHUNT": {"expected": True, "fresh": False, "age_seconds": 800}}}}
        self.cmd.return_value = (0, "Powered: no")
        self.runs(4)
        self.assertEqual(self.actions(), [])
        self.config["WILLINGHUB_BLUETOOTH_RECOVERY"] = "yes"
        self.runs(3)
        self.assertEqual(self.actions(), [("/usr/bin/systemctl", "restart", "bluetooth.service")])

    def test_bluetooth_stalled_discovery(self):
        self.config["WILLINGHUB_BLUETOOTH_RECOVERY"] = "yes"
        self.cmd.return_value = (0, "Powered: yes")
        self.health.return_value = {"alive": True, "ble": {"scan_attempts": 4, "devices": {
            "SMARTSHUNT": {"expected": True, "fresh": False, "age_seconds": 800}}}}
        self.runs(3)
        self.assertEqual(self.actions(), [("/usr/bin/systemctl", "restart", "bluetooth.service")])


class BLERecoveryTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        env = {}
        for i, name in enumerate(("SMARTSHUNT", "SMARTSOLAR", "BLUE_SMART")):
            env[name + "_ADDRESS"] = "AA:BB:CC:DD:EE:0" + str(i)
            env[name + "_KEY"] = "0" * 32
        self.monitor = BLEMonitor({name: lambda data: None for name in ("SMARTSHUNT", "SMARTSOLAR", "BLUE_SMART")},
                                  SimpleNamespace(addresses={}), logging.getLogger("test"),
                                  env=env, clock=lambda: self.now)

    def test_partial_stale_once_until_recovered(self):
        self.now = 301
        self.monitor._mark("SMARTSHUNT")
        self.assertIn("SMARTSOLAR", self.monitor._recovery_reason(0))
        self.now = 1000
        self.monitor._mark("SMARTSHUNT")
        self.assertIsNone(self.monitor._recovery_reason(301))
        self.monitor._mark("SMARTSOLAR")
        self.now = 1400
        self.monitor._mark("SMARTSHUNT")
        self.assertIn("SMARTSOLAR", self.monitor._recovery_reason(301))

    def test_full_silence_recovery(self):
        self.now = 181
        self.assertIn("180", self.monitor._recovery_reason(0))

    def test_charger_does_not_force_partial_recovery(self):
        self.now = 350
        self.monitor._mark("SMARTSHUNT")
        self.monitor._mark("SMARTSOLAR")
        self.assertIsNone(self.monitor._recovery_reason(0))


if __name__ == "__main__":
    unittest.main()
