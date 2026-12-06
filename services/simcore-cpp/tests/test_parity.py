"""C++ 内核与纯 Python / numpy 参考实现的一致性测试。"""

import re

import numpy as np
import pytest
import simcore

M64 = (1 << 64) - 1


def py_fnv(s: str) -> int:
    h = 0xCBF29CE484222325
    for c in s.encode():
        h = ((h ^ c) * 0x100000001B3) & M64
    return h


def py_shingles(text: str, n: int = 3) -> list[int]:
    words = [w.lower() for w in re.findall(rb"[A-Za-z0-9\x80-\xff]+", text.encode())]
    if not words:
        return []
    count = max(len(words) - n + 1, 1)
    return [py_fnv(b" ".join(words[i : i + n]).decode()) for i in range(count)]


def py_simhash(feats: list[int]) -> int:
    if not feats:
        return 0
    bits = np.array([[(f >> b) & 1 for b in range(64)] for f in feats])
    acc = (2 * bits - 1).sum(axis=0)
    return sum(1 << b for b in range(64) if acc[b] > 0)


TEXTS = [
    "Senior Software Engineer, Storage — build distributed systems in C++/Go!",
    "数据工程师 Data Engineer (Spark, Flink) 北京 / San Jose",
    "",
    "one two",
]


@pytest.mark.parametrize("text", TEXTS)
def test_shingles_and_simhash_match_python(text):
    assert simcore.shingle_hashes(text) == py_shingles(text)
    assert simcore.simhash_text(text) == py_simhash(py_shingles(text))


def test_batch_matches_single():
    assert simcore.simhash_texts(TEXTS) == [simcore.simhash_text(t) for t in TEXTS]
    sigs = simcore.minhash_texts(TEXTS[:2], num_perm=64)
    assert sigs[0] == simcore.minhash(simcore.shingle_hashes(TEXTS[0]), 64)


def test_simhash_pairs_match_bruteforce():
    rng = np.random.default_rng(0)
    base = rng.integers(0, 2**63, size=200, dtype=np.uint64).tolist()
    sigs = base + [b ^ (1 << 5) ^ (1 << 40) for b in base[:50]]
    want = sorted(
        (i, j)
        for i in range(len(sigs))
        for j in range(i + 1, len(sigs))
        if (sigs[i] ^ sigs[j]).bit_count() <= 3
    )
    assert sorted(simcore.simhash_pairs(sigs, 3)) == want


@pytest.mark.parametrize("backend", ["auto", "scalar", "neon"])
@pytest.mark.parametrize("d", [7, 384, 768])
def test_dot_and_topk_match_numpy(backend, d):
    rng = np.random.default_rng(d)
    data = rng.standard_normal((2000, d), dtype=np.float32)
    q = rng.standard_normal(d, dtype=np.float32)
    np.testing.assert_allclose(simcore.dot_all(data, q, backend), data @ q, rtol=1e-4, atol=1e-3)
    idx, _sc = simcore.topk(data, q, 10, backend=backend)
    ref = np.argsort(-(data.astype(np.float64) @ q))[:10]
    np.testing.assert_array_equal(idx, ref)
    cos = (data @ q) / (np.linalg.norm(data, axis=1) * np.linalg.norm(q))
    idx_c, sc_c = simcore.topk(data, q, 5, cosine=True, backend=backend)
    np.testing.assert_array_equal(idx_c, np.argsort(-cos)[:5])
    np.testing.assert_allclose(sc_c, np.sort(cos)[::-1][:5], rtol=1e-4)


def test_bad_input():
    with pytest.raises(ValueError):
        simcore.topk(np.zeros((3, 4), np.float32), np.zeros(5, np.float32), 1)
    with pytest.raises(ValueError):
        simcore.dot_all(np.zeros((3, 4), np.float32), np.zeros(4, np.float32), "avx")
