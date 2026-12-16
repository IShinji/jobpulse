"""跨进程共享的假依赖：副作用写进文件，进程被 kill -9 后记录仍在。"""

import asyncio
import os
from pathlib import Path

from jobpulse_temporal.activities import Activities


class FileSource:
    def __init__(self, log: Path) -> None:
        self._log = log

    async def search(self, question: str) -> list[str]:
        with self._log.open("a") as f:
            f.write(f"{question}\n")
        return [f"{question}-岗位A", f"{question}-岗位B"]


class FileSink:
    """按键去重的文件下游；hang_after_effect 为真时副作用落盘后永远不返回（等被 kill）。"""

    def __init__(self, log: Path, *, hang_after_effect: bool) -> None:
        self._log = log
        self._hang = hang_after_effect

    def keys(self) -> list[str]:
        if not self._log.exists():
            return []
        return [ln.split("\t", 1)[0] for ln in self._log.read_text().splitlines()]

    async def publish(self, idempotency_key: str, body: str) -> str:
        keys = self.keys()
        if idempotency_key not in keys:
            with self._log.open("a") as f:
                f.write(f"{idempotency_key}\t{body}\n")
            keys.append(idempotency_key)
        if self._hang:
            await asyncio.sleep(3600)
        return f"pub-{keys.index(idempotency_key) + 1}"


def build_activities() -> Activities:
    root = Path(os.environ["E2E_DIR"])
    hang = os.environ.get("E2E_HANG_AFTER_PUBLISH") == "1"
    return Activities(
        FileSource(root / "collect.log"), FileSink(root / "publish.log", hang_after_effect=hang)
    )
