"""Issue #15：e5 编码器导出 ONNX、动态 int8 量化、ONNX Runtime 推理（mean pooling 同 TwoTower）。"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import torch

if TYPE_CHECKING:
    from collections.abc import Sequence


class _Wrap(torch.nn.Module):
    def __init__(self, encoder):
        super().__init__()
        self.encoder = encoder

    def forward(self, input_ids, attention_mask):
        return self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state


def export_encoder(encoder, out: Path | str, opset: int = 17) -> Path:
    """导出 last_hidden_state；batch 与序列长度为动态维（旧版 TorchScript 导出器）。"""
    out = Path(out)
    encoder.eval()
    ids = torch.ones(2, 8, dtype=torch.long)
    mask = torch.ones(2, 8, dtype=torch.long)
    mask[1, 5:] = 0  # 带 padding 的样例，避免把「无 padding」分支固化进图
    dyn = {0: "batch", 1: "seq"}
    with torch.no_grad():
        torch.onnx.export(
            _Wrap(encoder),
            (ids, mask),
            str(out),
            input_names=["input_ids", "attention_mask"],
            output_names=["last_hidden_state"],
            dynamic_axes={"input_ids": dyn, "attention_mask": dyn, "last_hidden_state": dyn},
            opset_version=opset,
            dynamo=False,
        )
    return out


def quantize_int8(src: Path | str, dst: Path | str) -> Path:
    """ONNX Runtime 动态量化：权重 int8，激活运行时量化。"""
    quant = importlib.import_module("onnxruntime.quantization")

    quant.quantize_dynamic(str(src), str(dst), weight_type=quant.QuantType.QInt8)
    return Path(dst)


class OrtEncoder:
    def __init__(self, model: Path | str, tokenizer, max_length: int = 256, threads: int = 0):
        ort = importlib.import_module("onnxruntime")

        so = ort.SessionOptions()
        if threads:
            so.intra_op_num_threads = threads
        self.sess = ort.InferenceSession(str(model), so, providers=["CPUExecutionProvider"])
        self.tokenizer = tokenizer
        self.max_length = max_length

    def _batch(self, texts: Sequence[str], kind: str) -> np.ndarray:
        b = self.tokenizer(
            [f"{kind}: {t}" for t in texts],
            padding=True,
            truncation=True,
            max_length=self.max_length,
            return_tensors="np",
        )
        ids = np.asarray(b["input_ids"], dtype=np.int64)
        mask = np.asarray(b["attention_mask"], dtype=np.int64)
        h = self.sess.run(None, {"input_ids": ids, "attention_mask": mask})[0]
        m = mask[..., None].astype(h.dtype)
        v = (h * m).sum(1) / np.clip(m.sum(1), 1e-9, None)
        return v / np.clip(np.linalg.norm(v, axis=1, keepdims=True), 1e-12, None)

    def encode(self, texts: Sequence[str], kind: str, batch_size: int = 64) -> np.ndarray:
        out = [
            self._batch(texts[i : i + batch_size], kind) for i in range(0, len(texts), batch_size)
        ]
        return np.concatenate(out) if out else np.empty((0, 0), dtype=np.float32)


def cosine_agreement(a: np.ndarray, b: np.ndarray) -> dict:
    """逐行余弦（输入不要求已归一化）。"""
    a = a / np.linalg.norm(a, axis=1, keepdims=True)
    b = b / np.linalg.norm(b, axis=1, keepdims=True)
    c = (a * b).sum(1)
    return {"mean": float(c.mean()), "min": float(c.min()), "p5": float(np.percentile(c, 5))}


def latency_stats(ms: Sequence[float]) -> dict:
    x = np.asarray(ms, dtype=float)
    return {
        "n": len(x),
        "p50": float(np.percentile(x, 50)),
        "p95": float(np.percentile(x, 95)),
        "mean": float(x.mean()),
    }
