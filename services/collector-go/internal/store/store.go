// Package store 把一页抓取结果幂等写入 Postgres：fencing 校验 + 内容哈希判定 + outbox。
package store

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgxpool"
	"google.golang.org/protobuf/proto"
	"google.golang.org/protobuf/types/known/timestamppb"

	jobpulsev1 "github.com/IShinji/jobpulse/services/collector-go/gen/jobpulse/v1"
	"github.com/IShinji/jobpulse/services/collector-go/internal/adapter"
	"github.com/IShinji/jobpulse/services/collector-go/internal/model"
)

type Store struct{ db *pgxpool.Pool }

func New(db *pgxpool.Pool) *Store { return &Store{db: db} }

// ApplyPage 在一个事务里：
//  1. 推进 task_fences（行锁串行化同一任务的写入者；token 小于已见值则返回 model.ErrFenced 并回滚）；
//  2. 按内容哈希逐条判定 新增/修改/重新上线/不变，幂等 upsert；
//  3. 页面 Complete 时把该来源未出现的在线岗位标为下线；
//  4. 每个变更写一条 JobChanged 到 outbox。
//
// 同一页重复消费时哈希不变，不会产生新事件。返回变更条数。
func (s *Store) ApplyPage(ctx context.Context, taskKey string, token int64, source string, p adapter.Page, now time.Time) (int, error) {
	tx, err := s.db.Begin(ctx)
	if err != nil {
		return 0, err
	}
	defer tx.Rollback(ctx)

	var accepted int64
	err = tx.QueryRow(ctx, `
		INSERT INTO task_fences (task_key, token) VALUES ($1, $2)
		ON CONFLICT (task_key) DO UPDATE SET token = EXCLUDED.token, updated_at = now()
		WHERE task_fences.token <= EXCLUDED.token
		RETURNING token`, taskKey, token).Scan(&accepted)
	if errors.Is(err, pgx.ErrNoRows) {
		return 0, fmt.Errorf("%w: task=%s token=%d", model.ErrFenced, taskKey, token)
	}
	if err != nil {
		return 0, err
	}

	changes := 0
	seen := make([]string, 0, len(p.Jobs))
	for _, j := range p.Jobs {
		seen = append(seen, j.Key())
		ct, fields, err := upsertJob(ctx, tx, j, now)
		if err != nil {
			return 0, err
		}
		if ct == jobpulsev1.JobChangeType_JOB_CHANGE_TYPE_UNSPECIFIED {
			continue
		}
		if err := addEvent(ctx, tx, j.Key(), ct, ToProto(j, now, true), fields, j.ContentHash(), token, now); err != nil {
			return 0, err
		}
		changes++
	}

	if p.Complete {
		rows, err := tx.Query(ctx, `
			UPDATE jobs SET online = FALSE
			WHERE source = $1 AND online AND NOT (key = ANY($2))
			RETURNING key`, source, seen)
		if err != nil {
			return 0, err
		}
		removed, err := pgx.CollectRows(rows, pgx.RowTo[string])
		if err != nil {
			return 0, err
		}
		for _, k := range removed {
			if err := addEvent(ctx, tx, k, jobpulsev1.JobChangeType_JOB_CHANGE_TYPE_REMOVED, nil, nil, "removed", token, now); err != nil {
				return 0, err
			}
			changes++
		}
	}
	return changes, tx.Commit(ctx)
}

func upsertJob(ctx context.Context, tx pgx.Tx, j model.Job, now time.Time) (jobpulsev1.JobChangeType, []string, error) {
	var old model.Job
	var oldHash string
	var online bool
	err := tx.QueryRow(ctx, `
		SELECT content_hash, online, code, title, cities, state, country, category, recruit_type, description, requirement, url
		FROM jobs WHERE key = $1 FOR UPDATE`, j.Key()).
		Scan(&oldHash, &online, &old.Code, &old.Title, &old.Cities, &old.State, &old.Country, &old.Category,
			&old.RecruitType, &old.Description, &old.Requirement, &old.URL)
	exists := err == nil
	if err != nil && !errors.Is(err, pgx.ErrNoRows) {
		return 0, nil, err
	}
	hash := j.ContentHash()
	cities := j.Cities
	if cities == nil {
		cities = []string{}
	}
	if _, err := tx.Exec(ctx, `
		INSERT INTO jobs (key, source, source_job_id, code, title, cities, state, country, category, recruit_type,
		                  description, requirement, url, published_at, first_seen_at, last_seen_at, online, content_hash)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$15,TRUE,$16)
		ON CONFLICT (key) DO UPDATE SET
		  code=EXCLUDED.code, title=EXCLUDED.title, cities=EXCLUDED.cities, state=EXCLUDED.state,
		  country=EXCLUDED.country, category=EXCLUDED.category, recruit_type=EXCLUDED.recruit_type,
		  description=EXCLUDED.description, requirement=EXCLUDED.requirement, url=EXCLUDED.url,
		  published_at=COALESCE(EXCLUDED.published_at, jobs.published_at),
		  first_seen_at=COALESCE(jobs.first_seen_at, EXCLUDED.first_seen_at),
		  last_seen_at=GREATEST(jobs.last_seen_at, EXCLUDED.last_seen_at),
		  online=TRUE, content_hash=EXCLUDED.content_hash`,
		j.Key(), j.Source, j.SourceJobID, j.Code, j.Title, cities, j.State, j.Country, j.Category, j.RecruitType,
		j.Description, j.Requirement, j.URL, j.PublishedAt, now, hash); err != nil {
		return 0, nil, err
	}
	switch {
	case !exists:
		return jobpulsev1.JobChangeType_JOB_CHANGE_TYPE_CREATED, nil, nil
	case oldHash != hash:
		f := model.ChangedFields(old, j)
		if !online {
			f = append(f, "online")
		}
		return jobpulsev1.JobChangeType_JOB_CHANGE_TYPE_UPDATED, f, nil
	case !online:
		return jobpulsev1.JobChangeType_JOB_CHANGE_TYPE_UPDATED, []string{"online"}, nil
	}
	return jobpulsev1.JobChangeType_JOB_CHANGE_TYPE_UNSPECIFIED, nil, nil
}

// ToProto 把采集侧岗位转成契约 jobpulse.v1.Job（last_seen_at=now）。
func ToProto(j model.Job, now time.Time, online bool) *jobpulsev1.Job {
	pj := &jobpulsev1.Job{
		Key: j.Key(), Source: j.Source, SourceJobId: j.SourceJobID, Code: j.Code, Title: j.Title,
		Cities: j.Cities, State: j.State, Country: j.Country, Category: j.Category, RecruitType: j.RecruitType,
		Description: j.Description, Requirement: j.Requirement, Url: j.URL,
		LastSeenAt: timestamppb.New(now), Online: online,
	}
	if j.PublishedAt != nil {
		pj.PublishedAt = timestamppb.New(*j.PublishedAt)
	}
	return pj
}

// EventID 由 job_key、变更类型、内容哈希与 fencing token 决定；同一事务内重放得到相同 ID。
func EventID(jobKey string, ct jobpulsev1.JobChangeType, hash string, token int64) string {
	h := sha256.Sum256(fmt.Appendf(nil, "%s|%d|%s|%d", jobKey, ct, hash, token))
	return hex.EncodeToString(h[:16])
}

func addEvent(ctx context.Context, tx pgx.Tx, jobKey string, ct jobpulsev1.JobChangeType, j *jobpulsev1.Job,
	fields []string, hash string, token int64, now time.Time) error {
	id := EventID(jobKey, ct, hash, token)
	b, err := proto.Marshal(&jobpulsev1.JobChanged{
		EventId: id, JobKey: jobKey, ChangeType: ct, OccurredAt: timestamppb.New(now), Job: j, ChangedFields: fields,
	})
	if err != nil {
		return err
	}
	_, err = tx.Exec(ctx, `INSERT INTO job_events (event_id, job_key, change_type, payload) VALUES ($1,$2,$3,$4)
		ON CONFLICT (event_id) DO NOTHING`, id, jobKey, int16(ct), b)
	return err
}
