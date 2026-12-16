from temporalio import activity

from .models import PublishInput
from .ports import JobSource, Sink


class Activities:
    def __init__(self, source: JobSource, sink: Sink) -> None:
        self._source = source
        self._sink = sink

    @activity.defn
    async def collect(self, question: str) -> list[str]:
        return await self._source.search(question)

    @activity.defn
    async def summarize(self, jobs: list[str]) -> str:
        # 确定性的摘要；接真实 LLM 时放在这里（输出需落进 Temporal 历史，重放不会重调）。
        return f"共 {len(jobs)} 个岗位：" + "；".join(jobs)

    @activity.defn
    async def publish(self, args: PublishInput) -> str:
        # 幂等键由工作流 id 派生，重试与重放都不变；对照模式下每次尝试换键。
        effective = (
            args.key if args.use_idempotency_key else f"{args.key}#{activity.info().attempt}"
        )
        return await self._sink.publish(effective, args.body)
