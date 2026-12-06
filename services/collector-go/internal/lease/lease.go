// Package lease 实现 Redis 任务 lease + 心跳 + fencing token。
//
// 获取 lease 时对 fence 计数器 INCR 得到单调递增的 token；写库时带上 token，
// 存储层拒绝比已见过的 token 更小的写入，这样 lease 过期后“复活”的老 worker 无法双写。
package lease

import (
	"context"
	"errors"
	"fmt"
	"strings"
	"time"

	"github.com/redis/go-redis/v9"
)

var (
	ErrHeld = errors.New("lease: 已被其他 worker 持有")
	ErrLost = errors.New("lease: 已丢失（过期或被接管）")
)

type Lease struct {
	Key   string
	Owner string
	Token int64
}

func (l Lease) value() string { return fmt.Sprintf("%s|%d", l.Owner, l.Token) }

type Manager struct{ rdb redis.Scripter }

func New(rdb redis.Scripter) *Manager { return &Manager{rdb: rdb} }

func leaseKey(k string) string { return "jobpulse:lease:" + k }
func fenceKey(k string) string { return "jobpulse:fence:" + k }

// acquire：未被持有时 INCR fence 并 SET lease PX ttl，原子执行。
var acquireScript = redis.NewScript(`
if redis.call('EXISTS', KEYS[1]) == 1 then return -1 end
local tok = redis.call('INCR', KEYS[2])
redis.call('SET', KEYS[1], ARGV[1] .. '|' .. tok, 'PX', ARGV[2])
return tok
`)

// 只有值匹配（同 owner、同 token）才续期 / 删除。
var heartbeatScript = redis.NewScript(`
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('PEXPIRE', KEYS[1], ARGV[2])
end
return 0
`)

var releaseScript = redis.NewScript(`
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('DEL', KEYS[1])
end
return 0
`)

func (m *Manager) Acquire(ctx context.Context, key, owner string, ttl time.Duration) (Lease, error) {
	if strings.Contains(owner, "|") {
		return Lease{}, errors.New("lease: owner 不能含 |")
	}
	tok, err := acquireScript.Run(ctx, m.rdb, []string{leaseKey(key), fenceKey(key)}, owner, ttl.Milliseconds()).Int64()
	if err != nil {
		return Lease{}, err
	}
	if tok < 0 {
		return Lease{}, ErrHeld
	}
	return Lease{Key: key, Owner: owner, Token: tok}, nil
}

func (m *Manager) Heartbeat(ctx context.Context, l Lease, ttl time.Duration) error {
	n, err := heartbeatScript.Run(ctx, m.rdb, []string{leaseKey(l.Key)}, l.value(), ttl.Milliseconds()).Int64()
	if err != nil {
		return err
	}
	if n == 0 {
		return ErrLost
	}
	return nil
}

func (m *Manager) Release(ctx context.Context, l Lease) error {
	n, err := releaseScript.Run(ctx, m.rdb, []string{leaseKey(l.Key)}, l.value()).Int64()
	if err != nil {
		return err
	}
	if n == 0 {
		return ErrLost
	}
	return nil
}
