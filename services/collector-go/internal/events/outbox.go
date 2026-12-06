// Package events 把 outbox 里的 JobChanged 发布到 Kafka。
package events

import (
	"context"

	"github.com/jackc/pgx/v5/pgxpool"
)

type Sender interface {
	Send(ctx context.Context, topic string, key, value []byte) error
}

type Outbox struct {
	db    *pgxpool.Pool
	s     Sender
	topic string
}

func NewOutbox(db *pgxpool.Pool, s Sender, topic string) *Outbox {
	return &Outbox{db: db, s: s, topic: topic}
}

// Flush 发布未发布的事件（按 job_key 作为消息键分区），成功后标记 published_at。
// 多个 worker 并发 Flush 时用 SKIP LOCKED 分摊；发送成功但标记前崩溃会重发，消费端按 event_id 去重。
func (o *Outbox) Flush(ctx context.Context) (int, error) {
	total := 0
	for {
		n, err := o.flushBatch(ctx, 500)
		total += n
		if err != nil || n == 0 {
			return total, err
		}
	}
}

func (o *Outbox) flushBatch(ctx context.Context, limit int) (int, error) {
	tx, err := o.db.Begin(ctx)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback(ctx)
	rows, err := tx.Query(ctx, `SELECT event_id, job_key, payload FROM job_events
		WHERE published_at IS NULL ORDER BY created_at, event_id LIMIT $1 FOR UPDATE SKIP LOCKED`, limit)
	if err != nil {
		return 0, err
	}
	type ev struct {
		id, key string
		payload []byte
	}
	var evs []ev
	for rows.Next() {
		var e ev
		if err := rows.Scan(&e.id, &e.key, &e.payload); err != nil {
			rows.Close()
			return 0, err
		}
		evs = append(evs, e)
	}
	rows.Close()
	if err := rows.Err(); err != nil {
		return 0, err
	}
	ids := make([]string, 0, len(evs))
	for _, e := range evs {
		if err := o.s.Send(ctx, o.topic, []byte(e.key), e.payload); err != nil {
			return 0, err
		}
		ids = append(ids, e.id)
	}
	if len(ids) == 0 {
		return 0, nil
	}
	if _, err := tx.Exec(ctx, `UPDATE job_events SET published_at = now() WHERE event_id = ANY($1)`, ids); err != nil {
		return 0, err
	}
	return len(ids), tx.Commit(ctx)
}
