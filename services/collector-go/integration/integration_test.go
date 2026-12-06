//go:build integration

// 集成测试：需要 `make up` 起的 compose（Postgres 15432 / Redis 16379 / Kafka 19092）。
// 运行：go test -tags integration ./integration/...
package integration

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
	"github.com/redis/go-redis/v9"
	"github.com/twmb/franz-go/pkg/kgo"
	"google.golang.org/protobuf/proto"

	jobpulsev1 "github.com/IShinji/jobpulse/services/collector-go/gen/jobpulse/v1"
	"github.com/IShinji/jobpulse/services/collector-go/internal/adapter"
	"github.com/IShinji/jobpulse/services/collector-go/internal/events"
	"github.com/IShinji/jobpulse/services/collector-go/internal/kafkax"
	"github.com/IShinji/jobpulse/services/collector-go/internal/lease"
	"github.com/IShinji/jobpulse/services/collector-go/internal/model"
	"github.com/IShinji/jobpulse/services/collector-go/internal/ratelimit"
	"github.com/IShinji/jobpulse/services/collector-go/internal/scheduler"
	"github.com/IShinji/jobpulse/services/collector-go/internal/store"
	"github.com/IShinji/jobpulse/services/collector-go/internal/worker"
)

func env(k, d string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return d
}

var (
	pgAdmin   = env("TEST_PG_URL", "postgres://jobpulse:jobpulse-dev@127.0.0.1:15432/jobpulse?sslmode=disable")
	redisAddr = env("TEST_REDIS_ADDR", "127.0.0.1:16379")
	kafkaAddr = env("TEST_KAFKA_ADDR", "127.0.0.1:19092")
)

// newDB 为每个测试建一个独立数据库并跑 migrations/。
func newDB(t *testing.T) *pgxpool.Pool {
	t.Helper()
	ctx := context.Background()
	admin, err := pgxpool.New(ctx, pgAdmin)
	if err != nil {
		t.Fatal(err)
	}
	name := fmt.Sprintf("collector_test_%d", time.Now().UnixNano())
	if _, err := admin.Exec(ctx, "CREATE DATABASE "+name); err != nil {
		t.Fatal(err)
	}
	cfg, _ := pgxpool.ParseConfig(pgAdmin)
	cfg.ConnConfig.Database = name
	pool, err := pgxpool.NewWithConfig(ctx, cfg)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		pool.Close()
		admin.Exec(ctx, "DROP DATABASE IF EXISTS "+name+" WITH (FORCE)")
		admin.Close()
	})
	files, _ := filepath.Glob("../../../migrations/*.sql")
	sort.Strings(files)
	if len(files) < 2 {
		t.Fatalf("migrations 不全: %v", files)
	}
	for _, f := range files {
		b, err := os.ReadFile(f)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := pool.Exec(ctx, string(b)); err != nil {
			t.Fatalf("%s: %v", f, err)
		}
	}
	return pool
}

func newRedis(t *testing.T) *redis.Client {
	rdb := redis.NewClient(&redis.Options{Addr: redisAddr})
	t.Cleanup(func() { rdb.Close() })
	return rdb
}

type staticAdapter struct {
	src     string
	jobs    func() []model.Job
	block   chan struct{} // 非 nil 时 FetchPage 等它关闭，模拟 worker 卡住（GC 停顿/网络挂起）
	entered chan struct{}
}

func (s *staticAdapter) Source() string { return s.src }
func (s *staticAdapter) Pages() int     { return 1 }
func (s *staticAdapter) FetchPage(ctx context.Context, page int) (adapter.Page, error) {
	if s.entered != nil {
		close(s.entered)
	}
	if s.block != nil {
		<-s.block
	}
	return adapter.Page{Complete: true, Jobs: s.jobs()}, nil
}

func job(id, title string) model.Job {
	return model.Job{Source: "acme", SourceJobID: id, Title: title, URL: "https://jobs.example.org/" + id}
}

type noopFlusher struct{}

func (noopFlusher) Flush(context.Context) (int, error) { return 0, nil }

func count(t *testing.T, db *pgxpool.Pool, q string, args ...any) int {
	var n int
	if err := db.QueryRow(context.Background(), q, args...).Scan(&n); err != nil {
		t.Fatal(err)
	}
	return n
}

// lease 过期后任务被另一个 worker 接管；老 worker 醒来后的写入被 fencing token 拒绝。
func TestLeaseTakeoverWithFencing(t *testing.T) {
	ctx := context.Background()
	db := newDB(t)
	rdb := newRedis(t)
	leases := lease.New(rdb)
	lim := ratelimit.New(rdb, 100, 100)
	st := store.New(db)
	src := fmt.Sprintf("acme%d", time.Now().UnixNano())
	task := model.Task{Source: src, Page: 1, RunID: "r"}

	mk := func(title string) []model.Job { j := job("1", title); j.Source = src; return []model.Job{j} }
	slow := &staticAdapter{src: src, jobs: func() []model.Job { return mk("stale-from-A") },
		block: make(chan struct{}), entered: make(chan struct{})}
	fast := &staticAdapter{src: src, jobs: func() []model.Job { return mk("fresh-from-B") }}

	ttl := 800 * time.Millisecond
	// A 的心跳间隔远大于 TTL，模拟 A 卡住、心跳停了
	wa := worker.New(worker.Config{Owner: "worker-a", LeaseTTL: ttl, HeartbeatEvery: time.Hour, MaxAttempts: 1},
		map[string]adapter.Adapter{src: slow}, leases, lim, st, noopFlusher{})
	wb := worker.New(worker.Config{Owner: "worker-b", LeaseTTL: ttl, MaxAttempts: 1},
		map[string]adapter.Adapter{src: fast}, leases, lim, st, noopFlusher{})

	errA := make(chan error, 1)
	go func() { errA <- wa.Process(ctx, task) }()
	<-slow.entered

	// lease 还在时 B 只能跳过
	if err := wb.Process(ctx, task); !errors.Is(err, worker.ErrSkipped) {
		t.Fatalf("lease 未过期时 B 应跳过, got %v", err)
	}
	time.Sleep(ttl + 300*time.Millisecond)
	if err := wb.Process(ctx, task); err != nil {
		t.Fatalf("lease 过期后 B 应接管成功: %v", err)
	}
	close(slow.block) // A 醒来
	if err := <-errA; !errors.Is(err, worker.ErrFenced) {
		t.Fatalf("A 的过期写入应被 fencing 拒绝, got %v", err)
	}
	var title string
	db.QueryRow(ctx, "SELECT title FROM jobs WHERE key=$1", src+":1").Scan(&title)
	if title != "fresh-from-B" {
		t.Fatalf("库里应保留 B 的写入, got %q", title)
	}
	if n := count(t, db, "SELECT count(*) FROM job_events"); n != 1 {
		t.Fatalf("只应有 B 的 1 条 CREATED 事件, got %d", n)
	}
}

// 同一任务被重复投递（rebalance/重试）：写库与 JobChanged 都只生效一次；内容变化/下线能被识别。
func TestDuplicateConsumeIsIdempotentEndToEnd(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	db := newDB(t)
	rdb := newRedis(t)
	suffix := time.Now().UnixNano()
	tasksTopic := fmt.Sprintf("test.collector.tasks.%d", suffix)
	eventsTopic := fmt.Sprintf("test.job_changed.%d", suffix)
	src := fmt.Sprintf("acme%d", suffix)

	prod, err := kafkax.NewProducer(kafkaAddr)
	if err != nil {
		t.Fatal(err)
	}
	defer prod.Close()

	var mu sync.Mutex
	listing := []model.Job{job("1", "SWE"), job("2", "SRE")}
	ad := &staticAdapter{src: src, jobs: func() []model.Job {
		mu.Lock()
		defer mu.Unlock()
		out := make([]model.Job, len(listing))
		for i, j := range listing {
			j.Source = src
			out[i] = j
		}
		return out
	}}
	st := store.New(db)
	w := worker.New(worker.Config{Owner: "w1", LeaseTTL: 5 * time.Second, MaxAttempts: 1},
		map[string]adapter.Adapter{src: ad}, lease.New(rdb), ratelimit.New(rdb, 100, 100), st,
		events.NewOutbox(db, prod, eventsTopic))

	cl, err := kgo.NewClient(kgo.SeedBrokers(kafkaAddr), kgo.ConsumerGroup(fmt.Sprintf("test-workers-%d", suffix)),
		kgo.ConsumeTopics(tasksTopic), kgo.DisableAutoCommit(), kgo.ConsumeResetOffset(kgo.NewOffset().AtStart()),
		kgo.AllowAutoTopicCreation())
	if err != nil {
		t.Fatal(err)
	}
	defer cl.Close()
	var processed atomic.Int32
	cctx, stop := context.WithCancel(ctx)
	done := make(chan struct{})
	go func() {
		defer close(done)
		kafkax.Consume(cctx, cl, w, func() { processed.Add(1) })
	}()
	waitFor := func(n int32) {
		for processed.Load() < n {
			if ctx.Err() != nil {
				t.Fatalf("超时：只处理了 %d 条", processed.Load())
			}
			time.Sleep(50 * time.Millisecond)
		}
	}

	ads := []adapter.Adapter{ad}
	// 同一任务投递两次
	for i := 0; i < 2; i++ {
		if _, err := scheduler.Schedule(ctx, prod, tasksTopic, "run-1", ads); err != nil {
			t.Fatal(err)
		}
	}
	waitFor(2)
	if n := count(t, db, "SELECT count(*) FROM jobs WHERE source=$1", src); n != 2 {
		t.Fatalf("jobs=%d", n)
	}
	if n := count(t, db, "SELECT count(*) FROM job_events"); n != 2 {
		t.Fatalf("重复消费不应产生新事件: events=%d", n)
	}

	// 修改 1、下线 2 → 1 条 UPDATED + 1 条 REMOVED；再重复投递一次不再新增
	mu.Lock()
	listing = []model.Job{job("1", "Senior SWE")}
	mu.Unlock()
	for i := 0; i < 2; i++ {
		scheduler.Schedule(ctx, prod, tasksTopic, "run-2", ads)
	}
	waitFor(4)
	stop()
	<-done
	if n := count(t, db, "SELECT count(*) FROM job_events"); n != 4 {
		t.Fatalf("events=%d", n)
	}
	if n := count(t, db, "SELECT count(*) FROM jobs WHERE source=$1 AND online", src); n != 1 {
		t.Fatalf("online=%d", n)
	}
	if n := count(t, db, "SELECT count(*) FROM job_events WHERE published_at IS NULL"); n != 0 {
		t.Fatalf("outbox 未发完: %d", n)
	}

	// Kafka 上恰好 4 条 JobChanged：CREATED×2、UPDATED(title)、REMOVED
	rc, _ := kgo.NewClient(kgo.SeedBrokers(kafkaAddr), kgo.ConsumeTopics(eventsTopic),
		kgo.ConsumeResetOffset(kgo.NewOffset().AtStart()))
	defer rc.Close()
	types := map[jobpulsev1.JobChangeType]int{}
	got := 0
	rctx, rcancel := context.WithTimeout(ctx, 15*time.Second)
	defer rcancel()
	for got < 4 && rctx.Err() == nil {
		rc.PollFetches(rctx).EachRecord(func(r *kgo.Record) {
			var ev jobpulsev1.JobChanged
			if err := proto.Unmarshal(r.Value, &ev); err != nil {
				t.Errorf("坏事件: %v", err)
			}
			if string(r.Key) != ev.JobKey || ev.EventId == "" {
				t.Errorf("key/event_id 不对: %+v", &ev)
			}
			if ev.ChangeType == jobpulsev1.JobChangeType_JOB_CHANGE_TYPE_UPDATED &&
				(len(ev.ChangedFields) != 1 || ev.ChangedFields[0] != "title" || ev.Job.GetTitle() != "Senior SWE") {
				t.Errorf("UPDATED 事件不对: %+v", &ev)
			}
			types[ev.ChangeType]++
			got++
		})
	}
	if types[jobpulsev1.JobChangeType_JOB_CHANGE_TYPE_CREATED] != 2 ||
		types[jobpulsev1.JobChangeType_JOB_CHANGE_TYPE_UPDATED] != 1 ||
		types[jobpulsev1.JobChangeType_JOB_CHANGE_TYPE_REMOVED] != 1 {
		t.Fatalf("事件分布不对: %v", types)
	}
}

// consumer group 横向扩展：同组两个 worker 分摊 3 个分区，互不重叠。
func TestConsumerGroupSpreadsPartitions(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	suffix := time.Now().UnixNano()
	topic := fmt.Sprintf("test.collector.scale.%d", suffix)
	group := fmt.Sprintf("test-scale-%d", suffix)
	prod, err := kafkax.NewProducer(kafkaAddr)
	if err != nil {
		t.Fatal(err)
	}
	defer prod.Close()
	if err := prod.Send(ctx, topic, []byte("k"), []byte("v")); err != nil { // 触发建 topic（默认 3 分区）
		t.Fatal(err)
	}
	var mu sync.Mutex
	owned := map[string]map[int32]bool{"a": {}, "b": {}}
	run := func(name string) *kgo.Client {
		cl, err := kgo.NewClient(kgo.SeedBrokers(kafkaAddr), kgo.ConsumerGroup(group), kgo.ConsumeTopics(topic),
			kgo.OnPartitionsAssigned(func(_ context.Context, _ *kgo.Client, m map[string][]int32) {
				mu.Lock()
				for _, p := range m[topic] {
					owned[name][p] = true
				}
				mu.Unlock()
			}),
			kgo.OnPartitionsRevoked(func(_ context.Context, _ *kgo.Client, m map[string][]int32) {
				mu.Lock()
				for _, p := range m[topic] {
					delete(owned[name], p)
				}
				mu.Unlock()
			}))
		if err != nil {
			t.Fatal(err)
		}
		go func() {
			for !cl.PollFetches(ctx).IsClientClosed() && ctx.Err() == nil {
			}
		}()
		return cl
	}
	a, b := run("a"), run("b")
	defer a.Close()
	defer b.Close()
	ok := func() bool {
		mu.Lock()
		defer mu.Unlock()
		if len(owned["a"]) == 0 || len(owned["b"]) == 0 || len(owned["a"])+len(owned["b"]) != 3 {
			return false
		}
		for p := range owned["a"] {
			if owned["b"][p] {
				return false
			}
		}
		return true
	}
	for !ok() {
		if ctx.Err() != nil {
			mu.Lock()
			defer mu.Unlock()
			t.Fatalf("两个成员未能分摊分区: %v", owned)
		}
		time.Sleep(100 * time.Millisecond)
	}
	t.Logf("分区分配: %v", owned)
}
