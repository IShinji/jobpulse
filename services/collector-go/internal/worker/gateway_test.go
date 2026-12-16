package worker

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"
	"time"

	"go.opentelemetry.io/otel/trace"

	"github.com/IShinji/jobpulse/services/collector-go/internal/gwclient"
	"github.com/IShinji/jobpulse/services/collector-go/internal/model"
)

func gwWorker(t *testing.T, h http.HandlerFunc, attemptTimeout time.Duration) (*Worker, *fakeStore, *fakeFlusher) {
	t.Helper()
	srv := httptest.NewServer(h)
	t.Cleanup(srv.Close)
	s := &fakeStore{}
	w, _, _, fl := newTestWorker(&fakeAdapter{}, &fakeLeaser{}, s)
	w.WithGateway(gwclient.New(gwclient.Config{
		BaseURL: srv.URL, AttemptTimeout: attemptTimeout, MaxAttempts: 3,
		Backoff: func(int) time.Duration { return time.Millisecond },
	}))
	return w, s, fl
}

func process(w *Worker, ctx context.Context) error {
	return w.Process(ctx, model.Task{Source: "acme", Page: 1})
}

func TestGatewayPostsJobsAndPropagatesTraceparent(t *testing.T) {
	var tp atomic.Value
	var got atomic.Int32
	w, s, _ := gwWorker(t, func(rw http.ResponseWriter, r *http.Request) {
		tp.Store(r.Header.Get("traceparent"))
		var b struct{ Jobs []gwclient.Job }
		_ = json.NewDecoder(r.Body).Decode(&b)
		if len(b.Jobs) == 1 && b.Jobs[0].Key == "acme:1" {
			got.Add(1)
		}
		_, _ = rw.Write([]byte(`{"accepted":1,"duplicates":0}`))
	}, time.Second)
	sc := trace.NewSpanContext(trace.SpanContextConfig{
		TraceID: trace.TraceID{1}, SpanID: trace.SpanID{2}, TraceFlags: trace.FlagsSampled})
	ctx := trace.ContextWithSpanContext(context.Background(), sc)
	if err := process(w, ctx); err != nil {
		t.Fatal(err)
	}
	if got.Load() != 1 || s.calls != 1 {
		t.Fatalf("gateway 收到 %d 次、写库 %d 次", got.Load(), s.calls)
	}
	if v, _ := tp.Load().(string); len(v) < 55 || v[3:35] != sc.TraceID().String() {
		t.Fatalf("traceparent 未带上 trace id: %q", v)
	}
}

func TestGatewaySlowResponseTimesOutAndRetries(t *testing.T) {
	var n atomic.Int32
	w, _, _ := gwWorker(t, func(rw http.ResponseWriter, r *http.Request) {
		if n.Add(1) == 1 {
			select {
			case <-time.After(2 * time.Second):
			case <-r.Context().Done():
			}
			return
		}
		_, _ = rw.Write([]byte(`{"accepted":1,"duplicates":0}`))
	}, 50*time.Millisecond)
	if err := process(w, context.Background()); err != nil {
		t.Fatal(err)
	}
	if n.Load() != 2 {
		t.Fatalf("应超时后重试成功，请求数 %d", n.Load())
	}
}

func TestGateway5xxRetriedThenFailureDoesNotFailTask(t *testing.T) {
	var n atomic.Int32
	w, s, fl := gwWorker(t, func(rw http.ResponseWriter, r *http.Request) {
		n.Add(1)
		rw.WriteHeader(http.StatusServiceUnavailable)
	}, time.Second)
	if err := process(w, context.Background()); err != nil {
		t.Fatalf("网关失败不应使任务失败: %v", err)
	}
	if n.Load() != 3 || s.calls != 1 || fl.n != 1 {
		t.Fatalf("503 应重试到 3 次: 请求 %d 写库 %d flush %d", n.Load(), s.calls, fl.n)
	}
}

func TestGatewayNonRetryableNotRetried(t *testing.T) {
	var n atomic.Int32
	w, _, _ := gwWorker(t, func(rw http.ResponseWriter, r *http.Request) {
		n.Add(1)
		rw.WriteHeader(http.StatusBadRequest)
	}, time.Second)
	if err := process(w, context.Background()); err != nil {
		t.Fatal(err)
	}
	if n.Load() != 1 {
		t.Fatalf("400 不应重试，请求数 %d", n.Load())
	}
}

func TestGatewayNotCalledWhenStoreFailsOrDisabled(t *testing.T) {
	var n atomic.Int32
	w, s, _ := gwWorker(t, func(rw http.ResponseWriter, r *http.Request) { n.Add(1) }, time.Second)
	s.err = model.ErrFenced
	_ = process(w, context.Background())
	if n.Load() != 0 {
		t.Fatalf("写库失败不应发网关，请求数 %d", n.Load())
	}
	w2, _, _, _ := newTestWorker(&fakeAdapter{}, &fakeLeaser{}, &fakeStore{})
	if err := process(w2, context.Background()); err != nil { // 未启用网关：行为不变
		t.Fatal(err)
	}
}
