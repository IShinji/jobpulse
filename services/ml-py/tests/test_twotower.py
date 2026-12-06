from pathlib import Path

import torch
from transformers import BertConfig, BertModel

from jobpulse_ml.twotower import TwoTower, info_nce, train_contrastive


def _tiny():
    torch.manual_seed(0)
    cfg = BertConfig(
        vocab_size=50,
        hidden_size=16,
        num_hidden_layers=1,
        num_attention_heads=2,
        intermediate_size=32,
    )
    return BertModel(cfg)


class Tok:
    """字符级假分词器：返回 input_ids / attention_mask。"""

    def __call__(self, texts, padding=True, truncation=True, max_length=16, return_tensors="pt"):
        ids = [[1 + (ord(c) % 48) for c in t[:max_length]] or [1] for t in texts]
        n = max(len(x) for x in ids)
        mask = [[1] * len(x) + [0] * (n - len(x)) for x in ids]
        ids = [x + [0] * (n - len(x)) for x in ids]
        return {"input_ids": torch.tensor(ids), "attention_mask": torch.tensor(mask)}


def test_info_nce_prefers_aligned():
    q = torch.eye(4)
    assert info_nce(q, q, temperature=0.05) < info_nce(q, q.flip(0), temperature=0.05)


def test_info_nce_masks_same_group_false_negatives():
    q = torch.tensor([[1.0, 0.0], [1.0, 0.0]])
    p = torch.tensor([[1.0, 0.0], [1.0, 0.0]])
    masked = info_nce(q, p, 0.05, groups=torch.tensor([7, 7]))
    unmasked = info_nce(q, p, 0.05)
    assert masked < unmasked
    assert masked < 1e-3


def test_encode_normalized_and_prefixed():
    tt = TwoTower(_tiny(), Tok(), max_length=16)
    v = tt.encode(["hello", "world"], kind="query")
    assert v.shape == (2, 16)
    assert torch.allclose(v.norm(dim=1), torch.ones(2), atol=1e-5)
    assert tt.prefix(["x"], "passage") == ["passage: x"]


def test_training_reduces_loss():
    tt = TwoTower(_tiny(), Tok(), max_length=16)
    pairs = [(f"q{i}{chr(65 + i)}", f"doc {chr(65 + i)} {i}", i) for i in range(8)]
    hist = train_contrastive(tt, pairs, epochs=15, batch_size=8, lr=1e-2, seed=0, device="cpu")
    assert hist[-1] < hist[0]


def test_save_roundtrip_for_agent(tmp_path):
    """save() 产出 HF 目录（config.json + 权重 + 分词器），重新加载后向量不变，供 agent-py 加载。"""

    class SavableTok(Tok):
        def save_pretrained(self, d):
            (Path(d) / "tokenizer_config.json").write_text("{}")

    tt = TwoTower(_tiny(), SavableTok(), max_length=16)
    out = tt.save(tmp_path / "ft")
    assert (out / "config.json").is_file() and (out / "tokenizer_config.json").is_file()
    tt2 = TwoTower(BertModel.from_pretrained(out), SavableTok(), max_length=16)
    a = tt.encode(["golang backend"], "query")
    b = tt2.encode(["golang backend"], "query")
    assert torch.allclose(a, b, atol=1e-6)
