// scheduler 把“公司 × 页”任务写入 Kafka。SCHEDULE_INTERVAL 为空时只跑一轮。
package main

import (
	"context"
	"fmt"
	"log/slog"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/IShinji/jobpulse/services/collector-go/internal/config"
	"github.com/IShinji/jobpulse/services/collector-go/internal/kafkax"
	"github.com/IShinji/jobpulse/services/collector-go/internal/scheduler"
)

func main() {
	if err := run(); err != nil {
		slog.Error("scheduler 退出", "err", err)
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
	prod, err := kafkax.NewProducer(config.Get("KAFKA_BROKERS", "127.0.0.1:19092"))
	if err != nil {
		return err
	}
	defer prod.Close()
	topic := config.Get("TASKS_TOPIC", "collector.tasks")
	interval := config.Duration("SCHEDULE_INTERVAL", 0)
	for {
		runID := fmt.Sprintf("run-%d", time.Now().Unix())
		n, err := scheduler.Schedule(ctx, prod, topic, runID, ads)
		if err != nil {
			return err
		}
		slog.Info("已下发任务", "run", runID, "tasks", n)
		if interval == 0 {
			return nil
		}
		select {
		case <-ctx.Done():
			return nil
		case <-time.After(interval):
		}
	}
}
