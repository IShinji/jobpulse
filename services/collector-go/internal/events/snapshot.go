package events

import (
	"context"
	"time"

	"google.golang.org/protobuf/proto"

	"github.com/IShinji/jobpulse/services/collector-go/internal/model"
	"github.com/IShinji/jobpulse/services/collector-go/internal/store"
)

// Snapshots 把每次抓到的岗位作为 protobuf jobpulse.v1.Job 发到快照 topic（默认 jobpulse.job_snapshots），
// 消息键 = job key，值 = Job 的 protobuf 字节；stream-flink 的 JobDeserializer 用 Job.parseFrom 直接解析。
// 未变化的岗位也发：Flink 靠 last_seen_at 推进事件时间并据此判定下线。
type Snapshots struct {
	s     Sender
	topic string
}

func NewSnapshots(s Sender, topic string) *Snapshots { return &Snapshots{s: s, topic: topic} }

func (p *Snapshots) Publish(ctx context.Context, jobs []model.Job, now time.Time) error {
	for _, j := range jobs {
		b, err := proto.Marshal(store.ToProto(j, now, true))
		if err != nil {
			return err
		}
		if err := p.s.Send(ctx, p.topic, []byte(j.Key()), b); err != nil {
			return err
		}
	}
	return nil
}
