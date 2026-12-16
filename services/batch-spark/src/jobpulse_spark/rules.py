"""复用 ml-py 的技能词典与方向分类（纯标准库模块），不复制一份。

默认从同仓库 services/ml-py/src 导入；可用 JOBPULSE_ML_SRC 覆盖。路径同时写进
PYTHONPATH，Spark 的 Python worker 进程（由 JVM 拉起、继承环境变量）才能导入。
"""

from __future__ import annotations

import os
import sys
from importlib import import_module
from pathlib import Path
from typing import Any


ML_SRC = Path(
    os.environ.get("JOBPULSE_ML_SRC", Path(__file__).resolve().parents[3] / "ml-py" / "src")
)


def _load_ml() -> tuple[Any, Any]:
    """把 ml-py/src 加进 sys.path 与 PYTHONPATH 后再导入，返回 (classify, extract_skills)。"""
    ml_src = ML_SRC
    if str(ml_src) not in sys.path:
        sys.path.insert(0, str(ml_src))
    if str(ml_src) not in os.environ.get("PYTHONPATH", "").split(os.pathsep):
        os.environ["PYTHONPATH"] = os.pathsep.join(
            p for p in (str(ml_src), os.environ.get("PYTHONPATH", "")) if p
        )
    return (
        import_module("jobpulse_ml.classify").classify,
        import_module("jobpulse_ml.skills").extract_skills,
    )


classify, extract_skills = _load_ml()

__all__ = ["classify", "extract_skills", "tag"]


def tag(title: str, body: str) -> tuple[str, list[str]]:
    """(方向, 技能列表)。技能从标题 + JD 正文里抽。"""
    return classify(title or "", body or ""), extract_skills(f"{title or ''}\n{body or ''}")
