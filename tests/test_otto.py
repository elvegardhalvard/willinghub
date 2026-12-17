import unittest
from otto_dehumidifier import Otto, OttoError, parse_status, valid


DPS = {"1": True, "2": 40, "5": "Manual", "6": 40, "8": True, "10": False,
       "16": False, "17": "cancel", "19": 0}


class Fake:
    def __init__(self):
        self.dps = dict(DPS)
        self.writes = []
        self.ignore = False

    def status(self):
        return {"dps": dict(self.dps)}

    def set_value(self, dp, value):
        self.writes.append((dp, value))
        if not self.ignore:
            self.dps[str(dp)] = value
        return {}


class OttoTest(unittest.TestCase):
    def setUp(self):
        self.fake = Fake()
        self.otto = Otto("10.15.1.45", "test", "0123456789abcdef",
                         factory=lambda *args: self.fake, sleep=lambda _: None)

    def test_parse_actual_dps(self):
        state = self.otto.status()
        self.assertTrue(state["power"])
        self.assertEqual(state["target_humidity"], 40)
        self.assertEqual(state["humidity"], 40)
        self.assertEqual(state["mode"], "Manual")
        self.assertEqual(state["fault"], 0)
        self.assertEqual(self.fake.writes, [])

    def test_validated_commands(self):
        self.assertEqual(self.otto.set("target_humidity", 55)["target_humidity"], 55)
        self.assertEqual(self.fake.writes[-1], (2, 55))
        self.assertFalse(self.otto.set("power", False)["power"])
        self.assertEqual(self.otto.set("timer", "2h")["timer"], "2h")
        for field, value in (("target_humidity", 43), ("target_humidity", 85), ("power", 1),
                             ("timer", "24h"), ("mode", "auto"), ("anion", True)):
            with self.assertRaises(ValueError):
                self.otto.set(field, value)

    def test_no_confirmation_and_fault(self):
        self.fake.ignore = True
        with self.assertRaises(OttoError):
            self.otto.set("swing", False)
        self.assertEqual(len(self.fake.writes), 1)
        self.fake.dps["1"] = False
        self.fake.dps["19"] = 1
        with self.assertRaises(OttoError):
            self.otto.set("power", True)
        self.assertEqual(len(self.fake.writes), 1)
        with self.assertRaises(OttoError):
            parse_status({"Error": "bad key"})


if __name__ == "__main__":
    unittest.main()
