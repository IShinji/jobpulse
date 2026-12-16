"""同一个四步流程（collect -> summarise -> approve -> publish）的 LangGraph 版，SQLite checkpointer。"""

import asyncio
import os
import sqlite3
import sys
from pathlib import Path
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, RetryPolicy, interrupt

QUESTION = "agent"


class State(TypedDict, total=False):
    jobs: list[str]
    report: str
    approved: bool
    published_id: str


def _append(log: Path, line: str) -> None:
    with log.open("a") as f:
        f.write(line + "\n")


def build(root: Path, thread_id: str, *, idempotent: bool, hang_after_publish: bool):
    def collect(_: State) -> State:
        _append(root / "collect.log", QUESTION)
        return {"jobs": [f"{QUESTION}-岗位A", f"{QUESTION}-岗位B"]}

    def summarise(state: State) -> State:
        jobs = state["jobs"]
        return {"report": f"共 {len(jobs)} 个岗位：" + "；".join(jobs)}

    def approve(_: State) -> State:
        return {"approved": bool(interrupt("等待人工审批"))}

    def publish(state: State) -> State:
        # 幂等要自己做：键由 thread_id 派生；对照模式下每次执行换键。
        log = root / "publish.log"
        key = f"{thread_id}:publish"
        if not idempotent:
            key += f"#{len(log.read_text().splitlines()) if log.exists() else 0}"
        keys = [ln.split("\t", 1)[0] for ln in log.read_text().splitlines()] if log.exists() else []
        if key not in keys:
            _append(log, f"{key}\t{state['report']}")
            keys.append(key)
        if hang_after_publish:
            asyncio.run(asyncio.sleep(3600))
        return {"published_id": f"pub-{keys.index(key) + 1}"}

    retry = RetryPolicy(max_attempts=5, initial_interval=0.1)
    g = StateGraph(State)
    g.add_node("collect", collect, retry_policy=retry)
    g.add_node("summarise", summarise, retry_policy=retry)
    g.add_node("approve", approve)
    g.add_node("publish", publish, retry_policy=retry)
    g.add_edge(START, "collect")
    g.add_edge("collect", "summarise")
    g.add_edge("summarise", "approve")
    g.add_conditional_edges("approve", lambda s: "publish" if s["approved"] else END)
    g.add_edge("publish", END)
    conn = sqlite3.connect(root / "checkpoints.sqlite", check_same_thread=False)
    return g.compile(checkpointer=SqliteSaver(conn))


def run_phase(phase: str, root: str) -> None:
    """phase=start：跑到审批处暂停；phase=resume：以「批准」恢复。环境变量控制对照与挂起。"""
    thread_id = os.environ["CMP_THREAD"]
    graph = build(
        Path(root),
        thread_id,
        idempotent=os.environ.get("CMP_IDEMPOTENT") == "1",
        hang_after_publish=os.environ.get("CMP_HANG") == "1",
    )
    cfg = {"configurable": {"thread_id": thread_id}}
    graph.invoke({} if phase == "start" else Command(resume=True), cfg)


if __name__ == "__main__":
    run_phase(sys.argv[1], sys.argv[2])
