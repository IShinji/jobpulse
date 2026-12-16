package gw

import (
	"log/slog"
	"net/http"
	"time"

	"go.opentelemetry.io/otel/propagation"
	"go.opentelemetry.io/otel/trace"
)

// WithTracing 从请求头提取 W3C traceparent（没有则新开 trace），为每个请求开一个 server span，
// 并在访问日志里写 trace_id，便于与调用方的 span 对账。
func WithTracing(next http.Handler, tp trace.TracerProvider, log *slog.Logger) http.Handler {
	tracer := tp.Tracer("gateway-go")
	prop := propagation.TraceContext{}
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		ctx := prop.Extract(r.Context(), propagation.HeaderCarrier(r.Header))
		ctx, span := tracer.Start(ctx, r.Method+" "+r.URL.Path, trace.WithSpanKind(trace.SpanKindServer))
		defer span.End()
		start := time.Now()
		rec := &statusRecorder{ResponseWriter: w, code: http.StatusOK}
		next.ServeHTTP(rec, r.WithContext(ctx))
		log.Info("request", "trace_id", span.SpanContext().TraceID().String(), "method", r.Method,
			"path", r.URL.Path, "status", rec.code, "ms", time.Since(start).Milliseconds())
	})
}

type statusRecorder struct {
	http.ResponseWriter
	code int
}

func (s *statusRecorder) WriteHeader(c int) { s.code = c; s.ResponseWriter.WriteHeader(c) }
