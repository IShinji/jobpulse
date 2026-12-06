# services/ml-py

M4：e5 双塔对比学习微调、弱监督点击排序（LR / GBDT / PyTorch MLP）、离线评估，MLflow 本地记录。
Python 3.12 + uv + PyTorch（macOS arm64 用 MPS，Linux CI 用 CPU 版 torch）。

- `src/jobpulse_ml/data.py`：只读打开 tt-job-watch 备份、拼 JD 正文、点击统计、按标题模板分组切分
- `src/jobpulse_ml/twotower.py`：双塔 + InfoNCE（in-batch negatives，同组假负例屏蔽）
- `src/jobpulse_ml/ctr.py`：分组交叉验证的 AUC / logloss 对照
- `scripts/run_ranking.py`：端到端实验，结果见 `../../eval/RANKING.md`
- `src/jobpulse_ml/stats.py` + `scripts/run_seeds.py`：多种子汇总（t 区间、配对检验、方向组 bootstrap AUC），见 RANKING.md 第 3 节

```sh
uv sync && uv run ruff check . && uv run pytest -q    # 单测只用合成数据，不下载模型
```
mlruns/、数据、权重不进仓库（见 .gitignore）。
