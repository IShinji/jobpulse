//go:build integration

// 集成测试：需要 compose 里的 Kafka（KAFKA_BROKERS，默认 localhost:19092）。
package integration

import (
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/twmb/franz-go/pkg/kgo"

	"github.com/IShinji/jobpulse/services/gateway-go/gw"
)

func TestWritesToKafka(t *testing.T) {
	brokers := os.Getenv("KAFKA_BROKERS")
	if brokers == "" {
		brokers = "localhost:19092"
	}
	topic := fmt.Sprintf("gateway-go-it-%d", time.Now().UnixNano())
	sink, err := gw.NewKafkaSink(topic, brokers)
	if err != nil {
		t.Fatal(err)
	}
	defer sink.Close()
	srv := httptest.NewServer(gw.New(gw.Config{MaxBatch: 10, DedupTTL: time.Minute}, sink))
	defer srv.Close()
	body := `{"jobs":[{"key":"acme:1","source":"acme","source_job_id":"1","title":"E"},{"key":"acme:1","source":"acme","source_job_id":"1","title":"E"},{"key":"acme:2","source":"acme","source_job_id":"2","title":"F"}]}`
	resp, err := http.Post(srv.URL+"/v1/jobs", "application/json", strings.NewReader(body))
	if err != nil || resp.StatusCode != 200 {
		t.Fatalf("resp=%v err=%v", resp, err)
	}
	cl, _ := kgo.NewClient(kgo.SeedBrokers(brokers), kgo.ConsumeTopics(topic), kgo.ConsumeResetOffset(kgo.NewOffset().AtStart()))
	defer cl.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Second)
	defer cancel()
	got := map[string]bool{}
	for len(got) < 2 && ctx.Err() == nil {
		cl.PollFetches(ctx).EachRecord(func(r *kgo.Record) { got[string(r.Key)] = true })
	}
	if !got["acme:1"] || !got["acme:2"] || len(got) != 2 {
		t.Fatalf("got=%v", got)
	}
}
