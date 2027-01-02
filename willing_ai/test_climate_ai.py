import unittest
from unittest.mock import patch

from willing_ai.runtime import chat, answer_intent


class ClimateAITests(unittest.TestCase):
    def setUp(self):
        self.snapshot = {
            "battery": {"fresh": True, "soc": 76.5, "voltage": 13.2},
            "solar": {"fresh": True, "power": 42},
            "charger": {"current": 3},
            "climate": {
                "forepeak": {"configured": True, "fresh": True,
                             "temperature_c": 20.5, "humidity_pct": 62},
                "saloon": {"configured": True, "fresh": True,
                           "temperature_c": 15.8, "humidity_pct": 45.1},
            },
        }
        self.forecast = lambda: {"soc": 76.5, "capacity_wh": 2560,
                                 "net": {"daily_wh": 512}}

    def query(self, q):
        with patch("willing_ai.runtime.predict", side_effect=AssertionError("Unexpected encoder")), \
                patch("willing_ai.runtime.generate", side_effect=AssertionError("Unexpected decoder")):
            return chat(q, self.snapshot, self.forecast)

    def test_temperature_one_room(self):
        result = self.query("Hvor varmt er det i forpiggen?")[0]
        self.assertEqual(result["intent"], "temperature_status")
        self.assertEqual(result["routing"], "climate_rule")
        self.assertIsNone(result["confidence"])
        self.assertIn("20,5 °C", result["response"])
        self.assertNotIn("Salong", result["response"])
        self.assertNotIn("62", result["response"])

    def test_humidity_one_room(self):
        result = self.query("Hva er luftfuktigheten i salongen?")[0]
        self.assertEqual(result["intent"], "humidity_status")
        self.assertIn("45,1 %", result["response"])
        self.assertNotIn("15,8", result["response"])
        self.assertNotIn("Forpigg", result["response"])

    def test_both_metrics_shared_room(self):
        results = self.query("Temperatur og luftfuktighet i salongen")
        self.assertEqual(len(results), 1)
        self.assertIn("15,8 °C", results[0]["response"])
        self.assertIn("45,1 %", results[0]["response"])
        self.assertNotIn("Forpigg", results[0]["response"])

    def test_both_metrics_room_in_first_clause(self):
        results = self.query("Temperatur i salongen og luftfuktighet")
        self.assertEqual(len(results), 1)
        self.assertIn("45,1 %", results[0]["response"])
        self.assertNotIn("Forpigg", results[0]["response"])

    def test_two_rooms(self):
        results = self.query("Temperatur i salongen og forpiggen")
        self.assertEqual(len(results), 1)
        self.assertIn("15,8 °C", results[0]["response"])
        self.assertIn("20,5 °C", results[0]["response"])

    def test_all_rooms_default(self):
        result = self.query("Hvor kaldt er det i båten?")[0]["response"]
        self.assertIn("20,5 °C", result)
        self.assertIn("15,8 °C", result)

    def test_distinct_room_requests_not_merged(self):
        results = self.query("Temperatur i salongen og luftfuktighet i forpiggen")
        self.assertEqual(len(results), 2)
        self.assertIn("15,8 °C", results[0]["response"])
        self.assertNotIn("Forpigg", results[0]["response"])
        self.assertIn("62,0 %", results[1]["response"])
        self.assertNotIn("Salong", results[1]["response"])

    def test_stale_and_unconfigured(self):
        self.snapshot["climate"]["forepeak"]["fresh"] = False
        self.snapshot["climate"]["saloon"]["configured"] = False
        result = self.query("Temperatur og luftfuktighet")[0]["response"]
        self.assertIn("ingen ferske klimadata", result)
        self.assertIn("ikke konfigurert", result)
        self.assertNotIn("20,5", result)
        self.assertNotIn("45,1", result)

    def test_invalid_measurements(self):
        self.snapshot["climate"]["forepeak"]["temperature_c"] = float("nan")
        self.snapshot["climate"]["forepeak"]["humidity_pct"] = 120
        result = self.query("Temperatur og fuktighet i forpiggen")[0]["response"]
        self.assertIn("ingen gyldig temperaturmåling", result)
        self.assertIn("ingen gyldig luftfuktighetsmåling", result)

    def test_zero_and_negative_valid(self):
        self.snapshot["climate"]["forepeak"]["temperature_c"] = -2.4
        self.snapshot["climate"]["forepeak"]["humidity_pct"] = 0
        result = self.query("Temperatur og luftfuktighet i forpiggen")[0]["response"]
        self.assertIn("-2,4 °C", result)
        self.assertIn("0,0 %", result)

    def test_unsupported_location(self):
        result = self.query("Hva er temperaturen på motoren?")[0]["response"]
        self.assertIn("bare temperatur- og luftfuktighetsdata", result)
        self.assertNotIn("20,5", result)

    def test_no_climate_snapshot(self):
        prompt, error = answer_intent("temperature_status", {}, self.forecast)
        self.assertIn("ikke konfigurert", prompt)
        self.assertIsNone(error)

    def test_original_encoder_path_and_mixed_request(self):
        with patch("willing_ai.runtime.predict", return_value=("battery_status", .99)) as predict, \
                patch("willing_ai.runtime.generate", return_value=""):
            results = chat("Temperatur i salongen og batteri?", self.snapshot, self.forecast)
        self.assertEqual([r["intent"] for r in results], ["temperature_status", "battery_status"])
        self.assertEqual(results[1]["response"], "Batteri: 76.5 %")
        predict.assert_called_once_with("batteri")

    def test_status_report_includes_both_metrics(self):
        with patch("willing_ai.runtime.generate", return_value=""):
            results = chat("Status på båten", self.snapshot, self.forecast)
        self.assertEqual(len(results), 5)
        self.assertEqual(results[-1]["intent"], "climate_status")
        self.assertIn("20,5 °C", results[-1]["response"])
        self.assertIn("45,1 %", results[-1]["response"])

    def test_encoder_temperature_fallback(self):
        with patch("willing_ai.runtime.predict", return_value=("temperature_status", .9)), \
                patch("willing_ai.runtime.generate", side_effect=AssertionError):
            result = chat("Hvor mange grader?", self.snapshot, self.forecast)[0]
        self.assertEqual(result["routing"], "encoder")
        self.assertIn("20,5 °C", result["response"])


if __name__ == "__main__":
    unittest.main()
