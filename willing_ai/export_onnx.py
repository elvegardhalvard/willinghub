"""Export trained Willing AI checkpoints on the development computer."""
from pathlib import Path
import json
import math
import inspect
import torch
from torch import nn
import numpy as np
import onnx
import onnxruntime as ort

ROOT = Path(__file__).resolve().parent / "models"

class PositionalEncoding(nn.Module):
    def __init__(self, length, dim):
        super().__init__()
        self.register_buffer("pe", torch.zeros(length, dim))

    def forward(self, x):
        return x + self.pe[:x.shape[1]]

class Encoder(nn.Module):
    def __init__(self, c, vocab_size, num_classes):
        super().__init__()
        d = c["embedding_dim"]
        self.pad = c["pad_id"]
        self.embedding = nn.Embedding(vocab_size, d, padding_idx=self.pad)
        self.position = PositionalEncoding(c["max_length"], d)
        layer = nn.TransformerEncoderLayer(d, c["num_heads"], c["ff_dim"],
                                           c["dropout"], batch_first=True)
        self.encoder = nn.TransformerEncoder(layer, c["num_layers"],
                                             enable_nested_tensor=False)
        self.classifier = nn.Linear(d, num_classes)

    def forward(self, x):
        padding = x == self.pad
        x = self.encoder(self.position(self.embedding(x)),
                         src_key_padding_mask=padding)
        mask = (~padding).unsqueeze(-1)
        return self.classifier(x.masked_fill(~mask, 0).sum(1) /
                               mask.sum(1).clamp(min=1))

class Decoder(nn.Module):
    def __init__(self, c, vocab_size):
        super().__init__()
        d = c["embedding_dim"]
        self.pad = c["pad_id"]
        self.embedding = nn.Embedding(vocab_size, d, padding_idx=self.pad)
        self.position = nn.Embedding(c["max_length"], d)
        layer = nn.TransformerEncoderLayer(d, c["num_heads"], c["ff_dim"],
                    c["dropout"], batch_first=True, norm_first=True, activation="gelu")
        self.transformer = nn.TransformerEncoder(layer, c["num_layers"],
                                                 enable_nested_tensor=False)
        self.norm = nn.LayerNorm(d)
        self.output = nn.Linear(d, vocab_size)

    def forward(self, x):
        n = x.shape[1]
        pos = torch.arange(n, device=x.device)
        mask = pos.unsqueeze(0) > pos.unsqueeze(1)
        h = self.embedding(x) + self.position(pos)
        h = self.transformer(h, mask=mask, src_key_padding_mask=x == self.pad)
        return self.output(self.norm(h))

def export(name, decoder=False):
    ckpt = torch.load(ROOT / (name + ".pt"), map_location="cpu", weights_only=True)
    c, vocab = ckpt["config"], ckpt["vocab"]
    model = Decoder(c, len(vocab)) if decoder else Encoder(c, len(vocab), len(ckpt["classes"]))
    model.load_state_dict(ckpt["model_state_dict"], strict=True)
    model.eval()
    # Fixed input length avoids dynamic attention reshape issues. Decoder
    # runtime right-pads and reads logits at the last real token.
    n = c["max_length"]
    rng = np.random.default_rng(42)
    def sample(length):
        x = np.full((1, n), c["pad_id"], dtype=np.int64)
        x[0, :length] = rng.integers(1, len(vocab), size=length)
        if decoder:
            x[0, 0] = c["bos_id"]
        return torch.from_numpy(x)
    path = ROOT / (name + ".onnx")
    # Keep gradients enabled during tracing to avoid fused inference-only attention.
    options = {"input_names": ["tokens"], "output_names": ["logits"],
               "opset_version": 17}
    # Keep the existing TorchScript export path on modern PyTorch, whose
    # default exporter may otherwise change. Older versions omit this option.
    if "dynamo" in inspect.signature(torch.onnx.export).parameters:
        options["dynamo"] = False
    with torch.enable_grad():
        torch.onnx.export(model, (sample(n // 2),), str(path), **options)
    onnx.checker.check_model(str(path))
    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    for length in sorted({1, 2, 5, n // 2, n - 1, n}):
        x = sample(length)
        with torch.no_grad():
            expected = model(x).numpy()
            if decoder:
                # Compare against original unpadded autoregressive inference.
                short = model(x[:, :length]).numpy()
                np.testing.assert_allclose(expected[:, :length], short, rtol=1e-3, atol=1e-4)
        actual = session.run(None, {"tokens": x.numpy()})[0]
        if decoder:
            expected, actual = expected[:, :length], actual[:, :length]
        np.testing.assert_allclose(actual, expected, rtol=1e-3, atol=1e-4)
        np.testing.assert_array_equal(actual.argmax(-1), expected.argmax(-1))
    metadata = {k: v for k, v in ckpt.items() if k != "model_state_dict"}
    metadata["input_length"] = n
    (ROOT / (name + ".json")).write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{name}: ONNX parity checks passed; {path.stat().st_size / 1024:.1f} KiB")

if __name__ == "__main__":
    torch.set_num_threads(1)
    if hasattr(torch.backends, "mha"):
        torch.backends.mha.set_fastpath_enabled(False)
    export("encoder_v1")
    export("decoder_v2", decoder=True)
