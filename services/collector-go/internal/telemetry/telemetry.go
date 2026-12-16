// Package telemetry 按需初始化 OTLP/HTTP trace 导出。
// endpoint 为空（默认）= 不导出，返回 no-op provider，行为与未接入前一致。
package telemetry

import (
	"context"
	"strings"

	"go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracehttp"
	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/trace"
	"go.opentelemetry.io/otel/trace/noop"
)

// Setup 返回 TracerProvider 与 shutdown。endpoint 是 OTLP/HTTP 基地址（与
// OTEL_EXPORTER_OTLP_ENDPOINT 同义，如 http://otel.example.org:4318），span 发往 <endpoint>/v1/traces。
// 批处理导出；进程退出前必须调用 shutdown 以 flush。
func Setup(ctx context.Context, endpoint string) (trace.TracerProvider, func(context.Context) error, error) {
	endpoint = strings.TrimRight(strings.TrimSpace(endpoint), "/")
	if endpoint == "" {
		return noop.NewTracerProvider(), func(context.Context) error { return nil }, nil
	}
	exp, err := otlptracehttp.New(ctx, otlptracehttp.WithEndpointURL(endpoint+"/v1/traces"))
	if err != nil {
		return nil, nil, err
	}
	tp := sdktrace.NewTracerProvider(sdktrace.WithBatcher(exp))
	return tp, tp.Shutdown, nil
}
