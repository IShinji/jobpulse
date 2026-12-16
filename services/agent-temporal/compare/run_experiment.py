"""进程中途崩溃后恢复的实验（LangGraph 版）：python -m compare.run_experiment。

场景 A：审批处暂停（LangGraph 的 interrupt 会让 invoke 返回、进程可直接退出，无需 kill），换新进程用同一 thread_id 恢复。
场景 B：发布副作用落盘后、返回前 kill -9，再恢复；分别在有/无自建幂等键下运行。
"""

import multiprocessing
import os
import signal
import sys
import tempfile
import time
from pathlib import Path

from . import langgraph_flow


def count(p: Path) -> int:
    return len(p.read_text().splitlines()) if p.exists() else 0


def spawn(phase: str, root: Path, *, thread: str, idempotent: bool, hang: bool):
    os.environ.update(
        CMP_THREAD=thread,
        CMP_IDEMPOTENT="1" if idempotent else "0",
        CMP_HANG="publish" if hang else "",
        CMP_FAIL_COLLECT="0",
    )
    p = multiprocessing.get_context("spawn").Process(
        target=langgraph_flow.run_phase, args=(phase, str(root))
    )
    p.start()
    return p


def kill9(p: multiprocessing.process.BaseProcess) -> None:
    os.kill(p.pid or 0, signal.SIGKILL)
    p.join(10)


def wait_for(cond, what: str) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if cond():
            return
        time.sleep(0.2)
    raise SystemExit(f"超时：{what}")


def scenario_a() -> tuple[int, int]:
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        p1 = spawn("start", root, thread="a", idempotent=True, hang=False)
        p1.join(60)  # start 阶段在 interrupt 处自行返回
        spawn("resume", root, thread="a", idempotent=True, hang=False).join(60)
        return count(root / "collect.log"), count(root / "publish.log")


def scenario_b(*, idempotent: bool) -> tuple[int, int]:
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        spawn("start", root, thread="b", idempotent=idempotent, hang=False).join(60)
        p2 = spawn("resume", root, thread="b", idempotent=idempotent, hang=True)
        wait_for(lambda: count(root / "publish.log") == 1, "副作用落盘")
        kill9(p2)
        spawn("resume", root, thread="b", idempotent=idempotent, hang=False).join(60)
        return count(root / "collect.log"), count(root / "publish.log")


def main() -> None:
    out = [
        f"A 审批暂停后进程退出、新进程恢复（collect, publish 次数）: {scenario_a()}",
        f"B 发布中 kill -9，有幂等键: {scenario_b(idempotent=True)}",
        f"B 发布中 kill -9，无幂等键（对照）: {scenario_b(idempotent=False)}",
    ]
    sys.stdout.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main()
