"""Train a candidate encoder while keeping encoder_v1 and the runtime untouched.

    python -m willing_ai.train_encoder_v2 --legacy-data PATH
"""
import argparse
import ast
from collections import defaultdict
import copy
import json
import math
from pathlib import Path
import random
import re

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def tokenize(text):
    return tuple(re.findall(r"\w+", text.lower()))


def read_data(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def notebook_seed():
    notebook = read_data(ROOT / "notebooks" / "willing_encoder.ipynb")
    for cell in notebook["cells"]:
        if cell["cell_type"] != "code":
            continue
        try:
            tree = ast.parse("".join(cell["source"]))
        except SyntaxError:
            continue
        for statement in tree.body:
            if isinstance(statement, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == "training_data"
                    for t in statement.targets):
                return ast.literal_eval(statement.value)
    raise ValueError("Original notebook training_data not found")


def split_examples(legacy, seed, additions, benchmark, seed_value=42):
    classes = list(legacy)
    if set(classes) != set(additions) or set(classes) != set(benchmark):
        raise ValueError("Data sources must match the original ten intent classes.")
    frozen = {tokenize(text) for qs in benchmark.values() for text in qs}
    train, validation = [], []
    rng = random.Random(seed_value)

    # Natural examples, not synthetic paraphrases, form the development split.
    for label in classes:
        unique = list(dict.fromkeys(tokenize(q) for q in additions[label]))
        unique = [key for key in unique if key not in frozen]
        rng.shuffle(unique)
        heldout = set(unique[:max(3, len(unique) // 4)])
        validation.extend((key, label) for key in sorted(heldout))
        train.extend((key, label) for key in unique if key not in heldout)

    val_keys = {key for key, _ in validation}
    natural_labels = defaultdict(set)
    for key, label in train:
        natural_labels[key].add(label)
    if any(len(labels) > 1 for labels in natural_labels.values()):
        raise ValueError("Conflicting labels in natural training additions")
    seen = set(natural_labels)
    legacy_labels = defaultdict(set)
    for source in (legacy, seed):
        for label, questions in source.items():
            for question in questions:
                key = tokenize(question)
                if key and key not in frozen and key not in val_keys and key not in seen:
                    legacy_labels[key].add(label)
    train.extend((key, next(iter(labels))) for key, labels in legacy_labels.items()
                 if len(labels) == 1)
    # Reweight natural phrasing without letting it leak into validation.
    train.extend((key, next(iter(labels))) for key, labels in natural_labels.items()
                 for _ in range(2))
    rng.shuffle(train)
    rng.shuffle(validation)
    return classes, train, validation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy-data", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=60)
    parser.add_argument("--patience", type=int, default=10)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.epochs <= 0 or args.patience <= 0:
        parser.error("epochs and patience must be positive")
    import torch
    from torch import nn
    from torch.utils.data import DataLoader, TensorDataset
    from .export_onnx import Encoder, export

    # Keep the original architecture and use compatible checkpoint metadata.
    torch.manual_seed(args.seed)
    torch.set_num_threads(2)
    if hasattr(torch.backends, "mha"):
        torch.backends.mha.set_fastpath_enabled(False)
    metadata = read_data(ROOT / "models" / "encoder_v1.json")
    config = dict(metadata["config"])
    additions = read_data(DATA / "language_training_additions.json")
    benchmark = read_data(DATA / "language_benchmark.json")
    classes, train, val = split_examples(read_data(args.legacy_data), notebook_seed(),
                                          additions, benchmark, args.seed)
    if classes != metadata["classes"]:
        # Preserve output indices from the deployed encoder, even if file order differs.
        classes = metadata["classes"]
    pad_id, unk_id = config["pad_id"], config["unk_id"]
    vocab = {"<PAD>": pad_id, "<UNK>": unk_id}
    for tokens, _ in train:
        for token in tokens:
            if token not in vocab:
                vocab[token] = len(vocab)
    indices = {label: i for i, label in enumerate(classes)}
    length = config["max_length"]

    def tensors(data):
        X, y = [], []
        for tokens, label in data:
            ids = [vocab.get(t, unk_id) for t in tokens[:length]] or [unk_id]
            X.append(ids + [pad_id] * (length-len(ids)))
            y.append(indices[label])
        return torch.tensor(X, dtype=torch.long), torch.tensor(y, dtype=torch.long)

    X_train, y_train = tensors(train)
    X_val, y_val = tensors(val)
    loader = DataLoader(TensorDataset(X_train, y_train), batch_size=32, shuffle=True,
                        generator=torch.Generator().manual_seed(args.seed))
    model = Encoder(config, len(vocab), len(classes))
    # The exporter architecture has a zero-initialized buffer; training must
    # populate the original sinusoidal positional encoding.
    position = torch.arange(length, dtype=torch.float32).unsqueeze(1)
    divisor = torch.exp(torch.arange(0, config["embedding_dim"], 2).float() *
                        (-math.log(10000.0)/config["embedding_dim"]))
    with torch.no_grad():
        model.position.pe[:, 0::2] = torch.sin(position * divisor)
        model.position.pe[:, 1::2] = torch.cos(position * divisor)

    loss_fn = nn.CrossEntropyLoss(label_smoothing=.1)
    val_loss_fn = nn.CrossEntropyLoss()
    optimizer = torch.optim.AdamW(model.parameters(), lr=.001, weight_decay=.01)
    best_loss, best, stale = float("inf"), None, 0

    print(f"Train: {len(train)}, natural validation: {len(val)}, vocab: {len(vocab)}")
    for epoch in range(args.epochs):
        model.train()
        for X, y in loader:
            eligible = (X != pad_id) & (X != unk_id)
            mask = eligible & (torch.rand(X.shape) < .1)
            mask[(eligible & ~mask).sum(dim=1) == 0] = False
            X = X.masked_fill(mask, unk_id)
            optimizer.zero_grad()
            logits = model(X)
            loss = loss_fn(logits, y)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
        model.eval()
        with torch.no_grad():
            logits = model(X_val)
            val_loss = val_loss_fn(logits, y_val).item()
            val_acc = (logits.argmax(-1) == y_val).float().mean().item()
        print(f"Epoch {epoch+1:3}: natural val NLL {val_loss:.4f} | acc {val_acc:.1%}")
        if math.isfinite(val_loss) and val_loss < best_loss:
            best_loss, stale = val_loss, 0
            best = copy.deepcopy(model.state_dict())
        else:
            stale += 1
            if stale >= args.patience:
                break
    if best is None:
        raise RuntimeError("No valid candidate checkpoint")
    candidate = ROOT / "models" / "encoder_v2.pt"
    torch.save({"version": "encoder_v2", "model_state_dict": best,
                "vocab": vocab, "classes": classes, "config": config}, candidate)
    export("encoder_v2")
    print("Candidate exported. encoder_v1 and runtime.py remain untouched.")
    print("Evaluate it on the separate language benchmark before considering deployment.")


if __name__ == "__main__":
    main()
