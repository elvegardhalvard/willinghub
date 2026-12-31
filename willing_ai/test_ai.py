import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from flask import Flask
from willing_ai.runtime import answer_intent, safe_response, chat
from willing_ai.routes import init_ai

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.snapshot = {"battery":{"fresh":True,"soc":76.5,"voltage":13.2},
                         "solar":{"fresh":True,"power":0},"charger":None}
        self.forecast = lambda: {"soc":76.5,"capacity_wh":2560,"net":{"daily_wh":512}}
        app = Flask(__name__)
        init_ai(app, lambda:self.snapshot, self.forecast, Path(self.tmp.name)/"willing.db")
        self.client = app.test_client()

    def test_stale(self):
        self.snapshot["battery"]["fresh"] = False
        self.assertIsNone(answer_intent("battery_status", self.snapshot, self.forecast)[0])
        self.assertIsNone(answer_intent("charger_status", self.snapshot, self.forecast)[0])
        self.assertEqual(answer_intent("solar_status", self.snapshot, self.forecast)[0], "Solcelle: 0 W")

    def test_decoder_guard(self):
        with patch("willing_ai.runtime.generate", return_value="Du har <VALUE> % batteri igjen."):
            self.assertEqual(safe_response("Batteri: 76.5 %","battery_status"),"Du har 76,5 % batteri igjen.")
            self.assertEqual(safe_response("Solcelle: 42 W","solar_status"),"Solcelle: 42 W")

    def test_feedback(self):
        with patch("willing_ai.runtime.predict", return_value=("battery_status", .99)), patch("willing_ai.runtime.generate", return_value=""):
            r = self.client.post("/api/ai/chat",json={"question":"Batteri?"})
        self.assertEqual(r.status_code,200)
        part = r.json["parts"][0]
        self.assertEqual(part["sensor_snapshot"]["battery"]["soc"],76.5)
        self.assertEqual(self.client.post("/api/ai/feedback",json={"id":part["id"],"rating":-1,"correction":"Bedre svar"}).status_code,200)
        self.assertEqual(self.client.get("/api/ai/status").json["bad"],1)
        self.assertIn(b"Bedre svar",self.client.get("/api/ai/export").data)

    def test_climate_feedback(self):
        self.snapshot["climate"] = {
            "forepeak": {"configured": True, "fresh": True,
                         "temperature_c": 20.5, "humidity_pct": 62},
            "saloon": {"configured": True, "fresh": False,
                       "temperature_c": 15.8, "humidity_pct": 45.1},
        }
        with patch("willing_ai.runtime.predict", side_effect=AssertionError("Encoder not needed")), \
                patch("willing_ai.runtime.generate", side_effect=AssertionError("Decoder not needed")):
            r = self.client.post("/api/ai/chat", json={"question": "Temperatur og luftfuktighet i forpiggen"})
        self.assertEqual(r.status_code, 200)
        part = r.json["parts"][0]
        self.assertEqual(part["routing"], "climate_rule")
        self.assertIsNone(part["confidence"])
        self.assertIn("20,5 °C", part["response"])
        self.assertIn("62,0 %", part["response"])
        self.assertEqual(part["sensor_snapshot"]["climate"]["forepeak"]["humidity_pct"], 62)
        self.assertEqual(self.client.post("/api/ai/feedback", json={"id": part["id"], "rating": 1}).status_code, 200)
        self.assertIn(b"climate_rule", self.client.get("/api/ai/export").data)

    def test_model_failure(self):
        with patch("willing_ai.runtime.predict",side_effect=RuntimeError("test")):
            self.assertEqual(self.client.post("/api/ai/chat",json={"question":"Batteri?"}).status_code,503)
        self.assertEqual(self.client.get("/api/ai/status").status_code,200)

if __name__ == "__main__":
    unittest.main()
