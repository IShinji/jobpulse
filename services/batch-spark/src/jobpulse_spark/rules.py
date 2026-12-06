"""复用 ml-py 的技能词典与方向分类（纯标准库模块），不复制一份。

默认从同仓库 services/ml-py/src 导入；可用 JOBPULSE_ML_SRC 覆盖。路径同时写进
PYTHONPATH，Spark 的 Python worker 进程（由 JVM 拉起、继承环境变量）才能导入。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ML_SRC = Path(
    os.environ.get("JOBPULSE_ML_SRC", Path(__file__).resolve().parents[3] / "ml-py" / "src")
)
if str(ML_SRC) not in sys.path:
    sys.path.insert(0, str(ML_SRC))
if str(ML_SRC) not in os.environ.get("PYTHONPATH", "").split(os.pathsep):
    os.environ["PYTHONPATH"] = os.pathsep.join(
        p for p in (str(ML_SRC), os.environ.get("PYTHONPATH", "")) if p
    )

from jobpulse_ml.classify import classify  # noqa: E402
from jobpulse_ml.skills import extract_skills  # noqa: E402

__all__ = ["classify", "extract_skills", "tag"]


def tag(title: str, body: str) -> tuple[str, list[str]]:
    """(方向, 技能列表)。技能从标题 + JD 正文里抽。"""
    return classify(title or "", body or ""), extract_skills(f"{title or ''}\n{body or ''}")
