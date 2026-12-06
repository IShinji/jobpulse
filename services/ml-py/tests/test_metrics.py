import math

from jobpulse_ml.metrics import mrr, ndcg_at_k, recall_at_k


def test_recall_capped_by_k():
    ranked = ["a", "x", "b", "y"]
    assert recall_at_k(ranked, {"a", "b"}, 2) == 0.5
    assert recall_at_k(ranked, {"a", "b"}, 4) == 1.0
    # 相关集比 k 大时按 k 封顶
    assert recall_at_k(["a", "b"], {"a", "b", "c", "d"}, 2) == 1.0
    assert recall_at_k([], {"a"}, 5) == 0.0


def test_ndcg_binary():
    assert ndcg_at_k(["a", "b"], {"a", "b"}, 10) == 1.0
    got = ndcg_at_k(["x", "a"], {"a"}, 10)
    assert math.isclose(got, 1 / math.log2(3))
    assert ndcg_at_k(["x"], {"a"}, 10) == 0.0


def test_mrr():
    assert mrr(["x", "y", "a"], {"a"}) == 1 / 3
    assert mrr(["x"], {"a"}) == 0.0
