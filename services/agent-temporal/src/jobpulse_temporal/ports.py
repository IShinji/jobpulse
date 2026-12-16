"""活动依赖的外部能力。测试里换成会按计划出故障的实现。"""

from typing import Protocol


class JobSource(Protocol):
    async def search(self, question: str) -> list[str]: ...


class Sink(Protocol):
    async def publish(self, idempotency_key: str, body: str) -> str:
        """发布报告，返回发布 id。同一个 idempotency_key 必须只产生一次副作用。"""
        ...


class InMemorySink:
    """演示用的幂等下游：按键去重。真实下游（邮件、IM、数据库）需自行实现同样的契约。"""

    def __init__(self) -> None:
        self.by_key: dict[str, str] = {}
        self.effects: list[str] = []  # 真实发生的副作用次数记录

    async def publish(self, idempotency_key: str, body: str) -> str:
        if idempotency_key not in self.by_key:
            self.by_key[idempotency_key] = f"pub-{len(self.by_key) + 1}"
            self.effects.append(body)
        return self.by_key[idempotency_key]
