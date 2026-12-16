"""OpenTelemetry tracing：不引入外部 collector，只导出到内存或控制台。

未配置时 Agent 用全局 tracer（OTel API 默认是 no-op），行为与开销不变。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import ConsoleSpanExporter, SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

if TYPE_CHECKING:
    from opentelemetry import trace

NAME = "jobpulse_agent"


def memory_tracer() -> tuple[trace.Tracer, InMemorySpanExporter]:
    """独立的 TracerProvider + 内存导出器（测试、eval 用），不改全局 provider。"""
    exp = InMemorySpanExporter()
    tp = TracerProvider()
    tp.add_span_processor(SimpleSpanProcessor(exp))
    return tp.get_tracer(NAME), exp


def console_tracer() -> trace.Tracer:
    tp = TracerProvider()
    tp.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    return tp.get_tracer(NAME)
