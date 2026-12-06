package gw

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
)

type memSink struct {
	mu   sync.Mutex
	recs []Record
	err  error
}

func (m *memSink) Send(_ context.Context, rs []Record) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.err != nil {
		return m.err
	}
	m.recs = append(m.recs, rs...)
	return nil
}

func job(src, id string) string {
	return `{"key":"` + src + `:` + id + `","source":"` + src + `","source_job_id":"` + id + `","title":"Engineer","url":"https://jobs.example.org/` + id + `"}`
}

func post(t *testing.T, h http.Handler, body string) (int, map[string]any) {
	t.Helper()
	rr := httptest.NewRecorder()
	h.ServeHTTP(rr, httptest.NewRequest(http.MethodPost, "/v1/jobs", strings.NewReader(body)))
	var out map[string]any
	_ = json.Unmarshal(rr.Body.Bytes(), &out)
	return rr.Code, out
}

func TestAcceptsBatchAndWritesKeyedRecords(t *testing.T) {
	s := &memSink{}
	h := New(Config{MaxBatch: 10}, s)
	code, out := post(t, h, `{"jobs":[`+job("acme", "1")+`,`+job("acme", "2")+`]}`)
	if code != 200 || out["accepted"].(float64) != 2 || out["duplicates"].(float64) != 0 {
		t.Fatalf("code=%d out=%v", code, out)
	}
	if len(s.recs) != 2 || string(s.recs[0].Key) != "acme:1" {
		t.Fatalf("recs=%v", s.recs)
	}
	var j map[string]any
	if err := json.Unmarshal(s.recs[1].Value, &j); err != nil || j["title"] != "Engineer" {
		t.Fatalf("value=%s", s.recs[1].Value)
	}
}

func TestRejectsInvalid(t *testing.T) {
	h := New(Config{MaxBatch: 2}, &memSink{})
	cases := map[string]string{
		"bad json":     `{"jobs":[`,
		"empty":        `{"jobs":[]}`,
		"too many":     `{"jobs":[` + job("a", "1") + `,` + job("a", "2") + `,` + job("a", "3") + `]}`,
		"key mismatch": `{"jobs":[{"key":"a:9","source":"a","source_job_id":"1","title":"x"}]}`,
		"no title":     `{"jobs":[{"key":"a:1","source":"a","source_job_id":"1"}]}`,
	}
	for name, body := range cases {
		code, out := post(t, h, body)
		if code != 400 || out["error"] == nil {
			t.Errorf("%s: code=%d out=%v", name, code, out)
		}
	}
}

func TestDedupWithinBatchAndWindow(t *testing.T) {
	s := &memSink{}
	h := New(Config{MaxBatch: 10, DedupTTL: time.Minute}, s)
	_, out := post(t, h, `{"jobs":[`+job("a", "1")+`,`+job("a", "1")+`]}`)
	if out["accepted"].(float64) != 1 || out["duplicates"].(float64) != 1 {
		t.Fatalf("out=%v", out)
	}
	_, out = post(t, h, `{"jobs":[`+job("a", "1")+`,`+job("a", "2")+`]}`)
	if out["accepted"].(float64) != 1 || out["duplicates"].(float64) != 1 || len(s.recs) != 2 {
		t.Fatalf("out=%v recs=%d", out, len(s.recs))
	}
}

func TestRateLimitPerSource(t *testing.T) {
	h := New(Config{MaxBatch: 10, RatePerSec: 1, Burst: 2}, &memSink{})
	if code, _ := post(t, h, `{"jobs":[`+job("a", "1")+`,`+job("a", "2")+`]}`); code != 200 {
		t.Fatalf("first code=%d", code)
	}
	if code, _ := post(t, h, `{"jobs":[`+job("a", "3")+`]}`); code != 429 {
		t.Fatalf("want 429 got %d", code)
	}
	if code, _ := post(t, h, `{"jobs":[`+job("b", "1")+`]}`); code != 200 {
		t.Fatalf("other source code=%d", code)
	}
}

func TestSinkErrorIs503AndNotRemembered(t *testing.T) {
	s := &memSink{err: errors.New("down")}
	h := New(Config{MaxBatch: 10, DedupTTL: time.Minute}, s)
	if code, _ := post(t, h, `{"jobs":[`+job("a", "1")+`]}`); code != 503 {
		t.Fatalf("want 503 got %d", code)
	}
	s.err = nil
	if _, out := post(t, h, `{"jobs":[`+job("a", "1")+`]}`); out["accepted"].(float64) != 1 {
		t.Fatalf("retry should be accepted: %v", out)
	}
}

func TestHealthz(t *testing.T) {
	rr := httptest.NewRecorder()
	New(Config{}, &memSink{}).ServeHTTP(rr, httptest.NewRequest(http.MethodGet, "/healthz", nil))
	if rr.Code != 200 {
		t.Fatal(rr.Code)
	}
}
