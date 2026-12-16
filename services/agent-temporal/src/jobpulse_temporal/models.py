from dataclasses import dataclass, field


@dataclass(frozen=True)
class Options:
    """工作流选项。后两项只给故障注入的对照实验用，生产保持默认。"""

    max_attempts: int = 5
    initial_backoff_ms: int = 100
    start_to_close_s: float = 30.0
    approval_timeout_s: float = 24 * 3600.0
    # False = 幂等键每次尝试都不同（模拟没做幂等），仅用于对照实验。
    use_idempotency_key: bool = True


@dataclass(frozen=True)
class ReportRequest:
    question: str
    options: Options = field(default_factory=Options)


@dataclass(frozen=True)
class ReportResult:
    status: str  # published | rejected | expired
    report: str
    published_id: str | None


@dataclass(frozen=True)
class PublishInput:
    key: str
    body: str
    use_idempotency_key: bool = True
