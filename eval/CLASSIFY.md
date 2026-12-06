# 岗位方向分类与技能标签抽取：评估报告（Issue #12）

代码：`services/ml-py/src/jobpulse_ml/classify.py`（分类）、`skills.py`（技能抽取）；
脚本：`services/ml-py/scripts/sample_classify.py`（抽样）、`eval_classify.py`（评估）。

## 类目

| 类目 | 含义 |
|---|---|
| backend | 后端/服务端/分布式/基础架构开发 |
| frontend | 前端/Web/全栈 |
| client | iOS/Android/移动端/桌面客户端 |
| sre | SRE/运维/DevOps/数据中心与网络交付 |
| data | 数据工程/数仓/数据科学/数据分析 |
| ml | 机器学习/算法/推荐/大模型工程 |
| security | 安全/隐私 |
| qa | 测试/质量保障 |
| research | 研究员/科学家/Research Intern |
| other | 非工程岗（产品、运营、销售、设计、HR、硬件等）或无法判断 |

## 方法

- **分类（规则基线）**：先去掉标题里的团队后缀（`' - 团队'` 或中文标题末尾的 `-团队`），对“岗位部分”按优先级匹配关键词规则；
  第一条是非工程岗闸门（产品经理/运营/销售/Manager 等 → other）。岗位部分没命中时再看完整标题，最后用正文关键词计分兜底（≥2 次命中才判）。
- **技能抽取（词典+规则）**：约 38 个规范技能及别名，按词边界匹配；`Go` 单独处理（只认大小写为 `Go` 的写法，排除 go-to-market）。
- **对照：TF-IDF+LR（弱监督）**：标题字符 2–4 gram，用规则标签在评估集以外的 38,354 条岗位上训练，再在人工标注集上评估。e5 向量 + LR 没有做。

## 数据与标注（如实说明）

- 来源：tt-job-watch 备份 `jobs-2026-12-05`（只读解压到仓库外，用完删除），在线岗位 38,533 条：ByteDance 15,918 / 字节国内 16,557 / TikTok 3,946 / Microsoft 2,112。
- **评估集 A**：按来源分层随机抽 179 条（种子 12）。**标签由本 agent（Claude）逐条人工判定，依据标题 + 站点 category 字段**，没有读完全部 JD 正文；不是规则输出，也不是用户本人标注。
  分布：other 99、ml 21、backend 21、data 10、sre 7、frontend 6、client 5、research 5、security 3、qa 2。
- **污染说明**：标注 A 时屏幕上同时显示了 v1 规则的输出，且 v2 规则是看着 A 上 v1 的错例改的，所以 **v2 在 A 上的数字偏乐观**，不能当泛化指标。
- **评估集 B（留出）**：v2 规则冻结后，排除 A 再抽 60 条（种子 99）。标注时只看标题和 category，没有显示规则输出。B 是本报告里较可信的数字，但样本小（security 0 条，client/research 各 1–2 条），单类指标波动大。
- 少数边界样本归类有主观性：如 Fullstack 记为 frontend、Research Engineer 记为 research、AI Infra 记为 ml、Engineering Manager 记为 other。

## 结果

| 模型 | 评估集 | n | 准确率 | 宏 F1 | 宏 F1（去掉 other） |
|---|---|---|---|---|---|
| 规则 v1（只看标题关键词） | A | 179 | 0.665 | 0.571 | 0.603 |
| 规则 v2 | A（**有污染**） | 179 | 0.916 | 0.852 | 0.820 |
| TF-IDF+LR（规则 v2 弱监督） | A（有污染） | 179 | 0.916 | 0.852 | 0.820 |
| **规则 v2** | **B（留出）** | 60 | **0.867** | **0.735** | **0.770** |

v1 的主要错误：标题里带 “AI/安全/数据” 的产品经理、运营、销售被判成 ml/security/data；团队后缀（“-内容安全平台”“-隐私合规平台”）盖过岗位本身。

规则 v2 在 B 上的混淆矩阵（行 = 人工标签，列 = 预测）：

| gold \ pred | backend | frontend | client | sre | data | ml | security | qa | research | other |
|---|---|---|---|---|---|---|---|---|---|---|
| backend | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| frontend | 0 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| client | 0 | 0 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| sre | 0 | 0 | 0 | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| data | 0 | 0 | 0 | 0 | 4 | 0 | 0 | 0 | 0 | 0 |
| ml | 0 | 0 | 0 | 0 | 0 | 14 | 0 | 0 | 0 | 1 |
| security | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| qa | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 0 | 0 |
| research | 0 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | 1 |
| other | 1 | 0 | 0 | 1 | 1 | 0 | 2 | 0 | 0 | 24 |

B 上的 8 个错例：

- ml → other：多模态世界模型**评测**算法实习生（“评测”命中了非工程闸门）
- other → sre：区域安防专家（标题无线索，正文兜底误判）
- other → backend：用户研究分析师（内容生态&主**架构**方向）
- other → security：Senior Quantum Architect（正文兜底）；大模型**安全**训练实习生（实为运营类标注岗）
- research → other：Research Engineer Graduate (Codec)；research → ml：…大模型及 Agentic 技术**研究**（“研究”没有进 research 规则）
- other → data：成本经理（**数据**中心/商办）

A 上 v2 的典型剩余错误：Security Researcher 被判 research（优先级问题）；带“推荐/AIGC”的后端岗被判 ml；
“Quality Assurance Analyst”（内容审核）被判 qa；“研发实习生”这种无方向标题。

## 负结果

- **TF-IDF+LR 没有带来任何提升**：在 A 上与规则 v2 的预测几乎完全一致（宏 F1 0.8518 vs 0.8519），错例清单相同。
  原因很直接：训练标签就是规则输出，模型学到的就是规则本身。要超过规则，需要独立于规则的人工标签做训练集，本次没有。
- e5 向量 + LR 没有做（同样卡在“没有独立训练标签”这一点上）。
- 正文兜底的准确率不高：B 的 8 个错误里 2 个来自正文兜底。

## 技能抽取

- 全量 38,533 条中 17,775 条（46%）一个技能都没抽到，主要是非工程岗。最常见：python 11,479、c++ 8,101、go 7,372、llm 6,381、java 6,204、sql 4,053。
  （go 的计数是修复误报之前的数字。）
- **只做了精确率抽查，没有做召回评估**：每个技能随机看 12 处命中的上下文。java、sql、llm 都是 12/12 正确；
  go 是 9/12，3 个误报为 “go to market”“go-to market”“TikTok GO”，已修复并加了单测。修复后没有重新抽查。
- 已知限制：词典是手写的，覆盖不全（没有 Hadoop、ClickHouse、CUDA 等）；“C/C++” 中的 C 不单独识别；不识别熟练程度或“优先”与“必须”的区别。

## 复现

```
gunzip -c ~/jobwatch-backups/jobs-2026-12-05.db.gz > <scratch>/jobs.db
uv run python scripts/sample_classify.py <scratch>/jobs.db <scratch>/sample.jsonl 180 12
# 人工标注写成 gold.json（key -> 类目），放仓库外
uv run python scripts/eval_classify.py <scratch>/jobs.db <scratch>/gold.json <scratch>/out.json --lr
```

标注文件含岗位 key，评估输出含标题，都不进仓库。
