// Package scheduler 把“公司 × 页”切成任务写入 Kafka。
package scheduler

import (
	"context"

	"github.com/IShinji/jobpulse/services/collector-go/internal/adapter"
	"github.com/IShinji/jobpulse/services/collector-go/internal/model"
)

type Producer interface {
	Send(ctx context.Context, topic string, key, value []byte) error
}

// Schedule 为每个适配器的每一页写一个任务，返回写入条数。消息键 = 任务键。
func Schedule(ctx context.Context, p Producer, topic, runID string, adapters []adapter.Adapter) (int, error) {
	n := 0
	for _, a := range adapters {
		for page := 1; page <= a.Pages(); page++ {
			t := model.Task{Source: a.Source(), Page: page, RunID: runID}
			b, err := t.Marshal()
			if err != nil {
				return n, err
			}
			if err := p.Send(ctx, topic, []byte(t.Key()), b); err != nil {
				return n, err
			}
			n++
		}
	}
	return n, nil
}
