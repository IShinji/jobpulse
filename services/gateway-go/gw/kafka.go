package gw

import (
	"context"

	"github.com/twmb/franz-go/pkg/kgo"
)

// KafkaSink 用 franz-go 同步写入（acks=all），整批成功才返回 nil。
type KafkaSink struct {
	cl    *kgo.Client
	topic string
}

func NewKafkaSink(topic string, brokers ...string) (*KafkaSink, error) {
	cl, err := kgo.NewClient(kgo.SeedBrokers(brokers...), kgo.AllowAutoTopicCreation(), kgo.RequiredAcks(kgo.AllISRAcks()))
	if err != nil {
		return nil, err
	}
	return &KafkaSink{cl: cl, topic: topic}, nil
}

func (k *KafkaSink) Send(ctx context.Context, rs []Record) error {
	recs := make([]*kgo.Record, len(rs))
	for i, r := range rs {
		recs[i] = &kgo.Record{Topic: k.topic, Key: r.Key, Value: r.Value}
	}
	return k.cl.ProduceSync(ctx, recs...).FirstErr()
}

func (k *KafkaSink) Close() { k.cl.Close() }

// NullSink 丢弃记录，只用于隔离网关自身开销的压测。
type NullSink struct{}

func (NullSink) Send(context.Context, []Record) error { return nil }
