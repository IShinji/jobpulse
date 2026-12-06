package lease

import (
	"context"
	"errors"
	"testing"
	"time"

	"github.com/alicebob/miniredis/v2"
	"github.com/redis/go-redis/v9"
)

func TestLeaseExclusiveExpiryAndFencing(t *testing.T) {
	mr := miniredis.RunT(t)
	m := New(redis.NewClient(&redis.Options{Addr: mr.Addr()}))
	ctx := context.Background()

	a, err := m.Acquire(ctx, "acme:page:1", "worker-a", 2*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := m.Acquire(ctx, "acme:page:1", "worker-b", 2*time.Second); !errors.Is(err, ErrHeld) {
		t.Fatalf("lease 被占时应 ErrHeld, got %v", err)
	}
	// 心跳续期后不过期
	mr.FastForward(1500 * time.Millisecond)
	if err := m.Heartbeat(ctx, a, 2*time.Second); err != nil {
		t.Fatal(err)
	}
	mr.FastForward(1500 * time.Millisecond)
	if _, err := m.Acquire(ctx, "acme:page:1", "worker-b", 2*time.Second); !errors.Is(err, ErrHeld) {
		t.Fatal("续期后仍应被占")
	}
	// A 停止心跳，过期后 B 接管，fencing token 单调递增
	mr.FastForward(3 * time.Second)
	b, err := m.Acquire(ctx, "acme:page:1", "worker-b", 2*time.Second)
	if err != nil {
		t.Fatal(err)
	}
	if b.Token <= a.Token {
		t.Fatalf("token 必须递增: a=%d b=%d", a.Token, b.Token)
	}
	// 老持有者心跳/释放都失败，且不会删掉 B 的 lease
	if err := m.Heartbeat(ctx, a, time.Second); !errors.Is(err, ErrLost) {
		t.Fatalf("老 lease 心跳应 ErrLost, got %v", err)
	}
	if err := m.Release(ctx, a); !errors.Is(err, ErrLost) {
		t.Fatalf("老 lease 释放应 ErrLost, got %v", err)
	}
	if err := m.Release(ctx, b); err != nil {
		t.Fatal(err)
	}
	if _, err := m.Acquire(ctx, "acme:page:1", "worker-c", time.Second); err != nil {
		t.Fatalf("释放后应可获取: %v", err)
	}
}
