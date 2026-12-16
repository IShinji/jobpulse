// Package gwclient 是 collector-go 调用 gateway-go（POST /v1/jobs）的 HTTP 客户端。
// 契约见 contracts/openapi/gateway-ingest.yaml，设计见 docs/service-boundaries.md。
//
// 弹性策略：每次尝试有独立超时；整体有总预算；只重试可安全重试的失败
// （网络错误、超时、429、502、503、504），退避为带抖动的指数退避。
// POST /v1/jobs 可重试的前提是服务端按 key 幂等：网关按 key 去重，下游按 key/内容哈希消费。
package gwclient

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math/rand/v2"
	"net/http"
	"strings"
	"time"

	"go.opentelemetry.io/otel/codes"
	"go.opentelemetry.io/otel/propagation"
	"go.opentelemetry.io/otel/trace"
)

// Job 对应 contracts/proto/jobpulse/v1/job.proto 的 Job（JSON 用 snake_case）。
type Job struct {
	Key         string `json:"key"`
	Source      string `json:"source"`
	SourceJobID string `json:"source_job_id"`
	Title       string `json:"title"`
	URL         string `json:"url,omitempty"`
}

type Config struct {
	BaseURL        string
	AttemptTimeout time.Duration // 单次尝试超时，0 = 2s
	MaxAttempts    int           // 含首次，0 = 3
	BackoffBase    time.Duration // 0 = 100ms
	BackoffMax     time.Duration // 0 = 2s
	Budget         time.Duration // 总预算（含退避等待），0 = 10s
	Tracer         trace.TracerProvider
	HTTP           *http.Client
	Backoff        func(attempt int) time.Duration // 测试可替换；默认带抖动的指数退避
}

type Result struct {
	Accepted, Duplicates, Attempts int
}

// StatusError 表示网关返回了非 2xx。
type StatusError struct{ Code int }

func (e *StatusError) Error() string { return fmt.Sprintf("gateway 返回 %d", e.Code) }

type Client struct {
	cfg  Config
	http *http.Client
	prop propagation.TraceContext
}

func New(cfg Config) *Client {
	if cfg.AttemptTimeout <= 0 {
		cfg.AttemptTimeout = 2 * time.Second
	}
	if cfg.MaxAttempts <= 0 {
		cfg.MaxAttempts = 3
	}
	if cfg.BackoffBase <= 0 {
		cfg.BackoffBase = 100 * time.Millisecond
	}
	if cfg.BackoffMax <= 0 {
		cfg.BackoffMax = 2 * time.Second
	}
	if cfg.Budget <= 0 {
		cfg.Budget = 10 * time.Second
	}
	cfg.BaseURL = strings.TrimRight(cfg.BaseURL, "/")
	c := &Client{cfg: cfg, http: cfg.HTTP}
	if c.http == nil {
		c.http = &http.Client{}
	}
	if cfg.Backoff == nil {
		c.cfg.Backoff = func(n int) time.Duration {
			// full jitter：在 [0, min(max, base·2^(n-1))] 内取随机值，避免同时重试的惊群。
			return rand.N(min(cfg.BackoffMax, cfg.BackoffBase<<(n-1)) + 1)
		}
	}
	return c
}

// PostJobs 提交一批岗位。调用方的 ctx 取消会立即终止（不再重试）。
func (c *Client) PostJobs(ctx context.Context, jobs []Job) (Result, error) {
	body, err := json.Marshal(map[string]any{"jobs": jobs})
	if err != nil {
		return Result{}, err
	}
	ctx, cancel := context.WithTimeout(ctx, c.cfg.Budget)
	defer cancel()
	tracer := c.tracer()
	ctx, span := tracer.Start(ctx, "gateway.PostJobs", trace.WithSpanKind(trace.SpanKindClient))
	defer span.End()

	var res Result
	var last error
	for attempt := 1; attempt <= c.cfg.MaxAttempts; attempt++ {
		res.Attempts = attempt
		out, retryable, err := c.once(ctx, tracer, body)
		if err == nil {
			out.Attempts = attempt
			return out, nil
		}
		last = err
		if !retryable || attempt == c.cfg.MaxAttempts || ctx.Err() != nil {
			break
		}
		wait := c.cfg.Backoff(attempt)
		select {
		case <-time.After(wait):
		case <-ctx.Done():
		}
		if ctx.Err() != nil {
			break
		}
	}
	span.RecordError(last)
	span.SetStatus(codes.Error, last.Error())
	return res, fmt.Errorf("提交失败（尝试 %d 次）: %w", res.Attempts, last)
}

func (c *Client) tracer() trace.Tracer {
	if c.cfg.Tracer == nil {
		return trace.NewNoopTracerProvider().Tracer("gwclient")
	}
	return c.cfg.Tracer.Tracer("collector-go/gwclient")
}

func (c *Client) once(ctx context.Context, tracer trace.Tracer, body []byte) (Result, bool, error) {
	actx, cancel := context.WithTimeout(ctx, c.cfg.AttemptTimeout)
	defer cancel()
	actx, span := tracer.Start(actx, "gateway.attempt", trace.WithSpanKind(trace.SpanKindClient))
	defer span.End()
	req, err := http.NewRequestWithContext(actx, http.MethodPost, c.cfg.BaseURL+"/v1/jobs", bytes.NewReader(body))
	if err != nil {
		return Result{}, false, err
	}
	req.Header.Set("Content-Type", "application/json")
	c.prop.Inject(actx, propagation.HeaderCarrier(req.Header))
	resp, err := c.http.Do(req)
	if err != nil {
		span.RecordError(err)
		// 调用方整体取消/预算耗尽不再重试；单次超时与网络错误可重试。
		return Result{}, ctx.Err() == nil, err
	}
	defer resp.Body.Close()
	data, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if resp.StatusCode/100 != 2 {
		span.SetStatus(codes.Error, resp.Status)
		return Result{}, retryableStatus(resp.StatusCode), &StatusError{Code: resp.StatusCode}
	}
	var r struct{ Accepted, Duplicates int }
	if err := json.Unmarshal(data, &r); err != nil {
		return Result{}, false, fmt.Errorf("响应无法解析: %w", err)
	}
	return Result{Accepted: r.Accepted, Duplicates: r.Duplicates}, false, nil
}

func retryableStatus(code int) bool {
	switch code {
	case http.StatusTooManyRequests, http.StatusBadGateway, http.StatusServiceUnavailable, http.StatusGatewayTimeout:
		return true
	}
	return false
}

// IsStatus 判断错误链里是否有指定状态码。
func IsStatus(err error, code int) bool {
	var se *StatusError
	return errors.As(err, &se) && se.Code == code
}
