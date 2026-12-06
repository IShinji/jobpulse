"""Agent 主循环：function calling，工具结果回灌，回答附岗位引用。"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from . import tools as T
from .llm import LLMClient

SYSTEM = (
    "你是 JobPulse 求职助手。先规划，再调用工具检索岗位、读 JD、查技能趋势，最后汇总。"
    "只依据工具结果回答，引用岗位时写成 [岗位key]。"
)


@dataclass
class RunResult:
    answer: str
    citations: list[dict[str, str]]
    tool_calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    steps: int = 0
    stopped_reason: str = "done"


def default_toolset(conn) -> dict[str, Callable[..., Any]]:
    return {
        "search_jobs": partial(T.search_jobs, conn),
        "read_jd": partial(T.read_jd, conn),
        "skill_trends": partial(T.skill_trends, conn),
    }


def _collect_jobs(result: Any, seen: dict[str, str]) -> None:
    items = result if isinstance(result, list) else [result]
    for it in items:
        if isinstance(it, dict) and it.get("key") and it.get("url"):
            seen.setdefault(it["key"], it["url"])


class Agent:
    def __init__(
        self,
        llm: LLMClient,
        toolset: dict[str, Callable[..., Any]],
        specs: list[dict[str, Any]] | None = None,
        max_steps: int = 8,
    ):
        self.llm = llm
        self.toolset = toolset
        self.specs = (
            specs if specs is not None else [s for s in T.TOOL_SPECS if s["name"] in toolset]
        )
        self.max_steps = max_steps

    def _call(self, name: str, args: dict[str, Any]) -> Any:
        fn = self.toolset.get(name)
        if fn is None:
            return {"error": f"unknown tool: {name}"}
        try:
            return fn(**args)
        except TypeError as e:
            return {"error": f"bad arguments: {e}"}

    def run(self, question: str) -> RunResult:
        messages: list[dict[str, Any]] = [{"role": "user", "content": question}]
        retrieved: dict[str, str] = {}
        calls: list[tuple[str, dict[str, Any]]] = []
        text = ""
        for step in range(1, self.max_steps + 1):
            resp = self.llm.complete(SYSTEM, messages, self.specs)
            text = resp.text
            if not resp.tool_calls:
                return self._finish(text, retrieved, calls, step, "done")
            messages.append({"role": "assistant", "content": text, "tool_calls": resp.tool_calls})
            for c in resp.tool_calls:
                calls.append((c.name, c.arguments))
                result = self._call(c.name, c.arguments)
                _collect_jobs(result, retrieved)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": c.id,
                        "content": json.dumps(result, ensure_ascii=False, default=str),
                    }
                )
        return self._finish(text, retrieved, calls, self.max_steps, "max_steps")

    @staticmethod
    def _finish(text, retrieved, calls, steps, reason) -> RunResult:
        cited = [k for k in retrieved if k in text] or list(retrieved)[:5]
        citations = [{"key": k, "url": retrieved[k]} for k in cited]
        answer = text
        if citations:
            answer += "\n\n引用：\n" + "\n".join(f"- [{c['key']}] {c['url']}" for c in citations)
        return RunResult(answer, citations, calls, steps, reason)
