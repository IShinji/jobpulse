// Package ratelimit 实现基于 Redis 的每站点令牌桶（多 worker 共享）。
package ratelimit

import (
	"context"
	"time"

	"github.com/redis/go-redis/v9"
)

// 令牌桶 Lua：KEYS[1]=桶键；ARGV=容量、每秒速率、当前毫秒。
// 返回 {是否拿到, 需等待毫秒}。原子执行，多 worker 并发安全。
var takeScript = redis.NewScript(`
local cap = tonumber(ARGV[1])
local rate = tonumber(ARGV[2])
local now = tonumber(ARGV[3])
local v = redis.call('HMGET', KEYS[1], 'tokens', 'ts')
local tokens = tonumber(v[1])
local ts = tonumber(v[2])
if tokens == nil then tokens = cap; ts = now end
if now > ts then
  tokens = math.min(cap, tokens + (now - ts) / 1000 * rate)
  ts = now
end
local ok = 0
local wait = 0
if tokens >= 1 then
  tokens = tokens - 1
  ok = 1
else
  wait = math.ceil((1 - tokens) / rate * 1000)
end
redis.call('HSET', KEYS[1], 'tokens', tostring(tokens), 'ts', tostring(ts))
redis.call('PEXPIRE', KEYS[1], math.ceil(cap / rate * 1000) + 1000)
return {ok, wait}
`)

type Bucket struct {
	rdb      redis.Scripter
	capacity float64
	rate     float64
	now      func() time.Time
}

// New 创建令牌桶：capacity 为突发容量，ratePerSec 为每秒补充的令牌数。
func New(rdb redis.Scripter, capacity, ratePerSec float64) *Bucket {
	return &Bucket{rdb: rdb, capacity: capacity, rate: ratePerSec, now: time.Now}
}

// Take 尝试为站点取一个令牌；拿不到时返回建议等待时长。
func (b *Bucket) Take(ctx context.Context, site string) (bool, time.Duration, error) {
	res, err := takeScript.Run(ctx, b.rdb, []string{"jobpulse:ratelimit:" + site},
		b.capacity, b.rate, b.now().UnixMilli()).Int64Slice()
	if err != nil {
		return false, 0, err
	}
	return res[0] == 1, time.Duration(res[1]) * time.Millisecond, nil
}

// Wait 阻塞直到拿到令牌或 ctx 结束。
func (b *Bucket) Wait(ctx context.Context, site string) error {
	for {
		ok, wait, err := b.Take(ctx, site)
		if err != nil || ok {
			return err
		}
		t := time.NewTimer(wait)
		select {
		case <-ctx.Done():
			t.Stop()
			return ctx.Err()
		case <-t.C:
		}
	}
}
