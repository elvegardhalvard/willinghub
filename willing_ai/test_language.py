import unittest
from pathlib import Path

from willing_ai.evaluate_language import encode, lexical_report, load_cases, summarize
from willing_ai.train_encoder_v2 import split_examples, tokenize, read_data

ROOT = Path(__file__).resolve().parent


class LanguageTests(unittest.TestCase):
    def setUp(self):
        self.meta = {"vocab": {"<PAD>": 0, "<UNK>": 1, "sjekk": 2},
                     "config": {"pad_id": 0, "unk_id": 1},
                     "input_length": 4, "classes": ["battery_status", "unknown"]}

    def test_encoder_tokenization_matches_runtime(self):
        self.assertEqual(encode("Sjekk batteriet!", self.meta), [2, 1, 0, 0])
        self.assertEqual(encode("", self.meta), [1, 0, 0, 0])

    def test_collision_across_intents(self):
        report = lexical_report([("Sjekk batteriet", "battery_status"),
                                 ("Sjekk kjøleskapet", "unknown")], self.meta)
        self.assertEqual(report["oov_ratio"], .5)
        self.assertEqual(len(report["cross_intent_collisions"]), 1)

    def test_abstention_metrics(self):
        rows = [{"expected": "battery_status", "predicted": "battery_status", "confidence": .9},
                {"expected": "battery_status", "predicted": "unknown", "confidence": .9},
                {"expected": "unknown", "predicted": "battery_status", "confidence": .99},
                {"expected": "unknown", "predicted": "battery_status", "confidence": .4}]
        result = summarize(rows, .7)
        self.assertEqual(result["raw_accuracy"], .25)
        self.assertEqual(result["coverage"], .5)
        self.assertEqual(result["accepted_accuracy"], .5)
        self.assertEqual(result["unknown_rejected"], 1)
        self.assertEqual(len(result["high_confidence_wrong"]), 1)

    def test_candidate_split_excludes_benchmark_and_validation(self):
        legacy = {"battery_status": ["known battery", "benchmark battery", "shared"],
                  "unknown": ["known unknown", "benchmark unknown", "shared"]}
        additions = {k: [f"{k} phrase {i}" for i in range(12)] for k in legacy}
        benchmark = {"battery_status": ["benchmark battery"], "unknown": ["benchmark unknown"]}
        classes, train, val = split_examples(legacy, legacy, additions, benchmark)
        self.assertEqual((classes, train, val), split_examples(legacy, legacy, additions, benchmark))
        train_q = {q for q, _ in train}
        val_q = {q for q, _ in val}
        self.assertFalse(train_q & val_q)
        self.assertFalse((train_q | val_q) & {tokenize(q) for v in benchmark.values() for q in v})
        self.assertNotIn(tokenize("shared"), train_q)

    def test_frozen_benchmark_and_additions_disjoint(self):
        metadata = read_data(ROOT / "models/encoder_v1.json")
        cases = load_cases(ROOT / "data/language_benchmark.json", metadata)
        additions = read_data(ROOT / "data/language_training_additions.json")
        self.assertEqual(len(cases), 110)
        self.assertFalse({tokenize(q) for q, _ in cases} &
                         {tokenize(q) for qs in additions.values() for q in qs})


if __name__ == "__main__":
    unittest.main()
