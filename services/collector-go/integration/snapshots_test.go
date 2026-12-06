//go:build integration

package integration

import (
	"context"
	"fmt"
	"testing"
	"time"

	"github.com/twmb/franz-go/pkg/kgo"
	"google.golang.org/protobuf/proto"

	jobpulsev1 "github.com/IShinji/jobpulse/services/collector-go/gen/jobpulse/v1"
	"github.com/IShinji/jobpulse/services/collector-go/internal/adapter"
	"github.com/IShinji/jobpulse/services/collector-go/internal/events"
	"github.com/IShinji/jobpulse/services/collector-go/internal/kafkax"
	"github.com/IShinji/jobpulse/services/collector-go/internal/lease"
	"github.com/IShinji/jobpulse/services/collector-go/internal/model"
	"github.com/IShinji/jobpulse/services/collector-go/internal/ratelimit"
	"github.com/IShinji/jobpulse/services/collector-go/internal/store"
	"github.com/IShinji/jobpulse/services/collector-go/internal/worker"
)

// worker 抓取后经真实 Kafka 发布 Job 快照：消费端拿到的字节能按契约 jobpulse.v1.Job 解析
// （与 stream-flink JobDeserializer 的 Job.parseFrom 相同），键 = job key，last_seen_at 为抓取时间。
// 未变化的岗位第二轮也要再发一次（Flink 靠它推进事件时间、判定下线）。
func TestWorkerPublishesJobSnapshotsToKafka(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	db := newDB(t)
	rdb := newRedis(t)
	suffix := time.Now().UnixNano()
	snapTopic := fmt.Sprintf("test.job_snapshots.%d", suffix)
	src := fmt.Sprintf("acme%d", suffix)

	prod, err := kafkax.NewProducer(kafkaAddr)
	if err != nil {
		t.Fatal(err)
	}
	defer prod.Close()
	ad := &staticAdapter{src: src, jobs: func() []model.Job {
		a, b := job("1", "SWE"), job("2", "SRE")
		a.Source, b.Source = src, src
		return []model.Job{a, b}
	}}
	w := worker.New(worker.Config{Owner: "w1", LeaseTTL: 5 * time.Second, MaxAttempts: 1},
		map[string]adapter.Adapter{src: ad}, lease.New(rdb), ratelimit.New(rdb, 100, 100), store.New(db), noopFlusher{}).
		WithSnapshots(events.NewSnapshots(prod, snapTopic))

	start := time.Now().Add(-time.Second)
	for i := 0; i < 2; i++ {
		if err := w.Process(ctx, model.Task{Source: src, Page: 1}); err != nil {
			t.Fatal(err)
		}
	}

	rc, err := kgo.NewClient(kgo.SeedBrokers(kafkaAddr), kgo.ConsumeTopics(snapTopic),
		kgo.ConsumeResetOffset(kgo.NewOffset().AtStart()))
	if err != nil {
		t.Fatal(err)
	}
	defer rc.Close()
	perKey := map[string]int{}
	got := 0
	rctx, rcancel := context.WithTimeout(ctx, 20*time.Second)
	defer rcancel()
	for got < 4 && rctx.Err() == nil {
		rc.PollFetches(rctx).EachRecord(func(r *kgo.Record) {
			var j jobpulsev1.Job
			if err := proto.Unmarshal(r.Value, &j); err != nil {
				t.Errorf("快照无法按契约解析: %v", err)
				return
			}
			if string(r.Key) != j.GetKey() || !j.GetOnline() || j.GetLastSeenAt().AsTime().Before(start) || j.GetUrl() == "" {
				t.Errorf("快照内容不对: key=%s %v", r.Key, &j)
			}
			perKey[j.GetKey()]++
			got++
		})
	}
	if got != 4 || perKey[src+":1"] != 2 || perKey[src+":2"] != 2 {
		t.Fatalf("两轮抓取应各发 2 条快照: got=%d perKey=%v", got, perKey)
	}
}
