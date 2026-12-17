import unittest
try:
    from flask import Flask
except ImportError:
    Flask = None
from shelly_charger import ChargerPlug, PlugError, init_charger_plug


class Fake:
    def __init__(self):
        self.device_id = "plug-test"
        self.on = False
        self.writes = []
        self.fail = False

    def __call__(self, address, path, payload=None):
        if self.fail:
            raise PlugError("Smartpluggen svarer ikke")
        if path == "/shelly":
            return {"id": self.device_id, "gen": 3}
        if path == "/rpc/Switch.GetStatus?id=0":
            return {"id": 0, "output": self.on, "apower": 0.0, "voltage": 227.7,
                    "current": 0, "aenergy": {"total": 1500}}
        self.writes.append(payload)
        self.on = payload["params"]["on"]
        return {"id": 1, "result": {"was_on": not self.on}}


@unittest.skipIf(Flask is None, "Flask not installed")
class PlugTest(unittest.TestCase):
    def setUp(self):
        self.device = Fake()
        self.plug = ChargerPlug("10.15.0.235", "plug-test", self.device)
        self.app = Flask(__name__)
        init_charger_plug(self.app, self.plug)
        self.client = self.app.test_client()

    def test_status_and_explicit_switch(self):
        result = self.client.get("/api/charger-plug").get_json()
        self.assertFalse(result["output"])
        self.assertEqual(result["voltage_v"], 227.7)
        self.assertEqual(result["energy_kwh"], 1.5)
        self.assertEqual(self.device.writes, [])
        self.assertTrue(self.client.post("/api/charger-plug", json={"on": True}).get_json()["output"])
        self.assertTrue(self.device.writes[-1]["params"]["on"])
        self.client.post("/api/charger-plug", json={"on": True})
        self.assertEqual(len(self.device.writes), 1)
        self.assertFalse(self.client.post("/api/charger-plug", json={"on": False}).get_json()["output"])

    def test_wrong_identity_and_invalid_payload(self):
        self.assertEqual(self.client.post("/api/charger-plug", json={"on": "true"}).status_code, 400)
        self.assertEqual(self.client.post("/api/charger-plug", json={"on": True}, headers={"Sec-Fetch-Site": "cross-site"}).status_code, 403)
        self.device.device_id = "some-other-plug"
        self.assertEqual(self.client.post("/api/charger-plug", json={"on": True}).status_code, 503)
        self.assertEqual(self.device.writes, [])
        self.assertFalse(self.client.get("/api/charger-plug").get_json()["online"])

    def test_unavailable(self):
        self.device.fail = True
        self.assertIsNone(self.client.get("/api/charger-plug").get_json()["output"])
        self.assertEqual(self.client.post("/api/charger-plug", json={"on": True}).status_code, 503)


class PlugCoreTest(unittest.TestCase):
    def test_status_and_power(self):
        device = Fake()
        plug = ChargerPlug("10.15.0.235", "plug-test", device)
        self.assertFalse(plug.status()["output"])
        self.assertEqual(plug.status()["energy_kwh"], 1.5)
        self.assertEqual(device.writes, [])
        self.assertTrue(plug.set_power(True)["output"])
        plug.set_power(True)
        self.assertEqual(len(device.writes), 1)
        self.assertFalse(plug.set_power(False)["output"])

    def test_wrong_device_and_unavailable(self):
        device = Fake()
        plug = ChargerPlug("10.15.0.235", "plug-test", device)
        device.device_id = "wrong-device"
        with self.assertRaises(PlugError):
            plug.set_power(True)
        self.assertEqual(device.writes, [])
        device.fail = True
        with self.assertRaises(PlugError):
            plug.status()


if __name__ == "__main__":
    unittest.main()
