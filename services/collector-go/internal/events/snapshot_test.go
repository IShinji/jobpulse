package events

import (
	"bytes"
	"context"
	"flag"
	"os"
	"testing"
	"time"

	"google.golang.org/protobuf/proto"

	jobpulsev1 "github.com/IShinji/jobpulse/services/collector-go/gen/jobpulse/v1"
	"github.com/IShinji/jobpulse/services/collector-go/internal/model"
)

var update = flag.Bool("update", false, "重写 testdata 下的 golden 文件")

type rec struct {
	topic      string
	key, value []byte
}

type fakeSender struct{ recs []rec }

func (f *fakeSender) Send(ctx context.Context, topic string, key, value []byte) error {
	f.recs = append(f.recs, rec{topic, key, value})
	return nil
}

func sampleJob() model.Job {
	pub := time.Date(2026, 11, 30, 8, 0, 0, 0, time.UTC)
	return model.Job{Source: "acme", SourceJobID: "42", Code: "A42", Title: "Backend Engineer",
		Cities: []string{"Seattle", "Remote"}, State: "WA", Country: "US", Category: "Engineering",
		RecruitType: "full-time", Description: "Build things", Requirement: "Go", URL: "https://example.org/jobs/42",
		PublishedAt: &pub}
}

var snapNow = time.Date(2026, 12, 6, 12, 0, 0, 0, time.UTC)

func TestSnapshotsPublishOneProtobufJobPerRecordKeyedByJobKey(t *testing.T) {
	s := &fakeSender{}
	other := sampleJob()
	other.SourceJobID = "43"
	if err := NewSnapshots(s, "jobpulse.job_snapshots").Publish(context.Background(), []model.Job{sampleJob(), other}, snapNow); err != nil {
		t.Fatal(err)
	}
	if len(s.recs) != 2 {
		t.Fatalf("应每个岗位一条消息, got %d", len(s.recs))
	}
	r := s.recs[0]
	if r.topic != "jobpulse.job_snapshots" || string(r.key) != "acme:42" || string(s.recs[1].key) != "acme:43" {
		t.Fatalf("topic/key 不对: %s %s", r.topic, r.key)
	}
	var j jobpulsev1.Job
	if err := proto.Unmarshal(r.value, &j); err != nil {
		t.Fatal(err)
	}
	// stream-flink 以 last_seen_at 作事件时间、按 key 分组、用 online 判上线（JobChangeJob.java:34/64，JobChangeDetector.java:101）。
	if j.GetKey() != "acme:42" || !j.GetOnline() || !j.GetLastSeenAt().AsTime().Equal(snapNow) ||
		j.GetTitle() != "Backend Engineer" || len(j.GetCities()) != 2 || j.GetUrl() != "https://example.org/jobs/42" {
		t.Fatalf("快照内容不对: %v", &j)
	}
}

// golden 文件同时被 stream-flink 的 SnapshotContractTest 用 Job.parseFrom 解析，保证两端字节格式一致。
func TestSnapshotMatchesGolden(t *testing.T) {
	s := &fakeSender{}
	if err := NewSnapshots(s, "t").Publish(context.Background(), []model.Job{sampleJob()}, snapNow); err != nil {
		t.Fatal(err)
	}
	const golden = "testdata/job_snapshot.golden.bin"
	if *update {
		if err := os.WriteFile(golden, s.recs[0].value, 0o644); err != nil {
			t.Fatal(err)
		}
	}
	want, err := os.ReadFile(golden)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(want, s.recs[0].value) {
		t.Fatal("快照字节与 golden 不一致；确认契约变更后用 -update 重写并同步跑 stream-flink 测试")
	}
}
