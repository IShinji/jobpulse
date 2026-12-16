"""e5 双塔（共享权重）+ InfoNCE in-batch negatives 对比学习微调。"""

from __future__ import annotations

import random
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import torch
import torch.nn.functional as nnf

from jobpulse_ml.seeded import SeededRandom

if TYPE_CHECKING:
    from collections.abc import Sequence

_MIN_BATCH = 2  # 对比学习至少要有 2 条样本才有 in-batch 负例


def set_seed(seed: int) -> None:
    random.seed(seed)
    torch.manual_seed(seed)


class TwoTower(torch.nn.Module):
    """查询塔与 JD 塔共享一个编码器，靠 e5 的 'query: ' / 'passage: ' 前缀区分；mean pooling。"""

    def __init__(self, encoder, tokenizer, max_length: int = 256):
        super().__init__()
        self.encoder = encoder
        self.tokenizer = tokenizer
        self.max_length = max_length

    @staticmethod
    def prefix(texts: Sequence[str], kind: str) -> list[str]:
        return [f"{kind}: {t}" for t in texts]

    def forward(self, texts: Sequence[str], kind: str) -> torch.Tensor:
        dev = next(self.encoder.parameters()).device
        b = self.tokenizer(
            self.prefix(texts, kind),
            padding=True,
            truncation=True,
            max_length=self.max_length,
            return_tensors="pt",
        )
        b = {k: v.to(dev) for k, v in b.items() if k in ("input_ids", "attention_mask")}
        h = self.encoder(**b).last_hidden_state
        m = b["attention_mask"].unsqueeze(-1).to(h.dtype)
        return nnf.normalize((h * m).sum(1) / m.sum(1).clamp(min=1e-9), dim=-1)

    def save(self, out) -> Path:
        """存成 HF 目录（编码器 + 分词器），agent-py 用 JOBPULSE_EMBED_MODEL=<目录> 加载。"""
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        self.encoder.save_pretrained(out)
        self.tokenizer.save_pretrained(out)
        return out

    @torch.no_grad()
    def encode(self, texts: Sequence[str], kind: str, batch_size: int = 64) -> torch.Tensor:
        was = self.training
        self.eval()
        out = [
            self(texts[i : i + batch_size], kind).cpu() for i in range(0, len(texts), batch_size)
        ]
        self.train(was)
        return torch.cat(out) if out else torch.empty(0)


def info_nce(
    q: torch.Tensor, p: torch.Tensor, temperature: float, groups: torch.Tensor | None = None
) -> torch.Tensor:
    """对称 InfoNCE：batch 内其他 JD 作负例；同组（同模板）的非对角项视为假负例并屏蔽。"""
    logits = q @ p.T / temperature
    if groups is not None:
        same = groups.unsqueeze(0) == groups.unsqueeze(1)
        eye = torch.eye(len(groups), dtype=torch.bool, device=q.device)
        logits = logits.masked_fill(same & ~eye, float("-inf"))
    target = torch.arange(len(q), device=q.device)
    return (nnf.cross_entropy(logits, target) + nnf.cross_entropy(logits.T, target)) / 2


@dataclass(frozen=True)
class TrainConfig:
    """对比学习微调的超参。"""

    epochs: int = 1
    batch_size: int = 32
    lr: float = 2e-5
    temperature: float = 0.05
    seed: int = 0
    device: str = "cpu"


def train_contrastive(
    model: TwoTower,
    pairs: Sequence[tuple[str, str, int]],
    config: TrainConfig | None = None,
    log=None,
) -> list[float]:
    """pairs = (查询文本, JD 文本, 组 id)。返回每个 epoch 的平均 loss。"""
    cfg = config or TrainConfig()
    epochs, batch_size, lr = cfg.epochs, cfg.batch_size, cfg.lr
    temperature, seed, device = cfg.temperature, cfg.seed, cfg.device
    set_seed(seed)
    model.to(device).train()
    opt = torch.optim.AdamW(model.parameters(), lr=lr)
    rng = SeededRandom(seed)
    hist = []
    step = 0
    for ep in range(epochs):
        order = list(range(len(pairs)))
        rng.shuffle(order)
        losses = []
        for i in range(0, len(order), batch_size):
            idx = order[i : i + batch_size]
            if len(idx) < _MIN_BATCH:
                continue
            qs = [pairs[j][0] for j in idx]
            ps = [pairs[j][1] for j in idx]
            g = torch.tensor([pairs[j][2] for j in idx], device=device)
            loss = info_nce(model(qs, "query"), model(ps, "passage"), temperature, g)
            opt.zero_grad()
            loss.backward()
            opt.step()
            losses.append(loss.item())
            step += 1
            if log:
                log(step, loss.item())
        hist.append(float(np.mean(losses)))
        if log:
            log(-1 - ep, hist[-1])
    model.eval()
    return hist
