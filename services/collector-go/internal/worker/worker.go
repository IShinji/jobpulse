// Package worker 处理一个“公司 × 页”任务：lease → 限流 → 抓取（429/403 退避）→ 带 fencing 写库 → 发事件。
package worker

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"time"

	"github.com/IShinji/jobpulse/services/collector-go/internal/adapter"
	"github.com/IShinji/jobpulse/services/collector-go/internal/gwclient"
	"github.com/IShinji/jobpulse/services/collector-go/internal/lease"
	"github.com/IShinji/jobpulse/services/collector-go/internal/model"
)

var (
	// ErrSkipped：lease 被别的 worker 持有（重复投递/rebalance），本次跳过。
	ErrSkipped       = errors.New("worker: 任务正由其他 worker 处理，跳过")
	ErrUnknownSource = errors.New("worker: 未知来源")
	ErrFenced        = model.ErrFenced
)

type Leaser interface {
	Acquire(ctx context.Context, key, owner string, ttl time.Duration) (lease.Lease, error)
	Heartbeat(ctx context.Context, l lease.Lease, ttl time.Duration) error
	Release(ctx context.Context, l lease.Lease) error
}

type Limiter interface {
	Wait(ctx context.Context, site string) error
}

// Store 在一个事务里校验 fencing token、幂等写入岗位，并把变更写入 outbox。返回变更条数。
type Store interface {
	ApplyPage(ctx context.Context, taskKey string, token int64, source string, p adapter.Page, now time.Time) (int, error)
}

// Flusher 把 outbox 里未发布的 JobChanged 发到 Kafka。
type Flusher interface {
	Flush(ctx context.Context) (int, error)
}

// SnapshotPublisher 把一页岗位的完整快照发到 jobpulse.job_snapshots（stream-flink 的输入）。
type SnapshotPublisher interface {
	Publish(ctx context.Context, jobs []model.Job, now time.Time) error
}

// GatewayPoster 把一页岗位同步写到 gateway-go（POST /v1/jobs）；超时/重试/traceparent 由 gwclient 负责。
type GatewayPoster interface {
	PostJobs(ctx context.Context, jobs []gwclient.Job) (gwclient.Result, error)
}

type Config struct {
	Owner    string
	LeaseTTL time.Duration
	// HeartbeatEvery 默认 LeaseTTL/3。
	HeartbeatEvery time.Duration
	MaxAttempts    int
	BaseBackoff    time.Duration
	MaxBackoff     time.Duration
}

type Worker struct {
	cfg      Config
	adapters map[string]adapter.Adapter
	leaser   Leaser
	limiter  Limiter
	store    Store
	flusher  Flusher
	snaps    SnapshotPublisher
	gateway  GatewayPoster
	sleep    func(context.Context, time.Duration) error
	now      func() time.Time
}

func New(cfg Config, adapters map[string]adapter.Adapter, l Leaser, lim Limiter, s Store, f Flusher) *Worker {
	if cfg.HeartbeatEvery == 0 {
		cfg.HeartbeatEvery = cfg.LeaseTTL / 3
	}
	if cfg.MaxAttempts < 1 {
		cfg.MaxAttempts = 1
	}
	return &Worker{cfg: cfg, adapters: adapters, leaser: l, limiter: lim, store: s, flusher: f, sleep: sleepCtx, now: time.Now}
}

// WithSnapshots 启用快照发布；不调用则不发快照。
func (w *Worker) WithSnapshots(p SnapshotPublisher) *Worker {
	w.snaps = p
	return w
}

// WithGateway 启用经 gateway-go 的同步写入；不调用则不发（默认，行为与接线前一致）。
func (w *Worker) WithGateway(g GatewayPoster) *Worker {
	w.gateway = g
	return w
}

func toGatewayJobs(jobs []model.Job) []gwclient.Job {
	out := make([]gwclient.Job, len(jobs))
	for i, j := range jobs {
		out[i] = gwclient.Job{Key: j.Key(), Source: j.Source, SourceJobID: j.SourceJobID, Title: j.Title, URL: j.URL}
	}
	return out
}

func sleepCtx(ctx context.Context, d time.Duration) error {
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-t.C:
		return nil
	}
}

func (w *Worker) backoff(attempt int, err error) time.Duration {
	d := w.cfg.BaseBackoff << attempt
	var te *adapter.ThrottledError
	if errors.As(err, &te) && te.RetryAfter > d {
		d = te.RetryAfter
	}
	if w.cfg.MaxBackoff > 0 && d > w.cfg.MaxBackoff {
		d = w.cfg.MaxBackoff
	}
	return d
}

func (w *Worker) fetch(ctx context.Context, a adapter.Adapter, page int) (adapter.Page, error) {
	var lastErr error
	for attempt := 0; attempt < w.cfg.MaxAttempts; attempt++ {
		if attempt > 0 {
			if err := w.sleep(ctx, w.backoff(attempt-1, lastErr)); err != nil {
				return adapter.Page{}, err
			}
		}
		if err := w.limiter.Wait(ctx, a.Source()); err != nil {
			return adapter.Page{}, err
		}
		p, err := a.FetchPage(ctx, page)
		if err == nil {
			return p, nil
		}
		lastErr = err
		var te *adapter.ThrottledError
		if !errors.As(err, &te) {
			return adapter.Page{}, err
		}
		slog.Warn("被限流，退避", "source", a.Source(), "status", te.Status, "attempt", attempt+1)
	}
	return adapter.Page{}, lastErr
}

// Process 处理一个任务。返回 ErrSkipped / ErrUnknownSource / ErrFenced 时调用方应提交 offset 继续。
func (w *Worker) Process(ctx context.Context, t model.Task) error {
	a, ok := w.adapters[t.Source]
	if !ok {
		return fmt.Errorf("%w: %s", ErrUnknownSource, t.Source)
	}
	l, err := w.leaser.Acquire(ctx, t.Key(), w.cfg.Owner, w.cfg.LeaseTTL)
	if errors.Is(err, lease.ErrHeld) {
		return ErrSkipped
	}
	if err != nil {
		return err
	}
	defer func() {
		if err := w.leaser.Release(context.WithoutCancel(ctx), l); err != nil {
			slog.Warn("释放 lease 失败（可能已被接管）", "task", t.Key(), "err", err)
		}
	}()

	// 心跳：续期失败（lease 丢失）就取消本次工作；fencing 兜底防止取消前的写入。
	wctx, cancel := context.WithCancel(ctx)
	defer cancel()
	go func() {
		tk := time.NewTicker(w.cfg.HeartbeatEvery)
		defer tk.Stop()
		for {
			select {
			case <-wctx.Done():
				return
			case <-tk.C:
				if err := w.leaser.Heartbeat(wctx, l, w.cfg.LeaseTTL); errors.Is(err, lease.ErrLost) {
					slog.Warn("lease 丢失，放弃任务", "task", t.Key())
					cancel()
					return
				}
			}
		}
	}()

	p, err := w.fetch(wctx, a, t.Page)
	if err != nil {
		return err
	}
	now := w.now()
	n, err := w.store.ApplyPage(wctx, t.Key(), l.Token, t.Source, p, now)
	if err != nil {
		return err
	}
	// 只在写库成功（fencing 通过）后发快照；失败不重试抓取，下一轮调度会再发一次完整快照。
	if w.snaps != nil && len(p.Jobs) > 0 {
		if err := w.snaps.Publish(ctx, p.Jobs, now); err != nil {
			slog.Warn("发布岗位快照失败，等下一轮抓取补发", "task", t.Key(), "err", err)
		}
	}
	// 网关是附加的同步写入路径：失败（含重试耗尽）只告警，不让任务失败；Kafka 路径不受影响。
	if w.gateway != nil && len(p.Jobs) > 0 {
		if res, err := w.gateway.PostJobs(ctx, toGatewayJobs(p.Jobs)); err != nil {
			slog.Warn("写入 gateway 失败，下一轮抓取会再发", "task", t.Key(), "err", err)
		} else {
			slog.Info("已写入 gateway", "task", t.Key(), "accepted", res.Accepted, "duplicates", res.Duplicates, "attempts", res.Attempts)
		}
	}
	slog.Info("任务完成", "task", t.Key(), "token", l.Token, "jobs", len(p.Jobs), "changes", n)
	if _, err := w.flusher.Flush(ctx); err != nil {
		// 已写入 outbox，下次 Flush 会补发，不影响任务结果。
		slog.Warn("发布 JobChanged 失败，留待下次补发", "err", err)
	}
	return nil
}
