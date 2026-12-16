"""CTR/点击排序：LR、GBDT（sklearn）与 PyTorch MLP 的分组交叉验证对照（AUC / logloss）。"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import torch
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import log_loss, roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

_PROBA_2D = 2  # predict_proba 返回 (样本, 类别) 二维数组


def char_ngrams(text: str, n: int = 2) -> set[str]:
    t = " ".join(text.lower().split())
    if len(t) < n:
        return {t} if t else set()
    return {t[i : i + n] for i in range(len(t) - n + 1)}


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


class MLPRanker:
    """两层 MLP + BCE；输入先标准化。固定种子可复现。"""

    def __init__(self, hidden: int = 32, epochs: int = 100, lr: float = 1e-2, seed: int = 0):
        self.hidden, self.epochs, self.lr, self.seed = hidden, epochs, lr, seed

    def fit(self, x: np.ndarray, y: np.ndarray) -> MLPRanker:
        torch.manual_seed(self.seed)
        self.mu, self.sd = x.mean(0), x.std(0) + 1e-6
        xt = torch.tensor((x - self.mu) / self.sd, dtype=torch.float32)
        yt = torch.tensor(y, dtype=torch.float32)
        self.net = torch.nn.Sequential(
            torch.nn.Linear(x.shape[1], self.hidden),
            torch.nn.ReLU(),
            torch.nn.Dropout(0.1),
            torch.nn.Linear(self.hidden, 1),
        )
        opt = torch.optim.AdamW(self.net.parameters(), lr=self.lr, weight_decay=1e-3)
        self.net.train()
        for _ in range(self.epochs):  # 数据量小，全批次
            loss = torch.nn.functional.binary_cross_entropy_with_logits(
                self.net(xt).squeeze(-1), yt
            )
            opt.zero_grad()
            loss.backward()
            opt.step()
        self.net.eval()
        return self

    def predict_proba(self, x: np.ndarray) -> np.ndarray:
        with torch.no_grad():
            xt = torch.tensor((x - self.mu) / self.sd, dtype=torch.float32)
            return torch.sigmoid(self.net(xt).squeeze(-1)).numpy()


def _models(seed: int, mlp_epochs: int):
    return {
        "lr": lambda: make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
        "gbdt": lambda: HistGradientBoostingClassifier(
            max_iter=200, learning_rate=0.05, max_depth=3, random_state=seed
        ),
        "mlp": lambda: MLPRanker(epochs=mlp_epochs, seed=seed),
    }


@dataclass(frozen=True)
class CVOptions:
    """分组交叉验证的参数。"""

    n_splits: int = 5
    seed: int = 0
    mlp_epochs: int = 200


def evaluate_grouped(
    x: np.ndarray,
    y: np.ndarray,
    groups: np.ndarray,
    cv: CVOptions | None = None,
    oof_out: dict | None = None,
) -> dict:
    """GroupKFold 出折预测汇总后算 AUC / logloss；prior = 训练折正例率（常数基线）。"""
    cv = cv or CVOptions()
    n_splits, seed, mlp_epochs = cv.n_splits, cv.seed, cv.mlp_epochs
    oof = {k: np.zeros(len(y)) for k in ("prior", "lr", "gbdt", "mlp")}
    for tr, te in GroupKFold(n_splits=n_splits).split(x, y, groups):
        oof["prior"][te] = y[tr].mean()
        for name, make in _models(seed, mlp_epochs).items():
            m = make().fit(x[tr], y[tr])
            p = m.predict_proba(x[te])
            oof[name][te] = p[:, 1] if p.ndim == _PROBA_2D else p
    if oof_out is not None:
        oof_out.update(oof)
    eps = 1e-6
    return {
        k: {
            "auc": float(roc_auc_score(y, v)) if v.std() > 0 else 0.5,
            "logloss": float(log_loss(y, np.clip(v, eps, 1 - eps), labels=[0, 1])),
        }
        for k, v in oof.items()
    }
