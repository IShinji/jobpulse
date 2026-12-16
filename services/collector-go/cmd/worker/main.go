// worker 以 consumer group 方式消费任务；多开几个进程即可横向扩展。
package main

import (
	"context"
	"log/slog"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/redis/go-redis/v9"
	"github.com/twmb/franz-go/pkg/kgo"

	"github.com/IShinji/jobpulse/services/collector-go/internal/adapter"
	"github.com/IShinji/jobpulse/services/collector-go/internal/config"
	"github.com/IShinji/jobpulse/services/collector-go/internal/events"
	"github.com/IShinji/jobpulse/services/collector-go/internal/gwclient"
	"github.com/IShinji/jobpulse/services/collector-go/internal/kafkax"
	"github.com/IShinji/jobpulse/services/collector-go/internal/lease"
	"github.com/IShinji/jobpulse/services/collector-go/internal/ratelimit"
	"github.com/IShinji/jobpulse/services/collector-go/internal/store"
	"github.com/IShinji/jobpulse/services/collector-go/internal/telemetry"
	"github.com/IShinji/jobpulse/services/collector-go/internal/worker"
)

func main() {
	if err := run(); err != nil {
		slog.Error("worker 退出", "err", err)
		os.Exit(1)
	}
}

func run() error {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	ads, err := config.Adapters()
	if err != nil {
		return err
	}
	byName := map[string]adapter.Adapter{}
	for _, a := range ads {
		byName[a.Source()] = a
	}
	db, err := pgxpool.New(ctx, config.Get("PG_URL", "postgres://jobpulse:jobpulse-dev@127.0.0.1:15432/jobpulse?sslmode=disable"))
	if err != nil {
		return err
	}
	defer db.Close()
	rdb := redis.NewClient(&redis.Options{Addr: config.Get("REDIS_ADDR", "127.0.0.1:16379")})
	defer rdb.Close()
	brokers := config.Get("KAFKA_BROKERS", "127.0.0.1:19092")
	prod, err := kafkax.NewProducer(brokers)
	if err != nil {
		return err
	}
	defer prod.Close()
	// OTEL_EXPORTER_OTLP_ENDPOINT 为空（默认）= 不导出；设置后批量导出 span，退出时 flush。
	tp, shutdownTrace, err := telemetry.Setup(ctx, config.Get("OTEL_EXPORTER_OTLP_ENDPOINT", ""))
	if err != nil {
		return err
	}
	defer func() {
		fctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		if err := shutdownTrace(fctx); err != nil {
			slog.Warn("trace 导出 flush 失败", "err", err)
		}
	}()
	host, _ := os.Hostname()
	owner := config.Get("WORKER_ID", host+"-"+time.Now().Format("150405"))
	w := worker.New(worker.Config{
		Owner:       owner,
		LeaseTTL:    config.Duration("LEASE_TTL", 30*time.Second),
		MaxAttempts: 5,
		BaseBackoff: config.Duration("BACKOFF_BASE", 2*time.Second),
		MaxBackoff:  config.Duration("BACKOFF_MAX", 2*time.Minute),
	}, byName, lease.New(rdb),
		ratelimit.New(rdb, config.Float("RATE_CAPACITY", 2), config.Float("RATE_PER_SEC", 0.5)),
		store.New(db), events.NewOutbox(db, prod, config.Get("EVENTS_TOPIC", "jobpulse.job_changed"))).
		WithSnapshots(events.NewSnapshots(prod, config.Get("SNAPSHOTS_TOPIC", "jobpulse.job_snapshots")))
	// GATEWAY_URL 为空（默认）= 不经网关，行为与接线前完全一致；设置后才启用 gwclient。
	if gw := config.Get("GATEWAY_URL", ""); gw != "" {
		w.WithGateway(gwclient.New(gwclient.Config{
			BaseURL:        gw,
			AttemptTimeout: config.Duration("GATEWAY_ATTEMPT_TIMEOUT", 2*time.Second),
			Budget:         config.Duration("GATEWAY_BUDGET", 10*time.Second),
			MaxAttempts:    int(config.Float("GATEWAY_MAX_ATTEMPTS", 3)),
			Tracer:         tp,
		}))
		slog.Info("已启用 gateway 写入", "url", gw)
	}
	cl, err := kgo.NewClient(kgo.SeedBrokers(brokers),
		kgo.ConsumerGroup(config.Get("CONSUMER_GROUP", "collector-workers")),
		kgo.ConsumeTopics(config.Get("TASKS_TOPIC", "collector.tasks")),
		kgo.DisableAutoCommit(), kgo.AllowAutoTopicCreation())
	if err != nil {
		return err
	}
	defer cl.Close()
	slog.Info("worker 启动", "owner", owner, "sources", len(byName))
	kafkax.Consume(ctx, cl, w, nil)
	return nil
}
