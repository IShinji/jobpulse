import numpy as np
import pytest

pytest.importorskip("onnxruntime")

from test_twotower import Tok, _tiny  # noqa: E402

from jobpulse_ml.onnx_infer import (  # noqa: E402
    OrtEncoder,
    cosine_agreement,
    export_encoder,
    latency_stats,
    quantize_int8,
)
from jobpulse_ml.twotower import TwoTower  # noqa: E402

TEXTS = ["backend engineer go", "前端 react", "a", "data platform spark flink"]


def test_ort_fp32_matches_torch(tmp_path):
    enc = _tiny()
    tt = TwoTower(enc, Tok(), max_length=16)
    p = export_encoder(enc, tmp_path / "m.onnx")
    ort = OrtEncoder(p, Tok(), max_length=16)
    a = tt.encode(TEXTS, "query").numpy()
    b = ort.encode(TEXTS, "query", batch_size=3)
    assert b.shape == a.shape
    np.testing.assert_allclose(np.linalg.norm(b, axis=1), 1.0, atol=1e-5)
    assert cosine_agreement(a, b)["min"] > 0.9999


def test_int8_is_smaller_and_close(tmp_path):
    enc = _tiny()
    p = export_encoder(enc, tmp_path / "m.onnx")
    q = quantize_int8(p, tmp_path / "m.int8.onnx")
    assert q.exists() and q.stat().st_size < p.stat().st_size
    a = OrtEncoder(p, Tok(), 16).encode(TEXTS, "passage")
    b = OrtEncoder(q, Tok(), 16).encode(TEXTS, "passage")
    assert cosine_agreement(a, b)["mean"] > 0.9


def test_cosine_agreement_and_latency_stats():
    a = np.eye(3, dtype=np.float32)
    r = cosine_agreement(a, -a)
    assert r["mean"] == pytest.approx(-1.0) and r["min"] == pytest.approx(-1.0)
    s = latency_stats([1.0, 2.0, 3.0, 4.0, 100.0])
    assert s["p50"] == 3.0 and s["p95"] > 4.0 and s["n"] == 5
