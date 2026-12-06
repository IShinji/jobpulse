package worker

import (
	"context"
	"errors"
	"testing"
	"time"

	"github.com/IShinji/jobpulse/services/collector-go/internal/adapter"
	"github.com/IShinji/jobpulse/services/collector-go/internal/lease"
	"github.com/IShinji/jobpulse/services/collector-go/internal/model"
)

type fakeAdapter struct {
	errs  []error
	calls int
	jobs  []model.Job
}

func (f *fakeAdapter) Source() string { return "acme" }
func (f *fakeAdapter) Pages() int     { return 1 }
func (f *fakeAdapter) FetchPage(ctx context.Context, page int) (adapter.Page, error) {
	f.calls++
	if f.calls <= len(f.errs) {
		return adapter.Page{}, f.errs[f.calls-1]
	}
	if f.jobs != nil {
		return adapter.Page{Complete: true, Jobs: f.jobs}, nil
	}
	return adapter.Page{Complete: true, Jobs: []model.Job{{Source: "acme", SourceJobID: "1", Title: "SWE"}}}, nil
}

type fakeLeaser struct {
	acquireErr error
	released   bool
}

func (f *fakeLeaser) Acquire(ctx context.Context, key, owner string, ttl time.Duration) (lease.Lease, error) {
	if f.acquireErr != nil {
		return lease.Lease{}, f.acquireErr
	}
	return lease.Lease{Key: key, Owner: owner, Token: 42}, nil
}
func (f *fakeLeaser) Heartbeat(ctx context.Context, l lease.Lease, ttl time.Duration) error {
	return nil
}
func (f *fakeLeaser) Release(ctx context.Context, l lease.Lease) error {
	f.released = true
	return nil
}

type fakeLimiter struct{ n int }

func (f *fakeLimiter) Wait(ctx context.Context, site string) error { f.n++; return nil }

type fakeStore struct {
	token   int64
	taskKey string
	err     error
	calls   int
}

func (f *fakeStore) ApplyPage(ctx context.Context, taskKey string, token int64, source string, p adapter.Page, now time.Time) (int, error) {
	f.calls++
	f.token, f.taskKey = token, taskKey
	return len(p.Jobs), f.err
}

type fakeFlusher struct{ n int }

func (f *fakeFlusher) Flush(ctx context.Context) (int, error) { f.n++; return 0, nil }

func newTestWorker(a adapter.Adapter, l *fakeLeaser, s *fakeStore) (*Worker, *[]time.Duration, *fakeLimiter, *fakeFlusher) {
	var sleeps []time.Duration
	lim, fl := &fakeLimiter{}, &fakeFlusher{}
	w := New(Config{Owner: "w1", LeaseTTL: time.Second, MaxAttempts: 4, BaseBackoff: 100 * time.Millisecond, MaxBackoff: 5 * time.Second},
		map[string]adapter.Adapter{"acme": a}, l, lim, s, fl)
	w.sleep = func(ctx context.Context, d time.Duration) error { sleeps = append(sleeps, d); return nil }
	return w, &sleeps, lim, fl
}

func TestProcessBacksOffOn429And403(t *testing.T) {
	a := &fakeAdapter{errs: []error{
		&adapter.ThrottledError{Status: 429},
		&adapter.ThrottledError{Status: 403, RetryAfter: 2 * time.Second},
	}}
	l, s := &fakeLeaser{}, &fakeStore{}
	w, sleeps, lim, fl := newTestWorker(a, l, s)
	if err := w.Process(context.Background(), model.Task{Source: "acme", Page: 1}); err != nil {
		t.Fatal(err)
	}
	if len(*sleeps) != 2 || (*sleeps)[0] != 100*time.Millisecond || (*sleeps)[1] != 2*time.Second {
		t.Fatalf("退避序列不对: %v", *sleeps)
	}
	if lim.n != 3 {
		t.Fatalf("每次请求前都要取令牌, got %d", lim.n)
	}
	if s.token != 42 || s.taskKey != "acme:page:1" || fl.n != 1 || !l.released {
		t.Fatalf("store=%+v flush=%d released=%v", s, fl.n, l.released)
	}
}

func TestProcessGivesUpAfterMaxAttempts(t *testing.T) {
	th := &adapter.ThrottledError{Status: 429}
	a := &fakeAdapter{errs: []error{th, th, th, th, th}}
	l, s := &fakeLeaser{}, &fakeStore{}
	w, sleeps, _, _ := newTestWorker(a, l, s)
	err := w.Process(context.Background(), model.Task{Source: "acme", Page: 1})
	var te *adapter.ThrottledError
	if !errors.As(err, &te) || s.calls != 0 || a.calls != 4 || len(*sleeps) != 3 || !l.released {
		t.Fatalf("err=%v store=%d calls=%d sleeps=%v", err, s.calls, a.calls, *sleeps)
	}
	if (*sleeps)[2] != 400*time.Millisecond {
		t.Fatalf("应指数退避: %v", *sleeps)
	}
}

func TestProcessSkipsWhenLeaseHeld(t *testing.T) {
	a := &fakeAdapter{}
	w, _, _, _ := newTestWorker(a, &fakeLeaser{acquireErr: lease.ErrHeld}, &fakeStore{})
	err := w.Process(context.Background(), model.Task{Source: "acme", Page: 1})
	if !errors.Is(err, ErrSkipped) || a.calls != 0 {
		t.Fatalf("err=%v calls=%d", err, a.calls)
	}
}

func TestProcessPropagatesFenced(t *testing.T) {
	s := &fakeStore{err: ErrFenced}
	w, _, _, fl := newTestWorker(&fakeAdapter{}, &fakeLeaser{}, s)
	err := w.Process(context.Background(), model.Task{Source: "acme", Page: 1})
	if !errors.Is(err, ErrFenced) || fl.n != 0 {
		t.Fatalf("err=%v flush=%d", err, fl.n)
	}
}

func TestProcessUnknownSourceDropped(t *testing.T) {
	w, _, _, _ := newTestWorker(&fakeAdapter{}, &fakeLeaser{}, &fakeStore{})
	if err := w.Process(context.Background(), model.Task{Source: "nope", Page: 1}); !errors.Is(err, ErrUnknownSource) {
		t.Fatal(err)
	}
}

type fakeSnapshots struct {
	jobs []model.Job
	now  time.Time
	n    int
}

func (f *fakeSnapshots) Publish(ctx context.Context, jobs []model.Job, now time.Time) error {
	f.n++
	f.jobs, f.now = jobs, now
	return nil
}

func TestProcessPublishesSnapshotsAfterApply(t *testing.T) {
	a := &fakeAdapter{jobs: []model.Job{{Source: "acme", SourceJobID: "1"}, {Source: "acme", SourceJobID: "2"}}}
	w, _, _, _ := newTestWorker(a, &fakeLeaser{}, &fakeStore{})
	snaps := &fakeSnapshots{}
	w.WithSnapshots(snaps)
	if err := w.Process(context.Background(), model.Task{Source: "acme", Page: 1}); err != nil {
		t.Fatal(err)
	}
	if snaps.n != 1 || len(snaps.jobs) != 2 || snaps.now.IsZero() {
		t.Fatalf("快照应在写库后整页发布一次: %+v", snaps)
	}
}

func TestProcessDoesNotPublishSnapshotsWhenFenced(t *testing.T) {
	a := &fakeAdapter{jobs: []model.Job{{Source: "acme", SourceJobID: "1"}}}
	w, _, _, _ := newTestWorker(a, &fakeLeaser{}, &fakeStore{err: ErrFenced})
	snaps := &fakeSnapshots{}
	w.WithSnapshots(snaps)
	if err := w.Process(context.Background(), model.Task{Source: "acme", Page: 1}); !errors.Is(err, ErrFenced) {
		t.Fatalf("err=%v", err)
	}
	if snaps.n != 0 {
		t.Fatal("被 fencing 拒绝的写入不应发布快照")
	}
}
