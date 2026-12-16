// gateway-go：ingestion 网关（Go 对照版）。环境变量见 README.md。
package main

import (
	"log/slog"
	"net/http"
	"os"
	"strconv"
	"strings"
	"time"

	sdktrace "go.opentelemetry.io/otel/sdk/trace"

	"github.com/IShinji/jobpulse/services/gateway-go/gw"
)

func env(k, d string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return d
}

func num(k string, d float64) float64 {
	v, err := strconv.ParseFloat(env(k, ""), 64)
	if err != nil {
		return d
	}
	return v
}

func main() {
	cfg := gw.Config{
		MaxBatch:    int(num("MAX_BATCH", 500)),
		DedupTTL:    time.Duration(num("DEDUP_TTL_SECS", 60) * float64(time.Second)),
		RatePerSec:  num("RATE_PER_SEC", 0),
		Burst:       num("RATE_BURST", 1000),
		SinkTimeout: time.Duration(num("SINK_TIMEOUT_MS", 5000) * float64(time.Millisecond)),
	}
	var sink gw.Sink = gw.NullSink{}
	if env("SINK", "kafka") == "kafka" {
		k, err := gw.NewKafkaSink(env("TOPIC", "jobs.ingest"), strings.Split(env("KAFKA_BROKERS", "localhost:19092"), ",")...)
		if err != nil {
			slog.Error("连接 Kafka 失败", "err", err)
			os.Exit(1)
		}
		defer k.Close()
		sink = k
	}
	addr := env("ADDR", "127.0.0.1:8080")
	slog.Info("gateway-go 启动", "addr", addr)
	if err := http.ListenAndServe(addr, gw.WithTracing(gw.New(cfg, sink), sdktrace.NewTracerProvider(), slog.New(slog.NewJSONHandler(os.Stderr, nil)))); err != nil {
		slog.Error("退出", "err", err)
		os.Exit(1)
	}
}
