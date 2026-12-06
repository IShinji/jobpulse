"""岗位方向分类：标题关键词规则优先，标题含糊时用正文关键词计分兜底。

类目（CATEGORIES）：
  backend   后端/服务端/分布式/基础架构开发
  frontend  前端/Web/全栈偏前端
  client    客户端：iOS/Android/移动端/桌面/游戏客户端
  sre       SRE/运维/DevOps/云基础设施/网络运维
  data      数据工程/数仓/数据分析/BI
  ml        机器学习/算法工程/推荐/CV/NLP 工程
  security  安全/风控安全/隐私
  qa        测试/质量保障
  research  研究员/科学家（Research Scientist 等）
  other     非工程或无法判断（产品、销售、运营、泛 Software Engineer 无线索）
"""

from __future__ import annotations

import re
from collections import Counter

CATEGORIES = [
    "backend",
    "frontend",
    "client",
    "sre",
    "data",
    "ml",
    "security",
    "qa",
    "research",
    "other",
]

# 顺序即优先级：先匹配到的类目胜出。
_TITLE_RULES: list[tuple[str, str]] = [
    ("research", r"research scientist|researcher|研究员|科学家|\bscientist\b"),
    ("security", r"secur|安全|privacy|隐私|penetration|red team"),
    ("qa", r"\bqa\b|quality assurance|\btest(ing)?\b|\bsdet\b|测试|质量"),
    (
        "sre",
        r"site reliability|\bsre\b|devops|运维|infrastructure engineer|cloud engineer"
        r"|network engineer|production engineer",
    ),
    (
        "ml",
        r"machine learning|\bml\b|\bai\b|deep learning|算法|algorithm|recommend|推荐"
        r"|computer vision|\bnlp\b|\bllm\b|perception",
    ),
    (
        "data",
        r"data engineer|数据|data platform|data warehouse|analytics engineer|\bbi\b"
        r"|data analyst|data scientist|big data|\betl\b",
    ),
    ("client", r"\bios\b|android|mobile|移动|客户端|client|flutter|desktop|鸿蒙|harmony"),
    ("frontend", r"front[- ]?end|前端|\bweb\b|\bui\b|react"),
    (
        "backend",
        r"back[- ]?end|后端|服务端|server|distributed|分布式|\bapi\b|platform engineer"
        r"|infrastructure|基础架构",
    ),
]

_BODY_KW: dict[str, list[str]] = {
    "frontend": ["react", "vue", "typescript", "css", "html", "javascript", "web ui", "前端"],
    "backend": [
        "microservice",
        "distributed",
        "golang",
        "java",
        "rpc",
        "后端",
        "服务端",
        "database",
        "high concurrency",
    ],
    "client": ["ios", "android", "swift", "kotlin", "objective-c", "客户端"],
    "sre": ["kubernetes", "terraform", "on-call", "monitoring", "运维", "devops"],
    "data": ["spark", "flink", "hive", "data warehouse", "etl", "数仓", "sql"],
    "ml": ["pytorch", "tensorflow", "machine learning", "model training", "深度学习", "算法"],
    "security": ["vulnerability", "threat", "security", "安全"],
    "qa": ["test automation", "test case", "测试"],
}

_TITLE_RE = [(c, re.compile(p, re.I)) for c, p in _TITLE_RULES]


def _kw_count(text: str, kw: str) -> int:
    if re.search(r"[a-z]", kw):
        return len(re.findall(rf"(?<![a-z]){re.escape(kw)}(?![a-z])", text))
    return text.count(kw)


def classify(title: str, body: str = "", min_hits: int = 2) -> str:
    for cat, rx in _TITLE_RE:
        if rx.search(title):
            return cat
    low = body.lower()
    score = Counter({c: sum(_kw_count(low, k) for k in kws) for c, kws in _BODY_KW.items()})
    if not score:
        return "other"
    cat, n = score.most_common(1)[0]
    return cat if n >= min_hits else "other"


def macro_f1(gold: list[str], pred: list[str]) -> float:
    labels = sorted(set(gold) | set(pred))
    f1s = []
    for c in labels:
        tp = sum(g == c and p == c for g, p in zip(gold, pred, strict=True))
        fp = sum(g != c and p == c for g, p in zip(gold, pred, strict=True))
        fn = sum(g == c and p != c for g, p in zip(gold, pred, strict=True))
        f1s.append(0.0 if tp == 0 else 2 * tp / (2 * tp + fp + fn))
    return sum(f1s) / len(f1s)
