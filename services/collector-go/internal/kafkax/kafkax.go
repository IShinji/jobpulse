// Package kafkax 封装 franz-go：同步生产者与 consumer group 消费循环。
package kafkax

import (
	"context"
	"errors"
	"log/slog"
	"time"

	"github.com/twmb/franz-go/pkg/kgo"

	"github.com/IShinji/jobpulse/services/collector-go/internal/model"
	"github.com/IShinji/jobpulse/services/collector-go/internal/worker"
)

type Producer struct{ cl *kgo.Client }

func NewProducer(brokers ...string) (*Producer, error) {
	cl, err := kgo.NewClient(kgo.SeedBrokers(brokers...), kgo.AllowAutoTopicCreation(), kgo.RequiredAcks(kgo.AllISRAcks()))
	if err != nil {
		return nil, err
	}
	return &Producer{cl: cl}, nil
}

func (p *Producer) Send(ctx context.Context, topic string, key, value []byte) error {
	return p.cl.ProduceSync(ctx, &kgo.Record{Topic: topic, Key: key, Value: value}).FirstErr()
}

func (p *Producer) Close() { p.cl.Close() }

// Processor 是 Consume 调用的任务处理器（*worker.Worker 实现了它）。
type Processor interface {
	Process(ctx context.Context, t model.Task) error
}

// RetryDelay 是可重试失败后重拉同一分区前的等待。
var RetryDelay = 2 * time.Second

// Consume 循环拉取任务并处理，处理完一条才提交它的 offset（至少一次）。
//
//   - 成功、ErrSkipped（别的 worker 持有 lease）、ErrFenced（已被接管）、ErrUnknownSource、坏消息：提交并继续；
//   - 其他错误（抓取失败、DB 暂不可用）：不提交，把该分区 seek 回这条消息，稍后重拉。
//
// 重复投递（rebalance、重试）靠 lease + fencing + 内容哈希保证幂等。onDone 每提交一条调用一次，可为 nil。
func Consume(ctx context.Context, cl *kgo.Client, p Processor, onDone func()) {
	for ctx.Err() == nil {
		fs := cl.PollFetches(ctx)
		if fs.IsClientClosed() {
			return
		}
		fs.EachError(func(t string, part int32, err error) {
			if !errors.Is(err, context.Canceled) {
				slog.Warn("拉取出错", "topic", t, "partition", part, "err", err)
			}
		})
		rewind := map[string]map[int32]kgo.EpochOffset{}
		fs.EachRecord(func(r *kgo.Record) {
			if ctx.Err() != nil || rewind[r.Topic][r.Partition] != (kgo.EpochOffset{}) {
				return
			}
			t, perr := model.ParseTask(r.Value)
			if perr != nil {
				slog.Warn("丢弃无法解析的任务", "offset", r.Offset, "err", perr)
			} else if err := p.Process(ctx, t); err != nil {
				switch {
				case errors.Is(err, worker.ErrSkipped), errors.Is(err, worker.ErrFenced), errors.Is(err, worker.ErrUnknownSource):
					slog.Info("任务未执行写入", "task", t.Key(), "reason", err)
				default:
					if ctx.Err() != nil {
						return
					}
					slog.Warn("任务失败，稍后重拉", "task", t.Key(), "err", err)
					if rewind[r.Topic] == nil {
						rewind[r.Topic] = map[int32]kgo.EpochOffset{}
					}
					rewind[r.Topic][r.Partition] = kgo.EpochOffset{Epoch: r.LeaderEpoch, Offset: r.Offset}
					return
				}
			}
			if err := cl.CommitRecords(ctx, r); err != nil && ctx.Err() == nil {
				slog.Warn("提交 offset 失败", "err", err)
			}
			if onDone != nil {
				onDone()
			}
		})
		if len(rewind) > 0 {
			cl.SetOffsets(rewind)
			select {
			case <-ctx.Done():
			case <-time.After(RetryDelay):
			}
		}
	}
}
