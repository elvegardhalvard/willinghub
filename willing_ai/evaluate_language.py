"""Evaluate an encoder independently of Flask and the decoder.

Run from the repository root:
    python -m willing_ai.evaluate_language
    python -m willing_ai.evaluate_language --check-only
Candidate models can be passed using --model and --metadata.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
BENCHMARK = ROOT / "data" / "language_benchmark.json"


def tokenize(text):
    return re.findall(r"\w+", text.lower())


def encode(text, metadata):
    vocab, config = metadata["vocab"], metadata["config"]
    length = metadata["input_length"]
    tokens = tokenize(text)[:length]
    ids = [vocab.get(token, config["unk_id"]) for token in tokens]
    ids = ids or [config["unk_id"]]
    return ids + [config["pad_id"]] * (length - len(ids))


def load_cases(path, metadata):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if set(data) != set(metadata["classes"]):
        raise ValueError("Benchmark classes must match the encoder metadata.")
    seen = set()
    cases = []
    for expected, questions in data.items():
        for question in questions:
            key = tuple(tokenize(question))
            if not key or key in seen:
                raise ValueError(f"Empty or duplicate benchmark question: {question}")
            seen.add(key)
            cases.append((question, expected))
    return cases


def lexical_report(cases, metadata):
    vocab = metadata["vocab"]
    tokens = [token for q, _ in cases for token in tokenize(q)]
    unknown = sum(token not in vocab for token in tokens)
    groups = defaultdict(list)
    for q, expected in cases:
        groups[tuple(encode(q, metadata))].append((q, expected))
    collisions = [group for group in groups.values()
                  if len({label for _, label in group}) > 1]
    return {
        "examples": len(cases),
        "classes": dict(Counter(label for _, label in cases)),
        "oov_tokens": unknown,
        "tokens": len(tokens),
        "oov_ratio": unknown / len(tokens),
        "cross_intent_collisions": collisions,
    }


def summarize(results, threshold):
    raw_correct = sum(row["predicted"] == row["expected"] for row in results)
    accepted = [row for row in results if row["predicted"] != "unknown"
                and row["confidence"] >= threshold]
    accepted_correct = sum(row["predicted"] == row["expected"] for row in accepted)
    unknown = [row for row in results if row["expected"] == "unknown"]
    unknown_rejected = sum(row["predicted"] == "unknown" or row["confidence"] < threshold
                           for row in unknown)
    class_stats = {}
    for label in sorted({row["expected"] for row in results}):
        subset = [row for row in results if row["expected"] == label]
        class_stats[label] = {
            "correct": sum(row["predicted"] == label for row in subset),
            "total": len(subset),
        }
    high_confidence_wrong = [row for row in accepted if row["expected"] != row["predicted"]]
    return {
        "examples": len(results), "raw_correct": raw_correct,
        "raw_accuracy": raw_correct / len(results),
        "threshold": threshold, "accepted": len(accepted),
        "accepted_correct": accepted_correct,
        "accepted_accuracy": accepted_correct / len(accepted) if accepted else None,
        "coverage": len(accepted) / len(results),
        "unknown_rejected": unknown_rejected, "unknown_total": len(unknown),
        "per_class": class_stats,
        "high_confidence_wrong": sorted(high_confidence_wrong,
                                        key=lambda row: -row["confidence"]),
    }


def evaluate(cases, metadata, predict):
    rows = []
    for question, expected in cases:
        predicted, confidence = predict(question)
        rows.append({"question": question, "expected": expected,
                     "predicted": predicted, "confidence": float(confidence)})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", type=Path, default=BENCHMARK)
    parser.add_argument("--metadata", type=Path, default=ROOT / "models/encoder_v1.json")
    parser.add_argument("--model", type=Path, default=ROOT / "models/encoder_v1.onnx")
    parser.add_argument("--threshold", type=float, default=.7)
    parser.add_argument("--check-only", action="store_true")
    parser.add_argument("--report", type=Path, help="Optional local JSON report.")
    args = parser.parse_args()
    if not 0 <= args.threshold <= 1:
        parser.error("threshold must be between 0 and 1")
    metadata = json.loads(args.metadata.read_text(encoding="utf-8"))
    cases = load_cases(args.benchmark, metadata)
    lexical = lexical_report(cases, metadata)
    print(f"{lexical['examples']} challenge questions; OOV: {lexical['oov_ratio']:.1%}")
    print(f"Cross-intent token collisions: {len(lexical['cross_intent_collisions'])}")
    for group in lexical["cross_intent_collisions"]:
        print(" | ".join(f"{label}: {question}" for question, label in group))
    report = {"lexical": lexical}
    if not args.check_only:
        try:
            import numpy as np
            import onnxruntime as ort
        except ImportError:
            parser.error("Install numpy and onnxruntime, or use --check-only.")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        session = ort.InferenceSession(str(args.model), opts, providers=["CPUExecutionProvider"])

        def predict(question):
            x = np.array([encode(question, metadata)], dtype=np.int64)
            logits = session.run(["logits"], {"tokens": x})[0][0]
            exp = np.exp(logits - logits.max())
            probs = exp / exp.sum()
            index = int(probs.argmax())
            return metadata["classes"][index], probs[index]

        rows = evaluate(cases, metadata, predict)
        summary = summarize(rows, args.threshold)
        report.update(summary=summary, cases=rows)
        print(f"Raw accuracy: {summary['raw_correct']}/{len(rows)} ({summary['raw_accuracy']:.1%})")
        print(f"Accepted at threshold {args.threshold:.0%}: {summary['accepted']}/{len(rows)}")
        if summary["accepted_accuracy"] is not None:
            print(f"Accuracy among accepted answers: {summary['accepted_accuracy']:.1%}")
        print(f"Unknown rejected: {summary['unknown_rejected']}/{summary['unknown_total']}")
        print("By intent:")
        for label, values in summary["per_class"].items():
            print(f"  {label:24} {values['correct']:2}/{values['total']:2}")
        print("Accepted wrong predictions (highest confidence first):")
        for row in summary["high_confidence_wrong"]:
            print(f"  {row['confidence']:.1%} {row['expected']} -> {row['predicted']} | {row['question']}")
    if args.report:
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
