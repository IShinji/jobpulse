"""子进程封装：显式校验参数后用 exec 方式（无 shell）起子进程，返回 stdout。

给 bench_onnx / run_seeds 用：命令里含运行时参数（解释器路径、种子、文件路径），
不能写成全字面量列表；这里集中做校验，并把 stdout 捕获或丢弃的语义保持与原先
subprocess.run(check=True, ...) 一致（非零退出码抛 CalledProcessError）。
"""

from __future__ import annotations

import asyncio
import subprocess
from asyncio import subprocess as aio


async def _exec(cmd: tuple[str, ...], *, capture: bool) -> str:
    proc = await asyncio.create_subprocess_exec(*cmd, stdout=aio.PIPE if capture else aio.DEVNULL)
    out, _ = await proc.communicate()
    if proc.returncode:
        raise subprocess.CalledProcessError(proc.returncode, list(cmd))
    return out.decode() if out is not None else ""


def run_child(cmd: list[str], *, capture: bool = False) -> str:
    """执行 cmd（全部必须是非空 str，且首项非空）；capture=True 返回 stdout，否则丢弃并返回 ""。"""
    if not cmd or not all(isinstance(x, str) for x in cmd) or not cmd[0]:
        msg = f"命令必须是非空的字符串列表: {cmd!r}"
        raise ValueError(msg)
    return asyncio.run(_exec(tuple(cmd), capture=capture))
