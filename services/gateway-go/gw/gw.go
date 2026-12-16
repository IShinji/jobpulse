// Package gw 是 ingestion 网关：接收岗位批量写入（JSON），校验、按 key 去重、按 source 限流，写入 Sink（Kafka）。
// 接口与 services/gateway-rs 一致，见 README.md。
package gw

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"sync"
	"time"
)

// Job 对应 contracts/proto/jobpulse/v1/job.proto 的 Job（JSON 用原始 snake_case 字段名）。
type Job struct {
	Key         string   `json:"key"`
	Source      string   `json:"source"`
	SourceJobID string   `json:"source_job_id"`
	Code        string   `json:"code,omitempty"`
	Title       string   `json:"title"`
	Cities      []string `json:"cities,omitempty"`
	State       string   `json:"state,omitempty"`
	Country     string   `json:"country,omitempty"`
	Category    string   `json:"category,omitempty"`
	RecruitType string   `json:"recruit_type,omitempty"`
	Description string   `json:"description,omitempty"`
	Requirement string   `json:"requirement,omitempty"`
	URL         string   `json:"url,omitempty"`
	PublishedAt string   `json:"published_at,omitempty"`
	FirstSeenAt string   `json:"first_seen_at,omitempty"`
	LastSeenAt  string   `json:"last_seen_at,omitempty"`
	Online      bool     `json:"online,omitempty"`
}

type Record struct{ Key, Value []byte }

type Sink interface {
	Send(ctx context.Context, rs []Record) error
}

type Config struct {
	MaxBatch    int           // 每批最多条数
	MaxBody     int64         // 请求体上限（字节），0 = 8 MiB
	DedupTTL    time.Duration // 0 = 不去重（批内仍去重）
	RatePerSec  float64       // 每个 source 每秒条数，0 = 不限流
	Burst       float64
	SinkTimeout time.Duration // 写 Sink 的超时，0 = 5s；超时返回 503（可重试）
}

type bucket struct {
	tokens float64
	last   time.Time
}

type Gateway struct {
	cfg  Config
	sink Sink
	mux  *http.ServeMux

	mu      sync.Mutex
	seen    map[string]time.Time
	buckets map[string]*bucket
	sweep   time.Time
}

func New(cfg Config, sink Sink) *Gateway {
	if cfg.MaxBatch <= 0 {
		cfg.MaxBatch = 500
	}
	if cfg.SinkTimeout <= 0 {
		cfg.SinkTimeout = 5 * time.Second
	}
	if cfg.MaxBody <= 0 {
		cfg.MaxBody = 8 << 20
	}
	g := &Gateway{cfg: cfg, sink: sink, mux: http.NewServeMux(), seen: map[string]time.Time{}, buckets: map[string]*bucket{}}
	g.mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) { w.Write([]byte("ok")) })
	g.mux.HandleFunc("POST /v1/jobs", g.ingest)
	return g
}

func (g *Gateway) ServeHTTP(w http.ResponseWriter, r *http.Request) { g.mux.ServeHTTP(w, r) }

func reply(w http.ResponseWriter, code int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(code)
	json.NewEncoder(w).Encode(v)
}

func fail(w http.ResponseWriter, code int, msg string) {
	reply(w, code, map[string]string{"error": msg})
}

func validate(j *Job) error {
	switch {
	case j.Source == "" || j.SourceJobID == "":
		return fmt.Errorf("source 与 source_job_id 必填")
	case j.Key != j.Source+":"+j.SourceJobID:
		return fmt.Errorf("key 必须等于 source:source_job_id")
	case j.Title == "":
		return fmt.Errorf("title 必填")
	}
	return nil
}

func (g *Gateway) ingest(w http.ResponseWriter, r *http.Request) {
	body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, g.cfg.MaxBody))
	if err != nil {
		fail(w, http.StatusRequestEntityTooLarge, "请求体过大")
		return
	}
	var req struct {
		Jobs []Job `json:"jobs"`
	}
	if err := json.Unmarshal(body, &req); err != nil {
		fail(w, http.StatusBadRequest, "JSON 无法解析: "+err.Error())
		return
	}
	if n := len(req.Jobs); n == 0 || n > g.cfg.MaxBatch {
		fail(w, http.StatusBadRequest, fmt.Sprintf("jobs 条数须在 1..%d", g.cfg.MaxBatch))
		return
	}
	perSource := map[string]float64{}
	for i := range req.Jobs {
		if err := validate(&req.Jobs[i]); err != nil {
			fail(w, http.StatusBadRequest, fmt.Sprintf("jobs[%d]: %v", i, err))
			return
		}
		perSource[req.Jobs[i].Source]++
	}

	now := time.Now()
	g.mu.Lock()
	if !g.takeTokens(perSource, now) {
		g.mu.Unlock()
		fail(w, http.StatusTooManyRequests, "超过 source 限流")
		return
	}
	g.sweepSeen(now)
	batch := map[string]bool{}
	recs := make([]Record, 0, len(req.Jobs))
	keys := make([]string, 0, len(req.Jobs))
	for i := range req.Jobs {
		k := req.Jobs[i].Key
		if batch[k] {
			continue
		}
		if t, ok := g.seen[k]; ok && g.cfg.DedupTTL > 0 && now.Sub(t) < g.cfg.DedupTTL {
			continue
		}
		batch[k] = true
		v, _ := json.Marshal(&req.Jobs[i])
		recs = append(recs, Record{Key: []byte(k), Value: v})
		keys = append(keys, k)
	}
	g.mu.Unlock()

	if len(recs) > 0 {
		sctx, cancel := context.WithTimeout(r.Context(), g.cfg.SinkTimeout)
		err := g.sink.Send(sctx, recs)
		cancel()
		if err != nil {
			fail(w, http.StatusServiceUnavailable, "写 Kafka 失败: "+err.Error())
			return
		}
		if g.cfg.DedupTTL > 0 {
			g.mu.Lock()
			for _, k := range keys {
				g.seen[k] = now
			}
			g.mu.Unlock()
		}
	}
	reply(w, http.StatusOK, map[string]int{"accepted": len(recs), "duplicates": len(req.Jobs) - len(recs)})
}

// takeTokens 原子地为每个 source 扣令牌；任一不足则全部不扣。调用方持锁。
func (g *Gateway) takeTokens(need map[string]float64, now time.Time) bool {
	if g.cfg.RatePerSec <= 0 {
		return true
	}
	for s := range need {
		b := g.buckets[s]
		if b == nil {
			b = &bucket{tokens: g.cfg.Burst, last: now}
			g.buckets[s] = b
		}
		b.tokens = min(g.cfg.Burst, b.tokens+now.Sub(b.last).Seconds()*g.cfg.RatePerSec)
		b.last = now
	}
	for s, n := range need {
		if g.buckets[s].tokens < n {
			return false
		}
	}
	for s, n := range need {
		g.buckets[s].tokens -= n
	}
	return true
}

// sweepSeen 每个 TTL 周期清一次过期 key，防止内存无限增长。调用方持锁。
func (g *Gateway) sweepSeen(now time.Time) {
	if g.cfg.DedupTTL <= 0 || now.Sub(g.sweep) < g.cfg.DedupTTL {
		return
	}
	g.sweep = now
	for k, t := range g.seen {
		if now.Sub(t) >= g.cfg.DedupTTL {
			delete(g.seen, k)
		}
	}
}
