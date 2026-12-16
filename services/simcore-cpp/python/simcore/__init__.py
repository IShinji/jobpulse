"""simcore：C++ 近重复检测与 SIMD top-k 检索内核的 Python 包装。"""

from ._simcore import (
    dot_all,
    fnv1a64,
    hamming,
    lsh_pairs,
    minhash,
    minhash_jaccard,
    minhash_texts,
    neon_available,
    shingle_hashes,
    simhash,
    simhash_pairs,
    simhash_text,
    simhash_texts,
    topk,
)

__all__ = [
    "dot_all",
    "fnv1a64",
    "hamming",
    "lsh_pairs",
    "minhash",
    "minhash_jaccard",
    "minhash_texts",
    "neon_available",
    "shingle_hashes",
    "simhash",
    "simhash_pairs",
    "simhash_text",
    "simhash_texts",
    "topk",
]
