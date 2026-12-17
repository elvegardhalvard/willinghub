import tempfile
import unittest
from pathlib import Path

from shelly_charger import ChargerPlug, PlugError
from shore_power import ShorePower


class Fake:
    def __init__(self):
        self.on = False
        self.wh = 1200
        self.online = True

    def __call__(self, address, path, payload=None):
        if not self.online:
            raise PlugError("Offline")
        if path == "/shelly":
            return {"id": "test-plug", "gen": 3}
        if path == "/rpc/Switch.GetStatus?id=0":
            return {"id": 0, "output": self.on, "apower": 0, "aenergy": {"total": self.wh}}
        self.on = payload["params"]["on"]
        return {"result": {}}


class ShoreTest(unittest.TestCase):
    def test_energy_reset_persistence_and_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "data.db"
            device = Fake()
            plugs = {"1": ChargerPlug("10.15.1.120", "test-plug", device),
                     "2": ChargerPlug(), "3": ChargerPlug()}
            shore = ShorePower(db, plugs)
            self.assertEqual(shore.status("1")["consumption_kwh"], 1.2)
            self.assertEqual(shore.status("1")["consumption_kwh"], 1.2)
            self.assertTrue(shore.power("1", True)["output"])
            self.assertEqual(shore.reset("1")["consumption_kwh"], 0)
            self.assertTrue(device.on)
            self.assertEqual(device.wh, 1200)
            shore.rename("1", "Lys i masten")
            device.wh = 1500
            shore = ShorePower(db, plugs)
            self.assertEqual(shore.status("1")["name"], "Lys i masten")
            self.assertAlmostEqual(shore.status("1")["consumption_kwh"], 0.3)
            device.wh = 50
            self.assertAlmostEqual(shore.status("1")["consumption_kwh"], 0.35)
            device.online = False
            self.assertAlmostEqual(shore.status("1")["consumption_kwh"], 0.35)
            with self.assertRaises(PlugError):
                shore.reset("1")
            self.assertFalse(shore.status("2")["configured"])
            shore.rename("2", "Varme")
            self.assertEqual(shore.status("2")["name"], "Varme")
            self.assertIsNone(shore.status("3")["consumption_kwh"])


if __name__ == "__main__":
    unittest.main()
