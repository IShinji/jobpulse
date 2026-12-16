package gw

import (
	"bytes"
	"context"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/sdk/trace/tracetest"
)

// 阻塞直到 ctx 结束的 Sink：模拟下游 Kafka 卡住。
type hangSink struct{}

func (hangSink) Send(ctx context.Context, _ []Record) error {
	<-ctx.Done()
	return ctx.Err()
}

func TestSinkTimeoutReturns503Quickly(t *testing.T) {
	h := New(Config{SinkTimeout: 50 * time.Millisecond}, hangSink{})
	start := time.Now()
	code, _ := post(t, h, `{"jobs":[`+job("a", "1")+`]}`)
	if code != http.StatusServiceUnavailable {
		t.Fatalf("code=%d", code)
	}
	if d := time.Since(start); d > time.Second {
		t.Fatalf("sink 超时没生效: %v", d)
	}
}

func TestTraceparentContinuesTraceAndIsLogged(t *testing.T) {
	exp := tracetest.NewInMemoryExporter()
	tp := sdktrace.NewTracerProvider(sdktrace.WithSyncer(exp))
	var buf bytes.Buffer
	h := WithTracing(New(Config{}, &memSink{}), tp, slog.New(slog.NewJSONHandler(&buf, nil)))
	const tid = "4bf92f3577b34da6a3ce929d0e0e4736"
	req := httptest.NewRequest("POST", "/v1/jobs", strings.NewReader(`{"jobs":[`+job("a", "1")+`]}`))
	req.Header.Set("traceparent", "00-"+tid+"-00f067aa0ba902b7-01")
	h.ServeHTTP(httptest.NewRecorder(), req)
	spans := exp.GetSpans()
	if len(spans) != 1 || spans[0].SpanContext.TraceID().String() != tid {
		t.Fatalf("spans=%v", spans)
	}
	if !strings.Contains(buf.String(), `"trace_id":"`+tid+`"`) {
		t.Fatalf("日志里没有 trace_id: %s", buf.String())
	}
}
