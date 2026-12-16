//go:build boundary

// 服务边界集成测试：真实启动 gateway-go 二进制（SINK=null，不依赖 Kafka），
// 中间放一个故障注入代理，验证 collector-go 的 gwclient 的超时、重试、重试耗尽与 traceparent 透传。
// 运行：make boundary-test
package integration

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"net/http/httputil"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	sdktrace "go.opentelemetry.io/otel/sdk/trace"
	"go.opentelemetry.io/otel/sdk/trace/tracetest"

	"github.com/IShinji/jobpulse/services/collector-go/internal/gwclient"
)

type syncBuf struct {
	mu sync.Mutex
	b  bytes.Buffer
}

func (s *syncBuf) Write(p []byte) (int, error) { s.mu.Lock(); defer s.mu.Unlock(); return s.b.Write(p) }
func (s *syncBuf) String() string              { s.mu.Lock(); defer s.mu.Unlock(); return s.b.String() }

// startGateway 编译并启动 gateway-go，返回地址与它的 stderr（JSON 日志）。
func startGateway(t *testing.T, addr string) (string, *syncBuf) {
	t.Helper()
	bin := filepath.Join(t.TempDir(), "gateway")
	build := exec.Command("go", "build", "-o", bin, "./cmd/gateway")
	build.Dir = "../../gateway-go"
	if out, err := build.CombinedOutput(); err != nil {
		t.Fatalf("编译 gateway-go 失败: %v\n%s", err, out)
	}
	logs := &syncBuf{}
	cmd := exec.Command(bin)
	cmd.Env = append(os.Environ(), "SINK=null", "ADDR="+addr, "DEDUP_TTL_SECS=60")
	cmd.Stderr = logs
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = cmd.Process.Kill(); _ = cmd.Wait() })
	for i := 0; i < 100; i++ {
		if r, err := http.Get("http://" + addr + "/healthz"); err == nil {
			r.Body.Close()
			return "http://" + addr, logs
		}
		time.Sleep(50 * time.Millisecond)
	}
	t.Fatal("gateway-go 未就绪")
	return "", nil
}

// proxy 在 client 与 gateway 之间注入故障。fault(n) 的 n 从 1 开始，返回 (延迟, 是否转发给网关, 覆盖状态码)。
type fault func(n int) (delay time.Duration, forward bool, status int)

func newProxy(t *testing.T, target string, f fault) (*httptest.Server, *atomic.Int32) {
	t.Helper()
	u, _ := url.Parse(target)
	rp := httputil.NewSingleHostReverseProxy(u)
	var hits atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		n := int(hits.Add(1))
		delay, forward, status := f(n)
		if delay > 0 {
			select {
			case <-time.After(delay):
			case <-r.Context().Done():
				return
			}
		}
		if forward {
			if status == 0 {
				rp.ServeHTTP(w, r)
				return
			}
			rp.ServeHTTP(httptest.NewRecorder(), r) // 网关已处理，但响应被丢弃：模拟响应丢失
		}
		if status != 0 {
			w.WriteHeader(status)
		}
	}))
	t.Cleanup(srv.Close)
	return srv, &hits
}

func oneJob(id string) []gwclient.Job {
	return []gwclient.Job{{Key: "acme:" + id, Source: "acme", SourceJobID: id, Title: "Engineer"}}
}

func newClient(base string, tp *sdktrace.TracerProvider) *gwclient.Client {
	return gwclient.New(gwclient.Config{
		BaseURL: base, AttemptTimeout: 200 * time.Millisecond, MaxAttempts: 3,
		BackoffBase: 10 * time.Millisecond, BackoffMax: 40 * time.Millisecond, Budget: 5 * time.Second, Tracer: tp,
	})
}

func TestBoundary(t *testing.T) {
	gwURL, logs := startGateway(t, "127.0.0.1:34311")
	exp := tracetest.NewInMemoryExporter()
	tp := sdktrace.NewTracerProvider(sdktrace.WithSyncer(exp))
	ctx := context.Background()

	t.Run("超时触发", func(t *testing.T) {
		p, hits := newProxy(t, gwURL, func(int) (time.Duration, bool, int) { return 2 * time.Second, true, 0 })
		start := time.Now()
		res, err := newClient(p.URL, tp).PostJobs(ctx, oneJob("t1"))
		if err == nil || res.Attempts != 3 || hits.Load() != 3 {
			t.Fatalf("res=%+v err=%v hits=%d", res, err, hits.Load())
		}
		if d := time.Since(start); d > 1500*time.Millisecond { // 3×200ms + 退避，远小于对端的 2s×3
			t.Fatalf("没有按单次超时放弃: %v", d)
		}
	})

	t.Run("重试后成功", func(t *testing.T) {
		p, hits := newProxy(t, gwURL, func(n int) (time.Duration, bool, int) {
			if n <= 2 {
				return 0, false, http.StatusServiceUnavailable
			}
			return 0, true, 0
		})
		res, err := newClient(p.URL, tp).PostJobs(ctx, oneJob("r1"))
		if err != nil || res.Attempts != 3 || res.Accepted != 1 || hits.Load() != 3 {
			t.Fatalf("res=%+v err=%v hits=%d", res, err, hits.Load())
		}
	})

	t.Run("重试耗尽", func(t *testing.T) {
		p, hits := newProxy(t, gwURL, func(int) (time.Duration, bool, int) { return 0, false, http.StatusServiceUnavailable })
		res, err := newClient(p.URL, tp).PostJobs(ctx, oneJob("e1"))
		if !gwclient.IsStatus(err, 503) || res.Attempts != 3 || hits.Load() != 3 {
			t.Fatalf("res=%+v err=%v hits=%d", res, err, hits.Load())
		}
	})

	t.Run("4xx 不重试", func(t *testing.T) {
		p, hits := newProxy(t, gwURL, func(int) (time.Duration, bool, int) { return 0, false, http.StatusBadRequest })
		_, err := newClient(p.URL, tp).PostJobs(ctx, oneJob("b1"))
		if !gwclient.IsStatus(err, 400) || hits.Load() != 1 {
			t.Fatalf("err=%v hits=%d", err, hits.Load())
		}
	})

	t.Run("响应丢失后重试靠网关去重保持幂等", func(t *testing.T) {
		p, _ := newProxy(t, gwURL, func(n int) (time.Duration, bool, int) {
			if n == 1 {
				return 0, true, http.StatusBadGateway // 网关已接收，但调用方没拿到成功响应
			}
			return 0, true, 0
		})
		res, err := newClient(p.URL, tp).PostJobs(ctx, oneJob("i1"))
		if err != nil || res.Attempts != 2 || res.Accepted != 0 || res.Duplicates != 1 {
			t.Fatalf("res=%+v err=%v", res, err)
		}
	})

	t.Run("traceparent 在两服务里同一 trace id", func(t *testing.T) {
		exp.Reset()
		p, _ := newProxy(t, gwURL, func(n int) (time.Duration, bool, int) {
			if n == 1 {
				return 0, false, http.StatusServiceUnavailable
			}
			return 0, true, 0
		})
		if _, err := newClient(p.URL, tp).PostJobs(ctx, oneJob("tr1")); err != nil {
			t.Fatal(err)
		}
		var tid string
		for _, s := range exp.GetSpans() {
			if s.Name == "gateway.PostJobs" {
				tid = s.SpanContext.TraceID().String()
			}
		}
		if tid == "" {
			t.Fatal("客户端没有 span")
		}
		deadline := time.Now().Add(2 * time.Second)
		for !strings.Contains(logs.String(), `"trace_id":"`+tid+`"`) && time.Now().Before(deadline) {
			time.Sleep(20 * time.Millisecond)
		}
		if !strings.Contains(logs.String(), `"trace_id":"`+tid+`"`) {
			t.Fatalf("网关日志里没有客户端的 trace_id=%s\n%s", tid, logs.String())
		}
		for _, s := range exp.GetSpans() { // 重试的每次尝试都在同一个 trace 里
			if s.SpanContext.TraceID().String() != tid {
				t.Fatalf("span %s 不在同一 trace", s.Name)
			}
		}
		var line map[string]any
		for _, l := range strings.Split(logs.String(), "\n") {
			if strings.Contains(l, tid) {
				_ = json.Unmarshal([]byte(l), &line)
			}
		}
		if line["path"] != "/v1/jobs" {
			t.Fatalf("line=%v", line)
		}
	})
}
