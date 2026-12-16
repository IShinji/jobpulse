import numpy as np

from jobpulse_ml.ctr import CVOptions, MLPRanker, char_ngrams, evaluate_grouped, jaccard


def test_char_ngrams_and_jaccard():
    assert jaccard(char_ngrams("backend"), char_ngrams("backend")) == 1.0
    assert jaccard(char_ngrams("后端开发"), char_ngrams("后端工程师")) > 0
    assert jaccard(set(), set()) == 0.0


def test_models_learn_separable_signal():
    rng = np.random.default_rng(0)
    n = 600
    x = rng.normal(size=(n, 4))
    y = (x[:, 0] + 0.5 * x[:, 1] > 0).astype(int)
    groups = np.arange(n) % 6
    res = evaluate_grouped(x, y, groups, CVOptions(n_splits=3, seed=0, mlp_epochs=60))
    for name in ("lr", "gbdt", "mlp"):
        assert res[name]["auc"] > 0.85, (name, res[name])
        assert res[name]["logloss"] < 0.6
    assert "prior" in res and abs(res["prior"]["auc"] - 0.5) < 0.1


def test_mlp_deterministic():
    rng = np.random.default_rng(1)
    x = rng.normal(size=(100, 3))
    y = (x[:, 0] > 0).astype(int)
    a = MLPRanker(seed=3, epochs=5).fit(x, y).predict_proba(x)
    b = MLPRanker(seed=3, epochs=5).fit(x, y).predict_proba(x)
    assert np.allclose(a, b)
