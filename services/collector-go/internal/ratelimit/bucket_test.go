package ratelimit

import (
	"context"
	"testing"
	"time"

	"github.com/alicebob/miniredis/v2"
	"github.com/redis/go-redis/v9"
)

func TestTokenBucket(t *testing.T) {
	mr := miniredis.RunT(t)
	rdb := redis.NewClient(&redis.Options{Addr: mr.Addr()})
	now := time.Unix(1_000_000, 0)
	b := New(rdb, 2, 1) // 容量 2，每秒补 1
	b.now = func() time.Time { return now }
	ctx := context.Background()
	for i := 0; i < 2; i++ {
		ok, _, err := b.Take(ctx, "acme")
		if err != nil || !ok {
			t.Fatalf("第 %d 个令牌应可取: ok=%v err=%v", i, ok, err)
		}
	}
	ok, wait, err := b.Take(ctx, "acme")
	if err != nil || ok || wait <= 0 || wait > time.Second {
		t.Fatalf("桶空应拒绝: ok=%v wait=%v err=%v", ok, wait, err)
	}
	// 别的站点互不影响
	if ok, _, _ := b.Take(ctx, "other"); !ok {
		t.Fatal("站点之间应隔离")
	}
	now = now.Add(1100 * time.Millisecond)
	if ok, _, _ := b.Take(ctx, "acme"); !ok {
		t.Fatal("1 秒后应补回 1 个令牌")
	}
	if ok, _, _ := b.Take(ctx, "acme"); ok {
		t.Fatal("只补了 1 个")
	}
}

func TestWaitHonoursContext(t *testing.T) {
	mr := miniredis.RunT(t)
	rdb := redis.NewClient(&redis.Options{Addr: mr.Addr()})
	b := New(rdb, 1, 0.001)
	ctx := context.Background()
	if err := b.Wait(ctx, "s"); err != nil {
		t.Fatal(err)
	}
	cctx, cancel := context.WithTimeout(ctx, 50*time.Millisecond)
	defer cancel()
	if err := b.Wait(cctx, "s"); err == nil {
		t.Fatal("应因 ctx 超时返回错误")
	}
}
