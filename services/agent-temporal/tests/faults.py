"""按计划出故障的假依赖。"""

import asyncio

from jobpulse_temporal.ports import InMemorySink


class FlakySource:
    """前 fail_times 次抛错，之后正常；slow_first 为真时第一次调用睡过活动超时。"""

    def __init__(self, fail_times: int = 0, *, slow_first: bool = False) -> None:
        self.fail_times = fail_times
        self.slow_first = slow_first
        self.calls = 0

    async def search(self, question: str) -> list[str]:
        self.calls += 1
        if self.slow_first and self.calls == 1:
            await asyncio.sleep(3)
        if self.calls <= self.fail_times:
            raise ConnectionError("工具暂时不可用")
        return [f"{question}-岗位A", f"{question}-岗位B"]


class AckLostSink(InMemorySink):
    """第一次发布：副作用已经发生，但回执丢了（抛错）。重试时若没有幂等键就会重复发布。"""

    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    async def publish(self, idempotency_key: str, body: str) -> str:
        self.calls += 1
        result = await super().publish(idempotency_key, body)
        if self.calls == 1:
            raise TimeoutError("回执丢失")
        return result
