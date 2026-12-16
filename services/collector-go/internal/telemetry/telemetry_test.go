package telemetry_test

import (
	"context"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"

	"github.com/IShinji/jobpulse/services/collector-go/internal/gwclient"
	"github.com/IShinji/jobpulse/services/collector-go/internal/telemetry"
	collectortrace "go.opentelemetry.io/proto/otlp/collector/trace/v1"
	"google.golang.org/protobuf/proto"
)

type fakeOTLP struct {
	mu   sync.Mutex
	reqs []*collectortrace.ExportTraceServiceRequest
	path []string
}

func (f *fakeOTLP) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	b, _ := io.ReadAll(r.Body)
	var req collectortrace.ExportTraceServiceRequest
	if err := proto.Unmarshal(b, &req); err == nil {
		f.mu.Lock()
		f.reqs = append(f.reqs, &req)
		f.path = append(f.path, r.URL.Path)
		f.mu.Unlock()
	}
	w.Header().Set("Content-Type", "application/x-protobuf")
	w.WriteHeader(200)
}

func (f *fakeOTLP) traceIDs() map[string]int {
	f.mu.Lock()
	defer f.mu.Unlock()
	out := map[string]int{}
	for _, r := range f.reqs {
		for _, rs := range r.ResourceSpans {
			for _, ss := range rs.ScopeSpans {
				for _, s := range ss.Spans {
					out[string(s.TraceId)]++
				}
			}
		}
	}
	return out
}

func fakeGateway(tp *string) *httptest.Server {
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		*tp = r.Header.Get("traceparent")
		_, _ = w.Write([]byte(`{"accepted":1,"duplicates":0}`))
	}))
}

func TestEnabledExportsSpansWithSameTraceID(t *testing.T) {
	otlp := &fakeOTLP{}
	rs := httptest.NewServer(otlp)
	defer rs.Close()
	var tp string
	gw := fakeGateway(&tp)
	defer gw.Close()

	prov, shutdown, err := telemetry.Setup(context.Background(), rs.URL)
	if err != nil {
		t.Fatal(err)
	}
	c := gwclient.New(gwclient.Config{BaseURL: gw.URL, Tracer: prov})
	if _, err := c.PostJobs(context.Background(), []gwclient.Job{{Key: "k", Source: "s", SourceJobID: "1", Title: "t"}}); err != nil {
		t.Fatal(err)
	}
	if err := shutdown(context.Background()); err != nil { // Shutdown 必须 flush 批处理
		t.Fatal(err)
	}
	parts := strings.Split(tp, "-") // 00-<traceid>-<spanid>-01
	if len(parts) != 4 {
		t.Fatalf("traceparent 异常: %q", tp)
	}
	ids := otlp.traceIDs()
	if len(ids) != 1 || ids[hexToRaw(t, parts[1])] != 2 { // PostJobs + attempt
		t.Fatalf("导出的 trace id 与 traceparent(%s) 不一致: %v", parts[1], ids)
	}
	if otlp.path[0] != "/v1/traces" {
		t.Fatalf("路径 %v", otlp.path)
	}
}

func TestDisabledExportsNothing(t *testing.T) {
	otlp := &fakeOTLP{}
	rs := httptest.NewServer(otlp)
	defer rs.Close()
	var tp string
	gw := fakeGateway(&tp)
	defer gw.Close()

	prov, shutdown, err := telemetry.Setup(context.Background(), "")
	if err != nil {
		t.Fatal(err)
	}
	c := gwclient.New(gwclient.Config{BaseURL: gw.URL, Tracer: prov})
	if _, err := c.PostJobs(context.Background(), nil); err != nil {
		t.Fatal(err)
	}
	if err := shutdown(context.Background()); err != nil {
		t.Fatal(err)
	}
	if n := len(otlp.traceIDs()); n != 0 {
		t.Fatalf("未启用却导出了 %d 个 trace", n)
	}
}

func hexToRaw(t *testing.T, h string) string {
	t.Helper()
	b := make([]byte, len(h)/2)
	for i := range b {
		var v byte
		for _, ch := range h[2*i : 2*i+2] {
			v <<= 4
			switch {
			case ch >= '0' && ch <= '9':
				v |= byte(ch - '0')
			default:
				v |= byte(ch-'a') + 10
			}
		}
		b[i] = v
	}
	return string(b)
}
