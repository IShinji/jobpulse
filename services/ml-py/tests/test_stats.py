import math

import pytest

from jobpulse_ml.stats import paired_diff, seed_list, summarize


def test_seed_list():
    assert seed_list("0-4") == [0, 1, 2, 3, 4]
    assert seed_list("0,3,7") == [0, 3, 7]
    with pytest.raises(ValueError):
        seed_list("")


def test_summarize_t_interval():
    s = summarize([1.0, 2.0, 3.0, 4.0, 5.0])
    assert s["n"] == 5 and s["mean"] == 3.0
    assert math.isclose(s["std"], math.sqrt(2.5))
    # t(0.975, df=4) = 2.776445
    half = 2.776445 * math.sqrt(2.5) / math.sqrt(5)
    assert math.isclose(s["ci95"][0], 3 - half, rel_tol=1e-5)
    assert math.isclose(s["ci95"][1], 3 + half, rel_tol=1e-5)


def test_summarize_needs_two():
    with pytest.raises(ValueError):
        summarize([1.0])


def test_paired_diff_significant_and_not():
    up = paired_diff([0.5, 0.6, 0.55, 0.52, 0.58], [0.7, 0.81, 0.74, 0.73, 0.77])
    assert up["mean"] > 0 and up["ci95"][0] > 0 and up["significant"]
    assert up["p_value"] < 0.05
    noisy = paired_diff([0.5, 0.6, 0.4, 0.55, 0.45], [0.52, 0.55, 0.43, 0.6, 0.41])
    assert not noisy["significant"] and noisy["ci95"][0] < 0 < noisy["ci95"][1]


def test_paired_diff_length_mismatch():
    with pytest.raises(ValueError):
        paired_diff([1.0, 2.0], [1.0])


def test_group_bootstrap_auc():
    import numpy as np

    from jobpulse_ml.stats import group_bootstrap_auc

    rng = np.random.default_rng(0)
    g = np.repeat(np.arange(15), 40)
    y = rng.integers(0, 2, len(g))
    good = y + rng.normal(0, 0.5, len(g))
    r = group_bootstrap_auc(y, good, g, n_boot=300, seed=1)
    assert r["ci95"][0] > 0.5 and r["ci95"][0] <= r["auc"] <= r["ci95"][1]
    rand = rng.normal(size=len(g))
    r2 = group_bootstrap_auc(y, rand, g, n_boot=300, seed=1)
    assert r2["ci95"][0] < 0.5 < r2["ci95"][1]
    # 同种子可复现
    assert group_bootstrap_auc(y, rand, g, n_boot=50, seed=3) == group_bootstrap_auc(
        y, rand, g, n_boot=50, seed=3
    )


def test_evaluate_grouped_returns_oof():
    import numpy as np

    from jobpulse_ml.ctr import evaluate_grouped

    rng = np.random.default_rng(0)
    x = rng.normal(size=(200, 3))
    y = (x[:, 0] > 0).astype(int)
    g = np.repeat(np.arange(10), 20)
    oof: dict = {}
    evaluate_grouped(x, y, g, n_splits=5, mlp_epochs=5, oof_out=oof)
    assert set(oof) == {"prior", "lr", "gbdt", "mlp"} and len(oof["lr"]) == 200
